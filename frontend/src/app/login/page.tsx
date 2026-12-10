"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { motion } from "framer-motion";
import { useAuth } from "@/contexts/AuthContext";
import { ApiError } from "@/lib/api";
import {
  Alert,
  Button,
  CardBody,
  Checkbox,
  Modal,
  PasswordInput,
  RoundedCard,
  TextInput,
} from "@/components/ui";
import { HealthStatusPill } from "@/components/layout/HealthStatusPill";

export default function LoginPage() {
  const { user, isLoading, login } = useAuth();
  const router = useRouter();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [remember, setRemember] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [forgotOpen, setForgotOpen] = useState(false);

  useEffect(() => {
    if (!isLoading && user) {
      router.replace("/dashboard");
    }
  }, [user, isLoading, router]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setFieldError(null);

    if (!email.includes("@")) {
      setFieldError("Please enter a valid work email address.");
      return;
    }

    setSubmitting(true);
    try {
      await login(email.trim(), password, remember);
      router.push("/dashboard");
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.detail);
      } else {
        setError("Unexpected error during authentication.");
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
            Niriksh AI
          </h1>
          <p className="mt-1.5 text-sm text-[var(--pd-text-secondary)]">
            Customer Support Copilot & Automated QA Radar
          </p>
          <div className="mt-4 flex justify-center">
            <HealthStatusPill />
          </div>
        </div>

        <RoundedCard className="bg-[var(--pd-surface-white)]">
          <CardBody className="p-7 sm:p-8">
            <div className="mb-6">
              <h2 className="text-lg font-semibold tracking-[-0.01em] text-[var(--pd-text-primary)]">
                Sign in to workspace
              </h2>
              <p className="mt-1 text-xs text-[var(--pd-text-secondary)]">
                Enter your credentials to continue
              </p>
            </div>

            <form onSubmit={handleSubmit} className="space-y-4">
              {error && (
                <Alert tone="error" title="Unable to sign in">
                  {error}
                </Alert>
              )}

              <TextInput
                label="Email"
                type="email"
                required
                placeholder="name@company.com"
                value={email}
                error={fieldError || undefined}
                onChange={(e) => setEmail(e.target.value)}
              />

              <PasswordInput
                label="Password"
                required
                placeholder="Enter your password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />

              <div className="flex items-center justify-between pt-1">
                <Checkbox
                  checked={remember}
                  onChange={setRemember}
                  label="Remember me"
                />
                <button
                  type="button"
                  onClick={() => setForgotOpen(true)}
                  className="text-xs font-medium text-[var(--pd-text-secondary)] underline-offset-4 hover:text-[var(--pd-text-primary)] hover:underline"
                >
                  Forgot password?
                </button>
              </div>

              <Button
                type="submit"
                variant="primary"
                className="mt-2 w-full"
                isLoading={submitting}
              >
                Sign In
              </Button>
            </form>

            <p className="mt-6 text-center text-xs text-[var(--pd-text-secondary)]">
              New to Niriksh AI?{" "}
              <Link
                href="/register"
                className="font-semibold text-[var(--pd-text-primary)] underline-offset-4 hover:underline"
              >
                Create an account
              </Link>
            </p>
          </CardBody>
        </RoundedCard>
      </motion.div>

      <Modal
        open={forgotOpen}
        onClose={() => setForgotOpen(false)}
        title="Password Reset"
        description="Account recovery procedure for Phase 1"
      >
        <p className="text-sm text-[var(--pd-text-secondary)]">
          Automated email password recovery is scheduled for a later milestone.
          Contact your Niriksh AI workspace administrator to reset your
          account credentials or register a development account.
        </p>
        <div className="mt-5 flex justify-end">
          <Button variant="primary" size="sm" onClick={() => setForgotOpen(false)}>
            Understood
          </Button>
        </div>
      </Modal>
    </div>
  );
}
