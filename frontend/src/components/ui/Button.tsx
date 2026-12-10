"use client";

import React from "react";

export type ButtonVariant =
  | "primary"
  | "secondary"
  | "inverted"
  | "outlined"
  | "destructive";

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: "sm" | "md" | "lg";
  isLoading?: boolean;
}

const variantClasses: Record<ButtonVariant, string> = {
  primary:
    "bg-[var(--pd-primary)] text-white hover:bg-[#262626] border border-[var(--pd-primary)]",
  secondary:
    "bg-[var(--pd-input-bg)] text-[var(--pd-text-primary)] hover:bg-[#dcd9d9] border border-[var(--pd-border)]",
  inverted:
    "bg-[var(--pd-tertiary)] text-white hover:bg-[#262422] border border-[var(--pd-tertiary)]",
  outlined:
    "bg-transparent text-[var(--pd-text-primary)] hover:bg-[var(--pd-input-bg)] border border-[var(--pd-primary)]",
  destructive:
    "bg-[var(--pd-danger)] text-white hover:bg-[#991b1b] border border-[var(--pd-danger)]",
};

const sizeClasses: Record<NonNullable<ButtonProps["size"]>, string> = {
  sm: "px-3.5 py-1.5 text-xs",
  md: "px-4.5 py-2.5 text-sm",
  lg: "px-6 py-3 text-sm",
};

export function Button({
  children,
  variant = "primary",
  size = "md",
  isLoading = false,
  disabled,
  className = "",
  ...props
}: ButtonProps) {
  return (
    <button
      disabled={disabled || isLoading}
      className={`inline-flex items-center justify-center gap-2 rounded-[12px] font-medium tracking-[-0.01em] transition-colors focus:outline-none focus:ring-2 focus:ring-[var(--pd-primary)]/25 disabled:cursor-not-allowed disabled:opacity-50 ${variantClasses[variant]} ${sizeClasses[size]} ${className}`}
      {...props}
    >
      {isLoading && (
        <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-current border-t-transparent" />
      )}
      {children}
    </button>
  );
}

interface IconButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  label: string;
  variant?: "secondary" | "outlined" | "primary";
}

export function IconButton({
  children,
  label,
  variant = "secondary",
  className = "",
  ...props
}: IconButtonProps) {
  const styles =
    variant === "primary"
      ? "bg-[var(--pd-primary)] text-white hover:bg-[#262626]"
      : variant === "outlined"
        ? "border border-[var(--pd-border)] bg-transparent text-[var(--pd-text-primary)] hover:bg-[var(--pd-input-bg)]"
        : "bg-[var(--pd-input-bg)] text-[var(--pd-text-primary)] hover:bg-[#dcd9d9] border border-[var(--pd-border)]";

  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      className={`inline-flex h-9 w-9 items-center justify-center rounded-[12px] transition-colors focus:outline-none focus:ring-2 focus:ring-[var(--pd-primary)]/25 disabled:opacity-50 ${styles} ${className}`}
      {...props}
    >
      {children}
    </button>
  );
}
