"""Ready-made voice characters (numpy only), for live audio and for finished files.

A preset is a pitch shift plus a small chain of effects. The pitch is applied by
whoever owns the pitch control (the live shifter, or audio_fx for files); the
chain here does the rest and keeps its state between blocks:

    fx = Effect("Robot", sample_rate)
    out = fx.process(block)          # mono float32, same length
"""
import numpy as np

NONE = "None"

# name: (pitch in semitones, [effect steps])
PRESETS = {
    NONE:                   (0.0, []),
    "Titan (huge and deep)": (-7.0, [("band", 40, 4500), ("echo", 0.055, 0.35, 0.45), ("drive", 2.0)]),
    "Titanic (1912 radio)":  (0.0, [("wobble", 0.9, 0.0025), ("band", 450, 2600), ("drive", 3.0),
                                    ("gain", 1.5), ("crackle",)]),
    "Chipmunk":              (8.0, []),
    "Monster":               (-10.0, [("ring", 32, 0.5), ("echo", 0.03, 0.3, 0.3), ("gain", 1.3)]),
    "Robot":                 (0.0, [("ring", 55, 0.9), ("echo", 0.012, 0.5, 0.6), ("gain", 1.3)]),
    "Alien":                 (4.0, [("wobble", 7.0, 0.0015), ("ring", 140, 0.35)]),
    "Telephone":             (0.0, [("band", 300, 3400), ("drive", 2.0)]),
    "Megaphone":             (0.0, [("band", 500, 4000), ("drive", 6.0), ("gain", 1.6)]),
    "Underwater":            (0.0, [("wobble", 3.0, 0.004), ("band", 0, 700), ("gain", 1.6)]),
    "Cave":                  (0.0, [("echo", 0.21, 0.45, 0.5), ("echo", 0.083, 0.35, 0.3)]),
    "Harp (ringing)":        (0.0, [("harp",)]),
}
PRESET_NAMES = list(PRESETS)


def preset_pitch(name):
    return PRESETS.get(name, PRESETS[NONE])[0]


class _Band:
    """Band-pass (low-pass when lo is 0): a windowed-sinc filter."""
    TAPS = 511

    def __init__(self, sr, lo, hi):
        n = np.arange(self.TAPS) - (self.TAPS - 1) / 2.0

        def lowpass(f):
            f = min(f, 0.45 * sr) / sr
            h = 2 * f * np.sinc(2 * f * n) * np.hamming(self.TAPS)
            return h / h.sum()

        self.h = lowpass(hi) - (lowpass(lo) if lo else 0.0)
        self.hist = np.zeros(self.TAPS - 1)

    def __call__(self, x):
        full = np.concatenate([self.hist, x])
        self.hist = full[-(self.TAPS - 1):]
        return np.convolve(full, self.h, mode="valid")


class _Echo:
    def __init__(self, sr, delay_s, feedback, mix):
        self.line = np.zeros(max(1, int(sr * delay_s)))
        self.fb, self.mix = feedback, mix

    def __call__(self, x):
        out = np.empty_like(x)
        d = len(self.line)
        for i in range(0, len(x), d):           # never longer than the delay line
            seg = x[i:i + d]
            old = self.line[:len(seg)]
            out[i:i + d] = seg + self.mix * old
            self.line = np.concatenate([self.line[len(seg):], seg + self.fb * old])
        return out


class _Harp:
    """The voice sets four tuned "strings" ringing (a chord), like the singing
    tone of feedback, but one that always dies away."""
    def __init__(self, sr):
        self.strings = [_Echo(sr, 1.0 / hz, 0.93, 0.93) for hz in (262.0, 330.0, 392.0, 523.0)]

    def __call__(self, x):
        return 0.5 * x + 0.12 * sum(string(x) - x for string in self.strings)


class _Ring:
    """Multiply by a low tone: the metallic robot sound."""
    def __init__(self, sr, freq, mix):
        self.step = 2 * np.pi * freq / sr
        self.mix = mix
        self.phase = 0.0

    def __call__(self, x):
        ph = self.phase + self.step * np.arange(len(x))
        self.phase = (self.phase + self.step * len(x)) % (2 * np.pi)
        return x * (1.0 - self.mix + self.mix * np.sin(ph))


class _Wobble:
    """A slowly moving delay, which bends the pitch up and down."""
    def __init__(self, sr, rate_hz, depth_s):
        self.depth = depth_s * sr
        self.step = 2 * np.pi * rate_hz / sr
        self.hist = np.zeros(int(2 * self.depth) + 4)
        self.phase = 0.0

    def __call__(self, x):
        full = np.concatenate([self.hist, x])
        ph = self.phase + self.step * np.arange(len(x))
        self.phase = (self.phase + self.step * len(x)) % (2 * np.pi)
        pos = len(self.hist) + np.arange(len(x)) - (self.depth * (1.0 + np.sin(ph)) + 1.0)
        self.hist = full[-len(self.hist):]
        return np.interp(pos, np.arange(len(full)), full)


class _Drive:
    def __init__(self, sr, amount):
        self.amount = amount

    def __call__(self, x):
        return np.tanh(x * self.amount) * (1.5 / self.amount)


class _Gain:
    def __init__(self, sr, gain):
        self.gain = gain

    def __call__(self, x):
        return x * self.gain


class _Crackle:
    """Old-record hiss and clicks, only while somebody is speaking: a call would
    otherwise get a constant noise."""
    def __init__(self, sr):
        self.sr = sr
        self.hold = 0
        self.rng = np.random.default_rng(1912)

    def __call__(self, x):
        if len(x) and np.sqrt(np.mean(x * x)) > 0.01:
            self.hold = int(0.4 * self.sr)
        if self.hold <= 0:
            return x
        self.hold -= len(x)
        hiss = self.rng.normal(0.0, 0.005, len(x))
        clicks = (self.rng.random(len(x)) < 0.0004) * self.rng.uniform(-0.12, 0.12, len(x))
        return x + hiss + clicks


_STEPS = {"band": _Band, "echo": _Echo, "ring": _Ring, "wobble": _Wobble,
          "drive": _Drive, "gain": _Gain, "crackle": _Crackle, "harp": _Harp}


class Effect:
    def __init__(self, name, sample_rate):
        self.name = name if name in PRESETS else NONE
        self.steps = [_STEPS[s[0]](sample_rate, *s[1:]) for s in PRESETS[self.name][1]]

    def process(self, block):
        x = np.asarray(block, dtype=np.float64)
        for step in self.steps:
            x = step(x)
        return x.astype(np.float32)


ECHO_MS_MIN, ECHO_MS_MAX = 40.0, 600.0


class LiveEcho:
    """The adjustable echo: `amount` 0..1, `gap_ms` between repeats. Every repeat
    is quieter than the one before, so it cannot run away like real feedback."""
    def __init__(self, sample_rate):
        self.sr = sample_rate
        self._echo, self._gap = None, None

    def process(self, block, amount, gap_ms):
        amount = min(max(float(amount), 0.0), 1.0)
        if amount < 0.01:
            self._echo = None
            return block
        gap = min(max(float(gap_ms), ECHO_MS_MIN), ECHO_MS_MAX)
        if self._echo is None or gap != self._gap:
            self._echo, self._gap = _Echo(self.sr, gap / 1000.0, 0.0, 0.0), gap
        self._echo.fb, self._echo.mix = 0.75 * amount, 0.8 * amount
        return self._echo(np.asarray(block, dtype=np.float64)).astype(np.float32)


def apply_echo(path, amount, gap_ms):
    """Add the echo to the WAV at `path`, room for the repeats included. Works
    block by block: a long text makes hours of audio."""
    if float(amount) < 0.01:
        return
    import os
    import soundfile as sf
    part = path + ".echo"
    try:
        with sf.SoundFile(path) as src:
            sr = src.samplerate
            echo = LiveEcho(sr)

            def cook(x):
                y = echo.process(x, amount, gap_ms)
                over = np.abs(y) > 0.9                  # soft limit: no clipping
                return np.where(over, np.sign(y) * (0.9 + 0.1 * np.tanh((np.abs(y) - 0.9) / 0.1)), y)

            with sf.SoundFile(part, "w", sr, 1, subtype="PCM_16", format="WAV") as dst:
                for block in src.blocks(blocksize=65536, dtype="float32", always_2d=True):
                    dst.write(cook(block.mean(axis=1)))
                gap = min(max(float(gap_ms), ECHO_MS_MIN), ECHO_MS_MAX) / 1000.0
                repeats = np.ceil(np.log(0.03) / np.log(0.75 * min(float(amount), 1.0)))
                tail = min(max(repeats, 1.0) * gap, 3.0)
                dst.write(cook(np.zeros(int(sr * tail), dtype=np.float32)))
        os.replace(part, path)
    finally:
        if os.path.exists(part):
            os.remove(part)


def apply_array(y, sr, name):
    """The effect chain (not the pitch) over a whole recording, with room for echoes."""
    fx = Effect(name, sr)
    y = np.asarray(y, dtype=np.float32)
    if not fx.steps or not y.size:
        return y
    tail = int(sr * 1.0) if any(isinstance(s, (_Echo, _Harp)) for s in fx.steps) else int(sr * 0.05)
    x = np.concatenate([y, np.zeros(tail, dtype=np.float32)])
    out = np.concatenate([fx.process(x[i:i + 4096]) for i in range(0, len(x), 4096)])
    loud = np.nonzero(np.abs(out) > 0.004)[0]           # cut the silent part of the tail
    out = out[:max(len(y), int(loud[-1]) + 1 if loud.size else 0)]
    peak = float(np.max(np.abs(out)))
    return out * (0.98 / peak) if peak > 0.98 else out


def apply_file(path, name):
    """Rewrite the WAV at `path` with the preset's effect chain."""
    if not PRESETS.get(name, PRESETS[NONE])[1]:
        return
    import soundfile as sf
    y, sr = sf.read(path, dtype="float32", always_2d=True)
    sf.write(path, apply_array(y.mean(axis=1), sr, name), sr, subtype="PCM_16")
