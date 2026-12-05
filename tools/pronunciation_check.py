"""Pronunciation check: which words in your cards the voice says oddly.

Runs Audio Review's speech rules on your cards (from a temporary copy of the collection, never
the original), then the voice's own pronunciation step (misaki) on every acronym-like word, and
lists the ones it's likely to get wrong. No audio is made. Run it with the helper's Python, which
has misaki:

    ~/CarReview/venv/Scripts/python tools/pronunciation_check.py --profile "My Profile" --decks "Medicine"

Lists:
- Read with a break inside: one word said as pieces ("IgA" as "ig A", "H2O" as "H to O").
- Capitals read as a word: worth a look ("COPD" as "copt"); many are right ("AIDS", "GERD").
The full lists go to local/pronunciation.txt (git-ignored: it holds words from your cards).
"""

from __future__ import annotations

import argparse
import collections
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "addon"))
sys.path.insert(0, str(ROOT / "tools"))
from car_review.speech import to_speech  # noqa: E402
from speech_preview import read_cards  # noqa: E402


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", required=True, help="Anki profile name")
    ap.add_argument("--decks", nargs="+", required=True, help="deck names (subdecks included)")
    ap.add_argument("--show", type=int, default=40, help="how many of each list to print")
    args = ap.parse_args()
    from misaki import en, espeak  # the helper's Python has it
    g2p = en.G2P(trf=False, british=False, fallback=espeak.EspeakFallback(british=False), unk="")

    words: collections.Counter[str] = collections.Counter()
    cards = 0
    for _cid, ord_, _queue, fields, _deck in read_cards(args.profile, args.decks, 36500):
        front = next(iter(fields.values()), "")
        if "{{c" not in front:
            continue
        spoken = to_speech(front, ord_ + 1, fields)
        if spoken.skip:
            continue
        cards += 1
        said = spoken.spoken_question() + " " + spoken.answer_text()
        for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9']*", said):
            mixed = re.search(r"[A-Z]", w[1:]) or (re.search(r"\d", w) and re.search(r"[A-Za-z]", w))
            if mixed:
                words[w] += 1

    broken, as_word = [], []
    for w, n in words.most_common():
        phonemes = g2p(w)[0].strip()
        if " " in phonemes:
            broken.append((n, w, phonemes))
        elif re.fullmatch(r"[A-Z]{2,}s?", w) and "ˌ" not in phonemes:
            as_word.append((n, w, phonemes))

    lines = [f"{cards} cards, {len(words)} acronym-like words", ""]
    for title, rows in (("Read with a break inside", broken), ("Capitals read as a word", as_word)):
        lines.append(f"{title}: {len(rows)} words, {sum(r[0] for r in rows)} uses")
        lines += [f"  {n:4}  {w:14} {p}" for n, w, p in rows]
        lines.append("")
    out = ROOT / "local" / "pronunciation.txt"
    out.parent.mkdir(exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")

    print(lines[0])
    for title, rows in (("Read with a break inside", broken), ("Capitals read as a word", as_word)):
        print(f"\n{title}: {len(rows)} words, {sum(r[0] for r in rows)} uses")
        for n, w, p in rows[: args.show]:
            print(f"  {n:4}  {w:14} {p}")
    print("\nwrote", out)


if __name__ == "__main__":
    main()
