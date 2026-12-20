"""The editor's side of an OpticFilm 8200i (optiscan/editor8200i.py, Station.frame in app/scanner.py): the colour rows
laid over each other, the frame laid into a pass as the editor reads a 135's, the driver on the made-up scanner of
test_driver8200i, and a film of frames scanned through the Station on the simulated 8200i. No scanner."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import scanner  # noqa: E402
from optiscan import driver, driver8200i as d8, editor8200i as e, frames, of8200i as m  # noqa: E402
from test_driver8200i import ALL, FRAME, FakeScanner  # noqa: E402
from test_scanner import wait  # noqa: E402


def film(lines: int, pixels: int, seed: int = 1) -> np.ndarray:
    return np.random.default_rng(seed).integers(1000, 60000, (lines, pixels, 3), dtype="<u2")


class Rows(unittest.TestCase):
    def test_rows_apart(self):
        self.assertEqual([e.rows_apart(d) for d in (600, 1200, 3600, 7200)], [2, 4, 12, 24])

    def test_a_place_read_by_three_rows_is_one_line(self):
        """Red row i reads what green row i + k and blue row i + 2 k read (the owners' passes, issues 15 and 16)."""
        for dpi in (600, 3600):
            k, place = e.rows_apart(dpi), film(200, 8)[:, :, 0]
            raw = np.zeros((200 + 2 * k, 8, 3), dtype="<u2")
            raw[:200, :, 0], raw[k: k + 200, :, 1], raw[2 * k: 2 * k + 200, :, 2] = place, place, place
            out = e.aligned(raw, dpi)
            self.assertEqual(out.shape, (200, 8, 3))
            for c in range(3):
                np.testing.assert_array_equal(out[:, :, c], place)


class AsPass(unittest.TestCase):
    def test_the_editor_reads_the_frame_back(self):
        """What negative.window reads of the window: the frame turned, each colour where the 135's lag puts it."""
        for dpi, lines, pixels in ((600, 601, 864), (1200, 1139, 1660), (3600, 3415, 4980), (7200, 6857, 9960)):
            with self.subTest(dpi=dpi):
                frame = film(lines, pixels)
                block, (x0, x1, y0, y1) = e.as_pass(frame, dpi)
                self.assertEqual(block.shape[1], frames.WIDTH * (2 if dpi > 3600 else 1))
                self.assertEqual(x1 - x0, pixels)
                self.assertLessEqual(x1 + max(frames.shift(dpi)), len(block))
                across = 3600 // dpi if dpi < 3600 else 1
                self.assertEqual(y1 - y0, min(lines * across, block.shape[1]))
                for c, s in enumerate(frames.shift(dpi)):
                    read = block[x0 + s: x1 + s, y0:y1, c].T  # rows across, columns along: the frame as scanned
                    np.testing.assert_array_equal(read[::across], frame[: (y1 - y0) // across, :, c])
                self.assertTrue((block[:, :y0] == e.HOLDER).all())

    def test_in_the_middle_of_the_135s_film(self):
        _, (_, _, y0, y1) = e.as_pass(film(3415, 40), 3600)
        self.assertLessEqual(frames.ACROSS[0], y0)
        self.assertLessEqual(y1, frames.ACROSS[1])


class OnTheMadeUpScanner(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        whole, d8.WINDOWS = d8.WINDOWS, {**d8.WINDOWS, 600: m.PREVIEW._replace(lines=FRAME)}
        self.addCleanup(setattr, d8, "WINDOWS", whole)

    def connect(self, io):
        drv = driver.Driver(open_io=lambda: io, app_running=lambda: False, sleep=io.sleep, clock=io.clock)
        drv.connect()
        drv.log_dir, drv.environ = self.out, ALL
        return drv

    def test_an_8200i_gets_its_own_driver(self):
        drv = self.connect(FakeScanner())
        self.assertIsInstance(drv, e.Driver8200i)
        self.assertEqual(drv.status()["usb"]["model"], m.NAME)
        self.assertEqual(drv.stage()["stage"], "cold")

    def test_start_then_a_frame(self):
        io = FakeScanner()
        drv = self.connect(io)
        drv.start()
        self.assertEqual(drv.stage()["stage"], "ready")
        got = drv.frame(600)
        self.assertEqual(got["frame"].shape, (FRAME - 2 * e.rows_apart(600), m.PREVIEW.pixels, 3))
        self.assertFalse((Path(got["folder"]) / "pass.raw").exists())
        self.assertTrue(list(Path(got["folder"]).glob("usb-*.log")))
        self.assertEqual(drv.stage()["stage"], "ready")

    def test_no_trial_no_writes(self):
        io = FakeScanner()
        drv = self.connect(io)
        drv.environ = {}
        with self.assertRaises(driver.Refused) as caught:
            drv.start()
        self.assertEqual(caught.exception.kind, "model")
        self.assertEqual([op for op in io.sent if op[0] == 0x83], [])

    def test_refused(self):
        drv = self.connect(FakeScanner(started=True))
        for call in (lambda: drv.frame(2400), lambda: drv.frame(1200, exposure=3), lambda: drv.load(10), drv.eject):
            with self.assertRaises(driver.Refused):
                call()

    def test_cancelled(self):
        drv = self.connect(FakeScanner(started=True))
        drv.cancel()
        with self.assertRaises(driver.Stopped) as caught:
            drv.frame(600)
        self.assertTrue(caught.exception.cancelled)


class AFilmThroughTheStation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        (self.dir / "stored.raw").write_bytes(film(12000, frames.WIDTH).tobytes())
        self.station = scanner.Station(lambda report: scanner.SimulatedDriver8200i(self.dir / "stored.raw", report, 0.05),
                                       self.dir / "scans")

    def scan(self, dpi, exposure=1):
        self.assertTrue(self.station.frame({"dpi": dpi, "exposure": exposure, "mirror": False}))
        return wait(self.station)

    def test_connect_preview_and_three_frames(self):
        self.station.prepare()
        s = wait(self.station)
        self.assertTrue(s["by_hand"])
        self.assertIs(s["holder"], True)
        preview = Path(self.scan(600)["last_scan"])
        folders = [Path(self.scan(1200)["last_scan"]) for _ in range(3)]
        self.assertNotEqual(preview, folders[0])
        self.assertEqual(len(set(folders)), 1)
        out = folders[0]
        windows = json.loads((out / "cut.json").read_text())["windows"]
        about = json.loads((out / "pass.json").read_text())
        listed = json.loads((out / "scan.json").read_text())
        self.assertEqual(len(windows), 3)
        self.assertEqual((about["line_pixels"], about["dpi"]), (frames.WIDTH, 1200))
        self.assertEqual((out / "pass.raw").stat().st_size, about["lines"] * frames.WIDTH * 6)
        self.assertEqual([f["number"] for f in listed["frames"]], [1, 2, 3])
        self.assertEqual(listed["model"], "8200i")
        for a, b in zip(windows, windows[1:]):
            self.assertLessEqual(a[1] + max(frames.shift(1200)), b[0])
        # another resolution, or New strip: a scan of its own
        self.assertNotEqual(Path(self.scan(3600)["last_scan"]), out)
        self.station.new_strip()
        self.assertNotEqual(Path(self.scan(1200)["last_scan"]), out)

    def test_refused_options(self):
        self.station.prepare()
        wait(self.station)
        for options in ({"dpi": 2400}, {"dpi": 1200, "exposure": 3}, {"dpi": 600, "exposure": 2}, {"dpi": 1200, "mirror": 1}):
            with self.subTest(**options):
                self.assertTrue(self.station.frame(options))
                self.assertEqual(self.station.snapshot()["error"]["kind"], "refused")
        self.assertFalse((self.dir / "scans").exists() and any((self.dir / "scans").iterdir()))

    def test_not_an_8200i(self):
        station = scanner.Station(lambda report: scanner.SimulatedDriver(self.dir / "stored.raw", report, 0.05, 0.01), self.dir / "s2")
        station.prepare()
        wait(station)
        station.frame({"dpi": 1200})
        self.assertEqual(station.snapshot()["error"]["text"], "Not an 8200i.")


if __name__ == "__main__":
    unittest.main()
