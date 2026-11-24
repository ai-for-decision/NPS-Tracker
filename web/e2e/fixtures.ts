import { expect, test as base } from "@playwright/test";

/** Every test fails if the page logs a JavaScript error or a failed request to our own API. */
export const test = base.extend<{ errors: string[] }>({
  errors: async ({ page }, use) => {
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
    page.on("console", (m) => { if (m.type() === "error") errors.push(`console: ${m.text()}`); });
    page.on("response", (r) => { if (r.url().includes("/api/") && r.status() >= 400) errors.push(`HTTP ${r.status()} ${r.url()}`); });
    await use(errors);
    expect(errors, errors.join("\n")).toEqual([]);
  },
});
export { expect };

export const LIC = "PFM003:SCHEME E - TIER I";
export const KOTAK = "PFM005:SCHEME E - TIER I";
export const rowsOf = (page: import("@playwright/test").Page) => page.locator("table.dt tbody tr[data-testid=holding-row]");
