import { test, expect, LIC } from "./fixtures";

// Renders every page in light and dark at full width and saves screenshots for review.
const PAGES = [
  ["screener", "/"],
  ["tracker-wide", `/tracker?scheme=${encodeURIComponent(LIC)}`],
  ["tracker-compact", `/tracker?scheme=${encodeURIComponent(LIC)}&view=compact`],
  ["moves", "/moves"],
  ["analytics", "/analytics?v=metrics"],
  ["overlap-compare", "/analytics?f=MFPPFAS%3AParag+Parikh+Flexi+Cap+Fund%2CMFUTI%3AFlexi+Cap+Fund%2CMFSBI%3AFlexicap+Fund%2CMFDSP%3AFlexi+Cap+Fund"],
  ["overlap-similar", "/analytics?v=similar&s=MFNIPPON%3ASmall+Cap+Fund"],
  ["company", "/company?id=2"],
  ["portfolio", "/portfolio"],
] as const;

for (const theme of ["light", "dark"] as const) {
  for (const [name, path] of PAGES) {
    test(`${name} renders in ${theme} mode`, async ({ page, errors }) => {
      await page.addInitScript((t) => localStorage.setItem("theme", t), theme);
      await page.goto(path);
      if (name === "portfolio") await page.getByRole("button", { name: "Try an example" }).click();
      await page.locator("table").first().waitFor();
      await expect(page.locator("html")).toHaveClass(theme === "dark" ? /dark/ : /^(?!.*dark)/);
      // body text must contrast with the page background in both themes
      const [fg, bg] = await page.evaluate(() => [getComputedStyle(document.body).color, getComputedStyle(document.body).backgroundColor]);
      expect(fg).not.toEqual(bg);
      await page.screenshot({ path: `test-results/screens/${name}-${theme}.png`, fullPage: false });
      expect(errors).toEqual([]);
    });
  }
}
