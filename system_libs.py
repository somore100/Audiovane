"""Keep the bundle's libraries away from the system programs a packaged Linux build starts.

A packaged build puts its own folder on LD_LIBRARY_PATH, and every program it starts
inherits that. The system's espeak-ng (needed by VCTK and XTTS) then loads our older
libespeak-ng and dies with "undefined symbol: espeak_ng_SetRandSeed" (exit status 127),
so those voices answer with an internal error. fc-list fails the same way.

Restoring LD_LIBRARY_PATH_ORIG is not enough: the background engine is started by
another copy of the app, so its "original" value is that copy's bundle folder. So every
bundle folder is removed, once, at startup. The running program is not affected (the
dynamic loader read the variable before Python started); only programs started later.
"""
import os
import sys


def _is_bundle(folder, own):
    folder = folder.rstrip("/")
    return (folder.endswith("/_internal") or os.path.realpath(folder) == own
            or os.path.isfile(os.path.join(folder, "base_library.zip")))


def clean(environ, own):
    """Remove bundle folders from the library path in `environ` (`own`: this bundle)."""
    own = os.path.realpath(own) if own else None
    value = environ.get("LD_LIBRARY_PATH_ORIG", environ.get("LD_LIBRARY_PATH", ""))
    kept = os.pathsep.join(d for d in value.split(os.pathsep) if d and not _is_bundle(d, own))
    for name in ("LD_LIBRARY_PATH", "LD_LIBRARY_PATH_ORIG"):
        if kept:
            environ[name] = kept
        else:
            environ.pop(name, None)
    # a copy of the app started from here must set up its own library path again
    environ["PYINSTALLER_RESET_ENVIRONMENT"] = "1"


def clean_if_packaged():
    if getattr(sys, "frozen", False) and sys.platform.startswith("linux"):
        clean(os.environ, getattr(sys, "_MEIPASS", None))
