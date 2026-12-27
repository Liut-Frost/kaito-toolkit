"""Analytical names leave the broker symbol unchanged."""

from __future__ import annotations

import unittest

from kaito_baseline import analytical_symbol


class SymbolTests(unittest.TestCase):
    def test_separator_suffix_is_removed_from_the_analytical_name(self) -> None:
        self.assertEqual(analytical_symbol("EURUSD.s"), "EURUSD")
        self.assertEqual(analytical_symbol("EURUSD.S"), "EURUSD")
        self.assertEqual(analytical_symbol("GBPUSD.s"), "GBPUSD")

    def test_compact_lowercase_m_is_removed(self) -> None:
        self.assertEqual(analytical_symbol("EURUSDm"), "EURUSD")
        self.assertEqual(analytical_symbol("XAUUSDm"), "XAUUSD")

    def test_uppercase_compact_m_is_kept(self) -> None:
        self.assertEqual(analytical_symbol("EURUSDM"), "EURUSDM")
        self.assertEqual(analytical_symbol("eurusdm"), "EURUSDM")

    def test_unsuffixed_symbols_are_not_remapped(self) -> None:
        self.assertEqual(analytical_symbol("USDJPY"), "USDJPY")
        self.assertEqual(analytical_symbol("XAUUSD"), "XAUUSD")
        self.assertEqual(analytical_symbol("NAS100"), "NAS100")
        self.assertEqual(analytical_symbol("EURUSD"), "EURUSD")

    def test_empty_broker_symbol_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            analytical_symbol("")
        with self.assertRaises(ValueError):
            analytical_symbol("   ")
        with self.assertRaises(ValueError):
            analytical_symbol(None)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
