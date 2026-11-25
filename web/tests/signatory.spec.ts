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
  await page.getByText("Почему выбран этот подписант?").click();
  await expect(page.getByText("Заменено исключением")).toBeVisible();
  await expect(page.getByText(/Порог от 5\s000\s000 ₽ включительно/)).toBeVisible();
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
  await original.close();

  await page.getByRole("button", { name: "Р-12 Пункт 4.2" }).click();
  await expect(source.getByRole("heading", { name: "Регламент Р-12. Агентские договоры", exact: true })).toBeVisible();
  await source.getByText("История редакций", { exact: true }).click();
  await expect(source.getByText("Архивная", { exact: true })).toBeVisible();
  await source.getByRole("button", { name: "Посмотреть редакцию agency-policy-2026-01" }).click();
  const archive = source.getByRole("region", { name: "Выбранная редакция" });
  await archive.scrollIntoViewIfNeeded();
  await expect(archive.getByText("Пункт 3.1", { exact: true })).toBeVisible();
  await expect(archive.locator("blockquote")).toContainText("подписывает операционный директор");
  await expect(source.locator("article > blockquote")).toContainText("подписывает директор подразделения");
  await expect(archive.getByRole("link", { name: "Открыть оригинал редакции" })).toHaveAttribute(
    "href", "/api/v1/documents/agency-policy/versions/agency-policy-2026-01/file",
  );
});

test("restores a saved result after the SSE stream closes early", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Код доступа").fill("e2e-specialist");
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  await page.getByLabel("Вопрос", { exact: true }).fill("Кто подписывает агентский договор для ООО «Альфа» на 5 млн ₽?");
  await page.getByLabel("Дата проверки").fill("2026-11-15");

  await page.route("**/api/v1/chat/stream", async (route) => {
    const upstream = await route.fetch();
    expect(upstream.ok()).toBeTruthy();
    const firstEvent = (await upstream.text()).split("\n\n")[0];
    await route.fulfill({
      status: 200,
      contentType: "text/event-stream",
      body: firstEvent + "\n\n",
    });
  }, { times: 1 });
  const restored = page.waitForResponse((response) =>
    response.url().includes("/api/v1/runs/") && response.status() === 200
  );
  await page.getByRole("button", { name: "Отправить", exact: true }).click();
  await restored;
  await expect(page.getByText("Договор подписывает финансовый директор.")).toHaveCount(1);
  await page.getByText("Почему выбран этот подписант?").click();
  await expect(page.getByText("Заменено исключением")).toBeVisible();
});

test("explains a missed threshold and a historical rule", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Код доступа").fill("e2e-specialist");
  await page.getByRole("button", { name: "Войти", exact: true }).click();

  const date = page.getByLabel("Дата проверки");
  const question = page.getByLabel("Вопрос", { exact: true });
  const send = page.getByRole("button", { name: "Отправить", exact: true });
  const signatory = "Кто подписывает агентский договор для ООО «Альфа»";
  await date.fill("2026-11-15");
  await question.fill(signatory + " на 4 999 999,99 ₽?");
  await send.click();
  await page.getByText("Почему выбран этот подписант?").click();
  await expect(page.getByText("Порог не достигнут")).toBeVisible();
  await page.getByRole("button", { name: "Открыть основание для роли «финансовый директор»" }).click();
  await expect(page.getByRole("complementary", { name: "Источник" }).locator("blockquote"))
    .toContainText("подписывает финансовый директор");

  await date.fill("2026-09-30");
  await question.fill(signatory + " на 5 млн ₽?");
  await send.click();
  const historical = page.locator(".assistant-answer").filter({ hasText: "Договор подписывает операционный директор." });
  await historical.getByText("Почему выбран этот подписант?").click();
  await expect(historical.getByRole("listitem")).toHaveCount(1);
  await expect(historical.getByRole("listitem")).toContainText("по 1 окт. 2026");
});
