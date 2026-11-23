import { defineConfig } from "@playwright/test";
import { fileURLToPath } from "node:url";

const repository = fileURLToPath(new URL("../", import.meta.url));

export default defineConfig({
  testDir: "./tests",
  use: {
    baseURL: "http://127.0.0.1:5173",
    channel: process.env.PLAYWRIGHT_CHANNEL,
  },
  projects: [
    { name: "desktop", use: { viewport: { width: 1440, height: 960 } } },
    { name: "mobile", use: { viewport: { width: 390, height: 844 } } },
  ],
  webServer: [
    {
      command: "uv run --locked uvicorn ai_kuznica.bootstrap:app --host 127.0.0.1 --port 8000",
      cwd: repository,
      url: "http://127.0.0.1:8000/health/live",
      env: {
        DEMO_EMPLOYEE_CODE: "e2e-employee",
        DEMO_SPECIALIST_CODE: "e2e-specialist",
      },
      reuseExistingServer: !process.env.CI,
    },
    {
      command: "pnpm dev --host 127.0.0.1 --port 5173 --strictPort",
      url: "http://127.0.0.1:5173",
      reuseExistingServer: !process.env.CI,
    },
  ],
});
