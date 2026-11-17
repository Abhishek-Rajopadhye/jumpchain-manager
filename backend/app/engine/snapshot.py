"""
Snapshot Builder
================
Constructs a SessionSnapshot from the current DB state.
Called by the jump router before every validate_add / validate_remove call.
"""
from __future__ import annotations

from sqlalchemy.orm import Session as DBSession

from app.engine.rule_engine import SessionSnapshot
from app.models.sessions import JumpSession
from app.models.selections import Selection
from app.models.currencies import Currency


def build_snapshot(session: JumpSession, db: DBSession) -> SessionSnapshot:
    """
    Build a SessionSnapshot from a live JumpSession ORM object.

    Args:
        session: The JumpSession ORM row (already fetched from DB).
        db:      Active SQLAlchemy session for sub-queries.

    Returns:
        SessionSnapshot ready to pass to RuleEngine.
    """
    # All currently selected option IDs for this session
    selections = (
        db.query(Selection)
        .filter(Selection.session_id == session.id)
        .all()
    )
    selected_ids: set[str] = {s.option_id for s in selections}

    # Detect the chosen origin (type == "origins" section options)
    # Convention: the first selected option from an origins section is the origin.
    origin_option_id: str | None = None
    # We can't know section type here without the parsed doc; the engine will
    # resolve origin from the snap's origin_option_id which the route may inject.

    # Currency wallets for this character
    wallets = (
        db.query(Currency)
        .filter(Currency.character_id == session.character_id)
        .all()
    )
    currency_available: dict[str, float] = {
        w.currency_name: w.available for w in wallets
    }

    return SessionSnapshot(
        session_id=session.id,
        character_id=session.character_id,
        doc_id=session.doc_id,
        status=session.status,
        selected_option_ids=selected_ids,
        currency_available=currency_available,
        origin_option_id=origin_option_id,
        selections=[(x.option_id, float(x.cost_paid or 0.0), x.currency_used or "") for x in selections],
    )
