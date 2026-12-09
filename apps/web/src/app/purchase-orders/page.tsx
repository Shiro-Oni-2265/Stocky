"use client";

import React, { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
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
  store_code: string | null;
  supplier_name: string | null;
  total_amount: number;
  expected_delivery_date: string | null;
  items: POItem[];
}

export default function PurchaseOrdersPage() {
  const { locale, formatMoney } = useI18n();
  const isVi = locale === "vi";
  const qc = useQueryClient();
  const [receivingPo, setReceivingPo] = useState<PORow | null>(null);
  const [qtys, setQtys] = useState<Record<string, number>>({});
  const [msg, setMsg] = useState<string | null>(null);

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["purchase-orders"],
    queryFn: () => apiFetch<PORow[]>("/purchase-orders"),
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
    const init: Record<string, number> = {};
    po.items.forEach((it) => {
      init[it.product_id] = Math.max(0, it.ordered_qty - it.received_qty);
    });
    setQtys(init);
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

  if (isLoading) return <LoadingState />;
  if (error || !data) return <ErrorState message={error instanceof Error ? error.message : "Error"} onRetry={() => refetch()} />;

  return (
    <div className="space-y-5">
      <h1 className="text-xl font-bold">{isVi ? "Quản lý Đơn đặt hàng (PO)" : "Purchase Orders"}</h1>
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
                  <button type="button" onClick={() => transition(po.id, "approved")} className="rounded-md bg-emerald-600 px-2.5 py-1 font-semibold text-white">
                    {isVi ? "Phê duyệt" : "Approve"}
                  </button>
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
          <Card className="w-full max-w-lg">
            <h2 className="text-base font-bold">{isVi ? "Nhận hàng" : "Receive"} — {receivingPo.po_number}</h2>
            <form onSubmit={submitReceive} className="mt-4 space-y-3 text-xs">
              {receivingPo.items.map((it) => (
                <div key={it.id} className="flex items-center justify-between gap-2">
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
                    className="w-24 rounded-lg border px-2 py-1 text-right dark:border-zinc-700 dark:bg-zinc-950"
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
    </div>
  );
}
