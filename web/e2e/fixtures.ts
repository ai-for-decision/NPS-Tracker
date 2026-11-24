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

/**
 * Every ▲/▼ caret must agree with the raw numbers behind it (data-q on each month cell).
 * absentPrevIsZero: a month the row has no cell for counts as 0 (tracker: not held that month);
 * otherwise no caret is expected after a blank month (company page: fund may not be loaded).
 * Returns how many carets were checked, so tests can make sure the check was not vacuous.
 */
export async function checkCarets(rows: import("@playwright/test").Locator, absentPrevIsZero: boolean): Promise<{ up: number; down: number }> {
  const problems: string[] = [];
  let up = 0, down = 0;
  const data = await rows.evaluateAll((trs) => trs.map((tr) => [...tr.querySelectorAll("td[data-testid=month-cell]")].map((td) => ({
    q: td.getAttribute("data-q") ?? "", caret: td.querySelector("[data-testid^=caret-]")?.getAttribute("data-testid") ?? null,
  }))));
  data.forEach((cells, r) => cells.forEach((c, i) => {
    if (i === 0) { if (c.caret) problems.push(`row ${r} first month has a caret`); return; }
    const p = cells[i - 1].q;
    const cur = c.q === "" ? null : Number(c.q);
    const prev = p === "" ? (absentPrevIsZero ? 0 : null) : Number(p);
    const want = cur === null || prev === null || cur === prev ? null : cur > prev ? "caret-up" : "caret-down";
    if (want !== c.caret) problems.push(`row ${r} month ${i}: ${prev} -> ${cur} expected ${want}, got ${c.caret}`);
    if (c.caret === "caret-up") up++;
    if (c.caret === "caret-down") down++;
  }));
  expect(problems, problems.slice(0, 10).join("\n")).toEqual([]);
  return { up, down };
}
