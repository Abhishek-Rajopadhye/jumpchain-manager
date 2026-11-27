"""
Request-shape tests for the Claude and Ollama vision calls (`chat_with_images`).
`httpx.post` is replaced inside each plugin module, so nothing touches the network.
"""
import sys, os, base64
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import httpx
import pytest

from app.llm.base import ImagePart
from app.llm.plugins import claude_llm, ollama_llm

PNG = b"\x89PNG\r\n\x1a\nfake-bytes-1"
JPG = b"\xff\xd8\xff\xe0fake-bytes-2"
IMAGES = [ImagePart(PNG, "image/png"), ImagePart(JPG, "image/jpeg")]


class FakeResp:
    def __init__(self, payload=None, status=200, text=""):
        self._payload, self.status_code, self.text = payload or {}, status, text

    def raise_for_status(self):
        if self.status_code >= 400:
            req = httpx.Request("POST", "http://x")
            raise httpx.HTTPStatusError("boom", request=req, response=httpx.Response(self.status_code, request=req, text=self.text))

    def json(self):
        return self._payload


def capture(monkeypatch, module, resp):
    seen = {}

    def fake_post(url, **kw):
        seen.update(url=url, **kw)
        if isinstance(resp, Exception):
            raise resp
        return resp
    monkeypatch.setattr(module.httpx, "post", fake_post)
    return seen


# ── Claude ────────────────────────────────────────────────────────────────────

class TestClaudeVision:
    @pytest.fixture
    def llm(self, monkeypatch):
        monkeypatch.setattr(claude_llm.settings, "anthropic_api_key", "sk-test")
        return claude_llm.ClaudeLLM()

    def test_supports_vision_but_not_embeddings(self, llm):
        assert llm.supports_vision() and not llm.supports_embeddings()

    def test_request_has_base64_image_blocks_before_the_text(self, llm, monkeypatch):
        seen = capture(monkeypatch, claude_llm, FakeResp({"content": [{"type": "text", "text": " {\"entries\": []} "}]}))
        out = llm.chat_with_images("SYS", "read this", IMAGES, max_tokens=777, json_output=True)
        assert out == '{"entries": []}'
        assert seen["url"] == claude_llm.ANTHROPIC_API_URL
        assert seen["headers"]["x-api-key"] == "sk-test" and seen["headers"]["anthropic-version"] == claude_llm.ANTHROPIC_VERSION
        body = seen["json"]
        assert body["model"] == llm.model and body["max_tokens"] == 777 and body["system"] == "SYS"
        blocks = body["messages"][0]["content"]
        assert [b["type"] for b in blocks] == ["image", "image", "text"]
        assert blocks[0]["source"] == {"type": "base64", "media_type": "image/png", "data": base64.b64encode(PNG).decode()}
        assert blocks[1]["source"]["media_type"] == "image/jpeg"
        assert blocks[2]["text"] == "read this"

    def test_missing_key_is_a_clear_error_and_sends_nothing(self, monkeypatch):
        monkeypatch.setattr(claude_llm.settings, "anthropic_api_key", "")
        seen = capture(monkeypatch, claude_llm, FakeResp())
        with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
            claude_llm.ClaudeLLM().chat_with_images("s", "u", IMAGES)
        assert seen == {}

    def test_http_error_is_mapped_with_status_and_body(self, llm, monkeypatch):
        capture(monkeypatch, claude_llm, FakeResp(status=429, text="rate limited"))
        with pytest.raises(RuntimeError, match=r"Claude API error 429: rate limited"):
            llm.chat_with_images("s", "u", IMAGES)

    def test_transport_failure_is_mapped(self, llm, monkeypatch):
        capture(monkeypatch, claude_llm, httpx.ConnectError("down"))
        with pytest.raises(RuntimeError, match="Claude image request failed"):
            llm.chat_with_images("s", "u", IMAGES)

    def test_only_text_blocks_are_returned(self, llm, monkeypatch):
        capture(monkeypatch, claude_llm, FakeResp({"content": [{"type": "thinking", "text": "no"}, {"type": "text", "text": "a"}, {"type": "text", "text": "b"}]}))
        assert llm.chat_with_images("s", "u", IMAGES) == "ab"


# ── Ollama ────────────────────────────────────────────────────────────────────

class TestOllamaVision:
    @pytest.fixture
    def llm(self, monkeypatch):
        monkeypatch.setattr(ollama_llm.settings, "ollama_vision_model", "vision-test")
        monkeypatch.setattr(ollama_llm.settings, "ollama_base_url", "http://ollama.test:11434/")
        return ollama_llm.OllamaLLM()

    def test_supports_vision(self, llm):
        assert llm.supports_vision()

    def test_request_uses_the_vision_model_and_base64_images_on_the_user_message(self, llm, monkeypatch):
        seen = capture(monkeypatch, ollama_llm, FakeResp({"message": {"content": " hi "}}))
        assert llm.chat_with_images("SYS", "read", IMAGES, max_tokens=321) == "hi"
        assert seen["url"] == "http://ollama.test:11434/api/chat"
        body = seen["json"]
        assert body["model"] == "vision-test" and body["stream"] is False
        assert body["options"] == {"temperature": 0, "num_predict": 321}
        sys_msg, user_msg = body["messages"]
        assert sys_msg == {"role": "system", "content": "SYS"}
        assert user_msg["content"] == "read"
        assert user_msg["images"] == [base64.b64encode(PNG).decode(), base64.b64encode(JPG).decode()]
        assert "format" not in body

    def test_json_mode_sets_format_json(self, llm, monkeypatch):
        seen = capture(monkeypatch, ollama_llm, FakeResp({"message": {"content": "{}"}}))
        llm.chat_with_images("s", "u", IMAGES, json_output=True)
        assert seen["json"]["format"] == "json"

    def test_connection_error_message(self, llm, monkeypatch):
        capture(monkeypatch, ollama_llm, httpx.ConnectError("refused"))
        with pytest.raises(RuntimeError, match="Could not connect to Ollama at http://ollama.test:11434"):
            llm.chat_with_images("s", "u", IMAGES)

    def test_http_error_names_the_vision_model(self, llm, monkeypatch):
        capture(monkeypatch, ollama_llm, FakeResp(status=400, text="model does not support images"))
        with pytest.raises(RuntimeError) as exc:
            llm.chat_with_images("s", "u", IMAGES)
        assert "400" in str(exc.value) and "vision-test" in str(exc.value) and "does not support images" in str(exc.value)

    def test_other_failures_are_wrapped(self, llm, monkeypatch):
        capture(monkeypatch, ollama_llm, ValueError("weird"))
        with pytest.raises(RuntimeError, match="Ollama image request failed: weird"):
            llm.chat_with_images("s", "u", IMAGES)


# ── Ollama embeddings ─────────────────────────────────────────────────────────

class TestOllamaEmbeddings:
    @pytest.fixture
    def llm(self, monkeypatch):
        monkeypatch.setattr(ollama_llm.settings, "ollama_embed_model", "embed-test")
        monkeypatch.setattr(ollama_llm.settings, "ollama_base_url", "http://ollama.test:11434")
        return ollama_llm.OllamaLLM()

    @staticmethod
    def route(monkeypatch, handler):
        calls = []

        def fake_post(url, **kw):
            calls.append((url, kw.get("json")))
            return handler(url, kw.get("json"))
        monkeypatch.setattr(ollama_llm.httpx, "post", fake_post)
        return calls

    def test_uses_the_configured_model_and_one_batch_request(self, llm, monkeypatch):
        calls = self.route(monkeypatch, lambda u, j: FakeResp({"embeddings": [[1.0], [2.0]]}))
        assert llm.embed(["a", "b"]) == [[1.0], [2.0]]
        assert calls == [("http://ollama.test:11434/api/embed", {"model": "embed-test", "input": ["a", "b"]})]

    def test_empty_input_makes_no_request(self, llm, monkeypatch):
        calls = self.route(monkeypatch, lambda u, j: FakeResp())
        assert llm.embed([]) == [] and calls == []

    def test_a_model_that_was_never_pulled_says_how_to_fix_it(self, llm, monkeypatch):
        """Ollama answers 404 for a missing model: that must not be mistaken for a missing endpoint."""
        calls = self.route(monkeypatch, lambda u, j: FakeResp({"error": 'model "embed-test" not found, try pulling it first'}, 404))
        with pytest.raises(RuntimeError) as exc:
            llm.embed(["a"])
        assert "ollama pull embed-test" in str(exc.value) and "OLLAMA_EMBED_MODEL" in str(exc.value)
        assert len(calls) == 1                                           # no pointless legacy retry

    def test_old_ollama_without_the_batch_endpoint_falls_back_to_the_legacy_one(self, llm, monkeypatch):
        def handler(url, body):
            if url.endswith("/api/embed"):
                return FakeResp({"error": "404 page not found"}, 404)
            return FakeResp({"embedding": [float(len(body["prompt"]))]})
        calls = self.route(monkeypatch, handler)
        assert llm.embed(["a", "bbb"]) == [[1.0], [3.0]]
        assert [u.rsplit("/", 1)[1] for u, _ in calls] == ["embed", "embeddings", "embeddings"]

    def test_legacy_missing_model_is_also_explained(self, llm, monkeypatch):
        def handler(url, body):
            if url.endswith("/api/embed"):
                return FakeResp({"error": "404 page not found"}, 404)
            return FakeResp({"error": 'model "embed-test" not found'}, 404)
        self.route(monkeypatch, handler)
        with pytest.raises(RuntimeError, match="ollama pull embed-test"):
            llm.embed(["a"])

    def test_other_http_errors_keep_the_status(self, llm, monkeypatch):
        self.route(monkeypatch, lambda u, j: FakeResp({"error": "boom"}, 500, text="boom"))
        with pytest.raises(RuntimeError, match="HTTP 500"):
            llm.embed(["a"])

    def test_wrong_vector_count_is_an_error(self, llm, monkeypatch):
        self.route(monkeypatch, lambda u, j: FakeResp({"embeddings": [[1.0]]}))
        with pytest.raises(RuntimeError, match="1 embeddings for 2 texts"):
            llm.embed(["a", "b"])

    def test_connection_error_message(self, llm, monkeypatch):
        def boom(u, j):
            raise httpx.ConnectError("refused")
        self.route(monkeypatch, boom)
        with pytest.raises(RuntimeError, match="Could not connect to Ollama"):
            llm.embed(["a"])
