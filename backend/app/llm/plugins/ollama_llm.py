"""
OllamaLLM — local LLM plugin via Ollama's HTTP API.

Default plugin since it requires no API key. Chat uses /api/chat,
embeddings use /api/embeddings (requires an embedding-capable model
such as nomic-embed-text; falls back gracefully if unavailable).
"""
from __future__ import annotations

import logging

import base64

import httpx

from app.core.config import settings
from app.llm.base import BaseLLM, ImagePart

logger = logging.getLogger(__name__)


class OllamaLLM(BaseLLM):
    def __init__(self):
        self.base_url = settings.ollama_base_url.rstrip("/")
        self.model    = settings.ollama_model
        self.embed_model = settings.ollama_embed_model

    def chat(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 1024,
        temperature: float = 0.7,
    ) -> str:
        return self._chat(system_prompt, user_prompt, max_tokens, temperature, json_mode=False)

    def chat_json(self, system_prompt: str, user_prompt: str, max_tokens: int = 1024, temperature: float = 0.0) -> str:
        """Ollama's `format: json` constrains decoding to valid JSON, which removes the "Expecting ',' delimiter" failures."""
        return self._chat(system_prompt, user_prompt, max_tokens, temperature, json_mode=True)

    def _chat(self, system_prompt: str, user_prompt: str, max_tokens: int, temperature: float, json_mode: bool) -> str:
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "stream": False,
            "options": {"temperature": temperature, "num_predict": max_tokens},
        }
        if json_mode:
            body["format"] = "json"
        try:
            # A local model can take minutes for a 4k-token answer on CPU; 60 s used to cut those off mid-JSON.
            resp = httpx.post(f"{self.base_url}/api/chat", json=body, timeout=300.0)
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

    def supports_vision(self) -> bool:
        return True            # needs OLLAMA_VISION_MODEL to be a vision model; the request fails clearly if it isn't

    def chat_with_images(self, system_prompt: str, user_prompt: str, images: list[ImagePart],
                         max_tokens: int = 4096, json_output: bool = False) -> str:
        body = {
            "model": settings.ollama_vision_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt, "images": [base64.b64encode(i.data).decode() for i in images]},
            ],
            "stream": False,
            "options": {"temperature": 0, "num_predict": max_tokens},
        }
        if json_output:
            body["format"] = "json"
        try:
            resp = httpx.post(f"{self.base_url}/api/chat", json=body, timeout=600.0)
            resp.raise_for_status()
            return resp.json().get("message", {}).get("content", "").strip()
        except httpx.ConnectError as exc:
            raise RuntimeError(f"Could not connect to Ollama at {self.base_url}. Is it running and reachable from this container?") from exc
        except httpx.HTTPStatusError as exc:
            raise RuntimeError(
                f"Ollama rejected the image request ({exc.response.status_code}): {exc.response.text[:200]}. "
                f"Is '{settings.ollama_vision_model}' a vision model you have pulled?") from exc
        except Exception as exc:
            raise RuntimeError(f"Ollama image request failed: {exc}") from exc

    def embed(self, texts: list[str]) -> list[list[float]]:
        """
        Embed with the current batch endpoint (/api/embed); fall back to the legacy one-at-a-time
        /api/embeddings for older Ollama versions.

        Ollama answers 404 both for an unknown endpoint and for a model that has not been pulled; the two are
        told apart by the error body, because "pull the model" is the fix users actually need to hear.
        """
        if not texts:
            return []
        try:
            resp = httpx.post(f"{self.base_url}/api/embed", json={"model": self.embed_model, "input": texts}, timeout=120.0)
            if resp.status_code == 404 and not self._model_missing(resp):
                return self._embed_legacy(texts)                  # old Ollama without /api/embed
            self._raise_for_embed_status(resp)
            vectors = resp.json().get("embeddings", [])
            if len(vectors) != len(texts):
                raise RuntimeError(f"Ollama returned {len(vectors)} embeddings for {len(texts)} texts.")
            return vectors
        except httpx.ConnectError as exc:
            raise RuntimeError(f"Could not connect to Ollama at {self.base_url} for embeddings.") from exc
        except RuntimeError:
            raise
        except Exception as exc:
            raise RuntimeError(f"Ollama embedding request failed: {exc}") from exc

    def _embed_legacy(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            resp = httpx.post(f"{self.base_url}/api/embeddings", json={"model": self.embed_model, "prompt": text}, timeout=60.0)
            self._raise_for_embed_status(resp)
            vectors.append(resp.json().get("embedding", []))
        return vectors

    @staticmethod
    def _model_missing(resp: httpx.Response) -> bool:
        try:
            err = str(resp.json().get("error", ""))
        except Exception:
            err = resp.text or ""
        return "model" in err.lower() and ("not found" in err.lower() or "pull" in err.lower())

    def _raise_for_embed_status(self, resp: httpx.Response) -> None:
        if resp.status_code < 400:
            return
        if self._model_missing(resp):
            raise RuntimeError(
                f"Ollama does not have the embedding model '{self.embed_model}'. Run `ollama pull {self.embed_model}` "
                "(or set OLLAMA_EMBED_MODEL to a model you have). Until then the AI assistant uses keyword search."
            )
        raise RuntimeError(f"Ollama embedding request failed: HTTP {resp.status_code}: {resp.text[:200]}")
