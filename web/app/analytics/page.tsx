"use client";

import { useEffect, useMemo, useState } from "react";
import { Nav } from "@/components/Nav";
import { monthLabel, rupees, useNumMode } from "@/lib/money";

interface SchemeM {
  scheme: string; pf: string; family: string; as_of: string; aum: number; holdings: number; top10_w: number;
  hhi: number; cash_w: number; turnover: number | null; cap_mix: Record<string, number>;
}
interface Pair { a: string; b: string; overlap_w: number; common: number; jaccard: number }
interface A {
  month: string | null; complete_months: string[]; cap_list_period: string | null; missing_schemes: string[];
  schemes: SchemeM[]; matrix: Pair[];
}
interface Detail {
  overlap_w: number; common: number; only_a: number; only_b: number; jaccard: number;
  common_rows: { name: string; isin: string; w_a: number; w_b: number; min_w: number }[];
  only_a_rows: { name: string; w: number }[]; only_b_rows: { name: string; w: number }[];
}

const MIX_ORDER = ["Large Cap", "Mid Cap", "Small Cap", "Not in AMFI list", "REIT / InvIT", "MF / ETF units", "Cash & TREPS"];
const MIX_COLOR: Record<string, string> = {
  "Large Cap": "#3e63dd", "Mid Cap": "#30a46c", "Small Cap": "#f5a524", "Not in AMFI list": "#8e4ec6",
  "REIT / InvIT": "#12a594", "MF / ETF units": "#94a3b8", "Cash & TREPS": "#cbd5e1",
};

export default function AnalyticsPage() {
  const [mode, setMode] = useNumMode();
  const [month, setMonth] = useState("");
  const [universe, setUniverse] = useState<"nps" | "mf">("nps");
  const [data, setData] = useState<A | null>(null);
  const [pair, setPair] = useState<[string, string] | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);
  useEffect(() => {
    fetch(`/api/analytics?universe=${universe}${month ? `&month=${month}` : ""}`).then((r) => r.json()).then((d: A) => {
      setData(d);
      if (d.matrix.length) { const top = [...d.matrix].sort((x, y) => y.overlap_w - x.overlap_w)[0]; setPair([top.a, top.b]); }
    });
  }, [month, universe]);
  useEffect(() => {
    if (!pair || !data?.month) return;
    setDetail(null);
    fetch(`/api/overlap?a=${encodeURIComponent(pair[0])}&b=${encodeURIComponent(pair[1])}&month=${data.month}`).then((r) => r.json()).then(setDetail);
  }, [pair, data?.month]);
  const keys = useMemo(() => data?.schemes.map((s) => s.scheme) ?? [], [data]);
  const name = (k: string) => data?.schemes.find((s) => s.scheme === k)?.pf ?? k;
  const cell = (a: string, b: string) => data?.matrix.find((m) => (m.a === a && m.b === b) || (m.a === b && m.b === a));

  return (
    <div className="min-h-screen">
      <header className="border-b border-line px-4 py-2 flex flex-wrap items-center gap-4">
        <Nav />
        <div className="flex rounded border border-line overflow-hidden text-sm" role="group" aria-label="Universe">
          {(["nps", "mf"] as const).map((u) => (
            <button key={u} onClick={() => { setUniverse(u); setMonth(""); }}
              className={`px-2 py-1 ${universe === u ? "bg-accent-soft text-accent" : "hover:bg-panel"}`}>{u === "nps" ? "NPS E Tier I" : "Small-cap MFs (demo)"}</button>
          ))}
        </div>
        {data && (
          <select aria-label="Month" value={month || data.month || ""} onChange={(e) => setMonth(e.target.value)}
            className="border border-line bg-panel rounded px-2 py-1 text-sm">
            {data.complete_months.slice().reverse().map((m) => <option key={m} value={m}>{monthLabel(m)}</option>)}
          </select>
        )}
        <button onClick={() => setMode(mode === "in" ? "intl" : "in")} className="ml-auto border border-line rounded px-2 py-1 text-sm">
          {mode === "in" ? "₹ L / Cr" : "₹ K / M / B"}</button>
      </header>
      {!data && <div className="p-4 text-muted">Loading…</div>}
      {data && (
        <div className="p-4 space-y-8 max-w-6xl">
          <section>
            <h2 className="font-semibold mb-1">Scheme metrics · {data.month ? monthLabel(data.month) : ""}</h2>
            <p className="text-xs text-muted mb-2">Only months in which every loaded scheme has published. Market-cap classes: AMFI list for the six months ended {data.cap_list_period ?? "—"} (SEBI: top 100 large, 101–250 mid, rest small). Turnover = min(buys, sells) ÷ average AUM, for this month only.</p>
            <div className="overflow-x-auto"><table className="text-sm w-full border-separate border-spacing-0 whitespace-nowrap">
              <thead><tr>{["Scheme", "AUM", "Securities", "Top-10 weight", "Concentration (HHI)", "Cash & TREPS", "Turnover (month)", "Cap mix"].map((h, i) => (
                <th key={h} className={`px-2 py-1.5 border-b border-line font-medium text-muted ${i === 0 || i === 7 ? "text-left" : "text-right"}`}>{h}</th>))}</tr></thead>
              <tbody>
                {data.schemes.map((s) => (
                  <tr key={s.scheme}>
                    <td className="px-2 py-1.5 border-b border-line"><div className="font-medium">{s.pf}</div><div className="text-[11px] text-muted">{s.family} · as on {s.as_of}</div></td>
                    <td className="px-2 py-1.5 border-b border-line text-right num">{rupees(s.aum, mode)}</td>
                    <td className="px-2 py-1.5 border-b border-line text-right num">{s.holdings}</td>
                    <td className="px-2 py-1.5 border-b border-line text-right num">{s.top10_w.toFixed(2)}%</td>
                    <td className="px-2 py-1.5 border-b border-line text-right num">{s.hhi.toFixed(0)}</td>
                    <td className="px-2 py-1.5 border-b border-line text-right num">{s.cash_w.toFixed(2)}%</td>
                    <td className="px-2 py-1.5 border-b border-line text-right num">{s.turnover === null ? "—" : `${s.turnover.toFixed(2)}%`}</td>
                    <td className="px-2 py-1.5 border-b border-line min-w-[14rem] w-72">
                      <div className="flex h-3 rounded overflow-hidden" aria-label="Market-cap mix">
                        {MIX_ORDER.filter((k) => s.cap_mix[k]).map((k) => (
                          <div key={k} title={`${k}: ${s.cap_mix[k].toFixed(2)}%`} style={{ width: `${Math.max(0, s.cap_mix[k])}%`, background: MIX_COLOR[k] }} />
                        ))}
                      </div>
                      <div className="text-[11px] text-muted num mt-0.5">L {(s.cap_mix["Large Cap"] ?? 0).toFixed(1)} · M {(s.cap_mix["Mid Cap"] ?? 0).toFixed(1)} · S {(s.cap_mix["Small Cap"] ?? 0).toFixed(1)}</div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table></div>
            <div className="flex flex-wrap gap-3 text-xs text-muted mt-1">{MIX_ORDER.map((k) => (
              <span key={k} className="inline-flex items-center gap-1"><span className="w-2.5 h-2.5 rounded-sm inline-block" style={{ background: MIX_COLOR[k] }} />{k}</span>))}</div>
          </section>

          <section>
            <h2 className="font-semibold mb-1">Portfolio overlap</h2>
            <p className="text-xs text-muted mb-2">Overlap = sum over shared securities of the smaller of the two weights (cash and TREPS excluded). Click a cell for details.</p>
            <div className="overflow-x-auto"><table className="text-sm border-separate border-spacing-1">
              <thead><tr><th />{keys.map((k) => <th key={k} className="px-2 text-muted font-medium">{name(k)}</th>)}</tr></thead>
              <tbody>
                {keys.map((a) => (
                  <tr key={a}>
                    <th className="pr-2 text-right text-muted font-medium">{name(a)}</th>
                    {keys.map((b) => {
                      if (a === b) return <td key={b} className="w-20 h-10 text-center text-muted">—</td>;
                      const c = cell(a, b)!;
                      const on = pair && ((pair[0] === a && pair[1] === b) || (pair[0] === b && pair[1] === a));
                      return (
                        <td key={b}>
                          <button onClick={() => setPair([a, b])} aria-pressed={!!on}
                            className={`w-20 h-10 rounded num text-sm ${on ? "ring-2 ring-fg" : ""}`}
                            style={{ background: `color-mix(in srgb, var(--accent) ${Math.round(c.overlap_w)}%, transparent)` }}
                            title={`${name(a)} × ${name(b)}: ${c.overlap_w}% overlap, ${c.common} shared securities`}>
                            {c.overlap_w.toFixed(0)}%
                          </button>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table></div>
          </section>

          {pair && (
            <section>
              <h2 className="font-semibold mb-1">{name(pair[0])} × {name(pair[1])}</h2>
              {!detail ? <div className="text-muted">Loading…</div> : (
                <>
                  <p className="text-sm mb-2"><b className="num">{detail.overlap_w}%</b> overlap · {detail.common} shared · {detail.only_a} only in {name(pair[0])} · {detail.only_b} only in {name(pair[1])}</p>
                  <div className="grid md:grid-cols-3 gap-4 text-sm">
                    <div className="md:col-span-1">
                      <h3 className="font-medium mb-1">Shared (by overlap)</h3>
                      <table className="w-full"><thead><tr className="text-muted"><th className="text-left">Security</th><th className="text-right">{name(pair[0])}</th><th className="text-right">{name(pair[1])}</th></tr></thead>
                        <tbody>{detail.common_rows.slice(0, 25).map((r) => (
                          <tr key={r.isin}><td className="py-0.5 pr-2 truncate max-w-[12rem]" title={r.name}>{r.name}</td><td className="text-right num">{r.w_a.toFixed(2)}%</td><td className="text-right num">{r.w_b.toFixed(2)}%</td></tr>))}</tbody></table>
                    </div>
                    {[{ t: `Only in ${name(pair[0])}`, rows: detail.only_a_rows }, { t: `Only in ${name(pair[1])}`, rows: detail.only_b_rows }].map((g) => (
                      <div key={g.t}>
                        <h3 className="font-medium mb-1">{g.t}</h3>
                        <table className="w-full"><tbody>{g.rows.slice(0, 15).map((r) => (
                          <tr key={r.name}><td className="py-0.5 pr-2 truncate max-w-[14rem]" title={r.name}>{r.name}</td><td className="text-right num">{r.w.toFixed(2)}%</td></tr>))}</tbody></table>
                      </div>
                    ))}
                  </div>
                </>
              )}
            </section>
          )}
        </div>
      )}
    </div>
  );
}
