"use client";

import React, { createContext, useContext, useEffect, useState } from "react";

export type Locale = "vi" | "en";

const DICT: Record<Locale, Record<string, string>> = {
  vi: {
    "app.name": "Stocky",
    "app.tagline": "Dự báo nhu cầu. Tối ưu tồn kho. Quyết định thông minh.",
    "nav.dashboard": "Tổng quan",
    "nav.products": "Sản phẩm",
    "nav.inventory": "Tồn kho",
    "nav.forecasting": "Dự báo nhu cầu",
    "nav.anomalies": "Bất thường",
    "nav.purchasing": "Tối ưu mua hàng",
    "nav.scenarios": "Kịch bản What-If",
    "nav.simulator": "Mô phỏng Digital Twin",
    "nav.copilot": "Stocky AI Copilot",
    "nav.purchaseOrders": "Đơn đặt hàng (PO)",
    "nav.reports": "Báo cáo & Phân tích",
    "nav.data": "Quản lý dữ liệu",
    "nav.models": "Giám sát mô hình",
    "nav.settings": "Cài đặt",
    "nav.onboarding": "Thiết lập ban đầu",
    "common.loading": "Đang tải dữ liệu...",
    "common.error": "Đã xảy ra lỗi",
    "common.retry": "Thử lại",
    "common.empty": "Chưa có dữ liệu",
    "common.save": "Lưu",
    "common.cancel": "Hủy",
    "common.confirm": "Xác nhận",
    "common.logout": "Đăng xuất",
    "common.refresh": "Làm mới",
    "common.exportCsv": "Xuất CSV",
    "common.syntheticNotice": "Dữ liệu vận hành tổng hợp (Demo)",
    "auth.title": "Đăng nhập Stocky",
    "auth.subtitle": "Hệ thống Trí tuệ Tồn kho & Quyết định Mua hàng",
    "auth.email": "Email",
    "auth.password": "Mật khẩu",
    "auth.signIn": "Đăng nhập",
    "auth.demoAdmin": "Truy cập nhanh Demo (Quản trị viên)",
    "auth.demoManager": "Demo (Quản lý cửa hàng)",
  },
  en: {
    "app.name": "Stocky",
    "app.tagline": "Predict demand. Optimize inventory. Make smarter decisions.",
    "nav.dashboard": "Executive Dashboard",
    "nav.products": "Products",
    "nav.inventory": "Inventory",
    "nav.forecasting": "Demand Forecasting",
    "nav.anomalies": "Anomaly Center",
    "nav.purchasing": "Purchasing Intelligence",
    "nav.scenarios": "Scenario Planner",
    "nav.simulator": "Inventory Simulator",
    "nav.copilot": "Stocky AI Copilot",
    "nav.purchaseOrders": "Purchase Orders",
    "nav.reports": "Analytics & Reports",
    "nav.data": "Data Management",
    "nav.models": "Model Monitoring",
    "nav.settings": "Settings",
    "nav.onboarding": "Onboarding",
    "common.loading": "Loading data...",
    "common.error": "An error occurred",
    "common.retry": "Retry",
    "common.empty": "No data available",
    "common.save": "Save",
    "common.cancel": "Cancel",
    "common.confirm": "Confirm",
    "common.logout": "Sign out",
    "common.refresh": "Refresh",
    "common.exportCsv": "Export CSV",
    "common.syntheticNotice": "Synthetic Operational Data (Demo)",
    "auth.title": "Sign in to Stocky",
    "auth.subtitle": "AI-Powered Inventory Intelligence & Decision System",
    "auth.email": "Email",
    "auth.password": "Password",
    "auth.signIn": "Sign in",
    "auth.demoAdmin": "Quick Demo Access (Org Admin)",
    "auth.demoManager": "Demo (Store Manager)",
  },
};

interface I18nContextValue {
  locale: Locale;
  setLocale: (loc: Locale) => void;
  currency: string;
  setCurrency: (cur: string) => void;
  timezone: string;
  t: (key: string) => string;
  formatMoney: (value: number | string | null | undefined) => string;
  formatNumber: (value: number | string | null | undefined, digits?: number) => string;
  formatDateTime: (iso: string | null | undefined) => string;
}

const I18nContext = createContext<I18nContextValue | null>(null);

export function I18nProvider({ children }: { children: React.ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>("vi");
  const [currency, setCurrency] = useState<string>("VND");
  const timezone = "Asia/Ho_Chi_Minh";

  useEffect(() => {
    const saved = typeof window !== "undefined" ? localStorage.getItem("stocky_locale") : null;
    if (saved === "vi" || saved === "en") setLocaleState(saved);
  }, []);

  const setLocale = (loc: Locale) => {
    setLocaleState(loc);
    if (typeof window !== "undefined") localStorage.setItem("stocky_locale", loc);
  };

  const t = (key: string) => DICT[locale][key] ?? DICT.en[key] ?? key;

  const formatMoney = (value: number | string | null | undefined) => {
    const num = Number(value ?? 0);
    if (Number.isNaN(num)) return "0";
    return new Intl.NumberFormat(locale === "vi" ? "vi-VN" : "en-US", {
      style: "currency",
      currency,
      maximumFractionDigits: currency === "VND" ? 0 : 2,
    }).format(num);
  };

  const formatNumber = (value: number | string | null | undefined, digits = 1) => {
    const num = Number(value ?? 0);
    if (Number.isNaN(num)) return "0";
    return new Intl.NumberFormat(locale === "vi" ? "vi-VN" : "en-US", {
      maximumFractionDigits: digits,
    }).format(num);
  };

  const formatDateTime = (iso: string | null | undefined) => {
    if (!iso) return "—";
    try {
      return new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-US", {
        timeZone: timezone,
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
      }).format(new Date(iso));
    } catch {
      return iso;
    }
  };

  return (
    <I18nContext.Provider
      value={{ locale, setLocale, currency, setCurrency, timezone, t, formatMoney, formatNumber, formatDateTime }}
    >
      {children}
    </I18nContext.Provider>
  );
}

export function useI18n() {
  const ctx = useContext(I18nContext);
  if (!ctx) throw new Error("useI18n must be used inside I18nProvider");
  return ctx;
}
