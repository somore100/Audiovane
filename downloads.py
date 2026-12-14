"""Bookkeeping for the Models panel downloads.

Several downloads can run at once, each with its own progress on its own row. Some
must take turns:
  * pip installs: pip is not safe to run twice in one environment.
  * Coqui voices (VCTK, XTTS): Coqui's downloader and our progress hook
    (engines/download_progress.py) both use module-wide state.
Thread-safe and free of Tk, so it can be tested on its own.
"""
import threading
import time

_PIP_LOCK = threading.Lock()
_COQUI_LOCK = threading.Lock()
_OWN_LOCKS = {}
IMPORT_LOCK = threading.Lock()   # first import of the heavy libraries, one thread at a time


def lock_for(key):
    """The lock a download of `key` must hold while it runs."""
    if key.endswith("_pkg"):
        return _PIP_LOCK
    if key in ("vctk", "xtts"):
        return _COQUI_LOCK
    return _OWN_LOCKS.setdefault(key, threading.Lock())


def with_retries(fn, attempts=3, pause=3.0, log=print):
    """Run a download, starting over if the connection dropped or the file arrived
    damaged. Other errors (license, missing package ...) are raised at once."""
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except Exception as e:
            text = str(e).lower()
            network = isinstance(e, OSError) or "checksum" in text or "incomplete" in text
            if not network or attempt == attempts:
                raise
            log(f"[AVS] download interrupted ({type(e).__name__}), "
                f"trying again ({attempt + 1} of {attempts})")
            time.sleep(pause * attempt)


class Tracker:
    def __init__(self):
        self._lock = threading.Lock()
        self._items = {}          # key -> dict(name, running, done, total)
        self.errors = []          # "name: message" from the current batch

    def add(self, key, name):
        """Queue `key`. False if it is already queued or running."""
        with self._lock:
            if key in self._items:
                return False
            if not self._items:
                self.errors = []  # a new batch starts
            self._items[key] = {"name": name, "running": False, "done": 0, "total": 0}
            return True

    def start(self, key):
        with self._lock:
            if key in self._items:
                self._items[key]["running"] = True

    def progress(self, key, done, total, name=None):
        with self._lock:
            item = self._items.get(key)
            if item:
                item.update(running=True, done=done, total=total or 0)
                if name:
                    item["name"] = name

    def finish(self, key, error=None):
        with self._lock:
            item = self._items.pop(key, None)
            if item and error:
                self.errors.append(f"{item['name']}: {error}")

    def active(self, key):
        with self._lock:
            return key in self._items

    def busy(self):
        with self._lock:
            return bool(self._items)

    def keys(self):
        with self._lock:
            return list(self._items)

    @staticmethod
    def _text(item):
        if not item["running"]:
            return "Queued"
        if item["total"]:
            return f"{min(100, int(item['done'] * 100 / item['total']))}%"
        if item["done"]:
            return f"{item['done'] / 1048576:.0f} MB"
        return "Working..."

    def status_text(self, key):
        with self._lock:
            item = self._items.get(key)
            return self._text(item) if item else ""

    def summary(self):
        with self._lock:
            return ", ".join(f"{i['name']} {self._text(i)}" for i in self._items.values())

    def percent(self):
        """Percent for the one shared bar: only when a single download with a known
        size is left. Otherwise None (animated bar), so it never jumps between items."""
        with self._lock:
            if len(self._items) != 1:
                return None
            item = next(iter(self._items.values()))
            if not item["total"]:
                return None
            return min(100, int(item["done"] * 100 / item["total"]))
