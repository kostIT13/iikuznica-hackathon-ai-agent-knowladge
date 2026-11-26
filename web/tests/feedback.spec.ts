import { expect, test } from "@playwright/test";

test("updates a vote and keeps the journal scoped to the current session", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Код доступа").fill("e2e-employee");
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  const question = "Какая редакция Р-33 действует?";
  await page.getByLabel("Дата проверки").fill("2026-11-15");
  await page.getByLabel("Вопрос", { exact: true }).fill(question);
  await page.getByRole("button", { name: "Отправить", exact: true }).click();
  await page.getByText("Журнал вопросов", { exact: true }).click();
  const journal = page.locator(".feedback-journal");
  const totals = journal.locator("dl");
  const useful = totals.getByText("Полезные", { exact: true }).locator("..").locator("dd");
  const notUseful = totals.getByText("Неполезные", { exact: true }).locator("..").locator("dd");
  const up = page.getByRole("button", { name: "Полезный ответ", exact: true });
  const down = page.getByRole("button", { name: "Неполезный ответ", exact: true });

  await expect(journal.getByRole("listitem").filter({ hasText: question })).toContainText("Конфликт источников");
  await up.click();
  await expect(up).toHaveAttribute("aria-pressed", "true");
  await expect(useful).toHaveText("1");
  await down.click();
  await expect(down).toHaveAttribute("aria-pressed", "true");
  await expect(useful).toHaveText("0");
  await expect(notUseful).toHaveText("1");

  await page.getByRole("button", { name: "Выйти", exact: true }).click();
  await page.getByLabel("Код доступа").fill("e2e-specialist");
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  await page.getByText("Журнал вопросов", { exact: true }).click();
  await expect(notUseful).toHaveText("0");
  await expect(journal.getByText(question, { exact: true })).toHaveCount(0);
});
