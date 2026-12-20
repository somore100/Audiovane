"""`Audiovane --check-bundle`: are the data files of a packaged build all there?

PyInstaller leaves out data files it can't see being used, and the app only finds
out when a user presses a button. This loads each of them; no AI models needed.
CI runs it on every packaged build. Exit code 0 if everything loads, else 1.
"""
import traceback


def _whisper():
    from whisper.audio import mel_filters
    from whisper.tokenizer import get_tokenizer
    mel_filters("cpu", 80)
    get_tokenizer(multilingual=True).encode("hello")


def _tts_text():                      # VCTK and XTTS import every phonemizer
    from TTS.tts.utils.text.tokenizer import TTSTokenizer  # noqa: F401
    from TTS.tts.layers.xtts.tokenizer import VoiceBpeTokenizer  # noqa: F401


def _japanese():
    import cutlet
    cutlet.Cutlet().romaji("日本語")


def _chinese():
    import jieba
    from pypinyin import pinyin
    list(jieba.cut("中文"))
    pinyin("中文")


def _korean():
    from hangul_romanize import Transliter
    from hangul_romanize.rule import academic
    Transliter(academic).translit("한글")


def _system_programs():
    """A packaged Linux build must not pass its own libraries on (see system_libs.py)."""
    import os
    path = os.environ.get("LD_LIBRARY_PATH", "")
    assert "_internal" not in path, f"started programs would load bundled libraries: {path}"


CHECKS = [("System programs use system libraries", _system_programs),
          ("Whisper assets", _whisper), ("Speech text front-end", _tts_text),
          ("Japanese dictionary", _japanese), ("Chinese dictionaries", _chinese),
          ("Korean", _korean)]


def main(checks=CHECKS):
    failed = 0
    for name, check in checks:
        try:
            check()
            print(f"[PASS] {name}", flush=True)
        except Exception as e:                  # noqa: BLE001 - report every kind
            failed += 1
            print(f"[FAIL] {name}: {type(e).__name__}: {e}", flush=True)
            traceback.print_exc()
    return 1 if failed else 0
