"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Nav } from "@/components/Nav";
import { monthLabel, pp, rupees, useNumMode } from "@/lib/money";

interface Move {
  scheme: string; pf: string; family: string; instrument_id: number; name: string; isin: string | null; status: string;
  flow: number | null; price_effect: number | null; active_dw: number | null; dq_pct: number | null; estimated: boolean;
}
interface Moves { month: string | null; complete_months: string[]; missing_schemes: string[]; note: string | null; rows: Move[] }

export default function MovesPage() {
  const [mode, setMode] = useNumMode();
  const [month, setMonth] = useState<string>("");
  const [universe, setUniverse] = useState<"nps" | "mf">("nps");
  const [data, setData] = useState<Moves | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    fetch(`/api/moves?universe=${universe}${month ? `&month=${month}` : ""}`).then((r) => r.json()).then(setData).catch((e) => setErr(String(e)));
  }, [month, universe]);
  return (
    <div className="min-h-screen">
      <header className="border-b border-line px-4 py-2 flex flex-wrap items-center gap-4">
        <Nav />
        <div className="flex rounded border border-line overflow-hidden text-sm" role="group" aria-label="Universe">
          {(["nps", "mf"] as const).map((u) => (
            <button key={u} onClick={() => { setUniverse(u); setMonth(""); }}
              className={`px-2 py-1 ${universe === u ? "bg-accent-soft text-accent" : "hover:bg-panel"}`}>{u === "nps" ? "NPS E Tier I" : "Small-cap MFs (demo)"}</button>
          ))}
        </div>
        {data && (
          <select value={month || data.month || ""} onChange={(e) => setMonth(e.target.value)} aria-label="Month"
            className="border border-line bg-panel rounded px-2 py-1 text-sm">
            {data.complete_months.slice().reverse().map((m) => <option key={m} value={m}>{monthLabel(m)}</option>)}
          </select>
        )}
        <button onClick={() => setMode(mode === "in" ? "intl" : "in")} className="ml-auto border border-line rounded px-2 py-1 text-sm">
          {mode === "in" ? "₹ L / Cr" : "₹ K / M / B"}</button>
      </header>
      <div className="px-4 py-2 text-sm text-muted">
        Biggest moves by money traded (|flow ₹|) across every scheme loaded for <b className="text-fg">{data?.month ? monthLabel(data.month) : "—"}</b>.
        Only months in which every loaded scheme has published are offered, so funds are never compared across different months.
        {data?.note && <span className="text-neg"> {data.note}</span>}
      </div>
      {err && <div className="p-4 text-neg">{err}</div>}
      <table className="text-sm w-full border-separate border-spacing-0">
        <thead className="sticky top-0 bg-bg">
          <tr>{["#", "Holding", "Scheme", "Status", "Flow ₹", "Price effect", "Δ shares", "Active Δw (pp)"].map((h, i) => (
            <th key={h} className={`px-3 py-1.5 border-b border-line font-medium text-muted ${i < 4 ? "text-left" : "text-right"}`}>{h}</th>))}</tr>
        </thead>
        <tbody>
          {data?.rows.map((r, i) => (
            <tr key={`${r.scheme}-${r.instrument_id}`} className="hover:bg-[var(--row-hover)]">
              <td className="px-3 py-1 border-b border-line text-muted num">{i + 1}</td>
              <td className="px-3 py-1 border-b border-line"><div className="font-medium">{r.name}</div><div className="text-[11px] text-muted">{r.isin}</div></td>
              <td className="px-3 py-1 border-b border-line">
                <Link className="underline decoration-dotted" href={`/tracker?scheme=${encodeURIComponent(r.scheme)}&month=${data.month}`}>{r.pf} · {r.family}</Link></td>
              <td className="px-3 py-1 border-b border-line">{r.status}{r.estimated && <span className="text-neg"> *</span>}</td>
              <td className={`px-3 py-1 border-b border-line text-right num ${(r.flow ?? 0) > 0 ? "text-pos" : "text-neg"}`}>{rupees(r.flow, mode, true)}</td>
              <td className="px-3 py-1 border-b border-line text-right num">{rupees(r.price_effect, mode, true)}</td>
              <td className="px-3 py-1 border-b border-line text-right num">{r.dq_pct === null ? "—" : `${pp(r.dq_pct, 1)}%`}</td>
              <td className="px-3 py-1 border-b border-line text-right num">{pp(r.active_dw, 3)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
