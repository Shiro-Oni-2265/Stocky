"use client";

import React, { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, PlusCircle } from "lucide-react";
import { useWorkspace } from "@/components/Providers";
import { apiFetch } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Card, ErrorState, KpiCard, LoadingState, StatusBadge } from "@/components/ui";

interface FefoBatch {
  batch_code: string;
  quantity_remaining: number;
  expiration_date: string | null;
  days_to_expiry: number | null;
}

interface IntelItem {
  store_id: string;
  store_code: string;
  product_id: string;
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
  unit_cost: number;
  fefo_batches: FefoBatch[];
}

interface MovementRow {
  id: string;
  store_code: string;
  sku: string;
  movement_type: string;
  quantity_delta: number;
  notes: string | null;
  created_at: string;
}

export default function InventoryPage() {
  const { locale, formatMoney, formatDateTime } = useI18n();
  const { selectedStoreId, stores } = useWorkspace();
  const isVi = locale === "vi";
  const qc = useQueryClient();

  const [tab, setTab] = useState<"all" | "stockout" | "overstock" | "expiry">("all");
  const [expandedKey, setExpandedKey] = useState<string | null>(null);
  const [showAdjust, setShowAdjust] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  const [adjForm, setAdjForm] = useState({
    store_id: "",
    product_id: "",
    movement_type: "cycle_count",
    quantity_delta: "10",
    batch_code: "",
    expiration_date: "",
    notes: "",
  });

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["inventory-intelligence", selectedStoreId],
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
      }>(`/inventory/intelligence${selectedStoreId ? `?store_id=${encodeURIComponent(selectedStoreId)}` : ""}`),
  });

  const { data: movements = [] } = useQuery({
    queryKey: ["inventory-movements", selectedStoreId],
    queryFn: () =>
      apiFetch<MovementRow[]>(
        `/inventory/movements?limit=15${selectedStoreId ? `&store_id=${encodeURIComponent(selectedStoreId)}` : ""}`
      ),
  });

  const openAdjustModal = (presetItem?: IntelItem) => {
    setMsg(null);
    setAdjForm({
      store_id: presetItem?.store_id || selectedStoreId || stores[0]?.id || "",
      product_id: presetItem?.product_id || data?.items[0]?.product_id || "",
      movement_type: presetItem?.fefo_batches?.length ? "batch_receipt" : "cycle_count",
      quantity_delta: "10",
      batch_code: "",
      expiration_date: "",
      notes: "",
    });
    setShowAdjust(true);
  };

  const submitAdjustment = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    try {
      const res = await apiFetch<{ on_hand_qty: number; batch_code: string | null }>("/inventory/movements", {
        method: "POST",
        body: JSON.stringify({
          store_id: adjForm.store_id,
          product_id: adjForm.product_id,
          movement_type: adjForm.movement_type,
          quantity_delta: Number(adjForm.quantity_delta),
          batch_code: adjForm.batch_code.trim() || null,
          expiration_date: adjForm.expiration_date || null,
          notes: adjForm.notes.trim() || null,
        }),
      });
      setShowAdjust(false);
      setMsg(
        isVi
          ? `Đã cập nhật tồn kho (Tồn mới: ${res.on_hand_qty}${res.batch_code ? ` · Lô ${res.batch_code}` : ""}).`
          : `Inventory adjusted (New on-hand: ${res.on_hand_qty}${res.batch_code ? ` · Batch ${res.batch_code}` : ""}).`
      );
      await qc.invalidateQueries({ queryKey: ["inventory-intelligence"] });
      await qc.invalidateQueries({ queryKey: ["inventory-movements"] });
      await qc.invalidateQueries({ queryKey: ["products"] });
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Error");
    }
  };

  if (isLoading) return <LoadingState />;
  if (error || !data) return <ErrorState message={error instanceof Error ? error.message : "Error"} onRetry={() => refetch()} />;

  const filtered = data.items.filter((i) => {
    if (tab === "stockout") return i.stockout_risk_level !== "low";
    if (tab === "overstock") return i.overstock_risk_level !== "low";
    if (tab === "expiry") return i.expiring_7d_qty > 0 || i.earliest_expiry !== null;
    return true;
  });

  const uniqueProducts = Array.from(
    new Map(data.items.map((it) => [it.product_id, { id: it.product_id, sku: it.sku, name: it.product_name }])).values()
  );

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-xl font-bold">{isVi ? "Quản lý & Trí tuệ Tồn kho" : "Inventory Intelligence"}</h1>
        <div className="flex flex-wrap items-center gap-2">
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
          <button
            type="button"
            onClick={() => openAdjustModal()}
            className="flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700"
          >
            <PlusCircle className="h-4 w-4" />
            <span>{isVi ? "Kiểm kê / Nhập lô FEFO" : "Adjust / FEFO Batch"}</span>
          </button>
        </div>
      </div>

      {msg && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2 text-xs text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/50 dark:text-emerald-300">
          {msg}
        </div>
      )}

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
              <th className="px-3 py-2.5 text-right">{isVi ? "Điều chỉnh" : "Adjust"}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-zinc-800">
            {filtered.map((it) => {
              const rowKey = `${it.store_id}:${it.product_id}`;
              const expanded = expandedKey === rowKey;
              return (
                <React.Fragment key={rowKey}>
                  <tr
                    onClick={() => setExpandedKey(expanded ? null : rowKey)}
                    className="cursor-pointer hover:bg-slate-50/70 dark:hover:bg-zinc-800/40"
                  >
                    <td className="px-3 py-2 font-mono">
                      <span className="inline-flex items-center gap-1">
                        {it.fefo_batches.length > 0 ? (
                          expanded ? <ChevronDown className="h-3.5 w-3.5 text-slate-400" /> : <ChevronRight className="h-3.5 w-3.5 text-slate-400" />
                        ) : null}
                        {it.store_code} · {it.sku}
                      </span>
                    </td>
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
                    <td className="px-3 py-2 text-right">
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          openAdjustModal(it);
                        }}
                        className="rounded border border-slate-200 px-2 py-0.5 text-[11px] font-medium hover:bg-slate-100 dark:border-zinc-700 dark:hover:bg-zinc-800"
                      >
                        {isVi ? "± Kho" : "± Adjust"}
                      </button>
                    </td>
                  </tr>
                  {expanded && it.fefo_batches.length > 0 && (
                    <tr className="bg-slate-50/80 dark:bg-zinc-950/60">
                      <td colSpan={9} className="px-6 py-2">
                        <div className="mb-1 text-[11px] font-semibold uppercase text-slate-500">
                          {isVi ? "Chi tiết lô FEFO (xuất trước hết hạn sớm)" : "FEFO Batches (earliest expiry depleted first)"}
                        </div>
                        <div className="flex flex-wrap gap-2">
                          {it.fefo_batches.map((b) => (
                            <span
                              key={b.batch_code}
                              className="rounded border border-slate-200 bg-white px-2 py-1 font-mono text-[11px] dark:border-zinc-700 dark:bg-zinc-900"
                            >
                              {b.batch_code}: <strong>{b.quantity_remaining}</strong> · {b.expiration_date ?? "no-exp"}
                              {b.days_to_expiry !== null ? ` (${b.days_to_expiry}d)` : ""}
                            </span>
                          ))}
                        </div>
                      </td>
                    </tr>
                  )}
                </React.Fragment>
              );
            })}
          </tbody>
        </table>
      </Card>

      <Card>
        <h2 className="mb-3 text-sm font-semibold">{isVi ? "Nhật ký biến động kho gần đây" : "Recent Stock Movements"}</h2>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b text-slate-500 dark:border-zinc-800">
              <tr>
                <th className="py-1.5">Store · SKU</th>
                <th className="py-1.5">{isVi ? "Loại" : "Type"}</th>
                <th className="py-1.5 text-right">{isVi ? "Biến động" : "Delta"}</th>
                <th className="py-1.5">{isVi ? "Ghi chú" : "Notes"}</th>
                <th className="py-1.5 text-right">{isVi ? "Thời gian" : "Time"}</th>
              </tr>
            </thead>
            <tbody className="divide-y dark:divide-zinc-800">
              {movements.map((m) => (
                <tr key={m.id}>
                  <td className="py-1.5 font-mono">{m.store_code} · {m.sku}</td>
                  <td className="py-1.5">{m.movement_type}</td>
                  <td className={`py-1.5 text-right font-semibold ${m.quantity_delta >= 0 ? "text-emerald-600" : "text-rose-600"}`}>
                    {m.quantity_delta > 0 ? `+${m.quantity_delta}` : m.quantity_delta}
                  </td>
                  <td className="py-1.5 text-slate-500">{m.notes ?? "—"}</td>
                  <td className="py-1.5 text-right text-slate-400">{formatDateTime(m.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      {showAdjust && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <Card className="w-full max-w-md">
            <h2 className="text-base font-bold">{isVi ? "Điều chỉnh tồn kho / Nhập lô FEFO" : "Adjust Stock / Receive FEFO Batch"}</h2>
            <form onSubmit={submitAdjustment} className="mt-4 space-y-3 text-xs">
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="font-medium">{isVi ? "Cửa hàng" : "Store"}</label>
                  <select
                    required
                    value={adjForm.store_id}
                    onChange={(e) => setAdjForm({ ...adjForm, store_id: e.target.value })}
                    className="mt-1 w-full rounded-lg border px-2 py-1.5 dark:border-zinc-700 dark:bg-zinc-950"
                  >
                    {stores.map((s) => (
                      <option key={s.id} value={s.id}>{s.code} · {s.name}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="font-medium">{isVi ? "Nghiệp vụ" : "Movement Type"}</label>
                  <select
                    value={adjForm.movement_type}
                    onChange={(e) => setAdjForm({ ...adjForm, movement_type: e.target.value })}
                    className="mt-1 w-full rounded-lg border px-2 py-1.5 dark:border-zinc-700 dark:bg-zinc-950"
                  >
                    <option value="cycle_count">cycle_count</option>
                    <option value="batch_receipt">batch_receipt</option>
                    <option value="manual_adjustment">manual_adjustment</option>
                    <option value="damage_writeoff">damage_writeoff</option>
                  </select>
                </div>
              </div>
              <div>
                <label className="font-medium">{isVi ? "Sản phẩm" : "Product"}</label>
                <select
                  required
                  value={adjForm.product_id}
                  onChange={(e) => setAdjForm({ ...adjForm, product_id: e.target.value })}
                  className="mt-1 w-full rounded-lg border px-2 py-1.5 dark:border-zinc-700 dark:bg-zinc-950"
                >
                  {uniqueProducts.map((p) => (
                    <option key={p.id} value={p.id}>{p.sku} · {p.name}</option>
                  ))}
                </select>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="font-medium">{isVi ? "Số lượng (±)" : "Quantity Delta (±)"}</label>
                  <input
                    type="number"
                    required
                    value={adjForm.quantity_delta}
                    onChange={(e) => setAdjForm({ ...adjForm, quantity_delta: e.target.value })}
                    className="mt-1 w-full rounded-lg border px-3 py-1.5 dark:border-zinc-700 dark:bg-zinc-950"
                  />
                </div>
                <div>
                  <label className="font-medium">{isVi ? "Mã lô (tùy chọn)" : "Batch Code"}</label>
                  <input
                    value={adjForm.batch_code}
                    onChange={(e) => setAdjForm({ ...adjForm, batch_code: e.target.value })}
                    placeholder="LOT-2026-01"
                    className="mt-1 w-full rounded-lg border px-3 py-1.5 dark:border-zinc-700 dark:bg-zinc-950"
                  />
                </div>
              </div>
              <div>
                <label className="font-medium">{isVi ? "Hạn sử dụng (nếu nhập lô)" : "Expiration Date (if positive batch)"}</label>
                <input
                  type="date"
                  value={adjForm.expiration_date}
                  onChange={(e) => setAdjForm({ ...adjForm, expiration_date: e.target.value })}
                  className="mt-1 w-full rounded-lg border px-3 py-1.5 dark:border-zinc-700 dark:bg-zinc-950"
                />
              </div>
              <input
                value={adjForm.notes}
                onChange={(e) => setAdjForm({ ...adjForm, notes: e.target.value })}
                placeholder={isVi ? "Ghi chú kiểm kê / lý do..." : "Notes / reason..."}
                className="w-full rounded-lg border px-3 py-1.5 dark:border-zinc-700 dark:bg-zinc-950"
              />
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => setShowAdjust(false)} className="rounded-lg border px-3 py-1.5 dark:border-zinc-700">
                  {isVi ? "Hủy" : "Cancel"}
                </button>
                <button type="submit" className="rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white">
                  {isVi ? "Lưu biến động" : "Record Movement"}
                </button>
              </div>
            </form>
          </Card>
        </div>
      )}
    </div>
  );
}
