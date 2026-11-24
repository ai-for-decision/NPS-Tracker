import { expect, test } from "./fixtures";

type Fund = { scheme_key: string; universe: string; category: string; pf: string };

test.describe("Overlap & metrics: compare a basket", () => {
  test("empty state offers presets; 'All NPS E Tier I' fills the basket, heatmap and insights", async ({ page, request, errors }) => {
    const funds: Fund[] = await (await request.get("/api/holdings/schemes")).json();
    const nps = funds.filter((f) => f.universe === "nps");
    await page.goto("/analytics");
    await expect(page.getByTestId("presets").getByRole("button")).not.toHaveCount(0);
    await page.getByTestId("presets").getByRole("button", { name: /All NPS E Tier I/ }).click();
    await expect(page.getByTestId("basket-chip")).toHaveCount(nps.length);
    const rows = page.getByTestId("heatmap").locator("tbody tr");
    await expect(rows).toHaveCount(nps.length);
    await expect(page.getByTestId("heat-cell")).toHaveCount(nps.length * (nps.length - 1));
    await expect(page.getByTestId("insights")).toContainText("Average overlap");
    // every row is labelled at scheme level and no two labels repeat
    const labels = await rows.locator("th").allInnerTexts();
    expect(new Set(labels).size).toBe(labels.length);
    expect(errors).toEqual([]);
  });

  test("the pair panel shows exactly the overlap of the clicked square", async ({ page, request, errors }) => {
    await page.goto("/analytics");
    await page.getByTestId("presets").getByRole("button", { name: /Largest Flexi funds/ }).click();
    const cell = page.getByTestId("heat-cell").nth(3);
    const label = await cell.getAttribute("aria-label");
    const pct = parseFloat(label!.match(/([\d.]+)% overlap/)![1]);
    await cell.click();
    await expect(page).toHaveURL(/p=/);
    await expect(page.getByTestId("pair-overlap")).toHaveText(`${pct.toFixed(1)}%`);
    // and it matches the API for that pair and month
    const url = new URL(page.url());
    const [a, b] = url.searchParams.get("p")!.split("|");
    const month = await page.locator("select[aria-label=Month]").inputValue();
    const api = await (await request.get(`/api/overlap?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}&month=${month}`)).json();
    expect(api.overlap_w).toBeCloseTo(pct, 1);
    expect(errors).toEqual([]);
  });

  test("pairs list is sorted, removing a fund shrinks the heatmap, NPS and MF mix", async ({ page, errors }) => {
    await page.goto("/analytics");
    await page.getByTestId("presets").getByRole("button", { name: /Largest Small funds/ }).click();
    await page.getByTestId("pair-list").locator("button").first().waitFor();
    const before = await page.getByTestId("basket-chip").count();
    expect(before).toBeGreaterThan(2);
    const vals = (await page.getByTestId("pair-list").locator("button .num").allInnerTexts()).map(parseFloat);
    expect(vals.length).toBe((before * (before - 1)) / 2);
    expect([...vals].sort((x, y) => y - x)).toEqual(vals);
    await page.getByTestId("basket-chip").first().getByRole("button").click();
    await expect(page.getByTestId("basket-chip")).toHaveCount(before - 1);
    await expect(page.getByTestId("heatmap").locator("tbody tr")).toHaveCount(before - 1);
    // add an NPS fund to a mutual-fund basket
    await page.getByRole("button", { name: "Add funds" }).click();
    const panel = page.getByTestId("fund-picker-panel");
    await panel.getByRole("tab", { name: "NPS pension funds" }).click();
    await panel.getByRole("listbox").getByRole("option").first().click();
    await page.keyboard.press("Escape");
    await expect(page.getByTestId("basket-chip")).toHaveCount(before);
    await expect(page.getByTestId("heatmap").locator("tbody tr")).toHaveCount(before);
    expect(errors).toEqual([]);
  });
});

test.describe("Overlap & metrics: find similar funds", () => {
  test("ranks every fund by overlap; same-category filter; compare link opens the pair", async ({ page, request, errors }) => {
    const target = "MFNIPPON:Small Cap Fund";
    await page.goto(`/analytics?v=similar&s=${encodeURIComponent(target)}`);
    const rows = page.getByTestId("similar-row");
    await rows.first().waitFor();
    const api = await (await request.get(`/api/overlap/similar?scheme=${encodeURIComponent(target)}`)).json();
    await expect(rows).toHaveCount(api.rows.length);
    const vals = (await rows.locator("td:nth-child(3) .num").allInnerTexts()).map(parseFloat);
    expect([...vals].sort((x, y) => y - x)).toEqual(vals);
    await page.getByRole("button", { name: "Same category", exact: true }).click();
    await expect(page).toHaveURL(/scope=cat/);
    await expect.poll(async () => (await rows.getByTestId("cat-chip").allInnerTexts()).every((c) => c === "Small")).toBeTruthy();
    const chips = await rows.getByTestId("cat-chip").allInnerTexts();
    expect(chips.length).toBeGreaterThan(3);
    expect(chips.every((c) => c === "Small")).toBeTruthy();
    await rows.first().getByRole("link", { name: /Compare/ }).click();
    await expect(page).toHaveURL(/f=.*p=/);
    await expect(page.getByTestId("basket-chip")).toHaveCount(2);
    await expect(page.getByTestId("pair-overlap")).toHaveText(`${vals[0].toFixed(1)}%`);
    expect(errors).toEqual([]);
  });
});

test.describe("Overlap & metrics: all fund metrics", () => {
  test("category chip and fund-house filters; sort; mix breakdown adds to 100", async ({ page, errors }) => {
    await page.goto("/analytics?v=metrics");
    const rows = page.getByTestId("metrics-row");
    await rows.first().waitFor();
    const all = await rows.count();
    await page.getByTestId("metrics-cat-Mid").click();
    await expect(page).toHaveURL(/cat=Mid/);
    const chips = await rows.getByTestId("cat-chip").allInnerTexts();
    expect(chips.length).toBeLessThan(all);
    expect(chips.every((c) => c === "Mid")).toBeTruthy();
    await page.getByRole("columnheader", { name: /HHI/ }).click();
    await expect(page).toHaveURL(/sort=hhi/);
    await expect.poll(async () => { const v = (await rows.locator("td:nth-child(5)").allInnerTexts()).map(Number); return v.every((x, i) => i === 0 || x <= v[i - 1]); }).toBeTruthy();
    const hhi = (await rows.locator("td:nth-child(5)").allInnerTexts()).map(Number);
    expect([...hhi].sort((x, y) => y - x)).toEqual(hhi);
    await rows.first().getByLabel(/^What .* holds$/).hover();
    const card = page.getByTestId("hovercard");
    await expect(card).toContainText("Large Cap");
    const pcts = (await card.locator(".num").allInnerTexts()).filter((t) => t.endsWith("%")).map((t) => parseFloat(t));
    expect(pcts.length).toBeGreaterThan(2);
    expect(Math.abs(pcts.reduce((a, b) => a + b, 0) - 100)).toBeLessThan(1);
    expect(errors).toEqual([]);
  });
});
