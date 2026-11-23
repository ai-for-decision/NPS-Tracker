"use client";

import { ReactNode, useEffect, useState } from "react";
import {
  FloatingPortal, autoUpdate, flip, offset, safePolygon, shift, useClick, useDismiss, useFloating,
  useFocus, useHover, useInteractions, useRole,
} from "@floating-ui/react";
import { NumMode, count, monthLabel, pp, rupees } from "@/lib/money";

export interface PopupData {
  instrument: { id: number; name: string; isin: string | null; asset_type: string; industry: string | null };
  month: string; prev_month: string | null; status: string; negligible_base: boolean; estimated: boolean;
  notes: string | null; price: number | null; price_prev: number | null; price_source: string | null;
  q: number | null; q_prev: number | null; dq: number | null; dq_pct: number | null;
  v: number | null; v_prev: number | null; w: number | null; w_prev: number | null; passive_w: number | null;
  w_disclosed: number | null; w_disclosed_differs: boolean;
  active_dw: number | null; drift_dw: number | null; flow: number | null; price_effect: number | null;
  r_i: number | null; r_p: number | null; rank: number | null; holders: number | null; holders_of: number | null;
  months_held: number; history: { month: string; q: number | null; w: number | null }[];
  source: { pf: string; sheet: string; row: number; as_of: string; local_file: string; url: string } | null;
  prev_source: { pf: string; sheet: string; row: number; as_of: string; local_file: string; url: string } | null;
}

const cache = new Map<string, Promise<PopupData>>();
function load(scheme: string, month: string, instrument: number): Promise<PopupData> {
  const k = `${scheme}|${month}|${instrument}`;
  if (!cache.has(k)) {
    const u = `/api/popup?scheme=${encodeURIComponent(scheme)}&month=${month}&instrument=${instrument}`;
    cache.set(k, fetch(u).then((r) => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); }));
  }
  return cache.get(k)!;
}

export function statusLabel(status: string, negligible: boolean): string {
  if (negligible && status === "ADD") return "NEW (from negligible)";
  return status;
}

function MiniBars({ hist }: { hist: PopupData["history"] }) {
  const qs = hist.map((h) => h.q ?? 0);
  const max = Math.max(...qs, 1);
  return (
    <div className="flex items-end gap-0.5 h-10" aria-label="Shares over the last 12 loaded months">
      {hist.map((h) => (
        <div key={h.month} title={`${monthLabel(h.month)}: ${h.q ?? "—"} shares`}
          className="w-3 bg-accent/70 rounded-sm" style={{ height: `${Math.max(2, ((h.q ?? 0) / max) * 40)}px` }} />
      ))}
    </div>
  );
}

function Body({ d, mode }: { d: PopupData; mode: NumMode }) {
  const status = statusLabel(d.status, d.negligible_base);
  const line = (k: string, v: ReactNode) => (
    <div className="flex justify-between gap-4"><span className="text-muted">{k}</span><span className="num text-right">{v}</span></div>
  );
  return (
    <div className="space-y-2">
      <div>
        <div className="font-semibold">{d.instrument.name}</div>
        <div className="text-xs text-muted">{d.instrument.isin ?? "no ISIN"} · {d.instrument.industry ?? d.instrument.asset_type}</div>
      </div>
      <div className="text-xs rounded bg-accent-soft text-accent inline-block px-1.5 py-0.5">{status}
        {d.estimated && <span className="text-neg"> · estimated</span>}</div>
      <div className="space-y-0.5 text-[13px]">
        {line(`Price ${monthLabel(d.month)}`, d.price === null ? "—" : `₹${d.price.toFixed(2)}${d.price_source && d.price_source !== "file" ? ` (${d.price_source.replace("_", " ")})` : ""}`)}
        {line("Holding value", rupees(d.v, mode))}
        {line("Shares", `${count(d.q, mode)}${d.q_prev !== null ? `  (was ${count(d.q_prev, mode)})` : ""}`)}
        {line("Shares Δ", d.negligible_base ? `${count(d.dq, mode, true)} · from a negligible base`
          : d.dq_pct === null ? count(d.dq, mode, true) : `${count(d.dq, mode, true)} (${pp(d.dq_pct)}%)`)}
        {line("Weight", `${pp(d.w_prev, 3, false)}% → ${pp(d.w, 3, false)}%`)}
        {line("  of which price drift", d.drift_dw === null ? "—" : `${pp(d.drift_dw, 3)} pp`)}
        {line("  of which trading", d.active_dw === null ? "—" : `${pp(d.active_dw, 3)} pp`)}
        {line("Flow ₹ (money traded)", rupees(d.flow, mode, true))}
        {line("Price effect", rupees(d.price_effect, mode, true))}
        {line("Stock / scheme return", `${pp(d.r_i)}% / ${pp(d.r_p)}%`)}
        {line("Rank in scheme", d.rank ?? "—")}
        {line("Held by", d.holders_of ? `${d.holders} of ${d.holders_of} loaded schemes` : "—")}
        {line("Months held", d.months_held)}
      </div>
      {d.history.length > 1 && <MiniBars hist={d.history} />}
      {d.w_disclosed_differs && (
        <div className="text-xs text-neg">The file states {pp(d.w_disclosed, 3, false)}% for this holding, but its value ÷ AUM is{" "}
          {pp(d.w, 3, false)}%. We show value ÷ AUM; the month loaded with this flagged.</div>
      )}
      {d.notes && <div className="text-xs text-neg">{d.notes}</div>}
      <div className="text-xs text-muted border-t border-line pt-1.5 space-y-0.5">
        {d.source && <div>Source: {d.source.pf} file, sheet “{d.source.sheet}”, row {d.source.row} (as on {d.source.as_of}) ·{" "}
          <a className="underline" href={d.source.url} target="_blank" rel="noreferrer">original</a></div>}
        {d.prev_source && <div>Previous: {d.prev_source.pf} sheet “{d.prev_source.sheet}”, row {d.prev_source.row} (as on {d.prev_source.as_of})</div>}
      </div>
    </div>
  );
}

/** Wraps a cell; hover 150 ms opens, click pins, Esc / outside click closes. Keyboard: focus + Enter. */
export function HoldingPopup({ scheme, month, instrument, mode, children }: {
  scheme: string; month: string; instrument: number; mode: NumMode; children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const [pinned, setPinned] = useState(false);
  const [data, setData] = useState<PopupData | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const { refs, floatingStyles, context } = useFloating({
    open, onOpenChange: (o, _e, reason) => { if (!o) setPinned(false); if (!pinned || reason === "escape-key" || reason === "outside-press") setOpen(o); },
    placement: "right-start", whileElementsMounted: autoUpdate, middleware: [offset(8), flip(), shift({ padding: 8 })],
  });
  const hover = useHover(context, { delay: { open: 150, close: 100 }, enabled: !pinned, handleClose: safePolygon() });
  const click = useClick(context, { toggle: false });
  const focus = useFocus(context, { enabled: !pinned });
  const { getReferenceProps, getFloatingProps } = useInteractions([hover, click, focus, useDismiss(context), useRole(context, { role: "dialog" })]);
  useEffect(() => {
    if (!open || data) return;
    load(scheme, month, instrument).then(setData).catch((e) => setErr(String(e?.message ?? e)));
  }, [open, data, scheme, month, instrument]);
  return (
    <>
      <span ref={refs.setReference} tabIndex={0} className="cursor-help outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
        {...getReferenceProps({
          onClick: () => { setPinned(true); setOpen(true); },
          onKeyDown: (e) => { if (e.key === "Enter") { setPinned((p) => !p); setOpen(true); } },
        })}>
        {children}
      </span>
      {open && (
        <FloatingPortal>
          <div ref={refs.setFloating} style={floatingStyles} {...getFloatingProps()}
            className="z-50 w-80 rounded-md border border-line bg-panel shadow-lg p-3 text-fg">
            {pinned && <div className="text-[10px] uppercase tracking-wide text-muted mb-1">pinned · Esc to close</div>}
            {err ? <div className="text-neg text-sm">Could not load: {err}</div> : data ? <Body d={data} mode={mode} /> : <div className="text-muted text-sm">Loading…</div>}
          </div>
        </FloatingPortal>
      )}
    </>
  );
}
