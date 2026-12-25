"""The soundboard's data and sound making, without any window code.

A "pad" is one button: either a phrase spoken by a voice, or a sound file of the
user's own, each with its own preset, pitch and speed.
"""
import hashlib
import json
import os
import shutil

import voice_presets

SPEECH, FILE = "speech", "file"
ENGINES = {"Kokoro": "kokoro", "VCTK": "vctk", "XTTS-v2": "xtts"}

_FIELDS = {"name": "", "type": SPEECH, "text": "", "engine": "kokoro", "voice": "",
           "path": "", "preset": voice_presets.NONE, "pitch": 0.0, "speed": 1.0, "bass": 0.0,
           "echo": 0.0, "echo_ms": 250.0}


def new_pad(**values):
    """A pad with every field present and sane, whatever `values` holds."""
    pad = dict(_FIELDS)
    for key, default in _FIELDS.items():
        v = values.get(key, default)
        if isinstance(default, float):
            try:
                v = float(v)
            except (TypeError, ValueError):
                v = default
        elif not isinstance(v, str):
            v = default
        pad[key] = v
    pad["pitch"] = min(max(pad["pitch"], -12.0), 12.0)
    pad["speed"] = min(max(pad["speed"], 0.5), 2.0)
    pad["bass"] = min(max(pad["bass"], -12.0), 12.0)
    pad["echo"] = min(max(pad["echo"], 0.0), 1.0)
    pad["echo_ms"] = min(max(pad["echo_ms"], voice_presets.ECHO_MS_MIN), voice_presets.ECHO_MS_MAX)
    if pad["type"] not in (SPEECH, FILE):
        pad["type"] = SPEECH
    if pad["preset"] not in voice_presets.PRESETS:
        pad["preset"] = voice_presets.NONE
    return pad


def default_pads():
    def pad(name, text, voice, preset):
        return new_pad(name=name, text=text, voice=voice, preset=preset,
                       pitch=voice_presets.preset_pitch(preset))
    return [
        pad("Hello", "Hello everyone!", "af_heart", voice_presets.NONE),
        pad("Titan", "I have arrived.", "am_adam", "Titan (huge and deep)"),
        pad("Iceberg", "Iceberg, right ahead!", "bm_george", "Titanic (1912 radio)"),
        pad("Robot", "Beep boop. Task failed successfully.", "am_adam", "Robot"),
        pad("Chipmunk", "Wait for me!", "af_heart", "Chipmunk"),
        pad("Megaphone", "Attention please. Snacks are now available.", "am_adam", "Megaphone"),
    ]


def load(path):
    """The saved pads. A missing file gives the defaults; an empty list stays empty."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return [new_pad(**d) for d in data if isinstance(d, dict)]
    except FileNotFoundError:
        return default_pads()
    except Exception as e:
        print(f"[AVS] soundboard: could not read {path}: {e}", flush=True)
        try:                                # keep what was there before it gets overwritten
            shutil.copyfile(path, path + ".bad")
        except OSError:
            pass
        return default_pads()


def save(path, pads):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(pads, f, indent=1)
    os.replace(tmp, path)


def cache_name(pad):
    """File name that changes whenever anything that changes the sound does."""
    key = [pad[k] for k in _FIELDS if k != "name"]
    if pad["type"] == FILE:
        try:
            st = os.stat(pad["path"])
            key += [st.st_mtime, st.st_size]
        except OSError:
            pass
    return hashlib.sha1(json.dumps(key).encode()).hexdigest() + ".wav"


def render(pad, cache_dir, synth):
    """Make the pad's sound, or return it from the cache. `synth(engine, voice,
    text, out_path)` speaks a phrase. Returns the WAV's path."""
    out = os.path.join(cache_dir, cache_name(pad))
    if os.path.exists(out):
        return out
    part = out[:-4] + ".part.wav"
    try:
        if pad["type"] == FILE:
            if not os.path.isfile(pad["path"]):
                raise RuntimeError(f"Sound file not found: {pad['path'] or '(none chosen)'}")
            import soundfile as sf
            y, sr = sf.read(pad["path"], dtype="float32", always_2d=True)
            sf.write(part, y.mean(axis=1), sr, subtype="PCM_16")
        else:
            if not pad["text"].strip():
                raise RuntimeError("This button has no text to speak.")
            synth(pad["engine"], pad["voice"], pad["text"].strip(), part)
        if abs(pad["speed"] - 1.0) >= 0.01 or abs(pad["pitch"]) >= 0.05:
            import audio_fx
            audio_fx.apply_fx(part, pad["speed"], pad["pitch"])
        voice_presets.apply_file(part, pad["preset"])
        if abs(pad["bass"]) >= 0.05:            # after the preset, which may cut the lows
            import audio_fx
            audio_fx.apply_bass(part, pad["bass"])
        voice_presets.apply_echo(part, pad["echo"], pad["echo_ms"])
        os.replace(part, out)
    finally:
        if os.path.exists(part):
            os.remove(part)
    return out
