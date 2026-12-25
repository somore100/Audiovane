"""The pieces of the full self-test that do not need any model."""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import downloads           # noqa: E402
import selftest            # noqa: E402
import selftest_full       # noqa: E402
import subtitles           # noqa: E402


class FakeWhisper:
    def transcribe(self, path, **kw):
        words = [{"word": " " + w, "start": i * 0.5, "end": i * 0.5 + 0.4}
                 for i, w in enumerate("the morning train left the station".split())]
        return {"text": " the morning train left the station ",
                "segments": [{"words": words}]}


@unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
class Files(unittest.TestCase):
    def setUp(self):
        import wave
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.wav = os.path.join(self.dir, "speech.wav")
        with wave.open(self.wav, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(b"\x00\x00" * 16000 * 4)

    def test_every_file_type_is_made_and_read(self):
        files, failed = selftest_full.make_test_files(self.wav, self.dir, shutil.which("ffmpeg"))
        self.assertEqual(failed, [])
        for path in files.values():
            text = subtitles.transcribe_file(path, whisper_model=FakeWhisper())
            self.assertEqual(text, "the morning train left the station")

    def test_captions_are_checked_and_never_overwritten(self):
        for fmt in ("SRT", "VTT"):
            first = subtitles.make_captions(self.wav, FakeWhisper, fmt)[0]
            second = subtitles.make_captions(self.wav, FakeWhisper, fmt)[0]
            self.assertNotEqual(first, second)
            text, count = selftest_full.check_captions(first, fmt, 4.0)
            self.assertEqual((text, count), ("the morning train left the station", 1))


class Checks(unittest.TestCase):
    def test_bad_caption_times_are_caught(self):
        with tempfile.NamedTemporaryFile("w", suffix=".srt", delete=False) as f:
            f.write("1\n00:00:02,000 --> 00:00:01,000\nhello\n")
        self.addCleanup(os.remove, f.name)
        with self.assertRaises(AssertionError):
            selftest_full.check_captions(f.name, "SRT", 5.0)

    def test_fresh_install_reports_pass_and_fail(self):
        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as f:
            f.write("import sys\n"
                    "key, folder = sys.argv[sys.argv.index('--download-check') + 1], sys.argv[-1]\n"
                    "open(folder + '/model', 'wb').write(b'x' * 2_000_000)\n"
                    "sys.exit(0 if key == 'kokoro' else 'network is down')\n")
        self.addCleanup(os.remove, f.name)
        rep = selftest.Report(out=lambda line: None)
        with mock.patch.dict(os.environ, {"AVS_APP_CMD": f'"{sys.executable}" "{f.name}"'.replace("\\", "/")}), \
                mock.patch.object(selftest_full, "free_mb", return_value=None):
            selftest_full.download_checks(rep, ["kokoro", "vctk"], lambda line: None)
        self.assertEqual([r[1] for r in rep.rows], ["PASS", "FAIL"])
        self.assertIn("network is down", rep.rows[1][2])

    def test_steps_are_skipped_when_memory_is_short(self):
        rep = selftest.Report(out=lambda line: None)
        with mock.patch.object(selftest_full, "free_mb", return_value=1000), \
                mock.patch.object(selftest_full.subprocess, "run") as started:
            selftest_full.download_checks(rep, ["whisper"], lambda line: None)
        self.assertEqual(rep.rows[0][1], "SKIP")
        self.assertIn("not enough free memory", rep.rows[0][2])
        started.assert_not_called()
        with mock.patch.object(selftest_full, "free_mb", return_value=None):
            self.assertIsNone(selftest_full.short_of_memory("xtts"))

    def test_free_memory_is_read(self):
        free = selftest_full.free_mb()
        self.assertTrue(free is None or free > 0)

    def test_unknown_reinstall_name_is_refused(self):
        self.assertEqual(selftest.main(["--reinstall", "nonsense"]), 2)

    def test_dropped_download_is_retried_other_errors_are_not(self):
        calls = []

        def flaky():
            calls.append(1)
            if len(calls) < 3:
                raise ConnectionError("connection broken")
            return "ok"
        self.assertEqual(downloads.with_retries(flaky, pause=0, log=lambda m: None), "ok")

        def refused():
            calls.append(1)
            raise ValueError("license not accepted")
        calls.clear()
        with self.assertRaises(ValueError):
            downloads.with_retries(refused, pause=0, log=lambda m: None)
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
