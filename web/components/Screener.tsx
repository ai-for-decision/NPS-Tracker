"use client";
import { withBase } from "@/lib/base";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { ColumnDef, SortingState, flexRender, getCoreRowModel, getSortedRowModel, useReactTable } from "@tanstack/react-table";
import { PERIODS, Period, Row, ScreenerData } from "@/lib/types";
import { ASSET_LABEL, SECTOR_LABEL, fmtDate, nav, pctText } from "@/lib/format";
import { Sparkline } from "./Sparkline";
import { Card, Empty, ErrorBox, HowTo, InfoTip, Menu, MultiSelect, Opt, PageHeader, Pill, Segmented } from "./ui";

type Dim = "pf" | "ac" | "tier" | "plan" | "sec" | "fam" | "msf";
const PLAN: Record<string, string> = { NA: "Single plan", GS: "GS (govt sector)", POP: "POP", DIRECT: "Direct" };
const DIMS: { key: Dim; label: string; get: (r: Row) => string; show: (v: string, rows: Row[]) => string }[] = [
  { key: "pf", label: "Fund manager", get: (r) => r.pfm_id, show: (v, rows) => rows.find((r) => r.pfm_id === v)?.pf ?? v },
  { key: "ac", label: "Asset class", get: (r) => r.asset_class ?? "Other", show: (v) => ASSET_LABEL[v] ?? "Other / mixed" },
  { key: "tier", label: "Tier", get: (r) => (r.tier ? `Tier ${r.tier}` : "Other"), show: (v) => (v === "Other" ? "Not tiered" : v) },
  { key: "plan", label: "Plan", get: (r) => r.plan, show: (v) => PLAN[v] ?? v },
  { key: "sec", label: "Sector", get: (r) => r.sector ?? "unlisted", show: (v) => SECTOR_LABEL[v] ?? "Not in NPS Trust list" },
  { key: "fam", label: "Scheme", get: (r) => r.family_group, show: (v) => v },
  { key: "msf", label: "MSF category", get: (r) => r.msf?.category ?? "Not MSF", show: (v) => v },
];
const DEFAULT_COLS: Period[] = ["1D", "1M", "3M", "6M", "YTD", "1Y", "3Y", "5Y", "10Y", "SI"];
const parseSet = (s: string | null) => new Set((s ?? "").split(",").filter(Boolean));

export default function Screener() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const [data, setData] = useState<ScreenerData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [active, setActive] = useState(0);
  const [compare, setCompare] = useState<string[]>([]);
  const [views, setViews] = useState<{ id: number; name: string; rule: { query: string } }[]>([]);
  const [viewName, setViewName] = useState("");
  const searchRef = useRef<HTMLInputElement>(null);
  const bodyRef = useRef<HTMLTableSectionElement>(null);

  useEffect(() => {
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), 15_000);
    setError(null);
    fetch("/api/screener", { signal: ctl.signal, cache: "no-store" })
      .then((r) => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); })
      .then(setData)
      .catch((e) => setError(e?.name === "AbortError" ? "the local server did not answer within 15 s" : String(e?.message ?? e)))
      .finally(() => clearTimeout(timer));
    return () => { clearTimeout(timer); ctl.abort(); };
  }, [attempt]);
  const loadViews = useCallback(() => {
    fetch("/api/screens?page=screener").then((r) => r.json()).then(setViews).catch(() => {});
  }, []);
  useEffect(loadViews, [loadViews]);

  // ---------- URL state (everything shareable by link)
  const urlQ = params.get("q") ?? "";
  const [q, setQ] = useState(urlQ);
  const typing = useRef(false);
  useEffect(() => { if (!typing.current) setQ(urlQ); }, [urlQ]);
  const filters = useMemo(() => Object.fromEntries(DIMS.map((d) => [d.key, parseSet(params.get(d.key))])) as Record<Dim, Set<string>>, [params]);
  const rankP = (params.get("rp") as Period) || "1Y";
  const dense = params.get("d") !== "c";
  const cols = useMemo(() => {
    const c = params.get("cols");
    return c ? (c.split(",").filter((x) => (PERIODS as readonly string[]).includes(x)) as Period[]) : DEFAULT_COLS;
  }, [params]);
  const showSpark = params.get("spark") !== "0";
  const sortParam = params.get("sort") ?? "1Y.desc";
  const sorting: SortingState = useMemo(() => {
    const [id, dir] = sortParam.split(".");
    return id ? [{ id, desc: dir !== "asc" }] : [];
  }, [sortParam]);

  const setParam = useCallback((updates: Record<string, string | null>) => {
    const p = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(updates)) { if (v === null || v === "") p.delete(k); else p.set(k, v); }
    const s = p.toString();
    router.replace(s ? `${pathname}?${s}` : pathname, { scroll: false });
  }, [params, pathname, router]);
  useEffect(() => {
    if (q === urlQ) { typing.current = false; return; }
    const id = setTimeout(() => { typing.current = false; setParam({ q: q || null }); }, 250);
    return () => clearTimeout(id);
  }, [q, urlQ, setParam]);

  // ---------- filtering + counts inside each dropdown
  const all = useMemo(() => data?.rows ?? [], [data]);
  const matchQ = useCallback((r: Row) => {
    if (!q) return true;
    const hay = `${r.pf} ${r.pf_name} ${r.label} ${r.name} ${r.code}`.toLowerCase();
    return q.toLowerCase().split(/\s+/).every((w) => hay.includes(w));
  }, [q]);
  const passes = useCallback((r: Row, except?: Dim) =>
    DIMS.every((d) => d.key === except || filters[d.key].size === 0 || filters[d.key].has(d.get(r))), [filters]);
  const rows = useMemo(() => all.filter((r) => matchQ(r) && passes(r)), [all, matchQ, passes]);
  const facetOpts = useMemo(() => Object.fromEntries(DIMS.map((d) => {
    const counts = new Map<string, number>();
    for (const r of all) if (matchQ(r) && passes(r, d.key)) counts.set(d.get(r), (counts.get(d.get(r)) ?? 0) + 1);
    const values = [...new Set(all.map(d.get))].sort((a, b) => d.show(a, all).localeCompare(d.show(b, all)));
    return [d.key, values.map<Opt>((v) => ({ value: v, label: d.show(v, all), count: counts.get(v) ?? 0 }))];
  })) as Record<Dim, Opt[]>, [all, matchQ, passes]);

  // ---------- table
  const columns = useMemo<ColumnDef<Row>[]>(() => [
    {
      id: "scheme", header: "Scheme", accessorFn: (r) => `${r.pf} ${r.label}`,
      cell: ({ row: { original: r } }) => (
        <div className="min-w-[16rem] max-w-[24rem] text-left">
          <div className="font-medium truncate" title={r.name}>{r.pf} <span className="text-subtle font-normal">·</span> {r.label}</div>
          <div className="text-[11px] text-muted truncate">
            {r.code}
            {r.msf && <> · MSF equity {r.msf.equity_band}</>}
            {r.link && <> · † history before {fmtDate(r.link.date)} from {r.link.predecessor}</>}
            {!r.classified && <> · not in NPS Trust&apos;s list</>}
          </div>
        </div>
      ),
    },
    {
      id: "nav", header: "NAV", accessorFn: (r) => r.nav,
      cell: ({ row: { original: r } }) => (
        <div className="num">{nav(r.nav)}{data?.as_of && r.nav_date !== data.as_of && <div className="text-[11px] text-warn">as of {fmtDate(r.nav_date)}</div>}</div>
      ),
    },
    ...cols.map<ColumnDef<Row>>((p) => ({
      id: p, header: p, accessorFn: (r) => r.returns[p]?.ret ?? undefined, sortUndefined: "last",
      cell: ({ row: { original: r } }) => {
        const x = r.returns[p];
        if (!x || x.ret === null) return <span className="text-subtle" title={x?.note ?? "not available"}>—</span>;
        const tip = `${p}: ${x.method === "cagr" ? "annualised" : "simple"} return from ${fmtDate(x.start_date)}` +
          (x.rank ? ` · rank ${x.rank} of ${x.rank_of}` : "") + (x.uses_link ? " · includes joined history (†)" : "");
        return <span className={`num ${x.ret > 0 ? "text-pos" : x.ret < 0 ? "text-neg" : ""}`} title={tip}>{pctText(x.ret_2dp)}{x.uses_link && <sup className="text-subtle">†</sup>}</span>;
      },
    })),
    {
      id: "rank", header: `Rank ${rankP}`, accessorFn: (r) => r.returns[rankP]?.rank ?? undefined, sortUndefined: "last",
      cell: ({ row: { original: r } }) => {
        const x = r.returns[rankP];
        if (!x?.rank) return <span className="text-subtle">—</span>;
        const ch = x.rank_change;
        return (
          <span className="num whitespace-nowrap">{x.rank}<span className="text-subtle">/{x.rank_of}</span>{" "}
            {ch ? <span className={ch > 0 ? "text-pos" : "text-neg"}>{ch > 0 ? "▲" : "▼"}{Math.abs(ch)}</span> : <span className="text-subtle">·</span>}
          </span>
        );
      },
    },
    ...(showSpark ? [{ id: "spark", header: "1Y NAV", enableSorting: false,
      cell: ({ row: { original: r } }: { row: { original: Row } }) => <Sparkline values={r.spark} /> } as ColumnDef<Row>] : []),
  ], [data?.as_of, rankP, cols, showSpark]);

  const table = useReactTable({
    data: rows, columns, state: { sorting },
    onSortingChange: (up) => {
      const next = typeof up === "function" ? up(sorting) : up;
      setParam({ sort: next[0] ? `${next[0].id}.${next[0].desc ? "desc" : "asc"}` : null });
    },
    getCoreRowModel: getCoreRowModel(), getSortedRowModel: getSortedRowModel(), sortDescFirst: true,
  });
  const visible = table.getRowModel().rows;

  // ---------- keyboard: / search, j/k move, c compare
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      const typingNow = tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA";
      if (e.key === "/" && !typingNow) { e.preventDefault(); searchRef.current?.focus(); return; }
      if (e.key === "Escape" && typingNow) { (e.target as HTMLElement).blur(); return; }
      if (typingNow || e.metaKey || e.ctrlKey) return;
      if (e.key === "j" || e.key === "k") { e.preventDefault(); setActive((a) => Math.max(0, Math.min(visible.length - 1, a + (e.key === "j" ? 1 : -1)))); }
      else if (e.key === "c" && visible[active]) {
        const code = visible[active].original.code;
        setCompare((c) => (c.includes(code) ? c.filter((x) => x !== code) : c.length < 4 ? [...c, code] : c));
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [visible, active]);
  useEffect(() => { setActive((a) => Math.min(a, Math.max(0, visible.length - 1))); }, [visible.length]);
  useEffect(() => { bodyRef.current?.querySelector(`[data-idx="${active}"]`)?.scrollIntoView({ block: "nearest" }); }, [active]);

  const activePills = DIMS.flatMap((d) => [...filters[d.key]].map((v) => ({ d, v })));
  const byCode = useMemo(() => new Map(all.map((r) => [r.code, r])), [all]);
  const saveView = async () => {
    const name = viewName.trim();
    if (!name) return;
    await fetch("/api/screens", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, page: "screener", rule: { query: params.toString() } }) });
    setViewName("");
    loadViews();
  };

  return (
    <div>
      <PageHeader title="Screener"
        subtitle={<>Returns and ranks for every NPS plan{data?.as_of && <> · as of <b className="text-fg font-medium">{fmtDate(data.as_of)}</b></>}{data?.rank_change_vs && <> · rank change vs {fmtDate(data.rank_change_vs)}</>}</>}>
        <Menu label="Saved views" align="end" button={() => <button className="btn">Saved views ▾</button>}>
          <div className="text-[12px] text-muted px-1 mb-1">Filters, columns and sort are saved together.</div>
          {views.length === 0 && <div className="text-[13px] text-muted px-1 py-1">No saved views yet.</div>}
          {views.map((v) => (
            <div key={v.id} className="flex items-center gap-1 px-1 py-0.5 rounded hover:bg-panel">
              <button className="flex-1 text-left text-[13px] truncate" onClick={() => router.replace(v.rule.query ? `${pathname}?${v.rule.query}` : pathname)}>{v.name}</button>
              <button aria-label={`Delete ${v.name}`} className="text-subtle hover:text-neg px-1"
                onClick={async () => { await fetch(`/api/screens/${v.id}`, { method: "DELETE" }); loadViews(); }}>×</button>
            </div>
          ))}
          <div className="flex gap-1 mt-2 pt-2 border-t border-line">
            <input value={viewName} onChange={(e) => setViewName(e.target.value)} placeholder="Name this view" className="input flex-1"
              onKeyDown={(e) => { if (e.key === "Enter") saveView(); }} />
            <button className="btn btn-primary" onClick={saveView}>Save</button>
          </div>
        </Menu>
      </PageHeader>

      <HowTo items={[{ k: "returns" }, { k: "rank" }, { k: "link" }, { k: "msf" },
        { title: "Keyboard", body: "/ to search · j / k to move between rows · c to add a row to the compare tray (up to 4)." },
        { title: "Sharing", body: "Every filter, column choice and sort is kept in the page address, so a copied link opens the same view." }]} />

      <div className="card p-3 mb-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <input ref={searchRef} value={q} onChange={(e) => { typing.current = true; setQ(e.target.value); }}
              placeholder="Search scheme, fund or code" aria-label="Search schemes" className="input w-64 pr-8" />
            <span className="kbd absolute right-2 top-1/2 -translate-y-1/2">/</span>
          </div>
          {DIMS.map((d) => (
            <MultiSelect key={d.key} label={d.label} options={facetOpts[d.key] ?? []} selected={filters[d.key]}
              onChange={(s) => setParam({ [d.key]: [...s].join(",") || null })} />
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-2 mt-3">
          <label className="text-[13px] text-muted flex items-center gap-1.5">Rank by
            <select value={rankP} onChange={(e) => setParam({ rp: e.target.value === "1Y" ? null : e.target.value })} className="input">
              {PERIODS.map((p) => <option key={p}>{p}</option>)}
            </select>
            <InfoTip k="rank" />
          </label>
          <Menu label="Columns" button={() => <button className="btn">Columns ▾</button>} width="w-56">
            <div className="text-[12px] text-muted px-1 mb-1">Return periods shown</div>
            <div className="grid grid-cols-3 gap-1">
              {PERIODS.map((p) => (
                <label key={p} className="flex items-center gap-1.5 px-1 py-1 rounded hover:bg-panel text-[13px]">
                  <input type="checkbox" checked={cols.includes(p)} className="accent-[var(--accent)]"
                    onChange={() => {
                      const next = cols.includes(p) ? cols.filter((x) => x !== p) : PERIODS.filter((x) => cols.includes(x) || x === p);
                      setParam({ cols: next.join(",") === DEFAULT_COLS.join(",") ? null : next.join(",") });
                    }} />{p}
                </label>
              ))}
            </div>
            <label className="flex items-center gap-1.5 px-1 mt-1 border-t border-line pt-2 text-[13px]">
              <input type="checkbox" checked={showSpark} onChange={() => setParam({ spark: showSpark ? "0" : null })} className="accent-[var(--accent)]" />1-year NAV sparkline
            </label>
          </Menu>
          <Segmented label="Row density" value={dense ? "dense" : "comfy"} onChange={(v) => setParam({ d: v === "dense" ? null : "c" })}
            options={[{ value: "dense", label: "Dense" }, { value: "comfy", label: "Comfortable" }]} />
          <span className="ml-auto text-[13px] text-muted num">{rows.length} of {all.length} plans</span>
        </div>
        {(activePills.length > 0 || q) && (
          <div className="flex flex-wrap items-center gap-1.5 mt-3 pt-3 border-t border-line">
            {q && <Pill onRemove={() => { setQ(""); setParam({ q: null }); }}>Search: {q}</Pill>}
            {activePills.map(({ d, v }) => (
              <Pill key={`${d.key}:${v}`} onRemove={() => { const s = new Set(filters[d.key]); s.delete(v); setParam({ [d.key]: [...s].join(",") || null }); }}>
                <span className="opacity-70">{d.label}:</span> {d.show(v, all)}
              </Pill>
            ))}
            <button className="text-[12px] text-muted hover:text-fg ml-1" onClick={() => { setQ(""); router.replace(pathname); }}>Clear all</button>
          </div>
        )}
      </div>

      {error && <ErrorBox error={error} onRetry={() => setAttempt((a) => a + 1)} />}
      {!data && !error && <div className="card"><Empty>Loading…</Empty></div>}
      {data && (
        <Card pad={false}>
          <div className="overflow-auto max-h-[calc(100vh-17rem)] rounded-[10px]">
            <table className={`dt ${dense ? "dense" : ""}`}>
              <thead>
                {table.getHeaderGroups().map((hg) => (
                  <tr key={hg.id}>
                    {hg.headers.map((h, i) => {
                      const s = h.column.getIsSorted();
                      return (
                        <th key={h.id} onClick={h.column.getToggleSortingHandler()}
                          className={`${h.column.getCanSort() ? "th-sort" : ""} ${i === 0 ? "sticky-col l" : ""}`}
                          aria-sort={s ? (s === "desc" ? "descending" : "ascending") : "none"}>
                          {flexRender(h.column.columnDef.header, h.getContext())}
                          <span className="text-accent">{s === "desc" ? " ↓" : s === "asc" ? " ↑" : ""}</span>
                        </th>
                      );
                    })}
                  </tr>
                ))}
              </thead>
              <tbody ref={bodyRef}>
                {visible.map((row, idx) => (
                  <tr key={row.id} data-idx={idx} onClick={() => setActive(idx)} className={idx === active ? "is-active" : ""}>
                    {row.getVisibleCells().map((cell, i) => (
                      <td key={cell.id} className={i === 0 ? `sticky-col l ${compare.includes(row.original.code) ? "shadow-[inset_3px_0_0_var(--accent)]" : ""}` : ""}>
                        {flexRender(cell.column.columnDef.cell, cell.getContext())}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
            {visible.length === 0 && <Empty>No plans match these filters.</Empty>}
          </div>
        </Card>
      )}

      {compare.length > 0 && (
        <div className="sticky bottom-3 mt-3 card px-4 py-2 flex flex-wrap items-center gap-2 text-[13px]">
          <span className="text-muted">Compare ({compare.length}/4)</span>
          {compare.map((c) => <Pill key={c} onRemove={() => setCompare(compare.filter((x) => x !== c))}>{byCode.get(c)?.pf} · {byCode.get(c)?.label}</Pill>)}
          <a className="ml-auto text-accent" href={withBase("/analytics")}>Compare holdings on Overlap & metrics →</a>
        </div>
      )}
    </div>
  );
}
