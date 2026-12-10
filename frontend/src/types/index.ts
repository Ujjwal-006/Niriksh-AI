export type UserRole = "agent" | "manager" | "admin";

export interface User {
  id: string;
  name: string;
  email: string;
  role: UserRole;
  team_id?: string | null;
  is_active: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface HealthResponse {
  status: "ok" | "degraded";
  service: string;
  version: string;
  environment: string;
  database: {
    connected: boolean;
    dialect: string;
    detail: string;
  };
  redis: {
    connected: boolean;
    detail: string;
  };
}

export interface DashboardOverview {
  data_source: string;
  total_conversations: number;
  evaluated_conversations: number;
  average_qa_score: number | null;
  compliance_violations: number;
  low_resolution_rate: number;
  high_risk_conversations: number;
  awaiting_review: number;
  qa_score_trend: { label: string; score: number; count?: number }[];
  compliance_trend: { label: string; compliance_rate: number; violations: number }[];
  fcr_trend: { label: string; fcr_rate: number; resolved_count: number }[];
  agent_performance: { agent_name: string; qa_score: number; conversations: number }[];
  agent_leaderboard: {
    agent_id: string;
    agent_name: string;
    email: string;
    role: string;
    team_id?: string | null;
    team_name: string;
    qa_score: number | null;
    compliance_rate: number | null;
    resolution_rate: number | null;
    violation_count: number;
    conversation_count: number;
    trend: number[];
  }[];
  team_performance: {
    team_id?: string | null;
    team_name: string;
    agent_count: number;
    conversation_count: number;
    evaluated_count: number;
    avg_qa_score: number | null;
    compliance_rate: number | null;
    resolution_rate: number | null;
    violation_count: number;
  }[];
  sentiment_breakdown: { positive: number; neutral: number; negative: number };
  knowledge_gap_summary: {
    total_gaps: number;
    open_gaps: number;
    total_occurrences: number;
    top_gaps: {
      id: string;
      topic: string;
      sample_query: string;
      occurrence_count: number;
      avg_retrieval_confidence: number;
      status: string;
    }[];
  };
  priority_tickets: RadarQueueItem[];
}

export interface TeamItem {
  id: string;
  name: string;
  manager_id?: string | null;
  created_at: string;
}

export interface RadarQueueItem {
  evaluation_id: string | null;
  ticket_id: string;
  conversation_id: string;
  customer_id: string;
  customer_name: string;
  agent_id: string | null;
  agent_name: string;
  team_id: string | null;
  team_name: string;
  date: string;
  overall_score: number | null;
  compliance_flags: string[];
  auto_flags: string[];
  compliance_status: string;
  sentiment: string;
  resolution_status: string;
  evaluation_status: string;
  human_review_status: string;
  risk_level: string;
  is_bottom_decile: boolean;
  priority_rank: number | null;
  priority_score: number;
  evaluation_version: number;
}

export interface RadarQueueResponse {
  items: RadarQueueItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  bottom_decile_cutoff_score: number | null;
  bottom_decile_count: number;
}

export interface CopilotCitation {
  chunk_id: string;
  document_id: string;
  doc_title: string;
  category: string;
  version: number;
  section_title?: string | null;
  clause_id?: string | null;
  page_number?: number | null;
  snippet: string;
  rerank_score: number;
  vector_score: number;
  bm25_score: number;
}

export interface CopilotSuggestion {
  id: string;
  title: string;
  reply_text: string;
  tone: string;
  source_doc_title: string;
  source_reference: string;
}

export interface CopilotPayload {
  intent: string;
  intent_confidence: number;
  sentiment: string;
  sentiment_score: number;
  escalation_risk: number;
  pii_redacted: boolean;
  redacted_entities: string[];
  rag_supported: boolean;
  answer_suppressed: boolean;
  suppression_reason?: string | null;
  retrieval_confidence: number;
  confidence_threshold: number;
  embedding_provider: string;
  suggestion_provider: string;
  knowledge_gap_logged: boolean;
  knowledge_gap_id?: string | null;
  conflict_detected: boolean;
  conflicts: { document_a_title: string; document_b_title: string; reason: string }[];
  citations: CopilotCitation[];
  suggestions: CopilotSuggestion[];
  ai_skipped?: boolean;
  ai_skipped_reason?: string | null;
  auto_generated?: boolean;
  provider?: string;
  model?: string | null;
  trigger_message_id?: string;
  delay_seconds?: number;
  match_tier?: string;
  best_preloaded_score?: number;
  fallback_reason?: string | null;
  preloaded_matches?: {
    id: string;
    question: string;
    answer: string;
    category: string;
    source: string;
    rerank_score: number;
  }[];
}

export interface MessageItem {
  id: string;
  conversation_id: string;
  sender: string;
  text_redacted: string;
  intent?: string | null;
  sentiment?: string | null;
  sentiment_score?: number | null;
  copilot_payload?: CopilotPayload | null;
  timestamp: string;
}

export interface SentimentTrajectoryPoint {
  turn: number;
  sender: string;
  sentiment: string;
  score: number;
  intent: string;
  timestamp: string;
}

export interface ComplianceChecklistItem {
  id: string;
  label: string;
  category: string;
  required: boolean;
  completed: boolean;
  auto_detected: boolean;
  status?: "PENDING" | "PASSED" | "FAILED";
  evidence_excerpt?: string | null;
  evaluated_at?: string | null;
}

export interface SpeechAnalytics {
  agent_talk_ms: number;
  customer_talk_ms: number;
  talk_to_listen_ratio: number;
  dead_air_count: number;
  dead_air_total_ms: number;
  latest_language?: string | null;
  detected_languages: string[];
}

export interface CRMPrefill {
  issue_summary: string;
  detected_intent: string;
  disposition: string;
  detected_language: string;
  compliance_passed_count: number;
  compliance_total_count: number;
  talk_to_listen_ratio?: number | null;
  dead_air_count: number;
  recommended_followup: string;
}

export interface AgentActionItem {
  id: string;
  action_type: string;
  payload_json: Record<string, unknown>;
  created_at: string;
}

export interface ConversationItem {
  id: string;
  customer_id: string;
  customer_name: string;
  customer_tier: string;
  agent_id?: string | null;
  agent_name?: string | null;
  channel: string;
  status: string;
  detected_intent?: string | null;
  overall_sentiment?: string | null;
  escalation_risk?: number;
  duration_seconds?: number | null;
  started_at: string;
  ended_at?: string | null;
  messages?: MessageItem[];
}

export interface CopilotSnapshot {
  conversation: ConversationItem;
  qa_evaluation?: {
    id: string;
    evaluation_version: number;
    evaluation_status: string;
    overall_score?: number | null;
    risk_level: string;
    human_review_status: string;
  } | null;
  messages: MessageItem[];
  copilot: {
    detected_intent?: string | null;
    overall_sentiment?: string | null;
    escalation_risk: number;
    issue_summary: string;
    sentiment_trajectory: SentimentTrajectoryPoint[];
    compliance_checklist: ComplianceChecklistItem[];
    latest_copilot?: CopilotPayload | null;
    speech_analytics?: SpeechAnalytics | null;
    crm_prefill?: CRMPrefill | null;
    auto_reply_enabled?: boolean;
  };
  actions: AgentActionItem[];
}

export interface KnowledgeDocumentItem {
  id: string;
  doc_title: string;
  category: string;
  file_type: string;
  source_filename?: string | null;
  checksum?: string | null;
  file_size_bytes: number;
  chunk_count: number;
  status: string;
  version: number;
  is_active: boolean;
  uploaded_by?: string | null;
  created_at: string;
  updated_at: string;
}

export interface KBChunkItem {
  id: string;
  chunk_index: number;
  content: string;
  token_count: number;
  section_title?: string | null;
  parent_heading?: string | null;
  clause_id?: string | null;
  page_number?: number | null;
}

export interface KnowledgeDocumentDetail extends KnowledgeDocumentItem {
  chunks: KBChunkItem[];
}

export interface KnowledgeUploadResponse {
  document: KnowledgeDocumentItem;
  embedding_provider: string;
}

export interface KnowledgeReindexResponse {
  documents_reindexed: number;
  chunks_indexed: number;
  embedding_provider: string;
}

export interface RAGCitation {
  chunk_id: string;
  document_id: string;
  doc_title: string;
  category: string;
  file_type: string;
  version: number;
  section_title?: string | null;
  parent_heading?: string | null;
  clause_id?: string | null;
  page_number?: number | null;
  snippet: string;
  vector_score: number;
  bm25_score: number;
  hybrid_score: number;
  rerank_score: number;
}

export interface RAGConflict {
  document_a_id: string;
  document_a_title: string;
  document_b_id: string;
  document_b_title: string;
  reason: string;
}

export interface PreloadedQAItem {
  id: string;
  question: string;
  answer: string;
  category: string;
  keywords: string[];
  source: string;
  is_approved: boolean;
  is_active: boolean;
  usage_count: number;
  created_by?: string | null;
  created_at: string;
  updated_at: string;
}

export interface PreloadedQAMatch {
  id: string;
  question: string;
  answer: string;
  category: string;
  source: string;
  vector_score: number;
  bm25_score: number;
  rerank_score: number;
}

export interface RAGQueryResponse {
  query: string;
  supported: boolean;
  answer_suppressed: boolean;
  confidence: number;
  confidence_threshold: number;
  answer?: string | null;
  suppression_reason?: string | null;
  embedding_provider: string;
  knowledge_gap_logged: boolean;
  knowledge_gap_id?: string | null;
  conflict_detected: boolean;
  conflicts: RAGConflict[];
  citations: RAGCitation[];
  match_tier?: string;
  answer_source?: string | null;
  best_preloaded_score?: number;
  preloaded_matches?: PreloadedQAMatch[];
}

export interface KnowledgeGapItem {
  id: string;
  topic: string;
  sample_query: string;
  occurrence_count: number;
  avg_retrieval_confidence: number;
  status: string;
  conversation_id?: string | null;
  resolved_document_id?: string | null;
  created_at: string;
  updated_at: string;
}

export interface QAEvaluationItem {
  id: string;
  ticket_id: string;
  conversation_id: string;
  evaluation_version: number;
  agent_name: string;
  overall_score: number | null;
  sub_scores: Record<string, number>;
  flags: string[];
  compliance_status: string;
  sentiment: string;
  evaluation_status: string;
  human_review_status: string;
  risk_level: string;
  provider_mode: string;
  retry_count: number;
  summary?: string | null;
  evaluated_at?: string | null;
  created_at: string;
}

export interface QAFlagItem {
  id: string;
  flag_code: string;
  title: string;
  severity: string;
  source_module: string;
  description: string;
  created_at: string;
}

export interface QAEvidenceReferenceItem {
  id: string;
  message_id?: string | null;
  source_type: string;
  reference_label: string;
  excerpt: string;
  observation?: string | null;
}

export interface QAComplianceCheckItem {
  id: string;
  rule_id?: string | null;
  rule_code: string;
  rule_name: string;
  category: string;
  passed: boolean;
  severity: string;
  deterministic: boolean;
  evidence_excerpt?: string | null;
  details: string;
}

export interface QAJobLogItem {
  id: string;
  conversation_id: string;
  evaluation_id?: string | null;
  task_id?: string | null;
  status: string;
  attempt: number;
  max_retries: number;
  queue_backend: string;
  error_message?: string | null;
  created_at: string;
  updated_at: string;
}

export interface QAEvaluationDetail extends QAEvaluationItem {
  summary_bullets: string[];
  score_justification?: string | null;
  positive_behaviors: string[];
  negative_behaviors: string[];
  missed_opportunities: string[];
  error_message?: string | null;
  human_reviewer_id?: string | null;
  human_review_notes?: string | null;
  human_override_score?: number | null;
  human_override_reason?: string | null;
  original_ai_score?: number | null;
  reviewed_at?: string | null;
  auto_flags: string[];
  resolution_status: string;
  transcript: MessageItem[];
  retrieved_policies: CopilotCitation[];
  suggestions_history: (CopilotSuggestion & { turn_timestamp?: string })[];
  agent_actions: AgentActionItem[];
  qa_flags: QAFlagItem[];
  evidence_references: QAEvidenceReferenceItem[];
  compliance_checks: QAComplianceCheckItem[];
  job_logs: QAJobLogItem[];
}

export interface ComplianceRuleItem {
  id: string;
  name: string;
  description: string;
  category: string;
  applies_to_intent?: string | null;
  severity: string;
  weight: number;
  detection_keywords: string[];
  is_active: boolean;
  created_at: string;
}

export interface AgentPerformanceItem {
  agent_id: string;
  agent_name: string;
  email: string;
  role: string;
  team_name?: string | null;
  qa_score: number | null;
  compliance_rate: number | null;
  resolution_rate: number | null;
  conversation_count: number;
  trend: number[];
}

export type VoiceLifecycleState =
  | "idle"
  | "streaming"
  | "paused"
  | "stopped"
  | "reconnecting"
  | "interrupted";

export interface VoiceTranscriptEvent {
  text: string;
  is_final: boolean;
  speaker_id: number;
  speaker_role: "customer" | "agent";
  speaker_label: string;
  confidence: number;
  start_ms: number;
  end_ms: number;
  timestamp: string;
  provider: string;
  sequence: number;
  detected_language?: string | null;
}

export interface PagedConversationsResponse {
  items: ConversationItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface WorkspaceSettingsResponse {
  config: {
    llm_provider: string;
    stt_provider: string;
    notify_escalations: boolean;
    notify_qa_flags: boolean;
    mfa_enforced: boolean;
    rag_confidence_threshold: number;
    rate_limit_rpm: number;
  };
  environment?: string;
  secrets_status: {
    secret_key_configured: boolean;
    openai_configured: boolean;
    gemini_configured: boolean;
    deepgram_configured: boolean;
    gnani_configured?: boolean;
    allow_role_self_assign: boolean;
  };
}

export interface OpsMetricsResponse {
  total_requests: number;
  total_5xx: number;
  total_429: number;
  global_avg_latency_ms: number;
  global_p95_latency_ms: number;
  rate_limiter_enabled: boolean;
  rate_limiter_backend: string;
  redis: { connected: boolean; detail: string };
  websocket: { active_rooms: number; active_connections: number };
  endpoints: {
    route: string;
    requests: number;
    errors: number;
    avg_latency_ms: number;
    p50_latency_ms: number;
    p95_latency_ms: number;
  }[];
  recent_errors: {
    request_id: string;
    method: string;
    path: string;
    error_type: string;
    detail: string;
  }[];
}

export interface OpsJobsResponse {
  redis: { connected: boolean; detail: string };
  counts: {
    queued: number;
    processing: number;
    completed: number;
    failed: number;
    retrying: number;
  };
  total_jobs: number;
  jobs: QAJobLogItem[];
}

export interface AuditLogItem {
  id: string;
  actor_id?: string | null;
  actor_email?: string | null;
  actor_role?: string | null;
  action: string;
  resource_type: string;
  resource_id?: string | null;
  status: string;
  ip_address?: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface AuditLogsResponse {
  total: number;
  limit: number;
  offset: number;
  items: AuditLogItem[];
}

export interface DatabaseBackupItem {
  filename: string;
  dialect: string;
  size_bytes: number;
  sha256: string;
  created_at: string;
  status: string;
}
