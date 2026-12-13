---
name: audio-review-pronunciation
description: >-
  Fixing how Audio Review's voice says words on cards: acronyms read as a word or split into
  pieces, mnemonic letters, units, numbers, symbols, mixed case like IgA or PaO2. Covers the speech
  rules in addon/car_review/speech.py, testing them on made-up and real cards without touching the
  collection, and measuring how many cards get new audio. Use it whenever the user says the voice
  mispronounces something, a card "sounds wrong", or asks about pronunciation, spelling things out,
  or the text that gets spoken.
---

# Audio Review: pronunciation

The voice (Kokoro, through misaki's phonemes) reads the text `speech.py` makes from each card. Most
mistakes come from that text, so fixes go in the rules, not the voice (the maintainer keeps the
default voice and never shortens cards: context matters). Measure before and after; don't guess.

## How the text is made

`speech.py` turns card HTML into spoken text (`to_speech`, then `speakable` on each part). The parts
that fix pronunciation, in the order they matter:
- `WORDS`: whole words respelled (PaO2 → PAO2, HbA1c → "hemoglobin A1C").
- `SPELL_OUT`: capitals misaki reads as a word, written with dots so each letter is said
  (COPD → C.O.P.D, no trailing dot: it would merge with commas).
- `MIXED_CASE`: mixed case said in pieces (IgA as "ig A") goes to capitals.
- `CAPS_OMA` (VIPoma → Vipoma), `TWO_IN_WORD` (a 2 between letters was "to"), `LETTER_A`
  (a lone A before a word was "uh").
- `UNITS`, `IONS`, `SYMBOLS`, Roman numerals (`ROMAN_CONTEXT`).
- `mnemonic_words`: capital words inside a card's mnemonic phrase ("PLANTS Grow FaST") are read in
  lower case when sayable, since misaki spells capitals out when other words follow.
- Formatting tags inside a word (mnemonics like `<b>B</b>ad`) are removed without a space; between a
  digit and a letter they become a space.

Order matters: `_drop_repeated_abbreviation` runs before letters are spelled out, so
"(C.O.P.D.)" after "chronic obstructive…" is still recognised.

## Fix a word

1. **Reproduce on made-up text.** Add the case to `CASES` in `tools/speech_check.py` (input card
   text, expected spoken text) and run `python tools/speech_check.py`: it should fail first.
2. **Change the narrowest rule** that fixes it. A word list beats a broad regex: the same letters
   can be an acronym in one deck and a word in another ("ALL", "PAN", "GAS" are in `SPELL_OUT` only
   because they were measured).
3. **Hear what the voice does with it**, not just the text: with the helper's Python
   (`~/CarReview/venv`, which has misaki), `speech_check.py` also checks the phonemes misaki gives for
   the words in its expected-phonemes table: add the word there. A respelling that looks right can
   still be read wrong (a lone capital A is "uh").
4. **Run on real cards, safely:**
   `~/CarReview/venv/Scripts/python tools/pronunciation_check.py --profile "P" --decks "D"` uses a
   temporary copy of the collection, makes no audio, and writes the full lists to
   `local/pronunciation.txt` (git-ignored: it holds words from the cards). For what whole cards
   would say, `tools/speech_preview.py` (also writes to `local/`).
5. **Measure the cost.** Audio is named by a fingerprint of its text, so every card whose spoken text
   changes gets new audio on every user's computer. Count how many cards in the real collection
   change (before and after, on the temp copy), and tell the user, as was done for the mnemonic fix
   (501 of 5,802 cards).

## Rules for this project

- Never commit card content: examples in code, tests and notes are made up ("Medicine",
  "Pharmacology"). Delete `local/` files with card text when done.
- Never touch the real collection: the tools use temp copies (`tools/collection_copy.py`).
- `speech.py` runs inside Anki: standard library only.
- The hand-run GitHub checks include the speech rules (`.github/workflows/checks.yml`); keep
  `speech_check.py` passing locally.
- Then follow the audio-review-release skill: speech.py is add-on code, so it needs a test build.
- Record what was measured in `dev/how-it-works.md` (the Pronunciation note) and the roadmap history.
