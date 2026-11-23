export function pct(v: number | null | undefined, dp = 2): string {
  if (v === null || v === undefined) return "—";
  return `${v > 0 ? "+" : ""}${v.toFixed(dp)}%`;
}

/** Show a server-rounded return string, e.g. "7.25" -> "+7.25%". Never re-rounds. */
export function pctText(s: string | null | undefined): string {
  if (s === null || s === undefined) return "—";
  return `${s.startsWith("-") || Number(s) === 0 ? "" : "+"}${s}%`;
}

export function nav(v: number): string {
  return v.toLocaleString("en-IN", { minimumFractionDigits: 4, maximumFractionDigits: 4 });
}

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso + "T00:00:00");
  return d.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

export const SECTOR_LABEL: Record<string, string> = {
  "government-sector": "Government",
  "non-government-sector": "Non-government",
  "mutual-fund": "Mutual fund (demo)",
};

export const ASSET_LABEL: Record<string, string> = { E: "Equity (E)", C: "Corporate debt (C)", G: "Govt securities (G)", A: "Alternative (A)" };
