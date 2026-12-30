"""Tests for the command-line entry point."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import main
from tests.test_reports import sample_report
from utils.logging_setup import configure_logging


class CliTests(unittest.TestCase):
    def tearDown(self) -> None:
        # Close any handlers left over from tests that used real logging.
        configure_logging(None)

    def test_console_output_with_process_limit(self) -> None:
        stdout = io.StringIO()
        with patch("main.configure_logging"), patch(
            "main.collect_all", return_value=sample_report()
        ), redirect_stdout(stdout):
            code = main.run(["--top", "2"])
        self.assertEqual(code, 0)
        text = stdout.getvalue()
        self.assertIn("System Information Report", text)
        self.assertIn("Hostname: PC-Тест", text)
        self.assertIn("Showing 2 of 5 processes", text)
        self.assertNotIn("ProcE", text)

    def test_console_top_zero_shows_all_processes(self) -> None:
        stdout = io.StringIO()
        with patch("main.configure_logging"), patch(
            "main.collect_all", return_value=sample_report()
        ), redirect_stdout(stdout):
            code = main.run(["--format", "console", "--top", "0"])
        self.assertEqual(code, 0)
        text = stdout.getvalue()
        self.assertNotIn("Showing", text)
        for name in ("ProcA", "ProcB", "ProcC", "ProcD", "ProcE"):
            self.assertIn(name, text)

    def test_json_file_is_utf8_full_and_ignores_top(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "report.json"
            stdout = io.StringIO()
            with patch("main.configure_logging"), patch(
                "main.collect_all", return_value=sample_report()
            ), redirect_stdout(stdout):
                code = main.run(
                    ["--format", "json", "--top", "1", "--output", str(out_path)]
                )
            self.assertEqual(code, 0)
            self.assertEqual(stdout.getvalue(), "")
            raw = out_path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
            self.assertNotIn(b"\r\n", raw)
            text = raw.decode("utf-8")
            self.assertIn("PC-Тест", text)
            parsed = json.loads(text)
            self.assertEqual(parsed, sample_report())
            self.assertEqual(len(parsed["sections"]["processes"]["data"]["processes"]), 5)

    def test_txt_file_with_limit_is_utf8(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "report.txt"
            with patch("main.configure_logging"), patch(
                "main.collect_all", return_value=sample_report()
            ), redirect_stdout(io.StringIO()):
                code = main.run(
                    ["--format", "txt", "--top", "2", "--output", str(out_path)]
                )
            self.assertEqual(code, 0)
            raw = out_path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
            self.assertNotIn(b"\r\n", raw)
            text = raw.decode("utf-8")
            self.assertIn("PC-Тест", text)
            self.assertIn("Showing 2 of 5 processes", text)
            self.assertNotIn("ProcE", text)

    def test_invalid_arguments_exit_with_code_2(self) -> None:
        with patch("main.collect_all") as collect:
            for argv in (
                ["--format", "xml"],
                ["--top", "-1"],
                ["--top", "abc"],
            ):
                with self.subTest(argv=argv):
                    stderr = io.StringIO()
                    with redirect_stderr(stderr):
                        with self.assertRaises(SystemExit) as ctx:
                            main.run(argv)
                    self.assertEqual(ctx.exception.code, 2)
            collect.assert_not_called()

    def test_collection_failure_returns_1(self) -> None:
        stderr = io.StringIO()
        with patch("main.configure_logging"), patch(
            "main.collect_all", side_effect=RuntimeError("collector exploded")
        ), self.assertLogs("sysinfo", level="ERROR"), redirect_stderr(stderr):
            code = main.run([])
        self.assertEqual(code, 1)
        self.assertIn("report collection failed", stderr.getvalue())

    def test_invalid_report_returns_1(self) -> None:
        stderr = io.StringIO()
        with patch("main.configure_logging"), patch(
            "main.collect_all", return_value={}
        ), self.assertLogs("sysinfo", level="ERROR"), redirect_stderr(stderr):
            code = main.run([])
        self.assertEqual(code, 1)
        self.assertIn("Report validation failed", stderr.getvalue())

    def test_rendering_failure_returns_1(self) -> None:
        stderr = io.StringIO()
        with patch("main.configure_logging"), patch(
            "main.collect_all", return_value=sample_report()
        ), patch("main.render_json", side_effect=RuntimeError("render exploded")), self.assertLogs(
            "sysinfo", level="ERROR"
        ), redirect_stderr(stderr):
            code = main.run(["--format", "json"])
        self.assertEqual(code, 1)
        self.assertIn("report rendering failed", stderr.getvalue())

    def test_output_write_failure_returns_1(self) -> None:
        stderr = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing-dir" / "report.json"
            with patch("main.configure_logging"), patch(
                "main.collect_all", return_value=sample_report()
            ), self.assertLogs("sysinfo", level="ERROR"), redirect_stderr(stderr):
                code = main.run(["--format", "json", "--output", str(missing)])
        self.assertEqual(code, 1)
        self.assertIn("could not write output file", stderr.getvalue())

    def test_log_file_receives_debug_records_in_utf8(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "logs" / "sysinfo.log"
            out_path = Path(tmp) / "report.json"
            with patch("main.collect_all", return_value=sample_report()), redirect_stdout(
                io.StringIO()
            ):
                code = main.run(
                    [
                        "--format",
                        "json",
                        "--output",
                        str(out_path),
                        "--log-file",
                        str(log_path),
                    ]
                )
            self.assertEqual(code, 0)
            configure_logging(None)  # release the log file before temp cleanup
            raw = log_path.read_bytes()
            text = raw.decode("utf-8")
            self.assertIn("Report completed successfully", text)
            self.assertIn("DEBUG", text)
            self.assertIn("sysinfo.main", text)

    def test_unwritable_log_file_returns_1(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stderr = io.StringIO()
            with patch("main.collect_all") as collect, redirect_stderr(stderr):
                code = main.run(["--log-file", tmp, "--output", str(Path(tmp) / "out.json")])
            self.assertEqual(code, 1)
            self.assertIn("could not configure logging", stderr.getvalue())
            collect.assert_not_called()

    def test_utf8_stdio_reconfiguration(self) -> None:
        class FakeStream:
            def __init__(self) -> None:
                self.calls: list[dict[str, str]] = []

            def reconfigure(self, **kwargs: str) -> None:
                self.calls.append(kwargs)

        fake_out = FakeStream()
        fake_err = FakeStream()
        with patch.object(main.sys, "stdout", fake_out), patch.object(
            main.sys, "stderr", fake_err
        ):
            main.configure_utf8_stdio()
        expected = [{"encoding": "utf-8", "errors": "replace"}]
        self.assertEqual(fake_out.calls, expected)
        self.assertEqual(fake_err.calls, expected)


if __name__ == "__main__":
    unittest.main()
