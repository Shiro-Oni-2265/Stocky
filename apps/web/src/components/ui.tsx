"use client";

import React from "react";
import { AlertCircle, Inbox, Loader2 } from "lucide-react";
import { useI18n } from "@/lib/i18n";

export function Card({
  children,
  className = "",
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={`rounded-xl border border-slate-200 bg-white p-4 shadow-sm dark:border-zinc-800 dark:bg-zinc-900 ${className}`}
    >
      {children}
    </div>
  );
}

export function KpiCard({
  label,
  value,
  sublabel,
  tone = "neutral",
}: {
  label: string;
  value: string;
  sublabel?: string;
  tone?: "neutral" | "emerald" | "amber" | "rose";
}) {
  const accent =
    tone === "emerald"
      ? "text-emerald-600 dark:text-emerald-400"
      : tone === "amber"
      ? "text-amber-600 dark:text-amber-400"
      : tone === "rose"
      ? "text-rose-600 dark:text-rose-400"
      : "text-slate-900 dark:text-zinc-50";

  return (
    <Card>
      <div className="text-xs font-medium text-slate-500 dark:text-zinc-400">{label}</div>
      <div className={`mt-1.5 text-2xl font-bold tracking-tight ${accent}`}>{value}</div>
      {sublabel && <div className="mt-1 text-xs text-slate-500 dark:text-zinc-400">{sublabel}</div>}
    </Card>
  );
}

export function StatusBadge({
  label,
  variant = "slate",
}: {
  label: string;
  variant?: "emerald" | "amber" | "rose" | "slate" | "blue";
}) {
  const styles: Record<string, string> = {
    emerald: "bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/60 dark:text-emerald-300 dark:border-emerald-800",
    amber: "bg-amber-50 text-amber-700 border-amber-200 dark:bg-amber-950/60 dark:text-amber-300 dark:border-amber-800",
    rose: "bg-rose-50 text-rose-700 border-rose-200 dark:bg-rose-950/60 dark:text-rose-300 dark:border-rose-800",
    blue: "bg-sky-50 text-sky-700 border-sky-200 dark:bg-sky-950/60 dark:text-sky-300 dark:border-sky-800",
    slate: "bg-slate-100 text-slate-700 border-slate-200 dark:bg-zinc-800 dark:text-zinc-300 dark:border-zinc-700",
  };
  return (
    <span className={`inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-medium ${styles[variant]}`}>
      {label}
    </span>
  );
}

export function LoadingState({ message }: { message?: string }) {
  const { t } = useI18n();
  return (
    <Card className="flex items-center justify-center gap-2 py-12 text-sm text-slate-500 dark:text-zinc-400">
      <Loader2 className="h-4 w-4 animate-spin text-emerald-600" />
      <span>{message ?? t("common.loading")}</span>
    </Card>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  const { t } = useI18n();
  return (
    <Card className="flex flex-col items-center justify-center gap-3 border-rose-200 py-8 text-center dark:border-rose-900">
      <AlertCircle className="h-6 w-6 text-rose-600" />
      <div className="text-sm font-medium text-rose-700 dark:text-rose-300">{message}</div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-700 dark:bg-zinc-100 dark:text-zinc-900"
        >
          {t("common.retry")}
        </button>
      )}
    </Card>
  );
}

export function EmptyState({ message, action }: { message?: string; action?: React.ReactNode }) {
  const { t } = useI18n();
  return (
    <Card className="flex flex-col items-center justify-center gap-3 py-12 text-center">
      <Inbox className="h-7 w-7 text-slate-400" />
      <div className="text-sm text-slate-500 dark:text-zinc-400">{message ?? t("common.empty")}</div>
      {action}
    </Card>
  );
}

export function ConfirmDialog({
  open,
  title,
  description,
  onConfirm,
  onCancel,
  busy = false,
}: {
  open: boolean;
  title: string;
  description: string;
  onConfirm: () => void;
  onCancel: () => void;
  busy?: boolean;
}) {
  const { t } = useI18n();
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" role="dialog" aria-modal="true">
      <div className="w-full max-w-md rounded-xl border border-slate-200 bg-white p-5 shadow-xl dark:border-zinc-800 dark:bg-zinc-900">
        <h3 className="text-base font-semibold text-slate-900 dark:text-zinc-50">{title}</h3>
        <p className="mt-2 text-sm text-slate-600 dark:text-zinc-300">{description}</p>
        <div className="mt-5 flex justify-end gap-2">
          <button
            type="button"
            onClick={onCancel}
            disabled={busy}
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-100 dark:border-zinc-700 dark:text-zinc-200 dark:hover:bg-zinc-800"
          >
            {t("common.cancel")}
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={busy}
            className="rounded-lg bg-emerald-600 px-3 py-1.5 text-sm font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
          >
            {t("common.confirm")}
          </button>
        </div>
      </div>
    </div>
  );
}
