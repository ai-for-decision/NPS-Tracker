"use client";

import { ReactNode, createContext, useContext, useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { NumMode } from "@/lib/money";

interface AppState { mode: NumMode; setMode: (m: NumMode) => void; dark: boolean; dataAsOf: string | null }
const Ctx = createContext<AppState>({ mode: "in", setMode: () => {}, dark: false, dataAsOf: null });
export const useApp = () => useContext(Ctx);

const LINKS = [
  { href: "/", label: "Screener" },
  { href: "/tracker", label: "Holdings tracker" },
  { href: "/moves", label: "Biggest moves" },
  { href: "/analytics", label: "Overlap & metrics" },
  { href: "/company", label: "Company holders" },
  { href: "/portfolio", label: "My portfolio" },
  { href: "/scorecard", label: "Fund scorecard" },
  { href: "/content", label: "Content studio" },
];

export function AppShell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const [mode, setModeState] = useState<NumMode>("in");
  const [dark, setDark] = useState(false);
  const [meta, setMeta] = useState<{ data_as_of: string | null; open_quarantine: number } | null>(null);
  useEffect(() => {
    try { const v = localStorage.getItem("numMode"); if (v === "in" || v === "intl") setModeState(v); } catch {}
    setDark(document.documentElement.classList.contains("dark"));
    fetch("/api/meta").then((r) => r.json()).then(setMeta).catch(() => {});
  }, []);
  const setMode = (m: NumMode) => { setModeState(m); try { localStorage.setItem("numMode", m); } catch {} };
  const toggleTheme = () => {
    const d = !dark;
    document.documentElement.classList.toggle("dark", d);
    try { localStorage.setItem("theme", d ? "dark" : "light"); } catch {}
    setDark(d);
  };
  const asOf = meta?.data_as_of ? new Date(meta.data_as_of + "T00:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : null;
  return (
    <Ctx.Provider value={{ mode, setMode, dark, dataAsOf: meta?.data_as_of ?? null }}>
      <div className="min-h-screen flex flex-col">
        <header className="sticky top-0 z-40 bg-surface/95 backdrop-blur border-b border-line">
          <div className="flex items-center gap-6 px-5 h-12">
            <Link href="/" className="flex items-center gap-2 font-semibold tracking-tight shrink-0">
              <span className="w-6 h-6 rounded-md bg-accent text-accent-fg inline-flex items-center justify-center text-[11px] font-bold">N</span>
              NPS Tracker
            </Link>
            <nav className="flex items-center gap-1 overflow-x-auto" aria-label="Main">
              {LINKS.map((l) => {
                const on = l.href === "/" ? path === "/" : path.startsWith(l.href);
                return (
                  <Link key={l.href} href={l.href} aria-current={on ? "page" : undefined}
                    className={`px-2.5 h-8 inline-flex items-center rounded-md text-[13px] whitespace-nowrap ${on ? "bg-accent-soft text-accent font-medium" : "text-muted hover:text-fg hover:bg-panel"}`}>
                    {l.label}
                  </Link>
                );
              })}
            </nav>
            <div className="ml-auto flex items-center gap-3 text-[12px] text-muted shrink-0">
              {asOf && <span className="hidden md:inline">Data as of <b className="text-fg font-medium">{asOf}</b></span>}
              {meta && meta.open_quarantine > 0 && <span className="text-neg">{meta.open_quarantine} quarantined</span>}
              <div role="group" aria-label="Number format" className="inline-flex h-7 rounded-md border border-line bg-panel p-0.5">
                {(["in", "intl"] as const).map((m) => (
                  <button key={m} onClick={() => setMode(m)} aria-pressed={mode === m}
                    className={`px-2 rounded text-[12px] ${mode === m ? "bg-surface text-fg shadow-sm" : "text-muted"}`}>{m === "in" ? "L / Cr" : "M / B"}</button>
                ))}
              </div>
              <button onClick={toggleTheme} aria-label={dark ? "Switch to light theme" : "Switch to dark theme"}
                className="w-7 h-7 rounded-md border border-line hover:bg-panel inline-flex items-center justify-center">{dark ? "☀" : "☾"}</button>
            </div>
          </div>
        </header>
        <main className="flex-1 min-w-0 px-5 py-5">{children}</main>
      </div>
    </Ctx.Provider>
  );
}
