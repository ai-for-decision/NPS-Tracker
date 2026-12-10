"use client";

import { useEffect, useState } from "react";

export interface BrandData { channel_name: string; handle: string; accent: string | null; has_logo: boolean; version: string }

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, { ...init, headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) } });
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try { const j = await r.json(); if (typeof j.detail === "string") msg = j.detail; } catch {}
    throw new Error(msg);
  }
  return r.json();
}

/** Channel name, @handle, accent colour and logo: set once, used by every style and size. */
export function BrandKit({ brand, accentNote, onChange }: { brand: BrandData | null; accentNote: string | null; onChange: (b: BrandData) => void }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [handle, setHandle] = useState("");
  const [accent, setAccent] = useState<string>("");
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!brand) return;
    setName(brand.channel_name); setHandle(brand.handle); setAccent(brand.accent ?? "");
  }, [brand]);
  if (!brand) return null;

  const dirty = name !== brand.channel_name || handle !== brand.handle || (accent || null) !== brand.accent;
  const save = async () => {
    setBusy(true); setErr(null); setNote(null);
    try { onChange(await call<BrandData>("/api/annotate/brand", { method: "PUT", body: JSON.stringify({ channel_name: name, handle, accent: accent || null }) })); setNote("Saved."); }
    catch (e) { setErr(String((e as Error).message)); }
    finally { setBusy(false); }
  };
  const upload = async (f: File | undefined) => {
    if (!f) return;
    setErr(null); setNote(null);
    if (f.size > 2_000_000) { setErr("Logo: at most 2 MB."); return; }
    const data_url = await new Promise<string>((res, rej) => { const r = new FileReader(); r.onload = () => res(String(r.result)); r.onerror = rej; r.readAsDataURL(f); });
    try { onChange(await call<BrandData>("/api/annotate/brand/logo", { method: "PUT", body: JSON.stringify({ data_url }) })); setNote("Logo saved."); }
    catch (e) { setErr(String((e as Error).message)); }
  };
  const removeLogo = async () => { onChange(await call<BrandData>("/api/annotate/brand/logo", { method: "DELETE" })); setNote("Logo removed."); };

  return (
    <section className="card mb-4" aria-label="Brand kit">
      <div className="flex flex-wrap items-center gap-3 px-4 py-3">
        {brand.has_logo
          // eslint-disable-next-line @next/next/no-img-element
          ? <img src={`/api/annotate/brand/logo.png?v=${encodeURIComponent(brand.version)}`} alt="Your logo" className="h-8 w-auto max-w-24 object-contain" />
          : <span className="h-8 w-8 rounded-md bg-panel border border-line inline-flex items-center justify-center text-[11px] text-muted" aria-hidden="true">logo</span>}
        <div className="min-w-0">
          <div className="font-semibold text-[14px] truncate">{brand.channel_name}</div>
          <div className="text-[12px] text-muted">{brand.handle || "No @handle yet"}{brand.accent && <> · accent <span className="inline-block w-3 h-3 rounded-full align-[-2px] border border-line" style={{ background: brand.accent }} /> {brand.accent}</>}</div>
        </div>
        <button type="button" className="btn ml-auto" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Close brand kit" : "Edit brand kit"}</button>
      </div>
      {open && (
        <div className="border-t border-line px-4 py-4 grid gap-4 md:grid-cols-2 text-[13px]">
          <div className="flex flex-col gap-3">
            <label className="flex flex-col gap-1"><span className="font-medium">Channel name</span>
              <input value={name} maxLength={80} onChange={(e) => setName(e.target.value)} className="rounded-md border border-line bg-surface px-2.5 py-1.5 text-[14px]" />
              <span className="text-[12px] text-muted">Top of every card and the closing card.</span></label>
            <label className="flex flex-col gap-1"><span className="font-medium">Instagram / Threads handle</span>
              <input value={handle} maxLength={31} placeholder="@yourchannel" onChange={(e) => setHandle(e.target.value)} className="rounded-md border border-line bg-surface px-2.5 py-1.5 text-[14px]" />
              <span className="text-[12px] text-muted">Shown next to the page number and as “Follow @…” on the closing card. Leave empty to hide.</span></label>
          </div>
          <div className="flex flex-col gap-3">
            <div className="flex flex-col gap-1"><span className="font-medium" id="accent-label">Accent colour</span>
              <div className="flex items-center gap-2">
                <input type="color" aria-labelledby="accent-label" value={accent || "#F2B705"} onChange={(e) => setAccent(e.target.value.toUpperCase())} className="h-8 w-10 rounded border border-line bg-surface" />
                <input value={accent} placeholder="Each style's own" maxLength={7} onChange={(e) => setAccent(e.target.value)} aria-label="Accent colour as hex"
                  className="w-32 rounded-md border border-line bg-surface px-2 py-1.5 font-mono text-[13px]" />
                {accent && <button type="button" className="btn h-8" onClick={() => setAccent("")}>Use each style’s own</button>}
              </div>
              <span className="text-[12px] text-muted">Used for the channel name, “Swipe” and the closing headline in every style.{accentNote && <> {accentNote}</>}</span>
            </div>
            <div className="flex flex-col gap-1"><span className="font-medium">Logo</span>
              <div className="flex items-center gap-2">
                <label className="btn cursor-pointer">Choose image…
                  <input type="file" accept="image/png,image/jpeg,image/webp" className="sr-only" onChange={(e) => upload(e.target.files?.[0])} /></label>
                {brand.has_logo && <button type="button" className="btn" onClick={removeLogo}>Remove logo</button>}
              </div>
              <span className="text-[12px] text-muted">PNG with a transparent background works best on every style. Shown small, left of the channel name.</span>
            </div>
          </div>
          <div className="md:col-span-2 flex flex-wrap items-center gap-2">
            <button type="button" className="btn btn-primary" disabled={!dirty || busy} onClick={save}>{busy ? "Saving…" : "Save brand kit"}</button>
            {err && <span role="alert" className="text-neg">{err}</span>}
            {note && <span role="status" className="text-pos">{note}</span>}
            <span className="ml-auto text-[12px] text-muted">Saved in <code>content/brand.yaml</code>; <code>nps annotate publish</code> sends it to GitHub for the morning drafts.</span>
          </div>
        </div>
      )}
    </section>
  );
}
