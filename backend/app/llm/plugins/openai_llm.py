"""
OpenAILLM — placeholder plugin, registered for future implementation.
Not part of the Phase 5 scope; raises clearly if selected.
"""
from __future__ import annotations

from app.llm.base import BaseLLM


class OpenAILLM(BaseLLM):
    def chat(self, system_prompt: str, user_prompt: str, max_tokens: int = 1024, temperature: float = 0.7) -> str:
        raise NotImplementedError("OpenAILLM is not yet implemented. Use 'ollama', 'claude', or 'gemini'.")

    def embed(self, texts: list[str]) -> list[list[float]]:
        raise NotImplementedError("OpenAILLM is not yet implemented.")
