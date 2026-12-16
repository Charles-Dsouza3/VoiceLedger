import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app import extract
from app.config import settings
from app.schemas import Extraction, SpokenItem

GOOD = {
    "intent": "create_order",
    "customer_text": "ABC Traders",
    "customer_roman": "ABC Traders",
    "items": [{"product_text": "basmati rice", "product_roman": "basmati rice",
               "quantity": 20, "quantity_text": "twenty", "unit": "bags"}],
    "deadline_text": "Friday",
    "deadline_english": "Friday",
}


class FakeClient:
    """Returns the queued replies one by one. A reply can be a str, None, or an Exception."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.prompts = []
        self.models = self

    def generate_content(self, model, contents, config):
        self.prompts.append(contents)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return SimpleNamespace(text=r)


def test_valid_first_try():
    c = FakeClient(json.dumps(GOOD))
    r = extract.extract("Hello this is ABC Traders", client=c)
    assert r.attempts == 1
    assert r.extraction.items[0].quantity == 20
    assert r.extraction.deadline_english == "Friday"


def test_retry_after_invalid_json_then_success():
    c = FakeClient("not json at all", json.dumps(GOOD))
    r = extract.extract("order please", client=c)
    assert r.attempts == 2
    assert "previous answer was invalid" in c.prompts[1]


def test_retry_after_schema_violation():
    bad = dict(GOOD, intent="buy_everything")
    c = FakeClient(json.dumps(bad), json.dumps(GOOD))
    assert extract.extract("order please", client=c).attempts == 2


def test_fails_after_two_bad_outputs():
    c = FakeClient("nope", "still nope")
    with pytest.raises(extract.ExtractionFailed) as e:
        extract.extract("order please", client=c)
    assert e.value.kind == "invalid" and e.value.attempts == 2


def test_empty_model_reply_counts_as_invalid():
    c = FakeClient(None, json.dumps(GOOD))
    assert extract.extract("order please", client=c).attempts == 2


def test_api_error_is_reported_not_retried():
    c = FakeClient(RuntimeError("404 model not found"))
    with pytest.raises(extract.ExtractionFailed) as e:
        extract.extract("order please", client=c)
    assert e.value.kind == "api" and "404" in str(e.value)
    assert len(c.prompts) == 1


def test_missing_api_key(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "")
    with pytest.raises(extract.ExtractionFailed) as e:
        extract.extract("order please")
    assert e.value.kind == "config"


def test_empty_and_huge_transcripts_rejected():
    with pytest.raises(extract.ExtractionFailed):
        extract.extract("   ", client=FakeClient())
    with pytest.raises(extract.ExtractionFailed):
        extract.extract("x" * 6000, client=FakeClient())


def test_prompt_examples_match_schema():
    for _, example in extract.EXAMPLES:
        Extraction.model_validate(example)


def test_schema_rejects_bad_quantities():
    for bad in (0, -5, 10**7):
        with pytest.raises(ValidationError):
            SpokenItem(product_text="atta", quantity=bad)
    assert SpokenItem(product_text="atta", quantity=None).quantity is None


def test_schema_rejects_unknown_intent_and_blank_product():
    with pytest.raises(ValidationError):
        Extraction(intent="delete_database")
    with pytest.raises(ValidationError):
        SpokenItem(product_text="   ")


def test_devanagari_survives_round_trip():
    data = dict(GOOD, customer_text="पटेल होल सेल")
    c = FakeClient(json.dumps(data, ensure_ascii=False))
    assert extract.extract("पटेल होल सेल", client=c).extraction.customer_text == "पटेल होल सेल"


def test_env_file_is_looked_up_in_project_root():
    from app.config import ROOT_DIR

    assert (ROOT_DIR / ".env.example").exists(), "ROOT_DIR must be the project folder that holds .env"


class CodedError(Exception):
    def __init__(self, code):
        super().__init__(f"{code} error")
        self.code = code


class ModelAwareClient:
    """Fails for the 'busy' model, answers for any other."""

    def __init__(self, busy_model, code=503):
        self.busy_model, self.code, self.used = busy_model, code, []
        self.models = self

    def generate_content(self, model, contents, config):
        self.used.append(model)
        if model == self.busy_model:
            raise CodedError(self.code)
        return SimpleNamespace(text=json.dumps(GOOD))


def test_falls_back_when_main_model_overloaded(monkeypatch):
    monkeypatch.setattr(settings, "gemini_fallback_model", "backup-model")
    c = ModelAwareClient(busy_model="main-model")
    r = extract.extract("order please", client=c, model="main-model")
    assert c.used == ["main-model", "backup-model"]
    assert r.model == "backup-model" and r.attempts == 1


def test_no_fallback_configured_gives_friendly_error(monkeypatch):
    monkeypatch.setattr(settings, "gemini_fallback_model", "")
    c = ModelAwareClient(busy_model="main-model")
    with pytest.raises(extract.ExtractionFailed) as e:
        extract.extract("order please", client=c, model="main-model")
    assert e.value.kind == "api" and "busy" in str(e.value)


def test_non_transient_error_does_not_fall_back(monkeypatch):
    monkeypatch.setattr(settings, "gemini_fallback_model", "backup-model")
    c = ModelAwareClient(busy_model="main-model", code=404)
    with pytest.raises(extract.ExtractionFailed):
        extract.extract("order please", client=c, model="main-model")
    assert c.used == ["main-model"]


def test_get_client_builds_with_timeout(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")
    assert extract._get_client() is not None


def test_quantity_without_its_number_words_is_rejected():
    with pytest.raises(ValidationError):
        SpokenItem(product_text="soap", quantity=2, quantity_text=None, unit="dozen")
    with pytest.raises(ValidationError):
        SpokenItem(product_text="soap", quantity=2, quantity_text="  ")
    ok = SpokenItem(product_text="soap", quantity=2, quantity_text="do", unit="dozen")
    assert ok.quantity == 2


def test_size_text_is_optional_and_kept():
    item = SpokenItem(product_text="rice", quantity=20, quantity_text="20", size_text="5kg")
    assert item.size_text == "5kg"
    assert SpokenItem(product_text="rice").size_text is None


def test_model_reply_with_unexplained_quantity_triggers_retry():
    bad = json.loads(json.dumps(GOOD))
    bad["items"][0]["quantity_text"] = None   # number with no words behind it
    c = FakeClient(json.dumps(bad), json.dumps(GOOD))
    r = extract.extract("order please", client=c)
    assert r.attempts == 2 and "quantity_text" in c.prompts[1]
