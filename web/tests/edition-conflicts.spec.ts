import { expect, test } from "@playwright/test";

test("reports overlapping editions and opens the original", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("Пересечения редакций", { exact: true })).toHaveCount(0);
  await page.getByLabel("Код доступа").fill("e2e-employee");
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  await page.getByText("Пересечения редакций", { exact: true }).click();
  const report = page.locator(".edition-conflicts");
  await expect(report.getByRole("heading", { name: /^Регламент Р-33/ })).toBeVisible();
  await expect(report.getByText(/Пересечение · С 1 нояб\. 2026/)).toBeVisible();
  await expect(report.getByRole("heading", { name: /^Регламент Р-12/ })).toHaveCount(0);
  await expect(report.locator("blockquote").first()).toContainText("третий");
  await expect(report.locator("blockquote").last()).toContainText("седьмой");
  const popupPromise = page.waitForEvent("popup");
  await report.getByRole("link", { name: "Открыть оригинал" }).last().click();
  const popup = await popupPromise;
  await expect(popup.locator("body")).toContainText("седьмой");
  await popup.close();
});
