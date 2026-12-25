"""Voice presets and the soundboard's data (no window, no speech models)."""
import os
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import audio_fx  # noqa: E402
import soundboard  # noqa: E402
import voice_presets  # noqa: E402

SR = 22050


def voice(seconds=1.0):
    t = np.arange(int(SR * seconds)) / SR
    return (0.3 * np.sin(2 * np.pi * 180 * t) + 0.1 * np.sin(2 * np.pi * 1500 * t)).astype(np.float32)


class PresetTests(unittest.TestCase):
    def test_every_preset_keeps_length_and_stays_in_range(self):
        x = voice()
        for name in voice_presets.PRESET_NAMES:
            fx = voice_presets.Effect(name, SR)
            y = np.concatenate([fx.process(x[i:i + 1024]) for i in range(0, len(x), 1024)])
            self.assertEqual(len(y), len(x), name)
            self.assertTrue(np.all(np.isfinite(y)), name)
            self.assertLess(np.max(np.abs(y)), 2.0, name)
            self.assertGreater(np.sqrt(np.mean(y ** 2)), 0.02, name)

    def test_block_size_does_not_change_the_sound(self):
        x = voice(0.5)
        for name in voice_presets.PRESET_NAMES:
            if name.startswith("Old radio"):
                continue                                # its crackle is random per block
            a, b = voice_presets.Effect(name, SR), voice_presets.Effect(name, SR)
            one = a.process(x)
            many = np.concatenate([b.process(x[i:i + 300]) for i in range(0, len(x), 300)])
            np.testing.assert_allclose(one, many, atol=1e-4, err_msg=name)

    def test_silence_stays_silent(self):
        quiet = np.zeros(SR, dtype=np.float32)
        for name in voice_presets.PRESET_NAMES:
            self.assertLess(np.max(np.abs(voice_presets.Effect(name, SR).process(quiet))), 1e-6, name)

    def test_echo_gets_a_tail(self):
        x = voice(0.3)
        self.assertGreater(len(voice_presets.apply_array(x, SR, "Cave")), len(x) + SR // 10)
        self.assertEqual(len(voice_presets.apply_array(x, SR, voice_presets.NONE)), len(x))


class BassTests(unittest.TestCase):
    def level(self, hz, db):
        t = np.arange(SR) / SR
        x = (0.1 * np.sin(2 * np.pi * hz * t)).astype(np.float32)
        y = audio_fx.Bass(SR).process(x, db)
        return float(np.sqrt(np.mean(y[SR // 4:] ** 2)) / np.sqrt(np.mean(x[SR // 4:] ** 2)))

    def test_low_tones_change_and_high_tones_do_not(self):
        self.assertGreater(self.level(60, 12), 3.0)
        self.assertLess(self.level(60, -12), 0.35)
        self.assertAlmostEqual(self.level(3000, 12), 1.0, delta=0.05)
        self.assertEqual(self.level(60, 0), 1.0)

    def test_blocks_sound_like_one_piece(self):
        x = voice(0.5)
        one = audio_fx.Bass(SR).process(x, 8)
        live = audio_fx.Bass(SR)
        many = np.concatenate([live.process(x[i:i + 512], 8) for i in range(0, len(x), 512)])
        np.testing.assert_allclose(one, many, atol=1e-5)

    def test_bass_alone_changes_a_file_without_clipping(self):
        import soundfile as sf
        fd, path = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        self.addCleanup(os.remove, path)
        t = np.arange(SR) / SR
        sf.write(path, 0.8 * np.sin(2 * np.pi * 60 * t), SR)
        self.assertTrue(audio_fx.apply_fx(path, bass=12))
        self.assertLess(np.max(np.abs(sf.read(path)[0])), 0.99)


class EchoTests(unittest.TestCase):
    def click(self):
        x = np.zeros(SR, dtype=np.float32)
        x[:50] = 0.5
        return x

    def test_repeats_come_at_the_gap_and_fade(self):
        y = voice_presets.LiveEcho(SR).process(self.click(), 1.0, 200)
        gap = int(SR * 0.2)
        peaks = [float(np.abs(y[i * gap:i * gap + 60]).max()) for i in range(4)]
        self.assertEqual(peaks, sorted(peaks, reverse=True))
        self.assertGreater(peaks[1], 0.2)
        self.assertLess(np.abs(y[100:gap - 100]).max(), 1e-6)

    def test_off_leaves_the_sound_alone(self):
        x = voice(0.2)
        self.assertIs(voice_presets.LiveEcho(SR).process(x, 0.0, 200), x)

    def test_file_gets_longer_and_keeps_the_start(self):
        import soundfile as sf
        fd, path = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        self.addCleanup(os.remove, path)
        sf.write(path, voice(0.5), SR)
        voice_presets.apply_echo(path, 0.5, 300)
        y, sr = sf.read(path, dtype="float32")
        self.assertGreater(len(y), int(SR * 1.0))
        self.assertLess(np.abs(y).max(), 1.0)
        np.testing.assert_allclose(y[:SR // 4], voice(0.25), atol=1e-3)
        self.assertFalse(os.path.exists(path + ".echo"))


class PadTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, self.dir, True)

    def test_save_and_load(self):
        path = os.path.join(self.dir, "soundboard.json")
        self.assertTrue(soundboard.load(path), "a new install starts with some buttons")
        soundboard.save(path, [soundboard.new_pad(name="Mine", text="hi", pitch=3)])
        self.assertEqual([(p["name"], p["pitch"]) for p in soundboard.load(path)], [("Mine", 3.0)])
        soundboard.save(path, [])
        self.assertEqual(soundboard.load(path), [], "removing every button must stick")

    def test_bad_values_are_repaired_and_bad_file_is_kept(self):
        pad = soundboard.new_pad(pitch="x", speed=99, preset="nope", type="??", name=5)
        self.assertEqual((pad["pitch"], pad["speed"], pad["preset"], pad["type"], pad["name"]),
                         (0.0, 2.0, voice_presets.NONE, soundboard.SPEECH, ""))
        path = os.path.join(self.dir, "soundboard.json")
        with open(path, "w") as f:
            f.write("{not json")
        self.assertTrue(soundboard.load(path))
        self.assertTrue(os.path.exists(path + ".bad"))

    def test_render_speaks_once_then_uses_the_cache(self):
        import soundfile as sf
        calls = []

        def synth(engine, voice_id, text, out):
            calls.append((engine, voice_id, text))
            sf.write(out, voice(0.3), SR)

        pad = soundboard.new_pad(text="hello", voice="af_heart", preset="Robot")
        first = soundboard.render(pad, self.dir, synth)
        self.assertEqual(soundboard.render(pad, self.dir, synth), first)
        self.assertEqual(calls, [("kokoro", "af_heart", "hello")])
        other = soundboard.render(dict(pad, preset="Telephone"), self.dir, synth)
        self.assertNotEqual(other, first)

    def test_render_a_sound_file_and_report_a_missing_one(self):
        import soundfile as sf
        src = os.path.join(self.dir, "mine.wav")
        sf.write(src, np.column_stack([voice(0.2), voice(0.2)]), SR)
        out = soundboard.render(soundboard.new_pad(type="file", path=src), self.dir, None)
        data, sr = sf.read(out)
        self.assertEqual((data.ndim, sr, len(data)), (1, SR, int(SR * 0.2)))
        with self.assertRaisesRegex(RuntimeError, "not found"):
            soundboard.render(soundboard.new_pad(type="file", path=src + "x"), self.dir, None)
        self.assertFalse([n for n in os.listdir(self.dir) if ".part" in n])


if __name__ == "__main__":
    unittest.main()
