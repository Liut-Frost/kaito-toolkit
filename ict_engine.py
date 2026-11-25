"""
ict_engine.py
Core price-action detection primitives, built to the exact rules defined
in the strategy conversation:

- Swing highs/lows
- Fair Value Gaps (3-candle imbalance)
- Displacement (structure break + contains an FVG)
- Sticky, displacement-anchored dealing range -> premium/discount (50% midpoint)
- Liquidity sweep detection (nearest resting liquidity, either range extreme
  or minor swing/equal high-low)
- Order Block: largest-range opposing candle within a displacement leg,
  zone = full high-to-low range
"""

import pandas as pd
import numpy as np
from dataclasses import dataclass, field
from typing import Optional, Literal, Sequence
from enum import Enum

Direction = Literal["bullish", "bearish"]


class DisplacementStatus(str, Enum):
    """Strong-displacement qualification state; thresholds remain unapproved."""

    QUALIFIED = "QUALIFIED"
    NOT_QUALIFIED = "NOT_QUALIFIED"
    UNAVAILABLE_PENDING = "UNAVAILABLE_PENDING"


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class Swing:
    pivot_index: int
    pivot_time: pd.Timestamp
    confirmed_index: int
    confirmed_time: pd.Timestamp
    price: float
    kind: Literal["high", "low"]
    tier: Literal["STH", "STL"]
    confirmed_ith_index: Optional[int] = None
    confirmed_itl_index: Optional[int] = None
    confirmed_lth_index: Optional[int] = None
    confirmed_ltl_index: Optional[int] = None
    qualification_source: Literal["three_bar", "geometric", "FVG_REBALANCE"] = "three_bar"

    _TIER_FIELDS = frozenset({
        "confirmed_ith_index", "confirmed_itl_index",
        "confirmed_lth_index", "confirmed_ltl_index",
    })

    def __setattr__(self, name, value):
        if name in self._TIER_FIELDS and name in self.__dict__:
            previous = self.__dict__[name]
            if previous is not None:
                raise AttributeError(f"{name} is write-once (already {previous!r})")
        object.__setattr__(self, name, value)

    @property
    def index(self) -> int:
        """Read-only compatibility alias; canonical field is pivot_index."""
        return self.pivot_index

    @property
    def time(self) -> pd.Timestamp:
        """Read-only compatibility alias; canonical field is pivot_time."""
        return self.pivot_time


@dataclass
class FVG:
    start_index: int      # index of the first candle of the 3-candle pattern
    end_index: int         # index of the third candle
    top: float
    bottom: float
    direction: Direction   # bullish FVG = gap up, bearish FVG = gap down
    filled: bool = False
    rebalance_consumed: bool = False

    def __setattr__(self, name, value):
        if name == "rebalance_consumed":
            if not isinstance(value, bool):
                raise TypeError("rebalance_consumed must be bool")
            previous = self.__dict__.get(name, False)
            if previous:
                raise AttributeError("rebalance_consumed is write-once and cannot be reassigned")
        object.__setattr__(self, name, value)

    @property
    def high(self) -> float:
        return self.top

    @property
    def low(self) -> float:
        return self.bottom


@dataclass
class DisplacementLeg:
    start_index: int
    end_index: int
    direction: Direction
    origin_swing: Swing
    extreme_price: float
    confirmed_index: int
    start_pivot_index: int
    end_pivot_index: int
    start_price: float
    end_price: float
    displacement_status: DisplacementStatus = DisplacementStatus.UNAVAILABLE_PENDING
    displacement_reason: str = "Numerical displacement contract is pending"
    fvgs: list = field(default_factory=list)
    order_block: Optional["OrderBlock"] = None

    @property
    def magnitude(self) -> float:
        """Absolute price distance between the leg's structural endpoints."""
        return abs(self.end_price - self.start_price)


@dataclass
class OrderBlock:
    index: int
    time: pd.Timestamp
    high: float
    low: float
    direction: Direction   # direction of the TRADE this OB supports (bullish OB = buy zone)

    # --- Domain 2 fields (CISD-driven OB validation/invalidation) ---
    # These default to values that keep the pre-Domain-2 caller
    # (identify_order_block, used by fractal_engine's M15 entry logic)
    # working unchanged -- only the new CISD-based constructor path
    # (identify_order_blocks_from_cisd) populates them meaningfully.
    fvg: Optional["FVG"] = None            # required displacement FVG (non-rapid runs); None = invalid per spec
    fvg_checked: bool = False              # whether the FVG requirement was actually evaluated
    htf_context_checked: bool = False      # pending Domain 4/5 -- always False for now
    mitigated: bool = False
    mitigated_index: Optional[int] = None
    invalidated: bool = False
    invalidated_index: Optional[int] = None
    is_trap: bool = False                  # Domain 2 invalidation: sits directly on relative equal highs/lows
    trap_reason: str = ""

    # --- Rapid-CISD refinement fields (confirmed spec update) ---
    is_rapid: bool = False                 # run was 1-2 candles -- FVG requirement doesn't apply
    ifvg: Optional["FVG"] = None           # the OLDER, opposite-direction FVG this CISD inverted (if any)
    pending_confirmation: bool = False     # rapid run with no FVG/iFVG -- awaiting Domain 4/5, not confirmed invalid
    cisd_event: Optional["CISDEvent"] = None  # backref, needed for the alternate entry rule (CISD candle's open)
    alt_entry_price: Optional[float] = None   # rapid+no-FVG path: limit entry at the CONFIRMING candle's open

    @property
    def candle_index(self) -> int:
        """Canonical OB candle anchor."""
        return self.index

    @property
    def confirmed_index(self) -> int:
        """CISD confirmation index at which this OB became knowable."""
        return self.cisd_event.index if self.cisd_event is not None else self.index

    @property
    def mean_threshold(self) -> float:
        """The 50% Mean Threshold -- midpoint of the OB candle's full wick range."""
        return (self.high + self.low) / 2

    @property
    def proximal_edge(self) -> float:
        """Proximal edge: high for bullish OB (buy zone top), low for bearish OB (sell zone bottom)."""
        return self.high if self.direction == "bullish" else self.low

    @property
    def valid(self) -> bool:
        """
        Mechanically valid per what's currently checkable.
        - Invalidated (50% Mean Threshold breach) -> False
        - Trap liquidity (sits on equal highs/lows) -> False
        - Non-rapid run with no FVG -> False (hard disqualifier per Domain 2 spec)
        - Rapid run with no FVG and no iFVG -> False (check pending_confirmation)
        """
        if self.invalidated or self.is_trap:
            return False
        if self.fvg_checked and self.fvg is None and self.ifvg is None:
            return False
        return True


@dataclass
class CISDEvent:
    """
    A Change in State of Delivery: the candle whose body close breaches
    the reference line (the opening price of the FIRST candle in the
    immediately preceding opposite-direction run) confirms the flip.
    """
    index: int              # the confirming candle (body closed past the line)
    time: pd.Timestamp
    direction: Direction    # direction the algorithm just flipped INTO
    reference_open: float   # the line itself -- open of the broken run's first candle
    run_start_index: int    # index of that first candle (becomes the OB candle)
    run_end_index: int      # last candle of the broken run, just before the flip
    exception_checked: bool = False  # isolated-displacement exception -- not enforced yet (Domain 3)


@dataclass
class DealingRange:
    high: float
    low: float
    formed_by: DisplacementLeg

    @property
    def midpoint(self) -> float:
        return (self.high + self.low) / 2

    def zone_for(self, price: float) -> str:
        return "premium" if price > self.midpoint else "discount"


@dataclass
class LiquidityPool:
    id: str
    price: float
    kind: Literal["high", "low"]
    confirmed_index: int
    is_consumed: bool = False


@dataclass
class LiquiditySweep:
    sweep_index: int
    confirmed_index: int
    time: pd.Timestamp
    pool: LiquidityPool
    direction: Direction

    @property
    def index(self) -> int:
        """Compatibility alias for the geometric sweep candle."""
        return self.sweep_index

    @property
    def level_swept(self) -> float:
        return self.pool.price


@dataclass
class BreakerBlock:
    """An inverted OB whose inversion is causally linked to a same-leg sweep."""
    source_ob: "OrderBlock"
    inversion_index: int
    origin_swing: Swing
    sweep: LiquiditySweep

    @property
    def direction(self) -> Direction:
        return "bearish" if self.source_ob.direction == "bullish" else "bullish"

    @property
    def high(self) -> float:
        return self.source_ob.high

    @property
    def low(self) -> float:
        return self.source_ob.low


@dataclass
class MitigationBlock:
    """An inverted OB without the complete same-leg sweep linkage."""
    source_ob: "OrderBlock"
    inversion_index: int

    @property
    def direction(self) -> Direction:
        return "bearish" if self.source_ob.direction == "bullish" else "bullish"

    @property
    def high(self) -> float:
        return self.source_ob.high

    @property
    def low(self) -> float:
        return self.source_ob.low


@dataclass
class HTFPDArray:
    """Typed FVG/OB/BB/MB zone with independent interaction and rejection state."""
    array_type: Literal["fvg", "order_block", "breaker_block", "mitigation_block"]
    timeframe: str
    direction: Direction
    top: float
    bottom: float
    proximal_edge: float
    distal_edge: float
    ce_50: float
    formed_index: int = 0
    formed_time: Optional[pd.Timestamp] = None
    source_id: str = ""
    source: object = None
    valid: bool = True
    has_interacted: bool = False
    interaction_index: Optional[int] = None
    interaction_time: Optional[pd.Timestamp] = None
    has_rejected: bool = False
    is_mitigated: bool = False
    mss_catalyst_used: bool = False
    rejection_confirmed_index: Optional[int] = None
    rejection_confirmed_time: Optional[pd.Timestamp] = None
    invalidated: bool = False
    invalidation_index: Optional[int] = None
    invalidation_time: Optional[pd.Timestamp] = None
    interaction_expired: bool = False
    interaction_expired_time: Optional[pd.Timestamp] = None

    def __setattr__(self, name, value):
        if name in {"is_mitigated", "mss_catalyst_used"}:
            if not isinstance(value, bool):
                raise TypeError(f"{name} must be bool")
            if self.__dict__.get(name, False):
                raise AttributeError(f"{name} is a permanent single-use state")
        object.__setattr__(self, name, value)

    @property
    def high(self) -> float:
        return self.top

    @property
    def low(self) -> float:
        return self.bottom

    @classmethod
    def _from_zone(cls, array_type: str, direction: Direction, high: float,
                   low: float, timeframe: str, formed_index: int,
                   formed_time: Optional[pd.Timestamp], source: object,
                   source_id: str) -> "HTFPDArray":
        proximal = high if direction == "bullish" else low
        distal = low if direction == "bullish" else high
        return cls(
            array_type=array_type, timeframe=timeframe, direction=direction,
            top=float(high), bottom=float(low), proximal_edge=float(proximal),
            distal_edge=float(distal), ce_50=(float(high) + float(low)) / 2,
            formed_index=int(formed_index), formed_time=formed_time,
            source=source, source_id=source_id,
        )

    @classmethod
    def from_fvg(cls, fvg: "FVG", timeframe: str,
                 formed_time: Optional[pd.Timestamp] = None) -> "HTFPDArray":
        return cls._from_zone(
            "fvg", fvg.direction, fvg.high, fvg.low, timeframe,
            fvg.end_index, formed_time, fvg,
            f"fvg:{timeframe}:{fvg.start_index}:{fvg.end_index}",
        )

    @classmethod
    def from_order_block(cls, ob: "OrderBlock", timeframe: str,
                         formed_time: Optional[pd.Timestamp] = None) -> "HTFPDArray":
        event_index = ob.confirmed_index
        return cls._from_zone(
            "order_block", ob.direction, ob.high, ob.low, timeframe,
            event_index, formed_time, ob,
            f"ob:{timeframe}:{ob.index}:{event_index}",
        )

    @classmethod
    def from_breaker(cls, block: BreakerBlock, timeframe: str,
                     formed_time: Optional[pd.Timestamp] = None) -> "HTFPDArray":
        return cls._from_zone(
            "breaker_block", block.direction, block.high, block.low, timeframe,
            block.inversion_index, formed_time, block,
            f"bb:{timeframe}:{block.source_ob.index}:{block.inversion_index}",
        )

    @classmethod
    def from_mitigation(cls, block: MitigationBlock, timeframe: str,
                        formed_time: Optional[pd.Timestamp] = None) -> "HTFPDArray":
        return cls._from_zone(
            "mitigation_block", block.direction, block.high, block.low, timeframe,
            block.inversion_index, formed_time, block,
            f"mb:{timeframe}:{block.source_ob.index}:{block.inversion_index}",
        )

    def update(self, df: pd.DataFrame, decision_index: int) -> None:
        """Replay through decision_index; universal distal invalidation precedes rejection."""
        if decision_index < 0 or decision_index >= len(df):
            raise ValueError("decision_index is outside the dataframe")
        if not self.valid:
            return

        def distal_breach(i: int) -> bool:
            close = float(df["close"].iloc[i])
            return close < self.bottom if self.direction == "bullish" else close > self.top

        def mark_invalid(i: int) -> None:
            self.valid = False
            self.invalidated = True
            self.invalidation_index = i
            self.invalidation_time = df.index[i]

        first_distal = next(
            (i for i in range(self.formed_index + 1, decision_index + 1)
             if distal_breach(i)),
            None,
        )

        # Rejected/expired interactions remain historically recorded, while
        # later distal invalidation is still tracked independently.
        if self.is_mitigated:
            start = (self.rejection_confirmed_index or 0) + 1
            later = next(
                (i for i in range(start, decision_index + 1) if distal_breach(i)),
                None,
            )
            if later is not None:
                mark_invalid(later)
            return
        if self.interaction_expired:
            start = (self.interaction_index or 0) + 2
            later = next(
                (i for i in range(start, decision_index + 1) if distal_breach(i)),
                None,
            )
            if later is not None:
                mark_invalid(later)
            return

        if not self.has_interacted:
            for t in range(self.formed_index + 1, decision_index + 1):
                high = float(df["high"].iloc[t])
                low = float(df["low"].iloc[t])
                if low <= self.top and high >= self.bottom:
                    self.has_interacted = True
                    self.interaction_index = t
                    self.interaction_time = df.index[t]
                    break

        # A distal close invalidates the array even if price never overlapped
        # the zone. If it precedes the first interaction, no rejection can form.
        if first_distal is not None and (
            self.interaction_index is None or first_distal <= self.interaction_index
        ):
            mark_invalid(first_distal)
            return
        if not self.has_interacted or self.interaction_index is None:
            return

        t = self.interaction_index
        if distal_breach(t):
            mark_invalid(t)
            return

        o_t = float(df["open"].iloc[t])
        c_t = float(df["close"].iloc[t])
        midpoint = (self.top + self.bottom) / 2
        if self.direction == "bearish":
            path1 = c_t <= self.top and (
                c_t < self.bottom or (c_t < o_t and c_t <= midpoint)
            )
        else:
            path1 = c_t >= self.bottom and (
                c_t > self.top or (c_t > o_t and c_t >= midpoint)
            )
        if path1:
            self.has_rejected = True
            self.is_mitigated = True
            self.rejection_confirmed_index = t
            self.rejection_confirmed_time = df.index[t]
            later = next(
                (i for i in range(t + 1, decision_index + 1) if distal_breach(i)),
                None,
            )
            if later is not None:
                mark_invalid(later)
            return

        t1 = t + 1
        if decision_index < t1:
            return
        if distal_breach(t1):
            mark_invalid(t1)
            return
        o1 = float(df["open"].iloc[t1])
        c1 = float(df["close"].iloc[t1])
        if self.direction == "bearish":
            path2 = c1 <= self.top and (
                c1 < self.bottom or (c1 < o1 and c1 < c_t)
            )
        else:
            path2 = c1 >= self.bottom and (
                c1 > self.top or (c1 > o1 and c1 > c_t)
            )
        if path2:
            self.has_rejected = True
            self.is_mitigated = True
            self.rejection_confirmed_index = t1
            self.rejection_confirmed_time = df.index[t1]
            later = next(
                (i for i in range(t1 + 1, decision_index + 1) if distal_breach(i)),
                None,
            )
            if later is not None:
                mark_invalid(later)
        elif decision_index >= t1:
            self.interaction_expired = True
            self.interaction_expired_time = df.index[t1]
            later = next(
                (i for i in range(t1 + 1, decision_index + 1) if distal_breach(i)),
                None,
            )
            if later is not None:
                mark_invalid(later)


@dataclass
class HTFPDArrayProvider:
    """Single typed source for HTF MSS catalysts and strategy POI consumers."""
    arrays: list[HTFPDArray] = field(default_factory=list)

    def add(self, array: HTFPDArray) -> None:
        if not isinstance(array, HTFPDArray):
            raise TypeError("HTFPDArrayProvider accepts only HTFPDArray values")
        if any(existing.source_id == array.source_id for existing in self.arrays):
            return
        self.arrays.append(array)

    def update_timeframe(self, timeframe: str, df: pd.DataFrame,
                         decision_index: Optional[int] = None) -> None:
        end = len(df) - 1 if decision_index is None else decision_index
        for array in self.arrays:
            if array.timeframe == timeframe:
                array.update(df, end)

    def strategy_pois(self, direction: Direction,
                      decision_time: Optional[pd.Timestamp] = None) -> list[HTFPDArray]:
        result = []
        for array in self.arrays:
            if array.direction != direction:
                continue
            if decision_time is not None:
                if array.formed_time is not None and array.formed_time > decision_time:
                    continue
                if array.invalidation_time is not None and array.invalidation_time <= decision_time:
                    continue
                if (array.interaction_expired_time is not None
                        and array.interaction_expired_time <= decision_time):
                    continue
            elif not array.valid:
                continue
            result.append(array)
        return sorted(result, key=lambda a: (
            a.formed_time.value if a.formed_time is not None else -1,
            a.formed_index, a.source_id,
        ))

    def rejected_arrays(self, direction: Direction,
                        decision_time: pd.Timestamp) -> list[HTFPDArray]:
        """Return historically confirmed rejections visible at decision_time."""
        result = []
        decision_utc = pd.Timestamp(decision_time)
        decision_utc = (decision_utc.tz_localize("UTC") if decision_utc.tzinfo is None
                        else decision_utc.tz_convert("UTC"))
        for array in self.arrays:
            rejection_utc = (
                pd.Timestamp(array.rejection_confirmed_time)
                if array.rejection_confirmed_time is not None else None
            )
            if rejection_utc is not None:
                rejection_utc = (rejection_utc.tz_localize("UTC") if rejection_utc.tzinfo is None
                                 else rejection_utc.tz_convert("UTC"))
            invalidation_utc = (
                pd.Timestamp(array.invalidation_time)
                if array.invalidation_time is not None else None
            )
            if invalidation_utc is not None:
                invalidation_utc = (invalidation_utc.tz_localize("UTC") if invalidation_utc.tzinfo is None
                                    else invalidation_utc.tz_convert("UTC"))
            if (array.direction == direction and array.has_rejected
                    and array.is_mitigated
                    and array.rejection_confirmed_index is not None
                    and rejection_utc is not None
                    and rejection_utc <= decision_utc
                    and (invalidation_utc is None or invalidation_utc > decision_utc)):
                result.append(array)
        return sorted(result, key=lambda a: (
            a.rejection_confirmed_time.value,
            a.rejection_confirmed_index, a.source_id
        ))

    def confirmed_mss_catalysts(self, direction: Direction,
                                decision_time: pd.Timestamp) -> list[HTFPDArray]:
        """Return confirmed, not-yet-used single-use MSS catalyst tokens."""
        return [
            array for array in self.rejected_arrays(direction, decision_time)
            if not array.mss_catalyst_used
        ]

    def claim_mss_catalyst(self, direction: Direction,
                           decision_time: pd.Timestamp) -> Optional[HTFPDArray]:
        """Atomically consume the newest eligible rejection token for one MSS event."""
        candidates = self.confirmed_mss_catalysts(direction, decision_time)
        if not candidates:
            return None
        selected = candidates[-1]
        selected.mss_catalyst_used = True
        return selected

    def supports_order_block(self, ob: "OrderBlock",
                             decision_time: pd.Timestamp,
                             tolerance: float = 0.0010) -> bool:
        """Require same-direction spatial confluence plus a confirmed historical rejection."""
        if ob.cisd_event is None:
            return False
        for array in self.rejected_arrays(ob.direction, decision_time):
            overlaps_or_near = (
                ob.low <= array.top + tolerance
                and ob.high >= array.bottom - tolerance
            )
            if overlaps_or_near:
                return True
        return False

@dataclass
class StructureEvent:
    """
    One structural break.

    - EXTERNAL_BOS: same-direction external continuation; preserves trend.
    - EXTERNAL_CHOCH: opposing external break without both strong
      displacement and a qualifying causal reversal catalyst; preserves trend.
    - EXTERNAL_MSS: opposing external break with both requirements; flips trend.
    - BOS / CHOCH: existing internal-structure event labels.
    FVG is optional event metadata and is not an MSS prerequisite.
    """
    kind: Literal["BOS", "CHOCH", "EXTERNAL_BOS", "EXTERNAL_CHOCH", "EXTERNAL_MSS"]
    index: int
    time: pd.Timestamp
    direction: Direction           # direction the market is now confirmed into
    broken_swing: Swing
    scope: Literal["internal", "external"]
    fvg: Optional[FVG] = None      # optional local FVG metadata; never an MSS gate
    precondition_checked: bool = False  # see analyze_market_structure() docstring
    displacement_status: Optional[DisplacementStatus] = None
    displacement_reason: str = ""
    structural_origin: Optional[Swing] = None
    liquidity_sweep: Optional[LiquiditySweep] = None
    htf_pd_array: Optional[HTFPDArray] = None
    htf_catalyst_claimed: bool = False
    catalyst_ref: Optional[object] = None


@dataclass
class StructureState:
    """
    Persistent per-timeframe structure state. Carry this forward call to
    call (per symbol, per timeframe) rather than recomputing blind each
    time new candles close -- callers own the persistence.
    """
    internal_trend: Optional[Direction] = None
    internal_high: Optional[Swing] = None
    internal_low: Optional[Swing] = None
    external_trend: Optional[Direction] = None
    external_high: Optional[Swing] = None
    external_low: Optional[Swing] = None
    transition_origin_high: Optional[Swing] = None
    transition_origin_low: Optional[Swing] = None
    internal_rebuild_after_index: Optional[int] = None
    events: list = field(default_factory=list)  # list[StructureEvent]

    @property
    def last_event(self) -> Optional[StructureEvent]:
        return self.events[-1] if self.events else None

    @property
    def last_mss(self) -> Optional[StructureEvent]:
        for e in reversed(self.events):
            if e.kind == "EXTERNAL_MSS":
                return e
        return None


# ---------------------------------------------------------------------------
# Swing detection
# ---------------------------------------------------------------------------

def detect_swings(df: pd.DataFrame, fvgs: Optional[list[FVG]] = None) -> list[Swing]:
    """
    Strict ICT 3-candle rule (Domain 1 spec, confirmed):

    Swing High: candle B's high is strictly greater than candle A's (the
    candle before it) AND strictly greater than the next candle whose high
    isn't equal to B's -- i.e. a plateau of equal highs after B does NOT
    complete the pattern; we wait for the first candle after the plateau
    that prints a strictly lower high.

    Swing Low: mirrored -- strictly lower than the prior candle, and the
    pattern only completes once a later candle prints a strictly higher
    low (skipping over any equal-low plateau).

    Wicks only, never candle bodies. Identical rule at every timeframe --
    this function is timeframe-agnostic by design.

    Replaces the old lookback-window fractal approach: that version used a
    wide (currently 3-candle-each-side) window to reduce noise, but per the
    confirmed spec we now use ICT's original 1-candle-each-side definition,
    which catches more (and smaller) swing points.

    Pass the active FVG collection when one exists so rebalance token
    consumption and M1 promotion mutate the same lifecycle objects.
    """
    swings = []
    highs = df["high"].values
    lows = df["low"].values
    n = len(df)

    for i in range(1, n - 1):
        # --- swing high candidate ---
        if highs[i] > highs[i - 1]:
            j = i + 1
            while j < n and highs[j] == highs[i]:
                j += 1
            if j < n and highs[j] < highs[i]:
                swings.append(Swing(
                    pivot_index=i,
                    pivot_time=df.index[i],
                    confirmed_index=j,
                    confirmed_time=df.index[j],
                    price=highs[i],
                    kind="high",
                    tier="STH",
                    qualification_source="three_bar",
                    confirmed_ith_index=None,
                    confirmed_itl_index=None,
                    confirmed_lth_index=None,
                    confirmed_ltl_index=None,
                ))

        # --- swing low candidate ---
        if lows[i] < lows[i - 1]:
            j = i + 1
            while j < n and lows[j] == lows[i]:
                j += 1
            if j < n and lows[j] > lows[i]:
                swings.append(Swing(
                    pivot_index=i,
                    pivot_time=df.index[i],
                    confirmed_index=j,
                    confirmed_time=df.index[j],
                    price=lows[i],
                    kind="low",
                    tier="STL",
                    qualification_source="three_bar",
                    confirmed_ith_index=None,
                    confirmed_itl_index=None,
                    confirmed_lth_index=None,
                    confirmed_ltl_index=None,
                ))

    # FVG_REBALANCE is a distinct, mandatory ITH/ITL promotion route.
    # Run it before LTH/LTL qualification so its promoted pivots can flank
    # higher-tier structures. Geometric qualification remains independent.
    active_fvgs = fvgs if fvgs is not None else detect_fvgs(df)
    _qualify_geometric_intermediate_tiers(df, swings, len(df) - 1)
    _apply_fvg_rebalance_promotions(df, swings, active_fvgs, len(df) - 1)
    _qualify_geometric_long_term_tiers(df, swings, len(df) - 1)

    return swings


def _set_tier_confirmation(swing: Swing, field_name: str, confirmed_index: int,
                           source: str) -> bool:
    """Apply the H2 None-to-index write-once guard for one tier."""
    if field_name not in Swing._TIER_FIELDS:
        raise ValueError(f"Unknown swing tier field: {field_name}")
    if getattr(swing, field_name) is not None:
        return False
    setattr(swing, field_name, int(confirmed_index))
    # Preserve the FVG_REBALANCE provenance when it created the first
    # intermediate-tier qualification; geometric higher-tier promotion
    # must not erase that historical route.
    if source == "FVG_REBALANCE" or swing.qualification_source == "three_bar":
        swing.qualification_source = source
    return True


def _has_unbroken_high_close(df: pd.DataFrame, swing: Swing,
                             end_index: int) -> bool:
    """A high pivot remains unbroken when every closed candle stays <= it."""
    closes = df["close"].values
    return bool(np.all(closes[swing.pivot_index + 1:end_index + 1] <= swing.price))


def _has_unbroken_low_close(df: pd.DataFrame, swing: Swing,
                            end_index: int) -> bool:
    """A low pivot remains unbroken when every closed candle stays >= it."""
    closes = df["close"].values
    return bool(np.all(closes[swing.pivot_index + 1:end_index + 1] >= swing.price))


def _qualify_geometric_intermediate_tiers(
    df: pd.DataFrame, swings: list[Swing], eval_index: int
) -> None:
    """Qualify ITH/ITL from immediately adjacent confirmed STH/STL pivots."""
    highs = sorted(
        (s for s in swings if s.tier == "STH" and s.confirmed_index <= eval_index),
        key=lambda s: s.pivot_index,
    )
    lows = sorted(
        (s for s in swings if s.tier == "STL" and s.confirmed_index <= eval_index),
        key=lambda s: s.pivot_index,
    )

    for i in range(1, len(highs) - 1):
        left, center, right = highs[i - 1], highs[i], highs[i + 1]
        if (center.confirmed_ith_index is None
                and right.confirmed_index <= eval_index
                and left.price < center.price > right.price
                and _has_unbroken_high_close(df, center, right.confirmed_index)):
            _set_tier_confirmation(
                center, "confirmed_ith_index", right.confirmed_index, "geometric"
            )

    for i in range(1, len(lows) - 1):
        left, center, right = lows[i - 1], lows[i], lows[i + 1]
        if (center.confirmed_itl_index is None
                and right.confirmed_index <= eval_index
                and left.price > center.price < right.price
                and _has_unbroken_low_close(df, center, right.confirmed_index)):
            _set_tier_confirmation(
                center, "confirmed_itl_index", right.confirmed_index, "geometric"
            )


def _apply_fvg_rebalance_promotions(
    df: pd.DataFrame, swings: list[Swing], fvgs: list[FVG], eval_index: int
) -> None:
    """Consume each FVG's first post-formation overlap and promote a confirmed rejection pivot."""
    highs = df["high"].values
    lows = df["low"].values
    closes = df["close"].values

    for fvg in fvgs:
        if fvg.rebalance_consumed:
            continue
        touch_index = None
        for t in range(fvg.end_index + 1, min(eval_index, len(df) - 1) + 1):
            if lows[t] <= fvg.high and highs[t] >= fvg.low:
                touch_index = t
                break
        if touch_index is None:
            continue

        # First overlap permanently consumes the token, including a
        # same-candle distal-edge breach (which cannot promote).
        fvg.rebalance_consumed = True
        if ((fvg.direction == "bearish" and closes[touch_index] > fvg.high)
                or (fvg.direction == "bullish" and closes[touch_index] < fvg.low)):
            continue

        if fvg.direction == "bearish":
            candidates = sorted(
                (s for s in swings
                 if s.kind == "high"
                 and s.pivot_index > touch_index
                 and s.confirmed_index <= eval_index),
                key=lambda s: (s.confirmed_index, s.pivot_index),
            )
            tier_field = "confirmed_ith_index"
        else:
            candidates = sorted(
                (s for s in swings
                 if s.kind == "low"
                 and s.pivot_index > touch_index
                 and s.confirmed_index <= eval_index),
                key=lambda s: (s.confirmed_index, s.pivot_index),
            )
            tier_field = "confirmed_itl_index"

        for rejection_pivot in candidates:
            # A later distal close cancels the pending catalyst before the
            # rejection pivot is confirmed. The confirmation candle itself
            # is included in this causal interval.
            later_closes = closes[touch_index + 1:rejection_pivot.confirmed_index + 1]
            distal_breach = (
                np.any(later_closes > fvg.high) if fvg.direction == "bearish"
                else np.any(later_closes < fvg.low)
            )
            if distal_breach:
                break
            _set_tier_confirmation(
                rejection_pivot, tier_field,
                rejection_pivot.confirmed_index, "FVG_REBALANCE"
            )
            break


def _qualify_geometric_long_term_tiers(
    df: pd.DataFrame, swings: list[Swing], eval_index: int
) -> None:
    """Qualify LTH/LTL from immediately adjacent confirmed ITH/ITL pivots."""
    highs = sorted(
        (s for s in swings
         if s.confirmed_ith_index is not None
         and s.confirmed_ith_index <= eval_index),
        key=lambda s: s.pivot_index,
    )
    lows = sorted(
        (s for s in swings
         if s.confirmed_itl_index is not None
         and s.confirmed_itl_index <= eval_index),
        key=lambda s: s.pivot_index,
    )

    for i in range(1, len(highs) - 1):
        left, center, right = highs[i - 1], highs[i], highs[i + 1]
        right_confirmed = right.confirmed_ith_index
        if (center.confirmed_lth_index is None
                and right_confirmed is not None
                and right_confirmed <= eval_index
                and left.price < center.price > right.price
                and _has_unbroken_high_close(df, center, right_confirmed)):
            _set_tier_confirmation(
                center, "confirmed_lth_index", right_confirmed, "geometric"
            )

    for i in range(1, len(lows) - 1):
        left, center, right = lows[i - 1], lows[i], lows[i + 1]
        right_confirmed = right.confirmed_itl_index
        if (center.confirmed_ltl_index is None
                and right_confirmed is not None
                and right_confirmed <= eval_index
                and left.price > center.price < right.price
                and _has_unbroken_low_close(df, center, right_confirmed)):
            _set_tier_confirmation(
                center, "confirmed_ltl_index", right_confirmed, "geometric"
            )


# ---------------------------------------------------------------------------
# Fair Value Gap detection
# ---------------------------------------------------------------------------

def detect_fvgs(df: pd.DataFrame) -> list[FVG]:
    """
    3-candle imbalance:
    Bullish FVG: candle1.high < candle3.low  (gap between them)
    Bearish FVG: candle1.low  > candle3.high
    """
    fvgs = []
    highs = df["high"].values
    lows = df["low"].values

    for i in range(2, len(df)):
        c1_high, c1_low = highs[i - 2], lows[i - 2]
        c3_high, c3_low = highs[i], lows[i]

        if c1_high < c3_low:
            fvgs.append(FVG(
                start_index=i - 2, end_index=i,
                top=c3_low, bottom=c1_high,
                direction="bullish",
            ))
        elif c1_low > c3_high:
            fvgs.append(FVG(
                start_index=i - 2, end_index=i,
                top=c1_low, bottom=c3_high,
                direction="bearish",
            ))

    return fvgs


def mark_filled_fvgs(fvgs: list[FVG], df: pd.DataFrame) -> None:
    """Mutates fvgs in place, marking filled=True if price has fully closed the gap."""
    closes = df["close"].values
    for fvg in fvgs:
        for i in range(fvg.end_index + 1, len(df)):
            price = closes[i]
            if fvg.direction == "bullish" and price <= fvg.bottom:
                fvg.filled = True
                break
            if fvg.direction == "bearish" and price >= fvg.top:
                fvg.filled = True
                break


# ---------------------------------------------------------------------------
# Domain 3: Displacement Quality (Run-Level Analysis)
# ---------------------------------------------------------------------------

def calculate_atr(
    df: pd.DataFrame,
    period: int = 14,
    evaluation_index: Optional[int] = None,
) -> Optional[float]:
    """
    Return prior Wilder ATR(period), excluding the evaluation candle.

    evaluation_index is the candle being evaluated (or len(df) for the
    next unseen candle). True-range observations are built only from candles
    strictly before that index. The first ATR is the SMA of the first
    period valid true ranges; subsequent values use Wilder smoothing.

    None means unavailable or invalid. Zero ATR is deliberately unavailable
    so callers cannot accidentally treat it as a passing volatility filter.
    """
    if isinstance(period, bool) or not isinstance(period, int) or period < 1:
        return None
    if not isinstance(df, pd.DataFrame):
        return None
    if not {"high", "low", "close"}.issubset(df.columns):
        return None

    if evaluation_index is None:
        evaluation_index = len(df)
    if (isinstance(evaluation_index, bool)
            or not isinstance(evaluation_index, int)
            or evaluation_index < 0
            or evaluation_index > len(df)):
        return None

    true_ranges = []
    for i in range(1, evaluation_index):
        try:
            high = float(df["high"].iloc[i])
            low = float(df["low"].iloc[i])
            previous_close = float(df["close"].iloc[i - 1])
        except (TypeError, ValueError, IndexError):
            return None

        if not all(np.isfinite(value) for value in (high, low, previous_close)):
            return None
        if high < low:
            return None

        true_range = max(
            high - low,
            abs(high - previous_close),
            abs(low - previous_close),
        )
        if not np.isfinite(true_range) or true_range < 0:
            return None
        true_ranges.append(float(true_range))

    if len(true_ranges) < period:
        return None

    atr = float(np.mean(true_ranges[:period]))
    for true_range in true_ranges[period:]:
        atr = ((atr * (period - 1)) + true_range) / period

    if not np.isfinite(atr) or atr <= 0:
        return None
    return float(atr)


def check_run_displacement_quality(
    df: pd.DataFrame,
    start_idx: int,
    end_idx: int,
    direction: Direction,
    fvgs: list[FVG],
    atr: Optional[float],
) -> tuple[DisplacementStatus, str]:
    """
    Fail-closed displacement assessment while Decision 6 thresholds remain open.

    The 70% body and 1.5x ATR values are provisional, not mandatory. The
    single-candle and multi-candle-leg measurement contract is also pending.
    Consequently, even a valid prior ATR cannot qualify strong displacement
    yet. FVG presence is intentionally not a displacement-quality criterion.
    """
    if (isinstance(start_idx, bool) or not isinstance(start_idx, int)
            or isinstance(end_idx, bool) or not isinstance(end_idx, int)
            or start_idx < 0 or end_idx < start_idx or end_idx >= len(df)):
        return (
            DisplacementStatus.UNAVAILABLE_PENDING,
            "Invalid or unavailable displacement measurement interval",
        )

    if direction not in ("bullish", "bearish"):
        return (
            DisplacementStatus.UNAVAILABLE_PENDING,
            "Invalid displacement direction",
        )

    if (atr is None or isinstance(atr, bool)
            or not isinstance(atr, (int, float, np.number))
            or not np.isfinite(atr) or atr <= 0):
        return (
            DisplacementStatus.UNAVAILABLE_PENDING,
            "Prior Wilder ATR(14) is unavailable or invalid; fail closed",
        )

    return (
        DisplacementStatus.UNAVAILABLE_PENDING,
        "Strong-displacement thresholds and leg measurement contract are pending approval",
    )


# ---------------------------------------------------------------------------
# Displacement detection (structure break + must contain an FVG)
# ---------------------------------------------------------------------------

def detect_displacement_legs(df: pd.DataFrame, swings: list[Swing],
                              fvgs: list[FVG]) -> list[DisplacementLeg]:
    """
    Detect causal displacement legs.

    A leg becomes knowable on the candle that closes beyond its origin
    swing. The origin swing and at least one supporting FVG must already
    be confirmed by that break candle.
    """
    legs = []
    swing_highs = [s for s in swings if s.kind == "high"]
    swing_lows = [s for s in swings if s.kind == "low"]
    closes = df["close"].values
    highs = df["high"].values
    lows = df["low"].values

    # Bullish displacement: close breaks above a confirmed prior swing high.
    for sh in swing_highs:
        for i in range(sh.pivot_index + 1, len(df)):
            if closes[i] > sh.price:
                # The first break must occur after the origin swing is known.
                # A later candle remaining beyond an earlier break is not a
                # fresh, causally valid displacement event.
                if i < sh.confirmed_index:
                    break
                leg_fvgs = [
                    f for f in fvgs
                    if f.direction == "bullish"
                    and sh.pivot_index <= f.start_index
                    and f.end_index <= i
                ]
                if leg_fvgs:
                    prior_atr = calculate_atr(df, 14, evaluation_index=i)
                    quality_status, quality_reason = check_run_displacement_quality(
                        df, sh.pivot_index, i, "bullish", leg_fvgs, prior_atr
                    )
                    segment = highs[sh.pivot_index:i + 1]
                    extreme_offset = int(np.argmax(segment))
                    extreme_index = sh.pivot_index + extreme_offset
                    extreme = float(highs[extreme_index])
                    legs.append(DisplacementLeg(
                        start_index=sh.pivot_index,
                        end_index=i,
                        direction="bullish",
                        origin_swing=sh,
                        extreme_price=extreme,
                        confirmed_index=i,
                        start_pivot_index=sh.pivot_index,
                        end_pivot_index=extreme_index,
                        start_price=float(sh.price),
                        end_price=extreme,
                        displacement_status=quality_status,
                        displacement_reason=quality_reason,
                        fvgs=leg_fvgs,
                    ))
                break  # only the first close beyond this origin swing

    # Bearish displacement: close breaks below a confirmed prior swing low.
    for sl in swing_lows:
        for i in range(sl.pivot_index + 1, len(df)):
            if closes[i] < sl.price:
                # Mirror the bullish confirmation-time constraint.
                if i < sl.confirmed_index:
                    break
                leg_fvgs = [
                    f for f in fvgs
                    if f.direction == "bearish"
                    and sl.pivot_index <= f.start_index
                    and f.end_index <= i
                ]
                if leg_fvgs:
                    prior_atr = calculate_atr(df, 14, evaluation_index=i)
                    quality_status, quality_reason = check_run_displacement_quality(
                        df, sl.pivot_index, i, "bearish", leg_fvgs, prior_atr
                    )
                    segment = lows[sl.pivot_index:i + 1]
                    extreme_offset = int(np.argmin(segment))
                    extreme_index = sl.pivot_index + extreme_offset
                    extreme = float(lows[extreme_index])
                    legs.append(DisplacementLeg(
                        start_index=sl.pivot_index,
                        end_index=i,
                        direction="bearish",
                        origin_swing=sl,
                        extreme_price=extreme,
                        confirmed_index=i,
                        start_pivot_index=sl.pivot_index,
                        end_pivot_index=extreme_index,
                        start_price=float(sl.price),
                        end_price=extreme,
                        displacement_status=quality_status,
                        displacement_reason=quality_reason,
                        fvgs=leg_fvgs,
                    ))
                break

    return legs
# ---------------------------------------------------------------------------

def identify_order_block(df: pd.DataFrame, leg: DisplacementLeg) -> Optional[OrderBlock]:
    opposing_kind = "bearish" if leg.direction == "bullish" else "bullish"
    candidates = []

    for i in range(leg.start_index, leg.end_index + 1):
        o, h, l, c = df["open"].iloc[i], df["high"].iloc[i], df["low"].iloc[i], df["close"].iloc[i]
        is_opposing = (c < o) if opposing_kind == "bearish" else (c > o)
        if is_opposing:
            candidates.append((i, h, l))

    if not candidates:
        return None

    # pick the candle with the largest range (high - low)
    best = max(candidates, key=lambda x: x[1] - x[2])
    idx, h, l = best
    return OrderBlock(index=idx, time=df.index[idx], high=h, low=l, direction=leg.direction)


# ---------------------------------------------------------------------------
# Sticky dealing range -> premium / discount
# ---------------------------------------------------------------------------

def build_dealing_range(
    legs: list[DisplacementLeg],
    *,
    external_trend: Optional[Direction],
    decision_index: int,
) -> Optional[DealingRange]:
    """
    Select the chronologically latest eligible displacement leg.

    Only legs confirmed by decision_index are visible. The complete
    five-field key makes selection independent of bullish/bearish append
    order and deterministic when multiple legs share a confirmation candle.
    """
    if (not isinstance(decision_index, int)
            or isinstance(decision_index, bool)
            or decision_index < 0):
        raise ValueError("decision_index must be a non-negative integer")
    if external_trend not in (None, "bullish", "bearish"):
        raise ValueError("external_trend must be 'bullish', 'bearish', or None")

    eligible = [
        leg for leg in legs
        if leg.confirmed_index <= decision_index
    ]
    if not eligible:
        return None

    def selection_key(leg: DisplacementLeg) -> tuple:
        if external_trend is None:
            direction_rank = 1 if leg.direction == "bullish" else 0
        else:
            direction_rank = 1 if leg.direction == external_trend else 0
        return (
            leg.confirmed_index,
            leg.end_pivot_index,
            leg.magnitude,
            leg.start_pivot_index,
            direction_rank,
        )

    latest = max(eligible, key=selection_key)
    high = max(latest.start_price, latest.end_price)
    low = min(latest.start_price, latest.end_price)
    return DealingRange(high=high, low=low, formed_by=latest)


# ---------------------------------------------------------------------------
# Liquidity sweep detection
# nearest resting liquidity: range extreme OR minor swing/equal high-low
# ---------------------------------------------------------------------------

def detect_equal_levels(swings: list[Swing], tolerance_pips: float = 0.0005) -> list[dict]:
    """
    Finds clusters of swing highs or lows at roughly the same price (Domain 5).
    ICT considers equal highs/lows prime liquidity targets because resting
    stops accumulate tightly above/below them.

    Returns a list of dicts:
        {'kind': 'high'|'low', 'price': float, 'count': int, 'swings': list[Swing]}
    sorted by swing count descending (strongest pools first).
    """
    clusters = []
    for kind in ["high", "low"]:
        kind_swings = [s for s in swings if s.kind == kind]
        used = set()

        for i, s1 in enumerate(kind_swings):
            if i in used:
                continue
            matched = [s1]
            for j, s2 in enumerate(kind_swings):
                if i != j and j not in used:
                    if abs(s1.price - s2.price) <= tolerance_pips:
                        matched.append(s2)
                        used.add(j)

            if len(matched) >= 2:
                used.add(i)
                avg_price = sum(s.price for s in matched) / len(matched)
                clusters.append({
                    "kind": kind,
                    "price": avg_price,
                    "count": len(matched),
                    "swings": matched,
                })

    clusters.sort(key=lambda c: c["count"], reverse=True)
    return clusters


def find_nearest_liquidity_level(
    df: pd.DataFrame,
    swings: list[Swing],
    decision_index: int,
    direction: Direction,
    range_extreme: float,
    equal_tolerance_pips: float = 0.0005,
    range_confirmed_index: Optional[int] = None,
    pdh: Optional[float] = None,
    pdl: Optional[float] = None,
    pwh: Optional[float] = None,
    pwl: Optional[float] = None,
) -> Optional[LiquidityPool]:
    """Return the nearest causally eligible, typed liquidity pool."""
    if isinstance(decision_index, bool) or not isinstance(decision_index, int):
        raise ValueError("decision_index must be an integer")
    if decision_index < 0 or decision_index >= len(df):
        raise ValueError("decision_index is outside the dataframe")
    kind = "high" if direction == "bearish" else "low"
    candidates: list[LiquidityPool] = []

    eligible_swings = [
        swing for swing in swings
        if swing.kind == kind and swing.confirmed_index <= decision_index
        and swing.pivot_index < decision_index
    ]
    # Preserve the legacy five most-extreme individual swing candidates.
    ordered_swings = sorted(eligible_swings, key=lambda swing: swing.price)
    selected_swings = ordered_swings[-5:] if kind == "high" else ordered_swings[:5]
    for swing in selected_swings:
        candidates.append(LiquidityPool(
            id=f"swing:{kind}:{swing.pivot_index}:{swing.confirmed_index}",
            price=float(swing.price), kind=kind,
            confirmed_index=swing.confirmed_index,
        ))

    # Equal-level clusters become eligible only when every member swing is confirmed.
    eligible_for_clusters = [
        swing for swing in swings
        if swing.kind == kind and swing.confirmed_index <= decision_index
        and swing.pivot_index < decision_index
    ]
    for cluster in detect_equal_levels(
        eligible_for_clusters, tolerance_pips=equal_tolerance_pips
    ):
        if cluster["kind"] != kind:
            continue
        members = cluster["swings"]
        candidates.append(LiquidityPool(
            id="equal:{}:{}".format(
                kind, ",".join(str(x.pivot_index) for x in sorted(
                    members, key=lambda item: item.pivot_index
                ))
            ),
            price=float(cluster["price"]),
            kind=kind,
            confirmed_index=max(x.confirmed_index for x in members),
        ))

    # The active range extreme is only knowable when its originating leg is confirmed.
    # Do not promote un-timestamped calendar levels into causal pools.
    range_confirmed = range_confirmed_index
    if range_confirmed is not None and (
        isinstance(range_confirmed, bool) or not isinstance(range_confirmed, int)
        or range_confirmed < 0 or range_confirmed > decision_index
    ):
        raise ValueError("range_confirmed_index must be a valid prior/current integer index")
    if range_confirmed is not None:
        candidates.append(LiquidityPool(
            id=f"range:{kind}:{range_confirmed}:{float(range_extreme):.12g}",
            price=float(range_extreme), kind=kind,
            confirmed_index=range_confirmed,
        ))

    # Calendar levels have no confirmation metadata in the current caller contract;
    # omit them rather than assigning a fabricated confirmation timestamp.
    current_price = float(df["close"].iloc[decision_index])
    if not candidates:
        return None
    return min(candidates, key=lambda pool: (
        abs(pool.price - current_price), -pool.confirmed_index, pool.id
    ))


def compute_structural_sl(
    df: pd.DataFrame,
    swings: list[Swing],
    ob: OrderBlock,
    sweep: LiquiditySweep,
    buffer_pips: float = 0.0004,
) -> float:
    """Place the structural stop beyond the sweep, using only event-known swings."""
    event_index = ob.cisd_event.index if ob.cisd_event is not None else -1
    eligible = [
        swing for swing in swings
        if swing.confirmed_index <= event_index
        and abs(swing.pivot_index - sweep.sweep_index) <= 5
    ]
    if ob.direction == "bullish":
        sweep_low = min(float(df["low"].iloc[sweep.sweep_index]), sweep.level_swept)
        nearby = [x.price for x in eligible if x.kind == "low"]
        return min([sweep_low] + nearby) - buffer_pips
    sweep_high = max(float(df["high"].iloc[sweep.sweep_index]), sweep.level_swept)
    nearby = [x.price for x in eligible if x.kind == "high"]
    return max([sweep_high] + nearby) + buffer_pips


def detect_liquidity_sweep(
    df: pd.DataFrame,
    pool: LiquidityPool,
    direction: Direction,
    decision_index: int,
    max_sweep_age: int = 20,
) -> Optional[LiquiditySweep]:
    """Select the most recent complete, causal two-forward-candle sweep."""
    if not isinstance(pool, LiquidityPool):
        raise TypeError("pool must be a LiquidityPool")
    expected_kind = "high" if direction == "bearish" else "low"
    if pool.kind != expected_kind:
        return None
    if isinstance(decision_index, bool) or not isinstance(decision_index, int):
        raise ValueError("decision_index must be an integer")
    if isinstance(max_sweep_age, bool) or not isinstance(max_sweep_age, int) or max_sweep_age < 2:
        raise ValueError("max_sweep_age must be an integer >= 2")
    if decision_index < 0 or decision_index >= len(df):
        raise ValueError("decision_index is outside the dataframe")
    if pool.confirmed_index > decision_index or pool.is_consumed:
        return None

    start = max(pool.confirmed_index, decision_index - max_sweep_age, 0)
    end = decision_index - 2
    if end < start:
        return None

    highs = df["high"].to_numpy()
    lows = df["low"].to_numpy()
    closes = df["close"].to_numpy()
    price = pool.price
    for i in range(end, start - 1, -1):
        if pool.confirmed_index > i:
            continue
        if direction == "bearish":
            valid = (
                highs[i] > price
                and closes[i] <= price
                and closes[i + 1] <= price
                and closes[i + 2] <= price
                and (closes[i + 1] < price or closes[i + 2] < price)
            )
            consumed = any(
                highs[k] >= price
                for k in range(pool.confirmed_index + 1, i)
            )
        else:
            valid = (
                lows[i] < price
                and closes[i] >= price
                and closes[i + 1] >= price
                and closes[i + 2] >= price
                and (closes[i + 1] > price or closes[i + 2] > price)
            )
            consumed = any(
                lows[k] <= price
                for k in range(pool.confirmed_index + 1, i)
            )
        if consumed:
            pool.is_consumed = True
            return None
        if valid:
            pool.is_consumed = True
            return LiquiditySweep(
                sweep_index=i,
                confirmed_index=i + 2,
                time=df.index[i],
                pool=pool,
                direction=direction,
            )
    return None


# ---------------------------------------------------------------------------
# Structure classification: external BOS / CHOCH / MSS (R3)
# ---------------------------------------------------------------------------

def _check_mss_precondition(df: pd.DataFrame, broken_swing: Swing, fvgs: list[FVG],
                            direction: Direction, break_index: int) -> tuple[bool, str]:
    """
    Evaluates Precondition 2.1 for a Market Structure Shift (MSS) per ICT rules:
    A trend change (MSS) is only confirmed if the reversal originated from:
    1. A liquidity sweep (price wicked past the key swing / resting liquidity
       and closed back inside, creating a 'turtle soup' rejection), OR
    2. Price trading into a qualifying PD array (FVG in discount for bullish,
       premium for bearish) before initiating the reversal leg.

    If neither condition is met, the structural break is classified as a
    continuation (BOS), NOT a true Market Structure Shift.
    """
    origin_idx = broken_swing.pivot_index

    # 1. Check for a prior liquidity sweep at or before the reversal origin
    # Look back up to 20 candles before the origin of the reversal leg
    lookback_start = max(0, origin_idx - 20)
    highs = df["high"].values
    lows = df["low"].values
    closes = df["close"].values

    if direction == "bullish":
        # Expecting bullish reversal: was there a sweep of a low?
        for j in range(lookback_start, origin_idx + 1):
            if lows[j] <= broken_swing.price and closes[j] > broken_swing.price:
                return True, f"Liquidity sweep confirmed at candle {j} (level {broken_swing.price:.5f})"
    else:
        # Expecting bearish reversal: was there a sweep of a high?
        for j in range(lookback_start, origin_idx + 1):
            if highs[j] >= broken_swing.price and closes[j] < broken_swing.price:
                return True, f"Liquidity sweep confirmed at candle {j} (level {broken_swing.price:.5f})"

    # 2. Check if price traded into an opposing FVG (PD array tap)
    for f in fvgs:
        if f.end_index < break_index:
            # For bullish MSS, did price dip into a bullish/discount FVG?
            if direction == "bullish" and f.direction == "bullish":
                for j in range(max(f.end_index, lookback_start), origin_idx + 1):
                    if lows[j] <= f.top and highs[j] >= f.bottom:
                        return True, f"PD array tapped at candle {j} (FVG [{f.bottom:.5f}-{f.top:.5f}])"
            elif direction == "bearish" and f.direction == "bearish":
                for j in range(max(f.end_index, lookback_start), origin_idx + 1):
                    if highs[j] >= f.bottom and lows[j] <= f.top:
                        return True, f"PD array tapped at candle {j} (FVG [{f.bottom:.5f}-{f.top:.5f}])"

    return False, "No prior liquidity sweep or PD array tap detected before structural break"


def _external_swing_is_unbroken(
    df: pd.DataFrame, swing: Swing, eval_index: int
) -> bool:
    """Return whether a candidate boundary has avoided a closing break."""
    closes = df["close"].values
    later = closes[swing.pivot_index + 1:eval_index + 1]
    if swing.kind == "high":
        return bool(np.all(later <= swing.price))
    return bool(np.all(later >= swing.price))


def _eligible_external_candidates(
    df: pd.DataFrame,
    swings: list[Swing],
    direction: Literal["high", "low"],
    origin_index: int,
    eval_index: int,
) -> list[Swing]:
    """Return causally confirmed, unbroken LTH/LTL candidates in the interval."""
    if direction == "high":
        return [
            s for s in swings
            if s.kind == "high"
            and s.confirmed_lth_index is not None
            and s.confirmed_lth_index >= s.confirmed_index
            and s.confirmed_lth_index <= eval_index
            and origin_index <= s.pivot_index <= eval_index
            and _external_swing_is_unbroken(df, s, eval_index)
        ]
    return [
        s for s in swings
        if s.kind == "low"
        and s.confirmed_ltl_index is not None
        and s.confirmed_ltl_index >= s.confirmed_index
        and s.confirmed_ltl_index <= eval_index
        and origin_index <= s.pivot_index <= eval_index
        and _external_swing_is_unbroken(df, s, eval_index)
    ]


def _select_external_high(candidates: list[Swing]) -> Optional[Swing]:
    if not candidates:
        return None
    # C2: most extreme price first; latest geometric anchor wins ties.
    return max(candidates, key=lambda s: (s.price, s.pivot_index))


def _select_external_low(candidates: list[Swing]) -> Optional[Swing]:
    if not candidates:
        return None
    # C2: most extreme price first; latest geometric anchor wins ties.
    return min(candidates, key=lambda s: (s.price, -s.pivot_index))


def analyze_market_structure(
    df: pd.DataFrame,
    swings: list[Swing],
    fvgs: list[FVG],
    htf_pd_provider: Optional[HTFPDArrayProvider] = None,
    sweeps: Sequence[LiquiditySweep] = (),
    max_catalyst_lookback: int = 20,
) -> StructureState:
    """
    Causal structure pass with independent internal and external ownership.

    External boundaries are exclusively qualified, confirmed, unbroken
    LTH/LTL swings. External breaks start persistent-in-pass transitions:
    both internal pointers are cleared, the broken terminus is retained as
    the transition origin, and the opposite boundary is rebuilt only from
    eligible higher-tier swings inside that transition interval.

    Internal structure is rebuilt from confirmed swings strictly inside the
    active range after each external transition. External reversal events use
    a bounded, confirmation-time-aware catalyst search; HTF times are compared
    in UTC and never against indices from another timeframe.
    """
    state = StructureState()
    closes = df["close"].values
    highs = df["high"].values
    lows = df["low"].values
    n = len(df)

    swing_highs = sorted(
        (s for s in swings if s.kind == "high"),
        key=lambda s: (s.confirmed_index, s.pivot_index),
    )
    swing_lows = sorted(
        (s for s in swings if s.kind == "low"),
        key=lambda s: (s.confirmed_index, s.pivot_index),
    )

    def leg_fvg(direction: Direction, start_index: int, end_index: int) -> Optional[FVG]:
        for fvg in fvgs:
            if fvg.direction == direction and start_index <= fvg.start_index <= end_index:
                return fvg
        return None

    if isinstance(max_catalyst_lookback, bool) or not isinstance(max_catalyst_lookback, int) or max_catalyst_lookback < 1:
        raise ValueError("max_catalyst_lookback must be an integer >= 1")
    if sweeps is None:
        sweeps = ()
    if not isinstance(sweeps, Sequence):
        raise TypeError("sweeps must be a sequence of LiquiditySweep values")
    if any(not isinstance(item, LiquiditySweep) for item in sweeps):
        raise TypeError("sweeps may contain only LiquiditySweep values")

    def utc_time(value) -> pd.Timestamp:
        stamp = pd.Timestamp(value)
        return stamp.tz_localize("UTC") if stamp.tzinfo is None else stamp.tz_convert("UTC")

    def find_structural_origin(broken: Swing, direction: Direction, break_index: int) -> Optional[Swing]:
        opposing_kind = "low" if direction == "bullish" else "high"
        candidates = [
            item for item in swings
            if item.kind == opposing_kind
            and broken.pivot_index <= item.pivot_index <= break_index
            and item.confirmed_index <= break_index
        ]
        if not candidates:
            return None
        if opposing_kind == "low":
            return min(candidates, key=lambda item: (item.price, -item.pivot_index))
        return max(candidates, key=lambda item: (item.price, item.pivot_index))

    def classify_external_break(direction: Direction, broken: Swing, i: int) -> None:
        """Apply the R3 external BOS/MSS/CHOCH table with causal catalyst checks."""
        fvg = leg_fvg(direction, broken.pivot_index, i)
        break_time = utc_time(df.index[i])

        # Same-direction breaks are continuation BOS events. They never reset
        # or manufacture the established external trend.
        if state.external_trend == direction:
            state.events.append(StructureEvent(
                "EXTERNAL_BOS", i, df.index[i], direction, broken, "external",
                fvg=fvg, precondition_checked=True,
            ))
            return

        structural_origin = find_structural_origin(broken, direction, i)
        search_start = max(0, i - max_catalyst_lookback,
                           structural_origin.pivot_index if structural_origin is not None else i + 1)
        search_start_time = utc_time(df.index[search_start]) if structural_origin is not None else None

        eligible_sweeps = []
        if structural_origin is not None:
            for item in sweeps:
                if item.direction != direction:
                    continue
                if item.pool.confirmed_index > item.sweep_index:
                    continue
                if item.confirmed_index > i or item.sweep_index < search_start:
                    continue
                if item.sweep_index < structural_origin.pivot_index:
                    continue
                confirmed_time = utc_time(df.index[item.confirmed_index])
                if search_start_time <= confirmed_time <= break_time:
                    eligible_sweeps.append(item)
        selected_sweep = max(
            eligible_sweeps,
            key=lambda item: (item.confirmed_index, item.sweep_index, item.pool.id),
            default=None,
        )

        eligible_htf = []
        if structural_origin is not None and htf_pd_provider is not None:
            for array in getattr(htf_pd_provider, "arrays", ()):
                if array.direction != direction or not array.has_rejected:
                    continue
                rejection_time = array.rejection_confirmed_time
                if rejection_time is None or array.mss_catalyst_used:
                    continue
                rejection_utc = utc_time(rejection_time)
                if not (search_start_time <= rejection_utc <= break_time):
                    continue
                # Evaluate validity as-of the break. A later invalidation must
                # not erase a historically valid rejection at this decision.
                invalidation_time = (
                    utc_time(array.invalidation_time)
                    if array.invalidation_time is not None else None
                )
                if invalidation_time is not None and invalidation_time <= break_time:
                    continue
                if not array.valid and invalidation_time is None:
                    continue
                eligible_htf.append(array)
        selected_htf = max(
            eligible_htf,
            key=lambda array: utc_time(array.rejection_confirmed_time),
            default=None,
        )
        sweep_confirmed_time = (
            utc_time(df.index[selected_sweep.confirmed_index])
            if selected_sweep is not None else None
        )
        htf_rejection_time = (
            utc_time(selected_htf.rejection_confirmed_time)
            if selected_htf is not None else None
        )
        if selected_sweep is not None and selected_htf is not None:
            catalyst_ref = (
                selected_sweep
                if sweep_confirmed_time > htf_rejection_time
                else selected_htf
            )
        else:
            catalyst_ref = selected_sweep if selected_sweep is not None else selected_htf

        # A local FVG is optional metadata, never an MSS gate (KT-008).
        prior_atr = calculate_atr(df, 14, evaluation_index=i)
        displacement_status, displacement_reason = check_run_displacement_quality(
            df,
            structural_origin.pivot_index if structural_origin is not None else broken.pivot_index,
            i, direction, fvgs, prior_atr,
        )
        catalyst_exists = selected_sweep is not None or selected_htf is not None
        if (displacement_status is DisplacementStatus.QUALIFIED
                and structural_origin is not None and catalyst_exists):
            claimed_htf = None
            if selected_htf is not None and htf_pd_provider is not None:
                # Claim only on the actual EXTERNAL_MSS transition. Re-check
                # through the provider to enforce its permanent single-use token.
                claimed_htf = htf_pd_provider.claim_mss_catalyst(direction, break_time)
                if claimed_htf is None:
                    # Another event/state change consumed the token; a sweep
                    # can still independently qualify this event.
                    if selected_sweep is None:
                        state.events.append(StructureEvent(
                            "EXTERNAL_CHOCH", i, df.index[i], direction, broken, "external",
                            fvg=fvg, precondition_checked=True,
                            displacement_status=displacement_status,
                            displacement_reason=displacement_reason,
                            structural_origin=structural_origin,
                            htf_pd_array=selected_htf,
                            htf_catalyst_claimed=False,
                        ))
                        return
            state.events.append(StructureEvent(
                "EXTERNAL_MSS", i, df.index[i], direction, broken, "external",
                fvg=fvg, precondition_checked=True,
                displacement_status=displacement_status,
                displacement_reason=displacement_reason,
                structural_origin=structural_origin,
                liquidity_sweep=selected_sweep,
                htf_pd_array=selected_htf,
                htf_catalyst_claimed=(claimed_htf is not None),
                catalyst_ref=(
                    selected_sweep if claimed_htf is None
                    else (selected_sweep if catalyst_ref is selected_sweep else claimed_htf)
                ),
            ))
            state.external_trend = direction
            return

        state.events.append(StructureEvent(
            "EXTERNAL_CHOCH", i, df.index[i], direction, broken, "external",
            fvg=fvg, precondition_checked=True,
            displacement_status=displacement_status,
            displacement_reason=displacement_reason,
            structural_origin=structural_origin,
            liquidity_sweep=selected_sweep,
            htf_pd_array=selected_htf,
            catalyst_ref=catalyst_ref,
        ))

    def active_internal_range(i: int) -> Optional[tuple[float, float]]:
        if state.transition_origin_high is not None and state.external_low is not None:
            return (state.external_low.price, float(highs[i]))
        if state.transition_origin_low is not None and state.external_high is not None:
            return (float(lows[i]), state.external_high.price)
        if state.external_high is not None and state.external_low is not None:
            return (state.external_low.price, state.external_high.price)
        return None

    def rebuild_internal(i: int, cutoff: int) -> None:
        """Rebuild both internal pointers from confirmed pivots inside active range."""
        state.internal_high = None
        state.internal_low = None
        state.internal_rebuild_after_index = cutoff
        bounds = active_internal_range(i)
        if bounds is not None and bounds[0] < bounds[1]:
            lower, upper = bounds
            eligible_highs = [
                s for s in swing_highs
                if s.confirmed_index <= i and s.pivot_index > cutoff
                and lower < s.price < upper
                and _external_swing_is_unbroken(df, s, i)
                and s is not state.external_high and s is not state.external_low
            ]
            eligible_lows = [
                s for s in swing_lows
                if s.confirmed_index <= i and s.pivot_index > cutoff
                and lower < s.price < upper
                and _external_swing_is_unbroken(df, s, i)
                and s is not state.external_high and s is not state.external_low
            ]
            if eligible_highs:
                state.internal_high = max(eligible_highs, key=lambda s: s.pivot_index)
            if eligible_lows:
                state.internal_low = max(eligible_lows, key=lambda s: s.pivot_index)

    hi_ptr = 0
    lo_ptr = 0
    bullish_transition_high_watermark: Optional[float] = None
    bearish_transition_low_watermark: Optional[float] = None

    for i in range(n):
        # Add newly knowable internal pivots. Confirmation time, not pivot
        # anchor time, controls when a swing enters the state machine.
        while hi_ptr < len(swing_highs) and swing_highs[hi_ptr].confirmed_index <= i:
            candidate = swing_highs[hi_ptr]
            hi_ptr += 1
            cutoff = state.internal_rebuild_after_index
            if candidate.pivot_index <= (cutoff if cutoff is not None else -1):
                continue
            bounds = active_internal_range(i) if state.internal_rebuild_after_index is not None else None
            if state.internal_rebuild_after_index is not None:
                if (bounds is None or not (bounds[0] < candidate.price < bounds[1])
                        or not _external_swing_is_unbroken(df, candidate, i)):
                    continue
            state.internal_high = candidate

        while lo_ptr < len(swing_lows) and swing_lows[lo_ptr].confirmed_index <= i:
            candidate = swing_lows[lo_ptr]
            lo_ptr += 1
            cutoff = state.internal_rebuild_after_index
            if candidate.pivot_index <= (cutoff if cutoff is not None else -1):
                continue
            bounds = active_internal_range(i) if state.internal_rebuild_after_index is not None else None
            if state.internal_rebuild_after_index is not None:
                if (bounds is None or not (bounds[0] < candidate.price < bounds[1])
                        or not _external_swing_is_unbroken(df, candidate, i)):
                    continue
            state.internal_low = candidate

        # A pending bullish transition ends only when a post-origin LTH is
        # confirmed and remains unbroken. Reversals take precedence.
        if state.transition_origin_high is not None:
            origin = state.transition_origin_high
            if state.external_low is not None and closes[i] < state.external_low.price:
                broken_ext_low = state.external_low
                classify_external_break("bearish", broken_ext_low, i)
                state.transition_origin_high = None
                state.transition_origin_low = broken_ext_low
                state.external_low = None
                state.external_high = _select_external_high(
                    _eligible_external_candidates(
                        df, swings, "high", broken_ext_low.pivot_index, i
                    )
                )
                completed = _select_external_low(
                    _eligible_external_candidates(
                        df, swings, "low", broken_ext_low.pivot_index + 1, i
                    )
                )
                if completed is not None:
                    state.external_low = completed
                    state.transition_origin_low = None
                    bearish_transition_low_watermark = None
                state.internal_high = None
                state.internal_low = None
                bearish_transition_low_watermark = float(lows[i])
                bullish_transition_high_watermark = None
                rebuild_internal(i, broken_ext_low.pivot_index)
                hi_ptr = next((j for j, s in enumerate(swing_highs) if s.confirmed_index > i), len(swing_highs))
                lo_ptr = next((j for j, s in enumerate(swing_lows) if s.confirmed_index > i), len(swing_lows))
                state.internal_trend = "bearish"
                continue

            completed_highs = [
                s for s in swings
                if s.kind == "high"
                and s.confirmed_lth_index is not None
                and s.confirmed_lth_index >= s.confirmed_index
                and s.confirmed_lth_index <= i
                and s.pivot_index > origin.pivot_index
                and _external_swing_is_unbroken(df, s, i)
            ]
            completed = _select_external_high(completed_highs)
            if completed is not None:
                state.external_high = completed
                state.transition_origin_high = None
                bullish_transition_high_watermark = None
                rebuild_internal(i, origin.pivot_index)
                hi_ptr = next((j for j, s in enumerate(swing_highs) if s.confirmed_index > i), len(swing_highs))
                lo_ptr = next((j for j, s in enumerate(swing_lows) if s.confirmed_index > i), len(swing_lows))
                continue

            # Continuation break: extend the endpoint, retain the original
            # transition origin, and suppress duplicate external events.
            if bullish_transition_high_watermark is not None and closes[i] > bullish_transition_high_watermark:
                bullish_transition_high_watermark = float(highs[i])
                state.external_low = _select_external_low(
                    _eligible_external_candidates(
                        df, swings, "low", origin.pivot_index, i
                    )
                )
                rebuild_internal(i, origin.pivot_index)
                hi_ptr = next((j for j, s in enumerate(swing_highs) if s.confirmed_index > i), len(swing_highs))
                lo_ptr = next((j for j, s in enumerate(swing_lows) if s.confirmed_index > i), len(swing_lows))
                continue

        elif state.transition_origin_low is not None:
            origin = state.transition_origin_low
            if state.external_high is not None and closes[i] > state.external_high.price:
                broken_ext_high = state.external_high
                classify_external_break("bullish", broken_ext_high, i)
                state.transition_origin_low = None
                state.transition_origin_high = broken_ext_high
                state.external_high = None
                state.external_low = _select_external_low(
                    _eligible_external_candidates(
                        df, swings, "low", broken_ext_high.pivot_index, i
                    )
                )
                completed = _select_external_high(
                    _eligible_external_candidates(
                        df, swings, "high", broken_ext_high.pivot_index + 1, i
                    )
                )
                if completed is not None:
                    state.external_high = completed
                    state.transition_origin_high = None
                    bullish_transition_high_watermark = None
                state.internal_high = None
                state.internal_low = None
                bullish_transition_high_watermark = float(highs[i])
                bearish_transition_low_watermark = None
                rebuild_internal(i, broken_ext_high.pivot_index)
                hi_ptr = next((j for j, s in enumerate(swing_highs) if s.confirmed_index > i), len(swing_highs))
                lo_ptr = next((j for j, s in enumerate(swing_lows) if s.confirmed_index > i), len(swing_lows))
                state.internal_trend = "bullish"
                continue

            completed_lows = [
                s for s in swings
                if s.kind == "low"
                and s.confirmed_ltl_index is not None
                and s.confirmed_ltl_index >= s.confirmed_index
                and s.confirmed_ltl_index <= i
                and s.pivot_index > origin.pivot_index
                and _external_swing_is_unbroken(df, s, i)
            ]
            completed = _select_external_low(completed_lows)
            if completed is not None:
                state.external_low = completed
                state.transition_origin_low = None
                bearish_transition_low_watermark = None
                rebuild_internal(i, origin.pivot_index)
                hi_ptr = next((j for j, s in enumerate(swing_highs) if s.confirmed_index > i), len(swing_highs))
                lo_ptr = next((j for j, s in enumerate(swing_lows) if s.confirmed_index > i), len(swing_lows))
                continue

            if bearish_transition_low_watermark is not None and closes[i] < bearish_transition_low_watermark:
                bearish_transition_low_watermark = float(lows[i])
                state.external_high = _select_external_high(
                    _eligible_external_candidates(
                        df, swings, "high", origin.pivot_index, i
                    )
                )
                rebuild_internal(i, origin.pivot_index)
                hi_ptr = next((j for j, s in enumerate(swing_highs) if s.confirmed_index > i), len(swing_highs))
                lo_ptr = next((j for j, s in enumerate(swing_lows) if s.confirmed_index > i), len(swing_lows))
                continue

        else:
            # Cold-start and normal-state initialization: higher-tier,
            # causally confirmed, unbroken swings only.
            if state.external_high is None:
                state.external_high = _select_external_high(
                    _eligible_external_candidates(df, swings, "high", 0, i)
                )
            if state.external_low is None:
                state.external_low = _select_external_low(
                    _eligible_external_candidates(df, swings, "low", 0, i)
                )

            # External breaks are checked independently of internal pointers.
            if state.external_high is not None and closes[i] > state.external_high.price:
                broken = state.external_high
                classify_external_break("bullish", broken, i)
                state.external_high = None
                state.internal_high = None
                state.internal_low = None
                state.transition_origin_high = broken
                state.transition_origin_low = None
                bullish_transition_high_watermark = float(highs[i])
                bearish_transition_low_watermark = None
                state.external_low = _select_external_low(
                    _eligible_external_candidates(
                        df, swings, "low", broken.pivot_index, i
                    )
                )
                completed = _select_external_high(
                    _eligible_external_candidates(
                        df, swings, "high", broken.pivot_index + 1, i
                    )
                )
                if completed is not None:
                    state.external_high = completed
                    state.transition_origin_high = None
                    bullish_transition_high_watermark = None
                rebuild_internal(i, broken.pivot_index)
                hi_ptr = next((j for j, s in enumerate(swing_highs) if s.confirmed_index > i), len(swing_highs))
                lo_ptr = next((j for j, s in enumerate(swing_lows) if s.confirmed_index > i), len(swing_lows))
                state.internal_trend = "bullish"
                continue

            if state.external_low is not None and closes[i] < state.external_low.price:
                broken = state.external_low
                classify_external_break("bearish", broken, i)
                state.external_low = None
                state.internal_high = None
                state.internal_low = None
                state.transition_origin_low = broken
                state.transition_origin_high = None
                bearish_transition_low_watermark = float(lows[i])
                bullish_transition_high_watermark = None
                state.external_high = _select_external_high(
                    _eligible_external_candidates(
                        df, swings, "high", broken.pivot_index, i
                    )
                )
                completed = _select_external_low(
                    _eligible_external_candidates(
                        df, swings, "low", broken.pivot_index + 1, i
                    )
                )
                if completed is not None:
                    state.external_low = completed
                    state.transition_origin_low = None
                    bearish_transition_low_watermark = None
                rebuild_internal(i, broken.pivot_index)
                hi_ptr = next((j for j, s in enumerate(swing_highs) if s.confirmed_index > i), len(swing_highs))
                lo_ptr = next((j for j, s in enumerate(swing_lows) if s.confirmed_index > i), len(swing_lows))
                state.internal_trend = "bearish"
                continue

        # Internal breaks remain distinct unless an external break above
        # already consumed the same directional move.
        if state.internal_high is not None and closes[i] > state.internal_high.price:
            broken = state.internal_high
            kind = "CHOCH" if state.internal_trend == "bearish" else "BOS"
            state.events.append(StructureEvent(
                kind, i, df.index[i], "bullish", broken, "internal",
                precondition_checked=True,
            ))
            state.internal_trend = "bullish"
            state.internal_high = None
        elif state.internal_low is not None and closes[i] < state.internal_low.price:
            broken = state.internal_low
            kind = "CHOCH" if state.internal_trend == "bullish" else "BOS"
            state.events.append(StructureEvent(
                kind, i, df.index[i], "bearish", broken, "internal",
                precondition_checked=True,
            ))
            state.internal_trend = "bearish"
            state.internal_low = None

    return state


# ---------------------------------------------------------------------------
# CISD (Change in State of Delivery) + CISD-driven Order Blocks (Domain 2)
# ---------------------------------------------------------------------------

def _candle_direction(opens: np.ndarray, closes: np.ndarray, i: int) -> Optional[Direction]:
    if closes[i] > opens[i]:
        return "bullish"
    if closes[i] < opens[i]:
        return "bearish"
    return None  # doji -- neither extends nor breaks a run


def _check_isolated_displacement(df: pd.DataFrame, fvgs: list[FVG],
                                  run_start: int, current_idx: int,
                                  run_direction: Direction) -> Optional[int]:
    """
    Domain 3 spec: Isolated-displacement exception.
    Within an extended same-direction run, if a single candle prints an outsized,
    high-momentum move that creates an FVG entirely within its own span, that
    candle is an institutional displacement injection.

    Instead of keeping the reference line anchored all the way back at the run's
    first candle, the reference shifts to this outlier candle's open -- treating
    the pre-outlier move as absorbed and redefining the new delivery baseline.

    Returns the index of the outlier candle, or None if no isolated displacement.
    """
    if current_idx - run_start < 2:
        return None  # Needs some run history to qualify as an isolated event

    # Check if the candle created an FVG starting at or around its index
    for f in fvgs:
        if f.direction == run_direction and f.start_index == current_idx - 1:
            # Verify the candle itself was an outsized move (body > 1.5x average body of the run)
            run_bodies = [abs(df["close"].iloc[k] - df["open"].iloc[k])
                          for k in range(run_start, current_idx)]
            if run_bodies:
                avg_body = sum(run_bodies) / len(run_bodies)
                current_body = abs(df["close"].iloc[current_idx] - df["open"].iloc[current_idx])
                if current_body > 1.5 * avg_body:
                    return current_idx
    return None


def detect_cisd_events(df: pd.DataFrame, fvgs: Optional[list[FVG]] = None) -> list[CISDEvent]:
    """
    Domain 2 & 3 spec: treats an unbroken run of consecutive same-direction
    candles as one macro candle. The reference line is the OPENING price of the
    run's FIRST candle -- unless shifted by an isolated displacement candle (Domain 3).
    A CISD confirms the instant a candle's body closes past that line.
    """
    events, _ = _detect_cisd_events_with_state(df, fvgs=fvgs)
    return events


def current_cisd_reference(df: pd.DataFrame, fvgs: Optional[list[FVG]] = None) -> Optional[dict]:
    """
    The live, still-unconfirmed reference line as of the last candle in
    `df` -- i.e. what a NEW CISD would need to break right now.
    """
    _, state = _detect_cisd_events_with_state(df, fvgs=fvgs)
    return state


def _detect_cisd_events_with_state(df: pd.DataFrame, fvgs: Optional[list[FVG]] = None):
    opens = df["open"].values
    closes = df["close"].values
    n = len(df)
    events = []

    if n == 0:
        return events, None

    # bootstrap: find the first non-doji candle to seed the reference
    start = 0
    while start < n and _candle_direction(opens, closes, start) is None:
        start += 1
    if start >= n:
        return events, None

    ref_direction = _candle_direction(opens, closes, start)
    ref_open = opens[start]
    ref_start_index = start
    ref_end_index = start
    exception_applied = False

    for i in range(start + 1, n):
        d = _candle_direction(opens, closes, i)
        if d is None:
            continue  # doji -- ignore, doesn't extend or break the run
        if d == ref_direction:
            # Check for isolated displacement exception (Domain 3)
            if fvgs:
                outlier = _check_isolated_displacement(df, fvgs, ref_start_index, i, ref_direction)
                if outlier is not None:
                    ref_open = opens[outlier]
                    ref_start_index = outlier
                    exception_applied = True

            ref_end_index = i  # run extends
            continue

        # opposite-direction candle -- test for a CISD breach
        crossed = (closes[i] < ref_open) if ref_direction == "bullish" else (closes[i] > ref_open)
        if crossed:
            events.append(CISDEvent(
                index=i, time=df.index[i], direction=d,
                reference_open=ref_open,
                run_start_index=ref_start_index, run_end_index=ref_end_index,
                exception_checked=True,
            ))
            # new leg begins, anchored to this confirming candle
            ref_direction = d
            ref_open = opens[i]
            ref_start_index = i
            ref_end_index = i
            exception_applied = False
        # else: failed reversal attempt -- reference left unchanged

    state = {
        "direction": ref_direction,
        "reference_open": ref_open,
        "run_start_index": ref_start_index,
        "run_end_index": ref_end_index,
    }
    return events, state


def _find_inversion_fvg(df: pd.DataFrame, fvgs: list[FVG], event: CISDEvent,
                         opposite_direction: Direction) -> Optional[FVG]:
    """
    Looks for an existing, OLDER FVG (formed before this CISD's confirming
    candle) on the OPPOSITE side to the new delivery direction -- the gap
    left behind by the leg that traded INTO this level. An inversion is
    confirmed when the CISD-confirming candle's body close fully closes
    through that gap's far edge, converting former support into
    resistance (or vice versa). This is the mechanically-checkable path
    for validating a rapid (1-2 candle) CISD, per the confirmed spec.
    """
    close = df["close"].iloc[event.index]
    candidates = [f for f in fvgs if f.direction == opposite_direction and f.end_index < event.index]
    candidates.sort(key=lambda f: f.start_index, reverse=True)  # most recent first
    for f in candidates:
        if opposite_direction == "bullish" and close < f.bottom:
            return f
        if opposite_direction == "bearish" and close > f.top:
            return f
    return None


def identify_order_blocks_from_cisd(df: pd.DataFrame, cisd_events: list[CISDEvent],
                                     fvgs: list[FVG], swings: Optional[list[Swing]] = None,
                                     equal_tolerance_pips: float = 0.0005,
                                     decision_index: Optional[int] = None) -> list[OrderBlock]:
    """
    Builds and validates Order Blocks per the Domain 2 spec: the OB candle
    is always the run's first candle (the CISD reference candle) from the
    leg that just got broken -- not the largest-range candle, not the
    last candle before the flip.

    Validation implemented:
    - Non-rapid runs (3+ candles): the FVG requirement.
    - Rapid runs (1-2 candles): Inversion FVG or pending confirmation.

    Invalidation implemented:
    - 50% Mean Threshold breach (subsequent body closes past midpoint).
    - Trap Liquidity: OB sitting directly on/under clean equal highs/lows.
    - Prior mitigation: already tapped and departed.
    """
    highs = df["high"].values
    lows = df["low"].values
    closes = df["close"].values
    n = len(df)
    cutoff = n - 1 if decision_index is None else decision_index
    if (isinstance(cutoff, bool) or not isinstance(cutoff, int)
            or cutoff < 0 or cutoff >= n):
        raise ValueError("decision_index must be an in-range integer")
    blocks = []

    for event in cisd_events:
        if event.index > cutoff:
            continue
        ob_index = event.run_start_index
        ob_direction = event.direction  # bullish CISD -> bullish (buy) OB, etc.
        ob_high = highs[ob_index]
        ob_low = lows[ob_index]
        mean_threshold = (ob_high + ob_low) / 2

        run_length = event.run_end_index - event.run_start_index + 1
        is_rapid = run_length <= 2

        # --- Domain 2 Invalidation Rule 2: "Trap" Liquidity ---
        is_trap = False
        trap_reason = ""
        if swings:
            eligible_trap_swings = [
                swing for swing in swings
                if swing.confirmed_index <= event.index
            ]
            eq_clusters = detect_equal_levels(
                eligible_trap_swings, tolerance_pips=equal_tolerance_pips
            )
            for c in eq_clusters:
                if ob_direction == "bullish" and c["kind"] == "low":
                    diff = ob_low - c["price"]
                    if -equal_tolerance_pips <= diff <= (equal_tolerance_pips * 3):
                        is_trap = True
                        trap_reason = f"Bullish OB sits on equal lows @ {c['price']:.5f} (trap liquidity)"
                        break
                elif ob_direction == "bearish" and c["kind"] == "high":
                    diff = c["price"] - ob_high
                    if -equal_tolerance_pips <= diff <= (equal_tolerance_pips * 3):
                        is_trap = True
                        trap_reason = f"Bearish OB sits under equal highs @ {c['price']:.5f} (trap liquidity)"
                        break

        # --- FVG requirement: must exist within the displacement leg
        # (run_start_index -> confirming candle), on the OB's own direction
        fvg = None
        for f in fvgs:
            if (f.direction == ob_direction
                    and event.run_start_index <= f.start_index
                    and f.end_index <= event.index):
                fvg = f
                break

        ifvg = None
        pending_confirmation = False
        if fvg is None and is_rapid:
            opposite = "bearish" if ob_direction == "bullish" else "bullish"
            ifvg = _find_inversion_fvg(df, fvgs, event, opposite)
            if ifvg is None:
                pending_confirmation = True

        ob = OrderBlock(
            index=ob_index, time=df.index[ob_index], high=ob_high, low=ob_low,
            direction=ob_direction, fvg=fvg, fvg_checked=True,
            htf_context_checked=False,
            is_trap=is_trap, trap_reason=trap_reason,
            is_rapid=is_rapid, ifvg=ifvg, pending_confirmation=pending_confirmation,
            cisd_event=event,
            alt_entry_price=(df["open"].iloc[event.index] if is_rapid and fvg is None else None),
        )

        # --- scan forward for mitigation and 50%-threshold invalidation ---
        for j in range(event.index + 1, cutoff + 1):
            touched = lows[j] <= ob_high and highs[j] >= ob_low
            if touched and not ob.mitigated:
                ob.mitigated = True
                ob.mitigated_index = j

            if ob_direction == "bullish":
                breached = closes[j] < mean_threshold
            else:
                breached = closes[j] > mean_threshold
            if breached and not ob.invalidated:
                ob.invalidated = True
                ob.invalidated_index = j
                break  # once invalidated, no further state changes matter

        blocks.append(ob)

    return blocks


# ---------------------------------------------------------------------------
# Unified typed HTF PD-array provider (Domain 4 / KT-004)
# ---------------------------------------------------------------------------

def classify_order_block_inversions(
    df: pd.DataFrame,
    order_blocks: list[OrderBlock],
    swings: list[Swing],
) -> tuple[list[BreakerBlock], list[MitigationBlock]]:
    """Classify distal-edge OB inversions using Decision 4's CISD-run linkage."""
    breakers: list[BreakerBlock] = []
    mitigations: list[MitigationBlock] = []

    for ob in order_blocks:
        event = ob.cisd_event
        if event is None:
            continue
        # An OB becomes an inverted array only on a close through its distal edge.
        inversion_index = None
        for i in range(event.index + 1, len(df)):
            close = float(df["close"].iloc[i])
            breached = close < ob.low if ob.direction == "bullish" else close > ob.high
            if breached:
                inversion_index = i
                break
        if inversion_index is None:
            continue

        required_kind = "high" if ob.direction == "bearish" else "low"
        run_start = event.run_start_index
        origin_candidates = [
            swing for swing in swings
            if swing.kind == required_kind
            and run_start <= swing.pivot_index <= event.index
            and swing.confirmed_index <= event.index
        ]
        origin_swing = max(origin_candidates, key=lambda s: s.pivot_index) if origin_candidates else None
        valid_breaker = False
        selected_sweep = None

        if origin_swing is not None:
            prior_opposing = [
                swing for swing in swings
                if swing.kind != origin_swing.kind
                and swing.pivot_index < origin_swing.pivot_index
                and swing.confirmed_index <= origin_swing.confirmed_index
            ]
            prior_opposing_swing = (
                max(prior_opposing, key=lambda s: s.pivot_index)
                if prior_opposing else None
            )

            if prior_opposing_swing is not None:
                pool_kind = "low" if ob.direction == "bullish" else "high"
                sweep_candidates = [
                    swing for swing in swings
                    if swing.kind == pool_kind
                    and swing.pivot_index < ob.candle_index
                    and swing.confirmed_index <= ob.candle_index
                ]
                candidate_sweeps = []
                # Decision 4 uses the full structural leg interval; do not
                # inherit the ordinary 20-candle strategy sweep-age setting.
                decision_for_sweep = ob.index + 2
                if decision_for_sweep < len(df):
                    for pool_swing in sweep_candidates:
                        pool = LiquidityPool(
                            id=f"decision4:{pool_kind}:{pool_swing.pivot_index}:{pool_swing.confirmed_index}",
                            price=float(pool_swing.price),
                            kind=pool_kind,
                            confirmed_index=pool_swing.confirmed_index,
                        )
                        # Replay candidate candles chronologically. This lets the
                        # first wick touch be recognized as the sweep itself instead
                        # of being mistaken for an earlier mitigation while testing
                        # a later candidate.
                        for candidate_index in range(pool.confirmed_index, ob.index + 1):
                            sweep = detect_liquidity_sweep(
                                df, pool, ob.direction,
                                decision_index=candidate_index + 2,
                                max_sweep_age=2,
                            )
                            if sweep is not None:
                                candidate_sweeps.append(sweep)
                                break
                            if pool.is_consumed:
                                break

                candidate_sweeps.sort(
                    key=lambda item: (
                        item.sweep_index, item.confirmed_index, item.pool.id
                    ),
                    reverse=True,
                )
                for sweep in candidate_sweeps:
                    no_intervening_same_side = not any(
                        swing.kind == origin_swing.kind
                        and swing.confirmed_index <= inversion_index
                        and sweep.sweep_index < swing.pivot_index < origin_swing.pivot_index
                        for swing in swings
                    )
                    if (
                        prior_opposing_swing.pivot_index <= sweep.sweep_index <= ob.candle_index
                        and no_intervening_same_side
                        and sweep.confirmed_index <= inversion_index
                        and sweep.pool.confirmed_index <= sweep.sweep_index
                    ):
                        valid_breaker = True
                        selected_sweep = sweep
                        break

        if valid_breaker and origin_swing is not None and selected_sweep is not None:
            breakers.append(BreakerBlock(
                source_ob=ob, inversion_index=inversion_index,
                origin_swing=origin_swing, sweep=selected_sweep,
            ))
        else:
            mitigations.append(MitigationBlock(
                source_ob=ob, inversion_index=inversion_index,
            ))

    return breakers, mitigations


def build_htf_pd_array_provider(
    timeframes: dict[str, tuple[pd.DataFrame, list[FVG]]],
) -> HTFPDArrayProvider:
    """Build and causally evaluate typed FVG/OB/BB/MB arrays for each HTF."""
    provider = HTFPDArrayProvider()
    for timeframe, (df, fvgs) in timeframes.items():
        if df.empty:
            continue
        swings = detect_swings(df, fvgs)
        for fvg in fvgs:
            provider.add(HTFPDArray.from_fvg(
                fvg, timeframe, formed_time=df.index[fvg.end_index]
            ))

        events = detect_cisd_events(df, fvgs=fvgs)
        order_blocks = identify_order_blocks_from_cisd(
            df, events, fvgs, swings=swings
        )
        breakers, mitigations = classify_order_block_inversions(
            df, order_blocks, swings
        )

        source_ob_arrays = []
        for ob in order_blocks:
            # Trap and FVG/rapid-path eligibility are known at CISD confirmation.
            # Do not drop an OB because a later candle invalidated it: retain
            # that lifecycle timestamp so earlier decision points remain valid.
            if ob.is_trap or (ob.fvg_checked and ob.fvg is None and ob.ifvg is None):
                continue
            array = HTFPDArray.from_order_block(
                ob, timeframe, formed_time=df.index[ob.confirmed_index]
            )
            provider.add(array)
            source_ob_arrays.append((array, ob))

        for block in breakers:
            provider.add(HTFPDArray.from_breaker(
                block, timeframe, formed_time=df.index[block.inversion_index]
            ))
        for block in mitigations:
            provider.add(HTFPDArray.from_mitigation(
                block, timeframe, formed_time=df.index[block.inversion_index]
            ))

        provider.update_timeframe(timeframe, df, len(df) - 1)
        for array, ob in source_ob_arrays:
            if ob.invalidated_index is None:
                continue
            source_time = df.index[ob.invalidated_index]
            if (array.invalidation_time is None
                    or source_time < array.invalidation_time):
                array.invalidated = True
                array.valid = False
                array.invalidation_index = ob.invalidated_index
                array.invalidation_time = source_time
    return provider

