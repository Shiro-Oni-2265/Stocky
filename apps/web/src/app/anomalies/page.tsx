"use client";

import React, { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useWorkspace } from "@/components/Providers";
import { apiFetch } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Card, ErrorState, LoadingState, StatusBadge } from "@/components/ui";

interface AnomalyRow {
  id: string;
  store_code: string | null;
  sku: string | null;
  product_name: string | null;
  anomaly_type: string;
  detector_name: string;
  severity: string;
  anomaly_score: number;
  observed_value: number;
  expected_value: number;
  expected_low: number;
  expected_high: number;
  detected_for_date: string;
  status: string;
  evidence: Record<string, unknown>;
  recommended_action: string;
}

export default function AnomaliesPage() {
  const { locale } = useI18n();
  const { selectedStoreId } = useWorkspace();
  const isVi = locale === "vi";
  const qc = useQueryClient();
  const [sevFilter, setSevFilter] = useState("");
  const [running, setRunning] = useState(false);

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["anomalies", sevFilter, selectedStoreId],
    queryFn: () => {
      const params = new URLSearchParams();
      if (sevFilter) params.set("severity", sevFilter);
      if (selectedStoreId) params.set("store_id", selectedStoreId);
      const q = params.toString();
      return apiFetch<AnomalyRow[]>(`/anomalies${q ? `?${q}` : ""}`);
    },
  });

  const runDetect = async () => {
    setRunning(true);
    try {
      await apiFetch("/anomalies/detect?detector=robust_mad_zscore", { method: "POST" });
      await qc.invalidateQueries({ queryKey: ["anomalies"] });
    } finally {
      setRunning(false);
    }
  };

  const updateStatus = async (id: string, status: string) => {
    await apiFetch(`/anomalies/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    });
    await qc.invalidateQueries({ queryKey: ["anomalies"] });
  };

  if (isLoading) return <LoadingState />;
  if (error || !data) return <ErrorState message={error instanceof Error ? error.message : "Error"} onRetry={() => refetch()} />;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-bold">{isVi ? "Trung tâm Phát hiện Bất thường" : "Anomaly Center"}</h1>
        <div className="flex items-center gap-2">
          <select
            value={sevFilter}
            onChange={(e) => setSevFilter(e.target.value)}
            className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs dark:border-zinc-700 dark:bg-zinc-900"
          >
            <option value="">{isVi ? "Tất cả mức độ" : "All Severities"}</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
          </select>
          <button
            type="button"
            disabled={running}
            onClick={runDetect}
            className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700"
          >
            {running ? (isVi ? "Đang quét..." : "Scanning...") : (isVi ? "Chạy phát hiện (MAD)" : "Run Detection")}
          </button>
        </div>
      </div>

      <div className="space-y-3">
        {data.map((a) => (
          <Card key={a.id} className="flex flex-wrap items-start justify-between gap-4">
            <div className="space-y-1 max-w-2xl">
              <div className="flex items-center gap-2">
                <StatusBadge label={a.severity} variant={a.severity === "high" ? "rose" : "amber"} />
                <StatusBadge label={a.status} variant={a.status === "resolved" ? "emerald" : "slate"} />
                <span className="font-mono text-xs font-semibold">{a.sku ?? "—"} ({a.store_code ?? "—"})</span>
                <span className="text-xs text-slate-400">{a.detected_for_date} · {a.detector_name}</span>
              </div>
              <div className="text-sm font-semibold">
                {a.anomaly_type} — {isVi ? "Thực tế" : "Observed"}: {a.observed_value} vs {isVi ? "Kỳ vọng" : "Expected"}: {a.expected_value} [{a.expected_low} – {a.expected_high}]
              </div>
              <p className="text-xs text-slate-600 dark:text-zinc-300">{a.recommended_action}</p>
            </div>
            <div className="flex flex-wrap gap-1.5 text-xs">
              {["acknowledged", "investigating", "resolved", "dismissed"].map((st) => (
                <button
                  key={st}
                  type="button"
                  onClick={() => updateStatus(a.id, st)}
                  className="rounded-md border border-slate-200 px-2.5 py-1 font-medium hover:bg-slate-100 dark:border-zinc-700 dark:hover:bg-zinc-800"
                >
                  {st}
                </button>
              ))}
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}
