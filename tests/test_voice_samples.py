"""The play buttons in the voice menus: one sample at a time, and only the last one asked for."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    from ui import voice_samples        # needs pygame and the app's packages
except ImportError:
    voice_samples = None


@unittest.skipUnless(voice_samples, "needs the app's packages")
class Samples(unittest.TestCase):
    def setUp(self):
        self.said, self.made, self.started = [], [], []
        spec = mock.Mock(is_installed=lambda: True, display_name="Kokoro")
        spec.synthesize = lambda text, voice, path, *lang: self.made.append((voice, text))
        for target, new in ((voice_samples.pygame, mock.MagicMock()),):
            patch = mock.patch.object(target, "mixer", new)
            self.mixer = patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.dict(voice_samples.TTS_ENGINES, {"kokoro": spec})
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(voice_samples.tempfiles.remove_samples)
        thread = mock.patch.object(voice_samples.threading, "Thread",
                                   lambda target, daemon: mock.Mock(start=lambda: self.started.append(target)))
        thread.start()
        self.addCleanup(thread.stop)
        self.app = voice_samples.VoiceSamplesMixin()
        self.app.root = mock.Mock(after=lambda _ms, fn, *args: fn(*args))

    def ask(self, voice, done=None):
        return self.app._sample_voice("kokoro", voice, lambda text, _c: self.said.append(text), done)

    def run_worker(self):
        while self.started:
            self.started.pop(0)()

    def plays(self):
        return self.mixer.music.play.call_count

    def test_only_the_last_voice_asked_for_is_made_and_heard(self):
        done = []
        for voice in ("af_one", "af_two", "af_three"):
            self.assertTrue(self.ask(voice, lambda v=voice: done.append(v)))
        self.assertEqual(len(self.started), 1)          # one worker, however many clicks
        self.run_worker()
        self.assertEqual([v for v, _ in self.made], ["af_three"])
        self.assertEqual(self.plays(), 1)
        self.assertEqual(done, ["af_one", "af_two", "af_three"])   # no mark is left behind

    def test_a_sample_made_before_plays_at_once(self):
        self.ask("af_one")
        self.run_worker()
        self.assertFalse(self.ask("af_one"))
        self.assertEqual((len(self.made), self.plays()), (1, 2))
        self.mixer.music.stop.assert_called()           # the one before it is cut off

    def test_the_voice_decides_the_language_of_the_line(self):
        self.ask("jf_alpha")
        self.run_worker()
        self.assertEqual(self.made[0][1], voice_samples.LINES["ja"])

    def test_stop_drops_a_sample_that_is_still_waiting(self):
        done = []
        self.ask("af_one", lambda: done.append(1))
        self.app._sample_cancel()
        self.run_worker()
        self.assertEqual((self.made, self.plays(), done), ([], 0, [1]))

    def test_a_missing_engine_is_reported_and_nothing_is_downloaded(self):
        voice_samples.TTS_ENGINES["kokoro"].is_installed = lambda: False
        self.assertFalse(self.ask("af_one"))
        self.assertIn("Models & Setup", self.said[-1])
        self.assertEqual(self.started, [])


if __name__ == "__main__":
    unittest.main()
