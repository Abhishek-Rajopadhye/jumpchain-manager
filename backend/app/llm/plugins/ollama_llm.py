"""
OllamaLLM — local LLM plugin via Ollama's HTTP API.

Default plugin since it requires no API key. Chat uses /api/chat,
embeddings use /api/embeddings (requires an embedding-capable model
such as nomic-embed-text; falls back gracefully if unavailable).
"""
from __future__ import annotations

import logging

import httpx

from app.core.config import settings
from app.llm.base import BaseLLM

logger = logging.getLogger(__name__)


class OllamaLLM(BaseLLM):
    def __init__(self):
        self.base_url = settings.ollama_base_url.rstrip("/")
        self.model    = settings.ollama_model
        self.embed_model = "nomic-embed-text"  # common Ollama embedding model

    def chat(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 1024,
        temperature: float = 0.7,
    ) -> str:
        try:
            resp = httpx.post(
                f"{self.base_url}/api/chat",
                json={
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "stream": False,
                    "options": {"temperature": temperature, "num_predict": max_tokens},
                },
                timeout=60.0,
            )
            resp.raise_for_status()
            data = resp.json()
            return data.get("message", {}).get("content", "").strip()
        except httpx.ConnectError as exc:
            raise RuntimeError(
                f"Could not connect to Ollama at {self.base_url}. "
                "Is Ollama running and reachable from this container?"
            ) from exc
        except Exception as exc:
            raise RuntimeError(f"Ollama chat request failed: {exc}") from exc

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        try:
            for text in texts:
                resp = httpx.post(
                    f"{self.base_url}/api/embeddings",
                    json={"model": self.embed_model, "prompt": text},
                    timeout=30.0,
                )
                resp.raise_for_status()
                vectors.append(resp.json().get("embedding", []))
            return vectors
        except httpx.ConnectError as exc:
            raise RuntimeError(
                f"Could not connect to Ollama at {self.base_url} for embeddings."
            ) from exc
        except Exception as exc:
            raise RuntimeError(f"Ollama embedding request failed: {exc}") from exc
