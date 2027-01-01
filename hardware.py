"""What this computer has, and which features it can run well. Used by "Test hardware"."""
import importlib.util
import os
import platform
import shutil
import subprocess
import sys

GB = 1024 ** 3


def _run(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=15,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                              check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def cpu_name():
    if sys.platform.startswith("linux"):
        try:
            with open("/proc/cpuinfo", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("model name"):
                        return line.split(":", 1)[1].strip()
        except OSError:
            pass
    elif sys.platform == "darwin":
        name = _run(["sysctl", "-n", "machdep.cpu.brand_string"]).strip()
        if name:
            return name
    return platform.processor() or platform.machine()


def memory():
    """(total, available) in bytes; None where it cannot be read."""
    try:
        if sys.platform.startswith("linux"):
            with open("/proc/meminfo", encoding="utf-8") as f:
                info = {k: int(v.split()[0]) * 1024 for k, v in (ln.split(":", 1) for ln in f)}
            return info["MemTotal"], info.get("MemAvailable")
        if sys.platform == "win32":
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                    (n, ctypes.c_ulonglong) for n in
                    ("total", "free", "page_total", "page_free", "virt_total", "virt_free", "ext")]
            s = Status(length=ctypes.sizeof(Status))
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)):
                return s.total, s.free
        if sys.platform == "darwin":
            return int(_run(["sysctl", "-n", "hw.memsize"])), None
    except (OSError, ValueError, KeyError):
        pass
    return None, None


def parse_gpus(text):
    """Rows of `name, total MiB, free MiB` from nvidia-smi."""
    out = []
    for line in text.splitlines():
        parts = [p.strip() for p in line.split(",")]
        try:
            out.append((parts[0], int(parts[1]) * 1024 ** 2, int(parts[2]) * 1024 ** 2))
        except (IndexError, ValueError):
            pass
    return out


def process_name(pid):
    """nvidia-smi says "exe" for programs started as /proc/self/exe (browsers,
    Electron apps): use the name of the program file, else the process name."""
    try:
        return os.path.basename(os.readlink(f"/proc/{pid}/exe"))
    except OSError:
        pass
    try:
        with open(f"/proc/{pid}/comm", encoding="utf-8", errors="replace") as f:
            return f.read().strip() or "exe"
    except OSError:
        return "exe"


def parse_apps(text, own_pid):
    """(pid, program, bytes) of other programs holding graphics memory, biggest first."""
    out = []
    for line in text.splitlines():
        parts = [p.strip() for p in line.split(",")]
        try:
            pid, used = int(parts[0]), int(parts[1]) * 1024 ** 2
        except (IndexError, ValueError):
            continue
        if pid != own_pid:
            name = os.path.basename(",".join(parts[2:]))
            out.append((pid, process_name(pid) if name == "exe" else name, used))
    return sorted(out, key=lambda a: -a[2])


def collect(models_dir):
    """Everything the report needs. Slow (it imports torch): call off the window's thread."""
    total, available = memory()
    smi = shutil.which("nvidia-smi")
    gpus, apps = [], []
    if smi:
        fmt = "--format=csv,noheader,nounits"
        gpus = parse_gpus(_run([smi, "--query-gpu=name,memory.total,memory.free", fmt]))
        apps = parse_apps(_run([smi, "--query-compute-apps=pid,used_memory,process_name", fmt]),
                          os.getpid())
    try:
        import torch
        cuda = bool(torch.cuda.is_available())
    except Exception:
        cuda = False
    try:
        disk = shutil.disk_usage(models_dir).free
    except OSError:
        disk = None
    bnb = importlib.util.find_spec("bitsandbytes") is not None
    return {"bnb": bnb, "system": f"{platform.system()} {platform.release()}", "cpu": cpu_name(),
            "cores": os.cpu_count() or 1, "ram": total, "ram_free": available,
            "gpus": gpus, "apps": apps, "cuda": cuda, "disk_free": disk}


def qwen_bits(free):
    """Which copy of Qwen3-TTS fits in `free` bytes of graphics memory:
    16 (full), 8 or 4 (smaller, needs bitsandbytes), or None. Estimates."""
    for need, bits in ((5, 16), (3.5, 8), (2.5, 4)):
        if free >= need * GB:
            return bits
    return None


def features(info):
    """[(feature, verdict, why)]. Verdicts: Good, Slow, Low memory, No."""
    free = info["ram_free"]

    def on_cpu(need, good="Runs on the processor."):
        if free is not None and free < need * GB:
            return "Low memory", f"Wants about {need} GB of free memory. Close other programs."
        if info["cores"] < 4:
            return "Slow", "Runs on the processor, which has few cores."
        return "Good", good

    out = [("Kokoro voices", *on_cpu(1)),
           ("VCTK voices", *on_cpu(2)),
           ("Speech to text and captions", *on_cpu(2))]
    verdict, why = on_cpu(4)
    if verdict == "Good":
        verdict, why = "Slow", "Runs on the processor, also when there is a graphics card."
    out.append(("XTTS voices and voice copying", verdict, why))

    if not info["cuda"]:
        why = ("A graphics card is there, but this installation cannot use it."
               if info["gpus"] else "Needs an NVIDIA graphics card to be usable.")
        why += " Kokoro voices with the Expression slider work here."
        out.append(("Qwen3-TTS acted speech", "No", why))
    else:
        bits = qwen_bits(info["gpus"][0][2]) if info["gpus"] else 16
        own = " (If Qwen3 is already loaded here, that memory is its own.)"
        if bits == 16:
            verdict, why = "Good", "Runs on the graphics card."
        elif bits and info.get("bnb"):
            verdict, why = "Lighter", f"Loads a smaller {bits}-bit copy of the model to fit." + own
        else:
            fix = ("Close programs that use the card" if info.get("bnb") else
                   "Install bitsandbytes (see requirements-qwen3.txt) to load a smaller copy, "
                   "or close programs that use the card")
            verdict, why = "Low memory", f"{fix}. Kokoro voices work meanwhile." + own
        out.append(("Qwen3-TTS acted speech", verdict, why))
    return out


def report(info, qwen_problem=None):
    """The whole result as plain text, ready to copy into a bug report."""
    def gb(n):
        return "unknown" if n is None else f"{n / GB:.1f} GB"

    lines = [f"System:          {info['system']}",
             f"Processor:       {info['cpu']} ({info['cores']} threads)",
             f"Memory:          {gb(info['ram'])}, {gb(info['ram_free'])} free"]
    if info["gpus"]:
        lines += [f"Graphics card:   {name}, {gb(total)}, {gb(free)} free"
                  for name, total, free in info["gpus"]]
    else:
        lines.append("Graphics card:   no NVIDIA card found")
    lines += [f"  in use by:     {name} (process {pid}), {gb(used)}"
              for pid, name, used in info["apps"]]
    lines += [f"Free disk space: {gb(info['disk_free'])}", "", "What runs here:"]
    for name, verdict, why in features(info):
        lines.append(f"  {verdict:<11} {name}: {why}")
    if qwen_problem:
        lines.append(f"  Qwen3-TTS is also not set up: {qwen_problem}")
    return "\n".join(lines)
