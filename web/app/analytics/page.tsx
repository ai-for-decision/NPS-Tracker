"use client";

import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { monthLabel, rupees, useNumMode } from "@/lib/money";
import type { GlossaryKey } from "@/lib/glossary";
import { BarList, Card, Empty, HoverCard, HowTo, InfoTip, MultiSelect, PageHeader, Segmented } from "@/components/ui";

interface SchemeM {
  scheme: string; pf: string; family: string; as_of: string; aum: number; holdings: number; top10_w: number;
  hhi: number; cash_w: number; turnover: number | null; cap_mix: Record<string, number>;
}
interface Pair { a: string; b: string; overlap_w: number; common: number; jaccard: number }
interface A {
  month: string | null; complete_months: string[]; cap_list_period: string | null; available: { scheme: string; pf: string; family: string }[];
  chosen: string[]; schemes: SchemeM[]; matrix: Pair[];
}
interface Detail {
  overlap_w: number; common: number; only_a: number; only_b: number; jaccard: number;
  common_rows: { name: string; isin: string; w_a: number; w_b: number; min_w: number }[];
  only_a_rows: { name: string; w: number }[]; only_b_rows: { name: string; w: number }[];
}

const MIX_ORDER = ["Large Cap", "Mid Cap", "Small Cap", "Not in AMFI list", "REIT / InvIT", "Equity ETFs & funds",
  "Gold & silver ETFs", "Liquid & overnight funds", "Cash & TREPS"];
const MIX_COLOR: Record<string, string> = {
  "Large Cap": "#2b59c3", "Mid Cap": "#2f9e6f", "Small Cap": "#e0a030", "Not in AMFI list": "#8e6cc9",
  "REIT / InvIT": "#1aa1a6", "Equity ETFs & funds": "#5b7bd6", "Gold & silver ETFs": "#c9a227",
  "Liquid & overnight funds": "#9aa6b6", "Cash & TREPS": "#c3cad4",
};
type MetricKey = "aum" | "holdings" | "top10_w" | "hhi" | "cash_w" | "turnover";

function AnalyticsInner() {
  const [mode] = useNumMode();
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const universe = (params.get("u") as "nps" | "mf") || "nps";
  const month = params.get("month") ?? "";
  const fundSel = useMemo(() => new Set((params.get("f") ?? "").split(",").filter(Boolean)), [params]);
  const sort = (params.get("sort") as MetricKey) || "aum";
  const [data, setData] = useState<A | null>(null);
  const [pair, setPair] = useState<[string, string] | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);

  const setParam = useCallback((u: Record<string, string | null>) => {
    const p = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(u)) { if (v === null || v === "") p.delete(k); else p.set(k, v); }
    router.replace(p.toString() ? `${pathname}?${p}` : pathname, { scroll: false });
  }, [params, pathname, router]);

  useEffect(() => {
    const q = new URLSearchParams({ universe });
    if (month) q.set("month", month);
    if (fundSel.size) q.set("schemes", [...fundSel].join(","));
    fetch(`/api/analytics?${q}`).then((r) => r.json()).then((d: A) => {
      setData(d);
      const top = [...d.matrix].sort((x, y) => y.overlap_w - x.overlap_w)[0];
      setPair((p) => (p && d.schemes.some((s) => s.scheme === p[0]) && d.schemes.some((s) => s.scheme === p[1]) ? p : top ? [top.a, top.b] : null));
    });
  }, [universe, month, fundSel]);
  useEffect(() => {
    if (!pair || !data?.month) return;
    setDetail(null);
    fetch(`/api/overlap?a=${encodeURIComponent(pair[0])}&b=${encodeURIComponent(pair[1])}&month=${data.month}`).then((r) => r.json()).then(setDetail);
  }, [pair, data?.month]);

  const schemes = useMemo(() => {
    const s = [...(data?.schemes ?? [])];
    return s.sort((a, b) => ((b[sort] ?? -1) as number) - ((a[sort] ?? -1) as number));
  }, [data, sort]);
  const keys = schemes.map((s) => s.scheme);
  const name = (k: string) => data?.schemes.find((s) => s.scheme === k)?.pf ?? k;
  const cell = (a: string, b: string) => data?.matrix.find((m) => (m.a === a && m.b === b) || (m.a === b && m.b === a));
  const SortTh = ({ k, children, info }: { k: MetricKey; children: React.ReactNode; info?: GlossaryKey }) => (
    <th className="th-sort" onClick={() => setParam({ sort: k === "aum" ? null : k })} aria-sort={sort === k ? "descending" : "none"}>
      <span className="inline-flex items-center gap-1">{children}{info && <span onClick={(e) => e.stopPropagation()}><InfoTip k={info} /></span>}{sort === k && <span className="text-accent">↓</span>}</span>
    </th>
  );

  return (
    <div>
      <PageHeader title="Overlap & metrics" subtitle={<>How alike the funds are, and how each one is built · {data?.month ? <b className="text-fg font-medium">{monthLabel(data.month)}</b> : "—"}</>}>
        <Segmented label="Universe" value={universe} onChange={(v) => setParam({ u: v === "nps" ? null : v, f: null, month: null })}
          options={[{ value: "nps", label: "NPS E Tier I" }, { value: "mf", label: "Small-cap MFs (demo)" }]} />
      </PageHeader>

      <HowTo items={[{ k: "overlap" }, { k: "hhi" }, { k: "top10" }, { k: "turnover" }, { k: "capMix" }, { k: "sameMonth" }]} />

      <div className="card p-3 mb-3 flex flex-wrap items-center gap-2">
        <MultiSelect label="Funds" allLabel="All funds" options={(data?.available ?? []).map((s) => ({ value: s.scheme, label: s.pf, hint: s.family }))}
          selected={fundSel} onChange={(s) => setParam({ f: [...s].join(",") || null, month: null })} searchable={false} />
        <select aria-label="Month" value={month || data?.month || ""} onChange={(e) => setParam({ month: e.target.value })} className="input">
          {(data?.complete_months ?? []).slice().reverse().map((m) => <option key={m} value={m}>{monthLabel(m)}</option>)}
        </select>
        <InfoTip k="sameMonth" />
        <span className="ml-auto text-[13px] text-muted">{data ? `${data.schemes.length} funds · market-cap list: six months to ${data.cap_list_period ?? "—"}` : ""}</span>
      </div>

      {!data && <div className="card"><Empty>Loading…</Empty></div>}
      {data && (
        <div className="space-y-4">
          <Card title="Fund metrics" pad={false} actions={<span className="text-[12px] text-muted">Click a column to sort</span>}>
            <div className="overflow-x-auto">
              <table className="dt">
                <thead><tr>
                  <th className="l">Fund</th>
                  <SortTh k="aum">AUM</SortTh>
                  <SortTh k="holdings">Securities</SortTh>
                  <SortTh k="top10_w" info="top10">Top-10</SortTh>
                  <SortTh k="hhi" info="hhi">HHI</SortTh>
                  <SortTh k="cash_w" info="cash">Cash & TREPS</SortTh>
                  <SortTh k="turnover" info="turnover">Turnover</SortTh>
                  <th className="l"><span className="inline-flex items-center gap-1">Market-cap mix <InfoTip k="capMix" /></span></th>
                </tr></thead>
                <tbody>
                  {schemes.map((s) => (
                    <tr key={s.scheme}>
                      <td className="l"><div className="font-medium">{s.pf}</div><div className="text-[11px] text-muted">{s.family} · as on {s.as_of}</div></td>
                      <td className="num">{rupees(s.aum, mode)}</td>
                      <td className="num">{s.holdings}</td>
                      <td className="num">{s.top10_w.toFixed(1)}%</td>
                      <td className="num">{s.hhi.toFixed(0)}</td>
                      <td className="num">{s.cash_w.toFixed(2)}%</td>
                      <td className="num">{s.turnover === null ? "—" : `${s.turnover.toFixed(2)}%`}</td>
                      <td className="l min-w-[16rem]">
                        <HoverCard label={`Market-cap and asset mix of ${s.pf}`} width="w-80" placement="left-start" trigger={
                          <span className="block w-56">
                            <span className="flex h-2.5 rounded-full overflow-hidden bg-panel gap-px" data-testid="mixbar">
                              {MIX_ORDER.filter((k) => (s.cap_mix[k] ?? 0) > 0).map((k) => (
                                <span key={k} style={{ flexGrow: s.cap_mix[k], flexBasis: 0, minWidth: 4, background: MIX_COLOR[k] }} />
                              ))}
                            </span>
                            <span className="block text-[11px] text-muted num mt-1">Large {(s.cap_mix["Large Cap"] ?? 0).toFixed(1)} · Mid {(s.cap_mix["Mid Cap"] ?? 0).toFixed(1)} · Small {(s.cap_mix["Small Cap"] ?? 0).toFixed(1)} · <span className="text-accent">details</span></span>
                          </span>
                        }>
                          <div className="font-semibold mb-0.5">{s.pf} · what the fund holds</div>
                          <div className="text-[12px] text-muted mb-3">{s.family} · as on {s.as_of} · AUM {rupees(s.aum, mode)}</div>
                          <BarList items={MIX_ORDER.filter((k) => (s.cap_mix[k] ?? 0) !== 0).map((k) => ({
                            label: k, value: s.cap_mix[k], color: MIX_COLOR[k], sub: rupees((s.aum * s.cap_mix[k]) / 100, mode),
                          }))} />
                          <div className="text-[11px] text-muted mt-3">Market-cap classes from AMFI&apos;s list for the six months to {data.cap_list_period}. Every slice is shown, however small.</div>
                        </HoverCard>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="flex flex-wrap gap-3 text-[12px] text-muted px-4 py-2.5 border-t border-line">{MIX_ORDER.map((k) => (
              <span key={k} className="inline-flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-sm inline-block" style={{ background: MIX_COLOR[k] }} />{k}</span>))}</div>
          </Card>

          <div className="grid xl:grid-cols-[auto,1fr] gap-4 items-start">
            <Card title="Overlap" info="overlap">
              {keys.length < 2 ? <Empty>Choose at least two funds.</Empty> : (
                <div className="overflow-x-auto">
                  <table className="border-separate border-spacing-1 text-[13px]">
                    <thead><tr><th />{keys.map((k) => <th key={k} className="px-1 text-muted font-medium text-[12px] max-w-[5.5rem] truncate">{name(k)}</th>)}</tr></thead>
                    <tbody>
                      {keys.map((a) => (
                        <tr key={a}>
                          <th className="pr-2 text-right text-muted font-medium text-[12px] whitespace-nowrap">{name(a)}</th>
                          {keys.map((b) => {
                            if (a === b) return <td key={b} className="w-[5.5rem] h-10 text-center text-subtle">—</td>;
                            const c = cell(a, b);
                            if (!c) return <td key={b} />;
                            const on = pair && ((pair[0] === a && pair[1] === b) || (pair[0] === b && pair[1] === a));
                            return (
                              <td key={b}>
                                <button onClick={() => setPair([a, b])} aria-pressed={!!on}
                                  className={`w-[5.5rem] h-10 rounded-md num ${on ? "ring-2 ring-fg" : ""} ${c.overlap_w > 45 ? "text-white" : ""}`}
                                  style={{ background: `color-mix(in srgb, var(--accent) ${Math.round(c.overlap_w)}%, var(--panel))` }}
                                  title={`${name(a)} × ${name(b)}: ${c.overlap_w}% overlap, ${c.common} shared`}>
                                  {c.overlap_w.toFixed(0)}%
                                </button>
                              </td>
                            );
                          })}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  <div className="text-[12px] text-muted mt-2">Darker = more alike. Click a cell to compare that pair.</div>
                </div>
              )}
            </Card>

            <Card title={pair ? <>Compare <span className="text-accent">{name(pair[0])}</span> × <span className="text-accent">{name(pair[1])}</span></> : "Compare a pair"}
              actions={keys.length >= 2 ? (
                <div className="flex items-center gap-1">
                  {[0, 1].map((i) => (
                    <select key={i} aria-label={`Fund ${i + 1}`} className="input h-7" value={pair?.[i] ?? ""}
                      onChange={(e) => { const p: [string, string] = pair ? [pair[0], pair[1]] : [keys[0], keys[1]]; p[i] = e.target.value; if (p[0] !== p[1]) setPair(p); }}>
                      {keys.map((k) => <option key={k} value={k}>{name(k)}</option>)}
                    </select>
                  ))}
                </div>
              ) : undefined}>
              {!pair ? <Empty>Pick two funds.</Empty> : !detail ? <Empty>Loading…</Empty> : (
                <>
                  <div className="flex flex-wrap gap-6 mb-4 text-[13px]">
                    <div><div className="text-muted">Overlap</div><div className="text-[22px] font-semibold num">{detail.overlap_w}%</div></div>
                    <div><div className="text-muted">Shared securities</div><div className="text-[22px] font-semibold num">{detail.common}</div></div>
                    <div><div className="text-muted">Only in {name(pair[0])}</div><div className="text-[22px] font-semibold num">{detail.only_a}</div></div>
                    <div><div className="text-muted">Only in {name(pair[1])}</div><div className="text-[22px] font-semibold num">{detail.only_b}</div></div>
                  </div>
                  <div className="grid lg:grid-cols-3 gap-5 text-[13px]">
                    <div>
                      <h3 className="font-medium mb-1.5">Biggest shared positions</h3>
                      <table className="w-full"><thead><tr className="text-muted text-[12px]"><th className="text-left font-medium">Security</th><th className="text-right font-medium">{name(pair[0])}</th><th className="text-right font-medium">{name(pair[1])}</th></tr></thead>
                        <tbody>{detail.common_rows.slice(0, 15).map((r) => (
                          <tr key={r.isin} className="border-t border-line"><td className="py-1 pr-2 truncate max-w-[11rem]" title={r.name}>{r.name}</td><td className="text-right num">{r.w_a.toFixed(2)}%</td><td className="text-right num">{r.w_b.toFixed(2)}%</td></tr>))}</tbody></table>
                    </div>
                    {[{ t: `Only in ${name(pair[0])}`, rows: detail.only_a_rows }, { t: `Only in ${name(pair[1])}`, rows: detail.only_b_rows }].map((g) => (
                      <div key={g.t}>
                        <h3 className="font-medium mb-1.5">{g.t}</h3>
                        <table className="w-full"><tbody>{g.rows.slice(0, 12).map((r) => (
                          <tr key={r.name} className="border-t border-line"><td className="py-1 pr-2 truncate max-w-[13rem]" title={r.name}>{r.name}</td><td className="text-right num">{r.w.toFixed(2)}%</td></tr>))}</tbody></table>
                      </div>
                    ))}
                  </div>
                </>
              )}
            </Card>
          </div>
        </div>
      )}
    </div>
  );
}

export default function AnalyticsPage() {
  return <Suspense fallback={<div className="text-muted">Loading…</div>}><AnalyticsInner /></Suspense>;
}
