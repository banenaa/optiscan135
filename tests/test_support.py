"""The log, the report of a problem, the look for a newer release and the links of app/support.py, without a network."""
import json
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
import support  # noqa: E402


def release(tag="v9.9.9", url=None, body="notes"):
    return {"tag_name": tag, "html_url": url or f"https://github.com/{support.REPO}/releases/tag/{tag}", "body": body}


class NumbersTests(unittest.TestCase):
    def test_numbers(self):
        self.assertEqual(support.numbers("v0.10.2"), (0, 10, 2))
        self.assertGreater(support.numbers("0.10.2"), support.numbers("0.9"))
        self.assertEqual(support.numbers("1.2.0rc1"), (1, 2, 0))
        self.assertEqual(support.numbers("V1.0"), (1, 0))
        self.assertEqual(support.numbers("junk"), ())


class CheckUpdateTests(unittest.TestCase):
    def setUp(self):
        support._checked = None
        self.addCleanup(setattr, support, "_checked", None)

    def test_newer_same_older(self):
        got = support.check_update(True, fetch=lambda u: release("v0.2.0"), current="0.1.0")
        self.assertTrue(got["newer"])
        self.assertEqual((got["current"], got["latest"]), ("0.1.0", "0.2.0"))
        self.assertFalse(support.check_update(True, fetch=lambda u: release("v0.1.0"), current="0.1.0")["newer"])
        self.assertFalse(support.check_update(True, fetch=lambda u: release("v0.0.9"), current="0.1.0")["newer"])

    def test_asks_the_latest_release_url(self):
        fetch = mock.Mock(return_value=release())
        support.check_update(True, fetch=fetch, current="0.1.0")
        fetch.assert_called_once_with(support.LATEST)

    def test_error_is_said_not_raised(self):
        def boom(url):
            raise OSError("no network")
        got = support.check_update(True, fetch=boom, current="0.1.0")
        self.assertEqual(set(got), {"current", "error"})
        self.assertIn("no network", got["error"])

    def test_foreign_release_link_is_replaced(self):
        got = support.check_update(True, fetch=lambda u: release(url="https://evil.example/x"), current="0.1.0")
        self.assertEqual(got["url"], support.LINKS["releases"])
        got = support.check_update(True, fetch=lambda u: release(url=f"https://github.com/{support.REPO}-evil/x"), current="0.1.0")
        self.assertEqual(got["url"], support.LINKS["releases"])
        own = f"https://github.com/{support.REPO}/releases/tag/v9"
        self.assertEqual(support.check_update(True, fetch=lambda u: release(url=own), current="0.1.0")["url"], own)

    def test_cache(self):
        fetch = mock.Mock(return_value=release())
        support.check_update(fetch=fetch, current="0.1.0")
        support.check_update(fetch=fetch, current="0.1.0")
        self.assertEqual(fetch.call_count, 1)
        support.check_update(True, fetch=fetch, current="0.1.0")
        self.assertEqual(fetch.call_count, 2)


class LinkTests(unittest.TestCase):
    def setUp(self):
        support._checked = None
        self.addCleanup(setattr, support, "_checked", None)

    def test_unknown_opens_nothing(self):
        with mock.patch("webbrowser.open") as op:
            self.assertFalse(support.open_link("nope"))
            self.assertFalse(support.open_link(""))
        op.assert_not_called()

    def test_support(self):
        with mock.patch("webbrowser.open") as op:
            self.assertTrue(support.open_link("support"))
        op.assert_called_once_with("https://ko-fi.com/nordiclab")

    def test_release_uses_the_last_check(self):
        with mock.patch("webbrowser.open") as op:
            support.open_link("release")
            support._checked = {"url": "https://github.com/x/y/"}
            support.open_link("release")
        self.assertEqual([c.args[0] for c in op.call_args_list], [support.LINKS["releases"], "https://github.com/x/y/"])


class LogAndReportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name) / "logs"
        saved = (sys.stdout, sys.stderr, sys.excepthook, threading.excepthook)

        def restore():
            sys.stdout, sys.stderr, sys.excepthook, threading.excepthook = saved
        self.addCleanup(restore)

    def test_report(self):
        self.folder.mkdir()
        home = str(Path.home())
        (self.folder / support.LOG_NAME).write_text(f"opened {home}/Documents/x\n")
        path = support.report({"state": "ready", "n": 3}, folder=self.folder)
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            self.assertIn("report.txt", names)
            self.assertIn(support.LOG_NAME, names)
            log = z.read(support.LOG_NAME).decode()
            text = z.read("report.txt").decode()
        self.assertNotIn(home, log)
        self.assertIn("~/Documents/x", log)
        self.assertEqual(json.loads(text.split("Scanner:\n", 1)[1]), {"state": "ready", "n": 3})

    def test_report_without_log_or_state(self):
        path = support.report(None, folder=self.folder)
        with zipfile.ZipFile(path) as z:
            self.assertEqual(z.namelist(), ["report.txt"])
            self.assertIn("not asked", z.read("report.txt").decode())

    def test_start_log(self):
        path = support.start_log(self.folder)
        self.assertEqual(path, self.folder / support.LOG_NAME)
        print("hello log")
        text = path.read_text()
        self.assertIn(f"OptiScan 135 {support.__version__}", text)
        self.assertIn("hello log", text)

    def test_log_is_rotated(self):
        self.folder.mkdir()
        (self.folder / support.LOG_NAME).write_text("x" * 100)
        with mock.patch.object(support, "LOG_LIMIT", 10):
            path = support.start_log(self.folder)
        self.assertEqual((self.folder / (support.LOG_NAME + ".1")).read_text(), "x" * 100)
        self.assertNotIn("xxxx", path.read_text())

    def test_start_log_unwritable(self):
        blocker = Path(self.tmp.name) / "file"
        blocker.write_text("")
        self.assertIsNone(support.start_log(blocker / "sub"))


if __name__ == "__main__":
    unittest.main()
