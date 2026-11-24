/** One order and one colour per mix bucket, shared by every page that shows a portfolio mix. */
export const MIX_ORDER = ["Large Cap", "Mid Cap", "Small Cap", "Not in AMFI list", "REIT / InvIT", "Equity ETFs & funds",
  "Gold & silver ETFs", "Liquid & overnight funds", "Cash & TREPS"];
export const MIX_COLOR: Record<string, string> = {
  "Large Cap": "#2b59c3", "Mid Cap": "#2f9e6f", "Small Cap": "#e0a030", "Not in AMFI list": "#8e6cc9",
  "REIT / InvIT": "#1aa1a6", "Equity ETFs & funds": "#5b7bd6", "Gold & silver ETFs": "#c9a227",
  "Liquid & overnight funds": "#9aa6b6", "Cash & TREPS": "#c3cad4",
};
