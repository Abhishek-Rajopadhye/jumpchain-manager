"""
BaseRepository — shared helpers for all domain repositories.

Conventions:
  - All IDs are 16-char hex strings (uuid4, hyphens stripped).
  - Every write method commits; callers don't need to.
  - get_* methods return None on miss; callers raise 404 in routes.
"""
from __future__ import annotations

import uuid
from typing import TypeVar, Generic, Type, Optional

from sqlalchemy.orm import Session
from app.db.database import Base

ModelT = TypeVar("ModelT", bound=Base)


def new_id() -> str:
    return uuid.uuid4().hex[:16]


class BaseRepository(Generic[ModelT]):
    def __init__(self, model: Type[ModelT], db: Session):
        self.model = model
        self.db    = db

    def get(self, id: str) -> Optional[ModelT]:
        return self.db.get(self.model, id)

    def list_all(self) -> list[ModelT]:
        return self.db.query(self.model).all()

    def delete(self, obj: ModelT) -> None:
        self.db.delete(obj)
        self.db.commit()

    def save(self, obj: ModelT) -> ModelT:
        self.db.add(obj)
        self.db.commit()
        self.db.refresh(obj)
        return obj
