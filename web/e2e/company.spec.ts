import { expect, test, LIC, checkCarets } from "./fixtures";

const HDFC_BANK = "INE040A01034";

test.describe("Company holders", () => {
  test("landing lists the most widely held companies; clicking one opens it", async ({ page, errors }) => {
    await page.goto("/company");
    const rows = page.getByTestId("top-company");
    await expect(rows).toHaveCount(25);
    const name = (await rows.first().locator("td").first().innerText()).trim();
    await rows.first().click();
    await expect(page).toHaveURL(/id=\d+/);
    await expect(page.getByTestId("company-name")).toHaveText(name);
    expect(errors).toEqual([]);
  });

  test("search by name with the keyboard; holders and totals match the API", async ({ page, request, errors }) => {
    await page.goto("/company");
    await page.getByLabel("Search company").fill("hdfc bank");
    await expect(page.locator("#company-hits li").first()).toContainText(HDFC_BANK);
    await page.getByLabel("Search company").press("Enter");
    await expect(page.getByTestId("company-name")).toHaveText("HDFC BANK LIMITED");
    const id = new URL(page.url()).searchParams.get("id");
    const api = await (await request.get(`/api/company/${id}?months=4`)).json();
    await expect(page.getByTestId("holder-row")).toHaveCount(api.schemes.length);
    expect(api.schemes.length).toBeGreaterThan(3);
    // like-for-like row shows the API's shares for each month (Indian grouping by default)
    const lfl = await page.getByTestId("lfl-row").locator("td[data-testid=month-cell]").evaluateAll((tds) => tds.map((td) => Number(td.getAttribute("data-q"))));
    expect(lfl).toEqual(api.months.map((m: string) => api.like_for_like[m].shares));
    // fund not loaded in every month is marked
    const partial = api.schemes.filter((s: { in_every_month: boolean }) => !s.in_every_month).length;
    await expect(page.getByTestId("holder-row").filter({ hasText: "◦" })).toHaveCount(partial);
    expect(errors).toEqual([]);
  });

  test("every caret agrees with the share counts, month to month", async ({ page, errors }) => {
    await page.goto("/company");
    await page.getByLabel("Search company").fill("hdfc bank");
    await expect(page.locator("#company-hits li").first()).toContainText(HDFC_BANK);
    await page.getByLabel("Search company").press("Enter");
    await page.getByTestId("holder-row").first().waitFor();
    const h = await checkCarets(page.getByTestId("holder-row"), false);
    const t = await checkCarets(page.getByTestId("lfl-row"), false);
    expect(h.up + h.down + t.up + t.down).toBeGreaterThan(3); // not a vacuous pass
    expect(errors).toEqual([]);
  });

  test("months selector widens the window; fund link opens the tracker", async ({ page, errors }) => {
    await page.goto("/company");
    await page.getByTestId("top-company").first().click();
    await page.getByTestId("holder-row").first().waitFor();
    const before = await page.locator("[data-testid=totals-table] thead th").count();
    await page.getByLabel("Months shown").selectOption("6");
    await expect(page.locator("[data-testid=totals-table] thead th")).toHaveCount(before + 2);
    await expect(page).toHaveURL(/m=6/);
    const licRow = page.getByTestId("holder-row").filter({ hasText: "LIC" }).first();
    await licRow.getByRole("link", { name: "LIC" }).click();
    await expect(page).toHaveURL(new RegExp(`/tracker\\?scheme=${encodeURIComponent(LIC).replace(/[()]/g, "\\$&")}`));
    expect(errors).toEqual([]);
  });

  test("mutual-fund universe is kept separate", async ({ page, request, errors }) => {
    await page.goto("/company?u=mf");
    await expect(page.getByTestId("top-company").first()).toBeVisible();
    const mf = await (await request.get("/api/company/search?universe=mf&limit=25")).json();
    await expect(page.getByTestId("top-company").first()).toContainText(mf[0].name);
    await page.getByTestId("top-company").first().click();
    await page.getByTestId("holder-row").first().waitFor();
    const funds = await page.getByTestId("holder-row").locator("td:first-child").allInnerTexts();
    expect(funds.every((f) => !/SCHEME E/.test(f))).toBeTruthy();
    expect(errors).toEqual([]);
  });
});

test("company header names its Nifty sector and how it was assigned", async ({ page, errors }) => {
  await page.goto("/company");
  await page.getByLabel("Search company").fill("kotak mahindra bank");
  await expect(page.locator("#company-hits li").first()).toContainText("INE237A01036");
  await page.getByLabel("Search company").press("Enter");
  await expect(page.getByTestId("company-sector")).toContainText("Nifty Bank");
  await expect(page.getByTestId("company-sector")).toContainText("constituent of Nifty");
  expect(errors).toEqual([]);
});
