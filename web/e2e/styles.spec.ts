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

// Card editor and brand kit: read-only (nothing is saved).
test.describe("card editor", () => {
  test("edits preview live, numbers are refused, and nothing is saved until Save", async ({ page }) => {
    await page.goto("/content/styles");
    await page.getByRole("button", { name: "✎ Edit cards" }).click();
    const ed = page.getByRole("dialog", { name: "Edit cards" });
    await expect(ed.getByRole("navigation", { name: "Cards in this post" })).toBeVisible();
    await expect(ed.getByText("🔒 Locked: from the fund disclosures")).toHaveCount(0);  // title card has no numbers
    const title = ed.getByLabel("Title", { exact: true });
    await title.fill("Up 12.5% this month");
    await expect(ed.getByRole("alert")).toContainText("12.5%");
    await expect(ed.getByRole("button", { name: "Save edits" })).toBeEnabled();
    await title.fill("Multi-asset funds in October");
    await expect(ed.getByRole("alert")).toHaveCount(0);
    const preview = ed.getByRole("img", { name: /Preview of the selected card/ });
    await expect.poll(() => preview.evaluate((i: HTMLImageElement) => i.complete && i.naturalWidth), { timeout: 30_000 }).toBe(540);
    await ed.getByRole("navigation", { name: "Cards in this post" }).getByRole("button").nth(1).click();
    await expect(ed.getByText("🔒 Locked: from the fund disclosures")).toBeVisible();
    await ed.getByRole("button", { name: "Undo changes" }).click();
    await expect(ed.getByRole("button", { name: "Save edits" })).toBeDisabled();
    await ed.getByRole("button", { name: "Close the editor" }).click();
    await expect(page.getByRole("dialog", { name: "Edit cards" })).toHaveCount(0);
  });

  test("sizes change the previews and the brand kit opens", async ({ page }) => {
    await page.goto("/content/styles?size=story");
    const first = page.getByRole("button", { name: "Preview the Midnight style" }).locator("img").first();
    await expect.poll(() => first.evaluate((i: HTMLImageElement) => i.complete && i.naturalHeight), { timeout: 30_000 }).toBe(480);
    await page.getByRole("button", { name: "Edit brand kit" }).click();
    await expect(page.getByLabel("Brand kit").getByPlaceholder("@yourchannel")).toBeVisible();
    await expect(page.getByRole("button", { name: "Save brand kit" })).toBeDisabled();
  });
});
