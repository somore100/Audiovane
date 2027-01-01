"""Bigger ups and downs in the tone and volume of finished speech (numpy only).

Used for voices without word control (Kokoro shapes each word itself, see
delivery.py). It moves the pitch period by period, so the length and the voice
stay the same. Volume: what the voice already says louder gets louder still,
and what it says softly gets a little softer. Only sound with a pitch is
raised: turning up breath and hiss makes them stand out.
"""
import os

import numpy as np

# ---- bigger pitch swings ---------------------------------------------------

_HOP_S, _FRAME_S = 0.01, 0.04
_FMIN, _FMAX = 60.0, 450.0
_PHRASE_STEPS = (2.0, -1.5, 1.0, -2.0, 2.5, -1.0)      # semitones, one per phrase

# ---- bigger volume swings --------------------------------------------------

_SWING = 0.8                    # at full amount, 5 dB above usual becomes 9 dB
_LIFT_DB, _DROP_DB = 5.0, 3.0   # the most a moment is raised or lowered
_PAUSE_DB = 30.0                # this far under usual is a pause: left alone


def pitch_track(y, sr):
    """The pitch in Hz every 10 ms; 0 where there is none."""
    hop, size = int(sr * _HOP_S), int(sr * _FRAME_S)
    count = 1 + len(y) // hop
    padded = np.concatenate([np.zeros(size // 2), y, np.zeros(size + hop)])
    frames = np.lib.stride_tricks.sliding_window_view(padded, size)[::hop][:count]
    lag_lo, lag_hi = int(sr / _FMAX), int(sr / _FMIN)
    f0 = np.zeros(len(frames))
    loud = 0.0
    for start in range(0, len(frames), 512):            # in groups, to save memory
        part = frames[start:start + 512]
        part = part - part.mean(axis=1, keepdims=True)
        spec = np.fft.rfft(part, 2 * size, axis=1)
        ac = np.fft.irfft(np.abs(spec) ** 2, axis=1)[:, :lag_hi + 2]
        ac = ac / (size - np.arange(lag_hi + 2))
        rms = np.sqrt(np.maximum(ac[:, 0], 0.0))
        norm = ac / np.maximum(ac[:, :1], 1e-12)
        loud = max(loud, float(rms.max(initial=0.0)))
        for k, row in enumerate(norm):
            if rms[k] < max(0.004, 0.04 * loud):
                continue
            mid = row[lag_lo:lag_hi + 1]
            peaks = np.nonzero((mid >= row[lag_lo - 1:lag_hi]) & (mid > row[lag_lo + 1:lag_hi + 2]))[0]
            if not peaks.size or mid[peaks].max() < 0.5:
                continue
            lag = lag_lo + peaks[mid[peaks] >= 0.9 * mid[peaks].max()][0]   # not the octave below
            a, b, c = row[lag - 1], row[lag], row[lag + 1]
            shift = 0.5 * (a - c) / (a - 2 * b + c) if a - 2 * b + c else 0.0
            f0[start + k] = sr / (lag + shift)
    smooth = f0.copy()
    for k in np.nonzero(f0)[0]:                         # drop single wrong frames
        near = f0[max(k - 2, 0):k + 3]
        smooth[k] = np.median(near[near > 0])
    return smooth


def _runs(mask):
    edges = np.flatnonzero(np.diff(np.concatenate([[0], mask.astype(np.int8), [0]])))
    return zip(edges[::2], edges[1::2])


def _repitch(y, sr, f0, ratio):
    """Pitch-synchronous overlap-add: f0 and ratio are per 10 ms frame."""
    hop = int(sr * _HOP_S)
    out = y.copy()
    last = len(f0) - 1
    for a, b in _runs(f0 > 0):
        start, end = a * hop, min(b * hop, len(y))
        if b - a < 3 or np.all(np.abs(ratio[a:b] - 1.0) < 0.005):
            continue

        def period(at):
            return sr / f0[min(max(int(at) // hop, a), b - 1, last)]

        sign = 1.0 if np.max(y[start:end]) >= -np.min(y[start:end]) else -1.0
        first = start + int(np.argmax(sign * y[start:start + int(period(start))]))
        marks = [first]
        while True:
            t = period(marks[-1])
            lo, hi = marks[-1] + int(0.75 * t), marks[-1] + int(1.25 * t) + 1
            if hi >= end:
                break
            marks.append(lo + int(np.argmax(sign * y[lo:hi])))
        if len(marks) < 3:
            continue
        marks = np.array(marks)
        pad = int(sr / _FMIN) + 1
        x = np.concatenate([np.zeros(pad), y, np.zeros(pad)])
        acc, weight = np.zeros(len(x)), np.zeros(len(x))
        at = float(marks[0])
        while at <= marks[-1]:
            near = marks[np.argmin(np.abs(marks - at))]
            t = int(round(period(near)))
            window = np.hanning(2 * t + 1)
            to, source = int(round(at)) + pad - t, near + pad - t
            acc[to:to + 2 * t + 1] += window * x[source:source + 2 * t + 1]
            weight[to:to + 2 * t + 1] += window
            at += t / ratio[min(int(at) // hop, last)]
        lo, hi = marks[0], marks[-1]
        new = acc[lo + pad:hi + pad] / np.maximum(weight[lo + pad:hi + pad], 0.5)
        fade = min(int(0.008 * sr), (hi - lo) // 2)
        mix = np.ones(hi - lo)
        if fade:
            mix[:fade] = np.linspace(0, 1, fade)
            mix[-fade:] = np.linspace(1, 0, fade)
        out[lo:hi] = mix * new + (1 - mix) * y[lo:hi]
    return out


class Widener:
    """Pitch swings made bigger, one stretch of audio after another."""
    def __init__(self, sr, amount):
        self.sr = sr
        self.amount = min(max(float(amount), 0.0), 1.0)
        self.base = None                # the speaker's usual pitch, from the first stretch
        self.phrase = 0
        self.level = None               # and usual loudness, in dB

    def swing(self, y, f0=None):
        """Louder moments louder, softer ones softer, about a word at a time."""
        hop = max(int(self.sr * _HOP_S), 1)
        count = -(-len(y) // hop)
        power = np.array([np.mean(y[i * hop:(i + 1) * hop] ** 2) for i in range(count)])
        window = np.ones(15) / 15                                   # 150 ms
        db = 10 * np.log10(np.convolve(np.pad(power, 7, mode="edge"), window, mode="valid") + 1e-12)
        speech = db > max(db.max() - _PAUSE_DB, -60.0)
        if not speech.any():
            return y
        if self.level is None:
            self.level = float(np.median(db[speech]))
        off = db - self.level
        if f0 is None:
            f0 = pitch_track(y, self.sr)
        voiced = np.resize(np.asarray(f0) > 0, count).astype(float)
        voiced = np.clip(2 * np.convolve(np.pad(voiced, 7, mode="edge"), window, mode="valid"), 0.0, 1.0)
        gain = np.clip(_SWING * off, -_DROP_DB, _LIFT_DB) * np.clip((off + _PAUSE_DB) / 10, 0.0, 1.0)
        gain = np.where(gain > 0, gain * voiced, gain)
        gain = np.convolve(np.pad(self.amount * gain, 7, mode="edge"), window, mode="valid")
        out = y * 10 ** (np.interp(np.arange(len(y)), np.arange(count) * hop + hop / 2, gain) / 20)
        over = np.abs(out) > 0.85                                   # soft limit: no clipping
        return np.where(over, np.sign(out) * (0.85 + 0.14 * np.tanh((np.abs(out) - 0.85) / 0.14)), out)

    def process(self, y):
        y = np.asarray(y, dtype=np.float64)
        if self.amount < 0.01 or len(y) < int(self.sr * 0.2):
            return y
        f0 = pitch_track(y, self.sr)
        voiced = f0 > 0
        if not voiced.any():                    # a whisper has no pitch, but has volume
            return self.swing(y, f0)
        if self.base is None:
            self.base = float(np.median(f0[voiced]))
        move = np.zeros(len(f0))
        move[voiced] = 0.9 * self.amount * 12 * np.log2(f0[voiced] / self.base)

        # phrases are voiced stretches with no pause of 150 ms or more
        hop = int(self.sr * _HOP_S)
        level = np.array([np.abs(y[i * hop:(i + 1) * hop]).max(initial=0.0) for i in range(len(f0))])
        quiet = level < 0.03 * level.max()
        start = 0
        breaks = [(a, b) for a, b in _runs(quiet) if b - a >= 15] + [(len(f0), len(f0))]
        for a, b in breaks:
            if voiced[start:a].any():
                move[start:a] += self.amount * _PHRASE_STEPS[self.phrase % len(_PHRASE_STEPS)]
                self.phrase += 1
            start = b

        move = np.clip(move, -7.0, 7.0)
        move = np.convolve(move, np.ones(5) / 5, mode="same")
        ratio = 2 ** (move / 12)
        ratio[voiced] = np.clip(ratio[voiced] * f0[voiced], _FMIN + 5, _FMAX - 10) / f0[voiced]
        return self.swing(_repitch(y, self.sr, f0, ratio), f0)


def apply_file(path, amount):
    """Widen the pitch and volume swings of the WAV at `path`. Works in stretches of about
    half a minute, cut where it is quiet: a long text makes hours of audio."""
    if float(amount) < 0.01:
        return
    import soundfile as sf
    part = path + ".expr"
    try:
        with sf.SoundFile(path) as src:
            sr = src.samplerate
            wide = Widener(sr, amount)
            with sf.SoundFile(part, "w", sr, 1, subtype="PCM_16", format="WAV") as dst:
                def put(x):
                    dst.write(np.clip(wide.process(x), -1.0, 1.0))

                held = np.zeros(0)
                for block in src.blocks(blocksize=5 * sr, dtype="float32", always_2d=True):
                    held = np.concatenate([held, block.mean(axis=1)])
                    while len(held) >= 30 * sr:
                        tenth = sr // 10
                        cut = min(range(20 * sr, 30 * sr - tenth, tenth),
                                  key=lambda i: np.sum(held[i:i + tenth] ** 2)) + tenth // 2
                        put(held[:cut])
                        held = held[cut:]
                if len(held):
                    put(held)
        os.replace(part, path)
    finally:
        if os.path.exists(part):
            os.remove(part)
