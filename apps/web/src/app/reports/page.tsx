"use client";

import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Download, Printer } from "lucide-react";
import { apiFetch, API_BASE_URL, getAuthToken } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Card, LoadingState } from "@/components/ui";

const REPORTS = [
  { key: "daily_inventory_summary", vi: "Tồn kho hàng ngày", en: "Daily Inventory Summary" },
  { key: "weekly_business_performance", vi: "Hiệu quả kinh doanh tuần", en: "Weekly Business Performance" },
  { key: "demand_forecast", vi: "Dự báo nhu cầu", en: "Demand Forecast Report" },
  { key: "stockout_risk", vi: "Rủi ro thiếu hàng", en: "Stockout Risk Report" },
  { key: "overstock", vi: "Hàng tồn dư", en: "Overstock Report" },
  { key: "expiration_risk", vi: "Rủi ro hết hạn", en: "Expiration Risk Report" },
  { key: "purchasing_recommendation", vi: "Đề xuất mua hàng", en: "Purchasing Recommendations" },
  { key: "model_performance", vi: "Hiệu năng mô hình", en: "Model Performance" },
];

export default function ReportsPage() {
  const { locale, t } = useI18n();
  const isVi = locale === "vi";
  const [selected, setSelected] = useState(REPORTS[0].key);

  const { data, isLoading } = useQuery({
    queryKey: ["report", selected],
    queryFn: () => apiFetch<{ row_count: number; rows: Array<Record<string, unknown>> }>(`/reports/${selected}`),
  });

  const downloadCsv = async () => {
    const token = getAuthToken();
    const res = await fetch(`${API_BASE_URL}/reports/${selected}?format=csv`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${selected}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const rows = data?.rows ?? [];
  const cols = rows.length > 0 ? Object.keys(rows[0]) : [];

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-bold">{t("nav.reports")}</h1>
        <div className="flex gap-2">
          <button type="button" onClick={downloadCsv} className="flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white">
            <Download className="h-3.5 w-3.5" />
            <span>{t("common.exportCsv")}</span>
          </button>
          <button type="button" onClick={() => window.print()} className="flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium dark:border-zinc-700">
            <Printer className="h-3.5 w-3.5" />
            <span>{isVi ? "In báo cáo" : "Print"}</span>
          </button>
        </div>
      </div>

      <div className="flex flex-wrap gap-1.5">
        {REPORTS.map((r) => (
          <button
            key={r.key}
            type="button"
            onClick={() => setSelected(r.key)}
            className={`rounded-lg border px-3 py-1.5 text-xs font-medium ${selected === r.key ? "border-emerald-600 bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300" : "border-slate-200 dark:border-zinc-700"}`}
          >
            {isVi ? r.vi : r.en}
          </button>
        ))}
      </div>

      {isLoading ? (
        <LoadingState />
      ) : (
        <Card className="overflow-x-auto p-0">
          <table className="w-full text-left text-xs">
            <thead className="border-b bg-slate-50 dark:border-zinc-800 dark:bg-zinc-800/60">
              <tr>
                {cols.map((c) => (
                  <th key={c} className="px-3 py-2.5">{c}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-zinc-800">
              {rows.slice(0, 60).map((r, i) => (
                <tr key={i}>
                  {cols.map((c) => (
                    <td key={c} className="px-3 py-2">{String(r[c] ?? "—")}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </div>
  );
}
