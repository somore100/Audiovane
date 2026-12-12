import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import downloads
from engines import base


def _file(path, size):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.truncate(size)


class TrackerTest(unittest.TestCase):
    def test_progress_per_item_and_shared_bar(self):
        t = downloads.Tracker()
        self.assertTrue(t.add("xtts", "XTTS-v2"))
        self.assertFalse(t.add("xtts", "XTTS-v2"))        # a second click does nothing
        self.assertTrue(t.add("kokoro", "Kokoro"))
        self.assertEqual(t.status_text("kokoro"), "Queued")
        t.progress("xtts", 8, 100)
        t.start("kokoro")
        self.assertEqual(t.summary(), "XTTS-v2 8%, Kokoro Working...")
        self.assertIsNone(t.percent())                    # two items: no jumping bar
        t.finish("kokoro")
        self.assertEqual(t.percent(), 8)
        t.finish("xtts", "no network")
        self.assertFalse(t.busy())
        self.assertEqual(t.errors, ["XTTS-v2: no network"])
        t.add("vosk_models", "Vosk")
        self.assertEqual(t.errors, [])                    # new batch starts clean

    def test_who_takes_turns(self):
        self.assertIs(downloads.lock_for("tts_pkg"), downloads.lock_for("vosk_pkg"))
        self.assertIs(downloads.lock_for("vctk"), downloads.lock_for("xtts"))
        self.assertIsNot(downloads.lock_for("kokoro"), downloads.lock_for("whisper"))


class PartialModelTest(unittest.TestCase):
    def test_partial_model_is_not_complete_and_is_removed(self):
        with tempfile.TemporaryDirectory() as d:
            model = os.path.join(d, "model")
            _file(os.path.join(model, "model.pth"), 500)
            self.assertFalse(base.model_complete(model, 1000))
            base.remove_incomplete(model, 1000)
            self.assertFalse(os.path.exists(model))

    def test_missing_companion_file_is_incomplete(self):
        with tempfile.TemporaryDirectory() as d:
            _file(os.path.join(d, "model.pth"), 2000)
            self.assertFalse(base.model_complete(d, 1000, ("vocab.json",)))
            _file(os.path.join(d, "vocab.json"), 10)
            self.assertTrue(base.model_complete(d, 1000, ("vocab.json",)))
            base.remove_incomplete(d, 1000, ("vocab.json",))
            self.assertTrue(os.path.isdir(d))                # complete models stay


if __name__ == "__main__":
    unittest.main()
