"""Phase 8 cost-aware backtesting, validation, paper trading and dashboards.

Research only: nothing in this package connects to a broker or places real orders.
"""

from .costs import CostModel
from .markets import MARKETS, Market, get_market
from .risk import RiskConfig
from .strategies import STRATEGIES, make_strategy

__all__ = ["CostModel", "MARKETS", "Market", "get_market", "RiskConfig", "STRATEGIES", "make_strategy"]
