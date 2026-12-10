"use client";

import React, { useState } from "react";
import {
  AudioLines,
  Mic,
  MicOff,
  Pause,
  Play,
  Square,
  Volume2,
} from "lucide-react";
import { Alert, Badge, Button, RoundedCard, Select } from "@/components/ui";
import type { SpeakerMode } from "@/hooks/useVoiceStream";
import type {
  SpeechAnalytics,
  VoiceLifecycleState,
  VoiceTranscriptEvent,
} from "@/types";

interface VoiceControlsBarProps {
  defaultRole?: SpeakerMode;
  disabled?: boolean;
  voiceState: VoiceLifecycleState;
  providerMode: string;
  speakerMode: SpeakerMode;
  audioLevel: number;
  bufferedCount: number;
  interimTranscript: VoiceTranscriptEvent | null;
  transcriptEvents: VoiceTranscriptEvent[];
  speechAnalytics?: SpeechAnalytics | null;
  voiceError: string | null;
  onStart: () => Promise<void>;
  onPause: () => void;
  onResume: () => void;
  onStop: () => Promise<void>;
  onSpeakerModeChange: (mode: SpeakerMode) => void;
  onSendSyntheticClip: (text: string, role: "customer" | "agent") => Promise<void>;
}

export function VoiceControlsBar({
  defaultRole = "customer",
  disabled = false,
  voiceState,
  providerMode,
  speakerMode,
  audioLevel,
  bufferedCount,
  interimTranscript,
  transcriptEvents,
  speechAnalytics,
  voiceError,
  onStart,
  onPause,
  onResume,
  onStop,
  onSpeakerModeChange,
  onSendSyntheticClip,
}: VoiceControlsBarProps) {
  const [clipText, setClipText] = useState(
    defaultRole === "agent"
      ? "Thank you for verifying your account. Per our Refund Policy, duplicate charges are refunded within 3 to 5 business days."
      : "Hi, I noticed a duplicate charge on invoice 8821 and want to check my refund status."
  );

  const isStreaming = voiceState === "streaming";
  const isPaused = voiceState === "paused";
  const latestTurns = transcriptEvents.slice(-3);

  return (
    <RoundedCard className="p-3.5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-[var(--pd-text-primary)]">
            <AudioLines className="h-4 w-4" />
            Voice Stream (AudioWorklet 16kHz PCM)
          </div>
          <Badge
            tone={
              isStreaming
                ? "success"
                : voiceState === "interrupted" || voiceState === "reconnecting"
                  ? "warning"
                  : "neutral"
            }
          >
            {voiceState}
          </Badge>
          <Badge tone="info">{providerMode}</Badge>
          {speechAnalytics?.latest_language && (
            <Badge tone="neutral">Lang: {speechAnalytics.latest_language}</Badge>
          )}
          {speechAnalytics && (
            <Badge tone="neutral">
              Talk:Listen {speechAnalytics.talk_to_listen_ratio.toFixed(2)} · Dead-Air{" "}
              {speechAnalytics.dead_air_count}
            </Badge>
          )}
          {bufferedCount > 0 && (
            <Badge tone="warning">Buffered: {bufferedCount} chunks</Badge>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="w-36">
            <Select
              value={speakerMode}
              onChange={(e) => onSpeakerModeChange(e.target.value as SpeakerMode)}
              options={[
                { value: "auto", label: "Diarize: Auto" },
                { value: "customer", label: "Speaker: Customer" },
                { value: "agent", label: "Speaker: Agent" },
              ]}
            />
          </div>

          {!isStreaming && !isPaused ? (
            <Button
              size="sm"
              variant="primary"
              disabled={disabled}
              onClick={() => void onStart()}
            >
              <Mic className="h-3.5 w-3.5" />
              Start Voice
            </Button>
          ) : (
            <>
              {isStreaming ? (
                <Button size="sm" variant="secondary" onClick={onPause}>
                  <Pause className="h-3.5 w-3.5" />
                  Pause Mic
                </Button>
              ) : (
                <Button size="sm" variant="primary" onClick={onResume}>
                  <Play className="h-3.5 w-3.5" />
                  Resume Mic
                </Button>
              )}
              <Button size="sm" variant="destructive" onClick={() => void onStop()}>
                <Square className="h-3.5 w-3.5" />
                Stop Voice
              </Button>
            </>
          )}
        </div>
      </div>

      {/* Audio Level Meter + Quick Synthetic PCM16 Stream Clip for headless/mic-less demos */}
      <div className="mt-3 grid gap-2.5 lg:grid-cols-[200px_1fr]">
        <div className="flex items-center gap-2 rounded-[10px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] px-2.5 py-1.5">
          {isStreaming ? (
            <Volume2 className="h-3.5 w-3.5 shrink-0 text-[var(--pd-text-primary)]" />
          ) : (
            <MicOff className="h-3.5 w-3.5 shrink-0 text-[var(--pd-text-secondary)]" />
          )}
          <div className="h-2 flex-1 overflow-hidden rounded-full bg-[#d2d0d0]">
            <div
              className="h-full bg-[#111111] transition-all duration-100"
              style={{ width: `${Math.round(audioLevel * 100)}%` }}
            />
          </div>
          <span className="font-mono text-[10px] text-[var(--pd-text-secondary)]">
            {Math.round(audioLevel * 100)}%
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <input
            type="text"
            value={clipText}
            disabled={disabled}
            onChange={(e) => setClipText(e.target.value)}
            placeholder="Spoken utterance phrase for PCM16 WebSocket test..."
            className="min-w-[220px] flex-1 rounded-[10px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] px-3 py-1.5 text-xs text-[var(--pd-text-primary)] focus:border-[var(--pd-primary)] focus:bg-[var(--pd-surface-white)] focus:outline-none"
          />
          <Button
            size="sm"
            variant="secondary"
            disabled={disabled || !clipText.trim()}
            onClick={() =>
              void onSendSyntheticClip(
                clipText.trim(),
                defaultRole === "agent" ? "agent" : "customer"
              )
            }
          >
            Stream PCM16 Voice Turn
          </Button>
        </div>
      </div>

      {voiceError && (
        <div className="mt-2">
          <Alert tone="warning">{voiceError}</Alert>
        </div>
      )}

      {(interimTranscript || latestTurns.length > 0) && (
        <div className="mt-2.5 space-y-1.5 rounded-[10px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] p-2.5 text-xs">
          <p className="text-[10px] font-semibold uppercase tracking-wider text-[var(--pd-text-secondary)]">
            Live Diarized Voice Transcript
          </p>
          {latestTurns.map((seg, i) => (
            <div key={`${seg.sequence}-${i}`} className="flex items-start justify-between gap-2">
              <div>
                <span className="font-semibold text-[var(--pd-text-primary)]">
                  [{seg.speaker_label}]
                </span>{" "}
                <span className="text-[var(--pd-text-primary)]">{seg.text}</span>
              </div>
              <span className="shrink-0 font-mono text-[10px] text-[var(--pd-text-secondary)]">
                {seg.start_ms}–{seg.end_ms}ms
              </span>
            </div>
          ))}
          {interimTranscript && (
            <div className="flex items-start justify-between gap-2 opacity-70 italic">
              <div>
                <span className="font-semibold">
                  [{interimTranscript.speaker_label} · interim]
                </span>{" "}
                <span>{interimTranscript.text}</span>
              </div>
              <span className="shrink-0 font-mono text-[10px]">
                {interimTranscript.end_ms}ms
              </span>
            </div>
          )}
        </div>
      )}
    </RoundedCard>
  );
}
