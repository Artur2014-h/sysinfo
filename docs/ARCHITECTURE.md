# System Information - Architecture

## 1. Goals and constraints

`sysinfo` v0.1.0 is a read-only Windows 10/11 information utility with a
command-line interface. Its design is bounded by these rules:

- collection, rendering, and export are separate layers;
- collection is read-only: no registry writes, no Windows setting changes, no
  administrator elevation, no service or process control;
- no network access is performed;
- no passwords, keys, Wi-Fi profiles, VPN secrets, or other secret material are read;
- `wmic.exe` and `Win32_Product` are not used;
- the only external runtime dependency is `psutil`; PowerShell CIM cmdlets and the
  Python standard library cover the rest;
- no GUI is provided.

## 2. Layers and data flow

```text
main.py (CLI, argument parsing, exit codes)
   |
   v
collector.collect_all()  ->  collect_results()  ->  SectionResult per section
   |                               (isolates failures, logs errors)
   v
collector.build_report()  ->  report document (dict)
   |
   +--> reports.console.render_console()  -> stdout
   +--> reports.txt_report.render_txt()   -> UTF-8 TXT file
   +--> reports.json_report.render_json() -> UTF-8 JSON file (full process list)
```

Collectors never print. Reports never collect. `main.py` only parses arguments,
orchestrates calls, writes output, and maps failures to exit codes.

## 3. Project layout

| Path | Responsibility |
|---|---|
| `version.py` | `__version__ = "0.1.0"` |
| `main.py` | CLI, UTF-8 stdio setup, logging setup, file output, exit codes |
| `collector/base.py` | `SectionResult`, statuses, `ok`/`partial`/`unavailable` helpers |
| `collector/__init__.py` | collector registry, `collect_results()`, `build_report()`, `collect_all()` |
| `collector/*.py` | one module per section: computer, windows, cpu, memory, gpu, motherboard, bios, storage, network, processes, software, python_info |
| `reports/__init__.py` | `DEFAULT_PROCESS_LIMIT = 20` |
| `reports/txt_report.py` | plain-text renderer shared by console and TXT export, process sorting and limiting |
| `reports/console.py` | console wrapper around the text renderer |
| `reports/json_report.py` | complete JSON serializer with structural validation |
| `utils/cim.py` | safe PowerShell invocation, CIM queries, JSON parsing, date normalization |
| `utils/registry.py` | read-only `winreg` helpers and 32/64-bit view flags |
| `utils/validators.py` | numeric/text validation, report-document validation |
| `utils/formatting.py` | `Unknown` rendering, byte/percent/frequency formatting, table formatter |
| `utils/logging_setup.py` | `sysinfo` logger hierarchy, stderr warnings, optional UTF-8 log file |
| `tests/` | `unittest` suite with mocked external interfaces |

## 4. Data contract

### 4.1 SectionResult

Each collector returns a `SectionResult`:

- `name`: fixed section key (`computer`, `windows`, `cpu`, `memory`, `gpu`,
  `motherboard`, `bios`, `storage`, `network`, `processes`, `software`, `python`);
- `data`: JSON-serializable payload (`dict` or `None`);
- `errors`: list of human-readable strings;
- `status`: `ok`, `partial`, or `unavailable`.

`partial` means usable data exists but some fields failed or are missing.
`unavailable` means no usable section data exists; `data` is `null`. Missing values
inside partial data are `None`, never zero or a sentinel string.

### 4.2 Report document

`build_report()` creates:

```json
{
  "schema_version": "1.0",
  "tool_version": "0.1.0",
  "generated_at": "2026-01-02T03:04:05Z",
  "sections": {
    "<name>": {"status": "ok", "data": {}, "errors": []}
  }
}
```

`generated_at` is UTC in `YYYY-MM-DDTHH:MM:SSZ`. Section order follows the collector
registry. `validate_report_document()` checks the envelope and section structure
before JSON rendering and in `main.py`.

### 4.3 Section payloads

- `computer`: `hostname`, `username`.
- `windows`: `edition` (operating-system caption), `version`, `build` (string),
  `release` (`Windows 10`/`Windows 11` from build `>= 22000`), `architecture`
  (normalized from `PROCESSOR_ARCHITEW6432`/`PROCESSOR_ARCHITECTURE`/`platform.machine`).
- `cpu`: `model`, `physical_cores`, `logical_cores`, `frequency_mhz`,
  `load_percent` (sampled over 0.5 s).
- `memory`: `total_bytes`, `available_bytes`, `used_bytes`, `percent`.
- `gpu`: `adapters[]` with `name`, `driver_version`, `driver_date`, `vram_bytes`,
  `vram_source` (`registry_qwMemorySize`, `registry_MemorySize`, `cim_AdapterRAM`, or
  `null`), `vram_may_be_capped` (`true` for the CIM fallback, `false` for registry
  values, `null` when unknown).
- `motherboard`: `manufacturer`, `model`.
- `bios`: `manufacturer`, `version`, `release_date` (ISO date when supplied by CIM).
- `storage`: `physical_disks[]` with `model`, `size_bytes`, `type`
  (`HDD`/`SSD`/`NVMe`/`null`), `media_type`, `bus_type`, `device_id`, `type_source`;
  and `partitions[]` with `device`, `mountpoint`, `fstype`, `total_bytes`,
  `used_bytes`, `free_bytes`, `percent`.
- `network`: `interfaces[]` with `name`, `mac_address`, `addresses[]`
  (`family`: `IPv4`/`IPv6`, `address`, `netmask`), `is_up`, `speed_mbps`, `mtu`.
  This list is an allowlist; no other adapter properties are copied.
- `processes`: `process_count`, `processes[]` with `pid`, `name`, `username`,
  `cpu_percent`, `memory_rss_bytes`, `status`. The array is complete, even though
  console/TXT views truncate it.
- `software`: `installed[]` with `name`, `version`, `publisher`, `install_date`.
- `python`: `version`, `implementation`, `executable`, `packages[]`
  (`name`, `version`).

## 5. Collection layer

### 5.1 Isolation and logging

`collect_results()` iterates the registry. Each collector call is wrapped so an
unexpected exception, or a return value that is not a `SectionResult`, becomes an
`unavailable` section rather than aborting the report. Failures are logged through the
`sysinfo` logger with `exc_info` at `ERROR`; the report error message contains the
exception text, not a traceback.

### 5.2 CIM bridge (`utils/cim.py`)

- `query_cim(class_name, properties, timeout=20.0)` validates class and property names
  with `^[A-Za-z_][A-Za-z0-9_]*$` before embedding them in PowerShell source. This
  prevents command injection through identifiers.
- PowerShell is invoked as
  `powershell.exe -NoProfile -NonInteractive -Command <script>` with captured output
  and a timeout; no profile scripts are loaded and no execution-policy changes are
  made.
- The script sets `$ErrorActionPreference = 'Stop'`, sets console/output encoding to
  UTF-8, queries with `Get-CimInstance`, selects an explicit property allowlist, and
  emits JSON via `ConvertTo-Json`.
- `run_powershell_json()` decodes captured bytes as UTF-8 (`errors="replace"`), raises
  `CimError` on missing PowerShell, timeout, non-zero exit code, empty output, or
  invalid JSON.
- Windows PowerShell 5.1 serializes dates as `/Date(ms)/`; `_normalize_value()`
  recursively converts these to UTC `YYYY-MM-DD` strings.
- `Get-PhysicalDisk` is invoked by `collector/storage.py` through
  `run_powershell_json()` with a fixed, internal script; it is not built from user
  input.

### 5.3 Registry helper (`utils/registry.py`)

- All opens use `winreg.KEY_READ`; no write access flags exist in the code.
- `VIEW_64` and `VIEW_32` wrap `KEY_WOW64_64KEY` and `KEY_WOW64_32KEY`.
- `enum_subkeys()` and `read_value()` propagate permission errors but return empty
  lists/`None` for missing keys and values.
- The helper is shared by `gpu.py` (display class memory values) and `software.py`
  (uninstall keys).

### 5.4 Collector specifics

**Windows.** Tries `Win32_OperatingSystem` (`Caption`, `Version`, `BuildNumber`). On
CIM failure it falls back to `platform` and marks the section `partial`. Release
mapping uses the build number, not `platform.release()`, because Windows 11 can report
kernel version 10.0.

**CPU.** Model from `Win32_Processor.Name` (joined if several sockets), live data from
`psutil.cpu_count`, `cpu_freq`, and `cpu_percent(interval=0.5)`.

**Memory.** Uses `psutil.virtual_memory()`. Cross-field checks reject negative values,
percentages outside 0..100, and available/used memory larger than total; invalid fields
become `None` and add errors.

**GPU.** Enumerates numbered registry subkeys under the display class key
`{4d36e968-e325-11ce-bfc1-08002be10318}` and reads `DriverDesc`,
`HardwareInformation.qwMemorySize` and `HardwareInformation.MemorySize`.
`parse_memory_value()` accepts positive integers and 4/8-byte little-endian
`REG_BINARY` values; zero and other lengths are unknown. VRAM priority:

1. `qwMemorySize` (unique registry match by case-insensitive `DriverDesc` == CIM `Name`);
2. `MemorySize`;
3. `Win32_VideoController.AdapterRAM` with `vram_may_be_capped = True`.

If several registry keys match the same name with conflicting values, the registry
match is treated as ambiguous and is not used. If CIM fails, registry-only adapters can
still produce a `partial` section. Missing driver fields or VRAM are `None` with errors.

**Storage.** `Get-PhysicalDisk` supplies `FriendlyName`, `MediaType`, `BusType`,
`Size`, and `DeviceId`; `Win32_DiskDrive` supplies fallback model/size data merged by
`DeviceId`/`Index`. Type classification:

- `BusType == NVMe` -> `NVMe`;
- else `MediaType == SSD` -> `SSD`;
- else `MediaType == HDD` -> `HDD`;
- otherwise `null` / `Unknown`.

Raw `MediaType` and `BusType` strings are retained (`Unspecified`/`Unknown` normalized
to `null`). `Win32_DiskDrive.MediaType` is never converted into HDD/SSD. Partitions
come from `psutil.disk_partitions(all=False)` and `psutil.disk_usage()`; usage failures
leave capacity fields `None` and add errors.

**Network.** Only `psutil.net_if_addrs()` and `psutil.net_if_stats()` are used. Public
data fields are copied into a new dict by `build_interface()`; extra psutil attributes
(such as broadcast/peer) are discarded. No PowerShell, `netsh`, Wi-Fi, or credential
APIs are called.

**Processes.** `psutil.process_iter()` is primed with `cpu_percent(interval=None)`,
then sampled after 0.2 s. Processes are read one by one; `NoSuchProcess` mid-read skips
the vanished process, while `AccessDenied` leaves the affected field `None` without
dropping the process. Per-process CPU is validated as non-negative (it may exceed
100%). The result is sorted by PID for stable JSON output.

**Software.** Iterates HKLM and HKCU, each with `VIEW_64` and `VIEW_32`, over
`SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall`. `WOW6432Node` is not appended
manually because the view flag performs the redirection. Missing uninstall keys are
non-fatal and yield no entries; other enumeration errors mark the section `partial`
or `unavailable`. `DisplayName` is required. `InstallDate` values of the form `YYYYMMDD`
are normalized to `YYYY-MM-DD`; other non-empty values are kept. Deduplication is
case-insensitive by `(name, version, publisher)`, sorted by name/version/publisher;
duplicates only fill missing fields.

**Python.** Interpreter data from `sys`/`platform`; packages from
`importlib.metadata.distributions()` without invoking `pip` or making network calls.
Packages are deduplicated by case-insensitive `(name, version)` and sorted.

## 6. Reports

`reports/txt_report.py` contains the single plain-text layout used by both the console
and TXT export. Console and TXT differ only in destination. Unavailable sections show
`Unavailable: <reason>`; partial sections show their data plus `Status: partial` and
the error list. Tables are rendered by `utils.formatting.format_table()`.

For processes, `sort_processes()` orders by RSS descending (missing RSS last), CPU
descending, name, then PID. `--top N` limits rows in console/TXT (default 20; `0`
unlimited) and adds a `Showing N of M` note. The function never mutates the report.

`reports/json_report.py` validates the document, then serializes with
`ensure_ascii=False` and two-space indentation, with a trailing newline. It never
applies the process limit.

## 7. CLI, UTF-8, and logging

`main.py`:

1. calls `configure_utf8_stdio()` to reconfigure `stdout`/`stderr` to UTF-8
   (`errors="replace"`);
2. parses `--format`, `--output`, `--top`, `--log-file`;
3. configures logging and collects the report;
4. validates and renders the document;
5. writes `--output` with `encoding="utf-8"`, `newline="\n"` (no BOM, LF), or writes
   to stdout;
6. returns 0 for a produced report, 1 for fatal errors, and argparse returns 2 for
   usage errors.

`utils/logging_setup.py` configures the `sysinfo` logger: warnings and above go to
stderr; `--log-file` adds a UTF-8 file handler at `DEBUG` level. Handlers are closed
before reconfiguration. The log format includes time, level, logger name, and message.

### Encoding notes

- Python console output on Windows uses Unicode console APIs, so direct terminal
  display is independent of the legacy code page.
- Redirected stdout is UTF-8 because of `reconfigure()`.
- Windows PowerShell 5.1 `>` produces UTF-16LE files, and decoding of native program
  output can depend on the session's `[Console]::OutputEncoding`. `--output` is the
  supported way to write guaranteed UTF-8 files from PowerShell. If redirected text
  appears garbled in PowerShell 5.1, setting
  `[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()` for the session
  fixes decoding; the redirected file is still UTF-16LE.
- PowerShell 7 and Windows Terminal use UTF-8 by default.

## 8. Testing strategy

Tests use only `unittest` and mocks; they do not require real hardware, do not call
PowerShell, and do not write to the registry:

- `test_cim.py`: subprocess mocking, UTF-8 JSON, date normalization, identifier
  validation, timeout/non-zero/invalid-JSON errors, absence of `wmic`/`Win32_Product`;
- `test_registry.py`: read-only access flags, view flags, missing-key handling;
- `test_validators.py`: numeric validation, report validation, formatting;
- `test_collectors.py`: isolation, per-collector success/partial/unavailable paths,
  GPU VRAM priority and ambiguity, disk-type classification with `Unknown`, network
  allowlist and secret exclusion, process permission/no-such-process handling,
  software 32/64-bit view reads and deduplication, Python package enumeration;
- `test_reports.py`: console/TXT content, process sorting and limiting, JSON
  round-trip and full process list, Unicode without escaping, malformed-input errors;
- `test_cli.py`: output formats, `--top`, UTF-8 files without BOM/CRLF, exit codes,
  failure paths, log file, stdio reconfiguration.

Live checks (outside the unit suite) are manual smoke tests on Windows: running the CLI
in each format and verifying UTF-8 display through the available terminals and
redirection paths.

## 9. Extending the utility

To add a section:

1. create `collector/<name>.py` with `collect() -> SectionResult`;
2. register it in `_default_collectors()` in report order;
3. add rendering for it in `reports/txt_report.py` (and the section title list);
4. add its payload to the data-contract documentation;
5. add unit tests for success, partial, and unavailable cases.

New code must preserve the read-only, no-network, no-secrets constraints and must not
add external dependencies without justification.
