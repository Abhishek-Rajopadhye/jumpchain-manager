"""
BaseLLM — abstract plugin interface for chat completion + embeddings.

Every concrete LLM plugin (Ollama, Claude, Gemini, …) subclasses this.
The RAG pipeline and AI routes only ever talk to BaseLLM — concrete
plugins are loaded by name via `get_llm()`.
"""
from __future__ import annotations

import abc
import importlib
import logging

logger = logging.getLogger(__name__)

_PLUGIN_REGISTRY: dict[str, str] = {
    "ollama":   "app.llm.plugins.ollama_llm.OllamaLLM",
    "claude":   "app.llm.plugins.claude_llm.ClaudeLLM",
    "gemini":   "app.llm.plugins.gemini_llm.GeminiLLM",
    "openai":   "app.llm.plugins.openai_llm.OpenAILLM",
}


class BaseLLM(abc.ABC):
    """
    Abstract base for all LLM plugins.

    Subclasses implement two capabilities:
      - chat(): single-turn or multi-turn text completion
      - embed(): turn a list of strings into vector embeddings

    Not every plugin needs to support both. A plugin that only supports
    chat (e.g. a chat-only API key) should raise NotImplementedError
    from embed() with a clear message; the RAG pipeline falls back to
    a local embedding plugin in that case.
    """

    @abc.abstractmethod
    def chat(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 1024,
        temperature: float = 0.7,
    ) -> str:
        """
        Run a single-turn chat completion.

        Returns:
            The model's text response.

        Raises:
            RuntimeError: on API/connection failure.
        """

    @abc.abstractmethod
    def embed(self, texts: list[str]) -> list[list[float]]:
        """
        Embed a batch of texts into vectors.

        Returns:
            A list of float vectors, one per input text, same order.

        Raises:
            NotImplementedError: if this plugin doesn't support embeddings.
            RuntimeError: on API/connection failure.
        """

    def supports_embeddings(self) -> bool:
        """Override to return False if embed() always raises."""
        return True


def get_llm(name: str) -> BaseLLM:
    """Load an LLM plugin by registry name (e.g. 'ollama')."""
    if name not in _PLUGIN_REGISTRY:
        raise ValueError(f"Unknown LLM plugin '{name}'. Available: {list(_PLUGIN_REGISTRY)}")

    dotted = _PLUGIN_REGISTRY[name]
    module_path, class_name = dotted.rsplit(".", 1)
    try:
        module = importlib.import_module(module_path)
        cls = getattr(module, class_name)
        return cls()
    except (ImportError, AttributeError) as exc:
        logger.error("Failed to load LLM plugin '%s': %s", name, exc)
        raise ImportError(f"Could not load LLM plugin '{name}': {exc}") from exc
