"use client";

import React, { useState } from "react";
import { Eye, EyeOff, Search } from "lucide-react";

interface BaseFieldProps {
  label?: string;
  error?: string;
  hint?: string;
}

export function TextInput({
  label,
  error,
  hint,
  id,
  className = "",
  ...props
}: React.InputHTMLAttributes<HTMLInputElement> & BaseFieldProps) {
  const inputId = id || (label ? label.toLowerCase().replace(/\s+/g, "-") : undefined);
  return (
    <div className="space-y-1.5">
      {label && (
        <label
          htmlFor={inputId}
          className="block text-xs font-medium text-[var(--pd-text-primary)]"
        >
          {label}
        </label>
      )}
      <input
        id={inputId}
        className={`w-full rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] px-3.5 py-2.5 text-sm text-[var(--pd-text-primary)] placeholder-[var(--pd-text-secondary)] transition-colors focus:border-[var(--pd-primary)] focus:bg-[var(--pd-surface-white)] focus:outline-none ${className}`}
        {...props}
      />
      {error && <p className="text-xs font-medium text-[var(--pd-danger)]">{error}</p>}
      {!error && hint && <p className="text-[11px] text-[var(--pd-text-secondary)]">{hint}</p>}
    </div>
  );
}

export function PasswordInput({
  label = "Password",
  error,
  id,
  className = "",
  ...props
}: React.InputHTMLAttributes<HTMLInputElement> & BaseFieldProps) {
  const [visible, setVisible] = useState(false);
  const inputId = id || label.toLowerCase().replace(/\s+/g, "-");

  return (
    <div className="space-y-1.5">
      <label
        htmlFor={inputId}
        className="block text-xs font-medium text-[var(--pd-text-primary)]"
      >
        {label}
      </label>
      <div className="relative">
        <input
          id={inputId}
          type={visible ? "text" : "password"}
          className={`w-full rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] py-2.5 pr-10 pl-3.5 text-sm text-[var(--pd-text-primary)] placeholder-[var(--pd-text-secondary)] transition-colors focus:border-[var(--pd-primary)] focus:bg-[var(--pd-surface-white)] focus:outline-none ${className}`}
          {...props}
        />
        <button
          type="button"
          onClick={() => setVisible((prev) => !prev)}
          aria-label={visible ? "Hide password" : "Show password"}
          className="absolute top-1/2 right-2.5 -translate-y-1/2 rounded-md p-1 text-[var(--pd-neutral)] hover:text-[var(--pd-primary)]"
        >
          {visible ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
        </button>
      </div>
      {error && <p className="text-xs font-medium text-[var(--pd-danger)]">{error}</p>}
    </div>
  );
}

export function SearchInput({
  className = "",
  placeholder = "Search...",
  ...props
}: React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <div className={`relative ${className}`}>
      <Search className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-[var(--pd-neutral)]" />
      <input
        type="search"
        placeholder={placeholder}
        className="w-full rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] py-2 pr-3.5 pl-9 text-sm text-[var(--pd-text-primary)] placeholder-[var(--pd-text-secondary)] transition-colors focus:border-[var(--pd-primary)] focus:bg-[var(--pd-surface-white)] focus:outline-none"
        {...props}
      />
    </div>
  );
}

export const Input = TextInput;
