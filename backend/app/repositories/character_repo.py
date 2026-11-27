from __future__ import annotations
from typing import Optional
from sqlalchemy.orm import Session, joinedload
from app.models.characters import Character
from app.models.currencies import Currency
from app.models.items import Item
from app.models.sessions import JumpSession
from app.repositories.base import BaseRepository, new_id


class CharacterRepository(BaseRepository[Character]):
    def __init__(self, db: Session):
        super().__init__(Character, db)

    def list_all(self) -> list[Character]:
        return self.db.query(Character).order_by(Character.created_at.desc(), Character.id).all()

    def list_for_user(self, user_id: str) -> list[Character]:
        return (
            self.db.query(Character)
            .filter(Character.user_id == user_id)
            .order_by(Character.created_at.desc())
            .all()
        )

    def get_with_relations(self, character_id: str) -> Optional[Character]:
        """Eager-load currencies, items, jumpchains for a single character."""
        return (
            self.db.query(Character)
            .options(
                joinedload(Character.currencies),
                joinedload(Character.items),
                joinedload(Character.jumpchains),
            )
            .filter(Character.id == character_id)
            .first()
        )

    def create(self, user_id: str, name: str, description: str = "", notes: str = "") -> Character:
        char = Character(
            id=new_id(),
            user_id=user_id,
            name=name,
            description=description or None,
            notes=notes or None,
        )
        return self.save(char)

    def update(self, char: Character, **fields) -> Character:
        allowed = {"name", "description", "avatar_path", "notes"}
        for k, v in fields.items():
            if k in allowed:
                setattr(char, k, v)
        self.db.commit()
        self.db.refresh(char)
        return char

    def get_history(self, character_id: str) -> dict:
        """
        Aggregate view: all completed sessions, currency wallets, and items.
        Used by the character history endpoint.
        """
        char = self.db.get(Character, character_id)
        if not char:
            return {}

        sessions = (
            self.db.query(JumpSession)
            .filter(
                JumpSession.character_id == character_id,
                JumpSession.status == "completed",
            )
            .order_by(JumpSession.started_at)
            .all()
        )

        currencies = (
            self.db.query(Currency)
            .filter(Currency.character_id == character_id)
            .all()
        )

        items = (
            self.db.query(Item)
            .filter(Item.character_id == character_id)
            .all()
        )

        return {
            "character_id": character_id,
            "name": char.name,
            "completed_jumps": len(sessions),
            "currencies": [
                {
                    "name": c.currency_name,
                    "total": c.total_amount,
                    "spent": c.spent_amount,
                    "available": c.available,
                }
                for c in currencies
            ],
            "items": [
                {
                    "id": i.id,
                    "name": i.name,
                    "description": i.description,
                    "quantity": i.quantity,
                    "source_doc_id": i.source_doc_id,
                }
                for i in items
            ],
        }
