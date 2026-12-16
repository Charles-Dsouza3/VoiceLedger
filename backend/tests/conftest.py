import pytest

from app.config import settings


@pytest.fixture(autouse=True)
def isolate_settings(monkeypatch):
    """Tests must never depend on (or use the keys in) your real .env file."""
    defaults = {
        "llm_provider": "gemini",
        "llm_api_key": "",
        "llm_base_url": "",
        "llm_model": "",
        "llm_fallback_model": "",
        "llm_json_mode": "json_object",
        "gemini_api_key": "",
        "gemini_model": "test-model",
        "gemini_fallback_model": "",
        "gemini_timeout_seconds": 60,
        "use_asr_hint": False,
    }
    for name, value in defaults.items():
        monkeypatch.setattr(settings, name, value)


@pytest.fixture()
def db():
    """A throw-away in-memory database with the seeded catalogue."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool

    from app.db import Base
    from app.seed import seed

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        seed(session)
        yield session
