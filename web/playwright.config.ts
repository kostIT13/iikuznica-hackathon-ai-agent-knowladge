import { defineConfig } from "@playwright/test";
import { fileURLToPath } from "node:url";

const repository = fileURLToPath(new URL("../", import.meta.url));
const webPort = process.env.PLAYWRIGHT_WEB_PORT || "5173";
const webURL = `http://127.0.0.1:${webPort}`;
const recordDemo = process.env.PLAYWRIGHT_DEMO_VIDEO === "1";

export default defineConfig({
  testDir: "./tests",
  use: {
    baseURL: webURL,
    channel: process.env.PLAYWRIGHT_CHANNEL,
    video: recordDemo ? { mode: "on", size: { width: 1440, height: 960 } } : "off",
    launchOptions: recordDemo ? { slowMo: 1100 } : {},
  },
  timeout: recordDemo ? 90_000 : 30_000,
  projects: [
    { name: "desktop", use: { viewport: { width: 1440, height: 960 } } },
    { name: "mobile", use: { viewport: { width: 390, height: 844 } } },
  ],
  webServer: [
    ...(process.env.PLAYWRIGHT_MOCK_API === "1"
      ? []
      : [
          {
            command:
              "uv run --locked uvicorn ai_kuznica.bootstrap:app --host 127.0.0.1 --port 8000 --no-access-log",
            cwd: repository,
            url: "http://127.0.0.1:8000/health/live",
            env: {
              DEMO_EMPLOYEE_CODE: "e2e-employee",
              DEMO_SPECIALIST_CODE: "e2e-specialist",
            },
            reuseExistingServer: !process.env.CI,
          },
        ]),
    {
      command: `pnpm dev --host 127.0.0.1 --port ${Number(webPort)} --strictPort`,
      url: webURL,
      reuseExistingServer: !process.env.CI,
    },
  ],
});
