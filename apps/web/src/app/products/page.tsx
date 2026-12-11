"use client";

import React, { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ChevronLeft, ChevronRight, Edit3, Plus, Power, Search, Trash2, X } from "lucide-react";
import { useWorkspace } from "@/components/Providers";
import { apiFetch } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Card, ConfirmDialog, ErrorState, LoadingState, StatusBadge } from "@/components/ui";

interface ProductRow {
  id: string;
  sku: string;
  name: string;
  category_code: string | null;
  category_name: string | null;
  supplier_name: string | null;
  selling_price: number;
  purchasing_cost: number;
  lead_time_days: number;
  min_order_qty: number;
  order_pack_size: number;
  reorder_threshold: number;
  total_on_hand: number;
  is_perishable: boolean;
  shelf_life_days: number | null;
  is_active: boolean;
  is_synthetic: boolean;
}

interface ProductDetail {
  product: {
    id: string;
    sku: string;
    name: string;
    description: string | null;
    category: string | null;
    category_code: string | null;
    supplier: { id: string; name: string; lead_time_days: number; reliability_score: number } | null;
    selling_price: number;
    purchasing_cost: number;
    lead_time_days: number;
    min_order_qty: number;
    order_pack_size: number;
    reorder_threshold: number;
    is_perishable: boolean;
    shelf_life_days: number | null;
    is_active: boolean;
  };
  sales_history: Array<{ date: string; quantity: number }>;
  movements: Array<{ id: string; movement_type: string; quantity_delta: number; created_at: string }>;
  forecasts: Array<{ target_date: string; p10: number; p50: number; p90: number }>;
  latest_recommendation: { action: string; recommended_qty: number; risk_if_ignored: string } | null;
}

export default function ProductsPage() {
  const { locale, formatMoney, formatDateTime } = useI18n();
  const { selectedStoreId } = useWorkspace();
  const isVi = locale === "vi";
  const qc = useQueryClient();

  const [search, setSearch] = useState("");
  const [activeFilter, setActiveFilter] = useState<"all" | "true" | "false">("all");
  const [page, setPage] = useState(1);
  const pageSize = 20;

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [showCreate, setShowCreate] = useState(false);
  const [editingProduct, setEditingProduct] = useState<ProductRow | null>(null);
  const [deletingProduct, setDeletingProduct] = useState<ProductRow | null>(null);
  const [banner, setBanner] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  const [form, setForm] = useState({
    sku: "",
    name: "",
    category_code: "BEV",
    selling_price: "25000",
    purchasing_cost: "17000",
    lead_time_days: "3",
    min_order_qty: "12",
    order_pack_size: "12",
    reorder_threshold: "10",
    initial_stock_qty: "24",
    is_perishable: false,
    shelf_life_days: "14",
  });

  const [editForm, setEditForm] = useState({
    name: "",
    category_code: "",
    selling_price: "",
    purchasing_cost: "",
    lead_time_days: "",
    min_order_qty: "",
    order_pack_size: "",
    reorder_threshold: "",
    is_perishable: false,
    shelf_life_days: "",
    is_active: true,
  });

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["products", search, activeFilter, page, selectedStoreId],
    queryFn: () => {
      const params = new URLSearchParams({
        page: String(page),
        page_size: String(pageSize),
      });
      if (search.trim()) params.set("search", search.trim());
      if (activeFilter !== "all") params.set("is_active", activeFilter);
      if (selectedStoreId) params.set("store_id", selectedStoreId);
      return apiFetch<{ items: ProductRow[]; total: number; page: number; page_size: number }>(
        `/products?${params.toString()}`
      );
    },
  });

  const { data: detail } = useQuery({
    queryKey: ["product-detail", selectedId],
    queryFn: () => apiFetch<ProductDetail>(`/products/${selectedId}`),
    enabled: Boolean(selectedId),
  });

  const openEdit = (p: ProductRow, e?: React.MouseEvent) => {
    e?.stopPropagation();
    setBanner(null);
    setEditForm({
      name: p.name,
      category_code: p.category_code ?? "GENERAL",
      selling_price: String(p.selling_price),
      purchasing_cost: String(p.purchasing_cost),
      lead_time_days: String(p.lead_time_days),
      min_order_qty: String(p.min_order_qty),
      order_pack_size: String(p.order_pack_size),
      reorder_threshold: String(p.reorder_threshold),
      is_perishable: p.is_perishable,
      shelf_life_days: p.shelf_life_days ? String(p.shelf_life_days) : "",
      is_active: p.is_active,
    });
    setEditingProduct(p);
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setBanner(null);
    try {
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
          reorder_threshold: Number(form.reorder_threshold),
          initial_stock_qty: Number(form.initial_stock_qty),
          is_perishable: form.is_perishable,
          shelf_life_days: form.is_perishable && form.shelf_life_days ? Number(form.shelf_life_days) : null,
          store_id: selectedStoreId || null,
        }),
      });
      setShowCreate(false);
      setForm({ ...form, sku: "", name: "" });
      setBanner({ type: "ok", text: isVi ? "Đã tạo sản phẩm mới." : "Product created." });
      qc.invalidateQueries({ queryKey: ["products"] });
    } catch (err) {
      setBanner({ type: "err", text: err instanceof Error ? err.message : "Error" });
    }
  };

  const handleUpdate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingProduct) return;
    setBanner(null);
    try {
      await apiFetch(`/products/${editingProduct.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          name: editForm.name,
          category_code: editForm.category_code,
          selling_price: Number(editForm.selling_price),
          purchasing_cost: Number(editForm.purchasing_cost),
          lead_time_days: Number(editForm.lead_time_days),
          min_order_qty: Number(editForm.min_order_qty),
          order_pack_size: Number(editForm.order_pack_size),
          reorder_threshold: Number(editForm.reorder_threshold),
          is_perishable: editForm.is_perishable,
          shelf_life_days: editForm.is_perishable && editForm.shelf_life_days ? Number(editForm.shelf_life_days) : null,
          is_active: editForm.is_active,
        }),
      });
      setEditingProduct(null);
      setBanner({ type: "ok", text: isVi ? "Đã cập nhật sản phẩm." : "Product updated." });
      await qc.invalidateQueries({ queryKey: ["products"] });
      await qc.invalidateQueries({ queryKey: ["product-detail", editingProduct.id] });
    } catch (err) {
      setBanner({ type: "err", text: err instanceof Error ? err.message : "Error" });
    }
  };

  const toggleActive = async (p: ProductRow, e: React.MouseEvent) => {
    e.stopPropagation();
    setBanner(null);
    try {
      await apiFetch(`/products/${p.id}`, {
        method: "PATCH",
        body: JSON.stringify({ is_active: !p.is_active }),
      });
      setBanner({
        type: "ok",
        text: isVi
          ? `Đã ${!p.is_active ? "kích hoạt" : "ngừng kinh doanh"} ${p.sku}.`
          : `${p.sku} marked ${!p.is_active ? "active" : "inactive"}.`,
      });
      await qc.invalidateQueries({ queryKey: ["products"] });
    } catch (err) {
      setBanner({ type: "err", text: err instanceof Error ? err.message : "Error" });
    }
  };

  const confirmDelete = async () => {
    if (!deletingProduct) return;
    setBanner(null);
    try {
      await apiFetch(`/products/${deletingProduct.id}`, { method: "DELETE" });
      if (selectedId === deletingProduct.id) setSelectedId(null);
      setDeletingProduct(null);
      setBanner({ type: "ok", text: isVi ? "Đã xóa sản phẩm." : "Product deleted." });
      await qc.invalidateQueries({ queryKey: ["products"] });
    } catch (err) {
      setDeletingProduct(null);
      setBanner({
        type: "err",
        text:
          err instanceof Error
            ? err.message
            : isVi
            ? "Không thể xóa sản phẩm đã có lịch sử giao dịch; hãy chuyển sang Ngừng kinh doanh."
            : "Cannot delete product with existing history; deactivate it instead.",
      });
    }
  };

  if (isLoading) return <LoadingState />;
  if (error || !data) return <ErrorState message={error instanceof Error ? error.message : "Error"} onRetry={() => refetch()} />;

  const totalPages = Math.max(1, Math.ceil(data.total / pageSize));

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-bold">
          {isVi ? "Quản lý sản phẩm" : "Product Management"} ({data.total})
        </h1>
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
            <input
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
              placeholder={isVi ? "Tìm SKU hoặc tên..." : "Search SKU or name..."}
              className="rounded-lg border border-slate-200 bg-white py-1.5 pl-8 pr-3 text-sm dark:border-zinc-700 dark:bg-zinc-900"
            />
          </div>
          <select
            aria-label="Filter product status"
            value={activeFilter}
            onChange={(e) => {
              setActiveFilter(e.target.value as typeof activeFilter);
              setPage(1);
            }}
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs dark:border-zinc-700 dark:bg-zinc-900"
          >
            <option value="all">{isVi ? "Tất cả trạng thái" : "All Status"}</option>
            <option value="true">{isVi ? "Đang bán" : "Active"}</option>
            <option value="false">{isVi ? "Ngừng bán" : "Inactive"}</option>
          </select>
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

      {banner && (
        <div
          className={`rounded-lg border px-4 py-2 text-xs ${
            banner.type === "ok"
              ? "border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/50 dark:text-emerald-300"
              : "border-rose-200 bg-rose-50 text-rose-800 dark:border-rose-900 dark:bg-rose-950/50 dark:text-rose-300"
          }`}
        >
          {banner.text}
        </div>
      )}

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
              <th className="px-4 py-3 text-right">{isVi ? "Thao tác" : "Actions"}</th>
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
                  <div className="mt-0.5 flex gap-1">
                    {p.is_perishable && <StatusBadge label="FEFO" variant="amber" />}
                    {!p.is_active && <StatusBadge label={isVi ? "Ngừng bán" : "Inactive"} variant="slate" />}
                  </div>
                </td>
                <td className="px-4 py-2.5 text-slate-500">{p.category_name ?? "—"}</td>
                <td className="px-4 py-2.5 text-right">{formatMoney(p.selling_price)}</td>
                <td className="px-4 py-2.5 text-right">{formatMoney(p.purchasing_cost)}</td>
                <td className="px-4 py-2.5 text-right font-semibold">{p.total_on_hand}</td>
                <td className="px-4 py-2.5 text-right">{p.min_order_qty} / {p.order_pack_size}</td>
                <td className="px-4 py-2.5">{p.lead_time_days}d</td>
                <td className="px-4 py-2.5 text-right">
                  <div className="inline-flex items-center gap-1">
                    <button
                      type="button"
                      title={isVi ? "Sửa" : "Edit"}
                      onClick={(e) => openEdit(p, e)}
                      className="rounded p-1 text-slate-600 hover:bg-slate-100 dark:text-zinc-300 dark:hover:bg-zinc-800"
                    >
                      <Edit3 className="h-3.5 w-3.5" />
                    </button>
                    <button
                      type="button"
                      title={p.is_active ? (isVi ? "Ngừng bán" : "Deactivate") : (isVi ? "Kích hoạt" : "Activate")}
                      onClick={(e) => toggleActive(p, e)}
                      className="rounded p-1 text-slate-600 hover:bg-slate-100 dark:text-zinc-300 dark:hover:bg-zinc-800"
                    >
                      <Power className={`h-3.5 w-3.5 ${p.is_active ? "text-emerald-600" : "text-slate-400"}`} />
                    </button>
                    <button
                      type="button"
                      title={isVi ? "Xóa" : "Delete"}
                      onClick={(e) => {
                        e.stopPropagation();
                        setDeletingProduct(p);
                      }}
                      className="rounded p-1 text-rose-600 hover:bg-rose-50 dark:hover:bg-rose-950/40"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      <div className="flex items-center justify-between text-xs text-slate-500">
        <span>
          {isVi ? `Trang ${page} / ${totalPages}` : `Page ${page} of ${totalPages}`} ({data.total} {isVi ? "sản phẩm" : "products"})
        </span>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            disabled={page <= 1}
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            className="flex items-center gap-1 rounded-md border border-slate-200 px-2.5 py-1 disabled:opacity-40 dark:border-zinc-700"
          >
            <ChevronLeft className="h-3.5 w-3.5" />
            <span>{isVi ? "Trước" : "Prev"}</span>
          </button>
          <button
            type="button"
            disabled={page >= totalPages}
            onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            className="flex items-center gap-1 rounded-md border border-slate-200 px-2.5 py-1 disabled:opacity-40 dark:border-zinc-700"
          >
            <span>{isVi ? "Sau" : "Next"}</span>
            <ChevronRight className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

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
              <input required placeholder={isVi ? "Tên sản phẩm" : "Product Name"} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className="w-full rounded-lg border px-3 py-2 dark:border-zinc-700 dark:bg-zinc-950" />
              <input required placeholder={isVi ? "Mã danh mục (VD: BEV)" : "Category Code"} value={form.category_code} onChange={(e) => setForm({ ...form, category_code: e.target.value })} className="w-full rounded-lg border px-3 py-2 dark:border-zinc-700 dark:bg-zinc-950" />
              <div className="grid grid-cols-2 gap-2">
                <input type="number" required placeholder={isVi ? "Giá bán" : "Selling Price"} value={form.selling_price} onChange={(e) => setForm({ ...form, selling_price: e.target.value })} className="rounded-lg border px-3 py-2 dark:border-zinc-700 dark:bg-zinc-950" />
                <input type="number" required placeholder={isVi ? "Giá nhập" : "Purchasing Cost"} value={form.purchasing_cost} onChange={(e) => setForm({ ...form, purchasing_cost: e.target.value })} className="rounded-lg border px-3 py-2 dark:border-zinc-700 dark:bg-zinc-950" />
              </div>
              <div className="grid grid-cols-4 gap-2">
                <input type="number" placeholder="Lead Time" value={form.lead_time_days} onChange={(e) => setForm({ ...form, lead_time_days: e.target.value })} className="rounded-lg border px-2 py-2 dark:border-zinc-700 dark:bg-zinc-950" />
                <input type="number" placeholder="MOQ" value={form.min_order_qty} onChange={(e) => setForm({ ...form, min_order_qty: e.target.value })} className="rounded-lg border px-2 py-2 dark:border-zinc-700 dark:bg-zinc-950" />
                <input type="number" placeholder="Pack" value={form.order_pack_size} onChange={(e) => setForm({ ...form, order_pack_size: e.target.value })} className="rounded-lg border px-2 py-2 dark:border-zinc-700 dark:bg-zinc-950" />
                <input type="number" placeholder="Stock" value={form.initial_stock_qty} onChange={(e) => setForm({ ...form, initial_stock_qty: e.target.value })} className="rounded-lg border px-2 py-2 dark:border-zinc-700 dark:bg-zinc-950" />
              </div>
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={form.is_perishable} onChange={(e) => setForm({ ...form, is_perishable: e.target.checked })} />
                <span>{isVi ? "Hàng dễ hỏng (FEFO)" : "Perishable (FEFO)"}</span>
              </label>
              {form.is_perishable && (
                <input type="number" min={1} placeholder={isVi ? "Hạn dùng (ngày)" : "Shelf life (days)"} value={form.shelf_life_days} onChange={(e) => setForm({ ...form, shelf_life_days: e.target.value })} className="w-full rounded-lg border px-3 py-2 dark:border-zinc-700 dark:bg-zinc-950" />
              )}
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

      {editingProduct && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <Card className="w-full max-w-md">
            <h2 className="text-base font-bold">
              {isVi ? "Chỉnh sửa sản phẩm" : "Edit Product"} — {editingProduct.sku}
            </h2>
            <form onSubmit={handleUpdate} className="mt-4 space-y-3 text-xs">
              <input required value={editForm.name} onChange={(e) => setEditForm({ ...editForm, name: e.target.value })} className="w-full rounded-lg border px-3 py-2 dark:border-zinc-700 dark:bg-zinc-950" />
              <input required value={editForm.category_code} onChange={(e) => setEditForm({ ...editForm, category_code: e.target.value })} placeholder="Category Code" className="w-full rounded-lg border px-3 py-2 dark:border-zinc-700 dark:bg-zinc-950" />
              <div className="grid grid-cols-2 gap-2">
                <input type="number" required value={editForm.selling_price} onChange={(e) => setEditForm({ ...editForm, selling_price: e.target.value })} placeholder="Price" className="rounded-lg border px-3 py-2 dark:border-zinc-700 dark:bg-zinc-950" />
                <input type="number" required value={editForm.purchasing_cost} onChange={(e) => setEditForm({ ...editForm, purchasing_cost: e.target.value })} placeholder="Cost" className="rounded-lg border px-3 py-2 dark:border-zinc-700 dark:bg-zinc-950" />
              </div>
              <div className="grid grid-cols-4 gap-2">
                <input type="number" value={editForm.lead_time_days} onChange={(e) => setEditForm({ ...editForm, lead_time_days: e.target.value })} title="Lead Time" className="rounded-lg border px-2 py-2 dark:border-zinc-700 dark:bg-zinc-950" />
                <input type="number" min={1} value={editForm.min_order_qty} onChange={(e) => setEditForm({ ...editForm, min_order_qty: e.target.value })} title="MOQ" className="rounded-lg border px-2 py-2 dark:border-zinc-700 dark:bg-zinc-950" />
                <input type="number" min={1} value={editForm.order_pack_size} onChange={(e) => setEditForm({ ...editForm, order_pack_size: e.target.value })} title="Pack" className="rounded-lg border px-2 py-2 dark:border-zinc-700 dark:bg-zinc-950" />
                <input type="number" min={0} value={editForm.reorder_threshold} onChange={(e) => setEditForm({ ...editForm, reorder_threshold: e.target.value })} title="ROP" className="rounded-lg border px-2 py-2 dark:border-zinc-700 dark:bg-zinc-950" />
              </div>
              <div className="flex items-center gap-4">
                <label className="flex items-center gap-2">
                  <input type="checkbox" checked={editForm.is_perishable} onChange={(e) => setEditForm({ ...editForm, is_perishable: e.target.checked })} />
                  <span>FEFO</span>
                </label>
                <label className="flex items-center gap-2">
                  <input type="checkbox" checked={editForm.is_active} onChange={(e) => setEditForm({ ...editForm, is_active: e.target.checked })} />
                  <span>{isVi ? "Đang kinh doanh" : "Active"}</span>
                </label>
              </div>
              {editForm.is_perishable && (
                <input type="number" min={1} placeholder={isVi ? "Hạn dùng (ngày)" : "Shelf life (days)"} value={editForm.shelf_life_days} onChange={(e) => setEditForm({ ...editForm, shelf_life_days: e.target.value })} className="w-full rounded-lg border px-3 py-2 dark:border-zinc-700 dark:bg-zinc-950" />
              )}
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => setEditingProduct(null)} className="rounded-lg border px-3 py-1.5 dark:border-zinc-700">
                  {isVi ? "Hủy" : "Cancel"}
                </button>
                <button type="submit" className="rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white">
                  {isVi ? "Lưu thay đổi" : "Save Changes"}
                </button>
              </div>
            </form>
          </Card>
        </div>
      )}

      <ConfirmDialog
        open={Boolean(deletingProduct)}
        title={isVi ? "Xác nhận xóa sản phẩm" : "Delete Product"}
        description={
          deletingProduct
            ? isVi
              ? `Bạn có chắc muốn xóa ${deletingProduct.sku} (${deletingProduct.name})?`
              : `Are you sure you want to delete ${deletingProduct.sku} (${deletingProduct.name})?`
            : ""
        }
        onConfirm={confirmDelete}
        onCancel={() => setDeletingProduct(null)}
      />
    </div>
  );
}
