import { expect, test, LIC } from "./fixtures";

test.describe("Fund picker (NPS + mutual funds by category and fund house)", () => {
  test("tracker: switch to mutual funds, filter by category chip and fund house, open a fund", async ({ page, request, errors }) => {
    const all = await (await request.get("/api/holdings/schemes")).json();
    const mfs = all.filter((f: { universe: string }) => f.universe === "mf");
    expect(new Set(mfs.map((f: { category: string }) => f.category))).toEqual(new Set(["Focused", "LM", "Flexi", "Mid", "Small", "Innovation", "Multi"]));
    await page.goto(`/tracker?scheme=${encodeURIComponent(LIC)}`);
    await page.getByLabel("Scheme").click();
    const panel = page.getByTestId("fund-picker-panel");
    await panel.getByRole("tab", { name: "Mutual funds" }).click();
    for (const c of ["Focused", "LM", "Flexi", "Mid", "Small", "Innovation", "Multi"]) await expect(panel.getByTestId(`cat-filter-${c}`)).toBeVisible();
    await panel.getByTestId("cat-filter-Multi").click();
    const multi = mfs.filter((f: { category: string }) => f.category === "Multi");
    await expect(panel.getByRole("listbox").getByRole("option")).toHaveCount(multi.length);
    await panel.getByLabel("Fund house").selectOption("DSP");
    await expect(panel.getByRole("listbox").getByRole("option")).toHaveCount(1);
    await panel.getByRole("listbox").getByRole("option").first().click();
    await expect(page).toHaveURL(/scheme=MFDSP%3AMulti/);
    await expect(page.locator("tr[data-testid=group-row]", { hasText: "Government securities" })).toBeVisible();
    await expect(page.locator("tr[data-testid=group-row]", { hasText: "Foreign equity & funds" })).toBeVisible();
    await expect(page.locator("tr[data-testid=group-row]", { hasText: "Derivatives" })).toBeVisible();
    await expect(page.getByTestId("grand-total")).toContainText("✓");  // reconciles on the file's own basis
    expect(errors).toEqual([]);
  });

  test("search finds a fund across houses; the chosen fund shows its category chip", async ({ page, errors }) => {
    await page.goto(`/tracker?scheme=${encodeURIComponent(LIC)}`);
    await page.getByLabel("Scheme").click();
    const panel = page.getByTestId("fund-picker-panel");
    await panel.getByRole("tab", { name: "Mutual funds" }).click();
    await panel.getByLabel("Search funds").fill("innovation");
    const n = await panel.getByRole("listbox").getByRole("option").count();
    expect(n).toBeGreaterThan(2);
    for (const t of await panel.getByRole("listbox").getByRole("option").allInnerTexts()) expect(t.toLowerCase()).toContain("innovation");
    await panel.getByRole("listbox").getByRole("option").first().click();
    await expect(page.getByLabel("Scheme").getByTestId("cat-chip")).toHaveText("Innovation");
    expect(errors).toEqual([]);
  });

  test("biggest moves for all mutual funds picks the best-covered month and names who is missing", async ({ page, request, errors }) => {
    const api = await (await request.get("/api/moves?universe=mf&limit=50")).json();
    expect(api.month).not.toBeNull();
    await page.goto("/moves?u=mf");
    await expect(page.locator("table.dt tbody tr").first()).toBeVisible();
    if (api.missing_schemes.length) await expect(page.getByText(/not loaded for this month/)).toBeVisible();
    expect(errors).toEqual([]);
  });
});

test("fund houses without data are shown, with the reason and a download link; quant sorts among the Qs", async ({ page, errors }) => {
  await page.goto("/analytics?v=similar");
  await page.getByLabel("Fund to match").click();
  const panel = page.getByTestId("fund-picker-panel");
  await panel.getByRole("tab", { name: "Mutual funds" }).click();
  const houses = await panel.getByLabel("Fund house").locator("option").allInnerTexts();
  const names = houses.slice(1).map((h) => h.replace(/ \(no data yet\)$/, ""));
  const loaded = names.filter((_, i) => !houses[i + 1].endsWith("(no data yet)"));
  expect(loaded.indexOf("quant")).toBe(loaded.indexOf("Quantum") - 1);  // case-insensitive order
  expect(houses).toContain("Axis (no data yet)");
  await panel.getByLabel("Fund house").selectOption("Axis");
  const w = panel.getByTestId("waiting-house");
  await expect(w).toHaveCount(1);
  await expect(w).toContainText("robots.txt");
  await expect(w.getByRole("link", { name: /Download page/ })).toHaveAttribute("href", /axismf\.com/);
  expect(errors).toEqual([]);
});
