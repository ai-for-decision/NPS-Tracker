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
    await page.getByRole("button", { name: /Funds:/ }).click();
    await page.locator(".pop label").filter({ hasText: /^LIC/ }).click();
    await page.locator(".pop label").filter({ hasText: /^Aditya Birla/ }).click();
    await page.keyboard.press("Escape");
    await expect(page.locator("table.dt tbody tr")).toHaveCount(2);
    expect(await page.getByLabel("Month").locator("option").count()).toBeGreaterThan(monthsAll);
    await expect(page.getByText("Shared securities")).toBeVisible();
    expect(errors).toEqual([]);
  });

  test("switching to small-cap mutual funds works", async ({ page, errors }) => {
    await page.goto("/analytics");
    await page.getByRole("button", { name: "Small-cap MFs (demo)" }).click();
    await expect(page.locator("table.dt tbody tr", { hasText: "Nippon India" })).toHaveCount(1);
    expect(errors).toEqual([]);
  });
});
