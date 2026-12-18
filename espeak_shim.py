"""Let VCTK and XTTS use the system's espeak-ng from inside a Linux AppImage.

The voices call the `espeak-ng` program. A packaged build points LD_LIBRARY_PATH at its
own libraries, including an espeak-ng library that is older than most systems' one, so
the system program fails ("undefined symbol: espeak_ng_SetRandSeed", exit status 127)
and VCTK answers with an internal error.

install() puts a one-line program called `espeak-ng` first on PATH. It restores the
original library path and starts the real program, so nothing else in the app changes.
"""
import os
import shutil
import stat
import sys

NAME = "espeak-ng"


def script(real):
    return ("#!/bin/sh\n"
            "# written by Audiovane: run the system's espeak-ng without the bundled libraries\n"
            'if [ -n "${LD_LIBRARY_PATH_ORIG+x}" ]; then export LD_LIBRARY_PATH="$LD_LIBRARY_PATH_ORIG"\n'
            "else unset LD_LIBRARY_PATH; fi\n"
            f'exec "{real}" "$@"\n')


def install(folder, path=None):
    """Create the program in `folder` and put it first on PATH. Returns the real
    espeak-ng it runs, or None when there is none to run."""
    real = shutil.which(NAME, path=path)
    if not real:
        return None
    os.makedirs(folder, exist_ok=True)
    mine = os.path.join(folder, NAME)
    if os.path.realpath(real) == os.path.realpath(mine):
        return None                                  # we found our own copy
    text = script(real)
    try:
        with open(mine, encoding="utf-8") as f:
            current = f.read()
    except OSError:
        current = None
    if current != text:
        tmp = mine + ".new"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, os.stat(tmp).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        os.replace(tmp, mine)
    os.environ["PATH"] = folder + os.pathsep + os.environ.get("PATH", "")
    return real


def install_if_packaged(folder):
    """Called at startup: only a packaged Linux build needs this."""
    if getattr(sys, "frozen", False) and sys.platform.startswith("linux"):
        try:
            return install(folder)
        except OSError as e:
            print(f"[AVS] could not set up the espeak-ng helper: {e!r}", flush=True)
    return None
