"""The Text-to-Speech tab: voices, favourites, sliders, preview, save and the curve timeline."""
import os
import shutil
import tempfile
import threading
import time
import tkinter as tk
import traceback
import types
from tkinter import filedialog, messagebox, ttk

import pygame

import dialogs
import tempfiles
from api_backend import _voice_catalog
import voice_presets
from appconfig import TTS_ENGINES
from engines.coqui_xtts import CLONE_PREFIX
from languages import LANG_XTTS, SPEAKER_MAP, XTTS_LANG_DISPLAY, XTTS_SUPPORTED, disp
from prefs import (LAST_FOLDER, _default_out_folder, _settings_path, persist_favorites,
                   persist_folder)
from theme import (BG, BLUE, BORDER, CARD, CYAN, FG, FG_DIM, GREEN, PURPLE, RED, SURFACE,
                   YELLOW)

# Longer texts are spoken piece by piece, so there is progress to show and a place to stop
LONG_TEXT_CHARS = 600


class _Cancelled(Exception):
    """A long Preview / Save was stopped."""


def _duration(seconds):
    if seconds < 90:
        return f"{max(1, round(seconds))} s"
    minutes = round(seconds / 60)
    if minutes < 90:
        return f"{minutes} min"
    return f"{minutes // 60} h {minutes % 60} min"


class TTSTabMixin:
    def _build_tts_frame(self):
        f = self._lf("Text-to-Speech")
        ob = tk.Frame(f, bg=CARD); ob.pack(fill="x", padx=2, pady=(0,4))
        tk.Label(ob, text="OFFLINE", bg=CARD, fg=GREEN,
                 font=("Segoe UI",8,"bold")).pack(side="left")
        self._label(ob, "  Both engines run 100% locally",
                    fg=FG_DIM, font=("Segoe UI",8)).pack(side="left")

        eng = tk.Frame(f, bg=CARD); eng.pack(fill="x", padx=2, pady=(0,4))
        self._label(eng, "Engine:").pack(side="left")
        self.tts_engine = tk.StringVar(value="VCTK (English voices)")
        ttk.Combobox(eng, textvariable=self.tts_engine, state="readonly",
                     width=30, font=("Segoe UI",9),
                     values=["VCTK (English voices)", "XTTS-v2 (Multilingual)",
                             "Kokoro (Fast, natural)"]
                     ).pack(side="left", padx=(4,10))
        self.tts_engine.trace_add("write", lambda *_: self._on_engine_change())
        self._btn(eng, "Find voice by traits...", self._open_voice_finder,
                  color=SURFACE, fg=CYAN, pady=2).pack(side="right")

        self._xtts_lang_frame = tk.Frame(eng, bg=CARD)
        self._label(self._xtts_lang_frame, "Language:").pack(side="left")
        self.xtts_lang_var = tk.StringVar(value=XTTS_LANG_DISPLAY[0])
        self._searchable_combo(self._xtts_lang_frame, self.xtts_lang_var,
                               XTTS_LANG_DISPLAY, width=16, side="left", padx=4)

        self._label(f, "Enter text to speak:").pack(anchor="w", padx=2, pady=(2,2))
        self.text_entry = self._textarea(f, height=4)

        self._vctk_panel = tk.Frame(f, bg=CARD); self._vctk_panel.pack(fill="x")
        vrow = tk.Frame(self._vctk_panel, bg=CARD); vrow.pack(fill="x", padx=2, pady=3)
        self._label(vrow, "Voice:").pack(side="left")
        self.speaker_var = tk.StringVar()
        self.speaker_dropdown = self._searchable_combo(
            vrow, self.speaker_var, [], width=28, side="left", padx=(4,10))
        self._label(vrow, "Filter:").pack(side="left")
        self.gender_filter = tk.StringVar(value="All")
        for lbl, val in [("All","All"),("Fav","Fav"),("Male","Male"),("Female","Female")]:
            tk.Radiobutton(vrow, text=lbl, variable=self.gender_filter, value=val,
                           command=self.refresh_voice_list,
                           bg=CARD, fg=FG, selectcolor=SURFACE,
                           activebackground=CARD, activeforeground=FG,
                           font=("Segoe UI",9)).pack(side="left", padx=3)

        frow = tk.Frame(self._vctk_panel, bg=CARD); frow.pack(fill="x", padx=2, pady=2)
        self.fav_btn = self._btn(frow, "Add to Favorites",
                                  self.toggle_favorite, color=SURFACE, fg=YELLOW)
        self.fav_btn.pack(side="left")
        self.fav_status = self._label(frow, ""); self.fav_status.pack(side="left", padx=10)
        self.refresh_voice_list()
        self.speaker_var.trace_add("write", lambda *_: self.update_fav_btn())

        self._xtts_panel = tk.Frame(f, bg=CARD)
        self._label(self._xtts_panel,
                    f"XTTS-v2  {len(XTTS_LANG_DISPLAY)} of the app's languages "
                    "supported (see dropdown above)",
                    fg=FG_DIM, font=("Segoe UI",8)).pack(anchor="w", padx=4, pady=(4,0))
        xvrow = tk.Frame(self._xtts_panel, bg=CARD); xvrow.pack(fill="x", padx=4, pady=4)
        self._label(xvrow, "Voice:").pack(side="left")
        xtts_voices = TTS_ENGINES["xtts"].list_voices()
        self.xtts_speaker_var = tk.StringVar(
            value=xtts_voices[0] if xtts_voices else "")
        self._xtts_preset_dropdown = self._searchable_combo(
            xvrow, self.xtts_speaker_var, xtts_voices, width=22,
            side="left", padx=(4,10))

        self.xtts_clone_path = None
        xcrow = tk.Frame(self._xtts_panel, bg=CARD); xcrow.pack(fill="x", padx=4, pady=(0,4))
        self._btn(xcrow, "Clone Voice from File...", self._pick_xtts_clone,
                  color=SURFACE).pack(side="left")
        self._xtts_clone_label = self._label(
            xcrow, "  Using built-in preset voice above", fg=FG_DIM, font=("Segoe UI",8))
        self._xtts_clone_label.pack(side="left", padx=4)
        self._xtts_clone_clear = self._btn(
            xcrow, "Clear", self._clear_xtts_clone, color=SURFACE, fg=RED)
        self._xtts_clone_clear.pack(side="left", padx=4)
        self._xtts_clone_clear.pack_forget()  # only shown once a clone file is set

        # Kokoro panel (voice list comes from the voices file, so it is
        # filled in when the engine is selected - see _on_engine_change)
        self._kokoro_panel = tk.Frame(f, bg=CARD)
        self._label(self._kokoro_panel,
                    "Kokoro  54 voices in 9 languages - the voice decides the language",
                    fg=FG_DIM, font=("Segoe UI",8)).pack(anchor="w", padx=4, pady=(4,0))
        kvrow = tk.Frame(self._kokoro_panel, bg=CARD); kvrow.pack(fill="x", padx=4, pady=4)
        self._label(kvrow, "Voice:").pack(side="left")
        self._kokoro_map = {}
        self.kokoro_voice_var = tk.StringVar(value="")
        self._kokoro_dropdown = self._searchable_combo(
            kvrow, self.kokoro_voice_var, [], width=34, side="left", padx=(4,10))
        self._kokoro_note = self._label(kvrow, "", fg=YELLOW, font=("Segoe UI",8))
        self._kokoro_note.pack(side="left")

        # Speed slider
        spd = tk.Frame(f, bg=CARD); spd.pack(fill="x", padx=2, pady=4)
        self._speed_row = spd          # engine panels are packed before this row
        self._label(spd, "Speed:").pack(side="left")
        self.tts_speed = tk.DoubleVar(value=1.0)
        speed_slider = ttk.Scale(spd, from_=0.5, to=2.0, orient="horizontal",
                                  variable=self.tts_speed, length=200)
        speed_slider.pack(side="left", padx=6)
        self._value_entry(spd, self.tts_speed, 0.5, 2.0, 100.0, "{:.0f}", "%")
        self._btn(spd, "Reset", lambda: self.tts_speed.set(1.0),
                  color=SURFACE, padx=6).pack(side="left", padx=4)

        # Pitch slider (post-process, works with every engine)
        pch = tk.Frame(f, bg=CARD); pch.pack(fill="x", padx=2, pady=4)
        self._label(pch, "Pitch:").pack(side="left")
        self.tts_pitch = tk.DoubleVar(value=0.0)
        pitch_slider = ttk.Scale(pch, from_=-12.0, to=12.0, orient="horizontal",
                                 variable=self.tts_pitch, length=200)
        pitch_slider.pack(side="left", padx=6)
        self._value_entry(pch, self.tts_pitch, -12.0, 12.0, 1.0, "{:+.1f}", " st")
        self._btn(pch, "Reset", lambda: self.tts_pitch.set(0.0),
                  color=SURFACE, padx=6).pack(side="left", padx=4)

        # Volume slider (post-process gain, 0-200 %)
        vol = tk.Frame(f, bg=CARD); vol.pack(fill="x", padx=2, pady=4)
        self._label(vol, "Volume:").pack(side="left")
        self.tts_volume = tk.DoubleVar(value=1.0)
        vol_slider = ttk.Scale(vol, from_=0.0, to=2.0, orient="horizontal",
                               variable=self.tts_volume, length=200)
        vol_slider.pack(side="left", padx=6)
        self._value_entry(vol, self.tts_volume, 0.0, 2.0, 100.0, "{:.0f}", "%")
        self._btn(vol, "Reset", lambda: self.tts_volume.set(1.0),
                  color=SURFACE, padx=6).pack(side="left", padx=4)
        # Depth: moves the voice's formants (body / throat size) WITHOUT
        # changing the pitch. + = deeper, bigger body; - = lighter, smaller.
        dep = tk.Frame(f, bg=CARD); dep.pack(fill="x", padx=2, pady=4)
        self._label(dep, "Depth:").pack(side="left")
        self.tts_depth = tk.DoubleVar(value=0.0)
        ttk.Scale(dep, from_=-8.0, to=8.0, orient="horizontal",
                  variable=self.tts_depth, length=200).pack(side="left", padx=6)
        self._value_entry(dep, self.tts_depth, -8.0, 8.0, 1.0, "{:+.1f}", "")
        self._btn(dep, "Reset", lambda: self.tts_depth.set(0.0),
                  color=SURFACE, padx=6).pack(side="left", padx=4)
        self._label(dep, "+ deeper / - lighter, pitch unchanged",
                    fg=FG_DIM, font=("Segoe UI", 8)).pack(side="left", padx=4)
        bas = tk.Frame(f, bg=CARD); bas.pack(fill="x", padx=2, pady=4)
        self._label(bas, "Bass:").pack(side="left")
        self.tts_bass = tk.DoubleVar(value=0.0)
        ttk.Scale(bas, from_=-12.0, to=12.0, orient="horizontal",
                  variable=self.tts_bass, length=200).pack(side="left", padx=6)
        self._value_entry(bas, self.tts_bass, -12.0, 12.0, 1.0, "{:+.0f}", " dB")
        self._btn(bas, "Reset", lambda: self.tts_bass.set(0.0),
                  color=SURFACE, padx=6).pack(side="left", padx=4)
        self._fx_track(self.tts_bass, "bass")
        ec = tk.Frame(f, bg=CARD); ec.pack(fill="x", padx=2, pady=4)
        self._label(ec, "Echo:").pack(side="left")
        self.tts_echo = tk.DoubleVar(value=0.0)
        ttk.Scale(ec, from_=0.0, to=1.0, orient="horizontal",
                  variable=self.tts_echo, length=130).pack(side="left", padx=6)
        self._value_entry(ec, self.tts_echo, 0.0, 1.0, 100.0, "{:.0f}", "%")
        self._label(ec, "  Gap:").pack(side="left")
        self.tts_echo_ms = tk.DoubleVar(value=250.0)
        ttk.Scale(ec, from_=40.0, to=600.0, orient="horizontal",
                  variable=self.tts_echo_ms, length=130).pack(side="left", padx=6)
        self._value_entry(ec, self.tts_echo_ms, 40.0, 600.0, 1.0, "{:.0f}", " ms")
        self._btn(ec, "Reset", lambda: self.tts_echo.set(0.0),
                  color=SURFACE, padx=6).pack(side="left", padx=4)
        self._fx_track(self.tts_echo, "echo")
        self._fx_track(self.tts_echo_ms, "echo_ms")
        self._fx_track(self.tts_speed, "speed")
        self._fx_track(self.tts_pitch, "pitch")
        self._fx_track(self.tts_volume, "volume")
        self._fx_track(self.tts_depth, "depth")

        # Speed / pitch / volume curves (CapCut-style editor)
        self._curves = {"on": False, "smooth": True,
                        "speed": [(0.0, 1.0), (1.0, 1.0)],
                        "pitch": [(0.0, 0.0), (1.0, 0.0)],
                        "volume": [(0.0, 1.0), (1.0, 1.0)]}
        self.tts_curves_on = tk.BooleanVar(value=False)
        self.tts_curves_on.trace_add(
            "write", lambda *_: self._curves.__setitem__(
                "on", bool(self.tts_curves_on.get())))
        cvr = tk.Frame(f, bg=CARD); cvr.pack(fill="x", padx=2, pady=4)
        self._label(cvr, "Mode:").pack(side="left")
        ttk.Radiobutton(cvr, text="Sliders", variable=self.tts_curves_on,
                        value=False).pack(side="left", padx=(6, 2))
        ttk.Radiobutton(cvr, text="Curves", variable=self.tts_curves_on,
                        value=True).pack(side="left", padx=(2, 8))
        self._btn(cvr, "Edit curves...", self._open_curve_editor,
                  color=SURFACE, padx=8).pack(side="left", padx=4)

        def _sync_fx_mode(*_):
            # sliders and curves are either/or: grey the sliders out in Curves mode
            st = ["disabled"] if self.tts_curves_on.get() else ["!disabled"]
            for w in (speed_slider, pitch_slider, vol_slider):
                w.state(st)
        self.tts_curves_on.trace_add("write", _sync_fx_mode)
        _sync_fx_mode()

        # Extra speed / pitch for just the text selected in the box above
        sel = tk.Frame(f, bg=CARD); sel.pack(fill="x", padx=2, pady=4)
        self.tts_sel_on = tk.BooleanVar(value=False)
        ttk.Checkbutton(sel, text="Selected text only:",
                        variable=self.tts_sel_on).pack(side="left")
        self.tts_sel_speed = tk.DoubleVar(value=1.0)
        self._label(sel, "Speed").pack(side="left", padx=(8, 0))
        ttk.Scale(sel, from_=0.5, to=2.0, orient="horizontal",
                  variable=self.tts_sel_speed, length=90).pack(side="left", padx=4)
        self._value_entry(sel, self.tts_sel_speed, 0.5, 2.0, 100.0, "{:.0f}", "%")
        self.tts_sel_pitch = tk.DoubleVar(value=0.0)
        self._label(sel, "Pitch").pack(side="left", padx=(8, 0))
        ttk.Scale(sel, from_=-12.0, to=12.0, orient="horizontal",
                  variable=self.tts_sel_pitch, length=90).pack(side="left", padx=4)
        self._value_entry(sel, self.tts_sel_pitch, -12.0, 12.0, 1.0, "{:+.1f}", " st")
        self._label(f, "Select words in the text box; only they get this extra speed / pitch "
                       "(Sliders mode).", fg=FG_DIM,
                    font=("Segoe UI", 8)).pack(anchor="w", padx=4)

        fldr = tk.Frame(f, bg=CARD); fldr.pack(fill="x", padx=2, pady=4)
        self._label(fldr, "Save to:").pack(side="left")
        self.save_path_var = tk.StringVar(
            value=LAST_FOLDER if LAST_FOLDER and os.path.exists(LAST_FOLDER) else _default_out_folder())
        tk.Entry(fldr, textvariable=self.save_path_var, bg=SURFACE, fg=FG,
                 insertbackground=BLUE, relief="flat",
                 font=("Segoe UI",9), width=46).pack(side="left", padx=6)
        self._btn(fldr, "Browse", self.browse_folder).pack(side="left")
        self._btn(fldr, "Open folder", lambda: self._open_folder_ui(self.save_path_var.get()),
                  color=SURFACE, padx=8).pack(side="left", padx=(4, 0))

        brow = tk.Frame(f, bg=CARD); brow.pack(pady=(6,2))
        self._btn(brow, "Preview",    self.preview_voice,  color=BLUE,  fg=BG, bold=True).pack(side="left", padx=5)
        self._btn(brow, "Save Audio", self.generate_voice, color=GREEN, fg=BG, bold=True).pack(side="left", padx=5)
        self._btn(brow, "Stop",       self.stop_preview,   color=RED,   fg=BG, bold=True).pack(side="left", padx=5)

        self._prog_label, self._progressbar_w = self._prog_widgets(f, "Loading")
        self.tts_status = self._label(f, "Ready", fg=FG_DIM)
        self.tts_status.pack(pady=(2,6))

    def _pick_xtts_clone(self):
        path = filedialog.askopenfilename(
            title="Choose a reference voice clip to clone",
            filetypes=[("Audio files", "*.wav *.mp3 *.flac *.m4a *.ogg"),
                       ("All files", "*.*")])
        if not path:
            return
        self.xtts_clone_path = path
        fname = os.path.basename(path)
        self._xtts_clone_label.config(
            text=f"  Cloning from: {fname}", fg=GREEN)
        self._xtts_clone_clear.pack(side="left", padx=4)
        self._xtts_preset_dropdown.config(state="disabled")

    def _clear_xtts_clone(self):
        self.xtts_clone_path = None
        self._xtts_clone_label.config(
            text="  Using built-in preset voice above", fg=FG_DIM)
        self._xtts_clone_clear.pack_forget()
        self._xtts_preset_dropdown.config(state="normal")

    def _xtts_voice_arg(self):
        """The `voice` string to hand XTTS's synthesize(): a cloned
        reference clip if one was picked, otherwise the selected preset
        name. See engines/coqui_xtts.py's CLONE_PREFIX for how this
        gets interpreted on the other end."""
        if getattr(self, "xtts_clone_path", None):
            return CLONE_PREFIX + self.xtts_clone_path
        return self.xtts_speaker_var.get()

    def _engine_key(self):
        e = self.tts_engine.get()
        if e.startswith("XTTS"):
            return "xtts"
        return "kokoro" if e.startswith("Kokoro") else "vctk"

    def _refresh_kokoro_voices(self):
        spec = TTS_ENGINES["kokoro"]
        try:
            ids = spec.list_voices() if spec.is_installed() else []
        except Exception as e:
            print(f"[AVS] Kokoro voice list failed: {e}")
            ids = []
        from engines.kokoro import describe_voice
        self._kokoro_map = {f"{vid}  -  {describe_voice(vid)}": vid for vid in ids}
        names = list(self._kokoro_map)
        self._kokoro_dropdown.set_values(names)
        if names and self.kokoro_voice_var.get() not in self._kokoro_map:
            default = next((n for n in names if n.startswith("af_heart")), names[0])
            self.kokoro_voice_var.set(default)
        self._kokoro_note.config(
            text="" if names else "Not installed - download it in Models & Setup")

    def _kokoro_voice_arg(self):
        return self._kokoro_map.get(self.kokoro_voice_var.get())

    # ---- voice finder (voice_finder.py) ----------------------------------
    def _open_voice_finder(self):
        win = getattr(self, "_vf_win", None)
        try:
            if win is not None and win.win.winfo_exists():
                win.win.lift(); win._reload_catalog(); return
        except Exception:
            pass
        import voice_finder
        theme = dict(BG=BG, CARD=CARD, SURFACE=SURFACE, FG=FG, FG_DIM=FG_DIM,
                     BLUE=BLUE, GREEN=GREEN, RED=RED, PURPLE=PURPLE)
        cache = os.path.join(os.path.dirname(_settings_path()), "voice_traits.json")
        self._vf_win = voice_finder.VoiceFinder(self, theme, cache)

    def _vf_catalog(self):
        return _voice_catalog()

    def _vf_apply(self, engine, voice):
        """Select a voice found by the voice finder in the TTS tab."""
        if engine == "vctk":
            self.tts_engine.set("VCTK (English voices)")
            self.gender_filter.set("All"); self.refresh_voice_list()
            name = next((n for n, (sid, _g) in SPEAKER_MAP.items() if sid == voice), None)
            d = next((k for k, v in self._voice_name_map.items() if v == name), None)
            if d: self.speaker_dropdown.set(d)
        elif engine == "kokoro":
            self.tts_engine.set("Kokoro (Fast, natural)")
            self._refresh_kokoro_voices()
            d = next((k for k, v in self._kokoro_map.items() if v == voice), None)
            if d: self.kokoro_voice_var.set(d)
        else:
            self.tts_engine.set("XTTS-v2 (Multilingual)")
            self._clear_xtts_clone()
            self.xtts_speaker_var.set(voice)
        self._set_tts_status(f"Voice set to {voice}", GREEN)

    def _on_engine_change(self):
        key = self._engine_key()
        self._vctk_panel.pack_forget()
        self._xtts_panel.pack_forget()
        self._kokoro_panel.pack_forget()
        self._xtts_lang_frame.pack_forget()
        if key == "xtts":
            self._xtts_lang_frame.pack(side="left")
            self._xtts_panel.pack(fill="x", before=self._speed_row)
        elif key == "kokoro":
            self._refresh_kokoro_voices()
            self._kokoro_panel.pack(fill="x", before=self._speed_row)
        else:
            self._vctk_panel.pack(fill="x", before=self._speed_row)

    def refresh_voice_list(self):
        filt = self.gender_filter.get(); entries = []
        for name, (sid, gender) in SPEAKER_MAP.items():
            if filt == "Fav"    and name not in self.favorites: continue
            if filt == "Male"   and gender != "M":              continue
            if filt == "Female" and gender != "F":              continue
            star  = "* " if name in self.favorites else ""
            gicon = "M " if gender == "M" else "F "
            entries.append((name in self.favorites, name, f"{star}{gicon}{disp(name,sid)}"))
        entries.sort(key=lambda x: (not x[0], x[1]))
        self._voice_name_map = {e[2]: e[1] for e in entries}
        display = [e[2] for e in entries]
        self.speaker_dropdown.set_values(display)
        if display:
            cur = self.speaker_var.get(); cn = self._voice_name_map.get(cur)
            self.speaker_dropdown.set(
                next((d for d in display if self._voice_name_map.get(d) == cn), display[0]))
        self.update_fav_btn()

    def get_selected_speaker_id(self):
        real = self._voice_name_map.get(self.speaker_var.get())
        return SPEAKER_MAP[real][0] if real and real in SPEAKER_MAP else None

    def get_selected_real_name(self):
        return self._voice_name_map.get(self.speaker_var.get())

    def update_fav_btn(self):
        if self.fav_btn is None: return
        name = self.get_selected_real_name()
        self.fav_btn.config(
            text="Remove Favorite" if name in self.favorites else "Add to Favorites",
            fg=YELLOW if name in self.favorites else FG_DIM)

    def toggle_favorite(self):
        name = self.get_selected_real_name()
        if not name: return
        if name in self.favorites:
            self.favorites.discard(name)
            self.fav_status.config(text=f"Removed {name}", fg=RED)
        else:
            self.favorites.add(name)
            self.fav_status.config(text=f"Added {name}!", fg=YELLOW)
        persist_favorites(self.favorites); self.refresh_voice_list()
        self.root.after(2000, lambda: self.fav_status.config(text=""))

    def browse_folder(self):
        def chosen(folder):
            self.save_path_var.set(folder); persist_folder(folder)
        dialogs.pick_folder(self.root, self.save_path_var.get(), "Save speech to", chosen)

    def get_next_filename(self):
        folder = self.save_path_var.get()
        if not folder: messagebox.showerror("Error", "Please select a save folder."); return None
        try:
            os.makedirs(folder, exist_ok=True)
            i = 1
            while True:
                p = os.path.join(folder, f"ai_voice{i}.wav")
                try:
                    open(p, "xb").close()  # reserve the name now, so a second quick Save gets the next one
                    return p
                except FileExistsError:
                    i += 1
        except OSError as e:               # read-only folder, unplugged drive, a file in the way ...
            messagebox.showerror("Save", f"Could not save in this folder:\n{folder}\n\n{e}")
            return None

    def _get_text(self):
        t = self.text_entry.get("1.0", tk.END).strip()
        if not t: messagebox.showerror("Error", "Please enter some text first."); return None
        return t

    def _set_tts_status(self, t, c=FG_DIM): self.tts_status.config(text=t, fg=c)
    def _start_loading(self, msg):
        self._prog_label.config(text=msg, fg=BLUE)
        self._progressbar_w.config(mode="indeterminate"); self._progressbar_w.start(12)

    def _stop_loading(self):
        self._progressbar_w.stop()
        self._progressbar_w.config(mode="indeterminate", value=0)
        self._prog_label.config(text="")
    def _is_xtts(self): return self.tts_engine.get().startswith("XTTS")

    # ---- one synthesis call, any engine ---------------------------------
    def _tts_snapshot(self, sid):
        """(engine, voice, language) for the current TTS-tab settings."""
        key = self._engine_key()
        if key == "xtts":
            lang = LANG_XTTS[self.xtts_lang_var.get()]
            return ("xtts", self._xtts_voice_arg(), lang if lang in XTTS_SUPPORTED else "en")
        if key == "kokoro":
            return ("kokoro", sid, None)
        return ("vctk", sid, None)

    def _tts_synth(self, snap, text, out):
        key, voice, lang = snap
        if key == "xtts":
            TTS_ENGINES["xtts"].synthesize(text, voice, out, lang)
        else:
            TTS_ENGINES[key].synthesize(text, voice, out)

    # ---- long texts: piece by piece, with progress and Stop -------------
    def _speech_progress(self, cancel, t0, done, total):
        """Worker thread: show how far a long job is; ends it if it was cancelled."""
        if cancel.is_set():
            raise _Cancelled
        left = (time.time() - t0) / done * (total - done) if done else None
        msg = f"Generating: {100 * done // total}% done"
        if left is not None:
            msg += f", about {_duration(left)} left"

        def show():
            if cancel.is_set():
                return
            self._progressbar_w.stop()
            self._progressbar_w.config(mode="determinate", maximum=total, value=done)
            self._prog_label.config(text=msg + " (Stop cancels)", fg=BLUE)
        self.root.after(0, show)

    def _speech_pieces(self, text):
        """[(piece, extra)] for a long text; extra is the (speed, pitch) of the selected span."""
        import audio_fx
        job = getattr(self, "_sel_job", None)
        if not job or job[0] != text:
            return [(c, None) for c in audio_fx.speech_chunks(text)]
        _full, parts, sp, pt = job
        return [(c, (sp, pt) if i == 1 else None)
                for i, part in enumerate(parts) for c in audio_fx.speech_chunks(part)]

    def _synth_long(self, snap, text, out, cancel):
        """Write `text` to `out` piece by piece (effects included), so that hours of
        audio are never held in memory. Returns the effects summary."""
        import audio_fx
        import soundfile as sf
        pieces = self._speech_pieces(text)
        if not pieces:
            raise ValueError("Nothing to speak.")
        total, done, t0 = sum(len(p) for p, _ in pieces), 0, time.time()
        fx, target = "no effects (sliders at default)", None
        try:
            for piece, extra in pieces:
                self._speech_progress(cancel, t0, done, total)
                tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False); tmp.close()
                try:
                    self._tts_synth(snap, piece, tmp.name)
                    if extra:
                        audio_fx.apply_fx(tmp.name, *extra)
                    fx = self._apply_tts_fx(tmp.name, "speed", "pitch", "volume", "depth",
                                            quiet=True, bass_key="bass")
                    y, sr = audio_fx.load_wav_mono(tmp.name)
                finally:
                    try: os.remove(tmp.name)
                    except OSError: pass
                if target is None:
                    target = sf.SoundFile(out, "w", sr, 1, subtype="PCM_16", format="WAV")
                elif sr != target.samplerate:
                    import librosa
                    y = librosa.resample(y, orig_sr=sr, target_sr=target.samplerate)
                target.write(y.clip(-1.0, 1.0))
                target.write([0.0] * int(target.samplerate * 0.15))
                done += len(piece)
        finally:
            if target is not None:
                target.close()
        if cancel.is_set():
            raise _Cancelled
        print(f"[AVS] FX: {fx}")
        return fx

    def _render_speech(self, text, sid, out, cancel):
        """Speak `text` into `out` with the tab's effects; returns the effects summary."""
        fx = self._render_dry(text, sid, out, cancel)
        vals = getattr(self, "_fx_vals", {})
        amount = vals.get("echo", 0.0)
        if amount >= 0.01:              # over the finished file, so repeats cross the pieces
            voice_presets.apply_echo(out, amount, vals.get("echo_ms", 250.0))
            fx = f"{fx}, echo {amount * 100:.0f}%"
        return fx

    def _render_dry(self, text, sid, out, cancel):
        """Everything but the echo."""
        snap = self._tts_snapshot(sid)
        if self._curves.get("on"):
            # curves are placed on a timeline built sentence by sentence;
            # reuse that exact audio so they line up
            t0 = time.time()
            ref = self._get_timed_ref(
                text, snap, lambda n, total: self._speech_progress(cancel, t0, n - 1, total))
            shutil.copyfile(ref["path"], out)
        elif len(text) > LONG_TEXT_CHARS:
            return self._synth_long(snap, text, out, cancel)
        else:
            self._tts_synth_sel(snap, text, out)
        return self._apply_tts_fx(out, "speed", "pitch", "volume", "depth", bass_key="bass")

    def _cancel_speech_jobs(self):
        """End long Preview / Save jobs at the next piece (Stop, and closing the window)."""
        for cancel in list(getattr(self, "_speech_jobs", {})):
            cancel.set()

    def _speech_job(self, kind):
        """A new cancel flag for a "preview" or "save" job, listed until the job ends."""
        cancel = threading.Event()
        self.__dict__.setdefault("_speech_jobs", {})[cancel] = kind
        return cancel

    def _long_text_note(self, text, plain):
        if len(text) <= LONG_TEXT_CHARS:
            return plain
        return f"Long text: about {_duration(len(text) / 16)} of audio. Stop cancels."

    def _sel_capture(self):
        """Main thread: remember the selected text span and its extra
        speed / pitch for the next Preview or Save (None = not in use)."""
        self._sel_job = None
        try:
            if not self.tts_sel_on.get() or self._curves.get("on"):
                return
            sp = float(self.tts_sel_speed.get())
            pt = float(self.tts_sel_pitch.get())
            if abs(sp - 1.0) < 0.01 and abs(pt) < 0.05:
                return
            rng = self.text_entry.tag_ranges("sel")
            if not rng:
                return
            full = self.text_entry.get("1.0", "end-1c")
            a = len(self.text_entry.get("1.0", rng[0]))
            b = len(self.text_entry.get("1.0", rng[1]))
            parts = (full[:a].strip(), full[a:b].strip(), full[b:].strip())
            if parts[1]:
                self._sel_job = (full.strip(), parts, sp, pt)
        except Exception:
            traceback.print_exc()

    def _tts_synth_sel(self, snap, text, out):
        """Like _tts_synth, but the selected span gets its own speed/pitch."""
        job = getattr(self, "_sel_job", None)
        if not job or job[0] != text:
            return self._tts_synth(snap, text, out)
        import audio_fx
        _full, parts, sp, pt = job
        pieces, sr0 = [], None
        for i, part in enumerate(parts):
            if not part:
                continue
            tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False); tmp.close()
            try:
                self._tts_synth(snap, part, tmp.name)
                if i == 1:
                    audio_fx.apply_fx(tmp.name, sp, pt)
                y, sr = audio_fx.load_wav_mono(tmp.name)
            finally:
                try: os.remove(tmp.name)
                except OSError: pass
            if sr0 is None:
                sr0 = sr
            elif sr != sr0:
                import librosa
                y = librosa.resample(y, orig_sr=sr, target_sr=sr0)
            pieces.append(y)
        y, _spans = audio_fx.stitch(pieces, sr0, gap_s=0.1)
        audio_fx.write_wav(out, y, sr0)

    # ---- timeline reference (curve editor) ------------------------------
    def _get_timed_ref(self, text, snap, progress=None):
        """Synthesize `text` one sentence at a time and stitch the pieces,
        so every sentence's position in the audio is known exactly. The
        result is cached: the curves are drawn against THIS audio, and
        Preview/Save reuse it (re-synthesizing would give slightly different
        timing and the curves would land in the wrong places)."""
        import audio_fx
        key = (snap, text)
        ref = getattr(self, "_tl_ref", None)
        if ref and ref["key"] == key and os.path.exists(ref["path"]):
            return ref
        units = audio_fx.split_sentences(text)
        if not units:
            raise ValueError("Nothing to speak.")
        parts, sr = [], None
        for n, unit in enumerate(units, 1):
            if progress:
                progress(n, len(units))
            tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False); tmp.close()
            try:
                self._tts_synth(snap, unit, tmp.name)
                y, sr_i = audio_fx.load_wav_mono(tmp.name)
            finally:
                try: os.remove(tmp.name)
                except OSError: pass
            if sr is None:
                sr = sr_i
            elif sr_i != sr:
                import librosa
                y = librosa.resample(y, orig_sr=sr_i, target_sr=sr)
            parts.append(y)
        y, spans = audio_fx.stitch(parts, sr)
        out = tempfile.NamedTemporaryFile(suffix=".wav", delete=False); out.close()
        audio_fx.write_wav(out.name, y, sr)
        ref = {"key": key, "path": out.name, "sr": sr,
               "sentences": [(a, b, u) for (a, b), u in zip(spans, units)],
               "pauses": audio_fx.find_pauses(y, sr)}
        old = getattr(self, "_tl_ref", None)
        self._tl_ref = ref
        if old and old["path"] != ref["path"]:
            try: os.remove(old["path"])
            except OSError: pass
        return ref

    def _tl_inputs(self, ask=True):
        """(text, sid) for the current settings, or None. Same checks as
        Preview; on the main thread only."""
        text = self.text_entry.get("1.0", tk.END).strip()
        if not text:
            if ask: messagebox.showerror("Error", "Please enter some text first.")
            return None
        key = self._engine_key()
        sid = None
        if key == "vctk":
            sid = self.get_selected_speaker_id()
            if not sid:
                if ask: messagebox.showerror("Error", "Please select a valid voice.")
                return None
        elif key == "kokoro":
            sid = self._kokoro_voice_arg()
            if not sid:
                if ask: messagebox.showerror("Kokoro", "Kokoro isn't installed (or no voice "
                                             "is selected). Download it in Models & Setup.")
                return None
        elif ask and not self._ensure_engine_tos("xtts"):
            return None
        return text, sid

    def _tl_current(self):
        """(ref | None, status text) for the editor, matching the TTS tab."""
        ref = getattr(self, "_tl_ref", None)
        if not ref:
            return None, "No timeline yet"
        inp = self._tl_inputs(ask=False)
        if inp and ref["key"] == (self._tts_snapshot(inp[1]), inp[0]) \
                and os.path.exists(ref["path"]):
            return ref, (f"Timeline: {len(ref['sentences'])} sentences, "
                         f"{ref['sentences'][-1][1]:.1f} s")
        return None, "Text/voice changed - regenerate"

    def _tl_generate(self, done):
        inp = self._tl_inputs()
        if not inp:
            done()          # lets the editor reset its status text
            return
        text, sid = inp
        snap = self._tts_snapshot(sid)
        self._start_loading("Generating timeline (one sentence at a time)...")
        self._set_tts_status("Generating timeline...", YELLOW)

        def work():
            try:
                def prog(n, total):
                    self.root.after(0, lambda: self._set_tts_status(
                        f"Generating timeline: sentence {n}/{total}...", YELLOW))
                self._get_timed_ref(text, snap, prog)
                self.root.after(0, self._stop_loading)
                self.root.after(0, lambda: self._set_tts_status("Timeline ready", GREEN))
                self.root.after(0, done)
            except Exception as e:
                print(f"[AVS] Timeline failed: {e}")
                traceback.print_exc()
                self.root.after(0, self._stop_loading)
                self.root.after(0, lambda err=str(e): messagebox.showerror("Timeline Error", err))
                self.root.after(0, lambda: self._set_tts_status("Error", RED))
                self.root.after(0, done)
        threading.Thread(target=work, daemon=True).start()

    def _tl_play(self):
        ref, _t = self._tl_current()
        if not ref:
            messagebox.showinfo("Timeline", "Generate the timeline first.")
            return
        pygame.mixer.music.load(ref["path"]); pygame.mixer.music.play()
        self._set_tts_status("Playing original (no effects)", GREEN)

    def preview_voice(self):
        if getattr(self, "_preview_busy", False):
            # one preview at a time: extra clicks while it is still being
            # generated would otherwise queue up and play one after another
            self._set_tts_status("Still generating - wait for it, or press Stop", YELLOW)
            return
        text = self._get_text()
        if not text: return
        sid = None
        key = self._engine_key()
        if key == "vctk":
            sid = self.get_selected_speaker_id()
            if not sid: messagebox.showerror("Error", "Please select a valid voice."); return
        elif key == "kokoro":
            sid = self._kokoro_voice_arg()
            if not sid:
                messagebox.showerror("Kokoro", "Kokoro isn't installed (or no voice is "
                                     "selected). Download it in Models & Setup."); return
        else:
            # XTTS may need a first-time download, which requires CPML
            # license agreement. Resolve that here on the main thread -
            # Coqui's own code would otherwise hang on input() from
            # inside the background preview thread below.
            if not self._ensure_engine_tos("xtts"):
                return
        self._start_loading("Loading model and generating speech...")
        self._set_tts_status(self._long_text_note(text, "Generating preview..."), YELLOW)
        self._sel_capture()
        self._preview_busy = True
        self._preview_gen = getattr(self, "_preview_gen", 0) + 1
        self._settings_schedule()
        threading.Thread(target=self._do_preview,
                         args=(text, sid, self._preview_gen, self._speech_job("preview")),
                         daemon=True).start()

    def _log_tts_job(self, text, sid, label):
        """Print what's actually happening to the terminal - engine,
        voice, language, text length - and return a start time so the
        caller can log how long synthesis actually took. Console was
        otherwise silent about this (only exceptions got logged),
        which made it look like nothing was happening during the
        several-seconds-to-minutes a CPU synth can take."""
        if self._is_xtts():
            clone = getattr(self, "xtts_clone_path", None)
            voice = f"cloned from {os.path.basename(clone)}" if clone else self.xtts_speaker_var.get()
            print(f"[AVS] {label}: engine=XTTS-v2 voice={voice} "
                  f"lang={self.xtts_lang_var.get()} chars={len(text)}")
        elif self._engine_key() == "kokoro":
            print(f"[AVS] {label}: engine=Kokoro voice={sid} chars={len(text)}")
        else:
            print(f"[AVS] {label}: engine=VCTK voice={sid} chars={len(text)}")
        return time.time()

    def _do_preview(self, text, sid, gen, cancel):
        try:
            self._do_preview_inner(text, sid, gen, cancel)
        except _Cancelled:
            print("[AVS] Preview cancelled")
        finally:
            self._speech_jobs.pop(cancel, None)
            self._preview_busy = False

    def _do_preview_inner(self, text, sid, gen, cancel):
        t0 = self._log_tts_job(text, sid, "Preview")
        try:
            tmp = types.SimpleNamespace(name=tempfiles.new_wav())
            self.preview_temp = tmp.name
            fx = self._render_speech(text, sid, tmp.name, cancel)
            print(f"[AVS] Preview ready in {time.time()-t0:.1f}s -> {tmp.name}")
            if gen is not None and gen != getattr(self, "_preview_gen", gen):
                print("[AVS] Preview was stopped while generating - not playing it")
                return
            pygame.mixer.music.load(tmp.name); pygame.mixer.music.play()
            self.root.after(0, self._stop_loading)
            _col = YELLOW if "FAILED" in fx else GREEN
            self.root.after(0, lambda: self._set_tts_status(
                f"Playing preview - {fx}", _col))
        except _Cancelled:
            raise
        except Exception as e:
            print(f"[AVS] Preview failed: {e}")
            traceback.print_exc()
            if e.__cause__ is not None:
                print("[AVS] Underlying cause:")
                traceback.print_exception(type(e.__cause__), e.__cause__, e.__cause__.__traceback__)
            self.root.after(0, self._stop_loading)
            self.root.after(0, lambda err=str(e): messagebox.showerror("Preview Error", err))
            self.root.after(0, lambda: self._set_tts_status("Error", RED))

    def stop_preview(self):
        # bumping the counter makes a preview that is still being generated
        # discard its audio instead of playing it when it finishes
        self._preview_gen = getattr(self, "_preview_gen", 0) + 1
        playing = pygame.mixer.music.get_busy()
        previewing = getattr(self, "_preview_busy", False)
        pygame.mixer.music.stop()
        # A Save carries on when Stop was meant for the preview; with no preview
        # playing or being made, Stop cancels the Save.
        jobs = getattr(self, "_speech_jobs", {})
        for cancel, kind in list(jobs.items()):
            if kind == "preview" or not (playing or previewing):
                cancel.set()
        if any(not c.is_set() for c in list(jobs)):
            self._set_tts_status("Preview stopped - still saving (Stop again cancels)", FG_DIM)
            return
        self._stop_loading()
        self._set_tts_status("Stopped" + (" (finishing the current part...)"
                             if previewing else ""), FG_DIM)

    def generate_voice(self):
        text = self._get_text()
        if not text: return
        sid = None
        key = self._engine_key()
        if key == "vctk":
            sid = self.get_selected_speaker_id()
            if not sid: messagebox.showerror("Error", "Please select a valid voice."); return
        elif key == "kokoro":
            sid = self._kokoro_voice_arg()
            if not sid:
                messagebox.showerror("Kokoro", "Kokoro isn't installed (or no voice is "
                                     "selected). Download it in Models & Setup."); return
        else:
            if not self._ensure_engine_tos("xtts"):
                return
        out = self.get_next_filename()
        if not out: return
        self._sel_capture()
        self._start_loading("Generating and saving audio...")
        self._set_tts_status(self._long_text_note(text, "Saving audio..."), YELLOW)
        threading.Thread(target=self._do_save, args=(text, sid, out, self._speech_job("save")),
                         daemon=True).start()

    def _do_save(self, text, sid, out, cancel):
        t0 = self._log_tts_job(text, sid, "Save")
        try:
            fx = self._render_speech(text, sid, out, cancel)
            print(f"[AVS] Saved in {time.time()-t0:.1f}s -> {out}")
            self.root.after(0, self._stop_loading)
            self.root.after(0, lambda: messagebox.showinfo("Saved!", f"Audio saved to:\n{out}\n\nEffects: {fx}"))
            _col = YELLOW if "FAILED" in fx else GREEN
            self.root.after(0, lambda: self._set_tts_status(f"Saved! - {fx}", _col))
        except _Cancelled:
            try: os.remove(out)                 # half a file is no use
            except OSError: pass
            print("[AVS] Save cancelled")
        except Exception as e:
            try:
                if os.path.getsize(out) == 0:       # drop the empty placeholder get_next_filename() reserved
                    os.remove(out)
            except OSError:
                pass
            print(f"[AVS] Save failed: {e}")
            traceback.print_exc()
            if e.__cause__ is not None:
                print("[AVS] Underlying cause:")
                traceback.print_exception(type(e.__cause__), e.__cause__, e.__cause__.__traceback__)
            self.root.after(0, self._stop_loading)
            self.root.after(0, lambda err=str(e): messagebox.showerror("TTS Error", err))
            self.root.after(0, lambda: self._set_tts_status("Error", RED))
        finally:
            self._speech_jobs.pop(cancel, None)

    def _open_curve_editor(self):
        from curve_editor import open_editor
        colors = {"bg": BG, "card": CARD, "fg": FG, "dim": FG_DIM,
                  "border": BORDER, "accent": CYAN, "surface": SURFACE}
        hooks = {"get_ref": self._tl_current,
                 "generate": self._tl_generate,
                 "play": self._tl_play,
                 "preview": self.preview_voice}
        open_editor(self.root, self._curves, self.tts_curves_on, colors, hooks=hooks)
