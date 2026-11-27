"""how each AI answer was grounded

Revision ID: 0003_ai_run_json
Revises: 0002_stipend_credit
Create Date: 2026-11-22
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0003_ai_run_json"
down_revision: Union[str, None] = "0002_stipend_credit"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("ai_sessions") as batch:
        batch.add_column(sa.Column("run_json", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("ai_sessions") as batch:
        batch.drop_column("run_json")
