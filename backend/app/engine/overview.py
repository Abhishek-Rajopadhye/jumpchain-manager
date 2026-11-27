"""
Character overview
==================
Read-only aggregation behind the character card chips and the character page:

  character_summary()   counts + wallets, cheap enough to run for every card in the list
  character_overview()  the summary plus inventory and the full jump history, with each jump's picks
                        grouped by section (titles/descriptions come from the parsed document JSON)

Rules
  * Abandoned sessions are left out entirely: abandoning reverses their wallet effects.
  * Perks / drawbacks / companions are counted from COMPLETED jumps; in-progress jumps are listed in the
    history (flagged, with a link target) but do not change the card until the jump is completed.
  * A drawback is an option the document marks as one, or one that paid out a "drawback:<option_id>" grant.
  * When a document's parsed JSON is gone, picks fall back to their option id and are grouped under
    "Unknown section"; nothing raises.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Optional

from sqlalchemy.orm import Session as DBSession, selectinload

from app.models.characters import Character
from app.models.currencies import Currency
from app.models.documents import Document
from app.models.items import Item
from app.models.sessions import JumpSession
from app.parsers.schema import ParsedDocument, ParsedOption

logger = logging.getLogger(__name__)

STARTING_BUDGET_LABEL = "Starting Budget"
DRAWBACK_PREFIX = "drawback:"
UNKNOWN_SECTION = "Unknown section"


# ── helpers ───────────────────────────────────────────────────────────────────

class _Docs:
    """Loads each parsed document at most once per request; a missing/unreadable one is remembered as None."""

    def __init__(self, db: DBSession):
        self.db = db
        self._parsed: dict[str, Optional[ParsedDocument]] = {}
        self._names: dict[str, Optional[str]] = {}

    def parsed(self, doc_id: str) -> Optional[ParsedDocument]:
        if doc_id not in self._parsed:
            try:
                from app.storage import file_storage
                self._parsed[doc_id] = file_storage.load_parsed_document(doc_id)
            except Exception as exc:                         # corrupt JSON etc.: degrade, don't fail the page
                logger.warning("Could not load parsed document %s: %s", doc_id, exc)
                self._parsed[doc_id] = None
        return self._parsed[doc_id]

    def name(self, doc_id: str) -> str:
        if doc_id not in self._names:
            row = self.db.get(Document, doc_id)
            self._names[doc_id] = row.name if row else None
        if self._names[doc_id]:
            return self._names[doc_id]                        # type: ignore[return-value]
        parsed = self.parsed(doc_id)
        return parsed.name if parsed else doc_id


def _index(doc: Optional[ParsedDocument]) -> dict[str, tuple[int, str, str, ParsedOption]]:
    """option_id -> (section order, section title, section type, option)."""
    out: dict[str, tuple[int, str, str, ParsedOption]] = {}
    if doc:
        for si, sec in enumerate(doc.sections):
            for opt in sec.options:
                out[opt.id] = (si, sec.title, sec.type, opt)
    return out


def _doc_position(doc: Optional[ParsedDocument]) -> dict[str, int]:
    """option_id -> position in the document, so picks read in the document's own order."""
    return {o.id: n for n, o in enumerate(o for s in (doc.sections if doc else []) for o in s.options)}


def _currency_rows(db: DBSession, character_id: str) -> list[dict]:
    rows = db.query(Currency).filter(Currency.character_id == character_id).order_by(Currency.currency_name).all()
    return [{"name": c.currency_name, "total": c.total_amount, "spent": c.spent_amount, "available": c.available}
            for c in rows]


def _main_available(currencies: list[dict]) -> float:
    for c in currencies:
        if c["name"] == "CP":
            return c["available"]
    return currencies[0]["available"] if currencies else 0.0


def _sessions(db: DBSession, character_id: str, include_in_progress: bool = True) -> list[JumpSession]:
    q = (db.query(JumpSession)
         .options(selectinload(JumpSession.selections), selectinload(JumpSession.currency_grants))   # 2 queries, not 2 per jump
         .filter(JumpSession.character_id == character_id, JumpSession.status != "abandoned"))
    if not include_in_progress:
        q = q.filter(JumpSession.status == "completed")
    return q.order_by(JumpSession.started_at, JumpSession.id).all()


def _drawback_ids(sess: JumpSession) -> set[str]:
    return {g.source_label[len(DRAWBACK_PREFIX):] for g in sess.currency_grants
            if g.source_label and g.source_label.startswith(DRAWBACK_PREFIX)}


# ── summary ───────────────────────────────────────────────────────────────────

def character_summary(db: DBSession, character_id: str, docs: Optional[_Docs] = None) -> dict:
    docs = docs or _Docs(db)
    completed = _sessions(db, character_id, include_in_progress=False)
    in_progress = db.query(JumpSession).filter(JumpSession.character_id == character_id,
                                               JumpSession.status == "in_progress").count()
    perks = companions = drawbacks = 0
    for sess in completed:
        idx = _index(docs.parsed(sess.doc_id))
        paid_drawbacks = _drawback_ids(sess)
        for sel in sess.selections:
            hit = idx.get(sel.option_id)
            qty = max(sel.quantity or 1, 1)
            if sel.option_id in paid_drawbacks or (hit and hit[3].is_drawback):
                drawbacks += 1
            elif hit and hit[2] == "perks":
                perks += qty
            elif hit and hit[2] == "companions":
                companions += qty
    items = sum(max(i.quantity or 1, 1) for i in db.query(Item).filter(Item.character_id == character_id).all())
    currencies = _currency_rows(db, character_id)
    return {
        "completed_jumps": len(completed), "in_progress_jumps": in_progress,
        "perks": perks, "items": items, "companions": companions, "drawbacks": drawbacks,
        "cp_available": _main_available(currencies), "currencies": currencies,
    }


# ── overview ──────────────────────────────────────────────────────────────────

def _jump_entry(sess: JumpSession, docs: _Docs) -> dict:
    parsed = docs.parsed(sess.doc_id)
    idx = _index(parsed)
    pos = _doc_position(parsed)
    paid_drawbacks = _drawback_ids(sess)

    budget: dict[str, float] = {}
    gained: dict[str, float] = {}
    for g in sess.currency_grants:
        target = budget if g.source_label == STARTING_BUDGET_LABEL else gained
        target[g.currency_name] = round(target.get(g.currency_name, 0.0) + g.amount, 4)
    spent: dict[str, float] = {}
    for sel in sess.selections:
        if sel.currency_used and sel.cost_paid and sel.cost_paid > 0:
            spent[sel.currency_used] = round(spent.get(sel.currency_used, 0.0) + sel.cost_paid, 4)

    groups: dict[tuple[int, str], dict] = {}
    # document order first (deterministic: selected_at only has one-second resolution), then pick time
    for sel in sorted(sess.selections, key=lambda s: (pos.get(s.option_id, 10**9), s.selected_at or datetime.min, s.id)):
        hit = idx.get(sel.option_id)
        if hit:
            order, title, stype, opt = hit
            row = {
                "option_id": sel.option_id, "title": opt.title, "subsection": opt.subsection,
                "description": opt.description, "quantity": sel.quantity or 1,
                "cost_paid": sel.cost_paid or 0.0, "list_price": opt.cost,
                "discount_applied": sel.discount_applied or 0.0,
                "currency": sel.currency_used or opt.currency,
                "is_drawback": bool(opt.is_drawback or sel.option_id in paid_drawbacks),
            }
        else:
            order, title, stype = 10_000, UNKNOWN_SECTION, "unknown"
            row = {
                "option_id": sel.option_id, "title": sel.option_id, "subsection": "", "description": "",
                "quantity": sel.quantity or 1, "cost_paid": sel.cost_paid or 0.0, "list_price": sel.cost_paid or 0.0,
                "discount_applied": sel.discount_applied or 0.0, "currency": sel.currency_used or "",
                "is_drawback": sel.option_id in paid_drawbacks,
            }
        g = groups.setdefault((order, title), {"title": title, "type": stype, "selections": []})
        g["selections"].append(row)

    return {
        "session_id": sess.id, "doc_id": sess.doc_id, "document_name": docs.name(sess.doc_id),
        "document_available": parsed is not None, "status": sess.status,
        "started_at": sess.started_at.isoformat() if sess.started_at else None,
        "completed_at": sess.completed_at.isoformat() if sess.completed_at else None,
        "jumpchain_jump_id": sess.jumpchain_jump_id,
        "budget": budget, "spent": spent, "gained": gained,
        "selection_count": len(sess.selections),
        "sections": [groups[k] for k in sorted(groups)],
    }


def character_overview(db: DBSession, char: Character) -> dict:
    docs = _Docs(db)
    summary = character_summary(db, char.id, docs)
    items = db.query(Item).filter(Item.character_id == char.id).order_by(Item.acquired_at.desc()).all()
    return {
        "character": {"id": char.id, "user_id": char.user_id, "name": char.name, "description": char.description,
                      "avatar_path": char.avatar_path, "notes": char.notes, "created_at": char.created_at.isoformat()},
        "summary": summary,
        "currencies": summary["currencies"],
        "items": [{"id": i.id, "name": i.name, "description": i.description, "quantity": i.quantity,
                   "source_doc_id": i.source_doc_id, "source_option_id": i.source_option_id,
                   "acquired_at": i.acquired_at.isoformat() if i.acquired_at else None} for i in items],
        "jumps": [_jump_entry(s, docs) for s in _sessions(db, char.id)],
    }
