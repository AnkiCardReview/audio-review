"""Check the setup wizard without Anki running: a throwaway collection, an off-screen window,
and a stand-in for Anki's main window. Saves a screenshot of every step.

    python tools/wizard_check.py [--shots help/images] [--dark]

Needs Anki's GUI package from PyPI in the Python that runs it (`pip install "aqt[qt6]"`). Your
real collection and CarReview folder are never touched (CAR_REVIEW_HOME points to a temp folder).
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="car-review-wizard-"))
os.environ["CAR_REVIEW_HOME"] = str(TMP / "home")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
sys.path.insert(0, str(ROOT / "addon"))

from anki.collection import Collection  # noqa: E402

failures: list[str] = []


def check(ok: bool, what: str) -> None:
    print(("PASS " if ok else "FAIL ") + what)
    if not ok:
        failures.append(what)


def make_collection() -> Collection:
    col = Collection(str(TMP / "collection.anki2"))
    cloze = col.models.by_name("Cloze")
    for deck, count in (("Medicine", 3), ("Medicine::Cardio", 2), ("Pharmacology", 4), ("Empty", 0)):
        did = col.decks.id(deck)
        for i in range(count):
            note = col.new_note(cloze)
            note["Text"] = f"{deck} fact {i} is {{{{c1::answer {i}}}}}."
            col.add_note(note, did)
    return col


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", type=Path, default=TMP / "shots")
    ap.add_argument("--dark", action="store_true", help="Anki's dark theme (screenshots end in -dark)")
    args = ap.parse_args()
    args.shots.mkdir(parents=True, exist_ok=True)

    import car_review  # noqa: F401  (with no Anki window yet, this skips the menu setup)
    import aqt
    from aqt.qt import QApplication, QMainWindow, Qt

    app = QApplication(sys.argv)
    if sys.platform == "win32":
        from aqt.qt import QFont

        app.setFont(QFont("Segoe UI", 9))  # the off-screen renderer doesn't pick the system font itself

    class Addons:
        def __init__(self) -> None:
            self.config: dict = {}
            self.writes = 0

        def getConfig(self, _name):  # noqa: N802 (Anki's name)
            return dict(self.config)

        def writeConfig(self, _name, config):  # noqa: N802
            self.config = dict(config)
            self.writes += 1

    class MainWindow(QMainWindow):
        pass

    mw = MainWindow()
    mw.col = make_collection()
    from types import SimpleNamespace

    mw.pm = SimpleNamespace(name="Test")  # the Anki profile that's open
    mw.addonManager = Addons()
    aqt.mw = mw
    if args.dark:  # Anki's own dark theme, as its Preferences ▸ Theme ▸ Dark sets it
        from aqt.theme import Theme, WidgetStyle, theme_manager

        mw.app = app
        mw.pm.theme, mw.pm.get_widget_style = (lambda: Theme.DARK), (lambda: WidgetStyle.ANKI)
        theme_manager.apply_style()
    suffix = "-dark" if args.dark else ""

    from car_review import settings

    settings.tooltip = lambda *a, **k: print("tooltip:", a[0])
    started: list[str] = []

    def pretend_voice_setup(task=None) -> None:  # no real 340 MB download in a check
        started.append("voice setup")
        settings.job.running, settings.job.label, settings.job.fraction = True, "Installing the voice engine…", 0.4

    settings.start_voice_setup = pretend_voice_setup
    dialog = settings.SettingsDialog({}, settings.DEFAULTS, first_run=True)
    dialog.show()

    def settle(secs: float = 0.3) -> None:
        end = time.time() + secs
        while time.time() < end:
            app.processEvents()
            time.sleep(0.02)

    # Wait for the voice check (no voice in the temp folder, so "not set up").
    for _ in range(200):
        settle(0.05)
        if dialog.engine_checked:
            break
    check(dialog.engine_checked and dialog.engine is None, "voice check reports 'not set up' in an empty folder")
    settle(1.0)
    check(started == ["voice setup"], f"the voice download starts by itself, once ({started})")
    check("Getting the voice ready" in dialog.footer_text.text() and dialog.footer_button.text() == "Stop",
          "the bottom of the window shows it, with Stop")

    for i, name in enumerate(settings.STEPS):
        dialog.go(i)
        settle()
        if name == "Phone":
            # Don't put a real pairing code in screenshots.
            dialog.qr.setPixmap(settings.qr_pixmap(settings.APP_URL_FOR_SCREENSHOTS))
        dialog.grab().save(str(args.shots / f"wizard-{name.lower()}{suffix}.png"))
    check(dialog.pages.count() == len(settings.PAGES) and settings.STEPS == ["Decks", "Phone", "Done"],
          "three steps the first time (every page is built)")

    # Decks: the default is every top-level deck with cards due, in deck-list order.
    check(dialog.chosen_decks() == ["Medicine", "Pharmacology"], f"default decks {dialog.chosen_decks()}")
    items = {dialog.tree_item_name(i): i for i in dialog.all_items()}
    # Anki hides the empty Default deck, as in its deck list.
    check(set(items) == {"Empty", "Medicine", "Medicine::Cardio", "Pharmacology"}, f"deck tree {sorted(items)}")
    check(items["Medicine"].text(1) == "5", f"due count includes subdecks ({items['Medicine'].text(1)})")
    items["Medicine::Cardio"].setCheckState(0, Qt.CheckState.Checked)
    check(dialog.chosen_decks() == ["Medicine", "Pharmacology", "Medicine::Cardio"], "ticking adds to the play order")
    dialog.order.setCurrentRow(2)
    dialog.move_deck(-1)
    dialog.move_deck(-1)
    check(dialog.chosen_decks() == ["Medicine::Cardio", "Medicine", "Pharmacology"], "Up moves a deck up")
    dialog.move_deck(-1)
    check(dialog.chosen_decks()[0] == "Medicine::Cardio", "Up at the top does nothing")
    items["Pharmacology"].setCheckState(0, Qt.CheckState.Unchecked)
    check(dialog.chosen_decks() == ["Medicine::Cardio", "Medicine"], "unticking removes from the play order")
    items["Pharmacology"].setCheckState(0, Qt.CheckState.Checked)
    dialog.order.setCurrentRow(2)
    dialog.remove_deck()
    check(dialog.chosen_decks() == ["Medicine::Cardio", "Medicine"]
          and items["Pharmacology"].checkState(0) == Qt.CheckState.Unchecked, "Remove takes a deck out and unticks it")

    # Phone: a QR code for a pairing link, made without the helper.
    dialog.go(settings.STEPS.index("Phone"))
    settle()
    check(not dialog.qr.pixmap().isNull(), "QR code shown")
    pairing = settings.load_pairing()
    check(settings.pairing_link(pairing).startswith(settings.APP_URL_FOR_SCREENSHOTS + "#pair="), "pairing link")
    old = pairing.code
    settings.repair_pairing()
    check(settings.load_pairing().code != old, "a new code replaces the old one")

    # Done: says what's missing.
    dialog.go(settings.STEPS.index("Done"))
    settle()
    check("still downloading" in dialog.checklist.text(), "Done page says the voice is still downloading")
    check(not dialog.prepare_button.isEnabled(), "Make audio waits for the voice")
    settings.job.running = False

    # Options and saving.
    dialog.days.setValue(5)
    dialog.auto_apply.setChecked(True)
    dialog.save_button.click()  # the real button: it once saved without closing or saying so
    settle()
    check(not dialog.isVisible(), "Finish saves and closes the setup window")
    cfg = mw.addonManager.config
    check(cfg.get("decks") == ["Medicine::Cardio", "Medicine"] and cfg.get("days_ahead") == 5
          and cfg.get("auto_apply") is True and cfg.get("auto_voice") is True and cfg.get("setup_done") is True
          and cfg.get("profile") == "Test" and cfg.get("check_updates") is True,
          f"saved config {cfg}")

    # Reopening as settings shows the saved choices.
    again = settings.SettingsDialog(cfg, settings.DEFAULTS, first_run=False, start_at="Decks")
    check(again.chosen_decks() == ["Medicine::Cardio", "Medicine"], "reopened window keeps the deck order")
    check(again.days.value() == 5 and again.auto_apply.isChecked(), "reopened window keeps the options")
    check(again.save_button.text() == "Save", "settings mode says Save")
    names = [again.nav.item(i).text() for i in range(again.nav.count())]
    check(names == ["Decks", "Voice", "Phone & computers", "Options"], f"settings mode shows just the settings pages {names}")
    check(not again.next_button.isVisible() and not again.back_button.isVisible(), "settings mode has no Next/Back")
    again.show()
    for name in settings.SETTINGS_STEPS:
        again.go_to(name)
        settle()
        if name == "Phone":
            again.qr.setPixmap(settings.qr_pixmap(settings.APP_URL_FOR_SCREENSHOTS))
        again.grab().save(str(args.shots / f"settings-{name.lower()}{suffix}.png"))
    writes = mw.addonManager.writes
    again.auto_voice.setChecked(False)
    again.save_button.click()
    settle()
    check(mw.addonManager.writes == writes + 1 and mw.addonManager.config.get("auto_voice") is False,
          "Save writes the settings")
    check(not again.isVisible(), "Save closes the window")

    mw.col.close(downgrade=False)
    print(f"\nScreenshots: {args.shots}")
    print("All passed" if not failures else f"{len(failures)} failed")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
