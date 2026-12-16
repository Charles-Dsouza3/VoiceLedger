import json
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import select

from app.draft import order_view, plan_draft, save_draft
from app.models import Customer, Order, OrderItem, Product
from app.schemas import Extraction

TODAY = date(2026, 12, 1)   # a Tuesday
DEV = json.loads((Path(__file__).resolve().parents[2] / "eval" / "dev_extractions.json").read_text("utf-8"))


def ex(i):
    return Extraction.model_validate(DEV[i]["extraction"])


def codes(plan):
    return sorted(f.code for f in plan.flags)


def order(items, customer="ABC Traders", intent="create_order", deadline="Friday"):
    return Extraction.model_validate({
        "intent": intent, "customer_text": customer, "customer_roman": customer,
        "items": items, "deadline_text": deadline, "deadline_english": deadline})


def item(name, qty, text, unit=None, size=None):
    return {"product_text": name, "product_roman": name, "quantity": qty,
            "quantity_text": text, "unit": unit, "size_text": size}


# ---------------------------------------------------- the five development lines

def test_dev1_clean_english_order(db):
    p = plan_draft(db, ex(0), TODAY)
    assert p.flags == [] and not p.blocked
    assert p.customer.name == "ABC Traders" and p.deadline == date(2026, 12, 4)
    assert [(i.product.sku, i.quantity) for i in p.items] == [("RICE-BAS-5", 20), ("SUGAR-1", 10)]
    assert p.totals.total_paise == 1_350_300


def test_dev2_oil_is_ambiguous_and_has_no_quantity(db):
    p = plan_draft(db, ex(1), TODAY)
    assert codes(p) == ["PRODUCT_AMBIGUOUS", "QUANTITY_MISSING"] and p.blocked
    assert [i.product.sku for i in p.items] == ["DAL-TOOR-1", "BISC-GLU"]
    assert p.deadline == date(2026, 12, 2) and p.deadline_part == "evening"


def test_dev3_hindi_order_customer_needs_confirmation(db):
    p = plan_draft(db, ex(2), TODAY)
    assert [(i.product.sku, i.quantity) for i in p.items] == [("ATTA-10", 20), ("SUGAR-1", 10), ("DAL-TOOR-1", 5)]
    assert codes(p) == ["CUSTOMER_AMBIGUOUS"] and p.customer is None
    assert p.flags[0].candidates[0]["name"] == "Patel Wholesale"


def test_dev4_quote_with_garbled_product_asks(db):
    p = plan_draft(db, ex(3), TODAY)
    assert p.intent == "get_quote" and codes(p) == ["PRODUCT_AMBIGUOUS"]
    assert p.flags[0].candidates[0]["name"] == "Basmati Rice 5kg" and p.items == []


def test_dev5_hinglish_resolves_only_what_is_safe(db):
    p = plan_draft(db, ex(4), TODAY)
    assert [(i.product.sku, i.quantity) for i in p.items] == [("ATTA-10", 3)]
    assert codes(p) == ["PRODUCT_AMBIGUOUS", "PRODUCT_UNKNOWN", "QUANTITY_MISSING"]
    assert p.customer.name == "Sharma General Store"


# ------------------------------------------------------------------- rules

def test_ai_number_must_match_the_heard_words(db):
    p = plan_draft(db, order([item("sugar", 20, "दस", "packets")]), TODAY)
    assert "QUANTITY_MISMATCH" in codes(p) and p.items == [] and p.blocked


def test_unknown_number_word_is_flagged_but_kept(db):
    p = plan_draft(db, order([item("sugar", 24, "chaubis", "packets")]), TODAY)
    assert codes(p) == ["QUANTITY_UNVERIFIED"] and p.items[0].quantity == 24 and not p.blocked


def test_dozen_conversion_done_in_code(db):
    p = plan_draft(db, order([item("bathing soap", 2, "do", "dozen")]), TODAY)
    assert p.items[0].quantity == 24 and codes(p) == ["DOZEN_CONVERTED"]


def test_out_of_stock_is_red_but_visible(db):
    p = plan_draft(db, order([item("sugar", 2000, "2000", "packets")]), TODAY)
    assert codes(p) == ["OUT_OF_STOCK"] and p.blocked and p.items[0].quantity == 2000


def test_size_mismatch(db):
    p = plan_draft(db, order([item("basmati rice", 5, "5", "bags", size="10kg")]), TODAY)
    assert codes(p) == ["SIZE_MISMATCH"]


def test_duplicate_product(db):
    p = plan_draft(db, order([item("sugar", 5, "5", "packets"), item("cheeni", 5, "5", "packets")]), TODAY)
    assert "DUPLICATE_PRODUCT" in codes(p)


def test_intent_other_and_missing_customer_and_deadline(db):
    assert codes(plan_draft(db, Extraction(intent="other"), TODAY)) == ["INTENT_OTHER"]
    p = plan_draft(db, order([item("sugar", 5, "5", "packets")], customer=None, deadline=None), TODAY)
    assert codes(p) == ["CUSTOMER_MISSING", "DEADLINE_MISSING"]


def test_quote_needs_no_customer_deadline_or_quantity(db):
    e = order([{"product_text": "sugar", "product_roman": "sugar", "quantity": None,
                "quantity_text": None, "unit": None, "size_text": None}],
              customer=None, intent="check_stock", deadline=None)
    p = plan_draft(db, e, TODAY)
    assert p.flags == [] and p.items[0].quantity is None and p.totals.total_paise == 0


def test_unusual_quantity_vs_customer_history(db):
    cust = db.scalar(select(Customer).where(Customer.name == "ABC Traders"))
    sugar = db.scalar(select(Product).where(Product.sku == "SUGAR-1"))
    for _ in range(3):
        o = Order(customer_id=cust.id, status="confirmed")
        o.items.append(OrderItem(product_id=sugar.id, quantity=10, unit_price_paise=4600))
        db.add(o)
    db.commit()
    big = plan_draft(db, order([item("sugar", 200, "200", "packets")]), TODAY)
    assert "UNUSUAL_QUANTITY" in codes(big)
    normal = plan_draft(db, order([item("sugar", 50, "50", "packets")]), TODAY)
    assert "UNUSUAL_QUANTITY" not in codes(normal)


def test_no_history_means_no_unusual_flag(db):
    assert "UNUSUAL_QUANTITY" not in codes(plan_draft(db, order([item("sugar", 700, "700", "packets")]), TODAY))


# ---------------------------------------------------------------- saving

def test_save_draft_keeps_only_resolved_items(db):
    plan = plan_draft(db, ex(1), TODAY)
    o = save_draft(db, plan, audio_job_id=None)
    assert o.status == "draft" and len(o.items) == 2
    assert o.total_paise == plan.totals.total_paise == 401_475
    assert {f["code"] for f in o.flags} == {"PRODUCT_AMBIGUOUS", "QUANTITY_MISSING"}
    view = order_view(db, o)
    assert view["totals"]["total_paise"] == o.total_paise and view["blocked"] is True
    assert view["customer"]["name"] == "Gupta Kirana"
    assert db.query(Product).filter_by(sku="DAL-TOOR-1").one().stock == 500   # stock untouched
