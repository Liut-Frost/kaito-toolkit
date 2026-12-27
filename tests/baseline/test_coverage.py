"""Local warehouse listing. Live history is not measured."""

from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from kaito_baseline import inspect_repository


_ROOT = Path(__file__).resolve().parents[2]


class CoverageTests(unittest.TestCase):
    def test_toolkit_repository_has_no_ohlc_warehouse(self) -> None:
        report = inspect_repository()
        self.assertEqual(Path(report.root).resolve(), _ROOT)
        self.assertFalse((_ROOT / "data" / "bars").is_dir())
        self.assertFalse((_ROOT / "data" / "ohlc").is_dir())
        self.assertFalse(report.warehouse_present)
        self.assertEqual(report.warehouse_paths, ())
        self.assertEqual(report.live_history, "not_measured")

    def test_only_named_directories_are_a_warehouse(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".venv" / "data" / "bars").mkdir(parents=True)
            (root / "indices.json").write_text("{}", encoding="utf-8")
            absent = inspect_repository(root)
            self.assertFalse(absent.warehouse_present)
            self.assertEqual(absent.warehouse_paths, ())
            self.assertEqual(absent.live_history, "not_measured")

            (root / "data" / "bars").mkdir(parents=True)
            bars_only = inspect_repository(root)
            self.assertTrue(bars_only.warehouse_present)
            self.assertEqual(bars_only.warehouse_paths, ("data/bars",))
            self.assertEqual(bars_only.live_history, "not_measured")

            (root / "data" / "ohlc").mkdir()
            both = inspect_repository(root)
            self.assertEqual(both.warehouse_paths, ("data/bars", "data/ohlc"))
            self.assertEqual(both.live_history, "not_measured")

    def test_a_file_at_the_candidate_path_is_not_a_warehouse(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data").mkdir()
            (root / "data" / "bars").write_text("not a directory", encoding="utf-8")
            report = inspect_repository(root)
            self.assertFalse(report.warehouse_present)
            self.assertEqual(report.live_history, "not_measured")


if __name__ == "__main__":
    unittest.main()
