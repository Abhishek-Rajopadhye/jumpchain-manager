from __future__ import annotations
from datetime import datetime
from typing import Optional, TYPE_CHECKING
from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.database import Base

if TYPE_CHECKING:
    from app.models.documents import Document
    from app.models.characters import Character


class EmbeddingJob(Base):
    __tablename__ = "embedding_jobs"

    id:           Mapped[str] = mapped_column(String, primary_key=True)
    doc_id:       Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    status:       Mapped[str] = mapped_column(String, default="queued")
    llm_plugin:   Mapped[Optional[str]] = mapped_column(String)
    started_at:   Mapped[Optional[datetime]] = mapped_column(DateTime)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    error_msg:    Mapped[Optional[str]] = mapped_column(Text)

    document: Mapped[Document] = relationship("Document")


class AISession(Base):
    __tablename__ = "ai_sessions"

    id:           Mapped[str] = mapped_column(String, primary_key=True)
    character_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("characters.id", ondelete="SET NULL"), nullable=True
    )
    prompt:       Mapped[str]           = mapped_column(Text, nullable=False)
    response:     Mapped[Optional[str]] = mapped_column(Text)
    docs_used:    Mapped[str]           = mapped_column(Text, default="[]")  # JSON list of doc_ids
    llm_plugin:   Mapped[Optional[str]] = mapped_column(String)
    # JSON: how the answer was grounded (retrieval mode, intent, sources with reasons, timings); NULL for older rows
    run_json:     Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at:   Mapped[datetime]      = mapped_column(DateTime, default=func.now())

    character: Mapped[Optional[Character]] = relationship("Character", back_populates="ai_sessions")
