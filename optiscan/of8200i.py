"""The OpticFilm 8200i Ai (07b3:1825): what a scan of it sends, as functions of the measured values.

Nothing here talks to a scanner: optiscan/driver8200i.py sends these lists, with its limits and stops. It is the same chip family as the 135 (the same registers, buffers, front end, shading table and
motor tables) in another machine: the holder is pushed by hand and a carriage moves inside, so the 135's moves
(start, load, quit, eject) must never be sent to it.

Written from one owner's recordings of VueScan 9.8.60 on Windows (GitHub issue 15, 2026-12-20; the logs in
recordings/). tests/test_of8200i.py rebuilds every whole scan of them from this module, transfer for transfer, and
works the codes and tables out of the recorded image data. docs/protocol.md, "The OpticFilm 8200i Ai", says what is
known, what the Mac program does otherwise, and what is missing for a driver.

A scan: the set-up table; a move of one step; five lines for offsets and gains and 128 dark lines with the motor still;
128 white lines while the carriage sets off from home (reg 0x101 bit 3 goes out); the carriage to its reference, where the interrupt endpoint gives 04 (REFERENCE_SIGNAL) and the
program stops the motor; the carriage to the top of the window; the pass; the chip brings the carriage back and 04
comes again. Infrared is a second scan of the same window with the lamp off and reg 0x37 bit 2 set.
"""

from __future__ import annotations

from typing import NamedTuple

from . import afe, motor_tables, shading
from .init import write_afe
from .session import BulkIn, Wait, _afe, _end_access, _read, _setup, _table, _upload_shading, _w, buffer_layout
from .sequence import START, Bulk, Write

NAME, PRODUCT_ID = "OpticFilm 8200i Ai", 0x1825
DPIS = (600, 1200, 1800, 2400, 3600, 7200)  # recorded passes
SENSOR_DPI = 7200
STEPS_PER_INCH = 14400                # of the carriage, in reg 0x3d-0x3f
LINE_PERIOD = 14000                   # regs 0x7d-0x7f; a longer exposure is a multiple
EXPOSURES = (1, 2)                    # recorded (VueScan's multi-exposure on Windows; 4 on the Mac)
LONGEST = 8                           # the longest a pass is asked for; between and above the recorded ones: not run yet
PERIOD_STEP = 16                      # ticks a line period is a multiple of, so that a line stays a whole number of step periods
TICK_NS = 400

REFERENCE_SIGNAL = 0x04               # interrupt endpoint 0x83: the carriage at its reference, or back there
BUTTONS = {0x40: "IntelliScan", 0x08: "QuickScan"}  # the same endpoint, one byte a press (the owner's order of pressing)
REFERENCE_FEED = 28292                # asked for, not reached: the signal ends it
LAST_STEP = 28292                     # no window may go past it
FIRST_PIXEL, LAST_PIXEL = 242, 10610  # the widest window recorded, in sensor pixels

# Calibration, worked out of the recorded lines: the rules of the 135's driver (optiscan/afe.py, shading.py) with
# these values. Codes and the gains of the table come out as recorded. VueScan smooths the dark levels along the line
# before it writes them; dark_entries does not.
BLACK_PIXELS = slice(19, 51)          # covered pixels of a short line
LINE_GAIN = (0xE000,) * 3             # level the gain codes aim the white line at, colour and infrared
DARK_LEVEL, WHITE_LEVEL = 0x500, 0x100  # black level asked for the dark lines, and added for the white ones and the pass
INFRARED_LEVEL = 0x800                # black level of an infrared scan, for the white lines and the pass
UNITY_GAIN = 0x2000                   # of the shading table (the 135: 0x4000)
PIXEL_GAIN = (66846, 66191, 66846)    # level the shading table aims white at: 1.02, 1.01, 1.02 of full scale
PIXEL_GAIN_INFRARED = (0x13000,) * 3
# After the white lines the colour gains are raised by a fixed factor. The recordings only bound it: red 1.064-1.084,
# green 1.089-1.107, blue 1.101-1.120; infrared keeps its gains.
FILM_GAIN = (1.07, 1.10, 1.12)

# step periods in ticks; the curves are the vendor's formula
FAST_TABLE = motor_tables.curve_table(TICK_NS, False, (30, 12000, 260), step_select=0)
REFERENCE_TABLE = motor_tables.curve_table(TICK_NS, False, (60, 2400, 360), step_select=0)
SCAN_CURVE = (30, 20000, 260)

SCAN_TABLE = (
    "001=22 002=78 004=02 005=48 006=f0 007=00 008=00 009=00 00a=40 00b=4c 00c=00 00d=00 011=00 012=04 013=08 014=01 015=80 016=27 017=0c 018=10 019=02 01a=00 01b=00 01c=20 01d=80 01e=20 01f=00 020=0c 021=00 022=1a 023=00 024=1a",
    "025=00 026=00 027=00 02b=20 02c=12 02d=c0 030=6f 031=00 032=22 034=80 035=2f 036=1c 037=c0 038=44 039=00 03a=00 03b=01 03c=ff 03d=00 03e=00 03f=01 04f=03 052=0b 053=0d 054=0f 055=01 056=05 057=07 05a=31 05b=79 05c=40 05e=1f",
    "05f=05 060=00 061=00 063=20 067=7f 068=7f 069=01 070=0a 071=0b 072=0c 073=0d 074=00 075=00 076=00 077=00 078=00 079=0f 07a=ff 07b=ff 07c=ff 07d=00 07e=36 07f=b0 080=00 081=22 082=00 083=01 084=18 085=00 086=00 087=00 093=00",
    "094=00 095=00 09d=08 0a0=12 0a4=00 0a5=20 0a6=00 0a7=00 0a8=00 0a9=00 0aa=00 0ab=30 0b8=00 0b9=38 0ba=00 0bd=00 0be=00 0bf=00 003=20 033=04",
)
AFE_REGS = ((0, 0xF8), (1, 0x80), (2, 0), (3, 0), (4, 0), (5, 0), (6, 0), (7, 0))
LAMP_LINES = ("003=00", "003=20", "003=20", "003=30", "003=20", "003=30")
CLOCK_BLOCK = buffer_layout(16)
NO_CHANNEL_PERIODS = "08a=00 08b=00 08c=00 08d=00 08e=00 08f=00 090=00 091=00 092=00"
SHORT_WINDOW = "082=00 083=00 084=40 085=00 086=02 087=40"
SHORT_PIXELS, LINE_PIXELS = 512, 10378
SHADING_LINES = 128


# What the sender waits for (session.Wait), and what the recordings show of it
DATA = "data in the buffer"
LINES_END = "the lines to end"                # regs 0x100 and 0x101, bit 0 out
AFTER_WHITE = "0.1 s after the white lines"
LAMP_DARK = "0.3 s for the light to go out"
STOPPED = "the one step to end"
AT_REFERENCE = "04, the carriage at its reference"  # 0.93-1.00 s after the start
REFERENCE_STOP = "the motor to stop at the reference"
FED = "the feed to end"                       # 1.17 s for 13124 steps, 1.70 s for 19512
HOME = "the carriage to come home"            # about 2 s; 1.3 s after the cancelled pass

# The first thing sent after the scanner is switched on and each time the program opens it; nothing moves. The program
# also keeps 34 bytes of its own in the scanner's memory (0x000fff00), which are not sent here.
POWER_ON = (
    "001=22 002=78 003=20 004=02 005=48 006=18 007=00 008=00 009=00 00a=40 00b=6c 00c=00 00d=00 011=00 012=04 013=08 014=01 015=80 016=27 017=0c 018=10 019=02 01a=00 01b=00 01c=00 01d=00 01e=10 01f=00 020=0c 021=00 022=1a 023=00",
    "024=1a 025=00 026=00 027=00 02b=20 02c=12 02d=c0 030=6f 031=00 032=22 033=04 034=80 035=2f 036=1c 037=c0 038=44 039=00 03a=00 03b=ff 03c=ff 03d=00 03e=00 03f=01 04f=03 052=07 053=09 054=0b 055=01 056=03 057=05 05a=12 05b=00",
    "05c=40 05e=1f 05f=05 060=00 061=00 063=20 067=7f 068=7f 069=01 070=01 071=02 072=03 073=04 074=00 075=00 076=00 077=00 078=00 079=0f 07a=ff 07b=ff 07c=ff 07d=00 07e=2a 07f=f8 080=00 081=22 082=00 083=01 084=18 085=00 086=00",
    "087=00 093=00 094=00 095=00 09d=08 0a0=12 0a4=00 0a5=20 0a6=00 0a7=00 0a8=00 0a9=00 0aa=00 0ab=30 0b8=00 0b9=38 0ba=00 0bd=00 0be=00 0bf=00",
)
LAMP_ON = ("003=20", "003=30", "003=20", "003=30")


class Window(NamedTuple):
    """The part of the film a scan takes: sensor pixels across, carriage steps from the reference along."""
    dpi: int
    first: int      # sensor pixels (7200 per inch)
    last: int
    feed: int       # steps from the reference to the first line
    lines: int

    @property
    def pixels(self) -> int:
        return (self.last - self.first) * self.dpi // SENSOR_DPI

    @property
    def line_bytes(self) -> int:
        return self.pixels * 6


# VueScan's windows: the preview, and the scans of the owner's frame
PREVIEW = Window(600, 242, 10610, 13124, 605)
FRAME_3600 = Window(3600, 410, 10370, 13524, 3439)
FRAME_7200 = Window(7200, 410, 10370, 13524, 6881)   # the owner's frame at 7200, as VueScan scanned it


class Calibration(NamedTuple):
    """What is worked out while calibrating; front-end codes as raw register values."""
    pre_offsets: tuple
    gains: tuple          # for the dark and white lines
    offsets: tuple        # black at zero
    dark_offsets: tuple | None   # for the dark lines; None (infrared): they keep `offsets`
    white_offsets: tuple
    pass_gains: tuple | None     # None (infrared): the pass keeps `gains`
    dark_table: bytes
    final_table: bytes


def line_period(exposure) -> int:
    """Ticks of a line of a pass at `exposure`."""
    return round(LINE_PERIOD * exposure / PERIOD_STEP) * PERIOD_STEP


def longest_exposure(dpi: int) -> float:
    """LONGEST, or less where a step of the carriage would take more ticks than a motor table holds (16 bits): 4.6 at
    7200 dpi, where a line is two steps and two line periods long."""
    turns = 2 if dpi > 3600 else 1
    return min(LONGEST, 10 * 0xFFFF * STEPS_PER_INCH // (LINE_PERIOD * dpi * turns) / 10)


def exposure_allowed(exposure, dpi: int) -> bool:
    return isinstance(exposure, (int, float)) and not isinstance(exposure, bool) and 1 <= exposure <= longest_exposure(dpi)


def check(window: Window, exposure: float = 1) -> None:
    """Raise unless the window lies where the recordings have been."""
    if window.dpi not in DPIS:
        raise ValueError(f"no recording has a pass at {window.dpi} dpi")
    if not exposure_allowed(exposure, window.dpi):
        raise ValueError(f"exposure must be a number from 1 to {longest_exposure(window.dpi)} at {window.dpi} dpi")
    if not FIRST_PIXEL <= window.first < window.last <= LAST_PIXEL or window.lines < 1:
        raise ValueError("the window lies outside the sensor pixels of the recordings")
    if (window.last - window.first) * window.dpi % SENSOR_DPI:
        raise ValueError("the window is not a whole number of pixels")
    travel = -(-window.lines * STEPS_PER_INCH // window.dpi)
    if window.feed < PREVIEW.feed or window.feed + travel > LAST_STEP:
        raise ValueError("the window lies outside the carriage's travel of the recordings")


def _hex(first: int, value: int, size: int) -> str:
    return " ".join("%03x=%02x" % (first + i, b) for i, b in enumerate(value.to_bytes(size, "big")))


def max_width(pixels: int, dpi: int) -> int:
    """MAXWD, regs 0x28-0x2a."""
    return 10851 + pixels // (2 if dpi >= 3600 else 4)


def _blocks(size: int) -> int:
    return max(1, -(-size // 0x2000))


def line_turns(window: Window, white: bool) -> int:
    """Line periods one line takes, less one (low bits of reg 0x1d): more when a line is too long to be sent in one.
    The recordings bound the limits: still lines fit up to 19920 bytes and not at 29880, a pass up to 29880."""
    if white:
        return max(0, -(-window.line_bytes // 19920) - 1)
    return 1 if window.line_bytes > 29880 else 0


def scan_table(window: Window, exposure: float = 1) -> tuple:
    """Step periods of the pass: up to the period at which the carriage goes one line in one line time."""
    period = line_period(exposure) * window.dpi * (line_turns(window, False) + 1) // STEPS_PER_INCH
    return motor_tables.curve_table(TICK_NS, False, SCAN_CURVE, step_select=0, slowest_period=period)


def still_table(window: Window) -> tuple:
    """Step periods for the white lines."""
    return motor_tables.curve_table(TICK_NS, False, SCAN_CURVE, step_select=0, slowest_period=3500 * (line_turns(window, True) + 1))


def _steps(table) -> int:
    return table.index(table[-1]) + 1


def _across(window: Window) -> str:
    return "080=00 081=40 082=00 %s 085=00 %s" % (_hex(0x83, window.first, 2), _hex(0x86, window.last, 2))


def _dpiset(window: Window) -> str:
    return _hex(0x2C, window.dpi // 6, 2)


def _width(window: Window) -> str:
    return _hex(0x28, max_width(window.pixels, window.dpi), 3)


def _clock() -> list:
    return [_w(t) for t in CLOCK_BLOCK]


def _shot(length: int, mode: str = "001=03", after: str = "001=02") -> list:
    return [_w(mode), START, Wait(DATA)] + _read(length) + ([Wait(AFTER_WHITE)] if mode == "001=23" else []) + [_w(after), Wait(LINES_END)]


def power_on() -> list:
    ops: list = [_w(t) for t in POWER_ON] + _end_access(0x0C) + [_w("00b=44"), _w("013=0f"), _w("00b=4c"), _w("003=10"), _w("003=00")]
    ops += [write_afe(addr, value) for addr, value in AFE_REGS]
    return ops + [_w("033=07"), _w("033=07"), _w("033=17"), _w("033=1f")]  # reg 0x33 read before each


def wake(reg33: int) -> list:
    """Between the program's idling and a scan: the lamp, and reg 0x33 from what it reads as."""
    first = reg33 | 0x10
    return _end_access(0x0C) + [_w(t) for t in LAMP_ON] + [_w("033=%02x" % first), _w("033=%02x" % (first | 0x08))]


def set_up(infrared: bool = False) -> list:
    """The registers of a scan, the front end at rest, the lamp, one step of the motor."""
    ops: list = _end_access(0x0C) + [_w(t) for t in SCAN_TABLE]
    ops += [write_afe(addr, value) for addr, value in AFE_REGS]
    ops += [_w(t) for t in LAMP_LINES]
    if infrared:  # reg 0x37 is read first; bit 7 is written as it reads (bit 2: the infrared light)
        ops += [_w("003=20"), _w("037=f4")]
    ops += [_w("002=18 0ae=00 0af=46 03d=00 03e=00 03f=01")]
    for address in motor_tables_fast():
        ops += _table(address, FAST_TABLE)
    return ops + [START, Wait(STOPPED)]


def motor_tables_fast() -> tuple:
    return 0x1000C000, 0x10010000


def motor_tables_scan() -> tuple:
    return 0x10000000, 0x10004000, 0x10008000


def _scan_tables(table) -> list:
    return [op for address in motor_tables_scan() for op in _table(address, table)]


def calibrate_front_end(window: Window, cal: Calibration) -> list:
    """Five single lines: offsets, gains, offsets again."""
    ops: list = []
    for address in motor_tables_scan():  # four bytes are announced, a block is sent
        ops += [_setup(address, 4, True), Bulk(motor_tables.pack((LINE_PERIOD, LINE_PERIOD)).ljust(512, b"\0"))]
    ops += _clock() + [_w("114=80"), _w("115=80")]
    ops += [_w("002=00 03d=00 03e=00 03f=01 07d=00 07e=36 07f=b0 01c=20 " + NO_CHANNEL_PERIODS
               + " 02c=04 02d=b0 080=00 081=40 " + SHORT_WINDOW + " 004=42 001=02 005=40 0a2=00 0a3=00"),
            _w("0a6=00 0a7=01 0a8=00 0a9=01 01d=80 0a4=00 0a5=01 0ac=00 0ad=01 00d=04 025=00 026=00 027=01 "
               + _hex(0x28, max_width(SHORT_PIXELS, window.dpi), 3) + " 02b=02")]
    short = SHORT_PIXELS * 6
    ops += _afe(2, (0, 0, 0)) + _afe(5, (afe.OFFSET_MIN_REF,) * 3)
    ops += [_w("00d=05"), _w("00d=05"), _w("00d=07")] + _shot(short)
    ops += _afe(5, (afe.OFFSET_MAX_REF,) * 3) + [_w("00d=07")] * 3 + _shot(short)
    ops += _afe(5, cal.pre_offsets) + _clock()
    ops += [_w("001=02 004=42 005=40 03d=00 03e=00 03f=01 0a6=00 0a7=01 0a8=00 0a9=01 02c=04 02d=b0 002=00 0a2=00 0a3=00 01d=80 "
               "0a4=00 0a5=01 0ac=00 0ad=01 080=00 081=40 082=00 083=00 084=40 085=00 086=28 087=ca 025=00 026=00 027=01 028=00"),
            _w(_hex(0x28, max_width(LINE_PIXELS, window.dpi), 3)[7:] + " 02b=17")]
    ops += _afe(2, (0, 0, 0)) + [_w("00d=07")] * 2 + _shot(LINE_PIXELS * 6)
    ops += _afe(2, cal.gains) + [_w(SHORT_WINDOW)] + _afe(5, (afe.OFFSET_MIN_REF,) * 3) + [_w("00d=07")] * 3 + _shot(short)
    ops += _afe(5, (afe.OFFSET_MAX_REF,) * 3) + [_w("00d=07")] * 3 + _shot(short)
    return ops + _afe(5, cal.offsets)


def calibrate_shading(window: Window, cal: Calibration, infrared: bool = False) -> list:
    """128 dark lines, their table, 128 white lines through it, the table of the pass."""
    block, turns = SHADING_LINES * window.line_bytes, "01d=%02x" % (0x80 | line_turns(window, True))
    ops: list = [_w("037=30" if infrared else "003=20"), Wait(LAMP_DARK)] + _clock()
    ops += [_w("001=02 004=42 005=40 03d=00 03e=00 03f=01 0a6=00 0a7=01 0a8=00 0a9=01 002=00 " + _across(window) + " " + _dpiset(window)
               + f" 0a2=00 0a3=01 {turns} 0ac=00 0ad=01 00d=07 0a4=00 0a5=01 025=00 026=00 027=80"),
            _w(_width(window) + " 02b=%02x" % _blocks(3 * window.line_bytes))]
    if cal.dark_offsets is not None:
        ops += _afe(5, cal.dark_offsets)
    ops += _shot(block) + _upload_shading(cal.dark_table) + [_w("037=b4" if infrared else "003=30")] + _afe(5, cal.white_offsets)
    ops += _clock()
    table = still_table(window)
    ops += _scan_tables(table)
    steps = _steps(table)
    buffers = _blocks(window.line_bytes * (2 if line_turns(window, True) else 1))
    ops += [_w("001=22 004=42 005=40 03d=00 03e=00 03f=01 0a6=00 0a7=01 0a8=00 0a9=01 " + _across(window) + " " + _dpiset(window)
               + f" 002=10 0a2=00 0a3=00 {turns} 0ac=00 0ad=01 00d=07 03b=00 01c=20 {_hex(0xA4, steps, 2)} 0aa=00"),
            _w(f"0ab={steps:02x} {_width(window)} 02b={buffers:02x} 025=00 026=00 027=80")]
    ops += _shot(block, mode="001=23", after="001=22") + _upload_shading(cal.final_table) + [_w("00a=40")]
    if cal.pass_gains is not None:
        ops += _afe(2, cal.pass_gains)
    return ops + _clock()


def _feed(table) -> list:
    return [op for address in motor_tables_fast() for op in _table(address, table)] + [START]


def to_window(window: Window, exposure: float = 1) -> list:
    """The carriage to its reference, then to the first line of the window."""
    steps, period = _steps(scan_table(window, exposure)), _hex(0x7D, line_period(exposure), 3)
    ops: list = [_w("03b=01 001=22 004=42 005=48 " + _hex(0x3D, REFERENCE_FEED, 3) + f" 0a6=00 0a7=00 0a8=00 0a9=00 {period} "
                    + _across(window) + " " + _dpiset(window) + " 01d=%02x 01c=20 " % (0x80 | line_turns(window, False))
                    + f"{_hex(0xA4, steps, 2)} {_hex(0xAA, steps, 2)} 002=18 0ae=00"), _w("0af=7f")]
    ops += _feed(REFERENCE_TABLE) + [Wait(AT_REFERENCE)]
    ops += [_w("002=08"), _w("03d=00 03e=00 03f=01"), Wait(REFERENCE_STOP), _w("002=18")]
    ops += [_w(_hex(0x3D, window.feed, 3) + f" 002=18 {period} 01c=20 {NO_CHANNEL_PERIODS} 0ae=00 0af=ff")]
    return ops + _feed(FAST_TABLE) + [Wait(FED)]


def image_pass(window: Window, exposure: float = 1, infrared: bool = False) -> list:
    """The pass, read in one request; then the chip takes the carriage back by itself (reg 0x02 = 30)."""
    table = scan_table(window, exposure)
    lines = (sum(table[: _steps(table)]) + line_period(exposure)) // line_period(exposure)
    lamp = _w("003=20" if infrared else "003=30")
    ops: list = _scan_tables(table) + [lamp]
    ops += [_w(f"002=30 03d=00 03e=00 03f=01 {_hex(0x7D, line_period(exposure), 3)} 01c=20 {NO_CHANNEL_PERIODS} 0ae=00 0af=ff 0ac=00 0ad=01 "
               f"00d=07 {_width(window)} 02b={_blocks(lines * window.line_bytes):02x} {_hex(0x25, window.lines, 3)} 005=40")]
    length = window.lines * window.line_bytes
    ops += [_w("001=23"), START, Wait(DATA), _setup(0x10000000, length, False)._replace(index=8), BulkIn(length)]
    return ops + pass_end(infrared)


def pass_end(infrared: bool = False, stopped: bool = False) -> list:
    """After the last line; `stopped`: after the read in which the person cancelled (one recording, colour)."""
    ops: list = [Write(0x8D, 0, b"\x00")] if stopped else []
    ops += [_w("003=00"), _w("003=20")] if infrared else []
    ops += [_w("003=30"), _w("003=20"), _w("001=22"), _w("002=30"), _w("003=10"), _w("003=00")]
    return ops + [Wait(HOME)]


def scan(window: Window, cal: Calibration, exposure: float = 1, infrared: bool = False) -> list:
    """A whole scan, as recorded; the registers a program reads before it writes them back (0x33, 0x37) aside."""
    check(window, exposure)
    return (set_up(infrared) + calibrate_front_end(window, cal) + calibrate_shading(window, cal, infrared)
            + to_window(window, exposure) + image_pass(window, exposure, infrared))


# from levels to codes

def black_level(line) -> list[int]:
    pixels = line[BLACK_PIXELS]
    return [sum(p[c] for p in pixels) // len(pixels) for c in range(3)]


def zero_offsets(at_min, at_max) -> tuple[list[int], list[int]]:
    """Signed offsets that bring black to zero and the span of the offset DAC, from the two short lines."""
    return afe.zero_offsets(black_level(at_min), black_level(at_max))


def gain_codes(line) -> list[int]:
    return afe.gain_codes(afe.white_level(line), LINE_GAIN)


def film_offsets(offsets, spans) -> tuple[list[int], list[int]]:
    """Signed offsets for the dark lines, and for the white lines and the pass, of a colour scan."""
    dark = [afe.adjust_offset(o, DARK_LEVEL, d) for o, d in zip(offsets, spans)]
    return dark, [afe.adjust_offset(o, WHITE_LEVEL, d) for o, d in zip(dark, spans)]


def infrared_offsets(offsets, spans) -> list[int]:
    """Signed offsets for the white lines and the pass of an infrared scan; its dark lines keep black at zero."""
    return [afe.adjust_offset(o, INFRARED_LEVEL, d) for o, d in zip(offsets, spans)]


def film_gains(gains) -> list[int]:
    return [afe.gain_code(afe.code_gain(g) * k) for g, k in zip(gains, FILM_GAIN)]


def dark_entries(dark) -> list[tuple[int, int]]:
    return [(d, UNITY_GAIN) for d in dark]


def final_entries(dark, white, infrared: bool = False) -> list[tuple[int, int]]:
    """The table of the pass; `white` is read through the dark table."""
    targets = PIXEL_GAIN_INFRARED if infrared else PIXEL_GAIN
    return [(d, min(targets[i % 3] * UNITY_GAIN // w, 0xFFFF) if w > 0 else 0xFFFF) for i, (d, w) in enumerate(zip(dark, white))]
