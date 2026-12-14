/**
 * Market-data answers for the hosted site, from the files `nps site build` writes. Each function returns exactly
 * what the API on the Mac returns for the same request (checked by scripts/check_site.py against the real API).
 *
 * Most answers are the API's own saved answer. Where a page can ask for endless combinations (filters, baskets,
 * shorter windows), the saved answer covers the widest case and the same rules are applied here: slicing, filtering
 * and sorting only, never a new number.
 */
import { data, hexkey, maybe, NotFound } from "./files.ts";

export class HttpError extends Error {
  status: number;
  detail: string;
  constructor(status: number, detail: string) { super(detail); this.status = status; this.detail = detail; }
}

type Q = URLSearchParams;
const int = (v: string | null, d: number) => { const n = v === null || v === "" ? d : Number.parseInt(v, 10); return Number.isFinite(n) ? n : d; };
const clamp = (n: number, lo: number, hi: number) => Math.max(lo, Math.min(n, hi));
/** The API's universe rule: "all", "mf", and anything else means NPS. */
const uni = (u: string | null) => (u === "all" ? "all" : u === "mf" ? "mf" : "nps");
const pyLess = (a: string, b: string) => (a < b ? -1 : a > b ? 1 : 0);  // Python's str order (code points, BMP)

interface SchemeInfo { pf: string; family: string; label: string; known: boolean; asset: string; months: string[] }
export const schemes = () => data<Record<string, SchemeInfo>>("xray/schemes.json");

// ------------------------------------------------------------------ tracker (F2)
/** /api/tracker with `months` = n is the 24-month answer cut to its last n months: rows with no cell in those months
 * drop out, every per-month table keeps only those months. Nothing is recomputed (each month's totals only ever
 * count that month's cells, and rows are sorted by a fixed key). */
export function sliceTracker(full: any, n: number) {
  const months: string[] = full.months.slice(-clamp(n, 1, 24));
  const keep = new Set(months);
  const pick = (o: Record<string, unknown>) => Object.fromEntries(Object.entries(o).filter(([k]) => keep.has(k)));
  const tables = (t: Record<string, Record<string, unknown>>) =>
    Object.fromEntries(Object.entries(t).map(([g, per]) => [g, pick(per)] as const).filter(([, per]) => Object.keys(per).length));
  const rows = full.rows.filter((r: any) => months.some((m) => m in r.cells)).map((r: any) => ({ ...r, cells: pick(r.cells) }));
  return { ...full, months, as_of: pick(full.as_of), rows, group_totals: tables(full.group_totals),
           sector_totals: tables(full.sector_totals), grand: pick(full.grand), month_stats: pick(full.month_stats) };
}

async function tracker(q: Q) {
  const scheme = q.get("scheme") ?? "";
  const loaded = (await schemes())[scheme]?.months ?? [];
  if (!loaded.length) throw new HttpError(404, "no loaded months for this scheme");
  const want = q.get("month");
  const upto = want ? loaded.filter((m) => m <= want).at(-1) : loaded.at(-1);
  if (!upto) throw new HttpError(404, "no loaded month on or before that date");
  return sliceTracker(await data(`tracker/${hexkey(scheme)}/${upto}.json`), int(q.get("months"), 4));
}

async function popup(q: Q) {
  const bundle = await maybe<Record<string, unknown>>(`popup/${hexkey(q.get("scheme") ?? "")}/${q.get("month")}.json`);
  const p = bundle?.[String(int(q.get("instrument"), -1))];
  if (!p) throw new HttpError(404, "Not Found");
  return p;
}

// ------------------------------------------------------------------ company view and search
async function company(id: string, q: Q) {
  const u = uni(q.get("universe"));
  if (u === "all") throw new HttpError(404, "Not available on the online site");
  const man = await data<{ holdings_months: Record<string, string[]>; company_windows: number[] }>("manifest.json");
  const n = Math.min(clamp(int(q.get("months"), 4), 1, 24), man.holdings_months[u].length);
  const f = await maybe(`company/${u}/${n}/${Number.parseInt(id, 10)}.json`);
  if (!f) throw new HttpError(404, "unknown instrument");
  return f;
}

async function companySearch(q: Q) {
  const u = ["nps", "mf", "all"].includes(q.get("universe") ?? "") ? q.get("universe")! : "nps";
  const words = (q.get("q") ?? "").toLowerCase().split(/\s+/).filter(Boolean).slice(0, 8);
  const limit = clamp(int(q.get("limit"), 20), 1, 100);
  const out: unknown[] = [];
  for (const a of await data<Array<Record<string, unknown> & { _hay: string }>>(`search/${u}.json`)) {
    if (words.every((w) => a._hay.includes(w))) {
      const { _hay, ...rest } = a;
      out.push(rest);
      if (out.length >= limit) break;
    }
  }
  return out;
}

// ------------------------------------------------------------------ biggest moves (F3)
interface MovesIndex { by_month: Record<string, string[]>; names: Record<string, { pf: string; family: string } | null> }

/** Which funds and which month, by the API's rules (nps/api/holdings.py moves_data). */
function selection(idx: MovesIndex, schemesParam: string) {
  const available = Object.keys(idx.names).sort(pyLess);
  const avail = new Set(available);
  const picked = schemesParam.split(",").filter((k) => avail.has(k));
  const chosen = picked.length ? picked : available;
  const want = new Set(chosen);
  const months = Object.keys(idx.by_month).sort(pyLess);
  const sets = Object.fromEntries(months.map((m) => [m, new Set(idx.by_month[m])]));
  const complete = months.filter((m) => [...want].every((k) => sets[m].has(k)));
  const any = months.filter((m) => [...want].some((k) => sets[m].has(k)));
  return { available, chosen, want, sets, complete, any };
}

async function moves(q: Q) {
  const u = uni(q.get("universe"));
  const idx = await data<MovesIndex>(`moves/${u}/index.json`);
  const s = selection(idx, q.get("schemes") ?? "");
  let month = q.get("month") || null;
  if (!month) {
    if (s.complete.length) month = s.complete.at(-1)!;
    else if (s.any.length) {  // the month with the most of the chosen funds, latest on a tie
      const n = (m: string) => [...s.want].filter((k) => s.sets[m].has(k)).length;
      month = s.any.reduce((best, m) => (n(m) > n(best) || (n(m) === n(best) && m > best) ? m : best));
    } else {
      return { month: null, complete_months: [], months: [], schemes: [], rows: [], note: "no month in which any chosen scheme is loaded" };
    }
  }
  const file = await maybe<{ rows: any[] }>(`moves/${u}/${month}.json`);
  const direction = q.get("direction") ?? "all";
  const statuses = new Set((q.get("statuses") ?? "").split(",").filter(Boolean));
  const minCr = Number(q.get("min_flow_cr") ?? 0) || 0;
  const minPaise = Math.trunc(minCr * 1e9);
  const limit = clamp(int(q.get("limit"), 200), 1, 1000);
  const rows = (file?.rows ?? []).filter((r) =>
    s.want.has(r.scheme)
    && (direction !== "buys" || r.flow > 0) && (direction !== "sells" || r.flow < 0)
    && (!statuses.size || statuses.has(r.status))
    && (!(minCr > 0) || Math.round(Math.abs(r.flow) * 100) >= minPaise)).slice(0, limit);
  const have = s.sets[month] ?? new Set<string>();
  const missing = [...new Set(s.chosen)].filter((k) => !have.has(k)).sort(pyLess);
  const label = (k: string) => ({ scheme: k, pf: idx.names[k]?.pf ?? k, family: idx.names[k]?.family ?? "" });
  return {
    month, complete_months: s.complete, months: s.any, schemes: s.available.map(label), chosen: s.chosen, missing_schemes: missing,
    note: missing.length ? `${missing.length} chosen scheme(s) not loaded for this month (left out, never mixed with another month)` : null,
    rows,
  };
}

// ------------------------------------------------------------------ analytics (A1/A3/A4) and similar funds
async function analytics(q: Q) {
  const universe = q.get("universe") ?? "nps";
  const u = uni(universe);
  const idx = await data<MovesIndex>(`moves/${u}/index.json`);
  const available = Object.keys(idx.names).sort(pyLess);
  const picked = new Set((q.get("schemes") ?? "").split(",").filter((k) => available.includes(k)));
  const chosen = picked.size ? picked : new Set(available);
  const by: Record<string, Set<string>> = {};
  for (const [m, ks] of Object.entries(idx.by_month)) {
    const s = new Set(ks.filter((k) => chosen.has(k)));
    if (s.size) by[m] = s;
  }
  const months = Object.keys(by).sort(pyLess);
  if (!months.length) return { month: null, schemes: [], matrix: [] };
  const allk = new Set(Object.values(by).flatMap((s) => [...s]));
  const complete = months.filter((m) => by[m].size === allk.size);
  const month = q.get("month") || (complete.length ? complete.at(-1)! : months.at(-1)!);
  const f = await maybe<any>(`analytics/${u}/${month}.json`);
  const pairs = !["false", "0", "no", "off"].includes((q.get("pairs") ?? "true").toLowerCase());
  const loaded = new Set<string>((f?.schemes ?? []).map((s: any) => s.scheme).filter((k: string) => chosen.has(k)));
  return {
    month, universe, available: f?.available ?? [], chosen: [...chosen].sort(pyLess), months, complete_months: complete,
    cap_list_period: f?.cap_list_period ?? null,
    missing_schemes: [...allk].filter((k) => !loaded.has(k)).sort(pyLess),
    schemes: (f?.schemes ?? []).filter((s: any) => loaded.has(s.scheme)),
    matrix: pairs ? (f?.matrix ?? []).filter((p: any) => loaded.has(p.a) && loaded.has(p.b)) : [],
  };
}

async function similar(q: Q) {
  const scheme = q.get("scheme") ?? "";
  const months = (await schemes())[scheme]?.months ?? [];
  if (!months.length) throw new HttpError(404, "scheme not loaded");
  if ((q.get("universe") ?? "all") !== "all") throw new HttpError(404, "Not available on the online site");
  const want = q.get("month");
  const month = want && months.includes(want) ? want : months.at(-1)!;
  return data(`similar/${hexkey(scheme)}/${month}.json`);
}

async function scores(q: Q) {
  const cat = q.get("category"), month = q.get("month");
  if (!cat) return data("scores/default.json");
  const f = await maybe(`scores/${cat}/${month || "latest"}.json`);
  if (!f) throw new HttpError(404, "Not Found");
  return f;
}

// ------------------------------------------------------------------ the route table
const FILES: Record<string, string> = {
  "/api/meta": "meta.json", "/api/screener": "screener.json", "/api/assets": "assets.json",
  "/api/holdings/schemes": "holdings-schemes.json", "/api/mf/pending": "mf-pending.json", "/api/scores/options": "scores-options.json",
  "/api/admin/status": "admin-status.json", "/api/admin/quarantine": "admin-quarantine.json", "/api/admin/refresh-runs": "refresh-runs.json",
};

/** The answer to a GET of `path` (no base path) with query `q`, as the API would give it. */
export async function marketGet(path: string, q: Q): Promise<unknown> {
  if (path in FILES) return data(FILES[path]);
  switch (path) {
    case "/api/tracker": return tracker(q);
    case "/api/popup": return popup(q);
    case "/api/company/search": return companySearch(q);
    case "/api/moves": return moves(q);
    case "/api/analytics": return analytics(q);
    case "/api/overlap/similar": return similar(q);
    case "/api/scores": return scores(q);
    case "/api/overlap": return (await import("./overlap.ts")).overlapPair(q);
  }
  const m = path.match(/^\/api\/company\/(\d+)$/);
  if (m) return company(m[1], q);
  throw new NotFound("Not available on the online site");
}
