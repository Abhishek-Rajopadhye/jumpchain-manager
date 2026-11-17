"""
BaseParser — abstract plugin interface for PDF extraction.

Every concrete parser (PyMuPDF, Tesseract, GeminiVision, LlamaParse, …)
must subclass this and implement `parse()`.  The rest of the pipeline
only ever talks to BaseParser — concrete plugins are loaded by name
via `get_parser()`.
"""
from __future__ import annotations

import abc
import importlib
import logging
from pathlib import Path

from app.parsers.schema import RawDocument

logger = logging.getLogger(__name__)

# Registry of available plugins: name → dotted module path
_PLUGIN_REGISTRY: dict[str, str] = {
    "pymupdf":      "app.parsers.plugins.pymupdf_parser.PyMuPDFParser",
    "tesseract":    "app.parsers.plugins.tesseract_parser.TesseractParser",
    "gemini_vision":"app.parsers.plugins.gemini_vision_parser.GeminiVisionParser",
    "llama_parse":  "app.parsers.plugins.llama_parse_parser.LlamaParseParser",
}


class BaseParser(abc.ABC):
    """
    Abstract base class for all PDF parser plugins.

    Subclasses receive the PDF filepath and must return a RawDocument
    containing per-page text and image data.  They should NOT persist
    anything to disk — that is the pipeline's responsibility.
    """

    @abc.abstractmethod
    def parse(self, filepath: str | Path) -> RawDocument:
        """
        Extract raw text and images from a PDF.

        Args:
            filepath: Absolute path to the PDF file on disk.

        Returns:
            RawDocument with pages and metadata populated.

        Raises:
            FileNotFoundError: if the file does not exist.
            ValueError: if the file is not a valid PDF.
            RuntimeError: for any plugin-specific extraction failure.
        """

    def supports_file(self, filepath: str | Path) -> bool:
        """Optional hook — return False to skip this parser for a given file."""
        return Path(filepath).suffix.lower() == ".pdf"


def get_parser(name: str) -> BaseParser:
    """
    Load a parser plugin by registry name (e.g. "pymupdf").

    Raises:
        ValueError: if the name is not in the registry.
        ImportError: if the plugin module cannot be loaded.
    """
    if name not in _PLUGIN_REGISTRY:
        raise ValueError(
            f"Unknown parser plugin '{name}'. "
            f"Available: {list(_PLUGIN_REGISTRY)}"
        )

    dotted = _PLUGIN_REGISTRY[name]
    module_path, class_name = dotted.rsplit(".", 1)
    try:
        module = importlib.import_module(module_path)
        cls = getattr(module, class_name)
        return cls()
    except (ImportError, AttributeError) as exc:
        logger.error("Failed to load parser plugin '%s': %s", name, exc)
        raise ImportError(f"Could not load parser plugin '{name}': {exc}") from exc
