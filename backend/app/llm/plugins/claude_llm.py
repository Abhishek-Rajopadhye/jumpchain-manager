"""
ClaudeLLM — Anthropic Messages API plugin.

Chat-only: Anthropic does not offer a public embeddings endpoint, so
embed() raises NotImplementedError. The RAG pipeline should fall back
to a local embedding plugin (e.g. Ollama or a sentence-transformer)
when this LLM is selected as the chat provider.
"""
from __future__ import annotations

import logging

import httpx

from app.core.config import settings
import base64

from app.llm.base import BaseLLM, ImagePart

logger = logging.getLogger(__name__)

ANTHROPIC_API_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"


class ClaudeLLM(BaseLLM):
    def __init__(self):
        self.api_key = settings.anthropic_api_key
        self.model   = "claude-sonnet-4-6"

    def chat(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 1024,
        temperature: float = 0.7,
    ) -> str:
        if not self.api_key:
            raise RuntimeError(
                "ANTHROPIC_API_KEY is not set. Add it in Settings or .env to use Claude."
            )

        try:
            resp = httpx.post(
                ANTHROPIC_API_URL,
                headers={
                    "x-api-key": self.api_key,
                    "anthropic-version": ANTHROPIC_VERSION,
                    "content-type": "application/json",
                },
                json={
                    "model": self.model,
                    "max_tokens": max_tokens,
                    "temperature": temperature,
                    "system": system_prompt,
                    "messages": [{"role": "user", "content": user_prompt}],
                },
                timeout=60.0,
            )
            resp.raise_for_status()
            data = resp.json()
            blocks = data.get("content", [])
            text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
            return text.strip()
        except httpx.HTTPStatusError as exc:
            raise RuntimeError(
                f"Claude API error {exc.response.status_code}: {exc.response.text[:200]}"
            ) from exc
        except Exception as exc:
            raise RuntimeError(f"Claude chat request failed: {exc}") from exc

    def supports_vision(self) -> bool:
        return True

    def chat_with_images(self, system_prompt: str, user_prompt: str, images: list[ImagePart],
                         max_tokens: int = 4096, json_output: bool = False) -> str:
        if not self.api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set. Add it in Settings or .env to use Claude.")
        content = [
            {"type": "image", "source": {"type": "base64", "media_type": i.mime_type,
                                         "data": base64.b64encode(i.data).decode()}}
            for i in images
        ] + [{"type": "text", "text": user_prompt}]
        try:
            resp = httpx.post(
                ANTHROPIC_API_URL,
                headers={"x-api-key": self.api_key, "anthropic-version": ANTHROPIC_VERSION, "content-type": "application/json"},
                json={"model": self.model, "max_tokens": max_tokens, "system": system_prompt,
                      "messages": [{"role": "user", "content": content}]},
                timeout=180.0,
            )
            resp.raise_for_status()
            blocks = resp.json().get("content", [])
            return "".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()
        except httpx.HTTPStatusError as exc:
            raise RuntimeError(f"Claude API error {exc.response.status_code}: {exc.response.text[:200]}") from exc
        except Exception as exc:
            raise RuntimeError(f"Claude image request failed: {exc}") from exc

    def embed(self, texts: list[str]) -> list[list[float]]:
        raise NotImplementedError(
            "ClaudeLLM does not support embeddings. Configure a separate "
            "embedding plugin (e.g. 'ollama') for the RAG vector store."
        )

    def supports_embeddings(self) -> bool:
        return False
