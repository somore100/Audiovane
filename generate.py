"""Make speech from the command line, with no window.

    python generate.py --model xtts --voice jamal "i love cookies!"
    python generate.py --model:qwen3 --voice:Ryan --say "furious" "I told you not to touch it."
    python generate.py --list

A voice of your own (XTTS only): put jamal.wav in Documents/Audiovane/voices, or give
the path of any recording as the voice.
"""
import argparse
import os
import re
import shutil
import sys

ENGINES = ("kokoro", "vctk", "xtts", "qwen3")


def split_colons(argv):
    """`--model:xtts` means the same as `--model=xtts`."""
    out = []
    for i, arg in enumerate(argv):
        if arg == "--":
            return out + argv[i:]
        out.append(re.sub(r"^(--[a-z]+):", r"\1=", arg))
    return out


def parse(argv):
    p = argparse.ArgumentParser(prog="generate.py", description="Make speech without the window.")
    p.add_argument("text", nargs="*", help="what to say (- reads it from standard input)")
    p.add_argument("--model", choices=ENGINES, help="default: the engine that has the voice")
    p.add_argument("--voice", help="a voice name from --list, or a recording to clone (XTTS)")
    p.add_argument("--say", help="how to say it, for Qwen3: \"terrified whisper\"")
    p.add_argument("--language", help="for XTTS and Qwen3, e.g. en")
    p.add_argument("--speed", type=float, default=1.0)
    p.add_argument("--pitch", type=float, default=0.0, help="semitones")
    p.add_argument("--volume", type=float, default=1.0)
    p.add_argument("--out", help="WAV file to write (default: a new file in your output folder)")
    p.add_argument("--list", action="store_true", help="show the installed voices")
    return p.parse_args(split_colons(list(argv)))


def own_recording(voice, voices_dir):
    """The recording `voice` stands for, or None."""
    if not voice:
        return None
    for path in (voice, os.path.join(voices_dir, voice), os.path.join(voices_dir, voice + ".wav")):
        path = os.path.expanduser(path)
        if os.path.splitext(path)[1] and os.path.isfile(path):
            return os.path.abspath(path)
    return None


def pick(voices, model, voice):
    """(engine, voice id) from the installed voices. Raises ValueError."""
    if voice and ":" in voice and voice.split(":", 1)[0] in ENGINES:
        model, voice = voice.split(":", 1)
    pool = [v for v in voices if not model or v["engine"] == model]
    if not pool:
        raise ValueError(f"{model or 'No speech engine'} is not installed. "
                         "Download it in Models & Setup.")
    if not voice:
        return pool[0]["engine"], None
    want = voice.lower()
    for v in pool:
        # VCTK voices are numbers with a name in the label
        if want in (str(v["voice"]).lower(), v["label"].lower(), v["label"].split()[0].lower()):
            return v["engine"], v["voice"]
    raise ValueError(f"There is no voice called '{voice}'. See: python generate.py --list")


def new_file(folder):
    """Take the next free ai_voiceN.wav, the same names Save Audio uses."""
    n = 1
    while True:
        path = os.path.join(folder, f"ai_voice{n}.wav")
        try:
            open(path, "xb").close()
            return path
        except FileExistsError:
            n += 1


def run(a):
    text = " ".join(a.text).strip()
    if text == "-":
        text = sys.stdin.read().strip()
    if not a.list and not text:
        raise ValueError('Nothing to say. Example: python generate.py "i love cookies!"')

    from api_backend import _ApiBackend
    from prefs import _default_out_folder, _prefs_load
    backend = _ApiBackend()

    if a.list:
        for v in backend.voices():
            if not a.model or v["engine"] == a.model:
                print(f"{v['engine']:<7} {v['voice']}")
        return

    folder = _prefs_load().get("last_folder") or _default_out_folder()
    recording = own_recording(a.voice, os.path.join(_default_out_folder(), "voices"))
    if recording:
        if a.model not in (None, "xtts"):
            raise ValueError("Only XTTS can copy a voice from a recording: use --model xtts")
        engine, voice = "xtts", None
    else:
        engine, voice = pick(backend.voices(), a.model, a.voice)
    if a.say and engine != "qwen3":
        print(f"Note: --say only works with qwen3; {engine} ignores it.", file=sys.stderr)

    if not a.out:
        os.makedirs(folder, exist_ok=True)      # fail now, not after the model has run

    if recording:
        made = backend.clone(text, recording, a.language, a.speed, a.pitch, a.volume)
    else:
        made = backend.tts(text, engine, voice, a.language, a.speed, a.pitch, a.volume, 0.0,
                           style=a.say)
    # the name is taken only now, so a failed run leaves no empty file
    out = os.path.abspath(os.path.expanduser(a.out)) if a.out else new_file(folder)
    shutil.move(made, out)
    print(out)


def main(argv=None):
    a = parse(sys.argv[1:] if argv is None else argv)
    try:
        run(a)
    except KeyboardInterrupt:
        return 130
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
