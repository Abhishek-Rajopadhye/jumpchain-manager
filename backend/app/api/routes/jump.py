"""
Jump router: thin HTTP layer over JumpService (app/services/jump_service.py).

Endpoints:
  GET  /api/jump/{session_id}/state          Full live state (options + budgets)
  POST /api/jump/{session_id}/toggle         Add or remove an option (validated)
  POST /api/jump/{session_id}/set-origin     Set the chosen origin (unlocks discounts)
  GET  /api/jump/{session_id}/budget         Budget summary per currency
  GET  /api/jump/{session_id}/violations     Rules broken by the current selections
  POST /api/jump/{session_id}/complete       Validate + complete session
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session as DBSession

from app.db.database import get_db
from app.services.jump_service import INVENTORY_SECTION_TYPES, JumpService  # noqa: F401  (re-exported for callers/tests)

router = APIRouter(prefix="/api/jump", tags=["jump-engine"])


class ToggleBody(BaseModel):
    option_id: str
    quantity: int = 1


class SetOriginBody(BaseModel):
    origin_option_id: str


@router.get("/{session_id}/state")
async def get_session_state(session_id: str, db: DBSession = Depends(get_db)):
    """Full live state: every option's selected/affordable/locked status plus budgets. The UI renders from this."""
    return JumpService(db).state(session_id)


@router.post("/{session_id}/toggle")
async def toggle_option(session_id: str, body: ToggleBody, db: DBSession = Depends(get_db)):
    """Add the option (validate, debit the wallet) or, if it is already selected, remove it (refund)."""
    return JumpService(db).toggle(session_id, body.option_id, body.quantity)


@router.post("/{session_id}/set-origin")
async def set_origin(session_id: str, body: SetOriginBody, db: DBSession = Depends(get_db)):
    """Set (or change) the chosen origin for this session."""
    return JumpService(db).set_origin(session_id, body.origin_option_id)


@router.get("/{session_id}/budget")
async def get_budget(session_id: str, db: DBSession = Depends(get_db)):
    """Lightweight budget-only endpoint for frequent polling."""
    return JumpService(db).budget(session_id)


@router.get("/{session_id}/violations")
async def get_violations(session_id: str, db: DBSession = Depends(get_db)):
    """Rules broken by the current selections (e.g. after a re-parse changed an option's requirements)."""
    return JumpService(db).violations(session_id)


@router.post("/{session_id}/complete")
async def complete_jump(session_id: str, db: DBSession = Depends(get_db)):
    """Refuse while any rule is broken; otherwise complete the session and persist owned options into the inventory."""
    return JumpService(db).complete(session_id)
