"""Turn a cloze card into what Audio Review says out loud.

Pure Python with no Anki imports, so it can be tested and previewed outside Anki.

    spoken = to_speech(text_field_html, cloze_number, fields)
    spoken.question  -> list of Segment: plain text to say, or a blank (with an optional hint)
    spoken.answers   -> one string per blank, in order
    spoken.answer_text() -> all of this card's answers as one sentence, revealed together
    spoken.skip      -> reason the card doesn't work as audio, or None

Cloze numbers work like Anki: c1 and c2 are separate cards, and on each card only its own
number is hidden (the others are read as normal text). Several blanks with the same number
are hidden together and revealed together, as Anki does. Cards set to AnKing's "one by one"
reveal are skipped.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field

MAX_QUESTION_WORDS = 60


@dataclass
class Segment:
    text: str = ""
    blank: bool = False
    hint: str | None = None


@dataclass
class Spoken:
    question: list[Segment] = field(default_factory=list)
    answers: list[str] = field(default_factory=list)
    skip: str | None = None
    # Which conversions fired, for the preview report.
    changes: set[str] = field(default_factory=set)

    def question_text(self) -> str:
        """The question as one readable line, with blanks shown as [blank] or [which drug?]."""
        out = []
        for seg in self.question:
            out.append(f"[{hint_phrase(seg.hint) if seg.hint else 'blank'}]" if seg.blank else seg.text)
        return " ".join(s for s in out if s).strip()

    def spoken_question(self) -> str:
        """The question exactly as the voice reads it: blanks as "blank" or as the hint question."""
        parts = [(hint_phrase(s.hint) if s.hint else "blank") if s.blank else s.text for s in self.question]
        text = " ".join(p for p in parts if p).strip()
        return text if text.endswith(("?", ".", "!")) else text + "."

    def answer_text(self) -> str:
        """All answers as one sentence: 'Gallstones and alcohol', 'A, B, and C'."""
        items = [a.rstrip(" .") for a in self.answers if a.strip()]
        if len(items) <= 1:
            text = items[0] if items else ""
        elif len(items) == 2:
            text = f"{items[0]}, and {items[1]}"
        else:
            text = ", ".join(items[:-1]) + f", and {items[-1]}"
        return text + "." if text else ""


def hint_phrase(hint: str) -> str:
    """How a cloze hint is said in place of the blank: 'drug' -> 'which drug?', '2' -> 'name two'."""
    h = hint.strip().rstrip("?.").strip()
    if not h:  # a hint of just "?" or "." says nothing: read it as a plain blank
        return "blank"
    if re.fullmatch(r"\d+", h):
        n = int(h)
        return f"name {NUMBER_WORDS[n] if n < len(NUMBER_WORDS) else h}"
    if re.match(r"(?i)(which|what|how|who|where|when|why|name|list)\b", h) or re.match(r"\d+(st|nd|rd|th)\b", h):
        return h + "?"
    if not h[:2].isupper():  # keep acronyms like "MOA" as they are
        h = h[0].lower() + h[1:]
    return f"which {h}?"


# --- Skipping -----------------------------------------------------------------------

VISUAL_WORDS = re.compile(
    r"\b(shown|pictured|picture|image|labeled|labelled|this structure|the structure indicated|"
    r"identify the|arrow points?|indicated by)\b",
    re.I,
)


def skip_reason(front_html: str, answers_html: list[str], fields: dict[str, str] | None = None) -> str | None:
    # AnKing note types reveal these blanks one at a time; too fiddly to do by ear.
    if fields and _strip_tags(fields.get("One by one", "")).strip():
        return "one-by-one card"
    if re.search(r"<img\b", front_html, re.I):
        return "image on front"
    if re.search(r"<table\b", front_html, re.I):
        return "table on front"
    if "[sound:" in front_html:
        return "audio on front"
    if any(re.search(r"<img\b", a, re.I) for a in answers_html):
        return "answer is an image"
    if VISUAL_WORDS.search(_strip_tags(front_html)):
        return "refers to a picture"
    return None


# --- Cloze parsing ------------------------------------------------------------------

CLOZE = re.compile(r"\{\{c(\d+)::((?:(?!\}\}).)*?)(?:::((?:(?!\}\}).)*?))?\}\}", re.S)
BLANK_MARK = "\u0001{}\u0001"  # survives the text clean-up untouched
BLANK_SPLIT = re.compile("\u0001(\\d+)\u0001")
# A cloze with the letters joined to it on either side: "{{c1::hypo}}kalemia", "{{c1::B}}reathing".
CLOZE_IN_WORD = re.compile(r"([A-Za-z]*)" + CLOZE.pattern + r"([A-Za-z]*)", re.S)


def to_speech(front_html: str, cloze_number: int, fields: dict[str, str] | None = None) -> Spoken:
    spoken = Spoken()
    answers_html: list[str] = []
    hints: list[str | None] = []

    def replace(m: re.Match) -> str:
        before, number, content, hint, after = m.groups()
        if int(number) != cloze_number:
            return before + content + after  # other clozes are read as normal text
        hints.append(hint or None)
        mark = f" {BLANK_MARK.format(len(answers_html))} "
        part = _strip_tags(content).strip()
        # (One joined letter isn't a word part: "q{{c1::annually}}" is "every year".)
        if len(before + after) >= 2 and re.fullmatch(r"[A-Za-z]+", part):
            # Part of a word is hidden: the question stays as it is ("blank kalemia"), and the
            # answer says the whole word ("hypokalemia", not "hypo").
            answers_html.append(before + part + after)
            spoken.changes.add("word part")
        else:
            answers_html.append(content)
        return before + mark + after

    with_marks = CLOZE_IN_WORD.sub(replace, front_html)
    if not answers_html:
        spoken.skip = "no blank for this card"
        return spoken
    spoken.skip = skip_reason(front_html, answers_html, fields)

    as_words = mnemonic_words(front_html)
    text = speakable(with_marks, spoken.changes, as_words)
    for i, piece in enumerate(BLANK_SPLIT.split(text)):
        if i % 2 == 0:
            piece = piece.lstrip(" ,.;").rstrip(" ,;")
            if piece:
                spoken.question.append(Segment(text=piece))
        else:
            hint = hints[int(piece)]
            spoken.question.append(
                Segment(blank=True, hint=speakable(hint, spoken.changes, as_words) if hint else None)
            )
    spoken.answers = [speakable(a, spoken.changes, as_words) for a in answers_html]

    words = len(spoken.question_text().split())
    if spoken.skip is None and words > MAX_QUESTION_WORDS:
        spoken.skip = f"question too long ({words} words)"
    return spoken


# --- HTML to speakable text ---------------------------------------------------------

IONS = {
    "Na+": "sodium", "K+": "potassium", "Cl-": "chloride", "Ca2+": "calcium", "Mg2+": "magnesium",
    "HCO3-": "bicarbonate", "H+": "hydrogen ion", "Fe2+": "ferrous iron", "Fe3+": "ferric iron",
    "Zn2+": "zinc", "Cu2+": "copper", "NH4+": "ammonium", "PO43-": "phosphate", "Li+": "lithium",
}

# Whole-word replacements. Keys are matched case-sensitively unless marked otherwise.
WORDS = {
    "Tx": "treatment", "Dx": "diagnosis", "Sx": "symptoms", "Hx": "history", "Fx": "fracture",
    "DDx": "differential diagnosis", "Rx": "prescription", "pt": "patient", "pts": "patients",
    "yo": "year old", "y/o": "year old", "w/": "with", "w/o": "without", "b/c": "because",
    "s/p": "status post", "h/o": "history of", "c/o": "complaining of", "vs": "versus",
    "vs.": "versus", "e.g.": "for example", "e.g.,": "for example,", "i.e.": "that is",
    "i.e.,": "that is,", "approx.": "approximately", "AKA": "also known as", "aka": "also known as",
    "MCC": "most common cause", "DOC": "drug of choice", "MOA": "mechanism of action",
    # In capitals the voice says the letters; "P A O 2" made it say "P uh O two".
    "FiO2": "FIO2", "PaO2": "PAO2", "PaCO2": "PACO2", "SpO2": "SPO2",
    "CO2": "C O 2", "O2": "oxygen", "H2O": "water", "HbA1c": "hemoglobin A1C",
}

UNITS = [
    (r"mg/dL", "milligrams per deciliter"), (r"g/dL", "grams per deciliter"),
    (r"mEq/L", "milliequivalents per liter"), (r"mmol/L", "millimoles per liter"),
    (r"mm ?Hg", "millimeters of mercury"), (r"cm ?H2O", "centimeters of water"),
    (r"mcg|µg|μg", "micrograms"), (r"mg/kg", "milligrams per kilogram"), (r"mL/min", "milliliters per minute"),
    (r"U/L", "units per liter"), (r"IU", "international units"), (r"bpm", "beats per minute"),
    (r"/min", "per minute"), (r"kg", "kilograms"), (r"mg", "milligrams"), (r"mL", "milliliters"),
]

ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9,
         "X": 10, "XI": 11, "XII": 12, "XIII": 13}
NUMBER_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
                "ten", "eleven", "twelve", "thirteen"]
ROMAN_CONTEXT = re.compile(
    r"\b((?i:type|types|class|factor|factors|phase|stage|grade|complex|collagen|Mobitz|zone|lamina|"
    r"cranial nerve|Le Fort|degree)|CN)\s+((?:XIII|XII|XI|X|IX|VIII|VII|VI|V|IV|III|II|I)"
    r"(?:\s*(?:,|and|or|-|–|/)\s*(?:XIII|XII|XI|X|IX|VIII|VII|VI|V|IV|III|II|I))*)\b"
)

SYMBOLS = [
    ("+/-", " with or without "), ("±", " with or without "), ("↑↑", " greatly increased "),
    ("↓↓", " greatly decreased "), ("↑", " increased "), ("↓", " decreased "),
    ("→", " leads to "), ("⟶", " leads to "), ("⇒", " leads to "), ("←", " from "),
    ("≥", " greater than or equal to "), ("≤", " less than or equal to "),
    ("≈", " about "), ("~", " about "), ("&", " and "), ("%", " percent"), ("°C", " degrees Celsius"),
    ("°F", " degrees Fahrenheit"), ("°", " degrees"), ("×", " times "), ("−", "-"), ("–", "-"), ("—", ", "),
    ("α", "alpha"), ("β", "beta"), ("γ", "gamma"), ("δ", "delta"), ("κ", "kappa"), ("λ", "lambda"),
    ("μ", "mu"), ("µ", "mu"),
]


# The voice's pronunciation rules (misaki) read some acronyms as words, or split mixed-case ones
# into pieces. Found with tools/pronunciation_check.py on real cards; each fix below was
# checked against misaki's output. Dots make it say the letters: "C.O.P.D" not "copt".
SPELL_OUT = re.compile(r"\b(COPD|MI|ALT|ALP|AMS|BUN|ALL|PAN|GAS|CO|ADP|MAO|LAD|ABO|TEE|ADA|PAS|ROM|LAP|AL|PO)\b"
                       r"|\b(MEN)(?=\s*\d)")  # MEN 1, MEN2A; "MEN" alone may be the word
# "IgA" was "ig A", "PaO2" "pa O two": in capitals the letters are said one by one.
MIXED_CASE = re.compile(r"\b(?:Ig[ADEGM]|(?:Pa|Sa|Sp|Fi|Pv|Sv)C?O2)\b")
# "VIPoma" was "V I poma".
CAPS_OMA = re.compile(r"\b([A-Z])([A-Z]+)(omas?)\b")
# A 2 between letters was read as "to": "H2O" was "H to O", "T2DM" "T to DM".
TWO_IN_WORD = re.compile(r"(?<=[A-Za-z])2(?=[A-Za-z])")
# A capital A mid-sentence before a word was read as the article: "vitamin uh deficiency".
LETTER_A = re.compile(r"(?<=[A-Za-z0-9] )A(?= [a-z])")


def _say_letters(t: str, changes: set[str]) -> str:
    new = TWO_IN_WORD.sub(" 2 ", t)
    new = SPELL_OUT.sub(lambda m: ".".join(m.group(1)) if m.group(1) else ".".join(m.group(2)) + " ", new)
    new = MIXED_CASE.sub(lambda m: m.group(0).upper(), new)
    new = CAPS_OMA.sub(lambda m: m.group(1) + m.group(2).lower() + m.group(3), new)
    new = LETTER_A.sub("A.", new)
    if new != t:
        changes.add("acronyms")
    return new


# A mnemonic's words are written in capitals to show their letters ("PLANTS Grow FaST"), and the
# voice spells capitals out when other words follow: "P L A N T S". Words in a mnemonic that can be
# said are read as words; letters that can't ("HGPRT", "LMNOP") are still spelled out.
MNEMONIC_PHRASE = re.compile(
    r"(?i)\bmnemonics?\b[^\"“{]{0,20}(?:[\"“]([^\"”]{2,80})[\"”]|\{\{c\d+::((?:(?!\}\}|::).){2,80}))")
ONSETS = {"bl", "br", "ch", "cl", "cr", "dr", "fl", "fr", "gl", "gr", "kn", "ph", "pl", "pr", "qu", "sc",
          "sh", "sk", "sl", "sm", "sn", "sp", "st", "sw", "th", "tr", "tw", "wh", "wr"}
CLUSTERS = {"str", "spr", "scr", "spl", "thr", "chr", "shr", "sch", "phr", "ngs", "nts", "rst", "lts",
            "rts", "mps", "nds", "rds", "lds", "sts", "cts", "pts", "nch", "tch", "rch", "lch", "ght",
            "rth", "nth", "rks", "lks", "nks", "mbs", "rms", "lms", "rns", "rps", "lps", "rbs", "rgs"}

# Three capitals are mostly an acronym; these small words are the exceptions the voice spells out.
SMALL_WORDS = {"and", "are", "but", "can", "for", "get", "got", "had", "has", "her", "him", "his", "how",
               "its", "not", "our", "the", "was", "you"}


def _sayable(w: str) -> bool:
    """Whether letters can be said as a word: a vowel, and consonants that English puts together."""
    lw = w.lower()
    lead = re.match(r"[^aeiouy]*", lw).group(0)
    return (bool(re.search(r"[aeiouy]", lw))
            and bool(re.search(r"[^aeiouy]", lw))
            and (len(lead) <= 1 or lead in ONSETS or lead in CLUSTERS)
            and all(run in CLUSTERS for run in re.findall(r"[^aeiouy]{3,}", lw))
            and not re.search(r"(.)\1\1", lw))


def mnemonic_words(front_html: str) -> set[str]:
    """Capital words in the card's mnemonic phrases that should be said as words."""
    if "nemonic" not in front_html:
        return set()
    inline = r"(?:</?(?:b|i|u|em|strong|span|font|mark|s|strike)\b[^>]*>)+"
    plain = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(rf"(?i){inline}", "", front_html)))
    found = set()
    for m in MNEMONIC_PHRASE.finditer(plain):
        for w in re.findall(r"(?<![\w'])[A-Za-z]{3,}(?![\w])", m.group(1) or m.group(2)):
            short = len(w) == 3 and w.isupper()  # mostly acronyms (HIV), apart from a few small words
            plural = w[-1] == "s" and w[:-1].isupper()  # an acronym's plural ("NSAIDs")
            if (not plural and sum(c.isupper() for c in w) >= 2 and not SPELL_OUT.fullmatch(w) and w not in WORDS
                    and not MIXED_CASE.fullmatch(w)
                    and (w.lower() in SMALL_WORDS if short else _sayable(w))):
                found.add(w)
    return found


def _strip_tags(h: str) -> str:
    return re.sub(r"<[^>]+>", " ", h)


def _roman_to_words(m: re.Match, changes: set[str]) -> str:
    changes.add("roman numerals")
    word = "cranial nerve" if m.group(1) == "CN" else m.group(1)
    numerals = re.split(r"(\s*(?:,|and|or|-|–|/)\s*)", m.group(2))
    spoken = []
    for part in numerals:
        p = part.strip()
        if p in ROMAN:
            spoken.append(NUMBER_WORDS[ROMAN[p]])
        elif p in ("-", "–"):
            spoken.append(" to ")
        elif p == "/":
            spoken.append(" or ")
        else:
            spoken.append(part)
    return f"{word} {''.join(spoken)}"


def _drop_repeated_abbreviation(text: str, changes: set[str]) -> str:
    """'creatine kinase (CK)' -> 'creatine kinase' when the letters match the words before."""

    def check(m: re.Match) -> str:
        abbr = m.group(2)
        words = re.findall(r"[A-Za-z][A-Za-z-]*", m.group(1))[-(len(abbr) + 3):]
        initials = "".join(w[0].upper() for w in words)
        letters = [c for c in abbr.upper() if c.isalpha()]
        it = iter(initials)
        if letters and all(c in it for c in letters) and letters[-1] == initials[-1:]:
            changes.add("repeated abbreviation")
            return m.group(1)
        return m.group(0)

    return re.sub(r"((?:\b[\w-]+\s+){0,8}[\w-]+)\s*\(([A-Za-z0-9]{2,7})\)", check, text)


def speakable(h: str, changes: set[str] | None = None, as_words: set[str] | None = None) -> str:
    changes = changes if changes is not None else set()
    as_words = as_words or set()
    t = h
    # Superscripts/subscripts become plain characters so ions and formulas can be matched.
    t = re.sub(r"<sup>\s*(.*?)\s*</sup>", lambda m: _sup(m.group(1), changes), t, flags=re.S | re.I)
    t = re.sub(r"<sub>\s*(.*?)\s*</sub>", r"\1", t, flags=re.S | re.I)
    # Line breaks and block ends become sentence pauses.
    t = re.sub(r"(?i)<br\s*/?>|</?div[^>]*>|</?p[^>]*>|</li>|<li[^>]*>", " ; ", t)
    # Formatting inside a word stays inside it: a mnemonic's "<b>B</b>ad" is "Bad", not "B ad".
    # Between a number and a word it's still a space: "50,000/mm3</b>should".
    inline = r"(?:</?(?:b|i|u|em|strong|span|font|mark|s|strike)\b[^>]*>)+"
    # A mnemonic's capital in the middle of a word ("Exuda<b>T</b>es") made the voice split it.
    t = re.sub(rf"(?<=[a-z])({inline})([A-Z])({inline})(?=[a-z])",
               lambda m: m.group(1) + m.group(2).lower() + m.group(3), t)
    t = re.sub(rf"(?i)(?<=\d){inline}(?=[A-Za-z])", " ", t)
    t = re.sub(rf"(?i){inline}", "", t)
    t = _strip_tags(t)
    t = html.unescape(t).replace("\xa0", " ")

    for ion, name in IONS.items():
        if re.search(rf"(?<![A-Za-z0-9]){re.escape(ion)}(?![A-Za-z0-9])", t):
            changes.add("ions")
            t = re.sub(rf"(?<![A-Za-z0-9]){re.escape(ion)}(?![A-Za-z0-9])", name, t)
    # "mm3" was "m three"; after a slash it's "per cubic millimeter".
    if re.search(r"(?<![A-Za-z])mm3\b|\bmOsm\b", t):
        changes.add("units")
        t = re.sub(r"\s*/\s*mm3\b", " per cubic millimeter", t)
        t = re.sub(r"(?<![A-Za-z])mm3\b", " cubic millimeters", t)
        t = re.sub(r"\bmOsm\s*/\s*kg\b", "milliosmoles per kilogram", t)
        t = re.sub(r"\bmOsm\s*/\s*L\b", "milliosmoles per liter", t)
        t = re.sub(r"\bmOsm\b", "milliosmoles", t)
    for unit, name in UNITS:
        pattern = rf"(?<=\d)\s*(?:{unit})\b|(?<![A-Za-z/])(?:{unit})\b"
        if re.search(pattern, t):
            changes.add("units")
            t = re.sub(pattern, f" {name}", t)
    if re.search(r"\d\s*[-–]\s*\d", t):
        changes.add("ranges")
        t = re.sub(r"(\d)\s*[-–]\s*(\d)", r"\1 to \2", t)
    t = ROMAN_CONTEXT.sub(lambda m: _roman_to_words(m, changes), t)
    for sym, words in SYMBOLS:
        if sym in t:
            changes.add("symbols")
            t = t.replace(sym, words)
    # Tags are already gone, so any remaining < or > is a comparison.
    if "<" in t or ">" in t:
        changes.add("symbols")
        t = t.replace(">", " greater than ").replace("<", " less than ")
    # A dash starting a line is a list bullet, not a word.
    t = re.sub(r"(^|;)\s*[-•*]\s+", r"\1 ", t)

    def word(m: re.Match) -> str:
        w = m.group(0)
        if w in WORDS:
            changes.add("abbreviations")
            return WORDS[w]
        if w.endswith(".") and w[:-1] in WORDS:  # "Tx." at the end of a sentence
            changes.add("abbreviations")
            return WORDS[w[:-1]] + "."
        if w.rstrip(".") in as_words:
            changes.add("mnemonic words")
            return w.lower()
        return w

    t = re.sub(r"(?<![\w/])[A-Za-z][\w./]*(?![\w])", word, t)
    # A slash between two words reads as "or"; leftover slashes elsewhere as "per".
    t = re.sub(r"(?<=[A-Za-z])\s*/\s*(?=[A-Za-z])", " or ", t)
    t = t.replace("/", " per ")

    t = _drop_repeated_abbreviation(t, changes)
    t = _say_letters(t, changes)
    # Parentheses become short pauses.
    t = re.sub(r"\s*\(\s*", ", ", t)
    t = re.sub(r"\s*\)\s*", ", ", t)
    # Tidy punctuation and spacing.
    t = re.sub(r"\s*;\s*(;\s*)*", ". ", t)
    t = re.sub(r"\s+([,.?!:])", r"\1", t)
    t = re.sub(r"([,.?!:])(?:\s*[,.])+", r"\1", t)
    t = re.sub(r",\s*([?.!:])", r"\1", t)
    t = re.sub(r"\s{2,}", " ", t)
    return t.strip(" ,.;")


def _sup(content: str, changes: set[str]) -> str:
    c = _strip_tags(content).strip()
    if re.fullmatch(r"\d*[+-−]", c):
        return c.replace("−", "-")  # ion charge, e.g. Ca<sup>2+</sup> -> Ca2+
    if c in ("st", "nd", "rd", "th"):
        return c  # 1<sup>st</sup> -> 1st
    changes.add("superscripts")
    return f" to the {c}" if c.isdigit() else f" {c}"
