import { expect, test, LIC, checkCarets } from "./fixtures";

const ICICI = "PFM007:SCHEME E - TIER I";
const AXIS = "PFM013:SCHEME E - TIER I";
const EXAMPLE = [{ scheme: LIC, amount: 600000 }, { scheme: ICICI, amount: 300000 }, { scheme: AXIS, amount: 100000 }];

test.describe("Portfolio X-ray (look-through)", () => {
  test("example portfolio: totals, rows and per-fund split match the API", async ({ page, request, errors }) => {
    await page.goto("/portfolio");
    await page.getByRole("button", { name: "Try an example" }).click();
    await expect(page.getByTestId("lt-results")).toBeVisible();
    const api = await (await request.post("/api/lookthrough", { data: { items: EXAMPLE, months: 6 } })).json();
    await expect(page.getByText("₹10.00 L").first()).toBeVisible();
    const sec = api.holdings.filter((h: { isin: string | null; category: string }) => h.isin && !h.category.startsWith("Cash"));
    const first = page.getByTestId("lt-row").first();
    await expect(first).toContainText(sec[0].name);
    await expect(first.locator("td").nth(4)).toHaveText(`${sec[0].pct.toFixed(2)}%`);
    // header: one column per common month
    for (const m of api.months) expect(api.holdings[0].history.map((x: { month: string }) => x.month)).toContain(m);
    await expect(page.getByTestId("lt-row").first().locator("td[data-testid=month-cell]")).toHaveCount(api.months.length);
    // "via" popup splits the rupees by fund
    await first.getByLabel(/Where .* comes from/).hover();
    const card = page.getByTestId("hovercard");
    for (const b of sec[0].by_scheme) await expect(card).toContainText(b.pf);
    // three schemes -> three overlap pairs
    await expect(page.getByTestId("overlap-row")).toHaveCount(3);
    expect(errors).toEqual([]);
  });

  test("carets agree with the month-by-month % of your money", async ({ page, errors }) => {
    await page.goto("/portfolio");
    await page.getByRole("button", { name: "Try an example" }).click();
    await page.getByTestId("lt-row").first().waitFor();
    const c = await checkCarets(page.getByTestId("lt-row"), false);
    expect(c.up).toBeGreaterThan(3);
    expect(c.down).toBeGreaterThan(3);
    expect(errors).toEqual([]);
  });

  test("filter, include cash, sort by a month, show all", async ({ page, errors }) => {
    await page.goto("/portfolio");
    await page.getByRole("button", { name: "Try an example" }).click();
    await page.getByTestId("lt-row").first().waitFor();
    await expect(page.getByTestId("lt-row")).toHaveCount(50);
    await page.getByRole("button", { name: /^Show all \d+/ }).click();
    const all = await page.getByTestId("lt-row").count();
    expect(all).toBeGreaterThan(50);
    await page.getByRole("button", { name: "Incl. cash" }).click();
    expect(await page.getByTestId("lt-row").count()).toBeGreaterThan(all);
    await page.getByLabel("Filter holdings").fill("bank");
    const names = await page.getByTestId("lt-row").locator("td:nth-child(2)").allInnerTexts();
    expect(names.length).toBeGreaterThan(3);
    expect(names.every((n) => /bank/i.test(n))).toBeTruthy();
    await page.getByLabel("Filter holdings").fill("");
    const firstMonth = page.locator("[data-testid=lt-table] thead th").filter({ hasText: "% of you" }).nth(1);
    await firstMonth.click();
    const vals = await page.getByTestId("lt-row").evaluateAll((trs) => trs.map((tr) => Number(tr.querySelectorAll("td[data-testid=month-cell]")[0].getAttribute("data-q"))));
    expect(vals.length).toBeGreaterThan(10);
    expect([...vals].sort((a, b) => b - a)).toEqual(vals);
    expect(errors).toEqual([]);
  });

  test("save, reopen and delete a portfolio (stored in the database)", async ({ page, request, errors }) => {
    const name = `e2e ${Date.now()}`;
    await page.goto("/portfolio");
    await page.getByLabel("Scheme 1").click();
    await page.getByTestId("fund-picker-panel").locator(`[data-key="${LIC}"]`).click();
    await page.getByLabel("Amount 1").fill("250000");
    await page.getByLabel("Portfolio name").fill(name);
    await page.getByRole("button", { name: "Save" }).click();
    await expect(page.getByRole("status")).toContainText(name);
    const saved = (await (await request.get("/api/portfolios")).json()).find((p: { name: string }) => p.name === name);
    expect(saved.items).toEqual([{ asset: "nps", key: LIC, amount: "250000" }]);
    await page.reload();
    await page.getByTestId("saved-pf").filter({ hasText: name }).getByRole("button", { name, exact: true }).click();
    await expect(page.getByLabel("Amount 1")).toHaveValue("250000");
    await expect(page.getByTestId("lt-results")).toBeVisible();
    await page.getByLabel(`Delete ${name}`).click();
    await expect(page.getByTestId("saved-pf").filter({ hasText: name })).toHaveCount(0);
    expect((await (await request.get("/api/portfolios")).json()).some((p: { name: string }) => p.name === name)).toBeFalsy();
    expect(errors).toEqual([]);
  });

  test("a scheme cannot be picked twice; removing a row recomputes", async ({ page, errors }) => {
    await page.goto("/portfolio");
    await page.getByRole("button", { name: "Try an example" }).click();
    await page.getByTestId("lt-row").first().waitFor();
    await page.getByLabel("Scheme 2").click();
    await expect(page.getByTestId("fund-picker-panel").locator(`[data-key="${LIC}"]`)).toBeDisabled();
    await page.keyboard.press("Escape");
    await page.getByLabel("Remove row 3").click();
    await expect(page.getByTestId("overlap-row")).toHaveCount(1);
    await expect(page.getByText("₹9.00 L").first()).toBeVisible();
    expect(errors).toEqual([]);
  });
});

test("months skipped because a scheme is not loaded are named (same-month rule)", async ({ page, request, errors }) => {
  await page.goto("/portfolio");
  await page.getByRole("button", { name: "Try an example" }).click();
  await page.getByTestId("lt-row").first().waitFor();
  const api = await (await request.post("/api/lookthrough", { data: { items: EXAMPLE, months: 6 } })).json();
  expect(api.months).not.toContain("2026-07-01"); // ICICI July is not loaded
  await expect(page.getByText(/· no Jul 26/)).toBeVisible();
  expect(errors).toEqual([]);
});

test("sector card covers all your money and matches the API", async ({ page, request, errors }) => {
  await page.goto("/portfolio");
  await page.getByRole("button", { name: "Try an example" }).click();
  await page.getByTestId("lt-row").first().waitFor();
  const api = await (await request.post("/api/lookthrough", { data: { items: EXAMPLE, months: 6 } })).json();
  const total = Object.values(api.sector_mix as Record<string, number>).reduce((a, b) => a + b, 0);
  expect(total).toBeCloseTo(Object.values(api.mix as Record<string, number>).reduce((a, b) => a + b, 0), 3);
  const top = Object.entries(api.sector_mix as Record<string, number>)[0];
  expect(top[0]).toBe("Nifty Bank");
  await expect(page.getByTestId("sector-mix")).toContainText(`${top[1].toFixed(2)}%`);
  await expect(page.getByTestId("sector-mix")).toContainText("Nifty FMCG");
  expect(errors).toEqual([]);
});

test("'Try an example' still works when the scheme list loads slowly (regression: click before load emptied the form)", async ({ page, errors }) => {
  await page.route("**/api/holdings/schemes", async (r) => { await new Promise((f) => setTimeout(f, 1500)); await r.continue(); });
  await page.goto("/portfolio");
  await expect(page.getByRole("button", { name: "Try an example" })).toBeDisabled();
  await page.getByRole("button", { name: "Try an example" }).click();
  await expect(page.getByTestId("lt-results")).toBeVisible();
  await expect(page.getByText("₹10.00 L").first()).toBeVisible();
  expect(errors).toEqual([]);
});
