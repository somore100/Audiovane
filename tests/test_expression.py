import os
import sys
import tempfile
import unittest

import numpy as np
import soundfile as sf

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import delivery  # noqa: E402
import expression  # noqa: E402
import kokoro_control  # noqa: E402

SR = 24000


def hum(seconds, low=110.0, high=130.0):
    """A buzzy voice-like tone that rises and falls between two pitches."""
    t = np.arange(int(SR * seconds)) / SR
    hz = (low + high) / 2 + (high - low) / 2 * np.sin(2 * np.pi * 1.5 * t)
    phase = 2 * np.pi * np.cumsum(hz) / SR
    return 0.2 * sum(np.sin(k * phase) / k for k in range(1, 8))


def spread(y):
    f0 = expression.pitch_track(y, SR)
    f0 = f0[f0 > 0]
    return 12 * np.log2(np.percentile(f0, 95) / np.percentile(f0, 5))


class ReadingTests(unittest.TestCase):
    def words(self, text, auto=True):
        said, words = delivery.read(text, auto)
        return said, {w.text.strip(".,!?").lower(): w for w in words}

    def test_marks_are_removed_and_remembered(self):
        said, words = self.words("a *very big* dog, VERY nice", auto=False)
        self.assertEqual(said, "a very big dog, very nice")
        self.assertEqual(words["big"].stress, 2)
        self.assertEqual(words["nice"].stress, 0)

    def test_drawn_out_spellings(self):
        for typed, plain, kind in (("shi-i-it", "shit", 2), ("shiiit", "shit", 1), ("nooo", "no", 1),
                                   ("goood", "good", 1), ("hellll", "hell", 1), ("reeeally", "really", 1),
                                   ("soooo", "so", 1)):
            said, words = self.words(f"oh {typed}", auto=False)
            self.assertEqual(said, f"oh {plain}", typed)
            self.assertEqual((words[plain].drawn, words[plain].stress), (kind, 2), typed)

    def test_ordinary_words_are_left_alone(self):
        said, words = self.words("a co-op in the USA costs 1000", auto=False)
        self.assertEqual(said.split()[1], "co-op")
        self.assertEqual(words["1000"].drawn, 0)
        self.assertFalse(delivery.has_marks("I saw it. A co-op, 2 * 3."))
        self.assertTrue(delivery.has_marks("that is VERY good"))
        for text in ("see www.example.com", "Part III", "zzz", "the USA and the FBI, a GPU", "ALL OF IT IN CAPITALS"):
            self.assertFalse(delivery.has_marks(text), text)
        self.assertEqual(delivery.read("www.example.com III NASA")[0], "www.example.com III NASA")

    def test_words_are_picked_only_when_asked(self):
        _, words = self.words("Holy shit, the room is very clean")
        self.assertEqual((words["shit"].stress, words["shit"].drawn), (2, 1))     # "holy shit"
        self.assertEqual(words["very"].stress, 1)
        self.assertTrue(words["the"].small)
        _, words = self.words("Holy shit, the room is very clean", auto=False)
        self.assertEqual([w.stress for w in words.values()], [0] * len(words))

    def test_picked_words_are_not_held_unless_typed_that_way(self):
        _, words = self.words("what the fuck! holy fuck, oh shit! that is amazing!")
        self.assertEqual([words[w].drawn for w in ("fuck", "shit", "amazing")], [0, 0, 0])
        _, words = self.words("what the fuuuck!")
        self.assertEqual(words["fuck"].drawn, 1)


    def test_double_stars_and_tilde(self):
        said, words = self.words("that is the **WORST** thing, ever~!", auto=False)
        self.assertEqual(said, "that is the worst thing, ever!")
        self.assertEqual((words["worst"].bold, words["worst"].shout), (True, True))
        self.assertEqual((words["ever"].lilt, words["ever"].marked), (True, True))
        self.assertTrue(delivery.has_marks("so good~"))
        self.assertFalse(delivery.has_marks("about ~5 files in ~/music"))
        self.assertEqual(delivery.strip_marks("**so** *very* good~ ~5"), "so very good ~5")
        for typed in ("**WORST* ever", "* worst **ever", "*worst\never*"):
            self.assertNotIn("*", delivery.strip_marks(typed), typed)
            self.assertNotIn("*", delivery.read(typed, False)[0], typed)
        self.assertEqual(delivery.strip_marks("2 * 3 = 2*3"), "2 * 3 = 2*3")


class PlanTests(unittest.TestCase):
    PHONEMES = {"the": "ðə", "very": "vˈɛɹi", "end": "ˈɛnd"}

    def plan(self, text, **settings):
        said, words = delivery.read(text, True)
        phonemes = " ".join(self.PHONEMES[w] for w in said.split())
        index, n = [], 0
        for _ in phonemes:
            n += 1
            index.append(n)
        spans = delivery.locate(words, phonemes, lambda t: self.PHONEMES[t])
        return phonemes, delivery.plan(words, spans, phonemes, index, settings)

    def test_a_stressed_word_is_longer_higher_and_louder(self):
        phonemes, plan = self.plan("the very end", amount=0.8)
        vowel = phonemes.index("ˈ") + 1         # where the model speaks the vowel
        small = phonemes.index("ə") + 1
        self.assertGreater(plan.length[vowel], 1.15)
        self.assertLess(plan.length[small], 1.0)
        self.assertGreater(plan.semitones[vowel], plan.semitones[small] + 0.8)
        self.assertGreater(plan.decibels[vowel], plan.decibels[small] + 0.8)

    def test_the_same_text_is_said_the_same_way(self):
        np.testing.assert_array_equal(self.plan("the very end", amount=0.8)[1].length,
                                      self.plan("the very end", amount=0.8)[1].length)

    def test_nothing_changes_at_zero_without_marks(self):
        _, plan = self.plan("the very end", amount=0.0)
        np.testing.assert_array_equal(plan.length, np.ones_like(plan.length))
        self.assertEqual((np.abs(plan.semitones).max(), np.abs(plan.decibels).max()), (0.0, 0.0))

    def test_pitch_and_loudness_curves(self):
        phonemes, plan = self.plan("the very end", amount=1.0)
        count = len(plan.length)
        where = np.repeat(np.arange(count), 8)
        pitch = np.full(len(where), 110.0)
        pitch[where == 0] = 3.0                     # silence stays silent
        add, energy = plan.curves(pitch, np.zeros(len(where)), where)
        self.assertEqual(len(add), len(pitch))
        self.assertEqual(add[0], 0.0)
        self.assertGreater(add[where == phonemes.index("ˈ") + 1].mean(), 8)
        audio = plan.loudness(np.full(count * 600, 0.8, np.float32), np.repeat(np.arange(count), 600))
        self.assertLess(audio.max(), 1.0)


class ModelTests(unittest.TestCase):
    def test_something_else_is_refused(self):
        for data in (b"", b"\x3a\x00"):
            with self.assertRaises(ValueError):
                kokoro_control.controllable(data)


class PitchTests(unittest.TestCase):
    def test_pitch_is_read_correctly(self):
        f0 = expression.pitch_track(hum(1.0, 120, 120), SR)
        self.assertAlmostEqual(float(np.median(f0[f0 > 0])), 120.0, delta=1.0)

    def test_swings_get_bigger_and_the_length_stays(self):
        x = hum(2.0)
        y = expression.Widener(SR, 1.0).process(x)
        self.assertEqual(len(y), len(x))
        self.assertGreater(spread(y), 1.4 * spread(x))
        self.assertLess(np.max(np.abs(y)), 1.5 * np.max(np.abs(x)))

    def test_zero_and_silence_change_nothing(self):
        x = hum(1.0)
        np.testing.assert_array_equal(expression.Widener(SR, 0.0).process(x), x)
        quiet = np.zeros(SR)
        np.testing.assert_array_equal(expression.Widener(SR, 1.0).process(quiet), quiet)

    def test_loud_gets_louder_and_soft_softer(self):
        x = np.concatenate([0.5 * hum(1.0), hum(1.0), 2.0 * hum(1.0), np.zeros(SR)])
        y = expression.Widener(SR, 1.0).swing(x)

        def level(a, second):
            return np.sqrt(np.mean(a[int((second + 0.2) * SR):int((second + 0.8) * SR)] ** 2))

        self.assertLess(level(y, 0), 0.8 * level(x, 0))
        self.assertAlmostEqual(level(y, 1), level(x, 1), delta=0.05 * level(x, 1))
        self.assertGreater(level(y, 2), 1.2 * level(x, 2))
        self.assertLessEqual(np.max(np.abs(y)), 0.99)
        np.testing.assert_array_equal(y[int(3.3 * SR):], 0.0)

    def test_hiss_is_not_turned_up(self):
        hiss = 0.3 * np.random.default_rng(1).standard_normal(SR)
        x = np.concatenate([hum(2.0), hiss])
        y = expression.Widener(SR, 1.0).swing(x)
        part = slice(int(2.3 * SR), int(2.8 * SR))
        self.assertLess(np.sqrt(np.mean(y[part] ** 2)), 1.05 * np.sqrt(np.mean(x[part] ** 2)))

    def test_a_long_file_is_done_in_stretches(self):
        x = np.concatenate([np.concatenate([hum(4.0), np.zeros(SR // 2)]) for _ in range(15)])
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "long.wav")
            sf.write(path, x, SR, subtype="PCM_16")
            expression.apply_file(path, 0.7)
            y, sr = sf.read(path)
            self.assertEqual((len(y), sr), (len(x), SR))
            self.assertEqual(os.listdir(folder), ["long.wav"])


if __name__ == "__main__":
    unittest.main()
