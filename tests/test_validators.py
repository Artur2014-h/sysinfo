"""Tests for validation and formatting helpers."""

from __future__ import annotations

import math
import unittest

from utils import formatting, validators


class ValidatorTests(unittest.TestCase):
    def test_text_or_none(self) -> None:
        self.assertIsNone(validators.text_or_none(None))
        self.assertIsNone(validators.text_or_none("   "))
        self.assertEqual(validators.text_or_none("  hello  "), "hello")
        self.assertEqual(validators.text_or_none(42), "42")

    def test_non_negative_number(self) -> None:
        errors: list[str] = []
        self.assertIsNone(validators.non_negative_number(None, "x", errors))
        self.assertEqual(errors, [])
        self.assertEqual(validators.non_negative_number(0, "x", errors), 0.0)
        self.assertEqual(validators.non_negative_number(1.5, "x", errors), 1.5)
        self.assertIsNone(validators.non_negative_number(-1, "x", errors))
        self.assertIsNone(validators.non_negative_number(True, "x", errors))
        self.assertIsNone(validators.non_negative_number("1", "x", errors))
        self.assertIsNone(validators.non_negative_number(math.nan, "x", errors))
        self.assertIsNone(validators.non_negative_number(math.inf, "x", errors))
        self.assertEqual(len(errors), 5)

    def test_non_negative_int(self) -> None:
        errors: list[str] = []
        self.assertEqual(validators.non_negative_int(0, "x", errors), 0)
        self.assertEqual(validators.non_negative_int(10.0, "x", errors), 10)
        self.assertIsNone(validators.non_negative_int(10.5, "x", errors))
        self.assertIsNone(validators.non_negative_int(-1, "x", errors))
        self.assertIsNone(validators.non_negative_int(True, "x", errors))
        self.assertIsNone(validators.non_negative_int("10", "x", errors))
        self.assertEqual(len(errors), 4)

    def test_percentage(self) -> None:
        errors: list[str] = []
        self.assertEqual(validators.percentage(0, "p", errors), 0.0)
        self.assertEqual(validators.percentage(100, "p", errors), 100.0)
        self.assertEqual(validators.percentage(12.345, "p", errors), 12.35)
        self.assertIsNone(validators.percentage(100.1, "p", errors))
        self.assertIsNone(validators.percentage(-0.1, "p", errors))
        self.assertEqual(len(errors), 2)

    def test_validate_report_document(self) -> None:
        good = {
            "schema_version": "1.0",
            "tool_version": "0.1.0",
            "generated_at": "2026-01-01T00:00:00Z",
            "sections": {"cpu": {"status": "ok", "data": {}, "errors": []}},
        }
        self.assertEqual(validators.validate_report_document(good), [])
        self.assertTrue(validators.validate_report_document([]))
        self.assertTrue(validators.validate_report_document({}))
        broken = {
            "schema_version": "1.0",
            "tool_version": "0.1.0",
            "generated_at": "2026-01-01T00:00:00Z",
            "sections": {"cpu": {"status": "weird", "data": {}, "errors": "no"}},
        }
        problems = validators.validate_report_document(broken)
        self.assertEqual(len(problems), 2)


class FormattingTests(unittest.TestCase):
    def test_display_value(self) -> None:
        self.assertEqual(formatting.display_value(None), "Unknown")
        self.assertEqual(formatting.display_value("  "), "Unknown")
        self.assertEqual(formatting.display_value(True), "Yes")
        self.assertEqual(formatting.display_value(False), "No")
        self.assertEqual(formatting.display_value(" CPU "), "CPU")

    def test_human_bytes(self) -> None:
        self.assertEqual(formatting.human_bytes(None), "Unknown")
        self.assertEqual(formatting.human_bytes(-1), "Unknown")
        self.assertEqual(formatting.human_bytes(512), "512 B")
        self.assertEqual(formatting.human_bytes(1024), "1.00 KiB")
        self.assertEqual(formatting.human_bytes(1536), "1.50 KiB")
        self.assertEqual(formatting.human_bytes(1024**3), "1.00 GiB")

    def test_human_percent_and_frequency(self) -> None:
        self.assertEqual(formatting.human_percent(None), "Unknown")
        self.assertEqual(formatting.human_percent(50), "50.0%")
        self.assertEqual(formatting.human_frequency_mhz(None), "Unknown")
        self.assertEqual(formatting.human_frequency_mhz(800), "800 MHz")
        self.assertEqual(formatting.human_frequency_mhz(2400), "2.40 GHz")

    def test_format_table(self) -> None:
        table = formatting.format_table(
            ["Name", "Value"],
            [["alpha", 1], ["b", 200]],
            aligns=["l", "r"],
        )
        lines = table.splitlines()
        self.assertEqual(len(lines), 4)
        self.assertTrue(lines[0].startswith("Name"))
        self.assertIn("alpha", lines[2])
        self.assertTrue(lines[2].endswith("  1"))
        self.assertEqual(formatting.format_table(["A"], []), "")


if __name__ == "__main__":
    unittest.main()
