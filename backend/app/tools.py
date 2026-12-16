"""Plain tools the workflow uses. No AI in here: money, stock and catalogue search are exact code.

Prices in the catalogue are WITHOUT GST. GST is added per line, rounded half up to the paisa.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Product
from .resolve import Index, Match


@dataclass
class LineTotal:
    net_paise: int
    gst_paise: int

    @property
    def total_paise(self) -> int:
        return self.net_paise + self.gst_paise


@dataclass
class Totals:
    subtotal_paise: int = 0
    gst_paise: int = 0
    lines: list[LineTotal] = field(default_factory=list)

    @property
    def total_paise(self) -> int:
        return self.subtotal_paise + self.gst_paise

    def to_dict(self) -> dict:
        return {
            "subtotal_paise": self.subtotal_paise,
            "gst_paise": self.gst_paise,
            "total_paise": self.total_paise,
            "total_display": format_rupees(self.total_paise),
        }


def calculate_total(lines: list[tuple[int, int, int]]) -> Totals:
    """lines = [(quantity, unit_price_paise, gst_percent)]. Integer maths only."""
    totals = Totals()
    for qty, price, gst_percent in lines:
        net = qty * price
        gst = (net * gst_percent + 50) // 100   # round half up
        totals.lines.append(LineTotal(net, gst))
        totals.subtotal_paise += net
        totals.gst_paise += gst
    return totals


def format_rupees(paise: int) -> str:
    rupees, p = divmod(paise, 100)
    s = str(rupees)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        s = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", head) + "," + tail
    return f"₹{s}.{p:02d}"


def check_stock(product: Product, quantity: int) -> tuple[bool, int]:
    """(enough?, how many are in stock)"""
    return quantity <= product.stock, product.stock


def search_catalogue(db: Session, text: str, limit: int = 3) -> Match:
    index = Index(db.scalars(select(Product)).all())
    m = index.match([text], one_word_ambiguity=True)
    m.candidates = m.candidates[:limit]
    return m


# ------------------------------------------------------------------ Phase 5 tools
# These only run when a person confirms an order. They never commit: the caller owns the transaction.
from datetime import date  # noqa: E402

from sqlalchemy import update  # noqa: E402

from .models import Delivery, Invoice, Order, OrderEvent, Task  # noqa: E402


class StockError(Exception):
    def __init__(self, product_name: str):
        super().__init__(f"Not enough stock for '{product_name}'")
        self.product_name = product_name


def deduct_stock(db: Session, order: Order) -> None:
    """Subtract an order's quantities from stock, safely.

    Each product is updated with one conditional UPDATE ("only if stock >= quantity"), so two people
    confirming at the same moment can never push stock below zero.
    """
    wanted: dict[int, int] = {}
    for it in order.items:
        wanted[it.product_id] = wanted.get(it.product_id, 0) + it.quantity
    names = {it.product_id: it.product.name for it in order.items}
    for product_id, qty in wanted.items():
        result = db.execute(
            update(Product).where(Product.id == product_id, Product.stock >= qty)
            .values(stock=Product.stock - qty)
        )
        if result.rowcount != 1:
            raise StockError(names[product_id])


def create_draft_invoice(db: Session, order: Order, totals: Totals) -> Invoice:
    from .resolve import today_ist

    invoice = Invoice(
        order_id=order.id,
        invoice_number=f"VL-{today_ist().year}-{order.id:06d}",
        status="draft",
        subtotal_paise=totals.subtotal_paise,
        gst_paise=totals.gst_paise,
        total_paise=totals.total_paise,
    )
    db.add(invoice)
    return invoice


def schedule_delivery(db: Session, order: Order, on: date | None) -> Delivery:
    delivery = Delivery(order_id=order.id, scheduled_date=on, status="scheduled")
    db.add(delivery)
    return delivery


def create_followup_task(db: Session, order: Order, note: str, due: date | None) -> Task:
    task = Task(order_id=order.id, note=note, status="open", due_date=due)
    db.add(task)
    return task


def log_event(db: Session, order_id: int, event_type: str, detail: dict | None = None) -> OrderEvent:
    event = OrderEvent(order_id=order_id, event_type=event_type, detail=detail or {})
    db.add(event)
    return event
