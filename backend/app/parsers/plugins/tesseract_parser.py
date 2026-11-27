"""
TesseractParser — OCR-based parser for scanned / image-only PDFs.

Strategy:
  1. Rasterise each PDF page to a PIL Image via PyMuPDF (at 200 DPI).
  2. Run pytesseract OCR on the rasterised image.
  3. Return extracted text + the rasterised page image as a RawImage.

Best for: scanned documents, image-only PDFs where PyMuPDF returns no text.
Drawback: significantly slower than PyMuPDFParser.
"""
from __future__ import annotations

import io
import logging
from pathlib import Path

import fitz
from PIL import Image as PILImage

from app.parsers.base import BaseParser
from app.parsers.schema import RawDocument, RawDocumentMeta, RawImage, RawPage

logger = logging.getLogger(__name__)

DPI = 200          # Rasterisation resolution — higher = better OCR, slower
MATRIX = fitz.Matrix(DPI / 72, DPI / 72)


class TesseractParser(BaseParser):
    """OCR parser using Tesseract via pytesseract."""

    def parse(self, filepath: str | Path) -> RawDocument:
        try:
            import pytesseract
        except ImportError as exc:
            raise ImportError(
                "pytesseract is required for TesseractParser. "
                "Install with: pip install pytesseract"
            ) from exc

        filepath = Path(filepath)
        if not filepath.exists():
            raise FileNotFoundError(f"PDF not found: {filepath}")

        logger.info("[TesseractParser] Parsing (OCR): %s", filepath.name)

        doc = fitz.open(str(filepath))
        pages: list[RawPage] = []

        for page_num in range(len(doc)):
            page = doc[page_num]

            # Rasterise page to PIL image
            pixmap = page.get_pixmap(matrix=MATRIX, alpha=False)
            img_bytes = pixmap.tobytes("png")
            pil_img = PILImage.open(io.BytesIO(img_bytes))

            # OCR
            try:
                text = pytesseract.image_to_string(pil_img, lang="eng")
            except Exception as exc:
                logger.warning(
                    "[TesseractParser] OCR failed on page %d: %s", page_num + 1, exc
                )
                text = ""

            # Store the rasterised page as a RawImage too
            png_buf = io.BytesIO()
            pil_img.save(png_buf, format="PNG")
            page_image = RawImage(
                data=png_buf.getvalue(),
                bbox=(0.0, 0.0, float(pixmap.width), float(pixmap.height)),
                page_number=page_num + 1,
            )

            pages.append(
                RawPage(
                    raw_text=text.strip(),
                    page_number=page_num + 1,
                    images=[page_image],
                )
            )
            logger.debug(
                "[TesseractParser] Page %d OCR'd — %d chars", page_num + 1, len(text)
            )

        doc.close()

        meta = RawDocumentMeta(
            title=filepath.stem,
            page_count=len(pages),
            has_text=any(len(p.raw_text) > 20 for p in pages),
            has_images=True,
        )

        logger.info("[TesseractParser] Done — %d pages", len(pages))
        return RawDocument(pages=pages, metadata=meta, source_path=str(filepath))
