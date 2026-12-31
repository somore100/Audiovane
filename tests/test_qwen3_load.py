"""Which copy of Qwen3-TTS gets loaded, with stand-ins for torch and the model."""
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engines import qwen3  # noqa: E402

GB = 1024 ** 3


class OOM(Exception):
    pass


class LoadTest(unittest.TestCase):
    def load(self, free, fits, bnb=True):
        tried = []

        def from_pretrained(folder, **kw):
            cfg = kw.get("quantization_config")
            bits = 16 if cfg is None else 8 if cfg.get("load_in_8bit") else 4
            tried.append(bits)
            if bits not in fits:
                raise OOM()
            return bits

        cuda = types.SimpleNamespace(is_available=lambda: True, OutOfMemoryError=OOM,
                                     mem_get_info=lambda: (free * GB, 12 * GB),
                                     empty_cache=lambda: None)
        modules = {
            "torch": types.SimpleNamespace(cuda=cuda, bfloat16="bf16", float32="f32"),
            "qwen_tts": types.SimpleNamespace(Qwen3TTSModel=types.SimpleNamespace(
                from_pretrained=from_pretrained)),
            "transformers": types.SimpleNamespace(BitsAndBytesConfig=dict),
        }
        with mock.patch.dict(sys.modules, modules), mock.patch(
                "importlib.util.find_spec", lambda name: object() if bnb else None):
            try:
                return qwen3._load("folder"), tried
            except RuntimeError as e:
                return str(e), tried

    def test_picks_by_free_memory(self):
        self.assertEqual(self.load(11, {16, 8, 4}), (16, [16]))
        self.assertEqual(self.load(4, {16, 8, 4}), (8, [8]))
        self.assertEqual(self.load(1, {4}), (4, [4]))

    def test_steps_down_when_it_does_not_fit(self):
        self.assertEqual(self.load(6, {4}), (4, [16, 8, 4]))

    def test_nothing_fits(self):
        text, tried = self.load(1, set(), bnb=False)
        self.assertEqual(tried, [16])
        self.assertIn("bitsandbytes", text)


if __name__ == "__main__":
    unittest.main()
