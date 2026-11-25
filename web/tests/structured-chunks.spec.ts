import { expect, test } from "@playwright/test";

test("shows a child excerpt, exact locator, and full parent section", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Код доступа").fill("e2e-specialist");
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  await page.getByRole("button", { name: "Заполнить пример" }).click();
  const send = page.getByRole("button", { name: "Отправить", exact: true });
  await send.click();
  await page.getByLabel("Сумма договора, ₽").fill("5 млн");
  await send.click();

  await expect(page.getByText("Договор подписывает финансовый директор.")).toBeVisible();
  await page.route("**/api/v1/citations/*", async (route) => {
    const chunkId = route.request().url().split("/").at(-1);
    await route.fulfill({
      status: 200,
      json: {
        chunk_id: chunkId,
        version_id: "agency-policy-2026-02",
        document_title: "Регламент Р-12. Агентские договоры",
        document_number: "Р-12",
        version_status: "current",
        effective_from: "2026-07-01",
        effective_to: null,
        locator: {
          kind: "section",
          section: "4.2",
          subsection: "Исключение для крупных договоров",
          table_rows: "Таблица 1, строки 2–3",
        },
        excerpt: "Дочерний фрагмент с точным условием.",
        parent_excerpt: "Полный текст родительского пункта с базовым правилом и исключением.",
        source_url: "/api/v1/documents/agency-policy/versions/agency-policy-2026-02/file",
      },
    });
  });
  await page.getByRole("button", { name: "Р-12 Пункт 4.2" }).click();

  const source = page.getByRole("complementary", { name: "Источник" });
  await expect(source).toContainText("Пункт 4.2 · Исключение для крупных договоров · Таблица 1, строки 2–3");
  await expect(source.locator("article > blockquote")).toHaveText(
    "Дочерний фрагмент с точным условием.",
  );
  await source.getByText("Открыть пункт целиком").click();
  await expect(source.locator("details blockquote")).toHaveText(
    "Полный текст родительского пункта с базовым правилом и исключением.",
  );
});
