"use client";

import { FundPicker } from "@/components/FundPicker";
import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { monthLabel, pp, rupees, useNumMode } from "@/lib/money";
import { Card, Empty, HowTo, InfoTip, MultiSelect, PageHeader, Segmented, Stat, StatusBadge } from "@/components/ui";

interface Move {
  scheme: string; pf: string; family: string; instrument_id: number; name: string; isin: string | null; industry: string | null;
  status: string; negligible_base: boolean; flow: number; price_effect: number | null; v: number | null; w: number | null;
  w_prev: number | null; active_dw: number | null; dq_pct: number | null; estimated: boolean; holders: number; holders_of: number;
}
interface Moves {
  month: string | null; complete_months: string[]; months?: string[]; schemes: { scheme: string; pf: string; family: string }[]; chosen: string[];
  note: string | null; rows: Move[];
}
const STATUSES = ["NEW", "REENTRY", "ADD", "TRIM", "EXIT", "HOLD"];

function MovesInner() {
  const [mode] = useNumMode();
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const universe = (params.get("u") as "nps" | "mf") || "nps";
  const month = params.get("month") ?? "";
  const direction = (params.get("dir") as "all" | "buys" | "sells") || "all";
  const minCr = params.get("min") ?? "";
  const fundSel = useMemo(() => new Set((params.get("f") ?? "").split(",").filter(Boolean)), [params]);
  const statusSel = useMemo(() => new Set((params.get("st") ?? "").split(",").filter(Boolean)), [params]);
  const [data, setData] = useState<Moves | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const setParam = useCallback((u: Record<string, string | null>) => {
    const p = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(u)) { if (v === null || v === "") p.delete(k); else p.set(k, v); }
    router.replace(p.toString() ? `${pathname}?${p}` : pathname, { scroll: false });
  }, [params, pathname, router]);

  useEffect(() => {
    const q = new URLSearchParams({ universe, direction, limit: "300" });
    if (month) q.set("month", month);
    if (fundSel.size) q.set("schemes", [...fundSel].join(","));
    if (statusSel.size) q.set("statuses", [...statusSel].join(","));
    if (minCr) q.set("min_flow_cr", minCr);
    fetch(`/api/moves?${q}`).then((r) => r.json()).then(setData).catch((e) => setErr(String(e)));
  }, [universe, month, direction, minCr, fundSel, statusSel]);

  const totals = useMemo(() => {
    const r = data?.rows ?? [];
    return { buys: r.reduce((s, x) => s + Math.max(0, x.flow), 0), sells: r.reduce((s, x) => s + Math.min(0, x.flow), 0) };
  }, [data]);

  return (
    <div>
      <PageHeader title="Biggest moves" subtitle={<>Where fund managers put money to work, and where they took it out · {data?.month ? <b className="text-fg font-medium">{monthLabel(data.month)}</b> : "—"}</>}>
        <Segmented label="Universe" value={universe} onChange={(v) => setParam({ u: v === "nps" ? null : v, f: null, month: null })}
          options={[{ value: "nps", label: "NPS E Tier I" }, { value: "mf", label: "Mutual funds" }]} />
      </PageHeader>

      <HowTo items={[{ k: "flow" }, { k: "priceEffect" }, { k: "activeDw" }, { k: "status" }, { k: "sameMonth" },
        { title: "Held by", body: "How many of the funds loaded for this month hold the stock after the trade (e.g. 4 of 6)." }]} />

      <div className="card p-3 mb-3 flex flex-wrap items-center gap-2">
        <FundPicker mode="multi" label="Funds" allLabel="All funds" universe={universe} allowed={(data?.schemes ?? []).map((s) => s.scheme)}
          value={fundSel} onChange={(s) => setParam({ f: [...s].join(",") || null, month: null })} />
        <select aria-label="Month" value={month || data?.month || ""} onChange={(e) => setParam({ month: e.target.value })} className="input">
          {((data?.complete_months?.length ? data.complete_months : data?.months) ?? []).slice().reverse().map((m) => <option key={m} value={m}>{monthLabel(m)}</option>)}
        </select>
        <InfoTip k="sameMonth" />
        <Segmented label="Direction" value={direction} onChange={(v) => setParam({ dir: v === "all" ? null : v })}
          options={[{ value: "all", label: "Buys & sells" }, { value: "buys", label: "Buys" }, { value: "sells", label: "Sells" }]} />
        <MultiSelect label="Status" options={STATUSES.map((s) => ({ value: s, label: s }))} selected={statusSel}
          onChange={(s) => setParam({ st: [...s].join(",") || null })} searchable={false} />
        <label className="text-[13px] text-muted flex items-center gap-1.5">Min size
          <input value={minCr} onChange={(e) => setParam({ min: e.target.value.replace(/[^0-9.]/g, "") || null })} inputMode="decimal"
            placeholder="0" className="input w-16 text-right num" aria-label="Minimum trade size in crore" />₹ Cr</label>
        <span className="ml-auto text-[13px] text-muted num">{data?.rows.length ?? 0} trades</span>
      </div>

      {data && (
        <div className="flex flex-wrap gap-3 mb-3">
          <Stat label="Money in (shown)" value={<span className="text-pos">{rupees(totals.buys, mode)}</span>} info="flow" />
          <Stat label="Money out (shown)" value={<span className="text-neg">{rupees(totals.sells, mode)}</span>} />
          <Stat label="Funds compared" value={data.chosen?.length ?? 0} sub={data.month ? `same month: ${monthLabel(data.month)}` : ""} />
        </div>
      )}
      {data?.note && <div className="card px-4 py-2 mb-3 text-[13px] text-warn">{data.note}</div>}
      {err && <div className="card p-4 text-neg">{err}</div>}

      <Card pad={false}>
        <div className="overflow-auto max-h-[calc(100vh-22rem)] rounded-[10px]">
          <table className="dt dense">
            <thead>
              <tr>
                <th className="l">#</th><th className="l">Holding</th><th className="l">Fund</th>
                <th><span className="inline-flex items-center gap-1">Flow ₹ <InfoTip k="flow" /></span></th>
                <th><span className="inline-flex items-center gap-1">Price effect <InfoTip k="priceEffect" /></span></th>
                <th>Δ shares</th><th>Weight</th>
                <th><span className="inline-flex items-center gap-1">Active Δw <InfoTip k="activeDw" /></span></th>
                <th>Held by</th>
                <th className="l"><span className="inline-flex items-center gap-1">Status <InfoTip k="status" /></span></th>
              </tr>
            </thead>
            <tbody>
              {data?.rows.map((r, i) => (
                <tr key={`${r.scheme}-${r.instrument_id}`}>
                  <td className="l text-subtle num">{i + 1}</td>
                  <td className="l"><div className="font-medium max-w-[18rem] truncate">{r.name}</div><div className="text-[11px] text-muted truncate max-w-[18rem]">{r.industry ?? r.isin}</div></td>
                  <td className="l whitespace-nowrap">
                    <Link className="hover:text-accent" href={`/tracker?scheme=${encodeURIComponent(r.scheme)}&month=${data.month}`}>{r.pf}</Link>
                  </td>
                  <td className={`num font-medium ${r.flow > 0 ? "text-pos" : "text-neg"}`}>{rupees(r.flow, mode, true)}</td>
                  <td className="num text-muted">{rupees(r.price_effect, mode, true)}</td>
                  <td className="num">{r.negligible_base ? "from ~0" : r.dq_pct === null ? "—" : `${pp(r.dq_pct, 1)}%`}</td>
                  <td className="num whitespace-nowrap">{pp(r.w_prev, 2, false)}% → {pp(r.w, 2, false)}%</td>
                  <td className="num">{pp(r.active_dw, 3)}</td>
                  <td className="num">{r.holders} of {r.holders_of}</td>
                  <td className="l"><StatusBadge status={r.status} negligible={r.negligible_base} estimated={r.estimated} /></td>
                </tr>
              ))}
            </tbody>
          </table>
          {data && data.rows.length === 0 && <Empty>No trades match these filters.</Empty>}
          {!data && !err && <Empty>Loading…</Empty>}
        </div>
      </Card>
    </div>
  );
}

export default function MovesPage() {
  return <Suspense fallback={<div className="text-muted">Loading…</div>}><MovesInner /></Suspense>;
}
