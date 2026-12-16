"""Runs the real `openai` library against a tiny local fake server (no internet, no key)."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

pytest.importorskip("openai")

from app import extract  # noqa: E402
from app.config import settings  # noqa: E402

REPLY = {
    "intent": "create_order", "customer_text": "ABC Traders", "customer_roman": "ABC Traders",
    "items": [{"product_text": "sugar", "product_roman": "sugar", "quantity": 10,
               "quantity_text": "ten", "unit": "packets"}],
    "deadline_text": "Friday", "deadline_english": "Friday",
}


@pytest.fixture()
def server():
    seen = {"requests": []}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen["requests"].append((self.path, self.headers.get("Authorization"), body))
            if body["model"] == "busy-model":
                data, code = json.dumps({"error": {"message": "overloaded", "type": "server_error"}}).encode(), 503
            else:
                fenced = "```json\n" + json.dumps(REPLY) + "\n```" if body["model"] == "fenced-model" else json.dumps(REPLY)
                data, code = json.dumps({
                    "id": "x", "object": "chat.completion", "created": 0, "model": body["model"],
                    "choices": [{"index": 0, "finish_reason": "stop",
                                 "message": {"role": "assistant", "content": fenced}}]}).encode(), 200
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}/v1", seen
    srv.shutdown()


def use_provider(monkeypatch, url, model="good-model", fallback="", mode="json_object"):
    monkeypatch.setattr(settings, "llm_provider", "openai_compatible")
    monkeypatch.setattr(settings, "llm_api_key", "test-key")
    monkeypatch.setattr(settings, "llm_base_url", url)
    monkeypatch.setattr(settings, "llm_model", model)
    monkeypatch.setattr(settings, "llm_fallback_model", fallback)
    monkeypatch.setattr(settings, "llm_json_mode", mode)


def test_extraction_through_real_openai_sdk(server, monkeypatch):
    url, seen = server
    use_provider(monkeypatch, url)
    r = extract.extract("ten packets of sugar")
    assert r.extraction.items[0].quantity == 10 and r.model == "good-model"
    path, auth, body = seen["requests"][0]
    assert path.endswith("/chat/completions") and auth == "Bearer test-key"
    assert body["temperature"] == 0 and body["response_format"] == {"type": "json_object"}
    assert body["messages"][0]["role"] == "system" and "JSON schema" in body["messages"][0]["content"]
    assert "ten packets of sugar" in body["messages"][1]["content"]


def test_json_schema_mode_sends_schema(server, monkeypatch):
    url, seen = server
    use_provider(monkeypatch, url, mode="json_schema")
    extract.extract("ten packets of sugar")
    rf = seen["requests"][0][2]["response_format"]
    assert rf["type"] == "json_schema" and "properties" in rf["json_schema"]["schema"]


def test_code_fenced_json_is_accepted(server, monkeypatch):
    url, _ = server
    use_provider(monkeypatch, url, model="fenced-model")
    assert extract.extract("ten packets of sugar").extraction.intent == "create_order"


def test_503_falls_back_to_second_model(server, monkeypatch):
    url, seen = server
    use_provider(monkeypatch, url, model="busy-model", fallback="good-model")
    r = extract.extract("ten packets of sugar")
    assert r.model == "good-model"
    assert seen["requests"][-1][2]["model"] == "good-model"


def test_missing_settings_reported(monkeypatch):
    use_provider(monkeypatch, "", model="")
    with pytest.raises(extract.ExtractionFailed) as e:
        extract.extract("ten packets of sugar")
    assert e.value.kind == "config" and "LLM_BASE_URL" in str(e.value) and "LLM_MODEL" in str(e.value)
