"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useWorkspace } from "@/components/Providers";
import { apiFetch } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Card, ConfirmDialog, ErrorState, KpiCard, LoadingState, StatusBadge } from "@/components/ui";

interface RecommendationRow {
  id: string;
  store_code: string;
  sku: string;
  product_name: string;
  supplier_name: string | null;
  action: string;
  recommended_qty: number;
  expected_demand: number;
  current_stock: number;
  incoming_stock: number;
  estimated_cost: number;
  expected_delivery_date: string;
  constraints: string[];
  risk_if_ignored: string;
}

interface RecommendationsResponse {
  run: {
    id: string;
    mode: string;
    status: string;
    budget_limit: number;
    total_allocated_cost: number;
    validation_passed: boolean;
    solve_time_ms: number;
    explanation: string;
  } | null;
  recommendations: RecommendationRow[];
}

export default function PurchasingPage() {
  const { locale, formatMoney } = useI18n();
  const { selectedStoreId } = useWorkspace();
  const isVi = locale === "vi";
  const router = useRouter();
  const qc = useQueryClient();

  const [budget, setBudget] = useState("5000000");
  const [horizon, setHorizon] = useState("14");
  const [mode, setMode] = useState<"deterministic" | "stochastic">("deterministic");
  const [timeIndexed, setTimeIndexed] = useState(true);
  const [running, setRunning] = useState(false);
  const [confirmDraft, setConfirmDraft] = useState(false);

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["recommendations", selectedStoreId],
    queryFn: () =>
      apiFetch<RecommendationsResponse>(
        `/recommendations${selectedStoreId ? `?store_id=${encodeURIComponent(selectedStoreId)}` : ""}`
      ),
  });

  const runOptimization = async (e: React.FormEvent) => {
    e.preventDefault();
    setRunning(true);
    try {
      await apiFetch("/optimization/run", {
        method: "POST",
        body: JSON.stringify({
          budget_limit: Number(budget),
          horizon_days: Number(horizon),
          mode,
          time_indexed: timeIndexed,
          service_level_target: 0.95,
          store_id: selectedStoreId || null,
        }),
      });
      await qc.invalidateQueries({ queryKey: ["recommendations"] });
    } finally {
      setRunning(false);
    }
  };

  const createDraftPOs = async () => {
    if (!data?.run?.id) return;
    setRunning(true);
    try {
      await apiFetch("/purchase-orders/from-optimization", {
        method: "POST",
        body: JSON.stringify({ optimization_run_id: data.run.id }),
      });
      setConfirmDraft(false);
      router.push("/purchase-orders");
    } finally {
      setRunning(false);
    }
  };

  if (isLoading) return <LoadingState />;
  if (error) return <ErrorState message={error instanceof Error ? error.message : "Error"} onRetry={() => refetch()} />;

  const run = data?.run;
  const recs = data?.recommendations ?? [];
  const reorderRecs = recs.filter((r) => r.action === "reorder");

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-bold">{isVi ? "Trí tuệ Mua hàng (OR-Tools MILP)" : "Purchasing Intelligence (OR-Tools MILP)"}</h1>
        <div className="flex items-center gap-2">
          <StatusBadge label={timeIndexed ? "Time-Indexed Multi-Period MILP" : "Aggregate MILP"} variant="blue" />
          {run && reorderRecs.length > 0 && (
            <button
              type="button"
              onClick={() => setConfirmDraft(true)}
              className="rounded-lg bg-emerald-600 px-3 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
            >
              {isVi ? "Tạo Đơn đặt hàng nháp (theo NCC)" : "Create Draft Purchase Orders"}
            </button>
          )}
        </div>
      </div>

      <Card>
        <form onSubmit={runOptimization} className="grid grid-cols-1 gap-3 sm:grid-cols-4 items-end text-xs">
          <div>
            <label className="font-medium text-slate-600 dark:text-zinc-300">{isVi ? "Ngân sách mua hàng (VND)" : "Purchasing Budget"}</label>
            <input type="number" value={budget} onChange={(e) => setBudget(e.target.value)} className="mt-1 w-full rounded-lg border px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-950" />
          </div>
          <div>
            <label className="font-medium text-slate-600 dark:text-zinc-300">{isVi ? "Kỳ hoạch định (ngày)" : "Horizon (days)"}</label>
            <input type="number" min={1} max={28} value={horizon} onChange={(e) => setHorizon(e.target.value)} className="mt-1 w-full rounded-lg border px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-950" />
          </div>
          <div>
            <label className="font-medium text-slate-600 dark:text-zinc-300">{isVi ? "Chế độ tối ưu" : "Optimization Mode"}</label>
            <select value={mode} onChange={(e) => setMode(e.target.value as "deterministic" | "stochastic")} className="mt-1 w-full rounded-lg border px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-950">
              <option value="deterministic">Deterministic (P50)</option>
              <option value="stochastic">Stochastic (P10/P50/P90)</option>
            </select>
            <label className="mt-1.5 flex items-center gap-1.5 text-[11px] text-slate-600 dark:text-zinc-300">
              <input type="checkbox" checked={timeIndexed} onChange={(e) => setTimeIndexed(e.target.checked)} />
              <span>Time-Indexed Multi-Period</span>
            </label>
          </div>
          <button type="submit" disabled={running} className="rounded-lg bg-slate-900 py-2.5 text-xs font-semibold text-white hover:bg-slate-800 dark:bg-zinc-100 dark:text-zinc-900">
            {running ? (isVi ? "Đang giải MILP..." : "Solving...") : (isVi ? "Chạy tối ưu OR-Tools" : "Run OR-Tools Optimizer")}
          </button>
        </form>
      </Card>

      {run && (
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          <KpiCard label={isVi ? "Trạng thái & Kiểm định" : "Solver & Independent Validation"} value={`${run.status} · ${run.validation_passed ? "PASS" : "FAIL"}`} tone={run.validation_passed ? "emerald" : "rose"} />
          <KpiCard label={isVi ? "Ngân sách phân bổ" : "Allocated Spend"} value={formatMoney(run.total_allocated_cost)} sublabel={`/ ${formatMoney(run.budget_limit)}`} />
          <KpiCard label={isVi ? "SKU đề xuất nhập" : "SKUs to Reorder"} value={String(reorderRecs.length)} tone="emerald" />
          <KpiCard label={isVi ? "Thời gian giải" : "Solve Time"} value={`${run.solve_time_ms} ms`} sublabel={run.mode} />
        </div>
      )}

      <Card className="overflow-x-auto p-0">
        <table className="w-full text-left text-xs">
          <thead className="border-b bg-slate-50 dark:border-zinc-800 dark:bg-zinc-800/60">
            <tr>
              <th className="px-3 py-2.5">Store · SKU</th>
              <th className="px-3 py-2.5">{isVi ? "Hành động" : "Action"}</th>
              <th className="px-3 py-2.5 text-right">{isVi ? "SL Đề xuất" : "Rec. Qty"}</th>
              <th className="px-3 py-2.5 text-right">{isVi ? "Nhu cầu" : "Exp. Demand"}</th>
              <th className="px-3 py-2.5 text-right">{isVi ? "Tồn / Về" : "Stock / Inc"}</th>
              <th className="px-3 py-2.5 text-right">{isVi ? "Chi phí ước tính" : "Est. Cost"}</th>
              <th className="px-3 py-2.5">{isVi ? "Ràng buộc & Rủi ro" : "Constraints & Risk"}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-zinc-800">
            {recs.slice(0, 40).map((r) => (
              <tr key={r.id}>
                <td className="px-3 py-2">
                  <div className="font-mono font-semibold">{r.store_code} · {r.sku}</div>
                  <div className="text-slate-500">{r.product_name}</div>
                </td>
                <td className="px-3 py-2">
                  <StatusBadge label={r.action} variant={r.action === "reorder" ? "emerald" : r.action === "discount" ? "amber" : "slate"} />
                </td>
                <td className="px-3 py-2 text-right font-bold">{r.recommended_qty}</td>
                <td className="px-3 py-2 text-right">{r.expected_demand}</td>
                <td className="px-3 py-2 text-right">{r.current_stock} / {r.incoming_stock}</td>
                <td className="px-3 py-2 text-right font-medium">{formatMoney(r.estimated_cost)}</td>
                <td className="px-3 py-2 max-w-xs text-[11px] text-slate-600 dark:text-zinc-300">
                  <div>{r.constraints.join(", ")}</div>
                  <div className="text-slate-400">{r.risk_if_ignored}</div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      <ConfirmDialog
        open={confirmDraft}
        title={isVi ? "Xác nhận tạo Đơn đặt hàng nháp" : "Confirm Draft Purchase Order Creation"}
        description={isVi ? `Tạo các đơn đặt hàng nháp theo nhà cung cấp cho ${reorderRecs.length} SKU (không tự động gửi ra ngoài)?` : `Create supplier-grouped draft purchase orders for ${reorderRecs.length} SKUs?`}
        onConfirm={createDraftPOs}
        onCancel={() => setConfirmDraft(false)}
        busy={running}
      />
    </div>
  );
}
