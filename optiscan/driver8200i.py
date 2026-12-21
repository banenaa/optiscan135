"""The driver of the OpticFilm 8200i Ai (07b3:1825): sends the scan of optiscan/of8200i.py, works out the calibration on the
way, and stops the scanner when it does not answer as in the owner's recordings.

Written from recordings. On an owner's scanner the start and the first part of a scan, up to the dark lines, have run
(2026-12-20); no pass yet. Every command is a trial: it is sent only where the environment names its
step (models.step_allowed, OPTISCAN_TRIAL), which the scanner tester does for the one command the owner started
(tools/tester/drive.py).

    look     reads registers, writes nothing
    start    the block a program sends first; nothing moves
    scan     a whole scan; `stop_at` ends the pass early the way the recorded cancel does

When something is wrong:
- in a pass, the pass is ended as the recorded cancel ends it and the chip brings the carriage home;
- in another move, the motor is stopped the way the program stops it at the reference (reg 0x02 = 08, a feed of one
  step). The carriage then stands away from home and nothing here moves it: no recording shows a way back from there.
  Switching the scanner off and on does it (an owner's, 2026-12-20). The one step at the start of a scan is enough to take
  it off the home sensor now and then, in the program's recordings as in the first trial, so nothing ends on purpose there;
- after a USB failure the same is tried once; a scanner that is gone takes nothing more.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import usb.core

from . import afe, models, of8200i as m, runlog, shading
from .of135i import Refused, Stopped
from .sequence import (BREQUEST, BUFEMPTY, LOADER as HOME, MOTORENB, REG_STATUS, START, Aborted, Bulk, Cancelled, UsbFailed,
                       emergency_stop)
from .session import BulkIn, Wait, _w

STEP = {"start": "8200i-start", "scan": "8200i-scan", "infrared": "8200i-infrared"}
STARTS_FROM = {"8200i-start": ("not started",), "8200i-scan": ("ready",), "8200i-infrared": ("ready",)}
# registers that hold these values once `start` was sent, and through every scan
STARTED = {0x0B: 0x4C, 0x16: 0x27, 0x17: 0x0C, 0x30: 0x6F, 0x34: 0x80}
READ = (*STARTED, 0x01, 0x02, 0x03, 0x06, 0x31, 0x32, 0x33, 0x37, 0x100, 0x101)

# Limits in seconds; the recorded times stand beside the waits in of8200i.py
NO_START, DATA_LIMIT, END_LIMIT, STEP_LIMIT = 0.5, 2.0, 1.0, 0.5
REFERENCE_EARLY, REFERENCE_LATE = 0.6, 1.6   # an earlier 04 is not the reference; 1.6 s are some 3 mm past it
STOP_LIMIT, HOME_LIMIT = 0.5, 8.0
CHUNK = 1 << 18
DATA_TIMEOUT_MS = 5000
WINDOWS = {
    600: m.PREVIEW,
    1200: m.Window(1200, 410, 10370, 13524, 1147),
    3600: m.FRAME_3600,
    7200: m.FRAME_7200,
}


def feed_limit(steps: int) -> float:
    """Half as long again as the recorded feeds took (0.083 s for each thousand steps and 0.08 s to get up to speed)."""
    return 1.5 * (0.1 + steps * 0.083 / 1000)


def read_state(io) -> dict:
    state = {"gpio": io.read_gpio(BREQUEST)}
    state.update({"%03x" % reg: io.read_reg(reg, BREQUEST) for reg in READ})
    return state


def stage(state: dict) -> tuple[str, str]:
    """(name, why): "not started" (just switched on, or left by another program), "ready", "away" (the carriage not at
    home: nothing starts from there), "moving"."""
    if state["101"] & MOTORENB:
        return "moving", "the motor is running (reg 0x101 bit 0)"
    if any(state["%03x" % reg] != value for reg, value in STARTED.items()):
        return "not started", ""
    if not state["101"] & HOME:
        return "away", "the carriage is not at home (reg 0x101 = %02x)" % state["101"]
    return "ready", ""


def first_calibration(window: m.Window, infrared: bool) -> m.Calibration:
    """Stands in for what is not measured yet: the same transfers, none of them sent before its values are there."""
    none, table = (0, 0, 0), bytes(len(shading.pack([(0, 0)] * (window.pixels * 3))[0]))
    return m.Calibration(none, none, none, None if infrared else none, none, None if infrared else none, table, table)


def _pixels(data: bytes) -> list:
    values = memoryview(data).cast("H")
    return list(zip(values[0::3], values[1::3], values[2::3]))


def _rows(data: bytes, line_bytes: int) -> list:
    return [memoryview(data)[i: i + line_bytes].cast("H") for i in range(0, len(data), line_bytes)]


class Measured:
    """The calibration as it grows with each block read."""

    def __init__(self, window: m.Window, infrared: bool):
        self.window, self.infrared = window, infrared
        self.cal, self.blocks, self.spans, self.zeroed, self.dark = first_calibration(window, infrared), [], None, None, None

    def add(self, data: bytes) -> None:
        self.blocks.append(data)
        n, raw = len(self.blocks), lambda codes: tuple(afe.offset_register(c) for c in codes)
        if n == 2:
            self.cal = self.cal._replace(pre_offsets=raw(self._zero(0, 1)[0]))
        elif n == 3:
            gains = tuple(m.gain_codes(_pixels(data)))
            if max(gains) >= afe.GAIN_CODE_MAX:
                raise Aborted("no light in the white line: the gain codes come out as %s" % (gains,))
            self.cal = self.cal._replace(gains=gains, pass_gains=None if self.infrared else tuple(m.film_gains(gains)))
        elif n == 5:
            self.zeroed, self.spans = self._zero(3, 4)
            if self.infrared:
                dark, white = None, m.infrared_offsets(self.zeroed, self.spans)
            else:
                dark, white = m.film_offsets(self.zeroed, self.spans)
            self.cal = self.cal._replace(offsets=raw(self.zeroed), dark_offsets=None if dark is None else raw(dark), white_offsets=raw(white))
        elif n == 6:
            self.dark = shading.level(_rows(data, self.window.line_bytes))
            self.cal = self.cal._replace(dark_table=shading.pack(m.dark_entries(self.dark))[0])
        elif n == 7:
            white = shading.level(_rows(data, self.window.line_bytes))
            self.cal = self.cal._replace(final_table=shading.pack(m.final_entries(self.dark, white, self.infrared))[0])

    def _zero(self, low: int, high: int) -> tuple:
        offsets, spans = m.zero_offsets(_pixels(self.blocks[low]), _pixels(self.blocks[high]))
        if min(spans) < 1000:  # 2548-3840 in the recordings
            raise Aborted("the black level does not follow the offsets: spans %s" % (spans,))
        return offsets, spans


class Sender:
    """Sends lists of transfers and does what stands between them."""

    def __init__(self, io, sleep=time.sleep, clock=time.monotonic):
        self.io, self.sleep, self.clock = io, sleep, clock
        self.status: list = []
        self.where, self.reg02, self.in_pass, self.wrote = "before any write", 0, False, False

    def read(self, reg: int) -> int:
        value = self.io.read_reg(reg, BREQUEST)
        if reg == REG_STATUS and (not self.status or self.status[-1][1] != value):
            self.status.append((self.where, value))
        return value

    def write(self, op) -> None:
        motor = scan = False
        if op.value == 0x83:
            for reg, value in zip(op.data[0::2], op.data[1::2]):
                motor, scan = motor or (reg == 0x0F and value == 1), scan or (reg == 0x01 and bool(value & 1))
                if reg == 0x02:
                    self.reg02 = value
        self.wrote = True
        self.io.control_out(op.value, op.index, op.data, allow_motor_start=motor, allow_scan_start=scan)

    def until(self, what: str, limit: float, done) -> int:
        """Reads the status until `done(status)`; past the limit the run is aborted."""
        self.where, t0 = what, self.clock()
        while True:
            status = self.read(REG_STATUS)
            if done(status):
                return status
            if self.clock() - t0 > limit:
                raise Aborted("%s: not within %.1f s, reg 0x101 = %02x" % (what, limit, status))

    def uploaded(self) -> None:
        for _ in range(256):
            reply = self.io.control_in(0x8E, 0x0018, 1, BREQUEST)
            if reply and not reply[0] & 0x0C:
                break
        if reply != b"\x02":
            raise Aborted("%s: table upload answered %s" % (self.where, reply.hex()))

    def signal(self, early: float, late: float) -> None:
        """The carriage's 04 from the interrupt endpoint, counted from the start of the motor. A button's byte is passed over."""
        self.where, t0 = m.AT_REFERENCE, self.clock()
        while (left := late - (self.clock() - t0)) > 0:
            byte = self.io.read_interrupt(max(1, int(left * 1000)))
            if byte == m.REFERENCE_SIGNAL:
                if self.clock() - t0 < early:
                    raise Aborted("04 came %.2f s after the start, too early for the reference" % (self.clock() - t0))
                return
        raise Aborted("no 04 within %.1f s: the carriage did not report its reference" % late)

    def drain(self) -> None:
        for _ in range(16):
            if self.io.read_interrupt(20) is None:
                return
        raise Aborted("the interrupt endpoint does not fall silent")

    def wait(self, what: str, fed: int = 0) -> None:
        stopped = lambda s: not s & MOTORENB  # noqa: E731
        if what == m.DATA:
            self.until(what, DATA_LIMIT, lambda s: not s & BUFEMPTY)
        elif what == m.LINES_END:
            self.until(what, END_LIMIT, lambda s: not s & MOTORENB and not self.read(0x100) & 1)
        elif what == m.AFTER_WHITE:
            self.sleep(0.1)
        elif what == m.LAMP_DARK:
            self.sleep(0.3)
        elif what == m.AT_REFERENCE:
            self.signal(REFERENCE_EARLY, REFERENCE_LATE)
        elif what in (m.STOPPED, m.REFERENCE_STOP):
            self.until(what, STEP_LIMIT if what == m.STOPPED else STOP_LIMIT, stopped)
        elif what == m.FED:
            self.until(what, feed_limit(fed), stopped)
        elif what == m.HOME:
            self.until(what, HOME_LIMIT, lambda s: not s & MOTORENB and s & HOME)
            self.in_pass = False
        else:
            raise ValueError(what)

    def stop(self) -> None:
        for t in emergency_stop(self.reg02):
            self.write(t)

    def send(self, op, sink=None, fed: int = 0, last_upload: bool = True) -> None:
        if isinstance(op, Wait):
            self.wait(op.what, fed)
        elif isinstance(op, BulkIn):
            left = op.length
            while left:
                try:
                    data = self.io.bulk_in(min(CHUNK, left), DATA_TIMEOUT_MS)
                except usb.core.USBTimeoutError as e:
                    raise Aborted("the data stopped with %d of %d bytes to come" % (left, op.length)) from e
                left -= len(data)
                sink(data)
            reply = self.io.control_in(0x8E, 0x0018, 1, BREQUEST)
            if not reply:
                raise Aborted("no answer after the data")
        elif isinstance(op, Bulk):
            self.io.bulk_out(op.data)
            if last_upload:
                self.uploaded()
        else:
            self.write(op)


class Run:
    """One command on one scanner: the check of the state, the log, the files."""

    def __init__(self, io, out: Path, sleep=time.sleep, clock=time.monotonic, environ=None):
        self.io, self.out, self.sleep, self.clock, self.environ = io, Path(out), sleep, clock, environ

    def _run(self, step: str, work) -> dict:
        model = self.io.model
        if model.product_id != m.PRODUCT_ID:
            raise Refused("this is an %s, not an %s" % (model.name, m.NAME))
        if not models.step_allowed(model, step, self.environ):
            raise Refused(models.STEP_REFUSED % (model.name, step))
        self.out.mkdir(parents=True, exist_ok=True)
        log = runlog.Logged(self.io, self.out / time.strftime(f"usb-%Y%m%d-%H%M%S-{step}.log"), self.clock)
        try:
            before = read_state(log)
            name, why = stage(before)
            log.note("stage %s %s" % (name, why))
            if name not in STARTS_FROM[step]:
                raise Refused("the scanner reads as \"%s\"%s; this starts from %s" % (name, ": " + why if why else "", " or ".join(STARTS_FROM[step])))
            log.step = step
            sender, result, problem, t0 = Sender(log, self.sleep, self.clock), {}, None, self.clock()
            try:
                result = work(sender, before)
            except Cancelled as e:
                result, problem = {"cancelled": str(e)}, None
            except usb.core.USBError as e:
                problem = UsbFailed(f"USB error at '{sender.where}': {e}")
            except Aborted as e:
                problem = e
            if problem:
                log.note("stopped: %s" % problem)
            try:
                after = read_state(log)
            except Exception as e:  # the scanner gone: the files still say what happened
                after = {"error": str(e)}
            report = {"model": model.name, "step": step, "log": log.path.name, "before": before, "after": after,
                      "stage_after": stage(after)[0] if "error" not in after else None, "stopped": str(problem) if problem else None,
                      "wrote": sender.wrote, "seconds": round(self.clock() - t0, 3), "status": sender.status, **result}
            (self.out / f"{step}.json").write_text(json.dumps(report, indent=1))
        finally:
            self.io.step = None
            log.close()
        if problem:
            raise Stopped(str(problem), report)
        return report

    def start(self) -> dict:
        def work(sender, before):
            sender.io.open_like_vendor()
            sender.where = "the start"
            for op in m.power_on():
                sender.send(op)
            status = sender.read(REG_STATUS)
            if status & MOTORENB or not status & HOME:
                if status & MOTORENB:
                    sender.stop()
                raise Aborted("after the start reg 0x101 = %02x: the carriage is not at rest at home" % status)
            return {}
        return self._run(STEP["start"], work)

    def scan(self, dpi: int, infrared: bool = False, progress=None, cancelled=None, stop_at: float | None = None,
             exposure: float = 1) -> dict:
        """The recorded window at `dpi` into pass.raw. `stop_at`: the part of the pass after which it is cancelled;
        `cancelled()`: asked before the first write and during the pass: in between the
        carriage may stand just off its sensor, where only the end of a pass brings it home from.
        `exposure`: the line period times this, on the calibration of a single exposure, as VueScan's second pass of its
        multi-exposure does it (2, recorded at 1200 and in a crop at 3600, colour only; 4 on the Mac). Any number up to
        of8200i.longest_exposure; those that are not recorded have not run on a scanner."""
        if dpi not in WINDOWS:
            raise Refused(f"no window is set for {dpi} dpi: {', '.join(map(str, WINDOWS))} are")
        if not m.exposure_allowed(exposure, dpi):
            raise Refused(f"exposure {exposure}: from 1 to {m.longest_exposure(dpi)} at {dpi} dpi")
        if infrared and exposure != 1:
            raise Refused("an infrared scan has a single exposure in every recording")
        return self._scan(STEP["infrared" if infrared else "scan"], WINDOWS[dpi], infrared, progress, cancelled, stop_at, exposure)

    def _scan(self, step, window, infrared, progress=None, cancelled=None, stop_at=None, exposure=1) -> dict:
        m.check(window, exposure)
        measured, total, got = Measured(window, infrared), window.lines * window.line_bytes, [0]
        files: list = []

        def ask(what: str) -> None:
            if cancelled and cancelled():
                raise Cancelled(what)

        def image(data: bytes) -> None:
            if not files:
                files.append(open(self.out / "pass.raw", "wb"))
            files[0].write(data)
            got[0] += len(data)
            if progress:
                progress(got[0] / total)
            if got[0] < total:
                ask("cancelled in the pass")
                if stop_at is not None and got[0] >= stop_at * total:
                    raise Cancelled("ended on purpose")

        def work(sender, before):
            io = sender.io
            ask("cancelled before anything was sent")
            io.join()
            if before["037"] & 0x04 and not infrared:  # the infrared light of a scan that did not end
                sender.write(_w("037=%02x" % (before["037"] & ~0x04)))
            for op in m.wake(before["033"]):
                sender.send(op)
            i, block = 0, bytearray()
            ops = m.scan(window, measured.cal, exposure, infrared)
            try:
                while i < len(ops):
                    op, following = ops[i], ops[i + 1] if i + 1 < len(ops) else None
                    if op == START:
                        if isinstance(following, Wait) and following.what == m.AT_REFERENCE:
                            sender.drain()
                        sender.in_pass = sender.reg02 == 0x30
                    if isinstance(op, BulkIn) and not sender.in_pass:
                        block.clear()
                        sender.send(op, block.extend)
                    elif isinstance(op, Wait) and op.what == m.LINES_END:
                        # the arithmetic waits until the lines have ended: the carriage moves in the white ones
                        sender.send(op)
                        (self.out / ("lines-%d.bin" % (len(measured.blocks) + 1))).write_bytes(block)
                        measured.add(bytes(block))
                        ops = m.scan(window, measured.cal, exposure, infrared)  # the same transfers, with what is known now
                    else:
                        sender.send(op, image, window.feed, last_upload=not isinstance(following, Bulk))
                    i += 1
            except BaseException as e:
                sender.where, at = "the stop after: " + sender.where, sender.where
                try:
                    if sender.in_pass and at != m.HOME:
                        self._end_pass(sender, infrared)
                    else:
                        if sender.read(REG_STATUS) & MOTORENB:
                            sender.stop()
                        self._rest(sender)
                except (usb.core.USBError, Aborted) as worse:
                    raise Aborted("%s; and the stop failed: %s" % (e, worse)) from e
                raise
            else:
                sender.write(_w("037=%02x" % (sender.read(0x37) & ~0x04)))
            return {}

        try:
            result = self._run(step, work)
        finally:
            for f in files:
                f.close()
            if measured.blocks:
                cal = measured.cal
                (self.out / "pass.json").write_text(json.dumps({
                    "model": m.NAME, "dpi": window.dpi, "line_pixels": window.pixels, "lines": got[0] // window.line_bytes, "of_lines": window.lines,
                    "window": window._asdict(), "exposure": exposure, "infrared": infrared, "blocks": len(measured.blocks), "gains": cal.gains,
                    "pass_gains": cal.pass_gains, "offsets": cal.offsets, "dark_offsets": cal.dark_offsets, "white_offsets": cal.white_offsets,
                    "spans": measured.spans}, indent=1))
        return {**result, "lines": got[0] // window.line_bytes, "of_lines": window.lines}

    @staticmethod
    def _rest(sender) -> None:
        """The scan bit and the lamp off; nothing moves."""
        for line in ("001=22", "003=20", "003=10", "003=00"):
            sender.write(_w(line))

    @staticmethod
    def _end_pass(sender, infrared: bool) -> None:
        """The end of a pass that is cut short, and the way home; a motor that does not come home is stopped."""
        try:
            for op in m.pass_end(infrared, stopped=True):
                sender.send(op)
        except Aborted:
            if sender.read(REG_STATUS) & MOTORENB:
                sender.stop()
            raise
        sender.write(_w("037=%02x" % (sender.read(0x37) & ~0x04)))
