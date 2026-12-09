"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Bot,
  Boxes,
  Cpu,
  Database,
  FileText,
  FlaskConical,
  LayoutDashboard,
  LogOut,
  Menu,
  Moon,
  Package,
  PlaySquare,
  Settings,
  ShoppingCart,
  SlidersHorizontal,
  Sun,
  TrendingUp,
  X,
} from "lucide-react";
import { StockyLogo } from "@/components/StockyLogo";
import { useAuth } from "@/components/Providers";
import { useI18n } from "@/lib/i18n";

const NAV_ITEMS = [
  { href: "/", key: "nav.dashboard", icon: LayoutDashboard },
  { href: "/products", key: "nav.products", icon: Package },
  { href: "/inventory", key: "nav.inventory", icon: Boxes },
  { href: "/forecasting", key: "nav.forecasting", icon: TrendingUp },
  { href: "/anomalies", key: "nav.anomalies", icon: AlertTriangle },
  { href: "/purchasing", key: "nav.purchasing", icon: ShoppingCart },
  { href: "/purchase-orders", key: "nav.purchaseOrders", icon: FileText },
  { href: "/scenarios", key: "nav.scenarios", icon: SlidersHorizontal },
  { href: "/simulator", key: "nav.simulator", icon: PlaySquare },
  { href: "/copilot", key: "nav.copilot", icon: Bot },
  { href: "/reports", key: "nav.reports", icon: BarChart3 },
  { href: "/data", key: "nav.data", icon: Database },
  { href: "/models", key: "nav.models", icon: Cpu },
  { href: "/onboarding", key: "nav.onboarding", icon: FlaskConical },
  { href: "/settings", key: "nav.settings", icon: Settings },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, loading, logout } = useAuth();
  const { locale, setLocale, t } = useI18n();
  const [dark, setDark] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    const saved = localStorage.getItem("stocky_theme");
    const isDark = saved === "dark";
    setDark(isDark);
    document.documentElement.classList.toggle("dark", isDark);
  }, []);

  useEffect(() => {
    if (!loading && !user && pathname !== "/login") {
      router.replace("/login");
    }
  }, [loading, user, pathname, router]);

  const toggleTheme = () => {
    const next = !dark;
    setDark(next);
    localStorage.setItem("stocky_theme", next ? "dark" : "light");
    document.documentElement.classList.toggle("dark", next);
  };

  if (pathname === "/login") {
    return <>{children}</>;
  }

  if (loading || !user) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 dark:bg-zinc-950">
        <div className="flex items-center gap-3 text-slate-600 dark:text-zinc-300">
          <Activity className="h-5 w-5 animate-spin text-emerald-600" />
          <span className="text-sm font-medium">{t("common.loading")}</span>
        </div>
      </div>
    );
  }

  const sidebarContent = (
    <div className="flex h-full flex-col justify-between border-r border-slate-200 bg-white px-3 py-4 dark:border-zinc-800 dark:bg-zinc-900">
      <div>
        <Link href="/" className="mb-6 flex items-center gap-2.5 px-2">
          <StockyLogo className="h-8 w-8 shrink-0" />
          <div>
            <div className="text-base font-bold tracking-tight text-slate-900 dark:text-zinc-50">
              Stocky
            </div>
            <div className="text-[11px] font-medium text-emerald-600 dark:text-emerald-400">
              Inventory AI
            </div>
          </div>
        </Link>

        <nav className="space-y-0.5" aria-label="Main navigation">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active =
              item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setMobileOpen(false)}
                className={`flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm font-medium transition-colors ${
                  active
                    ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300"
                    : "text-slate-600 hover:bg-slate-100 hover:text-slate-900 dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-zinc-100"
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span className="truncate">{t(item.key)}</span>
              </Link>
            );
          })}
        </nav>
      </div>

      <div className="border-t border-slate-200 pt-3 dark:border-zinc-800">
        <div className="mb-2 px-2">
          <div className="truncate text-xs font-semibold text-slate-900 dark:text-zinc-100">
            {user.full_name}
          </div>
          <div className="truncate text-[11px] text-slate-500 dark:text-zinc-400">
            {user.email} · {user.role}
          </div>
        </div>
        <button
          type="button"
          onClick={() => {
            logout();
            router.push("/login");
          }}
          className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-rose-50 hover:text-rose-700 dark:text-zinc-400 dark:hover:bg-rose-950/40 dark:hover:text-rose-300"
        >
          <LogOut className="h-3.5 w-3.5" />
          <span>{t("common.logout")}</span>
        </button>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-900 dark:bg-zinc-950 dark:text-zinc-100">
      <aside className="hidden w-60 shrink-0 lg:block">{sidebarContent}</aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="w-64">{sidebarContent}</div>
          <button
            type="button"
            aria-label="Close menu"
            className="flex-1 bg-black/40"
            onClick={() => setMobileOpen(false)}
          />
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-slate-200 bg-white/90 px-4 backdrop-blur dark:border-zinc-800 dark:bg-zinc-900/90 lg:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(!mobileOpen)}
              className="rounded-md p-1.5 text-slate-600 hover:bg-slate-100 dark:text-zinc-300 dark:hover:bg-zinc-800 lg:hidden"
              aria-label="Toggle navigation"
            >
              {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
            </button>
            <span className="text-xs font-medium text-slate-500 dark:text-zinc-400">
              {t("app.tagline")}
            </span>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setLocale(locale === "vi" ? "en" : "vi")}
              className="rounded-md border border-slate-200 px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-100 dark:border-zinc-700 dark:text-zinc-200 dark:hover:bg-zinc-800"
            >
              {locale === "vi" ? "VI" : "EN"}
            </button>
            <button
              type="button"
              onClick={toggleTheme}
              aria-label="Toggle theme"
              className="rounded-md border border-slate-200 p-1.5 text-slate-600 hover:bg-slate-100 dark:border-zinc-700 dark:text-zinc-300 dark:hover:bg-zinc-800"
            >
              {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
          </div>
        </header>

        <main className="flex-1 p-4 lg:p-6">{children}</main>
      </div>
    </div>
  );
}
