import { expect, test } from "@playwright/test";

const field = (value: string | null, evidence_quote: string | null = null) => ({
  value,
  confidence: value ? 0.96 : 0,
  evidence_quote,
  page: value ? 1 : null,
});

test("reviews a synthetic metadata candidate and applies the approved draft", async ({ page }) => {
  const candidate = {
    candidate_id: "candidate-ui-smoke",
    version_id: "policy-ui-v1",
    document_id: "policy-ui",
    document_title: "Синтетический приказ для UI smoke",
    document_number: "07/2026",
    source_sha256: "a".repeat(64),
    prompt_version: "metadata-v1",
    schema_version: 1,
    model: "synthetic-provider",
    draft: {
      document_type: field("Приказ", "Приказ организации"),
      document_number: field("07/2026", "№ 07/2026"),
      effective_from: field("2026-07-01", "Вступает в силу с 1 июля 2026 года."),
      effective_to: field(null),
      status: field("active", "Приказ действует."),
      replaces: field(null),
    },
    reviewed_draft: null,
    decision_note: null,
    decided_at: null,
    created_at: "2026-11-26T08:00:00Z",
    state: "pending" as "pending" | "approved",
  };

  await page.route("**/api/v1/demo/session", (route) => route.fulfill({
    json: { profile: "specialist" },
  }));
  await page.route("**/api/v1/metadata-candidates?*", (route) => {
    const state = new URL(route.request().url()).searchParams.get("state");
    const candidates = state === candidate.state ? [candidate] : [];
    return route.fulfill({ json: { candidates, has_more: false } });
  });
  await page.route("**/api/v1/documents/policy-ui/versions", (route) => route.fulfill({
    json: [{
      version_id: "policy-ui-v1",
      version_status: "published",
      effective_from: "2026-07-01",
      effective_to: null,
      source_url: "/api/v1/documents/policy-ui/source",
      document_type: null,
      document_number: null,
      document_status: null,
      preview_chunk_id: "chunk-ui-v1",
      media_type: "application/pdf",
    }],
  }));
  await page.route("**/api/v1/metadata-candidates/candidate-ui-smoke/decision", async (route) => {
    const payload = route.request().postDataJSON();
    expect(payload.decision).toBe("approve");
    candidate.reviewed_draft = payload.reviewed_draft;
    candidate.state = "approved";
    await route.fulfill({ json: { candidate_id: candidate.candidate_id, state: candidate.state } });
  });
  await page.route("**/api/v1/metadata-candidates/candidate-ui-smoke/apply", (route) => route.fulfill({
    json: {
      application_id: "application-ui-smoke",
      candidate_id: candidate.candidate_id,
      version_id: candidate.version_id,
      source_sha256: candidate.source_sha256,
      before_values: {},
      applied_values: { document_number: "19/Т" },
      applied_at: "2026-11-26T08:05:00Z",
    },
  }));

  await page.goto("/");
  await page.getByLabel("Код доступа").fill("synthetic-specialist");
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  await page.getByRole("button", { name: "Проверка метаданных", exact: true }).click();

  await expect(page.getByRole("heading", { name: candidate.document_title })).toBeVisible();
  const detail = page.getByRole("article", { name: "Проверка выбранного кандидата" });
  const numberField = detail.locator(".metadata-field").filter({
    has: page.getByRole("heading", { name: "Номер документа" }),
  });
  await numberField.getByLabel("Номер документа").fill("19/Т");
  await numberField.getByLabel("Дословная цитата").fill("Номер приказа 19/Т.");
  await numberField.getByLabel("Страница").fill("2");
  await detail.getByLabel("Пояснение к решению").fill("Сверено с синтетическим оригиналом.");
  await detail.getByRole("button", { name: "Подтвердить draft" }).click();

  await expect(page.getByRole("button", { name: "Подтверждены" })).toHaveAttribute("aria-pressed", "true");
  await expect(detail.getByLabel("Номер документа")).toHaveValue("19/Т");
  await expect(detail.getByLabel("Номер документа")).toBeDisabled();
  await detail.getByRole("button", { name: "Применить подтверждённые поля" }).click();
  await expect(detail.locator(".metadata-success")).toContainText("Метаданные применены");
});
