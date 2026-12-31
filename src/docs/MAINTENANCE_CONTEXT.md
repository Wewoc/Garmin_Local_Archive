# Garmin Local Archive — Context Pipeline Maintenance Guide

Maintenance, debugging, and extension guide for the external API collect pipeline (`context/` + `maps/`).
For build and release process see `MAINTENANCE_GLOBAL.md`.
For complete function reference see `REFERENCE_CONTEXT.md`.

---

## Pipeline architecture

```
GUI "API Sync" Button
  └── context_collector.run(settings, stop_event)
        ├── _ensure_csv()               → creates local_config.csv if missing
        ├── _resolve_date_range()       → reads quality_log for date range
        ├── _load_csv()                 → reads local_config.csv
        ├── _build_location_map()       → {date: (lat, lon)} with CSV + GUI fallback
        ├── _split_into_segments()      → contiguous segments per location
        └── per segment, per plugin:
              context_api.fetch()       → external API call (Open-Meteo or Brightsky)
              context_writer.write()    → context_data/

Dashboard specialists
  └── context_map.get(field, date_from, date_to)
        ├── weather_map.get()           → reads context_data/weather/summary/    (no raw/)
        ├── pollen_map.get()            → reads context_data/pollen/summary/     or raw/, by field name
        ├── brightsky_map.get()         → reads context_data/brightsky/summary/  or raw/, by field name
        └── airquality_map.get()        → reads context_data/airquality/summary/ or raw/, by field name
```

**v1.7.1.11 — two possible read paths per source (except weather).** Which
folder a `get()` call reads from is decided by the field name itself, not by
the `resolution` parameter: a `_series`-suffixed field reads `raw/`
(hourly, timestamped), any other registered field reads `summary/` (daily
aggregate — the pre-v1.7.1.11 `raw/` meaning, relocated and renamed).
`weather` is unaffected — it has no `_series` fields and no `raw/` folder,
Open-Meteo Weather delivers no intraday data.

### Module ownership

| Module | Sole write authority |
|---|---|
| `context_writer.py` | `context_data/` (all subfolders — `summary/` and `raw/`, v1.7.1.11); writes through `atomic_io` since v1.7.8.2 (soft `fsync`, five attempts on a locked file), also the pending marker (`write_file`) |

`context_silo_repair.py` (v1.7.2.3) does not own any write path itself —
it repairs flagged days by calling `context_api.fetch()` +
`context_writer.write()`/`write_file()`, same as any other caller. This
keeps the sole-write-authority invariant intact even though the repair
flow lives outside `context_collector.run()`'s normal loop.

### Invariants

- `maps/` modules never write files — routing and reading only
- `context/` modules never call dashboard code
- `context_map.py` never calls external APIs directly — reads local files only
- Plugins contain NO executable logic — metadata only
- `context_writer.py` is the only module that creates files in `context_data/`
- `context_api.fetch()` never raises — `OSError` caught in `_fetch_chunk()` (returns `None`); `fetch()` returns `{"summary": {}, "raw": {}}` on network failure (v1.7.1.11 — was a bare empty dict before the raw/summary split)
- `context_collector.run()` never raises — `Exception` caught around fetch+write block (`failed += 1`); always returns a result dict
- `context_writer.already_written()` is a two-stage check for plugins that declare `RAW_OUTPUT_DIR` (pollen/brightsky/airquality): a day counts as written only if both `summary/` and `raw/` files exist (v1.7.1.11)
- `context_silo_check.py` never writes files — read-only, mirrors `garmin_silo_check.py`'s Leaf-Node precedent (v1.7.2.3)
- A `bad_coordinates` finding means the archived *values* are wrong for that location, not just the coordinate label — `context_silo_repair.fix_coordinates()` always does a real re-fetch, never a metadata-only patch (v1.7.2.3)
- The MCP resync pending marker (`CONTEXT_RESYNC_PENDING_FILE`) is keyed by `(date, source, marked_at)`, not just `(date, source)` — a second repair of the same day before the first has been synced must produce a distinguishable new entry, not be silently deduplicated away (v1.7.2.3, found via a real live-archive round-trip, see `CHANGELOG.md`)

---

## `test_local_context.py`

Check and section totals are tracked in `docs/METRICS.md` (`test_local_context.py`) — not restated here to avoid drift. `write_file()` (v1.5.6) is a thin atomic wrapper, tested implicitly via import round-trip; no dedicated section.

**airquality_plugin / `_parse_hourly_to_daily` coverage:** sections C and D, `check()`-based like the rest of the file — counted in the normal `docs/METRICS.md` total. (Previously these existed as standalone pytest-style functions placed after the `summary()` call; unreachable under any invocation, since `summary()` calls `sys.exit()` at module level and Python must finish executing the whole module — including that exit — before pytest or the script runner ever sees them. Fixed 2026-09-25, see `changelog/anchor_delivery_testsuite-rework-a2-dead-tests.md`.)


```bash
python tests/test_local_context.py
```

### What is tested

When to run

After any change to: `context_collector`, `context_api`, `context_writer`, `weather_plugin`, `pollen_plugin`, `brightsky_plugin`, `weather_map`, `pollen_map`, `brightsky_map`, `context_map`, or context-related constants in `garmin_config`.
2. `weather_plugin` — all metadata attributes present and correct
3. `pollen_plugin` — all metadata attributes present, `AGGREGATION = "daily_max"`
4. `brightsky_plugin` — all metadata attributes present, `FETCH_ADAPTER = "brightsky"`, `AGGREGATION_MAP` keys and methods correct, no `AGGREGATION` string
5. `context_writer` — write, file content, already_written; empty dict input → written=0
6. `context_api` — `_parse_daily()`, `_parse_hourly_to_daily_max()`, `_parse_brightsky()` (mean/sum/max/mode, null values); `fetch()` with mocked network, `skip_dates` exclusion, network error → empty dict
7. `context_api` — `fetch()` with mocked network, `skip_dates` exclusion, network error → empty dict
8. `weather_map` — field resolution, fallback=True for intraday, KeyError for unknown
9. `pollen_map` — field resolution, fallback=True for intraday, KeyError for unknown
10. `brightsky_map` — field resolution, condition field (string), fallback=True for intraday, KeyError for unknown
11. `context_map` — routing to all three sources, unknown field returns `{}`, `list_sources()`, `list_fields()` for all sources
12. `context_collector` — CSV helpers: `_ensure_csv()`, `_load_csv()`, `_build_location_map()`, `_split_into_segments()`; malformed CSV row skipped
13. `context_collector` — `run()` with mocked archive + network for all three plugins, skip on second run, stop event, no-location error, empty archive error, network error → dict returned
14. `context_collector._consume_context_resync_ack()` (v1.7.2.3) — ack/pending comparison by `(date, source, marked_at)`, marker cleared once fully acked, no-op when no marker exists; **14i** regression: a stale ack entry with an old `marked_at` must not remove a freshly re-marked pending entry
15. `context_silo_check.check_context_archive()` (v1.7.2.3) — missing-day detection, coordinate plausibility (haversine) against configured location, default-radius edge cases, malformed/missing CSV entries
16. `context_silo_repair.fix_coordinates()` (v1.7.2.3) — real re-fetch via mocked network, `marked_at` set on first repair and changed on a repeat repair of the same day

**Section B — `garmin_backup` (v1.5.1+, extended v1.5.4.3):**
- backup_raw, consolidate, backup_quality_log, restore, check_raw_integrity, restore_raw_days, _zip_contains
- **v1.5.4.3 additions:** `backfill_raw` Bug 1: ZIP exists but file missing → still copied; `check_raw_backfill_needed` Bug 2: same guard → count correctly > 0; `_consolidate_raw_months` Bug 3: ZIP + directory coexist → files appended, directory removed
- **v1.7.5.6 additions** (`test_local_context.py` Section B): `backup_raw` of a day in a completed month is consolidated into the monthly ZIP right away (before: the file stayed in the month folder); the "current month not zipped" check uses its own open month (2024-04). The new backup-refresh checks live in `test_backup.py` (4f3/4f4)

### What is NOT tested

- Live API calls (Open-Meteo or Brightsky) — always mocked
- GUI integration (API Sync button)
- Geocoding flow

### When to run

After any change to: `context_collector`, `context_api`, `context_writer`, `weather_plugin`, `pollen_plugin`, `brightsky_plugin`, `airquality_plugin`, `weather_map`, `pollen_map`, `brightsky_map`, `airquality_map`, `context_map`, `context_silo_check`, `context_silo_repair`, or context-related constants in `garmin_config`.

---

## Adding a new context source (plugin)

1. Create `context/new_source_plugin.py` with all required metadata attributes (see `REFERENCE_CONTEXT.md`)
   - If the source uses the Open-Meteo API with uniform aggregation: no `FETCH_ADAPTER`, no `AGGREGATION_MAP` needed — `_parse_hourly_to_daily_max` applies
   - If the source uses the Open-Meteo API with field-specific aggregation: set `AGGREGATION_MAP` — `context_api.py` routes to `_parse_hourly_to_daily()` automatically via `hasattr` check
   - If the source uses a different API: set `FETCH_ADAPTER = "new_source"` and add a parse branch + `_fetch_chunk` params block to `context_api.py`
2. Add to `_PLUGINS` list in `context/context_collector.py`:
```python
   from . import new_source_plugin
   _PLUGINS = [weather_plugin, pollen_plugin, brightsky_plugin, airquality_plugin, new_source_plugin]
```
3. Add `OUTPUT_DIR` override to the `base_dir` block in `context_collector.run()`:
   ```python
   new_source_plugin.OUTPUT_DIR = base / "context_data" / "new_source" / "raw"
   ```
4. Create `maps/new_source_map.py` with `get()` and `list_fields()`
5. Register in `maps/context_map.py`:
   ```python
   from . import new_source_map
   _SOURCES = {..., "new_source": new_source_map}
   ```
6. Add `cfg.CONTEXT_NEW_SOURCE_DIR` to `garmin_config.py`
7. Add to `build_manifest.py` `SHARED_SCRIPTS` and `SCRIPT_SIGNATURES_BASE`
8. Add tests to `tests/test_local_context.py`

`context_writer.py` never requires changes — it writes whatever `context_api.fetch()` returns, blind to source.
`context_api.py` only requires changes if the new source uses a different API structure than Open-Meteo.

---

## Location config (`local_config.csv`)

Auto-created at `BASE_DIR/local_config.csv` on first API Sync if not present.

**Fallback chain per date:**
1. CSV entry covering the date → CSV coordinates
2. No CSV entry → GUI setting (`context_latitude` / `context_longitude`)
3. GUI setting = 0.0/0.0 → collect aborted with error message

**Editing the CSV:** Open in Excel or any text editor. No comment lines — header row directly followed by data. A `local_config_README.txt` in the same folder explains the format. Rows with missing or invalid coordinates are silently skipped. Overlapping date ranges: first matching row wins.

**Location setup:** GUI Settings → CONTEXT → paste Google Maps URL → "📍 Set Location" extracts lat/lon automatically and saves to settings. For travel entries: add rows manually in the CSV with the correct date range and coordinates.

---

## API details

### Open-Meteo Weather

- Historical: `https://archive-api.open-meteo.com/v1/archive`
- Recent: `https://api.open-meteo.com/v1/forecast` (with `past_days`)
- Switch point: `HISTORICAL_LAG_DAYS = 5` days before today
- Resolution: daily
- Chunk size: 365 days per call

### Open-Meteo Air Quality (pollen)

- Endpoint: `https://air-quality-api.open-meteo.com/v1/air-quality`
- Resolution: hourly — aggregated to daily max by `context_api._parse_hourly_to_daily_max()`
- Chunk size: 30 days per call (tighter API limits)
- Aggregation: daily max = highest hourly reading per day per field

### Open-Meteo Air Quality (airquality)

- Endpoint: `https://air-quality-api.open-meteo.com/v1/air-quality`
- Resolution: hourly — aggregated to daily mean by `context_api._parse_hourly_to_daily()`
- Aggregation: daily mean = arithmetic mean of all hourly readings per day per field
- Fields: `pm2_5`, `pm10`, `european_aqi`, `nitrogen_dioxide`, `ozone`
- Chunk size: 30 days per call
- No API key required.

### Brightsky DWD

- Endpoint: `https://api.brightsky.dev/weather`
- Resolution: hourly — aggregated to daily values per field by `context_api._parse_brightsky()`
- Aggregation: field-specific — mean / sum / max / mode per `brightsky_plugin.AGGREGATION_MAP`
- Chunk size: 30 days per call
- Historical: from 2010-01-01. Germany only (DWD station coverage).
- No API key, no rate limit documented — 0.5s polite delay applied between chunks.

### Rate limiting

All APIs are free for non-commercial use with no authentication. `context_api.py` adds a 0.5s polite delay between chunk calls (`time.sleep(0.5)`). If rate limiting occurs, increase `CHUNK_DAYS` or add a longer delay.

---

## `maps/` architecture principles

`maps/` contains routing only — no data collection, no file writes, no API calls.

| What maps/ does | What maps/ does NOT do |
|---|---|
| Read locally archived files | Write any files |
| Route field requests to source-specific resolvers | Call any external API |
| Return neutral dicts to specialists | Know anything about dashboard layout |

**Architecture violation check:** If an API-internal field name (e.g. `temperature_2m_max`, `birch_pollen`, `wind_gust_speed`) appears outside its own `*_map.py`, that is an architecture violation. Generic names (`temperature_max`, `pollen_birch`, `wind_gust_max`) should appear everywhere else.

---

## Debugging

### No data returned for a date

1. Check if file exists in the relevant source folder — `summary/` for a
   daily field, `raw/` for a `_series` field (v1.7.1.11 — weather has no
   `raw/`):
   - `context_data/weather/summary/weather_YYYY-MM-DD.json`
   - `context_data/pollen/summary/pollen_YYYY-MM-DD.json` or `pollen/raw/pollen_YYYY-MM-DD.json`
   - `context_data/brightsky/summary/brightsky_YYYY-MM-DD.json` or `brightsky/raw/brightsky_YYYY-MM-DD.json`
   - `context_data/airquality/summary/airquality_YYYY-MM-DD.json` or `airquality/raw/airquality_YYYY-MM-DD.json`
2. If missing: run API Sync — check for location configured (not 0.0/0.0)
3. Check `local_config.csv` for the date range — correct coordinates?
4. For Brightsky: location must be within Germany bounding box (lat 47.2–55.1, lon 5.8–15.1) — outside this range, `brightsky_plugin` is skipped automatically and a log entry is written
5. Check the API directly with the coordinates

### `context_map.get()` returns empty dict

The field is not registered in any of the registered `_FIELD_MAP`s (`weather_map`, `pollen_map`, `brightsky_map`). Add it or check the field name spelling.

### `context_collector.run()` returns `"error"` key

Two possible causes:
- `"Location not configured"` — set coordinates in GUI settings
- `"Archive empty"` — run Garmin sync first to populate `quality_log.json`

### Wrong coordinates for a date

Edit `local_config.csv` — add or update the row covering that date range. Delete the affected files in `context_data/` and re-run API Sync to refetch with correct coordinates.

### Context-Check (v1.7.2.3)

A day the Context-Check flags under `bad_coordinates` is not a display
glitch — the archived values themselves were fetched at the wrong
location. Use Data Collection → Context-Check → 🔧 Fix, either paste a
Google Maps link (parsed via `_MAPS_URL_RE`) or use each finding's own
"expected" coordinate. The fix triggers a real re-fetch, not a label
patch.

**After a fix, an MCP query may still show old/no data for a while:**
the repair marks the day/source pending (`CONTEXT_RESYNC_PENDING_FILE`);
it is only picked up on the next cache sync (server start, the
`refresh_cache()` tool, a data export or the daily sync) — see `REFERENCE_MCP.md`. During that window a
query returns "no data" for the affected source (not the stale old
value, since v1.7.2.3) rather than the already-correct new value.
