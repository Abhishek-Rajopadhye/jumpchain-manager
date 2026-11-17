from __future__ import annotations
from datetime import datetime
from typing import Optional, TYPE_CHECKING
from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.database import Base

if TYPE_CHECKING:
    from app.models.sessions import JumpSession


class Selection(Base):
    __tablename__ = "selections"

    id:               Mapped[str]   = mapped_column(String, primary_key=True)
    session_id:       Mapped[str]   = mapped_column(ForeignKey("jump_sessions.id", ondelete="CASCADE"))
    option_id:        Mapped[str]   = mapped_column(String, nullable=False)  # ParsedOption.id
    quantity:         Mapped[int]   = mapped_column(Integer, default=1)
    discount_applied: Mapped[float] = mapped_column(Float, default=0.0)
    currency_used:    Mapped[Optional[str]] = mapped_column(String)
    cost_paid:        Mapped[float] = mapped_column(Float, default=0.0)
    notes:            Mapped[Optional[str]] = mapped_column(Text)
    selected_at:      Mapped[datetime] = mapped_column(DateTime, default=func.now())

    session: Mapped[JumpSession] = relationship("JumpSession", back_populates="selections")
