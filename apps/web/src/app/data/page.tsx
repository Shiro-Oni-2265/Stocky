"use client";

import React, { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch, API_BASE_URL } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Card, LoadingState, StatusBadge } from "@/components/ui";

interface ImportHistoryRow {
  id: string;
  dataset_type: string;
  filename: string;
  status: string;
  total_rows: number;
  inserted_rows: number;
  updated_rows: number;
  error_count: number;
  errors: Array<{ row: number; error: string }>;
  created_at: string;
}

export default function DataManagementPage() {
  const { locale, formatDateTime } = useI18n();
  const isVi = locale === "vi";
  const qc = useQueryClient();
  const [datasetType, setDatasetType] = useState("products");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [resultMsg, setResultMsg] = useState<string | null>(null);

  const { data: history, isLoading } = useQuery({
    queryKey: ["import-history"],
    queryFn: () => apiFetch<ImportHistoryRow[]>("/imports/history"),
  });

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) return;
    setBusy(true);
    setResultMsg(null);
    try {
      const fd = new FormData();
      fd.append("dataset_type", datasetType);
      fd.append("file", file);
      const res = await apiFetch<ImportHistoryRow>("/imports/upload", { method: "POST", body: fd });
      setResultMsg(`Status: ${res.status} · Inserted: ${res.inserted_rows}, Updated: ${res.updated_rows}, Errors: ${res.error_count}`);
      await qc.invalidateQueries({ queryKey: ["import-history"] });
    } catch (err) {
      setResultMsg(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setBusy(false);
    }
  };

  if (isLoading) return <LoadingState />;

  return (
    <div className="space-y-6">
      <h1 className="text-xl font-bold">{isVi ? "Quản lý Dữ liệu & Nhập CSV/Excel" : "Data Management & Ingestion"}</h1>

      {resultMsg && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2 text-xs font-medium text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/50 dark:text-emerald-300">
          {resultMsg}
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <h2 className="text-sm font-semibold">{isVi ? "Tải lên CSV hoặc Excel (.xlsx)" : "Upload CSV or Excel (.xlsx)"}</h2>
          <form onSubmit={handleUpload} className="mt-4 space-y-3 text-xs">
            <select value={datasetType} onChange={(e) => setDatasetType(e.target.value)} className="w-full rounded-lg border px-3 py-2 dark:border-zinc-700 dark:bg-zinc-950">
              <option value="products">products</option>
              <option value="sales">sales</option>
              <option value="inventory">inventory</option>
              <option value="suppliers">suppliers</option>
              <option value="promotions">promotions</option>
              <option value="purchase_orders">purchase_orders</option>
            </select>
            <input type="file" accept=".csv,.xlsx" onChange={(e) => setFile(e.target.files?.[0] ?? null)} className="w-full text-xs" />
            <button type="submit" disabled={!file || busy} className="rounded-lg bg-emerald-600 px-4 py-2 font-semibold text-white hover:bg-emerald-700 disabled:opacity-50">
              {busy ? "..." : (isVi ? "Tải lên & Kiểm định" : "Upload & Validate")}
            </button>
          </form>
        </Card>

        <Card>
          <h2 className="text-sm font-semibold">{isVi ? "Mẫu CSV & Nguồn dữ liệu" : "CSV Templates & Provenance"}</h2>
          <p className="mt-1 text-xs text-slate-500">
            {isVi ? "Tải xuống mẫu chuẩn cho từng loại dữ liệu:" : "Download schema-validated CSV templates:"}
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            {["products", "sales", "inventory", "suppliers", "promotions", "purchase_orders"].map((tp) => (
              <a
                key={tp}
                href={`${API_BASE_URL}/imports/templates/${tp}`}
                className="rounded-md border border-slate-200 px-2.5 py-1 text-xs font-medium hover:bg-slate-50 dark:border-zinc-700 dark:hover:bg-zinc-800"
              >
                {tp}_template.csv
              </a>
            ))}
          </div>
        </Card>
      </div>

      <Card className="overflow-x-auto p-0">
        <table className="w-full text-left text-xs">
          <thead className="border-b bg-slate-50 dark:border-zinc-800 dark:bg-zinc-800/60">
            <tr>
              <th className="px-3 py-2.5">File</th>
              <th className="px-3 py-2.5">Type</th>
              <th className="px-3 py-2.5">Status</th>
              <th className="px-3 py-2.5 text-right">Inserted / Updated / Errors</th>
              <th className="px-3 py-2.5">Timestamp</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-zinc-800">
            {(history || []).map((h) => (
              <tr key={h.id}>
                <td className="px-3 py-2 font-medium">{h.filename}</td>
                <td className="px-3 py-2">{h.dataset_type}</td>
                <td className="px-3 py-2"><StatusBadge label={h.status} variant={h.status === "completed" ? "emerald" : "amber"} /></td>
                <td className="px-3 py-2 text-right">{h.inserted_rows} / {h.updated_rows} / {h.error_count}</td>
                <td className="px-3 py-2 text-slate-400">{formatDateTime(h.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  );
}
