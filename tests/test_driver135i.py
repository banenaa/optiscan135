"""The editor's driver for a 135i (optiscan/driver135i.py) on the model of tests/test_framescan.py: the preview
that leaves the holder at the far end, the frames from there, the files as the editor reads them, the gate and the
log. Never run on a 135i."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from optiscan import driver, framescan, models, session, usbio
from optiscan.driver135i import Driver135i, narrowed, widened
from test_framescan import Model135i

TRIAL = {models.TRIAL_VARIABLE: "preview,frames"}


class Scanner(Model135i):
    step = None

    def __init__(self):
        super().__init__()
        self.regs.update({0x37: 0x15, 0x31: 0xF7})

    def control_out(self, value, index, data, **allow):
        if not models.step_allowed(self.model, self.step):  # as usbio.UsbIo refuses
            raise usbio.MotionRefused(models.STEP_REFUSED % (self.model.name, self.step))
        super().control_out(value, index, data, **allow)

    def read_reg(self, reg, brequest=0xA0):
        value = self.control_in(0x8E | (reg & 0x100), (reg & 0xFF) << 8 | 0x22, 2)[0]
        return value | 0x77 if reg == 0x31 else value  # the low bits are inputs: f7 with a holder inside, whatever is written

    def read_gpio(self, brequest=0xA0):
        return 0

    def read_interrupt(self, timeout_ms):
        return None

    def join(self):
        pass


def made(folder):
    io = Scanner()
    d = Driver135i.over(io, sleep=io.sleep, clock=io.clock)
    d._adopt()
    d.log_dir = Path(folder) / "logs"
    return io, d


class Strip(unittest.TestCase):
    def test_preview_stays_then_the_frames_on_the_way_back(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, TRIAL):
            io, d = made(folder)
            self.assertEqual(d.stage()["stage"], "loaded")
            seen = []
            r = d.strip_preview(Path(folder) / "preview", on_data=lambda data: seen.append(len(data)))
            lines = session.pass_lines(300)
            self.assertEqual((r["away"], r["lines"], r["position"]), (True, lines, framescan.far_end()))
            self.assertEqual(Path(r["raw"]).stat().st_size, lines * session.LINE_BYTES)   # 5184 pixels a line
            self.assertEqual(sum(seen), lines * 2 * session.LINE_BYTES)                   # as two rows while it comes
            self.assertTrue(d.strip_open and d.strip_far)
            self.assertFalse(io.status() & 0x08)       # the holder is away from the home sensor
            self.assertEqual(io.passes[0]["lperiod"], 20992)
            self.assertEqual(io.step, None)            # nothing may be written between the calls
            self.assertEqual(io.regs[0x15], 0x80)      # the shutter bit cleared for the wait
            self.assertEqual(d.stage()["stage"], "other")

            frame = {"first_line": d.strip_position, "lines": 5500, "exposure": 3, "here": True, "reverse": True}
            out = Path(folder) / "frames"
            r = d.strip_frames(out, [frame])
            self.assertEqual((r["lines"], r["of_lines"]), (5500, 5500))
            self.assertEqual((out / "frame-1.raw").stat().st_size, 5500 * session.LINE_BYTES)
            self.assertFalse((out / "frame-1-sensor.raw").exists())
            about = json.loads((out / "frame-1.json").read_text())
            self.assertEqual((about["line_pixels"], about["lines"], about["reverse"]), (5184, 5500, True))
            self.assertFalse(d.strip_open)
            self.assertTrue(io.status() & 0x08)        # the chip brought the holder home
            self.assertEqual([p["lperiod"] for p in io.passes], [20992, 42000])
            self.assertEqual(io.moves, [])             # no idle move
            log = next((Path(folder) / "logs").rglob("usb-*-preview.log")).read_text()
            self.assertIn("NOTE step preview", log)
            self.assertIn("NOTE step frames", log)     # the run of the strip is one log
            with self.assertRaises(driver.Refused) as refused:  # the holder home after a run: a new one is a new session
                d.strip_preview(Path(folder) / "again")
            self.assertIn("one run of passes a session", str(refused.exception))

    def test_frames_from_the_home_sensor_and_the_holder_home_without_a_scan(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, TRIAL):
            io, d = made(folder)
            out = Path(folder) / "frames"
            passes = [{"first_line": 3338, "lines": 5549, "exposure": 2, "stay": True}]
            r = d.scan_frames(out, passes, sensor_speed=1, stay=True)
            self.assertEqual((out / "frame-1.raw").stat().st_size, 5549 * session.LINE_BYTES)
            self.assertTrue(d.strip_open)
            self.assertEqual(io.moves, [3338 * 2 - 510])
            d.strip_home()
            self.assertFalse(d.strip_open)
            self.assertTrue(io.status() & 0x08)

    def test_nothing_without_the_trial_and_what_is_not_written(self):
        with tempfile.TemporaryDirectory() as folder:
            io, d = made(folder)
            for call in (lambda: d.strip_preview(Path(folder) / "p"), lambda: d.start(), lambda: d.quit(), lambda: d.eject(),
                         lambda: d.load(1), lambda: d.scan_frames(Path(folder) / "f", [{"first_line": 3338, "lines": 500, "exposure": 2}])):
                with self.assertRaises(driver.Refused) as refused:
                    call()
                self.assertEqual(refused.exception.kind, "model")
            with mock.patch.dict(os.environ, TRIAL):
                for call in (lambda: d.scan(Path(folder) / "s"), lambda: d.out_move(), lambda: d.load(1, after_eject=True),
                             lambda: d.strip_frames(Path(folder) / "f", [], average=False),
                             lambda: d.scan_frames(Path(folder) / "f", [{"first_line": 3338, "lines": 500, "exposure": 2}], dpi=7200),
                             lambda: d.strip_preview(Path(folder) / "p", after_pass=True)):
                    with self.assertRaises(driver.Refused):
                        call()
            self.assertEqual(io.written, [])
            self.assertFalse(Path(folder, "p").exists())

    def test_the_driver_of_a_135i_is_made_on_connect(self):
        io = Scanner()
        d = driver.Driver(open_io=lambda: io, app_running=lambda: False)
        with mock.patch.object(driver, "collect", lambda io, rq: {}):
            d.connect()
        self.assertIsInstance(d, Driver135i)
        self.assertEqual(d.stage()["stage"], "loaded")

    def test_lines_widened_and_narrowed(self):
        import numpy as np

        line = np.arange(5256 * 3, dtype="<u2").reshape(1, 5256, 3)
        wide = np.frombuffer(widened(line.tobytes(), 5256), dtype="<u2").reshape(1, 10368, 3)
        self.assertTrue((wide[:, ::2] == line[:, :5184]).all() and (wide[:, 1::2] == line[:, :5184]).all())
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "sensor.raw"
            source.write_bytes(wide.tobytes() * 3)
            path = narrowed(source, Path(folder) / "frame-1.raw", {"dpi": 3600})
            self.assertEqual(path.read_bytes(), line[:, :5184].tobytes() * 3)


if __name__ == "__main__":
    unittest.main()
