"""The Soundboard panel: buttons that play a phrase or a sound file, to your
speakers and / or into the virtual microphone."""
import os
import shutil
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import pygame

import soundboard
import voice_presets
from appconfig import TTS_ENGINES
from languages import LANG_XTTS, SPEAKER_MAP, XTTS_SUPPORTED
from prefs import _prefs_load, _prefs_path, _prefs_set
from theme import BG, BORDER, CARD, CYAN, FG, FG_DIM, GREEN, RED, SURFACE, YELLOW
from virtual_mic import _vmic_available

_COLUMNS = 4
_MENU_CLICKS = ["<Button-3>", "<Control-Button-1>"] + (
    ["<Button-2>"] if sys.platform == "darwin" else [])      # macOS: right-click is button 2


class SoundboardMixin:
    def _build_soundboard_frame(self):
        page = self._page("soundboard", "Soundboard",
                          "Buttons that speak a phrase or play your own sound file. "
                          "Right-click one to change or remove it.")
        self._sb_path = os.path.join(os.path.dirname(_prefs_path()), "soundboard.json")
        self._sb_pads = soundboard.load(self._sb_path)
        self._sb_cache = None              # made on first use
        self._sb_playing = []              # pygame Sounds and player processes
        self._sb_gen = 0                   # Stop bumps it: sounds still being made are dropped
        self._sb_lock = threading.Lock()   # one sound is made at a time
        self._sb_watching = False

        f = self._card(page)
        self._sb_grid = tk.Frame(f, bg=CARD); self._sb_grid.pack(fill="x")
        for c in range(_COLUMNS):
            self._sb_grid.columnconfigure(c, weight=1, uniform="pads")
        br = tk.Frame(f, bg=CARD); br.pack(fill="x", pady=(10,0))
        self._btn(br, "Add button", lambda: self._sb_edit(None),
                  color=SURFACE).pack(side="left", padx=(0,8))
        self._btn(br, "Stop all", self._sb_stop, color=RED, fg=BG,
                  bold=True).pack(side="left")
        self._sb_status = self._label(br, "Ready", fg=FG_DIM, justify="left", wraplength=360)
        self._sb_status.pack(side="left", padx=14)

        saved = _prefs_load().get("sb_outputs")
        saved = saved if isinstance(saved, dict) else {}
        o = self._card(page, "Where the sounds go")
        self.sb_vmic = tk.BooleanVar(value=bool(saved.get("vmic", True)) and _vmic_available())
        vm = ttk.Checkbutton(o, text="Virtual microphone, so people in a call hear them",
                             variable=self.sb_vmic, command=self._sb_save_outputs)
        vm.pack(anchor="w")
        if not _vmic_available():
            vm.state(["disabled"])
        self.sb_speakers = tk.BooleanVar(value=bool(saved.get("speakers", True)))
        ttk.Checkbutton(o, text="My speakers or headphones", variable=self.sb_speakers,
                        command=self._sb_save_outputs).pack(anchor="w")
        self._label(o, "To talk and play sounds in the same call, run the Voice Changer in "
                       "Pitch only mode and choose Audiovane_Mic in the call app.",
                    fg=FG_DIM, font=("Segoe UI",8), justify="left",
                    wraplength=580).pack(anchor="w", pady=(6,0))
        self._sb_draw()

    def _sb_save_outputs(self):
        _prefs_set("sb_outputs", {"vmic": bool(self.sb_vmic.get()),
                                  "speakers": bool(self.sb_speakers.get())})

    def _sb_say(self, text, color=FG_DIM):
        self._sb_status.config(text=text, fg=color)

    # ── the buttons ───────────────────────────────────────────────────────
    def _sb_draw(self):
        for w in self._sb_grid.winfo_children():
            w.destroy()
        for i, pad in enumerate(self._sb_pads):
            b = self._btn(self._sb_grid, pad["name"] or "(no name)",
                          lambda p=pad: self._sb_play(p), color=SURFACE, pady=12)
            b.grid(row=i // _COLUMNS, column=i % _COLUMNS, sticky="ew", padx=3, pady=3)
            for seq in _MENU_CLICKS:
                b.bind(seq, lambda e, n=i: self._sb_menu(e, n))

    def _sb_menu(self, event, index):
        m = tk.Menu(self.root, tearoff=0, bg=SURFACE, fg=FG, activebackground=BORDER,
                    activeforeground=CYAN)
        m.add_command(label="Change...", command=lambda: self._sb_edit(index))
        m.add_command(label="Move left", command=lambda: self._sb_move(index, -1),
                      state="normal" if index > 0 else "disabled")
        m.add_command(label="Move right", command=lambda: self._sb_move(index, 1),
                      state="normal" if index + 1 < len(self._sb_pads) else "disabled")
        m.add_separator()
        m.add_command(label="Remove", command=lambda: self._sb_remove(index))
        try:
            m.tk_popup(event.x_root, event.y_root)
        finally:
            m.grab_release()
        return "break"

    def _sb_store(self):
        try:
            soundboard.save(self._sb_path, self._sb_pads)
        except Exception as e:
            messagebox.showerror("Soundboard", f"Could not save the soundboard: {e}")
        self._sb_draw()
        self._bind_wheel(self._sb_grid)         # the new buttons scroll too

    def _sb_move(self, index, step):
        p = self._sb_pads
        p[index], p[index + step] = p[index + step], p[index]
        self._sb_store()

    def _sb_remove(self, index):
        if messagebox.askyesno("Soundboard", f"Remove the button '{self._sb_pads[index]['name']}'?"):
            del self._sb_pads[index]
            self._sb_store()

    # ── playing ───────────────────────────────────────────────────────────
    def _sb_ready(self, pad):
        """Main-thread checks before a phrase is spoken: model there, license agreed."""
        if pad["type"] != soundboard.SPEECH:
            return True
        key = pad["engine"] if pad["engine"] in TTS_ENGINES else "kokoro"
        try:
            if not TTS_ENGINES[key].is_installed():
                messagebox.showerror("Soundboard", f"{TTS_ENGINES[key].display_name} isn't "
                                     "installed. Download it first in Models & Setup.")
                return False
        except Exception:
            pass
        return key != "xtts" or self._ensure_engine_tos("xtts")

    def _sb_synth_function(self):
        """A synth(engine, voice, text, path) for worker threads, with the
        Text-to-Speech tab's XTTS language read now, on the main thread."""
        lang = "en"
        if hasattr(self, "xtts_lang_var"):
            lang = LANG_XTTS.get(self.xtts_lang_var.get(), "en")
        lang = lang if lang in XTTS_SUPPORTED else "en"

        def synth(engine, voice, text, out):
            key = engine if engine in TTS_ENGINES else "kokoro"
            if key == "xtts":
                TTS_ENGINES[key].synthesize(text, voice, out, lang)
            else:
                TTS_ENGINES[key].synthesize(text, voice, out)
        return synth

    def _sb_play(self, pad, speakers_only=False):
        speakers = speakers_only or bool(self.sb_speakers.get())
        vmic = not speakers_only and bool(self.sb_vmic.get()) and _vmic_available()
        if not speakers and not vmic:
            messagebox.showerror("Soundboard", "Turn on the speakers or the virtual "
                                 "microphone - otherwise the sound goes nowhere.")
            return
        if not self._sb_ready(pad):
            return
        if vmic:
            ok, msg = self._vmic_create()
            if not ok:
                messagebox.showerror("Virtual microphone", msg)
                return
        if not self._sb_cache:
            self._sb_cache = tempfile.mkdtemp(prefix="avs_sb_")
        pad, gen, synth = dict(pad), self._sb_gen, self._sb_synth_function()
        cache = self._sb_cache
        self._sb_say(f"Making '{pad['name']}'...", YELLOW)

        def work():
            try:
                with self._sb_lock:
                    if gen != self._sb_gen:
                        return
                    path = soundboard.render(pad, cache, synth)
                self.root.after(0, lambda: self._sb_output(path, vmic, speakers, pad["name"], gen))
            except Exception as e:
                print(f"[AVS] soundboard: {e!r}", flush=True)
                self.root.after(0, lambda err=str(e): self._sb_say(f"Error: {err[:80]}", RED))

        threading.Thread(target=work, daemon=True).start()

    def _sb_output(self, path, vmic, speakers, name, gen):
        if gen != self._sb_gen:
            return
        try:
            if speakers:
                sound = pygame.mixer.Sound(path)
                sound.play()
                self._sb_playing.append(sound)
            if vmic:
                self._sb_playing.append(self._vmic_play(path))
        except Exception as e:
            print(f"[AVS] soundboard playback failed: {e!r}", flush=True)
            self._sb_say(f"Error: {str(e)[:80]}", RED)
            return
        self._sb_say(f"Playing '{name}'", GREEN)
        if not self._sb_watching:
            self._sb_watching = True
            self.root.after(200, self._sb_watch)

    def _sb_watch(self):
        """Forget finished sounds (this also reaps finished player processes)."""
        self._sb_playing = [
            p for p in self._sb_playing
            if (p.get_num_channels() > 0 if isinstance(p, pygame.mixer.Sound) else p.poll() is None)]
        if self._sb_playing:
            self.root.after(200, self._sb_watch)
            return
        self._sb_watching = False
        if self._sb_status.cget("text").startswith("Playing"):
            self._sb_say("Ready")

    def _sb_stop(self):
        self._sb_gen += 1
        for p in self._sb_playing:
            try:
                if isinstance(p, pygame.mixer.Sound):
                    p.stop()
                else:
                    p.terminate()
            except Exception:
                pass
        self._sb_say("Stopped")

    def _sb_close(self):
        """On exit: silence everything and delete the made sounds."""
        self._sb_stop()
        if self._sb_cache:
            shutil.rmtree(self._sb_cache, ignore_errors=True)

    # ── the editor ────────────────────────────────────────────────────────
    def _sb_voices(self, engine):
        """{label: voice id} for one engine."""
        if engine == "vctk":
            return {f"{n} ({SPEAKER_MAP[n][0]})": SPEAKER_MAP[n][0] for n in sorted(SPEAKER_MAP)}
        if engine == "xtts":
            from engines.coqui_xtts import PRESET_SPEAKERS
            return {n: n for n in PRESET_SPEAKERS}
        self._refresh_kokoro_voices()
        return dict(self._kokoro_map)

    def _sb_edit(self, index):
        """The window that adds a button (index None) or changes one."""
        pad = soundboard.new_pad(**(self._sb_pads[index] if index is not None else
                                    {"name": "New sound", "voice": "af_heart"}))
        win = tk.Toplevel(self.root, bg=CARD)
        win.title("Add button" if index is None else "Change button")
        win.transient(self.root)
        win.resizable(False, False)

        def row():
            r = tk.Frame(win, bg=CARD); r.pack(fill="x", padx=10, pady=3)
            return r

        def entry(parent, var, width=36):
            e = tk.Entry(parent, textvariable=var, width=width, bg=SURFACE, fg=FG,
                         insertbackground=FG, relief="flat", font=("Segoe UI", 9))
            e.pack(side="left", padx=6)
            return e

        r = row(); self._label(r, "Name:", width=11, anchor="w").pack(side="left")
        name = tk.StringVar(value=pad["name"]); entry(r, name)

        kind = tk.StringVar(value=pad["type"])
        r = row()
        for text, value in (("Speak a phrase", soundboard.SPEECH),
                            ("Play my own sound file", soundboard.FILE)):
            tk.Radiobutton(r, text=text, value=value, variable=kind, bg=CARD, fg=FG,
                           selectcolor=SURFACE, activebackground=CARD, activeforeground=FG,
                           highlightthickness=0, command=lambda: show_kind()
                           ).pack(side="left", padx=(0, 10))

        source = tk.Frame(win, bg=CARD); source.pack(fill="x")

        speech = tk.Frame(source, bg=CARD)
        r = tk.Frame(speech, bg=CARD); r.pack(fill="x", padx=10, pady=3)
        self._label(r, "Says:", width=11, anchor="w").pack(side="left", anchor="n")
        text = tk.Text(r, width=46, height=3, wrap="word", bg=SURFACE, fg=FG,
                       insertbackground=FG, relief="flat", font=("Segoe UI", 9))
        text.pack(side="left", padx=6)
        text.insert("1.0", pad["text"])
        r = tk.Frame(speech, bg=CARD); r.pack(fill="x", padx=10, pady=3)
        self._label(r, "Engine:", width=11, anchor="w").pack(side="left")
        labels = {v: k for k, v in soundboard.ENGINES.items()}
        engine = tk.StringVar(value=labels.get(pad["engine"], "Kokoro"))
        eng_box = ttk.Combobox(r, textvariable=engine, state="readonly", width=10,
                               values=list(soundboard.ENGINES))
        eng_box.pack(side="left", padx=6)
        self._label(r, "Voice:").pack(side="left")
        voice = tk.StringVar()
        voices = {}
        voice_box = ttk.Combobox(r, textvariable=voice, state="readonly", width=34)
        voice_box.pack(side="left", padx=6)
        self._btn(r, "\u25b6", lambda: self._sample_voice(
            soundboard.ENGINES[engine.get()], voices.get(voice.get()), self._sb_say),
            color=SURFACE, fg=CYAN, padx=8, pady=0).pack(side="left")

        def fill_voices(wanted=None):
            voices.clear()
            voices.update(self._sb_voices(soundboard.ENGINES[engine.get()]))
            voice_box.config(values=list(voices))
            match = next((k for k, v in voices.items() if v == wanted), None)
            voice.set(match or next(iter(voices), ""))

        fill_voices(pad["voice"])
        eng_box.bind("<<ComboboxSelected>>", lambda _e: fill_voices())

        file_row = tk.Frame(source, bg=CARD)
        r = tk.Frame(file_row, bg=CARD); r.pack(fill="x", padx=10, pady=3)
        self._label(r, "File:", width=11, anchor="w").pack(side="left")
        path = tk.StringVar(value=pad["path"]); entry(r, path, width=40)

        def browse():
            got = filedialog.askopenfilename(
                parent=win, title="Sound for this button",
                filetypes=[("Sound files", "*.wav *.mp3 *.ogg *.flac"), ("All files", "*.*")])
            if got:
                path.set(got)
                if name.get().strip() in ("", "New sound"):
                    name.set(os.path.splitext(os.path.basename(got))[0][:30])

        self._btn(r, "Browse", browse, color=SURFACE, padx=8, pady=2).pack(side="left")

        def show_kind():
            speech.pack_forget(); file_row.pack_forget()
            (speech if kind.get() == soundboard.SPEECH else file_row).pack(fill="x")

        show_kind()

        r = row(); self._label(r, "Voice preset:", width=11, anchor="w").pack(side="left")
        preset = tk.StringVar(value=pad["preset"])
        preset_box = ttk.Combobox(r, textvariable=preset, state="readonly", width=24,
                                  values=voice_presets.PRESET_NAMES)
        preset_box.pack(side="left", padx=6)

        pitch = tk.DoubleVar(value=pad["pitch"])
        speed = tk.DoubleVar(value=pad["speed"])
        bass = tk.DoubleVar(value=pad["bass"])
        echo = tk.DoubleVar(value=pad["echo"])
        echo_ms = tk.DoubleVar(value=pad["echo_ms"])
        for label, var, lo, hi, scale, fmt, unit in (
                ("Pitch:", pitch, -12.0, 12.0, 1.0, "{:+.1f}", " st"),
                ("Speed:", speed, 0.5, 2.0, 100.0, "{:.0f}", "%"),
                ("Bass:", bass, -12.0, 12.0, 1.0, "{:+.0f}", " dB"),
                ("Echo:", echo, 0.0, 1.0, 100.0, "{:.0f}", "%"),
                ("Echo gap:", echo_ms, 40.0, 600.0, 1.0, "{:.0f}", " ms")):
            r = row(); self._label(r, label, width=11, anchor="w").pack(side="left")
            ttk.Scale(r, from_=lo, to=hi, orient="horizontal", variable=var,
                      length=200).pack(side="left", padx=6)
            self._value_entry(r, var, lo, hi, scale, fmt, unit)
        preset_box.bind("<<ComboboxSelected>>",
                        lambda _e: pitch.set(voice_presets.preset_pitch(preset.get())))

        def collect():
            return soundboard.new_pad(
                name=name.get().strip()[:30], type=kind.get(),
                text=text.get("1.0", "end").strip(),
                engine=soundboard.ENGINES[engine.get()], voice=voices.get(voice.get(), ""),
                path=path.get().strip(), preset=preset.get(),
                pitch=round(pitch.get(), 1), speed=round(speed.get(), 2),
                bass=float(round(bass.get())),
                echo=round(echo.get(), 2), echo_ms=float(round(echo_ms.get())))

        def save():
            new = collect()
            if not new["name"]:
                messagebox.showerror("Soundboard", "Give the button a name.", parent=win)
                return
            if new["type"] == soundboard.SPEECH and not (new["text"] and new["voice"]):
                messagebox.showerror("Soundboard", "Type what it should say and pick a voice "
                                     "(a missing voice list means the engine isn't "
                                     "installed).", parent=win)
                return
            if new["type"] == soundboard.FILE and not os.path.isfile(new["path"]):
                messagebox.showerror("Soundboard", "Pick a sound file.", parent=win)
                return
            if index is None:
                self._sb_pads.append(new)
            else:
                self._sb_pads[index] = new
            win.destroy()
            self._sb_store()

        r = tk.Frame(win, bg=CARD); r.pack(pady=8)
        self._btn(r, "Try (speakers only)", lambda: self._sb_play(collect(), speakers_only=True),
                  color=SURFACE).pack(side="left", padx=5)
        self._btn(r, "Save", save, color=GREEN, fg=BG, bold=True).pack(side="left", padx=5)
        self._btn(r, "Cancel", win.destroy, color=SURFACE).pack(side="left", padx=5)
        win.bind("<Escape>", lambda _e: win.destroy())
        try:
            win.wait_visibility(); win.grab_set()
        except tk.TclError:
            pass
        return win
