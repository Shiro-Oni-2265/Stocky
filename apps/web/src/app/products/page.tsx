"use client";

import React, { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Plus, Search, X } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Card, ErrorState, LoadingState, StatusBadge } from "@/components/ui";

interface ProductRow {
  id: string;
  sku: string;
  name: string;
  category_name: string | null;
  supplier_name: string | null;
  selling_price: number;
  purchasing_cost: number;
  lead_time_days: number;
  min_order_qty: number;
  order_pack_size: number;
  total_on_hand: number;
  is_perishable: boolean;
  is_synthetic: boolean;
}

interface ProductDetail {
  product: {
    id: string;
    sku: string;
    name: string;
    description: string | null;
    category: string | null;
    supplier: { name: string; lead_time_days: number; reliability_score: number } | null;
    selling_price: number;
    purchasing_cost: number;
    min_order_qty: number;
    order_pack_size: number;
  };
  sales_history: Array<{ date: string; quantity: number }>;
  movements: Array<{ id: string; movement_type: string; quantity_delta: number; created_at: string }>;
  forecasts: Array<{ target_date: string; p10: number; p50: number; p90: number }>;
  latest_recommendation: { action: string; recommended_qty: number; risk_if_ignored: string } | null;
}

export default function ProductsPage() {
  const { locale, formatMoney, formatDateTime } = useI18n();
  const isVi = locale === "vi";
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [showCreate, setShowCreate] = useState(false);

  const [form, setForm] = useState({
    sku: "",
    name: "",
    category_code: "BEV",
    selling_price: "25000",
    purchasing_cost: "17000",
    lead_time_days: "3",
    min_order_qty: "12",
    order_pack_size: "12",
    initial_stock_qty: "24",
  });

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["products", search],
    queryFn: () => apiFetch<{ items: ProductRow[]; total: number }>(`/products?page_size=100&search=${encodeURIComponent(search)}`),
  });

  const { data: detail } = useQuery({
    queryKey: ["product-detail", selectedId],
    queryFn: () => apiFetch<ProductDetail>(`/products/${selectedId}`),
    enabled: Boolean(selectedId),
  });

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    await apiFetch("/products", {
      method: "POST",
      body: JSON.stringify({
        sku: form.sku,
        name: form.name,
        category_code: form.category_code,
        selling_price: Number(form.selling_price),
        purchasing_cost: Number(form.purchasing_cost),
        lead_time_days: Number(form.lead_time_days),
        min_order_qty: Number(form.min_order_qty),
        order_pack_size: Number(form.order_pack_size),
        initial_stock_qty: Number(form.initial_stock_qty),
      }),
    });
    setShowCreate(false);
    setForm({ ...form, sku: "", name: "" });
    qc.invalidateQueries({ queryKey: ["products"] });
  };

  if (isLoading) return <LoadingState />;
  if (error || !data) return <ErrorState message={error instanceof Error ? error.message : "Error"} onRetry={() => refetch()} />;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-bold">{isVi ? "Quản lý sản phẩm" : "Product Management"} ({data.total})</h1>
        <div className="flex items-center gap-2">
          <div className="relative">
            <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={isVi ? "Tìm SKU hoặc tên..." : "Search SKU or name..."}
              className="rounded-lg border border-slate-200 bg-white py-1.5 pl-8 pr-3 text-sm dark:border-zinc-700 dark:bg-zinc-900"
            />
          </div>
          <button
            type="button"
            onClick={() => setShowCreate(true)}
            className="flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700"
          >
            <Plus className="h-4 w-4" />
            <span>{isVi ? "Thêm sản phẩm" : "Add Product"}</span>
          </button>
        </div>
      </div>

      <Card className="overflow-x-auto p-0">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-slate-200 bg-slate-50 text-slate-600 dark:border-zinc-800 dark:bg-zinc-800/60 dark:text-zinc-300">
            <tr>
              <th className="px-4 py-3">SKU</th>
              <th className="px-4 py-3">{isVi ? "Tên sản phẩm" : "Product"}</th>
              <th className="px-4 py-3">{isVi ? "Danh mục" : "Category"}</th>
              <th className="px-4 py-3 text-right">{isVi ? "Giá bán" : "Price"}</th>
              <th className="px-4 py-3 text-right">{isVi ? "Giá nhập" : "Cost"}</th>
              <th className="px-4 py-3 text-right">{isVi ? "Tồn kho" : "On Hand"}</th>
              <th className="px-4 py-3 text-right">MOQ / Pack</th>
              <th className="px-4 py-3">Lead Time</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-zinc-800">
            {data.items.map((p) => (
              <tr
                key={p.id}
                onClick={() => setSelectedId(p.id)}
                className="cursor-pointer hover:bg-emerald-50/40 dark:hover:bg-zinc-800/40"
              >
                <td className="px-4 py-2.5 font-mono font-semibold">{p.sku}</td>
                <td className="px-4 py-2.5">
                  <div className="font-medium">{p.name}</div>
                  {p.is_perishable && <StatusBadge label="FEFO" variant="amber" />}
                </td>
                <td className="px-4 py-2.5 text-slate-500">{p.category_name ?? "—"}</td>
                <td className="px-4 py-2.5 text-right">{formatMoney(p.selling_price)}</td>
                <td className="px-4 py-2.5 text-right">{formatMoney(p.purchasing_cost)}</td>
                <td className="px-4 py-2.5 text-right font-semibold">{p.total_on_hand}</td>
                <td className="px-4 py-2.5 text-right">{p.min_order_qty} / {p.order_pack_size}</td>
                <td className="px-4 py-2.5">{p.lead_time_days}d</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      {selectedId && detail && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/40">
          <div className="h-full w-full max-w-xl overflow-y-auto bg-white p-6 shadow-2xl dark:bg-zinc-900">
            <div className="flex items-start justify-between">
              <div>
                <div className="font-mono text-xs text-emerald-600">{detail.product.sku}</div>
                <h2 className="text-lg font-bold">{detail.product.name}</h2>
                <p className="text-xs text-slate-500">
                  {detail.product.supplier ? `${detail.product.supplier.name} (LT ${detail.product.supplier.lead_time_days}d)` : "—"}
                </p>
              </div>
              <button type="button" onClick={() => setSelectedId(null)} className="rounded p-1 hover:bg-slate-100 dark:hover:bg-zinc-800">
                <X className="h-5 w-5" />
              </button>
            </div>

            {detail.latest_recommendation && (
              <div className="mt-4 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-xs dark:border-emerald-900 dark:bg-emerald-950/40">
                <div className="font-semibold">
                  AI Recommendation: {detail.latest_recommendation.action} ({detail.latest_recommendation.recommended_qty} units)
                </div>
                <div className="mt-1 text-slate-600 dark:text-zinc-300">{detail.latest_recommendation.risk_if_ignored}</div>
              </div>
            )}

            <div className="mt-5">
              <h3 className="mb-2 text-xs font-semibold uppercase text-slate-500">{isVi ? "Lịch sử bán hàng" : "Sales History"}</h3>
              <div className="h-44 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={detail.sales_history}>
                    <XAxis dataKey="date" tick={{ fontSize: 10 }} tickFormatter={(v) => String(v).slice(5)} />
                    <YAxis tick={{ fontSize: 10 }} />
                    <Tooltip />
                    <Line type="monotone" dataKey="quantity" stroke="#059669" dot={false} strokeWidth={2} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="mt-5">
              <h3 className="mb-2 text-xs font-semibold uppercase text-slate-500">{isVi ? "Biến động kho gần nhất" : "Recent Movements"}</h3>
              <div className="space-y-1.5 text-xs">
                {detail.movements.slice(0, 6).map((m) => (
                  <div key={m.id} className="flex justify-between border-b border-slate-100 py-1 dark:border-zinc-800">
                    <span>{m.movement_type}</span>
                    <span className="font-semibold">{m.quantity_delta > 0 ? `+${m.quantity_delta}` : m.quantity_delta}</span>
                    <span className="text-slate-400">{formatDateTime(m.created_at)}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      {showCreate && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <Card className="w-full max-w-md">
            <h2 className="text-base font-bold">{isVi ? "Tạo sản phẩm mới" : "Create Product"}</h2>
            <form onSubmit={handleCreate} className="mt-4 space-y-3 text-xs">
              <input required placeholder="SKU" value={form.sku} onChange={(e) => setForm({ ...form, sku: e.target.value })} className="w-full rounded-lg border px-3 py-2 dark:border-zinc-700 dark:bg-zinc-950" />
              <input required placeholder="Product Name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className="w-full rounded-lg border px-3 py-2 dark:border-zinc-700 dark:bg-zinc-950" />
              <div className="grid grid-cols-2 gap-2">
                <input type="number" required placeholder="Selling Price" value={form.selling_price} onChange={(e) => setForm({ ...form, selling_price: e.target.value })} className="rounded-lg border px-3 py-2 dark:border-zinc-700 dark:bg-zinc-950" />
                <input type="number" required placeholder="Purchasing Cost" value={form.purchasing_cost} onChange={(e) => setForm({ ...form, purchasing_cost: e.target.value })} className="rounded-lg border px-3 py-2 dark:border-zinc-700 dark:bg-zinc-950" />
              </div>
              <div className="grid grid-cols-3 gap-2">
                <input type="number" placeholder="Lead Time" value={form.lead_time_days} onChange={(e) => setForm({ ...form, lead_time_days: e.target.value })} className="rounded-lg border px-3 py-2 dark:border-zinc-700 dark:bg-zinc-950" />
                <input type="number" placeholder="MOQ" value={form.min_order_qty} onChange={(e) => setForm({ ...form, min_order_qty: e.target.value })} className="rounded-lg border px-3 py-2 dark:border-zinc-700 dark:bg-zinc-950" />
                <input type="number" placeholder="Initial Stock" value={form.initial_stock_qty} onChange={(e) => setForm({ ...form, initial_stock_qty: e.target.value })} className="rounded-lg border px-3 py-2 dark:border-zinc-700 dark:bg-zinc-950" />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => setShowCreate(false)} className="rounded-lg border px-3 py-1.5 dark:border-zinc-700">
                  {isVi ? "Hủy" : "Cancel"}
                </button>
                <button type="submit" className="rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white">
                  {isVi ? "Tạo" : "Create"}
                </button>
              </div>
            </form>
          </Card>
        </div>
      )}
    </div>
  );
}
