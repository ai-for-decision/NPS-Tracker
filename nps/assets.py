"""Asset classes a person can hold, in one registry. The X-ray, saved portfolios, watchlists and the web app all
read this list, so adding an asset class (crypto, gold...) is one entry here plus, when data arrives, a provider.

How each class is looked through:
- "fund":     its own disclosed holdings, month by month (NPS schemes, mutual funds). Same-month rule applies.
- "direct":   it IS one security (a share you hold yourself): 100% that instrument, any month.
- "planned":  accepted in saved portfolios and watchlists, shown in the X-ray as "not included yet" with the reason.
              Never estimated (CLAUDE.md rule 2). Becomes "direct" when a data source is added.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from decimal import Decimal, InvalidOperation

FUND, DIRECT, PLANNED = "fund", "direct", "planned"


@dataclass(frozen=True)
class AssetClass:
    key: str
    label: str
    how: str            # fund | direct | planned
    key_hint: str       # what identifies one holding of this class
    note: str = ""

    @property
    def available(self) -> bool:
        return self.how != PLANNED


REGISTRY: dict[str, AssetClass] = {a.key: a for a in [
    AssetClass("nps", "NPS scheme", FUND, "scheme key, e.g. PFM010:SCHEME E - TIER I"),
    AssetClass("mf", "Mutual fund", FUND, "scheme key, e.g. MFDSP:Flexi Cap Fund"),
    AssetClass("stock", "Stock you hold directly", DIRECT, "instrument id from company search"),
    AssetClass("crypto", "Crypto", PLANNED, "coin symbol, e.g. BTC",
               "No crypto price source is connected yet, so crypto is listed but not included in the X-ray."),
    AssetClass("gold", "Gold (physical, SGB, digital)", PLANNED, "a name, e.g. SGB 2031",
               "Gold isn't included in the X-ray yet."),
    AssetClass("deposit", "Bank deposit / cash", PLANNED, "a name, e.g. SBI FD",
               "Deposits aren't included in the X-ray yet."),
]}

MAX_ITEMS = 60
MAX_AMOUNT = Decimal("1e13")  # ₹10 lakh crore: anything bigger is a typing mistake


def asset_of_scheme(scheme_key: str) -> str:
    return "mf" if scheme_key.startswith("MF") else "nps"


def public_list() -> list[dict]:
    return [{**asdict(a), "available": a.available} for a in REGISTRY.values()]


class ItemError(ValueError):
    pass


def normalise_item(raw: dict) -> dict:
    """One portfolio line -> {"asset", "key", "amount"} (amount a plain decimal string). Accepts the older
    {"scheme", "amount"} shape so portfolios saved before asset classes existed still open."""
    if not isinstance(raw, dict):
        raise ItemError("each item must be an object")
    key = str(raw.get("key") or raw.get("scheme") or "").strip()
    asset = str(raw.get("asset") or (asset_of_scheme(key) if raw.get("scheme") else "")).strip()
    if asset not in REGISTRY:
        raise ItemError(f"unknown asset class {asset!r}; known: {', '.join(REGISTRY)}")
    if not key or len(key) > 120:
        raise ItemError("every item needs a key (which fund, share or coin)")
    try:
        amount = Decimal(str(raw.get("amount")))
    except (InvalidOperation, ValueError):
        raise ItemError(f"amount must be a number, got {raw.get('amount')!r}") from None
    if not amount.is_finite() or amount <= 0 or amount > MAX_AMOUNT:
        raise ItemError("every amount must be a positive number")
    return {"asset": asset, "key": key, "amount": format(amount.normalize(), "f")}


def normalise_items(items) -> list[dict]:
    if not isinstance(items, list) or not items:
        raise ItemError("add at least one item")
    if len(items) > MAX_ITEMS:
        raise ItemError(f"at most {MAX_ITEMS} items")
    return [normalise_item(i) for i in items]
