"""Audio Review background helper: makes missing audio, encrypts, and uploads the audio list.

Runs in the Audio Review Python environment (it needs the Kokoro voice and `cryptography`),
started by the add-on so it can keep going after Anki closes:

    python -m car_review.helper send   --pack pack.json
    python -m car_review.helper overnight   # after closing Anki: wait for the next day's list
    python -m car_review.helper status

Audio is cached on this computer by fingerprint, so each clip is only ever made once. Only
clips the phone doesn't have yet are uploaded (the phone lists what it holds in "have"), packed
into a few bundle files that the phone deletes once it has them. The phone gets a partial list
every 25 cards, so on a big first run it can start with the cards that are already ready.
Progress is written to status.json for the add-on to show.
"""

from __future__ import annotations

import argparse
import ctypes
import gzip
import hashlib
import importlib
import json
import os
import subprocess
import secrets
import sys
import threading
import time
import traceback
from pathlib import Path

import requests

from .common import (CACHE, HAVE_CACHE, HOME, INBOX, LIST_SENT, OVERNIGHT, PACK, PAIRING, PHONE, RELAY, STATUS, VOICE_SPEED,
                     missing_text, note_phone, pid_alive, forget_what_phone_has, load_pairing, most_copies, overnight_plan,
                     pairing_link, this_computer, voice_options)
from .pairing import Pairing, join_pairing, new_join_code
from .ui import Progress, Stopped, run_with_window
from .voice import Voice, available_engine

BATCH = 25
BUNDLE_BYTES = 1_800_000          # one relay file (the relay's limit is 1.9 MB)
BUNDLES = HOME / "bundles.json"   # bundle name -> clip names, for bundles the phone hasn't fetched
MAILBOX_BUDGET = 80_000_000       # audio waiting for the phone, at most (the relay allows 100 MB)
# Send to phone hands audio over live, while the phone is open: only this much waits in the
# mailbox at a time, so nothing big is ever parked on the relay (its database is shared by everyone).
LIVE_WINDOW = 12_000_000          # stop uploading and wait for the phone at this much waiting
LIVE_RESUME = 4_000_000           # carry on once the phone has brought it down to this
LIVE_LIST_EVERY = 60              # seconds: while audio is being made, the phone gets what's ready this often
PHONE_HINT_AFTER = 45             # seconds without the phone picking up: say "open it"
PHONE_GIVE_UP = 10 * 60           # then stop handing over (and take back what it didn't pick up)
PHONE_GIVE_UP_UNSEEN = 3 * 60     # sooner if the phone hasn't picked up anything in this send
OPEN_PHONE = "Now open Audio Review on your phone and keep its screen on."
RESEND_AFTER = 36 * 3600          # the relay deletes files after 3 days: refresh an unchanged list before
# Clips stay in the cache for good: they're small next to a deck's media, and a card that comes
# back never needs voicing again.


_job_started = None  # when the job running in this process began (Anki's box shows it)


def write_status(**fields) -> None:
    HOME.mkdir(parents=True, exist_ok=True)
    fields["updated"] = int(time.time())
    if _job_started:
        fields["started"] = _job_started
    STATUS.write_text(json.dumps(fields))


_caffeinate = None


def keep_awake(on: bool) -> None:
    """Ask the computer not to sleep while working (closing the lid still sleeps)."""
    global _caffeinate
    if sys.platform == "win32":
        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0))
    elif sys.platform == "darwin":
        import os
        import subprocess

        if on and _caffeinate is None:
            # Stays awake while this process runs, and stops by itself if it ends.
            _caffeinate = subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
        elif not on and _caffeinate is not None:
            _caffeinate.terminate()
            _caffeinate = None


def be_gentle() -> None:
    """Run at low priority (and the voice on 3 cores), so studying and anything else stay smooth."""
    if sys.platform == "win32":
        BELOW_NORMAL_PRIORITY_CLASS = 0x4000
        k32 = ctypes.windll.kernel32
        # Handles are pointer-sized: without these types the 64-bit handle gets truncated.
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        k32.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        k32.SetPriorityClass(k32.GetCurrentProcess(), BELOW_NORMAL_PRIORITY_CLASS)
    else:
        import os

        os.nice(10)


def load_voice(voice: Voice, progress: Progress) -> None:
    if voice.loaded:
        return
    progress.phase = "Loading the voice…"
    progress.event("Loading the voice (on a slow laptop this takes about a minute).", "quiet")
    started = time.time()
    progress.run(voice.load)
    progress.phase = ""
    progress.event(f"Voice ready ({voice.label}, {time.time() - started:.0f} s).")


def make_clip(voice: Voice, text: str, progress: Progress) -> bytes:
    """One clip as mp3, loading the voice first if needed. Raises Stopped as soon as Stop is
    pressed, without waiting for the clip (or the voice) to finish."""
    load_voice(voice, progress)
    started = time.time()
    clip = progress.run(voice.mp3, text)
    note_speed(time.time() - started, voice.label)
    return clip


def gpu_copies() -> int:
    """How many copies of the voice to run on the NVIDIA card: the setting, or else as many as
    its free memory takes (~0.6 GB each, keeping 1 GB for everything else), at most 4. Measured
    on an RTX 3060 Ti: 2 copies 1.9x, 4 copies 2.9x, 6-8 copies 3.4x; more than fit slows to a crawl."""
    chosen = voice_options()["copies"]
    if chosen:
        return max(1, chosen)
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        free_mb = int(out.stdout.split()[0])
    except Exception:  # noqa: BLE001 - no nvidia-smi: a cautious two
        return 2
    return max(1, min(4, (free_mb - 1000) // 700))


class Ahead:
    """Clips made ahead of the main loop by more copies of the voice: on an NVIDIA card (one copy
    leaves the card idle most of the time; with several, it stays busy), or on the processor for
    Make audio for whole decks (several copies of a few threads each beat one copy of many: the
    voice's work on one short clip doesn't spread well over many threads). Each copy takes the next
    clip in the order the main loop will want them and writes it straight into the audio cache,
    so a Stop or a newer list loses nothing. The main loop calls wait(fp) for each clip it needs:
    if a copy has it (or is making it), it waits; otherwise it makes the clip itself, as before.
    A copy that can't load (not enough memory) just isn't used."""

    def __init__(self, jobs: list[tuple[str, str]], copies: int, label: str, progress: Progress,
                 threads: int | None = None) -> None:
        self.progress = progress
        self.label = label
        self.threads = threads  # None: on the graphics card; a number: processor threads per copy
        self.pending: dict[str, str] = {fp: text for fp, text in jobs if not (CACHE / f"{fp}.mp3").exists()}
        self.busy: set[str] = set()
        self.made: set[str] = set()
        self.alive = copies
        self.closed = False
        self.last_done: float | None = None
        self.cv = threading.Condition()
        for n in range(copies):
            threading.Thread(target=self._work, args=(n,), daemon=True).start()

    def _paused(self) -> bool:
        return self.progress.paused

    def _work(self, n: int) -> None:
        try:
            voice = Voice(gpu=self.threads is None, threads=self.threads)
            voice.load()
            if self.threads is None and voice.device != "graphics card":
                raise RuntimeError("it couldn't use the graphics card")
            while True:
                with self.cv:
                    while not self.closed and self.pending and (self._paused() and not self.progress.stopped):
                        self.cv.wait(0.5)
                    if self.closed or self.progress.stopped or not self.pending:
                        return
                    fp, text = next(iter(self.pending.items()))
                    del self.pending[fp]
                    self.busy.add(fp)
                ok = False
                try:
                    part = CACHE / f"{fp}.part{n}"
                    part.write_bytes(voice.mp3(text))
                    part.replace(CACHE / f"{fp}.mp3")
                    ok = True
                except Exception as err:  # noqa: BLE001 - the main loop makes this clip itself
                    log(f"voice copy {n + 1}: a clip failed: {err}")
                with self.cv:
                    self.busy.discard(fp)
                    if ok:
                        self.made.add(fp)
                        now = time.time()
                        if self.last_done is not None and self.threads is None:  # the real speed
                            note_speed(now - self.last_done, self.label)  # (overnight's is kept apart)
                        self.last_done = now
                    self.cv.notify_all()
        except Exception as err:  # noqa: BLE001 - e.g. the card's memory is full: fewer copies
            log(f"voice copy {n + 1} not used: {err}")
        finally:
            with self.cv:
                self.alive -= 1
                self.cv.notify_all()

    def wait(self, fp: str) -> bool:
        """True if a copy made this clip (count it as made here). Raises Stopped on Stop."""
        with self.cv:
            while fp in self.busy or (fp in self.pending and self.alive > 0):
                if self.progress.stopped:
                    raise Stopped
                self.cv.wait(0.2)
            self.pending.pop(fp, None)  # no copy left to make it: the caller does
            if fp in self.made:
                self.made.discard(fp)
                return True
            return False

    def close(self) -> None:
        with self.cv:
            self.closed = True
            self.pending.clear()
            self.cv.notify_all()


def start_ahead(voice: Voice, jobs: list[tuple[str, str]], progress: Progress,
                overnight: bool = False) -> Ahead | None:
    """Several copies of the voice on an NVIDIA card, or, for the overnight job (Make audio for
    whole decks), on the processor as Settings ▸ Voice ▸ Test speed chose. None for one copy."""
    if len(jobs) < 4:
        return None
    load_voice(voice, progress)
    if voice.device != "graphics card":
        plan = overnight_plan()
        if not overnight or plan["copies"] < 2:
            return None
        progress.event(f"Making audio with {plan['copies']} copies of the voice on the processor "
                       f"({plan['threads']} threads each).", "quiet")
        return Ahead(jobs, plan["copies"], voice.label, progress, threads=plan["threads"])
    copies = gpu_copies()
    if copies < 2:
        return None
    progress.event(f"Making audio with {copies} copies of the voice on the graphics card.", "quiet")
    return Ahead(jobs, copies, voice.label, progress)


def note_overnight_speed(secs: float) -> None:
    """The overnight job's real speed (seconds a clip over a whole run), for its time estimates."""
    import os

    plan = dict(overnight_plan(), cores=os.cpu_count() or 4, measured=round(secs, 3))
    try:
        OVERNIGHT.write_text(json.dumps(plan))
    except OSError:
        pass


# Made-up lines for the speed test: about as long as a typical card side.
TEST_LINES = (
    "The most common cause of community acquired pneumonia is Streptococcus pneumoniae.",
    "First line treatment for absence seizures is ethosuximide.",
    "Beta blockers can hide the warning signs of low blood sugar.",
    "The femoral nerve supplies the quadriceps and the skin of the front of the thigh.",
    "High potassium shows peaked T waves on the ECG.",
    "Metformin's most serious side effect is lactic acidosis.",
    "The antidote for warfarin is vitamin K, with prothrombin complex concentrate when bleeding.",
    "Deep, rapid breathing in metabolic acidosis is called Kussmaul breathing.",
)


def speed_test(progress: Progress) -> None:
    """Settings ▸ Voice ▸ Test speed: how fast this computer makes audio, and the setting for
    Make audio for whole decks (the overnight job). It runs 1, 2, 3… copies of the voice on the
    processor side by side, and stops adding copies once one more is barely faster: the
    processor is then full, or warm enough to slow itself down (every processor does that to
    protect itself; no program can read its temperature without an administrator's password).
    It keeps the fewest copies within 10% of the fastest, a little below the limit."""
    if not take_lock() and not wait_turn(progress):
        return
    try:
        _speed_test(progress)
    finally:
        LOCK.unlink(missing_ok=True)


def _timed(voices: list[Voice], clips: int, progress: Progress) -> float:
    """Seconds a clip with these copies working side by side on `clips` clips."""
    jobs = [TEST_LINES[i % len(TEST_LINES)] for i in range(clips)]
    lock = threading.Lock()
    errors: list[Exception] = []

    def work(voice: Voice) -> None:
        try:
            while not progress.stopped:
                with lock:
                    if not jobs:
                        return
                    line = jobs.pop()
                voice.mp3(line)
        except Exception as err:  # noqa: BLE001 - reported below
            errors.append(err)

    started = time.time()
    threads = [threading.Thread(target=work, args=(v,), daemon=True) for v in voices]
    for t in threads:
        t.start()
    for t in threads:
        while t.is_alive():
            if progress.stopped:
                raise Stopped
            t.join(0.2)
    if errors:
        raise errors[0]
    return (time.time() - started) / clips


def _speed_test(progress: Progress) -> None:
    import os

    cores = os.cpu_count() or 4
    per = 2 if cores >= 4 else 1
    most = most_copies()
    keep_awake(True)
    progress.quiet_note = "Keeps the computer busy for a few minutes: best while you're not using it."
    progress.unit = "steps"
    progress.step(0, most + 1)
    try:
        progress.phase = "Loading the voice…"
        everyday = Voice(gpu=False)
        progress.run(everyday.load)
        progress.run(everyday.mp3, "Warm up.")
        progress.phase = "Everyday speed: one copy of the voice, as while you study…"
        everyday_secs = progress.run(_timed, [everyday], 8, progress)
        progress.event(f"Everyday (1 copy, {everyday.label.split(' on ')[-1]}): {everyday_secs:.2f} s a clip.")
        everyday = None  # its memory goes to the copies
        progress.step(1, most + 1)

        pool: list[Voice] = []
        results: dict[int, float] = {}
        for copies in range(1, most + 1):
            if not progress.checkpoint():
                raise Stopped
            progress.phase = f"Trying {copies} {'copy' if copies == 1 else 'copies'} of the voice side by side…"
            try:
                while len(pool) < copies:
                    voice = Voice(gpu=False, threads=per)
                    progress.run(voice.load)
                    progress.run(voice.mp3, "Warm up.")
                    pool.append(voice)
            except Stopped:
                raise
            except Exception as err:  # noqa: BLE001 - e.g. out of memory: the copies so far are the limit
                progress.event(f"{copies} copies didn't fit ({str(err)[:120]}); stopping there.", "warn")
                break
            # Long enough (about 30 s) for a processor that slows down when warm to show it.
            guess = min(results.values()) if results else everyday_secs
            clips = max(4 * copies, min(80, int(30 / max(0.05, guess))))
            secs = progress.run(_timed, pool, clips, progress)
            results[copies] = secs
            progress.event(f"{copies} {'copy' if copies == 1 else 'copies'} of {per} threads: {secs:.2f} s a clip.")
            progress.step(copies + 1, most + 1)
            if copies > 1 and secs > min(v for c, v in results.items() if c < copies) * 0.92:
                break  # not even 8% faster: the processor is full
        if not results:
            raise RuntimeError("the voice couldn't run")
        fastest = min(results.values())
        chosen = min(c for c, v in results.items() if v <= fastest * 1.1)
        secs = results[chosen]
        OVERNIGHT.write_text(json.dumps({"copies": chosen, "threads": per, "secs": round(secs, 3),
                                         "everyday": round(everyday_secs, 3), "cores": cores,
                                         "tested": int(time.time())}))
        progress.phase = ""
        progress.finish(
            f"Overnight (Make audio for whole decks): {chosen} {'copy' if chosen == 1 else 'copies'} of the voice, "
            f"{secs:.2f} s a clip, about {per_thousand(secs)} per 1,000 cards. "
            f"Everyday (while you study): {everyday_secs:.2f} s a clip, gentle on the computer. Saved ✓")
    except Stopped:
        progress.finish("Speed test stopped. Nothing was changed.")
    except Exception as err:  # noqa: BLE001
        progress.finish(f"The speed test stopped with an error: {err}", failed=True)
    finally:
        keep_awake(False)


def per_thousand(secs: float) -> str:
    """'25 min' or '1 h 10 min': the time for 1,000 cards (2,000 clips) at `secs` a clip."""
    total = 2000 * secs
    return f"{round(total / 60)} min" if total < 3600 else f"{int(total // 3600)} h {round(total % 3600 / 60)} min"


def note_speed(secs: float, engine: str) -> None:
    """Add one clip's time to this computer's measured speed (for the estimates in Anki). The
    recent clips count most, so a new computer or engine settles in after a few dozen clips."""
    try:
        data = json.loads(VOICE_SPEED.read_text())
    except (OSError, ValueError):
        data = {}
    if data.get("engine") != engine:
        data = {"engine": engine, "secs": 0.0, "clips": 0}
    keep = min(1.0, 199 / max(1, data["clips"]))  # about the last 200 clips
    data["secs"] = data["secs"] * keep + secs
    data["clips"] = data["clips"] * keep + 1
    try:
        VOICE_SPEED.write_text(json.dumps(data))
    except OSError:
        pass


def snippet(text: str, n: int = 48) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


class Relay:
    def __init__(self, pairing: Pairing) -> None:
        self.p = pairing
        self.box = f"{RELAY}/{pairing.box_id}"
        self.session = requests.Session()
        self.session.headers["X-Write-Key"] = pairing.write_key
        self.last_updated = None

    def _retry(self, fn):
        for attempt in range(6):
            try:
                r = fn()
                if r.status_code < 500:
                    return r
            except requests.RequestException:
                pass
            time.sleep(min(60, 2 ** attempt))
        raise RuntimeError("relay unreachable")

    def files(self, prefix: str = "") -> dict[str, dict]:
        """The mailbox's files (name -> size, updated), in one request."""
        r = self._retry(lambda: self.session.get(self.box, params={"prefix": prefix}, timeout=60))
        return {f["name"]: f for f in r.json().get("files", [])} if r.ok else {}

    def names(self, prefix: str) -> set[str]:
        return set(self.files(prefix))

    def put(self, name: str, data: bytes) -> int:
        """Encrypt and upload a file; returns its size as stored."""
        blob = self.p.encrypt(name, data)
        r = self._retry(lambda: self.session.put(f"{self.box}/{name}", data=blob, timeout=120))
        if r.status_code == 413 and "full" in r.text:
            raise MailboxFull(name)
        if not r.ok:
            raise RuntimeError(f"upload of {name} failed: {r.status_code} {r.text[:200]}")
        try:
            self.last_updated = r.json().get("updated")  # the relay's time for this upload
        except ValueError:
            self.last_updated = None
        return len(blob)

    def delete(self, name: str) -> None:
        self._retry(lambda: self.session.delete(f"{self.box}/{name}", timeout=60))

    def get(self, name: str) -> bytes | None:
        r = self._retry(lambda: self.session.get(f"{self.box}/{name}", timeout=60))
        return self.p.decrypt(name, r.content) if r.ok else None


class MailboxFull(RuntimeError):
    """The relay holds as much of this user's data as it allows; more goes once the phone fetches."""


def read_json(data: bytes):
    """A JSON file from the relay, gzipped or not."""
    return json.loads(gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data)


def pack_bundle(clips: list[tuple[str, bytes]]) -> bytes:
    """Many clips in one file: b"CRB1", a 4-byte header length, the JSON header
    [[name, size], ...], then the clips back to back."""
    header = json.dumps([[n, len(d)] for n, d in clips], separators=(",", ":")).encode()
    return b"CRB1" + len(header).to_bytes(4, "big") + header + b"".join(d for _, d in clips)


class Outbox:
    """Gets clips to the phone: only the ones it doesn't hold yet, in as few uploads as possible.
    The phone uploads "have" (the clips it holds) when it syncs, and deletes each bundle once its
    clips are stored, so a bundle still in the mailbox is one the phone hasn't fetched yet. If the
    phone loses its audio, "have" shrinks and the missing clips are simply sent again."""

    def __init__(self, relay: Relay, progress: Progress | None = None) -> None:
        self.relay = relay
        self.progress = progress
        # One request for everything in the mailbox; "have" is downloaded only if the phone has
        # uploaded a new one since the last time.
        files = relay.files()
        self.listing = files  # for note_phone once the send is done
        cached = read_file_json(HAVE_CACHE)
        have = files.get("have")
        if have and cached.get("updated") == have["updated"]:
            self.have = set(cached.get("clips", []))
        else:
            try:
                data = relay.get("have") if have else None
                self.have = set(read_json(data)["clips"]) if data else set()
            except (ValueError, KeyError, OSError):
                self.have = set()
            if have:
                HAVE_CACHE.write_text(json.dumps({"updated": have["updated"], "clips": sorted(self.have)}))
        try:
            known = json.loads(BUNDLES.read_text())
        except (OSError, ValueError):
            known = {}
        self.bundles = {b: clips for b, clips in known.items() if b in files}
        self.sizes = {b: files[b]["size"] for b in self.bundles}
        # Audio already waiting for the phone (any bundle, known here or not) counts toward the budget.
        self.waiting = sum(f["size"] for n, f in files.items() if n.startswith("audio/"))
        self.uploaded_bytes = 0
        self.full = False
        self.coming = {n for clips in self.bundles.values() for n in clips}
        self.pending: list[tuple[str, bytes]] = []
        self.pending_names: set[str] = set()
        self.size = 0
        self.uploads = 0
        self.session: set[str] = set()  # bundles uploaded by this send
        self._save()

    def own_waiting(self) -> int:
        """Bytes of this computer's audio the phone hasn't picked up yet."""
        return sum(self.sizes.get(b, 0) for b in self.bundles)

    def refresh(self) -> int:
        """Look at the mailbox again: a bundle that's gone was picked up by the phone (it deletes
        each one once stored), so its clips are on the phone now. Returns how many went."""
        files = self.relay.files("audio/")
        gone = [b for b in self.bundles if b not in files]
        for b in gone:
            self.have.update(self.bundles.pop(b))
            self.sizes.pop(b, None)
        self.coming = {n for clips in self.bundles.values() for n in clips}
        self.waiting = sum(f["size"] for f in files.values())
        if gone:
            self._save()
        return len(gone)

    def take_back(self) -> int:
        """Delete this send's bundles the phone didn't pick up, so nothing is left parked on the
        relay. The clips stay on this computer for the next Send to phone."""
        left = [b for b in self.bundles if b in self.session]
        for b in left:
            self.relay.delete(b)
            self.bundles.pop(b, None)
            self.sizes.pop(b, None)
        self.coming = {n for clips in self.bundles.values() for n in clips}
        self._save()
        return len(left)

    def reachable(self, name: str) -> bool:
        return name in self.have or name in self.coming

    def add(self, name: str, path: Path) -> bool:
        """Queue a clip for the phone. False when the mailbox already holds as much audio as it
        should: the phone fetches that first, and the rest goes at a later send (nearest due first)."""
        if self.reachable(name) or name in self.pending_names:
            return True
        data = path.read_bytes()
        if self.full or self.waiting + self.size + len(data) > MAILBOX_BUDGET:
            self.full = True
            return False
        if self.pending and self.size + len(data) > BUNDLE_BYTES:
            self.flush()
            if self.full:
                return False
        self.pending.append((name, data))
        self.pending_names.add(name)
        self.size += len(data)
        return True

    def flush(self) -> None:
        if not self.pending:
            return
        name = "audio/b-" + secrets.token_hex(8)
        try:
            stored = self.relay.put(name, pack_bundle(self.pending))
        except MailboxFull:
            self.full = True  # these clips go at a later send, once the phone has fetched
            self.pending, self.pending_names, self.size = [], set(), 0
            return
        self.bundles[name] = [n for n, _ in self.pending]
        self.session.add(name)
        self.sizes[name] = stored  # as the mailbox lists it, so the phone list doesn't change
        self.waiting += stored
        self.uploaded_bytes += stored
        self.coming |= self.pending_names
        self.uploads += 1
        if self.progress:
            self.progress.stats["uploads"] = self.uploads
            self.progress.event(f"Uploaded {len(self.pending):,} clips in one file ({self.size / 1e6:.1f} MB).",
                                to_log=False)
        self.pending, self.pending_names, self.size = [], set(), 0
        self._save()

    def _save(self) -> None:
        HOME.mkdir(parents=True, exist_ok=True)
        BUNDLES.write_text(json.dumps(self.bundles))


def phone_list(pack: dict, cards: list[dict], pairing: Pairing, pending: int, unvoiced: int = 0,
               bundles: dict[str, int] | None = None, nxt: dict | None = None, ready_next: set | None = None,
               unsent: int = 0, sending: int = 0, unvoiced_today: int = 0, unsent_today: int = 0,
               later_days: int = 1) -> dict:
    """The list the phone downloads (gzipped): clips named by their relay name, plus the bundles
    to fetch them from, and the next day's list (nxt) for the phone to switch to at the rollover."""
    ready_next = ready_next or set()
    bundles = bundles or {}
    # pending: cards still coming in this send; unvoiced: cards with no audio on the computer yet;
    # unsent: cards whose audio is made but not on the phone (it comes at the next Send to phone);
    # *_today: how many of those are due today (the rest are for the coming later_days days);
    # sending: while Send to phone hands audio over live, when this list was put (the phone keeps
    # fetching for a few minutes after it).
    out = dict(pack, cards=[], pending=pending, unvoiced=unvoiced, unsent=unsent, sending=sending,
               unvoiced_today=unvoiced_today, unsent_today=unsent_today, later_days=later_days,
               bundles=sorted(bundles), bundle_bytes=bundles)
    # Cards not on the phone yet still count as siblings for the phone's fallback: [note, day].
    sent = {c["cid"] for c in cards}
    out["held_back"] = [[c["nid"], c["due_day"]] for c in pack["cards"] if c["cid"] not in sent]
    for c in cards:
        c = dict(c)
        c["q_audio"] = pairing.audio_name(c["q_audio"])
        c["a_audio"] = pairing.audio_name(c["a_audio"])
        out["cards"].append(c)
    if pack.get("announce"):
        rename = lambda a: dict(a, audio=pairing.audio_name(a["audio"]))  # noqa: E731
        out["announce"] = {"blocks": [rename(a) for a in pack["announce"]["blocks"]],
                           "end": rename(pack["announce"]["end"])}
    out.pop("next", None)
    out.pop("voice_missing", None)
    out.pop("live", None)
    if nxt:
        # The next day's list. A card this list already has (with the same audio) only carries
        # what changes ("same": the phone fills in the rest); the others come whole. Cards whose
        # audio isn't on the phone yet are left out, as in the list itself.
        here = {c["cid"]: c for c in cards}
        entries = []
        for c in nxt["cards"]:
            mine = here.get(c["cid"])
            if mine and (mine["q_audio"], mine["a_audio"]) == (c["q_audio"], c["a_audio"]):
                entries.append({k: c[k] for k in NEXT_DAY_FIELDS if k in c} | {"same": 1})
            elif c["cid"] in ready_next:
                entries.append(dict(c, q_audio=pairing.audio_name(c["q_audio"]), a_audio=pairing.audio_name(c["a_audio"])))
        out["next"] = {k: nxt[k] for k in ("anki_today", "next_day_at", "review_limits", "learn_ahead_secs", "made_at")}
        out["next"]["cards"] = entries
    return out


def fingerprint(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def list_fingerprint(phone: dict) -> str:
    """The phone list without when it was made, and with cards in a fixed order: Anki's order
    drifts a little during the day, which isn't worth an upload."""
    by_cid = lambda cards: sorted(cards, key=lambda c: c["cid"])  # noqa: E731
    same = dict(phone, made_at=None, col_mod=None, cards=by_cid(phone["cards"]))
    if phone.get("next"):
        same["next"] = dict(phone["next"], made_at=None, col_mod=None, cards=by_cid(phone["next"]["cards"]))
    return fingerprint(same)


def pack_fingerprint(pack: dict, nxt: dict | None) -> str:
    """The same for what Anki handed over (before any audio or mailbox work)."""
    by_cid = lambda cards: sorted(cards, key=lambda c: c["cid"])  # noqa: E731
    return fingerprint({"pack": dict(pack, made_at=None, col_mod=None, voice_missing=None, cards=by_cid(pack["cards"])),
                        "next": dict(nxt, made_at=None, col_mod=None, cards=by_cid(nxt["cards"])) if nxt else None})


def read_file_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


# What can differ between a card in today's list and the same card in the next day's list.
NEXT_DAY_FIELDS = ("cid", "kind", "block", "deck", "due_day", "due_at", "again_secs", "hard_secs", "good_secs", "easy_secs", "learn_steps",
                   "relearn_steps", "remaining_steps", "is_relearning")


def announce_clips(pack: dict) -> list[dict]:
    """The spoken cues in a list: "<deck> done." per block and "All decks done."."""
    a = pack.get("announce") or {}
    return [*a.get("blocks", []), *([a["end"]] if a.get("end") else [])]


LOCK = HOME / "helper.lock"
LAST_SENT = HOME / "last-sent.json"  # the Anki day of the last list that reached the phone


def take_lock(lock: Path = LOCK) -> bool:
    """Only one send runs at a time. A later request just leaves a newer pack for it to pick up."""
    import os

    if lock.exists():
        try:
            if pid_alive(int(lock.read_text())):
                return False
        except ValueError:
            pass
    lock.write_text(str(os.getpid()))
    return True


def log(text: str) -> None:
    # stderr: some commands answer Anki with JSON on stdout. Started from Anki, both go to helper.log.
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}", file=sys.stderr, flush=True)


ENGINE_TRIED = HOME / "anki-engine.json"  # the last failed try at adding Anki's engine
ENGINE_RETRY_AFTER = 24 * 3600


def add_anki_engine(version: str, progress: Progress | None) -> bool:
    """Add Anki's engine (the version of the Anki that sent the list) to this Python, for the next
    day's list. Only in a send with a window (nothing hidden): a quick send while Anki is open
    leaves it for the window when Anki closes. After a failure (offline, a version PyPI doesn't
    have), tries again a day later rather than at every send."""
    from . import voice_setup

    if progress is None or progress.windowless:
        log(f"next day's list: not made (this needs Anki's engine {version} in Audio Review's Python; "
            "it's added the next time Anki closes)")
        return False
    tried = read_file_json(ENGINE_TRIED)
    if tried.get("version") == version and time.time() - tried.get("at", 0) < ENGINE_RETRY_AFTER:
        log(f"next day's list: not made (adding Anki's engine {version} failed recently; tries again tomorrow)")
        return False
    progress.event(f"Adding Anki's engine ({version}) for tomorrow's list: once per Anki version.")
    phase = progress.phase
    try:
        voice_setup.install_anki_engine(version, lambda label, _done: setattr(progress, "phase", label),
                                        lambda: progress.stopped, python=Path(sys.executable))
    except Exception as err:  # noqa: BLE001 - the send goes on without tomorrow's list
        ENGINE_TRIED.write_text(json.dumps({"version": version, "at": int(time.time())}))
        log(f"next day's list: not made (couldn't add Anki's engine {version}; details in setup.log)")
        return False
    finally:
        progress.phase = phase
    ENGINE_TRIED.unlink(missing_ok=True)
    importlib.invalidate_caches()
    log(f"Anki's engine {version} added to Audio Review's Python")
    return True


def next_day(pack: dict, progress: Progress | None = None) -> dict | None:
    """The next Anki day's list, made now from Anki's own scheduler on a copy of the collection
    (morning.py), for the phone to switch to when Anki's day changes. Only that day's cards."""
    from . import morning

    version = morning.engine_needed()
    if version and not add_anki_engine(version, progress):
        return None
    started = time.time()
    try:
        nxt = morning.build_next_day_pack()
    except Exception as err:  # the phone then falls back to this list's reviews
        log(f"next day's list: not made ({err})")
        return None
    if nxt["anki_today"] != pack["anki_today"] + 1:
        log(f"next day's list: skipped (it's for day {nxt['anki_today']}, the list is for day {pack['anki_today']})")
        return None
    nxt["cards"] = [c for c in nxt["cards"] if c["due_day"] <= nxt["anki_today"]]
    log(f"next day's list: {len(nxt['cards'])} cards for day {nxt['anki_today']} ({time.time() - started:.0f} s)")
    return nxt


def send(pack_path: Path, progress: Progress) -> None:
    """Upload the audio list. Voices missing cards first if the pack asks for it; otherwise sends just the cards that already have audio. If a newer pack is
    saved while this runs, it switches to the newer one."""
    if not PAIRING.exists():
        # No phone paired with this computer (yet): there's nobody to send to, so only make the
        # audio if asked (it's kept for when a phone is paired), instead of filling a new mailbox.
        if json.loads(pack_path.read_text(encoding="utf-8")).get("voice_missing"):
            prepare(pack_path, progress)
        else:
            progress.auto_close = True
            progress.finish("No phone is paired with this computer, so nothing was sent "
                            "(Tools ▸ Audio Review ▸ Connect phone).")
        return
    if not take_lock():
        if progress.windowless:
            # A quick send while another job runs: that job picks up this newer list itself.
            progress.finish("Another Audio Review job is already running; it will pick up this newer list.")
            return
        if not wait_turn(progress):
            return
    global _job_started
    _job_started = int(time.time())
    write_status(**dict(read_file_json(STATUS), state="sending", unchanged=False, newer_elsewhere=None, made=0))
    pairing = load_pairing()
    relay = Relay(pairing)
    voice = Voice()
    CACHE.mkdir(parents=True, exist_ok=True)
    be_gentle()
    keep_awake(True)
    started = time.time()
    made = 0
    voicing = False
    try:
        pack = json.loads(pack_path.read_text(encoding="utf-8"))
        loaded_at = pack_path.stat().st_mtime
        # The next day's list, so the phone has it in the morning without this computer on.
        progress.phase = "Making tomorrow's list from Anki's scheduler…"
        nxt = next_day(pack, progress)
        progress.phase = ""
        sent = read_file_json(LIST_SENT)
        if (sent.get("pack") == pack_fingerprint(pack, nxt)
                and (sent.get("complete") or (sent.get("listed") and not pack.get("live")))
                and time.time() - sent.get("list_at", 0) < RESEND_AFTER):
            # Nothing changed since the last send, and the phone got all of it (or, for a send that
            # only updates the list, the list is already up to date): no requests at all.
            log("unchanged since the last send: nothing sent")
            write_status(**dict(read_file_json(STATUS), state="done", unchanged=True))
            progress.auto_close = True
            progress.finish("Your phone already has everything: nothing to send. Done ✓" if pack.get("live") else
                            "Nothing changed since the last send, so there was nothing to send. Done ✓")
            return
        progress.phase = "Checking what your phone already has…"
        outbox = Outbox(relay, progress)
        progress.phase = ""
        me = this_computer()
        other = newer_list_elsewhere(relay, outbox.listing, pack, me)
        if other and other["newer"]:
            log(f"{other['name']} already sent a list from a newer collection: nothing sent (sync Anki here first)")
            write_status(**dict(read_file_json(STATUS), state="done", unchanged=False, newer_elsewhere=other["name"]))
            progress.auto_close = True
            progress.finish(f"Your other computer ({other['name']}) already sent a newer list, so this one wasn't sent. "
                            "Sync Anki here to catch up. Done ✓")
            return
        # Another computer's (older or equal) list is in the mailbox: this one replaces it even if
        # this computer's own last list hasn't changed.
        replace_other = other is not None
        progress.event(f"Your phone has {len(outbox.have):,} clips"
                       + (f"; {len(outbox.bundles):,} audio files are waiting for it in the mailbox." if outbox.bundles
                          else "."), to_log=False)
        names: dict[str, str] = {}

        def relay_name(fp: str) -> str:
            if fp not in names:
                names[fp] = pairing.audio_name(fp)
            return names[fp]

        def put_list(pack: dict, ready: list[dict], **counts) -> None:
            outbox.flush()  # the list only names clips the phone can already get
            ready_next = {c["cid"] for c in ready if c.get("next_only")}
            ready = [c for c in ready if not c.get("next_only")]
            phone = phone_list(pack, ready, pairing, bundles={b: outbox.sizes.get(b, 0) for b in outbox.bundles},
                               nxt=nxt, ready_next=ready_next, **counts)
            phone["computer"] = me["name"]  # the phone shows where its list came from
            progress.stats["ready"] = len(ready)
            fp = list_fingerprint(phone)
            sent = read_file_json(LIST_SENT)
            if fp == sent.get("list") and time.time() - sent.get("list_at", 0) < RESEND_AFTER and not replace_other:
                progress.event(f"Phone list unchanged ({len(ready):,} cards ready): not sent again.", "ok", to_log=False)
                return
            relay.put("list", gzip.compress(json.dumps(phone, separators=(",", ":")).encode(), mtime=0))
            note = {"computer": me["id"], "name": me["name"], "col_mod": pack.get("col_mod", 0), "made_at": pack["made_at"]}
            relay.put("list-info", json.dumps(note).encode())
            # Remember this note as seen, so the next send doesn't download it to find it's our own.
            LIST_SENT.write_text(json.dumps(dict(sent, list=fp, list_at=int(time.time()), complete=False,
                                                 info_seen=relay.last_updated, info_note=note)))
            progress.event(f"Phone list updated: {len(ready):,} of {len(pack['cards']):,} cards ready.",
                           "ok", to_log=False)

        first = True
        live = phone_away = False
        picked = False  # the phone has picked something up in this send
        unvoiced = unsent = unvoiced_today = unsent_today = 0
        later_days = 1
        ready: list[dict] = []
        while True:
            if not first:
                loaded_at = pack_path.stat().st_mtime
                pack = json.loads(pack_path.read_text(encoding="utf-8"))
                nxt = next_day(pack, progress)
            first = False
            # The next day's cards that this list doesn't have (or has with other audio) get audio too.
            here = {c["cid"]: (c["q_audio"], c["a_audio"]) for c in pack["cards"]}
            extra = [dict(c, next_only=1) for c in (nxt["cards"] if nxt else [])
                     if here.get(c["cid"]) != (c["q_audio"], c["a_audio"])]
            cards = pack["cards"] + extra
            # Once asked to make audio (Make audio for today and tomorrow), a newer quick list (closing Anki) keeps it going.
            # Making audio takes a while and uses power, so only a job with a window does it.
            voicing = voicing or (pack.get("voice_missing", True) and not progress.windowless)
            # Audio goes to the phone only on Send to phone, live while the phone is open (see
            # LIVE_WINDOW). Every other send (Anki's sync, open and close) updates the list only:
            # nothing waits on the shared relay for a phone that isn't there.
            live = (live or bool(pack.get("live"))) and not phone_away
            progress.title = ("Audio Review: making audio and sending to your phone" if live and voicing
                              else "Audio Review: sending to your phone" if live
                              else "Audio Review: making audio" if voicing else "Audio Review: updating your phone's list")

            # The few spoken cues first: made when voicing, handed over with the rest.
            for cue in announce_clips(pack):
                path = CACHE / f"{cue['audio']}.mp3"
                if outbox.reachable(relay_name(cue["audio"])):
                    continue  # already on the phone
                if not path.exists() and voicing and not progress.stopped:
                    try:
                        path.write_bytes(make_clip(voice, cue["text"], progress))
                    except Stopped:
                        continue
                    made += 1
                    progress.stats["made"] = made
                if path.exists() and live:
                    outbox.add(relay_name(cue["audio"]), path)

            def clips(card: dict) -> tuple:
                return (card["q_audio"], card["question"]), (card["a_audio"], card["answer"])

            def cached(card: dict) -> bool:
                return all((CACHE / f"{fp}.mp3").exists() for fp, _ in clips(card))

            def reachable(card: dict) -> bool:
                return all(outbox.reachable(relay_name(fp)) for fp, _ in clips(card))

            def on_phone(card: dict) -> bool:
                return all(relay_name(fp) in outbox.have for fp, _ in clips(card))

            main = len(pack["cards"])  # cards[main:] are the next day's extras

            def phone_now(sending: bool) -> None:
                """The phone's list as it stands: every card it has or can fetch right now."""
                ready = [cards[j] for j in sorted(ready_idx)]
                got = sum(1 for j in ready_idx if j < main)
                put_list(pack, ready, pending=main - got if sending else 0, sending=int(time.time()) if sending else 0)
                write_status(state="sending", ready=got, total=main, made=made,
                             elapsed=int(time.time() - started), made_at=pack["made_at"])

            def give_up_after() -> int:
                return PHONE_GIVE_UP if picked else PHONE_GIVE_UP_UNSEEN

            def hand_over(target: int, final: bool = False) -> str:
                """Wait while the phone picks up what's waiting, until at most `target` bytes of it
                are left: "ok", "stopped" (Stop pressed) or "away" (no phone for give_up_after()).
                final: all the audio is made, so the window shows it's only waiting for the phone."""
                nonlocal picked
                last_change = last_put = time.time()
                told = False
                if final and outbox.own_waiting() > target:
                    told = True
                    progress.unit = "cards on your phone"
                    progress.step(sum(1 for c in pack["cards"] if on_phone(c)), main)
                    progress.phase = ""
                    progress.event("All the audio is made. Waiting for your phone to pick it up: open Audio Review "
                                   "on it and keep its screen on.", "warn")
                try:
                    while outbox.own_waiting() > target:
                        # Partway too, the window says it's waiting for the phone (the bar stands still
                        # meanwhile): at once if the phone hasn't picked anything up in this send, else
                        # after a few quiet seconds, so a phone that's open doesn't make it flicker.
                        if final or not picked or time.time() - last_change > 10:
                            progress.waiting_until = last_change + give_up_after()
                            if not told and not final and not picked:
                                told = True
                                progress.phase = "Waiting for your phone: open Audio Review on it and keep the screen on."
                                progress.event(progress.phase, "warn")
                        if not progress.checkpoint():
                            return "stopped"
                        time.sleep(2)
                        try:
                            got = outbox.refresh()
                        except RuntimeError:  # no connection for a moment: keep waiting
                            got = 0
                        have = sum(1 for c in pack["cards"] if on_phone(c))
                        if got:
                            picked = True
                            last_change, told = time.time(), final
                            progress.stats["ready"] = have
                            if final:
                                progress.step(have, main)
                            else:
                                progress.waiting_until = 0.0
                                progress.phase = f"Your phone has picked up {have:,} of {main:,} cards."
                        elif not told and time.time() - last_change > PHONE_HINT_AFTER:
                            told = True
                            progress.phase = "Waiting for your phone: open Audio Review on it and keep the screen on."
                            progress.event(progress.phase, "warn")
                        if time.time() - last_change > give_up_after():
                            return "away"
                        if time.time() - last_put > 45:  # the phone keeps receiving while this is fresh
                            phone_now(True)
                            last_put = time.time()
                    return "ok"
                finally:
                    progress.phase = ""
                    progress.waiting_until = 0.0

            def phone_left() -> None:
                nonlocal live, phone_away
                taken = outbox.take_back()
                live, phone_away = False, True
                ready_idx.intersection_update(i for i, c in enumerate(cards) if reachable(c))
                progress.event(f"Your phone didn't pick up for {give_up_after() // 60} minutes, so the rest of the "
                               f"audio stays on this computer ({taken} files taken back from the mailbox).", "warn")

            # Cards the phone can already play go in every list sent from here on, so a partial
            # list or a Stop never leaves the phone with fewer cards than it had.
            # A card the phone already holds the audio for is ready even if this computer never made
            # that audio (another computer sharing the phone did): it's never voiced again.
            ready_idx = {i for i, c in enumerate(cards) if reachable(c)}
            to_voice = {i for i, c in enumerate(cards) if i not in ready_idx and not cached(c)} if voicing else set()
            to_upload = {i for i, c in enumerate(cards) if i not in ready_idx and cached(c)} if live else set()
            # Voice the nearest due days first; the phone list keeps Anki's play order.
            order = sorted(to_voice | to_upload, key=lambda i: (cards[i]["due_day"], i))
            # Count what takes the time: the cards needing audio, or else the cards to hand over.
            progress.unit = "cards needing audio" if to_voice else "cards to send"
            work_total, work_done = len(to_voice) or len(order), 0
            progress.step(0, work_total)
            if progress.stats["ready"] is None:
                progress.stats["ready"] = len(ready_idx)
            progress.event(f"{len(cards):,} cards in the list: {len(ready_idx):,} already on the phone"
                           + (f", {len(to_voice):,} need audio" if to_voice else "")
                           + (f", {len(to_upload):,} to send" if to_upload else "") + ".")
            if live and order:
                progress.quiet_note = OPEN_PHONE
                progress.event("Open Audio Review on your phone and keep its screen on: the audio goes straight to it.",
                               "ok", to_log=False)
                phone_now(True)  # the phone starts receiving
            ahead = start_ahead(voice, [(fp, text) for i in order if i in to_voice for fp, text in clips(cards[i])
                                        if not outbox.reachable(relay_name(fp))], progress) if to_voice else None
            newer = False
            last_list = time.time()
            for i in order:
                if not progress.checkpoint():
                    break  # stopped by the user: the phone keeps every card that's ready
                if pack_path.stat().st_mtime != loaded_at:
                    newer = True
                    progress.event("Anki saved a newer list; switching to it (audio made so far is kept).")
                    break
                if live and outbox.own_waiting() + outbox.size >= LIVE_WINDOW:
                    phone_now(True)
                    result = hand_over(LIVE_RESUME)
                    if result == "stopped":
                        break
                    if result == "away":
                        phone_left()
                        if not voicing:
                            break
                if i not in to_voice and not live:
                    continue  # its audio is made; the phone gets it at the next Send to phone
                card_started, card_made, sent_ok = time.time(), 0, live
                try:
                    for fp, text in clips(cards[i]):
                        path = CACHE / f"{fp}.mp3"
                        if outbox.reachable(relay_name(fp)):
                            continue  # the phone has it already (made here or on another computer)
                        if not path.exists():
                            if progress.stopped:
                                raise Stopped
                            if not (ahead and ahead.wait(fp) and path.exists()):
                                path.write_bytes(make_clip(voice, text, progress))
                            made += 1
                            card_made += 1
                            progress.stats["made"] = made
                        if live:
                            sent_ok = outbox.add(relay_name(fp), path) and sent_ok
                except Stopped:
                    break  # the clip being made is dropped; the phone keeps every card that's ready
                if sent_ok:
                    ready_idx.add(i)
                elif live and not voicing:
                    break  # the mailbox is full and there's nothing to make: the rest goes next time
                if card_made:
                    progress.event(f"Audio made: “{snippet(cards[i]['question'])}” "
                                   f"({time.time() - card_started:.0f} s)", "quiet", to_log=False)
                if i not in to_voice and to_voice:
                    continue
                work_done += 1
                progress.step(work_done, work_total)
                if live and time.time() - last_list >= LIVE_LIST_EVERY:
                    # Audio is still being made: the phone gets what's ready so far.
                    phone_now(True)
                    try:
                        picked = bool(outbox.refresh()) or picked
                    except RuntimeError:
                        pass
                    last_list = time.time()
            if ahead:
                ahead.close()
            if newer:
                continue  # start over with the newer list; finished clips are reused
            if live:
                outbox.flush()
                if not progress.stopped:
                    phone_now(True)  # everything handed over is named in the list
                    if hand_over(0, final=True) == "away":
                        phone_left()
                if progress.stopped and outbox.take_back():
                    ready_idx.intersection_update(i for i, c in enumerate(cards) if reachable(c))
            ready = [cards[j] for j in sorted(ready_idx)]
            unvoiced = sum(1 for i, c in enumerate(pack["cards"]) if i not in ready_idx and not cached(c))
            unsent = main - sum(1 for j in ready_idx if j < main) - unvoiced
            # Today's (or overdue) cards apart from the coming days', so every message can say which.
            today_missing = [c for i, c in enumerate(pack["cards"])
                             if i not in ready_idx and c["due_day"] <= pack["anki_today"]]
            unvoiced_today = sum(1 for c in today_missing if not cached(c))
            unsent_today = len(today_missing) - unvoiced_today
            later_days = max([c["due_day"] - pack["anki_today"] for c in pack["cards"]] + [1])
            put_list(pack, ready, pending=0, unvoiced=unvoiced, unsent=unsent, sending=0,
                     unvoiced_today=unvoiced_today, unsent_today=unsent_today, later_days=later_days)
            ready = [c for c in ready if not c.get("next_only")]
            log(f"sent: {len(ready)} cards, {outbox.uploads} audio bundles uploaded, "
                f"{len(outbox.have)} clips already on the phone"
                + (f"; {unsent} cards' audio is on this computer, not the phone yet" if unsent else ""))
            sent = read_file_json(LIST_SENT)
            listed = not unvoiced and not progress.stopped
            LIST_SENT.write_text(json.dumps(dict(sent, pack=pack_fingerprint(pack, nxt), listed=listed,
                                                 complete=listed and not unsent and not outbox.full)))
            LAST_SENT.write_text(json.dumps({"anki_today": pack["anki_today"], "made_at": pack["made_at"],
                                             "sent": int(time.time())}))
            if outbox.uploads:
                note_phone(relay.files())
            else:
                note_phone(outbox.listing)
            break
        state = "stopped" if progress.stopped else "done"
        write_status(state=state, ready=len(ready), total=len(pack["cards"]), made=made, unvoiced=unvoiced,
                     unsent=unsent, unvoiced_today=unvoiced_today, unsent_today=unsent_today,
                     later_days=later_days, phone_away=phone_away, elapsed=int(time.time() - started), made_at=pack["made_at"])
        message = (f"{len(ready):,} of {len(pack['cards']):,} cards are on your phone"
                   + (f" ({made:,} new clips made)" if made else "") + ".")
        if phone_away:
            message += (" Your phone didn't pick up the rest, so it stays on this computer. Open Audio Review "
                        "on your phone, then press Send to phone again.")
        elif unsent:
            message += (f" Audio for {missing_text(unsent_today, unsent - unsent_today, later_days)} is ready on "
                        "this computer: open Audio Review on your phone, then press Send to phone.")
        if outbox.full:
            message += " (The mailbox is full: your phone needs to download what's waiting first.)"
        if unvoiced:
            message += (f" {missing_text(unvoiced_today, unvoiced - unvoiced_today, later_days)} {'has' if unvoiced == 1 else 'have'} no audio "
                        "yet: press Send to phone.")
        progress.auto_close = not live or (not unsent and not unvoiced and not phone_away)
        if phone_away or unsent:
            progress.quiet_note = "To send the rest: open Audio Review on your phone first, then press Send to phone."
        elif progress.quiet_note == OPEN_PHONE:
            progress.quiet_note = "Your phone has everything it needs."
        progress.finish(message + (" Stopped early." if progress.stopped else " Done ✓"))
    except Exception as err:
        write_status(state="error", error=str(err), detail=traceback.format_exc()[-2000:])
        progress.finish(f"Stopped by an error: {err}", failed=True)
        raise
    finally:
        keep_awake(False)
        LOCK.unlink(missing_ok=True)


def stop_running() -> bool:
    """End the job holding the lock (Anki's box ▸ Stop). Audio already made stays in the cache."""
    try:
        pid = int(LOCK.read_text())
    except (OSError, ValueError):
        return False
    if not pid_alive(pid):
        LOCK.unlink(missing_ok=True)
        return False
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        os.kill(pid, 15)
    LOCK.unlink(missing_ok=True)
    write_status(**dict(read_file_json(STATUS), state="stopped"))
    log(f"stopped the running job (pid {pid}) from Anki")
    return True


def wait_turn(progress: Progress) -> bool:
    """Wait, with the window saying so, until the job that's running now finishes. False if the
    user pressed Stop meanwhile. One job at a time: two would make audio side by side."""
    log("waiting for the Audio Review job that's already running")
    progress.phase = "Waiting for the Audio Review job that's already running to finish…"
    while not take_lock():
        if progress.stopped:
            progress.finish("Stopped before it started.")
            return False
        time.sleep(2)
    progress.phase = ""
    return True


def prepare(pack_path: Path, progress: Progress) -> None:
    """Make audio ahead of time (nearest due date first) without uploading anything."""
    global _job_started
    if not take_lock() and not wait_turn(progress):
        return
    _job_started = int(time.time())
    try:
        _prepare(pack_path, progress)
    finally:
        LOCK.unlink(missing_ok=True)


def _prepare(pack_path: Path, progress: Progress) -> None:
    pack = json.loads(pack_path.read_text(encoding="utf-8"))
    cards = sorted(pack["cards"], key=lambda c: c["due_day"])
    todo: dict[str, str] = {}
    for c in cards:
        for fp, text in ((c["q_audio"], c["question"]), (c["a_audio"], c["answer"])):
            if fp not in todo and not (CACHE / f"{fp}.mp3").exists():
                todo[fp] = text
    overnight = bool(pack.get("overnight"))  # Make audio for whole decks: the whole processor
    voice = Voice()
    CACHE.mkdir(parents=True, exist_ok=True)
    if overnight:  # normal priority: it's meant for when the computer isn't being used
        progress.quiet_note = "Uses most of the computer to go faster: best while you're not using it."
    else:
        be_gentle()
    keep_awake(True)
    started = time.time()
    total = len(todo)
    progress.unit = "clips"
    made = 0
    try:
        progress.event(f"{len(cards):,} cards in the list; {total:,} clips still need audio.")
        ahead = start_ahead(voice, list(todo.items()), progress, overnight=overnight)
        timed_from: float | None = None  # the overnight speed, measured once the copies are loaded
        timed = 0
        for fp, text in todo.items():
            if not progress.checkpoint():
                break
            clip_started = time.time()
            try:
                if not (ahead and ahead.wait(fp) and (CACHE / f"{fp}.mp3").exists()):
                    (CACHE / f"{fp}.mp3").write_bytes(make_clip(voice, text, progress))
            except Stopped:
                break  # the clip being made is dropped; the ones before it are kept
            made += 1
            if timed_from is None:
                timed_from = time.time()
            else:
                timed += 1
            progress.stats["made"] = made
            progress.event(f"Audio made: “{snippet(text)}” ({time.time() - clip_started:.0f} s)", "quiet",
                           to_log=False)
            progress.step(made, total)
            if made % 20 == 0:
                write_status(state="preparing audio ahead", made=made, total=total, cards=len(cards),
                             elapsed=int(time.time() - started))
        if ahead:
            ahead.close()
        if overnight and ahead and ahead.threads and timed >= 50 and timed_from:
            note_overnight_speed((time.time() - timed_from) / timed)
        state = "stopped" if progress.stopped else "prepared"
        write_status(state=state, made=made, total=total, cards=len(cards), elapsed=int(time.time() - started))
        progress.finish(f"{made:,} of {total:,} clips made." + (" Stopped early; it carries on next time." if progress.stopped else " Done ✓"))
    except Exception as err:
        write_status(state="error", error=str(err), detail=traceback.format_exc()[-2000:])
        progress.finish(f"Stopped by an error: {err}", failed=True)
        raise
    finally:
        keep_awake(False)


# ---------- Several computers, one phone ----------

def newer_list_elsewhere(relay: Relay, listing: dict, pack: dict, me: dict) -> dict | None:
    """With several computers sharing a phone, each list also leaves a small "list-info" note:
    which computer sent it and when its collection last changed. Returns the note when the list
    in the mailbox came from another computer, with "newer": True if that computer's collection
    had changed more recently than this one (then this computer doesn't replace it). None when the
    list there is this computer's own, or there's none. A single computer makes no extra requests:
    the note is read only when someone else wrote it."""
    info = listing.get("list-info")
    if not info:
        return None
    sent = read_file_json(LIST_SENT)
    updated = info.get("updated", 0)
    if sent.get("info_seen") == updated:
        note = sent.get("info_note") or {}
    else:
        try:
            note = json.loads(relay.get("list-info") or b"{}")
        except ValueError:
            note = {}
        LIST_SENT.write_text(json.dumps(dict(sent, info_seen=updated, info_note=note)))
    if not note or note.get("computer") == me["id"]:
        return None
    return dict(note, name=note.get("name") or "another computer",
                newer=note.get("col_mod", 0) > pack.get("col_mod", 0))


CLAIM_SECS = 600  # a claim to be applying answers counts this long


def claim_grades(names: list[str]) -> dict:
    """Before applying phone answers: leave a note that this computer is applying these grade
    files, then look for another computer's note about the same files. If both wrote one at the
    same moment, the earlier note (then the smaller id) wins. {"ok": True} or {"ok": False, "by": name}.
    Once applied and synced, Anki's own record of applied answers keeps any computer from
    applying them again; this covers two computers with Anki open at the same time."""
    relay = Relay(load_pairing(create=False))
    me = this_computer()
    mine = {"computer": me["id"], "name": me["name"], "names": sorted(names), "at": time.time()}
    relay.put(f"claims/{me['id']}", json.dumps(mine).encode())
    for name in relay.files("claims/"):
        if name == f"claims/{me['id']}":
            continue
        try:
            other = json.loads(relay.get(name) or b"{}")
        except ValueError:
            continue
        if (other.get("names") and set(other["names"]) & set(names) and time.time() - other.get("at", 0) < CLAIM_SECS
                and (other["at"], other.get("computer", "")) < (mine["at"], me["id"])):
            relay.session.delete(f"{relay.box}/claims/{me['id']}", timeout=60)
            return {"ok": False, "by": other.get("name") or "your other computer"}
    return {"ok": True}


JOIN_MINUTES = 30  # a join code works this long


def join_offer() -> str:
    """Leave this computer's pairing for another computer, under a new one-time code."""
    pairing = load_pairing(create=False)
    code = new_join_code()
    offer = {"code": pairing.code, "from": this_computer()["name"], "at": int(time.time())}
    Relay(join_pairing(code)).put("join", json.dumps(offer).encode())
    log(f"join code offered to another computer (works {JOIN_MINUTES} min)")
    return code


def join_cancel(code: str) -> None:
    """Delete a join code's box (after it was used, or when the window offering it closes)."""
    relay = Relay(join_pairing(code))
    try:
        relay.session.delete(relay.box, timeout=30)
    except requests.RequestException:
        pass  # the relay deletes it within 3 days anyway


def join(code: str) -> dict:
    """Take the pairing another computer offered: from now on this computer sends to the same phone."""
    relay = Relay(join_pairing(code))
    data = relay.get("join")
    if data is None:
        raise SystemExit("That code wasn't found. It works once, for 30 minutes: make a new one on the other computer.")
    offer = json.loads(data)
    if time.time() - offer.get("at", 0) > JOIN_MINUTES * 60:
        join_cancel(code)
        raise SystemExit("That code has expired. Make a new one on the other computer.")
    Pairing.from_code(offer["code"])  # check it's a real pairing before saving it
    HOME.mkdir(parents=True, exist_ok=True)
    PAIRING.write_text(json.dumps({"code": offer["code"], "created": int(time.time()), "joined_from": offer.get("from")}))
    forget_what_phone_has()  # this computer knows nothing yet about what the phone holds
    join_cancel(code)
    log(f"joined the phone paired with {offer.get('from') or 'another computer'}")
    return {"from": offer.get("from") or "your other computer"}


def keep_timing(name: str, data: bytes) -> None:
    """Keep the phone's clip timings (times only, no card text) for tools/timing_report.py.
    The inbox is cleared on every fetch, so they're copied out; the last 14 days are kept."""
    try:
        timing = json.loads(data).get("timing")
    except ValueError:
        return
    if not timing:
        return
    folder = HOME / "timing"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / (name.replace("/", "_") + ".json")).write_text(json.dumps(timing), encoding="utf-8")
    for old in sorted(folder.glob("*.json"), key=lambda f: f.stat().st_mtime)[:-14]:
        old.unlink()


def main() -> None:
    # Started with pythonw.exe (no console window), Python has nowhere to print; keep a log instead.
    if sys.stderr is None or sys.stdout is None:
        HOME.mkdir(parents=True, exist_ok=True)
        log = open(HOME / "helper.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log
    ap = argparse.ArgumentParser(prog="car_review.helper")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("send", help="make missing audio, encrypt and upload an audio list")
    s.add_argument("--pack", type=Path, required=True)
    s.add_argument("--no-window", action="store_true", help="don't show the progress window")
    pr = sub.add_parser("prepare", help="make audio ahead of time for a list (no upload)")
    pr.add_argument("--pack", type=Path, required=True)
    pr.add_argument("--no-window", action="store_true", help="don't show the progress window")
    sub.add_parser("speed-test", help="time the voice on this computer and choose the overnight setting (window)")
    sub.add_parser("status", help="print the last progress report")
    sub.add_parser("stop", help="stop the Audio Review job that's running (audio made so far is kept)")
    sub.add_parser("link", help="print the phone pairing link")
    sub.add_parser("repair", help="forget the old phone: delete its box and make a new pairing")
    sub.add_parser("engine", help="print which voice engine is installed (onnx, torch or none)")
    vc = sub.add_parser("voice-check", help="make one short clip to check the voice works")
    vc.add_argument("--gpu", action="store_true", help="try the graphics card, and time a few clips")
    sub.add_parser("fetch-grades", help="download and decrypt the phone's grades into the inbox folder")
    sub.add_parser("join-offer", help="print a one-time code that lets another computer join this phone")
    jc = sub.add_parser("join-cancel", help="withdraw a join code")
    jc.add_argument("code")
    jn = sub.add_parser("join", help="join the phone another computer is paired with, using its code")
    jn.add_argument("code")
    # Retired: the 4:30 am task (its runs now just remove it) and the overnight wait.
    sub.add_parser("morning", help="(retired) removes the old 4:30 am task")
    o = sub.add_parser("overnight", help="(retired) does nothing")
    o.add_argument("--pack", type=Path, default=PACK)
    sub.add_parser("unschedule", help="remove the old 4:30 am task")
    sub.add_parser("next-day", help="print a summary of the next day's list (for checking)")
    cg = sub.add_parser("claim-grades", help="say this computer is applying these grade files (several computers)")
    cg.add_argument("names", nargs="+")
    d = sub.add_parser("delete-grades", help="delete grade files from the relay once they're applied")
    d.add_argument("names", nargs="+")
    args = ap.parse_args()
    if args.cmd in ("send", "prepare"):
        title = "Audio Review: sending to your phone" if args.cmd == "send" else "Audio Review: making audio ahead"
        progress = Progress(title)
        progress.windowless = args.no_window
        work = (lambda p: send(args.pack, p)) if args.cmd == "send" else (lambda p: prepare(args.pack, p))
        if args.no_window:
            work(progress)
        else:
            run_with_window(progress, work)
        # A clip given up on by Stop may still be running on a side thread: don't wait for it.
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(0)
    elif args.cmd == "speed-test":
        progress = Progress("Audio Review: speed test")
        run_with_window(progress, speed_test)
        sys.stdout.flush()
        os._exit(0)
    elif args.cmd == "status":
        print(STATUS.read_text() if STATUS.exists() else "{}")
    elif args.cmd == "stop":
        print(json.dumps({"stopped": stop_running()}))
    elif args.cmd == "link":
        forget_what_phone_has()  # a phone may be (re)pairing, with no audio yet
        print(pairing_link(load_pairing()))
    elif args.cmd == "engine":
        print(available_engine() or "none")
    elif args.cmd == "voice-check":
        voice = Voice(gpu=True if args.gpu else None)
        started = time.time()
        clip = voice.mp3("Audio Review is ready.")
        result = {"engine": voice.engine, "device": voice.device, "bytes": len(clip), "secs": round(time.time() - started, 1)}
        if args.gpu:  # a few more clips, timed, once the voice is loaded
            started = time.time()
            for line in ("The first line treatment for absence seizures is ethosuximide.",
                         "Beta blockers lower heart rate and blood pressure.",
                         "The most common cause of community acquired pneumonia is Streptococcus pneumoniae."):
                voice.mp3(line)
            result["secs_per_clip"] = round((time.time() - started) / 3, 2)
            from .voice import DEVICE_FILE
            result["note"] = json.loads(DEVICE_FILE.read_text()).get("note", "") if DEVICE_FILE.exists() else ""
        print(json.dumps(result))
    elif args.cmd == "repair":
        if PAIRING.exists():
            old = load_pairing(create=False)
            requests.delete(f"{RELAY}/{old.box_id}", headers={"X-Write-Key": old.write_key}, timeout=60)
            PAIRING.unlink()
        load_pairing()
        print("new pairing made; scan the new QR code on your phone")
    elif args.cmd == "join-offer":
        print(json.dumps({"code": join_offer()}))
    elif args.cmd == "join-cancel":
        join_cancel(args.code)
    elif args.cmd == "join":
        print(json.dumps(join(args.code)))
    elif args.cmd == "fetch-grades":
        relay = Relay(load_pairing(create=False))
        INBOX.mkdir(parents=True, exist_ok=True)
        for old in INBOX.glob("*.json"):
            old.unlink()
        files = relay.files()  # the whole mailbox in the same one request, for Anki's main screen
        note_phone(files)
        names = sorted(n for n in files if n.startswith("grades/"))
        for name in names:
            data = relay.get(name)
            if data is not None:
                (INBOX / (name.replace("/", "_") + ".json")).write_bytes(data)
                keep_timing(name, data)
        print(json.dumps(names))
    elif args.cmd == "claim-grades":
        print(json.dumps(claim_grades(args.names)))
    elif args.cmd == "delete-grades":
        relay = Relay(load_pairing(create=False))
        for name in [*args.names, f"claims/{this_computer()['id']}"]:
            relay.session.delete(f"{relay.box}/{name}", timeout=60)
        seen = read_file_json(PHONE)
        if seen:
            PHONE.write_text(json.dumps(dict(seen, grades=max(0, seen.get("grades", 0) - len(args.names)))))
    elif args.cmd == "morning":
        from . import morning

        morning.unschedule()
        log("the 4:30 am task isn't needed any more (the next day's list goes with every send): removed it")
    elif args.cmd == "overnight":
        pass
    elif args.cmd == "next-day":
        pack = json.loads(PACK.read_text(encoding="utf-8"))
        nxt = next_day(pack, Progress("next day"))  # a manual check: may add Anki's engine
        if nxt:
            print(json.dumps({"anki_today": nxt["anki_today"], "cards": len(nxt["cards"]),
                              "kinds": {k: sum(c["kind"] == k for c in nxt["cards"]) for k in ("review", "learn", "new")}}))
    elif args.cmd == "unschedule":
        from . import morning

        morning.unschedule()


if __name__ == "__main__":
    main()
