import os
import sys

# MCP mode: `Audiovane --mcp` is an MCP server on stdin/stdout. It must run
# before anything else loads (the libraries below print banners that would corrupt
# the protocol, and the AI models take seconds to import).
if "--mcp" in sys.argv[1:]:
    import mcp_server
    mcp_server.main()
    sys.exit(0)

# Packaged Linux build: programs we start (espeak-ng, ffmpeg ...) must use the system's libraries.
import system_libs
system_libs.clean_if_packaged()

from version import APP_VERSION, FULL as _FULL_VERSION
print(f"Audiovane {_FULL_VERSION}", flush=True)          # which build is this? (never in --mcp mode)
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

# Self-test mode: `Audiovane --selftest` checks the Local API and MCP server end to
# end and exits with 0 (all passed) or 1. Like --mcp it runs before anything heavy loads.
_FULL_TEST = any(a in sys.argv[1:] for a in ("--full", "--reinstall", "--download-check"))
if "--selftest" in sys.argv[1:] and not _FULL_TEST:
    import selftest
    sys.exit(selftest.main())
# The full test uses the models in this process, so it starts further down, once the
# same library setup the window relies on has run.

# `Audiovane --check-bundle`: load every bundled data file (CI runs this on builds).
if "--check-bundle" in sys.argv[1:]:
    import bundle_check
    sys.exit(bundle_check.main())

# ── AppImage: find the host's ALSA plugins (pipewire/pulse) ────────────────
_ALSA_PLUGIN_MISSING = False
if sys.platform.startswith("linux") and getattr(sys, "frozen", False) \
        and not os.environ.get("ALSA_PLUGIN_DIR"):
    _alsa_dirs = ["/usr/lib64/alsa-lib", "/usr/lib/x86_64-linux-gnu/alsa-lib",
                  "/usr/lib/alsa-lib", "/usr/lib/aarch64-linux-gnu/alsa-lib"]
    _alsa_hit = [d for d in _alsa_dirs
                 if os.path.isfile(os.path.join(d, "libasound_module_pcm_pipewire.so"))
                 or os.path.isfile(os.path.join(d, "libasound_module_pcm_pulse.so"))]
    if _alsa_hit:
        os.environ["ALSA_PLUGIN_DIR"] = _alsa_hit[0]
    else:
        _ALSA_PLUGIN_MISSING = True
_MIC_NOTE = "Don't forget to choose the right microphone!"
if _ALSA_PLUGIN_MISSING:
    _MIC_NOTE += ("\nNo PipeWire/PulseAudio ALSA plugin found - if the mic doesn't "
                  "work, install 'pipewire-alsa' (Fedora: sudo dnf install pipewire-alsa)")

# ──────────────────────────────────────────────────────────────
#  SSL CA-BUNDLE FIX (source runs fine, packaged builds don't)
# ──────────────────────────────────────────────────────────────
# Confirmed by testing: running from source, Python's ssl module finds
# a valid CA bundle on its own (via the OS store) and every HTTPS call
# - Whisper model download, Google Translate, Vosk/XTTS model fetches -
# works. Once frozen by PyInstaller, that automatic lookup can come up
# empty (the frozen interpreter has no meaningful path to search), so
# every one of those same calls fails with CERTIFICATE_VERIFY_FAILED
# even though nothing is wrong with the network. Explicitly pointing
# SSL_CERT_FILE at certifi's bundled cacert.pem fixes this - PyInstaller
# already bundles certifi's data via its own built-in hook (certifi is
# a transitive dependency of requests/huggingface_hub either way), so
# this is just telling Python's ssl module where to look for it. Setting
# it this early, before urllib/requests/ssl ever open a connection, and
# via setdefault() so it never overrides a cert file the user already
# configured, makes this a no-op when running from source too.
try:
    import certifi
    os.environ.setdefault("SSL_CERT_FILE", certifi.where())
    os.environ.setdefault("REQUESTS_CA_BUNDLE", certifi.where())
except Exception as _e:
    print(f"[AVS] Warning: could not set up certifi CA bundle: {_e}")

import model_lock
import downloads
import tkinter as tk
from tkinter import messagebox, ttk
import speech_recognition      # noqa: F401  (loaded before torch, like pygame)
import pygame

# ──────────────────────────────────────────────────────────────
#  EAGER TORCH IMPORT (must happen on the main thread, before any
#  background threads exist)
# ──────────────────────────────────────────────────────────────
# torch is only ever imported lazily elsewhere in this app (inside
# functions, when actually needed for TTS/whisper work). But several
# background threads (e.g. the startup model-check thread) end up being
# the FIRST thing to trigger `import torch` if we don't force it here.
# Under PyInstaller's frozen import machinery, a nested submodule import
# of torch racing across threads can leave torch partially initialized
# in one thread's view, crashing with:
#   AttributeError: partially initialized module 'torch' has no
#   attribute 'autograd' (most likely due to a circular import)
# Importing torch once here, synchronously, on the main thread, before
# any thread is spawned, guarantees it's fully cached in sys.modules
# first — every later `import torch` anywhere is then just a cheap
# dict lookup, not real module execution, so there's nothing left to race.
try:
    import torch          # noqa: F401
    import torch.autograd  # noqa: F401
except Exception as _e:
    print(f"[AVS] Warning: eager torch import failed: {_e}")

# ──────────────────────────────────────────────────────────────
#  EAGER TTS IMPORT (same reasoning as torch above)
# ──────────────────────────────────────────────────────────────
# TTS is never imported at module scope anywhere else — every
# `from TTS.api import TTS` lives inside the engines/coqui_vctk.py and
# engines/coqui_xtts.py modules' download()/_get_instance() functions,
# and every one of those only ever runs on a background thread
# (Preview/Save/download all use threading.Thread).
# So the very first import of TTS under PyInstaller's frozen importer
# happened on a background thread, hitting the same class of race as
# the torch bug above — except for TTS it surfaces as:
#   KeyError: 'TTS'
# raised from importlib._bootstrap_external._get_parent_path(), because
# TTS's own _NamespacePath machinery does sys.modules['TTS'] mid-import
# and finds it not yet registered. Importing it here, synchronously, on
# the main thread before any thread exists, fixes it the same way.
try:
    import TTS              # noqa: F401
    from TTS.api import TTS as _TTS_api  # noqa: F401
except Exception as _e:
    print(f"[AVS] Warning: eager TTS import failed: {_e}")

# Model paths, the TTS engine registry (engines/) and the license variables.
import appconfig
appconfig.MAIN_SCRIPT = os.path.abspath(__file__)
appconfig.MIC_NOTE = _MIC_NOTE

if "--selftest" in sys.argv[1:]:           # --full / --reinstall / --download-check
    import selftest
    sys.exit(selftest.main(models_dir=appconfig._MODELS_BASE))

# Everything from here on may load the speech libraries (speech_models.py).
import applog
import autostart
from api_backend import _ApiBackend
from prefs import SAVED_FAVORITES, _prefs_load, _prefs_path, _settings_path
from theme import BG, BORDER, CARD, CYAN, FG, FG_DIM, GREEN, BLUE, ORANGE, PURPLE, RED, SURFACE
from ui.api_panel import ApiPanelMixin
from ui.captions_tab import CaptionsTabMixin
from ui.effects import EffectsMixin
from ui.microphone import MicMixin
from ui.models_panel import ModelsPanelMixin
from ui.settings import SettingsMixin
from ui.soundboard import SoundboardMixin
from ui.stt_tab import STTTabMixin
from ui.translator_tab import TranslatorTabMixin
from ui.tts_tab import TTSTabMixin
from ui.voice_changer import VoiceChangerMixin
from ui.vosk_panel import VoskPanelMixin
from ui.widgets import ScrollableFrame, WidgetsMixin
from virtual_mic import VirtualMicMixin

APP_NAME    = "Audiovane"
SUPPORT_EMAIL = "support.somore100@gmail.com"
# Relay web app that forwards feedback to SUPPORT_EMAIL (same Google Apps Script relay as
# Arrows of War; see RELAY_APPS_SCRIPT in feedback.py). It can only receive reports and holds
# no password, so shipping the URL is fine. Env var overrides; set empty to use the mail app.
FEEDBACK_ENDPOINT = os.environ.get(
    "AVS_FEEDBACK_ENDPOINT",
    "https://script.google.com/macros/s/AKfycbzhF5zd0GIdYDt6hThcgUukw7gIwyeHoXqZRydS8o87d5DWmEArAc2N64_T_ZcFqEye/exec")


# ──────────────────────────────────────────────────────────────
#  MAIN APP  (the panels are mixins, one module each in ui/)
# ──────────────────────────────────────────────────────────────
class AIApp(WidgetsMixin, SettingsMixin, MicMixin, EffectsMixin, ModelsPanelMixin,
            VoskPanelMixin, TTSTabMixin, STTTabMixin, CaptionsTabMixin, TranslatorTabMixin,
            VoiceChangerMixin, SoundboardMixin, VirtualMicMixin, ApiPanelMixin):
    def __init__(self, root):
        self.root = root
        root.title("Audiovane")
        root.geometry("820x920")
        root.configure(bg=BG)
        root.resizable(True, True)
        self._mic_allowed = False
        # Tracks whether a model download is actively running in a
        # background thread, so we can warn before the user closes the
        # app mid-download - closing kills the (daemon) download thread
        # instantly with no resume, leaving a partial/empty model folder
        # behind that looked like it was "installed" (see _do_check_models
        # size-based fix for why that's now caught, but prevention here
        # is better than detecting it after the fact).
        self._downloads = downloads.Tracker()
        self._dl_spinning = False
        root.protocol("WM_DELETE_WINDOW", self._on_close_request)

        style = ttk.Style(); style.theme_use("clam")
        style.configure("TCombobox",
                        fieldbackground=SURFACE, background=SURFACE,
                        foreground=FG, selectbackground=SURFACE,
                        selectforeground=FG, arrowcolor=FG)
        style.map("TCombobox", fieldbackground=[("readonly", SURFACE), ("disabled", CARD), ("!disabled", SURFACE)],
                  foreground=[("disabled", FG_DIM)])
        style.configure("TCheckbutton", background=CARD, foreground=FG)
        style.map("TCheckbutton", background=[("active",CARD)], foreground=[("active",FG)])
        style.configure("Vertical.TScrollbar",
                        background=SURFACE, troughcolor=CARD,
                        bordercolor=CARD, arrowcolor=FG_DIM, relief="flat")
        for name, col in [("Loading",BLUE),("Trans",ORANGE),("XTTS",PURPLE)]:
            style.configure(f"{name}.Horizontal.TProgressbar",
                            troughcolor=SURFACE, background=col,
                            bordercolor=SURFACE, lightcolor=col,
                            darkcolor=col, relief="flat")

        pygame.mixer.init()
        self.favorites    = set(SAVED_FAVORITES)
        self.preview_temp = None
        self.fav_btn      = None
        self.fav_status   = None
        self.is_listening = False

        self._scroller = ScrollableFrame(root)
        self._scroller.pack(fill="both", expand=True)
        self._inner = self._scroller.inner

        self._build_models_frame()
        self._build_tts_frame()
        self._build_stt_frame()
        self._build_captions_frame()
        self._build_translator_frame()
        self._build_voice_changer_frame()
        self._build_soundboard_frame()
        self._build_api_frame()
        self._build_footer()
        try:
            self._settings_load()
        except Exception as e:
            print(f"[AVS] could not restore settings: {e}")

        root.after(150, lambda: self._scroller.bind_all_mousewheel(self._inner))
        root.after(400, self._request_mic_permission)

    def _on_close_request(self):
        if self._downloads.busy():
            proceed = messagebox.askyesno(
                "Download in progress",
                "A model download is still running. Closing now will "
                "cancel it and leave an incomplete model folder that "
                "you'll need to re-download from scratch.\n\n"
                "Close anyway?")
            if not proceed:
                return
        self._settings_save()
        self._cancel_speech_jobs()      # a long Preview / Save must not delay closing
        try:
            self._api_stop()
        except Exception:
            pass
        self._sb_close()
        self._vmic_destroy()
        self.root.destroy()

    def _build_footer(self):
        f = tk.Frame(self._inner, bg=BG); f.pack(fill="x", padx=10, pady=(4,14))
        tk.Label(f, text="made by domore100", bg=BG, fg=FG_DIM,
                 font=("Segoe UI",8)).pack(side="right", padx=(0,2))
        tk.Label(f, text=f"v{APP_VERSION}  |", bg=BG, fg=BORDER,
                 font=("Segoe UI",8)).pack(side="right", padx=(0,4))
        self._btn(f, "Leave Feedback", self.open_feedback, color=SURFACE,
                  padx=10, pady=3).pack(side="left")

    def open_feedback(self):
        import feedback
        feedback.open_feedback(
            self.root, APP_NAME, APP_VERSION, SUPPORT_EMAIL,
            colors={"bg": BG, "card": CARD, "surface": SURFACE, "border": BORDER,
                    "fg": FG, "dim": FG_DIM, "accent": CYAN, "good": GREEN, "bad": RED},
            endpoint=FEEDBACK_ENDPOINT or None)


if __name__ == "__main__":
    appconfig.APP_LOG_PATH = applog.setup(os.path.join(os.path.dirname(_settings_path()), "app.log"))
    _argv = sys.argv[1:]
    if autostart.BACKGROUND_FLAG in _argv or any(f in _argv for f in autostart.LEGACY_FLAGS):
        # Headless engine: the Local API with no window (see headless.py)
        import headless
        _pr = _prefs_load()
        try:
            _port = int(_pr.get("api_port", 8765))
        except (TypeError, ValueError):
            _port = 8765
        import api_server
        _allow = bool(_pr.get("api_allow_no_key", False))
        _tok = str(_pr.get("api_token", "")).strip()
        if not _tok and not _allow:
            _tok = api_server.ensure_token(_prefs_path())
        _rc = headless.run(_ApiBackend(None), _port, _tok, allow_no_key=_allow)
        model_lock.exit_now(_rc)
    _hold = {}
    _state, _inst = autostart.claim_instance(
        lambda: _hold.get("app") and _hold["root"].after(0, _hold["app"]._show_window))
    if _state == "running":
        print("[AVS] already running - asked it to show its window; exiting", flush=True)
        sys.exit(0)
    root = tk.Tk()
    app  = AIApp(root)
    _hold.update(root=root, app=app)
    root.mainloop()
    model_lock.exit_now(0)   # skip interpreter teardown: avoids SIGABRT from live worker threads
