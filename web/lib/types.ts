export const PERIODS = ["1D", "1W", "1M", "3M", "6M", "YTD", "1Y", "3Y", "5Y", "7Y", "10Y", "SI"] as const;
export type Period = (typeof PERIODS)[number];

export interface Ret {
  ret: number | null; // for sorting only
  ret_2dp: string | null; // what is shown: rounded once, on the server
  rank: number | null;
  rank_of: number | null;
  rank_change: number | null;
  start_date: string | null;
  method: "abs" | "cagr" | null;
  uses_link: boolean;
  note: string | null;
}

export interface Row {
  code: string;
  pfm_id: string;
  pf: string;
  pf_name: string;
  scheme_key: string;
  family: string;
  family_group: string;
  asset_class: string | null;
  tier: string | null;
  plan: string;
  sector: string | null;
  label: string;
  name: string;
  classified: boolean;
  nav: number;
  nav_date: string;
  link: { predecessor: string; date: string } | null;
  returns: Partial<Record<Period, Ret>>;
  spark: number[];
  msf: { category: string; equity_band: string; fixed_income_band: string; aum: string; as_on: string } | null;
}

export interface ScreenerData {
  as_of: string | null;
  rank_change_vs: string | null;
  rows: Row[];
}

export interface Meta {
  data_as_of: string | null;
  last_run: { job: string; finished_at: string; status: string } | null;
  open_quarantine: number;
  nav_conflicts: number;
}
