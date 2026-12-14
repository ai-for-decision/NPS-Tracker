"use client";

import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Card, HowTo, PageHeader, Segmented } from "@/components/ui";
import { HOSTED } from "@/lib/base";

interface Pillar { score: number | null; text: string | null; why: string | null }
interface Call {
  kind: "stock" | "asset" | "cash"; name: string; side: number; status: string; w: number; w_prev: number; ret: number; yardstick: number;
  excess: number; verdict: "right" | "wrong" | "close"; impact_bps: number; month: string;
}
interface Fund {
  key: string; name: string; overall: number | null; rank: number | null; rank_of: number; prev_rank: number | null; mine: boolean; holdings_loaded: boolean;
  pillars: Record<string, Pillar>; calls: Call[]; chart_trades: { name: string; tag: string; points: number; size: number; status: string }[];
  asset_mix: Record<string, number> | null; attack: number | null; traded_pct: number | null; aum_cr: number | null;
}
interface Report {
  category: string; month: string; calls_month: string; weights: Record<string, number>; labels: Record<string, string>; funds: Fund[];
  yardstick: number | null; days: { down: number; flat: number; up: number }; ungraded: { fund: string; name: string; why: string }[];
}
interface Option { category: string; label: string; months: string[] }
interface Screen { version: number; side: "left" | "right"; scene: { kind: string }; request: { scene?: string; fund?: string | null; pillar?: string | null; index?: number } }

const ORDER = ["returns", "stock_calls", "chart", "asset_calls", "sector", "defence", "sideways"];
const HELP: { title: string; body: string }[] = [
  { title: "Scores", body: "0 to 100. For Returns, Asset calls, Sector picks, Defence and Sideways the score is the share of the category's funds it beat, so 80 means it beat 80% of them." },
  { title: "Right calls", body: "Takes last month's stock trades and checks this month's prices. A buy is right if the stock beat the category's average holding; a sell is right if it lagged. The score is the share of traded money that was right: 50 is a coin toss. Buying or selling that only follows price moves is not counted." },
  { title: "Chart timing", body: "This month's trades against the chart at that time. Bad: chasing (bought after +25% in 3 months), catching a falling knife, or selling late (30% below the high). Good: buying with the trend, selling into strength, cutting a loser. Month-end prices only." },
  { title: "Asset calls", body: "Cash, gold & silver, REITs, foreign, bonds and hedges: how the fund's split differed from the category's going into the month, times how each did. Short futures lower the stock share and raise cash." },
  { title: "Sector picks", body: "Did it own more of the sectors that did best, inside its Indian stocks?" },
  { title: "Defence / Sideways", body: "Last 3 months of daily NAVs. Defence: how little it fell on days the category fell. Sideways: what it made on days the category barely moved." },
  { title: "– (not scored)", body: "The data is missing or too thin, and hovering says why. The other scores are re-weighted; a fund needs at least 60% of the weights to be ranked." },
];
const monthText = (m: string) => new Date(m + "T00:00:00").toLocaleDateString("en-IN", { month: "long", year: "numeric" });
const signed = (x: number, dp = 1) => `${x >= 0 ? "+" : "−"}${Math.abs(x).toFixed(dp)}`;
const tone = (s: number | null) => s === null ? "text-subtle" : s >= 65 ? "text-pos bg-pos-soft" : s >= 35 ? "text-warn bg-warn-soft" : "text-neg bg-neg-soft";
const VERDICT = { right: ["Right", "text-pos bg-pos-soft"], wrong: ["Wrong", "text-neg bg-neg-soft"], close: ["Too close", "text-muted bg-panel"] } as const;

function Inner() {
  const router = useRouter(), pathname = usePathname(), params = useSearchParams();
  const [opts, setOpts] = useState<Option[] | null>(null);
  const [rep, setRep] = useState<Report | null>(null);
  const [screen, setScreen] = useState<Screen | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const cat = params.get("c") ?? opts?.[0]?.category ?? "";
  const option = opts?.find((o) => o.category === cat);
  const month = params.get("m") && option?.months.includes(params.get("m")!) ? params.get("m")! : option?.months[0] ?? "";
  const mineOnly = params.get("mine") === "1";
  const fundKey = params.get("f") ?? "";

  const setParam = useCallback((u: Record<string, string | null>) => {
    const p = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(u)) { if (!v) p.delete(k); else p.set(k, v); }
    router.replace(`${pathname}?${p}`, { scroll: false });
  }, [params, pathname, router]);

  useEffect(() => { fetch("/api/scores/options").then((r) => r.json()).then(setOpts).catch((e) => setErr(String(e))); }, []);
  useEffect(() => {
    if (!cat || !month) return;
    let live = true;
    fetch(`/api/scores?category=${cat}&month=${month}`).then(async (r) => { const j = await r.json(); if (!live) return; if (r.ok) { setRep(j); setErr(null); } else setErr(j.detail); }).catch((e) => setErr(String(e)));
    return () => { live = false; };
  }, [cat, month]);
  useEffect(() => { // follow the hotkeys pressed on RupeeVest too (the OBS overlay lives in the Mac app only)
    if (HOSTED) return;
    const t = setInterval(() => fetch("/api/overlay").then((r) => (r.ok ? r.json() : null)).then((j) => { if (j?.scene) setScreen(j); }).catch(() => {}), 1000);
    return () => clearInterval(t);
  }, []);

  const show = useCallback(async (scene: string, extra: Record<string, unknown> = {}) => {
    if (HOSTED) return;  // online, picking a score only opens that fund's details
    const r = await fetch("/api/overlay", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ scene, category: cat, month, ...extra }) });
    const j = await r.json();
    if (r.ok) { setScreen(j); setErr(null); } else setErr(j.detail);
  }, [cat, month]);

  const funds = useMemo(() => (rep?.funds ?? []).filter((f) => !mineOnly || f.mine), [rep, mineOnly]);
  const fund = rep?.funds.find((f) => f.key === fundKey) ?? funds[0];
  const calls = (fund?.calls ?? []).filter((c) => c.verdict !== "close").slice(0, 8);
  const on = (scene: string, o: { fund?: string; pillar?: string; index?: number } = {}) => screen?.scene?.kind === scene && screen.request?.scene === scene
    && (o.fund === undefined || screen.request.fund === o.fund) && (o.pillar === undefined || screen.request.pillar === o.pillar) && (o.index === undefined || screen.request.index === o.index);
  const btn = (active: boolean) => `px-3 h-8 rounded-md text-[13px] border ${active ? "bg-accent text-accent-fg border-accent" : "border-line bg-surface hover:bg-panel"}`;

  if (opts && !opts.length) return <div className="card p-4">No month can be scored yet. Run <code>nps run daily</code> first.</div>;
  return (
    <div>
      <PageHeader title="Fund scorecard" subtitle={rep ? <>{monthText(rep.month)} · trades made in {monthText(rep.calls_month)}, judged by {monthText(rep.month)} prices</> : "Loading…"}>
        <Segmented label="Funds" value={mineOnly ? "mine" : "all"} onChange={(v) => setParam({ mine: v === "mine" ? "1" : null })}
          options={[{ value: "all", label: "Whole category" }, { value: "mine", label: "My review list" }]} />
      </PageHeader>
      <HowTo items={HELP} title="How the scores work" />
      <div className="card p-3 mb-3 flex flex-wrap items-center gap-2">
        {opts?.map((o) => <button key={o.category} onClick={() => setParam({ c: o.category, f: null, m: null })} aria-pressed={o.category === cat} className={btn(o.category === cat)}>{o.label}</button>)}
        <select aria-label="Month" value={month} onChange={(e) => setParam({ m: e.target.value })} className="input ml-auto">
          {option?.months.map((m) => <option key={m} value={m}>{monthText(m)}</option>)}
        </select>
      </div>
      {err && <div role="alert" className="card px-4 py-2 mb-3 text-[13px] text-neg">{err}</div>}

      {rep && <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_400px]">
        <div className="card overflow-x-auto">
          <table className="w-full text-[13px]" data-testid="scores">
            <thead><tr className="text-left text-muted border-b border-line">
              <th className="px-3 py-2 font-medium">#</th><th className="px-2 py-2 font-medium">Fund</th><th className="px-2 py-2 font-medium text-center">Overall</th>
              {ORDER.map((p) => <th key={p} className="px-1 py-2 font-medium text-center whitespace-nowrap">{rep.labels[p]}<div className="text-[11px] text-subtle font-normal">{Math.round(rep.weights[p])}%</div></th>)}
            </tr></thead>
            <tbody>{funds.map((f) => (
              <tr key={f.key} className={`border-b border-line last:border-0 ${f.key === fund?.key ? "bg-row-active" : ""}`} style={f.key === fund?.key ? { background: "var(--row-active)" } : undefined}>
                <td className="px-3 py-1.5 num text-muted">{f.rank ?? "–"}</td>
                <td className="px-2 py-1.5"><button className="text-left hover:underline" onClick={() => setParam({ f: f.key })}>{f.name}</button>{f.mine && <span className="ml-2 text-[11px] text-accent">review list</span>}{!f.holdings_loaded && <div className="text-[11px] text-subtle">no portfolio for this month</div>}</td>
                <td className="px-2 py-1.5 text-center"><button title={HOSTED ? "This fund's details" : "Show the score card on screen"} onClick={() => { setParam({ f: f.key }); show("card", { fund: f.key }); }} className={`num font-semibold w-11 h-7 rounded ${tone(f.overall)} ${on("card", { fund: f.key }) ? "ring-2 ring-accent" : ""}`}>{f.overall === null ? "–" : Math.round(f.overall)}</button></td>
                {ORDER.map((p) => { const x = f.pillars[p]; return (
                  <td key={p} className="px-1 py-1.5 text-center"><button title={x.text ?? `Not scored: ${x.why}`} onClick={() => { setParam({ f: f.key }); show("pillar", { fund: f.key, pillar: p }); }}
                    className={`num w-10 h-7 rounded ${tone(x.score)} ${on("pillar", { fund: f.key, pillar: p }) ? "ring-2 ring-accent" : ""}`}>{x.score === null ? "–" : Math.round(x.score)}</button></td>); })}
              </tr>))}</tbody>
          </table>
        </div>

        <div className="flex flex-col gap-4">
          {!HOSTED && <Card title="On screen">
            <div className="relative w-full rounded-md overflow-hidden border border-line" style={{ aspectRatio: "16/9" }}><iframe title="What OBS shows" src="/overlay?preview=1" className="absolute inset-0 w-full h-full" /></div>
            <div className="flex flex-wrap gap-2 mt-3">
              {fund && <button className={btn(on("card", { fund: fund.key }))} onClick={() => show("card", { fund: fund.key })}>Score card</button>}
              <button className={btn(on("board"))} onClick={() => show("board")}>Ranking</button>
              <button className={btn(on("caught"))} onClick={() => show("caught")}>Who caught it</button>
              <button className={btn(false)} onClick={() => show("hide")}>Hide</button>
            </div>
            <div className="flex items-center gap-2 mt-3 text-[13px] text-muted">Side
              <Segmented label="Side of the screen" value={screen?.side ?? "right"} onChange={(v) => show(screen?.request.scene ?? "hide", { ...screen?.request, side: v })} options={[{ value: "left", label: "Left" }, { value: "right", label: "Right" }]} />
            </div>
            <p className="text-[12px] text-muted mt-3">OBS: add a Browser source with the address <code>http://127.0.0.1:8000/overlay</code>. Any score in the table is a button too.</p>
          </Card>}
          {fund && <Card title={fund.name}>
            <div className="text-[13px] text-muted mb-2">{monthText(rep.calls_month)} calls, biggest effect first.{HOSTED ? "" : " Click one to put it on screen."}</div>
            {calls.length === 0 && <div className="text-[13px] text-subtle">{fund.pillars.stock_calls.why ?? "No clear calls."}</div>}
            <div className="flex flex-col gap-1">{calls.map((c, i) => (
              <button key={i} onClick={() => show("call", { fund: fund.key, index: i })} className={`text-left rounded-md border px-2.5 py-1.5 hover:bg-panel ${on("call", { fund: fund.key, index: i }) ? "border-accent" : "border-line"}`}>
                <div className="flex items-center gap-2 text-[13px]"><span className={`px-1.5 rounded text-[11px] font-medium ${VERDICT[c.verdict][1]}`}>{VERDICT[c.verdict][0]}</span>
                  <span className="truncate">{c.status} {c.name}</span><span className="ml-auto num text-muted whitespace-nowrap">{signed(c.impact_bps)} bps</span></div>
                <div className="text-[12px] text-muted num">{c.w_prev.toFixed(1)}% → {c.w.toFixed(1)}% · {c.kind === "cash" ? "stocks" : "then"} {signed(c.ret)}% vs {signed(c.yardstick)}%</div>
              </button>))}</div>
            <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-1 text-[13px]">
              {Object.entries(fund.asset_mix ?? {}).map(([k, v]) => <div key={k} className="flex justify-between"><dt className="text-muted">{k}</dt><dd className="num">{v.toFixed(1)}%</dd></div>)}
              {fund.traded_pct !== null && <div className="flex justify-between"><dt className="text-muted">Traded (agility)</dt><dd className="num">{fund.traded_pct.toFixed(1)}%</dd></div>}
              {fund.attack !== null && <div className="flex justify-between"><dt className="text-muted">Up-day capture</dt><dd className="num">{fund.attack.toFixed(0)}%</dd></div>}
            </dl>
          </Card>}
          {rep.ungraded.length > 0 && <details className="text-[12px] text-muted"><summary className="cursor-pointer">{rep.ungraded.length} trades could not be graded</summary><ul className="mt-1 space-y-0.5">{rep.ungraded.map((u, i) => <li key={i}>{u.name} ({u.fund}): {u.why}</li>)}</ul></details>}
        </div>
      </div>}
    </div>
  );
}

export default function Page() { return <Suspense><Inner /></Suspense>; }
