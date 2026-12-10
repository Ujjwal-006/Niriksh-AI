import React from "react";
import { Inbox } from "lucide-react";

export function EmptyState({
  title,
  description,
  action,
  icon,
}: {
  title: string;
  description: string;
  action?: React.ReactNode;
  icon?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-[20px] border border-dashed border-[var(--pd-border)] bg-[var(--pd-card-bg)] px-6 py-12 text-center">
      <div className="mb-3 flex h-11 w-11 items-center justify-center rounded-full border border-[var(--pd-border)] bg-[var(--pd-input-bg)] text-[var(--pd-primary)]">
        {icon || <Inbox className="h-5 w-5" />}
      </div>
      <h3 className="text-base font-semibold text-[var(--pd-text-primary)]">{title}</h3>
      <p className="mt-1 max-w-md text-xs text-[var(--pd-text-secondary)]">
        {description}
      </p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function LoadingState({ label = "Loading..." }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-3 py-12 text-sm text-[var(--pd-text-secondary)]">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-[var(--pd-primary)] border-t-transparent" />
      <span>{label}</span>
    </div>
  );
}

export function Skeleton({ className = "h-4 w-full" }: { className?: string }) {
  return (
    <div
      className={`animate-pulse rounded-[10px] bg-[var(--pd-input-bg)] ${className}`}
    />
  );
}
