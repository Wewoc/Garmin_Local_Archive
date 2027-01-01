# Garmin Local Archive — Global Maintenance Guide

Build process, test suite overview, release workflow, and session collaboration process.
For pipeline-specific maintenance see `MAINTENANCE_GARMIN.md` and `MAINTENANCE_CONTEXT.md`.

---

## System Architecture

![System Architecture v1.4.0](../screenshots/flowchart_garmin_v140.png)

> [!TIP]
> **Interactive version:** Open [../screenshots/flowchart_garmin_v140.html](../screenshots/flowchart_garmin_v140.html) in your browser for the full diagram with readable labels.

---

## Dashboard Pipeline

![Dashboard Pipeline v1.4.0](../screenshots/flowchart_dashboard_v140.png)

> [!TIP]
> **Interactive version:** Open [../screenshots/flowchart_dashboard_v140.html](../screenshots/flowchart_dashboard_v140.html) in your browser for the full diagram with readable labels.

---

## Module reference

Script-by-script reference for all five layers. Kept in sync with `build_manifest.py`'s `SHARED_SCRIPTS` — see "Adding a new module" below for what to update when a module is added.

Note: `garmin_extended_anaysis.py` (an Easter Egg module, separately licensed under CC BY 4.0 rather than GPL) is intentionally excluded from this reference.

**Garmin pipeline** — `garmin/`

| Script | What it does |
|---|---|
| `garmin_collector.py` | Orchestrator — decides, delegates, coordinates the full pipeline |
| `garmin_api_capability.py` | Sole owner of the API capability scan config — discovers which optional Garmin endpoints (beyond the standard fields) return real data for your account, and lets you selectively enable them. (v1.6.8) |
| `garmin_config.py` | All configuration — ENV variables, paths, constants |
| `garmin_utils.py` | Shared utilities — date parsing, no project-module dependencies |
| `garmin_api.py` | Login and all Garmin Connect API calls; since v1.7.8.3 it also saves a token pair the library renewed (`persist_token_if_changed()` after the login, the probe call and every `api_call()`), through `garmin_security`; since v1.7.8.4 one INFO line after a login says that the watch is active (`_log_token_watch()`) |
| `garmin_security.py` | Token encryption/decryption — AES-256-GCM, key stored in Windows Credential Manager; since v1.7.8.3 `read_token_json()` (token as a string in memory, no plaintext folder), `save_token_json()` (a renewed pair) and the one atomic writer `_write_encrypted()`; `load_token()` is gone |
| `garmin_validator.py` | Structural validation against `garmin_dataformat.json` — detects API changes before they reach the normalizer |
| `garmin_normalizer.py` | Unified data schema across sources + summary extraction |
| `garmin_quality.py` | Quality assessment — sole owner of `quality_log.json`. Checksum-protected, auto-restore on mismatch Since v1.7.9.3 `record_personal_days` (the mark `personal` on an entry) and `record_personal_entries` (the entry of a pure Personal day, source `personal`). |
| `garmin_sync.py` | Determines which days are missing |
| `garmin_writer.py` | Sole owner of `raw/` and `summary/` — all file writes go through here. Since v1.7.6.1 `summary/` of a day with export data is resolved from the API data and the day's aggregates (`rebuild_summary()`) Since v1.7.9.4 the resolver joins the Personal store: API, Personal, export, per key; a tie goes to `raw/`. Since v1.7.9.6 `day_winners()` answers, read only, which source each key of the resolved day comes from (the display of a force refetch). |
| `garmin_import.py` | Garmin GDPR export importer — reads ZIP or folder, yields each day (`load_bulk()`; `load_bulk_with_entries()` also gives the source entries and the bytes of every JSON file, v1.7.6.1). Since v1.7.6.5 it reads the readiness `score`, picks the latest readiness entry of a date by `timestamp`, and `detect_kind()` / `days_from_originals()` build days from files whose kind is known only by their content (the kept originals). Since v1.7.6.7: health status and pulse alert events (a mode per kind in the table `_KINDS`), the families in `_SAVED_FAMILIES` read for the hook only, a 64 MB limit per JSON file and `build_inventory()` |
| `garmin_bulk_fit_reader.py` | Leaf-Node (v1.7.6). Reads one FIT file from bytes — checks the whole file first (signature, length, CRCs), rejects with a reason, never half-reads. Replaceable (the FIT pipeline of v1.8 can take its place) |
| `garmin_bulk_export_scanner.py` | Leaf-Node (v1.7.6). Finds the FIT files in a Garmin export (ZIP in ZIP, folder, single file), yields `(sha256, bytes)` once per content, counts what it cannot read. Prints no entry name (they carry the account's e-mail address) |
| `garmin_bulk_normalizer.py` | Leaf-Node (v1.7.6). Pure calculation: day boundaries from the archive's day windows (no guessing, unknown days get no samples), 16-bit timestamp completion, samples per day |
| `garmin_bulk_writer.py` | Sole owner of `garmin_data/bulk/` (v1.7.6) — one JSON file per local day for the series (`bulk/raw`) and one for the daily values (`bulk/aggregates`, v1.7.6.1), the export's originals named by SHA-256. A day is never replaced by a smaller one; a file that cannot be read is left as it is |
| `garmin_bulk_json_import.py` | Daily-values phase of the GDPR export import (v1.7.6.1) — orchestrates `garmin_import`, `garmin_validator`, `garmin_quality.assess_quality` and `garmin_bulk_writer`; a rejected day (invalid, too little data) is reported, not a failure; preview writes nothing. Not a Leaf-Node; touches no quality log, `raw/`, `summary/` or backup. Its per-day step `store_day()` is shared with `garmin_bulk_rebuild` (v1.7.6.5). The result carries the inventory of the export, `inventory_lines()` (v1.7.6.7). Since v1.7.6.8 it can compare every day of the export with its API day (`compare_day()`, table `COMPARE_FIELDS`, `comparison_lines()`): the caller hands in a read function (`garmin_collector._raw_for_comparison`), the module itself reads no `raw/` file and gets no new import; nothing is stored |
| `garmin_bulk_rebuild.py` | Removable rebuild of the daily values (v1.7.6.5) — reads the JSON originals kept in `bulk/source`, builds the days again with `garmin_import.days_from_originals()` and writes them through `garmin_bulk_json_import.store_day()`; preview writes nothing; touches no quality log, `raw/`, `summary/` or backup. Not a Leaf-Node |
| `garmin_bulk_import.py` | Intraday phase of the GDPR export import (v1.7.6) — orchestrates the four modules above, dry-run preview, summary without names. Not a Leaf-Node; touches no quality log, backup or API store |
| `garmin_backup.py` | Sole owner of `garmin_data/backup/raw/` and `backup/log/` — incremental raw backup (a thin shell over `garmin_backup_common` since v1.7.6.2.1), quality log snapshots, restore |
| `garmin_mirror.py` | Mirror operation — copies full archive to a second location (NAS, USB, OneDrive). Writes `mirror_meta.json` on success |
| `garmin_import_mirror.py` | Mirror import — selective import from a mirror container into the local archive. Quality-rank delta, dry-run dialog, timer-safe. Since v1.7.6.2 it also takes over the bulk store (day files and originals through `garmin_bulk_writer`) and no longer counts an export-only day as an error Since v1.7.9.5 it also takes over the Personal store (step 4c) and finishes its days (step 5c: `summary/`, entry, mark), and checks the names of the `context` and `source` sections. |
| `garmin_source_quality.py` | Source quality assessment — determines whether a raw API response contains intraday data. Guards `source/` files from being overwritten by degraded responses. |
| `garmin_source_writer.py` | Sole owner of `garmin_data/source/` — stores unmodified API responses before any pipeline processing. Sole owner of `source_api_log.json`. |
| `garmin_backup_source.py` | Sole owner of `garmin_data/backup/source/` — backs up source files after each write (a thin shell over `garmin_backup_common` since v1.7.6.2.1). Provides one-time backfill for existing source files. |
| `garmin_backup_common.py` | Leaf-Node (v1.7.6.2). The monthly folder / ZIP flow of the raw backup, once, parameterised by a `BackupKind`: copy, consolidate, backfill, find and refresh changed copies, read a copy. Used by `garmin_backup.py` (raw), `garmin_backup_source.py` and `garmin_backup_bulk.py`. Since v1.7.6.2.1 a ZIP that does not open or fails its check is left untouched (month folder kept, one error line), a file the refresh cannot read counts as an error, and every error line carries the exception type and names the ZIP |
| `garmin_backup_bulk.py` | Sole owner of `garmin_data/backup/bulk/` (v1.7.6.2) — backs up the day files (monthly ZIPs) and the originals (one ZIP per hash prefix, never appended to). `backup_all()` runs at the sync start (step 3g) and after a bulk import; failures are warnings. `read_day_copy()` / `read_original_copy()` serve the silo repair |
| `garmin_personal_key.py` | Sole owner of `garmin_data/log/personal_key.enc` (v1.7.9.2) — the encrypted Personal API key and its expiry date; the AES secret sits in the Windows Credential Manager. Every failure is `(None, fixed text)`, the key never appears in a log, error text, mirror or backup; registered with `garmin_redact` |
| `garmin_personal_api.py` | The Personal API access (v1.7.9.2) — token exchange, one request per day or date range, `ENDPOINTS` table, request spacing and call budget; stop errors (401, 404, 429) latch; fixed error texts, no value and no key in any message. `test_connection()` for the app |
| `garmin_personal_adapter.py` | Pure (v1.7.9.2) — the answers of one day from the Personal API into the raw day format (`build_raw`, `MAPPING`) and `device_ids`; no file, no network |
| `garmin_personal_day.py` | One day of the Personal run (v1.7.9.3) — `fetch_answers`, `process_day`: fetch the endpoints, judge the day, store it through the writer or count an empty answer |
| `garmin_personal_run.py` | `select_days` (v1.7.9.3) — which days the Personal run fetches, newest first: the own store, other sources, the window of 130 days, the give-up filter, the budget |
| `garmin_personal_finish.py` | The finish step after a Personal run (v1.7.9.4) — `day_files`, `log_is_usable`, `apply_personal`: `summary/`, quality-log entry and mark of the stored days, on a log the caller holds |
| `garmin_personal_orchestrator.py` | `run_personal()` (v1.7.9.3) — the whole Personal run: days, connect, loop, finish step, backup step, result and exit code (0, 1, 2, 3). Not wired to the app yet (block P6.5) |
| `garmin_personal_writer.py` | Sole owner of `garmin_data/personal/` (v1.7.9.3) — one day file and one source file per day, the counter file `personal_empty_answers.json`; never replaces a day by one with fewer values; takeover functions for backup and mirror (`import_day_file`, `import_empty_answers`, `describe_container_path`, v1.7.9.5); the check `check_store` (v1.7.9.5); the forced write and the restore of the Personal Force-Refetch (`force_write_day`, `restore_personal_day_file`, `day_file_path`, v1.7.9.6); `lock_path()` gives the path of the Personal lock (v1.7.9.7) |
| `garmin_personal_force.py` | The Personal Force-Refetch (v1.7.9.6): `preview` fetches days again into memory and compares them with the stored ones (nothing is written), `commit` writes what the user confirmed, always through the owners (`garmin_personal_writer`, `garmin_writer`, `garmin_force_refetch`, `garmin_personal_finish`) and with a way back, `finish_days` makes the quality-log part good again. It owns no file; the app reaches it through `garmin_personal_force_run` (variant B, v1.7.9.7) |
| `garmin_personal_force_run.py` | The flow of the Personal Force-Refetch between the library and the dialogs (v1.7.9.7): access, session log (prefix `personal_force`), lines for the progress dialog, stop and fixed texts; `run_preview`, `run_commit`; one session at a time; no Qt, no thread |
| `garmin_personal_lock.py` | The lock against two runs that write the Personal store (v1.7.9.7): `try_lock(path)`, a byte lock on `personal/personal_run.lock`; a leaf (standard library only), taken by `run_personal()` and the commit of the Force-Refetch. Since MCP-stdio also taken by `clients/mcp_update.sync_all()` on its own file, `sqlite/mcp_sync.lock`. |
| `garmin_personal_entry.py` | The entry point of a Personal run (v1.7.9.7): console log with masking, the session log, the exit code and the two flags; started by the Sync buttons of the app and called by `scheduler/daily_update.py` in variant B |
| `garmin_session_log.py` | The session log file of one run (v1.7.9.7): `log/recent/`, a copy in `log/fail/`, old files removed; sole owner of those files of its prefix; not a leaf node (imports `garmin_redact` inside `start()`) |
| `build_variant.py` | The switch between the two builds (v1.7.9.7): `BUILD_VARIANT`, `is_personal_variant()`, `a_only_notice()`, `REQUIREMENTS_BY_VARIANT`; no imports; written only by `compiler/select_variant.py` |
| `garmin_density.py` | Leaf node (v1.7.9.4) — the measure of content (`value_count`, `real_value_count`) and the one rule "the side with more content wins" (`richer`, `merge_sides`); used by the Personal writer and `garmin_writer` |
| `garmin_backup_personal.py` | Sole owner of `garmin_data/backup/personal/` (v1.7.9.5) — backs up the Personal day files, source files and the counter file; `backup_all()` runs at the sync start (step 3g-2) and at the end of a Personal run; failures are warnings. `read_day_copy()` / `read_counter_copy()` are meant for the silo repair of the Personal store |
| `garmin_live_fetch.py` | Sole owner of `garmin_data/live/` — lightweight fetch of today's intraday data + last night's sleep for the Live Tracking view. Single-file snapshot, no history, replaced by every fetch that got an answer. Two ways (v1.7.9.12): `garminconnect` in variant A, the Personal API in variant B (written only with data and without a stop error). (v1.6.5, v1.7.9.9) |
| `garmin_silo_check.py` | Read-only silo drift detection — scans raw/, summary/, source/, and quality_log.json for inconsistencies. Surfaces gaps that the live pipeline does not catch: orphan files, missing summaries, unlogged raw days, source files without raw. Repair delegated to `garmin_silo_repair.py`. Since v1.7.6.2: finding #8 (a bulk file the quality log marks is lost) and #9 (an original an intraday day file names is missing); a day with a lost aggregates file is not an orphan. |
| `garmin_silo_repair.py` | Headless-callable core for the four repair paths that `garmin_silo_check.py` detects. Extracted from `panel_archive.py`'s `_on_silo_repair()` closure so repair is callable without a live GUI instance. Not a Leaf-Node — delegates to the existing Sole-Write-Authority modules; performs no direct file writes itself. Since v1.7.6.2: five paths — #8 and #9 restore bulk files from `backup/bulk`; #9 restores the FIT and, since v1.7.6.2.1, the JSON originals. |
| `garmin_catchup_predictions.py` | Removable catch-up (v1.7.6.11.2) of the race predictions: asks Garmin for days that hold none in range calls of at most 365 days (newest first, the start of Garmin's history found from the answers), stores an entry only for exactly its own date, never overwrites a prediction a day holds, marks days answered empty (`field_backfill_attempts`, give-up count 2). Writes only through `garmin_writer.write_day()`, `garmin_source_writer.patch_source_field()` and `garmin_quality` (`touch_last_checked()`, `record_field_labels()`, `record_field_given_up()`) under one `QUALITY_LOCK` hold and only after a checked safety copy. Not a Leaf-Node. Trigger: popup in `PanelArchive._check_prediction_catchup()` → `GARMIN_PREDICTION_CATCHUP=1` → `main()` steps 3j / 5f; `daily_update.py` step 4f only warns |
| `atomic_io.py` | Leaf-Node (v1.7.8.2), standard library only, in `garmin/`. The one shared helper for atomic writes (`write_atomic`, `write_atomic_stream`, `write_tmp`, `replace_with_retry`, `remove_quietly`, `sync_file`): temporary file, `fsync` by mode (off / soft / strict), swap, a locked file tried again (5 attempts). Used by fourteen writers (`garmin_security` for `garmin_token.enc` since v1.7.8.3); a guard in `tests/test_static.py` reports every other copy of the pattern. Rules in `REFERENCE_INVARIANTS.md` ("Atomic writes"), how to use it in `MAINTENANCE_GARMIN.md`. |
| `garmin_export_scan.py` | Leaf-Node (its one project import is `atomic_io`, v1.7.8.2), removable (v1.7.7). Export Scan, JSON side: what the user's export holds and how complete it is (`scan`, `scan_field`, `read_values`, `read_rows` (the rows of several fields by date), `read_windows`, the text and JSON report). Reads only; no file name and no value in any result or report |
| `garmin_export_scan_fit.py` | Removable (v1.7.7). Export Scan, FIT side: the FIT files of an export by type and year (`scan_fit`), with the walk and the reader of the bulk import |
| `garmin_export_scan_day.py` | Removable (v1.7.7). Export Scan, the heart rate of one local day (`prepare`, `read_day`) with the day plan and the sample collector of the bulk import |
| `garmin_repair_predictions.py` | Removable repair (v1.7.6.10) of the race predictions: places each on the raw day of its own `calendarDate`, removes the misdated copies. Content-detected (`find_candidates()`), writes only through `garmin_writer.write_day()` and `garmin_quality` (`touch_last_checked()`, `record_field_labels()`) under one `QUALITY_LOCK` hold and only after a checked safety copy (`create_snapshot(stores=("raw", "quality_log"))`). Not a Leaf-Node. Trigger: popup in `PanelArchive._check_prediction_repair()` → `GARMIN_PREDICTION_REPAIR=1` → `main()` step 3i; `daily_update.py` step 4e only warns |
| `garmin_repair_devices.py` | Removable repair (v1.7.6.9) of the device of quality-log entries without one, read from the FIT originals kept in `bulk/source`. Content-detected (`find_candidates()`: one serial on the day, every original readable), writes only through `garmin_quality.record_device_from_files()` under one `QUALITY_LOCK` hold and only after a checked safety copy of the quality log (`garmin_migration_snapshot.create_snapshot(stores=("quality_log",))`); reads `bulk/` only. Not a Leaf-Node. Trigger: popup in `PanelArchive._check_device_repair()` → `GARMIN_DEVICE_REPAIR=1` → `main()` step 3h; `daily_update.py` step 4d only warns |
| `garmin_repair_resting_hr.py` | Removable one-time repair (v1.7.5.7) of the resting heart rate of days imported from the GDPR export before v1.7.5.7 — the import had stored the 7-day average. Content-detected (`find_candidates()`), values from `source/`, writes only through `garmin_writer.write_day()` and `garmin_quality` (`touch_last_checked()`), one continuous `QUALITY_LOCK` hold. Not a Leaf-Node. Everything that belongs to it carries the marker `RESTING-HR-REPAIR v1.7.5.7`; removal list in the module docstring and in `MAINTENANCE_GARMIN.md` |
| `garmin_track_migration.py` | Removable (v1.7.6.3) migration of the mixed archive: content-detected (`scan_archive()`, `plan_migration()` with the coverage check), days made again from `source/` and summaries refreshed (`run_migration()`), safety copy first. Writes only through `garmin_writer` and `garmin_quality` |
| `garmin_migration_snapshot.py` | Removable (v1.7.6.3). Sole owner of `garmin_data/backup/migration/` — the checked ZIP of `raw/`, `summary/` and the quality log made before the migration writes, and the way back (`restore_snapshot()`) |
| `garmin_merge.py` | Additive field merge for backfill operations — never overwrites an already-populated field. Used to retroactively add newly supported data fields (like step count) to already-archived days. |
| `garmin_force_refetch.py` | Sole owner of `garmin_data/backup/force_refetch/` — snapshots the archived `source/` file for a day before a deliberate Force-Refetch overwrite, and can restore it if the new fetch turns out worse. Scope of that pair: `source/` only, not `raw/`. Flat directory, one file per day. (v1.7.1.7) Since v1.7.9.6 also the safety copies of the Personal Force-Refetch: `snapshot_personal` / `restore_personal` (the two Personal day files, `backup/force_refetch/personal/`) and `snapshot_summary` / `restore_summary` (`summary/`, `backup/force_refetch/personal/summary/`). |
| `garmin_container.py` | Sole owner of `.gla` encrypted mirror container files — creates and opens them for encrypted mirror transport. AES-256-GCM per section (quality_log, raw, summary, context), PBKDF2-HMAC-SHA256 (600 000 iterations) → HKDF per-section key derivation. Since v1.7.9.5 ten sections: `personal` and `personal_source` (the Personal store) are added; the key file is never packed, and in the two Personal folders only the day-file names the store writes (with a real calendar day) and the counter file are packed (v1.7.9.5, P4h). |
| `garmin_redact.py` | Leaf-Node — replaces live `GARMIN_EMAIL`/`GARMIN_PASSWORD` values with readable placeholders before text reaches any log sink (file, GUI widget, clipboard). Reads config fresh on every call, no caching. |

**Context pipeline** — `context/`

| Script | What it does |
|---|---|
| `context_collector.py` | Orchestrates external API collect — date range, location, plugin loop |
| `context_api.py` | Fetches external context data based on plugin metadata — supports Open-Meteo and Brightsky adapters |
| `context_writer.py` | Sole owner of `context_data/` — all file writes go through here |
| `weather_plugin.py` | Plugin metadata — Open-Meteo Weather API fields, endpoints, file prefix |
| `pollen_plugin.py` | Plugin metadata — Open-Meteo Air Quality API fields, endpoints, aggregation |
| `brightsky_plugin.py` | Plugin metadata — Brightsky DWD Weather API fields, endpoints, field-specific aggregation |
| `airquality_plugin.py` | Plugin metadata — Open-Meteo Air Quality API fields (PM2.5, PM10, AQI, NO₂, Ozone), daily mean aggregation |

**Data brokers** — `maps/`

| Script | What it does |
|---|---|
| `health_map.py` + `garmin_health_map.py` | Routes dashboard requests to Garmin data — reads `garmin_data/` Since v1.7.9.4 the Personal store is a second track for `heart_rate_series`, `spo2_series` and the sleep percentages. |
| `context_map.py` + `weather_map.py` + `pollen_map.py` + `brightsky_map.py` + `airquality_map.py` | Routes dashboard requests to context archive — reads `context_data/` |
| `gateway_map.py` | Cross-domain routing broker (v1.6.7) — pass-through to `health_map`/`context_map` (and the future `fit_map`, v1.8) for consumers that need more than one domain in a single query, e.g. the MCP server (v1.7). Not used by any of the named dashboard specialists above — they query their domain broker directly. |
| `metadata_map.py` | Archive-state introspection broker (v1.6.9.1) — coverage stats, device table, quality log, token event log, capability config, and session logs, reached via `gateway_map.get_metadata()`. Deliberately separate from the time-series brokers above — archive-state snapshots have no `date_from`/`date_to`/`resolution` concept. Reads its own files directly rather than routing to sibling `*_map.py` modules. Session-log reads pass through a sanitizer first — recognized secrets are dropped, recognized personal data (email, IP, GPS) is masked. |

Building your own tool on top of the archive? `gateway_map.py` is the recommended entry point — a single import instead of learning the `health_map`/`context_map` contracts separately. Request/response reference and usage examples: [`docs/REFERENCE_BROKER.md`](REFERENCE_BROKER.md).

**Dashboard layer** — `dashboards/` + `layouts/`

| Script | What it does |
|---|---|
| `dash_runner.py` | Auto-discovers specialists, builds report selection popup, orchestrates build |
| `*_dash.py` | Dashboard specialists — fetch data via brokers, return neutral dict for renderers |
| `dash_plotter_*.py` | Format renderers — HTML (Plotly), Excel, JSON + Markdown prompt |
| `dash_layout*.py` | Passive resources — color tokens, CSS variables, disclaimer, prompt templates |
| `garmin_mobile_landing.py` | Mobile landing page generator — writes `index.html` with archive status to `dashboards/` after every sync |

**Export layer** — `exports/` (v1.7.4)

| Script | What it does |
|---|---|
| `export_common.py` | Stateless `collect()` — reads health/context/metadata via the Shared Cache Layer (`clients/mcp_sql.py`), domain- and date-range-filtered. Called independently by every adapter, no adapter-to-adapter passthrough. |
| `export_runner.py` | Auto-discovers `*_adapter.py` modules (`scan()`), orchestrates a build across selected adapters (`build()`). Triggers `mcp_update.sync_all()` once per run before the adapter loop; non-fatal on failure. If another process keeps syncing past the wait time, nothing is built and every selection is reported as failed. |
| `export_adapters/json_adapter.py` | Writes `collect()`'s result 1:1 as JSON. |
| `export_adapters/csv_adapter.py` | Wide CSV, one row per day, `health_<field>`/`context_<source>_<field>` columns. Series/intraday fields intentionally excluded. Delimiter/decimal-separator choice (`;`+`,` or `,`+`.`). Metadata written to a separate `export_metadata.csv`. |
| `export_adapters/influxdb_adapter.py` | InfluxDB Line Protocol, full resolution incl. series/intraday fields — target use case: `garmin-grafana`. Two measurements (`health`/`context`), no metadata. |

**Desktop app**

| Script | What it does |
|---|---|
| `garmin_app_base.py` | Assembler — fixed top (panel_home) + QTabWidget: Home / Files / Settings / Chat / MCP Server (fourth tab renamed from "Ollama-Chat" to "Chat" in v1.7.2). PyQt6 QMainWindow. |
| `app/garmin_app_settings.py` | Settings persistence, keyring helpers, constants. No GUI — importable in any context. |
| `app/garmin_app_controller.py` | Application logic — ENV construction and applying it to the process (`apply_env`, v1.7.9.9), archive stats, connection checks, timer calculations. No GUI. |
| `app/panel_home.py` | Fixed top area: connection indicators, archive status, device table, Daily Actions (Daily Sync / Mirror / Timer / Documentation). Home tab: Dashboard viewer. (v1.6.0+) The Documentation button shows the three files in `app/dialog_docs.py`'s viewer, with `os.startfile` as the fallback (v1.7.6.4). |
| `app/panel_settings.py` | Settings panel — credentials, paths, sync config, context location. |
| `app/panel_connection.py` | Connection panel — connection test, dialogs only (v1.7.2.3 — Data Management moved to `panel_outputs.py`, Export/Import-to-Mirror + Reset Token removed as redundant/unused). Indicators delegated to panel_home. |
| `app/panel_archive.py` | Archive panel — integrity check, restore, clean archive, mirror operation. |
| `app/panel_timer.py` | Timer panel — background timer UI, loop, controller delegates. |
| `app/panel_outputs.py` | Outputs panel — sync, import, context sync, dashboard build, output buttons, Data Management (Restore/Silo-Check/Repair/Force Refetch, moved in from `panel_connection.py`, v1.7.2.3) + Context-Check (v1.7.2.3). Four popups now one-line delegates into `app/popups/` (v1.7.2.1 — Codereview & Cleanup); the remaining seven feature blocks now one-line delegates into `app/outputs/` (v1.7.3.1 — Codereview & Cleanup), see rows below. 1471 → 577 lines. |
| `app/dialog_context_check.py` | Context-Check findings dialog + coordinate-fix dialog (v1.7.2.3) — opened from `panel_outputs.py`. |
| `app/a_only_guard.py` | `blocked(app, what)` and `route(app)` (v1.7.9.7): what only variant A can do reports a fixed sentence in variant B; `route` picks the Personal path of Sync Garmin, Update Live (v1.7.9.12) and Force-Refetch |
| `app/archive_env.py` | `apply_base_dir(base_dir)` (v1.7.9.7): sets `GARMIN_OUTPUT_DIR` and reloads `garmin_config`; the one helper for new places that need the saved data folder |
| `app/key_status.py`, `app/key_mask.py`, `app/key_mask_wiring.py` | The key input of variant B (v1.7.9.7): the status model (no Qt), the widget with every function passed in, and the one wiring that imports the key module and the API; built only in `PanelSettings._build_key_mask()` |
| `app/outputs/force_refetch_personal.py` | The Force-Refetch of variant B (v1.7.9.7): calendar, progress and review dialog over `garmin_personal_force_run`; `app/outputs/force_refetch.py` routes to it |
| `context/context_silo_check.py` | Read-only context archive integrity scan — missing days, coordinate plausibility (v1.7.2.3). |
| `context/context_silo_repair.py` | Real re-fetch + re-write for flagged context days/sources, via `context_api`/`context_writer` (v1.7.2.3). |
| `app/popups/capability_scan.py`, `app/popups/dashboard_create.py`, `app/popups/custom_dashboard.py`, `app/popups/encrypted_dashboards.py`, `app/popups/_dashboard_build.py` | Dashboard/config popups extracted from `panel_outputs.py` (v1.7.2.1), one file per popup plus the shared `_dashboard_build.py` build/encrypt engine (`run_dashboards()`/`run_encrypted()`). See `REFERENCE_GLOBAL.md`'s Module reference table. |
| `app/popups/export_data.py`, `app/popups/_export_build.py` | Export Data popup (per-adapter grid: Health/Context/Metadata toggles) + worker-thread build backend, analogous to `dashboard_create.py`/`_dashboard_build.py`. "Save & Add to Daily Sync" persists `settings["export_auto_run"]`. (v1.7.4) |
| `app/popups/health_summary.py` | Health Summary PDF popup (v1.7.9.11): selection, check for running jobs and the data folder, worker thread. Calls `dashboards/health_summary_report.py` and `layouts/report_pdf.py` directly, not through `dash_runner`. |
| `app/popups/export_scan.py`, `app/popups/_export_scan_model.py`, `app/popups/_export_scan_units.py` | Export Scan window (v1.7.7, removable): `export_scan.py` the window (non-modal, thread, Help button, the field dialog of the rows view), `_export_scan_model.py` the pure part (tree, tables, Plotly pages, values, the rows of several fields), `_export_scan_units.py` the units with their origin. See `MAINTENANCE_GARMIN.md`, "Export Scan" |
| `app/outputs/export_auto.py` | Runs the saved `export_auto_run` selection from the GUI's "Daily Sync" button chain — threaded counterpart to `daily_update.py::_run_export()`. (v1.7.4) |
| `app/outputs/output_helpers.py`, `bulk_import.py`, `force_refetch.py`, `context_check.py`, `dashboards.py`, `context_sync.py`, `sync.py` | The remaining seven `panel_outputs.py` feature blocks (v1.7.3.1), extending the `app/popups/` precedent to the rest of the file. See `REFERENCE_GLOBAL.md`'s Module reference table for the full delegate/signature rules. |
| `app/panel_chat.py` | Chat panel (v1.6.6, renamed from "Ollama-Chat" v1.7.2) — Ollama, Magnitude or Cloud (Anthropic/OpenAI) backend, plain chat or MCP tool-calling source, streaming, chat session history. See `REFERENCE_GLOBAL.md`'s Module reference table for the full v1.7.2 architecture. |
| `clients/ollama_client.py` | Leaf-Node HTTP client for the local Ollama API (`localhost:11434`) — `chat()`/`chat_stream()` (plain) + `chat_with_tools()` (no streaming counterpart — Ollama's own streaming+tool-calling support is unreliable upstream, v1.7.2). Used by `app/panel_chat.py`. (v1.6.6) |
| `clients/magnitude_client.py` | Leaf-Node client for local inference with Magnitude, same surface as `ollama_client.py`; installed models only. Used by `app/panel_chat.py`. (v1.7.9.13) |
| `clients/mcp_client.py` | Leaf-Node HTTP client for the MCP server's tool-calling endpoint — `is_reachable`/`list_tools`/`call_tool`. Used by `app/panel_chat.py`'s tool-calling turn loops. (v1.7.2) |
| `clients/mcp_process.py` | Leaf-Node Start/Stop process control for `clients/mcp_server.py`, shared between `app/panel_chat.py` and `app/panel_mcp.py`. (v1.7.2) |
| `clients/mcp_tool_chat.py` | Local-model (Ollama/Magnitude) + MCP agentic turn loop (`converse()`) — call, inspect `tool_calls`, execute via `mcp_client`, feed back, repeat. (v1.7.2) |
| `clients/openai_tool_schema.py` | Leaf-Node OpenAI-style tool-schema translator, shared by Ollama and OpenAI. (v1.7.2) |
| `clients/cloud_llm_client.py` | Cloud LLM dispatcher — normalizes `chat`/`chat_with_tools`/`chat_stream`/`chat_stream_with_tools` across providers for `app/panel_chat.py`. (v1.7.2) |
| `clients/cloud_llm_anthropic.py` / `clients/cloud_llm_openai.py` | Cloud LLM providers behind `cloud_llm_client.py`, wrapping the official Anthropic/OpenAI SDKs. (v1.7.2) |
| `clients/cloud_tool_chat.py` | Cloud + MCP agentic turn loop — `converse()`/`converse_stream()` (streaming, Cloud-only), sitting on `cloud_llm_client.py` instead of Ollama's. (v1.7.2) |
| `clients/chat_session_store.py` | Leaf-Node chat session persistence under `<base_dir>/chats/` — one file per conversation, auto-saved after every turn, hash-gated resume eligibility. (v1.7.2) |
| `clients/cloud_credential_store.py` | Leaf-Node Cloud LLM API key storage via Windows Credential Manager, one entry per provider — same `keyring` mechanism as `garmin_security.py`'s token encryption key. (v1.7.2) |
| `app/dialog_chat_history.py` | `ChatHistoryDialog` — lists saved chat sessions with Load/Delete, opened from `app/panel_chat.py`'s "Chat History" button. (v1.7.2) |
| `app/dialog_docs.py` | `DocViewerDialog` — non-modal documentation viewer (read-only `QTextBrowser`, Markdown rendered or plain text in monospace), opened from `app/panel_home.py`'s Documentation button; PyQt6 only, reads no file, follows only `http`/`https` and `#anchor` links. (v1.7.6.4) |
| `app/panel_mcp.py` | MCP Server panel — backend, port, headless-mode and extra-allowed-hosts selection (the latter for Docker-hosted MCP clients, v1.7.0.2), Save Settings, Start MCP Server (with duplicate-instance protection). Cloud Provider field is a dropdown (v1.7.2), API key stored in Windows Credential Manager rather than the config file (v1.7.2). (v1.7) |
| `maps/mcp_map.py` | Read-only MCP protocol translator on top of `gateway_map` — three domain query functions plus archive-metadata introspection. (v1.7) |
| `clients/mcp_server.py` | Standalone MCP server process (streamable-http transport, `127.0.0.1` only — v1.7.0.1) — can run independently of the main app. Optional transport-security allowlist extension for non-localhost MCP clients, e.g. Docker's `host.docker.internal` (v1.7.0.2). The MCP tools (list and count: `REFERENCE_MCP.md`), including a manual `refresh_cache()` trigger for the SQLite proxy below. Some tools remain thin `maps/mcp_map.py` wrappers defined directly here; `query_health`/`query_context` moved out to their own files (v1.7.2.1, next two rows) and are registered back programmatically (`mcp.tool()(query_health)`) to avoid a circular import with `mcp`. **(v1.7.5.4)** `query_raw` is no longer a pure thin wrapper: it validates `domain` and `field` before delegating (see `REFERENCE_MCP.md`). **(v1.7.5.5)** It also adds `_meta["hint"]` for the three raw fields that have a processed counterpart (`RAW_FIELD_COUNTERPARTS`). With the start parameter `--stdio` the same process serves a client over stdin/stdout instead (no window, no port). |
| `clients/mcp_field_registry.py`, `clients/mcp_query_common.py` | Pure-data/shared-helper layer behind the MCP query tools (v1.7.2.1, split out of `mcp_server.py`): `mcp_field_registry.py` holds `FIELD_UNITS`/alias/ambiguity dicts/`_CONTEXT_CATEGORY_BUNDLES` (no logic); `mcp_query_common.py` holds `_route_query()`/`_get_field_unit()`/`_enrich_with_units()`, and (v1.7.5.4) `_match_field()`, the shared near-match step (no `mcp`/`mcp_sql`/`mcp_map` dependency, so every query file can import it without a circular import). **(v1.7.5.5)** `mcp_field_registry.py` also holds `RAW_FIELD_COUNTERPARTS` (raw field → processed fields; the raw names are never copied there, they come live from `list_raw_fields("health")`); `mcp_query_common.py` also holds `_format_counterparts()`, the shared wording for the resolver error and the `query_raw()` hint. |
| `clients/mcp_health.py`, `clients/mcp_context.py` | `query_health()`/`query_context()` and their routing/alias/fuzzy-match/bundle-resolution logic (v1.7.2.1, split out of `mcp_server.py`) — each calls `maps/mcp_map.py` directly on its own live branch. See `REFERENCE_MCP.md`'s `(v1.7.2.1)` entry for the full split rationale. **(v1.7.5.5)** `resolve_health_field()` answers an exact raw-passthrough field name with a pointer to `query_raw` before the near-match step; the same function serves `baselines`/`anomalies`/`correlate`. |
| `clients/mcp_stats.py` | `baselines()`/`anomalies()`/`gaps()` (v1.7.5 Block A) — rolling baseline/anomaly statistics and gap detection, reading `clients/mcp_sql.py`'s cache only (never the live archive directly). `correlate()` (v1.7.5 Block B) — lag correlation between any two fields, computed fresh per call through `query_health()`/`query_context()`'s own live/SQLite routing, no cache of its own. See `REFERENCE_MCP.md`'s `clients/mcp_stats.py` entry. |
| `clients/mcp_server_gui.py` | Tkinter configuration/log window for the standalone server — backend and archive-path setup, live log, Start/Restart, same extra-allowed-hosts field as the app's own MCP Server tab (v1.7.0.2). (v1.7) |
| `clients/mcp_sql.py` | SQLite aggregation-cache access layer for the MCP server (v1.7.1) — a local, always-reconstructible cache that speeds up date-range queries over the archive. Pure consumer, never a source: `garmin_backup.py`/`garmin_mirror.py` never touch it, and a lost cache file just triggers a rebuild on the next sync. |
| `clients/mcp_update.py` | Delta-sync logic for the SQLite cache above (v1.7.1) — runs automatically at server startup and on demand via the `refresh_cache()` MCP tool, so an LLM can ask for fresher data without restarting the server. **(v1.7.2.3)** Also consumes the context-archive pending-resync marker (`context_silo_repair.py`) on every sync, invalidating (`mcp_sql.invalidate_context_day()`) and acking each repaired day/source — see `REFERENCE_MCP.md`/`REFERENCE_CONTEXT.md`. A lock file keeps syncs of different processes apart (`SyncBusy`, `SYNC_WAIT_SECONDS`); the daily run calls it too when the cache exists. |
| `app/dialogs.py` | Shared GUI dialog classes (e.g. `PasswordConfirmDialog`) used by `panel_archive.py`/`panel_outputs.py`. No project-module imports beyond PyQt6, no business logic. |
| `app/_client_loader.py` (v1.7.3.2) | `_load_client_module(name)` — shared lazy-import helper (adds `clients/` to `sys.path`, imports the named module) backing 11 named `_load_X()` wrapper functions in `panel_mcp.py` (3) and `panel_chat.py` (8), previously 11 identical copies of the same body. |
| `app/dialog_force_refetch.py` | Force-Refetch calendar dialog — lets the user pick one or more days for a deliberate Force-Refetch. Two-widget split: a reusable `DateToggleCalendar` (quality background + selection highlight, deliberately non-red to stay distinguishable from the "failed" quality color) carries no Force-Refetch-specific logic itself. Since v1.7.8.1 both calendars of this file and the diary calendar derive from `EnglishCalendar` (fixed English locale, week from Monday): a new calendar widget derives from it too, no calendar sets its own locale. (v1.7.1.7) |
| `app/garmin_dashboard_presets.py` | Sole owner of the Custom Dashboard preset file — stores named field selections for the Custom Dashboard Builder. Same persistence pattern as `garmin_app_settings.py`, separate file, separate ownership. No GUI, no pipeline imports — importable headless. (v1.6.4) |
| `garmin_app.py` + `build.py` | Desktop GUI entry point + standard EXE build (Python required on target) |
| `garmin_app_standalone.py` + `build_standalone.py` | Desktop GUI entry point + standalone EXE build (no Python required) |
| `compiler/build_manifest.py` | Single source of truth for `SHARED_SCRIPTS` — the module list shared between `build.py` and `build_standalone.py`. Pure data, no logic, no side effects. |
| `compiler/build_b.py`, `compiler/exe_modules.py` | v1.7.9.8. The variant B part of a build (copy to `%TEMP%`, select B there, B suites, both targets, the check of all 8 release files) and the module list of a built EXE (A must contain `garminconnect`, B must not). Build-time tools, not in `SHARED_SCRIPTS`. |
| `compiler/build_all.py` | Runs Target 2 then Target 3 for variant A, then the same for variant B from a copy (v1.7.9.8; the working folder must be on A); aborts at the first failure. Includes the Plotly pre-build check (pinned SHA256) before any test or build step. |
| `compiler/build_gui.py` (`bat/run_build_gui.bat`) | "🦄 Garmin Local Archiv Builder" (garmin_collector-3_experiment, Baustein 31) — Tkinter GUI wrapping the manual "copy working dir into a separate build folder, then run build_all.py" workflow into one window. Pick a build target directory, confirm the (explicitly shown) destructive copy, watch a live, elapsed-time-stamped (`[H:MM:SS]` since Start, a stopwatch — not wall-clock) log of `build_all.py`, Cancel/Stop via `taskkill /PID <pid> /T /F` (same tree-kill technique as `clients/mcp_process.py::_kill_pid_tree()`, needed because `build_all.py` spawns further children — PyInstaller itself — that a plain terminate() would not reach). Running `build_all.py` as this GUI's own child means PyInstaller (a grandchild) inherits the same redirected stdout — its console output reaches the GUI's log without any change to `build.py`'s/`build_standalone.py`'s own `build_exe()`, which still writes straight to the real console via `subprocess.run()` (a pre-existing gap in `build_all.py`'s own file-based `_Tee` logging, unresolved there — see `PROTOKOLL_experiment.md`). Only copies the source tree — the shared build venv (`compiler/build_manifest.py::BUILD_VENV_DIR`) is untouched, found and reused from the new location exactly as before. |
| `compiler/select_variant.py` | `python compiler/select_variant.py` with `A`, `B` or `--check` (v1.7.9.7): writes the one line `BUILD_VARIANT = "..."` in `garmin/build_variant.py` (replaced as a whole) and names the requirements file of the variant; a build-time tool, not in `SHARED_SCRIPTS`; `build_b.py` calls it in the build copy (v1.7.9.8) |
| `daily_update.py` / `daily_update.exe` | Headless daily sync — runs without the GUI, designed for Windows Task Scheduler automation. Exit codes 0–5 distinguish success, migration-required, missing settings, API error, dashboard error, and update-available. T2 + T3, opt-in (`daily_update_auto_update` setting): if a newer version is available, applies it unattended instead of just notifying — same mechanism as the GUI's own "Update" button, minus restarting the GUI afterward. (v1.7.2.4, extended from T3-only to also T2 in a follow-up round, v1.7.2.4-Nacherweiterung — this script never runs frozen under T2, so its own build-target check needed `frozen_paths.is_t2_standard(__file__)` rather than the `sys.frozen`-based check T3 uses). Opt-in `daily_update_auto_migrate` (v1.7.6.4): outdated summaries no longer stop the run (step 4); after the gap check it makes a checked safety copy (`garmin_migration_snapshot.create_snapshot()`, step 7b, no copy = exit 1 and nothing written), sets `GARMIN_SCHEMA_MIGRATE=1` for the collector's step 3c, removes it after the sync and warns with the number of summaries that are still outdated (step 8b; exit code unchanged). Since v1.7.9.9 the days, pauses and the account of the settings reach the run (`_reload_config()`), at least the whole gap is fetched, and a value that cannot be used fetches nothing and gives exit code 3. |
| `version.py` | Single source of truth for `APP_VERSION` — no dependencies, safe for all build targets. `is_newer(latest, current)` (v1.7.2.4) — real int-tuple version-order comparison, not a string-inequality check |

**Shared infrastructure** — `src/` root, Leaf-Nodes with no project-module dependency

| Script | What it does |
|---|---|
| `theme.py` | Central design color source of truth — one or more complete `THEME_n` color schemes, selected in Settings → Design. Rest of the app resolves colors via `BG`, `ACCENT`, `TEXT` etc., auto-resolved from the active theme. |
| `crash_handler.py` | Global uncaught-exception capture — `sys.excepthook` (main thread), `threading.excepthook` (worker threads), optional `qInstallMessageHandler` (Qt-native fatal/critical). Writes to a fixed local path independent of `base_dir`, since a crash may itself be caused by `base_dir` being unreachable. Safe to use from both GUI and headless (`daily_update.py`) entry points. |
| `frozen_paths.py` | Central frozen-path resolution (`sys.frozen` / `sys._MEIPASS` / `sys.executable`) — replaces logic previously duplicated across `panel_outputs.py` (6×), `panel_home.py`, and other call sites. No I/O beyond `Path.exists()` checks. `is_t3_standalone()` (v1.7.2.4) — the T3 build-target gate for the self-updater. `is_t2_standard(reference_file=None)` (v1.7.2.4-Nacherweiterung) — its T2 pendant; takes an explicit reference file for the non-frozen case, since `scheduler/daily_update.py` never runs frozen under T2. |
| `log_utils.py` | `with_timestamp()` — wraps a log callback so every message gets a timestamp prefix matching `logging.Formatter`'s `"%Y-%m-%d %H:%M:%S"`, unifying console output between the Garmin page and the Context/Dashboard pipeline. |
| `date_utils.py` (v1.7.3.2) | `date_range(date_from, date_to) -> list[str]` — ISO date strings, inclusive. Replaces three identical local copies in `maps/_context_io.py`, `maps/garmin_health_map.py`, `context/context_api.py`; placed here rather than `garmin/garmin_utils.py` so `maps/`/`context/` don't gain a new `garmin/` dependency for a function with no Garmin-specific content. |
| `qwebengine_hardening.py` | Shared `QWebEngineSettings` hardening for embedded `QWebEngineView` instances, which only ever display content generated by this project. Disables unneeded WebEngine capabilities; JavaScript stays enabled for Plotly. Idempotent. |
| `garmin_app_screenshot.py` | Screenshot/demo mode — inherits the full UI from `GarminApp` unmodified, overrides only settings/password loading (dummy data), all button commands (no-ops), and `closeEvent` (no save). No credentials, no file I/O, no subprocesses — safe to run on any machine. |
| `process_status.py` (v1.7.2.4) | `is_mcp_running()` (TCP probe, extracted from `panel_mcp.py` so `daily_update.py` can reuse it without a PyQt6 import) plus `write_lock()`/`clear_lock()`/`is_running()`/`get_pid()` — a fixed-path PID-lock-file mechanism under `Path.home()` for processes with no port to probe (GUI, `daily_update.exe`). One documented exception to "no project-module dependency": lazily imports `garmin_config` inside `is_mcp_running()` for `MCP_HTTP_PORT` (see `REFERENCE_GARMIN.md § Documented Exceptions`). |
| `updater.py` (v1.7.2.4, v1.7.2.4.1) | Self-updater core (T3 first, T2 added v1.7.2.4-Nacherweiterung): `resolve_release_asset()` (GitHub release asset lookup by exact name), `prepare_update()` (download + SHA256-verify + extract to a sibling `_update_pending/` folder; refuses to apply an update whose release publishes no checksum). `T2_ZIP_ASSET_NAME`/`T3_ZIP_ASSET_NAME` constants are the only target-specific part. `write_success_flag(exe_dir)` (v1.7.2.4.1) — best-effort startup-handshake marker for `updater_helper.ps1`, called by both GUI entry points right after `window.show()`. Stdlib only, no exceptions to the Leaf-Node rule. |

**Export & maintenance tools** — `export/`, one-time or offline utilities outside the live pipeline

| Script | What it does |
|---|---|
| `backfill_source_backup.py` | One-time script — copies all existing `source/` files to `backup/source/`. Run once after introducing `garmin_backup_source.py`. |
| `backfill_source_intraday.py` | One-time backfill — adds `intraday_present` to existing `source_api_log.json` entries via `garmin_source_quality.assess_source()`. Idempotent, patch-only (never creates new entries). |
| `regenerate_raw.py` | Regenerates `raw/` and `summary/` from the `source/` archive, no API calls. Downgrade-protected — never lowers an existing quality label. Supports `--dry-run` and `--date`. |
| `regenerate_summaries.py` | Regenerates all `summary/` JSON files from existing `raw/` files, no API calls. Run after `garmin_normalizer.py` changes. |

---

**Diary** — `diary/` and the Diary tab (v1.7.8, removable; maintenance in `MAINTENANCE_DIARY.md`, reference in `REFERENCE_DIARY.md`)

| Script | What it does |
|---|---|
| `diary/diary_catalog.py` | Data only — the Set 1 fields (Garmin-compatible, entered by hand) and the start templates for own fields |
| `diary/diary_model.py` | Pure checks — dates, keys, definitions, entries, whole files, the history of a day |
| `diary/diary_reader.py` | Read only — field list, days, search in the notes |
| `diary/diary_writer.py` | Sole write authority over `diary_data/` — fields, days, history, restore from a copy |
| `diary/diary_backup.py` | Sole writer of `garmin_data/backup/diary/` — thin shell over `garmin_backup_common` |
| `app/panel_diary.py`, `app/diary_entry_editor.py`, `app/dialog_diary_field.py`, `app/dialog_diary_manage.py`, `app/dialog_diary_history.py` | The tab "Diary" and its dialogs |

## Three build targets

| Target | GUI entry point | Daily Sync entry point | Build script | Python on target |
|---|---|---|---|---|
| 1 — Dev | `garmin_app.py` | `python scheduler/daily_update.py` | — | Required |
| 2 — Standard EXE | `garmin_app.py` | `scheduler/daily_update.bat` | `compiler/build.py` | Required |
| 3.1 — Standalone GUI | `garmin_app_standalone.py` | — | `compiler/build_standalone.py` | Not required |
| 3.2 — Standalone headless | — | `daily_update.exe` | `compiler/build_standalone.py` | Not required |

`build_all.py` runs both targets sequentially, preceded by the full test suite.

**Crash visibility (v1.6.0.4.3):** `crash_handler.py` is installed at the top
of `__main__` in both GUI entry points (`garmin_app.py`, `garmin_app_standalone.py`),
before `QApplication`. It is registered in `SHARED_SCRIPTS` /
`SCRIPT_SIGNATURES_BASE` in `build_manifest.py` — both Target 2 and Target 3
bundle it automatically. `daily_update.py` (headless, all targets) does not
install it yet — `crash_handler.install()` is entry-point-agnostic and can be
adopted there in a future step; not bundled with this delivery (separate scope).

**Headless scope (v1.6.5.3):** `daily_update.py` performs the daily sync only —
it has no equivalent to the GUI Timer's maintenance modes (`repair`, `quality`,
`fill`, `source_backfill`, `steps_backfill`, `bulk_recheck`,
`bulk_field_backfill` (v1.7.3), `check_integrity`).
This is a deliberate scope boundary, not an oversight: these modes are
interventions on the archive that benefit from someone watching and able to
abort — the same reasoning behind excluding `_run_live_fetch()` from headless
(`panel_outputs.py`, v1.6.5). Maintenance stays GUI-only; automate the daily
sync, run maintenance manually when needed.

**QWebEngine hardening (v1.6.0.4.4, A5):** `qwebengine_hardening.py` is called
once after each `QWebEngineView()` instantiation — `panel_home.py` (dashboard
viewer) and `garmin_app_base.py` (XLSX preview). It disables
`LocalContentCanAccessFileUrls`, `LocalContentCanAccessRemoteUrls`,
`JavascriptCanOpenWindows`, `PluginsEnabled`, `JavascriptCanAccessClipboard`.
`JavascriptEnabled` stays enabled — Plotly requires it. Registered in
`SHARED_SCRIPTS` / `SCRIPT_SIGNATURES_BASE` in `build_manifest.py` — both
Target 2 and Target 3 bundle it automatically. A second, previously
undocumented `QWebEngineView` instance (`garmin_app_base.py`, XLSX preview)
was discovered during the A5 dependency scan — both call sites are now
covered.

**Standalone log delivery order (v1.6.8.2):** `garmin_app_standalone.py`'s
`_run()` has two delivery paths into the same log widget — regular log
text goes through `_log_queue` + `_poll_log_queue()` (100ms polling),
while `on_done`/`on_success` callbacks used to go through the inherited
`_dispatch()` (Qt queued signal, near-immediate). Since v1.6.8.2, both
`on_done` and `on_success` are enqueued via `q.put(...)` instead —
`_poll_log_queue()` distinguishes log-line strings from zero-arg
callables and invokes the latter directly. This guarantees delivery order
matches log order. Rule for any future `_run()` caller in
`garmin_app_standalone.py`: an `on_done`/`on_success` callback that itself
produces log text must not be dispatched via `self._dispatch()` directly
— it will race ahead of queued log lines. Target 2 (`garmin_app.py`) has
no `_log_queue`/polling architecture and is not affected by this pattern.

**Standalone run overrides (v1.7.9.7):** `_run()` writes `env_overrides` into `os.environ` of its own process. After the run it puts every such variable back to its earlier value (or removes it), also after an error or `SystemExit`, before `_running` becomes False. Without this a Yes to a one-time question, a capability scan or a timer switch stayed set for the following runs until the app was restarted. Target 2 (`garmin_app.py`) gives the values to its subprocess only. Tested in `test_app_logic.py`, section 13. Since v1.7.9.9 this covers every variable of the run and `garmin_config` is reloaded before and after it (`garmin_app_controller.apply_env()` / `restore_env()`, sections 29 to 31).

---

## Building a release

Both `build.py` and `build_standalone.py` build against a shared,
isolated venv (`compiler/build_manifest.py::BUILD_VENV_DIR`, fixed
path outside any project copy) instead of `sys.executable` — created on
first use, reused afterwards, kept in sync with `requirements.txt` on
every run (variant B: a second venv, suffix `_b`, from
`requirements-personal.txt`; the build aborts if `garminconnect` is in it). Prevents packages installed globally for an unrelated
project on the same machine from being swept into a PyInstaller build
(garmin_collector-3_experiment, Baustein 27 — an unrelated ML/OCR
project's `torch`/`pandas`/`scipy` had inflated the T3 ZIP past 8 GB
and the T2 EXE to ~3 GB via `openai`'s optional `pandas` extras path;
see `PROTOKOLL_experiment.md`, Bausteine 26/27).

**Target 2:**
```bash
python compiler/build.py
```
Produces `Garmin_Local_Archive.exe` and `Garmin_Local_Archive.zip`.

**Target 3 (T3.1 GUI + T3.2 Headless):**
```bash
python compiler/build_standalone.py
```
Produces `Garmin_Local_Archive_Standalone.exe`, `daily_update.exe`, and `Garmin_Local_Archive_Standalone.zip` (both EXEs combined).

**Both targets (with pre-build tests):**
```bash
python compiler/build_all.py
```
Builds variant A and variant B in one run (v1.7.9.8) and leaves 8 release
files in `src/`; `build.py` and `build_standalone.py` alone build the variant
the tree is set to.

**GUI wrapper (`bat/run_build_gui.bat` / `python compiler/build_gui.py`):**
copies the working directory into a separate, chosen build folder
(build artefacts never land inside the working directory), then runs
the same `build_all.py` run with a live,
elapsed-time-stamped log — see `compiler/build_gui.py`'s own module
docstring and the table entry above for the full reasoning.

The GitHub release carries 8 files: `Garmin_Local_Archive[_Standalone][_personal_API].zip`, each with its
`.sha256`. The workflow `build-release.yml` has two jobs (v1.7.9.9.1): `build` makes them with read access only and
hands them over as the artifact `release-files` (kept 3 days); `publish` is the only job that may write. It checks the
8 files again and uploads them (draft first, published after the last upload); the tag is set on the commit that was
built. Start the workflow from `main` and do not change workflow files on `main` while it runs: according to its API
description GitHub then refuses the release. If only `publish` failed, "Re-run failed jobs" repeats it without a new
build. A manual upload needs all 8: the program's update refuses a release without the checksum file.

**Pinned actions (v1.7.9.9.1):** every `uses:` names a commit and, as a comment, the version it belongs to. Updates do not
arrive by themselves: look up the commit of the new version in the repository of the action and change it in all
workflows (`test_static.py`, 7t, fails on a tag or on two different commits of one action).

**T2 ZIP layout (`Garmin_Local_Archive.zip`):**
Garmin_Local_Archive.exe
Starte_Daily_Sync.bat       ← user entry point for daily sync
scheduler/
daily_update.py
daily_update.bat
scripts/
garmin_app.py
garmin/ maps/ context/ dashboards/ layouts/
info/
README.md
daily_update_task.xml
`scheduler/` stays at ZIP root — `daily_update.py` uses `.parent.parent` to locate `scripts/`.
`Starte_Daily_Sync.bat` `cd`s into `scheduler/` before calling `daily_update.py`.
When adding new scheduler files: add to `validate_scripts()` in `build.py` **and** to Section 2 + Section 6 in `test_build_output.py`.

---

## Pre-build validation

Both build scripts run `validate_scripts()` before PyInstaller starts:

1. Every required script is present in its folder
2. Key scripts contain expected function/class signatures

| Script | Required signatures |
|---|---|
| `garmin_app.py` | `class GarminApp` |
| `garmin_app_standalone.py` | `class GarminApp` |
| `garmin_api.py` | `def login`, `def fetch_raw` |
| `garmin_collector.py` | `def main`, `def _fetch_and_assess`, `def run_import`, `def _run_bulk_import`, `def _mark_bulk_days`, `def _apply_bulk_marks`, `def _run_bulk_mark_catch_up`, `def _run_bulk_backup`, `def _finish_aggregates`, `def _apply_aggregates`, `def _run_track_migration`, `def _run_bulk_rebuild` (plus the older entries listed in `build_manifest.SCRIPT_SIGNATURES_BASE`) |
| `garmin_import.py` | `def load_bulk`, `def parse_day`, `def load_bulk_with_entries`, `def detect_kind`, `def days_from_originals`, `def build_inventory` |
| `garmin_bulk_fit_reader.py` | `def parse_fit`, `class FitFile`, `class FitFormatError` |
| `garmin_bulk_export_scanner.py` | `def iter_fit_files`, `class ScanStats` |
| `garmin_export_scan.py` | `def scan`, `def scan_field`, `def read_values`, `def read_rows`, `def values_supported`, `def read_windows`, `def format_report`, `def write_report`, `def classify` |
| `garmin_export_scan_fit.py` | `def scan_fit` |
| `garmin_export_scan_day.py` | `def prepare`, `def read_day`, `def candidates` |
| `garmin_bulk_normalizer.py` | `def plan_days`, `class BoundaryPlan`, `class DayPlan`, `def complete_timestamp`, `def file_samples`, `class SampleCollector`, `def has_window` |
| `garmin_bulk_writer.py` | `def write_day`, `def day_status`, `def list_days`, `def store_original`, `def original_present`, `def write_aggregates`, `def aggregates_status`, `def read_aggregates`, `def load_aggregates`, `def list_aggregate_days`, `def store_original_json`, `def original_json_present`, `def import_day_file`, `def describe_container_path`, `def list_originals` |
| `garmin_bulk_import.py` | `def run_intraday_import`, `def format_summary` |
| `garmin_bulk_json_import.py` | `def run_aggregates_import`, `def format_summary`, `def entry_hashes`, `def day_window`, `def store_day`, `def empty_summary`, `def inventory_lines`, `def compare_day`, `def comparison_lines` |
| `garmin_bulk_rebuild.py` | `def run_aggregates_rebuild`, `def format_summary` |
| `garmin_backup_common.py` | `class BackupKind`, `def backup_file`, `def consolidate_months`, `def backfill`, `def find_outdated`, `def refresh`, `def read_copy` |
| `garmin_backup_bulk.py` | `def backup_all`, `def backup_originals`, `def read_day_copy`, `def read_original_copy` |
| `garmin_personal_key.py` | `def store_key`, `def load_key`, `def get_key_status`, `def key_info` |
| `garmin_personal_api.py` | `def connect`, `def fetch_day`, `def fetch_range` |
| `garmin_personal_adapter.py` | `def build_raw`, `def device_ids` |
| `garmin_personal_day.py` | `def fetch_answers`, `def process_day` |
| `garmin_personal_run.py` | `def select_days` |
| `garmin_personal_finish.py` | `def day_files`, `def log_is_usable`, `def apply_personal` |
| `garmin_personal_orchestrator.py` | `def run_personal` |
| `garmin_personal_writer.py` | `def write_day`, `def load_day`, `def load_source`, `def list_days`, `def list_source_days`, `def load_empty_answers`, `def record_empty_answer`, `def reset_empty_answer`, `def import_day_file`, `def import_empty_answers`, `def describe_container_path`, `def force_write_day`, `def restore_personal_day_file`, `def day_file_path` |
| `garmin_personal_force.py` | `def preview`, `def commit`, `def finish_days` |
| `garmin_personal_force_run.py` | `def run_preview`, `def run_commit` |
| `garmin_personal_lock.py` | `def try_lock`, `class PersonalLock` |
| `garmin_personal_entry.py` | `def main` |
| `garmin_session_log.py` | `def start`, `class SessionLog` |
| `build_variant.py` | `def is_personal_variant`, `def a_only_notice` |
| `garmin_density.py` | `def value_count`, `def real_value_count`, `def richer`, `def merge_sides` |
| `garmin_backup_personal.py` | `def backup_all`, `def backup_counter`, `def day_kinds`, `def read_day_copy`, `def read_counter_copy` |
| `garmin_track_migration.py` | `def import_sections`, `def classify_day`, `def scan_archive`, `def pending`, `def plan_migration`, `def format_plan`, `def run_migration`, `def format_result` |
| `garmin_migration_snapshot.py` | `def create_snapshot`, `def verify_snapshot`, `def list_snapshots`, `def restore_snapshot` |
| `garmin_container.py` | `def lock`, `def unlock_meta`, `def fulfill_order`, `def is_container`, `def list_files`, `def report_progress` |
| `garmin_force_refetch.py` | `def snapshot_source`, `def restore_snapshot`, `def snapshot_personal`, `def restore_personal`, `def snapshot_summary`, `def restore_summary` |
| `garmin_writer.py` | `def write_day`, `def read_raw`, `def read_summary`, `def rebuild_summary`, `def resolve_preview`, `def restore_day_files`, `def day_winners` |
| `garmin_quality.py` | `def _upsert_quality`, `record_bulk_intraday`, `unmarked_bulk_days`, `catch_up_bulk_intraday`, `record_bulk_aggregates`, `catch_up_bulk_aggregates` |
| `garmin_config.py` | `GARMIN_EMAIL` |
| `garmin_security.py` | `def read_token_json`, `def save_token_json`, `def save_token` |
| `garmin_normalizer.py` | `def normalize`, `def summarize` |
| `garmin_validator.py` | `def validate`, `def reload_schema`, `def current_version` |
| `garmin_writer.py` | `def write_day`, `def read_raw` |
| `garmin_sync.py` | `def get_local_dates`, `def resolve_date_range` |
| `app/garmin_app_settings.py` | `def load_settings`, `def save_settings`, `def load_password`, `def save_password` |
| `app/garmin_app_controller.py` | `def build_env_dict`, `def check_connection`, `def timer_run_repair`, `def timer_run_fill` |

Signature list is defined in `build_manifest.py` as `SCRIPT_SIGNATURES_BASE`.

---

## Adding a new module

Add the filename with subfolder prefix to `SHARED_SCRIPTS` in `build_manifest.py`:
```python
"garmin/garmin_newmodule.py"
"context/new_plugin.py"
"maps/new_map.py"
```
Both builds pick it up automatically. No changes to `build.py` or `build_standalone.py`.

---

## Adding a hidden import

Dynamically loaded modules (via `importlib`) are not detected by PyInstaller automatically. If either build fails with `ImportError` at runtime, add the missing module as a hidden import.

**Target 2 (`build.py`):** add `"--hidden-import", "module_name"` to the `cmd` list in `build_exe()`.

**Target 3 (`build_standalone.py`):** add the missing module to the `hidden` list in `build_exe()`.

Known hidden imports:
- `openpyxl` — required by `dash_plotter_excel.py` (dynamically loaded by `dash_runner.py`)
- `openpyxl.cell._writer` — required by openpyxl internally
- `garminconnect` — T2 only; not auto-detected by PyInstaller (v1.5.4.3)
- `curl_cffi` — transitive dependency of garminconnect 0.3.0+; T2 only (v1.5.4.3)
- `curl_cffi.requests` — transitive dependency of garminconnect 0.3.0+; T2 only (v1.5.4.3)
- `ua_generator` — transitive dependency of garminconnect 0.3.0+; T2 only (v1.5.4.3)
- `keyring` — WCM backend not auto-detected by PyInstaller; T2 only (v1.5.4.4)
- `keyring.backends` — required for backend discovery; T2 only (v1.5.4.4)
- `keyring.backends.Windows` — Windows Credential Manager backend; T2 only (v1.5.4.4)
- `PyQt6.QtNetwork` — required by `QLocalServer`/`QLocalSocket` (single-instance guard); T2 + T3 (v1.6.0.7)

Note: T3 already had keyring hidden imports since initial standalone build.
T2 was missing them — password field appeared empty on every start. T2 was missing them — garminconnect showed as "not installed" at runtime despite being installed on the system.

**How to diagnose a missing hidden import:**
In `_load_plotters()` the `except: pass` silently swallows load errors. To surface them temporarily:
```python
except Exception as _e:
    plotters[fmt] = None
    plotters[f"{fmt}_err"] = str(_e)
```
Then log `plotters` via `self._log()` in `garmin_app.py` after `dash_runner._load_plotters()`. The `_err` key shows the exact missing module.

---

## Diagnosing frozen build issues (T2 / T3)

### T2 vs T3 — structural difference

| | T2 (Python required) | T3 (Standalone) |
|---|---|---|
| Scripts location | `scripts/` next to EXE | `sys._MEIPASS/scripts/` (temp, embedded) |
| `sys.frozen` | `True` | `True` |
| `sys._MEIPASS` | exists (temp, EXE only) | exists (temp, all scripts) |
| Distinguish via | `(_MEIPASS / "scripts" / "dashboards" / "dash_runner.py").exists()` → False | same check → True |

Centralized since v1.6.5.4 in `frozen_paths.scripts_root()` — the six
previously independent copies in `panel_outputs.py` and the three `info/`
lookups in `panel_outputs.py`/`panel_home.py` (`frozen_paths.doc_path()`)
now share this one implementation. `garmin_app.py`/`garmin_app_standalone.py`'s
own `script_dir()`/`script_path()` are a separate, unrelated concept (point
at `garmin/` in dev mode, not the project root) and were not folded in —
see `frozen_paths.py` section below for the boundary.

### Logging in frozen builds

`logging.warning()` is never visible in the GUI log. For frozen-build diagnostics always use:

- `raise RuntimeError("DIAG: ...")` — surfaces in the `except` block that calls `self._log()`
- `self._log(f"[DIAG] ...")` — direct, requires access to `self`

Never use `logging.warning()` for build-path diagnostics — it disappears silently.

### Secret redaction in logs

`garmin_redact.py` (Leaf-Node) replaces the live `GARMIN_EMAIL`/`GARMIN_PASSWORD`
value with `[GARMIN_EMAIL]`/`[GARMIN_PASSWORD]` placeholders — exact-value
match only, no pattern matching on unknown exception text. Applied at two
points: `garmin_collector.py._start_session_log()` registers `RedactFilter()`
on the session `FileHandler` (covers every `log.*()` call from any module,
including session log files later copied to `log/fail/`); `garmin_app_base.py._log()`
calls `redact()` directly before writing to the GUI log widget (this path
does not go through the `logging` module). `app/outputs/output_helpers.py::copy_last_error_log()`
(moved out of `panel_outputs.py` in v1.7.3.1) needs no separate redaction —
the fail-log file it reads is already redacted at write time.

### `__file__` in frozen builds

`Path(__file__).parent` inside a dynamically loaded module (via `importlib.spec_from_file_location`) reflects the path passed to `spec_from_file_location` — not `_MEIPASS`. Verify with `raise RuntimeError(f"DIAG: {__file__!r}")` if path resolution is unclear.

### `frozen_paths.py` — centralized path resolution (v1.6.5.4)

Leaf-Node in `src/`, alongside `crash_handler.py` / `qwebengine_hardening.py`.
Three deliberately separate functions — no single function with a hidden
side effect:

- `scripts_root() -> Path` — seiteneffektfrei. Dev: `Path(__file__).parent`
  (i.e. `src/`, since the module itself lives at `src/frozen_paths.py`).
  Frozen: canonical T2/T3 distinguisher (see table above).
- `add_to_path(root, *subs) -> None` — explicit `sys.path` mutation.
  Without `subs`, inserts `root` itself. Kept separate from `scripts_root()`
  because one call site (`run_encrypted` in `app/popups/_dashboard_build.py`,
  moved there from `panel_outputs.py` in v1.7.2.1) needs the root without
  touching `sys.path` at all — folding the mutation into the root getter
  would have needed an opt-out flag there.
- `doc_path(filename) -> Path | None` — mirrors
  `compiler/build.py::prepare_scripts_dir()`'s search order for shipped
  docs (`README_APP.md`, `QUICKSTART.txt`, `USER_GUIDE.txt`,
  `daily_update_task.xml`): frozen → `info/` next to the EXE; dev → repo
  root → `src/docs/` → `src/scheduler/`. Returns `None` if nothing is
  found — callers must handle that, no silent fallback path is invented.

**Scope boundary — what is *not* covered by this module:**

- `garmin_app.py` / `garmin_app_standalone.py`'s own `script_dir()` /
  `script_path()` — different root concept, see
  "script_path() resolution (EXE targets)" above. Deliberately untouched.
- `dashboards/dash_runner.py::_load_plotters()` and
  `layouts/dash_plotter_html_complex.py` — both resolve paths
  `__file__`-relative *within their own package*, a structurally different
  and already-safe case (crossing a package boundary is what makes the
  centralized cases risky, not `__file__`-relative resolution itself).
- `scheduler/daily_update.py::_setup_paths()` — its own, independent,
  already-consistent implementation. Reviewed as a sibling during v1.6.5.4,
  left as-is.

---

## Test suite

### `tests/test_*.py` — Garmin pipeline (one file per module)

Since v1.7.4.0.2 the former single `test_local.py` is split into one file per module of `garmin/`.
Shared setup and helpers live in `tests/gla_testenv.py`; `test_local.py` stays as the cross-module file.

| File | Module(s) under test |
|---|---|
| `test_basics.py` | `garmin_config`, `garmin_sync`, `garmin_utils` |
| `test_security.py` | `garmin_security` (crypto layer, keys, token folder, event log and MFA block; `save_token_json` / `read_token_json` since v1.7.8.3) |
| `test_redact.py` | `garmin_redact` (secret redaction for log output) |
| `test_api.py`, `test_api_capability.py`, `test_live_fetch.py` | `garmin_api` (login paths, `api_call`, `fetch_raw`, token renewal and the canary against the installed library, section 4m, v1.7.8.3), `garmin_api_capability`, `garmin_live_fetch`; `garmin_live_fetch` also in variant B with stand-in answers, including the day-value tiles (v1.7.9.12) |
| `test_normalizer.py`, `test_validator.py`, `test_writer.py` | `garmin_normalizer`, `garmin_validator`, `garmin_writer` (`test_writer.py` since v1.7.9.4 also the Personal join, P3b; since v1.7.9.6 `day_winners`, P5d; `test_normalizer.py` since v1.7.9.7 the Body Battery from the day aggregates, section 3c, P6.10b) |
| `test_quality.py` | `garmin_quality`, `quality/*` (since v1.7.9.3 also `record_personal_days`, `record_personal_entries`, since v1.7.9.5 `unmarked_personal_days` and `catch_up_personal_days`, and the Ist-Stand of `get_archive_stats` for source `personal`) |
| `test_backup.py` | `garmin_backup`, `garmin_backup_source` |
| `test_backup_common.py`, `test_backup_bulk.py` | `garmin_backup_common` (Part B runs every scenario through the module of the kind and through the shared code, Part C is the hardening of v1.7.6.2.1), `garmin_backup_bulk` (v1.7.6.2) |
| `test_personal_key.py` | `garmin_personal_key` (v1.7.9.2) — round trip, the AES secret reused, rollback, every failure as `(None, text)`, expiry and warning, `clear_key`; and that the key and the key file are in no log, mirror, backup or metadata map (sections 8, 10, 11); `keyring` is an in-memory stand-in, the real Credential Manager fails the test |
| `test_personal_api.py` | `garmin_personal_api` (v1.7.9.2) — endpoint table, token exchange and renewal, data calls, 401/404/429 and latching, request spacing, call budget, answers of the wrong type, root-logger handlers, `test_connection`; a fake session, no network |
| `test_personal_adapter.py` | `garmin_personal_adapter` (v1.7.9.2) — `build_raw`, every row of `MAPPING` and of `TEXT_MAPPING`, the follower rule, wrong types, `device_ids`, end to end through the normalizer, summary and validator, the module is pure |
| `test_personal_day.py` | `garmin_personal_day` (v1.7.9.3) — `fetch_answers`, `process_day`: stored day, counter, empty answers and the give-up limit, failed endpoints, a stop error, no value in a result or log line |
| `test_personal_run.py` | `garmin_personal_run` (v1.7.9.3) — `select_days`: span and order, the three rules, the give-up filter, the budget, the loud argument contract |
| `test_personal_finish.py` | `garmin_personal_finish` (v1.7.9.4) — `day_files`, `log_is_usable`, `apply_personal`, the catch-up of the marks (`caught_up`, v1.7.9.5), parity with `garmin_writer._usable_personal` |
| `test_personal_orchestrator.py` | `garmin_personal_orchestrator` (v1.7.9.3) — `run_personal`: result shape, a normal run, limits, exit codes 0 to 3, marks under the lock, the finish step, the backup step; `PersonalApi` is replaced by a scripted stand-in |
| `test_personal_force.py` | `garmin_personal_force` (v1.7.9.6) — `preview`, `commit`, `finish_days` with the real writers in a temporary archive: the states of a stored day, the stop words, nothing written by a preview, the four steps in order with a way back, `no_snapshot`, `kept`, `log_not_usable`, the lock contract, the reasons of `finish_days`; the static guards 7d to 7f in `test_static.py` hold its imports and write paths |
| `test_variant.py` | `build_variant`, `compiler/select_variant.py` and `requirements-personal.txt` (v1.7.9.7); `garmin_api.login()` stops in variant B before the library is imported; since v1.7.9.8 also the build profile, names, `build_b`, `exe_modules`, the B list of `run_tests.ps1` and the release upload (8 files, draft, failure paths); since v1.7.9.9.1 the two commands `build` and `publish`, damaged files and the commit of the tag |
| `test_personal_lock.py` | `garmin_personal_lock` (v1.7.9.7) — the states, a second handle, a second process, a killed process, a file that is read, copied, deleted or renamed while held, the rules of the module; guard 7g |
| `test_mcp_sync_lock.py` | The lock between cache syncs of two processes — waiting and `SyncBusy`, the port guard, server start, `refresh_cache`, export |
| `test_health_summary.py` | The Health Summary PDF (v1.7.9.11) — periods and figures, chart data, the PDF read back, the dialog, running-job locks and the data folder |
| `test_mcp_stdio.py` | The start parameter `--stdio` — a real process with handshake and tool calls, unknown parameters, `main()` without parameter |
| `test_personal_entry.py`, `test_session_log.py` | `garmin_personal_entry` and `garmin_session_log` (v1.7.9.7) — exit codes, the two flags, the session log in every case, masking, `log/fail/`, cleanup; guard 7m |
| `test_personal_sync.py` | Sync Garmin and the Daily Sync chain in variant B (v1.7.9.7) — the Personal entry is started without the `garminconnect` steps; the live fetch after a successful run and Update Live in both variants (v1.7.9.12); guard 7n |
| `test_personal_force_run.py`, `test_force_refetch_personal.py` | The flow and the app flow of the Force-Refetch of variant B (v1.7.9.7); guards 7q and 7r |
| `test_archive_env.py`, `test_key_status.py`, `test_key_mask.py`, `test_key_mask_wiring.py` | `app/archive_env`, `app/key_status`, `app/key_mask` and the wiring in the settings panel (v1.7.9.7); guards 7h, 7i, 7k, 7l |
| `test_home_isolated.py` | The temporary home of the pytest runs (v1.7.9.7); guard 7j |
| `test_personal_writer.py` | `garmin_personal_writer` (v1.7.9.3, v1.7.9.5) — the store rules, the counter file, the takeover functions of the backup and the mirror, the rule "an invalid counter is 0" held equal to the quality log's; since v1.7.9.5 and v1.7.9.6 `check_store`, `force`, `force_write_day`, `restore_personal_day_file` and `day_file_path` |
| `test_density.py` | `garmin_density` (v1.7.9.4) — order of the stages, `is_empty`, `value_count`, `real_value_count`, `richer`, `merge_sides`, the module is pure |
| `test_backup_personal.py` | `garmin_backup_personal` (v1.7.9.5) — kinds, `backup_all` on a mixed store, counter file, failures and stop, reading from the backup, the guards (sole owner, no key), round trip through the writer |
| `test_source_writer.py` | `garmin_source_writer`, `garmin_source_quality`, `garmin_merge` |
| `test_container_mirror.py` | `garmin_container`, `garmin_mirror` (since v1.7.9.5 also the sections `personal` and `personal_source` and the packer rule of the two folders, P4h) |
| `test_import_mirror.py` | `garmin_import_mirror` (since v1.7.6.2 also the bulk part and the round trip back up / mirror / lose / restore) (since v1.7.9.5 also the Personal sections, section 4h5: the import, the finish step and the name rules of the context and source sections; 4h6 the colon rule and `_log_name`, P4f; 4h7 the Personal silo round trip with the real backup and packer) |
| `test_collector.py` | `garmin_collector` (`main()`, helpers, backfills, self-healing) (since v1.7.9.5 also the Personal backup at the sync start, step 3g-2, and the Ist-Stand blocks for entries of source `personal`) |
| `test_garmin_import.py` | `garmin_import`, `garmin_collector.run_import`; since v1.7.6.5 also `detect_kind`, `days_from_originals`, the choice of the readiness entry, the `score`; since v1.7.6.7 health status, alert events, the kept families, the inventory and the size limit; since v1.7.6.10 the export's race predictions (kind, mapping, latest timestamp wins) |
| `test_silo_check.py`, `test_silo_repair.py` | `garmin_silo_check`, `garmin_silo_repair` (since v1.7.9.4 also: a Personal day is no orphan summary, G8 and I10) |
| `test_repair_resting_hr.py` | `garmin_repair_resting_hr` (removable, v1.7.5.7) — detection, repair, dry run, errors, shared quality log, scheduler hint |
| `test_repair_predictions.py` | `garmin_repair_predictions` (removable, v1.7.6.10) and what it stands on — the call with the day and `garmin_normalizer.own_day_prediction` with its use in `normalize()` and `_fetch_and_assess`, the `race_predictions` label rule, `record_field_labels`, find/repair, safety copy and way back, scheduler hint |
| `test_repair_body_battery.py` | `garmin_repair_body_battery` (removable, v1.7.9.7) — detection by content, the first look without writing, a safety copy only when a day will be written, only the three fields, `differs` days, stop, the mark before the write and no write when the log cannot be saved, way back through the safety copy |
| `test_catchup_predictions.py` | `garmin_catchup_predictions` (removable, v1.7.6.11.2) — the planning of the ranges, `find_candidates`, `catch_up` against a stand-in client that answers like the real API (dry run, real run, second run, safety copy and way back, the start of Garmin's history, an archive that believes in predictions while Garmin answers nothing, failures, stop, a changed day), scheduler hint |
| `test_diary.py` | The diary package `diary/` (removable, v1.7.8) — script test without Qt; its pytest counterpart `test_diary_panel.py` covers the tab and its dialogs; the diary section of the mirror container is covered in `test_container_mirror.py` and `test_import_mirror.py`; see `MAINTENANCE_DIARY.md` |
| `test_diary_map.py`, `test_mcp_diary.py`, `test_dash_diary.py` | The connection of the diary (removable, v1.7.8.1), script tests without Qt: the read-only broker `maps/diary_map.py` (every state, copies, no `history`, the folder byte-identical after every call, no content in the log, guards); the opt-in, the MCP cache (`mcp_diary_days`, `clear_all`, the two sync steps and the rebuild rule), the export domain (JSON adapter only), the registration in the built server and the three tools of `clients/mcp_diary.py` (finding a field, pointers, limits, the switch checked at every call); the shared day view and the diary box of the Sleep and Explorer pages (`layouts/dash_intraday.py`, `dash_diary.py`, `render/intraday_block.py`: the Sleep page unchanged without a diary, escaping, unreadable days counted); mutation round v1.7.8.1 in `MAINTENANCE_MUTATION.md`; see `MAINTENANCE_DIARY.md` |
| `test_export_scan.py`, `test_export_scan_fit.py`, `test_export_scan_day.py` | The Export Scan modules (removable, v1.7.7), on exports built from scratch (`fit_builder.py` for the FIT files): families against the import's tables, states, dates, limits, stop, the values, the rows of several fields and the windows, the report, privacy (the marker of the e-mail address and values found nowhere else must not show up), the files of a day against a full run of the import modules. Each has a section "mutation round v1.7.7". The window and the model are tested in `test_qt_app.py` (`TestExportScanModel`, `TestExportScanWindow`) with a stand-in for the web view |
| `test_repair_devices.py` | `garmin_repair_devices` (removable, v1.7.6.9) and what it stands on — `record_device_from_files`/`set_device_name`, the `device_source` rule, `create_snapshot(stores=...)` with the log-only way back, mirror pass-through, scheduler hint, `rename_device` |
| `test_daily_update.py` | `scheduler/daily_update.py` — the schema check and step 4, the unattended migration with its safety copy (steps 7b and 8b, v1.7.6.4), the settings as they arrive in the collector (section D11, v1.7.9.9), end to end with a real archive, copy, migration and restore |
| `test_track_migration.py`, `test_migration_snapshot.py` | `garmin_track_migration` and `garmin_migration_snapshot` (removable, v1.7.6.3) — Ist-Stand pins, detection, coverage, preview, migration, safety copy, restore, popup/trigger/scheduler hooks, lists in any order |
| `test_bulk_fit_reader.py`, `test_bulk_export_scanner.py`, `test_bulk_normalizer.py`, `test_bulk_writer.py`, `test_bulk_import.py`, `test_bulk_json_import.py` | the six bulk modules (v1.7.6; `garmin_bulk_json_import` v1.7.6.1); `fit_builder.py` builds the synthetic FIT files and ZIPs; `test_bulk_writer.py` also covers the aggregates files and the unreadable-day state (F-1); `test_bulk_json_import.py` also the comparison of the sources (v1.7.6.8: `compare_day()` field by field, the counters, preview equals import, rerun, stop, rejected days) |
| `test_bulk_rebuild.py` | `garmin_bulk_rebuild` (removable, v1.7.6.5) — rebuild against what the import wrote, preview, rerun, damaged and unknown originals, conflicts, stop, errors |
| `test_force_refetch.py` | `garmin_force_refetch` (since v1.7.9.6 also the Personal pair, P5b, and the summary pair, P5c-2a) |
| `test_prop_bulk_store.py`, `test_prop_bulk_normalizer.py`, `test_prop_rules.py`, `test_prop_backup.py`, `test_fuzz_parsers.py` | property tests and fuzzing (v1.7.6.11, development dependency `hypothesis`; shared setup `tests/prop_support.py`): the rules of `REFERENCE_INVARIANTS.md` with generated inputs — a day is replaced only by a fuller one, the resolved summary (API first), a worse quality label never over a better one, day boundaries and sample order, the month-folder backup flow, the plan of the prediction repair — and the FIT reader and the export scanner with changed copies of valid files (only the declared errors). The examples are derived, not random (no database, and the caches of `hypothesis` go to a temp folder, so no `.hypothesis` folder in `src/`), but they are derived per version of `hypothesis`: a newer version than the one installed locally walks other examples, and the CI installs the newest 6.x (`requirements.txt`: `hypothesis>=6,<7`). That is how the CI of 2026-12-15 found a case the local run never saw (the repair plan was not stable; fixed in v1.7.8.5, the case is a fixed example in section R7 of `test_prop_rules.py`); `GLA_PROP_EXAMPLES=2000 GLA_PROP_RANDOM=1 python tests/test_prop_rules.py` looks further and is not part of the suite. Each finding that was not changed has a fixed test in the section "Findings of v1.7.6.11" of its file; F-23 (device names in the path guard) and F-24 (`parse_day` and a wrong type) were changed in v1.7.6.11.1 and have rule tests in the section "Rules of v1.7.6.11.1" of `test_prop_rules.py` (plus the end-to-end cases in `test_import_mirror.py`) |
| `test_prop_personal_rules.py`, `test_prop_personal_store.py` | property tests of the Personal API modules (v1.7.9.10): adapter, density rule, choice of days, log masking; the Personal store with the mirror import and the closing step of a run |
| `test_gaps_archive.py`, `test_gaps_access.py`, `test_gaps_build.py` | pytest; rules the mutation round of v1.7.9.10 found unchecked: Personal store, import, safety copy, repairs and Force-Refetch; access to Garmin, key, variant lock and dialogs; release files and the check of a built program |
| `test_local.py` | cross-module: determinism, invariants, robustness, one end-to-end run |

```bash
python tests/test_<module>.py     # any single file, e.g. python tests/test_writer.py
pwsh -File run_tests.ps1          # all suites (the single list)
pwsh -File run_tests.ps1 -Variant B   # the B suites of that list (in a tree set to B; -Python picks the interpreter)
```

No network, no GUI, no API calls. Every file cleans up after itself and runs on its own. Check totals are tracked in `docs/METRICS.md` (one row per file) — not restated here to avoid drift.

**The test home (v1.7.9.7):** `tests/conftest.py` sets `USERPROFILE` and `HOME` to a temporary folder (`gla_home_…`) before the first project import and removes it at exit, so the settings file, the GUI lock file and the default archive of a pytest run are never the real ones (`test_home_isolated.py`, guard 7j in `test_static.py`). The real home stays in `GLA_REAL_HOME_FOR_TEST` for a read-only comparison. Script tests (`python tests/test_X.py`) are not covered by `conftest.py`; they still read the real home (open point).

**Adding a test file:** start it with `import gla_testenv` (or `from gla_testenv import cfg, ...`) before any `garmin_*` import — it puts `src/garmin` on `sys.path`, disables logging, creates the temporary `BASE_DIR` and removes it at exit. Keep that import even if ruff reports it unused (`# noqa: F401`). Shared helpers (`_isolated_log_env`, `_cfg_values`, `_craft_container`, `_run_main`, `_day_raw`, ...) are imported from there; helpers that only one module needs stay in its file. Register the file in `run_tests.ps1` (the single list that `build_all.py`, CI, `run_coverage.ps1` and `generate_metrics.py` read) and, if it runs as a script (`check()`/`summary()`), in `collect_ignore` in `tests/conftest.py`.

Run after any change to: `garmin_config`, `garmin_sync`, `garmin_normalizer`, `garmin_quality`, `garmin_writer`, `garmin_collector`, `garmin_security`, `garmin_utils`, `garmin_validator`.

### `tests/test_local_context.py` — context pipeline

```bash
python tests/test_local_context.py
```

No network — Open-Meteo API is mocked. Cleans up after itself. Check and section totals are tracked in `docs/METRICS.md` (`test_local_context.py`) — not restated here to avoid drift.

Run after any change to: `context_collector`, `context_api`, `context_writer`, `weather_plugin`, `pollen_plugin`, `weather_map`, `pollen_map`, `context_map`, `context_silo_check`, `context_silo_repair` (v1.7.2.3).

### `tests/test_dashboard.py` — Dashboard pipeline


```bash
python tests/test_dashboard.py
```

No network, no GUI. Covers full pipeline: `garmin_health_map` intraday normalization → layout resources → all specialists → all plotters → runner. Broker-routing-contract checks (`health_map`/`gateway_map`) moved to `tests/test_broker.py` (v1.6.9.2) — see below. Check and section totals are tracked in `docs/METRICS.md` (`test_dashboard.py`) — not restated here to avoid drift.

Run after any change to: `garmin_health_map`, `health_map`, `context_map`, `gateway_map`, `metadata_map`, `dash_layout`, `dash_layout_html`, `reference_ranges`, any `*_dash.py` specialist, any `dash_plotter_*`, any `layouts/render/*.py` renderer.

### `tests/test_broker.py` — Broker layer


```bash
python tests/test_broker.py
```

No network, no GUI, no API calls. Routing-contract checks for `health_map` and `gateway_map` — moved out of `test_dashboard.py` (v1.6.9.2), where they sat mixed in with Dashboard-specific specialist/plotter tests. `context_map`'s own fan-out routing (multi-source `get()`, KeyError-skip, per-source exception degrade, `list_fields()`/`list_sources()`) gained dedicated coverage in Section 1b — closes the gap noted above. `gateway_map`'s `_expected_kinds`/metadata-kind envelope loop covers the new `"context_resync_pending"` kind (v1.7.2.3, `maps/metadata_map.get_context_resync_pending()`) alongside the pre-existing ones; `list_metadata_kinds(include_internal=False)` is pinned to omit exactly the six internal-sync-only kinds while the default stays the full registry (v1.7.5.1; `summary_schema_state` since v1.7.6.6, with its content tested in Section 5 against real summary files). Section 9 (v1.7.6.6) covers the six `alerts` fields: registration, that every registered key exists in what `summarize()` writes, an end-to-end read of a summary written by `summarize()`, and summaries of the previous schema or damaged. Check and section totals are tracked in `docs/METRICS.md` (`tests/test_broker.py`) — not restated here to avoid drift. Since v1.7.9.4 sections 6b to 6d and 8b cover the Personal tracks of `garmin_health_map` (`heart_rate_series`, `spo2_series`, the sleep percentages) and that `_PERSONAL_MAX_SCHEMA` equals the writer's `PERSONAL_SCHEMA_VERSION`.

Run after any change to: `health_map`, `context_map`, `gateway_map`, `garmin_health_map` (routing target), `weather_map`/`pollen_map`/`brightsky_map`/`airquality_map` (context_map's own routing targets).

### `tests/test_mcp.py` — MCP layer

```bash
python tests/test_mcp.py
```

No network, no GUI, no MCP server process — verifies only what `maps/mcp_map.py`
adds on top of the routing correctness already covered by `test_broker.py`:
delegation to `gateway_map`, `_meta`-block construction (ISO + human-readable
dates, per-calendar-day weekday table), and the clean FIT-degraded path.
Deliberately named `test_mcp.py`, not `test_mcp_map.py` — a growing
collection file for the whole MCP layer; `clients/mcp_server.py`
(v1.7 Teilbauauftrag b) and the v1.7.1 SQLite Proxy (`clients/mcp_sql.py`,
`clients/mcp_update.py`) both added their sections here rather than
spawning further narrowly-named test files, as anticipated — most
recently Section 9 (v1.7.1.17), covering
`mcp_update._reconcile_field_registry()`'s seed-vs-reset decision logic
(mocked, same scoping choice as the rest of this file — see that
section's own comment for why a real-SQLite test of `mcp_sql.py`'s new
field-registry functions is still an open gap) and Section 10b (v1.7.6.6), covering
`mcp_update._reconcile_summary_schema()` — decision logic mocked and once
against the real SQLite file of Section 10 (migration half through and through,
a damaged summary next to migrated ones, a further schema number). Check and section
totals are tracked in `docs/METRICS.md` (`test_mcp.py`) — not restated
here to avoid drift.

**Section 10/11 added (v1.7.2.3)** — the context-archive resync
mechanism. Section 10 is a real-SQLite test (not mocked, unlike most of
this file) of `mcp_sql.invalidate_context_day()`: bookkeeping-set
clearing plus the newer `payload_json` deletion, single- and
multi-source calls, non-invalidated sources left untouched. Section 11
mocks `mcp_update._apply_pending_context_resync()`'s ack/pending
comparison; **11g** is a regression guard reproducing the exact bug a
real live-archive round-trip found — two repairs of the same
`(date, source)` before the first was synced must both be applied, not
have the second silently deduplicated away (fixed via the `marked_at`
triple, see `REFERENCE_MCP.md`/`CHANGELOG.md` v1.7.2.3).

**Sections 12-16 added (v1.7.5 Block A)** — the Baseline/Anomaly/Gap
statistical support tools, real-SQLite where the function under test
is a pure DB primitive (Sections 12/13, same precedent as Section 10),
mocked where it is sync-pass orchestration (Section 14, same precedent
as Section 11). Section 12 covers `mcp_sql.get_gaps_range()`'s
boundary cases ("standard" quality vs. "failed"/no-entry for health,
attempted-but-empty vs. empty-attempted-sources for context, FIT
degradation, unknown-domain `ValueError`). Section 13 covers
`upsert_health_baseline()`/`get_health_baselines_range()`'s field
filter and `None`/`True`/`False` round-tripping for `anomaly_flag`.
Section 14 covers `mcp_update._sync_health_baselines()`'s empty-archive
short-circuit, no-data fields, `*_series` exclusion, and — the one
real regression guard in this group — that a single failing (day,
field) upsert is counted but does not abort the rest of the pass.
Section 15 covers `mcp_stats.anomalies()`'s streak-detection boundary:
exactly 4 consecutive days does not qualify (threshold is 5), a
missing-value day splits a run instead of bridging it, a streak open
at the end of the query range still counts, and a value exactly equal
to `baseline_avg` breaks a run. Section 16 calls the three new tools
through `mcp_server.baselines()`/`anomalies()`/`gaps()` directly, same
registered-tool-call pattern Section 8 already uses for
`query_health`/`query_context`.

**Sections 17-18 added (v1.7.5 Block B)** — `correlate()`, real SQLite
(same precedent as Sections 12/13, no mocking: Pearson/Spearman are
pure-function results that must match an independently reasoned
expectation, not just "was called"). Section 17 covers: perfect linear
correlation (Pearson), a monotonic-but-nonlinear relationship where
Spearman and Pearson diverge (x -> x^3), `lag_days` shifting (positive
and negative, using an oscillating test signal — a linear-ramp signal
was tried first and rejected, since additive lag shift cannot change
its correlation, making it useless for proving lag direction/magnitude
is applied correctly), cross-domain Health x Context pairing (the
`_extract_context_values()` fix's own regression guard), zero-variance
`StatisticsError` degrade (`note` set, other coefficient unaffected),
unresolvable `field_a`/`field_b` (prefixed error, `did_you_mean` when
available), and out-of-range `lag_days`. Section 18 calls `correlate()`
through `mcp_server.correlate()` directly, same registered-tool-call
pattern as Section 16.

**Section 8a-ter added (v1.7.5.1)** — pins the tool descriptions the MCP
SDK exposes to LLM clients. Looped over every registered tool, so a future
tool is covered automatically: description non-empty and at most 2000
characters, no internal references (note files, version numbers, module
names — heuristic regex list, extend it when a new kind of reference
shows up). Targeted checks: `query_raw` names exactly the registered
raw-passthrough fields (parsed from the text between "listed by
list_available_fields):" and "date_from/date_to" — a reworded text makes
this check go red on purpose, adjust text and pattern together) and does
not call the data "unprocessed" or "normalized"; `get_archive_metadata`
names all nine accepted kinds and none of the five internal-sync-only
ones; `query_health`/`query_context`/`query_raw` point to their sibling
tools. Sections 6 and 8 additionally check that `list_available_fields()`'s
`metadata_kinds` omits the five internal-sync-only kinds and equals the set
`mcp_sql.get_metadata_range()` accepts — compared against the kind sets, not
by calling it (the real SQLite file has no tables at that point in the run).

**Sections 19-20 added, `query_raw` checks replaced (v1.7.5.4)** — Section
19 covers the shared `_match_field()` helper: exact name verbatim (no
substitution marker), case-only correction (marked), exactly one
near-match (auto-resolved and marked), several near-matches (error +
`did_you_mean`), none (error without `did_you_mean`) — plus parity checks
against the real `resolve_health_field()` on the real health registry,
which pin the helper to the behaviour of the code it was extracted from
and guard the planned migration of the two resolvers (no equivalent
parity check exists for the context resolver). Section 20 covers
`mcp_sql.get_raw_range()`'s `field` filter with a mocked per-day read:
default unchanged, filter per field, field without data. In the Section 8
family (the `query_raw` delegation checks), the v1.7.5.1 check that pinned
`query_raw` "ignores field/domain" is replaced by checks for the new behaviour: `field` forwarded, near-match
auto-resolved and marked in `_meta` (the fixture verifies that the typo
has exactly one match in the real raw field list), case-only correction,
unknown field and ambiguous field returning an error without querying,
`did_you_mean` limited to real raw fields, `domain` `context`/`fit`/
unknown returning an error, `None`/`health`/`Health` accepted. The mock
returns a fresh copy per call because `query_raw` writes into `_meta`.

**Sections 21-23 added, description pins extended (v1.7.5.5)** — Section 21
covers the raw-field pointer in `resolve_health_field()`: guards (no raw
field is also a health or context field, every key of
`RAW_FIELD_COUNTERPARTS` is a registered raw field, every counterpart a real
health field), all registered raw names answer with an error naming
`query_raw` and no resolution, the three pairs return `did_you_mean` equal to
the counterparts, a raw field without a counterpart has no `did_you_mean`
key, exact health fields and unrelated unknown names behave as before, and
the pointer reaches `query_health`, `baselines`, `anomalies` and
`_resolve_and_fetch_field` (the resolver `correlate` uses). Section 22 covers
`query_raw()`'s `_meta.hint`: each pair with and without values, the same
wording as the resolver error (through `_format_counterparts()`), no hint for
the other raw fields or on error answers, near-match and case-only
corrections keep their marker next to the hint, existing `_meta` keys
survive, and the live branch carries the same hint. Section 23 is the
edge-case round (case, empty and padded names, tables that would pre-empt the
raw check, the raw list empty or missing a registered name, `query_raw` with
unusual names, `correlate` with a raw name on either side, `domain="HEALTH"`);
three findings are pinned there as current behaviour and marked in the test
(misspelled raw name at `query_health`, processed name at `query_raw`, and
the resolver now depending on `list_raw_fields`). Section 8a-ter gained
three checks that the `query_raw` description names every raw field with a
counterpart and every counterpart before the field list, without disturbing
the parsed field-name block, and two that pin the corrected "no entry"
statement.

Run after any change to: `maps/mcp_map.py`, `maps/metadata_map.py`,
`gateway_map` (routing targets), `clients/mcp_sql.py`,
`clients/mcp_update.py` (v1.7.1 — `test_mcp.py` mocks
`mcp_update.sync_all` in its `refresh_cache()` delegation check, does not
exercise a real SQLite connection), `clients/mcp_stats.py` (v1.7.5 —
Sections 12-18 above), `garmin_config.py` (Section 8 mocks
`clients/mcp_server.py`, which now imports `garmin_config` — v1.7
Teilbauauftrag c), `clients/mcp_health.py`/`clients/mcp_context.py`/
`clients/mcp_query_common.py`/`clients/mcp_field_registry.py` (v1.7.2.1
— `query_health()`/`query_context()` and their shared helpers now live
here; forcing the live `_route_query()` branch in a test must patch
`mcp_health._route_query`/`mcp_context._route_query`, not
`mcp_server._route_query`, which now only affects the four query tools
still defined directly in `mcp_server.py`).

`clients/mcp_server.py` (v1.7 Teilbauauftrag b) has dedicated automated
coverage as `test_mcp.py` Section 8 (registration + delegation) — added
within the same session as the Teilbauauftrag (b) build, not a separate
follow-up, and grown incrementally since (port/headless precedence,
extra-allowed-hosts wiring, and — v1.7.1 — the seventh tool,
`refresh_cache()`, plus a new Section 6b covering `mcp_map.py`'s three
filename-only functions used exclusively by `clients/mcp_update.py`'s
sync, deliberately not registered as MCP tools). Exact check counts:
see `docs/METRICS.md`, not restated here. Two of the extra-allowed-hosts
checks needed `Path.home()` isolated to the test's own `_TMPDIR` for
their reload — the real `~/.garmin_mcp_server_config.json` can carry
`mcp_extra_hosts_enabled: true` from a previous manual GUI session
(exactly what happened during that session's own live Open WebUI
testing), which a naive "default is False" assertion would otherwise
read straight through. End-to-end tool-call verification (a real MCP
client or the MCP Inspector invoking each of the seven registered tools)
is still open — tracked as a follow-up, not a blocker.

**Section 8 rebuilt (v1.7.1.1)** after `clients/mcp_server.py` gained an
internal routing weiche (`_route_query()`, always `"sqlite"` today) that
all six query tools now call before delegating — the pre-existing
delegation checks (patching `maps/mcp_map.py`'s functions and asserting
the wrapper called them) silently stopped exercising the code they were
meant to cover: the wrapper now calls `clients/mcp_sql.py` first, so the
old patches were never hit, and the real, uninitialized SQLite table
surfaced as an unhandled `sqlite3.OperationalError` instead of a normal
test failure. Section 8 now covers, per tool: the SQLite branch (asserts
the matching `mcp_sql` function is called and `mcp_map` is explicitly
NOT called), the live branch (`_route_query` forced to `"live"` —
mirror-image assertion), and, for `query_fit_activities`/
`list_available_fields` specifically, that both branches call the
identical `mcp_map` function (Stöpsel — no real SQLite counterpart
exists yet for either). `refresh_cache()` gained an explicit regression
guard: `_route_query` is patched to raise if called at all, so a future
accidental wiring of `refresh_cache()` into the weiche fails loudly here
rather than silently. This class of gap — a test asserting delegation to
a specific module, which silently stops testing anything once the
production code's call target changes — is worth checking for whenever
a routing/dispatch layer is added in front of an already-tested
function; the test needs updating in lockstep, not just re-run.

**Section 8c/8g-bis updated again (v1.7.1.2)** — the exact gap class
named at the end of the paragraph above recurred: the field-filter fix
(`get_health_range()` gained a `field` parameter, `mcp_server.py` now
forwards it) changed the SQLite branch's call shape, and the
pre-existing Section 8c delegation check (`_m_sql.assert_called_once_
with(_TEST_DATE, _TEST_DATE)`, no `field`) still asserted the old,
now-incorrect shape — it failed with an `AssertionError` at
module-import time, which aborted the entire `test_mcp.py` script
before reaching its own `summary()` call, surfacing in the test runner
as "Ergebnis nicht erkannt" rather than a normal failure count. Fixed
by updating the existing assertion to the new call shape, plus a new
dedicated Section 8g-bis regression guard asserting `field` is actually
forwarded (the original defect went unnoticed by this suite precisely
because no test asserted call *arguments* for this path, only the
return value passed through unchanged, per Section 8g above).

**New Section 8c-bis added (v1.7.1.4)** — four check groups for
`query_context()`'s new unknown-field detection (typo auto-resolution,
domain confusion, category-name/no-match, and a success-path
byte-identity guard). Deliberately exercised against the real, live
`mcp_map.list_available_fields()` registry rather than a mocked
subset — a different lesson than the two Section 8c/8g-bis incidents
above (those were about a test not tracking a production call-shape
change; this one was about fixture data not matching production data
at all). Two of the three fixture field names needed replacing
mid-session, both for the same underlying reason: a hand-picked
"obviously distinct" typo/field turned out to collide with a
second, similarly-named real field once checked against the full
25-field registry across all four context sources, not just the
handful of fields visible in that check's own immediate context.
`"temperatur_max"` matched both `temperature_max` and
`temperature_min` (shared prefix); `"precipitaton"` matched both
`precipitation` (weather) and `precipitation_sum` (brightsky) — two
sources registering similarly-named fields for related real-world
quantities. `"sleep"` (the literal category name a real LLM sent in
the original bug report, question 14) turned out to not be a
registered field at all — `garmin_health_map.py` only registers
`sleep_duration`/`sleep_score`/`sleep_deep_pct`/etc., never the bare
word "sleep" — so it exercised the generic unknown-field branch
instead of the domain-confusion branch the check was meant to cover.
Worth checking for whenever a new fixture value is chosen to be
"obviously unique" against a registry with more than a handful of
entries: verify uniqueness against the real, full registry
programmatically (or read it directly) before trusting the assumption,
not just against the few names already visible nearby in the same
file section. See `NOTES_v1.7.1.4.md` for the session-level detail.

**New Section 8c-quater/8c-quinquies added, existing 8c-ter extended,
new Section 8a-bis added (v1.7.1.6)** — six checks covering the new
per-field `"unit"` key (`clients/mcp_server.py`'s `FIELD_UNITS`/
`_get_field_unit()`/`_enrich_with_units()`): `query_health()` for a
field with a physical unit plus `vo2max` (the no-physical-unit "—"
case, verifying the session's "no exceptions" rule), `query_context()`'s
direct-field path, the existing `pollen`/`weather` bundle fixtures from
8c-ter extended in place rather than duplicated (the `weather` case
specifically verifies the documented `wind_speed_max` collision keeps
one consistent unit across the brightsky/weather source switch — the
same fixture already built for the collision itself, no new mock
needed), and `mcp_server.list_available_fields()`'s new `"units"` key
(deliberately calling `mcp_server.list_available_fields()`, not
`mcp_map.list_available_fields()` already covered in Section 6 — the
`"units"` key exists only at the `mcp_server.py` wrapper layer, see
`KNOWN_ISSUES.md` Cluster F). Check-count delta tracked in
`docs/METRICS.md` (`test_mcp.py`), not restated here — see this
section's own opening note above on why totals live there instead.

**New Sections 3b–3f added (v1.7.1.9, second work session)** — covering
`clients/mcp_server.py`'s `HEALTH_FIELD_ALIASES` dict and the dedicated
`sleep_score` fan-out branch in `query_health()`, both checked before
the `v1.7.1.9`-first-session near-match fallback (Section
8c-bis-health) they sit in front of: `"steps"` alias resolution
including `_meta.field_resolved_from`/`field_used` and an explicit
mcp_map-bypass check (the fullest of the three alias checks — 3c then
covers `"hrv"`/`"hill"` more lightly against the same code path);
`"spo2"` confirmed to stay on the generic unknown-field error
(deliberately not aliased at the time — see `REFERENCE_MCP.md`'s
`v1.7.1.9` entry for the collision analysis; superseded by the
dedicated `HEALTH_FIELD_AMBIGUOUS` mechanism in `v1.7.1.12`); the
`sleep_score` fan-out itself
(all three fields present in one result, three separate `mcp_sql`
calls, `_meta.field_resolved_from` set, deliberately no `field_used`);
and a targeted `sleep_score_feedback` call confirmed to still return
only that one field, unaffected by the fan-out branch. Replaces the
original Section 3b, which had documented the pre-fix `"steps"`
short-prefix gap as an explicit regression marker (`did_you_mean`
absent, generic error) — an intentional "before" state now superseded
by its own fix, not a case this suite needs to keep guarding against.
Check-count delta tracked in `docs/METRICS.md`, not restated here.

First implementation attempt of the `sleep_score` fan-out (see
`REFERENCE_MCP.md`'s `v1.7.1.9` entry, "Bug found and fixed") wrongly
nested its mock/expected shape under an extra `"garmin"` key that
`mcp_sql.get_health_range()` does not actually produce — the bug and
its test mocks shared the same wrong assumption, so the original 3e/3f
mocks could not have caught it. Both corrected together; worth noting
here as this suite's own instance of `MAINTENANCE_GLOBAL.md`'s existing
"verify against the real thing, not an assumption" caution elsewhere in
this file (see the `"sleep"`/registry-uniqueness note above) — this
time the real thing was another module's actual return shape, not a
field registry.

`clients/mcp_server.py` gained a `garmin_config` import in Teilbauauftrag
(c) (`MCP_ENABLED`/`MCP_LLM_BACKEND`/`MCP_LLM_CONFIG_FILE` checks in
`main()`) — the only `clients/` module with this dependency, see Package
structure / Import pattern below. `main()` stopped reading `MCP_ENABLED`
in Teil (f) (the standalone process always opens `clients/
mcp_server_gui.py`'s Tkinter window, "the window is the server"), and
the underlying `garmin_config.MCP_ENABLED` constant itself was removed
in Teil (g) — the "Enable MCP server" checkbox it backed had no
functional effect once the flag was ignored, and the new "Start MCP
Server" button replaced the manual-start workflow it used to describe.

**New checks added (v1.7.1.15)** — two small additions to Section 8,
covering `clients/mcp_server.py`'s two independent fixes. An
`"ozone"`-ambiguity check added directly after the existing
`"stress"` block (Section 3, `query_context` side rather than
`query_health` — same mechanism as `spo2`/`stress` but exercising
`CONTEXT_FIELD_AMBIGUOUS` instead of `HEALTH_FIELD_AMBIGUOUS`):
confirms `error`/`did_you_mean` with both real candidates
(`airquality_ozone`/`airquality_ozone_series`), no `mcp_sql`/`mcp_map`
call, no `field_used`. A `has_data` block added after Section
8c-quinquies, covering both domains and both observed empty shapes
(a registered field with an empty `"values"` list, and a fully empty
domain dict — `query_context` only, since `mcp_sql.get_context_range()`
is the only one of the two range functions where this shape was
directly evidenced in this session) — plus a success-path guard
confirming no `has_data` key appears when a result does carry data,
reusing the `_qh_unit`/`_qc_unit` mocks from 8c-quater/8c-quinquies
rather than building new fixtures for that check. Check-count delta
tracked in `docs/METRICS.md` (`test_mcp.py`), not restated here — see
this section's own opening note above on why totals live there
instead.

**New checks added (v1.7.1.16)** — two additions to the existing
`wind_speed_max` collision block (the `_resolve_context_bundle()`/bundle
test predates this session; see `REFERENCE_MCP.md`'s `v1.7.1.16` entry
for the fix these cover). A direct-field regression check
(`query_context("wind_speed_max", ...)`, mocking both sources'
conflicting values) confirms the pre-existing merge behavior is
unchanged after the `_fetch_context_field()` extraction. An alias-path
check (`query_context("max_wind_speed", ...)`, same mocked values)
confirms the actual fix — the merge now applies there too, plus
`field_resolved_from`/`field_used` set on top of the merged result. No
check added for the difflib near-match path — constructing a near-match
string that reliably matches only `wind_speed_max` and isn't already a
registered alias proved fragile, left as a known small test gap (see
`NOTES_v1_7_1_16.md`). Separately, `test_dashboard.py`'s capability-
field-count delta assertion (`_lf_default_count - 12`) was corrected to
`-14` — `garmin_health_map.py` gained two new `_CAPABILITY_FIELDS`
entries this session (`calories_active`/`calories_total`, same
`get_calories_daily` gate as `calories_resting`). Check-count delta
tracked in `docs/METRICS.md`, not restated here.

`test_mcp.py` Section 8's `MCP_ENABLED` mocking, if any remained, should
be checked against current behaviour in the next session touching that
file — not re-verified as part of this doc pass.

`app/panel_mcp.py` (v1.7 Teilbauauftrag d) is the GUI-side settings
counterpart — fifth tab "MCP Server", reachable via a new "MCP-Settings"
button in `panel_home.py`'s Daily Actions (`self._app._right_tabs.setCurrentIndex(4)`).
Since v1.7 Teilbauauftrag (g) this panel does launch
`clients/mcp_server.py` directly — a "Start MCP Server" button
(`_mcp_start_server()`) resolves a build-context-aware launch command
(T1: `sys.executable` + script path; T2: `clients/Starte_MCP_Server.bat`
next to the frozen EXE; T3.3: `mcp_server.exe` next to the frozen EXE)
and calls `subprocess.Popen()` directly — no ENV-write bridge, still no
in-process thread, but the prior "GUI never starts the subprocess"
decision (Teil b/c) no longer holds for this one button. Liveness check
(v1.7.0.1) is now a TCP-connect probe against `127.0.0.1:MCP_HTTP_PORT`
— the PID lockfile (`garmin_config.MCP_SERVER_LOCK_FILE`) and its
`tasklist` parsing described in earlier sessions are gone entirely, see
the v1.7.0.1 paragraph below. Since v1.7 Teilbauauftrag (f) the panel
also mirrors its MCP settings fields into a new, independent file,
`garmin_config.MCP_SERVER_CONFIG_FILE` (`~/.garmin_mcp_server_config.json`)
— now `mcp_llm_backend`, `base_dir`, `mcp_http_port`, `mcp_headless`
(v1.7.0.1: `mcp_ollama_model` swapped for `mcp_http_port`, `mcp_headless`
added new — four fields total, `mcp_enabled` removed back in Teil g) —
a second writer of that file is
`clients/mcp_server_gui.py` in the standalone case (documented
Sole-Write-Authority exception, see that file's docstring; since v1.7.8.1
both windows can be open on one machine, so neither overwrites the file
from stale boxes: both read it fresh and write only a key changed in that
window or missing in the file, `garmin_config.mcp_config_changes()`; the
app settings file is only the fallback for reading the five values). T2
(loose-script launcher `clients/Starte_MCP_Server.bat`) and T3.3
(`mcp_server.exe`, `--onefile`) build integration completed in
Teilbauauftrag e/f; both launch targets real-build-tested for the Start
button in Teilbauauftrag g.

**Removed in v1.7.9.11** (the next two sentences and what follows about it are history): the button left no server
running when the port was unchanged, because the new process could not take the port the old one still held.

`clients/mcp_server_gui.py` gained a "🔄 Restart Server" button in v1.7
Teilbauauftrag (h) — addresses the gap left by Teil (g): a changed
`base_dir`/backend saved via this window's own "💾 Save" only updated
`MCP_SERVER_CONFIG_FILE`, with no way to apply it to the already-running
`mcp.run()` thread short of manually closing (including the known
shutdown crash) and restarting from outside. Option C (session decision,
NOTES_v1.7_teilh.md) was chosen over a plain self-relaunch (old window
closes immediately, new one opens — real-tested and found too abrupt: a
visible gap with no server running, lost log widget history, PyInstaller
cold-start delay under T3.3) and over an in-process thread reload
(rejected — `mcp.run(transport="stdio")` binds `sys.stdin`/`stdout`; no
cancel API exists, so a second reader on the same stdio handle would be
an unspecified, hard-to-reproduce risk). **Health-check mechanism
updated in v1.7.0.1** (see below) — the Option C reasoning itself
(self-relaunch over plain relaunch, self-relaunch over in-process
reload) is unchanged and still applies; only the lockfile-PID-poll this
paragraph describes is replaced by a TCP-connect probe.

### v1.7.0.1 — MCP HTTP transport

`clients/mcp_server.py` switched from stdio to streamable-http transport
(`mcp.run(transport="streamable-http")`, host hardcoded `127.0.0.1`, port
`garmin_config.MCP_HTTP_PORT`). This removed the entire PID-lockfile
liveness mechanism (`garmin_config.MCP_SERVER_LOCK_FILE`, the `tasklist`
checks in `app/panel_mcp.py` and `clients/mcp_server_gui.py`, the Restart
button's poll-for-a-new-PID loop described above) in favour of two plain
signals a TCP server already provides for free: an `OSError` at bind time
inside `mcp.run()` if the port is already taken (caught and logged, no
crash), and a TCP-connect probe
(`socket.create_connection(("127.0.0.1", port), ...)`) everywhere a
liveness or restart-confirmation check is needed — including the Restart
button above, which otherwise keeps its Option C shape (self-relaunch,
`root.destroy()` on confirmation) unchanged.

Note what did **not** change here, since it was raised and explicitly
decided against in this Bauauftrag's preparation
(`NOTES_v1.7.0.1vorbereitung.md`, Eckpunkt 6): the window stays the
DEFAULT entry point — `clients/mcp_server.py::main()` still opens
`mcp_server_gui.py::run_gui()` by default, which still starts the server
in a daemon thread coupled to the window exactly as under the stdio-era
"the window is the server" model (window closed = process closed). A
new config field, `garmin_config.MCP_HEADLESS` (ENV `GARMIN_MCP_HEADLESS`
> `MCP_SERVER_CONFIG_FILE`'s `mcp_headless` key > default `False`), opts
a given install OUT of the window for the automation/scheduled case —
settable from both `app/panel_mcp.py` and `clients/mcp_server_gui.py`
itself (the latter only on the next start). Since the window and server
still share a process by default, the log widget keeps receiving server
log records via the existing in-process `_QueueLogHandler` — no
cross-process log-tailing mechanism was needed.

`garmin_config.MCP_OLLAMA_MODEL` was also removed in this pass (local
Ollama model auto-discovery had no remaining consumer once the "Refresh"
button was dropped from both `app/panel_mcp.py` and
`clients/mcp_server_gui.py`) — not a transport-related change, bundled
into the same Bauauftrag as a small, separately-decided cleanup.

### Plotly local cache

`layouts/plotly.min.js` is read by `dash_layout_html.get_plotly_script()` — pure read, no network access (v1.6.0.4.4+). The file must exist before any dashboard render:

- T1 (dev): `build_all.py.ensure_plotly_bundle()` is the only place in the project that ever downloads Plotly. If you build T1 without ever running `build_all.py`, the file may be missing — rendering then raises `FileNotFoundError` with a clear message, no silent fallback to an unverified CDN tag.
- T2/T3: bundled at build time via `REQUIRED_DATA_FILES` in `build_manifest.py` — both build scripts iterate this list generically (no longer hardcoded to `garmin/`).

**Version pinning:** `PLOTLY_VERSION` and `PLOTLY_SHA256` in `dash_layout_html.py` are pinned together — the version is never auto-updated to "latest". `ensure_plotly_bundle()` re-downloads only on hash mismatch or missing file, then verifies the download against `PLOTLY_SHA256` before writing it — a CDN response that doesn't match the pinned hash aborts the build rather than silently proceeding.

To upgrade Plotly deliberately: update `PLOTLY_VERSION` and `PLOTLY_CDN` in `dash_layout_html.py`, compute the new file's SHA-256 manually (e.g. via PowerShell `Get-FileHash`), update `PLOTLY_SHA256`, delete the local `layouts/plotly.min.js`, then run `build_all.py`.

Upstream Plotly.js releases are monitored passively via `tests/check_deps.py` (`plotly/plotly.js` entry in `GITHUB_REPOS`) — surfaces new releases on `run_T1.bat` start, decision to upgrade stays manual.

### CVE Whitelist Check

`tests/check_cve_whitelist.py` runs `pip-audit -r requirements.txt`, then matches
any reported finding against a whitelist of known-safe usage patterns in
`cve_whitelist.py` (per-package: which functions/modules from the vulnerable
package are actually used; names are compared without regard to case and
separators, `whitelist_entry()`, v1.7.9.9.1). Pure report, no automatic
build-abort criterion for findings —
`pip-audit` and OSV severity fields are not reliable enough for an automated
gate (decision, see `NOTES_v1_6_0_4_4.md`).

Three verdicts per finding: `relevant` (direct function-name match — the
vulnerable code path is in use), `unsure` (package whitelisted, but no
function name matches), `not_relevant` (package not in the whitelist). `unsure`
findings are additionally checked against a local Ollama model
(`OLLAMA_MODEL`, default `phi4:14b`) — a short text comparison between the
CVE description and the package's actual usage in the project. Upgrades to
`relevant` are marked `(via Ollama)` in the report for traceability.

Integrated into `build_all.py` as the final post-build step — its return code is
ignored, so it never aborts the build. With `--strict` (v1.7.9.9.1, used by
`cve-check.yml`) a check without a result (pip-audit did not run, or it checked
no package) ends with exit code 1; findings never do. Also runnable standalone via
`run_cve_check.bat` (plain `.bat`, no PowerShell — chosen after a real
PowerShell encoding/syntax failure during integration attempts, see
`NOTES_v1_6_0_4_4.md`).

**(v1.7.3.2)** Whitelist extended with the MCP chain + Cloud-LLM connector
(17 entries — `mcp`/`httpx`/`anthropic`/`openai` with verified GLA call
sites, plus 13 FastMCP server-runtime dependencies with deliberately
empty `used_functions`), never updated since the MCP feature landed in
v1.7. Report default now collapses `unsure`/`not_relevant` to a single
count line per verdict, so the one verdict backed by real evidence
(`relevant`, now labeled "⚠ CRITICAL") isn't buried — `--full` prints
every finding in detail, same as before this change. `used_functions`
being empty short-circuits the Ollama upsure-check straight to `unsure`
— an empty list previously still got asked, and Ollama was observed to
answer "relevant" with no function to actually point at.

### `tests/test_export.py` — Export Layer (v1.7.4)

```bash
python tests/test_export.py
```

No network, no GUI. Edge-case focus (series vs. daily field, missing/
`None` values, source-name collisions, malformed input, non-blocking
adapter/sync failures) rather than happy-path, plus a real-SQLite
integration section (no mocks) against `clients/mcp_sql.py`. Check and
section totals are tracked in `docs/METRICS.md` (`test_export.py`) —
not restated here to avoid drift.

Run after any change to: `exports/export_common.py`,
`exports/export_runner.py`, any `exports/export_adapters/*.py`,
`maps/gateway_map.py` (`list_fields()`/`_fanout()`),
`clients/mcp_sql.py`/`clients/mcp_update.py` (Shared Cache Layer reads).

`scheduler/daily_update.py::_run_export()` and `app/outputs/export_auto.py`
have no dedicated automated test file yet — verified only via real
end-to-end runs (see `TODO_export_layer.md`).

The dashboard date range is controlled in one place:
`garmin_app_settings.dashboard_range()` (Baustein 28). Do not re-implement
the "empty = last 30 days" logic in a dashboard-building path — call the
helper, otherwise the popup, GUI Daily Sync and `daily_update.exe` drift
apart again (the GUI Daily Sync previously built 90 days through a
`garmin_???-??-??` glob typo while `daily_update.py` built the full
archive).

`scheduler/daily_update.py::_load_settings()` returns the same full,
`DEFAULT_SETTINGS`-merged dict as the GUI's `garmin_app_settings.load_settings()`
(Baustein 26, v1.7.4) — no scheduler-specific allow-list filtering
anymore. Until this fix, a separate `_DAILY_SETTINGS_KEYS` allow-list
silently dropped any settings key not manually added there; this is how
`export_auto_run` reached the scheduler as `enabled=False` even though
it was correctly saved — `_run_export()` returned before logging
anything, so the daily log showed no trace of a skipped Export step at
all. A field the scheduler's own code doesn't read is simply ignored by
that code now, same pattern as everywhere else in the project — no
second place to remember when a new settings key is added.

### `tests/test_app_logic.py` — App layer


```bash
python tests/test_app_logic.py
```

Check and section totals are tracked in `docs/METRICS.md` (`test_app_logic.py`) — not restated here to avoid drift (same convention as `MAINTENANCE_GARMIN.md`).

### `tests/test_updater.py` — self-updater, T2 + T3 (v1.7.2.4, v1.7.2.4.1)

```bash
python tests/test_updater.py
```

Same standalone-script convention as `test_app_logic.py` above (not
pytest). No network, no GUI — real files, real SHA256 hashes, real
zip archives, and a real TCP socket via temp directories and
`file://` URLs, no mocks. Edge-case focus: malformed version strings,
stale/corrupt lock files, missing/mismatched checksums, unreachable
download URLs, a stale `_update_pending/` leftover from a crashed
previous attempt. Covers `version.is_newer()`,
`frozen_paths.is_t3_standalone()`/`is_t2_standard()` (the latter added
v1.7.2.4-Nacherweiterung, including its non-frozen `daily_update.py`
reference-file case), `process_status.py` (lock files +
`is_mcp_running()`; since v1.7.5.4 the probe runs on a free ephemeral
port — `MCP_HTTP_PORT` is swapped temporarily and restored — so a
running MCP server on the real port cannot collide with the suite), and
`updater.py` (asset resolution +
`prepare_update()`, T2 and T3 asset names of both variants covered). **v1.7.2.4.1**
adds `updater.write_success_flag()` coverage, plus the first
automated test that runs `updater_helper.ps1` itself via a real
`powershell.exe` subprocess (not just its Python-side callers): success
path, rollback path (including a deliberately hung fake GUI process, to
exercise the process-kill-before-rollback step), retry path (fails once,
succeeds on the 2nd of up to `-MaxLaunchAttempts` launches), retry-
exhausted path (all attempts fail, still rolls back), and lock-file
collision. The tests pass `-HideGuiWindow` to the helper so the fake GUI
(a `.bat`) opens no console window per launch; the switch is test-only,
the app never sets it. Check and section totals are tracked in `docs/METRICS.md`
(`test_updater.py`) — not restated here to avoid drift.

### `tests/test_qt_app.py` — PyQt6 App layer (v1.5.4+)

```bash
pytest tests/test_qt_app.py -v
# or via: tests/run_qt_tests.bat
```

Check and class totals are tracked in `docs/METRICS.md` (`test_qt_app.py`) — not restated here to avoid drift (same convention as `MAINTENANCE_GARMIN.md` / `test_app_logic.py` above). Requires `pytest`, `pytest-qt`, `PyQt6` (all in `requirements.txt`). Tests Qt-specific behaviour — panel instantiation, Signal/Slot contracts, widget state, cross-thread dispatch patterns. Does NOT duplicate `test_app_logic.py` — that suite covers Settings/Controller logic which remains tkinter-free.

### `tests/test_cloud_llm.py` / `test_mcp_tool_chat.py` / `test_cloud_tool_chat.py` / `test_chat_session_store.py` / `test_cloud_credential_store.py` / `test_mcp_process.py` — In-App Chat (v1.7.2)

```bash
pytest tests/test_cloud_llm.py tests/test_mcp_tool_chat.py tests/test_cloud_tool_chat.py tests/test_chat_session_store.py tests/test_cloud_credential_store.py tests/test_mcp_process.py -v
```

Six new, separate, lightweight pytest files (v1.7.2) for the In-App Chat's
new leaf-node modules — plain Python, no Qt, no live API/MCP-server call
anywhere (every SDK/HTTP/`keyring`/`subprocess` call is mocked). Not folded
into `test_app_logic.py`/`test_qt_app.py`: these modules have no
project-internal imports beyond `frozen_paths`/`garmin_config`/stdlib, so a
separate file avoids pulling in either the full `garmin_app_base` stack or
PyQt6 for logic that needs neither. `test_cloud_llm.py` covers
`cloud_llm_client`/`cloud_llm_anthropic`/`cloud_llm_openai`;
`test_mcp_tool_chat.py` covers `mcp_tool_chat.converse()`/
`openai_tool_schema.py`; `test_cloud_tool_chat.py` covers
`cloud_tool_chat.converse()`/`converse_stream()`; `test_chat_session_store.py`
covers session save/load/list/delete/resume-eligibility against a real
filesystem (`tmp_path`); `test_cloud_credential_store.py` covers the WCM
round-trip with `keyring` mocked via `patch.dict("sys.modules", ...)`, same
pattern `tests/test_security.py` already uses for `garmin_security.py`.
`test_mcp_process.py` (Baustein 29, garmin_collector-3_experiment, added
post-doc-review after this module turned out to have no test coverage of
its own — every `app/panel_*.py` test mocked it wholesale) covers
`_find_listening_pid()`, `start()`'s PID-remembering, and `stop()`'s two
paths (remembered-PID tree-kill first, `netstat`-based fallback), all with
`subprocess.run`/`subprocess.Popen` mocked — no real process ever spawned.
Wired into `run_tests.ps1` as six separate `pytest -v` steps (after
`test_qt_app.py`, before `test_static.py`) — run directly via `pytest` as
shown above, or via `run_tests.ps1` for the full suite. Check totals
tracked in `docs/METRICS.md`.

Run after any change to: `clients/cloud_llm_client.py`,
`clients/cloud_llm_anthropic.py`, `clients/cloud_llm_openai.py`,
`clients/mcp_tool_chat.py`, `clients/openai_tool_schema.py`,
`clients/cloud_tool_chat.py`, `clients/chat_session_store.py`,
`clients/cloud_credential_store.py`, `clients/mcp_process.py`.

`test_magnitude_client.py` (v1.7.9.13, `pytest`, own step in `run_tests.ps1`) covers
`clients/magnitude_client.py` with mocked HTTP and CLI, including what must not happen (a request
for a model that is not installed, a proxy, a cut-off answer) and one tool turn through
`converse(client=...)`. Run after any change to `clients/magnitude_client.py` or `clients/mcp_tool_chat.py`.
The mocked answer shapes follow Magnitude 0.3.60; after a Magnitude update check them against a live run.

**Test result v1.6.0:** 316 / 261 / 303 / 128 / 42 / 2 — all green

**Test result v1.6.0.2:** 339 / 261 / 303 / 128 / 42 / 2 — all green

**Test result v1.6.0.3:** 344 / 261 / 303 / 136 / 42 / 2 — all green

**Test result v1.6.7 Teil B (2026-08-12):** 631 / 265 / 453 / 165 / 59 / 16 — all green

**Test result v1.6.7 gateway_map (2026-08-12):** 631 / 265 / 464 / 165 / 59 / 16 — all green

Classes (per-class counts below are original-build counts, not live —
see `METRICS.md` for the current total check count per test file):
- `TestQtSmoke` (4) — QApplication startup, PyQt6 importability, GUI-freedom regression for Settings/Controller, GUI-freedom guard for `scheduler/daily_update.py`
- `TestPanelSettings` (5) — instantiation, `_collect_settings()` keys, sync mode switching, location extraction
- `TestPanelConnection` (9) — instantiation, indicator tests (delegated to `panel_home._conn_indicators` since v1.6), accessor methods, Signal class-level definition
- `TestPanelArchive` (5) — instantiation, mirror guard, archive info no-crash, failed-days popup
- `TestPanelTimer` (7) — instantiation, field load/read, toggle on/off, resume logic
- `TestPanelOutputs` (7) — instantiation, context sync state, stop event, no-crash helpers
- `TestPanelChat` (13, v1.6.7 Teil B) — instantiation, disabled-before-start state, send no-op on empty input / while request running, `_chat_on_error` state reset + history handling (trailing-user pop, no-pop, empty-history no-crash), age-display file-missing + corrupt-JSON no-crash, `_chat_on_new_chat` with/without system prompt, `_chat_on_model_changed` gated by combo enabled-state. Smoke-level only — no test starts a real `threading.Thread`; worker-callback methods are called directly instead, since a real thread would hit the live Ollama HTTP client. Full worker-thread-flow testing deliberately out of scope (see `NOTES_v167_B_01.md`).
- `TestPanelMcp` (17, v1.7 Teilbauauftrag d) — instantiation, default/switched backend-box visibility (`isVisibleTo(panel)`, not `isVisible()` — the latter depends on the whole parent chain up to a shown top-level window, which these tests never create), `get_mcp_settings()`/`load_mcp_settings()` round-trip incl. missing-key defaults (v1.7.0.1 removed the Ollama-model dropdown and its three dedicated tests outright — `get_mcp_settings()`/`load_mcp_settings()` now cover `mcp_http_port`/`mcp_headless` instead of the old `mcp_ollama_model`, and the earlier `mcp_enabled` field is likewise gone), three cloud-config-file tests (write, empty-key-keeps-existing, missing-required-field warns without writing) — all via `tmp_path` + `unittest.mock.patch("garmin_config.MCP_LLM_CONFIG_FILE", ...)`, never touching the real `~/.garmin_mcp_llm_config.json`. v1.7.0.2 added four more — checkbox enables/dims the "Extra allowed hosts" field, live preview reflects the parsed host list, preview shows the disabled message when unchecked, `get_mcp_settings()` includes both new keys — plus extended the existing settings-dict-equality tests with the same two keys. `_mcp_save_server_config()` (v1.7 Teilbauauftrag f, mirrors into `MCP_SERVER_CONFIG_FILE`) and `_mcp_start_server()`/`_resolve_mcp_server_launch_command()`/`_mcp_server_is_running()` (v1.7 Teilbauauftrag g, the Start button's launch/liveness logic) not yet covered by dedicated tests — flagged for a follow-up session; verified manually via real T1/T2/T3.3 builds instead (see NOTES_v1.7_teilg.md).
- `TestGarminAppBase` (4) — app instantiation, all panels created, log widget write, timer fields in collect_settings; since v1.7.9.9 also that saving and closing keep every setting
- `TestNoLiveFetchAfterAStop` (v1.7.9.9) — a stopped sync is not followed by a live fetch, a finished one is
- `TestDialogContextCheck` (11, v1.7.2.3) — `ContextCheckResultDialog`/`ContextCoordinateFixDialog`: Fix button disabled/enabled by `bad_coordinates` presence, `get_fixes()` with a parsed Maps link vs. per-finding "expected" coordinates. Same "call internal methods directly, never `.exec()`" pattern as `TestPasswordConfirmDialog` — no automated way to drive a real modal event loop in this environment.

Run after any change to: `app/panel_*.py`, `garmin_app_base.py` (Qt version). Built panel-by-panel alongside the v1.5.4 migration. No network, no GUI, no build required.

`clients/ollama_client.py` is covered separately in `test_app_logic.py`
(Section 21, v1.6.7 Teil B) — pure HTTP-wrapper functions, no Qt/threading
involved, mocked via `unittest.mock.patch("requests.get"/"requests.post")`.
Full depth (all typed-exception paths) rather than smoke-level, since the
functions are cheap to exercise exhaustively and have no thread-timing risk.Tests `app/garmin_app_settings.py` (settings persistence, keyring helpers, OSError handling), `app/garmin_app_controller.py` (build_env_dict, timer functions, check_integrity), `garmin_app_base.py` (hook implementation, delegation), `garmin_app.py` and `garmin_app_standalone.py` (script path resolution in dev and frozen mode, hook overrides), `app/panel_timer.py` (timer_run_bulk_recheck functional test). Includes v1.4.2 regression check for frozen path resolution. Section 14: `_timer_run_bulk_recheck` tested against `PanelTimerMixin` directly (v1.5.3). Section 15: AST-test verifies tkinter/Qt-freedom of app/garmin_app_settings.py and app/garmin_app_controller.py.

Run after any change to: `garmin_app_base.py`, `garmin_app.py`, `garmin_app_standalone.py` (module-level functions only). Not part of the automated pre-build gate — run manually.

### `tests/test_build_output.py` — Build output validation

```bash
python tests/test_build_output.py
```

Check totals tracked in `docs/METRICS.md` (not restated here to avoid drift — this count has scaled with `REQUIRED_DATA_FILES` and `SHARED_SCRIPTS` across many versions and a hardcoded figure here has previously gone stale). 8 sections. Sections 1–2 always run (no build required): `build_manifest` consistency + source integrity. Sections 3–8 run after a completed build: Target 2 EXE + `scripts/` structure + `py_compile` syntax check + ZIP contents; Target 3 EXE + ZIP; embed path reconstruction for Standalone (`--add-data` destination paths verified against manifest). `build_manifest` is imported from `compiler/`. `REQUIRED_DATA_FILES` is a list of `(subdir, filename)` tuples (v1.6.0.4.4+) — generic across both build targets, not hardcoded to `garmin/`. The total scales with the number of entries in `REQUIRED_DATA_FILES` (sections 1, 2, 4, 8) and with `SHARED_SCRIPTS` (sections 1, 2, 4, 8 — one check per listed script/package-init).

Run after: called automatically by `build_all.py` as post-build step. Can also be run standalone to verify source integrity without a build.

### `tests/test_static.py` — ruff + bandit linting (v1.6.0 / v1.6.0.4.9.2+)


```bash
python compiler/build_all.py
# Pre-build:  run_tests.ps1 (all suites, one list; aborts on its exit code)
# Build:      Target 2 → Target 3 (variant A), then variant B from a copy; check of the 8 release files
# Post-build: test_build_output → test_app_logic → run_cve_check (report only, never aborts)
```

`test_app_logic.py` runs automatically as the final post-build step in `build_all.py`, after `test_build_output.py`. Can also be run standalone after changes to the entry point files.

Since v1.7.9.5 `test_static.py` section 7c fails when a Personal schema constant is assigned outside `garmin_personal_writer.py` and `garmin_health_map.py` (one owner, one checked copy).

Since v1.7.9.7 `test_static.py` section 7 also holds the rules of variant B: 7g (the file lock: exactly three callers — the Personal run, the commit of the Force-Refetch and, on a file of its own, the cache sync `clients/mcp_update`; the Personal file name only in `garmin_config` and the writer), 7h (`app/key_status.py` only reads), 7i (`GARMIN_OUTPUT_DIR` is set in-process only at the known places, new code calls `app/archive_env.apply_base_dir`; since v1.7.9.9 a dict passed to `apply_env` counts too), 7j (`tests/conftest.py` redirects the home first), 7k and 7l (the key mask gets every action passed in; the key module and the API only lazily in the wiring, loaded by the settings panel only in variant B), 7m (the entry point and the session log: allowed imports, no key path, one session log, the exit code only from the result), 7n (the B path of `app/outputs/sync.py` starts only the Personal entry), 7o (`scheduler/daily_update.py` in variant B: no e-mail, no password, no gap detection, no version check, no key path), 7q and 7r (the Force-Refetch flow and its app flow). Since v1.7.9.9.1 also 7s (the CVE report finds every whitelisted package under each spelling, `--strict`, no workflow swallows a failed step) and 7t (every action pinned to a commit; in `build-release.yml` only the job `publish` may write, the build gets no token, and the files are loaded outside the checkout). Both skip their workflow checks where there is no `.github` folder.

Since v1.7.9.6 `test_static.py` also holds the Personal Force-Refetch: section 5j2 (`garmin_writer.day_winners` only reads), 7d (only the Personal Force-Refetch modules name `force_write_day` and `restore_personal_day_file` or call `write_day` / `import_day_file` with `force=`), 7e (`garmin_force_refetch` takes the Personal writer only inside its Personal functions and builds no path into the silo) and 7f (`garmin_personal_force` imports a fixed set of modules and writes only through the owners).

### Mutation testing (v1.7.6.12)

How the tests are checked for blind spots (small deliberate changes in the code that the tests have to notice), the rounds that were run, and the list of changes known to be harmless (equivalent mutants) are in `MAINTENANCE_MUTATION.md`. The tools live outside the repository; a round changes tests only, never behaviour.

---

## Package structure

All source folders are Python packages with `__init__.py`:
- `garmin/` — Garmin pipeline
- `context/` — external API collect pipeline
- `diary/` — the diary (v1.7.8, removable): typed by hand, own data folder `diary_data/`; relative imports inside the package, not connected to `maps/`
- `maps/` — data brokers
- `dashboards/` — dashboard specialists (v1.4+)
- `layouts/` — format renderers (v1.4+)
- `app/` — GUI logic layer (v1.5.2+): settings, controller, panel Mixins (v1.5.3+)
- `clients/` — external tool/service clients (v1.6.6): no data silo, no
  Sole-Write-Authority, distinct from `garmin/`'s pipeline scope. Flat
  imports like `garmin/`/`app/`, not registered as a `sys.modules` package
  (no relative imports inside `clients/`). Started with two residents in
  v1.6.6 and grew steadily through v1.7–v1.7.2 (MCP server/client plumbing,
  Cloud LLM connectors, tool-calling, chat-session/credential storage) — full
  current list and one-line purpose per file is the Module reference table
  in `docs/REFERENCE_GLOBAL.md`, not restated here to avoid drift. Two
  residents carry import handling notable enough to call out here:
  `ollama_client.py` (v1.6.6, HTTP client, no state, no own `sys.path`
  handling — reached only via `app/panel_chat.py`'s
  `frozen_paths.add_to_path()` lazy import) and `mcp_server.py` (v1.7
  Teilbauauftrag b, standalone streamable-http server process since
  v1.7.0.1 — stdio originally, see `docs/CHANGELOG.md`), own `sys.path`
  root anchor analogous to `scheduler/daily_update.py` since it is never
  launched from a running GUI process)

**Import pattern:**
- Entry points (`garmin_app.py`, `tests/`) use `sys.path.insert` to reach `garmin/`
- Within packages, use relative imports (`from . import module`)
- `maps/` and `context/` modules that need `garmin_config` use `sys.path.insert` to bridge to `garmin/`
- `clients/ollama_client.py` has no such bridge need — no dependency on
  `garmin_config` (v1.6.6). `clients/mcp_server.py` is the exception since
  v1.7 Teilbauauftrag (c): it originally read `garmin_config.MCP_ENABLED`/
  `MCP_LLM_BACKEND`/`MCP_LLM_CONFIG_FILE` (the first constant later
  removed in Teil g, see below), so it bridges to `garmin/` the same way
  `maps/`/`context/` do — see Module path resolution below.

---

## Module path resolution

| Location | sys.path setup |
|---|---|
| `garmin_app.py` — Dev | all subfolders inserted: `garmin/`, `maps/`, `dashboards/`, `layouts/`, `context/`, `app/`, `clients/` (v1.6.6) |
| `scheduler/daily_update.py` — Dev/T2 | sys.path root anchor at top (before `from version import`); subfolder loop from `parent.parent` incl. `app/`, `exports`, `clients` (v1.7.4 — `clients` added Baustein 12 for `mcp_sql`/`mcp_update` imports, `exports` added Baustein 7 for `_run_export()`; superseded the earlier "GUI-only, Chat tab" exclusion reasoning from v1.6.6); `context` additionally registered as `types.ModuleType` in `sys.modules` |
| `daily_update.exe` — T3.2 frozen | `scripts/` + `scripts/garmin/` + `scripts/app/` in `sys.path`; all package subdirs (`dashboards/`, `layouts/`, `maps/`, `context/`, `exports/`, `clients/`) registered in `sys.modules` **and** added to `sys.path` — required for flat imports (`import dash_runner`). `exports/`/`clients/` added v1.7.4, same reasoning as the Dev/T2 row above |
| `garmin_app.py` — T2 frozen | same subfolders from `scripts/` next to EXE, incl. `clients/` (v1.6.6) |
| `garmin_app_standalone.py` — Dev | same subfolder loop (incl. `app/`, `clients/`) |
| `garmin_app_standalone.py` — T3 frozen | `garmin/` via `sys.path.insert` in `_register_embedded_packages()`; `clients/` the same way, flat `sys.path.insert` alongside `garmin_dir`/`app_dir` (v1.6.6) — not the `sys.modules` package-registration loop used by `context/`/`maps/`/`dashboards/`/`layouts/`; others via package registration |
| `tests/gla_testenv.py` (imported by all Garmin test files, `test_local.py` included) | `sys.path.insert(0, .../garmin)` |
| `tests/test_local_context.py` | `sys.path.insert(0, .../garmin)` + `sys.path.insert(0, root)` |
| `maps/garmin_health_map.py` | `sys.path.insert(0, .../garmin)` — bridge between packages |
| `context/` plugins | `sys.path.insert(0, .../garmin)` — for `garmin_config` |
| `clients/mcp_process.py` | `sys.path.insert(0, .../garmin)` — same one-line pattern as `maps/garmin_health_map.py` above, for `garmin_config` (`MCP_HTTP_PORT` default). Added post-Baustein-23 (garmin_collector-3_experiment) — previously had none; its two importers' lazy loaders (`app/panel_chat.py`/`app/panel_mcp.py`'s own `_load_mcp_process()`) only ever add `"clients"`, never `"garmin"`, so the import silently relied on `garmin/` already being on `sys.path` from `garmin_app_base.py`'s own app-wide startup instead |
| `app/panel_chat.py` | `frozen_paths.add_to_path(root, "clients")` inside a lazy import helper — not at module top-level, so `panel_chat.py` stays importable before `sys.path` is fully wired up (v1.6.6) |
| `app/popups/export_data.py`, `app/outputs/export_auto.py` | `frozen_paths.add_to_path(root, "exports", "maps")` inside the function body (not module top-level) — same lazy-import pattern as `app/panel_chat.py`'s `clients/` loader. (v1.7.4) |
| `app/popups/export_scan.py` | `frozen_paths.add_to_path(root, "garmin")` inside `_load_scanner()`, `_load_fit_scan()` and `_load_day_reader()` (not at module top-level) — the same lazy-import pattern (v1.7.7) |
| All modules inside `garmin/` | None — `sys.path.insert` removed in v1.4 |
| `clients/ollama_client.py` | None — flat, no internal relative imports, no `garmin_config` dependency (v1.6.6) |
| `clients/magnitude_client.py` | None — same as `ollama_client.py` (v1.7.9.13) |
| `clients/mcp_server.py` | `_SRC_ROOT` (`src/`, for `from maps import mcp_map`) **and** `_SRC_ROOT/garmin` (for the flat `import garmin_config` — same bridge need as `maps/`/`context/` modules, added v1.7 Teilbauauftrag c). Not `frozen_paths.add_to_path()` — that helper is GUI-context-bound, this is a standalone subprocess. Frozen case (`_register_embedded_packages()`) additionally registers `scripts/clients` (v1.7 Teilbauauftrag f) — `main()` imports `clients/mcp_server_gui.py` (`from mcp_server_gui import run_gui`, unchanged name in v1.7.0.1, called by default unless `garmin_config.MCP_HEADLESS` is set), which resolves for free under T1/Dev via Python's automatic `sys.path[0] = script directory`, but needed an explicit entry once frozen (T3.3), same reasoning as the `garmin_dir` entry beside it. |

⚠ When adding a new subfolder: add it to the `sys.path` loop in both entry points **and** to `_register_embedded_packages()` in `garmin_app_standalone.py`. Worked example: `clients/` (v1.6.6) — added to both entry points' loops, added as a flat `sys.path.insert` in `_register_embedded_packages()`, deliberately **not** added to `garmin_app.py::script_path()` (never subprocess-launched). (`scheduler/daily_update.py` originally followed the same "no headless use case" reasoning but gained `clients/`/`exports/` in v1.7.4 — see the Module path resolution table above.)

---

## script_path() resolution (EXE targets)

- **Target 2 frozen:** iterates `scripts/garmin/`, `scripts/maps/`, `scripts/dashboards/`, `scripts/layouts/`, `scripts/context/` — returns first match, fallback `scripts/name`
- **Target 3 frozen:** iterates `scripts/garmin/`, `scripts/maps/`, `scripts/dashboards/`, `scripts/layouts/`, `scripts/context/` — returns first match, fallback `scripts/name`
- **Dev (both):** iterates same subfolder list relative to `Path(__file__).parent`, fallback `script_dir() / name`

Note: `export/` was removed from all iteration lists in v1.5.9 — the subfolder is no longer used.
Note: Dashboard build (`dash_runner`) runs in-process — no `script_path()` involved. `dash_runner.py` is loaded via `importlib` directly from `dashboards/`.

⚠ When adding a new subfolder: add it to the iteration list in `script_path()` in **both** `garmin_app.py` and `garmin_app_standalone.py`.

---

## Session workflow

### Task workflow — three mandatory steps

Every new task follows this sequence. No step is skipped.
No build order without prior analysis. No analysis without prior scope assessment.

```
Step 1 — Assess idea       → clarify scope, name risks, make decision
Step 2 — Analysis order    → research / review / pre-clarification
Step 3 — Build order       → implementation with complete specs
```

The full prompt patterns for each step are in `WORKFLOW_TEMPLATE.md`.

**Emergency brake:** If the data flow is no longer traceable or a dependency
is missing mid-implementation:

```
Stop — check [what seems off]
```

Two words. No further context needed. Resets the session to the last confirmed state.

---

### Pre-build gate — DEPS scan + scope snapshot (mandatory)

No build order without both of the following in hand:


Create `NOTES_vX_Y_Z.md` at session start. Update after every delivery. Three blocks:

```markdown
## ✅ Done
## ❌ Not done (with reason)
## 🔒 Decisions & rationale
```

### Before every implementation — cross-dependency check

> **"Which modules, dialogs, or documentation sections implicitly assume the old behaviour — and which will be affected by the new behaviour?"**

- What assumes the *old* behaviour? → breaks silently
- What is affected by the *new* behaviour? → must be explicitly updated
- For every new behaviour: **"Which other threads access the same resource?"**

These four questions map to universal engineering invariants:

| Question | Maps to | GLA implementation |
|---|---|---|
| Where does state live? | Ownership & truth | Sole-Write-Authority — `garmin_writer.py` owns raw/ + summary/, `garmin_quality.py` owns quality_log.json, `context_writer.py` owns context_data/. No overlap. |
| Where does feedback live? | Observability | `quality_log.json` + DEBUG logging through all pipeline layers |
| What breaks if I delete this? | Coupling & fragility | Cross-dependency check before every build — mandatory, not optional |
| When does timing work? | Async & ordering | Thread-lock check for every shared resource access — explicit question in pre-build checklist |

### Sibling-Sweep — mandatory when hardening (M-2)

When a fix introduces or completes a hardening pattern (log.warning on silent
pass, typed exception, read-guard, conservative return value), ask before
writing the first anchor:

> "Which sibling modules have the same structure but not yet this pattern?"

Sibling = same reader type, same error handler shape, same ownership class.
If found → extend SCAN_TARGETS to cover siblings. Fix all in the same pass,
not in a follow-up session.

Evidence: Dependency Audit v1.6.0.4.8 — 4 of 6 findings were good patterns
applied in one place but missing from siblings (M-2 dominant signal).
Concrete case: garmin_map._read_raw_pct was not named in the audit finding
but discovered during file read — Sibling-Sweep caught it.

### During every implementation — dependency transparency (mandatory)

List all new or changed dependencies explicitly:
- **New imports** — which module imports what for the first time?
- **Changed return values** — type, structure, fields
- **Shifted responsibilities** — does a module suddenly write where it didn't before?
- **Changed call sites** — has the interface changed, who calls it?

### Closing checklist

**Code:**
- [ ] All new modules in `build_manifest.py` (`SHARED_SCRIPTS`)?
- [ ] All new modules in README script table?
- [ ] All new modules in REFERENCE_GLOBAL (project structure + App constants)?
- [ ] `APP_VERSION` updated in `version.py`?
- [ ] All new modules in MAINTENANCE_GLOBAL (test suite description)?

**Documentation:**
- [ ] All new ENV variables in REFERENCE_GLOBAL?
- [ ] All changed function signatures in relevant REFERENCE file?
- [ ] Test count updated in MAINTENANCE_GLOBAL + ROADMAP?
- [ ] Stale "planned for vX.Y.Z" references removed?
- [ ] GUI text in README_APP current?
- [ ] Version number in README updated?

**Doc automation (after tests are green):**
- [ ] `tools/generate_metrics.py` run — `docs/METRICS.md` current (test counts, module count, version)?
- [ ] `tools/doc_guard.py` run — `docs/DOC_DRIFT_REPORT.md` reviewed, every finding triaged (real gap vs. intentional architecture/scope exception)?
- [ ] `docs/DOC_DRIFT_REPORT.md` stays local — not committed to the repo

### Documentation closure order

CHANGELOG → ROADMAP → REFERENCE_GLOBAL → REFERENCE_GARMIN → REFERENCE_CONTEXT →
MAINTENANCE_GLOBAL → MAINTENANCE_GARMIN → MAINTENANCE_CONTEXT →
Doc automation (generate_metrics.py + doc_guard.py) →
README → README_APP → WORKFLOW_TEMPLATE (if process changed) →
START_PROMPT for next session

---

---

## AI Collaboration Workflow

This section documents how Garmin Local Archive was built and how the AI collaboration
is structured. It is intended for contributors and anyone who wants to understand the
development process — not just the code.

### Philosophy

Architecture is the developer's job. Implementation is the AI's job.

The developer defines what goes in, what comes out, what happens where — like designing
a material flow system. The AI translates that logic into code. Architectural mistakes
are always the developer's responsibility, regardless of who wrote the code.

This separation only works if the AI is kept on a short leash. Every session follows
the same structure: assess first, decide second, build third. Never the other way around.

### The three-document system

Every session loads three documents before any work begins:

| Document | Purpose |
|---|---|
| `START_PROMPT_base.md` | Stable project context — architecture, invariants, rules |
| `Session_Prompt_vX.Y.Z.md` | Version-specific scope and task list |
| `WORKFLOW_TEMPLATE.md` | Prompt patterns for assess / analyze / build |

Claude reads these before touching any code. Rules tell it how to work. Docs tell it
what exists. Both are required — neither replaces the other.

### Task workflow — assess → analyze → build

Every change follows three mandatory steps. No step is skipped.

NEU:
```markdown
**Step 1 — Assess**
```
Assess — [Title]
Bewerten — [Title]
Idea: [What should be built / changed]
Motivation: [Why]
Only assess, do not implement yet.
To clarify:

Does this fit the current scope or belong in a later version?
Which modules / files would be affected?
Are there dependencies or risks to clarify first?


**Step 2 — Analyze** (only when Step 1 recommends it)
Analyse — [Module / API / Feature]
Only review, do not change anything.
Scope: [Which files / areas to check]

NEU:
```markdown
**Step 3 — Build** (only after explicit confirmation from Step 1 or 2)
```
Build — [What is being built]
Bauauftrag — [What is being built]
Read project context: [list of files to read first]
TASK
[New files to create]
[Existing files to change]
SPECS
[Complete technical details — no assumptions]
RULES

Do not touch anything outside the stated scope
Assess first if an architecture decision is open
Cross-dependency check before delivery


### Emergency brake

If the data flow is no longer traceable or a dependency is missing mid-implementation:
Stop — check [what seems off]

Two words. No further context needed. Resets the session to the last confirmed state.
Used over 200 times across the project's development history.

### Multi-LLM review

Architecture decisions are reviewed across multiple models:

- **Claude** — primary implementation partner, reality-check
- **Gemini** — generative exploration, first-pass critique
- **ChatGPT / Copilot / Le Chat** — additional review passes

The intersection of findings across models is treated as signal. One model flagging
something is noise. Three models flagging the same thing is a real issue.

Tests are written by one model and reviewed by another without project context.
Regressions introduced by later model iterations are caught by the static test suite.

### Closing prompt — 11-step checklist

Every session ends with a defined documentation closure. The full checklist is in
`FINAL_DOKU_PROMPT.md`. In short:

1. `version.py` — update APP_VERSION
2. `CHANGELOG.md` — new entry at top
3. `ROADMAP.md` — mark released, add new notes
4. `build_manifest.py` — new / removed modules
5. `REFERENCE_*.md` — updated signatures, paths, invariants
6. `MAINTENANCE_*.md` — updated test counts, ownership
7. `README.md` — user-visible changes
8. `README_APP.md` — GUI changes, version number
9. Run all test suites — all green before closing
10. `NOTES_vX.Y.Z.md` — finalize decisions and rationale
11. `START_PROMPT` for next version

Docs are updated to current state, not extended. Stale entries do not survive session close.

### Key metrics (as of v1.5.x)

- Started: March 17, 2026
- Sessions: ~200+
- Scope-brake interventions ("Stop — check"): 200+
- Ratio of planning / architecture to implementation: approximately 1:1
- Test suite: 850+ checks across 4 suites
- Build targets: 3 (dev / standard EXE / standalone EXE)

### Further reading

| Document | Location |
|---|---|
| Base context and invariants | `docs/START_PROMPT_base.md` |
| Prompt patterns | `docs/WORKFLOW_TEMPLATE.md` |
| Session closing checklist | `docs/FINAL_DOKU_PROMPT.md` |
| Version-specific session notes | `docs/NOTES_vX_Y_Z.md` |
| Pre-build tooling (scan, dependency map, scope snapshot) | [`GLA-NeedfulThings`](https://github.com/Wewoc/GLA-NeedfulThings) — `scanner/`, `build_dep_map/`, `scope_snapshot/` |

---

## Common issues

### Pylance / VS Code import warning

The `garminconnect` import warning is cosmetic. Click the interpreter selector (bottom right in VS Code) and match it to `where python` in the terminal.

### Data folder

`BASE_DIR/garmin_data/` and `BASE_DIR/context_data/` are never touched automatically — delete manually if no longer needed.

### Standalone EXE startup fails

Check that all modules in `build_manifest.py` `SHARED_SCRIPTS` are present in their correct subfolders. Run `validate_scripts()` manually via `python build.py` to get a clear error message.

### Archive Status shows `—` in EXE (T2 or T3)

Symptom: GUI shows `Days: —`, `high —` etc. after startup. No error in log.

Root cause: `_refresh_archive_info()` catches all exceptions silently (`except Exception: return`). Any `ImportError` on `garmin_quality` or a wrong `base_dir` path disappears without trace.

Checklist:
1. **T2:** Is `scripts/garmin/garmin_quality.py` present next to the EXE?
2. **T3:** Does `_register_embedded_packages()` insert `garmin/` into `sys.path`?
3. **Both:** Does the Data folder in Settings point to the correct path (must contain `garmin_data/log/quality_log.json`)?

To surface the actual error temporarily, change `_refresh_archive_info()`:
```python
except Exception as e:
    self._log(f"[DIAG] _refresh_archive_info: {e}")
    return
```
Remove the `[DIAG]` line after diagnosis.
