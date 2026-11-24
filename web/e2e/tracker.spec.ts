import { expect, test, LIC, KOTAK, rowsOf, checkCarets } from "./fixtures";

const url = (q: string) => `/tracker?scheme=${encodeURIComponent(LIC)}${q}`;
const pct = (s: string) => parseFloat(s.replace(/[^0-9.\-]/g, ""));

test.describe("Holdings tracker", () => {
  test("groups holdings by category with subtotals; totals reconcile", async ({ page, errors }) => {
    await page.goto(url(""));
    await rowsOf(page).first().waitFor();
    const groups = await page.locator("tr[data-testid=group-row]").allInnerTexts();
    expect(groups.some((g) => g.includes("Equity"))).toBeTruthy();
    expect(groups.some((g) => g.includes("Liquid & overnight funds"))).toBeTruthy();
    expect(groups.some((g) => g.includes("Cash, TREPS & NCA"))).toBeTruthy();
    await expect(page.getByTestId("grand-total")).toContainText("✓");
    expect(errors).toEqual([]);
  });

  test("collapsing a category hides its rows; expand all restores", async ({ page, errors }) => {
    await page.goto(url(""));
    await rowsOf(page).first().waitFor();
    const before = await rowsOf(page).count();
    await page.locator("tr[data-testid=group-row]", { hasText: "Equity" }).first().click();
    const after = await rowsOf(page).count();
    expect(after).toBeLessThan(before - 50);
    await page.getByRole("button", { name: "Expand all" }).click();
    await expect(rowsOf(page)).toHaveCount(before);
    expect(errors).toEqual([]);
  });

  test("month headers show AUM and NAV return, with a fund summary card", async ({ page, errors }) => {
    await page.goto(url(""));
    await rowsOf(page).first().waitFor();
    const head = page.locator("th[data-testid^=month-head-]").last();
    await expect(head).toContainText("₹");
    await expect(head.locator("[data-testid^=nav-return-]")).toHaveText(/%$/);
    await head.getByLabel(/Fund summary for/).hover();
    const card = page.getByTestId("hovercard");
    await expect(card).toContainText("AUM change");
    await expect(card).toContainText("Fund NAV return");
    await expect(card).toContainText("Bought");
    expect(errors).toEqual([]);
  });

  test("clicking a month header sorts by that month's weight (flat list)", async ({ page, errors }) => {
    await page.goto(url("&layout=flat"));
    await rowsOf(page).first().waitFor();
    const head = page.locator("th[data-testid^=month-head-]").nth(1);
    const id = await head.getAttribute("data-testid");
    await head.locator("div").first().click();
    await expect(page).toHaveURL(new RegExp(`sort=m%3A${id!.slice("month-head-".length)}.desc`));
    const col = await page.locator("table.dt thead th").evaluateAll((ths, id) => ths.findIndex((t) => t.getAttribute("data-testid") === id), id);
    const vals = await rowsOf(page).evaluateAll((trs, col) => trs.slice(0, 15).map((tr) => (tr.children[col] as HTMLElement).innerText.split("\n")[0]), col);
    const nums = vals.map(pct).filter((x) => !Number.isNaN(x));
    expect(nums.length).toBeGreaterThan(10);  // guard: we really read the month's weight column
    expect(nums[0]).toBeGreaterThan(3);       // the top holding is a large weight, not a blank
    for (let i = 1; i < nums.length; i++) expect(nums[i]).toBeLessThanOrEqual(nums[i - 1]);
    expect(errors).toEqual([]);
  });

  test("latest-changes weight trend shows each month's weight", async ({ page, errors }) => {
    await page.goto(url("&view=compact"));
    await rowsOf(page).first().waitFor();
    const trend = rowsOf(page).first().getByTestId("weight-trend");
    await expect(trend).toContainText(/[A-Z][a-z]{2} \d{2}/);
    await trend.hover();
    const card = page.getByTestId("hovercard");
    await expect(card).toContainText("Weight (% of AUM) by month");
    expect(await card.getByText(/^[A-Z][a-z]{2,3} \d{2}$/).count()).toBeGreaterThanOrEqual(2);
    await expect(card).toContainText("%");
    expect(errors).toEqual([]);
  });

  test("holding popup shows numbers and the source file row", async ({ page, errors }) => {
    await page.goto(url(""));
    await rowsOf(page).first().waitFor();
    await rowsOf(page).first().locator("td").first().locator("span.font-medium").hover();
    await expect(page.getByRole("dialog")).toContainText("Flow ₹ (money traded)");
    await expect(page.getByRole("dialog")).toContainText(/Source: lic file, sheet .*row \d+/);
    expect(errors).toEqual([]);
  });

  test("Kotak shows gold & silver ETFs as their own category", async ({ page, errors }) => {
    await page.goto(`/tracker?scheme=${encodeURIComponent(KOTAK)}`);
    await rowsOf(page).first().waitFor();
    await expect(page.locator("tr[data-testid=group-row]", { hasText: "Gold & silver ETFs" })).toHaveCount(1);
    expect(errors).toEqual([]);
  });

  test("status filter and search narrow the list", async ({ page, errors }) => {
    await page.goto(url("&st=TRIM"));
    await rowsOf(page).first().waitFor();
    const statuses = await rowsOf(page).locator("td:last-child").allInnerTexts();
    expect(statuses.length).toBeGreaterThan(0);
    expect(statuses.every((s) => s.trim() === "TRIM")).toBeTruthy();
    await page.goto(url(""));
    await rowsOf(page).first().waitFor();
    await page.getByLabel("Find a holding").fill("HDFC BANK");
    await expect(rowsOf(page)).toHaveCount(1);
    expect(errors).toEqual([]);
  });
});

test.describe("Tracker carets", () => {
  test("wide view: every ▲/▼ agrees with the share counts month to month", async ({ page, errors }) => {
    await page.goto(url("&layout=flat"));
    await rowsOf(page).first().waitFor();
    const c = await checkCarets(rowsOf(page), true);
    expect(c.up).toBeGreaterThan(3); // LIC adds to some holdings most months
    expect(errors).toEqual([]);
  });
});

test.describe("Tracker default sort and sector layout", () => {
  /** Walk the table body in order: which group header each holding sits under. */
  const grouped = (page: import("@playwright/test").Page) => page.locator("table.dt tbody tr").evaluateAll((trs) => {
    const out: { group: string; name: string; basis: string; w: number }[] = [];
    let g = "";
    for (const tr of trs) {
      if (tr.getAttribute("data-testid") === "group-row") { g = (tr.querySelector("td")?.innerText ?? "").replace(/^[▾▸]\s*/, "").split("\n")[0].trim(); continue; }
      if (tr.getAttribute("data-testid") !== "holding-row") continue;
      const cells = tr.querySelectorAll("td[data-testid=month-cell]");
      const last = cells[cells.length - 1] as HTMLElement | undefined;
      out.push({ group: g, name: (tr.querySelector("td") as HTMLElement).innerText, basis: tr.querySelector("[data-testid=sector-basis]")?.textContent ?? "",
                 w: last ? parseFloat(last.innerText.split("\n")[0]) || 0 : 0 });
    }
    return out;
  });

  test("opens sorted by the latest month's weight, largest first", async ({ page, errors }) => {
    await page.goto(url("&layout=flat"));
    await rowsOf(page).first().waitFor();
    expect(new URL(page.url()).searchParams.get("sort")).toBeNull();
    await expect(page.getByText(/weight, largest first/)).toBeVisible();
    const w = (await grouped(page)).map((r) => r.w);
    expect(w.length).toBeGreaterThan(50);
    expect(w[0]).toBeGreaterThan(3);
    for (let i = 1; i < w.length; i++) expect(w[i]).toBeLessThanOrEqual(w[i - 1]);
    // clicking the latest month reverses; clicking again returns to the default (and drops the URL param)
    const latest = page.locator("th[data-testid^=month-head-]").last();
    await latest.locator("div").first().click();
    await expect(page).toHaveURL(/sort=m%3A.*\.asc/);
    await latest.locator("div").first().click();
    await expect(page).not.toHaveURL(/sort=/);
    expect(errors).toEqual([]);
  });

  test("by sector: Kotak and Axis under Nifty Bank, Hindustan Unilever under Nifty FMCG, basis shown", async ({ page, errors }) => {
    await page.goto(url("&layout=sector"));
    await rowsOf(page).first().waitFor();
    const rows = await grouped(page);
    const find = (re: RegExp) => rows.find((r) => re.test(r.name));
    expect(find(/KOTAK MAHINDRA BANK/i)?.group).toBe("Nifty Bank");
    expect(find(/AXIS BANK/i)?.group).toBe("Nifty Bank");
    expect(find(/KOTAK MAHINDRA BANK/i)?.basis).toMatch(/^in Nifty (Private )?Bank/);
    expect(find(/HINDUSTAN UNILEVER/i)?.group).toBe("Nifty FMCG");
    // a constituent per DSP's Nifty FMCG ETF holdings (or, without that list, by SEBI industry)
    expect(find(/HINDUSTAN UNILEVER/i)?.basis).toMatch(/^(in Nifty FMCG|by industry: Diversified FMCG)$/);
    expect(find(/INFOSYS/i)?.group).toBe("Nifty IT");
    // non-equity lines keep their own groups
    expect(rows.filter((r) => /TREPS/i.test(r.name)).every((r) => r.group === "Cash, TREPS & NCA")).toBeTruthy();
    // within each sector, holdings run largest first (latest month)
    const bySector = new Map<string, number[]>();
    rows.forEach((r) => bySector.set(r.group, [...(bySector.get(r.group) ?? []), r.w]));
    for (const [, ws] of bySector) for (let i = 1; i < ws.length; i++) expect(ws[i]).toBeLessThanOrEqual(ws[i - 1]);
    expect(bySector.size).toBeGreaterThan(10);
    await expect(page.locator("tr[data-testid=group-row]", { hasText: "Nifty Bank" })).toContainText("in the index");
    await expect(page.locator("tr[data-testid=group-row]", { hasText: "Capital Goods" })).toContainText("no Nifty sector index");
    await expect(page.locator("tr[data-testid=group-row]", { hasText: "Nifty Energy" })).toContainText("index list not available");
    await expect(page.getByTestId("grand-total")).toContainText("✓");
    expect(errors).toEqual([]);
  });

  test("sector subtotals add up to the fund total", async ({ page, request, errors }) => {
    await page.goto(url("&layout=sector"));
    await rowsOf(page).first().waitFor();
    const t = await (await request.get(`/api/tracker?scheme=${encodeURIComponent(LIC)}&months=4`)).json();
    const m = t.latest;
    const sum = Object.values(t.sector_totals as Record<string, Record<string, { w: number }>>).reduce((a, v) => a + (v[m]?.w ?? 0), 0);
    expect(sum).toBeCloseTo(t.grand[m].w, 4);
    const subs = await page.locator("tr[data-testid=group-row]").evaluateAll((trs) => trs.map((tr) => {
      const tds = tr.querySelectorAll("td"); return parseFloat((tds[tds.length - 3] as HTMLElement).innerText);
    }));
    expect(subs.reduce((a, b) => a + b, 0)).toBeCloseTo(t.grand[m].w, 0);
    expect(errors).toEqual([]);
  });

  test("sector filter keeps only that sector; layout switch has three options", async ({ page, errors }) => {
    await page.goto(url(""));
    await rowsOf(page).first().waitFor();
    for (const l of ["Consolidated", "By category", "By sector"]) await expect(page.getByRole("button", { name: l, exact: true })).toBeVisible();
    await page.getByRole("button", { name: /^Sector:/ }).click();
    await page.getByRole("checkbox", { name: /Nifty Bank/ }).click();
    await expect(page).toHaveURL(/sec=Nifty(\+|%20)Bank/);
    await expect(page.getByRole("checkbox", { name: /Nifty Bank/ })).toBeChecked();
    await page.keyboard.press("Escape");
    await page.getByRole("button", { name: "By sector", exact: true }).click();
    await expect(page).toHaveURL(/layout=sector/);
    const rows = await grouped(page);
    expect(rows.length).toBeGreaterThan(3);
    expect(rows.every((r) => r.group === "Nifty Bank")).toBeTruthy();
    expect(errors).toEqual([]);
  });
});
