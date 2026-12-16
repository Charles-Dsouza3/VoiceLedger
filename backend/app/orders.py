"""Editing, confirming and rejecting draft orders.

The ONLY place a draft becomes a confirmed order is confirm_order(), and it only happens when a
person calls it. Nothing the AI does can reach this code path on its own.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timezone

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .flags import Flag
from .models import Customer, Order, OrderEvent, OrderItem, Product
from .resolve import Index, phonetic, today_ist
from .tools import (StockError, calculate_total, create_draft_invoice, create_followup_task,
                    deduct_stock, log_event, schedule_delivery)

MAX_QTY = 100_000


class OrderError(Exception):
    def __init__(self, status: int, message: str, flags: list[dict] | None = None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.flags = flags or []


# ---------------------------------------------------------------- request shapes

class AddItem(BaseModel):
    sku: str
    quantity: int = Field(ge=1, le=MAX_QTY)       # in the catalogue's selling unit
    spoken_text: str | None = None                # what the customer said (used to learn aliases)
    resolves_item_index: int | None = None        # which unclear spoken item this fixes


class SetQuantity(BaseModel):
    item_id: int
    quantity: int = Field(ge=1, le=MAX_QTY)


class OrderPatch(BaseModel):
    customer_id: int | None = None                # send null to clear
    deadline: date | None = None                  # send null to clear
    add_items: list[AddItem] = []
    set_quantity: list[SetQuantity] = []
    remove_item_ids: list[int] = []
    dismiss_item_indexes: list[int] = []          # "the customer did not ask for this"


class ConfirmIn(BaseModel):
    acknowledge_yellow: bool = False


class RejectIn(BaseModel):
    reason: str | None = Field(default=None, max_length=300)


# --------------------------------------------------------------------- helpers

def _get_draft(db: Session, order_id: int, lock: bool = False) -> Order:
    query = select(Order).where(Order.id == order_id)
    if lock:
        query = query.with_for_update()   # on Postgres: one person edits/confirms at a time
    order = db.scalar(query)
    if order is None:
        raise OrderError(404, "Order not found")
    if order.status != "draft":
        raise OrderError(409, f"Order is already {order.status}; only drafts can be changed")
    return order


def _resolve_flags(order: Order, predicate) -> None:
    """Mark flags as handled (kept for the audit trail, hidden from the live list)."""
    order.flags = [dict(f, resolved=True) if predicate(f) and not f.get("resolved") else f
                   for f in (order.flags or [])]


def _recalc_total(order: Order) -> None:
    order.total_paise = calculate_total(
        [(i.quantity, i.unit_price_paise, i.product.gst_percent) for i in order.items]).total_paise


def evidence(order):
    from sqlalchemy.orm import object_session
    from .models import AudioJob
    session = object_session(order)
    job = session.get(AudioJob, order.audio_job_id) if session and order.audio_job_id else None
    raw = (job.raw_extraction or {}) if job else {}
    return {"source":raw.get("reviewed_text") or (job.transcript if job else None),
            "document":raw.get("document","")}


def live_flags(order: Order) -> list[dict]:
    """The warnings that apply right now: saved ones not yet handled + checks on the current state."""
    out: list[dict] = []
    doc = evidence(order)["document"]
    if doc:
        from .documents import discrepancies
        out.append(Flag("yellow","DOCUMENT","Check the source for extra lines, prices and customer details.").to_dict())
        out.extend(Flag("yellow","MISMATCH",message).to_dict() for message in discrepancies(doc,order.items))
    stored = [f for f in (order.flags or []) if not f.get("resolved")]
    for f in stored:
        code = f.get("code", "")
        if code == "OUT_OF_STOCK":
            continue                                   # re-checked below against current stock
        if code.startswith("CUSTOMER_") and order.customer_id is not None:
            continue
        if code in ("DEADLINE_MISSING", "DEADLINE_UNCLEAR") and order.deadline is not None:
            continue
        out.append(f)
    if order.customer_id is None and not any(f["code"].startswith("CUSTOMER_") for f in out):
        out.append(Flag("red", "CUSTOMER_MISSING", "No customer chosen for this order.").to_dict())
    if order.deadline is None and not any(f["code"].startswith("DEADLINE_") for f in out):
        out.append(Flag("yellow", "DEADLINE_MISSING", "No delivery date set.").to_dict())
    if not order.items:
        out.append(Flag("red", "NO_ITEMS", "The order has no items.").to_dict())
    for it in order.items:
        if it.quantity > it.product.stock:
            out.append(Flag("red", "OUT_OF_STOCK",
                            f"Only {it.product.stock} x {it.product.unit} of '{it.product.name}' in stock; "
                            f"{it.quantity} ordered.", item_index=it.spoken_index).to_dict())
    return out


# ------------------------------------------------------------------------ patch

def patch_order(db: Session, order_id: int, patch: OrderPatch) -> Order:
    """Apply a person's corrections. All or nothing: any problem raises OrderError, caller rolls back."""
    order = _get_draft(db, order_id, lock=True)
    given = patch.model_fields_set
    changes: list[dict] = []
    by_id = {i.id: i for i in order.items}

    for item_id in patch.remove_item_ids:
        item = by_id.pop(item_id, None)
        if item is None:
            raise OrderError(422, f"Item {item_id} is not part of this order")
        if item.spoken_index is not None:
            _resolve_flags(order, lambda f, k=item.spoken_index: f.get("item_index") == k)
        changes.append({"type": "removed_item", "sku": item.product.sku, "quantity": item.quantity})
        order.items.remove(item)

    for sq in patch.set_quantity:
        item = by_id.get(sq.item_id)
        if item is None:
            raise OrderError(422, f"Item {sq.item_id} is not part of this order")
        changes.append({"type": "set_quantity", "sku": item.product.sku,
                        "from": item.quantity, "to": sq.quantity})
        item.quantity = sq.quantity
        if item.spoken_index is not None:
            _resolve_flags(order, lambda f, k=item.spoken_index: f.get("item_index") == k)

    for add in patch.add_items:
        product = db.scalar(select(Product).where(Product.sku == add.sku))
        if product is None:
            raise OrderError(422, f"Unknown product '{add.sku}'")
        if any(i.product_id == product.id for i in order.items):
            raise OrderError(422, f"'{product.name}' is already in the order; change its quantity instead")
        order.items.append(OrderItem(
            product_id=product.id, quantity=add.quantity, unit_price_paise=product.price_paise,
            spoken_text=(add.spoken_text or "")[:200] or None, spoken_index=add.resolves_item_index,
            product=product))
        if add.resolves_item_index is not None:
            _resolve_flags(order, lambda f, k=add.resolves_item_index: f.get("item_index") == k)
        changes.append({"type": "added_item", "sku": product.sku, "quantity": add.quantity,
                        "spoken_text": add.spoken_text, "resolves_item_index": add.resolves_item_index})
        if add.spoken_text and add.spoken_text.strip():
            log_event(db, order.id, "alias_candidate", {"sku": product.sku, "alias": add.spoken_text.strip()})

    if patch.dismiss_item_indexes:
        wanted = set(patch.dismiss_item_indexes)
        _resolve_flags(order, lambda f: f.get("item_index") in wanted)
        changes.append({"type": "dismissed_spoken_items", "indexes": sorted(wanted)})

    if "customer_id" in given:
        if patch.customer_id is not None and db.get(Customer, patch.customer_id) is None:
            raise OrderError(422, f"Unknown customer {patch.customer_id}")
        changes.append({"type": "customer", "from": order.customer_id, "to": patch.customer_id})
        order.customer_id = patch.customer_id
        if patch.customer_id is not None:
            _resolve_flags(order, lambda f: str(f.get("code", "")).startswith("CUSTOMER_"))

    if "deadline" in given:
        if patch.deadline is not None and patch.deadline < today_ist():
            raise OrderError(422, "The delivery date is in the past")
        changes.append({"type": "deadline", "from": order.deadline.isoformat() if order.deadline else None,
                        "to": patch.deadline.isoformat() if patch.deadline else None})
        order.deadline = patch.deadline
        if patch.deadline is not None:
            _resolve_flags(order, lambda f: str(f.get("code", "")).startswith("DEADLINE_"))

    if not changes:
        raise OrderError(422, "Nothing to change")
    db.flush()
    db.refresh(order)
    _recalc_total(order)
    log_event(db, order.id, "edited", {"changes": changes})
    db.commit()
    return order


# ---------------------------------------------------------------------- confirm

def _alias_allowed(index: Index, product: Product, alias: str) -> bool:
    p = phonetic(alias)
    if len(p) < 3:
        return False
    if p in {phonetic(a) for a in (product.aliases or [])} | {phonetic(product.name)}:
        return False
    words = p.split()
    if len(words) == 1:   # never learn a lone generic word ("oil", "sabun") that fits several products
        owners = [t for t, _, toks in index.entries if words[0] in toks]
        if len(owners) >= 2:
            return False
    return True


def learn_aliases(db: Session, order: Order) -> list[dict]:
    """After a person approved the order, remember the words they linked to products."""
    events = db.scalars(select(OrderEvent).where(
        OrderEvent.order_id == order.id, OrderEvent.event_type == "alias_candidate")).all()
    in_order = {i.product.sku: i.product for i in order.items}
    index = Index(db.scalars(select(Product)).all())
    learned = []
    for ev in events:
        product = in_order.get(ev.detail.get("sku"))
        alias = (ev.detail.get("alias") or "").strip().lower()
        if product is None or not _alias_allowed(index, product, alias):
            continue
        product.aliases = [*(product.aliases or []), alias]
        learned.append({"sku": product.sku, "alias": alias})
        log_event(db, order.id, "alias_learned", {"sku": product.sku, "alias": alias})
    return learned


def confirm_order(db: Session, order_id: int, acknowledge_yellow: bool = False) -> dict:
    """draft -> confirmed. Deducts stock, creates invoice, delivery and follow-up task, atomically."""
    order = _get_draft(db, order_id, lock=True)

    flags = live_flags(order)
    reds = [f for f in flags if f["level"] == "red"]
    if reds:
        raise OrderError(409, "Fix these problems before confirming", reds)
    yellows = [f for f in flags if f["level"] == "yellow"]
    if yellows and not acknowledge_yellow:
        raise OrderError(409, "Please check these warnings and confirm again with acknowledge_yellow=true", yellows)

    try:
        deduct_stock(db, order)
    except StockError as e:
        raise OrderError(409, f"{e}. Stock changed while you were reviewing.")
    db.expire_all()
    order = db.get(Order, order_id)

    totals = calculate_total([(i.quantity, i.unit_price_paise, i.product.gst_percent) for i in order.items])
    order.status = "confirmed"
    order.confirmed_at = datetime.now(timezone.utc).replace(tzinfo=None)
    order.total_paise = totals.total_paise
    invoice = create_draft_invoice(db, order, totals)
    delivery = schedule_delivery(db, order, order.deadline)
    due = f" (due {order.deadline:%d %b %Y})" if order.deadline else ""
    create_followup_task(db, order, f"Follow up on order #{order.id} for {order.customer.name}{due}", order.deadline)
    learned = learn_aliases(db, order)
    log_event(db, order.id, "confirmed", {
        "total_paise": totals.total_paise, "invoice_number": invoice.invoice_number,
        "acknowledged_yellow": [f["code"] for f in yellows], "aliases_learned": learned})
    db.commit()
    return {"invoice_number": invoice.invoice_number, "delivery_date": delivery.scheduled_date,
            "aliases_learned": learned}


def reject_order(db: Session, order_id: int, reason: str | None = None) -> Order:
    order = _get_draft(db, order_id, lock=True)
    order.status = "rejected"
    log_event(db, order.id, "rejected", {"reason": reason})
    db.commit()
    return order
