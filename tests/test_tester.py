"""The scanner tester (tools/tester) on its made-up scanner: the steps, the recordings, the archive, the server."""

import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from unittest import mock

from tools.tester import plan, server
from tools.tester.mac import Pretend, Problem, devices_of
from tools.tester.run import Run, measure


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
        self.run_.choose_program("/Pretend/SilverFast.app")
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
