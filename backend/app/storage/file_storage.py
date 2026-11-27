"""
Storage helpers for the parsing pipeline.

Handles:
  - Saving extracted images to /storage/images/{doc_id}/
  - Saving / loading ParsedDocument JSON to /storage/docs/{doc_id}.json
  - File naming (content-hash based for images)
"""
from __future__ import annotations

import hashlib
import io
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


# ── Image uploads -> one image-only PDF ──────────────────────────────────────

IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff")


def is_image_filename(name: str) -> bool:
    return (name or "").lower().endswith(IMAGE_EXTENSIONS)


def images_to_pdf(files: list[tuple[str, bytes]]) -> bytes:
    """
    Merge image files, in the order given, into one PDF with one page per image.

    Each page has the image's own pixel size, so nothing is resampled apart from format normalisation
    (JPEG stays JPEG, everything else becomes PNG; transparency is flattened onto white). The result
    is an image-only PDF, which the rest of the pipeline already knows how to handle.

    Raises ValueError for an empty list or a file that is not a readable image.
    """
    import fitz
    from PIL import Image, ImageOps, UnidentifiedImageError

    if not files:
        raise ValueError("No images were provided.")

    pdf = fitz.open()
    try:
        for name, data in files:
            try:
                img = Image.open(io.BytesIO(data))
                img.load()
            except (UnidentifiedImageError, OSError) as exc:
                raise ValueError(f"'{name}' is not a readable image.") from exc
            was_jpeg = (img.format or "").upper() in ("JPEG", "MPO")
            img = ImageOps.exif_transpose(img)            # honour phone-camera rotation
            if img.mode in ("RGBA", "LA", "P"):
                rgba = img.convert("RGBA")
                flat = Image.new("RGB", rgba.size, (255, 255, 255))
                flat.paste(rgba, mask=rgba.getchannel("A"))
                img, was_jpeg = flat, False
            else:
                img = img.convert("RGB")
            buf = io.BytesIO()
            if was_jpeg:
                img.save(buf, format="JPEG", quality=92)
            else:
                img.save(buf, format="PNG")
            w, h = img.size
            page = pdf.new_page(width=w, height=h)
            page.insert_image(fitz.Rect(0, 0, w, h), stream=buf.getvalue())
        return pdf.tobytes(deflate=True)
    finally:
        pdf.close()


# ── Cleanup ───────────────────────────────────────────────────────────────────

def delete_document_files(doc_id: str, upload_path: str | None = None) -> None:
    """Best-effort removal of everything stored for a document. Never raises: leftovers are only wasted disk."""
    import shutil

    def attempt(what: str, fn) -> None:
        try:
            fn()
        except FileNotFoundError:
            pass
        except Exception as exc:                                   # noqa: BLE001
            logger.warning("[Storage] Could not remove %s for %s: %s", what, doc_id, exc)

    attempt("parsed JSON", lambda: (Path(settings.docs_path) / f"{doc_id}.json").unlink())
    attempt("images", lambda: shutil.rmtree(Path(settings.images_path) / doc_id, ignore_errors=True))
    if upload_path:
        attempt("uploaded file", lambda: Path(upload_path).unlink())

    def drop_vectors() -> None:
        from app.rag.vector_store import VectorStore
        VectorStore(doc_id).delete_collection()                    # already logs and swallows its own failures
    attempt("vector collection", drop_vectors)
