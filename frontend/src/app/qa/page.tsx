"use client";

import React, { Suspense, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  CheckCircle2,
  Download,
  Plus,
  RefreshCw,
  ShieldAlert,
  Trash2,
  XCircle,
} from "lucide-react";
import { useAuth } from "@/contexts/AuthContext";
import { api, ApiError } from "@/lib/api";
import type {
  ComplianceRuleItem,
  QAEvaluationDetail,
  QAJobLogItem,
  RadarQueueItem,
  TeamItem,
  User,
} from "@/types";
import { AppShell } from "@/components/layout/AppShell";
import {
  Alert,
  Badge,
  Button,
  CardBody,
  CardHeader,
  ComplianceIndicator,
  Drawer,
  EmptyState,
  IconButton,
  LoadingState,
  Modal,
  QAScoreIndicator,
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

const RUBRIC_MAX: Record<string, { label: string; max: number }> = {
  policy_accuracy: { label: "Policy Accuracy", max: 25 },
  compliance_adherence: { label: "Compliance Adherence", max: 25 },
  empathy_and_tone: { label: "Empathy & Tone", max: 20 },
  resolution_quality: { label: "Resolution Quality", max: 30 },
};

function QARadarContent() {
  const { token, hasRole } = useAuth();
  const { pushToast } = useToast();
  const searchParams = useSearchParams();

  const [activeTab, setActiveTab] = useState<"queue" | "rules" | "jobs">("queue");

  // Radar Queue state (server-filtered, sorted, paginated)
  const [items, setItems] = useState<RadarQueueItem[]>([]);
  const [total, setTotal] = useState(0);
  const [totalPages, setTotalPages] = useState(1);
  const [bottomCount, setBottomCount] = useState(0);
  const [bottomCutoff, setBottomCutoff] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Filter controls
  const [search, setSearch] = useState(searchParams.get("q") || "");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [agentFilter, setAgentFilter] = useState("all");
  const [teamFilter, setTeamFilter] = useState("all");
  const [minScore, setMinScore] = useState("");
  const [maxScore, setMaxScore] = useState("");
  const [violationsFilter, setViolationsFilter] = useState("all");
  const [sentimentFilter, setSentimentFilter] = useState("all");
  const [resolutionFilter, setResolutionFilter] = useState("all");
  const [priorityFilter, setPriorityFilter] = useState("all");
  const [sortBy, setSortBy] = useState("priority");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");
  const [page, setPage] = useState(1);

  // Reference lists for Agent / Team filter dropdowns
  const [users, setUsers] = useState<User[]>([]);
  const [teams, setTeams] = useState<TeamItem[]>([]);
  const [rules, setRules] = useState<ComplianceRuleItem[]>([]);
  const [jobs, setJobs] = useState<QAJobLogItem[]>([]);

  // Conversation Detail Drawer
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [detailLoading, setDetailLoading] = useState(false);
  const [selectedDetail, setSelectedDetail] = useState<QAEvaluationDetail | null>(null);
  const [reviewStatus, setReviewStatus] = useState<
    "pending_review" | "reviewed" | "approved" | "disputed"
  >("approved");
  const [reviewNotes, setReviewNotes] = useState("");
  const [overrideScore, setOverrideScore] = useState("");
  const [overrideReason, setOverrideReason] = useState("");
  const [savingReview, setSavingReview] = useState(false);
  const [reEvaluating, setReEvaluating] = useState(false);

  // Compliance Rule Modal
  const [ruleModalOpen, setRuleModalOpen] = useState(false);
  const [ruleName, setRuleName] = useState("");
  const [ruleDesc, setRuleDesc] = useState("");
  const [ruleCategory, setRuleCategory] = useState("mandatory");
  const [ruleSeverity, setRuleSeverity] = useState<"low" | "medium" | "high" | "critical">("high");
  const [ruleKeywords, setRuleKeywords] = useState("");
  const [creatingRule, setCreatingRule] = useState(false);

  const canManage = hasRole("manager", "admin");

  const activeFiltersPayload = {
    q: search.trim() || undefined,
    date_from: dateFrom ? `${dateFrom}T00:00:00Z` : undefined,
    date_to: dateTo ? `${dateTo}T23:59:59Z` : undefined,
    agent_id: agentFilter !== "all" ? agentFilter : undefined,
    team_id: teamFilter !== "all" ? teamFilter : undefined,
    min_score: minScore !== "" ? Number(minScore) : undefined,
    max_score: maxScore !== "" ? Number(maxScore) : undefined,
    has_violations:
      violationsFilter === "true"
        ? true
        : violationsFilter === "false"
          ? false
          : undefined,
    sentiment: sentimentFilter !== "all" ? sentimentFilter : undefined,
    resolution_status: resolutionFilter !== "all" ? resolutionFilter : undefined,
    priority_only: priorityFilter !== "all" ? priorityFilter : undefined,
    sort_by: sortBy,
    sort_dir: sortDir,
    page,
    page_size: 8,
  };

  const loadRadar = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    try {
      const radar = await api.getQARadarQueue(token, activeFiltersPayload);
      setItems(radar.items);
      setTotal(radar.total);
      setTotalPages(radar.total_pages);
      setBottomCount(radar.bottom_decile_count);
      setBottomCutoff(radar.bottom_decile_cutoff_score);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load QA Radar");
    } finally {
      setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    token,
    search,
    dateFrom,
    dateTo,
    agentFilter,
    teamFilter,
    minScore,
    maxScore,
    violationsFilter,
    sentimentFilter,
    resolutionFilter,
    priorityFilter,
    sortBy,
    sortDir,
    page,
  ]);

  const loadMetadata = useCallback(async () => {
    if (!token) return;
    try {
      const ruleList = await api.listComplianceRules(token);
      setRules(ruleList);
      if (canManage) {
        const [userList, teamList, jobList] = await Promise.all([
          api.listUsers(token),
          api.listTeams(token),
          api.listQAJobLogs(token),
        ]);
        setUsers(userList);
        setTeams(teamList);
        setJobs(jobList);
      }
    } catch {
      // Non-fatal metadata load
    }
  }, [token, canManage]);

  useEffect(() => {
    void loadRadar();
  }, [loadRadar]);

  useEffect(() => {
    void loadMetadata();
  }, [loadMetadata]);

  const openDetail = async (row: RadarQueueItem) => {
    if (!token) return;
    if (!row.evaluation_id) {
      if (!canManage) {
        pushToast({
          title: "Not evaluated yet",
          description: "Close or trigger QA evaluation for this conversation first.",
        });
        return;
      }
      setDrawerOpen(true);
      setDetailLoading(true);
      try {
        const triggered = await api.triggerQAEvaluation(token, row.conversation_id, false);
        setSelectedDetail(triggered.evaluation);
        setReviewStatus("pending_review");
        setReviewNotes("");
        setOverrideScore("");
        setOverrideReason("");
        await loadRadar();
      } catch (err) {
        pushToast({
          title: "Could not evaluate conversation",
          description: err instanceof ApiError ? err.detail : "Error",
          tone: "danger",
        });
        setDrawerOpen(false);
      } finally {
        setDetailLoading(false);
      }
      return;
    }

    setDrawerOpen(true);
    setDetailLoading(true);
    try {
      const detail = await api.getQAEvaluationDetail(token, row.evaluation_id);
      setSelectedDetail(detail);
      setReviewStatus(
        (detail.human_review_status as "pending_review" | "reviewed" | "approved" | "disputed") ||
          "approved"
      );
      setReviewNotes(detail.human_review_notes || "");
      setOverrideScore(
        detail.human_override_score !== null && detail.human_override_score !== undefined
          ? String(detail.human_override_score)
          : ""
      );
      setOverrideReason(detail.human_override_reason || "");
    } catch (err) {
      pushToast({
        title: "Failed to load conversation detail",
        description: err instanceof ApiError ? err.detail : "Error",
        tone: "danger",
      });
    } finally {
      setDetailLoading(false);
    }
  };

  const handleSaveReview = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !selectedDetail) return;
    const hasOverride = overrideScore.trim() !== "";
    if (hasOverride && overrideReason.trim().length < 5) {
      pushToast({
        title: "Override reason required",
        description: "Provide at least 5 characters explaining the human score override.",
        tone: "danger",
      });
      return;
    }
    setSavingReview(true);
    try {
      const updated = await api.reviewQAEvaluation(token, selectedDetail.id, {
        human_review_status: reviewStatus,
        human_review_notes: reviewNotes.trim() || undefined,
        override_overall_score: hasOverride ? Number(overrideScore) : undefined,
        override_reason: hasOverride ? overrideReason.trim() : undefined,
      });
      setSelectedDetail(updated);
      await loadRadar();
      pushToast({
        title: "Review & override saved",
        description: `Score: ${updated.overall_score}% · Status: ${updated.human_review_status}`,
      });
    } catch (err) {
      pushToast({
        title: "Review failed",
        description: err instanceof ApiError ? err.detail : "Error",
        tone: "danger",
      });
    } finally {
      setSavingReview(false);
    }
  };

  const handleReEvaluate = async () => {
    if (!token || !selectedDetail) return;
    setReEvaluating(true);
    try {
      const res = await api.triggerQAEvaluation(
        token,
        selectedDetail.conversation_id,
        true
      );
      setSelectedDetail(res.evaluation);
      await loadRadar();
      pushToast({
        title: `Evaluation v${res.evaluation.evaluation_version} completed`,
        description: `Score: ${res.evaluation.overall_score ?? "—"}%`,
      });
    } finally {
      setReEvaluating(false);
    }
  };

  const handleExport = async (format: "csv" | "json") => {
    if (!token) return;
    try {
      await api.downloadQAReport(token, format, activeFiltersPayload);
      pushToast({ title: `Exported filtered QA Radar (${format.toUpperCase()})` });
    } catch (err) {
      pushToast({
        title: "Export failed",
        description: err instanceof ApiError ? err.detail : "Error",
        tone: "danger",
      });
    }
  };

  const handleCreateRule = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token) return;
    setCreatingRule(true);
    try {
      await api.createComplianceRule(token, {
        name: ruleName,
        description: ruleDesc,
        category: ruleCategory,
        severity: ruleSeverity,
        detection_keywords: ruleKeywords
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
      });
      setRuleModalOpen(false);
      setRuleName("");
      setRuleDesc("");
      setRuleKeywords("");
      await loadMetadata();
      pushToast({ title: "Compliance rule created" });
    } catch (err) {
      pushToast({
        title: "Failed to create rule",
        description: err instanceof ApiError ? err.detail : "Error",
        tone: "danger",
      });
    } finally {
      setCreatingRule(false);
    }
  };

  return (
    <AppShell
      title="QA Review Queue & Radar"
      breadcrumbs={["QA Radar"]}
      searchValue={search}
      onSearchChange={(val) => {
        setSearch(val);
        setPage(1);
      }}
    >
      <div className="space-y-4">
        {error && <Alert tone="error">{error}</Alert>}

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="inline-flex rounded-[14px] border border-[var(--pd-border)] bg-[var(--pd-card-bg)] p-1">
            {[
              { id: "queue", label: `Radar Queue (${total})` },
              { id: "rules", label: `Compliance Rules (${rules.length})` },
              ...(canManage ? [{ id: "jobs", label: `Worker Jobs (${jobs.length})` }] : []),
            ].map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveTab(tab.id as "queue" | "rules" | "jobs")}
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

          <div className="flex flex-wrap items-center gap-2">
            {activeTab === "queue" && (
              <>
                <Button size="sm" variant="secondary" onClick={() => void handleExport("csv")}>
                  <Download className="h-3.5 w-3.5" />
                  Export CSV
                </Button>
                <Button size="sm" variant="secondary" onClick={() => void handleExport("json")}>
                  <Download className="h-3.5 w-3.5" />
                  Export JSON
                </Button>
              </>
            )}
            {canManage && activeTab === "rules" && (
              <Button size="sm" variant="primary" onClick={() => setRuleModalOpen(true)}>
                <Plus className="h-3.5 w-3.5" />
                Add Rule
              </Button>
            )}
          </div>
        </div>

        {activeTab === "queue" && (
          <RoundedCard>
            <CardHeader
              title="Prioritized QA Review Queue"
              description={
                bottomCount > 0 && bottomCutoff !== null
                  ? `Bottom 10% priority threshold: <= ${bottomCutoff}% (${bottomCount} ticket${bottomCount === 1 ? "" : "s"} prioritized)`
                  : "Filter, sort, and inspect any evaluated or active conversation"
              }
              action={<Badge tone="neutral">{total} matching tickets</Badge>}
            />
            <CardBody className="space-y-4">
              {/* Filter Bar */}
              <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-5">
                <div className="sm:col-span-2">
                  <SearchInput
                    value={search}
                    onChange={(e) => {
                      setSearch(e.target.value);
                      setPage(1);
                    }}
                    placeholder="Search Conversation ID, Ticket ID, Agent, or Flags..."
                  />
                </div>
                <Select
                  value={priorityFilter}
                  onChange={(e) => {
                    setPriorityFilter(e.target.value);
                    setPage(1);
                  }}
                  options={[
                    { value: "all", label: "All Priority Tiers" },
                    { value: "bottom_10_pct", label: "Bottom 10% Priority" },
                    { value: "auto_flagged", label: "Auto-Flagged Only" },
                  ]}
                />
                <Select
                  value={violationsFilter}
                  onChange={(e) => {
                    setViolationsFilter(e.target.value);
                    setPage(1);
                  }}
                  options={[
                    { value: "all", label: "All Compliance" },
                    { value: "true", label: "Violations Only" },
                    { value: "false", label: "Clean Only" },
                  ]}
                />
                <Select
                  value={sentimentFilter}
                  onChange={(e) => {
                    setSentimentFilter(e.target.value);
                    setPage(1);
                  }}
                  options={[
                    { value: "all", label: "All Sentiments" },
                    { value: "positive", label: "Positive" },
                    { value: "neutral", label: "Neutral" },
                    { value: "concerned", label: "Concerned" },
                    { value: "frustrated", label: "Frustrated" },
                    { value: "angry", label: "Angry" },
                  ]}
                />
                <Select
                  value={resolutionFilter}
                  onChange={(e) => {
                    setResolutionFilter(e.target.value);
                    setPage(1);
                  }}
                  options={[
                    { value: "all", label: "All Resolutions" },
                    { value: "resolved", label: "Resolved" },
                    { value: "low_resolution", label: "Low Resolution" },
                    { value: "unresolved", label: "Unresolved" },
                    { value: "escalated", label: "Escalated" },
                  ]}
                />
                <Select
                  value={agentFilter}
                  onChange={(e) => {
                    setAgentFilter(e.target.value);
                    setPage(1);
                  }}
                  options={[
                    { value: "all", label: "All Agents" },
                    ...users.map((u) => ({ value: u.id, label: u.name })),
                  ]}
                />
                <Select
                  value={teamFilter}
                  onChange={(e) => {
                    setTeamFilter(e.target.value);
                    setPage(1);
                  }}
                  options={[
                    { value: "all", label: "All Teams" },
                    ...teams.map((t) => ({ value: t.id, label: t.name })),
                  ]}
                />
                <div className="flex gap-1.5">
                  <input
                    type="number"
                    min={0}
                    max={100}
                    placeholder="Min %"
                    value={minScore}
                    onChange={(e) => {
                      setMinScore(e.target.value);
                      setPage(1);
                    }}
                    className="w-1/2 rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] px-2.5 py-2 text-xs"
                  />
                  <input
                    type="number"
                    min={0}
                    max={100}
                    placeholder="Max %"
                    value={maxScore}
                    onChange={(e) => {
                      setMaxScore(e.target.value);
                      setPage(1);
                    }}
                    className="w-1/2 rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] px-2.5 py-2 text-xs"
                  />
                </div>
                <div className="flex gap-1.5">
                  <input
                    type="date"
                    value={dateFrom}
                    onChange={(e) => {
                      setDateFrom(e.target.value);
                      setPage(1);
                    }}
                    className="w-1/2 rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] px-2 py-2 text-[11px]"
                    title="From date"
                  />
                  <input
                    type="date"
                    value={dateTo}
                    onChange={(e) => {
                      setDateTo(e.target.value);
                      setPage(1);
                    }}
                    className="w-1/2 rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] px-2 py-2 text-[11px]"
                    title="To date"
                  />
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <div className="flex items-center gap-2">
                  <span className="text-[var(--pd-text-secondary)]">Sort by:</span>
                  <Select
                    value={sortBy}
                    onChange={(e) => setSortBy(e.target.value)}
                    options={[
                      { value: "priority", label: "Radar Priority (Bottom 10% First)" },
                      { value: "score", label: "Overall Score" },
                      { value: "date", label: "Date" },
                      { value: "agent", label: "Agent" },
                      { value: "violations", label: "Compliance Flags" },
                    ]}
                  />
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => setSortDir((d) => (d === "desc" ? "asc" : "desc"))}
                  >
                    {sortDir === "desc" ? "Desc" : "Asc"}
                  </Button>
                </div>

                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => {
                    setSearch("");
                    setDateFrom("");
                    setDateTo("");
                    setAgentFilter("all");
                    setTeamFilter("all");
                    setMinScore("");
                    setMaxScore("");
                    setViolationsFilter("all");
                    setSentimentFilter("all");
                    setResolutionFilter("all");
                    setPriorityFilter("all");
                    setSortBy("priority");
                    setSortDir("desc");
                    setPage(1);
                  }}
                >
                  Reset Filters
                </Button>
              </div>

              {loading ? (
                <LoadingState label="Querying QA Radar database..." />
              ) : items.length === 0 ? (
                <EmptyState
                  title="No matching conversations in QA Radar"
                  description="Adjust your filters or seed development conversations from Overview."
                />
              ) : (
                <>
                  <Table>
                    <TableHead>
                      <TableRow>
                        <TableHeaderCell>Conversation / Ticket</TableHeaderCell>
                        <TableHeaderCell>Agent / Team</TableHeaderCell>
                        <TableHeaderCell>Date</TableHeaderCell>
                        <TableHeaderCell>Overall Score</TableHeaderCell>
                        <TableHeaderCell>Compliance & Auto Flags</TableHeaderCell>
                        <TableHeaderCell>Sentiment</TableHeaderCell>
                        <TableHeaderCell>Resolution</TableHeaderCell>
                        <TableHeaderCell>Eval Status</TableHeaderCell>
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {items.map((row) => (
                        <TableRow key={row.conversation_id} onClick={() => void openDetail(row)}>
                          <TableCell className="font-mono text-xs">
                            <span className="font-semibold text-[var(--pd-text-primary)]">
                              {row.conversation_id.slice(0, 8)}...
                            </span>
                            <span className="block text-[10px] text-[var(--pd-text-secondary)]">
                              {row.ticket_id}
                            </span>
                            {row.is_bottom_decile && (
                              <Badge tone="danger" className="mt-1">
                                Bottom 10% #{row.priority_rank}
                              </Badge>
                            )}
                          </TableCell>
                          <TableCell>
                            <span className="font-medium">{row.agent_name}</span>
                            <span className="block text-[11px] text-[var(--pd-text-secondary)]">
                              {row.team_name}
                            </span>
                          </TableCell>
                          <TableCell className="text-xs text-[var(--pd-text-secondary)]">
                            {new Date(row.date).toLocaleDateString()}
                          </TableCell>
                          <TableCell>
                            <QAScoreIndicator score={row.overall_score} />
                          </TableCell>
                          <TableCell>
                            <div className="space-y-1">
                              <ComplianceIndicator
                                compliant={row.compliance_status === "compliant"}
                                flagCount={row.compliance_flags.length}
                              />
                              {row.auto_flags.length > 0 && (
                                <p className="text-[10px] text-[var(--pd-text-secondary)]">
                                  {row.auto_flags.join(" · ")}
                                </p>
                              )}
                            </div>
                          </TableCell>
                          <TableCell className="capitalize text-xs">{row.sentiment}</TableCell>
                          <TableCell>
                            <StatusIndicator status={row.resolution_status} />
                          </TableCell>
                          <TableCell>
                            <StatusIndicator status={row.evaluation_status} />
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>

                  <div className="flex items-center justify-between pt-2 text-xs text-[var(--pd-text-secondary)]">
                    <span>
                      Page {page} of {totalPages} ({total} total)
                    </span>
                    <div className="flex gap-2">
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={page <= 1}
                        onClick={() => setPage((p) => p - 1)}
                      >
                        Previous
                      </Button>
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={page >= totalPages}
                        onClick={() => setPage((p) => p + 1)}
                      >
                        Next
                      </Button>
                    </div>
                  </div>
                </>
              )}
            </CardBody>
          </RoundedCard>
        )}

        {activeTab === "rules" && (
          <RoundedCard>
            <CardHeader
              title="Deterministic Compliance Rules"
              description="Built-in 7-category engine plus custom database rules"
              action={<ShieldAlert className="h-4 w-4 text-[var(--pd-neutral)]" />}
            />
            <CardBody>
              {rules.length === 0 ? (
                <EmptyState
                  title="No custom rules configured"
                  description="Built-in deterministic rules run on every evaluation. Add custom keyword rules here."
                />
              ) : (
                <Table>
                  <TableHead>
                    <TableRow>
                      <TableHeaderCell>Rule</TableHeaderCell>
                      <TableHeaderCell>Category</TableHeaderCell>
                      <TableHeaderCell>Severity</TableHeaderCell>
                      <TableHeaderCell>Keywords</TableHeaderCell>
                      <TableHeaderCell className="text-right">Actions</TableHeaderCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {rules.map((r) => (
                      <TableRow key={r.id}>
                        <TableCell className="font-medium">
                          {r.name}
                          <span className="block text-[11px] text-[var(--pd-text-secondary)]">
                            {r.description}
                          </span>
                        </TableCell>
                        <TableCell className="capitalize">{r.category}</TableCell>
                        <TableCell>
                          <StatusIndicator status={r.severity} />
                        </TableCell>
                        <TableCell className="text-xs text-[var(--pd-text-secondary)]">
                          {r.detection_keywords.join(", ") || "—"}
                        </TableCell>
                        <TableCell className="text-right">
                          {canManage && (
                            <IconButton
                              label="Delete rule"
                              onClick={async () => {
                                if (!token) return;
                                await api.deleteComplianceRule(token, r.id);
                                await loadMetadata();
                                pushToast({ title: "Rule deleted" });
                              }}
                              className="text-[var(--pd-danger)]"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </IconButton>
                          )}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardBody>
          </RoundedCard>
        )}

        {activeTab === "jobs" && canManage && (
          <RoundedCard>
            <CardHeader
              title="QA Worker Job Logs"
              description="Redis/Celery & inline fallback execution log"
            />
            <CardBody>
              {jobs.length === 0 ? (
                <EmptyState title="No job logs" description="Close a conversation to enqueue QA." />
              ) : (
                <Table>
                  <TableHead>
                    <TableRow>
                      <TableHeaderCell>Conversation</TableHeaderCell>
                      <TableHeaderCell>Status</TableHeaderCell>
                      <TableHeaderCell>Backend</TableHeaderCell>
                      <TableHeaderCell>Attempt</TableHeaderCell>
                      <TableHeaderCell>Updated</TableHeaderCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {jobs.map((j) => (
                      <TableRow key={j.id}>
                        <TableCell className="font-mono text-xs">
                          {j.conversation_id.slice(0, 8)}...
                        </TableCell>
                        <TableCell>
                          <StatusIndicator status={j.status} />
                        </TableCell>
                        <TableCell className="text-xs">{j.queue_backend}</TableCell>
                        <TableCell className="tabular-nums text-xs">
                          {j.attempt}/{j.max_retries}
                        </TableCell>
                        <TableCell className="text-xs text-[var(--pd-text-secondary)]">
                          {new Date(j.updated_at).toLocaleString()}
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

      {/* Full Conversation QA Detail Drawer */}
      <Drawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        title={
          selectedDetail
            ? `QA Detail · ${selectedDetail.ticket_id}`
            : "QA Conversation Detail"
        }
        subtitle={
          selectedDetail
            ? `Conversation ${selectedDetail.conversation_id.slice(0, 8)} · Agent: ${selectedDetail.agent_name}`
            : undefined
        }
      >
        {detailLoading ? (
          <LoadingState label="Loading full conversation QA detail..." />
        ) : !selectedDetail ? null : (
          <div className="space-y-5 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-[14px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] p-4">
              <div>
                <p className="text-[var(--pd-text-secondary)]">
                  Overall Score (v{selectedDetail.evaluation_version})
                </p>
                <p className="mt-1 text-3xl font-semibold text-[var(--pd-text-primary)]">
                  {selectedDetail.overall_score !== null
                    ? `${selectedDetail.overall_score}/100`
                    : "Pending"}
                </p>
                {selectedDetail.human_override_score !== null &&
                  selectedDetail.human_override_score !== undefined && (
                    <p className="mt-1 text-[11px] font-medium text-[var(--pd-text-primary)]">
                      Human Override (AI score was {selectedDetail.original_ai_score ?? "—"}%):{" "}
                      {selectedDetail.human_override_reason}
                    </p>
                  )}
              </div>
              <div className="flex flex-col items-end gap-1.5">
                <ComplianceIndicator
                  compliant={selectedDetail.compliance_status === "compliant"}
                  flagCount={selectedDetail.flags.length}
                />
                <StatusIndicator status={selectedDetail.resolution_status} />
              </div>
            </div>

            {canManage && (
              <div className="flex flex-wrap gap-2">
                <Button
                  size="sm"
                  variant="secondary"
                  isLoading={reEvaluating}
                  onClick={() => void handleReEvaluate()}
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                  Run New Version (v{selectedDetail.evaluation_version + 1})
                </Button>
              </div>
            )}

            {/* 1. AI QA Summary */}
            {selectedDetail.summary_bullets.length > 0 && (
              <div>
                <p className="mb-1.5 font-semibold uppercase tracking-wider text-[var(--pd-text-secondary)]">
                  AI QA Summary
                </p>
                <ul className="list-disc space-y-1 pl-4 text-sm text-[var(--pd-text-primary)]">
                  {selectedDetail.summary_bullets.map((b, i) => (
                    <li key={i}>{b}</li>
                  ))}
                </ul>
              </div>
            )}

            {/* 2. Score Breakdown & Justification */}
            <div>
              <p className="mb-2 font-semibold uppercase tracking-wider text-[var(--pd-text-secondary)]">
                Score Breakdown
              </p>
              <div className="grid grid-cols-2 gap-2">
                {Object.entries(selectedDetail.sub_scores).map(([key, val]) => {
                  const meta = RUBRIC_MAX[key] || { label: key, max: 100 };
                  return (
                    <div
                      key={key}
                      className="rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-surface-white)] p-3"
                    >
                      <p className="text-[11px] text-[var(--pd-text-secondary)]">
                        {meta.label}
                      </p>
                      <p className="mt-1 text-base font-semibold tabular-nums text-[var(--pd-text-primary)]">
                        {val.toFixed(1)} / {meta.max}
                      </p>
                    </div>
                  );
                })}
              </div>
              {selectedDetail.score_justification && (
                <p className="mt-2 rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] p-3 text-[var(--pd-text-primary)]">
                  {selectedDetail.score_justification}
                </p>
              )}
            </div>

            {/* 3. Evidence for Major Scores */}
            <div>
              <p className="mb-2 font-semibold uppercase tracking-wider text-[var(--pd-text-secondary)]">
                Evidence References ({selectedDetail.evidence_references.length})
              </p>
              <div className="space-y-2">
                {selectedDetail.evidence_references.map((ref) => (
                  <div
                    key={ref.id}
                    className="rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] p-3"
                  >
                    <p className="font-semibold text-[var(--pd-text-primary)]">
                      {ref.reference_label}
                    </p>
                    <p className="mt-1 text-[var(--pd-text-primary)]">
                      &ldquo;{ref.excerpt}&rdquo;
                    </p>
                    {ref.observation && (
                      <p className="mt-1 text-[11px] text-[var(--pd-text-secondary)]">
                        {ref.observation}
                      </p>
                    )}
                  </div>
                ))}
              </div>
            </div>

            {/* 4. Compliance Violations & Missed Requirements */}
            <div>
              <p className="mb-2 font-semibold uppercase tracking-wider text-[var(--pd-text-secondary)]">
                Compliance Checks & Missed Requirements
              </p>
              <div className="space-y-2">
                {selectedDetail.compliance_checks.map((chk) => (
                  <div
                    key={chk.id}
                    className="rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-surface-white)] p-3"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="flex items-center gap-1.5 font-semibold text-[var(--pd-text-primary)]">
                        {chk.passed ? (
                          <CheckCircle2 className="h-3.5 w-3.5 text-[var(--pd-primary)]" />
                        ) : (
                          <XCircle className="h-3.5 w-3.5 text-[var(--pd-danger)]" />
                        )}
                        {chk.rule_name}
                      </span>
                      <Badge tone={chk.passed ? "success" : "danger"}>
                        {chk.passed ? "PASS" : `FAIL · ${chk.severity}`}
                      </Badge>
                    </div>
                    <p className="mt-1 text-[var(--pd-text-secondary)]">{chk.details}</p>
                  </div>
                ))}
              </div>
              {selectedDetail.missed_opportunities.length > 0 && (
                <div className="mt-2 rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] p-3">
                  <p className="font-semibold text-[var(--pd-text-primary)]">
                    Missed Requirements / Opportunities
                  </p>
                  <ul className="mt-1 list-disc space-y-1 pl-4 text-[var(--pd-text-secondary)]">
                    {selectedDetail.missed_opportunities.map((m, i) => (
                      <li key={i}>{m}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>

            {/* 5. Full Sanitized Transcript */}
            <div>
              <p className="mb-2 font-semibold uppercase tracking-wider text-[var(--pd-text-secondary)]">
                Full Sanitized Transcript ({selectedDetail.transcript.length} turns)
              </p>
              <div className="max-h-60 space-y-2 overflow-y-auto rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] p-3">
                {selectedDetail.transcript.map((m) => (
                  <div
                    key={m.id}
                    className="rounded-[10px] border border-[var(--pd-border)] bg-[var(--pd-surface-white)] p-2.5"
                  >
                    <div className="mb-1 flex items-center justify-between text-[10px] text-[var(--pd-text-secondary)]">
                      <span className="font-semibold uppercase text-[var(--pd-text-primary)]">
                        {m.sender}
                      </span>
                      <span>{new Date(m.timestamp).toLocaleTimeString()}</span>
                    </div>
                    <p className="text-xs text-[var(--pd-text-primary)]">{m.text_redacted}</p>
                  </div>
                ))}
              </div>
            </div>

            {/* 6. Retrieved Policies & Agent Suggestion Usage History */}
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-surface-white)] p-3">
                <p className="mb-1.5 font-semibold text-[var(--pd-text-primary)]">
                  Retrieved Policies ({selectedDetail.retrieved_policies.length})
                </p>
                {selectedDetail.retrieved_policies.length === 0 ? (
                  <p className="text-[var(--pd-text-secondary)]">
                    No Copilot citations logged during turns.
                  </p>
                ) : (
                  <ul className="space-y-1 text-[var(--pd-text-secondary)]">
                    {selectedDetail.retrieved_policies.map((p, idx) => (
                      <li key={idx}>
                        • {p.doc_title} {p.clause_id ? `(Clause ${p.clause_id})` : ""}
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div className="rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-surface-white)] p-3">
                <p className="mb-1.5 font-semibold text-[var(--pd-text-primary)]">
                  Suggestions & Agent Actions ({selectedDetail.agent_actions.length})
                </p>
                {selectedDetail.agent_actions.length === 0 ? (
                  <p className="text-[var(--pd-text-secondary)]">No agent actions recorded.</p>
                ) : (
                  <ul className="space-y-1 text-[var(--pd-text-secondary)]">
                    {selectedDetail.agent_actions.map((a) => (
                      <li key={String(a.id)}>
                        • {String(a.action_type).replace(/_/g, " ")}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>

            {/* 7. Manager Review & Human Score Override */}
            {canManage && (
              <form
                onSubmit={handleSaveReview}
                className="space-y-3 rounded-[14px] border border-[var(--pd-border)] bg-[var(--pd-surface-white)] p-4"
              >
                <p className="font-semibold text-[var(--pd-text-primary)]">
                  Manager Review & Human Score Override
                </p>
                <Select
                  label="Review Status"
                  value={reviewStatus}
                  onChange={(e) =>
                    setReviewStatus(
                      e.target.value as
                        | "pending_review"
                        | "reviewed"
                        | "approved"
                        | "disputed"
                    )
                  }
                  options={[
                    { value: "pending_review", label: "Pending Review" },
                    { value: "reviewed", label: "Reviewed" },
                    { value: "approved", label: "Approved" },
                    { value: "disputed", label: "Disputed / Coaching Required" },
                  ]}
                />
                <div className="grid gap-3 sm:grid-cols-2">
                  <TextInput
                    label="Override Overall Score (Optional, 0–100)"
                    type="number"
                    min={0}
                    max={100}
                    step="0.5"
                    placeholder="Leave blank to keep AI score"
                    value={overrideScore}
                    onChange={(e) => setOverrideScore(e.target.value)}
                  />
                  <TextInput
                    label="Override Reason (Required if overriding)"
                    placeholder="Explain reason for score override..."
                    value={overrideReason}
                    onChange={(e) => setOverrideReason(e.target.value)}
                  />
                </div>
                <textarea
                  rows={3}
                  placeholder="Manager review notes and coaching feedback..."
                  value={reviewNotes}
                  onChange={(e) => setReviewNotes(e.target.value)}
                  className="w-full rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] p-3 text-xs text-[var(--pd-text-primary)] focus:border-[var(--pd-primary)] focus:outline-none"
                />
                <div className="flex justify-end">
                  <Button type="submit" size="sm" variant="primary" isLoading={savingReview}>
                    Save Review & Override
                  </Button>
                </div>
              </form>
            )}
          </div>
        )}
      </Drawer>

      <Modal
        open={ruleModalOpen}
        onClose={() => setRuleModalOpen(false)}
        title="Add Deterministic Compliance Rule"
        description="Evaluated automatically on every closed conversation"
      >
        <form onSubmit={handleCreateRule} className="space-y-4">
          <TextInput
            label="Rule Name"
            required
            placeholder="e.g. Require GDPR Export Link"
            value={ruleName}
            onChange={(e) => setRuleName(e.target.value)}
          />
          <TextInput
            label="Description"
            required
            placeholder="Explain what this rule checks..."
            value={ruleDesc}
            onChange={(e) => setRuleDesc(e.target.value)}
          />
          <div className="grid grid-cols-2 gap-3">
            <Select
              label="Category"
              value={ruleCategory}
              onChange={(e) => setRuleCategory(e.target.value)}
              options={[
                { value: "mandatory", label: "Mandatory Phrase" },
                { value: "forbidden", label: "Forbidden Phrase" },
              ]}
            />
            <Select
              label="Severity"
              value={ruleSeverity}
              onChange={(e) =>
                setRuleSeverity(e.target.value as "low" | "medium" | "high" | "critical")
              }
              options={[
                { value: "low", label: "Low" },
                { value: "medium", label: "Medium" },
                { value: "high", label: "High" },
                { value: "critical", label: "Critical" },
              ]}
            />
          </div>
          <TextInput
            label="Detection Keywords (comma-separated)"
            required
            placeholder="e.g. privacy portal, data export"
            value={ruleKeywords}
            onChange={(e) => setRuleKeywords(e.target.value)}
          />
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={() => setRuleModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" isLoading={creatingRule}>
              Create Rule
            </Button>
          </div>
        </form>
      </Modal>
    </AppShell>
  );
}

export default function QAReviewQueuePage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-[var(--pd-bg)]">
          <LoadingState label="Loading QA Radar..." />
        </div>
      }
    >
      <QARadarContent />
    </Suspense>
  );
}
