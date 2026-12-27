"""The candle contract and causal foundation stay off the execution path."""

from __future__ import annotations

import subprocess
import unittest
from pathlib import Path


_ROOT = Path(__file__).resolve().parents[2]
_PACKAGE = _ROOT / "kaito_baseline"
_NEEDLES = (
    "MetaTrader5",
    "requests",
    "urllib",
    "socket",
    "fractal_engine",
    "trade_math",
    "smt",
    "session_filter",
    "MT5_MCP_TOKEN",
    "order_send",
    "trade_close",
)
_STAGE_2A = (
    "bars.py",
    "clock.py",
    "coverage.py",
    "symbols.py",
)
_CAUSAL = (
    "causal.py",
    "delivery.py",
    "gaps.py",
    "pipeline.py",
    "pools.py",
    "tier0.py",
)
_LATER_STAGE_FILES = (
    "events.py",
    "swings.py",
    "sweeps.py",
    "fvgs.py",
    "levels.py",
    "sequence.py",
    "gates.py",
    "replay.py",
    "verify.py",
)
_STRATEGY_WORDS = (
    "displacement",
    "liquidity",
    "killzone",
    "order_block",
    "order block",
    "cisd",
    "eligible",
)


class BoundaryTests(unittest.TestCase):
    def test_package_files_are_the_stage_2a_modules(self) -> None:
        names = sorted(path.name for path in _PACKAGE.glob("*.py"))
        self.assertEqual(names, sorted(("__init__.py",) + _STAGE_2A + _CAUSAL))
        for name in _LATER_STAGE_FILES:
            self.assertFalse((_PACKAGE / name).exists(), name)

    def test_package_source_has_no_forbidden_substrings(self) -> None:
        sources = list(_PACKAGE.glob("*.py"))
        self.assertEqual(len(sources), len(_STAGE_2A) + len(_CAUSAL) + 1)
        for path in sources:
            text = path.read_text(encoding="utf-8")
            for needle in _NEEDLES:
                self.assertNotIn(needle, text, f"{path.name} contains {needle}")
        for name in _STAGE_2A:
            lowered = (_PACKAGE / name).read_text(encoding="utf-8").lower()
            for word in _STRATEGY_WORDS:
                self.assertNotIn(word, lowered, f"{name} contains {word}")

    def test_tracked_diff_is_empty(self) -> None:
        for args in (
            ["git", "diff", "--exit-code"],
            ["git", "diff", "--cached", "--exit-code"],
        ):
            completed = subprocess.run(
                args,
                cwd=_ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                completed.returncode,
                0,
                completed.stdout + completed.stderr,
            )


if __name__ == "__main__":
    unittest.main()
