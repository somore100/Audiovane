"""The Voice Changer panel: live pitch shifting, and the speech -> text -> speech pipeline."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

import pygame
import speech_recognition as sr

import voice_presets
from appconfig import TTS_ENGINES, VOSK_MODEL_DIR
from languages import (LANG_DISPLAY, LANG_VOSK, LANG_WHISPER, LANG_XTTS, SPEAKER_MAP,
                       XTTS_SUPPORTED)
from prefs import _prefs_load, _prefs_set
from speech_models import (FASTER_WHISPER_AVAILABLE, VOSK_AVAILABLE, WHISPER_AVAILABLE,
                           _VC_FW, _vosk_model_ok, get_fwhisper_model, get_vosk_model,
                           get_whisper_model)
from theme import BG, CARD, CYAN, FG_DIM, GREEN, ORANGE, RED, SURFACE, YELLOW
from virtual_mic import (_VMIC_CABLE, _VMIC_LABEL, _VMIC_SINK, _PyAudioOut, _ext_env,
                         _vmic_available, _vmic_cable_device)

_VC_SAME_STT = "Same as Speech-to-Text tab"
_VC_SAME_TTS = "Same as Text-to-Speech tab"
_VC_SAME_LANG = "Same as Speech-to-Text tab"
_VC_AUTO_LANG = "Auto-detect (Whisper only)"

# Things Whisper "hears" in silence / keyboard / mouse noise
_VC_JUNK = {"you", "", "bye", "thanks for watching", "thank you for watching",
            "uh", "um", "hmm", "mm"}


def _voiced_seconds(pcm16k, threshold):
    """Seconds of 16 kHz mono int16 audio whose 20 ms frames are louder than
    `threshold` (the recognizer's energy threshold). A click or key press is a
    few ms; speech is several hundred."""
    import audioop
    step = 640                                  # 20 ms at 16 kHz, 2 bytes/sample
    n = sum(1 for i in range(0, len(pcm16k) - step + 1, step)
            if audioop.rms(pcm16k[i:i + step], 2) > threshold)
    return n * 0.02


class VoiceChangerMixin:
    def _build_voice_changer_frame(self):
        f = self._lf("Voice Changer", fg_title=ORANGE)

        # Info label
        info = tk.Frame(f, bg=CARD); info.pack(fill="x", padx=2, pady=(0,6))
        tk.Label(info, text="OPTIONAL", bg=CARD, fg=YELLOW,
                 font=("Segoe UI",8,"bold")).pack(side="left")
        self._label(info, "  Real-time voice conversion using TTS pipeline",
                    fg=FG_DIM, font=("Segoe UI",8)).pack(side="left")

        # Voice preset: sets the pitch below and adds its effects (both modes)
        ps = tk.Frame(f, bg=CARD); ps.pack(fill="x", padx=2, pady=3)
        self._label(ps, "Voice preset:").pack(side="left")
        saved = _prefs_load().get("vc_preset")
        self._vc_preset = saved if saved in voice_presets.PRESETS else voice_presets.NONE
        self.vc_preset_var = tk.StringVar(value=self._vc_preset)
        preset_box = ttk.Combobox(ps, textvariable=self.vc_preset_var, state="readonly",
                                  values=voice_presets.PRESET_NAMES, width=24,
                                  font=("Segoe UI",9))
        preset_box.pack(side="left", padx=6)
        preset_box.bind("<<ComboboxSelected>>", self._vc_preset_changed)

        # Pitch control
        pc = tk.Frame(f, bg=CARD); pc.pack(fill="x", padx=2, pady=3)
        self._label(pc, "Pitch:").pack(side="left")
        self.vc_pitch = tk.DoubleVar(value=0.0)
        ttk.Scale(pc, from_=-12.0, to=12.0, orient="horizontal",
                  variable=self.vc_pitch, length=200).pack(side="left", padx=6)
        self._value_entry(pc, self.vc_pitch, -12.0, 12.0, 1.0, "{:+.1f}", " st")
        self._btn(pc, "Reset", lambda: self.vc_pitch.set(0.0),
                  color=SURFACE, padx=6).pack(side="left", padx=4)

        # Speed control for voice changer
        sc = tk.Frame(f, bg=CARD); sc.pack(fill="x", padx=2, pady=3)
        self._label(sc, "Speed:").pack(side="left")
        self.vc_speed = tk.DoubleVar(value=1.0)
        ttk.Scale(sc, from_=0.5, to=2.0, orient="horizontal",
                  variable=self.vc_speed, length=200).pack(side="left", padx=6)
        self._value_entry(sc, self.vc_speed, 0.5, 2.0, 100.0, "{:.0f}", "%")
        dc = tk.Frame(f, bg=CARD); dc.pack(fill="x", padx=2, pady=3)
        self._label(dc, "Depth:").pack(side="left")
        self.vc_depth = tk.DoubleVar(value=0.0)
        ttk.Scale(dc, from_=-8.0, to=8.0, orient="horizontal",
                  variable=self.vc_depth, length=200).pack(side="left", padx=6)
        self._value_entry(dc, self.vc_depth, -8.0, 8.0, 1.0, "{:+.1f}", "")
        self._btn(dc, "Reset", lambda: self.vc_depth.set(0.0),
                  color=SURFACE, padx=6).pack(side="left", padx=4)
        self._label(dc, "+ deeper / - lighter (TTS pipeline mode only)",
                    fg=FG_DIM, font=("Segoe UI", 8)).pack(side="left", padx=4)
        bc = tk.Frame(f, bg=CARD); bc.pack(fill="x", padx=2, pady=3)
        self._label(bc, "Bass:").pack(side="left")
        self.vc_bass = tk.DoubleVar(value=0.0)
        ttk.Scale(bc, from_=-12.0, to=12.0, orient="horizontal",
                  variable=self.vc_bass, length=200).pack(side="left", padx=6)
        self._value_entry(bc, self.vc_bass, -12.0, 12.0, 1.0, "{:+.0f}", " dB")
        self._btn(bc, "Reset", lambda: self.vc_bass.set(0.0),
                  color=SURFACE, padx=6).pack(side="left", padx=4)
        self._fx_track(self.vc_bass, "vc_bass")
        ec = tk.Frame(f, bg=CARD); ec.pack(fill="x", padx=2, pady=3)
        self._label(ec, "Echo:").pack(side="left")
        self.vc_echo = tk.DoubleVar(value=0.0)
        ttk.Scale(ec, from_=0.0, to=1.0, orient="horizontal",
                  variable=self.vc_echo, length=130).pack(side="left", padx=6)
        self._value_entry(ec, self.vc_echo, 0.0, 1.0, 100.0, "{:.0f}", "%")
        self._label(ec, "  Gap:").pack(side="left")
        self.vc_echo_ms = tk.DoubleVar(value=250.0)
        ttk.Scale(ec, from_=40.0, to=600.0, orient="horizontal",
                  variable=self.vc_echo_ms, length=130).pack(side="left", padx=6)
        self._value_entry(ec, self.vc_echo_ms, 40.0, 600.0, 1.0, "{:.0f}", " ms")
        self._btn(ec, "Reset", lambda: self.vc_echo.set(0.0),
                  color=SURFACE, padx=6).pack(side="left", padx=4)
        self._fx_track(self.vc_echo, "vc_echo")
        self._fx_track(self.vc_echo_ms, "vc_echo_ms")
        self._fx_track(self.vc_speed, "vc_speed")
        self._fx_track(self.vc_pitch, "vc_pitch")
        self._fx_track(self.vc_depth, "vc_depth")

        # Pipeline mode
        pl = tk.Frame(f, bg=CARD); pl.pack(fill="x", padx=2, pady=3)
        self._label(pl, "Mode:").pack(side="left")
        modes = ["Pitch only", "TTS pipeline (STT→TTS)"]
        saved = _prefs_load().get("vc_mode")
        self.vc_mode = tk.StringVar(value=saved if saved in modes else modes[1])
        mode_box = ttk.Combobox(pl, textvariable=self.vc_mode, state="readonly",
                                values=modes, width=24, font=("Segoe UI",9))
        mode_box.pack(side="left", padx=6)
        mode_box.bind("<<ComboboxSelected>>", self._vc_mode_changed)
        self._label(pl, "Pitch only = your own voice, shifted. No text-to-speech.",
                    fg=FG_DIM, font=("Segoe UI", 8)).pack(side="left", padx=4)

        # Model choices
        r1 = tk.Frame(f, bg=CARD); r1.pack(fill="x", padx=2, pady=3)
        self._label(r1, "Hear with:").pack(side="left")
        self.vc_stt_choice = tk.StringVar(value=_VC_SAME_STT)
        ttk.Combobox(r1, textvariable=self.vc_stt_choice, state="readonly",
                     values=[_VC_SAME_STT, "Whisper", "Vosk"] + ([_VC_FW] if FASTER_WHISPER_AVAILABLE else []), width=26,
                     font=("Segoe UI",9)).pack(side="left", padx=6)

        r1b = tk.Frame(f, bg=CARD); r1b.pack(fill="x", padx=2, pady=3)
        self._label(r1b, "Spoken language:").pack(side="left")
        self.vc_lang_var = tk.StringVar(value=_VC_SAME_LANG)
        self._searchable_combo(r1b, self.vc_lang_var,
                               [_VC_SAME_LANG, _VC_AUTO_LANG] + LANG_DISPLAY,
                               width=26, side="left", padx=6)
        self._label(r1b, "what YOU speak (auto-detect = Whisper only, a bit slower)",
                    fg=FG_DIM, font=("Segoe UI",8)).pack(side="left")

        r2 = tk.Frame(f, bg=CARD); r2.pack(fill="x", padx=2, pady=3)
        self._label(r2, "Speak with:").pack(side="left")
        self.vc_tts_choice = tk.StringVar(value=_VC_SAME_TTS)
        ttk.Combobox(r2, textvariable=self.vc_tts_choice, state="readonly",
                     values=[_VC_SAME_TTS, "VCTK (English voices)",
                             "XTTS-v2 (Multilingual)", "Kokoro (Fast, natural)"],
                     width=26,
                     font=("Segoe UI",9)).pack(side="left", padx=6)
        self._label(r2, "Voice:").pack(side="left")
        self.vc_voice_var = tk.StringVar(value="")
        self._vc_voice_map = {}
        self._vc_voice_cb = self._searchable_combo(
            r2, self.vc_voice_var, [], width=22, side="left", padx=6)
        self._vc_voice_cb.config(state="disabled")
        self.vc_tts_choice.trace_add("write", lambda *_: self._vc_refresh_voices())

        # Output routing
        r3 = tk.Frame(f, bg=CARD); r3.pack(fill="x", padx=2, pady=3)
        self.vc_vmic = tk.BooleanVar(value=_vmic_available())
        _vm = ttk.Checkbutton(r3, text="Send to virtual microphone",
                              variable=self.vc_vmic)
        _vm.pack(side="left", padx=(0,12))
        if not _vmic_available():
            _vm.state(["disabled"])
        self.vc_playback = tk.BooleanVar(value=True)
        ttk.Checkbutton(r3, text="Playback (hear it yourself)",
                        variable=self.vc_playback).pack(side="left")
        if _vmic_available():
            _lbl = (_VMIC_LABEL if sys.platform.startswith("linux")
                    else "the virtual cable's input device (CABLE Output / BlackHole)")
            _hint = ("Call app: choose \"" + _lbl + "\" as the microphone "
                     "(keep your real mic selected above). Use headphones with "
                     "Playback on.")
        elif sys.platform.startswith("linux"):
            _hint = ("Virtual mic needs 'pactl' and 'paplay' (package "
                     "pulseaudio-utils). Playback only until installed.")
        elif sys.platform in _VMIC_CABLE:
            _n, _u = _VMIC_CABLE[sys.platform]
            _hint = (f"Virtual mic needs {_n} ({_u}). Install it, restart the "
                     f"app, then pick its output as the microphone in your call app.")
        else:
            _hint = ("Virtual microphone is not supported on this system. "
                     "Playback plays on your speakers.")
        self._label(f, _hint, fg=FG_DIM, font=("Segoe UI",8)).pack(
            anchor="w", padx=4)

        # Status
        self._vc_status = self._label(f, "Stopped", fg=FG_DIM)
        self._vc_status.pack(anchor="w", padx=4, pady=2)

        # Buttons
        br = tk.Frame(f, bg=CARD); br.pack(pady=4)
        self._vc_start_btn = self._btn(br, "Start Voice Changer",
                                        self._vc_start, color=GREEN, fg=BG, bold=True)
        self._vc_start_btn.pack(side="left", padx=5)
        self._btn(br, "Stop", self._vc_stop, color=RED, fg=BG, bold=True).pack(side="left", padx=5)

        self._vc_running = False

    def _vc_mode_changed(self, _event=None):
        _prefs_set("vc_mode", self.vc_mode.get())
        if self._vc_running:            # the running loop only knows the old mode: restart it
            self._vc_stop()
            self.root.after(300, self._vc_start)     # after the old loop has let the mic go

    def _vc_preset_changed(self, _event=None):
        self._vc_preset = self.vc_preset_var.get()      # read by the running loop
        self.vc_pitch.set(voice_presets.preset_pitch(self._vc_preset))
        _prefs_set("vc_preset", self._vc_preset)

    def _vc_start(self):
        if self._vc_running: return
        mode = self.vc_mode.get()
        if "TTS pipeline" in mode:
            if not self._ensure_mic_access():
                return
            # If the engine selected in the TTS tab is XTTS, this pipeline
            # will hit XTTS's CPML license requirement - resolve it here
            # on the main thread before the loop thread starts (same
            # reasoning as preview/save above).
            cfg, err = self._vc_resolve()
            if err:
                self._vc_report(err)
                return
            if cfg["vmic"]:
                ok, msg = self._vmic_create()
                if not ok:
                    messagebox.showerror("Virtual microphone", msg)
                    return
            self._vc_cfg = cfg
        else:
            if not self._ensure_mic_access():
                return
            cfg, err = self._vc_resolve_live()
            if err:
                self._vc_report(err)
                return
            if cfg["vmic"]:
                ok, msg = self._vmic_create()
                if not ok:
                    messagebox.showerror("Virtual microphone", msg)
                    return
            self._vc_cfg = cfg
        self._vc_running = True
        self._vc_status.config(text="Running...", fg=GREEN)
        # Start and Stop each begin a new generation: a loop from before (it may still be
        # loading a model or waiting on the mic) sees it is out of date and ends.
        self._vc_gen = getattr(self, "_vc_gen", 0) + 1
        threading.Thread(target=self._vc_loop, args=(self._vc_gen,), daemon=True).start()

    def _vc_stop(self):
        self._vc_running = False
        self._vc_gen = getattr(self, "_vc_gen", 0) + 1
        self.root.after(0, lambda: self._vc_status.config(text="Stopped", fg=FG_DIM))

    def _vc_loop(self, gen):
        mode = self.vc_mode.get()

        if "TTS pipeline" in mode:
            self._vc_pipeline(gen)
        else:
            self._vc_live_loop(gen)

    def _vc_refresh_voices(self):
        choice = self.vc_tts_choice.get()
        self._vc_voice_map = {}
        if choice.startswith("VCTK"):
            for n in sorted(SPEAKER_MAP):
                self._vc_voice_map[f"{n} ({SPEAKER_MAP[n][0]})"] = SPEAKER_MAP[n][0]
            names = list(self._vc_voice_map)
        elif choice.startswith("XTTS"):
            from engines.coqui_xtts import PRESET_SPEAKERS
            names = list(PRESET_SPEAKERS) + ["Cloned voice (from Text-to-Speech tab)"]
        elif choice.startswith("Kokoro"):
            self._refresh_kokoro_voices()
            self._vc_voice_map = dict(self._kokoro_map)
            names = list(self._vc_voice_map)
        else:
            names = []
        self._vc_voice_cb.set_values(names)
        self._vc_voice_cb.config(state="normal" if names else "disabled")
        self.vc_voice_var.set(names[0] if names else "")


    def _vc_resolve(self):
        """Snapshot the Voice Changer's choices on the main thread.
        Returns (cfg, None) or (None, (kind, payload)) for _vc_report()."""
        stt = self.vc_stt_choice.get()
        if stt == _VC_SAME_STT:
            stt = self.stt_engine.get() if hasattr(self, "stt_engine") else "Whisper"
        lang_disp = self.stt_lang_var.get() if hasattr(self, "stt_lang_var") else "English"
        lang_choice = self.vc_lang_var.get() if hasattr(self, "vc_lang_var") else _VC_SAME_LANG
        auto_lang = lang_choice == _VC_AUTO_LANG
        if lang_choice not in (_VC_SAME_LANG, _VC_AUTO_LANG) and lang_choice in LANG_WHISPER:
            lang_disp = lang_choice
        cfg = {"stt": "vosk" if stt.startswith("Vosk") else
                      ("fwhisper" if stt == _VC_FW and FASTER_WHISPER_AVAILABLE else "whisper"),
               "wlang": None if auto_lang else LANG_WHISPER.get(lang_disp),
               "vlang": LANG_VOSK.get(lang_disp),
               "lang_name": "auto" if auto_lang else lang_disp,
               "playback": bool(self.vc_playback.get()),
               "vmic": bool(self.vc_vmic.get()) and _vmic_available()}
        if not cfg["playback"] and not cfg["vmic"]:
            return None, ("msg", "Turn on Playback or Send to virtual microphone - "
                                 "otherwise the converted voice goes nowhere.")
        if cfg["stt"] == "vosk":
            if auto_lang:
                return None, ("msg", "Auto-detect needs Whisper. Pick a language "
                                     "or switch 'Hear with' to Whisper.")
            if not VOSK_AVAILABLE:
                return None, ("msg", "Vosk is not installed.")
            if not cfg["vlang"] or not _vosk_model_ok(
                    os.path.join(VOSK_MODEL_DIR, cfg["vlang"])):
                return None, ("vosk-missing", cfg["vlang"] or "?")
        elif cfg["stt"] == "fwhisper":
            pass
        elif not WHISPER_AVAILABLE:
            return None, ("msg", "Whisper is not installed.")

        tts = self.vc_tts_choice.get()
        if tts == _VC_SAME_TTS:
            key = self._engine_key()
            if key == "vctk":
                voice = self.get_selected_speaker_id()
            elif key == "kokoro":
                voice = self._kokoro_voice_arg()
            else:
                voice = self._xtts_voice_arg()
        elif tts.startswith("VCTK"):
            key = "vctk"
            voice = self._vc_voice_map.get(self.vc_voice_var.get())
        elif tts.startswith("Kokoro"):
            key = "kokoro"
            voice = self._vc_voice_map.get(self.vc_voice_var.get())
        else:
            key = "xtts"
            v = self.vc_voice_var.get()
            if v.startswith("Cloned"):
                if not getattr(self, "xtts_clone_path", None):
                    return None, ("msg", "No cloned voice is set. Pick a clip with "
                                         "'Clone Voice from File...' in the "
                                         "Text-to-Speech tab, or choose a preset.")
                voice = self._xtts_voice_arg()
            else:
                voice = v
        if not voice:
            return None, ("msg", "Pick a voice (here, or in the Text-to-Speech tab).")
        cfg["tts"], cfg["voice"] = key, voice
        lang = LANG_XTTS.get(self.xtts_lang_var.get(), "en") if hasattr(self, "xtts_lang_var") else "en"
        cfg["xtts_lang"] = lang if lang in XTTS_SUPPORTED else "en"
        try:
            if not TTS_ENGINES[key].is_installed():
                return None, ("tts-missing", TTS_ENGINES[key].display_name)
        except Exception:
            pass
        if key == "xtts" and not self._ensure_engine_tos("xtts"):
            return None, ("cancel", "")
        return cfg, None


    def _vc_report(self, err):
        kind, payload = err
        if kind == "vosk-missing":
            self._vosk_missing_prompt(payload, f"No Vosk model for '{payload}'.")
        elif kind == "tts-missing":
            messagebox.showerror("Voice Changer",
                                 f"{payload} isn't installed. Download it first in "
                                 f"Models & Setup.")
        elif kind == "msg":
            messagebox.showerror("Voice Changer", payload)


    def _vc_play(self, path, cfg, alive):
        """Play one converted sentence; ends early when alive() turns false."""
        procs = []
        if cfg["vmic"]:
            try:
                procs.append(self._vmic_play(path))
            except Exception as e:
                print(f"[AVS] virtual mic playback failed: {e}")
        if cfg["playback"]:
            pygame.mixer.music.load(path)
            pygame.mixer.music.play()
        try:
            while alive():
                busy = any(p.poll() is None for p in procs) or (
                    cfg["playback"] and pygame.mixer.music.get_busy())
                if not busy:
                    break
                time.sleep(0.05)
        finally:
            for p in procs:
                if p.poll() is None:
                    p.terminate()
            if cfg["playback"]:
                pygame.mixer.music.stop()
                try:
                    pygame.mixer.music.unload()
                except Exception:
                    pass


    def _vc_resolve_live(self):
        """Checks for the live pitch mode (main thread). (cfg, None) or (None, err)."""
        cfg = {"playback": bool(self.vc_playback.get()),
               "vmic": bool(self.vc_vmic.get()) and _vmic_available()}
        if sys.platform in _VMIC_CABLE:
            try:
                import pyaudio  # noqa: F401
            except Exception:
                return None, ("msg", "Live Pitch only mode needs PyAudio. Use the "
                                     "STT->TTS mode instead.")
        elif not sys.platform.startswith("linux") or not shutil.which("pacat"):
            return None, ("msg", "Live Pitch only mode needs Linux with PulseAudio/"
                                 "PipeWire and the 'pacat' tool (package "
                                 "pulseaudio-utils). Use the STT->TTS mode instead.")
        if not cfg["playback"] and not cfg["vmic"]:
            return None, ("msg", "Turn on Playback or Send to virtual microphone - "
                                 "otherwise the converted voice goes nowhere.")
        try:
            import live_pitch  # noqa: F401
        except Exception as e:
            return None, ("msg", f"live_pitch.py could not be loaded: {e}")
        if cfg["playback"] and not getattr(self, "_vc_live_ok", False):
            if not messagebox.askyesno(
                    "Playback needs headphones",
                    "Live Playback sends your changed voice to your speakers. "
                    "Without headphones the microphone hears it again and you "
                    "get a loud feedback howl.\n\nContinue with Playback on?"):
                return None, ("cancel", "")
            self._vc_live_ok = True
        return cfg, None


    def _vc_live_loop(self, gen):
        import numpy as np
        from live_pitch import PitchShifter
        cfg = self._vc_cfg
        pacat = shutil.which("pacat")
        outs = []

        def alive():
            return self._vc_running and gen == self._vc_gen

        def _open_out(rate, device):
            if sys.platform in _VMIC_CABLE:
                return _PyAudioOut(rate, device)
            cmd = [pacat, "--playback", f"--rate={rate}", "--channels=1",
                   "--format=s16le", "--latency-msec=40",
                   "--client-name=Audiovane", "--stream-name=Voice Changer"]
            if device:
                cmd.append(f"--device={device}")
            p = subprocess.Popen(cmd, stdin=subprocess.PIPE, env=_ext_env(),
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                import fcntl
                fcntl.fcntl(p.stdin.fileno(), 1031, 4096)   # F_SETPIPE_SZ: small pipe
            except Exception:                               # keeps the delay bounded
                pass
            return p

        try:
            with self._open_mic(self._resolve_mic_index()) as source:
                rate = int(source.SAMPLE_RATE)
                chunk = source.CHUNK
                shifter = PitchShifter(rate)
                if cfg["vmic"]:
                    outs.append(_open_out(rate, (_vmic_cable_device() or (None,))[0]
                                          if sys.platform in _VMIC_CABLE else _VMIC_SINK))
                if cfg["playback"]:
                    outs.append(_open_out(rate, None))
                print(f"[AVS] live pitch: rate={rate} chunk={chunk} vmic={cfg['vmic']} "
                      f"playback={cfg['playback']} latency~{shifter.latency_samples / rate * 1000:.0f}ms",
                      flush=True)
                shown = None
                fx = voice_presets.Effect(self._vc_preset, rate)
                import audio_fx
                bass = audio_fx.Bass(rate)
                echo = voice_presets.LiveEcho(rate)
                while alive():
                    data = source.stream.read(chunk)
                    x = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0
                    semis = float(getattr(self, "_fx_vals", {}).get("vc_pitch", 0.0))
                    y = shifter.process(x, 2.0 ** (semis / 12.0))
                    if fx.name != self._vc_preset:          # picked another while running
                        fx = voice_presets.Effect(self._vc_preset, rate)
                        shown = None
                    y = fx.process(y)
                    vals = getattr(self, "_fx_vals", {})
                    y = bass.process(y, vals.get("vc_bass", 0.0))
                    y = echo.process(y, vals.get("vc_echo", 0.0), vals.get("vc_echo_ms", 250.0))
                    a = np.abs(y)                          # soft limiter above 0.8
                    y = np.where(a > 0.8, np.sign(y) * (0.8 + 0.2 * np.tanh((a - 0.8) / 0.2)), y)
                    pcm = (y * 32767.0).astype(np.int16).tobytes()
                    for p in outs:
                        if p.poll() is not None:
                            raise RuntimeError("Audio output stopped (pacat exited)")
                        p.stdin.write(pcm)
                        p.stdin.flush()
                    if shown is None or abs(semis - shown) >= 0.1:
                        shown = semis
                        extra = "" if fx.name == voice_presets.NONE else f", {fx.name}"
                        self.root.after(0, lambda s=semis, e=extra: self._vc_status.config(
                            text=f"Live pitch: {s:+.1f} semitones{e}", fg=GREEN))
        except Exception as e:
            print(f"[AVS] live pitch error: {e!r}", flush=True)
            if alive():
                self.root.after(0, lambda err=str(e): self._vc_status.config(
                    text=f"Error: {err[:60]}", fg=RED))
        finally:
            for p in outs:
                try:
                    p.stdin.close()
                except Exception:
                    pass
                try:
                    p.terminate()
                except Exception:
                    pass
            if gen == self._vc_gen:             # an old loop must not switch a newer one off
                self._vc_running = False


    def _vc_synth(self, cfg, text, out):
        if cfg["tts"] == "vctk":
            TTS_ENGINES["vctk"].synthesize(text, cfg["voice"], out)
        elif cfg["tts"] == "kokoro":
            TTS_ENGINES["kokoro"].synthesize(text, cfg["voice"], out)
        else:
            TTS_ENGINES["xtts"].synthesize(text, cfg["voice"], out, cfg["xtts_lang"])


    def _vc_pipeline(self, gen):
        """STT -> TTS voice changer. This thread only listens (mic opened and
        calibrated once); a second worker thread does hear/speak/play so the
        next phrase is already being captured meanwhile."""
        import numpy as np
        import queue
        cfg = self._vc_cfg
        self._vc_speaking = False      # True while our own voice is playing
        self._vc_speak_seq = 0          # bumps every time playback starts
        self._vc_speak_end = 0.0        # grace period after playback ends

        def alive():
            return self._vc_running and gen == self._vc_gen

        def st(text, color):
            if alive():
                self.root.after(0, lambda: self._vc_status.config(text=text, fg=color))

        def fail(msg):
            if alive():
                self._vc_running = False
                self.root.after(0, lambda: self._vc_status.config(
                    text=f"Error: {msg[:60]}", fg=RED))

        _vosk = _vrec_cls = None
        try:
            if cfg["stt"] == "vosk":
                from vosk import KaldiRecognizer as _vrec_cls
                st(f"Loading Vosk ({cfg['vlang']})...", YELLOW)
                _vosk = get_vosk_model(cfg["vlang"])
            elif cfg["stt"] == "fwhisper":
                st("Loading fast Whisper (first run downloads ~460 MB)...", YELLOW)
                _fw = get_fwhisper_model()
                # Warm-up pass: the first real transcribe otherwise pays one-time
                # setup cost (thread pool, allocations) on the user's first phrase.
                try:
                    st("Warming up...", YELLOW)
                    _silence = np.zeros(8000, dtype=np.float32)
                    list(_fw.transcribe(_silence, beam_size=1, without_timestamps=True)[0])
                except Exception as _e:
                    print(f"[AVS] VC warm-up skipped: {_e!r}", flush=True)
            else:
                st("Loading Whisper...", YELLOW)
                get_whisper_model()
        except Exception as e:
            fail(str(e))
            return

        jobs = queue.Queue(maxsize=3)

        def worker():
            while alive():
                try:
                    pcm, t_cap = jobs.get(timeout=0.5)
                except queue.Empty:
                    continue
                tmp = None
                err = False
                try:
                    waiting = jobs.qsize()
                    st("Processing..." + (f" ({waiting} waiting)" if waiting else ""), YELLOW)
                    t0 = time.time()
                    lang_used = cfg.get("lang_name")
                    if isinstance(pcm, str):            # streamed: already recognized
                        text = pcm.strip()
                    elif cfg["stt"] == "vosk":
                        rec = _vrec_cls(_vosk, 16000)
                        for _i in range(0, len(pcm), 8000):
                            rec.AcceptWaveform(pcm[_i:_i + 8000])
                        text = json.loads(rec.FinalResult()).get("text", "").strip()
                    elif cfg["stt"] == "fwhisper":
                        raw = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
                        segs, info = get_fwhisper_model().transcribe(
                            raw, language=cfg.get("wlang") or None, beam_size=1,
                            temperature=0.0, condition_on_previous_text=False,
                            without_timestamps=True, vad_filter=True,
                            vad_parameters={"min_silence_duration_ms": 300})
                        text = "".join(sg.text for sg in segs
                                       if getattr(sg, "no_speech_prob", 0.0) < 0.6).strip()
                        if not cfg.get("wlang"):
                            lang_used = "auto->" + str(info.language)
                    else:
                        raw = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
                        kw = {"language": cfg["wlang"]} if cfg.get("wlang") else {}
                        res = get_whisper_model().transcribe(
                            raw, fp16=False, temperature=0.0,
                            condition_on_previous_text=False,
                            without_timestamps=True, **kw)
                        text = res["text"].strip()
                        _sg = res.get("segments") or []
                        if _sg and all(g.get("no_speech_prob", 0) > 0.6
                                       and g.get("avg_logprob", 0) < -1.0 for g in _sg):
                            text = ""                   # Whisper itself says: no speech
                        if not cfg.get("wlang"):
                            lang_used = "auto->" + str(res.get("language", "?"))
                    t_hear = time.time()
                    if text.lower().strip(" .!?,-") in _VC_JUNK:
                        print(f"[AVS] VC: dropped noise hallucination {text!r}", flush=True)
                        text = ""
                    if not text or not alive():
                        continue
                    print(f"[AVS] VC heard: \"{text}\" (lang={lang_used})", flush=True)
                    st(f"Speaking: {text[:40]}", CYAN)
                    print(f"[AVS] VC speak: stt={cfg['stt']} lang={lang_used} "
                          f"tts={cfg['tts']} voice={cfg['voice']} chars={len(text)}",
                          flush=True)
                    # Streamed speech: synthesize sentence by sentence and start
                    # playing the first one while the rest are still being made.
                    import audio_fx
                    units = audio_fx.split_sentences(text) or [text]
                    ready = queue.Queue()

                    def synth_all():
                        try:
                            for u in units:
                                if not alive():
                                    break
                                fp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
                                fp.close()
                                try:
                                    self._vc_synth(cfg, u, fp.name)
                                    self._apply_tts_fx(fp.name, "vc_speed", "vc_pitch",
                                                       None, "vc_depth")
                                    voice_presets.apply_file(fp.name, self._vc_preset)
                                    audio_fx.apply_bass(fp.name, self._fx_vals.get("vc_bass", 0.0))
                                    voice_presets.apply_echo(fp.name, self._fx_vals.get("vc_echo", 0.0),
                                                             self._fx_vals.get("vc_echo_ms", 250.0))
                                except Exception:
                                    try: os.remove(fp.name)
                                    except OSError: pass
                                    raise
                                ready.put(fp.name)
                            ready.put(None)
                        except Exception as e2:
                            ready.put(e2)

                    threading.Thread(target=synth_all, daemon=True).start()
                    first = True
                    while alive():
                        got = ready.get()
                        if got is None:
                            break
                        if isinstance(got, Exception):
                            raise got
                        tmp = got
                        if not alive():          # stopped while this sentence was being made
                            break
                        if first:
                            first = False
                            t_spk = time.time()
                            print(f"[AVS] VC timing: queued {t0 - t_cap:.2f}s | "
                                  f"hear {t_hear - t0:.2f}s | speak {t_spk - t_hear:.2f}s | "
                                  f"from end of your phrase to first sound: {t_spk - t_cap:.2f}s "
                                  f"(+~0.4s silence wait before that; {len(units)} sentence(s))",
                                  flush=True)
                        self._vc_speaking = True
                        self._vc_speak_seq += 1
                        try:
                            self._vc_play(tmp, cfg, alive)
                        finally:
                            self._vc_speaking = False
                            self._vc_speak_end = time.time() + 0.4
                            try: os.remove(tmp)
                            except OSError: pass
                            tmp = None
                    while not ready.empty():            # stopped early: drop leftovers
                        left = ready.get_nowait()
                        if isinstance(left, str):
                            try: os.remove(left)
                            except OSError: pass
                except Exception as e:
                    err = True
                    print(f"[AVS] VC worker error: {e!r}", flush=True)
                    st(f"Error: {str(e)[:50]}", RED)
                    time.sleep(1)
                finally:
                    if tmp:
                        try:
                            os.remove(tmp)
                        except OSError:
                            pass
                    if not err and jobs.empty():
                        st("Listening...", GREEN)

        threading.Thread(target=worker, daemon=True).start()

        def listen_vosk(source):
            """Streaming recognition: audio goes into Vosk while you are still
            talking, so the text is ready the moment the phrase ends. Returns
            (text, voiced_seconds) or None if nothing was said."""
            import audioop
            from collections import deque
            rate = int(source.SAMPLE_RATE)
            per = source.CHUNK / float(rate)
            thr = rec.energy_threshold
            pre = deque(maxlen=4)           # ~ the last 4 chunks, so word onsets aren't lost
            vrec = None
            cvt = None
            voiced = silent = total = 0.0
            t_idle = time.time()
            while alive():
                data = source.stream.read(source.CHUNK)
                loud = audioop.rms(data, 2) > thr
                if vrec is None:
                    pre.append(data)
                    if loud:
                        vrec = _vrec_cls(_vosk, 16000)
                        for d in pre:
                            out, cvt = audioop.ratecv(d, 2, 1, rate, 16000, cvt)
                            vrec.AcceptWaveform(out)
                        pre.clear()
                        voiced = per
                        silent = total = 0.0
                    elif time.time() - t_idle > 1.0:
                        return None
                    continue
                out, cvt = audioop.ratecv(data, 2, 1, rate, 16000, cvt)
                vrec.AcceptWaveform(out)
                total += per
                if loud:
                    voiced += per
                    silent = 0.0
                else:
                    silent += per
                if silent >= rec.pause_threshold or total >= 7.0:
                    text = json.loads(vrec.FinalResult()).get("text", "").strip()
                    return text, voiced
            return None

        rec = sr.Recognizer()               # its own: the short pause must not change Speech-to-Text
        rec.pause_threshold = 0.4           # end of phrase after ~0.4 s silence
        rec.non_speaking_duration = 0.3
        mic_idx = self._resolve_mic_index()
        while alive():
            try:
                with self._open_mic(mic_idx) as source:
                    rec.adjust_for_ambient_noise(source, duration=0.5)
                    st("Listening...", GREEN)
                    while alive():
                        was_speaking = self._vc_speaking
                        seq0 = self._vc_speak_seq
                        if cfg["stt"] == "vosk":
                            got = listen_vosk(source)
                            if not alive():
                                break
                            if got is None:
                                continue
                            pcm, _voiced = got      # recognized text, not audio
                            short = _voiced < 0.25 or not pcm
                        else:
                            try:
                                audio = rec.listen(source, timeout=1, phrase_time_limit=7)
                            except sr.WaitTimeoutError:
                                continue
                            if not alive():
                                break
                            pcm = None
                        if cfg["playback"] and (was_speaking or self._vc_speaking
                                                or seq0 != self._vc_speak_seq
                                                or time.time() < self._vc_speak_end):
                            print("[AVS] VC: ignored a phrase heard during our own "
                                  "playback", flush=True)
                            continue
                        if pcm is None:
                            pcm = audio.get_raw_data(convert_rate=16000, convert_width=2)
                            short = _voiced_seconds(pcm, rec.energy_threshold) < 0.3
                            if short:
                                print("[AVS] VC: ignored a short noise (click/typing)",
                                      flush=True)
                        if short:
                            continue
                        item = (pcm, time.time())
                        try:
                            jobs.put_nowait(item)
                        except queue.Full:
                            try:
                                jobs.get_nowait()
                                print("[AVS] VC: behind - dropped the oldest phrase",
                                      flush=True)
                            except queue.Empty:
                                pass
                            try:
                                jobs.put_nowait(item)
                            except queue.Full:
                                pass
            except Exception as e:
                print(f"[AVS] VC capture error: {e!r}", flush=True)
                if isinstance(e, RuntimeError) and alive():
                    # Muted / unopenable mic won't fix itself: stop instead of retrying forever
                    msg = str(e)
                    fail(msg)
                    self.root.after(0, lambda m=msg: messagebox.showerror("Microphone Error", m))
                    return
                if alive():
                    st(f"Error: {str(e)[:50]}", RED)
                    time.sleep(1)
