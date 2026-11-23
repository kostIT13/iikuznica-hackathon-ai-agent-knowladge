import { expect, test } from "@playwright/test";

test("clarifies the amount and opens the exact source", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Код доступа").fill("e2e-specialist");
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  await page.getByRole("button", { name: "Заполнить пример" }).click();
  await expect(page.getByLabel("Дата проверки")).toHaveValue("2026-11-15");
  await page.getByRole("button", { name: "Отправить", exact: true }).click();

  await expect(page.getByText("На какую сумму заключается договор в рублях?")).toBeVisible();
  await page.getByLabel("Сумма договора, ₽").fill("5 млн");
  await page.getByRole("button", { name: "Отправить", exact: true }).click();

  await expect(page.getByText("Договор подписывает финансовый директор.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Р-12 Пункт 4.2" })).toBeVisible();
  await page.getByRole("button", { name: "П-07 Пункт 2.1" }).click();

  const source = page.getByRole("complementary", { name: "Источник" });
  await expect(source.getByRole("heading", { name: "Приказ П-07. Полномочия по агентским договорам" })).toBeVisible();
  await expect(source.locator("blockquote")).toContainText("подписывает финансовый директор");
  const originalLink = source.getByRole("link", { name: "Открыть оригинал" });
  await expect(originalLink).toHaveAttribute("href", "/api/v1/documents/agency-exception/versions/agency-exception-2026-07/file");
  const popupEvent = page.waitForEvent("popup");
  await originalLink.click();
  const original = await popupEvent;
  await expect(original.locator("body")).toContainText("Это правило применяется вместо базового правила пункта 4.2");
});
