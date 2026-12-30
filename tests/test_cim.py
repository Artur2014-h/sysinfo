"""Tests for the PowerShell/CIM bridge."""

from __future__ import annotations

import json
import subprocess
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

from utils import cim


def _completed(stdout: bytes = b"", stderr: bytes = b"", returncode: int = 0) -> SimpleNamespace:
    return SimpleNamespace(stdout=stdout, stderr=stderr, returncode=returncode)


class CimTests(unittest.TestCase):
    def test_query_cim_parses_utf8_and_normalizes_dates(self) -> None:
        payload = [
            {
                "Name": "Intel(R) UHD Graphics — тест",
                "DriverDate": "/Date(1602460800000)/",
                "Size": 1073741824,
            }
        ]
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        with patch("utils.cim.subprocess.run", return_value=_completed(raw)) as run:
            rows = cim.query_cim("Win32_VideoController", ["Name", "DriverDate"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["Name"], "Intel(R) UHD Graphics — тест")
        expected_date = datetime.fromtimestamp(1602460800, tz=timezone.utc).strftime("%Y-%m-%d")
        self.assertEqual(rows[0]["DriverDate"], expected_date)
        command = run.call_args.args[0]
        self.assertEqual(command[0], "powershell.exe")
        self.assertIn("-NoProfile", command)
        self.assertIn("-NonInteractive", command)
        script = command[-1]
        self.assertIn("Get-CimInstance -ClassName 'Win32_VideoController'", script)
        self.assertIn("'Name', 'DriverDate'", script)
        self.assertEqual(run.call_args.kwargs["timeout"], 20.0)
        self.assertFalse(run.call_args.kwargs["check"])

    def test_query_cim_single_object_is_wrapped_in_list(self) -> None:
        raw = json.dumps({"Name": "Only one"}).encode("utf-8")
        with patch("utils.cim.subprocess.run", return_value=_completed(raw)):
            rows = cim.query_cim("Win32_BaseBoard", ["Name"])
        self.assertEqual(rows, [{"Name": "Only one"}])

    def test_query_cim_empty_array_returns_empty_list(self) -> None:
        with patch("utils.cim.subprocess.run", return_value=_completed(b"[]")):
            self.assertEqual(cim.query_cim("Win32_DiskDrive"), [])

    def test_query_cim_one_returns_first_row_or_none(self) -> None:
        raw = json.dumps([{"A": 1}, {"A": 2}]).encode("utf-8")
        with patch("utils.cim.subprocess.run", return_value=_completed(raw)):
            self.assertEqual(cim.query_cim_one("Win32_BIOS"), {"A": 1})
        with patch("utils.cim.subprocess.run", return_value=_completed(b"[]")):
            self.assertIsNone(cim.query_cim_one("Win32_BIOS"))

    def test_rejects_invalid_identifiers_before_running_powershell(self) -> None:
        with patch("utils.cim.subprocess.run") as run:
            with self.assertRaises(ValueError):
                cim.query_cim("Win32_BIOS'; Remove-Item x")
            with self.assertRaises(ValueError):
                cim.query_cim("Win32_BIOS", ["Name; evil"])
            with self.assertRaises(ValueError):
                cim.query_cim("Win32_BIOS", "Name")
            run.assert_not_called()

    def test_nonzero_exit_raises_cim_error(self) -> None:
        with patch(
            "utils.cim.subprocess.run",
            return_value=_completed(stderr=b"Access denied", returncode=1),
        ):
            with self.assertRaises(cim.CimError) as ctx:
                cim.query_cim("Win32_BIOS")
        self.assertIn("Access denied", str(ctx.exception))
        self.assertIn("code 1", str(ctx.exception))

    def test_timeout_raises_cim_error(self) -> None:
        with patch(
            "utils.cim.subprocess.run",
            side_effect=subprocess.TimeoutExpired(["powershell.exe"], 20.0),
        ):
            with self.assertRaises(cim.CimError) as ctx:
                cim.query_cim("Win32_BIOS", timeout=20.0)
        self.assertIn("timed out", str(ctx.exception))

    def test_missing_powershell_raises_cim_error(self) -> None:
        with patch("utils.cim.subprocess.run", side_effect=FileNotFoundError):
            with self.assertRaises(cim.CimError):
                cim.query_cim("Win32_BIOS")

    def test_invalid_json_raises_cim_error(self) -> None:
        with patch("utils.cim.subprocess.run", return_value=_completed(b"not-json")):
            with self.assertRaises(cim.CimError):
                cim.query_cim("Win32_BIOS")

    def test_empty_output_raises_cim_error(self) -> None:
        with patch("utils.cim.subprocess.run", return_value=_completed(b"")):
            with self.assertRaises(cim.CimError):
                cim.query_cim("Win32_BIOS")

    def test_script_avoids_wmic_and_win32_product(self) -> None:
        script = cim._build_cim_script("Win32_OperatingSystem", None)
        lowered = script.lower()
        self.assertNotIn("wmic", lowered)
        self.assertNotIn("win32_product", lowered)
        self.assertIn("utf8", lowered)


if __name__ == "__main__":
    unittest.main()
