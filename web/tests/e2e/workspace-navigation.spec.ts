import { expect, test } from "@playwright/test";

const ready = {
  status: "ready",
  postgres: "ok",
  qdrant: "ok",
  embeddings: "disabled",
};

async function signInAsSpecialist(page: import("@playwright/test").Page) {
  await page.route("**/api/v1/demo/session", (route) => route.fulfill({ json: { profile: "specialist" } }));
  await page.route("**/health/ready", (route) => route.fulfill({ json: ready }));
  await page.route("**/api/v1/documents/edition-conflicts?*", (route) => route.fulfill({
    json: { conflicts: [], has_more: false },
  }));
  await page.route("**/api/v1/feedback/report?*", (route) => route.fulfill({
    json: { status_counts: {}, votes: { up: 0, down: 0 }, entries: [], has_more: false },
  }));

  await page.goto("/");
  await page.getByLabel("Код доступа").fill("synthetic-specialist");
  await page.getByRole("button", { name: "Войти", exact: true }).click();
}

test("specialist navigation shows every workspace at the top and exposes local observability links", async ({ page }) => {
  const pageErrors: string[] = [];
  page.on("pageerror", (error) => pageErrors.push(error.message));

  await signInAsSpecialist(page);
  await page.route("**/api/**", (route) => route.fulfill({
    status: 503,
    json: { error: { code: "SERVICE_UNAVAILABLE", message: "Synthetic navigation fixture" } },
  }));
  await page.locator(".local-tools > summary").click();
  await expect(page.getByRole("link", { name: /Langfuse/ })).toHaveAttribute("href", "http://127.0.0.1:3001");
  await expect(page.getByRole("link", { name: /Grafana/ })).toHaveAttribute("href", "http://127.0.0.1:3003");
  await expect(page.getByRole("link", { name: /Prometheus/ })).toHaveAttribute("href", "http://127.0.0.1:9092");

  const sections = [
    ["Вопросы по документам", "Вопросы по документам"],
    ["Мастер процесса", "Мастер процесса"],
    ["Проверка договора", "Проверка договора"],
    ["Проверка метаданных", "Проверка метаданных"],
    ["Этапы процессов", "Проверка этапов процессов"],
    ["Источники и совпадения", "Совпадения источников"],
    ["Очередь вопросов", "Очередь вопросов"],
  ];
  for (const [buttonName, heading] of sections) {
    await page.getByRole("button", { name: buttonName, exact: true }).click();
    await expect(page.locator(".page-heading h1")).toHaveText(heading);
  }
  expect(pageErrors).toEqual([]);
});

test("duplicate review shows a retry action instead of a false empty state", async ({ page }) => {
  let requests = 0;
  await signInAsSpecialist(page);
  await page.route("**/api/v1/document-duplicate-candidates**", (route) => {
    requests += 1;
    // React StrictMode may run the initial effect twice in development.
    if (requests <= 2) return route.fulfill({
      status: 503,
      json: { error: { code: "SERVICE_UNAVAILABLE", message: "Synthetic temporary failure" } },
    });
    return route.fulfill({ json: { candidates: [], has_more: false } });
  });

  await page.getByRole("button", { name: "Источники и совпадения", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("Synthetic temporary failure");
  await expect(page.getByText("В этой очереди пока нет совпадений.")).toHaveCount(0);
  await page.getByRole("button", { name: "Повторить", exact: true }).click();
  await expect(page.getByText("В этой очереди пока нет совпадений.")).toBeVisible();
  expect(requests).toBeGreaterThanOrEqual(3);
});

test("process wizard clears stale choices and can retry a failed date refresh", async ({ page }) => {
  let processListRequests = 0;
  const process = {
    process_id: "synthetic-process",
    scope: "organization",
    name: "Синтетическое согласование",
    source_title: "Синтетический регламент",
    version_id: "synthetic-v1",
    effective_from: "2026-01-01",
    effective_to: null,
    stages: 2,
  };
  await signInAsSpecialist(page);
  await page.route("**/api/v1/process-wizard/processes**", (route) => {
    processListRequests += 1;
    // React StrictMode may run the initial effect twice in development.
    if (processListRequests <= 2) return route.fulfill({ json: [process] });
    if (processListRequests === 3) return route.fulfill({
      status: 503,
      json: { error: { code: "SERVICE_UNAVAILABLE", message: "Synthetic temporary failure" } },
    });
    return route.fulfill({ json: [] });
  });
  await page.route("**/api/v1/process-wizard/synthetic-process**", (route) => route.fulfill({
    json: {
      ...process,
      steps: [
        { position: 1, name: "Подготовка", facts: { responsible: ["Инициатор"] }, citations: [] },
        { position: 2, name: "Согласование", facts: { responsible: ["Юрист"] }, citations: [] },
      ],
    },
  }));

  await page.getByRole("button", { name: "Мастер процесса", exact: true }).click();
  await page.getByRole("button", { name: /Синтетическое согласование/ }).click();
  await expect(page.getByText("Этап 1 из 2")).toBeVisible();
  await page.getByRole("button", { name: "Следующий этап" }).click();
  await expect(page.getByText("Этап 2 из 2")).toBeVisible();
  await page.getByRole("button", { name: "Назад", exact: true }).click();
  await page.getByLabel("На дату").fill("2026-11-29");
  await expect(page.getByRole("alert")).toContainText("Synthetic temporary failure");
  await expect(page.getByRole("button", { name: /Синтетическое согласование/ })).toHaveCount(0);
  await page.getByRole("button", { name: "Повторить", exact: true }).click();
  await expect(page.getByText(/На эту дату нет опубликованных процессов/)).toBeVisible();
  expect(processListRequests).toBeGreaterThanOrEqual(4);
});
