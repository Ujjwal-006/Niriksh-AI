from datetime import datetime
from typing import Any
import uuid

from pydantic import BaseModel, ConfigDict, Field


class TrendPoint(BaseModel):
    label: str
    score: float


class AgentChartPoint(BaseModel):
    agent_name: str
    qa_score: float
    conversations: int


class SentimentBreakdown(BaseModel):
    positive: int
    neutral: int
    negative: int


class DashboardOverviewResponse(BaseModel):
    data_source: str
    total_conversations: int
    evaluated_conversations: int = 0
    average_qa_score: float | None
    compliance_violations: int
    low_resolution_rate: float = 0.0
    high_risk_conversations: int = 0
    awaiting_review: int
    qa_score_trend: list[TrendPoint]
    compliance_trend: list[dict[str, Any]] = Field(default_factory=list)
    fcr_trend: list[dict[str, Any]] = Field(default_factory=list)
    agent_performance: list[AgentChartPoint]
    agent_leaderboard: list[dict[str, Any]] = Field(default_factory=list)
    team_performance: list[dict[str, Any]] = Field(default_factory=list)
    sentiment_breakdown: SentimentBreakdown
    knowledge_gap_summary: dict[str, Any] = Field(default_factory=dict)
    priority_tickets: list[dict[str, Any]] = Field(default_factory=list)


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    conversation_id: uuid.UUID
    sender: str
    text_redacted: str
    intent: str | None = None
    sentiment: str | None = None
    sentiment_score: float | None = None
    copilot_payload: dict[str, Any] | None = None
    timestamp: datetime


class ConversationMessageCreateRequest(BaseModel):
    sender: str = Field(pattern="^(customer|agent)$")
    content: str = Field(min_length=1, max_length=4000)
    action_type: str | None = None
    suggestion_id: str | None = None
    confidence_threshold: float = Field(default=0.36, ge=0.0, le=1.0)


class AgentActionCreateRequest(BaseModel):
    action_type: str = Field(min_length=2, max_length=64)
    payload: dict[str, Any] = Field(default_factory=dict)


class ConversationOut(BaseModel):
    id: uuid.UUID
    customer_id: str
    customer_name: str
    customer_tier: str
    agent_id: uuid.UUID | None = None
    agent_name: str | None = None
    channel: str
    status: str
    detected_intent: str | None = None
    overall_sentiment: str | None = None
    duration_seconds: int | None = None
    started_at: datetime
    ended_at: datetime | None = None


class ConversationDetailOut(ConversationOut):
    messages: list[MessageOut] = Field(default_factory=list)


class ConversationCreateRequest(BaseModel):
    customer_id: str = Field(min_length=1, max_length=128)
    customer_name: str = Field(min_length=1, max_length=255)
    customer_tier: str = "standard"
    channel: str = "chat"


class KnowledgeDocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    doc_title: str
    category: str
    file_type: str
    source_filename: str | None = None
    checksum: str | None = None
    file_size_bytes: int = 0
    chunk_count: int = 0
    status: str
    version: int
    is_active: bool = True
    uploaded_by: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class KBChunkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    chunk_index: int
    content: str
    token_count: int
    section_title: str | None = None
    parent_heading: str | None = None
    clause_id: str | None = None
    page_number: int | None = None


class KnowledgeDocumentDetailOut(KnowledgeDocumentOut):
    chunks: list[KBChunkOut] = Field(default_factory=list)


class KnowledgeUploadResponse(BaseModel):
    document: KnowledgeDocumentOut
    embedding_provider: str


class KnowledgeReindexRequest(BaseModel):
    document_id: uuid.UUID | None = None


class KnowledgeReindexResponse(BaseModel):
    documents_reindexed: int
    chunks_indexed: int
    embedding_provider: str


class KnowledgeDocumentCreateRequest(BaseModel):
    doc_title: str = Field(min_length=2, max_length=255)
    category: str = Field(default="general", max_length=128)
    file_type: str = Field(default="markdown", max_length=64)
    source_filename: str | None = None
    raw_content: str = Field(default="")


class RAGQueryRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=20)
    confidence_threshold: float = Field(default=0.36, ge=0.0, le=1.0)
    log_gaps: bool = True
    conversation_id: uuid.UUID | None = None
    allow_unique_gemini: bool = False


class RAGCitationOut(BaseModel):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    doc_title: str
    category: str
    file_type: str
    version: int
    section_title: str | None = None
    parent_heading: str | None = None
    clause_id: str | None = None
    page_number: int | None = None
    snippet: str
    vector_score: float
    bm25_score: float
    hybrid_score: float
    rerank_score: float


class RAGConflictOut(BaseModel):
    document_a_id: uuid.UUID
    document_a_title: str
    document_b_id: uuid.UUID
    document_b_title: str
    reason: str


class PreloadedQACreateRequest(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    answer: str = Field(min_length=2, max_length=8000)
    category: str = Field(default="general", max_length=128)
    keywords: list[str] = Field(default_factory=list)
    is_approved: bool = True


class PreloadedQABulkImportRequest(BaseModel):
    items: list[PreloadedQACreateRequest] = Field(min_length=1, max_length=200)


class PreloadedQAUpdateRequest(BaseModel):
    question: str | None = Field(default=None, min_length=2, max_length=2000)
    answer: str | None = Field(default=None, min_length=2, max_length=8000)
    category: str | None = Field(default=None, max_length=128)
    keywords: list[str] | None = None
    is_approved: bool | None = None
    is_active: bool | None = None


class PreloadedQAOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    question: str
    answer: str
    category: str
    keywords: list[str] = Field(default_factory=list)
    source: str
    is_approved: bool
    is_active: bool
    usage_count: int = 0
    created_by: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class PreloadedQAMatchOut(BaseModel):
    id: uuid.UUID
    question: str
    answer: str
    category: str
    source: str
    vector_score: float
    bm25_score: float
    rerank_score: float


class RAGQueryResponse(BaseModel):
    query: str
    supported: bool
    answer_suppressed: bool
    confidence: float
    confidence_threshold: float
    answer: str | None = None
    suppression_reason: str | None = None
    embedding_provider: str
    knowledge_gap_logged: bool
    knowledge_gap_id: uuid.UUID | None = None
    conflict_detected: bool
    conflicts: list[RAGConflictOut] = Field(default_factory=list)
    citations: list[RAGCitationOut] = Field(default_factory=list)
    match_tier: str = "hybrid_kb"
    answer_source: str | None = None
    best_preloaded_score: float = 0.0
    preloaded_matches: list[PreloadedQAMatchOut] = Field(default_factory=list)


class KnowledgeGapOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    topic: str
    sample_query: str
    occurrence_count: int
    avg_retrieval_confidence: float
    status: str
    conversation_id: uuid.UUID | None = None
    resolved_document_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class KnowledgeGapUpdateRequest(BaseModel):
    status: str = Field(pattern="^(open|drafted|resolved|dismissed)$")
    resolved_document_id: uuid.UUID | None = None


class QAEvaluationOut(BaseModel):
    id: uuid.UUID
    ticket_id: str
    conversation_id: uuid.UUID
    evaluation_version: int = 1
    agent_name: str
    overall_score: float | None = None
    sub_scores: dict[str, float]
    flags: list[str]
    compliance_status: str
    sentiment: str
    evaluation_status: str
    human_review_status: str = "pending_review"
    risk_level: str
    provider_mode: str = "unprocessed"
    retry_count: int = 0
    summary: str | None = None
    evaluated_at: datetime | None = None
    created_at: datetime


class QAFlagOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    flag_code: str
    title: str
    severity: str
    source_module: str
    description: str
    created_at: datetime


class QAEvidenceReferenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    message_id: uuid.UUID | None = None
    source_type: str
    reference_label: str
    excerpt: str
    observation: str | None = None


class QAComplianceCheckOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    rule_id: uuid.UUID | None = None
    rule_code: str
    rule_name: str
    category: str
    passed: bool
    severity: str
    deterministic: bool
    evidence_excerpt: str | None = None
    details: str


class QAJobLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    conversation_id: uuid.UUID
    evaluation_id: uuid.UUID | None = None
    task_id: str | None = None
    status: str
    attempt: int
    max_retries: int
    queue_backend: str
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime


class QAEvaluationDetailOut(QAEvaluationOut):
    summary_bullets: list[str] = Field(default_factory=list)
    score_justification: str | None = None
    positive_behaviors: list[str] = Field(default_factory=list)
    negative_behaviors: list[str] = Field(default_factory=list)
    missed_opportunities: list[str] = Field(default_factory=list)
    error_message: str | None = None
    human_reviewer_id: uuid.UUID | None = None
    human_review_notes: str | None = None
    human_override_score: float | None = None
    human_override_reason: str | None = None
    original_ai_score: float | None = None
    reviewed_at: datetime | None = None
    auto_flags: list[str] = Field(default_factory=list)
    resolution_status: str = "resolved"
    transcript: list[MessageOut] = Field(default_factory=list)
    retrieved_policies: list[dict[str, Any]] = Field(default_factory=list)
    suggestions_history: list[dict[str, Any]] = Field(default_factory=list)
    agent_actions: list[dict[str, Any]] = Field(default_factory=list)
    qa_flags: list[QAFlagOut] = Field(default_factory=list)
    evidence_references: list[QAEvidenceReferenceOut] = Field(default_factory=list)
    compliance_checks: list[QAComplianceCheckOut] = Field(default_factory=list)
    job_logs: list[QAJobLogOut] = Field(default_factory=list)


class QATriggerRequest(BaseModel):
    force_new_version: bool = False
    simulate_failure: bool = False


class QATriggerResponse(BaseModel):
    evaluation: QAEvaluationDetailOut
    job_log: QAJobLogOut
    deduplicated: bool


class QAHumanReviewRequest(BaseModel):
    human_review_status: str = Field(
        pattern="^(pending_review|reviewed|approved|disputed)$"
    )
    human_review_notes: str | None = Field(default=None, max_length=2000)
    override_overall_score: float | None = Field(default=None, ge=0.0, le=100.0)
    override_reason: str | None = Field(default=None, max_length=1000)


class ComplianceRuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str
    category: str
    applies_to_intent: str | None = None
    severity: str
    weight: float
    detection_keywords: list[str]
    is_active: bool
    created_at: datetime


class ComplianceRuleCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    description: str = Field(min_length=5, max_length=2000)
    category: str = Field(default="mandatory", max_length=64)
    applies_to_intent: str | None = None
    severity: str = Field(default="medium", pattern="^(low|medium|high|critical)$")
    weight: float = Field(default=1.0, ge=0.1, le=10.0)
    detection_keywords: list[str] = Field(default_factory=list)


class AgentPerformanceOut(BaseModel):
    agent_id: uuid.UUID
    agent_name: str
    email: str
    role: str
    team_name: str | None = None
    qa_score: float | None = None
    compliance_rate: float | None = None
    resolution_rate: float | None = None
    conversation_count: int
    trend: list[float]
