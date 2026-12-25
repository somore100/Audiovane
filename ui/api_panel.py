"""The Local API panel: server start / stop, key, start at login, background
engine, self-test window, log and the MCP command."""
import os
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

import appconfig
import autostart
from api_backend import _ApiBackend
from appconfig import _MODELS_BASE
from prefs import _prefs_load, _prefs_path, _prefs_set
from speech_models import get_whisper_model, release_whisper, whisper_loaded
from theme import BG, BLUE, CARD, CYAN, FG, FG_DIM, GREEN, RED, SURFACE, YELLOW
from virtual_mic import _ext_env


class ApiPanelMixin:
    def _build_api_frame(self):
        f = self._lf("Local API (for other programs)", fg_title=CYAN)
        info = tk.Frame(f, bg=CARD); info.pack(fill="x", padx=2, pady=(0, 6))
        tk.Label(info, text="OPTIONAL", bg=CARD, fg=YELLOW,
                 font=("Segoe UI", 8, "bold")).pack(side="left")
        self._label(info, "  Other apps can use this app's voices and Whisper instead of "
                          "installing their own (OpenAI-compatible, this computer only).",
                    fg=FG_DIM, font=("Segoe UI", 8)).pack(side="left")
        import api_server
        pr = _prefs_load()
        if not str(pr.get("api_token", "")).strip() and not pr.get("api_allow_no_key"):
            pr["api_token"] = api_server.ensure_token(_prefs_path())   # a key from the start
        r1 = tk.Frame(f, bg=CARD); r1.pack(fill="x", padx=2, pady=3)
        self._label(r1, "Port:").pack(side="left")
        self.api_port_var = tk.StringVar(value=str(pr.get("api_port", 8765)))
        tk.Entry(r1, textvariable=self.api_port_var, width=7, bg=SURFACE, fg=FG,
                 insertbackground=FG, relief="flat").pack(side="left", padx=6)
        self._label(r1, "API key:").pack(side="left", padx=(10, 0))
        self.api_token_var = tk.StringVar(value=str(pr.get("api_token", "")))
        tk.Entry(r1, textvariable=self.api_token_var, width=22, bg=SURFACE, fg=FG,
                 insertbackground=FG, relief="flat", show="*").pack(side="left", padx=6)
        self._btn(r1, "Generate", self._api_genkey, color=SURFACE, padx=8).pack(side="left", padx=2)
        self._btn(r1, "Copy key", lambda: self._api_copy(self.api_token_var.get().strip(), "API key"),
                  color=SURFACE, padx=8).pack(side="left", padx=2)
        r2 = tk.Frame(f, bg=CARD); r2.pack(fill="x", padx=2, pady=3)
        self._api_btn = self._btn(r2, "Start API server", self._api_toggle, color=BLUE)
        self._api_btn.pack(side="left")
        self.api_auto_var = tk.BooleanVar(value=bool(pr.get("api_autostart", False)))
        self.api_nokey_var = tk.BooleanVar(value=bool(pr.get("api_allow_no_key", False)))
        self.api_nokey_var.trace_add("write", lambda *_: _prefs_set(
            "api_allow_no_key", bool(self.api_nokey_var.get())))
        self._api_open_btn = self._btn(r2, "Open in browser", self._api_open, color=SURFACE, padx=8)
        self._api_open_btn.pack(side="left", padx=4)
        self._api_copy_btn = self._btn(r2, "Copy URL", lambda: self._api_copy(self._api_base(), "URL"),
                                       color=SURFACE, padx=8)
        self._api_copy_btn.pack(side="left", padx=2)
        ttk.Checkbutton(r2, text="Start when the app opens",
                        variable=self.api_auto_var).pack(side="left", padx=12)
        ttk.Checkbutton(r1, text="Allow without a key (not recommended)",
                        variable=self.api_nokey_var).pack(side="left", padx=10)
        self.api_token_var.trace_add("write", lambda *_: _prefs_set(
            "api_token", self.api_token_var.get().strip()))
        self.api_port_var.trace_add("write", lambda *_: (
            _prefs_set("api_port", int(self.api_port_var.get()))
            if self.api_port_var.get().strip().isdigit() else None))
        self.api_auto_var.trace_add("write", lambda *_: _prefs_set(
            "api_autostart", bool(self.api_auto_var.get())))
        r3 = tk.Frame(f, bg=CARD); r3.pack(fill="x", padx=2, pady=3)
        self._label(r3, "When I log in to this computer:").pack(side="left")
        self._login_modes = {"Do nothing": "off",
                             "Open Audiovane": "window",
                             "Run in the background (API only, no window)": "background"}
        cur = autostart.get_login_mode()
        self.login_mode_var = tk.StringVar(
            value=next(k for k, v in self._login_modes.items() if v == cur))
        cb = ttk.Combobox(r3, textvariable=self.login_mode_var, state="readonly", width=42,
                          values=list(self._login_modes))
        cb.pack(side="left", padx=6)
        cb.bind("<<ComboboxSelected>>", lambda e: self._login_mode_apply())
        r4 = tk.Frame(f, bg=CARD); r4.pack(fill="x", padx=2, pady=3)
        self._btn(r4, "Run self-test", self._selftest_open, color=BLUE, padx=8).pack(side="left")
        self._btn(r4, "Start background engine", self._headless_start, color=SURFACE,
                  padx=8).pack(side="left", padx=4)
        self._btn(r4, "Open log", self._open_log, color=SURFACE, padx=8).pack(side="left", padx=2)
        self._btn(r4, "Copy MCP command", self._mcp_command_copy, color=SURFACE,
                  padx=8).pack(side="left", padx=2)
        self._label(f, "Background mode runs the engine and Local API with no window at all. Open "
                       "the app any time: this window attaches to the running engine, and closing "
                       "it leaves the engine running (use 'Stop background engine' to end it). "
                       "It starts at login, not before you sign in.",
                    fg=FG_DIM, font=("Segoe UI", 8), wraplength=640, justify="left").pack(
                        anchor="w", padx=2)
        self._api_status = tk.Label(f, text="Stopped", bg=CARD, fg=FG_DIM,
                                    font=("Segoe UI", 8), anchor="w", justify="left")
        self._api_status.pack(fill="x", padx=2, pady=(2, 0))
        self._api = None
        ext = autostart.headless_probe()
        if ext:                       # a background engine (no window) is already serving the API
            self._attach_engine(ext)
        elif self.api_auto_var.get():
            self.root.after(1500, self._api_toggle)


    def _api_toggle(self, quiet=False):
        """Start / stop the API. quiet=True (background mode: no window to show a
        dialog on) logs problems instead of popping up message boxes."""
        if self._api is not None and self._api.running:
            self._api_stop()
            return
        ext = autostart.headless_probe()
        if ext:                       # the API belongs to the background engine: control that one
            if quiet or not messagebox.askyesno(
                    "Background engine",
                    "The Local API is running in the background engine (no window).\n\n"
                    "Stop that engine? Nothing else here is affected."):
                self._attach_engine(ext)
                return
            autostart.headless_stop()
            print("[AVS] background engine stopped from the window", flush=True)
            time.sleep(0.8)           # let it release the port
            self._api_btn.config(text="Start API server")
            self._api_status.config(text="Background engine stopped.", fg=FG_DIM)
            return
        import api_server

        def problem(msg):
            print(f"[AVS] Local API: {msg}", flush=True)
            if quiet:
                try:
                    self._api_status.config(text=msg, fg=RED)
                except Exception:
                    pass
            else:
                messagebox.showerror("Local API", msg)
        try:
            port = int(self.api_port_var.get().strip())
            if not 1024 <= port <= 65535:
                raise ValueError
        except ValueError:
            problem("Port must be a number from 1024 to 65535.")
            return
        token = self.api_token_var.get().strip()
        allow_no_key = bool(self.api_nokey_var.get())
        if not token and not allow_no_key:      # the API is never started open by accident
            token = api_server.ensure_token(_prefs_path())
            self.api_token_var.set(token)
        _prefs_set("api_port", port); _prefs_set("api_token", token)
        _prefs_set("api_autostart", bool(self.api_auto_var.get()))
        try:
            self._api = api_server.ApiServer(_ApiBackend(self), port, token,
                                             allow_no_key=allow_no_key)
            self._api.start()
        except OSError as e:
            self._api = None
            problem(f"Could not start on port {port}: {e}")
            return
        print(f"[AVS] Local API started on 127.0.0.1:{port}"
              f"{' (background mode)' if quiet else ''}", flush=True)
        self._api_btn.config(text="Stop API server")
        base = f"http://127.0.0.1:{port}/v1"
        self._api_status.config(
            text=(f"Running - base URL: {base}\n"
                  f"TTS: POST {base}/audio/speech    Speech-to-text: POST {base}/audio/transcriptions\n"
                  f"Voices: GET {base}/voices" + ("    (send the token as 'Authorization: Bearer ...')"
                                                  if token else "    (no token set)")),
            fg=GREEN)


    def _api_base(self):
        return f"http://127.0.0.1:{self.api_port_var.get().strip() or 8765}/v1"


    def _api_copy(self, text, what):
        if not text:
            self._api_status.config(text=f"No {what} to copy yet.", fg=YELLOW)
            return
        self.root.clipboard_clear(); self.root.clipboard_append(text); self.root.update()
        self._api_status.config(text=f"{what} copied to clipboard.", fg=GREEN)


    def _api_open(self):
        import webbrowser
        if self._api is None or not self._api.running:
            self._api_toggle()
        if self._api is not None and self._api.running:
            webbrowser.open(f"http://127.0.0.1:{self._api.port}/")


    def _api_genkey(self):
        import secrets
        self.api_token_var.set("avs-" + secrets.token_urlsafe(24))
        note = " Restart the API server to apply it." if self._api is not None and self._api.running else ""
        self._api_status.config(text="New key generated (use Copy key)." + note, fg=YELLOW)


    def _attach_engine(self, ext):
        """Show that the Local API is served by the headless engine, not by this window."""
        base = f"http://127.0.0.1:{ext['api']}/v1"
        self._api_btn.config(text="Stop background engine")
        self._api_status.config(
            text=(f"Running in the background engine (no window, pid {ext['pid']}) - this window is "
                  f"attached to it.\nBase URL: {base}\nClosing this window does not stop the engine."),
            fg=GREEN)
        print(f"[AVS] attached to the background engine (pid {ext['pid']}, API port {ext['api']})",
              flush=True)


    def _api_ensure(self, quiet=True):
        """Start the API if it is not already running."""
        if self._api is None or not self._api.running:
            self._api_toggle(quiet=quiet)


    def _api_stop(self):
        api = getattr(self, "_api", None)
        if api is not None:
            print("[AVS] Local API stopped", flush=True)
            api.stop()
        self._api = None
        try:
            self._api_btn.config(text="Start API server")
            self._api_status.config(text="Stopped", fg=FG_DIM)
        except Exception:
            pass


    def _selftest_open(self):
        """Run the end-to-end self-test (API effects, speech <-> text, MCP, background engine)
        in a window with live PASS / FAIL lines. The lines also go to app.log."""
        if getattr(self, "_st_win", None) is not None and self._st_win.winfo_exists():
            self._st_win.lift()
            return
        import selftest
        top = tk.Toplevel(self.root)
        top.title("Self-test")
        top.configure(bg=BG)
        top.geometry("860x520")
        self._st_win = top
        full_var = tk.BooleanVar(value=False)
        dl_var = tk.BooleanVar(value=False)
        opts = tk.Frame(top, bg=BG); opts.pack(side="top", anchor="w", fill="x", padx=10, pady=(8, 0))
        for var, label in ((full_var, "Full test: every voice engine, file import and captions (takes longer)"),
                           (dl_var, "Also test a fresh download of Kokoro, VCTK and Whisper "
                                    "(about 750 MB, your models are not touched)")):
            tk.Checkbutton(opts, text=label, variable=var, bg=BG, fg=FG, selectcolor=SURFACE,
                           activebackground=BG, activeforeground=FG, font=("Segoe UI", 9),
                           highlightthickness=0, anchor="w").pack(anchor="w")
        # The buttons and status line are packed first, from the bottom: the text box
        # asks for more height than the window has and would otherwise push them out.
        bar = tk.Frame(top, bg=BG); bar.pack(side="bottom", fill="x", padx=10, pady=8)
        state = tk.Label(top, text="", bg=BG, fg=FG_DIM, font=("Segoe UI", 9), anchor="w")
        state.pack(side="bottom", fill="x", padx=10)
        txt = tk.Text(top, bg=SURFACE, fg=FG, font=("TkFixedFont", 9), relief="flat", wrap="word")
        txt.pack(fill="both", expand=True, padx=10, pady=(10, 4))
        for tag, col in (("PASS", GREEN), ("FAIL", RED), ("SKIP", YELLOW)):
            txt.tag_config(tag, foreground=col)

        def out(line):
            print(line, flush=True)

            def add():
                if txt.winfo_exists():
                    tag = next((t for t in ("PASS", "FAIL", "SKIP") if f"[{t}]" in line), "")
                    txt.insert("end", line + "\n", tag)
                    txt.see("end")
            self.root.after(0, add)

        def finished(rc):
            if not top.winfo_exists():
                return
            again.config(state="normal")
            state.config(text="All checks passed." if rc == 0 else
                         "Some checks failed - see the lines above. 'Copy results' puts them on the clipboard.",
                         fg=GREEN if rc == 0 else RED)

        def start():
            txt.delete("1.0", "end")
            again.config(state="disabled")
            state.config(text="Running... (the first run loads the models; this can take a minute or two)",
                         fg=FG_DIM)
            out("Uses the Local API. If it is off, a temporary background engine is started and stopped again.")

            full = full_var.get()                  # Tk variables are read on the main thread
            downloads_too = ("kokoro", "vctk", "whisper") if dl_var.get() else ()

            keep = whisper_loaded()                # in use before the test: leave it loaded

            def work():
                try:
                    rc = selftest.run(out=out, full=full, reinstall=downloads_too,
                                      models_dir=_MODELS_BASE, whisper=get_whisper_model,
                                      release=None if keep else release_whisper)
                except Exception as e:
                    out(f"  [FAIL] the self-test crashed: {e!r}")
                    rc = 1
                self.root.after(0, lambda: finished(rc))
            threading.Thread(target=work, daemon=True).start()

        def copy():
            self.root.clipboard_clear(); self.root.clipboard_append(txt.get("1.0", "end").strip())
            state.config(text="Results copied.", fg=GREEN)

        again = self._btn(bar, "Run again", start, color=BLUE, padx=10)
        again.pack(side="left")
        self._btn(bar, "Copy results", copy, color=SURFACE, padx=10).pack(side="left", padx=6)
        self._btn(bar, "Open log", self._open_log, color=SURFACE, padx=10).pack(side="left")
        self._btn(bar, "Close", top.destroy, color=SURFACE, padx=10).pack(side="right")
        start()


    def _headless_start(self):
        """Start the engine in a separate process with no window, then attach to it."""
        ext = autostart.headless_probe()
        if ext:
            self._attach_engine(ext)
            return
        if self._api is not None and self._api.running:
            if not messagebox.askyesno(
                    "Background engine",
                    "This window is serving the Local API right now.\n\nMove it to a background "
                    "engine (no window)? The API restarts in a moment."):
                return
            self._api_stop()
        cmd = autostart.launch_command(True, script=appconfig.MAIN_SCRIPT)
        workdir = (os.path.dirname(os.path.abspath(cmd[0])) if getattr(sys, "frozen", False)
                   else os.path.dirname(appconfig.MAIN_SCRIPT))
        kw = {"creationflags": 0x00000008 | 0x00000200} if os.name == "nt" else {"start_new_session": True}
        try:
            subprocess.Popen(cmd, cwd=workdir, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, **kw)
        except OSError as e:
            print(f"[AVS] could not start the background engine: {e!r}", flush=True)
            self._api_status.config(text=f"Could not start the background engine: {e}", fg=RED)
            return
        print(f"[AVS] background engine launched: {' '.join(cmd)}", flush=True)
        self._api_status.config(
            text="Starting the background engine (loading the models can take a moment)...", fg=YELLOW)

        def poll(n=0):
            e = autostart.headless_probe()
            if e:
                self._attach_engine(e)
            elif n >= 90:
                self._api_status.config(text="The background engine did not come up. Open the log "
                                             "(button below) to see why.", fg=RED)
            else:
                self.root.after(1000, lambda: poll(n + 1))
        self.root.after(1500, poll)


    def _mcp_command_copy(self):
        """Put the 'claude mcp add' command for THIS install on the clipboard."""
        import shlex
        if getattr(sys, "frozen", False):
            argv = [os.environ.get("APPIMAGE") or sys.executable, "--mcp"]
        else:
            argv = [sys.executable, os.path.join(os.path.dirname(appconfig.MAIN_SCRIPT),
                                                 "mcp_server.py")]
        quote = subprocess.list2cmdline if sys.platform == "win32" else shlex.join
        cmd = "claude mcp add --scope user audiovane -- " + quote(argv)
        self.root.clipboard_clear(); self.root.clipboard_append(cmd); self.root.update()
        print(f"[AVS] MCP command copied: {cmd}", flush=True)
        self._api_status.config(
            text="Copied. Paste it in a terminal to add Audiovane to Claude Code "
                 "(other MCP clients: use the same command and arguments).", fg=GREEN)


    def _login_mode_apply(self):
        mode = self._login_modes.get(self.login_mode_var.get(), "off")
        try:
            where = autostart.set_login_mode(mode, script=appconfig.MAIN_SCRIPT)
            print(f"[AVS] start at login set to '{mode}' ({where})", flush=True)
            msg = {"off": "Will not start at login.",
                   "window": "Audiovane will open when you log in.",
                   "background": "Audiovane will start hidden at login and run the Local API."}[mode]
            self._api_status.config(text=msg, fg=GREEN)
        except Exception as e:
            print(f"[AVS] start at login failed: {e!r}", flush=True)
            self.login_mode_var.set(next(k for k, v in self._login_modes.items()
                                         if v == autostart.get_login_mode()))
            self._api_status.config(text=f"Could not change start at login: {e}", fg=RED)


    def _open_log(self):
        path = appconfig.APP_LOG_PATH
        if not path or not os.path.exists(path):
            self._api_status.config(text="No log file yet.", fg=YELLOW)
            return
        try:
            if sys.platform == "win32":
                os.startfile(path)
            else:
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path],
                                 env=_ext_env(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as e:
            self._api_status.config(text=f"Could not open the log: {e}  ({path})", fg=RED)


    def _show_window(self):
        """Bring the (possibly hidden) main window to the front."""
        self.root.deiconify()
        self.root.lift()
        try:
            self.root.focus_force()
        except Exception:
            pass
        print("[AVS] window shown", flush=True)
