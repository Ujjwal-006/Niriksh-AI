"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Bell, ChevronDown, LogOut, Menu, Settings, User as UserIcon } from "lucide-react";
import { useAuth } from "@/contexts/AuthContext";
import type { HealthResponse } from "@/types";
import { SearchInput } from "@/components/ui/Input";
import { HealthStatusPill } from "@/components/layout/HealthStatusPill";

export function ProfileMenu() {
  const { user, logout } = useAuth();
  const router = useRouter();
  const [open, setOpen] = useState(false);

  if (!user) return null;

  return (
    <div className="relative">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="flex items-center gap-2 rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-card-bg)] px-2.5 py-1.5 text-xs font-medium text-[var(--pd-text-primary)] hover:bg-[var(--pd-input-bg)]"
      >
        <span className="flex h-6 w-6 items-center justify-center rounded-full bg-[var(--pd-primary)] text-[10px] font-semibold text-white">
          {user.name.slice(0, 2).toUpperCase()}
        </span>
        <span className="hidden sm:inline">{user.name}</span>
        <ChevronDown className="h-3.5 w-3.5 text-[var(--pd-neutral)]" />
      </button>

      {open && (
        <div
          onMouseLeave={() => setOpen(false)}
          className="absolute right-0 z-40 mt-2 w-52 rounded-[16px] border border-[var(--pd-border)] bg-[var(--pd-card-bg)] p-1.5 shadow-lg"
        >
          <div className="border-b border-[var(--pd-border)] px-3 py-2">
            <p className="text-xs font-semibold text-[var(--pd-text-primary)]">
              {user.name}
            </p>
            <p className="truncate text-[11px] text-[var(--pd-text-secondary)]">
              {user.email}
            </p>
          </div>
          <Link
            href="/settings"
            onClick={() => setOpen(false)}
            className="mt-1 flex items-center gap-2 rounded-[10px] px-3 py-2 text-xs text-[var(--pd-text-primary)] hover:bg-[var(--pd-input-bg)]"
          >
            <UserIcon className="h-3.5 w-3.5 text-[var(--pd-neutral)]" />
            Profile & Account
          </Link>
          <Link
            href="/settings"
            onClick={() => setOpen(false)}
            className="flex items-center gap-2 rounded-[10px] px-3 py-2 text-xs text-[var(--pd-text-primary)] hover:bg-[var(--pd-input-bg)]"
          >
            <Settings className="h-3.5 w-3.5 text-[var(--pd-neutral)]" />
            Workspace Settings
          </Link>
          <button
            type="button"
            onClick={() => {
              setOpen(false);
              logout();
              router.push("/login");
            }}
            className="flex w-full items-center gap-2 rounded-[10px] px-3 py-2 text-xs text-[var(--pd-danger)] hover:bg-[var(--pd-input-bg)]"
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign Out
          </button>
        </div>
      )}
    </div>
  );
}

export function Header({
  title,
  breadcrumbs,
  onOpenMobileNav,
  onHealthUpdate,
  searchValue,
  onSearchChange,
}: {
  title: string;
  breadcrumbs: string[];
  onOpenMobileNav: () => void;
  onHealthUpdate?: (health: HealthResponse | null, error: string | null) => void;
  searchValue?: string;
  onSearchChange?: (val: string) => void;
}) {
  const [notifOpen, setNotifOpen] = useState(false);

  return (
    <header className="flex flex-wrap items-center justify-between gap-4 rounded-[20px] border border-[var(--pd-border)] bg-[var(--pd-card-bg)] px-5 py-3.5">
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={onOpenMobileNav}
          aria-label="Open navigation"
          className="inline-flex h-9 w-9 items-center justify-center rounded-[10px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] text-[var(--pd-primary)] lg:hidden"
        >
          <Menu className="h-4 w-4" />
        </button>
        <div>
          <div className="flex items-center gap-1.5 text-[11px] font-medium text-[var(--pd-text-secondary)]">
            <span>Niriksh AI</span>
            {breadcrumbs.map((crumb) => (
              <React.Fragment key={crumb}>
                <span>/</span>
                <span>{crumb}</span>
              </React.Fragment>
            ))}
          </div>
          <h1 className="text-[20px] font-semibold tracking-[-0.02em] text-[var(--pd-text-primary)]">
            {title}
          </h1>
        </div>
      </div>

      <div className="flex items-center gap-2.5">
        {onSearchChange && (
          <div className="hidden w-56 md:block">
            <SearchInput
              value={searchValue || ""}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder="Search workspace..."
            />
          </div>
        )}

        <HealthStatusPill onHealthUpdate={onHealthUpdate} />

        <div className="relative">
          <button
            type="button"
            onClick={() => setNotifOpen((o) => !o)}
            aria-label="Notifications"
            className="flex h-9 w-9 items-center justify-center rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] text-[var(--pd-primary)] hover:bg-[#dcd9d9]"
          >
            <Bell className="h-4 w-4 stroke-[1.75]" />
          </button>
          {notifOpen && (
            <div
              onMouseLeave={() => setNotifOpen(false)}
              className="absolute right-0 z-40 mt-2 w-72 rounded-[16px] border border-[var(--pd-border)] bg-[var(--pd-card-bg)] p-4 shadow-lg"
            >
              <p className="text-xs font-semibold text-[var(--pd-text-primary)]">
                Notifications
              </p>
              <p className="mt-1.5 text-xs text-[var(--pd-text-secondary)]">
                Phase 1 Foundation active. Automated QA alerts will surface here in
                Phase 4.
              </p>
            </div>
          )}
        </div>

        <ProfileMenu />
      </div>
    </header>
  );
}
