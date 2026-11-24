import { expect, test } from "./fixtures";

test.describe("Biggest moves", () => {
  test("sells filter shows only money out", async ({ page, errors }) => {
    await page.goto("/moves?dir=sells");
    await page.locator("table.dt tbody tr").first().waitFor();
    const flows = await page.locator("table.dt tbody tr td:nth-child(4)").allInnerTexts();
    expect(flows.length).toBeGreaterThan(5);
    expect(flows.every((f) => f.trim().startsWith("−"))).toBeTruthy();
    expect(errors).toEqual([]);
  });

  test("fund picker limits rows to the chosen fund", async ({ page, errors }) => {
    await page.goto("/moves");
    await page.locator("table.dt tbody tr").first().waitFor();
    await page.getByRole("button", { name: "Funds", exact: true }).click();
    await page.getByRole("listbox").getByRole("option", { name: /^DSP/ }).click();
    await page.keyboard.press("Escape");
    await expect(page).toHaveURL(/f=PFM014/);
    await expect(page.locator("table.dt tbody tr td:nth-child(3)").first()).toHaveText("DSP");
    const funds = await page.locator("table.dt tbody tr td:nth-child(3)").allInnerTexts();
    expect(funds.every((f) => f.trim() === "DSP")).toBeTruthy();
    expect(errors).toEqual([]);
  });

  test("minimum size filter is respected", async ({ page, errors }) => {
    await page.goto("/moves?min=20");
    await page.locator("table.dt tbody tr").first().waitFor();
    const flows = await page.locator("table.dt tbody tr td:nth-child(4)").allInnerTexts();
    // values are shown in crore by default (L / Cr): every one must be at least ₹20 Cr
    expect(flows.every((f) => f.includes("Cr") && parseFloat(f.replace(/[^0-9.]/g, "")) >= 20)).toBeTruthy();
    expect(errors).toEqual([]);
  });
});
