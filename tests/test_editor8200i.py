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
import joins  # noqa: E402
import simulated  # noqa: E402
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


class Infrared(unittest.TestCase):
    def test_the_shift_between_the_dark_places(self):
        """ir[y + dy, x + dx] is the place of colour[y, x]: found from the specks of dust both show."""
        rng = np.random.default_rng(3)
        colour = (30000 + rng.normal(0, 300, (1200, 900, 3))).astype("<u2")  # grain: the threshold is set on it
        ys, xs = rng.integers(20, 1170, 400), rng.integers(20, 870, 400)
        colour[ys, xs] = 2000
        infra = (62000 + rng.normal(0, 300, (1200, 900, 3))).astype("<u2")
        infra[ys + 2, xs + 1] = 8000
        layer, moved = e.infrared_layer(infra, colour)
        self.assertEqual(moved, (2, 1))
        self.assertTrue((layer[ys, xs] == 8000).all())

    def test_a_pass_of_a_lower_resolution(self):
        """Specks of three pixels of a fine frame, one of the infrared at 1200: on their places at 3600 and at 7200."""
        rng = np.random.default_rng(4)
        for per in (3, 6):
            with self.subTest(per=per):
                low = np.full((420, 600), 60000.0)
                ys, xs = rng.integers(10, 400, 300), rng.integers(10, 580, 300)
                low[ys, xs] = 20000
                colour = np.kron(np.where(low < 30000, 3000, 30000), np.ones((per, per)))
                colour = (colour[: 420 * per - 5, :, None] + rng.normal(0, 200, (420 * per - 5, 600 * per, 3))).astype("<u2")
                layer, moved = e.infrared_layer(np.repeat(low[..., None], 3, 2).astype("<u2"), colour, per)
                self.assertEqual((layer.shape, moved), (colour.shape[:2], (0, 0)))
                middle = layer[ys * per + per // 2, xs * per + per // 2]
                self.assertLess(np.median(middle), 30000)
                self.assertGreater(np.median(layer), 59000)

    def test_on_the_lines_of_the_picture(self):
        for dpi in (1200, 3600, 7200):
            with self.subTest(dpi=dpi):
                frame, layer = film(300, 500), film(300, 500, 2)[..., 0]
                block, (x0, x1, y0, y1) = e.as_pass(frame, dpi)
                stored = e.as_infrared(layer, dpi)
                self.assertEqual(stored.shape, block.shape[:2])
                across = 3600 // dpi if dpi < 3600 else 1
                np.testing.assert_array_equal(stored[x0:x1, y0:y1].T[::across], layer)


def negative(lines: int, pixels: int, base=(32000, 15000, 8600), seed: int = 5) -> np.ndarray:
    """A frame of negative film at exposure 1: the film base in its thinnest places, structure the join finds."""
    rng = np.random.default_rng(seed)
    coarse = np.kron(rng.uniform(0.1, 1, (lines // 12 + 1, pixels // 12 + 1)), np.ones((12, 12)))[:lines, :pixels]
    light = np.clip(coarse * rng.uniform(0.9, 1, (lines, pixels)), 0.08, 1)[..., None]
    return light * (np.array(base) - e.BLACK) + e.BLACK


def exposed(frame: np.ndarray, exposure, noise: float = 0, seed: int = 6) -> np.ndarray:
    got = (frame - e.BLACK) * exposure + e.BLACK + (np.random.default_rng(seed).normal(0, noise, frame.shape) if noise else 0)
    return np.clip(np.rint(got), 0, 65535).astype("<u2")


class Exposure(unittest.TestCase):
    def test_the_longest_the_film_takes(self):
        got = e.advise(exposed(negative(1139, 1660), 1), 1200)
        for limit, base in zip(got["limits"], (32000, 15000, 8600)):
            self.assertAlmostEqual(limit, (0.9 * 65535 - e.BLACK) / (base - e.BLACK), delta=0.25)
        self.assertEqual(got["advised"], min(got["limits"]))
        self.assertEqual(got["sweep"], got["limits"])  # every colour a pass of its own
        self.assertEqual(e.advise(np.full((1139, 1660, 3), 700, "<u2"), 1200)["advised"], m.LONGEST)  # nothing let through

    def test_the_first_pass_tells_the_same_as_the_preview(self):
        frame = negative(1139, 1660)
        first = e.advise(exposed(frame, 1), 1200)["advised"]
        again = e.advise(exposed(frame, first), 1200, first)
        self.assertAlmostEqual(again["advised"], first, delta=0.11)
        self.assertTrue(e.fits(again, first, 1200))
        self.assertFalse(e.fits(e.advise(exposed(frame, 4), 1200, 4), 4, 1200))    # thinner film than advised for: full
        self.assertFalse(e.fits(again, 1.2, 1200))                                 # denser

    def test_the_frames_of_a_film_stay_on_one_scale(self):
        frame = negative(600, 500)
        np.testing.assert_allclose(e.at_one(exposed(frame, 1.8), 1.8), exposed(frame, 1), atol=1)

    def test_the_passes_joined(self):
        frame = negative(1139, 1660)
        passes = [(x, exposed(frame, x, 60, i)) for i, x in enumerate((1.8, 3.9, 7))]
        joined, said = joins.join_hand(passes, 1200)
        self.assertEqual(said["joined"], 3)
        off = [np.std(e.at_one(p, 1.8)[100:-100, 100:-100, 2] - exposed(frame, 1)[100:-100, 100:-100, 2].astype(float)) for p in (passes[0][1], joined)]
        self.assertLess(off[1], 0.7 * off[0])  # blue has the light of all three
        fill = e.fill_of([p for _, p in passes], [1.8, 3.9, 7])
        self.assertEqual(fill["each"], [1.8, 3.9, 7])
        self.assertTrue(all(0.8 < c["peak"] < 0.98 for c in fill["channels"]))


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

    def test_an_infrared_frame(self):
        drv = self.connect(FakeScanner())
        drv.start()
        got = drv.frame(600, infrared=True)
        self.assertTrue(got["infrared"])
        self.assertEqual(got["frame"].shape, (FRAME - 2 * e.rows_apart(600), m.PREVIEW.pixels, 3))

    def test_no_trial_no_writes(self):
        io = FakeScanner()
        drv = self.connect(io)
        drv.environ = {}
        with self.assertRaises(driver.Refused) as caught:
            drv.start()
        self.assertEqual(caught.exception.kind, "model")
        self.assertEqual([op for op in io.sent if op[0] == 0x83], [])

    def test_started_by_another_program(self):
        """Ready before this driver started it: nothing is scanned until the scanner was switched off and on."""
        io = FakeScanner(started=True)
        drv = self.connect(io)
        self.assertEqual(drv.stage()["stage"], "ready")
        with self.assertRaises(driver.Refused) as caught:
            drv.frame(600)
        self.assertIn("another program", str(caught.exception))
        self.assertEqual(io.sent, [])
        drv.close()
        self.assertFalse(drv.started_here)

    def test_refused(self):
        drv = self.connect(FakeScanner(started=True))
        for call in (lambda: drv.frame(2400), lambda: drv.frame(1200, exposure=9), lambda: drv.load(10), drv.eject):
            with self.assertRaises(driver.Refused):
                call()

    def test_cancelled(self):
        drv = self.connect(FakeScanner())
        drv.start()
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
        self.station = scanner.Station(lambda report: simulated.SimulatedDriver8200i(self.dir / "stored.raw", report, 0.05),
                                       self.dir / "scans")

    def scan(self, dpi, exposure=1):
        self.assertTrue(self.station.frame({"dpi": dpi, "exposure": exposure, "mirror": False}))
        return wait(self.station)

    def test_connect_preview_and_three_frames(self):
        (self.dir / "scans").mkdir()
        (self.dir / "scans" / scanner.PREFS_FILE).write_text(json.dumps({"infrared": False}))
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

    def ready(self, **stored):
        """The Station on a film of `stored` frames, connected, without infrared; every pass asked of the scanner is noted."""
        (self.dir / "scans").mkdir()
        (self.dir / "scans" / scanner.PREFS_FILE).write_text(json.dumps({"infrared": False}))
        self.station.prepare()
        wait(self.station)
        drv, asked = self.station._driver, []
        real = drv.frame

        def frame(dpi, exposure=1, progress=None, infrared=False):
            asked.append((dpi, exposure))
            got = real(dpi, exposure, progress, infrared)
            lines, pixels = got["frame"].shape[:2]
            base = stored["bases"][min(drv.at, len(stored["bases"]) - 1)]
            return {**got, "frame": exposed(negative(lines, pixels, base, seed=drv.at), exposure, 20)}
        drv.frame = frame
        return drv, asked

    def go(self, **options):
        self.assertTrue(self.station.frame({"dpi": 1200, "exposure": "auto", **options}))
        s = wait(self.station)
        self.assertIsNone(s["error"])
        return s

    def test_auto_takes_the_exposure_of_the_preview(self):
        _, asked = self.ready(bases=[(32000, 15000, 8600)])
        s = self.go(dpi=600, exposure=1)
        advised = s["advice"]["advised"]
        self.assertGreater(advised, 1.5)
        s = self.go()
        self.assertEqual(asked, [(600, 1), (1200, advised)])
        self.assertIsNone(s["advice"])  # it was that frame's
        listed = json.loads((Path(s["last_scan"]) / "scan.json").read_text())["frames"]
        self.assertEqual((listed[0]["exposure"], listed[0]["passes"]), (advised, [advised]))

    def test_auto_without_a_preview_measures_first(self):
        _, asked = self.ready(bases=[(32000, 15000, 8600), (16000, 9000, 6000)])
        self.go()
        self.go()
        self.assertEqual([dpi for dpi, _ in asked], [600, 1200, 600, 1200])
        self.assertGreater(asked[3][1], 1.5 * asked[1][1])

    def test_the_holder_pushed_on_after_the_preview(self):
        """The exposure was another frame's: seen on the first pass, measured anew, the frame scanned again."""
        drv, asked = self.ready(bases=[(12000, 9000, 6000), (32000, 15000, 8600)])
        self.go(dpi=600, exposure=1)
        drv.pushed()
        s = self.go()
        self.assertEqual([dpi for dpi, _ in asked], [600, 1200, 600, 1200])
        self.assertLess(asked[3][1], asked[1][1])
        self.assertEqual(s["last_frames"], 1)

    def test_optiscan(self):
        _, asked = self.ready(bases=[(32000, 15000, 8600)])
        self.go(dpi=600, exposure=1)
        s = self.go(colours=True)
        self.assertEqual(len(asked), 4)
        entry = json.loads((Path(s["last_scan"]) / "scan.json").read_text())["frames"][0]
        self.assertEqual(entry["passes"], [x for _, x in asked[1:]])
        self.assertEqual(entry["joined"], 3)
        self.assertEqual(entry["fill"]["each"], entry["passes"])
        self.assertIn("OptiScan", s["message"])

    def test_an_exposure_typed_is_kept(self):
        _, asked = self.ready(bases=[(32000, 15000, 8600)])
        self.go(exposure=1.2)
        self.assertEqual(asked, [(1200, 1.2)])

    def test_infrared_beside_the_frames(self):
        """Infrared capture on (the setting's default): infrared.raw as long as pass.raw; off: none, and a frame without
        one in a scan that has it is clear film there."""
        (self.dir / "scans").mkdir()
        prefs = self.dir / "scans" / scanner.PREFS_FILE
        self.station.prepare()
        wait(self.station)
        out = Path(self.scan(1200)["last_scan"])
        ir = out / "infrared.raw"
        self.assertEqual(ir.stat().st_size, (out / "pass.raw").stat().st_size // 3)
        entry = json.loads((out / "scan.json").read_text())["frames"][0]
        self.assertIn("infrared_moved", entry)
        self.assertEqual(entry["infrared_dpi"], 1200)
        prefs.write_text(json.dumps({"infrared": False}))
        self.scan(1200)
        self.assertEqual(ir.stat().st_size, (out / "pass.raw").stat().st_size // 3)
        about = json.loads((out / "pass.json").read_text())
        stored = np.fromfile(ir, dtype="<u2").reshape(about["lines"], frames.WIDTH)
        second = json.loads((out / "cut.json").read_text())["windows"][1]
        self.assertTrue((stored[second[0]:second[1]] == 65535).all())

    def test_the_infrared_pass_is_at_1200_whatever_the_frame(self):
        self.station.prepare()
        wait(self.station)
        drv, asked = self.station._driver, []
        real = drv.frame
        drv.frame = lambda dpi, exposure=1, progress=None, infrared=False: asked.append((dpi, infrared)) or real(dpi, exposure, progress, infrared)
        for dpi in (1200, 3600):
            out = Path(self.scan(dpi)["last_scan"])
            self.assertEqual((out / "infrared.raw").stat().st_size, (out / "pass.raw").stat().st_size // 3)
        self.assertEqual(asked, [(1200, False), (1200, True), (3600, False), (1200, True)])

    def infrared_asked(self):
        self.station.prepare()
        wait(self.station)
        drv, asked = self.station._driver, []
        real = drv.frame

        def frame(dpi, exposure=1, progress=None, infrared=False):
            asked.append((dpi, infrared))
            return real(dpi, exposure, progress, infrared)
        drv.frame = frame
        return drv, asked

    def entry(self, s):
        return json.loads((Path(s["last_scan"]) / "scan.json").read_text())["frames"][-1]

    def test_the_infrared_of_the_preview_serves_the_scan(self):
        # a film with something to tell it by: noise of single pixels is another picture at every resolution
        size = 48
        blocks = film(12000 // size, frames.WIDTH // size).repeat(size, 0).repeat(size, 1)
        (self.dir / "stored.raw").write_bytes(blocks.tobytes())
        _, asked = self.infrared_asked()
        self.assertTrue(self.scan(600)["infrared_ready"])
        s = self.scan(3600)
        self.assertEqual(asked, [(600, False), (1200, True), (3600, False)])
        self.assertEqual(self.entry(s)["infrared_from"], "preview")
        out = Path(s["last_scan"])
        self.assertEqual((out / "infrared.raw").stat().st_size, (out / "pass.raw").stat().st_size // 3)
        self.assertFalse(s["infrared_ready"])  # it was that frame's
        self.assertEqual(self.entry(self.scan(3600))["infrared_from"], "scan")

    def test_the_holder_moved_after_the_preview_needs_another_infrared(self):
        drv, asked = self.infrared_asked()
        self.scan(600)
        drv.pushed()
        s = self.scan(1200)
        self.assertEqual(asked, [(600, False), (1200, True), (1200, False), (1200, True)])
        self.assertEqual(self.entry(s)["infrared_from"], "scan")

    def test_a_stop_in_the_infrared_keeps_the_preview(self):
        drv, _ = self.infrared_asked()
        real = drv.frame

        def stopped(dpi, exposure=1, progress=None, infrared=False):
            if infrared:
                raise scanner.Stopped("cancelled in the pass", cancelled=True, home=True, lines=1, of_lines=2)
            return real(dpi, exposure, progress, infrared)
        drv.frame = stopped
        s = self.scan(600)
        self.assertTrue((Path(s["last_scan"]) / "pass.raw").exists())
        self.assertIsNotNone(s["advice"])
        self.assertIsNone(s["error"])
        self.assertFalse(s["infrared_ready"])

    def test_a_holder_that_was_moved_is_told(self):
        rng = np.random.default_rng(8)
        w, p = d8.WINDOWS[1200], d8.WINDOWS[600]
        coarse = np.kron(rng.uniform(4000, 30000, (180, 260)), np.ones((8, 8)))  # the film at 1200
        top, left = (w.feed - p.feed) * 1200 // 14400, (w.first - p.first) * 1200 // 7200
        for moved, same in ((0, True), (6, False), (300, False)):
            with self.subTest(moved=moved):
                fine = coarse[100 + top + moved:, 100 + left:][:1140, :1660]
                seen = coarse[100:, 100:][:1200, :1728].reshape(600, 2, 864, 2).mean((1, 3))
                three = lambda x: np.repeat(x[..., None], 3, 2).astype("<u2")  # noqa: E731
                self.assertEqual(e.stands(three(seen), three(fine), 1200), same)

    def test_refused_options(self):
        self.station.prepare()
        wait(self.station)
        for options in ({"dpi": 2400}, {"dpi": 1200, "exposure": 9}, {"dpi": 7200, "exposure": 5}, {"dpi": 1200, "exposure": "long"},
                        {"dpi": 600, "exposure": 2}, {"dpi": 1200, "mirror": 1}, {"dpi": 1200, "colours": 1}, {"dpi": 7200, "colours": True}):
            with self.subTest(**options):
                self.assertTrue(self.station.frame(options))
                self.assertEqual(self.station.snapshot()["error"]["kind"], "refused")
        self.assertFalse((self.dir / "scans").exists() and any((self.dir / "scans").iterdir()))

    def test_a_scanner_started_elsewhere_is_not_scanned(self):
        class Elsewhere(simulated.SimulatedDriver8200i):
            started_here = False

            def connect(self):
                self.state = "started"  # as another program left it
                return super().connect()
        station = scanner.Station(lambda report: Elsewhere(self.dir / "stored.raw", report, 0.05), self.dir / "s3")
        station.prepare()
        s = wait(station)
        self.assertIn("another program", s["error"]["text"])
        self.assertIsNot(s["holder"], True)

    def test_another_scanning_program_runs(self):
        for program in ("VueScan", "SilverFast", "QuickScan Plus"):
            with self.subTest(program):
                d = driver.Driver(open_io=lambda: self.fail("opened"), app_running=lambda p=program: p)
                with self.assertRaises(driver.VendorAppRunning) as caught:
                    d.connect()
                self.assertEqual(caught.exception.program, program)

    def test_process_names(self):
        from unittest import mock
        for output, want in (("launchd\nVueScan\n", "VueScan"), ("/Applications/SilverFast 9/SilverFast 9.app/x\n", "SilverFast"),
                             ("QuickScan Plus\n", "QuickScan Plus"), ("launchd\nPython\n", "")):
            with self.subTest(output), mock.patch.object(driver.subprocess, "run", return_value=mock.Mock(stdout=output)):
                self.assertEqual(driver.scan_app_running(), want)

    def test_not_an_8200i(self):
        station = scanner.Station(lambda report: simulated.SimulatedDriver(self.dir / "stored.raw", report, 0.05, 0.01), self.dir / "s2")
        station.prepare()
        wait(station)
        station.frame({"dpi": 1200})
        self.assertEqual(station.snapshot()["error"]["text"], "Not an 8200i.")


if __name__ == "__main__":
    unittest.main()
