from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db import Base, get_db
from app.main import app
from app.seed import seed

engine = create_engine(
    "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
)
Base.metadata.create_all(engine)
with Session(engine) as s:
    seed(s)


def override_db():
    with Session(engine) as session:
        yield session


app.dependency_overrides[get_db] = override_db
client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.json()["products"] >= 30


def test_products_list_and_detail():
    r = client.get("/products")
    assert r.status_code == 200 and len(r.json()) >= 30
    r = client.get("/products/RICE-BAS-5")
    assert r.json()["price_paise"] == 62000


def test_unknown_product_404():
    assert client.get("/products/NOPE").status_code == 404
