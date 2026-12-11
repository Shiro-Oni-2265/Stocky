import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(new URL("../../apps/web/package.json", import.meta.url));
const { chromium } = require("playwright");

const BASE_URL = process.env.E2E_BASE_URL || "http://localhost:3000";
const SHOT_DIR = path.resolve("docs/screenshots");
fs.mkdirSync(SHOT_DIR, { recursive: true });

async function main() {
  const browser = await chromium.launch({ headless: true, channel: "chrome" });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();

  const consoleErrors = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });

  // 1. Sign in via Quick Demo Access (Org Admin)
  await page.goto(`${BASE_URL}/login`, { waitUntil: "networkidle" });
  await page.screenshot({ path: path.join(SHOT_DIR, "01_login.png") });
  await page.getByRole("button", { name: /Demo.*Admin|Quản trị viên/i }).click();
  await page.waitForURL(`${BASE_URL}/`, { timeout: 15000 });
  await page.waitForSelector("text=SKU-", { timeout: 15000 });
  await page.screenshot({ path: path.join(SHOT_DIR, "02_dashboard.png") });

  // 2. Inventory Intelligence
  await page.goto(`${BASE_URL}/inventory`, { waitUntil: "networkidle" });
  await page.waitForSelector("table", { timeout: 15000 });
  await page.screenshot({ path: path.join(SHOT_DIR, "03_inventory.png") });

  // 3. Demand Forecasting
  await page.goto(`${BASE_URL}/forecasting`, { waitUntil: "networkidle" });
  await page.waitForSelector("text=LightGBM", { timeout: 15000 });
  await page.screenshot({ path: path.join(SHOT_DIR, "04_forecasting.png") });

  // 4. Anomaly Center
  await page.goto(`${BASE_URL}/anomalies`, { waitUntil: "networkidle" });
  await page.waitForTimeout(800);
  await page.screenshot({ path: path.join(SHOT_DIR, "05_anomalies.png") });

  // 5. Purchasing Optimization -> Create Draft PO
  await page.goto(`${BASE_URL}/purchasing`, { waitUntil: "networkidle" });
  await page.getByRole("button", { name: /OR-Tools|Chạy tối ưu/i }).click();
  await page.waitForSelector("text=PASS", { timeout: 15000 });
  await page.screenshot({ path: path.join(SHOT_DIR, "06_purchasing_optimization.png") });

  await page.getByRole("button", { name: /Create Draft|Tạo Đơn đặt hàng nháp/i }).click();
  await page.getByRole("button", { name: /Confirm|Xác nhận/i }).click();
  await page.waitForURL(`${BASE_URL}/purchase-orders`, { timeout: 15000 });

  // 6. Approve, Mark Ordered, and Receive Delivery on Purchase Orders page
  await page.waitForSelector("text=PO-", { timeout: 15000 });
  await page.getByRole("button", { name: /^Approve$|^Phê duyệt$/i }).first().click();
  await page.waitForTimeout(800);
  await page.getByRole("button", { name: /Mark Ordered|Đánh dấu đã đặt/i }).first().click();
  await page.waitForTimeout(800);
  await page.getByRole("button", { name: /Receive Delivery|Nhận hàng vào kho/i }).first().click();
  await page.getByRole("button", { name: /Confirm Receipt|Xác nhận nhập kho/i }).click();
  await page.waitForSelector("span:text-is('received')", { timeout: 15000 });
  await page.screenshot({ path: path.join(SHOT_DIR, "07_purchase_orders.png") });

  // 7. Digital Twin Simulator
  await page.goto(`${BASE_URL}/simulator`, { waitUntil: "networkidle" });
  await page.getByRole("button", { name: /5-Policy|5 chính sách/i }).click();
  await page.waitForSelector("text=stocky_ml_opt", { timeout: 25000 });
  await page.screenshot({ path: path.join(SHOT_DIR, "08_simulator.png") });

  // 8. Stocky AI Copilot
  await page.goto(`${BASE_URL}/copilot`, { waitUntil: "networkidle" });
  const quickBtn = page.locator("button").filter({ hasText: /nguy cơ hết hàng|run out next week/i }).first();
  await quickBtn.click();
  await page.waitForSelector("text=get_stockout_risks", { timeout: 15000 });
  await page.screenshot({ path: path.join(SHOT_DIR, "09_copilot.png") });

  await browser.close();
  console.log("E2E_PASS screenshots saved to", SHOT_DIR, "consoleErrors:", consoleErrors.length);
  if (consoleErrors.length > 0) {
    console.warn("Console errors observed:", consoleErrors);
  }
}

main().catch((err) => {
  console.error("E2E_FAILED:", err);
  process.exit(1);
});
