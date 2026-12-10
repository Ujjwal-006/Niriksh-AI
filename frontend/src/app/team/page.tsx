"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Users } from "lucide-react";
import { useAuth } from "@/contexts/AuthContext";
import { api, ApiError } from "@/lib/api";
import type { DashboardOverview, User } from "@/types";
import { AppShell } from "@/components/layout/AppShell";
import {
  Alert,
  Badge,
  CardBody,
  CardHeader,
  EmptyState,
  LoadingState,
  QAScoreIndicator,
  RoundedCard,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeaderCell,
  TableRow,
} from "@/components/ui";

export default function TeamPerformancePage() {
  const { token, hasRole } = useAuth();
  const [radar, setRadar] = useState<DashboardOverview | null>(null);
  const [users, setUsers] = useState<User[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    try {
      const radarData = await api.getAnalyticsRadar(token);
      setRadar(radarData);
      if (hasRole("manager", "admin")) {
        const userList = await api.listUsers(token);
        setUsers(userList);
      }
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load team performance");
    } finally {
      setLoading(false);
    }
  }, [token, hasRole]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const perf = radar?.agent_leaderboard || [];
  const teams = radar?.team_performance || [];

  return (
    <AppShell title="Team Performance" breadcrumbs={["Team Performance"]}>
      <div className="space-y-5">
        {error && <Alert tone="error">{error}</Alert>}

        <RoundedCard>
          <CardHeader
            title="Team Rollups"
            description="Persisted QA, compliance, and resolution rates grouped by support team"
            action={<Users className="h-4 w-4 text-[var(--pd-neutral)]" />}
          />
          <CardBody>
            {loading ? (
              <LoadingState label="Loading team rollups..." />
            ) : teams.length === 0 ? (
              <EmptyState
                title="No team performance records"
                description="Seed development records or assign agents to teams to populate rollups."
              />
            ) : (
              <Table>
                <TableHead>
                  <TableRow>
                    <TableHeaderCell>Team</TableHeaderCell>
                    <TableHeaderCell>Agents</TableHeaderCell>
                    <TableHeaderCell>Conversations</TableHeaderCell>
                    <TableHeaderCell>Avg QA Score</TableHeaderCell>
                    <TableHeaderCell>Compliance Rate</TableHeaderCell>
                    <TableHeaderCell>Resolution Rate</TableHeaderCell>
                    <TableHeaderCell>Violations</TableHeaderCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {teams.map((t) => (
                    <TableRow key={t.team_name}>
                      <TableCell className="font-medium">{t.team_name}</TableCell>
                      <TableCell className="tabular-nums text-xs">{t.agent_count}</TableCell>
                      <TableCell className="tabular-nums text-xs">{t.conversation_count}</TableCell>
                      <TableCell>
                        <QAScoreIndicator score={t.avg_qa_score} />
                      </TableCell>
                      <TableCell className="tabular-nums text-xs">
                        {t.compliance_rate !== null ? `${t.compliance_rate}%` : "—"}
                      </TableCell>
                      <TableCell className="tabular-nums text-xs">
                        {t.resolution_rate !== null ? `${t.resolution_rate}%` : "—"}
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
            title="Agent Roster & Metrics"
            description="Role-scoped individual agent performance"
          />
          <CardBody>
            {loading ? (
              <LoadingState label="Loading agent metrics..." />
            ) : perf.length === 0 ? (
              <EmptyState
                title="No agent records"
                description="Register agents or seed development records to view metrics."
              />
            ) : (
              <Table>
                <TableHead>
                  <TableRow>
                    <TableHeaderCell>Member</TableHeaderCell>
                    <TableHeaderCell>Team</TableHeaderCell>
                    <TableHeaderCell>QA Score</TableHeaderCell>
                    <TableHeaderCell>Compliance</TableHeaderCell>
                    <TableHeaderCell>Conversations</TableHeaderCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {perf.map((member) => (
                    <TableRow key={member.agent_id}>
                      <TableCell className="font-medium">
                        {member.agent_name}
                        <span className="block text-[11px] text-[var(--pd-text-secondary)]">
                          {member.email}
                        </span>
                      </TableCell>
                      <TableCell>{member.team_name}</TableCell>
                      <TableCell>
                        <QAScoreIndicator score={member.qa_score} />
                      </TableCell>
                      <TableCell className="tabular-nums text-xs">
                        {member.compliance_rate !== null
                          ? `${member.compliance_rate}%`
                          : "—"}
                      </TableCell>
                      <TableCell className="tabular-nums text-xs">
                        {member.conversation_count}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardBody>
        </RoundedCard>

        <RoundedCard>
          <CardHeader
            title="RBAC User Directory"
            description="Restricted to Manager and Admin roles by FastAPI RBAC"
          />
          <CardBody>
            {!hasRole("manager", "admin") ? (
              <Alert tone="info" title="Agent Role Scope">
                The directory endpoint `/api/auth/users` is enforced on the backend
                and requires Manager or Admin permissions.
              </Alert>
            ) : users.length === 0 ? (
              <p className="text-xs text-[var(--pd-text-secondary)]">
                No registered users found.
              </p>
            ) : (
              <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
                {users.map((u) => (
                  <div
                    key={u.id}
                    className="flex items-center justify-between rounded-[14px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] px-3.5 py-2.5"
                  >
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-[var(--pd-text-primary)]">
                        {u.name}
                      </p>
                      <p className="truncate text-[11px] text-[var(--pd-text-secondary)]">
                        {u.email}
                      </p>
                    </div>
                    <Badge tone="info" className="uppercase">
                      {u.role}
                    </Badge>
                  </div>
                ))}
              </div>
            )}
          </CardBody>
        </RoundedCard>
      </div>
    </AppShell>
  );
}
