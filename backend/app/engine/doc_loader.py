"""
Document Loader
===============
Loads a ParsedDocument for the rule engine, using Redis cache first.
Raises HTTPException 404/409 with user-friendly messages on failure.
"""
from __future__ import annotations

from fastapi import HTTPException

from app.parsers.schema import ParsedDocument
from app.storage.file_storage import load_parsed_document
from app.storage.redis_cache import get_cached_document


def load_doc_for_engine(doc_id: str) -> ParsedDocument:
    """
    Load a ParsedDocument by doc_id.

    Checks Redis cache first (fast path), falls back to disk.

    Raises:
        HTTPException 409 if the document has not been parsed yet.
        HTTPException 404 if the document data cannot be found.
    """
    # Fast path: Redis
    cached = get_cached_document(doc_id)
    if cached:
        return ParsedDocument.model_validate_json(cached)

    # Slow path: disk
    doc = load_parsed_document(doc_id)
    if not doc:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Document '{doc_id}' has not been parsed yet, or its parsed "
                "data is missing. Upload and parse the document first."
            ),
        )

    # Warm cache for next time
    from app.storage.redis_cache import cache_parsed_document
    cache_parsed_document(doc_id, doc.model_dump_json())

    return doc
