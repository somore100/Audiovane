"""Per-user files (settings.json, prefs.json), the default folders and "Open folder"."""
import json
import os
import subprocess
import sys

import dialogs
import legacy

# ──────────────────────────────────────────────────────────────
#  PERSISTENT CONFIG
# ──────────────────────────────────────────────────────────────
LAST_FOLDER     = ""  # overridden by prefs.json (updates on browse)
SAVED_FAVORITES = ['Adam', 'Emma', 'Ivy']  # default; overridden by prefs.json

# ──────────────────────────────────────────────────────────────
#  PREFS (folder, favourites)
# ──────────────────────────────────────────────────────────────
def _settings_path():
    """Per-user settings file (JSON) - never inside the app folder, so it
    survives updates and works in the packaged builds."""
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(legacy.migrate_dir(os.path.join(base, "Audiovane")), "settings.json")

def _prefs_path():
    return os.path.join(os.path.dirname(_settings_path()), "prefs.json")

def _prefs_load():
    try:
        with open(_prefs_path(), "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}

def _prefs_set(key, value):
    """Small separate file for output folder + favourites (the main settings
    file is rewritten wholesale from the UI variables)."""
    try:
        d = _prefs_load(); d[key] = value
        path = _prefs_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        # prefs.json holds the API key: owner-only from the first byte (no-op on Windows)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f: json.dump(d, f, indent=1)
        os.replace(tmp, path)
    except Exception: pass

def _default_out_folder():
    """Where generated speech goes until the user picks a folder: Documents/Audiovane on every OS
    (the MCP server uses the same place)."""
    return os.path.join(os.path.expanduser("~"), "Documents", "Audiovane")

def _default_rec_folder():
    """Where 'Save recording' puts microphone recordings unless the user picks another folder."""
    return os.path.join(_default_out_folder(), "Recordings")

def _open_folder(path):
    """Show a folder in the system file manager (created if it does not exist yet).
    Returns an error message, or None on success."""
    try:
        path = os.path.abspath(os.path.expanduser(str(path or "").strip()))
        os.makedirs(path, exist_ok=True)
        if sys.platform.startswith("win"):
            os.startfile(path)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             env=dialogs.system_env())
        return None
    except Exception as e:
        return f"Could not open the folder: {e}"

def persist_folder(v):    _prefs_set("last_folder", v)
def persist_favorites(v): _prefs_set("favorites", sorted(v))

_P = _prefs_load()
if isinstance(_P.get("last_folder"), str): LAST_FOLDER = _P["last_folder"]
if isinstance(_P.get("favorites"), list):  SAVED_FAVORITES = [str(x) for x in _P["favorites"]]
