"""The scanner tester (tools/tester) on its made-up scanner: the steps, the recordings, the archive, the server."""

import json
import os
import struct
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from unittest import mock

from optiscan import models
from tools.tester import drive, entry, infrared, pcap, plan, server, windows
from tools.tester import run as run_module
from tools.tester.mac import Mac, Pretend, Problem, Unread, devices_of
from tools.tester.run import Run, measure
from owners import owner

ROOT = Path(__file__).resolve().parents[1]


class TesterCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.system = Pretend(0x181F, seconds=0.2)
        disk = mock.patch("tools.tester.run.shutil.disk_usage", return_value=mock.Mock(free=10**12))
        disk.start()
        self.addCleanup(disk.stop)
        self.run_ = self.fresh()

    def fresh(self):
        return Run(self.system, self.home, self.home, off_seconds=0.3)

    def wait(self, run, seconds=10):
        end = time.time() + seconds
        while run.busy:
            self.assertLess(time.time(), end, "the job did not finish")
            time.sleep(0.02)

    def begin(self):
        self.run_.choose_scanner(0x181F)
        self.run_.choose_program("/Pretend/VueScan.app")
        return self.run_


class TestPlan(unittest.TestCase):
    def test_infrared_step_follows_the_model(self):
        def ids(product):
            return [s.id for s in plan.checks(plan.model(product), "SilverFast")]
        self.assertNotIn("infrared", ids(0x1422))
        self.assertIn("infrared", ids(0x1436))
        self.assertIn("infrared", ids(0xFFFF))   # not known: asked

    def test_the_usual_checks_follow_what_is_known(self):
        def usual(product):
            return {s.id for s in plan.steps(plan.model(product)) if s.kind == "record"}
        self.assertLessEqual({"open", "plain", "infrared", "top", "medium", "exposure"}, usual(0x1B00))   # 120 Pro: nothing known
        self.assertNotIn("medium", usual(0x181F))
        self.assertNotIn("exposure", [s.id for s in plan.checks(plan.model(0x1B00), "QuickScan Plus")])   # it has none

    def test_panorama_and_whole_strip_follow_the_holder(self):
        def ids(product):
            return {s.id for s in plan.checks(plan.model(product), "VueScan")} & {"panorama", "strip"}
        self.assertEqual([ids(p) for p in (0x1422, 0x1436, 0x1406, 0x1B00, 0x181F)],
                         [{"panorama"}, {"panorama"}, {"strip"}, {"strip"}, set()])

    def test_two_machines_under_one_id(self):
        self.assertEqual(plan.model(0x0C3B, 0x0400).name, "OpticFilm 7600i (v1)")
        self.assertEqual(plan.model(0x0C3B, 0x0605).chip, "GL845")
        self.assertEqual(plan.model(0x0C3B, 0x9999).name, "OpticFilm 7600i")

    def test_every_model_is_described(self):
        self.assertFalse(set(plan.MODELS) & plan.PAPER)
        for m in plan.MODELS.values():
            self.assertTrue(m.known and m.level in plan.LEVELS, m.name)

    def test_programs(self):
        self.assertEqual(plan.program_kind("SilverFast 9"), "SilverFast")
        self.assertIsNone(plan.program_kind("Safari"))

    def test_devices_without_the_serial_number(self):
        tree = {"IORegistryEntryChildren": [
            {"idVendor": 0x07B3, "idProduct": 0x1436, "bcdDevice": 256, "USB Serial Number": "SECRET"}, {"idVendor": 1, "idProduct": 2}]}
        found = devices_of(tree)
        self.assertEqual([d["product"] for d in found], [0x1436])
        self.assertNotIn("SECRET", str(found))


class TestRun(TesterCase):
    def test_a_whole_test_to_the_archive(self):
        run = self.begin()
        run.record("plain")
        self.wait(run)
        self.assertEqual(run.error, "")
        self.assertEqual(run.data["results"]["plain"]["status"], "check")
        run.answer("plain", False, f"saved in {Path.home()}/x")
        run.pack([])
        self.wait(run)
        self.assertEqual(run.error, "")
        with zipfile.ZipFile(run.data["archive"]["path"]) as z:
            names = [n.split("/", 1)[1] for n in z.namelist()]
            report = z.read(next(n for n in z.namelist() if n.endswith("report.md"))).decode()
        self.assertIn("state.json", names)
        self.assertTrue(any(n.endswith("-plain.log") for n in names))
        self.assertIn("OpticFilm 8300i", report)
        self.assertNotIn(str(Path.home()), report)

    def test_choice_of_checks_and_the_name(self):
        run = self.begin()
        run.choose_checks(["low", "cancel", "nonsense"], "OpticFilm 8300i Ai")
        self.assertEqual([s.id for s in run.steps() if s.kind == "record"], ["low", "cancel"])
        self.assertIn("Written on it: OpticFilm 8300i Ai", run.report())
        with self.assertRaisesRegex(Problem, "at least one"):
            run.choose_checks([], "")
        with self.assertRaisesRegex(Problem, "no such step"):
            run.record("plain")

    def test_a_recorded_check_stays_in_the_report_when_unticked(self):
        run = self.begin()
        run.record("plain")
        self.wait(run)
        run.choose_checks(["low"], "")
        self.assertIn("Scan at 3600 dpi", run.report())

    def test_paper_scanners_are_refused(self):
        self.system.product = 0x1801
        with self.assertRaisesRegex(Problem, "paper"):
            self.run_.choose_scanner(0x1801)

    def test_goes_on_after_the_window_was_closed(self):
        self.begin().record("plain")
        self.wait(self.run_)
        again = self.fresh()
        again.choose_scanner(0x181F)
        self.assertIn("measured", again.data["results"]["plain"])
        self.assertEqual(again.folder, self.run_.folder)

    def test_a_recording_without_a_scan_does_not_count(self):
        run = self.begin()
        self.system.seconds = 60
        run.record("plain")
        while run.busy == "prepare":
            time.sleep(0.01)
        run.stop()
        self.wait(run)
        self.assertEqual(run.data["results"]["plain"]["status"], "empty")

    def test_not_while_a_scanning_program_is_open(self):
        run = self.begin()
        self.system.running = lambda: ["SilverFast"]
        with self.assertRaisesRegex(Problem, "SilverFast is open"):
            run.record("plain")

    def test_a_fresh_start_waits_for_off_and_on(self):
        run = self.begin()
        run.cycle()
        self.assertEqual(run.phase, "off")
        self.system.unplugged_until = time.time() + 1.5
        self.wait(run)
        self.assertEqual((run.error, run.data["results"]["cycle"]["status"]), ("", "done"))

    def test_switched_on_too_early(self):
        run = self.begin()
        run.off_seconds = 5
        self.system.unplugged_until = time.time() + 1
        run.cycle()
        self.wait(run)
        self.assertIn("too early", run.error)
        self.assertNotIn("cycle", run.data["results"])

    def names(self, run):
        with zipfile.ZipFile(run.data["archive"]["path"]) as z:
            return sorted(n.split("/", 1)[1] for n in z.namelist())

    def test_only_the_last_whole_recording_of_a_step_is_packed(self):
        run = self.begin()
        for _ in range(2):
            run.record("plain")
            self.wait(run)
            time.sleep(1.1)   # the name of a recording holds the second it began
        first, second = run.data["results"]["plain"]["files"]
        self.assertEqual(run.data["results"]["plain"]["kept"], second)
        (run.folder / "usb-20260101-000000-plain.log").write_text("half written, named by no result")
        self.assertEqual(run.snapshot()["earlier"]["files"], 1)
        run.pack([])
        self.wait(run)
        self.assertEqual(self.names(run), ["report.md", "state.json", second])
        run.data["archive"] = None
        time.sleep(1.1)
        run.pack([], every=True)
        self.wait(run)
        self.assertEqual(self.names(run), ["report.md", "state.json", first, second])

    def test_a_failed_attempt_does_not_replace_a_whole_one(self):
        run = self.begin()
        run.record("plain")
        self.wait(run)
        whole = run.data["results"]["plain"]["kept"]
        time.sleep(1.1)
        self.system.seconds = 60
        run.record("plain")
        while run.busy != "record":
            time.sleep(0.01)
        run.stop()
        self.wait(run)
        result = run.data["results"]["plain"]
        self.assertEqual((result["status"], result["kept"], len(result["files"])), ("empty", whole, 2))
        self.assertEqual([p.name for p in run._attempts()], [whole])

    def test_a_program_that_does_not_quit_is_stopped(self):
        run = self.begin()
        self.system.deaf = True
        with mock.patch.object(run_module, "END_SECONDS", 0.3):
            run.record("plain")
            while run.busy != "record":
                time.sleep(0.01)
            started = time.time()
            run.stop()
            self.wait(run)
        self.assertLess(time.time() - started, 5)
        self.assertEqual((run.error, run.data["results"]["plain"]["killed"]), ("", True))

    def test_a_program_that_cannot_be_stopped_does_not_hold_the_tester(self):
        run = self.begin()
        self.system.deaf = True
        self.system.kill = lambda process: None
        with mock.patch.object(run_module, "END_SECONDS", 0.2):
            run.record("plain")
            while run.busy != "record":
                time.sleep(0.01)
            process = run.process
            run.stop()
            self.wait(run, 15)
        self.assertIn("does not quit", run.error)
        process.kill()

    def test_a_recording_that_waits_for_disk_space_is_read_again(self):
        run = self.begin()
        finish, calls = self.system.finish, []

        def full(log, product):
            calls.append(log)
            if len(calls) == 1:
                raise Unread("The disk is too full to read the recording.")
            return finish(log, product)
        self.system.finish = full
        run.record("plain")
        self.wait(run)
        result = run.data["results"]["plain"]
        self.assertEqual((result["status"], "measured" in result), ("unread", False))
        self.assertIn("too full", run.error)
        self.assertEqual(run._attempts(), [])
        with self.assertRaisesRegex(Problem, "Record this step first"):
            run.answer("plain", False, "")
        run.reread("plain")
        self.wait(run)
        self.assertEqual((run.error, run.data["results"]["plain"]["status"], calls[0]), ("", "check", calls[1]))
        with self.assertRaisesRegex(Problem, "no recording here"):
            run.reread("plain")

    def test_a_recording_that_ended_by_itself_is_not_a_whole_one(self):
        run = self.begin()
        self.system.ended = lambda process: "The recording stopped by itself because the disk was almost full."
        self.system.finish = lambda log, product: {"clipped": 3}
        run.record("plain")
        self.wait(run)
        result = run.data["results"]["plain"]
        self.assertNotIn("kept", result)
        self.assertEqual(len(result["warnings"]), 2)
        self.assertEqual(result["measured"]["clipped"], 3)
        self.assertIn("3 transfers are shorter", run.report())

    def test_names_and_addresses_are_taken_out(self):
        home = Path.home()
        text = Run._private(f"licence of jane.doe@example.org, file://{home}/x, /Volumes/a/{home.name}/b")
        self.assertEqual(text, "licence of (e-mail), file://~/x, /Volumes/a/user/b")
        with mock.patch("tools.tester.run.Path.home", return_value=Path("/Users/scanner")):
            if sys.platform != "win32":   # there the home folder is written with other strokes
                self.assertEqual(Run._private('"scanner": 1, "/Users/scanner/x", "/Volumes/scanner"', words=False), '"scanner": 1, "~/x", "/Volumes/user"')
            self.assertEqual(Run._private("the scanner of scanner"), "the user of user")

    def test_what_a_crashed_tester_left_is_swept_at_the_start(self):
        calls = []
        self.system.sweep = lambda home, spare=frozenset(): calls.append(spare) or 2
        self.system.leftovers = lambda copies: [{"key": "abc", "name": "SilverFast 9", "kind": "SilverFast", "bytes": 5}]
        waiting = self.home / "test-181f-1"
        waiting.mkdir()
        (waiting / "state.json").write_text(json.dumps({"results": {"top": {"status": "unread", "raw": "usb-1-top.log"}, "low": {"status": "done"}}}))
        run = self.fresh()
        run.start()
        self.assertEqual(calls, [{waiting / "raw-usb-1-top"}])
        self.assertIn("deleted", run.notes[0])
        self.assertEqual(run.snapshot()["leftovers"][0]["kind"], "SilverFast")

    def test_measure_tells_buttons_errors_and_a_cut_line(self):
        log = self.home / "x.log"
        log.write_text("t=0.1 CTL OUT rt=40 rq=04 val=0083 idx=0 len=2 ret=0 data=01\n"
                       "t=0.2 BULK IN pipe=3 len=1 ret=0 off=0\n"
                       "t=0.3 BULK IN pipe=1 len=512 ret=0 off=1\n"
                       "t=0.4 BULK IN pipe=1 len=512 ret=e00002d8 off=-\n"
                       "t=0.5 BULK IN pipe=3 len=1 ret=e00002c0 off=-\n"
                       "t=0.6 BULK IN pipe=1 len=\n")
        m = measure(log)
        self.assertEqual((m["commands"], m["signals"], m["image_bytes"], m["errors"], m["disconnects"]), (1, 1, 512, 1, 1))


def write(at, *pairs, value="0083"):
    """A register write as the recorder logs it."""
    data = "".join(f"{r:02x}{v:02x}" for r, v in pairs)
    return f"t={at:.6f} CTL OUT rt=40 rq=04 val={value} idx=0000 len={len(data) // 2} ret=0 data={data}"


def image(at, size=200_000):
    return f"t={at:.6f} BULK IN pipe=1 len={size} ret=0 off=0"


TOGGLE = (write(1, (0x0C, 0), (0x19, 0), (0x32, 0x1F)), write(2, (0x0C, 1), (0x19, 8)), write(2.1, (0x32, 0xBF)), image(3), image(4), write(5, (0x19, 0)))


class TestInfrared(unittest.TestCase):
    def passes(self, *lines):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "x.log").write_text("\n".join(lines) + "\n")
            return infrared.passes(Path(d, "x.log"))

    def test_toggle_is_both_registers_and_image_data(self):
        self.assertEqual(self.passes(*TOGGLE), {"toggle": 1, "separate": 0})
        self.assertEqual(self.passes(write(1, (0x0C, 1)), image(2)), {"toggle": 0, "separate": 0})          # the line counter is off
        self.assertEqual(self.passes(write(1, (0x19, 8)), image(2)), {"toggle": 0, "separate": 0})
        self.assertEqual(self.passes(write(1, (0x0C, 1), (0x19, 8)), write(2, (0x19, 0)), image(3)), {"toggle": 0, "separate": 0})   # set, never scanned
        self.assertEqual(self.passes(write(1, (0x0C, 1), (0x19, 8), value="0183"), image(2)), {"toggle": 0, "separate": 0})   # other registers

    def test_a_pass_of_its_own_is_bit_5_without_the_line_counter(self):
        self.assertEqual(self.passes(write(1, (0x19, 0), (0x32, 0xB5)), image(2), write(3, (0x32, 0x95)), image(4)), {"toggle": 0, "separate": 1})
        self.assertEqual(self.passes(write(1, (0x32, 0x95)), image(2)), {"toggle": 0, "separate": 0})
        self.assertEqual(self.passes(write(1, (0x32, 0xB5)), image(2, 500)), {"toggle": 0, "separate": 0})   # too little for a scan

    def test_a_missing_or_cut_log(self):
        self.assertFalse(infrared.present(Path("/nonexistent/x.log")))
        self.assertEqual(self.passes("t=1.0 CTL OUT rt=40 rq=04 val=0083 idx=0000 len=2 ret=0 data=0c0", "t=2 BULK IN pipe=1 len="), {"toggle": 0, "separate": 0})

    OWNERS = owner("135i-alfonscarpio") / "logs"

    @unittest.skipUnless(OWNERS.is_dir(), "an owner's recordings are not here")
    def test_recordings_of_an_owner(self):
        seen = {p.name[4:-4]: infrared.present(p) for p in self.OWNERS.glob("usb-*.log")}
        self.assertTrue(seen["20261217-230855-infrared"])
        self.assertFalse(seen["20261217-230706-plain"])
        self.assertEqual([k for k, v in seen.items() if v and k > "20261217-23"], ["20261217-230855-infrared"])   # the clean sitting

    FIRST_RUN = owner("135i-schabert68") / "logs"   # the first archive of that owner, unpacked

    @unittest.skipUnless(FIRST_RUN.is_dir(), "an owner's recordings are not here")
    def test_a_scan_called_infrared_that_has_none(self):
        logs = sorted(self.FIRST_RUN.glob("usb-*.log"))
        self.assertIn("usb-20261217-175840-infrared.log", [p.name for p in logs])
        for path in logs:
            self.assertEqual(infrared.passes(path), {"toggle": 0, "separate": 0}, path.name)


class TestOurDriverOnA135i(TesterCase):
    """The trials of OptiScan's own driver (tools/tester/drive.py) on a made-up 135i."""

    def setUp(self):
        super().setUp()
        self.system = Pretend(0x1436, seconds=0.05)
        self.run_ = self.fresh()
        self.run_.choose_scanner(0x1436)
        self.run_.choose_program(plan.OWN_PROGRAM["path"])

    def drive(self, step, command):
        self.run_.drive(step, command)
        self.wait(self.run_)
        self.assertEqual(self.run_.error, "")
        return self.run_.data["results"][step]

    def test_it_is_offered_for_a_135i_on_a_mac_only(self):
        self.assertIn(plan.OWN, [p["kind"] for p in self.run_.look()["programs"]])
        other = Run(Pretend(0x181F), self.home, self.home)
        self.assertNotIn(plan.OWN, [p["kind"] for p in other.look()["programs"]])
        windows = Run(Pretend(0x1436, windows=True), self.home, self.home)
        self.assertNotIn(plan.OWN, [p["kind"] for p in windows.look()["programs"]])
        with self.assertRaises(Problem):
            windows.choose_scanner(0x1436) or windows.choose_program(plan.OWN_PROGRAM["path"])

    def test_the_steps(self):
        steps = self.run_.steps()
        self.assertEqual([s.id for s in steps], ["scanner", "program", "cycle", "state", "moves", "again", "backin", "slot", "ejected", "cancel", "low", "plain", "infrared",
                                                 "strip", "frames", "six", "sweeps", "light", "stopstrip", "stuck", "pack"])
        self.assertEqual([s.id for s in steps if s.kind == "drive" and s.usual],
                         ["state", "again", "backin", "ejected", "cancel", "frames", "six", "sweeps"])
        commands = {s.id: s.commands for s in steps if s.kind == "drive"}
        self.assertEqual(commands["state"], ("stage",))
        self.assertEqual(commands["infrared"], ("start", "load", "infrared", "quit"))
        for names in commands.values():   # every command is one the driver has, behind a step of its lock
            self.assertTrue(all(c == "stage" or drive.GATE[c] in models.STEPS for c in names))
        try:   # the tester for Windows is built without pyusb, and has no trials of the driver
            from optiscan import of135i
        except ImportError:
            of135i = None
        if of135i:
            from optiscan import driver8200i
            self.assertEqual(drive.STARTS_FROM, {**of135i.STARTS_FROM, **driver8200i.STARTS_FROM})
        self.assertEqual(self.run_.snapshot()["own"], True)

    def test_reading_the_state_sends_nothing(self):
        result = self.drive("state", "stage")
        self.assertEqual((result["status"], result["stage"]["stage"]), ("done", "cold"))
        self.assertNotIn("runs", result)
        self.assertEqual(list(self.run_.folder.glob("own-*")), [])

    def test_a_round_of_commands(self):
        self.drive("low", "stage")
        self.assertEqual(self.run_.data["results"]["low"]["status"], "part")
        for command, after in (("start", "started"), ("load", "loaded"), ("scan:1200", "after scan")):
            result = self.drive("low", command)
            self.assertEqual((result["runs"][-1]["result"], result["stage"]["stage"], result["status"]), ("done", after, "part"))
        self.assertEqual(result["runs"][-1]["small"][0]["lines"], 2)
        result = self.drive("low", "quit")
        self.assertEqual((result["status"], result["stage"]["stage"]), ("part", "warm, holder"))   # one strip of two
        for command in ("start", "load", "scan:1200", "quit"):
            self.assertEqual(result["status"], "part")
            result = self.drive("low", command)
        self.assertEqual(result["status"], "check")
        with self.assertRaises(Problem):
            self.run_.drive("low", "infrared")   # not a command of this step
        self.run_.answer("low", False, "as usual")
        self.assertEqual(self.run_.data["results"]["low"]["status"], "done")
        self.assertIn("Two strips in a row at 1200 dpi, scan:1200: done", self.run_.report())

    def test_a_scan_that_stops_early(self):
        for _ in range(2):
            for command, after in (("start", "started"), ("load", "loaded"), ("scan:cancel", "scan stopped"), ("quit", "warm, holder")):
                result = self.drive("cancel", command)
                self.assertEqual((result["runs"][-1]["result"], result["stage"]["stage"]), ("done", after))
        self.assertEqual(result["status"], "check")
        for command in ("scan:1200", "scan:3600", "infrared", "scan8200:600", "load", "strip:preview", "strip:frames"):
            self.assertTrue(command.startswith(drive.STOPPABLE))
        for command in ("start", "quit", "eject", "out", "start8200"):
            self.assertFalse(command.startswith(drive.STOPPABLE))

    def test_the_rounds_over_a_strip(self):
        for step, command, small in (("strip", "strip:preview", ["small-preview.raw"]), ("frames", "strip:frames", ["small-frame-1.raw", "small-preview.raw"]),
                                     ("six", "strip:six", ["small-frame-1.raw", "small-preview.raw"]), ("sweeps", "strip:sweeps", ["small-frame-1.raw", "small-preview.raw"])):
            for c in ("start", "load", command, "quit"):
                result = self.drive(step, c)
                self.assertEqual(result["runs"][-1]["result"], "done")
            self.assertEqual(result["status"], "check")
            scan = next(r for r in result["runs"] if r["command"] == command)
            self.assertEqual(sorted(s["file"] for s in scan["small"]), small)
            sent = {p.relative_to(self.run_.folder / scan["folder"]).as_posix() for p in self.run_._own() if scan["folder"] in p.parts}
            self.assertTrue({"strip.json", "preview/pass.json", *small} <= sent)
            self.assertFalse([p for p in sent if p.endswith(".raw") and not p.startswith("small-")])   # the scans stay

    def test_three_rounds_without_switching_off(self):
        for n in range(3):
            for command in ("start", "load", "quit"):
                result = self.drive("again", command)
            self.assertEqual(result["status"], "check" if n == 2 else "part")

    def test_a_command_from_the_wrong_place_sends_nothing(self):
        result = self.drive("moves", "load")   # the scanner is cold
        self.assertEqual((result["runs"][-1]["result"], result["status"]), ("refused", "part"))
        self.assertEqual(list(self.run_.folder.glob("own-*")), [])

    def test_a_command_that_stops_asks_for_an_answer(self):
        self.system.driver.stops = {"load"}
        self.assertEqual(self.drive("stuck", "out")["runs"][-1]["result"], "refused")   # no holder was left inside
        self.system.driver.stage = "cold, holder"
        for _ in range(2):   # an inch each time
            self.assertEqual(self.drive("stuck", "out")["runs"][-1]["after"], "brought out")
        self.system.driver.stage = "cold"
        self.drive("moves", "start")
        result = self.drive("moves", "load")
        self.assertEqual((result["runs"][-1]["result"], result["status"], result["stage"]["stage"]), ("stopped", "check", "other"))
        self.run_.answer("moves", True, "the holder went in and came out again")

    def test_the_file_holds_the_logs_and_small_copies_not_the_scans(self):
        for command in ("start", "load", "infrared", "quit"):
            self.drive("infrared", command)
        self.run_.pack([])
        self.wait(self.run_)
        self.assertEqual(self.run_.error, "")
        with zipfile.ZipFile(self.run_.data["archive"]["path"]) as z:
            names = [n.split("/", 1)[1] for n in z.namelist()]
        self.assertTrue(any(n.endswith("-infrared/small-infrared.raw") for n in names))
        self.assertTrue(any(n.endswith("-infrared/small-colour.raw") for n in names))
        self.assertTrue(any(n.endswith("-start/start.json") for n in names))
        self.assertEqual(sum(n.endswith(".log") for n in names), 4)
        self.assertFalse(any(n.endswith(("toggle.raw", "pass.raw")) for n in names))

    def test_the_small_copy(self):
        raw = self.home / "pass.raw"
        raw.write_bytes(b"".join(struct.pack("<3H", line, pixel, 7) for line in range(30) for pixel in range(26)))
        about = drive.small(raw, 26, self.home / "small.raw", first=1)
        self.assertEqual((about["pixels"], about["lines"], about["of_lines"]), (3, 3, 30))
        got = struct.unpack("<27H", (self.home / "small.raw").read_bytes())
        self.assertEqual(got[:9], (1, 0, 7, 1, 12, 7, 1, 24, 7))
        self.assertEqual(got[9], 13)


class TestThe8200i(TesterCase):
    """The trials on a made-up 8200i, and the recordings still wanted of one."""

    def setUp(self):
        super().setUp()
        self.system = Pretend(0x1825, seconds=0.05)
        self.run_ = self.fresh()
        self.run_.choose_scanner(0x1825)

    def drive(self, step, command):
        self.run_.drive(step, command)
        self.wait(self.run_)
        self.assertEqual(self.run_.error, "")
        return self.run_.data["results"][step]

    def test_the_trials(self):
        self.run_.choose_program(plan.OWN_PROGRAM["path"])
        steps = [s for s in self.run_.steps() if s.kind == "drive"]
        self.assertEqual([s.id for s in steps], ["state", "preview", "low", "cancel", "plain", "infrared"])
        for s in steps:
            for c in s.commands:
                self.assertTrue(c == "stage" or ("8200" in c and c in drive.NAMES and drive.GATE[c] in models.STEPS), c)
        self.assertEqual(self.drive("state", "stage")["stage"]["stage"], "not started")
        self.assertEqual(self.drive("preview", "scan8200:600")["runs"][-1]["result"], "refused")   # not started yet
        self.drive("preview", "start8200")
        result = self.drive("preview", "scan8200:600")
        self.assertEqual((result["status"], result["stage"]["stage"]), ("check", "ready"))
        self.assertEqual(result["runs"][-1]["small"][0]["lines"], 24)   # whole
        self.assertEqual(self.drive("low", "scan8200:1200")["status"], "check")   # no second start
        self.system.driver.stops = {"scan8200:3600"}
        result = self.drive("plain", "scan8200:3600")
        self.assertEqual((result["status"], result["stage"]["stage"]), ("check", "away"))
        self.assertIn("Scan at 3600 dpi, scan8200:3600: stopped", self.run_.report())

    def test_the_recordings_still_wanted(self):
        self.run_.choose_program("/Pretend/VueScan.app")
        self.assertEqual([s.id for s in self.run_.steps()][4:-1], ["state", "noholder", "killed", "killedstate", "recover"])
        self.assertEqual(self.drive("state", "stage")["status"], "done")
        by_hand = [s.id for s in plan.checks(plan.model(0x1825), "VueScan", True) if s.usual]
        self.assertEqual(by_hand, ["noholder", "killed", "recover"])
        self.assertNotIn("noholder", [s.id for s in plan.checks(plan.model(0x181F), "VueScan")])


class TestThe135i(TesterCase):
    def setUp(self):
        super().setUp()
        self.system = Pretend(0x1436, seconds=0.1)
        self.run_ = self.fresh()
        self.run_.choose_scanner(0x1436)
        self.run_.choose_program("/Pretend/QuickScan Plus.app")
        self.run_.choose_checks(["open", "plain", "infrared", "irpreview", "low", "buttons"], "")   # infrared is on record and no longer ticked by itself

    def record(self, step, *lines):
        self.system.lines = lines
        self.run_.record(step)
        self.wait(self.run_)
        self.assertEqual(self.run_.error, "")
        return self.run_.data["results"][step]

    def test_the_steps(self):
        def ids(program, usual=None):
            return [s.id for s in plan.checks(plan.model(0x1436), program) if usual is None or s.usual == usual]
        # ticked: what no owner has sent yet with that program; what is on record is offered unticked
        self.assertEqual(ids("VueScan", True), ["open", "plain", "irpreview", "lock"])
        self.assertEqual(ids("QuickScan Plus", True), ["open", "plain", "irpreview", "top", "panorama", "ladder", "empty", "cancel"])
        self.assertIn("infrared", ids("QuickScan Plus", False))
        self.assertNotIn("lock", ids("QuickScan Plus"))
        self.assertIn("bw", ids("QuickScan Plus", False))
        told = {s.id: s.infrared for s in plan.checks(plan.model(0x1436), "VueScan")}
        self.assertEqual((told["plain"], told["infrared"], told["bw"], told["open"]), (False, True, True, None))
        self.assertIn("Filter tab", " ".join(plan.checks(plan.model(0x1436), "VueScan")[2].todo))
        self.assertTrue(all(s.infrared is None for s in plan.checks(plan.model(0x181F), "VueScan")))   # only the 135i is read
        self.assertNotIn("SilverFast", str(plan.checks(plan.model(0x1436), "VueScan")))

    def test_a_scan_with_infrared_that_has_none_is_told(self):
        result = self.record("infrared")
        self.assertEqual((result["status"], result["infrared"]), ("check", {"toggle": 0, "separate": 0}))
        self.assertIn("Infrared did not switch on", result["warnings"][0])
        self.assertIn("Preference", result["warnings"][0])
        self.assertIn("Infrared did not switch on", self.run_.report())
        self.assertIn("| no |", self.run_.report())
        result = self.record("infrared", *TOGGLE)
        self.assertEqual(result["infrared"]["toggle"], 1)
        self.assertNotIn("warnings", result)
        self.assertIn("toggle 1", self.run_.report())

    def test_infrared_left_on_is_told(self):
        self.assertIn("Infrared was on", self.record("plain", *TOGGLE)["warnings"][0])
        self.assertNotIn("warnings", self.record("plain"))
        self.assertNotIn("infrared", self.record("buttons", *TOGGLE))


def usb(irp, device, endpoint, transfer, data=b"", back=0, stage=None, status=0):
    """A USBPcap packet in its pcap record."""
    length = 27 + (stage is not None)
    packet = pcap.HEADER.pack(length, irp, status, 0, back, 1, device, endpoint, transfer, len(data))
    packet += (bytes([stage]) if stage is not None else b"") + data
    return struct.pack("<IIII", 100, irp, len(packet), len(packet)) + packet


def descriptor(irp, device, vendor, product):
    body = bytes([18, 1]) + bytes(6) + struct.pack("<HH", vendor, product) + bytes(6)
    return usb(irp, device, 0x80, 2, b"\x80\x06\x00\x01\x00\x00\x12\x00", stage=0) + usb(irp, device, 0x80, 2, body, back=1, stage=3)


class TestMac(unittest.TestCase):
    def test_silverfast_is_neither_offered_nor_copied(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ("SilverFast 9", "VueScan"):
                Path(d, "Applications", f"{name}.app").mkdir(parents=True)
            mac = Mac(Path(d, "recorder"))
            with mock.patch("tools.tester.mac.Path.home", return_value=Path(d)):
                kinds = {p["kind"] for p in mac.programs()}
            self.assertIn("VueScan", kinds)
            self.assertNotIn("SilverFast", kinds)
            with self.assertRaisesRegex(Problem, "cannot be used for the test"):   # a test begun with an older tester
                mac.prepare({"path": f"{d}/Applications/SilverFast 9.app", "kind": "SilverFast", "version": "9"}, Path(d, "copies"))
            self.assertFalse(Path(d, "copies").exists())
            with self.assertRaisesRegex(Problem, "cannot be used for the test"):
                windows.Windows().prepare({"path": "SilverFast", "kind": "SilverFast", "version": "9"}, Path(d, "copies"))


class TestCopies(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.copies = self.home / "OptiScan Scanner Tester" / "programs"
        for key, name in (("aaa", "SilverFast 9"), ("bbb", "VueScan")):
            (self.copies / key / f"{name}.app" / "Contents").mkdir(parents=True)
            (self.copies / key / f"{name}.app" / "Contents" / "Info.plist").write_bytes(b"x" * 100)
        # what belongs to the installed programs and must never be touched
        self.theirs = [self.home / "Library/Preferences/LaserSoft Imaging/licence", self.home / "Library/Application Support/LaserSoft Imaging/x"]
        for path in self.theirs:
            path.parent.mkdir(parents=True)
            path.write_text("theirs")

    def test_leftovers_are_found_and_only_they_are_removed(self):
        mac = Mac(self.home / "recorder")
        self.assertEqual([(c["name"], c["kind"], c["bytes"]) for c in mac.leftovers(self.copies)], [("SilverFast 9", "SilverFast", 100), ("VueScan", "VueScan", 100)])
        self.assertEqual(mac.leftovers(self.home / "nothing"), [])
        outside = self.home / "outside"
        outside.mkdir()
        (outside / "kept.txt").write_text("x")
        try:
            (self.copies / "link").symlink_to(outside)
        except OSError:   # Windows without the right to make links
            pass
        with mock.patch("tools.tester.mac._run") as ran:
            mac.remove_copies(self.copies)
        self.assertEqual(list(self.copies.iterdir()), [])
        self.assertTrue((outside / "kept.txt").exists())
        self.assertTrue(all(p.read_text() == "theirs" for p in self.theirs))
        for call in ran.call_args_list:   # nothing but taking the copies off the list of applications
            self.assertEqual(call.args[1], "-u")
            self.assertTrue(str(call.args[2]).startswith(str(self.copies)))

    def test_the_page_removes_them_only_when_asked(self):
        run = Run(Mac(self.home / "recorder"), self.copies.parent, self.home)
        run.start()
        self.assertEqual(len(run.snapshot()["leftovers"]), 2)
        self.assertEqual(len(list(self.copies.iterdir())), 2)   # looking deletes nothing
        with mock.patch("tools.tester.mac._run"):
            run.remove_leftovers()
        self.assertEqual((run.snapshot()["leftovers"], list(self.copies.iterdir())), ([], []))

    def test_a_copy_lives_for_one_recording(self):
        app = self.home / "Applications" / "VueScan.app"
        (app / "Contents/MacOS").mkdir(parents=True)
        recorder = self.home / "libusbtrace-universal.dylib"
        recorder.write_bytes(b"recorder")

        def ran(*command):
            if command[0].endswith("ditto"):
                (Path(command[2]) / "Contents/MacOS").mkdir(parents=True)
                (Path(command[2]) / "Contents/MacOS/VueScan").write_text("program")
            return mock.Mock(returncode=0, stderr=b"")
        mac = Mac(recorder)
        old = self.copies.parent / "recorder" / recorder.name   # an older tester's, perhaps still in use
        old.parent.mkdir(parents=True, exist_ok=True)
        old.write_bytes(b"an older recorder")
        in_use = self.home / "in use"   # a second name of the same file: Windows deletes no file that is open
        os.link(old, in_use)
        with mock.patch("tools.tester.mac._run", side_effect=ran):
            binary = mac.prepare({"path": str(app), "kind": "VueScan", "version": "9"}, self.copies)
            self.assertTrue(binary.is_file() and self.copies in binary.parents)
            self.assertEqual(mac.injected, self.copies.parent / "recorder" / recorder.name)   # outside the downloaded application
            self.assertEqual((old.read_bytes(), in_use.read_bytes()), (b"recorder", b"an older recorder"))   # a new file, not written over
            self.assertEqual(len(list(self.copies.iterdir())), 3)   # the leftovers wait for the person's word
            mac.discard(self.copies)
        self.assertEqual(sorted(p.name for p in self.copies.iterdir()), ["aaa", "bbb"])
        self.assertFalse(binary.exists())


class TestPcap(unittest.TestCase):
    def convert(self, *records):
        with tempfile.TemporaryDirectory() as tmp:
            source, log = Path(tmp, "x.pcap"), Path(tmp, "x.log")
            source.write_bytes(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 1 << 24, 249) + b"".join(records))
            count = pcap.convert([source], log, 0x07B3, 0x1B00)
            return count, log.read_text(), Path(f"{log}.bulk").read_bytes(), measure(log)

    WRITE = b"\x40\x04\x83\x00\x00\x00\x02\x00"

    def test_only_the_scanner_is_kept(self):
        count, log, bulk, m = self.convert(
            descriptor(1, 5, 0x07B3, 0x1B00), descriptor(2, 6, 0x046D, 0xC31C),
            usb(3, 6, 0x81, 1, back=0), usb(3, 6, 0x81, 1, b"KEYSTROK", back=1),
            usb(4, 5, 0x00, 2, self.WRITE + b"\x01\x30", stage=0), usb(4, 5, 0x00, 2, back=1, stage=3),
            usb(5, 5, 0x81, 3), usb(5, 5, 0x81, 3, b"IMAGE", back=1),
            usb(6, 5, 0x02, 3, b"TABLE"), usb(6, 5, 0x02, 3, back=1),
            usb(7, 5, 0x83, 1), usb(7, 5, 0x83, 1, b"\x04", back=1),
            usb(8, 5, 0x83, 1), usb(8, 5, 0x83, 1, back=1, status=0xC0010000))
        self.assertIn("CTL OUT rt=40 rq=04 val=0083 idx=0000 len=2 ret=0 data=0130", log)
        self.assertEqual(bulk, b"IMAGETABLE\x04")
        self.assertNotIn(b"KEYSTROK".hex(), log)
        self.assertEqual((m["commands"], m["signals"], m["image_bytes"], m["errors"]), (2, 1, 5, 0))

    def test_an_address_taken_over_by_a_keyboard_is_dropped(self):
        _, log, bulk, _ = self.convert(descriptor(1, 5, 0x07B3, 0x1B00), descriptor(2, 5, 0x046D, 0xC31C),
                                       usb(3, 5, 0x81, 1), usb(3, 5, 0x81, 1, b"K", back=1))
        self.assertEqual((log.count("\n"), bulk), (2, b""))

    def test_without_a_descriptor_nothing_but_a_scanner_command_opens_an_address(self):
        _, log, bulk, _ = self.convert(
            usb(1, 5, 0x81, 3), usb(1, 5, 0x81, 3, b"BEFORE", back=1),
            usb(2, 5, 0x00, 2, self.WRITE + b"\x01\x30", stage=0), usb(2, 5, 0x00, 2, back=1, stage=3),
            usb(3, 5, 0x81, 3), usb(3, 5, 0x81, 3, b"AFTER", back=1))
        self.assertEqual(bulk, b"AFTER")

    def test_the_serial_number_is_left_out_and_a_cut_end_is_no_error(self):
        text = b"\x80\x06\x03\x03\x09\x04\xff\x00"
        _, log, _, _ = self.convert(descriptor(1, 5, 0x07B3, 0x1B00), usb(2, 5, 0x80, 2, text, stage=0),
                                    usb(2, 5, 0x80, 2, b"S3CRET", back=1, stage=3), b"\x00" * 9)
        self.assertNotIn(b"S3CRET".hex(), log)

    def test_what_the_recorder_lost_is_counted(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, log, lost = Path(tmp, "x.pcap"), Path(tmp, "x.log"), {}
            read = pcap.HEADER.pack(27, 5, 0, 0, 1, 1, 5, 0x81, 3, 4096) + b"TAIL"   # says 4096 bytes, holds 4
            source.write_bytes(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 1 << 24, 249) + descriptor(1, 5, 0x07B3, 0x1B00)
                               + usb(5, 5, 0x81, 3) + struct.pack("<IIII", 100, 5, len(read), len(read)) + read
                               + usb(6, 5, 0x81, 3) + usb(7, 5, 0x00, 2, self.WRITE + b"\x01\x30", stage=0) + b"\x00" * 9)
            pcap.convert([source], log, 0x07B3, 0x1B00, lost=lost)
            self.assertEqual(lost, {"cut": 1, "clipped": 1, "unanswered": 2})

    def test_another_file_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "x.pcap").write_bytes(b"\x0a\x0d\x0d\x0a" + bytes(40))
            with self.assertRaises(pcap.NotARecording):
                pcap.convert([Path(tmp, "x.pcap")], Path(tmp, "x.log"), 1, 2)


class TestWindows(TesterCase):
    def test_devices_and_hub(self):
        ids = ["USB\\VID_07B3&PID_1B00\\5&1", "USB\\VID_046D&PID_C31C\\6&2", "USB\\ROOT_HUB30\\4&1&0&0"]
        self.assertEqual([d["product"] for d in windows.devices_of(ids, lambda i: (0x100, "Film Scanner"))], [0x1B00])
        self.assertTrue(windows.same_hub(r"\??\USB#ROOT_HUB30#4&1&0&0#{f18a0e88}", ids[2]))
        self.assertFalse(windows.same_hub(r"\??\USB#ROOT_HUB30#4&9&0&0#{f18a0e88}", ids[2]))
        self.assertFalse(windows.same_hub("anything", ""))

    def test_the_raw_recording_is_deleted_also_when_it_cannot_be_read(self):
        log = self.home / "usb-x.log"
        for content, message in ((b"\x0a\x0d\x0d\x0a" + bytes(40), "cannot be read"),
                                 (struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 1 << 24, 249), "nothing of the scanner")):
            raw = windows.Windows.raw(log)
            raw.mkdir()
            (raw / "USBPcap1.pcap").write_bytes(content)
            with self.assertRaisesRegex(Problem, message):
                windows.Windows().finish(log, 0x1B00)
            self.assertFalse(raw.exists())

    def raw_recording(self, log):
        raw = windows.Windows.raw(log)
        raw.mkdir()
        (raw / "USBPcap1.pcap").write_bytes(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 1 << 24, 249) + descriptor(1, 5, 0x07B3, 0x1B00)
                                            + usb(4, 5, 0x00, 2, TestPcap.WRITE + b"\x01\x30", stage=0) + usb(4, 5, 0x00, 2, back=1, stage=3))
        return raw

    def test_a_full_disk_keeps_the_raw_recording_and_leaves_no_half_log(self):
        log = self.home / "usb-x.log"
        raw = self.raw_recording(log)
        with mock.patch("tools.tester.windows.shutil.disk_usage", return_value=mock.Mock(free=1000)):
            with self.assertRaisesRegex(Unread, "too full"):
                windows.Windows().finish(log, 0x1B00)
        self.assertTrue((raw / "USBPcap1.pcap").exists())
        self.assertFalse(log.exists())

        def fills(sources, log, *args, **more):
            log.write_text("half")
            Path(f"{log}.bulk").write_text("half")
            raise OSError(28, "No space left on device")
        with mock.patch("tools.tester.pcap.convert", side_effect=fills):
            with self.assertRaisesRegex(Unread, "Nothing is lost"):
                windows.Windows().finish(log, 0x1B00)
        self.assertTrue((raw / "USBPcap1.pcap").exists())
        self.assertEqual([p.name for p in self.home.glob("usb-*")], [])
        self.assertEqual(windows.Windows().finish(log, 0x1B00), {})   # with room again
        self.assertFalse(raw.exists())
        self.assertEqual(measure(log)["commands"], 2)

    def test_raw_recordings_of_every_test_are_swept_but_not_one_that_waits(self):
        left, waits = self.home / "test-1b00-1" / "raw-usb-1-plain", self.home / "test-1436-2" / "raw-usb-2-top"
        for folder in (left, waits):
            folder.mkdir(parents=True)
            (folder / "USBPcap1.pcap").write_text("keys of a keyboard")
        (left.parent / "usb-1-open.log").write_text("kept")
        self.assertEqual(windows.Windows().sweep(self.home, {waits}), 1)
        self.assertEqual((left.exists(), waits.exists(), (left.parent / "usb-1-open.log").exists()), (False, True, True))

    def test_why_a_recording_ended(self):
        here = windows.Windows()
        self.assertEqual(here.ended(mock.Mock(poll=lambda: 0)), "")
        self.assertIn("disk was almost full", here.ended(mock.Mock(poll=lambda: windows.DISK_LOW)))
        self.assertIn("USBPcap stopped", here.ended(mock.Mock(poll=lambda: windows.RECORDER_QUIT)))

    def test_by_hand(self):
        self.system = Pretend(0x1B00, seconds=0.2, windows=True)
        run = self.run_ = self.fresh()
        run.choose_scanner(0x1B00)
        run.choose_program("/Pretend/VueScan.app")
        self.assertIn("recorder", [s.id for s in run.steps()])
        run.recorder()   # the first time it opens the page
        self.assertNotIn("recorder", run.data["results"])
        run.recorder()
        self.assertEqual(run.data["results"]["recorder"]["status"], "done")
        self.assertIn("Finish the recording", " ".join(run.step("plain").todo))
        self.assertNotIn("Cmd", str(run.snapshot()["steps"]))
        run.record("plain")
        end = time.time() + 20   # the pretend program writes its 200 commands more slowly on Windows
        while (not run.log or measure(run.log)["commands"] < 200) and time.time() < end:
            time.sleep(0.05)
        time.sleep(0.3)
        self.assertEqual(run.busy, "record")   # it goes on until the person ends it
        run.stop()
        self.wait(run)
        self.assertEqual((run.data["results"]["plain"]["status"], run.data["results"]["plain"]["stopped"]), ("check", False))

    @unittest.skipUnless(sys.platform == "win32", "asks Windows itself")
    def test_on_windows(self):
        here = windows.Windows()
        self.assertEqual(here.devices(), [])
        self.assertEqual({p["kind"] for p in here.programs()}, {"QuickScan Plus", "VueScan"})
        self.assertEqual(here.running(), [])
        self.assertTrue(windows.desktop().is_dir())
        self.assertTrue(windows._present_ids() is not None and isinstance(windows._hubs(), dict))
        self.assertEqual(windows.record(self.home, 0), windows.NO_RECORDER)


class TestStart(TesterCase):
    def test_the_server_does_not_look_up_the_name_of_the_computer(self):
        with mock.patch("socket.getfqdn", side_effect=AssertionError("a name lookup")):
            server.make(self.fresh()).server_close()


class TestBuilds(unittest.TestCase):
    def test_the_windows_build_runs_for_main_too(self):
        text = (ROOT / ".github/workflows/tester.yml").read_text()
        self.assertIn("branches: [scanner-tester, main]", text)
        self.assertIn("tools/tester/**", text)

    def test_the_version_has_its_entry(self):
        self.assertIn(f"**{run_module.VERSION}**", (ROOT / "tools/tester/README.md").read_text())


class TestWindow(unittest.TestCase):
    def test_takes_the_mark_off_libraries_only(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ("a.dll", "b.txt"):
                Path(d, name).write_text("x")
                Path(d, f"{name}:Zone.Identifier").write_text("mark")
            entry.unblock(Path(d))
            entry.unblock(Path(d))   # nothing marked any more
            self.assertEqual(Path(d, "a.dll").read_text(), "x")
            self.assertFalse(Path(d, "a.dll:Zone.Identifier").exists())
            self.assertTrue(Path(d, "b.txt:Zone.Identifier").exists())

    def test_browser_waits_for_a_recording(self):
        run, box = mock.Mock(busy="record"), mock.Mock()
        def press(*args):
            if box.call_count == 2:
                run.busy = None
        box.side_effect = press
        with mock.patch("ctypes.windll", mock.Mock(user32=mock.Mock(MessageBoxW=box)), create=True):
            entry.in_browser(run, "http://127.0.0.1:1/")
        run.system.browse.assert_called_once_with("http://127.0.0.1:1/")
        self.assertEqual(box.call_count, 2)


class TestServer(TesterCase):
    def setUp(self):
        super().setUp()
        self.httpd = server.make(self.run_)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def ask(self, path, body=None, **headers):
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.url + path, data=data, headers={"Content-Type": "application/json", **headers})
        try:
            with urllib.request.urlopen(request) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_page_and_choice(self):
        for path in server.FILES:
            self.assertEqual(self.ask(path)[0], 200)
        code, body = self.ask("/api/scanner", {"product": 0x181F})
        self.assertEqual((code, json.loads(body)["scanner"]["name"]), (200, "OpticFilm 8300i"))

    def test_other_sites_are_refused(self):
        self.assertEqual(self.ask("/api/state", Host="evil.example")[0], 403)
        self.assertEqual(self.ask("/api/cycle", {}, Origin="http://evil.example")[0], 403)
        self.assertEqual(self.ask("/api/cycle", {}, **{"Content-Type": "text/plain"})[0], 403)

    def test_bad_requests_are_answered(self):
        self.assertEqual(self.ask("/api/scanner", {})[0], 400)
        self.assertEqual(self.ask("/api/record", {"step": "plain"})[0], 409)


if __name__ == "__main__":
    unittest.main()
