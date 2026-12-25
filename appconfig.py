"""Model paths, the TTS engine registry, and the values the entry point fills in.

Importing this creates the models folder and sets the espeak / license variables,
so the entry point imports it only after its eager torch / TTS imports.
"""
import os
import sys

import legacy

# Filled in at startup by the entry point. No module can import the entry point
# to ask for these: that would run the whole app a second time.
MAIN_SCRIPT = None      # its full path (start at login, background engine, MCP command)
APP_LOG_PATH = None     # shown by "Open log"
MIC_NOTE = ""           # the hint under the microphone row

# ──────────────────────────────────────────────────────────────
#  MODEL PATHS
# ──────────────────────────────────────────────────────────────
if getattr(sys, 'frozen', False):
    _BASE = os.path.dirname(sys.executable)
else:
    _BASE = os.path.dirname(os.path.realpath(__file__))

def _user_data_dir():
    return legacy.migrate_dir(_user_data_dir_raw())

def _user_data_dir_raw():
    """Cross-platform writable location for models/config when running frozen.
    Windows: %APPDATA%\\Audiovane
    macOS:   ~/Library/Application Support/Audiovane
    Linux:   $XDG_DATA_HOME/Audiovane  (falls back to ~/.local/share)
    This matters because a frozen build's own folder can be read-only
    (Program Files without admin, a mounted AppImage, a signed .app bundle)."""
    if sys.platform == "win32":
        base = os.environ.get('APPDATA') or os.path.expanduser('~')
        return os.path.join(base, 'Audiovane')
    elif sys.platform == "darwin":
        return os.path.expanduser('~/Library/Application Support/Audiovane')
    else:
        base = os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share')
        return os.path.join(base, 'Audiovane')

if getattr(sys, 'frozen', False):
    _MODELS_BASE = os.path.join(_user_data_dir(), 'models')
else:
    _MODELS_BASE = os.path.join(_BASE, 'models')
os.makedirs(_MODELS_BASE, exist_ok=True)

# Set espeak path if bundled with app (Windows installer bundles it)
_ESPEAK_PATH = os.path.join(_BASE, "espeak")
if os.path.isdir(_ESPEAK_PATH):
    os.environ["PHONEMIZER_ESPEAK_PATH"] = _ESPEAK_PATH
    os.environ["ESPEAK_DATA_PATH"]       = os.path.join(_ESPEAK_PATH, "espeak-ng-data")
# VCTK/XTTS's own local-vs-cache path resolution now lives inside their
# engine modules (engines/coqui_vctk.py, engines/coqui_xtts.py), each
# given _MODELS_BASE via TTS_ENGINES = get_tts_engines(_MODELS_BASE) below.
WHISPER_MODEL_DIR = os.path.join(_MODELS_BASE, "whisper")
VOSK_MODEL_DIR    = os.path.join(_MODELS_BASE, "vosk")


# ──────────────────────────────────────────────────────────────
#  TTS ENGINE REGISTRY
# ──────────────────────────────────────────────────────────────
# All pluggable TTS engines (VCTK, XTTS-v2 today; Piper/Kokoro/Fish
# Speech/MeloTTS/ChatTTS as they're added) live in the engines/ package
# and register themselves here. The Models table, Check All/Download
# Missing flow, and per-engine license dialogs all drive off this
# dict instead of hardcoding engine names/paths - see engines/registry.py
# for how to add a new engine.
from engines.registry import get_tts_engines
TTS_ENGINES = get_tts_engines(_MODELS_BASE)


# ──────────────────────────────────────────────────────────────
#  PER-ENGINE LICENSE (TOS) HANDLING
# ──────────────────────────────────────────────────────────────
# Some engines (XTTS-v2's CPML today) require explicit license
# agreement before their first download. Coqui's own download code
# blocks on a terminal input() call to get that agreement, which is
# fatal from a background thread (no stdin to read) and from a packaged
# app with no terminal at all - see engines/coqui_xtts.py's docstring.
# This shows a real GUI dialog instead, driven by whatever engine.
# requires_tos/tos_title/tos_text says, so it automatically covers any
# future engine that also needs a license click-through.
def _engine_tos_marker(key):
    return os.path.join(_MODELS_BASE, f".{key}_tos_agreed")


def _engine_tos_already_agreed(key):
    spec = TTS_ENGINES.get(key)
    if not spec or not spec.requires_tos:
        return True
    return os.path.isfile(_engine_tos_marker(key))


def _apply_agreed_tos_env_vars():
    # Coqui-specific escape hatch: XTTS's tos_agreed() short-circuits to
    # True (skipping its own input() prompt) if COQUI_TOS_AGREED == "1".
    # Other engines may need their own env vars/markers when added.
    if os.path.isfile(_engine_tos_marker("xtts")):
        os.environ["COQUI_TOS_AGREED"] = "1"


# Apply immediately at import time (main thread, before any background
# thread or TTS import), so a returning user never sees the dialog again.
_apply_agreed_tos_env_vars()
