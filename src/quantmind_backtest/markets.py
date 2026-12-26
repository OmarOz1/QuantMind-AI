"""Market conventions: currency, trading week, annualization and default costs.

Trading weeks: US exchanges trade Monday-Friday; the Egyptian Exchange (EGX)
trades Sunday-Thursday (Cairo time). Public holidays are NOT modelled; the
backtester only uses dates present in the data and never invents sessions.

Default costs are deliberately conservative placeholders, not quotes. EGX
all-in brokerage, exchange, clearing and regulator fees, and any stamp duty,
vary by broker and change over time; enter your own broker's schedule with
the CLI cost flags before trusting a result.
"""

from __future__ import annotations

from dataclasses import dataclass

from .costs import CostModel


@dataclass(frozen=True)
class Market:
    code: str
    name: str
    currency: str
    weekend_days: tuple[int, ...]        # Python weekday numbers: Mon=0 ... Sun=6
    sessions_per_year: int               # annualization assumption
    default_costs: CostModel
    fractional_shares: bool = False
    notes: str = ""

    def is_weekend(self, weekday: int) -> bool:
        return weekday in self.weekend_days


US = Market(
    code="US",
    name="US equities (NYSE/NASDAQ)",
    currency="USD",
    weekend_days=(5, 6),
    sessions_per_year=252,
    default_costs=CostModel(commission_bps=0.5, min_commission=0.0, spread_bps=2.0, slippage_bps=3.0),
    notes="Large-cap liquid names. Spread and slippage widen sharply for small caps and at the open.",
)

EGX = Market(
    code="EGX",
    name="Egyptian Exchange",
    currency="EGP",
    weekend_days=(4, 5),                 # Friday, Saturday
    sessions_per_year=245,               # ~5 days x 52 weeks minus public holidays (assumption)
    default_costs=CostModel(commission_bps=20.0, min_commission=0.0, spread_bps=20.0, slippage_bps=15.0, sell_tax_bps=5.0),
    notes="Placeholder all-in fees; replace with your broker's schedule. Liquidity outside EGX30 names can be thin; "
          "price-limit and suspension rules are not modelled. Returns are in EGP and ignore currency moves vs USD.",
)

MARKETS: dict[str, Market] = {m.code: m for m in (US, EGX)}


def get_market(code: str) -> Market:
    try:
        return MARKETS[code.strip().upper()]
    except KeyError as exc:
        raise ValueError(f"Unknown market {code!r}; choose one of {', '.join(MARKETS)}") from exc
