"""Build the audio list: the cards Anki would give you in the chosen decks, in Anki's order,
turned into spoken text, plus what Again and Good do to each one.

Uses only Anki's own Python API, so it runs the same inside Anki (the add-on) and on a
copy of a collection (tools). It never changes the collection.

    pack = build_pack(col, ["Deck A", "Deck B"])

Each deck ("block") is played in full before the next, in the order given.
- Today's cards come straight from Anki's study queue for that deck, so the order, limits
  and sibling burying are exactly Anki's.
- Learning cards still waiting on their timer are added with the time they're due.
- Tomorrow's reviews are added (labelled with their day), ordered by the deck preset's review
  sort order, so a list made at night works the next morning. The app only plays cards due
  on the current Anki day.
- New cards are left out (reviews and learning cards only): which new cards Anki shows depends on
  burying and how many you want that day, so they're best done in Anki itself.
- Each deck gets a short spoken "<deck> done." clip, and the list an "All decks done." clip.
"""

from __future__ import annotations

import hashlib
import math
import random
import time

from anki.collection import Collection
from anki.consts import QUEUE_TYPE_DAY_LEARN_RELEARN, QUEUE_TYPE_LRN, QUEUE_TYPE_NEW, QUEUE_TYPE_REV

from .speech import to_speech

VOICE = "af_heart"
VOICE_VERSION = "kokoro-82m-v1"  # change when the voice or its settings change, to remake audio
PACK_VERSION = 1


def audio_fingerprint(text: str) -> str:
    return hashlib.sha256(f"{VOICE}|{VOICE_VERSION}|{text}".encode()).hexdigest()


def build_pack(col: Collection, deck_names: list[str], days_ahead: int = 1, now: float | None = None,
               include_new: bool = False) -> dict:
    now = time.time() if now is None else now
    sched = col.sched
    today = sched.today
    prefs = col.get_preferences().scheduling
    previous_deck = col.decks.get_current_id()

    cards: list[dict] = []
    skipped: dict[str, int] = {}
    seen_cards: set[int] = set()
    note_days: dict[int, set[int]] = {}  # note id -> days that already have one of its cards
    review_limits: list[int] = []
    last_day = today + days_ahead
    try:
        for block, name in enumerate(deck_names):
            did = col.decks.id_for_name(name)
            if not did:
                skipped[f"deck not found: {name}"] = 1
                review_limits.append(0)
                continue
            review_limits.append(_review_limit(col, did))
            block_start = len(cards)
            for card, kind, states, due_day in _block_cards(col, did, today, days_ahead):
                if card.id in seen_cards:
                    continue
                seen_cards.add(card.id)
                if kind == "new" and not include_new:
                    skipped["new card (audio plays reviews)"] = skipped.get("new card (audio plays reviews)", 0) + 1
                    continue
                entry = _card_entry(col, card, kind, states, block, name, due_day, skipped)
                if entry is None:
                    continue
                # One card per note per day, as Anki's sibling burying does. Today's cards come from
                # Anki's queue, which already buries siblings; a later review that clashes with a
                # sibling moves to the next free day, as it would in Anki, or waits for a later list.
                days = note_days.setdefault(card.nid, set())
                if kind == "review" and entry["due_day"] > today:
                    while entry["due_day"] in days:
                        entry["due_day"] += 1
                    if entry["due_day"] > last_day:
                        skipped["sibling already that day"] = skipped.get("sibling already that day", 0) + 1
                        continue
                elif kind == "review" and entry["due_day"] in days:
                    skipped["sibling already that day"] = skipped.get("sibling already that day", 0) + 1
                    continue
                days.add(entry["due_day"])
                cards.append(entry)
            cards[block_start:] = _order_block(cards[block_start:], col.decks.config_dict_for_deck_id(did))
    finally:
        col.decks.select(previous_deck)

    return {
        "version": PACK_VERSION,
        "made_at": int(now),
        # When the collection last changed: with several computers, the most up-to-date list wins.
        "col_mod": int(col.mod),
        "anki_today": today,
        "next_day_at": sched.day_cutoff,  # when Anki's day after `anki_today` begins
        "learn_ahead_secs": prefs.learn_ahead_secs,
        "voice": VOICE,
        # The answers this add-on applies (1 Again, 2 Hard, 3 Good, 4 Easy). The phone only offers
        # Hard and Easy when the list says so, so an older add-on never gets answers it can't apply.
        "ratings": [1, 2, 3, 4],
        "blocks": deck_names,
        "review_limits": review_limits,  # per block, for the phone's fallback when no list of today arrives
        "cards": cards,
        "skipped": skipped,
        # Spoken cues: "<deck> done." per block, and one at the very end.
        "announce": {
            "blocks": [_clip(f"{_spoken_deck(name)} done.") for name in deck_names],
            "end": _clip("All decks done."),
        },
    }


def whole_deck_cards(col: Collection, deck_names: list[str], include_suspended: bool = False) -> list[dict]:
    """Every card in the decks that works as audio, for making audio ahead, in the order it'll be
    needed: learning cards and reviews by due day, then cards not started yet (in Anki's new-card
    order; they're played once they're reviews), then suspended cards if asked. Only each
    card's text and audio names; its place in that order is "due_day", as `prepare` expects."""
    today = col.sched.today
    out = []
    for name in deck_names:
        did = col.decks.id_for_name(name)
        if not did:
            continue
        ids = ",".join(str(d) for d in col.decks.deck_and_child_ids(did))
        rows = col.db.all(f"select c.id, c.ord, c.queue, c.type, c.due, n.flds, n.mid, n.tags "
                          f"from cards c join notes n on n.id = c.nid where c.did in ({ids})")
        for cid, ord_, queue, ctype, due, flds, mid, tags in rows:
            suspended = queue == -1
            if suspended and not include_suspended:
                continue
            if {"audio-review::skip", "car-review::skip"} & set(tags.lower().split()):
                continue
            notetype = col.models.get(mid)
            if not notetype or notetype["type"] != 1:  # cloze only, as in the audio list
                continue
            fields = flds.split("\x1f")
            spoken = to_speech(fields[0], ord_ + 1, dict(zip([f["name"] for f in notetype["flds"]], fields)))
            if spoken.skip:
                continue
            if ctype == 0:  # not started yet
                rank = 1_000_000 + due
            elif ctype == 2:  # review: its due day (overdue ones today)
                rank = max(due, today)
            else:  # (re)learning
                rank = today
            if suspended:
                rank += 2_000_000
            question, answer = spoken.spoken_question(), spoken.answer_text()
            out.append({"cid": cid, "suspended": suspended, "due_day": rank,
                        "question": question, "q_audio": audio_fingerprint(question),
                        "answer": answer, "a_audio": audio_fingerprint(answer)})
    out.sort(key=lambda c: c["due_day"])
    return out


def _spoken_deck(name: str) -> str:
    """'Medicine::Cardiology' is said as 'Cardiology'."""
    return name.split("::")[-1].replace("_", " ").strip()


def _clip(text: str) -> dict:
    return {"text": text, "audio": audio_fingerprint(text)}


def _block_cards(col: Collection, did: int, today: int, days_ahead: int):
    """Yield (card, kind, scheduling states, due_day) for one deck block, in play order.

    due_day is the first Anki day the card can be played. New cards and learning cards that are
    due now stay playable on later days too, as in Anki (unfinished new cards come back tomorrow).
    """
    col.decks.select(did)
    queued = col.sched.get_queued_cards(fetch_limit=5000, intraday_learning_only=False)
    for qc in queued.cards:
        card = col.get_card(qc.card.id)
        due_day = card.due if card.queue == QUEUE_TYPE_REV else today
        yield card, _kind(card), qc.states, due_day

    # Learning cards whose timer hasn't run out yet aren't in the queue; add them with their due time.
    # Interday learning cards (steps of a day or more) due on a later day in the window come too.
    deck_ids = [d for d in col.decks.deck_and_child_ids(did)]
    ids = ",".join(str(d) for d in deck_ids)
    waiting = col.db.all(
        f"select id, queue, due from cards where did in ({ids}) and "
        f"((queue = {QUEUE_TYPE_LRN} and due < ?) or (queue = {QUEUE_TYPE_DAY_LEARN_RELEARN} and due <= ?)) order by due",
        col.sched.day_cutoff, today + days_ahead,
    )
    for cid, queue, due in waiting:
        card = col.get_card(cid)
        states = col._backend.get_scheduling_states(cid)
        due_day = max(due, today) if queue == QUEUE_TYPE_DAY_LEARN_RELEARN else today
        yield card, _kind(card), states, due_day

    if days_ahead <= 0:
        return
    # Later reviews, ordered like the deck preset's review sort order. Cards buried today (because
    # a sibling was studied, or by hand) come back tomorrow, as Anki unburies them at the new day.
    rows = col.db.all(
        f"select id, queue, type, due from cards where did in ({ids}) and "
        f"((queue = {QUEUE_TYPE_REV} and due > ? and due <= ?) or (queue in (-2, -3) and type = 2 and due <= ?))",
        today, today + days_ahead, today + days_ahead,
    )
    due_days = {cid: (max(due, today + 1) if queue < 0 else due) for cid, queue, _type, due in rows}
    conf = col.decks.config_dict_for_deck_id(did)
    for cid in _sort_reviews(col, list(due_days), conf, today + 1):
        card = col.get_card(cid)
        states = col._backend.get_scheduling_states(cid)
        yield card, "review", states, due_days[cid]
    # New cards buried today come back tomorrow too.
    for cid in col.db.list(f"select id from cards where did in ({ids}) and queue in (-2, -3) and type = 0 order by due"):
        card = col.get_card(cid)
        states = col._backend.get_scheduling_states(cid)
        yield card, "new", states, today + 1


def _review_limit(col: Collection, did: int) -> int:
    """The smallest daily review limit that can apply to a block: its deck's, its parents' and its
    subdecks' (presets and deck-specific overrides). On the safe side: Anki never shows more."""
    ids = set(col.decks.deck_and_child_ids(did)) | {d["id"] for d in col.decks.parents(did)}
    limits = []
    for deck_id in ids:
        deck = col.decks.get(deck_id)
        if not deck or deck.get("dyn"):
            continue
        limits.append(col.decks.config_dict_for_deck_id(deck_id)["rev"]["perDay"])
        if deck.get("reviewLimit") is not None:
            limits.append(deck["reviewLimit"])
    return min(limits) if limits else 0


def _order_block(entries: list[dict], conf: dict) -> list[dict]:
    """Learning cards first, then reviews and new cards per the deck's New/review order.

    Anki's own queue already orders today's cards; this keeps that order within each group and
    places tomorrow's reviews (added after the queue) with the other reviews.
    """
    new_mix = conf.get("newMix", 0)  # 0 mix with reviews, 1 after reviews, 2 before reviews
    new_rank = {0: 1, 1: 2, 2: 0.5}.get(new_mix, 1)
    rank = {"learn": 0, "review": 1, "new": new_rank}
    return sorted(entries, key=lambda e: rank[e["kind"]])  # sorted() is stable


def _kind(card) -> str:
    if card.queue == QUEUE_TYPE_NEW:
        return "new"
    if card.queue in (QUEUE_TYPE_LRN, QUEUE_TYPE_DAY_LEARN_RELEARN):
        return "learn"
    return "review"


def _secs(state) -> int | None:
    """Seconds until the card comes back after this answer, or None if it's done for today."""
    normal = state.normal if state.WhichOneof("kind") == "normal" else state.filtered.rescheduling.original_state
    which = normal.WhichOneof("kind")
    if which == "learning":
        return normal.learning.scheduled_secs
    if which == "relearning":
        return normal.relearning.learning.scheduled_secs
    return None


def _retrievability(card, on_day: int) -> float:
    """FSRS recall probability on a given day (1.0 if the card has no FSRS memory state)."""
    mem = card.memory_state
    if not mem or not mem.stability:
        return 1.0
    decay = getattr(card, "decay", None) or 0.5  # per-card decay exists from FSRS-6 (Anki 25.07)
    factor = 0.9 ** (-1 / decay) - 1
    last_day = card.due - card.ivl
    elapsed = max(0, on_day - last_day)
    return math.pow(1 + factor * elapsed / mem.stability, -decay)


def _sort_reviews(col: Collection, cids: list[int], conf: dict, on_day: int) -> list[int]:
    cards = [col.get_card(c) for c in cids]
    order = conf.get("reviewOrder", 0)
    if order == 11:  # retrievability descending
        cards.sort(key=lambda c: -_retrievability(c, on_day))
    elif order == 7:  # retrievability ascending
        cards.sort(key=lambda c: _retrievability(c, on_day))
    elif order == 3:  # intervals ascending
        cards.sort(key=lambda c: c.ivl)
    elif order == 4:  # intervals descending
        cards.sort(key=lambda c: -c.ivl)
    elif order == 8:  # random
        random.Random(on_day).shuffle(cards)
    else:  # due date (and anything else): oldest due first
        cards.sort(key=lambda c: (c.due, c.id))
    return [c.id for c in cards]


def _card_entry(col, card, kind, states, block, deck_name, due_day, skipped) -> dict | None:
    note = card.note()
    if note.has_tag("audio-review::skip") or note.has_tag("car-review::skip"):  # ⏮⏮⏮: "doesn't work as audio"
        skipped["marked not audio-friendly"] = skipped.get("marked not audio-friendly", 0) + 1
        return None
    notetype = note.note_type()
    if notetype["type"] != 1:  # MODEL_CLOZE
        skipped["not a cloze card"] = skipped.get("not a cloze card", 0) + 1
        return None
    fields = dict(zip([f["name"] for f in notetype["flds"]], note.fields))
    front = note.fields[0]
    spoken = to_speech(front, card.ord + 1, fields)
    if spoken.skip:
        reason = spoken.skip.split(" (")[0]
        skipped[reason] = skipped.get(reason, 0) + 1
        return None
    conf = col.decks.config_dict_for_deck_id(card.odid or card.did)
    question = spoken.spoken_question()
    answer = spoken.answer_text()
    entry = {
        "cid": card.id,
        "nid": card.nid,
        "block": block,
        "deck": deck_name,
        "kind": kind,
        "due_day": due_day,
        "due_at": card.due if card.queue == QUEUE_TYPE_LRN else None,  # epoch secs for intraday learning
        # Seconds until the card comes back after each answer (None: done for today), from Anki.
        "again_secs": _secs(states.again),
        "hard_secs": _secs(states.hard),
        "good_secs": _secs(states.good),
        "easy_secs": _secs(states.easy),
        "learn_steps": [int(m * 60) for m in conf["new"]["delays"]],
        "relearn_steps": [int(m * 60) for m in conf["lapse"]["delays"]],
        "remaining_steps": card.left % 1000 if kind == "learn" else None,
        "is_relearning": card.type == 3,
        "question": question,
        "answer": answer,
        "q_audio": audio_fingerprint(question),
        "a_audio": audio_fingerprint(answer),
    }
    return entry
