"""
Document API routes — Phase 1 full implementation.

Endpoints:
  POST /api/documents/upload      Upload PDF + trigger parse
  GET  /api/documents/            List all documents
  GET  /api/documents/{id}        Document metadata
  GET  /api/documents/{id}/status Parse job status (poll or WS)
  GET  /api/documents/{id}/data   Full parsed JSON (Redis-cached)
  POST /api/documents/{id}/reparse Re-parse with new parser
  DELETE /api/documents/{id}      Delete document
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.database import get_db
from app.models.documents import Document, ParsingJob
from app.storage.file_storage import load_parsed_document, save_parsed_document, save_uploaded_pdf
from app.storage.redis_cache import get_cached_document, get_parse_status

router = APIRouter(prefix="/api/documents", tags=["documents"])


# ── Response models ───────────────────────────────────────────────────────────

class DocumentOut(BaseModel):
    id: str
    name: str
    description: Optional[str]
    doc_type: str
    status: str
    parser_used: Optional[str]
    parsed_at: Optional[datetime]
    error_msg: Optional[str]
    created_at: datetime


class JobStatusOut(BaseModel):
    doc_id: str
    status: str
    progress_pct: float
    error_msg: Optional[str]


# ── Helpers ───────────────────────────────────────────────────────────────────

def _check_structurer(value: str) -> str:
    from app.parsers.structuring.pipeline import STRUCTURERS
    name = value.strip() or settings.structurer
    if name not in STRUCTURERS:
        raise HTTPException(status_code=400, detail=f"Unknown structurer '{name}'. Choose from {list(STRUCTURERS)}.")
    return name


def _get_doc_or_404(doc_id: str, db: Session) -> Document:
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail=f"Document '{doc_id}' not found.")
    return doc


# ── Routes ────────────────────────────────────────────────────────────────────

@router.post("/upload", response_model=DocumentOut, status_code=201)
async def upload_document(
    file: UploadFile = File(...),
    name: str = Form(""),
    description: str = Form(""),
    doc_type: str = Form("jumpchain"),
    parser: str = Form(""),
    structurer: str = Form(""),
    db: Session = Depends(get_db),
):
    """
    Upload a PDF and enqueue a parse job.

    - `file`        — the PDF file
    - `name`        — display name (defaults to filename stem)
    - `description` — optional description
    - `doc_type`    — jumpchain | cyoa | persistent (default: jumpchain)
    - `parser`      — parser plugin override (default: settings.PARSER_PLUGIN)
    - `structurer`  — auto | layout | heuristic | llm (default: settings.STRUCTURER)
    """
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are accepted.")

    parser_name = parser.strip() or settings.parser_plugin
    structurer_name = _check_structurer(structurer)
    doc_id      = str(uuid.uuid4()).replace("-", "")[:16]
    display_name = name.strip() or file.filename.rsplit(".", 1)[0]

    # Save file to disk
    file_bytes = await file.read()
    if not file_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    filepath = save_uploaded_pdf(file_bytes, file.filename, doc_id)

    # Create DB record
    doc = Document(
        id=doc_id,
        name=display_name,
        description=description.strip() or None,
        filepath=str(filepath),
        doc_type=doc_type,
        status="pending",
    )
    job = ParsingJob(
        id=str(uuid.uuid4()).replace("-", "")[:16],
        doc_id=doc_id,
        status="queued",
        parser_used=parser_name,
    )
    db.add(doc)
    db.add(job)
    db.commit()
    db.refresh(doc)

    # Enqueue Celery task
    from app.workers.tasks.parse_document import parse_document_task
    parse_document_task.delay(doc_id, parser_name, structurer_name)

    return doc


@router.get("/", response_model=list[DocumentOut])
async def list_documents(
    status: Optional[str] = None,
    db: Session = Depends(get_db),
):
    q = db.query(Document)
    if status:
        q = q.filter(Document.status == status)
    return q.order_by(Document.created_at.desc()).all()


@router.get("/{doc_id}", response_model=DocumentOut)
async def get_document(doc_id: str, db: Session = Depends(get_db)):
    return _get_doc_or_404(doc_id, db)


@router.get("/{doc_id}/status", response_model=JobStatusOut)
async def document_status(doc_id: str, db: Session = Depends(get_db)):
    """
    Poll parse job status. Reads from Redis cache first (fast),
    falls back to DB query.
    """
    _get_doc_or_404(doc_id, db)  # 404 if doc doesn't exist

    cached = get_parse_status(doc_id)
    if cached:
        return JobStatusOut(
            doc_id=doc_id,
            status=cached.get("status", "unknown"),
            progress_pct=cached.get("progress", 0.0),
            error_msg=None,
        )

    # Fallback: DB
    job = (
        db.query(ParsingJob)
        .filter(ParsingJob.doc_id == doc_id)
        .order_by(ParsingJob.id.desc())
        .first()
    )
    if not job:
        raise HTTPException(status_code=404, detail="No parsing job found for this document.")

    return JobStatusOut(
        doc_id=doc_id,
        status=job.status,
        progress_pct=job.progress_pct,
        error_msg=job.error_msg,
    )


@router.get("/{doc_id}/data")
async def document_data(doc_id: str, db: Session = Depends(get_db)):
    """
    Return the full ParsedDocument JSON.
    Checks Redis cache first, falls back to disk.
    """
    doc = _get_doc_or_404(doc_id, db)

    if doc.status != "parsed":
        raise HTTPException(
            status_code=409,
            detail=f"Document is not yet parsed (status: {doc.status}).",
        )

    # Try Redis cache
    cached_json = get_cached_document(doc_id)
    if cached_json:
        import json
        return JSONResponse(content=json.loads(cached_json))

    # Fall back to disk
    parsed = load_parsed_document(doc_id)
    if not parsed:
        raise HTTPException(
            status_code=500,
            detail="Parsed document file not found on disk — try re-parsing.",
        )

    # Warm the cache
    from app.storage.redis_cache import cache_parsed_document
    cache_parsed_document(doc_id, parsed.model_dump_json())

    return JSONResponse(content=parsed.model_dump())


class StipendIn(BaseModel):
    amount: float = Field(ge=0, description="0 removes the stipend")
    currency: Optional[str] = Field(default=None, pattern=r"^[A-Za-z]{1,4}$", description="blank = the document's main currency")


@router.put("/{doc_id}/sections/{section_id}/stipend")
async def set_section_stipend(doc_id: str, section_id: str, body: StipendIn, db: Session = Depends(get_db)):
    """
    Set (or clear) a section's stipend: points that can only be spent on that section's options and are
    used before the main budget. Detected automatically from phrases like "a 400 CP stipend to spend in
    this section"; use this when a document words it differently or the parser missed it.
    """
    _get_doc_or_404(doc_id, db)
    parsed = load_parsed_document(doc_id)
    if not parsed:
        raise HTTPException(status_code=409, detail="Document has not been parsed yet.")
    sec = next((s for s in parsed.sections if s.id == section_id), None)
    if not sec:
        raise HTTPException(status_code=404, detail=f"Section '{section_id}' not found.")

    main = parsed.currencies[0].name if parsed.currencies else "CP"
    cur = (body.currency or "").strip().upper()
    sec.stipend = round(body.amount, 4)
    sec.stipend_currency = "" if (not cur or cur == main or body.amount == 0) else cur
    save_parsed_document(parsed)

    from app.storage.redis_cache import invalidate_document_cache
    invalidate_document_cache(doc_id)

    # sessions already in progress get their wallet brought in line with the new stipend
    from app.engine.ledger import sync_session
    from app.models.sessions import JumpSession
    resynced = 0
    for sess in db.query(JumpSession).filter(JumpSession.doc_id == doc_id, JumpSession.status == "in_progress").all():
        if sync_session(db, sess, doc=parsed) is not None:
            resynced += 1
    return {"section_id": sec.id, "title": sec.title, "stipend": sec.stipend,
            "stipend_currency": sec.stipend_currency or main, "sessions_updated": resynced}


@router.post("/{doc_id}/reparse", response_model=JobStatusOut, status_code=202)
async def reparse_document(
    doc_id: str,
    parser: str = Form(""),
    structurer: str = Form(""),
    db: Session = Depends(get_db),
):
    """Re-parse an existing document with a (optionally different) parser."""
    doc = _get_doc_or_404(doc_id, db)

    if doc.status == "parsing":
        raise HTTPException(status_code=409, detail="Document is already being parsed.")

    parser_name = parser.strip() or settings.parser_plugin
    structurer_name = _check_structurer(structurer)

    # Invalidate caches
    from app.storage.redis_cache import invalidate_document_cache
    invalidate_document_cache(doc_id)

    # New job
    job = ParsingJob(
        id=str(uuid.uuid4()).replace("-", "")[:16],
        doc_id=doc_id,
        status="queued",
        parser_used=parser_name,
    )
    doc.status = "pending"
    doc.error_msg = None
    db.add(job)
    db.commit()

    from app.workers.tasks.parse_document import parse_document_task
    parse_document_task.delay(doc_id, parser_name, structurer_name)

    return JobStatusOut(
        doc_id=doc_id, status="queued", progress_pct=0.0, error_msg=None
    )


@router.delete("/{doc_id}", status_code=204)
async def delete_document(doc_id: str, db: Session = Depends(get_db)):
    doc = _get_doc_or_404(doc_id, db)

    from app.storage.redis_cache import invalidate_document_cache
    invalidate_document_cache(doc_id)

    db.delete(doc)
    db.commit()
