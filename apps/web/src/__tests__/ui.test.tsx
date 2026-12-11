import "@testing-library/jest-dom/vitest";
import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/lib/i18n";
import { ConfirmDialog, ErrorState, KpiCard, StatusBadge } from "@/components/ui";

describe("UI primitives", () => {
  it("renders KpiCard and StatusBadge accurately", () => {
    render(
      <I18nProvider>
        <KpiCard label="Inventory Value" value="120,000,000 ₫" sublabel="72 SKUs" tone="emerald" />
        <StatusBadge label="FEFO" variant="amber" />
      </I18nProvider>
    );
    expect(screen.getByText("Inventory Value")).toBeInTheDocument();
    expect(screen.getByText("120,000,000 ₫")).toBeInTheDocument();
    expect(screen.getByText("FEFO")).toBeInTheDocument();
  });

  it("invokes ErrorState retry and ConfirmDialog callbacks", () => {
    const onRetry = vi.fn();
    const onConfirm = vi.fn();
    const onCancel = vi.fn();
    render(
      <I18nProvider>
        <ErrorState message="Backend offline" onRetry={onRetry} />
        <ConfirmDialog
          open={true}
          title="Approve PO"
          description="Confirm creation?"
          onConfirm={onConfirm}
          onCancel={onCancel}
        />
      </I18nProvider>
    );
    fireEvent.click(screen.getByText("Thử lại"));
    expect(onRetry).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByText("Xác nhận"));
    expect(onConfirm).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByText("Hủy"));
    expect(onCancel).toHaveBeenCalledTimes(1);
  });
});
