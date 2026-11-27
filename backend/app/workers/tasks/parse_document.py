"""
parse_document_task — Celery task for the PDF parsing pipeline.

Flow:
  1. Update DB: parsing_job.status = 'running'
  2. Load the configured parser plugin
  3. Run BaseParser.parse()  → RawDocument          [progress: 20%]
  4. Save extracted images to /storage/images/       [progress: 40%]
  5. Run structuring pipeline → ParsedDocument       [progress: 70%]
  6. Save ParsedDocument JSON to /storage/docs/      [progress: 85%]
  7. Cache in Redis                                  [progress: 90%]
  8. Update DB: document.status = 'parsed'           [progress: 100%]
  9. Enqueue embed_document_task for Phase 4 RAG
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core.config import settings
from app.workers.celery_app import celery_app
from app.db.database import SessionLocal
from app.models.documents import Document, ParsingJob
from app.parsers.base import get_parser
from app.parsers.structuring.pipeline import structure_document
from app.storage.file_storage import save_images, save_parsed_document
from app.storage.redis_cache import cache_parsed_document, set_parse_status

logger = logging.getLogger(__name__)


def _update_job(db: Session, job: ParsingJob, **kwargs) -> None:
    for k, v in kwargs.items():
        setattr(job, k, v)
    db.commit()


@celery_app.task(bind=True, name="parse_document_task", max_retries=2)
def parse_document_task(self, doc_id: str, parser_name: str, structurer: str = "auto", llm_plugin: str = ""):
    logger.info("[parse_document_task] START doc_id=%s parser=%s structurer=%s llm=%s",
                doc_id, parser_name, structurer, llm_plugin or "(default)")

    db: Session = SessionLocal()
    job: ParsingJob | None = None

    try:
        # ── Fetch DB records ──────────────────────────────────────────────────
        doc = db.query(Document).filter(Document.id == doc_id).first()
        if not doc:
            raise ValueError(f"Document {doc_id} not found in DB.")

        job = (
            db.query(ParsingJob)
            .filter(ParsingJob.doc_id == doc_id)
            .order_by(ParsingJob.id.desc())
            .first()
        )
        if not job:
            raise ValueError(f"No ParsingJob found for doc_id={doc_id}.")

        _update_job(db, job, status="running", started_at=datetime.now(timezone.utc))
        set_parse_status(doc_id, "running", 5.0)
        doc.status = "parsing"
        db.commit()

        # ── Stage 1: Parse PDF ────────────────────────────────────────────────
        logger.info("[parse_document_task] Loading parser plugin: %s", parser_name)
        parser = get_parser(parser_name)

        raw = parser.parse(doc.filepath)
        _update_job(db, job, progress_pct=20.0)
        set_parse_status(doc_id, "running", 20.0)
        logger.info("[parse_document_task] Raw extraction done — %d pages", len(raw.pages))

        # ── Stage 2: Save images ──────────────────────────────────────────────
        image_path_map = save_images(raw, doc_id)
        _update_job(db, job, progress_pct=40.0)
        set_parse_status(doc_id, "running", 40.0)

        # ── Stage 3: Structure document ───────────────────────────────────────
        parsed_doc = structure_document(
            raw=raw,
            doc_id=doc_id,
            doc_name=doc.name,
            doc_type=doc.doc_type,
            parser_used=parser_name,
            structurer=structurer,
            llm_plugin=llm_plugin or settings.llm_plugin,
            image_path_map=image_path_map,
        )
        _update_job(db, job, progress_pct=70.0)
        set_parse_status(doc_id, "running", 70.0)

        # ── Stage 4: Persist JSON ─────────────────────────────────────────────
        save_parsed_document(parsed_doc)
        _update_job(db, job, progress_pct=85.0)
        set_parse_status(doc_id, "running", 85.0)

        # ── Stage 5: Cache ────────────────────────────────────────────────────
        cache_parsed_document(doc_id, parsed_doc.model_dump_json())
        _update_job(db, job, progress_pct=90.0)
        set_parse_status(doc_id, "running", 90.0)

        # ── Stage 6: Finalise DB ──────────────────────────────────────────────
        now = datetime.now(timezone.utc)
        doc.status      = "parsed"
        doc.parsed_at   = now
        doc.parser_used = parsed_doc.parser_used
        _update_job(db, job, status="done", progress_pct=100.0, completed_at=now)
        set_parse_status(doc_id, "parsed", 100.0)

        # ── Stage 7: Enqueue RAG embedding (Phase 4) ──────────────────────────
        from app.workers.tasks.embed_document import embed_document_task
        embed_document_task.delay(doc_id, settings.llm_plugin)

        logger.info("[parse_document_task] COMPLETE doc_id=%s", doc_id)
        return {
            "doc_id":   doc_id,
            "status":   "parsed",
            "sections": len(parsed_doc.sections),
            "options":  sum(len(s.options) for s in parsed_doc.sections),
            "warnings": parsed_doc.parse_warnings,
        }

    except Exception as exc:
        logger.exception("[parse_document_task] FAILED doc_id=%s: %s", doc_id, exc)

        # Update DB failure state
        try:
            if job:
                _update_job(
                    db, job,
                    status="failed",
                    error_msg=str(exc),
                    completed_at=datetime.now(timezone.utc),
                )
            doc_row = db.query(Document).filter(Document.id == doc_id).first()
            if doc_row:
                doc_row.status    = "failed"
                doc_row.error_msg = str(exc)
                db.commit()
            set_parse_status(doc_id, "failed", 0.0)
        except Exception as db_exc:
            logger.error("Could not update failure state: %s", db_exc)

        if isinstance(exc, (ValueError, ImportError)):
            # configuration / input problems: retrying the same thing cannot succeed
            return {"doc_id": doc_id, "status": "failed", "error": str(exc)}
        raise self.retry(exc=exc, countdown=10)

    finally:
        db.close()
