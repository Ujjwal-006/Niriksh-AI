"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { API_BASE_URL } from "@/lib/config";
import type { VoiceLifecycleState, VoiceTranscriptEvent } from "@/types";

export type SpeakerMode = "auto" | "customer" | "agent";

interface BufferedAudioFrame {
  seq: number;
  audio_b64: string;
  speaker_role?: "customer" | "agent";
  transcript_hint?: string;
  is_final?: boolean;
}

function buildVoiceWsUrl(
  conversationId: string,
  token: string,
  speakerMode: SpeakerMode
): string {
  const httpBase = API_BASE_URL.replace(/\/+$/, "");
  const wsBase = httpBase.startsWith("https://")
    ? httpBase.replace(/^https:\/\//, "wss://")
    : httpBase.replace(/^http:\/\//, "ws://");
  return `${wsBase}/ws/voice/${conversationId}?token=${encodeURIComponent(token)}&speaker_mode=${speakerMode}&sample_rate=16000`;
}

function arrayBufferToBase64(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer);
  let binary = "";
  for (let i = 0; i < bytes.byteLength; i++) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary);
}

function createSyntheticPcm16(durationMs = 450, freqHz = 340): ArrayBuffer {
  const sampleRate = 16000;
  const totalSamples = Math.floor((sampleRate * durationMs) / 1000);
  const pcm = new Int16Array(totalSamples);
  for (let i = 0; i < totalSamples; i++) {
    const env = Math.sin((Math.PI * i) / totalSamples);
    const val = Math.sin((2 * Math.PI * freqHz * i) / sampleRate) * 0.45 * env;
    pcm[i] = Math.round(val * 32767);
  }
  return pcm.buffer;
}

export function useVoiceStream(
  conversationId: string | null,
  token: string | null,
  onSnapshot?: () => void
) {
  const [voiceState, setVoiceState] = useState<VoiceLifecycleState>("idle");
  const [providerMode, setProviderMode] = useState<string>("dev_fallback_stt");
  const [speakerMode, setSpeakerModeState] = useState<SpeakerMode>("auto");
  const [audioLevel, setAudioLevel] = useState<number>(0);
  const [bufferedCount, setBufferedCount] = useState<number>(0);
  const [interimTranscript, setInterimTranscript] =
    useState<VoiceTranscriptEvent | null>(null);
  const [transcriptEvents, setTranscriptEvents] = useState<
    VoiceTranscriptEvent[]
  >([]);
  const [voiceError, setVoiceError] = useState<string | null>(null);

  const wsRef = useRef<WebSocket | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const workletNodeRef = useRef<AudioWorkletNode | null>(null);
  const bufferQueueRef = useRef<BufferedAudioFrame[]>([]);
  const seqRef = useRef<number>(0);
  const reconnectTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const shouldKeepOpenRef = useRef<boolean>(false);
  const speakerModeRef = useRef<SpeakerMode>("auto");

  const cleanupAudioGraph = useCallback(async () => {
    if (workletNodeRef.current) {
      workletNodeRef.current.disconnect();
      workletNodeRef.current = null;
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    if (audioCtxRef.current) {
      try {
        await audioCtxRef.current.close();
      } catch {
        // Ignore already-closed AudioContext
      }
      audioCtxRef.current = null;
    }
    setAudioLevel(0);
  }, []);

  const flushBufferedAudio = useCallback(() => {
    const ws = wsRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    if (bufferQueueRef.current.length === 0) return;

    const batch = bufferQueueRef.current.splice(0, bufferQueueRef.current.length);
    setBufferedCount(0);
    ws.send(JSON.stringify({ type: "flush_buffer", chunks: batch }));
  }, []);

  const connectVoiceSocket = useCallback((): Promise<WebSocket> => {
    return new Promise((resolve, reject) => {
      if (!conversationId || !token) {
        reject(new Error("Missing conversation or token"));
        return;
      }
      if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
        resolve(wsRef.current);
        return;
      }

      const ws = new WebSocket(
        buildVoiceWsUrl(conversationId, token, speakerModeRef.current)
      );
      wsRef.current = ws;

      ws.onopen = () => {
        setVoiceError(null);
        flushBufferedAudio();
        resolve(ws);
      };

      ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data);
          if (msg.type === "voice_ready") {
            setProviderMode(String(msg.provider || "dev_fallback_stt"));
          } else if (msg.type === "voice_lifecycle") {
            if (msg.state) setVoiceState(msg.state as VoiceLifecycleState);
            if (msg.provider) setProviderMode(String(msg.provider));
          } else if (msg.type === "voice_transcript" && msg.data) {
            const ev = msg.data as VoiceTranscriptEvent;
            if (ev.is_final) {
              setInterimTranscript(null);
              setTranscriptEvents((prev) => [...prev.slice(-49), ev]);
              onSnapshot?.();
            } else {
              setInterimTranscript(ev);
            }
          } else if (msg.type === "snapshot") {
            onSnapshot?.();
          } else if (msg.type === "voice_error") {
            setVoiceError(String(msg.detail || "Voice stream interruption"));
            if (!msg.recoverable) {
              setVoiceState("interrupted");
            }
          }
        } catch {
          // Ignore malformed WS text frame
        }
      };

      ws.onerror = () => {
        setVoiceError("Voice WebSocket connection interrupted; buffering audio.");
        reject(new Error("Voice WebSocket error"));
      };

      ws.onclose = () => {
        wsRef.current = null;
        if (shouldKeepOpenRef.current) {
          setVoiceState("reconnecting");
          reconnectTimerRef.current = setTimeout(() => {
            void connectVoiceSocket().catch(() => {});
          }, 1500);
        }
      };
    });
  }, [conversationId, token, flushBufferedAudio, onSnapshot]);

  const enqueueOrSendPcm = useCallback((pcmBuffer: ArrayBuffer) => {
    seqRef.current += 1;
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(pcmBuffer);
      return;
    }
    const frame: BufferedAudioFrame = {
      seq: seqRef.current,
      audio_b64: arrayBufferToBase64(pcmBuffer),
      speaker_role:
        speakerModeRef.current === "auto" ? undefined : speakerModeRef.current,
    };
    const next = [...bufferQueueRef.current, frame].slice(-60);
    bufferQueueRef.current = next;
    setBufferedCount(next.length);
  }, []);

  const startVoice = useCallback(async () => {
    if (!conversationId || !token) return;
    setVoiceError(null);
    shouldKeepOpenRef.current = true;

    try {
      const ws = await connectVoiceSocket();
      ws.send(
        JSON.stringify({
          type: "start_voice",
          speaker_mode: speakerModeRef.current,
        })
      );

      if (
        typeof navigator === "undefined" ||
        !navigator.mediaDevices ||
        !navigator.mediaDevices.getUserMedia
      ) {
        setVoiceState("streaming");
        setVoiceError(
          "Browser microphone API unavailable; use Simulate Voice Turn to stream synthetic PCM16 audio."
        );
        return;
      }

      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
        },
      });
      streamRef.current = stream;

      stream.getAudioTracks().forEach((track) => {
        track.onended = () => {
          setVoiceError("Microphone track ended unexpectedly.");
          setVoiceState("interrupted");
          if (wsRef.current?.readyState === WebSocket.OPEN) {
            wsRef.current.send(
              JSON.stringify({
                type: "audio_interrupted",
                reason: "microphone_track_ended",
              })
            );
          }
        };
      });

      const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      const ctx = new AudioCtx();
      audioCtxRef.current = ctx;

      await ctx.audioWorklet.addModule("/worklets/pcm-processor.js");
      const source = ctx.createMediaStreamSource(stream);
      const workletNode = new AudioWorkletNode(ctx, "pcm-16k-processor");
      workletNodeRef.current = workletNode;

      workletNode.port.onmessage = (event) => {
        const data = event.data as {
          type: string;
          buffer: ArrayBuffer;
          rms?: number;
        };
        if (data?.type === "pcm16" && data.buffer) {
          setAudioLevel(Math.min(1, Number(data.rms || 0) * 6));
          enqueueOrSendPcm(data.buffer);
        }
      };

      source.connect(workletNode);
      setVoiceState("streaming");
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : "Unable to start microphone capture";
      setVoiceError(msg);
      setVoiceState("interrupted");
    }
  }, [conversationId, token, connectVoiceSocket, enqueueOrSendPcm]);

  const pauseVoice = useCallback(() => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "pause_voice" }));
    }
    setVoiceState("paused");
  }, []);

  const resumeVoice = useCallback(() => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "resume_voice" }));
    }
    flushBufferedAudio();
    setVoiceState("streaming");
  }, [flushBufferedAudio]);

  const stopVoice = useCallback(async () => {
    shouldKeepOpenRef.current = false;
    if (reconnectTimerRef.current) {
      clearTimeout(reconnectTimerRef.current);
      reconnectTimerRef.current = null;
    }
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "stop_voice" }));
      wsRef.current.close();
    }
    wsRef.current = null;
    await cleanupAudioGraph();
    setInterimTranscript(null);
    setVoiceState("stopped");
  }, [cleanupAudioGraph]);

  const setSpeakerMode = useCallback((mode: SpeakerMode) => {
    speakerModeRef.current = mode;
    setSpeakerModeState(mode);
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(
        JSON.stringify({ type: "speaker_hint", speaker_mode: mode })
      );
    }
  }, []);

  const sendSyntheticVoiceClip = useCallback(
    async (
      transcriptText: string,
      role: "customer" | "agent" = "customer"
    ) => {
      if (!conversationId || !token) return;
      try {
        const ws = await connectVoiceSocket();
        seqRef.current += 1;
        const pcm = createSyntheticPcm16(480, role === "customer" ? 340 : 260);
        ws.send(
          JSON.stringify({
            type: "audio_chunk",
            seq: seqRef.current,
            audio_b64: arrayBufferToBase64(pcm),
            speaker_role: role,
            transcript_hint: transcriptText,
            is_final: true,
          })
        );
      } catch (err) {
        setVoiceError(
          err instanceof Error ? err.message : "Failed to stream synthetic voice turn"
        );
      }
    },
    [conversationId, token, connectVoiceSocket]
  );

  useEffect(() => {
    return () => {
      shouldKeepOpenRef.current = false;
      if (reconnectTimerRef.current) clearTimeout(reconnectTimerRef.current);
      if (wsRef.current) wsRef.current.close();
      void cleanupAudioGraph();
    };
  }, [cleanupAudioGraph]);

  return {
    voiceState,
    providerMode,
    speakerMode,
    audioLevel,
    bufferedCount,
    interimTranscript,
    transcriptEvents,
    voiceError,
    startVoice,
    pauseVoice,
    resumeVoice,
    stopVoice,
    setSpeakerMode,
    sendSyntheticVoiceClip,
  };
}
