"""stipend credit on jump sessions

Revision ID: 0002_stipend_credit
Revises: 0001_initial
Create Date: 2026-11-02
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0002_stipend_credit"
down_revision: Union[str, None] = "0001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("jump_sessions") as batch:
        batch.add_column(sa.Column("stipend_credit_json", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("jump_sessions") as batch:
        batch.drop_column("stipend_credit_json")
