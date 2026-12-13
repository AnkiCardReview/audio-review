"""Updates for test builds of the add-on, from the project's own website, until it's on AnkiWeb.

A release is `python tools/package_addon.py --release`, committed and pushed: it puts the add-on
file and `latest.json` (its build number, size and SHA-256) in `docs/addon/`, which GitHub Pages
serves. Each test build carries its own `build.json`.

- **When:** each time Anki opens, like Anki's own check for add-on updates, after each Anki sync
  (for people who leave Anki open for days), and from Tools ▸ Audio Review ▸ Check for updates. One small file (latest.json) is fetched; nothing about
  you or your cards is sent. Settings ▸ Options turns the automatic check off.
- **Nothing runs by itself:** a newer build shows in Anki's Audio Review box with an Update
  button. Updating downloads the file, checks its size and SHA-256, installs it with Anki's own
  installer (your settings are kept) and asks you to restart Anki.
- **Only test builds update this way:** an add-on copied from the source folder has no
  `build.json`, and one installed from AnkiWeb lives in a numbered folder and is updated by Anki.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
import time
from datetime import datetime
from pathlib import Path

from .common import HOME

ADDON_DIR = Path(__file__).resolve().parent
SITE = "https://ankicardreview.github.io/audio-review/addon/"
LATEST_URL = SITE + "latest.json"
FOUND = HOME / "update.json"  # what the last check found: {"checked": time, "latest": {...}}

_installed_now: dict | None = None  # set once an update is installed and waits for a restart


def installed() -> dict | None:
    """This add-on's build.json ({"version", "build", ...}), or None if it wasn't a test build."""
    try:
        return json.loads((ADDON_DIR / "build.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def updatable() -> bool:
    return ADDON_DIR.name == "car_review" and installed() is not None


def describe(build: dict) -> str:
    """'version 0.1.0 of 5 Dec 2026'."""
    when = datetime.fromtimestamp(int(build.get("build", 0)))
    return f"version {build.get('version', '?')} of {when.day} {when.strftime('%b %Y')}"


def fetch_latest() -> dict:
    """Ask the website for the newest test build. Runs in the background."""
    import requests

    response = requests.get(LATEST_URL, timeout=20, headers={"Cache-Control": "no-cache"})
    response.raise_for_status()
    latest = response.json()
    if not isinstance(latest.get("build"), int) or not latest.get("sha256") or not latest.get("file"):
        raise ValueError("the update information is incomplete")
    HOME.mkdir(parents=True, exist_ok=True)
    FOUND.write_text(json.dumps({"checked": int(time.time()), "latest": latest}))
    return latest


def newer(latest: dict | None, point_version: int) -> bool:
    mine = installed()
    return bool(latest and mine and int(latest.get("build", 0)) > int(mine.get("build", 0))
                and int(latest.get("min_point_version", 0)) <= point_version)


def waiting(point_version: int) -> dict | None:
    """The newer build the last check found, if any (for the box on Anki's main screen)."""
    if not updatable() or _installed_now:
        return None
    try:
        latest = json.loads(FOUND.read_text()).get("latest")
    except (OSError, ValueError):
        return None
    return latest if newer(latest, point_version) else None


def installed_now() -> dict | None:
    return _installed_now


def download(latest: dict) -> Path:
    """Download the add-on file and check it's exactly the one latest.json describes."""
    import requests

    name = Path(str(latest["file"])).name  # a plain file name next to latest.json, nothing else
    response = requests.get(SITE + name, timeout=120)
    response.raise_for_status()
    data = response.content
    if len(data) != int(latest.get("size", -1)) or hashlib.sha256(data).hexdigest() != latest["sha256"]:
        raise ValueError("the downloaded file doesn't match the update information (it may still be "
                         "on its way to the website: try again in a few minutes)")
    path = Path(tempfile.mkdtemp(prefix="audio-review-update-")) / "audio_review.ankiaddon"
    path.write_bytes(data)
    return path


def mark_installed(latest: dict) -> None:
    global _installed_now
    _installed_now = latest
