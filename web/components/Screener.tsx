"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
  ColumnDef,
  SortingState,
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  useReactTable,
} from "@tanstack/react-table";
import { Meta, PERIODS, Period, Row, ScreenerData } from "@/lib/types";
import { ASSET_LABEL, SECTOR_LABEL, fmtDate, nav, pctText } from "@/lib/format";
import { Sparkline } from "./Sparkline";
import { Nav } from "./Nav";

type Dim = "pf" | "fam" | "ac" | "tier" | "plan" | "sec" | "msf";
const DIMS: { key: Dim; label: string; get: (r: Row) => string; show: (v: string, rows: Row[]) => string }[] = [
  { key: "pf", label: "Pension fund", get: (r) => r.pfm_id, show: (v, rows) => rows.find((r) => r.pfm_id === v)?.pf ?? v },
  { key: "ac", label: "Asset class", get: (r) => r.asset_class ?? "Other", show: (v) => ASSET_LABEL[v] ?? v },
  { key: "tier", label: "Tier", get: (r) => (r.tier ? `Tier ${r.tier}` : "Other"), show: (v) => v },
  { key: "plan", label: "Variant", get: (r) => r.plan, show: (v) => (v === "NA" ? "Single" : v === "GS" ? "GS (govt sector)" : v) },
  { key: "sec", label: "Sector", get: (r) => r.sector ?? "unlisted", show: (v) => SECTOR_LABEL[v] ?? "Not in NPS Trust list" },
  { key: "fam", label: "Scheme", get: (r) => r.family_group, show: (v) => v },
  { key: "msf", label: "MSF category", get: (r) => r.msf?.category ?? "Not MSF", show: (v) => v },
];

function parseSet(s: string | null): Set<string> {
  return new Set((s ?? "").split(",").filter(Boolean));
}

export default function Screener() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const [data, setData] = useState<ScreenerData | null>(null);
  const [meta, setMeta] = useState<Meta | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [active, setActive] = useState(0);
  const [compare, setCompare] = useState<string[]>([]);
  const [dark, setDark] = useState(false);
  const searchRef = useRef<HTMLInputElement>(null);
  const tableRef = useRef<HTMLTableSectionElement>(null);

  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    // Never wait forever: time out after 15 s and offer a retry.
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), 15_000);
    const get = (u: string) => fetch(u, { signal: ctl.signal, cache: "no-store" }).then((r) => {
      if (!r.ok) throw new Error(`${u} returned HTTP ${r.status}`);
      return r.json();
    });
    setError(null);
    Promise.all([get("/api/screener"), get("/api/meta")])
      .then(([s, m]) => { setData(s); setMeta(m); })
      .catch((e) => setError(e?.name === "AbortError" ? "the local server did not answer within 15 s" : String(e?.message ?? e)))
      .finally(() => clearTimeout(timer));
    setDark(document.documentElement.classList.contains("dark"));
    return () => { clearTimeout(timer); ctl.abort(); };
  }, [attempt]);

  // ---------------- URL state (search text is local, written to the URL after a pause)
  const urlQ = params.get("q") ?? "";
  const [q, setQ] = useState(urlQ);
  const typing = useRef(false);
  useEffect(() => { if (!typing.current) setQ(urlQ); }, [urlQ]);
  const filters = useMemo(() => Object.fromEntries(DIMS.map((d) => [d.key, parseSet(params.get(d.key))])) as Record<Dim, Set<string>>, [params]);
  const rankP = (params.get("rp") as Period) || "1Y";
  const dense = params.get("d") !== "c";
  const sortParam = params.get("sort") ?? "1Y.desc";
  const sorting: SortingState = useMemo(() => {
    const [id, dir] = sortParam.split(".");
    return id ? [{ id, desc: dir !== "asc" }] : [];
  }, [sortParam]);

  const setParam = useCallback((updates: Record<string, string | null>) => {
    const p = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(updates)) {
      if (v === null || v === "") p.delete(k); else p.set(k, v);
    }
    const s = p.toString();
    router.replace(s ? `${pathname}?${s}` : pathname, { scroll: false });
  }, [params, pathname, router]);

  useEffect(() => {
    if (q === urlQ) { typing.current = false; return; }
    const id = setTimeout(() => { typing.current = false; setParam({ q: q || null }); }, 250);
    return () => clearTimeout(id);
  }, [q, urlQ, setParam]);

  const toggleFilter = (dim: Dim, v: string) => {
    const s = new Set(filters[dim]);
    if (s.has(v)) s.delete(v); else s.add(v);
    setParam({ [dim]: [...s].join(",") || null });
  };

  // ---------------- filtering + facet counts
  const all = data?.rows ?? [];
  const matchQ = useCallback((r: Row) => {
    if (!q) return true;
    const hay = `${r.pf} ${r.pf_name} ${r.label} ${r.name} ${r.code}`.toLowerCase();
    return q.toLowerCase().split(/\s+/).every((w) => hay.includes(w));
  }, [q]);
  const passes = useCallback((r: Row, except?: Dim) =>
    DIMS.every((d) => d.key === except || filters[d.key].size === 0 || filters[d.key].has(d.get(r))), [filters]);

  const rows = useMemo(() => all.filter((r) => matchQ(r) && passes(r)), [all, matchQ, passes]);
  const facets = useMemo(() => DIMS.map((d) => {
    const counts = new Map<string, number>();
    for (const r of all) if (matchQ(r) && passes(r, d.key)) counts.set(d.get(r), (counts.get(d.get(r)) ?? 0) + 1);
    const values = [...new Set(all.map(d.get))].sort((a, b) => d.show(a, all).localeCompare(d.show(b, all)));
    return { ...d, values, counts };
  }), [all, matchQ, passes]);

  // ---------------- table
  const columns = useMemo<ColumnDef<Row>[]>(() => [
    {
      id: "scheme", header: "Scheme", accessorFn: (r) => `${r.pf} ${r.label}`,
      cell: ({ row: { original: r } }) => (
        <div className="min-w-[15rem] max-w-[22rem]">
          <div className="font-medium truncate" title={r.name}>{r.pf} · {r.label}</div>
          <div className="text-xs text-muted truncate">
            {r.code}{r.msf ? ` · MSF: equity ${r.msf.equity_band}${r.msf.fixed_income_band && r.msf.fixed_income_band !== "-" ? `, fixed income ${r.msf.fixed_income_band}` : ""} · AUM ${r.msf.aum}` : ""}
            {r.link ? ` · history before ${fmtDate(r.link.date)} is ${r.link.predecessor}` : ""}{!r.classified ? " · not in NPS Trust's scheme list" : ""}
          </div>
        </div>
      ),
    },
    {
      id: "nav", header: "NAV", accessorFn: (r) => r.nav,
      cell: ({ row: { original: r } }) => (
        <div className="text-right num">
          <div>{nav(r.nav)}</div>
          {data?.as_of && r.nav_date !== data.as_of && <div className="text-xs text-neg">as of {fmtDate(r.nav_date)}</div>}
        </div>
      ),
    },
    ...PERIODS.map<ColumnDef<Row>>((p) => ({
      id: p, header: p, accessorFn: (r) => r.returns[p]?.ret ?? undefined, sortUndefined: "last",
      cell: ({ row: { original: r } }) => {
        const x = r.returns[p];
        if (!x || x.ret === null) return <div className="text-right text-muted" title={x?.note ?? "not available"}>—</div>;
        const tip = `${p}: ${x.method === "cagr" ? "annualised (CAGR)" : "absolute"} from ${fmtDate(x.start_date)}` +
          (x.rank ? ` · rank ${x.rank} of ${x.rank_of} in ${r.label}` : "") +
          (x.uses_link ? ` · uses ${r.link?.predecessor} history before ${fmtDate(r.link?.date)}` : "");
        return (
          <div className={`text-right num ${x.ret > 0 ? "text-pos" : x.ret < 0 ? "text-neg" : ""}`} title={tip}>
            {pctText(x.ret_2dp)}{x.uses_link && <sup className="text-muted">†</sup>}
          </div>
        );
      },
    })),
    {
      id: "rank", header: `Rank ${rankP}`, accessorFn: (r) => r.returns[rankP]?.rank ?? undefined, sortUndefined: "last",
      cell: ({ row: { original: r } }) => {
        const x = r.returns[rankP];
        if (!x?.rank) return <div className="text-right text-muted">—</div>;
        const ch = x.rank_change;
        return (
          <div className="text-right num whitespace-nowrap" title={`Rank in ${r.label}; change vs ${fmtDate(data?.rank_change_vs)}`}>
            {x.rank}<span className="text-muted">/{x.rank_of}</span>{" "}
            {ch ? <span className={ch > 0 ? "text-pos" : "text-neg"}>{ch > 0 ? "▲" : "▼"}{Math.abs(ch)}</span> : <span className="text-muted">·</span>}
          </div>
        );
      },
    },
    { id: "spark", header: "1Y NAV", enableSorting: false, cell: ({ row: { original: r } }) => <Sparkline values={r.spark} /> },
  ], [data?.as_of, data?.rank_change_vs, rankP]);

  const table = useReactTable({
    data: rows, columns, state: { sorting },
    onSortingChange: (up) => {
      const next = typeof up === "function" ? up(sorting) : up;
      setParam({ sort: next[0] ? `${next[0].id}.${next[0].desc ? "desc" : "asc"}` : null });
    },
    getCoreRowModel: getCoreRowModel(), getSortedRowModel: getSortedRowModel(),
    sortDescFirst: true,
  });
  const visible = table.getRowModel().rows;

  // ---------------- keyboard
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const typing = (e.target as HTMLElement)?.tagName === "INPUT";
      if (e.key === "/" && !typing) { e.preventDefault(); searchRef.current?.focus(); return; }
      if (e.key === "Escape" && typing) { (e.target as HTMLInputElement).blur(); return; }
      if (typing || e.metaKey || e.ctrlKey) return;
      if (e.key === "j" || e.key === "k") {
        e.preventDefault();
        setActive((a) => Math.max(0, Math.min(visible.length - 1, a + (e.key === "j" ? 1 : -1))));
      } else if (e.key === "c" && visible[active]) {
        const code = visible[active].original.code;
        setCompare((c) => (c.includes(code) ? c.filter((x) => x !== code) : c.length < 4 ? [...c, code] : c));
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [visible, active]);
  useEffect(() => { setActive((a) => Math.min(a, Math.max(0, visible.length - 1))); }, [visible.length]);
  useEffect(() => {
    tableRef.current?.querySelector(`[data-idx="${active}"]`)?.scrollIntoView({ block: "nearest" });
  }, [active]);

  const toggleTheme = () => {
    const d = !dark;
    document.documentElement.classList.toggle("dark", d);
    try { localStorage.setItem("theme", d ? "dark" : "light"); } catch {}
    setDark(d);
  };

  const anyFilter = q || DIMS.some((d) => filters[d.key].size > 0);
  const byCode = useMemo(() => new Map(all.map((r) => [r.code, r])), [all]);
  const cellPad = dense ? "px-2 py-1" : "px-3 py-2.5";

  return (
    <div className="min-h-screen flex flex-col">
      <header className="border-b border-line px-4 py-3 flex flex-wrap items-center gap-x-4 gap-y-2">
        <Nav />
        <span className="text-sm text-muted">
          Data as of <b className="text-fg">{fmtDate(data?.as_of)}</b>
          {meta?.last_run && <> · last update {meta.last_run.status === "ok" ? "OK" : meta.last_run.status}</>}
          {meta && meta.open_quarantine > 0 && <span className="text-neg"> · {meta.open_quarantine} quarantined file(s)</span>}
          {meta && meta.nav_conflicts > 0 && <span className="text-neg"> · {meta.nav_conflicts} NAV conflict(s)</span>}
        </span>
        <div className="ml-auto flex items-center gap-2 text-sm">
          <input
            ref={searchRef} value={q} onChange={(e) => { typing.current = true; setQ(e.target.value); }}
            placeholder="Search  ( / )" aria-label="Search schemes"
            className="border border-line bg-panel rounded px-2 py-1 w-56 outline-none focus:border-accent"
          />
          <label className="flex items-center gap-1 text-muted">
            Rank by
            <select value={rankP} onChange={(e) => setParam({ rp: e.target.value === "1Y" ? null : e.target.value })}
              className="border border-line bg-panel rounded px-1 py-1 text-fg">
              {PERIODS.map((p) => <option key={p}>{p}</option>)}
            </select>
          </label>
          <button onClick={() => setParam({ d: dense ? "c" : null })} className="border border-line rounded px-2 py-1 hover:bg-panel">
            {dense ? "Comfortable" : "Dense"}
          </button>
          <button onClick={toggleTheme} className="border border-line rounded px-2 py-1 hover:bg-panel" aria-label="Toggle theme">
            {dark ? "Light" : "Dark"}
          </button>
        </div>
      </header>

      <section className="px-4 py-2 border-b border-line space-y-1.5 text-sm">
        {facets.map((f) => (
          <div key={f.key} className="flex flex-wrap items-baseline gap-1.5">
            <span className="text-muted w-24 shrink-0">{f.label}</span>
            {f.values.map((v) => {
              const on = filters[f.key].has(v);
              const n = f.counts.get(v) ?? 0;
              return (
                <button key={v} onClick={() => toggleFilter(f.key, v)} aria-pressed={on}
                  className={`rounded-full border px-2 py-0.5 text-xs ${on ? "bg-accent-soft border-accent text-accent" : "border-line hover:bg-panel"} ${n === 0 && !on ? "opacity-40" : ""}`}>
                  {f.show(v, all)} <span className="text-muted num">{n}</span>
                </button>
              );
            })}
          </div>
        ))}
        <div className="flex items-center gap-3 text-muted pt-0.5">
          <span className="num">{rows.length} of {all.length} variants</span>
          {anyFilter && <button className="text-accent" onClick={() => { setQ(""); router.replace(pathname); }}>Clear all</button>}
          <span className="ml-auto text-xs">
            Keys: / search · j/k move · c compare · † return includes the predecessor code's history (as NPS Trust publishes it) · MSF category = our grouping of NPS Trust's published equity band
          </span>
        </div>
      </section>

      {error && (
        <div className="p-4 text-neg">
          Could not load data: {error}. Is <code>nps serve</code> running?{" "}
          <button className="underline text-accent" onClick={() => setAttempt((a) => a + 1)}>Retry</button>
        </div>
      )}
      {!data && !error && <div className="p-4 text-muted">Loading…</div>}

      {data && (
        <div className="flex-1 overflow-auto">
          <table className="text-sm border-separate border-spacing-0 w-max min-w-full">
            <thead className="sticky top-0 z-20 bg-bg">
              {table.getHeaderGroups().map((hg) => (
                <tr key={hg.id}>
                  {hg.headers.map((h, i) => {
                    const s = h.column.getIsSorted();
                    return (
                      <th key={h.id} onClick={h.column.getToggleSortingHandler()}
                        className={`${cellPad} border-b border-line font-medium text-muted whitespace-nowrap select-none ${h.column.getCanSort() ? "cursor-pointer hover:text-fg" : ""} ${i === 0 ? "sticky left-0 z-30 bg-bg text-left" : "text-right"}`}
                        aria-sort={s ? (s === "desc" ? "descending" : "ascending") : "none"}>
                        {flexRender(h.column.columnDef.header, h.getContext())}{s === "desc" ? " ↓" : s === "asc" ? " ↑" : ""}
                      </th>
                    );
                  })}
                </tr>
              ))}
            </thead>
            <tbody ref={tableRef}>
              {visible.map((row, idx) => {
                const isActive = idx === active;
                const inCmp = compare.includes(row.original.code);
                return (
                  <tr key={row.id} data-idx={idx} onClick={() => setActive(idx)}
                    className={`${isActive ? "bg-[var(--row-active)]" : "hover:bg-[var(--row-hover)]"}`}>
                    {row.getVisibleCells().map((cell, i) => (
                      <td key={cell.id}
                        className={`${cellPad} border-b border-line align-middle ${i === 0 ? `sticky left-0 z-10 ${isActive ? "bg-[var(--row-active)]" : "bg-bg"} ${inCmp ? "shadow-[inset_3px_0_0_var(--accent)]" : ""}` : ""}`}>
                        {flexRender(cell.column.columnDef.cell, cell.getContext())}
                      </td>
                    ))}
                  </tr>
                );
              })}
              {visible.length === 0 && (
                <tr><td colSpan={columns.length} className="p-6 text-center text-muted">No variants match these filters.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      {compare.length > 0 && (
        <footer className="sticky bottom-0 border-t border-line bg-panel px-4 py-2 flex flex-wrap items-center gap-2 text-sm">
          <span className="text-muted">Compare ({compare.length}/4):</span>
          {compare.map((c) => (
            <button key={c} onClick={() => setCompare(compare.filter((x) => x !== c))}
              className="rounded-full border border-accent text-accent px-2 py-0.5 text-xs">
              {byCode.get(c)?.pf} · {byCode.get(c)?.label} ✕
            </button>
          ))}
          <span className="ml-auto text-muted text-xs">Overlap and compare pages arrive in M5.</span>
        </footer>
      )}
    </div>
  );
}
