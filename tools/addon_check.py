"""Check the add-on's own logic inside a stand-in Anki: one profile per computer, phone answers
from another collection, and updating a test build. Off-screen, with a throwaway collection,
CarReview folder and add-ons folder; nothing real is touched and nothing leaves the computer
(the "website" is a local folder served on 127.0.0.1).

    python tools/addon_check.py

Needs Anki's GUI package from PyPI in the Python that runs it (`pip install "aqt[qt6]"`).
"""

from __future__ import annotations

import functools
import http.server
import json
import os
import shutil
import sys
import tempfile
import threading
import zipfile
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="ar-addon-check-"))
os.environ["CAR_REVIEW_HOME"] = str(TMP / "home")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT / "addon"))
sys.path.insert(0, str(ROOT / "tools"))

from anki.collection import Collection  # noqa: E402

failures: list[str] = []


def check(ok: bool, what: str) -> None:
    print(("PASS " if ok else "FAIL ") + what, flush=True)
    if not ok:
        failures.append(what)


class Addons:
    """Anki's add-on manager, as far as the add-on uses it while running."""

    def __init__(self) -> None:
        self.config: dict = {}

    def getConfig(self, _name):  # noqa: N802 (Anki's names)
        return dict(self.config)

    def writeConfig(self, _name, config):  # noqa: N802
        self.config = dict(config)

    def setConfigAction(self, _name, _action):  # noqa: N802
        pass


def serve(folder: Path) -> str:
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(folder))
    handler.log_message = lambda *a: None
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_address[1]}/"


def main() -> None:
    import aqt
    from aqt.qt import QApplication, QMainWindow, QMenu

    app = QApplication(sys.argv)  # noqa: F841

    col = Collection(str(TMP / "collection.anki2"))
    note = col.new_note(col.models.by_name("Cloze"))
    note["Text"] = "Warfarin inhibits {{c1::vitamin K epoxide reductase}}."
    col.add_note(note, col.decks.id("Medicine"))
    cid = col.find_cards("deck:Medicine")[0]

    mw = QMainWindow()
    mw.col = col
    mw.state = "deckBrowser"
    mw.pm = SimpleNamespace(name="Alice", auto_syncing_enabled=lambda: False, sync_auth=lambda: None,
                            collectionPath=lambda: str(TMP / "collection.anki2"))
    mw.form = SimpleNamespace(menuTools=QMenu())
    mw.addonManager = Addons()
    aqt.mw = mw

    from car_review import anki_addon, main_bar, updates
    from car_review.apply import from_another_collection, plan_grades
    from car_review.common import HOME

    asked: list[str] = []
    shown: list[str] = []
    opened: list[str] = []
    sent: list[str] = []
    anki_addon.askUser = lambda text, *a, **k: asked.append(text) or answer["yes"]
    anki_addon.showInfo = lambda text, *a, **k: shown.append(text)
    anki_addon.showWarning = lambda text, *a, **k: shown.append("warning: " + text)
    anki_addon.tooltip = lambda text, *a, **k: shown.append(text)
    anki_addon.open_settings = lambda start_at="Welcome", first_run=False: opened.append(start_at)
    real_start_send = anki_addon.start_send
    anki_addon.start_send = lambda pack, voice, window=False, live=False: sent.append("send")
    anki_addon.check_grades = lambda mode="manual", then=None: sent.append("check " + mode)
    anki_addon.helper_python = lambda windowless=False: Path(sys.executable)  # "the voice is set up"
    answer = {"yes": False}
    config = mw.addonManager

    # ---- One profile per computer ----
    HOME.mkdir(parents=True, exist_ok=True)
    (HOME / "morning.json").write_text(json.dumps({"profile": "Bob"}))
    config.config = {"decks": ["Medicine"], "setup_done": True}
    anki_addon.claim_profile_if_unset()
    check(config.config.get("profile") == "Bob", "an install from before takes the profile that last sent a list")
    check(not anki_addon.in_audio_profile(), "Alice's profile isn't Audio Review's")
    bar = main_bar.bar_html()
    check("Use Audio Review in this profile" in bar and "Bob" in bar and "Send to phone" not in bar,
          "the box offers to move it here, and nothing else")
    anki_addon.on_close()
    anki_addon.keep_in_step()
    anki_addon._startup_pending = True
    anki_addon.startup_check()
    check(not sent, f"no sending or checking the phone in another profile ({sent})")
    check(anki_addon.need_setup() and asked and "Bob" in asked[-1] and not opened,
          "menu actions ask first, and do nothing on No")
    anki_addon.send_to_car()
    check(not sent, "Send to phone does nothing after No")

    answer["yes"] = True
    anki_addon.use_in_this_profile()
    check(config.config.get("profile") == "Alice" and anki_addon.in_audio_profile() and opened == ["Decks"],
          "Use it in this profile moves it, then opens Decks")
    check("Use Audio Review in this profile" not in main_bar.bar_html(), "the box is back to normal")
    anki_addon.on_close()
    check(sent == ["send"], "and Alice's profile sends again on close")
    startup: dict = {}
    anki_addon.check_grades = lambda mode="manual", then=None: startup.update(mode=mode, then=then)
    anki_addon._startup_pending = True
    anki_addon.startup_check()
    check(startup.get("mode") == "startup" and startup.get("then") is anki_addon.send_if_changed,
          "opening Anki checks phone answers, then sends a fresh list (an update may change what's spoken)")
    anki_addon.check_grades = lambda mode="manual", then=None: sent.append("check " + mode)

    (HOME / "morning.json").unlink()
    config.config = {}
    anki_addon.claim_profile_if_unset()
    check(config.config.get("profile") == "Alice", "a new install takes the profile it first opens in")

    # ---- Phone answers from another collection ----
    other = {"grades": [{"cid": 1, "rating": 3, "at": 1, "day": 1}, {"cid": 2, "rating": 0, "at": 2, "day": 1}]}
    mine = {"grades": [{"cid": cid, "rating": 3, "at": 3, "day": 1}]}
    check(from_another_collection(col, other), "answers to another collection's cards are recognised")
    check(not from_another_collection(col, mine), "answers to this collection's cards aren't")
    check(not from_another_collection(col, {"grades": []}), "an empty file isn't counted as another collection's")
    plan = plan_grades(col, [other])
    check(not plan.cards and not plan.skip_tags and plan.skipped.get("card deleted") == 2,
          f"a skip for a card that isn't here is counted, not tagged ({dict(plan.skipped)})")

    # ---- Hard and Easy from the phone ----
    import time as _time

    from car_review.apply import apply_plan
    from car_review.builder import build_pack

    today = col.sched.today
    col.db.execute("update cards set type=2, queue=2, due=?, ivl=10, factor=2500, reps=4 where id=?", today, cid)
    note2 = col.new_note(col.models.by_name("Cloze"))
    note2["Text"] = "Heparin activates {{c1::antithrombin}}."
    col.add_note(note2, col.decks.id("Medicine"))
    cid2 = [c for c in col.find_cards("deck:Medicine") if c != cid][0]
    col.db.execute("update cards set type=2, queue=2, due=?, ivl=10, factor=2500, reps=4 where id=?", today, cid2)
    pack = build_pack(col, ["Medicine"], days_ahead=0)
    entry = next(c for c in pack["cards"] if c["cid"] == cid)
    check(pack.get("ratings") == [1, 2, 3, 4] and all(k in entry for k in ("hard_secs", "easy_secs")),
          "the list offers Hard and Easy, with Anki's timing for each")
    made = int(_time.time()) - 60
    at = int(_time.time() * 1000)
    grades = {"grades": [{"cid": cid, "rating": 2, "at": at, "ms": 4000, "day": today, "list": made},
                         {"cid": cid2, "rating": 4, "at": at + 5000, "ms": 3000, "day": today, "list": made}]}
    plan = plan_grades(col, [grades])
    previews = [c.preview for c in plan.cards]
    check(len(plan.cards) == 2 and previews[0].startswith("Hard") and previews[1].startswith("Easy"),
          f"Hard and Easy are planned ({previews})")
    report = apply_plan(col, plan, allow_late=False)
    hard_ivl, easy_ivl = (col.get_card(c).ivl for c in (cid, cid2))
    check(report.applied == {"Hard": 1, "Easy": 1} and not report.mismatches and not report.failures,
          f"Hard and Easy are applied through Anki's scheduler ({dict(report.applied)}, {report.mismatches + report.failures})")
    check(easy_ivl > hard_ivl > 0, f"Easy gives a longer interval than Hard ({easy_ivl} vs {hard_ivl} days)")

    # ---- Updating a test build ----
    import package_addon

    site = TMP / "site"
    package_addon.SITE_DIR = site
    package_addon.OUT = TMP / "dist" / "audio_review.ankiaddon"
    package_addon.release("", number=1_000)
    old_build = TMP / "old.ankiaddon"
    shutil.copy(package_addon.OUT, old_build)
    package_addon.release("Clearer words in the box.", number=2_000)
    latest = json.loads((site / "latest.json").read_text())
    check(latest["build"] == 2_000 and latest["notes"] == "Clearer words in the box.", "a release writes latest.json")
    check(zipfile.ZipFile(old_build).read("build.json") and package_addon.check() == 0,
          "test builds carry build.json, and --check sees the source is released")

    from aqt.addons import AddonManager

    addons = TMP / "addons21"
    addons.mkdir()
    manager = AddonManager.__new__(AddonManager)  # Anki's real installer, without Anki's window
    manager.mw = SimpleNamespace(pm=SimpleNamespace(addonFolder=lambda: str(addons)))
    manager.deleteAddon = lambda module: shutil.rmtree(manager.addonsFolder(module))  # not the real trash
    manager.install(str(old_build))
    meta = json.loads((addons / "car_review" / "meta.json").read_text())
    meta["config"] = {"decks": ["Medicine"], "profile": "Alice"}
    (addons / "car_review" / "meta.json").write_text(json.dumps(meta))

    url = serve(site)
    updates.SITE, updates.LATEST_URL = url, url + "latest.json"
    updates.installed = lambda: json.loads((addons / "car_review" / "build.json").read_text())
    check(updates.updatable() and updates.waiting(anki_addon.anki_point_version()) is None, "nothing waits before a check")
    found = updates.fetch_latest()
    check(found["build"] == 2_000 and updates.waiting(anki_addon.anki_point_version()), "the check finds the newer build")
    bar = main_bar.bar_html()
    check("An update is ready" in bar and "Clearer words" in bar and "carreview:update" in bar, "the box shows Update…")
    check(not updates.newer(dict(found, min_point_version=999_999), anki_addon.anki_point_version()),
          "a build for a newer Anki isn't offered")

    def run_now(task, on_done, **_kw):
        future: Future = Future()
        try:
            future.set_result(task())
        except Exception as err:  # noqa: BLE001
            future.set_exception(err)
        on_done(future)

    mw.taskman = SimpleNamespace(with_progress=run_now, run_in_background=lambda task, on_done: run_now(task, on_done))
    mw.addonManager = manager
    main_bar.helper_running = lambda: True
    shown.clear()
    anki_addon.install_update()
    check(shown and "working right now" in shown[-1], "no updating while a job runs")

    main_bar.helper_running = lambda: False
    good_latest = (site / "latest.json").read_text()
    (site / "latest.json").write_text(good_latest.replace(latest["sha256"], "0" * 64))
    updates.fetch_latest()
    shown.clear()
    anki_addon.install_update()
    check(shown and shown[-1].startswith("warning:") and "doesn't match" in shown[-1]
          and json.loads((addons / "car_review" / "build.json").read_text())["build"] == 1_000,
          "a file that doesn't match latest.json is refused, nothing changes")

    (site / "latest.json").write_text(good_latest)
    updates.fetch_latest()
    shown.clear()
    anki_addon.install_update()
    installed = json.loads((addons / "car_review" / "build.json").read_text())
    config_after = json.loads((addons / "car_review" / "meta.json").read_text()).get("config")
    check(installed["build"] == 2_000, "Update installs the new build with Anki's installer")
    check(config_after == {"decks": ["Medicine"], "profile": "Alice"}, f"the settings are kept ({config_after})")
    check(shown and "Restart Anki" in shown[-1], "it asks for a restart")
    check("Restart Anki to finish" in main_bar.bar_html() and "carreview:update" not in main_bar.bar_html(),
          "the box says to restart, with no Update button")
    leftovers = [p for p in Path(tempfile.gettempdir()).glob("audio-review-update-*")]
    check(not leftovers, "the downloaded file is cleaned up")
    # Until Anki restarts, nothing starts the helper's sends or audio (it would run the new files
    # while Anki runs the old ones), and the buttons say why.
    import subprocess as _sp
    started, real_popen = [], _sp.Popen
    _sp.Popen = lambda *a, **k: started.append(a)
    try:
        anki_addon.start_helper("send", "--pack", "x")
        anki_addon.start_helper("prepare", "--pack", "x")
        pack_before = anki_addon.PACK.exists() and anki_addon.PACK.read_text()
        real_start_send({"cards": [], "made_at": 0}, voice=True, window=True, live=True)
        shown_before = len(shown)
        blocked = anki_addon.need_setup()
    finally:
        _sp.Popen = real_popen
    check(not started and (anki_addon.PACK.exists() and anki_addon.PACK.read_text()) == pack_before,
          "after an update, no send or audio starts until Anki restarts")
    check(blocked and len(shown) == shown_before + 1 and "Restart Anki first" in shown[-1],
          "…and Send to phone says to restart Anki first")
    updates._installed_now = None  # as after the restart

    # ---- Report a problem ----
    import platform

    from car_review import report
    from car_review.common import load_pairing

    config.config = {"decks": ["Medicine", "Medicine::Cardio"], "profile": "Alice", "setup_done": True}
    mw.addonManager = config  # back from Anki's real installer, used for the updates above
    mw.pm.profiles = lambda: ["Alice", "Bob"]
    pairing = load_pairing(create=True)
    home_dir = str(Path.home())
    (HOME / "helper.log").write_text(
        f"2026-12-05 10:00:00 sent: 12 cards from Medicine::Cardio on {platform.node()}\n"
        f"2026-12-05 10:00:01 voicing \"Warfarin inhibits vitamin K epoxide reductase\"\n"
        f"2026-12-05 10:00:02 cache in {home_dir}\\CarReview\\audio-cache\n", encoding="utf-8")
    (HOME / "setup.log").write_text("voice ready\n", encoding="utf-8")
    (HOME / "status.json").write_text(json.dumps({"state": "done", "ready": 12, "total": 12}))
    data = report.gather("  The phone said waiting, Medicine deck.  ", "a friend", anki_addon.setting,
                         {"version": "26.09.4", "profile": "Alice", "profiles": ["Alice", "Bob"]})
    text = json.dumps(data, ensure_ascii=False)
    check(data["message"] == "The phone said waiting, Medicine deck." and data["contact"] == "a friend",
          "the user's own words go as written")
    rest = json.dumps({k: v for k, v in data.items() if k not in ("message", "contact")}, ensure_ascii=False)
    check("Medicine" not in rest and "<deck" in rest, "deck names are replaced")
    check(home_dir not in text and home_dir.replace("\\", "/") not in text, "the home folder is replaced")
    check(len(platform.node()) < 2 or platform.node() not in rest, "the computer's name is replaced")
    check("Alice" not in rest and "Bob" not in rest, "profile names are replaced")
    check("Warfarin" not in text, "quoted text in the logs (maybe card text) is left out")
    check(pairing.code not in text and pairing.write_key not in text and data["phone_pairing"] == pairing.box_id[:8],
          "no pairing code or key; only the start of the box's name, to match the phone's reports")
    check(data["files"]["status.json"]["ready"] == 12 and data["logs"]["setup.log"] == ["voice ready"]
          and data["settings"]["decks"] == 2 and data["profiles"]["count"] == 2,
          f"status, logs and settings are in it ({data['files'].get('status.json')}, {data['logs']['setup.log']}, "
          f"{data['settings']['decks']} decks, {data['profiles']})")

    class Relay(http.server.BaseHTTPRequestHandler):
        answer = (200, {"ok": True, "id": 7})
        got: list = []

        def do_POST(self):  # noqa: N802
            Relay.got.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            status, body = Relay.answer
            self.send_response(status)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def log_message(self, *a):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Relay)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    report.RELAY = f"http://127.0.0.1:{server.server_address[1]}/v1"
    check(report.send(data) == 7 and Relay.got[-1][0] == "/v1/report" and Relay.got[-1][1]["message"] == data["message"],
          "sent to the relay's /report, and its number comes back")
    reasons = []
    for status, want in ((429, "Too many"), (404, "doesn't take reports")):
        Relay.answer = (status, {"error": "x"})
        try:
            report.send(data)
        except report.SendError as err:
            reasons.append(want in str(err))
    report.RELAY = "http://127.0.0.1:9/v1"
    try:
        report.send(data)
    except report.SendError as err:
        reasons.append("internet" in str(err))
    check(reasons == [True, True, True], "a refused or unreachable relay gives a plain reason")
    saved = report.save(data, TMP)
    check(saved.parent == TMP and json.loads(saved.read_text(encoding="utf-8"))["message"] == data["message"],
          "it can be saved to a file instead")

    # The window: nothing goes without a description; Send sends it, in the background.
    from aqt.qt import QApplication as App, QPlainTextEdit

    report.RELAY = f"http://127.0.0.1:{server.server_address[1]}/v1"
    Relay.answer = (200, {"ok": True, "id": 8})

    def with_progress(task, on_done, **_kw):
        future = Future()
        try:
            future.set_result(task())
        except Exception as err:  # noqa: BLE001
            future.set_exception(err)
        on_done(future)

    mw.taskman = SimpleNamespace(with_progress=with_progress)
    anki_addon.report_problem()
    window = next(w for w in App.topLevelWidgets() if w.windowTitle() == "Audio Review: report a problem")
    from aqt.qt import QPushButton
    send_button = next(b for b in window.findChildren(QPushButton) if b.text() == "Send")
    before = len(Relay.got)
    send_button.click()
    check(len(Relay.got) == before and "describe what happened" in shown[-1], "Send with no description asks for one")
    from aqt.qt import QLabel
    opened: list[str] = []
    real_show_text = anki_addon.showText
    anki_addon.showText = lambda text, **kw: opened.append(text)
    link = next(lab for lab in window.findChildren(QLabel) if "See exactly what's sent" in lab.text())
    link.linkActivated.emit("#")
    anki_addon.showText = real_show_text
    check(len(opened) == 1 and '"from": "computer"' in opened[0] and len(Relay.got) == before,
          "See exactly what's sent shows the report without sending it")
    window.findChild(QPlainTextEdit).setPlainText("Nothing played after the update.")
    send_button.click()
    check(len(Relay.got) == before + 1 and Relay.got[-1][1]["message"] == "Nothing played after the update."
          and "report number 8" in shown[-1], "Send sends the description and says its number")
    menus = [a.menu() for a in mw.form.menuTools.actions() if a.menu()]
    check(any(a.text() == "Report a problem…" for m in menus for a in m.actions()),
          "Tools ▸ Audio Review has Report a problem…")
    window.close()
    server.shutdown()

    # Audio stats: a stop mid-session isn't study time (each gap between answers counts up to 40 s).
    from car_review import stats
    t0 = 1_700_000_000_000
    session = [(t0 + ms, 1, 3, 1, 30, "Medicine") for ms in (0, 15_000, 45_000, 645_000, 665_000)]
    check(stats.study_ms(session) == 15_000 + 30_000 + 40_000 + 20_000,
          "Audio stats count at most 40 s between two answers (a 10-minute stop counts as 40 s)")

    col.close(downgrade=False)
    shutil.rmtree(TMP, ignore_errors=True)
    print("All passed" if not failures else f"{len(failures)} failed")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
