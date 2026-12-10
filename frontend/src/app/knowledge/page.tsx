"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  BookOpen,
  Bot,
  Check,
  FileText,
  Layers,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  Trash2,
  Upload,
} from "lucide-react";
import { useAuth } from "@/contexts/AuthContext";
import { api, ApiError } from "@/lib/api";
import type {
  KnowledgeDocumentDetail,
  KnowledgeDocumentItem,
  KnowledgeGapItem,
  PreloadedQAItem,
  RAGQueryResponse,
} from "@/types";
import { AppShell } from "@/components/layout/AppShell";
import {
  Alert,
  Badge,
  Button,
  CardBody,
  CardHeader,
  Drawer,
  EmptyState,
  IconButton,
  LoadingState,
  Modal,
  RoundedCard,
  SearchInput,
  Select,
  StatusIndicator,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeaderCell,
  TableRow,
  TextInput,
  useToast,
} from "@/components/ui";

export default function KnowledgeBasePage() {
  const { token, hasRole } = useAuth();
  const { pushToast } = useToast();

  const [docs, setDocs] = useState<KnowledgeDocumentItem[]>([]);
  const [gaps, setGaps] = useState<KnowledgeGapItem[]>([]);
  const [preloadedQAs, setPreloadedQAs] = useState<PreloadedQAItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [activeTab, setActiveTab] = useState<"documents" | "qa" | "rag" | "gaps">("documents");
  const [qaFilter, setQaFilter] = useState<"all" | "approved" | "pending">("all");

  // Add Pre-Stored Q&A Modal
  const [qaOpen, setQaOpen] = useState(false);
  const [qaQuestion, setQaQuestion] = useState("");
  const [qaAnswer, setQaAnswer] = useState("");
  const [qaCategory, setQaCategory] = useState("billing");
  const [qaKeywords, setQaKeywords] = useState("");
  const [qaSaving, setQaSaving] = useState(false);

  // Upload modal state
  const [uploadOpen, setUploadOpen] = useState(false);
  const [uploadMode, setUploadMode] = useState<"file" | "text">("file");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [docTitle, setDocTitle] = useState("");
  const [category, setCategory] = useState("billing");
  const [replaceDocId, setReplaceDocId] = useState("");
  const [fileType, setFileType] = useState("markdown");
  const [rawContent, setRawContent] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [reindexing, setReindexing] = useState(false);

  // Document detail / chunks drawer
  const [detailOpen, setDetailOpen] = useState(false);
  const [docDetail, setDocDetail] = useState<KnowledgeDocumentDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  // RAG Query Tester state
  const [ragQueryText, setRagQueryText] = useState("");
  const [ragThreshold, setRagThreshold] = useState(0.36);
  const [ragLoading, setRagLoading] = useState(false);
  const [ragResult, setRagResult] = useState<RAGQueryResponse | null>(null);

  const loadData = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    try {
      const [docList, gapList, qaList] = await Promise.all([
        api.listKnowledgeDocuments(token),
        api.listKnowledgeGaps(token),
        api.listPreloadedQA(token),
      ]);
      setDocs(docList);
      setGaps(gapList);
      setPreloadedQAs(qaList);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load knowledge base");
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const filteredDocs = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return docs;
    return docs.filter(
      (d) =>
        d.doc_title.toLowerCase().includes(q) ||
        d.category.toLowerCase().includes(q) ||
        d.file_type.toLowerCase().includes(q)
    );
  }, [docs, search]);

  const handleOpenDetail = async (docId: string) => {
    if (!token) return;
    setDetailOpen(true);
    setDetailLoading(true);
    try {
      const detail = await api.getKnowledgeDocumentDetail(token, docId);
      setDocDetail(detail);
    } catch (err) {
      pushToast({
        title: "Failed to load chunks",
        description: err instanceof ApiError ? err.detail : "Unable to load document",
        tone: "danger",
      });
    } finally {
      setDetailLoading(false);
    }
  };

  const handleUploadSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token) return;
    setSubmitting(true);
    try {
      if (uploadMode === "file") {
        if (!selectedFile) {
          pushToast({ title: "Select a file", description: "Choose a PDF, Markdown, or FAQ CSV file.", tone: "danger" });
          setSubmitting(false);
          return;
        }
        const res = await api.uploadKnowledgeFile(token, {
          file: selectedFile,
          doc_title: docTitle.trim() || undefined,
          category,
          replace_document_id: replaceDocId || undefined,
        });
        pushToast({
          title: `Indexed v${res.document.version}`,
          description: `${res.document.chunk_count} chunks stored (${res.embedding_provider}).`,
        });
      } else {
        const created = await api.createKnowledgeDocument(token, {
          doc_title: docTitle,
          category,
          file_type: fileType,
          raw_content: rawContent,
        });
        pushToast({
          title: `Indexed v${created.version}`,
          description: `${created.chunk_count} chunks extracted and embedded.`,
        });
      }
      setUploadOpen(false);
      setSelectedFile(null);
      setDocTitle("");
      setRawContent("");
      setReplaceDocId("");
      await loadData();
    } catch (err) {
      pushToast({
        title: "Upload failed",
        description: err instanceof ApiError ? err.detail : "Could not ingest document",
        tone: "danger",
      });
    } finally {
      setSubmitting(false);
    }
  };

  const handleReindex = async (documentId?: string) => {
    if (!token) return;
    setReindexing(true);
    try {
      const res = await api.reindexKnowledgeBase(token, documentId);
      pushToast({
        title: "Re-indexing complete",
        description: `${res.documents_reindexed} document(s), ${res.chunks_indexed} chunks (${res.embedding_provider}).`,
      });
      await loadData();
    } catch (err) {
      pushToast({
        title: "Re-indexing failed",
        description: err instanceof ApiError ? err.detail : "Could not reindex",
        tone: "danger",
      });
    } finally {
      setReindexing(false);
    }
  };

  const handleDelete = async (doc: KnowledgeDocumentItem) => {
    if (!token) return;
    try {
      await api.deleteKnowledgeDocument(token, doc.id);
      pushToast({ title: "Document deleted", description: doc.doc_title });
      await loadData();
    } catch (err) {
      pushToast({
        title: "Delete failed",
        description: err instanceof ApiError ? err.detail : "Could not delete document",
        tone: "danger",
      });
    }
  };

  const filteredQAs = useMemo(() => {
    const q = search.trim().toLowerCase();
    return preloadedQAs.filter((item) => {
      if (qaFilter === "approved" && !item.is_approved) return false;
      if (qaFilter === "pending" && item.is_approved) return false;
      if (!q) return true;
      return (
        item.question.toLowerCase().includes(q) ||
        item.answer.toLowerCase().includes(q) ||
        item.category.toLowerCase().includes(q) ||
        item.keywords.some((k) => k.toLowerCase().includes(q))
      );
    });
  }, [preloadedQAs, qaFilter, search]);

  const handleCreateQA = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !qaQuestion.trim() || !qaAnswer.trim()) return;
    setQaSaving(true);
    try {
      const keywords = qaKeywords
        .split(",")
        .map((k) => k.trim())
        .filter(Boolean);
      await api.createPreloadedQA(token, {
        question: qaQuestion.trim(),
        answer: qaAnswer.trim(),
        category: qaCategory,
        keywords,
        is_approved: true,
      });
      setQaOpen(false);
      setQaQuestion("");
      setQaAnswer("");
      setQaKeywords("");
      pushToast({ title: "Pre-stored Q&A saved", description: "Indexed for Hybrid RAG & 10s auto-reply." });
      await loadData();
    } catch (err) {
      pushToast({
        title: "Failed to save Q&A",
        description: err instanceof ApiError ? err.detail : "Error",
        tone: "danger",
      });
    } finally {
      setQaSaving(false);
    }
  };

  const handleApproveQA = async (item: PreloadedQAItem) => {
    if (!token) return;
    try {
      await api.updatePreloadedQA(token, item.id, { is_approved: true });
      pushToast({ title: "Q&A approved", description: "Now active in Hybrid RAG pre-stored answers." });
      await loadData();
    } catch (err) {
      pushToast({
        title: "Approval failed",
        description: err instanceof ApiError ? err.detail : "Error",
        tone: "danger",
      });
    }
  };

  const handleDeleteQA = async (item: PreloadedQAItem) => {
    if (!token) return;
    try {
      await api.deletePreloadedQA(token, item.id);
      pushToast({ title: "Pre-stored Q&A deleted" });
      await loadData();
    } catch (err) {
      pushToast({
        title: "Delete failed",
        description: err instanceof ApiError ? err.detail : "Error",
        tone: "danger",
      });
    }
  };

  const handleSeedDefaultQAs = async () => {
    if (!token) return;
    try {
      const res = await api.seedDefaultPreloadedQA(token);
      pushToast({
        title: res.seeded > 0 ? `Loaded ${res.seeded} starter Q&A pairs` : "Starter Q&A already loaded",
      });
      await loadData();
    } catch (err) {
      pushToast({
        title: "Seed failed",
        description: err instanceof ApiError ? err.detail : "Error",
        tone: "danger",
      });
    }
  };

  const handleRagQuery = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !ragQueryText.trim()) return;
    setRagLoading(true);
    try {
      const res = await api.queryRag(token, {
        query: ragQueryText.trim(),
        top_k: 5,
        confidence_threshold: ragThreshold,
        log_gaps: true,
        allow_unique_gemini: true,
      });
      setRagResult(res);
      await loadData();
    } catch (err) {
      pushToast({
        title: "RAG query failed",
        description: err instanceof ApiError ? err.detail : "Query execution failed",
        tone: "danger",
      });
    } finally {
      setRagLoading(false);
    }
  };

  const canEdit = hasRole("manager", "admin");

  return (
    <AppShell
      title="Knowledge Base & Hybrid RAG"
      breadcrumbs={["Knowledge Base"]}
      searchValue={search}
      onSearchChange={setSearch}
    >
      <div className="space-y-4">
        {error && <Alert tone="error">{error}</Alert>}

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="inline-flex rounded-[14px] border border-[var(--pd-border)] bg-[var(--pd-card-bg)] p-1">
            {[
              { id: "documents", label: `Documents (${docs.length})` },
              { id: "qa", label: `Pre-Stored Q&A (${preloadedQAs.length})` },
              { id: "rag", label: "Hybrid RAG Search" },
              { id: "gaps", label: `Knowledge Gaps (${gaps.length})` },
            ].map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveTab(tab.id as "documents" | "qa" | "rag" | "gaps")}
                className={`rounded-[10px] px-4 py-1.5 text-xs font-medium transition-colors ${
                  activeTab === tab.id
                    ? "bg-[var(--pd-primary)] text-white"
                    : "text-[var(--pd-text-secondary)] hover:text-[var(--pd-text-primary)]"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          {canEdit && (
            <div className="flex flex-wrap items-center gap-2">
              <Button
                size="sm"
                variant="secondary"
                isLoading={reindexing}
                onClick={() => void handleReindex()}
              >
                <RefreshCw className="h-3.5 w-3.5" />
                Reindex All
              </Button>
              <Button size="sm" variant="secondary" onClick={() => setQaOpen(true)}>
                <Plus className="h-3.5 w-3.5" />
                Add Pre-Stored Q&amp;A
              </Button>
              <Button size="sm" variant="primary" onClick={() => setUploadOpen(true)}>
                <Plus className="h-3.5 w-3.5" />
                Upload Policy
              </Button>
            </div>
          )}
        </div>

        {activeTab === "documents" && (
          <RoundedCard>
            <CardHeader
              title="Indexed Knowledge Documents"
              description="Supports PDF, Markdown, and FAQ CSV ingestion with semantic sectioning, versioning, and vector+BM25 indexing"
              action={<BookOpen className="h-4 w-4 text-[var(--pd-neutral)]" />}
            />
            <CardBody className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="w-full max-w-sm">
                  <SearchInput
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder="Search title, category, or content..."
                  />
                </div>
                {!canEdit && (
                  <Badge tone="neutral">Read-only (Manager/Admin required to modify)</Badge>
                )}
              </div>

              {loading ? (
                <LoadingState label="Loading knowledge base..." />
              ) : filteredDocs.length === 0 ? (
                <EmptyState
                  title="No documents indexed"
                  description="Upload a PDF, Markdown, or FAQ CSV policy document to start retrieving grounded answers."
                  icon={<Upload className="h-5 w-5" />}
                />
              ) : (
                <Table>
                  <TableHead>
                    <TableRow>
                      <TableHeaderCell>Document Title</TableHeaderCell>
                      <TableHeaderCell>Version</TableHeaderCell>
                      <TableHeaderCell>Type</TableHeaderCell>
                      <TableHeaderCell>Chunks</TableHeaderCell>
                      <TableHeaderCell>Status</TableHeaderCell>
                      <TableHeaderCell>Updated</TableHeaderCell>
                      <TableHeaderCell className="text-right">Actions</TableHeaderCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {filteredDocs.map((doc) => (
                      <TableRow key={doc.id} onClick={() => void handleOpenDetail(doc.id)}>
                        <TableCell className="font-medium">
                          <span className="flex items-center gap-2">
                            <FileText className="h-4 w-4 text-[var(--pd-neutral)]" />
                            <span>
                              {doc.doc_title}
                              <span className="block text-[11px] capitalize text-[var(--pd-text-secondary)]">
                                {doc.category}
                              </span>
                            </span>
                          </span>
                        </TableCell>
                        <TableCell>
                          <Badge tone="info">v{doc.version}</Badge>
                        </TableCell>
                        <TableCell>
                          <Badge tone="neutral" className="uppercase">
                            {doc.file_type}
                          </Badge>
                        </TableCell>
                        <TableCell className="tabular-nums text-xs">
                          {doc.chunk_count}
                        </TableCell>
                        <TableCell>
                          <StatusIndicator status={doc.status} />
                        </TableCell>
                        <TableCell className="text-xs text-[var(--pd-text-secondary)]">
                          {new Date(doc.updated_at).toLocaleString()}
                        </TableCell>
                        <TableCell className="text-right">
                          <div
                            className="inline-flex items-center gap-1.5"
                            onClick={(e) => e.stopPropagation()}
                          >
                            {canEdit && (
                              <>
                                <IconButton
                                  label="Reindex document"
                                  onClick={() => void handleReindex(doc.id)}
                                >
                                  <RefreshCw className="h-3.5 w-3.5" />
                                </IconButton>
                                <IconButton
                                  label="Delete document"
                                  onClick={() => void handleDelete(doc)}
                                  className="text-[var(--pd-danger)]"
                                >
                                  <Trash2 className="h-3.5 w-3.5" />
                                </IconButton>
                              </>
                            )}
                          </div>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardBody>
          </RoundedCard>
        )}

        {activeTab === "qa" && (
          <RoundedCard>
            <CardHeader
              title="Pre-Stored Q&A Answers & Gemini Unique Candidates"
              description="Hybrid RAG searches these pairs first; Gemini uses them for grounded answers and saves unique questions here for review."
              action={<Bot className="h-4 w-4 text-[var(--pd-neutral)]" />}
            />
            <CardBody className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="inline-flex rounded-[10px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] p-1">
                  {[
                    { id: "all", label: `All (${preloadedQAs.length})` },
                    {
                      id: "approved",
                      label: `Approved (${preloadedQAs.filter((x) => x.is_approved).length})`,
                    },
                    {
                      id: "pending",
                      label: `Gemini Pending Review (${preloadedQAs.filter((x) => !x.is_approved).length})`,
                    },
                  ].map((f) => (
                    <button
                      key={f.id}
                      type="button"
                      onClick={() => setQaFilter(f.id as "all" | "approved" | "pending")}
                      className={`rounded-[8px] px-3 py-1 text-xs font-medium ${
                        qaFilter === f.id
                          ? "bg-[var(--pd-primary)] text-white"
                          : "text-[var(--pd-text-secondary)]"
                      }`}
                    >
                      {f.label}
                    </button>
                  ))}
                </div>

                {canEdit && preloadedQAs.length === 0 && (
                  <Button size="sm" variant="secondary" onClick={() => void handleSeedDefaultQAs()}>
                    <Sparkles className="h-3.5 w-3.5" />
                    Load Starter Q&amp;A
                  </Button>
                )}
              </div>

              {filteredQAs.length === 0 ? (
                <EmptyState
                  title="No pre-stored Q&A pairs yet"
                  description="Add common customer questions and canonical answers so Gemini and Hybrid RAG respond accurately in 10 seconds."
                />
              ) : (
                <div className="space-y-3">
                  {filteredQAs.map((item) => (
                    <div
                      key={item.id}
                      className="rounded-[14px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] p-4 text-xs"
                    >
                      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Badge tone="info">{item.category}</Badge>
                          <Badge tone={item.is_approved ? "success" : "warning"}>
                            {item.is_approved ? "Approved" : "Pending Review"}
                          </Badge>
                          <Badge tone="neutral">
                            {item.source === "gemini_generated" ? "Gemini Generated" : "Pre-Stored"}
                          </Badge>
                          <span className="text-[11px] text-[var(--pd-text-secondary)]">
                            Used {item.usage_count}x
                          </span>
                        </div>

                        {canEdit && (
                          <div className="flex items-center gap-1.5">
                            {!item.is_approved && (
                              <Button
                                size="sm"
                                variant="primary"
                                onClick={() => void handleApproveQA(item)}
                              >
                                <Check className="h-3.5 w-3.5" />
                                Approve
                              </Button>
                            )}
                            <IconButton
                              label="Delete Q&A"
                              onClick={() => void handleDeleteQA(item)}
                              className="text-[var(--pd-danger)]"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </IconButton>
                          </div>
                        )}
                      </div>

                      <p className="font-semibold text-[var(--pd-text-primary)]">
                        Q: {item.question}
                      </p>
                      <p className="mt-1.5 whitespace-pre-line text-sm text-[var(--pd-text-primary)]">
                        {item.answer}
                      </p>
                      {item.keywords.length > 0 && (
                        <p className="mt-2 text-[11px] text-[var(--pd-text-secondary)]">
                          Keywords: {item.keywords.join(", ")}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </CardBody>
          </RoundedCard>
        )}

        {activeTab === "rag" && (
          <div className="space-y-4">
            <RoundedCard>
              <CardHeader
                title="Hybrid Policy Retrieval & Citation Engine"
                description="Combines Vector similarity, BM25 keyword search, Reciprocal Rank Fusion, reranking, and confidence thresholding"
                action={<Search className="h-4 w-4 text-[var(--pd-neutral)]" />}
              />
              <CardBody>
                <form onSubmit={handleRagQuery} className="space-y-4">
                  <div className="flex flex-col gap-3 sm:flex-row">
                    <div className="flex-1">
                      <TextInput
                        label="Policy or Error Code Query"
                        placeholder="e.g., How many days for duplicate charge refund? or ERR-402"
                        value={ragQueryText}
                        onChange={(e) => setRagQueryText(e.target.value)}
                      />
                    </div>
                    <div className="w-full sm:w-48">
                      <TextInput
                        label="Confidence Threshold"
                        type="number"
                        step="0.05"
                        min="0"
                        max="1"
                        value={String(ragThreshold)}
                        onChange={(e) => setRagThreshold(Number(e.target.value) || 0.36)}
                      />
                    </div>
                  </div>
                  <div className="flex justify-end">
                    <Button type="submit" variant="primary" isLoading={ragLoading}>
                      Run Hybrid Retrieval
                    </Button>
                  </div>
                </form>
              </CardBody>
            </RoundedCard>

            {ragResult && (
              <RoundedCard>
                <CardHeader
                  title={
                    ragResult.match_tier === "preloaded_qa"
                      ? "Pre-Stored Q&A + Gemini Response"
                      : ragResult.match_tier === "unique_question"
                        ? "Gemini Unique-Question Response"
                        : ragResult.supported
                          ? "Grounded Policy Response"
                          : "Hybrid RAG Response"
                  }
                  description={`Tier: ${ragResult.match_tier || "hybrid_kb"} · Source: ${ragResult.answer_source || "hybrid"} · Confidence: ${(ragResult.confidence * 100).toFixed(1)}% · Embeddings: ${ragResult.embedding_provider}`}
                  action={
                    <Badge
                      tone={
                        ragResult.match_tier === "unique_question"
                          ? "warning"
                          : ragResult.supported
                            ? "success"
                            : "info"
                      }
                    >
                      {ragResult.match_tier === "preloaded_qa"
                        ? "Pre-Stored Match"
                        : ragResult.match_tier === "unique_question"
                          ? "Gemini Unique"
                          : ragResult.supported
                            ? "Supported"
                            : "Fallback"}
                    </Badge>
                  }
                />
                <CardBody className="space-y-4">
                  {ragResult.answer_suppressed && !ragResult.answer ? (
                    <Alert tone="error" title="Unsupported Answer Suppressed">
                      {ragResult.suppression_reason}
                      {ragResult.knowledge_gap_logged && (
                        <span className="mt-1 block font-medium">
                          Logged to Knowledge Gap Tracker for review.
                        </span>
                      )}
                    </Alert>
                  ) : (
                    <div className="rounded-[14px] border border-[var(--pd-border)] bg-[var(--pd-surface-white)] p-4 text-sm whitespace-pre-line text-[var(--pd-text-primary)]">
                      {ragResult.answer}
                    </div>
                  )}

                  {ragResult.preloaded_matches && ragResult.preloaded_matches.length > 0 && (
                    <div className="space-y-2">
                      <p className="text-xs font-semibold uppercase tracking-wider text-[var(--pd-text-secondary)]">
                        Matched Pre-Stored Q&amp;A ({ragResult.preloaded_matches.length})
                      </p>
                      {ragResult.preloaded_matches.map((qa) => (
                        <div
                          key={qa.id}
                          className="rounded-[14px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] p-3.5 text-xs"
                        >
                          <div className="mb-1.5 flex items-center justify-between gap-2">
                            <Badge tone="info">{qa.category}</Badge>
                            <span className="font-mono text-[11px] text-[var(--pd-text-secondary)]">
                              rerank {qa.rerank_score.toFixed(2)} · vec {qa.vector_score.toFixed(2)} · bm25 {qa.bm25_score.toFixed(2)}
                            </span>
                          </div>
                          <p className="font-semibold text-[var(--pd-text-primary)]">Q: {qa.question}</p>
                          <p className="mt-1 text-[var(--pd-text-primary)]">{qa.answer}</p>
                        </div>
                      ))}
                    </div>
                  )}

                  {ragResult.conflict_detected && (
                    <Alert tone="warning" title="Conflicting Policy Documents Detected">
                      {ragResult.conflicts.map((c, idx) => (
                        <p key={idx}>{c.reason}</p>
                      ))}
                    </Alert>
                  )}

                  {ragResult.citations.length > 0 && (
                    <div className="space-y-2.5">
                      <p className="text-xs font-semibold uppercase tracking-wider text-[var(--pd-text-secondary)]">
                        Retrieved Citations ({ragResult.citations.length})
                      </p>
                      {ragResult.citations.map((cit) => (
                        <div
                          key={cit.chunk_id}
                          className="rounded-[14px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] p-4 text-xs"
                        >
                          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span className="font-semibold text-[var(--pd-text-primary)]">
                                {cit.doc_title} (v{cit.version})
                              </span>
                              {cit.section_title && (
                                <Badge tone="info">Section: {cit.section_title}</Badge>
                              )}
                              {cit.page_number !== null && cit.page_number !== undefined && (
                                <Badge tone="neutral">Page {cit.page_number}</Badge>
                              )}
                              {cit.clause_id && (
                                <Badge tone="neutral">Clause {cit.clause_id}</Badge>
                              )}
                            </div>
                            <span className="font-mono text-[11px] text-[var(--pd-text-secondary)]">
                              rerank {cit.rerank_score.toFixed(2)} · vec {cit.vector_score.toFixed(2)} · bm25 {cit.bm25_score.toFixed(2)}
                            </span>
                          </div>
                          <p className="whitespace-pre-line text-sm text-[var(--pd-text-primary)]">
                            {cit.snippet}
                          </p>
                        </div>
                      ))}
                    </div>
                  )}
                </CardBody>
              </RoundedCard>
            )}
          </div>
        )}

        {activeTab === "gaps" && (
          <RoundedCard>
            <CardHeader
              title="Knowledge Gap Tracker"
              description="Queries suppressed due to insufficient policy coverage in the knowledge base"
              action={<AlertTriangle className="h-4 w-4 text-[var(--pd-neutral)]" />}
            />
            <CardBody>
              {gaps.length === 0 ? (
                <EmptyState
                  title="No knowledge gaps logged"
                  description="Low-confidence RAG queries automatically appear here so managers can author missing policies."
                />
              ) : (
                <Table>
                  <TableHead>
                    <TableRow>
                      <TableHeaderCell>Topic / Query</TableHeaderCell>
                      <TableHeaderCell>Occurrences</TableHeaderCell>
                      <TableHeaderCell>Avg Confidence</TableHeaderCell>
                      <TableHeaderCell>Status</TableHeaderCell>
                      <TableHeaderCell>Last Seen</TableHeaderCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {gaps.map((gap) => (
                      <TableRow key={gap.id}>
                        <TableCell className="font-medium">{gap.sample_query}</TableCell>
                        <TableCell className="tabular-nums">{gap.occurrence_count}</TableCell>
                        <TableCell className="tabular-nums text-xs">
                          {(gap.avg_retrieval_confidence * 100).toFixed(1)}%
                        </TableCell>
                        <TableCell>
                          <StatusIndicator status={gap.status} />
                        </TableCell>
                        <TableCell className="text-xs text-[var(--pd-text-secondary)]">
                          {new Date(gap.updated_at).toLocaleString()}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardBody>
          </RoundedCard>
        )}
      </div>

      <Modal
        open={qaOpen}
        onClose={() => setQaOpen(false)}
        title="Add Pre-Stored Q&A Answer"
        description="Stored answers are matched via Vector + BM25 Hybrid RAG and used by Gemini during live auto-reply."
      >
        <form onSubmit={handleCreateQA} className="space-y-4">
          <TextInput
            label="Customer Question"
            required
            placeholder="e.g., How many days does a duplicate charge refund take?"
            value={qaQuestion}
            onChange={(e) => setQaQuestion(e.target.value)}
          />
          <div className="space-y-1.5">
            <label className="block text-xs font-medium text-[var(--pd-text-primary)]">
              Pre-Loaded Canonical Answer
            </label>
            <textarea
              rows={4}
              required
              placeholder="Write the exact policy-approved answer..."
              value={qaAnswer}
              onChange={(e) => setQaAnswer(e.target.value)}
              className="w-full rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] p-3 text-sm text-[var(--pd-text-primary)] placeholder-[var(--pd-text-secondary)] focus:border-[var(--pd-primary)] focus:bg-[var(--pd-surface-white)] focus:outline-none"
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Select
              label="Category"
              value={qaCategory}
              onChange={(e) => setQaCategory(e.target.value)}
              options={[
                { value: "billing", label: "Billing" },
                { value: "compliance", label: "Compliance" },
                { value: "operations", label: "Operations" },
                { value: "account", label: "Account" },
                { value: "support", label: "Support" },
                { value: "general", label: "General" },
              ]}
            />
            <TextInput
              label="Keywords (comma-separated)"
              placeholder="refund, double charge, renewal"
              value={qaKeywords}
              onChange={(e) => setQaKeywords(e.target.value)}
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={() => setQaOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" isLoading={qaSaving}>
              Save Pre-Stored Q&amp;A
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={uploadOpen}
        onClose={() => setUploadOpen(false)}
        title="Ingest Policy Document"
        description="Upload PDF, Markdown, or FAQ CSV — or paste Markdown policy text"
      >
        <form onSubmit={handleUploadSubmit} className="space-y-4">
          <div className="inline-flex rounded-[10px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] p-1">
            <button
              type="button"
              onClick={() => setUploadMode("file")}
              className={`rounded-[8px] px-3 py-1 text-xs font-medium ${
                uploadMode === "file"
                  ? "bg-[var(--pd-primary)] text-white"
                  : "text-[var(--pd-text-secondary)]"
              }`}
            >
              Upload File (.pdf, .md, .csv)
            </button>
            <button
              type="button"
              onClick={() => setUploadMode("text")}
              className={`rounded-[8px] px-3 py-1 text-xs font-medium ${
                uploadMode === "text"
                  ? "bg-[var(--pd-primary)] text-white"
                  : "text-[var(--pd-text-secondary)]"
              }`}
            >
              Paste Markdown
            </button>
          </div>

          <TextInput
            label={uploadMode === "file" ? "Document Title (optional — defaults to filename)" : "Document Title"}
            required={uploadMode === "text"}
            placeholder="e.g. Refund & Chargeback Policy"
            value={docTitle}
            onChange={(e) => setDocTitle(e.target.value)}
          />

          <div className="grid grid-cols-2 gap-3">
            <Select
              label="Category"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              options={[
                { value: "billing", label: "Billing" },
                { value: "compliance", label: "Compliance" },
                { value: "operations", label: "Operations" },
                { value: "general", label: "General" },
              ]}
            />

            {uploadMode === "file" ? (
              <Select
                label="Replace Existing (Optional)"
                value={replaceDocId}
                onChange={(e) => setReplaceDocId(e.target.value)}
                options={[
                  { value: "", label: "Create New / Match Title" },
                  ...docs.map((d) => ({
                    value: d.id,
                    label: `${d.doc_title} (v${d.version})`,
                  })),
                ]}
              />
            ) : (
              <Select
                label="Format"
                value={fileType}
                onChange={(e) => setFileType(e.target.value)}
                options={[
                  { value: "markdown", label: "Markdown" },
                  { value: "csv", label: "FAQ CSV" },
                ]}
              />
            )}
          </div>

          {uploadMode === "file" ? (
            <div className="space-y-1.5">
              <label className="block text-xs font-medium text-[var(--pd-text-primary)]">
                Select File (.pdf, .md, .markdown, .csv)
              </label>
              <input
                type="file"
                accept=".pdf,.md,.markdown,.csv"
                onChange={(e) => setSelectedFile(e.target.files?.[0] || null)}
                className="w-full rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] px-3 py-2 text-xs text-[var(--pd-text-primary)]"
              />
            </div>
          ) : (
            <div className="space-y-1.5">
              <label className="block text-xs font-medium text-[var(--pd-text-primary)]">
                Policy Content
              </label>
              <textarea
                rows={5}
                required
                placeholder="# Policy Title&#10;&#10;## Section 1&#10;Clause 1.1: ..."
                value={rawContent}
                onChange={(e) => setRawContent(e.target.value)}
                className="w-full rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] p-3 text-sm text-[var(--pd-text-primary)] placeholder-[var(--pd-text-secondary)] focus:border-[var(--pd-primary)] focus:bg-[var(--pd-surface-white)] focus:outline-none"
              />
            </div>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={() => setUploadOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" isLoading={submitting}>
              Upload & Index
            </Button>
          </div>
        </form>
      </Modal>

      <Drawer
        open={detailOpen}
        onClose={() => setDetailOpen(false)}
        title={docDetail ? `${docDetail.doc_title} (v${docDetail.version})` : "Document Chunks"}
        subtitle={
          docDetail
            ? `${docDetail.file_type.toUpperCase()} · ${docDetail.chunk_count} indexed chunks`
            : undefined
        }
      >
        {detailLoading ? (
          <LoadingState label="Loading indexed chunks..." />
        ) : !docDetail ? null : (
          <div className="space-y-3">
            {docDetail.chunks.map((ch) => (
              <div
                key={ch.id}
                className="rounded-[14px] border border-[var(--pd-border)] bg-[var(--pd-surface-white)] p-3.5 text-xs"
              >
                <div className="mb-2 flex flex-wrap items-center gap-1.5">
                  <Badge tone="neutral">
                    <Layers className="h-3 w-3" />
                    Chunk #{ch.chunk_index + 1}
                  </Badge>
                  {ch.section_title && <Badge tone="info">{ch.section_title}</Badge>}
                  {ch.page_number !== null && ch.page_number !== undefined && (
                    <Badge tone="neutral">Page {ch.page_number}</Badge>
                  )}
                  {ch.clause_id && <Badge tone="neutral">Clause {ch.clause_id}</Badge>}
                </div>
                <p className="whitespace-pre-line text-sm text-[var(--pd-text-primary)]">
                  {ch.content}
                </p>
              </div>
            ))}
          </div>
        )}
      </Drawer>
    </AppShell>
  );
}
