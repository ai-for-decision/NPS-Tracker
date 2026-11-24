import { defineConfig } from "@playwright/test";

// End-to-end tests against the real app and the real local database.
// Starts its own server on port 8123 (does not touch one you have running on 8000).
export default defineConfig({
  testDir: "./e2e",
  timeout: 30_000,
  retries: 0,
  workers: 1,
  reporter: [["list"]],
  use: { baseURL: "http://127.0.0.1:8123", viewport: { width: 1440, height: 900 }, trace: "retain-on-failure" },
  webServer: {
    command: `${process.env.HOME}/.local/bin/nps serve --no-browser --port 8123`,
    url: "http://127.0.0.1:8123/api/meta",
    reuseExistingServer: false,
    timeout: 180_000,
    cwd: "..",
  },
});
