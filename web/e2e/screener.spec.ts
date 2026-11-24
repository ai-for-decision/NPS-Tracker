import { expect, test } from "./fixtures";

test.describe("Screener", () => {
  test("loads plans and shows the data date", async ({ page, errors }) => {
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Screener" })).toBeVisible();
    await expect(page.getByText(/Data as of/)).toBeVisible();
    await expect(page.locator("table.dt tbody tr").first()).toBeVisible();
    expect(await page.locator("table.dt tbody tr").count()).toBeGreaterThan(100);
    expect(errors).toEqual([]);
  });

  test("fund-manager filter narrows rows, pill removes it", async ({ page, errors }) => {
    await page.goto("/");
    await page.locator("table.dt tbody tr").first().waitFor();
    const all = await page.locator("table.dt tbody tr").count();
    await page.getByRole("button", { name: /Fund manager:/ }).click();
    await page.locator(".pop label").filter({ hasText: /^LIC/ }).first().click();
    await page.keyboard.press("Escape");
    await expect(page).toHaveURL(/pf=PFM003/);
    const names = await page.locator("table.dt tbody tr td:first-child").allInnerTexts();
    expect(names.length).toBeGreaterThan(5);
    expect(names.every((n) => n.startsWith("LIC"))).toBeTruthy();
    await page.getByRole("button", { name: "Remove filter" }).first().click();
    await expect(page.locator("table.dt tbody tr")).toHaveCount(all);
    expect(errors).toEqual([]);
  });

  test("columns menu hides a period and saved views round-trip", async ({ page, errors }) => {
    await page.goto("/");
    await page.locator("table.dt tbody tr").first().waitFor();
    await expect(page.locator("table.dt thead th", { hasText: /^1D/ })).toHaveCount(1);
    await page.getByRole("button", { name: "Columns ▾" }).click();
    await page.locator(".pop label").filter({ hasText: /^1D$/ }).click();
    await page.keyboard.press("Escape");
    await expect(page.locator("table.dt thead th", { hasText: /^1D/ })).toHaveCount(0);
    await expect(page).toHaveURL(/cols=/);

    const name = `e2e view ${Date.now()}`;
    await page.getByRole("button", { name: "Saved views ▾" }).click();
    await page.getByPlaceholder("Name this view").fill(name);
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.locator(".pop").getByText(name)).toBeVisible();
    await page.getByRole("button", { name: `Delete ${name}` }).click();
    await expect(page.locator(".pop").getByText(name)).toHaveCount(0);
    expect(errors).toEqual([]);
  });

  test("dark theme toggles and persists", async ({ page, errors }) => {
    await page.goto("/");
    const html = page.locator("html");
    const wasDark = (await html.getAttribute("class"))?.includes("dark") ?? false;
    await page.getByRole("button", { name: wasDark ? "Switch to light theme" : "Switch to dark theme" }).click();
    await expect(html).toHaveClass(wasDark ? /^(?!.*dark)/ : /dark/);
    await page.reload();
    await expect(html).toHaveClass(wasDark ? /^(?!.*dark)/ : /dark/);
    await page.getByRole("button", { name: wasDark ? "Switch to dark theme" : "Switch to light theme" }).click();
    expect(errors).toEqual([]);
  });
});
