"""What the Local API (api_server.py) runs: our voices and speech recognition.
Used by the window and by the headless engine; no window code here."""
import os
import tempfile

import subtitles
from appconfig import TTS_ENGINES, VOSK_MODEL_DIR, _engine_tos_already_agreed
from languages import LANGUAGES, LANG_XTTS, SPEAKER_MAP, XTTS_SUPPORTED, disp
from speech_models import (FASTER_WHISPER_AVAILABLE, VOSK_AVAILABLE, WHISPER_AVAILABLE,
                           _vosk_model_ok, get_fwhisper_model, get_vosk_model,
                           get_whisper_model)


def _voice_catalog():
    """Every installed voice as a dict for the voice finder."""
    from voice_finder import KOKORO_LANG
    out = []
    def installed(k):
        try: return bool(TTS_ENGINES[k].is_installed())
        except Exception: return False
    if installed("vctk"):
        for name, (sid, g) in SPEAKER_MAP.items():
            out.append(dict(key=f"vctk:{sid}", engine="vctk", voice=sid,
                            label=disp(name, sid), gender=g, lang="en"))
    if installed("kokoro"):
        from engines.kokoro import describe_voice
        try: ids = TTS_ENGINES["kokoro"].list_voices()
        except Exception: ids = []
        for vid in ids:
            out.append(dict(key=f"kokoro:{vid}", engine="kokoro", voice=vid,
                            label=f"{vid}  -  {describe_voice(vid)}",
                            gender={"f": "F", "m": "M"}.get(vid[1:2]),
                            lang=KOKORO_LANG.get(vid[:1], "en")))
    if installed("xtts"):
        for name in TTS_ENGINES["xtts"].list_voices():
            out.append(dict(key=f"xtts:{name}", engine="xtts", voice=name,
                            label=name, gender=None, lang="*"))
    if installed("qwen3"):
        from engines.qwen3 import SPEAKERS
        for name in TTS_ENGINES["qwen3"].list_voices():
            gender, about = SPEAKERS[name]
            out.append(dict(key=f"qwen3:{name}", engine="qwen3", voice=name,
                            label=f"{name}  -  {about}", gender=gender, lang="*"))
    return out


class _ApiBackend:
    """Runs API requests on server threads (never touches Tk)."""
    def __init__(self, app=None):         # app is None in headless mode (no window)
        self.app = app

    def _installed(self, key):
        try:
            return bool(TTS_ENGINES[key].is_installed())
        except Exception:
            return False

    def models(self):
        tts = [k for k in ("kokoro", "vctk", "xtts", "qwen3") if k in TTS_ENGINES and self._installed(k)]
        stt = []
        if WHISPER_AVAILABLE or FASTER_WHISPER_AVAILABLE:
            stt.append("whisper-1")
        if VOSK_AVAILABLE:
            stt.append("vosk")
        return {"tts": tts, "stt": stt}

    def voices(self):
        return _voice_catalog()

    def clone(self, text, recording, language, speed, pitch, volume):
        """Speak in the voice of a recording. For generate.py only: the Local API must
        never let a caller name a file (see tts below)."""
        from engines.coqui_xtts import CLONE_PREFIX
        if not self._installed("xtts"):
            raise ValueError("XTTS is not installed. Download it in Models & Setup.")
        if not _engine_tos_already_agreed("xtts"):
            raise ValueError("Use XTTS once in the app and accept its license first.")
        os.environ["COQUI_TOS_AGREED"] = "1"
        tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False); tmp.close()
        try:
            l = str(language or "en").strip()
            l = LANG_XTTS.get(l.title(), l.lower())
            TTS_ENGINES["xtts"].synthesize(text, CLONE_PREFIX + recording, tmp.name,
                                           l if l in XTTS_SUPPORTED else "en")
            import audio_fx
            audio_fx.apply_fx(tmp.name, speed, pitch, volume=volume)
        except Exception:
            try: os.remove(tmp.name)
            except OSError: pass
            raise
        return tmp.name

    def tts(self, text, model, voice, language, speed, pitch, volume, depth, style=None):
        import api_server
        installed = [k for k in ("kokoro", "vctk", "xtts", "qwen3") if self._installed(k)]
        if not installed:
            raise api_server.ApiError(503, "No TTS engine is installed. Download one in Models & Setup.")
        v = str(voice or "").strip()
        key = None
        if ":" in v and v.split(":", 1)[0].lower() in TTS_ENGINES:
            key, v = v.split(":", 1)[0].lower(), v.split(":", 1)[1]
        m = str(model or "").strip().lower()
        if key is None:
            key = next((k for k in TTS_ENGINES if m == k or (m and m.startswith(k))), None)
        if key is None:
            key = installed[0]                       # tts-1, tts-1-hd, unknown -> default
        if key not in installed:
            raise api_server.ApiError(404, f"Engine '{key}' is not installed.")
        if key == "xtts":
            if not _engine_tos_already_agreed("xtts"):
                raise api_server.ApiError(403, "Use XTTS once in the app and accept its license first.")
            os.environ["COQUI_TOS_AGREED"] = "1"
        ids = list(TTS_ENGINES[key].list_voices() or [])
        sel = None
        if v:
            low = v.lower()
            sel = next((i for i in ids if i.lower() == low), None)
            if sel is None and key == "vctk":
                for name, (sid, _g) in SPEAKER_MAP.items():
                    if low in (name.lower(), disp(name, sid).lower()):
                        sel = sid
                        break
            if sel is None and key == "kokoro":
                sel = next((i for i in ids if i.lower().startswith(low)), None)
            if sel is None and key == "xtts" and low.startswith("clone:"):
                # A caller-chosen file path would let any API client make the app read
                # arbitrary local audio files: not offered over the API.
                raise api_server.ApiError(400, "Cloning from a file path is not available "
                                               "through the API.")
        if sel is None:
            if key == "kokoro":
                sel = "af_heart" if "af_heart" in ids else (ids[0] if ids else None)
            else:
                sel = ids[0] if ids else None
        lang = None
        if key == "xtts":
            l = str(language or "en").strip()
            l = LANG_XTTS.get(l.title(), l.lower())
            lang = l if l in XTTS_SUPPORTED else "en"
        elif key == "qwen3" and language:
            from engines.qwen3 import LANGUAGES as QWEN_LANGUAGES
            l = str(language).strip()
            lang = next((c for c, n in QWEN_LANGUAGES.items() if l.lower() in (c, n.lower())), None)
        tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False); tmp.close()
        try:
            if key == "qwen3":
                TTS_ENGINES[key].synthesize(text, sel, tmp.name, lang, style=style)
            elif key == "xtts":
                TTS_ENGINES[key].synthesize(text, sel, tmp.name, lang)
            else:
                TTS_ENGINES[key].synthesize(text, sel, tmp.name)
            import audio_fx
            audio_fx.apply_fx(tmp.name, speed, pitch, volume=volume, depth=-depth)
        except Exception:
            try: os.remove(tmp.name)
            except OSError: pass
            raise
        return tmp.name

    def stt(self, wav_path, model, language, translate, words=False):
        import api_server
        import numpy as np
        import soundfile as sf
        raw, _sr = sf.read(wav_path, dtype="float32")
        m = str(model or "").lower()
        lang = (language or "").strip().lower() or None
        if m.startswith("vosk") and not translate:
            if not VOSK_AVAILABLE:
                raise api_server.ApiError(503, "Vosk is not installed.")
            vmap = {l[1]: l[2] for l in LANGUAGES}
            vlang = vmap.get(lang or "en")
            if not vlang or not _vosk_model_ok(os.path.join(VOSK_MODEL_DIR, vlang)):
                raise api_server.ApiError(404, f"No Vosk model for language '{lang or 'en'}'.")
            from vosk import KaldiRecognizer
            rec = KaldiRecognizer(get_vosk_model(vlang), 16000)
            rec.SetWords(True)          # word times make the segments that SRT / VTT need
            pcm = (np.clip(raw, -1, 1) * 32767).astype(np.int16).tobytes()
            results = subtitles.vosk_results(
                rec, (pcm[i:i + 8000] for i in range(0, len(pcm), 8000)))
            wlist = [{"word": w["word"], "start": float(w["start"]), "end": float(w["end"])}
                     for r in results for w in r.get("result", [])]
            out = {"text": " ".join(r["text"] for r in results), "language": vlang,
                   "segments": subtitles.word_segments(wlist)}
            if words:
                out["words"] = wlist
            return out
        task = "translate" if translate else "transcribe"
        if FASTER_WHISPER_AVAILABLE:
            segs, info = get_fwhisper_model().transcribe(
                raw, language=lang, task=task, beam_size=1, temperature=0.0,
                condition_on_previous_text=False, word_timestamps=bool(words))
            segs = list(segs)
            wl = [{"word": w.word.strip(), "start": float(w.start), "end": float(w.end)}
                  for s in segs for w in (s.words or [])] if words else None
            segs = [{"start": float(s.start), "end": float(s.end), "text": s.text} for s in segs]
            out = {"text": "".join(s["text"] for s in segs).strip(),
                   "language": info.language, "segments": segs}
            if words:
                out["words"] = wl
            return out
        if not WHISPER_AVAILABLE:
            raise api_server.ApiError(503, "Whisper is not installed.")
        kw = {"language": lang} if lang else {}
        res = get_whisper_model().transcribe(
            raw, fp16=False, temperature=0.0, condition_on_previous_text=False,
            task=task, word_timestamps=bool(words), **kw)
        segs = [{"start": float(s["start"]), "end": float(s["end"]), "text": s["text"]}
                for s in res.get("segments", [])]
        out = {"text": res["text"].strip(), "language": res.get("language"), "segments": segs}
        if words:
            out["words"] = [{"word": w["word"].strip(), "start": float(w["start"]),
                             "end": float(w["end"])}
                            for s in res.get("segments", []) for w in (s.get("words") or [])
                            if w.get("start") is not None and w.get("end") is not None]
        return out
