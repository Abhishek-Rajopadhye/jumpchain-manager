"""
AI API.

Endpoints:
  POST /api/ai/build               Suggest a build for one or more documents, grounded by retrieval
  POST /api/ai/critique            Critique an active session's current selections
  POST /api/ai/retrieve            Run retrieval only (no LLM call) in several modes, to compare them
  POST /api/ai/eval                Score retrieval modes on generated golden questions for one document
  GET  /api/ai/sessions/{char_id}  AI conversation history for a character (with how each answer was grounded)

Retrieval modes (see app/rag/pipeline.py): keyword, vector, hybrid, graph. The default is `graph`, which falls
back to keyword search with a note when embeddings are unavailable, so a question is never refused for that.
"""
from __future__ import annotations

import json
import time
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.database import get_db
from app.engine.doc_loader import load_doc_for_engine
from app.engine.rule_engine import RuleEngine
from app.engine.snapshot import build_snapshot
from app.llm.base import get_llm
from app.models.ai import AISession
from app.models.sessions import JumpSession
from app.parsers.schema import ParsedDocument
from app.rag.eval import evaluate
from app.rag.pipeline import RagPipeline, RetrievalMode, RetrievalResult
from app.rag.prompt_builder import build_prompt, critique_prompt

router = APIRouter(prefix="/api/ai", tags=["ai"])

ALL_MODES = [m.value for m in RetrievalMode]


# ── Request bodies ────────────────────────────────────────────────────────────

class BuildRequest(BaseModel):
    query: str
    doc_ids: list[str]
    character_id: Optional[str] = None
    character_name: str = ""
    llm_plugin: Optional[str] = None      # override settings.llm_plugin
    retrieval_mode: RetrievalMode = RetrievalMode.GRAPH
    top_k: int = Field(default=10, ge=1, le=40)
    max_tokens: int = 1024

class CritiqueRequest(BaseModel):
    session_id: str
    query: str = ""
    llm_plugin: Optional[str] = None
    retrieval_mode: RetrievalMode = RetrievalMode.GRAPH
    max_tokens: int = 1024

class RetrieveRequest(BaseModel):
    query: str
    doc_ids: list[str]
    modes: list[RetrievalMode] = Field(default_factory=lambda: list(RetrievalMode))
    llm_plugin: Optional[str] = None
    top_k: int = Field(default=10, ge=1, le=40)

class EvalRequest(BaseModel):
    doc_id: str
    modes: list[RetrievalMode] = Field(default_factory=lambda: [RetrievalMode.KEYWORD, RetrievalMode.HYBRID, RetrievalMode.GRAPH])
    llm_plugin: Optional[str] = None
    k: int = Field(default=8, ge=1, le=30)
    per_kind: int = Field(default=6, ge=1, le=20)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _load_docs(doc_ids: list[str]) -> dict[str, ParsedDocument]:
    """Parsed documents that can be loaded; the others are skipped (the pipeline reports them in its notes)."""
    docs: dict[str, ParsedDocument] = {}
    for d in doc_ids:
        try:
            docs[d] = load_doc_for_engine(d)
        except HTTPException:
            continue
    return docs


def _llm_or_400(name: str):
    try:
        return get_llm(name)
    except (ValueError, ImportError) as e:
        raise HTTPException(status_code=400, detail=str(e))


def _source(c) -> dict:
    return {
        "option_id": c.option_id, "option_title": c.option_title, "section_title": c.section_title,
        "doc_id": c.doc_id, "retrieval_method": c.source, "reason": c.reason, "score": round(c.score, 4),
    }


def _retrieval_payload(res: RetrievalResult) -> dict:
    return {
        "requested_mode": res.requested_mode, "mode": res.mode, "intent": res.intent, "notes": res.notes,
        "timings_ms": res.timings_ms, "facts": res.facts,
    }


def _save_ai_session(db: Session, character_id: Optional[str], prompt: str, response: str,
                     doc_ids: list[str], llm_plugin: str, run: Optional[dict] = None) -> AISession:
    sess = AISession(
        id=uuid.uuid4().hex[:16],
        character_id=character_id,
        prompt=prompt,
        response=response,
        docs_used=json.dumps(doc_ids),
        llm_plugin=llm_plugin,
        run_json=json.dumps(run) if run else None,
    )
    db.add(sess)
    db.commit()
    db.refresh(sess)
    return sess


# ── Routes ────────────────────────────────────────────────────────────────────

@router.post("/build")
async def build_suggestion(body: BuildRequest, db: Session = Depends(get_db)):
    """Suggest a build for one or more documents, grounded in the retrieval mode chosen (default: graph)."""
    if not body.doc_ids:
        raise HTTPException(status_code=400, detail="At least one doc_id is required.")

    llm_name = body.llm_plugin or settings.llm_plugin
    llm = _llm_or_400(llm_name)

    docs = await run_in_threadpool(_load_docs, body.doc_ids)
    if not docs:
        raise HTTPException(status_code=409, detail="None of the selected documents has been parsed yet.")
    pipeline = RagPipeline(docs, llm_name)
    result = await run_in_threadpool(pipeline.retrieve, body.query, body.doc_ids, body.retrieval_mode, body.top_k)

    budget_summary = None
    if body.character_id:
        from app.models.currencies import Currency
        wallets = db.query(Currency).filter(Currency.character_id == body.character_id).all()
        budget_summary = {w.currency_name: {"available": w.available} for w in wallets}

    system_prompt, user_prompt = build_prompt(
        query=body.query, chunks=result.chunks, budget_summary=budget_summary,
        character_name=body.character_name, facts=result.facts,
    )

    t0 = time.perf_counter()
    try:
        response_text = await run_in_threadpool(llm.chat, system_prompt, user_prompt, max_tokens=body.max_tokens)   # can take a minute
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))
    result.timings_ms["llm"] = round((time.perf_counter() - t0) * 1000, 1)

    payload = _retrieval_payload(result)
    run = {**payload, "sources": [_source(c) for c in result.chunks]}
    ai_sess = _save_ai_session(db, body.character_id, body.query, response_text, body.doc_ids, llm_name, run)

    return {
        "ai_session_id": ai_sess.id,
        "response": response_text,
        "sources": run["sources"],
        "retrieval": payload,
        "llm_plugin": llm_name,
    }


@router.post("/retrieve")
async def compare_retrieval(body: RetrieveRequest):
    """Run retrieval alone in each requested mode and return what each would put in front of the LLM."""
    if not body.doc_ids:
        raise HTTPException(status_code=400, detail="At least one doc_id is required.")
    llm_name = body.llm_plugin or settings.llm_plugin
    docs = await run_in_threadpool(_load_docs, body.doc_ids)
    if not docs:
        raise HTTPException(status_code=409, detail="None of the selected documents has been parsed yet.")
    pipeline = RagPipeline(docs, llm_name)

    def run_all() -> dict:
        out = {}
        for mode in body.modes:
            res = pipeline.retrieve(body.query, body.doc_ids, mode, body.top_k)
            out[mode.value] = {**_retrieval_payload(res), "sources": [_source(c) for c in res.chunks]}
        return out

    return {"query": body.query, "top_k": body.top_k, "results": await run_in_threadpool(run_all)}


@router.post("/eval")
async def evaluate_retrieval(body: EvalRequest):
    """Score retrieval modes on questions generated from the document's own graph (see app/rag/eval.py for what that does and does not show)."""
    llm_name = body.llm_plugin or settings.llm_plugin
    docs = await run_in_threadpool(_load_docs, [body.doc_id])
    if body.doc_id not in docs:
        raise HTTPException(status_code=409, detail="That document has not been parsed yet.")
    report = await run_in_threadpool(evaluate, docs[body.doc_id], [m.value for m in body.modes], body.k, body.per_kind,
                                     RagPipeline(docs, llm_name))
    return report.to_dict()


@router.post("/critique")
async def build_critique(body: CritiqueRequest, db: Session = Depends(get_db)):
    """
    Critique the current selections in an active jump session. Retrieval gets the build itself: in graph mode the
    prompt says which prerequisites are missing, which picks conflict and which options just became available.
    """
    sess = db.get(JumpSession, body.session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found.")

    llm_name = body.llm_plugin or settings.llm_plugin
    llm = _llm_or_400(llm_name)

    doc = load_doc_for_engine(sess.doc_id)
    engine = RuleEngine(doc)
    snap = build_snapshot(sess, db)

    selected_options = []
    for opt_id in snap.selected_option_ids:
        opt = engine.get_option(opt_id)
        if opt:
            selected_options.append({
                "option_id": opt.id, "title": opt.title,
                "cost": opt.cost, "currency": opt.currency,
            })

    budget_summary = engine.get_budget_summary(snap)

    retrieval_query = body.query or "What other options would complement this build?"
    pipeline = RagPipeline({sess.doc_id: doc}, llm_name)
    result = await run_in_threadpool(pipeline.retrieve, retrieval_query, [sess.doc_id], body.retrieval_mode, 8,
                                     set(snap.selected_option_ids))

    system_prompt, user_prompt = critique_prompt(
        query=body.query, chunks=result.chunks, selected_options=selected_options,
        budget_summary=budget_summary, facts=result.facts,
    )

    try:
        response_text = await run_in_threadpool(llm.chat, system_prompt, user_prompt, max_tokens=body.max_tokens)
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))

    payload = _retrieval_payload(result)
    run = {**payload, "sources": [_source(c) for c in result.chunks]}
    ai_sess = _save_ai_session(db, sess.character_id, body.query or "[critique]", response_text, [sess.doc_id], llm_name, run)

    return {
        "ai_session_id": ai_sess.id,
        "response": response_text,
        "selected_options": selected_options,
        "retrieval": payload,
        "llm_plugin": llm_name,
    }


@router.get("/sessions/{character_id}")
async def ai_history(character_id: str, db: Session = Depends(get_db)):
    """Return all past AI conversations for a character, newest first."""
    sessions = (
        db.query(AISession)
        .filter(AISession.character_id == character_id)
        .order_by(AISession.created_at.desc())
        .all()
    )
    return {
        "character_id": character_id,
        "sessions": [
            {
                "id": s.id,
                "prompt": s.prompt,
                "response": s.response,
                "docs_used": json.loads(s.docs_used) if s.docs_used else [],
                "llm_plugin": s.llm_plugin,
                "run": json.loads(s.run_json) if s.run_json else None,
                "created_at": s.created_at.isoformat(),
            }
            for s in sessions
        ],
    }
