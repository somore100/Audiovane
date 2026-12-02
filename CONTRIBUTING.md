# Contributing to Audiovane

Bug reports, ideas, fixes, documentation and integrations are welcome. For a larger change, open an issue first so we can agree on the approach before you spend time on it.

By submitting a contribution you agree it is provided under the [Audiovane Source-Available License](LICENSE.txt) (section 9).

## Reporting a bug

Use the bug report form under *Issues*. Include your OS, how you run Audiovane (release build or source), the engine involved, and the relevant lines from `app.log` (the app's *Open log* button). Remove anything private first.

Security problems: please do not open a public issue. Use the app's *Leave Feedback* button or contact the maintainer through GitHub.

## Development setup

```bash
python3.12 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python main.py
```

See [docs/LOCAL-INSTALLATION.md](docs/LOCAL-INSTALLATION.md) for system packages.

## Tests

```bash
cd tests
python -B -m unittest discover -v -p "test_*.py"
```

Some API tests need `ffmpeg` and are skipped without it. `python selftest.py` checks the real app end to end and needs the models installed. The GUI, microphone and virtual-microphone paths have no automated tests, so describe how you tried them in your pull request.

## Pull requests

* Keep each pull request to one topic, and branch from `main`.
* Do not fabricate results: say what you tested and what you could not.
* Update the docs when behavior changes.
* Models and libraries keep their own licenses; do not add a dependency without noting its license in [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).
