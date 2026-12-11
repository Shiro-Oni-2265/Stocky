"use client";

import React, { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "@/components/Providers";
import { ApiError, apiFetch } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Card, LoadingState, StatusBadge } from "@/components/ui";

interface OrgRead {
  name: string;
  default_currency: string;
  default_locale: string;
  timezone: string;
  holding_cost_rate_annual: number;
  default_service_level: number;
  warehouse_capacity_units: number;
}

interface OrgUser {
  id: string;
  email: string;
  full_name: string;
  role: string;
  is_active: boolean;
  preferred_locale: string;
}

interface LLMConfigRead {
  provider: "none" | "ollama" | "openai";
  base_url: string;
  model: string;
  has_api_key: boolean;
}

interface ERPData {
  connection: {
    base_url: string;
    database_name: string;
    username: string;
    use_mock: boolean;
    is_active: boolean;
    last_test_status: string | null;
  };
  sync_logs: Array<{
    id: string;
    entity_type: string;
    sync_direction: string;
    dry_run: boolean;
    status: string;
    records_processed: number;
    created_at: string;
  }>;
}

export default function SettingsPage() {
  const { user } = useAuth();
  const { locale, setLocale, currency, setCurrency, formatDateTime } = useI18n();
  const isVi = locale === "vi";
  const qc = useQueryClient();
  const [msg, setMsg] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  const { data: org, isLoading } = useQuery({
    queryKey: ["org-current"],
    queryFn: () => apiFetch<OrgRead>("/organizations/current"),
  });

  const { data: llm } = useQuery({
    queryKey: ["org-llm"],
    queryFn: () => apiFetch<LLMConfigRead>("/organizations/llm-config"),
  });

  const { data: erp } = useQuery({
    queryKey: ["erp-conn"],
    queryFn: () => apiFetch<ERPData>("/erp/connection"),
  });

  const canManageUsers = user?.role === "org_admin" || user?.role === "store_manager";
  const { data: users = [], error: usersErr } = useQuery({
    queryKey: ["org-users"],
    queryFn: () => apiFetch<OrgUser[]>("/organizations/users"),
    enabled: Boolean(canManageUsers),
    retry: false,
  });

  const [orgForm, setOrgForm] = useState({
    name: "",
    holding_cost_rate_annual: "0.20",
    default_service_level: "0.95",
    warehouse_capacity_units: "10000",
  });

  const [newUser, setNewUser] = useState({
    email: "",
    full_name: "",
    password: "",
    role: "inventory_staff",
  });

  const [llmForm, setLlmForm] = useState({
    provider: "none" as "none" | "ollama" | "openai",
    base_url: "http://localhost:11434/v1",
    model: "qwen2.5:7b",
    api_key: "",
  });

  const [erpForm, setErpForm] = useState({
    base_url: "",
    database_name: "",
    username: "",
    api_key: "",
    use_mock: true,
    sync_entity: "products" as "products" | "suppliers" | "inventory" | "sales",
    dry_run: true,
  });

  useEffect(() => {
    if (org) {
      setOrgForm({
        name: org.name,
        holding_cost_rate_annual: String(org.holding_cost_rate_annual),
        default_service_level: String(org.default_service_level),
        warehouse_capacity_units: String(org.warehouse_capacity_units),
      });
    }
  }, [org]);

  useEffect(() => {
    if (llm) {
      setLlmForm((prev) => ({
        ...prev,
        provider: llm.provider,
        base_url: llm.base_url,
        model: llm.model,
      }));
    }
  }, [llm]);

  useEffect(() => {
    if (erp?.connection) {
      setErpForm((prev) => ({
        ...prev,
        base_url: erp.connection.base_url || "",
        database_name: erp.connection.database_name || "",
        username: erp.connection.username || "",
        use_mock: erp.connection.use_mock,
      }));
    }
  }, [erp]);

  const saveOrg = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    try {
      await apiFetch("/organizations/current", {
        method: "PATCH",
        body: JSON.stringify({
          name: orgForm.name,
          holding_cost_rate_annual: Number(orgForm.holding_cost_rate_annual),
          default_service_level: Number(orgForm.default_service_level),
          warehouse_capacity_units: Number(orgForm.warehouse_capacity_units),
        }),
      });
      await qc.invalidateQueries({ queryKey: ["org-current"] });
      setMsg({ type: "ok", text: isVi ? "Đã lưu cấu hình tổ chức & tham số kho." : "Organization settings saved." });
    } catch (err) {
      setMsg({ type: "err", text: err instanceof Error ? err.message : "Error" });
    }
  };

  const createUser = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    try {
      await apiFetch("/organizations/users", {
        method: "POST",
        body: JSON.stringify(newUser),
      });
      setNewUser({ email: "", full_name: "", password: "", role: "inventory_staff" });
      await qc.invalidateQueries({ queryKey: ["org-users"] });
      setMsg({ type: "ok", text: isVi ? "Đã tạo tài khoản nhân sự." : "User created." });
    } catch (err) {
      setMsg({ type: "err", text: err instanceof Error ? err.message : "Error" });
    }
  };

  const updateUser = async (id: string, patch: { role?: string; is_active?: boolean }) => {
    setMsg(null);
    try {
      await apiFetch(`/organizations/users/${id}`, {
        method: "PATCH",
        body: JSON.stringify(patch),
      });
      await qc.invalidateQueries({ queryKey: ["org-users"] });
      setMsg({ type: "ok", text: isVi ? "Đã cập nhật quyền nhân sự." : "User updated." });
    } catch (err) {
      setMsg({ type: "err", text: err instanceof Error ? err.message : "Error" });
    }
  };

  const saveLLM = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    try {
      await apiFetch("/organizations/llm-config", {
        method: "PUT",
        body: JSON.stringify({
          provider: llmForm.provider,
          base_url: llmForm.base_url,
          model: llmForm.model,
          api_key: llmForm.api_key || null,
        }),
      });
      await qc.invalidateQueries({ queryKey: ["org-llm"] });
      setMsg({ type: "ok", text: isVi ? "Đã lưu cấu hình LLM Copilot." : "LLM configuration saved." });
    } catch (err) {
      setMsg({ type: "err", text: err instanceof Error ? err.message : "Error" });
    }
  };

  const testLLM = async () => {
    setMsg(null);
    try {
      const res = await apiFetch<{ ok: boolean; message: string }>("/organizations/llm-config/test", {
        method: "POST",
        body: JSON.stringify({
          provider: llmForm.provider,
          base_url: llmForm.base_url,
          model: llmForm.model,
          api_key: llmForm.api_key || null,
        }),
      });
      setMsg({ type: res.ok ? "ok" : "err", text: res.message });
    } catch (err) {
      setMsg({ type: "err", text: err instanceof Error ? err.message : "Error" });
    }
  };

  const testErp = async () => {
    setMsg(null);
    try {
      const res = await apiFetch<{ server_version: string }>("/erp/connection/test", {
        method: "POST",
        body: JSON.stringify({
          base_url: erpForm.base_url,
          database_name: erpForm.database_name,
          username: erpForm.username,
          api_key: erpForm.api_key,
          use_mock: erpForm.use_mock,
          is_active: true,
        }),
      });
      await qc.invalidateQueries({ queryKey: ["erp-conn"] });
      setMsg({ type: "ok", text: `ERP Test OK: ${res.server_version}` });
    } catch (err) {
      setMsg({ type: "err", text: err instanceof Error ? err.message : "Error" });
    }
  };

  const runErpSync = async () => {
    setMsg(null);
    try {
      const res = await apiFetch<{ records_processed: number; is_mock: boolean; dry_run: boolean }>("/erp/sync", {
        method: "POST",
        body: JSON.stringify({
          entity_type: erpForm.sync_entity,
          dry_run: erpForm.dry_run,
        }),
      });
      await qc.invalidateQueries({ queryKey: ["erp-conn"] });
      setMsg({
        type: "ok",
        text: `ERP Sync (${erpForm.sync_entity}): ${res.records_processed} records (${res.is_mock ? "Mock" : "Live"}, dry_run=${res.dry_run})`,
      });
    } catch (err) {
      setMsg({ type: "err", text: err instanceof Error ? err.message : "Error" });
    }
  };

  if (isLoading) return <LoadingState />;

  return (
    <div className="space-y-6">
      <h1 className="text-xl font-bold">{isVi ? "Cài đặt hệ thống & Phân quyền" : "Workspace Settings & RBAC"}</h1>
      {msg && (
        <div
          className={`rounded-lg border px-4 py-2 text-xs ${
            msg.type === "ok"
              ? "border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/50 dark:text-emerald-300"
              : "border-rose-200 bg-rose-50 text-rose-800 dark:border-rose-900 dark:bg-rose-950/50 dark:text-rose-300"
          }`}
        >
          {msg.text}
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card className="space-y-3 text-xs">
          <h2 className="text-sm font-semibold">{isVi ? "Tổ chức, Ràng buộc Kho & Ngôn ngữ" : "Organization, Constraints & Localization"}</h2>
          <form onSubmit={saveOrg} className="space-y-2.5">
            <div>
              <label className="font-medium text-slate-600 dark:text-zinc-300">{isVi ? "Tên doanh nghiệp" : "Organization Name"}</label>
              <input value={orgForm.name} onChange={(e) => setOrgForm({ ...orgForm, name: e.target.value })} className="mt-1 w-full rounded-lg border px-3 py-1.5 dark:border-zinc-700 dark:bg-zinc-950" />
            </div>
            <div className="grid grid-cols-3 gap-2">
              <div>
                <label className="font-medium">{isVi ? "Chi phí lưu kho/năm" : "Holding Rate"}</label>
                <input type="number" step="0.01" min={0} max={1} value={orgForm.holding_cost_rate_annual} onChange={(e) => setOrgForm({ ...orgForm, holding_cost_rate_annual: e.target.value })} className="mt-1 w-full rounded-lg border px-2 py-1.5 dark:border-zinc-700 dark:bg-zinc-950" />
              </div>
              <div>
                <label className="font-medium">{isVi ? "Service Level" : "Service Level"}</label>
                <input type="number" step="0.01" min={0.5} max={0.999} value={orgForm.default_service_level} onChange={(e) => setOrgForm({ ...orgForm, default_service_level: e.target.value })} className="mt-1 w-full rounded-lg border px-2 py-1.5 dark:border-zinc-700 dark:bg-zinc-950" />
              </div>
              <div>
                <label className="font-medium">{isVi ? "Sức chứa kho" : "Warehouse Cap"}</label>
                <input type="number" min={10} value={orgForm.warehouse_capacity_units} onChange={(e) => setOrgForm({ ...orgForm, warehouse_capacity_units: e.target.value })} className="mt-1 w-full rounded-lg border px-2 py-1.5 dark:border-zinc-700 dark:bg-zinc-950" />
              </div>
            </div>
            <button type="submit" className="rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white hover:bg-emerald-700">
              {isVi ? "Lưu thông số tổ chức" : "Save Organization"}
            </button>
          </form>

          <div className="border-t border-slate-100 pt-3 dark:border-zinc-800 space-y-2">
            <div>Timezone: <strong>{org?.timezone}</strong></div>
            <div className="flex items-center gap-2">
              <span>{isVi ? "Ngôn ngữ:" : "Language:"}</span>
              <button type="button" onClick={() => setLocale("vi")} className={`rounded border px-2.5 py-1 ${locale === "vi" ? "bg-emerald-600 text-white" : "dark:border-zinc-700"}`}>Tiếng Việt</button>
              <button type="button" onClick={() => setLocale("en")} className={`rounded border px-2.5 py-1 ${locale === "en" ? "bg-emerald-600 text-white" : "dark:border-zinc-700"}`}>English</button>
            </div>
            <div className="flex items-center gap-2">
              <span>{isVi ? "Tiền tệ hiển thị:" : "Display Currency:"}</span>
              <button type="button" onClick={() => setCurrency("VND")} className={`rounded border px-2.5 py-1 ${currency === "VND" ? "bg-emerald-600 text-white" : "dark:border-zinc-700"}`}>VND</button>
              <button type="button" onClick={() => setCurrency("USD")} className={`rounded border px-2.5 py-1 ${currency === "USD" ? "bg-emerald-600 text-white" : "dark:border-zinc-700"}`}>USD</button>
            </div>
          </div>
        </Card>

        <Card className="space-y-3 text-xs">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">{isVi ? "Cấu hình LLM AI Copilot" : "AI Copilot LLM Provider"}</h2>
            <StatusBadge label={llmForm.provider === "none" ? "Deterministic Offline" : llmForm.provider.toUpperCase()} variant={llmForm.provider === "none" ? "slate" : "emerald"} />
          </div>
          <form onSubmit={saveLLM} className="space-y-2.5">
            <div>
              <label className="font-medium">Provider</label>
              <select value={llmForm.provider} onChange={(e) => setLlmForm({ ...llmForm, provider: e.target.value as typeof llmForm.provider })} className="mt-1 w-full rounded-lg border px-2.5 py-1.5 dark:border-zinc-700 dark:bg-zinc-950">
                <option value="none">none (Deterministic Offline Fallback)</option>
                <option value="ollama">ollama (Local OpenAI-Compatible)</option>
                <option value="openai">openai (Cloud API)</option>
              </select>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="font-medium">Base URL</label>
                <input value={llmForm.base_url} onChange={(e) => setLlmForm({ ...llmForm, base_url: e.target.value })} className="mt-1 w-full rounded-lg border px-2.5 py-1.5 dark:border-zinc-700 dark:bg-zinc-950" />
              </div>
              <div>
                <label className="font-medium">Model</label>
                <input value={llmForm.model} onChange={(e) => setLlmForm({ ...llmForm, model: e.target.value })} className="mt-1 w-full rounded-lg border px-2.5 py-1.5 dark:border-zinc-700 dark:bg-zinc-950" />
              </div>
            </div>
            <div>
              <label className="font-medium">API Key {llm?.has_api_key ? "(saved)" : "(optional for none/ollama)"}</label>
              <input type="password" value={llmForm.api_key} onChange={(e) => setLlmForm({ ...llmForm, api_key: e.target.value })} placeholder="••••••••" className="mt-1 w-full rounded-lg border px-2.5 py-1.5 dark:border-zinc-700 dark:bg-zinc-950" />
            </div>
            <div className="flex gap-2">
              <button type="submit" className="rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white">
                {isVi ? "Lưu cấu hình LLM" : "Save LLM Config"}
              </button>
              <button type="button" onClick={testLLM} className="rounded-lg border border-slate-200 px-3 py-1.5 font-medium dark:border-zinc-700">
                {isVi ? "Kiểm tra kết nối" : "Test Endpoint"}
              </button>
            </div>
          </form>
        </Card>

        <Card className="space-y-3 text-xs">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">{isVi ? "Quản lý Nhân sự & Phân quyền (RBAC)" : "Users & RBAC Management"}</h2>
            <StatusBadge label={user?.role ?? "guest"} variant="blue" />
          </div>
          {!canManageUsers || usersErr instanceof ApiError ? (
            <div className="text-slate-500">
              {isVi ? "Chỉ Quản trị viên / Quản lý cửa hàng mới xem được danh sách nhân sự." : "Requires org_admin or store_manager role."}
            </div>
          ) : (
            <>
              {user?.role === "org_admin" && (
                <form onSubmit={createUser} className="grid grid-cols-2 gap-2 border-b border-slate-100 pb-3 dark:border-zinc-800">
                  <input required type="email" placeholder="Email" value={newUser.email} onChange={(e) => setNewUser({ ...newUser, email: e.target.value })} className="rounded border px-2 py-1 dark:border-zinc-700 dark:bg-zinc-950" />
                  <input required placeholder={isVi ? "Họ tên" : "Full name"} value={newUser.full_name} onChange={(e) => setNewUser({ ...newUser, full_name: e.target.value })} className="rounded border px-2 py-1 dark:border-zinc-700 dark:bg-zinc-950" />
                  <input required type="password" minLength={8} placeholder={isVi ? "Mật khẩu >=8 ký tự" : "Password"} value={newUser.password} onChange={(e) => setNewUser({ ...newUser, password: e.target.value })} className="rounded border px-2 py-1 dark:border-zinc-700 dark:bg-zinc-950" />
                  <div className="flex gap-1">
                    <select value={newUser.role} onChange={(e) => setNewUser({ ...newUser, role: e.target.value })} className="flex-1 rounded border px-1.5 py-1 dark:border-zinc-700 dark:bg-zinc-950">
                      <option value="inventory_staff">inventory_staff</option>
                      <option value="store_manager">store_manager</option>
                      <option value="analyst">analyst</option>
                      <option value="org_admin">org_admin</option>
                    </select>
                    <button type="submit" className="rounded bg-emerald-600 px-2.5 py-1 font-semibold text-white">
                      {isVi ? "Thêm" : "Add"}
                    </button>
                  </div>
                </form>
              )}
              <div className="max-h-56 space-y-2 overflow-y-auto">
                {users.map((u) => (
                  <div key={u.id} className="flex items-center justify-between gap-2 border-b border-slate-100 pb-1.5 dark:border-zinc-800">
                    <div className="min-w-0">
                      <div className="truncate font-semibold">{u.full_name}</div>
                      <div className="truncate text-[11px] text-slate-400">{u.email}</div>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <select
                        disabled={user?.role !== "org_admin"}
                        value={u.role}
                        onChange={(e) => updateUser(u.id, { role: e.target.value })}
                        className="rounded border px-1.5 py-0.5 text-[11px] dark:border-zinc-700 dark:bg-zinc-950"
                      >
                        <option value="org_admin">org_admin</option>
                        <option value="store_manager">store_manager</option>
                        <option value="inventory_staff">inventory_staff</option>
                        <option value="analyst">analyst</option>
                      </select>
                      <button
                        type="button"
                        disabled={user?.role !== "org_admin"}
                        onClick={() => updateUser(u.id, { is_active: !u.is_active })}
                        className={`rounded px-2 py-0.5 text-[11px] font-medium ${u.is_active ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/50 dark:text-emerald-300" : "bg-slate-200 text-slate-600 dark:bg-zinc-800"}`}
                      >
                        {u.is_active ? "Active" : "Disabled"}
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </>
          )}
        </Card>

        <Card className="space-y-3 text-xs">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">Odoo ERP Adapter & Sync</h2>
            <StatusBadge label={erpForm.use_mock ? "Mock Contract Mode" : "Live XML-RPC"} variant="amber" />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <input placeholder="Odoo URL (https://odoo.example.com)" value={erpForm.base_url} onChange={(e) => setErpForm({ ...erpForm, base_url: e.target.value })} className="rounded-lg border px-2.5 py-1.5 dark:border-zinc-700 dark:bg-zinc-950" />
            <input placeholder="Database Name" value={erpForm.database_name} onChange={(e) => setErpForm({ ...erpForm, database_name: e.target.value })} className="rounded-lg border px-2.5 py-1.5 dark:border-zinc-700 dark:bg-zinc-950" />
            <input placeholder="Username" value={erpForm.username} onChange={(e) => setErpForm({ ...erpForm, username: e.target.value })} className="rounded-lg border px-2.5 py-1.5 dark:border-zinc-700 dark:bg-zinc-950" />
            <input type="password" placeholder="API Key / Password" value={erpForm.api_key} onChange={(e) => setErpForm({ ...erpForm, api_key: e.target.value })} className="rounded-lg border px-2.5 py-1.5 dark:border-zinc-700 dark:bg-zinc-950" />
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <label className="flex items-center gap-1.5">
              <input type="checkbox" checked={erpForm.use_mock} onChange={(e) => setErpForm({ ...erpForm, use_mock: e.target.checked })} />
              <span>Mock Mode</span>
            </label>
            <label className="flex items-center gap-1.5">
              <input type="checkbox" checked={erpForm.dry_run} onChange={(e) => setErpForm({ ...erpForm, dry_run: e.target.checked })} />
              <span>Dry Run</span>
            </label>
            <select value={erpForm.sync_entity} onChange={(e) => setErpForm({ ...erpForm, sync_entity: e.target.value as typeof erpForm.sync_entity })} className="rounded border px-2 py-1 dark:border-zinc-700 dark:bg-zinc-950">
              <option value="products">products</option>
              <option value="suppliers">suppliers</option>
              <option value="inventory">inventory</option>
              <option value="sales">sales</option>
            </select>
          </div>
          <div className="flex gap-2">
            <button type="button" onClick={testErp} className="rounded-lg bg-slate-900 px-3 py-1.5 font-semibold text-white dark:bg-zinc-100 dark:text-zinc-900">
              {isVi ? "Kiểm tra kết nối Odoo" : "Test Odoo Connection"}
            </button>
            <button type="button" onClick={runErpSync} className="rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white">
              {isVi ? "Chạy đồng bộ" : "Run Sync"}
            </button>
          </div>
          {erp?.sync_logs && erp.sync_logs.length > 0 && (
            <div className="max-h-36 overflow-y-auto border-t border-slate-100 pt-2 dark:border-zinc-800">
              {erp.sync_logs.slice(0, 6).map((log) => (
                <div key={log.id} className="flex justify-between py-0.5 text-[11px] text-slate-500">
                  <span>{log.entity_type} ({log.sync_direction}{log.dry_run ? ", dry" : ""})</span>
                  <span>{log.records_processed} recs · {formatDateTime(log.created_at)}</span>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
