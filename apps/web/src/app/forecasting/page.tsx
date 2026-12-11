"use client";

import React, { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Area,
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { useWorkspace } from "@/components/Providers";
import { apiFetch } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Card, ErrorState, LoadingState, StatusBadge } from "@/components/ui";

interface ForecastResponse {
  origin_date: string | null;
  historical: Array<{ date: string; actual: number }>;
  series: Array<{ date: string; p10: number; p50: number; p90: number }>;
  sku_summaries: Array<{
    store_code: string;
    sku: string;
    product_name: string;
    total_p10: number;
    total_p50: number;
    total_p90: number;
    is_fallback: boolean;
    fallback_reason: string | null;
  }>;
}

interface ModelRow {
  id: string;
  version: string;
  algorithm: string;
  is_active: boolean;
  metrics: Record<string, number>;
  baseline_comparison: {
    models?: Record<string, Record<string, number>>;
    mae_vs_seasonal_naive_pct?: number;
  };
  feature_importance: Array<{ feature: string; gain_importance: number; mean_abs_shap: number | null }>;
}

export default function ForecastingPage() {
  const { locale, formatNumber } = useI18n();
  const { selectedStoreId } = useWorkspace();
  const isVi = locale === "vi";
  const qc = useQueryClient();
  const [horizon, setHorizon] = useState(14);
  const [tuneOptuna, setTuneOptuna] = useState(false);
  const [training, setTraining] = useState(false);

  const { data: fc, isLoading, error, refetch } = useQuery({
    queryKey: ["forecasts", horizon, selectedStoreId],
    queryFn: () =>
      apiFetch<ForecastResponse>(
        `/forecasts?horizon_days=${horizon}${selectedStoreId ? `&store_id=${encodeURIComponent(selectedStoreId)}` : ""}`
      ),
  });

  const { data: models } = useQuery({
    queryKey: ["models"],
    queryFn: () => apiFetch<ModelRow[]>("/models"),
  });

  const handleTrain = async () => {
    setTraining(true);
    try {
      await apiFetch("/models/train", {
        method: "POST",
        body: JSON.stringify({
          horizon_days: 28,
          random_seed: 42,
          run_async: false,
          tune_hyperparameters: tuneOptuna,
          n_tuning_trials: 8,
        }),
      });
      await qc.invalidateQueries({ queryKey: ["forecasts"] });
      await qc.invalidateQueries({ queryKey: ["models"] });
    } finally {
      setTraining(false);
    }
  };

  if (isLoading) return <LoadingState />;
  if (error || !fc) return <ErrorState message={error instanceof Error ? error.message : "Error"} onRetry={() => refetch()} />;

  const activeModel = models?.find((m) => m.is_active) ?? models?.[0];
  const chartData = [
    ...fc.historical.map((h) => ({ date: h.date, actual: h.actual })),
    ...fc.series.map((s) => ({ date: s.date, p10: s.p10, p50: s.p50, p90: s.p90 })),
  ];

  const comparisonModels = activeModel?.baseline_comparison?.models
    ? Object.entries(activeModel.baseline_comparison.models)
    : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold">{isVi ? "Không gian Dự báo Nhu cầu" : "Demand Forecasting Workspace"}</h1>
          <p className="text-xs text-slate-500">
            Origin: {fc.origin_date ?? "—"} · {activeModel ? `${activeModel.version} (${activeModel.algorithm})` : "No trained model"}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {[7, 14, 28].map((h) => (
            <button
              key={h}
              type="button"
              onClick={() => setHorizon(h)}
              className={`rounded-lg border px-3 py-1.5 text-xs font-semibold ${horizon === h ? "border-emerald-600 bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300" : "border-slate-200 dark:border-zinc-700"}`}
            >
              {h}d
            </button>
          ))}
          <label className="flex items-center gap-1.5 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs dark:border-zinc-700">
            <input type="checkbox" checked={tuneOptuna} onChange={(e) => setTuneOptuna(e.target.checked)} />
            <span>Optuna Auto-Tune</span>
          </label>
          <button
            type="button"
            disabled={training}
            onClick={handleTrain}
            className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
          >
            {training ? (isVi ? "Đang huấn luyện..." : "Training...") : (isVi ? "Huấn luyện lại mô hình" : "Retrain LightGBM")}
          </button>
        </div>
      </div>

      <Card>
        <h2 className="mb-3 text-sm font-semibold">{isVi ? "Lịch sử & Dự báo P10 / P50 / P90" : "Historical Sales & Quantile Forecast (P10 / P50 / P90)"}</h2>
        <div className="h-72 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={chartData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
              <XAxis dataKey="date" tick={{ fontSize: 11 }} tickFormatter={(v) => String(v).slice(5)} />
              <YAxis tick={{ fontSize: 11 }} />
              <Tooltip />
              <Area type="monotone" dataKey="p90" stroke="#6ee7b7" fill="#a7f3d0" fillOpacity={0.35} name="P90" />
              <Area type="monotone" dataKey="p10" stroke="#047857" fill="#ffffff" fillOpacity={0.6} name="P10" />
              <Line type="monotone" dataKey="actual" stroke="#334155" strokeWidth={2} dot={false} name={isVi ? "Thực tế" : "Actual"} />
              <Line type="monotone" dataKey="p50" stroke="#059669" strokeWidth={2.5} dot={false} name="P50" />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      </Card>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <h2 className="mb-3 text-sm font-semibold">{isVi ? "So sánh hiệu năng mô hình (Backtest)" : "Model Accuracy Comparison (Backtest)"}</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b dark:border-zinc-800">
                <tr>
                  <th className="py-2">Model</th>
                  <th className="py-2 text-right">MAE</th>
                  <th className="py-2 text-right">RMSE</th>
                  <th className="py-2 text-right">WAPE</th>
                  <th className="py-2 text-right">WRMSSE</th>
                  <th className="py-2 text-right">Cov80</th>
                </tr>
              </thead>
              <tbody className="divide-y dark:divide-zinc-800">
                {comparisonModels.map(([mname, met]) => (
                  <tr key={mname}>
                    <td className="py-2 font-medium">{mname}</td>
                    <td className="py-2 text-right">{met.mae}</td>
                    <td className="py-2 text-right">{met.rmse}</td>
                    <td className="py-2 text-right">{met.wape}</td>
                    <td className="py-2 text-right">{met.wrmsse ?? "—"}</td>
                    <td className="py-2 text-right">{met.coverage_80}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>

        <Card>
          <h2 className="mb-3 text-sm font-semibold">{isVi ? "Độ quan trọng đặc trưng (Gain)" : "Feature Importance (Non-Causal)"}</h2>
          <div className="h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={(activeModel?.feature_importance || []).slice(0, 8)} layout="vertical">
                <XAxis type="number" tick={{ fontSize: 10 }} />
                <YAxis type="category" dataKey="feature" width={130} tick={{ fontSize: 10 }} />
                <Tooltip />
                <Bar dataKey="gain_importance" fill="#059669" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>

      <Card className="overflow-x-auto p-0">
        <table className="w-full text-left text-xs">
          <thead className="border-b bg-slate-50 dark:border-zinc-800 dark:bg-zinc-800/60">
            <tr>
              <th className="px-3 py-2.5">Store · SKU</th>
              <th className="px-3 py-2.5">{isVi ? "Sản phẩm" : "Product"}</th>
              <th className="px-3 py-2.5 text-right">P10 ({horizon}d)</th>
              <th className="px-3 py-2.5 text-right">P50 ({horizon}d)</th>
              <th className="px-3 py-2.5 text-right">P90 ({horizon}d)</th>
              <th className="px-3 py-2.5">{isVi ? "Chiến lược" : "Strategy"}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-zinc-800">
            {fc.sku_summaries.slice(0, 25).map((s, idx) => (
              <tr key={idx}>
                <td className="px-3 py-2 font-mono">{s.store_code} · {s.sku}</td>
                <td className="px-3 py-2">{s.product_name}</td>
                <td className="px-3 py-2 text-right">{formatNumber(s.total_p10)}</td>
                <td className="px-3 py-2 text-right font-semibold text-emerald-600">{formatNumber(s.total_p50)}</td>
                <td className="px-3 py-2 text-right">{formatNumber(s.total_p90)}</td>
                <td className="px-3 py-2">
                  {s.is_fallback ? (
                    <StatusBadge label={s.fallback_reason || "fallback"} variant="amber" />
                  ) : (
                    <StatusBadge label="LightGBM" variant="emerald" />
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
