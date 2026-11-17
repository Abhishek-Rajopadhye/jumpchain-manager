"""
GeminiLLM — Google Generative AI plugin.

Supports both chat (generateContent) and embeddings (embedContent),
making it usable as a single, self-contained RAG provider when an
API key is configured.
"""
from __future__ import annotations

import logging

import httpx

from app.core.config import settings
from app.llm.base import BaseLLM

logger = logging.getLogger(__name__)

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
CHAT_MODEL = "gemini-2.0-flash"
EMBED_MODEL = "text-embedding-004"


class GeminiLLM(BaseLLM):
    def __init__(self):
        self.api_key = settings.gemini_api_key

    def chat(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 1024,
        temperature: float = 0.7,
    ) -> str:
        if not self.api_key:
            raise RuntimeError(
                "GEMINI_API_KEY is not set. Add it in Settings or .env to use Gemini."
            )
        try:
            resp = httpx.post(
                f"{GEMINI_BASE}/models/{CHAT_MODEL}:generateContent?key={self.api_key}",
                json={
                    "system_instruction": {"parts": [{"text": system_prompt}]},
                    "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                    "generationConfig": {
                        "temperature": temperature,
                        "maxOutputTokens": max_tokens,
                    },
                },
                timeout=60.0,
            )
            resp.raise_for_status()
            data = resp.json()
            candidates = data.get("candidates", [])
            if not candidates:
                return ""
            parts = candidates[0].get("content", {}).get("parts", [])
            return "".join(p.get("text", "") for p in parts).strip()
        except httpx.HTTPStatusError as exc:
            raise RuntimeError(
                f"Gemini API error {exc.response.status_code}: {exc.response.text[:200]}"
            ) from exc
        except Exception as exc:
            raise RuntimeError(f"Gemini chat request failed: {exc}") from exc

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY is not set.")
        vectors: list[list[float]] = []
        try:
            for text in texts:
                resp = httpx.post(
                    f"{GEMINI_BASE}/models/{EMBED_MODEL}:embedContent?key={self.api_key}",
                    json={"content": {"parts": [{"text": text}]}},
                    timeout=30.0,
                )
                resp.raise_for_status()
                vectors.append(resp.json().get("embedding", {}).get("values", []))
            return vectors
        except Exception as exc:
            raise RuntimeError(f"Gemini embedding request failed: {exc}") from exc
