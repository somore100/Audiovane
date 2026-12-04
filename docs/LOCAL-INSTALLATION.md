# Install Audiovane locally (Linux first)

Audiovane runs on Linux, Windows and macOS. Linux is the platform the author uses and tests most. Windows and macOS builds are produced by CI and have been tested less (see the README's known gaps).

## Option 1: ready-made build

Download from the [Releases page](https://github.com/somore100/Audiovane/releases): a Windows installer, a Linux AppImage and a macOS build, plus `SHA256SUMS.txt` to verify the download. On Linux:

```bash
sha256sum -c SHA256SUMS.txt --ignore-missing   # run in the folder with the download
chmod +x Audiovane*.AppImage                   # allow it to run
./Audiovane*.AppImage
```

The installers have not been tested on a clean machine, so report problems. Models are not bundled; download them inside the app (see below).

## Option 2: run from source

Requirements:

* **Python 3.12.** Python 3.13 and later do not work yet (the live recognizer uses `audioop`, and the PyTorch pins target 3.12).
* A C compiler and the PortAudio headers to build PyAudio.
* `ffmpeg` (captions, transcribing audio and video files), `espeak-ng` (some voices) and, for the virtual microphone, `pactl` / `paplay`.

Fedora:

```bash
sudo dnf install python3.12 python3.12-devel gcc portaudio-devel ffmpeg espeak-ng pulseaudio-utils
```

Debian / Ubuntu:

```bash
sudo apt install python3.12 python3.12-venv python3.12-dev gcc portaudio19-dev ffmpeg espeak-ng pulseaudio-utils
```

`ffmpeg` may need a third-party repository on Fedora (RPM Fusion). Package names on other distributions differ.

Then:

```bash
git clone https://github.com/somore100/Audiovane.git
cd Audiovane
python3.12 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python main.py
```

This downloads several gigabytes of Python packages (PyTorch and others). It does not run any downloaded script beyond `pip` installing the packages listed in `requirements.txt`; read that file first if you want to know what you are installing.

## GPU and CPU

The text-to-speech engines in this version run on the **CPU**: Kokoro uses ONNX Runtime, and VCTK and XTTS-v2 are configured with `gpu=False`. No NVIDIA GPU is required, and having one does not currently speed up speech generation. XTTS-v2 on a CPU is slow (it can take minutes for a few sentences). GPU support is not a verified feature, so do not expect it.

## Models

Open **Models & Setup** in the app and download what you want:

| Model | Size | Notes |
|---|---|---|
| Kokoro | about 120 MB | Fast, good on CPU |
| VCTK | about 150 MB | English voices |
| XTTS-v2 | about 1.8 GB | Many languages and cloning; you must accept the non-commercial CPML license |
| Whisper | varies by size | Speech recognition |
| Vosk | 30 to 100 MB per language | Fast recognition, one download per language |

From source, models are stored in `./models/`. Packaged Linux builds use `~/.local/share/Audiovane/models`. Plan for roughly 2.5 to 5 GB of free disk if you install everything.

## First launch and audio

1. Start the app and open *Models & Setup* to download models.
2. Pick your microphone and output device in the speech-to-text and voice changer tabs.
3. Test with the text-to-speech tab, then check everything with the built-in self-test: `python selftest.py` (it needs the speech and recognition models installed).

The harmless `ALSA lib ... Unknown PCM cards.pcm.rear` lines at startup come from audio device probing.

## Virtual microphone (Linux)

The voice changer can create a virtual microphone with `pactl` (PipeWire or PulseAudio). If it says `pactl` is missing, install `pulseaudio-utils`. Details are in [VOICE-CHANGER.md](VOICE-CHANGER.md).

## Troubleshooting

| Problem | Fix |
|---|---|
| PyAudio fails to build | Install `portaudio-devel` / `portaudio19-dev`, `python3.12-devel` / `python3.12-dev` and `gcc` |
| `audioop` not found, or torch pins fail | Your venv is Python 3.13 or later; recreate it with `python3.12` |
| Microphone is silent | The default PipeWire input may be muted: `wpctl set-mute @DEFAULT_AUDIO_SOURCE@ 0` |
| Captions or file transcription fail | Install `ffmpeg` |
| Some voices fail or sound wrong | Install `espeak-ng` |
| Something else | Open *Open log* in the Local API section, or read `app.log` in `~/.config/Audiovane/` |
