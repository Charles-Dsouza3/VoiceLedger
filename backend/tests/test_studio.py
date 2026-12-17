from app.asr import recover_counts
from app.train import fit
from app.recognition import local_parse
from app.cloud import cloud_speech
from app.asr import ASRError
import pytest

def test_agreement():
    source="भीस बोरी आटा"
    a="बीस बोरी आटा"
    assert recover_counts(source,[a,a])==a
    assert recover_counts(source,[a,"दस बोरी आटा"])==source
    assert recover_counts("दस बोरी आटा",[a,a])=="दस बोरी आटा"

def test_no_leakage():
    assert not fit([{"id":"hold","split":"test"}],[{"id":"hold"}])["product"]

def test_mixed(db):
    x=local_parse(db,"पटेल होलसेल तीन बोरी आटा और 10 packets of sugar कल तक")
    assert [i.quantity for i in x.items]==[3,10]
    assert x.customer_roman=="Patel Wholesale"
    assert x.deadline_english=="tomorrow"

def test_redaction(monkeypatch,tmp_path):
    import httpx
    f=tmp_path/"clip.wav"
    f.write_bytes(b'abc')
    def fail(*args,**kwargs):
        raise ValueError(kwargs["headers"]["Authorization"])
    monkeypatch.setattr(httpx,"post",fail)
    with pytest.raises(ASRError) as e:
        cloud_speech(f,"hi","secret-value")
    assert "secret-value" not in str(e.value)

def test_server_groq_model(monkeypatch,db,caplog):
    from app import cloud
    from app.workspace import assistant, Request
    from types import SimpleNamespace
    def mock(key,url,timeout):
        assert key=="server-secret"
        def response(**kwargs):
            assert kwargs["model"]=="openai/gpt-oss-120b"
            return SimpleNamespace(text='{"intent":"check_stock","items":[{"product_text":"sugar"}]}')
        return SimpleNamespace(models=SimpleNamespace(generate_content=response))
    monkeypatch.setattr(cloud,"OpenAICompatClient",mock)
    monkeypatch.setenv("GROQ_API_KEY","server-secret")
    with caplog.at_level("INFO"):
        assert assistant(Request(transcript="sugar stock",cloud=True),db)["intent"]=="check_stock"
    assert "credential=server" in caplog.text and "server-secret" not in caplog.text

def test_groq_failure_redacted(monkeypatch):
    from app import cloud
    def fail(*args):
        error=ValueError("private-key")
        error.status_code=401
        raise error
    monkeypatch.setattr(cloud,"OpenAICompatClient",fail)
    with pytest.raises(cloud.GroqFailure,match="Groq rejected the API key") as e:
        cloud.cloud_extract("sugar stock","private-key")
    assert "private-key" not in str(e.value)
