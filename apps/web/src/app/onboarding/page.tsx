"use client";

import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Card, LoadingState, StatusBadge } from "@/components/ui";

interface OrgInfo {
  id: string;
  name: string;
  business_type: string;
  default_currency: string;
  warehouse_capacity_units: number;
  default_service_level: string;
}

export default function OnboardingPage() {
  const { locale } = useI18n();
  const isVi = locale === "vi";
  const { data: org, isLoading, refetch } = useQuery({
    queryKey: ["org-current"],
    queryFn: () => apiFetch<OrgInfo>("/organizations/current"),
  });

  const [storeCode, setStoreCode] = useState("HCM-Q3");
  const [storeName, setStoreName] = useState("Cửa hàng Quận 3");
  const [capacity, setCapacity] = useState("8500");
  const [serviceLevel, setServiceLevel] = useState("0.95");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (isLoading) return <LoadingState />;

  const createStore = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setStatusMsg(null);
    try {
      await apiFetch("/stores", {
        method: "POST",
        body: JSON.stringify({ code: storeCode, name: storeName, capacity_units: Number(capacity) }),
      });
      setStatusMsg(isVi ? "Đã tạo cửa hàng mới thành công." : "Store created successfully.");
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Error");
    } finally {
      setBusy(false);
    }
  };

  const loadDemo = async () => {
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await apiFetch<{ products: number; sales_rows: number }>("/imports/demo-seed?seed=42&history_days=180", {
        method: "POST",
      });
      setStatusMsg(
        isVi
          ? `Đã nạp dữ liệu mẫu: ${res.products} SKU và ${res.sales_rows} dòng bán hàng.`
          : `Seeded demo dataset: ${res.products} SKUs and ${res.sales_rows} sales rows.`
      );
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Error");
    } finally {
      setBusy(false);
    }
  };

  const saveAssumptions = async () => {
    setBusy(true);
    try {
      await apiFetch("/organizations/current", {
        method: "PATCH",
        body: JSON.stringify({
          warehouse_capacity_units: Number(capacity),
          default_service_level: Number(serviceLevel),
        }),
      });
      await refetch();
      setStatusMsg(isVi ? "Đã lưu giả định mua hàng." : "Saved purchasing assumptions.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold">{isVi ? "Thiết lập ban đầu (Onboarding)" : "Workspace Onboarding"}</h1>
        <p className="text-xs text-slate-500">
          {org?.name} · {org?.business_type} · {org?.default_currency}
        </p>
      </div>

      {statusMsg && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2 text-xs font-medium text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/50 dark:text-emerald-300">
          {statusMsg}
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card>
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">{isVi ? "1. Tạo cửa hàng / kho" : "1. Add Store / Warehouse"}</h2>
            <StatusBadge label="Store" variant="slate" />
          </div>
          <form onSubmit={createStore} className="mt-4 space-y-3">
            <input
              value={storeCode}
              onChange={(e) => setStoreCode(e.target.value)}
              placeholder="Store Code"
              className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-950"
            />
            <input
              value={storeName}
              onChange={(e) => setStoreName(e.target.value)}
              placeholder="Store Name"
              className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-950"
            />
            <button
              type="submit"
              disabled={busy}
              className="w-full rounded-lg bg-slate-900 py-2 text-xs font-semibold text-white hover:bg-slate-800 dark:bg-zinc-100 dark:text-zinc-900"
            >
              {isVi ? "Thêm cửa hàng" : "Create Store"}
            </button>
          </form>
        </Card>

        <Card>
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">{isVi ? "2. Nạp dữ liệu Demo" : "2. Load Demo Dataset"}</h2>
            <StatusBadge label="Seed=42" variant="emerald" />
          </div>
          <p className="mt-2 text-xs text-slate-500">
            {isVi
              ? "Khởi tạo 36 SKU bán lẻ, 2 cửa hàng, 180 ngày lịch sử bán hàng và tồn kho FEFO tổng hợp."
              : "Generates 36 retail SKUs, 2 stores, 180 days of historical sales, and synthetic FEFO inventory."}
          </p>
          <button
            type="button"
            disabled={busy}
            onClick={loadDemo}
            className="mt-6 w-full rounded-lg bg-emerald-600 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
          >
            {isVi ? "Nạp dữ liệu Demo ngay" : "Seed Deterministic Demo Data"}
          </button>
        </Card>

        <Card>
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">{isVi ? "3. Giả định mua hàng" : "3. Purchasing Assumptions"}</h2>
            <StatusBadge label="OR-Tools" variant="blue" />
          </div>
          <div className="mt-4 space-y-3">
            <div>
              <label className="text-xs text-slate-500">{isVi ? "Sức chứa kho (đơn vị)" : "Warehouse Capacity (units)"}</label>
              <input
                type="number"
                value={capacity}
                onChange={(e) => setCapacity(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-200 px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-950"
              />
            </div>
            <div>
              <label className="text-xs text-slate-500">{isVi ? "Mục tiêu mức phục vụ (Service Level)" : "Target Service Level"}</label>
              <input
                type="number"
                step="0.01"
                value={serviceLevel}
                onChange={(e) => setServiceLevel(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-200 px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-950"
              />
            </div>
            <button
              type="button"
              disabled={busy}
              onClick={saveAssumptions}
              className="w-full rounded-lg bg-emerald-600 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
            >
              {isVi ? "Lưu cấu hình" : "Save Assumptions"}
            </button>
          </div>
        </Card>
      </div>
    </div>
  );
}
