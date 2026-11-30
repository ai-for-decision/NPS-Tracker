// End-to-end check of annotator/nps-annotator.user.js in headless Chromium, without Tampermonkey or any real website.
// Needs the tracker running on 127.0.0.1:8000 (nps serve --no-browser). With --save, serve this folder over http
// (python -m http.server 8765 -d tests/annotator) and set PAGE_URL=http://127.0.0.1:8765/fixture.html. Usage:
//   node tests/annotator/e2e_demo.js [speed] [--save]
// Loads tests/annotator/fixture.html, stands in for GM_xmlhttpRequest, replays the October demo, checks highlights,
// cards and that the form is untouched, then presses Stop (which saves the session only with --save).
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

(async () => {
  const speed = process.argv[2] || "100";
  const save = process.argv.includes("--save");
  const script = fs.readFileSync(path.join(__dirname, "../../annotator/nps-annotator.user.js"), "utf8");
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1400, height: 900 } });
  let posted = null;
  await page.exposeFunction("__gm", async (d) => {
    if (d.method === "POST" && d.url.endsWith("/sessions")) {
      posted = JSON.parse(d.data);
      if (!save) return { status: 200, responseText: JSON.stringify({ utterances: posted.utterances.length, file: "(not saved: dry run)" }) };
    }
    const r = await fetch(d.url, { method: d.method, headers: d.headers, body: d.data });
    return { status: r.status, responseText: await r.text() };
  });
  await page.addInitScript(() => {
    window.GM_xmlhttpRequest = (d) => { window.__gm({ method: d.method, url: d.url, headers: d.headers || {}, data: d.data })
      .then((r) => d.onload && d.onload(r)).catch(() => d.onerror && d.onerror()); };
  });
  await page.goto(process.env.PAGE_URL || "file://" + path.join(__dirname, "fixture.html"));
  await page.addScriptTag({ content: script });
  const panel = page.locator("#npsa-panel");
  await panel.locator("#status").filter({ hasText: "Ready" }).waitFor({ timeout: 15000 });
  const before = await page.locator("#t").boundingBox();
  await panel.locator("#src").selectOption("demo");
  await panel.locator("#speed").selectOption(speed);
  await panel.locator("#title").fill("Multi Asset October 2026 (demo replay)");
  await panel.locator("#start").click();
  await page.locator("mark.npsa-mark").first().waitFor({ timeout: 120000 });
  const marks = await page.locator("mark.npsa-mark").allTextContents();
  const cards = await page.locator("#npsa-cards .card").count();
  const after = await page.locator("#t").boundingBox();
  await page.screenshot({ path: process.env.SHOT || "/tmp/annotator.png" });
  await panel.locator("#status").filter({ hasText: "Demo finished" }).waitFor({ timeout: 600000 });
  await panel.locator("#stop").click();
  await panel.locator("#status").filter({ hasText: /Saved|Not saved/ }).waitFor({ timeout: 30000 });
  const status = await panel.locator("#status").textContent();
  const form = await page.evaluate(() => ({ value: document.getElementById("q").value, submitted: !!window.__submitted,
                                            marksInForm: document.querySelectorAll("form mark").length }));
  const left = await page.locator("mark.npsa-mark").count();
  console.log(JSON.stringify({ marks, cards, tableMoved: JSON.stringify(before) !== JSON.stringify(after), status, form,
                               marksLeftAfterStop: left, utterances: posted && posted.utterances.length }, null, 1));
  const ok = marks.length > 0 && cards > 0 && form.value === "Reliance Industries" && !form.submitted
             && form.marksInForm === 0 && left === 0 && posted && posted.utterances.length > 100;
  await browser.close();
  process.exit(ok ? 0 : 1);
})().catch((e) => { console.error(e); process.exit(1); });
