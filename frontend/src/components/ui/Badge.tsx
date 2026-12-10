import React from "react";

type BadgeTone = "neutral" | "success" | "warning" | "danger" | "info";

const toneClasses: Record<BadgeTone, string> = {
  neutral:
    "border-[var(--pd-border)] bg-[var(--pd-input-bg)] text-[var(--pd-text-secondary)]",
  success:
    "border-[var(--pd-primary)] bg-[var(--pd-primary)] text-white",
  warning:
    "border-[var(--pd-border)] bg-[var(--pd-surface-white)] text-[var(--pd-text-primary)]",
  danger:
    "border-[var(--pd-danger)]/35 bg-[var(--pd-danger)]/10 text-[var(--pd-danger)]",
  info:
    "border-[var(--pd-border)] bg-[var(--pd-surface-white)] text-[var(--pd-text-primary)]",
};

export function Badge({
  children,
  tone = "neutral",
  className = "",
}: {
  children: React.ReactNode;
  tone?: BadgeTone;
  className?: string;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${toneClasses[tone]} ${className}`}
    >
      {children}
    </span>
  );
}
