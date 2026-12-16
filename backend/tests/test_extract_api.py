import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import extract as extractor
from app.db import Base, get_db
from app.main import app
from app.models import AudioJob
from app.schemas import Extraction


@pytest.fixture()
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)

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


def good_result():
    return extractor.ExtractionResult(Extraction(intent="check_stock"), attempts=1, model="m")


def add_job(client, transcript):
    with Session(client.engine) as s:
        job = AudioJob(filename="a.ogg", status="transcribed", transcript=transcript)
        s.add(job)
        s.commit()
        return job.id


def test_extract_text_ok(client, monkeypatch):
    monkeypatch.setattr(extractor, "extract", lambda t, **k: good_result())
    r = client.post("/extract-text", json={"transcript": "stock hai kya"})
    assert r.status_code == 200 and r.json()["extraction"]["intent"] == "check_stock"


def test_extract_text_rejects_empty(client):
    assert client.post("/extract-text", json={"transcript": ""}).status_code == 422


def test_extract_job_stores_result(client, monkeypatch):
    monkeypatch.setattr(extractor, "extract", lambda t, **k: good_result())
    job_id = add_job(client, "stock hai kya")
    r = client.post(f"/audio-jobs/{job_id}/extract")
    assert r.status_code == 200 and r.json()["status"] == "extracted"
    with Session(client.engine) as s:
        job = s.get(AudioJob, job_id)
        assert job.raw_extraction["attempts"] == 1 and job.status == "extracted"


def test_extract_job_without_transcript(client):
    job_id = add_job(client, None)
    assert client.post(f"/audio-jobs/{job_id}/extract").status_code == 400


def test_extract_job_unknown(client):
    assert client.post("/audio-jobs/999/extract").status_code == 404


@pytest.mark.parametrize("kind,code", [("config", 503), ("api", 502), ("invalid", 422)])
def test_failures_map_to_status_codes_and_review(client, monkeypatch, kind, code):
    def boom(t, **k):
        raise extractor.ExtractionFailed("bad", kind=kind, attempts=2)

    monkeypatch.setattr(extractor, "extract", boom)
    job_id = add_job(client, "something")
    assert client.post(f"/audio-jobs/{job_id}/extract").status_code == code
    with Session(client.engine) as s:
        assert s.get(AudioJob, job_id).status == "needs_manual_review"
