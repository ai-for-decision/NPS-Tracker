"use client";

import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { count, monthLabel, pp, rupees, useNumMode } from "@/lib/money";
import { Card, Caret, Empty, HowTo, InfoTip, PageHeader, Segmented, Stat, StatusBadge } from "@/components/ui";

interface Hit { instrument_id: number; name: string; isin: string; industry: string | null; category: string; holders: number; value: number; last_month: string }
interface Cell { q: number | null; q_prev: number | null; v: number; w: number; status: string; negligible_base: boolean; dq: number | null; dq_pct: number | null; flow: number | null; aum: number }
interface Holder { scheme: string; pf: string; family: string; cells: Record<string, Cell>; in_every_month: boolean }
interface Tot { shares: number; value: number; holders: number; buyers?: number; sellers?: number; net_flow?: number; schemes_loaded?: number; price?: number | null; schemes?: number }
interface Company {
  instrument: { id: number; name: string; isin: string; industry: string | null; category: string; cap_class: string | null; cap_list_period: string | null;
    sector?: string; sector_basis?: "index" | "industry" | null; sector_index?: string | null; sector_index_as_of?: string | null; sebi_industry?: string | null };
  months: string[]; latest: string | null; totals: Record<string, Tot>; like_for_like: Record<string, Tot>; common_schemes: string[]; schemes: Holder[];
}

function Search({ universe, onPick }: { universe: string; onPick: (id: number) => void }) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<Hit[]>([]);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const id = setTimeout(() => {
      fetch(`/api/company/search?q=${encodeURIComponent(q)}&universe=${universe}&limit=12`).then((r) => r.json()).then((h) => { setHits(h); setActive(0); });
    }, 150);
    return () => clearTimeout(id);
  }, [q, universe]);
  useEffect(() => {
    const close = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);
  const pick = (h: Hit) => { onPick(h.instrument_id); setQ(""); setOpen(false); };
  return (
    <div ref={box} className="relative w-full max-w-xl">
      <input value={q} onChange={(e) => { setQ(e.target.value); setOpen(true); }} onFocus={() => setOpen(true)}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(hits.length - 1, a + 1)); }
          if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(0, a - 1)); }
          if (e.key === "Enter" && hits[active]) pick(hits[active]);
          if (e.key === "Escape") setOpen(false);
        }}
        placeholder="Search a company, ISIN or industry (e.g. HDFC Bank)" aria-label="Search company" className="input w-full h-10 text-[14px]"
        role="combobox" aria-expanded={open} aria-controls="company-hits" />
      {open && hits.length > 0 && (
        <ul id="company-hits" role="listbox" className="pop absolute z-40 mt-1 w-full max-h-80 overflow-auto p-1">
          {hits.map((h, i) => (
            <li key={h.instrument_id} role="option" aria-selected={i === active} onMouseEnter={() => setActive(i)} onMouseDown={() => pick(h)}
              className={`flex items-center gap-3 px-2 py-1.5 rounded cursor-pointer ${i === active ? "bg-accent-soft" : ""}`}>
              <span className="flex-1 min-w-0"><span className="block truncate font-medium">{h.name}</span>
                <span className="block text-[11px] text-muted truncate">{h.isin} · {h.industry ?? h.category}</span></span>
              <span className="text-[12px] text-muted whitespace-nowrap">{h.holders} fund{h.holders === 1 ? "" : "s"}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function CompanyInner() {
  const [mode] = useNumMode();
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const id = params.get("id");
  const universe = (params.get("u") as "nps" | "mf") || "nps";
  const nMonths = Number(params.get("m") ?? 4);
  const [data, setData] = useState<Company | null>(null);
  const [top, setTop] = useState<Hit[]>([]);
  const [err, setErr] = useState<string | null>(null);

  const setParam = useCallback((u: Record<string, string | null>) => {
    const p = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(u)) { if (v === null || v === "") p.delete(k); else p.set(k, v); }
    router.replace(p.toString() ? `${pathname}?${p}` : pathname, { scroll: false });
  }, [params, pathname, router]);

  useEffect(() => {
    if (!id) { setData(null); fetch(`/api/company/search?universe=${universe}&limit=25`).then((r) => r.json()).then(setTop); return; }
    setData(null); setErr(null);
    fetch(`/api/company/${id}?months=${nMonths}&universe=${universe}`).then(async (r) => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); })
      .then(setData).catch((e) => setErr(String(e?.message ?? e)));
  }, [id, universe, nMonths]);

  const ms = data?.months ?? [];
  const latest = data?.latest ?? "";
  const prevM = ms.length > 1 ? ms[ms.length - 2] : null;
  const tl = latest ? data?.totals[latest] : undefined;
  const lk = data?.like_for_like ?? {};
  const lkChange = prevM && lk[latest] && lk[prevM]?.shares ? ((lk[latest].shares - lk[prevM].shares) / lk[prevM].shares) * 100 : null;
  const holders = useMemo(() => data?.schemes ?? [], [data]);

  return (
    <div>
      <PageHeader title="Company holders" subtitle="Which funds own a company, how much, and how that changed month by month">
        <Segmented label="Universe" value={universe} onChange={(v) => setParam({ u: v === "nps" ? null : v, id: null })}
          options={[{ value: "nps", label: "NPS E Tier I" }, { value: "mf", label: "Small-cap MFs (demo)" }]} />
        <label className="text-[13px] text-muted flex items-center gap-1.5">Months
          <select aria-label="Months shown" value={nMonths} onChange={(e) => setParam({ m: e.target.value === "4" ? null : e.target.value })} className="input">
            {[3, 4, 6, 12].map((n) => <option key={n}>{n}</option>)}
          </select></label>
      </PageHeader>

      <div className="card p-3 mb-3"><Search universe={universe} onPick={(i) => setParam({ id: String(i) })} /></div>

      <HowTo items={[{ k: "caret" }, { k: "likeForLike" }, { k: "flow" }, { k: "status" }, { k: "weight" },
        { title: "Funds not in every month", body: "A fund marked ◦ is missing a month in this window (its file was not published or not loaded), so it is left out of the like-for-like total." }]} />

      {err && <div className="card p-4 text-neg">Could not load: {err}</div>}

      {!id && (
        <Card title="Most widely held companies" pad={false} actions={<span className="text-[12px] text-muted">by value held in the latest month · click to open</span>}>
          <table className="dt">
            <thead><tr><th className="l">Company</th><th className="l">Industry</th><th>Funds holding</th><th>Value held</th></tr></thead>
            <tbody>
              {top.map((h) => (
                <tr key={h.instrument_id} className="cursor-pointer" onClick={() => setParam({ id: String(h.instrument_id) })} data-testid="top-company">
                  <td className="l font-medium">{h.name}</td><td className="l text-muted">{h.industry ?? h.category}</td>
                  <td className="num">{h.holders}</td><td className="num">{rupees(h.value, mode)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {top.length === 0 && <Empty>Loading…</Empty>}
        </Card>
      )}

      {id && !data && !err && <div className="card"><Empty>Loading…</Empty></div>}
      {data && (
        <div className="space-y-4">
          <div className="card px-4 py-3">
            <div className="text-[18px] font-semibold" data-testid="company-name">{data.instrument.name}</div>
            <div className="text-[13px] text-muted">{data.instrument.isin} · {data.instrument.industry ?? data.instrument.category}
              {data.instrument.cap_class && <> · {data.instrument.cap_class} (AMFI, six months to {data.instrument.cap_list_period})</>}</div>
            {data.instrument.sector && (
              <div className="text-[13px] mt-1 flex items-center gap-1.5" data-testid="company-sector">
                <span className="font-medium">{data.instrument.sector}</span>
                <span className="text-muted">{data.instrument.sector_basis === "index"
                  ? `· constituent of ${data.instrument.sector_index} (ETF holdings, ${data.instrument.sector_index_as_of})`
                  : data.instrument.sector_basis === "industry" ? `· from SEBI industry "${data.instrument.sebi_industry}"` : "· no disclosure yet"}</span>
                <InfoTip k="sector" />
              </div>)}
          </div>
          <div className="flex flex-wrap gap-3">
            <Stat label="Funds holding" value={tl?.holders ?? 0} sub={`of ${tl?.schemes_loaded ?? 0} loaded for ${latest ? monthLabel(latest) : "—"}`} />
            <Stat label="Value held (all loaded funds)" value={rupees(tl?.value, mode)} sub={tl?.price ? `price ₹${tl.price.toLocaleString("en-IN")}` : undefined} />
            <Stat label="Shares, like-for-like" value={lkChange === null ? "—" : `${pp(lkChange, 2)}%`} tone={lkChange === null ? undefined : lkChange >= 0 ? "pos" : "neg"}
              sub={prevM ? `vs ${monthLabel(prevM)} · ${data.common_schemes.length} funds` : "one month only"} info="likeForLike" />
            <Stat label={`Money traded in ${latest ? monthLabel(latest) : ""}`} value={<span className={(tl?.net_flow ?? 0) >= 0 ? "text-pos" : "text-neg"}>{rupees(tl?.net_flow, mode, true)}</span>}
              sub={`${tl?.buyers ?? 0} bought · ${tl?.sellers ?? 0} sold`} info="flow" />
          </div>

          <Card title="Shares held by all funds" info="caret" pad={false}>
            <div className="overflow-x-auto">
              <table className="dt" data-testid="totals-table">
                <thead><tr><th className="l">Basis</th>{ms.map((m) => <th key={m}>{monthLabel(m)}</th>)}</tr></thead>
                <tbody>
                  <tr data-testid="lfl-row">
                    <td className="l"><span className="inline-flex items-center gap-1">Like-for-like ({data.common_schemes.length} funds) <InfoTip k="likeForLike" /></span></td>
                    {ms.map((m, i) => <td key={m} className="num" data-testid="month-cell" data-q={lk[m]?.shares ?? ""}>{count(lk[m]?.shares, mode)}{i > 0 && <Caret cur={lk[m]?.shares} prev={lk[ms[i - 1]]?.shares} />}</td>)}
                  </tr>
                  <tr>
                    <td className="l text-muted">All funds loaded that month</td>
                    {ms.map((m) => <td key={m} className="num text-muted">{count(data.totals[m]?.shares, mode)}<span className="text-[11px]"> · {data.totals[m]?.holders}/{data.totals[m]?.schemes_loaded} funds</span></td>)}
                  </tr>
                </tbody>
              </table>
            </div>
          </Card>

          <Card title="Funds holding it" pad={false} actions={<span className="text-[12px] text-muted">{holders.length} funds · sorted by value held</span>}>
            <div className="overflow-x-auto">
              <table className="dt" data-testid="holders-table">
                <thead>
                  <tr>
                    <th className="l">Fund</th><th>Fund AUM</th><th>% of fund</th><th>Value</th>
                    {ms.map((m) => <th key={m}>{monthLabel(m)}<div className="text-subtle font-normal text-[11px]">shares</div></th>)}
                    <th><span className="inline-flex items-center gap-1">Flow ₹ <InfoTip k="flow" /></span></th>
                    <th className="l"><span className="inline-flex items-center gap-1">Status <InfoTip k="status" /></span></th>
                  </tr>
                </thead>
                <tbody>
                  {holders.map((h) => {
                    const c = h.cells[latest];
                    return (
                      <tr key={h.scheme} data-testid="holder-row">
                        <td className="l whitespace-nowrap">
                          <Link className="font-medium hover:text-accent" href={`/tracker?scheme=${encodeURIComponent(h.scheme)}`}>{h.pf}</Link>
                          {!h.in_every_month && <span className="text-subtle" title="not loaded in every month shown"> ◦</span>}
                          <div className="text-[11px] text-muted">{h.family}</div>
                        </td>
                        <td className="num">{c ? rupees(c.aum, mode) : "—"}</td>
                        <td className="num">{c && c.v ? `${pp(c.w, 2, false)}%` : "—"}</td>
                        <td className="num">{c && c.v ? rupees(c.v, mode) : "—"}</td>
                        {ms.map((m, i) => {
                          const x = h.cells[m];
                          const prev = i > 0 ? h.cells[ms[i - 1]] : undefined;
                          if (!x) return <td key={m} className="num text-subtle" title="fund not loaded or not holding this month" data-testid="month-cell" data-q="">—</td>;
                          return (
                            <td key={m} className="num" data-testid="month-cell" data-q={x.q ?? 0}>
                              {x.v ? count(x.q, mode) : <span className="text-neg">0</span>}
                              {i > 0 && prev ? <Caret cur={x.q ?? 0} prev={prev.q ?? 0} /> : null}
                            </td>
                          );
                        })}
                        <td className={`num ${(c?.flow ?? 0) > 0 ? "text-pos" : (c?.flow ?? 0) < 0 ? "text-neg" : ""}`}>{rupees(c?.flow, mode, true)}</td>
                        <td className="l">{c ? <StatusBadge status={c.status} negligible={c.negligible_base} /> : "—"}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              {holders.length === 0 && <Empty>No loaded fund holds this company in these months.</Empty>}
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}

export default function CompanyPage() {
  return <Suspense fallback={<div className="text-muted">Loading…</div>}><CompanyInner /></Suspense>;
}
