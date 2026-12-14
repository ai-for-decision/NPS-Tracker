"use client";
import { HOSTED } from "@/lib/base";

import { useEffect, useMemo, useState } from "react";
import {
  autoUpdate, flip, FloatingPortal, offset, shift, useClick, useDismiss, useFloating, useInteractions, useRole,
} from "@floating-ui/react";

export interface FundInfo {
  scheme_key: string; pf: string; family: string; universe: "nps" | "mf"; category: string; display_name: string | null;
  months: { month: string; aum?: number | null }[];
}

/** Category tags (sources/mf_universe.yaml) with their colours; NPS schemes keep their own family label. */
export const CATEGORIES: { key: string; label: string; color: string }[] = [
  { key: "Focused", label: "Focused", color: "#3b6fd8" },
  { key: "LM", label: "LM", color: "#c8463c" },
  { key: "Flexi", label: "Flexi", color: "#3a8a4a" },
  { key: "Mid", label: "Mid", color: "#e08a2c" },
  { key: "Small", label: "Small", color: "#c2367a" },
  { key: "Innovation", label: "Innovation", color: "#8b4fd6" },
  { key: "Multi", label: "Multi", color: "#6b7280" },
];
const CAT_TITLE: Record<string, string> = {
  Focused: "Focused", LM: "Large & Mid Cap", Flexi: "Flexi Cap", Mid: "Mid Cap", Small: "Small Cap",
  Innovation: "Innovation (thematic)", Multi: "Multi Asset Allocation",
};
const colorOf = (c: string) => CATEGORIES.find((x) => x.key === c)?.color ?? "#5b6b80";

export function CatChip({ cat }: { cat: string }) {
  const c = colorOf(cat);
  return (
    <span className="inline-flex items-center h-[18px] px-1.5 rounded text-[11px] font-medium whitespace-nowrap"
      style={{ color: c, background: `${c}1f`, border: `1px solid ${c}55` }} title={CAT_TITLE[cat] ?? cat} data-testid="cat-chip">
      {cat.startsWith("NPS ") ? cat.slice(4) : cat}
    </span>
  );
}

let cache: Promise<FundInfo[]> | null = null;
export function useFunds(): FundInfo[] {
  const [funds, setFunds] = useState<FundInfo[]>([]);
  useEffect(() => {
    cache = cache ?? fetch("/api/holdings/schemes").then((r) => r.json());
    cache.then(setFunds).catch(() => { cache = null; });
  }, []);
  return funds;
}

export interface PendingHouse { amc: string; page: string; why: string; waiting: number; funds: { scheme: string; name: string | null; category: string | null; loaded: boolean }[] }
let pendingCache: Promise<{ inbox: string; houses: PendingHouse[] }> | null = null;
/** Fund houses we may not fetch automatically: shown, with the reason and where to download, never hidden. */
export function usePending() {
  const [d, setD] = useState<{ inbox: string; houses: PendingHouse[] } | null>(null);
  useEffect(() => {
    pendingCache = pendingCache ?? fetch("/api/mf/pending").then((r) => r.json());
    pendingCache.then(setD).catch(() => { pendingCache = null; });
  }, []);
  return d;
}

export const fundLabel = (f: FundInfo | undefined, key = "") =>
  f ? (f.universe === "mf" ? `${f.pf} ${f.family}` : `${f.pf} · ${f.family}`) : key;

type Props = {
  label: string;
  /** limit the list to these keys (e.g. funds loaded for the chosen month) */
  allowed?: string[];
  /** which universes to offer; "all" shows an NPS / Mutual funds switch */
  universe?: "nps" | "mf" | "all";
  disabledKeys?: string[];
  placeholder?: string;
  testId?: string;
} & (
  | { mode: "single"; value: string; onChange: (key: string) => void }
  | { mode: "multi"; value: Set<string>; onChange: (keys: Set<string>) => void; allLabel?: string }
);

export function FundPicker(props: Props) {
  const { label, allowed, universe = "all", disabledKeys = [], placeholder = "Choose a fund…", testId } = props;
  const all = useFunds();
  const pending = usePending();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [cats, setCats] = useState<Set<string>>(new Set());
  const [amc, setAmc] = useState("");
  const selectedKey = props.mode === "single" ? props.value : "";
  const current = all.find((f) => f.scheme_key === selectedKey);
  const [uni, setUni] = useState<"nps" | "mf">(universe === "mf" ? "mf" : "nps");
  useEffect(() => { if (current && universe === "all") setUni(current.universe); }, [current, universe]);
  useEffect(() => { if (universe !== "all") setUni(universe); }, [universe]);

  const { refs, floatingStyles, context } = useFloating({
    open, onOpenChange: setOpen, placement: "bottom-start", whileElementsMounted: autoUpdate,
    middleware: [offset(6), flip(), shift({ padding: 8 })],
  });
  const { getReferenceProps, getFloatingProps } = useInteractions([useClick(context), useDismiss(context), useRole(context, { role: "dialog" })]);

  const pool = useMemo(() => all.filter((f) => f.universe === uni && (!allowed || allowed.includes(f.scheme_key))), [all, uni, allowed]);
  const catCounts = useMemo(() => {
    const m = new Map<string, number>();
    pool.forEach((f) => m.set(f.category, (m.get(f.category) ?? 0) + 1));
    return m;
  }, [pool]);
  const amcs = useMemo(() => [...new Set(pool.filter((f) => !cats.size || cats.has(f.category)).map((f) => f.pf))].sort((x, y) => x.localeCompare(y, undefined, { sensitivity: "base" })), [pool, cats]);
  const shown = useMemo(() => {
    const words = q.toLowerCase().split(/\s+/).filter(Boolean);
    return pool.filter((f) => (!cats.size || cats.has(f.category)) && (!amc || f.pf === amc) &&
      words.every((w) => `${f.pf} ${f.family} ${f.display_name ?? ""} ${CAT_TITLE[f.category] ?? f.category}`.toLowerCase().includes(w)))
      .sort((a, b) => a.pf.localeCompare(b.pf) || a.family.localeCompare(b.family));
  }, [pool, cats, amc, q]);
  const waiting = useMemo(() => {
    if (uni !== "mf" || !pending) return [];
    const words = q.toLowerCase().split(/\s+/).filter(Boolean);
    return pending.houses.filter((h) => h.waiting > 0 && (!amc || amc === h.amc)).map((h) => ({
      ...h, funds: h.funds.filter((f) => !f.loaded && (!cats.size || (f.category && cats.has(f.category))) &&
        words.every((w) => `${h.amc} ${f.name ?? ""}`.toLowerCase().includes(w))),
    })).filter((h) => h.funds.length > 0);
  }, [uni, pending, q, amc, cats]);
  const groups = useMemo(() => {
    const g = new Map<string, FundInfo[]>();
    shown.forEach((f) => g.set(f.pf, [...(g.get(f.pf) ?? []), f]));
    return [...g.entries()];
  }, [shown]);
  const npsCats = [...catCounts.keys()].filter((c) => !CATEGORIES.some((x) => x.key === c)).sort();
  const chipList = uni === "mf" ? CATEGORIES.filter((c) => catCounts.has(c.key)).map((c) => c.key) : npsCats;

  const summary = props.mode === "single"
    ? (current ? <><span className="truncate">{fundLabel(current)}</span><CatChip cat={current.category} /></> : <span className="text-muted">{placeholder}</span>)
    : <span className="truncate">{props.value.size === 0 ? (props.allLabel ?? "All funds")
        : props.value.size === 1 ? fundLabel(all.find((f) => props.value.has(f.scheme_key)), [...props.value][0]) : `${props.value.size} funds`}</span>;

  const pick = (k: string) => {
    if (props.mode === "single") { props.onChange(k); setOpen(false); return; }
    const s = new Set(props.value); if (s.has(k)) s.delete(k); else s.add(k); props.onChange(s);
  };

  return (
    <>
      <button type="button" ref={refs.setReference} {...getReferenceProps()} aria-label={label} data-testid={testId ?? "fund-picker"}
        className={`btn max-w-[24rem] ${props.mode === "multi" && props.value.size ? "is-on" : ""}`} aria-expanded={open}>
        {props.mode === "multi" && <span className="text-muted">Funds:</span>}
        <span className="flex items-center gap-1.5 min-w-0">{summary}</span>
        <span className="text-subtle">▾</span>
      </button>
      {open && (
        <FloatingPortal>
          <div ref={refs.setFloating} style={floatingStyles} {...getFloatingProps()} className="pop z-50 w-[30rem] max-w-[95vw] p-2.5" data-testid="fund-picker-panel">
            {universe === "all" && (
              <div className="flex gap-1 mb-2" role="tablist" aria-label="Universe">
                {(["nps", "mf"] as const).map((u) => (
                  <button key={u} role="tab" aria-selected={uni === u} onClick={() => { setUni(u); setCats(new Set()); setAmc(""); }}
                    className={`btn h-7 text-[12px] ${uni === u ? "is-on" : ""}`}>{u === "nps" ? "NPS pension funds" : "Mutual funds"}</button>
                ))}
              </div>
            )}
            {chipList.length > 1 && (
              <div className="flex flex-wrap gap-1.5 mb-2" aria-label="Categories">
                {chipList.map((c) => {
                  const on = cats.has(c);
                  const col = colorOf(c);
                  return (
                    <button key={c} type="button" aria-pressed={on} data-testid={`cat-filter-${c}`}
                      onClick={() => setCats((s) => { const x = new Set(s); if (x.has(c)) x.delete(c); else x.add(c); return x; })}
                      className="h-7 px-2 rounded-md text-[12px] font-medium inline-flex items-center gap-1 transition-colors"
                      style={{ color: on ? "#fff" : col, background: on ? col : `${col}1a`, border: `1px solid ${col}66` }}
                      title={CAT_TITLE[c] ?? c}>
                      {c.startsWith("NPS ") ? c.slice(4) : c}<span className="opacity-75 tabular-nums">{catCounts.get(c)}</span>
                    </button>
                  );
                })}
                {cats.size > 0 && <button className="text-[12px] text-muted hover:text-fg px-1" onClick={() => setCats(new Set())}>clear</button>}
              </div>
            )}
            <div className="flex gap-2 mb-2">
              <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search fund or house…" aria-label="Search funds" className="input flex-1 min-w-0" />
              {uni === "mf" && (
                <select aria-label="Fund house" value={amc} onChange={(e) => setAmc(e.target.value)} className="input max-w-[11rem]">
                  <option value="">All fund houses ({amcs.length})</option>
                  {amcs.map((a) => <option key={a} value={a}>{a}</option>)}
                  {(pending?.houses ?? []).filter((h) => h.waiting > 0 && !amcs.includes(h.amc)).map((h) => <option key={h.amc} value={h.amc}>{h.amc} (no data yet)</option>)}
                </select>
              )}
            </div>
            {props.mode === "multi" && (
              <div className="flex justify-between text-xs px-1 pb-1.5 border-b border-line mb-1">
                <button type="button" className="text-accent" onClick={() => props.onChange(new Set(shown.map((f) => f.scheme_key)))}>Select shown ({shown.length})</button>
                <button type="button" className="text-muted hover:text-fg" onClick={() => props.onChange(new Set())}>Clear ({(props.allLabel ?? "all funds").toLowerCase()})</button>
              </div>
            )}
            <div className="max-h-80 overflow-auto" role="listbox" aria-label={label} aria-multiselectable={props.mode === "multi"}>
              {groups.map(([house, fs]) => (
                <div key={house} className="mb-1">
                  {uni === "mf" && <div className="text-[11px] uppercase tracking-wide text-subtle px-1.5 pt-1.5 pb-0.5">{house}</div>}
                  {fs.map((f) => {
                    const sel = props.mode === "single" ? f.scheme_key === props.value : props.value.has(f.scheme_key);
                    const dis = disabledKeys.includes(f.scheme_key) && !sel;
                    return (
                      <button key={f.scheme_key} type="button" role="option" aria-selected={sel} disabled={dis} data-key={f.scheme_key}
                        onClick={() => pick(f.scheme_key)}
                        className={`w-full flex items-center gap-2 px-1.5 py-1 rounded text-left text-[13px] ${sel ? "bg-accent-soft" : "hover:bg-panel"} ${dis ? "opacity-40 cursor-not-allowed" : ""}`}>
                        {props.mode === "multi" && <input type="checkbox" readOnly checked={sel} tabIndex={-1} className="accent-[var(--accent)]" />}
                        <span className="flex-1 min-w-0 truncate">{uni === "mf" ? f.family : `${f.pf} · ${f.family}`}</span>
                        <CatChip cat={f.category} />
                        <span className="text-[11px] text-subtle tabular-nums w-14 text-right">{f.months.length} mo</span>
                      </button>
                    );
                  })}
                </div>
              ))}
              {shown.length === 0 && waiting.length === 0 && <div className="text-muted text-sm px-1 py-3">No fund matches.</div>}
              {waiting.length > 0 && (
                <div className="mt-2 pt-2 border-t border-line" data-testid="waiting-houses">
                  <div className="text-[11px] uppercase tracking-wide text-subtle px-1.5 pb-1">Waiting for a downloaded file</div>
                  {waiting.map((h) => (
                    <div key={h.amc} className="px-1.5 py-1.5 rounded text-[12px]" data-testid="waiting-house">
                      <div className="flex items-center gap-2">
                        <span className="font-medium text-[13px]">{h.amc}</span>
                        <span className="text-muted">{h.funds.length} fund{h.funds.length === 1 ? "" : "s"}</span>
                        <a href={h.page} target="_blank" rel="noreferrer" className="ml-auto text-accent whitespace-nowrap">Download page ↗</a>
                      </div>
                      <div className="text-muted">{h.funds.map((f) => f.name).join(" · ")}</div>
                      <div className="text-subtle">Not fetched automatically: {h.why}. {HOSTED || !pending?.inbox
                        ? "An admin uploads its monthly file (Admin → Data updates) and the next update loads it."
                        : <>Save the monthly portfolio file into “{pending.inbox.split("/").pop()}” and it loads on its own.</>}</div>
                    </div>
                  ))}
                </div>
              )}
            </div>
            <div className="text-[11px] text-muted pt-1.5 border-t border-line mt-1">{shown.length} of {pool.length} funds{uni === "mf" && pending ? ` · ${pending.houses.reduce((n, h) => n + h.waiting, 0)} more waiting for a downloaded file` : ""} · "mo" = months loaded</div>
          </div>
        </FloatingPortal>
      )}
    </>
  );
}
