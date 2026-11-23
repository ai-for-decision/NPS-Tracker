"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Nav } from "./Nav";
import { Sparkline } from "./Sparkline";
import { HoldingPopup, statusLabel } from "./HoldingPopup";
import { Rule, RulesPanel, evalRules } from "./RulesPanel";
import { NumMode, count, monthLabel, pp, rupees, useNumMode } from "@/lib/money";

interface Change {
  status: string; negligible_base: boolean; estimated: boolean; prev_month: string | null;
  q: number | null; q_prev: number | null; dq: number | null; dq_pct: number | null; v: number | null; v_prev: number | null;
  dv: number | null; flow: number | null; price_effect: number | null; w: number | null; w_prev: number | null;
  passive_w: number | null; active_dw: number | null; months_held: number; rank: number | null;
  holders: number | null; holders_of: number | null; notes: string | null;
}
export interface TRow {
  instrument_id: number; name: string; isin: string | null; asset_type: string; group: string; industry: string | null;
  cells: Record<string, { w: number | null; q: number | null; v: number | null; status: string }>;
  change: Change | null; spark: number[];
}
interface TData {
  scheme: string; pf: string; family: string; months: string[]; as_of: Record<string, string>; latest: string;
  rows: TRow[]; group_totals: Record<string, Record<string, { w: number; v: number }>>;
  grand: Record<string, { w: number; aum: number; as_of: string }>;
}
interface SchemeInfo {
  scheme_key: string; pf: string; family: string; months: { month: string; as_of: string }[];
  quarantined: { month: string; reason: string }[]; flagged: { month: string; reason: string }[];
}

const SORTS: Record<string, { label: string; key: (r: TRow) => number }> = {
  flow: { label: "|Flow ₹| (money traded)", key: (r) => Math.abs(r.change?.flow ?? 0) },
  active: { label: "|Active Δ weight|", key: (r) => Math.abs(r.change?.active_dw ?? 0) },
  dq: { label: "|Δ shares %|", key: (r) => Math.abs(r.change?.dq_pct ?? 0) },
  value: { label: "Value", key: (r) => r.change?.v ?? 0 },
  new: { label: "NEW first", key: (r) => (["NEW", "REENTRY"].includes(r.change?.status ?? "") ? 1e18 : 0) + Math.abs(r.change?.flow ?? 0) },
  exit: { label: "EXIT first", key: (r) => (r.change?.status === "EXIT" ? 1e18 : 0) + Math.abs(r.change?.flow ?? 0) },
  held: { label: "Months held", key: (r) => r.change?.months_held ?? 0 },
};
const STATUS_STYLE: Record<string, string> = {
  NEW: "text-pos", REENTRY: "text-pos", ADD: "text-pos", EXIT: "text-neg", TRIM: "text-neg", HOLD: "text-muted", NA: "text-muted",
};

export default function Tracker() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const [mode, setMode] = useNumMode();
  const [schemes, setSchemes] = useState<SchemeInfo[] | null>(null);
  const [data, setData] = useState<TData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [rules, setRules] = useState<Rule[]>([]);
  const [showRules, setShowRules] = useState(false);
  const [active, setActive] = useState(0);
  const bodyRef = useRef<HTMLTableSectionElement>(null);

  const scheme = params.get("scheme") ?? "";
  const view = params.get("view") === "compact" ? "compact" : "wide";
  const nMonths = Number(params.get("m") ?? 4);
  const month = params.get("month") ?? "";
  const sort = params.get("sort") && SORTS[params.get("sort")!] ? params.get("sort")! : "flow";
  const group = params.get("g") ?? "all";

  const setParam = useCallback((u: Record<string, string | null>) => {
    const p = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(u)) { if (v === null || v === "") p.delete(k); else p.set(k, v); }
    router.replace(`${pathname}?${p.toString()}`, { scroll: false });
  }, [params, pathname, router]);

  useEffect(() => {
    fetch("/api/holdings/schemes").then((r) => r.json()).then((s: SchemeInfo[]) => {
      setSchemes(s);
      if (!scheme && s.length) setParam({ scheme: s[0].scheme_key });
    }).catch((e) => setError(String(e)));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!scheme) return;
    setData(null);
    const q = new URLSearchParams({ scheme, months: String(nMonths) });
    if (month) q.set("month", month);
    fetch(`/api/tracker?${q}`).then(async (r) => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); })
      .then(setData).catch((e) => setError(String(e?.message ?? e)));
  }, [scheme, nMonths, month]);

  const info = schemes?.find((s) => s.scheme_key === scheme);
  const groups = useMemo(() => {
    const c = new Map<string, number>();
    data?.rows.forEach((r) => c.set(r.group, (c.get(r.group) ?? 0) + 1));
    return [...c.entries()];
  }, [data]);
  const rows = useMemo(() => {
    if (!data) return [];
    const k = SORTS[sort].key;
    return data.rows.filter((r) => group === "all" || r.group === group).sort((a, b) => k(b) - k(a));
  }, [data, sort, group]);
  const fired = useMemo(() => new Map(rows.map((r) => [r.instrument_id, evalRules(rules, r)])), [rows, rules]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.tagName === "INPUT" || (e.target as HTMLElement)?.tagName === "SELECT" || e.metaKey || e.ctrlKey) return;
      if (e.key === "j" || e.key === "k") {
        e.preventDefault();
        setActive((a) => Math.max(0, Math.min(rows.length - 1, a + (e.key === "j" ? 1 : -1))));
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [rows.length]);
  useEffect(() => { bodyRef.current?.querySelector(`[data-idx="${active}"]`)?.scrollIntoView({ block: "nearest" }); }, [active]);

  const latest = data?.latest ?? "";
  const grandLatest = data?.grand[latest];
  const reconciles = grandLatest ? Math.abs(grandLatest.w - 100) <= 0.5 : true;

  return (
    <div className="min-h-screen flex flex-col">
      <header className="border-b border-line px-4 py-2 flex flex-wrap items-center gap-x-4 gap-y-2">
        <Nav />
        <select aria-label="Scheme" value={scheme} onChange={(e) => setParam({ scheme: e.target.value, month: null })}
          className="border border-line bg-panel rounded px-2 py-1 text-sm">
          {schemes?.map((s) => <option key={s.scheme_key} value={s.scheme_key}>{s.pf} · {s.family}</option>)}
        </select>
        <select aria-label="Month" value={month || latest} onChange={(e) => setParam({ month: e.target.value })}
          className="border border-line bg-panel rounded px-2 py-1 text-sm">
          {info?.months.slice().reverse().map((m) => <option key={m.month} value={m.month}>{monthLabel(m.month)} (as on {m.as_of})</option>)}
        </select>
        <div className="flex rounded border border-line overflow-hidden text-sm" role="group" aria-label="View">
          {(["wide", "compact"] as const).map((v) => (
            <button key={v} onClick={() => setParam({ view: v === "wide" ? null : v })}
              className={`px-2 py-1 ${view === v ? "bg-accent-soft text-accent" : "hover:bg-panel"}`}>{v === "wide" ? "Wide" : "Compact"}</button>
          ))}
        </div>
        {view === "wide" && (
          <label className="text-sm text-muted flex items-center gap-1">Months
            <select value={nMonths} onChange={(e) => setParam({ m: e.target.value === "4" ? null : e.target.value })}
              className="border border-line bg-panel rounded px-1 py-1 text-fg">
              {[2, 3, 4, 6, 12, 24].map((n) => <option key={n}>{n}</option>)}
            </select></label>
        )}
        <label className="text-sm text-muted flex items-center gap-1">Sort
          <select value={sort} onChange={(e) => setParam({ sort: e.target.value === "flow" ? null : e.target.value })}
            className="border border-line bg-panel rounded px-1 py-1 text-fg">
            {Object.entries(SORTS).map(([k, s]) => <option key={k} value={k}>{s.label}</option>)}
          </select></label>
        <div className="ml-auto flex items-center gap-2 text-sm">
          <button onClick={() => setMode(mode === "in" ? "intl" : "in")} className="border border-line rounded px-2 py-1 hover:bg-panel"
            title="Number format">{mode === "in" ? "₹ L / Cr" : "₹ K / M / B"}</button>
          <button onClick={() => setShowRules((s) => !s)} aria-expanded={showRules}
            className={`border rounded px-2 py-1 ${showRules ? "border-accent text-accent" : "border-line hover:bg-panel"}`}>
            Rules{rules.length ? ` (${rules.length})` : ""}</button>
        </div>
      </header>

      {info && info.quarantined.length > 0 && (
        <div className="px-4 py-2 text-sm bg-[var(--row-hover)] border-b border-line">
          <b className="text-neg">Not loaded (quarantined):</b>{" "}
          {info.quarantined.map((q) => <span key={q.month} className="mr-3">{monthLabel(q.month)}: {q.reason}</span>)}
        </div>
      )}

      {info && info.flagged.length > 0 && (
        <div className="px-4 py-2 text-sm border-b border-line">
          <b className="text-neg">Loaded with a flag:</b>{" "}
          {info.flagged.map((q) => <span key={q.month} className="mr-3">{monthLabel(q.month)}: {q.reason}</span>)}
        </div>
      )}

      <div className="flex flex-1 min-h-0">
        <div className="flex-1 min-w-0 flex flex-col">
          <div className="px-4 py-2 flex flex-wrap items-center gap-2 text-sm border-b border-line">
            {data && <span className="text-muted">As on <b className="text-fg">{grandLatest?.as_of}</b> · AUM {rupees(grandLatest?.aum, mode)} ·{" "}
              changes vs {data.rows.find((r) => r.change?.prev_month)?.change?.prev_month ? monthLabel(data.rows.find((r) => r.change?.prev_month)!.change!.prev_month!) : "— (previous month not loaded)"}</span>}
            <div className="flex gap-1 ml-auto" role="tablist">
              <button role="tab" aria-selected={group === "all"} onClick={() => setParam({ g: null })}
                className={`rounded-full border px-2 py-0.5 text-xs ${group === "all" ? "bg-accent-soft border-accent text-accent" : "border-line"}`}>All {data?.rows.length ?? ""}</button>
              {groups.map(([g, n]) => (
                <button key={g} role="tab" aria-selected={group === g} onClick={() => setParam({ g })}
                  className={`rounded-full border px-2 py-0.5 text-xs ${group === g ? "bg-accent-soft border-accent text-accent" : "border-line"}`}>{g} {n}</button>
              ))}
            </div>
          </div>
          {error && <div className="p-4 text-neg">Could not load: {error}</div>}
          {!data && !error && <div className="p-4 text-muted">Loading…</div>}
          {data && (
            <div className="flex-1 overflow-auto">
              <table className="text-sm border-separate border-spacing-0 w-max min-w-full">
                <thead className="sticky top-0 z-20 bg-bg">
                  {view === "wide" ? (
                    <tr>
                      <th className="sticky left-0 z-30 bg-bg px-2 py-1.5 border-b border-line text-left font-medium text-muted">Holding</th>
                      {data.months.map((m) => <th key={m} className="px-2 py-1.5 border-b border-line text-right font-medium text-muted whitespace-nowrap">{monthLabel(m)}<div className="text-[10px] font-normal">% AUM · shares</div></th>)}
                      <th className="px-2 py-1.5 border-b border-line text-right font-medium text-muted">Flow ₹</th>
                      <th className="px-2 py-1.5 border-b border-line text-left font-medium text-muted">Status</th>
                    </tr>
                  ) : (
                    <tr>
                      {["Holding", "Weight trend", "Shares", "Value", "Δ shares", "Δ value", "Flow ₹", "Active Δw (pp)", "Months", "Status"].map((h, i) => (
                        <th key={h} className={`px-2 py-1.5 border-b border-line font-medium text-muted whitespace-nowrap ${i === 0 ? "sticky left-0 z-30 bg-bg text-left" : i === 9 ? "text-left" : "text-right"}`}>{h}</th>
                      ))}
                    </tr>
                  )}
                </thead>
                <tbody ref={bodyRef}>
                  {rows.map((r, idx) => {
                    const c = r.change;
                    const hits = fired.get(r.instrument_id) ?? [];
                    const edge = hits.length ? `inset 4px 0 0 ${hits[0].color}` : undefined;
                    const isActive = idx === active;
                    const bg = isActive ? "bg-[var(--row-active)]" : "bg-bg";
                    const nameCell = (
                      <td className={`sticky left-0 z-10 ${bg} px-2 py-1 border-b border-line`} style={{ boxShadow: edge }}
                        title={hits.length ? `Rules: ${hits.map((h) => h.name).join(", ")}` : undefined}>
                        <HoldingPopup scheme={data.scheme} month={data.latest} instrument={r.instrument_id} mode={mode}>
                          <span className="font-medium">{r.name}</span>
                        </HoldingPopup>
                        <div className="text-[11px] text-muted truncate max-w-[18rem]">{r.isin ?? r.group}{r.industry ? ` · ${r.industry}` : ""}</div>
                      </td>
                    );
                    const status = c ? statusLabel(c.status, c.negligible_base) : "—";
                    const statusCell = (
                      <td className={`px-2 py-1 border-b border-line whitespace-nowrap ${STATUS_STYLE[c?.status ?? ""] ?? ""}`}>
                        {status}{c?.estimated && <span className="text-neg" title="exit valued at last month's price"> *</span>}
                      </td>
                    );
                    return (
                      <tr key={r.instrument_id} data-idx={idx} onClick={() => setActive(idx)} className={isActive ? "bg-[var(--row-active)]" : "hover:bg-[var(--row-hover)]"}>
                        {nameCell}
                        {view === "wide" ? (
                          <>
                            {data.months.map((m) => {
                              const cell = r.cells[m];
                              return (
                                <td key={m} className="px-2 py-1 border-b border-line text-right num whitespace-nowrap">
                                  {cell && cell.w ? <><div>{pp(cell.w, 2, false)}%</div><div className="text-[11px] text-muted">{count(cell.q, mode)}</div></> : <span className="text-muted">—</span>}
                                </td>
                              );
                            })}
                            <td className={`px-2 py-1 border-b border-line text-right num ${(c?.flow ?? 0) > 0 ? "text-pos" : (c?.flow ?? 0) < 0 ? "text-neg" : ""}`}>{rupees(c?.flow, mode, true)}</td>
                            {statusCell}
                          </>
                        ) : (
                          <>
                            <td className="px-2 py-1 border-b border-line text-right"><Sparkline values={r.spark} width={70} height={20} /></td>
                            <td className="px-2 py-1 border-b border-line text-right num">{count(c?.q, mode)}</td>
                            <td className="px-2 py-1 border-b border-line text-right num">{rupees(c?.v, mode)}</td>
                            <td className="px-2 py-1 border-b border-line text-right num whitespace-nowrap">
                              {c?.negligible_base ? <span title="previous position was negligible">{count(c?.dq, mode, true)}</span>
                                : c?.dq_pct !== null && c?.dq_pct !== undefined ? `${pp(c.dq_pct, 1)}%` : count(c?.dq, mode, true)}</td>
                            <td className="px-2 py-1 border-b border-line text-right num">{rupees(c?.dv, mode, true)}</td>
                            <td className={`px-2 py-1 border-b border-line text-right num ${(c?.flow ?? 0) > 0 ? "text-pos" : (c?.flow ?? 0) < 0 ? "text-neg" : ""}`}>{rupees(c?.flow, mode, true)}</td>
                            <td className="px-2 py-1 border-b border-line text-right num">{pp(c?.active_dw, 3)}</td>
                            <td className="px-2 py-1 border-b border-line text-right num">{c?.months_held ?? "—"}</td>
                            {statusCell}
                          </>
                        )}
                      </tr>
                    );
                  })}
                </tbody>
                <tfoot>
                  {Object.entries(data.group_totals).filter(([g]) => group === "all" || g === group).map(([g, per]) => (
                    <tr key={g} className="bg-panel">
                      <td className="sticky left-0 z-10 bg-panel px-2 py-1 border-b border-line font-medium">{g} total</td>
                      {view === "wide"
                        ? <>{data.months.map((m) => <td key={m} className="px-2 py-1 border-b border-line text-right num">{per[m] ? `${pp(per[m].w, 2, false)}%` : "—"}</td>)}<td colSpan={2} className="border-b border-line" /></>
                        : <><td className="border-b border-line" /><td className="border-b border-line" /><td className="px-2 py-1 border-b border-line text-right num">{rupees(per[latest]?.v, mode)}</td><td colSpan={6} className="border-b border-line px-2 text-right num">{per[latest] ? `${pp(per[latest].w, 2, false)}% of AUM` : ""}</td></>}
                    </tr>
                  ))}
                  {group === "all" && (
                    <tr className={reconciles ? "bg-panel" : "bg-[var(--row-hover)]"}>
                      <td className="sticky left-0 z-10 bg-panel px-2 py-1 font-semibold">All holdings</td>
                      {view === "wide"
                        ? <>{data.months.map((m) => {
                            const ok = Math.abs(data.grand[m].w - 100) <= 0.5;
                            return <td key={m} className={`px-2 py-1 text-right num font-semibold ${ok ? "" : "text-neg"}`} title={ok ? "reconciles to 100% ± 0.5%" : "does not reconcile to 100%"}>{pp(data.grand[m].w, 2, false)}%</td>;
                          })}<td colSpan={2} /></>
                        : <td colSpan={9} className={`px-2 py-1 text-right num font-semibold ${reconciles ? "" : "text-neg"}`}>{pp(grandLatest?.w, 2, false)}% of AUM {reconciles ? "✓" : "✗ does not reconcile"}</td>}
                    </tr>
                  )}
                </tfoot>
              </table>
            </div>
          )}
          <div className="px-4 py-1.5 text-xs text-muted border-t border-line">
            Hover a holding for details (click to pin, Enter on keyboard) · j/k move · Flow ₹ = Δ shares × month-end price ·
            Active Δw = weight change not explained by price moves · * exit valued at last month&apos;s price
          </div>
        </div>
        {showRules && <RulesPanel rules={rules} setRules={setRules} rows={data?.rows ?? []} />}
      </div>
    </div>
  );
}

export type { NumMode };
