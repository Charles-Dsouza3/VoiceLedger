import pytest

from app.numbers import parse_number, verify_quantity


@pytest.mark.parametrize("text,expected", [
    ("20", 20), ("२०", 20), ("बीस", 20), ("दस", 10), ("पांच", 5), ("पाँच", 5), ("पाच", 5),
    ("paanch", 5), ("Teen", 3), ("sau", 100), ("twenty five", 25), ("one hundred twenty", 120),
    ("fifteen", 15), ("20 bags", 20),
])
def test_parse_known_numbers(text, expected):
    assert parse_number(text) == expected


@pytest.mark.parametrize("text", ["dozen", "दोजन", "do teen", "some", "", None, "5 10", "kuch"])
def test_unknown_or_unclear_gives_none(text):
    assert parse_number(text) is None


def test_verify_quantity():
    assert verify_quantity(20, "बीस") == "verified"
    assert verify_quantity(10, "बीस") == "mismatch"
    assert verify_quantity(24, "chaubis") == "unverified"   # word not in the table: a person must check
    assert verify_quantity(2, "दोजन") == "unverified"
    assert verify_quantity(2, None) == "unverified"
