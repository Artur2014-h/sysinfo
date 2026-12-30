"""Physical disk and logical volume collector."""

from __future__ import annotations

from typing import Any

import psutil

from collector.base import SectionResult, ok, partial, unavailable
from utils.cim import CimError, query_cim, run_powershell_json
from utils.logging_setup import get_logger
from utils.validators import non_negative_int, percentage, text_or_none

_LOGGER = get_logger(__name__)
_NAME = "storage"

_PHYSICAL_DISK_SCRIPT = "\n".join(
    [
        "$ErrorActionPreference = 'Stop'",
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8",
        "$OutputEncoding = [System.Text.Encoding]::UTF8",
        "if (-not (Get-Command Get-PhysicalDisk -ErrorAction SilentlyContinue)) {",
        "  throw 'Get-PhysicalDisk is not available'",
        "}",
        "$items = @(Get-PhysicalDisk | Select-Object "
        "FriendlyName, MediaType, BusType, Size, DeviceId)",
        "ConvertTo-Json -InputObject $items -Depth 3 -Compress",
    ]
)

_MEDIA_TYPES = {
    0: None,
    3: "HDD",
    4: "SSD",
    5: "SCM",
}
_BUS_TYPES = {
    0: None,
    1: "SCSI",
    2: "ATAPI",
    3: "ATA",
    4: "1394",
    5: "SSA",
    6: "FibreChannel",
    7: "USB",
    8: "RAID",
    9: "iSCSI",
    10: "SAS",
    11: "SATA",
    12: "SD",
    13: "MMC",
    14: "MAX",
    15: "FileBackedVirtual",
    16: "StorageSpace",
    17: "NVMe",
    18: "SCM",
    19: "UFS",
}
_UNKNOWN_TYPE_WORDS = {"", "unspecified", "unknown", "none"}


def _normalize_enum_text(value: Any, mapping: dict[int, str | None]) -> str | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return mapping.get(value)
    text = text_or_none(value)
    if text is None:
        return None
    if text.isdigit():
        return mapping.get(int(text))
    if text.casefold() in _UNKNOWN_TYPE_WORDS:
        return None
    return text


def normalize_media_type(value: Any) -> str | None:
    """Normalize a ``Get-PhysicalDisk`` MediaType value to HDD/SSD/SCM or None."""
    return _normalize_enum_text(value, _MEDIA_TYPES)


def normalize_bus_type(value: Any) -> str | None:
    """Normalize a ``Get-PhysicalDisk`` BusType value to a name or None."""
    return _normalize_enum_text(value, _BUS_TYPES)


def classify_disk_type(media_type: str | None, bus_type: str | None) -> str | None:
    """Classify a physical drive as NVMe, SSD or HDD without guessing.

    ``NVMe`` is determined only from ``BusType``; ``SSD`` and ``HDD`` only from
    ``MediaType``. Any other combination is unknown (``None``).
    """
    if bus_type and bus_type.casefold() == "nvme":
        return "NVMe"
    if media_type and media_type.casefold() == "ssd":
        return "SSD"
    if media_type and media_type.casefold() == "hdd":
        return "HDD"
    return None


def _query_physical_disks() -> tuple[list[dict[str, Any]], str | None]:
    try:
        payload = run_powershell_json(_PHYSICAL_DISK_SCRIPT)
    except CimError as exc:
        return [], f"Get-PhysicalDisk failed: {exc}"
    if payload is None:
        return [], None
    if isinstance(payload, dict):
        rows = [payload]
    elif isinstance(payload, list):
        rows = payload
    else:
        return [], "Get-PhysicalDisk returned an unexpected JSON payload"
    if any(not isinstance(row, dict) for row in rows):
        return [], "Get-PhysicalDisk returned a non-object row"
    return rows, None


def _query_win32_disk_drives() -> tuple[list[dict[str, Any]], str | None]:
    try:
        rows = query_cim(
            "Win32_DiskDrive", ["Index", "Model", "Size", "InterfaceType", "MediaType"]
        )
    except (CimError, ValueError) as exc:
        return [], f"CIM disk query failed: {exc}"
    return rows, None


def merge_physical_disks(
    physical_rows: list[dict[str, Any]],
    cim_rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Merge ``Get-PhysicalDisk`` and ``Win32_DiskDrive`` rows by disk index."""
    errors: list[str] = []
    cim_by_index: dict[str, dict[str, Any]] = {}
    for row in cim_rows:
        index = text_or_none(row.get("Index"))
        if index is not None:
            cim_by_index[index] = row

    disks: list[dict[str, Any]] = []
    used_indexes: set[str] = set()
    for row in physical_rows:
        device_id = text_or_none(row.get("DeviceId"))
        cim_row = cim_by_index.get(device_id) if device_id is not None else None
        if device_id is not None and cim_row is not None:
            used_indexes.add(device_id)
        model = text_or_none(row.get("FriendlyName"))
        if model is None and cim_row is not None:
            model = text_or_none(cim_row.get("Model"))
        size_raw = row.get("Size")
        if size_raw is None and cim_row is not None:
            size_raw = cim_row.get("Size")
        size_bytes = non_negative_int(size_raw, "storage.physical_disks.size_bytes", errors)
        media_type = normalize_media_type(row.get("MediaType"))
        bus_type = normalize_bus_type(row.get("BusType"))
        disk_type = classify_disk_type(media_type, bus_type)
        label = model or device_id or "unknown disk"
        if disk_type is None:
            errors.append(f"Disk type is unavailable for {label}")
        if size_bytes is None:
            errors.append(f"Disk size is unavailable for {label}")
        if model is None:
            errors.append("Physical disk model is unavailable")
        disks.append(
            {
                "model": model,
                "size_bytes": size_bytes,
                "type": disk_type,
                "media_type": media_type,
                "bus_type": bus_type,
                "device_id": device_id,
                "type_source": "Get-PhysicalDisk" if disk_type is not None else None,
            }
        )

    for index, cim_row in cim_by_index.items():
        if index in used_indexes:
            continue
        model = text_or_none(cim_row.get("Model"))
        size_bytes = non_negative_int(
            cim_row.get("Size"), "storage.physical_disks.size_bytes", errors
        )
        label = model or index or "unknown disk"
        errors.append(f"Disk type is unavailable for {label}")
        if size_bytes is None:
            errors.append(f"Disk size is unavailable for {label}")
        if model is None:
            errors.append("Physical disk model is unavailable")
        disks.append(
            {
                "model": model,
                "size_bytes": size_bytes,
                "type": None,
                "media_type": None,
                "bus_type": None,
                "device_id": index,
                "type_source": None,
            }
        )
    return disks, errors


def collect_partitions() -> tuple[list[dict[str, Any]], list[str]]:
    """Collect mounted logical volumes with filesystem and capacity data."""
    errors: list[str] = []
    partitions: list[dict[str, Any]] = []
    try:
        raw_partitions = psutil.disk_partitions(all=False)
    except Exception as exc:  # noqa: BLE001 - collector boundary
        _LOGGER.warning("Could not enumerate disk partitions: %s", exc)
        return [], [f"Disk partition enumeration failed: {exc}"]

    for part in raw_partitions:
        device = text_or_none(part.device)
        mountpoint = text_or_none(part.mountpoint)
        fstype = text_or_none(part.fstype)
        label = mountpoint or device or "unknown volume"
        total_bytes: int | None = None
        used_bytes: int | None = None
        free_bytes: int | None = None
        percent: float | None = None
        if mountpoint is not None:
            try:
                usage = psutil.disk_usage(mountpoint)
            except Exception as exc:  # noqa: BLE001 - OSError/permission boundary
                errors.append(f"Disk usage is unavailable for {label}: {exc}")
            else:
                total_bytes = non_negative_int(
                    usage.total, "storage.partitions.total_bytes", errors
                )
                used_bytes = non_negative_int(usage.used, "storage.partitions.used_bytes", errors)
                free_bytes = non_negative_int(usage.free, "storage.partitions.free_bytes", errors)
                percent = percentage(usage.percent, "storage.partitions.percent", errors)
                if (
                    total_bytes is not None
                    and used_bytes is not None
                    and used_bytes > total_bytes
                ):
                    errors.append(f"Used space exceeds total size for {label}")
                    used_bytes = None
        else:
            errors.append(f"Mount point is unavailable for {device or 'unknown device'}")
        if fstype is None:
            errors.append(f"Filesystem type is unavailable for {label}")
        partitions.append(
            {
                "device": device,
                "mountpoint": mountpoint,
                "fstype": fstype,
                "total_bytes": total_bytes,
                "used_bytes": used_bytes,
                "free_bytes": free_bytes,
                "percent": percent,
            }
        )
    return partitions, errors


def collect() -> SectionResult:
    """Collect physical disks and logical partitions using read-only APIs."""
    errors: list[str] = []
    physical_rows, physical_error = _query_physical_disks()
    if physical_error:
        _LOGGER.warning("%s", physical_error)
        errors.append(physical_error)
    cim_rows, cim_error = _query_win32_disk_drives()
    if cim_error:
        _LOGGER.warning("%s", cim_error)
        errors.append(cim_error)

    if physical_error and cim_error:
        disks: list[dict[str, Any]] = []
    else:
        disks, disk_errors = merge_physical_disks(physical_rows, cim_rows)
        errors.extend(disk_errors)

    partitions, partition_errors = collect_partitions()
    errors.extend(partition_errors)

    if not disks and not partitions:
        return unavailable(_NAME, "; ".join(errors) or "Storage information is unavailable")
    if not disks and not errors:
        errors.append("No physical disks were reported")
    data = {"physical_disks": disks, "partitions": partitions}
    if errors:
        return partial(_NAME, data, errors)
    return ok(_NAME, data)
