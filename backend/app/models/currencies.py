from __future__ import annotations
from datetime import datetime
from typing import Optional, TYPE_CHECKING
from sqlalchemy import DateTime, Float, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.database import Base

if TYPE_CHECKING:
    from app.models.characters import Character
    from app.models.sessions import JumpSession


class Currency(Base):
    """
    Running wallet balance for one currency for one character.
    total_amount = sum of all grants ever received.
    spent_amount = sum of all cost_paid selections.
    available    = total_amount - spent_amount  (computed in Python).
    """
    __tablename__ = "currencies"
    __table_args__ = (UniqueConstraint("character_id", "currency_name"),)

    id:            Mapped[str]   = mapped_column(String, primary_key=True)
    character_id:  Mapped[str]   = mapped_column(ForeignKey("characters.id", ondelete="CASCADE"))
    currency_name: Mapped[str]   = mapped_column(String, nullable=False)
    total_amount:  Mapped[float] = mapped_column(Float, default=0.0)
    spent_amount:  Mapped[float] = mapped_column(Float, default=0.0)
    updated_at:    Mapped[datetime] = mapped_column(DateTime, default=func.now(), onupdate=func.now())

    character: Mapped[Character] = relationship("Character", back_populates="currencies")

    @property
    def available(self) -> float:
        return round(self.total_amount - self.spent_amount, 4)


class CurrencyGrant(Base):
    """
    Immutable ledger entry: currency awarded during a session (starting
    budget, drawback stipend, etc.).
    """
    __tablename__ = "currency_grants"

    id:            Mapped[str]   = mapped_column(String, primary_key=True)
    session_id:    Mapped[str]   = mapped_column(ForeignKey("jump_sessions.id", ondelete="CASCADE"))
    currency_name: Mapped[str]   = mapped_column(String, nullable=False)
    amount:        Mapped[float] = mapped_column(Float, nullable=False)
    source_label:  Mapped[Optional[str]] = mapped_column(String)  # e.g. "Starting Budget"
    granted_at:    Mapped[datetime] = mapped_column(DateTime, default=func.now())

    session: Mapped[JumpSession] = relationship("JumpSession", back_populates="currency_grants")
