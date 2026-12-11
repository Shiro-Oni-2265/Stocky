"use client";

import React, { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Edit3, Plus, Trash2 } from "lucide-react";
import { useWorkspace } from "@/components/Providers";
import { apiFetch } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Card, ErrorState, LoadingState, StatusBadge } from "@/components/ui";

interface POItem {
  id: string;
  product_id: string;
  sku: string;
  product_name: string;
  ordered_qty: number;
  received_qty: number;
  unit_cost: number;
  line_total: number;
}

interface PORow {
  id: string;
  po_number: string;
  status: string;
  store_id: string;
  store_code: string | null;
  supplier_id: string | null;
  supplier_name: string | null;
  total_amount: number;
  expected_delivery_date: string | null;
  notes: string | null;
  items: POItem[];
}

interface ProductOption {
  id: string;
  sku: string;
  name: string;
  purchasing_cost: number;
}

interface SupplierOption {
  id: string;
  name: string;
}

interface DraftLine {
  product_id: string;
  ordered_qty: number;
  unit_cost: number;
}

export default function PurchaseOrdersPage() {
  const { locale, formatMoney } = useI18n();
  const { selectedStoreId, stores } = useWorkspace();
  const isVi = locale === "vi";
  const qc = useQueryClient();

  const [statusFilter, setStatusFilter] = useState("");
  const [receivingPo, setReceivingPo] = useState<PORow | null>(null);
  const [qtys, setQtys] = useState<Record<string, number>>({});
  const [batchCodes, setBatchCodes] = useState<Record<string, string>>({});
  const [expDates, setExpDates] = useState<Record<string, string>>({});

  const [showCreatePo, setShowCreatePo] = useState(false);
  const [editingPo, setEditingPo] = useState<PORow | null>(null);
  const [poStoreId, setPoStoreId] = useState("");
  const [poSupplierId, setPoSupplierId] = useState("");
  const [poNotes, setPoNotes] = useState("");
  const [draftLines, setDraftLines] = useState<DraftLine[]>([]);
  const [msg, setMsg] = useState<string | null>(null);

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["purchase-orders", selectedStoreId, statusFilter],
    queryFn: () => {
      const params = new URLSearchParams();
      if (selectedStoreId) params.set("store_id", selectedStoreId);
      if (statusFilter) params.set("status", statusFilter);
      const q = params.toString();
      return apiFetch<PORow[]>(`/purchase-orders${q ? `?${q}` : ""}`);
    },
  });

  const { data: prodList } = useQuery({
    queryKey: ["products-po-picker"],
    queryFn: () => apiFetch<{ items: ProductOption[] }>("/products?page_size=200&is_active=true"),
  });

  const { data: suppliers = [] } = useQuery({
    queryKey: ["suppliers-po-picker"],
    queryFn: () => apiFetch<SupplierOption[]>("/suppliers"),
  });

  const transition = async (poId: string, status: string) => {
    setMsg(null);
    try {
      await apiFetch(`/purchase-orders/${poId}/status`, {
        method: "POST",
        body: JSON.stringify({ status }),
      });
      await qc.invalidateQueries({ queryKey: ["purchase-orders"] });
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Error");
    }
  };

  const openReceive = (po: PORow) => {
    const initQty: Record<string, number> = {};
    const initBatch: Record<string, string> = {};
    const initExp: Record<string, string> = {};
    po.items.forEach((it) => {
      initQty[it.product_id] = Math.max(0, it.ordered_qty - it.received_qty);
      initBatch[it.product_id] = "";
      initExp[it.product_id] = "";
    });
    setQtys(initQty);
    setBatchCodes(initBatch);
    setExpDates(initExp);
    setReceivingPo(po);
  };

  const submitReceive = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!receivingPo) return;
    setMsg(null);
    try {
      await apiFetch(`/purchase-orders/${receivingPo.id}/receive`, {
        method: "POST",
        body: JSON.stringify({
          idempotency_key: `ui-${receivingPo.id}-${Date.now()}`,
          lines: receivingPo.items.map((it) => ({
            product_id: it.product_id,
            received_qty: qtys[it.product_id] ?? 0,
            batch_code: batchCodes[it.product_id]?.trim() || null,
            expiration_date: expDates[it.product_id] || null,
          })),
        }),
      });
      setReceivingPo(null);
      await qc.invalidateQueries({ queryKey: ["purchase-orders"] });
      await qc.invalidateQueries({ queryKey: ["inventory-intelligence"] });
      setMsg(isVi ? "Đã nhập kho đơn hàng và cập nhật tồn kho." : "Purchase order received and inventory updated.");
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Error");
    }
  };

  const openCreateModal = () => {
    const products = prodList?.items ?? [];
    setPoStoreId(selectedStoreId || stores[0]?.id || "");
    setPoSupplierId(suppliers[0]?.id || "");
    setPoNotes("");
    setDraftLines(
      products.length > 0
        ? [{ product_id: products[0].id, ordered_qty: 12, unit_cost: Number(products[0].purchasing_cost) }]
        : []
    );
    setShowCreatePo(true);
  };

  const openEditModal = (po: PORow) => {
    setEditingPo(po);
    setPoNotes(po.notes || "");
    setDraftLines(
      po.items.map((it) => ({
        product_id: it.product_id,
        ordered_qty: it.ordered_qty,
        unit_cost: it.unit_cost,
      }))
    );
  };

  const addDraftLine = () => {
    const products = prodList?.items ?? [];
    if (products.length === 0) return;
    const firstUnused = products.find((p) => !draftLines.some((l) => l.product_id === p.id)) || products[0];
    setDraftLines([
      ...draftLines,
      { product_id: firstUnused.id, ordered_qty: 12, unit_cost: Number(firstUnused.purchasing_cost) },
    ]);
  };

  const submitCreatePo = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    try {
      await apiFetch("/purchase-orders", {
        method: "POST",
        body: JSON.stringify({
          store_id: poStoreId,
          supplier_id: poSupplierId || null,
          notes: poNotes || null,
          items: draftLines.map((l) => ({
            product_id: l.product_id,
            ordered_qty: Number(l.ordered_qty),
            unit_cost: Number(l.unit_cost),
          })),
        }),
      });
      setShowCreatePo(false);
      setMsg(isVi ? "Đã tạo đơn đặt hàng nháp." : "Draft purchase order created.");
      await qc.invalidateQueries({ queryKey: ["purchase-orders"] });
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Error");
    }
  };

  const submitEditPo = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingPo) return;
    setMsg(null);
    try {
      await apiFetch(`/purchase-orders/${editingPo.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          notes: poNotes,
          items: draftLines.map((l) => ({
            product_id: l.product_id,
            ordered_qty: Number(l.ordered_qty),
            unit_cost: Number(l.unit_cost),
          })),
        }),
      });
      setEditingPo(null);
      setMsg(isVi ? "Đã cập nhật đơn đặt hàng nháp." : "Draft purchase order updated.");
      await qc.invalidateQueries({ queryKey: ["purchase-orders"] });
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Error");
    }
  };

  if (isLoading) return <LoadingState />;
  if (error || !data) return <ErrorState message={error instanceof Error ? error.message : "Error"} onRetry={() => refetch()} />;

  const products = prodList?.items ?? [];

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-xl font-bold">{isVi ? "Quản lý Đơn đặt hàng (PO)" : "Purchase Orders"}</h1>
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Filter PO status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs dark:border-zinc-700 dark:bg-zinc-900"
          >
            <option value="">{isVi ? "Tất cả trạng thái" : "All Statuses"}</option>
            <option value="draft">draft</option>
            <option value="approved">approved</option>
            <option value="ordered">ordered</option>
            <option value="partially_received">partially_received</option>
            <option value="received">received</option>
          </select>
          <button
            type="button"
            onClick={openCreateModal}
            className="flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700"
          >
            <Plus className="h-4 w-4" />
            <span>{isVi ? "Tạo PO nháp thủ công" : "New Draft PO"}</span>
          </button>
        </div>
      </div>

      {msg && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2 text-xs text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/50 dark:text-emerald-300">
          {msg}
        </div>
      )}

      <div className="space-y-3">
        {data.map((po) => (
          <Card key={po.id} className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="font-mono text-sm font-bold">{po.po_number}</span>
                <StatusBadge
                  label={po.status}
                  variant={po.status === "received" ? "emerald" : po.status === "draft" ? "slate" : "amber"}
                />
                <span className="text-xs text-slate-500">
                  {po.store_code} · {po.supplier_name ?? "—"} · {formatMoney(po.total_amount)}
                </span>
              </div>
              <div className="flex flex-wrap gap-1.5 text-xs">
                {po.status === "draft" && (
                  <>
                    <button
                      type="button"
                      onClick={() => openEditModal(po)}
                      className="flex items-center gap-1 rounded-md border border-slate-200 px-2.5 py-1 font-medium hover:bg-slate-50 dark:border-zinc-700 dark:hover:bg-zinc-800"
                    >
                      <Edit3 className="h-3 w-3" />
                      <span>{isVi ? "Sửa nháp" : "Edit Draft"}</span>
                    </button>
                    <button type="button" onClick={() => transition(po.id, "approved")} className="rounded-md bg-emerald-600 px-2.5 py-1 font-semibold text-white">
                      {isVi ? "Phê duyệt" : "Approve"}
                    </button>
                  </>
                )}
                {po.status === "approved" && (
                  <button type="button" onClick={() => transition(po.id, "ordered")} className="rounded-md bg-sky-600 px-2.5 py-1 font-semibold text-white">
                    {isVi ? "Đánh dấu đã đặt" : "Mark Ordered"}
                  </button>
                )}
                {(po.status === "approved" || po.status === "ordered" || po.status === "partially_received") && (
                  <button type="button" onClick={() => openReceive(po)} className="rounded-md bg-slate-900 px-2.5 py-1 font-semibold text-white dark:bg-zinc-100 dark:text-zinc-900">
                    {isVi ? "Nhận hàng vào kho" : "Receive Delivery"}
                  </button>
                )}
                {(po.status === "draft" || po.status === "approved" || po.status === "ordered") && (
                  <button type="button" onClick={() => transition(po.id, "cancelled")} className="rounded-md border border-slate-200 px-2.5 py-1 dark:border-zinc-700">
                    {isVi ? "Hủy" : "Cancel"}
                  </button>
                )}
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b text-slate-500 dark:border-zinc-800">
                  <tr>
                    <th className="py-1">SKU</th>
                    <th className="py-1">{isVi ? "Sản phẩm" : "Product"}</th>
                    <th className="py-1 text-right">{isVi ? "Đặt" : "Ordered"}</th>
                    <th className="py-1 text-right">{isVi ? "Đã nhận" : "Received"}</th>
                    <th className="py-1 text-right">{isVi ? "Thành tiền" : "Total"}</th>
                  </tr>
                </thead>
                <tbody className="divide-y dark:divide-zinc-800">
                  {po.items.map((it) => (
                    <tr key={it.id}>
                      <td className="py-1.5 font-mono">{it.sku}</td>
                      <td className="py-1.5">{it.product_name}</td>
                      <td className="py-1.5 text-right">{it.ordered_qty}</td>
                      <td className="py-1.5 text-right">{it.received_qty}</td>
                      <td className="py-1.5 text-right">{formatMoney(it.line_total)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        ))}
      </div>

      {receivingPo && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <Card className="w-full max-w-2xl">
            <h2 className="text-base font-bold">{isVi ? "Nhận hàng" : "Receive"} — {receivingPo.po_number}</h2>
            <form onSubmit={submitReceive} className="mt-4 space-y-3 text-xs">
              {receivingPo.items.map((it) => (
                <div key={it.id} className="grid grid-cols-1 gap-2 border-b border-slate-100 pb-2 dark:border-zinc-800 sm:grid-cols-4 sm:items-center">
                  <div>
                    <div className="font-semibold">{it.sku}</div>
                    <div className="text-slate-500">{isVi ? "Còn lại" : "Remaining"}: {it.ordered_qty - it.received_qty}</div>
                  </div>
                  <input
                    type="number"
                    min={0}
                    max={it.ordered_qty - it.received_qty}
                    value={qtys[it.product_id] ?? 0}
                    onChange={(e) => setQtys({ ...qtys, [it.product_id]: Number(e.target.value) })}
                    className="rounded-lg border px-2 py-1 text-right dark:border-zinc-700 dark:bg-zinc-950"
                  />
                  <input
                    placeholder={isVi ? "Mã lô (tùy chọn)" : "Batch code"}
                    value={batchCodes[it.product_id] ?? ""}
                    onChange={(e) => setBatchCodes({ ...batchCodes, [it.product_id]: e.target.value })}
                    className="rounded-lg border px-2 py-1 dark:border-zinc-700 dark:bg-zinc-950"
                  />
                  <input
                    type="date"
                    title={isVi ? "Hạn dùng" : "Expiration date"}
                    value={expDates[it.product_id] ?? ""}
                    onChange={(e) => setExpDates({ ...expDates, [it.product_id]: e.target.value })}
                    className="rounded-lg border px-2 py-1 dark:border-zinc-700 dark:bg-zinc-950"
                  />
                </div>
              ))}
              <div className="flex justify-end gap-2 pt-3">
                <button type="button" onClick={() => setReceivingPo(null)} className="rounded-lg border px-3 py-1.5 dark:border-zinc-700">
                  {isVi ? "Hủy" : "Cancel"}
                </button>
                <button type="submit" className="rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white">
                  {isVi ? "Xác nhận nhập kho" : "Confirm Receipt"}
                </button>
              </div>
            </form>
          </Card>
        </div>
      )}

      {(showCreatePo || editingPo) && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <Card className="w-full max-w-2xl max-h-[90vh] overflow-y-auto">
            <h2 className="text-base font-bold">
              {editingPo
                ? `${isVi ? "Sửa đơn đặt hàng nháp" : "Edit Draft PO"} — ${editingPo.po_number}`
                : isVi
                ? "Tạo đơn đặt hàng nháp thủ công"
                : "Create Draft Purchase Order"}
            </h2>
            <form onSubmit={editingPo ? submitEditPo : submitCreatePo} className="mt-4 space-y-3 text-xs">
              {!editingPo && (
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  <div>
                    <label className="font-medium">{isVi ? "Cửa hàng" : "Store"}</label>
                    <select
                      required
                      value={poStoreId}
                      onChange={(e) => setPoStoreId(e.target.value)}
                      className="mt-1 w-full rounded-lg border px-2.5 py-1.5 dark:border-zinc-700 dark:bg-zinc-950"
                    >
                      {stores.map((s) => (
                        <option key={s.id} value={s.id}>{s.code} · {s.name}</option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="font-medium">{isVi ? "Nhà cung cấp" : "Supplier"}</label>
                    <select
                      value={poSupplierId}
                      onChange={(e) => setPoSupplierId(e.target.value)}
                      className="mt-1 w-full rounded-lg border px-2.5 py-1.5 dark:border-zinc-700 dark:bg-zinc-950"
                    >
                      <option value="">{isVi ? "Không chỉ định" : "None"}</option>
                      {suppliers.map((sup) => (
                        <option key={sup.id} value={sup.id}>{sup.name}</option>
                      ))}
                    </select>
                  </div>
                </div>
              )}

              <input
                value={poNotes}
                onChange={(e) => setPoNotes(e.target.value)}
                placeholder={isVi ? "Ghi chú đơn hàng..." : "Order notes..."}
                className="w-full rounded-lg border px-3 py-1.5 dark:border-zinc-700 dark:bg-zinc-950"
              />

              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-semibold">{isVi ? "Danh sách mặt hàng" : "Line Items"}</span>
                  <button
                    type="button"
                    onClick={addDraftLine}
                    className="rounded border border-emerald-600 px-2 py-0.5 text-emerald-700 hover:bg-emerald-50 dark:text-emerald-300"
                  >
                    + {isVi ? "Thêm dòng" : "Add Line"}
                  </button>
                </div>
                {draftLines.map((line, idx) => (
                  <div key={idx} className="grid grid-cols-12 gap-2 items-center">
                    <select
                      value={line.product_id}
                      onChange={(e) => {
                        const prod = products.find((p) => p.id === e.target.value);
                        const next = [...draftLines];
                        next[idx] = {
                          ...next[idx],
                          product_id: e.target.value,
                          unit_cost: prod ? Number(prod.purchasing_cost) : next[idx].unit_cost,
                        };
                        setDraftLines(next);
                      }}
                      className="col-span-6 rounded-lg border px-2 py-1.5 dark:border-zinc-700 dark:bg-zinc-950"
                    >
                      {products.map((p) => (
                        <option key={p.id} value={p.id}>{p.sku} · {p.name}</option>
                      ))}
                    </select>
                    <input
                      type="number"
                      min={1}
                      value={line.ordered_qty}
                      onChange={(e) => {
                        const next = [...draftLines];
                        next[idx] = { ...next[idx], ordered_qty: Number(e.target.value) };
                        setDraftLines(next);
                      }}
                      className="col-span-2 rounded-lg border px-2 py-1.5 text-right dark:border-zinc-700 dark:bg-zinc-950"
                    />
                    <input
                      type="number"
                      min={0}
                      value={line.unit_cost}
                      onChange={(e) => {
                        const next = [...draftLines];
                        next[idx] = { ...next[idx], unit_cost: Number(e.target.value) };
                        setDraftLines(next);
                      }}
                      className="col-span-3 rounded-lg border px-2 py-1.5 text-right dark:border-zinc-700 dark:bg-zinc-950"
                    />
                    <button
                      type="button"
                      disabled={draftLines.length <= 1}
                      onClick={() => setDraftLines(draftLines.filter((_, i) => i !== idx))}
                      className="col-span-1 flex justify-center text-rose-600 disabled:opacity-30"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                ))}
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => {
                    setShowCreatePo(false);
                    setEditingPo(null);
                  }}
                  className="rounded-lg border px-3 py-1.5 dark:border-zinc-700"
                >
                  {isVi ? "Hủy" : "Cancel"}
                </button>
                <button type="submit" className="rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white">
                  {editingPo ? (isVi ? "Cập nhật nháp" : "Save Draft") : (isVi ? "Tạo đơn nháp" : "Create Draft PO")}
                </button>
              </div>
            </form>
          </Card>
        </div>
      )}
    </div>
  );
}
