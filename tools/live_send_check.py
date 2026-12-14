"""Send to phone, end to end against a local relay, with a pretend phone. Fake cards and fake audio
bytes: nothing from a real collection.

    1. Start a local relay (see dev/testing.md).
    2. python tools/live_send_check.py

Checks that:
- a send from Anki's sync, open or close updates the list only: no audio waits on the relay;
- Send to phone hands the audio over a little at a time while the phone fetches it, and ends with
  everything on the phone and nothing left in the mailbox;
- with no phone picking up, it gives up and takes its audio back off the relay;
- a second Send to phone sends nothing the phone already has.

The helper runs with its own Python (~/CarReview/venv, or set HELPER_PYTHON).
"""
import gzip
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ADDON = Path(__file__).resolve().parent.parent / "addon"
PY = os.environ.get("HELPER_PYTHON") or str(Path.home() / "CarReview" / "venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python"))
RELAY = os.environ.get("RELAY_URL", "http://127.0.0.1:8787/v1")
HOME = Path(tempfile.mkdtemp(prefix="ar-live-"))
ENV = dict(os.environ, CAR_REVIEW_HOME=str(HOME), CAR_REVIEW_RELAY=RELAY)
fails = []
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(ADDON))
os.environ.update(CAR_REVIEW_HOME=str(HOME), CAR_REVIEW_RELAY=RELAY)
from car_review.common import load_pairing  # noqa: E402  (after the environment is set)
from car_review.helper import Relay, read_json  # noqa: E402


def check(ok, what):
    print(("PASS " if ok else "FAIL ") + what)
    if not ok:
        fails.append(what)


def pack(n=40, live=False):
    cards = [{"cid": 1000 + i, "nid": 5000 + i, "q_audio": f"q{i:040x}", "a_audio": f"a{i:040x}", "question": f"Question {i}",
              "answer": f"Answer {i}", "due_day": 100 if i < 30 else 101, "kind": "review", "deck": "Test", "ord": 0} for i in range(n)]
    return {"version": 3, "made_at": int(time.time()), "col_mod": int(time.time() * 1000), "anki_today": 100,
            "next_day_at": int(time.time()) + 36000, "learn_ahead_secs": 1200, "voice": "af_heart",
            "cards": cards, "voice_missing": False, "live": live}


# Small numbers so a few fake clips need several hand-overs, and giving up takes seconds.
TUNE = "h.LIVE_WINDOW = 25_000; h.LIVE_RESUME = 0; h.PHONE_HINT_AFTER = 3; h.PHONE_GIVE_UP = 8; h.PHONE_GIVE_UP_UNSEEN = 6; h.BUNDLE_BYTES = 10_000"


def send(p, wait=True):
    out = HOME / "outbox" / "pack.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(p))
    code = (f"import sys, car_review.helper as h; {TUNE}; "
            f"sys.argv = ['helper', 'send', '--pack', {str(out)!r}, '--no-window']; h.main()")
    proc = subprocess.Popen([PY, "-c", code], cwd=ADDON, env=ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if not wait:
        return proc
    proc.out = proc.communicate(timeout=300)[0]
    return proc


def status():
    return json.loads((HOME / "status.json").read_text())


class Phone(threading.Thread):
    """Does what the app does while receiving: fetch the bundles the list names, store their clips,
    delete them; at the end, report its clips in "have"."""

    def __init__(self, relay):
        super().__init__(daemon=True)
        self.relay, self.clips, self.stop, self.most_waiting, self.lists = relay, set(), False, 0, 0

    def run(self):
        while not self.stop:
            waiting = sum(f["size"] for f in self.relay.files("audio/").values())
            self.most_waiting = max(self.most_waiting, waiting)
            data = self.relay.get("list")
            if data:
                lst = read_json(data)
                self.lists += 1
                for b in lst.get("bundles", []):
                    blob = self.relay.get(b)
                    if blob:
                        self.clips.update(bundle_names(blob))
                        self.relay.delete(b)
            time.sleep(0.5)
        names = sorted(self.clips)
        self.relay.put("have", gzip.compress(json.dumps({"clips": names, "app": 33}).encode()))


def bundle_names(blob):
    """The clip names in a bundle (helper.pack_bundle: b"CRB1", header length, [[name, size], ...])."""
    n = int.from_bytes(blob[4:8], "big")
    return [name for name, _ in json.loads(blob[8:8 + n])]


relay = Relay(load_pairing())
cache = HOME / "audio-cache"
cache.mkdir(parents=True)
p = pack()
for c in p["cards"]:
    for k in ("q_audio", "a_audio"):
        (cache / f"{c[k]}.mp3").write_bytes(os.urandom(3000))

# ---- an ordinary send (Anki's sync, open or close): the list only ----
r = send(p)
s = status()
audio = relay.files("audio/")
check(r.returncode == 0 and s["state"] == "done", f"an ordinary send finishes ({s.get('state')})")
check(not audio, f"…and leaves no audio on the relay ({len(audio)} files)")
check(s.get("unsent") == 40 and s.get("ready") == 0, f"…and says 40 cards' audio is here, not on the phone (unsent {s.get('unsent')})")
lst = read_json(relay.get("list"))
check(lst.get("unsent") == 40 and not lst.get("sending"), "the phone's list says so too")
check(s.get("unsent_today") == 30 and lst.get("unsent_today") == 30 and lst.get("later_days") == 1,
      f"…saying 30 of them are today's and 10 tomorrow's (status {s.get('unsent_today')}, list {lst.get('unsent_today')})")

# ---- Send to phone with nobody picking up: gives up and takes its audio back ----
p = pack(live=True)
started = time.time()
r = send(p)
s = status()
check(r.returncode == 0 and s.get("phone_away"), f"with no phone, Send to phone gives up ({time.time() - started:.0f} s)")
check("open Audio Review on it" in r.out, "…after saying to open Audio Review on the phone")
check(not relay.files("audio/"), "…and takes its audio back off the relay")
lst = read_json(relay.get("list"))
check(not lst.get("sending") and not lst["cards"], f"…and the list holds only what the phone has ({len(lst['cards'])} cards)")

# ---- Send to phone with the phone open ----
phone = Phone(relay)
phone.start()
r = send(pack(live=True))
phone.stop = True
phone.join(10)
s = status()
check(r.returncode == 0 and s["state"] == "done" and s["ready"] == 40,
      f"Send to phone with the phone open: all 40 cards on the phone (ready {s.get('ready')})")
check(phone.most_waiting <= 25_000 + 12_000, f"…never more than the window waiting on the relay (most {phone.most_waiting:,} bytes)")
check(not relay.files("audio/"), "…nothing left in the mailbox")
check(len(phone.clips) >= 80, f"…the phone got every clip ({len(phone.clips)})")
lst = read_json(relay.get("list"))
check(len(lst["cards"]) == 40 and not lst.get("sending") and not lst.get("unsent"), "…and the final list has all 40, no longer sending")

# ---- again: nothing new to send ----
time.sleep(1)
r = send(pack(live=True))
s = status()
uploads = [line for line in r.out.splitlines() if "audio bundles uploaded" in line]
check(r.returncode == 0 and s.get("ready") == 40 and (s.get("unchanged") or any(" 0 audio bundles" in u for u in uploads)),
      f"a second Send to phone sends nothing the phone has ({uploads[-1] if uploads else 'unchanged'})")

shutil.rmtree(HOME, ignore_errors=True)
print("\n" + ("ALL PASSED" if not fails else f"{len(fails)} FAILED: {fails}"))
sys.exit(1 if fails else 0)
