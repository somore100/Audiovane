import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import generate

VOICES = [dict(engine="vctk", voice="p225", label="Anna (p225)"),
          dict(engine="xtts", voice="Damien Black", label="Damien Black"),
          dict(engine="qwen3", voice="Ryan", label="Ryan  -  male")]


class GenerateTest(unittest.TestCase):
    def test_colon_means_equals_but_text_is_left_alone(self):
        a = generate.parse(["--model:xtts", "--voice:jamal", "note: i love cookies!"])
        self.assertEqual((a.model, a.voice, a.text), ("xtts", "jamal", ["note: i love cookies!"]))

    def test_voice_finds_its_engine(self):
        self.assertEqual(generate.pick(VOICES, None, "ryan"), ("qwen3", "Ryan"))
        self.assertEqual(generate.pick(VOICES, None, "xtts:damien black"), ("xtts", "Damien Black"))
        self.assertEqual(generate.pick(VOICES, None, "anna"), ("vctk", "p225"))

    def test_unknown_voice_and_missing_engine_are_errors(self):
        with self.assertRaises(ValueError):
            generate.pick(VOICES, "xtts", "nobody")
        with self.assertRaises(ValueError):
            generate.pick(VOICES, "kokoro", None)

    def test_files_are_named_like_the_app_names_them(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(os.path.basename(generate.new_file(d)), "ai_voice1.wav")
            self.assertEqual(os.path.basename(generate.new_file(d)), "ai_voice2.wav")

    def test_own_recording_by_name(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "jamal.wav")
            open(path, "wb").close()
            self.assertEqual(generate.own_recording("jamal", d), path)
            self.assertIsNone(generate.own_recording("nobody", d))


if __name__ == "__main__":
    unittest.main()
