import { defineConfig, devices } from "@playwright/test";

const web = "http://localhost:3100";
const api = "http://127.0.0.1:8110";

export default defineConfig({
  testDir: "e2e",
  // The tests share one database and change it, so they run in order.
  workers: 1,
  timeout: 20_000,
  expect: { timeout: 7_000 },
  reporter: "list",
  use: { baseURL: web, trace: "retain-on-failure", ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } },
  webServer: [
    {
      command: "uv run python -m tests.browser_server",
      cwd: "..",
      env: { PYTHONPATH: "backend" },
      url: `${api}/api/v1/health`,
      timeout: 60_000,
    },
    { command: "npx next start --port 3100", url: `${web}/login`, env: { API_URL: api }, timeout: 30_000 },
  ],
});
