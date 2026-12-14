"use client";
import { HOSTED } from "@/lib/base";

import { ReactNode, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Card, Empty, PageHeader, Segmented } from "@/components/ui";
import { Markdown } from "@/components/Markdown";

/* ---------- Types (mirror nps/api/content.py and nps/content/pipeline.py) ---------- */
interface CategoryOpt { code: string; label: string; months: { month: string; funds: number }[] }
interface Options { categories: CategoryOpt[]; ai_ready: boolean; model: string; sample_available: boolean }
interface RunSummary { id: string; title: string; month: string; status: "ready" | "waiting"; updated: number; funds: string[] }
interface Short { start: string; end: string; title: string; hook_en: string; hook_hinglish: string; caption: string; why: string }
interface Flag { time: string; said: string; issue: string; suggest: string }
interface Card_ { start: string; fund: string; headline: string; lines: string[] }
interface Result {
  titles: string[]; thumbnail_text: string[]; description: string; description_limit: number;
  chapters: { start: string; title: string }[]; key_takeaways: string[]; shorts: Short[]; x_thread: string[];
  instagram_carousel: { headline: string; body: string }[]; instagram_caption: string; threads_post: string; linkedin_post: string;
  hashtags: string[]; on_screen_cards: Card_[]; compliance_flags: Flag[];
  checks: { chapter_fixes: string[]; untraced_numbers: string[]; description_chars: number; x_posts_over_280: number[] };
}
interface Run extends RunSummary {
  video_url: string; category: string | null; duration: string; notes: string[]; missing_funds: string[];
  facts_md: string | null; mentions_md: string | null; corrections_md: string | null; prompt: string | null;
  result: Result | null; usage: { input_tokens: number; output_tokens: number } | null;
}

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, { ...init, headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) } });
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try { const j = await r.json(); if (typeof j.detail === "string") msg = j.detail; else if (j.detail) msg = "Please check the form: " + JSON.stringify(j.detail); } catch {}
    throw new Error(msg);
  }
  return r.json();
}

const monthLong = (iso: string) => new Date(iso + "T00:00:00").toLocaleDateString("en-IN", { month: "long", year: "numeric" });
const secs = (t: string) => t.split(":").reduce((a, x) => a * 60 + Number(x), 0);
function videoAt(url: string, t: string): string | null {
  try { const u = new URL(url); if (!/youtu/.test(u.hostname)) return null; u.searchParams.set("t", `${secs(t)}s`); return u.toString(); }
  catch { return null; }
}

/* ---------- Copy helpers ---------- */
function CopyButton({ text, label = "Copy", className = "" }: { text: string; label?: string; className?: string }) {
  const [done, setDone] = useState(false);
  const copy = async () => {
    try { await navigator.clipboard.writeText(text); }
    catch {
      const ta = document.createElement("textarea"); ta.value = text; document.body.appendChild(ta); ta.select();
      document.execCommand("copy"); ta.remove();
    }
    setDone(true); setTimeout(() => setDone(false), 1500);
  };
  return <button type="button" onClick={copy} className={`btn ${done ? "is-on" : ""} ${className}`}>{done ? "Copied ✓" : label}</button>;
}

function CopyBlock({ text, label, limit, tall }: { text: string; label?: ReactNode; limit?: number; tall?: boolean }) {
  const over = limit !== undefined && text.length > limit;
  return (
    <div className="rounded-lg border border-line bg-panel/40">
      <div className="flex items-center gap-2 px-3 pt-2">
        {label && <div className="text-[12px] font-medium text-muted">{label}</div>}
        {limit !== undefined && <span className={`ml-auto text-[11px] num ${over ? "text-neg font-semibold" : "text-subtle"}`}>
          {text.length.toLocaleString()} / {limit.toLocaleString()}{over ? " — too long" : ""}</span>}
        <CopyButton text={text} className={`h-7 ${limit === undefined ? "ml-auto" : ""}`} />
      </div>
      <div className={`px-3 pb-3 pt-1.5 whitespace-pre-wrap text-[13px] leading-relaxed ${tall ? "max-h-[28rem] overflow-auto" : ""}`}>{text}</div>
    </div>
  );
}

/* ---------- Page ---------- */
function StudioInner() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const runId = params.get("run");
  const view = params.get("view");
  const [options, setOptions] = useState<Options | null>(null);
  const [runs, setRuns] = useState<RunSummary[] | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const go = useCallback((u: Record<string, string | null>) => {
    const p = new URLSearchParams();
    for (const [k, v] of Object.entries(u)) if (v) p.set(k, v);
    router.push(p.toString() ? `${pathname}?${p}` : pathname, { scroll: false });
  }, [pathname, router]);

  const loadRuns = useCallback(() => api<{ runs: RunSummary[] }>("/api/content/runs").then((d) => setRuns(d.runs)).catch((e) => setErr(String(e.message ?? e))), []);
  useEffect(() => {
    api<Options>("/api/content/options").then(setOptions).catch((e) => setErr(String(e.message ?? e)));
    loadRuns();
  }, [loadRuns]);

  return (
    <div>
      <PageHeader title="Content studio"
        subtitle="Turn a review video's transcript into YouTube chapters, titles and description, plus Shorts, X, Instagram, Threads and LinkedIn posts — with numbers from your fund data." />
      {err && <div className="card p-4 mb-3 text-[13px] text-neg">{err}. Is <code>nps serve</code> running?</div>}
      <div className="grid gap-4 lg:grid-cols-[15rem_minmax(0,1fr)] items-start">
        <aside className="card p-2 lg:sticky lg:top-16" aria-label="Your videos">
          <button type="button" className={`btn w-full justify-center mb-2 ${!runId && view !== "words" ? "btn-primary" : ""}`} onClick={() => go({})}>+ New video</button>
          <div className="px-2 pt-1 pb-1 text-[11px] uppercase tracking-wide text-subtle">Your videos</div>
          {runs === null && <div className="px-2 py-2 text-[13px] text-muted">Loading…</div>}
          {runs?.length === 0 && <div className="px-2 py-2 text-[13px] text-muted">None yet. Start with “New video”.</div>}
          <ul>
            {runs?.map((r) => (
              <li key={r.id}>
                <button type="button" onClick={() => go({ run: r.id })} aria-current={r.id === runId ? "page" : undefined}
                  className={`w-full text-left px-2 py-1.5 rounded-md ${r.id === runId ? "bg-accent-soft" : "hover:bg-panel"}`}>
                  <div className={`text-[13px] truncate ${r.id === runId ? "text-accent font-medium" : ""}`}>{r.title}</div>
                  <div className="text-[11px] text-muted flex items-center gap-1.5">
                    {monthLong(r.month)}
                    <span className={`px-1 rounded ${r.status === "ready" ? "bg-pos-soft text-pos" : "bg-warn-soft text-warn"}`}>{r.status === "ready" ? "Ready" : "Needs Claude reply"}</span>
                  </div>
                </button>
              </li>
            ))}
          </ul>
          <div className="border-t border-line mt-2 pt-2">
            <button type="button" onClick={() => go({ view: "words" })} aria-current={view === "words" ? "page" : undefined}
              className={`w-full text-left px-2 py-1.5 rounded-md text-[13px] ${view === "words" ? "bg-accent-soft text-accent font-medium" : "hover:bg-panel"}`}>
              Word list <span className="text-muted font-normal">· fix names captions get wrong</span>
            </button>
            <Link href="/content/styles" className="block w-full text-left px-2 py-1.5 rounded-md text-[13px] hover:bg-panel">
              Post styles <span className="text-muted font-normal">· 12 looks for post images</span>
            </Link>
          </div>
        </aside>
        <section className="min-w-0">
          {view === "words" ? <WordList />
            : runId ? <RunView key={runId} id={runId} onChanged={loadRuns} />
            : <NewRun options={options} onMade={(id) => { loadRuns(); go({ run: id }); }} />}
        </section>
      </div>
    </div>
  );
}

/* ---------- Step 1: new video ---------- */
function NewRun({ options, onMade }: { options: Options | null; onMade: (id: string) => void }) {
  const [text, setText] = useState("");
  const [source, setSource] = useState("transcript.txt");
  const [cat, setCat] = useState("Multi");
  const [month, setMonth] = useState("");
  const [title, setTitle] = useState("");
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const catOpt = options?.categories.find((c) => c.code === cat);
  useEffect(() => { if (catOpt && !catOpt.months.some((m) => m.month === month)) setMonth(catOpt.months[0]?.month ?? ""); }, [catOpt, month]);
  const timed = useMemo(() => text.split("\n").filter((l) => /^\s*(\d{1,2}:)?\d{1,2}:\d{2}/.test(l)).length, [text]);

  const loadSample = async () => {
    try {
      const s = await api<{ transcript: string; source_name: string; month: string; category: string; title: string; video_url: string }>("/api/content/sample");
      setText(s.transcript); setSource(s.source_name); setCat(s.category); setMonth(s.month); setTitle(s.title); setUrl(s.video_url); setErr(null);
    } catch (e) { setErr(String((e as Error).message)); }
  };
  const onFile = async (f: File | undefined) => {
    if (!f) return;
    setText(await f.text()); setSource(f.name);
    if (!title) setTitle(f.name.replace(/\.[^.]+$/, "").replace(/[-_]+/g, " "));
  };
  const make = async () => {
    setBusy(true); setErr(null);
    try {
      const run = await api<Run>("/api/content/runs", { method: "POST", body: JSON.stringify({
        transcript: text, source_name: source, month, category: cat, title: title || "Untitled video", video_url: url, use_ai: true }) });
      onMade(run.id);
    } catch (e) { setErr(String((e as Error).message)); } finally { setBusy(false); }
  };

  return (
    <div className="space-y-4">
      <Card title="1. Paste the transcript" actions={
        <>
          {options?.sample_available && <button type="button" className="btn" onClick={loadSample}>Try the October example</button>}
          <button type="button" className="btn" onClick={() => fileRef.current?.click()}>Upload file…</button>
          <input ref={fileRef} type="file" accept=".txt,.srt,.vtt,.json" className="hidden" aria-label="Transcript file" onChange={(e) => onFile(e.target.files?.[0])} />
        </>}>
        <details className="mb-3 text-[13px]">
          <summary className="cursor-pointer text-accent">How do I get the transcript?</summary>
          <ol className="list-decimal pl-5 mt-2 space-y-1 text-muted">
            <li><b className="text-fg">Published video:</b> open it on YouTube → click <i>…more</i> under the title → <i>Show transcript</i>. Click in the transcript panel, select all of it (drag from the first line to the last), copy, and paste below.</li>
            <li><b className="text-fg">Subtitle file:</b> YouTube Studio → Subtitles → your video → ⋮ next to the language → Download (.srt or .vtt). Use “Upload file…”.</li>
            <li>The timestamps must be included (lines like <code>1:05</code>); that's how chapters and clips get their times.</li>
          </ol>
        </details>
        <textarea value={text} onChange={(e) => { setText(e.target.value); setSource("transcript.txt"); }} rows={12} spellCheck={false}
          aria-label="Transcript" placeholder={"0:01\nHello, welcome to the review for October…\n0:10\n…"}
          className="input w-full min-h-[16rem] py-2 font-mono text-[12px] leading-relaxed" />
        <div className="mt-1.5 text-[12px] text-muted num">
          {text ? <>{timed.toLocaleString()} timestamp lines found{timed === 0 && !/-->|"segments"/.test(text) ? <span className="text-neg"> — paste a transcript that includes the times</span> : ""}</> : "Nothing pasted yet."}
        </div>
      </Card>

      <Card title="2. What the video covers">
        <div className="grid gap-4 md:grid-cols-2">
          <div>
            <div className="text-[12px] text-muted mb-1">Fund category</div>
            {options && options.categories.length === 0 && <div className="text-[13px] text-neg">No fund data loaded yet: run <code>nps run daily</code>.</div>}
            <div className="flex flex-wrap gap-1.5" role="group" aria-label="Fund category">
              {options?.categories.map((c) => (
                <button key={c.code} type="button" aria-pressed={cat === c.code} className="btn h-7" onClick={() => setCat(c.code)}>{c.label}</button>
              ))}
            </div>
          </div>
          <label className="block">
            <div className="text-[12px] text-muted mb-1">Data month the video reviews</div>
            <select value={month} onChange={(e) => setMonth(e.target.value)} className="input w-full" aria-label="Data month">
              {catOpt?.months.map((m) => <option key={m.month} value={m.month}>{monthLong(m.month)} · {m.funds} fund{m.funds === 1 ? "" : "s"} with data</option>)}
            </select>
          </label>
          <label className="block">
            <div className="text-[12px] text-muted mb-1">Working title <span className="text-subtle">(names this video in your list)</span></div>
            <input value={title} onChange={(e) => setTitle(e.target.value)} className="input w-full" placeholder="e.g. Small Cap November 2026" maxLength={120} />
          </label>
          <label className="block">
            <div className="text-[12px] text-muted mb-1">YouTube link <span className="text-subtle">(optional: goes into posts and clip links)</span></div>
            <input value={url} onChange={(e) => setUrl(e.target.value)} className="input w-full" placeholder="https://youtu.be/…" maxLength={300} />
          </label>
        </div>
      </Card>

      <div className="flex flex-wrap items-center gap-3">
        <button type="button" className="btn btn-primary h-9 px-4" disabled={busy || !text.trim() || !month} onClick={make}>
          {busy ? (options?.ai_ready ? "Working… Claude is writing (about a minute)" : "Working…") : "Make content"}
        </button>
        <span className="text-[12px] text-muted">
          {options?.ai_ready ? `Uses the Claude API (${options.model}).`
            : "Next you'll copy a prompt into Claude (claude.ai) and paste its reply back. No API key needed."}
        </span>
      </div>
      {err && <div className="card p-3 text-[13px] text-neg">{err}</div>}
    </div>
  );
}

/* ---------- A video's outputs ---------- */
const TABS = [
  ["youtube", "YouTube"], ["shorts", "Shorts & Reels"], ["x", "X"], ["instagram", "Instagram"], ["threads", "Threads"],
  ["linkedin", "LinkedIn"], ["cards", "On-screen cards"], ["compliance", "Compliance"], ["checks", "Checks"],
  ["facts", "Fact sheet"], ["mentions", "Mentions"], ["fixes", "Word fixes"], ["prompt", "Claude step"],
] as const;
type Tab = typeof TABS[number][0];

function RunView({ id, onChanged }: { id: string; onChanged: () => void }) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const [run, setRun] = useState<Run | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { api<Run>(`/api/content/runs/${encodeURIComponent(id)}`).then(setRun).catch((e) => setErr(String(e.message ?? e))); }, [id]);
  const ready = run?.result != null;
  const tab = (params.get("tab") as Tab) || (ready ? "youtube" : "prompt");
  const setTab = (t: Tab) => router.replace(`${pathname}?run=${encodeURIComponent(id)}&tab=${t}`, { scroll: false });

  if (err) return <div className="card p-4 text-[13px] text-neg">{err}</div>;
  if (!run) return <Empty>Loading…</Empty>;
  const r = run.result;
  const counts: Partial<Record<Tab, number>> = r ? {
    compliance: r.compliance_flags.length,
    checks: r.checks.chapter_fixes.length + r.checks.untraced_numbers.length + r.checks.x_posts_over_280.length + (r.checks.description_chars > r.description_limit ? 1 : 0),
  } : {};

  return (
    <div className="space-y-3">
      <div className="card p-4">
        <div className="flex flex-wrap items-start gap-3">
          <div className="min-w-0">
            <h2 className="text-[17px] font-semibold tracking-tight">{run.title}</h2>
            <div className="text-[13px] text-muted mt-0.5">
              {monthLong(run.month)} data · {run.duration} long · {run.funds.length ? run.funds.join(", ") : "no fund matched"}
            </div>
          </div>
          <div className="ml-auto flex gap-2">
            {run.video_url && <a className="btn" href={run.video_url} target="_blank" rel="noreferrer">Open video ↗</a>}
          </div>
        </div>
        <div className="flex flex-wrap gap-1.5 mt-3">
          {run.notes.map((n) => <span key={n} className="text-[12px] px-2 py-0.5 rounded-full bg-panel text-muted">{n}</span>)}
          {run.usage && <span className="text-[12px] px-2 py-0.5 rounded-full bg-panel text-muted num">Claude API: {run.usage.input_tokens.toLocaleString()} in / {run.usage.output_tokens.toLocaleString()} out tokens</span>}
        </div>
      </div>

      {!ready && <ReplyBox run={run} onBuilt={(x) => { setRun(x); onChanged(); setTab("youtube"); }} first />}

      {!ready && <div className="text-[12px] text-muted -mb-1">The greyed-out tabs fill in once Claude's reply is built.</div>}
      <div className="card p-1 flex flex-wrap gap-0.5" role="tablist" aria-label="Outputs">
        {TABS.map(([k, label]) => {
          const needsResult = !["facts", "mentions", "fixes", "prompt"].includes(k);
          const disabled = needsResult && !ready;
          return (
            <button key={k} type="button" role="tab" aria-selected={tab === k} disabled={disabled} onClick={() => setTab(k)}
              className={`px-2.5 h-8 rounded-md text-[13px] inline-flex items-center gap-1.5 ${tab === k ? "bg-accent-soft text-accent font-medium" : disabled ? "text-subtle cursor-not-allowed" : "text-muted hover:text-fg hover:bg-panel"}`}>
              {label}
              {counts[k] ? <span className={`text-[11px] px-1 rounded ${k === "checks" ? "bg-warn-soft text-warn" : "bg-neg-soft text-neg"}`}>{counts[k]}</span> : null}
            </button>
          );
        })}
      </div>

      <div role="tabpanel">
        {r && tab === "youtube" && <YouTubeTab r={r} />}
        {r && tab === "shorts" && <ShortsTab r={r} url={run.video_url} />}
        {r && tab === "x" && <XTab r={r} />}
        {r && tab === "instagram" && <InstagramTab r={r} />}
        {r && tab === "threads" && <Card title="Threads post"><CopyBlock text={r.threads_post} limit={500} /></Card>}
        {r && tab === "linkedin" && <Card title="LinkedIn post"><CopyBlock text={r.linkedin_post} limit={3000} tall /></Card>}
        {r && tab === "cards" && <CardsTab r={r} url={run.video_url} />}
        {r && tab === "compliance" && <ComplianceTab r={r} url={run.video_url} />}
        {r && tab === "checks" && <ChecksTab r={r} />}
        {tab === "facts" && <Card title="Fact sheet" actions={<span className="text-[12px] text-muted">Exact numbers from your database. Claude may only use these.</span>}>
          {run.facts_md ? <Markdown text={run.facts_md} /> : <Empty>No fact sheet.</Empty>}</Card>}
        {tab === "mentions" && <Card title="Where things are mentioned">{run.mentions_md ? <Markdown text={run.mentions_md} /> : <Empty>Nothing found.</Empty>}</Card>}
        {tab === "fixes" && <Card title="Caption words corrected" actions={<a className="btn" href="/content?view=words">Edit word list</a>}>
          {run.corrections_md ? <Markdown text={run.corrections_md} /> : <Empty>None.</Empty>}</Card>}
        {tab === "prompt" && ready && <ReplyBox run={run} onBuilt={(x) => { setRun(x); onChanged(); }} />}
        {tab === "prompt" && !ready && <Card title="What Claude is sent"><div className="text-[13px] text-muted">Use the steps above. The full prompt is {run.prompt?.length.toLocaleString()} characters.</div></Card>}
      </div>
    </div>
  );
}

/* ---------- Claude step: copy prompt, paste reply ---------- */
function ReplyBox({ run, onBuilt, first = false }: { run: Run; onBuilt: (r: Run) => void; first?: boolean }) {
  const [reply, setReply] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const build = async () => {
    setBusy(true); setErr(null);
    try { onBuilt(await api<Run>(`/api/content/runs/${encodeURIComponent(run.id)}/reply`, { method: "POST", body: JSON.stringify({ reply }) })); setReply(""); }
    catch (e) { setErr(String((e as Error).message)); } finally { setBusy(false); }
  };
  return (
    <Card title={first ? "Next: get Claude's reply (about 2 minutes)" : "Re-run the Claude step"}
      actions={!first ? <span className="text-[12px] text-muted">Paste a new reply to replace every output.</span> : undefined}>
      <ol className="space-y-3 text-[13px]">
        <li className="flex flex-wrap items-center gap-2">
          <b>1.</b> Copy the prompt <CopyButton text={run.prompt ?? ""} label="Copy prompt" className="btn-primary" />
          <span className="text-muted num">({(run.prompt?.length ?? 0).toLocaleString()} characters: transcript + fact sheet + instructions)</span>
        </li>
        <li className="flex flex-wrap items-center gap-2">
          <b>2.</b> Open Claude, paste it into a new chat (⌘V) and send.
          <a className="btn" href="https://claude.ai/new" target="_blank" rel="noreferrer">Open claude.ai ↗</a>
        </li>
        <li><b>3.</b> When Claude has finished, click the copy icon under its reply.</li>
        <li>
          <b>4.</b> Paste the reply here and build:
          <textarea value={reply} onChange={(e) => setReply(e.target.value)} rows={first ? 6 : 4} spellCheck={false} aria-label="Claude's reply"
            placeholder='{"titles": [ … ], "chapters": [ … ], …}' className={`input w-full py-2 mt-2 font-mono text-[12px] ${first ? "min-h-[9rem]" : "min-h-[6rem]"}`} />
          <div className="flex items-center gap-3 mt-2">
            <button type="button" className="btn btn-primary" disabled={busy || !reply.trim()} onClick={build}>{busy ? "Building…" : "Build outputs"}</button>
            {err && <span className="text-neg">{err}</span>}
          </div>
        </li>
      </ol>
    </Card>
  );
}

/* ---------- Output tabs ---------- */
function YouTubeTab({ r }: { r: Result }) {
  const chapters = r.chapters.map((c) => `${c.start} ${c.title}`).join("\n");
  return (
    <div className="grid gap-3 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)] items-start">
      <div className="space-y-3">
        <Card title="Title options" actions={<span className="text-[12px] text-muted">Pick one. Under 70 characters shows in full.</span>}>
          <div className="space-y-2">{r.titles.map((t, i) => <CopyBlock key={i} text={t} limit={100} label={`Option ${i + 1}`} />)}</div>
        </Card>
        <Card title="Thumbnail text">
          <div className="flex flex-wrap gap-2">{r.thumbnail_text.map((t) => (
            <span key={t} className="inline-flex items-center gap-2 pl-3 pr-1 h-9 rounded-lg border border-line font-semibold">{t}<CopyButton text={t} className="h-7" /></span>
          ))}</div>
        </Card>
        <Card title={`Chapters (${r.chapters.length})`} actions={r.checks.chapter_fixes.length ? <span className="text-[12px] text-warn">{r.checks.chapter_fixes.length} fixed by the checks</span> : <span className="text-[12px] text-pos">Valid for YouTube</span>}>
          <CopyBlock text={chapters} />
        </Card>
      </div>
      <Card title="Description" actions={<span className="text-[12px] text-muted">Includes chapters, “jump to” list, disclaimer and hashtags.</span>}>
        <CopyBlock text={r.description} limit={r.description_limit} tall />
      </Card>
    </div>
  );
}

function ShortsTab({ r, url }: { r: Result; url: string }) {
  return (
    <div className="grid gap-3 md:grid-cols-2">
      {r.shorts.map((s, i) => {
        const at = url ? videoAt(url, s.start) : null;
        return (
          <Card key={i} title={<span>{i + 1}. {s.title}</span>} actions={
            <span className="text-[12px] text-muted num">{s.start}–{s.end} · {Math.max(0, secs(s.end) - secs(s.start))} s
              {at && <> · <a className="text-accent" href={at} target="_blank" rel="noreferrer">watch ↗</a></>}</span>}>
            <div className="space-y-2">
              <CopyBlock text={s.hook_en} label="On-screen hook · English" />
              <CopyBlock text={s.hook_hinglish} label="On-screen hook · Hinglish" />
              <CopyBlock text={s.caption} label="Caption" limit={2200} />
              <div className="text-[12px] text-muted"><b className="text-fg font-medium">Why it works:</b> {s.why}</div>
            </div>
          </Card>
        );
      })}
    </div>
  );
}

function XTab({ r }: { r: Result }) {
  return (
    <Card title={`X thread (${r.x_thread.length} posts)`} actions={<CopyButton text={r.x_thread.join("\n\n")} label="Copy whole thread" />}>
      <div className="space-y-2 max-w-2xl">{r.x_thread.map((p, i) => <CopyBlock key={i} text={p} limit={280} label={`${i + 1}/${r.x_thread.length}`} />)}</div>
    </Card>
  );
}

function InstagramTab({ r }: { r: Result }) {
  const all = r.instagram_carousel.map((s, i) => `Slide ${i + 1}\n${s.headline}\n${s.body}`).join("\n\n");
  return (
    <div className="space-y-3">
      <Card title={`Carousel (${r.instagram_carousel.length} slides)`} actions={<CopyButton text={all} label="Copy all slide text" />}>
        <div className="grid gap-3 grid-cols-2 md:grid-cols-3 xl:grid-cols-4">
          {r.instagram_carousel.map((s, i) => (
            <div key={i} className="aspect-[4/5] rounded-xl border border-line bg-panel/60 p-4 flex flex-col">
              <div className="text-[11px] text-subtle num">{i + 1} / {r.instagram_carousel.length}</div>
              <div className="text-[17px] font-semibold leading-tight mt-2">{s.headline}</div>
              <div className="text-[13px] text-muted mt-2 leading-snug">{s.body}</div>
              <div className="mt-auto pt-2"><CopyButton text={`${s.headline}\n${s.body}`} className="h-7" /></div>
            </div>
          ))}
        </div>
      </Card>
      <Card title="Caption"><CopyBlock text={r.instagram_caption} limit={2200} /></Card>
      <Card title="Hashtags"><CopyBlock text={r.hashtags.map((h) => "#" + h.replace(/^#/, "").replace(/\s+/g, "")).join(" ")} /></Card>
    </div>
  );
}

function CardsTab({ r, url }: { r: Result; url: string }) {
  return (
    <Card title={`On-screen cards (${r.on_screen_cards.length})`} actions={<span className="text-[12px] text-muted">Shown at these times while you talk. Next version: live in OBS.</span>}>
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {r.on_screen_cards.map((c, i) => {
          const at = url ? videoAt(url, c.start) : null;
          return (
            <div key={i} className="rounded-xl border border-line p-3 bg-panel/40">
              <div className="text-[11px] text-muted flex gap-2 num">{at ? <a className="text-accent" href={at} target="_blank" rel="noreferrer">{c.start} ↗</a> : c.start}<span className="truncate">{c.fund}</span></div>
              <div className="font-semibold mt-1">{c.headline}</div>
              <ul className="mt-1.5 space-y-0.5 text-[13px] num">{c.lines.map((l) => <li key={l}>{l}</li>)}</ul>
            </div>
          );
        })}
      </div>
    </Card>
  );
}

function ComplianceTab({ r, url }: { r: Result; url: string }) {
  if (!r.compliance_flags.length) return <Card title="Compliance"><Empty>Nothing flagged.</Empty></Card>;
  return (
    <Card title={`${r.compliance_flags.length} lines to reword or cut before publishing`}
      actions={<span className="text-[12px] text-muted">Lines that could read as advice, or as a judgement of a named fund.</span>}>
      <div className="space-y-2">
        {r.compliance_flags.map((f, i) => {
          const at = url ? videoAt(url, f.time) : null;
          return (
            <div key={i} className="rounded-lg border border-line p-3 grid gap-1 md:grid-cols-[4rem_minmax(0,1fr)]">
              <div className="num text-[13px] font-medium">{at ? <a className="text-accent" href={at} target="_blank" rel="noreferrer">{f.time} ↗</a> : f.time}</div>
              <div className="space-y-1 text-[13px]">
                <div className="text-neg">“{f.said}”</div>
                <div className="text-muted">{f.issue}</div>
                <div className="flex items-start gap-2"><span className="text-pos shrink-0">Instead:</span><span className="flex-1">{f.suggest}</span><CopyButton text={f.suggest} className="h-7" /></div>
              </div>
            </div>
          );
        })}
      </div>
    </Card>
  );
}

function ChecksTab({ r }: { r: Result }) {
  const c = r.checks;
  const Row = ({ ok, title, children }: { ok: boolean; title: string; children: ReactNode }) => (
    <div className="flex gap-3 py-2 border-b border-line last:border-0">
      <span className={`w-5 h-5 shrink-0 rounded-full inline-flex items-center justify-center text-[12px] ${ok ? "bg-pos-soft text-pos" : "bg-warn-soft text-warn"}`}>{ok ? "✓" : "!"}</span>
      <div className="text-[13px]"><div className="font-medium">{title}</div><div className="text-muted">{children}</div></div>
    </div>
  );
  return (
    <Card title="Automatic checks (done by code, not AI)">
      <Row ok={!c.untraced_numbers.length} title="Every number traces to your data or to what was said">
        {c.untraced_numbers.length ? <>Check these before posting: <b className="text-fg">{c.untraced_numbers.join(", ")}</b></> : "All numbers match the fact sheet or the transcript."}
      </Row>
      <Row ok={!c.chapter_fixes.length} title="Chapters are valid for YouTube">{c.chapter_fixes.length ? c.chapter_fixes.join("; ") : "Start at 0:00, in order, at least 10 seconds apart, 3 or more."}</Row>
      <Row ok={c.description_chars <= r.description_limit} title="Description fits YouTube's limit">{c.description_chars.toLocaleString()} of {r.description_limit.toLocaleString()} characters.</Row>
      <Row ok={!c.x_posts_over_280.length} title="X posts fit in 280 characters">{c.x_posts_over_280.length ? `Too long: post ${c.x_posts_over_280.join(", ")}` : "All posts fit."}</Row>
    </Card>
  );
}

/* ---------- Word list editor ---------- */
function WordList() {
  const [text, setText] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [path, setPath] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { api<{ text: string; path: string }>("/api/content/glossary").then((d) => { setText(d.text); setSaved(d.text); setPath(d.path); }).catch((e) => setMsg({ ok: false, text: String(e.message) })); }, []);
  const save = async () => {
    setBusy(true); setMsg(null);
    try { await api("/api/content/glossary", { method: "PUT", body: JSON.stringify({ text }) }); setSaved(text); setMsg({ ok: true, text: "Saved. It applies the next time you click “Make content”." }); }
    catch (e) { setMsg({ ok: false, text: String((e as Error).message) }); } finally { setBusy(false); }
  };
  return (
    <Card title="Word list" actions={<>
      {msg && <span className={`text-[12px] ${msg.ok ? "text-pos" : "text-neg"}`}>{msg.text}</span>}
      <button type="button" className="btn btn-primary" disabled={busy || text === null || text === saved} onClick={save}>{busy ? "Saving…" : "Save"}</button>
    </>}>
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_18rem]">
        <textarea value={text ?? ""} onChange={(e) => setText(e.target.value)} spellCheck={false} aria-label="Word list"
          className="input w-full min-h-[34rem] py-2 font-mono text-[12px] leading-relaxed" />
        <div className="text-[13px] space-y-3 text-muted">
          <p><b className="text-fg">corrections:</b> words the captions get wrong. One per line: <code className="text-fg">wrong words: right words</code>, two spaces in front. Example: <code className="text-fg">Canada: Canara</code></p>
          <p><b className="text-fg">aliases:</b> what you call a stock out loud → part of its name in the data. Example: <code className="text-fg">NSE: NATIONAL STOCK EXCHANGE</code></p>
          <p><b className="text-fg">topics:</b> themes that aren't one stock (gold, cash, REITs) for the “where mentioned” list.</p>
          <p><b className="text-fg">disclaimer:</b> added word for word to every YouTube description.</p>
          <p>Tip: after a new video, open its <i>Word fixes</i> and <i>Mentions</i> tabs. If a name was missed or wrong, add a line here and click Make content again.</p>
          <p className="text-subtle">Saved in <code>{path}</code> (part of the project, so it goes to GitHub with the code).</p>
        </div>
      </div>
    </Card>
  );
}

export default function ContentPage() {
  if (HOSTED) return <div className="card p-6 max-w-lg">The Content studio works in the NPS Tracker app on the Mac, where the video tools are.</div>;
  return <Suspense fallback={<div className="text-muted">Loading…</div>}><StudioInner /></Suspense>;
}
