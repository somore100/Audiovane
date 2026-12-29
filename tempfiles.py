"""Temporary preview WAVs that get cleaned up.

Previews are played from a temp file, so the file can't be deleted right after
synthesis. new_wav() registers each one; cleanup() removes the ones from earlier
previews (called before the next preview and on exit). A file that is still open
(Windows) stays registered and is retried on the next call.
"""
import os
import shutil
import tempfile
import threading

_lock = threading.Lock()
_files = []
_samples = None


def new_sample():
    """An empty .wav for a voice sample: kept, to be played again, until exit."""
    global _samples
    with _lock:
        if _samples is None or not os.path.isdir(_samples):
            _samples = tempfile.mkdtemp(prefix="avs_voices_")
        handle, path = tempfile.mkstemp(suffix=".wav", dir=_samples)
    os.close(handle)
    return path


def remove_samples():
    """Delete all voice samples (on exit)."""
    global _samples
    with _lock:
        if _samples:
            shutil.rmtree(_samples, ignore_errors=True)
            _samples = None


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
