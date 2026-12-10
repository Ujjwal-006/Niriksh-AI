import { API_BASE_URL } from "@/lib/config";
import type {
  AgentPerformanceItem,
  AuditLogsResponse,
  ComplianceRuleItem,
  ConversationItem,
  CopilotSnapshot,
  DashboardOverview,
  DatabaseBackupItem,
  HealthResponse,
  KnowledgeDocumentDetail,
  KnowledgeDocumentItem,
  KnowledgeGapItem,
  KnowledgeReindexResponse,
  KnowledgeUploadResponse,
  OpsJobsResponse,
  OpsMetricsResponse,
  PagedConversationsResponse,
  PreloadedQAItem,
  QAEvaluationDetail,
  QAEvaluationItem,
  QAJobLogItem,
  RAGQueryResponse,
  RadarQueueResponse,
  TeamItem,
  TokenResponse,
  User,
  UserRole,
  WorkspaceSettingsResponse,
} from "@/types";

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
    this.detail = detail;
  }
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  token?: string | null
): Promise<T> {
  const headers = new Headers(options.headers);
  const isFormData = typeof FormData !== "undefined" && options.body instanceof FormData;
  if (!headers.has("Content-Type") && options.body && !isFormData) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...options,
      headers,
      cache: "no-store",
    });
  } catch (err) {
    throw new ApiError(
      0,
      err instanceof Error
        ? `Unable to reach backend API (${err.message})`
        : "Unable to reach backend API"
    );
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const contentType = response.headers.get("content-type") || "";
  const isJson = contentType.includes("application/json");
  const payload = isJson ? await response.json() : await response.text();

  if (!response.ok) {
    const detail =
      isJson && payload && typeof payload.detail === "string"
        ? payload.detail
        : `Request failed with status ${response.status}`;
    throw new ApiError(response.status, detail);
  }

  return payload as T;
}

export const api = {
  getHealth: () => request<HealthResponse>("/health"),

  register: (data: {
    name: string;
    email: string;
    password: string;
    role: UserRole;
  }) =>
    request<User>("/auth/register", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  login: (data: { email: string; password: string }) =>
    request<TokenResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  getMe: (token: string) => request<User>("/auth/me", {}, token),

  listUsers: (token: string) => request<User[]>("/auth/users", {}, token),

  listTeams: (token: string) => request<TeamItem[]>("/teams", {}, token),

  getDashboardOverview: (token: string) =>
    request<DashboardOverview>("/dashboard/overview", {}, token),

  getAnalyticsRadar: (token: string) =>
    request<DashboardOverview>("/analytics/radar", {}, token),

  listConversations: (token: string, query?: string) =>
    request<ConversationItem[]>(
      `/conversations${query ? `?q=${encodeURIComponent(query)}` : ""}`,
      {},
      token
    ),

  getConversationDetail: (token: string, id: string) =>
    request<ConversationItem>(`/conversations/${id}`, {}, token),

  createConversation: (
    token: string,
    data: {
      customer_id: string;
      customer_name: string;
      customer_tier?: string;
      channel?: string;
    }
  ) =>
    request<ConversationItem>(
      "/conversations",
      { method: "POST", body: JSON.stringify(data) },
      token
    ),

  getCopilotSnapshot: (token: string, id: string) =>
    request<CopilotSnapshot>(`/conversations/${id}/copilot`, {}, token),

  sendConversationMessage: (
    token: string,
    id: string,
    payload: {
      sender: "customer" | "agent";
      content: string;
      action_type?: string;
      suggestion_id?: string;
      confidence_threshold?: number;
    }
  ) =>
    request<CopilotSnapshot>(
      `/conversations/${id}/messages`,
      { method: "POST", body: JSON.stringify(payload) },
      token
    ),

  pauseConversation: (token: string, id: string) =>
    request<CopilotSnapshot>(`/conversations/${id}/pause`, { method: "POST" }, token),

  resumeConversation: (token: string, id: string) =>
    request<CopilotSnapshot>(`/conversations/${id}/resume`, { method: "POST" }, token),

  closeConversation: (token: string, id: string) =>
    request<CopilotSnapshot>(`/conversations/${id}/close`, { method: "POST" }, token),

  logConversationAction: (
    token: string,
    id: string,
    payload: { action_type: string; payload?: Record<string, unknown> }
  ) =>
    request<CopilotSnapshot>(
      `/conversations/${id}/actions`,
      { method: "POST", body: JSON.stringify(payload) },
      token
    ),

  listKnowledgeDocuments: (token: string, query?: string) =>
    request<KnowledgeDocumentItem[]>(
      `/knowledge/documents${query ? `?q=${encodeURIComponent(query)}` : ""}`,
      {},
      token
    ),

  getKnowledgeDocumentDetail: (token: string, id: string) =>
    request<KnowledgeDocumentDetail>(`/knowledge/documents/${id}`, {}, token),

  uploadKnowledgeFile: (
    token: string,
    params: {
      file: File;
      doc_title?: string;
      category?: string;
      replace_document_id?: string;
    }
  ) => {
    const form = new FormData();
    form.append("file", params.file);
    if (params.doc_title) form.append("doc_title", params.doc_title);
    if (params.category) form.append("category", params.category);
    if (params.replace_document_id) {
      form.append("replace_document_id", params.replace_document_id);
    }
    return request<KnowledgeUploadResponse>(
      "/knowledge/upload",
      { method: "POST", body: form },
      token
    );
  },

  createKnowledgeDocument: (
    token: string,
    data: {
      doc_title: string;
      category: string;
      file_type: string;
      raw_content: string;
    }
  ) =>
    request<KnowledgeDocumentItem>(
      "/knowledge/documents",
      { method: "POST", body: JSON.stringify(data) },
      token
    ),

  reindexKnowledgeBase: (token: string, documentId?: string) =>
    request<KnowledgeReindexResponse>(
      "/knowledge/reindex",
      {
        method: "POST",
        body: JSON.stringify(documentId ? { document_id: documentId } : {}),
      },
      token
    ),

  deleteKnowledgeDocument: (token: string, id: string) =>
    request<void>(`/knowledge/documents/${id}`, { method: "DELETE" }, token),

  queryRag: (
    token: string,
    payload: {
      query: string;
      top_k?: number;
      confidence_threshold?: number;
      log_gaps?: boolean;
      allow_unique_gemini?: boolean;
    }
  ) =>
    request<RAGQueryResponse>(
      "/rag/query",
      { method: "POST", body: JSON.stringify(payload) },
      token
    ),

  listPreloadedQA: (
    token: string,
    params?: { q?: string; source?: string; is_approved?: boolean }
  ) => {
    const qs = new URLSearchParams();
    if (params?.q) qs.set("q", params.q);
    if (params?.source) qs.set("source", params.source);
    if (params?.is_approved !== undefined) qs.set("is_approved", String(params.is_approved));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<PreloadedQAItem[]>(`/knowledge/qa${suffix}`, {}, token);
  },

  createPreloadedQA: (
    token: string,
    data: {
      question: string;
      answer: string;
      category?: string;
      keywords?: string[];
      is_approved?: boolean;
    }
  ) =>
    request<PreloadedQAItem>(
      "/knowledge/qa",
      { method: "POST", body: JSON.stringify(data) },
      token
    ),

  updatePreloadedQA: (
    token: string,
    qaId: string,
    data: {
      question?: string;
      answer?: string;
      category?: string;
      keywords?: string[];
      is_approved?: boolean;
      is_active?: boolean;
    }
  ) =>
    request<PreloadedQAItem>(
      `/knowledge/qa/${qaId}`,
      { method: "PATCH", body: JSON.stringify(data) },
      token
    ),

  deletePreloadedQA: (token: string, qaId: string) =>
    request<void>(`/knowledge/qa/${qaId}`, { method: "DELETE" }, token),

  seedDefaultPreloadedQA: (token: string) =>
    request<{ seeded: number }>("/knowledge/qa/seed-defaults", { method: "POST" }, token),

  listKnowledgeGaps: (token: string) =>
    request<KnowledgeGapItem[]>("/knowledge/gaps", {}, token),

  updateKnowledgeGap: (
    token: string,
    gapId: string,
    status: "open" | "drafted" | "resolved" | "dismissed"
  ) =>
    request<KnowledgeGapItem>(
      `/knowledge/gaps/${gapId}`,
      { method: "PATCH", body: JSON.stringify({ status }) },
      token
    ),

  listQAEvaluations: (token: string, includeAllVersions = false) =>
    request<QAEvaluationItem[]>(
      `/qa/evaluations?include_all_versions=${includeAllVersions}`,
      {},
      token
    ),

  getQAEvaluationDetail: (token: string, id: string) =>
    request<QAEvaluationDetail>(`/qa/evaluations/${id}`, {}, token),

  triggerQAEvaluation: (
    token: string,
    conversationId: string,
    forceNewVersion = false
  ) =>
    request<{
      evaluation: QAEvaluationDetail;
      job_log: QAJobLogItem;
      deduplicated: boolean;
    }>(
      `/qa/evaluations/trigger/${conversationId}`,
      {
        method: "POST",
        body: JSON.stringify({ force_new_version: forceNewVersion }),
      },
      token
    ),

  retryQAEvaluation: (token: string, id: string) =>
    request<QAEvaluationDetail>(
      `/qa/evaluations/${id}/retry`,
      { method: "POST" },
      token
    ),

  reviewQAEvaluation: (
    token: string,
    id: string,
    payload: {
      human_review_status: "pending_review" | "reviewed" | "approved" | "disputed";
      human_review_notes?: string;
      override_overall_score?: number;
      override_reason?: string;
    }
  ) =>
    request<QAEvaluationDetail>(
      `/qa/evaluations/${id}/review`,
      { method: "PATCH", body: JSON.stringify(payload) },
      token
    ),

  getQARadarQueue: (
    token: string,
    params: Record<string, string | number | boolean | undefined | null>
  ) => {
    const sp = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "" && v !== "all") {
        sp.set(k, String(v));
      }
    });
    const qs = sp.toString();
    return request<RadarQueueResponse>(`/qa/radar${qs ? `?${qs}` : ""}`, {}, token);
  },

  downloadQAReport: async (
    token: string,
    format: "csv" | "json",
    params: Record<string, string | number | boolean | undefined | null> = {}
  ) => {
    const sp = new URLSearchParams({ format });
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "" && v !== "all") {
        sp.set(k, String(v));
      }
    });
    const res = await fetch(`${API_BASE_URL}/qa/export?${sp.toString()}`, {
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    });
    if (!res.ok) {
      throw new ApiError(res.status, `Export failed with status ${res.status}`);
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `pulsedesk_qa_radar_report.${format}`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },

  listQAJobLogs: (token: string) =>
    request<QAJobLogItem[]>("/qa/jobs", {}, token),

  listComplianceRules: (token: string) =>
    request<ComplianceRuleItem[]>("/qa/rules", {}, token),

  createComplianceRule: (
    token: string,
    payload: {
      name: string;
      description: string;
      category: string;
      applies_to_intent?: string;
      severity: "low" | "medium" | "high" | "critical";
      detection_keywords: string[];
    }
  ) =>
    request<ComplianceRuleItem>(
      "/qa/rules",
      { method: "POST", body: JSON.stringify(payload) },
      token
    ),

  deleteComplianceRule: (token: string, ruleId: string) =>
    request<void>(`/qa/rules/${ruleId}`, { method: "DELETE" }, token),

  getAgentPerformance: (token: string) =>
    request<AgentPerformanceItem[]>("/agents/performance", {}, token),

  seedDevelopmentData: (token: string) =>
    request<{ seeded: boolean; message: string }>(
      "/dev/seed",
      { method: "POST" },
      token
    ),

  listConversationsPaged: (
    token: string,
    params: {
      page?: number;
      page_size?: number;
      status?: string;
      channel?: string;
      q?: string;
    } = {}
  ) => {
    const sp = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "" && v !== "all") {
        sp.set(k, String(v));
      }
    });
    const qs = sp.toString();
    return request<PagedConversationsResponse>(
      `/conversations/paged${qs ? `?${qs}` : ""}`,
      {},
      token
    );
  },

  getSettings: (token: string) =>
    request<WorkspaceSettingsResponse>("/settings", {}, token),

  updateSettings: (
    token: string,
    payload: Partial<WorkspaceSettingsResponse["config"]>
  ) =>
    request<WorkspaceSettingsResponse>(
      "/settings",
      { method: "PUT", body: JSON.stringify(payload) },
      token
    ),

  getOpsMetrics: (token: string) =>
    request<OpsMetricsResponse>("/ops/metrics", {}, token),

  getOpsJobs: (token: string, limit = 30) =>
    request<OpsJobsResponse>(`/ops/jobs?limit=${limit}`, {}, token),

  getAuditLogs: (token: string, limit = 50, offset = 0) =>
    request<AuditLogsResponse>(
      `/ops/audit-logs?limit=${limit}&offset=${offset}`,
      {},
      token
    ),

  listBackups: (token: string) =>
    request<{ backup_dir: string; backups: DatabaseBackupItem[] }>(
      "/ops/backups",
      {},
      token
    ),

  createBackup: (token: string) =>
    request<DatabaseBackupItem>("/ops/backups", { method: "POST" }, token),

  synthesizeVoice: (
    token: string,
    payload: {
      text: string;
      conversation_id?: string;
      language?: string;
      voice?: string;
      speed?: number;
    }
  ) =>
    request<{
      audio_b64?: string | null;
      content_type: string;
      provider_mode: string;
      voice: string;
      language: string;
      fallback_browser_speech: boolean;
      detail?: string | null;
    }>("/voice/synthesize", { method: "POST", body: JSON.stringify(payload) }, token),
};
