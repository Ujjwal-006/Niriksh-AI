"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Award,
  CheckCircle2,
  Download,
  MessageSquareText,
  ShieldCheck,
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
  LoadingState,
  QAScoreIndicator,
  RoundedCard,
  StatCard,
  StatusIndicator,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeaderCell,
  TableRow,
  useToast,
} from "@/components/ui";
import {
  MonochromeBarChart,
  MonochromeDualTrendChart,
  MonochromeLineChart,
  MonochromeSentimentChart,
} from "@/components/dashboard/MonochromeCharts";

export default function AnalyticsPage() {
  const { token } = useAuth();
  const { pushToast } = useToast();
  const [radar, setRadar] = useState<DashboardOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    try {
      const data = await api.getAnalyticsRadar(token);
      setRadar(data);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load analytics");
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleExport = async (format: "csv" | "json") => {
    if (!token) return;
    try {
      await api.downloadQAReport(token, format);
      pushToast({ title: `Exported ${format.toUpperCase()} analytics report` });
    } catch (err) {
      pushToast({
        title: "Export failed",
        description: err instanceof ApiError ? err.detail : "Error",
        tone: "danger",
      });
    }
  };

  const leaderboard = radar?.agent_leaderboard || [];
  const teams = radar?.team_performance || [];
  const gaps = radar?.knowledge_gap_summary;

  return (
    <AppShell title="QA Analytics & Trends" breadcrumbs={["Analytics"]}>
      <div className="space-y-5">
        {error && <Alert tone="error">{error}</Alert>}

        <div className="flex flex-wrap items-center justify-between gap-3">
          <Badge tone="success">Live Database Analytics</Badge>
          <div className="flex gap-2">
            <Button size="sm" variant="secondary" onClick={() => void handleExport("csv")}>
              <Download className="h-3.5 w-3.5" />
              Export CSV
            </Button>
            <Button size="sm" variant="secondary" onClick={() => void handleExport("json")}>
              <Download className="h-3.5 w-3.5" />
              Export JSON
            </Button>
          </div>
        </div>

        {loading || !radar ? (
          <LoadingState label="Computing QA & Agent analytics from database..." />
        ) : (
          <>
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <StatCard
                label="Average QA Score"
                value={
                  radar.average_qa_score !== null
                    ? `${radar.average_qa_score.toFixed(1)}%`
                    : "—"
                }
                meta={`${radar.evaluated_conversations} evaluated`}
                icon={<Award className="h-5 w-5 stroke-[1.75]" />}
              />
              <StatCard
                label="Compliance Violations"
                value={radar.compliance_violations}
                meta={`${radar.high_risk_conversations} high-risk tickets`}
                icon={<ShieldCheck className="h-5 w-5 stroke-[1.75]" />}
              />
              <StatCard
                label="Low-Resolution Rate"
                value={`${radar.low_resolution_rate.toFixed(1)}%`}
                meta="Escalated / unresolved / low resolution"
                icon={<CheckCircle2 className="h-5 w-5 stroke-[1.75]" />}
              />
              <StatCard
                label="Open Knowledge Gaps"
                value={gaps?.open_gaps ?? 0}
                meta={`${gaps?.total_occurrences ?? 0} total suppressed queries`}
                icon={<MessageSquareText className="h-5 w-5 stroke-[1.75]" />}
              />
            </div>

            <div className="grid gap-5 lg:grid-cols-3">
              <RoundedCard>
                <CardHeader title="QA Score Trends" description="Daily average QA score" />
                <CardBody>
                  <MonochromeLineChart data={radar.qa_score_trend} />
                </CardBody>
              </RoundedCard>

              <RoundedCard>
                <CardHeader
                  title="Compliance & First-Contact Resolution"
                  description="Compliance pass rate % vs. FCR %"
                />
                <CardBody>
                  <MonochromeDualTrendChart
                    labelA="Compliance %"
                    labelB="FCR %"
                    seriesA={radar.compliance_trend.map((c) => ({
                      label: c.label,
                      value: c.compliance_rate,
                    }))}
                    seriesB={radar.fcr_trend.map((f) => ({
                      label: f.label,
                      value: f.fcr_rate,
                    }))}
                  />
                </CardBody>
              </RoundedCard>

              <RoundedCard>
                <CardHeader
                  title="Sentiment Distribution"
                  description="Across all scoped conversations"
                />
                <CardBody>
                  <MonochromeSentimentChart
                    positive={radar.sentiment_breakdown.positive}
                    neutral={radar.sentiment_breakdown.neutral}
                    negative={radar.sentiment_breakdown.negative}
                  />
                </CardBody>
              </RoundedCard>
            </div>

            {/* Agent Leaderboard */}
            <RoundedCard>
              <CardHeader
                title="Agent Leaderboard"
                description="Ranked by average QA score, compliance adherence, and resolution rate"
              />
              <CardBody>
                {leaderboard.length === 0 ? (
                  <EmptyState
                    title="No agent records"
                    description="Seed development records or complete conversations to view the leaderboard."
                  />
                ) : (
                  <div className="grid gap-6 lg:grid-cols-5">
                    <div className="lg:col-span-3">
                      <Table>
                        <TableHead>
                          <TableRow>
                            <TableHeaderCell>Rank / Agent</TableHeaderCell>
                            <TableHeaderCell>Team</TableHeaderCell>
                            <TableHeaderCell>QA Score</TableHeaderCell>
                            <TableHeaderCell>Compliance</TableHeaderCell>
                            <TableHeaderCell>Resolution</TableHeaderCell>
                            <TableHeaderCell>Violations</TableHeaderCell>
                            <TableHeaderCell>Tickets</TableHeaderCell>
                          </TableRow>
                        </TableHead>
                        <TableBody>
                          {leaderboard.map((a, idx) => (
                            <TableRow key={a.agent_id}>
                              <TableCell className="font-medium">
                                #{idx + 1} · {a.agent_name}
                              </TableCell>
                              <TableCell className="text-xs text-[var(--pd-text-secondary)]">
                                {a.team_name}
                              </TableCell>
                              <TableCell>
                                <QAScoreIndicator score={a.qa_score} />
                              </TableCell>
                              <TableCell className="tabular-nums text-xs">
                                {a.compliance_rate !== null ? `${a.compliance_rate}%` : "—"}
                              </TableCell>
                              <TableCell className="tabular-nums text-xs">
                                {a.resolution_rate !== null ? `${a.resolution_rate}%` : "—"}
                              </TableCell>
                              <TableCell className="tabular-nums text-xs">
                                {a.violation_count}
                              </TableCell>
                              <TableCell className="tabular-nums text-xs">
                                {a.conversation_count}
                              </TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    </div>
                    <div className="lg:col-span-2">
                      <p className="mb-3 text-xs font-semibold uppercase tracking-wider text-[var(--pd-text-secondary)]">
                        QA Score Comparison
                      </p>
                      <MonochromeBarChart
                        data={leaderboard.map((a) => ({
                          label: a.agent_name,
                          value: a.qa_score ?? 0,
                          subtitle: `${a.conversation_count} tickets`,
                        }))}
                      />
                    </div>
                  </div>
                )}
              </CardBody>
            </RoundedCard>

            {/* Team Performance & Knowledge Gap Reports */}
            <div className="grid gap-5 lg:grid-cols-2">
              <RoundedCard>
                <CardHeader
                  title="Team Performance"
                  description="Aggregated QA, compliance, and resolution metrics by team"
                />
                <CardBody>
                  {teams.length === 0 ? (
                    <EmptyState title="No team data" description="Assign agents to teams to view team rollups." />
                  ) : (
                    <Table>
                      <TableHead>
                        <TableRow>
                          <TableHeaderCell>Team</TableHeaderCell>
                          <TableHeaderCell>Agents</TableHeaderCell>
                          <TableHeaderCell>Avg QA</TableHeaderCell>
                          <TableHeaderCell>Compliance</TableHeaderCell>
                          <TableHeaderCell>Violations</TableHeaderCell>
                        </TableRow>
                      </TableHead>
                      <TableBody>
                        {teams.map((t) => (
                          <TableRow key={t.team_name}>
                            <TableCell className="font-medium">{t.team_name}</TableCell>
                            <TableCell className="tabular-nums text-xs">{t.agent_count}</TableCell>
                            <TableCell>
                              <QAScoreIndicator score={t.avg_qa_score} />
                            </TableCell>
                            <TableCell className="tabular-nums text-xs">
                              {t.compliance_rate !== null ? `${t.compliance_rate}%` : "—"}
                            </TableCell>
                            <TableCell className="tabular-nums text-xs">{t.violation_count}</TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  )}
                </CardBody>
              </RoundedCard>

              <RoundedCard>
                <CardHeader
                  title="Knowledge Gap Reports"
                  description="Frequent low-confidence or unsupported queries logged by RAG"
                  action={<AlertTriangle className="h-4 w-4 text-[var(--pd-neutral)]" />}
                />
                <CardBody>
                  {!gaps || gaps.top_gaps.length === 0 ? (
                    <EmptyState
                      title="No knowledge gaps logged"
                      description="Unsupported RAG queries appear here automatically."
                    />
                  ) : (
                    <Table>
                      <TableHead>
                        <TableRow>
                          <TableHeaderCell>Topic / Query</TableHeaderCell>
                          <TableHeaderCell>Hits</TableHeaderCell>
                          <TableHeaderCell>Conf.</TableHeaderCell>
                          <TableHeaderCell>Status</TableHeaderCell>
                        </TableRow>
                      </TableHead>
                      <TableBody>
                        {gaps.top_gaps.map((g) => (
                          <TableRow key={g.id}>
                            <TableCell className="font-medium text-xs">
                              {g.topic}
                              <span className="block truncate text-[11px] text-[var(--pd-text-secondary)]">
                                {g.sample_query}
                              </span>
                            </TableCell>
                            <TableCell className="tabular-nums text-xs">
                              {g.occurrence_count}
                            </TableCell>
                            <TableCell className="tabular-nums text-xs">
                              {(g.avg_retrieval_confidence * 100).toFixed(0)}%
                            </TableCell>
                            <TableCell>
                              <StatusIndicator status={g.status} />
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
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
