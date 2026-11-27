"""
GeminiLLM against the REAL google-genai SDK with a fake network transport: no key, no network.
Checks the HTTP requests the SDK would actually send (model path, key header, system instruction,
inline images, JSON mode, no sampling parameters) and how replies and failures are handled.
"""
import sys, os, json, base64
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import httpx
import pytest
from google.genai import types

from app.llm.base import ImagePart, get_llm
from app.llm.plugins.gemini_llm import GeminiLLM


def _ok(text="hello"):
    return httpx.Response(200, json={"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}, "finishReason": "STOP"}]})


class Net:
    """A scripted network: records requests, answers from a queue (callables or Responses)."""

    def __init__(self, *replies):
        self.requests: list[httpx.Request] = []
        self.replies = list(replies) or [_ok()]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        r = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        return r(request) if callable(r) else r

    def body(self, i=-1):
        return json.loads(self.requests[i].content)


@pytest.fixture
def gemini(monkeypatch):
    monkeypatch.setattr("app.core.config.settings.gemini_api_key", "test-key")
    monkeypatch.setattr("app.core.config.settings.gemini_model", "gemini-3.8-flash")
    sleeps: list[float] = []

    def build(net: Net) -> GeminiLLM:
        opts = types.HttpOptions(httpx_client=httpx.Client(transport=httpx.MockTransport(net)))
        return GeminiLLM(http_options=opts, sleep=sleeps.append)
    build.sleeps = sleeps
    return build


class TestRequests:
    def test_chat_request_shape(self, gemini):
        net = Net()
        assert gemini(net).chat("You are terse.", "Say hi.", max_tokens=500, temperature=0.9) == "hello"
        req = net.requests[0]
        assert req.url.path.endswith("/models/gemini-3.8-flash:generateContent")
        assert req.headers["x-goog-api-key"] == "test-key"
        body = net.body()
        assert body["systemInstruction"]["parts"][0]["text"] == "You are terse."
        assert body["contents"][0]["parts"][0]["text"] == "Say hi."
        gen = body["generationConfig"]
        assert gen["maxOutputTokens"] == 500 + 2048                       # room for reasoning tokens
        assert gen["thinkingConfig"]["thinking_level"] == "LOW"
        assert "temperature" not in gen and "topP" not in gen and "topK" not in gen   # rejected by Gemini 3.x

    def test_model_comes_from_settings(self, gemini, monkeypatch):
        monkeypatch.setattr("app.core.config.settings.gemini_model", "gemini-3.8-flash-lite")
        net = Net()
        GeminiLLM(http_options=types.HttpOptions(httpx_client=httpx.Client(transport=httpx.MockTransport(net)))).chat("s", "u")
        assert "/models/gemini-3.8-flash-lite:generateContent" in net.requests[0].url.path

    def test_images_are_sent_inline_at_high_resolution(self, gemini):
        net = Net(_ok('{"entries": []}'))
        png = b"\x89PNG-fake-bytes"
        out = gemini(net).chat_with_images("sys", "Read this page.", [ImagePart(png, "image/png"), ImagePart(b"jpegbytes", "image/jpeg")], json_output=True)
        assert out == '{"entries": []}'
        parts = net.body()["contents"][0]["parts"]
        assert parts[0]["inlineData"] == {"mime_type": "image/png", "data": base64.b64encode(png).decode()}
        assert parts[0]["mediaResolution"] == {"level": "MEDIA_RESOLUTION_HIGH"}
        assert parts[1]["inlineData"]["mime_type"] == "image/jpeg"
        assert parts[-1]["text"] == "Read this page."                      # images first, then the instruction
        assert net.body()["generationConfig"]["responseMimeType"] == "application/json"

    def test_json_mode_is_off_unless_asked(self, gemini):
        net = Net()
        gemini(net).chat_with_images("s", "u", [ImagePart(b"x")])
        assert "responseMimeType" not in net.body()["generationConfig"]

    def test_embeddings_are_batched_and_use_the_embedding_model(self, gemini):
        seen = []

        def reply(request):
            body = json.loads(request.content)
            reqs = body.get("requests") or [body]
            seen.append((request.url.path, len(reqs)))
            return httpx.Response(200, json={"embeddings": [{"values": [float(len(r.get("content", {}).get("parts", [{}])[0].get("text", ""))), 1.0]} for r in reqs]})
        vectors = gemini(Net(reply)).embed([f"text {i}" for i in range(150)])
        assert len(vectors) == 150 and vectors[0][1] == 1.0
        assert [n for _, n in seen] == [100, 50]                               # split at the 100-text limit
        assert all("gemini-embedding-001" in path for path, _ in seen)


class TestFailures:
    def test_transient_errors_are_retried_with_backoff(self, gemini):
        net = Net(httpx.Response(429, json={"error": {"code": 429, "message": "slow down", "status": "RESOURCE_EXHAUSTED"}}),
                  httpx.Response(503, json={"error": {"code": 503, "message": "busy", "status": "UNAVAILABLE"}}),
                  _ok("finally"))
        assert gemini(net).chat("s", "u") == "finally"
        assert len(net.requests) == 3 and gemini.sleeps == [2, 4]

    def test_persistent_rate_limit_becomes_a_readable_error(self, gemini):
        net = Net(httpx.Response(429, json={"error": {"code": 429, "message": "quota exceeded", "status": "RESOURCE_EXHAUSTED"}}))
        with pytest.raises(RuntimeError, match=r"HTTP 429.*quota exceeded"):
            gemini(net).chat("s", "u")
        assert len(net.requests) == 3

    def test_client_errors_are_not_retried(self, gemini):
        net = Net(httpx.Response(400, json={"error": {"code": 400, "message": "API key not valid", "status": "INVALID_ARGUMENT"}}))
        with pytest.raises(RuntimeError, match=r"HTTP 400.*API key not valid"):
            gemini(net).chat("s", "u")
        assert len(net.requests) == 1 and gemini.sleeps == []

    def test_empty_reply_is_an_error_not_an_empty_string(self, gemini):
        net = Net(httpx.Response(200, json={"candidates": [{"content": {"parts": []}, "finishReason": "SAFETY"}]}))
        with pytest.raises(RuntimeError, match="no text"):
            gemini(net).chat("s", "u")

    def test_missing_api_key_is_explained(self, monkeypatch):
        monkeypatch.setattr("app.core.config.settings.gemini_api_key", "")
        with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
            GeminiLLM().chat("s", "u")


def test_registry_loads_the_plugin_and_reports_capabilities():
    llm = get_llm("gemini")
    assert isinstance(llm, GeminiLLM) and llm.supports_vision() and llm.supports_embeddings()
