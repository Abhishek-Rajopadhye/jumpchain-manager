"""
Retriever
=========
Embeds a user query and retrieves the most relevant option chunks
from one or more documents' vector collections.

Fallback behaviour: if the configured LLM plugin doesn't support
embeddings (e.g. Claude), or ChromaDB is unreachable, falls back to a
simple keyword-overlap ranking over the ParsedDocument directly. This
keeps /api/ai/build functional even without a fully configured RAG
stack — degraded relevance, but never a hard failure.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from app.llm.base import BaseLLM, get_llm
from app.parsers.schema import ParsedDocument
from app.rag.keyword import Bm25Index
from app.rag.vector_store import VectorStore

logger = logging.getLogger(__name__)


@dataclass
class RetrievedChunk:
    option_id: str
    option_title: str
    section_title: str
    section_type: str
    text: str
    score: float            # higher is better, normalised loosely
    source: str              # "vector" | "keyword" | "hybrid" | "graph"
    doc_id: str = ""         # the document this option belongs to (retrieval never mixes documents' options)
    reason: str = ""         # why it is in the context, e.g. "named in the question", "prerequisite of X"


def retrieve(
    query: str,
    doc_ids: list[str],
    llm_plugin_name: str,
    parsed_docs: dict[str, ParsedDocument] | None = None,
    top_k: int = 8,
) -> list[RetrievedChunk]:
    """
    Retrieve the most relevant chunks for `query` across `doc_ids`.

    Args:
        query: the user's natural-language question.
        doc_ids: documents to search across.
        llm_plugin_name: which LLM plugin to use for embeddings.
        parsed_docs: pre-loaded ParsedDocuments for keyword fallback
                     (avoids re-reading from disk if caller already has them).
        top_k: max chunks to return, combined across all documents.

    Returns:
        List of RetrievedChunk sorted by score descending.
    """
    try:
        llm = get_llm(llm_plugin_name)
        if llm.supports_embeddings():
            return _vector_retrieve(query, doc_ids, llm, top_k)
    except Exception as exc:
        logger.warning("Vector retrieval unavailable (%s) — falling back to keyword search.", exc)

    return _keyword_retrieve(query, doc_ids, parsed_docs or {}, top_k)


def _vector_retrieve(query: str, doc_ids: list[str], llm: BaseLLM, top_k: int) -> list[RetrievedChunk]:
    query_vec = llm.embed([query])[0]

    all_hits: list[RetrievedChunk] = []
    per_doc_k = max(2, top_k // max(len(doc_ids), 1))

    for doc_id in doc_ids:
        store = VectorStore(doc_id)
        try:
            hits = store.query(query_vec, top_k=per_doc_k)
        except RuntimeError as exc:
            logger.warning("Vector query failed for doc %s: %s", doc_id, exc)
            continue

        for h in hits:
            meta = h["metadata"]
            if meta.get("doc_id", doc_id) != doc_id:      # isolation guard: a hit from another document is never used
                logger.warning("Dropped a vector hit from doc %s found in the collection of doc %s.", meta.get("doc_id"), doc_id)
                continue
            # Chroma distance: lower = closer. Convert to a 0-1-ish score.
            score = 1.0 / (1.0 + h["distance"])
            all_hits.append(
                RetrievedChunk(
                    option_id=meta.get("option_id", ""),
                    option_title=meta.get("option_title", ""),
                    section_title=meta.get("section_title", ""),
                    section_type=meta.get("section_type", ""),
                    text=h["text"],
                    score=score,
                    source="vector",
                    doc_id=doc_id,
                )
            )

    all_hits.sort(key=lambda c: c.score, reverse=True)
    return all_hits[:top_k]


def _keyword_retrieve(
    query: str, doc_ids: list[str], parsed_docs: dict[str, ParsedDocument], top_k: int
) -> list[RetrievedChunk]:
    """BM25 over each document's options (see rag/keyword.py); the best hit of every document scores 1.0."""
    scored: list[RetrievedChunk] = []
    for doc_id in doc_ids:
        doc = parsed_docs.get(doc_id)
        if not doc:
            from app.storage.file_storage import load_parsed_document
            doc = load_parsed_document(doc_id)
        if not doc:
            continue
        where = {o.id: (s, o) for s in doc.sections for o in s.options}
        for opt_id, score in Bm25Index(doc).search(query, top_k):
            section, opt = where[opt_id]
            scored.append(RetrievedChunk(
                option_id=opt.id, option_title=opt.title, section_title=section.title, section_type=section.type,
                text=f"{opt.title}: {opt.description}", score=score, source="keyword", doc_id=doc_id,
            ))
    scored.sort(key=lambda c: c.score, reverse=True)
    return scored[:top_k]
