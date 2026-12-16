"""Fill the database with fake products and customers.

Safe to run many times: existing SKUs / customer names are updated, not duplicated.
Run:  python -m app.seed
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import SessionLocal
from .models import Customer, Product
from .seed_data import CUSTOMERS, PRODUCTS


def seed(db: Session) -> tuple[int, int]:
    for sku, name, aliases, unit, rupees, gst, stock in PRODUCTS:
        product = db.scalar(select(Product).where(Product.sku == sku))
        if product is None:
            product = Product(sku=sku)
            db.add(product)
        product.name = name
        product.aliases = [a.lower() for a in aliases]
        product.unit = unit
        product.price_paise = rupees * 100  # rupees -> paise (integer)
        product.gst_percent = gst
        product.stock = stock

    for name, phone, aliases in CUSTOMERS:
        customer = db.scalar(select(Customer).where(Customer.name == name))
        if customer is None:
            customer = Customer(name=name)
            db.add(customer)
        customer.phone = phone
        customer.aliases = [a.lower() for a in aliases]

    db.commit()
    return len(PRODUCTS), len(CUSTOMERS)


if __name__ == "__main__":
    with SessionLocal() as session:
        p, c = seed(session)
    print(f"Seeded {p} products and {c} customers.")
