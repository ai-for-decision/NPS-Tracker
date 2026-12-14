/**
 * The X-ray (look-through, A2) in the browser, for the hosted site. A line-by-line copy of POST /api/lookthrough
 * (nps/api/exposure.py) and nps/compute/lookthrough.py, in exact decimals; scripts/check_site.py compares the two
 * on many portfolios. Its inputs are the API's own reference data, saved by `nps site build` (xray/*.json).
 */
import { add, cmp, dec, type Dec, f, isZero, min, mul, parseDec, quot, str, sum, ZERO } from "./decimal.ts";
import { data } from "./files.ts";
import { HttpError } from "./market.ts";

interface AssetClass { key: string; how: "fund" | "direct" | "planned"; note: string }
interface Inst { instrument_id: number; name: string; isin: string | null; industry: string | null; category: string; asset_type: string; [k: string]: unknown }
interface Scheme { pf: string; family: string; label: string; known: boolean; short_name: string | null; asset: string; months: string[] }

const MAX_ITEMS = 60;
const MAX_AMOUNT = parseDec("1e13");
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const monYear = (iso: string) => `${MON[Number(iso.slice(5, 7)) - 1]} ${iso.slice(0, 4)}`;
const assetOfScheme = (k: string) => (k.startsWith("MF") ? "mf" : "nps");
const pyLess = (a: string, b: string) => (a < b ? -1 : a > b ? 1 : 0);

/** nps/assets.py normalise_items: each line becomes {asset, key, amount}; the older {scheme, amount} shape still works. */
function normalise(items: unknown, registry: Map<string, AssetClass>) {
  if (!Array.isArray(items) || !items.length) throw new HttpError(400, "add at least one item");
  if (items.length > MAX_ITEMS) throw new HttpError(400, `at most ${MAX_ITEMS} items`);
  return items.map((raw: any) => {
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) throw new HttpError(400, "each item must be an object");
    const key = String(raw.key || raw.scheme || "").trim();
    const asset = String(raw.asset || (raw.scheme ? assetOfScheme(key) : "")).trim();
    if (!registry.has(asset)) throw new HttpError(400, `unknown asset class '${asset}'; known: ${[...registry.keys()].join(", ")}`);
    if (!key || key.length > 120) throw new HttpError(400, "every item needs a key (which fund, share or coin)");
    let amount: Dec;
    try { amount = parseDec(String(raw.amount)); } catch { throw new HttpError(400, `amount must be a number, got ${JSON.stringify(raw.amount)}`); }
    if (cmp(amount, ZERO) <= 0 || cmp(amount, MAX_AMOUNT) > 0) throw new HttpError(400, "every amount must be a positive number");
    return { asset, key, amount };
  });
}

/** Items as the server saves them: {asset, key, amount} with the amount a plain decimal string ("100.5", "1000"). */
export async function normaliseForSave(items: unknown) {
  const assets = await data<AssetClass[]>("assets.json");
  const plain = (d: Dec) => { const s = str(d); return s.includes(".") ? s.replace(/0+$/, "").replace(/\.$/, "") : s; };
  return normalise(items, new Map(assets.map((a) => [a.key, a]))).map(({ asset, key, amount }) => ({ asset, key, amount: plain(amount) }));
}

export async function lookthrough(body: any) {
  const [assets, insts, schemes] = await Promise.all([
    data<AssetClass[]>("assets.json"), data<Record<string, Inst>>("xray/instruments.json"), data<Record<string, Scheme>>("xray/schemes.json")]);
  const registry = new Map(assets.map((a) => [a.key, a]));
  const items = normalise(body?.items, registry);
  const monthsN = Math.max(1, Math.min(Number.parseInt(String(body?.months || 6), 10) || 6, 24));

  const loaded = new Map<string, Set<string>>();  // month -> schemes loaded
  for (const [k, s] of Object.entries(schemes)) for (const m of s.months) (loaded.get(m) ?? loaded.set(m, new Set()).get(m)!).add(k);
  const label = (k: string) => schemes[k]?.known ? schemes[k].label : k;
  const pf = (k: string) => (k.startsWith("stock:") ? "Held directly" : schemes[k]?.known ? schemes[k].pf : k);
  const family = (k: string) => (k.startsWith("stock:") ? insts[k.slice(6)]?.name ?? k : schemes[k]?.known ? schemes[k].family : "");

  const funds = new Map<string, Dec>();
  const direct = new Map<number, Dec>();
  const leftOut: any[] = [];
  let entered = ZERO;
  for (const { asset: a, key: k, amount: amt } of items) {
    entered = add(entered, amt);
    const cls = registry.get(a)!;
    if (cls.how === "fund") funds.set(k, add(funds.get(k) ?? ZERO, amt));
    else if (cls.how === "direct" && /^\d+$/.test(k) && Number(k) in insts) direct.set(Number(k), add(direct.get(Number(k)) ?? ZERO, amt));
    else leftOut.push({ asset: a, key: k, label: k, amount: f(amt, 2),
                        reason: cls.how === "direct" ? "Unknown share: pick it from the company search." : cls.note });
  }
  const latestOf = new Map<string, string | null>([...funds.keys()].map((k) => [k, schemes[k]?.months.at(-1) ?? null]));
  for (const [k, mo] of latestOf) {
    if (mo !== null) continue;
    leftOut.push({ asset: assetOfScheme(k), key: k, label: label(k), amount: f(funds.get(k)!, 2),
                   reason: schemes[k]?.known ? "This fund's holdings haven't been loaded yet." : "Not a scheme we know." });
    funds.delete(k);
  }
  let best: string | null = null;
  if (funds.size) {  // the month covering the most money, latest on a tie
    const cover = (m: string) => sum([...funds].filter(([k]) => loaded.get(m)!.has(k)).map(([, v]) => v));
    for (const m of loaded.keys()) {
      const c = best === null ? 1 : cmp(cover(m), cover(best));
      if (c > 0 || (c === 0 && m > best!)) best = m;
    }
    for (const k of [...funds.keys()]) {
      if (loaded.get(best!)!.has(k)) continue;
      leftOut.push({ asset: assetOfScheme(k), key: k, label: label(k), amount: f(funds.get(k)!, 2),
                     reason: `Its holdings are for ${monYear(latestOf.get(k)!)}; the rest of your funds are for ${monYear(best!)}, and months are never mixed.` });
      funds.delete(k);
    }
  }
  if (!funds.size && !direct.size) {
    return { months: [], note: "nothing here can be looked through yet", not_included: leftOut, entered_total: f(entered, 2),
             loaded_months: Object.fromEntries([...latestOf.keys()].map((k) => [k, [...(schemes[k]?.months ?? [])].sort(pyLess)])) };
  }
  if (best === null) {  // shares only: the latest month any fund is loaded, for the dates
    const all = [...loaded.keys()].sort(pyLess);
    best = all.at(-1) ?? `${new Date().toISOString().slice(0, 7)}-01`;
  }
  const common = [...loaded.keys()].filter((m) => m <= best! && [...funds.keys()].every((k) => loaded.get(m)!.has(k))).sort(pyLess).slice(-monthsN);
  if (!common.length) common.push(best!);
  const amounts = new Map<string, Dec>([...funds, ...[...direct].map(([i, v]) => [`stock:${i}`, v] as [string, Dec])]);
  const total = sum([...amounts.values()]);

  // weights: % of AUM per scheme and line, per month (a share you hold yourself is 100% that share)
  const W = new Map<string, Map<string, Array<[number, Dec]>>>();
  for (const m of common) {
    const file = funds.size ? await data<Record<string, Array<[number, number]>>>(`xray/w/${m}.json`) : {};
    const per = new Map<string, Array<[number, Dec]>>();
    for (const k of funds.keys()) per.set(k, (file[k] ?? []).map(([i, w]) => [i, dec(w, 6)]));
    for (const i of direct.keys()) per.set(`stock:${i}`, [[i, dec(100)]]);
    W.set(m, per);
  }
  // nps/compute/lookthrough.py exposures(): rupees_i = sum_s A_s x w_si / 100
  const exposures = (per: Map<string, Array<[number, Dec]>>) => {
    const out = new Map<number, { rupees: Dec; by: Map<string, Dec> }>();
    for (const [s, amt] of amounts) {
      for (const [i, w] of per.get(s) ?? []) {
        const r = { n: mul(amt, w).n, s: amt.s + w.s + 2 };  // amt * w / 100
        if (isZero(r)) continue;
        const e = out.get(i) ?? out.set(i, { rupees: ZERO, by: new Map() }).get(i)!;
        e.rupees = add(e.rupees, r);
        e.by.set(s, add(e.by.get(s) ?? ZERO, r));
      }
    }
    return out;
  };
  const byMonth = new Map(common.map((m) => [m, exposures(W.get(m)!)]));
  const latest = common.at(-1)!;
  const ex = byMonth.get(latest)!;
  const caps = await data<{ period: string | null; caps: Record<string, string> }>(`xray/caps/${latest}.json`);

  const lineLabel = (i: number) => {
    const x = insts[String(i)];
    if (!x) return { instrument_id: i, name: String(i), isin: null, industry: null, category: "Unclassified", sector: "Unclassified", sector_basis: null };
    const { asset_type: _t, ...rest } = x;
    return rest;
  };
  const byRupees = <K,>(a: [K, Dec], b: [K, Dec]) => cmp(b[1], a[1]) || (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0);
  const holdings = [...ex].map(([i, e]) => [i, e.rupees] as [number, Dec]).sort(byRupees).map(([i]) => {
    const e = ex.get(i)!;
    return {
      ...lineLabel(i), rupees: f(e.rupees, 2), pct: f(quot(e.rupees, total, 4, 100n), 4),
      by_scheme: [...e.by].sort(byRupees).map(([s, v]) => ({ scheme: s, pf: pf(s), rupees: f(v, 2) })),
      history: common.map((m) => { const r = byMonth.get(m)!.get(i)?.rupees ?? ZERO; return { month: m, rupees: f(r, 2), pct: f(quot(r, total, 4, 100n), 4) }; }),
    };
  });
  const pct4 = (p: number) => ({ n: BigInt(Math.round(p * 10_000)), s: 4 });  // Decimal(str(pct)): pct has 4 decimals
  const cashLike = (h: any) => !h.isin || h.category === "Cash, TREPS & NCA";
  const mix = new Map<string, Dec>(), sectorMix = new Map<string, Dec>();
  for (const h of holdings) {
    const cat = cashLike(h) ? "Cash & TREPS" : h.category === "Equity" ? caps.caps[h.isin!] ?? "Not in AMFI list" : h.category;
    mix.set(cat, add(mix.get(cat) ?? ZERO, pct4(h.pct)));
    const g = h.category === "Equity" ? String((h as any).sector) : cashLike(h) ? "Cash & TREPS" : h.category;
    sectorMix.set(g, add(sectorMix.get(g) ?? ZERO, pct4(h.pct)));
  }
  const sec = holdings.filter((h) => h.isin).map((h) => pct4(h.pct)).sort((a, b) => cmp(b, a));
  const pairs: any[] = [];
  const keys = [...funds.keys()].sort(pyLess);
  const isSecurity = (i: number) => { const x = insts[String(i)]; return !!x?.isin && !["treps_repo", "cash_nca"].includes(x.asset_type); };
  for (let a = 0; a < keys.length; a++) {
    for (const b of keys.slice(a + 1)) {
      const wa = new Map((W.get(latest)!.get(keys[a]) ?? []).filter(([i]) => String(i) in insts && isSecurity(i)));
      const wb = new Map((W.get(latest)!.get(b) ?? []).filter(([i]) => String(i) in insts && isSecurity(i)));
      const common_ = [...wa.keys()].filter((i) => wb.has(i));
      pairs.push({ a: keys[a], b, a_pf: schemes[keys[a]]?.known ? schemes[keys[a]].short_name : keys[a],
                   b_pf: schemes[b]?.known ? schemes[b].short_name : b,
                   overlap_w: f(sum(common_.map((i) => min(wa.get(i)!, wb.get(i)!))), 2), common: common_.length });
    }
  }
  pairs.sort((x, y) => y.overlap_w - x.overlap_w || pyLess(x.a, y.a) || pyLess(x.b, y.b));
  return {
    months: common, latest, total: f(total, 2), entered_total: f(entered, 2),
    covered_pct: isZero(entered) ? null : f(quot(total, entered, 2, 100n), 2), not_included: leftOut,
    schemes: [...amounts].map(([s, a]) => ({
      scheme: s, pf: pf(s), family: family(s), asset: s.startsWith("stock:") ? "stock" : assetOfScheme(s), amount: f(a, 2),
      share: f(quot(a, total, 2, 100n), 2), latest_loaded: s.startsWith("stock:") ? null : latestOf.get(s) })),
    holdings, mix: Object.fromEntries([...mix].map(([k, v]) => [k, f(v, 4)])),
    sector_mix: Object.fromEntries([...sectorMix].sort((a, b) => cmp(b[1], a[1]) || pyLess(a[0], b[0])).map(([k, v]) => [k, f(v, 4)])),
    cap_list_period: caps.period,
    concentration: { top10: f(sum(sec.slice(0, 10)), 2), hhi: f(sum(sec.map((x) => mul(x, x))), 1), companies: sec.length },
    overlaps: pairs,
  };
}
