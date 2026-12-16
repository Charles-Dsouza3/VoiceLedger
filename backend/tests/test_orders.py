import json
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import select

from app import orders as svc
from app.draft import order_view, plan_draft, save_draft
from app.models import Delivery, Invoice, OrderEvent, Product, Task
from app.orders import AddItem, OrderError, OrderPatch, SetQuantity
from app.schemas import Extraction

TODAY = date(2026, 12, 1)
DEV = json.loads((Path(__file__).resolve().parents[2] / "eval" / "dev_extractions.json").read_text("utf-8"))


def draft(db, i):
    return save_draft(db, plan_draft(db, Extraction.model_validate(DEV[i]["extraction"]), TODAY))


def custom_draft(db, items):
    e = Extraction.model_validate({
        "intent": "create_order", "customer_text": "ABC Traders", "customer_roman": "ABC Traders",
        "items": items, "deadline_text": "Friday", "deadline_english": "Friday"})
    return save_draft(db, plan_draft(db, e, TODAY))


def stock(db, sku):
    db.expire_all()
    return db.scalar(select(Product.stock).where(Product.sku == sku))


def event_types(db, order_id):
    return [e.event_type for e in db.scalars(select(OrderEvent).where(OrderEvent.order_id == order_id).order_by(OrderEvent.id))]


# ---------------------------------------------------------------- patch

def test_picking_the_product_unblocks_the_order(db):
    o = draft(db, 1)                                     # "some oil": ambiguous + no quantity
    assert order_view(db, o)["blocked"] and order_view(db, o)["totals"]["total_paise"] == 401_475
    svc.patch_order(db, o.id, OrderPatch(add_items=[
        AddItem(sku="OIL-SUN-1", quantity=2, spoken_text="oil", resolves_item_index=1)]))
    v = order_view(db, o)
    assert not v["blocked"] and v["flags"] == [] and len(v["items"]) == 3
    assert v["totals"]["total_paise"] == 431_925         # + 2 x Rs145 + 5% GST
    handled = [f for f in o.flags if f.get("item_index") == 1]
    assert handled and all(f["resolved"] for f in handled)   # kept for the audit trail
    assert event_types(db, o.id) == ["drafted", "alias_candidate", "edited"]


def test_choosing_the_customer_clears_the_customer_flag(db):
    o = draft(db, 2)
    assert order_view(db, o)["blocked"]
    pw = db.scalar(select(svc.Customer).where(svc.Customer.name == "Patel Wholesale"))
    svc.patch_order(db, o.id, OrderPatch(customer_id=pw.id))
    v = order_view(db, o)
    assert not v["blocked"] and v["customer"]["name"] == "Patel Wholesale"


def test_set_quantity_recalculates_total(db):
    o = draft(db, 0)
    sugar = next(i for i in o.items if i.product.sku == "SUGAR-1")
    svc.patch_order(db, o.id, OrderPatch(set_quantity=[SetQuantity(item_id=sugar.id, quantity=12)]))
    assert order_view(db, o)["totals"]["total_paise"] == 1_359_960 == o.total_paise


def test_dismissing_unclear_spoken_items(db):
    o = draft(db, 4)                                     # biscuit unknown, sabun unclear
    assert order_view(db, o)["blocked"]
    svc.patch_order(db, o.id, OrderPatch(dismiss_item_indexes=[0, 1]))
    assert not order_view(db, o)["blocked"]


def test_remove_item(db):
    o = draft(db, 0)
    rice = next(i for i in o.items if i.product.sku == "RICE-BAS-5")
    svc.patch_order(db, o.id, OrderPatch(remove_item_ids=[rice.id]))
    assert [i.product.sku for i in o.items] == ["SUGAR-1"] and o.total_paise == 48_300


def test_clearing_the_deadline_raises_a_yellow_flag(db):
    o = draft(db, 0)
    svc.patch_order(db, o.id, OrderPatch(deadline=None))
    assert o.deadline is None
    assert [f["code"] for f in order_view(db, o)["flags"]] == ["DEADLINE_MISSING"]


@pytest.mark.parametrize("patch,message", [
    (OrderPatch(add_items=[AddItem(sku="NOPE", quantity=1)]), "Unknown product"),
    (OrderPatch(add_items=[AddItem(sku="SUGAR-1", quantity=1)]), "already in the order"),
    (OrderPatch(set_quantity=[SetQuantity(item_id=99999, quantity=1)]), "not part of this order"),
    (OrderPatch(remove_item_ids=[99999]), "not part of this order"),
    (OrderPatch(customer_id=99999), "Unknown customer"),
    (OrderPatch(deadline=date(2020, 1, 1)), "in the past"),
    (OrderPatch(), "Nothing to change"),
])
def test_bad_patches_are_refused(db, patch, message):
    o = draft(db, 0)
    with pytest.raises(OrderError) as e:
        svc.patch_order(db, o.id, patch)
    assert e.value.status == 422 and message in e.value.message


def test_a_failed_patch_changes_nothing(db):
    o = draft(db, 0)
    rice = next(i for i in o.items if i.product.sku == "RICE-BAS-5")
    with pytest.raises(OrderError):
        svc.patch_order(db, o.id, OrderPatch(remove_item_ids=[rice.id], customer_id=99999))
    db.rollback()
    db.expire_all()
    assert len(db.get(svc.Order, o.id).items) == 2


# -------------------------------------------------------------- confirm

def test_confirm_is_refused_while_red_flags_exist(db):
    o = draft(db, 1)
    with pytest.raises(OrderError) as e:
        svc.confirm_order(db, o.id, acknowledge_yellow=True)
    assert e.value.status == 409 and {f["code"] for f in e.value.flags} == {"PRODUCT_AMBIGUOUS", "QUANTITY_MISSING"}
    db.rollback()
    assert db.get(svc.Order, o.id).status == "draft" and stock(db, "DAL-TOOR-1") == 500


def test_confirm_happy_path(db):
    o = draft(db, 0)
    result = svc.confirm_order(db, o.id)
    db.expire_all()
    o = db.get(svc.Order, o.id)
    assert o.status == "confirmed" and o.confirmed_at is not None
    assert stock(db, "RICE-BAS-5") == 180 and stock(db, "SUGAR-1") == 790
    inv = db.scalar(select(Invoice).where(Invoice.order_id == o.id))
    assert inv.total_paise == 1_350_300 and inv.status == "draft"
    assert inv.invoice_number == result["invoice_number"] == f"VL-{date.today().year}-{o.id:06d}"
    assert db.scalar(select(Delivery).where(Delivery.order_id == o.id)).scheduled_date == o.deadline
    task = db.scalar(select(Task).where(Task.order_id == o.id))
    assert "ABC Traders" in task.note and task.due_date == o.deadline
    assert event_types(db, o.id) == ["drafted", "confirmed"]
    assert order_view(db, o)["invoice"]["number"] == inv.invoice_number


def test_confirming_twice_is_refused(db):
    o = draft(db, 0)
    svc.confirm_order(db, o.id)
    with pytest.raises(OrderError) as e:
        svc.confirm_order(db, o.id)
    assert e.value.status == 409
    assert stock(db, "RICE-BAS-5") == 180               # not deducted twice


def test_yellow_warnings_must_be_acknowledged(db):
    o = custom_draft(db, [{"product_text": "sugar", "product_roman": "sugar", "quantity": 24,
                           "quantity_text": "chaubis", "unit": "packets", "size_text": None}])
    with pytest.raises(OrderError) as e:
        svc.confirm_order(db, o.id)
    assert e.value.status == 409 and [f["code"] for f in e.value.flags] == ["QUANTITY_UNVERIFIED"]
    db.rollback()
    svc.confirm_order(db, o.id, acknowledge_yellow=True)
    confirmed = db.scalars(select(OrderEvent).where(OrderEvent.event_type == "confirmed")).one()
    assert confirmed.detail["acknowledged_yellow"] == ["QUANTITY_UNVERIFIED"]


def test_stock_that_dropped_after_drafting_blocks_confirmation(db):
    o = draft(db, 0)
    db.query(Product).filter_by(sku="SUGAR-1").update({"stock": 5})
    db.commit()
    assert "OUT_OF_STOCK" in [f["code"] for f in order_view(db, o)["flags"]]
    with pytest.raises(OrderError) as e:
        svc.confirm_order(db, o.id)
    assert any(f["code"] == "OUT_OF_STOCK" for f in e.value.flags)
    db.rollback()
    assert stock(db, "RICE-BAS-5") == 200 and db.get(svc.Order, o.id).status == "draft"


def test_stock_race_is_caught_by_the_database_update(db, monkeypatch):
    """Even if the pre-check is bypassed, stock can never go negative and nothing is half-done."""
    o = draft(db, 0)
    db.query(Product).filter_by(sku="SUGAR-1").update({"stock": 5})
    db.commit()
    monkeypatch.setattr(svc, "live_flags", lambda order: [])
    with pytest.raises(OrderError) as e:
        svc.confirm_order(db, o.id)
    assert "Stock changed" in e.value.message
    db.rollback()
    assert stock(db, "RICE-BAS-5") == 200 and stock(db, "SUGAR-1") == 5
    assert db.get(svc.Order, o.id).status == "draft"


# ------------------------------------------------------------- learning

def test_aliases_are_learned_only_after_confirmation_and_never_for_generic_words(db):
    o = draft(db, 4)
    svc.patch_order(db, o.id, OrderPatch(add_items=[
        AddItem(sku="BISC-GLU", quantity=5, spoken_text="Parleji biscuit", resolves_item_index=0),
        AddItem(sku="SOAP-LUX", quantity=6, spoken_text="sabun", resolves_item_index=1)]))
    biscuit = db.scalar(select(Product).where(Product.sku == "BISC-GLU"))
    assert "parleji biscuit" not in biscuit.aliases      # not yet: nobody approved the order
    result = svc.confirm_order(db, o.id, acknowledge_yellow=True)
    assert result["aliases_learned"] == [{"sku": "BISC-GLU", "alias": "parleji biscuit"}]
    db.expire_all()
    assert "parleji biscuit" in db.scalar(select(Product).where(Product.sku == "BISC-GLU")).aliases
    again = plan_draft(db, Extraction.model_validate(DEV[4]["extraction"]), TODAY)
    assert "PRODUCT_UNKNOWN" not in [f.code for f in again.flags]    # it now knows "Parleji biscuit"


# --------------------------------------------------------------- reject

def test_reject(db):
    o = draft(db, 0)
    svc.reject_order(db, o.id, "customer cancelled")
    assert db.get(svc.Order, o.id).status == "rejected" and stock(db, "RICE-BAS-5") == 200
    assert event_types(db, o.id) == ["drafted", "rejected"]
    for action in (lambda: svc.reject_order(db, o.id), lambda: svc.confirm_order(db, o.id),
                   lambda: svc.patch_order(db, o.id, OrderPatch(customer_id=None))):
        with pytest.raises(OrderError) as e:
            action()
        assert e.value.status == 409
        db.rollback()


def test_alias_guard(db):
    from app.resolve import Index

    index = Index(db.scalars(select(Product)).all())
    haldi = db.scalar(select(Product).where(Product.sku == "TURMERIC-200"))
    assert svc._alias_allowed(index, haldi, "kesar haldi") is True
    assert svc._alias_allowed(index, haldi, "powder") is False        # generic: fits many products
    assert svc._alias_allowed(index, haldi, "haldi powder") is False  # already known
    assert svc._alias_allowed(index, haldi, "ab") is False            # too short
    assert svc._alias_allowed(index, haldi, "   ") is False
