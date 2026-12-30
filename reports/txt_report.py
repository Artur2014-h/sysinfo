"""Plain-text report renderer used for both console output and TXT export."""

from __future__ import annotations

from typing import Any

from reports import DEFAULT_PROCESS_LIMIT
from utils.formatting import (
    UNKNOWN,
    display_value,
    format_table,
    human_bytes,
    human_frequency_mhz,
    human_percent,
)

_SECTION_TITLES = (
    ("computer", "Computer"),
    ("windows", "Windows"),
    ("cpu", "CPU"),
    ("memory", "Memory (RAM)"),
    ("gpu", "GPU"),
    ("motherboard", "Motherboard"),
    ("bios", "BIOS/UEFI"),
    ("storage", "Storage"),
    ("network", "Network"),
    ("processes", "Processes"),
    ("software", "Software"),
    ("python", "Python"),
)


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _clean_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _field(label: str, value: Any) -> str:
    return f"{label}: {display_value(value)}"


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def sort_processes(processes: list[Any]) -> list[dict[str, Any]]:
    """Sort processes by RSS descending, then CPU, name and PID for display."""
    records = [item for item in processes if isinstance(item, dict)]

    def key(record: dict[str, Any]) -> tuple[Any, ...]:
        memory = _number(record.get("memory_rss_bytes"))
        cpu = _number(record.get("cpu_percent"))
        pid = _number(record.get("pid"))
        name = (_clean_text(record.get("name")) or "").casefold()
        return (
            memory is None,
            -(memory or 0.0),
            -(cpu or 0.0),
            name,
            int(pid or 0),
        )

    return sorted(records, key=key)


def _render_computer(data: dict[str, Any]) -> list[str]:
    return [
        _field("Hostname", data.get("hostname")),
        _field("User", data.get("username")),
    ]


def _render_windows(data: dict[str, Any]) -> list[str]:
    return [
        _field("Edition", data.get("edition")),
        _field("Version", data.get("version")),
        _field("Build", data.get("build")),
        _field("Release", data.get("release")),
        _field("Architecture", data.get("architecture")),
    ]


def _render_cpu(data: dict[str, Any]) -> list[str]:
    return [
        _field("Model", data.get("model")),
        _field("Physical cores", data.get("physical_cores")),
        _field("Logical cores", data.get("logical_cores")),
        _field("Frequency", human_frequency_mhz(data.get("frequency_mhz"))),
        _field("Load", human_percent(data.get("load_percent"))),
    ]


def _render_memory(data: dict[str, Any]) -> list[str]:
    return [
        _field("Total", human_bytes(data.get("total_bytes"))),
        _field("Available", human_bytes(data.get("available_bytes"))),
        _field("Used", human_bytes(data.get("used_bytes"))),
        _field("Usage", human_percent(data.get("percent"))),
    ]


def _render_gpu(data: dict[str, Any]) -> list[str]:
    adapters = _as_list(data.get("adapters"))
    if not adapters:
        return ["No adapters reported."]
    lines: list[str] = []
    for index, raw in enumerate(adapters, start=1):
        adapter = _as_dict(raw)
        lines.append(f"Adapter {index}: {display_value(adapter.get('name'))}")
        lines.append(f"  Driver version: {display_value(adapter.get('driver_version'))}")
        lines.append(f"  Driver date: {display_value(adapter.get('driver_date'))}")
        vram = adapter.get("vram_bytes")
        source = _clean_text(adapter.get("vram_source"))
        if vram is None:
            memory_text = UNKNOWN
        else:
            memory_text = human_bytes(vram)
            if adapter.get("vram_may_be_capped") is True:
                memory_text += " (may be capped by 32-bit CIM AdapterRAM)"
            if source:
                memory_text += f" [source: {source}]"
        lines.append(f"  Video memory: {memory_text}")
    return lines


def _render_motherboard(data: dict[str, Any]) -> list[str]:
    return [
        _field("Manufacturer", data.get("manufacturer")),
        _field("Model", data.get("model")),
    ]


def _render_bios(data: dict[str, Any]) -> list[str]:
    return [
        _field("Manufacturer", data.get("manufacturer")),
        _field("Version", data.get("version")),
        _field("Release date", data.get("release_date")),
    ]


def _render_storage(data: dict[str, Any]) -> list[str]:
    lines: list[str] = ["Physical disks:"]
    disks = _as_list(data.get("physical_disks"))
    if disks:
        rows: list[list[Any]] = []
        for raw in disks:
            disk = _as_dict(raw)
            rows.append(
                [
                    display_value(disk.get("model")),
                    human_bytes(disk.get("size_bytes")),
                    display_value(disk.get("type")),
                    display_value(disk.get("bus_type")),
                    display_value(disk.get("device_id")),
                ]
            )
        lines.append(
            format_table(["Model", "Size", "Type", "Bus", "Device"], rows)
        )
    else:
        lines.append("  None reported.")

    lines.append("")
    lines.append("Partitions:")
    partitions = _as_list(data.get("partitions"))
    if partitions:
        rows = []
        for raw in partitions:
            partition = _as_dict(raw)
            mount = _clean_text(partition.get("mountpoint")) or _clean_text(
                partition.get("device")
            )
            rows.append(
                [
                    display_value(mount),
                    display_value(partition.get("fstype")),
                    human_bytes(partition.get("total_bytes")),
                    human_bytes(partition.get("used_bytes")),
                    human_bytes(partition.get("free_bytes")),
                    human_percent(partition.get("percent")),
                ]
            )
        lines.append(
            format_table(
                ["Mount", "Filesystem", "Total", "Used", "Free", "Usage"], rows
            )
        )
    else:
        lines.append("  None reported.")
    return lines


def _render_network(data: dict[str, Any]) -> list[str]:
    interfaces = _as_list(data.get("interfaces"))
    if not interfaces:
        return ["No network interfaces reported."]
    lines: list[str] = []
    for raw in interfaces:
        interface = _as_dict(raw)
        is_up = interface.get("is_up")
        state = "up" if is_up is True else "down" if is_up is False else UNKNOWN
        lines.append(f"- {display_value(interface.get('name'))} [{state}]")
        mac = _clean_text(interface.get("mac_address"))
        lines.append(f"  MAC: {mac or UNKNOWN}")
        speed = _number(interface.get("speed_mbps"))
        speed_text = f"{int(speed)} Mbps" if speed is not None else UNKNOWN
        mtu = _number(interface.get("mtu"))
        mtu_text = f"{int(mtu)}" if mtu is not None else UNKNOWN
        lines.append(f"  Speed: {speed_text}; MTU: {mtu_text}")
        addresses = _as_list(interface.get("addresses"))
        if not addresses:
            lines.append("  Addresses: Unknown")
        for raw_address in addresses:
            address = _as_dict(raw_address)
            family = display_value(address.get("family"))
            value = display_value(address.get("address"))
            netmask = _clean_text(address.get("netmask"))
            suffix = f"/{netmask}" if netmask else ""
            lines.append(f"  {family}: {value}{suffix}")
    return lines


def _render_processes(data: dict[str, Any], top: int) -> list[str]:
    processes = _as_list(data.get("processes"))
    if not processes:
        return ["No processes reported."]
    sorted_processes = sort_processes(processes)
    count_raw = data.get("process_count")
    if isinstance(count_raw, int) and count_raw >= len(sorted_processes):
        total = count_raw
    else:
        total = len(sorted_processes)
    limit = len(sorted_processes) if top <= 0 else min(top, len(sorted_processes))
    shown = sorted_processes[:limit]
    lines: list[str] = []
    if limit < total:
        lines.append(
            f"Showing {len(shown)} of {total} processes sorted by memory (RSS) descending; "
            "the full list is available in JSON export."
        )
    else:
        lines.append(f"Processes: {total}")
    rows: list[list[Any]] = []
    for process in shown:
        rows.append(
            [
                display_value(process.get("pid")),
                display_value(process.get("name")),
                display_value(process.get("username")),
                human_percent(process.get("cpu_percent")),
                human_bytes(process.get("memory_rss_bytes")),
                display_value(process.get("status")),
            ]
        )
    lines.append(
        format_table(["PID", "Name", "User", "CPU", "Memory", "Status"], rows)
    )
    return lines


def _render_software(data: dict[str, Any]) -> list[str]:
    installed = _as_list(data.get("installed"))
    if not installed:
        return ["No installed programs reported."]
    rows: list[list[Any]] = []
    for raw in installed:
        program = _as_dict(raw)
        rows.append(
            [
                display_value(program.get("name")),
                display_value(program.get("version")),
                display_value(program.get("publisher")),
                display_value(program.get("install_date")),
            ]
        )
    return [
        f"Installed programs: {len(installed)}",
        format_table(["Name", "Version", "Publisher", "Installed"], rows),
    ]


def _render_python(data: dict[str, Any]) -> list[str]:
    lines = [
        _field("Version", data.get("version")),
        _field("Implementation", data.get("implementation")),
        _field("Executable", data.get("executable")),
    ]
    packages = data.get("packages")
    if not isinstance(packages, list):
        lines.append("Installed packages: Unknown")
        return lines
    if not packages:
        lines.append("Installed packages: none reported")
        return lines
    lines.append(f"Installed packages: {len(packages)}")
    rows: list[list[Any]] = []
    for raw in packages:
        package = _as_dict(raw)
        rows.append([display_value(package.get("name")), display_value(package.get("version"))])
    lines.append(format_table(["Package", "Version"], rows))
    return lines


def _render_section_body(name: str, data: dict[str, Any], top: int) -> list[str]:
    if name == "computer":
        return _render_computer(data)
    if name == "windows":
        return _render_windows(data)
    if name == "cpu":
        return _render_cpu(data)
    if name == "memory":
        return _render_memory(data)
    if name == "gpu":
        return _render_gpu(data)
    if name == "motherboard":
        return _render_motherboard(data)
    if name == "bios":
        return _render_bios(data)
    if name == "storage":
        return _render_storage(data)
    if name == "network":
        return _render_network(data)
    if name == "processes":
        return _render_processes(data, top)
    if name == "software":
        return _render_software(data)
    if name == "python":
        return _render_python(data)
    return [f"Unsupported section: {name}"]


def render_txt(report: dict[str, Any], *, top: int = DEFAULT_PROCESS_LIMIT) -> str:
    """Render a report document as plain text for console output or TXT export.

    ``top`` limits the number of process rows shown; ``0`` means unlimited.
    The JSON export is never truncated.
    """
    if not isinstance(report, dict):
        raise ValueError("Report must be a JSON object")
    sections = report.get("sections")
    if not isinstance(sections, dict):
        raise ValueError("Report field 'sections' must be an object")

    blocks: list[str] = [
        "\n".join(
            [
                "System Information Report",
                "=========================",
                f"Generated: {display_value(report.get('generated_at'))}",
                f"Tool version: {display_value(report.get('tool_version'))}",
                f"Schema version: {display_value(report.get('schema_version'))}",
            ]
        )
    ]

    for name, title in _SECTION_TITLES:
        raw_section = sections.get(name)
        block = [f"[{title}]"]
        if not isinstance(raw_section, dict):
            block.append("Section is missing from the report.")
            blocks.append("\n".join(block))
            continue
        status = raw_section.get("status")
        errors = [str(error) for error in _as_list(raw_section.get("errors")) if str(error)]
        if status == "unavailable":
            reason = "; ".join(errors) if errors else "reason was not reported"
            block.append(f"Unavailable: {reason}")
            blocks.append("\n".join(block))
            continue
        data = _as_dict(raw_section.get("data"))
        block.extend(_render_section_body(name, data, top))
        if errors or status != "ok":
            block.append(f"Status: {display_value(status)}")
            if errors:
                block.append("Errors:")
                block.extend(f"  - {error}" for error in errors)
        blocks.append("\n".join(block))

    return "\n\n".join(blocks) + "\n"


__all__ = ["render_txt", "sort_processes"]
