import { expect, test } from "@playwright/test";

test("lists the stage owner and shows conflicting editions without choosing one", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Код доступа").fill("e2e-employee");
  await page.getByRole("button", { name: "Войти", exact: true }).click();

  const question = page.getByLabel("Вопрос", { exact: true });
  const send = page.getByRole("button", { name: "Отправить", exact: true });
  await page.getByLabel("Дата проверки").fill("2026-11-15");
  await question.fill("Кто ответственный за этап проверки по Р-18?");
  await send.click();
  await page.getByRole("button", { name: "Р-18 Пункт 2.3" }).click();
  const source = page.getByRole("complementary", { name: "Источник" });
  await expect(source.locator("blockquote")).toContainText("юрист договорного отдела");

  await question.fill("Какая редакция Р-33 действует?");
  await send.click();
  await expect(page.getByText("Есть конфликт источников. Сравните приведённые пункты и даты редакций.")).toBeVisible();
  const citations = page.getByRole("button", { name: "Р-33 Пункт 2.2" });
  await expect(citations).toHaveCount(2);
  await citations.nth(0).click();
  const first = await source.locator("blockquote").textContent();
  await citations.nth(1).click();
  const second = await source.locator("blockquote").textContent();
  expect([first, second].join(" ")).toMatch(/третий/);
  expect([first, second].join(" ")).toMatch(/седьмой/);
});
