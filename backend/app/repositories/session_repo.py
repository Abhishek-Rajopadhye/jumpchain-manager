from __future__ import annotations
from datetime import datetime, timezone
from typing import Optional
from sqlalchemy.orm import Session, joinedload
from app.models.sessions import JumpSession
from app.models.currencies import Currency, CurrencyGrant
from app.repositories.base import BaseRepository, new_id


class SessionRepository(BaseRepository[JumpSession]):
    def __init__(self, db: Session):
        super().__init__(JumpSession, db)

    def get_with_selections(self, session_id: str) -> Optional[JumpSession]:
        return (
            self.db.query(JumpSession)
            .options(
                joinedload(JumpSession.selections),
                joinedload(JumpSession.currency_grants),
            )
            .filter(JumpSession.id == session_id)
            .first()
        )

    def list_for_character(
        self, character_id: str, status: Optional[str] = None
    ) -> list[JumpSession]:
        q = self.db.query(JumpSession).filter(JumpSession.character_id == character_id)
        if status:
            q = q.filter(JumpSession.status == status)
        return q.order_by(JumpSession.started_at.desc()).all()

    def open_session(
        self,
        character_id: str,
        doc_id: str,
        jumpchain_jump_id: Optional[str] = None,
    ) -> JumpSession:
        """
        Open a new jump session.
        Automatically grants the document's starting currency budget
        by reading the parsed document from the file system.
        """
        session = JumpSession(
            id=new_id(),
            character_id=character_id,
            doc_id=doc_id,
            jumpchain_jump_id=jumpchain_jump_id,
            status="in_progress",
        )
        self.db.add(session)
        self.db.flush()  # get session.id without full commit

        # Grant starting budget from parsed document currencies
        self._grant_starting_budget(session)

        self.db.commit()
        self.db.refresh(session)
        return session

    def complete_session(self, session: JumpSession) -> JumpSession:
        session.status      = "completed"
        session.completed_at = datetime.now(timezone.utc)
        self.db.commit()
        self.db.refresh(session)
        return session

    def abandon_session(self, session: JumpSession) -> JumpSession:
        """
        Abandon a session: mark it abandoned and reverse all currency
        that was spent during it.
        """
        # Reverse currency expenditure from selections
        for sel in session.selections:
            if sel.currency_used and sel.cost_paid:
                self._adjust_currency(
                    session.character_id, sel.currency_used, spent_delta=-sel.cost_paid
                )

        # The wallet was credited for stipend usage; selections were just refunded in full, so undo the credit
        import json
        for cur, amount in json.loads(session.stipend_credit_json or "{}").items():
            self._adjust_currency(session.character_id, cur, spent_delta=float(amount))
        session.stipend_credit_json = None

        # Reverse grants
        for grant in session.currency_grants:
            self._adjust_currency(
                session.character_id, grant.currency_name, total_delta=-grant.amount
            )

        session.status = "abandoned"
        session.completed_at = datetime.now(timezone.utc)
        self.db.commit()
        self.db.refresh(session)
        return session

    # ── Currency helpers ──────────────────────────────────────────────────────

    def add_currency_grant(
        self,
        session: JumpSession,
        currency_name: str,
        amount: float,
        source_label: str = "",
    ) -> CurrencyGrant:
        grant = CurrencyGrant(
            id=new_id(),
            session_id=session.id,
            currency_name=currency_name,
            amount=amount,
            source_label=source_label or None,
        )
        self.db.add(grant)
        self._adjust_currency(session.character_id, currency_name, total_delta=amount)
        self.db.commit()
        self.db.refresh(grant)
        return grant

    def find_grant_by_label(self, session_id: str, source_label: str) -> Optional[CurrencyGrant]:
        return (
            self.db.query(CurrencyGrant)
            .filter(
                CurrencyGrant.session_id == session_id,
                CurrencyGrant.source_label == source_label,
            )
            .first()
        )

    def remove_currency_grant(self, grant: CurrencyGrant) -> None:
        """Reverse a grant: take the amount back out of the wallet and delete the ledger row."""
        sess = self.db.get(JumpSession, grant.session_id)
        if sess:
            self._adjust_currency(sess.character_id, grant.currency_name, total_delta=-grant.amount)
        self.db.delete(grant)
        self.db.commit()

    def _grant_starting_budget(self, session: JumpSession) -> None:
        """Read ParsedDocument from disk and grant each currency's starting_budget."""
        try:
            from app.storage.file_storage import load_parsed_document
            parsed = load_parsed_document(session.doc_id)
            if not parsed:
                return
            for currency_def in parsed.currencies:
                grant = CurrencyGrant(
                    id=new_id(),
                    session_id=session.id,
                    currency_name=currency_def.name,
                    amount=currency_def.starting_budget,
                    source_label="Starting Budget",
                )
                self.db.add(grant)
                self._adjust_currency(
                    session.character_id,
                    currency_def.name,
                    total_delta=currency_def.starting_budget,
                )
        except Exception as exc:
            import logging
            logging.getLogger(__name__).warning(
                "Could not grant starting budget for session %s: %s", session.id, exc
            )

    def _adjust_currency(
        self,
        character_id: str,
        currency_name: str,
        total_delta: float = 0.0,
        spent_delta: float = 0.0,
    ) -> None:
        """Upsert the Currency wallet row and apply deltas."""
        wallet = (
            self.db.query(Currency)
            .filter(
                Currency.character_id == character_id,
                Currency.currency_name == currency_name,
            )
            .first()
        )
        if not wallet:
            wallet = Currency(
                id=new_id(),
                character_id=character_id,
                currency_name=currency_name,
                total_amount=0.0,
                spent_amount=0.0,
            )
            self.db.add(wallet)
            self.db.flush()
        wallet.total_amount = round((wallet.total_amount or 0.0) + total_delta, 4)
        wallet.spent_amount = round((wallet.spent_amount or 0.0) + spent_delta, 4)
