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
    c.engine = engine
    yield c
    if previous is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = previous


def add_job(client, extraction=None):
    with Session(client.engine) as s:
        job = AudioJob(filename="a.ogg", status="extracted", transcript="t",
                       raw_extraction={"extraction": extraction, "attempts": 1, "model": "m"} if extraction else None)
        s.add(job)
        s.commit()
        return job.id


def test_draft_from_job_and_view(client):
    job_id = add_job(client, DEV[0]["extraction"])
    r = client.post(f"/audio-jobs/{job_id}/draft")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "draft" and body["job_status"] == "drafted" and body["blocked"] is False
    assert body["totals"]["total_paise"] == 1_350_300 and len(body["items"]) == 2
    got = client.get(f"/orders/{body['order_id']}").json()
    assert got["totals"] == body["totals"] and got["customer"]["name"] == "ABC Traders"


def test_flags_are_returned_for_a_messy_order(client):
    job_id = add_job(client, DEV[1]["extraction"])
    body = client.post(f"/audio-jobs/{job_id}/draft").json()
    assert body["blocked"] is True
    assert {f["code"] for f in body["flags"]} == {"PRODUCT_AMBIGUOUS", "QUANTITY_MISSING"}


def test_second_draft_for_same_job_is_refused(client):
    job_id = add_job(client, DEV[0]["extraction"])
    assert client.post(f"/audio-jobs/{job_id}/draft").status_code == 200
    assert client.post(f"/audio-jobs/{job_id}/draft").status_code == 409


def test_quote_does_not_create_an_order(client):
    job_id = add_job(client, DEV[3]["extraction"])
    body = client.post(f"/audio-jobs/{job_id}/draft").json()
    assert body["order_id"] is None and body["job_status"] == "answered"
    assert body["plan"]["flags"][0]["code"] == "PRODUCT_AMBIGUOUS"


def test_errors(client):
    assert client.post("/audio-jobs/999/draft").status_code == 404
    assert client.post(f"/audio-jobs/{add_job(client)}/draft").status_code == 400
    assert client.get("/orders/999").status_code == 404
