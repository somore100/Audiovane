"""Speech-to-text engines: which are installed, and the shared, lazily loaded models."""
import gc
import os

import model_lock
from appconfig import VOSK_MODEL_DIR, WHISPER_MODEL_DIR

# ──────────────────────────────────────────────────────────────
#  STT ENGINE AVAILABILITY
# ──────────────────────────────────────────────────────────────
try:
    import whisper as _w_test
    WHISPER_AVAILABLE = True
except ImportError:
    WHISPER_AVAILABLE = False

try:
    from vosk import Model as _VoskModel, KaldiRecognizer as _VoskRec
    VOSK_AVAILABLE = True
except ImportError:
    VOSK_AVAILABLE = False

# ──────────────────────────────────────────────────────────────
#  LAZY MODEL CACHE
# ──────────────────────────────────────────────────────────────
# VCTK/XTTS instance caching now lives inside engines/coqui_vctk.py and
# engines/coqui_xtts.py respectively (each engine module owns its own
# lazy-singleton pattern) - see TTS_ENGINES[key].synthesize() call sites
# instead of the old get_tts_vctk()/get_tts_xtts() functions that
# used to be here.
_whisper_model = None
_fwhisper_model = None
_vosk_models   = {}

try:
    import faster_whisper  # noqa: F401  (optional: ~3-4x faster Whisper on CPU)
    FASTER_WHISPER_AVAILABLE = True
except Exception:
    FASTER_WHISPER_AVAILABLE = False
_VC_FW = "Whisper (fast)"

class _LockedModel:
    """Whisper models are shared by the window and the Local API and are not thread-safe:
    every transcribe() runs under the shared model lock (see model_lock.py).
    faster-whisper returns its segments lazily, so they are collected inside the lock."""
    def __init__(self, model, lazy_segments=False):
        self._m, self._lazy = model, lazy_segments

    def transcribe(self, *a, **kw):
        with model_lock.LOCK:
            out = self._m.transcribe(*a, **kw)
            if self._lazy:
                segs, info = out
                return list(segs), info
            return out

    def __getattr__(self, name):
        return getattr(self._m, name)


@model_lock.locked
def get_fwhisper_model():
    """faster-whisper 'small' (int8, CPU). Downloads once into the models folder."""
    global _fwhisper_model
    if _fwhisper_model is None:
        from faster_whisper import WhisperModel
        _fwhisper_model = _LockedModel(WhisperModel(
            "small", device="cpu", compute_type="int8",
            cpu_threads=max(2, (os.cpu_count() or 4) - 1),
            download_root=os.path.join(WHISPER_MODEL_DIR, "faster-whisper")), lazy_segments=True)
    return _fwhisper_model

@model_lock.locked
def get_whisper_model():
    global _whisper_model
    if _whisper_model is None:
        import whisper
        model_file = os.path.join(WHISPER_MODEL_DIR, "small.pt")
        if os.path.isfile(model_file):
            _whisper_model = _LockedModel(whisper.load_model(model_file))
        else:
            _whisper_model = _LockedModel(whisper.load_model("small"))
    return _whisper_model

def whisper_loaded():
    return _whisper_model is not None

@model_lock.locked
def release_whisper():
    """Let the openai-whisper model go; the next get_whisper_model() loads it again."""
    global _whisper_model
    _whisper_model = None
    gc.collect()

@model_lock.locked
def get_vosk_model(lang_code):
    if lang_code not in _vosk_models:
        from vosk import Model
        model_path = os.path.join(VOSK_MODEL_DIR, lang_code)
        if not _vosk_model_ok(model_path):
            raise FileNotFoundError(
                f"Vosk model for '{lang_code}' not found at:\n{model_path}\n\n"
                f"Download from https://alphacephei.com/vosk/models\n"
                f"and extract to that folder.")
        _vosk_models[lang_code] = Model(model_path)
    return _vosk_models[lang_code]


def _vosk_model_ok(path):
    """A real Vosk model folder has am/ and conf/ inside it."""
    if (os.path.isdir(os.path.join(path, "am"))
            and os.path.isdir(os.path.join(path, "conf"))):
        return True
    # older flat layout (e.g. small pt / tr models)
    return (os.path.isfile(os.path.join(path, "final.mdl"))
            and os.path.isfile(os.path.join(path, "mfcc.conf")))
