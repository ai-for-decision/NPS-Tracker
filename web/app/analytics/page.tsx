"use client";

import Link from "next/link";
import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { CATEGORIES, CatChip, FundInfo, FundPicker, useFunds } from "@/components/FundPicker";
import { BarList, Card, Empty, HoverCard, HowTo, InfoTip, PageHeader, Segmented, Stat } from "@/components/ui";
import type { GlossaryKey } from "@/lib/glossary";
import { MIX_COLOR, MIX_ORDER } from "@/lib/mix";
import { monthLabel, rupees, useNumMode } from "@/lib/money";

/* ------------------------------------------------------------------ types */
interface SchemeM {
  scheme: string; pf: string; family: string; as_of: string; aum: number; holdings: number; top10_w: number;
  hhi: number; cash_w: number; turnover: number | null; cap_mix: Record<string, number>;
}
interface Pair { a: string; b: string; overlap_w: number; common: number; jaccard: number }
interface A {
  month: string | null; months?: string[]; complete_months: string[]; cap_list_period: string | null;
  available: { scheme: string }[]; chosen: string[]; schemes: SchemeM[]; matrix: Pair[]; missing_schemes?: string[];
}
interface Row { instrument_id: number; name: string; isin: string; w?: number; w_a?: number; w_b?: number; min_w?: number }
interface Detail {
  overlap_w: number; common: number; only_a: number; only_b: number; jaccard: number;
  a_common_w: number; b_common_w: number; a_sec_w: number; b_sec_w: number;
  common_rows: Row[]; only_a_rows: Row[]; only_b_rows: Row[];
}
interface Similar { scheme: string; month: string; months: string[]; compared: number; rows: { scheme: string; overlap_w: number; common: number; target_in_common_w: number }[] }

type View = "compare" | "similar" | "metrics";
const MAX_BASKET = 10;
const OVERLAP_HIGH = 50;

/* ------------------------------------------------------------------ naming: one rule for every label on the page */
const ACRONYMS = new Set(["SBI", "UTI", "HSBC", "DSP", "LIC", "PGIM", "ICICI", "MF", "ELSS", "ETF", "FOF", "PSU", "IT", "NPS", "AMC"]);
/** AMFI writes some names in capitals ('SBI FLEXICAP FUND'): show them in title case, keeping acronyms. */
const tidy = (n: string) => (n === n.toUpperCase() ? n.split(" ").map((w) => (ACRONYMS.has(w) ? w : w.charAt(0) + w.slice(1).toLowerCase())).join(" ") : n);
function useNames() {
  const funds = useFunds();
  const by = useMemo(() => new Map(funds.map((f) => [f.scheme_key, f])), [funds]);
  const full = useCallback((k: string) => {
    const f = by.get(k);
    if (!f) return k;
    return f.universe === "mf" ? tidy(f.display_name ?? `${f.pf} ${f.family}`) : `${f.pf} · ${f.family.replace(/^SCHEME /i, "").replace(" - TIER ", " Tier ")}`;
  }, [by]);
  const house = useCallback((k: string) => by.get(k)?.pf ?? "", [by]);
  return { funds, by, full, house };
}
const latestAum = (f: FundInfo) => [...f.months].reverse().find((m) => m.aum)?.aum ?? 0;

/* colour for an overlap %: a single-hue sequential scale, readable in light and dark */
const heat = (v: number) => `color-mix(in srgb, var(--accent) ${Math.min(92, Math.round(v * 1.4))}%, var(--surface))`;

/* ------------------------------------------------------------------ page */
function OverlapInner() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const view = (params.get("v") as View) || "compare";
  const setParam = useCallback((u: Record<string, string | null>) => {
    const p = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(u)) { if (v === null || v === "") p.delete(k); else p.set(k, v); }
    router.replace(p.toString() ? `${pathname}?${p}` : pathname, { scroll: false });
  }, [params, pathname, router]);

  return (
    <div>
      <PageHeader title="Overlap & metrics" subtitle="How alike funds are, which funds resemble yours, and how each one is built">
        <Segmented label="View" value={view} onChange={(v) => setParam({ v: v === "compare" ? null : v })}
          options={[{ value: "compare", label: "Compare funds" }, { value: "similar", label: "Find similar funds" }, { value: "metrics", label: "All fund metrics" }]} />
      </PageHeader>
      {view === "compare" && <CompareView params={params} setParam={setParam} />}
      {view === "similar" && <SimilarView params={params} setParam={setParam} />}
      {view === "metrics" && <MetricsView params={params} setParam={setParam} />}
    </div>
  );
}

type ViewProps = { params: URLSearchParams; setParam: (u: Record<string, string | null>) => void };

/* ================================================================== 1. Compare a basket of funds */
function CompareView({ params, setParam }: ViewProps) {
  const [mode] = useNumMode();
  const { funds, by, full, house } = useNames();
  const basket = useMemo(() => (params.get("f") ?? "").split(",").filter(Boolean), [params]);
  const basketSet = useMemo(() => new Set(basket), [basket]);
  const month = params.get("m") ?? "";
  const pairParam = params.get("p");
  const [data, setData] = useState<A | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);

  useEffect(() => {
    if (basket.length < 2) { setData(null); return; }
    const q = new URLSearchParams({ universe: "all", schemes: basket.join(",") });
    if (month) q.set("month", month);
    setData(null);
    fetch(`/api/analytics?${q}`).then((r) => r.json()).then(setData);
  }, [basket, month]);

  const pairs = useMemo(() => [...(data?.matrix ?? [])].sort((x, y) => y.overlap_w - x.overlap_w), [data]);
  const pair: [string, string] | null = useMemo(() => {
    const p = pairParam?.split("|");
    if (p && p.length === 2 && pairs.some((x) => (x.a === p[0] && x.b === p[1]) || (x.a === p[1] && x.b === p[0]))) return [p[0], p[1]];
    return pairs[0] ? [pairs[0].a, pairs[0].b] : null;
  }, [pairParam, pairs]);

  useEffect(() => {
    if (!pair || !data?.month) { setDetail(null); return; }
    setDetail(null);
    fetch(`/api/overlap?a=${encodeURIComponent(pair[0])}&b=${encodeURIComponent(pair[1])}&month=${data.month}`).then((r) => r.json()).then(setDetail);
  }, [pair, data?.month]);

  const setBasket = (keys: string[]) => setParam({ f: keys.slice(0, MAX_BASKET).join(",") || null, p: null, m: null });

  /* presets: one click to a meaningful comparison */
  const presets = useMemo(() => {
    const out: { label: string; keys: string[]; hint: string; color: string }[] = [];
    const nps = funds.filter((f) => f.universe === "nps");
    if (nps.length >= 2) out.push({ label: "All NPS E Tier I", keys: nps.map((f) => f.scheme_key), hint: `${nps.length} pension funds`, color: "var(--accent)" });
    for (const c of CATEGORIES) {
      const fs = funds.filter((f) => f.universe === "mf" && f.category === c.key).sort((a, b) => latestAum(b) - latestAum(a)).slice(0, 6);
      if (fs.length >= 2) out.push({ label: `Largest ${c.key === "LM" ? "Large & Mid" : c.key === "Multi" ? "Multi Asset" : c.key} funds`, keys: fs.map((f) => f.scheme_key), hint: `${fs.length} biggest by AUM`, color: c.color });
    }
    return out;
  }, [funds]);

  // insights
  const ins = useMemo(() => {
    if (!data || pairs.length === 0) return null;
    const avg = pairs.reduce((s, p) => s + p.overlap_w, 0) / pairs.length;
    const keys = data.schemes.map((s) => s.scheme);
    const avgOf = (k: string) => { const ps = pairs.filter((p) => p.a === k || p.b === k); return ps.reduce((s, p) => s + p.overlap_w, 0) / (ps.length || 1); };
    const distinct = [...keys].sort((a, b) => avgOf(a) - avgOf(b))[0];
    return { avg, top: pairs[0], distinct, distinctAvg: avgOf(distinct), high: pairs.filter((p) => p.overlap_w >= OVERLAP_HIGH).length };
  }, [data, pairs]);

  const order = data?.schemes.map((s) => s.scheme) ?? [];
  const cell = (a: string, b: string) => data?.matrix.find((m) => (m.a === a && m.b === b) || (m.a === b && m.b === a));

  return (
    <>
      <HowTo items={[{ k: "overlap" }, { title: "Reading the heatmap", body: "Each square is one pair of funds. Darker means they own more of the same companies, in similar weights. Click a square or a row in 'Pairs, most alike first' to see exactly what they share." },
        { k: "sameMonth" }, { k: "hhi" }, { k: "top10" }]} />

      {/* basket */}
      <div className="card p-3 mb-4" data-testid="basket">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[13px] font-medium mr-1">Funds to compare</span>
          {basket.map((k) => (
            <span key={k} className="inline-flex items-center gap-1.5 h-8 pl-2.5 pr-1 rounded-full border border-line bg-panel text-[13px]" data-testid="basket-chip">
              <span className="max-w-[16rem] truncate" title={full(k)}>{full(k)}</span>
              {by.get(k) && <CatChip cat={by.get(k)!.category} />}
              <button aria-label={`Remove ${full(k)}`} className="w-6 h-6 rounded-full hover:bg-surface text-muted" onClick={() => setBasket(basket.filter((x) => x !== k))}>×</button>
            </span>
          ))}
          <FundPicker mode="multi" label="Add funds" allLabel={basket.length ? "Add or remove" : "Choose funds"} universe="all" value={basketSet}
            onChange={(s) => setBasket([...basket.filter((k) => s.has(k)), ...[...s].filter((k) => !basketSet.has(k))])} />
          {basket.length > 0 && <button className="text-[12px] text-muted hover:text-fg ml-1" onClick={() => setBasket([])}>Clear</button>}
          {data?.month && (
            <label className="ml-auto text-[13px] text-muted flex items-center gap-1.5">Month
              <select aria-label="Month" value={month || data.month} onChange={(e) => setParam({ m: e.target.value, p: null })} className="input">
                {(data.complete_months.length ? data.complete_months : data.months ?? []).slice().reverse().map((m) => <option key={m} value={m}>{monthLabel(m)}</option>)}
              </select><InfoTip k="sameMonth" />
              {!month && data.complete_months.length > 0 && <span className="text-[11px]">latest month all {data.schemes.length} are loaded</span>}</label>
          )}
        </div>
        {basket.length >= MAX_BASKET && <div className="text-[12px] text-muted mt-2">Up to {MAX_BASKET} funds at a time keeps the comparison readable. Use “Find similar funds” to scan everything.</div>}
        {(basket.length < 2 || basket.length === 0) && (
          <div className="mt-3 pt-3 border-t border-line">
            <div className="text-[12px] text-muted mb-2">Start from a ready-made comparison:</div>
            <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-8 gap-2" data-testid="presets">
              {presets.map((p) => (
                <button key={p.label} onClick={() => setBasket(p.keys)}
                  className="text-left rounded-lg border border-line bg-surface hover:border-accent hover:shadow-sm transition px-3 py-2.5 border-l-4"
                  style={{ borderLeftColor: p.color }}>
                  <span className="block text-[13px] font-medium leading-snug">{p.label}</span>
                  <span className="block text-[11px] text-muted mt-0.5">{p.hint}</span>
                </button>
              ))}
            </div>
          </div>
        )}
      </div>

      {basket.length < 2 && (
        <div className="card"><Empty>Choose at least two funds, or start from a ready-made comparison above. Funds from NPS and mutual funds can be compared together.</Empty></div>
      )}
      {basket.length >= 2 && !data && <div className="card"><Empty>Loading…</Empty></div>}
      {data && data.month === null && <div className="card"><Empty>These funds have no month in common yet.</Empty></div>}
      {data?.month && (
        <div className="space-y-4">
          {(data.missing_schemes?.length ?? 0) > 0 && (
            <div className="card px-4 py-2.5 text-[13px] text-warn" data-testid="missing-note">
              Not loaded for {monthLabel(data.month)} and left out (months are never mixed): {data.missing_schemes!.map(full).join(", ")}.
            </div>
          )}
          {ins && (
            <div className="grid sm:grid-cols-2 xl:grid-cols-4 gap-3" data-testid="insights">
              <Stat label="Average overlap" value={`${ins.avg.toFixed(1)}%`} sub={`${pairs.length} pairs · ${monthLabel(data.month)}`} info="overlap" />
              <Stat label="Most alike" value={`${ins.top.overlap_w.toFixed(1)}%`} sub={<span className="block truncate max-w-[16rem]" title={`${full(ins.top.a)} × ${full(ins.top.b)}`}>{house(ins.top.a)} × {house(ins.top.b)}</span>} />
              <Stat label="Most distinctive" value={<span className="block truncate max-w-[14rem] text-[16px]" title={full(ins.distinct)}>{full(ins.distinct)}</span>} sub={`${ins.distinctAvg.toFixed(1)}% average overlap with the rest`} />
              <Stat label={`Pairs above ${OVERLAP_HIGH}%`} value={ins.high} tone={ins.high ? "neg" : undefined} sub={ins.high ? "largely the same portfolio" : "no near-duplicates"} info="overlapWarn" />
            </div>
          )}

          <div className="grid xl:grid-cols-[minmax(0,1fr)_22rem] gap-4 items-start">
            <Card title="Overlap heatmap" info="overlap" pad={false}>
              <div className="overflow-x-auto p-4" data-testid="heatmap">
                <table className="border-separate border-spacing-1 text-[12px]">
                  <thead><tr><th />{order.map((k, i) => (
                    <th key={k} className="w-12 text-center text-muted font-medium" title={full(k)}><span className="inline-flex w-6 h-6 rounded-full bg-panel items-center justify-center">{i + 1}</span></th>))}</tr></thead>
                  <tbody>
                    {order.map((a, i) => (
                      <tr key={a}>
                        <th className="pr-3 text-left font-normal whitespace-nowrap">
                          <span className="inline-flex items-center gap-2"><span className="inline-flex w-6 h-6 rounded-full bg-panel items-center justify-center text-muted">{i + 1}</span>
                            <span className="max-w-[15rem] truncate" title={full(a)}>{full(a)}</span></span>
                        </th>
                        {order.map((b) => {
                          if (a === b) return <td key={b} className="w-12 h-10 rounded bg-panel/40" />;
                          const c = cell(a, b);
                          if (!c) return <td key={b} />;
                          const on = pair && ((pair[0] === a && pair[1] === b) || (pair[0] === b && pair[1] === a));
                          return (
                            <td key={b}>
                              <button onClick={() => setParam({ p: `${a}|${b}` })} aria-pressed={!!on} data-testid="heat-cell"
                                aria-label={`${full(a)} and ${full(b)}: ${c.overlap_w.toFixed(1)}% overlap`}
                                className={`w-12 h-10 rounded num font-medium transition-shadow ${on ? "ring-2 ring-fg ring-offset-1 ring-offset-[var(--surface)]" : "hover:ring-1 hover:ring-line-strong"} ${c.overlap_w >= 40 ? "text-white" : ""}`}
                                style={{ background: heat(c.overlap_w) }}>
                                {c.overlap_w.toFixed(0)}
                              </button>
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
                <div className="flex items-center gap-2 mt-3 text-[11px] text-muted">
                  <span>0%</span><span className="h-2 w-40 rounded-full" style={{ background: `linear-gradient(90deg, ${heat(0)}, ${heat(35)}, ${heat(70)})` }} /><span>70%+ overlap</span>
                  <span className="ml-3">Numbers in the header match the row numbers.</span>
                </div>
              </div>
            </Card>

            <Card title="Pairs, most alike first" pad={false}>
              <ul className="max-h-[26rem] overflow-auto divide-y divide-line" data-testid="pair-list">
                {pairs.map((p) => {
                  const on = pair && pair[0] === p.a && pair[1] === p.b;
                  return (
                    <li key={`${p.a}|${p.b}`}>
                      <button onClick={() => setParam({ p: `${p.a}|${p.b}` })} className={`w-full text-left px-4 py-2 ${on ? "bg-accent-soft" : "hover:bg-panel"}`}>
                        <div className="flex items-center gap-2 text-[13px]">
                          <span className="flex-1 min-w-0 truncate" title={`${full(p.a)} × ${full(p.b)}`}>{full(p.a)} <span className="text-muted">×</span> {full(p.b)}</span>
                          <span className={`num font-semibold ${p.overlap_w >= OVERLAP_HIGH ? "text-neg" : ""}`}>{p.overlap_w.toFixed(1)}%</span>
                        </div>
                        <div className="h-1.5 mt-1 rounded-full bg-panel overflow-hidden"><div className="h-full rounded-full" style={{ width: `${Math.min(100, p.overlap_w)}%`, background: heat(p.overlap_w) }} /></div>
                      </button>
                    </li>
                  );
                })}
              </ul>
            </Card>
          </div>

          {pair && <PairPanel a={pair[0]} b={pair[1]} detail={detail} full={full} house={house} month={data.month} />}

          <Card title="How each fund is built" pad={false}>
            <MetricsTable rows={data.schemes} full={full} by={by} mode={mode} capPeriod={data.cap_list_period} />
          </Card>
        </div>
      )}
    </>
  );
}

/* ------------------------------------------------------------------ pair drill-down */
function PairPanel({ a, b, detail, full, house, month }: { a: string; b: string; detail: Detail | null; full: (k: string) => string; house: (k: string) => string; month: string }) {
  const [la, lb] = house(a) && house(a) !== house(b) ? [house(a), house(b)] : ["Fund 1", "Fund 2"];
  if (!detail) return <div className="card"><Empty>Loading the comparison…</Empty></div>;
  const comp = (label: string, shared: number, total: number, tone: string) => (
    <div>
      <div className="flex justify-between text-[12px] mb-1"><span className="truncate pr-2" title={label}>{label}</span>
        <span className="num text-muted">{shared.toFixed(1)}% in shared names</span></div>
      <div className="flex h-3 rounded-full overflow-hidden bg-panel">
        <div style={{ width: `${shared}%`, background: "var(--accent)" }} title={`shared ${shared.toFixed(1)}%`} />
        <div style={{ width: `${Math.max(0, total - shared)}%`, background: tone }} title={`only here ${(total - shared).toFixed(1)}%`} />
      </div>
    </div>
  );
  const link = (r: Row) => <Link href={`/company?id=${r.instrument_id}`} className="hover:text-accent">{r.name}</Link>;
  return (
    <Card title={<span className="inline-flex flex-wrap items-center gap-1">Compare <b className="font-semibold">{full(a)}</b> <span className="text-muted">×</span> <b className="font-semibold">{full(b)}</b></span>}
      actions={<span className="text-[12px] text-muted">{monthLabel(month)}</span>}>
      <div data-testid="pair-panel">
        <div className="grid md:grid-cols-[auto_1fr] gap-6 items-center mb-5">
          <div className="flex gap-6">
            <div><div className="text-[12px] text-muted">Overlap</div><div className="text-[28px] font-semibold num leading-tight" data-testid="pair-overlap">{detail.overlap_w.toFixed(1)}%</div></div>
            <div><div className="text-[12px] text-muted">Shared</div><div className="text-[28px] font-semibold num leading-tight">{detail.common}</div><div className="text-[11px] text-muted">securities</div></div>
            <div><div className="text-[12px] text-muted">Only in each</div><div className="text-[28px] font-semibold num leading-tight">{detail.only_a} · {detail.only_b}</div></div>
          </div>
          <div className="space-y-2.5">
            {comp(full(a), detail.a_common_w, detail.a_sec_w, "color-mix(in srgb, var(--fg) 18%, var(--surface))")}
            {comp(full(b), detail.b_common_w, detail.b_sec_w, "color-mix(in srgb, var(--fg) 18%, var(--surface))")}
            <div className="text-[11px] text-muted">Blue = each fund&apos;s money in companies both own; grey = in companies only it owns. Cash and derivatives are left out.</div>
          </div>
        </div>
        <div className="grid lg:grid-cols-3 gap-6 text-[13px]">
          <div>
            <h3 className="font-medium mb-2">Biggest shared positions</h3>
            <table className="w-full"><thead><tr className="text-muted text-[11px] uppercase tracking-wide"><th className="text-left font-medium pb-1">Company</th><th className="text-right font-medium" title={full(a)}>{la}</th><th className="text-right font-medium" title={full(b)}>{lb}</th></tr></thead>
              <tbody>{detail.common_rows.slice(0, 15).map((r) => (
                <tr key={r.instrument_id} className="border-t border-line"><td className="py-1.5 pr-2 truncate max-w-[12rem]" title={r.name}>{link(r)}</td>
                  <td className="text-right num">{r.w_a!.toFixed(2)}%</td><td className="text-right num">{r.w_b!.toFixed(2)}%</td></tr>))}</tbody></table>
          </div>
          {[{ t: `Only in ${full(a)}`, rows: detail.only_a_rows }, { t: `Only in ${full(b)}`, rows: detail.only_b_rows }].map((g) => (
            <div key={g.t}>
              <h3 className="font-medium mb-2 truncate" title={g.t}>{g.t}</h3>
              <table className="w-full"><tbody>{g.rows.slice(0, 15).map((r) => (
                <tr key={r.instrument_id} className="border-t border-line"><td className="py-1.5 pr-2 truncate max-w-[14rem]" title={r.name}>{link(r)}</td><td className="text-right num">{r.w!.toFixed(2)}%</td></tr>))}</tbody></table>
              {g.rows.length === 0 && <div className="text-muted text-[12px]">Nothing - every security is shared.</div>}
            </div>
          ))}
        </div>
      </div>
    </Card>
  );
}

/* ------------------------------------------------------------------ metrics table (basket and all funds) */
type MetricKey = "aum" | "holdings" | "top10_w" | "hhi" | "cash_w" | "turnover";
function MetricsTable({ rows, full, by, mode, capPeriod, sortKey, onSort }: {
  rows: SchemeM[]; full: (k: string) => string; by: Map<string, FundInfo>; mode: "in" | "intl"; capPeriod: string | null;
  sortKey?: MetricKey; onSort?: (k: MetricKey) => void;
}) {
  const [localSort, setLocalSort] = useState<MetricKey>("aum");
  const sk = sortKey ?? localSort;
  const sorted = useMemo(() => [...rows].sort((a, b) => ((b[sk] ?? -1) as number) - ((a[sk] ?? -1) as number)), [rows, sk]);
  const Th = ({ k, children, info }: { k: MetricKey; children: React.ReactNode; info?: GlossaryKey }) => (
    <th className="th-sort" onClick={() => (onSort ? onSort(k) : setLocalSort(k))} aria-sort={sk === k ? "descending" : "none"}>
      <span className="inline-flex items-center gap-1">{children}{info && <span onClick={(e) => e.stopPropagation()}><InfoTip k={info} /></span>}{sk === k && <span className="text-accent">↓</span>}</span>
    </th>
  );
  return (
    <>
      <div className="overflow-x-auto">
        <table className="dt" data-testid="metrics-table">
          <thead><tr>
            <th className="l sticky-col">Fund</th>
            <Th k="aum">AUM</Th><Th k="holdings">Securities</Th><Th k="top10_w" info="top10">Top-10</Th><Th k="hhi" info="hhi">HHI</Th>
            <Th k="cash_w" info="cash">Cash</Th><Th k="turnover" info="turnover">Turnover</Th>
            <th className="l"><span className="inline-flex items-center gap-1">What it holds <InfoTip k="capMix" /></span></th>
          </tr></thead>
          <tbody>
            {sorted.map((s) => (
              <tr key={s.scheme} data-testid="metrics-row">
                <td className="l sticky-col">
                  <div className="flex items-center gap-2"><span className="font-medium max-w-[18rem] truncate" title={full(s.scheme)}>{full(s.scheme)}</span>{by.get(s.scheme) && <CatChip cat={by.get(s.scheme)!.category} />}</div>
                  <div className="text-[11px] text-muted">as on {s.as_of}</div>
                </td>
                <td className="num">{rupees(s.aum, mode)}</td>
                <td className="num">{s.holdings}</td>
                <td className="num">{s.top10_w.toFixed(1)}%</td>
                <td className="num">{s.hhi.toFixed(0)}</td>
                <td className="num">{s.cash_w.toFixed(1)}%</td>
                <td className="num">{s.turnover === null ? "—" : `${s.turnover.toFixed(1)}%`}</td>
                <td className="l min-w-[15rem]">
                  <HoverCard label={`What ${full(s.scheme)} holds`} width="w-80" placement="left-start" trigger={
                    <span className="block w-52">
                      <span className="flex h-2.5 rounded-full overflow-hidden bg-panel gap-px" data-testid="mixbar">
                        {MIX_ORDER.filter((k) => (s.cap_mix[k] ?? 0) > 0).map((k) => <span key={k} style={{ flexGrow: s.cap_mix[k], flexBasis: 0, minWidth: 4, background: MIX_COLOR[k] }} />)}
                      </span>
                      <span className="block text-[11px] text-muted num mt-1">L {(s.cap_mix["Large Cap"] ?? 0).toFixed(0)} · M {(s.cap_mix["Mid Cap"] ?? 0).toFixed(0)} · S {(s.cap_mix["Small Cap"] ?? 0).toFixed(0)} · <span className="text-accent">details</span></span>
                    </span>
                  }>
                    <div className="font-semibold mb-0.5">{full(s.scheme)}</div>
                    <div className="text-[12px] text-muted mb-3">as on {s.as_of} · AUM {rupees(s.aum, mode)}</div>
                    <BarList items={MIX_ORDER.filter((k) => (s.cap_mix[k] ?? 0) !== 0).map((k) => ({ label: k, value: s.cap_mix[k], color: MIX_COLOR[k], sub: rupees((s.aum * s.cap_mix[k]) / 100, mode) }))} />
                    <div className="text-[11px] text-muted mt-3">Market-cap classes from AMFI&apos;s list for the six months to {capPeriod}.</div>
                  </HoverCard>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="flex flex-wrap gap-3 text-[11px] text-muted px-4 py-2.5 border-t border-line">{MIX_ORDER.map((k) => (
        <span key={k} className="inline-flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-sm inline-block" style={{ background: MIX_COLOR[k] }} />{k}</span>))}</div>
    </>
  );
}

/* ================================================================== 2. Find funds similar to one fund */
function SimilarView({ params, setParam }: ViewProps) {
  const { by, full } = useNames();
  const target = params.get("s") ?? "";
  const scope = params.get("scope") ?? "all";
  const month = params.get("m") ?? "";
  const [data, setData] = useState<Similar | null>(null);

  useEffect(() => {
    if (!target) { setData(null); return; }
    const q = new URLSearchParams({ scheme: target });
    if (month) q.set("month", month);
    setData(null);
    fetch(`/api/overlap/similar?${q}`).then((r) => r.json()).then(setData);
  }, [target, month]);

  const t = by.get(target);
  const rows = useMemo(() => (data?.rows ?? []).filter((r) => {
    const f = by.get(r.scheme);
    if (scope === "nps") return f?.universe === "nps";
    if (scope === "mf") return f?.universe === "mf";
    if (scope === "cat") return f?.category === t?.category;
    return true;
  }), [data, scope, by, t]);
  const max = Math.max(1, ...rows.map((r) => r.overlap_w));

  return (
    <>
      <HowTo items={[{ title: "Find similar funds", body: "Pick any fund. Every other fund loaded for the same month is ranked by how much of the same portfolio it holds. Use it to spot a cheaper twin, or to check that a second fund really adds something different." }, { k: "overlap" }, { k: "sameMonth" }]} />
      <div className="card p-3 mb-4 flex flex-wrap items-center gap-2" data-testid="similar-controls">
        <span className="text-[13px] font-medium">Fund</span>
        <FundPicker mode="single" label="Fund to match" universe="all" value={target} onChange={(k) => setParam({ s: k, m: null })} placeholder="Choose a fund…" />
        <Segmented label="Compare against" value={scope} onChange={(v) => setParam({ scope: v === "all" ? null : v })}
          options={[{ value: "all", label: "All funds" }, { value: "cat", label: "Same category" }, { value: "mf", label: "Mutual funds" }, { value: "nps", label: "NPS" }]} />
        {data && (
          <label className="ml-auto text-[13px] text-muted flex items-center gap-1.5">Month
            <select aria-label="Month" value={month || data.month} onChange={(e) => setParam({ m: e.target.value })} className="input">
              {data.months.slice().reverse().map((m) => <option key={m} value={m}>{monthLabel(m)}</option>)}
            </select></label>
        )}
      </div>
      {!target && <div className="card"><Empty>Choose a fund to see which funds own the most of the same companies.</Empty></div>}
      {target && !data && <div className="card"><Empty>Comparing with every fund…</Empty></div>}
      {data && (
        <Card title={<span>Most similar to <b className="font-semibold">{full(target)}</b></span>} pad={false}
          actions={<span className="text-[12px] text-muted">{rows.length} funds · {monthLabel(data.month)}</span>}>
          <table className="dt" data-testid="similar-table">
            <thead><tr><th>#</th><th className="l">Fund</th><th className="l w-[40%]"><span className="inline-flex items-center gap-1">Overlap <InfoTip k="overlap" /></span></th><th>Shared</th><th>Of this fund in shared names</th><th /></tr></thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={r.scheme} data-testid="similar-row">
                  <td className="num text-muted">{i + 1}</td>
                  <td className="l"><div className="flex items-center gap-2"><span className="font-medium max-w-[20rem] truncate" title={full(r.scheme)}>{full(r.scheme)}</span>{by.get(r.scheme) && <CatChip cat={by.get(r.scheme)!.category} />}</div></td>
                  <td className="l">
                    <div className="flex items-center gap-2">
                      <div className="flex-1 h-2 rounded-full bg-panel overflow-hidden"><div className="h-full rounded-full bg-accent" style={{ width: `${(r.overlap_w / max) * 100}%` }} /></div>
                      <span className={`num font-semibold w-14 text-right ${r.overlap_w >= OVERLAP_HIGH ? "text-neg" : ""}`}>{r.overlap_w.toFixed(1)}%</span>
                    </div>
                  </td>
                  <td className="num">{r.common}</td>
                  <td className="num">{r.target_in_common_w.toFixed(1)}%</td>
                  <td><Link className="text-accent text-[12px] whitespace-nowrap" href={`/analytics?f=${encodeURIComponent(`${target},${r.scheme}`)}&p=${encodeURIComponent(`${target}|${r.scheme}`)}`}>Compare →</Link></td>
                </tr>
              ))}
            </tbody>
          </table>
          {rows.length === 0 && <Empty>No fund in this group for {monthLabel(data.month)}.</Empty>}
        </Card>
      )}
    </>
  );
}

/* ================================================================== 3. Metrics for every fund, filterable */
function MetricsView({ params, setParam }: ViewProps) {
  const [mode] = useNumMode();
  const { by, full } = useNames();
  const universe = (params.get("u") as "nps" | "mf") || "mf";
  const cats = useMemo(() => new Set((params.get("cat") ?? "").split(",").filter(Boolean)), [params]);
  const house = params.get("h") ?? "";
  const sort = (params.get("sort") as MetricKey) || "aum";
  const [data, setData] = useState<A | null>(null);
  const [q, setQ] = useState("");

  useEffect(() => {
    setData(null);
    fetch(`/api/analytics?universe=${universe}&pairs=false`).then((r) => r.json()).then(setData);
  }, [universe]);

  const rows = useMemo(() => (data?.schemes ?? []).filter((s) => {
    const f = by.get(s.scheme);
    return (!cats.size || (f && cats.has(f.category))) && (!house || f?.pf === house) && (!q || full(s.scheme).toLowerCase().includes(q.toLowerCase()));
  }), [data, by, cats, house, q, full]);
  const houses = useMemo(() => [...new Set((data?.schemes ?? []).map((s) => by.get(s.scheme)?.pf).filter(Boolean) as string[])].sort((x, y) => x.localeCompare(y, undefined, { sensitivity: "base" })), [data, by]);
  const counts = useMemo(() => { const m = new Map<string, number>(); (data?.schemes ?? []).forEach((s) => { const c = by.get(s.scheme)?.category; if (c) m.set(c, (m.get(c) ?? 0) + 1); }); return m; }, [data, by]);

  return (
    <>
      <div className="card p-3 mb-4 flex flex-wrap items-center gap-2">
        <Segmented label="Universe" value={universe} onChange={(v) => setParam({ u: v === "mf" ? null : v, cat: null, h: null })}
          options={[{ value: "mf", label: "Mutual funds" }, { value: "nps", label: "NPS E Tier I" }]} />
        {universe === "mf" && CATEGORIES.filter((c) => counts.has(c.key)).map((c) => {
          const on = cats.has(c.key);
          return (
            <button key={c.key} aria-pressed={on} data-testid={`metrics-cat-${c.key}`}
              onClick={() => { const s = new Set(cats); if (on) s.delete(c.key); else s.add(c.key); setParam({ cat: [...s].join(",") || null }); }}
              className="h-7 px-2 rounded-md text-[12px] font-medium" style={{ color: on ? "#fff" : c.color, background: on ? c.color : `${c.color}1a`, border: `1px solid ${c.color}66` }}>
              {c.label} <span className="opacity-75">{counts.get(c.key)}</span>
            </button>
          );
        })}
        {universe === "mf" && (
          <select aria-label="Fund house" value={house} onChange={(e) => setParam({ h: e.target.value || null })} className="input">
            <option value="">All fund houses</option>{houses.map((h) => <option key={h}>{h}</option>)}
          </select>
        )}
        <input aria-label="Search funds" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search…" className="input w-44" />
        <span className="ml-auto text-[12px] text-muted">{data ? `${rows.length} of ${data.schemes.length} funds · ${data.month ? monthLabel(data.month) : ""}` : ""}</span>
      </div>
      {!data ? <div className="card"><Empty>Loading…</Empty></div> : (
        <>
          {(data.missing_schemes?.length ?? 0) > 0 && (
            <div className="card px-4 py-2.5 mb-3 text-[13px] text-muted">{data.missing_schemes!.length} fund(s) have no portfolio for {data.month ? monthLabel(data.month) : "this month"} yet and are not shown (months are never mixed).</div>
          )}
          <Card pad={false}>
            <MetricsTable rows={rows} full={full} by={by} mode={mode} capPeriod={data.cap_list_period} sortKey={sort} onSort={(k) => setParam({ sort: k === "aum" ? null : k })} />
          </Card>
        </>
      )}
    </>
  );
}

export default function AnalyticsPage() {
  return <Suspense fallback={<div className="text-muted">Loading…</div>}><OverlapInner /></Suspense>;
}
