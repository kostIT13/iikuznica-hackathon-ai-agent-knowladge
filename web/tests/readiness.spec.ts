import { expect, test } from "@playwright/test";

test("shows model warmup and refreshes when search is ready", async ({ page }) => {
  let warming = true;
  await page.route("**/health/ready", (route) => route.fulfill({
    status: warming ? 503 : 200,
    json: {
      status: warming ? "unavailable" : "ready",
      postgres: "ok",
      qdrant: "ok",
      embeddings: warming ? "warming_up" : "ready",
    },
  }));
  await page.goto("/");
  await page.getByText("Состояние стенда", { exact: true }).click();
  await expect(page.getByText("Гибридный поиск прогревается")).toBeVisible();
  await expect(page.getByText("Прогревается", { exact: true })).toBeVisible();
  warming = false;
  await expect(page.getByText("Сервисы готовы")).toBeVisible();
  await expect(page.getByText("Готова", { exact: true })).toBeVisible();
});
