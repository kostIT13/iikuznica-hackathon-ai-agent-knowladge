import { expect, test } from "@playwright/test";

test("specialist revises, reviews, retires and closes quality knowledge with reasons", async ({ page }) => {
  let issueOpen = true;
  let answer: Record<string, unknown> | null = {
    id: "answer-1",
    issue_id: "issue-published",
    revision_number: 1,
    question: "Кто согласует тестовый документ?",
    answer: "Согласование выполняет юридический отдел.",
    profiles: ["employee"],
    review_due: "2026-12-31",
  };

  await page.route("**/api/v1/demo/session", (route) => route.fulfill({ json: { profile: "specialist" } }));
  await page.route("**/api/v1/quality/issues?*", (route) => route.fulfill({
    json: {
      issues: issueOpen ? [{
        id: "issue-open",
        run_id: "run-1",
        conversation_id: "conversation-1",
        question: "Можно закрыть этот синтетический вопрос?",
        reason: "insufficient_evidence",
        created_at: "2026-11-26T10:00:00Z",
        source_chunk_ids: [],
      }] : [],
      has_more: false,
    },
  }));
  await page.route("**/api/v1/quality/answers", (route) => route.fulfill({ json: answer ? [answer] : [] }));
  await page.route("**/api/v1/quality/answers/answer-1/revise", async (route) => {
    const payload = route.request().postDataJSON();
    expect(payload.answer).toContain("договорный отдел");
    answer = { ...answer!, revision_number: 2, answer: payload.answer };
    await route.fulfill({
      json: {
        issue_id: "issue-published",
        revision_number: 2,
        answer: payload.answer,
        citation_ids: ["citation-1"],
        profiles: ["employee"],
        published_at: "2026-11-26T10:10:00Z",
        review_due: "2027-02-24",
      },
    });
  });
  await page.route("**/api/v1/quality/answers/answer-1/review", (route) => {
    answer = { ...answer!, review_due: "2027-02-24" };
    return route.fulfill({ json: answer });
  });
  await page.route("**/api/v1/quality/answers/answer-1/retire", async (route) => {
    expect(route.request().postDataJSON().reason).toContain("обновлён");
    answer = null;
    await route.fulfill({ status: 200, body: "" });
  });
  await page.route("**/api/v1/quality/issues/issue-open/dismiss", async (route) => {
    expect(route.request().postDataJSON().reason).toContain("повторный");
    issueOpen = false;
    await route.fulfill({ status: 200, body: "" });
  });

  await page.goto("/");
  await page.getByLabel("Код доступа").fill("synthetic-specialist");
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  await page.getByRole("button", { name: "Очередь вопросов", exact: true }).click();

  await expect(page.getByText("Кто согласует тестовый документ? · редакция 1")).toBeVisible();
  await page.getByLabel("Текст следующей редакции").fill("Согласование выполняет договорный отдел.");
  await page.getByRole("button", { name: "Опубликовать новую редакцию" }).click();
  await expect(page.getByText("Кто согласует тестовый документ? · редакция 2")).toBeVisible();

  await page.getByRole("button", { name: "Проверить и продлить на 90 дней" }).click();
  await expect(page.getByText(/Пересмотреть до: 2027-02-24/)).toBeVisible();
  await page.getByLabel("Причина снятия с публикации").fill("Источник обновлён, ответ нужно пересмотреть.");
  await page.getByRole("button", { name: "Снять с публикации" }).click();
  await expect(page.getByText("Нет ответов, ожидающих пересмотра.")).toBeVisible();

  await page.getByText("Закрыть вопрос без публикации ответа", { exact: true }).click();
  await page.getByLabel("Причина закрытия").fill("Это повторный тестовый вопрос.");
  await page.getByRole("button", { name: "Закрыть с причиной" }).click();
  await expect(page.getByText("Вопрос закрыт с комментарием в журнале.")).toBeVisible();
  await expect(page.getByText("Очередь пока пуста.")).toBeVisible();
});
