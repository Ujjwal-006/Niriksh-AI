import React from "react";

type AlertTone = "info" | "success" | "warning" | "error";

const alertStyles: Record<AlertTone, string> = {
  info: "border-[var(--pd-border)] bg-[var(--pd-input-bg)] text-[var(--pd-text-primary)]",
  success: "border-[var(--pd-primary)]/30 bg-[var(--pd-input-bg)] text-[var(--pd-success)]",
  warning: "border-[var(--pd-border)] bg-[var(--pd-surface-white)] text-[var(--pd-text-primary)]",
  error: "border-[var(--pd-danger)]/40 bg-[var(--pd-danger)]/10 text-[var(--pd-danger)]",
};

export function Alert({
  title,
  children,
  tone = "info",
}: {
  title?: string;
  children: React.ReactNode;
  tone?: AlertTone;
}) {
  return (
    <div className={`rounded-[14px] border px-4 py-3 text-sm ${alertStyles[tone]}`}>
      {title && <p className="font-semibold">{title}</p>}
      <div className={title ? "mt-1 text-xs opacity-90" : "text-xs"}>
        {children}
      </div>
    </div>
  );
}
