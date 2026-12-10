"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ClipboardCheck,
  Database,
  Download,
  Flame,
  MessageSquareText,
  TrendingDown,
} from "lucide-react";
import { useAuth } from "@/contexts/AuthContext";
import { api, ApiError } from "@/lib/api";
import type { DashboardOverview } from "@/types";
import { AppShell } from "@/components/layout/AppShell";
import {
  Alert,
  Badge,
  Button,
  CardBody,
  CardHeader,
  EmptyState,
  QAScoreIndicator,
  RoundedCard,
  Skeleton,
  StatCard,
  useToast,
} from "@/components/ui";
import {
  MonochromeBarChart,
  MonochromeDualTrendChart,
  MonochromeLineChart,
  MonochromeSentimentChart,
} from "@/components/dashboard/MonochromeCharts";

export default function DashboardPage() {
  const { token } = useAuth();
  const { pushToast } = useToast();

  const [overview, setOverview] = useState<DashboardOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [seeding, setSeeding] = useState(false);

  const loadOverview = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    try {
      const data = await api.getDashboardOverview(token);
      setOverview(data);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load dashboard");
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview]);

  const handleSeed = async () => {
    if (!token) return;
    setSeeding(true);
    try {
      const res = await api.seedDevelopmentData(token);
      pushToast({
        title: res.seeded ? "Development dataset seeded" : "Already populated",
        description: res.message,
      });
      await loadOverview();
    } catch (err) {
      pushToast({
        title: "Seed failed",
        description: err instanceof ApiError ? err.detail : "Could not seed dev records",
        tone: "danger",
      });
    } finally {
      setSeeding(false);
    }
  };

  const handleExport = async (format: "csv" | "json") => {
    if (!token) return;
    try {
      await api.downloadQAReport(token, format);
      pushToast({ title: `Exported ${format.toUpperCase()} report` });
    } catch (err) {
      pushToast({
        title: "Export failed",
        description: err instanceof ApiError ? err.detail : "Could not export report",
        tone: "danger",
      });
    }
  };

  const isEmptyDb = overview !== null && overview.total_conversations === 0;

  return (
    <AppShell title="Manager QA Radar" breadcrumbs={["Overview"]}>
      <div className="space-y-5">
        {error && (
          <Alert tone="error" title="Backend query error">
            {error}
          </Alert>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Badge tone="success">Live Database</Badge>
            <span className="text-xs text-[var(--pd-text-secondary)]">
              All KPIs, trends, and flagged queues are computed directly from persisted records.
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button size="sm" variant="secondary" onClick={() => void handleExport("csv")}>
              <Download className="h-3.5 w-3.5" />
              Export CSV
            </Button>
            <Button size="sm" variant="secondary" onClick={() => void handleExport("json")}>
              <Download className="h-3.5 w-3.5" />
              Export JSON
            </Button>
            {isEmptyDb && (
              <Button size="sm" variant="primary" isLoading={seeding} onClick={handleSeed}>
                <Database className="h-3.5 w-3.5" />
                Seed Dev Records
              </Button>
            )}
          </div>
        </div>

        {loading || !overview ? (
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {[1, 2, 3, 4, 5, 6].map((i) => (
              <RoundedCard key={i} className="p-5">
                <Skeleton className="h-3 w-28" />
                <Skeleton className="mt-3 h-8 w-20" />
                <Skeleton className="mt-3 h-3 w-36" />
              </RoundedCard>
            ))}
          </div>
        ) : isEmptyDb ? (
          <EmptyState
            title="No conversation records in database yet"
            description="Seed realistic multi-team development conversations (with real QA evaluations) or run live sessions in the Customer Simulator & Agent Workspace."
            action={
              <div className="flex flex-wrap justify-center gap-2">
                <Button variant="primary" isLoading={seeding} onClick={handleSeed}>
                  <Database className="h-4 w-4" />
                  Seed Dev Conversations
                </Button>
                <Link
                  href="/simulator"
                  className="inline-flex items-center gap-1.5 rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] px-4 py-2 text-sm font-medium text-[var(--pd-text-primary)]"
                >
                  Open Simulator
                </Link>
              </div>
            }
          />
        ) : (
          <>
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
              <StatCard
                label="Total Conversations"
                value={overview.total_conversations}
                meta={`${overview.awaiting_review} awaiting manager review`}
                icon={<MessageSquareText className="h-5 w-5 stroke-[1.75]" />}
              />
              <StatCard
                label="Evaluated Conversations"
                value={overview.evaluated_conversations}
                meta="Completed automated QA pipelines"
                icon={<ClipboardCheck className="h-5 w-5 stroke-[1.75]" />}
              />
              <StatCard
                label="Average QA Score"
                value={
                  overview.average_qa_score !== null
                    ? `${overview.average_qa_score.toFixed(1)}%`
                    : "—"
                }
                meta="Weighted 0–100 rubric score"
                icon={<CheckCircle2 className="h-5 w-5 stroke-[1.75]" />}
              />
              <StatCard
                label="Compliance Violations"
                value={overview.compliance_violations}
                meta="Deterministic rule engine flags"
                icon={<AlertTriangle className="h-5 w-5 stroke-[1.75]" />}
              />
              <StatCard
                label="Low-Resolution Rate"
                value={`${overview.low_resolution_rate.toFixed(1)}%`}
                meta="Unresolved, escalated, or low resolution score"
                icon={<TrendingDown className="h-5 w-5 stroke-[1.75]" />}
              />
              <StatCard
                label="High-Risk Conversations"
                value={overview.high_risk_conversations}
                meta="Critical/high risk, score < 75%, or multi-flagged"
                icon={<Flame className="h-5 w-5 stroke-[1.75]" />}
              />
            </div>

            <div className="grid gap-5 lg:grid-cols-3">
              <RoundedCard>
                <CardHeader
                  title="QA Score Trend"
                  description="Average evaluation score over time"
                />
                <CardBody>
                  <MonochromeLineChart data={overview.qa_score_trend} />
                </CardBody>
              </RoundedCard>

              <RoundedCard>
                <CardHeader
                  title="Compliance & FCR Trends"
                  description="Daily compliance pass rate vs. first-contact resolution"
                />
                <CardBody>
                  <MonochromeDualTrendChart
                    labelA="Compliance %"
                    labelB="FCR %"
                    seriesA={overview.compliance_trend.map((t) => ({
                      label: t.label,
                      value: t.compliance_rate,
                    }))}
                    seriesB={overview.fcr_trend.map((t) => ({
                      label: t.label,
                      value: t.fcr_rate,
                    }))}
                  />
                </CardBody>
              </RoundedCard>

              <RoundedCard>
                <CardHeader
                  title="Conversation Sentiment"
                  description="Distribution across persisted tickets"
                />
                <CardBody>
                  <MonochromeSentimentChart
                    positive={overview.sentiment_breakdown.positive}
                    neutral={overview.sentiment_breakdown.neutral}
                    negative={overview.sentiment_breakdown.negative}
                  />
                </CardBody>
              </RoundedCard>
            </div>

            <div className="grid gap-5 lg:grid-cols-2">
              <RoundedCard>
                <CardHeader
                  title="Agent Performance Trends"
                  description="Average QA score and handled volume by agent"
                />
                <CardBody>
                  <MonochromeBarChart
                    data={overview.agent_performance.map((a) => ({
                      label: a.agent_name,
                      value: a.qa_score,
                      subtitle: `${a.conversations} tickets`,
                    }))}
                  />
                </CardBody>
              </RoundedCard>

              <RoundedCard>
                <CardHeader
                  title="Bottom 10% & Auto-Flagged Priority Queue"
                  description="Highest-risk conversations prioritized for manager review"
                  action={
                    <Link
                      href="/qa"
                      className="inline-flex items-center gap-1 text-xs font-semibold text-[var(--pd-text-primary)] hover:underline"
                    >
                      Open Full Queue
                      <ArrowRight className="h-3.5 w-3.5" />
                    </Link>
                  }
                />
                <CardBody className="space-y-2.5">
                  {overview.priority_tickets.length === 0 ? (
                    <p className="text-xs text-[var(--pd-text-secondary)]">
                      No priority flagged conversations.
                    </p>
                  ) : (
                    overview.priority_tickets.map((item) => (
                      <Link
                        key={item.conversation_id}
                        href={`/qa?q=${encodeURIComponent(item.customer_id)}`}
                        className="flex items-center justify-between gap-3 rounded-[14px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] px-3.5 py-2.5 transition-colors hover:bg-[#e1dfdf]"
                      >
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="font-mono text-xs font-semibold text-[var(--pd-text-primary)]">
                              {item.ticket_id}
                            </span>
                            {item.is_bottom_decile && (
                              <Badge tone="danger">Bottom 10%</Badge>
                            )}
                            <span className="text-xs text-[var(--pd-text-secondary)]">
                              {item.agent_name}
                            </span>
                          </div>
                          <p className="mt-1 truncate text-[11px] text-[var(--pd-text-secondary)]">
                            Flags: {item.auto_flags.join(", ") || "none"}
                          </p>
                        </div>
                        <QAScoreIndicator score={item.overall_score} />
                      </Link>
                    ))
                  )}
                </CardBody>
              </RoundedCard>
            </div>
          </>
        )}
      </div>
    </AppShell>
  );
}
