"""A recording of the vendor's program sent again (optiscan/replay.py): what is sent, what is
left out, and what the replay does when the scanner's status is not the recorded one."""

import tempfile
import unittest
from collections import defaultdict, deque
from pathlib import Path

from optiscan import replay

LOCAL = Path(__file__).parent.parent / "local/captures/usb-20261207-005531-full-strip-3600.log"


def ctl(t, way, val, idx, data, length=None):
    return "t=%.6f CTL %s rt=%s rq=a0 val=%04x idx=%04x len=%d ret=0 data=%s" % (
        t, way, "c0" if way == "IN" else "40", val, idx, len(data) if length is None else length, data.hex())


def reg(t, number, value):
    return ctl(t, "IN", (number & 0x100) | 0x8E, ((number & 0xFF) << 8) | 0x22, bytes([value, 0x55]))


def write(t, *pairs):
    return ctl(t, "OUT", 0x83, 0, bytes(pairs))


TABLE = bytes(range(64))
RECORDING = [
    "t=0.000000 NOTE usbtrace loaded pid=1",
    ctl(0.10, "IN", 0x8A, 0x26FE, b"\x00"),
    reg(0.11, 0x03, 0x8F),
    reg(0.12, 0x101, 0x40),
    write(0.20, 0x0E, 0x00),
    ctl(0.21, "OUT", 0x8B, 0x0007, b"\x01"),                 # flash: left out
    ctl(0.22, "IN", 0x8A, 0x0010, b"\x1c\x30\x13"),          # flash: left out
    "t=0.300000 BULK IN pipe=3 len=1 ret=0 off=0",            # interrupt endpoint: left out
    ctl(0.40, "OUT", 0x82, 0, bytes(8)),
    "t=0.410000 BULK OUT pipe=2 len=64 ret=0 off=1",
    reg(1.00, 0x101, 0x40), reg(2.00, 0x101, 0x40), reg(3.00, 0x101, 0x48),   # the holder goes in
    write(3.10, 0x0F, 0x01),
    reg(3.20, 0x101, 0xD9), reg(3.30, 0x31, 0xF7), reg(3.40, 0x101, 0xD9), reg(3.50, 0x101, 0xF8),
    write(3.60, 0x01, 0x03),
    ctl(3.70, "OUT", 0x82, 0, bytes(8)),
    "t=3.900000 BULK IN pipe=1 len=4096 ret=0 off=65",
    ctl(4.00, "OUT", 0x8D, 0, b"\x00"),
    "t=4.100000 CTL OUT rt=02 rq=01 val=0000 idx=0081 len=0 ret=0 data=",       # standard: left out
]
SENT = [(0x83, b"\x0e\x00"), (0x82, bytes(8)), ("bulk", TABLE), (0x83, b"\x0f\x01"), (0x83, b"\x01\x03"),
        (0x82, bytes(8)), (0x8D, b"\x00")]


class Scanner:
    """Answers reads from the recording, in the order recorded for each register, the last answer
    again once they run out; `status` replaces the answers of reg 0x101."""

    def __init__(self, items, status=None):
        self.replies = defaultdict(deque)
        for item in items:
            if replay.what(item) == "read":
                self.replies[item.val, item.idx].append(item.data)
        if status is not None:
            self.replies[0x18E, 0x0122] = deque(bytes([v, 0x55]) for v in status)
        self.sent, self.now, self.said = [], 0.0, []

    def ctrl_transfer(self, rt, rq, val, idx, data, timeout=None):
        if rt == 0x40:
            self.sent.append((val, bytes(data)))
            return len(data)
        queue = self.replies[val, idx]
        return queue.popleft() if len(queue) > 1 else queue[0]

    def write(self, ep, data, timeout=None):
        self.sent.append(("bulk", bytes(data)))
        return len(data)

    def read(self, ep, length, timeout=None):
        return bytes(length)

    def sleep(self, seconds):
        self.now += seconds

    def clock(self):
        return self.now


class Case(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.log = Path(self.dir.name) / "usb.log"
        self.log.write_text("\n".join(RECORDING) + "\n")
        Path(str(self.log) + ".bulk").write_bytes(b"\x08" + TABLE + bytes(4096))
        self.out = Path(self.dir.name) / "ours.log"

    def run_with(self, status=None, answers=()):
        scanner = Scanner(replay.parse(self.log), status)
        answers = iter(answers)
        run = replay.Replay(scanner, self.log, self.out, ask=lambda _: next(answers), say=scanner.said.append,
                            sleep=scanner.sleep, clock=scanner.clock)
        return scanner, run.run()


class SentAgain(Case):
    def test_as_recorded(self):
        scanner, summary = self.run_with()
        self.assertIsNone(summary["stopped"])
        self.assertEqual(scanner.sent, SENT)
        self.assertEqual(summary["data_bytes"], 4096)
        self.assertEqual(scanner.said, [])
        # every pause of the recording is kept from the first write on, but the one before the
        # data read, which the scanner paces
        self.assertAlmostEqual(scanner.now, 4.00 - 0.12 - 0.20, places=2)
        # the log of the run reads as a recording does, and holds the same transfers
        ours = replay.parse(self.out)
        self.assertEqual([(i.kind, i.dir, i.val, i.idx, i.data) for i in ours],
                         [(i.kind, i.dir, i.val, i.idx, i.data) for i in replay.parse(self.log)])
        self.assertEqual(Path(str(self.out) + ".bulk").read_bytes(), TABLE + bytes(4096))

    def test_flash_interrupt_and_standard_requests_are_left_out(self):
        kinds = [(i.val, replay.what(i)) for i in replay.parse(self.log)]
        self.assertNotIn(0x8B, [v for v, _ in kinds])
        self.assertEqual(sum(1 for i in replay.parse(self.log) if i.pipe == 3), 0)
        self.assertEqual(len(kinds), 18)

    def test_nothing_is_written_to_a_scanner_in_another_state(self):
        scanner, summary = self.run_with(status=[0x48], answers=["", "s"])
        self.assertEqual(scanner.sent, [])
        self.assertIn("nothing was written", summary["stopped"])

    def test_opening_state_put_right_by_the_person(self):
        scanner, summary = self.run_with(status=[0x48, 0x40, 0x40, 0x40, 0x48, 0xD9, 0xD9, 0xF8], answers=[""])
        self.assertIsNone(summary["stopped"])
        self.assertEqual(scanner.sent, SENT)


class Status(Case):
    def test_the_holder_is_asked_for_and_waited_for(self):
        late = [0x40] * 200 + [0x48, 0xD9, 0xD9, 0xF8]
        scanner, summary = self.run_with(status=late)
        self.assertIsNone(summary["stopped"])
        self.assertEqual(scanner.sent, SENT)
        self.assertEqual(scanner.said, [replay.TEXT["en"]["insert"]])

    def test_a_move_that_takes_longer_is_waited_for(self):
        scanner, summary = self.run_with(status=[0x40, 0x40, 0x40, 0x48] + [0xD9] * 300 + [0xF8])
        self.assertIsNone(summary["stopped"])
        self.assertEqual(scanner.sent, SENT)
        self.assertEqual(summary["waits"], 1)

    def test_a_move_that_ends_sooner_skips_the_polls_left(self):
        scanner, summary = self.run_with(status=[0x40, 0x40, 0x40, 0x48, 0xF8])
        self.assertIsNone(summary["stopped"])
        self.assertEqual(scanner.sent, SENT)
        self.assertEqual(summary["skipped_ahead"], 1)

    def test_a_motor_that_does_not_stop_ends_the_replay(self):
        scanner, summary = self.run_with(status=[0x40, 0x40, 0x40, 0x48, 0xD9])
        self.assertIn("0x101 stays d9", summary["stopped"])
        self.assertEqual(scanner.sent, SENT[:4])     # nothing after the move's start
        self.assertLess(scanner.now, 60)

    def test_other_bits_of_the_status_do_not_stop_it(self):
        scanner, summary = self.run_with(status=[0x40, 0x40, 0x40, 0x48, 0xD9, 0xD9, 0xB8])
        self.assertIsNone(summary["stopped"])
        self.assertEqual(scanner.sent, SENT)

    def test_other_registers_that_differ_are_counted(self):
        log = self.log.read_text().replace(reg(3.30, 0x31, 0xF7), reg(3.30, 0x31, 0xFF))
        scanner = Scanner(replay.parse(self.log))
        self.log.write_text(log)
        run = replay.Replay(scanner, self.log, self.out, sleep=scanner.sleep, clock=scanner.clock)
        self.assertEqual(run.run()["reads_differ"], {"031": 1})


@unittest.skipUnless(LOCAL.exists() and Path(str(LOCAL) + ".bulk").exists(), "the recording is not in this checkout")
class WholeStrip(unittest.TestCase):
    def test_the_vendors_strip_at_3600(self):
        items = replay.parse(LOCAL)
        scanner = Scanner(items)
        with tempfile.TemporaryDirectory() as folder:
            run = replay.Replay(scanner, LOCAL, Path(folder) / "ours.log", sleep=scanner.sleep, clock=scanner.clock)
            run._log_bulk = lambda item, data, keep=True: None      # 1.1 GB of zeros is not written
            summary = run.run()
        self.assertIsNone(summary["stopped"])
        self.assertEqual(summary["writes"], sum(1 for i in items if replay.what(i) == "write"))
        self.assertEqual(summary["data_bytes"], sum(i.len for i in items if replay.what(i) == "data"))
        self.assertEqual(summary["reads_differ"], {})
        self.assertFalse(any(v & 0xFF == 0x8B for v, _ in scanner.sent if v != "bulk"))


class RecordedModel(unittest.TestCase):
    """The replay sends a recording only to a scanner of the model it was made on (replay.open_scanner)."""

    def test_the_model_of_the_recording(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.log"
            p.write_text("t=0.000000 NOTE recorded with USBPcap\n"
                         "t=0.000000 CTL IN rt=80 rq=06 val=0100 idx=0000 len=18 ret=0 data=12010002ffffff40b307221402070a0b0c01\n")
            self.assertEqual(replay.recorded_product(p), 0x1422)
            p.write_text("t=0.000000 CTL IN rt=c0 rq=8e val=0101 idx=0000 len=1 ret=0 data=40\n")
            self.assertEqual(replay.recorded_product(p), replay.PRODUCT_135I)

    def test_another_model_is_refused(self):
        from types import SimpleNamespace
        a135, a135i = SimpleNamespace(idProduct=0x1422), SimpleNamespace(idProduct=0x1436)
        with self.assertRaises(SystemExit) as e:
            replay.the_one([a135], 0x1436)
        self.assertIn("1422", str(e.exception))
        self.assertIs(replay.the_one([a135, a135i], 0x1436), a135i)


if __name__ == "__main__":
    unittest.main()
