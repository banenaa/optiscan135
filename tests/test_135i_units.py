"""A 135i whose pins read otherwise than the first owner's (optiscan/sequence.py, UNIT_PINS): reg 0x37 = 14 from
power-on, reg 0x31 = fe with and without a holder (a third owner's unit, 2026-12-20). Its sequences must still be the
recorded ones, and what is not on record must still be refused before any write. The recordings are not in the
repository (local/owners/): the replays are skipped where they are absent; what needs no recording runs everywhere."""

import unittest
from pathlib import Path

from optiscan import load, of135i, quit, start
from optiscan.sequence import START, Aborted, same_unit, unit_variants
from trace_io import TraceIo
from test_135i import LAMP_OFF, Io135i

THIRD = Path(__file__).parent.parent / "local/owners/135i-jlwilliamsomaha/run1/scanner-test-1436-20261220-173421"
LOGS = {p.name.split("-")[-1][:-4]: p for p in THIRD.glob("usb-*.log")}
recorded = unittest.skipUnless(LOGS, "the third 135i owner's recordings are not here")


class ProgramPolls(Io135i):
    """The recording with what the vendor's program on that Mac adds and our driver never sends left out: its poll
    of regs 0x35 and 0x32 every 0.9 s, the write 0x35 = bb that starts it, and its read of reg 0x32 among the idle
    reads (docs/protocol.md, "Pins that differ from one 135i to another")."""

    def _next(self, *want):
        while self.pos < len(self.items):
            item = self.items[self.pos][1:]
            poll = item[0] == "IN" and item[1] == 0x8E and item[2] in (0x3522, 0x3222) and want[:3] != item[:3]
            if not (poll or item[:4] == ("OUT", 0x83, 0, b"\x35\xbb")):
                break
            self.pos += 1
        return TraceIo._next(self, *want)


def started(name: str):
    io = ProgramPolls(LOGS[name])
    return io, start.cold_start(io, sleep=io.sleep, clock=io.clock)


class Pins(unittest.TestCase):
    def test_what_differs_from_unit_to_unit(self):
        self.assertEqual(unit_variants(0x31, 0xF7), (0xF6, 0xF7, 0xFE, 0xFF))
        self.assertEqual(unit_variants(0x37, 0x15), (0x14, 0x15))
        self.assertEqual(unit_variants(0x32, 0x07), (0x07,))
        self.assertTrue(same_unit(0x31, 0x7E, 0x77))
        self.assertFalse(same_unit(0x31, 0xB3, 0xF7))  # a button held: not a pin of the unit
        self.assertFalse(same_unit(0x31, 0x7E, 0xFE))  # the standby bit

    def test_the_kinds_of_start(self):
        self.assertEqual(start.start_kind_135i(0x00, 0x14, 0x40), "cold")
        self.assertEqual(start.start_kind_135i(0x00, 0x14, 0xD0), "warm")
        self.assertEqual(start.start_kind_135i(0x00, 0xB4, 0xF8), "warm, holder")
        for reg37, reg101 in ((0x34, 0xF0), (0x74, 0xD0), (0x16, 0x40)):  # a holder pulled out by hand; bit 6; bit 1
            with self.assertRaises(ValueError):
                start.start_kind_135i(0x00, reg37, reg101)

    def test_stages(self):
        base = {"gpio": 0x00, "100": 0xF0, "001": 0, "002": 0, "003": 0, "009": 0, "033": 0x0E}
        for state, name in (
            ({**base, "037": 0x14, "031": 0x7E, "032": 0x03, "101": 0x40}, "cold"),
            ({**base, "037": 0x34, "031": 0x7E, "032": 0x03, "101": 0xD0}, "warm"),
            ({**base, "037": 0x14, "031": 0xFE, "032": 0x03, "101": 0xD0}, "started"),
            ({**base, "037": 0x14, "031": 0xFE, "032": 0x07, "101": 0xD8}, "started, holder in"),
            ({**base, "037": 0x14, "031": 0xFE, "032": 0x05, "101": 0xD8}, "loaded"),
        ):
            with self.subTest(name):
                self.assertEqual(of135i.stage(state)[0], name, state)
        self.assertEqual(of135i.stage({**base, "037": 0x14, "031": 0xBE, "032": 0x05, "101": 0xD8})[0], "other")


class AHolderFoundByReading(unittest.TestCase):
    """The third unit sent no interrupt byte for a holder pushed in: load.wait_for_insert reads reg 0x101 instead."""

    class Io:
        def __init__(self, statuses):
            self.statuses = list(statuses)

        def read_interrupt(self, timeout):
            return None

        def read_reg(self, reg, request):
            return self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]

    def test_found(self):
        clock = iter(range(100)).__next__
        self.assertTrue(load.wait_for_insert(self.Io([0xD0, 0xD0, 0xD8]), 30, clock, by_status=True))

    def test_never_without_asking(self):
        clock = iter(range(100)).__next__
        self.assertFalse(load.wait_for_insert(self.Io([0xD8]), 10, clock))

    def test_not_while_the_motor_runs(self):
        clock = iter(range(100)).__next__
        self.assertFalse(load.wait_for_insert(self.Io([0xD9]), 10, clock, by_status=True))


@recorded
class TheThirdUnitsRecordings(unittest.TestCase):
    def test_starts(self):
        for name, kind, status in (("open", "warm", [0xD0, 0xD8, 0xD0]), ("plain", "warm", [0xD0, 0xD8, 0xD0]),
                                   ("infrared", "warm, holder", [0xF8, 0xD8, 0xD9, 0xF9, 0xF8]),
                                   ("low", "warm, holder", [0xF8, 0xD8, 0xD9, 0xF9, 0xF8])):
            with self.subTest(name):
                io, result = started(name)
                self.assertEqual(result["kind"], kind)
                self.assertEqual([v for _, v in result["status"]], status)
                if kind == "warm, holder":
                    self.assertAlmostEqual(result["move_seconds"], 1.6, delta=0.03)

    def test_states_not_on_record_are_refused_before_any_write(self):
        for name in ("top", "ladder", "buttons"):  # a holder pulled out by hand (0x101 = f0), reg 0x37 = 74
            with self.subTest(name):
                io = ProgramPolls(LOGS[name])
                with self.assertRaises(Aborted):
                    start.cold_start(io, sleep=io.sleep, clock=io.clock)
                self.assertFalse(any(item[0] == "OUT" for item in io.sent))

    def test_load(self):
        io = ProgramPolls(LOGS["plain"])
        io.seek(59.6225)  # the program found the holder by its poll of reg 0x32 here; no interrupt byte came
        io.sleep(load.PAUSE_AFTER_SIGNAL)
        result = load.load(io, sleep=io.sleep, clock=io.clock)
        self.assertEqual([v for _, v in result["status"]], [0xD8, 0xD9, 0xD1, 0xF1, 0xF0, 0xD1, 0xD9, 0xD8])
        self.assertAlmostEqual(result["forward_seconds"], 1.60, delta=0.02)
        self.assertEqual(io.sent.count(("OUT", *START)), 2)

    def test_quits(self):
        for name, cut in (("plain", False), ("infrared", False), ("empty", False), ("cancel", True)):
            with self.subTest(name):
                io = ProgramPolls(LOGS[name])
                last = max(i for i, item in enumerate(io.items) if item[1:] == LAMP_OFF)
                io.seek(io.items[last - 1][0])
                result = quit.Quit135i(io, io.sleep, io.clock, after_scan=True, cut=cut).run()
                self.assertAlmostEqual(result["move_seconds"], 0.88, delta=0.02)
                written = [item[3] for item in io.sent if item[:3] == ("OUT", 0x83, 0) and item[3][:1] == b"\x31"]
                self.assertEqual(written, [b"\x31\x7e"] * 2)  # the standby written as the unit reads it (the first unit: 77)


if __name__ == "__main__":
    unittest.main()
