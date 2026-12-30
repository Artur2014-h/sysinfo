# System Information (`sysinfo`) v0.1.0

A read-only command-line utility for Windows 10/11 that collects and displays
hardware and operating-system information and exports it to JSON or TXT.

The utility:

- requires no administrator rights;
- does not change Windows settings, the registry, or system state;
- makes no network requests;
- does not read passwords, keys, Wi-Fi profiles, or other secrets;
- uses `psutil`, built-in PowerShell CIM cmdlets, and the Python standard library only.

## Features

The report contains 12 sections:

| Section | Contents |
|---|---|
| Computer | Computer name and current user |
| Windows | Edition, version, build, release (Windows 10/11), architecture |
| CPU | Model, physical/logical cores, current frequency, overall load |
| RAM | Total, available and used memory, usage percentage |
| GPU | Adapter name, driver version/date, video memory with its source |
| Motherboard | Manufacturer and model |
| BIOS/UEFI | Manufacturer, version, release date |
| Storage | Physical disks (model, size, type), partitions and filesystems, capacity |
| Network | Local interfaces: MAC, IPv4/IPv6 with netmask, link state, speed, MTU |
| Processes | All accessible processes with PID, user, CPU, RSS and status |
| Software | Installed programs from 32- and 64-bit uninstall registry views |
| Python | Version, implementation, executable path and installed packages |

Output formats:

- **console** - human-readable console report (process list limited by `--top`);
- **TXT** - the same readable layout written to a UTF-8 file (process list limited by `--top`);
- **JSON** - complete machine-readable report (always contains every collected process).

## Requirements

- Windows 10 or Windows 11.
- Python 3.11 or newer (verified with CPython 3.13.14 on Windows 10 19045).
- `psutil` 6.x-7.x (the only external dependency).
- Windows PowerShell 5.1+ with `Get-CimInstance` and `Get-PhysicalDisk` (included with Windows 10/11).
- No internet connection is required at runtime.

`wmic.exe` is not used. `Win32_Product` is not used either: querying it can trigger
MSI reconfiguration and change the system.

## Installation

From the project directory (`E:\projects\sysinfo`):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

If PowerShell blocks script activation, use the interpreter directly:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

Installing `psutil` may require access to a package index or a pre-downloaded wheel;
the utility itself performs no network requests. Administrator rights are not needed.

## Usage

Run from the project root:

```powershell
python main.py
python main.py --top 10
python main.py --format json --output system-info.json
python main.py --format txt --output system-info.txt
python main.py --format console --top 0
python main.py --format json --log-file logs\sysinfo.log
```

### Command-line options

| Option | Description |
|---|---|
| `--format {console,json,txt}` | Output format. Default: `console`. |
| `--output PATH` | Write the report to a UTF-8 file instead of stdout. |
| `--top N` | Number of process rows shown in console/TXT output. Default: `20`. `0` shows all. JSON ignores this limit. |
| `--log-file PATH` | Write debug and error logs to a UTF-8 file. The parent directory is created if needed. |

### Exit codes

| Code | Meaning |
|---|---|
| `0` | Report generated (individual sections may still be `partial` or `unavailable`). |
| `1` | Fatal error: collection, validation, rendering, logging, or output failed. |
| `2` | Invalid command-line arguments. |

Errors that affect only part of the data are placed in the corresponding section
(`status` and `errors`) and do not change exit code `0`.

### Process limiting

All accessible processes are always collected and stored in the report. Console and
TXT views sort processes by memory (RSS) descending, then CPU descending, then name
and PID, and show at most `--top N` rows with a note like
`Showing 20 of 185 processes ...`. The JSON report always contains the full process
list in the `sections.processes.data.processes` array. A process's `cpu_percent` can
exceed `100` on multi-core systems because it is a per-process value.

## Report format

JSON documents have this envelope:

```json
{
  "schema_version": "1.0",
  "tool_version": "0.1.0",
  "generated_at": "2026-01-02T03:04:05Z",
  "sections": {
    "cpu": {
      "status": "ok",
      "data": {},
      "errors": []
    }
  }
}
```

Each section has:

- `status`: `ok`, `partial`, or `unavailable`;
- `data`: section payload, or `null` when the section is unavailable;
- `errors`: human-readable list of problems (empty when `status` is `ok`).

Unknown values are represented as `null` in JSON and displayed as `Unknown` in
console/TXT output. Unknown values are never replaced with zero or with a guess.
See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for field-level details.

## Data sources and behaviour notes

- **GPU video memory.** Sources are tried in this order:
  1. `HardwareInformation.qwMemorySize` from the display-class registry key;
  2. `HardwareInformation.MemorySize` from the same key;
  3. `Win32_VideoController.AdapterRAM`.

  `vram_source` records which source was used. `AdapterRAM` is 32-bit and may be
  capped, so the report sets `vram_may_be_capped: true` when only that fallback is
  available. If registry entries are ambiguous or absent and `AdapterRAM` is missing,
  video memory is `null` / `Unknown`.

- **Storage type.** `type` is `NVMe`, `SSD`, `HDD`, or `null`. It is derived only from
  `Get-PhysicalDisk`: `BusType=NVMe` gives `NVMe`; otherwise `MediaType=SSD` gives
  `SSD`, `MediaType=HDD` gives `HDD`. `Unspecified`, unsupported values, and failures
  produce `Unknown`; the utility never guesses HDD/SSD from `Win32_DiskDrive`.
  Logical partitions are listed separately from physical disks.

- **Network privacy.** Only an allowlist of local fields is collected: interface name,
  MAC address, IPv4/IPv6 address and netmask, link state, speed, and MTU. Wi-Fi SSIDs,
  profiles, passwords, keys, VPN/802.1X credentials, and external/public IP lookups
  are never collected.

- **Software inventory.** The utility reads
  `HKLM` and `HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall` using both
  64-bit (`KEY_WOW64_64KEY`) and 32-bit (`KEY_WOW64_32KEY`) registry views. Entries
  without `DisplayName` are skipped. Duplicates are merged by case-insensitive
  `(name, version, publisher)`; identical rows from different views collapse into one
  record, while different versions are kept. UWP and portable applications are not
  covered.

## UTF-8 and Windows consoles

- `--output` always writes UTF-8 without BOM and with LF line endings, regardless of
  the console code page.
- Console/TXT output uses `Unknown` labels and Unicode text; `stdout`/`stderr` are
  reconfigured to UTF-8 with `errors="replace"`.
- JSON is emitted as UTF-8 with `ensure_ascii=False`.
- For files, prefer `--output` over shell redirection. Windows PowerShell 5.1 `>`
  writes UTF-16LE files; the decoded text can depend on the session's console
  encoding. If redirected text appears garbled in PowerShell 5.1, set UTF-8 decoding
  for the session first:

  ```powershell
  [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()
  python main.py --format txt > report.txt
  ```

  The resulting file is still UTF-16LE because of PowerShell 5.1 redirection
  semantics; use `--output report.txt` when a UTF-8 file is required.
- `cmd.exe` redirection (`cmd /c "python main.py --format json > report.json"`) passes
  the program's UTF-8 bytes through, with Windows CRLF line endings for text stdout.
- Windows Terminal displays Unicode directly. PowerShell 7 uses UTF-8 by default.

## Testing

```powershell
python -m unittest discover -s tests -v
```

The unit tests mock PowerShell, psutil, and registry access; they make no system
changes and do not depend on the specific hardware. See the testing section of
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Project layout

```text
main.py                 CLI entry point
version.py              __version__ = "0.1.0"
requirements.txt        runtime dependency declaration
collector/              data collection (one module per section + base contract)
reports/                console, TXT and JSON rendering
utils/                  CIM bridge, read-only registry helpers, validators, formatting, logging
tests/                  unittest suite
docs/ARCHITECTURE.md    architecture, data contract and design details
```

## Limitations and known issues

- **Windows 11** is classified by build number (`>= 22000`), but this release was
  smoke-tested only on Windows 10 19045. A physical Windows 11 smoke test remains
  outstanding.
- **PowerShell/CIM** startup adds several seconds per run. Each PowerShell call has a
  20-second timeout; group policy or security software may block PowerShell, in which
  case affected sections become `partial` or `unavailable` with an explanation.
- **No administrator rights** means some process fields (user, executable) and some
  registry entries can be inaccessible; such values are `Unknown`.
- **GPU VRAM** registry values are vendor-dependent. The utility refuses ambiguous
  matches. Virtual/remote adapters may report no VRAM. `AdapterRAM` values are limited
  to 32 bits and flagged as potentially capped.
- **Storage type** may be `Unknown` when `Get-PhysicalDisk` is unavailable, returns
  `Unspecified`, or describes USB bridges, RAID, or Storage Spaces. Physical-to-volume
  mapping is not provided in v0.1.0.
- **Processes**: CPU percentages are sampled over about 0.2 seconds and are estimates;
  protected processes may omit user/status fields; processes that exit during the
  snapshot are skipped; the console/TXT view is truncated while JSON is complete.
- **Software**: UWP apps and portable programs are absent; install dates are shown as
  `YYYY-MM-DD` when the registry value is `YYYYMMDD`, otherwise the raw value is kept.
- **Network**: only local adapter configuration is read; public IP addresses are not
  determined. The report contains MAC/IP addresses and a user name and should be
  treated as sensitive.
- **Console encoding**: PowerShell 5.1 redirection uses UTF-16LE and the console code
  page; see the UTF-8 section above. On systems where Windows Terminal or PowerShell 7
  is unavailable, those hosts cannot be verified.
- The report is a point-in-time snapshot; dynamic values (CPU load, free memory,
  process list) change between runs.

## Versioning

Current and initial version: **v0.1.0**. The version is defined in `version.py` and is
written into every JSON report. It is not bumped without a completed stage and
verification.
