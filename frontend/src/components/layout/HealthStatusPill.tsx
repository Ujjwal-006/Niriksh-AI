"use client";

import React, { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { api } from "@/lib/api";
import type { HealthResponse } from "@/types";

export function HealthStatusPill({
  onHealthUpdate,
}: {
  onHealthUpdate?: (health: HealthResponse | null, error: string | null) => void;
}) {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [checking, setChecking] = useState(true);

  const check = useCallback(async () => {
    setChecking(true);
    try {
      const data = await api.getHealth();
      setHealth(data);
      setError(null);
      onHealthUpdate?.(data, null);
    } catch (err) {
      const message =
        err instanceof Error ? err.message : "Backend connection error";
      setHealth(null);
      setError(message);
      onHealthUpdate?.(null, message);
    } finally {
      setChecking(false);
    }
  }, [onHealthUpdate]);

  useEffect(() => {
    void check();
  }, [check]);

  if (checking && !health && !error) {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--pd-border)] bg-[var(--pd-input-bg)] px-3 py-1 text-[11px] font-medium text-[var(--pd-text-secondary)]">
        <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-[var(--pd-neutral)]" />
        Checking API...
      </span>
    );
  }

  if (error || !health) {
    return (
      <button
        type="button"
        onClick={() => void check()}
        title={error || "Retry health check"}
        className="inline-flex items-center gap-1.5 rounded-full border border-[var(--pd-danger)]/35 bg-[var(--pd-danger)]/10 px-3 py-1 text-[11px] font-medium text-[var(--pd-danger)]"
      >
        <span className="h-1.5 w-1.5 rounded-full bg-[var(--pd-danger)]" />
        API Offline
        <RefreshCw className="h-3 w-3" />
      </button>
    );
  }

  const label =
    health.status === "ok"
      ? "API · DB · Redis OK"
      : health.database.connected
        ? "API · DB OK (Redis Degraded)"
        : "API Degraded";

  return (
    <button
      type="button"
      onClick={() => void check()}
      title="Refresh backend connectivity status"
      className="inline-flex items-center gap-1.5 rounded-full border border-[var(--pd-border)] bg-[var(--pd-surface-white)] px-3 py-1 text-[11px] font-medium text-[var(--pd-text-primary)] transition-colors hover:bg-[var(--pd-input-bg)]"
    >
      <span
        className={`h-1.5 w-1.5 rounded-full ${
          health.status === "ok" ? "bg-[var(--pd-primary)]" : "bg-[var(--pd-neutral)]"
        }`}
      />
      {label}
      <RefreshCw className={`h-3 w-3 text-[var(--pd-neutral)] ${checking ? "animate-spin" : ""}`} />
    </button>
  );
}
