from __future__ import annotations
from datetime import datetime
from typing import Optional, TYPE_CHECKING
from sqlalchemy import DateTime, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.database import Base

if TYPE_CHECKING:
    from app.models.characters import Character


class User(Base):
    __tablename__ = "users"

    id:           Mapped[str] = mapped_column(String, primary_key=True)
    username:     Mapped[str] = mapped_column(String, unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String, nullable=False)
    avatar_path:  Mapped[Optional[str]] = mapped_column(String)
    settings_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at:   Mapped[datetime] = mapped_column(DateTime, default=func.now())

    characters: Mapped[list[Character]] = relationship(
        "Character", back_populates="user", cascade="all, delete-orphan"
    )
