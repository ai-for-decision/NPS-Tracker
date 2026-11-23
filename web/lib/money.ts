"use client";

import { useEffect, useState } from "react";

export type NumMode = "in" | "intl";

/** Per-viewer preference: Indian (lakh/crore) or international (K/M/B). */
export function useNumMode(): [NumMode, (m: NumMode) => void] {
  const [mode, setMode] = useState<NumMode>("in");
  useEffect(() => {
    try { const v = localStorage.getItem("numMode"); if (v === "in" || v === "intl") setMode(v); } catch {}
  }, []);
  const set = (m: NumMode) => { setMode(m); try { localStorage.setItem("numMode", m); } catch {} };
  return [mode, set];
}

/** ₹ amount, compact: ₹12.34 Cr / ₹5.6 L (Indian) or ₹1.23B / ₹45.6M (international). */
export function rupees(v: number | null | undefined, mode: NumMode, signed = false): string {
  if (v === null || v === undefined) return "—";
  const sign = v < 0 ? "−" : signed && v > 0 ? "+" : "";
  const a = Math.abs(v);
  let s: string;
  if (mode === "in") {
    if (a >= 1e7) s = `${(a / 1e7).toFixed(2)} Cr`;
    else if (a >= 1e5) s = `${(a / 1e5).toFixed(2)} L`;
    else s = a.toLocaleString("en-IN", { maximumFractionDigits: 0 });
  } else {
    if (a >= 1e9) s = `${(a / 1e9).toFixed(2)}B`;
    else if (a >= 1e6) s = `${(a / 1e6).toFixed(2)}M`;
    else if (a >= 1e3) s = `${(a / 1e3).toFixed(1)}K`;
    else s = a.toFixed(0);
  }
  return `${sign}₹${s}`;
}

/** Share counts: full digits in the chosen grouping. */
export function count(v: number | null | undefined, mode: NumMode, signed = false): string {
  if (v === null || v === undefined) return "—";
  const sign = v < 0 ? "−" : signed && v > 0 ? "+" : "";
  const digits = Number.isInteger(v) ? 0 : 3;
  return sign + Math.abs(v).toLocaleString(mode === "in" ? "en-IN" : "en-US", { maximumFractionDigits: digits });
}

export function pp(v: number | null | undefined, dp = 2, signed = true): string {
  if (v === null || v === undefined) return "—";
  return `${signed && v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(dp)}`;
}

export function monthLabel(iso: string): string {
  const d = new Date(iso + "T00:00:00");
  return d.toLocaleDateString("en-IN", { month: "short", year: "2-digit" });
}
