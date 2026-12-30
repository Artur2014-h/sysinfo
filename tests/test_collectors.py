"""Tests for collectors, including isolation, fallbacks and data-contract rules."""

from __future__ import annotations

import json
import socket
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import psutil

from collector import (
    bios,
    computer,
    cpu,
    gpu,
    memory,
    motherboard,
    network,
    processes,
    python_info,
    software,
    storage,
    windows,
)
from collector import build_report, collect_results
from collector.base import SectionResult, ok, unavailable
from tests.test_reports import sample_report
from utils import registry
from utils.cim import CimError


def _addr(
    family: int, address: str, netmask: str | None = None, **extra: object
) -> SimpleNamespace:
    return SimpleNamespace(family=family, address=address, netmask=netmask, **extra)


class IsolationTests(unittest.TestCase):
    def test_collect_results_isolates_exceptions_and_invalid_results(self) -> None:
        def boom() -> SectionResult:
            raise RuntimeError("boom")

        with self.assertLogs("sysinfo.collector", level="ERROR"):
            results = collect_results(
                [
                    ("ok", lambda: ok("ok", {"x": 1})),
                    ("boom", boom),
                    ("bad", lambda: "not a section"),  # type: ignore[return-value,arg-type]
                ]
            )
        by_name = {result.name: result for result in results}
        self.assertEqual(by_name["ok"].status, "ok")
        self.assertEqual(by_name["boom"].status, "unavailable")
        self.assertIn("boom", by_name["boom"].errors[0])
        self.assertIsNone(by_name["boom"].data)
        self.assertEqual(by_name["bad"].status, "unavailable")
        self.assertIn("SectionResult", by_name["bad"].errors[0])

    def test_build_report_envelope_and_unknown_none(self) -> None:
        document = build_report([ok("a", {"value": None})], generated_at="2026-01-02T03:04:05Z")
        self.assertEqual(document["schema_version"], "1.0")
        self.assertEqual(document["tool_version"], "0.1.0")
        self.assertEqual(document["generated_at"], "2026-01-02T03:04:05Z")
        self.assertEqual(
            document["sections"]["a"], {"status": "ok", "data": {"value": None}, "errors": []}
        )


class ComputerTests(unittest.TestCase):
    def test_collect_success(self) -> None:
        with patch("collector.computer.platform.node", return_value="HOST"), patch(
            "collector.computer.getpass.getuser", return_value="user"
        ):
            result = computer.collect()
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.data, {"hostname": "HOST", "username": "user"})

    def test_collect_partial_when_user_unavailable(self) -> None:
        with patch("collector.computer.platform.node", return_value="HOST"), patch(
            "collector.computer.getpass.getuser", side_effect=OSError("no user")
        ), self.assertLogs("sysinfo.collector.computer", level="WARNING"):
            result = computer.collect()
        self.assertEqual(result.status, "partial")
        self.assertEqual(result.data["hostname"], "HOST")
        self.assertIsNone(result.data["username"])
        self.assertTrue(any("User name is unavailable" in error for error in result.errors))


class WindowsTests(unittest.TestCase):
    def test_release_from_build(self) -> None:
        self.assertEqual(windows.release_from_build(10240), "Windows 10")
        self.assertEqual(windows.release_from_build(19045), "Windows 10")
        self.assertEqual(windows.release_from_build(22000), "Windows 11")
        self.assertEqual(windows.release_from_build(22631), "Windows 11")
        self.assertIsNone(windows.release_from_build(7601))
        self.assertIsNone(windows.release_from_build(None))

    def test_normalize_architecture(self) -> None:
        self.assertEqual(windows.normalize_architecture("AMD64"), "64-bit (x64)")
        self.assertEqual(windows.normalize_architecture("arm64"), "ARM64")
        self.assertEqual(windows.normalize_architecture("x86"), "32-bit (x86)")
        self.assertEqual(windows.normalize_architecture("something"), "something")
        self.assertIsNone(windows.normalize_architecture("  "))
        self.assertIsNone(windows.normalize_architecture(None))

    def test_collect_windows_11_from_cim_build(self) -> None:
        row = {
            "Caption": "Windows 11 Pro",
            "Version": "10.0.22631",
            "BuildNumber": "22631",
        }
        with patch("collector.windows.query_cim_one", return_value=row), patch(
            "collector.windows._architecture", return_value="64-bit (x64)"
        ):
            result = windows.collect()
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.data["release"], "Windows 11")
        self.assertEqual(result.data["build"], "22631")
        self.assertEqual(result.data["version"], "10.0.22631")

    def test_collect_falls_back_to_platform_when_cim_fails(self) -> None:
        with patch(
            "collector.windows.query_cim_one", side_effect=CimError("no powershell")
        ), patch(
            "collector.windows.platform.win32_edition", return_value="Core"
        ), patch(
            "collector.windows.platform.version", return_value="10.0.19045"
        ), patch(
            "collector.windows._architecture", return_value="64-bit (x64)"
        ), self.assertLogs("sysinfo.collector.windows", level="WARNING"):
            result = windows.collect()
        self.assertEqual(result.status, "partial")
        self.assertEqual(result.data["build"], "19045")
        self.assertEqual(result.data["release"], "Windows 10")
        self.assertEqual(result.data["edition"], "Core")
        self.assertTrue(any("CIM Windows query failed" in error for error in result.errors))


class CpuTests(unittest.TestCase):
    def test_collect_success(self) -> None:
        def fake_cpu_count(logical: bool = True) -> int:
            return 8 if logical else 4

        with patch("collector.cpu.query_cim", return_value=[{"Name": "Test CPU"}]), patch(
            "collector.cpu.psutil.cpu_count", side_effect=fake_cpu_count
        ), patch(
            "collector.cpu.psutil.cpu_freq", return_value=SimpleNamespace(current=2400.126)
        ), patch("collector.cpu.psutil.cpu_percent", return_value=12.345):
            result = cpu.collect()
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.data["model"], "Test CPU")
        self.assertEqual(result.data["physical_cores"], 4)
        self.assertEqual(result.data["logical_cores"], 8)
        self.assertEqual(result.data["frequency_mhz"], 2400.13)
        self.assertEqual(result.data["load_percent"], 12.35)

    def test_collect_partial_when_cim_fails_but_psutil_works(self) -> None:
        def fake_cpu_count(logical: bool = True) -> int:
            return 4 if logical else 2

        with patch("collector.cpu.query_cim", side_effect=CimError("no powershell")), patch(
            "collector.cpu.platform.processor", return_value="Fallback CPU"
        ), patch("collector.cpu.psutil.cpu_count", side_effect=fake_cpu_count), patch(
            "collector.cpu.psutil.cpu_freq", return_value=SimpleNamespace(current=1800.0)
        ), patch("collector.cpu.psutil.cpu_percent", return_value=5.0), self.assertLogs(
            "sysinfo.collector.cpu", level="WARNING"
        ):
            result = cpu.collect()
        self.assertEqual(result.status, "partial")
        self.assertEqual(result.data["model"], "Fallback CPU")
        self.assertTrue(any("CIM CPU query failed" in error for error in result.errors))


class MemoryTests(unittest.TestCase):
    def test_collect_success(self) -> None:
        vm = SimpleNamespace(total=16_000, available=4_000, used=12_000, percent=75.0)
        with patch("collector.memory.psutil.virtual_memory", return_value=vm):
            result = memory.collect()
        self.assertEqual(result.status, "ok")
        self.assertEqual(
            result.data,
            {
                "total_bytes": 16_000,
                "available_bytes": 4_000,
                "used_bytes": 12_000,
                "percent": 75.0,
            },
        )

    def test_collect_rejects_available_greater_than_total(self) -> None:
        vm = SimpleNamespace(total=100, available=200, used=50, percent=50.0)
        with patch("collector.memory.psutil.virtual_memory", return_value=vm):
            result = memory.collect()
        self.assertEqual(result.status, "partial")
        self.assertIsNone(result.data["available_bytes"])
        self.assertEqual(result.data["used_bytes"], 50)
        self.assertTrue(any("exceeds total" in error for error in result.errors))

    def test_collect_unavailable_on_psutil_error(self) -> None:
        with patch(
            "collector.memory.psutil.virtual_memory", side_effect=OSError("denied")
        ), self.assertLogs("sysinfo.collector.memory", level="WARNING"):
            result = memory.collect()
        self.assertEqual(result.status, "unavailable")
        self.assertIsNone(result.data)


class GpuTests(unittest.TestCase):
    def test_parse_memory_value(self) -> None:
        self.assertEqual(gpu.parse_memory_value(1024), 1024)
        self.assertIsNone(gpu.parse_memory_value(0))
        self.assertIsNone(gpu.parse_memory_value(-5))
        self.assertIsNone(gpu.parse_memory_value(True))
        self.assertEqual(gpu.parse_memory_value(bytes([0, 0, 0, 64])), 1024**3)
        eight_gib = (8 * 1024**3).to_bytes(8, "little")
        self.assertEqual(gpu.parse_memory_value(eight_gib), 8 * 1024**3)
        self.assertIsNone(gpu.parse_memory_value(b"\x01\x02"))
        self.assertIsNone(gpu.parse_memory_value("1024"))
        self.assertIsNone(gpu.parse_memory_value(None))

    def test_registry_reader_prefers_qw_and_handles_binary(self) -> None:
        values = {
            ("0000", "DriverDesc"): "GPU A",
            ("0000", "HardwareInformation.qwMemorySize"): 8 * 1024**3,
            ("0000", "HardwareInformation.MemorySize"): (1 * 1024**3).to_bytes(4, "little"),
            ("0001", "DriverDesc"): "GPU B",
            ("0001", "HardwareInformation.MemorySize"): (2 * 1024**3).to_bytes(4, "little"),
        }

        def fake_read(root: int, path: str, name: str, view: int = 0) -> object:
            subkey = path.rsplit("\\", 1)[-1]
            return values.get((subkey, name))

        with patch(
            "collector.gpu.registry.enum_subkeys", return_value=["0000", "Properties", "0001"]
        ), patch("collector.gpu.registry.read_value", side_effect=fake_read):
            entries = gpu._read_registry_adapters()
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0]["driver_desc"], "GPU A")
        self.assertEqual(entries[0]["vram_bytes"], 8 * 1024**3)
        self.assertEqual(entries[0]["source"], "registry_qwMemorySize")
        self.assertEqual(entries[1]["driver_desc"], "GPU B")
        self.assertEqual(entries[1]["vram_bytes"], 2 * 1024**3)
        self.assertEqual(entries[1]["source"], "registry_MemorySize")

    def _cim_row(self, adapter_ram: object = 1024**3) -> dict[str, object]:
        return {
            "Name": "Test GPU",
            "DriverVersion": "1.2.3",
            "DriverDate": "2024-01-02",
            "AdapterRAM": adapter_ram,
        }

    def test_collect_prefers_registry_qw_over_cim(self) -> None:
        entries = [
            {
                "driver_desc": "Test GPU",
                "vram_bytes": 8 * 1024**3,
                "source": "registry_qwMemorySize",
            }
        ]
        with patch("collector.gpu._read_registry_adapters", return_value=entries), patch(
            "collector.gpu.query_cim", return_value=[self._cim_row(512 * 1024**2)]
        ):
            result = gpu.collect()
        self.assertEqual(result.status, "ok")
        adapter = result.data["adapters"][0]
        self.assertEqual(adapter["vram_bytes"], 8 * 1024**3)
        self.assertEqual(adapter["vram_source"], "registry_qwMemorySize")
        self.assertFalse(adapter["vram_may_be_capped"])

    def test_collect_prefers_registry_memory_size_over_cim(self) -> None:
        entries = [
            {"driver_desc": "test gpu", "vram_bytes": 2 * 1024**3, "source": "registry_MemorySize"}
        ]
        with patch("collector.gpu._read_registry_adapters", return_value=entries), patch(
            "collector.gpu.query_cim", return_value=[self._cim_row(512 * 1024**2)]
        ):
            result = gpu.collect()
        self.assertEqual(result.status, "ok")
        adapter = result.data["adapters"][0]
        self.assertEqual(adapter["vram_bytes"], 2 * 1024**3)
        self.assertEqual(adapter["vram_source"], "registry_MemorySize")

    def test_collect_falls_back_to_cim_adapter_ram(self) -> None:
        with patch("collector.gpu._read_registry_adapters", return_value=[]), patch(
            "collector.gpu.query_cim", return_value=[self._cim_row(1024**3)]
        ):
            result = gpu.collect()
        self.assertEqual(result.status, "ok")
        adapter = result.data["adapters"][0]
        self.assertEqual(adapter["vram_bytes"], 1024**3)
        self.assertEqual(adapter["vram_source"], "cim_AdapterRAM")
        self.assertTrue(adapter["vram_may_be_capped"])

    def test_collect_ambiguous_registry_match_falls_back_to_cim(self) -> None:
        entries = [
            {
                "driver_desc": "Test GPU",
                "vram_bytes": 4 * 1024**3,
                "source": "registry_qwMemorySize",
            },
            {
                "driver_desc": "Test GPU",
                "vram_bytes": 8 * 1024**3,
                "source": "registry_qwMemorySize",
            },
        ]
        with patch("collector.gpu._read_registry_adapters", return_value=entries), patch(
            "collector.gpu.query_cim", return_value=[self._cim_row(512 * 1024**2)]
        ):
            result = gpu.collect()
        self.assertEqual(result.status, "ok")
        adapter = result.data["adapters"][0]
        self.assertEqual(adapter["vram_bytes"], 512 * 1024**2)
        self.assertEqual(adapter["vram_source"], "cim_AdapterRAM")
        self.assertTrue(adapter["vram_may_be_capped"])

    def test_collect_missing_vram_is_unknown_and_partial(self) -> None:
        row = self._cim_row(None)
        with patch("collector.gpu._read_registry_adapters", return_value=[]), patch(
            "collector.gpu.query_cim", return_value=[row]
        ):
            result = gpu.collect()
        self.assertEqual(result.status, "partial")
        adapter = result.data["adapters"][0]
        self.assertIsNone(adapter["vram_bytes"])
        self.assertIsNone(adapter["vram_source"])
        self.assertIsNone(adapter["vram_may_be_capped"])
        self.assertTrue(any("Video memory is unavailable" in error for error in result.errors))

    def test_collect_cim_failure_uses_registry_only(self) -> None:
        entries = [
            {
                "driver_desc": "Registry GPU",
                "vram_bytes": 4 * 1024**3,
                "source": "registry_qwMemorySize",
            }
        ]
        with patch("collector.gpu._read_registry_adapters", return_value=entries), patch(
            "collector.gpu.query_cim", side_effect=CimError("no powershell")
        ), self.assertLogs("sysinfo.collector.gpu", level="WARNING"):
            result = gpu.collect()
        self.assertEqual(result.status, "partial")
        adapter = result.data["adapters"][0]
        self.assertEqual(adapter["name"], "Registry GPU")
        self.assertIsNone(adapter["driver_version"])
        self.assertEqual(adapter["vram_bytes"], 4 * 1024**3)
        self.assertTrue(any("CIM GPU query failed" in error for error in result.errors))

    def test_collect_cim_failure_without_registry_is_unavailable(self) -> None:
        with patch("collector.gpu._read_registry_adapters", return_value=[]), patch(
            "collector.gpu.query_cim", side_effect=CimError("no powershell")
        ), self.assertLogs("sysinfo.collector.gpu", level="WARNING"):
            result = gpu.collect()
        self.assertEqual(result.status, "unavailable")
        self.assertIsNone(result.data)


class MotherboardBiosTests(unittest.TestCase):
    def test_motherboard_success(self) -> None:
        with patch(
            "collector.motherboard.query_cim_one",
            return_value={"Manufacturer": "Vendor", "Product": "Board"},
        ):
            result = motherboard.collect()
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.data, {"manufacturer": "Vendor", "model": "Board"})

    def test_motherboard_unavailable_on_cim_error(self) -> None:
        with patch(
            "collector.motherboard.query_cim_one", side_effect=CimError("no powershell")
        ), self.assertLogs("sysinfo.collector.motherboard", level="WARNING"):
            result = motherboard.collect()
        self.assertEqual(result.status, "unavailable")
        self.assertIsNone(result.data)

    def test_bios_success(self) -> None:
        row = {
            "Manufacturer": "Vendor",
            "SMBIOSBIOSVersion": "1.2.3",
            "ReleaseDate": "2023-05-06",
        }
        with patch("collector.bios.query_cim_one", return_value=row):
            result = bios.collect()
        self.assertEqual(result.status, "ok")
        self.assertEqual(
            result.data,
            {"manufacturer": "Vendor", "version": "1.2.3", "release_date": "2023-05-06"},
        )

    def test_bios_partial_when_date_missing(self) -> None:
        row = {"Manufacturer": "Vendor", "SMBIOSBIOSVersion": "1.2.3", "ReleaseDate": None}
        with patch("collector.bios.query_cim_one", return_value=row):
            result = bios.collect()
        self.assertEqual(result.status, "partial")
        self.assertIsNone(result.data["release_date"])
        self.assertTrue(any("release date" in error.lower() for error in result.errors))


class StorageTests(unittest.TestCase):
    def test_normalize_types_and_classification(self) -> None:
        self.assertEqual(storage.normalize_media_type("SSD"), "SSD")
        self.assertEqual(storage.normalize_media_type(4), "SSD")
        self.assertEqual(storage.normalize_media_type("HDD"), "HDD")
        self.assertIsNone(storage.normalize_media_type("Unspecified"))
        self.assertIsNone(storage.normalize_media_type(0))
        self.assertIsNone(storage.normalize_media_type(None))
        self.assertEqual(storage.normalize_bus_type("NVMe"), "NVMe")
        self.assertEqual(storage.normalize_bus_type(17), "NVMe")
        self.assertEqual(storage.normalize_bus_type("USB"), "USB")
        self.assertIsNone(storage.normalize_bus_type(0))
        self.assertEqual(storage.classify_disk_type("SSD", "NVMe"), "NVMe")
        self.assertEqual(storage.classify_disk_type("HDD", "SATA"), "HDD")
        self.assertEqual(storage.classify_disk_type("SSD", "SATA"), "SSD")
        self.assertEqual(storage.classify_disk_type("SSD", "USB"), "SSD")
        self.assertEqual(storage.classify_disk_type(None, "NVMe"), "NVMe")
        self.assertIsNone(storage.classify_disk_type("Unspecified", "USB"))
        self.assertIsNone(storage.classify_disk_type(None, None))

    def test_merge_physical_disks_and_unknown_type_is_not_guessed(self) -> None:
        physical = [
            {
                "FriendlyName": "Disk A",
                "MediaType": "SSD",
                "BusType": "NVMe",
                "Size": 1000,
                "DeviceId": "0",
            },
            {
                "FriendlyName": "Disk B",
                "MediaType": "Unspecified",
                "BusType": "USB",
                "Size": 2000,
                "DeviceId": "1",
            },
        ]
        cim = [
            {"Index": 0, "Model": "Ignored Model", "Size": 999},
            {"Index": 2, "Model": "Fallback Disk", "Size": 3000},
        ]
        disks, errors = storage.merge_physical_disks(physical, cim)
        by_id = {disk["device_id"]: disk for disk in disks}
        self.assertEqual(set(by_id), {"0", "1", "2"})
        self.assertEqual(by_id["0"]["model"], "Disk A")
        self.assertEqual(by_id["0"]["type"], "NVMe")
        self.assertEqual(by_id["0"]["type_source"], "Get-PhysicalDisk")
        self.assertEqual(by_id["0"]["size_bytes"], 1000)
        self.assertIsNone(by_id["1"]["type"])
        self.assertEqual(by_id["1"]["bus_type"], "USB")
        self.assertIsNone(by_id["1"]["media_type"])
        self.assertIsNone(by_id["1"]["type_source"])
        self.assertIsNone(by_id["2"]["type"])
        self.assertEqual(by_id["2"]["model"], "Fallback Disk")
        self.assertEqual(by_id["2"]["size_bytes"], 3000)
        self.assertTrue(any("Disk B" in error for error in errors))
        self.assertTrue(any("Fallback Disk" in error for error in errors))

    def test_collect_storage_success_with_typed_disk_and_partition(self) -> None:
        physical_rows = [
            {
                "FriendlyName": "Test HDD",
                "MediaType": "HDD",
                "BusType": "SATA",
                "Size": 1000,
                "DeviceId": "0",
            }
        ]
        part = SimpleNamespace(device="C:\\", mountpoint="C:\\", fstype="NTFS")
        usage = SimpleNamespace(total=1000, used=400, free=600, percent=40.0)
        with patch("collector.storage.run_powershell_json", return_value=physical_rows), patch(
            "collector.storage.query_cim", return_value=[]
        ), patch("collector.storage.psutil.disk_partitions", return_value=[part]), patch(
            "collector.storage.psutil.disk_usage", return_value=usage
        ):
            result = storage.collect()
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.data["physical_disks"][0]["type"], "HDD")
        self.assertEqual(result.data["partitions"][0]["percent"], 40.0)
        self.assertEqual(result.data["partitions"][0]["mountpoint"], "C:\\")

    def test_collect_storage_falls_back_when_get_physical_disk_fails(self) -> None:
        cim_rows = [
            {
                "Index": 0,
                "Model": "Fallback",
                "Size": 1000,
                "InterfaceType": "SCSI",
                "MediaType": "Fixed hard disk media",
            }
        ]
        with patch(
            "collector.storage.run_powershell_json", side_effect=CimError("not available")
        ), patch("collector.storage.query_cim", return_value=cim_rows), patch(
            "collector.storage.psutil.disk_partitions", return_value=[]
        ), self.assertLogs("sysinfo.collector.storage", level="WARNING"):
            result = storage.collect()
        self.assertEqual(result.status, "partial")
        disk = result.data["physical_disks"][0]
        self.assertEqual(disk["model"], "Fallback")
        self.assertIsNone(disk["type"])
        self.assertIsNone(disk["type_source"])
        self.assertTrue(any("Get-PhysicalDisk failed" in error for error in result.errors))

    def test_collect_partitions_handles_usage_error(self) -> None:
        part = SimpleNamespace(device="E:\\", mountpoint="E:\\", fstype=None)
        with patch("collector.storage.psutil.disk_partitions", return_value=[part]), patch(
            "collector.storage.psutil.disk_usage", side_effect=OSError("not ready")
        ):
            partitions, errors = storage.collect_partitions()
        self.assertEqual(len(partitions), 1)
        self.assertIsNone(partitions[0]["total_bytes"])
        self.assertIsNone(partitions[0]["fstype"])
        self.assertTrue(any("Disk usage is unavailable" in error for error in errors))
        self.assertTrue(any("Filesystem type is unavailable" in error for error in errors))

    def test_physical_disk_script_avoids_forbidden_tools(self) -> None:
        lowered = storage._PHYSICAL_DISK_SCRIPT.lower()
        self.assertIn("get-physicaldisk", lowered)
        self.assertNotIn("wmic", lowered)
        self.assertNotIn("win32_product", lowered)


class NetworkTests(unittest.TestCase):
    def test_collect_uses_only_allowlisted_fields(self) -> None:
        addrs = {
            "Ethernet": [
                _addr(psutil.AF_LINK, "AA-BB-CC-DD-EE-FF", broadcast="secret-broadcast"),
                _addr(socket.AF_INET, "192.0.2.10", "255.255.255.0"),
                _addr(socket.AF_INET, "10.0.0.5", "255.0.0.0"),
                _addr(socket.AF_INET6, "fe80::1", None),
            ],
            "Wi-Fi": [
                _addr(psutil.AF_LINK, "11-22-33-44-55-66"),
                _addr(socket.AF_INET, "198.51.100.7", "255.255.255.0"),
            ],
        }
        stats = {
            "Ethernet": SimpleNamespace(isup=True, speed=1000, mtu=1500),
            "Wi-Fi": SimpleNamespace(isup=False, speed=0, mtu=1500),
        }
        with patch("collector.network.psutil.net_if_addrs", return_value=addrs), patch(
            "collector.network.psutil.net_if_stats", return_value=stats
        ):
            result = network.collect()
        self.assertEqual(result.status, "ok")
        self.assertEqual(len(result.data["interfaces"]), 2)
        ethernet = result.data["interfaces"][0]
        self.assertEqual(
            set(ethernet), {"name", "mac_address", "addresses", "is_up", "speed_mbps", "mtu"}
        )
        self.assertEqual(ethernet["name"], "Ethernet")
        self.assertEqual(ethernet["mac_address"], "AA-BB-CC-DD-EE-FF")
        self.assertEqual(
            ethernet["addresses"][0],
            {"family": "IPv4", "address": "192.0.2.10", "netmask": "255.255.255.0"},
        )
        self.assertEqual(
            ethernet["addresses"][2],
            {"family": "IPv6", "address": "fe80::1", "netmask": None},
        )
        for interface in result.data["interfaces"]:
            for address in interface["addresses"]:
                self.assertEqual(set(address), {"family", "address", "netmask"})
        wifi = result.data["interfaces"][1]
        self.assertIsNone(wifi["speed_mbps"])
        serialized = json.dumps(result.data, ensure_ascii=False).lower()
        for forbidden in (
            "broadcast",
            "ssid",
            "password",
            "passphrase",
            "pre-shared",
            "psk",
            "secret",
            "wlan",
        ):
            self.assertNotIn(forbidden, serialized)

    def test_collect_partial_when_one_interface_has_no_stats(self) -> None:
        addrs = {
            "Ethernet": [_addr(socket.AF_INET, "192.0.2.10", "255.255.255.0")],
            "Wi-Fi": [_addr(socket.AF_INET, "198.51.100.7", "255.255.255.0")],
        }
        stats = {"Ethernet": SimpleNamespace(isup=True, speed=1000, mtu=1500)}
        with patch("collector.network.psutil.net_if_addrs", return_value=addrs), patch(
            "collector.network.psutil.net_if_stats", return_value=stats
        ):
            result = network.collect()
        self.assertEqual(result.status, "partial")
        self.assertTrue(any("Wi-Fi" in error for error in result.errors))

    def test_collect_unavailable_on_address_error(self) -> None:
        with patch(
            "collector.network.psutil.net_if_addrs", side_effect=OSError("denied")
        ), self.assertLogs("sysinfo.collector.network", level="WARNING"):
            result = network.collect()
        self.assertEqual(result.status, "unavailable")
        self.assertIsNone(result.data)

    def test_network_module_does_not_reference_wifi_tools(self) -> None:
        with open(network.__file__, encoding="utf-8") as handle:
            source = handle.read().lower()
        self.assertNotIn("netsh", source)
        self.assertNotIn("wlan", source)
        self.assertNotIn("password", source)
        self.assertNotIn("ssid", source)


class FakeProcess:
    def __init__(
        self,
        pid: int,
        name: str = "proc.exe",
        username: str | None = "DOM\\user",
        rss: int = 100,
        cpu: float = 1.0,
        status: str = "running",
        *,
        initial_cpu_error: Exception | None = None,
        cpu_error: Exception | None = None,
        name_error: Exception | None = None,
        status_error: Exception | None = None,
    ) -> None:
        self.pid = pid
        self._name = name
        self._username = username
        self._rss = rss
        self._cpu = cpu
        self._status = status
        self._initial_cpu_error = initial_cpu_error
        self._cpu_error = cpu_error
        self._name_error = name_error
        self._status_error = status_error
        self._cpu_calls = 0

    def cpu_percent(self, interval: float | None = None) -> float:
        self._cpu_calls += 1
        error = self._initial_cpu_error if self._cpu_calls == 1 else self._cpu_error
        if error is not None:
            raise error
        return self._cpu

    def name(self) -> str | None:
        if self._name_error is not None:
            raise self._name_error
        return self._name

    def username(self) -> str | None:
        return self._username

    def memory_info(self) -> SimpleNamespace:
        return SimpleNamespace(rss=self._rss)

    def status(self) -> str | None:
        if self._status_error is not None:
            raise self._status_error
        return self._status


class ProcessTests(unittest.TestCase):
    def test_collect_processes_keeps_accessible_and_handles_permission_errors(self) -> None:
        fake_processes = [
            FakeProcess(10, name="alpha.exe", cpu=12.5, rss=1024),
            FakeProcess(
                20,
                name="hidden.exe",
                name_error=psutil.AccessDenied(20),
                cpu=250.0,
                rss=50,
                status="sleeping",
            ),
            FakeProcess(30, name_error=psutil.NoSuchProcess(30)),
            FakeProcess(40, status_error=psutil.NoSuchProcess(40)),
            FakeProcess(
                50,
                name="system.exe",
                initial_cpu_error=psutil.AccessDenied(50),
                cpu_error=psutil.AccessDenied(50),
                rss=10,
            ),
            FakeProcess(60, initial_cpu_error=psutil.NoSuchProcess(60)),
            FakeProcess(70, name="zero.exe", rss=0, cpu=0.0, username=None, status=None),
        ]
        with patch("collector.processes.psutil.process_iter", return_value=fake_processes), patch(
            "collector.processes.time.sleep"
        ) as sleep:
            records = processes.collect_processes()
        sleep.assert_called_once_with(processes._CPU_SAMPLE_SECONDS)
        self.assertEqual([record["pid"] for record in records], [10, 20, 50, 70])
        by_pid = {record["pid"]: record for record in records}
        self.assertEqual(
            set(by_pid[10]),
            {"pid", "name", "username", "cpu_percent", "memory_rss_bytes", "status"},
        )
        self.assertEqual(by_pid[10]["cpu_percent"], 12.5)
        self.assertIsNone(by_pid[20]["name"])
        self.assertEqual(by_pid[20]["cpu_percent"], 250.0)
        self.assertIsNone(by_pid[50]["cpu_percent"])
        self.assertEqual(by_pid[50]["memory_rss_bytes"], 10)
        self.assertEqual(by_pid[70]["memory_rss_bytes"], 0)
        self.assertIsNone(by_pid[70]["username"])

    def test_collect_section_and_empty_case(self) -> None:
        with patch(
            "collector.processes.psutil.process_iter", return_value=[FakeProcess(1)]
        ), patch("collector.processes.time.sleep"):
            result = processes.collect()
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.data["process_count"], 1)
        with patch("collector.processes.psutil.process_iter", return_value=[]):
            empty = processes.collect()
        self.assertEqual(empty.status, "unavailable")


class SoftwareTests(unittest.TestCase):
    def test_normalize_install_date(self) -> None:
        self.assertEqual(software.normalize_install_date("20240115"), "2024-01-15")
        self.assertEqual(software.normalize_install_date(20240115), "2024-01-15")
        self.assertEqual(software.normalize_install_date("2024-01-15"), "2024-01-15")
        self.assertEqual(software.normalize_install_date("20241340"), "20241340")
        self.assertIsNone(software.normalize_install_date(None))
        self.assertIsNone(software.normalize_install_date("  "))

    def test_merge_entries_deduplicates_case_insensitively_and_enriches(self) -> None:
        entries = [
            {"name": "App", "version": "1.0", "publisher": "Pub", "install_date": None},
            {"name": " app ", "version": "1.0", "publisher": "pub", "install_date": "2024-01-01"},
            {"name": "App", "version": "2.0", "publisher": "Pub", "install_date": None},
            {"name": "App", "version": "1.0", "publisher": "Other", "install_date": None},
            {"name": "  ", "version": "1.0", "publisher": "Pub", "install_date": None},
        ]
        merged = software.merge_software_entries(entries)
        self.assertEqual(len(merged), 3)
        by_key = {(entry["version"], entry["publisher"]): entry for entry in merged}
        self.assertEqual(set(by_key), {("1.0", "Pub"), ("1.0", "Other"), ("2.0", "Pub")})
        shared = by_key[("1.0", "Pub")]
        self.assertEqual(shared["name"], "App")
        self.assertEqual(shared["install_date"], "2024-01-01")

    def test_collect_reads_both_views_for_hklm_and_hkcu_and_deduplicates(self) -> None:
        hklm = registry.HKEY_LOCAL_MACHINE
        hkcu = registry.HKEY_CURRENT_USER
        view64 = registry.VIEW_64
        view32 = registry.VIEW_32
        view_calls: list[tuple[int, int]] = []

        def fake_enum(root: int, path: str, view: int = 0) -> list[str]:
            view_calls.append((root, view))
            self.assertEqual(path, software._UNINSTALL_PATH)
            if root == hklm and view == view64:
                return ["A", "B", "NoName"]
            if root == hklm and view == view32:
                return ["A", "C"]
            if root == hkcu and view == view64:
                return ["D"]
            if root == hkcu and view == view32:
                return ["D"]
            raise AssertionError(f"Unexpected registry view: {root}, {view}")

        values: dict[tuple[int, str, str], str | None] = {
            (hklm, "A", "DisplayName"): "Shared App",
            (hklm, "A", "DisplayVersion"): "1.0",
            (hklm, "A", "Publisher"): "Pub",
            (hklm, "B", "DisplayName"): "64 Only App",
            (hklm, "B", "DisplayVersion"): "2.0",
            (hklm, "B", "Publisher"): "Pub",
            (hklm, "C", "DisplayName"): "32 Only App",
            (hklm, "C", "DisplayVersion"): "3.0",
            (hklm, "C", "InstallDate"): "20240115",
            (hkcu, "D", "DisplayName"): "HKCU App",
        }

        def fake_read(root: int, path: str, name: str, view: int = 0) -> str | None:
            subkey = path.rsplit("\\", 1)[-1]
            return values.get((root, subkey, name))

        with patch("collector.software.registry.enum_subkeys", side_effect=fake_enum), patch(
            "collector.software.registry.read_value", side_effect=fake_read
        ):
            result = software.collect()
        self.assertEqual(result.status, "ok")
        names = [entry["name"] for entry in result.data["installed"]]
        self.assertEqual(names, ["32 Only App", "64 Only App", "HKCU App", "Shared App"])
        self.assertEqual(
            set(view_calls),
            {(hklm, view64), (hklm, view32), (hkcu, view64), (hkcu, view32)},
        )
        self.assertEqual(len(view_calls), 4)
        by_name = {entry["name"]: entry for entry in result.data["installed"]}
        self.assertEqual(by_name["32 Only App"]["install_date"], "2024-01-15")

    def test_collect_unavailable_when_all_views_fail(self) -> None:
        with patch(
            "collector.software.registry.enum_subkeys", side_effect=OSError("denied")
        ):
            result = software.collect()
        self.assertEqual(result.status, "unavailable")
        self.assertIsNone(result.data)
        self.assertEqual(len(result.errors), 1)
        self.assertEqual(result.errors[0].count("uninstall keys are unreadable"), 4)

    def test_collect_missing_uninstall_keys_is_empty_ok(self) -> None:
        with patch("collector.software.registry.enum_subkeys", side_effect=FileNotFoundError):
            result = software.collect()
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.data, {"installed": []})


class PythonInfoTests(unittest.TestCase):
    def test_collect_packages_sorted_and_deduplicated(self) -> None:
        distributions = [
            SimpleNamespace(metadata={"Name": "zeta"}, version="1.0"),
            SimpleNamespace(metadata={"Name": "Alpha"}, version=None),
            SimpleNamespace(metadata={"Name": "alpha"}, version="1.0"),
            SimpleNamespace(metadata={}, version="1.0"),
            SimpleNamespace(metadata={"Name": "beta"}, version="2.0"),
            SimpleNamespace(metadata={"Name": "ZETA"}, version="1.0"),
        ]
        with patch("collector.python_info.metadata.distributions", return_value=distributions):
            packages, error = python_info.collect_packages()
        self.assertIsNone(error)
        self.assertIsNotNone(packages)
        assert packages is not None
        self.assertEqual(len(packages), 4)
        self.assertEqual(packages[0]["name"], "Alpha")
        self.assertEqual([item["name"] for item in packages], ["Alpha", "alpha", "beta", "zeta"])

    def test_collect_packages_error_is_reported(self) -> None:
        with patch(
            "collector.python_info.metadata.distributions", side_effect=RuntimeError("broken")
        ), self.assertLogs("sysinfo.collector.python_info", level="WARNING"):
            packages, error = python_info.collect_packages()
        self.assertIsNone(packages)
        self.assertIn("broken", error or "")

    def test_collect_success(self) -> None:
        packages = [{"name": "psutil", "version": "7.2.2"}]
        with patch(
            "collector.python_info.collect_packages", return_value=(packages, None)
        ), patch("collector.python_info.platform.python_version", return_value="3.13.14"), patch(
            "collector.python_info.platform.python_implementation", return_value="CPython"
        ), patch("collector.python_info.sys.executable", "C:\\Python\\python.exe"):
            result = python_info.collect()
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.data["version"], "3.13.14")
        self.assertEqual(result.data["implementation"], "CPython")
        self.assertEqual(result.data["executable"], "C:\\Python\\python.exe")
        self.assertEqual(result.data["packages"], packages)


class EndToEndContractTests(unittest.TestCase):
    def test_sample_report_is_json_serialisable(self) -> None:
        report = sample_report()
        parsed = json.loads(json.dumps(report, ensure_ascii=False))
        self.assertEqual(len(parsed["sections"]), 12)


if __name__ == "__main__":
    unittest.main()
