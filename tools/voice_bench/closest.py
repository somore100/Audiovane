"""Find the installed voices that sound closest to a recording of you.

    python tools/voice_bench/closest.py RECORDING_OR_DATASET
    options: --engines kokoro,vctk   --top 5   --out DIR

The argument is one audio file, or a dataset folder made by prep.py. Every English
Kokoro and VCTK voice speaks one sentence; each is compared with your recording using
the same speaker-similarity model as score.py. The best ones are copied to the output
folder (1_..., 2_...) so you can listen. This finds a similar ready-made voice; it
does not clone yours.

The first run speaks every voice and takes a while; after that the voice fingerprints
are cached and only your recording is analysed.
"""
import argparse
import glob
import os
import re
import shutil
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, REPO)
import common  # noqa: E402
import score   # noqa: E402

SENTENCE = ("The old lighthouse stood at the edge of the cliff, and every evening "
            "its lamp slowly turned and swept the dark water.")
DATA = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"),
                    "audiovane", "voice_bench")
CHUNK = 10 * common.SR_ANALYSIS      # long recordings are analysed in 10 s pieces


def models_dirs():
    """Where the app keeps its models: the source folder, then the packaged app's."""
    return [os.path.join(REPO, "models"), os.path.join(os.path.dirname(DATA), "models")]


def target_embedding(path):
    """One fingerprint for your voice, from a file or a prep.py dataset."""
    if os.path.isdir(path):
        files = sorted(glob.glob(os.path.join(path, "heldout", "*.wav")) +
                       glob.glob(os.path.join(path, "clips", "*.wav")))
    else:
        files = [path]
    if not files:
        sys.exit(f"no recordings found in {path}")
    parts = []
    for f in files:
        y = common.load_audio(f)
        for i in range(0, len(y), CHUNK):
            piece = y[i:i + CHUNK]
            if len(piece) >= common.SR_ANALYSIS:        # under 1 s says little
                parts.append(score.embed(piece))
    if not parts:
        sys.exit("the recording is too short (need at least one second of speech)")
    return np.mean(parts, axis=0)


def installed_voices(wanted):
    """[(engine_key, spec, voice)] for the English voices of the installed engines."""
    from engines import coqui_vctk, kokoro
    out = []
    for key in wanted:
        module = {"kokoro": kokoro, "vctk": coqui_vctk}[key]
        spec = next((s for s in map(module.build, models_dirs()) if s.is_installed()), None)
        if spec is None:
            print(f"  {key}: not installed, skipped (install it in the app: Models & Setup)")
            continue
        try:
            voices = spec.list_voices()     # VCTK loads its model here
        except Exception as e:              # noqa: BLE001 - e.g. espeak-ng missing
            print(f"  {key}: could not be loaded, skipped ({e})")
            continue
        if key == "kokoro":                 # a* = American, b* = British; the rest can't read English
            voices = [v for v in voices if v[:1] in "ab"]
        else:                               # VCTK lists a few non-speaker ids such as "ED\n"
            voices = [v for v in voices if re.fullmatch(r"p\d+", v.strip())]
        out += [(key, spec, v) for v in voices]
    return out


def voice_embedding(key, spec, voice, cache):
    """(fingerprint, sample wav) for one voice, spoken once and then cached."""
    stem = os.path.join(cache, f"{key}_{voice.strip()}")
    wav, npy = stem + ".wav", stem + ".npy"
    if os.path.isfile(wav) and os.path.isfile(npy):
        return np.load(npy), wav
    fd, tmp = tempfile.mkstemp(suffix=".wav", dir=cache)
    os.close(fd)
    try:
        spec.synthesize(SENTENCE, voice, tmp, "en")
        e = score.embed(common.load_audio(tmp))
        os.replace(tmp, wav)
        np.save(npy, e)
        return e, wav
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("recording", help="an audio file or a prep.py dataset folder")
    ap.add_argument("--engines", default="kokoro,vctk")
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--out", help="where the best samples go (default: voice_bench/closest)")
    a = ap.parse_args()

    wanted = [e.strip() for e in a.engines.split(",") if e.strip()]
    if not set(wanted) <= {"kokoro", "vctk"}:
        ap.error("engines are kokoro and vctk")
    print(f"analysing your recording on {common.device()} ...")
    you = target_embedding(os.path.expanduser(a.recording))

    voices = installed_voices(wanted)
    if not voices:
        sys.exit("no voices to compare with")
    cache = os.path.join(DATA, "voice_cache")
    os.makedirs(cache, exist_ok=True)
    print(f"comparing with {len(voices)} voices ...")
    results = []
    for i, (key, spec, voice) in enumerate(voices, 1):
        try:
            e, wav = voice_embedding(key, spec, voice, cache)
        except Exception as ex:                      # noqa: BLE001 - one bad voice is not fatal
            print(f"  {key}:{voice.strip()} failed: {ex}")
            continue
        results.append((score.cos(you, e), key, voice.strip(), wav))
        if i % 20 == 0:
            print(f"  {i}/{len(voices)}")
    if not results:
        sys.exit("no voice could be generated")
    results.sort(reverse=True)

    out = os.path.expanduser(a.out) if a.out else os.path.join(DATA, "closest")
    os.makedirs(out, exist_ok=True)
    for old in glob.glob(os.path.join(out, "[0-9]*_*.wav")):
        os.remove(old)
    print("\nClosest voices (1.0 would be identical; higher is closer):")
    for n, (sim, key, voice, wav) in enumerate(results[:a.top], 1):
        shutil.copy(wav, os.path.join(out, f"{n}_{key}_{voice}.wav"))
        print(f"  {n}. {key}:{voice:<12s} {sim:.3f}")
    print(f"\nListen to them in {out}")


if __name__ == "__main__":
    main()
