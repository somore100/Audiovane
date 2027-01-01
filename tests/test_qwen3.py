"""The optional Qwen3-TTS engine, without the real packages or model."""
import io
import os
import sys
import tempfile
import unittest
import wave
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engines import qwen3  # noqa: E402

FILES = {"config.json": 5, "speech_tokenizer/model.safetensors": 12}
CONTENT = {"config.json": b"abcde", "speech_tokenizer/model.safetensors": b"0123456789AB"}


class Response(io.BytesIO):
    def __init__(self, data, status=200):
        super().__init__(data)
        self.status = status


def server(cut=None, ranges=True, seen=None):
    """A fake urlopen over CONTENT; `cut` stops the large file early."""
    def urlopen(request, timeout=None):
        name = request.full_url.split(qwen3.REVISION + "/")[1]
        data, asked = CONTENT[name], request.get_header("Range")
        if seen is not None:
            seen.append((name, asked))
        if cut and name.endswith("safetensors"):
            data = data[:cut]
        if asked and ranges:
            return Response(data[int(asked[6:-1]):], 206)
        return Response(data)
    return urlopen


class DownloadTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patch = mock.patch.object(qwen3, "_FILES", FILES)
        patch.start()
        self.addCleanup(patch.stop)
        self.spec = qwen3.build(self.tmp.name)
        self.folder = os.path.join(self.tmp.name, "qwen3")

    def download(self, **how):
        progress = []
        with mock.patch.object(qwen3.urllib.request, "urlopen", server(**how)):
            self.spec.download(progress_cb=lambda done, total: progress.append((done, total)))
        return progress

    def test_download_then_installed(self):
        self.assertFalse(qwen3.files_present(self.folder))
        progress = self.download()
        self.assertEqual(progress[-1], (17, 17))
        self.assertTrue(qwen3.files_present(self.folder))
        with mock.patch.object(qwen3, "problem", lambda: None):
            self.assertTrue(self.spec.is_installed())
            self.assertEqual(self.spec.list_voices()[0], qwen3.DEFAULT_VOICE)
        with mock.patch.object(qwen3, "problem", lambda: "no packages"):
            self.assertFalse(self.spec.is_installed())
            self.assertEqual(self.spec.list_voices(), [])

    def test_interrupted_download_carries_on(self):
        for ranges in (True, False):                  # with and without Range support
            with self.subTest(ranges=ranges):
                with self.assertRaisesRegex(RuntimeError, "incomplete"):
                    self.download(cut=4)
                self.assertFalse(qwen3.files_present(self.folder))
                seen = []
                self.download(ranges=ranges, seen=seen)
                self.assertEqual(seen, [("speech_tokenizer/model.safetensors", "bytes=4-")])
                path = os.path.join(self.folder, "speech_tokenizer", "model.safetensors")
                with open(path, "rb") as f:
                    self.assertEqual(f.read(), CONTENT["speech_tokenizer/model.safetensors"])
                os.remove(path)

    def test_no_room(self):
        usage = mock.Mock(free=3)
        with mock.patch.object(qwen3.shutil, "disk_usage", lambda _p: usage):
            with self.assertRaisesRegex(RuntimeError, "disk space"):
                self.download()


class ProblemTest(unittest.TestCase):
    def check(self, found, version):
        with mock.patch.object(qwen3.importlib.util, "find_spec", lambda _n: found), \
                mock.patch.object(qwen3.importlib.metadata, "version", lambda _n: version):
            return qwen3.problem()

    def test_package_and_version(self):
        self.assertIn("qwen-tts", self.check(None, "4.57.3"))
        self.assertIn("4.56.2", self.check(object(), "4.56.2"))
        self.assertIsNotNone(self.check(object(), "5.0.0"))
        self.assertIsNone(self.check(object(), "4.57.3"))


class FakeModel:
    def __init__(self):
        self.calls = []

    def generate_custom_voice(self, **kw):
        self.calls.append(kw)
        return [np.full(2400, 0.5, dtype=np.float32)], 24000


class SynthesizeTest(unittest.TestCase):
    def speak(self, text, *args, **kw):
        model = FakeModel()
        spec = qwen3.build(tempfile.gettempdir())
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(qwen3, "_instance", model):
            out = os.path.join(tmp, "out.wav")
            spec.synthesize(text, *args[:1], out, *args[1:], **kw)
            with wave.open(out) as w:
                return model.calls, w.getframerate(), w.getnframes()

    def test_voice_language_and_style(self):
        calls, rate, frames = self.speak("That is **WORST** ever~!", "Aiden", "en", style=" furious ")
        self.assertEqual(calls, [{"text": "That is WORST ever!", "speaker": "Aiden",
                                  "language": "English", "instruct": "furious"}])
        self.assertEqual((rate, frames), (24000, 2400))

    def test_defaults(self):
        calls, _rate, _frames = self.speak("Hello.", None)
        self.assertEqual((calls[0]["speaker"], calls[0]["language"], calls[0]["instruct"]),
                         (qwen3.DEFAULT_VOICE, "Auto", None))

    def test_long_text_in_pieces(self):
        calls, _rate, frames = self.speak("This is a sentence. " * 60, "Ryan")
        self.assertGreater(len(calls), 1)
        self.assertEqual(frames, 2400 * len(calls) + 2880 * (len(calls) - 1))

    def test_nothing_to_say(self):
        with self.assertRaises(ValueError):
            self.speak("** ~", "Ryan")


class SetupCommandTest(unittest.TestCase):
    def test_names_the_running_python_and_the_requirements_file(self):
        command = qwen3.setup_command("/opt/my app/venv/bin/python", "/opt/my app", windows=False)
        self.assertEqual(command.split(" && "), [
            "'/opt/my app/venv/bin/python' -m pip install -r '/opt/my app/requirements-qwen3.txt'",
            "'/opt/my app/venv/bin/python' -m pip install --no-deps qwen-tts==0.1.1"])

    def test_powershell(self):
        first, second = qwen3.setup_command("C:\\O'Neil\\venv\\pythonw.exe", "C:\\app",
                                            windows=True).split("\n")
        self.assertTrue(first.startswith("& 'C:\\O''Neil\\venv\\python.exe' -m pip install -r "))
        self.assertTrue(second.endswith("--no-deps qwen-tts==0.1.1"))

    def test_defaults_to_this_installation(self):
        command = qwen3.setup_command(windows=False)
        self.assertIn(sys.executable, command)
        self.assertTrue(os.path.isfile(os.path.join(qwen3.APP_DIR, "requirements-qwen3.txt")))

    def test_points_at_a_venv_that_already_has_it(self):
        with tempfile.TemporaryDirectory() as app:
            venv = os.path.join(app, "venv")
            os.makedirs(os.path.join(venv, "bin"))
            open(os.path.join(venv, "bin", "python"), "w").close()
            self.assertIsNone(qwen3.venv_command(app, windows=False))      # not installed there
            os.makedirs(os.path.join(venv, "lib", "python3.12", "site-packages", "qwen_tts"))
            command = qwen3.venv_command(app, windows=False)
            self.assertTrue(command.startswith(os.path.join(venv, "bin", "python") + " "))
            self.assertIsNone(qwen3.venv_command(app, windows=False, prefix=venv))   # already in it


if __name__ == "__main__":
    unittest.main()
