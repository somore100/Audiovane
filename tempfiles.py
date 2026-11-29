"""Temporary preview WAVs that get cleaned up.

Previews are played from a temp file, so the file can't be deleted right after
synthesis. new_wav() registers each one; cleanup() removes the ones from earlier
previews (called before the next preview and on exit). A file that is still open
(Windows) stays registered and is retried on the next call.
"""
import os
import tempfile
import threading

_lock = threading.Lock()
_files = []


def new_wav():
    """Create an empty temp .wav, remember it, return its path."""
    cleanup()
    f = tempfile.NamedTemporaryFile(prefix="avs_", suffix=".wav", delete=False)
    f.close()
    with _lock:
        _files.append(f.name)
    return f.name


def cleanup():
    """Delete every registered temp file that can be deleted."""
    with _lock:
        left = []
        for p in _files:
            try:
                os.remove(p)
            except FileNotFoundError:
                pass
            except OSError:
                left.append(p)
        _files[:] = left
