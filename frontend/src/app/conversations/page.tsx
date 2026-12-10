"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useAuth } from "@/contexts/AuthContext";
import { api, ApiError } from "@/lib/api";
import type { ConversationItem } from "@/types";
import { AppShell } from "@/components/layout/AppShell";
import {
  Alert,
  Badge,
  Button,
  CardBody,
  CardHeader,
  Drawer,
  EmptyState,
  LoadingState,
  RoundedCard,
  SearchInput,
  Select,
  StatusIndicator,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeaderCell,
  TableRow,
} from "@/components/ui";

function formatDuration(seconds?: number | null) {
  if (seconds === null || seconds === undefined) return "Active";
  const mins = Math.floor(seconds / 60);
  const secs = seconds % 60;
  return `${mins}m ${secs}s`;
}

export default function ConversationsPage() {
  const { token } = useAuth();
  const [items, setItems] = useState<ConversationItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const pageSize = 15;

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [channelFilter, setChannelFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");

  const [selected, setSelected] = useState<ConversationItem | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const loadConversations = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    try {
      const data = await api.listConversationsPaged(token, {
        page,
        page_size: pageSize,
        channel: channelFilter !== "all" ? channelFilter : undefined,
        status: statusFilter !== "all" ? statusFilter : undefined,
        q: search.trim() || undefined,
      });
      setItems(data.items);
      setTotal(data.total);
      setTotalPages(data.total_pages);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load conversations");
    } finally {
      setLoading(false);
    }
  }, [token, page, channelFilter, statusFilter, search]);

  useEffect(() => {
    void loadConversations();
  }, [loadConversations]);

  const openDetail = async (conv: ConversationItem) => {
    setSelected(conv);
    if (!token) return;
    setDetailLoading(true);
    try {
      const detail = await api.getConversationDetail(token, conv.id);
      setSelected(detail);
    } catch {
      // Keep summary if detail fails
    } finally {
      setDetailLoading(false);
    }
  };

  return (
    <AppShell
      title="Conversation History"
      breadcrumbs={["Conversations"]}
      searchValue={search}
      onSearchChange={(val) => {
        setPage(1);
        setSearch(val);
      }}
    >
      <div className="space-y-4">
        {error && <Alert tone="error">{error}</Alert>}

        <RoundedCard>
          <CardHeader
            title="All Support Conversations"
            description="SQL-paginated conversation history with channel, intent, sentiment, and redacted transcript inspection."
            action={
              <div className="flex flex-wrap items-center gap-2">
                <div className="w-48">
                  <SearchInput
                    placeholder="Filter customer..."
                    value={search}
                    onChange={(e) => {
                      setPage(1);
                      setSearch(e.target.value);
                    }}
                  />
                </div>
                <div className="w-36">
                  <Select
                    value={channelFilter}
                    onChange={(e) => {
                      setPage(1);
                      setChannelFilter(e.target.value);
                    }}
                    options={[
                      { value: "all", label: "All Channels" },
                      { value: "chat", label: "Chat" },
                      { value: "voice", label: "Voice" },
                      { value: "simulator", label: "Simulator" },
                    ]}
                  />
                </div>
                <div className="w-36">
                  <Select
                    value={statusFilter}
                    onChange={(e) => {
                      setPage(1);
                      setStatusFilter(e.target.value);
                    }}
                    options={[
                      { value: "all", label: "All Statuses" },
                      { value: "active", label: "Active" },
                      { value: "paused", label: "Paused" },
                      { value: "closed", label: "Closed" },
                    ]}
                  />
                </div>
              </div>
            }
          />
          <CardBody className="p-0">
            {loading ? (
              <LoadingState label="Loading conversations..." />
            ) : items.length === 0 ? (
              <EmptyState
                title="No conversations matched"
                description="Create a conversation in Agent Workspace or Simulator, or adjust filters."
              />
            ) : (
              <>
                <Table>
                  <TableHead>
                    <tr>
                      <TableHeaderCell>Customer</TableHeaderCell>
                      <TableHeaderCell>Agent</TableHeaderCell>
                      <TableHeaderCell>Channel</TableHeaderCell>
                      <TableHeaderCell>Intent</TableHeaderCell>
                      <TableHeaderCell>Sentiment</TableHeaderCell>
                      <TableHeaderCell>Status</TableHeaderCell>
                      <TableHeaderCell>Duration</TableHeaderCell>
                    </tr>
                  </TableHead>
                  <TableBody>
                    {items.map((conv) => (
                      <TableRow
                        key={conv.id}
                        className="cursor-pointer"
                        onClick={() => void openDetail(conv)}
                      >
                        <TableCell>
                          <p className="font-semibold text-[var(--pd-text-primary)]">
                            {conv.customer_name}
                          </p>
                          <p className="font-mono text-[11px] text-[var(--pd-text-secondary)]">
                            {conv.customer_id}
                          </p>
                        </TableCell>
                        <TableCell className="text-[var(--pd-text-secondary)]">
                          {conv.agent_name || "Unassigned"}
                        </TableCell>
                        <TableCell>
                          <Badge tone="neutral">{conv.channel}</Badge>
                        </TableCell>
                        <TableCell>{conv.detected_intent || "general"}</TableCell>
                        <TableCell>
                          <Badge
                            tone={
                              conv.overall_sentiment === "angry" ||
                              conv.overall_sentiment === "frustrated"
                                ? "warning"
                                : "neutral"
                            }
                          >
                            {conv.overall_sentiment || "neutral"}
                          </Badge>
                        </TableCell>
                        <TableCell>
                          <StatusIndicator status={conv.status} />
                        </TableCell>
                        <TableCell className="font-mono text-xs text-[var(--pd-text-secondary)]">
                          {formatDuration(conv.duration_seconds)}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>

                <div className="flex items-center justify-between border-t border-[var(--pd-border)] px-4 py-3 text-xs text-[var(--pd-text-secondary)]">
                  <span>
                    Showing page {page} of {totalPages} ({total} total conversations)
                  </span>
                  <div className="flex items-center gap-2">
                    <Button
                      size="sm"
                      variant="secondary"
                      disabled={page <= 1}
                      onClick={() => setPage((p) => Math.max(1, p - 1))}
                    >
                      Previous
                    </Button>
                    <Button
                      size="sm"
                      variant="secondary"
                      disabled={page >= totalPages}
                      onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                    >
                      Next
                    </Button>
                  </div>
                </div>
              </>
            )}
          </CardBody>
        </RoundedCard>
      </div>

      <Drawer
        open={Boolean(selected)}
        onClose={() => setSelected(null)}
        title={selected ? `${selected.customer_name} (${selected.customer_id})` : "Conversation"}
        subtitle={
          selected
            ? `Channel: ${selected.channel} · Status: ${selected.status}`
            : undefined
        }
      >
        {detailLoading ? (
          <LoadingState label="Loading sanitized transcript..." />
        ) : !selected?.messages || selected.messages.length === 0 ? (
          <EmptyState
            title="No messages yet"
            description="Messages sent over text or voice will appear here once recorded."
          />
        ) : (
          <div className="space-y-3">
            {selected.messages.map((msg) => (
              <div
                key={msg.id}
                className="rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] p-3 text-xs"
              >
                <div className="mb-1 flex items-center justify-between text-[var(--pd-text-secondary)]">
                  <span className="font-semibold uppercase text-[var(--pd-text-primary)]">
                    {msg.sender}
                  </span>
                  <span className="font-mono">
                    {new Date(msg.timestamp).toLocaleTimeString()}
                  </span>
                </div>
                <p className="text-sm text-[var(--pd-text-primary)]">
                  {msg.text_redacted}
                </p>
              </div>
            ))}
          </div>
        )}
      </Drawer>
    </AppShell>
  );
}
