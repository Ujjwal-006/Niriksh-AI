"use client";

import React, { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  AlertTriangle,
  Bot,
  Check,
  CheckSquare,
  Clock,
  Copy,
  ExternalLink,
  FileText,
  MessageSquare,
  Pause,
  Play,
  Plus,
  RefreshCw,
  Send,
  ShieldCheck,
  Sparkles,
  Square,
  UserCheck,
  Volume2,
  Wifi,
  WifiOff,
  XCircle,
} from "lucide-react";
import { useAuth } from "@/contexts/AuthContext";
import { api, ApiError } from "@/lib/api";
import { useConversationSocket } from "@/hooks/useConversationSocket";
import { useVoiceStream } from "@/hooks/useVoiceStream";
import type { ConversationItem, CopilotSuggestion } from "@/types";
import { AppShell } from "@/components/layout/AppShell";
import { SentimentTrajectoryChart } from "@/components/agent/SentimentTrajectoryChart";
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

function formatAutoReplyBadge(provider?: string, matchTier?: string): string {
  if (provider === "gemini_preloaded") return "Pre-Stored + Gemini";
  if (provider === "gemini_hybrid_kb") return "Hybrid KB + Gemini";
  if (provider === "gemini_unique") return "Gemini Unique Answer";
  if (provider === "preloaded_direct_fallback") return "Pre-Stored Fallback";
  if (provider === "kb_direct_fallback") return "KB Direct Fallback";
  if (provider === "holding_fallback") return "Auto Holding Reply";
  if (matchTier === "preloaded_qa") return "Pre-Stored + Gemini";
  return `AI Auto-Reply · ${provider || "gemini"}`;
}

function AgentWorkspaceContent() {
  const { token } = useAuth();
  const { pushToast } = useToast();
  const router = useRouter();
  const searchParams = useSearchParams();
  const urlConvId = searchParams.get("conversationId");

  const [conversations, setConversations] = useState<ConversationItem[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(urlConvId);
  const [listLoading, setListLoading] = useState(true);

  const [draftReply, setDraftReply] = useState("");
  const [activeSuggestionId, setActiveSuggestionId] = useState<string | null>(null);
  const [activeSuggestionText, setActiveSuggestionText] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [speakingId, setSpeakingId] = useState<string | null>(null);

  // Embedded quick-simulator drawer modal for single-tab E2E demo
  const [simCustomerInput, setSimCustomerInput] = useState("");
  const [simSending, setSimSending] = useState(false);

  // Create new conversation modal
  const [newOpen, setNewOpen] = useState(false);
  const [newCustId, setNewCustId] = useState("CUST-5010");
  const [newCustName, setNewCustName] = useState("Hannah Abbott");
  const [newTier, setNewTier] = useState("enterprise");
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
    } catch {
      // Handled in workspace banner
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
    streamingSuggestionText,
    loading: snapLoading,
    error: wsError,
    sendCustomerMessage,
    sendAgentMessage,
    changeStatus,
    logAction,
    reconnect,
    refreshSnapshotRest,
  } = useConversationSocket(selectedId, token);

  const voice = useVoiceStream(selectedId, token, () => {
    void refreshSnapshotRest();
  });

  const handleCreateConversation = async (e: React.FormEvent) => {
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
      router.replace(`/agent?conversationId=${created.id}`);
      pushToast({
        title: "Conversation started",
        description: `Room ${created.customer_id} connected via WebSocket.`,
      });
    } catch (err) {
      pushToast({
        title: "Could not start conversation",
        description: err instanceof ApiError ? err.detail : "Error",
        tone: "danger",
      });
    } finally {
      setCreating(false);
    }
  };

  const handleCopySuggestion = async (sug: CopilotSuggestion) => {
    try {
      await navigator.clipboard.writeText(sug.reply_text);
    } catch {
      // Clipboard may require HTTPS/focus; still record action
    }
    setDraftReply(sug.reply_text);
    setActiveSuggestionId(sug.id);
    setActiveSuggestionText(sug.reply_text);
    await logAction("copied_suggestion", {
      suggestion_id: sug.id,
      source_doc: sug.source_doc_title,
    });
    pushToast({
      title: "Copied to clipboard & composer",
      description: `Grounded in ${sug.source_doc_title}`,
    });
  };

  const handleSendSuggestionDirectly = async (sug: CopilotSuggestion) => {
    setSending(true);
    try {
      await sendAgentMessage(sug.reply_text, "sent_suggestion", sug.id);
      pushToast({
        title: "Suggested reply sent",
        description: "Delivered to Customer Simulator via WebSocket.",
      });
    } catch (err) {
      pushToast({
        title: "Failed to send",
        description: err instanceof Error ? err.message : "Error",
        tone: "danger",
      });
    } finally {
      setSending(false);
    }
  };

  const handleSpeakAndSendSuggestion = async (sug: CopilotSuggestion) => {
    if (!token || !selectedId) return;
    setSpeakingId(sug.id);
    try {
      await sendAgentMessage(sug.reply_text, "sent_suggestion", sug.id);
      const tts = await api.synthesizeVoice(token, {
        text: sug.reply_text,
        conversation_id: selectedId,
        language: copilot?.speech_analytics?.latest_language || "auto",
      });
      if (tts.audio_b64) {
        const audio = new Audio(`data:${tts.content_type};base64,${tts.audio_b64}`);
        await audio.play();
      } else if (tts.fallback_browser_speech && typeof window !== "undefined" && "speechSynthesis" in window) {
        const utter = new SpeechSynthesisUtterance(sug.reply_text);
        if (copilot?.speech_analytics?.latest_language) {
          utter.lang = copilot.speech_analytics.latest_language;
        }
        window.speechSynthesis.speak(utter);
      }
      pushToast({
        title: "Reply sent & voiced",
        description: `TTS via ${tts.provider_mode} (${tts.language})`,
      });
    } catch (err) {
      pushToast({
        title: "Speak reply failed",
        description: err instanceof Error ? err.message : "Error",
        tone: "danger",
      });
    } finally {
      setSpeakingId(null);
    }
  };

  const handleSendComposer = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!draftReply.trim()) return;
    setSending(true);
    try {
      const trimmed = draftReply.trim();
      let actionType: "sent_manual_reply" | "sent_suggestion" | "edited_and_sent" =
        "sent_manual_reply";
      if (activeSuggestionId && activeSuggestionText) {
        actionType =
          trimmed === activeSuggestionText.trim()
            ? "sent_suggestion"
            : "edited_and_sent";
      }
      await sendAgentMessage(trimmed, actionType, activeSuggestionId || undefined);
      setDraftReply("");
      setActiveSuggestionId(null);
      setActiveSuggestionText(null);
    } catch (err) {
      pushToast({
        title: "Failed to send reply",
        description: err instanceof Error ? err.message : "Conversation may be paused/closed",
        tone: "danger",
      });
    } finally {
      setSending(false);
    }
  };

  const handleSimQuickSend = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!simCustomerInput.trim()) return;
    setSimSending(true);
    try {
      await sendCustomerMessage(simCustomerInput.trim());
      setSimCustomerInput("");
    } catch (err) {
      pushToast({
        title: "Customer simulator error",
        description: err instanceof Error ? err.message : "Error",
        tone: "danger",
      });
    } finally {
      setSimSending(false);
    }
  };

  const conv = snapshot?.conversation;
  const copilot = snapshot?.copilot;
  const latest = copilot?.latest_copilot;
  const isLocked = conv ? conv.status !== "active" : true;
  const autoReplyEnabled = copilot?.auto_reply_enabled ?? true;

  const [autoReplyCountdown, setAutoReplyCountdown] = useState<number | null>(null);

  useEffect(() => {
    const msgs = snapshot?.messages ?? [];
    const lastMsg = msgs.length > 0 ? msgs[msgs.length - 1] : null;
    const cleaned = (lastMsg?.text_redacted || "")
      .toLowerCase()
      .replace(/[.!?,:;]/g, "")
      .trim()
      .replace(/\s+/g, " ");
    const isGreeting = cleaned === "hi" || cleaned === "hello" || cleaned === "hey";
    const eligible =
      conv?.status === "active" &&
      autoReplyEnabled &&
      lastMsg?.sender === "customer" &&
      (!lastMsg.copilot_payload?.ai_skipped || isGreeting);

    if (!eligible || !lastMsg) {
      setAutoReplyCountdown(null);
      return;
    }

    const updateRemaining = () => {
      const elapsedMs = Date.now() - new Date(lastMsg.timestamp).getTime();
      const rem = Math.max(0, Math.ceil((10000 - elapsedMs) / 1000));
      setAutoReplyCountdown(rem);
    };

    updateRemaining();
    const timer = setInterval(updateRemaining, 500);
    return () => clearInterval(timer);
  }, [snapshot?.messages, conv?.status, autoReplyEnabled]);

  return (
    <AppShell title="Live Agent Workspace" breadcrumbs={["Agent Workspace"]}>
      <div className="space-y-4">
        {/* Top Session Toolbar */}
        <RoundedCard className="p-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-3">
              <div className="w-64">
                <Select
                  value={selectedId || ""}
                  onChange={(e) => {
                    const next = e.target.value;
                    setSelectedId(next);
                    router.replace(`/agent?conversationId=${next}`);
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
                New Conversation
              </Button>

              {selectedId && (
                <Link
                  href={`/simulator?conversationId=${selectedId}`}
                  target="_blank"
                  className="inline-flex items-center gap-1.5 rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] px-3 py-1.5 text-xs font-medium text-[var(--pd-text-primary)] hover:bg-[#dcd9d9]"
                >
                  Open Customer Simulator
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
                  <Button
                    size="sm"
                    variant={autoReplyEnabled ? "primary" : "secondary"}
                    onClick={() =>
                      void logAction("auto_reply_toggled", {
                        enabled: !autoReplyEnabled,
                      })
                    }
                    title="Automatically send a Gemini answer if no agent replies within 10s"
                  >
                    <Bot className="h-3.5 w-3.5" />
                    Auto-AI (10s): {autoReplyEnabled ? "ON" : "OFF"}
                  </Button>
                  {conv.status === "active" && (
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => void changeStatus("paused")}
                    >
                      <Pause className="h-3.5 w-3.5" />
                      Pause
                    </Button>
                  )}
                  {(conv.status === "paused" || conv.status === "closed") && (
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
            defaultRole="agent"
            disabled={isLocked}
            voiceState={voice.voiceState}
            providerMode={voice.providerMode}
            speakerMode={voice.speakerMode}
            audioLevel={voice.audioLevel}
            bufferedCount={voice.bufferedCount}
            interimTranscript={voice.interimTranscript}
            transcriptEvents={voice.transcriptEvents}
            speechAnalytics={copilot?.speech_analytics}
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
          <LoadingState label="Connecting to real-time WebSocket workspace..." />
        ) : !snapshot || !conv || !copilot ? (
          <EmptyState
            title="Start a conversation to launch the Copilot"
            description="Create a new conversation or open the Customer Simulator to stream real-time messages, intent/sentiment detection, and grounded policy suggestions."
            action={
              <Button variant="primary" onClick={() => setNewOpen(true)}>
                <Plus className="h-4 w-4" />
                Start Conversation
              </Button>
            }
          />
        ) : (
          <div className="grid gap-4 xl:grid-cols-12">
            {/* LEFT PANEL: Customer Context, NLU, Trajectory & Dynamic Compliance */}
            <div className="space-y-4 xl:col-span-3">
              <RoundedCard>
                <CardHeader
                  title="Customer & Metadata"
                  description={conv.channel.toUpperCase()}
                  action={<UserCheck className="h-4 w-4 text-[var(--pd-neutral)]" />}
                />
                <CardBody className="space-y-3 text-xs">
                  <div className="flex items-center justify-between rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] p-3">
                    <div>
                      <p className="text-sm font-semibold text-[var(--pd-text-primary)]">
                        {conv.customer_name}
                      </p>
                      <p className="text-[11px] text-[var(--pd-text-secondary)]">
                        {conv.customer_id} · {conv.customer_tier}
                      </p>
                    </div>
                    <StatusIndicator status={conv.status} />
                  </div>

                  <div className="space-y-2">
                    <div className="flex items-center justify-between border-b border-[var(--pd-border)] pb-1.5">
                      <span className="text-[var(--pd-text-secondary)]">Detected Intent</span>
                      <Badge tone="info">
                        {copilot.detected_intent || "awaiting_turn"}
                      </Badge>
                    </div>
                    <div className="flex items-center justify-between border-b border-[var(--pd-border)] pb-1.5">
                      <span className="text-[var(--pd-text-secondary)]">Live Sentiment</span>
                      <Badge
                        tone={
                          copilot.overall_sentiment === "angry" ||
                          copilot.overall_sentiment === "frustrated"
                            ? "danger"
                            : copilot.overall_sentiment === "positive"
                              ? "success"
                              : "neutral"
                        }
                      >
                        {copilot.overall_sentiment || "neutral"}
                      </Badge>
                    </div>
                    <div className="flex items-center justify-between">
                      <span className="text-[var(--pd-text-secondary)]">Escalation Risk</span>
                      <span className="font-semibold tabular-nums text-[var(--pd-text-primary)]">
                        {Math.round((copilot.escalation_risk || 0) * 100)}%
                      </span>
                    </div>
                  </div>

                  <div className="rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-surface-white)] p-3">
                    <p className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-[var(--pd-text-secondary)]">
                      Issue Summary
                    </p>
                    <p className="text-xs text-[var(--pd-text-primary)]">
                      {copilot.issue_summary}
                    </p>
                  </div>
                </CardBody>
              </RoundedCard>

              <RoundedCard>
                <CardHeader
                  title="Sentiment Trajectory"
                  description="Per-turn emotional shift"
                />
                <CardBody>
                  <SentimentTrajectoryChart points={copilot.sentiment_trajectory} />
                </CardBody>
              </RoundedCard>

              <RoundedCard>
                <CardHeader
                  title="Dynamic Compliance"
                  description="Auto-checked + agent sign-off"
                  action={<ShieldCheck className="h-4 w-4 text-[var(--pd-neutral)]" />}
                />
                <CardBody className="space-y-2">
                  {copilot.compliance_checklist.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() =>
                        void logAction("checklist_toggled", {
                          item_id: item.id,
                          completed: !item.completed,
                        })
                      }
                      className="flex w-full items-start gap-2.5 rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] px-3 py-2 text-left text-xs transition-colors hover:bg-[#e1dfdf]"
                    >
                      {item.completed ? (
                        <CheckSquare className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--pd-primary)]" />
                      ) : (
                        <Square className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--pd-neutral)]" />
                      )}
                      <span
                        className={
                          item.status === "FAILED"
                            ? "flex-1 font-medium text-[var(--pd-danger)]"
                            : item.completed
                              ? "flex-1 font-medium text-[var(--pd-text-primary)]"
                              : "flex-1 text-[var(--pd-text-secondary)]"
                        }
                      >
                        {item.label}
                      </span>
                      {item.status && (
                        <Badge
                          tone={
                            item.status === "FAILED"
                              ? "danger"
                              : item.status === "PASSED"
                                ? "success"
                                : "neutral"
                          }
                        >
                          {item.status}
                        </Badge>
                      )}
                    </button>
                  ))}
                </CardBody>
              </RoundedCard>
            </div>

            {/* CENTER PANEL: Live Transcript & Manual Agent Composer */}
            <RoundedCard className="flex flex-col xl:col-span-5">
              <CardHeader
                title="Live Transcript"
                description={`Room ${conv.id.slice(0, 8)} · PII redacted before AI & storage`}
                action={
                  <Badge tone="neutral">
                    <MessageSquare className="h-3 w-3" />
                    {snapshot.messages.length} turns
                  </Badge>
                }
              />
              <CardBody className="flex flex-1 flex-col justify-between gap-4">
                <div className="max-h-[460px] space-y-3 overflow-y-auto pr-1">
                  {snapshot.messages.length === 0 ? (
                    <EmptyState
                      title="Waiting for customer message"
                      description="Send a message from the Customer Simulator tab or the quick simulator bar below."
                    />
                  ) : (
                    snapshot.messages.map((msg) => {
                      const isAgent = msg.sender === "agent";
                      const piiFlag = msg.copilot_payload?.pii_redacted;
                      return (
                        <div
                          key={msg.id}
                          className={`flex flex-col ${
                            isAgent ? "items-end" : "items-start"
                          }`}
                        >
                          <div
                            className={`max-w-[88%] rounded-[16px] px-4 py-2.5 text-sm ${
                              isAgent
                                ? "bg-[var(--pd-primary)] text-white"
                                : "border border-[var(--pd-border)] bg-[var(--pd-input-bg)] text-[var(--pd-text-primary)]"
                            }`}
                          >
                            <p className="whitespace-pre-line">{msg.text_redacted}</p>
                          </div>
                          <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[10px] text-[var(--pd-text-secondary)]">
                            <span className="font-semibold uppercase">
                              {isAgent ? "Agent" : "Customer"}
                            </span>
                            {isAgent && msg.copilot_payload?.auto_generated && (
                              <Badge
                                tone={
                                  msg.copilot_payload.provider === "gemini_unique"
                                    ? "warning"
                                    : "info"
                                }
                              >
                                <Bot className="h-3 w-3" />
                                {formatAutoReplyBadge(
                                  msg.copilot_payload.provider,
                                  msg.copilot_payload.match_tier
                                )}
                              </Badge>
                            )}
                            <span>· {new Date(msg.timestamp).toLocaleTimeString()}</span>
                            {msg.intent && !isAgent && (
                              <span>· {msg.intent}</span>
                            )}
                            {piiFlag && (
                              <span className="rounded bg-[var(--pd-input-bg)] px-1.5 py-0.5 font-medium text-[var(--pd-text-primary)]">
                                PII Redacted
                              </span>
                            )}
                          </div>
                        </div>
                      );
                    })
                  )}
                </div>

                <div className="space-y-3 border-t border-[var(--pd-border)] pt-3">
                  {isLocked && (
                    <Alert tone="warning">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span>
                          Conversation is <strong>{conv.status}</strong>. Resume to send
                          messages.
                          {snapshot.qa_evaluation && (
                            <>
                              {" "}
                              · QA v{snapshot.qa_evaluation.evaluation_version}:{" "}
                              <strong>
                                {snapshot.qa_evaluation.overall_score !== null &&
                                snapshot.qa_evaluation.overall_score !== undefined
                                  ? `${snapshot.qa_evaluation.overall_score}/100`
                                  : snapshot.qa_evaluation.evaluation_status}
                              </strong>
                            </>
                          )}
                        </span>
                        {snapshot.qa_evaluation && (
                          <Link
                            href="/qa"
                            className="font-semibold underline underline-offset-4"
                          >
                            View in QA Radar
                          </Link>
                        )}
                      </div>
                    </Alert>
                  )}

                  {autoReplyCountdown !== null && (
                    <Alert tone="info">
                      <div className="flex items-center justify-between gap-2 text-xs">
                        <span className="flex items-center gap-1.5 font-medium">
                          <Clock className="h-3.5 w-3.5" />
                          {autoReplyCountdown > 0
                            ? `Gemini auto-reply in ${autoReplyCountdown}s if no agent reply is sent...`
                            : "Generating automated Gemini reply..."}
                        </span>
                        <span className="text-[11px] opacity-80">
                          Send a reply to cancel
                        </span>
                      </div>
                    </Alert>
                  )}

                  <form onSubmit={handleSendComposer} className="space-y-2">
                    <label className="block text-[11px] font-semibold uppercase tracking-wider text-[var(--pd-text-secondary)]">
                      Agent Reply Composer ({autoReplyEnabled ? "Auto-AI sends after 10s if idle" : "Manual Review Mode"})
                    </label>
                    <textarea
                      rows={3}
                      disabled={isLocked || sending}
                      placeholder="Write a reply, or copy/insert a grounded Copilot suggestion to review and edit..."
                      value={draftReply}
                      onChange={(e) => setDraftReply(e.target.value)}
                      className="w-full rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] p-3 text-sm text-[var(--pd-text-primary)] placeholder-[var(--pd-text-secondary)] focus:border-[var(--pd-primary)] focus:bg-[var(--pd-surface-white)] focus:outline-none disabled:opacity-50"
                    />
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[11px] text-[var(--pd-text-secondary)]">
                        {activeSuggestionId
                          ? "Editing Copilot suggestion (logged on send)"
                          : "Manual agent response"}
                      </span>
                      <Button
                        type="submit"
                        variant="primary"
                        size="sm"
                        isLoading={sending}
                        disabled={isLocked || !draftReply.trim()}
                      >
                        <Send className="h-3.5 w-3.5" />
                        Send Reply
                      </Button>
                    </div>
                  </form>

                  {/* Quick Inline Simulator Bar for instant single-screen verification */}
                  <form
                    onSubmit={handleSimQuickSend}
                    className="flex items-center gap-2 rounded-[12px] border border-dashed border-[var(--pd-border)] bg-[var(--pd-surface-white)] p-2"
                  >
                    <input
                      type="text"
                      disabled={isLocked || simSending}
                      value={simCustomerInput}
                      onChange={(e) => setSimCustomerInput(e.target.value)}
                      placeholder="Quick Customer Simulator turn (or use dedicated Simulator tab)..."
                      className="flex-1 bg-transparent px-2 text-xs text-[var(--pd-text-primary)] placeholder-[var(--pd-text-secondary)] focus:outline-none"
                    />
                    <Button
                      type="submit"
                      size="sm"
                      variant="secondary"
                      isLoading={simSending}
                      disabled={isLocked || !simCustomerInput.trim()}
                    >
                      Simulate Customer
                    </Button>
                  </form>
                </div>
              </CardBody>
            </RoundedCard>

            {/* RIGHT PANEL: RAG Policy Cards, Citations, Confidence & Suggestions */}
            <div className="space-y-4 xl:col-span-4">
              <RoundedCard>
                <CardHeader
                  title="Real-Time RAG Copilot"
                  description={
                    latest
                      ? `Confidence: ${(latest.retrieval_confidence * 100).toFixed(1)}% (min ${(latest.confidence_threshold * 100).toFixed(0)}%) · ${latest.suggestion_provider}`
                      : "Waiting for customer query"
                  }
                  action={<Sparkles className="h-4 w-4 text-[var(--pd-neutral)]" />}
                />
                <CardBody className="space-y-4">
                  {streamingSuggestionText && (
                    <div className="rounded-[12px] border border-[var(--pd-primary)] bg-[var(--pd-input-bg)] p-3 text-xs">
                      <p className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-[var(--pd-text-secondary)]">
                        Streaming Copilot Draft...
                      </p>
                      <p className="text-[var(--pd-text-primary)]">{streamingSuggestionText}</p>
                    </div>
                  )}
                  {!latest ? (
                    <p className="text-xs text-[var(--pd-text-secondary)]">
                      When a customer sends a message, the Copilot retrieves matching
                      KB policy clauses and generates grounded reply options here.
                    </p>
                  ) : (
                    <>
                      <div className="flex flex-wrap items-center justify-between gap-2 rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] px-3 py-2 text-xs">
                        <span className="font-medium text-[var(--pd-text-primary)]">
                          Retrieval Confidence
                        </span>
                        <Badge tone={latest.rag_supported ? "success" : "danger"}>
                          {(latest.retrieval_confidence * 100).toFixed(1)}% ·{" "}
                          {latest.rag_supported ? "Grounded" : "Suppressed"}
                        </Badge>
                      </div>

                      {latest.answer_suppressed && (
                        <Alert tone="error" title="Unsupported Suggestions Suppressed">
                          <p>{latest.suppression_reason}</p>
                          {latest.knowledge_gap_logged && (
                            <p className="mt-1 flex items-center gap-1 font-semibold">
                              <AlertTriangle className="h-3.5 w-3.5" />
                              Knowledge gap logged for manager review.
                            </p>
                          )}
                        </Alert>
                      )}

                      {latest.conflict_detected && (
                        <Alert tone="warning" title="Policy Conflict Detected">
                          {latest.conflicts.map((c, idx) => (
                            <p key={idx}>{c.reason}</p>
                          ))}
                        </Alert>
                      )}

                      {latest.suggestions.length > 0 && (
                        <div className="space-y-2.5">
                          <p className="text-xs font-semibold uppercase tracking-wider text-[var(--pd-text-secondary)]">
                            Suggested Agent Replies ({latest.suggestions.length})
                          </p>
                          {latest.suggestions.map((sug) => (
                            <div
                              key={sug.id}
                              className="rounded-[14px] border border-[var(--pd-border)] bg-[var(--pd-surface-white)] p-3.5 text-xs"
                            >
                              <div className="mb-1.5 flex items-center justify-between gap-2">
                                <span className="font-semibold text-[var(--pd-text-primary)]">
                                  {sug.title}
                                </span>
                                <Badge tone="neutral">{sug.source_doc_title}</Badge>
                              </div>
                              <p className="text-sm text-[var(--pd-text-primary)]">
                                {sug.reply_text}
                              </p>
                              <p className="mt-1.5 text-[10px] text-[var(--pd-text-secondary)]">
                                Source: {sug.source_reference}
                              </p>
                              <div className="mt-3 flex flex-wrap gap-2">
                                <Button
                                  size="sm"
                                  variant="secondary"
                                  onClick={() => void handleCopySuggestion(sug)}
                                >
                                  <Copy className="h-3 w-3" />
                                  Copy & Edit
                                </Button>
                                <Button
                                  size="sm"
                                  variant="primary"
                                  disabled={isLocked || sending}
                                  onClick={() => void handleSendSuggestionDirectly(sug)}
                                >
                                  <Check className="h-3 w-3" />
                                  Send
                                </Button>
                                <Button
                                  size="sm"
                                  variant="secondary"
                                  isLoading={speakingId === sug.id}
                                  disabled={isLocked || sending}
                                  onClick={() => void handleSpeakAndSendSuggestion(sug)}
                                >
                                  <Volume2 className="h-3 w-3" />
                                  Insert & Speak
                                </Button>
                              </div>
                            </div>
                          ))}
                        </div>
                      )}

                      {latest.preloaded_matches && latest.preloaded_matches.length > 0 && (
                        <div className="space-y-2">
                          <p className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-[var(--pd-text-secondary)]">
                            <Bot className="h-3.5 w-3.5" />
                            Pre-Stored Q&amp;A Matches ({latest.preloaded_matches.length})
                          </p>
                          {latest.preloaded_matches.map((qa) => (
                            <div
                              key={qa.id}
                              className="rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] p-3 text-xs"
                            >
                              <div className="mb-1 flex items-center justify-between gap-2">
                                <Badge tone="info">{qa.category}</Badge>
                                <span className="font-mono text-[10px] text-[var(--pd-text-secondary)]">
                                  {(qa.rerank_score * 100).toFixed(0)}% match
                                </span>
                              </div>
                              <p className="font-semibold text-[var(--pd-text-primary)]">
                                Q: {qa.question}
                              </p>
                              <p className="mt-1 text-[var(--pd-text-primary)]">
                                {qa.answer}
                              </p>
                              <div className="mt-2 flex justify-end">
                                <Button
                                  size="sm"
                                  variant="secondary"
                                  disabled={isLocked || sending}
                                  onClick={() => setDraftReply(qa.answer)}
                                >
                                  Use Answer
                                </Button>
                              </div>
                            </div>
                          ))}
                        </div>
                      )}

                      {latest.citations.length > 0 && (
                        <div className="space-y-2">
                          <p className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-[var(--pd-text-secondary)]">
                            <FileText className="h-3.5 w-3.5" />
                            Policy Cards & Citations ({latest.citations.length})
                          </p>
                          {latest.citations.map((cit) => (
                            <div
                              key={cit.chunk_id}
                              className="rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] p-3 text-xs"
                            >
                              <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
                                <span className="font-semibold text-[var(--pd-text-primary)]">
                                  {cit.doc_title} (v{cit.version})
                                </span>
                                {cit.section_title && (
                                  <Badge tone="info">{cit.section_title}</Badge>
                                )}
                                {cit.clause_id && (
                                  <Badge tone="neutral">Clause {cit.clause_id}</Badge>
                                )}
                                {cit.page_number !== null &&
                                  cit.page_number !== undefined && (
                                    <Badge tone="neutral">p.{cit.page_number}</Badge>
                                  )}
                              </div>
                              <p className="whitespace-pre-line text-[var(--pd-text-primary)]">
                                {cit.snippet}
                              </p>
                            </div>
                          ))}
                        </div>
                      )}
                    </>
                  )}
                </CardBody>
              </RoundedCard>

              {copilot.crm_prefill && (
                <RoundedCard>
                  <CardHeader
                    title="Auto CRM Prefill"
                    description={`Disposition: ${copilot.crm_prefill.disposition}`}
                  />
                  <CardBody className="space-y-2 text-xs">
                    <div className="rounded-[10px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] p-2.5">
                      <p className="font-semibold text-[var(--pd-text-primary)]">
                        {copilot.crm_prefill.detected_intent} · {copilot.crm_prefill.detected_language}
                      </p>
                      <p className="mt-1 text-[var(--pd-text-secondary)]">
                        {copilot.crm_prefill.issue_summary}
                      </p>
                      <p className="mt-1 text-[11px] font-medium text-[var(--pd-text-primary)]">
                        Compliance: {copilot.crm_prefill.compliance_passed_count}/
                        {copilot.crm_prefill.compliance_total_count} ·{" "}
                        {copilot.crm_prefill.recommended_followup}
                      </p>
                    </div>
                  </CardBody>
                </RoundedCard>
              )}

              <RoundedCard>
                <CardHeader
                  title="Recorded Agent Actions"
                  description="Audit trail persisted in PostgreSQL/SQLite"
                />
                <CardBody className="max-h-48 space-y-1.5 overflow-y-auto text-xs">
                  {snapshot.actions.length === 0 ? (
                    <p className="text-[var(--pd-text-secondary)]">
                      No actions recorded yet.
                    </p>
                  ) : (
                    snapshot.actions.slice(0, 8).map((act) => (
                      <div
                        key={act.id}
                        className="flex items-center justify-between rounded-[10px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] px-3 py-1.5"
                      >
                        <span className="font-medium text-[var(--pd-text-primary)]">
                          {act.action_type.replace(/_/g, " ")}
                        </span>
                        <span className="text-[10px] text-[var(--pd-text-secondary)]">
                          {new Date(act.created_at).toLocaleTimeString()}
                        </span>
                      </div>
                    ))
                  )}
                </CardBody>
              </RoundedCard>
            </div>
          </div>
        )}
      </div>

      <Modal
        open={newOpen}
        onClose={() => setNewOpen(false)}
        title="Start New Live Conversation"
        description="Creates a persisted WebSocket room synchronized with the Customer Simulator"
      >
        <form onSubmit={handleCreateConversation} className="space-y-4">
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
              Start Session
            </Button>
          </div>
        </form>
      </Modal>
    </AppShell>
  );
}

export default function AgentWorkspacePage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-[var(--pd-bg)]">
          <LoadingState label="Loading Live Agent Workspace..." />
        </div>
      }
    >
      <AgentWorkspaceContent />
    </Suspense>
  );
}
