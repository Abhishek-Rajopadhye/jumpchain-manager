"""
Sessions API — Phase 2 full implementation.

Endpoints:
  POST   /api/sessions/                         Open a new jump session
  GET    /api/sessions/?character_id=&status=   List sessions
  GET    /api/sessions/{id}                     Session detail + selections
  POST   /api/sessions/{id}/complete            Mark completed
  POST   /api/sessions/{id}/abandon             Abandon + reverse currency
  GET    /api/sessions/{id}/selections          List selections
  POST   /api/sessions/{id}/selections          Add a selection (debit wallet)
  DELETE /api/sessions/{id}/selections/{sel_id} Remove a selection (refund)
  POST   /api/sessions/{id}/grants              Manually grant extra currency
"""
from __future__ import annotations
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session as DBSession
from app.db.database import get_db
from app.engine.ledger import sync_session
from app.repositories.session_repo import SessionRepository
from app.repositories.selection_repo import SelectionRepository

router = APIRouter(prefix="/api/sessions", tags=["sessions"])


def _or_404(obj, label="Resource"):
    if not obj:
        raise HTTPException(status_code=404, detail=f"{label} not found.")
    return obj

def _sel_out(s) -> dict:
    return {
        "id": s.id, "session_id": s.session_id, "option_id": s.option_id,
        "quantity": s.quantity, "discount_applied": s.discount_applied,
        "currency_used": s.currency_used, "cost_paid": s.cost_paid,
        "notes": s.notes, "selected_at": s.selected_at.isoformat(),
    }

def _session_out(sess, include_selections=False) -> dict:
    d = {
        "id": sess.id, "character_id": sess.character_id, "doc_id": sess.doc_id,
        "jumpchain_jump_id": sess.jumpchain_jump_id, "status": sess.status,
        "started_at": sess.started_at.isoformat(),
        "completed_at": sess.completed_at.isoformat() if sess.completed_at else None,
    }
    if include_selections:
        d["selections"] = [_sel_out(s) for s in sess.selections]
        d["currency_grants"] = [
            {"id": g.id, "currency_name": g.currency_name,
             "amount": g.amount, "source_label": g.source_label}
            for g in sess.currency_grants
        ]
    return d


class OpenSessionBody(BaseModel):
    character_id: str
    doc_id: str
    jumpchain_jump_id: Optional[str] = None

class AddSelectionBody(BaseModel):
    option_id: str
    cost: float
    currency: str
    quantity: int = 1
    discount: float = 0.0
    notes: str = ""

class GrantBody(BaseModel):
    currency_name: str
    amount: float
    source_label: str = ""


@router.post("/", status_code=201)
async def open_session(body: OpenSessionBody, db: DBSession = Depends(get_db)):
    repo = SessionRepository(db)
    try:
        sess = repo.open_session(body.character_id, body.doc_id, body.jumpchain_jump_id)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    return _session_out(sess, include_selections=True)


@router.get("/")
async def list_sessions(
    character_id: Optional[str] = None,
    status: Optional[str] = None,
    db: DBSession = Depends(get_db),
):
    repo = SessionRepository(db)
    if character_id:
        sessions = repo.list_for_character(character_id, status)
    else:
        q = db.query(repo.model)
        if status:
            q = q.filter(repo.model.status == status)
        sessions = q.order_by(repo.model.started_at.desc()).all()
    return [_session_out(s) for s in sessions]


@router.get("/{session_id}")
async def get_session(session_id: str, db: DBSession = Depends(get_db)):
    repo = SessionRepository(db)
    sess = _or_404(repo.get_with_selections(session_id), "Session")
    return _session_out(sess, include_selections=True)


@router.post("/{session_id}/complete")
async def complete_session(session_id: str, db: DBSession = Depends(get_db)):
    repo = SessionRepository(db)
    sess = _or_404(repo.get(session_id), "Session")
    if sess.status != "in_progress":
        raise HTTPException(status_code=409, detail=f"Session is already '{sess.status}'.")
    sess = repo.complete_session(sess)
    return _session_out(sess)


@router.post("/{session_id}/abandon")
async def abandon_session(session_id: str, db: DBSession = Depends(get_db)):
    repo = SessionRepository(db)
    sess = _or_404(repo.get_with_selections(session_id), "Session")
    if sess.status != "in_progress":
        raise HTTPException(status_code=409, detail=f"Session is already '{sess.status}'.")
    sess = repo.abandon_session(sess)
    return _session_out(sess)


@router.get("/{session_id}/selections")
async def list_selections(session_id: str, db: DBSession = Depends(get_db)):
    sel_repo = SelectionRepository(db)
    return [_sel_out(s) for s in sel_repo.list_for_session(session_id)]


@router.post("/{session_id}/selections", status_code=201)
async def add_selection(
    session_id: str, body: AddSelectionBody, db: DBSession = Depends(get_db)
):
    sess_repo = SessionRepository(db)
    sel_repo  = SelectionRepository(db)
    sess = _or_404(sess_repo.get(session_id), "Session")
    if sess.status != "in_progress":
        raise HTTPException(status_code=409, detail="Cannot add selections to a closed session.")
    try:
        sel = sel_repo.add(
            session_id=session_id,
            character_id=sess.character_id,
            option_id=body.option_id,
            cost=body.cost,
            currency=body.currency,
            quantity=body.quantity,
            discount=body.discount,
            notes=body.notes,
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    sync_session(db, sess)                      # keep stipend credit consistent (no-op without a parsed document)
    return _sel_out(sel)


@router.delete("/{session_id}/selections/{selection_id}", status_code=204)
async def remove_selection(
    session_id: str, selection_id: str, db: DBSession = Depends(get_db)
):
    sess_repo = SessionRepository(db)
    sel_repo  = SelectionRepository(db)
    sess = _or_404(sess_repo.get(session_id), "Session")
    if sess.status != "in_progress":
        raise HTTPException(status_code=409, detail="Cannot modify a closed session.")
    sel = _or_404(sel_repo.get(selection_id), "Selection")
    if sel.session_id != session_id:
        raise HTTPException(status_code=400, detail="Selection does not belong to this session.")
    sel_repo.remove(sel, sess.character_id)
    sync_session(db, sess)


@router.post("/{session_id}/grants", status_code=201)
async def add_grant(session_id: str, body: GrantBody, db: DBSession = Depends(get_db)):
    repo = SessionRepository(db)
    sess = _or_404(repo.get(session_id), "Session")
    if sess.status != "in_progress":
        raise HTTPException(status_code=409, detail="Cannot grant currency to a closed session.")
    grant = repo.add_currency_grant(sess, body.currency_name, body.amount, body.source_label)
    return {
        "id": grant.id, "currency_name": grant.currency_name,
        "amount": grant.amount, "source_label": grant.source_label,
    }
