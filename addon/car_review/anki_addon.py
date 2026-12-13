"""Anki side of Audio Review.

Automatic:
- First run: the setup wizard (settings.py) opens by itself, once.
- When Anki opens (after its opening sync): if there are phone answers, show what they'd do,
  with an Apply button. Then remind you if upcoming cards still need audio.
- While Anki is open, like Anki's own sync, nothing runs on a timer: after each Anki sync phone
  grades are picked up the same way and a fresh list goes to the phone if your cards changed;
  after a review session on the laptop a fresh list goes out, so the phone never replays cards
  you've already done here.
- These sends update the phone's card list only: they never make audio and never upload it. Audio
  goes to the phone on Send to phone, live while Audio Review is open on the phone (helper.py,
  LIVE_WINDOW), so nothing big ever waits on the shared relay. The Audio Review box says whether
  the coming days' cards all have audio, and how many are on the phone.
- When Anki closes: send the list (today plus the next few days, and the next day's exact cards).
  If "auto_voice" is on and the laptop is plugged in, missing audio is made too, after Anki has
  closed; it goes to the phone at the next Send to phone.

Anki's main screen has an Audio Review bar (main_bar.py): what was last sent and what the phone has
picked up, what's running now (with Stop), and Send to phone, Make audio for today and tomorrow, Check phone and Settings buttons.

Tools ▸ Audio Review menu: Settings, Send to phone, Make audio for today and tomorrow, Make audio for whole decks,
Apply phone answers, Connect phone, Status, Audio stats, Help.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from anki.collection import OpChanges
from aqt import gui_hooks, mw
from aqt.operations import CollectionOp, QueryOp
from aqt.qt import QAction, QCheckBox, QDialog, QDialogButtonBox, QLabel, QMenu, QMessageBox, QScrollArea, QTimer, QVBoxLayout
from aqt.utils import askUser, openLink, showInfo, showText, showWarning, tooltip

from . import main_bar, updates, voice_setup
from .apply import Plan, apply_plan, from_another_collection, plan_grades
from .builder import build_pack
from .common import CACHE, HOME, INBOX, PACK, STATUS, clean_env, voice_speed
from .power import on_charger
from .settings import DEFAULTS, HELP_URL, open_settings

ADDON_DIR = Path(__file__).resolve().parent


def setting(key: str):
    return (mw.addonManager.getConfig(__name__) or {}).get(key, DEFAULTS[key])


# ---------- One Anki profile ----------
# The settings and the phone pairing belong to the computer, not to an Anki profile. With several
# profiles (two people sharing a computer, or two collections) Audio Review works in one only:
# otherwise one profile's list would replace the other's on the phone, and phone answers could be
# applied to the wrong collection. Other profiles don't send, check the phone or apply anything.

def audio_profile() -> str:
    return str(setting("profile") or "")


def in_audio_profile() -> bool:
    """True in the profile Audio Review works in (and before it has one)."""
    return not audio_profile() or (mw.pm is not None and mw.pm.name == audio_profile())


def claim_profile_if_unset() -> None:
    """The first time a profile opens: the profile that last sent a list (installs from before
    this setting), or else this one."""
    if audio_profile():
        return
    try:
        earlier = json.loads((HOME / "morning.json").read_text()).get("profile") or ""
    except (OSError, ValueError):
        earlier = ""
    config = mw.addonManager.getConfig(__name__) or {}
    config["profile"] = earlier or mw.pm.name
    mw.addonManager.writeConfig(__name__, config)


def use_in_this_profile() -> None:
    """Move Audio Review to the profile that's open (the box's button, or after asking)."""
    old, new = audio_profile(), mw.pm.name
    if not askUser(f"Audio Review works in the Anki profile “{old}” on this computer. Use it in “{new}” instead?\n\n"
                   f"Your phone then gets this profile's cards, and “{old}” stops sending. Phone answers that "
                   f"aren't applied in “{old}” yet stay on the relay for 3 days: to keep them, open “{old}” "
                   "and apply them first.\n\nNext, choose this profile's decks."):
        return
    config = mw.addonManager.getConfig(__name__) or {}
    config["profile"] = new
    mw.addonManager.writeConfig(__name__, config)
    main_bar.redraw()
    open_settings("Decks")


def other_profile() -> bool:
    """True, after offering to move it here, when Audio Review works in another profile."""
    if in_audio_profile():
        return False
    use_in_this_profile()
    return not in_audio_profile()


# ---------- Running the helper ----------

def helper_python(windowless: bool = False) -> Path:
    if setting("python"):
        return Path(setting("python"))
    return voice_setup.helper_python(windowless)


def helper_command(*args: str, windowless: bool = False) -> list[str]:
    python = helper_python(windowless)
    if not python.exists():
        raise RuntimeError("Audio Review's voice isn't set up on this computer yet. "
                           "Open Tools ▸ Audio Review ▸ Settings ▸ Voice and press “Set up the voice”.")
    # The add-on's folder is "car_review" when copied from GitHub, or a number when installed from AnkiWeb.
    return [str(python), "-m", f"{ADDON_DIR.name}.helper", *args]


def _flags(detached: bool) -> int:
    if sys.platform != "win32":
        return 0
    return subprocess.CREATE_NO_WINDOW | (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP if detached else 0)


def run_helper(*args: str) -> subprocess.CompletedProcess:
    """Run a short helper command and wait for it (safe to call from a background op)."""
    return subprocess.run(helper_command(*args), capture_output=True, text=True, timeout=180,
                          cwd=str(ADDON_DIR.parent), creationflags=_flags(False), env=clean_env())


def start_helper(*args: str) -> None:
    """Start the helper on its own; it keeps running after Anki closes. Always pythonw.exe: the
    venv's python.exe is a launcher that starts the real Python, which, detached from any
    console, would open a blank console window of its own.

    No sends or audio while an installed update waits for Anki's restart: the helper would run the
    new files while Anki still runs the old ones (so closing Anki then sends nothing and makes no
    audio). Small clean-ups (delete-grades, join-cancel) still run."""
    if updates.installed_now() and args and args[0] in ("send", "prepare"):
        print(f"Audio Review: not starting the helper ({args[0] if args else ''}) until Anki restarts after the update")
        return
    subprocess.Popen(helper_command(*args, windowless=True), cwd=str(ADDON_DIR.parent), creationflags=_flags(True),
                     start_new_session=sys.platform != "win32", env=clean_env())


# ---------- Sending ----------

def missing_audio(pack: dict) -> int:
    return sum(1 for c in pack["cards"]
               if not (CACHE / f"{c['q_audio']}.mp3").exists() or not (CACHE / f"{c['a_audio']}.mp3").exists())


_last_sent_mod = None  # the collection's modified time when the last list was sent


def start_send(pack: dict, voice: bool, window: bool = False, live: bool = False) -> None:
    """Hand the list to the helper. Making audio always shows a window, and so does anything that
    runs after Anki closes (window=True). A quick send while Anki is open (a few seconds) runs
    without one and shows in the Audio Review box on Anki's main screen. live: Send to phone,
    which hands the audio over while the phone is open."""
    global _last_sent_mod
    if updates.installed_now():
        return  # until Anki restarts with the update (start_helper)
    pack["voice_missing"] = voice
    pack["live"] = live
    PACK.parent.mkdir(parents=True, exist_ok=True)
    PACK.write_text(json.dumps(pack), encoding="utf-8")
    quiet = not window and not live and not (voice and missing_audio(pack))
    remember_settings()  # before the helper starts: it reads them for the next day's list
    start_helper("send", "--pack", str(PACK), *(["--no-window"] if quiet else []))
    try:
        _last_sent_mod = mw.col.mod if mw.col else None
    except Exception:
        _last_sent_mod = None


def remember_settings() -> None:
    """Save what the helper needs to make the next day's list from a copy of the collection, and
    remove the 4:30 am task that earlier versions added."""
    from . import morning

    try:
        morning.save_settings(
            profile=mw.pm.name,
            collection=mw.pm.collectionPath(),
            decks=setting("decks"),
            days_ahead=int(setting("days_ahead")),
            auto_voice=bool(setting("auto_voice")),
            rollover=int(mw.col.get_config("rollover", 4)),
            voice_threads=int(setting("voice_threads") or 3),
            voice_gpu=bool(setting("voice_gpu")),
            voice_copies=int(setting("voice_copies") or 0),
            # The helper's copy of Anki's engine must be this version (helper.next_day adds it).
            anki_version=voice_setup.running_anki_version(),
        )
        marker = HOME / "morning-task.json"
        if marker.exists():
            run_helper("unschedule")
            marker.unlink()
    except Exception as err:  # never let this get in the way of sending
        print(f"Audio Review: couldn't save the settings for the next day's list: {err}")


def audio_label(days_ahead: int) -> str:
    """The button that makes the audio, by hand: 'Make audio for today and tomorrow'."""
    return "Make audio for today and tomorrow" if days_ahead == 1 else f"Make audio for the next {days_ahead + 1} days"


def stop_voice_setup() -> None:
    """The box's Stop for the voice download (it carries on from there next time)."""
    from .settings import job

    job.cancel = True


def stop_running() -> None:
    """Stop whatever Audio Review is doing in the background (Anki's box ▸ Stop)."""
    try:
        run_helper("stop")
        tooltip("Audio Review stopped. Audio made so far is kept.", period=5000)
    except Exception as err:  # noqa: BLE001
        showWarning(f"Couldn't stop it: {err}")


def build(col) -> dict:
    return build_pack(col, setting("decks"), days_ahead=int(setting("days_ahead")))


def need_setup() -> bool:
    """True (after offering the settings window) while decks or the voice are still missing, or
    when Audio Review works in another profile, or after an update until Anki restarts."""
    if updates.installed_now():
        showInfo("Audio Review was just updated. Restart Anki first, then try again: until then the new "
                 "version isn't fully running.")
        return True
    if other_profile():
        return True
    if not setting("decks"):
        if askUser("Choose which decks to hear as audio first. Open Audio Review settings?"):
            open_settings("Decks")
        return True
    if not helper_python().exists():
        if askUser("The voice isn't set up on this computer yet (a one-time download). Set it up now?"):
            open_settings("Voice")
        return True
    return False


def no_cards_message(pack: dict) -> str:
    skipped = pack.get("skipped") or {}
    if skipped.get("not a cloze card"):
        return ("No cards to send: Audio Review only plays cloze cards, and the chosen decks have none due. "
                "Choose other decks in Tools ▸ Audio Review ▸ Settings.")
    return "No cards are due in your audio decks today or in the next few days."


def send_to_car() -> None:
    """Send to phone: make any missing audio (while plugged in), then hand it to the phone while
    Audio Review is open on it. Only what the phone doesn't have goes, a little at a time."""
    if need_setup():
        return

    def done(pack: dict) -> None:
        if not pack["cards"]:
            showInfo(no_cards_message(pack))
            return
        missing = missing_audio(pack)
        voice = True
        if missing and not on_charger():
            # Audio is only made while plugged in (it takes a while and uses a lot of power). Ask
            # rather than quietly sending only what's ready.
            voice = askUser(
                f"{missing:,} cards need audio first, and your computer is on battery. Audio is only made "
                "while it's plugged in.\n\nYes: plug in now, and it starts as soon as you do (the window "
                "says it's waiting meanwhile).\nNo: send just the cards that already have audio.")
        start_send(pack, voice=voice, window=True, live=True)
        tooltip("Open Audio Review on your phone and keep its screen on: the audio goes straight to it.",
                period=10000)

    QueryOp(parent=mw, op=build, success=done).with_progress("Building the card list…").run_in_background()


def prepare_audio() -> None:
    """Make missing audio for the coming days, then send everything."""
    if need_setup():
        return
    if not on_charger() and not askUser(
            "Your computer is on battery. Audio is only made while it's plugged in, so it will wait "
            "until you plug in. Start anyway?"):
        return

    def done(pack: dict) -> None:
        if not pack["cards"]:
            showInfo(no_cards_message(pack))
            return
        missing = missing_audio(pack)
        start_send(pack, voice=True, window=True)  # pressed by hand: always show what it's doing
        tooltip(f"Making audio for {missing} cards, in its own window. Then, to put it on your phone: open "
                "Audio Review on the phone and press Send to phone.", period=10000)

    QueryOp(parent=mw, op=build, success=done).with_progress("Building the card list…").run_in_background()


def missing_clips(cards: list[dict]) -> int:
    """Clips these cards need that aren't made yet (shared clips counted once)."""
    names = {c[k] for c in cards for k in ("q_audio", "a_audio")}
    return sum(1 for n in names if not (CACHE / f"{n}.mp3").exists())


def how_long(clips: int) -> str:
    """'about 6 h 50 min on this computer', from its measured speed."""
    secs = voice_speed()
    if secs is None:
        return ("this computer's speed isn't known yet (it's measured as audio is made; as a guide, "
                "a slow laptop takes about 5 seconds a clip, a fast desktop under 1)")
    total = clips * secs
    if total < 3600:
        return f"about {max(1, round(total / 60))} min on this computer"
    return f"about {int(total // 3600)} h {round(total % 3600 / 60)} min on this computer"


def prepare_whole_decks() -> None:
    """Make audio for every card in the audio decks, the ones needed soonest first (Tools ▸ Audio
    Review ▸ Make audio for whole decks). Only when asked: on a slow computer it takes hours."""
    if need_setup():
        return
    from .builder import whole_deck_cards

    def done(cards: list[dict]) -> None:
        active = [c for c in cards if not c["suspended"]]
        suspended = [c for c in cards if c["suspended"]]
        todo = missing_clips(active)
        extra = missing_clips(active + suspended) - todo
        box = QMessageBox(mw)
        box.setWindowTitle("Audio Review: make audio for whole decks")
        box.setText(
            f"Your audio decks have {len(active):,} cards that work as audio. "
            + (f"<b>{todo:,} clips</b> still need audio: {how_long(todo)}." if todo else "All of them already have audio.")
            + "<br><br>Cards are done in the order you'll need them: the next reviews first, then later ones, "
            "then cards you haven't started yet. It runs in the background at low priority and only while "
            "plugged in. You can pause or stop it, and it carries on where it stopped next time.")
        include = None
        if extra:
            include = QCheckBox(f"Also suspended cards: {len(suspended):,} cards, {extra:,} clips ({how_long(extra)})")
            box.setCheckBox(include)
        start = box.addButton("Start", QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        if box.clickedButton() is not start:
            return
        chosen = active + (suspended if include and include.isChecked() else [])
        if not missing_clips(chosen):
            tooltip("Audio Review: all those cards already have audio.")
            return
        if not on_charger() and not askUser("Your computer is on battery. Audio is only made while it's "
                                            "plugged in, so it will wait until you plug in. Start anyway?"):
            return
        remember_settings()  # so the helper uses the current voice settings
        path = HOME / "outbox" / "whole-decks.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"cards": chosen}), encoding="utf-8")
        start_helper("prepare", "--pack", str(path))
        tooltip("Making audio for your whole decks. Progress shows in its own window.", period=8000)

    QueryOp(parent=mw, op=lambda col: whole_deck_cards(col, setting("decks"), include_suspended=True),
            success=done).with_progress("Counting cards…").run_in_background()


def on_close() -> None:
    """Send the list when Anki closes. Never blocks closing for more than the few seconds the
    list takes to build, and never raises."""
    try:
        if (not in_audio_profile() or not setting("decks") or not mw.col or not helper_python().exists()
                or updates.installed_now()):
            return  # after an update, nothing runs until Anki has restarted with it
        pack = build(mw.col)
        start_send(pack, voice=bool(setting("auto_voice")) and on_charger(), window=True)
    except Exception as err:  # closing Anki must never fail because of Audio Review
        print(f"Audio Review: couldn't send on close: {err}")


# ---------- When Anki opens ----------

_startup_pending = False


def on_profile_open() -> None:
    global _startup_pending
    _startup_pending = False
    claim_profile_if_unset()
    QTimer.singleShot(10_000, check_for_updates)  # once per Anki start, in any profile
    if not in_audio_profile():
        return  # Audio Review's box offers to move it here
    config = mw.addonManager.getConfig(__name__) or {}
    if not config.get("decks") and not config.get("setup_done"):
        # First run: open the setup wizard once Anki has settled. Only once; after that it's in
        # Tools ▸ Audio Review ▸ Settings.
        config["setup_done"] = True
        mw.addonManager.writeConfig(__name__, config)
        QTimer.singleShot(3_000, first_run)
        return
    _startup_pending = True
    # If Anki syncs on open, wait for that sync so phone reviews are known; otherwise go now.
    syncs_on_open = mw.pm.auto_syncing_enabled() and bool(mw.pm.sync_auth())
    QTimer.singleShot(60_000 if syncs_on_open else 2_000, startup_check)


def first_run() -> None:
    open_settings(first_run=True)


def on_sync_finished() -> None:
    if _startup_pending:
        startup_check()
    else:
        keep_in_step_soon()
        check_for_updates(after_sync=True)  # for people who leave Anki open for days


# ---------- Keeping the phone in step while Anki stays open ----------

_keep_timer: QTimer | None = None
_busy = False


def keep_in_step_soon(delay_ms: int = 5_000) -> None:
    """Pick up phone answers and send a fresh list shortly (calls close together count once)."""
    global _keep_timer
    if _keep_timer is None:
        _keep_timer = QTimer(mw)
        _keep_timer.setSingleShot(True)
        _keep_timer.timeout.connect(keep_in_step)
    _keep_timer.start(delay_ms)


def keep_in_step() -> None:
    global _busy
    if (_busy or _startup_pending or not in_audio_profile() or not mw.col or not setting("decks")
            or not helper_python().exists() or updates.installed_now()):
        return
    if mw.state == "review":  # never change cards under you while you review
        keep_in_step_soon(120_000)
        return
    _busy = True

    def finished() -> None:
        global _busy
        _busy = False
        send_if_changed()

    check_grades(mode="auto", then=finished)


def send_if_changed() -> None:
    """Send a fresh list if the collection changed since the last one (reviews on the laptop,
    applied phone answers, a sync). Quick and windowless: it never makes audio (that's the Make
    audio button, or closing Anki with auto_voice on); the box shows what still needs it."""
    if not mw.col or mw.col.mod == _last_sent_mod or not in_audio_profile():
        return

    def done(pack: dict) -> None:
        if pack["cards"]:
            start_send(pack, voice=False)

    QueryOp(parent=mw, op=build, success=done).failure(lambda err: print(f"Audio Review: {err}")).run_in_background()


def on_state_change(new_state: str, old_state: str) -> None:
    # After reviewing on the laptop, a fresh list so the phone doesn't play those cards again.
    # Phone answers are only picked up when Anki syncs, opens or closes (like Anki's own sync).
    if old_state == "review" and new_state != "review":
        QTimer.singleShot(5_000, send_if_changed)


def startup_check() -> None:
    global _startup_pending
    if not _startup_pending:
        return
    _startup_pending = False
    if not in_audio_profile() or not setting("decks") or not helper_python().exists():
        return
    # Then a fresh list, even when nothing in the collection changed: an update to the add-on can
    # change what's spoken (pronunciation fixes), and the helper sends nothing if the list is the same.
    check_grades(mode="startup", then=send_if_changed)


def remind_about_audio() -> None:
    if setting("auto_voice"):
        return  # made automatically when Anki closes while plugged in

    def done(pack: dict) -> None:
        missing = missing_audio(pack)
        if missing:
            tooltip(f"Audio Review: {missing} cards in the next {int(setting('days_ahead')) + 1} days have no audio yet. "
                    "When plugged in, open Audio Review on your phone and press Send to phone.", period=12000)

    QueryOp(parent=mw, op=build, success=done).run_in_background()


# ---------- Applying phone answers ----------

_declined: set = set()  # grade sets you pressed Cancel on: not offered again by the automatic checks


def check_grades(mode: str = "manual", then=None) -> None:
    """mode: "startup" (Anki just opened), "auto" (while open, quietly) or "manual" (the menu)."""
    on_startup = mode != "manual"
    finish = then or (lambda: None)
    def fetch_and_plan(col):
        result = run_helper("fetch-grades")
        if result.returncode != 0:
            detail = (result.stderr.strip().splitlines() or [""])[-1][:300]
            raise RuntimeError("Couldn't download your phone answers. Check your internet connection, then try "
                               f"Tools ▸ Audio Review ▸ Apply phone answers.\n\nDetails: {detail}")
        names, files = [], []
        for name in json.loads(result.stdout.strip() or "[]"):
            path = INBOX / (name.replace("/", "_") + ".json")
            data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
            if data is not None and from_another_collection(col, data):
                # Not this collection's: never applied or deleted from here (see apply.py).
                print(f"Audio Review: left {name} alone: none of its cards are in this collection")
                continue
            names.append(name)
            if data is not None:
                files.append(data)
        return (plan_grades(col, files) if files else None), names

    def after() -> None:
        if mode == "startup":
            remind_about_audio()
        finish()

    def done(result) -> None:
        plan, names = result
        if plan is None or (not plan.cards and not plan.skip_tags):
            if names:
                start_helper("delete-grades", *names)
            if mode == "manual":
                tooltip("No phone answers waiting. After a session, check that the phone shows “✓ all” "
                        "next to Grades uploaded.", period=8000)
            after()
            return
        key = (tuple(names), plan.grade_count)
        if on_startup and setting("auto_apply") and not plan.late_days:
            apply_now(plan, names, allow_late=False, then=after)
        elif mode == "auto" and key in _declined:
            finish()  # you said Cancel to exactly these; Tools ▸ Audio Review ▸ Apply phone answers offers them again
        else:
            confirm_apply(plan, names, then=after, on_cancel=lambda: _declined.add(key))

    def failed(err: Exception) -> None:
        if mode == "startup":
            tooltip("Audio Review: couldn't check for phone answers (are you offline?). "
                    "Try Tools ▸ Audio Review ▸ Apply phone answers later.", period=8000)
        if mode == "manual":
            showWarning(str(err))
        else:
            print(f"Audio Review: {err}")
        finish()

    op = QueryOp(parent=mw, op=fetch_and_plan, success=done).failure(failed)
    (op if on_startup else op.with_progress("Checking phone answers…")).run_in_background()


def apply_car_grades() -> None:
    if need_setup():
        return
    check_grades(mode="manual")


def confirm_apply(plan: Plan, names: list[str], then=None, on_cancel=None) -> None:
    from collections import Counter

    from .apply import LABELS

    counts = Counter(LABELS[g["rating"]] for c in plan.cards for g in c.grades)
    summary = ", ".join(f"{counts[label]} {label}" for label in ("Good", "Again", "Hard", "Easy") if counts[label]
                        or label in ("Good", "Again"))

    dialog = QDialog(mw)
    dialog.setWindowTitle("Audio Review: apply phone answers")
    layout = QVBoxLayout(dialog)
    lines = [f"<b>{plan.grade_count} answers from the phone for {len(plan.cards)} cards</b> ({summary})."]
    if plan.skip_tags:
        lines.append(f"{len(plan.skip_tags)} card(s) you skipped as not audio-friendly will be tagged "
                     "<i>audio-review::skip</i> and left out of future audio lists.")
    if plan.skipped:
        lines.append("Not applied: " + ", ".join(f"{v} {k}" for k, v in plan.skipped.items()) + ".")
    lines.append("Anki makes a backup first, and <b>Edit ▸ Undo</b> reverts all of it in one step.")
    text = QLabel("<br><br>".join(lines))
    text.setWordWrap(True)
    layout.addWidget(text)

    preview = QLabel("<br>".join(f"{c.preview}" for c in plan.cards[:40])
                     + (f"<br>… and {len(plan.cards) - 40} more" if len(plan.cards) > 40 else ""))
    scroll = QScrollArea()
    scroll.setWidget(preview)
    scroll.setMaximumHeight(220)
    layout.addWidget(QLabel("First answer for each card (what Anki will do):"))
    layout.addWidget(scroll)

    late = None
    if plan.late_days:
        late = QCheckBox("Some answers are from an earlier day. Apply them anyway "
                         "(their next interval is counted from today, so it lands about a day later).")
        late.setChecked(False)
        layout.addWidget(late)

    buttons = QDialogButtonBox()
    apply_button = buttons.addButton("Apply", QDialogButtonBox.ButtonRole.AcceptRole)
    buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    apply_button.setDefault(True)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        if on_cancel:
            on_cancel()
        if then:
            then()
        return
    apply_now(plan, names, allow_late=bool(late and late.isChecked()), then=then)


def apply_now(plan: Plan, names: list[str], allow_late: bool, then=None) -> None:
    report_box: dict = {}

    def op(col):
        # With several computers on one phone: make sure no other computer is applying these
        # same answers right now (helper.claim_grades). A failed check doesn't stop a lone computer.
        try:
            claim = json.loads(run_helper("claim-grades", *names).stdout.strip() or "{}") if names else {}
        except Exception as err:  # noqa: BLE001 - offline etc.: Anki's own record still prevents repeats after a sync
            print(f"Audio Review: couldn't check other computers: {err}")
            claim = {}
        if claim.get("ok") is False:
            raise OtherComputerApplying(claim.get("by") or "your other computer")
        mw.create_backup_now()  # waits until the backup is written
        report = apply_plan(col, plan, allow_late=allow_late)
        report_box["report"] = report
        return report.changes or OpChanges()  # nothing changed when late grades were held back

    def done(_changes) -> None:
        r = report_box["report"]
        summary = [f"Applied {sum(r.applied.values())} phone answers to {r.cards} cards "
                   "(" + ", ".join(f"{r.applied.get(label, 0)} {label}" for label in ("Good", "Again", "Hard", "Easy")
                                   if r.applied.get(label) or label in ("Good", "Again")) + ")."]
        if r.tagged:
            summary.append(f"Tagged {r.tagged} card(s) as not audio-friendly.")
        if r.skipped:
            summary.append("Not applied: " + ", ".join(f"{v} {k}" for k, v in r.skipped.items()) + ".")
        if r.mismatches or r.failures:
            summary.append("\nProblems (please report these):\n" + "\n".join(r.mismatches + r.failures))
            showWarning("\n".join(summary))
        else:
            tooltip("<br>".join(summary) + "<br>Edit ▸ Undo reverts it. Sync when you're ready.", period=10000)
        if not r.failures and not (plan.late_days and not allow_late):
            start_helper("delete-grades", *names)
        if then:
            then()

    def failed(err: Exception) -> None:
        if isinstance(err, OtherComputerApplying):
            tooltip(f"Audio Review: {err.by} is applying these phone answers right now. Sync Anki in a minute "
                    "and they'll be here, already applied.", period=10000)
        else:
            showWarning(f"Audio Review couldn't apply the phone answers: {err}")
        if then:
            then()

    CollectionOp(parent=mw, op=op).success(done).failure(failed).run_in_background()


class OtherComputerApplying(Exception):
    def __init__(self, by: str) -> None:
        super().__init__(f"{by} is applying these answers")
        self.by = by


# ---------- Updates (test builds, from the project's website; updates.py) ----------

_checked_updates = False


def anki_point_version() -> int:
    from anki.utils import point_version

    return point_version()


def check_for_updates(manual: bool = False, after_sync: bool = False) -> None:
    """When Anki opens and after each Anki sync (if Settings ▸ Options allows it), and from the menu.
    Only fetches latest.json (one small file); a newer build shows in Audio Review's box with an
    Update button, and once installed the box says to restart Anki until it is."""
    global _checked_updates
    if not manual:
        if ((_checked_updates and not after_sync) or not setting("check_updates") or not updates.updatable()
                or updates.installed_now()):
            return  # an installed update only waits for the restart the box asks for
        _checked_updates = True
    elif not updates.updatable():
        showInfo("This copy of Audio Review wasn't installed from a test build, so it isn't updated from here. "
                 "(Copied from the source folder: update it the same way. From AnkiWeb: Anki updates it.)")
        return

    def done(future) -> None:
        try:
            latest = future.result()
        except Exception as err:  # noqa: BLE001 - offline etc.
            if manual:
                showWarning(f"Couldn't check for updates (are you offline?).\n\nDetails: {err}")
            else:
                print(f"Audio Review: couldn't check for updates: {err}")
            return
        main_bar.refresh()
        if not manual:
            if not setting("main_bar") and updates.waiting(anki_point_version()):
                tooltip("Audio Review: an update is ready (Tools ▸ Audio Review ▸ Check for updates).", period=8000)
            return
        if updates.installed_now():
            showInfo("Audio Review is already updated. Restart Anki to finish.")
        elif updates.newer(latest, anki_point_version()):
            install_update()
        else:
            showInfo(f"You have the newest Audio Review: {updates.describe(updates.installed() or {})}.")

    mw.taskman.run_in_background(updates.fetch_latest, done)


def install_update() -> None:
    """The box's Update button: download, check and install the newer build with Anki's installer."""
    from aqt.addons import InstallOk

    latest = updates.waiting(anki_point_version())
    if not latest:
        tooltip("Audio Review: no update is waiting.")
        return
    if main_bar.helper_running():
        showInfo("Audio Review is working right now (see its box on Anki's main screen). Let it finish, "
                 "or press Stop, then press Update.")
        return
    notes = f"\n\nWhat's new: {latest['notes']}" if latest.get("notes") else ""
    if not askUser(f"Update Audio Review to {updates.describe(latest)}?{notes}\n\nYour settings, phone pairing "
                   "and audio are kept. Anki needs a restart afterwards."):
        return

    def done(future) -> None:
        try:
            path = future.result()
        except Exception as err:  # noqa: BLE001
            showWarning(f"Couldn't download the Audio Review update: {err}")
            return
        try:
            result = mw.addonManager.install(str(path))
        finally:
            import shutil

            shutil.rmtree(path.parent, ignore_errors=True)
        if isinstance(result, InstallOk):
            updates.mark_installed(latest)
            main_bar.refresh()
            showInfo(f"Audio Review is updated to {updates.describe(latest)}.\n\nRestart Anki to finish "
                     "(close it and open it again). Until then, Anki keeps using the old version.")
        else:
            showWarning(f"Anki couldn't install the Audio Review update ({result.errmsg}). Nothing was changed; "
                        "try again later, or install the file from the guide by hand.")

    mw.taskman.with_progress(lambda: updates.download(latest), done, label="Downloading the Audio Review update…")


# ---------- Connect phone ----------

def pair_phone() -> None:
    if not other_profile():
        open_settings("Phone")


# ---------- Status ----------

def show_status() -> None:
    if not STATUS.exists():
        showInfo("Nothing has been sent to your phone yet. Close Anki (or use Tools ▸ Audio Review ▸ Send to phone) "
                 "to send your cards.")
        return
    s = json.loads(STATUS.read_text())
    if s.get("state") == "error":
        showWarning(f"The last send stopped with an error:\n\n{s.get('error')}\n\n"
                    f"Try again with Tools ▸ Audio Review ▸ Send to phone. Details are in {HOME / 'helper.log'}")
        return
    mins = round(s.get("elapsed", 0) / 60)
    lines = [f"Last run: {s.get('state', '?')}."]
    if "ready" in s:
        lines.append(f"Cards on the phone: {s.get('ready', 0)} of {s.get('total', 0)}")
    if s.get("unvoiced"):
        lines.append(f"Cards still without audio: {s['unvoiced']} (plugged in, Send to phone makes them)")
    if s.get("unsent"):
        lines.append(f"Cards with audio here, not on the phone yet: {s['unsent']} (open Audio Review on the phone, "
                     "then press Send to phone)")
    lines.append(f"New audio made: {s.get('made', 0)} clips in {mins} min")
    lines.append("Every list also holds the next day's cards, made by Anki's scheduler, and the phone "
                 "switches to them when Anki's day changes. Sync or close Anki after your last review of the day.")
    showInfo("\n".join(lines))


# ---------- Audio stats ----------

def show_stats() -> None:
    """Your sessions, audio vs Anki retention per deck, and where the time went (stats.py)."""
    if not mw.col:
        return
    from .stats import report_html

    def done(text: str) -> None:
        showText(text, type="html", title="Audio Review: audio stats", minWidth=720, minHeight=560)

    QueryOp(parent=mw, op=lambda col: report_html(col, list(setting("decks") or [])),
            success=done).failure(lambda err: showWarning(f"Couldn't make the audio stats: {err}")).run_in_background()


# ---------- Report a problem ----------

def report_problem() -> None:
    """The user describes the problem in their own words; report.py adds what helps find the cause.
    They can read all of it first, and save it to a file if it can't be sent."""
    from anki.buildinfo import version as anki_version
    from aqt.qt import QHBoxLayout, QLineEdit, QPlainTextEdit
    from aqt.utils import openFolder

    from . import report

    # Three things, top to bottom: the description (the one that matters), an optional way to reply, and
    # one quiet line on what else goes with it. The guidance sits in the empty box, so it's gone once
    # they start typing.
    dialog = QDialog(mw)
    dialog.setWindowTitle("Audio Review: report a problem")
    dialog.setMinimumWidth(560)
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel("<b>What happened?</b>"))
    message = QPlainTextEdit()
    message.setPlaceholderText("What you did, what you expected, and what happened instead. Roughly when, too.\n\n"
                               "For example: I closed Anki last night, but this morning the phone still said "
                               "\"Waiting for your first audio list\".")
    message.setMinimumHeight(160)
    layout.addWidget(message)
    layout.addSpacing(6)
    row = QHBoxLayout()
    row.addWidget(QLabel("How can we reach you about it? (optional)"))
    contact = QLineEdit()
    contact.setPlaceholderText("Your name or email")
    row.addWidget(contact, 1)
    layout.addLayout(row)
    layout.addSpacing(6)
    note = QLabel("Also sent, to help find the cause: versions, settings and recent logs, with names left out. "
                  "<b>Never your cards, your QR code or your audio.</b> <a href='#'>See exactly what's sent</a>")
    note.setWordWrap(True)
    note.setStyleSheet("color: palette(placeholder-text);")
    layout.addWidget(note)
    buttons = QDialogButtonBox()
    send_button = buttons.addButton("Send", QDialogButtonBox.ButtonRole.AcceptRole)
    send_button.setDefault(True)
    buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    message.setFocus()

    def build() -> dict:
        names = list(mw.pm.profiles()) if mw.pm else []
        return report.gather(message.toPlainText(), contact.text(), setting,
                             {"version": anki_version, "profile": mw.pm.name if mw.pm else "", "profiles": names})

    def show_contents() -> None:
        showText(json.dumps(build(), indent=2, ensure_ascii=False), parent=dialog,
                 title="Audio Review: what the report sends", minWidth=640, minHeight=560)

    def offer_file(data: dict, reason: str) -> None:
        if askUser(f"{reason}\n\nSave the report as a file instead, to send it yourself (by email, say)?",
                   parent=dialog, title="Audio Review"):
            path = report.save(data)
            showInfo(f"Saved as:\n{path}\n\nSend that file to whoever invited you to try Audio Review.", parent=dialog)
            openFolder(str(path.parent))
            dialog.accept()

    def submit() -> None:
        if not message.toPlainText().strip():
            showWarning("Please describe what happened first: that's the most useful part.", parent=dialog)
            return
        data = build()
        send_button.setEnabled(False)

        def done(future) -> None:
            send_button.setEnabled(True)
            try:
                number = future.result()
            except report.SendError as err:
                offer_file(data, f"The report couldn't be sent. {err}")
                return
            except Exception as err:  # noqa: BLE001 - say what happened rather than lose the report
                offer_file(data, f"The report couldn't be sent ({err}).")
                return
            showInfo(f"Sent: thank you! It's report number {number}.", parent=dialog, title="Audio Review")
            dialog.accept()

        mw.taskman.with_progress(lambda: report.send(data), done, label="Sending the report…", parent=dialog)

    note.linkActivated.connect(lambda _link: show_contents())
    send_button.clicked.connect(submit)
    dialog.show()


# ---------- Setup ----------

def open_settings_menu() -> None:
    if not other_profile():
        open_settings()


def setup() -> None:
    menu = QMenu("Audio Review", mw)
    days = int(setting("days_ahead"))
    for label, fn in (("Settings…", open_settings_menu),
                      (None, None),
                      ("Send to phone", send_to_car),
                      (audio_label(days), prepare_audio),
                      ("Make audio for whole decks…", prepare_whole_decks),
                      ("Apply phone answers…", apply_car_grades),
                      ("Connect phone…", pair_phone),
                      ("Status", show_status),
                      ("Audio stats", show_stats),
                      (None, None),
                      ("Check for updates", lambda: check_for_updates(manual=True)),
                      ("Report a problem…", report_problem),
                      ("Help", lambda: openLink(HELP_URL))):
        if label is None:
            menu.addSeparator()
            continue
        action = QAction(label, mw)
        action.triggered.connect(fn)
        menu.addAction(action)
    mw.form.menuTools.addMenu(menu)
    # Tools ▸ Add-ons ▸ Config opens the settings window instead of the raw JSON.
    mw.addonManager.setConfigAction(__name__, open_settings_menu)
    gui_hooks.profile_did_open.append(on_profile_open)
    gui_hooks.sync_did_finish.append(on_sync_finished)
    gui_hooks.profile_will_close.append(on_close)
    gui_hooks.state_did_change.append(on_state_change)
    main_bar.setup({"send": send_to_car, "prepare": prepare_audio, "check": apply_car_grades, "stop": stop_running,
                    "settings": open_settings_menu, "pair": pair_phone, "this-profile": use_in_this_profile,
                    "update": install_update, "voice-stop": stop_voice_setup}, setting)
    # No timer: like Anki itself, Audio Review syncs when Anki syncs, opens and closes, so a laptop
    # left open all day makes no requests in between.


setup()
