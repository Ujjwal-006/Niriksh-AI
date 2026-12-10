"""Phase 4 QA tables: qa_flags, qa_evidence_references, qa_compliance_checks, qa_job_logs, and versioned qa_evaluations

Revision ID: 0004_phase4_qa_engine
Revises: 0003_phase3_agent_actions
Create Date: 2026-12-03
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.db.types import GUID, JSONType

revision: str = "0004_phase4_qa_engine"
down_revision: Union[str, None] = "0003_phase3_agent_actions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_uqs = inspector.get_unique_constraints("qa_evaluations")

    naming_convention = {"uq": "uq_%(table_name)s_%(column_0_name)s"}
    with op.batch_alter_table(
        "qa_evaluations",
        recreate="always",
        naming_convention=naming_convention,
    ) as batch_op:
        for uq in existing_uqs:
            if uq.get("column_names") == ["conversation_id"]:
                cname = uq.get("name") or "uq_qa_evaluations_conversation_id"
                batch_op.drop_constraint(cname, type_="unique")
        batch_op.add_column(
            sa.Column("evaluation_version", sa.Integer(), nullable=False, server_default="1")
        )
        batch_op.add_column(
            sa.Column("summary_bullets", JSONType(), nullable=False, server_default="[]")
        )
        batch_op.add_column(
            sa.Column("score_justification", sa.Text(), nullable=True)
        )
        batch_op.add_column(
            sa.Column("positive_behaviors", JSONType(), nullable=False, server_default="[]")
        )
        batch_op.add_column(
            sa.Column("negative_behaviors", JSONType(), nullable=False, server_default="[]")
        )
        batch_op.add_column(
            sa.Column("missed_opportunities", JSONType(), nullable=False, server_default="[]")
        )
        batch_op.add_column(
            sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0")
        )
        batch_op.add_column(sa.Column("error_message", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "human_review_status",
                sa.String(length=32),
                nullable=False,
                server_default="pending_review",
            )
        )
        batch_op.add_column(sa.Column("human_reviewer_id", GUID(), nullable=True))
        batch_op.add_column(sa.Column("human_review_notes", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.create_unique_constraint(
            "uq_qa_eval_conv_version", ["conversation_id", "evaluation_version"]
        )

    op.create_table(
        "qa_flags",
        sa.Column("id", GUID(), nullable=False),
        sa.Column("evaluation_id", GUID(), nullable=False),
        sa.Column("flag_code", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("severity", sa.String(length=32), nullable=False),
        sa.Column("source_module", sa.String(length=64), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["evaluation_id"], ["qa_evaluations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_qa_flags_evaluation_id", "qa_flags", ["evaluation_id"], unique=False)

    op.create_table(
        "qa_evidence_references",
        sa.Column("id", GUID(), nullable=False),
        sa.Column("evaluation_id", GUID(), nullable=False),
        sa.Column("message_id", GUID(), nullable=True),
        sa.Column("source_type", sa.String(length=64), nullable=False),
        sa.Column("reference_label", sa.String(length=255), nullable=False),
        sa.Column("excerpt", sa.Text(), nullable=False),
        sa.Column("observation", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["evaluation_id"], ["qa_evaluations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["message_id"], ["messages.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_qa_evidence_references_evaluation_id",
        "qa_evidence_references",
        ["evaluation_id"],
        unique=False,
    )

    op.create_table(
        "qa_compliance_checks",
        sa.Column("id", GUID(), nullable=False),
        sa.Column("evaluation_id", GUID(), nullable=False),
        sa.Column("rule_id", GUID(), nullable=True),
        sa.Column("rule_code", sa.String(length=64), nullable=False),
        sa.Column("rule_name", sa.String(length=255), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("passed", sa.Boolean(), nullable=False),
        sa.Column("severity", sa.String(length=32), nullable=False),
        sa.Column("deterministic", sa.Boolean(), nullable=False),
        sa.Column("evidence_excerpt", sa.Text(), nullable=True),
        sa.Column("details", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["evaluation_id"], ["qa_evaluations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["rule_id"], ["compliance_rules.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_qa_compliance_checks_evaluation_id",
        "qa_compliance_checks",
        ["evaluation_id"],
        unique=False,
    )

    op.create_table(
        "qa_job_logs",
        sa.Column("id", GUID(), nullable=False),
        sa.Column("conversation_id", GUID(), nullable=False),
        sa.Column("evaluation_id", GUID(), nullable=True),
        sa.Column("task_id", sa.String(length=128), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("max_retries", sa.Integer(), nullable=False),
        sa.Column("queue_backend", sa.String(length=64), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["evaluation_id"], ["qa_evaluations.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_qa_job_logs_conversation_id", "qa_job_logs", ["conversation_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_qa_job_logs_conversation_id", table_name="qa_job_logs")
    op.drop_table("qa_job_logs")
    op.drop_index("ix_qa_compliance_checks_evaluation_id", table_name="qa_compliance_checks")
    op.drop_table("qa_compliance_checks")
    op.drop_index("ix_qa_evidence_references_evaluation_id", table_name="qa_evidence_references")
    op.drop_table("qa_evidence_references")
    op.drop_index("ix_qa_flags_evaluation_id", table_name="qa_flags")
    op.drop_table("qa_flags")

    with op.batch_alter_table("qa_evaluations") as batch_op:
        batch_op.drop_column("reviewed_at")
        batch_op.drop_column("human_review_notes")
        batch_op.drop_column("human_reviewer_id")
        batch_op.drop_column("human_review_status")
        batch_op.drop_column("error_message")
        batch_op.drop_column("retry_count")
        batch_op.drop_column("missed_opportunities")
        batch_op.drop_column("negative_behaviors")
        batch_op.drop_column("positive_behaviors")
        batch_op.drop_column("score_justification")
        batch_op.drop_column("summary_bullets")
        batch_op.drop_column("evaluation_version")
