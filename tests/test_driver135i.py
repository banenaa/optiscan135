"""The editor's driver for a 135i (optiscan/driver135i.py) on the model of tests/test_framescan.py: the preview
that leaves the holder at the far end, the frames from there, the files as the editor reads them, the gate and the
log. Never run on a 135i."""

import json
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from optiscan import driver, frames, framescan, models, moves, of135i, scan, session, strip135i, usbio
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
            said = json.loads((Path(folder) / "preview/pass.json").read_text())
            self.assertEqual(said["table_level"], list(scan.flat(models.OF135I)[1]))   # for app/scanner.py plan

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


class AStoppedScan(unittest.TestCase):
    """A whole scan of optiscan/of135i.py ended in its pass, on the model: as the vendor's program ends one
    (tests/test_135i.py, AStopInAPass). Never run on a 135i."""

    def scan(self, folder, **how):
        io = Scanner()
        run = of135i.Run(io, Path(folder), io.sleep, io.clock, say=lambda text: None, environ={models.TRIAL_VARIABLE: "scan,quit"})
        with mock.patch.dict(os.environ, {models.TRIAL_VARIABLE: "scan,quit"}):
            return io, run.scan(3600, **how)

    def test_ended_on_purpose(self):
        with tempfile.TemporaryDirectory() as folder:
            io, r = self.scan(folder, stop_at=0.25)
            self.assertEqual((r["cancelled"], r["stopped"]), ("ended on purpose", None))
            self.assertTrue(36219 / 4 <= r["lines"] < 36219 / 4 + 100)
            self.assertEqual((Path(folder) / "pass.raw").stat().st_size, r["lines"] * 5256 * 6)
            self.assertEqual(json.loads((Path(folder) / "pass.json").read_text())["lines"], r["lines"])
            self.assertEqual(json.loads((Path(folder) / "scan.json").read_text())["cancelled"], "ended on purpose")
            self.assertEqual(io.status() & 0x09, 0x08)   # home, the motor off

    def test_not_in_the_first_lines(self):
        with tempfile.TemporaryDirectory() as folder:
            _, r = self.scan(folder, cancelled=lambda: True)
            self.assertEqual(r["cancelled"], "ended at the person's wish")
            self.assertTrue(600 <= r["lines"] < 700)


class WithInfrared(Scanner):
    """The model with what it would give under the infrared light alone, and what each scan was lit by."""

    def start(self):
        before = len(self.passes), len(self.still)
        super().start()
        for made, n in ((self.passes, before[0]), (self.still, before[1])):
            for scan in made[n:]:
                scan.update(lamp=bool(self.regs[0x03] & 0x10), infrared=bool(self.regs[0x32] & 0x20))

    def bulk_in(self, length, timeout_ms=None):
        if not self.image_data and not self.passes and length == 5256 * 128 * 6 and self.regs[0x32] & 0x20:
            self.image_data = [struct.pack("<HHH", 45000, 36000, 42000) * (5256 * 128)]
        return super().bulk_in(length, timeout_ms)


class AnInfraredPassOfItsOwn(unittest.TestCase):
    def strip(self, folder, separate=True):
        io = WithInfrared()
        d = Driver135i.over(io, sleep=io.sleep, clock=io.clock)
        d._adopt()
        d.log_dir, d.infrared_separate = Path(folder) / "logs", separate
        return io, d

    def test_backward_over_the_strip_at_1200_after_the_preview(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, TRIAL):
            io, d = self.strip(folder)
            d.strip_preview(Path(folder) / "preview")
            lit = [s for s in io.still if s["infrared"]]
            self.assertEqual([(s["lamp"], s["lines"], s["lperiod"], s["shading"]) for s in lit], [(False, 128, 14000, False)])
            self.assertFalse(io.regs[0x32] & 0x20)                    # the light is off again for the white lines
            self.assertEqual((io.passes[0]["lamp"], io.passes[0]["infrared"]), (True, False))
            tables = io.tables

            lines = (d.strip_position - framescan.LEAST_FIRST_LINE) // 3
            whole = {"first_line": d.strip_position, "lines": lines, "exposure": 1, "here": True, "reverse": True,
                     "infrared": True, "dpi": 1200}
            out = Path(folder) / "infrared"
            r = d.strip_frames(out, [whole])
            self.assertEqual(r["lines"], lines)
            made = io.passes[-1]
            self.assertEqual((made["lamp"], made["infrared"], made["lines"], made["lperiod"]), (False, True, lines, 14000))
            self.assertEqual(io.tables, tables + 1)                    # the table of the infrared light
            self.assertEqual((io.regs[0x32] & 0x20, io.regs[0x03] & 0x10), (0, 0))
            self.assertTrue(io.status() & 0x08)                        # the chip brought the holder home
            self.assertEqual((out / "frame-1.raw").stat().st_size, lines * session.LINE_BYTES)
            about = json.loads((out / "frame-1.json").read_text())
            self.assertEqual((about["infrared"], about["dpi"], about["reverse"], about["lines"]), (True, 1200, True, lines))
            # a third of the lines of 3600 at the same line period: a third of the time
            self.assertAlmostEqual(lines * 14000 * 266e-9, 44.6, delta=0.5)

    def test_the_colour_after_it_gets_its_own_table_again(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, TRIAL):
            io, d = self.strip(folder)
            d.strip_preview(Path(folder) / "preview")
            at = d.strip_position
            infrared = {"first_line": at, "lines": 600, "exposure": 1, "here": True, "reverse": True, "infrared": True,
                        "dpi": 600, "stay": True}
            d.strip_frames(Path(folder) / "a", [infrared])
            tables = io.tables
            colour = {"first_line": at - 3600, "lines": 5500, "exposure": 2, "here": True, "reverse": True}
            d.strip_frames(Path(folder) / "b", [colour])
            self.assertEqual(io.tables, tables + 1)
            self.assertEqual([(p["lamp"], p["infrared"]) for p in io.passes], [(True, False), (False, True), (True, False)])

    def test_refused(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, TRIAL):
            io, d = self.strip(folder, separate=False)   # calibrated without the infrared light
            d.strip_preview(Path(folder) / "preview")
            self.assertEqual([s for s in io.still if s["infrared"]], [])
            base = {"first_line": d.strip_position, "lines": 600, "exposure": 1, "here": True, "reverse": True, "infrared": True}
            with self.assertRaises(driver.Refused) as refused:
                d.strip_frames(Path(folder) / "a", [{**base, "dpi": 1200}])
            self.assertIn("without the infrared light", str(refused.exception))
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, TRIAL):
            io, d = self.strip(folder)
            d.strip_preview(Path(folder) / "preview")
            with self.assertRaises(driver.Refused):
                d.strip_frames(Path(folder) / "a", [{**base, "dpi": 300}])   # not a resolution of an infrared pass
        from test_framescan import Model
        with self.assertRaises(ValueError) as no_light:   # the 135
            framescan.FramePasses(Model(), None, [{"first_line": 3338, "lines": 500, "exposure": 1, "infrared": True, "dpi": 1200}])
        self.assertIn("no infrared light", str(no_light.exception))


class RoundsOfTheTester(unittest.TestCase):
    """optiscan/strip135i.py: a round of the editor's passes as one command. Never run on a 135i."""

    def round_(self, folder, name, io=None, **how):
        io = io or (WithInfrared() if name == "infrared" else Scanner())
        with mock.patch.dict(os.environ, TRIAL):
            return io, strip135i.run(io, name, Path(folder) / "out", sleep=io.sleep, clock=io.clock, **how)

    def test_every_round_ends_where_the_quit_starts(self):
        for name in strip135i.ROUNDS:
            with self.subTest(name), tempfile.TemporaryDirectory() as folder:
                before, parts = (moves.select, moves.percent), []
                io, r = self.round_(folder, name, on_part=parts.append)
                self.assertIn(r["stage_after"], of135i.SCANNED)
                self.assertIn(r["stage_after"], of135i.STARTS_FROM["quit"])
                self.assertEqual(io.status() & 0x09, 0x08)     # home, the motor off
                self.assertEqual((moves.select, moves.percent), before)
                self.assertEqual(parts, sorted(parts))
                self.assertIsNone(io.step)
                self.assertEqual(r["cancelled"], "ended on purpose" if name == "cancel" else "")
                self.assertEqual(json.loads((Path(folder) / "out/strip.json").read_text())["stopped"], None)
                self.assertEqual(len(list((Path(folder) / "out").glob("usb-*.log"))), 1)

    def test_the_passes(self):
        with tempfile.TemporaryDirectory() as folder:
            _, r = self.round_(folder, "frames")
            made = [(p["exposure"], p.get("reverse", False)) for p in r["passes"] if not p.get("crossing")]
            self.assertEqual(made, [(2, True), (1, True), (2, False)])
            for p, (y0, y1) in zip([p for p in r["passes"] if not p.get("crossing")], [frames.WINDOWS[n][:2] for n in (4, 1, 1)]):
                self.assertTrue(p["at_line"] < y0 and p["at_line"] + p["lines"] + framescan.FAR_END_EARLY > y1)
            self.assertNotIn("stay", r["passes"][-1])          # the chip brings the holder home
        for name, order in (("six", [(6, 1, True), (5, 1, True), (4, 1, True), (3, 1, True), (2, 1, True), (1, 1, True)]),
                            ("sweeps", [(5, 1, True), (5, 2, False), (5, 4, True), (2, 1, True)])):
            with self.subTest(name), tempfile.TemporaryDirectory() as folder:
                _, r = self.round_(folder, name)
                numbers = [n for n, _ in strip135i.SWEEPS[name]]
                made = [p for p in r["passes"] if not p.get("crossing")]
                self.assertEqual([(numbers[p["frame"] - 1], p["exposure"], p.get("reverse", False)) for p in made], order)
                files = sorted(p.name for p in (Path(folder) / "out/frames").glob("frame-*.raw") if not p.name.endswith("-sensor.raw"))
                self.assertEqual(len(files), len(r["passes"]), files)   # the crossings too
        with tempfile.TemporaryDirectory() as folder:
            _, r = self.round_(folder, "infrared")
            self.assertEqual([p["dpi"] for p in r["passes"] if p.get("infrared")], [1800])

    def test_stopped_by_the_person_among_the_frames(self):
        with tempfile.TemporaryDirectory() as folder:
            seen = []
            io, r = self.round_(folder, "frames", on_part=seen.append, cancelled=lambda: seen[-1] > 0.6)
            self.assertEqual(r["cancelled"], "ended at the person's wish")
            self.assertEqual(io.status() & 0x09, 0x08)

    def test_nothing_from_elsewhere_or_without_the_trial(self):
        with tempfile.TemporaryDirectory() as folder:
            io = Scanner()
            with self.assertRaises(driver.Refused):
                strip135i.run(io, "preview", Path(folder) / "out", sleep=io.sleep, clock=io.clock)
            io.regs[0x32] = 0x44
            with self.assertRaises(driver.Refused):
                self.round_(folder, "preview", io)
            self.assertEqual(io.written, [])

    def test_a_plan_that_is_refused_brings_the_holder_home(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(strip135i, "plan", side_effect=ValueError("no such frame")):
            io = Scanner()
            with self.assertRaises(ValueError):
                self.round_(folder, "frames", io)
            self.assertEqual(io.status() & 0x09, 0x08)


class InfraredInTheEditorsScan(unittest.TestCase):
    """What app/scanner.py does with a 135i's infrared pass of its own: the plan, and the lines laid as infrared.raw."""

    FRAMES = [{"window": [20000, 25000, 939, 4430], "first_line": 19800, "lines": 5400, "sweep": [2], "number": 4},
              {"window": [25300, 30300, 939, 4430], "first_line": 25150, "lines": 5400, "sweep": [2], "number": 5}]

    def test_the_plan_has_one_infrared_pass_a_frame_after_the_colour(self):
        plan = framescan.from_where(self.FRAMES, framescan.far_end(), stay=True, infrared=1200)
        kinds = [("infrared" if p.get("infrared") else "crossing" if p.get("crossing") else "colour", p["frame"], bool(p.get("reverse")))
                 for p in plan]
        self.assertEqual(kinds[-4:], [("colour", 2, True), ("colour", 1, True), ("infrared", 1, False), ("infrared", 2, False)])
        colour = {p["frame"]: p for p in plan if p["pass_of_frame"] == 0}
        for p in plan:
            if p.get("infrared"):
                self.assertEqual((p["lines"] * 3, p["at_line"], p["dpi"], p["exposure"], p["pass_of_frame"], p["crossing"]),
                                 (colour[p["frame"]]["lines"], colour[p["frame"]]["at_line"], 1200, 1, -1, True))
        self.assertEqual([p for p in framescan.from_where(self.FRAMES, framescan.far_end(), stay=True) if p.get("infrared")], [])
        with self.assertRaises(ValueError):
            framescan.from_where(self.FRAMES, framescan.far_end(), infrared=700)

    def test_the_run_of_that_plan_and_the_file(self):
        import numpy as np
        sys.path.insert(0, str(Path(__file__).parent.parent / "app"))
        import scanner
        from optiscan.picture import infrared

        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, TRIAL):
            io = WithInfrared()
            d = Driver135i.over(io, sleep=io.sleep, clock=io.clock)
            d._adopt()
            d.log_dir, d.infrared_separate = Path(folder) / "logs", True
            d.strip_preview(Path(folder) / "preview")
            self.assertTrue(d.strip_infrared)
            plan = framescan.from_where(self.FRAMES[:1], d.strip_position, stay=True, infrared=1200)
            out = Path(folder) / "frames"
            d.strip_frames(out, plan)
            self.assertEqual([(p["lamp"], p["infrared"]) for p in io.passes[-2:]], [(True, False), (False, True)])
            n = next(i for i, p in enumerate(plan, 1) if p.get("infrared"))
            self.assertEqual((out / f"frame-{n}.raw").stat().st_size, plan[n - 1]["lines"] * session.LINE_BYTES)

            scanner.infrared_parts(out, plan, 5184)
            part = out / (scanner.INFRARED_PART % 1)
            lines = plan[n - 1]["lines"] * 3
            self.assertEqual(part.stat().st_size, lines * 5184 * 2)      # on the lines of the colour part
            np.full((lines, 5184), 7, "<u2").tofile(part)                 # the model's passes are empty: lines to tell by
            self.assertTrue(scanner.join_infrared(out, None, [19000], {1: 0}))
            self.assertFalse(part.exists())
            whole = session.pass_lines(3600)
            stored = infrared.stored(out, 5184, whole)
            self.assertEqual(stored.shape, (whole, 5184))
            self.assertEqual((int(stored[18999].max()), int(stored[19000 + lines].max())), (0, 0))
            self.assertTrue((stored[19000:19000 + lines] == 7).all())
            self.assertFalse(scanner.join_infrared(out, None, [19000], {}))  # no part left: nothing is written

    def test_lines_of_a_pass_put_on_the_picture(self):
        import numpy as np
        from optiscan.picture import infrared

        film = np.full((3000, 64), 52000, np.uint16)
        film[:360], film[2760:] = 900, 900                               # the holder's bars, as the infrared pass has them
        film[1500:1512, 30] = 20000                                      # a speck
        sent = np.zeros((1000, 64, 3), np.uint16)                        # at 1200: red 8 lines after blue, green 4
        for c, s in enumerate((8, 4, 0)):
            sent[s:, :, c] = film[::3][:1000 - s]
        one = infrared.of_pass(sent, (8, 4, 0), 3)
        self.assertEqual(one.shape, (3000, 64))
        self.assertTrue((one[1500:1512, 30] == 20000).all() and one[1497, 30] == 52000)
        self.assertTrue((infrared.of_pass(sent[::-1], (8, 4, 0), 3, backward=True) == one).all())
        colour = np.full((3000, 64, 3), 20000, np.uint16)
        colour[:300], colour[2700:] = 300, 300                           # the same bars 60 lines earlier in the colour
        self.assertEqual(infrared.along_shift(one, colour), 60)
        self.assertEqual(infrared.along_shift(one[400:2600], colour[400:2600]), 0)   # no bar in sight: left where it is

    def test_from_the_command_line(self):
        import numpy as np
        from optiscan import of135i

        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, TRIAL):
            io, said, out = WithInfrared(), [], Path(folder) / "run"
            self.assertEqual(of135i.infrared_pass(io, out, 1800, said.append, io.sleep, io.clock), 0)
            self.assertEqual([(p["lamp"], p["infrared"]) for p in io.passes], [(True, False), (False, True)])
            self.assertTrue(io.status() & 0x08)                        # home again
            about = json.loads((out / "infrared.json").read_text())
            self.assertEqual((about["dpi"], about["line_pixels"]), (1800, 5184))
            self.assertEqual((out / "infrared.raw").stat().st_size, about["lines"] * 5184 * 2)
            self.assertEqual(io.passes[-1]["lines"], about["lines"])
            self.assertIn("infrared: done", said[-2])
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {"OPTISCAN_TRIAL": ""}):
            io, said = WithInfrared(), []                              # no trial named: nothing is sent
            self.assertEqual(of135i.infrared_pass(io, Path(folder) / "run", 1800, said.append, io.sleep, io.clock), 7)
            self.assertEqual(io.passes, [])

    def test_a_chip_that_keeps_the_lamp_bit_with_the_lamp_off(self):
        class LampBitStays(WithInfrared):
            def status(self):
                return super().status() | (0x04 if self.regs[0x32] & 0x20 and self.place != 0 else 0)  # with the infrared light on, away from home

        for model, bit in ((WithInfrared, 0), (LampBitStays, 0x04)):
            with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, TRIAL):
                io = model()
                d = Driver135i.over(io, sleep=io.sleep, clock=io.clock)
                d._adopt()
                d.log_dir, d.infrared_separate = Path(folder) / "logs", True
                d.strip_preview(Path(folder) / "preview")
                whole = {"first_line": d.strip_position, "lines": 600, "exposure": 1, "here": True, "reverse": True,
                         "infrared": True, "dpi": 1800}
                r = d.strip_frames(Path(folder) / "infrared", [whole])
                self.assertEqual(r["passes"][-1]["status_lamp_off"] & 0x04, bit)

    def test_moved_across_by_the_edges_of_the_holders_window(self):
        import numpy as np
        from optiscan.picture import infrared

        x = np.arange(1024, dtype=np.float64)

        def picture(left, right, film):                                  # an edge two pixels wide at `left` and `right`
            line = film * np.clip((x - left) / 2 + 0.5, 0, 1) * np.clip((right - x) / 2 + 0.5, 0, 1) + 300
            return np.repeat(line[None], 1600, 0)

        ir = picture(200.0, 800.0, 52000).astype(np.uint16)
        ir[700:760] = 300                                                # a bar of the holder: not read
        colour = np.repeat(picture(199.4, 801.6, 20000)[:, :, None], 3, 2).astype(np.uint16)
        shifts = infrared.across_shifts(ir, colour)
        self.assertAlmostEqual(shifts[0][1], -0.6, delta=0.1)
        self.assertAlmostEqual(shifts[1][1], 1.6, delta=0.1)
        after = infrared.across_shifts(infrared.moved_across(ir, shifts), colour)
        self.assertLess(max(abs(after[0][1]), abs(after[1][1])), 0.1)
        self.assertIsNone(infrared.across_shifts(ir[:, 300:700], colour[:, 300:700]))   # no edge in sight: nothing moved
        self.assertIs(infrared.moved_across(ir, None), ir)

    def test_the_editor_moves_the_part_and_keeps_what_it_found(self):
        import numpy as np
        sys.path.insert(0, str(Path(__file__).parent.parent / "app"))
        import scanner

        x = np.arange(5184, dtype=np.float64)
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            for name, left, right, film, depth in ((scanner.INFRARED_PART % 1, 980.0, 4394.0, 52000, 1), ("part-1.raw", 979.4, 4395.6, 20000, 3)):
                line = film * np.clip((x - left) / 2 + 0.5, 0, 1) * np.clip((right - x) / 2 + 0.5, 0, 1) + 300
                np.repeat(np.repeat(line[None], 1200, 0)[:, :, None], depth, 2).astype("<u2").tofile(out / name)
            seen = scanner.infrared_across(out, 1, 5184, {1: 0})
            self.assertAlmostEqual(seen[1]["shifts"][1][1], 1.6, delta=0.1)
            self.assertEqual(json.loads((out / "infrared.json").read_text())["frames"]["1"]["late"], 0)
            again = scanner.infrared_across(out, 1, 5184, {1: 0})[1]["shifts"]   # the part was rewritten: it lies on the colour now
            self.assertLess(abs(again[1][1]), 0.1)


if __name__ == "__main__":
    unittest.main()
