"""Transaction-cost model applied to every simulated fill.

All rates are in basis points (1 bp = 0.01%). Defaults per market live in
markets.py and are placeholder assumptions: replace them with your broker's
actual fee schedule before reading anything into a result.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace


@dataclass(frozen=True)
class CostModel:
    commission_bps: float = 0.0      # broker + exchange + clearing fees, % of traded value
    min_commission: float = 0.0      # minimum fee per order, in account currency
    spread_bps: float = 0.0          # full bid-ask spread; each fill pays half
    slippage_bps: float = 0.0        # extra adverse price move per fill
    sell_tax_bps: float = 0.0        # stamp duty / transaction tax charged on sells

    def __post_init__(self) -> None:
        for name, value in asdict(self).items():
            if value < 0:
                raise ValueError(f"{name} must be non-negative")

    def fill_price(self, side: str, reference: float) -> float:
        """Price actually paid (buy) or received (sell) after spread and slippage."""
        adverse = (self.spread_bps / 2 + self.slippage_bps) / 10_000
        if side == "buy":
            return reference * (1 + adverse)
        if side == "sell":
            return reference * (1 - adverse)
        raise ValueError("side must be 'buy' or 'sell'")

    def fees(self, side: str, notional: float) -> float:
        """Commission plus any sell-side tax for one order of the given value."""
        if notional <= 0:
            return 0.0
        fee = max(self.min_commission, notional * self.commission_bps / 10_000)
        if side == "sell":
            fee += notional * self.sell_tax_bps / 10_000
        return fee

    def scaled(self, multiplier: float) -> "CostModel":
        """Same model with every component multiplied (used for cost stress tests)."""
        if multiplier < 0:
            raise ValueError("multiplier must be non-negative")
        return replace(self, **{k: v * multiplier for k, v in asdict(self).items()})

    def round_trip_bps(self) -> float:
        """Approximate cost of buying then selling once, ignoring minimum fees."""
        return 2 * (self.commission_bps + self.spread_bps / 2 + self.slippage_bps) + self.sell_tax_bps

    def to_dict(self) -> dict[str, float]:
        return asdict(self)
