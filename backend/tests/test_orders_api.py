import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db import get_db
from app.main import app
from app.models import AudioJob

DEV = json.loads((Path(__file__).resolve().parents[2] / "eval" / "dev_extractions.json").read_text("utf-8"))


@pytest.fixture()
def client(db):
    engine = db.get_bind()

    def override():
        with Session(engine) as session:
            yield session

    previous = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override
    c = TestClient(app)
    yield c
    if previous is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = previous


def make_draft(client, extraction):
    with Session(client_engine(client)) as s:
        job = AudioJob(filename="a.ogg", status="extracted", transcript="t",
                       raw_extraction={"extraction": extraction, "attempts": 1, "model": "m"})
        s.add(job)
        s.commit()
        job_id = job.id
    r = client.post(f"/audio-jobs/{job_id}/draft")
    assert r.status_code == 200, r.text
    return r.json()


def client_engine(client):
    gen = app.dependency_overrides[get_db]()
    session = next(gen)
    engine = session.get_bind()
    session.close()
    return engine


def test_full_flow_draft_view_confirm(client):
    d = make_draft(client, DEV[0]["extraction"])
    oid = d["order_id"]
    r = client.post(f"/orders/{oid}/confirm")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "confirmed" and body["invoice"]["total_paise"] == 1_350_300
    assert body["delivery"]["status"] == "scheduled" and body["flags"] == []
    listed = client.get("/orders", params={"status": "confirmed"}).json()
    assert [o["order_id"] for o in listed] == [oid]
    events = client.get(f"/orders/{oid}/events").json()
    assert [e["event"] for e in events] == ["drafted", "confirmed"]


def test_confirm_blocked_returns_409_with_the_reasons(client):
    oid = make_draft(client, DEV[1]["extraction"])["order_id"]
    r = client.post(f"/orders/{oid}/confirm")
    assert r.status_code == 409
    detail = r.json()["detail"]
    assert {f["code"] for f in detail["flags"]} == {"PRODUCT_AMBIGUOUS", "QUANTITY_MISSING"}
    assert client.get(f"/orders/{oid}").json()["status"] == "draft"


def test_patch_then_confirm(client):
    oid = make_draft(client, DEV[1]["extraction"])["order_id"]
    r = client.patch(f"/orders/{oid}", json={"add_items": [
        {"sku": "OIL-SUN-1", "quantity": 2, "spoken_text": "oil", "resolves_item_index": 1}]})
    assert r.status_code == 200 and r.json()["blocked"] is False and len(r.json()["items"]) == 3
    r = client.post(f"/orders/{oid}/confirm", json={"acknowledge_yellow": True})
    assert r.status_code == 200 and r.json()["status"] == "confirmed"


def test_bad_patches_return_422_with_a_message(client):
    oid = make_draft(client, DEV[0]["extraction"])["order_id"]
    r = client.patch(f"/orders/{oid}", json={"add_items": [{"sku": "NOPE", "quantity": 1}]})
    assert r.status_code == 422 and "Unknown product" in r.json()["detail"]["message"]
    assert client.patch(f"/orders/{oid}", json={}).status_code == 422
    assert client.patch(f"/orders/{oid}", json={"deadline": "2020-01-01"}).status_code == 422
    assert client.patch(f"/orders/{oid}", json={"add_items": [{"sku": "SUGAR-1", "quantity": 0}]}).status_code == 422
    assert client.patch("/orders/999", json={"customer_id": None}).status_code == 404


def test_clear_deadline_with_null(client):
    oid = make_draft(client, DEV[0]["extraction"])["order_id"]
    body = client.patch(f"/orders/{oid}", json={"deadline": None}).json()
    assert body["deadline"] is None and [f["code"] for f in body["flags"]] == ["DEADLINE_MISSING"]


def test_yellow_needs_acknowledgement(client):
    ex = json.loads(json.dumps(DEV[0]["extraction"]))
    ex["items"][1].update(quantity=24, quantity_text="chaubis")
    oid = make_draft(client, ex)["order_id"]
    r = client.post(f"/orders/{oid}/confirm")
    assert r.status_code == 409 and r.json()["detail"]["flags"][0]["code"] == "QUANTITY_UNVERIFIED"
    assert client.post(f"/orders/{oid}/confirm", json={"acknowledge_yellow": True}).status_code == 200


def test_reject_flow(client):
    oid = make_draft(client, DEV[0]["extraction"])["order_id"]
    r = client.post(f"/orders/{oid}/reject", json={"reason": "customer cancelled"})
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    assert client.post(f"/orders/{oid}/confirm").status_code == 409
    assert client.post(f"/orders/{oid}/reject").status_code == 409
    assert client.get("/orders/999/events").status_code == 404
