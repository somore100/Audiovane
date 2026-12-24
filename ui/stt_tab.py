"""The Speech-to-Text tab: live microphone, file transcription, recording and the mini mode."""
import json
import os
import random
import threading
import time
import tkinter as tk
import traceback
from tkinter import filedialog, messagebox, ttk

import speech_recognition as sr

import appconfig
import dialogs
import subtitles
from appconfig import VOSK_MODEL_DIR, WHISPER_MODEL_DIR
from languages import LANG_DISPLAY, LANG_VOSK, LANG_WHISPER
from mic_input import _ListenStopped, _MIC_LEVEL, _StoppableStream
from prefs import _default_rec_folder, _prefs_load, _prefs_set
from speech_models import (VOSK_AVAILABLE, WHISPER_AVAILABLE, get_vosk_model,
                           get_whisper_model)
from theme import BG, BLUE, CARD, CYAN, FG, FG_DIM, GREEN, PURPLE, RED, SURFACE, YELLOW


class STTTabMixin:
    def _build_stt_frame(self):
        f = self._lf("Speech-to-Text")
        brow = tk.Frame(f, bg=CARD); brow.pack(fill="x", padx=2, pady=(0,6))
        w_col = GREEN if WHISPER_AVAILABLE else FG_DIM
        v_col = GREEN if VOSK_AVAILABLE   else FG_DIM
        tk.Label(brow, text="Whisper" if WHISPER_AVAILABLE else "Whisper (not installed)",
                 bg=CARD, fg=w_col, font=("Segoe UI",8,"bold")).pack(side="left")
        self._label(brow, "   |   ", fg=FG_DIM, font=("Segoe UI",8)).pack(side="left")
        tk.Label(brow, text="Vosk" if VOSK_AVAILABLE else "Vosk (not installed)",
                 bg=CARD, fg=v_col, font=("Segoe UI",8,"bold")).pack(side="left")
        self._label(brow, "   All offline", fg=FG_DIM, font=("Segoe UI",8)).pack(side="left")

        eng_row = tk.Frame(f, bg=CARD); eng_row.pack(fill="x", padx=2, pady=(0,4))
        self._label(eng_row, "STT Engine:").pack(side="left")
        available = []
        if WHISPER_AVAILABLE: available.append("Whisper (recommended)")
        if VOSK_AVAILABLE:    available.append("Vosk (lightweight)")
        if not available:     available = ["None installed"]
        self.stt_engine = tk.StringVar(value=available[0])
        ttk.Combobox(eng_row, textvariable=self.stt_engine, state="readonly",
                     values=available, width=24, font=("Segoe UI",9)
                     ).pack(side="left", padx=(4,10))
        self._label(eng_row, "Spoken language:").pack(side="left")
        self.stt_lang_var = tk.StringVar(value=LANG_DISPLAY[0])
        self._searchable_combo(eng_row, self.stt_lang_var, LANG_DISPLAY,
                               width=16, side="left", padx=4)

        mic_row = tk.Frame(f, bg=CARD); mic_row.pack(fill="x", padx=2, pady=(2,0))
        self._label(mic_row, "Mic:").pack(side="left")
        self.recognizer   = sr.Recognizer()
        self._refresh_mic_list(initial=True)
        self.mic_combo = self._searchable_combo(
            mic_row, self.selected_mic, self.mics_display, width=36,
            side="left", padx=6)
        self._btn(mic_row, "Autodetect", self._autodetect_mic,
                  color=SURFACE, padx=8).pack(side="left")
        self.always_on_top = tk.BooleanVar(value=False)
        ttk.Checkbutton(mic_row, text="On Top", variable=self.always_on_top,
                        command=self.toggle_top).pack(side="right", padx=4)

        self._stt_note = self._label(
            f, appconfig.MIC_NOTE,
            fg=YELLOW, font=("Segoe UI",8))
        self._stt_note.pack(anchor="w", padx=2, pady=(2,2))

        # Optional: keep the microphone audio as a WAV file (off by default; stays on this computer)
        rec_row = tk.Frame(f, bg=CARD); rec_row.pack(fill="x", padx=2, pady=(0,2))
        _rp = _prefs_load()
        self.rec_save_var = tk.BooleanVar(value=bool(_rp.get("rec_save", False)))
        self.rec_folder_var = tk.StringVar(value=str(_rp.get("rec_folder") or _default_rec_folder()))
        ttk.Checkbutton(rec_row, text="Save recording", variable=self.rec_save_var).pack(side="left")
        tk.Entry(rec_row, textvariable=self.rec_folder_var, bg=SURFACE, fg=FG,
                 insertbackground=BLUE, relief="flat", font=("Segoe UI",9),
                 width=34).pack(side="left", padx=6)
        self._btn(rec_row, "Browse", self._rec_browse, color=SURFACE, padx=8).pack(side="left")
        self._btn(rec_row, "Open folder", lambda: self._open_folder_ui(self.rec_folder_var.get()),
                  color=SURFACE, padx=8).pack(side="left", padx=(4, 0))
        self.rec_save_var.trace_add("write", lambda *_: _prefs_set("rec_save", bool(self.rec_save_var.get())))
        self.rec_folder_var.trace_add("write", lambda *_: _prefs_set("rec_folder", self.rec_folder_var.get().strip()))
        self._label(f, "Keeps your speech as a WAV file (one per Start, silence cut out). Off by "
                       "default; files stay on this computer.",
                    fg=FG_DIM, font=("Segoe UI",8)).pack(anchor="w", padx=2, pady=(0,2))

        st = tk.Frame(f, bg=CARD); st.pack(fill="x", padx=2, pady=(2,0))
        self.stt_dot      = tk.Label(st, text="●", bg=CARD, fg=FG_DIM, font=("Segoe UI",13))
        self.stt_dot.pack(side="left")
        self.status_label = self._label(st, "Press Start to begin", fg=FG_DIM)
        self.status_label.pack(side="left", padx=(3,0))
        self.live_word_var = tk.StringVar(value="")
        tk.Label(st, textvariable=self.live_word_var, bg=CARD, fg=CYAN,
                 font=("Segoe UI",9,"italic")).pack(side="left", padx=(8,0))

        self.transcript  = self._textarea(f, height=10)
        self.eq_canvas   = tk.Canvas(f, width=230, height=54, bg=CARD, highlightthickness=0)
        self.eq_bars     = []; self.eq_animating = False
        self._stt_btn_frame = tk.Frame(f, bg=CARD); self._stt_btn_frame.pack(pady=(2,4))

        util = tk.Frame(f, bg=CARD); util.pack(pady=(0,6))
        self._btn(util, "Copy",  self.copy_transcript,  color=BLUE,  fg=BG, bold=True).pack(side="left", padx=4)
        self._btn(util, "Clear", self.clear_transcript, color=SURFACE).pack(side="left", padx=4)
        self._btn(util, "Transcribe File...", self._stt_transcribe_file,
                  color=SURFACE).pack(side="left", padx=4)
        self.mini_btn = self._btn(util, "Mini",  self.minimized_mode,   color=SURFACE)
        self.mini_btn.pack(side="left", padx=4)
        self._stt_set_state("idle")

    def _stt_transcribe_file(self):
        """Transcribe an audio/video file straight to text in the
        transcript box, using whichever STT engine/language is
        currently selected above - same models as live mic STT, just
        fed a file instead of the microphone. Reuses subtitles.py's
        ffmpeg extraction (already proven via the Captions feature)
        rather than duplicating it."""
        if self.stt_engine.get() == "None installed":
            messagebox.showerror("No STT Engine",
                "No speech recognition engine installed.\n\npip install openai-whisper\npip install vosk")
            return
        if not subtitles.ffmpeg_path():
            messagebox.showerror("ffmpeg Missing",
                "Transcribing a file needs ffmpeg on your system PATH to "
                "extract its audio - same requirement as Captions.")
            return
        path = filedialog.askopenfilename(
            title="Choose an audio or video file to transcribe",
            filetypes=[("Audio/Video", "*.mp4 *.mkv *.mov *.avi *.webm "
                                        "*.wav *.mp3 *.m4a *.flac *.ogg"),
                       ("All files", "*.*")])
        if not path:
            return
        self._set_stt_status("Extracting audio...", YELLOW)
        threading.Thread(target=self._do_transcribe_file, args=(path,), daemon=True).start()

    def _do_transcribe_file(self, path):
        try:
            engine    = self.stt_engine.get()
            lang_disp = self.stt_lang_var.get()
            print(f"[AVS] File transcription: engine={engine} lang={lang_disp} file={os.path.basename(path)}")
            t0 = time.time()

            def on_stage(_stage):
                self.root.after(0, lambda: self._set_stt_status(
                    "Transcribing... this can take a while for longer files", YELLOW))

            if engine.startswith("Whisper"):
                text = subtitles.transcribe_file(
                    path, whisper_model=get_whisper_model,
                    language=LANG_WHISPER[lang_disp], on_stage=on_stage)
            else:
                vlang = LANG_VOSK[lang_disp]
                text = subtitles.transcribe_file(
                    path, vosk_model=lambda: get_vosk_model(vlang), on_stage=on_stage)

            print(f"[AVS] File transcription done in {time.time()-t0:.1f}s, {len(text)} chars")
            if text:
                self.root.after(0, lambda: self.transcript.insert(tk.END, text + " "))
                self.root.after(0, lambda: self.transcript.see(tk.END))
                self.root.after(0, lambda: self._set_stt_status("Transcription added", GREEN))
            else:
                self.root.after(0, lambda: self._set_stt_status("No speech detected", YELLOW))
        except Exception as e:
            print(f"[AVS] File transcription failed: {e}")
            traceback.print_exc()
            self.root.after(0, lambda err=str(e): messagebox.showerror("Transcription Error", err))
            self.root.after(0, lambda: self._set_stt_status("Error", RED))

    def _stt_set_state(self, state):
        for w in self._stt_btn_frame.winfo_children(): w.destroy()
        if state == "idle":
            self._btn(self._stt_btn_frame, "Start",
                      self._stt_start, color=GREEN, fg=BG, bold=True).pack(side="left", padx=5)
        elif state == "listening":
            self._btn(self._stt_btn_frame, "Stop",
                      self._stt_stop, color=RED, fg=BG, bold=True).pack(side="left", padx=5)
        elif state == "stopped":
            self._btn(self._stt_btn_frame, "Continue",
                      self._stt_continue, color=GREEN, fg=BG, bold=True).pack(side="left", padx=5)
            self._btn(self._stt_btn_frame, "Overwrite",
                      self._stt_overwrite, color=YELLOW, fg=BG, bold=True).pack(side="left", padx=5)

    def _stt_start(self):
        if not self._ensure_mic_access():
            return
        if self.stt_engine.get() == "None installed":
            messagebox.showerror("No STT Engine",
                "No speech recognition engine installed.\n\npip install openai-whisper\npip install vosk")
            return
        self.is_listening = True
        self._stt_set_state("listening")
        self._set_stt_status("Listening...", GREEN)
        threading.Thread(target=self._listen_loop, daemon=True).start()
        self.start_equalizer()

    def _stt_stop(self):
        self.is_listening = False; self.stop_equalizer()
        self._set_stt_status("Stopped", FG_DIM)
        self.live_word_var.set(""); self._stt_set_state("stopped")

    def _stt_continue(self):
        self.is_listening = True; self._stt_set_state("listening")
        self._set_stt_status("Listening...", GREEN)
        threading.Thread(target=self._listen_loop, daemon=True).start()
        self.start_equalizer()

    def _stt_overwrite(self):
        self.clear_transcript()
        self.is_listening = True; self._stt_set_state("listening")
        self._set_stt_status("Listening...", GREEN)
        threading.Thread(target=self._listen_loop, daemon=True).start()
        self.start_equalizer()

    def toggle_top(self): self.root.attributes("-topmost", self.always_on_top.get())

    def copy_transcript(self):
        t = self.transcript.get("1.0", tk.END).strip()
        if t:
            self.root.clipboard_clear(); self.root.clipboard_append(t)
            self._set_stt_status("Copied!", GREEN)
            self.root.after(1800, lambda: self._set_stt_status(
                "Listening..." if self.is_listening else "Press Start to begin", FG_DIM))

    def clear_transcript(self):
        # words still on their way belong to the text that was just removed
        self._transcript_epoch = getattr(self, "_transcript_epoch", 0) + 1
        self.transcript.delete("1.0", tk.END); self.live_word_var.set("")

    def _set_stt_status(self, t, c=FG_DIM):
        self.stt_dot.config(fg=c); self.status_label.config(text=t, fg=c)

    def _push_words(self, text, epoch=None):
        """Add `text` to the transcript word by word. `epoch` is the transcript's state when
        the phrase was heard: after Clear or Overwrite the rest of it is dropped."""
        if epoch is None:
            epoch = getattr(self, "_transcript_epoch", 0)

        def add(word):
            if epoch != getattr(self, "_transcript_epoch", 0):
                return
            self.live_word_var.set(word)
            self.transcript.insert(tk.END, word+" ")
            self.transcript.see(tk.END)

        for word in text.split():
            if epoch != getattr(self, "_transcript_epoch", 0):
                break
            self.root.after(0, lambda w=word: add(w))
            time.sleep(0.07)
        self.root.after(0, lambda: self.live_word_var.set(""))

    def _rec_browse(self):
        dialogs.pick_folder(self.root, self.rec_folder_var.get(), "Folder for saved recordings",
                            self.rec_folder_var.set)

    def _rec_write(self, audio, st):
        """Append one recognized phrase (a speech_recognition AudioData, mic's own sample rate,
        16-bit mono) to this capture loop's WAV file (`st` is the loop's own state dict, so two
        loops never share a file). Silence between phrases is not kept. Opens the file lazily,
        so a session with no speech leaves nothing behind. Never raises: a disk problem is
        reported once and must not stop the transcription."""
        if not self.rec_save_var.get() or st.get("failed"):
            return
        try:
            import recorder
            if st.get("rec") is None:
                st["rec"] = recorder.PhraseRecorder(
                    self.rec_folder_var.get().strip() or _default_rec_folder())
            st["rec"].write(audio.get_raw_data(convert_width=2), audio.sample_rate)
        except Exception as e:                      # noqa: BLE001
            st["failed"] = True
            print(f"[AVS] Save recording failed: {e!r}", flush=True)
            self.root.after(0, lambda err=str(e): self._set_stt_status(
                f"Could not save the recording: {err}", RED))

    def _rec_close(self, st):
        rec, st["rec"] = st.get("rec"), None
        if rec is None:
            return
        try:
            done = rec.close()
            if done:
                path, secs = done
                print(f"[AVS] Recording saved: {path} ({secs:.0f}s)", flush=True)
                self.root.after(0, lambda p=os.path.basename(path), s=secs: self._set_stt_status(
                    f"Recording saved: {p} ({s:.0f}s)", GREEN))
        except Exception as e:                      # noqa: BLE001
            print(f"[AVS] Save recording failed: {e!r}", flush=True)

    def _listen_loop(self):
        # Every Start / Continue / Overwrite begins a new loop with a new generation number.
        # Stop, or a newer loop, ends a listen() in progress through _StoppableStream, so the
        # microphone closes at once and nothing said afterwards is heard or recorded.
        self._listen_gen = gen = getattr(self, "_listen_gen", 0) + 1
        st = {}
        try:
            self._listen_loop_inner(gen, st)
        finally:
            self._rec_close(st)

    def _listen_loop_inner(self, gen, st):
        engine    = self.stt_engine.get()
        lang_disp = self.stt_lang_var.get()
        mic_index = self._resolve_mic_index()

        if engine.startswith("Whisper"):
            import numpy as np
            self.root.after(0, lambda: self._set_stt_status("Loading Whisper model...", YELLOW))
            try:
                model = get_whisper_model()
            except Exception as e:
                msg = str(e)
                if "CERTIFICATE_VERIFY_FAILED" in msg or "SSL" in msg.upper():
                    msg = (
                        "Couldn't download the Whisper model - SSL certificate "
                        "verification failed (\"self-signed certificate in "
                        "certificate chain\").\n\n"
                        "This almost always means something between this "
                        "machine and the internet is intercepting HTTPS "
                        "traffic: a network/corporate firewall, a VPN, or "
                        "antivirus software with HTTPS/SSL scanning enabled "
                        "(Kaspersky, ESET and similar often do this by "
                        "default). Check for that, or download small.pt "
                        "yourself from https://github.com/openai/whisper "
                        f"and place it in:\n{WHISPER_MODEL_DIR}")
                else:
                    msg = f"Couldn't load the Whisper model:\n{msg}"
                self.root.after(0, lambda m=msg: messagebox.showerror("Whisper Model Error", m))
                self.root.after(0, lambda: self._set_stt_status("Model error", RED))
                self.root.after(0, lambda: self._stt_set_state("idle"))
                self.is_listening = False
                return
            wlang = LANG_WHISPER[lang_disp]
            try:
                with self._open_mic(mic_index) as source:
                    self.recognizer.adjust_for_ambient_noise(source, duration=0.5)
                    source.stream = _StoppableStream(
                        source.stream, lambda: not self.is_listening or gen != self._listen_gen)
                    while self.is_listening and gen == self._listen_gen:
                        try:
                            self.root.after(0, lambda: self._set_stt_status("Listening...", GREEN))
                            self.root.after(0, lambda: self.live_word_var.set(""))
                            audio = self.recognizer.listen(source, phrase_time_limit=7)
                            if not self.is_listening or gen != self._listen_gen:
                                break              # stopped, or a newer loop took over
                            epoch = getattr(self, "_transcript_epoch", 0)
                            self._rec_write(audio, st)
                            self.root.after(0, lambda: self._set_stt_status("Processing...", YELLOW))
                            raw = np.frombuffer(
                                audio.get_raw_data(convert_rate=16000, convert_width=2),
                                dtype=np.int16).astype(np.float32)/32768.0
                            result = model.transcribe(raw, language=wlang, fp16=False)
                            text = result["text"].strip()
                            if text:
                                self._push_words(text, epoch)
                                self.root.after(0, lambda: self._set_stt_status("Listening...", GREEN))
                        except _ListenStopped:
                            break
                        except OSError:
                            raise   # PortAudio stream died - surface it, don't spin
                        except Exception:
                            self.root.after(0, lambda: self.live_word_var.set(""))
                            self.root.after(0, lambda: self._set_stt_status("Listening...", GREEN))
            except (RuntimeError, OSError) as e:
                print(f"[AVS] STT mic error: {e!r}", flush=True)
                _m = str(e) if isinstance(e, RuntimeError) else f"The microphone stream failed: {e}"
                self.root.after(0, lambda err=_m: messagebox.showerror("Microphone Error", err))
                self.root.after(0, lambda: self._set_stt_status("Mic error", RED))
                self.root.after(0, lambda: self._stt_set_state("idle"))
                self.is_listening = False
                return

        elif engine.startswith("Vosk"):
            vlang = LANG_VOSK[lang_disp]
            self.root.after(0, lambda: self._set_stt_status(f"Loading Vosk ({vlang})...", YELLOW))
            try:
                from vosk import KaldiRecognizer
                vosk_model = get_vosk_model(vlang)
            except FileNotFoundError as e:
                self.root.after(0, lambda e=e, v=vlang: self._vosk_missing_prompt(v, str(e)))
                self.root.after(0, lambda: self._set_stt_status("Model not found", RED))
                self.root.after(0, lambda: self._stt_set_state("idle"))
                self.is_listening = False; return
            except Exception as e:      # a damaged or half-copied model folder
                print(f"[AVS] Vosk load failed: {e!r}", flush=True)
                _m = (f"Couldn't load the Vosk model for '{vlang}':\n{e}\n\n"
                      f"Delete this folder and download the model again:\n"
                      f"{os.path.join(VOSK_MODEL_DIR, vlang)}")
                self.root.after(0, lambda m=_m: messagebox.showerror("Vosk Model Error", m))
                self.root.after(0, lambda: self._set_stt_status("Model error", RED))
                self.root.after(0, lambda: self._stt_set_state("idle"))
                self.is_listening = False; return

            try:
                with self._open_mic(mic_index) as source:
                    self.recognizer.adjust_for_ambient_noise(source, duration=0.5)
                    source.stream = _StoppableStream(
                        source.stream, lambda: not self.is_listening or gen != self._listen_gen)
                    while self.is_listening and gen == self._listen_gen:
                        try:
                            self.root.after(0, lambda: self._set_stt_status("Listening...", GREEN))
                            self.root.after(0, lambda: self.live_word_var.set(""))
                            audio = self.recognizer.listen(source, phrase_time_limit=7)
                            if not self.is_listening or gen != self._listen_gen:
                                break              # stopped, or a newer loop took over
                            epoch = getattr(self, "_transcript_epoch", 0)
                            self._rec_write(audio, st)
                            raw = audio.get_raw_data(convert_rate=16000, convert_width=2)
                            # A fresh recognizer per phrase + FinalResult: PartialResult() of a
                            # long-lived recognizer is cumulative and repeated the whole transcript.
                            rec = KaldiRecognizer(vosk_model, 16000)
                            rec.AcceptWaveform(raw)
                            text = json.loads(rec.FinalResult()).get("text", "").strip()
                            if text:
                                self._push_words(text, epoch)
                                self.root.after(0, lambda: self._set_stt_status("Listening...", GREEN))
                        except _ListenStopped:
                            break
                        except OSError:
                            raise   # PortAudio stream died - surface it, don't spin
                        except Exception:
                            self.root.after(0, lambda: self.live_word_var.set(""))
                            self.root.after(0, lambda: self._set_stt_status("Listening...", GREEN))
            except (RuntimeError, OSError) as e:
                print(f"[AVS] STT mic error: {e!r}", flush=True)
                _m = str(e) if isinstance(e, RuntimeError) else f"The microphone stream failed: {e}"
                self.root.after(0, lambda err=_m: messagebox.showerror("Microphone Error", err))
                self.root.after(0, lambda: self._set_stt_status("Mic error", RED))
                self.root.after(0, lambda: self._stt_set_state("idle"))
                self.is_listening = False
                return

        if gen == self._listen_gen:                 # a stale loop must not overwrite the new one's status
            self.root.after(0, lambda: self._set_stt_status("Stopped", FG_DIM))
            self.root.after(0, lambda: self.live_word_var.set(""))

    def minimized_mode(self):
        # Was a one-way trip before: it always hid the transcript and
        # showed the equalizer, with no code path back - "Mini" needs to
        # actually be a toggle so it can return to the text view.
        self._mini_mode = not getattr(self, "_mini_mode", False)
        if self._mini_mode:
            self.transcript.master.pack_forget()
            self.eq_canvas.pack(pady=5, before=self._stt_btn_frame)
            self.create_equalizer()
            if self.is_listening: self.start_equalizer()
            self.mini_btn.config(text="Full")
        else:
            self.stop_equalizer()
            self.eq_canvas.pack_forget()
            self.transcript.master.pack(fill="x", padx=2, pady=(0,4),
                                         before=self._stt_btn_frame)
            self.mini_btn.config(text="Mini")

    def create_equalizer(self):
        self.eq_canvas.delete("all"); self.eq_bars = []
        for i in range(10):
            x0 = i*22+4
            self.eq_bars.append(
                self.eq_canvas.create_rectangle(x0,46,x0+16,48,fill=BLUE,outline=""))

    def start_equalizer(self): self.eq_animating = True;  self._animate_eq()
    def stop_equalizer(self):  self.eq_animating = False

    def _animate_eq(self):
        if not self.eq_animating: return
        import math
        cols = [BLUE, PURPLE, GREEN]
        # Mic level on a dB scale: about -60 dB (room noise) -> 0, -20 dB (loud speech) -> 1
        rms = max(_MIC_LEVEL[0], 1.0)
        lvl = min(1.0, max(0.0, (20 * math.log10(rms / 32768.0) + 60) / 40.0))
        prev = getattr(self, "_eq_lvl", 0.0)
        lvl = lvl if lvl > prev else prev * 0.6 + lvl * 0.4      # fast attack, slow decay
        self._eq_lvl = lvl
        for i, bar in enumerate(self.eq_bars):
            h = 2 + 44 * lvl * random.uniform(0.55, 1.0)
            x0,_,x1,_ = self.eq_canvas.coords(bar)
            self.eq_canvas.coords(bar, x0, 50-h, x1, 50)
            self.eq_canvas.itemconfig(bar, fill=cols[i%3])
        self.root.after(80, self._animate_eq)
