"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { motion } from "framer-motion";
import { useAuth } from "@/contexts/AuthContext";
import type { HealthResponse } from "@/types";
import { Sidebar } from "@/components/layout/Sidebar";
import { Header } from "@/components/layout/Header";
import { LoadingState } from "@/components/ui/States";

export function AppShell({
  title,
  breadcrumbs,
  children,
  onHealthUpdate,
  searchValue,
  onSearchChange,
}: {
  title: string;
  breadcrumbs: string[];
  children: React.ReactNode;
  onHealthUpdate?: (health: HealthResponse | null, error: string | null) => void;
  searchValue?: string;
  onSearchChange?: (val: string) => void;
}) {
  const { user, isLoading } = useAuth();
  const router = useRouter();
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    if (!isLoading && !user) {
      router.replace("/login");
    }
  }, [user, isLoading, router]);

  if (isLoading || !user) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[var(--pd-bg)]">
        <LoadingState label="Verifying Niriksh AI session..." />
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[var(--pd-bg)] p-3 sm:p-4 lg:p-5">
      <div className="mx-auto flex min-h-[calc(100vh-2.5rem)] max-w-[1480px] gap-4">
        <Sidebar mobileOpen={mobileOpen} onCloseMobile={() => setMobileOpen(false)} />
        <div className="flex min-w-0 flex-1 flex-col gap-4">
          <Header
            title={title}
            breadcrumbs={breadcrumbs}
            onOpenMobileNav={() => setMobileOpen(true)}
            onHealthUpdate={onHealthUpdate}
            searchValue={searchValue}
            onSearchChange={onSearchChange}
          />
          <motion.main
            initial={{ opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.18 }}
            className="flex-1"
          >
            {children}
          </motion.main>
        </div>
      </div>
    </div>
  );
}
