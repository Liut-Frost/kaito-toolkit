"""Coverage reports from memory and a local directory listing.

Live history is not measured here. This module does not open a connection.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

_WAREHOUSE_CANDIDATES = ("data/bars", "data/ohlc")


@dataclass(frozen=True)
class RepositoryCoverage:
    root: str
    warehouse_present: bool
    warehouse_paths: tuple[str, ...]
    live_history: str


def inspect_repository(root: Path | None = None) -> RepositoryCoverage:
    """Look for a local OHLC directory under the toolkit root.

    Absence is not a measured empty market. live_history stays not_measured.
    """
    repo = Path(__file__).resolve().parents[1] if root is None else Path(root)
    found = tuple(
        relative
        for relative in _WAREHOUSE_CANDIDATES
        if (repo / relative).is_dir()
    )
    return RepositoryCoverage(
        root=str(repo),
        warehouse_present=bool(found),
        warehouse_paths=found,
        live_history="not_measured",
    )
