"use client";

import { Fragment, ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Sparkline } from "./Sparkline";
import { HoldingPopup } from "./HoldingPopup";
import { Rule, RulesPanel, evalRules } from "./RulesPanel";
import { BarList, Card, Caret, Empty, ErrorBox, HoverCard, HowTo, InfoTip, Menu, MultiSelect, PageHeader, Segmented, Stat, StatusBadge } from "./ui";
import { count, monthLabel, pp, rupees, useNumMode } from "@/lib/money";
import type { GlossaryKey } from "@/lib/glossary";

interface Change {
  status: string; negligible_base: boolean; estimated: boolean; prev_month: string | null;
  q: number | null; q_prev: number | null; dq: number | null; dq_pct: number | null; v: number | null; v_prev: number | null;
  dv: number | null; flow: number | null; price_effect: number | null; w: number | null; w_prev: number | null;
  passive_w: number | null; active_dw: number | null; months_held: number; rank: number | null;
  holders: number | null; holders_of: number | null; notes: string | null;
}
export interface TRow {
  instrument_id: number; name: string; isin: string | null; asset_type: string; group: string; industry: string | null;
  sector: string; sector_basis: "index" | "industry" | null; sector_index: string | null; sector_index_as_of: string | null; sebi_industry: string | null;
  cells: Record<string, { w: number | null; q: number | null; v: number | null; status: string }>;
  change: Change | null; spark: { month: string; w: number | null }[];
}
interface MonthStat {
  aum: number; as_of: string; aum_prev: number | null; aum_change_pct: number | null; nav_return_pct: number | null;
  buys: number | null; sells: number | null;
}
interface TData {
  scheme: string; pf: string; family: string; months: string[]; as_of: Record<string, string>; latest: string;
  rows: TRow[]; group_totals: Record<string, Record<string, { w: number; v: number }>>;
  grand: Record<string, { w: number; aum: number; as_of: string }>; month_stats: Record<string, MonthStat>; group_order: string[];
  sector_totals: Record<string, Record<string, { w: number; v: number }>>; sector_order: string[]; sector_index_as_of: Record<string, string>;
}
interface SchemeInfo {
  scheme_key: string; pf: string; family: string; months: { month: string; as_of: string }[];
  quarantined: { month: string; reason: string }[]; flagged: { month: string; reason: string }[];
}

const STATUS_ORDER: Record<string, number> = { NEW: 0, REENTRY: 1, ADD: 2, TRIM: 3, EXIT: 4, HOLD: 5, NA: 6 };
const STATUSES = ["NEW", "REENTRY", "ADD", "TRIM", "EXIT", "HOLD", "NA"];

type MetricKey = "spark" | "q" | "v" | "dq" | "dv" | "flow" | "pe" | "active" | "held";
const METRICS: { key: MetricKey; label: string; def: boolean }[] = [
  { key: "spark", label: "Weight trend", def: true },
  { key: "q", label: "Shares", def: true },
  { key: "v", label: "Value", def: true },
  { key: "dq", label: "Δ shares", def: true },
  { key: "dv", label: "Δ value", def: false },
  { key: "flow", label: "Flow ₹", def: true },
  { key: "pe", label: "Price effect", def: false },
  { key: "active", label: "Active Δw", def: true },
  { key: "held", label: "Months held", def: true },
];

/** sort keys: name | m:<iso month> | flow (abs) | buys | sells | status | q | v | dq | dv | pe | active | held */
function sortValue(r: TRow, key: string): number | string {
  const c = r.change;
  if (key === "name") return r.name.toLowerCase();
  if (key.startsWith("m:")) return r.cells[key.slice(2)]?.w ?? -1;
  switch (key) {
    case "flow": return Math.abs(c?.flow ?? 0);
    case "buys": return c?.flow ?? -Infinity;
    case "sells": return -(c?.flow ?? Infinity);
    case "status": return -(STATUS_ORDER[c?.status ?? "NA"] ?? 9);
    case "q": return c?.q ?? -1;
    case "v": return c?.v ?? -1;
    case "dq": return Math.abs(c?.dq_pct ?? 0);
    case "dv": return c?.dv ?? -Infinity;
    case "pe": return c?.price_effect ?? -Infinity;
    case "active": return Math.abs(c?.active_dw ?? 0);
    case "held": return c?.months_held ?? 0;
  }
  return 0;
}
const signCls = (v: number | null | undefined) => ((v ?? 0) > 0 ? "text-pos" : (v ?? 0) < 0 ? "text-neg" : "");

export default function Tracker() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const [mode] = useNumMode();
  const [schemes, setSchemes] = useState<SchemeInfo[] | null>(null);
  const [data, setData] = useState<TData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [rules, setRules] = useState<Rule[]>([]);
  const [showRules, setShowRules] = useState(false);
  const [active, setActive] = useState(0);
  const [q, setQ] = useState("");
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const bodyRef = useRef<HTMLTableSectionElement>(null);

  const scheme = params.get("scheme") ?? "";
  const view = params.get("view") === "compact" ? "compact" : "wide";
  /** grouped = by category (asset type); sector = equity by Nifty sector; flat = one consolidated list */
  const layout: "grouped" | "sector" | "flat" = params.get("layout") === "flat" ? "flat" : params.get("layout") === "sector" ? "sector" : "grouped";
  const nMonths = Number(params.get("m") ?? 4);
  const month = params.get("month") ?? "";
  const sortRaw = params.get("sort") ?? (data ? `m:${data.latest}.desc` : "flow.desc"); // default: latest month's weight, largest first
  const defaultSort = data ? `m:${data.latest}.desc` : "";
  const [sortKey, sortDir] = sortRaw.split(".") as [string, "asc" | "desc"];
  const groupSel = useMemo(() => new Set((params.get("g") ?? "").split(",").filter(Boolean)), [params]);
  const sectorSel = useMemo(() => new Set((params.get("sec") ?? "").split(",").filter(Boolean)), [params]);
  const statusSel = useMemo(() => new Set((params.get("st") ?? "").split(",").filter(Boolean)), [params]);
  const metricSel = useMemo(() => {
    const m = params.get("cols");
    return new Set<MetricKey>(m ? (m.split(",") as MetricKey[]) : METRICS.filter((x) => x.def).map((x) => x.key));
  }, [params]);

  const setParam = useCallback((u: Record<string, string | null>) => {
    const p = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(u)) { if (v === null || v === "") p.delete(k); else p.set(k, v); }
    router.replace(`${pathname}?${p.toString()}`, { scroll: false });
  }, [params, pathname, router]);

  useEffect(() => {
    fetch("/api/holdings/schemes").then((r) => r.json()).then((s: SchemeInfo[]) => {
      setSchemes(s);
      if (!scheme && s.length) setParam({ scheme: s.find((x) => !x.scheme_key.startsWith("MF"))?.scheme_key ?? s[0].scheme_key });
    }).catch((e) => setError(String(e)));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!scheme) return;
    setData(null);
    const qs = new URLSearchParams({ scheme, months: String(nMonths) });
    if (month) qs.set("month", month);
    fetch(`/api/tracker?${qs}`).then(async (r) => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); })
      .then(setData).catch((e) => setError(String(e?.message ?? e)));
  }, [scheme, nMonths, month]);

  const info = schemes?.find((s) => s.scheme_key === scheme);
  const groupOpts = useMemo(() => {
    const c = new Map<string, number>();
    data?.rows.forEach((r) => c.set(r.group, (c.get(r.group) ?? 0) + 1));
    return (data?.group_order ?? []).filter((g) => c.has(g)).map((g) => ({ value: g, label: g, count: c.get(g) }));
  }, [data]);
  const sectorOpts = useMemo(() => {
    const c = new Map<string, number>();
    data?.rows.forEach((r) => c.set(r.sector, (c.get(r.sector) ?? 0) + 1));
    return (data?.sector_order ?? []).filter((g) => c.has(g)).map((g) => ({ value: g, label: g, count: c.get(g) }));
  }, [data]);
  const groupOf = useCallback((r: TRow) => (layout === "sector" ? r.sector : r.group), [layout]);
  const groupOrder = layout === "sector" ? data?.sector_order ?? [] : data?.group_order ?? [];
  const groupTotals = layout === "sector" ? data?.sector_totals ?? {} : data?.group_totals ?? {};
  const statusOpts = useMemo(() => STATUSES.map((s) => ({
    value: s, label: s, count: data?.rows.filter((r) => (r.change?.status ?? "NA") === s).length ?? 0,
  })), [data]);
  const rows = useMemo(() => {
    if (!data) return [];
    const words = q.toLowerCase().split(/\s+/).filter(Boolean);
    const out = data.rows.filter((r) =>
      (groupSel.size === 0 || groupSel.has(r.group)) &&
      (sectorSel.size === 0 || sectorSel.has(r.sector)) &&
      (statusSel.size === 0 || statusSel.has(r.change?.status ?? "NA")) &&
      words.every((w) => `${r.name} ${r.isin ?? ""} ${r.industry ?? ""}`.toLowerCase().includes(w)));
    const dir = sortDir === "asc" ? 1 : -1;
    const order = layout === "sector" ? data.sector_order : data.group_order;
    return out.sort((a, b) => {
      if (layout !== "flat" && groupOf(a) !== groupOf(b)) return order.indexOf(groupOf(a)) - order.indexOf(groupOf(b));
      const x = sortValue(a, sortKey), y = sortValue(b, sortKey);
      return (x < y ? -1 : x > y ? 1 : 0) * dir;
    });
  }, [data, groupSel, sectorSel, statusSel, q, sortKey, sortDir, layout, groupOf]);
  const visibleRows = useMemo(() => (layout !== "flat" ? rows.filter((r) => !collapsed.has(groupOf(r))) : rows), [rows, collapsed, layout, groupOf]);
  const fired = useMemo(() => new Map(rows.map((r) => [r.instrument_id, evalRules(rules, r)])), [rows, rules]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === "INPUT" || tag === "SELECT" || e.metaKey || e.ctrlKey) return;
      if (e.key === "j" || e.key === "k") { e.preventDefault(); setActive((a) => Math.max(0, Math.min(visibleRows.length - 1, a + (e.key === "j" ? 1 : -1)))); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [visibleRows.length]);
  useEffect(() => { bodyRef.current?.querySelector(`[data-idx="${active}"]`)?.scrollIntoView({ block: "nearest" }); }, [active]);

  const summary = useMemo(() => {
    const ch = (data?.rows ?? []).map((r) => r.change).filter(Boolean) as Change[];
    const n = (s: string) => ch.filter((c) => c.status === s).length;
    return {
      holdings: (data?.rows ?? []).filter((r) => r.cells[data!.latest]?.v).length,
      newN: n("NEW") + n("REENTRY"), add: n("ADD"), trim: n("TRIM"), exit: n("EXIT"),
      prev: ch.find((c) => c.prev_month)?.prev_month ?? null,
    };
  }, [data]);

  const latest = data?.latest ?? "";
  const grandLatest = data?.grand[latest];
  const stLatest = data?.month_stats[latest];
  const reconciles = grandLatest ? Math.abs(grandLatest.w - 100) <= 0.5 : true;

  const onSort = (key: string) => {
    if (key === "flow") {
      const next = sortKey === "flow" ? "buys.desc" : sortKey === "buys" ? "sells.desc" : "flow.desc";
      setParam({ sort: next });
      return;
    }
    const next = sortKey === key ? (sortDir === "desc" ? "asc" : "desc") : key === "name" ? "asc" : "desc";
    setParam({ sort: `${key}.${next}` === defaultSort ? null : `${key}.${next}` });
  };
  const flowSortLabel = sortKey === "flow" ? "largest trades" : sortKey === "buys" ? "biggest buys" : sortKey === "sells" ? "biggest sells"
    : sortKey.startsWith("m:") ? `${monthLabel(sortKey.slice(2))} weight, ${sortDir === "desc" ? "largest" : "smallest"} first` : null;
  const Th = ({ k, children, info, left, sticky }: { k?: string; children: ReactNode; info?: GlossaryKey; left?: boolean; sticky?: boolean }) => {
    const on = k && (sortKey === k || (k === "flow" && (sortKey === "buys" || sortKey === "sells")));
    return (
      <th className={`${k ? "th-sort" : ""} ${left ? "l" : ""} ${sticky ? "sticky-col" : ""} align-bottom`} onClick={k ? () => onSort(k) : undefined}
        aria-sort={on ? (sortDir === "asc" ? "ascending" : "descending") : "none"}>
        <span className="inline-flex items-center gap-1">
          {children}
          {info && <span onClick={(e) => e.stopPropagation()}><InfoTip k={info} /></span>}
          {on && <span className="text-accent">{k === "flow" ? (sortKey === "sells" ? "↑" : "↓") : sortDir === "asc" ? "↑" : "↓"}</span>}
        </span>
      </th>
    );
  };
  const MonthHead = ({ m }: { m: string }) => {
    const st = data!.month_stats[m];
    const on = sortKey === `m:${m}`;
    return (
      <th className="th-sort align-bottom" onClick={() => onSort(`m:${m}`)} aria-sort={on ? (sortDir === "asc" ? "ascending" : "descending") : "none"} data-testid={`month-head-${m}`}>
        <div className="text-fg font-semibold text-[13px]">{monthLabel(m)} {on && <span className="text-accent">{sortDir === "asc" ? "↑" : "↓"}</span>}</div>
        <span onClick={(e) => e.stopPropagation()}>
          <HoverCard label={`Fund summary for ${monthLabel(m)}`} width="w-72" placement="bottom-end" trigger={
            <span className="block text-[11px] leading-4">
              <span className="text-fg num">{rupees(st?.aum, mode)}</span><br />
              <span className="text-muted">NAV </span>
              <span className={`num ${signCls(st?.nav_return_pct)}`} data-testid={`nav-return-${m}`}>{st?.nav_return_pct === null || st?.nav_return_pct === undefined ? "—" : `${pp(st.nav_return_pct, 2)}%`}</span>
            </span>
          }>
            <div className="font-semibold mb-2">{data!.pf} · {monthLabel(m)} <span className="text-muted font-normal">(as on {st?.as_of})</span></div>
            <div className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1 num">
              <span className="text-muted">AUM</span><span>{rupees(st?.aum, mode)}</span>
              <span className="text-muted">Previous month</span><span>{st?.aum_prev ? rupees(st.aum_prev, mode) : "not loaded"}</span>
              <span className="text-muted inline-flex items-center gap-1">AUM change <InfoTip k="aumChange" /></span>
              <span className={signCls(st?.aum_change_pct)}>{st?.aum_change_pct === null || st?.aum_change_pct === undefined ? "—" : `${pp(st.aum_change_pct, 2)}%`}</span>
              <span className="text-muted inline-flex items-center gap-1">Fund NAV return <InfoTip k="navReturn" /></span>
              <span className={signCls(st?.nav_return_pct)}>{st?.nav_return_pct === null || st?.nav_return_pct === undefined ? "—" : `${pp(st.nav_return_pct, 2)}%`}</span>
              <span className="text-muted">Bought</span><span className="text-pos">{rupees(st?.buys, mode)}</span>
              <span className="text-muted">Sold</span><span className="text-neg">{rupees(st?.sells, mode)}</span>
            </div>
            {st?.aum_change_pct !== null && st?.aum_change_pct !== undefined && st?.nav_return_pct !== null && st?.nav_return_pct !== undefined && (
              <div className="text-[12px] text-muted mt-2">
                {st.aum_change_pct > st.nav_return_pct ? "AUM grew faster than NAV: net new money came in." : "AUM grew slower than NAV: net money went out."}
              </div>
            )}
          </HoverCard>
        </span>
        <div className="text-subtle font-normal text-[11px]">% · shares</div>
      </th>
    );
  };
  const nps = schemes?.filter((s) => !s.scheme_key.startsWith("MF")) ?? [];
  const mfs = schemes?.filter((s) => s.scheme_key.startsWith("MF")) ?? [];
  const show = (k: MetricKey) => metricSel.has(k);
  const nCols = view === "wide" ? 2 + (data?.months.length ?? 0) + 1 : 2 + metricSel.size;

  const renderRow = (r: TRow, idx: number) => {
    const c = r.change;
    const hits = fired.get(r.instrument_id) ?? [];
    return (
      <tr key={r.instrument_id} data-idx={idx} data-testid="holding-row" onClick={() => setActive(idx)} className={idx === active ? "is-active" : ""}>
        <td className="sticky-col l" style={{ boxShadow: hits.length ? `inset 4px 0 0 ${hits[0].color}` : undefined }}
          title={hits.length ? `Rules: ${hits.map((h) => h.name).join(", ")}` : undefined}>
          <div className={`max-w-[20rem] ${layout !== "flat" ? "pl-3" : ""}`}>
            <HoldingPopup scheme={data!.scheme} month={data!.latest} instrument={r.instrument_id} mode={mode}>
              <span className="font-medium hover:text-accent">{r.name}</span>
            </HoldingPopup>
            <div className="text-[11px] text-muted truncate">
              {layout === "flat" ? `${r.group === "Equity" ? r.sector : r.group} · ` : ""}
              {layout === "sector" && r.sector_basis
                ? <span data-testid="sector-basis" title={r.sector_basis === "index"
                    ? `Constituent of ${r.sector_index} per the holdings of an ETF / index fund tracking it, ${r.sector_index_as_of}`
                    : `Not in a Nifty sector index list we hold; SEBI industry "${r.sebi_industry}" maps to ${r.sector}`}>
                    {r.sector_basis === "index" ? <span className="text-accent">in {r.sector_index}</span> : <>by industry: {r.sebi_industry}</>}</span>
                : (r.industry ?? r.isin ?? "")}
            </div>
          </div>
        </td>
        {view === "wide" ? (
          <>
            {data!.months.map((m, i) => {
              const cell = r.cells[m];
              const prev = i > 0 ? r.cells[data!.months[i - 1]] : undefined;
              return (
                <td key={m} className="num" data-testid="month-cell" data-q={cell && cell.w ? cell.q ?? "" : ""}>
                  {cell && cell.w ? <><div>{pp(cell.w, 2, false)}%</div><div className="text-[11px] text-muted">{count(cell.q, mode)}{i > 0 && cell.q !== null && cell.q !== undefined && <Caret cur={cell.q} prev={prev && prev.w ? prev.q ?? 0 : 0} />}</div></> : <span className="text-subtle">—</span>}
                </td>
              );
            })}
            <td className={`num ${signCls(c?.flow)}`}>{rupees(c?.flow, mode, true)}</td>
          </>
        ) : (
          <>
            {show("spark") && (
              <td>
                <HoverCard label={`Weight by month for ${r.name}`} width="w-64" placement="left-start" trigger={
                  <span className="inline-flex items-center gap-1.5" data-testid="weight-trend">
                    <Sparkline values={r.spark.map((x) => x.w ?? 0)} width={72} height={20} />
                    <span className="text-[10px] text-subtle">{r.spark.length ? `${monthLabel(r.spark[0].month)}–${monthLabel(r.spark[r.spark.length - 1].month)}` : ""}</span>
                  </span>
                }>
                  <div className="font-semibold mb-0.5 truncate">{r.name}</div>
                  <div className="text-[12px] text-muted mb-2">Weight (% of AUM) by month</div>
                  <BarList items={r.spark.slice().reverse().map((x) => ({ label: monthLabel(x.month), value: x.w ?? 0 }))} valueLabel={(v) => `${v.toFixed(3)}%`} />
                </HoverCard>
              </td>
            )}
            {show("q") && <td className="num">{count(c?.q, mode)}</td>}
            {show("v") && <td className="num">{rupees(c?.v, mode)}</td>}
            {show("dq") && <td className="num">{c?.negligible_base ? <span title="previous position was negligible">{count(c?.dq, mode, true)}</span>
              : c?.dq_pct !== null && c?.dq_pct !== undefined ? `${pp(c.dq_pct, 1)}%` : count(c?.dq, mode, true)}</td>}
            {show("dv") && <td className="num">{rupees(c?.dv, mode, true)}</td>}
            {show("flow") && <td className={`num ${signCls(c?.flow)}`}>{rupees(c?.flow, mode, true)}</td>}
            {show("pe") && <td className="num">{rupees(c?.price_effect, mode, true)}</td>}
            {show("active") && <td className={`num ${signCls(c?.active_dw)}`}>{pp(c?.active_dw, 3)}</td>}
            {show("held") && <td className="num">{c?.months_held ?? "—"}</td>}
          </>
        )}
        <td className="l">{c ? <StatusBadge status={c.status} negligible={c.negligible_base} estimated={c.estimated} /> : "—"}</td>
      </tr>
    );
  };

  const groupHeader = (g: string, n: number) => {
    const per = groupTotals[g] ?? {};
    const members = layout === "sector" ? rows.filter((r) => r.sector === g && r.sector_basis === "index").length : 0;
    const isEquitySector = layout === "sector" && !data!.group_order.includes(g);
    const haveList = Object.keys(data!.sector_index_as_of ?? {}).some((k) => k === g || (g === "Nifty Bank" && /Bank$/.test(k)));
    const isCollapsed = collapsed.has(g);
    const toggle = () => setCollapsed((s) => { const x = new Set(s); if (x.has(g)) x.delete(g); else x.add(g); return x; });
    return (
      <tr key={`g:${g}`} className="cursor-pointer" onClick={toggle} data-testid="group-row" aria-expanded={!isCollapsed}>
        <td className="sticky-col l" style={{ background: "var(--panel)" }}>
          <span className="inline-flex items-center gap-2 font-semibold">
            <span className="text-muted w-3">{isCollapsed ? "▸" : "▾"}</span>{g}
            <span className="text-[11px] font-normal text-muted">{n} holding{n === 1 ? "" : "s"}
              {isEquitySector && g.startsWith("Nifty") && (haveList
                ? <> · {members} in the index</>
                : <span title="No ETF or index fund we read tracks this index, so its constituent list is not available; holdings are placed here by SEBI industry"> · by industry (index list not available)</span>)}
              {isEquitySector && !g.startsWith("Nifty") && g !== "Sector not known" && <> · no Nifty sector index</>}</span>
          </span>
        </td>
        {view === "wide" ? (
          <>
            {data!.months.map((m) => <td key={m} className="num font-semibold" style={{ background: "var(--panel)" }}>{per[m] ? `${pp(per[m].w, 2, false)}%` : "—"}</td>)}
            <td style={{ background: "var(--panel)" }} />
          </>
        ) : (
          <td colSpan={metricSel.size} className="num font-semibold" style={{ background: "var(--panel)" }}>
            {per[latest] ? `${rupees(per[latest].v, mode)} · ${pp(per[latest].w, 2, false)}% of AUM` : ""}
          </td>
        )}
        <td style={{ background: "var(--panel)" }} />
      </tr>
    );
  };

  let idx = -1;
  const body: ReactNode[] = [];
  if (data) {
    if (layout !== "flat") {
      for (const g of groupOrder) {
        const gr = rows.filter((r) => groupOf(r) === g);
        if (!gr.length) continue;
        body.push(groupHeader(g, gr.length));
        if (!collapsed.has(g)) gr.forEach((r) => { idx += 1; body.push(renderRow(r, idx)); });
      }
    } else {
      rows.forEach((r) => { idx += 1; body.push(renderRow(r, idx)); });
    }
  }

  return (
    <div>
      <PageHeader title="Holdings tracker"
        subtitle={data ? <>{data.pf} · {data.family} · as on <b className="text-fg font-medium">{grandLatest?.as_of}</b> · changes vs {summary.prev ? monthLabel(summary.prev) : "— (previous month not loaded)"}</> : "Month-by-month holdings of one scheme"}>
        <select aria-label="Scheme" value={scheme} onChange={(e) => setParam({ scheme: e.target.value, month: null })} className="input max-w-[20rem]">
          <optgroup label="NPS pension funds">{nps.map((s) => <option key={s.scheme_key} value={s.scheme_key}>{s.pf} · {s.family}</option>)}</optgroup>
          {mfs.length > 0 && <optgroup label="Mutual funds (demo)">{mfs.map((s) => <option key={s.scheme_key} value={s.scheme_key}>{s.pf} · {s.family}</option>)}</optgroup>}
        </select>
        <select aria-label="Month" value={month || latest} onChange={(e) => setParam({ month: e.target.value })} className="input">
          {info?.months.slice().reverse().map((m) => <option key={m.month} value={m.month}>{monthLabel(m.month)} · as on {m.as_of}</option>)}
        </select>
        <button className={`btn ${showRules ? "is-on" : ""}`} onClick={() => setShowRules((s) => !s)} aria-expanded={showRules}>
          Highlight rules{rules.length ? ` (${rules.length})` : ""}</button>
      </PageHeader>

      {info && (info.quarantined.length > 0 || info.flagged.length > 0) && (
        <div className="card px-4 py-2.5 mb-3 text-[13px] space-y-1">
          {info.quarantined.map((x) => <div key={`q${x.month}`}><span className="text-neg font-medium">{monthLabel(x.month)} not loaded:</span> {x.reason}</div>)}
          {info.flagged.map((x) => <div key={`f${x.month}`}><span className="text-warn font-medium">{monthLabel(x.month)} loaded with a flag:</span> {x.reason}</div>)}
        </div>
      )}

      {data && (
        <div className="flex flex-wrap gap-3 mb-3" data-testid="summary">
          <Stat label="AUM" value={rupees(stLatest?.aum, mode)} sub={stLatest?.aum_change_pct !== null && stLatest?.aum_change_pct !== undefined
            ? <span className={signCls(stLatest.aum_change_pct)}>{pp(stLatest.aum_change_pct, 2)}% vs last month</span> : `as on ${stLatest?.as_of}`} info="aumChange" />
          <Stat label="Fund return (month)" value={stLatest?.nav_return_pct === null || stLatest?.nav_return_pct === undefined ? "—" : `${pp(stLatest.nav_return_pct, 2)}%`}
            tone={(stLatest?.nav_return_pct ?? 0) >= 0 ? "pos" : "neg"} sub="NAV change" info="navReturn" />
          <Stat label="Holdings" value={summary.holdings} sub={`${data.rows.length} incl. exits`} />
          <Stat label="New / added / trimmed / exited" value={<>{summary.newN} <span className="text-subtle">/</span> {summary.add} <span className="text-subtle">/</span> {summary.trim} <span className="text-subtle">/</span> {summary.exit}</>} sub="≥ 5% change = add / trim" info="status" />
          <Stat label="Bought / sold" value={<span className="text-pos">{rupees(stLatest?.buys, mode)}</span>} sub={<span className="text-neg">{rupees(stLatest?.sells, mode)}</span>} info="flow" />
        </div>
      )}

      <HowTo items={[{ k: "flow" }, { k: "absFlow" }, { k: "activeDw" }, { k: "category" }, { k: "navReturn" }, { k: "status" },
        { title: "Sorting", body: "Holdings start sorted by the latest month's weight, largest first. Click any column header to sort, including a month (by weight in that month). Click again to reverse. In 'By category' and 'By sector' layouts holdings sort within their group." },
        { k: "sector" },
        { title: "Popups", body: "Hover a holding's name for every number behind it and the source file row; hover a month's AUM for that month's fund summary; hover a weight trend for each month's weight. Click to pin, Esc to close." }]} />

      <div className="card p-3 mb-3 flex flex-wrap items-center gap-2">
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a holding, ISIN or industry" aria-label="Find a holding" className="input w-60" />
        <MultiSelect label="Category" options={groupOpts} selected={groupSel} onChange={(s) => setParam({ g: [...s].join(",") || null })} searchable={false} />
        <MultiSelect label="Sector" options={sectorOpts} selected={sectorSel} onChange={(s) => setParam({ sec: [...s].join(",") || null })} searchable />
        <MultiSelect label="Status" options={statusOpts} selected={statusSel} onChange={(s) => setParam({ st: [...s].join(",") || null })} searchable={false} />
        <Segmented label="Layout" value={layout} onChange={(v) => setParam({ layout: v === "grouped" ? null : v })}
          options={[{ value: "flat", label: "Consolidated" }, { value: "grouped", label: "By category" }, { value: "sector", label: "By sector" }]} />
        <Segmented label="View" value={view} onChange={(v) => setParam({ view: v === "wide" ? null : v })}
          options={[{ value: "wide", label: "Months side by side" }, { value: "compact", label: "Latest changes" }]} />
        {view === "wide" ? (
          <label className="text-[13px] text-muted flex items-center gap-1.5">Months
            <select value={nMonths} onChange={(e) => setParam({ m: e.target.value === "4" ? null : e.target.value })} className="input" aria-label="Months shown">
              {[2, 3, 4, 6, 12, 24].map((n) => <option key={n}>{n}</option>)}
            </select></label>
        ) : (
          <Menu label="Columns" button={() => <button className="btn">Columns ▾</button>} width="w-56">
            {METRICS.map((m) => (
              <label key={m.key} className="flex items-center gap-2 px-1.5 py-1 rounded hover:bg-panel text-[13px]">
                <input type="checkbox" className="accent-[var(--accent)]" checked={metricSel.has(m.key)} onChange={() => {
                  const s = new Set(metricSel); if (s.has(m.key)) s.delete(m.key); else s.add(m.key);
                  setParam({ cols: METRICS.filter((x) => s.has(x.key)).map((x) => x.key).join(",") });
                }} />{m.label}
              </label>
            ))}
          </Menu>
        )}
        {layout !== "flat" && data && (
          <button className="text-[12px] text-accent" onClick={() => setCollapsed((s) => (s.size ? new Set() : new Set(groupOrder)))}>
            {collapsed.size ? "Expand all" : "Collapse all"}</button>
        )}
        <span className="ml-auto text-[13px] text-muted">
          {rows.length} shown{flowSortLabel && <> · sorted by <b className="text-fg font-medium">{flowSortLabel}</b></>}
        </span>
      </div>

      <div className="flex gap-3 items-start">
        <div className="flex-1 min-w-0">
          {error && <ErrorBox error={error} />}
          {!data && !error && <div className="card"><Empty>Loading…</Empty></div>}
          {data && (
            <Card pad={false}>
              <div className="overflow-auto max-h-[calc(100vh-18rem)] rounded-[10px]">
                <table className="dt dense">
                  <thead>
                    <tr>
                      <Th k="name" left sticky>Holding</Th>
                      {view === "wide" ? (
                        <>
                          {data.months.map((m) => <MonthHead key={m} m={m} />)}
                          <Th k="flow" info="flow">Flow ₹</Th>
                        </>
                      ) : (
                        <>
                          {show("spark") && <Th info="weight">Weight trend</Th>}
                          {show("q") && <Th k="q">Shares</Th>}
                          {show("v") && <Th k="v">Value</Th>}
                          {show("dq") && <Th k="dq">Δ shares</Th>}
                          {show("dv") && <Th k="dv">Δ value</Th>}
                          {show("flow") && <Th k="flow" info="flow">Flow ₹</Th>}
                          {show("pe") && <Th k="pe" info="priceEffect">Price effect</Th>}
                          {show("active") && <Th k="active" info="activeDw">Active Δw (pp)</Th>}
                          {show("held") && <Th k="held" info="monthsHeld">Held</Th>}
                        </>
                      )}
                      <Th k="status" info="status" left>Status</Th>
                    </tr>
                  </thead>
                  <tbody ref={bodyRef}>{body.map((b, i) => <Fragment key={i}>{b}</Fragment>)}</tbody>
                  <tfoot>
                    {layout === "flat" && Object.entries(data.group_totals).filter(([g]) => groupSel.size === 0 || groupSel.has(g)).map(([g, per]) => (
                      <tr key={g}>
                        <td className="sticky-col l">{g} total</td>
                        {view === "wide"
                          ? <>{data.months.map((m) => <td key={m} className="num">{per[m] ? `${pp(per[m].w, 2, false)}%` : "—"}</td>)}<td /></>
                          : <td colSpan={metricSel.size} className="num">{per[latest] ? `${rupees(per[latest].v, mode)} · ${pp(per[latest].w, 2, false)}% of AUM` : ""}</td>}
                        <td />
                      </tr>
                    ))}
                    {groupSel.size === 0 && (
                      <tr data-testid="grand-total">
                        <td className="sticky-col l font-semibold">All holdings</td>
                        {view === "wide"
                          ? <>{data.months.map((m) => {
                              const ok = Math.abs(data.grand[m].w - 100) <= 0.5;
                              return <td key={m} className={`num font-semibold ${ok ? "" : "text-neg"}`} title={ok ? "reconciles to 100% ± 0.5%" : "does not reconcile to 100%"}>{pp(data.grand[m].w, 2, false)}%{ok ? " ✓" : " ✗"}</td>;
                            })}<td /></>
                          : <td colSpan={metricSel.size} className={`num font-semibold ${reconciles ? "" : "text-neg"}`}>{pp(grandLatest?.w, 2, false)}% of AUM {reconciles ? "✓" : "✗"}</td>}
                        <td />
                      </tr>
                    )}
                  </tfoot>
                </table>
                {rows.length === 0 && <Empty>No holdings match these filters.</Empty>}
              </div>
            </Card>
          )}
          {data && <div className="sr-only" aria-live="polite">{nCols} columns</div>}
        </div>
        {showRules && <div className="w-80 shrink-0 card overflow-hidden"><RulesPanel rules={rules} setRules={setRules} rows={data?.rows ?? []} /></div>}
      </div>
    </div>
  );
}
