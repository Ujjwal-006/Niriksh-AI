"""Phase 6 security audit logs and performance indexes

Revision ID: 0006_phase6_security_reliability_indexes
Revises: 0005_phase5_human_override
Create Date: 2026-12-06
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0006_phase6_security_reliability_indexes"
down_revision: Union[str, None] = "0005_phase5_human_override"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("actor_id", sa.String(length=36), nullable=True),
        sa.Column("actor_email", sa.String(length=255), nullable=True),
        sa.Column("actor_role", sa.String(length=32), nullable=True),
        sa.Column("action", sa.String(length=96), nullable=False),
        sa.Column("resource_type", sa.String(length=64), nullable=False),
        sa.Column("resource_id", sa.String(length=128), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_logs_actor_id", "audit_logs", ["actor_id"], unique=False)
    op.create_index("ix_audit_logs_action", "audit_logs", ["action"], unique=False)
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"], unique=False)
    op.create_index(
        "ix_audit_logs_created_at_action",
        "audit_logs",
        ["created_at", "action"],
        unique=False,
    )
    op.create_index(
        "ix_audit_logs_resource",
        "audit_logs",
        ["resource_type", "resource_id"],
        unique=False,
    )

    op.create_index(
        "ix_conversations_status_started_at",
        "conversations",
        ["status", "started_at"],
        unique=False,
    )
    op.create_index(
        "ix_conversations_agent_status_started",
        "conversations",
        ["agent_id", "status", "started_at"],
        unique=False,
    )
    op.create_index(
        "ix_conversations_channel", "conversations", ["channel"], unique=False
    )
    op.create_index(
        "ix_messages_conv_timestamp",
        "messages",
        ["conversation_id", "timestamp"],
        unique=False,
    )
    op.create_index(
        "ix_knowledge_docs_active_updated",
        "knowledge_documents",
        ["is_active", "updated_at"],
        unique=False,
    )
    op.create_index(
        "ix_qa_eval_status_created",
        "qa_evaluations",
        ["evaluation_status", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_qa_eval_score", "qa_evaluations", ["overall_score"], unique=False
    )
    op.create_index(
        "ix_qa_job_logs_status_created",
        "qa_job_logs",
        ["status", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_qa_job_logs_status_created", table_name="qa_job_logs")
    op.drop_index("ix_qa_eval_score", table_name="qa_evaluations")
    op.drop_index("ix_qa_eval_status_created", table_name="qa_evaluations")
    op.drop_index("ix_knowledge_docs_active_updated", table_name="knowledge_documents")
    op.drop_index("ix_messages_conv_timestamp", table_name="messages")
    op.drop_index("ix_conversations_channel", table_name="conversations")
    op.drop_index("ix_conversations_agent_status_started", table_name="conversations")
    op.drop_index("ix_conversations_status_started_at", table_name="conversations")

    op.drop_index("ix_audit_logs_resource", table_name="audit_logs")
    op.drop_index("ix_audit_logs_created_at_action", table_name="audit_logs")
    op.drop_index("ix_audit_logs_created_at", table_name="audit_logs")
    op.drop_index("ix_audit_logs_action", table_name="audit_logs")
    op.drop_index("ix_audit_logs_actor_id", table_name="audit_logs")
    op.drop_table("audit_logs")
