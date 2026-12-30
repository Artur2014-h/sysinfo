"""Command-line entry point for the System Information utility."""

from __future__ import annotations

import argparse
import sys
from typing import Sequence

from collector import collect_all
from reports import DEFAULT_PROCESS_LIMIT
from reports.console import render_console
from reports.json_report import render_json
from reports.txt_report import render_txt
from utils.logging_setup import configure_logging, get_logger
from utils.validators import validate_report_document

_LOGGER = get_logger(__name__)


def _non_negative_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"expected an integer, got {value!r}") from exc
    if number < 0:
        raise argparse.ArgumentTypeError("expected a non-negative integer")
    return number


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line argument parser."""
    parser = argparse.ArgumentParser(
        prog="sysinfo",
        description="Collect and display Windows system information (read-only).",
    )
    parser.add_argument(
        "--format",
        choices=("console", "json", "txt"),
        default="console",
        help="output format (default: console)",
    )
    parser.add_argument(
        "--output",
        metavar="PATH",
        help="write the report to a UTF-8 file instead of stdout",
    )
    parser.add_argument(
        "--top",
        type=_non_negative_int,
        default=DEFAULT_PROCESS_LIMIT,
        metavar="N",
        help=(
            "number of processes shown in console/TXT output (default: "
            f"{DEFAULT_PROCESS_LIMIT}; 0 means all); JSON always contains every process"
        ),
    )
    parser.add_argument(
        "--log-file",
        metavar="PATH",
        help="write debug and error logs to a UTF-8 file",
    )
    return parser


def configure_utf8_stdio() -> None:
    """Force stdout/stderr to UTF-8 so redirected output is not locale-dependent."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (AttributeError, OSError, ValueError):
                pass


def _write_output(path: str, content: str) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)


def run(argv: Sequence[str] | None = None) -> int:
    """Run the CLI with the given arguments and return a process exit code."""
    configure_utf8_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        configure_logging(args.log_file)
    except OSError as exc:
        print(f"Error: could not configure logging: {exc}", file=sys.stderr)
        return 1

    try:
        report = collect_all()
    except Exception as exc:  # noqa: BLE001 - fatal boundary
        _LOGGER.critical("Report collection failed: %s", exc, exc_info=True)
        print(f"Error: report collection failed: {exc}", file=sys.stderr)
        return 1

    problems = validate_report_document(report)
    if problems:
        message = "Report validation failed: " + "; ".join(problems)
        _LOGGER.error(message)
        print(f"Error: {message}", file=sys.stderr)
        return 1

    try:
        if args.format == "json":
            content = render_json(report)
        elif args.format == "txt":
            content = render_txt(report, top=args.top)
        else:
            content = render_console(report, top=args.top)
    except Exception as exc:  # noqa: BLE001 - fatal boundary
        _LOGGER.error("Report rendering failed: %s", exc, exc_info=True)
        print(f"Error: report rendering failed: {exc}", file=sys.stderr)
        return 1

    if args.output:
        try:
            _write_output(args.output, content)
        except OSError as exc:
            _LOGGER.error("Could not write output file %s: %s", args.output, exc)
            print(f"Error: could not write output file: {exc}", file=sys.stderr)
            return 1
    else:
        try:
            sys.stdout.write(content)
            sys.stdout.flush()
        except (OSError, UnicodeError) as exc:
            _LOGGER.error("Could not write report to stdout: %s", exc)
            return 1

    _LOGGER.debug("Report completed successfully (format=%s)", args.format)
    return 0


def main() -> int:
    """Console-script style entry point."""
    return run()


if __name__ == "__main__":
    raise SystemExit(main())
