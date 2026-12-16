"""Read numbers from spoken words: English, Hinglish (English letters) and Devanagari.

This is only used to CHECK the AI's quantity against the words that were heard.
A number it does not know gives "unverified" (a person must look). It never guesses.
"""
import re
from typing import Literal

_DEV_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

_ENGLISH = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
    "seventy": 70, "eighty": 80, "ninety": 90,
}

_HINDI: dict[str, int] = {}


def _h(n: int, words: str) -> None:
    for w in words.split():
        _HINDI[w] = n


# Covers 1-20, round tens, 25, 50, 75, 100. Anything else comes back "unverified".
_h(1, "ek एक")
_h(2, "do doh दो")
_h(3, "teen tin तीन")
_h(4, "char chaar chār चार")
_h(5, "panch paanch paach panj पांच पाच")
_h(6, "chhe chhah chhe che छह छः छे")
_h(7, "saat सात")
_h(8, "aath आठ")
_h(9, "nau नौ")
_h(10, "das dus दस")
_h(11, "gyarah gyaarah ग्यारह")
_h(12, "barah baarah बारह")
_h(13, "terah तेरह")
_h(14, "chaudah चौदह")
_h(15, "pandrah pandra पंद्रह पन्द्रह")
_h(16, "solah सोलह")
_h(17, "satrah सत्रह")
_h(18, "atharah अठारह अट्ठारह")
_h(19, "unnis unnees उन्नीस")
_h(20, "bees bis बीस")
_h(25, "pachchis pachis pachees पच्चीस")
_h(30, "tees tis तीस")
_h(40, "chalis chaalis चालीस")
_h(50, "pachas pachaas पचास")
_h(60, "saath sath साठ")
_h(70, "sattar सत्तर")
_h(75, "pachhattar पचहत्तर")
_h(80, "assi अस्सी")
_h(90, "nabbe नब्बे")
_h(100, "sau सौ")


def _tokens(text: str) -> list[str]:
    t = text.lower().translate(_DEV_DIGITS).replace("\u0901", "\u0902").replace(",", "")
    return re.findall(r"\d+|[a-z]+|[\u0900-\u097f]+", t)


def parse_number(text: str | None) -> int | None:
    """'बीस' -> 20, 'twenty five' -> 25, '20' -> 20. Unknown or unclear -> None."""
    if not text:
        return None
    tokens = _tokens(text)
    digits = [int(t) for t in tokens if t.isdigit()]
    if digits:
        return digits[0] if len(digits) == 1 else None
    hindi = [_HINDI[t] for t in tokens if t in _HINDI]
    english = [t for t in tokens if t in _ENGLISH or t == "hundred"]
    if hindi and english:
        return None
    if hindi:
        return hindi[0] if len(hindi) == 1 else None
    if english:
        total = 0
        for t in english:
            total = (total or 1) * 100 if t == "hundred" else total + _ENGLISH[t]
        return total
    return None


def verify_quantity(quantity: int, quantity_text: str | None) -> Literal["verified", "mismatch", "unverified"]:
    """Does the AI's number match the number words that were actually heard?"""
    parsed = parse_number(quantity_text)
    if parsed is None:
        return "unverified"
    return "verified" if parsed == quantity else "mismatch"
