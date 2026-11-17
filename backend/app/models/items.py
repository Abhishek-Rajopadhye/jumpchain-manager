from __future__ import annotations
from datetime import datetime
from typing import Optional, TYPE_CHECKING
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.database import Base

if TYPE_CHECKING:
    from app.models.characters import Character
    from app.models.documents import Document


class Item(Base):
    __tablename__ = "items"

    id:               Mapped[str] = mapped_column(String, primary_key=True)
    character_id:     Mapped[str] = mapped_column(ForeignKey("characters.id", ondelete="CASCADE"))
    name:             Mapped[str] = mapped_column(String, nullable=False)
    description:      Mapped[Optional[str]] = mapped_column(Text)
    source_doc_id:    Mapped[Optional[str]] = mapped_column(ForeignKey("documents.id"))
    source_option_id: Mapped[Optional[str]] = mapped_column(String)  # ParsedOption.id
    quantity:         Mapped[int]  = mapped_column(Integer, default=1)
    acquired_at:      Mapped[datetime] = mapped_column(DateTime, default=func.now())

    character:    Mapped[Character]       = relationship("Character", back_populates="items")
    source_doc:   Mapped[Optional[Document]] = relationship("Document")
