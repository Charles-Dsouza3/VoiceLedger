from app.tools import calculate_total, check_stock, format_rupees, search_catalogue
from app.models import Product


def test_total_with_gst():
    t = calculate_total([(20, 62000, 5), (10, 4600, 5)])
    assert (t.subtotal_paise, t.gst_paise, t.total_paise) == (1_286_000, 64_300, 1_350_300)
    assert t.to_dict()["total_display"] == "₹13,503.00"


def test_gst_rounds_half_up_per_line():
    assert calculate_total([(1, 1010, 5)]).gst_paise == 51    # 50.5 -> 51
    assert calculate_total([(1, 1001, 5)]).gst_paise == 50    # 50.05 -> 50
    assert calculate_total([(3, 1010, 5), (1, 1010, 5)]).gst_paise == 152 + 51


def test_empty_and_zero_gst():
    assert calculate_total([]).total_paise == 0
    assert calculate_total([(2, 2200, 0)]).gst_paise == 0


def test_all_integers():
    t = calculate_total([(3, 9999, 18)])
    assert all(isinstance(x, int) for x in (t.subtotal_paise, t.gst_paise, t.total_paise))


def test_format_rupees():
    assert format_rupees(1_350_300) == "₹13,503.00"
    assert format_rupees(123_456_700) == "₹12,34,567.00"
    assert format_rupees(5) == "₹0.05"
    assert format_rupees(99_900) == "₹999.00"


def test_check_stock():
    p = Product(sku="X", name="X", price_paise=1, stock=10)
    assert check_stock(p, 10) == (True, 10)
    assert check_stock(p, 11) == (False, 10)


def test_search_catalogue(db):
    m = search_catalogue(db, "oil")
    assert m.status == "ambiguous" and len(m.candidates) <= 3
    assert search_catalogue(db, "sugar").item.sku == "SUGAR-1"
