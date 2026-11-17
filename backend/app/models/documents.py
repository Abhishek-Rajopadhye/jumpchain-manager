"""
SQLAlchemy ORM models — Document & Parsing domain (Phase 1).

Phase 2 will add the full set (characters, sessions, currencies, etc.)
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Float, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


class Document(Base):
    __tablename__ = "documents"

    id:             Mapped[str] = mapped_column(String, primary_key=True)
    name:           Mapped[str] = mapped_column(String, nullable=False)
    description:    Mapped[Optional[str]] = mapped_column(Text)
    filepath:       Mapped[str] = mapped_column(String, nullable=False)
    thumbnail_path: Mapped[Optional[str]] = mapped_column(String)
    doc_type:       Mapped[str] = mapped_column(String, default="jumpchain")
    parsed_at:      Mapped[Optional[datetime]] = mapped_column(DateTime)
    parser_used:    Mapped[Optional[str]] = mapped_column(String)
    status:         Mapped[str] = mapped_column(String, default="pending")
    error_msg:      Mapped[Optional[str]] = mapped_column(Text)
    created_at:     Mapped[datetime] = mapped_column(DateTime, default=func.now())

    parsing_jobs: Mapped[list[ParsingJob]] = relationship(
        "ParsingJob", back_populates="document", cascade="all, delete-orphan"
    )


class ParsingJob(Base):
    __tablename__ = "parsing_jobs"

    id:           Mapped[str] = mapped_column(String, primary_key=True)
    doc_id:       Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    status:       Mapped[str] = mapped_column(String, default="queued")
    parser_used:  Mapped[Optional[str]] = mapped_column(String)
    progress_pct: Mapped[float] = mapped_column(Float, default=0.0)
    started_at:   Mapped[Optional[datetime]] = mapped_column(DateTime)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    error_msg:    Mapped[Optional[str]] = mapped_column(Text)

    document: Mapped[Document] = relationship("Document", back_populates="parsing_jobs")
