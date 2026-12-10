import React from "react";

interface CardProps {
  children: React.ReactNode;
  className?: string;
}

export function RoundedCard({ children, className = "" }: CardProps) {
  return (
    <div
      className={`rounded-[20px] border border-[var(--pd-border)] bg-[var(--pd-card-bg)] ${className}`}
    >
      {children}
    </div>
  );
}

export const Card = RoundedCard;

export function CardHeader({
  title,
  description,
  action,
}: {
  title: string;
  description?: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex items-start justify-between gap-4 border-b border-[var(--pd-border)] px-6 py-4">
      <div>
        <h2 className="text-[17px] font-semibold tracking-[-0.01em] text-[var(--pd-text-primary)]">
          {title}
        </h2>
        {description && (
          <p className="mt-0.5 text-xs text-[var(--pd-text-secondary)]">{description}</p>
        )}
      </div>
      {action}
    </div>
  );
}

export function CardBody({
  children,
  className = "",
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return <div className={`p-6 ${className}`}>{children}</div>;
}

export function StatCard({
  label,
  value,
  meta,
  icon,
}: {
  label: string;
  value: string | number;
  meta?: string;
  icon?: React.ReactNode;
}) {
  return (
    <RoundedCard className="p-5">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-xs font-medium text-[var(--pd-text-secondary)]">{label}</p>
          <p className="mt-2 text-[28px] font-semibold leading-none tracking-[-0.02em] text-[var(--pd-text-primary)]">
            {value}
          </p>
          {meta && (
            <p className="mt-2 text-[11px] font-medium text-[var(--pd-text-secondary)]">
              {meta}
            </p>
          )}
        </div>
        {icon && (
          <div className="flex h-10 w-10 items-center justify-center rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] text-[var(--pd-primary)]">
            {icon}
          </div>
        )}
      </div>
    </RoundedCard>
  );
}
