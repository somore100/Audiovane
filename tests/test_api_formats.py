"""Output formats of the Local API: pcm, unsupported formats, subtitles, language codes."""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import api_server as A                                        # noqa: E402
from test_api_hardening import KEY, Backend, call, multipart, speech, upload  # noqa: E402

import numpy as np                                            # noqa: E402
import soundfile as sf                                        # noqa: E402

try:
    import soxr                                               # noqa: F401
    CAN_RESAMPLE = True
except ImportError:
    try:
        import scipy.signal                                   # noqa: F401
        CAN_RESAMPLE = True
    except ImportError:
        CAN_RESAMPLE = False


class Recording(Backend):
    """Remembers the language it was given; answers stt with `result`."""
    result = {"text": "", "segments": []}

    def tts(self, text, model, voice, language, *a):
        self.language = language
        return super().tts(text)

    def stt(self, wav, model, language, translate, **kw):
        self.language = language
        return dict(self.result)


def wav_file(rate, seconds=0.5):
    fd, path = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    sf.write(path, np.zeros(int(rate * seconds), dtype=np.float32), rate, subtype="PCM_16")
    return path


class Pcm(unittest.TestCase):
    def encode(self, rate):
        path = wav_file(rate)
        self.addCleanup(os.remove, path)
        return A.encode_audio(path, "pcm")

    def test_pcm_has_no_header(self):
        data, ctype = self.encode(24000)
        self.assertEqual(ctype, "audio/pcm")
        self.assertEqual(data, b"\x00\x00" * 12000)

    @unittest.skipUnless(CAN_RESAMPLE, "needs soxr or scipy")
    def test_pcm_is_always_24000_hz(self):
        for rate in (16000, 22050, 48000):
            data, _ = self.encode(rate)
            self.assertAlmostEqual(len(data) / 2, 12000, delta=2)


class Server(unittest.TestCase):
    def setUp(self):
        self.be = Recording()
        self.srv = A.ApiServer(self.be, 0, KEY, log=lambda *a: None)
        self.srv.start()
        self.addCleanup(self.srv.stop)
        self.port = self.srv._httpd.server_address[1]
        path = wav_file(16000)
        with open(path, "rb") as f:
            self.wav = f.read()
        os.remove(path)

    def say(self, **fields):
        body = json.dumps(dict(input="hello", **fields)).encode()
        return speech(self.port, body=body)

    def transcribe(self, **fields):
        body, headers = multipart(self.wav, fields=(("model", "whisper-1"),) + tuple(fields.items()))
        return call(self.port, "POST", "/v1/audio/transcriptions", body, headers)

    def test_unsupported_format_is_refused_before_any_speech(self):
        for fmt in ("aac", "nonsense"):
            status, _, data = self.say(response_format=fmt)
            self.assertEqual(status, 400, data)
        self.assertEqual(self.be.calls, [])

    def test_region_codes_become_languages(self):
        for sent, want in (("pt-BR", "pt"), ("zh_CN", "zh"), ("de-DE", "de"), ("German", "German")):
            self.assertEqual(self.say(language=sent)[0], 200)
            self.assertEqual(self.be.language, want)
        self.assertEqual(self.transcribe(language="de-AT")[0], 200)
        self.assertEqual(self.be.language, "de")

    def test_no_speech_gives_an_empty_subtitle_file(self):
        for fmt, want in (("srt", b""), ("vtt", b"WEBVTT\n")):
            status, headers, data = self.transcribe(response_format=fmt)
            self.assertEqual(status, 200)
            self.assertIn("text/plain", headers["Content-Type"])
            self.assertEqual(data, want)

    def test_text_without_segments_is_not_lost(self):
        self.be.result = {"text": "words"}
        status, _, data = self.transcribe(response_format="srt")
        self.assertEqual((status, json.loads(data)), (200, {"text": "words"}))


if __name__ == "__main__":
    unittest.main()
