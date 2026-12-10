"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Database,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { useAuth } from "@/contexts/AuthContext";
import { api, ApiError } from "@/lib/api";
import type {
  AuditLogItem,
  DatabaseBackupItem,
  OpsJobsResponse,
  OpsMetricsResponse,
  WorkspaceSettingsResponse,
} from "@/types";
import { AppShell } from "@/components/layout/AppShell";
import {
  Alert,
  Badge,
  Button,
  CardBody,
  CardHeader,
  EmptyState,
  LoadingState,
  RoundedCard,
  Select,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeaderCell,
  TableRow,
  TextInput,
  Toggle,
  useToast,
} from "@/components/ui";

export default function SettingsPage() {
  const { user, token } = useAuth();
  const { pushToast } = useToast();

  const isPrivileged = user?.role === "manager" || user?.role === "admin";

  const [displayName, setDisplayName] = useState(user?.name || "");
  const [llmProvider, setLlmProvider] = useState("auto");
  const [sttProvider, setSttProvider] = useState("auto");
  const [notifyEscalations, setNotifyEscalations] = useState(true);
  const [notifyQaFlags, setNotifyQaFlags] = useState(true);
  const [mfaEnforced, setMfaEnforced] = useState(false);
  const [ragThreshold, setRagThreshold] = useState("0.36");

  const [secretsStatus, setSecretsStatus] =
    useState<WorkspaceSettingsResponse["secrets_status"] | null>(null);
  const [opsMetrics, setOpsMetrics] = useState<OpsMetricsResponse | null>(null);
  const [opsJobs, setOpsJobs] = useState<OpsJobsResponse | null>(null);
  const [auditLogs, setAuditLogs] = useState<AuditLogItem[]>([]);
  const [backups, setBackups] = useState<DatabaseBackupItem[]>([]);
  const [backupDir, setBackupDir] = useState<string>("./backups");

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [backingUp, setBackingUp] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    try {
      const settingsRes = await api.getSettings(token);
      setLlmProvider(settingsRes.config.llm_provider);
      setSttProvider(settingsRes.config.stt_provider);
      setNotifyEscalations(settingsRes.config.notify_escalations);
      setNotifyQaFlags(settingsRes.config.notify_qa_flags);
      setMfaEnforced(settingsRes.config.mfa_enforced);
      setRagThreshold(String(settingsRes.config.rag_confidence_threshold));
      setSecretsStatus(settingsRes.secrets_status);

      if (isPrivileged) {
        const [metricsRes, jobsRes, auditRes, backupsRes] = await Promise.all([
          api.getOpsMetrics(token),
          api.getOpsJobs(token, 15),
          api.getAuditLogs(token, 20, 0),
          api.listBackups(token),
        ]);
        setOpsMetrics(metricsRes);
        setOpsJobs(jobsRes);
        setAuditLogs(auditRes.items);
        setBackups(backupsRes.backups);
        setBackupDir(backupsRes.backup_dir);
      }
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load settings");
    } finally {
      setLoading(false);
    }
  }, [token, isPrivileged]);

  useEffect(() => {
    setDisplayName(user?.name || "");
    void loadAll();
  }, [user?.name, loadAll]);

  const handleSaveConfig = async () => {
    if (!token || !isPrivileged) {
      pushToast({
        title: "Read-only configuration",
        description: "Manager or Admin role is required to persist global settings.",
      });
      return;
    }
    setSaving(true);
    try {
      const updated = await api.updateSettings(token, {
        llm_provider: llmProvider,
        stt_provider: sttProvider,
        notify_escalations: notifyEscalations,
        notify_qa_flags: notifyQaFlags,
        mfa_enforced: mfaEnforced,
        rag_confidence_threshold: Number(ragThreshold) || 0.36,
      });
      setSecretsStatus(updated.secrets_status);
      pushToast({
        title: "Workspace configuration saved",
        description: "Persisted to system_settings and logged in audit trail.",
      });
      void loadAll();
    } catch (err) {
      pushToast({
        title: "Save failed",
        description: err instanceof ApiError ? err.detail : "Unable to update settings",
      });
    } finally {
      setSaving(false);
    }
  };

  const handleCreateBackup = async () => {
    if (!token || !isPrivileged) return;
    setBackingUp(true);
    try {
      const created = await api.createBackup(token);
      pushToast({
        title: "Database backup verified",
        description: `${created.filename} (${created.size_bytes} bytes)`,
      });
      void loadAll();
    } catch (err) {
      pushToast({
        title: "Backup failed",
        description: err instanceof ApiError ? err.detail : "Unable to run database backup",
      });
    } finally {
      setBackingUp(false);
    }
  };

  return (
    <AppShell title="Settings & Production Hardening" breadcrumbs={["Settings"]}>
      <div className="space-y-5">
        {error && <Alert tone="error">{error}</Alert>}

        {loading ? (
          <LoadingState label="Loading workspace settings and operations telemetry..." />
        ) : (
          <>
            <div className="grid gap-5 lg:grid-cols-2">
              <RoundedCard>
                <CardHeader
                  title="Profile & Identity"
                  description="Authenticated Niriksh AI user and RBAC clearance"
                />
                <CardBody className="space-y-3 text-xs">
                  <TextInput
                    label="Display Name"
                    value={displayName}
                    onChange={(e) => setDisplayName(e.target.value)}
                    disabled
                  />
                  <TextInput label="Email" value={user?.email || ""} disabled />
                  <div className="grid grid-cols-2 gap-3 pt-1">
                    <div className="flex items-center justify-between rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] px-3 py-2.5">
                      <span className="text-[var(--pd-text-secondary)]">Role</span>
                      <Badge tone="success" className="uppercase">
                        {user?.role || "agent"}
                      </Badge>
                    </div>
                    <div className="flex items-center justify-between rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] px-3 py-2.5">
                      <span className="text-[var(--pd-text-secondary)]">Account</span>
                      <Badge tone="info">{user?.is_active ? "Active" : "Inactive"}</Badge>
                    </div>
                  </div>
                </CardBody>
              </RoundedCard>

              <RoundedCard>
                <CardHeader
                  title="AI, Voice STT & Security Configuration"
                  description="Persisted to PostgreSQL/SQLite system_settings with audit logging"
                  action={
                    <Badge tone="info">
                      {isPrivileged ? "Manager/Admin Editable" : "Read Only"}
                    </Badge>
                  }
                />
                <CardBody className="space-y-3">
                  <div className="grid gap-3 sm:grid-cols-2">
                    <Select
                      label="LLM Provider Adapter"
                      value={llmProvider}
                      disabled={!isPrivileged}
                      onChange={(e) => setLlmProvider(e.target.value)}
                      options={[
                        { value: "auto", label: "Auto (Configured Key or Fallback)" },
                        { value: "openai", label: "OpenAI" },
                        { value: "gemini", label: "Google Gemini" },
                        { value: "dev_fallback", label: "Explicit Dev Fallback" },
                      ]}
                    />
                    <Select
                      label="Voice STT Engine"
                      value={sttProvider}
                      disabled={!isPrivileged}
                      onChange={(e) => setSttProvider(e.target.value)}
                      options={[
                        { value: "auto", label: "Auto (Gnani / Deepgram / Fallback)" },
                        { value: "gnani", label: "Gnani.ai Multilingual (Prisma v3)" },
                        { value: "deepgram", label: "Deepgram Nova-2 Streaming" },
                        { value: "openai_whisper", label: "OpenAI Whisper" },
                        { value: "dev_fallback", label: "Explicit Dev Fallback" },
                      ]}
                    />
                  </div>
                  <TextInput
                    label="RAG Confidence Suppression Threshold (0.0 - 1.0)"
                    value={ragThreshold}
                    disabled={!isPrivileged}
                    onChange={(e) => setRagThreshold(e.target.value)}
                  />
                  <div className="grid gap-2 sm:grid-cols-3">
                    <Toggle
                      label="Escalations"
                      checked={notifyEscalations}
                      onChange={setNotifyEscalations}
                    />
                    <Toggle
                      label="QA Alerts"
                      checked={notifyQaFlags}
                      onChange={setNotifyQaFlags}
                    />
                    <Toggle
                      label="MFA Policy"
                      checked={mfaEnforced}
                      onChange={setMfaEnforced}
                    />
                  </div>
                  {isPrivileged && (
                    <div className="flex justify-end pt-1">
                      <Button
                        variant="primary"
                        size="sm"
                        isLoading={saving}
                        onClick={() => void handleSaveConfig()}
                      >
                        Persist Configuration
                      </Button>
                    </div>
                  )}
                </CardBody>
              </RoundedCard>
            </div>

            {secretsStatus && (
              <RoundedCard>
                <CardHeader
                  title="Secrets & Environment Readiness"
                  description="Masked configuration flags (raw keys are never exposed over API)"
                  action={<ShieldCheck className="h-4 w-4 text-[var(--pd-text-primary)]" />}
                />
                <CardBody className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
                  {[
                    { label: "Strong JWT Secret", ok: secretsStatus.secret_key_configured },
                    { label: "Gnani Voice Key", ok: Boolean(secretsStatus.gnani_configured) },
                    { label: "Deepgram STT Key", ok: secretsStatus.deepgram_configured },
                    { label: "OpenAI Key", ok: secretsStatus.openai_configured },
                    { label: "Gemini Key", ok: secretsStatus.gemini_configured },
                    {
                      label: "Self-Assign Roles",
                      ok: !secretsStatus.allow_role_self_assign,
                      invertLabel: secretsStatus.allow_role_self_assign ? "Dev Open" : "Locked",
                    },
                  ].map((item) => (
                    <div
                      key={item.label}
                      className="rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] p-3 text-xs"
                    >
                      <p className="text-[var(--pd-text-secondary)]">{item.label}</p>
                      <div className="mt-1.5">
                        <Badge tone={item.ok ? "success" : "warning"}>
                          {item.invertLabel || (item.ok ? "Configured" : "Fallback / Unset")}
                        </Badge>
                      </div>
                    </div>
                  ))}
                </CardBody>
              </RoundedCard>
            )}

            {isPrivileged && (
              <>
                <div className="grid gap-5 lg:grid-cols-2">
                  <RoundedCard>
                    <CardHeader
                      title="API Latency & Rate-Limiting Telemetry"
                      description={
                        opsMetrics
                          ? `Requests: ${opsMetrics.total_requests} · Global p95: ${opsMetrics.global_p95_latency_ms}ms · Rate limiter: ${opsMetrics.rate_limiter_backend}`
                          : "Live endpoint latency monitoring"
                      }
                      action={
                        <Button
                          size="sm"
                          variant="secondary"
                          onClick={() => void loadAll()}
                        >
                          <RefreshCw className="h-3.5 w-3.5" />
                          Refresh
                        </Button>
                      }
                    />
                    <CardBody className="p-0">
                      {!opsMetrics || opsMetrics.endpoints.length === 0 ? (
                        <EmptyState
                          title="No API metrics recorded yet"
                          description="Send requests to populate per-route latency percentiles."
                        />
                      ) : (
                        <Table>
                          <TableHead>
                            <tr>
                              <TableHeaderCell>Endpoint</TableHeaderCell>
                              <TableHeaderCell>Hits</TableHeaderCell>
                              <TableHeaderCell>p50</TableHeaderCell>
                              <TableHeaderCell>p95</TableHeaderCell>
                            </tr>
                          </TableHead>
                          <TableBody>
                            {opsMetrics.endpoints.slice(0, 8).map((ep) => (
                              <TableRow key={ep.route}>
                                <TableCell className="font-mono text-[11px]">
                                  {ep.route}
                                </TableCell>
                                <TableCell>{ep.requests}</TableCell>
                                <TableCell className="font-mono text-xs">
                                  {ep.p50_latency_ms}ms
                                </TableCell>
                                <TableCell className="font-mono text-xs">
                                  {ep.p95_latency_ms}ms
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
                      title="Database Backups & QA Job Queue"
                      description={`Backup directory: ${backupDir}`}
                      action={
                        <Button
                          size="sm"
                          variant="primary"
                          isLoading={backingUp}
                          onClick={() => void handleCreateBackup()}
                        >
                          <Database className="h-3.5 w-3.5" />
                          Create Atomic Backup
                        </Button>
                      }
                    />
                    <CardBody className="space-y-4">
                      {opsJobs && (
                        <div className="grid grid-cols-5 gap-2 text-center text-xs">
                          {(
                            [
                              ["Queued", opsJobs.counts.queued],
                              ["Running", opsJobs.counts.processing],
                              ["Done", opsJobs.counts.completed],
                              ["Retry", opsJobs.counts.retrying],
                              ["Failed", opsJobs.counts.failed],
                            ] as const
                          ).map(([label, val]) => (
                            <div
                              key={label}
                              className="rounded-[10px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] py-2"
                            >
                              <p className="text-[10px] text-[var(--pd-text-secondary)]">
                                {label}
                              </p>
                              <p className="font-mono text-sm font-semibold text-[var(--pd-text-primary)]">
                                {val}
                              </p>
                            </div>
                          ))}
                        </div>
                      )}

                      {backups.length === 0 ? (
                        <p className="text-xs text-[var(--pd-text-secondary)]">
                          No backups created yet. Click Create Atomic Backup to capture a SHA-256 verified snapshot.
                        </p>
                      ) : (
                        <div className="space-y-2">
                          {backups.slice(0, 5).map((bk) => (
                            <div
                              key={bk.filename}
                              className="flex items-center justify-between rounded-[10px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] px-3 py-2 text-xs"
                            >
                              <div>
                                <p className="font-mono font-medium text-[var(--pd-text-primary)]">
                                  {bk.filename}
                                </p>
                                <p className="font-mono text-[10px] text-[var(--pd-text-secondary)]">
                                  SHA256: {bk.sha256.slice(0, 16)}... · {bk.size_bytes} bytes
                                </p>
                              </div>
                              <Badge tone="success">{bk.status}</Badge>
                            </div>
                          ))}
                        </div>
                      )}
                    </CardBody>
                  </RoundedCard>
                </div>

                <RoundedCard>
                  <CardHeader
                    title="Security & Operations Audit Log"
                    description="Immutable trail of authentication, RBAC changes, KB uploads, QA score overrides, and database backups"
                    action={<ShieldAlert className="h-4 w-4 text-[var(--pd-text-secondary)]" />}
                  />
                  <CardBody className="p-0">
                    {auditLogs.length === 0 ? (
                      <EmptyState
                        title="No audit events recorded yet"
                        description="Security-sensitive operations appear here automatically."
                      />
                    ) : (
                      <Table>
                        <TableHead>
                          <tr>
                            <TableHeaderCell>Timestamp</TableHeaderCell>
                            <TableHeaderCell>Actor</TableHeaderCell>
                            <TableHeaderCell>Action</TableHeaderCell>
                            <TableHeaderCell>Resource</TableHeaderCell>
                            <TableHeaderCell>Status</TableHeaderCell>
                          </tr>
                        </TableHead>
                        <TableBody>
                          {auditLogs.map((log) => (
                            <TableRow key={log.id}>
                              <TableCell className="font-mono text-[11px] text-[var(--pd-text-secondary)]">
                                {new Date(log.created_at).toLocaleString()}
                              </TableCell>
                              <TableCell className="text-xs">
                                {log.actor_email || "anonymous"}{" "}
                                {log.actor_role && (
                                  <span className="text-[var(--pd-text-secondary)]">
                                    ({log.actor_role})
                                  </span>
                                )}
                              </TableCell>
                              <TableCell className="font-mono text-xs">
                                {log.action}
                              </TableCell>
                              <TableCell className="text-xs text-[var(--pd-text-secondary)]">
                                {log.resource_type}
                                {log.resource_id ? ` · ${log.resource_id.slice(0, 12)}` : ""}
                              </TableCell>
                              <TableCell>
                                <Badge
                                  tone={
                                    log.status === "success"
                                      ? "success"
                                      : log.status === "denied" || log.status === "rejected"
                                        ? "danger"
                                        : "warning"
                                  }
                                >
                                  {log.status}
                                </Badge>
                              </TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    )}
                  </CardBody>
                </RoundedCard>
              </>
            )}
          </>
        )}
      </div>
    </AppShell>
  );
}
