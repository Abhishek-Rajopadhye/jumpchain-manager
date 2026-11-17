from __future__ import annotations
from typing import Optional
from sqlalchemy.orm import Session
from app.models.items import Item
from app.repositories.base import BaseRepository, new_id


class ItemRepository(BaseRepository[Item]):
    def __init__(self, db: Session):
        super().__init__(Item, db)

    def list_for_character(self, character_id: str) -> list[Item]:
        return (
            self.db.query(Item)
            .filter(Item.character_id == character_id)
            .order_by(Item.acquired_at.desc())
            .all()
        )

    def get_by_source_option(
        self, character_id: str, source_option_id: str
    ) -> Optional[Item]:
        return (
            self.db.query(Item)
            .filter(
                Item.character_id == character_id,
                Item.source_option_id == source_option_id,
            )
            .first()
        )

    def add(
        self,
        character_id: str,
        name: str,
        description: str = "",
        source_doc_id: Optional[str] = None,
        source_option_id: Optional[str] = None,
        quantity: int = 1,
    ) -> Item:
        # If item from this option already exists, increment quantity
        if source_option_id:
            existing = self.get_by_source_option(character_id, source_option_id)
            if existing:
                existing.quantity += quantity
                self.db.commit()
                self.db.refresh(existing)
                return existing

        item = Item(
            id=new_id(),
            character_id=character_id,
            name=name,
            description=description or None,
            source_doc_id=source_doc_id,
            source_option_id=source_option_id,
            quantity=quantity,
        )
        return self.save(item)

    def update_quantity(self, item: Item, quantity: int) -> Item:
        if quantity <= 0:
            self.delete(item)
            return item
        item.quantity = quantity
        self.db.commit()
        self.db.refresh(item)
        return item
