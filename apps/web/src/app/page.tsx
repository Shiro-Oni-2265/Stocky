"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { useWorkspace } from "@/components/Providers";
import { apiFetch } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Card, ErrorState, KpiCard, LoadingState, StatusBadge } from "@/components/ui";

interface ExecutiveData {
  kpis: {
    total_inventory_value: number;
    revenue_period: number;
    estimated_gross_margin_amount: number;
    estimated_gross_margin_pct: number;
    stockout_risk_count: number;
    overstock_risk_count: number;
    expiring_inventory_count: number;
    forecasted_demand_14d_units: number;
    recommended_purchasing_budget: number;
    total_sku_stores: number;
  };
  sales_trend: Array<{ date: string; revenue: number; units: number }>;
  forecast_trend: Array<{ date: string; p10: number; p50: number; p90: number }>;
  stockout_risks: Array<{
    sku: string;
    product_name: string;
    store_code: string;
    on_hand_qty: number;
    days_of_cover: number | null;
    stockout_risk_level: string;
  }>;
  overstock_risks: Array<{
    sku: string;
    product_name: string;
    store_code: string;
    on_hand_qty: number;
    days_of_cover: number | null;
    overstock_risk_level: string;
  }>;
  recent_anomalies: Array<{
    id: string;
    anomaly_type: string;
    severity: string;
    status: string;
    observed_value: number;
    expected_value: number;
    detected_for_date: string;
  }>;
  top_recommendations: Array<{
    sku: string;
    product_name: string;
    recommended_qty: number;
    estimated_cost: number;
    risk_if_ignored: string;
  }>;
  data_provenance: { contains_synthetic_data: boolean; note: string };
}

export default function ExecutiveDashboardPage() {
  const { locale, t, formatMoney, formatNumber } = useI18n();
  const { selectedStoreId } = useWorkspace();
  const [days, setDays] = useState<number>(30);
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["executive-dashboard", selectedStoreId, days],
    queryFn: () =>
      apiFetch<ExecutiveData>(
        `/dashboard/executive?days=${days}${selectedStoreId ? `&store_id=${encodeURIComponent(selectedStoreId)}` : ""}`
      ),
  });

  if (isLoading) return <LoadingState />;
  if (error || !data) {
    return <ErrorState message={error instanceof Error ? error.message : t("common.error")} onRetry={() => refetch()} />;
  }

  const k = data.kpis;
  const isVi = locale === "vi";

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900 dark:text-zinc-50">
            {t("nav.dashboard")}
          </h1>
          <p className="text-xs text-slate-500 dark:text-zinc-400">{data.data_provenance.note}</p>
        </div>
        <div className="flex items-center gap-2">
          <div className="flex rounded-lg border border-slate-200 bg-white p-0.5 text-xs dark:border-zinc-700 dark:bg-zinc-900">
            {[7, 30, 90].map((d) => (
              <button
                key={d}
                type="button"
                onClick={() => setDays(d)}
                className={`rounded-md px-2 py-1 font-medium ${days === d ? "bg-emerald-600 text-white" : "text-slate-500"}`}
              >
                {d}d
              </button>
            ))}
          </div>
          {data.data_provenance.contains_synthetic_data && (
            <StatusBadge label={t("common.syntheticNotice")} variant="amber" />
          )}
          <button
            type="button"
            onClick={() => refetch()}
            className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium hover:bg-slate-50 dark:border-zinc-700 dark:bg-zinc-900 dark:hover:bg-zinc-800"
          >
            {t("common.refresh")}
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          label={isVi ? "Tổng giá trị tồn kho" : "Total Inventory Value"}
          value={formatMoney(k.total_inventory_value)}
          sublabel={`${k.total_sku_stores} SKU-Store`}
        />
        <KpiCard
          label={isVi ? "Doanh thu (30 ngày)" : "Revenue (30d)"}
          value={formatMoney(k.revenue_period)}
          sublabel={`${isVi ? "Biên gộp ước tính" : "Est. Gross Margin"}: ${formatMoney(k.estimated_gross_margin_amount)} (${k.estimated_gross_margin_pct}%)`}
          tone="emerald"
        />
        <KpiCard
          label={isVi ? "Rủi ro thiếu / dư / hết hạn" : "Stockout / Overstock / Expiring"}
          value={`${k.stockout_risk_count} / ${k.overstock_risk_count} / ${k.expiring_inventory_count}`}
          sublabel={isVi ? "Số SKU cần xử lý ưu tiên" : "High-priority SKU-stores"}
          tone={k.stockout_risk_count > 0 ? "rose" : "neutral"}
        />
        <KpiCard
          label={isVi ? "Nhu cầu dự báo 14 ngày" : "14d Forecasted Demand"}
          value={`${formatNumber(k.forecasted_demand_14d_units, 0)} ${isVi ? "đv" : "units"}`}
          sublabel={`${isVi ? "Ngân sách đề xuất" : "Rec. Budget"}: ${formatMoney(k.recommended_purchasing_budget)}`}
          tone="emerald"
        />
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-semibold">
              {isVi ? "Doanh thu thực tế 30 ngày" : "Observed 30-Day Revenue"}
            </h2>
            <StatusBadge label={isVi ? "Thực tế" : "Observed"} variant="slate" />
          </div>
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={data.sales_trend}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="date" tick={{ fontSize: 11 }} tickFormatter={(v) => String(v).slice(5)} />
                <YAxis tick={{ fontSize: 11 }} tickFormatter={(v) => `${Math.round(v / 1000000)}M`} />
                <Tooltip formatter={(val: number) => formatMoney(val)} />
                <Area type="monotone" dataKey="revenue" stroke="#059669" fill="#10b981" fillOpacity={0.18} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card>
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-semibold">
              {isVi ? "Dự báo tổng nhu cầu 14 ngày (P10–P90)" : "14-Day Forecasted Demand Band (P10–P90)"}
            </h2>
            <StatusBadge label="LightGBM Quantile" variant="emerald" />
          </div>
          <div className="h-64 w-full">
            {data.forecast_trend.length === 0 ? (
              <div className="flex h-full items-center justify-center text-xs text-slate-500">
                {isVi ? "Chưa có dữ liệu dự báo — hãy chạy huấn luyện trong mục Dự báo nhu cầu." : "No forecasts yet — train model in Forecasting."}
              </div>
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={data.forecast_trend}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="date" tick={{ fontSize: 11 }} tickFormatter={(v) => String(v).slice(5)} />
                  <YAxis tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Area type="monotone" dataKey="p90" stroke="#6ee7b7" fill="#a7f3d0" fillOpacity={0.25} name="P90" />
                  <Area type="monotone" dataKey="p50" stroke="#059669" fill="#10b981" fillOpacity={0.25} name="P50" />
                  <Area type="monotone" dataKey="p10" stroke="#047857" fill="#ffffff" fillOpacity={0} name="P10" />
                </AreaChart>
              </ResponsiveContainer>
            )}
          </div>
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card>
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-semibold">{isVi ? "Nguy cơ thiếu hàng" : "Stockout Risks"}</h2>
            <Link href="/inventory" className="text-xs font-medium text-emerald-600 hover:underline">
              {isVi ? "Xem tất cả" : "View all"}
            </Link>
          </div>
          <div className="space-y-2">
            {data.stockout_risks.slice(0, 5).map((r, idx) => (
              <div key={idx} className="flex items-center justify-between border-b border-slate-100 pb-2 text-xs last:border-0 dark:border-zinc-800">
                <div className="min-w-0 pr-2">
                  <div className="truncate font-semibold">{r.sku} · {r.store_code}</div>
                  <div className="truncate text-slate-500">{r.product_name}</div>
                </div>
                <div className="text-right shrink-0">
                  <StatusBadge label={`${r.on_hand_qty} (${r.days_of_cover ?? 0}d)`} variant={r.stockout_risk_level === "high" ? "rose" : "amber"} />
                </div>
              </div>
            ))}
          </div>
        </Card>

        <Card>
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-semibold">{isVi ? "Đề xuất nhập hàng hàng đầu" : "Top Purchasing Recommendations"}</h2>
            <Link href="/purchasing" className="text-xs font-medium text-emerald-600 hover:underline">
              {isVi ? "Tối ưu" : "Optimize"}
            </Link>
          </div>
          <div className="space-y-2">
            {data.top_recommendations.slice(0, 5).map((r, idx) => (
              <div key={idx} className="flex items-center justify-between border-b border-slate-100 pb-2 text-xs last:border-0 dark:border-zinc-800">
                <div className="min-w-0 pr-2">
                  <div className="truncate font-semibold">{r.sku}</div>
                  <div className="truncate text-slate-500">{r.product_name}</div>
                </div>
                <div className="text-right shrink-0">
                  <div className="font-semibold text-emerald-600">+{r.recommended_qty}</div>
                  <div className="text-[11px] text-slate-500">{formatMoney(r.estimated_cost)}</div>
                </div>
              </div>
            ))}
            {data.top_recommendations.length === 0 && (
              <div className="text-xs text-slate-500">{isVi ? "Chưa có đề xuất mua hàng." : "No recommendations yet."}</div>
            )}
          </div>
        </Card>

        <Card>
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-semibold">{isVi ? "Bất thường gần đây" : "Recent Anomalies"}</h2>
            <Link href="/anomalies" className="text-xs font-medium text-emerald-600 hover:underline">
              {isVi ? "Điều tra" : "Investigate"}
            </Link>
          </div>
          <div className="space-y-2">
            {data.recent_anomalies.slice(0, 5).map((a) => (
              <div key={a.id} className="flex items-center justify-between border-b border-slate-100 pb-2 text-xs last:border-0 dark:border-zinc-800">
                <div>
                  <div className="font-semibold">{a.anomaly_type}</div>
                  <div className="text-[11px] text-slate-500">{a.detected_for_date} · obs {a.observed_value} vs {a.expected_value}</div>
                </div>
                <StatusBadge label={a.severity} variant={a.severity === "high" ? "rose" : "amber"} />
              </div>
            ))}
            {data.recent_anomalies.length === 0 && (
              <div className="text-xs text-slate-500">{isVi ? "Chưa có cảnh báo bất thường." : "No anomalies detected."}</div>
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}
