"""Where Audio Review keeps its files, and the pairing with the phone.

Standard library only, so both Anki and the helper can use it.

Everything lives in one folder, `CarReview` in your home folder (set CAR_REVIEW_HOME to use
another one, e.g. for testing). Deleting that folder removes Audio Review's voice, audio and
pairing completely; your Anki collection is never stored there.
"""

from __future__ import annotations

import ctypes
import json
import os
import sys
import time
from pathlib import Path

from .pairing import Pairing

HOME = Path(os.environ.get("CAR_REVIEW_HOME") or Path.home() / "CarReview")
CACHE = HOME / "audio-cache"         # voiced clips, kept permanently
STATUS = HOME / "status.json"        # the helper's last progress report
PAIRING = HOME / "pairing.json"      # the secret shared with the phone
INBOX = HOME / "inbox"               # decrypted grade files waiting to be applied
PACK = HOME / "outbox" / "pack.json"  # the latest audio list, for the helper to send
VENV = HOME / "venv"                 # the helper's own Python (made by voice setup)
VOICE_DIR = HOME / "voice"           # the voice model files

# CAR_REVIEW_RELAY points tests at a local `wrangler dev` relay.
RELAY = os.environ.get("CAR_REVIEW_RELAY") or "https://car-review-relay.ankicardreview.workers.dev/v1"
APP_URL = "https://ankicardreview.github.io/audio-review/"


def load_pairing(create: bool = True) -> Pairing:
    if PAIRING.exists():
        return Pairing.from_code(json.loads(PAIRING.read_text())["code"])
    if not create:
        raise SystemExit("not paired yet")
    pairing = Pairing.new()
    HOME.mkdir(parents=True, exist_ok=True)
    PAIRING.write_text(json.dumps({"code": pairing.code, "created": int(time.time())}))
    return pairing


def pairing_link(pairing: Pairing) -> str:
    # The secret goes after "#", which browsers never send to any server.
    return f"{APP_URL}#pair={pairing.code}"


# Which computer this is, for lists and answers when several computers share one phone.
COMPUTER = HOME / "computer.json"


def this_computer() -> dict:
    """{"id": a random id made once, "name": the computer's name}."""
    import platform
    import secrets

    try:
        me = json.loads(COMPUTER.read_text())
        if me.get("id"):
            return {"id": me["id"], "name": platform.node() or me.get("name") or "this computer"}
    except (OSError, ValueError):
        pass
    me = {"id": secrets.token_hex(6), "name": platform.node() or "this computer"}
    try:
        HOME.mkdir(parents=True, exist_ok=True)
        COMPUTER.write_text(json.dumps(me))
    except OSError:
        pass
    return me


# What the last send assumed: its fingerprints, and the phone's last list of clips (helper.py).
LIST_SENT = HOME / "list-sent.json"
HAVE_CACHE = HOME / "have.json"
# What the mailbox looked like the last time this computer looked (a send or a check for phone
# answers), for the bar on Anki's main screen. Never fetched on its own: no extra requests.
PHONE = HOME / "phone.json"


# Settings from Anki's own Python that would make the helper's Python load the wrong files. Anki
# on a Mac runs its own Python, and macOS passes __PYVENV_LAUNCHER__ on to programs it starts.
ANKI_PYTHON_VARS = ("PYTHONHOME", "PYTHONPATH", "PYTHONEXECUTABLE", "PYTHONSTARTUP", "PYTHONSAFEPATH",
                    "PYTHONNOUSERSITE", "__PYVENV_LAUNCHER__", "VIRTUAL_ENV")


def clean_env() -> dict:
    """This environment without Anki's Python settings: for starting the helper's Python."""
    return {k: v for k, v in os.environ.items() if k not in ANKI_PYTHON_VARS}


def note_phone(files: dict, uploaded_files: int = 0, uploaded_bytes: int = 0) -> None:
    """Record from one mailbox listing (name -> {size, updated}): audio the phone hasn't
    downloaded yet, its phone answers waiting here, and when it last reported its clips."""
    try:
        audio = [f for n, f in files.items() if n.startswith("audio/")]
        grades = [f for n, f in files.items() if n.startswith("grades/")]
        have = files.get("have") or {}
        HOME.mkdir(parents=True, exist_ok=True)
        PHONE.write_text(json.dumps({
            "checked": int(time.time()),
            "waiting": len(audio) + uploaded_files,
            "waiting_bytes": sum(f.get("size", 0) for f in audio) + uploaded_bytes,
            "grades": len(grades),
            "grades_at": max((f.get("updated", 0) for f in grades), default=0) // 1000,
            "have_at": (have.get("updated") or 0) // 1000,
        }))
    except (OSError, TypeError, ValueError):
        pass


def forget_what_phone_has() -> None:
    """A phone (re)pairing starts with no audio: make the next send check and send what's missing,
    instead of skipping because nothing changed on this computer."""
    for path in (LIST_SENT, HAVE_CACHE, PHONE):
        path.unlink(missing_ok=True)


def voice_options() -> dict:
    """How to run the voice, from Audio Review's Settings in Anki (saved in morning.json for the
    helper): processor threads (0: the gentle default), whether to use the graphics card, and how
    many copies of the voice to run on it (0: as many as its memory takes, up to 4)."""
    try:
        saved = json.loads((HOME / "morning.json").read_text())
    except (OSError, ValueError):
        saved = {}
    return {"threads": int(saved.get("voice_threads") or 0), "gpu": bool(saved.get("voice_gpu")),
            "copies": int(saved.get("voice_copies") or 0)}


# How Make audio for whole decks (the overnight job) runs on the processor: several copies of the
# voice side by side. Set by Settings ▸ Voice ▸ Test speed (helper speed-test); until then a
# moderate default from the cores and memory. Everyday jobs keep one gentle copy (voice.threads).
OVERNIGHT = HOME / "voice-overnight.json"
COPY_GB = 0.7  # memory one copy of the voice takes, with room to spare


def memory_gb() -> float:
    """This computer's memory, or 8 if it can't be read."""
    try:
        if sys.platform == "win32":
            class Status(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            st = Status()
            st.dwLength = ctypes.sizeof(Status)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
            return st.ullTotalPhys / 1e9
        if sys.platform == "darwin":
            import subprocess
            return int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True,
                                      timeout=10).stdout) / 1e9
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1e9
    except Exception:  # noqa: BLE001
        return 8.0


def most_copies() -> int:
    """The most copies worth trying: about one per two processor threads (two threads each), as
    memory allows (keeping 3 GB for everything else), at most 6."""
    by_cores = max(1, (os.cpu_count() or 4) // 2)
    by_memory = max(1, int((memory_gb() - 3) / COPY_GB))
    return max(1, min(6, by_cores, by_memory))


def overnight_plan() -> dict:
    """{copies, threads, secs, tested}: the speed test's choice for this computer, or a moderate
    default (half the copies worth trying) before any test."""
    cores = os.cpu_count() or 4
    try:
        saved = json.loads(OVERNIGHT.read_text())
        if saved.get("cores") == cores and saved.get("copies"):
            return saved
    except (OSError, ValueError):
        pass
    return {"copies": max(1, most_copies() // 2), "threads": 2 if cores >= 4 else 1, "secs": None, "tested": 0}


def overnight_speed() -> float | None:
    """Seconds a clip for Make audio for whole decks on the processor: from a whole run, or else
    the speed test; None before either."""
    plan = overnight_plan()
    return plan.get("measured") or plan.get("secs")


# This computer's measured voicing speed, for time estimates (written as clips are made).
VOICE_SPEED = HOME / "voice-speed.json"


def voice_speed() -> float | None:
    """Average seconds per clip on this computer, or None before any audio has been made."""
    try:
        data = json.loads(VOICE_SPEED.read_text())
        return data["secs"] / data["clips"] if data.get("clips", 0) >= 5 else None
    except (OSError, ValueError, KeyError, ZeroDivisionError):
        return None


def pid_alive(pid: int) -> bool:
    if sys.platform == "win32":
        k32 = ctypes.windll.kernel32
        k32.OpenProcess.restype = ctypes.c_void_p
        handle = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        k32.GetExitCodeProcess(ctypes.c_void_p(handle), ctypes.byref(code))
        k32.CloseHandle(ctypes.c_void_p(handle))
        return code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def missing_text(today: int, later: int, later_days: int = 1) -> str:
    """Cards not on the phone, split by day, in the same words everywhere: "12 of today's cards and
    80 for tomorrow". today: due today (or overdue); later: due on the coming days of the list."""
    when = "tomorrow" if later_days <= 1 else f"the next {later_days} days"
    parts = []
    if today:
        parts.append(f"{today:,} of today's cards")
    if later:
        parts.append(f"{later:,} {'card' if later == 1 else 'cards'} for {when}")
    return " and ".join(parts)
