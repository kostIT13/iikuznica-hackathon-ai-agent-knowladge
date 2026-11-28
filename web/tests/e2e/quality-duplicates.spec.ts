import { expect, test } from "@playwright/test";

test("groups identical unanswered questions into a single queue card", async ({ page }) => {
  const repeatedQuestion = "Как согласовать договор?";
  await page.route("**/api/v1/demo/session", (route) => route.fulfill({ json: { profile: "specialist" } }));
  await page.route("**/api/v1/quality/issues?*", (route) => route.fulfill({
    json: {
      issues: [
        { id: "issue-1", run_id: "run-1", conversation_id: "conversation-1", question: repeatedQuestion, reason: "conflicting_sources", created_at: "2026-11-26T10:00:00Z", source_chunk_ids: ["chunk-1"] },
        { id: "issue-2", run_id: "run-2", conversation_id: "conversation-2", question: "  Как   согласовать договор? ", reason: "conflicting_sources", created_at: "2026-11-26T10:05:00Z", source_chunk_ids: ["chunk-2"] },
        { id: "issue-3", run_id: "run-3", conversation_id: "conversation-3", question: repeatedQuestion, reason: "conflicting_sources", created_at: "2026-11-26T10:10:00Z", source_chunk_ids: ["chunk-1"] },
        { id: "issue-4", run_id: "run-4", conversation_id: "conversation-4", question: repeatedQuestion, reason: "insufficient_evidence", created_at: "2026-11-26T10:15:00Z", source_chunk_ids: [] },
      ],
      has_more: false,
    },
  }));
  await page.route("**/api/v1/quality/answers", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/v1/citations/**", (route) => route.fulfill({
    json: {
      chunk_id: new URL(route.request().url()).pathname.split("/").at(-1),
      version_id: "version-1",
      document_title: "Синтетический регламент",
      version_status: "current",
      effective_from: "2026-01-01",
      effective_to: null,
      locator: { kind: "section", section: "1" },
      excerpt: "Синтетическая цитата.",
      source_url: "https://example.invalid/source",
    },
  }));

  await page.goto("/");
  await page.getByLabel("Код доступа").fill("synthetic-specialist");
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  await page.getByRole("button", { name: "Очередь вопросов", exact: true }).click();

  const cards = page.locator(".quality-issue");
  await expect(cards).toHaveCount(2);
  await expect(cards.filter({ hasText: "3 одинаковых обращений" })).toContainText(repeatedQuestion);
  await expect(cards.filter({ hasText: "3 одинаковых обращений" })).toContainText("Конфликт источников");
  await expect(page.getByText("Одинаковые вопросы с одной причиной сгруппированы", { exact: false })).toBeVisible();
});
