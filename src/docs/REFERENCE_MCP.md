# Garmin Local Archive — MCP Server Reference

Technical reference for the MCP Server (`clients/mcp_server.py`,
`maps/mcp_map.py`) — the standalone MCP protocol layer that exposes
archived data to LLM clients. See `REFERENCE_BROKER.md` for the
underlying Broker Layer (`health_map`/`context_map`/`gateway_map`) this
server sits on top of, and `REFERENCE_GLOBAL.md` for shared paths,
constants, and project structure. Decision history, rejected
alternatives, and test-run numbers for the mechanisms below live in
`CHANGELOG.md`, not here.

---

## Scope

This file covers seven modules:
- `maps/mcp_map.py` — thin protocol translation onto `gateway_map`.
- `clients/mcp_server.py` — MCP tool registration, transport, routing entry point.
- `clients/mcp_query_common.py` — shared query-serving helpers (`_route_query`, `_get_field_unit`, `_enrich_with_units`, `_match_field`, `_format_counterparts`).
- `clients/mcp_field_registry.py` — the field-unit and alias/ambiguity registries and the raw-field counterpart table.
- `clients/mcp_health.py` — `query_health()`.
- `clients/mcp_context.py` — `query_context()`, `_resolve_context_bundle()`, `_fetch_context_field()`.
- `clients/mcp_stats.py` — `baselines()`, `anomalies()`, `gaps()`, `correlate()` (v1.7.5).

---

## Tools at a glance

| Tool | What it does |
|---|---|
| `query_health` | Daily health metrics (e.g. sleep, stress, heart rate, body battery) for a date or date range |
| `query_context` | Weather, pollen and air-quality data for a date or date range |
| `query_fit_activities` | FIT activity data — *planned, not yet available* (see `ROADMAP.md`, "FIT Pipeline") |
| `query_raw` | Archived data as stored in `raw/`, without value extraction — for list and event fields (e.g. nutrition logs, lifestyle logging) that the other tools cannot reduce to a daily value; health domain only. Floors, weigh-ins and intensity minutes exist both ways: `query_health` holds the daily value, and the two tools point to each other |
| `get_archive_metadata` | Archive coverage and quality info (date ranges, missing days, data quality) |
| `list_available_fields` | Which fields the archive actually contains, per domain |
| `refresh_cache` | Rebuilds the server's local query cache on demand, e.g. right after a sync |
| `baselines` | A health field's rolling 90-day average and normal range, day by day |
| `anomalies` | Days (or multi-day streaks) where a health field broke from its own recent pattern |
| `gaps` | Days with no usable data in a given domain and date range |
| `correlate` | How closely two fields move together over time — any combination of health and context, with optional lag (e.g. "does X today predict Y a few days later") |

With "Diary in MCP" switched on (off by default), three more tools read your own diary: `list_diary_fields`, `query_diary`, `search_diary_notes` — see `REFERENCE_DIARY.md`.

---

## `mcp_map.py` — MCP protocol translation

```python
from maps.mcp_map import query_health, query_context, query_fit_activities, \
    query_raw, get_archive_metadata, list_available_fields
```

Thin delegation to `gateway_map.get()`/`get_raw()`/`get_metadata()` —
`mcp_map.py` owns no data, no state, no MCP-SDK dependency, and is fully
testable without a running MCP server (`tests/test_mcp.py`). Tool
granularity is domain-named, not a 1:1 wrapper around `gateway_map`
parameters — one function per domain (`query_health`/`query_context`/
`query_fit_activities`) rather than a single generic `query(domain=...)`,
so a domain typo is a Python-level caller error (wrong function name)
instead of a silent runtime string mismatch.

```python
query_health(field, date_from, date_to, resolution="daily") -> dict
# {"health": <gateway_map.get(..., domain="health")["health"]>, "_meta": {...}}
# (v1.7.6) intraday entries of heart_rate_series carry "series_source"
# ("api" | "bulk" | None, see REFERENCE_BROKER.md); the SQLite cache keeps it unchanged.

query_context(field, date_from, date_to, resolution="daily") -> dict
# {"context": <gateway_map.get(..., domain="context")["context"]>, "_meta": {...}}

query_fit_activities(field, date_from, date_to, resolution="daily") -> dict
# {"fit": <gateway_map.get(..., domain="fit")["fit"]>, "_meta": {...}}
# Until garmin_fit_map.py lands: {"fit": {"error": "domain not yet
# available"}, "_meta": {...}} — gateway_map's existing unregistered-domain
# handling, no FIT-specific code path here.

query_raw(field, date_from, date_to, domain=None) -> dict
# gateway_map.get_raw() result + "_meta" key added; for the three raw fields
# with a processed counterpart, "_meta.hint" names it (v1.7.5.5)

get_archive_metadata(kind, date_from=None, date_to=None) -> dict
# gateway_map.get_metadata(kind, date_from, date_to) result, unchanged —
# no "_meta" weekday block (that concept is specific to the time-series
# query_*() functions above). date_from/date_to are a plain date-RANGE
# FILTER, not a time-series "resolution" — only five of the nine
# LLM-facing kinds honor them ("quality_log", "source_api_log",
# "daily_logs", "fail_logs", "recent_logs"); the other four ("stats",
# "device_table", "token_log", "capability_config") ignore both
# arguments. Omitting both on a filterable kind returns the last 30 days
# (anchored on the latest available date, not on today) plus a "note"
# field explaining that, on the live path only — see the SQLite-routing
# caveat under `clients/mcp_server.py` below.

list_available_fields(domain=None) -> dict
# {"domains": [...], "metadata_kinds": [...],
#  "fields": {"health": {...}, "context": {...}, "fit": []}}
# "metadata_kinds" lists only the nine LLM-facing kinds
# (gateway_map.list_metadata_kinds(include_internal=False)) — the six
# kinds registered for the SQLite proxy's internal sync (the three
# *_filenames kinds, raw_file_hashes, context_resync_pending and, since
# v1.7.6.6, summary_schema_state) are left out,
# since get_archive_metadata() rejects them on the SQLite path (v1.7.5.1).

# Internal sync use only, NOT registered as MCP tools in
# clients/mcp_server.py — clients/mcp_update.py is the only intended
# caller, an LLM has no use for a raw filename list. Same
# thin-delegation, no-"_meta"-block pattern as get_archive_metadata()
# above.
list_daily_log_filenames(date_from=None, date_to=None) -> dict
list_fail_log_filenames(date_from=None, date_to=None) -> dict
list_recent_log_filenames(date_from=None, date_to=None) -> dict
get_raw_file_hashes(date_from, date_to) -> dict
# gateway_map.get_metadata("raw_file_hashes", date_from, date_to)

list_raw_fields(domain=None) -> dict
# gateway_map.list_raw_fields(domain) — same shape as that function's
# own contract, passed through unchanged. Distinct from
# list_available_fields() above: that function's "fields" key never
# includes raw-passthrough fields at all ("fit" is always an empty list;
# raw-passthrough is a structurally separate registry — see
# REFERENCE_GARMIN.md, "Raw-passthrough fields").
```

**`_meta` block** — attached to every date-ranged query response
(`query_health`/`query_context`/`query_fit_activities`/`query_raw`), built
by `_build_meta(date_from, date_to)`:

```python
{
    "date_from_iso":      str,   # "2026-08-01"
    "date_from_readable": str,   # "August 01, 2026"
    "date_to_iso":         str,
    "date_to_readable":    str,
    "weekdays": {                # one entry per calendar day in range
        "2026-08-01": "Saturday",
        "2026-08-02": "Sunday",
        # ...
    },
}
```

One entry per calendar day, not per data point — at intraday resolution
the latter would repeat the same weekday string thousands of times.
Addresses a documented LLM failure mode (miscalculating weekdays from a
bare ISO date).

**Error behaviour** — identical principle to `gateway_map.py`, never
raises for data-availability reasons:
- Degraded `{"error": ...}` results from `gateway_map` are passed through
  unchanged, nested under the domain/result key — a normal successful
  return with an `error` field in the payload, not an exception.
- `gateway_map.get()`'s `ValueError` for a genuinely unknown domain string
  cannot occur via `query_health`/`query_context`/`query_fit_activities` —
  domain is fixed per function, not caller-supplied.
- `query_raw()` raises `ValueError` if `domain` is set to an unknown
  string — passed through unchanged from `gateway_map.get_raw()`.
- `get_archive_metadata()` raises `ValueError` if `kind` is not a known
  metadata kind — passed through unchanged from `gateway_map.get_metadata()`.

---

## `clients/mcp_server.py` — tool registration, routing, transport

Standalone MCP server process (`mcp>=1.28,<2`), streamable-http
transport by default, stdio with the start parameter `--stdio`. Registers **eleven MCP tools** (and three more, the diary tools, only while "Diary in MCP" was on when the
server started — see "Diary in the MCP cache" below):

- Five defined directly here, as thin `@mcp.tool()` wrappers with no
  broker/delegation logic of their own: `query_fit_activities`,
  `query_raw`, `get_archive_metadata`, `list_available_fields`,
  `refresh_cache`.
- Six live in their own files and are imported here, then registered
  programmatically — `query_health = mcp.tool()(query_health)` —
  rather than with `@mcp.tool()` at the definition site, since the
  shared `mcp` `FastMCP` instance lives in this module and importing it
  into those files would be circular: `query_health`/`query_context`
  (`clients/mcp_health.py` / `clients/mcp_context.py`), and
  `baselines`/`anomalies`/`gaps`/`correlate` (`clients/mcp_stats.py`,
  v1.7.5).

The three `list_*_log_filenames()` functions plus `get_raw_file_hashes()`/
`list_raw_fields()` (see `mcp_map.py` above) are **not** part of either
group — exposed for `clients/mcp_update.py`'s own internal use, never
registered as MCP tools.

**Error handling:** no translation code. `mcp_map.py`'s degraded results
(`{"error": ...}` inside an otherwise normal return dict) pass through
unchanged as ordinary tool payloads (`isError` stays `False`). Genuine
exceptions (the `ValueError` cases above — since v1.7.5.4 in practice only
`get_archive_metadata()`'s, as `query_raw()` validates `domain` and `field`
before delegating, see below) are left unhandled by
design — the MCP SDK automatically converts any uncaught exception
raised inside a `@mcp.tool()`-decorated function into
`CallToolResult(isError=True, ...)` with `str(exception)` as the message.

**Transport:** `mcp.run(transport="streamable-http")`. Host is
hardcoded `"127.0.0.1"` — not configurable, a deliberate security
boundary. Port is `garmin_config.MCP_HTTP_PORT` (ENV > config file >
default `8756`). An opt-in `MCP_EXTRA_ALLOWED_HOSTS_ENABLED` flag adds
extra DNS-rebinding-check allowed hosts/origins on top of the SDK's own
`127.0.0.1`/`localhost`/`::1` defaults — needed for an MCP client
(e.g. Open WebUI) running in Docker, reachable only via
`host.docker.internal`. This does not change the bind address; it only
widens which incoming `Host`/`Origin` headers are accepted.

**Second transport, `--stdio`:** for an MCP client that starts the server
itself and talks to it over stdin/stdout. `main()` accepts exactly
`--stdio` or nothing; any other parameter ends with exit code 2 before a log
is touched. `--stdio` also ends with exit code 2 if there is no data folder
(neither `GARMIN_OUTPUT_DIR` nor a saved `base_dir`) or if the folder does not
exist, before anything is created: there is no window that would show the path
of an empty archive. Under stdio there is no window (whatever `MCP_HEADLESS` says),
no port and no port guard; stdout carries protocol messages only, logging
stays on stderr. The boot log is `~/.garmin_mcp_server_boot_stdio.log`, the
operational log lies in `garmin_data/log/mcp/stdio/` (its own 30 files), so
neither replaces the log of an HTTP server, which the Chat tab reads. GLA's
own Start buttons and its chat always use HTTP, and GLA does not see a stdio
server: its status shows "not running", Stop does not end it, and an update
may fail while a client keeps `mcp_server.exe` running.

**Syncs from more than one process:** the HTTP server, a stdio server, the
export (GUI) and the daily run share `sqlite/mcp_cache.db`. `sync_all()`
takes a byte lock on `sqlite/mcp_sync.lock` (`garmin_personal_lock.try_lock()`),
inside `_REFRESH_LOCK` and after the port guard. A server start, the export
and the daily run wait up to `SYNC_WAIT_SECONDS` (600 s, above the longest
rebuild measured, 433 s), `refresh_cache()` does not wait. When the time is up, `SyncBusy` is raised and the cache is not touched:
the server does not start, the export builds nothing and reports every
selection as failed, `refresh_cache()` answers `{"sync_skipped": true,
"reason": ...}`. If no lock can be taken at all (folder not writable, not
Windows), the sync runs without it and logs a warning. Queries never take the
lock.

The daily run (`daily_update`) syncs the cache after the dashboards and
before the export, only if `mcp_cache.db` already exists. Problems are
warning lines and never change its exit code.

The diary switches are read by each process on its own. If a client passes
`GARMIN_MCP_DIARY_ENABLED` to a stdio server and the daily run does not see
the same value (or the reverse), every change between the two empties and
rebuilds the cache. Set the switches in the app, not in the client. The same
holds for the data folder: server and daily run must point to the same one.

**Routing weiche (`_route_query()`, in `clients/mcp_query_common.py`):**
all query tools except `refresh_cache()` (a sync trigger, not a data
query) call this before delegating. **Currently a placeholder — always
returns `"sqlite"`**, no real cost/staleness heuristic yet. The
`"sqlite"` branch calls the matching `clients/mcp_sql.py` cache-read
function instead of the `mcp_map.py` functions above; the live branch
is reachable today only by changing this one function. `query_fit_activities`
and `list_available_fields` route through the same decision point, but
both branches currently call the identical function (no cache benefit
for a not-yet-existing FIT domain, or for a code-registry read) — this
file's `mcp_map.py` contract remains the authoritative description of
what each tool *returns*; the weiche only changes *which module supplies
it*.

**`query_raw()` argument handling (v1.7.5.4):** runs before
`_route_query()`, so it applies to both branches. (1) `domain` must be
`None` or `"health"` (case-insensitive) — anything else returns
`{"health": {}, "error": ..., "_meta": {}}`, as only the health domain
holds raw data. (2) `field` is lower-cased and resolved against
`mcp_map.list_raw_fields("health")["health"]` via `_match_field()`: a
single near-match is resolved and marked in `_meta.field_resolved_from` /
`field_used`, otherwise an `error` (with `did_you_mean` when similar names
exist) comes back and nothing is queried. (3) The resolved name is
forwarded to `mcp_sql.get_raw_range(date_from, date_to, field=...)`,
which returns only that field. Both error cases are ordinary payloads
(`isError` stays `False`), not exceptions.

**`query_raw()` counterpart hint (v1.7.5.5):** after the result is built (both
branches), a resolved field that has an entry in
`RAW_FIELD_COUNTERPARTS` (`floors`, `daily_weigh_ins`,
`intensity_minutes_data`) gets `_meta["hint"]`: `a processed daily value
exists for this field: '<name>'[, '<name>'] (query_health)`. It is added
whether or not the field holds values — the raw entry can be empty while
`query_health` has the daily value — and next to, not instead of, the other
`_meta` keys. Error answers (unknown field, wrong domain) carry no hint. A
day that is not in the archive has no entry in `values`; an archived day with
nothing stored for the field has an entry with `"raw": null`.

**`refresh_cache()`:** manually triggers the same SQLite sync the server
already runs once at startup (`clients/mcp_update.py::sync_all()`).
Blocks until the sync finishes; answers `sync_skipped` at once if another
process is syncing. **(v1.7.2.3)** It also makes a context-archive repair
(`context/context_silo_repair.py`) visible to `query_context()` without a server
restart, as does every other `sync_all()` run on the same cache (export, daily
run, another server's start): `sync_all()`
consumes the pending-resync marker and invalidates the affected SQLite
rows (`mcp_sql.invalidate_context_day()`) as part of the same run. See
`clients/mcp_update.py`'s entry in `REFERENCE_GLOBAL.md`'s Module
reference table for the mechanism, `REFERENCE_CONTEXT.md` for the
archive-repair side.

**Cache and summary schema (v1.7.6.6):** `sync_all()` re-reads a health day
only when the quality log's `last_checked` changed, and the schema migration
rewrites `summary/` without touching it. `mcp_update._reconcile_summary_schema()`
(called right after `_reconcile_field_registry()`) therefore asks the internal
metadata kind `summary_schema_state` which schema numbers the summary files
carry. When all readable summaries carry one and the same number and it is not
the number noted at the last sync (row `summary_schema` in `mcp_snapshots`; a
cache with nothing noted counts as unknown), it calls
`mcp_sql.reset_health_sync_state()` — every health day is read again on this
pass, no row is deleted — and notes the number. Different numbers (a migration
is due or still running) or no summary: nothing, the cache waits. Damaged
summaries are left out. A failure is a warning; the number is then not noted and
the next pass tries again. The result of `sync_all()` carries
`summary_schema_reset` (`True` when the check fired). It does not matter whether
the migration or the first sync after the update comes first. The first sync
after the update to v1.7.6.6 reads all health days once (also because six health
fields were added).

**Practical consequence of the routing weiche always being `"sqlite"`
(v1.7.2.3 finding):** because the live branch below is unreachable
today, `query_context()` always reads `mcp_sql.get_context_range()`,
which reads `payload_json` directly — with no reference at all to
`complete_sources`/`attempted_sources`. A day whose pending-resync entry
has not yet been synced therefore genuinely has no fresher value to
fall back to; `invalidate_context_day()` clearing that day's
`payload_json` (not just the bookkeeping sets) is what keeps such a
query from returning a stale, already-known-wrong value instead of "no
data" during that window.

**Startup:** windowed by default (the app window owns the server
process — closing the window closes the server); `garmin_config.MCP_HEADLESS`
switches to a no-window, direct-blocking mode. A SQLite proxy boot sync
runs once, synchronously, before any startup path starts serving
requests. While it waits for another process, the HTTP port is already taken
but not listening yet: GLA shows the server as not running, and the window
appears only afterwards. A stdio client gets no answer until the sync is
done, and on `SyncBusy` only a closed connection (the reason is on stderr and
in the boot log). The first build of the cache takes long on a large archive
(84 s measured for a synthetic three-year archive, 6 s with the cache there).

---

## Diary in the MCP cache (v1.7.8.1, opt-in, removable)

The diary reaches the MCP side only through two switches in the MCP tab of the app and in the standalone window of the server (both off by default, see `REFERENCE_GLOBAL.md`, `MCP_DIARY_ENABLED`): **"Diary in MCP"** (the diary is copied into the cache) and, only while that is on, **"Diary in data export"** (the export may read it). Turning "Diary in MCP" on asks first (every connected client can read the diary, a cloud model too).

- **Cache:** table `mcp_diary_days` (`date`, `hash`, `payload_json`): the SHA-256 of the day file's bytes and the payload (`note`, `entries`, `definitions`, never the `history`). The field list is the snapshot `diary_fields`, the switch state at the last sync the snapshot `diary_optin`. A derived copy: nothing flows back into the archive (a test checks that no module of `garmin/`, `diary/`, `context/` imports `mcp_sql` or `mcp_update`).
- **Feed:** `maps/diary_map.get_cache_feed()` (all days with state, hash and payload) reaches `mcp_update` through the internal metadata kind `diary_cache_feed` of `gateway_map` (not a domain broker: `gateway_map.get()` asks every domain for a field and the diary has none). The kind exists only while "Diary in MCP" is on; with it off `get_metadata()` answers it like an unknown kind and `list_metadata_kinds()` does not list it. It is internal-sync-only (`_INTERNAL_ONLY_KINDS`), so `get_archive_metadata` rejects it on the SQLite path.
- **Sync (`mcp_update.sync_all`):** two steps. `_diary_begin()` runs first (before every other sync) and decides on a **rebuild of the whole cache** (`mcp_sql.clear_all()`: every table emptied, freed pages overwritten, WAL truncated, then the other syncs fill it again): when "Diary in MCP" changed since the last sync (either direction) or when a day that is in the cache has no readable file any more (deleted, damaged, newer version). A changed day is no removal (its row is replaced), a new day is added, the export switch changes nothing in the cache. `_diary_apply()` then puts new and changed days in (hash compare), stores the field list, counts unreadable days. Neither step raises: an error is logged and reported, the cache is left as it is and the state is not noted (the next pass tries again).
- **Result keys of `sync_all`:** `diary_enabled`, `diary_rebuild`, `diary_days_updated`, `diary_days_failed`, `diary_days_unreadable`, `diary_error`. A rebuild can take several minutes on a large archive (308 s measured on the real one; 22 s for a 90-day test archive); it happens at the first sync after the switch changed (server start over HTTP or `--stdio`, `refresh_cache`, export, daily run). Nothing in the diary tab pushes a change to the cache: the tab says so while the switch is on.
- **Export:** reader `mcp_sql.get_diary_range` in `export_common._DOMAIN_RANGE_READERS["diary"]`, left out unless both switches are on, read for the export range widened to the first and last cached day. Only the **JSON adapter** declares `META["diary"]` and gets a Diary column in the Export Data dialog; the CSV and InfluxDB adapters read only health and context, so the dialog shows no checkbox for them and `export_runner.build()` drops a saved `diary` for them, or while the export switch is off, with a line in the log and without an error.
- **Built server:** `clients/mcp_server._register_embedded_packages()` registers the package `diary` next to `maps` (the lazily imported `diary_map` does `from diary import ...`); with the switch off nothing imports it.
- **Tools (`clients/mcp_diary.py`, registered by `mcp_server` only when "Diary in MCP" was on at its start; with it off the module is not imported and the tool list is the eleven tools of always):**
  - `list_diary_fields()` — the fields (key, name, time flag, archived flag, values with label/type/unit, `maps_to` = the Garmin counterpart where there is one), the first and last day with content and their count.
  - `query_diary(date_from, date_to, field=None, include_notes=False)` — the entries exactly as typed, each with date, time (null for a field without a time), field, key and values with units; sorted by date, time, field. At most 366 days per call (more is refused with an error, not cut); `include_notes` adds the note of each day; an empty range is no error (`_meta.empty`). No daily value, no merging with Garmin values, never the `history`.
  - `search_diary_notes(query, limit=50)` — the same rules as the search in the Diary tab (`diary_model.parse_query` / `note_snippet`, shared with `diary_reader.search_notes`): every word has to be in the note, case-insensitive, literal; date and snippet, newest first; `limit` default 50, at most 200; only notes.
  - **Finding a field** (fields are named by the user, so no alias table): exact key or name (case does not matter) → a part of a name that is in exactly one name → the shared `_match_field` near-match (one hit resolves and is marked in `_meta.field_resolved_from`; several give `did_you_mean`) → a Garmin field name gets a pointer to `query_health`/`query_context` → otherwise an error with `did_you_mean` and `available_fields` (up to 30 names). A part that is in several names is an error with the names.
  - **From the other tools:** the unknown-field errors of `query_health` and `query_context` get " -- a diary field '…' exists (typed by hand) -- use query_diary" when the name is (or matches) a diary field; only after the near-match step failed, so nothing that resolved before changes. `mcp_query_common.diary_hint()` looks at `sys.modules` for `mcp_diary`: with the switch off nothing is imported and the error text is the one it always was.
  - `list_available_fields` names `fields["diary"]` (the diary field names) and `diary_tools` only while the tools exist and the switch is on; "domains" is unchanged (the diary is not a domain).
  - **Every call looks at the switch again** (`read_diary_optin()`): turned off while the server runs, the tools answer "Diary in MCP is switched off" at once; turned on while it runs, the tools appear after the next start.
  - **Chat history:** the Chat panel saves its history unchanged, tool results included, as plain text under `<archive>/chats/`; a chat that uses the diary tools therefore holds diary text there (the confirmation dialog of the switch says so). The MCP server logs no tool call and no result; the call logger (a separate support tool) does, in its depth `full`.

## `clients/mcp_query_common.py` — shared query-serving helpers

Four helpers with no dependency on `mcp`/`mcp_sql`/`mcp_map`, needed by
both `mcp_server.py`'s four directly-defined query tools and by
`mcp_health.py`/`mcp_context.py` (which cannot import them back from
`mcp_server.py` without a circular import, since `query_health`/
`query_context` are registered from there).

- **`_route_query(kind)`** — the routing weiche described above.
- **`_get_field_unit(field)`** — single lookup point into `FIELD_UNITS`
  (`clients/mcp_field_registry.py`); unknown field → `"—"` rather than a
  `KeyError`.
- **`_enrich_with_units(result, domain)`** — adds a `"unit"` key to every
  per-field dict inside `result[domain]`, in place, handling both the
  normal per-source shape (`{source: {field: {...}}}`) and the
  already-flattened shape (`{field: {...}}`, e.g. a resolved bundle).
  Also sets `_meta["has_data"] = False` whenever every `"values"` array
  it finds is empty (or the domain dict itself is empty) — reuses the
  same per-field pass already needed for the unit lookup, so a
  resolved-but-no-data response is distinguishable from an
  in-progress/incomplete one.
- **`_match_field(field, original_field, candidates)`** *(v1.7.5.4)* — the
  shared near-match step: `difflib`, `n=3`, `cutoff=0.65`. Exact hit →
  `resolved_field` (with `field_resolved_from` / `field_used` set only when
  the lower-cased name differs from the caller's input); exactly one
  near-match → auto-resolved and marked; otherwise `error: unknown field`,
  plus `did_you_mean` when `difflib` found any candidates. A pure function
  — no alias or ambiguity tables and no cross-domain hint, callers handle
  those beforehand. First used by `query_raw()`; `query_health()` and
  `query_context()` still carry their own copy of this step.
- **`_format_counterparts(counterparts)`** *(v1.7.5.5)* — renders processed
  counterpart names for user-facing text (`['a', 'b']` → `'a', 'b'`). The
  single source for the wording used by `resolve_health_field()`'s raw-field
  error and `query_raw()`'s `_meta.hint`, so the two cannot drift apart.

---

## `clients/mcp_field_registry.py` — field registry

Pure data, no logic — seven registries. Exact current contents (counts,
which fields) are not repeated below by design — treat the source file
itself as authoritative; a hardcoded count here is exactly the kind of
detail that goes stale the next time a field is added.

- **`FIELD_UNITS`** — `{field_name: unit_string}`, one entry per
  queryable field across Health and Context, including fields with no
  physical unit (e.g. `"—"`, `"text"`, `"index"`) — deliberately no
  missing keys, so a mixed state (some fields with a unit, some without)
  never becomes its own source of LLM misinterpretation. Deliberately
  kept MCP-local rather than moved into `health_map.py`/`context_map.py`/
  `gateway_map.py` (see the module's own header comment for the
  reasoning) — isolated behind `_get_field_unit()` so a future
  broker-level replacement only needs to change that one function.
  Raw-passthrough fields (`query_raw()`) are out of scope — no unit
  concept applies to them. Since v1.7.6.1 it holds the four stress-duration
  fields of the Garmin export (`stress_rest_duration`, `stress_low_duration`,
  `stress_medium_duration`, `stress_high_duration`, unit `"seconds"`); the
  SQLite cache picks a newly registered field up by itself
  (`_reconcile_field_registry`), and the days that got export data are read
  again because the quality-log marks (`bulk.intraday`, `bulk.aggregates`)
  set `last_checked`. Since v1.7.6.6 it also holds the six fields of the
  `alerts` section of the daily summary (`hr_alert_count`, unit `"count"`;
  `breathing_disruption`, `acwr_status`, `body_battery_level`,
  `body_battery_level_end_of_day` and `stress_qualifier`, unit `"text"`);
  `test_mcp.py` demands an entry for every registered health field.
- **`HEALTH_FIELD_ALIASES`** — explicit short-form → canonical-name map
  for `query_health()` (currently `hrv`, `hill`, `stress_index`), for
  prefixes too short relative to their target name for `difflib` to
  resolve reliably at any workable cutoff, and (`stress_index`, v1.7.5.3)
  for a name `difflib` would resolve to the wrong sibling field
  (`stress_max` instead of `stress_avg`). Checked before the near-match
  step — an alias hit is more certain than a fuzzy match.
- **`HEALTH_FIELD_AMBIGUOUS`** — fields where the requested name does not
  reveal whether a daily value or a `_series` (timeseries) was meant
  (currently `spo2`, `stress`, `steps`) — **not** resolved; returns an
  `error` + `did_you_mean` listing both candidates, since no reliable
  signal exists to pick one over the other (`resolution` is accepted by
  `query_health()` but not currently used to disambiguate).
- **`CONTEXT_FIELD_ALIASES`** — the `query_context()` equivalent of
  `HEALTH_FIELD_ALIASES`: a larger, curated set of short/decorated/
  German-language/misspelled request forms mapped to their canonical
  field name (e.g. `humidity` → `humidity_avg`, `no2_avg` →
  `airquality_nitrogen_dioxide`, `ozon` → `airquality_ozone`).
- **`CONTEXT_FIELD_AMBIGUOUS`** — the `query_context()` equivalent of
  `HEALTH_FIELD_AMBIGUOUS`: fields where daily-vs-series is not
  recoverable from the requested name (currently `pm25`, `pm2_5`,
  `pm10`, `no2`, `air_quality_index`, `ozone`).
- **`_CONTEXT_CATEGORY_BUNDLES`** — maps a category name (`"weather"`,
  `"pollen"`, `"air"`) to a **priority-ordered** list of `context_map`
  source names (currently `"weather": ["brightsky", "weather"]`,
  `"pollen": ["pollen"]`, `"air": ["airquality"]`). Field names per
  source are resolved at call time via
  `mcp_map.list_available_fields(domain="context")`, not hardcoded here
  — a source's own field additions need no change to this table. Order
  is the tie-break priority for a same-named field registered by more
  than one source in the same bundle (see "Bundle resolution" under
  `clients/mcp_context.py` below).
- **`RAW_FIELD_COUNTERPARTS`** *(v1.7.5.5)* — `{raw_field: [processed
  fields]}` for the raw-passthrough fields that have the same everyday
  quantity in `query_health`: `floors` → `floors_climbed`,
  `daily_weigh_ins` → `body_weight`, `intensity_minutes_data` →
  `intensity_min_moderate` + `intensity_min_vigorous`. A raw field without
  an entry (e.g. `lactate_threshold`) has no processed counterpart. The raw
  field names themselves are **not** kept here — they come live from
  `mcp_map.list_raw_fields("health")`; tests check that every key is a
  registered raw field and every counterpart a real health field. Read by
  `resolve_health_field()` (error text and `did_you_mean`) and
  `query_raw()` (`_meta.hint`).

---

## Fields in variant B (Personal API)

*(v1.7.9.7)* The tools and the field registry are the same in both variants. In variant B some fields stay empty because the Personal API does not deliver or the adapter does not take over the source (full table with origin: README.md, section "Personal API (variant B, source code only)"):

- **Curves:** `stress_series`, `respiration_series`, `steps_series` (no curve; the day values `stress_avg`, `steps_total` and `steps_goal` arrive) and `body_battery_series` (no curve: the Personal day holds only the day report). `heart_rate_series` and `spo2_series` only for days up to 123 days old.
- **Training:** `training_status`, `training_load_7d`, `readiness_score`, `readiness_level`, `readiness_feedback`, `endurance_score`, `hill_score`.
- **Day values not taken over:** `floors_climbed` and `distance`.
- **Only after a new fetch:** `body_battery_max`, `body_battery_min`, `body_battery_end`, `body_battery_level`, `body_battery_level_end_of_day` and `stress_qualifier` come from the day entry of the Personal API (the three numbers only next to another number of the day). A day stored before this version has them empty until a Force-Refetch fetches it again.
- **Not delivered:** `breathing_disruption` (not in the sleep answer); `acwr_status` belongs to the training status.
- **Different definition:** `stress_avg` and `stress_max` are the day values Garmin reports in variant B; variant A computes them from the stress curve (README.md, same section).
- **No processed health field in either variant:** race predictions and the sleep movement series.

A query for one of these fields returns the empty values of the field as usual; there is no extra marker for variant B in the answer yet. Origin: the field names come from `maps/garmin_health_map.py`, what B does not deliver from `garmin_personal_adapter.py` (measured on one account, README.md).

---

## `clients/mcp_stats.py` — statistical support tools (v1.7.5)

Four MCP tools. `baselines()`/`anomalies()`/`gaps()` (Block A) read
the Baseline/Anomaly cache (`mcp_sql.mcp_health_baselines`, populated
by `mcp_update.py::_sync_health_baselines()`) and the Gap-Detection
read-time functions (`mcp_sql.get_gaps_range()`). `correlate()`
(Block B, added 2026-10-08) computes fresh per call — no cache, no
new broker — reading through the same `query_health()`/
`query_context()` data paths as every other live query. Undecorated
at definition, registered programmatically in `mcp_server.py`, same
pattern as `query_health`/`query_context` (see above).

```python
baselines(field, date_from, date_to) -> dict
# {"health_baselines": {field: {"values": [{"date", "baseline_avg",
#  "ref_low", "ref_high", "anomaly_flag"}, ...], "unit": str}}, "_meta": {...}}

anomalies(field, date_from, date_to) -> dict
# {"field": str, "outliers": [date, ...],
#  "streaks": [{"side": "above"|"below", "dates": [date, ...]}, ...],
#  "_meta": {...}}

gaps(domain, date_from, date_to) -> dict
# {"gaps": [date, ...], "_meta": {...}}
# domain="fit" always degrades to {"gaps": [], "error": "domain not
# yet available", "_meta": {...}} — no FIT pipeline exists yet.
# Unknown domain raises ValueError.

correlate(field_a, field_b, date_from, date_to, lag_days=0) -> dict
# {"field_a": str, "field_b": str, "lag_days": int, "data_points": int,
#  "pearson": float | None, "spearman": float | None,
#  "_meta": {...}?, "note": str?}
# {"error": str, "did_you_mean": [str, ...]?}  (field_a/field_b resolution
#  failure, or lag_days outside [-MAX_LAG_DAYS, MAX_LAG_DAYS])
```

**`baselines()`** — rolling `BASELINE_WINDOW_DAYS=90`-day average per
field/day plus a statistical reference range (`baseline_avg +/-
BASELINE_STDEV_MULTIPLIER=3` standard deviations of that same window,
computed fresh per field — never a shared absolute threshold across
fields of different units). Deliberately unrelated to the Dashboard
Layer's own age/fitness-adjusted `ref_low`/`ref_high`
(`layouts/reference_ranges.py`) — that needs profile data (age, sex,
VO2max) this sync-time computation has no access to; the two concepts
share a name but not a computation.

**`anomalies()`** — two findings computed from the same already-loaded
data, no extra query: `outliers` (days with `anomaly_flag=True` in the
baseline cache — a single day statistically far outside its own
90-day history) and `streaks` (`MIN_STREAK_DAYS=5` or more consecutive
days consistently above or below that day's `baseline_avg`, even when
none of them individually crosses the outlier threshold — catches a
slow drift an outlier check alone would miss). A day with no value, no
baseline yet, or a value exactly equal to `baseline_avg` breaks a
streak in progress.

**`gaps()`** — a day is a gap if it was never synced at all, or was
synced but came back unusable: `quality == "failed"` (health,
`QUALITY_RANK`'s own lowest rank) or an empty `attempted_sources` set
(context). Deliberately not based on `context/context_silo_check.py`'s
file-existence mechanism — that module checks `context_data/` files on
disk and has no Health equivalent; this reuses already-cached SQLite
data instead.

**Cache-staleness fix (v1.7.5 Block A):** see `REFERENCE_BROKER.md`'s
"Known limitation" entry on `mcp_health_baselines` for the pauschal
140-day recompute and its documented limit.

**`correlate()`** (v1.7.5 Block B) — Pearson (linear) and Spearman
(monotonic, rank-based, no `scipy` dependency — own tie-averaging
rank transform) correlation between any two fields, health or
context, any combination, over an arbitrary date range. `lag_days`
(`-MAX_LAG_DAYS=7` to `+MAX_LAG_DAYS=7`) shifts `field_b` relative to
`field_a`: a positive lag pairs `field_a` on a given day against
`field_b` `lag_days` days later. Both coefficients are computed
independently — one can be `None` with a `note` (e.g. "zero variance
in at least one field") while the other still returns a value.
`data_points` counts only dates present in both series after the lag
shift, dropped automatically otherwise (no interpolation, no
imputation). Field resolution for `field_a`/`field_b` goes through
the exact same `resolve_health_field()`/`resolve_context_field()` as
`baselines()`/`anomalies()` (tried health first, then context — an
arbitrary but deterministic tie-break, not a priority judgement) —
no separate resolution dialect for this tool. On a resolution
failure, the error is prefixed `"field_a: ..."` / `"field_b: ..."` so
the caller knows which of the two arguments was the problem.
Context-side value extraction goes through `mcp_context._fetch_context_field()`
rather than `mcp_sql.get_context_range()` directly, so a field with
more than one source (e.g. `wind_speed_max`) gets the same per-day
source-priority merge `query_context()` itself applies.

---

## Field-name resolution (`resolve_health_field()` / `resolve_context_field()`)

Extracted (v1.7.5) from `query_health()`/`query_context()`'s own former
inline logic into `clients/mcp_health.py::resolve_health_field()` /
`clients/mcp_context.py::resolve_context_field()`, so `baselines()`/
`anomalies()`/`correlate()` (`clients/mcp_stats.py`) resolve a field
name the same way instead of requiring an exact canonical name —
found necessary via a real LLM test run where models naturally said
"hrv"/"body_battery" rather than the canonical registered names,
which those tools previously could not resolve at all. Every one of
these five tools now goes through the same decision order before ever
touching the archive — the mechanism that decides *which field is the
right one* when the caller's input is not an exact, registered name.
Diagram (reads left to right):

![MCP field-name resolution decision flow](../screenshots/mcp_field_resolution.png)

Checked in this order, first match wins:

1. **Health-only exact special case** — `field == "sleep_score"` in
   `query_health()` fans out into three separate queries
   (`sleep_score`, `sleep_score_feedback`, `sleep_score_qualifier`) and
   merges them into one flattened result. `_meta.field_resolved_from`
   is set to `"sleep_score"`; no `field_used`, since all three delivered
   names are already the result's own keys.
2. **Known alias** — `HEALTH_FIELD_ALIASES` / `CONTEXT_FIELD_ALIASES` hit
   → resolved transparently, `_meta.field_used` / `field_resolved_from`
   set.
3. **Known ambiguous** — `HEALTH_FIELD_AMBIGUOUS` / `CONTEXT_FIELD_AMBIGUOUS`
   hit → **not** resolved; `error` + `did_you_mean` naming both
   candidates, caller must re-ask with the exact name.
4. **Category bundle name** (`"weather"`/`"pollen"`/`"air"`) — in
   `query_context()`, resolved via `_resolve_context_bundle()` (see
   below). In `query_health()`, a bundle name is never a valid health
   field, so this is a domain error (outcome 6).
5. **Registered under the other domain** — an exact, registered field
   of the OTHER tool's domain returns a domain error naming the correct
   tool, with no `did_you_mean` (checked *before* the near-match step,
   so an exact cross-domain field is never claimed by a fuzzy match
   first).
5a. **Raw-passthrough field** *(v1.7.5.5, `resolve_health_field()` only —
   the diagram above does not show this step)* — an exact (case-insensitive)
   raw-field name that is not a health field returns `error: field '<name>' is
   a raw field -- use query_raw`. Where `RAW_FIELD_COUNTERPARTS` has an entry
   the error also names the processed field(s) and returns them as
   `did_you_mean`. Checked before the near-match step, so a raw name is never
   resolved to a similar processed field (`intensity_minutes_data` used to
   become `intensity_min_moderate`) and never ends in a bare `unknown field`.
   The raw names are read from `mcp_map.list_raw_fields("health")` for names
   that are not health fields. Reaches `baselines()`, `anomalies()` and
   `correlate()` through the same function. A misspelled raw name is not
   an exact raw name and still falls through to step 7.
6. **Exact match in this domain** — already a registered field name,
   queried directly, no correction needed.
7. **Exactly one `difflib` near-match** (`cutoff=0.65`, top 3 candidates)
   against this domain's field registry → auto-resolved, `_meta.field_used`
   / `field_resolved_from` set. More than one candidate, or none →
   generic `error: unknown field`, with `did_you_mean` when `difflib`
   found any candidates at all.

`query_raw()` (v1.7.5.4) uses only steps 6 and 7, through the shared
`_match_field()` helper in `clients/mcp_query_common.py`, against the
raw-passthrough field list — it has no alias or ambiguity tables and no
other domain to confuse a name with. `query_health()` and
`query_context()` still carry their own copy of step 7.

A valid field's result (with or without data in the requested range) is
returned exactly as any of the above would leave it once resolved —
none of this runs for a field that was already exact and registered.

---

## `clients/mcp_health.py` — `query_health()`

Implements the Health side of the decision order above, plus the
`sleep_score` fan-out (step 1) described there. Routes through
`_route_query("health")` / `_enrich_with_units(result, "health")` like
every other query tool — no bypass data-access path.

---

## `clients/mcp_context.py` — `query_context()`

Implements the Context side of the decision order above, plus two
Context-only mechanisms:

**Bundle resolution (`_resolve_context_bundle()`):** flattens a
category name into one value per field name across all sources in that
bundle. The one naming collision in the current registry between
distinct sources, `wind_speed_max` (registered by both `weather` and
`brightsky`, Modell vs. Messstation), is resolved **per day, not per
whole field**: for each date in range, the first source in the bundle's
priority list with a non-`None` value for that day wins — a field's
final `values` array can be stitched together from more than one source
across a range. The winning source per collision-day is recorded in
`_meta.field_sources`. `_series` (intraday) fields are skipped during
bundle collection — the bundle mechanism answers a daily-value
source-collision question, and none of the three affected sources ever
has more than one intraday candidate for the same field; a `_series`
field stays individually queryable via `query_context()` outside the
bundle path.

**`wind_speed_max` merge (`_fetch_context_field()`):** the same
`brightsky`-wins-per-day-else-`weather` tie-break applies no matter how
the request reaches `wind_speed_max` — a direct field request, a
`CONTEXT_FIELD_ALIASES` hit, or a `difflib` near-match all go through
this one shared helper, so the merge is never skipped depending on
resolution path.
