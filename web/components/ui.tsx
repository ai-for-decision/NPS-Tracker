"use client";

import { ReactNode, useMemo, useState } from "react";
import {
  FloatingPortal, autoUpdate, flip, offset, shift, useClick, useDismiss, useFloating, useFocus, useHover,
  useInteractions, useRole, safePolygon,
} from "@floating-ui/react";
import { G, GlossaryKey } from "@/lib/glossary";

/* ---------- Info tip: ⓘ that explains a term (hover, focus or click) ---------- */
export function InfoTip({ k, title, children, className = "" }: { k?: GlossaryKey; title?: string; children?: ReactNode; className?: string }) {
  const [open, setOpen] = useState(false);
  const { refs, floatingStyles, context } = useFloating({
    open, onOpenChange: setOpen, placement: "bottom-start", whileElementsMounted: autoUpdate,
    middleware: [offset(6), flip(), shift({ padding: 8 })],
  });
  const { getReferenceProps, getFloatingProps } = useInteractions([
    useHover(context, { delay: { open: 120 }, handleClose: safePolygon() }), useFocus(context), useClick(context),
    useDismiss(context), useRole(context, { role: "tooltip" }),
  ]);
  const t = k ? G[k].title : title;
  const body = k ? G[k].body : children;
  return (
    <>
      <button ref={refs.setReference} type="button" aria-label={`About ${t}`} {...getReferenceProps()}
        className={`inline-flex items-center justify-center w-4 h-4 rounded-full border border-line-strong text-[10px] leading-none text-muted hover:text-fg hover:border-fg align-middle ${className}`}>
        i
      </button>
      {open && (
        <FloatingPortal>
          <div ref={refs.setFloating} style={floatingStyles} {...getFloatingProps()} className="pop z-50 max-w-xs p-3 text-[13px] leading-snug normal-case font-normal text-left">
            {t && <div className="font-semibold mb-1 text-fg">{t}</div>}
            <div className="text-muted">{body}</div>
          </div>
        </FloatingPortal>
      )}
    </>
  );
}

/* ---------- Popover menu anchored to a button ---------- */
export function Menu({ button, children, align = "start", width = "w-72", label }: {
  button: (open: boolean) => ReactNode; children: ReactNode; align?: "start" | "end"; width?: string; label: string;
}) {
  const [open, setOpen] = useState(false);
  const { refs, floatingStyles, context } = useFloating({
    open, onOpenChange: setOpen, placement: align === "end" ? "bottom-end" : "bottom-start",
    whileElementsMounted: autoUpdate, middleware: [offset(6), flip(), shift({ padding: 8 })],
  });
  const { getReferenceProps, getFloatingProps } = useInteractions([useClick(context), useDismiss(context), useRole(context, { role: "dialog" })]);
  return (
    <>
      <span ref={refs.setReference} {...getReferenceProps()} aria-label={label}>{button(open)}</span>
      {open && (
        <FloatingPortal>
          <div ref={refs.setFloating} style={floatingStyles} {...getFloatingProps()} className={`pop z-50 ${width} p-2`}>
            {children}
          </div>
        </FloatingPortal>
      )}
    </>
  );
}

/* ---------- Multi-select dropdown with search, counts, all / none ---------- */
export interface Opt { value: string; label: string; count?: number; hint?: string }
export function MultiSelect({ label, options, selected, onChange, searchable, allLabel = "All" }: {
  label: string; options: Opt[]; selected: Set<string>; onChange: (s: Set<string>) => void; searchable?: boolean; allLabel?: string;
}) {
  const [q, setQ] = useState("");
  const shown = useMemo(() => options.filter((o) => !q || o.label.toLowerCase().includes(q.toLowerCase())), [options, q]);
  const summary = selected.size === 0 ? allLabel : selected.size === 1 ? (options.find((o) => selected.has(o.value))?.label ?? "1 selected") : `${selected.size} selected`;
  const toggle = (v: string) => { const s = new Set(selected); if (s.has(v)) s.delete(v); else s.add(v); onChange(s); };
  return (
    <Menu label={label} button={(open) => (
      <button type="button" className={`btn ${selected.size ? "is-on" : ""}`} aria-expanded={open}>
        <span className="text-muted">{label}:</span> <span className="max-w-[10rem] truncate">{summary}</span>
        <span className="text-subtle">▾</span>
      </button>
    )}>
      {(searchable ?? options.length > 8) && (
        <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder={`Search ${label.toLowerCase()}…`} className="input w-full mb-2" />
      )}
      <div className="flex justify-between text-xs px-1 pb-1.5 border-b border-line mb-1">
        <button type="button" className="text-accent" onClick={() => onChange(new Set(shown.map((o) => o.value)))}>Select shown</button>
        <button type="button" className="text-muted hover:text-fg" onClick={() => onChange(new Set())}>Clear ({allLabel.toLowerCase()})</button>
      </div>
      <div className="max-h-72 overflow-auto">
        {shown.map((o) => (
          <label key={o.value} className={`flex items-center gap-2 px-1.5 py-1 rounded hover:bg-panel cursor-pointer ${o.count === 0 && !selected.has(o.value) ? "opacity-45" : ""}`}>
            <input type="checkbox" checked={selected.has(o.value)} onChange={() => toggle(o.value)} className="accent-[var(--accent)]" />
            <span className="flex-1 min-w-0">
              <span className="block truncate">{o.label}</span>
              {o.hint && <span className="block text-[11px] text-muted truncate">{o.hint}</span>}
            </span>
            {o.count !== undefined && <span className="text-xs text-muted num">{o.count}</span>}
          </label>
        ))}
        {shown.length === 0 && <div className="text-muted text-sm px-1 py-2">No match</div>}
      </div>
    </Menu>
  );
}

/* ---------- Segmented control ---------- */
export function Segmented<T extends string>({ value, onChange, options, label }: {
  value: T; onChange: (v: T) => void; options: { value: T; label: string }[]; label: string;
}) {
  return (
    <div role="group" aria-label={label} className="inline-flex h-8 rounded-[7px] border border-line bg-panel p-0.5">
      {options.map((o) => (
        <button key={o.value} type="button" onClick={() => onChange(o.value)} aria-pressed={value === o.value}
          className={`px-2.5 rounded-[5px] text-[13px] ${value === o.value ? "bg-surface text-fg shadow-sm" : "text-muted hover:text-fg"}`}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

/* ---------- Layout pieces ---------- */
export function PageHeader({ title, subtitle, children }: { title: string; subtitle?: ReactNode; children?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end gap-x-6 gap-y-3 mb-4">
      <div className="min-w-0">
        <h1 className="text-[20px] font-semibold tracking-tight">{title}</h1>
        {subtitle && <div className="text-[13px] text-muted mt-0.5">{subtitle}</div>}
      </div>
      {children && <div className="ml-auto flex flex-wrap items-center gap-2">{children}</div>}
    </div>
  );
}

export function Card({ title, info, actions, children, className = "", pad = true }: {
  title?: ReactNode; info?: GlossaryKey; actions?: ReactNode; children: ReactNode; className?: string; pad?: boolean;
}) {
  return (
    <section className={`card ${className}`}>
      {(title || actions) && (
        <div className="flex items-center gap-2 px-4 py-3 border-b border-line">
          {title && <h2 className="font-semibold text-[14px]">{title}</h2>}
          {info && <InfoTip k={info} />}
          {actions && <div className="ml-auto flex items-center gap-2">{actions}</div>}
        </div>
      )}
      <div className={pad ? "p-4" : ""}>{children}</div>
    </section>
  );
}

export function Stat({ label, value, sub, tone, info }: { label: string; value: ReactNode; sub?: ReactNode; tone?: "pos" | "neg"; info?: GlossaryKey }) {
  return (
    <div className="card px-4 py-3 min-w-[9.5rem]">
      <div className="text-[12px] text-muted flex items-center gap-1.5">{label}{info && <InfoTip k={info} />}</div>
      <div className={`text-[18px] font-semibold num mt-0.5 ${tone === "pos" ? "text-pos" : tone === "neg" ? "text-neg" : ""}`}>{value}</div>
      {sub && <div className="text-[12px] text-muted num">{sub}</div>}
    </div>
  );
}

export function Pill({ children, onRemove }: { children: ReactNode; onRemove?: () => void }) {
  return (
    <span className="inline-flex items-center gap-1 h-6 pl-2 pr-1 rounded-full bg-accent-soft text-accent text-[12px]">
      {children}
      {onRemove && <button type="button" onClick={onRemove} aria-label="Remove filter" className="w-4 h-4 rounded-full hover:bg-accent hover:text-accent-fg">×</button>}
    </span>
  );
}

const STATUS_TONE: Record<string, string> = {
  NEW: "bg-pos-soft text-pos", REENTRY: "bg-pos-soft text-pos", ADD: "bg-pos-soft text-pos",
  TRIM: "bg-neg-soft text-neg", EXIT: "bg-neg-soft text-neg", HOLD: "bg-panel text-muted", NA: "bg-panel text-subtle",
};
export function StatusBadge({ status, negligible, estimated }: { status: string; negligible?: boolean; estimated?: boolean }) {
  const label = negligible && status === "ADD" ? "NEW*" : status;
  return (
    <span title={negligible && status === "ADD" ? "NEW (from a negligible base)" : estimated ? "valued at last month's price" : status === "NA" ? "no comparison: no share count, or previous month not loaded" : undefined}
      className={`inline-flex items-center h-5 px-1.5 rounded text-[11px] font-semibold tracking-wide ${STATUS_TONE[status] ?? "bg-panel text-muted"}`}>
      {label}{estimated ? " ~" : ""}
    </span>
  );
}

export function HowTo({ items, title = "How to read this page" }: { items: { k?: GlossaryKey; title?: string; body?: string }[]; title?: string }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="card mb-4">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open}
        className="w-full flex items-center gap-2 px-4 py-2.5 text-left text-[13px]">
        <span className="w-4 h-4 rounded-full border border-line-strong text-[10px] inline-flex items-center justify-center text-muted">?</span>
        <span className="font-medium">{title}</span>
        <span className="ml-auto text-muted">{open ? "Hide" : "Show"}</span>
      </button>
      {open && (
        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-x-6 gap-y-3 px-4 pb-4 text-[13px]">
          {items.map((it, i) => {
            const t = it.k ? G[it.k].title : it.title;
            const b = it.k ? G[it.k].body : it.body;
            return <div key={i}><div className="font-medium">{t}</div><div className="text-muted leading-snug">{b}</div></div>;
          })}
        </div>
      )}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="p-8 text-center text-muted text-[13px]">{children}</div>;
}

export function ErrorBox({ error, onRetry }: { error: string; onRetry?: () => void }) {
  return (
    <div className="card p-4 text-[13px] border-neg">
      <span className="text-neg font-medium">Could not load data:</span> {error}.{" "}
      Is <code>nps serve</code> running? {onRetry && <button className="text-accent underline" onClick={onRetry}>Retry</button>}
    </div>
  );
}

/* ---------- Hover card: opens on hover (120 ms) or focus, click pins it, Esc closes ---------- */
export function HoverCard({ trigger, children, width = "w-72", label, placement = "bottom-start" }: {
  trigger: ReactNode; children: ReactNode; width?: string; label: string;
  placement?: "bottom-start" | "bottom-end" | "right-start" | "left-start" | "top-start";
}) {
  const [open, setOpen] = useState(false);
  const [pinned, setPinned] = useState(false);
  const { refs, floatingStyles, context } = useFloating({
    open, onOpenChange: (o) => { setOpen(o); if (!o) setPinned(false); }, placement, whileElementsMounted: autoUpdate,
    middleware: [offset(6), flip(), shift({ padding: 8 })],
  });
  const { getReferenceProps, getFloatingProps } = useInteractions([
    useHover(context, { delay: { open: 120, close: 80 }, enabled: !pinned, handleClose: safePolygon() }),
    useFocus(context, { enabled: !pinned }), useDismiss(context), useRole(context, { role: "dialog" }),
  ]);
  return (
    <>
      <span ref={refs.setReference} tabIndex={0} aria-label={label} className="inline-block cursor-help outline-none focus-visible:ring-2 focus-visible:ring-accent rounded"
        {...getReferenceProps({ onClick: (e) => { e.stopPropagation(); setPinned(true); setOpen(true); } })}>
        {trigger}
      </span>
      {open && (
        <FloatingPortal>
          <div ref={refs.setFloating} style={floatingStyles} {...getFloatingProps()} data-testid="hovercard"
            className={`pop z-50 ${width} p-3 text-[13px] text-left font-normal normal-case`}>
            {children}
          </div>
        </FloatingPortal>
      )}
    </>
  );
}

/* ---------- Labelled horizontal bars: every slice readable, however small ---------- */
export function BarList({ items, unit = "%", valueLabel }: {
  items: { label: string; value: number; color?: string; sub?: string }[]; unit?: string; valueLabel?: (v: number) => string;
}) {
  const max = Math.max(...items.map((i) => Math.abs(i.value)), 0.0001);
  return (
    <div className="space-y-1.5">
      {items.map((i) => (
        <div key={i.label} className="grid grid-cols-[1fr_auto] gap-x-3 items-center">
          <div className="min-w-0">
            <div className="flex items-center gap-1.5 text-[12px]">
              {i.color && <span className="w-2.5 h-2.5 rounded-sm shrink-0" style={{ background: i.color }} />}
              <span className="truncate">{i.label}</span>
              {i.sub && <span className="text-muted truncate">{i.sub}</span>}
            </div>
            <div className="h-1.5 mt-0.5 rounded-full bg-panel overflow-hidden">
              <div className="h-full rounded-full" style={{ width: `${Math.max(1.5, (Math.abs(i.value) / max) * 100)}%`, background: i.color ?? "var(--accent)" }} />
            </div>
          </div>
          <span className="num text-[12px] font-medium">{valueLabel ? valueLabel(i.value) : `${i.value.toFixed(2)}${unit}`}</span>
        </div>
      ))}
    </div>
  );
}

/* ---------- ▲ / ▼ caret: change vs the previous month (shares unless stated) ---------- */
export function Caret({ cur, prev, title }: { cur: number | null | undefined; prev: number | null | undefined; title?: string }) {
  if (cur === null || cur === undefined || prev === null || prev === undefined || cur === prev) return null;
  const up = cur > prev;
  const pct = prev ? ((cur - prev) / prev) * 100 : null;
  const tip = title ?? `${up ? "Up" : "Down"} vs previous month${pct !== null && Number.isFinite(pct) ? ` (${pct > 0 ? "+" : ""}${pct.toFixed(1)}%)` : ""}`;
  return <span className={`ml-1 text-[10px] ${up ? "text-pos" : "text-neg"}`} title={tip} aria-label={tip} data-testid={up ? "caret-up" : "caret-down"}>{up ? "▲" : "▼"}</span>;
}
