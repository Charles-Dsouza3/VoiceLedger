"""Match what was said to real catalogue products / customers, and turn deadline words into dates.

All of this is plain code (no AI). Rules:
  score >= 90 and nothing else close  -> matched (auto-fill)
  score 70-89, or two products fit    -> ambiguous (a person picks from the top 3)
  score < 70                          -> unknown
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from rapidfuzz import fuzz

from .numbers import parse_number

def today_ist() -> date:
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


AUTO_SCORE = 90
ASK_SCORE = 70
CLOSE_GAP = 5
_STOP = {"ka", "ki", "ke", "ko", "ek", "the", "of", "and", "wale", "wala", "wali",
         "box", "pack", "pkt", "packet", "bag", "bori", "pcs", "pc"}


def phonetic(text: str | None) -> str:
    """Rough spelling-insensitive form: saboon/sabun, cheeni/chini, aata/atta -> same."""
    t = unicodedata.normalize("NFKC", text or "").lower()
    t = re.sub(r"[^\w\s]", " ", t).replace("_", " ")
    t = t.replace("ph", "f").replace("w", "v")
    t = re.sub(r"aa+", "a", t)
    t = re.sub(r"ee+|ii+", "i", t)
    t = re.sub(r"oo+", "u", t)
    t = re.sub(r"(?<![cs])h", "", t)      # bohri -> bori, but keep ch / sh
    t = re.sub(r"([a-z])\1+", r"\1", t)   # atta -> ata
    return re.sub(r"\s+", " ", t).strip()


def _tokens(text: str) -> set[str]:
    return {w for w in phonetic(text).split()
            if len(w) >= 3 and w not in _STOP and not any(c.isdigit() for c in w)}


@dataclass
class Match:
    status: str                      # "matched" | "ambiguous" | "unknown"
    item: object | None = None       # the Product / Customer when matched (or best guess)
    score: float = 0.0
    candidates: list[tuple[object, float]] = field(default_factory=list)


def _bare(name: str | None) -> str:
    """'Detergent Powder 1kg' / 'Bathing Soap (pack of 4)' -> the part a customer would actually say."""
    n = re.sub(r"\([^)]*\)", " ", name or "")
    n = re.sub(r"\b\d+(?:\.\d+)?\s*(?:kg|g|l|ml|w|pages|sheets|pcs)\b", " ", n, flags=re.I)
    return phonetic(n)


class Index:
    """Searchable list of products or customers (anything with .name and .aliases)."""

    def __init__(self, things):
        self.entries = []
        for t in things:
            strings = {phonetic(t.name), _bare(t.name)} | {phonetic(a) for a in (t.aliases or [])}
            strings.discard("")
            tokens = set()
            for s in strings:
                tokens |= _tokens(s)
            self.entries.append((t, sorted(strings), tokens))

    def match(self, queries: list[str | None], one_word_ambiguity: bool = False) -> Match:
        qs = []
        for q in queries:
            n = phonetic(q)
            if n and n not in qs:
                qs.append(n)
        if not qs or not self.entries:
            return Match("unknown")

        # Strict whole-string scores only. Forgiving scorers ignore extra words, which would
        # let "chocolate biscuit" slip through as "glucose biscuit".
        def score(q: str, s: str) -> float:
            return max(fuzz.ratio(q, s), fuzz.token_sort_ratio(q, s))

        scored = [(max(score(q, s) for q in qs for s in strings), t) for t, strings, _ in self.entries]

        owners: list = []
        if one_word_ambiguity:  # a lone word like "oil", "rice", "sabun", "paper"
            for q in qs:
                if len(q.split()) == 1 and len(_tokens(q)) == 1:
                    found = [t for t, _, toks in self.entries if q in toks]
                    if len(found) == 1:      # only one product uses this word: treat as a clear hit
                        scored = [(max(s, AUTO_SCORE) if t is found[0] else s, t) for s, t in scored]
                    elif len(found) >= 2:
                        owners = found
        scored.sort(key=lambda x: -x[0])
        best_score, best = scored[0]
        if owners:
            by_score = {id(t): s for s, t in scored}
            cands = sorted(((t, by_score[id(t)]) for t in owners), key=lambda x: -x[1])[:3]
            return Match("ambiguous", cands[0][0], min(cands[0][1], AUTO_SCORE - 5), cands)

        close = len(scored) > 1 and scored[1][0] >= ASK_SCORE and best_score - scored[1][0] <= CLOSE_GAP
        cands = [(t, s) for s, t in scored[:3] if s >= 50]
        if best_score >= AUTO_SCORE and not close:
            return Match("matched", best, best_score, cands)
        if best_score >= ASK_SCORE or close:
            return Match("ambiguous", best, best_score, cands)
        return Match("unknown", best, best_score, cands)


# ------------------------------------------------------------------ deadlines

_WEEKDAYS = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
             "friday": 4, "saturday": 5, "sunday": 6}
_PARTS = ("morning", "afternoon", "evening", "night", "noon")


@dataclass
class Deadline:
    date: date | None
    understood: bool
    ambiguous: bool = False
    part_of_day: str | None = None


def resolve_deadline(text: str | None, today: date) -> Deadline:
    """'Friday' / 'tomorrow evening' / 'in 3 days' -> a real date. Code does the date maths."""
    if not text or not text.strip():
        return Deadline(None, understood=False)
    t = re.sub(r"[^\w\s]", " ", text.lower())
    words = t.split()
    part = next((p for p in _PARTS if p in words), None)

    def done(d: date, ambiguous: bool = False) -> Deadline:
        return Deadline(d, True, ambiguous, part)

    if "day after tomorrow" in t or "overmorrow" in words:
        return done(today + timedelta(days=2))
    if "tomorrow" in words:
        return done(today + timedelta(days=1))
    if "today" in words or "tonight" in words:
        return done(today)
    m = re.search(r"\bin (\w+) days?\b", t)
    if m:
        n = parse_number(m.group(1))
        if n is not None:
            return done(today + timedelta(days=n))
    for w in words:
        if w in _WEEKDAYS:
            delta = (_WEEKDAYS[w] - today.weekday()) % 7
            ambiguous = "next" in words
            if delta == 0:
                delta, ambiguous = 7, True    # said today's weekday: assume next week, ask
            return done(today + timedelta(days=delta), ambiguous)
    if "next" in words and "week" in words:
        return done(today + timedelta(days=7), True)
    try:  # last resort for things like "15 December"
        import dateparser

        parsed = dateparser.parse(
            text, settings={"PREFER_DATES_FROM": "future",
                            "RELATIVE_BASE": datetime.combine(today, time(12))})
    except Exception:
        parsed = None
    if parsed and parsed.date() >= today:
        return done(parsed.date(), True)  # unusual wording: always ask
    return Deadline(None, understood=False)
