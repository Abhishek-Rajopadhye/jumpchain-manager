"""
Ledger: keeps the character's wallet right when category stipends are in play.

How stipends are accounted
  * Every selection debits the wallet by its full cost_paid (SelectionRepository does this).
  * A section's stipend covers min(stipend, total spent in that section). That amount is *credited
    back* to the wallet, so the main budget only pays for what the stipend doesn't cover.
  * The credit is recomputed from the selections after every change, so buying/removing in any order
    gives the same answer (e.g. removing a stipend-funded item moves later purchases onto the stipend).
  * `JumpSession.stipend_credit_json` remembers what has been credited so only the difference is
    applied each time (NULL = nothing yet, which is also what sessions from before stipends look like).
"""
from __future__ import annotations

import json
import logging
from typing import Optional

from sqlalchemy.orm import Session as DBSession

from app.engine.rule_engine import RuleEngine
from app.models.selections import Selection
from app.models.sessions import JumpSession
from app.repositories.session_repo import SessionRepository

logger = logging.getLogger(__name__)


def stored_credit(session: JumpSession) -> dict[str, float]:
    try:
        return {k: float(v) for k, v in json.loads(session.stipend_credit_json or "{}").items()}
    except (ValueError, TypeError, AttributeError):
        return {}


def sync_stipend_credit(db: DBSession, session: JumpSession, engine: RuleEngine) -> dict[str, float]:
    """Bring the wallet in line with the stipend usage implied by the session's current selections."""
    selections = db.query(Selection).filter(Selection.session_id == session.id).all()
    new = engine.stipend_credit([(s.option_id, float(s.cost_paid or 0.0), s.currency_used or "") for s in selections])
    old = stored_credit(session)

    repo = SessionRepository(db)
    for cur in set(new) | set(old):
        delta = new.get(cur, 0.0) - old.get(cur, 0.0)
        if abs(delta) > 1e-9:
            repo._adjust_currency(session.character_id, cur, spent_delta=-delta)
    session.stipend_credit_json = json.dumps(new)
    db.commit()
    return new


def sync_session(db: DBSession, session: JumpSession, doc=None) -> Optional[dict[str, float]]:
    """
    Convenience for code paths that don't already hold an engine (low-level endpoints, stipend edits).
    Returns None, leaving the wallet alone, when the document isn't available.
    """
    try:
        if doc is None:
            from app.engine.doc_loader import load_doc_for_engine
            doc = load_doc_for_engine(session.doc_id)
        return sync_stipend_credit(db, session, RuleEngine(doc))
    except Exception as exc:                                   # document not parsed yet, etc.
        logger.warning("Could not sync stipend credit for session %s: %s", session.id, exc)
        return None
