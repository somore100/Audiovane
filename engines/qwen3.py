"""Qwen3-TTS engine: nine preset voices that follow a spoken-style instruction
("furious, shouting", "whisper, sarcastic").

Optional. It needs the packages in requirements-qwen3.txt and a ~4.5 GB model
that is only downloaded when asked for in Models & Setup. An NVIDIA GPU is
strongly recommended: on the CPU it works but is very slow.
"""
import glob
import importlib.metadata
import importlib.util
import os
import shlex
import shutil
import sys
import urllib.request
import wave

import numpy as np

import delivery
import hardware
from .base import EngineSpec
from .kokoro import split_text

MODEL_REPO = "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice"
REVISION = "0c0e3051f131929182e2c023b9537f8b1c68adfe"   # pinned: the sizes below are its files
_FILES = {                       # name: size in bytes
    "config.json": 4908,
    "generation_config.json": 245,
    "merges.txt": 1671839,
    "model.safetensors": 3833402552,
    "preprocessor_config.json": 127,
    "speech_tokenizer/config.json": 2336,
    "speech_tokenizer/configuration.json": 76,
    "speech_tokenizer/model.safetensors": 682293092,
    "speech_tokenizer/preprocessor_config.json": 234,
    "tokenizer_config.json": 7344,
    "vocab.json": 2776833,
}

# name: (gender, description) - from the model card. The first one is the default.
SPEAKERS = {
    "Ryan": ("M", "English male, dynamic, strong rhythm"),
    "Aiden": ("M", "American male, sunny, clear"),
    "Vivian": ("F", "Chinese female, bright, a bit edgy"),
    "Serena": ("F", "Chinese female, warm, gentle"),
    "Uncle_Fu": ("M", "Chinese male, older, low and mellow"),
    "Dylan": ("M", "Beijing male, youthful, clear"),
    "Eric": ("M", "Chengdu male, lively, husky"),
    "Ono_Anna": ("F", "Japanese female, playful, light"),
    "Sohee": ("F", "Korean female, warm, emotional"),
}
DEFAULT_VOICE = "Ryan"

LANGUAGES = {"en": "English", "zh": "Chinese", "ja": "Japanese", "ko": "Korean",
             "de": "German", "fr": "French", "es": "Spanish", "it": "Italian",
             "pt": "Portuguese", "ru": "Russian"}

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SETUP_HELP = "Run this in a terminal, then restart Audiovane:"
VENV_HELP = ("The venv in this folder already has it, but Audiovane was started with another "
             "Python. Nothing to install: close Audiovane and start it like this:")
BUILD_HELP = ("This can't be added to a downloaded build of Audiovane. To use it, run Audiovane "
              "from source: follow \"Run from source\", then \"Optional: Qwen3-TTS\", on the "
              "project page:")
SOURCE_URL = "https://github.com/somore100/Audiovane#run-from-source"


def setup_command(python=None, app_dir=APP_DIR, windows=None):
    """Adds the packages to the Python the app is running on, from any folder.

    Naming that Python in full means there is no environment to activate, and
    the packages cannot land in another copy's venv."""
    python = python or sys.executable
    windows = os.name == "nt" if windows is None else windows
    req = os.path.join(app_dir, "requirements-qwen3.txt")
    if windows:                                   # PowerShell
        def quote(s):
            return "'" + s.replace("'", "''") + "'"
        pip = f"& {quote(python.replace('pythonw.exe', 'python.exe'))} -m pip install"
        return f"{pip} -r {quote(req)}\n{pip} --no-deps qwen-tts==0.1.1"
    pip = f"{shlex.quote(python)} -m pip install"
    return f"{pip} -r {shlex.quote(req)} && {pip} --no-deps qwen-tts==0.1.1"


def venv_command(app_dir=APP_DIR, windows=None, prefix=None):
    """How to start Audiovane from its own venv, if that already has Qwen3-TTS
    and this run is not using it (started with a plain `python3`). Else None."""
    windows = os.name == "nt" if windows is None else windows
    prefix = os.path.realpath(prefix or sys.prefix)
    for name in ("venv", ".venv"):
        root = os.path.join(app_dir, name)
        python = os.path.join(root, "Scripts", "python.exe") if windows else os.path.join(root, "bin", "python")
        packages = (os.path.join("Lib", "site-packages") if windows
                    else os.path.join("lib", "python*", "site-packages"))
        if (os.path.realpath(root) == prefix or not os.path.isfile(python)
                or not glob.glob(os.path.join(glob.escape(root), packages, "qwen_tts"))):
            continue
        script = os.path.join(app_dir, "main.py")
        if windows:                               # PowerShell
            return "& " + " ".join("'" + s.replace("'", "''") + "'" for s in (python, script))
        return f"{shlex.quote(python)} {shlex.quote(script)}"
    return None


_instance = None


def problem():
    """Why this installation cannot run Qwen3-TTS, or None. Cheap: imports nothing heavy."""
    if importlib.util.find_spec("qwen_tts") is None:
        return "The qwen-tts package is not installed."
    try:
        version = importlib.metadata.version("transformers")
        major, minor, patch = (int(p) for p in version.split("+")[0].split(".")[:3])
    except (importlib.metadata.PackageNotFoundError, ValueError):
        return "The transformers package is missing or has an unknown version."
    if not (4, 57, 3) <= (major, minor, patch) < (5, 0, 0):
        return f"transformers {version} is installed; Qwen3-TTS needs 4.57.3."
    return None


def _size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return -1


def files_present(folder):
    return all(_size(os.path.join(folder, n)) == s for n, s in _FILES.items())


def _fetch(url, dest, size, progress):
    """Download url to dest, carrying on from a partial file if there is one."""
    tmp = dest + ".part"
    have = max(_size(tmp), 0)
    if have > size:
        os.remove(tmp)
        have = 0
    if have < size:
        headers = {"User-Agent": "Audiovane"}
        if have:
            headers["Range"] = f"bytes={have}-"
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
            if r.status != 206:          # the server sent the whole file again
                have = 0
            with open(tmp, "ab" if have else "wb") as f:
                while True:
                    block = r.read(256 * 1024)
                    if not block:
                        break
                    f.write(block)
                    have += len(block)
                    progress(have)
    if have != size:
        if have > size:
            os.remove(tmp)
        raise RuntimeError(f"{os.path.basename(dest)}: download incomplete ({have} of {size} bytes)")
    os.replace(tmp, dest)       # only a finished file gets the real name


def _load(folder):
    """Load the model: in full if it fits on the graphics card, else a smaller copy
    of the same files (8 or 4 bit). All of them follow "How to say it"."""
    import torch
    from qwen_tts import Qwen3TTSModel
    if not torch.cuda.is_available():
        print("[AVS] loading Qwen3-TTS on the CPU (slow)")
        return Qwen3TTSModel.from_pretrained(folder, device_map="cpu", dtype=torch.float32)
    free = torch.cuda.mem_get_info()[0]
    can_shrink = importlib.util.find_spec("bitsandbytes") is not None
    sizes = [16, 8, 4] if can_shrink else [16]
    if can_shrink:
        sizes = sizes[sizes.index(hardware.qwen_bits(free) or 4):]
    for bits in sizes:
        options = {"device_map": "cuda:0", "dtype": torch.bfloat16}
        if bits < 16:
            from transformers import BitsAndBytesConfig
            # Stay exact: the output layers, and the parts that turn codes into sound.
            keep = ["lm_head", "codec_head", "encoder", "decoder"]
            options["quantization_config"] = (
                BitsAndBytesConfig(load_in_8bit=True, llm_int8_skip_modules=keep) if bits == 8 else
                BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                   bnb_4bit_compute_dtype=torch.bfloat16,
                                   llm_int8_skip_modules=keep))
        print(f"[AVS] loading Qwen3-TTS on the GPU, {bits}-bit ({free / hardware.GB:.1f} GB free)")
        try:
            return Qwen3TTSModel.from_pretrained(folder, **options)
        except torch.cuda.OutOfMemoryError:
            print(f"[AVS] the {bits}-bit copy does not fit")
        torch.cuda.empty_cache()             # outside "except": the failed load is released
    hint = ("" if can_shrink else
            " Installing bitsandbytes lets Audiovane load a smaller copy.")
    raise RuntimeError("Not enough free graphics memory for Qwen3-TTS. Close programs that "
                       "use the card, or use a Kokoro voice." + hint)


def build(models_base):
    folder = os.path.join(models_base, "qwen3")

    def is_installed():
        return files_present(folder) and problem() is None

    def download(progress_cb=None):
        os.makedirs(folder, exist_ok=True)
        total = sum(_FILES.values())
        wanted = {n: s for n, s in _FILES.items() if _size(os.path.join(folder, n)) != s}
        missing = sum(s - max(_size(os.path.join(folder, n) + ".part"), 0) for n, s in wanted.items())
        free = shutil.disk_usage(folder).free
        if missing > free:
            raise RuntimeError(f"Not enough disk space: {missing / 1e9:.1f} GB needed, "
                               f"{free / 1e9:.1f} GB free")
        done = total - sum(wanted.values())
        for name, size in wanted.items():
            dest = os.path.join(folder, name)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            _fetch(f"https://huggingface.co/{MODEL_REPO}/resolve/{REVISION}/{name}", dest, size,
                   lambda got, before=done: progress_cb and progress_cb(before + got, total))
            done += size

    def _get():
        global _instance
        if _instance is None:
            why = problem()
            if why:
                if getattr(sys, "frozen", False):
                    raise RuntimeError("Qwen3-TTS is not included in downloadable builds. "
                                       "Run Audiovane from source to use it.")
                start = venv_command()
                if start:
                    raise RuntimeError(f"{why} {VENV_HELP}\n{start}")
                raise RuntimeError(f"{why} {SETUP_HELP}\n{setup_command()}")
            if not files_present(folder):
                raise RuntimeError("Qwen3-TTS is not downloaded. Get it in Models & Setup.")
            _instance = _load(folder)
        return _instance

    def list_voices():
        return list(SPEAKERS) if is_installed() else []

    def synthesize(text, voice, out_path, language=None, style=None):
        text = delivery.strip_marks(text).strip()   # *stress* and ~ are Kokoro's
        if not any(c.isalnum() for c in text):
            raise ValueError("Nothing to speak.")
        model = _get()
        pieces, rate = [], None
        for chunk in split_text(text, limit=400):
            wavs, rate = model.generate_custom_voice(
                text=chunk, speaker=voice or DEFAULT_VOICE,
                language=LANGUAGES.get(language, "Auto"),
                instruct=(style or "").strip() or None)
            pieces += [np.asarray(wavs[0], dtype=np.float32), np.zeros(int(rate * 0.12), dtype=np.float32)]
        if not pieces:
            raise ValueError("Nothing to speak.")
        pcm = (np.clip(np.concatenate(pieces[:-1]), -1.0, 1.0) * 32767).astype("<i2")
        with wave.open(out_path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(int(rate))
            w.writeframes(pcm.tobytes())

    return EngineSpec(
        key="qwen3",
        display_name="Qwen3-TTS voices",
        approx_size="~4.5 GB",
        description="Acted speech, needs a GPU",
        license="Apache 2.0",
        optional=True,
        problem=problem,
        setup_help=SETUP_HELP,
        setup_command=setup_command,
        build_help=BUILD_HELP,
        source_url=SOURCE_URL,
        venv_help=VENV_HELP,
        venv_command=venv_command,
        is_installed=is_installed,
        download=download,
        list_voices=list_voices,
        synthesize=synthesize,
    )
