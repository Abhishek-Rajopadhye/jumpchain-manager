"""
AI API — Phase 5 full implementation.

Endpoints:
  POST /api/ai/build               Suggest a build for a document, grounded via RAG
  POST /api/ai/critique             Critique an active session's current selections
  GET  /api/ai/sessions/{char_id}   AI conversation history for a character
"""
from __future__ import annotations

import json
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.database import get_db
from app.models.ai import AISession
from app.models.sessions import JumpSession
from app.engine.doc_loader import load_doc_for_engine
from app.engine.snapshot import build_snapshot
from app.engine.rule_engine import RuleEngine
from app.llm.base import get_llm
from app.rag.retriever import retrieve
from app.rag.prompt_builder import build_prompt, critique_prompt

router = APIRouter(prefix="/api/ai", tags=["ai"])


# ── Request bodies ────────────────────────────────────────────────────────────

class BuildRequest(BaseModel):
    query: str
    doc_ids: list[str]
    character_id: Optional[str] = None
    character_name: str = ""
    llm_plugin: Optional[str] = None      # override settings.llm_plugin
    max_tokens: int = 1024

class CritiqueRequest(BaseModel):
    session_id: str
    query: str = ""
    llm_plugin: Optional[str] = None
    max_tokens: int = 1024


# ── Helpers ───────────────────────────────────────────────────────────────────

def _save_ai_session(db: Session, character_id: Optional[str], prompt: str,
                      response: str, doc_ids: list[str], llm_plugin: str) -> AISession:
    sess = AISession(
        id=uuid.uuid4().hex[:16],
        character_id=character_id,
        prompt=prompt,
        response=response,
        docs_used=json.dumps(doc_ids),
        llm_plugin=llm_plugin,
    )
    db.add(sess)
    db.commit()
    db.refresh(sess)
    return sess


# ── Routes ────────────────────────────────────────────────────────────────────

@router.post("/build")
async def build_suggestion(body: BuildRequest, db: Session = Depends(get_db)):
    """
    Suggest a build for one or more documents, grounded in retrieved
    options via RAG (vector search if available, keyword fallback otherwise).
    """
    if not body.doc_ids:
        raise HTTPException(status_code=400, detail="At least one doc_id is required.")

    llm_name = body.llm_plugin or settings.llm_plugin

    try:
        llm = get_llm(llm_name)
    except (ValueError, ImportError) as e:
        raise HTTPException(status_code=400, detail=str(e))

    # Retrieve relevant chunks
    chunks = retrieve(body.query, body.doc_ids, llm_name, top_k=10)

    # Get budget summary if a character is specified and has a wallet
    budget_summary = None
    if body.character_id:
        from app.models.currencies import Currency
        wallets = db.query(Currency).filter(Currency.character_id == body.character_id).all()
        budget_summary = {w.currency_name: {"available": w.available} for w in wallets}

    system_prompt, user_prompt = build_prompt(
        query=body.query,
        chunks=chunks,
        budget_summary=budget_summary,
        character_name=body.character_name,
    )

    try:
        response_text = llm.chat(system_prompt, user_prompt, max_tokens=body.max_tokens)
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))

    ai_sess = _save_ai_session(
        db, body.character_id, body.query, response_text, body.doc_ids, llm_name
    )

    return {
        "ai_session_id": ai_sess.id,
        "response": response_text,
        "sources": [
            {
                "option_id": c.option_id,
                "option_title": c.option_title,
                "section_title": c.section_title,
                "retrieval_method": c.source,
            }
            for c in chunks
        ],
        "llm_plugin": llm_name,
    }


@router.post("/critique")
async def build_critique(body: CritiqueRequest, db: Session = Depends(get_db)):
    """
    Critique the current selections in an active jump session.
    Pulls live selection state via the Rule Engine, retrieves
    supplementary context, and asks the LLM to assess the build.
    """
    sess = db.get(JumpSession, body.session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found.")

    llm_name = body.llm_plugin or settings.llm_plugin

    try:
        llm = get_llm(llm_name)
    except (ValueError, ImportError) as e:
        raise HTTPException(status_code=400, detail=str(e))

    doc = load_doc_for_engine(sess.doc_id)
    engine = RuleEngine(doc)
    snap = build_snapshot(sess, db)

    selected_options = []
    for opt_id in snap.selected_option_ids:
        opt = engine._option_map.get(opt_id)
        if opt:
            selected_options.append({
                "option_id": opt.id, "title": opt.title,
                "cost": opt.cost, "currency": opt.currency,
            })

    budget_summary = engine.get_budget_summary(snap)

    # Retrieve context for potential complementary suggestions
    retrieval_query = body.query or "What other options would complement this build?"
    chunks = retrieve(retrieval_query, [sess.doc_id], llm_name, parsed_docs={sess.doc_id: doc}, top_k=8)

    system_prompt, user_prompt = critique_prompt(
        query=body.query,
        chunks=chunks,
        selected_options=selected_options,
        budget_summary=budget_summary,
    )

    try:
        response_text = llm.chat(system_prompt, user_prompt, max_tokens=body.max_tokens)
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))

    ai_sess = _save_ai_session(
        db, sess.character_id, body.query or "[critique]", response_text, [sess.doc_id], llm_name
    )

    return {
        "ai_session_id": ai_sess.id,
        "response": response_text,
        "selected_options": selected_options,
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
                "created_at": s.created_at.isoformat(),
            }
            for s in sessions
        ],
    }
