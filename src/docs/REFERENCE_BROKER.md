# Garmin Local Archive — Broker Layer Reference

Technical reference for the Broker Layer (`maps/`) — the routing interface
between dashboard specialists and all data sources (Garmin, external
context APIs, and future sources). For shared paths, constants, and project
structure see `REFERENCE_GLOBAL.md`. For the MCP Server layer built on
top of this broker (`clients/mcp_server.py`, `maps/mcp_map.py`), see
`REFERENCE_MCP.md` — split out 2026-09-11 once that section grew past
half this file's length.

---

## Scope

The Broker Layer is the single point of contact for anything that reads
archived data — dashboard specialists, the Custom Dashboard Builder, and
future consumers (Export Layer, MCP Server). It knows nothing about how any
source stores its data; that knowledge lives one level down, in the
per-source `*_map.py` modules.

**In scope:** routing, request/response contract, error behaviour.
**Not in scope:** per-field internal key mappings — these are documented in
the per-domain reference files (`REFERENCE_GARMIN.md`, `REFERENCE_CONTEXT.md`).
**Architecture principle:** see `GLA_HANDBUCH.md` → "Broker-Pattern" for the
underlying rule ("Spezialisten lesen nie direkt aus dem Dateisystem").

---

## Broker overview

| Broker | Domain | Routes to | Registered via |
|---|---|---|---|
| `health_map.py` | Garmin health data | `garmin_health_map` | `_SOURCES = {"garmin": garmin_health_map}` |
| `context_map.py` | External context data | `weather_map`, `pollen_map`, `brightsky_map`, `airquality_map` | `_SOURCES = {"weather": ..., "pollen": ..., "brightsky": ..., "airquality": ...}` |
| `gateway_map.py` | Cross-domain routing for external/aggregate consumers | `health_map`, `fit_map` *(planned)*, `context_map` | `_DOMAIN_BROKERS = {"health": health_map, "fit": None, "context": context_map}` |
| `metadata_map.py` *(v1.6.9.1)* | Archive-state introspection (not time-series) | — reads archive files directly, catch-all for data outside health/fit/context | routed via `gateway_map.get_metadata()`, not `_DOMAIN_BROKERS` — see below |
| `fit_map.py` *(planned, v1.8)* | Activity data (Garmin FIT, later Strava) | `garmin_fit_map`, future `strava_fit_map` | see `ROADMAP.md` → v1.8 FIT Pipeline |
| `mcp_map.py` *(v1.7)* | MCP protocol translation | `gateway_map` | pure delegation, no `_SOURCES`/`_DOMAIN_BROKERS` registry of its own — see `REFERENCE_MCP.md` for the full contract |
| `diary_map.py` *(v1.7.8.1, removable)* | The diary (typed by hand: note, entries, field list) | `diary/diary_reader` — reads `diary_data/` through it | **not registered** in `gateway_map` or any `_SOURCES`; called directly with `base_dir`, read-only (`list_fields`, `list_days`, `get_day`, `get_presence`, `get_cache_feed`, see `REFERENCE_DIARY.md`); the MCP cache gets it through the internal metadata kind `diary_cache_feed` of `gateway_map` (opt-in, v1.7.8.1) — see `REFERENCE_MCP.md`, "Diary in the MCP cache" |

Both `health_map.py` and `context_map.py` are structurally identical — same
broker principle, different domain and source registry. Both register their
sources via relative imports (`from . import <source>_map`) — this pattern
is invisible to naive static import scanners (confirmed against
`build_dep_map.py` output, 2026-07-05: both files showed zero imports).
Verify against the actual source file, not a dependency map, when in doubt.

---

## `health_map.get()` — Garmin data

```python
from maps.health_map import get as health_get

result = health_get(field, date_from, date_to, resolution="daily")
# result["garmin"] contains the broker return dict
```

`date_from` / `date_to`: ISO-8601 date strings (`YYYY-MM-DD`), inclusive on both ends.

`result["garmin"]` contract:

```python
{
    "values":            list,   # [{"date": str, "value": any}, ...]  — daily
                                 # [{"date": str, "series": list|None,
                                 #   "dst_transition": bool,
                                 #   "series_source": "api"|"personal"|"bulk"|None}, ...]  — intraday (v1.7.6, v1.7.9.4)
                                 # [{"date": str, "series": list|None,
                                 #   "dst_transition": bool}, ...]  — live
    "fallback":          bool,   # True if requested resolution was unavailable, downgraded
    "source_resolution": str,    # actual resolution used: "daily", "intraday", or "live"
}
```

`values` always contains exactly one entry per day in the requested range —
a day with no data is represented as `"value": None` (or `"series": None`
for intraday), never by omitting the day. An empty `values: []` is reserved
for one specific case: `date_from` after `date_to` silently produces an
empty range — no exception is raised, there is simply nothing to iterate
over.

A day file that cannot be read (not UTF-8, no valid JSON, no JSON object, locked) costs only its own day:
the day is `None` and the reason goes to `logging` as a warning. Before v1.7.9.11 a file that was not UTF-8
emptied the field for the whole range. The context brokers follow the same rule. For the MCP cache such a
day now counts as a day without a value, as a file with invalid JSON always did, not as an error to try again.

**Second track for intraday series (v1.7.6).** For `resolution="intraday"` a field can have more than one source ("track"), listed in `garmin_health_map._SERIES_TRACKS`. Today two fields have more than one: `heart_rate_series` has three, `("api", "personal", "bulk")`, and `spo2_series` two, `("api", "personal")` (v1.7.9.4). The API series from `raw/` is read first. The Personal series (the raw day in `garmin_data/personal/raw/`, read only when the day has a Personal file) replaces it only with strictly more measured values (a tie goes to the API); for the heart rate, the series of the Garmin export from the bulk store (`garmin_data/bulk/raw/`) follows only for a day neither track has a non-empty series for. A series wins as a whole; a day is never mixed from two tracks. Every intraday entry carries `series_source`: `"api"`, `"personal"`, `"bulk"`, or `None` when there is no non-empty series (`series` is `None` or `[]`). A bulk day is shifted with the start-of-day offset stored in it (`utc_offset_hours`, same rule as for API days); a bulk day that cannot be used (damaged, newer `schema_version`, no numeric offset, no samples section) is not used and logged once per day and process — never an exception, never a guessed offset. A Personal day is shifted with the offset of the section's own GMT and Local timestamp pair (the same rule as for API days) and is not used when that pair is incomplete, the file cannot be read, its `schema_version` is unknown or newer, or it holds no raw day of that date (one warning per day and process). Callers of `get()` need no change: field name, `series` shape and `dst_transition` are the same on both tracks. `resolution="live"` and `"daily"` are not affected.

**Daily values only the Garmin export has (v1.7.6.1).** A field with a `bulk_daily` descriptor — today the four `stress_*_duration` fields — has no API source: its value for a day is read from the day's aggregates file in the bulk store (`garmin_data/bulk/aggregates/`), `aggregates.<section>.<key>`. A request for `resolution="intraday"` is answered with the daily values and `fallback=True`, like any daily field. A day that cannot be used (no file, damaged, not an object, newer `schema_version`, no `aggregates` object) or a value that is not a number is `"value": None` (one warning per day and process, never an exception). The percentage fields `sleep_*_pct` (`raw_pct`) read `raw/` and, only for a day whose `raw/` has no usable sleep object (a day that exists only in the export, or a raw file that cannot be read), the same object from the Personal store (v1.7.9.4) and, if that has none either, from the aggregates file — one source per day, never mixed field by field. All other daily fields read `summary/`, which holds one resolved value per day (API data first, the export fills what is missing; see `REFERENCE_GARMIN.md`). `get_raw()` reads `raw/` only and gives no value for an export-only day.

Raises `KeyError` if field is not registered in `garmin_health_map._FIELD_MAP`.
Raises `ValueError` if resolution is not `"daily"`, `"intraday"`, or `"live"`.

`resolution="live"` (v1.6.5, `garmin` source only) is a single always-current
snapshot — `date_from`/`date_to` are ignored, and unlike `"daily"`/`"intraday"`
(which fall back to each other) it never falls back on a miss. Not every
field has a live route — fields without one return `fallback=True`, empty
`values`. `steps_total`, `stress_avg` and `body_battery_end` have one since v1.7.9.12, filled only by a live file of
variant B. Which fields support it and how: see `REFERENCE_GARMIN.md` →
"Live route".

Field-level table (which generic field maps to which Garmin-internal key):
see `REFERENCE_GARMIN.md` → "Registered fields".

---

## `health_map.get_raw()` — raw passthrough (v1.6.8 Session 4)

```python
from maps.health_map import get_raw as health_get_raw, list_raw_fields as health_list_raw_fields

result = health_get_raw(field, date_from, date_to, source="garmin")
# result == {"values": [{"date": str, "raw": any|None}, ...], "source_resolution": "raw"}
```

Separate from `get()`/`list_fields()` by design — see `REFERENCE_GARMIN.md`
→ "Raw-passthrough fields" for the rationale. Returns the archived `raw/`
payload for a Capability-Scan endpoint as archived (no `"value"`
extraction), the caller interprets the structure itself. `source` defaults
to `"garmin"`, the only source currently registered for raw-passthrough.

`list_raw_fields(source="garmin")` returns the registered raw-field names
for a source — `[]` for sources without raw-passthrough support.

Raises `KeyError` if `field` is not registered, or if `source` has no
raw-passthrough support at all.

---

## `context_map.get()` — external context data

```python
from maps.context_map import get as context_get

result = context_get(field, date_from, date_to, resolution="daily")
# result is keyed by source name
```

`date_from` / `date_to`: ISO-8601 date strings (`YYYY-MM-DD`), inclusive on both ends.

`result[source_name]` contract — same structure as `health_map` broker return:

```python
{
    "values":            list,
    "fallback":          bool,
    "source_resolution": str,
    "error":             str,    # optional — only present if source failed
}
```

Three distinct cases produce different `values` states — do not conflate them:
- **Missing data for a day within a valid range:** the day still gets an
  entry in `values`, with `"value": None`. Days are never omitted.
- **`error` present:** the source raised an exception during read. Only in
  this case is `values` an empty list `[]`. A damaged day file does not
  raise: only its day has no value (see above).
- **`date_from` after `date_to`:** the underlying date-range helper yields
  no dates at all. `values` is `[]`, but silently — no `error` key, no
  exception.

Sources that do not know the requested field are silently skipped (`KeyError` caught internally).
Unknown field with no matching source → empty dict `{}`.

`weather_map.get()`, `pollen_map.get()`, `brightsky_map.get()`, and
`airquality_map.get()` follow the same contract as `garmin_health_map.get()` but
raise only `KeyError` (no `ValueError` — resolution is always treated as
daily, with `fallback=True` for intraday requests).

Field-level tables (generic field → internal key, per source): see
`REFERENCE_CONTEXT.md` → "Registered fields".

---

## `gateway_map.get()` — cross-domain routing

```python
from maps.gateway_map import get as gateway_get

result = gateway_get(field, date_from, date_to, resolution="daily", domain=None)
```

Local API boundary (in-process, not a network endpoint) for consumers that
do not know in advance which domain broker owns a field — e.g. `mcp_map`
(v1.9). Not a replacement for direct domain-broker imports: named
specialists with a fixed domain need continue to import `health_map`/
`fit_map`/`context_map` directly (v1.6.7 scope decision).

`domain`: `None` (default) → queries all three domain keys (`"health"`,
`"fit"`, `"context"`). Set to one of those three → queries only that
domain.

Pass-through by design — `gateway_map` does not reshape or unwrap what a
domain broker returns:

```python
{
    "health":  ...,   # exactly what health_map.get() returned
    "fit":     ...,   # exactly what fit_map.get() would return, once it exists
    "context": ...,   # exactly what context_map.get() returned
}
```

`"fit"` is a reserved domain key ahead of `fit_map.py` (v1.7) — until that
broker exists, `result["fit"]` is a degraded single entry,
`{"error": "domain not yet available"}`, never a hard failure.

Error behaviour:
- Unknown `domain` string (not `"health"`/`"fit"`/`"context"`/`None`) →
  `ValueError`. Caller error, not a data-availability problem.
- Known domain whose broker is not yet registered → degraded result,
  `{"error": "domain not yet available"}` under that domain key.
- A registered domain broker raising unexpectedly → degraded result,
  `{"error": str(exc)}` under that domain key. No hard-fail — same
  degraded-mode principle the domain brokers already use for their own
  sources.

`list_domains()` returns all known domain keys regardless of registration
state, currently `["health", "fit", "context"]`.

`get_raw(field, date_from, date_to, domain=None)` / `list_raw_fields(domain=None)`
(v1.6.8 Session 4) — same fan-out shape as `get()`/`list_domains()`, for
raw-passthrough fields. Currently only `"health"` supports raw-passthrough;
other domains degrade to `{"error": "domain has no raw-passthrough support"}`
(or `[]` for `list_raw_fields()`) rather than hard-failing — same principle
as the `"fit"`-not-yet-available case above.

`list_fields(domain=None)` (v1.7.4 Export Layer) — same fan-out shape,
returns registered field names per domain, flattened across each
domain's sources (same shape as `list_raw_fields()`). Added for
consumers that need to enumerate "all fields" for a domain rather than
naming one field at a time. Internally, `get()`, `get_raw()`,
`list_raw_fields()`, and `list_fields()` now share one `_fanout()`
domain-validation/dispatch helper (v1.7.4 refactor, no behavior change).

### Building your own tool against a local archive

`gateway_map.get()` is the recommended entry point if you're writing your
own script or tool against a local GLA installation rather than modifying
GLA itself — one import, one contract, instead of learning `health_map`'s
and `context_map`'s contracts separately. It is a plain Python function
call (`from maps.gateway_map import get`), not a network endpoint — your
tool needs to run in the same Python environment/`sys.path` as the archive,
same as any other module in this repo.

**Single domain, one field:**

```python
from maps.gateway_map import get as gateway_get

result = gateway_get("resting_heart_rate", "2026-08-01", "2026-08-07",
                      resolution="daily", domain="health")
# result == {"health": {"garmin": {"values": [...], "fallback": False,
#                                   "source_resolution": "daily"}}}
```

Both brokers expose the same auxiliary functions:

| Function | `health_map` default | `context_map` default |
|---|---|---|
| `list_fields(source=..., active_only=...)` | `source="garmin"`, `active_only=False` | `source="weather"` — `active_only` ignored, `context_map` has no capability concept |
| `list_sources()` | returns `["garmin"]` | returns `["weather", "pollen", "brightsky", "airquality"]` |
| `list_raw_fields(source=...)` (v1.6.8 Session 4) | `source="garmin"` — 13 fields | not supported, always `[]` |

`active_only=True` (health_map/garmin only) excludes API-Capability-Scan
candidate fields whose endpoint is not `enabled_by_user` — used by the
Custom Dashboard field picker and Explorer (v1.6.8 Session 4, "Governance B").

Unknown source name → `list_fields()` returns `[]` (no exception, no `KeyError`).

---

## Field index — all registered fields

Names only, no internal keys/units — for those see `REFERENCE_GARMIN.md`
(garmin) and `REFERENCE_CONTEXT.md` (weather/pollen/brightsky/airquality).
This list is a convenience lookup, not the source of truth — `list_fields()`
in the corresponding `*_map.py` module always reflects the current state.
Update this list whenever a field is added or removed (see `FINAL_DOKU_PROMPT`).

**Maintenance note:** the "Value" column below duplicates unit information
that also lives in `REFERENCE_GARMIN.md` and `REFERENCE_CONTEXT.md` — a
deliberate exception to this file's own "never duplicates, only points to"
rule, kept for quick readability. When a field's unit changes or a field is
added/removed, update both places. `list_fields()` in the corresponding
`*_map.py` module remains the actual source of truth for which fields exist.

**`health_map` → `garmin`** (59 fields — 32 pre-`v1.7.1.16` + 23 new;
corrected `v1.7.1.17` — the previous "54 (31 pre)" header had
undercounted the pre-`v1.7.1.16` total by one, out of sync with both
`_FIELD_MAP` and this file's own field table below, see
`NOTES_v1_7_1_17.md`; plus 4 stress-duration fields from the Garmin export,
`v1.7.6.1`)

| Field | Value | Description |
|---|---|---|
| `hrv_last_night` | ms | Heart rate variability, overnight average |
| `resting_heart_rate` | bpm | Resting heart rate for the day |
| `spo2_avg` | % | Average blood oxygen saturation, overnight |
| `sleep_duration` | hours | Total sleep duration |
| `body_battery_max` | 0–100 | Peak Body Battery energy level for the day |
| `stress_avg` | 0–100 | Average stress level for the day |
| `vo2max` | — | VO2max estimate — no fixed unit, device-calculated index |
| `sleep_score` | 0–100 | Overall sleep score (v1.7.1.6 — previously retrievable via `health_map.get()`/`get_raw()`'s `live_nested` and `daily` routes but missing its own table row here, a pre-existing gap noted in `REFERENCE_GARMIN.md`, closed this session; value range confirmed against `tests/test_dashboard.py`'s live-route fixture) |
| `sleep_score_feedback` | text | Categorical sleep feedback, e.g. `POSITIVE_DEEP` |
| `sleep_score_qualifier` | text | Categorical sleep quality label, e.g. `FAIR`, `EXCELLENT` |
| `sleep_deep_pct` | % | Share of deep sleep, calculated from raw seconds; for a day without usable API sleep data, from the Personal store (v1.7.9.4), then from the Garmin export in the bulk store (one source per day, v1.7.6.1) |
| `sleep_light_pct` | % | Share of light sleep, calculated from raw seconds; same sources (v1.7.6.1, v1.7.9.4) |
| `sleep_rem_pct` | % | Share of REM sleep, calculated from raw seconds; same sources (v1.7.6.1, v1.7.9.4) |
| `sleep_awake_pct` | % | Share of time awake during the sleep window; same sources (v1.7.6.1, v1.7.9.4) |
| `stress_rest_duration` | seconds | Time in the rest zone of the stress measurement per day — only in the Garmin export, from the bulk store (v1.7.6.1) |
| `stress_low_duration` | seconds | Time in the low stress zone per day, same source (v1.7.6.1) |
| `stress_medium_duration` | seconds | Time in the medium stress zone per day, same source (v1.7.6.1) |
| `stress_high_duration` | seconds | Time in the high stress zone per day, same source (v1.7.6.1) |
| `heart_rate_series` | bpm per timestamp | Intraday heart rate readings; the series with more measured values of the API and the Personal store (a tie goes to the API, v1.7.9.4); for days neither has a series for, the series of the Garmin export from the bulk store (`series_source`, v1.7.6) |
| `stress_series` | 0–100 per timestamp | Intraday stress level readings |
| `spo2_series` | % per timestamp | Intraday blood oxygen readings, hourly averages; the Personal series replaces the API series only with strictly more measured values (`series_source`, v1.7.9.4) |
| `body_battery_series` | 0–100 per timestamp | Intraday Body Battery readings |
| `respiration_series` | per timestamp | Intraday respiration readings — unit not fixed in source docs, see `REFERENCE_GARMIN.md` |
| `steps_series` | steps per 15-min bin | Intraday step counts in 15-minute bins |
| `body_weight` | grams | Body weight, from API-Capability-Scan candidate `get_body_composition` — first candidate wired into the broker (v1.6.8 pilot), unit unverified against real scale data |
| `calories_resting` | kcal | Resting/basal calories, from API-Capability-Scan candidate `get_calories_daily` — second candidate wired into the broker (v1.6.8 pilot) |
| `hydration_ml` | ml | Daily fluid intake, from API-Capability-Scan candidate `get_hydration_data` — only `valueInML` adopted (v1.6.8 Session 4) |
| `endurance_score` | index | Endurance Score, from API-Capability-Scan candidate `get_endurance_score` — device-calculated index, checked against `vo2max` for redundancy, none found (v1.6.8 Session 4) |
| `hill_score` | index | Hill Score, from API-Capability-Scan candidate `get_hill_score` — not to be confused with that same endpoint's own internal `enduranceScore` sub-field (v1.6.8 Session 4) |
| `fitness_age` | years | Fitness Age, from API-Capability-Scan candidate `get_fitnessage_data` — only `fitnessAge` adopted (v1.6.8 Session 4) |
| `bp_high_systolic` | mmHg | Highest systolic reading of the day, from API-Capability-Scan candidate `get_blood_pressure` — pulled 1:1 from Garmin's own daily aggregate (v1.7.1.14, Issue #7) |
| `bp_high_diastolic` | mmHg | Highest diastolic reading of the day, same source and rollup as above (v1.7.1.14, Issue #7) |
| `bp_low_systolic` | mmHg | Lowest systolic reading of the day, same source and rollup as above (v1.7.1.14, Issue #7) |
| `bp_low_diastolic` | mmHg | Lowest diastolic reading of the day, same source and rollup as above (v1.7.1.14, Issue #7) |
| `bp_num_measurements` | count | Number of blood pressure measurements logged that day (v1.7.1.14, Issue #7) |
| `bp_category` | text | Garmin's day-level category (e.g. `STAGE_2_HIGH`, `NORMAL`) — reflects the worst individual reading of the day, not an average (v1.7.1.14, Issue #7) |
| `hrv_weekly_avg` | ms | 7-day rolling HRV average — sibling of `hrv_last_night`, previously computed but unregistered (v1.7.1.16) |
| `hrv_status` | text | Categorical HRV status, e.g. `BALANCED` (v1.7.1.16) |
| `hrv_feedback` | text | HRV status feedback phrase (v1.7.1.16) |
| `stress_max` | 0–100 | Peak stress level for the day — sibling of `stress_avg` (v1.7.1.16) |
| `body_battery_min` | 0–100 | Lowest Body Battery level for the day — sibling of `body_battery_max` (v1.7.1.16) |
| `body_battery_end` | 0–100 | Body Battery level at the last reading of the day (v1.7.1.16) |
| `heart_rate_max` | bpm | Maximum heart rate for the day — sibling of `resting_heart_rate` (v1.7.1.16) |
| `heart_rate_min` | bpm | Minimum heart rate for the day (v1.7.1.16) |
| `heart_rate_avg` | bpm | Average heart rate for the day, computed from intraday readings (v1.7.1.16) |
| `steps_total` | steps | Total steps for the day — daily total, distinct from `steps_series` (intraday bins). Named `steps_total`, not `steps` — that name is already a `HEALTH_FIELD_ALIASES` entry resolving to `steps_series`, which runs before any `_FIELD_MAP` lookup (v1.7.1.16) |
| `steps_goal` | steps | Daily step goal (v1.7.1.16) |
| `floors_climbed` | floors | Floors climbed for the day — distinct from the still-unverified raw-passthrough candidate `floors`/`get_floors` (v1.7.1.16) |
| `intensity_min_moderate` | minutes | Moderate-intensity minutes for the day (v1.7.1.16) |
| `intensity_min_vigorous` | minutes | Vigorous-intensity minutes for the day (v1.7.1.16) |
| `distance` | km | Total distance covered for the day (v1.7.1.16) |
| `calories_active` | kcal | Active calories for the day, from the same `get_calories_daily` candidate as `calories_resting`, previously left unadopted (v1.7.1.16) |
| `calories_total` | kcal | Total calories for the day, same source (v1.7.1.16) |
| `readiness_score` | 0–100 | Training Readiness score for the day (v1.7.1.16) |
| `readiness_level` | text | Categorical Training Readiness level, e.g. `MODERATE` (v1.7.1.16) |
| `readiness_feedback` | text | Training Readiness feedback phrase (v1.7.1.16) |
| `training_status` | text | Garmin's current training status label, e.g. `PRODUCTIVE` (v1.7.1.16) |
| `training_load_7d` | — | 7-day training load balance — unit/scale not independently verified (v1.7.1.16) |
| `respiration_avg` | breaths/min | Average overnight respiration rate — sibling of `spo2_avg`, previously only reachable via the ~70 KB/day `respiration_series` (v1.7.1.16) |
| `hr_alert_count` | count | Pulse alerts of the day (`alerts.hr_alert_count`); on the measured archive the field exists only on days with an alert (v1.7.6.6) |
| `breathing_disruption` | text | Breathing disruption of the night, e.g. `NONE`, `LOW` (`alerts.breathing_disruption`, v1.7.6.6) |
| `acwr_status` | text | Acute-to-chronic load ratio status of the training status, e.g. `LOW`, `OPTIMAL`, `NONE` (`alerts.acwr_status`, v1.7.6.6) |
| `body_battery_level` | text | Body battery level of the evening feedback event, `VERY_LOW` to `HIGH` — follows the body battery at the time of the event, observed, not a Garmin definition (`alerts.body_battery_level`, v1.7.6.6) |
| `body_battery_level_end_of_day` | text | Same for the end-of-day event, later, near bedtime (`alerts.body_battery_level_end_of_day`, v1.7.6.6) |
| `stress_qualifier` | text | Stress rating of the day, e.g. `BALANCED`, `STRESSFUL`, `UNKNOWN` (`alerts.stress_qualifier`, v1.7.6.6) |

The six `alerts` fields (v1.7.6.6) read the `alerts` section of `summary/` (schema 5), are baseline fields without a capability gate and have no intraday track; a summary of the previous schema, or a day without an API day, gives `None`. The five text fields are left out of the daily dropdowns of the Explorer and the Custom Dashboard (`_EXCLUDE_FROM_DAILY`), `hr_alert_count` is not. `training.training_status_code` is deliberately not a broker field: a status number has no order, a baseline or anomaly flag over it would mean nothing.

All six `bp_*` fields are gated in `_CAPABILITY_FIELDS` against
`get_blood_pressure` — account-dependent (requires a compatible
measurement device or manual entry), same gating pattern as
`body_weight`/`hydration_ml` above. A seventh blood-pressure value,
`worstReading` (`{systolic, diastolic, pulse, timestamp}` — the individual
measurement that produced the day's `bp_category`), is deliberately NOT
part of `_FIELD_MAP` — it has no single scalar value and doesn't fit
either the daily-scalar or intraday-series shape every other registered
field assumes. It lives as a plain nested object under the
`blood_pressure` key in the summary JSON (`raw["get_blood_pressure"]` →
`garmin_normalizer.summarize()`), read directly by any consumer that
needs it, not routed through `get()`/`list_fields()` — same treatment as
`sleep_score_feedback` (excluded from Explorer/Custom Dashboard's daily
field iteration via `_EXCLUDE_FROM_DAILY`). See `CHANGELOG.md` v1.7.1.14
for the Composite-field-type evaluation that led to this choice.

**`health_map` → `garmin` raw-passthrough** (12 fields, v1.6.8 Session 4)

Not part of `list_fields()`/`get()` — a deliberately separate access path,
see `health_map.get_raw()` above and `REFERENCE_GARMIN.md` →
"Raw-passthrough fields" for the rationale. No unit/description column —
these are Garmin payloads as archived in `raw/` (no value extraction), structure varies per endpoint, the
caller interprets them.

| Field | Source endpoint |
|---|---|
| `daily_weigh_ins` | `get_daily_weigh_ins` |
| `menstrual_calendar_data` | `get_menstrual_calendar_data` |
| `pregnancy_summary` | `get_pregnancy_summary` |
| `lifestyle_logging_data` | `get_lifestyle_logging_data` |
| `nutrition_daily_food_log` | `get_nutrition_daily_food_log` |
| `nutrition_daily_meals` | `get_nutrition_daily_meals` |
| `nutrition_daily_settings` | `get_nutrition_daily_settings` |
| `floors` | `get_floors` |
| `intensity_minutes_data` | `get_intensity_minutes_data` |
| `body_battery_events` | `get_body_battery_events` |
| `lactate_threshold` | `get_lactate_threshold` |
| `running_tolerance` | `get_running_tolerance` |

**`context_map` → `weather`** (6 fields)

| Field | Value | Description |
|---|---|---|
| `temperature_max` | °C | Daily maximum temperature |
| `temperature_min` | °C | Daily minimum temperature |
| `precipitation` | mm | Daily precipitation sum |
| `wind_speed_max` | km/h | Daily maximum wind speed |
| `uv_index_max` | index | Daily maximum UV index |
| `sunshine_duration` | seconds | Daily sunshine duration |

**`context_map` → `pollen`** (12 fields — 6 daily + 6 `_series`, v1.7.1.11)

| Field | Value | Description |
|---|---|---|
| `pollen_birch` | grains/m³ | Daily max birch pollen concentration |
| `pollen_grass` | grains/m³ | Daily max grass pollen concentration |
| `pollen_alder` | grains/m³ | Daily max alder pollen concentration |
| `pollen_mugwort` | grains/m³ | Daily max mugwort pollen concentration |
| `pollen_olive` | grains/m³ | Daily max olive pollen concentration |
| `pollen_ragweed` | grains/m³ | Daily max ragweed pollen concentration |
| `pollen_birch_series` | grains/m³ | Hourly birch pollen readings, timestamped (raw/, v1.7.1.11) |
| `pollen_grass_series` | grains/m³ | Hourly grass pollen readings, timestamped (raw/, v1.7.1.11) |
| `pollen_alder_series` | grains/m³ | Hourly alder pollen readings, timestamped (raw/, v1.7.1.11) |
| `pollen_mugwort_series` | grains/m³ | Hourly mugwort pollen readings, timestamped (raw/, v1.7.1.11) |
| `pollen_olive_series` | grains/m³ | Hourly olive pollen readings, timestamped (raw/, v1.7.1.11) |
| `pollen_ragweed_series` | grains/m³ | Hourly ragweed pollen readings, timestamped (raw/, v1.7.1.11) |

**`context_map` → `brightsky`** (18 fields — 9 daily + 9 `_series`, v1.7.1.11)

| Field | Value | Description |
|---|---|---|
| `temperature_avg` | °C | Daily mean temperature (DWD) |
| `humidity_avg` | % | Daily mean relative humidity |
| `precipitation_sum` | mm | Daily precipitation sum |
| `sunshine_sum` | min | Daily sunshine duration |
| `wind_speed_max` | km/h | Daily maximum wind speed |
| `wind_gust_max` | km/h | Daily maximum wind gust speed |
| `cloud_cover_avg` | % | Daily mean cloud cover |
| `pressure_avg` | hPa | Daily mean sea-level pressure |
| `condition` | text | Daily dominant weather condition (mode of hourly values) |
| `temperature_avg_series` | °C | Hourly temperature readings, timestamped (raw/, v1.7.1.11) |
| `humidity_avg_series` | % | Hourly relative humidity readings, timestamped (raw/, v1.7.1.11) |
| `precipitation_sum_series` | mm | Hourly precipitation readings, timestamped (raw/, v1.7.1.11) |
| `sunshine_sum_series` | min | Hourly sunshine readings, timestamped (raw/, v1.7.1.11) |
| `wind_speed_max_series` | km/h | Hourly wind speed readings, timestamped (raw/, v1.7.1.11) |
| `wind_gust_max_series` | km/h | Hourly wind gust readings, timestamped (raw/, v1.7.1.11) |
| `cloud_cover_avg_series` | % | Hourly cloud cover readings, timestamped (raw/, v1.7.1.11) |
| `pressure_avg_series` | hPa | Hourly pressure readings, timestamped (raw/, v1.7.1.11) |
| `condition_series` | text | Hourly condition readings, timestamped (raw/, v1.7.1.11) |

**`context_map` → `airquality`** (10 fields — 5 daily + 5 `_series`, v1.7.1.11)

| Field | Value | Description |
|---|---|---|
| `airquality_pm2_5` | μg/m³ | Daily mean fine particulate matter (PM2.5) |
| `airquality_pm10` | μg/m³ | Daily mean particulate matter (PM10) |
| `airquality_european_aqi` | index | Daily mean European Air Quality Index |
| `airquality_nitrogen_dioxide` | μg/m³ | Daily mean nitrogen dioxide concentration |
| `airquality_ozone` | μg/m³ | Daily mean ozone concentration |
| `airquality_pm2_5_series` | μg/m³ | Hourly PM2.5 readings, timestamped (raw/, v1.7.1.11) |
| `airquality_pm10_series` | μg/m³ | Hourly PM10 readings, timestamped (raw/, v1.7.1.11) |
| `airquality_european_aqi_series` | index | Hourly European AQI readings, timestamped (raw/, v1.7.1.11) |
| `airquality_nitrogen_dioxide_series` | μg/m³ | Hourly nitrogen dioxide readings, timestamped (raw/, v1.7.1.11) |
| `airquality_ozone_series` | μg/m³ | Hourly ozone readings, timestamped (raw/, v1.7.1.11) |

**`_series` fields, general note (v1.7.1.11):** each `_series` entry is an
independently registered `_FIELD_MAP` line, not a resolution branch of its
daily counterpart — see `REFERENCE_CONTEXT.md`'s "Fallback behaviour"
section for the full read-path and `fallback` contract. `weather` has no
`_series` variants — Open-Meteo Weather delivers no intraday data.

**Naming collision, deliberate:** `weather` and `brightsky` both register a
field called `wind_speed_max` — same generic name, independently defined in
each `_FIELD_MAP`, different internal source keys (`wind_speed_10m_max` vs.
`wind_speed`). There is no `source` parameter to disambiguate at call
time — `context_map.get()` queries every registered source that recognizes
the field and returns all of them under separate source keys in the same
response dict. The consumer distinguishes between them only afterwards, by
reading the keys of the returned dict, not by choosing one in advance.

This broker-layer contract is unchanged by `v1.7.1.16` — the brightsky/DWD-
vs-weather/Open-Meteo priority merge lives one layer up, in
`clients/mcp_context.py`'s `query_context()` wrapper (`_fetch_context_field()`
helper, moved out of `mcp_server.py` in v1.7.2.1), not in `context_map.get()`
itself. See `REFERENCE_MCP.md`'s
`(v1.7.1.16)` entry for the merge's own contract and which resolution
paths it now covers.

**Known limitation, applies to any future `_FIELD_MAP` addition (not
just `v1.7.1.16`'s 23 fields):** registering a new field does not
retroactively make it available for already-archived days. The SQLite
health-day cache (`mcp_health_days`) only rebuilds a day's cached
payload when that day's quality-log `compare_value` changes — the field
registry itself is not part of that comparison, so `refresh_cache()`
silently leaves untouched days on their old, field-incomplete cached
payload. No `_FIELD_MAP` change needs a normalizer/schema-version change
to fix this (the underlying `summary/*.json` files already carry
whatever `summarize()` computes, independently of the broker
registration) — but the SQLite cache does need a full rebuild (delete
`garmin_data/sqlite/mcp_cache.db`, restart) to reflect a newly
registered field for historical days. See `NOTES_v1_7_1_16.md` for the
verification trail (confirmed working back to 2019-10-13).

**Known limitation — `mcp_health_baselines` staleness window (v1.7.5
Block A).** The rolling 90-day baseline/anomaly cache
(`mcp_sql.mcp_health_baselines`, see `REFERENCE_MCP.md`'s
`clients/mcp_stats.py` entry) is recomputed pauschal for the last
`BASELINE_RECOMPUTE_DAYS=140` days on every sync
(`mcp_update.py::_sync_health_baselines()`), not via targeted
invalidation — a correction landing on day D affects the baseline of
every day from D+1 to D+90, and 140 days comfortably covers that for
any correction within the last 140 days.
A correction to a day older than that is **not** automatically
detected or repaired (maintainer decision, 2026-10-07: automatic
detection of such an old correction was judged not worth the added
complexity/error surface for a correction pattern that is, in
practice, near-term — see `ROADMAP.md`'s v1.7.5 entry and
`PROTOKOLL.md`'s matching 2026-10-07 section for the full reasoning).
Manual repair for that rare case: `mcp_sql.reset_health_sync_state()`
forces a full resync (and therefore a full baseline recompute) on the
next sync pass — the same effect an end user gets more simply by
deleting `sqlite/mcp_cache.db` and restarting the server (see
`USER_GUIDE.txt`, "Local cache").

---

## `gateway_map.get_metadata()` — archive-state introspection (v1.6.9.1)

```python
from maps.gateway_map import get_metadata

result = get_metadata("stats")
# result == {"data": {...}, "error": None}

result = get_metadata("quality_log", date_from="2026-08-01", date_to="2026-08-27")
# result == {"data": {...filtered...}, "error": None}
# (v1.7.0.4) date_from/date_to only affect five of the fourteen kinds —
# see REFERENCE_MCP.md's mcp_map.py's get_archive_metadata() entry for
# the full list and the 30-day default behaviour when neither is given.

# v1.7.1 — three filename-only kinds, internal sync use only, never
# exposed as their own MCP tool: "daily_log_filenames",
# "fail_log_filenames", "recent_log_filenames". Same
# {"data": [{"filename": str, "log_date": str}, ...], "error": ...}
# envelope and date-range-filter/30-day-default behaviour as their
# get_daily_logs()/get_fail_logs()/get_recent_logs() content-reading
# siblings — content-free by design, used exclusively by
# clients/mcp_update.py's SQLite proxy sync to learn which log files
# exist without reading them. Reachable via mcp_map.py's own
# list_daily_log_filenames()/list_fail_log_filenames()/
# list_recent_log_filenames() wrappers (see REFERENCE_MCP.md),
# not through get_archive_metadata() — that MCP tool intentionally still
# only exposes the original nine kinds to the LLM.

# v1.7.1.1 — a thirteenth kind, "raw_file_hashes", internal sync use
# only, also never exposed via get_archive_metadata(). Content hash
# (SHA-256) of the raw/ file per requested day — not a filename-encoded
# date, since a mirror/restore operation can rewrite a raw/ file with
# byte-identical content, which must not register as a change (same
# reasoning the three filename-only kinds above already apply to log
# filenames, applied here to file content instead). Unlike every other
# kind in this file, date_from/date_to are REQUIRED, not optional — no
# 30-day default, no "note" field; a caller must always know the exact
# range it needs (see metadata_map.get_raw_file_hashes()'s own
# docstring). Used exclusively by clients/mcp_update.py's raw-
# passthrough sync (see REFERENCE_MCP.md's get_raw_file_hashes()
# wrapper entry) to detect content changes — including data delivered
# after a day's recheck window had already closed — without re-reading
# every raw-passthrough field value on every sync pass.
#
# result = get_metadata("raw_file_hashes", date_from="2026-08-01", date_to="2026-08-02")
# result == {"data": {"2026-08-01": "<sha256 hex>", "2026-08-02": None},
#            "error": None}
# hash is None for a day whose raw/ file does not exist yet — not an
# error, same "day genuinely not written yet" principle every other
# metadata_map function already uses.

# v1.7.2.3 — a fourteenth kind, "context_resync_pending", internal sync
# use only, also never exposed via get_archive_metadata(). No arguments
# beyond kind itself — date_from/date_to are not accepted (not one of
# the five date-filterable kinds). Returns the full contents of
# context/context_silo_repair.py's pending-resync marker file
# (garmin_config.CONTEXT_RESYNC_PENDING_FILE), read via
# metadata_map.get_context_resync_pending(). Missing file is not an
# error — returns an empty list, same "nothing pending" meaning as any
# other missing-marker-file read in this project.
#
# result = get_metadata("context_resync_pending")
# result == {"data": [{"date": "2026-09-19", "source": "weather",
#                       "marked_at": "2026-09-19T18:03:11.482193+00:00"}, ...],
#            "error": None}
#
# Used exclusively by clients/mcp_update.py's
# _apply_pending_context_resync() to invalidate stale SQLite-cache
# entries for repaired context days — see REFERENCE_CONTEXT.md/
# REFERENCE_MCP.md for the full mechanism.

# v1.7.6.6 — a fifteenth kind, "summary_schema_state", internal sync use
# only, also never exposed via get_archive_metadata() (it is in
# _INTERNAL_ONLY_KINDS). No arguments beyond kind itself. Which schema
# numbers the files in summary/ carry, read by
# metadata_map.get_summary_schema_state(): every garmin_YYYY-MM-DD.json
# counts by its schema_version (missing or not a whole number: 0); a file
# that cannot be read, or is no JSON object, is only counted as
# unreadable and left out of min/max. Never raises.
#
# result = get_metadata("summary_schema_state")
# result == {"data": {"files": 2870, "min": 5, "max": 5, "unreadable": 0},
#            "error": None}
#
# Used exclusively by clients/mcp_update.py's _reconcile_summary_schema():
# the SQLite cache re-reads a day only when the quality log's last_checked
# changed, and a schema migration rewrites summary/ without touching it —
# so the cache sets the health days to be read again once all summaries
# carry one new number (REFERENCE_MCP.md).
```

`fit_map.py` (v1.8) is planned as a peer to `health_map.py` and
`context_map.py` — same broker principle (domain-level, routes to
source-specific `*_map.py` modules below it), new domain (activity data).
`gateway_map.py` is already prepared for it — the `"fit"` domain key
exists in `_DOMAIN_BROKERS` ahead of the broker itself (see
`gateway_map.get()` above).

`mcp_map.py` is not a peer at this level — it does not aggregate the
Broker Layer itself. That role belongs to `gateway_map.py` (v1.6.7),
which is a peer within the Broker Layer, providing cross-domain routing
across `health_map`/`fit_map`/`context_map` for consumers that don't know
in advance which domain owns a field. `mcp_map` is pure protocol
translation (MCP ↔ `gateway_map`) — architecturally it sits alongside the
Dashboard Layer and the planned Export Layer, both of which consume the
Broker Layer the same way, just through a different output channel (MCP
protocol instead of file/chart).

---

