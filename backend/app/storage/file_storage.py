"""
Storage helpers for the parsing pipeline.

Handles:
  - Saving extracted images to /storage/images/{doc_id}/
  - Saving / loading ParsedDocument JSON to /storage/docs/{doc_id}.json
  - File naming (content-hash based for images)
"""
from __future__ import annotations

import hashlib
import logging
from pathlib import Path

from app.core.config import settings
from app.parsers.schema import ParsedDocument, RawDocument

logger = logging.getLogger(__name__)


# ── Image storage ─────────────────────────────────────────────────────────────

def save_images(raw: RawDocument, doc_id: str) -> dict[int, list[str]]:
    """
    Save all images from a RawDocument to disk.

    Images are stored at:  <IMAGES_PATH>/<doc_id>/<sha256_hash>.png

    Returns:
        A dict mapping page_number → list of relative image paths
        (relative to IMAGES_PATH root).
    """
    images_root = Path(settings.images_path) / doc_id
    images_root.mkdir(parents=True, exist_ok=True)

    page_image_map: dict[int, list[str]] = {}

    for page in raw.pages:
        for img in page.images:
            sha = hashlib.sha256(img.data).hexdigest()[:16]
            filename = f"{sha}.png"
            dest = images_root / filename

            if not dest.exists():
                dest.write_bytes(img.data)
                logger.debug("Saved image: %s", dest)

            rel_path = f"{doc_id}/{filename}"
            page_image_map.setdefault(page.page_number, []).append(rel_path)

    total = sum(len(v) for v in page_image_map.values())
    logger.info("[Storage] Saved %d images for doc_id=%s", total, doc_id)
    return page_image_map


# ── Document JSON storage ─────────────────────────────────────────────────────

def save_parsed_document(doc: ParsedDocument) -> Path:
    """
    Serialise a ParsedDocument to JSON and write to:
      <DOCS_PATH>/<doc_id>.json

    Returns:
        The absolute Path of the written file.
    """
    docs_root = Path(settings.docs_path)
    docs_root.mkdir(parents=True, exist_ok=True)

    dest = docs_root / f"{doc.id}.json"
    dest.write_text(
        doc.model_dump_json(indent=2),
        encoding="utf-8",
    )
    logger.info("[Storage] ParsedDocument written: %s (%d bytes)", dest, dest.stat().st_size)
    return dest


def load_parsed_document(doc_id: str) -> ParsedDocument | None:
    """
    Load a ParsedDocument from disk.

    Returns:
        ParsedDocument if the file exists, else None.
    """
    path = Path(settings.docs_path) / f"{doc_id}.json"
    if not path.exists():
        return None
    raw_json = path.read_text(encoding="utf-8")
    return ParsedDocument.model_validate_json(raw_json)


def save_uploaded_pdf(file_bytes: bytes, filename: str, doc_id: str) -> Path:
    """
    Save an uploaded PDF to /storage/uploads/<doc_id>_<filename>.

    Returns:
        Absolute path to the saved file.
    """
    uploads_root = Path(settings.uploads_path)
    uploads_root.mkdir(parents=True, exist_ok=True)

    # Sanitise filename
    safe_name = "".join(c if c.isalnum() or c in "._- " else "_" for c in filename)
    dest = uploads_root / f"{doc_id}_{safe_name}"
    dest.write_bytes(file_bytes)
    logger.info("[Storage] Uploaded PDF saved: %s", dest)
    return dest
