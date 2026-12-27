"""Saved settings: the window's choices, kept in a JSON file in the user's config folder."""
import json
import os

from appconfig import TTS_ENGINES
from languages import LANG_DISPLAY, LANG_TR_DISPLAY, LANG_TR_FROM_DISPLAY, XTTS_LANG_DISPLAY
from prefs import _settings_path
from speech_models import (FASTER_WHISPER_AVAILABLE, VOSK_AVAILABLE, WHISPER_AVAILABLE,
                           _VC_FW)
from ui.tts_tab import QWEN_LANG_DISPLAY
from ui.voice_changer import _VC_AUTO_LANG, _VC_SAME_LANG, _VC_SAME_STT, _VC_SAME_TTS
from virtual_mic import _vmic_available


class SettingsMixin:
    _SETTING_VARS = [
        ("tts_engine", "tts_engine"), ("xtts_lang", "xtts_lang_var"),
        ("xtts_voice", "xtts_speaker_var"), ("kokoro_voice", "kokoro_voice_var"),
        ("qwen_voice", "qwen_voice_var"), ("qwen_lang", "qwen_lang_var"),
        ("qwen_style", "qwen_style_var"),
        ("speed", "tts_speed"), ("pitch", "tts_pitch"), ("volume", "tts_volume"),
        ("depth", "tts_depth"), ("vc_depth", "vc_depth"),
        ("bass", "tts_bass"), ("vc_bass", "vc_bass"),
        ("echo", "tts_echo"), ("echo_ms", "tts_echo_ms"), ("expr", "tts_expr"),
        ("expr_tone", "tts_expr_tone"), ("expr_loud", "tts_expr_loud"),
        ("expr_pace", "tts_expr_pace"), ("expr_auto", "tts_expr_auto"),
        ("vc_echo", "vc_echo"), ("vc_echo_ms", "vc_echo_ms"),
        ("curves_on", "tts_curves_on"),
        ("stt_engine", "stt_engine"), ("stt_lang", "stt_lang_var"),
        ("captions_lang", "captions_lang_var"), ("captions_format", "captions_format_var"),
        ("tr_from", "tr_from_var"), ("tr_to", "tr_to_var"),
        ("vc_pitch", "vc_pitch"), ("vc_speed", "vc_speed"), ("vc_mode", "vc_mode"),
        ("vc_stt", "vc_stt_choice"), ("vc_lang", "vc_lang_var"),
        ("vc_tts", "vc_tts_choice"), ("vc_voice", "vc_voice_var"),
        ("vc_playback", "vc_playback"), ("vc_vmic", "vc_vmic"),
        ("mic", "selected_mic"),
    ]

    def _settings_collect(self):
        d = {"version": 1}
        for key, attr in self._SETTING_VARS:
            v = getattr(self, attr, None)
            if v is None:
                continue
            try:
                d[key] = v.get()
            except Exception:
                pass
        try:
            d["vctk_voice"] = self.get_selected_real_name()
        except Exception:
            pass
        try:
            d["curves"] = {k: [[float(x), float(y)] for x, y in self._curves[k]]
                           for k in ("speed", "pitch", "volume")}
            d["curves_smooth"] = bool(self._curves.get("smooth", True))
        except Exception:
            pass
        return d

    def _settings_save(self):
        try:
            path = _settings_path()
            os.makedirs(os.path.dirname(path), exist_ok=True)
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self._settings_collect(), f, indent=1)
            os.replace(tmp, path)
        except Exception as e:
            print(f"[AVS] could not save settings: {e}")

    def _settings_schedule(self, *_):
        job = getattr(self, "_settings_job", None)
        if job is not None:
            try:
                self.root.after_cancel(job)
            except Exception:
                pass
        self._settings_job = self.root.after(800, self._settings_save)

    def _settings_load(self):
        try:
            with open(_settings_path(), "r", encoding="utf-8") as f:
                d = json.load(f)
            if not isinstance(d, dict):
                raise ValueError("not a settings object")
        except FileNotFoundError:
            d = {}
        except Exception as e:
            print(f"[AVS] ignoring unreadable settings file: {e}")
            d = {}

        def put(attr, key, allowed=None, lo=None, hi=None, kind=str):
            var = getattr(self, attr, None)
            if var is None or key not in d:
                return
            val = d[key]
            try:
                if kind is float:
                    val = min(max(float(val), lo), hi)
                elif kind is bool:
                    val = bool(val)
                else:
                    val = str(val)
                    if allowed is not None and val not in allowed:
                        return
                var.set(val)
            except Exception:
                pass

        try:
            from engines.coqui_xtts import PRESET_SPEAKERS as _xp
        except Exception:
            _xp = []
        if d:
            put("tts_engine", "tts_engine", [
                "VCTK (English voices)", "XTTS-v2 (Multilingual)", "Kokoro (Fast, natural)",
                "Qwen3-TTS (Takes directions)"])
            put("qwen_voice_var", "qwen_voice", list(getattr(self, "_qwen_map", {})))
            put("qwen_lang_var", "qwen_lang", QWEN_LANG_DISPLAY)
            put("qwen_style_var", "qwen_style")
            put("xtts_lang_var", "xtts_lang", XTTS_LANG_DISPLAY)
            try:
                put("xtts_speaker_var", "xtts_voice", TTS_ENGINES["xtts"].list_voices())
            except Exception:
                pass
            try:
                self._refresh_kokoro_voices()
                put("kokoro_voice_var", "kokoro_voice", list(self._kokoro_map))
            except Exception:
                pass
            name = d.get("vctk_voice")
            for shown, real in getattr(self, "_voice_name_map", {}).items():
                if real == name:
                    self.speaker_dropdown.set(shown)
                    break
            put("tts_speed", "speed", lo=0.5, hi=2.0, kind=float)
            put("tts_pitch", "pitch", lo=-12.0, hi=12.0, kind=float)
            put("tts_volume", "volume", lo=0.0, hi=2.0, kind=float)
            put("tts_depth", "depth", lo=-8.0, hi=8.0, kind=float)
            put("vc_depth", "vc_depth", lo=-8.0, hi=8.0, kind=float)
            put("tts_bass", "bass", lo=-12.0, hi=12.0, kind=float)
            put("tts_expr", "expr", lo=0.0, hi=1.0, kind=float)
            for name in ("tone", "loud", "pace"):
                put("tts_expr_" + name, "expr_" + name, lo=0.0, hi=2.0, kind=float)
            put("tts_expr_auto", "expr_auto", lo=0.0, hi=1.0, kind=float)
            put("vc_bass", "vc_bass", lo=-12.0, hi=12.0, kind=float)
            for var, key in (("tts_echo", "echo"), ("vc_echo", "vc_echo")):
                put(var, key, lo=0.0, hi=1.0, kind=float)
                put(var + "_ms", key + "_ms", lo=40.0, hi=600.0, kind=float)
            try:
                cv = d.get("curves", {})
                for k in ("speed", "pitch", "volume"):
                    pts = [(float(x), float(y)) for x, y in cv[k]]
                    if len(pts) >= 2 and all(0.0 <= x <= 1.0 for x, _ in pts):
                        self._curves[k] = pts
                self._curves["smooth"] = bool(d.get("curves_smooth", True))
            except Exception:
                pass
            put("tts_curves_on", "curves_on", kind=bool)
            put("stt_engine", "stt_engine", [
                n for n, ok in (("Whisper (recommended)", WHISPER_AVAILABLE),
                                ("Vosk (lightweight)", VOSK_AVAILABLE)) if ok])
            put("stt_lang_var", "stt_lang", LANG_DISPLAY)
            put("captions_lang_var", "captions_lang", LANG_DISPLAY)
            put("captions_format_var", "captions_format", ["SRT", "VTT"])
            put("tr_from_var", "tr_from", LANG_TR_FROM_DISPLAY)
            put("tr_to_var", "tr_to", LANG_TR_DISPLAY)
            put("vc_pitch", "vc_pitch", lo=-12.0, hi=12.0, kind=float)
            put("vc_speed", "vc_speed", lo=0.5, hi=2.0, kind=float)
            put("vc_mode", "vc_mode", ["Pitch only", "TTS pipeline (STT\u2192TTS)"])
            put("vc_stt_choice", "vc_stt", [_VC_SAME_STT, "Whisper", "Vosk"] + ([_VC_FW] if FASTER_WHISPER_AVAILABLE else []))
            put("vc_lang_var", "vc_lang", [_VC_SAME_LANG, _VC_AUTO_LANG] + LANG_DISPLAY)
            put("vc_tts_choice", "vc_tts", [_VC_SAME_TTS, "VCTK (English voices)",
                                            "XTTS-v2 (Multilingual)", "Kokoro (Fast, natural)"])
            put("vc_voice_var", "vc_voice", list(getattr(self, "_vc_voice_map", {})) + list(_xp)
                + ["Cloned voice (from Text-to-Speech tab)"])
            put("vc_playback", "vc_playback", kind=bool)
            if _vmic_available():
                put("vc_vmic", "vc_vmic", kind=bool)
            put("selected_mic", "mic", list(getattr(self, "mics_display", [])))
        # from here on, any change is saved shortly after it happens
        for _key, attr in self._SETTING_VARS:
            v = getattr(self, attr, None)
            if v is not None:
                v.trace_add("write", self._settings_schedule)
