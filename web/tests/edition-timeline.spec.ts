import { expect, test } from "@playwright/test";

test("moves the edition timeline by day and repeats a clarified question on another date", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Код доступа").fill("e2e-specialist");
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  await page.getByRole("button", { name: "Заполнить пример" }).click();
  const send = page.getByRole("button", { name: "Отправить", exact: true });
  await send.click();
  await page.getByLabel("Сумма договора, ₽").fill("5 млн");
  await send.click();

  const answer = page.locator(".assistant-answer").last();
  const source = page.getByRole("complementary", { name: "Источник" });
  const timeline = source.getByRole("region", { name: "Таймлайн редакций" });
  const slider = timeline.getByRole("slider");
  const repeat = timeline.getByRole("button", { name: "Повторить вопрос на эту дату" });
  const preview = source.getByRole("region", { name: "Выбранная редакция" });

  await answer.getByRole("button", { name: "Р-12 Пункт 4.2" }).click();
  await source.getByText("История редакций", { exact: true }).click();
  await expect(slider).toHaveAttribute("aria-valuetext", /15 нояб\. 2026/);
  await slider.press("ArrowLeft");
  await expect(slider).toHaveAttribute("aria-valuetext", /14 нояб\. 2026/);
  const draft = page.getByLabel("Вопрос", { exact: true });
  await draft.fill("Черновик следующего вопроса");
  let interrupted = false;
  await page.route("**/api/v1/chat/stream", async (route) => {
    if (interrupted || !("clarification_id" in route.request().postDataJSON())) {
      await route.continue();
      return;
    }
    const completed = await route.fetch();
    expect(completed.ok()).toBeTruthy();
    interrupted = true;
    await route.fulfill({
      status: 503,
      json: { error: { code: "SERVICE_UNAVAILABLE", message: "Связь прервалась." } },
    });
  });
  await repeat.click();
  await page.getByRole("button", { name: "Повторить", exact: true }).click();
  await expect(answer).toContainText("Договор подписывает финансовый директор.");
  await expect(answer).toContainText("14 нояб. 2026");
  await expect(draft).toHaveValue("Черновик следующего вопроса");
  await expect(page.getByLabel("Сумма договора, ₽")).toHaveCount(0);

  await answer.getByRole("button", { name: "Р-12 Пункт 4.2" }).click();
  await source.getByText("История редакций", { exact: true }).click();
  await timeline.getByRole("button", { name: /1 окт\. 2026/ }).click();
  await slider.press("ArrowLeft");
  await expect(slider).toHaveAttribute("aria-valuetext", /30 сент\. 2026/);
  await expect(preview).toContainText("agency-policy-2026-01");
  await slider.press("ArrowRight");
  await expect(slider).toHaveAttribute("aria-valuetext", /1 окт\. 2026/);
  await expect(preview).toContainText("agency-policy-2026-02");
  await slider.press("ArrowLeft");
  await repeat.click();
  await expect(answer).toContainText("Договор подписывает операционный директор.");
  await expect(answer).toContainText("30 сент. 2026");

  await answer.getByRole("button", { name: "Р-12 Пункт 3.1" }).click();
  await source.getByText("История редакций", { exact: true }).click();
  await timeline.getByRole("button", { name: /1 янв\. 2027/ }).click();
  await expect(preview).toContainText("agency-policy-2027-01");
  await repeat.click();
  await expect(answer).toContainText("Договор подписывает руководитель договорной службы.");
  await expect(answer).toContainText("1 янв. 2027");
});

test("shows overlapping editions without automatically selecting one", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Код доступа").fill("e2e-employee");
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  await page.getByLabel("Дата проверки").fill("2026-10-01");
  await page.getByLabel("Вопрос", { exact: true }).fill("Какая редакция Р-33 действует?");
  await page.getByRole("button", { name: "Отправить", exact: true }).click();
  await page.getByRole("button", { name: "Р-33 Пункт 2.2" }).click();
  const source = page.getByRole("complementary", { name: "Источник" });
  await source.getByText("История редакций", { exact: true }).click();
  const timeline = source.getByRole("region", { name: "Таймлайн редакций" });
  await expect(timeline.getByRole("status")).toContainText("agency-deadline-2026-01");
  await timeline.getByRole("button", { name: /1 нояб\. 2026/ }).click();
  await expect(timeline.getByRole("status")).toHaveText("На эту дату доступны несколько редакций");
  await expect(source.getByRole("region", { name: "Выбранная редакция" })).toHaveCount(0);
  await timeline.getByRole("button", { name: "Повторить вопрос на эту дату" }).click();
  await expect(page.locator(".assistant-answer").last()).toContainText("Есть конфликт источников.");
});
