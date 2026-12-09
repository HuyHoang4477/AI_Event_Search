import fs from "node:fs";
import { expect, test } from "@playwright/test";

/**
 * E2E Smoke & Core Flows cho AI Event Search Platform.
 *
 * Chạy trên stack Docker Compose (AUTH_REQUIRED=false trong CI) để kiểm chứng
 * toàn bộ luồng người dùng: Dashboard + ML Shadow -> Xuất PDF -> Lịch sử Báo cáo
 * -> Nhật ký kiểm toán + Xuất CSV -> Nạp dữ liệu -> Điều tra AI.
 */

test.describe("AES Core User Flows (E2E)", () => {
  test("1. Điều hướng các trang chính không có lỗi runtime", async ({ page }) => {
    const pageErrors = [];
    page.on("pageerror", (err) => pageErrors.push(err.message));

    const routes = [
      { path: "/dashboard", text: /ML Shadow/i },
      { path: "/ingest", text: /Nạp dữ liệu/i },
      { path: "/collectors", text: /Collector/i },
      { path: "/search", text: /Điều tra|Hỏi/i },
      { path: "/reports", text: /Báo cáo SOC/i },
      { path: "/audit", text: /Nhật ký kiểm toán/i },
    ];

    for (const r of routes) {
      await page.goto(r.path, { waitUntil: "domcontentloaded" });
      await expect(page.locator("body")).toContainText(r.text, { timeout: 15_000 });
    }
    expect(pageErrors, `Uncaught page errors: ${pageErrors.join("; ")}`).toEqual([]);
  });

  test("2. Dashboard hiển thị ML Shadow và tải được Báo cáo Tổng quan PDF thật", async ({ page }) => {
    await page.goto("/dashboard", { waitUntil: "networkidle" });
    await expect(page.getByText(/ML Shadow · thử nghiệm/i)).toBeVisible();

    const [download] = await Promise.all([
      page.waitForEvent("download", { timeout: 30_000 }),
      page.getByRole("button", { name: /Xuất PDF/i }).click(),
    ]);

    expect(download.suggestedFilename()).toMatch(/\.pdf$/i);
    const filePath = await download.path();
    expect(filePath).toBeTruthy();
    const buf = fs.readFileSync(filePath);
    expect(buf.subarray(0, 7).toString("ascii")).toBe("%PDF-1.");
    expect(buf.length).toBeGreaterThan(1500);
  });

  test("3. Trang Báo cáo (/reports) liệt kê snapshot vừa xuất và tải lại được MD/JSON", async ({ page }) => {
    await page.goto("/reports", { waitUntil: "networkidle" });
    await expect(page.getByRole("heading", { name: /Báo cáo SOC/i })).toBeVisible();

    const firstRow = page.locator("tbody tr").first();
    await expect(firstRow).toBeVisible({ timeout: 15_000 });
    await expect(firstRow).toContainText(/Tổng quan SOC|Điều tra/i);

    const [mdDownload] = await Promise.all([
      page.waitForEvent("download", { timeout: 20_000 }),
      firstRow.getByRole("button", { name: /^md$/i }).click(),
    ]);
    expect(mdDownload.suggestedFilename()).toMatch(/\.md$/i);

    const [jsonDownload] = await Promise.all([
      page.waitForEvent("download", { timeout: 20_000 }),
      firstRow.getByRole("button", { name: /^json$/i }).click(),
    ]);
    expect(jsonDownload.suggestedFilename()).toMatch(/\.json$/i);
    const jsonPath = await jsonDownload.path();
    const parsed = JSON.parse(fs.readFileSync(jsonPath, "utf-8"));
    expect(parsed.integrity?.content_sha256).toMatch(/^[a-f0-9]{64}$/);
  });

  test("4. Nhật ký kiểm toán (/audit) ghi vết xuất báo cáo và tải được CSV an toàn", async ({ page }) => {
    await page.goto("/audit", { waitUntil: "networkidle" });
    await expect(page.getByRole("heading", { name: /Nhật ký kiểm toán/i })).toBeVisible();
    await expect(page.locator("tbody")).toContainText(/Xuất báo cáo|Tải báo cáo/i);

    const [csvDownload] = await Promise.all([
      page.waitForEvent("download", { timeout: 20_000 }),
      page.getByRole("button", { name: /Xuất CSV/i }).click(),
    ]);
    expect(csvDownload.suggestedFilename()).toMatch(/\.csv$/i);
    const csvPath = await csvDownload.path();
    const raw = fs.readFileSync(csvPath, "utf-8");
    // UTF-8 BOM + cột chuẩn của audit_log
    expect(raw.charCodeAt(0)).toBe(0xfeff);
    expect(raw).toContain("sql_executed");
  });

  test("5. Trang Điều tra (/search) sẵn sàng nhập câu hỏi tiếng Việt", async ({ page }) => {
    await page.goto("/search", { waitUntil: "domcontentloaded" });
    const input = page.locator("textarea, input[type='text']").first();
    await expect(input).toBeVisible({ timeout: 15_000 });
  });
});
