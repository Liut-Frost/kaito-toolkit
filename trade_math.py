"""
trade_math.py

The legacy order-block stop and 4H swing target are quarantined.
They are not the canonical sweep-extreme protective stop, and this
module does not authorize an executable plan.
"""

from dataclasses import dataclass
from typing import Optional, Literal
import pandas as pd
from ict_engine import OrderBlock, Swing

Direction = Literal["bullish", "bearish"]

LEGACY_PLAN_QUARANTINED = "legacy_plan_quarantined"


@dataclass
class TradePlan:
    direction: Direction
    entry: float
    stop_loss: Optional[float]
    take_profit: Optional[float]
    rr: float
    valid: bool
    reason: str = ""


def nearest_4h_liquidity_target(h4_df: pd.DataFrame, h4_swings: list[Swing],
                                 direction: Direction, entry_price: float) -> Optional[float]:
    """Legacy 4H swing quote. This is not the canonical 1:3 target and not an order."""
    kind = "high" if direction == "bullish" else "low"
    candidates = [s for s in h4_swings if s.kind == kind]

    if direction == "bullish":
        above = [s.price for s in candidates if s.price > entry_price]
        return min(above) if above else None
    else:
        below = [s.price for s in candidates if s.price < entry_price]
        return max(below) if below else None


def build_trade_plan(order_block: OrderBlock, entry_price: float,
                      h4_df: pd.DataFrame, h4_swings: list[Swing],
                      min_rr: float = 3.0, sl_buffer_pips: Optional[float] = None) -> TradePlan:
    """Return a non-executable plan.

    The previous body priced a stop beyond the order block and a 4H swing
    target. That is not the sweep-extreme rule and it bypassed the gateway.
    Safe migration would replace those semantics, so the route is closed.
    """
    del h4_df, h4_swings, min_rr, sl_buffer_pips
    return TradePlan(
        order_block.direction,
        entry_price,
        None,
        None,
        0.0,
        False,
        LEGACY_PLAN_QUARANTINED,
    )
