"""The 135i from the command line (optiscan/of135i.py): the stage is told from reads alone, a step is sent only
when the build was made to try it and the state is one a recording starts from, and every transfer of a step lands
in a log of the usbtrace format. The replays need the owner's recordings (local/owners/, not in the repository)."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from optiscan import models, of135i, runlog, usbio
from test_135i import BLACK, BLACK_FF, DARK_LINES, OPEN1, PLAIN1, WHITE, WHITE_LINES, CodesIo, recorded, requests
import struct
import trace_io
from trace_io import interrupts

TRIAL = {models.TRIAL_VARIABLE: "start,load,scan,quit,eject"}
COLD = {"gpio": 0x00, "037": 0x15, "031": 0xFF, "032": 0x03, "100": 0x00, "101": 0x40}
STARTED = {**COLD, "101": 0xD0, "100": 0xF0}
LOADED = {"gpio": 0x00, "037": 0x15, "031": 0xF7, "032": 0x05, "100": 0xF0, "101": 0xD8}
AFTER_SCAN = {**LOADED, "037": 0x35, "032": 0x95, "101": 0xF8}


class Stage(unittest.TestCase):
    def test_names(self):
        for state, name in (
            (COLD, "cold"), (STARTED, "started"), (LOADED, "loaded"), (AFTER_SCAN, "after scan"),
            ({**LOADED, "101": 0xDC}, "loaded"),                          # the lamp on
            ({**LOADED, "032": 0x1D}, "loaded"),                          # after the load that follows a warm start
            ({**AFTER_SCAN, "031": 0x77}, "warm, holder"),                # closed by the program, the holder at the slot
            ({**COLD, "037": 0x95, "031": 0x7F, "101": 0xD0}, "warm"),
            ({**LOADED, "031": 0xF7, "032": 0x1F, "101": 0xF8}, "started, holder"),
            ({**LOADED, "gpio": 0x01, "032": 0x07}, "started, holder in"),  # pushed in before the load was asked for
        ):
            self.assertEqual(of135i.stage(state)[0], name, state)

    def test_other(self):
        for state, words in (
            ({**LOADED, "101": 0xD9}, "motor is running"),
            ({**COLD, "101": 0x48}, "pull the holder out"),
            ({**LOADED, "100": 0xF3}, "idle scanner"),
            ({**LOADED, "032": 0x9D}, "on no recording"),
            ({**AFTER_SCAN, "031": 0x7F}, "not as the quit leaves"),
            ({**COLD, "037": 0x21}, "on no recording"),
        ):
            name, why = of135i.stage(state)
            self.assertEqual(name, "other", state)
            self.assertIn(words, why)


class Gate(unittest.TestCase):
    def test_steps_of_a_model(self):
        self.assertTrue(models.step_allowed(models.OF135, None, {}))
        self.assertFalse(models.step_allowed(models.OF135I, None, TRIAL))
        self.assertFalse(models.step_allowed(models.OF135I, "start", {}))
        self.assertTrue(models.step_allowed(models.OF135I, "start", {models.TRIAL_VARIABLE: "start"}))
        self.assertFalse(models.step_allowed(models.OF135I, "load", {models.TRIAL_VARIABLE: "start"}))
        self.assertEqual(models.trial_steps({models.TRIAL_VARIABLE: " start, flash ,"}), {"start"})
        self.assertEqual(models.PROVEN[models.OF135I.product_id], frozenset())  # nothing has run on a 135i

    def test_the_transport_refuses(self):
        io = usbio.UsbIo(SimpleNamespace(idProduct=models.OF135I.product_id, idVendor=models.VENDOR_ID))
        for step in (None, "start"):
            io.step = step
            with self.assertRaises(usbio.MotionRefused):
                io.control_out(0x83, 0, bytes([0x03, 0x00]))
            with self.assertRaises(usbio.MotionRefused):
                io.bulk_out(bytes(512))

    def test_no_step_without_the_trial(self):
        io = SimpleNamespace(model=models.OF135I)
        with tempfile.TemporaryDirectory() as d:
            run = of135i.Run(io, Path(d) / "run", environ={})
            for step in (run.start, lambda: run.load(1), run.scan, run.eject, run.quit):
                with self.assertRaises(of135i.Refused):
                    step()
            self.assertFalse((Path(d) / "run").exists())

    def test_no_scan_at_a_resolution_not_on_record(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(of135i.Refused):
                of135i.Run(SimpleNamespace(model=models.OF135I), Path(d), environ=TRIAL).scan(1800)


class StageIo(CodesIo):
    """A recording, plus what the transport has beyond it: the reads of the state (answered from `regs`, they are
    not the vendor's), the interrupt endpoint (the byte of the recording, at its time) and the opening calls."""

    def __init__(self, path, regs):
        super().__init__(path)
        self.regs, self.path, self.state_gpio, self.signals = dict(regs), path, 1, list(interrupts(path))

    def read_reg(self, reg, brequest=0xA0):
        return self.regs.get("%03x" % reg, 0)

    def read_gpio(self, brequest=0xA0):
        if self.state_gpio:
            self.state_gpio -= 1
            return self.regs["gpio"]
        return super().read_gpio(brequest)

    def read_interrupt(self, timeout_ms):
        self.seek(self.signals.pop(0))
        return 0x08

    def open_like_vendor(self):
        pass

    join = open_like_vendor


def outs(items):
    return [item[1:] for item in items if item[1] != "IN"]


@recorded
class StepsOnRecordings(unittest.TestCase):
    def test_start_and_load_are_logged_as_the_recording_has_them(self):
        with tempfile.TemporaryDirectory() as d:
            io = StageIo(OPEN1, COLD)
            run = of135i.Run(io, Path(d), io.sleep, io.clock, say=lambda text: None, environ=TRIAL)
            r = run.start()
            self.assertEqual((r["kind"], r["stopped"]), ("cold", None))
            io.regs.update(STARTED)
            io.state_gpio = 1
            # after the push the load reads the state the start left with a holder at the slot
            io.regs.update({"001": 0x22, "002": 0x78, "031": 0xF7, "032": 0x07, "101": 0xD8})
            io.regs.update({"032": 0x03, "101": 0xD0})  # what `stage` reads before the push

            def pushed(timeout_ms, read=io.read_interrupt):
                io.regs.update({"032": 0x07, "101": 0xD8})
                return read(timeout_ms)

            io.read_interrupt = pushed
            r = run.load(5)
            self.assertIsNone(r["stopped"])
            self.assertAlmostEqual(r["forward_seconds"], 1.6, delta=0.02)
            logs = sorted(Path(d).glob("usb-*.log"))
            self.assertEqual([p.name.split("-")[-1] for p in logs], ["load.log", "start.log"])
            logged = outs(trace_io.load(logs[1])) + outs(trace_io.load(logs[0]))
            recorded_items = trace_io.load(OPEN1)
            quit_at = max(i for i, item in enumerate(recorded_items) if item[1:] == ("OUT", 0x83, 0, bytes([0x03, 0x00])))
            self.assertEqual(logged, outs(recorded_items[:quit_at - 1]))
            report = json.loads((Path(d) / "load.json").read_text())
            self.assertEqual((report["step"], report["model"], report["before"]["101"]), ("load", "OpticFilm 135i", 0xD0))
            self.assertIn("NOTE step load", logs[0].read_text())
            self.assertEqual(len(Path(str(logs[0]) + ".bulk").read_bytes()), 4 * 512)  # the tables of the two moves

    def test_the_holder_pushed_in_before_the_load_is_asked_for(self):
        """An owner's scanner, 2026-12-19: the holder went in between the start and the load. The stage is read with
        the holder at the slot, the signal waits on the endpoint, and the load is the recording's."""
        with tempfile.TemporaryDirectory() as d:
            io = StageIo(OPEN1, COLD)
            run = of135i.Run(io, Path(d), io.sleep, io.clock, say=lambda text: None, environ=TRIAL)
            run.start()
            io.regs.update({**STARTED, "gpio": 0x01, "001": 0x22, "002": 0x78, "031": 0xF7, "032": 0x07, "101": 0xD8})
            io.state_gpio = 1
            self.assertEqual(of135i.stage(io.regs)[0], "started, holder in")
            r = run.load(5)
            self.assertIsNone(r["stopped"])
            logs = sorted(Path(d).glob("usb-*.log"))
            logged = outs(trace_io.load(logs[1])) + outs(trace_io.load(logs[0]))
            recorded_items = trace_io.load(OPEN1)
            quit_at = max(i for i, item in enumerate(recorded_items) if item[1:] == ("OUT", 0x83, 0, bytes([0x03, 0x00])))
            self.assertEqual(logged, outs(recorded_items[:quit_at - 1]))
            self.assertEqual(json.loads((Path(d) / "load.json").read_text())["before"]["101"], 0xD8)

    def test_a_state_no_recording_starts_from_sends_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            io = StageIo(OPEN1, LOADED)
            run = of135i.Run(io, Path(d), io.sleep, io.clock, say=lambda text: None, environ=TRIAL)
            with self.assertRaises(of135i.Refused) as raised:
                run.start()
            self.assertIn('reads as "loaded"', str(raised.exception))
            self.assertEqual(io.sent, [])

    def test_scan_writes_the_pass_and_its_log(self):
        with tempfile.TemporaryDirectory() as d:
            io = StageIo(PLAIN1, {**LOADED, "032": 0x1D})
            request = requests(io.items)[-1]
            io.seek(io.items[request - 6][0])
            lit = (30000,) * 3
            line = lambda pixels, black, white: b"".join(struct.pack("<HHH", *(black if i < 31 else white)) for i in range(pixels))
            block = lambda level: struct.pack("<HHH", *level) * (5256 * 128)
            io.image_data = [line(512, BLACK, lit), line(512, BLACK_FF, lit), line(5184, (0, 0, 0), WHITE),
                             line(512, BLACK, lit), line(512, BLACK_FF, lit), block(DARK_LINES), block(WHITE_LINES)]
            run = of135i.Run(io, Path(d), io.sleep, io.clock, say=lambda text: None, environ=TRIAL)
            r = run.scan(3600)
            self.assertEqual((r["lines"], r["of_lines"], r["stopped"]), (36219, 36219, None))
            self.assertEqual((Path(d) / "pass.raw").stat().st_size, 36219 * 5256 * 6)
            self.assertEqual(json.loads((Path(d) / "pass.json").read_text())["line_pixels"], 5256)
            self.assertTrue((Path(d) / "white-lines.bin").exists())
            log = trace_io.load(next(Path(d).glob("usb-*-scan.log")))
            self.assertEqual(sum(item[2] for item in log if item[1] == "BULKIN"), 36219 * 5256 * 6 + 2 * 128 * 5256 * 6 + 4 * 3072 + 31104)


class CommandLine(unittest.TestCase):
    def io(self, regs):
        return SimpleNamespace(model=models.OF135I, read_gpio=lambda rq: regs["gpio"], read_reg=lambda reg, rq: regs.get("%03x" % reg, 0))

    def test_stage_only_reads(self):
        said = []
        self.assertEqual(of135i.command(self.io(LOADED), SimpleNamespace(cmd="stage"), say=said.append), 0)
        self.assertEqual(said[-1], "stage: loaded")

    def test_what_is_not_written_and_what_is_not_tried(self):
        said = []
        self.assertEqual(of135i.command(self.io(LOADED), SimpleNamespace(cmd="prescan"), say=said.append), 7)
        self.assertIn("not written for an OpticFilm 135i", said[-1])
        with tempfile.TemporaryDirectory() as d:  # no trial named in the environment: nothing is sent
            for cmd in ("start", "load", "scan", "eject", "quit", "session"):
                said.clear()
                self.assertEqual(of135i.command(self.io(LOADED), SimpleNamespace(cmd=cmd, out=Path(d) / "run"), say=said.append), 7)
                self.assertIn("has not run on one yet", said[0])
            self.assertFalse((Path(d) / "run").exists())


class Log(unittest.TestCase):
    def test_lines_read_back_as_a_recording(self):
        class Io:
            model = models.OF135I
            step = None

            def control_in(self, value, index, length, brequest=0xA0):
                return b"\xd8\x55"

            def read_gpio(self, brequest=0x0C):
                return 0

            def read_interrupt(self, timeout_ms):
                return 0x08

            def control_out(self, value, index, data, **allow):
                if data == b"\x0f\x01" and not allow.get("allow_motor_start"):
                    raise usbio.MotionRefused("no")

            def bulk_out(self, data):
                pass

            def bulk_in(self, length, *timeout):
                return bytes(length)

        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "run.log"
            io = runlog.Logged(Io(), path, clock=iter(range(100)).__next__)
            io.step = "start"
            io.read_gpio(0xA0)
            io.control_in(0x18E, 0x0122, 2)
            io.control_out(0x83, 0, bytes([0x03, 0x00]))
            io.bulk_out(bytes(512))
            io.bulk_in(3072)
            io.read_interrupt(500)
            with self.assertRaises(usbio.MotionRefused):
                io.control_out(0x83, 0, bytes([0x0F, 0x01]))
            io.close()
            self.assertEqual([item[1:] for item in trace_io.load(path)], [
                ("IN", 0x8A, 0x26FE, b"\x00"), ("IN", 0x18E, 0x0122, b"\xd8\x55"), ("OUT", 0x83, 0, b"\x03\x00"),
                ("BULKOUT", 512), ("BULKIN", 3072)])
            self.assertEqual(len(interrupts(path)), 1)
            text = path.read_text()
            self.assertIn("NOTE failed: write val=0083 idx=0000 data=0f01: MotionRefused", text)
            self.assertNotIn("data=0f01\n", text.replace("NOTE failed: write val=0083 idx=0000 data=0f01", ""))


if __name__ == "__main__":
    unittest.main()
