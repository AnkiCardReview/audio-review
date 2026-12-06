"""Screenshots of Audio Review's own Anki windows (beyond the settings window, which
wizard_check.py covers), off-screen, in Anki's light and dark themes.

    python tools/anki_screens.py [--out local/screens] [--windows report,status] [--themes light,dark]

Needs the stand-in Anki's Python (dev/testing.md). Uses a throwaway CarReview folder and
collection, sends nothing, and fills forms with made-up text. To add a window, add an entry to
WINDOWS: the function that opens it, plus anything to set up first or type in.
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
TMP = Path(tempfile.mkdtemp(prefix="audio-review-screens-"))
os.environ["CAR_REVIEW_HOME"] = str(TMP / "home")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32":  # without a font folder the off-screen renderer draws every letter as a box
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
sys.path.insert(0, str(ROOT / "addon"))


def fill_report(window) -> None:
    from aqt.qt import QLineEdit, QPlainTextEdit

    window.findChild(QPlainTextEdit).setPlainText(
        "I closed Anki last night, but this morning the phone still said \"Waiting for your first audio "
        "list\". Around 8 am, on the laptop.")
    edits = [e for e in window.findChildren(QLineEdit) if e.isVisible()]
    if edits:
        edits[0].setText("pat@example.com")


def status_file(home: Path) -> None:
    home.mkdir(parents=True, exist_ok=True)
    now = int(time.time())
    (home / "status.json").write_text(json.dumps(
        {"state": "done", "ready": 415, "total": 415, "made": 12, "unvoiced": 0, "elapsed": 95,
         "made_at": now - 600, "updated": now - 500, "started": now - 600}))


# name: (function in anki_addon, set-up before opening, typing to do once open)
WINDOWS = {
    "report": ("report_problem", None, None),
    "report-filled": ("report_problem", None, fill_report),
    "status": ("show_status", status_file, None),
}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "local" / "screens")
    ap.add_argument("--windows", default=",".join(WINDOWS))
    ap.add_argument("--themes", default="light,dark")
    args = ap.parse_args()
    wanted = [w.strip() for w in args.windows.split(",") if w.strip()]
    for name in wanted:
        if name not in WINDOWS:
            sys.exit(f"Unknown window {name!r}. Known: {', '.join(WINDOWS)}")
    args.out.mkdir(parents=True, exist_ok=True)

    import aqt
    from anki.collection import Collection
    from aqt.qt import QApplication, QFont, QMainWindow, QMenu, QTimer
    from aqt.theme import Theme, WidgetStyle, theme_manager

    app = QApplication(sys.argv)
    if sys.platform == "win32":
        app.setFont(QFont("Segoe UI", 9))

    class Addons:
        config = {"decks": ["Medicine", "Pharmacology"], "profile": "Test", "setup_done": True}

        def getConfig(self, _name):  # noqa: N802 (Anki's names)
            return dict(self.config)

        def writeConfig(self, _name, config):  # noqa: N802
            self.config = dict(config)

        def setConfigAction(self, *_args):  # noqa: N802
            pass

    theme = {"now": Theme.LIGHT}
    mw = QMainWindow()
    mw.app = app
    mw.col = Collection(str(TMP / "collection.anki2"))
    mw.pm = SimpleNamespace(name="Test", profiles=lambda: ["Test"], theme=lambda: theme["now"],
                            get_widget_style=lambda: WidgetStyle.ANKI, auto_syncing_enabled=lambda: False,
                            sync_auth=lambda: None)
    mw.form = SimpleNamespace(menuTools=QMenu())
    mw.state = "overview"  # not the deck list, so Anki's main-screen box stays out of it
    mw.addonManager = Addons()
    aqt.mw = mw
    from car_review import anki_addon

    def settle(secs: float = 0.3) -> None:
        end = time.time() + secs
        while time.time() < end:
            app.processEvents()
            time.sleep(0.02)

    saved, problems = [], []
    for theme_name in [t.strip() for t in args.themes.split(",") if t.strip()]:
        theme["now"] = Theme.DARK if theme_name == "dark" else Theme.LIGHT
        theme_manager.apply_style()
        for name in wanted:
            func, setup, fill = WINDOWS[name]
            if setup:
                setup(Path(os.environ["CAR_REVIEW_HOME"]))
            before = {id(w) for w in app.topLevelWidgets() if w.isVisible()}
            done = {"file": None}

            def grab(tries: int = 0) -> None:
                # Works for windows that stay open and for message boxes that wait (exec):
                # timers still run inside a message box's own loop.
                window = app.activeModalWidget() or next(
                    (w for w in app.topLevelWidgets() if w.isVisible() and id(w) not in before and w is not mw), None)
                if window is None:
                    if tries < 50:
                        QTimer.singleShot(100, lambda: grab(tries + 1))
                    return
                if fill:
                    fill(window)
                settle()
                window.adjustSize()
                settle()
                path = args.out / f"anki-{name}-{theme_name}.png"
                window.grab().save(str(path))
                done["file"] = path
                window.close()

            QTimer.singleShot(200, grab)
            getattr(anki_addon, func)()
            for _ in range(60):
                if done["file"]:
                    break
                settle(0.1)
            (saved if done["file"] else problems).append(done["file"] or f"{name} ({theme_name}): no window appeared")
            settle(0.2)
    mw.col.close(downgrade=False)
    print(f"Anki windows, saved to {args.out}:")
    for item in saved:
        print("  " + item.name)
    if problems:
        print("Problems:")
        for item in problems:
            print("  " + item)
        sys.exit(1)


if __name__ == "__main__":
    main()
