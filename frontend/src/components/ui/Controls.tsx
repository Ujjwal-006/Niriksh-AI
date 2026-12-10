"use client";

import React from "react";
import { Check } from "lucide-react";

interface CheckboxProps {
  checked: boolean;
  onChange: (checked: boolean) => void;
  label?: string;
  id?: string;
  disabled?: boolean;
}

export function Checkbox({
  checked,
  onChange,
  label,
  id,
  disabled = false,
}: CheckboxProps) {
  const boxId = id || (label ? label.toLowerCase().replace(/\s+/g, "-") : undefined);
  return (
    <label
      htmlFor={boxId}
      className={`inline-flex select-none items-center gap-2.5 text-xs font-medium text-[var(--pd-text-primary)] ${
        disabled ? "cursor-not-allowed opacity-50" : "cursor-pointer"
      }`}
    >
      <input
        id={boxId}
        type="checkbox"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
        className="sr-only"
      />
      <span
        className={`flex h-4 w-4 items-center justify-center rounded-[5px] border transition-colors ${
          checked
            ? "border-[var(--pd-primary)] bg-[var(--pd-primary)] text-white"
            : "border-[var(--pd-border)] bg-[var(--pd-input-bg)]"
        }`}
      >
        {checked && <Check className="h-3 w-3 stroke-[2.5]" />}
      </span>
      {label && <span className="text-[var(--pd-text-secondary)]">{label}</span>}
    </label>
  );
}

interface ToggleProps {
  checked: boolean;
  onChange: (checked: boolean) => void;
  label?: string;
  description?: string;
  disabled?: boolean;
}

export function Toggle({
  checked,
  onChange,
  label,
  description,
  disabled = false,
}: ToggleProps) {
  return (
    <div className="flex items-center justify-between gap-4">
      {(label || description) && (
        <div>
          {label && (
            <p className="text-sm font-medium text-[var(--pd-text-primary)]">{label}</p>
          )}
          {description && (
            <p className="text-xs text-[var(--pd-text-secondary)]">{description}</p>
          )}
        </div>
      )}
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        disabled={disabled}
        onClick={() => onChange(!checked)}
        className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full border transition-colors focus:outline-none focus:ring-2 focus:ring-[var(--pd-primary)]/25 disabled:opacity-50 ${
          checked
            ? "border-[var(--pd-primary)] bg-[var(--pd-primary)]"
            : "border-[var(--pd-border)] bg-[var(--pd-input-bg)]"
        }`}
      >
        <span
          className={`inline-block h-4 w-4 transform rounded-full transition-transform ${
            checked
              ? "translate-x-5.5 bg-white"
              : "translate-x-1 bg-[var(--pd-neutral)]"
          }`}
        />
      </button>
    </div>
  );
}
