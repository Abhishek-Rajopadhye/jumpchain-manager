from __future__ import annotations
from typing import Optional
from sqlalchemy.orm import Session
from app.models.selections import Selection
from app.models.currencies import Currency
from app.repositories.base import BaseRepository, new_id


class SelectionRepository(BaseRepository[Selection]):
    def __init__(self, db: Session):
        super().__init__(Selection, db)

    def list_for_session(self, session_id: str) -> list[Selection]:
        return (
            self.db.query(Selection)
            .filter(Selection.session_id == session_id)
            .order_by(Selection.selected_at)
            .all()
        )

    def get_by_option(self, session_id: str, option_id: str) -> Optional[Selection]:
        return (
            self.db.query(Selection)
            .filter(
                Selection.session_id == session_id,
                Selection.option_id == option_id,
            )
            .first()
        )

    def add(
        self,
        session_id: str,
        character_id: str,
        option_id: str,
        cost: float,
        currency: str,
        quantity: int = 1,
        discount: float = 0.0,
        notes: str = "",
        check_funds: bool = True,
    ) -> Selection:
        """
        Record a selection and debit the character's currency wallet.
        Raises ValueError if insufficient funds (unless check_funds=False, for callers such as the
        jump routes that have already validated the purchase against stipends and the main budget).
        """
        actual_cost = round((cost - discount) * quantity, 4)

        # Check funds (allow negatives for drawbacks)
        if check_funds and actual_cost > 0:
            wallet = self._get_wallet(character_id, currency)
            if wallet and wallet.available < actual_cost:
                raise ValueError(
                    f"Insufficient {currency}: need {actual_cost}, "
                    f"have {wallet.available:.0f}."
                )

        sel = Selection(
            id=new_id(),
            session_id=session_id,
            option_id=option_id,
            quantity=quantity,
            discount_applied=discount,
            currency_used=currency,
            cost_paid=actual_cost,
            notes=notes or None,
        )
        self.db.add(sel)

        # Debit wallet
        self._adjust_wallet(character_id, currency, spent_delta=actual_cost)

        self.db.commit()
        self.db.refresh(sel)
        return sel

    def remove(self, sel: Selection, character_id: str) -> None:
        """Remove a selection and refund the currency."""
        if sel.currency_used and sel.cost_paid:
            self._adjust_wallet(character_id, sel.currency_used, spent_delta=-sel.cost_paid)
        self.db.delete(sel)
        self.db.commit()

    def _get_wallet(self, character_id: str, currency_name: str) -> Optional[Currency]:
        return (
            self.db.query(Currency)
            .filter(
                Currency.character_id == character_id,
                Currency.currency_name == currency_name,
            )
            .first()
        )

    def _adjust_wallet(self, character_id: str, currency_name: str, spent_delta: float) -> None:
        wallet = self._get_wallet(character_id, currency_name)
        if wallet:
            wallet.spent_amount = round(wallet.spent_amount + spent_delta, 4)
        # If no wallet exists the currency just has no tracking (edge case)
