"""
PyMuPDFParser — Phase 1 primary parser plugin.

Uses PyMuPDF (fitz) for fast, accurate extraction of:
  - Selectable text (preserving reading order via sort=True)
  - Embedded images (rasterised to PNG bytes)
  - Document metadata (title, page count)

Best for: standard text-native Jumpchain/CYOA PDFs.
Not suitable for: fully image-based / scanned PDFs (use TesseractParser).
"""
from __future__ import annotations

import io
import logging
import re
from collections import Counter
from pathlib import Path

import fitz  # PyMuPDF

from app.parsers.base import BaseParser
from app.parsers.schema import RawDocument, RawDocumentMeta, RawImage, RawPage
from app.parsers.textutil import clean_text

logger = logging.getLogger(__name__)

# Don't extract images smaller than this (px) — usually decorative borders
MIN_IMAGE_WIDTH  = 80
MIN_IMAGE_HEIGHT = 80

# If a page has fewer than this many characters, flag it as image-heavy
LOW_TEXT_THRESHOLD = 50


# ── Layout analysis ───────────────────────────────────────────────────────────
# Plain get_text() throws away fonts, which is exactly what tells an option title
# ("**KISS (Discount Non-Com)**") from its description and a heading from body text.
# We keep that signal as lightweight markers that both the layout structurer and
# the LLM structurer consume:  "% " title, "# " heading, "## " sub-heading, **bold**.

_BOLD_NAME = re.compile(r"bold|black|heavy|semibold|demi", re.I)


def _is_bold(span: dict) -> bool:
    return bool(span["flags"] & 16) or bool(_BOLD_NAME.search(span.get("font", "")))


def _body_font_size(doc: "fitz.Document") -> float:
    """The most common font size by character count: the document's body text size."""
    sizes: Counter = Counter()
    for page in doc:
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                for sp in line["spans"]:
                    t = sp["text"].strip()
                    if t:
                        sizes[round(sp["size"] * 2) / 2] += len(t)
    return sizes.most_common(1)[0][0] if sizes else 10.0


def _line_info(line: dict) -> dict | None:
    spans = [sp for sp in line["spans"] if clean_text(sp["text"]).strip()]
    if not spans:
        return None
    # merge adjacent runs with the same boldness, keep whitespace outside the ** markers
    runs: list[list] = []
    for sp in line["spans"]:
        text = clean_text(sp["text"])
        if not text:
            continue
        bold = _is_bold(sp) and bool(text.strip())
        if runs and runs[-1][0] == bold:
            runs[-1][1] += text
        else:
            runs.append([bold, text])
    marked = ""
    for bold, text in runs:
        core = text.strip()
        if bold and core:
            lead, trail = text[: len(text) - len(text.lstrip())], text[len(text.rstrip()):]
            marked += f"{lead}**{core}**{trail}"
        else:
            marked += text
    x0, y0, x1, y1 = line["bbox"]
    return {
        "marked": marked.strip(),
        "plain": "".join(clean_text(sp["text"]) for sp in line["spans"]).strip(),
        "size": spans[0]["size"],
        "all_bold": all(_is_bold(sp) for sp in spans),
        "bold_first": _is_bold(spans[0]),
        "x0": x0, "x1": x1, "y0": y0,
    }


def _marked_page(page: "fitz.Page", body: float) -> str:
    """Turn one page into marker-annotated paragraphs separated by blank lines."""
    lines = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            info = _line_info(line)
            if info:
                lines.append(info)
    if not lines:
        return ""

    # typical line spacing on this page, to recognise paragraph gaps
    dys = [b["y0"] - a["y0"] for a, b in zip(lines, lines[1:]) if 0.9 * body < b["y0"] - a["y0"] < 2.2 * body]
    leading = sorted(dys)[len(dys) // 2] if dys else body * 1.3
    page_w = page.rect.width

    def kind(ln: dict) -> str:
        n = len(ln["plain"])
        centered = abs((ln["x0"] + ln["x1"]) / 2 - page_w / 2) <= 0.06 * page_w and (ln["x1"] - ln["x0"]) <= 0.75 * page_w
        if ln["size"] >= 1.8 * body and ln["all_bold"]:
            return "title"
        if ln["size"] >= 1.2 * body and (ln["all_bold"] or centered) and n <= 80:
            return "h1"
        if ln["size"] >= body + 0.5 and centered and n <= 70:
            return "h2"
        if ln["all_bold"] and centered and n <= 60:
            return "h2"
        return "text"

    out: list[str] = []
    cur: list[str] = []
    cur_only_bold = False
    prev = None

    def flush():
        nonlocal cur, cur_only_bold
        if cur:
            para = " ".join(cur)
            para = re.sub(r"\*\*\s+\*\*", " ", para).replace("****", "")
            out.append(para)
        cur, cur_only_bold = [], False

    for ln in lines:
        k = kind(ln)
        if k != "text":
            flush()
            out.append({"title": "% ", "h1": "# ", "h2": "## "}[k] + ln["plain"])
            prev = ln
            continue
        dy = (ln["y0"] - prev["y0"]) if prev else 0
        title_continues = cur and cur_only_bold and dy <= 1.3 * leading
        starts_new = (not cur) or (ln["bold_first"] and not title_continues) or dy > 1.5 * leading
        if starts_new:
            flush()
        cur.append(ln["marked"])
        cur_only_bold = (not cur[:-1] or cur_only_bold) and ln["all_bold"]
        prev = ln
    flush()
    return "\n\n".join(out)


class PyMuPDFParser(BaseParser):
    """
    Parser plugin using PyMuPDF (fitz).

    Extraction strategy:
      1. Open the PDF with fitz.
      2. For each page, extract text with sort=True (reading-order layout).
      3. Extract raster images larger than the minimum threshold.
      4. Populate RawDocument metadata (has_text, has_images).
    """

    def parse(self, filepath: str | Path) -> RawDocument:
        filepath = Path(filepath)
        if not filepath.exists():
            raise FileNotFoundError(f"PDF not found: {filepath}")
        if filepath.suffix.lower() != ".pdf":
            raise ValueError(f"Expected a .pdf file, got: {filepath.suffix}")

        logger.info("[PyMuPDFParser] Parsing: %s", filepath.name)

        try:
            doc = fitz.open(str(filepath))
        except Exception as exc:
            raise RuntimeError(f"fitz could not open '{filepath}': {exc}") from exc

        pages: list[RawPage] = []
        total_text_chars = 0
        total_images     = 0
        body_size = _body_font_size(doc)

        for page_num in range(len(doc)):
            page = doc[page_num]

            # ── Text ──────────────────────────────────────────────────────
            text = clean_text(page.get_text("text", sort=True)).strip()
            marked = _marked_page(page, body_size)
            total_text_chars += len(text)

            if len(text) < LOW_TEXT_THRESHOLD:
                logger.debug(
                    "[PyMuPDFParser] Page %d has low text (%d chars) — may be image-based",
                    page_num + 1, len(text),
                )

            # ── Images ────────────────────────────────────────────────────
            raw_images: list[RawImage] = []
            for img_info in page.get_images(full=True):
                xref = img_info[0]
                try:
                    base_image = doc.extract_image(xref)
                    w, h = base_image["width"], base_image["height"]

                    if w < MIN_IMAGE_WIDTH or h < MIN_IMAGE_HEIGHT:
                        continue  # skip tiny decorative images

                    # Convert to PNG bytes via Pillow for consistent format
                    from PIL import Image as PILImage
                    img_bytes = base_image["image"]
                    img_ext   = base_image["ext"]

                    pil_img = PILImage.open(io.BytesIO(img_bytes))
                    png_buf = io.BytesIO()
                    pil_img.save(png_buf, format="PNG")
                    png_bytes = png_buf.getvalue()

                    # Get bounding box of this xref on the page
                    bbox = (0.0, 0.0, float(w), float(h))  # fallback
                    for item in page.get_image_info():
                        if item.get("xref") == xref:
                            r = item.get("bbox") or item.get("rect", bbox)
                            bbox = tuple(r)[:4]
                            break

                    raw_images.append(
                        RawImage(
                            data=png_bytes,
                            bbox=bbox,
                            page_number=page_num + 1,
                        )
                    )
                    total_images += 1

                except Exception as exc:
                    logger.warning(
                        "[PyMuPDFParser] Could not extract image xref=%d on page %d: %s",
                        xref, page_num + 1, exc,
                    )

            pages.append(
                RawPage(
                    raw_text=text,
                    page_number=page_num + 1,
                    images=raw_images,
                    marked_text=marked,
                )
            )

        doc.close()

        meta = RawDocumentMeta(
            title=filepath.stem,
            page_count=len(pages),
            has_text=total_text_chars > LOW_TEXT_THRESHOLD * len(pages) // 2,
            has_images=total_images > 0,
        )

        logger.info(
            "[PyMuPDFParser] Done — %d pages, %d chars, %d images",
            len(pages), total_text_chars, total_images,
        )

        return RawDocument(pages=pages, metadata=meta)
