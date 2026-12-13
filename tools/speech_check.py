"""Speech rules check: made-up card text in, what the voice is given out.

    python tools/speech_check.py

Standard library only. With the helper's Python (which has misaki) it also checks how the voice
pronounces each result: no word of an acronym said as pieces, no "2" read as "to".
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "addon"))
from car_review.speech import speakable, to_speech  # noqa: E402

# (card text, what the voice should be given)
CASES = [
    ("Smoking causes COPD", "Smoking causes C.O.P.D"),
    ("chronic obstructive pulmonary disease (COPD) and asthma", "chronic obstructive pulmonary disease and asthma"),
    ("Give aspirin after an MI, then a statin", "Give aspirin after an M.I, then a statin"),
    ("Raised ALT and ALP; check the BUN", "Raised A.L.T and A.L.P. check the B.U.N"),
    ("B-ALL in children", "B-A.L.L in children"),
    ("IgA nephropathy; IgM first, then IgG", "IGA nephropathy. IGM first, then IGG"),
    ("IgM-mediated", "IGM-mediated"),
    ("Low PaO2 and SaO2 on a high FiO2", "Low PAO2 and SAO2 on a high FIO2"),
    ("VIPoma causes watery diarrhea", "Vipoma causes watery diarrhea"),
    ("Metformin for T2DM", "Metformin for T 2 DM"),
    ("Loss of free H2O", "Loss of free water"),
    ("HbA1c above 6.5", "hemoglobin A1C above 6.5"),
    ("CHA2DS2-VASc score", "CHA 2 DS2-VASc score"),
    ("alpha2delta ligand", "alpha 2 delta ligand"),
    ("MEN1 and MEN 2A", "M.E.N 1 and M.E.N 2A"),
    ("CD4 count below 200/mm3", "CD4 count below 200 per cubic millimeter"),
    ("CD4 below 200 cells/mm3", "CD4 below 200 cells per cubic millimeter"),
    ("Serum osmolality 290 mOsm/kg", "Serum osmolality 290 milliosmoles per kilogram"),
    ("Take it PO daily", "Take it P.O daily"),
    ("Night blindness from vitamin A deficiency", "Night blindness from vitamin A. deficiency"),
    ("Cannon A waves", "Cannon A. waves"),
    ("<b>B</b>ad <u>A</u>utonomic <i>signs</i>", "Bad Autonomic signs"),
    ("Exuda<b>T</b>es and contra<u>lateral</u>", "Exudates and contralateral"),
    ("below 50,000/mm<sup>3</sup><b>should</b> bleed", "below 50,000 per cubic millimeter should bleed"),
    ("A patient with hepatitis A", "A patient with hepatitis A"),
    # Unchanged: acronyms the voice already says right, and words that only look like acronyms.
    ("CT shows a mass; NSAIDs and GERD", "CT shows a mass. NSAIDs and GERD"),
    ("Not ALL of them: The MEN syndromes", "Not A.L.L of them: The MEN syndromes"),
    ("McCune-Albright syndrome", "McCune-Albright syndrome"),
    ("COPD is common", "C.O.P.D is common"),
    ("CO2 retention", "C O 2 retention"),
    ("Vitamin B12 and B1", "Vitamin B12 and B1"),
]


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    failed = 0
    for text, want in CASES:
        got = speakable(text)
        ok = got == want
        failed += not ok
        print(("PASS" if ok else "FAIL"), f"{text!r} -> {got!r}" + ("" if ok else f" (want {want!r})"))

    # A cloze answer goes through the same rules.
    spoken = to_speech("{{c1::COPD}} is caused by smoking", 1)
    ok = spoken.answer_text() == "C.O.P.D."
    failed += not ok
    print("PASS" if ok else "FAIL", f"cloze answer -> {spoken.answer_text()!r}")

    # A hint with no words ("{{c1::x::?}}", seen in a real deck) is a plain blank, not a crash.
    try:
        got = to_speech("Smoking causes {{c1::COPD::?}}", 1).question_text()
    except Exception as err:  # noqa: BLE001
        got = f"error: {err!r}"
    ok = got == "Smoking causes [blank]"
    print("PASS" if ok else "FAIL", f"empty hint -> {got!r}")

    # A mnemonic's capital words are said as words ("C A S T S" was heard); letters that can't be
    # said, three-letter acronyms and acronym plurals stay spelled out.
    for card, cloze, want in [
        ('Signs may be remembered with the mnemonic "<b><u>PLANTS</u></b> <u><b>G</b></u>row <b>FaST</b>": x {{c1::y}}',
         1, "Signs may be remembered with the mnemonic \"plants Grow fast\": x [blank]"),
        ("Signs may be remembered with the mnemonic {{c1::<b>PLANTS</b> <b>CAN</b> Grow}}", 1, "plants can Grow."),
        ('The mnemonic "LMNOP HIV NSAIDs DREAMS" {{c1::x}}', 1, 'The mnemonic "LMNOP HIV NSAIDs dreams" [blank]'),
        ("PLANTS and DREAMS {{c1::x}}", 1, "PLANTS and DREAMS [blank]"),  # no mnemonic: unchanged
    ]:
        sp = to_speech(card, cloze)
        got = sp.answer_text() if want.endswith(".") and "[blank]" not in want else sp.question_text()
        ok = got == want
        failed += not ok
        print("PASS" if ok else "FAIL", f"mnemonic -> {got!r}" + ("" if ok else f" (want {want!r})"))

    try:
        from misaki import en, espeak
    except ImportError:
        print("(misaki isn't in this Python: pronunciation not checked)")
    else:
        g2p = en.G2P(trf=False, british=False, fallback=espeak.EspeakFallback(british=False), unk="")
        expected = {"C.O.P.D": "sˌiˌOpˌidˈi", "IGA": "ˌIʤˌiˈA", "H 2 O 2": "ˈAʧ tˈu ˈO tˈu", "an M.I, then": "ɐn ˌɛmˈI, ðˈɛn",
                    "T 2 DM": "tˈi tˈu dˌiˈɛm", "Vipoma": "vɪpˈOmə", "SAO2": "ˌɛsˌAˈO tˈu", "PAO2": "pˌiˌAˈO tˈu",
                    "hemoglobin A1C": "hˈiməɡlˌObən ˈA wˈʌn sˈi",
                    "vitamin A. deficiency": "vˈITəmən ˈA dəfˈɪʃənsi",
                    "plants Grow fast": "plˈænts ɡɹˈO fˈæst"}
        for text, phonemes in expected.items():
            got = g2p(text)[0].strip()
            ok = got == phonemes
            failed += not ok
            print("PASS" if ok else "FAIL", f"voice says {text!r} as {got}" + ("" if ok else f" (want {phonemes})"))

    print("\nAll passed" if not failed else f"\n{failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
