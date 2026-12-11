"use client";

import React, { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, MessageSquarePlus, Send } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Card, StatusBadge } from "@/components/ui";

interface ToolCallLog {
  execution_id?: string;
  tool: string;
  status: string;
  duration_ms: number;
}

interface PendingApproval {
  execution_id: string;
  proposal: {
    estimated_total_amount: number;
    store_code: string;
    items: Array<{ sku: string; ordered_qty: number }>;
  };
}

interface ChatTurn {
  role: "user" | "assistant";
  content: string;
  provider_used?: string;
  tool_calls?: ToolCallLog[];
  evidence?: Array<{ tool: string; status: string; output: unknown }>;
  pending_approval?: PendingApproval | null;
}

interface ConversationSummary {
  id: string;
  title: string;
  updated_at: string;
}

interface StoredMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  evidence?: Array<{ tool: string; status: string; output: unknown }> | null;
  tool_calls?: ToolCallLog[] | null;
  pending_approval?: PendingApproval | null;
}

export default function CopilotPage() {
  const { locale, formatMoney, formatDateTime } = useI18n();
  const isVi = locale === "vi";
  const qc = useQueryClient();

  const [convId, setConvId] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState<ChatTurn[]>([]);
  const [busy, setBusy] = useState(false);
  const [openEvidenceIdx, setOpenEvidenceIdx] = useState<Record<number, boolean>>({});

  const { data: conversations = [] } = useQuery({
    queryKey: ["copilot-conversations"],
    queryFn: () => apiFetch<ConversationSummary[]>("/copilot/conversations"),
  });

  const loadConversation = async (id: string) => {
    const msgs = await apiFetch<StoredMessage[]>(`/copilot/conversations/${id}/messages`);
    setConvId(id);
    setMessages(
      msgs.map((m) => ({
        role: m.role,
        content: m.content,
        tool_calls: m.tool_calls ?? undefined,
        evidence: m.evidence ?? undefined,
        pending_approval: m.pending_approval ?? undefined,
      }))
    );
  };

  const startNewChat = () => {
    setConvId(null);
    setMessages([]);
    setOpenEvidenceIdx({});
  };

  const sendMessage = async (text: string) => {
    if (!text.trim() || busy) return;
    setMessages((prev) => [...prev, { role: "user", content: text }, { role: "assistant", content: isVi ? "Đang phân tích dữ liệu..." : "Analyzing tools...", tool_calls: [] }]);
    setInput("");
    setBusy(true);

    const updateLastAssistant = (updater: (cur: ChatTurn) => ChatTurn) => {
      setMessages((prev) => {
        const next = [...prev];
        const lastIdx = next.length - 1;
        if (lastIdx >= 0 && next[lastIdx].role === "assistant") {
          next[lastIdx] = updater(next[lastIdx]);
        }
        return next;
      });
    };

    try {
      const res = await apiFetch<Response>("/copilot/chat/stream", {
        method: "POST",
        rawResponse: true,
        body: JSON.stringify({ message: text, conversation_id: convId, locale }),
      });

      const reader = res.body?.getReader();
      if (!reader) {
        const fallback = await apiFetch<{
          conversation_id: string;
          provider_used: string;
          content: string;
          tool_calls: ToolCallLog[];
          evidence?: ChatTurn["evidence"];
          pending_approval: PendingApproval | null;
        }>("/copilot/chat", {
          method: "POST",
          body: JSON.stringify({ message: text, conversation_id: convId, locale }),
        });
        setConvId(fallback.conversation_id);
        updateLastAssistant(() => ({
          role: "assistant",
          content: fallback.content,
          provider_used: fallback.provider_used,
          tool_calls: fallback.tool_calls,
          evidence: fallback.evidence,
          pending_approval: fallback.pending_approval,
        }));
      } else {
        const decoder = new TextDecoder();
        let buffer = "";
        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const frames = buffer.split("\n\n");
          buffer = frames.pop() ?? "";
          for (const frame of frames) {
            if (!frame.trim()) continue;
            let evType = "message";
            let dataStr = "";
            for (const line of frame.split("\n")) {
              if (line.startsWith("event:")) evType = line.slice(6).trim();
              else if (line.startsWith("data:")) dataStr += line.slice(5).trim();
            }
            if (!dataStr) continue;
            try {
              const parsed = JSON.parse(dataStr);
              if (evType === "tool_call") {
                const tc = parsed as ToolCallLog;
                updateLastAssistant((cur) => ({
                  ...cur,
                  tool_calls: [...(cur.tool_calls ?? []), tc],
                }));
              } else if (evType === "message") {
                setConvId(parsed.conversation_id);
                updateLastAssistant(() => ({
                  role: "assistant",
                  content: parsed.content,
                  provider_used: parsed.provider_used,
                  tool_calls: parsed.tool_calls,
                  evidence: parsed.evidence,
                  pending_approval: parsed.pending_approval,
                }));
              }
            } catch {
              // Ignore partial non-JSON frames
            }
          }
        }
      }
      await qc.invalidateQueries({ queryKey: ["copilot-conversations"] });
    } catch (err) {
      updateLastAssistant(() => ({
        role: "assistant",
        content: err instanceof Error ? err.message : "Error",
      }));
    } finally {
      setBusy(false);
    }
  };

  const resolveApproval = async (execId: string, approve: boolean) => {
    const res = await apiFetch<{ status: string; po_number?: string }>(
      `/copilot/approvals/${execId}/${approve ? "approve" : "reject"}`,
      { method: "POST" }
    );
    setMessages((prev) => [
      ...prev,
      {
        role: "assistant",
        content: approve
          ? `Approved! Draft Purchase Order ${res.po_number ?? ""} created.`
          : "Draft PO proposal rejected by user.",
      },
    ]);
  };

  const quickPrompts = isVi
    ? [
        "Sản phẩm nào có nguy cơ hết hàng tuần tới?",
        "Tối ưu kế hoạch mua hàng với ngân sách 5 triệu VND",
        "Sản phẩm nào nên ngừng nhập?",
        "Tạo đơn đặt hàng nháp cho các sản phẩm được đề xuất",
      ]
    : [
        "Which products are likely to run out next week?",
        "Optimize my purchasing plan with a budget of 5 million VND",
        "Which products should I stop purchasing?",
        "Create a draft purchase order for the recommended products",
      ];

  const renderInline = (line: string) => {
    const parts = line.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
    return parts.map((part, i) => {
      if (part.startsWith("**") && part.endsWith("**")) {
        return (
          <strong key={i} className="font-semibold">
            {part.slice(2, -2)}
          </strong>
        );
      }
      if (part.startsWith("`") && part.endsWith("`")) {
        return (
          <code
            key={i}
            className="rounded bg-slate-200/80 px-1 py-0.5 font-mono text-[11px] dark:bg-zinc-800"
          >
            {part.slice(1, -1)}
          </code>
        );
      }
      return <span key={i}>{part}</span>;
    });
  };

  const renderMessageContent = (content: string) => {
    const lines = content.split("\n");
    return (
      <div className="space-y-1">
        {lines.map((line, i) => {
          const trimmed = line.trim();
          if (!trimmed) return <div key={i} className="h-1" />;
          if (trimmed.startsWith("- ")) {
            return (
              <div key={i} className="flex gap-1.5 pl-1">
                <span className="select-none text-emerald-600 dark:text-emerald-400">•</span>
                <span>{renderInline(trimmed.slice(2))}</span>
              </div>
            );
          }
          return <div key={i}>{renderInline(line)}</div>;
        })}
      </div>
    );
  };

  return (
    <div className="flex h-[calc(100vh-8rem)] gap-4">
      <Card className="hidden w-64 shrink-0 flex-col p-3 lg:flex">
        <button
          type="button"
          onClick={startNewChat}
          className="mb-3 flex items-center justify-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
        >
          <MessageSquarePlus className="h-4 w-4" />
          <span>{isVi ? "Cuộc trò chuyện mới" : "New Chat"}</span>
        </button>
        <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
          {isVi ? "Lịch sử hội thoại" : "Conversation History"}
        </div>
        <div className="flex-1 space-y-1 overflow-y-auto text-xs">
          {conversations.length === 0 ? (
            <div className="py-4 text-center text-slate-400">
              {isVi ? "Chưa có hội thoại nào." : "No conversations yet."}
            </div>
          ) : (
            conversations.map((c) => (
              <button
                key={c.id}
                type="button"
                onClick={() => loadConversation(c.id)}
                className={`w-full rounded-lg px-2.5 py-2 text-left transition-colors ${
                  convId === c.id
                    ? "bg-emerald-50 font-semibold text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300"
                    : "text-slate-600 hover:bg-slate-100 dark:text-zinc-300 dark:hover:bg-zinc-800"
                }`}
              >
                <div className="truncate">{c.title}</div>
                <div className="text-[10px] text-slate-400">{formatDateTime(c.updated_at)}</div>
              </button>
            ))
          )}
        </div>
      </Card>

      <div className="flex min-w-0 flex-1 flex-col gap-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-bold">Stocky AI Copilot</h1>
            <button
              type="button"
              onClick={startNewChat}
              className="rounded-md border border-slate-200 px-2 py-1 text-xs font-medium lg:hidden dark:border-zinc-700"
            >
              {isVi ? "+ Mới" : "+ New"}
            </button>
          </div>
          <StatusBadge label="SSE Streaming + Tool-Grounded + HITL" variant="emerald" />
        </div>

        <div className="flex flex-wrap gap-2">
          {quickPrompts.map((q) => (
            <button
              key={q}
              type="button"
              onClick={() => sendMessage(q)}
              className="rounded-full border border-emerald-200 bg-emerald-50/70 px-3 py-1 text-xs font-medium text-emerald-800 hover:bg-emerald-100 dark:border-emerald-900 dark:bg-emerald-950/50 dark:text-emerald-300"
            >
              {q}
            </button>
          ))}
        </div>

        <Card className="flex-1 space-y-4 overflow-y-auto">
          {messages.length === 0 && (
            <div className="py-12 text-center text-xs text-slate-400">
              {isVi
                ? "Hỏi Stocky AI Copilot về tồn kho, dự báo, tối ưu ngân sách hoặc tạo đơn nháp."
                : "Ask Stocky AI Copilot about stockouts, forecasts, budget optimization, or draft POs."}
            </div>
          )}
          {messages.map((m, idx) => (
            <div key={idx} className={`flex flex-col ${m.role === "user" ? "items-end" : "items-start"}`}>
              <div
                className={`max-w-2xl rounded-xl px-4 py-3 text-xs leading-relaxed ${
                  m.role === "user"
                    ? "whitespace-pre-wrap bg-emerald-600 text-white"
                    : "border border-slate-200 bg-slate-50 text-slate-800 dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-100"
                }`}
              >
                {m.role === "user" ? m.content : renderMessageContent(m.content)}
              </div>
              {m.tool_calls && m.tool_calls.length > 0 && (
                <div className="mt-1 flex flex-wrap gap-1.5">
                  {m.tool_calls.map((tc, i) => (
                    <StatusBadge key={i} label={`${tc.tool} (${tc.status}, ${tc.duration_ms}ms)`} variant="slate" />
                  ))}
                </div>
              )}
              {m.evidence && m.evidence.length > 0 && (
                <div className="mt-1.5 max-w-2xl text-[11px]">
                  <button
                    type="button"
                    onClick={() => setOpenEvidenceIdx((prev) => ({ ...prev, [idx]: !prev[idx] }))}
                    className="inline-flex items-center gap-1 font-medium text-emerald-700 hover:underline dark:text-emerald-400"
                  >
                    {openEvidenceIdx[idx] ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
                    <span>{isVi ? `Dữ liệu bằng chứng (${m.evidence.length} công cụ)` : `Tool Evidence (${m.evidence.length})`}</span>
                  </button>
                  {openEvidenceIdx[idx] && (
                    <pre className="mt-1 max-h-48 overflow-auto rounded-lg border border-slate-200 bg-white p-2 text-[10px] dark:border-zinc-800 dark:bg-zinc-900">
                      {JSON.stringify(m.evidence, null, 2)}
                    </pre>
                  )}
                </div>
              )}
              {m.pending_approval && (
                <div className="mt-2 rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs dark:border-amber-800 dark:bg-amber-950/40">
                  <div className="font-semibold">
                    HITL Approval: {m.pending_approval.proposal.store_code} · {formatMoney(m.pending_approval.proposal.estimated_total_amount)}
                  </div>
                  <div className="mt-1 text-slate-600 dark:text-zinc-300">
                    {m.pending_approval.proposal.items.map((it) => `${it.sku} x${it.ordered_qty}`).join(", ")}
                  </div>
                  <div className="mt-2 flex gap-2">
                    <button
                      type="button"
                      onClick={() => resolveApproval(m.pending_approval!.execution_id, true)}
                      className="rounded-md bg-emerald-600 px-3 py-1 font-semibold text-white hover:bg-emerald-700"
                    >
                      {isVi ? "Phê duyệt tạo PO nháp" : "Approve Draft PO"}
                    </button>
                    <button
                      type="button"
                      onClick={() => resolveApproval(m.pending_approval!.execution_id, false)}
                      className="rounded-md border border-slate-300 px-3 py-1 font-medium dark:border-zinc-700"
                    >
                      {isVi ? "Từ chối" : "Reject"}
                    </button>
                  </div>
                </div>
              )}
            </div>
          ))}
        </Card>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            sendMessage(input);
          }}
          className="flex gap-2"
        >
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={isVi ? "Nhập câu hỏi nghiệp vụ..." : "Ask an inventory question..."}
            className="flex-1 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm dark:border-zinc-700 dark:bg-zinc-900"
          />
          <button
            type="submit"
            disabled={busy}
            className="flex items-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
          >
            <Send className="h-4 w-4" />
          </button>
        </form>
      </div>
    </div>
  );
}
