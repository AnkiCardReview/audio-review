"""Anki's Audio Review box (main_bar.py) in a few made-up states, as HTML pages to look at.

    python tools/box_preview.py [--out local/screens/box]

Needs the stand-in Anki's Python (dev/testing.md). Writes one page per state and theme, framed
roughly like Anki's deck list in its light and dark themes; open them in a browser and take
screenshots. Uses a throwaway CarReview folder: nothing is sent, no real files are read.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
HOME = Path(tempfile.mkdtemp(prefix="audio-review-box-"))
os.environ["CAR_REVIEW_HOME"] = str(HOME)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT / "addon"))

NOW = int(time.time())
# name: (status.json, phone.json)
STATES = {
    "ready": ({"state": "done", "ready": 415, "total": 415, "unvoiced": 0, "updated": NOW - 300},
              {"waiting": False, "checked": NOW - 300}),
    "missing": ({"state": "done", "ready": 370, "total": 415, "unvoiced": 45, "updated": NOW - 300},
                {"waiting": False, "grades": 12, "checked": NOW - 300}),
    "old-send": ({"state": "done", "ready": 415, "total": 415, "unvoiced": 0, "updated": NOW - 2 * 86400},
                 {"waiting": True, "waiting_bytes": 14_000_000, "checked": NOW - 2 * 86400}),
    "unsent": ({"state": "done", "ready": 120, "total": 415, "unvoiced": 0, "unsent": 295, "updated": NOW - 300},
               {"waiting": False, "checked": NOW - 300}),
    "phone-away": ({"state": "done", "ready": 120, "total": 415, "unvoiced": 30, "unsent": 265, "phone_away": True,
                    "updated": NOW - 60}, {"waiting": False, "checked": NOW - 60}),
    "sending": ({"state": "sending", "ready": 200, "total": 415, "made": 0, "updated": NOW - 5, "started": NOW - 40},
                {"waiting": False, "checked": NOW - 300}),
    "making": ({"state": "preparing audio ahead", "made": 40, "total": 90, "updated": NOW - 20, "started": NOW - 60},
               {"waiting": False, "checked": NOW - 300}),
}
THEMES = {"light": ("#ffffff", "#000000"), "dark": ("#2c2c2c", "#e8e8e8")}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "local" / "screens" / "box")
    ap.add_argument("--auto-voice", action="store_true", help="as if Make audio by itself when I close Anki is on")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    import aqt
    from anki.collection import Collection
    from aqt.qt import QApplication, QMainWindow, QMenu

    app = QApplication(sys.argv)
    mw = QMainWindow()  # enough of Anki's main window for the add-on to load (as anki_screens.py)
    mw.app = app
    mw.col = Collection(str(HOME / "collection.anki2"))
    mw.pm = SimpleNamespace(name="Test", profiles=lambda: ["Test"], auto_syncing_enabled=lambda: False,
                            sync_auth=lambda: None)
    mw.form = SimpleNamespace(menuTools=QMenu())
    mw.state = "overview"
    mw.addonManager = SimpleNamespace(getConfig=lambda _n: {}, writeConfig=lambda *_a: None,
                                      setConfigAction=lambda *_a: None)
    aqt.mw = mw
    from car_review import main_bar

    config = {"decks": ["Medicine"], "profile": "Test", "days_ahead": 1, "auto_voice": args.auto_voice, "main_bar": True}
    main_bar._setting = config.get
    (HOME / "pairing.json").write_text("{}")
    lock = HOME / "helper.lock"
    for name, (status, phone) in STATES.items():
        (HOME / "status.json").write_text(json.dumps(status))
        (HOME / "phone.json").write_text(json.dumps(phone))
        if name in ("making", "sending"):
            lock.write_text(str(os.getpid()))  # a live process: "working now"
        elif lock.exists():
            lock.unlink()
        box = main_bar.bar_html()
        for theme, (bg, fg) in THEMES.items():
            page = (f"<!doctype html><meta charset=utf-8><body style='background:{bg};color:{fg};"
                    f"font:13px \"Segoe UI\",sans-serif;padding:24px;width:640px'>{box}</body>")
            (args.out / f"box-{name}-{theme}.html").write_text(page, encoding="utf-8")
    print(f"Wrote {len(STATES) * len(THEMES)} pages to {args.out}")


if __name__ == "__main__":
    main()
