"use client";

import React, { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { apiFetch } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Card, LoadingState, StatusBadge } from "@/components/ui";

interface SimResult {
  id: string;
  name: string;
  horizon_days: number;
  random_seed: number;
  results: {
    summary_table: Array<{
      policy: string;
      stockout_rate: number;
      fill_rate: number;
      service_level: number;
      inventory_holding_cost: number;
      waste_units: number;
      total_operational_cost: number;
      estimated_gross_profit: number;
    }>;
    comparison_summary: {
      stockout_rate_reduction_pct: number;
      holding_cost_reduction_pct: number;
      total_cost_reduction_pct: number;
      simulation_disclaimer: string;
    };
    trajectories: Record<string, Array<{ day: number; end_inventory: number; lost_sales: number }>>;
  };
}

export default function SimulatorPage() {
  const { locale, formatMoney } = useI18n();
  const isVi = locale === "vi";
  const qc = useQueryClient();
  const [horizon, setHorizon] = useState("30");
  const [budget, setBudget] = useState("5000000");
  const [seed, setSeed] = useState("42");
  const [running, setRunning] = useState(false);

  const { data: sims, isLoading } = useQuery({
    queryKey: ["simulations"],
    queryFn: () => apiFetch<SimResult[]>("/simulations"),
  });

  const runSim = async (e: React.FormEvent) => {
    e.preventDefault();
    setRunning(true);
    try {
      await apiFetch("/simulations/run", {
        method: "POST",
        body: JSON.stringify({
          name: `Digital Twin ${horizon}d (seed=${seed})`,
          horizon_days: Number(horizon),
          budget_per_cycle: Number(budget),
          random_seed: Number(seed),
        }),
      });
      await qc.invalidateQueries({ queryKey: ["simulations"] });
    } finally {
      setRunning(false);
    }
  };

  if (isLoading) return <LoadingState />;
  const latest = sims?.[0];
  const optTraj = latest?.results?.trajectories?.stocky_ml_opt ?? [];
  const fixedTraj = latest?.results?.trajectories?.fixed_threshold ?? [];
  const mergedTraj = optTraj.map((pt, i) => ({
    day: pt.day,
    stocky_ml_opt: pt.end_inventory,
    fixed_threshold: fixedTraj[i]?.end_inventory ?? 0,
  }));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-bold">{isVi ? "Mô phỏng Digital Twin & So sánh Chính sách" : "Inventory Simulator & Policy Comparison"}</h1>
        <StatusBadge label={isVi ? "Mô phỏng có kiểm soát" : "Simulated Replay"} variant="amber" />
      </div>

      <Card>
        <form onSubmit={runSim} className="grid grid-cols-1 gap-3 sm:grid-cols-4 items-end text-xs">
          <div>
            <label className="text-slate-500">Horizon (days)</label>
            <input type="number" value={horizon} onChange={(e) => setHorizon(e.target.value)} className="mt-1 w-full rounded-lg border px-3 py-2 dark:border-zinc-700 dark:bg-zinc-950" />
          </div>
          <div>
            <label className="text-slate-500">Cycle Budget (VND)</label>
            <input type="number" value={budget} onChange={(e) => setBudget(e.target.value)} className="mt-1 w-full rounded-lg border px-3 py-2 dark:border-zinc-700 dark:bg-zinc-950" />
          </div>
          <div>
            <label className="text-slate-500">Random Seed</label>
            <input type="number" value={seed} onChange={(e) => setSeed(e.target.value)} className="mt-1 w-full rounded-lg border px-3 py-2 dark:border-zinc-700 dark:bg-zinc-950" />
          </div>
          <button type="submit" disabled={running} className="rounded-lg bg-emerald-600 py-2 font-semibold text-white hover:bg-emerald-700">
            {running ? (isVi ? "Đang mô phỏng..." : "Simulating...") : (isVi ? "Chạy 5 chính sách" : "Run 5-Policy Benchmark")}
          </button>
        </form>
      </Card>

      {latest && (
        <>
          <Card className="overflow-x-auto p-0">
            <table className="w-full text-left text-xs">
              <thead className="border-b bg-slate-50 dark:border-zinc-800 dark:bg-zinc-800/60">
                <tr>
                  <th className="px-3 py-2.5">Policy</th>
                  <th className="px-3 py-2.5 text-right">Stockout Rate</th>
                  <th className="px-3 py-2.5 text-right">Fill Rate</th>
                  <th className="px-3 py-2.5 text-right">Holding Cost</th>
                  <th className="px-3 py-2.5 text-right">Waste Units</th>
                  <th className="px-3 py-2.5 text-right">Total Cost</th>
                  <th className="px-3 py-2.5 text-right">Est. Gross Profit</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-zinc-800">
                {latest.results.summary_table.map((row) => (
                  <tr key={row.policy}>
                    <td className="px-3 py-2 font-semibold">{row.policy}</td>
                    <td className="px-3 py-2 text-right">{(row.stockout_rate * 100).toFixed(2)}%</td>
                    <td className="px-3 py-2 text-right">{(row.fill_rate * 100).toFixed(2)}%</td>
                    <td className="px-3 py-2 text-right">{formatMoney(row.inventory_holding_cost)}</td>
                    <td className="px-3 py-2 text-right">{row.waste_units}</td>
                    <td className="px-3 py-2 text-right">{formatMoney(row.total_operational_cost)}</td>
                    <td className="px-3 py-2 text-right font-semibold text-emerald-600">{formatMoney(row.estimated_gross_profit)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="border-t border-slate-100 px-4 py-2 text-[11px] text-slate-500 dark:border-zinc-800">
              {latest.results.comparison_summary.simulation_disclaimer}
            </div>
          </Card>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Card>
              <h2 className="mb-3 text-sm font-semibold">{isVi ? "Quỹ đạo tồn kho: Stocky Opt vs Fixed Threshold" : "Inventory Trajectory: Stocky Opt vs Fixed"}</h2>
              <div className="h-60 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={mergedTraj}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="day" tick={{ fontSize: 11 }} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Line type="monotone" dataKey="stocky_ml_opt" stroke="#059669" strokeWidth={2} dot={false} />
                    <Line type="monotone" dataKey="fixed_threshold" stroke="#64748b" strokeWidth={2} dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </Card>
            <Card>
              <h2 className="mb-3 text-sm font-semibold">{isVi ? "Tổng chi phí vận hành mô phỏng" : "Simulated Total Operational Cost"}</h2>
              <div className="h-60 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={latest.results.summary_table}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="policy" tick={{ fontSize: 10 }} />
                    <YAxis tick={{ fontSize: 10 }} />
                    <Tooltip formatter={(v: number) => formatMoney(v)} />
                    <Bar dataKey="total_operational_cost" fill="#059669" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
