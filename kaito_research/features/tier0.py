"""Tier 0 facts. Primitives do not complete the sequence.

The order is liquidity sweep, then displacement, then the displacement fair
value gap, then the 50% interaction. tier0_sequence_completed is false even
when every one of those facts is present. A verified wick is not a setup.

Ordered proof is sequence.validate_tier0_sequence. That result does not
flip this flag. It is a research classification, not an entry.
"""

from __future__ import annotations

from dataclasses import dataclass

from kaito_research.features.fvg import FairValueGap
from kaito_research.features.types import FeatureRefusal

STEP_NAMES = (
    "liquidity_sweep",
    "displacement",
    "displacement_fvg",
    "fvg_50_percent_interaction",
)


@dataclass(frozen=True)
class Tier0Facts:
    liquidity_sweep: str
    displacement: str
    displacement_fvg: str
    fvg_50_percent_interaction: str
    steps_not_established: tuple[str, ...]
    tier0_sequence_completed: bool
    reason: str

    def __post_init__(self) -> None:
        if self.tier0_sequence_completed is not False:
            raise FeatureRefusal("invalid_caller_argument")
        if self.reason != "primitives_do_not_complete_tier0":
            raise FeatureRefusal("invalid_caller_argument")


def _flag(established: bool) -> str:
    if established is True:
        return "established"
    if established is False:
        return "not_established"
    raise FeatureRefusal("invalid_caller_argument")


def tier0_facts(
    *,
    sweep_taken: bool,
    displacement_met: bool,
    displacement_bar_id: str | None,
    fvg: FairValueGap | None,
    midpoint_touched: bool,
) -> Tier0Facts:
    """Record which steps are present. Completion stays false."""
    if not isinstance(sweep_taken, bool) or not isinstance(displacement_met, bool):
        raise FeatureRefusal("invalid_caller_argument")
    if not isinstance(midpoint_touched, bool):
        raise FeatureRefusal("invalid_caller_argument")
    gap_formed = fvg is not None and fvg.direction != "none"
    linked = (
        gap_formed
        and displacement_bar_id is not None
        and fvg is not None
        and displacement_bar_id == fvg.middle_bar_id
    )
    states = {
        "liquidity_sweep": sweep_taken is True,
        "displacement": displacement_met is True,
        "displacement_fvg": linked,
        "fvg_50_percent_interaction": gap_formed and midpoint_touched is True,
    }
    missing = tuple(name for name in STEP_NAMES if not states[name])
    return Tier0Facts(
        liquidity_sweep=_flag(states["liquidity_sweep"]),
        displacement=_flag(states["displacement"]),
        displacement_fvg=_flag(states["displacement_fvg"]),
        fvg_50_percent_interaction=_flag(states["fvg_50_percent_interaction"]),
        steps_not_established=missing,
        tier0_sequence_completed=False,
        reason="primitives_do_not_complete_tier0",
    )
