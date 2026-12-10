"use client";

import React, { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  Bot,
  ExternalLink,
  Pause,
  Play,
  Plus,
  RefreshCw,
  Send,
  Sparkles,
  Wifi,
  WifiOff,
  XCircle,
} from "lucide-react";
import { useAuth } from "@/contexts/AuthContext";
import { api, ApiError } from "@/lib/api";
import { useConversationSocket } from "@/hooks/useConversationSocket";
import { useVoiceStream } from "@/hooks/useVoiceStream";
import type { ConversationItem } from "@/types";
import { AppShell } from "@/components/layout/AppShell";
import { VoiceControlsBar } from "@/components/agent/VoiceControlsBar";
import {
  Alert,
  Badge,
  Button,
  CardBody,
  CardHeader,
  EmptyState,
  LoadingState,
  Modal,
  RoundedCard,
  Select,
  StatusIndicator,
  TextInput,
  useToast,
} from "@/components/ui";

const SCENARIO_PRESETS = [
  {
    label: "1. Duplicate Billing + PII",
    description: "Tests PII redaction + refund policy retrieval",
    message:
      "Hi, I was charged twice for my annual renewal! My email is hannah.abbott@example.com and my invoice ends in 8821. When do I get my refund?",
  },
  {
    label: "2. Gateway Error ERR-402",
    description: "Tests exact error-code lookup + Tier-2 compliance rule",
    message:
      "My payment retry failed with error ERR-402 on the billing portal. Can you reverse it instantly?",
  },
  {
    label: "3. Intent Shift -> SLA Credit",
    description: "Tests real-time intent shift & sentiment trajectory",
    message:
      "Also, our workspace uptime dropped below 99.9% during last month's outage. Are we eligible for an SLA service credit?",
  },
  {
    label: "4. Unsupported Out-of-Scope",
    description: "Tests confidence suppression + Knowledge Gap logging",
    message:
      "Can you approve a custom lunar rover lithium battery warranty replacement for our hardware division?",
  },
];

function SimulatorContent() {
  const { token } = useAuth();
  const { pushToast } = useToast();
  const router = useRouter();
  const searchParams = useSearchParams();
  const urlConvId = searchParams.get("conversationId");

  const [conversations, setConversations] = useState<ConversationItem[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(urlConvId);
  const [listLoading, setListLoading] = useState(true);
  const [customerInput, setCustomerInput] = useState("");
  const [sending, setSending] = useState(false);

  const [newOpen, setNewOpen] = useState(false);
  const [newCustId, setNewCustId] = useState("CUST-6102");
  const [newCustName, setNewCustName] = useState("Marcus Sterling");
  const [newTier, setNewTier] = useState("premium");
  const [creating, setCreating] = useState(false);

  const loadConversations = useCallback(async () => {
    if (!token) return;
    setListLoading(true);
    try {
      const list = await api.listConversations(token);
      setConversations(list);
      if (urlConvId) {
        setSelectedId(urlConvId);
      } else if (!selectedId && list.length > 0) {
        setSelectedId(list[0].id);
      }
    } finally {
      setListLoading(false);
    }
  }, [token, urlConvId, selectedId]);

  useEffect(() => {
    void loadConversations();
  }, [loadConversations]);

  const {
    snapshot,
    wsState,
    loading: snapLoading,
    error: wsError,
    sendCustomerMessage,
    changeStatus,
    reconnect,
    refreshSnapshotRest,
  } = useConversationSocket(selectedId, token);

  const voice = useVoiceStream(selectedId, token, () => {
    void refreshSnapshotRest();
  });

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token) return;
    setCreating(true);
    try {
      const created = await api.createConversation(token, {
        customer_id: newCustId,
        customer_name: newCustName,
        customer_tier: newTier,
        channel: "simulator",
      });
      setNewOpen(false);
      await loadConversations();
      setSelectedId(created.id);
      router.replace(`/simulator?conversationId=${created.id}`);
      pushToast({
        title: "Simulator session started",
        description: `Connected to ${created.customer_id}`,
      });
    } catch (err) {
      pushToast({
        title: "Failed to start simulator",
        description: err instanceof ApiError ? err.detail : "Error",
        tone: "danger",
      });
    } finally {
      setCreating(false);
    }
  };

  const handleSendCustomer = async (textToSend: string) => {
    if (!textToSend.trim()) return;
    setSending(true);
    try {
      await sendCustomerMessage(textToSend.trim());
      setCustomerInput("");
    } catch (err) {
      pushToast({
        title: "Cannot send customer message",
        description: err instanceof Error ? err.message : "Conversation may be paused/closed",
        tone: "danger",
      });
    } finally {
      setSending(false);
    }
  };

  const conv = snapshot?.conversation;
  const isLocked = conv ? conv.status !== "active" : true;

  return (
    <AppShell title="Customer Simulator" breadcrumbs={["Customer Simulator"]}>
      <div className="space-y-4">
        <RoundedCard className="p-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-3">
              <div className="w-64">
                <Select
                  value={selectedId || ""}
                  onChange={(e) => {
                    const next = e.target.value;
                    setSelectedId(next);
                    router.replace(`/simulator?conversationId=${next}`);
                  }}
                  options={
                    conversations.length === 0
                      ? [{ value: "", label: "No conversations yet" }]
                      : conversations.map((c) => ({
                          value: c.id,
                          label: `${c.customer_id} · ${c.customer_name} (${c.status})`,
                        }))
                  }
                />
              </div>

              <Button size="sm" variant="primary" onClick={() => setNewOpen(true)}>
                <Plus className="h-3.5 w-3.5" />
                New Simulator Session
              </Button>

              {selectedId && (
                <Link
                  href={`/agent?conversationId=${selectedId}`}
                  target="_blank"
                  className="inline-flex items-center gap-1.5 rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] px-3 py-1.5 text-xs font-medium text-[var(--pd-text-primary)] hover:bg-[#dcd9d9]"
                >
                  Open Agent Workspace
                  <ExternalLink className="h-3.5 w-3.5" />
                </Link>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Badge
                tone={
                  wsState === "connected"
                    ? "success"
                    : wsState === "reconnecting"
                      ? "warning"
                      : "danger"
                }
              >
                {wsState === "connected" ? (
                  <Wifi className="h-3 w-3" />
                ) : (
                  <WifiOff className="h-3 w-3" />
                )}
                WS: {wsState}
              </Badge>

              {wsState !== "connected" && selectedId && (
                <Button size="sm" variant="secondary" onClick={reconnect}>
                  <RefreshCw className="h-3.5 w-3.5" />
                  Reconnect
                </Button>
              )}

              {conv && (
                <>
                  <StatusIndicator status={conv.status} />
                  {conv.status === "active" ? (
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => void changeStatus("paused")}
                    >
                      <Pause className="h-3.5 w-3.5" />
                      Pause
                    </Button>
                  ) : (
                    <Button
                      size="sm"
                      variant="primary"
                      onClick={() => void changeStatus("active")}
                    >
                      <Play className="h-3.5 w-3.5" />
                      Resume
                    </Button>
                  )}
                  {conv.status !== "closed" && (
                    <Button
                      size="sm"
                      variant="destructive"
                      onClick={() => void changeStatus("closed")}
                    >
                      <XCircle className="h-3.5 w-3.5" />
                      Close
                    </Button>
                  )}
                </>
              )}
            </div>
          </div>
        </RoundedCard>

        {wsError && <Alert tone="warning">{wsError}</Alert>}

        {selectedId && conv && (
          <VoiceControlsBar
            defaultRole="customer"
            disabled={conv.status !== "active"}
            voiceState={voice.voiceState}
            providerMode={voice.providerMode}
            speakerMode={voice.speakerMode}
            audioLevel={voice.audioLevel}
            bufferedCount={voice.bufferedCount}
            interimTranscript={voice.interimTranscript}
            transcriptEvents={voice.transcriptEvents}
            voiceError={voice.voiceError}
            onStart={voice.startVoice}
            onPause={voice.pauseVoice}
            onResume={voice.resumeVoice}
            onStop={voice.stopVoice}
            onSpeakerModeChange={voice.setSpeakerMode}
            onSendSyntheticClip={voice.sendSyntheticVoiceClip}
          />
        )}

        {listLoading || snapLoading ? (
          <LoadingState label="Syncing Customer Simulator WebSocket..." />
        ) : !snapshot || !conv ? (
          <EmptyState
            title="No active simulator session"
            description="Start a new simulator session and open the Live Agent Workspace in a second tab to watch real-time WebSocket Copilot sync."
            action={
              <Button variant="primary" onClick={() => setNewOpen(true)}>
                <Plus className="h-4 w-4" />
                New Simulator Session
              </Button>
            }
          />
        ) : (
          <div className="grid gap-4 lg:grid-cols-12">
            {/* Customer Chat Window */}
            <RoundedCard className="flex flex-col lg:col-span-7">
              <CardHeader
                title={`Customer View · ${conv.customer_name}`}
                description="Messages sent here stream instantaneously to the Agent Live Workspace"
              />
              <CardBody className="flex flex-1 flex-col justify-between gap-4">
                <div className="max-h-[440px] space-y-3 overflow-y-auto pr-1">
                  {snapshot.messages.length === 0 ? (
                    <EmptyState
                      title="Conversation ready"
                      description="Send a customer message below or click a demo scenario preset on the right."
                    />
                  ) : (
                    snapshot.messages.map((msg) => {
                      const isCustomer = msg.sender === "customer";
                      return (
                        <div
                          key={msg.id}
                          className={`flex flex-col ${
                            isCustomer ? "items-end" : "items-start"
                          }`}
                        >
                          <div
                            className={`max-w-[85%] rounded-[16px] px-4 py-2.5 text-sm ${
                              isCustomer
                                ? "bg-[var(--pd-primary)] text-white"
                                : "border border-[var(--pd-border)] bg-[var(--pd-input-bg)] text-[var(--pd-text-primary)]"
                            }`}
                          >
                            <p className="whitespace-pre-line">{msg.text_redacted}</p>
                          </div>
                          <span className="mt-1 flex flex-wrap items-center gap-1.5 text-[10px] text-[var(--pd-text-secondary)]">
                            <span>
                              {isCustomer ? "You (Customer)" : "Support Agent"}
                            </span>
                            {!isCustomer && msg.copilot_payload?.auto_generated && (
                              <Badge
                                tone={
                                  msg.copilot_payload.provider === "gemini_unique"
                                    ? "warning"
                                    : "info"
                                }
                              >
                                <Bot className="h-3 w-3" />
                                {msg.copilot_payload.provider === "gemini_unique"
                                  ? "Gemini Unique Answer"
                                  : msg.copilot_payload.provider === "preloaded_direct_fallback"
                                    ? "Pre-Stored Answer"
                                    : "AI Auto-Reply"}
                              </Badge>
                            )}
                            <span>
                              · {new Date(msg.timestamp).toLocaleTimeString()}
                            </span>
                          </span>
                        </div>
                      );
                    })
                  )}
                </div>

                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    void handleSendCustomer(customerInput);
                  }}
                  className="space-y-2 border-t border-[var(--pd-border)] pt-3"
                >
                  {isLocked && (
                    <Alert tone="warning">
                      Session is <strong>{conv.status}</strong>. Resume the session to
                      send customer messages.
                    </Alert>
                  )}
                  <div className="flex gap-2">
                    <div className="flex-1">
                      <TextInput
                        disabled={isLocked || sending}
                        placeholder="Type a simulated customer message..."
                        value={customerInput}
                        onChange={(e) => setCustomerInput(e.target.value)}
                      />
                    </div>
                    <Button
                      type="submit"
                      variant="primary"
                      isLoading={sending}
                      disabled={isLocked || !customerInput.trim()}
                    >
                      <Send className="h-4 w-4" />
                      Send
                    </Button>
                  </div>
                </form>
              </CardBody>
            </RoundedCard>

            {/* Scenario Presets */}
            <RoundedCard className="lg:col-span-5">
              <CardHeader
                title="End-to-End Demo Scenarios"
                description="Click to send realistic customer turns (tip: ensure KB docs are seeded or uploaded)"
                action={<Sparkles className="h-4 w-4 text-[var(--pd-neutral)]" />}
              />
              <CardBody className="space-y-3">
                {SCENARIO_PRESETS.map((preset) => (
                  <div
                    key={preset.label}
                    className="rounded-[14px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] p-3.5"
                  >
                    <p className="text-xs font-semibold text-[var(--pd-text-primary)]">
                      {preset.label}
                    </p>
                    <p className="mt-0.5 text-[11px] text-[var(--pd-text-secondary)]">
                      {preset.description}
                    </p>
                    <p className="mt-2 rounded-[10px] border border-[var(--pd-border)] bg-[var(--pd-surface-white)] p-2.5 text-xs text-[var(--pd-text-primary)]">
                      &ldquo;{preset.message}&rdquo;
                    </p>
                    <div className="mt-2.5 flex justify-end gap-2">
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => setCustomerInput(preset.message)}
                      >
                        Load into Input
                      </Button>
                      <Button
                        size="sm"
                        variant="primary"
                        disabled={isLocked || sending}
                        onClick={() => void handleSendCustomer(preset.message)}
                      >
                        Send Turn
                      </Button>
                    </div>
                  </div>
                ))}
              </CardBody>
            </RoundedCard>
          </div>
        )}
      </div>

      <Modal
        open={newOpen}
        onClose={() => setNewOpen(false)}
        title="New Customer Simulator Session"
        description="Creates a persisted conversation synchronized over WebSockets"
      >
        <form onSubmit={handleCreate} className="space-y-4">
          <TextInput
            label="Customer ID"
            required
            value={newCustId}
            onChange={(e) => setNewCustId(e.target.value)}
          />
          <TextInput
            label="Customer Name"
            required
            value={newCustName}
            onChange={(e) => setNewCustName(e.target.value)}
          />
          <Select
            label="Customer Tier"
            value={newTier}
            onChange={(e) => setNewTier(e.target.value)}
            options={[
              { value: "standard", label: "Standard" },
              { value: "premium", label: "Premium" },
              { value: "enterprise", label: "Enterprise" },
            ]}
          />
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={() => setNewOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" isLoading={creating}>
              Create & Connect
            </Button>
          </div>
        </form>
      </Modal>
    </AppShell>
  );
}

export default function SimulatorPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-[var(--pd-bg)]">
          <LoadingState label="Loading Customer Simulator..." />
        </div>
      }
    >
      <SimulatorContent />
    </Suspense>
  );
}
