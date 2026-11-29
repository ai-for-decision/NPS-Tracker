import { expect, test } from "@playwright/test";

// Content studio: read-only checks (no "Make content" click, so reports/content is never changed by tests).
test.describe("content studio", () => {
  test("is in the main menu and offers categories and months that have data", async ({ page }) => {
    await page.goto("/");
    await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Content studio" }).click();
    await expect(page.getByRole("heading", { name: "Content studio" })).toBeVisible();
    const api = await (await page.request.get("/api/content/options")).json();
    const cats = page.getByRole("group", { name: "Fund category" }).getByRole("button");
    await expect(cats).toHaveCount(api.categories.length);
    const multi = api.categories.find((c: { code: string }) => c.code === "Multi");
    await expect(page.getByLabel("Data month").locator("option")).toHaveCount(multi.months.length);
  });

  test("the October example fills the form and counts its timestamps", async ({ page }) => {
    await page.goto("/content");
    await page.getByRole("button", { name: "Try the October example" }).click();
    await expect(page.getByLabel("Transcript", { exact: true })).toHaveValue(/^0:01 1 second\nHello, welcome to the MMR/);
    await expect(page.getByText(/\d+ timestamp lines found/)).toBeVisible();
    await expect(page.getByPlaceholder("e.g. Small Cap November 2026")).toHaveValue("Multi Asset October 2026");
    await expect(page.getByRole("button", { name: "Make content" })).toBeEnabled();
  });

  test("the word list opens with its sections and Save stays off until something changes", async ({ page }) => {
    await page.goto("/content?view=words");
    await expect(page.getByLabel("Word list")).toHaveValue(/corrections:/);
    await expect(page.getByRole("button", { name: "Save" })).toBeDisabled();
  });
});
