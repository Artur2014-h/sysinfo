"""Tests for console, TXT and JSON report rendering."""

from __future__ import annotations

import json
import unittest

from collector import build_report
from collector.base import ok, partial, unavailable
from reports.console import render_console
from reports.json_report import render_json
from reports.txt_report import render_txt, sort_processes


def sample_report() -> dict:
    """Return a deterministic, fully populated report document for tests."""
    results = [
        ok("computer", {"hostname": "PC-Тест", "username": "Иван"}),
        ok(
            "windows",
            {
                "edition": "Windows 10 Pro",
                "version": "10.0.19045",
                "build": "19045",
                "release": "Windows 10",
                "architecture": "64-bit (x64)",
            },
        ),
        ok(
            "cpu",
            {
                "model": "Test CPU",
                "physical_cores": 4,
                "logical_cores": 8,
                "frequency_mhz": 2400.0,
                "load_percent": 12.5,
            },
        ),
        ok(
            "memory",
            {
                "total_bytes": 16 * 1024**3,
                "available_bytes": 8 * 1024**3,
                "used_bytes": 8 * 1024**3,
                "percent": 50.0,
            },
        ),
        ok(
            "gpu",
            {
                "adapters": [
                    {
                        "name": "Test GPU",
                        "driver_version": "1.2.3",
                        "driver_date": "2024-01-02",
                        "vram_bytes": 8 * 1024**3,
                        "vram_source": "registry_qwMemorySize",
                        "vram_may_be_capped": False,
                    },
                    {
                        "name": "Fallback GPU",
                        "driver_version": "4.5.6",
                        "driver_date": "2024-02-03",
                        "vram_bytes": 1024**3,
                        "vram_source": "cim_AdapterRAM",
                        "vram_may_be_capped": True,
                    },
                ]
            },
        ),
        ok("motherboard", {"manufacturer": "TestVendor", "model": "TestBoard"}),
        ok("bios", {"manufacturer": "TestVendor", "version": "1.0", "release_date": "2023-05-06"}),
        ok(
            "storage",
            {
                "physical_disks": [
                    {
                        "model": "NVMe Disk",
                        "size_bytes": 512 * 1024**3,
                        "type": "NVMe",
                        "media_type": "SSD",
                        "bus_type": "NVMe",
                        "device_id": "0",
                        "type_source": "Get-PhysicalDisk",
                    },
                    {
                        "model": "Mystery Disk",
                        "size_bytes": None,
                        "type": None,
                        "media_type": None,
                        "bus_type": "USB",
                        "device_id": "1",
                        "type_source": None,
                    },
                ],
                "partitions": [
                    {
                        "device": "C:\\",
                        "mountpoint": "C:\\",
                        "fstype": "NTFS",
                        "total_bytes": 100,
                        "used_bytes": 40,
                        "free_bytes": 60,
                        "percent": 40.0,
                    },
                    {
                        "device": "E:\\",
                        "mountpoint": "E:\\",
                        "fstype": None,
                        "total_bytes": None,
                        "used_bytes": None,
                        "free_bytes": None,
                        "percent": None,
                    },
                ],
            },
        ),
        ok(
            "network",
            {
                "interfaces": [
                    {
                        "name": "Ethernet",
                        "mac_address": "AA-BB-CC-DD-EE-FF",
                        "addresses": [
                            {
                                "family": "IPv4",
                                "address": "192.0.2.10",
                                "netmask": "255.255.255.0",
                            },
                            {"family": "IPv6", "address": "fe80::1", "netmask": None},
                        ],
                        "is_up": True,
                        "speed_mbps": 1000,
                        "mtu": 1500,
                    },
                    {
                        "name": "Wi-Fi",
                        "mac_address": None,
                        "addresses": [],
                        "is_up": None,
                        "speed_mbps": None,
                        "mtu": None,
                    },
                ]
            },
        ),
        ok(
            "processes",
            {
                "process_count": 5,
                "processes": [
                    {
                        "pid": 1,
                        "name": "ProcA",
                        "username": "user",
                        "cpu_percent": 0.0,
                        "memory_rss_bytes": 100,
                        "status": "running",
                    },
                    {
                        "pid": 2,
                        "name": "ProcB",
                        "username": "user",
                        "cpu_percent": 0.0,
                        "memory_rss_bytes": 500,
                        "status": "running",
                    },
                    {
                        "pid": 3,
                        "name": "ProcC",
                        "username": None,
                        "cpu_percent": None,
                        "memory_rss_bytes": None,
                        "status": None,
                    },
                    {
                        "pid": 4,
                        "name": "ProcD",
                        "username": "user",
                        "cpu_percent": 50.0,
                        "memory_rss_bytes": 300,
                        "status": "running",
                    },
                    {
                        "pid": 5,
                        "name": "ProcE",
                        "username": "user",
                        "cpu_percent": 10.0,
                        "memory_rss_bytes": 300,
                        "status": "sleeping",
                    },
                ],
            },
        ),
        ok(
            "software",
            {
                "installed": [
                    {
                        "name": "App One",
                        "version": "1.0",
                        "publisher": "Pub",
                        "install_date": "2024-01-01",
                    },
                    {
                        "name": "App Two",
                        "version": None,
                        "publisher": None,
                        "install_date": None,
                    },
                ]
            },
        ),
        ok(
            "python",
            {
                "version": "3.13.14",
                "implementation": "CPython",
                "executable": "C:\\Python\\python.exe",
                "packages": [
                    {"name": "psutil", "version": "7.2.2"},
                    {"name": "pip", "version": None},
                ],
            },
        ),
    ]
    return build_report(results, generated_at="2026-01-02T03:04:05Z")


class TextReportTests(unittest.TestCase):
    def test_console_and_txt_share_layout_and_render_all_sections(self) -> None:
        report = sample_report()
        text = render_txt(report)
        self.assertEqual(render_console(report), text)
        self.assertTrue(text.endswith("\n"))
        for expected in (
            "System Information Report",
            "Tool version: 0.1.0",
            "Generated: 2026-01-02T03:04:05Z",
            "[Computer]",
            "Hostname: PC-Тест",
            "User: Иван",
            "[Windows]",
            "Release: Windows 10",
            "[CPU]",
            "Frequency: 2.40 GHz",
            "Load: 12.5%",
            "[Memory (RAM)]",
            "Total: 16.00 GiB",
            "[GPU]",
            "Driver date: 2024-01-02",
            "Video memory: 8.00 GiB [source: registry_qwMemorySize]",
            "may be capped by 32-bit CIM AdapterRAM",
            "[Motherboard]",
            "Model: TestBoard",
            "[BIOS/UEFI]",
            "Release date: 2023-05-06",
            "[Storage]",
            "NVMe Disk",
            "Mystery Disk",
            "Unknown",
            "[Network]",
            "Ethernet [up]",
            "MAC: AA-BB-CC-DD-EE-FF",
            "IPv4: 192.0.2.10/255.255.255.0",
            "Wi-Fi [Unknown]",
            "[Processes]",
            "Processes: 5",
            "ProcC",
            "[Software]",
            "Installed programs: 2",
            "App Two",
            "[Python]",
            "Implementation: CPython",
            "Installed packages: 2",
        ):
            self.assertIn(expected, text)

    def test_console_and_txt_limit_processes_sorted_by_memory(self) -> None:
        report = sample_report()
        limited = render_console(report, top=2)
        self.assertIn("Showing 2 of 5 processes", limited)
        self.assertIn("ProcB", limited)
        self.assertIn("ProcD", limited)
        self.assertNotIn("ProcE", limited)
        self.assertNotIn("ProcA", limited)
        self.assertNotIn("ProcC", limited)
        self.assertLess(limited.index("ProcB"), limited.index("ProcD"))

        unlimited = render_txt(report, top=0)
        self.assertNotIn("Showing", unlimited)
        self.assertIn("Processes: 5", unlimited)
        for name in ("ProcA", "ProcB", "ProcC", "ProcD", "ProcE"):
            self.assertIn(name, unlimited)

        above_total = render_txt(report, top=99)
        self.assertNotIn("Showing", above_total)
        self.assertIn("Processes: 5", above_total)

    def test_sort_processes_orders_none_last_and_breaks_ties(self) -> None:
        processes = sample_report()["sections"]["processes"]["data"]["processes"]
        names = [record["name"] for record in sort_processes(processes)]
        self.assertEqual(names, ["ProcB", "ProcD", "ProcE", "ProcA", "ProcC"])

    def test_partial_and_unavailable_sections_render_errors_and_unknown(self) -> None:
        report = build_report(
            [
                ok("computer", {"hostname": None, "username": "user"}),
                partial(
                    "cpu",
                    {
                        "model": "CPU",
                        "physical_cores": None,
                        "logical_cores": 4,
                        "frequency_mhz": None,
                        "load_percent": None,
                    },
                    ["CPU frequency is unavailable"],
                ),
                unavailable("gpu", "CIM GPU query failed: boom"),
            ],
            generated_at="2026-01-02T03:04:05Z",
        )
        text = render_txt(report)
        self.assertIn("Hostname: Unknown", text)
        self.assertIn("Status: partial", text)
        self.assertIn("CPU frequency is unavailable", text)
        self.assertIn("Frequency: Unknown", text)
        self.assertIn("[GPU]\nUnavailable: CIM GPU query failed: boom", text)
        self.assertIn("[Memory (RAM)]\nSection is missing from the report.", text)

    def test_render_txt_rejects_malformed_documents(self) -> None:
        with self.assertRaises(ValueError):
            render_txt([])  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            render_txt({"sections": []})


class JsonReportTests(unittest.TestCase):
    def test_json_roundtrip_full_process_list_and_unicode(self) -> None:
        report = sample_report()
        text = render_json(report)
        self.assertTrue(text.endswith("\n"))
        self.assertTrue(text.startswith("{"))
        self.assertIn("PC-Тест", text)
        self.assertNotIn("\\u0422", text)
        parsed = json.loads(text)
        self.assertEqual(parsed, report)
        self.assertEqual(len(parsed["sections"]["processes"]["data"]["processes"]), 5)
        process_list = parsed["sections"]["processes"]["data"]["processes"]
        self.assertIsNone(process_list[2]["memory_rss_bytes"])
        self.assertIsNone(parsed["sections"]["storage"]["data"]["physical_disks"][1]["type"])

    def test_json_is_valid_utf8_without_bom(self) -> None:
        text = render_json(sample_report())
        raw = text.encode("utf-8")
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
        self.assertEqual(raw.decode("utf-8"), text)

    def test_render_json_validates_structure(self) -> None:
        with self.assertRaises(ValueError):
            render_json({})
        report = sample_report()
        report["sections"]["cpu"]["status"] = "broken"
        with self.assertRaises(ValueError):
            render_json(report)


if __name__ == "__main__":
    unittest.main()
