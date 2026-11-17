"""
Jump Router — Phase 3 core endpoint.

Wires the Rule Engine into the interactive session flow.

Endpoints:
  GET  /api/jump/{session_id}/state          Full live state (options + budgets)
  POST /api/jump/{session_id}/toggle         Add or remove an option (validated)
  POST /api/jump/{session_id}/set-origin     Set the chosen origin (unlocks discounts)
  GET  /api/jump/{session_id}/budget         Budget summary per currency
  GET  /api/jump/{session_id}/violations     Current rule violations across selections
  POST /api/jump/{session_id}/complete       Validate + complete session
"""
from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session as DBSession

from app.db.database import get_db
from app.engine.doc_loader import load_doc_for_engine
from app.engine.ledger import sync_stipend_credit
from app.engine.rule_engine import RuleEngine
from app.engine.snapshot import build_snapshot
from app.models.sessions import JumpSession
from app.repositories.selection_repo import SelectionRepository
from app.repositories.session_repo import SessionRepository
from app.repositories.item_repo import ItemRepository

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/jump", tags=["jump-engine"])


# ── Helpers ───────────────────────────────────────────────────────────────────

def _get_open_session(session_id: str, db: DBSession) -> JumpSession:
    sess = db.get(JumpSession, session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found.")
    return sess


def _build_engine(session: JumpSession) -> RuleEngine:
    doc = load_doc_for_engine(session.doc_id)
    return RuleEngine(doc), doc


# ── Request bodies ────────────────────────────────────────────────────────────

class ToggleBody(BaseModel):
    option_id: str
    quantity: int = 1


class SetOriginBody(BaseModel):
    origin_option_id: str


# ── Routes ────────────────────────────────────────────────────────────────────

@router.get("/{session_id}/state")
async def get_session_state(session_id: str, db: DBSession = Depends(get_db)):
    """
    Full live state: every option's selected/affordable/locked status,
    plus currency budgets. The frontend renders the entire jump UI from this.
    """
    sess = _get_open_session(session_id, db)
    engine, doc = _build_engine(sess)
    snap = build_snapshot(sess, db)

    # Inject origin from selections if detectable
    snap = _resolve_origin(snap, engine)

    return {
        "session_id":   session_id,
        "character_id": sess.character_id,
        "doc_id":       sess.doc_id,
        "status":       sess.status,
        "document_name": doc.name,
        "currencies":   engine.get_budget_summary(snap),
        "stipends":     engine.get_stipends(snap),
        "option_states": engine.get_option_states(snap),
        "sections": [
            {
                "id":    s.id,
                "title": s.title,
                "type":  s.type,
                "option_ids": [o.id for o in s.options],
            }
            for s in doc.sections if s.options
        ],
    }


@router.post("/{session_id}/toggle")
async def toggle_option(
    session_id: str, body: ToggleBody, db: DBSession = Depends(get_db)
):
    """
    Add or remove an option. Runs full rule validation before committing.

    If the option is currently selected → remove it (refund).
    If not selected → validate and add it (debit wallet).
    """
    sess = _get_open_session(session_id, db)
    if sess.status != "in_progress":
        raise HTTPException(status_code=409, detail=f"Session is '{sess.status}', not open.")

    engine, doc = _build_engine(sess)
    snap = build_snapshot(sess, db)
    snap = _resolve_origin(snap, engine)

    sel_repo = SelectionRepository(db)

    if body.option_id in snap.selected_option_ids:
        # ── REMOVE ────────────────────────────────────────────────────────────
        result = engine.validate_remove(body.option_id, snap)
        if not result.ok:
            raise HTTPException(status_code=422, detail=result.error)

        opt = engine._option_map.get(body.option_id)
        sess_repo = SessionRepository(db)

        # Drawbacks pay out via a currency grant; taking one back reverses that grant,
        # but only if the player hasn't already spent those points.
        grant = None
        if opt and opt.is_drawback:
            grant = sess_repo.find_grant_by_label(session_id, f"drawback:{body.option_id}")
            if grant:
                available = snap.currency_available.get(grant.currency_name, 0.0)
                if available - grant.amount < 0:
                    raise HTTPException(
                        status_code=422,
                        detail=(
                            f"Cannot remove '{opt.title}': its {grant.amount:.0f} "
                            f"{grant.currency_name} has already been spent."
                        ),
                    )

        sel = sel_repo.get_by_option(session_id, body.option_id)
        if sel:
            sel_repo.remove(sel, sess.character_id)
        if grant:
            sess_repo.remove_currency_grant(grant)
        sync_stipend_credit(db, sess, engine)            # a freed stipend may now cover other purchases

        return {"action": "removed", "option_id": body.option_id}

    else:
        # ── ADD ───────────────────────────────────────────────────────────────
        result = engine.validate_add(body.option_id, snap, body.quantity)
        if not result.ok:
            raise HTTPException(status_code=422, detail=result.error)

        opt = engine._option_map.get(body.option_id)

        # Drawbacks cost nothing to take; they *pay out* via a currency grant below.
        # (Debiting the amount here as well would cancel the payout out.)
        is_drawback = bool(opt and opt.is_drawback)

        try:
            sel_repo.add(
                session_id=session_id,
                character_id=sess.character_id,
                option_id=body.option_id,
                # The repository computes (cost - discount) * quantity itself, so pass the LIST price
                # and the per-unit discount, not the already-discounted cost (that applied discounts twice).
                cost=0.0 if is_drawback else opt.cost,
                currency=result.currency,
                quantity=body.quantity,
                discount=0.0 if is_drawback else result.discount_applied / max(body.quantity, 1),
                notes="",
                check_funds=False,          # the engine already checked stipend + main budget
            )
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))

        # If it's a drawback, grant the currency back
        if opt and opt.is_drawback:
            sess_repo = SessionRepository(db)
            sess_obj = db.get(JumpSession, session_id)
            sess_repo.add_currency_grant(
                sess_obj,
                result.currency,
                abs(result.effective_cost),
                source_label=f"drawback:{body.option_id}",
            )
        sync_stipend_credit(db, sess, engine)

        return {
            "action":           "added",
            "stipend_covered":  result.stipend_covered,
            "main_budget_cost": result.global_cost,
            "option_id":        body.option_id,
            "cost_paid":        result.effective_cost,
            "currency":         result.currency,
            "discount_applied": result.discount_applied,
        }


@router.post("/{session_id}/set-origin")
async def set_origin(
    session_id: str, body: SetOriginBody, db: DBSession = Depends(get_db)
):
    """
    Set (or change) the chosen origin for this session.
    Changing origin may invalidate existing selections if they were discounted.
    """
    sess = _get_open_session(session_id, db)
    if sess.status != "in_progress":
        raise HTTPException(status_code=409, detail="Session is not open.")

    engine, _ = _build_engine(sess)

    # Validate it's actually an origins option
    opt = engine._option_map.get(body.origin_option_id)
    if not opt:
        raise HTTPException(status_code=404, detail="Origin option not found in document.")

    section_id = engine._option_to_section.get(body.origin_option_id)
    section = engine._section_map.get(section_id or "")
    if section and section.type != "origins":
        raise HTTPException(status_code=400, detail="That option is not from an origins section.")

    # Deselect previous origin, select new one
    sel_repo = SelectionRepository(db)
    snap = build_snapshot(sess, db)

    # Remove old origin if one was selected
    old_origin = _detect_origin_id(snap, engine)
    if old_origin and old_origin != body.origin_option_id:
        old_sel = sel_repo.get_by_option(session_id, old_origin)
        if old_sel:
            sel_repo.remove(old_sel, sess.character_id)

    # Add new origin (free or at cost)
    snap_fresh = build_snapshot(sess, db)
    result = engine.validate_add(body.origin_option_id, snap_fresh)
    if not result.ok:
        raise HTTPException(status_code=422, detail=result.error)

    if body.origin_option_id not in snap_fresh.selected_option_ids:
        sel_repo.add(
            session_id=session_id,
            character_id=sess.character_id,
            option_id=body.origin_option_id,
            cost=opt.cost,
            currency=result.currency,
            discount=result.discount_applied,
            check_funds=False,
        )
    sync_stipend_credit(db, sess, engine)

    return {"origin_set": body.origin_option_id, "title": opt.title}


@router.get("/{session_id}/budget")
async def get_budget(session_id: str, db: DBSession = Depends(get_db)):
    """Lightweight budget-only endpoint for frequent polling."""
    sess = _get_open_session(session_id, db)
    engine, _ = _build_engine(sess)
    snap = build_snapshot(sess, db)
    return engine.get_budget_summary(snap)


@router.get("/{session_id}/violations")
async def get_violations(session_id: str, db: DBSession = Depends(get_db)):
    """
    Return all rule violations across current selections.
    Used before completing a session to surface any broken rules
    (e.g. from a re-parse that changed option requirements).
    """
    sess = _get_open_session(session_id, db)
    engine, _ = _build_engine(sess)
    snap = build_snapshot(sess, db)
    snap = _resolve_origin(snap, engine)

    violations = []
    for opt_id in snap.selected_option_ids:
        result = engine.validate_add(opt_id, snap, quantity=0)
        # quantity=0 tricks the engine into checking rules without quantity cap
        # A cleaner approach: re-check requirements/incompatibilities only
        opt = engine._option_map.get(opt_id)
        if opt:
            for req_id in opt.requirements:
                if req_id not in snap.selected_option_ids:
                    req = engine._option_map.get(req_id)
                    violations.append({
                        "option_id":   opt_id,
                        "option_title": opt.title,
                        "rule":        "requirement",
                        "detail":      f"Requires '{req.title if req else req_id}'",
                    })
            for inc_id in opt.incompatibilities:
                if inc_id in snap.selected_option_ids:
                    inc = engine._option_map.get(inc_id)
                    violations.append({
                        "option_id":    opt_id,
                        "option_title": opt.title,
                        "rule":         "incompatibility",
                        "detail":       f"Incompatible with '{inc.title if inc else inc_id}'",
                    })

    return {"violations": violations, "count": len(violations)}


@router.post("/{session_id}/complete")
async def complete_jump(session_id: str, db: DBSession = Depends(get_db)):
    """
    Validate no rule violations, then complete the session and
    persist selected items into the character's permanent inventory.
    """
    sess = _get_open_session(session_id, db)
    if sess.status != "in_progress":
        raise HTTPException(status_code=409, detail=f"Session is already '{sess.status}'.")

    engine, doc = _build_engine(sess)
    snap = build_snapshot(sess, db)
    snap = _resolve_origin(snap, engine)

    # Check violations
    violations = []
    for opt_id in snap.selected_option_ids:
        opt = engine._option_map.get(opt_id)
        if opt:
            for req_id in opt.requirements:
                if req_id not in snap.selected_option_ids:
                    violations.append(opt_id)
    if violations:
        raise HTTPException(
            status_code=422,
            detail=f"{len(violations)} unmet requirement(s). Resolve before completing."
        )

    # Persist items (non-drawback selections → character inventory)
    item_repo = ItemRepository(db)
    added_items = []
    for opt_id in snap.selected_option_ids:
        opt = engine._option_map.get(opt_id)
        if opt and not opt.is_drawback:
            section_id = engine._option_to_section.get(opt_id, "")
            section = engine._section_map.get(section_id)
            # Only persist items/companions — perks tracked via selections
            if section and section.type in ("items", "companions", "warehouse"):
                item = item_repo.add(
                    character_id=sess.character_id,
                    name=opt.title,
                    description=opt.description,
                    source_doc_id=sess.doc_id,
                    source_option_id=opt_id,
                )
                added_items.append(item.name)

    # Mark session complete
    sess_repo = SessionRepository(db)
    sess_repo.complete_session(sess)

    return {
        "status":      "completed",
        "session_id":  session_id,
        "items_added": added_items,
        "selections":  len(snap.selected_option_ids),
    }


# ── Internal helpers ──────────────────────────────────────────────────────────

def _detect_origin_id(snap, engine: RuleEngine) -> Optional[str]:
    for opt_id in snap.selected_option_ids:
        section_id = engine._option_to_section.get(opt_id)
        section = engine._section_map.get(section_id or "")
        if section and section.type == "origins":
            return opt_id
    return None


def _resolve_origin(snap, engine: RuleEngine):
    """Record every selected option that sits in an origins section (rank, branch, race, …)."""
    ids = set()
    for opt_id in snap.selected_option_ids:
        section = engine._section_map.get(engine._option_to_section.get(opt_id) or "")
        if section and section.type == "origins":
            ids.add(opt_id)
    snap.origin_option_ids = ids
    snap.origin_option_id = next(iter(sorted(ids)), None)
    return snap
