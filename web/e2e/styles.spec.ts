import { expect, test } from "@playwright/test";

// Post styles page: read-only except one check that is undone (the default style is put back).
test.describe("post styles", () => {
  test("is linked from the Content studio and shows every style with previews", async ({ page }) => {
    await page.goto("/content");
    await page.getByRole("link", { name: /Post styles/ }).click();
    await expect(page.getByRole("heading", { name: "Post styles" })).toBeVisible();
    const api = await (await page.request.get("/api/annotate/styles")).json();
    await expect(page.getByRole("list", { name: "Styles" }).getByRole("listitem")).toHaveCount(api.styles.length);
    const first = page.getByRole("button", { name: `Preview the ${api.styles[0].name} style` }).locator("img").first();
    await expect.poll(() => first.evaluate((i: HTMLImageElement) => i.complete && i.naturalWidth), { timeout: 30_000 }).toBe(270);
  });

  test("the viewer moves between cards with the keyboard and switches style on the same card", async ({ page }) => {
    await page.goto("/content/styles");
    await page.getByRole("button", { name: "Preview the Neon night style" }).click();
    const dialog = page.getByRole("dialog", { name: "Neon night style preview" });
    await expect(dialog).toBeVisible();
    const card = await dialog.getByText(/Card \d+ of \d+/).textContent();
    const n = Number(card!.match(/Card (\d+)/)![1]);
    await page.keyboard.press("ArrowRight");
    await expect(dialog.getByText(new RegExp(`Card ${n + 1} of`))).toBeVisible();
    await dialog.getByRole("button", { name: new RegExp(`Show card ${n + 1} in Pencil sketch`) }).click();
    await expect(page.getByRole("dialog", { name: "Pencil sketch style preview" })).toBeVisible();
    await expect(page).toHaveURL(/style=pencil/);
    const big = page.getByRole("dialog").locator('img[width="1080"]');
    await expect.poll(() => big.evaluate((i: HTMLImageElement) => i.complete && i.naturalWidth), { timeout: 30_000 }).toBe(1080);
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);
  });

  test("choosing the style for the morning drafts saves it", async ({ page }) => {
    const before = (await (await page.request.get("/api/annotate/styles")).json()).default;
    await page.goto("/content/styles");
    const item = page.getByRole("listitem").filter({ has: page.getByRole("heading", { name: "Confetti" }) });
    await item.getByRole("button", { name: "Use for drafts" }).click();
    await expect(item.getByRole("button", { name: "✓ Used for drafts" })).toHaveAttribute("aria-pressed", "true");
    expect((await (await page.request.get("/api/annotate/styles")).json()).default).toBe("confetti");
    await page.request.put("/api/annotate/styles/default", { data: { style: before } });
  });
});
