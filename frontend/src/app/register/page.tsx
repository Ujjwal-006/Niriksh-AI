"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { motion } from "framer-motion";
import { useAuth } from "@/contexts/AuthContext";
import { ApiError } from "@/lib/api";
import type { UserRole } from "@/types";
import {
  Alert,
  Button,
  CardBody,
  PasswordInput,
  RoundedCard,
  Select,
  TextInput,
} from "@/components/ui";
import { HealthStatusPill } from "@/components/layout/HealthStatusPill";

export default function RegisterPage() {
  const { user, isLoading, register } = useAuth();
  const router = useRouter();

  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<UserRole>("manager");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!isLoading && user) {
      router.replace("/dashboard");
    }
  }, [user, isLoading, router]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (password.length < 8) {
      setError("Password must be at least 8 characters long.");
      return;
    }
    setSubmitting(true);
    try {
      await register({ name: name.trim(), email: email.trim(), password, role });
      router.push("/dashboard");
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.detail);
      } else {
        setError("Unexpected error during registration.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-[var(--pd-bg)] px-4 py-12">
      <motion.div
        initial={{ opacity: 0, y: 8 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.2 }}
        className="w-full max-w-[440px]"
      >
        <div className="mb-8 text-center">
          <div className="mx-auto mb-4 flex h-11 w-11 items-center justify-center rounded-[14px] bg-[var(--pd-primary)] text-sm font-bold tracking-tight text-white">
            NA
          </div>
          <h1 className="text-[32px] font-semibold leading-tight tracking-[-0.03em] text-[var(--pd-text-primary)]">
            Create Account
          </h1>
          <p className="mt-1.5 text-sm text-[var(--pd-text-secondary)]">
            Provision a Niriksh AI workspace profile
          </p>
          <div className="mt-4 flex justify-center">
            <HealthStatusPill />
          </div>
        </div>

        <RoundedCard className="bg-[var(--pd-surface-white)]">
          <CardBody className="p-7 sm:p-8">
            <form onSubmit={handleSubmit} className="space-y-4">
              {error && (
                <Alert tone="error" title="Registration failed">
                  {error}
                </Alert>
              )}

              <TextInput
                label="Full Name"
                type="text"
                required
                minLength={2}
                placeholder="Alex Rivera"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />

              <TextInput
                label="Work Email"
                type="email"
                required
                placeholder="alex@pulsedesk.dev"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />

              <PasswordInput
                label="Password"
                required
                minLength={8}
                placeholder="Minimum 8 characters"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />

              <Select
                label="Workspace Role (Development Mode)"
                value={role}
                onChange={(e) => setRole(e.target.value as UserRole)}
                options={[
                  { value: "agent", label: "Support Agent" },
                  { value: "manager", label: "QA Manager" },
                  { value: "admin", label: "Administrator" },
                ]}
              />

              <Button
                type="submit"
                variant="primary"
                className="mt-2 w-full"
                isLoading={submitting}
              >
                Create Account
              </Button>
            </form>

            <p className="mt-6 text-center text-xs text-[var(--pd-text-secondary)]">
              Already have an account?{" "}
              <Link
                href="/login"
                className="font-semibold text-[var(--pd-text-primary)] underline-offset-4 hover:underline"
              >
                Sign in
              </Link>
            </p>
          </CardBody>
        </RoundedCard>
      </motion.div>
    </div>
  );
}
