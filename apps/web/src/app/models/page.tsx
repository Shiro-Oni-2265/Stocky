"use client";

import React from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Card, KpiCard, LoadingState, StatusBadge } from "@/components/ui";

interface ModelItem {
  id: string;
  version: string;
  algorithm: string;
  status: string;
  is_active: boolean;
  dataset_version: string;
  training_duration_sec: number;
  metrics: Record<string, number>;
  created_at: string;
}

interface DriftReport {
  demand_psi?: number;
  prediction_psi?: number;
  ks_statistic?: number;
  data_drift_status?: string;
  confirmed_accuracy_degradation?: boolean;
  summary: string;
}

export default function ModelsPage() {
  const { locale, formatDateTime } = useI18n();
  const isVi = locale === "vi";
  const qc = useQueryClient();

  const { data: models, isLoading } = useQuery({
    queryKey: ["models"],
    queryFn: () => apiFetch<ModelItem[]>("/models"),
  });

  const { data: drift } = useQuery({
    queryKey: ["model-drift"],
    queryFn: () => apiFetch<DriftReport>("/models/drift"),
  });

  const promote = async (id: string) => {
    await apiFetch(`/models/${id}/promote`, { method: "POST" });
    await qc.invalidateQueries({ queryKey: ["models"] });
  };

  if (isLoading) return <LoadingState />;

  return (
    <div className="space-y-6">
      <h1 className="text-xl font-bold">{isVi ? "Giám sát Mô hình & MLOps" : "Model Monitoring & Registry"}</h1>

      {drift && (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-4">
          <KpiCard label="Data Drift Status" value={drift.data_drift_status ?? "—"} tone={drift.data_drift_status === "drift_detected" ? "amber" : "emerald"} />
          <KpiCard label="Demand PSI" value={String(drift.demand_psi ?? 0)} />
          <KpiCard label="KS Statistic" value={String(drift.ks_statistic ?? 0)} />
          <KpiCard label="Confirmed Degradation" value={drift.confirmed_accuracy_degradation ? "YES" : "NO"} tone={drift.confirmed_accuracy_degradation ? "rose" : "emerald"} />
        </div>
      )}

      {drift && (
        <Card className="text-xs text-slate-600 dark:text-zinc-300">
          <strong>Drift vs Degradation Assessment:</strong> {drift.summary}
        </Card>
      )}

      <Card className="overflow-x-auto p-0">
        <table className="w-full text-left text-xs">
          <thead className="border-b bg-slate-50 dark:border-zinc-800 dark:bg-zinc-800/60">
            <tr>
              <th className="px-3 py-2.5">Version</th>
              <th className="px-3 py-2.5">Algorithm</th>
              <th className="px-3 py-2.5">Status</th>
              <th className="px-3 py-2.5 text-right">MAE</th>
              <th className="px-3 py-2.5 text-right">WAPE</th>
              <th className="px-3 py-2.5 text-right">Cov80</th>
              <th className="px-3 py-2.5">Created</th>
              <th className="px-3 py-2.5 text-right">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-zinc-800">
            {(models || []).map((m) => (
              <tr key={m.id}>
                <td className="px-3 py-2 font-mono font-semibold">{m.version}</td>
                <td className="px-3 py-2">{m.algorithm}</td>
                <td className="px-3 py-2">
                  <StatusBadge label={m.is_active ? "ACTIVE" : m.status} variant={m.is_active ? "emerald" : "slate"} />
                </td>
                <td className="px-3 py-2 text-right">{m.metrics?.mae ?? "—"}</td>
                <td className="px-3 py-2 text-right">{m.metrics?.wape ?? "—"}</td>
                <td className="px-3 py-2 text-right">{m.metrics?.coverage_80 ?? "—"}</td>
                <td className="px-3 py-2 text-slate-400">{formatDateTime(m.created_at)}</td>
                <td className="px-3 py-2 text-right">
                  {!m.is_active && m.status !== "rejected_validation" && (
                    <button type="button" onClick={() => promote(m.id)} className="rounded border px-2 py-1 text-xs font-medium hover:bg-slate-50 dark:border-zinc-700">
                      Promote
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  );
}
