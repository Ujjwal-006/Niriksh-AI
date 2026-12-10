"use client";

import React, { useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  BarChart3,
  BookOpen,
  ChevronLeft,
  ChevronRight,
  Headphones,
  LayoutDashboard,
  LogOut,
  MessageSquareText,
  Radar,
  Settings,
  Terminal,
  Users,
} from "lucide-react";
import { useAuth } from "@/contexts/AuthContext";
import type { UserRole } from "@/types";

interface NavItem {
  label: string;
  href: string;
  icon: React.ComponentType<{ className?: string }>;
  roles: UserRole[];
}

const NAV_ITEMS: NavItem[] = [
  {
    label: "Overview",
    href: "/dashboard",
    icon: LayoutDashboard,
    roles: ["agent", "manager", "admin"],
  },
  {
    label: "Live Agent Workspace",
    href: "/agent",
    icon: Headphones,
    roles: ["agent", "manager", "admin"],
  },
  {
    label: "Customer Simulator",
    href: "/simulator",
    icon: Terminal,
    roles: ["agent", "manager", "admin"],
  },
  {
    label: "Conversations",
    href: "/conversations",
    icon: MessageSquareText,
    roles: ["agent", "manager", "admin"],
  },
  {
    label: "Knowledge Base",
    href: "/knowledge",
    icon: BookOpen,
    roles: ["agent", "manager", "admin"],
  },
  {
    label: "QA Radar",
    href: "/qa",
    icon: Radar,
    roles: ["agent", "manager", "admin"],
  },
  {
    label: "Analytics",
    href: "/analytics",
    icon: BarChart3,
    roles: ["agent", "manager", "admin"],
  },
  {
    label: "Team Performance",
    href: "/team",
    icon: Users,
    roles: ["agent", "manager", "admin"],
  },
  {
    label: "Settings",
    href: "/settings",
    icon: Settings,
    roles: ["agent", "manager", "admin"],
  },
];

export function Sidebar({
  mobileOpen,
  onCloseMobile,
}: {
  mobileOpen: boolean;
  onCloseMobile: () => void;
}) {
  const { user, logout } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const [collapsed, setCollapsed] = useState(false);

  const handleLogout = () => {
    logout();
    router.push("/login");
  };

  const items = NAV_ITEMS.filter(
    (item) => !user || item.roles.includes(user.role)
  );

  const initials = (user?.name || "PD")
    .split(" ")
    .map((p) => p[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();

  const content = (
    <div
      className={`flex h-full flex-col justify-between rounded-[22px] border border-[var(--pd-border)] bg-[var(--pd-card-bg)] p-3.5 transition-all ${
        collapsed ? "w-[78px]" : "w-[260px]"
      }`}
    >
      <div>
        <div className="flex items-center justify-between gap-2 px-1.5 pt-1 pb-4">
          <Link
            href="/dashboard"
            className="flex items-center gap-2.5 overflow-hidden"
            onClick={onCloseMobile}
          >
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-[11px] bg-[var(--pd-primary)] text-xs font-bold tracking-tight text-white">
              NA
            </div>
            {!collapsed && (
              <div className="min-w-0">
                <p className="truncate text-sm font-semibold tracking-tight text-[var(--pd-text-primary)]">
                  Niriksh AI
                </p>
                <p className="truncate text-[11px] text-[var(--pd-text-secondary)]">
                  Copilot & QA Radar
                </p>
              </div>
            )}
          </Link>
          <button
            type="button"
            onClick={() => setCollapsed((c) => !c)}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            className="hidden h-7 w-7 items-center justify-center rounded-lg border border-[var(--pd-border)] bg-[var(--pd-input-bg)] text-[var(--pd-neutral)] hover:text-[var(--pd-primary)] lg:inline-flex"
          >
            {collapsed ? (
              <ChevronRight className="h-3.5 w-3.5" />
            ) : (
              <ChevronLeft className="h-3.5 w-3.5" />
            )}
          </button>
        </div>

        <nav className="space-y-1">
          {items.map((item) => {
            const Icon = item.icon;
            const active =
              pathname === item.href || pathname.startsWith(`${item.href}/`);
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={onCloseMobile}
                title={collapsed ? item.label : undefined}
                className={`flex items-center gap-3 rounded-[12px] px-3 py-2.5 text-[13px] font-medium transition-colors ${
                  active
                    ? "bg-[var(--pd-primary)] text-white"
                    : "text-[var(--pd-text-secondary)] hover:bg-[var(--pd-input-bg)] hover:text-[var(--pd-text-primary)]"
                } ${collapsed ? "justify-center px-0" : ""}`}
              >
                <Icon
                  className={`h-4 w-4 shrink-0 stroke-[1.75] ${
                    active ? "text-white" : "text-[var(--pd-neutral)]"
                  }`}
                />
                {!collapsed && <span className="truncate">{item.label}</span>}
              </Link>
            );
          })}
        </nav>
      </div>

      {user && (
        <div className="mt-4 border-t border-[var(--pd-border)] pt-3.5">
          <div
            className={`mb-3 flex items-center gap-2.5 rounded-[12px] bg-[var(--pd-input-bg)] p-2.5 ${
              collapsed ? "justify-center" : ""
            }`}
          >
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[var(--pd-primary)] text-xs font-semibold text-white">
              {initials}
            </div>
            {!collapsed && (
              <div className="min-w-0 flex-1">
                <p className="truncate text-xs font-semibold text-[var(--pd-text-primary)]">
                  {user.name}
                </p>
                <p className="truncate text-[11px] capitalize text-[var(--pd-text-secondary)]">
                  {user.role}
                </p>
              </div>
            )}
          </div>
          <button
            type="button"
            onClick={handleLogout}
            className={`flex w-full items-center gap-2.5 rounded-[12px] border border-[var(--pd-border)] bg-transparent px-3 py-2 text-xs font-medium text-[var(--pd-text-primary)] transition-colors hover:bg-[var(--pd-input-bg)] ${
              collapsed ? "justify-center px-0" : ""
            }`}
          >
            <LogOut className="h-3.5 w-3.5 text-[var(--pd-neutral)]" />
            {!collapsed && <span>Logout</span>}
          </button>
        </div>
      )}
    </div>
  );

  return (
    <>
      <aside className="hidden shrink-0 lg:block">{content}</aside>
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            onClick={onCloseMobile}
            className="fixed inset-0 bg-[#111111]/40 backdrop-blur-[2px]"
          />
          <div className="relative z-10 p-3">{content}</div>
        </div>
      )}
    </>
  );
}
