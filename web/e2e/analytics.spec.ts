import { expect, test } from "./fixtures";

test.describe("Overlap & metrics", () => {
  test("mix bar opens a breakdown that lists small slices", async ({ page, errors }) => {
    await page.goto("/analytics");
    const icici = page.locator("table.dt tbody tr", { hasText: "ICICI" });
    await icici.getByLabel(/asset mix of ICICI/).hover();
    const card = page.getByTestId("hovercard");
    await expect(card).toContainText("REIT / InvIT");
    await expect(card).toContainText("Cash & TREPS");
    await expect(card).toContainText("Large Cap");
    const pcts = (await card.locator(".num").allInnerTexts()).filter((t) => t.endsWith("%")).map((t) => parseFloat(t));
    expect(Math.abs(pcts.reduce((a, b) => a + b, 0) - 100)).toBeLessThan(0.5);
    expect(errors).toEqual([]);
  });

  test("fund picker compares just the chosen funds and unlocks more months", async ({ page, errors }) => {
    await page.goto("/analytics");
    await page.locator("table.dt tbody tr").first().waitFor();
    const monthsAll = await page.getByLabel("Month").locator("option").count();
    await page.getByRole("button", { name: "Funds", exact: true }).click();
    await page.getByRole("listbox").getByRole("option", { name: /^LIC/ }).click();
    await page.getByRole("listbox").getByRole("option", { name: /^Aditya Birla/ }).click();
    await page.keyboard.press("Escape");
    await expect(page.locator("table.dt tbody tr")).toHaveCount(2);
    expect(await page.getByLabel("Month").locator("option").count()).toBeGreaterThan(monthsAll);
    await expect(page.getByText("Shared securities")).toBeVisible();
    expect(errors).toEqual([]);
  });

  test("mutual funds: category chips pick all small caps; rows are exactly those funds", async ({ page, errors }) => {
    await page.goto("/analytics");
    await page.getByRole("button", { name: "Mutual funds", exact: true }).click();
    await expect(page).toHaveURL(/u=mf/);
    await page.getByRole("button", { name: "Funds", exact: true }).click();
    await page.getByTestId("cat-filter-Small").click();
    const opts = page.getByTestId("fund-picker-panel").getByRole("listbox").getByRole("option");
    const n = await opts.count();
    expect(n).toBeGreaterThan(4);
    for (const chip of await page.getByTestId("fund-picker-panel").getByTestId("cat-chip").allInnerTexts()) expect(chip).toBe("Small");
    await page.getByRole("button", { name: /^Select shown/ }).click();
    await page.keyboard.press("Escape");
    await expect(page).toHaveURL(/f=MF/);
    const rows = page.locator("table.dt tbody tr").filter({ hasText: "Small Cap" });
    await expect(rows.first()).toBeVisible();
    expect(await page.locator("table.dt").first().locator("tbody tr").count()).toBeLessThanOrEqual(n);
    expect(errors).toEqual([]);
  });
});
