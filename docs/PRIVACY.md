# Privacy and local processing

Audiovane is a local-first app. This page lists what stays on your computer and what does not, based on what the code does. It makes no guarantee beyond that: if you need certainty, [verify it yourself](#how-to-check-for-yourself).

## What runs on your computer

| Feature | Runs locally? | Notes |
|---|---|---|
| Text-to-speech (Kokoro, VCTK, XTTS-v2) | Yes | Needs the model downloaded once. |
| Speech-to-text (Whisper, Vosk) | Yes | The microphone is read through the `SpeechRecognition` library, but only for capturing audio. The app calls Whisper or Vosk, not an online recognizer. |
| Captions (SRT / VTT) | Yes | Uses ffmpeg and Whisper on your machine. |
| Voice changer (TTS pipeline, Live Pitch) | Yes | Microphone audio is recognized by Whisper or Vosk on your machine and played through your output device. |
| Voice finder (rank voices by traits) | Yes | Measures voices you have installed. |
| Local API and MCP server | Yes | The API listens on `127.0.0.1` only and needs a key. See [API.md](API.md). |

## What uses the internet

| What | When | What is sent |
|---|---|---|
| **Translator** | Only when you use it | Your text goes to Google Translate's web endpoint (`translate.googleapis.com`). Nothing else in the app translates over the network. The API's `/v1/audio/translations` is a Whisper feature and stays local. |
| **Model downloads** | Only when you press a download button (or the installer's model options) | Standard HTTPS downloads. Kokoro comes from the kokoro-onnx GitHub releases, Vosk models from `alphacephei.com`, and VCTK / XTTS-v2 / Whisper through their libraries' own downloaders. |
| **Python packages and PyTorch** | When you install from source, or install packages from *Models & Setup* | `pip` fetches packages from PyPI and PyTorch's wheel index. |
| **Leave Feedback** | Only when you press Send | The message you wrote is sent through a Google Apps Script relay. Nothing is sent in the background. |

I found no analytics, telemetry or update check in the code. If you find one, please report it.

## Where your files go

* **Generated speech:** the output folder you chose in the app (the MCP server defaults to `~/Documents/Audiovane`, or `AVS_OUTPUT_DIR`).
* **Models:** `./models/` when running from source; `~/.local/share/Audiovane/models` for packaged Linux builds.
* **Settings and the API key:** `prefs.json` in the settings folder (Linux `~/.config/Audiovane/`, macOS `~/Library/Application Support/Audiovane/`, Windows `%APPDATA%\Audiovane\`). The API key is stored in this file, and the app restricts the file to your user account on Linux and macOS.
* **Speech-to-text recordings:** only if you turn on *Save recording* (see below).
* **Temporary files:** previews are played from temporary WAV files in your system temp folder.
* **Log:** `app.log` in the settings folder.

## What the log contains

`app.log` holds what the app prints, with timestamps: engine and voice names, language, text *length*, timings and errors. The code logs the number of characters, not the text you typed. A cloned voice is logged by its file name. Check the log yourself with *Open log* before sharing it, since error messages can include file paths.

The app does not save microphone audio by default. In the speech-to-text tab, **Save recording** is an opt-in tick box: when it is on, the phrases that were recognized are written to a WAV file (one per listening session, never overwriting) in the folder shown next to it, `~/Documents/Audiovane/Recordings` unless you change it (an **Open folder** button shows it in your file manager). These files contain your voice, so treat them as private.

## How to check for yourself

1. Run the app with the network disconnected: speech generation, recognition, captions and the voice changer still work once the models are installed. Only the Translator and downloads fail.
2. Watch connections while using it, for example `ss -tpn | grep -i python` on Linux.
3. Read the few places that open network connections: the translator and Vosk download in `main.py`, `engines/kokoro.py`, and `feedback.py`.

## Third-party components

Models and libraries have their own terms and may behave differently. See [THIRD_PARTY_LICENSES.md](../THIRD_PARTY_LICENSES.md). In particular, XTTS-v2 is under Coqui's non-commercial CPML license.
