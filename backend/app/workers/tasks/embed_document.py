"""
embed_document_task — Celery task for the RAG embedding pipeline.

Flow:
  1. Update DB: embedding_job.status = 'running'
  2. Load the ParsedDocument from disk
  3. Chunk options into embeddable text + metadata
  4. Embed chunks via the configured LLM plugin
  5. Upsert vectors into ChromaDB (one collection per document)
  6. Update DB: embedding_job.status = 'done'

Gracefully no-ops (marks 'skipped') if the configured LLM plugin
doesn't support embeddings — the RAG retriever falls back to keyword
search in that case, so this isn't a hard failure.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.workers.celery_app import celery_app
from app.db.database import SessionLocal
from app.models.ai import EmbeddingJob
from app.models.documents import Document
from app.storage.file_storage import load_parsed_document
from app.rag.chunker import chunk_document
from app.rag.vector_store import VectorStore
from app.llm.base import get_llm

logger = logging.getLogger(__name__)


@celery_app.task(bind=True, name="embed_document_task", max_retries=2)
def embed_document_task(self, doc_id: str, llm_plugin: str):
    logger.info("[embed_document_task] START doc_id=%s llm=%s", doc_id, llm_plugin)

    db: Session = SessionLocal()
    job = EmbeddingJob(
        id=__import__("uuid").uuid4().hex[:16],
        doc_id=doc_id,
        status="running",
        llm_plugin=llm_plugin,
        started_at=datetime.now(timezone.utc),
    )

    try:
        # Verify document exists
        doc_row = db.query(Document).filter(Document.id == doc_id).first()
        if not doc_row:
            raise ValueError(f"Document {doc_id} not found in DB.")

        db.add(job)
        db.commit()

        # Load parsed document
        parsed = load_parsed_document(doc_id)
        if not parsed:
            raise ValueError(f"No parsed document found on disk for doc_id={doc_id}.")

        # Check embedding support
        llm = get_llm(llm_plugin)
        if not llm.supports_embeddings():
            logger.info(
                "[embed_document_task] LLM '%s' does not support embeddings — skipping.",
                llm_plugin,
            )
            job.status = "skipped"
            job.completed_at = datetime.now(timezone.utc)
            job.error_msg = (
                f"LLM plugin '{llm_plugin}' has no embedding support; "
                "RAG will use keyword fallback for this document."
            )
            db.commit()
            return {"doc_id": doc_id, "status": "skipped"}

        # Chunk
        chunks = chunk_document(parsed)
        if not chunks:
            job.status = "done"
            job.completed_at = datetime.now(timezone.utc)
            db.commit()
            return {"doc_id": doc_id, "status": "done", "chunks": 0}

        # Embed in batches to avoid huge single requests
        BATCH_SIZE = 16
        store = VectorStore(doc_id)
        store.reset(embedded_with=llm_plugin)              # drop vectors of earlier parses / other embedding models
        total_upserted = 0

        for i in range(0, len(chunks), BATCH_SIZE):
            batch = chunks[i : i + BATCH_SIZE]
            texts = [c.text for c in batch]
            vectors = llm.embed(texts)
            store.upsert(
                ids=[c.chunk_id for c in batch],
                embeddings=vectors,
                documents=texts,
                metadatas=[c.metadata for c in batch],
            )
            total_upserted += len(batch)
            logger.debug(
                "[embed_document_task] Embedded batch %d-%d of %d",
                i, i + len(batch), len(chunks),
            )

        job.status = "done"
        job.completed_at = datetime.now(timezone.utc)
        db.commit()

        logger.info(
            "[embed_document_task] COMPLETE doc_id=%s — %d chunks embedded",
            doc_id, total_upserted,
        )
        return {"doc_id": doc_id, "status": "done", "chunks": total_upserted}

    except Exception as exc:
        logger.exception("[embed_document_task] FAILED doc_id=%s: %s", doc_id, exc)
        try:
            job.status = "failed"
            job.error_msg = str(exc)
            job.completed_at = datetime.now(timezone.utc)
            db.commit()
        except Exception as db_exc:
            logger.error("Could not update embedding job failure state: %s", db_exc)
        # Don't retry indefinitely — embedding failures are often config issues
        # (missing API key, unreachable Chroma) that retries won't fix.
        return {"doc_id": doc_id, "status": "failed", "error": str(exc)}

    finally:
        db.close()
