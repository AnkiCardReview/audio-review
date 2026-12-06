"""Report a problem: the user's own words, plus what helps find the cause, sent to the relay.

Runs inside Anki (standard library and requests), so it works even when voice setup failed.
Never sent: card text, the pairing code or keys, audio, or the collection. Paths, the computer's
name, the profile's name and deck names are replaced by placeholders, and anything in quotes in
the logs is left out (older versions logged the first words of cards there). The user can read
everything before sending (What's sent), and save it to a file instead.
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import sys
import time
from pathlib import Path

from .common import HOME, PAIRING, PHONE, RELAY

LOG_LINES = {"helper.log": 250, "setup.log": 150}
STATUS_FILES = ["status.json", "last-sent.json", "voice-device.json", "voice-speed.json", "anki-engine.json",
                "update.json"]
SETTINGS = ["days_ahead", "voice_threads", "voice_gpu", "auto_apply", "auto_voice", "main_bar", "setup_done",
            "check_updates"]
MAX_BYTES = 90_000  # the relay takes at most 100 KB


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _tail(path: Path, lines: int) -> list[str]:
    try:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:]
    except OSError:
        return []


class Cleaner:
    """Replaces what could identify the user or their cards with placeholders."""

    def __init__(self, names: dict[str, str]) -> None:
        home = str(Path.home())
        pairs = {home: "~", home.replace("\\", "/"): "~", home.replace("\\", "\\\\"): "~"}
        user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
        for value, label in names.items():
            if value and len(value) >= 2:
                pairs[value] = label
        if len(user) >= 3:
            pairs[user] = "<user>"
        # Longest first, so a deck "Medicine::Cardio" goes before "Medicine".
        self.pairs = sorted(pairs.items(), key=lambda kv: -len(kv[0]))

    def __call__(self, text: str) -> str:
        for value, label in self.pairs:
            text = text.replace(value, label)
        # Anything quoted might be card text: keep only that something was there.
        return re.sub(r"[\"“][^\"”\n]{12,}[\"”]", "“…”", text)

    def deep(self, value):
        if isinstance(value, str):
            return self(value)
        if isinstance(value, list):
            return [self.deep(v) for v in value]
        if isinstance(value, dict):
            return {self(str(k)): self.deep(v) for k, v in value.items()}
        return value


def gather(message: str, contact: str, setting, anki: dict) -> dict:
    """The report. `setting` reads Audio Review's settings; `anki` holds what only Anki knows:
    {"version", "profile", "profiles"}."""
    from . import updates

    decks = list(setting("decks") or [])
    names = {platform.node(): "<computer>", anki.get("profile") or "": "<profile>"}
    for i, deck in enumerate(sorted(decks, key=len, reverse=True)):
        names[deck] = f"<deck {i + 1}>"
    for profile in anki.get("profiles") or []:
        names.setdefault(profile, "<another profile>")
    clean = Cleaner(names)

    box = None
    if PAIRING.exists():
        try:
            from .common import load_pairing
            box = load_pairing(create=False).box_id[:8]  # matches this computer's and phone's reports
        except Exception:  # noqa: BLE001 - a broken pairing file is worth reporting too
            box = "unreadable"
    try:
        free = shutil.disk_usage(HOME if HOME.exists() else Path.home()).free
    except OSError:
        free = None
    folder = {}
    if HOME.exists():
        for item in sorted(HOME.iterdir()):
            if item.name in ("pairing.json",):
                folder[item.name] = "present"
            elif item.is_dir():
                folder[item.name + "/"] = sum(1 for _ in item.iterdir()) if item.name != "venv" else "present"
            else:
                folder[item.name] = item.stat().st_size

    report = {
        "message": message.strip(),
        "contact": contact.strip(),
        "from": "computer",
        "sent": time.strftime("%Y-%m-%d %H:%M:%S %z"),
        "addon": updates.installed() or "not a test build (copied from source)",
        "anki": anki.get("version"),
        "system": {"os": platform.platform(), "machine": platform.machine(), "python": sys.version.split()[0],
                   "cores": os.cpu_count(), "disk_free_gb": round(free / 1e9, 1) if free else None},
        "phone_pairing": box,
        "profiles": {"count": len(anki.get("profiles") or []), "this_one_is_audio_reviews":
                     setting("profile") == anki.get("profile") if setting("profile") else "not set yet"},
        "settings": {**{key: setting(key) for key in SETTINGS}, "decks": len(decks)},
        "phone": _read_json(PHONE),
        "files": {name: _read_json(HOME / name) for name in STATUS_FILES if (HOME / name).exists()},
        "folder": folder,
        "logs": {name: _tail(HOME / name, n) for name, n in LOG_LINES.items()},
    }
    report = clean.deep(report)
    report["message"] = message.strip()  # the user's own words, as written
    report["contact"] = contact.strip()
    # Keep it under the relay's limit: shorten the logs first.
    while len(json.dumps(report)) > MAX_BYTES and any(report["logs"].values()):
        for name, lines in report["logs"].items():
            report["logs"][name] = lines[len(lines) // 4:] if len(lines) > 4 else []
    return report


class SendError(Exception):
    pass


def send(report: dict) -> int:
    """Sends the report; returns its number. Raises SendError with a plain-words reason."""
    import requests

    try:
        r = requests.post(f"{RELAY}/report", data=json.dumps(report).encode("utf-8"), timeout=30)
    except requests.RequestException as err:
        raise SendError("Couldn't reach the Audio Review server. Check your internet connection.") from err
    if r.status_code == 429:
        raise SendError("Too many reports from here today.")
    if r.status_code == 404:
        raise SendError("The Audio Review server doesn't take reports yet.")
    if not r.ok:
        raise SendError(f"The Audio Review server answered {r.status_code}.")
    return int(r.json().get("id", 0))


def save(report: dict, folder: Path | None = None) -> Path:
    """Saves the report as a text file (on the Desktop if there is one) and returns its path."""
    folder = folder or Path.home() / "Desktop"
    if not folder.is_dir():
        folder = Path.home()
    path = folder / f"Audio Review report {time.strftime('%Y-%m-%d %H%M')}.txt"
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return path

