"""initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-06-15

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("PRAGMA journal_mode=WAL")
    op.execute("PRAGMA foreign_keys=ON")

    op.create_table(
        "users",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("username", sa.String, nullable=False, unique=True),
        sa.Column("display_name", sa.String, nullable=False),
        sa.Column("avatar_path", sa.String),
        sa.Column("settings_json", sa.Text, server_default="{}"),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
    )

    op.create_table(
        "documents",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("name", sa.String, nullable=False),
        sa.Column("description", sa.Text),
        sa.Column("filepath", sa.String, nullable=False),
        sa.Column("thumbnail_path", sa.String),
        sa.Column("doc_type", sa.String, server_default="jumpchain"),
        sa.Column("parsed_at", sa.DateTime),
        sa.Column("parser_used", sa.String),
        sa.Column("status", sa.String, server_default="pending"),
        sa.Column("error_msg", sa.Text),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
    )

    op.create_table(
        "parsing_jobs",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("doc_id", sa.String, sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String, server_default="queued"),
        sa.Column("parser_used", sa.String),
        sa.Column("progress_pct", sa.Float, server_default="0"),
        sa.Column("started_at", sa.DateTime),
        sa.Column("completed_at", sa.DateTime),
        sa.Column("error_msg", sa.Text),
    )

    op.create_table(
        "characters",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("user_id", sa.String, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String, nullable=False),
        sa.Column("description", sa.Text),
        sa.Column("avatar_path", sa.String),
        sa.Column("notes", sa.Text),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
    )

    op.create_table(
        "jumpchains",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("character_id", sa.String, sa.ForeignKey("characters.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String, nullable=False),
        sa.Column("description", sa.Text),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
    )

    op.create_table(
        "jumpchain_jumps",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("jumpchain_id", sa.String, sa.ForeignKey("jumpchains.id", ondelete="CASCADE"), nullable=False),
        sa.Column("doc_id", sa.String, sa.ForeignKey("documents.id"), nullable=False),
        sa.Column("sequence_number", sa.Integer, nullable=False),
        sa.Column("label", sa.String),
        sa.Column("notes", sa.Text),
        sa.UniqueConstraint("jumpchain_id", "sequence_number"),
    )

    op.create_table(
        "jump_sessions",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("character_id", sa.String, sa.ForeignKey("characters.id", ondelete="CASCADE"), nullable=False),
        sa.Column("doc_id", sa.String, sa.ForeignKey("documents.id"), nullable=False),
        sa.Column("jumpchain_jump_id", sa.String, sa.ForeignKey("jumpchain_jumps.id")),
        sa.Column("status", sa.String, server_default="in_progress"),
        sa.Column("started_at", sa.DateTime, server_default=sa.func.now()),
        sa.Column("completed_at", sa.DateTime),
    )

    op.create_table(
        "selections",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("session_id", sa.String, sa.ForeignKey("jump_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("option_id", sa.String, nullable=False),
        sa.Column("quantity", sa.Integer, server_default="1"),
        sa.Column("discount_applied", sa.Float, server_default="0"),
        sa.Column("currency_used", sa.String),
        sa.Column("cost_paid", sa.Float, server_default="0"),
        sa.Column("notes", sa.Text),
        sa.Column("selected_at", sa.DateTime, server_default=sa.func.now()),
    )

    op.create_table(
        "currencies",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("character_id", sa.String, sa.ForeignKey("characters.id", ondelete="CASCADE"), nullable=False),
        sa.Column("currency_name", sa.String, nullable=False),
        sa.Column("total_amount", sa.Float, server_default="0"),
        sa.Column("spent_amount", sa.Float, server_default="0"),
        sa.Column("updated_at", sa.DateTime, server_default=sa.func.now()),
        sa.UniqueConstraint("character_id", "currency_name"),
    )

    op.create_table(
        "currency_grants",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("session_id", sa.String, sa.ForeignKey("jump_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("currency_name", sa.String, nullable=False),
        sa.Column("amount", sa.Float, nullable=False),
        sa.Column("source_label", sa.String),
        sa.Column("granted_at", sa.DateTime, server_default=sa.func.now()),
    )

    op.create_table(
        "items",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("character_id", sa.String, sa.ForeignKey("characters.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String, nullable=False),
        sa.Column("description", sa.Text),
        sa.Column("source_doc_id", sa.String, sa.ForeignKey("documents.id")),
        sa.Column("source_option_id", sa.String),
        sa.Column("quantity", sa.Integer, server_default="1"),
        sa.Column("acquired_at", sa.DateTime, server_default=sa.func.now()),
    )

    op.create_table(
        "embedding_jobs",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("doc_id", sa.String, sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String, server_default="queued"),
        sa.Column("llm_plugin", sa.String),
        sa.Column("started_at", sa.DateTime),
        sa.Column("completed_at", sa.DateTime),
        sa.Column("error_msg", sa.Text),
    )

    op.create_table(
        "ai_sessions",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("character_id", sa.String, sa.ForeignKey("characters.id", ondelete="SET NULL")),
        sa.Column("prompt", sa.Text, nullable=False),
        sa.Column("response", sa.Text),
        sa.Column("docs_used", sa.Text, server_default="[]"),
        sa.Column("llm_plugin", sa.String),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
    )

    # Indexes
    for table, col in [
        ("parsing_jobs", "doc_id"), ("characters", "user_id"),
        ("jumpchains", "character_id"), ("jumpchain_jumps", "jumpchain_id"),
        ("jump_sessions", "character_id"), ("jump_sessions", "doc_id"),
        ("selections", "session_id"), ("currencies", "character_id"),
        ("items", "character_id"), ("ai_sessions", "character_id"),
    ]:
        op.create_index(f"ix_{table}_{col}", table, [col])


def downgrade() -> None:
    for t in [
        "ai_sessions", "embedding_jobs", "items", "currency_grants",
        "currencies", "selections", "jump_sessions", "jumpchain_jumps",
        "jumpchains", "characters", "parsing_jobs", "documents", "users",
    ]:
        op.drop_table(t)
