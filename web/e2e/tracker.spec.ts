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
