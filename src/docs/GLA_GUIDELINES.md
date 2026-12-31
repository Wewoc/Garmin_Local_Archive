# Garmin Local Archive — Developer Guidelines

> A snapshot of the project's architecture and working process.
> Authoritative sources (always more current than this document):
> [CHANGELOG.md](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/CHANGELOG.md) · [ROADMAP.md](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/ROADMAP.md) · [REFERENCE_GARMIN.md](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/REFERENCE_GARMIN.md) · [REFERENCE_DASHBOARD.md](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/REFERENCE_DASHBOARD.md) · [REFERENCE_BROKER.md](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/REFERENCE_BROKER.md) · [MAINTENANCE_GARMIN.md](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/MAINTENANCE_GARMIN.md) · [MAINTENANCE_DASHBOARD.md](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/MAINTENANCE_DASHBOARD.md) · [SECURITY.md](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/SECURITY.md) · [MINDSET.md](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/MINDSET.md) · [REFERENCE_INVARIANTS.md](REFERENCE_INVARIANTS.md)

This document describes both the software architecture and the development
process side by side, deliberately. Neither makes full sense without the
other: the architecture (sole-write-authority, the broker pattern) exists
*because* the process enforces it; the process only makes sense in light of
the architecture it protects. Garmin Local Archive is built by a developer
with no prior Python background, working through an AI coding assistant —
this document is both the architectural reference and the record of the
discipline that keeps a project built this way maintainable over hundreds
of releases.

---

## Contents

**Part I — Architecture**

1. [Architecture overview](#1-architecture-overview)
2. [Core design principles](#2-core-design-principles)
3. [Forbidden actions — hard rules](#3-forbidden-actions--hard-rules)
4. [Data pipeline — Garmin](#4-data-pipeline--garmin)
5. [Data pipeline — Context](#5-data-pipeline--context)
6. [Dashboard pipeline](#6-dashboard-pipeline)
7. [Data silos and sole-write authority](#7-data-silos-and-sole-write-authority)
8. [Quality model](#8-quality-model)
9. [Threading discipline](#9-threading-discipline)
10. [Security and token management](#10-security-and-token-management)
11. [Build targets](#11-build-targets)
12. [garmin_config.py — coupling risk](#12-garmin_configpy--coupling-risk)
13. [garmin_app_controller.py — the bridge between GUI and pipeline](#13-garmin_app_controllerpy--the-bridge-between-gui-and-pipeline)

**Part II — Development Process**

14. [Test suite](#14-test-suite)
15. [Session workflow](#15-session-workflow)
16. [Anchor delivery format](#16-anchor-delivery-format)
17. [Roadmap overview](#17-roadmap-overview)

---

---

# Part I — Architecture

---

## 1. Architecture overview

The project is organized into **five layers**. No layer crosses its own
responsibility boundary.

```
┌─────────────────────────────────────────────────────┐
│  GUI / App  (garmin_app_base.py + Panels)           │
├──────────────────────────┬──────────────────────────┤
│  Dashboard Layer         │  Export Layer            │
│  (dashboards/ · layouts/)│  (exports/ ·             │
│                          │   export_adapters/)      │
├──────────────────────────┴──────────────────────────┤
│  Broker Layer  (maps/health_map · maps/context_map  │
│                 · maps/gateway_map · maps/mcp_map)  │
├──────────────────────────┬──────────────────────────┤
│  Garmin Pipeline         │  Context Pipeline        │
│  (garmin/)               │  (context/)              │
├──────────────────────────┴──────────────────────────┤
│  Local data  (garmin_data/ · context_data/)         │
└─────────────────────────────────────────────────────┘
```

**MCP Server:** `clients/mcp_server.py` runs as its own standalone
process outside this layer diagram — not part of the GUI/App layer, not a
layer of its own. It enters the Broker Layer exclusively through
`maps/mcp_map.py`, the same entry-point principle the GUI/App layer uses
via `health_map`/`context_map` — same rule, different process. Two of its
query tools, `query_health`/`query_context`, live in their own files
(`clients/mcp_health.py`/`clients/mcp_context.py`, v1.7.2.1) and cross
into `maps/mcp_map.py` directly on their own live branch — same process,
same single entry point, just no longer both defined in `mcp_server.py`
itself. Four more tools (`baselines`/`anomalies`/`gaps`/`correlate`,
`clients/mcp_stats.py`, v1.7.5) live the same way — `baselines()`/
`anomalies()`/`correlate()` reuse `query_health()`'s/`query_context()`'s
own field resolution (`resolve_health_field()`/`resolve_context_field()`)
rather than inventing a second dialect, and `correlate()` reads through
the same `query_health`/`query_context` data paths with no new broker
of its own.

**(v1.7.2)** The GUI/App layer's own In-App Chat tab (`app/panel_chat.py`)
is, architecturally, just one more MCP client — it talks to the MCP Server
over the same tool-calling interface any external client (Open WebUI,
Claude Desktop, ... — over streamable-http or `--stdio`) uses, via `clients/mcp_client.py`, not a
privileged in-process shortcut into `mcp_map.py`/the Broker Layer. No new
layer, no new rule — the existing "external consumer, no direct pipeline
access" principle above already covers it.

**No cross-connections between layers** — neither the Garmin pipeline nor
the Context pipeline ever reaches directly into dashboards; dashboards
never read the filesystem directly, only through a broker. The MCP Server
is not a sixth layer but an external consumer alongside the GUI/Dashboard/
Export layers that enters the Broker Layer exclusively through
`gateway_map`/`mcp_map` — no direct pipeline access, no write access.

**Shared Cache Layer (v1.7.4):** `clients/mcp_sql.py`/`mcp_update.py`
started as MCP-only infrastructure but now also serve the Export
Layer — `exports/export_runner.py` triggers `mcp_update.sync_all()`
before building, then `export_common.collect()` reads through
`mcp_sql.py`'s range functions instead of querying `gateway_map`
directly. Not a sixth layer: both MCP and Export enter the Broker
Layer's cache the same way, `gateway_map` remains the architectural
foundation underneath. Writers of the cache are the processes that call
`sync_all()` (MCP server over HTTP or stdio, export, daily run); only
`mcp_sql.py` writes the database, and a lock file (`sqlite/mcp_sync.lock`)
lets one process sync at a time.

`maps/gateway_map.py` adds a selective cross-domain entry point to the
Broker Layer, for consumers that don't know at runtime which domain owns a
given field. `maps/mcp_map.py` is the first real consumer of this path — a
pure, stateless protocol translator for the MCP Server, with no routing
logic of its own. Named specialists (dashboards) still import
`health_map`/`context_map` directly — `gateway_map` doesn't replace that,
it complements it for the narrow case of external/aggregating consumers.
Details: `REFERENCE_BROKER.md`.

`maps/metadata_map.py` reads archive state files directly — unlike
`health_map`/`context_map`, which route onward to per-source registries,
there is no source fan-out here. This is not a violation of "specialists
never read directly" — `metadata_map` itself is the broker, not a
specialist bypassing one. It's wired in via
`gateway_map.get_metadata(kind)`, kept separate from `gateway_map.get()`.

**Diary (v1.7.8):** the `diary/` package and the "Diary" tab are not a layer and not part of the
pipelines: the data is typed by hand and has no source to rebuild it from. `diary_data/` is its own root folder
beside `garmin_data/` and `context_data/`. Its parts: `diary_reader` (read only), `diary_writer` (sole writer of
`diary_data/`), `diary_backup` (sole writer of its backup), the tab and its dialogs in `app/`. It imports only the
standard library and its own modules (`diary_writer` also `atomic_io`, `diary_backup` also `garmin_backup_common` and `atomic_io`). The Broker Layer reaches it only
through the read-only broker `maps/diary_map.py` (v1.7.8.1: no writing, no `history` of a day in any answer, called
directly with `base_dir`): it is **not** registered in `gateway_map`, not known to `mcp_map`, no MCP tool and no cloud
model reads it, except through the opt-in cache of v1.7.8.1 ("Diary in MCP": the internal metadata kind
`diary_cache_feed`, the table `mcp_diary_days`, the three tools of `clients/mcp_diary.py`, registered only while that switch is on). Everything is removable (marker
`DIARY v1.7.8 — REMOVABLE`). Details: `REFERENCE_DIARY.md`, `MAINTENANCE_DIARY.md`.

**Personal API (v1.7.9.x):** the official Garmin Connect Personal API is a second access beside `garminconnect`. It is not a layer and not part of the API sync path: its answers go to a store of their own, `garmin_data/personal/` (sole writer `garmin_personal_writer.py`), never into `raw/`; the key lies encrypted in `garmin_data/log/personal_key.enc` (`garmin_personal_key.py`). One run is `garmin_personal_orchestrator.run_personal()`, a thin orchestrator over shared modules with no branch in `garmin_collector.main()`; since v1.7.9.7 it is started only through `garmin_personal_entry.py` (the Sync buttons of the app in variant B and the daily run), under a lock (`personal/personal_run.lock`, `garmin_personal_lock.py`). `garmin_writer` and the broker `garmin_health_map` join the store with `raw/` per key (API, Personal store, export; a tie goes to `raw/`). The Personal Force-Refetch (`garmin_personal_force.py`, v1.7.9.6) fetches days the store already holds again, shows what would change and writes what the user confirms, always through the sole writers and with safety copies; since v1.7.9.7 the app reaches it in variant B (`garmin_personal_force_run.py`, `app/outputs/force_refetch_personal.py`). **Variants (v1.7.9.7; both built and released since v1.7.9.8):** one source tree, two builds. `garmin/build_variant.py` holds the switch (`"A"`: `garminconnect`, the default; `"B"`: the Personal API with the user's own key); `compiler/select_variant.py` writes it, and in variant B everything that only variant A can do reports a fixed sentence (`app/a_only_guard.py`) instead of starting. Variant B is source code only (an executable is planned as v1.7.9.8). Details: `REFERENCE_GARMIN.md`, `MAINTENANCE_GARMIN.md`, `REFERENCE_INVARIANTS.md`.

---

## 2. Core design principles

### Sole-Write-Authority

Every file owner is **exclusive**. No other module writes to its
directory.

| Module | Sole Write Authority |
|---|---|
| `garmin_writer.py` | `raw/` and `summary/` |
| `garmin_quality.py` (facade → `quality/`) | `quality_log.json` and `device_table.json` |
| `garmin_security.py` | `garmin_token.enc` and `garmin_token_log.json` (an observation-only file — no credentials or token content, see `REFERENCE_GARMIN.md`) |
| `garmin_source_writer.py` | `garmin_data/source/` and `source_api_log.json` |
| `garmin_backup.py` | `garmin_data/backup/raw/` + `backup/log/` |
| `garmin_backup_source.py` | `garmin_data/backup/source/` |
| `garmin_backup_bulk.py` | `garmin_data/backup/bulk/` (v1.7.6.2) |
| `garmin_personal_key.py` | `garmin_data/log/personal_key.enc` and the Credential Manager entry of its AES secret (v1.7.9.2). The key mask of the app is no writer: it only calls `store_key()` and `clear_key()` (v1.7.9.7) |
| `garmin_personal_writer.py` | `garmin_data/personal/` — `raw/`, `source/` and the counter file (v1.7.9.3); the forced write and the restore of the Personal Force-Refetch (v1.7.9.6) |
| `garmin_personal_lock.py` | `garmin_data/personal/personal_run.lock` — an empty file that is locked and never deleted; the path comes from `garmin_personal_writer.lock_path()` (v1.7.9.7); also `sqlite/mcp_sync.lock`, taken by `clients/mcp_update.sync_all()` |
| `garmin_session_log.py` | the session log files of its prefix in `garmin_data/log/recent/` and their copies in `log/fail/` (v1.7.9.7; the Personal run and the Force-Refetch use their own prefixes) |
| `garmin_backup_personal.py` | `garmin_data/backup/personal/` (v1.7.9.5) |
| `garmin_force_refetch.py` | `garmin_data/backup/force_refetch/` (and `personal/`, `personal/summary/` since v1.7.9.6) |
| `garmin_migration_snapshot.py` (removable) | `garmin_data/backup/migration/` (v1.7.6.3) |
| `garmin_bulk_writer.py` | `garmin_data/bulk/raw/`, `garmin_data/bulk/aggregates/` and `garmin_data/bulk/source/` |
| `garmin_mirror.py` → `garmin_container.py` | `mirror.gla` |
| `context_writer.py` | `context_data/` |
| `diary_writer.py` (removable, v1.7.8) | `diary_data/` (`fields.json`, `days/`) |
| `diary_backup.py` (removable, v1.7.8) | `garmin_data/backup/diary/` |

Violations of this invariant are regressions, not technical debt.

**Atomic writes (v1.7.8.2):** an owner writes its files through the one shared helper `garmin/atomic_io.py` (temporary file, `fsync` by mode, swap with `os.replace`, a locked file tried again); the helper owns no directory. No other module carries its own copy of that pattern: `tests/test_static.py` section 7 reports a new `os.replace`, `os.rename`, `os.fsync`, one-argument `.replace` / `.rename` or `except PermissionError` outside it (reasoned exceptions with exact counts: the three ZIP writers, `crash_handler.py`, `diary_writer._remove`). Known exceptions to the table above that predate it and stay open: `garmin_import_mirror._restore_device_table` writes `device_table.json` with a plain `write_bytes`, and the support tool `backfill_source_intraday.py` has its own copy of the pattern for `source_api_log.json`.

### Leaf-Node Isolation

Modules with no project dependencies (standard library only) are called
Leaf Nodes:
- `garmin_utils.py`, `garmin_validator.py`, `garmin_source_quality.py`
- `garmin_bulk_fit_reader.py`, `garmin_bulk_export_scanner.py`, `garmin_bulk_normalizer.py` (v1.7.6)
- `garmin_export_scan.py` (v1.7.7, removable) — the JSON side of the Export Scan, standard library only (and `atomic_io`, see below)
- `garmin_backup_common.py` (v1.7.6.2) — the shared backup flow, standard library only
- `garmin_density.py` (v1.7.9.4) — the measure of content and the rule "more content wins", standard library only; `garmin_personal_adapter.py` (v1.7.9.2) — pure, standard library only
- `garmin_personal_lock.py` and `build_variant.py` (v1.7.9.7) — standard library only (`build_variant.py` imports nothing at all); `garmin_session_log.py` is not a leaf: it imports `garmin_redact` inside `start()`
- `atomic_io.py` (v1.7.8.2) — the one shared write helper, standard library only, no logging
- `garmin_api_capability.py` and `clients/chat_session_store.py` — leaf nodes that also import `atomic_io` (`garmin_api_capability` besides `garmin_config`)
- A Leaf Node never imports another project module — with one named exception (v1.7.8.2): `garmin_export_scan.py`, `garmin_api_capability.py` and `clients/chat_session_store.py` may import `atomic_io`, which is itself a leaf and replaces a private copy of the write pattern in each of them. The exception is per file, in `tests/test_static.py` (`_LEAF_NODE_FILE_EXCEPTIONS`); any other leaf node importing it is a violation. A module of `garmin/` may import at module level only what is found from `garmin/` alone (the collector runs as a script with only `src/garmin` on the module path)
- Guarantees no circular dependencies and fully isolated testing

### Plugin Principle

`weather_plugin.py`, `pollen_plugin.py`, `brightsky_plugin.py` and
`airquality_plugin.py` contain **metadata only**
(endpoints, field names, file prefixes). No executable logic. A new
context plugin means a new plugin file — no change to the collector or
writer.

### Broker Pattern

Dashboard specialists **never** read the filesystem directly. They only
ever ask `health_map` (Garmin data) or `context_map` (context data). The
brokers know where data lives; the specialists don't.

`gateway_map` is not a third path for specialists, but a selective,
additional broker for cross-domain/external consumers (e.g. `mcp_map`)
that decide at runtime which domain they need. Named specialists with a
fixed domain need stay on `health_map`/`context_map`.

### Evaluate ≠ Decide

Tools report; humans decide. No hard stop in background pipelines —
degraded mode is always preferred over aborting.

### Silent failure as the primary audit lens

A tool that exists to catch Garmin's own silent data loss must not itself
produce silent data loss. Every change is evaluated against this
principle.

---

## 3. Forbidden actions — hard rules

Violations of these rules are **regressions**, not technical debt. No
exceptions without explicit documentation.

### Architecture

- **No module writes to a directory owned by another** — sole-write-authority is absolute
- **No Leaf Node imports another project module** — standard library only (one named exception since v1.7.8.2: `atomic_io`, for the three modules listed under Leaf-Node Isolation)
- **No dashboard specialist reads the filesystem directly** — always through `health_map` / `context_map`
- **No submodule of `garmin/quality/` acquires `QUALITY_LOCK` itself** — that's exclusively the orchestrator's job
- **No background worker touches widgets** — file-only; UI updates only via `_dispatch()`
- **No module injects a stop event via `module.__dict__`** — only via `set_stop_event(ev)`

### Data integrity

- **`high` is never overwritten by a worse quality label** — the downgrade guard is non-negotiable
- **`quality_log.json` is never mutated without `QUALITY_LOCK`** — load-modify-save always under lock, **held continuously from load to the final save** — never load, release, then re-acquire per individual operation
- **`source/` is never written by bulk import** — live API responses only
- **A `source/` file with `intraday_present=True` is never overwritten** — conservative guard, first good capture wins
- **No hard stop in background pipelines** — degraded mode is always preferred over aborting — one documented exception since v1.7.9.x: the Personal API run (`garmin_personal_orchestrator.run_personal()`) ends with a fixed message and an exit code when it cannot go on: no or a rejected key (HTTP 401/404 before the first day), HTTP 429, the call budget, a failed start or three days in a row without a usable answer. It never raises, stores nothing for the day it stops in, and still runs its finish step (except after a start error). A second run at the same time does nothing and says so (exit 1, `locked`); a log that cannot be made ends the run before anything is fetched (v1.7.9.7)

### Development process

- **No build order without a current dependency scan and a current scope snapshot** of the affected modules (see §15)
- **No code anchor without first reading the target file** — never reconstructed from memory
- **`garmin_app_standalone.py` is never treated as "identical to garmin_app.py"** — always written out explicitly
- **No release without a clean lint pass and a fully green test suite**

---

## 4. Data pipeline — Garmin

### API sync path

```
Garmin Connect API
      │
      ▼
garmin_api.py           — fetch_raw(): every endpoint, (raw, failed_endpoints)
      │
      ▼
garmin_source_writer.py — write_source(): stores the unmodified API response
      │                   in source/, before any pipeline processing
      │                   ↳ calls garmin_source_quality.assess_source() internally
      │                     conservative guard: "freeze-when-present" —
      │                     never overwritten by a degraded response
      ▼
garmin_validator.py     — validate(): structural check against garmin_dataformat.json
      │                   fail-closed: schema absent → status="critical"
      ▼
garmin_normalizer.py    — normalize(raw, source="api"): guarantees {"date": ...}, leaves out a race prediction dated another day (v1.7.6.10)
      │                   summarize(): compact dict carrying schema_version
      ▼
garmin_quality.py       — assess_quality(): "high" / "standard" / "failed"
      │                   assess_quality_fields(): per-endpoint label
      ▼
garmin_writer.py        — write_day(): writes raw/ and summary/
      │                   backup after every successful write (lazy import)
      ▼
garmin_quality.py       — _upsert_quality() + _save_quality_log()
                          atomic resume point: every day is its own checkpoint
```

### Bulk import path — daily values (JSON files of the GDPR export, v1.7.6.1)

```
Garmin GDPR export ZIP / folder
      │
      ▼
garmin_import.py       — load_bulk_with_entries(): one day at a time, parse_day();
      │                  the bytes of every JSON file go to a hook (hash, original)
      ▼
garmin_validator.py    — validate(): critical → the day is rejected
      │
      ▼
garmin_quality.py      — assess_quality(): "failed" (too little data) → rejected, left to the API
      │
      ▼
garmin_bulk_writer.py  — write_aggregates(), store_original_json()
      │                  → garmin_data/bulk/aggregates, bulk/source
      ▼
garmin_collector._finish_aggregates() — under QUALITY_LOCK, one save:
                         garmin_writer.rebuild_summary() → summary/ (API data first, the export fills)
                         quality-log entry for an export-only day (source "bulk", write false), marks
```

`garmin_bulk_json_import.run_aggregates_import()` orchestrates the first four steps; `garmin_collector._run_bulk_import()` starts it as the "json" phase, before the intraday phase. Nothing from this path is written to `raw/` or `source/`: `raw/` holds only what the API delivered. A day that is rejected is reported and is no failure of the run. Before v1.7.6.1 this phase wrote the days into `raw/` through `run_import()`; that function stays in the collector but the import dialog no longer starts it. Since v1.7.6.5 the same daily values can be built again from the JSON originals kept in `bulk/source`, without the export: `garmin_bulk_rebuild.run_aggregates_rebuild()` reads them, `garmin_import.days_from_originals()` builds the days (the kind of each file from its content), and the same per-day step (`garmin_bulk_json_import.store_day()`) validates and writes them; the popup at the start of Sync Garmin offers it while a day has an older `schema_version`. Since v1.7.6.7 the import also reads health status and pulse alert events (stored in the day's aggregates, not read by the broker yet) and keeps `gear`, `personalRecord`, `courses` and the zone files as originals; its result lists what the export held (the inventory: counts and folders only, never a file name). Since v1.7.6.8 the import also compares every day of the export with its API day in `raw/` for seven fields (equal, added by the export, differing) and prints one line per field; nothing is overwritten or stored, and the comparison runs only when an export is imported.

### Bulk import path — heart-rate series (FIT files of the GDPR export, v1.7.6)

```
Garmin GDPR export (ZIP / folder / inner ZIP / single .fit)
      │
      ▼
garmin_bulk_export_scanner.py — iter_fit_files(): (sha256, bytes) once per content
      │
      ▼
garmin_bulk_fit_reader.py     — parse_fit(): whole-file checks, messages
      │
      ▼
garmin_bulk_normalizer.py     — plan_days() (day windows from raw/stats), SampleCollector: samples per local day
      │
      ▼
garmin_bulk_writer.py         — write_day(), store_original() → garmin_data/bulk/
      │
      ▼
garmin_collector._mark_bulk_days() → garmin_quality.record_bulk_intraday()
                              — entry["bulk"]["intraday"] and last_checked (the MCP cache re-reads the day)
```

`garmin_bulk_import.run_intraday_import()` orchestrates the four modules; `garmin_collector._run_bulk_import()` starts it after the JSON phase (the day windows come from `raw/stats`, or for a day without a usable one from the window the JSON phase stored in `bulk/aggregates`). The store is read by the broker as a second track for `heart_rate_series` (`REFERENCE_BROKER.md`). Nothing from this path is written to `raw/`, `source/` or `summary/`.

### Bulk store protection path (v1.7.6.2)

```
garmin_collector — sync start (step 3g) and the end of a bulk import:
      │
      ▼
garmin_backup_bulk.backup_all()        — day files → monthly ZIPs, originals → one ZIP per hash prefix
      │                                  (garmin_backup_common: the shared flow); a failure is a warning
      ▼
garmin_data/backup/bulk/

garmin_silo_check.check_silos()        — #8 bulk file lost (marks in quality_log.json), #9 original missing
                                         (FIT and JSON; day files and the names in backup/bulk/source)
      │
      ▼
garmin_silo_repair.repair_silos()      — read_day_copy() / read_original_copy() → garmin_bulk_writer.import_day_file()
                                         / store_original(); an aggregates day gets its summary made again

garmin_mirror → garmin_container       — sections bulk, bulk_source, diary (v1.7.8)
garmin_import_mirror                   — the bulk part before the raw days: import_day_file() / store_original()
```

Since v1.7.6.2.1 the raw backup (`garmin_backup.py`) and the source backup (`garmin_backup_source.py`) are thin shells over the same
`garmin_backup_common` flow. A monthly backup ZIP that does not open or fails its check is left untouched (the month folder stays
as the fallback, one error line names the ZIP); the app does not repair it.

The writer decides every time: a fuller stored day is kept, a file that fails the check is refused. An export-only day (quality log `write` false, no raw file in the container) is no error of the mirror import.

### Personal API path (v1.7.9.x)

```
garmin_personal_run.select_days()         — the days to fetch, newest first: the own store, other sources, the window,
      │                                      the give-up filter, the call budget
      ▼
garmin_personal_api.PersonalApi           — connect() with the key of garmin_personal_key; a stop error
      │                                      (key, 401/404, 429, budget) ends the run
      ▼
garmin_personal_day.process_day()         — fetch_answers() → garmin_personal_adapter.build_raw() → judge the day
      │                                      → garmin_personal_writer.write_day() (day file + source file),
      │                                      or an empty answer is counted
      ▼
garmin_personal_finish.apply_personal()   — summary/ (garmin_writer), entry and mark (garmin_quality), under
      │                                      QUALITY_LOCK, saved once by the orchestrator
      ▼
garmin_backup_personal.backup_all()       — personal/ → backup/personal/; a failure is a warning

garmin_personal_entry.main()              — the one entry (v1.7.9.7): console and session log, run_personal() under
                                           the Personal lock, exit code and flags; started by the Sync buttons
                                           and by scheduler/daily_update.py in variant B
garmin_collector — sync start (step 3g-2): garmin_backup_personal.backup_all(), no run, no API call
garmin_mirror → garmin_container          — sections personal, personal_source (v1.7.9.5)
garmin_import_mirror                      — step 4c (the files, through the writer), step 5c (the finish step)

garmin_personal_force (variant B)         — preview(): the days fetched into memory and compared, nothing written;
                                           commit(): per confirmed day the safety copies (garmin_force_refetch),
                                           the forced write (garmin_personal_writer), summary/ (garmin_writer),
                                           the counter, then entry and mark (garmin_personal_finish) — with a way back
```

The store is read, never copied into `raw/`: `garmin_writer` (the summary, `get_raw`) and `garmin_health_map` join it with `raw/` per key by the rule in `garmin_density` (more content wins, a tie goes to `raw/`). The old access (`garmin_api`) and its path above are unchanged in variant A; in variant B `garmin_api.login()` stops before it touches the library.

### Self-healing loop

On a schema-version mismatch (`CURRENT_SCHEMA_VERSION` in
`garmin_normalizer.py`):
1. The collector detects outdated summaries via the `schema_version` field
2. `garmin_writer.read_raw()` loads the existing raw file
3. The normalizer re-summarizes from raw — no API call needed
4. The user sees a backup dialog before the migration runs
5. The MCP cache notices the new schema number by itself and reads the health
   days again (`mcp_update._reconcile_summary_schema()`, v1.7.6.6)

### Downgrade protection

`garmin_collector.main()` checks before every write whether the new API
result is qualitatively worse than what's already stored. **The write is
blocked** if the new result is inferior. This guard sits in the
collector, not in the writer or the quality module.

---

## 5. Data pipeline — Context

Context data (weather, pollen, air quality) follows the same shape as the
Garmin pipeline, structurally simpler since there is no bulk-import path
and no intraday concept:

```
External API (Open-Meteo / Brightsky-DWD)
      │
      ▼
{source}_plugin.py       — metadata only: endpoints, field names, aggregation rules
      │
      ▼
context_api.py           — fetch(): chunked requests, retry with backoff,
      │                     per-source parser (hourly-to-daily aggregation
      │                     where applicable)
      ▼
context_writer.py        — write(): sole owner of context_data/, atomic write
```

Each context source is a self-contained plugin — adding a new one means
adding a new plugin file, never touching the collector or writer. The
plugin itself carries no executable logic beyond declaring what to fetch
and how to aggregate it; `context_api.py` is the only place that actually
calls out to the network.

---

## 6. Dashboard pipeline

```
dashboards/{name}_dash.py   — specialist: declares META, fetches data via
      │                        health_map/context_map, returns a neutral dict
      ▼
dashboards/dash_runner.py   — orchestrates: scans available specialists,
      │                        drives the build for the requested formats
      ▼
layouts/dash_plotter_*.py   — plotter: renders the neutral dict to one
                               output format (HTML, Excel, JSON) — no
                               knowledge of where the data came from
```

A specialist never reads a file directly and never writes an output file
itself — it hands a plain dict to a plotter, which is the only thing that
touches disk on the output side. This separation is what lets new output
formats or new dashboards be added independently of each other.

`dashboards/custom_dash_builder.py` is the one deliberate exception to the
naming convention: it builds an in-memory specialist object at runtime
from a free field selection, rather than being a static `*_dash.py` file
discovered by `dash_runner.scan()`.

The Health Summary PDF (v1.7.9.11) keeps the same three layers but does not
use `dash_runner` at all: `dashboards/health_summary_report.py` calculates,
`layouts/report_pdf.py` writes the PDF, and the popup starts both directly.
It needs several periods in one run, and the Daily Sync, which builds every
format of every dashboard, must not create it every day.

---

## 7. Data silos and sole-write authority

Three parallel silos under `garmin_data/`, each derived from the one
before it by a real transformation — not a copy:

| Silo | Content | Derived from |
|---|---|---|
| `source/` | Unmodified raw API response, written before any pipeline processing | Nothing — this is the ground truth |
| `raw/` | Canonical, normalized form (`garmin_normalizer.normalize()`) — guarantees a consistent shape (e.g. a `date` field) regardless of which path (API or bulk import) produced it | `source/`, via `normalize()` |
| `summary/` | Compact, derived daily values (`summarize()`) | `raw/`, via `summarize()`; since v1.7.6.1 for a day with export data resolved from `raw/` and the day's aggregates in the bulk store (API data first, the export fills what is missing) |

**Diary (v1.7.8):** `diary_data/` is not part of this chain and cannot be rebuilt from anything: it holds what the
user typed by hand. Its protection is a second copy — `garmin_data/backup/diary/` (written by `diary_backup`,
only valid files, a copy is never deleted) and the section `diary` of the mirror container. A restore goes only
through `diary_writer` (`restore_day`, `restore_master`) and never replaces a readable file.

Reconstruction only ever flows forward through this chain: a lost
`summary/` file is rebuilt from `raw/` (and, for a day with export data, the bulk store's aggregates); a lost `raw/` file can be rebuilt
from `source/` by replaying it through `normalize()` again — never the
other way around.

**Bulk store (v1.7.6, extended v1.7.6.1):** `garmin_data/bulk/` is a separate store beside these three silos, not a fourth step of the chain. Its source is the Garmin export, not the API: the heart-rate series (one JSON file per local day in `bulk/raw`), the daily values (one JSON file per local day in `bulk/aggregates`) and the export's own files kept by SHA-256 in `bulk/source`. `source/` and `raw/` are never derived from it and it is not rebuilt from them; `raw/` holds only API data. The one place where the two meet is `summary/`, which is resolved from both (the API data win). Its only writer is `garmin_bulk_writer.py`. Since v1.7.6.2 it is protected like the silos: `garmin_backup_bulk.py` backs it up (`backup/bulk/`), the mirror container carries it in the sections `bulk` and `bulk_source`, and the silo check finds lost files (#8, #9) that the repair restores from the backup — always through the bulk writer. The silo check itself reads only file names, the marks of the quality log and, for #9, the `source_files` of the intraday day files.

**Personal store (v1.7.9.3):** `garmin_data/personal/` is a second separate store beside the silos, like the bulk store, and not a step of the chain. Its source is the official Personal API: one day file per local day in `personal/raw`, the answers as they came in `personal/source`, and the counter of empty answers (`personal_empty_answers.json`). `source/` and `raw/` are never derived from it, and `raw/` holds only data of `garminconnect`. Its only writer is `garmin_personal_writer.py`; it is protected by the backup `backup/personal/` (`garmin_backup_personal.py`) and the mirror sections `personal` and `personal_source`. A day only the Personal store holds gets its `summary/` file and a quality-log entry (source `personal`) from `garmin_personal_finish`. The silo check counts such a day as no orphan summary (#5) and does not judge the content of the store; `garmin_personal_writer.check_store()` does (v1.7.9.5, block P4d-2: damaged, unreadable, newer-schema and wrong-head files and the counter file, shown as the lines #10 to #12 of the Archive tab; it only reports, no repair is built). A deliberate new fetch of days the store already holds is the Personal Force-Refetch (`garmin_personal_force.py`, v1.7.9.6, not wired yet): the preview writes nothing, the commit writes only through the owners, with safety copies in `backup/force_refetch/personal/`.

Conservative guard for `source/` — "freeze-when-present":

| Existing file | New response | Action |
|---|---|---|
| none | any | write |
| intraday absent | present | write |
| intraday absent | absent | write (refresh, harmless) |
| intraday present | present | skip (first good capture wins) |
| intraday present | absent | skip_warn (degradation blocked) |

### Silo reconciliation (`garmin_silo_check.py`)

Read-only drift detection. Recognizes four inconsistency categories:

- `raw_without_quality` — a raw file with no quality-log entry
- `source_without_raw` — a source file with no matching raw file
- `summary_without_raw` — a summary with no raw file and no export data
- `raw_without_summary` — a raw file, or export data (a file in `bulk/aggregates`), with no summary

A day with an aggregates file is *export data* (v1.7.6.1): it may have no raw file at all, so its summary is no orphan and, if missing, is rebuilt from the aggregates.

**No repair inside the silo check itself** — pure detection. Repair runs
through `garmin_silo_repair.py` (`repair_silos()`, headless-callable, not
a Leaf Node), which itself delegates to the existing owner modules
(`garmin_writer`, `garmin_quality`, `garmin_normalizer`) and never writes
directly.

### Context archive integrity check (`context_silo_check.py`, v1.7.2.3)

Same detection/repair split, applied to `context_data/` instead of
`garmin_data/`: `context_silo_check.py` (read-only — missing days,
coordinate plausibility via haversine distance against the day's
configured location) finds problems, `context_silo_repair.py` fixes
them — but unlike `garmin_silo_repair.py`, a flagged coordinate means
the archived *values* themselves are wrong for that location, not just
a label, so the fix is a real re-fetch (`context_api.fetch()` +
`context_writer.write()`), never a metadata-only patch. Sole-write
authority for `context_data/` is unaffected — every write still goes
through `context_writer.py`.

**Keeping the MCP SQLite proxy in sync without breaking single-writer-
process:** a repair also marks the affected `(date, source)` pending in
`CONTEXT_RESYNC_PENDING_FILE` — `context/` never touches `mcp_cache.db`
directly, only `clients/mcp_sql.py` does, from inside whichever process
runs `clients/mcp_update.sync_all()` (see `REFERENCE_MCP.md`/
`clients/mcp_sql.py`'s connection-model docstring). The marker is
consumed by the next `sync_all()` run (server startup, `refresh_cache()`,
export or daily run), which invalidates the stale SQLite row — no new
crossing point, and `mcp_sql.py` stays the only module that writes the
database.

---

## 8. Quality model

### Quality labels

| Label | Meaning |
|---|---|
| `high` | Intraday data present (HR curve, stress timeline, Body Battery) |
| `standard` | Full daily summary, no intraday |
| `failed` | No usable data |

**Downgrade protection:** `high` stays `high`. `_upsert_quality()` never
writes a worse label over a better one.

### quality_log.json

Checksum-protected via SHA-256 over stable core fields. On a mismatch:
auto-restore from `backup/log/` plus a yellow warning label in the GUI.

Full entry format, checksum fields, and migration paths:
→ [REFERENCE_GARMIN.md](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/REFERENCE_GARMIN.md)

### Facade pattern (`garmin_quality.py`)

Implementation lives in `garmin/quality/` submodules (`_io`, `_assess`,
`_scan`, `_maint`, `_stats`). `garmin_quality.py` re-exports every public
symbol — callers always import from `garmin_quality`, never from a
submodule directly.

---

## 9. Threading discipline

### QUALITY_LOCK

`QUALITY_LOCK = threading.Lock()` — defined in `garmin_quality.py`.

**Required:** every load-modify-save cycle on `quality_log.json` must hold
the lock.

```python
with quality.QUALITY_LOCK:
    data = quality._load_quality_log()
    quality._upsert_quality(data, ...)
    quality._save_quality_log(data)
```

Submodules of `garmin/quality/` never acquire the lock themselves — that's
the job of whichever module is orchestrating the call. Several modules
acquire `QUALITY_LOCK` directly, each holding it continuously from load to
the final save, as required by the hard rule in §3.

### Worker rule

- Background workers: file-only — never touch widgets
- `sys.excepthook` (main thread): fail-loud, writes a crash log, shows a message box, `exit(1)`
- `threading.excepthook` (workers): fail-isolated, writes a crash log, the thread dies, the GUI stays up

### Lockless read

`quality_log.json` is written atomically through `atomic_io` (a temporary file, `fsync`, then `os.replace()`; a locked file is tried again, so a save can take up to a second longer) — a
concurrent read always sees a complete file. Lockless reads are therefore
safe.

### Timer safety

The background timer and bulk import must never write to `raw/` and
`summary/` at the same time. The timer is paused before an import starts
and resumed in a `finally` block afterward.

---

## 10. Security and token management

### Token encryption

`garmin_security.py` stores the token encrypted. Principles:
- Symmetric encryption (AES-GCM)
- The encryption key lives in Windows Credential Manager (WCM), never on disk
- A login with a saved token hands the token to the library as a string from memory: no plaintext token file or folder is created (v1.7.8.3); only the SSO login (first setup) lets the library write `garmin_tokens.json` into a temporary folder, which is removed right after the token is encrypted (and at the start of every later login)
- A token pair the library renews by itself is saved again, encrypted and atomically (v1.7.8.3, issue #25); a failed save never stops a sync and is reported in the log and in `garmin_token_log.json`. Known limit: after an SSO login a renewal in the same session lets the library re-create the plaintext file until the next login removes it

Algorithms, iteration counts, and implementation detail:
→ [REFERENCE_GARMIN.md](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/REFERENCE_GARMIN.md) · [SECURITY.md](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/SECURITY.md)

### Personal API key (v1.7.9.2)

`garmin_personal_key.py` stores the key of the official Personal API like the token: AES-GCM encrypted in `garmin_data/log/personal_key.enc`, the AES secret in the Windows Credential Manager (`personal_api_enc_key`), never on disk. The key and the access token are registered with `garmin_redact` before any use and appear in no log line, error text, mirror, backup or metadata map. In the app (variant B, v1.7.9.7) the key is entered in the Settings tab: `app/key_mask.py` takes it from a password field, empties the field at once and hands it to `store_key()`; the status is read only through `key_info()`, a message names the type of an error and never its text, and a key store that cannot be read leaves the key in place. The key is read in the memory of the GUI process while a Personal access is open (the string cannot be wiped in Python), the same state as the password in variant A.

### Credential redaction in logs

`RedactFilter` is registered at every logging entry point. Credentials
never appear in log files.

### Plaintext archive (a deliberate choice)

`raw/`, `summary/`, `personal/`, `context_data/` and `diary_data/` are plaintext JSON — **no
at-rest encryption**. This is an explicit trade-off: openness and
readability with any tool are core goals of the project. Users who need
encryption at rest use the AES-256-GCM-encrypted Mirror export instead.

---

## 11. Build targets

Three build targets, each serving a different audience:

| Target | Description | Requires |
|---|---|---|
| T1 | Dev mode, run from source | Python + dependencies |
| T2 | Standard EXE | Python 3.12+ on the target machine |
| T3 | Standalone EXE | Nothing — fully self-contained |

`build_manifest.py` is the single source of truth for which scripts and
data files go into each target — both build scripts (`compiler/build.py`
for T2, `compiler/build_standalone.py` for T3) import their script and
hidden-import lists from it rather than maintaining their own copies.
`validate_scripts()` runs before PyInstaller starts, checking that every
required file exists and contains an expected function/class signature —
the build aborts immediately on a mismatch rather than producing a broken
EXE that fails at runtime.

Both build scripts run PyInstaller from a shared, isolated venv
(`compiler/build_manifest.py::BUILD_VENV_DIR`; since v1.7.9.8 variant B has its own venv with the
suffix `_b`, built from `requirements-personal.txt`), not the system Python —
prevents a package installed for a different project on the build machine
from being swept into a GLA build (a >8 GB T3 ZIP was traced to exactly
that; see `CHANGELOG.md`). `compiler/build_gui.py` ("🦄 Garmin Local
Archiv Builder") is an optional Tkinter front end for the same
copy-then-build workflow, not a new build target.

**(v1.7.3.4)** T2+T3 can also be built via GitHub Actions
(`.github/workflows/build-release.yml`, `workflow_dispatch`-only — a
manual, one-click trigger, never automatic on push). It runs the same
`build_all.py` pipeline through a thin CI-only wrapper
(`compiler/build_all_github.py`) and, only on success, publishes a
GitHub Release with the eight build outputs (v1.7.9.8: T2 and T3 of
variant A and B, each ZIP with its `.sha256`). The release is created as a
draft and published only after all uploads; a failed upload deletes the
draft and fails the run. Since v1.7.9.9.1 these are two jobs: `build` runs
the pipeline with read access only, `publish` checks the eight files again
and is the only job with write access; the tag is set on the built commit.
`build_all.py` builds A in the working folder and
B from a copy in `%TEMP%`. Local builds via
`build_all.py`/`build_gui.py` are unaffected and remain the primary
path.

---

## 12. garmin_config.py — coupling risk

`garmin_config.py` is the most connected module in the project: roughly
30 direct importers. That makes it the primary structural coupling risk.

### What that means

Any change to `garmin_config.py` — a new constant, a renamed path, a
changed default — potentially affects every one of those importers. The
module is de facto a global namespace for the whole project. No other
module comes close to this many dependents.

This is not a bug, it's a deliberate choice: `garmin_config` is the only
place environment variables are read and resolved into paths. The
alternative — scattered environment-variable reads across every module —
would be worse.

### What this means for changes

Before any change to `garmin_config.py`:

1. **Run a full dependency scan** — shows every current importer, not just the expected ones
2. **Check backward compatibility** — renaming a constant breaks all importers simultaneously; prefer introducing an alias and deprecating the old name
3. **Respect the lazy-import pattern** — several modules (`garmin_security.py`, `garmin_source_writer.py`) import `garmin_config` lazily, *inside* functions, not at module level. Reason: the test suite sets `GARMIN_OUTPUT_DIR` and calls `importlib.reload(cfg)` — a module-level import would freeze the wrong path. This pattern is mandatory for any module that needs to be reloaded in a test context.
4. Prefer additive changes (new constant, new optional parameter) over renames or removals wherever possible.

---

## 13. garmin_app_controller.py — the bridge between GUI and pipeline

`garmin_app_controller.py` is the sole permitted bridge between the GUI
layer and pipeline logic that would otherwise require the GUI to reach
into `garmin/` internals directly. It holds no GUI framework imports of
its own — pure functions, return values and callbacks only — but is
explicitly allowed a small, documented set of direct reads
(`quality_log.json` for status displays, `device_table.json` for the
device list) rather than going through the full broker chain, since these
are GUI-status reads, not pipeline writes. Each such exception is marked
`INTENTIONAL DIRECT READ` in the code and listed under Documented
Exceptions in `REFERENCE_GARMIN.md`.

It also owns how settings reach a run inside the app's own process:
`apply_env()` writes the environment and reloads `garmin_config`, and undoes
both when a value cannot be used (v1.7.9.9). Setting `os.environ` without that
reload has no effect, because the configuration is read only once.

Panels never call pipeline modules directly for anything beyond these
documented reads — every write-triggering action (sync, repair, device
rename) goes through the controller, which is what keeps the GUI
replaceable (as happened during the PyQt6 migration) without touching
pipeline code.

---

---

# Part II — Development Process

---

## 14. Test suite

The suites listed in `run_tests.ps1` (one list; counts in `docs/METRICS.md`) cover the full pipeline, no
network or GUI required except where noted:

| Suite | Scope |
|---|---|
| `test_local.py` | Garmin pipeline, cross-module checks (determinism, invariants, robustness, end-to-end) |
| `test_<module>.py` | Garmin pipeline, one file per module of `garmin/` (`test_normalizer`, `test_validator`, `test_writer`, `test_quality`, `test_backup`, `test_container_mirror`, `test_collector`, `test_api`, ...); shared setup in `tests/gla_testenv.py` |
| `test_personal_*.py`, `test_density.py`, `test_backup_personal.py` | The Personal API (v1.7.9.2 to v1.7.9.6): key store, access, adapter, day, run, finish, orchestrator, writer, the density rule, the backup and the Force-Refetch (`test_personal_force.py`) — a fake session and an in-memory `keyring`, no network, no real Credential Manager |
| `test_prop_*.py`, `test_fuzz_parsers.py` | Property tests and parser fuzzing with generated inputs (`hypothesis`, derived examples, v1.7.6.11) |
| `test_gaps_*.py` | pytest tests for rules a mutation round found unchecked (v1.7.9.10) |
| `test_local_context.py` | Context pipeline (external APIs mocked) |
| `test_dashboard.py` | Dashboard pipeline (maps, specialists, plotters) |
| `test_broker.py` | Broker layer (`health_map`/`gateway_map` routing, `metadata_map`) |
| `test_mcp.py` | MCP layer (`mcp_map` protocol translation) |
| `test_export.py` | Export Layer (`exports/` adapters, `export_common.collect()`) |
| `test_app_logic.py` | App layer (entry points, path resolution) |
| `test_updater.py` | Self-updater (T2/T3 update flow) |
| `test_qt_app.py` | PyQt6 App layer (run via `pytest`) |
| `test_cloud_llm.py` | Cloud LLM connector |
| `test_mcp_tool_chat.py` | MCP tool-calling turn loop |
| `test_cloud_tool_chat.py` | Cloud LLM + MCP tool-calling turn loop |
| `test_chat_session_store.py` | Chat session store |
| `test_atomic_io.py` | The shared atomic-write helper (modes, retry, errors, the import the way the collector subprocess does it) |
| `test_cloud_credential_store.py` | Cloud credential store |
| `test_mcp_process.py` | MCP server process control |
| `test_health_summary.py` | Health Summary PDF: periods and key figures, the PDF read back, the dialog and the data folder check (pytest-qt, v1.7.9.11) |
| `test_export_scan.py`, `test_export_scan_fit.py`, `test_export_scan_day.py` | Export Scan modules (removable, v1.7.7) |
| `test_diary.py`, `test_diary_panel.py` | Diary package (script, no Qt) and the Diary tab with its dialogs (pytest-qt); the diary section of the mirror container is covered by `test_container_mirror.py` and `test_import_mirror.py` (removable, v1.7.8) |
| `test_static.py` | Lint + security scan + AST-based regression guards (also: no own copy of the atomic-write pattern outside `atomic_io.py`, v1.7.8.2) |

`test_build_output.py` is not part of `run_tests.ps1` — it runs as
`build_all.py`'s post-build validation pass against the actual built
output (both targets), not the pre-build gate.

The tests of the modules added in v1.7.6.x were also checked by mutation testing (small deliberate changes in the
code that the tests have to notice). The tools live outside the repository; the rounds, the way tests are written for
it and the list of changes known to be harmless are in `docs/MAINTENANCE_MUTATION.md`. A round changes tests only.

Expected coverage varies by layer — the pipeline core (`garmin/`) is
tested densely since it's the critical data path; the GUI layer is
structurally harder to test and carries deliberately lighter coverage.
Entry points that run only as a subprocess (`garmin_collector.main()`)
show near-zero direct coverage in a coverage report — a structural
limitation of the subprocess model, not a real gap; the same code path is
exercised end-to-end by the E2E tests in `test_local.py`.

Before either build target is produced, `build_all.py` runs
`run_tests.ps1` (all suites, one list) as a hard gate and aborts on its
exit code; a smaller post-build chain validates the build's own output
afterward.

---

## 15. Session workflow

Each unit of work runs through a strict phase sequence — **Evaluate →
Analyze → Build Order** — no phase skipped, no code changed without an
explicit build order following a confirmed analysis. This mirrors the
project's own hard rule in §3: no build order without a current
dependency picture of the modules the change will touch.

### Required steps before any build order

```
1. Load project context relevant to the session's stated goal.
2. Dependency check: with direct file access, a repo-wide search for
   every reference to each symbol the change touches (function, constant,
   class attribute, label set); the result (files and places) is named
   before the build order is issued. Where the AI has no file access and
   sees only what is pasted, a pattern- and AI-assisted scanner runs
   against the codebase instead and produces a report of matches that
   plausibly need attention; obvious misclassifications are filtered
   before anything is treated as confirmed.
3. Scope: the target file is read before any edit or anchor — never from
   memory, even if it looks familiar. Where the AI has no file access, a
   symbol map (function/method signatures, constants, class attributes)
   is generated for every file the change might touch, to reduce the risk
   of wrong cross-file assumptions about files that aren't directly edited.
4. Cross-reference check: the affected sections of the reference and
   maintenance documentation are checked against the confirmed scope.
5. Only after steps 1–4: the build order is issued.
```

### Multi-model review gate

For cross-module refactors or anything touching security-relevant code,
independent review from more than one AI model is required, not optional.
The intersection of findings across models is treated as the
highest-priority signal. Each finding is still evaluated critically
before being adopted — a flagged issue isn't automatically correct just
because a model raised it.

### After a build order

```
Change made (anchor written from the actual file state, or delivered and
applied) → tests run → protocol section written (reason, findings, checks,
limits) → documentation updated (changelog, roadmap, affected
reference/maintenance sections, README) → lint clean → next session's
starting context prepared
```

### Tooling

The scanning, anchor-application, and dependency-mapping tools that
support this workflow are maintained as a separate, general-purpose
toolkit — [`GLA-NeedfulThings`](https://github.com/Wewoc/GLA-NeedfulThings) —
kept independent of this repository so the tooling can be reused across
projects. Diagnostic tooling for deeper runtime-behavior verification
(the "netz2" scenario scripts) lives there too, under
[`netz2_diagnostics`](https://github.com/Wewoc/GLA-NeedfulThings/tree/main/netz2_diagnostics).

### Required steps before any release build

1. Lint check — zero errors
2. Full test suite — all green
3. `version.py` updated to the new version number

---

## 16. Anchor delivery format

Changes to existing files are recorded as a precise, parseable block that
both a human and a tool (`apply_anchors.py`) can apply mechanically. The
anchor holds the change and nothing else; reasons, findings and checks live
in a separate protocol file (see "Anchor and protocol" below).

### Format

```text
## FILE: path/to/file.py

### ALT
<<<ALT>>>
exact text as it currently stands in the file (whole lines, found exactly once)
<<<ALT_END>>>
### NEU
<<<NEU>>>
replacement text
<<<NEU_END>>>
```

**Rules:**

- The four marker lines each stand on a line of their own (sentinels, no
  code fences); outside the blocks there is no text
- Paths are relative to the project root and the file must exist; an anchor
  cannot create a file — a new file is listed in the protocol with path and purpose
- `ALT` occurs in the target exactly once (compared without line ends and
  trailing spaces), as whole lines, with no blank line at its edge; a
  too-short anchor gets neighbouring lines until it is unique
- Several `ALT`/`NEU` pairs per file are allowed in one `## FILE:` section;
  their `ALT` areas must not overlap
- `NEU` replaces `ALT` completely; insertion: `ALT` = anchor lines, `NEU` =
  `ALT` plus the new text; deletion: `NEU` contains only `#DELETE` (an empty
  `NEU` is an error)
- Idempotent: if `NEU` already stands in the file, the anchor counts as applied
- Text that itself contains the markers, or `## FILE:`, `### ALT`, `### NEU`
  at the start of a line, cannot be delivered as an anchor (the parser would
  cut it off); such a change is described in the protocol instead
- **The target file is always read before an anchor is written** — never
  reconstructed from memory. When the AI edits the file directly, the anchor
  is written afterwards from the actual state (`ALT` = before, `NEU` = after)
  and checked read-only against the parser (every anchor parses, every `NEU`
  is found in the target)
- `garmin_app_standalone.py` is always written out explicitly, never treated as identical to `garmin_app.py`

### Applying anchors

A two-pass parser applies these mechanically:

1. **Pass 1 — Locate:** find every `ALT` block in every referenced file and
   collect all errors (`NOT FOUND`, `AMBIGUOUS`, overlap)
2. **Pass 2 — Write:** only if pass 1 is clean, apply every `NEU` block

Overlap detection catches `ALT` blocks that overlap each other — a
reliable signal that the anchor itself has a bug. The parser tool itself
is always delivered as a complete file, never as an anchor delivery
against itself.

### Anchor and protocol

Two records with separate jobs and no duplication. The **anchor** answers
*which file changed how* and exists only when a file changed. The
**protocol** (`PROTOKOLL.md`, append-only, one dated section per step)
answers everything else: the reason, the assessment and options, findings
with their root cause, the checks that were run (tests, counter-tests),
known limits, and new files. Git commit messages stay a third, one-sentence level.

---

## 17. Roadmap overview

> Authoritative source: [ROADMAP.md](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/ROADMAP.md) in the repository.

### Architectural direction (stable)

Planned development follows a sequence of increasing complexity:

| Stage | Focus | Architectural significance |
|---|---|---|
| v1.6.x | Dependency audit · render registry · live dashboard | Internal consolidation before expansion |
| v1.7.x | MCP Server + SQLite proxy | LLM access to the archive via the Model Context Protocol; `mcp_map.py` as a pure protocol translator over `gateway_map.py` |
| v1.8 | FIT pipeline | A new, independent pipeline alongside the health pipeline; `fit_map.py` as a peer broker |
| v2.0 | Multi-source architecture | Garmin + other sources, each fully isolated with its own silos |

**Invariant:** every new pipeline follows the same principles as the
Garmin pipeline — sole-write-authority, Leaf-Node isolation, the broker
pattern. The v1.x work is deliberate groundwork for v2.0.

---

## Appendix: Garmin pipeline module quick reference

| Module | Role | Leaf Node |
|---|---|---|
| `garmin_collector.py` | Orchestrator — decides, delegates, coordinates | No |
| `garmin_config.py` | Configuration, environment variables, paths (~30 importers — highest coupling risk) | No |
| `garmin_api.py` | Login + all Garmin Connect API calls | No |
| `garmin_security.py` | Token encryption, AES-256-GCM | No |
| `garmin_validator.py` | Structural validation against `garmin_dataformat.json` | **Yes** |
| `garmin_normalizer.py` | Canonical schema + `summarize()`. Schema version documented in `REFERENCE_GARMIN.md` | No |
| `garmin_quality.py` | Facade: quality assessment, sole owner of `quality_log.json` | No |
| `garmin_sync.py` | Determines missing days | No |
| `garmin_writer.py` | Sole owner of `raw/` + `summary/`; resolves the summary of a day with export data (v1.7.6.1) | No |
| `garmin_import.py` | GDPR export importer | No |
| `garmin_bulk_fit_reader.py` | FIT bytes → messages (v1.7.6) | **Yes** |
| `garmin_bulk_export_scanner.py` | Finds the FIT files in a Garmin export (v1.7.6) | **Yes** |
| `garmin_bulk_normalizer.py` | Day boundaries and samples per day (v1.7.6) | **Yes** |
| `atomic_io.py` | The one shared helper for atomic writes — temporary file, `fsync` by mode, swap, a locked file tried again (v1.7.8.2); lives in `garmin/` because the collector subprocess has only that folder on the module path | **Yes** |
| `garmin_bulk_writer.py` | Sole owner of `garmin_data/bulk/` — series, daily values and originals (v1.7.6, aggregates v1.7.6.1) | No |
| `garmin_bulk_import.py` | Intraday phase of the export import — orchestrates the four modules above, writes only through `garmin_bulk_writer` (v1.7.6) | No |
| `garmin_bulk_json_import.py` | Daily-values phase of the export import — orchestrates `garmin_import`, `garmin_validator`, `garmin_quality` and `garmin_bulk_writer`, writes only through `garmin_bulk_writer` (v1.7.6.1) | No |
| `garmin_source_writer.py` | Sole owner of `source/` + `source_api_log.json` — writes files, calls `garmin_source_quality` for the guard decision | No |
| `garmin_source_quality.py` | Sole owner of the **assessment logic** (not the files) — no write access, called by `garmin_source_writer` | **Yes** |
| `garmin_silo_check.py` | Read-only drift detection | **Yes** |
| `garmin_silo_repair.py` | Headless-callable repair core for the four silo-drift categories — delegates to owner modules, never writes directly | No |
| `garmin_repair_devices.py` | Removable repair of the device of days without one, read from the kept FIT originals (v1.7.6.9) — delegates to `garmin_quality` and `garmin_migration_snapshot`, never writes directly | No |
| `garmin_repair_predictions.py` | Removable repair of the race predictions of the archive (v1.7.6.10) — delegates to `garmin_writer`, `garmin_quality` and `garmin_migration_snapshot`, never writes directly | No |
| `garmin_repair_body_battery.py` | Removable repair of the empty Body Battery day values in the summaries (v1.7.9.7) — delegates to `garmin_writer`, `garmin_quality` and `garmin_migration_snapshot`, never writes directly | No |
| `garmin_catchup_predictions.py` | Removable catch-up of the race predictions of days that hold none, asked from Garmin in range calls (v1.7.6.11.2) — delegates to `garmin_writer`, `garmin_source_writer`, `garmin_quality` and `garmin_migration_snapshot`, never writes directly | No |
| `garmin_repair_resting_hr.py` | Removable one-time repair of the resting heart rate of imported days (v1.7.5.7) — delegates to `garmin_writer` and `garmin_quality`, never writes directly | No |
| `garmin_track_migration.py` | Removable migration of the mixed archive (v1.7.6.3) — delegates to `garmin_writer` and `garmin_quality`, never writes directly | No |
| `garmin_bulk_rebuild.py` | Removable rebuild of the daily values from the kept originals (v1.7.6.5) — writes only through `garmin_bulk_json_import.store_day()` → `garmin_bulk_writer`, never directly | No |
| `garmin_export_scan.py` | Removable (v1.7.7) — reads the user's export and reports names and counts (`read_values` and `read_rows` hand numbers to the values views of the window, which keep them in memory only); writes only its two report files into the folder its caller names | **Yes** |
| `garmin_export_scan_fit.py` | Removable (v1.7.7) — counts the FIT files of an export by type and year with the bulk modules; writes nothing | No |
| `garmin_export_scan_day.py` | Removable (v1.7.7) — the heart rate of one day of an export with the modules of the import; writes nothing | No |
| `garmin_migration_snapshot.py` | Removable (v1.7.6.3) — sole owner of `backup/migration/`, the safety copy made before the migration writes | No |
| `garmin_backup.py` | Sole owner of `backup/raw/` + `backup/log/` | No |
| `garmin_backup_source.py` | Sole owner of `backup/source/` | No |
| `garmin_force_refetch.py` | Sole owner of `backup/force_refetch/` — per-day snapshot/restore for the deliberate Force-Refetch freeze-guard bypass; since v1.7.9.6 also the Personal files and the summary of a day | No |
| `garmin_personal_key.py` | Sole owner of `personal_key.enc` — the encrypted Personal API key (v1.7.9.2) | No |
| `garmin_personal_api.py` | The Personal API access — token exchange, one request per day or range, latching stop errors (v1.7.9.2) | No |
| `garmin_personal_adapter.py` | Pure — Personal API answers into the raw day format (v1.7.9.2) | **Yes** |
| `garmin_personal_day.py` | One day of the Personal run — fetch, judge, store or count an empty answer (v1.7.9.3) | No |
| `garmin_personal_run.py` | Which days the Personal run fetches (v1.7.9.3) | No |
| `garmin_personal_finish.py` | `summary/`, entry and mark of the Personal days, on a log the caller holds (v1.7.9.4) | No |
| `garmin_personal_orchestrator.py` | `run_personal()` — the whole Personal run and its exit code (v1.7.9.3) | No |
| `garmin_personal_writer.py` | Sole owner of `garmin_data/personal/` (v1.7.9.3); `check_store`, the forced write and the restore (v1.7.9.5, v1.7.9.6) | No |
| `garmin_personal_force.py` | The Personal Force-Refetch: `preview()` (fetch into memory, compare) and `commit()` (through the owners, with a way back); owns no file (v1.7.9.6); the app reaches it through `garmin_personal_force_run.py` (v1.7.9.7) | No |
| `garmin_personal_force_run.py` | The flow of the Personal Force-Refetch between the library and the dialogs: access, session log, lines, stop, fixed texts (v1.7.9.7) | No |
| `garmin_personal_lock.py` | The file lock against two Personal runs, and against two cache syncs, at the same time (v1.7.9.7) | **Yes** |
| `garmin_personal_entry.py` | The entry point of a Personal run — console and session log, exit code (v1.7.9.7) | No |
| `garmin_session_log.py` | The session log file of one run (v1.7.9.7); imports `garmin_redact` inside `start()` | No |
| `build_variant.py` | The switch between variant A and B (v1.7.9.7) | **Yes** |
| `garmin_density.py` | The measure of content and the rule "more content wins" (v1.7.9.4) | **Yes** |
| `garmin_backup_personal.py` | Sole owner of `backup/personal/` (v1.7.9.5) | No |
| `garmin_mirror.py` | Mirror operation, delegates to `garmin_container.py` | No |
| `garmin_import_mirror.py` | Mirror-import orchestrator (never writes directly) | No |
| `garmin_utils.py` | Shared utilities: date parsing, filenames | **Yes** |
| `garmin_merge.py` | Additive field-merge logic for backfill operations — `merge_field()` | **Yes** |
| `crash_handler.py` | `sys.excepthook` + `threading.excepthook` (standard library only) | **Yes** |

---

*This document covers architecture invariants and principles — these
change rarely. Version-specific detail (module APIs, schema versions,
test counts, current roadmap status) always belongs in the linked
reference documents.*
