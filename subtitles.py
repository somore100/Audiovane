"""
Captions / subtitles generation (.srt / .vtt) from an audio or video file.

Pipeline:
  1. extract_audio()      - ffmpeg pulls a clean mono 16kHz wav out of
                             whatever the user gave us (mp4, mkv, mp3, ...).
  2. transcribe_words()   - Whisper transcribes the WHOLE file in one call
                             with word_timestamps=True. We deliberately do
                             NOT pre-slice the file into fixed-size chunks
                             ourselves before transcribing - Whisper's own
                             internal silence/VAD handling already finds
                             natural segment boundaries, and slicing blind
                             risks cutting audio mid-word/mid-sentence right
                             at the slice boundary, which fixed-size
                             chunking cannot avoid.
  3. chunk_into_captions() - groups the flat word stream into caption-sized
                             cards (char/duration limits), only ever
                             breaking BETWEEN words (never mid-word, since
                             we have per-word boundaries to snap to), and
                             preferring to break at a natural pause
                             (a gap between one word's end and the next
                             word's start) once a caption has enough
                             content, rather than always hard-cutting at
                             the char/duration ceiling.
  4. write_srt()/write_vtt() - format + write the caption list to disk.
"""

import json
import os
import shutil
import subprocess
import tempfile
import textwrap
import wave


def ffmpeg_path():
    """Returns the path to the ffmpeg executable on PATH, or None."""
    return shutil.which("ffmpeg")


def extract_audio(input_path, out_wav_path):
    """Extract mono 16kHz PCM wav from any audio/video file ffmpeg can
    read. Raises RuntimeError with ffmpeg's own stderr tail on failure
    (corrupt file, unsupported codec, etc.) instead of a bare non-zero
    exit code, so the caller can show something actually useful."""
    exe = ffmpeg_path()
    if not exe:
        raise RuntimeError(
            "ffmpeg was not found on your system PATH.\n\n"
            "Captions need ffmpeg to extract audio from audio/video files. "
            "Install it (e.g. 'sudo apt install ffmpeg' on Linux, "
            "'brew install ffmpeg' on macOS, or a build from "
            "ffmpeg.org on Windows) and make sure it's on PATH, "
            "then try again."
        )
    cmd = [exe, "-y", "-i", input_path, "-ac", "1", "-ar", "16000",
           "-vn", out_wav_path]
    # ffmpeg writes UTF-8 (file names, tags); the Windows code page cannot decode all of it
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             encoding="utf-8", errors="replace")
    if result.returncode != 0 or not os.path.isfile(out_wav_path):
        tail = (result.stderr or "")[-2000:]
        raise RuntimeError(f"ffmpeg failed to extract audio:\n{tail}")


def transcribe_words(model, wav_path, language=None):
    """Runs Whisper on the whole file at once and returns a flat list of
    {"word", "start", "end"} dicts spanning the entire file. `model` is
    an already-loaded whisper model (see main.py's get_whisper_model())."""
    result = model.transcribe(wav_path, language=language, fp16=False,
                               word_timestamps=True)
    words = []
    for seg in result.get("segments", []):
        for w in seg.get("words", []) or []:
            if w.get("start") is None or w.get("end") is None:
                continue
            words.append({
                "word": w["word"],
                "start": float(w["start"]),
                "end": float(w["end"]),
            })
    return words


def _wrap_text(text, max_chars_per_line, max_lines):
    """Wrap `text` into caption lines. Returns a list of cards, each a string of at most
    `max_lines` lines. Nothing is ever dropped: greedy wrapping can need a third line even
    when the whole text is within max_chars_per_line * max_lines, so the extra lines
    become another card instead of being cut off."""
    lines = textwrap.wrap(text, width=max_chars_per_line,
                           break_long_words=False, break_on_hyphens=False)
    if not lines:
        return [text]
    return ["\n".join(lines[i:i + max_lines]) for i in range(0, len(lines), max_lines)]


def chunk_into_captions(words, max_chars_per_line=42, max_lines=2,
                         max_duration=7.0, min_chars_before_pause_break=15,
                         silence_gap=0.4):
    """Groups a flat word-timestamp stream into caption cards.

    max_chars_per_line / max_lines - readability cap (default matches the
        common ~42-char, 2-line subtitle convention).
    max_duration - hard cap on how long a single caption stays on screen,
        regardless of pauses (very long silence-free speech gets split
        even with no natural pause to break at).
    silence_gap - a gap (seconds) between one word's end and the next
        word's start at or above this is treated as a natural pause -
        i.e. where a voice trails off/drops - and preferred as a break
        point once the caption already has some content, rather than
        always waiting for the hard char/duration ceiling.
    min_chars_before_pause_break - avoids breaking into trivially tiny
        captions on every micro-pause; a pause only triggers a break once
        the current caption has at least this many characters.

    Returns a list of {"start", "end", "text"} dicts.
    """
    max_chars = max_chars_per_line * max_lines
    captions = []
    current = []

    def current_text():
        return "".join(w["word"] for w in current)

    def flush():
        if not current:
            return
        text = current_text().strip()
        if text:
            start, end = current[0]["start"], current[-1]["end"]
            cards = _wrap_text(text, max_chars_per_line, max_lines)
            total = float(sum(len(c) for c in cards)) or 1.0
            t = start
            for i, card in enumerate(cards):          # usually one card; extra ones share the time
                nxt = end if i == len(cards) - 1 else t + (end - start) * len(card) / total
                captions.append({"start": t, "end": nxt, "text": card})
                t = nxt
        current.clear()

    for w in words:
        if current:
            gap = w["start"] - current[-1]["end"]
            prospective = (current_text() + w["word"]).strip()
            duration_if_added = w["end"] - current[0]["start"]
            over_length   = len(prospective) > max_chars
            over_duration = duration_if_added > max_duration
            natural_pause = (gap >= silence_gap and
                              len(current_text().strip()) >= min_chars_before_pause_break)
            if over_length or over_duration or natural_pause:
                flush()
        current.append(w)
    flush()
    return captions


def _format_time(seconds, comma):
    if seconds < 0:
        seconds = 0.0
    total_ms = int(round(seconds * 1000))
    h, total_ms = divmod(total_ms, 3600000)
    m, total_ms = divmod(total_ms, 60000)
    s, ms = divmod(total_ms, 1000)
    sep = "," if comma else "."
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def format_srt_time(seconds):
    return _format_time(seconds, comma=True)


def format_vtt_time(seconds):
    return _format_time(seconds, comma=False)


def write_srt(captions, path):
    with open(path, "w", encoding="utf-8") as f:
        for i, c in enumerate(captions, start=1):
            f.write(f"{i}\n")
            f.write(f"{format_srt_time(c['start'])} --> {format_srt_time(c['end'])}\n")
            f.write(c["text"] + "\n\n")


def write_vtt(captions, path):
    with open(path, "w", encoding="utf-8") as f:
        f.write("WEBVTT\n\n")
        for c in captions:
            f.write(f"{format_vtt_time(c['start'])} --> {format_vtt_time(c['end'])}\n")
            f.write(c["text"] + "\n\n")


def vosk_results(rec, chunks):
    """Feed audio to a Vosk recognizer and return every result that has text.

    AcceptWaveform() returns True at a pause. Reading Result() there closes the sentence,
    so a long file is not held as one growing utterance; FinalResult() then has only
    what came after the last one, so every result has to be kept."""
    results = []
    for data in chunks:
        if rec.AcceptWaveform(data):
            results.append(json.loads(rec.Result()))
    results.append(json.loads(rec.FinalResult()))
    return [r for r in results if r.get("text")]


def word_segments(words):
    """Caption-sized {"start", "end", "text"} segments from [{"word", "start", "end"}]."""
    spaced = [{"word": " " + w["word"], "start": w["start"], "end": w["end"]} for w in words]
    return [{"start": c["start"], "end": c["end"], "text": c["text"].replace("\n", " ")}
            for c in chunk_into_captions(spaced)]


def _temp_wav(prefix):
    fd, path = tempfile.mkstemp(prefix=prefix, suffix=".wav")
    os.close(fd)
    return path


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


def transcribe_file(path, whisper_model=None, vosk_model=None, language=None, on_stage=None):
    """Plain text from an audio or video file ("Transcribe File..." in the app).

    Give one of the models. Each may also be a function that returns the model, so
    it is loaded only after the audio could be read."""
    tmp = _temp_wav("avs_filetx_")
    try:
        extract_audio(path, tmp)
        if on_stage:
            on_stage("transcribe")
        if whisper_model is not None:
            model = whisper_model if hasattr(whisper_model, "transcribe") else whisper_model()
            return model.transcribe(tmp, language=language, fp16=False)["text"].strip()
        from vosk import KaldiRecognizer
        model = vosk_model() if callable(vosk_model) else vosk_model
        with wave.open(tmp, "rb") as wf:
            rec = KaldiRecognizer(model, wf.getframerate())
            results = vosk_results(rec, iter(lambda: wf.readframes(4000), b""))
        return " ".join(r["text"] for r in results).strip()
    finally:
        _remove(tmp)


def make_captions(path, get_model, fmt="SRT", language=None, on_stage=None):
    """Write an .srt or .vtt next to `path`; returns (caption file, captions).

    An existing subtitle file is never replaced: " (2)", " (3)" ... is added."""
    tmp = _temp_wav("avs_captions_")
    try:
        extract_audio(path, tmp)
        if on_stage:
            on_stage("load")
        model = get_model()
        if on_stage:
            on_stage("transcribe")
        words = transcribe_words(model, tmp, language=language)
    finally:
        _remove(tmp)
    if not words:
        raise RuntimeError("No speech detected in this file.")
    captions = chunk_into_captions(words)
    ext = ".srt" if fmt == "SRT" else ".vtt"
    stem = os.path.splitext(path)[0]
    out_path, n = stem + ext, 2
    while os.path.exists(out_path):
        out_path, n = f"{stem} ({n}){ext}", n + 1
    (write_srt if fmt == "SRT" else write_vtt)(captions, out_path)
    return out_path, captions
