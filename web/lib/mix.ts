/** One order and one colour per mix bucket, shared by every page that shows a portfolio mix. */
export const MIX_ORDER = ["Large Cap", "Mid Cap", "Small Cap", "Not in AMFI list", "Foreign equity & funds", "Derivatives",
  "REIT / InvIT", "Equity ETFs & funds", "Gold & silver ETFs", "Gold & silver (commodity)", "Government securities", "Corporate debt & money market",
  "Liquid & overnight funds", "Cash & TREPS"];
export const MIX_COLOR: Record<string, string> = {
  "Large Cap": "#2b59c3", "Mid Cap": "#2f9e6f", "Small Cap": "#e0a030", "Not in AMFI list": "#8e6cc9",
  "REIT / InvIT": "#1aa1a6", "Equity ETFs & funds": "#5b7bd6", "Gold & silver ETFs": "#c9a227",
  "Liquid & overnight funds": "#9aa6b6", "Cash & TREPS": "#c3cad4", "Foreign equity & funds": "#d0607a",
  "Derivatives": "#7a7f8c", "Gold & silver (commodity)": "#b8952a", "Government securities": "#4f8f8a", "Corporate debt & money market": "#a07850",
};
