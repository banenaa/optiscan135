"""A scan opened frame by frame (app/server.py: Scan._build, Densities, film_head, Scan.info before "ready", the cache
written through a file of its own, the automatic turn after "ready"): the frames come one after another and are the
same pictures and numbers as when all were made before anything was shown."""

import http.client
import json
import sys
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
import orient  # noqa: E402
import server  # noqa: E402
server.AUTO_TURN = False  # the tests open scans without asking the turn model about every frame
server.BACKGROUND = False  # and without work done ahead in a thread
from optiscan import frames  # noqa: E402
from optiscan.picture import develop, negative  # noqa: E402

W = frames.WIDTH
LINES = 731  # no whole pass has so many lines: read as 3600 dpi, where the numbers are measured on the previews
WINDOWS = [[40, 250, 1000, 2200], [260, 470, 1000, 2200], [480, 690, 1000, 2200]]
_pass = None


def small_pass() -> bytes:
    """A few lines of a 3600 dpi pass: the holder dark, and in three windows a negative with slow waves of density, each
    frame denser than the one before."""
    global _pass
    if _pass is None:
        rng = np.random.default_rng(5)
        data = np.full((LINES, W, 3), 600, "<u2")
        data += rng.integers(0, 40, data.shape, dtype="<u2")
        for i, (x0, x1, y0, y1) in enumerate(WINDOWS):
            lines, pixels = np.arange(x1 - x0 + 30)[:, None], np.arange(y1 - y0)[None, :]
            level = (9000 + 3000 * i) + 14000 * (0.5 + 0.5 * np.sin(lines / 40 + pixels / 300))
            data[x0 : x1 + 30, y0:y1] = (level[..., None] * np.array([1.0, 0.8, 0.6]) * rng.uniform(0.97, 1.03, level.shape + (3,))).astype("<u2")
        _pass = data.tobytes()
    return _pass


def pictures(count=3, seed=3):
    """Pictures as the previews of a scan are: float32, film all over."""
    rng = np.random.default_rng(seed)
    return [(rng.uniform(6000 + 2000 * i, 50000, (120, 180, 3)) * np.array([1.0, 0.8, 0.6])).astype(np.float32) for i in range(count)]


class Head(unittest.TestCase):
    """film_head and one frame at a time give the numbers develop.measure gives of all at once, to the last digit."""

    def one_by_one(self, pics, strip, positive):
        head = server.film_head(pics, strip, positive)
        return {**head, "frames": [develop.measure([p], head, positive, auto=True)["frames"][0] for p in pics]}

    def test_a_negative_measured_on_its_own_pictures(self):
        pics = pictures()
        whole = develop.measure(pics, None, False, auto=True)
        self.assertEqual(json.dumps(self.one_by_one(pics, None, False)), json.dumps(whole))  # the order of the keys too: the meta is this text
        self.assertEqual(server.film_head(pics, None, False)["frames"], [])

    def test_a_negative_with_the_numbers_of_its_film(self):
        film = develop.measure(pictures(4, seed=8), None, False, auto=True)
        strip = {k: film[k] for k in ("auto", "low", "high", "balance", "exposure")}
        pics = pictures(2)
        self.assertEqual(json.dumps(self.one_by_one(pics, strip, False)), json.dumps(develop.measure(pics, strip, False, auto=True)))

    def test_a_positive(self):
        film = develop.measure(pictures(4, seed=8), None, True, auto=True)
        strip = {k: film[k] for k in ("low", "high", "balance", "exposure")}
        pics = pictures(2)
        self.assertEqual(json.dumps(self.one_by_one(pics, strip, True)), json.dumps(develop.measure(pics, strip, True, auto=True)))
        self.assertIsNone(server.film_head(pics, None, True))  # measured on its own pictures: all at once

    def test_on_threads_the_same(self):
        from concurrent.futures import ThreadPoolExecutor
        pics = pictures()
        with ThreadPoolExecutor(3) as pool:
            self.assertEqual(json.dumps(server.film_head(pics, None, False, pool.map)), json.dumps(server.film_head(pics, None, False)))


class Lazy(unittest.TestCase):
    def test_a_density_is_made_once_when_first_asked_for(self):
        calls = []

        def slow(n, preview):
            calls.append(n)
            time.sleep(0.1)
            return preview * 2

        d = server.Densities(slow)
        d.offer(2, np.ones((4, 5, 3), np.float32))
        d.offer(1, np.ones((6, 7, 3), np.float32))
        self.assertEqual((sorted(d), len(d), 1 in d, 3 in d, d.shape(1)), ([1, 2], 2, True, False, (6, 7, 3)))
        self.assertEqual(calls, [])  # nothing developed by being listed
        got = []
        threads = [threading.Thread(target=lambda: got.append(d[1])) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(calls, [1])
        self.assertTrue(all(g is got[0] for g in got))
        self.assertTrue(np.array_equal(d[1], np.full((6, 7, 3), 2, np.float32)))
        with self.assertRaises(KeyError):
            d[3]

    def test_a_cache_file_is_whole_or_not_there(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "preview-1-p.npy"
            server.keep_file(path, lambda fh: np.save(fh, np.arange(6)))
            self.assertTrue(np.array_equal(np.load(path), np.arange(6)))

            def broken(fh):
                fh.write(b"half")
                raise OSError("disk full")

            with self.assertRaises(OSError):
                server.keep_file(path, broken)
            self.assertTrue(np.array_equal(np.load(path), np.arange(6)))  # the file of before, not half of the new one
            self.assertEqual([p.name for p in Path(tmp).iterdir()], ["preview-1-p.npy"])

    def test_threads_by_the_size_of_a_frame(self):
        self.assertEqual(server.workers(1.0), min(4, server.os.cpu_count() or 2))
        self.assertEqual(server.workers(server.OPEN_MEMORY), 1)
        self.assertEqual(server.workers(10 * server.OPEN_MEMORY), 1)


class Opened(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.scans = Path(self.tmp.name) / "scans"
        self.folder = self.scans / "film"
        self.folder.mkdir(parents=True)
        (self.folder / "pass.raw").write_bytes(small_pass())
        (self.folder / server.CUT_FILE).write_text(json.dumps({"windows": WINDOWS}))
        p = mock.patch.object(server, "SCANS", self.scans)
        p.start()
        self.addCleanup(p.stop)

    def as_before(self, mirror=False):
        """(previews, numbers, densities) made the way a scan was opened before: one frame after another, the numbers of all at once."""
        data = np.frombuffer(small_pass(), dtype="<u2").reshape(-1, W, 3)
        gains = server.stripes.gains(data, 3600)
        previews = [negative.binned(negative.window(data, *w, 3600, mirror, gains), 3) for w in WINDOWS]
        numbers = server.strip_numbers(data, WINDOWS, 3600, mirror, gains, previews)
        return previews, numbers, [develop.density(p, numbers, n) for n, p in enumerate(previews, 1)]

    def test_the_scan_is_the_same_as_made_all_at_once(self):
        previews, numbers, densities = self.as_before()
        scan = server.Scan(self.folder, False)
        scan.load()
        self.assertIsNone(scan.error)
        self.assertTrue(scan.ready)
        self.assertEqual(scan.dpi, 3600)
        self.assertEqual(json.dumps(scan.numbers), json.dumps(numbers))
        self.assertEqual(sorted(scan.density), [1, 2, 3])
        for n in (1, 2, 3):
            self.assertTrue(np.array_equal(scan.density[n], densities[n - 1]), n)
            self.assertTrue(np.array_equal(np.load(scan.cache / f"preview-{n}-{scan.tag()}.npy"), previews[n - 1]), n)
            self.assertTrue(np.array_equal(scan.level(n, 0), densities[n - 1]), n)
            self.assertTrue(np.array_equal(scan.level(n, 2), negative.binned(densities[n - 1], 4).astype(np.float32)), n)
        self.assertEqual(json.loads((scan.cache / f"meta-{scan.ktag()}.json").read_text())["numbers"], numbers)
        self.assertEqual([p.name for p in scan.cache.iterdir() if p.name.endswith(".tmp")], [])
        info = scan.info()
        self.assertEqual(([f["number"] for f in info["frames"]], info["count"], info["turning"], info["turned"]), ([1, 2, 3], 3, False, []))
        self.assertEqual([(f["width"], f["height"]) for f in info["frames"]], [(d.shape[1], d.shape[0]) for d in densities])
        # opened again from the cache: the same pictures, each developed only when it is asked for
        with mock.patch.object(develop, "density", wraps=develop.density) as made:
            again = server.Scan(self.folder, False)
            again.load()
            self.assertTrue(again.ready)
            self.assertEqual(made.call_count, 0)
            self.assertEqual(json.dumps(again.info()["frames"]), json.dumps(info["frames"]))
            self.assertTrue(np.array_equal(again.density[2], densities[1]))
            again.density[2]
            self.assertEqual(made.call_count, 1)
        self.assertEqual(again.strip_jpg, scan.strip_jpg)
        self.assertEqual(again.thumb(1), scan.thumb(1))

    def test_the_first_frame_is_shown_while_the_second_is_measured(self):
        previews, numbers, densities = self.as_before()
        go, real = threading.Event(), develop.measure

        def measure(pics, strip=None, positive=False, stock=None, auto=False):
            pics = list(pics)
            if len(pics) == 1 and pics[0].shape == previews[1].shape and np.array_equal(pics[0], previews[1]):
                go.wait(20)  # frame 2 is held up
            return real(pics, strip, positive, stock, auto)

        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        port = httpd.server_address[1]

        def ask(path):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            try:
                c.request("GET", path, headers={"Host": f"127.0.0.1:{port}"})
                r = c.getresponse()
                return r.status, r.read()
            finally:
                c.close()

        scan = server.Scan(self.folder, False)
        with mock.patch.object(develop, "measure", measure), mock.patch.object(server.Handler, "scan", scan):
            worker = threading.Thread(target=scan.load)
            worker.start()
            try:
                until = time.time() + 20
                while time.time() < until and not (1 in scan.density and 3 in scan.density):
                    time.sleep(0.01)
                info = scan.info()
                self.assertFalse(info["ready"])
                self.assertEqual(([f["number"] for f in info["frames"]], info["count"]), ([1], 3))  # frame 3 is made, but the page counts on a row from the first
                self.assertEqual((info["frames"][0]["black"], info["frames"][0]["white"], info["frames"][0]["pivot"]),
                                 tuple(numbers["frames"][0][k] for k in ("black", "white", "pivot")))  # the numbers it keeps
                self.assertEqual(info["strip"]["exposure"], numbers["exposure"])
                self.assertIsNotNone(info["frames"][0]["fill"])
                self.assertTrue(np.array_equal(scan.density[1], densities[0]))
                self.assertNotIn(2, scan.density)
                status, body = ask("/api/frame/1/density?level=0")
                self.assertEqual((status, body), (200, np.round(densities[0] * 65535).astype("<u2").tobytes()))
                self.assertEqual(ask("/api/frame/1/thumb.jpg")[0], 200)
                self.assertEqual(ask("/api/frame/1/settings")[0], 200)
                self.assertEqual(ask("/api/frame/2/density?level=0")[0], 503)
                self.assertEqual(ask("/api/frame/2/settings")[0], 503)
                self.assertEqual(ask("/api/strip.jpg")[0], 503)
                self.assertEqual(ask("/api/cut")[0], 503)
                self.assertFalse(json.loads(ask("/api/scan")[1])["ready"])
                early = scan.thumb(1)
            finally:
                go.set()
                worker.join(30)
            self.assertIsNone(scan.error)
            self.assertTrue(scan.ready)
            self.assertEqual(json.dumps(scan.numbers), json.dumps(numbers))
            self.assertEqual([f["number"] for f in scan.info()["frames"]], [1, 2, 3])
            self.assertEqual(scan.thumb(1), early)  # what was shown early is what stays
            self.assertEqual(ask("/api/strip.jpg")[0], 200)

    def test_a_scan_below_3600_is_measured_all_at_once(self):
        with mock.patch.object(server.frames, "dpi_of", return_value=1800):
            scan = server.Scan(self.folder, False)
            with mock.patch.object(server, "film_head", side_effect=AssertionError("asked for")):
                scan.load()
        self.assertIsNone(scan.error)
        self.assertEqual([f["number"] for f in scan.info()["frames"]], [1, 2, 3])

    # ---- the automatic turn after the scan is shown ----
    def turning(self, turn=90):
        return (mock.patch.object(server, "AUTO_TURN", True), mock.patch.object(server, "auto_turn_chosen", return_value=True),
                mock.patch.object(orient, "available", return_value=True), mock.patch.object(orient, "turn", return_value=(turn, 0.99)))

    def test_in_the_background_the_scan_is_ready_before_its_frames_are_turned(self):
        looking, go = threading.Event(), threading.Event()

        def turn(picture):
            looking.set()
            go.wait(20)
            return 90, 0.99

        a, b, c, _ = self.turning()
        with a, b, c, mock.patch.object(orient, "turn", turn), mock.patch.object(server, "BACKGROUND", True), mock.patch.object(server.Scan, "table_jpg", return_value=b""):
            scan = server.Scan(self.folder, False)
            scan.load()
            try:
                self.assertTrue(scan.ready)
                self.assertTrue(looking.wait(20))
                info = scan.info()
                self.assertEqual((info["ready"], info["turning"], info["turned"]), (True, True, []))
                self.assertEqual(scan.settings(1)["rotation"], 0)
                scan.put_frame_settings(2, {**scan.settings(2), "brightness": 3.0}, 0)  # the person edits frame 2 meanwhile
            finally:
                go.set()
            until = time.time() + 20
            while time.time() < until and scan.info()["turning"]:
                time.sleep(0.01)
            until = time.time() + 20
            while time.time() < until and any(t.name.startswith("optiscan-bg") for t in threading.enumerate()):
                time.sleep(0.01)
        info = scan.info()
        self.assertEqual((info["turning"], info["turned"]), (False, [1, 3]))
        self.assertEqual([scan.settings(n)["rotation"] for n in (1, 2, 3)], [90, 0, 90])  # frame 2 was touched: left as it lies
        self.assertEqual(scan.settings(2)["brightness"], 3.0)
        self.assertEqual(scan.turned_by(), {"1": "auto", "3": "auto"})
        self.assertTrue((scan.cache / f"meta-{scan.ktag()}.json").exists())  # the cache was written after the scan was ready
        self.assertEqual([p.name for p in scan.cache.iterdir() if p.name.endswith(".tmp")], [])

    def test_a_frame_edited_before_the_scan_was_ready_is_not_turned(self):
        scan = server.Scan(self.folder, False)
        self.assertEqual(scan.touched, set())  # from the start: a frame is shown, and can be edited, before `ready`
        scan.windows, scan.dpi = [tuple(w) for w in WINDOWS], 3600
        scan.put_frame_settings(2, {"brightness": 2.0}, 0)
        self.assertEqual(scan.touched, {2})
        a, b, c, d = self.turning(90)
        with a, b, c, d:
            scan.load()
        self.assertEqual([scan.settings(n)["rotation"] for n in (1, 2, 3)], [90, 0, 90])
        self.assertIsNone(scan.touched)  # the turn has ended: nothing more to leave alone

    def test_a_save_that_has_not_heard_of_the_turn_keeps_it(self):
        scan = server.Scan(self.folder, False)
        scan.load()
        a, b, c, d = self.turning(270)
        with a, b, c, d:
            self.assertEqual(scan.turn_new(), [1, 2, 3])
        # the page read frame 1 before the turn (turn 0) and saves another change: the turn stays, and nobody turned by hand
        out = scan.put_frame_settings(1, {**scan.settings(1), "rotation": 0, "brightness": 4.0}, 0)
        self.assertEqual((out["rotation"], out["brightness"]), (270, 4.0))
        self.assertEqual(scan.turned_by()["1"], "auto")
        # it has heard (the answer said 270) and the person turns the frame back: a turn by hand
        out = scan.put_frame_settings(1, {**scan.settings(1), "rotation": 0}, 270)
        self.assertEqual(out["rotation"], 0)
        self.assertEqual(scan.turned_by()["1"], "hand")
        # a save that does not say what it had is taken as it is, as before
        self.assertEqual(scan.put_frame_settings(2, {**scan.settings(2), "rotation": 0})["rotation"], 0)
        self.assertEqual(scan.turned_by()["2"], "hand")
        # the turn the page sends is not the one it had: the person turned the frame, whatever happened here
        self.assertEqual(scan.put_frame_settings(3, {**scan.settings(3), "rotation": 180}, 0)["rotation"], 180)
        self.assertEqual(scan.turned_by()["3"], "hand")

    def test_without_background_work_the_frames_are_turned_before_ready(self):
        a, b, c, d = self.turning(180)
        with a, b, c, d:
            scan = server.Scan(self.folder, False)
            scan.load()
        self.assertEqual([scan.settings(n)["rotation"] for n in (1, 2, 3)], [180, 180, 180])
        self.assertEqual((scan.info()["turning"], scan.info()["turned"]), (False, [1, 2, 3]))

    def test_a_file_left_half_written_long_ago_is_taken_away(self):
        import os
        cache = self.folder / "app-cache"
        cache.mkdir()
        old, new = cache / "preview-1-p.npy.1-2.tmp", cache / "preview-2-p.npy.3-4.tmp"
        old.write_bytes(b"half")
        new.write_bytes(b"half")  # another opening may be writing it now
        os.utime(old, (time.time() - 3600, time.time() - 3600))
        scan = server.Scan(self.folder, False)
        scan.load()
        self.assertIsNone(scan.error)
        self.assertEqual((old.exists(), new.exists()), (False, True))

    def test_the_turn_by_the_button_and_a_scan_handed_on_wait_for_the_turn_at_work(self):
        text = (ROOT / "app" / "server.py").read_text()
        self.assertIn("self.settled()", text.split("def turn_upright(")[1].split("if undo:")[0])
        handed = text.split("def handed_scan(")[1].split("def raw_crop(")[0]
        self.assertIn("shown.settled()", handed)
        self.assertIn("scan.settled()", handed)
        page = (ROOT / "app" / "static" / "main.js").read_text()
        self.assertIn("scan.turning || (early && scan.turned?.length)", page)  # a turn that ended before the page saw "ready"

    def test_an_export_waits_for_the_turn_at_work(self):
        scan = server.Scan(self.folder, False)
        scan.load()
        scan.settled(5)  # nothing at work: at once
        scan.turning = True
        threading.Timer(0.2, lambda: setattr(scan, "turning", False)).start()
        began = time.time()
        scan.settled(5)
        self.assertFalse(scan.turning)
        self.assertLess(time.time() - began, 3)
        self.assertIn("scan.settled()", (ROOT / "app" / "server.py").read_text().split('if parts[1:] == ["export"] and method == "POST":')[1][:200])


class Page(unittest.TestCase):
    """What the page's part of it rests on, read from the sources."""

    def test_the_page_asks_often_while_a_scan_opens_and_shows_small_levels_first(self):
        main = (ROOT / "app" / "static" / "main.js").read_text()
        self.assertIn("setTimeout(r, 150)", main)
        self.assertNotIn("setTimeout(r, 700)", main)
        self.assertIn("Promise.all([2, 3].map(level))", main)
        self.assertIn("Promise.all([0, 1].map(level))", main)
        self.assertIn("?was=", main)
        self.assertLess(main.index("await entry.whole;"), main.index("for (const m of [n + 1, n - 1])"))  # the neighbours after the whole frame
        scanner_js = (ROOT / "app" / "static" / "scanner.js").read_text()
        self.assertNotIn("setTimeout(r, 400)", scanner_js)


if __name__ == "__main__":
    unittest.main()
