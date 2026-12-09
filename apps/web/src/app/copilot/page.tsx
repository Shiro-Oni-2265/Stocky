"use client";

import React, { useState } from "react";
import { Send } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Card, StatusBadge } from "@/components/ui";

interface ChatTurn {
  role: "user" | "assistant";
  content: string;
  provider_used?: string;
  tool_calls?: Array<{ tool: string; status: string; duration_ms: number }>;
  pending_approval?: {
    execution_id: string;
    proposal: { estimated_total_amount: number; store_code: string; items: Array<{ sku: string; ordered_qty: number }> };
  } | null;
}

export default function CopilotPage() {
  const { locale, formatMoney } = useI18n();
  const isVi = locale === "vi";
  const [convId, setConvId] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState<ChatTurn[]>([]);
  const [busy, setBusy] = useState(false);

  const sendMessage = async (text: string) => {
    if (!text.trim() || busy) return;
    setMessages((prev) => [...prev, { role: "user", content: text }]);
    setInput("");
    setBusy(true);
    try {
      const res = await apiFetch<{
        conversation_id: string;
        provider_used: string;
        content: string;
        tool_calls: Array<{ tool: string; status: string; duration_ms: number }>;
        pending_approval: ChatTurn["pending_approval"];
      }>("/copilot/chat", {
        method: "POST",
        body: JSON.stringify({ message: text, conversation_id: convId, locale }),
      });
      setConvId(res.conversation_id);
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: res.content,
          provider_used: res.provider_used,
          tool_calls: res.tool_calls,
          pending_approval: res.pending_approval,
        },
      ]);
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

  return (
    <div className="flex h-[calc(100vh-8rem)] flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-xl font-bold">Stocky AI Copilot</h1>
        <StatusBadge label="Tool-Grounded + HITL" variant="emerald" />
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

      <Card className="flex-1 overflow-y-auto space-y-4">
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
              className={`max-w-2xl whitespace-pre-wrap rounded-xl px-4 py-3 text-xs leading-relaxed ${
                m.role === "user"
                  ? "bg-emerald-600 text-white"
                  : "border border-slate-200 bg-slate-50 text-slate-800 dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-100"
              }`}
            >
              {m.content}
            </div>
            {m.tool_calls && m.tool_calls.length > 0 && (
              <div className="mt-1 flex flex-wrap gap-1.5">
                {m.tool_calls.map((tc, i) => (
                  <StatusBadge key={i} label={`${tc.tool} (${tc.status}, ${tc.duration_ms}ms)`} variant="slate" />
                ))}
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
  );
}
