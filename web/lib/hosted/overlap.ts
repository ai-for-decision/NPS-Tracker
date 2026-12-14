/**
 * Two funds side by side (GET /api/overlap, A3) in the browser: a copy of nps/api/analytics.py overlap_pair and
 * nps/compute/overlap.py overlap(), in exact fractions; checked against the API by scripts/check_site.py.
 */
import { F0, fadd, fcmp, ff, fmin, frac, type Frac, fsum } from "./decimal.ts";
import { data, maybe } from "./files.ts";
import { HttpError } from "./market.ts";

interface Inst { name: string; isin: string | null; asset_type: string }
interface H { id: number; name: string; isin: string | null; asset_type: string; w: Frac }

const isSecurity = (h: H) => !!h.isin && !["treps_repo", "cash_nca"].includes(h.asset_type);
const byW = <T extends { instrument_id: number }>(key: (r: T) => Frac) => (a: T, b: T) => fcmp(key(b), key(a)) || a.instrument_id - b.instrument_id;

export async function overlapPair(q: URLSearchParams) {
  const a = q.get("a") ?? "", b = q.get("b") ?? "", month = q.get("month") ?? "";
  const [file, insts] = await Promise.all([
    maybe<Record<string, { aum: number; rows: Array<[number, number]> }>>(`holdings/${month}.json`), data<Record<string, Inst>>("xray/instruments.json")]);
  if (!file?.[a] || !file?.[b]) throw new HttpError(404, "both schemes must be loaded for this month (same-month rule)");
  const hs = (k: string): H[] => file[k].rows.map(([i, mv]) => {
    const x = insts[String(i)];
    return { id: i, name: x?.name ?? "", isin: x?.isin ?? null, asset_type: x?.asset_type ?? "", w: frac(BigInt(mv) * 100n, BigInt(file[k].aum)) };
  });
  const ha = hs(a), hb = hs(b);
  const wa = new Map(ha.filter(isSecurity).map((h) => [h.id, h])), wb = new Map(hb.filter(isSecurity).map((h) => [h.id, h]));
  const common = [...wa.keys()].filter((i) => wb.has(i));
  const onlyA = [...wa.keys()].filter((i) => !wb.has(i)), onlyB = [...wb.keys()].filter((i) => !wa.has(i));
  const union = new Set([...wa.keys(), ...wb.keys()]).size;
  const commonRows = common.map((i) => ({ instrument_id: i, name: wa.get(i)!.name, isin: wa.get(i)!.isin, w_a: wa.get(i)!.w, w_b: wb.get(i)!.w,
                                          min_w: fmin(wa.get(i)!.w, wb.get(i)!.w) })).sort(byW((r) => r.min_w));
  const only = (ids: number[], m: Map<number, H>) => ids.map((i) => ({ instrument_id: i, name: m.get(i)!.name, isin: m.get(i)!.isin, w: m.get(i)!.w }))
    .sort(byW((r) => r.w));
  const conv = (rows: any[]) => rows.map((r) => Object.fromEntries(Object.entries(r).map(([k, v]) => [k, typeof v === "object" && v && "d" in v ? ff(v as Frac, 4) : v])));
  const secW = (h: H[]) => fsum(h.filter(isSecurity).map((x) => x.w));
  return {
    a, b, month, overlap_w: ff(fsum(commonRows.map((r) => r.min_w)), 2), common: common.length, only_a: onlyA.length, only_b: onlyB.length,
    jaccard: union ? ff(frac(BigInt(common.length), BigInt(union)), 3) : 0,
    a_common_w: ff(commonRows.reduce((s, r) => fadd(s, r.w_a), F0), 2), b_common_w: ff(commonRows.reduce((s, r) => fadd(s, r.w_b), F0), 2),
    a_sec_w: ff(secW(ha), 2), b_sec_w: ff(secW(hb), 2),
    common_rows: conv(commonRows), only_a_rows: conv(only(onlyA, wa).slice(0, 25)), only_b_rows: conv(only(onlyB, wb).slice(0, 25)),
  };
}
