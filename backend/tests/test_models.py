import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import Base
from app.models import Order, OrderItem, Product
from app.seed import seed


@pytest.fixture()
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def test_seed_is_idempotent(db):
    first = seed(db)
    count_1 = len(db.scalars(select(Product)).all())
    seed(db)
    count_2 = len(db.scalars(select(Product)).all())
    assert first[0] == count_1 == count_2


def test_prices_are_integer_paise(db):
    seed(db)
    rice = db.scalar(select(Product).where(Product.sku == "RICE-BAS-5"))
    assert rice.price_paise == 62000
    assert isinstance(rice.price_paise, int)


def test_negative_stock_is_rejected(db):
    db.add(Product(sku="X", name="Bad", aliases=[], price_paise=100, stock=-1))
    with pytest.raises(IntegrityError):
        db.commit()


def test_invalid_order_status_is_rejected(db):
    db.add(Order(status="approved-by-ai"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_order_with_items(db):
    seed(db)
    rice = db.scalar(select(Product).where(Product.sku == "RICE-BAS-5"))
    order = Order(status="draft")
    order.items.append(
        OrderItem(product_id=rice.id, quantity=20, unit_price_paise=rice.price_paise)
    )
    db.add(order)
    db.commit()
    assert order.id is not None
    assert order.items[0].quantity == 20


def test_zero_quantity_is_rejected(db):
    seed(db)
    rice = db.scalar(select(Product).where(Product.sku == "RICE-BAS-5"))
    order = Order(status="draft")
    order.items.append(OrderItem(product_id=rice.id, quantity=0, unit_price_paise=100))
    db.add(order)
    with pytest.raises(IntegrityError):
        db.commit()
