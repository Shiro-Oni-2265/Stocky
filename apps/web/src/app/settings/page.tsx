"use client";

import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Card, LoadingState, StatusBadge } from "@/components/ui";

export default function SettingsPage() {
  const { locale, setLocale, setCurrency } = useI18n();
  const isVi = locale === "vi";
  const [msg, setMsg] = useState<string | null>(null);

  const { data: org, isLoading } = useQuery({
    queryKey: ["org-current"],
    queryFn: () => apiFetch<{ name: string; default_currency: string; default_locale: string; timezone: string }>("/organizations/current"),
  });

  const { data: erp } = useQuery({
    queryKey: ["erp-conn"],
    queryFn: () => apiFetch<{ connection: { use_mock: boolean; last_test_status: string | null } }>("/erp/connection"),
  });

  const testOdooMock = async () => {
    const res = await apiFetch<{ server_version: string }>("/erp/connection/test", {
      method: "POST",
      body: JSON.stringify({ use_mock: true, is_active: true }),
    });
    setMsg(`ERP Test OK: ${res.server_version}`);
  };

  if (isLoading) return <LoadingState />;

  return (
    <div className="space-y-6">
      <h1 className="text-xl font-bold">{isVi ? "Cài đặt hệ thống" : "Workspace Settings"}</h1>
      {msg && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2 text-xs text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/50 dark:text-emerald-300">
          {msg}
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card className="space-y-3 text-xs">
          <h2 className="text-sm font-semibold">{isVi ? "Tổ chức & Ngôn ngữ" : "Organization & Localization"}</h2>
          <div>Organization: <strong>{org?.name}</strong></div>
          <div>Timezone: <strong>{org?.timezone}</strong></div>
          <div className="flex items-center gap-2 pt-2">
            <span>{isVi ? "Ngôn ngữ:" : "Language:"}</span>
            <button type="button" onClick={() => setLocale("vi")} className={`rounded border px-2.5 py-1 ${locale === "vi" ? "bg-emerald-600 text-white" : ""}`}>Tiếng Việt</button>
            <button type="button" onClick={() => setLocale("en")} className={`rounded border px-2.5 py-1 ${locale === "en" ? "bg-emerald-600 text-white" : ""}`}>English</button>
          </div>
          <div className="flex items-center gap-2">
            <span>{isVi ? "Tiền tệ hiển thị:" : "Display Currency:"}</span>
            <button type="button" onClick={() => setCurrency("VND")} className="rounded border px-2.5 py-1 dark:border-zinc-700">VND</button>
            <button type="button" onClick={() => setCurrency("USD")} className="rounded border px-2.5 py-1 dark:border-zinc-700">USD</button>
          </div>
        </Card>

        <Card className="space-y-3 text-xs">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">Odoo ERP Adapter</h2>
            <StatusBadge label={erp?.connection?.use_mock ? "Mock Contract Mode" : "Live XML-RPC"} variant="amber" />
          </div>
          <p className="text-slate-500">
            {isVi
              ? "Tích hợp tùy chọn với Odoo qua XML-RPC (/xmlrpc/2/common & /object). Chế độ Mock phục vụ kiểm thử hợp đồng khi chưa có máy chủ Odoo thực."
              : "Optional Odoo XML-RPC integration. Mock mode validates contract sync without a live Odoo instance."}
          </p>
          <button type="button" onClick={testOdooMock} className="rounded-lg bg-slate-900 px-3 py-1.5 font-semibold text-white dark:bg-zinc-100 dark:text-zinc-900">
            {isVi ? "Kiểm tra kết nối Odoo (Mock)" : "Test Odoo Connection (Mock)"}
          </button>
        </Card>
      </div>
    </div>
  );
}
