"""Wiring of the one-step undo (Reset frame, Copy to all frames) and of the question before Trim cuts again, read from the page files."""
import unittest
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"


class UndoPage(unittest.TestCase):
    def test_reset_and_copy_keep_the_settings_they_replace(self):
        js = (STATIC / "main.js").read_text()
        self.assertEqual(js.count("structuredClone(state.settings)"), 2)
        for name in ("Undo reset", "Undo copy"):
            self.assertIn(name, js)

    def test_any_change_or_another_frame_ends_the_undo(self):
        js = (STATIC / "main.js").read_text()
        self.assertIn("function changed(flush = false) {\n  undo = null;", js)
        self.assertIn("state.frame = n;\n  undo = null;", js)

    def test_the_buttons_keep_their_icons(self):
        js = (STATIC / "main.js").read_text()
        self.assertNotIn('$(id).textContent', js)

    def test_trim_asks_before_dropping_hand_made_frames(self):
        js = (STATIC / "cut.js").read_text()
        i = js.index('$("cut-trim").onchange')
        self.assertIn("confirm(", js[i:i + 400])
        self.assertIn('$("cut-trim").value = trimBefore', js[i:i + 400])


if __name__ == "__main__":
    unittest.main()
