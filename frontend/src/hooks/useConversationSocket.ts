"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { API_BASE_URL } from "@/lib/config";
import { api, ApiError } from "@/lib/api";
import type { CopilotSnapshot } from "@/types";

export type WsConnectionState =
  | "disconnected"
  | "connecting"
  | "connected"
  | "reconnecting";

function buildWsUrl(conversationId: string, token: string): string {
  const httpBase = API_BASE_URL.replace(/\/+$/, "");
  const wsBase = httpBase.startsWith("https://")
    ? httpBase.replace(/^https:\/\//, "wss://")
    : httpBase.replace(/^http:\/\//, "ws://");
  return `${wsBase}/ws/conversations/${conversationId}?token=${encodeURIComponent(token)}&stream_copilot=1`;
}

export function useConversationSocket(
  conversationId: string | null,
  token: string | null
) {
  const [snapshot, setSnapshot] = useState<CopilotSnapshot | null>(null);
  const [wsState, setWsState] = useState<WsConnectionState>("disconnected");
  const [streamingSuggestionText, setStreamingSuggestionText] = useState<
    string | null
  >(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const heartbeatRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const attemptRef = useRef(0);
  const manualCloseRef = useRef(false);

  const clearTimers = () => {
    if (reconnectTimerRef.current) {
      clearTimeout(reconnectTimerRef.current);
      reconnectTimerRef.current = null;
    }
    if (heartbeatRef.current) {
      clearInterval(heartbeatRef.current);
      heartbeatRef.current = null;
    }
  };

  const refreshSnapshotRest = useCallback(async () => {
    if (!conversationId || !token) return;
    try {
      const data = await api.getCopilotSnapshot(token, conversationId);
      setSnapshot(data);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load conversation");
    }
  }, [conversationId, token]);

  const connect = useCallback(() => {
    if (!conversationId || !token) return;
    clearTimers();
    if (wsRef.current) {
      manualCloseRef.current = true;
      wsRef.current.close();
    }

    manualCloseRef.current = false;
    setWsState(attemptRef.current > 0 ? "reconnecting" : "connecting");

    const ws = new WebSocket(buildWsUrl(conversationId, token));
    wsRef.current = ws;

    ws.onopen = () => {
      attemptRef.current = 0;
      setWsState("connected");
      setError(null);
      heartbeatRef.current = setInterval(() => {
        if (ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: "ping" }));
        }
      }, 20000);
    };

    ws.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data);
        if (msg.type === "copilot_stream") {
          setStreamingSuggestionText(
            msg.done ? null : String(msg.partial_text || "")
          );
        } else if (msg.type === "snapshot" && msg.data) {
          setStreamingSuggestionText(null);
          setSnapshot(msg.data as CopilotSnapshot);
          setError(null);
        } else if (msg.type === "error" && msg.detail) {
          setError(String(msg.detail));
        }
      } catch {
        // Ignore malformed frame
      }
    };

    ws.onerror = () => {
      setError("WebSocket connection interrupted");
    };

    ws.onclose = () => {
      clearTimers();
      wsRef.current = null;
      if (manualCloseRef.current) {
        setWsState("disconnected");
        return;
      }
      const delayMs = Math.min(10000, 1000 * Math.pow(2, attemptRef.current));
      attemptRef.current += 1;
      setWsState("reconnecting");
      reconnectTimerRef.current = setTimeout(() => {
        connect();
      }, delayMs);
    };
  }, [conversationId, token]);

  useEffect(() => {
    if (!conversationId || !token) {
      setSnapshot(null);
      setWsState("disconnected");
      return;
    }

    let cancelled = false;
    setLoading(true);
    api
      .getCopilotSnapshot(token, conversationId)
      .then((data) => {
        if (!cancelled) {
          setSnapshot(data);
          setError(null);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof ApiError ? err.detail : "Failed to load snapshot");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    attemptRef.current = 0;
    connect();

    return () => {
      cancelled = true;
      manualCloseRef.current = true;
      clearTimers();
      if (wsRef.current) {
        wsRef.current.close();
        wsRef.current = null;
      }
    };
  }, [conversationId, token, connect]);

  const sendWsFrameOrFallback = useCallback(
    async (
      frame: Record<string, unknown>,
      restFallback: () => Promise<CopilotSnapshot>
    ) => {
      const ws = wsRef.current;
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify(frame));
        return;
      }
      const updated = await restFallback();
      setSnapshot(updated);
    },
    []
  );

  const sendCustomerMessage = useCallback(
    async (content: string, confidenceThreshold = 0.36) => {
      if (!conversationId || !token) return;
      await sendWsFrameOrFallback(
        {
          type: "customer_message",
          content,
          confidence_threshold: confidenceThreshold,
        },
        () =>
          api.sendConversationMessage(token, conversationId, {
            sender: "customer",
            content,
            confidence_threshold: confidenceThreshold,
          })
      );
    },
    [conversationId, token, sendWsFrameOrFallback]
  );

  const sendAgentMessage = useCallback(
    async (
      content: string,
      actionType: "sent_manual_reply" | "sent_suggestion" | "edited_and_sent" = "sent_manual_reply",
      suggestionId?: string
    ) => {
      if (!conversationId || !token) return;
      await sendWsFrameOrFallback(
        {
          type: "agent_message",
          content,
          action_type: actionType,
          suggestion_id: suggestionId,
        },
        () =>
          api.sendConversationMessage(token, conversationId, {
            sender: "agent",
            content,
            action_type: actionType,
            suggestion_id: suggestionId,
          })
      );
    },
    [conversationId, token, sendWsFrameOrFallback]
  );

  const changeStatus = useCallback(
    async (status: "paused" | "active" | "closed") => {
      if (!conversationId || !token) return;
      await sendWsFrameOrFallback(
        { type: "status_change", status },
        () =>
          status === "paused"
            ? api.pauseConversation(token, conversationId)
            : status === "closed"
              ? api.closeConversation(token, conversationId)
              : api.resumeConversation(token, conversationId)
      );
    },
    [conversationId, token, sendWsFrameOrFallback]
  );

  const logAction = useCallback(
    async (actionType: string, payload: Record<string, unknown> = {}) => {
      if (!conversationId || !token) return;
      await sendWsFrameOrFallback(
        { type: "agent_action", action_type: actionType, payload },
        () =>
          api.logConversationAction(token, conversationId, {
            action_type: actionType,
            payload,
          })
      );
    },
    [conversationId, token, sendWsFrameOrFallback]
  );

  const reconnect = useCallback(() => {
    attemptRef.current = 0;
    connect();
    void refreshSnapshotRest();
  }, [connect, refreshSnapshotRest]);

  return {
    snapshot,
    wsState,
    streamingSuggestionText,
    loading,
    error,
    sendCustomerMessage,
    sendAgentMessage,
    changeStatus,
    logAction,
    reconnect,
    refreshSnapshotRest,
  };
}
