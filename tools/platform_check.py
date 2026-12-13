"""Check Audio Review end to end on this computer, from nothing, without touching your own setup.
GitHub Actions runs it on a Mac and on Windows for every push (.github/workflows/checks.yml).

    python tools/platform_check.py [--out <folder>] [--relay http://127.0.0.1:8787/v1]

In a throwaway CarReview folder (CAR_REVIEW_HOME), with made-up cards only:
  1. Voice setup, exactly as Settings ▸ Voice runs it: uv, a private Python, the voice engine
     and the voice (about 340 MB). Timed.
  2. The voice: loading it, then 10 clips, timed (seconds per clip on this computer).
  3. The next day's list: a made-up collection ("Medicine", 24 cloze cards: 8 due today, 8
     tomorrow) with an older Anki engine in the helper's Python, so the helper has to replace it
     with the version in morning.json, as after an Anki update.
  4. With --relay: two pretend computers and one phone (tools/two_computers_check.py), and Send to phone
     with a pretend phone (tools/live_send_check.py).

Needs only Python 3.9+ with `requests`. Results go to --out: results.json, results.md, the
logs and one clip to listen to. On GitHub the table also shows on the run's summary page.
Deletes the throwaway folder afterwards unless --keep.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADDON = ROOT / "addon"
HOME = Path(tempfile.mkdtemp(prefix="ar-platform-"))
os.environ["CAR_REVIEW_HOME"] = str(HOME)  # before importing the add-on: it reads it once
sys.path.insert(0, str(ADDON))

from car_review import voice_setup  # noqa: E402

OLD_ANKI, NEW_ANKI = "26.9.3", "26.9.4"  # the helper must swap the first for the second
SENTENCES = [
    "The first line treatment for absence seizures is ethosuximide.",
    "Beta blockers lower heart rate and blood pressure.",
    "The most common cause of community acquired pneumonia is Streptococcus pneumoniae.",
    "Which drug? It inhibits the sodium potassium chloride cotransporter in the thick ascending limb.",
    "How many? The number of chambers in the human heart.",
    "Warfarin inhibits vitamin K epoxide reductase.",
    "Hypokalemia flattens the T wave on an electrocardiogram.",
    "The recurrent laryngeal nerve hooks under the arch of the aorta on the left.",
    "Metformin lowers hepatic glucose production.",
    "Atropine blocks muscarinic acetylcholine receptors.",
]
FACTS = [  # made-up study cards (general knowledge), never anyone's real deck
    "The first line treatment for absence seizures is {{c1::ethosuximide}}.",
    "{{c1::Furosemide}} inhibits the Na-K-2Cl cotransporter.",
    "Warfarin inhibits {{c1::vitamin K epoxide reductase}}.",
    "Metformin lowers {{c1::hepatic glucose production}}.",
    "Atropine blocks {{c1::muscarinic}} receptors.",
    "The heart has {{c1::four}} chambers.",
    "Hypokalemia causes {{c1::flattened T waves}}.",
    "The left recurrent laryngeal nerve hooks under the {{c1::aortic arch}}.",
    "{{c1::Streptococcus pneumoniae}} is the most common cause of community acquired pneumonia.",
    "Beta blockers lower {{c1::heart rate}}.",
    "ACE inhibitors can cause a dry {{c1::cough}}.",
    "Digoxin inhibits the {{c1::sodium potassium ATPase}}.",
    "Heparin activates {{c1::antithrombin}}.",
    "Insulin is made by {{c1::beta cells}} of the pancreas.",
    "The vagus nerve is cranial nerve {{c1::ten}}.",
    "Penicillin inhibits {{c1::cell wall}} synthesis.",
    "Statins inhibit {{c1::HMG-CoA reductase}}.",
    "Aspirin irreversibly inhibits {{c1::cyclooxygenase}}.",
    "The normal adult resting heart rate is {{c1::60 to 100}} beats per minute.",
    "Vitamin B12 is absorbed in the {{c1::terminal ileum}}.",
    "Lithium is used for {{c1::bipolar disorder}}.",
    "Spironolactone blocks {{c1::aldosterone}} receptors.",
    "Ondansetron blocks {{c1::5-HT3}} receptors.",
    "Clopidogrel blocks {{c1::P2Y12}} receptors.",
]

MAKE_COLLECTION = """
import json, sys
from anki.collection import Collection
path, facts = sys.argv[1], json.loads(sys.argv[2])
col = Collection(path)
did = col.decks.id("Medicine")
model = col.models.by_name("Cloze")
for text in facts:
    note = col.new_note(model)
    note["Text"] = text
    col.add_note(note, did)
today = col.sched.today
for i, cid in enumerate(sorted(col.find_cards("deck:Medicine"))):
    if i < 16:  # 8 reviews due today, 8 tomorrow; the rest stay new
        col.db.execute("update cards set type=2, queue=2, due=?, ivl=5, factor=2500, reps=3, mod=? where id=?",
                       today + (i >= 8), int(__import__('time').time()), cid)
col.close()
print(json.dumps({"today": today}))
"""

TODAYS_LIST = """
import json, sys
from anki.collection import Collection
from car_review.builder import build_pack
col = Collection(sys.argv[1])
pack = build_pack(col, ["Medicine"], days_ahead=1)
col.close()
open(sys.argv[2], "w", encoding="utf-8").write(json.dumps(pack))
print(json.dumps({"cards": len(pack["cards"]), "anki_today": pack["anki_today"]}))
"""

CLIPS = """
import json, sys, time
from car_review.voice import Voice
sentences, out = json.loads(sys.argv[1]), sys.argv[2]
voice = Voice()
started = time.time(); voice.load(); load = time.time() - started
times, sizes = [], []
for i, text in enumerate(sentences):
    started = time.time(); clip = voice.mp3(text); times.append(time.time() - started); sizes.append(len(clip))
    if i == 3:
        open(out, "wb").write(clip)
print(json.dumps({"engine": voice.label, "load_secs": round(load, 1), "secs_per_clip": round(sum(times) / len(times), 2),
                  "first_clip_secs": round(times[0], 2), "kb_per_clip": round(sum(sizes) / len(sizes) / 1000, 1)}))
"""

results: list[dict] = []


def record(step: str, ok: bool, secs: float, detail: str) -> None:
    results.append({"step": step, "ok": ok, "secs": round(secs, 1), "detail": detail})
    print(f"{'PASS' if ok else 'FAIL'} {step} ({secs:.0f} s): {detail}", flush=True)


def helper_py(*args: str, timeout: int = 900) -> subprocess.CompletedProcess:
    env = dict(os.environ, CAR_REVIEW_HOME=str(HOME))
    return subprocess.run([str(voice_setup.helper_python()), *args], cwd=ADDON, env=env, capture_output=True,
                          text=True, timeout=timeout, encoding="utf-8", errors="replace")


def last_json(out: str) -> dict:
    lines = [line for line in out.strip().splitlines() if line.startswith("{")]
    return json.loads(lines[-1]) if lines else {}


def voice_setup_step() -> bool:
    last = [""]

    def report(label: str, fraction) -> None:
        step = label.split(" (")[0]  # once per step, not for every megabyte
        if step != last[0]:
            last[0] = step
            print(f"  … {step}", flush=True)

    started = time.time()
    try:
        voice_setup.install(report)
    except Exception as err:  # noqa: BLE001
        record("Voice setup", False, time.time() - started, f"{type(err).__name__}: {err}")
        return False
    size = sum(f.stat().st_size for f in HOME.rglob("*") if f.is_file()) / 1e6
    record("Voice setup", True, time.time() - started, f"{size:.0f} MB on disk")
    return True


def clips_step(out: Path) -> None:
    started = time.time()
    r = helper_py("-c", CLIPS, json.dumps(SENTENCES), str(out / "sample-clip.mp3"))
    info = last_json(r.stdout) if r.returncode == 0 else {}
    detail = (f"{info['engine']}: voice loads in {info['load_secs']} s, {info['secs_per_clip']} s a clip "
              f"({info['kb_per_clip']} KB)") if info else (r.stderr.strip().splitlines() or ["no output"])[-1]
    record("Making audio (10 clips)", bool(info), time.time() - started, detail)


def next_day_step(out: Path) -> None:
    from car_review import morning

    started = time.time()
    try:
        voice_setup.install_anki_engine(OLD_ANKI, lambda label, fraction: None)
        col_dir = HOME / "made-up-profile"
        col_dir.mkdir()
        col = col_dir / "collection.anki2"
        r = helper_py("-c", MAKE_COLLECTION, str(col), json.dumps(FACTS))
        if r.returncode != 0:
            raise RuntimeError("making the collection: " + r.stderr.strip()[-500:])
        pack_path = HOME / "outbox" / "pack.json"
        pack_path.parent.mkdir(parents=True, exist_ok=True)
        r = helper_py("-c", TODAYS_LIST, str(col), str(pack_path))
        if r.returncode != 0:
            raise RuntimeError("today's list: " + r.stderr.strip()[-500:])
        today = last_json(r.stdout)
        morning.save_settings(profile="Test", collection=str(col), decks=["Medicine"], days_ahead=1, auto_voice=False,
                              rollover=4, voice_threads=3, voice_gpu=False, anki_version=NEW_ANKI)
        r = helper_py("-m", "car_review.helper", "next-day")
        (out / "next-day.log").write_text(r.stderr, encoding="utf-8")  # what helper.log would get
        nxt = last_json(r.stdout)
        engine = helper_py("-c", "import anki.buildinfo as b; print(b.version)").stdout.strip()
    except Exception as err:  # noqa: BLE001
        record("Next day's list", False, time.time() - started, f"{type(err).__name__}: {err}")
        return
    ok = today.get("cards") == 16 and nxt.get("cards") == 16 and nxt.get("anki_today") == today.get("anki_today", 0) + 1 \
        and morning._same_version(engine, NEW_ANKI)
    record("Next day's list", ok, time.time() - started,
           f"today's list {today.get('cards')} cards (want 16), next day {nxt.get('cards')} (want 16), "
           f"Anki's engine {OLD_ANKI} → {engine} (want {NEW_ANKI})")


def relay_step(relay: str, script: str, label: str, python: str = sys.executable) -> None:
    started = time.time()
    env = dict(os.environ, HELPER_PYTHON=str(voice_setup.helper_python()), RELAY_URL=relay)
    env.pop("CAR_REVIEW_HOME", None)
    r = subprocess.run([python, str(ROOT / "tools" / script)], env=env, capture_output=True,
                       text=True, timeout=900, encoding="utf-8", errors="replace")
    print(r.stdout[-3000:], r.stderr[-2000:])
    passes = sum(line.startswith("PASS") for line in r.stdout.splitlines())
    fails = [line[5:] for line in r.stdout.splitlines() if line.startswith("FAIL")]
    record(label, r.returncode == 0 and not fails, time.time() - started,
           f"{passes} checks passed" + (f"; failed: {'; '.join(fails)}" if fails else "")
           + ("" if r.returncode == 0 else f"; exit code {r.returncode}"))


def write_results(out: Path) -> None:
    machine = f"{platform.system()} {platform.release()} {platform.machine()}, {os.cpu_count()} processors"
    (out / "results.json").write_text(json.dumps({"machine": machine, "results": results}, indent=2), encoding="utf-8")
    lines = [f"### Audio Review on {machine}", "", "| Step | Result | Time | Details |", "|---|---|---|---|"]
    lines += [f"| {r['step']} | {'✅' if r['ok'] else '❌'} | {r['secs']:.0f} s | {r['detail']} |" for r in results]
    (out / "results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    for name in ("setup.log", "helper.log"):
        if (HOME / name).exists():
            shutil.copy(HOME / name, out / name)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", type=Path, default=ROOT / "local" / "platform-check")
    parser.add_argument("--relay", help="a local relay for the two-computer check, e.g. http://127.0.0.1:8787/v1")
    parser.add_argument("--keep", action="store_true", help="keep the throwaway CarReview folder")
    args = parser.parse_args()
    for stream in (sys.stdout, sys.stderr):  # "✓" and "…" even where the console can't show them
        stream.reconfigure(encoding="utf-8", errors="replace")
    args.out = args.out.resolve()  # the helper runs in addon/
    args.out.mkdir(parents=True, exist_ok=True)
    print(f"Throwaway CarReview folder: {HOME}", flush=True)
    try:
        reason = voice_setup.supported()
        if reason:
            record("Voice setup", False, 0, reason)
        elif voice_setup_step():
            clips_step(args.out)
            next_day_step(args.out)
            if args.relay:
                relay_step(args.relay, "two_computers_check.py", "Two computers, one phone (local relay)")
                relay_step(args.relay, "live_send_check.py", "Send to phone with the phone open (local relay)",
                           python=str(voice_setup.helper_python()))
    finally:
        write_results(args.out)
        if not args.keep:
            shutil.rmtree(HOME, ignore_errors=True)
    sys.exit(0 if results and all(r["ok"] for r in results) else 1)


if __name__ == "__main__":
    main()
