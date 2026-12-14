"use client";

import { FundPicker } from "@/components/FundPicker";
import { StockPicker } from "@/components/StockPicker";
import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useApp } from "@/components/AppShell";
import { SignInLink } from "@/components/SignIn";
import { monthLabel, pp, rupees, useNumMode } from "@/lib/money";
import { MIX_COLOR, MIX_ORDER } from "@/lib/mix";
import { BarList, Card, Caret, Empty, HoverCard, HowTo, InfoTip, PageHeader, Segmented, Stat } from "@/components/ui";

interface SchemeOpt { scheme_key: string; pf: string; family: string; months: { month: string }[] }
/** One line of the portfolio: a fund (NPS / mutual fund), a share held directly, or a class without data yet. */
interface Item { asset: string; key: string; amount: string; name?: string }
interface Saved { id: number; name: string; items: Item[] }
interface AssetClass { key: string; label: string; how: "fund" | "direct" | "planned"; key_hint: string; note: string; available: boolean }
interface LeftOut { asset: string; key: string; label: string; amount: number; reason: string }
interface LHolding {
  instrument_id: number; name: string; isin: string | null; industry: string | null; category: string; rupees: number; pct: number;
  sector: string; sector_basis: "index" | "industry" | null; sector_index?: string | null;
  by_scheme: { scheme: string; pf: string; rupees: number }[]; history: { month: string; rupees: number; pct: number }[];
}
interface LT {
  months: string[]; latest?: string; total?: number; note?: string; loaded_months?: Record<string, string[]>;
  entered_total?: number; covered_pct?: number | null; not_included?: LeftOut[];
  schemes?: { scheme: string; pf: string; family: string; amount: number; share: number }[];
  holdings?: LHolding[]; mix?: Record<string, number>; sector_mix?: Record<string, number>; cap_list_period?: string | null;
  concentration?: { top10: number; hhi: number; companies: number };
  overlaps?: { a: string; b: string; a_pf: string; b_pf: string; overlap_w: number; common: number }[];
}

const OVERLAP_WARN = 50;
const EXAMPLE: Item[] = [
  { asset: "nps", key: "PFM003:SCHEME E - TIER I", amount: "600000" },
  { asset: "nps", key: "PFM007:SCHEME E - TIER I", amount: "300000" },
  { asset: "nps", key: "PFM013:SCHEME E - TIER I", amount: "100000" },
];
const BLANK: Item = { asset: "fund", key: "", amount: "" };
const DRAFT = "pf-draft";  // unsaved lines survive the trip to Google's sign-in page
const kindOf = (asset: string) => (asset === "nps" || asset === "mf" || asset === "fund" ? "fund" : asset);

export default function PortfolioPage() {
  const [mode] = useNumMode();
  const [opts, setOpts] = useState<SchemeOpt[]>([]);
  const { me } = useApp();
  const [classes, setClasses] = useState<AssetClass[]>([]);
  const [items, setItems] = useState<Item[]>([{ ...BLANK }]);
  const [months, setMonths] = useState("6");
  const [saved, setSaved] = useState<Saved[]>([]);
  const [name, setName] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [res, setRes] = useState<LT | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [view, setView] = useState<"sec" | "all">("sec");
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<string>("rupees");
  const [showAll, setShowAll] = useState(false);

  const loadSaved = () => fetch("/api/portfolios").then((r) => r.json()).then(setSaved);
  useEffect(() => {
    fetch("/api/holdings/schemes").then((r) => r.json()).then(setOpts);
    fetch("/api/assets").then((r) => r.json()).then(setClasses);
    loadSaved();
    try {
      const d = sessionStorage.getItem(DRAFT);
      if (d) { const x = JSON.parse(d); setItems(x.items); setName(x.name ?? ""); sessionStorage.removeItem(DRAFT); }
    } catch {}
  }, []);

  const canSave = !me || me.mode === "local" || me.signed_in;
  const label = (k: string) => { const o = opts.find((x) => x.scheme_key === k); return o ? `${o.pf} · ${o.family}` : k; };
  const assetOf = (it: Item) => (kindOf(it.asset) === "fund" ? (it.key.startsWith("MF") ? "mf" : "nps") : it.asset);
  const valid = items.filter((i) => i.key && Number(i.amount) > 0).map((i) => ({ asset: assetOf(i), key: i.key, amount: i.amount }));
  const total = valid.reduce((a, i) => a + Number(i.amount), 0);
  const key = JSON.stringify([valid, months]);

  useEffect(() => {
    if (!valid.length) { setRes(null); setErr(null); return; }
    const id = setTimeout(() => {
      setBusy(true); setErr(null);
      fetch("/api/lookthrough", { method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ items: valid, months: Number(months) }) })
        .then(async (r) => { if (!r.ok) throw new Error((await r.json()).detail ?? `HTTP ${r.status}`); return r.json(); })
        .then(setRes).catch((e) => setErr(String(e?.message ?? e))).finally(() => setBusy(false));
    }, 250);
    return () => clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const setItem = (i: number, p: Partial<Item>) => setItems((xs) => xs.map((x, j) => (j === i ? { ...x, ...p } : x)));
  const save = async () => {
    setMsg(null);
    const r = await fetch("/api/portfolios", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ name, items: valid }) });
    if (!r.ok) { setMsg((await r.json()).detail ?? "could not save"); return; }
    setMsg(`Saved “${name.trim()}”`); loadSaved();
  };
  const open = (s: Saved) => { setItems(s.items.map((i) => ({ ...i, amount: String(Number(i.amount)) }))); setName(s.name); setMsg(null); };
  const remove = async (s: Saved) => { await fetch(`/api/portfolios/${s.id}`, { method: "DELETE" }); if (name === s.name) setName(""); loadSaved(); };
  const keepDraft = () => { try { sessionStorage.setItem(DRAFT, JSON.stringify({ items, name })); } catch {} };
  const cls = (k: string) => classes.find((c) => c.key === k);
  const kinds = [{ key: "fund", label: "Fund" }, ...classes.filter((c) => c.how !== "fund").map((c) => ({ key: c.key, label: c.label.replace(" you hold directly", "") }))];

  const ms = res?.months ?? [];
  const rows = useMemo(() => {
    let h = res?.holdings ?? [];
    if (view === "sec") h = h.filter((x) => x.isin && !x.category.startsWith("Cash"));
    if (q) { const t = q.toLowerCase(); h = h.filter((x) => `${x.name} ${x.isin ?? ""} ${x.industry ?? ""}`.toLowerCase().includes(t)); }
    const s = [...h];
    if (sort === "name") s.sort((a, b) => a.name.localeCompare(b.name));
    else if (sort.startsWith("m:")) { const m = sort.slice(2); const v = (x: LHolding) => x.history.find((y) => y.month === m)?.pct ?? 0; s.sort((a, b) => v(b) - v(a)); }
    else if (sort === "change") { const d = (x: LHolding) => (x.history.at(-1)?.pct ?? 0) - (x.history.at(-2)?.pct ?? 0); s.sort((a, b) => d(b) - d(a)); }
    else if (sort === "funds") s.sort((a, b) => b.by_scheme.length - a.by_scheme.length || b.rupees - a.rupees);
    return s;
  }, [res, view, q, sort]);
  const shown = showAll ? rows : rows.slice(0, 50);
  const mixItems = res?.mix ? [...MIX_ORDER, ...Object.keys(res.mix).filter((k) => !MIX_ORDER.includes(k))]
    .filter((k) => (res.mix![k] ?? 0) !== 0).map((k) => ({ label: k, value: res.mix![k], color: MIX_COLOR[k], sub: rupees(((res.total ?? 0) * res.mix![k]) / 100, mode) })) : [];
  const gaps: string[] = [];
  const idx = (iso: string) => Number(iso.slice(0, 4)) * 12 + Number(iso.slice(5, 7)) - 1;
  for (let i = 1; i < ms.length; i++)
    for (let k = idx(ms[i - 1]) + 1; k < idx(ms[i]); k++) gaps.push(`${Math.floor(k / 12)}-${String((k % 12) + 1).padStart(2, "0")}-01`);
  const warn = (res?.overlaps ?? []).filter((o) => o.overlap_w >= OVERLAP_WARN);
  const th = (k: string, children: React.ReactNode, cls = "") => (
    <th className={`${cls} cursor-pointer select-none ${sort === k ? "text-accent" : ""}`} onClick={() => setSort(k)} aria-sort={sort === k ? "descending" : "none"}>{children}{sort === k ? " ↓" : ""}</th>
  );

  return (
    <div>
      <PageHeader title="Portfolio X-ray" subtitle="Enter your funds, shares and other holdings; see what you own underneath, company by company, and how it moved month to month" />

      <HowTo items={[{ k: "lookthrough" }, { k: "caret" }, { k: "overlapWarn" }, { k: "top10" }, { k: "hhi" }, { k: "sameMonth" }]} />

      <div className="grid lg:grid-cols-[minmax(0,1fr)_18rem] gap-4 mb-4 items-start">
        <Card title="Your holdings" actions={<span className="text-[12px] text-muted">Total {rupees(total, mode)}</span>}>
          <div className="space-y-2">
            {items.map((it, i) => {
              const kind = kindOf(it.asset);
              const c = cls(it.asset);
              return (
              <div key={i} className="flex flex-wrap gap-2 items-center" data-testid="pf-row">
                <select aria-label={`Type ${i + 1}`} value={kind} className="input w-28" data-testid={`kind-${i + 1}`}
                  onChange={(e) => setItem(i, { asset: e.target.value, key: "", name: undefined })}>
                  {kinds.map((k) => <option key={k.key} value={k.key}>{k.label}</option>)}
                </select>
                <div className="flex-1 min-w-[14rem]">
                  {kind === "fund" ? (
                    <FundPicker mode="single" label={`Scheme ${i + 1}`} testId={`scheme-${i + 1}`} universe="all" value={it.key}
                      onChange={(k) => setItem(i, { key: k, asset: k.startsWith("MF") ? "mf" : "nps" })} disabledKeys={items.filter((_, j) => j !== i).map((x) => x.key)} placeholder="Choose a scheme…" />
                  ) : c?.how === "direct" ? (
                    <StockPicker label={`Share ${i + 1}`} testId={`stock-${i + 1}`} value={it.key ? { id: it.key, name: it.name ?? `#${it.key}` } : null}
                      onPick={(h) => setItem(i, { key: String(h.instrument_id), name: h.name })} />
                  ) : (
                    <div>
                      <input aria-label={`${c?.label ?? it.asset} ${i + 1}`} value={it.key} maxLength={120} onChange={(e) => setItem(i, { key: e.target.value })}
                        placeholder={c?.key_hint ?? ""} className="input w-full" />
                      <div className="text-[11px] text-muted mt-0.5">Saved with your portfolio, but not in the X-ray yet: {c?.note}</div>
                    </div>
                  )}
                </div>
                <div className="relative">
                  <span className="absolute left-2.5 top-1/2 -translate-y-1/2 text-muted text-[13px]">₹</span>
                  <input aria-label={`Amount ${i + 1}`} inputMode="decimal" value={it.amount} placeholder="Amount"
                    onChange={(e) => setItem(i, { amount: e.target.value.replace(/[^0-9.]/g, "") })} className="input w-40 num" style={{ paddingLeft: 22 }} />
                </div>
                <span className="text-[12px] text-muted w-14 num">{it.amount && total ? `${((Number(it.amount) / total) * 100).toFixed(1)}%` : ""}</span>
                <button className="px-2 py-1 rounded text-muted hover:bg-panel hover:text-fg" aria-label={`Remove row ${i + 1}`} onClick={() => setItems((xs) => (xs.length > 1 ? xs.filter((_, j) => j !== i) : [{ ...BLANK }]))}>✕</button>
              </div>
            ); })}
          </div>
          <div className="flex flex-wrap gap-2 mt-3 items-center">
            <button className="btn" onClick={() => setItems((xs) => [...xs, { ...BLANK }])}>+ Add a line</button>
            {/* Disabled until the scheme list has loaded: the example is filtered to loaded schemes, so a click before
                that would silently empty the form (seen as a flaky e2e failure). Never leave zero input rows. */}
            <button className="btn" disabled={!opts.length} title={opts.length ? undefined : "Loading schemes…"}
              onClick={() => { const ex = EXAMPLE.filter((e) => opts.some((o) => o.scheme_key === e.key)); setItems(ex.length ? ex : [{ ...BLANK }]); setName(""); }}>Try an example</button>
            <label className="ml-auto text-[13px] text-muted flex items-center gap-1.5">Months
              <select aria-label="Months shown" value={months} onChange={(e) => setMonths(e.target.value)} className="input">{["3", "6", "12"].map((n) => <option key={n}>{n}</option>)}</select>
            </label>
          </div>
        </Card>

        <Card title="Saved portfolios">
          {canSave ? (
            <div className="flex gap-2">
              <input aria-label="Portfolio name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Name, e.g. My NPS" className="input flex-1 min-w-0" />
              <button className="btn btn-primary disabled:opacity-50" disabled={!name.trim() || !valid.length} onClick={save}>Save</button>
            </div>
          ) : (
            <div className="text-[13px]">
              <p className="text-muted mb-2">The X-ray works without an account. To keep a portfolio and open it on any device, sign in.</p>
              <SignInLink next="/portfolio" onClick={keepDraft} className="btn btn-primary" data-testid="sign-in-to-save">Sign in with Google to save</SignInLink>
            </div>
          )}
          {msg && <div className="text-[12px] text-muted mt-1.5" role="status">{msg}</div>}
          <ul className="mt-3 space-y-1">
            {saved.map((s) => (
              <li key={s.id} className="flex items-center gap-2 text-[13px]" data-testid="saved-pf">
                <button className="flex-1 text-left hover:text-accent truncate" onClick={() => open(s)}>{s.name}</button>
                <span className="text-muted text-[12px]">{s.items.length} line{s.items.length === 1 ? "" : "s"}</span>
                <button className="px-2 py-1 rounded text-muted hover:bg-panel hover:text-fg" aria-label={`Delete ${s.name}`} onClick={() => remove(s)}>✕</button>
              </li>
            ))}
            {saved.length === 0 && canSave && <li className="text-[12px] text-muted">Nothing saved yet. {me?.mode === "google" ? "Saved portfolios are kept with your account, not in this browser." : "Saved portfolios live in the local database, not the browser."}</li>}
          </ul>
        </Card>
      </div>

      {!valid.length && <div className="card"><Empty>Choose a scheme and enter an amount to see what you own underneath. Or press “Try an example”.</Empty></div>}
      {err && <div className="card p-4 text-neg">Could not compute: {err}</div>}
      {res && (res.not_included?.length ?? 0) > 0 && (
        <div className="card p-4 mb-4" data-testid="not-included">
          <div className="font-medium">{res.months.length ? <>The X-ray covers {rupees(res.total ?? 0, mode)} of the {rupees(res.entered_total ?? 0, mode)} you entered ({pp(res.covered_pct, 1, false)}%).</> : "Nothing here can be looked through yet."}</div>
          <div className="text-[13px] text-muted mt-1">These lines are left out, never estimated:</div>
          <ul className="text-[13px] mt-2 space-y-1">{res.not_included!.map((x) => (
            <li key={`${x.asset}|${x.key}`}><b>{x.asset === "nps" || x.asset === "mf" ? label(x.key) : x.label}</b> · {rupees(x.amount, mode)}: <span className="text-muted">{x.reason}</span></li>))}</ul>
        </div>
      )}

      {res && res.months.length > 0 && (
        <div className={`space-y-4 ${busy ? "opacity-60" : ""}`} data-testid="lt-results">
          <div className="flex flex-wrap gap-3">
            <Stat label="Looked through" value={rupees(res.total, mode)} sub={`${res.schemes?.length} line${res.schemes?.length === 1 ? "" : "s"} · as of ${monthLabel(res.latest!)}`} />
            <Stat label="Companies you own" value={res.concentration?.companies ?? 0} sub="securities with an ISIN" />
            <Stat label="Top 10 companies" value={`${pp(res.concentration?.top10, 1, false)}%`} sub="of your money" info="top10" />
            <Stat label="Concentration (HHI)" value={pp(res.concentration?.hhi, 0, false)} sub="lower is more spread out" info="hhi" />
            <Stat label="Months compared" value={ms.length} sub={<>{monthLabel(ms[0])} – {monthLabel(ms[ms.length - 1])}{gaps.length > 0 && <span title="not every chosen scheme is loaded for these months, so they are left out"> · no {gaps.map(monthLabel).join(", ")}</span>}</>} info="sameMonth" />
          </div>

          <div className="grid lg:grid-cols-2 gap-4 items-start">
            <Card title="By sector" info="sector">
              <div data-testid="sector-mix"><BarList items={Object.entries(res.sector_mix ?? {}).filter(([, v]) => v !== 0)
                .map(([k, v]) => ({ label: k, value: v, sub: rupees(((res.total ?? 0) * v) / 100, mode) }))} /></div>
              <div className="text-[11px] text-muted mt-3">Stocks by Nifty sector; other lines (REITs, ETFs, cash) as their own groups.</div>
            </Card>
            <Card title="What your money is in" info="capMix">
              <BarList items={mixItems} />
              <div className="text-[11px] text-muted mt-3">Market-cap classes from AMFI&apos;s list for the six months to {res.cap_list_period ?? "—"}. Weights from each fund&apos;s {monthLabel(res.latest!)} portfolio.</div>
            </Card>
            <Card title="Overlap between your schemes" info="overlapWarn" pad={false} className="lg:col-span-2">
              {warn.length > 0 && <div className="px-4 py-2 text-[13px] bg-warn-soft border-b border-line" data-testid="overlap-warning">
                ⚠ {warn.length} pair{warn.length === 1 ? "" : "s"} share {OVERLAP_WARN}% or more of their portfolios. Holding both adds little diversification.</div>}
              <table className="dt">
                <thead><tr><th className="l">Pair</th><th>Overlap</th><th>Common holdings</th></tr></thead>
                <tbody>{(res.overlaps ?? []).map((o) => (
                  <tr key={`${o.a}|${o.b}`} data-testid="overlap-row">
                    <td className="l">{o.a_pf} ↔ {o.b_pf}</td>
                    <td className={`num ${o.overlap_w >= OVERLAP_WARN ? "text-warn font-semibold" : ""}`}>{o.overlap_w.toFixed(1)}%</td>
                    <td className="num">{o.common}</td>
                  </tr>))}</tbody>
              </table>
              {(res.overlaps ?? []).length === 0 && <Empty>Add a second scheme to see overlap.</Empty>}
            </Card>
          </div>

          <Card title="Your look-through holdings" info="lookthrough" pad={false} actions={
            <div className="flex flex-wrap items-center gap-2">
              <input aria-label="Filter holdings" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filter…" className="input w-44" />
              <Segmented label="Rows" value={view} onChange={setView} options={[{ value: "sec", label: "Companies" }, { value: "all", label: "Incl. cash" }]} />
            </div>}>
            <div className="overflow-x-auto">
              <table className="dt" data-testid="lt-table">
                <thead>
                  <tr>
                    <th>#</th>{th("name", "Company", "l")}<th className="l"><span className="inline-flex items-center gap-1">Sector <InfoTip k="sector" /></span></th>
                    {th("rupees", <>Your ₹ <InfoTip k="lookthrough" /></>)}
                    <th>% of you</th>{th("funds", "Via")}
                    {ms.map((m) => th(`m:${m}`, <>{monthLabel(m)}<div className="text-subtle font-normal text-[11px]">% of you</div></>))}
                    {ms.length > 1 && th("change", <>Change<div className="text-subtle font-normal text-[11px]">pp, last month</div></>)}
                  </tr>
                </thead>
                <tbody>
                  {shown.map((h, n) => {
                    const last = h.history.at(-1)?.pct ?? 0, prev = h.history.at(-2)?.pct ?? 0;
                    return (
                      <tr key={h.instrument_id} data-testid="lt-row">
                        <td className="num text-muted">{n + 1}</td>
                        <td className="l">{h.isin ? <Link className="font-medium hover:text-accent" href={`/company?id=${h.instrument_id}`}>{h.name}</Link> : <span className="font-medium">{h.name}</span>}
                          <div className="text-[11px] text-muted">{h.industry ?? h.isin ?? ""}</div></td>
                        <td className="l text-muted text-[12px]">{h.category === "Equity" ? <>{h.sector}{h.sector_basis === "index" && <span className="text-accent" title={`constituent of ${h.sector_index}`}> ●</span>}</> : h.category}</td>
                        <td className="num font-medium">{rupees(h.rupees, mode)}</td>
                        <td className="num">{pp(h.pct, 2, false)}%</td>
                        <td className="num">
                          <HoverCard label={`Where ${h.name} comes from`} placement="left-start" trigger={<span className="text-accent underline decoration-dotted">{h.by_scheme.length} fund{h.by_scheme.length === 1 ? "" : "s"}</span>}>
                            <div className="font-medium mb-2">{h.name}: {rupees(h.rupees, mode)} via</div>
                            <BarList items={h.by_scheme.map((b) => ({ label: b.pf, value: b.rupees, sub: label(b.scheme).split(" · ")[1] }))} valueLabel={(v) => rupees(v, mode)} />
                            <div className="text-[11px] text-muted mt-2">Your amount in each scheme × that scheme&apos;s weight in {h.name} ({monthLabel(res.latest!)}).</div>
                          </HoverCard>
                        </td>
                        {ms.map((m, i) => {
                          const c = h.history[i]?.pct ?? 0, p = i > 0 ? h.history[i - 1]?.pct ?? 0 : null;
                          return <td key={m} className="num" data-testid="month-cell" data-q={c.toFixed(4)}>{c ? `${c.toFixed(2)}%` : <span className="text-subtle">0</span>}{p !== null && <Caret cur={Number(c.toFixed(4))} prev={Number(p.toFixed(4))} />}</td>;
                        })}
                        {ms.length > 1 && <td className={`num ${last - prev > 0 ? "text-pos" : last - prev < 0 ? "text-neg" : ""}`}>{pp(last - prev, 2)}</td>}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              {rows.length === 0 && <Empty>No rows match.</Empty>}
            </div>
            {rows.length > 50 && (
              <div className="px-4 py-2 border-t border-line text-[13px]">
                <button className="text-accent" onClick={() => setShowAll((s) => !s)}>{showAll ? "Show top 50" : `Show all ${rows.length}`}</button>
              </div>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}
