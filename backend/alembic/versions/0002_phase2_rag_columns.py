"""Phase 2 RAG columns for knowledge_documents and kb_chunks

Revision ID: 0002_phase2_rag_columns
Revises: 0001_initial_schema
Create Date: 2026-12-03
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_phase2_rag_columns"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("knowledge_documents") as batch_op:
        batch_op.add_column(sa.Column("checksum", sa.String(length=64), nullable=True))
        batch_op.add_column(
            sa.Column("file_size_bytes", sa.Integer(), nullable=False, server_default="0")
        )
        batch_op.add_column(
            sa.Column("chunk_count", sa.Integer(), nullable=False, server_default="0")
        )
        batch_op.add_column(
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true())
        )

    with op.batch_alter_table("kb_chunks") as batch_op:
        batch_op.add_column(
            sa.Column("section_title", sa.String(length=255), nullable=True)
        )
        batch_op.add_column(
            sa.Column("parent_heading", sa.String(length=255), nullable=True)
        )
        batch_op.add_column(
            sa.Column("clause_id", sa.String(length=128), nullable=True)
        )
        batch_op.add_column(sa.Column("page_number", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("kb_chunks") as batch_op:
        batch_op.drop_column("page_number")
        batch_op.drop_column("clause_id")
        batch_op.drop_column("parent_heading")
        batch_op.drop_column("section_title")

    with op.batch_alter_table("knowledge_documents") as batch_op:
        batch_op.drop_column("is_active")
        batch_op.drop_column("chunk_count")
        batch_op.drop_column("file_size_bytes")
        batch_op.drop_column("checksum")
