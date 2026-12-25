"""Microphone handling without any window code: picking a device, DC removal,
stopping a listen() in progress, and a real "can we open it?" check."""

# ──────────────────────────────────────────────────────────────
#  AUTO-DETECT MICROPHONE
# ──────────────────────────────────────────────────────────────
def auto_detect_mic(mic_list):
    keywords   = ["microphone","mic","headset","webcam","usb audio","realtek","input"]
    anti_words = ["output","speaker","hdmi","virtual","stereo mix","loopback"]
    best_idx, best_score = 0, -1
    for i, name in enumerate(mic_list):
        n = name.lower()
        if any(a in n for a in anti_words): continue
        score = sum(k in n for k in keywords)
        if score > best_score: best_score = score; best_idx = i
    return best_idx

# ──────────────────────────────────────────────────────────────
#  SAFE INPUT DEVICES (skip PortAudio's JACK host API)
#  PortAudio's JACK backend overruns a 2048-byte ring-buffer copy in
#  the pipewire-jack callback thread (confirmed under valgrind), which
#  corrupts the heap and later aborts in an unrelated malloc().
# ──────────────────────────────────────────────────────────────
def _pa_is_jack(pa, dev):
    try:
        return "jack" in pa.get_host_api_info_by_index(dev["hostApi"])["name"].lower()
    except Exception:
        return False

def safe_input_devices():
    """[(portaudio_index, name), ...] for input devices, JACK excluded."""
    import pyaudio
    pa = pyaudio.PyAudio()
    try:
        out = []
        for i in range(pa.get_device_count()):
            d = pa.get_device_info_by_index(i)
            if d.get("maxInputChannels", 0) > 0 and not _pa_is_jack(pa, d):
                out.append((i, d["name"]))
        return out
    finally:
        pa.terminate()

def safe_default_input_index(pa):
    """Default input index, or a non-JACK fallback if the default is JACK."""
    cands = []
    for i in range(pa.get_device_count()):
        d = pa.get_device_info_by_index(i)
        if d.get("maxInputChannels", 0) > 0 and not _pa_is_jack(pa, d):
            cands.append((i, d["name"].lower()))
    # Session-level devices follow the desktop's chosen source AND its mute
    # state; raw hw: devices (e.g. an unplugged headphone-jack input) don't.
    for key in ("pipewire", "pulse"):
        for i, n in cands:
            if n == key:
                return i
    try:
        d = pa.get_default_input_device_info()
        if not _pa_is_jack(pa, d):
            return d["index"]
    except Exception:
        pass
    for i, n in cands:
        if n == "default":
            return i
    if cands:
        return cands[0][0]
    raise OSError("No non-JACK input device found")

def resolve_input_index(pa, mic):
    """Resolve a mic selection to a CURRENT non-JACK PortAudio index.

    `mic` is None (system default), a (pa_index, name) tuple as stored in
    mics_real, a bare int, or a bare name. The stored index is only trusted
    if the device at that index still has the same name; otherwise we look
    the name up again (PortAudio indices shift between enumerations).
    Returns (index, name). Raises RuntimeError if the device is gone.
    """
    def _ok(i):
        d = pa.get_device_info_by_index(i)
        return d.get("maxInputChannels", 0) > 0 and not _pa_is_jack(pa, d)

    if mic is None:
        i = safe_default_input_index(pa)
        return i, pa.get_device_info_by_index(i)["name"]

    if isinstance(mic, tuple):
        idx, name = mic
    elif isinstance(mic, int):
        idx, name = mic, None
    else:
        idx, name = None, str(mic)

    n = pa.get_device_count()
    if idx is not None and 0 <= idx < n and _ok(idx):
        d = pa.get_device_info_by_index(idx)
        if name is None or d["name"] == name:
            return idx, d["name"]
    if name is not None:
        for i in range(n):
            if _ok(i) and pa.get_device_info_by_index(i)["name"] == name:
                return i, name
    raise RuntimeError(
        f"The selected microphone ({name or idx}) is no longer available. "
        "Pick a microphone from the dropdown again (or use System Default).")

_MIC_LEVEL = [0.0]      # latest mic RMS (DC removed), read by the mini-mode bars


class _DCBlockStream:
    """Proxy for sr.Microphone.stream: subtracts a slowly tracked DC offset.

    SpeechRecognition's energy detector uses the RMS of the raw samples, so a
    constant offset (e.g. 9500) swamps speech and no phrase is ever detected.
    A per-chunk exponential mean estimate removes the offset (and its slow
    drift) while leaving speech untouched. Harmless on mics with no offset.
    """
    def __init__(self, inner, alpha=0.1):
        self._inner = inner
        self._alpha = alpha
        self._dc = None

    def read(self, size):
        import numpy as np
        data = self._inner.read(size)
        a = np.frombuffer(data[: len(data) - (len(data) % 2)], dtype=np.int16)
        if a.size == 0:
            return data
        m = float(a.mean())
        self._dc = m if self._dc is None else (1 - self._alpha) * self._dc + self._alpha * m
        out = np.clip(a.astype(np.float32) - self._dc, -32768, 32767).astype(np.int16)
        _MIC_LEVEL[0] = float(np.sqrt(np.mean(np.square(out.astype(np.float32)))))
        return out.tobytes()

    def __getattr__(self, name):          # close(), pyaudio_stream, ...
        return getattr(self._inner, name)


class _ListenStopped(Exception):
    """Stop was pressed while listen() was waiting or capturing."""


class _StoppableStream:
    """Proxy for the microphone stream. SpeechRecognition's listen() has no way to be
    cancelled, so the next read after should_stop() turns true raises _ListenStopped."""
    def __init__(self, inner, should_stop):
        self._inner = inner
        self._should_stop = should_stop

    def read(self, size):
        if self._should_stop():
            raise _ListenStopped()
        return self._inner.read(size)

    def __getattr__(self, name):          # close(), pyaudio_stream, ...
        return getattr(self._inner, name)

def _probe_mic_level(source, skip=0.2, measure=0.5):
    """Read ~0.7s from an open sr.Microphone; return (rms, peak) of the last 0.5s."""
    import array, math
    per = source.CHUNK / float(source.SAMPLE_RATE)
    for _ in range(max(1, int(skip / per))):
        source.stream.read(source.CHUNK)
    buf = b"".join(source.stream.read(source.CHUNK)
                   for _ in range(max(1, int(measure / per))))
    a = array.array("h")
    a.frombytes(buf[: len(buf) - (len(buf) % 2)])
    if not a:
        return 0.0, 0
    return math.sqrt(sum(x * x for x in a) / len(a)), max(abs(x) for x in a)

def check_mic_access():
    """Actually try to open the default input device.
    Returns (ok: bool, message: str)."""
    try:
        import pyaudio
        pa = pyaudio.PyAudio()
        try:
            info = pa.get_device_info_by_index(safe_default_input_index(pa))
        except Exception:
            pa.terminate()
            return False, "No microphone detected on this system."
        try:
            # Use the device's own native rate rather than forcing
            # 16000 - some ALSA devices reject that exact rate
            # (paInvalidSampleRate) even though they work fine at their
            # own default, and everything downstream resamples anyway.
            native_rate = int(info.get("defaultSampleRate") or 16000)
            stream = pa.open(format=pyaudio.paInt16, channels=1, rate=native_rate,
                              input=True, frames_per_buffer=1024,
                              input_device_index=info["index"])
            stream.stop_stream()
            stream.close()
            pa.terminate()
            return True, "Microphone access granted"
        except Exception as e:
            pa.terminate()
            return False, str(e)
    except Exception as e:
        return False, f"Microphone check failed: {e}"
