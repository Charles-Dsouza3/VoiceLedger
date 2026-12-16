from datetime import date

import pytest
from sqlalchemy import select

from app.models import Customer, Product
from app.resolve import Index, phonetic, resolve_deadline

WED = date(2026, 12, 2)   # a Wednesday


def test_phonetic_ignores_spelling_variants():
    assert phonetic("saboon") == phonetic("sabun")
    assert phonetic("cheeni") == phonetic("chini")
    assert phonetic("aata") == phonetic("atta")
    assert phonetic("bohri") == phonetic("bori")


@pytest.fixture()
def products(db):
    return Index(db.scalars(select(Product)).all())


def names(match):
    return [p.name for p, _ in match.candidates]


def test_clear_matches(products):
    for q in ("basmati rice", "Basmati Rice", "sugar", "cheeni", "toor dal", "glucose biscuits", "aata"):
        assert products.match([q], one_word_ambiguity=True).status == "matched", q


def test_one_distinctive_word_is_enough(products):
    m = products.match(["paper"], one_word_ambiguity=True)
    assert m.status == "matched" and m.item.sku == "PAPER-A4"


def test_generic_words_are_ambiguous(products):
    for q in ("oil", "chawal", "rice", "sabun", "powder"):
        assert products.match([q], one_word_ambiguity=True).status == "ambiguous", q


def test_garbled_name_asks_instead_of_guessing(products):
    m = products.match(["pasmadi chawal"], one_word_ambiguity=True)
    assert m.status == "ambiguous" and names(m)[0] == "Basmati Rice 5kg"


def test_extra_words_do_not_slip_through(products):
    # a different product that merely shares a word must NOT be auto-matched
    assert products.match(["chocolate biscuit"], one_word_ambiguity=True).status != "matched"
    assert products.match(["xyz widget"], one_word_ambiguity=True).status == "unknown"
    assert products.match([None, ""], one_word_ambiguity=True).status == "unknown"


def test_customers(db):
    customers = Index(db.scalars(select(Customer)).all())
    assert customers.match(["Sharma Store"]).item.name == "Sharma General Store"
    assert customers.match(["Sharma Store"]).status == "matched"
    m = customers.match(["Patel Hol Sel"])
    assert m.status == "ambiguous" and m.candidates[0][0].name == "Patel Wholesale"
    assert customers.match(["Zebra Imports"]).status == "unknown"


@pytest.mark.parametrize("text,expected,ambiguous,part", [
    ("Friday", date(2026, 12, 4), False, None),
    ("by Friday", date(2026, 12, 4), False, None),
    ("tomorrow evening", date(2026, 12, 3), False, "evening"),
    ("day after tomorrow", date(2026, 12, 4), False, None),
    ("today", date(2026, 12, 2), False, None),
    ("in 3 days", date(2026, 12, 5), False, None),
    ("Wednesday", date(2026, 12, 9), True, None),        # same weekday as today: ask
    ("next Monday", date(2026, 12, 7), True, None),
    ("next week", date(2026, 12, 9), True, None),
    ("15 December", date(2026, 12, 15), True, None),     # unusual wording: always ask
])
def test_deadlines(text, expected, ambiguous, part):
    d = resolve_deadline(text, WED)
    assert d.understood and d.date == expected and d.ambiguous == ambiguous and d.part_of_day == part


@pytest.mark.parametrize("text", [None, "", "   ", "whenever", "banana"])
def test_unclear_deadlines(text):
    d = resolve_deadline(text, WED)
    assert not d.understood and d.date is None
