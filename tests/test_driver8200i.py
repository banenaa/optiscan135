"""The driver of the OpticFilm 8200i Ai (optiscan/driver8200i.py) on a made-up scanner that keeps the registers, moves a
carriage in its own time and makes lines of light; and against an owner's recording, whose lines it is given (skipped where
the recordings are not). No real scanner is needed, and none has run this."""

import array
import json
import sys
import tempfile
import unittest
from pathlib import Path

import usb.core

sys.path.insert(0, str(Path(__file__).parent))

from optiscan import afe, driver8200i as d, models, of8200i as m, shading, usbio  # noqa: E402
from optiscan.of135i import Refused, Stopped  # noqa: E402
from test_of8200i import LOGS, joined, recorded, scans  # noqa: E402

ALL = {models.TRIAL_VARIABLE: ",".join(d.STEP.values())}
REFERENCE, FRAME = 2300, 60


class FakeScanner:
    """Registers, a carriage (steps from home), a lamp, offsets and gains. Time passes when it is asked or waited for."""

    model = models.OF8200I

    def __init__(self, started=False):
        self.now, self.step, self.sent = 0.0, None, []
        self.regs = {r: 0 for r in range(0x200)}
        self.afe = {i: 0 for i in range(8)}
        self.at, self.run, self.bytes_due, self.signals, self.buffered = 0.0, None, 0, [], False
        self.no_signal = self.early = self.stuck = self.dead_lamp = self.no_home = False
        self.cut_after, self.gone_after = None, None    # bytes of the pass after which the data stops, the scanner goes
        self.furthest, self.passed, self.lamp = 0.0, 0, False
        self.sensor = 20    # steps from home at which the home sensor goes out
        if started:
            for op in m.power_on():
                self.control_out(op.value, op.index, op.data)
            self.sent.clear()

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self._pass(seconds)

    # the machine

    def _pass(self, seconds):
        self.now += seconds
        if not self.run:
            return
        kind, t0, start, end, speed = self.run
        travel = (self.now - t0) * speed
        if kind == "home":
            self.at = max(0.0, start - travel)
            if self.at == 0 and not self.no_home:
                self.run = None
                self.signals.append((self.now, 0x04))
            return
        self.at = min(end, start + travel)
        if kind == "feed" and start < REFERENCE <= self.at and not self.no_signal and not self.told:
            self.told = True
            self.signals.append((self.now, 0x04))
        self.furthest = max(self.furthest, self.at)
        if self.at >= end and kind == "feed":
            self.run = None

    def _start(self):
        r = self.regs
        reg02, feed, scan = r[0x02], r[0x3D] << 16 | r[0x3E] << 8 | r[0x3F], r[0x01] & 1
        self.told = False
        if reg02 == 0x18:
            self.run = ("feed", self.now, self.at, self.at + feed, 2400.0 if feed == m.REFERENCE_FEED else 11500.0)
            if self.stuck and feed > 1:
                self.run = ("feed", self.now, self.at, self.at + feed, 1e-9)
            if self.early:
                self.signals.append((self.now + 0.1, 0x04))
        elif scan:
            self.lines = r[0x25] << 16 | r[0x26] << 8 | r[0x27]
            self.width = ((r[0x86] << 8 | r[0x87]) - (r[0x83] << 8 | r[0x84])) * (r[0x2C] << 8 | r[0x2D]) * 6 // 7200
            self.bytes_due = self.lines * self.width * 6
            if reg02 & 0x10:
                self.run = ("scan", self.now, self.at, self.at + 14400 * self.lines * 6 // ((r[0x2C] << 8 | r[0x2D]) * 6), 2500.0)
        else:
            raise AssertionError("reg 0x0f without a feed or a scan")

    def status(self):
        s = 0xD0 & ~0x40 | (0 if self.bytes_due else 0x40)
        return s | (0x08 if self.at < self.sensor else 0) | (0x04 if self.lamp else 0) | (0x01 if self.run else 0) | (0x20 if not self.run else 0)

    def _line(self):
        """One line of the light: full at code-dependent gain; black moves 30 counts a code."""
        out = array.array("H")
        light = self.lamp or self.regs[0x37] & 4
        for x in range(self.width):
            for c in range(3):
                black = 1400 + 30 * afe.register_offset(self.afe[5 + c])
                lit = 20000 * (1 + self.afe[2 + c] / 30) * (1 + x % 7 / 100) if light and not self.dead_lamp and x > 60 else 0
                out.append(max(0, min(65535, int(black + lit))))
        return out.tobytes()

    # the transport

    def open_like_vendor(self): pass
    def join(self): pass
    def close(self): pass

    def read_gpio(self, brequest=0): return 0

    def read_reg(self, reg, brequest=0):
        self._pass(0.002)
        if self.gone_after == "now":
            raise usb.core.USBError("gone")
        return {0x100: 0x30, 0x101: self.status()}.get(reg, self.regs[reg])

    def control_in(self, value, index, length, brequest=0):
        return b"\x02"

    def read_interrupt(self, timeout_ms):
        end = self.now + timeout_ms / 1000
        while True:
            if self.signals and self.signals[0][0] <= self.now:
                return self.signals.pop(0)[1]
            if self.now >= end:
                return None
            self._pass(0.01)

    def bulk_out(self, data):
        self.sent.append(("bulk", bytes(data)))

    def control_out(self, value, index, data, allow_motor_start=False, allow_scan_start=False):
        usbio.check_no_motion(value, data, allow_motor_start, allow_scan_start)
        self.sent.append((value, index, bytes(data)))
        self._pass(0.0005)
        if value == 0x8D:
            self.bytes_due = 0
        if value != 0x83:
            return
        pairs = list(zip(data[0::2], data[1::2]))
        before02 = self.regs[0x02]
        for reg, v in pairs:
            self.regs[reg] = v
        if pairs[0][0] == 0x51:
            self.afe[pairs[0][1]] = pairs[1][1] << 8 | pairs[2][1]
        if 0x03 in dict(pairs):
            self.lamp = bool(self.regs[0x03] & 0x10) and not self.regs[0x37] & 4
        if dict(pairs).get(0x0F) == 1:
            self._start()
        elif self.run and self.run[0] != "home" and before02 & 0x10 and not self.regs[0x02] & 0x10:
            self.run = None      # motor power off
        elif dict(pairs).get(0x01, 1) & 1 == 0 and self.run and self.run[0] == "scan" and self.regs[0x02] & 0x30 != 0x30:
            self.run = None
        elif dict(pairs).get(0x01, 1) & 1 == 0 and self.run and self.run[0] == "scan":
            self.run = ("home", self.now, self.at, 0, 12000.0)

    def bulk_in(self, length, timeout_ms=0):
        size = min(length, self.bytes_due)
        if self.regs[0x02] == 0x30:
            self.passed += size
            if self.gone_after is not None and self.passed > self.gone_after:
                self.gone_after = "now"
                raise usb.core.USBError("gone")
            if self.cut_after is not None and self.passed > self.cut_after:
                raise usb.core.USBTimeoutError("timeout")
        if not size:
            raise usb.core.USBTimeoutError("timeout")
        self._pass(0.0002)
        self.bytes_due -= size
        line = self._line()
        return (line * (size // len(line) + 1))[:size]


class OnAMadeUpScanner(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        whole, d.WINDOWS = d.WINDOWS, {**d.WINDOWS, 600: m.PREVIEW._replace(lines=FRAME)}
        self.addCleanup(setattr, d, "WINDOWS", whole)

    def drive(self, io):
        return d.Run(io, self.out, io.sleep, io.clock, ALL)

    def moves(self, io):
        return [op for op in io.sent if op[0] == 0x83 and op[2][:2] == b"\x0f\x01"]

    def test_start_moves_nothing(self):
        io = FakeScanner()
        self.assertEqual(d.stage(d.read_state(io))[0], "not started")
        self.assertEqual(self.drive(io).start()["stage_after"], "ready")
        self.assertEqual(self.moves(io), [])

    def test_the_one_step_may_take_it_off_the_home_sensor(self):
        """An owner's scanner, 2026-12-20, and 2 of the program's 22 recorded starts."""
        io = FakeScanner(started=True)
        io.sensor = 1
        r = self.drive(io).scan(600)
        self.assertEqual((r["lines"], r["stage_after"]), (FRAME, "ready"))
        self.assertFalse([s for what, s in r["status"] if what == m.LINES_END][0] & 0x08)

    def test_scans(self):
        for infrared in (False, True):
            with self.subTest(infrared=infrared):
                io = FakeScanner(started=True)
                r = self.drive(io).scan(600, infrared=infrared)
                self.assertEqual((r["lines"], r["stage_after"]), (FRAME, "ready"))
                self.assertEqual((self.out / "pass.raw").stat().st_size, FRAME * 864 * 6)
                self.assertFalse(io.lamp or io.regs[0x37] & 4)
                self.assertEqual(self.drive(io).scan(600)["lines"], FRAME)   # and the next one from there

    def test_two_exposures(self):
        io = FakeScanner(started=True)
        r = self.drive(io).scan(600, exposure=2)
        self.assertEqual((r["lines"], r["stage_after"]), (FRAME, "ready"))
        period = int.from_bytes(bytes(io.regs[x] for x in (0x7D, 0x7E, 0x7F)), "big")
        self.assertEqual(period, 2 * m.LINE_PERIOD)
        self.assertEqual(json.loads((self.out / "pass.json").read_text())["exposure"], 2)

    def test_an_exposure_between_the_whole_ones(self):
        io = FakeScanner(started=True)
        self.assertEqual(self.drive(io).scan(600, exposure=1.8)["stage_after"], "ready")
        period = int.from_bytes(bytes(io.regs[x] for x in (0x7D, 0x7E, 0x7F)), "big")
        self.assertEqual((period, period % 16), (25200, 0))

    def test_exposures_out_of_reach_are_refused(self):
        self.assertEqual([m.longest_exposure(d) for d in (600, 1200, 3600, 7200)], [8, 8, 8, 4.6])
        for dpi, window in d.WINDOWS.items():  # every step period fits a motor table
            self.assertLessEqual(max(m.scan_table(window, m.longest_exposure(dpi))), 0xFFFF)
        for kwargs in ({"exposure": 0.9}, {"exposure": 8.1}, {"exposure": True}, {"exposure": 2, "infrared": True}):
            with self.subTest(**kwargs):
                io = FakeScanner(started=True)
                with self.assertRaises(Refused):
                    self.drive(io).scan(600, **kwargs)
                self.assertEqual(io.sent, [])

    def test_the_white_lines_end_before_the_arithmetic(self):
        io, seen, real = FakeScanner(started=True), [], d.Measured.add

        def add(measured, data):
            seen.append((len(measured.blocks) + 1, io.regs[0x01] & 1, bool(io.run)))
            return real(measured, data)
        self.addCleanup(setattr, d.Measured, "add", real)
        d.Measured.add = add
        self.drive(io).scan(600)
        self.assertEqual(seen, [(n, 0, False) for n in range(1, 8)])

    def test_refused_with_nothing_sent(self):
        away = FakeScanner(started=True)
        away.at = 500
        for io, environ in ((FakeScanner(), ALL), (away, ALL), (FakeScanner(started=True), {}),
                            (FakeScanner(started=True), {models.TRIAL_VARIABLE: "start,scan,infrared"})):
            with self.assertRaises(Refused):
                d.Run(io, self.out, io.sleep, io.clock, environ).scan(600)
            self.assertEqual(io.sent, [])

    def test_no_signal_at_the_reference(self):
        for trouble in ("no_signal", "early", "stuck"):
            with self.subTest(trouble):
                io = FakeScanner(started=True)
                setattr(io, trouble, True)
                with self.assertRaises(Stopped) as caught:
                    self.drive(io).scan(600)
                self.assertIn("04", str(caught.exception))
                self.assertIsNone(io.run)
                self.assertFalse(io.lamp)
                self.assertLess(io.furthest, 6000)
                self.assertFalse((self.out / "pass.raw").exists())

    def test_a_feed_that_does_not_end(self):
        io = FakeScanner(started=True)
        real = io._start

        def start():
            real()
            if io.run and io.run[0] == "feed" and io.run[3] - io.run[2] == m.PREVIEW.feed:
                io.run = (*io.run[:4], 1.0)
        io._start = start
        with self.assertRaises(Stopped) as caught:
            self.drive(io).scan(600)
        self.assertIn(m.FED, str(caught.exception))
        self.assertEqual(caught.exception.report["stage_after"], "away")
        self.assertIsNone(io.run)

    def test_no_light(self):
        io = FakeScanner(started=True)
        io.dead_lamp = True
        with self.assertRaises(Stopped):
            self.drive(io).scan(600)
        self.assertLessEqual(io.furthest, 1)

    def test_cancels(self):
        io = FakeScanner(started=True)
        r = self.drive(io).scan(600, stop_at=0.3)
        self.assertEqual((r["stage_after"], "cancelled" in r), ("ready", True))
        self.assertLess(r["lines"], FRAME)
        io = FakeScanner(started=True)
        r = self.drive(io).scan(600, cancelled=lambda: True)
        self.assertEqual((r["cancelled"], r["stage_after"], io.sent), ("cancelled before anything was sent", "ready", []))
        io, asked = FakeScanner(started=True), []
        r = self.drive(io).scan(600, cancelled=lambda: asked.append(1) or len(asked) > 1)   # pressed in the calibration
        self.assertEqual((r["cancelled"], r["stage_after"]), ("cancelled in the pass", "ready"))

    def test_the_data_stops(self):
        io = FakeScanner(started=True)
        io.cut_after = 100000
        with self.assertRaises(Stopped) as caught:
            self.drive(io).scan(600)
        self.assertIn("the data stopped", str(caught.exception))
        self.assertEqual(caught.exception.report["stage_after"], "ready")

    def test_the_scanner_goes(self):
        io = FakeScanner(started=True)
        io.gone_after = 100000
        with self.assertRaises(Stopped) as caught:
            self.drive(io).scan(600)
        self.assertIsNone(caught.exception.report["stage_after"])

    def test_the_carriage_does_not_come_home(self):
        io = FakeScanner(started=True)
        io.no_home = True
        with self.assertRaises(Stopped) as caught:
            self.drive(io).scan(600)
        self.assertIn(m.HOME, str(caught.exception))
        self.assertFalse(io.lamp)
        self.assertEqual(io.regs[0x02], 0x20)    # no motor power

    def test_only_its_driver_opens_it(self):
        self.assertNotIn(models.OF8200I.product_id, models.MODELS)
        self.assertNotEqual({s for s in models.STEPS if s.startswith("8200i")}, set())


@recorded
class OnTheRecordedLines(unittest.TestCase):
    def test_its_windows_are_recorded_ones(self):
        seen = {s.window for p in LOGS for s in scans(p) if s.shots and s.whole}
        self.assertLessEqual(set(d.WINDOWS.values()), seen)

    def test_it_sends_what_the_program_sent(self):
        (path,) = [p for p in LOGS if p.name.endswith("-infrared.log")]
        for scan in scans(path, images=True)[:2]:
            with self.subTest(infrared=scan.infrared), tempfile.TemporaryDirectory() as tmp:
                io, shots = FakeScanner(started=True), [bytes(s[3]) for s in scan.shots]
                if not shots[0]:
                    self.skipTest("the image data of the recordings is not unpacked")
                made = io.bulk_in

                def bulk_in(length, timeout_ms=0, shots=shots, io=io, made=made):
                    if io.regs[0x02] == 0x30:
                        return made(length)
                    data, shots[0] = shots[0][:length], shots[0][length:]
                    if not shots[0]:
                        shots.pop(0)
                        io.bytes_due = 0
                    return data
                io.bulk_in = bulk_in
                d.Run(io, Path(tmp), io.sleep, io.clock, ALL).scan(600, infrared=scan.infrared)
                first = next(i for i, op in enumerate(io.sent) if op[0] == 0x83 and op[2] == m._w(m.SCAN_TABLE[0]).data)
                ours, theirs = joined(io.sent[first:]), joined(scan.ops)
                ours = ours[: -1]   # reg 0x37 at the end
                tables = [i for i, op in enumerate(theirs[: len(ours)]) if op[0] == "bulk" and theirs[i - 1][2][:4] == shading.ADDRESS.to_bytes(4, "little")]
                self.assertEqual(len(tables), 2)
                for i, (a, b) in enumerate(zip(ours, theirs)):
                    if i not in tables:
                        self.assertEqual(a, b, f"transfer {i}")
                for i in tables:    # the program smooths the dark levels
                    a, b = shading.unpack(ours[i][1]), shading.unpack(theirs[i][1])
                    self.assertEqual([g for _, g in a], [g for _, g in b])
                    self.assertLess(max(abs(x - y) for (x, _), (y, _) in zip(a, b)), 700)


if __name__ == "__main__":
    unittest.main()
