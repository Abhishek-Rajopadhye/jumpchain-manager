"""
JumpService: the use cases of an interactive jump (view state, toggle an option, set an origin, check rules, complete).

The route layer used to hold this logic (a 100-line handler orchestrating the rule engine, three repositories and the
stipend ledger). It lives here so that it can be read, tested and reused without HTTP, and the routes stay thin.
Failures are raised as DomainError subclasses; app/main.py maps them to HTTP statuses.
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy.orm import Session as DBSession

from app.engine.doc_loader import load_doc_for_engine
from app.engine.ledger import sync_stipend_credit
from app.engine.rule_engine import RuleEngine, SessionSnapshot
from app.engine.snapshot import build_snapshot
from app.models.sessions import JumpSession
from app.parsers.schema import ParsedDocument
from app.repositories.item_repo import ItemRepository
from app.repositories.selection_repo import SelectionRepository
from app.repositories.session_repo import SessionRepository
from app.services.errors import Conflict, DomainError, NotFound, RuleViolation

#: Section types whose selections become inventory when a jump is completed.
INVENTORY_SECTION_TYPES = ("items", "companions", "warehouse", "transport")


class JumpService:
    """Use cases for one database session. Cheap to construct per request."""

    def __init__(self, db: DBSession):
        self.db = db
        self.selections = SelectionRepository(db)
        self.sessions = SessionRepository(db)

    # ── loading ───────────────────────────────────────────────────────────────

    def _session(self, session_id: str) -> JumpSession:
        sess = self.db.get(JumpSession, session_id)
        if not sess:
            raise NotFound("Session not found.")
        return sess

    def _open_session(self, session_id: str, message: str) -> JumpSession:
        sess = self._session(session_id)
        if sess.status != "in_progress":
            raise Conflict(message.format(status=sess.status))
        return sess

    def _context(self, sess: JumpSession) -> tuple[RuleEngine, ParsedDocument, SessionSnapshot]:
        doc = load_doc_for_engine(sess.doc_id)
        engine = RuleEngine(doc)
        snap = self._resolve_origins(build_snapshot(sess, self.db), engine)
        return engine, doc, snap

    @staticmethod
    def _resolve_origins(snap: SessionSnapshot, engine: RuleEngine) -> SessionSnapshot:
        """Record every selected option that sits in an origins section (rank, branch, race, ...)."""
        ids = {oid for oid in snap.selected_option_ids if (sec := engine.section_of(oid)) and sec.type == "origins"}
        snap.origin_option_ids = ids
        snap.origin_option_id = next(iter(sorted(ids)), None)
        return snap

    # ── read models ───────────────────────────────────────────────────────────

    def state(self, session_id: str) -> dict:
        """Everything the builder UI renders: every option's status, budgets, stipends and the section layout."""
        sess = self._session(session_id)
        engine, doc, snap = self._context(sess)
        return {
            "session_id": session_id, "character_id": sess.character_id, "doc_id": sess.doc_id, "status": sess.status,
            "document_name": doc.name,
            "currencies": engine.get_budget_summary(snap),
            "stipends": engine.get_stipends(snap),
            "option_states": engine.get_option_states(snap),
            "sections": [{"id": s.id, "title": s.title, "type": s.type, "option_ids": [o.id for o in s.options]}
                         for s in doc.sections if s.options],
        }

    def budget(self, session_id: str) -> dict:
        sess = self._session(session_id)
        engine, _, snap = self._context(sess)
        return engine.get_budget_summary(snap)

    def violations(self, session_id: str) -> dict:
        sess = self._session(session_id)
        engine, _, snap = self._context(sess)
        found = self._violations(engine, snap)
        return {"violations": found, "count": len(found)}

    @staticmethod
    def _violations(engine: RuleEngine, snap: SessionSnapshot) -> list[dict]:
        """
        Rules broken by the current selections: missing prerequisites, conflicting picks and options whose
        origin restriction is not met. One definition, used both to report them and to refuse completion
        (a re-parse can change the rules under a jump that was valid when it was built).
        """
        sel = snap.selected_option_ids
        out: list[dict] = []
        for opt_id in sorted(sel):
            opt = engine.get_option(opt_id)
            if not opt:
                continue
            for req_id in opt.requirements:
                if req_id not in sel:
                    out.append({"option_id": opt_id, "option_title": opt.title, "rule": "requirement",
                                "detail": f"Requires '{engine.option_title(req_id)}'"})
            for inc_id in opt.incompatibilities:
                if inc_id in sel:
                    out.append({"option_id": opt_id, "option_title": opt.title, "rule": "incompatibility",
                                "detail": f"Incompatible with '{engine.option_title(inc_id)}'"})
            if not engine.restriction_met(opt, snap):
                names = ", ".join(engine.option_title(r) for r in opt.restricted_to)
                out.append({"option_id": opt_id, "option_title": opt.title, "rule": "restriction",
                            "detail": f"Only available to: {names}"})
        return out

    # ── commands ──────────────────────────────────────────────────────────────

    def toggle(self, session_id: str, option_id: str, quantity: int = 1) -> dict:
        """Add the option if it is not selected (validated, wallet debited), otherwise remove it (refunded)."""
        sess = self._open_session(session_id, "Session is '{status}', not open.")
        engine, _, snap = self._context(sess)
        if option_id in snap.selected_option_ids:
            return self._remove(sess, engine, snap, option_id)
        return self._add(sess, engine, snap, option_id, quantity)

    def _remove(self, sess: JumpSession, engine: RuleEngine, snap: SessionSnapshot, option_id: str) -> dict:
        result = engine.validate_remove(option_id, snap)
        if not result.ok:
            raise RuleViolation(result.error)
        opt = engine.get_option(option_id)

        # A drawback pays out through a currency grant; taking it back reverses that grant,
        # but only if the player has not already spent those points.
        grant = None
        if opt and opt.is_drawback:
            grant = self.sessions.find_grant_by_label(sess.id, f"drawback:{option_id}")
            if grant and snap.currency_available.get(grant.currency_name, 0.0) - grant.amount < 0:
                raise RuleViolation(
                    f"Cannot remove '{opt.title}': its {grant.amount:.0f} {grant.currency_name} has already been spent."
                )

        sel = self.selections.get_by_option(sess.id, option_id)
        if sel:
            self.selections.remove(sel, sess.character_id)
        if grant:
            self.sessions.remove_currency_grant(grant)
        sync_stipend_credit(self.db, sess, engine)            # a freed stipend may now cover other purchases
        return {"action": "removed", "option_id": option_id}

    def _add(self, sess: JumpSession, engine: RuleEngine, snap: SessionSnapshot, option_id: str, quantity: int) -> dict:
        result = engine.validate_add(option_id, snap, quantity)
        if not result.ok:
            raise RuleViolation(result.error)
        opt = engine.get_option(option_id)
        # Drawbacks cost nothing to take; they pay out via a currency grant below (debiting as well would cancel it).
        is_drawback = bool(opt and opt.is_drawback)
        try:
            self.selections.add(
                session_id=sess.id, character_id=sess.character_id, option_id=option_id,
                # The repository computes (cost - discount) * quantity itself, so pass the LIST price and the
                # per-unit discount, not the already-discounted cost (that applied discounts twice).
                cost=0.0 if is_drawback else opt.cost,
                currency=result.currency, quantity=quantity,
                discount=0.0 if is_drawback else result.discount_applied / max(quantity, 1),
                notes="", check_funds=False,          # the engine already checked stipend + main budget
            )
        except ValueError as e:
            raise RuleViolation(str(e))
        if is_drawback:
            self.sessions.add_currency_grant(sess, result.currency, abs(result.effective_cost), source_label=f"drawback:{option_id}")
        sync_stipend_credit(self.db, sess, engine)
        return {
            "action": "added", "stipend_covered": result.stipend_covered, "main_budget_cost": result.global_cost,
            "option_id": option_id, "cost_paid": result.effective_cost, "currency": result.currency,
            "discount_applied": result.discount_applied,
        }

    def set_origin(self, session_id: str, origin_option_id: str) -> dict:
        """Choose (or change) the origin: unlocks its discounts. Replaces a previously chosen origin."""
        sess = self._open_session(session_id, "Session is not open.")
        doc = load_doc_for_engine(sess.doc_id)
        engine = RuleEngine(doc)
        opt = engine.get_option(origin_option_id)
        if not opt:
            raise NotFound("Origin option not found in document.")
        section = engine.section_of(origin_option_id)
        if section and section.type != "origins":
            raise DomainError("That option is not from an origins section.")

        snap = build_snapshot(sess, self.db)
        old_origin = next((o for o in snap.selected_option_ids if (s := engine.section_of(o)) and s.type == "origins"), None)
        if old_origin and old_origin != origin_option_id:
            old_sel = self.selections.get_by_option(sess.id, old_origin)
            if old_sel:
                self.selections.remove(old_sel, sess.character_id)

        fresh = build_snapshot(sess, self.db)
        result = engine.validate_add(origin_option_id, fresh)
        if not result.ok:
            raise RuleViolation(result.error)
        if origin_option_id not in fresh.selected_option_ids:
            self.selections.add(
                session_id=sess.id, character_id=sess.character_id, option_id=origin_option_id, cost=opt.cost,
                currency=result.currency, discount=result.discount_applied, check_funds=False,
            )
        sync_stipend_credit(self.db, sess, engine)
        return {"origin_set": origin_option_id, "title": opt.title}

    def complete(self, session_id: str) -> dict:
        """Refuse if any rule is broken, otherwise close the session and move owned things into the inventory."""
        sess = self._open_session(session_id, "Session is already '{status}'.")
        engine, _, snap = self._context(sess)
        broken = self._violations(engine, snap)
        if broken:
            raise RuleViolation(f"{len(broken)} rule violation(s): {broken[0]['option_title']}: {broken[0]['detail']}"
                                f"{' (and more)' if len(broken) > 1 else ''}. Resolve before completing.")

        items = ItemRepository(self.db)
        added: list[str] = []
        for opt_id in snap.selected_option_ids:
            opt = engine.get_option(opt_id)
            section = engine.section_of(opt_id)
            if opt and not opt.is_drawback and section and section.type in INVENTORY_SECTION_TYPES:
                item = items.add(character_id=sess.character_id, name=opt.title, description=opt.description,
                                 source_doc_id=sess.doc_id, source_option_id=opt_id)
                added.append(item.name)
        self.sessions.complete_session(sess)
        return {"status": "completed", "session_id": session_id, "items_added": added, "selections": len(snap.selected_option_ids)}


def origin_of(engine: RuleEngine, selected: set[str]) -> Optional[str]:
    """The first selected option that sits in an origins section (kept for callers that need a single origin)."""
    return next((o for o in sorted(selected) if (s := engine.section_of(o)) and s.type == "origins"), None)
