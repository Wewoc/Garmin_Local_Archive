# Garmin Local Archive — Global Reference

Shared environment variables, constants, file paths, and project structure.
Consult this alongside `REFERENCE_GARMIN.md` and `REFERENCE_CONTEXT.md`.

---

## Environment variables

All configuration is passed between the GUI and scripts via `os.environ`. The GUI builds them via `build_env_dict()` in `app/garmin_app_controller.py` (delegated from `GarminAppBase._build_env_dict()`) — Target 1+2 passes the result to `Popen`, Target 3 applies it with `garmin_app_controller.apply_env()`: write to `os.environ`, reload `garmin_config`, put everything back if a value cannot be used or after the run (v1.7.9.9). The daily run reloads `garmin_config` too (`_reload_config()`). An empty days or pause field means the default. Scripts read them exclusively via `garmin_config.py` — no script reads `os.environ` directly.

| Variable | Type | Default | Purpose |
|---|---|---|---|
| `GARMIN_OUTPUT_DIR` | str | `~/local_archive` | Root data folder — `garmin_data/`, `context_data/`, `local_config.csv` live here |
| `GARMIN_EMAIL` | str | `"your@email.com"` | Garmin Connect login email |
| `GARMIN_PASSWORD` | str | `"yourpassword"` | Garmin Connect password — never written to disk |
| `GARMIN_SYNC_MODE` | str | `"recent"` | Sync mode: `"recent"`, `"range"`, or `"auto"` |
| `GARMIN_DAYS_BACK` | int | `90` | Days to check in `"recent"` mode. The daily run passes the days of the settings, but at least the whole gap (`_days_back()`, v1.7.9.9) |
| `GARMIN_SYNC_START` | str | `"2024-01-01"` | Start date for `"range"` mode (`YYYY-MM-DD`) |
| `GARMIN_SYNC_END` | str | `"2024-12-31"` | End date for `"range"` mode (`YYYY-MM-DD`) |
| `GARMIN_SYNC_FALLBACK` | str/None | `None` | Manual start date fallback for `"auto"` mode |
| `GARMIN_REQUEST_DELAY_MIN` | float | `5.0` | Minimum seconds between Garmin API calls |
| `GARMIN_REQUEST_DELAY_MAX` | float | `20.0` | Maximum seconds between Garmin API calls |
| `GARMIN_REFRESH_FAILED` | str | `"0"` | `"1"` = re-fetch days with an open `recheck` flag (the day is `failed`, or inside the retry window; v1.7.9.1); days that reached the give-up limit (`empty_answers` ≥ `EMPTY_ANSWER_LIMIT`, v1.7.9.0) are not fetched |
| `GARMIN_SESSION_LOG_PREFIX` | str | `"garmin"` | Prefix for session log filenames: `garmin`, `garmin_background`, `garmin_daily` (daily run, variant A, v1.7.9.9), `daily` (daily run, variant B); only `garmin*` files fall under the 30-file limit of the collector |
| `GARMIN_SYNC_DATES` | str | `""` | Comma-separated specific dates to fetch — overrides `GARMIN_SYNC_MODE`; skips the give-up filter of the daily run (v1.7.9.0), the days still count and reset |
| `GARMIN_LOG_LEVEL` | str | `"INFO"` | GUI log display level: `"INFO"` or `"DEBUG"` |
| `GARMIN_MAX_DAYS_PER_SESSION` | int | `30` | Max days fetched per sync run. `0` = unlimited |
| `GARMIN_INTRADAY_RETRY_WINDOW_DAYS` | int | `130` | Retry window in days (default 180 up to v1.7.9.0): a `standard` day with `prev_high=True` is eligible for recheck while it is younger than the window; a bulk day and a `recheck` flag count while the day is not older than the window (`recheck_is_open()`). `app/garmin_app_controller.py` reads the same variable (v1.7.9.1) |
| `GARMIN_DATE_FROM` | str | 30 days back | Start date for dashboard build (`YYYY-MM-DD`) — fallback if GUI field empty |
| `GARMIN_DATE_TO` | str | today | End date for dashboard build (`YYYY-MM-DD`) — fallback if GUI field empty |
| `GARMIN_PROFILE_AGE` | str | `"35"` | User age for reference range calculation |
| `GARMIN_PROFILE_SEX` | str | `"male"` | User sex: `"male"` / `"female"` |
| `GARMIN_CONTEXT_LAT` | float | `0.0` | Default latitude for context API collect — set via GUI |
| `GARMIN_CONTEXT_LON` | float | `0.0` | Default longitude for context API collect — set via GUI |
| `PYTHONUTF8` | str | `"1"` | Forces UTF-8 mode — prevents encoding issues on Windows |
| `GARMIN_IMPORT_PATH` | str | `""` | Path to Garmin export ZIP or folder — triggers import mode (`garmin_collector._run_bulk_import()`) |
| `GARMIN_BULK_PHASES` | str | *(unset)* | Phases of the import: comma list of `json` (daily values into `bulk/aggregates`, v1.7.6.1) / `intraday` (heart-rate series into `bulk/raw`); unset or blank = `json` only (v1.7.6) — removed with `os.environ.pop()` when read |
| `GARMIN_BULK_DRYRUN` | str | *(unset)* | `"1"` = preview of the chosen phases, nothing is written, not even folders (v1.7.6; both phases since v1.7.6.1, before only the intraday phase had one) — removed with `os.environ.pop()` when read |
| `GARMIN_SOURCE_BACKFILL` | str | `"0"` | `"1"` = run source backfill in `main()` step 5c — set by timer `source_backfill` mode only |
| `GARMIN_SCHEMA_MIGRATE` | str | `"0"` | `"1"` = rewrite outdated summary files in `main()` step 3c — set by `sync.run_collector()` after the popup was confirmed, or (v1.7.6.4) by `scheduler/daily_update.py` step 7b in its own process after a checked safety copy, only with the setting `daily_update_auto_migrate`; the daily update removes it after the sync, the collector reads it with `get` |
| `GARMIN_RESTING_HR_REPAIR` | str | `"0"` | `"1"` = run the resting-HR repair in `main()` step 3e (v1.7.5.7, removable) — set by `sync.run_collector()` after the popup was confirmed; removed with `os.environ.pop()` as soon as `main()` reads it, so it never survives into a later run in the same process (T3) |
| `GARMIN_DEVICE_REPAIR` | str | `"0"` | `"1"` = run the device repair in `main()` step 3h (v1.7.6.9, removable) — set by `sync.run_collector()` after the popup was confirmed; removed with `os.environ.pop()` as soon as `main()` reads it, so it never survives into a later run in the same process (T3) |
| `GARMIN_PREDICTION_CATCHUP` | str | `"0"` | `"1"` = run the prediction catch-up in `main()` step 5f (v1.7.6.11.2, removable) — set by `sync.run_collector()` after the popup was confirmed; read and removed with `os.environ.pop()` in step 3j, before the login, so it never survives into a later run in the same process (T3), not even after a failed login |
| `GARMIN_PREDICTION_REPAIR` | str | `"0"` | `"1"` = run the prediction repair in `main()` step 3i (v1.7.6.10, removable) — set by `sync.run_collector()` after the popup was confirmed; removed with `os.environ.pop()` as soon as `main()` reads it, so it never survives into a later run in the same process (T3) |
| `GARMIN_BODY_BATTERY_REPAIR` | str | `"0"` | `"1"` = run the Body Battery repair in `main()` step 3i-2 (v1.7.9.7, removable) — set by `sync.run_collector()` after the popup was confirmed; removed with `os.environ.pop()` as soon as `main()` reads it |
| `GARMIN_TRACK_MIGRATION` | str | `"0"` | `"1"` = run the migration of the mixed archive in `main()` step 3b2 (v1.7.6.3, removable); `"preview"` = only the preview, ends the run before the login — set by `sync.run_collector()` after the popup; removed with `os.environ.pop()` as soon as `main()` reads it (T3) |
| `GARMIN_BULK_REBUILD` | str | `"0"` | `"1"` = build the daily values in `bulk/aggregates` again from the kept originals in `bulk/source` in `main()` step 3b3 (v1.7.6.5, removable); `"preview"` = only the preview, ends the run before the login — set by `sync.run_collector()` after the popup "Rebuild" / "Preview only"; removed with `os.environ.pop()` as soon as `main()` reads it (T3). Not set by `scheduler/daily_update.py` |
| `GARMIN_CAPABILITY_SCAN` | str | `"0"` | `"1"` = delegated entry point (`main()` step 0b) — probes the 19 optional health-endpoint candidates instead of running the regular sync. Own login, `sys.exit()` on completion (v1.6.8) |
| `GARMIN_CAPABILITY_WINDOW_DAYS` | str | `"7"` | Scan window for `GARMIN_CAPABILITY_SCAN=1` — days to probe per candidate (v1.6.8) |
| `GARMIN_MCP_LLM_BACKEND` | str | *(unset)* | `"ollama"`/`"magnitude"`/`"cloud"` overrides `MCP_SERVER_CONFIG_FILE`'s `mcp_llm_backend` if set — ENV always wins, falls back to the config file, then to `"ollama"` (v1.7 Teilbauauftrag c, file fallback added Teilbauauftrag f). Not validated in `garmin_config.py`. |

---

## Code constants (`garmin_config.py`)

All modules import via `import garmin_config as cfg`.

### Paths

| Constant | Value | Purpose |
|---|---|---|
| `BASE_DIR` | `~/local_archive` | Root data folder — ENV: `GARMIN_OUTPUT_DIR` |
| `GARMIN_DIR` | `BASE_DIR/garmin_data` | Garmin-specific data root |
| `RAW_DIR` | `GARMIN_DIR/raw` | Raw daily JSON files |
| `SUMMARY_DIR` | `GARMIN_DIR/summary` | Compact daily summary files |
| `LOG_DIR` | `GARMIN_DIR/log` | Session logs, quality log, token, the encrypted Personal API key (`personal_key.enc`, sole owner `garmin_personal_key.py`, v1.7.9.2) |
| `LOG_RECENT_DIR` | `LOG_DIR/recent` | Rolling session logs (max 30) |
| `LOG_FAIL_DIR` | `LOG_DIR/fail` | Error session logs (kept permanently) |
| `LOG_DAILY_DIR` | `LOG_DIR/daily` | Rolling daily-sync session logs (v1.6.9.1 — added for `metadata_map.py`, path itself pre-existing since `daily_update.py`'s own `_start_daily_log()`) |
| `QUALITY_LOG_FILE` | `LOG_DIR/quality_log.json` | Quality register |
| `DEVICE_TABLE_FILE` | `LOG_DIR/device_table.json` | Device table — written by `garmin_quality` after each sync |
| `DATAFORMAT_FILE` | `garmin/garmin_dataformat.json` | Schema for garmin_validator |
| `REQUIRED_DATA_FILES` *(build_manifest.py)* | `[("garmin", "garmin_dataformat.json"), ("layouts", "plotly.min.js")]` | List of `(subdir, filename)` tuples — data files bundled alongside scripts for T2/T3, resolved relative to the given subdir (not hardcoded to `garmin/`, v1.6.0.4.4+) |
| `PLOTLY_VERSION` / `PLOTLY_SHA256` *(dash_layout_html.py)* | `"2.27.0"` / pinned SHA-256 | Fixed Plotly.js version — update both together when upgrading. Verified by `build_all.py.ensure_plotly_bundle()` before every build; upstream releases monitored via `check_deps.py` (`plotly/plotly.js`) (v1.6.0.4.4+) |
| `OLLAMA_MODEL` / `OLLAMA_URL` *(check_cve_whitelist.py)* | `"phi4:14b"` / `"http://localhost:11434/api/generate"` | Ollama model + endpoint for `unsure`-classification of CVE whitelist findings — only called when a package is in the whitelist but no direct function-name match exists (v1.6.0.4.4+) |
| `SOURCE_DIR` | `GARMIN_DIR/source` | Source archive — unmodified API responses (sole owner: `garmin_source_writer.py`) |
| `SOURCE_API_LOG` | `LOG_DIR/source_api_log.json` | Per-day fetch metadata: validator status, endpoints, byte size |
| `SOURCE_BACKUP_DIR` | `BACKUP_DIR/source` | Source backup — sole owner: `garmin_backup_source.py` (v1.6.0.4) |
| `BULK_BACKUP_DIR` | `BACKUP_DIR/bulk` | Backup of the bulk store — sole owner: `garmin_backup_bulk.py` (v1.7.6.2). `BULK_RAW_BACKUP_DIR` (`bulk/raw`: month folders, `bulk_raw_backup_YYYY-MM.zip`), `BULK_AGG_BACKUP_DIR` (`bulk/aggregates`: the same, `bulk_aggregates_backup_YYYY-MM.zip`), `BULK_SOURCE_BACKUP_DIR` (`bulk/source`: one `<xx>.zip` per hash prefix) |
| `PERSONAL_BACKUP_DIR` | `BACKUP_DIR/personal` | Backup of the Personal store — sole owner: `garmin_backup_personal.py` (v1.7.9.5). `PERSONAL_RAW_BACKUP_DIR` (`personal/raw`) and `PERSONAL_SOURCE_BACKUP_DIR` (`personal/source`): month folders and `personal_raw_backup_YYYY-MM.zip` / `personal_source_backup_YYYY-MM.zip`; the counter file `personal_empty_answers.json` as one single copy in `PERSONAL_BACKUP_DIR` itself |
| `MIGRATION_BACKUP_DIR` | `BACKUP_DIR/migration` | Safety copies of the migration of the mixed archive, `migration_YYYY-MM-DD_HHMMSS.zip` — sole owner: `garmin_migration_snapshot.py` (v1.7.6.3, removable); not mirrored, not deleted by the app |
| `LIVE_DIR` | `GARMIN_DIR/live` | Live Tracking snapshot dir — sole owner: `garmin_live_fetch.py` (v1.6.5) |
| `LIVE_FILE` | `LIVE_DIR/live.json` | Single-file snapshot of the current day — no history, replaced by every fetch that got an answer (v1.6.5, v1.7.9.9); variant B: only with data and without a stop error (v1.7.9.12) |
| `BULK_DIR` | `GARMIN_DIR/bulk` | Bulk store — data from the Garmin GDPR export, apart from the API store; sole owner: `garmin_bulk_writer.py` (v1.7.6). Layout of the export itself: `REFERENCE_GARMIN_EXPORT.md` |
| `BULK_RAW_DIR` | `BULK_DIR/raw` | One JSON file per local day with named sections (`garmin_bulk_YYYY-MM-DD.json`) |
| `BULK_SOURCE_DIR` | `BULK_DIR/source` | The unchanged export files, `<xx>/<sha256>.fit` and, since v1.7.6.1, the JSON files `<xx>/<sha256>.json` |
| `BULK_AGG_DIR` | `BULK_DIR/aggregates` | One JSON file per local day with the daily values of the export (`garmin_bulk_agg_YYYY-MM-DD.json`; v1.7.6.1), same sole owner |
| `PERSONAL_DIR` | `GARMIN_DIR/personal` | Personal API store, kept apart from the API store and the bulk store — sole owner: `garmin_personal_writer.py` (v1.7.9.3). Written only by the Personal API run; `raw/`, `source/`, `summary/` and `bulk/` stay untouched by it |
| `PERSONAL_RAW_DIR` | `PERSONAL_DIR/raw` | One JSON file per local day with the raw day built from the answers of the Personal API (`garmin_personal_YYYY-MM-DD.json`) |
| `PERSONAL_SOURCE_DIR` | `PERSONAL_DIR/source` | One JSON file per local day with the answers as they came (`garmin_personal_source_YYYY-MM-DD.json`) |
| `PERSONAL_EMPTY_FILE_NAME` | `"personal_empty_answers.json"` | A name only: the counters of the Personal run (how often a day was answered with a clear empty answer) in the root of `PERSONAL_DIR`, not in `raw/` or `source/`. `garmin_personal_writer` builds the path when it is used, so that a changed `PERSONAL_DIR` is followed |
| `PERSONAL_LOCK_FILE_NAME` | `"personal_run.lock"` | A name only (v1.7.9.7): the lock file of the Personal run in the root of `PERSONAL_DIR`. Created, locked and released only by `garmin_personal_lock.py`; the path is built by `garmin_personal_writer.lock_path()` and nothing else reads it. Empty, never written, never deleted |
| `GARMIN_TOKEN_DIR` | `LOG_DIR/garmin_token` | Temp dir for the garminconnect library — used only by the SSO login (Path 3: the library writes `garmin_tokens.json` there, `save_token()` encrypts it and removes the folder). Since v1.7.8.3 a login with a saved token (Path 1) hands the token to the library from memory and creates no folder; `login()` removes a leftover folder at its start |
| `GARMIN_TOKEN_FILE` | `LOG_DIR/garmin_token.enc` | AES-256-GCM encrypted OAuth token |
| `CAPABILITY_CONFIG_FILE` | `LOG_DIR/garmin_api_capability_config.json` | API-Capability-Scan config — sole owner: `garmin_api_capability.py` (v1.6.8) |
| `CRASH_LOG_DIR` *(documented exception)* | `%LOCALAPPDATA%\GarminLocalArchive\crash\` → `%TEMP%` → cwd fallback chain | Global crash logs — sole owner: `crash_handler.py` (v1.6.0.4.3). **Deliberately not under `BASE_DIR`**: the crash may itself be caused by `BASE_DIR` being unwritable or unreachable, so the crash logger cannot depend on it. Rotation: `CRASH_LOG_MAX = 30`, analogous to `LOG_RECENT_MAX`/`LOG_DAILY_MAX`. |
| `CONTEXT_DIR` | `BASE_DIR/context_data` | External API data root |
| `CONTEXT_WEATHER_SUMMARY_DIR` | `CONTEXT_DIR/weather/summary` | Archived weather files (daily, no raw/ — Open-Meteo Weather has no intraday resolution) |
| `CONTEXT_POLLEN_SUMMARY_DIR` | `CONTEXT_DIR/pollen/summary` | Archived pollen files, daily aggregate (v1.7.1.11 — renamed from `CONTEXT_POLLEN_DIR`) |
| `CONTEXT_POLLEN_RAW_DIR` | `CONTEXT_DIR/pollen/raw` | Archived pollen files, hourly/timestamped (v1.7.1.11) |
| `CONTEXT_BRIGHTSKY_SUMMARY_DIR` | `CONTEXT_DIR/brightsky/summary` | Archived Brightsky DWD files, daily aggregate (v1.7.1.11 — renamed from `CONTEXT_BRIGHTSKY_DIR`) |
| `CONTEXT_BRIGHTSKY_RAW_DIR` | `CONTEXT_DIR/brightsky/raw` | Archived Brightsky DWD files, hourly/timestamped (v1.7.1.11) |
| `CONTEXT_AIRQUALITY_SUMMARY_DIR` | `CONTEXT_DIR/airquality/summary` | Archived air quality files, daily aggregate (v1.7.1.11 — renamed from `CONTEXT_AIRQUALITY_DIR`) |
| `CONTEXT_AIRQUALITY_RAW_DIR` | `CONTEXT_DIR/airquality/raw` | Archived air quality files, hourly/timestamped (v1.7.1.11) |
| `LOCAL_CONFIG_FILE` | `BASE_DIR/local_config.csv` | User location config for context collect |
| `CONTEXT_RESYNC_PENDING_FILE` | `CONTEXT_DIR/_mcp_resync_pending.json` | Pending-resync marker for MCP SQLite proxy sync (v1.7.2.3) — written by `context_silo_repair._mark_pending_resync()` via `context_writer.write_file()`, consumed by `clients/mcp_update._apply_pending_context_resync()`, cleared by `context/context_collector._consume_context_resync_ack()` once acked. See `REFERENCE_CONTEXT.md`/`REFERENCE_MCP.md`. |
| `MCP_LLM_CONFIG_FILE` | `~/.garmin_mcp_llm_config.json` | Cloud LLM `provider`/`model` for `MCP_LLM_BACKEND="cloud"` — missing/incomplete = cloud backend unavailable, not an error (v1.7 Teilbauauftrag c). **(v1.7.2)** No longer carries `api_key` — the key itself is stored in Windows Credential Manager instead, one entry per provider (`clients/cloud_credential_store.py`), same mechanism `garmin_security.py` uses for the Garmin token encryption key. See `KEYRING_SERVICE`/`KEYRING_USER` below. |
| `MCP_SERVER_CONFIG_FILE` | `~/.garmin_mcp_server_config.json` | Six fields (v1.7.0.2 added the last two — see `MCP_EXTRA_ALLOWED_HOSTS_ENABLED` below): `mcp_llm_backend`, `base_dir`, `mcp_http_port`, `mcp_headless`, `mcp_extra_hosts_enabled`, `mcp_extra_hosts` — enables `clients/mcp_server.py` to run fully standalone, without a GLA installation (v1.7 Teilbauauftrag f). `mcp_http_port` replaced the earlier `mcp_ollama_model` field in v1.7.0.1 (Ollama model selection removed — see `MCP_OLLAMA_MODEL` entry below); `mcp_headless` is new, not a replacement — see `MCP_HEADLESS` entry below. A field named `mcp_enabled` existed through Teil (f) but was removed in Teil (g) — the "Enable MCP server" checkbox it backed had no functional effect once `main()` stopped gating on it (Teil f), and the Teil (g) "Start MCP Server" button made the whole on/off concept moot; not to be confused with `mcp_headless`, a different, still-live field despite the naming similarity. Old files on disk may still carry a stale `mcp_enabled` key — harmless, simply ignored. Two documented writers (deliberate Sole-Write-Authority exception — mutually exclusive operating modes, never run concurrently against the file): `app/panel_mcp.py::_mcp_save_server_config()` (mirrors GLA's live values on every MCP settings save) and `clients/mcp_server_gui.py` (direct standalone-window input, merge-on-write). |
| `MCP_BASE_DIR` | `BASE_DIR`'s value, or the `MCP_SERVER_CONFIG_FILE` `base_dir` field | Server-owned archive path (v1.7 Teilbauauftrag f) — deliberately a separate constant from `BASE_DIR`, not an alias. Same `GARMIN_OUTPUT_DIR` ENV as `BASE_DIR` (shared, not a new ENV name) takes precedence if set; otherwise falls back to the config file, then to `~/local_archive`. `BASE_DIR` itself is unchanged by this — the pipeline's archive-path resolution was not touched. **Consumed only by `clients/mcp_server.py`'s own operational-log path (`_start_operational_log()`) and `clients/mcp_server_gui.py`'s Archive-path display/`base_dir` form field — never by the broker chain (`maps/mcp_map.py` → `gateway_map.py` → `metadata_map.py`/`health_map.py`/`context_map.py`), which reads `BASE_DIR` directly instead.** In a standalone install (`mcp_server.exe`, no GLA process ahead of it), `BASE_DIR` resolved to its hardcoded default (`~/local_archive`) rather than the configured archive path, since nothing set `GARMIN_OUTPUT_DIR` before `garmin_config` was imported — `MCP_BASE_DIR` showed the correct path while every actual data read used the wrong one. Fixed in v1.7.0.3: `clients/mcp_server.py` now sets `GARMIN_OUTPUT_DIR` from `MCP_SERVER_CONFIG_FILE`'s `base_dir` field before importing `garmin_config`, so `BASE_DIR` and `MCP_BASE_DIR` resolve to the same value in the standalone case — see `clients/mcp_server.py` entry below. |
| `MCP_HTTP_PORT` | `8756` | HTTP port for the MCP server's streamable-http transport (v1.7.0.1, replaced the PID-lockfile liveness model of the earlier stdio transport; `--stdio` is a second start without a port, see `clients/mcp_server.py`/`clients/mcp_server_gui.py` entries below). ENV (`GARMIN_MCP_HTTP_PORT`) > `MCP_SERVER_CONFIG_FILE`'s `mcp_http_port` field > default `8756`, same precedence pattern as `MCP_LLM_BACKEND`. Host is deliberately NOT configurable — always `127.0.0.1`, hardcoded at the `FastMCP()` call site, never exposed as a field or ENV var. Liveness is now a plain TCP-connect probe against `127.0.0.1:MCP_HTTP_PORT` (`app/panel_mcp.py::_mcp_server_is_running()`, `clients/mcp_server_gui.py::_is_server_reachable()`) — no PID file, no `tasklist` parsing, no stale-file interpretation needed. |
| `MCP_HEADLESS` | `False` | Headless-mode toggle (v1.7.0.1). ENV (`GARMIN_MCP_HEADLESS`, `"1"`/`"true"`/`"yes"` case-insensitive) > `MCP_SERVER_CONFIG_FILE`'s `mcp_headless` field > default `False`, same precedence pattern as `MCP_HTTP_PORT`. Default stays `False` — the window remains the default entry point (`clients/mcp_server.py`'s "the window is the server" coupling from v1.7 Teilbauauftrag f is unchanged, session decision — see `clients/mcp_server.py` entry below); this field only opts a given install OUT of the window, e.g. for a scheduled/automated deployment, analogous to `scheduler/daily_update.py`. Settable from both `app/panel_mcp.py` and `clients/mcp_server_gui.py` (the latter only takes effect on the *next* start, not the instance you're looking at when you check it). |
| `MCP_EXTRA_ALLOWED_HOSTS_ENABLED` | `False` | Opt-in toggle (v1.7.0.2) for extra `transport_security` allowed hosts, on top of the SDK's own `127.0.0.1`/`localhost`/`::1` — needed for MCP clients reaching the server through a different hostname, e.g. Open WebUI's own Docker container via `host.docker.internal`, which the SDK's built-in DNS-rebinding protection otherwise rejects. ENV (`GARMIN_MCP_EXTRA_ALLOWED_HOSTS_ENABLED`) > `MCP_SERVER_CONFIG_FILE`'s `mcp_extra_hosts_enabled` field > default `False`, same precedence pattern as `MCP_HTTP_PORT`/`MCP_HEADLESS`. See `clients/mcp_server.py` entry below for the actual wiring. |
| `MCP_DIARY_ENABLED`, `MCP_DIARY_EXPORT_ENABLED` *(v1.7.8.1)* | `False`, `False` | The two opt-in switches of the diary ("Diary in MCP", "Diary in data export"): the state at import, used by the MCP server when it starts (the diary tools of a later step). ENV (`GARMIN_MCP_DIARY_ENABLED`, `GARMIN_MCP_DIARY_EXPORT_ENABLED`, `1`/`true`/`yes`) > the keys `mcp_diary_enabled`, `mcp_diary_export_enabled` of `MCP_SERVER_CONFIG_FILE` (only the JSON value `true` counts) > `False`; the export switch is effective only while the MCP switch is on. The cache sync, the data export and the export dialog read the switches fresh on every pass with `read_diary_optin()` (two copies of this module live in one process, so a constant set at runtime would reach only one); `diary_optin_changes(loaded, shown)` is the one rule both settings UIs use to write only a switch the user changed. See `REFERENCE_MCP.md`, "Diary in the MCP cache". |
| `MCP_SHARED_KEYS`, `mcp_server_values(config, fallback)`, `mcp_config_changes(file_config, loaded, shown)` *(v1.7.8.1)* | the five keys, two pure functions | The five values both MCP settings windows show: `mcp_llm_backend`, `mcp_http_port`, `mcp_headless`, `mcp_extra_hosts_enabled`, `mcp_extra_hosts`. `mcp_server_values` gives them key by key: a usable value in `MCP_SERVER_CONFIG_FILE` > a usable value in the app settings (the fallback of a user without the file or the key) > the default (usable: a JSON bool for the two switches; `None`, a bool, empty or blank text count as missing; the port comes back as text). `mcp_config_changes` is the one rule both windows use to write: a key the user changed in that window since it was loaded or last saved (compared as text or bool, so `8756` equals `"8756"`), plus a key the file lacks or holds unusable (the server reads the file); a key that is present and untouched stays as the file has it now, so a stale box never writes it back. `app/panel_mcp.py` loads through `mcp_server_values` and also re-reads the boxes when the tab is shown (`showEvent`), unless one of them or a diary switch has an unsaved edit; the cloud fields are never touched by that. `clients/mcp_server_gui.py::build_config_update()` applies the same rule on its Save. The app settings file keeps a copy of the five values (every save of the app writes them), but it is only a fallback for reading. |
| `MCP_EXTRA_ALLOWED_HOSTS_RAW` | `"host.docker.internal"` | Comma-separated raw host string backing `MCP_EXTRA_ALLOWED_HOSTS` below — a real, stored default (not just a UI placeholder, session decision), since `host.docker.internal` is the common case. ENV (`GARMIN_MCP_EXTRA_ALLOWED_HOSTS`) > `MCP_SERVER_CONFIG_FILE`'s `mcp_extra_hosts` field > default `"host.docker.internal"`. |
| `MCP_EXTRA_ALLOWED_HOSTS` | `["host.docker.internal:*"]` | `MCP_EXTRA_ALLOWED_HOSTS_RAW` parsed via `_parse_extra_hosts()` — splits on commas, strips whitespace, drops empty entries, and appends `:*` to any entry with no explicit port so any port matches (mirrors the SDK's own wildcard-port convention for its three defaults). Only actually applied to `transport_security.allowed_hosts` when `MCP_EXTRA_ALLOWED_HOSTS_ENABLED` is true. |
| `MCP_DB_PATH` *(clients/mcp_sql.py, not garmin_config.py)* | `BASE_DIR/sqlite/mcp_cache.db` | SQLite aggregation-proxy cache (v1.7.1) — a new top-level sibling to `garmin_data/`/`context_data/`, not nested inside either. Deliberately not a `garmin_config.py` constant — owned entirely by `clients/mcp_sql.py`, which builds the path itself from `cfg.BASE_DIR`. Pure consumer, never a source: every row is reconstructible from the archive via `maps/mcp_map.py`; a lost/corrupt file forces a full rebuild on the next sync, not data loss. `garmin_backup.py`/`garmin_mirror.py` are unaware this file exists — see `clients/mcp_sql.py` entry below. |

### File name prefixes

| Constant | Value | Used by |
|---|---|---|
| `SUMMARY_FILE_PREFIX` | `"garmin_"` | `garmin_map.py` |
| `RAW_FILE_PREFIX` | `"garmin_raw_"` | `garmin_map.py` |
| `BULK_FILE_PREFIX` | `"garmin_bulk_"` | `garmin_bulk_writer.py`, `garmin_health_map.py` (v1.7.6) |
| `BULK_AGG_FILE_PREFIX` | `"garmin_bulk_agg_"` | `garmin_bulk_writer.py`, `garmin_health_map.py`, `garmin_silo_check.py` (v1.7.6.1) |
| `PERSONAL_FILE_PREFIX` | `"garmin_personal_"` | `garmin_personal_writer.py`, `garmin_backup_personal.py`, `garmin_health_map.py` (v1.7.9.3) |
| `PERSONAL_SOURCE_FILE_PREFIX` | `"garmin_personal_source_"` | `garmin_personal_writer.py`, `garmin_backup_personal.py` (v1.7.9.3). It starts with `PERSONAL_FILE_PREFIX`: a name is told apart by its folder and by the date after the prefix |

### Personal API (v1.7.9.x)

| Constant | Value | Purpose |
|---|---|---|
| `PERSONAL_WINDOW_DAYS` | `130` | A day another source (`raw/`, bulk) already holds is fetched again from the Personal API only while it is younger than this many days (the day `d` counts as younger when `d >= today - PERSONAL_WINDOW_DAYS`, the same convention as `GARMIN_INTRADAY_RETRY_WINDOW_DAYS`). A day that no source holds is not bound by the window, only by the empty-answer counter. A constant, not an environment variable (123 days of the API plus a margin); used by `garmin_personal_run.select_days` |
| `EMPTY_ANSWER_LIMIT` | `2` | Give-up limit of the catch-up (v1.7.9.0): a day Garmin has answered with "nothing" this many times (counted as `empty_answers` in the quality-log entry, for the Personal run in `personal_empty_answers.json`) is no longer fetched. A constant, not an environment variable; the decision is `garmin_quality.should_catch_up` |

### Location (context collect)

| Constant | Default | ENV override | Purpose |
|---|---|---|---|
| `CONTEXT_LATITUDE` | `0.0` | `GARMIN_CONTEXT_LAT` | Default latitude — set via GUI geocoding |
| `CONTEXT_LONGITUDE` | `0.0` | `GARMIN_CONTEXT_LON` | Default longitude — set via GUI geocoding |

### App constants (`app/garmin_app_settings.py`)

| Constant | Value | Purpose |
|---|---|---|
| `KEYRING_SERVICE` | `"GarminLocalArchive"` | Windows Credential Manager service name |
| `KEYRING_USER` | `"garmin_password"` | WCM username key for password |
| `SETTINGS_FILE` | `~/.garmin_archive_settings.json` | GUI settings persistence |

`dashboard_range(s) -> (date_from, date_to)` — the single source for the
dashboard build range: settings fields `date_from`/`date_to` ("Export
Dashboard Range"), empty from = last 30 days, empty to = today. Called by
every path that builds dashboards: `app/popups/_dashboard_build.py`
(Create Dashboards popup), `app/outputs/dashboards.py` (GUI Daily Sync),
`scheduler/daily_update.py::_run_dashboards()` (headless).

Note: `KEYRING_ENC_USER` (`"token_enc_key"`) does not exist in the codebase — removed in Trockenlauf (Neu-3).

### Process lock files (`process_status.py`, v1.7.2.4)

| Path pattern | Written by | Purpose |
|---|---|---|
| `~/.garmin_gui_lock` | `garmin_app_base.py` (`GarminApp.__init__`/`closeEvent`) | Own PID, for `daily_update.exe`'s unattended auto-apply path to tell whether the GUI is open |
| `~/.garmin_daily_update_lock` | `scheduler/daily_update.py` (`__main__`) | Own PID, for the GUI's own self-update path to tell whether an unattended sync is currently in progress |

Read via `process_status.is_running(name)`/`get_pid(name)` — `name` is
the part before `_lock` (`"gui"`, `"daily_update"`). Liveness checked
via `ctypes`/`OpenProcess`, not by file presence alone — a stale file
left behind by a crash never produces a false positive.

**(v1.7.2)** `clients/cloud_credential_store.py` reuses the same
`KEYRING_SERVICE` ("GarminLocalArchive") for Cloud LLM API keys — one WCM
entry per provider under the username `"cloud_llm_<provider>_api_key"`
(e.g. `"cloud_llm_anthropic_api_key"`), so switching providers never
requires re-entering a key already saved once. Distinct usernames prevent
any collision with the Garmin password/token-encryption-key entries above.
No AES/PBKDF2 layer on top (unlike `garmin_security.py`'s own token
encryption) — an API key is a short string, not a multi-field JSON blob, so
it fits directly into one WCM credential entry.

---

## Project structure

```
/                               ← repo root
├── README.md
├── SECURITY.md
├─── requirements.txt
├─── requirements-personal.txt  ← variant B (v1.7.9.7): requirements.txt without garminconnect
│
└── src/                        ← all source files (v1.6.0.1+)
    ├── garmin_app.py               ← Entry Point Target 1+2 (GUI)
    ├── garmin_app_standalone.py    ← Entry Point Target 3 (GUI, Standalone)
    ├── garmin_app_base.py          ← View layer (GarminApp) — PyQt6 QMainWindow, fixed top (panel_home) + QTabWidget: Home / Files / Settings / Chat / MCP Server (v1.6.0+, fourth tab added v1.6.6 as "Ollama-Chat", renamed "Chat" v1.7.2, fifth tab added v1.7 Teilbauauftrag d). Settings tab: two-column layout — Settings left (340px), Actions right (flex). `_sheet_arrow` label mirrors `_sheet_combo` visibility (v1.6.0.7).
    ├── theme.py                    ← Single source of truth for all app/dashboard
    │                                  color tokens (v_theme_01) — see module table below
    ├── version.py                  ← Single source of truth for APP_VERSION
    ├── crash_handler.py            ← Leaf-Node. Global crash capture (sys.excepthook,
    │                                  threading.excepthook, qInstallMessageHandler).
    │                                  Installed at the top of both GUI entry points'
    │                                  __main__, before QApplication (v1.6.0.4.3)
    ├── qwebengine_hardening.py     ← Leaf-Node. harden(view) — disables
    │                                  LocalContentCanAccessFileUrls,
    │                                  LocalContentCanAccessRemoteUrls,
    │                                  JavascriptCanOpenWindows, PluginsEnabled,
    │                                  JavascriptCanAccessClipboard on a
    │                                  QWebEngineView. JavascriptEnabled stays
    │                                  True (Plotly requires JS). Called from
    │                                  panel_home.py and garmin_app_base.py
    │                                  after each QWebEngineView() instantiation
    │                                  (v1.6.0.4.4, A5)
    ├── frozen_paths.py             ← Leaf-Node. Central frozen-path resolution —
    │                                  scripts_root(), add_to_path(), doc_path().
    │                                  Replaces duplicated sys.frozen/_MEIPASS/
    │                                  executable branches across panel_outputs.py
    │                                  (6x), panel_home.py, the garmin_live_fetch
    │                                  call site, and doc lookups (v1.6.0.4.3).
    │                                  is_t3_standalone() (v1.7.2.4) — build-
    │                                  target gate for the self-updater.
    │                                  is_t2_standard(reference_file=None,
    │                                  exe_name=None — the variant's EXE name, v1.7.9.8)
    │                                  (v1.7.2.4-Nacherweiterung) — its T2
    │                                  pendant; takes an explicit reference
    │                                  file for the non-frozen case, since
    │                                  daily_update.py never runs frozen
    │                                  under T2.
    ├── log_utils.py                ← Leaf-Node. with_timestamp(log_fn) — prefixes
    │                                  log-callback messages with a timestamp
    │                                  matching logging.Formatter's format.
    │                                  Domain-less, alongside frozen_paths.py —
    │                                  imported by context_collector.py and
    │                                  dash_runner.py without creating a
    │                                  dependency on garmin/ (v1.6.6.1)
    ├── date_utils.py                ← Leaf-Node. date_range(date_from, date_to)
    │                                  — ISO date list, inclusive. Domain-less,
    │                                  same category as log_utils.py — same
    │                                  reasoning: maps/_context_io.py,
    │                                  maps/garmin_health_map.py, and
    │                                  context/context_api.py each had an
    │                                  identical local copy; consolidated here
    │                                  instead of garmin/garmin_utils.py so
    │                                  neither maps/ nor context/ gains a new
    │                                  garmin/ dependency (v1.7.3.2)
    ├── process_status.py           ← Leaf-Node. is_mcp_running() (TCP probe,
    │                                  garmin_config imported lazily — see
    │                                  REFERENCE_GARMIN.md § Documented
    │                                  Exceptions); write_lock()/clear_lock()/
    │                                  is_running()/get_pid() — fixed-path
    │                                  PID-lock-file mechanism under
    │                                  Path.home() for processes with no port
    │                                  to probe (GUI, daily_update.exe).
    │                                  Liveness via ctypes/OpenProcess, not
    │                                  tasklist/netstat (v1.7.2.4)
    ├── updater.py                  ← Leaf-Node, stdlib only. Self-updater
    │                                  (T2 + T3, v1.7.2.4 T3 first,
    │                                  v1.7.2.4-Nacherweiterung also T2):
    │                                  resolve_release_asset() (GitHub release
    │                                  asset lookup by exact name),
    │                                  prepare_update() (download + SHA256
    │                                  verify + extract to a sibling
    │                                  _update_pending/ folder; fail-closed if
    │                                  the release publishes no checksum).
    │                                  release_names(suffix) (v1.7.9.8) is the one
    │                                  source of the release file names of a
    │                                  variant ("" or "_personal_API") — the
    │                                  functions themselves are target-
    │                                  agnostic, only the constants differ.
    │                                  UPDATE_SUCCESS_FLAG_NAME +
    │                                  write_success_flag(exe_dir) (v1.7.2.4.1)
    │                                  — startup handshake with
    │                                  updater_helper.ps1, called by both
    │                                  garmin_app.py/garmin_app_standalone.py
    │                                  right after window.show(), only when
    │                                  sys.frozen. Best-effort (swallows
    │                                  OSError) — a write failure must never
    │                                  block app startup.
    ├── updater_helper.ps1          ← Detached PowerShell helper for the
    │                                  self-updater (T2 + T3) — waits for
    │                                  given PIDs, moves the old install to
    │                                  _update_backup/, swaps in the new one,
    │                                  Unblock-File, restarts GUI/MCP as
    │                                  needed. -GuiExeName parameter
    │                                  (default: the T3 name) picks which
    │                                  EXE to restart — T2 and T3 ship
    │                                  different GUI filenames. Bundled into
    │                                  both the T2 ZIP (compiler/build.py)
    │                                  and the T3 ZIP (build_combined_zip())
    │                                  (v1.7.2.4 / v1.7.2.4-Nacherweiterung).
    │                                  v1.7.2.4.1 — after restarting the GUI
    │                                  (-RestartGui path only), polls up to
    │                                  -SuccessTimeoutSeconds (default 60,
    │                                  per attempt) for
    │                                  updater.write_success_flag()'s marker,
    │                                  retrying the launch up to
    │                                  -MaxLaunchAttempts times (default 3)
    │                                  before giving up. Each failed attempt:
    │                                  force-kills the still-running new GUI
    │                                  process first (a hung native loader
    │                                  dialog, e.g. a missing DLL, keeps it
    │                                  and its file handles alive even with
    │                                  no Python code ever having run).
    │                                  Exhausted: restores _update_backup/
    │                                  and restarts the old GUI. Unattended
    │                                  daily_update.exe trigger never sets
    │                                  -RestartGui, so this handshake/
    │                                  rollback never applies there — it
    │                                  force-closes and never restarts the
    │                                  GUI by design (v1.7.2.4). Neither does
    │                                  T2's GUI-button trigger anymore
    │                                  (v1.7.2.4.1 Variante A) —
    │                                  garmin_app_base.py stopped passing
    │                                  -RestartGui for T2 after its --onefile
    │                                  build kept failing the handshake even
    │                                  with retries, an intermittent
    │                                  extraction failure external to this
    │                                  codebase (see CHANGELOG.md). T2 still
    │                                  gets the file swap, just no automatic
    │                                  restart/handshake/rollback — the user
    │                                  restarts it manually.
    │                                  -HideGuiWindow (switch, tests only):
    │                                  starts the GUI EXE with -WindowStyle
    │                                  Hidden so tests/test_updater.py's fake
    │                                  .bat "GUI" opens no console window.
    │                                  Never set by the app or by
    │                                  daily_update.exe — a real windowed GUI
    │                                  started hidden keeps its main window
    │                                  hidden.
    │
    ├── app/                        ← Layer 1+3: settings persistence + application logic (v1.5.2+)
    │   │                              NOTE: this block is a stale duplicate of the fuller
    │   │                              app/ listing further below (this file's own
    │   │                              pre-existing inconsistency, not introduced by v1.7 —
    │   │                              flagged during Teilbauauftrag (d), not resolved here;
    │   │                              out of scope for this session's changes)
    │   ├── garmin_app_controller.py ← Layer 3: application logic, ENV, timer, checks (no GUI)
    │   ├── panel_home.py           ← PanelHome(QWidget) — fixed top area: connection indicators, archive status, device table, Daily Actions (Daily Sync / Mirror / Timer / MCP-Settings); Home tab: Dashboard viewer (v1.6.0+, MCP-Settings button added v1.7 Teilbauauftrag d)
    │   ├── panel_settings.py       ← PanelSettings(QWidget) — credentials, paths, sync config (v1.5.4+)
    │   ├── panel_connection.py     ← PanelConnection(QWidget) — connection dialogs only (v1.5.4+; Data Management moved out to panel_outputs.py, Export/Import-Mirror + Reset Token removed, v1.7.2.3); indicators delegated to panel_home
    │   ├── panel_archive.py        ← PanelArchive(QWidget) — integrity, mirror, clean, schema migration (v1.5.4+)
    │   ├── panel_timer.py          ← PanelTimer(QWidget) — background timer, loop, controller delegates (v1.5.4+)
    │   ├── panel_outputs.py        ← PanelOutputs(QWidget) — sync, import, context, dashboard build, output helpers, Data Management + Context-Check (v1.5.4+, Data Management + Context-Check added v1.7.2.3, Auto-Update checkbox added v1.7.2.4; seven feature blocks delegate into app/outputs/ since v1.7.3.1)
    │   ├── dialog_context_check.py ← ContextCheckResultDialog + ContextCoordinateFixDialog(QDialog) — Context-Check findings + coordinate-fix flow (v1.7.2.3)
    │   ├── panel_mcp.py            ← PanelMcp(QWidget) — MCP server settings, fifth tab "MCP Server" (v1.7 Teilbauauftrag d)
    │   ├── panel_diary.py          ← PanelDiary(QWidget) + DiaryCalendar + DiaryFieldRow — sixth tab "Diary" (v1.7.8, removable) — see REFERENCE_DIARY.md
    │   ├── diary_entry_editor.py   ← EntryEditor/EntryLine — the boxes of one diary field on one day (v1.7.8, removable)
    │   └── dialog_diary_field.py, dialog_diary_manage.py, dialog_diary_history.py ← "Create field", "Manage fields", "History" dialogs (v1.7.8, removable)
    │
    ├── run_tests.ps1               ← PowerShell test runner (UTF-8-safe, called by bat/run_test_all.bat)
    ├── ruff.toml
    │
    ├── bat/                        ← Dev launcher scripts (Doppelklick, cd .. vor Ausführung)
    │   ├── run_T1.bat              ← check_deps → garmin_app.py
    │   ├── run_T1_B.bat            ← T1 start of variant B in a test copy (v1.7.9.7; default D:\Garmin\T1_B or %GLA_T1B_DIR%): copies src, selects B in the copy only, builds its own venv from requirements-personal.txt, starts with a test home (settings, default archive and lock files stay in the copy; the Windows Credential Manager is not redirected)
    │   ├── run_build_all.bat       ← build_all.py (Tests laufen im Gate via run_tests.ps1)
    │   ├── run_build_all_-_check_deps.bat ← check_deps → build_all.py
    │   ├── run_cve_check.bat       ← Standalone CVE whitelist check (v1.6.0.4.4+)
    │   └── run_test_all.bat        ← run_tests.ps1 aufrufen
    │
    ├── compiler/                   ← Build scripts
    │   ├── build.py
    │   ├── build_all.py              ← builds variant A, then B (v1.7.9.8), 8 release files
    │   ├── build_b.py                ← variant B: copy to %TEMP%, select B, build, check the 8 files (v1.7.9.8)
    │   ├── build_all_github.py     ← CI-only entry point (v1.7.3.4) — two commands
    │   │                              (v1.7.9.9.1): build calls build_all.main()
    │   │                              unchanged; publish <folder> checks the 8 files
    │   │                              and publishes a GitHub Release. Never imported locally.
    │   ├── build_manifest.py       ← Single source of truth for all script lists
    │   ├── build_standalone.py
    │   ├── exe_modules.py            ← module list of a built EXE: is garminconnect in it (v1.7.9.8)
    │   ├── build_venv.py           ← ensure_build_venv(root, step) — shared
    │   │                              by build.py/build_standalone.py (v1.7.3.2,
    │   │                              replaces two identical copies). Not in
    │   │                              SHARED_SCRIPTS — build-time tool, not
    │   │                              bundled into the shipped app.
    │   └── select_variant.py       ← `python compiler/select_variant.py A|B|--check` (v1.7.9.7):
    │                                  writes the line BUILD_VARIANT in garmin/build_variant.py;
    │                                  build-time tool, not in SHARED_SCRIPTS.
    │
    ├── scheduler/                  ← Daily Sync entry points
    │   ├── daily_update.py         ← Entry Point Daily Sync (headless, all targets)
    │   ├── daily_update.bat        ← T1 wrapper (calls python daily_update.py)
    │   ├── Starte_Daily_Sync.bat   ← T2 user entry point (in ZIP root — cd into scheduler/ first)
    │   └── daily_update_task.xml   ← Task Scheduler template
    │
    ├── garmin/                     ← Garmin pipeline (source-specific)
    │   ├── __init__.py
    │   ├── atomic_io.py            ← Leaf-Node (v1.7.8.2). The one shared helper for atomic writes: write_atomic(), write_atomic_stream(), write_tmp(), replace_with_retry(), remove_quietly(), sync_file(); fsync modes off/soft/strict, a locked file tried again (5 attempts). In garmin/ because the collector subprocess has only garmin/ on sys.path
    │   ├── garmin_api.py
    │   ├── garmin_collector.py
    │   ├── garmin_config.py
    │   ├── garmin_dataformat.json
    │   ├── garmin_import.py
    │   ├── garmin_bulk_fit_reader.py      ← Leaf-Node. FIT bytes → messages. parse_fit() (v1.7.6)
    │   ├── garmin_bulk_export_scanner.py  ← Leaf-Node. Finds the FIT files in an export (ZIP, folder). iter_fit_files() (v1.7.6)
    │   ├── garmin_export_scan.py  ← Leaf-Node (imports only atomic_io since v1.7.8.2), removable (v1.7.7). Export Scan, JSON side: scan(), scan_field(), read_values(), read_rows(), read_windows(), format_report(), write_report()
    │   ├── garmin_export_scan_fit.py  ← Removable (v1.7.7). Export Scan, FIT side: scan_fit() counts the FIT files by type and year
    │   ├── garmin_export_scan_day.py  ← Removable (v1.7.7). Export Scan, heart rate of one day: prepare(), read_day()
    │   ├── garmin_bulk_normalizer.py      ← Leaf-Node. Day boundaries, 16-bit timestamps, samples per day. plan_days(), SampleCollector (v1.7.6)
    │   ├── garmin_bulk_writer.py          ← Sole Owner bulk/ (v1.7.6). write_day(), day_status(), write_aggregates(), load_aggregates(), store_original(), store_original_json(), import_day_file(), describe_container_path(), list_originals() (v1.7.6.2)
    │   ├── garmin_bulk_import.py          ← Intraday phase of the import, orchestrates the four above. run_intraday_import() (v1.7.6)
    │   ├── garmin_bulk_json_import.py     ← Daily-values phase of the import → bulk/aggregates, orchestrates garmin_import/validator/quality/bulk_writer. run_aggregates_import(), store_day() (v1.7.6.1), inventory_lines() (v1.7.6.7), compare_day(), comparison_lines() (v1.7.6.8)
    │   ├── garmin_bulk_rebuild.py         ← Removable (v1.7.6.5). Builds the daily values again from the kept originals in bulk/source, without the export. run_aggregates_rebuild()
    │   ├── garmin_normalizer.py
    │   ├── garmin_quality.py       ← Facade — delegates to quality/
    │   ├── quality/                ← Quality sub-modules (v1.5.5.1+)
    │   │   ├── __init__.py
    │   │   ├── _io.py
    │   │   ├── _assess.py
    │   │   ├── _scan.py
    │   │   ├── _maint.py
    │   │   └── _stats.py
    │   ├── garmin_redact.py        ← Leaf-Node. Secret redaction for log output —
    │   │                              redact() + RedactFilter(logging.Filter).
    │   │                              Used by garmin_collector.py (FileHandler)
    │   │                              and garmin_app_base.py._log() (v1.6.0.4.4+)
    │   ├── garmin_security.py
    │   ├── garmin_sync.py
    │   ├── garmin_utils.py
    │   ├── garmin_validator.py
    │   ├── garmin_writer.py
    │   ├── garmin_backup_source.py ← Sole Owner backup/source/ (v1.6.0.4)
    │   ├── garmin_backup_common.py ← Leaf-Node. Monthly folder / ZIP flow shared by the backups, parameterised by BackupKind (v1.7.6.2)
    │   ├── garmin_backup_bulk.py   ← Sole Owner backup/bulk/ (v1.7.6.2). backup_all(), backup_originals(), read_day_copy(), read_original_copy()
    │   ├── garmin_silo_check.py    ← Leaf-Node. Read-only silo drift detection. check_silos() → dict (v1.6.0.4.7)
    │   ├── garmin_repair_resting_hr.py ← Removable (v1.7.5.7). One-time repair of the resting heart rate of imported days. find_candidates(), repair_resting_hr()
    │   ├── garmin_repair_devices.py ← Removable (v1.7.6.9). Device of days without one, read from the kept FIT originals. find_candidates(), repair_devices()
    │   ├── garmin_repair_predictions.py ← Removable (v1.7.6.10). Race predictions placed on their own day, misdated copies removed. find_candidates(), repair_predictions()
    │   ├── garmin_catchup_predictions.py ← Removable (v1.7.6.11.2). Race predictions of days without one asked from Garmin in range calls. find_candidates(), catch_up()
    │   ├── garmin_repair_body_battery.py ← Removable (v1.7.9.7). Empty Body Battery day values filled from the day aggregates of raw/. find_candidates(), repair_body_battery()
    │   ├── garmin_track_migration.py ← Removable (v1.7.6.3). Migration of the mixed archive. scan_archive(), plan_migration(), run_migration()
    │   ├── garmin_migration_snapshot.py ← Removable (v1.7.6.3). Sole Owner backup/migration/. create_snapshot(), restore_snapshot()
    │   ├── garmin_merge.py         ← Leaf-Node. Additive field merge for backfill operations. merge_field() (v1.6.3)
    │   └── garmin_extended_anaysis.py
    │
    ├── context/                    ← External API collect pipeline (v1.4+)
    │   ├── __init__.py
    │   ├── context_collector.py
    │   ├── context_api.py
    │   ├── context_writer.py
    │   ├── weather_plugin.py
    │   ├── pollen_plugin.py
    │   ├── brightsky_plugin.py
    │   ├── airquality_plugin.py
    │   ├── context_silo_check.py   ← Leaf-Node. Read-only integrity scan — missing days, coordinate plausibility. check_context_archive() → dict (v1.7.2.3)
    │   └── context_silo_repair.py  ← Real re-fetch + re-write for flagged days, via context_api/context_writer. fix_coordinates() → dict (v1.7.2.3)
    │
    ├── diary/                      ← Diary package (v1.7.8, removable) — typed by hand, no pipeline; read-only broker maps/diary_map.py (v1.7.8.1), not in gateway_map, no MCP
    │   ├── __init__.py
    │   ├── diary_catalog.py        ← data only: Set 1 fields (CATALOG), start templates (TEMPLATES)
    │   ├── diary_model.py          ← pure checks: dates, keys, definitions, entries, whole files, history
    │   ├── diary_reader.py         ← read only: read_master(), read_day(), list_days(), search_notes()
    │   ├── diary_writer.py         ← sole writer of diary_data/: fields, save_day(), restore_history(), recover_master(), restore_day(), restore_master()
    │   └── diary_backup.py         ← sole writer of garmin_data/backup/diary/ (thin shell over garmin_backup_common): backup_day(), backup_master(), backup_all(), check()
    │
    ├── maps/                       ← Data brokers — routing only, no collect
    │   ├── __init__.py
    │   ├── field_map.py
    │   ├── garmin_map.py
    │   ├── context_map.py
    │   ├── weather_map.py
    │   ├── pollen_map.py
    │   ├── brightsky_map.py
    │   ├── airquality_map.py
    │   └── diary_map.py            ← Removable (v1.7.8.1). Read-only broker of the diary: list_fields(), list_days(), get_day(), get_presence(), get_cache_feed(); not a domain of gateway_map (its internal kind `diary_cache_feed` answers only with "Diary in MCP" on)
    │
    ├── dashboards/                 ← Dashboard specialists (Auto-Discovery)
    │   ├── __init__.py
    │   ├── dash_runner.py
    │   ├── health_summary_report.py    ← numbers of the Health Summary PDF, not a *_dash.py on purpose (v1.7.9.11)
    │   ├── timeseries_garmin_html-xls_dash.py
    │   ├── health_garmin_html-json_dash.py
    │   ├── overview_garmin_xls_dash.py
    │   ├── health_garmin-weather-pollen_html-xls_dash.py
    │   ├── sleep_recovery_context_dash.py
    │   ├── sleep_garmin_html-xls_dash.py
    │   └── explorer_garmin-context_html_dash.py
    │
├── app/                        ← GUI logic layer (v1.5.2+): settings, controller, panel Mixins (v1.5.3+)
    │   ├── __init__.py
    │   ├── dialogs.py              ← PasswordConfirmDialog(QDialog) — shared password entry/confirm dialog. mode="setup": two fields + match-check (new passwords). mode="unlock": one field, no confirm (existing passwords, e.g. mirror import where unlock_meta() validates anyway). Used by panel_archive.py (Mirror Container) and panel_outputs.py (Encrypted Dashboards). PyQt6-only import, no project-module imports, no business logic
    │   ├── _client_loader.py       ← _load_client_module(name) (v1.7.3.2) — shared lazy-import helper (add clients/ to sys.path, import the named module) backing the 11 named _load_X() wrappers in panel_mcp.py (3) and panel_chat.py (8); replaces 11 identical copies of the same 4-line body. Each panel keeps its own named wrapper + docstring — see Module reference table below
    │   ├── garmin_app_settings.py  ← Layer 1: settings persistence, keyring helpers, constants (no tkinter/Qt)
    │   ├── garmin_app_controller.py ← Layer 3: application logic, ENV, timer, checks (no GUI)
    │   ├── panel_home.py           ← PanelHome(QWidget) — fixed top area: connection indicators, archive status, device table, Daily Actions (Daily Sync / Mirror / Timer); Home tab: Dashboard viewer (v1.6.0+)
    │   ├── panel_settings.py       ← PanelSettings(QWidget) — credentials, paths, sync config (v1.5.4+)
    │   ├── panel_connection.py     ← PanelConnection(QWidget) — connection dialogs only (v1.5.4+; Data Management moved out to panel_outputs.py, Export/Import-Mirror + Reset Token removed, v1.7.2.3); indicators delegated to panel_home
    │   ├── panel_archive.py        ← PanelArchive(QWidget) — integrity, mirror, clean, schema migration (v1.5.4+)
    │   ├── panel_timer.py          ← PanelTimer(QWidget) — background timer, loop, controller delegates (v1.5.4+)
    │   ├── panel_outputs.py        ← PanelOutputs(QWidget) — sync, import, context, dashboard build, output helpers, Data Management + Context-Check (v1.5.4+, Data Management + Context-Check added v1.7.2.3, Auto-Update checkbox added v1.7.2.4; seven feature blocks delegate into app/outputs/ since v1.7.3.1)
    │   ├── dialog_context_check.py ← ContextCheckResultDialog + ContextCoordinateFixDialog(QDialog) — Context-Check findings + coordinate-fix flow (v1.7.2.3)
    │   ├── dialog_docs.py          ← DocViewerDialog(QDialog) — documentation viewer, opened from panel_home.py's Documentation button (v1.7.6.4)
    │   ├── panel_chat.py           ← PanelChat(QWidget) — In-App Chat, Tab 3 "Chat" (v1.6.6, renamed
    │   │                              from "Ollama-Chat" v1.7.2) — see Module reference table below
    │   ├── dialog_chat_history.py  ← ChatHistoryDialog(QDialog) — saved chat sessions, Load/Delete
    │   │                              (v1.7.2), opened from panel_chat.py's "Chat History" button
    │   └── panel_mcp.py            ← PanelMcp(QWidget) — MCP server settings, Tab 4 "MCP Server" (v1.7
    │                                  Teilbauauftrag d). LLM-backend dropdown (settings persistence —
    │                                  writes SETTINGS_FILE, no os.environ write). Port field (v1.7.0.1,
    │                                  replaces the removed Ollama-model dropdown) — the HTTP port the
    │                                  server listens on, mirrored into
    │                                  garmin_config.MCP_SERVER_CONFIG_FILE's mcp_http_port key. Headless
    │                                  checkbox (v1.7.0.1, new — not a replacement) mirrored into the same
    │                                  file's mcp_headless key; unchecked by default, since the window
    │                                  stays the default entry point for clients/mcp_server.py (session
    │                                  decision, see that module's entry below) — this only opts a given
    │                                  install OUT of it. "Start MCP Server" button (v1.7 Teilbauauftrag g)
    │                                  launches clients/mcp_server.py directly — build-context-aware
    │                                  launch command (_resolve_mcp_server_launch_command()): T1 =
    │                                  sys.executable + script path, T2 = clients/Starte_MCP_Server.bat
    │                                  next to the frozen EXE, T3.3 = mcp_server.exe next to the frozen
    │                                  EXE (plain existence check disambiguates T2/T3.3, no stored
    │                                  marker). Liveness check (_mcp_server_is_running(), v1.7.0.1) is now
    │                                  a TCP-connect probe against 127.0.0.1:MCP_HTTP_PORT — replaces the
    │                                  PID-lockfile + tasklist check (no more stale-file interpretation:
    │                                  the server either answers on its socket or it doesn't) — blocks
    │                                  with a warning dialog if the port is already reachable; works the
    │                                  same whether the launched process ends up windowed or headless,
    │                                  since either way it listens on the same port. The former "Enable
    │                                  MCP server" checkbox and its status row were removed in Teil (g) —
    │                                  both had become functionally inert once main() stopped gating on
    │                                  the flag (Teil f) and the Start button replaced the manual-start
    │                                  workflow they described; not to be confused with the new Headless
    │                                  checkbox above, a different, still-live control despite the
    │                                  similar-sounding name. The Ollama model dropdown and its "Refresh"
    │                                  button were removed in v1.7.0.1 along with
    │                                  garmin_config.MCP_OLLAMA_MODEL — model selection had no remaining
    │                                  consumer once local-model auto-discovery was dropped from scope.
    │                                  Cloud backend has its own credentials block (provider/API key/
    │                                  model) that reads and writes garmin_config.MCP_LLM_CONFIG_FILE
    │                                  directly — first and only GLA-side writer of that file
    │                                  (clients/mcp_server_gui.py is a second, standalone-context writer,
    │                                  v1.7 Teilbauauftrag f). API key is never reloaded into the widget
    │                                  after a save (write-only field). _mcp_save() additionally mirrors
    │                                  mcp_llm_backend/base_dir/mcp_http_port/mcp_headless into
    │                                  garmin_config.MCP_SERVER_CONFIG_FILE on every save (v1.7.0.1, field
    │                                  set changed from three to four — mcp_ollama_model swapped for
    │                                  mcp_http_port, mcp_headless added). Write failure there is logged
    │                                  only, not a blocking dialog. Wrapped in a QScrollArea at the
    │                                  garmin_app_base.py tab-embedding site (unlike panel_chat.py) —
    │                                  holds more stacked content than fits at low window heights.
    │
    ├── clients/                    ← External tool/service clients (v1.6.6) — no data silo, no
    │   │                              Sole-Write-Authority, distinct from garmin/'s pipeline scope.
    │   │                              Flat imports like garmin/, app/ — no sys.modules package
    │   │                              registration (no relative imports inside clients/)
    │   ├── __init__.py
    │   ├── ollama_client.py        ← Leaf-Node. Wraps Ollama HTTP API (localhost:11434),
    │   │                              non-streaming POST /api/chat. See Module reference
    │   │                              table below.
    │   ├── magnitude_client.py     ← Leaf-Node (v1.7.9.13). Local inference with Magnitude,
    │   │                              same names and return shapes as ollama_client.py.
    │   ├── mcp_server.py           ← Standalone MCP server process, streamable-http transport
    │   │                              (v1.7.0.1; stdio with --stdio — host hardcoded 127.0.0.1, port
    │   │                              garmin_config.MCP_HTTP_PORT). Registers maps/mcp_map.py's
    │   │                              functions as MCP tools. Own sys.path root anchor
    │   │                              (not frozen_paths.add_to_path() — that pattern is
    │   │                              GUI-context-bound, this is a standalone subprocess;
    │   │                              extended v1.7 Teilbauauftrag f to also register
    │   │                              clients/ itself in the frozen/T3.3 case). main() still
    │   │                              opens the Tkinter window by default (v1.7.0.1, session
    │   │                              decision — the "the window is the server" coupling from
    │   │                              Teil f is unchanged, only the transport is new); set
    │   │                              garmin_config.MCP_HEADLESS to skip the window entirely
    │   │                              and run the server directly on this thread instead
    │   │                              (_run_headless() below, analogous to
    │   │                              scheduler/daily_update.py) — a config field, not a CLI
    │   │                              flag. A boot log (_setup_boot_log(), fixed path next to
    │   │                              MCP_SERVER_CONFIG_FILE) captures anything before the
    │   │                              operational log is up; the operational log
    │   │                              (LOG_MCP_MAX = 30) lives here (both the headless path and
    │   │                              mcp_server_gui.py::run_gui() call it — passed in as a
    │   │                              callable to avoid a circular import). No PID lockfile — a
    │   │                              bind failure at mcp.run() startup (OSError, port already
    │   │                              in use) is the natural "already running" signal instead.
    │   │                              See Module reference table below.
    │   ├── mcp_server_gui.py       ← Standalone Tkinter window — "the window is the server"
    │                                  (v1.7 Teilbauauftrag f, unchanged coupling in v1.7.0.1 —
    │                                  window closed = process closed). Opened by default from
    │                                  mcp_server.py::main() (unless MCP_HEADLESS); starts
    │                                  mcp_instance.run(transport="streamable-http") — v1.7.0.1,
    │                                  was "stdio" — in a daemon thread (Tkinter's mainloop() is
    │                                  main-thread-bound). Config fields (LLM backend, archive
    │                                  path, Port, Headless checkbox — v1.7.0.1, the Ollama model
    │                                  field is gone along with garmin_config.MCP_OLLAMA_MODEL —
    │                                  or cloud credentials depending on backend), Simple/Detailed
    │                                  log toggle, queue-based log widget (unchanged — no prior
    │                                  Tkinter precedent in the project; ported from
    │                                  garmin_app_standalone.py's PyQt6 queue pattern; the
    │                                  server's own log records reach it too, since server and
    │                                  window share this process again). No restart button
    │                                  (removed v1.7.9.11): a changed setting takes effect at the next
    │                                  start. See Module
    │                                  reference table below.
    │   ├── mcp_client.py            ← Leaf-Node (v1.7.2). Typed HTTP client for
    │   │                              clients/mcp_server.py's own streamable-http endpoint —
    │   │                              is_reachable()/list_tools()/call_tool(), typed exceptions
    │   │                              (McpUnreachable/McpTimeout/McpToolError). Consumed by
    │   │                              app/panel_chat.py's tool-calling turn loops.
    │   ├── mcp_process.py           ← Leaf-Node (v1.7.2). Start/Stop process control for
    │   │                              clients/mcp_server.py — shared between app/panel_chat.py's
    │   │                              and app/panel_mcp.py's own Start/Stop button pairs.
    │   ├── mcp_tool_chat.py         ← Leaf-Node (v1.7.2). converse() — Ollama + MCP agentic turn
    │   │                              loop: call ollama_client.chat_with_tools() → inspect
    │   │                              tool_calls → execute via mcp_client.call_tool() → feed the
    │   │                              result back → repeat, capped at MAX_TOOL_TURNS.
    │   ├── openai_tool_schema.py    ← Leaf-Node (v1.7.2). to_openai_style_tools() — the
    │   │                              OpenAI-style tool-schema translator shared by Ollama and
    │   │                              OpenAI (Ollama's own tool-calling schema was modeled on
    │   │                              OpenAI's, one converter serves both).
    │   ├── cloud_llm_client.py      ← Cloud LLM dispatcher (v1.7.2) — normalizes
    │   │                              chat()/chat_with_tools()/chat_stream()/
    │   │                              chat_stream_with_tools() across providers; app/panel_chat.py
    │   │                              never knows which one is configured. Adding a provider =
    │   │                              adding one cloud_llm_<name>.py module + one _PROVIDERS line.
    │   ├── cloud_llm_anthropic.py   ← Anthropic provider (v1.7.2) behind cloud_llm_client.py —
    │   │                              wraps the official anthropic SDK. Real two-way message/
    │   │                              tool-schema translation (input_schema instead of
    │   │                              parameters, tool calls as tool_use content blocks instead
    │   │                              of a separate field) — Anthropic's shape genuinely differs
    │   │                              from OpenAI's/Ollama's.
    │   ├── cloud_llm_openai.py      ← OpenAI provider (v1.7.2) behind cloud_llm_client.py — wraps
    │   │                              the official openai SDK. No message-shape translation
    │   │                              needed (same shape Ollama already uses); tool schema reuses
    │   │                              openai_tool_schema.py unchanged.
    │   ├── cloud_tool_chat.py       ← Leaf-Node (v1.7.2). Cloud + MCP counterpart to
    │   │                              mcp_tool_chat.py — converse()/converse_stream(), sitting on
    │   │                              cloud_llm_client.chat_with_tools()/chat_stream_with_tools()
    │   │                              instead of Ollama's. converse_stream() is Cloud-only —
    │   │                              Ollama+MCP has no streaming counterpart, see
    │   │                              ollama_client.py's own note above.
    │   ├── chat_session_store.py    ← Leaf-Node (v1.7.2; imports only atomic_io since v1.7.8.2). Chat session persistence under
    │   │                              <base_dir>/chats/, one JSON file per conversation,
    │   │                              auto-saved after every turn. SHA-256 content hash of
    │   │                              health_garmin.json gates whether a json-datasource session
    │   │                              can still be resumed live or only viewed read-only
    │   │                              (mcp-datasource sessions are always resumable).
    │   └── cloud_credential_store.py ← Leaf-Node (v1.7.2). Cloud LLM API key storage via Windows
    │                                   Credential Manager, one entry per provider — same keyring
    │                                   mechanism garmin/garmin_security.py already uses for the
    │                                   Garmin token encryption key, no AES/PBKDF2 layer needed for
    │                                   a short string. See KEYRING_SERVICE entry above.
    │
    ├── export/                     
    │   ├── regenerate_summaries.py
    │   └── regenerate_raw.py       ← Source Replay — regenerates raw/ from source/ (v1.6.0.4)
    │
    ├── screenshots/                ← GUI screenshots + architecture diagrams
    │
    ├── docs/                       ← Documentation
    │   ├── REFERENCE_GLOBAL.md     ← this file
    │   ├── REFERENCE_GARMIN.md
    │   ├── REFERENCE_GARMIN_EXPORT.md  ← Layout of the Garmin account data export
    │   ├── REFERENCE_CONTEXT.md
    │   ├── REFERENCE_DASHBOARD.md
    │   ├── REFERENCE_BROKER.md
    │   ├── MAINTENANCE_GLOBAL.md
    │   ├── MAINTENANCE_GARMIN.md
    │   ├── MAINTENANCE_CONTEXT.md
    │   ├── MAINTENANCE_DASHBOARD.md
    │   ├── CHANGELOG.md
    │   ├── ROADMAP.md
    │   └── CONCEPT_V2-0.md
    │
    └── tests/
        ├── test_local.py           ← Garmin pipeline, cross-module checks (determinism, invariants, robustness, E2E)
        ├── test_<module>.py (19)   ← Garmin pipeline, one file per module of garmin/ (v1.7.4.0.2)
        ├── gla_testenv.py          ← Shared setup and helpers of the Garmin test files (v1.7.4.0.2)
        ├── test_local_context.py   ← Context pipeline
        ├── test_dashboard.py       ← Dashboard pipeline
        ├── test_app_logic.py       ← App layer
        ├── test_qt_app.py          ← PyQt6 App layer (v1.5.4+)
        ├── test_cloud_llm.py       ← cloud_llm_client/cloud_llm_anthropic/cloud_llm_openai (v1.7.2)
        ├── test_mcp_tool_chat.py   ← mcp_tool_chat.converse()/openai_tool_schema (v1.7.2)
        ├── test_cloud_tool_chat.py ← cloud_tool_chat.converse()/converse_stream() (v1.7.2)
        ├── test_chat_session_store.py     ← chat_session_store.py (v1.7.2)
        ├── test_cloud_credential_store.py ← cloud_credential_store.py (v1.7.2)
        ├── test_build_output.py    ← Build output validation (8 sections)
        ├── test_static.py          ← ruff + bandit linting (v1.6.0 / v1.6.0.4.9.2+)
        ├── check_deps.py           ← Ecosystem monitor
        ├── cve_whitelist.py        ← CVE whitelist data (v1.6.0.4.4+)
        ├── check_cve_whitelist.py  ← pip-audit wrapper, classify_finding(), --strict (v1.7.9.9.1) + Ollama unsure-classification (v1.6.0.4.4+)
        └── support.py              ← Shared test helpers
```

---

## Module reference — Export Layer

New output layer parallel to the Dashboard Layer (v1.7.4) — reads via
the Broker Layer's Shared Cache (`clients/mcp_sql.py`), writes to
external formats. See `REFERENCE_BROKER.md` for `gateway_map.list_fields()`,
the broker-side addition this layer prompted.

| Module | Role |
|---|---|
| `exports/export_common.py` | Stateless `collect(date_from, date_to, domains, include_metadata)` — reads health/context/metadata via `clients/mcp_sql.py`'s range functions, domain- and date-filtered. Called independently by every adapter (no adapter-to-adapter passthrough). |
| `exports/export_runner.py` | `scan()` — auto-discovers `*_adapter.py` modules by convention. `build(selections, output_dir)` — orchestrates a run across selected adapters; triggers `clients/mcp_update.py::sync_all()` once per run first (non-fatal on failure; if another process keeps syncing past the wait time, nothing is built and every selection is reported as failed). |
| `exports/export_adapters/json_adapter.py` | `build()` — writes `collect()`'s result 1:1 as JSON. |
| `exports/export_adapters/csv_adapter.py` | `build()` — wide CSV, one row per day, `health_<field>`/`context_<source>_<field>` columns. Series/intraday fields excluded by design (too large for a usable spreadsheet). Selectable delimiter (`;`/`,`) with the decimal separator coupled to it (comma-decimal under `;`, for German Excel). Metadata written to a separate `export_metadata.csv`. |
| `exports/export_adapters/influxdb_adapter.py` | `build()` — InfluxDB Line Protocol, full resolution incl. series/intraday fields (target: `garmin-grafana`). Two measurements (`health`/`context`), `source` tag on Context rows only (Health's source is constant `"garmin"`). No metadata. |

---

## Module reference — App Layer & Shared Leaf-Nodes

Compact reference for app-layer and shared leaf-node modules with no
dedicated per-domain reference file. Full inline detail also lives in the
Project Structure tree above — this table exists so these modules are
findable by heading/table search (see `DOC_DRIFT_REPORT.md`, Punkt B).

| Module | Role |
|---|---|
| `app/dialogs.py` | `PasswordConfirmDialog(QDialog)` — shared password entry/confirm dialog. `mode="setup"`: two fields + match-check (new passwords). `mode="unlock"`: one field, no confirm (existing passwords — e.g. mirror import, where `unlock_meta()` validates anyway). Used by `panel_archive.py` (Mirror Container) and `panel_outputs.py` (Encrypted Dashboards). PyQt6-only import, no project-module imports, no business logic. |
| `app/_client_loader.py` | `_load_client_module(name)` (v1.7.3.2) — adds `clients/` to `sys.path` (`frozen_paths.add_to_path()`, idempotent) and imports the named module. Backs 11 named `_load_X()` wrapper functions in `panel_mcp.py` (3) and `panel_chat.py` (8), previously 11 identical copies of the same 4-line lazy-import body. Each wrapper keeps its own name and docstring — a call site still reads `_load_mcp_process()`, not `_load_client_module("mcp_process")` — chosen over a fully parametrized call-site rewrite so the names stay grep-able and each wrapper's module-specific rationale isn't lost. |
| `date_utils.py` | `date_range(date_from, date_to) -> list[str]` (v1.7.3.2) — ISO date strings, inclusive. Leaf-Node, domain-less, same category as `log_utils.py`. Replaces three identical local `_date_range()` copies in `maps/_context_io.py`, `maps/garmin_health_map.py`, `context/context_api.py` — placed at the `src/`-root rather than `garmin/garmin_utils.py` specifically so `maps/`/`context/` don't gain a new `garmin/` dependency for a function with no Garmin-specific content. |
| `app/popups/capability_scan.py`, `app/popups/dashboard_create.py`, `app/popups/custom_dashboard.py`, `app/popups/encrypted_dashboards.py`, `app/popups/_dashboard_build.py` | Dashboard/config popups (v1.7.2.1 — Codereview & Cleanup), extracted from `panel_outputs.py`: the first four each expose one `open_popup(panel)`, called from a one-line delegate method still on `PanelOutputs` (button-wiring unchanged). `_dashboard_build.py` is the shared build/encrypt engine both `custom_dashboard.py` and `encrypted_dashboards.py` depend on (`run_dashboards()`/`run_encrypted()`) — neither popup imports the other. |
| `app/popups/export_scan.py`, `app/popups/_export_scan_model.py`, `app/popups/_export_scan_units.py` *(v1.7.7, removable)* | Export Scan window (Settings → Data Collection, `panel_outputs.py`, "📂 Export Scan"): the tree of the export, tables and Plotly graphs, the detail of a field, the values view, the rows of several fields (the button "Rows ..." and a dialog to choose the fields; v1.7.7.1), the heart rate of one day, the Help button. `export_scan.py` is the window (non-modal, work in a thread, `app._dispatch`), `_export_scan_model.py` builds what it shows (pure, no PyQt, no file access), `_export_scan_units.py` holds the units of numeric fields with their origin. Reads `garmin/garmin_export_scan*.py` through `frozen_paths.add_to_path` inside functions. Guide: `docs/README_EXPORT_SCAN.md` |
| `app/outputs/output_helpers.py`, `bulk_import.py`, `force_refetch.py`, `context_check.py`, `dashboards.py`, `context_sync.py`, `sync.py` | The remaining seven feature blocks of `panel_outputs.py` (v1.7.3.1 — Codereview & Cleanup), extending the `app/popups/` precedent to the rest of the file. Each exposes one or more module-level functions taking the owning `PanelOutputs` instance as an explicit `panel` parameter (e.g. `sync.run_collector(panel, *, on_done=None)`; since v1.7.9.9 it starts no live fetch after a stopped sync); `panel_outputs.py` keeps a one-line delegate per public entry point with the *same* signature — required for `run_collector`/`run_live_fetch`/`run_context_sync`/`run_all_dashboards`, since `panel_home.py`'s Daily Sync chain and `panel_home.py`'s Update-Live button call these directly with keyword arguments from outside `panel_outputs.py`, not just via `_build_ui()`'s button wiring. `stop_context_sync`/`on_context_sync_done` also keep delegates — called directly as `panel._method()` in `tests/test_qt_app.py::TestPanelOutputs`. Helpers with no caller outside their own module (`_check_raw_backfill_popup`, `context_check.py`'s three reset/dialog helpers) stay module-private, no delegate. `_stop_btn` (and the other Data-Collection/Data-Management widgets) stay on `PanelOutputs` itself (E-7) — `garmin_app.py`/`garmin_app_standalone.py` access `panel._panel_outputs._stop_btn` directly. |
| `app/outputs/bulk_import.py` *(v1.7.6)* | Import of a Garmin export. `ImportOptionsDialog` asks which parts to import ("Daily values (JSON)" / "Heart-rate series (FIT files)") with Preview, Import and Cancel (the preview exists for both parts since v1.7.6.1; both go to `garmin_data/bulk`); `build_env(path, json_phase, intraday_phase, dry_run)` builds the collector's `env_overrides` (`GARMIN_IMPORT_PATH`, `GARMIN_BULK_PHASES`, `GARMIN_BULK_DRYRUN`); `TRIGGER_VARS` lists everything the import sets in `os.environ` — removed after the run (T3 runs `main()` in the GUI process). The confirmation names that the bulk store is not yet part of backup and mirror. |
| `app/popups/export_data.py`, `app/popups/_export_build.py` | Export Data popup (v1.7.4) — per-adapter grid (Health/Context/Metadata toggles), analogous to `dashboard_create.py`/`_dashboard_build.py`. `_export_build.py` is the worker-thread build backend (`run_export()`). "Save & Add to Daily Sync" persists the selection into `settings["export_auto_run"]`. |
| `app/popups/health_summary.py` | Health Summary PDF popup (v1.7.9.11): selection, check for running jobs and the data folder, worker thread. Calls `dashboards/health_summary_report.py` and `layouts/report_pdf.py` directly, not through `dash_runner`. |
| `app/outputs/export_auto.py` | Runs the saved `export_auto_run` selection from the GUI's Daily Sync chain (v1.7.4) — threaded counterpart to `scheduler/daily_update.py::_run_export()`, called via `panel_outputs._run_export_auto()`. |
| `app/panel_connection.py` | `PanelConnection(QWidget)` — connection dialogs only; indicators delegated to `panel_home.py` (v1.5.4+). **(v1.7.2.3)** Data Management (Restore Data / Silo-Check / Repair / Force Refetch) moved out to `app/panel_outputs.py` — `panel_archive.py`'s call sites (`set_restore_button_state()` etc.) repointed there. Export-to-Mirror and Import-from-Mirror removed (redundant with the existing Daily Actions Mirror popup); Reset Token removed as unused. `_build_ui()` now builds an otherwise-empty layout container. |
| `app/dialog_context_check.py` | `ContextCheckResultDialog(QDialog)` + `ContextCoordinateFixDialog(QDialog)` (v1.7.2.3) — Context-Check findings display (three collapsible `_CollapsibleSection` blocks; Fix button disabled when `bad_coordinates` is empty) and the coordinate-fix flow (Google-Maps-link paste, parsed via `_MAPS_URL_RE`, or per-finding "expected" coordinate; `get_fixes()` builds the `fix_coordinates()` input list). Same rules as `app/dialogs.py`/`app/dialog_force_refetch.py`: no project-module imports besides PyQt6, no business logic beyond selection/parsing state. Opened from `app/panel_outputs.py`'s new "🧭 Context-Check" row. |
| `app/panel_home.py` | `PanelHome(QWidget)` — fixed top area: connection indicators, archive status, device table, Daily Actions (Daily Sync / Mirror / Timer / MCP-Settings); Home tab: Dashboard viewer (v1.6.0+, MCP-Settings button added v1.7 Teilbauauftrag d — jumps to Tab 4, no new dialog/action type, same `_action_btn()` factory as its siblings). |
| `app/panel_chat.py` | `PanelChat(QWidget)` — In-App Chat panel (v1.6.6), fourth tab ("Chat", renamed from "Ollama-Chat" v1.7.2). Composition, no Mixin. Status box (context-file age + Ollama reachability + Start button) always visible; model dropdown/chat history/input unlock only after "Start" — no active chat prep beyond a lightweight reachability ping on tab-open (`garmin_app_base.py::_on_tab_changed`, `index == 3`). Full original concept: `docs/KONZEPT_ollama_chat_panel.md`. **(v1.7.2)** Substantially extended — full session narrative in `CHANGELOG.md`, this entry is the settled architecture. Two independent dropdowns replace the original single-backend design: **Backend** (`ollama` / `magnitude` since v1.7.9.13, which takes the same paths as `ollama` / `cloud` — the latter speaking to Anthropic or OpenAI via `clients/cloud_llm_client.py`, credentials configured on the MCP Server tab) and **Source** (`json` — the original daily-aggregate snapshot, non-streaming plain chat / `mcp` — live MCP tool-calling against the archive). Both lock for the duration of a running session the moment Start succeeds — previously a mid-chat switch only reset history without preventing a live `mcp`-backed conversation from silently mixing with a `json` one — and only unlock again on Stop or a failed Start. Four request shapes depending on the combination: `ollama`+`json` (`clients/ollama_client.py::chat_stream()`, streaming), `cloud`+`json` (`cloud_llm_client.chat_stream()`, streaming), `ollama`+`mcp` (`clients/mcp_tool_chat.py::converse()`, non-streaming turn loop — Ollama's own streaming+tool-calling support is currently unreliable upstream, deliberately not attempted), `cloud`+`mcp` (`clients/cloud_tool_chat.py::converse_stream()`, streaming turn loop — one chat bubble per LLM turn, a short "🔧 Calling `<tool>`…" system line between turns for each tool call). Streaming renders incrementally via `QTextCursor`-based methods (`_chat_start_stream_line()`/`_chat_append_stream_chunk()`) instead of `QTextEdit.append()`, which always starts a new paragraph. Split view (MCP log tail, `_chat_tail_mcp_log()`) shown whenever Source is `mcp`, tailing the same operational log file `clients/mcp_server.py` already writes — no separate logging mechanism. Every completed turn auto-saves the running conversation via `clients/chat_session_store.py` (one JSON file per "New Chat" span); a new "Chat History" button next to Start/Stop opens `app/dialog_chat_history.py`'s `ChatHistoryDialog` to load or delete a saved session — loading locks Backend/Source immediately, before Start is even clicked, and renders the transcript read-only right away; continuing it live still requires a Start click (same reachability checks as any fresh start). "Neuer Chat" / model switch still reset history + system prompt, unchanged in principle. **Post-v1.7.2 fix (garmin_collector-3_experiment):** each of `_chat_on_send()`'s four worker closures (Ollama+`json`, Ollama+`mcp`, Cloud+`json`, Cloud+`mcp`) used to call its lazy-loader functions (`_load_ollama_client()`/`_load_mcp_tool_chat()`/`_load_mcp_client()`/`_load_cloud_llm_client()`/`_load_cloud_tool_chat()`) *before* entering the worker's own `try:` block — an import failure there (a transient environment issue, e.g. antivirus locking a `scripts/clients/*.py` file mid-scan, reproduced in T2) ran completely unguarded, silently killing the background thread with zero `self._app._dispatch(...)` call: the UI stayed on "Waiting for response" forever, no error, no log entry. Root cause found via a real T2 reproduction (Open WebUI hitting the same MCP server worked instantly, ruling out the server/Ollama/network layer entirely) — see `PROTOKOLL_experiment.md`. Fix: each worker's lazy-import calls now sit in their own guarded `try:`/`except Exception` that dispatches to `_chat_on_error()` and returns early on failure, kept deliberately separate from the business-logic `try:` below it — the existing typed `except mcp_client.McpClientError`/`except ollama_client.OllamaError`-style clauses reference those very module names, so if the import binding that name had failed, evaluating the `except` clause itself would raise a fresh `NameError` while Python is still matching the original exception, just as unguarded as the original bug. Each business-logic `try:` also gained a trailing generic `except Exception`, so an unclassified failure inside `converse()`/`converse_stream()`/`chat_stream()` itself (not just at import time) now reaches the UI too, dispatched to `_chat_on_error()` (non-streaming branches) or `_chat_on_stream_error()` (streaming branches, preserving any partial text already rendered) instead of dying silently. **Post-v1.7.2 fix (garmin_collector-3_experiment, Baustein 30):** `_chat_load_system_prompt()` (called on every fresh Start via `_chat_on_models_loaded()`/`_chat_on_cloud_config_loaded()`, both Ollama and Cloud paths) already reset `self._history` on every non-resumed Start — a Stop then Start without an intervening "Neuer Chat" click was, from the model's point of view, already a fresh conversation. It never cleared `self._chat_view` (the visible transcript) though — only `_chat_on_new_chat()` did that — so the old conversation stayed on screen, looking like it was still part of the (actually fresh) one. Found live (maintainer: Stop, Start again, old chat still shown). Fix: `self._chat_view.clear()` added to `_chat_load_system_prompt()`'s non-resume branch, right alongside the existing `self._history = []` reset — the resume branch (loading a saved session) is untouched, since that one deliberately renders the loaded transcript instead of clearing it. |
| `app/panel_diary.py`, `app/diary_entry_editor.py`, `app/dialog_diary_field.py`, `app/dialog_diary_manage.py`, `app/dialog_diary_history.py` *(v1.7.8, removable)* | The "Diary" tab (sixth tab, behind "MCP Server") and its dialogs: calendar, note, favorite rows with entry boxes, "Add field" / "Create field" / "Manage fields", "History", "Restore from backup", search. Reads through `diary_reader`, writes through `diary_writer` and `diary_backup`; full detail in `REFERENCE_DIARY.md` |
| `app/panel_mcp.py` | `PanelMcp(QWidget)` — MCP server settings panel (v1.7 Teilbauauftrag d), fifth tab ("MCP Server"). `get_mcp_settings()`/`load_mcp_settings(s)` pair analogous to `panel_timer.py`'s, fused into `garmin_app_base.py::_collect_settings()` (which starts from `PanelSettings._merged_settings()`, all current settings with the panel's fields on top, v1.7.9.9) — four fields, `mcp_llm_backend`/`base_dir`/`mcp_http_port`/`mcp_headless` (v1.7.0.1 — `mcp_ollama_model` removed, Port and Headless fields added). No `os.environ` write, no subprocess start/stop bridge beyond the Start button below — the Teil b/c architecture decision (GUI-decoupled standalone subprocess) still holds. `_mcp_save()` additionally mirrors all four MCP fields into `garmin_config.MCP_SERVER_CONFIG_FILE` on every save (`_mcp_save_server_config()`) — lets a standalone `mcp_server.exe` discover them without a running GLA instance; write failure is logged only, not a blocking dialog. `_mcp_server_is_running()` (v1.7.0.1) is a TCP-connect probe against `127.0.0.1:MCP_HTTP_PORT` — replaces the PID-lockfile + `tasklist` check the stdio transport required; the "Start MCP Server" button blocks with a warning if the port already answers, regardless of whether the launched process ends up windowed or headless. Cloud backend credentials (provider/model, plus the API key — see below) read and write `garmin_config.MCP_LLM_CONFIG_FILE` directly — first and only GLA-side writer of that file (`clients/mcp_server_gui.py` is a second, standalone-context writer with the same read-merge-write shape, v1.7 Teilbauauftrag f). Embedded in a `QScrollArea` at the tab site in `garmin_app_base.py` — holds more stacked content than reliably fits at low window heights. (v1.7.0.2) New "Extra allowed hosts" checkbox + comma-separated field + live-parsed preview, gating `garmin_config.MCP_EXTRA_ALLOWED_HOSTS_ENABLED`/`_RAW` the same way the Headless checkbox gates `MCP_HEADLESS` — mirrored into `MCP_SERVER_CONFIG_FILE` by the same `_mcp_save_server_config()`. The Headless checkbox's German label (`"Headless starten (ohne Fenster)"`) was translated to English (`"Start headless (no window)"`) in the same pass. **(v1.7.2)** Provider field is now a dropdown sourced from `clients/cloud_llm_client.py`'s `_PROVIDERS` registry instead of free text — closes a silent-typo failure mode; a previously-saved unknown/legacy value is inserted as an extra dropdown item rather than dropped. The API key itself no longer goes into `MCP_LLM_CONFIG_FILE` at all (write-only field dropped along with it) — it is stored in Windows Credential Manager, one entry per provider, via `clients/cloud_credential_store.py`; the key-status label refreshes live for whichever provider is currently selected in the dropdown, not only on load. |
| `clients/ollama_client.py` | Leaf-Node (v1.6.6). Wraps the local Ollama HTTP API (`http://localhost:11434`) — `GET /api/tags`, `POST /api/chat`. Typed exceptions per failure mode (`OllamaUnreachable`, `OllamaTimeout`, `OllamaModelNotFound`, `OllamaContextLimitExceeded`, generic `OllamaError`). No project-internal imports beyond stdlib/`requests`. Used by `app/panel_chat.py`, `app/panel_mcp.py`'s Ollama-model-refresh, and (v1.7 Teilbauauftrag f) `clients/mcp_server_gui.py`'s own Ollama-model-refresh. **(v1.7.2)** `chat()` stays non-streaming, unchanged; `chat_with_tools(model, messages, tools)` added (native `tool_calls` field, plus a content-text-JSON fallback for models that emit an otherwise-correct tool call outside that field — `parse_content_fallback_tool_call()`); `chat_stream()` (plain chat) and `chat_stream()`-with-tools were both evaluated — only plain `chat_stream()` was built, deliberately: Ollama's own streaming+tool-calling combination is currently unreliable upstream (High-severity open Ollama issue — tool calls arrive as one block with no accompanying text under `stream: true`+`tools`), so `chat_with_tools()` has no streaming counterpart, permanently, not a "not yet built" gap. Each addition duplicates rather than touches the already-tested function beside it, same precedent `chat_with_tools()` itself set for `chat()`. |
| `clients/magnitude_client.py` | Leaf-Node (v1.7.9.13), chat backend `"magnitude"`. `is_reachable()`, `list_models()`, `chat_stream()`, `chat_with_tools()` — names and return shapes of `ollama_client.py`, so `app/panel_chat.py` (`_load_local_client()`) and `mcp_tool_chat.converse(client=...)` use either. Chat over the OpenAI-compatible API on `127.0.0.1:10100` (no proxy), model list from `magnitude models list --json` (installed models only), `label()` gives the name and variant from it for the dropdown, the id stays what is sent and saved. `_post()` sends nothing for an id the list does not hold; every answer is checked for the requested model; `finish_reason "length"` and a stream without `[DONE]` raise. Typed exceptions under `MagnitudeError`. Tool arguments and history are translated between the Ollama and the OpenAI shape. Never starts, stops or loads anything itself (Magnitude loads on the first request). |
| `clients/mcp_client.py` | Leaf-Node (v1.7.2). Typed HTTP client for `clients/mcp_server.py`'s own streamable-http endpoint — `is_reachable()`, `list_tools()`, `call_tool(name, arguments)`. Typed exceptions (`McpUnreachable`, `McpTimeout`, `McpToolError`, base `McpClientError`) — the same tool-calling consumer surface `mcp_server.py`'s external clients (Open WebUI, Claude Desktop, ...) use, just from inside the GLA process. Consumed by `clients/mcp_tool_chat.py`/`clients/cloud_tool_chat.py` and directly by `app/panel_chat.py` (to catch `McpClientError` specifically, distinct from a provider-side error). |
| `clients/mcp_process.py` | Leaf-Node (v1.7.2). Start/Stop process control for `clients/mcp_server.py` — `start()`/`stop()`/`is_running()`, same build-context-aware launch-command resolution `app/panel_mcp.py`/`clients/mcp_server_gui.py` already had, now shared rather than duplicated a third time. Used by `app/panel_chat.py`'s Start (recognizes an already-running server, only launches a new one if the `mcp` source is selected and none is reachable) and Stop (pragmatic, not ownership-based — stops the server regardless of who started it), symmetric to `app/panel_mcp.py`'s own Start/Stop pair. **Post-Baustein-23 fix (garmin_collector-3_experiment):** now carries its own `sys.path` bridge to `garmin/` (same one-line pattern `maps/garmin_health_map.py` uses to reach `garmin/`), needed for its `import garmin_config as cfg` (`MCP_HTTP_PORT` default). Previously had none — its only two importers' lazy loaders (`app/panel_chat.py`/`app/panel_mcp.py`'s own `_load_mcp_process()`) only ever add `"clients"` to `sys.path`, never `"garmin"`, so the import silently relied on `garmin/` already being on `sys.path` from `garmin_app_base.py`'s own app-wide startup — true in practice (both loaders only ever run inside the fully-booted GUI app) but never guaranteed by this module itself, unlike every sibling `clients/` module that imports `garmin_config` (see Module path resolution table in `MAINTENANCE_GLOBAL.md`). **Post-Baustein-25 fix (garmin_collector-3_experiment, Baustein 29):** `COMMAND_TIMEOUT` raised 5s → 20s (5s was observed too short on the maintainer's machine — Windows Defender behavior-monitoring overhead on process creation, not netstat/taskkill themselves being slow). `start()` now remembers the launched process's own PID in module-level `_last_started_pid`; `stop()` tries killing that PID first via the new `_kill_pid_tree()` helper (`taskkill /PID <pid> /T /F` — `/T` is required, not optional: a T2 launch goes through `Starte_MCP_Server.bat`, so `Popen().pid` is the cmd.exe/bat host, not the `python.exe` it spawns, and a T3.3 `--onefile` `mcp_server.exe` always runs as a bootloader plus a second, real worker process it launches as its own child — see this file's `mcp_server.py` entry below for that two-process finding — so killing only the remembered PID without `/T` would leave the actual server running while `taskkill` reports success), skipping the `netstat -ano` scan entirely in the common case. Falls back to the pre-existing `netstat`-based lookup if no PID was remembered (server started externally) or the remembered PID is already stale. New `tests/test_mcp_process.py` (13 tests) covers both paths — previously untested; every `app/panel_*.py` test mocked this module wholesale. |
| `clients/mcp_tool_chat.py` | Leaf-Node (v1.7.2). `converse(model, messages, ...) -> dict` — the agentic turn loop of the local backends (v1.7.9.13: `client=` picks `magnitude_client`, default Ollama): `ollama_client.chat_with_tools()` → inspect `tool_calls` → execute each via `mcp_client.call_tool()` (a tool-execution failure is fed back to the model as text, not raised — only the initial `mcp_client.list_tools()` failure propagates) → append the tool result → repeat, capped at `MAX_TOOL_TURNS` (8). Returns `{"content", "messages", "hit_max_turns"}` — `messages` carries the full turn-by-turn history including every tool round-trip, `app/panel_chat.py` replaces its own history with it wholesale rather than appending. `system_prompt` seeded only if `messages` has no existing system entry. Live-verified against a real Ollama + running MCP server; automated coverage in `tests/test_mcp_tool_chat.py` (SDK/HTTP layer mocked). |
| `clients/openai_tool_schema.py` | Leaf-Node (v1.7.2). One function, `to_openai_style_tools(mcp_tools) -> list[dict]` — reshapes `clients/mcp_client.py`'s `list_tools()` result into the `{"type": "function", "function": {"name", "description", "parameters"}}` shape both Ollama and OpenAI expect (Ollama's own tool-calling schema was modeled on OpenAI's) — one converter, not duplicated per consumer. Used by `clients/ollama_client.py::chat_with_tools()` and `clients/cloud_llm_openai.py`'s two `chat_with_tools`/`chat_stream_with_tools` functions. |
| `clients/cloud_llm_client.py` | Cloud LLM dispatcher (v1.7.2). Single entry point `app/panel_chat.py` imports for backend `"cloud"` — mirrors `clients/ollama_client.py`'s role for backend `"ollama"`. `_PROVIDERS = {"anthropic": "cloud_llm_anthropic", "openai": "cloud_llm_openai"}`; `_load_provider()` resolves and imports the matching module lazily. `chat()`/`chat_with_tools()` raise `CloudLlmConfigError` immediately for an unknown provider or missing model/API key, wrap every other failure into one `CloudLlmError` type (so `app/panel_chat.py` never needs a provider-specific `except` clause) — `chat_stream()`/`chat_stream_with_tools()` are generator functions, so that same validation and wrapping is deferred to the caller's first iteration instead of call time; the `try`/`except` inside each streaming function must wrap the `for` loop itself, not just the call that creates the generator, or a failure raised mid-stream would never be caught. Adding a new provider = one `cloud_llm_<name>.py` module (`chat()`, and optionally `chat_with_tools()`/`chat_stream()`/`chat_stream_with_tools()`) + one `_PROVIDERS` line — no `app/panel_chat.py` change needed. |
| `clients/cloud_llm_anthropic.py` | Anthropic provider (v1.7.2) behind `clients/cloud_llm_client.py`. Wraps the official `anthropic` SDK (`anthropic>=1.5,<2`) rather than a hand-rolled `requests` client, so most of Anthropic's own API-surface churn is absorbed by SDK version bumps. `_split_system()` — Anthropic takes the system prompt as a separate top-level parameter, not a `role: "system"` message. `to_anthropic_tools()`/`_history_to_anthropic()` — real two-way translation for `chat_with_tools()`/`chat_stream_with_tools()`: Anthropic's tool schema uses `input_schema` (not `parameters`), tool calls are `tool_use` content blocks embedded in the assistant message (not a separate `tool_calls` field), and tool results go back as a `tool_result` content block inside a *user* message (not a `role: "tool"` message) — a shape genuinely different from OpenAI's/Ollama's, unlike `cloud_llm_openai.py` below. `chat_stream_with_tools()` iterates the SDK's own streaming event union directly (`TextEvent`/`ContentBlockStopEvent`, not the simpler `.text_stream` helper `chat_stream()` uses) — the SDK already assembles a content block's final shape (including a completed `tool_use` block's `input`) by the time its stop event fires, no hand-rolled JSON accumulation needed. Not live-verified against the real API in this build (no API key available) — grounded against the installed SDK's own type stubs. |
| `clients/cloud_llm_openai.py` | OpenAI provider (v1.7.2) behind `clients/cloud_llm_client.py`. Wraps the official `openai` SDK (`openai>=3.14,<4`). No message-shape translation needed — OpenAI's Chat Completions API already takes the same `role: "system"/"user"/"assistant"` list shape `app/panel_chat.py`'s own history and `clients/ollama_client.py::chat()` use; tool schema reuses `clients/openai_tool_schema.py::to_openai_style_tools()` unchanged. `chat_stream_with_tools()` must assemble tool calls by hand, unlike Anthropic's SDK: each streamed chunk's `delta.tool_calls` is a list of fragments keyed by `index`, `.function.arguments` arriving as a JSON string split across many chunks that must be concatenated (not parsed) until the turn ends. Not live-verified against the real API in this build (no API key available) — grounded against the installed SDK's own type stubs. |
| `clients/cloud_tool_chat.py` | Leaf-Node (v1.7.2). Cloud + MCP counterpart to `clients/mcp_tool_chat.py` — deliberately a separate file, not a generalized `converse()`, so that already-tested/live-verified function stays untouched. `converse()` mirrors it exactly, sitting on `cloud_llm_client.chat_with_tools()` instead of Ollama's. `converse_stream()` (Cloud-only, no Ollama+MCP equivalent — see `clients/ollama_client.py`'s entry above) yields a sequence of small events instead of returning one dict: `{"type": "text", "text": ...}` per fragment of the turn in progress, `{"type": "tool_call", "name": ...}` once a turn's tool calls are known (before the next turn's own text begins), `{"type": "final", "messages": [...], "hit_max_turns": bool}` exactly once, last. `app/panel_chat.py` uses the `tool_call` event as the cue to end the current chat bubble and start a new one for the next turn. Provider-agnostic by construction — never imports a `cloud_llm_<provider>.py` module directly, only the dispatcher; `mcp_tools` passed through unmodified every turn, each provider module owns its own schema translation. Not live-verified against a real cloud provider; covered by `tests/test_cloud_tool_chat.py` with `cloud_llm_client` mocked. |
| `clients/chat_session_store.py` | Leaf-Node (v1.7.2; its one project import is `atomic_io`, since v1.7.8.2). Chat session persistence under `<base_dir>/chats/` for `app/panel_chat.py`'s "Chat History" button (`app/dialog_chat_history.py` displays the list; this module owns every file access). One JSON file per conversation — bounded by `app/panel_chat.py`'s own "New Chat" boundary, every completed turn before the next one overwrites the same file (auto-save, no explicit "Save" action). Filename `chat_<timestamp>_<backend>_<datasource>.json`. `save_session()`/`load_session()`/`delete_session()`/`list_sessions()`/`is_resumable()`. `source_hash`: SHA-256 over the raw bytes of `dashboards/health_garmin.json` at save time (content hash, not mtime — an mtime can stay unchanged despite the content changing) — `None` for `mcp`-datasource sessions (always resumable, the data is live at query time) or if the file did not exist at save time. `is_resumable()`: `mcp` always `True`; `json` only if the current file hash still matches the stored one. Atomic writes through `atomic_io` (`.tmp`, soft `fsync`, `os.replace`, five attempts on a locked file; v1.7.8.2). |
| `clients/cloud_credential_store.py` | Leaf-Node (v1.7.2). Cloud LLM API key storage via Windows Credential Manager, one entry per provider (`store_api_key()`/`get_api_key()`) — same `keyring` mechanism `garmin/garmin_security.py` already uses for the Garmin token encryption key (`get_enc_key()`/`store_enc_key()`), same plain "value in, value out" round-trip; no AES/PBKDF2 layer on top, since an API key is a short string, not a multi-field JSON blob. Deliberately a separate module from `garmin_security.py` (that module's own docstring: "No GUI logic. No direct calls to garmin_api or other project modules", and it lives in `garmin/`, the Sole-Write-Authority pipeline package for Garmin data specifically) — this lives in `clients/` instead, alongside the other external-tool/service integrations. Same `KEYRING_SERVICE` ("GarminLocalArchive") as `garmin_security.py`, distinct username per provider (`"cloud_llm_<provider>_api_key"`) so the two never collide. **Post-Baustein-23 fix (garmin_collector-3_experiment):** `_username()` now normalizes (strip + lower) the provider name before building the WCM username — closes a gap where `app/panel_mcp.py`/`clients/mcp_server_gui.py`'s own Save paths only `.strip()`, never `.lower()`, and both insert an unrecognized legacy provider value from `MCP_LLM_CONFIG_FILE` into their dropdown verbatim (pre-dropdown free-text data). Without this, a Save from that state stored the key under a differently-cased WCM username than `app/panel_chat.py`'s normalized read path ever queries — the key looked "missing" to the Chat tab immediately after being saved from the MCP tab. Fixed once at this module's own boundary rather than at each of the three call sites. |
| `app/dialog_docs.py` | `DocViewerDialog(QDialog)` (v1.7.6.4) — the documentation viewer behind `app/panel_home.py`'s Documentation button: non-modal window with a read-only `QTextBrowser`; `markdown=True` renders Markdown (headings, lists, tables, code), otherwise the text is shown as it is in a monospace font; colours from the app window (`BG`, `TEXT`, `TEXT2`, `ACCENT`, `BG3`, `ACCENT2`). Links: `http`/`https` open in the default browser, `#anchor` scrolls, everything else is ignored. No project imports (PyQt6 only), reads no file — `panel_home.py` finds the file (`frozen_paths.doc_path`), reads it as UTF-8 (`errors="replace"`) and hands in the text; if reading or showing fails it logs one warning and uses `os.startfile`. No images, no search, no network. |
| `app/dialog_chat_history.py` | `ChatHistoryDialog(QDialog)` (v1.7.2) — lists saved chat sessions (`app/panel_chat.py`'s "Chat History" button), Load/Delete. Reads/writes nothing itself — `sessions` handed in by the caller via `clients/chat_session_store.py::list_sessions()`; actually deleting a file is the caller's job too, once this dialog returns `("delete", path)`. Delete asks for confirmation (`QMessageBox.question`, same pattern as `panel_archive.py`'s/`panel_outputs.py`'s own destructive actions) before returning. Same rules as `app/dialogs.py`/`app/dialog_force_refetch.py`: no project-module imports besides PyQt6, no business logic beyond selection state, `app` instance passed as parent for theme colors. |
| `clients/mcp_server.py` | Standalone subprocess (v1.7 Teilbauauftrag b), streamable-http transport (`mcp>=1.28,<2`, v1.7.0.1 — replaces the earlier stdio transport), analogous to `scheduler/daily_update.py` — not an in-process thread off `garmin_app_base.py`. Registers `maps/mcp_map.py`'s original six functions as `@mcp.tool()`s, module-qualified calls to avoid name collision, plus a seventh (v1.7.1), `refresh_cache()`, which delegates directly to `clients/mcp_update.py::sync_all()` rather than to `mcp_map.py`. `FastMCP("Garmin Local Archive", host="127.0.0.1", port=cfg.MCP_HTTP_PORT)` — host is hardcoded, never configurable; only the port varies (`garmin_config.MCP_HTTP_PORT`). `sys.path` root anchor (`_SRC_ROOT`, `_GARMIN_DIR`; frozen case additionally registers `clients/` itself, v1.7 Teilbauauftrag f), not `frozen_paths.add_to_path()` — that helper is GUI-context-bound. Logging exclusively to stderr, plus a fixed-path boot log (`_setup_boot_log()`, next to `MCP_SERVER_CONFIG_FILE`, overwritten each run) attached before anything else; the operational log (`_start_operational_log()`, `LOG_MCP_MAX = 30`) lives here and is passed as a callable into `mcp_server_gui.py::run_gui()` (avoids a circular import) since both the windowed and headless paths need it. `main()` still opens the window by default (v1.7.0.1, session decision — the "the window is the server" coupling from Teil f is unchanged, only the transport is new) via `mcp_server_gui.py::run_gui()`; `garmin_config.MCP_HEADLESS` (a config field, not a CLI flag) instead routes to `_run_headless()`, which runs `mcp.run()` directly on this thread with no window at all, analogous to `scheduler/daily_update.py`. **(v1.7.1)** `main()` now calls `_run_startup_sync()` once, before the `MCP_HEADLESS` branch — runs `clients/mcp_update.py::sync_all()` synchronously and logs its result, so both startup paths perform the SQLite-proxy boot sync identically without the call being duplicated into `clients/mcp_server_gui.py`. Its own `import mcp_update` is a flat, absolute import (not `from . import mcp_update`) — this module is invoked as a standalone script, not imported as part of a package, so a relative import would raise `ImportError: attempted relative import with no known parent package`. No PID lockfile — `mcp.run()` raising `OSError` on an already-bound port is the natural "already running" signal, caught and logged instead of crashing (both paths); the same `socket.bind()` pattern additionally guards `sync_all()` itself against a second, parallel boot sync — see `clients/mcp_update.py` entry below. Build: T2 (`clients/Starte_MCP_Server.bat` launcher) and T3.3 (`mcp_server.exe`, `--onefile`, `windowed=False` left unchanged pending a real Windows build test — see `compiler/build_standalone.py`) both integrated as of Teilbauauftrag e/f. (v1.7.0.2) `FastMCP(...)`'s `transport_security` argument is `None` (SDK auto-default, unchanged) unless `garmin_config.MCP_EXTRA_ALLOWED_HOSTS_ENABLED` is set, in which case an explicit `TransportSecuritySettings` is built from the SDK's own three default hosts/origins plus `garmin_config.MCP_EXTRA_ALLOWED_HOSTS` — fixes reachability for MCP clients connecting via a non-localhost hostname (e.g. Open WebUI's Docker container via `host.docker.internal`), which the SDK's DNS-rebinding protection otherwise rejects outright. See `MCP_EXTRA_ALLOWED_HOSTS_ENABLED` entry above. **(v1.7.1.1)** New `_route_query(kind) -> str` — an internal routing decision point all six query tools now call before delegating, placeholder today (always `"sqlite"`, `TODO v1.7.x` for a real cost/staleness heuristic). The `"sqlite"` branch calls the matching new `clients/mcp_sql.py` read function instead of the corresponding `maps/mcp_map.py` function; `query_fit_activities`/`list_available_fields` route through the same decision point but both branches currently call the identical `mcp_map.py` function (no `mcp_sql.get_fit_range()` until `fit_map.py` lands, v1.8; no cache benefit at all for a code-registry read in the latter case). `refresh_cache()` deliberately does not route — a sync trigger, not a data query. New flat `import mcp_sql`, same reasoning as the existing `import mcp_update`. **(v1.7.1.2)** `query_health()`'s `field` argument is now forwarded to `mcp_sql.get_health_range(date_from, date_to, field=field)` — previously silently dropped since `v1.7.1.1`, so the SQLite branch always returned every health field regardless of what was requested. **(v1.7.1.3)** `query_context()`'s `field` argument is now likewise forwarded to `mcp_sql.get_context_range(date_from, date_to, field=field)` — this was a distinct, longer-lived defect from `query_health()`'s: `get_context_range()`'s own signature never accepted a `field` argument at all until this fix, so `v1.7.1.1`'s partial `query_health()` fix never applied here in the first place. **Post-v1.7.2 fix (garmin_collector-3_experiment, Baustein 28):** `_register_embedded_packages()` now also adds the `scripts` root itself (not just `scripts/garmin`, `scripts/clients`, and the synthetic `maps` package) to `sys.path` in the frozen case. `frozen_paths.py`/`version.py`/`build_manifest.py`/`garmin_app_base.py` all live directly at that root; `clients/cloud_llm_client.py` (reached via `mcp_server_gui.py`'s `import cloud_llm_client`, the default non-headless branch) does `import frozen_paths` at module level, which raised `ModuleNotFoundError: No module named 'frozen_paths'` in a real T3.3 run before this fix — `garmin_app_standalone.py`'s own copy of this function had the identical gap, fixed the same way. **Note on Task Manager showing two `mcp_server.exe` processes:** expected `--onefile` PyInstaller behavior, not a bug — the bootloader process unpacks everything to a `sys._MEIPASS` temp folder and launches the real Python process from there as its own child; both share the same executable name. `clients/mcp_process.py::_kill_pid_tree()` (Baustein 29, see that module's own entry above) has to account for this — killing only the bootloader PID without `/T` would leave the real worker (and the port) still alive. **(v1.7.5.4)** `query_raw()` now applies its arguments: `domain` other than `health` returns an error dict, `field` is resolved against the raw-passthrough field list via `_match_field()` (single near-match auto-resolved and marked in `_meta`, otherwise error + `did_you_mean`) and forwarded to `mcp_sql.get_raw_range(..., field=...)`; the checks run before `_route_query()`. See `REFERENCE_MCP.md`. **(v1.7.5.5)** `query_raw()` adds `_meta["hint"]` naming the processed counterpart(s) (`RAW_FIELD_COUNTERPARTS`) for `floors`, `daily_weigh_ins` and `intensity_minutes_data`, with or without values; its tool description names the three pairs and says that an archived day with nothing stored returns `"raw": null` while a day outside the archive has no entry. With the start parameter `--stdio` it serves one client over stdin/stdout instead: no window, no port, no port guard, and no start without a data folder (see `REFERENCE_MCP.md`). |
| `clients/mcp_sql.py` *(v1.7.1, extended v1.7.1.1)* | Pure SQLite data-access layer for the aggregation proxy — schema, connection, typed read/write functions. Twelve tables, among them `mcp_field_registry`, `mcp_health_baselines`, `mcp_diary_days`: `mcp_health_days`/`mcp_context_days`/`mcp_fit_days` (placeholder, stub pattern mirroring `gateway_map._DOMAIN_BROKERS['fit': None]`)/`mcp_day_status` for Form A (daily time series), `mcp_snapshots` for Form B (point-in-time archive metadata — `stats`/`device_table`/`token_log`/`capability_config`, always fully re-fetched, no delta concept), `mcp_structured_logs`/`mcp_recent_logs` for Form C (`quality_log`/`source_api_log` and the three raw-log directories), plus (v1.7.1.1) `mcp_raw_fields` (field-granular raw-passthrough cache, `recheck`/`attempts`/`last_attempt` columns — modelled on `garmin/quality/_maint.py`'s convention but deliberately reimplemented rather than imported, so `clients/` gains no dependency on `garmin/quality/`) and `mcp_raw_day_hashes` (one SHA-256 content hash per day, the change-detection signal `clients/mcp_update.py`'s raw-passthrough sync needs — content hash, not mtime, since a mirror/restore rewriting byte-identical bytes must not register as a change). `mcp_context_days` gained two additional columns in the same session, `complete_sources_json`/`attempted_sources_json`, tracking per-source completeness rather than a single existence flag. New read functions reassemble the day-keyed cache rows into the shapes `maps/mcp_map.py`'s own query functions return: `get_health_range()`/`get_context_range()`/`get_raw_range()` (time-series) and `get_metadata_range()` (routes internally between the `mcp_snapshots` and `mcp_structured_logs`/`mcp_recent_logs` read paths, mirroring `gateway_map._DATE_FILTERABLE_KINDS`'s own kind classification). **(v1.7.1.2)** `get_health_range()` gained a `field: str | None = None` parameter — when given, only that field is assembled, instead of every field the cached day payload holds (previously ignored entirely, since `mcp_server.py` never forwarded its own `field` argument — see that entry above). Also fixed the same session: each cached field's value carries an extra source-name layer (`{"garmin": {"values": ..., "fallback": ..., "source_resolution": ...}}`, mirrored unchanged from `health_map.get()`'s own result shape) that this function previously read straight through, missing "values"/"fallback"/"source_resolution" entirely since those live one level deeper — every field on every day silently produced an empty values list regardless of what the cache held, since the very first `v1.7.1.1` sync. Now reads through whichever single source is present rather than assuming the field's own keys directly, so this stays correct if a second source is ever added upstream. **(v1.7.1.3)** `get_context_range()` likewise gained a `field: str | None = None` parameter, filtering the `{source: {field: {...}}}` structure at the field level (not the source level) — a field name can be registered by more than one source simultaneously (e.g. `wind_speed_max` under both `weather` and `brightsky`, `context_map.py`'s documented naming collision), so filtering keeps every source carrying the requested field rather than collapsing a multi-source field down to one source. Previously this function's signature had no `field` parameter at all, a distinct and longer-lived gap than `get_health_range()`'s (which at least accepted `field` before `v1.7.1.2` fixed its handling) — `mcp_server.py`'s `query_context()` call site had nothing to forward it to even after `v1.7.1.1`. `field=None` preserves the pre-fix unfiltered behaviour. Single module-level, long-lived `sqlite3.Connection` (`check_same_thread=False`, `PRAGMA journal_mode=WAL`) — one per process; the processes that sync are kept apart by the lock of `mcp_update.sync_all()`. Every function raises on failure rather than degrading internally (unlike the `{"data":...,"error":...}` envelope used throughout `maps/`) — `clients/mcp_update.py` is responsible for catching and logging per-unit failures. Database file: `MCP_DB_PATH` above (`BASE_DIR/sqlite/mcp_cache.db`). Pure consumer per the Consumer Invariant (`KONZEPT_mcp_sqlite_proxy_V2.md`) — `garmin_backup.py`/`garmin_mirror.py` never reference this file. **(v1.7.2.3)** New `invalidate_context_day(day, sources)` — clears `complete_sources_json`/`attempted_sources_json` for the given sources **and** pops each one out of `payload_json` itself, so a query during the pending-resync window (see `clients/mcp_update.py` below) returns "no data" for that source instead of a stale, already-known-wrong value. Called only from `_apply_pending_context_resync()`. **(v1.7.5.4)** `get_raw_range()` gained `field: str | None = None`, same filtering principle as `get_health_range()`/`get_context_range()` — only that raw field is assembled; `None` keeps the unfiltered behaviour. |
| `clients/mcp_update.py` *(v1.7.1, extended v1.7.1.1)* | Delta/sync logic — `sync_all()` is the single mechanism called from `clients/mcp_server.py`'s boot sequence, the `refresh_cache()` MCP tool, `exports/export_runner.py` and `scheduler/daily_update.py` (logged at boot, export and daily run; returned to the LLM by `refresh_cache()`) — one mechanism, no second code path; a lock file `sqlite/mcp_sync.lock` keeps processes apart (`SyncBusy`, `SYNC_WAIT_SECONDS`). Broker access exclusively through `maps/mcp_map.py` — never a direct import of `maps/gateway_map.py`/`maps/metadata_map.py`/any domain broker, and never direct filesystem access into `garmin_data/`/`context_data/`; the only crossing point between the `clients/` world and the broker layer is `mcp_map.py`, including for the three filename-only introspection functions (`list_daily_log_filenames`/`list_fail_log_filenames`/`list_recent_log_filenames`) that exist solely for this module's own sync bookkeeping. Health delta via `quality_log.json`'s `last_checked` **(v1.7.1.2, was `last_attempt`)** — `last_attempt` is written only on an actual recheck attempt, which never happened for any day in a healthy archive with no failed/rechecked entries, so the compare-value was `null` for every day and the sync silently synced nothing since `v1.7.1.0`; `last_checked` is written on every upsert (new day or recheck alike) and is therefore never null. The `quality_log`-kind branch of `_sync_structured_log()` below uses the same corrected field. `source_api_log` delta via `max(fetched_at, backfilled_fields values)`, not `fetched_at` alone (an additive backfill only updates the per-field `backfilled_fields` timestamp, never the entry's own `fetched_at`) — unaffected by this fix, already correct. Context delta (v1.7.1.1 rewrite) is now per-source completeness, not existence-only — a day with any of the four context sources still missing from its `complete_sources` set is revisited on the next sync; a source with one prior empty attempt gets exactly one more try, then is accepted as permanently empty (no unbounded retry — a context source either answers with data or with a definitive "nothing here", unlike raw/health's possible-later-availability case). New `_sync_raw_fields()`/`_sync_one_raw_field()` (v1.7.1.1) — field-granular, hash-gated delta for raw-passthrough: a day's cached content hash (`maps/metadata_map.py`'s `get_raw_file_hashes()`, via `mcp_map`) is compared against the freshly-read one; unchanged day → only currently-pending fields re-queried, changed or new day → every currently-registered raw field re-queried, which also covers nachtraegliche Datenlieferung (a GDPR bulk import or silo repair) to a day whose recheck window had already closed, without a separate manual-reset code path. New `RAW_RETRY_WINDOW_DAYS` module constant (v1.7.1.1) — deliberately independent from `garmin_quality.py`'s `GARMIN_INTRADAY_RETRY_WINDOW_DAYS` above, since raw-passthrough fields have no factual link to Garmin's own intraday-availability window. The three raw-log directories get a full filename diff on every sync rather than a delta tied to `mcp_health_days` — a log file's filename-encoded date is the sync timestamp, not necessarily the archived day it reports on. Concurrency: `sync_all(is_boot: bool = False, wait_seconds: float = 0.0)` **(v1.7.1.2, new parameter)** — a `socket.bind()` on `garmin_config.MCP_HTTP_PORT`, held for `sync_all()`'s duration, closes the gap between two parallel `mcp_server.py` boot syncs that would otherwise both start before either process's own `mcp.run()` bind guard could catch it, but now runs only when `is_boot=True`. Previously ran unconditionally on every call including from `refresh_cache()` — by the time that tool can be called at all, `mcp.run()` already legitimately holds the port, so the guard's own bind attempt always failed, making `refresh_cache()` unconditionally error out at runtime (confirmed in live logs, `[WinError 10048]` on every post-boot call). A plain `threading.Lock` (analogous to `garmin_quality.py`'s `QUALITY_LOCK`) serializes overlapping `refresh_cache()` calls after boot — this guard is unaffected by the `is_boot` change and remains identical for all callers. Result dict reports both `*_updated` and `*_failed` counts per data category (v1.7.1.1 additionally: `raw_days_touched`/`raw_fields_failed`) — see `AUDIT_FINDINGS_v1_7_1.md` F-2. Own `import mcp_sql` is a flat, absolute import for the same reason as `mcp_server.py`'s `import mcp_update` — this module is itself loaded via that flat import, so it carries no package context at import time. **(v1.7.2.3)** New `_apply_pending_context_resync(base_dir)`, called from `sync_all()` right after `init_db()`, before `_reconcile_field_registry()` — reads `context_resync_pending` (via `mcp_map`), invalidates each new entry via `mcp_sql.invalidate_context_day()`, then acks it. Pending entries carry a microsecond `marked_at` timestamp; the ack comparison uses the full `(date, source, marked_at)` triple, not just `(date, source)`, and is pruned against the current pending set on every run (`acked &= pending_keys`) — found necessary via a real live-archive round-trip: keying on `(date, source)` alone let a second repair of the same day get silently deduplicated away before this fix (see `CHANGELOG.md` v1.7.2.3, `test_mcp.py` §11g). |
| `clients/mcp_field_registry.py` | Pure-data module (v1.7.2.1, split out of `mcp_server.py` — Codereview Baustein 2.1, extended Baustein 2.2). `FIELD_UNITS`/`HEALTH_FIELD_ALIASES`/`HEALTH_FIELD_AMBIGUOUS`/`CONTEXT_FIELD_ALIASES`/`CONTEXT_FIELD_AMBIGUOUS`/`_CONTEXT_CATEGORY_BUNDLES` — no logic, only data, imported by `mcp_query_common.py`/`mcp_health.py`/`mcp_context.py` below. **(v1.7.5.5)** `RAW_FIELD_COUNTERPARTS` — `{raw field: [processed fields]}` for `floors`, `daily_weigh_ins` and `intensity_minutes_data` (the raw names themselves stay live from `list_raw_fields("health")`); read by `mcp_health.py` and `mcp_server.py`. |
| `clients/mcp_query_common.py` | Shared query-serving helpers (v1.7.2.1, split out of `mcp_server.py`). `_route_query(kind)`, `_get_field_unit(field)`, `_enrich_with_units(result, domain)`, and (v1.7.5.4) `_match_field(field, original_field, candidates)` — the shared `difflib` near-match step, first used by `query_raw()`; fully self-contained, no `mcp`/`mcp_sql`/`mcp_map` dependency, so both `mcp_server.py`'s own four remaining tools and `mcp_health.py`/`mcp_context.py` below can import it without a circular import. **(v1.7.5.5)** `_format_counterparts(counterparts)` — shared wording of processed-counterpart names for `resolve_health_field()`'s raw-field error and `query_raw()`'s `_meta.hint`. |
| `clients/mcp_diary.py` *(v1.7.8.1, removable)* | The three diary tools `list_diary_fields`, `query_diary`, `search_diary_notes` (plain functions, registered by `mcp_server` only when "Diary in MCP" was on at its start), reading `mcp_diary_days`; field finding with near-match and pointers to `query_health`/`query_context`; full detail in `REFERENCE_MCP.md`, "Diary in the MCP cache" |
| `clients/mcp_health.py` | `query_health(field, date_from, date_to, resolution="daily")` (v1.7.2.1, split out of `mcp_server.py`) — the routing/alias/fuzzy-match logic that function had grown, moved verbatim. Registered back onto `mcp_server.mcp` programmatically (`mcp.tool()(query_health)`), not via `@mcp.tool()` at the definition site, to avoid importing `mcp` back from `mcp_server.py`. See `REFERENCE_MCP.md`'s `(v1.7.2.1)` entry. **(v1.7.5.5)** `resolve_health_field()` recognises an exact raw-passthrough field name before the near-match step and returns `is a raw field -- use query_raw`, with the processed counterpart in the text and as `did_you_mean` where `RAW_FIELD_COUNTERPARTS` has one; reaches `baselines`/`anomalies`/`correlate` through the same function. |
| `clients/mcp_context.py` | `_resolve_context_bundle()`, `_fetch_context_field()`, `query_context(field, date_from, date_to, resolution="daily")` (v1.7.2.1, split out of `mcp_server.py`), same programmatic-registration pattern as `mcp_health.py` above. See `REFERENCE_MCP.md`'s `(v1.7.2.1)` entry. |
| `clients/mcp_server_gui.py` | Standalone Tkinter window (v1.7 Teilbauauftrag f) — "the window is the server," coupling unchanged in v1.7.0.1 (window closed = process closed), opened by default by `mcp_server.py::main()` unless `garmin_config.MCP_HEADLESS` is set. `run_gui(mcp_instance, logger, boot_handler, start_operational_log)` starts `mcp_instance.run(transport="streamable-http")` — v1.7.0.1, was `"stdio"` — in a `daemon=True` thread before building the window, then blocks in `root.mainloop()` on the main thread; a bind failure (`OSError`) in that thread is caught and surfaced via a status label + warning dialog shortly after the window appears, rather than crashing silently. `start_operational_log` is passed in from `mcp_server.py` (not imported) to avoid a circular import, since that module already imports this one to call `run_gui()`. Reads/writes `garmin_config.MCP_SERVER_CONFIG_FILE` directly (second writer alongside `panel_mcp.py`'s mirror — see that file's docstring for the documented Sole-Write-Authority exception; `mcp_http_port`/`mcp_headless` replace `mcp_ollama_model` as the fourth/fifth mirrored fields — see below) and `garmin_config.MCP_LLM_CONFIG_FILE` (cloud provider/model, same read-merge-write shape as `panel_mcp.py::_mcp_save_cloud_config()` — **(v1.7.2)** the API key itself goes to Windows Credential Manager instead, via `clients/cloud_credential_store.py`, same as `panel_mcp.py`'s own Provider-dropdown + WCM change, see that entry above). Config fields: LLM backend, archive path, Port, Headless checkbox (v1.7.0.1, new — takes effect on the *next* start, not this running instance), or cloud credentials depending on backend — the Ollama model dropdown and its "Refresh" button are gone (v1.7.0.1, along with `garmin_config.MCP_OLLAMA_MODEL`). Log widget unchanged in shape from v1.7 — `_QueueLogHandler` + `root.after(100, ...)` poll loop, now receiving both this window's own log lines and the server's, since both run in this process again. No restart button since v1.7.9.11 (the earlier self-relaunch could leave no server running): a changed setting takes effect at the next start. (v1.7.0.2) Same "Extra allowed hosts" checkbox/field/preview as `app/panel_mcp.py`, backing the same `garmin_config` constants; also gained a `"🦄  GARMIN LOCAL ARCHIVE"` header label (text/font only, matching `garmin_app_base.py`'s branding — no color-theme or icon changes, deliberately out of scope this session). The Headless checkbox's German label was translated to English alongside `panel_mcp.py`'s. |
| `garmin_app_base.py` | View layer (`GarminApp`) — PyQt6 `QMainWindow`, fixed top (`panel_home`) + `QTabWidget`: Home / Files / Settings / Chat / MCP Server (v1.6.0+, fourth tab added v1.6.6 as "Ollama-Chat", renamed "Chat" v1.7.2, fifth tab added v1.7 Teilbauauftrag d). Settings tab: two-column layout — Settings left (340px), Actions right (flex). `_sheet_arrow` label mirrors `_sheet_combo` visibility (v1.6.0.7). |
| `qwebengine_hardening.py` | Leaf-Node. `harden(view)` — disables `LocalContentCanAccessFileUrls`, `LocalContentCanAccessRemoteUrls`, `JavascriptCanOpenWindows`, `PluginsEnabled`, `JavascriptCanAccessClipboard` on a `QWebEngineView`. `JavascriptEnabled` stays `True` — Plotly dashboards require it. Idempotent — safe to call multiple times on the same view. Called from `panel_home.py` and `garmin_app_base.py` after each `QWebEngineView()` instantiation. |
| `frozen_paths.py` | Leaf-Node. Central frozen-path resolution — replaces previously duplicated `sys.frozen`/`sys._MEIPASS`/`sys.executable` branches (`panel_outputs.py` ×6, `panel_home.py`, the `garmin_live_fetch` call site, doc lookups). Five side-effect-separated functions: `scripts_root()` (root for `garmin/`, `maps/`, `dashboards/`, `layouts/`, `context/` — T3 verified via canonical distinguisher: `dash_runner.py` must actually exist under `scripts/dashboards/`, not just `scripts/` itself), `add_to_path(root, *subs)` (mutates `sys.path` as an explicit, separate step), `doc_path(filename)` (finds bundled docs — `info/` next to the EXE when frozen, three-step dev chain otherwise: repo root → `src/docs/` → `src/scheduler/`; returns `None` if not found, never guesses), `is_t3_standalone()` (v1.7.2.4 — the T3 self-updater build-target gate, a sibling-file check against `daily_update.exe`/`mcp_server.exe`), `is_t2_standard(reference_file=None)` (v1.7.2.4-Nacherweiterung — T2's pendant; the frozen GUI-EXE case resolves the same way as T3's check, but the non-frozen case needs an explicit `reference_file` since `scheduler/daily_update.py` never runs frozen under T2 — `sys.frozen` alone can't tell T2 apart from a T1 dev checkout there). |
| `log_utils.py` | Leaf-Node (v1.6.6.1). One function: `with_timestamp(log_fn)` — wraps a log callback so every message gets a `"%Y-%m-%d %H:%M:%S "` prefix, matching the format `logging.Formatter` uses elsewhere in the project. Pass-through — returns `None` unchanged if `log_fn` is `None`. Deliberately not placed in `garmin/garmin_utils.py` despite that module's own Leaf-Node status — `dashboards/` has zero project-module imports by design, kept independent of `garmin/`; `log_utils.py` sits at the `src/` root instead, alongside `frozen_paths.py`, so `context/context_collector.py` and `dashboards/dash_runner.py` can both import it without creating a cross-domain dependency. Used to fix inconsistent console-log timestamps between the Garmin page (`logging` module) and the Context/Dashboard pipeline (`log_callback(str)`). |
| `process_status.py` | Leaf-Node (v1.7.2.4), one documented exception (see `REFERENCE_GARMIN.md § Documented Exceptions`). `is_mcp_running()` — TCP-connect probe against `127.0.0.1:MCP_HTTP_PORT`, extracted from `app/panel_mcp.py::_mcp_server_is_running()` (which now delegates here) so `scheduler/daily_update.py` can reuse the identical check without importing PyQt6. `write_lock(name)`/`clear_lock(name)`/`is_running(name)`/`get_pid(name)` — a fixed-path PID-lock-file mechanism (`Path.home()/f".garmin_{name}_lock"`) for processes with no port to probe (the GUI, `daily_update.exe`); liveness checked via `ctypes`/`OpenProcess`, not `tasklist`/`netstat` (this project already hit real subprocess-spawn timeouts there, see `clients/mcp_process.py`). Built for the self-updater (T2 + T3) — see `updater.py` below. |
| `updater.py` | Leaf-Node (v1.7.2.4), stdlib only, no project-module imports at all. Client-side logic for the self-updater — T3 first (v1.7.2.4), extended to T2 in a follow-up round (v1.7.2.4-Nacherweiterung). `resolve_release_asset(release_json, asset_name)` — finds a named asset's `browser_download_url` in a GitHub "latest release" API response by exact name (a release carries both the T2 and T3 ZIP side by side; no substring matching). `T2_ZIP_ASSET_NAME`/`T3_ZIP_ASSET_NAME` (+ their `.sha256` pendants) — the only target-specific part; the functions below are target-agnostic. `prepare_update(exe_dir, zip_url, checksum_url)` — downloads the release ZIP, verifies it against its published SHA256 checksum file, extracts it to a sibling `_update_pending/` folder. Fails closed: refuses to apply an update whose release publishes no checksum, rather than applying it unverified; cleans up any stale `_update_pending/` leftover from a previous crashed attempt before starting, and cleans up after itself on any failure. The actual file-swap (waiting for processes to exit, replacing the install, restarting) is a separate, detached PowerShell helper (`updater_helper.ps1`, `-GuiExeName` picks the right EXE per target) — neither the GUI nor `daily_update.exe`/`daily_update.py` can overwrite their own running files while still running. |
| `theme.py` | Single source of truth for all app/dashboard color tokens (v_theme_01). Five built-in themes (`_THEMES` dict), active one read from settings (`active_theme` key, GUI dropdown in Settings tab, v1.7.1.8). Falls back to Theme 1 if the key is missing or invalid. See `REFERENCE_INVARIANTEN.md` → Dashboards / Layouts for the `theme.py` → `garmin_app_settings` coupling this creates in `dash_layout.py` and `layouts/render/live.py` — both import `theme` directly, the only break in `layouts/`'s otherwise strict independence from `app/`. |

`app/panel_settings.py`, `app/panel_archive.py`, `app/panel_timer.py`,
`app/panel_outputs.py` already carry sufficient inline detail in the
Project Structure tree above and are not duplicated here. Two functions of
`panel_settings.py` matter to others (v1.7.9.9): `_merged_settings()`, the start
of everything that saves, and `set_mirror_dir(folder)`, which takes over, shows
and saves a mirror folder chosen elsewhere.

---

## Data folder structure (runtime)

```
BASE_DIR/                       ← user-configured, default: ~/local_archive
├── local_config.csv            ← user location config for context collect
├── dashboards/                 ← Dashboard output (HTML, Excel, JSON, Markdown)
│   └── doctor-report/          ← Health Summary PDFs, one folder per day (v1.7.9.11)
├── encrypted/                  ← Encrypted Dashboard Export output (v1.6.1+) — password-protected _enc.html files
│
├── garmin_data/                ← Garmin pipeline data
│   ├── raw/
│   │   └── garmin_raw_YYYY-MM-DD.json
│   ├── summary/
│   │   └── garmin_YYYY-MM-DD.json
│   ├── bulk/                       ← Bulk store (v1.7.6) — Garmin export data, sole owner garmin_bulk_writer.py
│   │   ├── raw/
│   │   │   └── garmin_bulk_YYYY-MM-DD.json
│   │   ├── aggregates/             ← daily values of the export (v1.7.6.1)
│   │   │   └── garmin_bulk_agg_YYYY-MM-DD.json
│   │   └── source/
│   │       └── <xx>/<sha256>.fit|.json  ← unchanged export files
│   ├── backup/                     ← Backups: garmin_backup.py raw/ + log/, garmin_backup_source.py source/, garmin_backup_bulk.py bulk/ (v1.7.6.2), garmin_migration_snapshot.py migration/ (v1.7.6.3)
│   │   ├── raw/  log/  source/  migration/  diary/   ← diary/: days/ (YYYY-MM/ + diary_backup_YYYY-MM.zip) and master/ (fields.json, fields.previous.json), v1.7.8, diary_backup.py
│   │   └── bulk/
│   │       ├── raw/                ← YYYY-MM/ (open month), bulk_raw_backup_YYYY-MM.zip
│   │       ├── aggregates/         ← YYYY-MM/, bulk_aggregates_backup_YYYY-MM.zip
│   │       └── source/             ← <xx>.zip, one per first two hash characters, never appended to
│   └── log/
│       ├── quality_log.json
│       ├── device_table.json
│       ├── garmin_token.enc
│       ├── daily/
│       ├── recent/
│       ├── fail/
│       └── mcp/                    ← MCP server logs (v1.7)
│           ├── mcp_<timestamp>.log     ← server operational log
│           ├── update/                 ← clients/mcp_update.py sync log (v1.7.1)
│           │   └── mcp_update_<timestamp>.log
│           ├── stdio/                  ← operational log of a server started with --stdio
│           └── sql/                    ← reserved for clients/mcp_sql.py's own log (v1.7.1)
│
├── context_data/                ← External API data (v1.4+)
│   ├── weather/
│   │   └── summary/                 ← daily aggregate — weather has no raw/ (no intraday API data)
│   │       └── weather_YYYY-MM-DD.json
│   ├── pollen/
│   │   ├── summary/                 ← daily aggregate (v1.7.1.11 — renamed from raw/)
│   │   │   └── pollen_YYYY-MM-DD.json
│   │   └── raw/                     ← hourly, timestamped (v1.7.1.11)
│   │       └── pollen_YYYY-MM-DD.json
│   ├── brightsky/
│   │   ├── summary/                 ← daily aggregate (v1.7.1.11 — renamed from raw/)
│   │   │   └── brightsky_YYYY-MM-DD.json
│   │   └── raw/                     ← hourly, timestamped (v1.7.1.11)
│   │       └── brightsky_YYYY-MM-DD.json
│   └── airquality/
│       ├── summary/                 ← daily aggregate (v1.7.1.11 — renamed from raw/)
│       │   └── airquality_YYYY-MM-DD.json
│       └── raw/                     ← hourly, timestamped (v1.7.1.11)
│           └── airquality_YYYY-MM-DD.json
│
├── diary_data/                  ← The diary (v1.7.8, removable) — typed by hand, sole owner diary_writer.py
│   ├── fields.json                  ← the field list (definitions, flags, next_id)
│   └── days/
│       └── diary_YYYY-MM-DD.json    ← one day: note, entries, key snapshot, history
│
└── sqlite/                      ← SQLite aggregation-proxy cache (v1.7.1)
    ├── mcp_sync.lock                ← lock between syncs of different processes
    └── mcp_cache.db                 ← derived, reconstructible from the archive —
                                        see MCP_DB_PATH above. Never touched by
                                        garmin_backup.py/garmin_mirror.py.
```

---

## Build targets

| Target | GUI entry point | Daily Sync entry point | Build script | Python on target |
|---|---|---|---|---|
| 1 — Dev | `garmin_app.py` | `python scheduler/daily_update.py` | — | Required |
| 2 — Standard EXE | `garmin_app.py` | `Starte_Daily_Sync.bat` (ZIP root) | `compiler/build.py` | Required |
| 3.1 — Standalone GUI | `garmin_app_standalone.py` | — | `compiler/build_standalone.py` | Not required |
| 3.2 — Standalone headless | — | `daily_update.exe` | `compiler/build_standalone.py` | Not required |
| 3.3 — Standalone MCP server | `mcp_server.exe` (started on demand, `panel_mcp.py`/`clients/mcp_process.py`) | — | `compiler/build_standalone.py` | Not required |

`build_combined_zip()` in `compiler/build_standalone.py` packs T3.1 +
T3.2 + T3.3 flat into one `Garmin_Local_Archive_Standalone.zip` — all
three EXEs are siblings in the same install folder on the user's
machine (this shape is why the v1.7.2.4 self-updater treats them as
one unit, see `CHANGELOG.md`). **v1.7.2.4** also adds
`updater_helper.ps1` to that same ZIP and writes a
`.zip.sha256` checksum file alongside it. **v1.7.2.4-Nacherweiterung**
does the same for Target 2's ZIP — `compiler/build.py`'s `build_zip()`
now also bundles `updater_helper.ps1` and writes a `.zip.sha256`
checksum file, so both distributed targets can self-update.

`compiler/build_all.py` runs `run_tests.ps1` (all suites, one list) before the build. After both targets complete, `test_build_output.py` runs as a post-build gate.
`compiler/build_manifest.py` is the single source of truth for all script lists.

**Variant A and variant B (v1.7.9.7):** one source tree, two builds. `garmin/build_variant.py` holds the constant `BUILD_VARIANT` (`"A"`, the default: the `garminconnect` library as before; `"B"`: the official Personal API with the user's own key); `python compiler/select_variant.py A|B|--check` writes it, and `REQUIREMENTS_BY_VARIANT` names the matching requirements file (`requirements.txt` or `requirements-personal.txt`). Since v1.7.9.8 the build knows the variant: `build_all.py` builds A in the working folder and B from a copy in `%TEMP%` (`build_b.py`), with a package profile (`build_manifest.hidden_imports(variant, target)`), a venv (`build_venv.venv_dir_for`) and file names (`updater.release_names(build_variant.asset_suffix())`, `"_personal_API"` for B) per variant; the working folder stays on A. `run_tests.ps1 -Variant B` runs the B suites. `run_T1_B.bat` starts a copy of the program in variant B for a test.

**Post-v1.7.2 (garmin_collector-3_experiment, Bausteine 27/31/32/33):** both `compiler/build.py`'s and `compiler/build_standalone.py`'s `build_exe()` now invoke PyInstaller from a shared, isolated venv (`compiler/build_manifest.py::BUILD_VENV_DIR`, `D:\Garmin\.venv_gla`) instead of `sys.executable` — `ensure_build_venv()` creates it on first use, installs `requirements.txt` + PyInstaller into it, and reuses it afterwards. Prevents a package installed globally for a different project on the same build machine from being swept into a GLA build (root cause of a >8 GB T3 ZIP, see `CHANGELOG.md`). New `compiler/build_gui.py` ("🦄 Garmin Local Archiv Builder", `bat/run_build_gui.bat`) wraps the manual "copy working dir into a build folder, then run `build_all.py`" workflow into one Tkinter window with a live, elapsed-time-stamped log — not a new build target, just a GUI front end for the existing `build_all.py` sequence (`build_all.py`, whose pre-build gate runs `run_tests.ps1`). Verified end-to-end on a real Windows build. **(v1.7.3.2)** `ensure_build_venv()` itself used to be two identical copies, one in each of `build.py`/`build_standalone.py` — now lives once in `compiler/build_venv.py`, both scripts call `build_venv.ensure_build_venv(root, step=...)`; `step` is each script's own progress-print prefix ("1/4" vs "1/3" — the two scripts have a different total step count, unrelated to this change).

**v1.7.3.4 — GitHub Actions CI/CD:** `build_all.py`'s script body lives in a `main()` function now (was directly under `if __name__ == "__main__":`), so it can be imported — behavior is otherwise unchanged for a local `python build_all.py` run. `compiler/build_venv.py::ensure_build_venv()` reads an optional `GLA_BUILD_VENV_DIR` env var before falling back to `build_manifest.BUILD_VENV_DIR`, so CI never touches the local dev machines' hardcoded `D:\Garmin\.venv_gla`. New CI-only entry point `compiler/build_all_github.py` has two commands, one per job of the workflow (v1.7.9.9.1): `build` calls `build_all.main()` unchanged and needs no token; `publish <folder>` runs only after a successful build, checks the files again (`build_b.check_release_files`) and publishes a GitHub Release (tag `vX.Y.Z` from `version.py`, set on the built commit `GITHUB_SHA`) with the eight `build.py`/`build_standalone.py` outputs as assets (v1.7.9.8: A and B; created as a draft, published after all uploads, deleted on a failed upload); never imported by any local build script. Four new workflows under `.github/workflows/`: `test-suite.yml` (runs `run_tests.ps1` on every push to `main`, `windows-latest`), `vulture-check.yml` (dead-code gate, `check_vulture.py`'s exit code), `cve-check.yml` (report-only: findings never fail it; with `--strict`, v1.7.9.9.1, a check without a result does), `build-release.yml` (`workflow_dispatch`-only — manual, one click, not every push cuts a release). See `CHANGELOG.md` for the full list and the path-separator/encoding bugs the first real runs surfaced.
