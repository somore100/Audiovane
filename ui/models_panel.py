"""Models & Setup: status rows, downloads, license dialog and uninstall.
(The per-language Vosk models are in vosk_panel.py.)"""
import os
import shutil
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk

import downloads
import hardware
import model_lock
import speech_models
from appconfig import (TTS_ENGINES, WHISPER_MODEL_DIR, _MODELS_BASE,
                       _engine_tos_already_agreed, _engine_tos_marker)
from theme import BG, BLUE, CARD, CYAN, FG, FG_DIM, GREEN, RED, SURFACE, YELLOW

PKG_MAP = {
    "tts_pkg":     "TTS",
    "whisper_pkg": "openai-whisper",
    "vosk_pkg":    "vosk",
}


def _dl_name(key):
    """Short name for the progress line."""
    names = {"tts_pkg": "Coqui TTS package", "whisper_pkg": "Whisper package",
             "vosk_pkg": "Vosk package", "whisper": "Whisper",
             "vctk": "VCTK", "xtts": "XTTS-v2", "kokoro": "Kokoro",
             "qwen3": "Qwen3-TTS"}
    return names.get(key) or TTS_ENGINES[key].display_name


def _model_paths(key):
    """Existing files/folders that hold model `key`'s data - nothing else."""
    from engines.paths import get_tts_cache_dir
    found = []
    if key == "whisper":
        home = os.path.expanduser("~")
        xdg = os.environ.get("XDG_CACHE_HOME") or os.path.join(home, ".cache")
        found += [os.path.join(WHISPER_MODEL_DIR, "small.pt"),
                  os.path.join(xdg, "whisper", "small.pt"),
                  os.path.join(home, ".cache", "whisper", "small.pt")]
    elif key in ("kokoro", "qwen3"):
        found.append(os.path.join(_MODELS_BASE, key))
    elif key in ("vctk", "xtts"):
        sub = {"vctk": "vctk", "xtts": "xtts_v2"}[key]
        found.append(os.path.join(_MODELS_BASE, sub))
        cache = get_tts_cache_dir()
        if os.path.isdir(cache):
            found += [os.path.join(cache, d) for d in sorted(os.listdir(cache))
                      if sub in d]
    out, seen = [], set()
    for p in found:
        rp = os.path.realpath(p)
        # safety: never anything shallower than /x/y/z
        if rp in seen or not os.path.exists(rp) or len(rp.split(os.sep)) < 4:
            continue
        seen.add(rp)
        out.append(p)
    return out


def _path_size(p):
    if os.path.isfile(p):
        return os.path.getsize(p)
    total = 0
    for root, _d, files in os.walk(p):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


class ModelsPanelMixin:
    def _build_models_frame(self):
        page = self._page("models", "Models & Setup",
                          "The voices and speech models the app uses. Download once, then "
                          "they work without internet.")

        # Status rows
        self._model_rows = {}
        self._model_unins = {}
        # TTS engine rows are generated from the registry (engines/registry.py)
        # so adding a new engine there automatically gets a row here too -
        # nothing in this function needs to change.
        tts_engine_rows = [
            (key, spec.display_name, spec.approx_size, spec.description)
            for key, spec in TTS_ENGINES.items()
        ]
        model_rows = [
            ("whisper",  "Whisper STT",           "~150 MB",  "Speech recognition"),
            *tts_engine_rows,
            ("vosk_models", "Vosk models", "~40MB ea", "Per-language STT models"),
        ]
        package_rows = [
            ("tts_pkg",  "Coqui TTS package",     "pip",      "TTS engine"),
            ("whisper_pkg","Whisper package",      "pip",      "STT engine"),
            ("vosk_pkg", "Vosk package",           "pip",      "Lightweight STT"),
        ]
        models = model_rows + package_rows

        for title, rows in (("Voices and speech models", model_rows), ("Program parts", package_rows)):
            card = self._card(page, title)
            for key, name, size, desc in rows:
                row = tk.Frame(card, bg=CARD); row.pack(fill="x", pady=3)
                tk.Label(row, text=name, bg=CARD, fg=FG,
                         font=("Segoe UI",9,"bold"), width=22, anchor="w").pack(side="left")
                tk.Label(row, text=size, bg=CARD, fg=FG_DIM,
                         font=("Segoe UI",8), width=8, anchor="w").pack(side="left")
                tk.Label(row, text=desc, bg=CARD, fg=FG_DIM,
                         font=("Segoe UI",8), width=27, anchor="w").pack(side="left")
                status = tk.Label(row, text="...", bg=CARD, fg=YELLOW,
                                  font=("Segoe UI",8,"bold"), width=12)
                status.pack(side="left")
                btn = tk.Button(row, text="Install", bg=BLUE, fg=BG,
                                relief="flat", cursor="hand2", padx=8, pady=2,
                                font=("Segoe UI",8,"bold"), bd=0)
                self._model_rows[key] = (status, btn)
                if key == "whisper" or key in TTS_ENGINES:
                    self._model_unins[key] = tk.Button(
                        row, text="Uninstall", bg=SURFACE, fg=RED, relief="flat",
                        cursor="hand2", padx=8, pady=2, bd=0,
                        font=("Segoe UI",8,"bold"),
                        command=lambda k=key: self._uninstall_model(k))

        actions = self._card(page)
        br = tk.Frame(actions, bg=CARD); br.pack(fill="x")
        self._btn(br, "Download Missing", self._download_missing, color=GREEN, fg=BG, bold=True, padx=18).pack(side="left", padx=(0,8))
        self._btn(br, "Check All",        self._check_models,    color=SURFACE).pack(side="left", padx=(0,8))
        self._btn(br, "Test hardware",    self._test_hardware,   color=SURFACE).pack(side="left")
        # Progress (hidden while idle)
        self._dl_label, self._dl_bar = self._prog_widgets(actions, "Loading")

        # Wire individual install buttons
        for key, name, size, desc in models:
            status, btn = self._model_rows[key]
            if key == "vosk_models":
                btn.config(command=self._vosk_pick_dialog)
            else:
                btn.config(command=lambda k=key: self._download_one(k))

        # Check on startup
        self.root.after(800, self._check_models)


    def _set_model_status(self, key, ok, text=None):
        status, btn = self._model_rows[key]
        _ub = getattr(self, "_model_unins", {}).get(key)
        if self._downloads.active(key):
            # A queued or running download owns its row: "Check All" must not call a
            # half-written model ready, and there is nothing to click meanwhile.
            status.config(text=self._downloads.status_text(key), fg=YELLOW)
            btn.pack_forget()
            if _ub is not None:
                _ub.pack_forget()
            return
        if _ub is not None:
            if ok is True:
                _ub.pack(side="right", padx=4)
            else:
                _ub.pack_forget()
        if key == "vosk_models":
            btn.config(text="Manage")
        if ok is True:
            status.config(text=text or "OK", fg=GREEN)
            if key == "vosk_models":
                btn.pack(side="right", padx=4)
            else:
                btn.pack_forget()
        elif ok is False:
            status.config(text=text or "Missing", fg=RED)
            if key in PKG_MAP and getattr(sys, "frozen", False):
                btn.pack_forget()        # a packaged build cannot install packages
            else:
                btn.pack(side="right", padx=4)
        else:
            status.config(text=text or "Checking...", fg=YELLOW)
            btn.pack_forget()


    def _check_models(self):
        threading.Thread(target=self._do_check_models, daemon=True).start()


    def _do_check_models(self):
        import subprocess, sys

        def check_pkg(imp):
            try:
                __import__(imp)
                return True
            except Exception:      # a half-installed package can fail in other ways
                return False

        # Packages. A packaged build cannot install one, so it does not say "Missing"
        # (that word is what "Download Missing" looks for).
        absent = "Not included" if getattr(sys, "frozen", False) else "Missing"
        for key, imp in (("tts_pkg", "TTS"), ("whisper_pkg", "whisper"), ("vosk_pkg", "vosk")):
            self.root.after(0, lambda k=key: self._set_model_status(k, None))
            ok = check_pkg(imp)
            self.root.after(0, lambda k=key, o=ok: self._set_model_status(k, o,
                "Installed" if o else absent))

        # Whisper model
        self.root.after(0, lambda: self._set_model_status("whisper", None))
        whisper_local = os.path.join(_MODELS_BASE, "whisper", "small.pt")
        whisper_cache = os.path.join(os.path.expanduser("~"), ".cache", "whisper", "small.pt")
        min_whisper_bytes = 480_000_000  # "small" is 483,617,219 bytes; less is a partial download
        def _file_ok(p):
            try:
                return os.path.isfile(p) and os.path.getsize(p) >= min_whisper_bytes
            except OSError:
                return False
        ok = _file_ok(whisper_local) or _file_ok(whisper_cache)
        self.root.after(0, lambda o=ok: self._set_model_status("whisper", o,
            "Ready" if o else "Missing"))

        # TTS engines (VCTK, XTTS today; any future engine added to
        # engines/registry.py is automatically checked here too)
        for key, spec in TTS_ENGINES.items():
            self.root.after(0, lambda k=key: self._set_model_status(k, None))
            if spec.optional:
                self.root.after(0, lambda k=key: self._set_optional_status(k))
                continue
            try:
                ok = spec.is_installed()
            except Exception:
                ok = False
            self.root.after(0, lambda k=key, o=ok: self._set_model_status(
                k, o, "Ready" if o else "Missing"))
        # Vosk per-language models
        try:
            self._vosk_refresh_status()
        except Exception:
            pass


    def _set_optional_status(self, key):
        """An extra engine is never "Missing": that word makes Download Missing fetch it."""
        spec = TTS_ENGINES[key]
        status, btn = self._model_rows[key]
        frozen = getattr(sys, "frozen", False)
        why = spec.problem() if spec.problem else None
        btn.config(text="Install", command=lambda k=key: self._download_one(k))
        if why:
            self._set_model_status(key, False, "Not included" if frozen else "Needs setup")
            if frozen:              # the reason (a missing package) means nothing here
                why = "Not included in this download."
            btn.config(text="How to add",
                       command=lambda s=spec, w=why: self._show_setup(s, w))
        else:
            ok = spec.is_installed()
            self._set_model_status(key, ok, "Ready" if ok else "Optional")
        # files already downloaded can be removed even when the packages are gone
        if _model_paths(key) and not self._downloads.active(key):
            self._model_unins[key].pack(side="right", padx=4)


    def _show_setup(self, spec, why):
        """How to add an optional engine's packages, with the command ready to copy."""
        copy_label = "Copy command"
        if getattr(sys, "frozen", False):
            command, help_text, copy_label = spec.source_url, spec.build_help, "Copy link"
        else:
            start = spec.venv_command() if spec.venv_command else None
            command = start or spec.setup_command()
            help_text = spec.venv_help if start else spec.setup_help
        top = tk.Toplevel(self.root, bg=CARD)
        top.title(spec.display_name)
        top.transient(self.root)
        top.resizable(False, False)
        for text, colour in ((why, YELLOW), (help_text, FG)):
            tk.Label(top, text=text, bg=CARD, fg=colour, font=("Segoe UI", 10),
                     wraplength=560, justify="left", anchor="w").pack(fill="x", padx=14, pady=(12, 0))
        box = tk.Text(top, bg=SURFACE, fg=FG, font="TkFixedFont", relief="flat",
                      width=76, height=7, wrap="word", padx=8, pady=6, highlightthickness=0)
        box.insert("1.0", command)
        box.config(state="disabled")          # still selectable
        box.pack(fill="x", padx=14, pady=8)
        bar = tk.Frame(top, bg=CARD)
        bar.pack(fill="x", padx=14, pady=(0, 12))

        def copy():
            self.root.clipboard_clear(); self.root.clipboard_append(command); self.root.update()
            button.config(text="Copied")

        button = self._btn(bar, copy_label, copy, color=BLUE, padx=10)
        button.pack(side="left")
        self._btn(bar, "Close", top.destroy, color=SURFACE, padx=10).pack(side="right")
        top.bind("<Escape>", lambda e: top.destroy())


    def _test_hardware(self):
        """Show what this computer has and which features it can run."""
        top = tk.Toplevel(self.root, bg=CARD)
        top.title("Test hardware")
        top.transient(self.root)
        box = tk.Text(top, bg=SURFACE, fg=FG, font="TkFixedFont", relief="flat",
                      width=96, height=20, wrap="word", padx=10, pady=8, highlightthickness=0)
        box.pack(fill="both", expand=True, padx=14, pady=(12, 8))
        bar = tk.Frame(top, bg=CARD)
        bar.pack(fill="x", padx=14, pady=(0, 12))

        def fill(text):
            if not box.winfo_exists():      # closed while it was still looking
                return
            box.config(state="normal")
            box.delete("1.0", "end")
            box.insert("1.0", text)
            box.config(state="disabled")

        def copy():
            self.root.clipboard_clear()
            self.root.clipboard_append(box.get("1.0", "end-1c"))
            self.root.update()
            button.config(text="Copied")

        def work():
            try:
                spec = TTS_ENGINES.get("qwen3")
                why = spec.problem() if spec and spec.problem else None
                text = hardware.report(hardware.collect(_MODELS_BASE), why)
            except Exception as e:
                text = f"Could not test this computer: {e}"
            self.root.after(0, fill, text)

        button = self._btn(bar, "Copy", copy, color=BLUE, padx=14)
        button.pack(side="left")
        self._btn(bar, "Close", top.destroy, color=SURFACE, padx=10).pack(side="right")
        top.bind("<Escape>", lambda e: top.destroy())
        fill("Looking at this computer...")
        threading.Thread(target=work, daemon=True).start()


    def _ensure_engine_tos(self, key):
        """Get license agreement for engine `key` via a GUI dialog (main
        thread only - never call this from inside a background thread).
        Returns True if the engine needs no agreement, or the user has
        agreed (now or in a past run); False if they declined.

        Driven entirely by TTS_ENGINES[key].requires_tos/tos_title/tos_text,
        so any future engine with its own license click-through (not just
        XTTS's CPML) is automatically covered without new code here.
        """
        if _engine_tos_already_agreed(key):
            return True
        spec = TTS_ENGINES[key]
        agreed = messagebox.askyesno(spec.tos_title, spec.tos_text)
        if agreed:
            os.makedirs(_MODELS_BASE, exist_ok=True)
            with open(_engine_tos_marker(key), "w", encoding="utf-8") as f:
                f.write("agreed")
            if key == "xtts":
                os.environ["COQUI_TOS_AGREED"] = "1"
        return agreed


    def _download_missing(self):
        # Resolve XTTS's CPML license agreement here, on the main thread,
        # BEFORE any background thread starts. Coqui's own download code
        # would otherwise call input() from inside that thread to ask this
        # same question - which just hangs forever (no stdin to read from a
        # background thread, and no terminal at all in a packaged app).
        xtts_status, _ = self._model_rows["xtts"]
        xtts_missing = "Missing" in xtts_status.cget("text")
        self._xtts_tos_ok = self._ensure_engine_tos("xtts") if xtts_missing else True
        self._do_download_missing()


    def _install_pip_package(self, key):
        """pip-install the package behind a Downloads-panel package row
        (tts_pkg / whisper_pkg / vosk_pkg). Worker thread; returns None on
        success, else a short error. The tracker draws the progress."""
        import subprocess, sys
        if getattr(sys, "frozen", False):
            # sys.executable is Audiovane itself there: "-m pip" would only start the app again
            return "A packaged build cannot install packages - download the latest release instead"
        pip = [sys.executable, "-m", "pip", "install"]
        cmds = [pip + [PKG_MAP[key]]]
        # TTS needs torch, which isn't declared as its pip dependency here
        # (deliberately - the CPU wheel comes from PyTorch's own index).
        if key == "tts_pkg":
            cmds.append(pip + ["torch", "torchaudio",
                               "--index-url", "https://download.pytorch.org/whl/cpu"])
        for cmd in cmds:
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode != 0:
                return ((r.stderr or r.stdout or "").strip().splitlines()
                        or ["pip install failed"])[-1]
        return None


    def _do_download_missing(self):
        """Main thread. Queue everything that is missing: packages first (the models
        need them), then the models side by side."""
        def missing(keys):
            return [k for k in keys if "Missing" in self._model_rows[k][0].cget("text")]
        pkgs = missing(["tts_pkg", "whisper_pkg", "vosk_pkg"])
        models = missing(["whisper", *TTS_ENGINES])

        # If the user declined the XTTS license dialog, don't attempt that
        # download at all - Coqui's code would otherwise hang trying to ask
        # for the same agreement via input() with no stdin available.
        if "xtts" in models and not getattr(self, "_xtts_tos_ok", True):
            models.remove("xtts")
            self._set_model_status("xtts", False, "License declined")

        pkgs = [k for k in pkgs if self._downloads.add(k, _dl_name(k))]
        models = [k for k in models if self._downloads.add(k, _dl_name(k))]
        if not (pkgs or models):
            return
        self._dl_refresh()

        def run():
            for key in pkgs:
                self._run_download(key)
            for key in models:
                threading.Thread(target=self._run_download, args=(key,), daemon=True).start()
        threading.Thread(target=run, daemon=True).start()


    def _download_one(self, key):
        if key == "xtts" and not self._ensure_engine_tos("xtts"):
            self._set_model_status("xtts", False, "License declined")
            return
        if not self._downloads.add(key, _dl_name(key)):
            return
        self._dl_refresh()
        threading.Thread(target=self._run_download, args=(key,), daemon=True).start()


    def _run_download(self, key):
        """Worker thread: wait for this item's turn, download it, record the result."""
        error = "stopped unexpectedly"
        try:
            with downloads.lock_for(key):
                self._downloads.start(key)
                self.root.after(0, self._dl_refresh)
                error = self._do_download_model(key)
        finally:
            self._downloads.finish(key, error)
            self.root.after(0, self._dl_item_done)


    def _dl_item_done(self):
        self._dl_refresh()
        self._check_models()     # rows still downloading are left alone


    def _dl_bar_show(self, percent):
        """percent=None animates the shared bar; a number holds it at that value."""
        if percent is None:
            if not self._dl_spinning:
                self._dl_bar.config(mode="indeterminate")
                self._dl_bar.start(12)
                self._dl_spinning = True
        else:
            if self._dl_spinning:
                self._dl_bar.stop()
                self._dl_spinning = False
            self._dl_bar.config(mode="determinate", maximum=100, value=percent)


    def _dl_refresh(self):
        """Main thread. Show each download on its own row, and all of them on the
        shared line; when the last one ends, show the outcome."""
        t = self._downloads
        for key in t.keys():
            self._set_model_status(key, None)
        if t.busy():
            text = "Downloading: " + t.summary()
            if t.active("xtts"):
                text += "  (XTTS-v2 is ~1.8GB, please keep the app open)"
            if t.active("qwen3"):
                text += "  (Qwen3-TTS is ~4.5GB, please keep the app open)"
            self._dl_label.config(text=text, fg=YELLOW, wraplength=520, justify="left")
            self._dl_bar_show(t.percent())
            return
        self._dl_bar_show(0)
        if t.errors:
            more = f"  (+{len(t.errors) - 1} more, see the log)" if len(t.errors) > 1 else ""
            self._dl_label.config(text=f"Error - {t.errors[0][:90]}{more}", fg=RED)
        else:
            self._dl_label.config(text="Done!", fg=GREEN)


    def _do_download_model(self, key):
        """Worker thread. Download/install one item; returns None or a short error."""
        try:
            if key in PKG_MAP:
                return self._install_pip_package(key)
            with downloads.IMPORT_LOCK:
                try:
                    if key == "whisper":
                        import whisper  # noqa: F401
                    elif key in ("vctk", "xtts"):
                        from TTS.api import TTS  # noqa: F401
                except Exception:
                    pass                 # the download below reports the real error
            if key == "whisper":
                import whisper
                downloads.with_retries(lambda: whisper.load_model("small"))
            elif key in TTS_ENGINES:
                def on_progress(done, total, k=key):
                    self._downloads.progress(k, done, total)
                    self.root.after(0, self._dl_refresh)
                downloads.with_retries(
                    lambda: TTS_ENGINES[key].download(progress_cb=on_progress))
            return None
        except Exception as e:
            print(f"[AVS] download of {key} failed: {e}")
            return str(e) or type(e).__name__


    def _uninstall_model(self, key):
        paths = _model_paths(key)
        if not paths:
            messagebox.showinfo("Uninstall", "No files found for this model.")
            return
        lines = [f"{p}  ({_path_size(p) / 1048576:.0f} MB)" for p in paths]
        total = sum(_path_size(p) for p in paths) / 1048576
        if not messagebox.askyesno(
                "Uninstall model",
                "Delete these files?\n\n" + "\n".join(lines) +
                f"\n\nTotal: {total:.0f} MB. You can download the model again "
                f"later."):
            return

        def _work():
            failed = []
            for p in paths:
                try:
                    if os.path.isdir(p):
                        shutil.rmtree(p)
                    else:
                        os.remove(p)
                except Exception as e:
                    failed.append(f"{p}: {e}")
            # drop the in-memory copy so the next use reloads (or reports missing)
            try:
                if key == "whisper":
                    with model_lock.LOCK:               # not while a transcription is using it
                        speech_models._whisper_model = None
                        speech_models._fwhisper_model = None
                else:
                    mod = sys.modules.get({"vctk": "engines.coqui_vctk",
                                           "xtts": "engines.coqui_xtts",
                                           "kokoro": "engines.kokoro",
                                           "qwen3": "engines.qwen3"}[key])
                    if mod is not None:
                        mod._instance = None
            except Exception:
                pass
            def _done():
                if failed:
                    messagebox.showerror("Uninstall failed", "\n".join(failed))
                self._check_models()
            self.root.after(0, _done)

        threading.Thread(target=_work, daemon=True).start()
