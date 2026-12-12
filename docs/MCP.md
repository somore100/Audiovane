# Audiovane MCP server (local text-to-speech and speech-to-text for AI assistants)

Audiovane includes a [Model Context Protocol](https://modelcontextprotocol.io) server. It lets an MCP client such as Claude Code or Claude Desktop use your local voices and Whisper/Vosk: *"read this out loud"*, *"transcribe this recording"*.

It is a small bridge to the [Local API](API.md), written with the Python standard library only (no extra pip package). It talks to the app over `127.0.0.1`, reads the port and API key the app saved in `prefs.json`, and starts the app's background engine if it is not running.

## Connect a client

**From source** (use your own paths and the venv's Python):

```bash
claude mcp add --scope user audiovane -- /path/to/audiovane/venv/bin/python /path/to/audiovane/mcp_server.py
```

**Packaged builds** have the server built in; run the app with `--mcp`. The easiest way is the **Copy MCP command** button in the app's *Local API* section. By hand:

```bash
# Linux AppImage
claude mcp add --scope user audiovane -- /path/to/Audiovane.AppImage --mcp
# macOS
claude mcp add --scope user audiovane -- "/Applications/Audiovane.app/Contents/MacOS/Audiovane" --mcp
# Windows
claude mcp add --scope user audiovane -- "C:\Program Files\Audiovane\Audiovane.exe" --mcp
```

Other clients: register a stdio server whose command is the line after `--` above.

## Tools

| Tool | Parameters | What it does |
|---|---|---|
| `speak` | `text` (required); optional `voice`, `model`, `language`, `speed`, `pitch`, `volume`, `depth`, `filename` | Speaks the text with a local voice and saves a WAV in your output folder. Returns the file path and length. Never overwrites: a name that exists gets `-2`, `-3`, ... `filename` must be a plain file name, not a path. |
| `list_voices` | optional `engine` (`kokoro`, `vctk`, `xtts`), `language` | Lists installed voices as `key - label [gender, language]`. Use the key as `voice` in `speak`. Shows at most 150. |
| `transcribe` | `path` (required); optional `language`, `model` (`whisper-1` default, or `vosk`), `word_timestamps` | Transcribes a local audio file (up to 200 MB). With `word_timestamps` it adds start and end seconds for every word. |
| `status` | none | Checks that the app is running and lists installed speech engines, recognition models and the output folder. |

Ranges for `speed`, `pitch`, `volume` and `depth` are the same as in the API: speed 0.25 to 4, pitch -12 to 12 semitones, volume 0 to 2, depth -8 to 8 (positive is deeper).

### Example prompts

* "Use Audiovane to say 'Build finished' with a calm female voice, and tell me where the file is."
* "List the Kokoro voices, then speak this paragraph with `kokoro:af_heart` at speed 0.9."
* "Transcribe `~/Recordings/meeting.wav` with word timestamps."

### Example tool call

```json
{"name": "speak", "arguments": {"text": "Hello from Audiovane", "voice": "kokoro:af_heart", "speed": 1.0}}
```

## Settings (environment variables)

| Variable | Meaning |
|---|---|
| `AVS_API_URL` | API base URL, for example `http://127.0.0.1:8765/v1` |
| `AVS_API_KEY` | API key, if you do not want it read from `prefs.json` |
| `AVS_OUTPUT_DIR` | Where `speak` saves audio (default: the app's last-used folder, otherwise `~/Documents/Audiovane`) |
| `AVS_MCP_NO_LAUNCH=1` | Never start the app automatically |

## Local only

The MCP server speaks over stdio to your client and over `127.0.0.1` to the app. Nothing is sent to a remote server by Audiovane itself. Your MCP client decides what it does with the text, file paths and transcripts that the tools return, so check its own privacy terms. There is no remote (network) MCP transport.

Security notes:

* `transcribe` reads any file path the client gives it that your user account can read, and `speak` writes WAV files into the output folder. Only connect clients you trust.
* The Local API key is required and the API refuses requests from web pages. See [API.md](API.md).

## Troubleshooting

* **"Started Audiovane but its Local API did not come up":** open the app and press *Start API server*. If the app was already open its API may be off.
* **Nothing speaks / no voices:** install models in the app's *Models & Setup* panel, then run `status`.
* **Check the whole chain:** `python selftest.py` (or `Audiovane --selftest`) runs the API, the background engine and an MCP handshake and prints PASS / FAIL for each step.
* **Logs:** the server logs to stderr; the app's log is `app.log` in the settings folder.
