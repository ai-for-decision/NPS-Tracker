"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

/* ---------- Types (mirror nps/content/edits.py and posts.Plan.editor) ---------- */
interface CardEdit { name?: string | null; fund?: string | null; others?: string[] | null }
export interface EditsDoc {
  title?: string | null; subtitle?: string | null; cta?: string | null; closing_text?: string | null;
  slides?: string[] | null; cards?: Record<string, CardEdit>;
}
interface FundRow { scheme_key: string; fund: string; status: string }
interface Candidate {
  key: string; kind: "fund" | "holding"; entity: string; first_named: string; included: boolean;
  display: string | null; headline_fund: string | null; others: string[]; funds: FundRow[];
}
export interface EditorData {
  id: string; edits: EditsDoc; defaults: { title: string; subtitle: string; cta: string; closing_text: string };
  default_keys: string[]; max_cards: number; candidates: Candidate[]; version: string;
}

const STATUS: Record<string, string> = { NEW: "New buy", ADD: "Added", TRIM: "Trimmed", EXIT: "Full exit", HOLD: "Held", REENTRY: "Bought back", NA: "First month" };

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, { ...init, headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) } });
  if (!r.ok) {
    let problems: string[] = [`${r.status} ${r.statusText}`];
    try {
      const j = await r.json();
      if (j.detail?.problems) problems = j.detail.problems;
      else if (typeof j.detail === "string") problems = [j.detail];
    } catch {}
    throw Object.assign(new Error(problems.join("; ")), { problems });
  }
  return r.json();
}

type Draft = {
  title: string; subtitle: string; cta: string; closing_text: string; slides: string[];
  cards: Record<string, { name: string; fund: string | null; others: string[] | null }>;
};

function toDraft(d: EditorData): Draft {
  const e = d.edits;
  const cards: Draft["cards"] = {};
  for (const [k, v] of Object.entries(e.cards ?? {})) cards[k] = { name: v.name ?? "", fund: v.fund ?? null, others: v.others ?? null };
  return {
    title: e.title ?? "", subtitle: e.subtitle ?? "", cta: e.cta ?? d.defaults.cta, closing_text: e.closing_text ?? "",
    slides: e.slides ?? d.candidates.filter((c) => c.included).map((c) => c.key).sort(
      (a, b) => d.default_keys.indexOf(a) - d.default_keys.indexOf(b)),
    cards,
  };
}

function toEdits(dr: Draft, d: EditorData): EditsDoc {
  const cards: Record<string, CardEdit> = {};
  for (const [k, v] of Object.entries(dr.cards)) {
    const c: CardEdit = {};
    if (v.name.trim()) c.name = v.name.trim();
    if (v.fund) c.fund = v.fund;
    if (v.others) c.others = v.others;
    if (Object.keys(c).length) cards[k] = c;
  }
  const same = dr.slides.length === d.default_keys.length && dr.slides.every((k, i) => k === d.default_keys[i]);
  return {
    title: dr.title.trim() || null, subtitle: dr.subtitle.trim() || null,
    cta: dr.cta === d.defaults.cta ? null : dr.cta, closing_text: dr.closing_text.trim() || null,
    slides: same ? null : dr.slides, cards,
  };
}

/* ---------- Editor dialog ---------- */
export function PostEditor({ sessionId, style, size, startKey, onClose, onSaved }: {
  sessionId: string; style: string; size: string; startKey?: string | null;
  onClose: () => void; onSaved: () => void;
}) {
  const [data, setData] = useState<EditorData | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [sel, setSel] = useState<string>(startKey ?? "title");
  const [problems, setProblems] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);
  const [savedNote, setSavedNote] = useState<string | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [previewBusy, setPreviewBusy] = useState(false);
  const closeRef = useRef<HTMLButtonElement>(null);

  const load = useCallback(() => call<EditorData>(`/api/annotate/sessions/${encodeURIComponent(sessionId)}/edits`)
    .then((d) => { setData(d); setDraft(toDraft(d)); }).catch((e) => setProblems(e.problems ?? [String(e)])), [sessionId]);
  useEffect(() => { load(); closeRef.current?.focus(); }, [load]);

  const byKey = useMemo(() => new Map((data?.candidates ?? []).map((c) => [c.key, c])), [data]);
  const dirty = useMemo(() => !!(data && draft && JSON.stringify(toEdits(draft, data)) !== JSON.stringify(toEdits(toDraft(data), data))), [data, draft]);

  // Live preview of the selected card with the unsaved edits (debounced).
  useEffect(() => {
    if (!data || !draft) return;
    const key = sel;
    if (key !== "title" && key !== "closing" && !draft.slides.includes(key)) { setPreview(null); return; }
    let url: string | null = null;
    const ctrl = new AbortController();
    const t = setTimeout(async () => {
      setPreviewBusy(true);
      try {
        const r = await fetch(`/api/annotate/sessions/${encodeURIComponent(sessionId)}/preview?style=${style}&size=${size}&key=${encodeURIComponent(key)}`,
          { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(toEdits(draft, data)), signal: ctrl.signal });
        if (r.ok) { url = URL.createObjectURL(await r.blob()); setPreview(url); setProblems([]); }
        else { const j = await r.json().catch(() => ({})); setProblems(j.detail?.problems ?? [typeof j.detail === "string" ? j.detail : `${r.status}`]); }
      } catch (e) { if ((e as Error).name !== "AbortError") setProblems([String(e)]); }
      finally { setPreviewBusy(false); }
    }, 450);
    return () => { clearTimeout(t); ctrl.abort(); if (url) URL.revokeObjectURL(url); };
  }, [data, draft, sel, sessionId, style, size]);

  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") tryClose(); };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  });

  const tryClose = () => { if (!dirty || window.confirm("Close without saving your changes?")) onClose(); };
  const save = async () => {
    if (!data || !draft) return;
    setSaving(true); setProblems([]);
    try {
      const d = await call<EditorData>(`/api/annotate/sessions/${encodeURIComponent(sessionId)}/edits`, { method: "PUT", body: JSON.stringify(toEdits(draft, data)) });
      setData(d); setDraft(toDraft(d)); setSavedNote("Saved. Cards, downloads and the morning drafts now use your edits."); onSaved();
    } catch (e) { setProblems((e as { problems?: string[] }).problems ?? [String(e)]); }
    finally { setSaving(false); }
  };
  const reset = async () => {
    if (!window.confirm("Remove all edits for this session and go back to the automatic cards?")) return;
    const d = await call<EditorData>(`/api/annotate/sessions/${encodeURIComponent(sessionId)}/edits`, { method: "DELETE" });
    setData(d); setDraft(toDraft(d)); setSel("title"); setSavedNote("Edits removed."); onSaved();
  };

  if (!data || !draft) {
    return <Shell onClose={tryClose} closeRef={closeRef}><div className="p-6 text-muted">{problems.length ? problems.join(" ") : "Loading cards…"}</div></Shell>;
  }

  const set = (u: Partial<Draft>) => { setDraft({ ...draft, ...u }); setSavedNote(null); };
  const setCard = (key: string, u: Partial<Draft["cards"][string]>) => {
    const cur = draft.cards[key] ?? { name: "", fund: null, others: null };
    set({ cards: { ...draft.cards, [key]: { ...cur, ...u } } });
  };
  const move = (i: number, d: -1 | 1) => {
    const s = [...draft.slides]; const j = i + d;
    if (j < 0 || j >= s.length) return;
    [s[i], s[j]] = [s[j], s[i]]; set({ slides: s });
  };
  const remove = (key: string) => { if (draft.slides.length > 1) set({ slides: draft.slides.filter((k) => k !== key) }); };
  const add = (key: string) => { if (draft.slides.length < data.max_cards) set({ slides: [...draft.slides, key] }); };
  const notIncluded = data.candidates.filter((c) => !draft.slides.includes(c.key));
  const c = byKey.get(sel);

  return (
    <Shell onClose={tryClose} closeRef={closeRef} dirty={dirty}>
      <div className="grid gap-4 lg:grid-cols-[17rem_minmax(0,1fr)_20rem]">
        {/* Card list */}
        <nav aria-label="Cards in this post" className="text-[13px]">
          <div className="text-[11px] uppercase tracking-wide text-subtle mb-1.5">Cards in this post ({draft.slides.length + 2})</div>
          <ol className="flex flex-col gap-1">
            <ListItem label="1 · Title card" on={sel === "title"} onClick={() => setSel("title")} />
            {draft.slides.map((k, i) => {
              const cand = byKey.get(k);
              return (
                <ListItem key={k} on={sel === k} onClick={() => setSel(k)}
                  label={`${i + 2} · ${draft.cards[k]?.name || cand?.entity || k}`} sub={cand?.kind === "fund" ? "Fund" : "Holding"}>
                  <button type="button" className="btn h-6 px-1.5" onClick={() => move(i, -1)} disabled={i === 0} aria-label={`Move ${cand?.entity} up`}>↑</button>
                  <button type="button" className="btn h-6 px-1.5" onClick={() => move(i, 1)} disabled={i === draft.slides.length - 1} aria-label={`Move ${cand?.entity} down`}>↓</button>
                  <button type="button" className="btn h-6 px-1.5" onClick={() => remove(k)} disabled={draft.slides.length <= 1} aria-label={`Remove ${cand?.entity} from the post`}>✕</button>
                </ListItem>
              );
            })}
            <ListItem label={`${draft.slides.length + 2} · Closing card`} on={sel === "closing"} onClick={() => setSel("closing")} />
          </ol>
          {notIncluded.length > 0 && (
            <div className="mt-4">
              <div className="text-[11px] uppercase tracking-wide text-subtle mb-1.5">Not in the post ({notIncluded.length})</div>
              <ul className="flex flex-col gap-1">
                {notIncluded.map((n) => (
                  <li key={n.key} className="flex items-center gap-2 px-2 py-1 rounded-md hover:bg-panel">
                    <button type="button" className="text-left flex-1 min-w-0 truncate" onClick={() => setSel(n.key)}>{n.entity}
                      <span className="text-muted"> · {n.kind === "fund" ? "Fund" : "Holding"}, named at {n.first_named}</span></button>
                    <button type="button" className="btn h-6 px-2" onClick={() => add(n.key)} disabled={draft.slides.length >= data.max_cards}
                      aria-label={`Add ${n.entity} to the post`}>+ Add</button>
                  </li>
                ))}
              </ul>
              {draft.slides.length >= data.max_cards && <p className="text-[12px] text-muted mt-1">Instagram takes 20 images: remove a card to add another.</p>}
            </div>
          )}
        </nav>

        {/* Fields for the selected card */}
        <section aria-label="Edit the selected card" className="min-w-0 flex flex-col gap-3 text-[13px]">
          {sel === "title" && <>
            <h3 className="font-semibold text-[15px]">Title card</h3>
            <Field label="Title" hint={`Default: ${data.defaults.title}`} value={draft.title} max={80} onChange={(v) => set({ title: v })} />
            <Field label="Subtitle" hint={`Default: ${data.defaults.subtitle}`} value={draft.subtitle} max={140} onChange={(v) => set({ subtitle: v })} />
            <Field label="Swipe line" hint="Leave empty to hide it." value={draft.cta} max={24} onChange={(v) => set({ cta: v })} />
          </>}
          {sel === "closing" && <>
            <h3 className="font-semibold text-[15px]">Closing card</h3>
            <Field label="Text" hint={`Default: ${data.defaults.closing_text}`} value={draft.closing_text} max={240} multiline onChange={(v) => set({ closing_text: v })} />
            <Locked items={["Disclaimer (edit it in Content studio → Word list, it applies everywhere)", "Source line"]} />
          </>}
          {c && <>
            <h3 className="font-semibold text-[15px]">{c.kind === "fund" ? "Fund card" : "Holding card"}: {c.entity}</h3>
            {!draft.slides.includes(c.key) && <p className="text-warn">Not in the post. Add it from the list to preview and use it.</p>}
            <Field label="Name shown on the card" hint={`As disclosed: ${c.entity}. A tidier version, e.g. “Jio Platforms”. It must share a word with the disclosed name.`}
              value={draft.cards[c.key]?.name ?? ""} max={80} onChange={(v) => setCard(c.key, { name: v })} />
            {c.kind === "holding" && <HoldingFunds c={c} edit={draft.cards[c.key]} onChange={(u) => setCard(c.key, u)} />}
            <Locked items={c.kind === "fund"
              ? ["Assets managed, now and before", "Each move: % of the fund before → now, ₹ bought / sold, status"]
              : ["% of the fund before → now", "₹ bought / sold at month-end price", "Change in units", "Status (new buy, added…)"]} />
          </>}
          {problems.length > 0 && (
            <div role="alert" className="rounded-md border border-neg/40 bg-neg-soft p-3 text-neg">
              <b>Can’t use these edits yet:</b>
              <ul className="list-disc ml-5 mt-1">{problems.map((p) => <li key={p}>{p}</li>)}</ul>
            </div>
          )}
          <div className="flex flex-wrap items-center gap-2 pt-1">
            <button type="button" className="btn btn-primary" onClick={save} disabled={saving || !dirty}>{saving ? "Saving…" : "Save edits"}</button>
            <button type="button" className="btn" onClick={() => { setDraft(toDraft(data)); setProblems([]); }} disabled={!dirty}>Undo changes</button>
            <button type="button" className="btn ml-auto" onClick={reset}>Back to automatic cards</button>
          </div>
          {savedNote && <p role="status" className="text-pos">{savedNote}</p>}
        </section>

        {/* Live preview */}
        <aside aria-label="Preview" className="flex flex-col gap-2">
          <div className="text-[11px] uppercase tracking-wide text-subtle">Preview · not saved yet{dirty ? "" : " (no changes)"}</div>
          <div className="relative">
            {preview
              // eslint-disable-next-line @next/next/no-img-element
              ? <img src={preview} alt="Preview of the selected card with your edits" className="w-full h-auto rounded-lg border border-line" />
              : <div className="w-full aspect-[4/5] rounded-lg border border-line bg-panel" />}
            {previewBusy && <div className="absolute inset-0 flex items-center justify-center text-[13px] text-muted bg-surface/40" aria-live="polite">Drawing…</div>}
          </div>
          <p className="text-[12px] text-muted">Numbers come from the disclosures and can’t be typed in. Edits are saved for this session in <code>content/edits/</code>; <code>nps annotate publish</code> sends them to GitHub for the morning drafts.</p>
        </aside>
      </div>
    </Shell>
  );
}

function Shell({ children, onClose, closeRef, dirty }: { children: React.ReactNode; onClose: () => void; closeRef: React.RefObject<HTMLButtonElement | null>; dirty?: boolean }) {
  return (
    <div role="dialog" aria-modal="true" aria-label="Edit cards" className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-start justify-center overflow-y-auto p-3 sm:p-6">
      <div className="card w-full max-w-[1280px] p-4 sm:p-5">
        <div className="flex items-center gap-2 mb-4">
          <h2 className="font-semibold text-[16px]">Edit cards</h2>
          {dirty && <span className="text-[12px] text-warn">Unsaved changes</span>}
          <button ref={closeRef} type="button" className="btn ml-auto" onClick={onClose} aria-label="Close the editor">Close ✕</button>
        </div>
        {children}
      </div>
    </div>
  );
}

function ListItem({ label, sub, on, onClick, children }: { label: string; sub?: string; on: boolean; onClick: () => void; children?: React.ReactNode }) {
  return (
    <li className={`flex items-center gap-1 rounded-md px-1 ${on ? "bg-accent-soft" : "hover:bg-panel"}`}>
      <button type="button" onClick={onClick} aria-current={on ? "true" : undefined} className={`flex-1 min-w-0 text-left px-1 py-1.5 truncate ${on ? "text-accent font-medium" : ""}`}>
        {label}{sub && <span className="text-muted font-normal"> · {sub}</span>}
      </button>
      {children}
    </li>
  );
}

function Field({ label, hint, value, max, onChange, multiline }: { label: string; hint?: string; value: string; max: number; onChange: (v: string) => void; multiline?: boolean }) {
  const id = `f-${label.replace(/\W+/g, "-").toLowerCase()}`;
  const common = { id, value, maxLength: max, onChange: (e: { target: { value: string } }) => onChange(e.target.value),
    className: "w-full rounded-md border border-line bg-surface px-2.5 py-1.5 text-[14px]", "aria-describedby": `${id}-hint` };
  return (
    <div>
      <div className="flex items-baseline gap-2 mb-1">
        <label htmlFor={id} className="font-medium">{label}</label>
        <span className="ml-auto text-[11px] text-subtle num">{value.length} / {max}</span>
      </div>
      {multiline ? <textarea rows={3} {...common} /> : <input type="text" {...common} />}
      {hint && <div id={`${id}-hint`} className="text-[12px] text-muted mt-1">{hint}</div>}
    </div>
  );
}

function HoldingFunds({ c, edit, onChange }: { c: Candidate; edit?: Draft["cards"][string]; onChange: (u: Partial<Draft["cards"][string]>) => void }) {
  const headline = edit?.fund ?? c.headline_fund ?? c.funds[0]?.scheme_key;
  const others = (edit?.others ?? c.others).filter((k) => k !== headline);
  const toggle = (k: string) => {
    const next = others.includes(k) ? others.filter((x) => x !== k) : [...others, k];
    if (next.length <= 3) onChange({ others: next });
  };
  return (
    <>
      <div>
        <label htmlFor={`hf-${c.key}`} className="font-medium block mb-1">Headline fund</label>
        <select id={`hf-${c.key}`} value={headline ?? ""} onChange={(e) => onChange({ fund: e.target.value, others: others.filter((k) => k !== e.target.value) })}
          className="w-full rounded-md border border-line bg-surface px-2 py-1.5 text-[14px]">
          {c.funds.map((f) => <option key={f.scheme_key} value={f.scheme_key}>{f.fund} · {STATUS[f.status] ?? f.status}</option>)}
        </select>
        <div className="text-[12px] text-muted mt-1">The big numbers on the card are this fund’s.</div>
      </div>
      {c.funds.length > 1 && (
        <fieldset>
          <legend className="font-medium mb-1">Other funds listed (up to 3)</legend>
          <ul className="flex flex-col gap-1 max-h-48 overflow-auto pr-1">
            {c.funds.filter((f) => f.scheme_key !== headline).map((f) => (
              <li key={f.scheme_key}>
                <label className="flex items-center gap-2">
                  <input type="checkbox" checked={others.includes(f.scheme_key)} onChange={() => toggle(f.scheme_key)}
                    disabled={!others.includes(f.scheme_key) && others.length >= 3} />
                  <span className="truncate">{f.fund}</span><span className="text-muted shrink-0">· {STATUS[f.status] ?? f.status}</span>
                </label>
              </li>
            ))}
          </ul>
        </fieldset>
      )}
    </>
  );
}

function Locked({ items }: { items: string[] }) {
  return (
    <div className="rounded-md border border-line bg-panel/60 p-3">
      <div className="font-medium mb-1">🔒 Locked: from the fund disclosures</div>
      <ul className="list-disc ml-5 text-muted">{items.map((i) => <li key={i}>{i}</li>)}</ul>
    </div>
  );
}
