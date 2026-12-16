"""Turn an Extraction (what the AI heard) into a DRAFT order with warnings.

Nothing here confirms an order or touches stock. plan_draft() only reads; save_draft() writes a
draft. A person must still approve (Phase 5).
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from .flags import Flag
from .models import Customer, Delivery, Invoice, Order, OrderEvent, OrderItem, Product
from .orders import live_flags, evidence
from .numbers import verify_quantity
from .resolve import Deadline, Index, resolve_deadline, today_ist  # noqa: F401
from .schemas import Extraction, SpokenItem
from .tools import Totals, calculate_total, check_stock, format_rupees, log_event
from .units import check_size, convert_quantity

UNUSUAL_FACTOR = 10
MIN_HISTORY = 3


@dataclass
class ResolvedItem:
    item_index: int
    spoken: SpokenItem
    product: Product
    quantity: int | None        # in catalogue selling units; None for stock/price questions
    score: float


@dataclass
class DraftPlan:
    intent: str
    today: date
    customer: Customer | None = None
    items: list[ResolvedItem] = field(default_factory=list)
    deadline: date | None = None
    deadline_part: str | None = None
    flags: list[Flag] = field(default_factory=list)
    totals: Totals = field(default_factory=Totals)

    @property
    def blocked(self) -> bool:
        return any(f.level == "red" for f in self.flags)

    def to_dict(self) -> dict:
        priced = [i for i in self.items if i.quantity]
        lines = []
        for item, lt in zip(priced, self.totals.lines):
            lines.append({
                "sku": item.product.sku, "name": item.product.name, "quantity": item.quantity,
                "unit": item.product.unit, "unit_price_paise": item.product.price_paise,
                "gst_percent": item.product.gst_percent, "line_total_paise": lt.total_paise,
            })
        unpriced = [{"sku": i.product.sku, "name": i.product.name} for i in self.items if not i.quantity]
        return {
            "intent": self.intent,
            "customer": {"id": self.customer.id, "name": self.customer.name} if self.customer else None,
            "items": lines,
            "items_without_quantity": unpriced,
            "deadline": self.deadline.isoformat() if self.deadline else None,
            "deadline_part_of_day": self.deadline_part,
            "totals": self.totals.to_dict(),
            "flags": [f.to_dict() for f in self.flags],
            "blocked": self.blocked,
        }


def _cands(match) -> list[dict]:
    return [{"id": getattr(t, "id", None), "name": t.name, "score": round(s)} for t, s in match.candidates]


def _usual_quantity(db: Session, customer_id: int, product_id: int) -> float | None:
    rows = db.execute(
        select(OrderItem.quantity).join(Order, Order.id == OrderItem.order_id)
        .where(Order.customer_id == customer_id, Order.status == "confirmed",
               OrderItem.product_id == product_id)
    ).scalars().all()
    return statistics.median(rows) if len(rows) >= MIN_HISTORY else None


def plan_draft(db: Session, extraction: Extraction, today: date | None = None) -> DraftPlan:
    today = today or today_ist()
    plan = DraftPlan(intent=extraction.intent, today=today)
    is_order = extraction.intent == "create_order"

    if extraction.intent == "other":
        plan.flags.append(Flag("red", "INTENT_OTHER",
                               "This request is not an order, quote or stock question. Needs a person."))
        return plan

    # ---- customer
    customers = Index(db.scalars(select(Customer)).all())
    names = [extraction.customer_roman, extraction.customer_text]
    if any(names):
        cm = customers.match(names)
        if cm.status == "matched":
            plan.customer = cm.item
        elif is_order:
            code = "CUSTOMER_AMBIGUOUS" if cm.status == "ambiguous" else "CUSTOMER_UNKNOWN"
            plan.flags.append(Flag("red", code,
                                   f"Customer '{extraction.customer_roman or extraction.customer_text}' "
                                   "is not a clear match. Pick or create the customer.",
                                   candidates=_cands(cm) or None))
    elif is_order:
        plan.flags.append(Flag("red", "CUSTOMER_MISSING", "No customer name was heard."))

    # ---- items
    products = Index(db.scalars(select(Product)).all())
    for i, sp in enumerate(extraction.items):
        spoken = sp.model_dump()
        label = sp.product_roman or sp.product_text
        pm = products.match([sp.product_roman, sp.product_text], one_word_ambiguity=True)
        if pm.status in ("unknown", "ambiguous"):
            if pm.status == "unknown":
                plan.flags.append(Flag("red", "PRODUCT_UNKNOWN", f"No catalogue product matches '{label}'.",
                                       item_index=i, candidates=_cands(pm) or None, spoken=spoken))
            else:
                plan.flags.append(Flag("red", "PRODUCT_AMBIGUOUS",
                                       f"'{label}' could be more than one product. Please pick one.",
                                       item_index=i, candidates=_cands(pm), spoken=spoken))
            if is_order and sp.quantity is None:
                plan.flags.append(Flag("red", "QUANTITY_MISSING",
                                       f"No quantity heard for '{label}'.", item_index=i))
            continue
        product: Product = pm.item

        quantity: int | None = None
        if sp.quantity is None:
            if is_order:
                plan.flags.append(Flag("red", "QUANTITY_MISSING",
                                       f"No quantity heard for '{product.name}'.", item_index=i, spoken=spoken))
                continue
        else:
            check = verify_quantity(sp.quantity, sp.quantity_text)
            if check == "mismatch":
                plan.flags.append(Flag("red", "QUANTITY_MISMATCH",
                                       f"The AI read {sp.quantity} but the heard words were '{sp.quantity_text}'. "
                                       "Please enter the quantity.", item_index=i, spoken=spoken))
                continue
            if check == "unverified":
                plan.flags.append(Flag("yellow", "QUANTITY_UNVERIFIED",
                                       f"Could not verify the number '{sp.quantity_text}' for '{product.name}'. "
                                       "Please check it.", item_index=i))
            quantity, unit_flags = convert_quantity(sp.quantity, sp.unit, product.name, product.unit)
            for f in unit_flags:
                f.item_index = i
                plan.flags.append(f)

        size_flag = check_size(sp.size_text, product.name)
        if size_flag:
            size_flag.item_index = i
            plan.flags.append(size_flag)

        if quantity is not None:
            enough, available = check_stock(product, quantity)
            if not enough:
                plan.flags.append(Flag("red", "OUT_OF_STOCK",
                                       f"Only {available} x {product.unit} of '{product.name}' in stock; "
                                       f"{quantity} requested.", item_index=i))
            if plan.customer and is_order:
                usual = _usual_quantity(db, plan.customer.id, product.id)
                if usual and quantity > UNUSUAL_FACTOR * usual:
                    plan.flags.append(Flag("yellow", "UNUSUAL_QUANTITY",
                                           f"{quantity} is more than {UNUSUAL_FACTOR}x this customer's usual "
                                           f"{usual:g} for '{product.name}'.", item_index=i))
        plan.items.append(ResolvedItem(i, sp, product, quantity, pm.score))

    seen: set[int] = set()
    for it in plan.items:
        if it.product.id in seen:
            plan.flags.append(Flag("yellow", "DUPLICATE_PRODUCT",
                                   f"'{it.product.name}' appears more than once.", item_index=it.item_index))
        seen.add(it.product.id)

    priced = [it for it in plan.items if it.quantity]
    plan.totals = calculate_total([(it.quantity, it.product.price_paise, it.product.gst_percent) for it in priced])

    # ---- deadline
    phrase = extraction.deadline_english or extraction.deadline_text
    if phrase:
        dl: Deadline = resolve_deadline(phrase, today)
        if not dl.understood:
            plan.flags.append(Flag("yellow", "DEADLINE_UNCLEAR",
                                   f"Could not turn '{extraction.deadline_text or phrase}' into a date."))
        else:
            plan.deadline, plan.deadline_part = dl.date, dl.part_of_day
            if dl.ambiguous:
                plan.flags.append(Flag("yellow", "DEADLINE_AMBIGUOUS",
                                       f"'{extraction.deadline_text or phrase}' was read as "
                                       f"{dl.date:%a %d %b %Y}. Please confirm."))
    elif is_order:
        plan.flags.append(Flag("yellow", "DEADLINE_MISSING", "No delivery deadline was heard."))
    return plan


def save_draft(db: Session, plan: DraftPlan, audio_job_id: int | None = None) -> Order:
    """Store the plan as a DRAFT order. Only items that are fully resolved are saved."""
    order = Order(
        customer_id=plan.customer.id if plan.customer else None,
        status="draft",
        deadline=plan.deadline,
        total_paise=plan.totals.total_paise,
        flags=[f.to_dict() for f in plan.flags],
        audio_job_id=audio_job_id,
    )
    for it in plan.items:
        if it.quantity:
            order.items.append(OrderItem(
                product_id=it.product.id, spoken_text=it.spoken.product_text[:200],
                spoken_index=it.item_index, quantity=it.quantity, unit_price_paise=it.product.price_paise))
    db.add(order)
    db.flush()
    log_event(db, order.id, "drafted", {
        "audio_job_id": audio_job_id, "intent": plan.intent,
        "flag_codes": [f.code for f in plan.flags], "skus": [i.product.sku for i in plan.items if i.quantity]})
    db.commit()
    return order


def order_view(db: Session, order: Order) -> dict:
    """What the review screen needs, rebuilt from stored rows. Flags are the live ones."""
    rows = [(i.quantity, i.unit_price_paise, i.product.gst_percent) for i in order.items]
    totals = calculate_total(rows)
    lines = []
    for it, lt in zip(order.items, totals.lines):
        lines.append({"item_id": it.id, "sku": it.product.sku, "name": it.product.name,
                      "spoken_text": it.spoken_text, "quantity": it.quantity, "unit": it.product.unit,
                      "unit_price_paise": it.unit_price_paise, "line_total_paise": lt.total_paise,
                      "line_total_display": format_rupees(lt.total_paise)})
    flags = live_flags(order) if order.status == "draft" else []
    invoice = db.scalar(select(Invoice).where(Invoice.order_id == order.id))
    delivery = db.scalar(select(Delivery).where(Delivery.order_id == order.id))
    return {
        "order_id": order.id, "status": order.status,
        **evidence(order),
        "customer": {"id": order.customer.id, "name": order.customer.name} if order.customer else None,
        "deadline": order.deadline.isoformat() if order.deadline else None,
        "items": lines, "totals": totals.to_dict(), "flags": flags,
        "blocked": any(f["level"] == "red" for f in flags),
        "audio_job_id": order.audio_job_id,
        "invoice": {"number": invoice.invoice_number, "status": invoice.status,
                    "total_paise": invoice.total_paise} if invoice else None,
        "delivery": {"date": delivery.scheduled_date.isoformat() if delivery and delivery.scheduled_date else None,
                     "status": delivery.status} if delivery else None,
    }
