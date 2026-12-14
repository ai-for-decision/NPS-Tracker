"use client";

import "@/lib/hosted/install";
import { ReactNode, createContext, useContext, useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { NumMode } from "@/lib/money";
import { atLeast, signOut, type Me, type Role } from "@/lib/me";
import { HOSTED } from "@/lib/base";
import { SignInLink } from "@/components/SignIn";
import { Menu } from "@/components/ui";

interface AppState { mode: NumMode; setMode: (m: NumMode) => void; dark: boolean; dataAsOf: string | null; me: Me | null }
const Ctx = createContext<AppState>({ mode: "in", setMode: () => {}, dark: false, dataAsOf: null, me: null });
export const useApp = () => useContext(Ctx);

const LINKS: { href: string; label: string; role?: Role; macOnly?: boolean }[] = [
  { href: "/", label: "Screener" },
  { href: "/tracker", label: "Holdings tracker" },
  { href: "/moves", label: "Biggest moves" },
  { href: "/analytics", label: "Overlap & metrics" },
  { href: "/company", label: "Company holders" },
  { href: "/portfolio", label: "Portfolio X-ray" },
  { href: "/scorecard", label: "Fund scorecard" },
  { href: "/content", label: "Content studio", role: "admin", macOnly: true },
  { href: "/admin", label: "Admin", role: "editor" },
];

export function AppShell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const [mode, setModeState] = useState<NumMode>("in");
  const [dark, setDark] = useState(false);
  const [meta, setMeta] = useState<{ data_as_of: string | null; open_quarantine: number } | null>(null);
  const [me, setMe] = useState<Me | null>(null);
  useEffect(() => {
    try { const v = localStorage.getItem("numMode"); if (v === "in" || v === "intl") setModeState(v); } catch {}
    setDark(document.documentElement.classList.contains("dark"));
    fetch("/api/meta").then((r) => r.json()).then(setMeta).catch(() => {});
    fetch("/api/me").then((r) => r.json()).then(setMe).catch(() => {});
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
    <Ctx.Provider value={{ mode, setMode, dark, dataAsOf: meta?.data_as_of ?? null, me }}>
      <div className="min-h-screen flex flex-col">
        <header className="sticky top-0 z-40 bg-surface/95 backdrop-blur border-b border-line">
          <div className="flex items-center gap-6 px-5 h-12">
            <Link href="/" className="flex items-center gap-2 font-semibold tracking-tight shrink-0">
              <span className="w-6 h-6 rounded-md bg-accent text-accent-fg inline-flex items-center justify-center text-[11px] font-bold">N</span>
              NPS Tracker
            </Link>
            <nav className="flex items-center gap-1 overflow-x-auto" aria-label="Main">
              {LINKS.filter((l) => (!l.role || atLeast(me, l.role)) && !(HOSTED && l.macOnly)).map((l) => {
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
              {!HOSTED && meta && meta.open_quarantine > 0 && atLeast(me, "editor") && <Link href="/admin?tab=files" className="text-neg">{meta.open_quarantine} held back</Link>}
              <div role="group" aria-label="Number format" className="inline-flex h-7 rounded-md border border-line bg-panel p-0.5">
                {(["in", "intl"] as const).map((m) => (
                  <button key={m} onClick={() => setMode(m)} aria-pressed={mode === m}
                    className={`px-2 rounded text-[12px] ${mode === m ? "bg-surface text-fg shadow-sm" : "text-muted"}`}>{m === "in" ? "L / Cr" : "M / B"}</button>
                ))}
              </div>
              <button onClick={toggleTheme} aria-label={dark ? "Switch to light theme" : "Switch to dark theme"}
                className="w-7 h-7 rounded-md border border-line hover:bg-panel inline-flex items-center justify-center">{dark ? "☀" : "☾"}</button>
              {me?.mode === "google" && (me.user ? (
                <Menu label="Your account" align="end" width="w-60" button={() => (
                  <button className="inline-flex items-center gap-1.5 h-7 pl-0.5 pr-2 rounded-full border border-line hover:bg-panel text-fg" data-testid="account-button">
                    {me.user!.picture ? <img src={me.user!.picture} alt="" referrerPolicy="no-referrer" className="w-6 h-6 rounded-full" />
                      : <span className="w-6 h-6 rounded-full bg-accent text-accent-fg inline-flex items-center justify-center text-[11px] font-bold">{me.user!.name.slice(0, 1).toUpperCase()}</span>}
                    <span className="max-w-[9rem] truncate">{me.user!.name.split(" ")[0]}</span>
                  </button>)}>
                  <div className="px-2 py-1.5 text-[12px]"><div className="font-medium text-fg truncate">{me.user.name}</div><div className="text-muted truncate">{me.user.email}</div>
                    {me.user.role !== "member" && <div className="text-accent mt-0.5">{me.user.role}</div>}</div>
                  <Link href="/account" className="block px-2 py-1.5 rounded hover:bg-panel text-fg text-[13px]">Your data &amp; privacy</Link>
                  <button onClick={signOut} className="w-full text-left px-2 py-1.5 rounded hover:bg-panel text-fg text-[13px]">Sign out</button>
                </Menu>
              ) : (
                <SignInLink next={path} className="btn btn-primary h-7 text-[12px]" data-testid="sign-in">Sign in with Google</SignInLink>
              ))}
            </div>
          </div>
        </header>
        <main className="flex-1 min-w-0 px-5 py-5">{children}</main>
        {me?.mode === "google" && (
          <footer className="px-5 py-3 border-t border-line text-[12px] text-muted flex flex-wrap gap-x-4 gap-y-1">
            <span>Numbers come from the funds&apos; own published portfolios and NPS Trust. Not investment advice.</span>
            <Link href="/privacy" className="hover:text-fg underline">Privacy</Link>
          </footer>
        )}
      </div>
    </Ctx.Provider>
  );
}
