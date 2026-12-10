from datetime import datetime, timezone
import uuid
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.db.types import GUID, JSONType


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ComplianceRule(Base):
    __tablename__ = "compliance_rules"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="mandatory")
    applies_to_intent: Mapped[str | None] = mapped_column(String(128), nullable=True)
    severity: Mapped[str] = mapped_column(String(32), nullable=False, default="medium")
    weight: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    detection_keywords: Mapped[list[str]] = mapped_column(
        JSONType(), nullable=False, default=list
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


class QAEvaluation(Base):
    __tablename__ = "qa_evaluations"
    __table_args__ = (
        UniqueConstraint(
            "conversation_id", "evaluation_version", name="uq_qa_eval_conv_version"
        ),
        Index("ix_qa_eval_status_created", "evaluation_status", "created_at"),
        Index("ix_qa_eval_score", "overall_score"),
    )

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    evaluation_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    overall_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    sub_scores: Mapped[dict[str, float]] = mapped_column(
        JSONType(), nullable=False, default=dict
    )
    flags: Mapped[list[str]] = mapped_column(
        JSONType(), nullable=False, default=list
    )
    evaluation_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="queued"
    )
    risk_level: Mapped[str] = mapped_column(String(32), nullable=False, default="low")
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary_bullets: Mapped[list[str]] = mapped_column(
        JSONType(), nullable=False, default=list
    )
    score_justification: Mapped[str | None] = mapped_column(Text, nullable=True)
    positive_behaviors: Mapped[list[str]] = mapped_column(
        JSONType(), nullable=False, default=list
    )
    negative_behaviors: Mapped[list[str]] = mapped_column(
        JSONType(), nullable=False, default=list
    )
    missed_opportunities: Mapped[list[str]] = mapped_column(
        JSONType(), nullable=False, default=list
    )
    rule_results: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONType(), nullable=False, default=list
    )
    coaching_notes: Mapped[list[str]] = mapped_column(
        JSONType(), nullable=False, default=list
    )
    provider_mode: Mapped[str] = mapped_column(
        String(64), nullable=False, default="unprocessed"
    )
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    human_review_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="pending_review"
    )
    human_reviewer_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    human_review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    human_override_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    human_override_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    original_ai_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    evaluated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )

    flag_items: Mapped[list["QAFlag"]] = relationship(
        "QAFlag", back_populates="evaluation", cascade="all, delete-orphan"
    )
    evidence_items: Mapped[list["QAEvidenceReference"]] = relationship(
        "QAEvidenceReference", back_populates="evaluation", cascade="all, delete-orphan"
    )
    compliance_checks: Mapped[list["QAComplianceCheck"]] = relationship(
        "QAComplianceCheck", back_populates="evaluation", cascade="all, delete-orphan"
    )


class QAFlag(Base):
    __tablename__ = "qa_flags"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    evaluation_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("qa_evaluations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    flag_code: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    severity: Mapped[str] = mapped_column(String(32), nullable=False, default="medium")
    source_module: Mapped[str] = mapped_column(
        String(64), nullable=False, default="compliance_rule_engine"
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )

    evaluation: Mapped["QAEvaluation"] = relationship(
        "QAEvaluation", back_populates="flag_items"
    )


class QAEvidenceReference(Base):
    __tablename__ = "qa_evidence_references"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    evaluation_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("qa_evaluations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    message_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("messages.id", ondelete="SET NULL"), nullable=True
    )
    source_type: Mapped[str] = mapped_column(
        String(64), nullable=False, default="transcript_turn"
    )
    reference_label: Mapped[str] = mapped_column(String(255), nullable=False)
    excerpt: Mapped[str] = mapped_column(Text, nullable=False)
    observation: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )

    evaluation: Mapped["QAEvaluation"] = relationship(
        "QAEvaluation", back_populates="evidence_items"
    )


class QAComplianceCheck(Base):
    __tablename__ = "qa_compliance_checks"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    evaluation_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("qa_evaluations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    rule_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("compliance_rules.id", ondelete="SET NULL"), nullable=True
    )
    rule_code: Mapped[str] = mapped_column(String(64), nullable=False)
    rule_name: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    severity: Mapped[str] = mapped_column(String(32), nullable=False, default="medium")
    deterministic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    evidence_excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)
    details: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )

    evaluation: Mapped["QAEvaluation"] = relationship(
        "QAEvaluation", back_populates="compliance_checks"
    )


class QAJobLog(Base):
    __tablename__ = "qa_job_logs"
    __table_args__ = (
        Index("ix_qa_job_logs_status_created", "status", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    evaluation_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("qa_evaluations.id", ondelete="SET NULL"), nullable=True
    )
    task_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    queue_backend: Mapped[str] = mapped_column(
        String(64), nullable=False, default="inline_dev_fallback"
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class KnowledgeGap(Base):
    __tablename__ = "knowledge_gaps"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    topic: Mapped[str] = mapped_column(String(255), nullable=False)
    sample_query: Mapped[str] = mapped_column(Text, nullable=False)
    occurrence_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    avg_retrieval_confidence: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.0
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="open")
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True
    )
    resolved_document_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("knowledge_documents.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )
