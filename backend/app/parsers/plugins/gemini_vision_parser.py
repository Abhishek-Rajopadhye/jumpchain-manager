"""
GeminiVisionParser — cloud parser using Google Gemini Vision API.

Phase 5 implementation. Sends each page image to Gemini Vision for
structured extraction. Highest accuracy on complex layouts (multi-column,
image-heavy, unusual formatting).

Requires: GEMINI_API_KEY in environment.
"""
from __future__ import annotations

import logging
from pathlib import Path

from app.parsers.base import BaseParser
from app.parsers.schema import RawDocument

logger = logging.getLogger(__name__)


class GeminiVisionParser(BaseParser):
    """
    Google Gemini Vision API parser.
    Phase 5 — not yet implemented.
    """

    def parse(self, filepath: str | Path) -> RawDocument:
        raise NotImplementedError(
            "GeminiVisionParser is scheduled for Phase 5. "
            "Use 'pymupdf' or 'tesseract' for now."
        )
