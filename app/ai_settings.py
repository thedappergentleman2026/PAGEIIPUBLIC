"""Settings > AI settings (13 Dec): temperature, reply length and memory for each AI job, and CPU cores.
Every value lives in user/config.json under the key named here. The defaults are the values the app used before
this page existed, so nothing changes until someone edits a box. None = leave it to Ollama / the model."""
import os
import platform
import re
import subprocess

# kind: (lowest, highest, step)
RANGES = {"temperature": (0.0, 2.0, 0.05), "reply": (50, 8000, 50), "memory": (4096, 32768, None)}
MEMORY_SIZES = [4096, 6144, 8192, 12288, 16384, 24576, 32768]      # the Memory drop-down, smallest first
KIND_LABEL = {"temperature": "Temperature", "reply": "Reply length", "memory": "Memory (context)"}

JOBS = [
    {"id": "chat", "name": "Chat",
     "help": "Talking with the AI on the Chat page. The workshop questions use this temperature and reply length too.",
     "fields": [("temperature", "chat_temperature", 0.7, ""),
                ("reply", "chat_max_tokens", 600, ""),
                ("reply", "chat_max_tokens_thinking", 3000, "Reply length with Think it through"),
                ("memory", "chat_num_ctx", 4096, "")]},
    {"id": "workshop", "name": "Workshops",
     "help": "Writing the draft at the end of a workshop. The memory is used for the questions too.",
     "fields": [("temperature", "workshop_temperature", 0.3, ""),
                ("reply", "workshop_write_tokens", 1200, ""),
                ("memory", "workshop_num_ctx", 8192, "")]},
    {"id": "compose", "name": "Designs",
     "help": "The AI choosing a layout, pictures and words for a post picture. "
             "If a long prompt needs more memory than this, the app uses more.",
     "fields": [("temperature", "compose_temperature", 0.3, ""),
                ("reply", "compose_max_tokens", 800, ""),     # 16 Dec: 500 -> 800 (the answer also plans the video)
                ("memory", "compose_num_ctx", 4096, "")]},
    {"id": "pick", "name": "Choosing pictures for a post",
     "help": "The AI picking pictures from your Media to go with a post.",
     "fields": [("temperature", "pick_temperature", 0.2, ""),
                ("reply", "pick_max_tokens", 400, ""),
                ("memory", "pick_num_ctx", 4096, "")]},
    {"id": "describe", "name": "Picture descriptions",
     "help": "The AI describing your pictures so it can find them later. Leave a box empty to use the model's own setting.",
     "fields": [("temperature", "describe_temperature", None, ""),
                ("reply", "describe_max_tokens", 300, ""),
                ("memory", "describe_num_ctx", None, "")]},
]
FIELDS = {key: (kind, default) for job in JOBS for kind, key, default, _ in job["fields"]}
CORES_KEY = "cpu_threads"


def get(config, key):
    """The saved value for this setting, or its default. None = the model's own setting."""
    kind, default = FIELDS[key]
    value = config.get(key, default)
    if value is None or value == "":
        return default
    return float(value) if kind == "temperature" else int(value)


def model_options(config, num_predict, num_ctx, temperature):
    """The 'options' sent to Ollama. Settings that are None are left out (Ollama decides)."""
    opts = {"num_predict": num_predict, "num_ctx": num_ctx, "temperature": temperature}
    threads = cpu_threads(config)
    if threads:
        opts["num_thread"] = threads
    return {k: v for k, v in opts.items() if v is not None}


# ---------- CPU cores ----------
_CORES = None


def _detect_cores():
    """Physical cores (what Ollama uses by default); logical processors if that can't be read."""
    system = platform.system()
    try:
        if system == "Windows":
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "(Get-CimInstance Win32_Processor | Measure-Object -Property NumberOfCores -Sum).Sum"],
                capture_output=True, text=True, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            n = int(out.stdout.strip())
        elif system == "Darwin":
            n = int(subprocess.run(["sysctl", "-n", "hw.physicalcpu"], capture_output=True, text=True,
                                   timeout=10).stdout.strip())
        else:
            text = open("/proc/cpuinfo", encoding="utf-8").read()
            pairs = set(re.findall(r"physical id\s*:\s*(\d+).*?core id\s*:\s*(\d+)", text, re.S))
            n = len(pairs)
        if n > 0:
            return n
    except Exception:
        pass
    return os.cpu_count() or 1


def cores():
    """How many CPU cores this computer has (checked once)."""
    global _CORES
    if _CORES is None:
        _CORES = _detect_cores()
    return _CORES


def cpu_threads(config):
    """The saved number of cores to use (never more than this computer has), or None = Ollama decides."""
    value = config.get(CORES_KEY)
    if not value:
        return None
    return max(1, min(int(value), cores()))


# ---------- the Settings page ----------
def page(config):
    """Everything the Settings page shows: each job with its boxes, and the CPU cores."""
    jobs = []
    for job in JOBS:
        boxes = []
        for kind, key, default, label in job["fields"]:
            lo, hi, step = RANGES[kind]
            box = {"key": key, "kind": kind, "label": label or KIND_LABEL[kind], "value": get(config, key),
                   "default": default, "min": lo, "max": hi, "step": step, "blank_ok": default is None}
            if kind == "memory":
                box["choices"] = list(MEMORY_SIZES)
            boxes.append(box)
        jobs.append({"id": job["id"], "name": job["name"], "help": job["help"], "boxes": boxes})
    n = cores()
    return {"jobs": jobs, "cores": n, "cpu_threads": cpu_threads(config) or n}


def clean(updates, config=None):
    """Checks the values from the Settings page. Returns {key: value}; raises ValueError with a plain message."""
    out = {}
    for key, value in (updates or {}).items():
        if key == CORES_KEY:
            n = int(value)
            if not 1 <= n <= cores():
                raise ValueError(f"CPU cores must be between 1 and {cores()}.")
            out[key] = n
            continue
        if key not in FIELDS:
            raise ValueError(f"Unknown setting: {key}")
        kind, default = FIELDS[key]
        name = KIND_LABEL[kind]
        if value is None or str(value).strip() == "":
            if default is not None:
                raise ValueError(f"{name} can't be empty.")
            out[key] = None
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{name} must be a number.")
        if kind == "memory":
            saved = (config or {}).get(key)
            if int(number) not in MEMORY_SIZES and int(number) != saved:      # a size saved before the list is kept
                raise ValueError(f"{name} must be one of: " + ", ".join(str(n) for n in MEMORY_SIZES) + ".")
            out[key] = int(number)
            continue
        lo, hi, _ = RANGES[kind]
        if not lo <= number <= hi:
            raise ValueError(f"{name} must be between {lo:g} and {hi:g}.")
        out[key] = round(number, 2) if kind == "temperature" else int(number)
    return out
