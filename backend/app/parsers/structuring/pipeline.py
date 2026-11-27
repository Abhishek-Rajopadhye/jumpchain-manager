"""
Structuring Pipeline
====================
Converts a RawDocument (output of a parser plugin) into a fully
structured ParsedDocument.

Stages (in order):
  1. Currency Detection  — identify all currencies + starting budgets
  2. Section Detection   — split raw text into logical sections
  3. Option Segmentation — split each section into individual options
  4. Image Linking       — attach saved image paths to their options

The pipeline is intentionally stateless — give it a RawDocument and it
returns a ParsedDocument.  Image saving happens outside (in the Celery
task) and paths are injected via `image_path_map`.
"""
from __future__ import annotations

import logging

from app.parsers.schema import (
    CurrencyDef,
    ParsedDocument,
    ParsedOption,
    ParsedSection,
    RawDocument,
)
from app.parsers.structuring.currency_detector import detect_currencies
from app.parsers.structuring.section_detector import detect_sections
from app.parsers.structuring.option_segmenter import segment_options

logger = logging.getLogger(__name__)


STRUCTURERS = ("auto", "layout", "heuristic", "llm", "vision")

IMAGE_ONLY_MESSAGE = (
    "This document contains only images and no text, so there is nothing to read directly. "
    "Re-parse it with “AI vision” (a vision model reads each page; set LLM_PLUGIN=gemini and GEMINI_API_KEY, or use "
    "Claude or an Ollama vision model). OCR cannot read most stylised CYOA artwork."
)


def structure_document(
    raw: RawDocument,
    doc_id: str,
    doc_name: str,
    doc_type: str,
    parser_used: str,
    image_path_map: dict[int, list[str]] | None = None,
    structurer: str = "auto",
    llm_plugin: str | None = None,
) -> ParsedDocument:
    """
    Convert a RawDocument into a ParsedDocument using the chosen structurer:

      layout     fonts/headings from the PDF (needs the PyMuPDF parser); fast, free, deterministic
      heuristic  regexes over plain text ("[100 CP] Name" style documents)
      llm        an LLM segments and interprets the text (scanned PDFs, unusual layouts)
      vision     a vision model reads each page IMAGE (image-only PDFs, photos/screenshots of a CYOA)
      auto       layout if the PDF has usable formatting, else heuristic; never calls an LLM
    """
    if structurer not in STRUCTURERS:
        raise ValueError(f"Unknown structurer '{structurer}'. Choose from {STRUCTURERS}.")
    doc = _dispatch(raw, doc_id, doc_name, doc_type, parser_used, structurer, llm_plugin)
    _attach_images_naive_doc(doc, image_path_map)
    return doc


def _attach_images_naive_doc(doc: ParsedDocument, image_path_map: dict[int, list[str]] | None) -> None:
    for sec in doc.sections:
        _attach_images_naive(sec.options, image_path_map or {})


def _dispatch(raw, doc_id, doc_name, doc_type, parser_used, structurer, llm_plugin) -> ParsedDocument:
    from app.parsers.structuring.quality import assess

    has_layout = any(p.marked_text for p in raw.pages)
    image_only = (not raw.metadata.has_text) and raw.metadata.has_images

    if structurer == "vision":
        from app.parsers.structuring.vision_structurer import structure_with_vision
        return structure_with_vision(raw, doc_id, doc_name, doc_type, parser_used, llm_plugin)
    if image_only and structurer in ("auto", "layout", "heuristic"):
        raise ValueError(IMAGE_ONLY_MESSAGE)

    def run_layout() -> ParsedDocument:
        from app.parsers.structuring.layout_structurer import parse_layout
        from app.parsers.structuring.assemble import assemble
        res = parse_layout([p.marked_text for p in raw.pages])
        full = "\n\n".join(p.raw_text for p in raw.pages if p.raw_text)
        return assemble(res.entries, res.notes, res.section_order, doc_id=doc_id,
                        doc_name=doc_name or res.doc_title, doc_type=doc_type,
                        parser_used=f"{parser_used}+layout", structurer_used="layout",
                        full_text=full, page_count=raw.metadata.page_count)

    def run_heuristic() -> ParsedDocument:
        d = _structure_heuristic(raw, doc_id, doc_name, doc_type, parser_used)
        d.parser_used, d.structurer_used = f"{parser_used}+heuristic", "heuristic"
        return d

    if structurer == "layout":
        if not has_layout:
            raise ValueError("The 'layout' structurer needs layout information; use the PyMuPDF parser (not OCR), or choose 'llm'.")
        return run_layout()
    if structurer == "heuristic":
        return run_heuristic()
    if structurer == "llm":
        from app.parsers.structuring.llm_structurer import structure_with_llm
        return structure_with_llm(raw, doc_id, doc_name, doc_type, parser_used, llm_plugin)

    # auto
    best = run_layout() if has_layout else None
    if best is None or not assess(best, raw).ok:
        alt = run_heuristic()
        if best is None or alt.n_options() > 1.5 * best.n_options():
            best = alt
    verdict = assess(best, raw)
    if not verdict.ok:
        best.parse_warnings.append(f"Low-confidence structure ({verdict.reason}). Re-parse with structurer=llm to try an LLM.")
    return best


def _structure_heuristic(
    raw: RawDocument,
    doc_id: str,
    doc_name: str,
    doc_type: str,
    parser_used: str,
    image_path_map: dict[int, list[str]] | None = None,
) -> ParsedDocument:
    """
    Legacy plain-text heuristics: Convert a RawDocument into a ParsedDocument.

    Args:
        raw:            Output of BaseParser.parse().
        doc_id:         UUID of the document record in SQLite.
        doc_name:       Human-readable document name.
        doc_type:       "jumpchain" | "cyoa" | "persistent"
        parser_used:    Name of the parser plugin that produced `raw`.
        image_path_map: Optional dict mapping page_number → list of
                        relative image paths already saved to disk.
                        Used to attach images to options.

    Returns:
        A fully populated ParsedDocument ready to serialise to JSON.
    """
    warnings: list[str] = []
    image_path_map = image_path_map or {}

    # ── Stage 1: concatenate all page text ────────────────────────────────────
    full_text = "\n\n".join(
        page.raw_text for page in raw.pages if page.raw_text
    ).strip()

    if not full_text:
        warnings.append("No text extracted — document may be fully image-based.")
        logger.warning("[Pipeline] doc_id=%s: no text content.", doc_id)

    # ── Stage 2: currency detection ───────────────────────────────────────────
    currencies: list[CurrencyDef] = detect_currencies(full_text)
    default_currency = currencies[0].name if currencies else "CP"
    logger.info(
        "[Pipeline] Detected %d currencies: %s",
        len(currencies),
        [c.name for c in currencies],
    )

    # ── Stage 3: section detection ────────────────────────────────────────────
    raw_sections = detect_sections(full_text)
    logger.info("[Pipeline] Detected %d sections.", len(raw_sections))

    # ── Stage 4: option segmentation ─────────────────────────────────────────
    parsed_sections: list[ParsedSection] = []

    for sec_raw in raw_sections:
        is_preamble = sec_raw["title"] == "Introduction" and sec_raw["type"] == "general"
        options: list[ParsedOption] = [] if is_preamble else segment_options(
            sec_raw["raw_text"],
            sec_raw["type"],
            default_currency=default_currency,
        )

        # Attach images: for now, spread page images across options naively.
        # Phase 5 will use bounding-box proximity for precise image→option linking.
        _attach_images_naive(options, image_path_map)

        parsed_sections.append(
            ParsedSection(
                id=sec_raw["id"],
                title=sec_raw["title"],
                type=sec_raw["type"],
                options=options,
                section_notes=sec_raw["raw_text"] if is_preamble else "",
            )
        )

    total_options = sum(len(s.options) for s in parsed_sections)
    logger.info(
        "[Pipeline] Structured %d sections, %d total options.",
        len(parsed_sections), total_options,
    )

    if total_options == 0:
        warnings.append(
            "No options were extracted. The document layout may require "
            "a different parser or manual structuring."
        )

    return ParsedDocument(
        id=doc_id,
        name=doc_name,
        doc_type=doc_type,
        parser_used=parser_used,
        currencies=currencies,
        sections=parsed_sections,
        raw_page_count=raw.metadata.page_count,
        parse_warnings=warnings,
    )


def _attach_images_naive(
    options: list[ParsedOption],
    image_path_map: dict[int, list[str]],
) -> None:
    """
    Distribute available images across options in round-robin order.
    This is a Phase 1 approximation — Phase 5 will use bbox proximity.
    """
    if not options or not image_path_map:
        return

    all_paths = [path for paths in image_path_map.values() for path in paths]
    if not all_paths:
        return

    for i, opt in enumerate(options):
        if i < len(all_paths):
            opt.image_paths = [all_paths[i]]
