from __future__ import annotations
from datetime import datetime
from typing import Optional, TYPE_CHECKING
from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.database import Base

if TYPE_CHECKING:
    from app.models.characters import Character
    from app.models.documents import Document
    from app.models.jumpchains import JumpchainJump
    from app.models.selections import Selection
    from app.models.currencies import CurrencyGrant


class JumpSession(Base):
    __tablename__ = "jump_sessions"

    id:                Mapped[str] = mapped_column(String, primary_key=True)
    character_id:      Mapped[str] = mapped_column(ForeignKey("characters.id", ondelete="CASCADE"))
    doc_id:            Mapped[str] = mapped_column(ForeignKey("documents.id"))
    jumpchain_jump_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("jumpchain_jumps.id"), nullable=True
    )
    # in_progress | completed | abandoned
    status:       Mapped[str]               = mapped_column(String, default="in_progress")
    started_at:   Mapped[datetime]          = mapped_column(DateTime, default=func.now())
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    # {"CP": 250.0}: how many points of category stipends have been credited back to the wallet so far
    stipend_credit_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    character:     Mapped[Character]          = relationship("Character", back_populates="sessions")
    document:      Mapped[Document]           = relationship("Document")
    jumpchain_jump: Mapped[Optional[JumpchainJump]] = relationship(
        "JumpchainJump", back_populates="session"
    )
    selections:    Mapped[list[Selection]]    = relationship(
        "Selection", back_populates="session", cascade="all, delete-orphan"
    )
    currency_grants: Mapped[list[CurrencyGrant]] = relationship(
        "CurrencyGrant", back_populates="session", cascade="all, delete-orphan"
    )
