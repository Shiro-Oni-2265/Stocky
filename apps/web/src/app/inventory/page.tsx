"use client";

import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Card, ErrorState, KpiCard, LoadingState, StatusBadge } from "@/components/ui";

interface IntelItem {
  store_code: string;
  sku: string;
  product_name: string;
  on_hand_qty: number;
  reserved_qty: number;
  incoming_qty: number;
  inventory_position: number;
  days_of_cover: number | null;
  reorder_point: number;
  safety_stock: number;
  stockout_risk_level: string;
  overstock_risk_level: string;
  abc_xyz: string;
  expiring_7d_qty: number;
  earliest_expiry: string | null;
  inventory_value: number;
}

export default function InventoryPage() {
  const { locale, formatMoney } = useI18n();
  const isVi = locale === "vi";
  const [tab, setTab] = useState<"all" | "stockout" | "overstock" | "expiry">("all");

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["inventory-intelligence"],
    queryFn: () =>
      apiFetch<{
        summary: {
          total_inventory_value: number;
          high_stockout_risk_count: number;
          high_overstock_risk_count: number;
          expiring_soon_count: number;
          dead_stock_count: number;
        };
        items: IntelItem[];
      }>("/inventory/intelligence"),
  });

  if (isLoading) return <LoadingState />;
  if (error || !data) return <ErrorState message={error instanceof Error ? error.message : "Error"} onRetry={() => refetch()} />;

  const filtered = data.items.filter((i) => {
    if (tab === "stockout") return i.stockout_risk_level !== "low";
    if (tab === "overstock") return i.overstock_risk_level !== "low";
    if (tab === "expiry") return i.expiring_7d_qty > 0 || i.earliest_expiry !== null;
    return true;
  });

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-xl font-bold">{isVi ? "Quản lý & Trí tuệ Tồn kho" : "Inventory Intelligence"}</h1>
        <div className="flex gap-1 rounded-lg bg-slate-100 p-1 text-xs dark:bg-zinc-800">
          {[
            ["all", isVi ? "Tất cả" : "All"],
            ["stockout", isVi ? "Nguy cơ thiếu" : "Stockout Risk"],
            ["overstock", isVi ? "Dư thừa" : "Overstock"],
            ["expiry", isVi ? "Hạn dùng FEFO" : "FEFO Expiry"],
          ].map(([k, lbl]) => (
            <button
              key={k}
              type="button"
              onClick={() => setTab(k as typeof tab)}
              className={`rounded-md px-3 py-1 font-medium ${tab === k ? "bg-white shadow-sm dark:bg-zinc-900" : "text-slate-500"}`}
            >
              {lbl}
            </button>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <KpiCard label={isVi ? "Giá trị tồn kho" : "Inventory Value"} value={formatMoney(data.summary.total_inventory_value)} />
        <KpiCard label={isVi ? "Thiếu hàng mức cao" : "High Stockout Risk"} value={String(data.summary.high_stockout_risk_count)} tone="rose" />
        <KpiCard label={isVi ? "Dư thừa / Dead stock" : "Overstock / Dead"} value={`${data.summary.high_overstock_risk_count} / ${data.summary.dead_stock_count}`} tone="amber" />
        <KpiCard label={isVi ? "Lô sắp hết hạn" : "Expiring Soon"} value={String(data.summary.expiring_soon_count)} tone="amber" />
      </div>

      <Card className="overflow-x-auto p-0">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-slate-200 bg-slate-50 dark:border-zinc-800 dark:bg-zinc-800/60">
            <tr>
              <th className="px-3 py-2.5">Store / SKU</th>
              <th className="px-3 py-2.5">{isVi ? "Sản phẩm" : "Product"}</th>
              <th className="px-3 py-2.5 text-right">{isVi ? "Tồn / Vị thế" : "On-Hand / Pos"}</th>
              <th className="px-3 py-2.5 text-right">{isVi ? "Ngày phủ" : "Days Cover"}</th>
              <th className="px-3 py-2.5 text-right">ROP / SS</th>
              <th className="px-3 py-2.5">ABC-XYZ</th>
              <th className="px-3 py-2.5">{isVi ? "Rủi ro" : "Risks"}</th>
              <th className="px-3 py-2.5">{isVi ? "Hạn sớm nhất" : "Earliest Expiry"}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-zinc-800">
            {filtered.map((it, idx) => (
              <tr key={idx}>
                <td className="px-3 py-2 font-mono">{it.store_code} · {it.sku}</td>
                <td className="px-3 py-2">{it.product_name}</td>
                <td className="px-3 py-2 text-right font-semibold">{it.on_hand_qty} / {it.inventory_position}</td>
                <td className="px-3 py-2 text-right">{it.days_of_cover === null ? "∞ (0 dem)" : `${it.days_of_cover}d`}</td>
                <td className="px-3 py-2 text-right">{it.reorder_point} / {it.safety_stock}</td>
                <td className="px-3 py-2"><StatusBadge label={it.abc_xyz} variant="blue" /></td>
                <td className="px-3 py-2 space-x-1">
                  {it.stockout_risk_level !== "low" && <StatusBadge label={`SO:${it.stockout_risk_level}`} variant={it.stockout_risk_level === "high" ? "rose" : "amber"} />}
                  {it.overstock_risk_level !== "low" && <StatusBadge label={`OS:${it.overstock_risk_level}`} variant="amber" />}
                </td>
                <td className="px-3 py-2 text-slate-500">
                  {it.earliest_expiry ? `${it.earliest_expiry} (${it.expiring_7d_qty} <7d)` : "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  );
}
