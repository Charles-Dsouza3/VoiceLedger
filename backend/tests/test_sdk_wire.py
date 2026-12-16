"""Runs the real google-genai SDK against a tiny local fake server (no internet, no API key).
Proves our request is built correctly and the SDK's response is parsed by our code.
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

genai = pytest.importorskip("google.genai")

from app import extract  # noqa: E402

REPLY = {
    "intent": "create_order", "customer_text": "ABC Traders", "customer_roman": "ABC Traders",
    "items": [{"product_text": "sugar", "product_roman": "sugar", "quantity": 10,
               "quantity_text": "ten", "unit": "packets"}],
    "deadline_text": "Friday", "deadline_english": "Friday",
}


@pytest.fixture()
def fake_server():
    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            seen["path"] = self.path
            seen.setdefault("paths", []).append(self.path)
            seen["body"] = json.loads(body)
            if "busy-model" in self.path:
                err = json.dumps({"error": {"code": 503, "message": "high demand",
                                            "status": "UNAVAILABLE"}}).encode()
                self.send_response(503)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(err)))
                self.end_headers()
                self.wfile.write(err)
                return
            payload = json.dumps({"candidates": [{
                "content": {"role": "model", "parts": [{"text": json.dumps(REPLY)}]},
                "finishReason": "STOP", "index": 0}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", seen
    server.shutdown()


def test_request_and_response_through_real_sdk(fake_server):
    url, seen = fake_server
    client = genai.Client(api_key="test-key", http_options={"base_url": url})
    r = extract.extract("ten packets of sugar", client=client, model="some-model")

    assert r.extraction.items[0].quantity == 10 and r.attempts == 1
    assert ":generateContent" in seen["path"] and "some-model" in seen["path"]
    body = seen["body"]
    cfg = body["generationConfig"]
    assert cfg["responseMimeType"] == "application/json"
    assert cfg["temperature"] == 0
    assert "responseSchema" in cfg or "responseJsonSchema" in cfg
    assert "systemInstruction" in body
    assert "ten packets of sugar" in json.dumps(body["contents"])


def test_real_503_triggers_fallback_model(fake_server, monkeypatch):
    from google.genai import types

    from app.config import settings

    url, seen = fake_server
    monkeypatch.setattr(settings, "gemini_fallback_model", "good-model")
    client = genai.Client(
        api_key="test-key",
        http_options=types.HttpOptions(
            base_url=url, retry_options=types.HttpRetryOptions(attempts=1)),
    )
    r = extract.extract("ten packets of sugar", client=client, model="busy-model")
    assert r.model == "good-model"
    assert any("busy-model" in p for p in seen["paths"]) and "good-model" in seen["paths"][-1]
