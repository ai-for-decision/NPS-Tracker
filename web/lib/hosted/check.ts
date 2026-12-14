/** Runs the hosted layer on a list of requests, reading a built data folder from disk (used by scripts/check_site.py).
 *  node --experimental-strip-types web/lib/hosted/check.ts <site-data dir> <cases.json>  -> JSON answers on stdout */
import { readFileSync } from "node:fs";
import { NotFound, setLoader } from "./files.ts";
import { answer } from "./install.ts";

const [dir, casesFile] = process.argv.slice(2);
setLoader(async (rel) => {
  try { return JSON.parse(readFileSync(`${dir}/${rel}`, "utf8")); }
  catch (e: any) { if (e?.code === "ENOENT") throw new NotFound(); throw e; }
});
const cases: Array<{ url: string; body?: unknown }> = JSON.parse(readFileSync(casesFile, "utf8"));
const out: unknown[] = [];
for (const c of cases) {
  const u = new URL(c.url, "http://site");
  const r = await answer(u.pathname, u.searchParams, c.body === undefined ? undefined : { method: "POST", body: JSON.stringify(c.body) });
  out.push({ status: r.status, body: await r.json() });
}
process.stdout.write(JSON.stringify(out));
