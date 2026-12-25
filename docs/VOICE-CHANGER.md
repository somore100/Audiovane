# Voice changer

Audiovane's voice changer has two modes. Neither is neural voice conversion (RVC-style), so read this page before comparing it with those tools.

| | **TTS pipeline** | **Live Pitch** |
|---|---|---|
| How it works | Microphone, then speech recognition (Whisper or Vosk), then text, then text-to-speech in the voice you pick (Kokoro, VCTK or XTTS-v2) | Real-time pitch shifting of your own voice (a phase vocoder, numpy only) |
| Whose voice you hear | A synthetic voice. It says what you said, but your timing, tone and emotion are not carried over | Your voice, shifted up or down |
| Delay | Seconds. It waits for you to finish a phrase (Whisper) or recognizes while you speak (Vosk), then speaks sentence by sentence | Very low, a fixed small delay |
| Strength | Any installed voice, any supported language | Instant, no models needed |
| Limits | Recognition mistakes become spoken mistakes; background noise can produce false text (the app filters clicks, typing and common false phrases) | Clean up to about plus or minus 5 semitones, then increasingly "phasey". It moves formants too, so large shifts also change the apparent size of the speaker |

What Audiovane does **not** have: neural voice conversion that keeps your delivery while changing the timbre, or direct speech-to-speech generation. For TTS voices, the Depth control in the text-to-speech tab changes how deep or light a generated voice sounds without changing pitch, but it is applied to generated speech, not live microphone audio.

Voice cloning (XTTS-v2 from a reference recording) is a text-to-speech feature. It works in the TTS pipeline too, but it is CPU-only in this version and slow, and XTTS-v2 is under Coqui's non-commercial CPML license.

## Using it

1. Open the voice changer in the app and choose your microphone.
2. Choose a mode: the TTS pipeline (pick the engine, voice and spoken language, or leave Whisper on auto-detect) or Live Pitch (move the pitch slider).
3. Choose where the result goes: your speakers or headphones, or the **virtual microphone** so another program can use it as an input.
4. Start it and speak.

**Echo protection** (TTS pipeline): speech the microphone picks up while the app's own voice is playing is discarded, so the app does not transcribe itself. This applies even with headphones, so wait for the voice to finish before you speak the next phrase. Phrases spoken over it are lost.

## Voice presets and the soundboard

**Voice preset** sets the pitch and adds effects (echo, radio band, robot tone and so on). It works in both modes and can be changed while the voice changer runs. These are effects, not imitations of a real person.

**Bass** turns the low tones up or down (up to 12 dB). The Text-to-Speech panel and each soundboard button have it too. It is different from **Depth**, which changes how big the voice sounds.

**Echo** repeats the voice (**Gap** sets the time between repeats). Each repeat is quieter, unlike the howl you get when speakers feed back into the microphone. The *Harp (ringing)* preset gives a singing tone that dies away.

The **Soundboard** panel has buttons that each speak a phrase or play your own WAV, MP3, OGG or FLAC file, with its own voice, preset, pitch and speed. Right-click a button to change or remove it. To talk and play sounds in the same call, run the voice changer (Pitch only) and pick `Audiovane_Mic` as the microphone in the call app.

## Virtual microphone

* **Linux:** created automatically with `pactl` (module-null-sink and module-remap-source, PipeWire or PulseAudio). You need the `pactl` and `paplay` tools: `pulseaudio-utils` on Fedora and Debian/Ubuntu. The device shows up as a microphone in call and chat apps.
* **Windows:** install [VB-Cable](https://vb-audio.com/Cable/) first.
* **macOS:** install [BlackHole](https://existential.audio/blackhole/) first.

The Windows and macOS paths, including Live Pitch output there, are new and have had little testing. Linux is the platform the author tests on.

## Tips and known limits

* **"Pure silence" or no text on Linux:** the default PipeWire input may be muted. Check with `wpctl status`, then `wpctl set-mute @DEFAULT_AUDIO_SOURCE@ 0` and `wpctl set-volume @DEFAULT_AUDIO_SOURCE@ 0.8`.
* **Lower delay:** Vosk recognizes while you talk, so it starts speaking sooner than Whisper but is less accurate. Whisper waits for the end of a phrase.
* **Effects at extremes** can sound slightly metallic.
* **Latency work still planned:** partial Whisper transcription, a real voice-activity model and chunked TTS. See the README roadmap.
