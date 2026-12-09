"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { StockyLogo } from "@/components/StockyLogo";
import { useAuth, UserProfile } from "@/components/Providers";
import { apiFetch } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

interface AuthResponse {
  access_token: string;
  user: UserProfile;
}

export default function LoginPage() {
  const router = useRouter();
  const { setSession } = useAuth();
  const { t, locale, setLocale } = useI18n();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [orgName, setOrgName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const isProd = process.env.NEXT_PUBLIC_APP_ENV === "production";

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const res =
        mode === "login"
          ? await apiFetch<AuthResponse>("/auth/login", {
              method: "POST",
              body: JSON.stringify({ email, password }),
            })
          : await apiFetch<AuthResponse>("/auth/register", {
              method: "POST",
              body: JSON.stringify({
                organization_name: orgName,
                full_name: fullName,
                email,
                password,
                preferred_locale: locale,
              }),
            });
      setSession(res.access_token, res.user);
      router.push(mode === "register" ? "/onboarding" : "/");
    } catch (err) {
      setError(err instanceof Error ? err.message : t("common.error"));
    } finally {
      setBusy(false);
    }
  };

  const handleDemo = async (role: "org_admin" | "store_manager") => {
    setError(null);
    setBusy(true);
    try {
      const res = await apiFetch<AuthResponse>("/auth/demo-login", {
        method: "POST",
        body: JSON.stringify({ role }),
      });
      setSession(res.access_token, res.user);
      router.push("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : t("common.error"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 p-4 dark:bg-zinc-950">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-zinc-800 dark:bg-zinc-900">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <StockyLogo className="h-10 w-10" />
            <div>
              <h1 className="text-lg font-bold text-slate-900 dark:text-zinc-50">{t("auth.title")}</h1>
              <p className="text-xs text-slate-500 dark:text-zinc-400">{t("auth.subtitle")}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setLocale(locale === "vi" ? "en" : "vi")}
            className="rounded-md border border-slate-200 px-2 py-1 text-xs font-semibold dark:border-zinc-700"
          >
            {locale.toUpperCase()}
          </button>
        </div>

        <div className="mt-5 flex rounded-lg bg-slate-100 p-1 text-xs font-medium dark:bg-zinc-800">
          <button
            type="button"
            onClick={() => setMode("login")}
            className={`flex-1 rounded-md py-1.5 ${mode === "login" ? "bg-white text-slate-900 shadow-sm dark:bg-zinc-900 dark:text-zinc-50" : "text-slate-500"}`}
          >
            {locale === "vi" ? "Đăng nhập" : "Sign In"}
          </button>
          <button
            type="button"
            onClick={() => setMode("register")}
            className={`flex-1 rounded-md py-1.5 ${mode === "register" ? "bg-white text-slate-900 shadow-sm dark:bg-zinc-900 dark:text-zinc-50" : "text-slate-500"}`}
          >
            {locale === "vi" ? "Tạo tổ chức" : "Register Org"}
          </button>
        </div>

        {error && (
          <div className="mt-4 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700 dark:border-rose-900 dark:bg-rose-950/50 dark:text-rose-300">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="mt-4 space-y-3">
          {mode === "register" && (
            <>
              <div>
                <label className="block text-xs font-medium text-slate-700 dark:text-zinc-300">
                  {locale === "vi" ? "Tên doanh nghiệp" : "Organization Name"}
                </label>
                <input
                  required
                  value={orgName}
                  onChange={(e) => setOrgName(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-950"
                  placeholder="Minh Mart"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700 dark:text-zinc-300">
                  {locale === "vi" ? "Họ và tên" : "Full Name"}
                </label>
                <input
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-950"
                />
              </div>
            </>
          )}
          <div>
            <label className="block text-xs font-medium text-slate-700 dark:text-zinc-300">
              {t("auth.email")}
            </label>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-950"
              placeholder="admin@stocky.demo"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 dark:text-zinc-300">
              {t("auth.password")}
            </label>
            <input
              type="password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-950"
            />
          </div>
          <button
            type="submit"
            disabled={busy}
            className="w-full rounded-lg bg-emerald-600 py-2 text-sm font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
          >
            {busy ? t("common.loading") : t("auth.signIn")}
          </button>
        </form>

        {!isProd && (
          <div className="mt-5 border-t border-slate-200 pt-4 dark:border-zinc-800">
            <div className="mb-2 text-[11px] font-medium uppercase tracking-wider text-slate-400">
              {locale === "vi" ? "Môi trường thử nghiệm nội bộ" : "Local Development Demo"}
            </div>
            <div className="grid grid-cols-1 gap-2">
              <button
                type="button"
                disabled={busy}
                onClick={() => handleDemo("org_admin")}
                className="w-full rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs font-semibold text-emerald-700 hover:bg-emerald-100 dark:border-emerald-900 dark:bg-emerald-950/50 dark:text-emerald-300"
              >
                {t("auth.demoAdmin")}
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => handleDemo("store_manager")}
                className="w-full rounded-lg border border-slate-200 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-zinc-700 dark:text-zinc-300 dark:hover:bg-zinc-800"
              >
                {t("auth.demoManager")}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
