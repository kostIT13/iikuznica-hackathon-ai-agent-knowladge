import { expect, test } from "@playwright/test";
import { syntheticContractReview, syntheticPolicyCitation } from "../fixtures/contract-review";

test("reviews a synthetic contract, exposes both evidence sources, and exports a transient report", async ({ page }) => {
  let requestCount = 0;
  await page.route("**/api/v1/demo/session", (route) => route.fulfill({ json: { profile: "employee" } }));
  await page.route("**/api/v1/contract-review/analyze", async (route) => {
    requestCount += 1;
    expect(route.request().headers()["x-review-as-of"]).toBe("2026-11-27");
    expect(route.request().headers()["content-type"]).toBe("application/pdf");
    expect(route.request().postDataBuffer()?.toString()).toContain("SYNTHETIC CONTRACT");
    await route.fulfill({ json: syntheticContractReview });
  });
  await page.route("**/api/v1/citations/b1a43052-ad94-47f4-b9cd-05e2c9f4bd11", (route) =>
    route.fulfill({ json: syntheticPolicyCitation }));

  await page.goto("/");
  await page.getByLabel("Код доступа").fill("synthetic-employee");
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  await page.getByRole("button", { name: "Проверка договора", exact: true }).click();
  await page.getByLabel("Проверить на дату").fill("2026-11-27");
  await page.getByLabel("Проект договора (DOCX или PDF, до 25 МБ)").setInputFiles({
    name: "synthetic-contract.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("%PDF-1.7 SYNTHETIC CONTRACT"),
  });
  await page.getByRole("button", { name: "Проверить договор" }).click();

  await expect(page.getByRole("heading", { name: "Результат проверки" })).toBeVisible();
  await expect(page.getByText("Числовое расхождение", { exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "В проекте договора", exact: true }).first()).toBeVisible();
  await expect(page.getByRole("heading", { name: "В опубликованном регламенте", exact: true }).first()).toBeVisible();
  await expect(page.getByText(/не доказывает нарушение/)).toBeVisible();
  await page.getByRole("button", { name: "Показать источник" }).first().click();
  await expect(page.getByRole("link", { name: "Открыть источник" })).toHaveAttribute(
    "href", syntheticPolicyCitation.source_url,
  );

  const downloadEvent = page.waitForEvent("download");
  await page.getByRole("button", { name: "Скачать JSON" }).click();
  const download = await downloadEvent;
  expect(download.suggestedFilename()).toBe("contract-review-2026-11-27.json");

  await page.reload();
  await expect(page.getByRole("heading", { name: "Вход на демо-стенд" })).toBeVisible();
  expect(requestCount).toBe(1);
});
