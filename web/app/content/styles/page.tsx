"use client";
import { HOSTED } from "@/lib/base";

import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { PageHeader, Segmented } from "@/components/ui";
import { BrandKit, type BrandData } from "@/components/BrandKit";
import { PostEditor } from "@/components/PostEditor";

/* ---------- Types (mirror nps/api/annotate.py) ---------- */
interface Style { id: string; name: string; description: string; best_for: string; swatches: string[]; fonts: string[]; brand_accent?: "exact" | "adjusted" }
interface SizeOpt { id: SizeId; label: string; width: number; height: number }
interface Styles { default: string; default_size: SizeId; styles: Style[]; sizes: SizeOpt[] }
interface Session { id: string; title: string; month: string; utterances: number; entities: number; posts_done: boolean }
interface SlideInfo { page: number; kind: "title" | "fund" | "holding" | "closing"; key: string; entity: string; status?: string | null }
interface Slides { id: string; title: string; month: string; pages: SlideInfo[]; notes: string[]; edits_version: string }
type Fmt = "png" | "jpg";
type SizeId = "portrait" | "square" | "story";

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, { ...init, headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) } });
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try { const j = await r.json(); if (typeof j.detail === "string") msg = j.detail; } catch {}
    throw new Error(msg);
  }
  return r.json();
}

/** Everything a card image depends on besides style and page: the session, its size, and a version that changes when
 *  edits or the brand kit are saved (so the browser fetches fresh images). */
interface Ctx { session: string; size: SizeId; v: string }
const img = (c: Ctx, style: string, page: number, w: 270 | 540 | 1080, fmt: Fmt = "jpg") =>
  `/api/annotate/sessions/${encodeURIComponent(c.session)}/render/${style}/${page}.${fmt}?w=${w}&size=${c.size}&v=${encodeURIComponent(c.v)}`;
const RATIO: Record<SizeId, string> = { portrait: "4 / 5", square: "1 / 1", story: "9 / 16" };
const monthLong = (iso: string) => new Date(iso.slice(0, 7) + "-01T00:00:00").toLocaleDateString("en-IN", { month: "long", year: "numeric" });
const KIND_LABEL: Record<SlideInfo["kind"], string> = { title: "Title", fund: "Fund", holding: "Holding", closing: "Closing" };

/* ---------- Download every card of a session as one zip (with progress feedback) ---------- */
function useZip() {
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const download = async (c: Ctx, style: string, fmt: Fmt) => {
    setBusy(style); setErr(null);
    try {
      const r = await fetch(`/api/annotate/sessions/${encodeURIComponent(c.session)}/export/${style}.zip?format=${fmt}&size=${c.size}`);
      if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
      const url = URL.createObjectURL(await r.blob());
      const a = document.createElement("a");
      a.href = url; a.download = `${c.session}-${style}-${c.size}-${fmt}.zip`; a.click();
      setTimeout(() => URL.revokeObjectURL(url), 10_000);
    } catch (e) { setErr(`Download failed: ${String((e as Error).message ?? e)}`); }
    finally { setBusy(null); }
  };
  return { busy, err, download };
}

/* ---------- Page ---------- */
type Q = { session: string | null; format: string | null; size: string | null; style: string | null; slide: string | null };

function StylesInner() {
  const params = useSearchParams();
  const [styles, setStyles] = useState<Styles | null>(null);
  const [sessions, setSessions] = useState<Session[] | null>(null);
  const [slides, setSlides] = useState<Slides | null>(null);
  const [brand, setBrand] = useState<BrandData | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [editing, setEditing] = useState<{ key: string | null } | null>(null);
  const zip = useZip();
  // View state lives here and is mirrored into the address bar (so a link reopens the same card), without a
  // router navigation per click: fast, and no clicks lost while a navigation is in flight.
  const [q, setQ] = useState<Q>(() => ({ session: params.get("session"), format: params.get("format"), size: params.get("size"),
                                          style: params.get("style"), slide: params.get("slide") }));
  const set = useCallback((u: Partial<Q>) => setQ((old) => ({ ...old, ...u })), []);
  useEffect(() => {
    const p = new URLSearchParams();
    for (const [k, v] of Object.entries(q)) if (v) p.set(k, v);
    const url = p.toString() ? `${window.location.pathname}?${p}` : window.location.pathname;
    window.history.replaceState(window.history.state, "", url);
  }, [q]);

  const fmt: Fmt = q.format === "png" ? "png" : "jpg";
  const size: SizeId = (["portrait", "square", "story"] as const).find((s) => s === q.size) ?? styles?.default_size ?? "portrait";
  const sessionId = q.session ?? sessions?.[0]?.id ?? null;
  const open = q.style;
  const slide = Math.max(1, Number(q.slide ?? "1") || 1);

  const loadStyles = useCallback(() => api<Styles>("/api/annotate/styles").then(setStyles).catch((e) => setErr(String(e.message ?? e))), []);
  useEffect(() => {
    loadStyles();
    api<{ sessions: Session[] }>("/api/annotate/sessions").then((d) => setSessions(d.sessions)).catch((e) => setErr(String(e.message ?? e)));
    api<BrandData>("/api/annotate/brand").then(setBrand).catch(() => {});
  }, [loadStyles]);
  const loadSlides = useCallback(() => {
    if (!sessionId) return;
    api<Slides>(`/api/annotate/sessions/${encodeURIComponent(sessionId)}/slides`).then(setSlides).catch((e) => setErr(String(e.message ?? e)));
  }, [sessionId]);
  useEffect(() => { setSlides(null); loadSlides(); }, [loadSlides]);

  const ctx: Ctx | null = sessionId && slides ? { session: sessionId, size, v: `${slides.edits_version}~${brand?.version ?? ""}` } : null;

  // Three pages that show what a style does: title, a holding and a fund.
  const sample = useMemo(() => {
    if (!slides) return [];  // wait for the card list before asking for any image
    const holding = slides.pages.find((p) => p.kind === "holding" && (p.status === "NEW" || p.status === "ADD")) ?? slides.pages.find((p) => p.kind === "holding");
    const fund = slides.pages.find((p) => p.kind === "fund");
    return [1, holding?.page, fund?.page].filter((x): x is number => !!x);
  }, [slides]);

  const chooseStyle = async (id: string) => {
    setErr(null);
    try {
      const r = await api<{ default: string; default_size: SizeId }>("/api/annotate/styles/default", { method: "PUT", body: JSON.stringify({ style: id, size }) });
      setStyles((s) => s && { ...s, default: r.default, default_size: r.default_size });
      setSaved(true);
    } catch (e) { setErr(String((e as Error).message ?? e)); }
  };
  const onBrand = (b: BrandData) => { setBrand(b); loadStyles(); };

  const accentNote = useMemo(() => {
    if (!styles || !brand?.accent) return null;
    const adjusted = styles.styles.filter((s) => s.brand_accent === "adjusted").map((s) => s.name);
    if (!adjusted.length) return "Your exact colour is used in every style.";
    return `Lightened or darkened a little in ${adjusted.join(", ")} so text stays readable; exact elsewhere.`;
  }, [styles, brand]);

  const current = styles?.styles.find((s) => s.id === styles.default);
  const sizeLabel = (id?: string) => styles?.sizes.find((s) => s.id === id)?.label ?? id;
  return (
    <div>
      <PageHeader title="Post styles"
        subtitle="Twelve looks for your Instagram and Threads card images, in three sizes. Every style shows the same numbers from your fund data; you choose the words, the cards and the design.">
        <Link href="/content" className="btn">← Content studio</Link>
      </PageHeader>
      {err && <div role="alert" className="card p-4 mb-3 text-[13px] text-neg">{err}. Is <code>nps serve</code> running?</div>}
      {zip.err && <div role="alert" className="card p-4 mb-3 text-[13px] text-neg">{zip.err}</div>}

      <BrandKit brand={brand} accentNote={accentNote} onChange={onBrand} />

      <div className="card p-3 mb-4 flex flex-wrap items-center gap-x-5 gap-y-3">
        <label className="flex items-center gap-2 text-[13px] min-w-0 w-full sm:w-auto">
          <span className="text-muted shrink-0">Session</span>
          <select className="h-8 min-w-0 flex-1 sm:flex-none sm:max-w-[22rem] rounded-md border border-line bg-surface px-2 text-[13px]" value={sessionId ?? ""}
            onChange={(e) => set({ session: e.target.value, slide: null })} disabled={!sessions?.length} aria-label="Session">
            {sessions?.map((s) => <option key={s.id} value={s.id}>{s.title} · {monthLong(s.month)}</option>)}
          </select>
        </label>
        <button type="button" className="btn btn-primary" disabled={!slides} onClick={() => setEditing({ key: null })}>✎ Edit cards</button>
        <div className="flex items-center gap-2 text-[13px]">
          <span className="text-muted">Size</span>
          <Segmented label="Card size" value={size} onChange={(v) => set({ size: v })}
            options={[{ value: "portrait", label: "Feed 4:5" }, { value: "square", label: "Square 1:1" }, { value: "story", label: "Story 9:16" }]} />
        </div>
        <div className="flex items-center gap-2 text-[13px]">
          <span className="text-muted">Download as</span>
          <Segmented label="File type" value={fmt} onChange={(v) => set({ format: v })}
            options={[{ value: "jpg", label: "JPG · smaller" }, { value: "png", label: "PNG · sharpest" }]} />
        </div>
        <div className="xl:ml-auto text-[13px] text-muted" aria-live="polite">
          Morning drafts use <b className="text-fg">{current?.name ?? "…"}</b>, {sizeLabel(styles?.default_size)}
          {saved && <span className="block text-[12px]">Saved to <code>content/post_style.yaml</code>. Run <code>nps annotate publish</code> so the 9am routine uses it.</span>}
        </div>
      </div>
      {slides && slides.notes.length > 0 && (
        <details className="card px-4 py-2 mb-4 text-[13px]"><summary className="cursor-pointer text-muted">Notes on this session’s cards ({slides.notes.length})</summary>
          <ul className="list-disc ml-5 my-2">{slides.notes.map((n) => <li key={n}>{n}</li>)}</ul></details>
      )}

      {sessions?.length === 0 && (
        <div className="card p-6 text-[14px] text-muted">No sessions yet. Record one with the browser script (README, section 7), then come back here to pick a look.</div>
      )}

      {sessionId && (
        <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3" aria-label="Styles">
          {(styles?.styles ?? []).map((s) => {
            const isDefault = styles?.default === s.id;
            return (
              <li key={s.id} className={`card overflow-hidden flex flex-col ${isDefault ? "ring-2 ring-accent" : ""}`}>
                <button type="button" onClick={() => set({ style: s.id, slide: String(sample[1] ?? 1) })}
                  className="grid grid-cols-3 gap-1 p-1 bg-panel items-center focus-visible:outline-2 focus-visible:outline-accent"
                  aria-label={`Preview the ${s.name} style`}>
                  {!ctx && [0, 1, 2].map((k) => <span key={k} className="w-full rounded-[4px] bg-line animate-pulse" style={{ aspectRatio: RATIO[size] }} />)}
                  {ctx && sample.map((p) => (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img key={p} src={img(ctx, s.id, p, 270)} alt="" loading="lazy" decoding="async" width={270}
                      className="w-full h-auto object-cover rounded-[4px] bg-line" style={{ aspectRatio: RATIO[size] }} />
                  ))}
                </button>
                <div className="p-4 flex flex-col gap-2 flex-1">
                  <div className="flex items-center gap-2">
                    <h2 className="font-semibold text-[15px]">{s.name}</h2>
                    {isDefault && <span className="text-[11px] px-1.5 py-0.5 rounded bg-accent-soft text-accent font-medium">Morning drafts</span>}
                    <span className="ml-auto flex gap-1" aria-hidden="true">
                      {s.swatches.map((c) => <span key={c} title={c} className="w-4 h-4 rounded-full border border-line" style={{ background: c }} />)}
                    </span>
                  </div>
                  <p className="text-[13px] leading-snug">{s.description}</p>
                  <p className="text-[12px] text-muted leading-snug"><b className="font-medium text-fg">Best for:</b> {s.best_for}</p>
                  <div className="mt-auto pt-2 flex flex-wrap gap-2">
                    <button type="button" className="btn btn-primary" onClick={() => set({ style: s.id, slide: String(sample[1] ?? 1) })}>Preview</button>
                    <button type="button" className="btn" disabled={zip.busy !== null || !ctx} onClick={() => ctx && zip.download(ctx, s.id, fmt)}
                      aria-label={`Download all ${s.name} cards as ${fmt.toUpperCase()} (zip)`}>
                      {zip.busy === s.id ? "Preparing…" : `Download .zip`}
                    </button>
                    <button type="button" className="btn" aria-pressed={isDefault && styles?.default_size === size} onClick={() => chooseStyle(s.id)}>
                      {isDefault && styles?.default_size === size ? "✓ Used for drafts" : "Use for drafts"}
                    </button>
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
      )}

      {open && ctx && slides && styles && (
        <Viewer styles={styles.styles} styleId={open} slides={slides} ctx={ctx} page={Math.min(slide, slides.pages.length)} fmt={fmt}
          isDefault={styles.default === open && styles.default_size === size} zipBusy={zip.busy === open}
          onStyle={(id) => set({ style: id })} onPage={(p) => set({ slide: String(p) })} onClose={() => set({ style: null, slide: null })}
          onZip={() => zip.download(ctx, open, fmt)} onUse={() => chooseStyle(open)}
          onEdit={(key) => setEditing({ key })} />
      )}
      {editing && sessionId && (
        <PostEditor sessionId={sessionId} style={open ?? styles?.default ?? "midnight"} size={size} startKey={editing.key}
          onClose={() => setEditing(null)} onSaved={loadSlides} />
      )}
    </div>
  );
}

/* ---------- Full-size viewer: one card at a time, same card across styles ---------- */
function Viewer({ styles, styleId, slides, ctx, page, fmt, isDefault, zipBusy, onStyle, onPage, onClose, onZip, onUse, onEdit }: {
  styles: Style[]; styleId: string; slides: Slides; ctx: Ctx; page: number; fmt: Fmt; isDefault: boolean; zipBusy: boolean;
  onStyle: (id: string) => void; onPage: (p: number) => void; onClose: () => void; onZip: () => void; onUse: () => void;
  onEdit: (key: string) => void;
}) {
  const style = styles.find((s) => s.id === styleId) ?? styles[0];
  const n = slides.pages.length;
  const info = slides.pages[page - 1];
  const closeRef = useRef<HTMLButtonElement>(null);
  const [loading, setLoading] = useState(true);
  const src = img(ctx, styleId, page, 1080);
  useEffect(() => { closeRef.current?.focus(); }, []);
  useEffect(() => { setLoading(true); }, [src]);
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if (document.querySelector('[role="dialog"][aria-label="Edit cards"]')) return;  // the editor is on top
      if (e.key === "Escape") onClose();
      else if (e.key === "ArrowRight" && page < n) onPage(page + 1);
      else if (e.key === "ArrowLeft" && page > 1) onPage(page - 1);
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [page, n, onClose, onPage]);
  // Warm the next card so arrowing through feels instant.
  useEffect(() => { if (page < n) { const i = new Image(); i.src = img(ctx, styleId, page + 1, 1080); } }, [page, n, ctx, styleId]);
  const dims = ctx.size === "story" ? "1080 × 1920 (Stories and Reels)" : ctx.size === "square" ? "1080 × 1080 (square)" : "1080 × 1350 (Instagram and Threads portrait)";

  return (
    <div role="dialog" aria-modal="true" aria-label={`${style.name} style preview`}
      className="fixed inset-0 z-40 bg-black/70 backdrop-blur-sm flex items-start justify-center overflow-y-auto p-3 sm:p-6"
      onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="card w-full max-w-[1100px] p-4 sm:p-5">
        <div className="flex flex-wrap items-center gap-2 mb-3">
          <h2 className="font-semibold text-[16px]">{style.name}</h2>
          <span className="text-[13px] text-muted num">Card {page} of {n} · {KIND_LABEL[info.kind]}: {info.entity}</span>
          <button ref={closeRef} type="button" className="btn ml-auto" onClick={onClose} aria-label="Close preview">Close ✕</button>
        </div>
        <div className="grid grid-cols-1 gap-5 md:grid-cols-[minmax(0,1fr)_17rem]">
          <div className="min-w-0">
            <div className={`relative mx-auto ${ctx.size === "story" ? "max-w-[380px]" : "max-w-[540px]"}`}>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={src} alt={`${style.name} style, card ${page} of ${n}: ${info.entity}`}
                width={1080} onLoad={() => setLoading(false)} style={{ aspectRatio: RATIO[ctx.size] }}
                className={`block w-full h-auto rounded-lg border border-line bg-panel transition-opacity ${loading ? "opacity-60" : ""}`} />
              {loading && <div className="absolute inset-0 flex items-center justify-center text-[13px] text-muted" aria-live="polite">Drawing…</div>}
              <button type="button" className="btn absolute left-2 top-1/2 -translate-y-1/2" disabled={page <= 1} onClick={() => onPage(page - 1)} aria-label="Previous card">←</button>
              <button type="button" className="btn absolute right-2 top-1/2 -translate-y-1/2" disabled={page >= n} onClick={() => onPage(page + 1)} aria-label="Next card">→</button>
            </div>
            <ol className="mt-3 flex gap-1.5 overflow-x-auto pb-1" aria-label="All cards">
              {slides.pages.map((p) => (
                <li key={p.page} className="shrink-0">
                  <button type="button" onClick={() => onPage(p.page)} aria-current={p.page === page ? "true" : undefined}
                    aria-label={`Card ${p.page}: ${p.entity}`}
                    className={`block w-14 rounded border-2 ${p.page === page ? "border-accent" : "border-transparent hover:border-line-strong"}`}>
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={img(ctx, styleId, p.page, 270)} alt="" loading="lazy" width={56} style={{ aspectRatio: RATIO[ctx.size] }} className="w-full h-auto rounded-sm bg-panel" />
                  </button>
                </li>
              ))}
            </ol>
          </div>
          <aside className="flex flex-col gap-3 text-[13px]">
            <p className="leading-snug">{style.description}</p>
            <div className="flex flex-col gap-2">
              <button type="button" className="btn btn-primary justify-center" onClick={() => onEdit(info.key)}>✎ Edit this card</button>
              <a className="btn justify-center" href={img(ctx, styleId, page, 1080, fmt)} download={`${String(page).padStart(2, "0")}-${styleId}-${ctx.size}.${fmt}`}>
                Download this card ({fmt.toUpperCase()})
              </a>
              <button type="button" className="btn justify-center" disabled={zipBusy} onClick={onZip}>
                {zipBusy ? "Preparing zip…" : `Download all ${n} cards (.zip)`}
              </button>
              <button type="button" className="btn justify-center" aria-pressed={isDefault} onClick={onUse}>
                {isDefault ? "✓ Used for morning drafts" : "Use for morning drafts"}
              </button>
            </div>
            <div>
              <div className="text-[11px] uppercase tracking-wide text-subtle mb-1.5">Same card, other styles</div>
              <div className="grid grid-cols-4 gap-1.5">
                {styles.map((s) => (
                  <button key={s.id} type="button" onClick={() => onStyle(s.id)} aria-pressed={s.id === styleId} title={s.name}
                    aria-label={`Show card ${page} in ${s.name}`}
                    className={`rounded border-2 ${s.id === styleId ? "border-accent" : "border-transparent hover:border-line-strong"}`}>
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={img(ctx, s.id, page, 270)} alt="" loading="lazy" width={60} style={{ aspectRatio: RATIO[ctx.size] }} className="w-full h-auto rounded-sm bg-panel" />
                  </button>
                ))}
              </div>
            </div>
            <p className="text-[12px] text-muted leading-snug">Keys: ← → move between cards, Esc closes. This size is {dims}.</p>
          </aside>
        </div>
      </div>
    </div>
  );
}

export default function StylesPage() {
  if (HOSTED) return <div className="card p-6 max-w-lg">The Content studio works in the NPS Tracker app on the Mac, where the video tools are.</div>;
  return <Suspense fallback={<div className="text-muted">Loading…</div>}><StylesInner /></Suspense>;
}
