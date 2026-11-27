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
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.database import get_db
from app.models.documents import Document, ParsingJob
from app.storage.file_storage import (
    images_to_pdf, is_image_filename, load_parsed_document, save_parsed_document, save_uploaded_pdf,
)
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


def _check_llm(value: str) -> str:
    """Per-parse LLM provider override. Blank means 'use LLM_PLUGIN from settings' (resolved in the task)."""
    from app.llm.base import _PLUGIN_REGISTRY
    name = value.strip()
    if name and name not in _PLUGIN_REGISTRY:
        raise HTTPException(status_code=400, detail=f"Unknown LLM provider '{name}'. Choose from {list(_PLUGIN_REGISTRY)}.")
    return name


def _get_doc_or_404(doc_id: str, db: Session) -> Document:
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail=f"Document '{doc_id}' not found.")
    return doc


# ── Routes ────────────────────────────────────────────────────────────────────

@router.post("/upload", response_model=DocumentOut, status_code=201)
async def upload_document(
    file: Optional[UploadFile] = File(default=None),
    files: list[UploadFile] = File(default=[]),
    name: str = Form(""),
    description: str = Form(""),
    doc_type: str = Form("jumpchain"),
    parser: str = Form(""),
    structurer: str = Form(""),
    llm: str = Form(""),
    db: Session = Depends(get_db),
):
    """
    Upload a PDF, or one or more images, and enqueue a parse job.

    - `file`        — a PDF (or a single image)
    - `files`       — one or more images (merged in the order given into one image-only PDF); a PDF
                      may also be sent here, but a PDF cannot be combined with images
    - `llm`         — LLM provider for structurer=llm|vision (default: settings.LLM_PLUGIN)
    - `name`        — display name (defaults to filename stem)
    - `description` — optional description
    - `doc_type`    — jumpchain | cyoa | persistent (default: jumpchain)
    - `parser`      — parser plugin override (default: settings.PARSER_PLUGIN)
    - `structurer`  — auto | layout | heuristic | llm (default: settings.STRUCTURER)
    """
    uploads = [f for f in ([file] if file is not None else []) + list(files) if f is not None and f.filename]
    if not uploads:
        raise HTTPException(status_code=400, detail="Upload a PDF or one or more images.")
    pdfs = [f for f in uploads if f.filename.lower().endswith(".pdf")]
    images = [f for f in uploads if is_image_filename(f.filename)]
    if len(pdfs) + len(images) != len(uploads):
        bad = next(f.filename for f in uploads if f not in pdfs and f not in images)
        raise HTTPException(status_code=400, detail=f"'{bad}' is not supported. Upload a PDF or image files (png, jpg, webp, gif, bmp, tiff).")
    if pdfs and images:
        raise HTTPException(status_code=400, detail="Upload either one PDF or a set of images, not both.")
    if len(pdfs) > 1:
        raise HTTPException(status_code=400, detail="Upload one PDF at a time.")

    parser_name = parser.strip() or settings.parser_plugin
    structurer_name = _check_structurer(structurer)
    llm_name = _check_llm(llm)
    doc_id      = str(uuid.uuid4()).replace("-", "")[:16]
    first_name  = uploads[0].filename
    display_name = name.strip() or first_name.rsplit(".", 1)[0]

    # Save file to disk
    blobs = [(f.filename, await f.read()) for f in uploads]
    if any(not data for _, data in blobs):
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    if images:
        try:
            pdf_bytes = await run_in_threadpool(images_to_pdf, blobs)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        filepath = save_uploaded_pdf(pdf_bytes, first_name.rsplit(".", 1)[0] + ".pdf", doc_id)
    else:
        filepath = save_uploaded_pdf(blobs[0][1], first_name, doc_id)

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
    parse_document_task.delay(doc_id, parser_name, structurer_name, llm_name)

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


class BudgetIn(BaseModel):
    amount: float = Field(ge=0, description="starting points of the document's main currency")


@router.put("/{doc_id}/budget")
async def set_starting_budget(doc_id: str, body: BudgetIn, db: Session = Depends(get_db)):
    """
    Set the starting budget of the document's main currency. Use it when the parser could not find the budget
    statement (the parse warning says "No clear starting-budget statement found"). Applies to jumps started
    afterwards; a jump already in progress keeps the budget it was granted.
    """
    _get_doc_or_404(doc_id, db)
    parsed = load_parsed_document(doc_id)
    if not parsed:
        raise HTTPException(status_code=409, detail="Document has not been parsed yet.")
    if not parsed.currencies:
        raise HTTPException(status_code=409, detail="The document has no currency to set a budget for.")
    parsed.currencies[0].starting_budget = round(body.amount, 4)
    parsed.parse_warnings = [w for w in parsed.parse_warnings if "starting-budget statement" not in w]
    save_parsed_document(parsed)
    from app.storage.redis_cache import invalidate_document_cache
    invalidate_document_cache(doc_id)
    return {"currency": parsed.currencies[0].name, "starting_budget": parsed.currencies[0].starting_budget}


@router.post("/{doc_id}/reparse", response_model=JobStatusOut, status_code=202)
async def reparse_document(
    doc_id: str,
    parser: str = Form(""),
    structurer: str = Form(""),
    llm: str = Form(""),
    db: Session = Depends(get_db),
):
    """Re-parse an existing document with a (optionally different) parser."""
    doc = _get_doc_or_404(doc_id, db)

    if doc.status == "parsing":
        raise HTTPException(status_code=409, detail="Document is already being parsed.")

    parser_name = parser.strip() or settings.parser_plugin
    structurer_name = _check_structurer(structurer)
    llm_name = _check_llm(llm)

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
    parse_document_task.delay(doc_id, parser_name, structurer_name, llm_name)

    return JobStatusOut(
        doc_id=doc_id, status="queued", progress_pct=0.0, error_msg=None
    )


@router.delete("/{doc_id}", status_code=204)
async def delete_document(doc_id: str, db: Session = Depends(get_db)):
    """
    Delete a document and everything derived from it (parsed JSON, extracted images, the uploaded file and
    its vector collection). A document that characters have played, or that sits in a jumpchain or an
    inventory, is kept: deleting it would orphan that history (and the database would refuse anyway).
    """
    doc = _get_doc_or_404(doc_id, db)

    from app.models.items import Item
    from app.models.jumpchains import JumpchainJump
    from app.models.sessions import JumpSession
    played = db.query(JumpSession).filter(JumpSession.doc_id == doc_id).count()
    chained = db.query(JumpchainJump).filter(JumpchainJump.doc_id == doc_id).count()
    owned = db.query(Item).filter(Item.source_doc_id == doc_id).count()
    if played or chained or owned:
        parts = [f"{n} {what}" for n, what in ((played, "jump session(s)"), (chained, "jumpchain entr(y/ies)"), (owned, "inventory item(s)")) if n]
        raise HTTPException(
            status_code=409,
            detail=f"This document is still used by {', '.join(parts)}. Abandon or delete those first.",
        )

    from app.storage.file_storage import delete_document_files
    from app.storage.redis_cache import invalidate_document_cache
    invalidate_document_cache(doc_id)
    filepath = doc.filepath
    db.delete(doc)
    db.commit()
    delete_document_files(doc_id, filepath)
