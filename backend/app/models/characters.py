from __future__ import annotations
from datetime import datetime
from typing import Optional, TYPE_CHECKING
from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.database import Base

if TYPE_CHECKING:
    from app.models.users import User
    from app.models.jumpchains import Jumpchain
    from app.models.sessions import JumpSession
    from app.models.currencies import Currency
    from app.models.items import Item
    from app.models.ai import AISession


class Character(Base):
    __tablename__ = "characters"

    id:           Mapped[str] = mapped_column(String, primary_key=True)
    user_id:      Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name:         Mapped[str] = mapped_column(String, nullable=False)
    description:  Mapped[Optional[str]] = mapped_column(Text)
    avatar_path:  Mapped[Optional[str]] = mapped_column(String)
    notes:        Mapped[Optional[str]] = mapped_column(Text)
    created_at:   Mapped[datetime] = mapped_column(DateTime, default=func.now())

    user:       Mapped[User]            = relationship("User", back_populates="characters")
    jumpchains: Mapped[list[Jumpchain]] = relationship(
        "Jumpchain", back_populates="character", cascade="all, delete-orphan"
    )
    sessions:   Mapped[list[JumpSession]] = relationship(
        "JumpSession", back_populates="character", cascade="all, delete-orphan"
    )
    currencies: Mapped[list[Currency]] = relationship(
        "Currency", back_populates="character", cascade="all, delete-orphan"
    )
    items:      Mapped[list[Item]] = relationship(
        "Item", back_populates="character", cascade="all, delete-orphan"
    )
    ai_sessions: Mapped[list[AISession]] = relationship(
        "AISession", back_populates="character"
    )
