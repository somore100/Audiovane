"""The longer checks of the self-test (`--selftest --full` / `--reinstall`).

Everything is made from scratch: text is spoken by the app, the audio is converted
into the file types users import, and the text that comes back is compared with the
text that went in. Files live in temporary folders and are deleted afterwards.
The download test fetches into an empty throwaway folder with a separate process;
installed models are never removed or changed.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

import downloads
import mcp_server as M
import subtitles
from selftest import TEXT, http, match, rms, speak, upload, wav_info

LONG_TEXT = ("The morning train left the station at seven o'clock. "
             "Most of the passengers were still half asleep. "
             "A young woman opened the window and watched the green fields go by.")
DOWNLOADABLE = ("kokoro", "vctk", "xtts", "whisper")
# Free memory a step needs, in MB: the peak measured on Linux plus a margin. Without it
# the system kills a process (often taking the terminal with it) instead of failing a check.
NEEDS_MB = {"kokoro": 700, "vctk": 1800, "whisper": 2500, "xtts": 5000, "qwen3": 10000}


def free_mb():
    """Memory that can be used without swapping, in MB; None if it cannot be told."""
    try:
        if sys.platform == "win32":
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                    (n, ctypes.c_ulonglong) for n in
                    ("total", "free", "page", "page_free", "virtual", "virtual_free", "extended")]
            st = Status()
            st.size = ctypes.sizeof(st)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
                return None
            return st.free // 1048576
        if sys.platform == "darwin":
            out = subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=10).stdout
            page = int(out.split("page size of ")[1].split()[0])
            pages = dict(line.split(":", 1) for line in out.splitlines()[1:] if ":" in line)
            return sum(int(pages["Pages " + k].strip(" .")) for k in
                       ("free", "inactive", "speculative")) * page // 1048576
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except Exception:
        return None
    return None


def short_of_memory(key):
    """A SKIP result when there is not enough memory to load model `key`, else None."""
    free, need = free_mb(), NEEDS_MB.get(key)
    if free is None or need is None or free >= need:
        return None
    return ("skip", f"not enough free memory ({free / 1024:.1f} GB free, about {need / 1024:.1f} GB "
                    "needed). Close other programs and run the test again")


def default_models_dir():
    """Where the app keeps its models (used when the self-test is run on its own)."""
    if not getattr(sys, "frozen", False):
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), "models")
    if sys.platform in ("win32", "darwin"):
        return os.path.join(M.settings_dir(), "models")
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "Audiovane", "models")


def _whisper_loader(models_dir):
    cache = {}

    def get():
        if "m" not in cache:
            import whisper
            local = os.path.join(models_dir, "whisper", "small.pt")
            cache["m"] = whisper.load_model(local if os.path.isfile(local) else "small")
        return cache["m"]
    return get


def _seconds(stamp, sep):
    clock, ms = stamp.strip().split(sep)
    h, m, s = (int(x) for x in clock.split(":"))
    return h * 3600 + m * 60 + s + int(ms) / 1000.0


def check_captions(path, fmt, duration):
    """Check that the caption file is well formed; returns (spoken text, caption count)."""
    with open(path, encoding="utf-8") as f:
        body = f.read().strip()
    if fmt == "VTT":
        assert body.startswith("WEBVTT"), "a .vtt file must start with WEBVTT"
        body = body[len("WEBVTT"):].strip()
    sep = "," if fmt == "SRT" else "."
    text, last = [], 0.0
    blocks = body.split("\n\n")
    for number, block in enumerate(blocks, 1):
        lines = block.split("\n")
        if fmt == "SRT":
            assert lines[0] == str(number), f"caption {number} is numbered {lines[0]!r}"
            lines = lines[1:]
        times = lines[0].split(" --> ")
        assert len(times) == 2, f"bad time line: {lines[0]!r}"
        start, end = (_seconds(t, sep) for t in times)
        assert last - 0.01 <= start < end, f"caption {number} has bad or overlapping times: {lines[0]!r}"
        assert end <= duration + 1.0, f"caption {number} ends after the audio does"
        assert 1 <= len(lines[1:]) <= 2, f"caption {number} has {len(lines[1:])} lines of text"
        last = end
        text += lines[1:]
    return " ".join(text), len(blocks)


def make_test_files(source_wav, folder, ffmpeg):
    """The speech as each file type the app offers to import. Returns (files, failed)."""
    video = ["-f", "lavfi", "-i", "color=c=black:s=128x72:r=5"]
    files, failed = {}, []
    for ext in ("wav", "mp3", "m4a", "flac", "ogg", "mp4"):
        path = os.path.join(folder, "clip." + ext)
        if ext == "wav":
            shutil.copy(source_wav, path)
        else:
            cmd = [ffmpeg, "-y", "-loglevel", "error"] + (video if ext == "mp4" else [])
            cmd += ["-i", source_wav] + (["-c:v", "mpeg4", "-shortest"] if ext == "mp4" else [])
            r = subprocess.run(cmd + [path], capture_output=True, text=True,
                               errors="replace", timeout=300)
            if r.returncode or not os.path.isfile(path):
                failed.append(ext)
                continue
        files[ext] = path
    return files, failed


def full_checks(rep, ctx, models_dir, whisper=None):
    get_whisper = whisper or _whisper_loader(models_dir or default_models_dir())
    models_dir = models_dir or default_models_dir()

    for engine in ctx["tts"]:
        def every_engine(engine=engine):
            short = short_of_memory(engine)
            if short:
                return short
            body = json.dumps({"input": TEXT, "model": engine, "response_format": "wav"}).encode()
            st, data = http("POST", "/audio/speech", body, {"Content-Type": "application/json"},
                            timeout=1800)
            if st == 403 and engine == "xtts":
                return ("skip", "accept the XTTS license in the app first")
            assert st == 200 and data[:4] == b"RIFF", f"HTTP {st}: {data[:200]!r}"
            info = wav_info(data)
            assert rms(info["samples"]) > 50, "audio is silent"
            if not ctx["stt"]:
                return f"{info['dur']:.1f}s of audio (no recognition model to check the words)"
            st, heard = upload(data)
            assert st == 200, f"transcription HTTP {st}: {heard[:150]!r}"
            return f"{info['dur']:.1f}s, {match(TEXT, json.loads(heard)['text']):.0%} of words understood"
        rep.check(f"engine {engine}: speaks understandable audio", every_engine)

    ffmpeg = subtitles.ffmpeg_path()
    usable = bool(ffmpeg) and "whisper-1" in ctx["stt"]
    why = "needs ffmpeg and Whisper"
    work = tempfile.mkdtemp(prefix="avs_selftest_")
    try:
        source = os.path.join(work, "speech.wav")
        files = {}

        def make_files():
            nonlocal why
            if not usable:
                return ("skip", why)
            short = short_of_memory("whisper")
            if short:
                why = "skipped for lack of memory"
                return short
            data = speak(LONG_TEXT)
            with open(source, "wb") as f:
                f.write(data)
            ctx["long_dur"] = wav_info(data)["dur"]
            made, failed = make_test_files(source, work, ffmpeg)
            files.update(made)
            assert not failed, f"this ffmpeg could not write: {', '.join(failed)}"
            return ", ".join(made)
        rep.check("test files: audio and video made from generated speech", make_files)

        for ext, path in files.items():
            def import_file(path=path):
                got = subtitles.transcribe_file(path, whisper_model=get_whisper, language="en")
                return f"{match(LONG_TEXT, got, 0.8):.0%} of words matched"
            rep.check(f"import .{ext} file -> text", import_file)

        def import_vosk():
            model_dir = os.path.join(models_dir, "vosk", "en")
            if not os.path.isdir(model_dir) or "vosk" not in ctx["stt"]:
                return ("skip", "the English Vosk model is not installed")
            if "wav" not in files:
                return ("skip", why)
            from vosk import Model
            got = subtitles.transcribe_file(files["wav"], vosk_model=lambda: Model(model_dir))
            return f"{match(LONG_TEXT, got, 0.5):.0%} of words matched"
        rep.check("import file -> text with Vosk", import_vosk)

        video = files.get("mp4") or files.get("wav")
        for fmt in ("SRT", "VTT"):
            def captions(fmt=fmt):
                if not video:
                    return ("skip", why)
                made = subtitles.make_captions(video, get_whisper, fmt, "en")[0]
                text, count = check_captions(made, fmt, ctx["long_dur"])
                hit = match(LONG_TEXT, text, 0.8)
                again = subtitles.make_captions(video, get_whisper, fmt, "en")[0]
                assert again != made and os.path.isfile(made), "a second run replaced the first caption file"
                return f"{count} captions, {hit:.0%} of words, times in order, nothing overwritten"
            rep.check(f"captions: {fmt} from {'video' if 'mp4' in files else 'audio'}", captions)

        def api_formats():
            if not usable or "wav" not in files:
                return ("skip", why)
            with open(source, "rb") as f:
                data = f.read()
            for fmt, mark in (("text", ""), ("srt", " --> "), ("vtt", "WEBVTT")):
                st, body = upload(data, fields=(("response_format", fmt),))
                text = body.decode("utf-8", "replace")
                assert st == 200 and mark in text and text.strip(), f"{fmt}: HTTP {st}: {text[:120]!r}"
            return "text, srt and vtt answers"
        rep.check("API: transcription output formats", api_formats)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def download_checks(rep, keys, out):
    """Each model is fetched into an empty throwaway folder by a separate process."""
    for key in keys:
        def fresh(key=key):
            short = short_of_memory(key)
            if short:
                return short
            cmd = M.app_command("--selftest")
            assert cmd, "cannot find the program to start"
            work = tempfile.mkdtemp(prefix=f"avs_dl_{key}_")
            try:
                out(f"  downloading {key} into a temporary folder (this can take a while) ...")
                r = subprocess.run(cmd + ["--download-check", key, "--download-dir", work],
                                   env=dict(os.environ, TTS_HOME=work), stdin=subprocess.DEVNULL,
                                   capture_output=True, text=True, errors="replace", timeout=3600)
                lines = (r.stdout + r.stderr).strip().splitlines()
                assert r.returncode == 0, lines[-1][:250] if lines else f"exit code {r.returncode}"
                size = sum(os.path.getsize(os.path.join(d, n))
                           for d, _s, names in os.walk(work) for n in names)
                return f"downloaded {size / 1048576:.0f} MB and it works; removed again"
            finally:
                shutil.rmtree(work, ignore_errors=True)
        rep.check(f"fresh install: {key}", fresh)


def download_check(key, folder):
    """Child process of the step above: download `key` into `folder` and use it once."""
    assert key in DOWNLOADABLE and os.path.isdir(folder), "bad --download-check arguments"
    if key == "whisper":
        import whisper
        downloads.with_retries(lambda: whisper.load_model("small", download_root=folder))
        return 0
    from engines import coqui_vctk, coqui_xtts, kokoro
    from engines.paths import get_tts_cache_dir
    if key != "kokoro":                       # never let a test download touch the real cache
        inside = os.path.realpath(get_tts_cache_dir()).startswith(os.path.realpath(folder))
        assert inside, "the download would not go to the temporary folder"
    spec = {"kokoro": kokoro, "vctk": coqui_vctk, "xtts": coqui_xtts}[key].build(folder)
    downloads.with_retries(spec.download)
    assert spec.is_installed(), "not reported as installed after the download"
    voice = "af_heart" if key == "kokoro" else spec.list_voices()[0]
    path = os.path.join(folder, "check.wav")
    if key == "xtts":
        spec.synthesize(TEXT, voice, path, "en")
    else:
        spec.synthesize(TEXT, voice, path)
    assert os.path.getsize(path) > 10_000, "no audio came out"
    return 0
