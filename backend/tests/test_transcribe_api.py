import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import asr
from app.config import settings
from app.db import Base, get_db
from app.main import app
from app.models import AudioJob
from app.seed import seed


@pytest.fixture()
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        seed(s)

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


def ok_result(text="20 peti basmati chawal"):
    return asr.TranscriptResult(text=text, language="hi", language_probability=0.9,
                                audio_seconds=3.0, processing_seconds=1.0, model="small", segments=[])


def test_transcribe_success_and_audio_deleted(client, monkeypatch):
    seen = {}

    def fake(path, hint_terms=None, language=None, model_size=None):
        seen["path"] = path
        seen["exists_during"] = os.path.exists(path)
        seen["hints"] = hint_terms
        return ok_result()

    monkeypatch.setattr(asr, "transcribe", fake)
    r = client.post("/transcribe", files={"file": ("order.ogg", b"fake-audio-bytes")})
    assert r.status_code == 200
    body = r.json()
    assert body["transcript"] == "20 peti basmati chawal" and body["status"] == "transcribed"
    assert seen["exists_during"] is True
    assert not os.path.exists(seen["path"])          # deleted after processing
    assert seen["hints"] is None                     # hints are off by default
    with Session(client.engine) as s:
        assert s.get(AudioJob, body["job_id"]).transcript == "20 peti basmati chawal"


def test_empty_transcript_marked_no_speech(client, monkeypatch):
    monkeypatch.setattr(asr, "transcribe", lambda *a, **k: ok_result(text=""))
    r = client.post("/transcribe", files={"file": ("quiet.wav", b"x")})
    assert r.json()["status"] == "no_speech"


def test_bad_extension_rejected(client):
    r = client.post("/transcribe", files={"file": ("virus.exe", b"x")})
    assert r.status_code == 400


def test_empty_file_rejected(client):
    r = client.post("/transcribe", files={"file": ("a.wav", b"")})
    assert r.status_code == 400


def test_too_large_rejected(client, monkeypatch):
    monkeypatch.setattr(settings, "max_upload_mb", 0)
    r = client.post("/transcribe", files={"file": ("a.wav", b"x")})
    assert r.status_code == 413


def test_asr_error_marks_job_failed(client, monkeypatch):
    def boom(*a, **k):
        raise asr.ASRError("Could not read this audio file")

    monkeypatch.setattr(asr, "transcribe", boom)
    r = client.post("/transcribe", files={"file": ("a.mp3", b"x")})
    assert r.status_code == 422
    with Session(client.engine) as s:
        job = s.query(AudioJob).one()
        assert job.status == "failed" and "Could not read" in job.error


def test_get_job_404(client):
    assert client.get("/audio-jobs/999").status_code == 404


def test_hints_sent_only_when_enabled(client, monkeypatch):
    seen = {}

    def fake(path, hint_terms=None, language=None, model_size=None):
        seen["hints"] = hint_terms
        return ok_result()

    monkeypatch.setattr(asr, "transcribe", fake)
    monkeypatch.setattr(settings, "use_asr_hint", True)
    client.post("/transcribe", files={"file": ("order.ogg", b"x")})
    assert "Basmati Rice 5kg" in seen["hints"]
