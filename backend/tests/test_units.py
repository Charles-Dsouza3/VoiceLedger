from fractions import Fraction

import pytest

from app.units import check_size, convert_quantity, parse_size_text, product_size, unit_class


@pytest.mark.parametrize("unit,cls", [
    ("bags", "bag"), ("bori", "bag"), ("भोरी", "bag"), ("पेटी", "box"), ("peti", "box"),
    ("पकेट", "pkt"), ("packets", "pkt"), ("dozen", "dozen"), ("दर्जन", "dozen"), ("किलो", "kg"),
    ("बैख", None), ("दोजन", None), (None, None), ("", None),
])
def test_unit_class(unit, cls):
    assert unit_class(unit) == cls


def test_same_unit_no_change():
    assert convert_quantity(20, "bags", "Basmati Rice 5kg", "bag") == (20, [])
    assert convert_quantity(10, "पकेट", "Sugar 1kg", "pkt") == (10, [])
    assert convert_quantity(4, "packets", "Bathing Soap (pack of 4)", "pack") == (4, [])  # pack == pkt
    assert convert_quantity(5, None, "Sugar 1kg", "pkt") == (5, [])


def test_dozen_is_converted_by_code_and_flagged():
    qty, flags = convert_quantity(2, "dozen", "Bathing Soap (pack of 4)", "pack")
    assert qty == 24 and [f.code for f in flags] == ["DOZEN_CONVERTED"] and flags[0].level == "yellow"


def test_kg_to_packs():
    qty, flags = convert_quantity(20, "kg", "Sugar 1kg", "pkt")
    assert qty == 20 and flags[0].code == "KG_CONVERTED"
    qty, flags = convert_quantity(25, "किलो", "Basmati Rice 5kg", "bag")
    assert qty == 5 and flags[0].code == "KG_CONVERTED"


def test_kg_not_divisible_is_red():
    qty, flags = convert_quantity(7, "kg", "Basmati Rice 5kg", "bag")
    assert flags[0].code == "KG_NOT_DIVISIBLE" and flags[0].level == "red"


def test_unit_mismatch_and_unrecognised_are_yellow_and_keep_quantity():
    qty, flags = convert_quantity(3, "bori", "Sugar 1kg", "pkt")
    assert qty == 3 and flags[0].code == "UNIT_MISMATCH"
    qty, flags = convert_quantity(20, "बैख", "Basmati Rice 5kg", "bag")
    assert qty == 20 and flags[0].code == "UNIT_UNRECOGNIZED"


def test_sizes():
    assert product_size("Basmati Rice 5kg") == ("mass", Fraction(5000))
    assert product_size("Dishwash Liquid 500ml") == ("volume", Fraction(500))
    assert product_size("Bathing Soap (pack of 4)") is None
    assert parse_size_text("5kg") == ("mass", Fraction(5000))
    assert parse_size_text("पांच किलो") == ("mass", Fraction(5000))
    assert parse_size_text("1 litre") == ("volume", Fraction(1000))
    assert parse_size_text("पांस्कलो वाले") is None   # garbled: ignored, never guessed


def test_check_size():
    assert check_size("10kg", "Basmati Rice 5kg").code == "SIZE_MISMATCH"
    assert check_size("5 kg", "Basmati Rice 5kg") is None
    assert check_size("500g", "Sugar 1kg").code == "SIZE_MISMATCH"
    assert check_size(None, "Sugar 1kg") is None
    assert check_size("5kg", "Bathing Soap (pack of 4)") is None
