"""app/desktop.py: what the editor asks of the system, never a real dialog or file manager in the tests."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import desktop  # noqa: E402


class ChooseFolderTests(unittest.TestCase):
    def tearDown(self):
        desktop.CHOOSER = None

    def test_the_window_dialog_comes_first(self):
        desktop.CHOOSER = lambda prompt: "/some/folder/"
        with mock.patch.object(desktop.subprocess, "run") as run:
            self.assertEqual(desktop.choose_folder("Pick"), Path("/some/folder"))
            run.assert_not_called()

    def test_a_closed_dialog_is_none(self):
        desktop.CHOOSER = lambda prompt: None
        self.assertIsNone(desktop.choose_folder("Pick"))

    def test_applescript_on_a_mac(self):
        with mock.patch.multiple(desktop, MAC=True, WINDOWS=False), mock.patch.object(desktop.subprocess, "run") as run:
            run.return_value = mock.Mock(returncode=0, stdout="/Users/x/Scans/\n")
            self.assertEqual(desktop.choose_folder("Pick"), Path("/Users/x/Scans"))
            self.assertEqual(run.call_args[0][0][:2], ["osascript", "-e"])
            run.return_value = mock.Mock(returncode=1, stdout="")
            self.assertIsNone(desktop.choose_folder("Pick"))

    def test_powershell_on_windows(self):
        with mock.patch.multiple(desktop, MAC=False, WINDOWS=True), mock.patch.object(desktop.subprocess, "run") as run:
            run.return_value = mock.Mock(returncode=0, stdout="C:\\\\Scans\\r\\n")
            self.assertIsNotNone(desktop.choose_folder("Pick"))
            self.assertEqual(run.call_args[0][0][0], "powershell")

    def test_linux_uses_zenity_or_says_there_is_no_dialog(self):
        with mock.patch.multiple(desktop, MAC=False, WINDOWS=False), mock.patch.object(desktop.subprocess, "run") as run:
            with mock.patch.object(desktop.shutil, "which", side_effect=lambda n: "/usr/bin/zenity" if n == "zenity" else None):
                run.return_value = mock.Mock(returncode=0, stdout="/home/x/Scans\n")
                self.assertEqual(desktop.choose_folder("Pick"), Path("/home/x/Scans"))
                self.assertEqual(run.call_args[0][0][0], "zenity")
            with mock.patch.object(desktop.shutil, "which", return_value=None), self.assertRaises(desktop.NoDialog):
                desktop.choose_folder("Pick")


class ShowFolderTests(unittest.TestCase):
    """Showing a folder must never start anything: the folder may be one another program named, and it may have been
    changed since it was looked at."""

    def test_a_mac_reveals_the_folder_and_does_not_open_it(self):
        with mock.patch.multiple(desktop, MAC=True, WINDOWS=False), mock.patch.object(desktop.subprocess, "run") as run:
            desktop.show_folder(Path("/Users/x/Scans"))
        self.assertEqual(run.call_args[0][0], ["open", "-R", "/Users/x/Scans"])

    def test_windows_selects_the_folder_and_starts_no_file(self):
        with mock.patch.multiple(desktop, MAC=False, WINDOWS=True), mock.patch.object(desktop.subprocess, "run") as run, \
                mock.patch.object(desktop.os, "startfile", create=True) as start:
            desktop.show_folder(Path("C:/Scans"))
        start.assert_not_called()
        self.assertEqual(run.call_args[0][0], ["explorer", f"/select,{Path('C:/Scans')}"])


class PlacesTests(unittest.TestCase):
    def test_the_mac_keeps_its_folders(self):
        with mock.patch.multiple(desktop, MAC=True, WINDOWS=False):
            self.assertEqual(desktop.logs_dir(), Path.home() / "Library" / "Logs" / "OptiScan 135")
            self.assertEqual(desktop.settings_dir(), Path.home() / "Library" / "Application Support" / "OptiScan 135")
            self.assertEqual(desktop.web_storage_dir(), Path.home() / "Library" / "Application Support" / "OptiScan")

    def test_linux_follows_xdg(self):
        with mock.patch.multiple(desktop, MAC=False, WINDOWS=False), \
                mock.patch.dict(desktop.os.environ, {"XDG_STATE_HOME": "/s", "XDG_CONFIG_HOME": "/c"}):
            self.assertEqual(desktop.logs_dir(), Path("/s/optiscan-135/logs"))
            self.assertEqual(desktop.settings_dir(), Path("/c/optiscan-135"))

    def test_windows_uses_appdata(self):
        with mock.patch.multiple(desktop, MAC=False, WINDOWS=True), \
                mock.patch.dict(desktop.os.environ, {"LOCALAPPDATA": "/L", "APPDATA": "/R"}):
            self.assertEqual(desktop.logs_dir(), Path("/L/OptiScan 135/Logs"))
            self.assertEqual(desktop.settings_dir(), Path("/R/OptiScan 135"))


class BlockedLibraryTests(unittest.TestCase):
    def test_takes_the_mark_off_libraries_only(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ("a.dll", "b.txt"):
                Path(d, name).write_text("x")
                Path(d, f"{name}:Zone.Identifier").write_text("mark")
            desktop.unblock(Path(d))
            desktop.unblock(Path(d))  # nothing marked any more
            self.assertEqual(Path(d, "a.dll").read_text(), "x")
            self.assertFalse(Path(d, "a.dll:Zone.Identifier").exists())
            self.assertTrue(Path(d, "b.txt:Zone.Identifier").exists())

    def test_the_browser_stays_while_the_scanner_works(self):
        box, busy = mock.Mock(), mock.Mock(side_effect=[True, False])
        with mock.patch("ctypes.windll", mock.Mock(user32=mock.Mock(MessageBoxW=box)), create=True), \
                mock.patch.object(desktop, "_start") as start:
            desktop.in_browser("http://127.0.0.1:1/", busy)
        start.assert_called_once_with("http://127.0.0.1:1/")
        self.assertEqual(box.call_count, 2)


if __name__ == "__main__":
    unittest.main()
