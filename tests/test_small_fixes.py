"""Vosk results, subtitle decoding, the feedback relay, the voice finder's engine boxes
and the voice benchmark's clean-up. No models, no window."""
import json
import os
import shutil
import sys
import tempfile
import threading
import types
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools", "voice_bench"))
import subtitles                                              # noqa: E402
import voice_finder                                           # noqa: E402


class TwoSentences:
    """A Vosk recognizer that closes a sentence after the first block of audio."""
    def __init__(self):
        self.fed = 0

    def AcceptWaveform(self, data):
        self.fed += 1
        return self.fed == 1

    def Result(self):
        return json.dumps({"text": "first one"})

    def FinalResult(self):
        return json.dumps({"text": "second one"})


class Vosk(unittest.TestCase):
    def test_every_sentence_is_kept(self):
        got = subtitles.vosk_results(TwoSentences(), [b"a", b"b", b"c"])
        self.assertEqual([r["text"] for r in got], ["first one", "second one"])

    def test_word_times_become_one_line_segments(self):
        words = [{"word": "word", "start": i * 0.5, "end": i * 0.5 + 0.4} for i in range(60)]
        segs = subtitles.word_segments(words)
        self.assertGreater(len(segs), 1)
        self.assertEqual(" ".join(s["text"] for s in segs).split(), ["word"] * 60)
        self.assertFalse(any("\n" in s["text"] for s in segs))
        self.assertEqual(subtitles.word_segments([]), [])


class Ffmpeg(unittest.TestCase):
    def test_output_is_read_as_utf8_whatever_the_code_page(self):
        seen = {}

        def run(cmd, **kw):
            seen.update(kw)
            return types.SimpleNamespace(returncode=1, stderr="x")

        with mock.patch.object(subtitles, "ffmpeg_path", lambda: "ffmpeg"), \
                mock.patch.object(subtitles.subprocess, "run", run), \
                self.assertRaises(RuntimeError):
            subtitles.extract_audio("in.mp4", "out.wav")
        self.assertEqual((seen["encoding"], seen["errors"]), ("utf-8", "replace"))


class Relay(unittest.TestCase):
    def send(self, reply):
        try:
            import feedback
        except ImportError:
            self.skipTest("needs tkinter")

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(200)
                self.send_header("Content-Length", str(len(reply)))
                self.end_headers()
                self.wfile.write(reply)

            def log_message(self, *a):
                pass

        srv = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        feedback.send_via_endpoint(f"http://127.0.0.1:{srv.server_address[1]}",
                                   "nobody@example.com", "subject", "body")

    def test_the_relays_ok_is_success(self):
        self.send(b'{"ok":true}')

    def test_anything_else_is_not(self):
        for reply in (b"<html>Sign in</html>", b'{"ok":false}', b"[]", b"", b'{"note":"\\"ok\\":true"}'):
            with self.subTest(reply=reply), self.assertRaises(RuntimeError):
                self.send(reply)


class Box:
    def __init__(self):
        self.options = {"state": "normal", "text": ""}

    def config(self, **kw):
        self.options.update(kw)

    def cget(self, name):
        return self.options[name]


class Var:
    def __init__(self):
        self.value = True

    def set(self, value):
        self.value = value


class VoiceFinder(unittest.TestCase):
    def test_an_engine_installed_later_is_enabled(self):
        catalog = [{"engine": "vctk", "lang": "en"}]
        finder = types.SimpleNamespace(
            app=types.SimpleNamespace(_vf_catalog=lambda: list(catalog)),
            eng_checks={k: Box() for k in ("vctk", "kokoro")},
            eng_vars={k: Var() for k in ("vctk", "kokoro")},
            lang_box=Box(), _on_filter=lambda: None)
        reload = voice_finder.VoiceFinder._reload_catalog
        reload(finder)
        self.assertEqual(finder.eng_checks["kokoro"].cget("state"), "disabled")
        finder.eng_vars["vctk"].set(False)             # the user's own choice stays
        catalog.append({"engine": "kokoro", "lang": "en"})
        reload(finder)
        self.assertEqual(finder.eng_checks["kokoro"].cget("state"), "normal")
        self.assertEqual(finder.eng_checks["kokoro"].cget("text"), "Kokoro")
        self.assertTrue(finder.eng_vars["kokoro"].value)
        self.assertFalse(finder.eng_vars["vctk"].value)


class Bench(unittest.TestCase):
    def test_only_an_earlier_runs_clips_are_removed(self):
        import prep
        out = tempfile.mkdtemp(prefix="bench [1] ")
        self.addCleanup(shutil.rmtree, out, ignore_errors=True)
        ours = ["clips/clip_001.wav", "heldout/clip_002.wav", "refs/ref_30s.wav"]
        theirs = ["clips/mine.wav", "refs/notes.txt", "manifest.json"]
        for name in ours + theirs:
            path = os.path.join(out, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "w").close()
        prep.clear_previous(out)
        self.assertEqual([n for n in ours + theirs if os.path.exists(os.path.join(out, n))], theirs)


if __name__ == "__main__":
    unittest.main()
