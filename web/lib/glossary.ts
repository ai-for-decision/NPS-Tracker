/**
 * Plain-language definitions shown in ⓘ tips and "How to read this" panels.
 * They mirror the code's definitions (nps/compute/*.py, DECISIONS.md) — change both together.
 */
export const G = {
  flow: {
    title: "Flow ₹ (money traded)",
    body: "Change in shares × this month's price. It is the money the fund actually spent buying (+) or received selling (−). Price moves are excluded, so a stock that simply went up shows zero flow.",
  },
  absFlow: {
    title: "Sorted by size of trade",
    body: "Ranks holdings by how much money changed hands, ignoring direction, so the biggest buys and the biggest sells both rise to the top. Click Flow ₹ again for biggest buys first, and again for biggest sells first.",
  },
  priceEffect: {
    title: "Price effect",
    body: "Last month's shares × the change in price. Flow ₹ + price effect = the change in the holding's value, exactly.",
  },
  activeDw: {
    title: "Active Δ weight (pp)",
    body: "How much of the change in weight came from the manager's trading rather than from the market. We first grow last month's weight by the stock's return relative to the fund's return (the 'passive' weight); active Δw = this month's weight − passive weight, in percentage points.",
  },
  drift: {
    title: "Price drift",
    body: "The part of a weight change explained purely by the stock moving more or less than the fund. Drift + trading = total change in weight.",
  },
  weight: {
    title: "Weight (% of AUM)",
    body: "Holding value ÷ the fund's total assets (the file's GRAND TOTAL). Funds' own disclosed weights are kept for checks.",
  },
  status: {
    title: "Status",
    body: "NEW: not held last month (nor earlier). REENTRY: held before, not last month. ADD / TRIM: shares up / down by 5% or more. HOLD: shares changed less than 5%. EXIT: sold out. NA: no comparison possible, either a cash-like line without a share count or the fund's previous month is not loaded (so we cannot say whether it is new). 'NEW (from negligible)': last month's position was under 0.05% of AUM or under 1% of today's shares, so a % change would mislead.",
  },
  monthsHeld: { title: "Months held", body: "Consecutive loaded months, ending this month, in which the fund held the stock." },
  overlap: {
    title: "Overlap",
    body: "For every security both funds hold, take the smaller of the two weights, and add them up. 100% = identical portfolios; 0% = nothing in common. Cash, TREPS and other cash-like lines are left out.",
  },
  hhi: {
    title: "Concentration (HHI)",
    body: "Sum of squared weights (in %). An equal-weight fund of 100 stocks scores 100; a fund with one stock scores 10,000. Higher = more concentrated.",
  },
  top10: { title: "Top-10 weight", body: "Share of the fund held in its ten largest securities." },
  cash: { title: "Cash & TREPS", body: "Weight of cash, TREPS (overnight lending), net current assets and other cash-like lines." },
  turnover: {
    title: "Turnover (month)",
    body: "The smaller of the month's total buys and total sells, ÷ average AUM. Measures trading activity for this month only (not annualised).",
  },
  capMix: {
    title: "Market-cap mix",
    body: "Equity split into large (top 100 by market cap), mid (101–250) and small (rest) using AMFI's official half-yearly list in force that month.",
  },
  returns: {
    title: "Returns",
    body: "Up to 1 year: simple % change. Longer periods: annualised (CAGR) on actual days, the same convention NPS Trust uses. Since inception starts at NPS Trust's published inception date.",
  },
  link: {
    title: "† joined history",
    body: "This plan launched on 1 Apr 2026; returns that reach further back use the original plan's history, exactly as NPS Trust publishes it.",
  },
  rank: { title: "Rank", body: "Position within the same NPS Trust category (e.g. all 'Scheme E – Tier I POP' plans) for the chosen period. ▲/▼ = change vs one month earlier." },
  msf: {
    title: "MSF category",
    body: "Our grouping of NPS Trust's published equity band: Equity-oriented (min equity ≥ 80%), Debt-oriented (max ≤ 25%), Flexible (0–100%), Hybrid (the rest).",
  },
  navReturn: {
    title: "Fund NAV return (month)",
    body: "How much the fund's unit value (NAV) moved between the two month-end statement dates. It is the market's effect on investors' money, before any new money comes in or goes out.",
  },
  aumChange: {
    title: "AUM change",
    body: "Change in the fund's total assets vs the previous month. Roughly = NAV return + net new money from subscribers. If AUM grew faster than NAV, money came in; slower, money went out.",
  },
  category: {
    title: "Categories",
    body: "Equity · REITs & InvITs · Equity ETFs & funds · Gold & silver ETFs (name contains gold/silver) · Liquid & overnight funds · Cash, TREPS & net current assets. Each category shows its subtotal; click a category row to collapse it.",
  },
  caret: {
    title: "▲ ▼ carets",
    body: "Green ▲ = more shares than in the previous month shown; red ▼ = fewer. No caret = unchanged. Hover a caret for the % change.",
  },
  likeForLike: {
    title: "Like-for-like total",
    body: "Adds up only the funds loaded in every month shown, so the month-to-month change is real buying or selling, not a fund's file appearing or missing. The plain total adds every fund loaded that month.",
  },
  lookthrough: {
    title: "Look-through exposure",
    body: "Your amount in each scheme × that scheme's weight in the company, added across schemes. Amounts are held fixed across months, so changes show what the fund managers did, not new money from you.",
  },
  overlapWarn: {
    title: "Overlap between your schemes",
    body: "When two of your schemes overlap by more than 50%, much of the money is buying the same companies twice, which adds little diversification.",
  },
  sector: {
    title: "Sector (Nifty)",
    body: "Each stock gets one sector, named after the Nifty sector index that covers it. 'in Nifty Bank' means it is a constituent: it appears in the month-end holdings of an ETF or index fund that tracks that index (NSE does not let automated tools download its lists, and SEBI makes these funds publish full holdings). Otherwise the sector comes from SEBI's uniform industry in mutual-fund disclosures, e.g. 'Diversified FMCG' goes to Nifty FMCG. Capital goods, construction, telecom and a few others have no Nifty sector index, so they keep a plain name. Nifty PSU Bank and Private Bank roll up into Nifty Bank.",
  },
  sameMonth: {
    title: "Same month only",
    body: "Funds are only compared for a month in which every selected fund has published, so nobody is compared against an older portfolio.",
  },
} as const;

export type GlossaryKey = keyof typeof G;
