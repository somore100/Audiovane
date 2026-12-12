"""The desktop's own folder chooser.

Tk's chooser is native on Windows and macOS but not on Linux, where it is a bare
list. On Linux this uses zenity (GNOME and most desktops) or kdialog (KDE) and
falls back to Tk when neither is installed.
"""
import os
import shutil
import subprocess
import sys
import threading

_open = False      # one chooser at a time


def system_env():
    """Environment for starting system programs. A packaged build points
    LD_LIBRARY_PATH at its bundled libraries, which breaks them."""
    env = dict(os.environ)
    if getattr(sys, "frozen", False) and sys.platform.startswith("linux"):
        original = env.pop("LD_LIBRARY_PATH_ORIG", None)
        if original is None:
            env.pop("LD_LIBRARY_PATH", None)
        else:
            env["LD_LIBRARY_PATH"] = original
    return env


def folder_command(initial, title, which=shutil.which, desktop=None):
    """The command for the system chooser, or None to use Tk's."""
    if not sys.platform.startswith("linux"):
        return None
    start = initial if initial and os.path.isdir(initial) else os.path.expanduser("~")
    desktop = (os.environ.get("XDG_CURRENT_DESKTOP", "") if desktop is None else desktop).upper()
    commands = {
        "zenity": ["--file-selection", "--directory", f"--title={title}",
                   f"--filename={os.path.join(start, '')}"],
        "kdialog": ["--title", title, "--getexistingdirectory", start],
    }
    order = ["kdialog", "zenity"] if "KDE" in desktop else ["zenity", "kdialog"]
    for name in order:
        path = which(name)
        if path:
            return [path] + commands[name]
    return None


def pick_folder(root, initial, title, done):
    """Ask for a folder and call done(path) on the Tk thread if one was chosen.

    The system chooser runs on a worker thread so the window keeps repainting.
    """
    global _open
    from tkinter import filedialog

    def ask_tk():
        path = filedialog.askdirectory(initialdir=initial or os.path.expanduser("~"),
                                       title=title)
        if path:
            done(path)

    command = folder_command(initial, title)
    if command is None:
        ask_tk()
        return
    if _open:
        return
    _open = True

    def run():
        global _open
        try:
            r = subprocess.run(command, capture_output=True, text=True, env=system_env())
            code, path = r.returncode, r.stdout.strip()
        except OSError:
            code, path = -1, ""
        finally:
            _open = False
        if code == 0 and path:
            root.after(0, lambda: done(path))
        elif code not in (0, 1):          # 1 is "cancelled"; anything else failed
            root.after(0, ask_tk)

    threading.Thread(target=run, daemon=True).start()
