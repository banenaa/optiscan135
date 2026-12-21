"""Files written whole or not at all (optiscan/atomic.py): a write that fails leaves the old file and no leftover."""

import tempfile
import unittest
from pathlib import Path

from optiscan import atomic


class Atomic(unittest.TestCase):
    def test_a_failed_write_keeps_the_old_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "pass.json"
            atomic.write(p, "old")
            with self.assertRaises(OSError):
                with atomic.writing(p, "w") as fh:
                    fh.write("half")
                    raise OSError("no space left on device")
            self.assertEqual(p.read_text(), "old")
            self.assertEqual([q.name for q in Path(d).iterdir()], ["pass.json"])

    def test_text_and_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a"
            atomic.write(p, b"\x00\x01")
            self.assertEqual(p.read_bytes(), b"\x00\x01")
            atomic.write(p, "new")
            self.assertEqual(p.read_text(), "new")


if __name__ == "__main__":
    unittest.main()
