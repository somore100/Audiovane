"""The window's microphone side: permission check and dialog, device list, opening it."""
import tkinter as tk
from contextlib import contextmanager

import speech_recognition as sr

import appconfig
from mic_input import (_DCBlockStream, _probe_mic_level, auto_detect_mic, check_mic_access,
                       resolve_input_index, safe_input_devices)
from theme import BG, CARD, CYAN, FG, FG_DIM, GREEN, RED, SURFACE, YELLOW


# ──────────────────────────────────────────────────────────────
#  MIC PERMISSION CHECK (real OS-level test, not a fake dialog)
# ──────────────────────────────────────────────────────────────
def show_mic_blocked_dialog(root, reason):
    dlg = tk.Toplevel(root); dlg.title("Microphone Blocked")
    dlg.configure(bg=CARD); dlg.resizable(False, False); dlg.grab_set()
    root.update_idletasks()
    x = root.winfo_x() + root.winfo_width()  // 2 - 220
    y = root.winfo_y() + root.winfo_height() // 2 - 110
    dlg.geometry(f"440x220+{x}+{y}")
    tk.Label(dlg, text="Microphone Blocked", bg=CARD, fg=RED,
             font=("Segoe UI", 12, "bold")).pack(pady=(18, 4))
    tk.Label(dlg,
             text=("This app couldn't access your microphone:\n"
                   f"{reason}\n\n"
                   "Windows: Settings > Privacy > Microphone\n"
                   "macOS: System Settings > Privacy & Security > Microphone\n"
                   "Linux: check pavucontrol / system sound settings\n\n"
                   "Fix it, then click Retry."),
             bg=CARD, fg=FG, font=("Segoe UI", 9), justify="center", wraplength=400
             ).pack(pady=(0, 14))
    result = {"retry": False}
    def retry(): result["retry"] = True; dlg.destroy()
    def close(): dlg.destroy()
    brow = tk.Frame(dlg, bg=CARD); brow.pack()
    tk.Button(brow, text="Retry", command=retry, bg=GREEN, fg=BG, relief="flat",
              cursor="hand2", padx=16, pady=6, font=("Segoe UI", 9, "bold"), bd=0
              ).pack(side="left", padx=8)
    tk.Button(brow, text="Close", command=close, bg=SURFACE, fg=FG, relief="flat",
              cursor="hand2", padx=16, pady=6, font=("Segoe UI", 9), bd=0
              ).pack(side="left", padx=8)
    dlg.wait_window()
    return result["retry"]


class MicMixin:
    def _request_mic_permission(self):
        ok, msg = check_mic_access()
        self._mic_allowed = ok
        if not self._stt_note.winfo_exists():
            return
        if ok:
            self._stt_note.config(text="Microphone access granted", fg=GREEN)
            self.root.after(3000, lambda: self._stt_note.winfo_exists() and self._stt_note.config(
                text=appconfig.MIC_NOTE, fg=YELLOW))
        else:
            self._stt_note.config(text="Microphone blocked - STT won't work", fg=RED)
            if show_mic_blocked_dialog(self.root, msg):
                self._request_mic_permission()   # user clicked Retry

    def _ensure_mic_access(self):
        """Re-check mic access on demand (e.g. right before starting STT or
        the voice changer), in case it was blocked/fixed since startup.
        Returns True if the mic is usable, False otherwise."""
        if self._mic_allowed:
            return True
        ok, msg = check_mic_access()
        self._mic_allowed = ok
        if ok:
            return True
        if show_mic_blocked_dialog(self.root, msg):
            return self._ensure_mic_access()   # user clicked Retry
        return False

    def _refresh_mic_list(self, initial=False):
        """(Re)populate self.mics / mics_display / mics_real from the
        system's current microphone list, and pick the best-guess
        device via auto_detect_mic(). mics_real maps a mics_display
        index to the real device_index to pass to sr.Microphone() -
        None for "System Default", an int for every other entry.

        (mics_real used to be built as `[None] + self.mics`, which put
        device *names* where device *indices* belonged and was never
        actually read anywhere - the real lookup went through
        `self.mics.index(self.selected_mic.get())` instead, which
        raised a ValueError whenever "System Default" was selected,
        silently killing the STT thread mid-listen with the UI still
        showing "Listening..." - indistinguishable from a freeze.)
        """
        _pairs = safe_input_devices()
        self.mics = [n for _, n in _pairs]
        self._mic_pa_indices = [i for i, _ in _pairs]
        best_idx = auto_detect_mic(self.mics)
        self.mics_display = ["System Default"] + self.mics if self.mics else ["No microphone found"]
        self.mics_real = [None] + list(_pairs)   # (pa_index, name) tuples
        _has_session = any(n.lower() in ("pipewire", "pulse") for n in self.mics)
        if self.mics and not _has_session:
            default_display = self.mics_display[best_idx + 1]
        else:
            default_display = self.mics_display[0]   # "System Default"
        if initial:
            self.selected_mic = tk.StringVar(value=default_display)
        else:
            self.selected_mic.set(default_display)
            if hasattr(self, "mic_combo"):
                self.mic_combo.set_values(self.mics_display)

    def _autodetect_mic(self):
        self._refresh_mic_list()
        self._set_stt_status(f"Autodetected: {self.selected_mic.get()}", CYAN)
        self.root.after(2200, lambda: self._set_stt_status(
            "Listening..." if getattr(self, "is_listening", False) else "Press Start to begin", FG_DIM))

    def _resolve_mic_index(self):
        """Map the selected dropdown entry to the device_index
        sr.Microphone expects: None for "System Default", an int for a
        named device."""
        try:
            disp_idx = self.mics_display.index(self.selected_mic.get())
        except ValueError:
            disp_idx = 0
        return self.mics_real[disp_idx] if disp_idx < len(self.mics_real) else None

    @contextmanager
    def _open_mic(self, mic_index):
        """Open a Microphone as a context manager, guarding against two
        real bugs that combined into the packaged-AppImage STT crash:

        1. We used to force `sample_rate=16000` on every Microphone()
           call. Some ALSA devices reject that exact rate outright
           (PortAudio's "paInvalidSampleRate"), even though the same
           device works fine at its own native rate. We already
           resample to 16kHz downstream via `get_raw_data(convert_rate=
           16000, ...)`, so there's no need to force the capture rate -
           letting SpeechRecognition auto-pick the device's own
           defaultSampleRate avoids the mismatch entirely.

        2. speech_recognition's own Microphone.__enter__() has a bug:
           if opening the PyAudio stream fails for any reason, it
           catches the exception, terminates PyAudio... and then still
           returns normally instead of re-raising. That leaves
           `source.stream` as None with no exception raised, so calling
           code sails into adjust_for_ambient_noise() and hits an
           AssertionError there ("must be entered before adjusting"),
           and then __exit__() hits a second crash (AttributeError:
           'NoneType' object has no attribute 'close') trying to close
           a stream that was never opened. We check for that failure
           state ourselves right after __enter__() and turn it into one
           clear, catchable RuntimeError instead of that double crash.
        """
        import pyaudio as _pyaudio
        _p = _pyaudio.PyAudio()
        try:
            try:
                mic_index, _nm = resolve_input_index(_p, mic_index)
            except RuntimeError:
                raise
            except Exception as e:
                raise RuntimeError(f"Could not find a usable input device: {e}") from e
            _d = _p.get_device_info_by_index(mic_index)
            _h = _p.get_host_api_info_by_index(_d["hostApi"])["name"]
            print(f"[AVS] mic open: idx={mic_index} name={_nm!r} host={_h} "
                  f"rate={_d.get('defaultSampleRate')}", flush=True)
        finally:
            _p.terminate()
        try:
            source = sr.Microphone(device_index=mic_index)
        except Exception as e:
            raise RuntimeError(f"Could not open microphone: {e}") from e
        source.__enter__()
        try:
            if source.stream is None:
                raise RuntimeError(
                    "Could not open this microphone - it may be busy, "
                    "disconnected, or rejected by the audio driver. Try "
                    "picking a different microphone from the dropdown. "
                    "(PortAudio details are printed in the terminal.)"
                )
            try:
                import numpy  # noqa: F401
                source.stream = _DCBlockStream(source.stream)
            except Exception as e:
                print(f"[AVS] DC filter unavailable ({e}); continuing without", flush=True)
            # 0.6s skip lets the mic's startup transient pass and the DC estimate settle
            _rms, _peak = _probe_mic_level(source, skip=0.6, measure=0.3)
            _dc = getattr(source.stream, "_dc", None)
            print(f"[AVS] mic level (DC removed): rms={_rms:.0f} peak={_peak}"
                  + (f" dc={_dc:.0f}" if _dc is not None else ""), flush=True)
            if _peak <= 1:
                raise RuntimeError(
                    "This microphone is delivering pure silence. It is "
                    "probably muted (check your keyboard's mic-mute key and "
                    "the system sound settings) or the wrong input is "
                    "selected. Unmute it or pick another microphone from "
                    "the dropdown.")
            yield source
        finally:
            if source.stream is not None:
                try:
                    source.__exit__(None, None, None)
                except Exception as e:
                    print(f"[AVS] mic close error (ignored): {e}", flush=True)
            else:
                try:
                    source.audio.terminate()
                except Exception:
                    pass
