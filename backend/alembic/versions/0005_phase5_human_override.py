"""Phase 5 human score override columns on qa_evaluations

Revision ID: 0005_phase5_human_override
Revises: 0004_phase4_qa_engine
Create Date: 2026-12-06
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0005_phase5_human_override"
down_revision: Union[str, None] = "0004_phase4_qa_engine"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("qa_evaluations") as batch_op:
        batch_op.add_column(sa.Column("human_override_score", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("human_override_reason", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("original_ai_score", sa.Float(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("qa_evaluations") as batch_op:
        batch_op.drop_column("original_ai_score")
        batch_op.drop_column("human_override_reason")
        batch_op.drop_column("human_override_score")
