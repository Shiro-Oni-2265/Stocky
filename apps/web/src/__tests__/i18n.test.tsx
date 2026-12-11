import "@testing-library/jest-dom/vitest";
import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { I18nProvider, useI18n } from "@/lib/i18n";

function Probe() {
  const { locale, setLocale, currency, setCurrency, t, formatMoney, formatNumber } = useI18n();
  return (
    <div>
      <span data-testid="locale">{locale}</span>
      <span data-testid="currency">{currency}</span>
      <span data-testid="nav">{t("nav.dashboard")}</span>
      <span data-testid="money">{formatMoney(5000000)}</span>
      <span data-testid="num">{formatNumber(1234.56, 1)}</span>
      <button type="button" onClick={() => setLocale("en")}>to-en</button>
      <button type="button" onClick={() => setCurrency("USD")}>to-usd</button>
    </div>
  );
}

describe("I18nProvider", () => {
  it("defaults to Vietnamese and VND and switches cleanly", () => {
    localStorage.clear();
    render(
      <I18nProvider>
        <Probe />
      </I18nProvider>
    );
    expect(screen.getByTestId("locale")).toHaveTextContent("vi");
    expect(screen.getByTestId("currency")).toHaveTextContent("VND");
    expect(screen.getByTestId("nav")).toHaveTextContent("Tổng quan");

    fireEvent.click(screen.getByText("to-en"));
    fireEvent.click(screen.getByText("to-usd"));
    expect(screen.getByTestId("locale")).toHaveTextContent("en");
    expect(screen.getByTestId("currency")).toHaveTextContent("USD");
    expect(screen.getByTestId("nav")).toHaveTextContent("Executive Dashboard");
    expect(screen.getByTestId("money").textContent).toContain("$");
    expect(screen.getByTestId("num").textContent).toBe("1,234.6");
  });
});
