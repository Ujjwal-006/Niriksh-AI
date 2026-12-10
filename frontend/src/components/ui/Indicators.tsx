import React from "react";

export function StatusIndicator({
  status,
}: {
  status: string;
}) {
  const normalized = status.toLowerCase();
  const isDanger = normalized === "escalated" || normalized === "failed";
  const isActive = normalized === "active" || normalized === "indexed" || normalized === "approved" || normalized === "ok";

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-medium capitalize ${
        isDanger
          ? "border-[var(--pd-danger)]/30 bg-[var(--pd-danger)]/10 text-[var(--pd-danger)]"
          : isActive
            ? "border-[var(--pd-primary)] bg-[var(--pd-primary)] text-white"
            : "border-[var(--pd-border)] bg-[var(--pd-input-bg)] text-[var(--pd-text-primary)]"
      }`}
    >
      <span
        className={`h-1.5 w-1.5 rounded-full ${
          isDanger
            ? "bg-[var(--pd-danger)]"
            : isActive
              ? "bg-white"
              : "bg-[var(--pd-neutral)]"
        }`}
      />
      {status.replace(/_/g, " ")}
    </span>
  );
}

export function ComplianceIndicator({
  compliant,
  flagCount = 0,
}: {
  compliant: boolean;
  flagCount?: number;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${
        compliant
          ? "border-[var(--pd-border)] bg-[var(--pd-input-bg)] text-[var(--pd-success)]"
          : "border-[var(--pd-danger)]/30 bg-[var(--pd-danger)]/10 text-[var(--pd-danger)]"
      }`}
    >
      <span
        className={`h-1.5 w-1.5 rounded-full ${
          compliant ? "bg-[var(--pd-success)]" : "bg-[var(--pd-danger)]"
        }`}
      />
      {compliant ? "Compliant" : `${flagCount || 1} Violation${flagCount === 1 ? "" : "s"}`}
    </span>
  );
}

export function QAScoreIndicator({ score }: { score: number | null | undefined }) {
  if (score === null || score === undefined) {
    return (
      <span className="inline-flex items-center rounded-full border border-[var(--pd-border)] bg-[var(--pd-input-bg)] px-2.5 py-0.5 text-[11px] font-medium text-[var(--pd-text-secondary)]">
        Pending
      </span>
    );
  }

  const isLow = score < 70;
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold tabular-nums ${
        isLow
          ? "border-[var(--pd-danger)]/30 bg-[var(--pd-danger)]/10 text-[var(--pd-danger)]"
          : score >= 88
            ? "border-[var(--pd-primary)] bg-[var(--pd-primary)] text-white"
            : "border-[var(--pd-border)] bg-[var(--pd-input-bg)] text-[var(--pd-text-primary)]"
      }`}
    >
      {score.toFixed(1)}%
    </span>
  );
}
