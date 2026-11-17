"""
LlamaParseParser — cloud parser using LlamaParse API.

Phase 5 implementation. Sends the PDF to LlamaParse for structured
extraction. Good at tables and multi-column layouts.

Requires: LLAMA_PARSE_API_KEY in environment.
"""
from __future__ import annotations

import logging
from pathlib import Path

from app.parsers.base import BaseParser
from app.parsers.schema import RawDocument

logger = logging.getLogger(__name__)


class LlamaParseParser(BaseParser):
    """LlamaParse cloud API parser. Phase 5 — not yet implemented."""

    def parse(self, filepath: str | Path) -> RawDocument:
        raise NotImplementedError(
            "LlamaParseParser is scheduled for Phase 5. "
            "Use 'pymupdf' or 'tesseract' for now."
        )
