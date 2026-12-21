"""The vendor driver's holder load, step for step.

When the holder is pushed in until it stops, the scanner sends one byte, 0x08,
on its interrupt endpoint. The vendor waits 500 ms (config LoaderDelayTime) and
then makes two moves with the home sensor selected (reg 0x32 bit 1 low):

1. forward 6690 steps; the home sensor bit of reg 0x101 drops after 0.70 s
2. back with a step count far larger than needed (71490); the chip stops the
   motor by itself 0.12 s after the sensor bit returns, about 1.1 s in all

Written from the two recordings of a scan (captures/2026-12-06-usbtrace-3600
and 2026-12-07-full-strip-3600); tests/test_load.py replays both. In the second
the vendor switched the lamp on with the load and rewrote the whole register
table for it; `lamp_on` reproduces that, the default is the first recording.

The moves are made in the step of optiscan/moves.py (the vendor's half steps in
the replays, eighth steps in the commands; `--half-step-moves`): reg 0xa0, the
ramp 0xae/0xaf, the feed lengths and the tables change with it, nothing else.

Limits on the moves: the first must end within 3 s with the feed finished and
the sensor bit clear; in the second the sensor bit must be back within 1.25 s
and the motor off within 1.6 s (2.5 s and 3 s after the eject, where the holder
may stand deeper). Past a limit the motor stop is sent, which is
not verified on this scanner.

Run on the scanner once (2026-12-07), with the times of the recordings. It is
for a scanner left by the cold start with a holder (optiscan/start.py;
`after_start_problem` checks that) or, as the vendor driver does after its
eject, by the eject of optiscan/quit.py (`after_eject_problem`; written
2026-12-10: the eject ran, the load after it stopped on the way back once and was changed since, see "The eject
without the standby, and the next holder loaded" in docs/protocol.md).
"""

from __future__ import annotations

import time

from . import models, motor_tables, moves
from .sequence import (
    BUFEMPTY, FEEDFSH, HOME_SENSOR, LAMP, LOADER, LOADER_INTERRUPT, MOTORENB, PAUSE_AFTER_STOP,
    PWRBIT, REG31, REG32_135I_KEPT, REG_STATUS, SCANFSH, STATUS_IDLE, TABLE_ADDRESSES, Aborted, Sequence, differences, same_unit,
    unit_variants,
)
from .tables import BASE_REGS, EXT_REGS

INSERT_SIGNAL = 0x08       # first value of the config's ButtonID
PAUSE_AFTER_SIGNAL = 0.500  # LoaderDelayTime "500"

FORWARD_STEPS = 6690
BACK_STEPS = 71490
FORWARD_SECONDS, BACK_SECONDS = 1.666, 1.12  # in the recordings
FORWARD_LIMIT_SECONDS = 3.0
SENSOR_BACK_LIMIT_SECONDS = 1.25  # the sensor bit returned after 0.99 and 1.01 s
BACK_LIMIT_SECONDS = 1.6
# After the eject the holder may start deeper in than at the slot after the cold start: the eject leaves it half an
# inch out of the home sensor (3090 steps, about 0.8 s of a move) and it is pushed in from there. The vendor's load
# has no limit of its own on the way back (it waits 1.5 s for the motor and goes on, the chip stops the move at the
# home sensor); a load after the eject stopped 2026-12-10 23:04 with the sensor bit not back after 1.25 s. A guess
# from that one stop, not measured: the limits below give the way back 1.25 s more.
AFTER_EJECT_SENSOR_BACK_LIMIT_SECONDS = 2.5
AFTER_EJECT_BACK_LIMIT_SECONDS = 3.0

REG32, REG100 = 0x9F, 0xF0             # what these read with a holder in

# State the cold start leaves with a holder in: (0x01, 0x02, 0x03, 0x09, 0x31,
# 0x32, 0x100, 0x101), read on the scanner 2026-12-07. The GPIO read is not part
# of it: it is 01 while a byte waits unread on the interrupt endpoint, else 00.
AFTER_START = (0x22, 0x58, 0x00, 0x00, REG31, REG32, REG100, STATUS_IDLE)
AFTER_START_REGS = (0x01, 0x02, 0x03, 0x09, 0x31, 0x32, 0x100, 0x101)

# State the eject leaves (optiscan/quit.py, `eject`), with the holder pushed in again: as after the cold start but for
# reg 0x02 (18, the value of the eject's move; the load writes its own) and the feed-finished bit of the status (the
# move's). With the holder out the loader bit of the status is clear. From the quit read on the scanner 2026-12-07
# (0x01 = 22, 0x02 = 18, 0x32 = 9f, 0x101 = f8; 0x31 = 77 there, the standby the eject leaves out); read after an
# eject itself on 2026-12-10 (0x31 = f7, docs/protocol.md).
AFTER_EJECT = (0x22, 0x18, 0x00, 0x00, REG31, REG32, REG100, STATUS_IDLE | FEEDFSH)


def _steps(n: int) -> tuple:
    return ((0x3D, n >> 16), (0x3E, (n >> 8) & 0xFF), (0x3F, n & 0xFF))


def after_start_problem(state: tuple) -> str | None:
    """Reason not to send the load, or None if `state` (the values of
    AFTER_START_REGS) is what the cold start leaves with a holder in."""
    if state[-1] & MOTORENB:
        return "the motor is running (reg 0x101 bit 0)"
    if tuple(state) != AFTER_START:
        differ = differences(AFTER_START_REGS, state, AFTER_START)
        return "the scanner is not as the cold start with a holder leaves it: " + differ
    return None


def after_eject_problem(state: tuple, holder: bool | None = True) -> str | None:
    """Reason not to load, or None if `state` (the values of AFTER_START_REGS) is what the eject leaves: with the
    holder at the slot (`holder` True), out (False) or either (None). The button bits of reg 0x31 are let through,
    as after the cold start."""
    from .start import BUTTON_BITS
    want = list(AFTER_EJECT)
    got = list(state)
    i = AFTER_START_REGS.index(0x31)
    if got[i] | BUTTON_BITS == want[i]:
        got[i] = want[i]
    k = AFTER_START_REGS.index(0x101)
    if holder is None or holder is False:
        allowed = (want[k], want[k] & ~LOADER) if holder is None else (want[k] & ~LOADER,)
        if got[k] in allowed:
            got[k] = want[k]
    differ = differences(AFTER_START_REGS, got, want)
    return "the scanner is not as the eject leaves it: " + differ if differ else None


def holder_at_slot(io) -> bool:
    """Whether reg 0x101 has the loader's sensor on (a holder at the slot) and the motor off. Read only."""
    status = io.read_reg(REG_STATUS, 0xA0)
    return bool(status & LOADER) and not status & MOTORENB


class HolderPutBack:
    """The holder taken out of the slot and pushed in again, seen by reading reg 0x101 (f8, f0 with the holder out, f8),
    for a start that left the holder at the slot of a 135i that sends no byte for it (the third owner's). Its program
    saw the same in reg 0x32 (1f, 5b, 1f; two recordings) and loaded 0.5 s later, but bit 6 shows there only after its
    write 0x35 = bb, which is not ours. A holder that only stays at the slot is not one pushed in. Read only."""

    def __init__(self):
        self.out = False

    def __call__(self, io) -> bool:
        status = io.read_reg(REG_STATUS, 0xA0)
        if status & MOTORENB:
            return False
        if not status & LOADER:
            self.out = True
        return self.out and bool(status & LOADER)


def wait_for_insert(io, seconds: float, clock=time.monotonic, drop_others: bool = False, found=None) -> bool:
    """Wait for the insert signal on the interrupt endpoint. `io.read_interrupt`
    returns one byte, or None when nothing came in its timeout. Another byte
    stops the wait, as no recording has one; with `drop_others` (after the
    eject, where the person may press a button of the scanner) it is let pass.

    `found(io)` (a 135i: `holder_at_slot` after a start with no holder, `HolderPutBack` after one with the holder at the
    slot): asked whenever no byte came; true counts as the signal too. A
    third owner's 135i sent no byte for a holder pushed in, eleven times out of eleven; the vendor's program on it
    found the holder by reading (reg 0x32 there) and loaded 0.5 s later (docs/protocol.md, "Pins that differ from
    one 135i to another")."""
    end = clock() + seconds
    while clock() < end:
        got = io.read_interrupt(500)
        if got is None:
            if found and found(io):
                return True
            continue
        if got != INSERT_SIGNAL:
            if drop_others:
                continue
            raise Aborted(f"interrupt endpoint sent {got:02x}, the recordings have 08")
        return True
    return False


class Load(Sequence):
    def __init__(self, io, sleep=time.sleep, clock=time.monotonic, lamp_on: bool = False, after_eject: bool = False):
        super().__init__(io, sleep, clock)
        self.lamp_on = lamp_on
        # after the eject (after_eject_problem) the status has the feed-finished bit of the eject's move; the moves of
        # the load write their own registers, so nothing else differs
        self.idle_at_start = (STATUS_IDLE, STATUS_IDLE | FEEDFSH) if after_eject else (STATUS_IDLE,)
        if after_eject:
            self.sensor_back_limit, self.back_limit = AFTER_EJECT_SENSOR_BACK_LIMIT_SECONDS, AFTER_EJECT_BACK_LIMIT_SECONDS
        self.forward_seconds: float | None = None
        self.back_seconds: float | None = None
        self.sensor_back_seconds: float | None = None

    def steps(self) -> dict:
        self.expect(REG_STATUS, *self.idle_at_start)
        self.set_bit(HOME_SENSOR, False, REG32)
        self.where = "load"
        self.expect(0x100, REG100)
        self.expect(REG_STATUS, *self.idle_at_start)
        self._forward()
        self._back()
        self._lights()
        return {
            "forward_seconds": self.forward_seconds,
            "back_seconds": self.back_seconds,
            "sensor_back_seconds": self.sensor_back_seconds,
            "status": self.status,
        }

    def _registers(self) -> None:
        moves.prepare(self)
        feed = ((0x02, 0x18), *moves.ramp(), *moves.feed(FORWARD_STEPS))
        if not self.lamp_on:
            self.write(*feed)
            return
        # the whole table as the driver holds it by now: lamp on, the feed
        # values in place, reg 0x32 left out, 0xae/0xaf at the end
        changed = {0x03: 0x30, 0xA0: moves.reg_a0(), **dict(feed)}
        table = [(reg, changed.get(reg, value)) for reg, value in BASE_REGS if reg != 0x32]
        self.write(*table, *moves.ramp(), *EXT_REGS)

    def _upload_tables(self) -> None:
        table = moves.table(250)
        for address in TABLE_ADDRESSES:
            self.upload(address, table)

    def _forward(self) -> None:
        self.where = "load, forward"
        lamp = LAMP if self.lamp_on else 0
        self._registers()
        self._upload_tables()
        status, self.forward_seconds = self.run_motor(FORWARD_LIMIT_SECONDS)
        self._taken_in(status)
        left_sensor = PWRBIT | BUFEMPTY | FEEDFSH | SCANFSH | lamp  # 0xf0: feed finished, sensor bit clear
        if status != left_sensor:
            self.stop()
            raise Aborted(
                "load, forward: reg 0x101 is %02x after the move, the vendor traces have %02x"
                % (status, left_sensor)
            )
        self.sleep(PAUSE_AFTER_STOP)
        self.expect(REG_STATUS, left_sensor)

    def _taken_in(self, status: int) -> None:
        """A model's own word on a holder that did not go in (Load135i)."""

    def _back_registers(self) -> None:
        moves.prepare(self)
        self.write(
            (0x02, 0x1C), *moves.feed(BACK_STEPS), (0x7D, 0x00), (0x7E, 0x75), (0x7F, 0x30),
            (0x1C, 0x00), (0x8A, 0x00), (0x8B, 0x00), (0x8C, 0x00), (0x8D, 0x00), (0x8E, 0x00),
            (0x8F, 0x00), (0x90, 0x00), (0x91, 0x00), (0x92, 0x00), *moves.ramp(),
        )

    sensor_back_limit, back_limit = SENSOR_BACK_LIMIT_SECONDS, BACK_LIMIT_SECONDS  # the trial of optiscan/movetest.py has its own

    def _back(self) -> None:
        self.where = "load, back to the home sensor"
        lamp = LAMP if self.lamp_on else 0
        self._back_registers()
        self._upload_tables()

        def watch(status: int, seconds: float) -> str | None:
            if status & LOADER:
                if self.sensor_back_seconds is None:
                    self.sensor_back_seconds = seconds
            elif seconds > self.sensor_back_limit:
                return "the home sensor bit is not back after %.2f s (the move in took %.2f s)" % (self.sensor_back_limit, self.forward_seconds or 0)
            return None

        status, self.back_seconds = self.run_motor(self.back_limit, watch)
        self.idle_status = STATUS_IDLE | lamp
        if status != self.idle_status:
            self.stop()
            raise Aborted(
                "load, back: reg 0x101 is %02x after the move, the vendor traces have %02x"
                % (status, self.idle_status)
            )
        self.sleep(PAUSE_AFTER_STOP)

    def _lights(self) -> None:
        self.where = "after the load"
        for pair in ((0x36, 0xFC), (0x3A, 0x00), (0x36, 0xFC), (0x33, 0x0E)):
            self.write(pair)
        self.expect(REG_STATUS, self.idle_status)
        self.expect(0x31, REG31)
        self.expect(0x31, REG31)
        self.expect(0x100, REG100)
        self.expect(REG_STATUS, self.idle_status)


# ---- the OpticFilm 135i ----
REG32_135I = 0x07  # reg 0x32 of a 135i started from power-on, with a holder at the slot
# State the 135i's cold start leaves once a holder is pushed in, in the order of AFTER_START_REGS. Read in the
# recordings: regs 0x32, 0x100 and 0x101 before the load, 0x31 after it. Regs 0x01, 0x02, 0x03 and 0x09 are what the
# start wrote last; no recording of a 135i reads them.
AFTER_START_135I = (0x22, 0x78, 0x00, 0x00, REG31, REG32_135I, REG100, STATUS_IDLE)
REG32_135I_WARM = 0x1F  # reg 0x32 after the start of a scanner the program had closed on, the holder at the slot
AFTER_WARM_START_135I = (0x22, 0x18, 0x00, 0x00, REG31, REG32_135I_WARM, REG100, STATUS_IDLE | FEEDFSH)
# Reg 0x02 after the start's move home (start.ColdStart135i._home_move), and the bits of reg 0x32 a session leaves
# set (sequence.REG32_135I_KEPT): a third unit, 2026-12-20. After the move home the program writes the way in as the long
# line it writes after the start-up move.
REG02_135I_MOVED_HOME = 0x1C
REG02_135I_STOPPED = 0x08  # after a load that did not take the holder: the motor stop took the power bit off the 18
_VENDOR_RAMP = ((0xAE, 0x00), (0xAF, 0xFF))


def after_start_problem_135i(state: tuple, warm: bool = False, again: bool = False) -> str | None:
    """Reason not to load a 135i, or None if `state` (the values of AFTER_START_REGS) is what its start leaves
    with the holder pushed in afterwards; `warm`: the start with the start-up move (start.ColdStart135i). `again`:
    what a load that did not take the holder leaves, with the loader's sensor selected again (LoaderSensor135i)."""
    if state[-1] & MOTORENB:
        return "the motor is running (reg 0x101 bit 0)"
    i = AFTER_START_REGS.index(0x31)
    if same_unit(0x31, state[i], REG31):  # the pins of the unit (sequence.UNIT_PINS)
        state = (*state[:i], REG31, *state[i + 1:])
    if not warm:
        i, j = AFTER_START_REGS.index(0x32), AFTER_START_REGS.index(0x02)
        if state[i] == REG32_135I | REG32_135I_KEPT:
            state = (*state[:i], REG32_135I, *state[i + 1:])
        if state[j] == REG02_135I_MOVED_HOME:
            state = (*state[:j], AFTER_START_135I[j], *state[j + 1:])
    if again and (state[-1] & ~FEEDFSH, state[1]) == (STATUS_IDLE, REG02_135I_STOPPED):
        i, want = AFTER_START_REGS.index(0x32), AFTER_WARM_START_135I  # reg 0x32 passes as 07 or 1f (REG32_135I_KEPT)
        state = (state[0], want[1], *state[2:i], want[i] if state[i] == REG32_135I else state[i], *state[i + 1:-1], want[-1])
        warm = True
    differ = differences(AFTER_START_REGS, state, AFTER_WARM_START_135I if warm else AFTER_START_135I)
    return "the scanner is not as the start and a holder pushed in leave it: " + differ if differ else None


NOT_TAKEN = ("load, forward: the rollers did not take the holder (reg 0x101 = f8 after the move). "
             "Push it in until it stops, hold it there and load it again")


class LoaderSensor135i(Sequence):
    """The loader's sensor selected again (reg 0x32 bit 1) after a load of a 135i that did not take the holder and
    left the home sensor selected: the one write every start and quit make with the motor off. Then the scanner tells
    when the holder is pushed in, and Load135i can be made `again`. Written 2026-12-21, never run."""

    def steps(self) -> dict:
        self.where = "the loader's sensor"
        self.expect(REG_STATUS, STATUS_IDLE)
        idle = REG32_135I & ~HOME_SENSOR[1]
        self.set_bit(HOME_SENSOR, True, (idle, idle | REG32_135I_KEPT))
        self.expect(REG_STATUS, STATUS_IDLE, STATUS_IDLE & ~LOADER)  # with a holder at the slot, or with none
        return {}


class Load135i(Load):
    """The load of a 135i after its cold start without a holder (`start.ColdStart135i`), as the vendor's driver
    made it when the holder was pushed in (two recordings from power-on, 2026-12-17 and 2026-12-18;
    tests/test_135i.py). The moves are the 135's (6690 half steps in, back to the home sensor) with the 135i's fast
    table; the registers of the way back go in another order, the writes after it are sent twice and the
    interrupt bit of reg 0x32 is written last. The moves are the vendor's half steps whatever optiscan/moves.py is
    set to: nothing else was ever sent to a 135i.

    Times in the recordings: in 1.60 and 1.61 s, back 1.03 and 1.15 s (the sensor bit back after 0.91 and 1.03 s),
    inside the 135's limits, which are kept. On an owner's scanner 14 of 18 went through (2026-12-21; `_taken_in`).

    `warm`: after the start of a scanner the program had closed on with the holder at the slot (the start-up
    move made; three recordings): reg 0x101 reads f8 and reg 0x32 1f before the moves, the registers of the way
    in are the long line of the way back, and after the four writes that follow the load the program only reads
    regs 0x31, 0x100 and 0x101. In three other recordings the program wrote a whole register table with the way
    in and switched the lamp on (as the 135's "lamp on with the load"); that form is not written.

    `moved`: after a start with no holder that made the move home (reg 0x02 = 1c): the way in is the long line.

    `again`: once more after a load whose rollers did not take the holder (NOT_TAKEN), the loader's sensor selected
    again (LoaderSensor135i): the warm load, from reg 0x101 = d8. On no recording and never run."""

    def __init__(self, io, sleep=time.sleep, clock=time.monotonic, warm: bool = False, moved: bool = False,
                 again: bool = False):
        super().__init__(io, sleep, clock)
        self.warm, self.moved, self.again = warm or again, moved, again

    def _taken_in(self, status: int) -> None:
        """The home sensor goes out 0.65 s into the move when the rollers have the holder. In the four loads of 18
        that failed on an owner's scanner (2026-12-21) it stayed on to the end: the holder had not moved."""
        if status == STATUS_IDLE | FEEDFSH:
            self.stop()
            raise Aborted(NOT_TAKEN)

    def steps(self) -> dict:
        before = STATUS_IDLE | FEEDFSH if self.warm and not self.again else STATUS_IDLE
        if self.again:  # the bit of the move that failed, whichever way the stop left it
            before = self.expect(REG_STATUS, STATUS_IDLE, STATUS_IDLE | FEEDFSH)
        else:
            self.expect(REG_STATUS, before)
        self.set_bit(HOME_SENSOR, False, REG32_135I_WARM if self.warm and not self.again else (REG32_135I, REG32_135I | REG32_135I_KEPT))
        self.where = "load"
        self.expect(0x100, REG100)
        self.expect(REG_STATUS, before)
        self._forward()
        self._back()
        self._lights()
        return {"forward_seconds": self.forward_seconds, "back_seconds": self.back_seconds,
                "sensor_back_seconds": self.sensor_back_seconds, "status": self.status}

    def _move_registers(self, reg02: int, steps: int) -> None:
        self.write(
            (0x1C, 0x00), (0x02, reg02), *_steps(steps), (0x7D, 0x00), (0x7E, 0x75), (0x7F, 0x30),
            (0x8A, 0x00), (0x8B, 0x00), (0x8C, 0x00), (0x8D, 0x00), (0x8E, 0x00), (0x8F, 0x00),
            (0x90, 0x00), (0x91, 0x00), (0x92, 0x00), *_VENDOR_RAMP,
        )

    def _registers(self) -> None:
        if self.warm or self.moved:
            self._move_registers(0x18, FORWARD_STEPS)
        else:
            self.write((0x02, 0x18), *_VENDOR_RAMP, *_steps(FORWARD_STEPS))

    def _back_registers(self) -> None:
        self._move_registers(0x1C, BACK_STEPS)

    def _upload_tables(self) -> None:
        table = motor_tables.pack(self.profile.start_table)
        for address in TABLE_ADDRESSES:
            self.upload(address, table)

    def _lights(self) -> None:
        self.where = "after the load"
        lights = ((0x36, 0xFC), (0x3A, 0x00), (0x36, 0xFC), (0x33, 0x0E))
        for pair in lights:
            self.write(pair)
        self.expect(0x31, *unit_variants(0x31, REG31))
        self.expect(0x100, REG100)
        self.expect(REG_STATUS, self.idle_status)
        if self.warm:
            return
        for pair in lights:
            self.write(pair)
        idle = REG32_135I & ~HOME_SENSOR[1]
        self.set_bit(LOADER_INTERRUPT, True, (idle, idle | REG32_135I_KEPT))


def load(io, sleep=time.sleep, clock=time.monotonic, lamp_on: bool = False, after_eject: bool = False,
         warm: bool = False) -> dict:
    if getattr(io, "model", models.OF135) is models.OF135I:
        if lamp_on or after_eject:
            raise Aborted("before any write: a 135i is loaded only as recorded, after its start")
        return Load135i(io, sleep, clock, warm).run()
    return Load(io, sleep, clock, lamp_on, after_eject).run()


def being_moved_135i(state: tuple) -> bool:
    """Whether `state` (AFTER_START_REGS) is that of a holder half-way into the slot of a started 135i: the motor off,
    the loader's sensor or bit 2 of reg 0x32 clear (reg 0x100 read 70 there)."""
    return not state[-1] & MOTORENB and (not state[-1] & LOADER or not state[AFTER_START_REGS.index(0x32)] & 0x04)
