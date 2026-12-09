"use client";

import React, { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Card, LoadingState, StatusBadge } from "@/components/ui";

interface ScenarioRow {
  id: string;
  name: string;
  parameters: Record<string, unknown>;
  outcome: {
    optimization_status: string;
    validation_passed: boolean;
    total_allocated_cost: number;
    total_units_ordered: number;
    skus_to_reorder: number;
    total_expected_demand: number;
    explanation: string;
  };
  created_at: string;
}

export default function ScenariosPage() {
  const { locale, formatMoney } = useI18n();
  const isVi = locale === "vi";
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({
    name: "Tet Demand +25% / LT +2d",
    budget_limit: "8000000",
    demand_growth_pct: "25",
    lead_time_delta_days: "2",
    supplier_reliability: "0.90",
    cost_change_pct: "5",
    price_change_pct: "0",
    warehouse_capacity_units: "8500",
    service_level_target: "0.96",
    promo_boost_pct: "10",
  });

  const { data, isLoading } = useQuery({
    queryKey: ["scenarios"],
    queryFn: () => apiFetch<ScenarioRow[]>("/scenarios"),
  });

  const handleRun = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      await apiFetch("/scenarios", {
        method: "POST",
        body: JSON.stringify({
          name: form.name,
          budget_limit: Number(form.budget_limit),
          demand_growth_pct: Number(form.demand_growth_pct),
          lead_time_delta_days: Number(form.lead_time_delta_days),
          supplier_reliability: Number(form.supplier_reliability),
          cost_change_pct: Number(form.cost_change_pct),
          price_change_pct: Number(form.price_change_pct),
          warehouse_capacity_units: Number(form.warehouse_capacity_units),
          service_level_target: Number(form.service_level_target),
          promo_boost_pct: Number(form.promo_boost_pct),
        }),
      });
      await qc.invalidateQueries({ queryKey: ["scenarios"] });
    } finally {
      setBusy(false);
    }
  };

  if (isLoading) return <LoadingState />;

  return (
    <div className="space-y-6">
      <h1 className="text-xl font-bold">{isVi ? "Hoạch định Kịch bản What-If" : "Scenario Planner & What-If Analysis"}</h1>

      <Card>
        <form onSubmit={handleRun} className="grid grid-cols-2 gap-3 sm:grid-cols-5 text-xs">
          <div className="col-span-2">
            <label className="text-slate-500">{isVi ? "Tên kịch bản" : "Scenario Name"}</label>
            <input required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className="mt-1 w-full rounded-lg border px-2.5 py-1.5 dark:border-zinc-700 dark:bg-zinc-950" />
          </div>
          <div>
            <label className="text-slate-500">Budget (VND)</label>
            <input type="number" value={form.budget_limit} onChange={(e) => setForm({ ...form, budget_limit: e.target.value })} className="mt-1 w-full rounded-lg border px-2.5 py-1.5 dark:border-zinc-700 dark:bg-zinc-950" />
          </div>
          <div>
            <label className="text-slate-500">Demand Growth %</label>
            <input type="number" value={form.demand_growth_pct} onChange={(e) => setForm({ ...form, demand_growth_pct: e.target.value })} className="mt-1 w-full rounded-lg border px-2.5 py-1.5 dark:border-zinc-700 dark:bg-zinc-950" />
          </div>
          <div>
            <label className="text-slate-500">Lead Time Delta (d)</label>
            <input type="number" value={form.lead_time_delta_days} onChange={(e) => setForm({ ...form, lead_time_delta_days: e.target.value })} className="mt-1 w-full rounded-lg border px-2.5 py-1.5 dark:border-zinc-700 dark:bg-zinc-950" />
          </div>
          <div>
            <label className="text-slate-500">Cost Change %</label>
            <input type="number" value={form.cost_change_pct} onChange={(e) => setForm({ ...form, cost_change_pct: e.target.value })} className="mt-1 w-full rounded-lg border px-2.5 py-1.5 dark:border-zinc-700 dark:bg-zinc-950" />
          </div>
          <div>
            <label className="text-slate-500">Promo Boost %</label>
            <input type="number" value={form.promo_boost_pct} onChange={(e) => setForm({ ...form, promo_boost_pct: e.target.value })} className="mt-1 w-full rounded-lg border px-2.5 py-1.5 dark:border-zinc-700 dark:bg-zinc-950" />
          </div>
          <div>
            <label className="text-slate-500">Capacity</label>
            <input type="number" value={form.warehouse_capacity_units} onChange={(e) => setForm({ ...form, warehouse_capacity_units: e.target.value })} className="mt-1 w-full rounded-lg border px-2.5 py-1.5 dark:border-zinc-700 dark:bg-zinc-950" />
          </div>
          <div>
            <label className="text-slate-500">Service Level</label>
            <input type="number" step="0.01" value={form.service_level_target} onChange={(e) => setForm({ ...form, service_level_target: e.target.value })} className="mt-1 w-full rounded-lg border px-2.5 py-1.5 dark:border-zinc-700 dark:bg-zinc-950" />
          </div>
          <div className="flex items-end">
            <button type="submit" disabled={busy} className="w-full rounded-lg bg-emerald-600 py-2 font-semibold text-white hover:bg-emerald-700">
              {busy ? "..." : (isVi ? "Chạy & Lưu" : "Run & Save")}
            </button>
          </div>
        </form>
      </Card>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {(data || []).map((s) => (
          <Card key={s.id}>
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-bold">{s.name}</h2>
              <StatusBadge label={s.outcome.validation_passed ? "Valid" : "Invalid"} variant={s.outcome.validation_passed ? "emerald" : "rose"} />
            </div>
            <div className="mt-3 grid grid-cols-2 gap-2 text-xs">
              <div>Allocated Cost: <strong>{formatMoney(s.outcome.total_allocated_cost)}</strong></div>
              <div>SKUs to Reorder: <strong>{s.outcome.skus_to_reorder}</strong></div>
              <div>Units Ordered: <strong>{s.outcome.total_units_ordered}</strong></div>
              <div>Expected Demand: <strong>{s.outcome.total_expected_demand}</strong></div>
            </div>
            <p className="mt-2 text-[11px] text-slate-500">{s.outcome.explanation}</p>
          </Card>
        ))}
      </div>
    </div>
  );
}
