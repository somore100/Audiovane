"""Long texts are cut into pieces so that progress can be shown and Stop works."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    import audio_fx        # needs numpy
except ImportError:
    audio_fx = None


@unittest.skipUnless(audio_fx, "needs numpy")
class Chunks(unittest.TestCase):
    def test_pieces_stay_short_and_nothing_is_lost(self):
        text = ("The train left at seven. Most passengers were asleep!\n" * 40
                + "a very long line without any punctuation " * 30)
        chunks = audio_fx.speech_chunks(text)
        self.assertGreater(len(chunks), 5)
        self.assertLessEqual(max(len(c) for c in chunks), 261)      # one long sentence
        self.assertEqual(" ".join(chunks).split(), text.split())

    def test_lines_without_punctuation_keep_their_line_break(self):
        self.assertEqual(audio_fx.speech_chunks("one\ntwo\nthree."), ["one\ntwo\nthree."])
        self.assertEqual(audio_fx.speech_chunks("One. Two."), ["One. Two."])

    def test_empty_text(self):
        self.assertEqual(audio_fx.speech_chunks("  \n ... "), [])


if __name__ == "__main__":
    unittest.main()
