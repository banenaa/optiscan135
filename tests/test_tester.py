"""The scanner tester (tools/tester) on its made-up scanner: the steps, the recordings, the archive, the server."""

import json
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

from tools.tester import entry, pcap, plan, server, windows
from tools.tester.mac import Mac, Pretend, Problem, devices_of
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
