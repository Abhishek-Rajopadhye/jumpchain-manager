"""
GeminiLLM: Google Gemini through the official `google-genai` SDK.

  * chat()              text completion
  * chat_with_images()  reads images (used to parse image-only CYOAs, structurer=vision)
  * embed()             text embeddings for RAG

Notes
  * Default model is `gemini-3.8-flash` (GEMINI_MODEL). Gemini 3.x no longer accepts sampling
    parameters, so `temperature` is ignored; reasoning effort is set with `thinking_level`.
  * Transient failures (429/5xx) are retried with backoff; anything else becomes a RuntimeError
    with a readable message so the API/worker can report it.
  * A pre-built SDK client can be injected (tests do this); otherwise one is created from
    GEMINI_API_KEY on first use.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Callable, Optional

from app.core.config import settings
from app.llm.base import BaseLLM, ImagePart

logger = logging.getLogger(__name__)

RETRY_CODES = {429, 500, 502, 503, 504}
MAX_ATTEMPTS = 3
EMBED_BATCH = 100
# Output tokens include the model's reasoning tokens, so leave room for them above what the caller asked for.
THINKING_HEADROOM = 2048


class GeminiLLM(BaseLLM):
    def __init__(
        self,
        client: Any = None,
        model: Optional[str] = None,
        embed_model: Optional[str] = None,
        http_options: Any = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._client = client
        self._http_options = http_options
        self.model = model or settings.gemini_model
        self.embed_model = embed_model or settings.gemini_embed_model
        self._sleep = sleep

    # ── plumbing ──────────────────────────────────────────────────────────────

    def _get_client(self):
        if self._client is None:
            if not settings.gemini_api_key:
                raise RuntimeError("GEMINI_API_KEY is not set. Add it to .env to use Gemini.")
            from google import genai
            kwargs = {"api_key": settings.gemini_api_key}
            if self._http_options is not None:
                kwargs["http_options"] = self._http_options
            self._client = genai.Client(**kwargs)
        return self._client

    def _call(self, fn: Callable[[], Any], what: str):
        from google.genai import errors
        last: Exception | None = None
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                return fn()
            except errors.APIError as exc:
                last = exc
                code = getattr(exc, "code", None)
                if code in RETRY_CODES and attempt < MAX_ATTEMPTS:
                    delay = 2 ** attempt
                    logger.warning("Gemini %s: HTTP %s, retrying in %ss", what, code, delay)
                    self._sleep(delay)
                    continue
                msg = str(getattr(exc, "message", None) or exc)[:300]
                raise RuntimeError(f"Gemini {what} failed (HTTP {code}): {msg}") from exc
            except Exception as exc:                      # network errors, bad arguments, …
                raise RuntimeError(f"Gemini {what} failed: {exc}") from exc
        raise RuntimeError(f"Gemini {what} failed: {last}")

    @staticmethod
    def _text(response) -> str:
        text = (getattr(response, "text", None) or "").strip()
        if not text:
            reason = None
            cands = getattr(response, "candidates", None) or []
            if cands:
                reason = getattr(cands[0], "finish_reason", None)
            raise RuntimeError(f"Gemini returned no text (finish reason: {reason or 'unknown'}).")
        return text

    def _config(self, system_prompt: str, max_tokens: int, json_output: bool = False, thinking: str = "low"):
        from google.genai import types
        return types.GenerateContentConfig(
            system_instruction=system_prompt,
            max_output_tokens=max_tokens + THINKING_HEADROOM,
            response_mime_type="application/json" if json_output else None,
            thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel[thinking.upper()]),
        )

    # ── BaseLLM ───────────────────────────────────────────────────────────────

    def chat(self, system_prompt: str, user_prompt: str, max_tokens: int = 1024, temperature: float = 0.7) -> str:
        # `temperature` is accepted for interface compatibility but not sent: Gemini 3.x rejects sampling parameters.
        client = self._get_client()
        cfg = self._config(system_prompt, max_tokens)
        resp = self._call(lambda: client.models.generate_content(model=self.model, contents=user_prompt, config=cfg), "chat")
        return self._text(resp)

    def chat_json(self, system_prompt: str, user_prompt: str, max_tokens: int = 1024, temperature: float = 0.0) -> str:
        client = self._get_client()
        cfg = self._config(system_prompt, max_tokens, json_output=True)
        resp = self._call(lambda: client.models.generate_content(model=self.model, contents=user_prompt, config=cfg), "chat")
        return self._text(resp)

    def supports_vision(self) -> bool:
        return True

    def chat_with_images(self, system_prompt: str, user_prompt: str, images: list[ImagePart],
                         max_tokens: int = 4096, json_output: bool = False) -> str:
        from google.genai import types
        client = self._get_client()
        # High media resolution matters here: CYOA pages are dense with small text.
        res = types.PartMediaResolution(level=types.PartMediaResolutionLevel.MEDIA_RESOLUTION_HIGH)
        parts = [types.Part.from_bytes(data=i.data, mime_type=i.mime_type, media_resolution=res) for i in images]
        contents = parts + [user_prompt]
        cfg = self._config(system_prompt, max_tokens, json_output=json_output)
        resp = self._call(lambda: client.models.generate_content(model=self.model, contents=contents, config=cfg), "image request")
        return self._text(resp)

    def embed(self, texts: list[str]) -> list[list[float]]:
        from google.genai import types
        client = self._get_client()
        # task_type is a gemini-embedding-001 option; newer embedding models take task prefixes in the text instead
        cfg = types.EmbedContentConfig(task_type="SEMANTIC_SIMILARITY") if self.embed_model.endswith("-001") else None
        vectors: list[list[float]] = []
        for i in range(0, len(texts), EMBED_BATCH):
            batch = texts[i:i + EMBED_BATCH]
            resp = self._call(
                lambda b=batch: client.models.embed_content(model=self.embed_model, contents=b, config=cfg), "embedding request")
            vectors += [list(e.values) for e in resp.embeddings]
        return vectors
