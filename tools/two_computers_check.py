"""Two pretend computers (A and B, separate CarReview folders) sharing one phone, against a local
relay. Uses fake cards and fake audio bytes: nothing from a real collection.

    1. Start a local relay (see dev/testing.md).
    2. python tools/two_computers_check.py

The helper runs with its own Python (~/CarReview/venv, or set HELPER_PYTHON).
"""
import gzip
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ADDON = Path(__file__).resolve().parent.parent / "addon"
PY = os.environ.get("HELPER_PYTHON") or str(Path.home() / "CarReview" / "venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python"))
RELAY = os.environ.get("RELAY_URL", "http://127.0.0.1:8787/v1")
TMP = Path(tempfile.mkdtemp(prefix="ar-two-"))
HOMES = {"A": TMP / "A", "B": TMP / "B"}
fails = []


def check(ok, what):
    print(("PASS " if ok else "FAIL ") + what)
    if not ok:
        fails.append(what)


def helper(who, *args, ok=True):
    env = dict(os.environ, CAR_REVIEW_HOME=str(HOMES[who]), CAR_REVIEW_RELAY=RELAY)
    r = subprocess.run([PY, "-m", "car_review.helper", *args], cwd=ADDON, env=env, capture_output=True, text=True, timeout=300)
    if ok and r.returncode != 0:
        print(r.stdout[-2000:], r.stderr[-3000:])
        raise SystemExit(f"{who} {args[0]} failed")
    return r


def py(who, code):
    env = dict(os.environ, CAR_REVIEW_HOME=str(HOMES[who]), CAR_REVIEW_RELAY=RELAY)
    r = subprocess.run([PY, "-c", code], cwd=ADDON, env=env, capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        print(r.stderr[-3000:])
        raise SystemExit("py failed")
    return r.stdout.strip()


def status(who):
    return json.loads((HOMES[who] / "status.json").read_text())


def pack(col_mod, n=12):
    cards = [{"cid": 1000 + i, "nid": 5000 + i, "q_audio": f"q{i:040x}", "a_audio": f"a{i:040x}", "question": f"Question {i}",
              "answer": f"Answer {i}", "due_day": 100, "kind": "review", "deck": "Test", "ord": 0} for i in range(n)]
    return {"version": 3, "made_at": int(time.time()), "col_mod": col_mod, "anki_today": 100,
            "next_day_at": int(time.time()) + 36000, "learn_ahead_secs": 1200, "voice": "af_heart",
            "cards": cards, "voice_missing": False}


def send(who, p, phone=None):
    """A send; with phone (code for a pretend phone), a Send to phone that hands the audio over
    while the pretend phone fetches it."""
    out = HOMES[who] / "outbox" / "pack.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(p))
    if not phone:
        helper(who, "send", "--pack", str(out), "--no-window")
        return status(who)
    p["live"] = True
    out.write_text(json.dumps(p))
    env = dict(os.environ, CAR_REVIEW_HOME=str(HOMES[who]), CAR_REVIEW_RELAY=RELAY)
    proc = subprocess.Popen([PY, "-m", "car_review.helper", "send", "--pack", str(out), "--no-window"], cwd=ADDON, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    while proc.poll() is None:
        py(who, phone)
        time.sleep(1)
    py(who, phone)  # the final list
    return status(who)


for h in HOMES.values():
    h.mkdir(parents=True)

# ---- joining ----
code_a = py("A", "from car_review.common import load_pairing; print(load_pairing().code)")
offer = json.loads(helper("A", "join-offer").stdout)["code"]
check(len(offer) == 11 and offer[5] == "-", f"join code looks like ABCDE-FGHJK ({offer})")
joined = json.loads(helper("B", "join", offer.lower().replace("-", " ")).stdout)
code_b = json.loads((HOMES["B"] / "pairing.json").read_text())["code"]
check(code_b == code_a, "B has A's pairing after joining")
check(bool(joined.get("from")), f"B was told who it joined ({joined.get('from')})")
again = helper("B", "join", offer, ok=False)
check(again.returncode != 0 and "wasn't found" in again.stderr, "a used code doesn't work twice")
offer2 = json.loads(helper("A", "join-offer").stdout)["code"]
helper("A", "join-cancel", offer2)
cancelled = helper("B", "join", offer2, ok=False)
check(cancelled.returncode != 0, "a withdrawn code doesn't work")
bad = helper("B", "join", "ABCDE-FGHJ0", ok=False)
check(bad.returncode != 0 and "isn't a join code" in bad.stderr, "a mistyped code is refused before any request")

# ---- A sends, with audio only A has ----
cache_a = HOMES["A"] / "audio-cache"
cache_a.mkdir()
p1 = pack(col_mod=1000)
for c in p1["cards"]:
    for k in ("q_audio", "a_audio"):
        (cache_a / f"{c[k]}.mp3").write_bytes(os.urandom(3000))

# The phone downloads what the list names: reports its clips in "have" and deletes the bundles.
phone = """
import gzip, json
from car_review.common import load_pairing
from car_review.helper import Relay, read_json
p = load_pairing(create=False); r = Relay(p)
data = r.get("list")
if data is None:  # no list yet: the computer is still starting
    print(json.dumps({"cards": 0, "computer": None, "col_mod": None})); raise SystemExit
lst = read_json(data)
names = sorted({c[k] for c in lst["cards"] for k in ("q_audio", "a_audio")})
r.put("have", gzip.compress(json.dumps({"clips": names, "app": 25}).encode()))
for b in lst["bundles"]:
    r.session.delete(f"{r.box}/{b}")
print(json.dumps({"cards": len(lst["cards"]), "computer": lst.get("computer"), "col_mod": lst.get("col_mod")}))
"""
s = send("A", p1, phone=phone)
check(s["state"] == "done" and s["ready"] == 12, f"A sends 12 cards with Send to phone ({s.get('ready')})")
got = json.loads(py("A", phone))
check(got["cards"] == 12 and got["computer"], f"the phone list names the computer ({got['computer']})")

# ---- B, older collection: doesn't replace A's list ----
s = send("B", pack(col_mod=900))
check(s.get("newer_elsewhere") is not None, f"B with an older collection leaves A's list alone ({s.get('newer_elsewhere')})")
s = send("B", pack(col_mod=900))
check(s.get("newer_elsewhere") is not None, "…and still does on the next try (no extra download needed)")

# ---- B, newer collection, no audio of its own: everything is ready, nothing voiced or uploaded ----
p2 = pack(col_mod=1100)
p2["voice_missing"] = True  # even asked to make audio, it mustn't: the phone has it
s = send("B", p2)
check(s["state"] == "done" and s["ready"] == 12 and s.get("made", 0) == 0 and not s.get("newer_elsewhere"),
      f"B (newer) sends 12 ready cards and makes no audio (ready {s.get('ready')}, made {s.get('made')})")
check(not (HOMES["B"] / "audio-cache").exists() or not any((HOMES["B"] / "audio-cache").iterdir()), "B's audio folder stays empty")
info = json.loads(py("B", "from car_review.common import load_pairing\nfrom car_review.helper import Relay\nprint(Relay(load_pairing(create=False)).get('list-info').decode())"))
me_b = json.loads((HOMES["B"] / "computer.json").read_text())["id"]
check(info["computer"] == me_b and info["col_mod"] == 1100, "the mailbox's list-info is now B's")

# ---- A again, same cards, older collection: zero requests, leaves B's list ----
s = send("A", pack(col_mod=1000))
check(s.get("unchanged") or s.get("newer_elsewhere"), "A doesn't overwrite B's newer list")
info = json.loads(py("A", "from car_review.common import load_pairing\nfrom car_review.helper import Relay\nprint(Relay(load_pairing(create=False)).get('list-info').decode())"))
check(info["computer"] == me_b, "B's list is still the one in the mailbox")

# ---- A, newest collection with a changed list: replaces B's ----
s = send("A", pack(col_mod=1300, n=10))
info = json.loads(py("A", "from car_review.common import load_pairing\nfrom car_review.helper import Relay\nprint(Relay(load_pairing(create=False)).get('list-info').decode())"))
check(s["ready"] == 10 and info["col_mod"] == 1300, f"A (newest) replaces it (ready {s.get('ready')})")

# ---- applying answers once ----
py("A", "from car_review.common import load_pairing\nfrom car_review.helper import Relay\nimport json\n"
        "Relay(load_pairing(create=False)).put('grades/100-phone1', json.dumps({'grades': []}).encode())")
a_claim = json.loads(helper("A", "claim-grades", "grades/100-phone1").stdout)
b_claim = json.loads(helper("B", "claim-grades", "grades/100-phone1").stdout)
check(a_claim["ok"] is True, "A claims the answers first")
check(b_claim["ok"] is False and b_claim.get("by"), f"B is told another computer is applying them ({b_claim.get('by')})")
helper("A", "delete-grades", "grades/100-phone1")
left = py("A", "from car_review.common import load_pairing\nfrom car_review.helper import Relay\nprint(sorted(Relay(load_pairing(create=False)).files()))")
check("grades/100-phone1" not in left and "claims/" not in left, f"after applying, the answers and A's claim are gone ({left})")
b_claim = json.loads(helper("B", "claim-grades", "grades/100-phone2").stdout)
check(b_claim["ok"] is True, "B can claim a different file straight away")

shutil.rmtree(TMP, ignore_errors=True)
print("\n" + ("ALL PASSED" if not fails else f"{len(fails)} FAILED: {fails}"))
