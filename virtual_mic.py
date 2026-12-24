"""The virtual microphone other programs can pick (voice changer output), and
the environment for starting the system's own tools from a packaged build."""
import os
import shutil
import subprocess
import sys
import threading

_VMIC_SINK   = "avs_voice"
_VMIC_SOURCE = "avs_voice_mic"
_VMIC_LABEL  = "Audiovane_Mic"


def _ext_env():
    """Environment for launching host tools (pactl/paplay) from a packaged
    build: drop the bundled-library paths so they load the host's libraries."""
    env = os.environ.copy()
    if "LD_LIBRARY_PATH_ORIG" in env:
        env["LD_LIBRARY_PATH"] = env["LD_LIBRARY_PATH_ORIG"]
    bad = [p for p in (getattr(sys, "_MEIPASS", None), os.environ.get("APPDIR")) if p]
    parts = [p for p in env.get("LD_LIBRARY_PATH", "").split(":")
             if p and not any(p.startswith(b) for b in bad)]
    if parts:
        env["LD_LIBRARY_PATH"] = ":".join(parts)
    else:
        env.pop("LD_LIBRARY_PATH", None)
    return env


# Windows / macOS cannot create a virtual device from an app: the user installs
# a virtual audio cable once (VB-Cable / BlackHole) and we play into it.
_VMIC_CABLE = {"win32": ("CABLE Input", "https://vb-audio.com/Cable/"),
               "darwin": ("BlackHole", "https://existential.audio/blackhole/")}


def _vmic_cable_device():
    """(PyAudio output device index, name) of the installed virtual cable, or None."""
    key = _VMIC_CABLE.get(sys.platform)
    if not key:
        return None
    try:
        import pyaudio
        pa = pyaudio.PyAudio()
        try:
            for i in range(pa.get_device_count()):
                d = pa.get_device_info_by_index(i)
                if d.get("maxOutputChannels", 0) > 0 and key[0].lower() in d["name"].lower():
                    return i, d["name"]
        finally:
            pa.terminate()
    except Exception:
        pass
    return None


class _PyAudioOut:
    """Live PCM output (PyAudio) with the bits of Popen that the live pitch
    loop uses: stdin.write/flush/close, poll(), terminate()."""
    def __init__(self, rate, dev_index=None):
        import pyaudio
        self._pa = pyaudio.PyAudio()
        try:
            self._st = self._pa.open(format=pyaudio.paInt16, channels=1, rate=rate,
                                     output=True, output_device_index=dev_index)
        except Exception:
            self._pa.terminate()
            raise
        self.stdin = self

    def write(self, pcm):
        self._st.write(pcm)

    def flush(self):
        pass

    def poll(self):
        return None

    def close(self):
        pass

    def terminate(self):
        try:
            self._st.stop_stream(); self._st.close()
        finally:
            self._pa.terminate()


class _CablePlayer:
    """Plays a WAV into the virtual cable; poll()/terminate() like a Popen."""
    def __init__(self, path, dev_index):
        self._stop = False
        self._done = False
        threading.Thread(target=self._run, args=(path, dev_index), daemon=True).start()

    def _run(self, path, dev_index):
        try:
            import pyaudio
            import audio_fx
            import numpy as np
            y, sr_ = audio_fx.load_wav_mono(path)
            pa = pyaudio.PyAudio()
            try:
                st = pa.open(format=pyaudio.paInt16, channels=1, rate=sr_, output=True,
                             output_device_index=dev_index)
                pcm = (np.clip(y, -1, 1) * 32767).astype(np.int16).tobytes()
                for i in range(0, len(pcm), 4096):
                    if self._stop:
                        break
                    st.write(pcm[i:i + 4096])
                st.stop_stream(); st.close()
            finally:
                pa.terminate()
        except Exception as e:
            print(f"[AVS] virtual mic playback failed: {e!r}", flush=True)
        finally:
            self._done = True

    def poll(self):
        return 0 if self._done else None

    def terminate(self):
        self._stop = True


def _vmic_tools():
    """Truthy if a virtual mic can be used here, else None. Linux:
    (pactl, player). Windows / macOS: ("cable", device index)."""
    if sys.platform in _VMIC_CABLE:
        dev = _vmic_cable_device()
        return ("cable", dev[0]) if dev else None
    if not sys.platform.startswith("linux"):
        return None
    pactl = shutil.which("pactl")
    player = shutil.which("paplay") or shutil.which("pw-play")
    return (pactl, player) if pactl and player else None


def _vmic_available():
    return _vmic_tools() is not None


def _vmic_cmd(args, timeout=8):
    return subprocess.run(args, capture_output=True, text=True,
                          timeout=timeout, env=_ext_env())


def _vmic_names(pactl, kind):
    out = _vmic_cmd([pactl, "list", "short", kind]).stdout
    return {ln.split("\t")[1] for ln in out.splitlines() if "\t" in ln}


class VirtualMicMixin:
    """The window's methods for creating, feeding and removing the virtual mic."""

    def _vmic_create(self):
        """Create the virtual mic (a null sink plus a source that appears as a
        real microphone). Returns (ok, message)."""
        tools = _vmic_tools()
        if tools and tools[0] == "cable":
            return True, "ready"
        if not tools and sys.platform in _VMIC_CABLE:
            name, url = _VMIC_CABLE[sys.platform]
            return False, (f"No virtual audio cable found. Install {name} ({url}), "
                           f"restart the app, then try again.")
        if not tools:
            return False, ("The virtual microphone needs 'pactl' and 'paplay' "
                           "(package pulseaudio-utils; Fedora: sudo dnf install "
                           "pulseaudio-utils, Debian/Ubuntu: sudo apt install "
                           "pulseaudio-utils).")
        pactl = tools[0]
        made = []
        try:
            if _VMIC_SINK not in _vmic_names(pactl, "sinks"):
                r = _vmic_cmd([pactl, "load-module", "module-null-sink",
                               f"sink_name={_VMIC_SINK}",
                               f"sink_properties=device.description={_VMIC_LABEL}"])
                if r.returncode != 0 or not r.stdout.strip().isdigit():
                    return False, ("Could not create the virtual sink: "
                                   + (r.stderr.strip() or r.stdout.strip() or "unknown error"))
                made.append(r.stdout.strip())
            if _VMIC_SOURCE not in _vmic_names(pactl, "sources"):
                r = _vmic_cmd([pactl, "load-module", "module-remap-source",
                               f"master={_VMIC_SINK}.monitor",
                               f"source_name={_VMIC_SOURCE}",
                               f"source_properties=device.description={_VMIC_LABEL}"])
                if r.returncode != 0 or not r.stdout.strip().isdigit():
                    for mid in made:
                        _vmic_cmd([pactl, "unload-module", mid])
                    return False, ("Could not create the virtual microphone: "
                                   + (r.stderr.strip() or r.stdout.strip() or "unknown error"))
                made.append(r.stdout.strip())
        except Exception as e:
            return False, f"Virtual microphone setup failed: {e}"
        self._vmic_modules = list(reversed(made)) + getattr(self, "_vmic_modules", [])
        return True, "ready"


    def _vmic_destroy(self):
        tools = _vmic_tools()
        if not tools or tools[0] == "cable":
            return
        for mid in getattr(self, "_vmic_modules", []):
            try:
                _vmic_cmd([tools[0], "unload-module", mid])
            except Exception:
                pass
        self._vmic_modules = []


    def _vmic_play(self, path):
        tools = _vmic_tools()
        if tools[0] == "cable":
            return _CablePlayer(path, tools[1])
        player = tools[1]
        if os.path.basename(player) == "pw-play":
            cmd = [player, f"--target={_VMIC_SINK}", path]
        else:
            cmd = [player, f"--device={_VMIC_SINK}", path]
        return subprocess.Popen(cmd, env=_ext_env(),
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
