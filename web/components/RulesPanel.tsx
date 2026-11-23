"use client";

import { useEffect, useState } from "react";
import type { TRow } from "./Tracker";

export interface Rule {
  id: string;
  name: string;
  metric: "flow_cr" | "active_dw" | "dq_pct" | "w" | "months_held" | "status";
  op: ">" | "<" | "abs>" | "is";
  value: string; // number, or a status for metric 'status'
  color: string;
  min_w: number; // ignore holdings under this % of AUM (minimum-base filter)
  group: string; // 'any' or an asset group
  name_filter: string;
}

const METRICS: Record<Rule["metric"], string> = {
  flow_cr: "Flow ₹ (crore)", active_dw: "Active Δ weight (pp)", dq_pct: "Δ shares (%)", w: "Weight (% AUM)",
  months_held: "Months held", status: "Status",
};
const COLORS = ["#e5484d", "#f5a524", "#30a46c", "#3e63dd", "#8e4ec6", "#12a594"];
const PAGE = "tracker";
const SET_NAME = "Tracker rules";

function metricValue(r: TRow, m: Rule["metric"]): number | string | null {
  const c = r.change;
  if (!c) return null;
  switch (m) {
    case "flow_cr": return c.flow === null ? null : c.flow / 1e7;
    case "active_dw": return c.active_dw;
    case "dq_pct": return c.negligible_base ? null : c.dq_pct;
    case "w": return c.w;
    case "months_held": return c.months_held;
    case "status": return c.negligible_base && c.status === "ADD" ? "NEW" : c.status;
  }
}

export function evalRules(rules: Rule[], r: TRow): Rule[] {
  return rules.filter((rule) => {
    if ((r.change?.w ?? 0) < rule.min_w && r.change?.status !== "EXIT") return false;
    if (rule.group !== "any" && r.group !== rule.group) return false;
    if (rule.name_filter && !r.name.toLowerCase().includes(rule.name_filter.toLowerCase())) return false;
    const v = metricValue(r, rule.metric);
    if (v === null) return false;
    if (rule.metric === "status") return String(v) === rule.value;
    const x = Number(rule.value);
    if (Number.isNaN(x)) return false;
    const n = Number(v);
    return rule.op === ">" ? n > x : rule.op === "<" ? n < x : Math.abs(n) > x;
  });
}

const blank = (i: number): Rule => ({
  id: Math.random().toString(36).slice(2, 9), name: `Rule ${i + 1}`, metric: "flow_cr", op: "abs>", value: "5",
  color: COLORS[i % COLORS.length], min_w: 0.1, group: "any", name_filter: "",
});

export function RulesPanel({ rules, setRules, rows }: { rules: Rule[]; setRules: (r: Rule[]) => void; rows: TRow[] }) {
  const [savedId, setSavedId] = useState<number | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  useEffect(() => {
    fetch(`/api/screens?page=${PAGE}`).then((r) => r.json()).then((list: { id: number; name: string; rule: { rules: Rule[] } }[]) => {
      const s = list.find((x) => x.name === SET_NAME);
      if (s) { setSavedId(s.id); setRules(s.rule.rules ?? []); }
    }).catch(() => setMsg("Could not load saved rules"));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const update = (i: number, patch: Partial<Rule>) => setRules(rules.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  const save = async () => {
    const r = await fetch("/api/screens", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: SET_NAME, page: PAGE, rule: { rules } }) });
    if (r.ok) { setSavedId((await r.json()).id); setMsg("Saved"); } else setMsg(`Save failed (HTTP ${r.status})`);
    setTimeout(() => setMsg(null), 2000);
  };
  const groups = ["any", ...Array.from(new Set(rows.map((r) => r.group)))];
  const counts = rules.map((rule) => rows.filter((r) => evalRules([rule], r).length).length);

  return (
    <aside className="w-80 shrink-0 border-l border-line bg-panel overflow-auto p-3 text-sm space-y-3" aria-label="Highlight rules">
      <div className="flex items-center justify-between">
        <h2 className="font-semibold">Highlight rules</h2>
        <div className="flex gap-1">
          <button onClick={() => setRules([...rules, blank(rules.length)])} className="border border-line rounded px-2 py-0.5 hover:bg-bg">+ Rule</button>
          <button onClick={save} className="border border-accent text-accent rounded px-2 py-0.5">Save</button>
        </div>
      </div>
      {msg && <div className="text-xs text-muted">{msg}{savedId ? ` (screen #${savedId})` : ""}</div>}
      {rules.length === 0 && <p className="text-muted">No rules yet. A rule colours the left edge of matching holdings in the latest month.</p>}
      {rules.map((r, i) => (
        <div key={r.id} className="rounded border border-line bg-bg p-2 space-y-1.5" style={{ boxShadow: `inset 4px 0 0 ${r.color}` }}>
          <div className="flex items-center gap-1">
            <input value={r.name} onChange={(e) => update(i, { name: e.target.value })} aria-label="Rule name"
              className="flex-1 bg-transparent border-b border-line outline-none" />
            <span className="text-xs text-muted num">{counts[i]} match</span>
            <button onClick={() => setRules(rules.filter((_, j) => j !== i))} aria-label="Delete rule" className="text-muted hover:text-neg px-1">✕</button>
          </div>
          <div className="flex gap-1">
            <select value={r.metric} onChange={(e) => update(i, { metric: e.target.value as Rule["metric"], op: e.target.value === "status" ? "is" : r.op === "is" ? "abs>" : r.op, value: e.target.value === "status" ? "NEW" : r.value })}
              className="flex-1 border border-line bg-panel rounded px-1">
              {Object.entries(METRICS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
            {r.metric === "status" ? (
              <select value={r.value} onChange={(e) => update(i, { value: e.target.value })} className="border border-line bg-panel rounded px-1">
                {["NEW", "REENTRY", "EXIT", "ADD", "TRIM", "HOLD"].map((s) => <option key={s}>{s}</option>)}
              </select>
            ) : (
              <>
                <select value={r.op} onChange={(e) => update(i, { op: e.target.value as Rule["op"] })} className="border border-line bg-panel rounded px-1">
                  <option value="abs>">|x| &gt;</option><option value=">">&gt;</option><option value="<">&lt;</option>
                </select>
                <input value={r.value} onChange={(e) => update(i, { value: e.target.value })} inputMode="decimal" aria-label="Threshold"
                  className="w-16 border border-line bg-panel rounded px-1 num" />
              </>
            )}
          </div>
          <div className="flex gap-1 items-center text-xs">
            <label className="text-muted">ignore under</label>
            <input value={r.min_w} onChange={(e) => update(i, { min_w: Number(e.target.value) || 0 })} inputMode="decimal"
              className="w-12 border border-line bg-panel rounded px-1 num" aria-label="Minimum weight" />
            <span className="text-muted">% AUM</span>
            <select value={r.group} onChange={(e) => update(i, { group: e.target.value })} className="ml-auto border border-line bg-panel rounded px-1">
              {groups.map((g) => <option key={g} value={g}>{g === "any" ? "any asset" : g}</option>)}
            </select>
          </div>
          <div className="flex gap-1 items-center text-xs">
            <input value={r.name_filter} onChange={(e) => update(i, { name_filter: e.target.value })} placeholder="name contains…"
              className="flex-1 border border-line bg-panel rounded px-1" />
            {COLORS.map((c) => (
              <button key={c} onClick={() => update(i, { color: c })} aria-label={`colour ${c}`}
                className={`w-4 h-4 rounded-full ${r.color === c ? "ring-2 ring-offset-1 ring-fg" : ""}`} style={{ background: c }} />
            ))}
          </div>
        </div>
      ))}
      {rules.length > 0 && (
        <div className="text-xs text-muted">Legend: {rules.map((r, i) => (
          <span key={r.id} className="inline-flex items-center gap-1 mr-2"><span className="w-2 h-2 rounded-full inline-block" style={{ background: r.color }} />{r.name} ({counts[i]})</span>
        ))}</div>
      )}
    </aside>
  );
}
