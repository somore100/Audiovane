"""VCTK (English, 109 speakers) via Coqui TTS - tts_models/en/vctk/vits.

Reference implementation of the EngineSpec interface - copy this file's
shape when adding a new engine (Piper, Kokoro, Fish Speech, MeloTTS,
ChatTTS, ...).
"""
import os
import re

import delivery

from .base import EngineSpec, dir_has_substantial_file, remove_incomplete
from .paths import get_tts_cache_dir

_instance = None  # lazy-loaded TTS() instance, cached for reuse

_CACHE_NAME = "tts_models--en--vctk--vits"
_MIN_BYTES = 140_000_000   # the weights are ~159 MB; less is a partial download


def build(models_base):
    local_path = os.path.join(models_base, "vctk")

    def is_installed():
        if dir_has_substantial_file(local_path, _MIN_BYTES):
            return True
        cache = get_tts_cache_dir()
        if not os.path.isdir(cache):
            return False
        return any(
            dir_has_substantial_file(os.path.join(cache, d), _MIN_BYTES)
            for d in os.listdir(cache) if "vctk" in d
        )

    def download(progress_cb=None):
        from TTS.api import TTS
        from .download_progress import progress_hook
        remove_incomplete(os.path.join(get_tts_cache_dir(), _CACHE_NAME), _MIN_BYTES)
        with progress_hook(progress_cb):
            TTS(model_name="tts_models/en/vctk/vits", progress_bar=True, gpu=False)

    def _get_instance():
        global _instance
        if _instance is None:
            from TTS.api import TTS
            if os.path.isdir(local_path):
                _instance = TTS(
                    model_path=local_path,
                    config_path=os.path.join(local_path, "config.json"),
                    progress_bar=False, gpu=False)
            else:
                _instance = TTS(model_name="tts_models/en/vctk/vits",
                                 progress_bar=False, gpu=False)
        return _instance

    def list_voices():
        # The model also lists an "ED\n" entry that is no speaker. It sorts first, so
        # it was the default voice of the API.
        ids = sorted(_get_instance().speakers or [])
        return [v for v in ids if re.fullmatch(r"p\d+", v.strip())] or ids

    def synthesize(text, voice, out_path, language=None):
        _get_instance().tts_to_file(text=delivery.strip_marks(text), speaker=voice, file_path=out_path)

    return EngineSpec(
        key="vctk",
        display_name="VCTK English voices",
        approx_size="~150 MB",
        description="English TTS (100+ voices)",
        license="Apache 2.0",
        requires_tos=False,
        is_installed=is_installed,
        download=download,
        list_voices=list_voices,
        synthesize=synthesize,
    )
