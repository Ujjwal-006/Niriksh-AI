"""Phase 3 agent_actions audit table

Revision ID: 0003_phase3_agent_actions
Revises: 0002_phase2_rag_columns
Create Date: 2026-12-03
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.db.types import GUID, JSONType

revision: str = "0003_phase3_agent_actions"
down_revision: Union[str, None] = "0002_phase2_rag_columns"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "agent_actions",
        sa.Column("id", GUID(), nullable=False),
        sa.Column("conversation_id", GUID(), nullable=False),
        sa.Column("agent_id", GUID(), nullable=True),
        sa.Column("action_type", sa.String(length=64), nullable=False),
        sa.Column("payload_json", JSONType(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["conversations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["agent_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_agent_actions_conversation_id",
        "agent_actions",
        ["conversation_id"],
        unique=False,
    )
    op.create_index(
        "ix_agent_actions_agent_id",
        "agent_actions",
        ["agent_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_agent_actions_agent_id", table_name="agent_actions")
    op.drop_index("ix_agent_actions_conversation_id", table_name="agent_actions")
    op.drop_table("agent_actions")
