from __future__ import annotations
from datetime import datetime
from typing import Optional, TYPE_CHECKING
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.database import Base

if TYPE_CHECKING:
    from app.models.characters import Character
    from app.models.documents import Document
    from app.models.sessions import JumpSession


class Jumpchain(Base):
    __tablename__ = "jumpchains"

    id:           Mapped[str] = mapped_column(String, primary_key=True)
    character_id: Mapped[str] = mapped_column(ForeignKey("characters.id", ondelete="CASCADE"))
    name:         Mapped[str] = mapped_column(String, nullable=False)
    description:  Mapped[Optional[str]] = mapped_column(Text)
    created_at:   Mapped[datetime] = mapped_column(DateTime, default=func.now())

    character: Mapped[Character]       = relationship("Character", back_populates="jumpchains")
    jumps:     Mapped[list[JumpchainJump]] = relationship(
        "JumpchainJump", back_populates="jumpchain",
        cascade="all, delete-orphan", order_by="JumpchainJump.sequence_number"
    )


class JumpchainJump(Base):
    __tablename__ = "jumpchain_jumps"
    __table_args__ = (UniqueConstraint("jumpchain_id", "sequence_number"),)

    id:              Mapped[str] = mapped_column(String, primary_key=True)
    jumpchain_id:    Mapped[str] = mapped_column(ForeignKey("jumpchains.id", ondelete="CASCADE"))
    doc_id:          Mapped[str] = mapped_column(ForeignKey("documents.id"))
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    label:           Mapped[Optional[str]] = mapped_column(String)
    notes:           Mapped[Optional[str]] = mapped_column(Text)

    jumpchain: Mapped[Jumpchain] = relationship("Jumpchain", back_populates="jumps")
    document:  Mapped[Document]  = relationship("Document")
    session:   Mapped[Optional[JumpSession]] = relationship(
        "JumpSession", back_populates="jumpchain_jump", uselist=False
    )
