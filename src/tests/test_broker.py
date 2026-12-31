#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_broker.py — Garmin Local Archive — Broker Layer Test

Run from the project folder:
    python tests/test_broker.py

No network, no GUI, no Garmin API calls.
Uses synthetic raw JSON files — no real data required.
Cleans up after itself — leaves no files behind.

Covers the Broker Layer (maps/) routing contract: health_map, context_map,
gateway_map. context_map's own fan-out logic (multi-source get(),
KeyError-skip, per-source exception degrade, list_fields()/list_sources())
gained dedicated coverage in Section 1b — closes the pre-existing gap
previously noted here (see NOTES_v1692.md).

Split out of test_dashboard.py (v1.6.9.2) — was Sections 2/2b there, mixed
in with Dashboard-specific specialist/plotter tests. Pure move, same
checks, same wording. The fixture setup below is its own reduced copy of
test_dashboard.py's (only what health_map/gateway_map actually need to
exercise real routing behavior), not an import from test_dashboard.py —
keeps both test files independently runnable.
"""

import json
import os
import sys
import shutil
import tempfile
import logging
from pathlib import Path

# ── Path setup ─────────────────────────────────────────────────────────────────
_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(_ROOT / "garmin"))
sys.path.insert(0, str(_ROOT))
logging.disable(logging.CRITICAL)

# ── Test runner ────────────────────────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).parent))
from support import check, section, summary

# ── Temp directory as BASE_DIR ─────────────────────────────────────────────────
_TMPDIR = Path(tempfile.mkdtemp(prefix="garmin_broker_test_"))
os.environ["GARMIN_OUTPUT_DIR"] = str(_TMPDIR)
os.environ["GARMIN_MCP_DIARY_ENABLED"] = "0"          # hermetic (v1.7.8.1): the diary switches never come from the real
os.environ["GARMIN_MCP_DIARY_EXPORT_ENABLED"] = "0"   # ~/.garmin_mcp_server_config.json of whoever runs the test

import importlib
import garmin_config as cfg
importlib.reload(cfg)

# ── Synthetic raw data (identical to test_dashboard.py's _RAW) ─────────────────

_TEST_DATE = "2026-03-01"

_RAW = {
    "date": _TEST_DATE,
    "sleep": {
        "dailySleepDTO": {
            "sleepTimeSeconds":  27000,
            "deepSleepSeconds":  5400,
            "lightSleepSeconds": 13500,
            "remSleepSeconds":   6750,
            "awakeSleepSeconds": 1350,
        }
    },
    "heart_rates": {
        "heartRateValues": [
            [1740787200000, 58],
            [1740787260000, 60],
            [1740787320000, 62],
        ]
    },
    "stress": {
        "stressValuesArray": [
            [1740787200000, 25],
            [1740787260000, 30],
        ],
        "stressChartValueOffset": 0,
        "bodyBatteryValuesArray": [
            [1740787200000, "CHARGED", 85, 1],
            [1740787260000, "CHARGED", 83, 1],
        ],
    },
    "spo2": {
        "spO2HourlyAverages": [
            [1772352000000, 97],
            [1772355600000, 98],
        ]
    },
    "respiration": {
        "respirationValuesArray": [
            [1772352000000, 14.5],
            [1772355600000, 15.0],
        ]
    },
    "steps": [
        {"startGMT": "2026-03-01T08:00:00", "steps": 120, "pushes": 0,
         "primaryActivityLevel": "sedentary", "activityLevelConstant": True},
        {"startGMT": "2026-03-01T09:00:00", "steps": 450, "pushes": 0,
         "primaryActivityLevel": "highlyActive", "activityLevelConstant": False},
    ],
}

def _write_raw(base_dir: Path):
    raw_dir = base_dir / "garmin_data" / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    f = raw_dir / f"garmin_raw_{_TEST_DATE}.json"
    f.write_text(json.dumps(_RAW), encoding="utf-8")
    return raw_dir


_write_raw(_TMPDIR)
importlib.reload(cfg)

from maps import garmin_health_map

# ── Synthetic context raw data (weather/pollen/brightsky/airquality) ───────────
# "wind_speed_max" is deliberately registered in BOTH weather_map and
# brightsky_map's _FIELD_MAP — used below to exercise real multi-source
# fan-out, not just single-source routing.

# v1.7.1.11 — fixture dirs renamed to *_SUMMARY_DIR (old CONTEXT_*_DIR
# meaning: daily aggregate, now stored under summary/ not raw/). Fields
# below are unchanged — these fixtures only exercise the daily read path,
# not the new raw/ intraday path (covered separately in test_local_context.py).
_CONTEXT_FIXTURES = {
    "weather": {
        "dir":    cfg.CONTEXT_WEATHER_SUMMARY_DIR,
        "prefix": "weather_",
        "fields": {
            "temperature_2m_max": 25.0,
            "wind_speed_10m_max": 18.5,
        },
    },
    "pollen": {
        "dir":    cfg.CONTEXT_POLLEN_SUMMARY_DIR,
        "prefix": "pollen_",
        "fields": {
            "birch_pollen": 3.0,
        },
    },
    "brightsky": {
        "dir":    cfg.CONTEXT_BRIGHTSKY_SUMMARY_DIR,
        "prefix": "brightsky_",
        "fields": {
            "wind_speed": 22.0,
        },
    },
    "airquality": {
        "dir":    cfg.CONTEXT_AIRQUALITY_SUMMARY_DIR,
        "prefix": "airquality_",
        "fields": {
            "pm2_5": 8.0,
        },
    },
}

def _write_context_raw():
    for _fixture in _CONTEXT_FIXTURES.values():
        _fixture["dir"].mkdir(parents=True, exist_ok=True)
        f = _fixture["dir"] / f"{_fixture['prefix']}{_TEST_DATE}.json"
        f.write_text(
            json.dumps({"date": _TEST_DATE, "fields": _fixture["fields"]}),
            encoding="utf-8",
        )

_write_context_raw()


# ══════════════════════════════════════════════════════════════════════════════
#  1. health_map — routing to garmin_health_map
# ══════════════════════════════════════════════════════════════════════════════

section("1. health_map — routing to garmin_health_map")

from maps import health_map

result_fm = health_map.get("heart_rate_series", _TEST_DATE, _TEST_DATE, resolution="intraday")
check("health_map: garmin key in result",        "garmin" in result_fm)
check("health_map: values present",              len(result_fm["garmin"]["values"]) > 0)
check("health_map: fallback key present",        "fallback" in result_fm["garmin"])

# ── active_only passthrough + get_raw()/list_raw_fields() (v1.6.8 Session 4) ─

check("health_map list_fields: active_only passthrough for garmin",
      len(health_map.list_fields(source="garmin", active_only=True)) ==
      len(garmin_health_map.list_fields(active_only=True)))
check("health_map list_fields: unknown source → empty list",
      health_map.list_fields(source="nonexistent_source") == [])

check("health_map list_raw_fields: garmin → 12 fields",
      len(health_map.list_raw_fields(source="garmin")) == 12)
check("health_map list_raw_fields: unknown source → empty list",
      health_map.list_raw_fields(source="nonexistent_source") == [])

_hm_gr = health_map.get_raw("floors", "2000-01-01", "2000-01-01", source="garmin")
check("health_map get_raw: garmin delegates to garmin_health_map",
      _hm_gr["source_resolution"] == "raw")

try:
    health_map.get_raw("floors", "2000-01-01", "2000-01-01", source="nonexistent_source")
    check("health_map get_raw: unknown source raises KeyError", False)
except KeyError:
    check("health_map get_raw: unknown source raises KeyError", True)


# ══════════════════════════════════════════════════════════════════════════════
#  1b. context_map — fan-out routing to weather/pollen/brightsky/airquality
# ══════════════════════════════════════════════════════════════════════════════

section("1b. context_map — fan-out routing to weather/pollen/brightsky/airquality")

from maps import context_map, weather_map

# ── Single-source field: only weather registers "temperature_max" ──────────────

result_cm_single = context_map.get("temperature_max", _TEST_DATE, _TEST_DATE)
check("context_map: single-source field → only weather key present",
      set(result_cm_single.keys()) == {"weather"})
check("context_map: single-source field → correct value",
      result_cm_single["weather"]["values"][0]["value"] == 25.0)

# ── Multi-source field: weather AND brightsky both register "wind_speed_max" ───

result_cm_multi = context_map.get("wind_speed_max", _TEST_DATE, _TEST_DATE)
check("context_map: multi-source field → weather+brightsky keys present",
      set(result_cm_multi.keys()) == {"weather", "brightsky"})
check("context_map: multi-source field → weather value from weather fixture",
      result_cm_multi["weather"]["values"][0]["value"] == 18.5)
check("context_map: multi-source field → brightsky value from brightsky fixture",
      result_cm_multi["brightsky"]["values"][0]["value"] == 22.0)

# ── Unknown field: no source registers it → empty dict, no crash (KeyError-skip) ─

check("context_map: field unknown to all sources → empty dict",
      context_map.get("definitely_unknown_field", _TEST_DATE, _TEST_DATE) == {})

# ── Intraday resolution → fallback=True passthrough (context sources are daily) ─

result_cm_intraday = context_map.get("temperature_max", _TEST_DATE, _TEST_DATE, resolution="intraday")
check("context_map: intraday resolution → fallback=True",
      result_cm_intraday["weather"]["fallback"] is True)

# ── Exception-degrade path: one source raises, others stay unaffected ──────────

_orig_weather_get = weather_map.get

def _raising_get(*args, **kwargs):
    raise RuntimeError("simulated source failure")

weather_map.get = _raising_get
try:
    result_cm_degrade = context_map.get("wind_speed_max", _TEST_DATE, _TEST_DATE)
    check("context_map: source exception → degraded error entry for that source",
          "error" in result_cm_degrade["weather"] and
          result_cm_degrade["weather"]["values"] == [])
    check("context_map: source exception → other source unaffected",
          result_cm_degrade["brightsky"]["values"][0]["value"] == 22.0 and
          "error" not in result_cm_degrade["brightsky"])
finally:
    weather_map.get = _orig_weather_get

# ── list_fields() / list_sources() ──────────────────────────────────────────────

# v1.7.1.11 — pollen/brightsky/airquality _FIELD_MAP now additionally
# registers one "_series" entry per daily field (Anchor 4.1) — list_fields()
# does not distinguish daily from series, so these counts doubled for the
# three hourly sources. weather has no _series variant, count unchanged.
check("context_map list_fields: default source=weather → 6 fields",
      len(context_map.list_fields()) == 6)
check("context_map list_fields: pollen → 12 fields (6 daily + 6 series)",
      len(context_map.list_fields("pollen")) == 12)
check("context_map list_fields: brightsky → 18 fields (9 daily + 9 series)",
      len(context_map.list_fields("brightsky")) == 18)
check("context_map list_fields: airquality → 10 fields (5 daily + 5 series)",
      len(context_map.list_fields("airquality")) == 10)
check("context_map list_fields: unknown source → empty list",
      context_map.list_fields("nonexistent_source") == [])

check("context_map list_sources: all four registered names",
      set(context_map.list_sources()) == {"weather", "pollen", "brightsky", "airquality"})


# ══════════════════════════════════════════════════════════════════════════════
#  2. gateway_map — routing to health_map/context_map
# ══════════════════════════════════════════════════════════════════════════════

section("2. gateway_map — routing to health_map/context_map")

from maps import gateway_map

result_gw = gateway_map.get("heart_rate_series", _TEST_DATE, _TEST_DATE, resolution="intraday")
check("gateway_map: health key in result",       "health" in result_gw)
check("gateway_map: fit key in result",          "fit" in result_gw)
check("gateway_map: context key in result",      "context" in result_gw)
check("gateway_map: health = health_map result", result_gw["health"] == health_map.get("heart_rate_series", _TEST_DATE, _TEST_DATE, resolution="intraday"))
check("gateway_map: fit not yet available",      result_gw["fit"] == {"error": "domain not yet available"})
check("gateway_map: context is dict",            isinstance(result_gw["context"], dict))

result_gw_health_only = gateway_map.get("heart_rate_series", _TEST_DATE, _TEST_DATE, resolution="intraday", domain="health")
check("gateway_map domain=health: only health key", list(result_gw_health_only.keys()) == ["health"])

result_gw_fit_only = gateway_map.get("heart_rate_series", _TEST_DATE, _TEST_DATE, domain="fit")
check("gateway_map domain=fit: degraded result", result_gw_fit_only == {"fit": {"error": "domain not yet available"}})

try:
    gateway_map.get("heart_rate_series", _TEST_DATE, _TEST_DATE, domain="banana")
    check("gateway_map: unknown domain raises ValueError", False)
except ValueError:
    check("gateway_map: unknown domain raises ValueError", True)

_gw_domains = gateway_map.list_domains()
check("gateway_map: list_domains has 3 entries", len(_gw_domains) == 3)
check("gateway_map: list_domains has health/fit/context", set(_gw_domains) == {"health", "fit", "context"})

# ── get_raw() / list_raw_fields() — symmetric to get()/list_domains() (v1.6.8) ─

_gw_raw_health = gateway_map.get_raw("floors", "2000-01-01", "2000-01-01", domain="health")
check("gateway_map get_raw domain=health: delegates to health_map",
      _gw_raw_health == {"health": health_map.get_raw("floors", "2000-01-01", "2000-01-01")})

_gw_raw_fit = gateway_map.get_raw("floors", "2000-01-01", "2000-01-01", domain="fit")
check("gateway_map get_raw domain=fit: degraded result (broker not registered)",
      _gw_raw_fit == {"fit": {"error": "domain not yet available"}})

try:
    gateway_map.get_raw("floors", "2000-01-01", "2000-01-01", domain="banana")
    check("gateway_map get_raw: unknown domain raises ValueError", False)
except ValueError:
    check("gateway_map get_raw: unknown domain raises ValueError", True)

_gw_raw_all = gateway_map.get_raw("floors", "2000-01-01", "2000-01-01")
check("gateway_map get_raw domain=None: all three keys present",
      set(_gw_raw_all.keys()) == {"health", "fit", "context"})
check("gateway_map get_raw domain=None: context degrades (no raw-passthrough)",
      _gw_raw_all["context"] == {"error": "domain has no raw-passthrough support"})

_gw_lrf_health = gateway_map.list_raw_fields(domain="health")
check("gateway_map list_raw_fields domain=health: 12 fields",
      len(_gw_lrf_health["health"]) == 12)

_gw_lrf_fit = gateway_map.list_raw_fields(domain="fit")
check("gateway_map list_raw_fields domain=fit: empty list (broker not registered)",
      _gw_lrf_fit == {"fit": []})

try:
    gateway_map.list_raw_fields(domain="banana")
    check("gateway_map list_raw_fields: unknown domain raises ValueError", False)
except ValueError:
    check("gateway_map list_raw_fields: unknown domain raises ValueError", True)

_gw_lrf_all = gateway_map.list_raw_fields()
check("gateway_map list_raw_fields domain=None: all three domain keys present",
      set(_gw_lrf_all.keys()) == {"health", "fit", "context"})
check("gateway_map list_raw_fields domain=None: fit is empty (not registered)",
      _gw_lrf_all["fit"] == [])
check("gateway_map list_raw_fields domain=None: context degrades to empty (no raw-passthrough)",
      _gw_lrf_all["context"] == [])

# ══════════════════════════════════════════════════════════════════════════════
#  3. metadata_map — archive-state introspection
# ══════════════════════════════════════════════════════════════════════════════

section("3. metadata_map — archive-state introspection")

from maps import metadata_map
from maps.metadata_map import _sanitize_line

# ── 3a. Missing file / missing directory — nothing written yet ─────────────────

_missing_dt = metadata_map.get_device_table()
check("get_device_table: missing file → data None",   _missing_dt["data"] is None)
check("get_device_table: missing file → error set",   _missing_dt["error"] is not None)

_missing_ql = metadata_map.get_quality_log()
check("get_quality_log: missing file → data None",    _missing_ql["data"] is None)
check("get_quality_log: missing file → error set",    _missing_ql["error"] is not None)

_missing_sal = metadata_map.get_source_api_log()
check("get_source_api_log: missing file → data None", _missing_sal["data"] is None)
check("get_source_api_log: missing file → error set", _missing_sal["error"] is not None)

_missing_tl = metadata_map.get_token_log()
check("get_token_log: missing file → data None",      _missing_tl["data"] is None)
check("get_token_log: missing file → error set",      _missing_tl["error"] is not None)

_missing_stats = metadata_map.get_stats()
check("get_stats: missing quality_log.json → degraded empty stats, no error",
      _missing_stats == {
          "data": {
              "total": 0, "high": 0, "standard": 0, "failed": 0, "recheck": 0,
              "missing": None, "date_min": None, "date_max": None,
              "coverage_pct": None, "last_api": None, "last_bulk": None,
              "integrity_warnings": [],
          },
          "error": None,
      })

# v1.7.0.4: get_daily_logs/get_fail_logs/get_recent_logs now accept
# date_from/date_to. Called here with an explicit wide-open range
# (date_from=None, date_to a date far in the future) instead of no
# arguments at all, specifically to avoid the 30-day-default "note"
# field this section is not testing for — the "missing dir" case is
# about the empty-list/no-error degrade path, not the default-range
# mechanism (that gets its own dedicated coverage in Section 3f below).
check("get_daily_logs: missing dir → empty list, no error",
      metadata_map.get_daily_logs(date_to="2099-12-31") ==
      {"data": [], "error": None})
check("get_fail_logs: missing dir → empty list, no error",
      metadata_map.get_fail_logs(date_to="2099-12-31") ==
      {"data": [], "error": None})
check("get_recent_logs: missing dir → empty list, no error",
      metadata_map.get_recent_logs(date_to="2099-12-31") ==
      {"data": [], "error": None})

# ── 3b. Happy path — device_table / quality_log / stats / source_api_log / token_log

cfg.LOG_DIR.mkdir(parents=True, exist_ok=True)

_DEVICE_TABLE_FIXTURE = {"devices": [{"deviceId": "123", "model": "Fenix"}]}
cfg.DEVICE_TABLE_FILE.write_text(json.dumps(_DEVICE_TABLE_FIXTURE), encoding="utf-8")
check("get_device_table: happy path → real content",
      metadata_map.get_device_table() == {"data": _DEVICE_TABLE_FIXTURE, "error": None})

# v1.7.9.1: get_stats counts a recheck flag only while the day is inside the retry window, so the two days are
# relative to today (two consecutive recent days: 100 % coverage, the flagged one is an open recheck) — a fixed
# date would make the "recheck" number depend on the day the test runs.
from datetime import date as _ql_date, timedelta as _ql_td
_QL_D1 = (_ql_date.today() - _ql_td(days=5)).isoformat()
_QL_D2 = (_ql_date.today() - _ql_td(days=4)).isoformat()
_QUALITY_LOG_FIXTURE = {
    "days": [
        {"date": _QL_D1, "quality": "high",     "source": "api",  "recheck": False},
        {"date": _QL_D2, "quality": "standard", "source": "bulk", "recheck": True},
    ],
    "integrity_warnings": [],
}
cfg.QUALITY_LOG_FILE.write_text(json.dumps(_QUALITY_LOG_FIXTURE), encoding="utf-8")
# v1.7.0.4: explicit wide-open range, not the no-args default — this
# check is about the JSON round-trip (device_table-style happy path),
# not about the default-range mechanism (Section 3f below).
check("get_quality_log: happy path → real content",
      metadata_map.get_quality_log(date_from="2000-01-01", date_to="2099-12-31") ==
      {"data": _QUALITY_LOG_FIXTURE, "error": None})

check("get_stats: happy path → real content", metadata_map.get_stats() == {
    "data": {
        "total": 2, "high": 1, "standard": 1, "failed": 0, "recheck": 1,
        "missing": 0, "date_min": _QL_D1, "date_max": _QL_D2,
        "coverage_pct": 100, "last_api": _QL_D1, "last_bulk": _QL_D2,
        "integrity_warnings": [],
    },
    "error": None,
})

# v1.7.0.4: fixture corrected to match source_api_log.json's real shape
# — top-level keys ARE the ISO dates themselves (verified against a
# real archive file during the v1.7.0.4 session), not a nested "calls"
# list. The previous {"calls": [...]} fixture predates this and was
# never actually representative — get_source_api_log()'s new date-key
# filtering made that mismatch impossible to paper over any further,
# since filtering by top-level key against a "calls"-shaped dict would
# silently drop everything. Corrected here rather than worked around.
_SOURCE_API_LOG_FIXTURE = {"2026-03-01": {"status": "ok"}}
cfg.SOURCE_API_LOG.write_text(json.dumps(_SOURCE_API_LOG_FIXTURE), encoding="utf-8")
# Explicit wide-open range — see get_quality_log note above; this check
# is the plain JSON-round-trip/happy-path case, not the filter itself
# (Section 3f below covers date-key filtering with a purpose-built
# multi-day fixture).
check("get_source_api_log: happy path → real content",
      metadata_map.get_source_api_log(date_from="2026-01-01", date_to="2026-12-31") ==
      {"data": _SOURCE_API_LOG_FIXTURE, "error": None})

_TOKEN_LOG_FIXTURE = [{"event": "created", "timestamp": "2026-03-01T08:00:00"}]
(cfg.LOG_DIR / "garmin_token_log.json").write_text(json.dumps(_TOKEN_LOG_FIXTURE), encoding="utf-8")
check("get_token_log: happy path → real content",
      metadata_map.get_token_log() == {"data": _TOKEN_LOG_FIXTURE, "error": None})

# ── 3c. Corrupt JSON — representative case, same _read_json_file code path as
#        the four happy-path functions above ────────────────────────────────

cfg.CAPABILITY_CONFIG_FILE.write_text("{not valid json", encoding="utf-8")
_cc = metadata_map.get_capability_config()
check("get_capability_config: corrupt JSON → data None", _cc["data"] is None)
check("get_capability_config: corrupt JSON → error set", _cc["error"] is not None)

# ── 3d. Raw-log directories — sanitization, multi-file glob, unreadable entry ───
#
# v1.7.0.4: filenames corrected to the real "YYYY-MM-DD_HHMMSS.log" scheme
# (verified against a real archive tree during the v1.7.0.4 session,
# e.g. "daily_2026-08-13_061918.log") — the old bare-date fixture names
# ("2026-03-01.log") never matched that scheme and were never
# representative; get_daily_logs()'s new filename-date filter
# (_LOG_FILENAME_DATE_RE) made that mismatch actually break the test
# (files not matching the pattern are silently skipped, same "unmatched
# → excluded" rule as an unreadable file — see metadata_map.py). Both
# dated files are given the same day here (only their HHMMSS differs),
# since this section is about sanitization/glob/skip behaviour, not
# about date-range filtering itself (that gets its own dedicated
# coverage in Section 3f). Explicit date_from/date_to passed to avoid
# the unrelated 30-day-default "note" field interfering with this
# section's checks.

cfg.LOG_DAILY_DIR.mkdir(parents=True, exist_ok=True)
(cfg.LOG_DAILY_DIR / "daily_2026-03-01_060000.log").write_text(
    "sync completed successfully\n"
    "password: hunter2 — should be dropped entirely\n"
    "user contact: foo@bar.com from 10.0.0.5\n",
    encoding="utf-8",
)
(cfg.LOG_DAILY_DIR / "daily_2026-03-01_070000.log").write_text("second file, second line\n", encoding="utf-8")
(cfg.LOG_DAILY_DIR / "notes.txt").write_text("not a .log file — must be ignored\n", encoding="utf-8")
(cfg.LOG_DAILY_DIR / "broken.log").mkdir()  # directory named *.log — open() raises OSError, must be skipped

_daily = metadata_map.get_daily_logs(date_from="2026-01-01", date_to="2026-12-31")
check("get_daily_logs: error is None",               _daily["error"] is None)
check("get_daily_logs: explicit range → no 'note' field",
      "note" not in _daily)
check("get_daily_logs: secret line dropped",
      not any("hunter2" in line for line in _daily["data"]))
check("get_daily_logs: PII line masked, not dropped",
      "user contact: [EMAIL] from [IP]" in _daily["data"])
check("get_daily_logs: harmless line unchanged",
      "sync completed successfully" in _daily["data"])
check("get_daily_logs: second file included (multi-file glob)",
      "second file, second line" in _daily["data"])
check("get_daily_logs: non-.log file ignored",
      not any("not a .log file" in line for line in _daily["data"]))
check("get_daily_logs: unreadable entry (dir named *.log) skipped, no crash",
      len(_daily["data"]) == 3)
check("get_daily_logs: sorted file order preserved",
      _daily["data"].index("sync completed successfully") <
      _daily["data"].index("second file, second line"))

# v1.7.0.4: "fail.log"/"recent.log" do not match _LOG_FILENAME_DATE_RE
# (no "YYYY-MM-DD_HHMMSS" stamp in the name), so they are silently
# skipped by the new filename-date filter regardless of date_from/
# date_to — same "unmatched filename → excluded, never raise" behaviour
# as an unreadable file. Renamed to a real, dated filename so this
# section keeps testing what it was testing (own-directory read +
# sanitization), rather than accidentally testing the filename-filter's
# skip path instead. Filename-date-filter correctness itself gets
# dedicated coverage in Section 3f below.
cfg.LOG_FAIL_DIR.mkdir(parents=True, exist_ok=True)
(cfg.LOG_FAIL_DIR / "garmin_2026-03-01_080000.log").write_text(
    "fail entry, nothing sensitive\n", encoding="utf-8")
check("get_fail_logs: reads its own directory, sanitized",
      metadata_map.get_fail_logs(date_from="2026-01-01", date_to="2026-12-31") ==
      {"data": ["fail entry, nothing sensitive"], "error": None})

cfg.LOG_RECENT_DIR.mkdir(parents=True, exist_ok=True)
(cfg.LOG_RECENT_DIR / "garmin_2026-03-01_080000.log").write_text(
    "recent entry, nothing sensitive\n", encoding="utf-8")
check("get_recent_logs: reads its own directory, sanitized",
      metadata_map.get_recent_logs(date_from="2026-01-01", date_to="2026-12-31") ==
      {"data": ["recent entry, nothing sensitive"], "error": None})

# ── 3e. Hard exclusion — GARMIN_TOKEN_FILE / garmin_token.enc never referenced
#        in the module's actual code. The docstring mentions both by name to
#        document the exclusion, so it is deliberately excluded here: splitting
#        the source on triple-quotes and keeping only the even-indexed (i.e.
#        non-docstring) segments strips every docstring, module- and function-
#        level alike. ──────────────────────────────────────────────────────

_mm_source = (_ROOT / "maps" / "metadata_map.py").read_text(encoding="utf-8")
_mm_code_only = "".join(_mm_source.split('"""')[::2])
check("metadata_map.py: GARMIN_TOKEN_FILE never referenced in code",
      "GARMIN_TOKEN_FILE" not in _mm_code_only)
check("metadata_map.py: garmin_token.enc never referenced in code",
      "garmin_token.enc" not in _mm_code_only)


# ── 3f. Date-range filtering (v1.7.0.4) — the actual new behaviour ─────────────
#
# Dedicated coverage for the filter itself: entries/files strictly
# outside an explicit range are excluded (not just "entries inside are
# kept", which alone would not catch a filter that lets everything
# through), the 30-day default actually narrows a wider fixture, and
# the filename-date regex handles prefixes containing underscores
# (garmin_background_, test_connection_) — the exact case identified as
# a real risk (a naive split-on-first-underscore would misparse these).

# ── date-key filtering — quality_log, narrow range excludes out-of-range days
_QLOG_WIDE_FIXTURE = {
    "days": [
        {"date": "2026-01-10", "quality": "high", "source": "api", "recheck": False},
        {"date": "2026-06-15", "quality": "high", "source": "api", "recheck": False},
        {"date": "2026-06-16", "quality": "high", "source": "api", "recheck": False},
    ],
    "integrity_warnings": ["unrelated, always passed through"],
}
cfg.QUALITY_LOG_FILE.write_text(json.dumps(_QLOG_WIDE_FIXTURE), encoding="utf-8")

_qlog_filtered = metadata_map.get_quality_log(date_from="2026-06-15", date_to="2026-06-16")
check("get_quality_log: date range excludes out-of-range day",
      not any(d["date"] == "2026-01-10" for d in _qlog_filtered["data"]["days"]))
check("get_quality_log: date range keeps in-range days",
      {d["date"] for d in _qlog_filtered["data"]["days"]} == {"2026-06-15", "2026-06-16"})
check("get_quality_log: integrity_warnings passed through unfiltered (not date-indexed)",
      _qlog_filtered["data"]["integrity_warnings"] == ["unrelated, always passed through"])
check("get_quality_log: explicit range → no 'note' field",
      "note" not in _qlog_filtered)

_qlog_default = metadata_map.get_quality_log()
check("get_quality_log: no args → 'note' field present",
      "note" in _qlog_default)
check("get_quality_log: no args → default range excludes the oldest day "
      "(2026-01-10 is >30 days before the latest day, 2026-06-16)",
      not any(d["date"] == "2026-01-10" for d in _qlog_default["data"]["days"]))
check("get_quality_log: no args → default range keeps the latest day",
      any(d["date"] == "2026-06-16" for d in _qlog_default["data"]["days"]))

# ── date-key filtering — source_api_log, same mechanism, dict-of-dates shape
_SALOG_WIDE_FIXTURE = {
    "2026-01-10": {"status": "ok"},
    "2026-06-15": {"status": "ok"},
    "2026-06-16": {"status": "ok"},
}
cfg.SOURCE_API_LOG.write_text(json.dumps(_SALOG_WIDE_FIXTURE), encoding="utf-8")

_salog_filtered = metadata_map.get_source_api_log(date_from="2026-06-15", date_to="2026-06-16")
check("get_source_api_log: date range excludes out-of-range key",
      "2026-01-10" not in _salog_filtered["data"])
check("get_source_api_log: date range keeps in-range keys",
      set(_salog_filtered["data"].keys()) == {"2026-06-15", "2026-06-16"})
check("get_source_api_log: explicit range → no 'note' field",
      "note" not in _salog_filtered)

# ── filename-date filtering — prefixes containing underscores must not
#    confuse the regex (garmin_background_, test_connection_, mcp_proxy_
#    style prefixes were the specifically identified real-world risk)
shutil.rmtree(cfg.LOG_RECENT_DIR, ignore_errors=True)
cfg.LOG_RECENT_DIR.mkdir(parents=True, exist_ok=True)
(cfg.LOG_RECENT_DIR / "garmin_2026-01-10_080000.log").write_text(
    "old entry\n", encoding="utf-8")
(cfg.LOG_RECENT_DIR / "garmin_background_2026-06-15_071434.log").write_text(
    "background entry\n", encoding="utf-8")
(cfg.LOG_RECENT_DIR / "test_connection_2026-06-16_081325.log").write_text(
    "test connection entry\n", encoding="utf-8")

_recent_filtered = metadata_map.get_recent_logs(date_from="2026-06-15", date_to="2026-06-16")
check("get_recent_logs: filename date filter excludes out-of-range file",
      not any("old entry" in line for line in _recent_filtered["data"]))
check("get_recent_logs: filename date filter handles 'garmin_background_' prefix correctly",
      any("background entry" in line for line in _recent_filtered["data"]))
check("get_recent_logs: filename date filter handles 'test_connection_' prefix correctly",
      any("test connection entry" in line for line in _recent_filtered["data"]))


# ══════════════════════════════════════════════════════════════════════════════
#  4. _sanitize_line() — security filter, per-pattern coverage
# ══════════════════════════════════════════════════════════════════════════════

section("4. _sanitize_line() — security filter")

# secret material — dropped entirely (None)
check("_sanitize_line: JWT fragment dropped",
      _sanitize_line("token: eyJhbGciOiJIUzI1NiJ9.abcdefghij") is None)
check("_sanitize_line: Authorization header dropped",
      _sanitize_line("Authorization: Bearer abc123") is None)
check("_sanitize_line: bearer keyword dropped (case-insensitive)",
      _sanitize_line("BEARER: xyz789") is None)
check("_sanitize_line: refresh_token keyword dropped",
      _sanitize_line("refresh_token=abcdef") is None)
check("_sanitize_line: access-token keyword dropped",
      _sanitize_line("access-token: abcdef") is None)
check("_sanitize_line: id_token keyword dropped",
      _sanitize_line("id_token=abcdef") is None)
check("_sanitize_line: password dropped",
      _sanitize_line("password: hunter2") is None)
check("_sanitize_line: password dropped (case-insensitive)",
      _sanitize_line("PASSWORD=hunter2") is None)
check("_sanitize_line: cookie dropped",
      _sanitize_line("Cookie: session=abc123") is None)

# PII — masked, not dropped
check("_sanitize_line: email masked",
      _sanitize_line("contact me at foo@bar.com please") == "contact me at [EMAIL] please")
check("_sanitize_line: IPv4 masked",
      _sanitize_line("connected from 192.168.1.1") == "connected from [IP]")
check("_sanitize_line: lat masked",
      _sanitize_line("lat=52.520008 recorded") == "lat=[COORD] recorded")
check("_sanitize_line: lon masked",
      _sanitize_line("lon=13.404954 recorded") == "lon=[COORD] recorded")
check("_sanitize_line: multiple PII types in one line all masked",
      _sanitize_line("email foo@bar.com from 10.0.0.5") == "email [EMAIL] from [IP]")

# edge cases
check("_sanitize_line: harmless line unchanged",
      _sanitize_line("sync completed successfully") == "sync completed successfully")
check("_sanitize_line: empty line unchanged",
      _sanitize_line("") == "")
check("_sanitize_line: secret + PII together → dropped (secret check runs first)",
      _sanitize_line("password=hunter2 email foo@bar.com") is None)


# ══════════════════════════════════════════════════════════════════════════════
#  5. gateway_map.get_metadata() — dispatch
# ══════════════════════════════════════════════════════════════════════════════

section("5. gateway_map.get_metadata() — dispatch")

# v1.7.1 — three filename-only kinds added for the SQLite proxy's
# internal sync use (clients/mcp_update.py) — not part of the original
# nine LLM-facing kinds, but registered through the same dispatch
# mechanism per the single-broker-entry-point architecture decision
# (NOTES_v1.7.1_session2.md).
#
# v1.7.1.1 — "raw_file_hashes" added for the raw-passthrough SQLite
# cache's content-change detection (NOTES_v1.7.1.1_session2.md, Ziel 4)
# — deliberately excluded from the zero-arg loop below and from
# _expected_kinds' generic-loop membership: unlike every other kind
# here, gateway_map.get_metadata() requires date_from/date_to for this
# one (see metadata_map.get_raw_file_hashes()'s own docstring — no
# 30-day default, no optional-range branch), so a bare
# gateway_map.get_metadata("raw_file_hashes") call would exercise the
# error path (a TypeError from _parse_iso_date(None), caught and
# degraded into {"data": None, "error": ...}) rather than the success
# path the other kinds' loop iteration below is meant to confirm.
# Tested explicitly with a real range instead, so this kind's actual
# contract is verified rather than incidentally passing via the same
# try/except every other metadata_map function also happens to have.
#
# No ordinal/total kind-count named here on purpose (a prior version of
# this comment said "a fourteenth kind" / "exactly the fourteen
# registered kinds" — off by one, since _expected_kinds already has
# twelve entries, not thirteen — corrected by removing the count
# entirely rather than fixing the number in place: any hard-coded count
# here has to be kept in sync by hand every time a kind is added or
# removed, the exact failure mode that produced this bug. The
# assertion below is a pure set-equality check and needs no restated
# count to be correct; the current total lives in docs/METRICS.md
# (generated, not hand-maintained) for anyone who wants to look it up.)
_expected_kinds = {
    "stats", "device_table", "quality_log", "source_api_log", "token_log",
    "capability_config", "daily_logs", "fail_logs", "recent_logs",
    "daily_log_filenames", "fail_log_filenames", "recent_log_filenames",
    "context_resync_pending", "summary_schema_state",
}
_all_registered_kinds = _expected_kinds | {"raw_file_hashes"}
check("list_metadata_kinds: matches the registered kind set exactly",
      set(gateway_map.list_metadata_kinds()) == _all_registered_kinds)

# v1.7.5.1 Schritt 5: include_internal=False hides the five kinds registered
# for the SQLite proxy's internal sync only; the default stays the full set.
_internal_only = {
    "daily_log_filenames", "fail_log_filenames", "recent_log_filenames",
    "raw_file_hashes", "context_resync_pending", "summary_schema_state",
}
check("list_metadata_kinds(include_internal=False): omits exactly the internal-sync-only kinds",
      set(gateway_map.list_metadata_kinds(include_internal=False))
      == _all_registered_kinds - _internal_only)
check("list_metadata_kinds: default is unchanged (include_internal=True)",
      gateway_map.list_metadata_kinds() == gateway_map.list_metadata_kinds(include_internal=True))

for _kind in sorted(_expected_kinds):
    _result = gateway_map.get_metadata(_kind)
    check(f"get_metadata({_kind!r}): returns data/error envelope",
          isinstance(_result, dict) and "data" in _result and "error" in _result)

# ── v1.7.1.1: raw_file_hashes — mandatory date_from/date_to, tested
#    with a real range rather than the zero-arg loop above (see comment
#    block above for why). _TEST_DATE's raw/ file was written at module
#    setup (_write_raw(_TMPDIR), top of this file) and is still present
#    here — so this section's own range check exercises the real-hash
#    path, with a second, different date (no fixture ever written for
#    it) as the contrasting "no file → None" case, matching
#    metadata_map.get_raw_file_hashes()'s own "hash_hex is None for a
#    day whose raw/ file does not exist" contract.
_rfh_result = gateway_map.get_metadata("raw_file_hashes", date_from=_TEST_DATE, date_to=_TEST_DATE)
check("get_metadata('raw_file_hashes'): returns data/error envelope",
      isinstance(_rfh_result, dict) and "data" in _rfh_result and "error" in _rfh_result)
check("get_metadata('raw_file_hashes'): no error for a valid range",
      _rfh_result["error"] is None)
check("get_metadata('raw_file_hashes'): one entry for the requested day",
      list(_rfh_result["data"].keys()) == [_TEST_DATE])
check("get_metadata('raw_file_hashes'): existing raw/ file yields a real hash string",
      isinstance(_rfh_result["data"][_TEST_DATE], str) and len(_rfh_result["data"][_TEST_DATE]) == 64)
check("get_metadata('raw_file_hashes'): delegates to metadata_map.get_raw_file_hashes()",
      _rfh_result == metadata_map.get_raw_file_hashes(_TEST_DATE, _TEST_DATE))

_rfh_missing_date = "2000-01-01"  # no raw/ file ever written for this date in this fixture
_rfh_missing_result = gateway_map.get_metadata(
    "raw_file_hashes", date_from=_rfh_missing_date, date_to=_rfh_missing_date)
check("get_metadata('raw_file_hashes'): day with no raw/ file yields hash None, not an error",
      _rfh_missing_result == {"data": {_rfh_missing_date: None}, "error": None})

check("get_metadata('stats'): delegates to metadata_map.get_stats()",
      gateway_map.get_metadata("stats") == metadata_map.get_stats())
check("get_metadata('daily_logs'): delegates to metadata_map.get_daily_logs()",
      gateway_map.get_metadata("daily_logs") == metadata_map.get_daily_logs())

# ── v1.7.1: filename-only kinds — same date_from/date_to forwarding as
#    their get_*_logs() siblings, verified against the same content
#    (excluding "data" itself, which naturally differs in shape —
#    filenames vs. sanitized lines — comparing the "error"/"note" keys
#    and delegation target is the actual contract here).
check("get_metadata('daily_log_filenames'): delegates to metadata_map.list_daily_log_filenames()",
      gateway_map.get_metadata("daily_log_filenames") ==
      metadata_map.list_daily_log_filenames())
check("get_metadata('fail_log_filenames'): delegates to metadata_map.list_fail_log_filenames()",
      gateway_map.get_metadata("fail_log_filenames") ==
      metadata_map.list_fail_log_filenames())
check("get_metadata('recent_log_filenames'): delegates to metadata_map.list_recent_log_filenames()",
      gateway_map.get_metadata("recent_log_filenames") ==
      metadata_map.list_recent_log_filenames())

# ── v1.7.2.3: context_resync_pending — internal-sync-only kind, same
#    category as the three filename-only kinds above. Content-level
#    checks here (missing/present/corrupt file), not just the shallow
#    envelope loop earlier in this section.
check("get_metadata('context_resync_pending'): delegates to "
      "metadata_map.get_context_resync_pending()",
      gateway_map.get_metadata("context_resync_pending") ==
      metadata_map.get_context_resync_pending())

_crp_path = cfg.CONTEXT_RESYNC_PENDING_FILE
check("get_context_resync_pending: no marker file yet — empty list, not an error",
      metadata_map.get_context_resync_pending() == {"data": [], "error": None})

_crp_path.parent.mkdir(parents=True, exist_ok=True)
_crp_path.write_text(
    json.dumps({"pending": [{"date": "2026-03-05", "source": "weather"}]}),
    encoding="utf-8")
check("get_context_resync_pending: existing marker — returns its pending list",
      metadata_map.get_context_resync_pending() ==
      {"data": [{"date": "2026-03-05", "source": "weather"}], "error": None})

_crp_path.write_text("{ not valid json", encoding="utf-8")
_crp_corrupt = metadata_map.get_context_resync_pending()
check("get_context_resync_pending: corrupt JSON — degrades to data=None, error set",
      _crp_corrupt["data"] is None and _crp_corrupt["error"] is not None)

_crp_path.unlink()  # restore no-marker state for any later section

# ── v1.7.6.6: summary_schema_state — internal-sync-only kind: which schema numbers the summary/ files carry
#    (clients/mcp_update.py tells the SQLite cache to re-read the health days after a schema migration).
from unittest.mock import patch as _patch5

check("get_metadata('summary_schema_state'): delegates to metadata_map.get_summary_schema_state()",
      gateway_map.get_metadata("summary_schema_state") == metadata_map.get_summary_schema_state())
check("summary_schema_state is an internal-sync-only kind: not among the kinds the LLM is offered",
      "summary_schema_state" in gateway_map.list_metadata_kinds()
      and "summary_schema_state" not in gateway_map.list_metadata_kinds(include_internal=False))


def _put_ss(name, doc):
    cfg.SUMMARY_DIR.mkdir(parents=True, exist_ok=True)
    (cfg.SUMMARY_DIR / name).write_text(doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8")


def _ss():
    return metadata_map.get_summary_schema_state()


shutil.rmtree(cfg.SUMMARY_DIR, ignore_errors=True)
check("get_summary_schema_state: no summary folder — files 0, min/max None, no error",
      _ss() == {"data": {"files": 0, "min": None, "max": None, "unreadable": 0}, "error": None})
cfg.SUMMARY_DIR.mkdir(parents=True, exist_ok=True)
check("get_summary_schema_state: an empty summary folder gives the same answer",
      _ss() == {"data": {"files": 0, "min": None, "max": None, "unreadable": 0}, "error": None})

for _d in ("2026-05-01", "2026-05-02", "2026-05-03"):
    _put_ss(f"garmin_{_d}.json", {"date": _d, "schema_version": 4})
_put_ss("garmin_dataformat.json", {"schema_version": 1})          # not a day file
_put_ss("notes.json", {"schema_version": 1})
check("get_summary_schema_state: all on one number — min = max, files that are no day file are not counted",
      _ss()["data"] == {"files": 3, "min": 4, "max": 4, "unreadable": 0})

_put_ss("garmin_2026-05-04.json", {"date": "2026-05-04", "schema_version": 5})
check("get_summary_schema_state: two numbers — min and max differ",
      _ss()["data"] == {"files": 4, "min": 4, "max": 5, "unreadable": 0})

_put_ss("garmin_2026-05-05.json", {"date": "2026-05-05"})
check("get_summary_schema_state: a summary without schema_version counts as 0 (the oldest)",
      _ss()["data"] == {"files": 5, "min": 0, "max": 5, "unreadable": 0})
for _label, _bad in (("true", True), ("text", "5"), ("float", 5.0), ("null", None), ("list", [5])):
    shutil.rmtree(cfg.SUMMARY_DIR, ignore_errors=True)
    _put_ss("garmin_2026-05-01.json", {"date": "2026-05-01", "schema_version": 4})
    _put_ss("garmin_2026-05-02.json", {"date": "2026-05-02", "schema_version": _bad})
    check(f"get_summary_schema_state: schema_version {_label} is no whole number — counts as 0",
          _ss()["data"] == {"files": 2, "min": 0, "max": 4, "unreadable": 0})

shutil.rmtree(cfg.SUMMARY_DIR, ignore_errors=True)
_put_ss("garmin_2026-05-01.json", {"date": "2026-05-01", "schema_version": 5})
_put_ss("garmin_2026-05-02.json", "{ not json")
_put_ss("garmin_2026-05-03.json", [1, 2])
_put_ss("garmin_2026-05-04.json", "")
check("get_summary_schema_state: damaged files (no JSON, no object, empty) are only counted as unreadable and left out of min/max",
      _ss()["data"] == {"files": 4, "min": 5, "max": 5, "unreadable": 3})
shutil.rmtree(cfg.SUMMARY_DIR, ignore_errors=True)
_put_ss("garmin_2026-05-02.json", "{ not json")
check("get_summary_schema_state: only damaged files — files 1, min/max None",
      _ss()["data"] == {"files": 1, "min": None, "max": None, "unreadable": 1})
_put_ss("garmin_2026-05-01.json", {"date": "2026-05-01", "schema_version": 5})
with _patch5.object(metadata_map, "_read_json_file", side_effect=RuntimeError("boom")):
    _ss_err = _ss()
check("get_summary_schema_state: an unexpected error degrades to data=None, error set — never raises",
      _ss_err["data"] is None and "boom" in _ss_err["error"])
shutil.rmtree(cfg.SUMMARY_DIR, ignore_errors=True)
check("get_metadata('daily_log_filenames', date_from/date_to): forwards to metadata_map",
      gateway_map.get_metadata("daily_log_filenames", date_from="2026-06-15", date_to="2026-06-16") ==
      metadata_map.list_daily_log_filenames(date_from="2026-06-15", date_to="2026-06-16"))

# ── v1.7.0.4: get_metadata() passes date_from/date_to through only for
#    the five date-filterable kinds; the four untouched kinds keep their
#    original, parameterless call signature exactly as before.
check("get_metadata('quality_log', date_from/date_to): forwards to metadata_map",
      gateway_map.get_metadata("quality_log", date_from="2026-06-15", date_to="2026-06-16") ==
      metadata_map.get_quality_log(date_from="2026-06-15", date_to="2026-06-16"))
check("get_metadata('stats', date_from/date_to): silently ignored, not a TypeError",
      gateway_map.get_metadata("stats", date_from="2026-06-15", date_to="2026-06-16") ==
      metadata_map.get_stats())

try:
    gateway_map.get_metadata("banana")
    check("get_metadata: unknown kind raises ValueError", False)
except ValueError:
    check("get_metadata: unknown kind raises ValueError", True)


# ══════════════════════════════════════════════════════════════════════════════
#  6. Bulk track in the intraday read (v1.7.6)
# ══════════════════════════════════════════════════════════════════════════════

section("6. garmin_health_map — bulk track for heart_rate_series (v1.7.6)")

import garmin_bulk_writer as _bw6
from datetime import datetime as _dt6, timezone as _tz6
from unittest.mock import patch as _patch6

_T6 = int(_dt6(2026, 5, 1, 22, 0, tzinfo=_tz6.utc).timestamp() * 1000)     # 22:00Z = 00:00 local on 2026-05-02 at +2 h
_BULK_VALUES6 = [[_T6, 61], [_T6 + 60000, 62], [_T6 + 120000, 64]]


def _put_raw6(day, doc):
    cfg.RAW_DIR.mkdir(parents=True, exist_ok=True)
    (cfg.RAW_DIR / f"{cfg.RAW_FILE_PREFIX}{day}.json").write_text(json.dumps({"date": day, **doc}), encoding="utf-8")


def _put_bulk6(day, offset=2.0, dst=False, values=None, schema=1, drop=(), raw_text=None):
    cfg.BULK_RAW_DIR.mkdir(parents=True, exist_ok=True)
    values = _BULK_VALUES6 if values is None else values
    doc = {"date": day, "schema_version": schema, "utc_offset_hours": offset, "utc_offset_end_hours": (offset + (1.0 if dst else 0.0)) if isinstance(offset, float) else offset,
           "dst_transition": dst, "offset_source": "prev_day_end", "source_files": ["a" * 64],
           "sections": {"intraday": {"heart_rate": {"count": len(values), "values": values}}}}
    for key in drop:
        doc.pop(key, None)
    (cfg.BULK_RAW_DIR / f"{cfg.BULK_FILE_PREFIX}{day}.json").write_text(raw_text if raw_text is not None else json.dumps(doc), encoding="utf-8")


def _hr6(day, field="heart_rate_series"):
    return garmin_health_map.get(field, day, day, resolution="intraday")["values"][0]


_API_SERIES6 = [[_T6, 80], [_T6 + 60000, 81]]
_put_raw6("2026-05-01", {"heart_rates": {"startTimestampGMT": "2026-04-30T22:00:00.0", "startTimestampLocal": "2026-05-01T00:00:00.0",
                                         "endTimestampGMT": "2026-05-01T22:00:00.0", "endTimestampLocal": "2026-05-02T00:00:00.0",
                                         "heartRateValues": _API_SERIES6}})
_put_bulk6("2026-05-01", values=[[_T6, 99], [_T6 + 60000, 98], [_T6 + 120000, 97], [_T6 + 180000, 96]])      # fuller than the API day
_put_bulk6("2026-05-02")                                                                                      # bulk only, no raw file
_put_raw6("2026-05-03", {"heart_rates": {"heartRateValues": []}})
_put_bulk6("2026-05-03")
_put_raw6("2026-05-04", {"stats": {"totalSteps": 1}})
_put_bulk6("2026-05-04")
_put_raw6("2026-05-05", {"stats": {"totalSteps": 1}})                                                         # raw, nothing else
_put_bulk6("2026-05-06", offset=1.0, dst=True)
_put_bulk6("2026-05-07", raw_text="{ not json")
_put_bulk6("2026-05-08", schema=2)
_put_bulk6("2026-05-09", drop=("utc_offset_hours",))
_put_bulk6("2026-05-10", raw_text="{ not json")
_put_raw6("2026-05-10", {"heart_rates": {"heartRateValues": []}})
_put_bulk6("2026-05-11", drop=("sections",))
_put_bulk6("2026-05-12", offset="two")
_put_bulk6("2026-05-13", values=[])
_put_bulk6("2026-05-15", values="oops")
_put_bulk6("2026-05-16", values=[[_T6, None]])
_put_bulk6("2026-05-17", schema=0)
_put_bulk6("2026-05-18", schema=True)
_put_raw6("2026-05-23", {"stats": {"totalSteps": 1}})
_put_bulk6("2026-05-14")
_put_raw6("2026-05-14", {"stress": {"stressValuesArray": [[_T6, 25]], "stressChartValueOffset": 0}})

# the day the API has: the API wins, the bulk day is not even read
with _patch6.object(garmin_health_map, "_read_bulk_series", wraps=garmin_health_map._read_bulk_series) as _rb:
    _e_api = _hr6("2026-05-01")
check("bulk track: a day the API has a series for -> source 'api', the bulk file is not read", _e_api["series_source"] == "api" and _rb.call_count == 0)
check("bulk track: ... with the API's own values, even though the bulk day is fuller",
      [p["value"] for p in _e_api["series"]] == [80.0, 81.0])
check("bulk track: ... shifted by the API day's own offset pair (+2 h: 22:00Z = 00:00 local)", _e_api["series"][0]["ts"] == "2026-05-02T00:00:00")

_e_b = _hr6("2026-05-02")
check("bulk track: no raw file, a bulk day -> source 'bulk'", _e_b["series_source"] == "bulk" and len(_e_b["series"]) == 3)
check("bulk track: the series has the form of an API series: {'ts', 'value'} with a float value",
      all(set(p) == {"ts", "value"} and isinstance(p["value"], float) for p in _e_b["series"]))
check("bulk track: the offset of the silo head is applied (22:00Z + 2 h = 00:00 local)",
      [p["ts"] for p in _e_b["series"]] == ["2026-05-02T00:00:00", "2026-05-02T00:01:00", "2026-05-02T00:02:00"]
      and [p["value"] for p in _e_b["series"]] == [61.0, 62.0, 64.0])
check("bulk track: the entry keeps its keys date, series, dst_transition and adds series_source",
      set(_e_b) == {"date", "series", "dst_transition", "series_source"} and _e_b["date"] == "2026-05-02" and _e_b["dst_transition"] is False)
check("bulk track: an API day empty after normalising ([]) -> bulk", _hr6("2026-05-03")["series_source"] == "bulk")
check("bulk track: a raw file without the heart-rate section -> bulk", _hr6("2026-05-04")["series_source"] == "bulk")

_e_none = _hr6("2026-05-05")
check("bulk track: a raw file and no bulk day -> series None, source None, as before",
      _e_none["series"] is None and _e_none["series_source"] is None and _e_none["dst_transition"] is False)
_e_nothing = _hr6("2026-05-20")
check("bulk track: no file at all -> series None, source None", _e_nothing["series"] is None and _e_nothing["series_source"] is None)

_e_dst = _hr6("2026-05-06")
check("bulk track: a day with a time change in the silo head -> dst_transition True, the start-of-day offset (+1 h) is used",
      _e_dst["dst_transition"] is True and _e_dst["series_source"] == "bulk"
      and _e_dst["series"][0]["ts"] == "2026-05-01T23:00:00")

with _patch6.object(garmin_health_map.log, "warning") as _warn6:
    for _day6, _why6 in (("2026-05-07", "damaged JSON"), ("2026-05-08", "a newer schema_version"), ("2026-05-09", "no utc_offset_hours"),
                         ("2026-05-11", "no sections"), ("2026-05-12", "an offset that is not a number"),
                         ("2026-05-15", "samples that are not a list"), ("2026-05-17", "schema_version 0"),
                         ("2026-05-18", "schema_version true")):
        _e6 = _hr6(_day6)
        check(f"bulk track: {_why6} -> as if there were no bulk day, no exception", _e6["series"] is None and _e6["series_source"] is None)
    _bulk_warns6 = lambda: [c for c in _warn6.call_args_list if "bulk day" in str(c)]      # noqa: E731  (the API read warns about its own offsets too)
    check("bulk track: a bulk day that cannot be used is a warning in the log", len(_bulk_warns6()) == 8)
    _warn6.reset_mock()
    _hr6("2026-05-07")
    _hr6("2026-05-07", "heart_rate_series")
    check("bulk track: ... once per day and process, not again at the next read", len(_bulk_warns6()) == 0)
    _warn6.reset_mock()
    _hr6("2026-05-21")                  # days nobody has read before: no file at all, a raw file only, a usable bulk day
    _hr6("2026-05-23")
    _hr6("2026-05-02")
    check("bulk track: a day without a bulk day, and a usable one, give no warning about a bulk day", len(_bulk_warns6()) == 0)
_e_eb = _hr6("2026-05-10")
check("bulk track: an empty API series and an unusable bulk day -> the API's [] stays, source None",
      _e_eb["series"] == [] and _e_eb["series_source"] is None)
_ex6 = garmin_health_map._FIELD_MAP["heart_rate_series"]["intraday"][2]
check("bulk track: samples that all drop out (no value) are not a series: the helper gives None, not []",
      garmin_health_map._read_bulk_series("heart_rate_series", "2026-05-16", _ex6) is None)
check("bulk track: the helper does not read the heart-rate samples for a field that has no bulk track",
      garmin_health_map._read_bulk_series("stress_series", "2026-05-02", _ex6) is None)
_e_empty6 = _hr6("2026-05-13")
check("bulk track: a bulk day without samples is not a series (None, source None)", _e_empty6["series"] is None and _e_empty6["series_source"] is None)

check("bulk track: stress_series never asks the bulk store, even where a bulk day exists",
      _hr6("2026-05-02", "stress_series")["series"] is None and _hr6("2026-05-02", "stress_series")["series_source"] is None)
check("bulk track: ... but carries series_source 'api' where the API has a stress series", _hr6("2026-05-14", "stress_series")["series_source"] == "api")
check("bulk track: the other intraday fields carry series_source too (None without data)",
      all("series_source" in garmin_health_map.get(f, "2026-05-20", "2026-05-20", resolution="intraday")["values"][0]
          for f in ("stress_series", "spo2_series", "respiration_series", "body_battery_series", "steps_series")))
check("bulk track: only heart_rate_series has a bulk track (v1.7.9.4: after the API and the Personal track)",
      [f for f, tr in garmin_health_map._SERIES_TRACKS.items() if "bulk" in tr] == ["heart_rate_series"]
      and set(garmin_health_map._BULK_SERIES_KEY) == {"heart_rate_series"})
check("bulk track: the schema version the reader accepts is the one the writer writes", garmin_health_map._BULK_MAX_SCHEMA == _bw6.BULK_SCHEMA_VERSION)

_range6 = garmin_health_map.get("heart_rate_series", "2026-05-01", "2026-05-03", resolution="intraday")
check("bulk track: a range gives every day in order with its own source",
      [(e["date"], e["series_source"]) for e in _range6["values"]] == [("2026-05-01", "api"), ("2026-05-02", "bulk"), ("2026-05-03", "bulk")]
      and _range6["source_resolution"] == "intraday" and _range6["fallback"] is False)
_via6 = health_map.get("heart_rate_series", "2026-05-02", "2026-05-02", resolution="intraday")
check("bulk track: through health_map and gateway_map the key arrives unchanged",
      _via6["garmin"]["values"][0]["series_source"] == "bulk"
      and gateway_map.get("heart_rate_series", "2026-05-02", "2026-05-02", resolution="intraday")["health"]["garmin"]["values"][0]["series_source"] == "bulk")
check("bulk track: the daily read is untouched (heart_rate_series has no daily form: falls back to intraday as before)",
      garmin_health_map.get("heart_rate_series", "2026-05-02", "2026-05-02", resolution="daily")["fallback"] is True)

shutil.rmtree(cfg.BULK_RAW_DIR, ignore_errors=True)
check("bulk track: without a bulk store at all the read is as before",
      _hr6("2026-05-02")["series"] is None and _hr6("2026-05-02")["series_source"] is None and _hr6("2026-05-01")["series_source"] == "api")

# ══════════════════════════════════════════════════════════════════════════════
#  6b. Personal track in the intraday read (v1.7.9.4, P3d-1)
# ══════════════════════════════════════════════════════════════════════════════

section("6b. garmin_health_map — Personal track for heart_rate_series (v1.7.9.4)")

import garmin_personal_writer as _pw6b
import garmin_density as _dens6b

_HR_KEYS6B = {"startTimestampGMT": "2026-07-01T22:00:00.0", "startTimestampLocal": "2026-07-02T00:00:00.0",
              "endTimestampGMT": "2026-07-02T22:00:00.0", "endTimestampLocal": "2026-07-03T00:00:00.0"}


def _hrdoc6b(values, keys=None):
    return {**(_HR_KEYS6B if keys is None else keys), "heartRateValues": values}


def _put_personal6b(day, raw=None, schema=1, raw_text=None, doc=None):
    cfg.PERSONAL_RAW_DIR.mkdir(parents=True, exist_ok=True)
    body = doc if doc is not None else {"date": day, "schema_version": schema, "generated_by": "t", "origin": "personal_api",
                                       "fetched_at": "2026-12-01T00:00:00", "raw": raw}
    (cfg.PERSONAL_RAW_DIR / f"{cfg.PERSONAL_FILE_PREFIX}{day}.json").write_text(raw_text if raw_text is not None else json.dumps(body), encoding="utf-8")


def _pers_raw6b(day, values, keys=None, **more):
    return {"date": day, "heart_rates": _hrdoc6b(values, keys), **more}


_T6B = int(_dt6(2026, 7, 1, 22, 0, tzinfo=_tz6.utc).timestamp() * 1000)         # 22:00Z = 00:00 local on 2026-07-02 at +2 h
_P3 = [[_T6B, 70], [_T6B + 60000, 71], [_T6B + 120000, 72]]
_A2 = [[_T6B, 80], [_T6B + 60000, 81]]
_A3 = [[_T6B, 80], [_T6B + 60000, 81], [_T6B + 120000, 82]]

# 07-01 pure Personal day, no raw file, no bulk day
_put_personal6b("2026-07-01", _pers_raw6b("2026-07-01", _P3))
# 07-02 API with 2 values, Personal with 3 -> Personal
_put_raw6("2026-07-02", {"heart_rates": _hrdoc6b(_A2)})
_put_personal6b("2026-07-02", _pers_raw6b("2026-07-02", _P3))
# 07-03 tie (3 against 3) -> API
_put_raw6("2026-07-03", {"heart_rates": _hrdoc6b(_A3)})
_put_personal6b("2026-07-03", _pers_raw6b("2026-07-03", _P3))
# 07-04 API with 3, Personal with 2 -> API
_put_raw6("2026-07-04", {"heart_rates": _hrdoc6b(_A3)})
_put_personal6b("2026-07-04", _pers_raw6b("2026-07-04", _A2))
# 07-05 API empty ([]), Personal has a series -> Personal
_put_raw6("2026-07-05", {"heart_rates": _hrdoc6b([])})
_put_personal6b("2026-07-05", _pers_raw6b("2026-07-05", _P3))
# 07-06 API only, no Personal file
_put_raw6("2026-07-06", {"heart_rates": _hrdoc6b(_A2)})
# 07-07 Personal and Bulk, no API -> Personal (before bulk)
_put_personal6b("2026-07-07", _pers_raw6b("2026-07-07", _P3))
_put_bulk6("2026-07-07", values=[[_T6B, 1], [_T6B + 60000, 2], [_T6B + 120000, 3], [_T6B + 180000, 4], [_T6B + 240000, 5]])
# 07-08 API with 2 values, Personal with 3, Bulk with 5 -> Personal (bulk is not compared)
_put_raw6("2026-07-08", {"heart_rates": _hrdoc6b(_A2)})
_put_personal6b("2026-07-08", _pers_raw6b("2026-07-08", _P3))
_put_bulk6("2026-07-08", values=[[_T6B, 1], [_T6B + 60000, 2], [_T6B + 120000, 3], [_T6B + 180000, 4], [_T6B + 240000, 5]])
# 07-09 Personal day without a usable series, Bulk -> Bulk
_put_personal6b("2026-07-09", _pers_raw6b("2026-07-09", []))
_put_bulk6("2026-07-09")
# 07-10 offset pair with a time change (end 1 h later than start) -> dst_transition True, start offset used
_put_personal6b("2026-07-10", _pers_raw6b("2026-07-10", _P3, keys={**_HR_KEYS6B, "endTimestampLocal": "2026-07-03T01:00:00.0"}))
# unusable Personal days: the API series stays (07-11 .. 07-18 have an API day with 2 values) or nothing
_put_personal6b("2026-07-11", raw_text="{ not json")
_put_personal6b("2026-07-12", _pers_raw6b("2026-07-12", _P3), schema=2)
_put_personal6b("2026-07-13", _pers_raw6b("2026-07-13", _P3), schema=0)
_put_personal6b("2026-07-14", _pers_raw6b("2026-07-14", _P3), schema=True)
_put_personal6b("2026-07-15", _pers_raw6b("2026-07-15", _P3), schema="1")
_put_personal6b("2026-07-16", _pers_raw6b("2026-07-16", _P3), doc={"date": "2026-07-16", "schema_version": 1, "raw": _pers_raw6b("2026-07-17", _P3)})     # raw of another day
_put_personal6b("2026-07-17", doc={"date": "2026-07-17", "schema_version": 1, "raw": "oops"})
_put_personal6b("2026-07-18", raw_text=json.dumps([1, 2]))
_put_personal6b("2026-07-19", {"date": "2026-07-19", "heart_rates": {"heartRateValues": _P3}})                                                     # array without timestamp pair
_put_personal6b("2026-07-20", {"date": "2026-07-20", "stats": {"totalSteps": 1}})                                                                    # no heart-rate section
_put_personal6b("2026-07-21", {"date": "2026-07-21", "heart_rates": {**_HR_KEYS6B}})                                                                  # section without an array
_put_raw6("2026-07-24", {"heart_rates": _hrdoc6b(_A2)})
cfg.PERSONAL_RAW_DIR.mkdir(parents=True, exist_ok=True)
(cfg.PERSONAL_RAW_DIR / f"{cfg.PERSONAL_FILE_PREFIX}2026-07-24.json").write_bytes(b'{"x": "\xff\xfe"}')                                     # bytes that are no UTF-8
for _d6b in ("2026-07-11", "2026-07-12", "2026-07-13", "2026-07-14", "2026-07-15", "2026-07-16", "2026-07-17", "2026-07-18", "2026-07-19", "2026-07-20", "2026-07-21"):
    _put_raw6(_d6b, {"heart_rates": _hrdoc6b(_A2)})
# 07-22 a Personal day for the stress field only: the other fields never read it
_put_personal6b("2026-07-22", {"date": "2026-07-22", "stress": {"stressValuesArray": [[_T6B, 25]], "stressChartValueOffset": 0, **_HR_KEYS6B}})

_e1 = _hr6("2026-07-01")
check("personal track: a day only the Personal store has -> source 'personal'", _e1["series_source"] == "personal" and len(_e1["series"]) == 3)
check("personal track: ... in the form of an API series: {'ts', 'value'} with a float value, the day's own offset (+2 h) applied",
      all(set(p) == {"ts", "value"} and isinstance(p["value"], float) for p in _e1["series"])
      and [p["ts"] for p in _e1["series"]] == ["2026-07-02T00:00:00", "2026-07-02T00:01:00", "2026-07-02T00:02:00"]
      and [p["value"] for p in _e1["series"]] == [70.0, 71.0, 72.0])
check("personal track: the entry keeps its four keys and no time change is reported for an even offset pair",
      set(_e1) == {"date", "series", "dst_transition", "series_source"} and _e1["dst_transition"] is False)
check("personal track: more values than the API -> Personal wins, whole (no mixing)",
      _hr6("2026-07-02")["series_source"] == "personal" and [p["value"] for p in _hr6("2026-07-02")["series"]] == [70.0, 71.0, 72.0])
check("personal track: the same number of values -> the API wins (tie)",
      _hr6("2026-07-03")["series_source"] == "api" and [p["value"] for p in _hr6("2026-07-03")["series"]] == [80.0, 81.0, 82.0])
check("personal track: fewer values than the API -> the API wins",
      _hr6("2026-07-04")["series_source"] == "api" and len(_hr6("2026-07-04")["series"]) == 3)
check("personal track: an API day empty after normalising ([]) and a Personal series -> Personal",
      _hr6("2026-07-05")["series_source"] == "personal")
check("personal track: no Personal file -> the API series as before", _hr6("2026-07-06")["series_source"] == "api" and len(_hr6("2026-07-06")["series"]) == 2)
check("personal track: Personal before bulk: a day with both and no API series -> Personal",
      _hr6("2026-07-07")["series_source"] == "personal" and len(_hr6("2026-07-07")["series"]) == 3)
check("personal track: bulk is not compared by density: API 2, Personal 3, bulk 5 -> Personal",
      _hr6("2026-07-08")["series_source"] == "personal")
_e9 = _hr6("2026-07-09")
check("personal track: a Personal day without a usable series -> the bulk series (the track order goes on)",
      _e9["series_source"] == "bulk" and len(_e9["series"]) == 3)
_e10 = _hr6("2026-07-10")
check("personal track: a time change in the day's own offset pair -> dst_transition True, the start offset (+2 h) used",
      _e10["series_source"] == "personal" and _e10["dst_transition"] is True and _e10["series"][0]["ts"] == "2026-07-02T00:00:00")
check("personal track: the winner's dst_transition counts: an API series that wins keeps its own flag",
      _hr6("2026-07-03")["dst_transition"] is False)

# no Personal file: not opened (and no warning)
with _patch6.object(garmin_health_map, "_read_personal_series", wraps=garmin_health_map._read_personal_series) as _rp:
    _hr6("2026-07-06")
    _hr6("2026-07-06", "stress_series")
check("personal track: the reader is asked only for the field that has the track (heart_rate_series, not stress_series)", _rp.call_count == 1)
check("personal track: a field without a Personal track gets None without a file access",
      garmin_health_map._read_personal_series("stress_series", "2026-07-22", "stress", "stressValuesArray", garmin_health_map._FIELD_MAP["stress_series"]["intraday"][2]) is None)
with _patch6.object(Path, "exists", autospec=True, side_effect=Path.exists) as _ex6b:
    garmin_health_map._read_personal_series("stress_series", "2026-07-22", "stress", "stressValuesArray", garmin_health_map._FIELD_MAP["stress_series"]["intraday"][2])
check("personal track: ... not even a look at the file", _ex6b.call_count == 0)
check("personal track: the series fields without a Personal track never read the Personal day (stress_series of a day with a Personal stress array: None)",
      _hr6("2026-07-22", "stress_series")["series"] is None and _hr6("2026-07-22", "stress_series")["series_source"] is None
      and all(_hr6("2026-07-22", f)["series_source"] is None for f in ("respiration_series", "body_battery_series", "steps_series")))

# unusable days behave like "not there", never an exception, one warning per day and process
with _patch6.object(garmin_health_map.log, "warning") as _warn6b:
    _unus = ("2026-07-11", "2026-07-12", "2026-07-13", "2026-07-14", "2026-07-15", "2026-07-16", "2026-07-17", "2026-07-18", "2026-07-19")
    _res = {d: _hr6(d) for d in _unus}
    check("personal track: damaged JSON, a newer schema, schema 0, schema true, schema as text, a raw day of another date, raw not an object, "
          "not a JSON object and an array without a timestamp pair -> the API series stays, source 'api'",
          all(r["series_source"] == "api" and len(r["series"]) == 2 for r in _res.values()))
    _pw6 = lambda: [c for c in _warn6b.call_args_list if "personal day" in str(c)]      # noqa: E731
    check("personal track: ... each is one warning, naming the day", len(_pw6()) == 9 and all(any(d in str(c) for c in _pw6()) for d in _unus))
    _warn6b.reset_mock()
    for _d in _unus:
        _hr6(_d)
        _hr6(_d, "heart_rate_series")
    check("personal track: ... once per day and process, not again at the next read", len(_pw6()) == 0)
    _warn6b.reset_mock()
    for _d in ("2026-07-20", "2026-07-21", "2026-07-06", "2026-07-02", "2026-07-30"):
        _hr6(_d)
    check("personal track: no Personal file, no heart-rate section, a section without an array and a usable day give no warning", len(_pw6()) == 0)
    check("personal track: a day without section or array is not an error: the API series stays",
          _hr6("2026-07-20")["series_source"] == "api" and _hr6("2026-07-21")["series_source"] == "api")
with _patch6.object(garmin_health_map.log, "warning") as _warn6c:
    _e24 = _hr6("2026-07-24")
    check("personal track: a file with bytes that are no UTF-8 is unusable like damaged JSON: no exception, the API series stays, one warning",
          _e24["series_source"] == "api" and len([c for c in _warn6c.call_args_list if "personal day 2026-07-24" in str(c)]) == 1)
check("personal track: an array without the GMT/Local pair is unusable: no fall back to UTC, no guessed offset",
      garmin_health_map._read_personal_series("heart_rate_series", "2026-07-19", "heart_rates", "heartRateValues",
                                              garmin_health_map._FIELD_MAP["heart_rate_series"]["intraday"][2]) is None)
_put_raw6("2026-07-23", {"heart_rates": _hrdoc6b([])})
_put_personal6b("2026-07-23", doc={"date": "2026-07-23", "schema_version": 1, "raw": {"date": "2026-07-23", "heart_rates": {"heartRateValues": _P3}}})
check("personal track: ... and with an empty API series the result is the API's [] with source None",
      _hr6("2026-07-23")["series"] == [] and _hr6("2026-07-23")["series_source"] is None)

# helper and pins
check("personal track: the heart rate has the tracks in the order API, Personal, bulk",
      garmin_health_map._SERIES_TRACKS["heart_rate_series"] == ("api", "personal", "bulk"))
check("personal track: the schema version the reader accepts is the one the writer writes (P2.5)",
      garmin_health_map._PERSONAL_MAX_SCHEMA == _pw6b.PERSONAL_SCHEMA_VERSION)
check("personal track: the density rule is the shared one (garmin_density.richer): tie False, more True",
      _dens6b.richer([{"ts": "a", "value": 1.0}], [{"ts": "a", "value": 1.0}]) is False
      and _dens6b.richer([{"ts": "a", "value": 1.0}], [{"ts": "a", "value": 1.0}, {"ts": "b", "value": 2.0}]) is True)
with _patch6.object(garmin_health_map.log, "warning") as _wb6b:
    garmin_health_map._bulk_unusable("2026-99-98", "x")
    garmin_health_map._bulk_unusable("2026-99-98", "x")
check("personal track: the shared warn-once helper keeps the bulk warning as it was (one per day, same wording)",
      _wb6b.call_count == 1 and "garmin_health_map: bulk day 2026-99-98 not used: x" in str(_wb6b.call_args))
garmin_health_map._warned_bulk_days.discard("2026-99-98")

# range and the other maps
_range6b = garmin_health_map.get("heart_rate_series", "2026-07-01", "2026-07-04", resolution="intraday")
check("personal track: a range gives every day in order with its own source",
      [(e["date"], e["series_source"]) for e in _range6b["values"]] == [("2026-07-01", "personal"), ("2026-07-02", "personal"), ("2026-07-03", "api"), ("2026-07-04", "api")])
check("personal track: through health_map and gateway_map the key arrives unchanged",
      health_map.get("heart_rate_series", "2026-07-01", "2026-07-01", resolution="intraday")["garmin"]["values"][0]["series_source"] == "personal"
      and gateway_map.get("heart_rate_series", "2026-07-01", "2026-07-01", resolution="intraday")["health"]["garmin"]["values"][0]["series_source"] == "personal")

shutil.rmtree(cfg.PERSONAL_RAW_DIR, ignore_errors=True)
check("personal track: without a Personal folder at all the read is as before (API, bulk, nothing)",
      _hr6("2026-07-02")["series_source"] == "api" and _hr6("2026-07-07")["series_source"] == "bulk" and _hr6("2026-07-01")["series"] is None)


# ══════════════════════════════════════════════════════════════════════════════
#  6c. Personal track for spo2_series; body_battery_series has none (v1.7.9.4, P3d-3)
# ══════════════════════════════════════════════════════════════════════════════

section("6c. garmin_health_map — Personal track for spo2_series (v1.7.9.4)")

_SP_KEYS6C = {"startTimestampGMT": "2026-08-31T22:00:00.0", "startTimestampLocal": "2026-09-01T00:00:00.0",
              "endTimestampGMT": "2026-09-01T22:00:00.0", "endTimestampLocal": "2026-09-02T00:00:00.0"}
_H6C = 3600000
_T6C = int(_dt6(2026, 8, 31, 22, 0, tzinfo=_tz6.utc).timestamp() * 1000)                  # 22:00Z = 00:00 local at +2 h
_PERS24 = [[_T6C + i * _H6C, 90 + (i % 8), 1.5 + i] for i in range(24)]                    # the real Personal form: [time, spo2Level, environment float]
_API24 = [[_T6C + i * _H6C, 80 + (i % 8)] for i in range(24)]                              # the API form: pairs
_API10 = _API24[:10]


def _sp6c(entries, keys=None, **more):
    return {**(_SP_KEYS6C if keys is None else keys), "averageSpO2": 94.0, "spO2HourlyAverages": entries, **more}


def _spday6c(day, entries, keys=None):
    return {"date": day, "spo2": _sp6c(entries, keys)}


def _sp(day, field="spo2_series"):
    return _hr6(day, field)


# 09-01 pure Personal day
_put_personal6b("2026-09-01", _spday6c("2026-09-01", _PERS24))
# 09-02 API 24 against Personal 24 (tie); 09-03 API 10 against 24; 09-04 API empty
_put_raw6("2026-09-02", {"spo2": _sp6c(_API24)}); _put_personal6b("2026-09-02", _spday6c("2026-09-02", _PERS24))
_put_raw6("2026-09-03", {"spo2": _sp6c(_API10)}); _put_personal6b("2026-09-03", _spday6c("2026-09-03", _PERS24))
_put_raw6("2026-09-04", {"spo2": _sp6c([])}); _put_personal6b("2026-09-04", _spday6c("2026-09-04", _PERS24))
# 09-05 API only
_put_raw6("2026-09-05", {"spo2": _sp6c(_API24)})
# 09-06 Personal day without a spo2 section; 09-07 array without a timestamp pair; 09-08 damaged file; 09-09 section without an array
_put_raw6("2026-09-06", {"spo2": _sp6c(_API10)}); _put_personal6b("2026-09-06", {"date": "2026-09-06", "stats": {"totalSteps": 1}})
_put_raw6("2026-09-07", {"spo2": _sp6c(_API10)}); _put_personal6b("2026-09-07", {"date": "2026-09-07", "spo2": {"spO2HourlyAverages": _PERS24}})
_put_raw6("2026-09-08", {"spo2": _sp6c(_API10)}); _put_personal6b("2026-09-08", raw_text="{ not json")
_put_personal6b("2026-09-09", {"date": "2026-09-09", "spo2": {**_SP_KEYS6C, "averageSpO2": 94.0}})
# 09-10 heart rate only in Personal; 09-11 spo2 only in Personal (the tracks are per field)
_put_personal6b("2026-09-10", {"date": "2026-09-10", "heart_rates": {**_SP_KEYS6C, "heartRateValues": [[_T6C, 60], [_T6C + 120000, 61]]}})
_put_personal6b("2026-09-11", _spday6c("2026-09-11", _PERS24))
# 09-12 a Personal day in the real form of the body battery (a list with one day block, six change points) and the scalar stress
_put_personal6b("2026-09-12", {"date": "2026-09-12", "stress": {"averageStressLevel": 20, "maxStressLevel": 80},
                               "body_battery": [{"date": "2026-09-12", "charged": 40, "drained": 35, **_SP_KEYS6C,
                                                 "bodyBatteryValuesArray": [[_T6C + k * 7000000, 40 + k] for k in range(6)]}]})
# 09-13 a time change inside the day (end offset one hour later)
_put_personal6b("2026-09-13", _spday6c("2026-09-13", _PERS24, keys={**_SP_KEYS6C, "endTimestampLocal": "2026-09-02T01:00:00.0"}))

_s1 = _sp("2026-09-01")
check("spo2 personal: a day only the Personal store has -> source 'personal', all 24 hourly points",
      _s1["series_source"] == "personal" and len(_s1["series"]) == 24)
check("spo2 personal: the value is the spo2Level (index 1), never the environment float of the third element",
      [p["value"] for p in _s1["series"]] == [float(90 + (i % 8)) for i in range(24)]
      and all(set(p) == {"ts", "value"} and isinstance(p["value"], float) for p in _s1["series"]))
check("spo2 personal: ... with the offset of the spo2 section's own pair (+2 h: 22:00Z = 00:00 local), hourly, no time change",
      _s1["series"][0]["ts"] == "2026-09-01T00:00:00" and _s1["series"][1]["ts"] == "2026-09-01T01:00:00" and _s1["dst_transition"] is False)
check("spo2 personal: the entry keeps its four keys", set(_s1) == {"date", "series", "dst_transition", "series_source"})
check("spo2 personal: the same number of points as the API (24 against 24) -> the API wins (tie)",
      _sp("2026-09-02")["series_source"] == "api" and _sp("2026-09-02")["series"][0]["value"] == 80.0)
check("spo2 personal: fewer API points (10 against 24) -> Personal wins, whole",
      _sp("2026-09-03")["series_source"] == "personal" and len(_sp("2026-09-03")["series"]) == 24)
check("spo2 personal: an API series that is empty ([]) and a Personal series -> Personal", _sp("2026-09-04")["series_source"] == "personal")
check("spo2 personal: no Personal file -> the API series as before", _sp("2026-09-05")["series_source"] == "api" and len(_sp("2026-09-05")["series"]) == 24)
check("spo2 personal: a time change in the section's own pair is reported, the start offset (+2 h) is used",
      _sp("2026-09-13")["dst_transition"] is True and _sp("2026-09-13")["series"][0]["ts"] == "2026-09-01T00:00:00")

with _patch6.object(garmin_health_map.log, "warning") as _warn6c:
    check("spo2 personal: a Personal day without a spo2 section, with an array but no timestamp pair, a damaged file -> the API series stays",
          all(_sp(d)["series_source"] == "api" and len(_sp(d)["series"]) == 10 for d in ("2026-09-06", "2026-09-07", "2026-09-08")))
    _pw6c = lambda: [c for c in _warn6c.call_args_list if "personal day" in str(c)]      # noqa: E731
    check("spo2 personal: ... a warning for the pair-less array and the damaged file (naming the day), none for the day without a section",
          len(_pw6c()) == 2 and any("2026-09-07" in str(c) for c in _pw6c()) and any("2026-09-08" in str(c) for c in _pw6c())
          and not any("2026-09-06" in str(c) for c in _pw6c()))
    _warn6c.reset_mock()
    _sp("2026-09-07"); _sp("2026-09-08"); _sp("2026-09-07", "heart_rate_series")
    check("spo2 personal: ... once per day and process, shared with the heart-rate series", len(_pw6c()) == 0)
_e9 = _sp("2026-09-09")
check("spo2 personal: a section without an array is not a series: None, source None", _e9["series"] is None and _e9["series_source"] is None)

check("spo2 personal: the tracks are per field: a Personal day with only a heart rate gives nothing for spo2_series",
      _sp("2026-09-10")["series"] is None and _hr6("2026-09-10")["series_source"] == "personal")
check("spo2 personal: ... and a Personal day with only spo2 gives nothing for heart_rate_series",
      _hr6("2026-09-11")["series"] is None and _hr6("2026-09-11")["series_source"] is None and _sp("2026-09-11")["series_source"] == "personal")
with _patch6.object(garmin_health_map, "_read_personal_series", wraps=garmin_health_map._read_personal_series) as _rp6c:
    _sp("2026-09-05", "stress_series"); _sp("2026-09-05", "respiration_series"); _sp("2026-09-05", "steps_series"); _sp("2026-09-05", "body_battery_series")
check("spo2 personal: stress, respiration, steps and body battery never ask for a Personal series", _rp6c.call_count == 0)

# body battery: the limit is pinned
_bb12 = _sp("2026-09-12", "body_battery_series")
check("body battery: a Personal day in the real form (a list with one day block, six change points) gives no series for body_battery_series",
      _bb12["series"] is None and _bb12["series_source"] is None)
check("body battery: ... because that field has no Personal track (the Personal day only holds the day report, another measure than the "
      "3-minute series); stress, respiration and steps have none either",
      all("personal" not in garmin_health_map._SERIES_TRACKS.get(f, ()) for f in ("body_battery_series", "stress_series", "respiration_series", "steps_series")))
check("spo2 personal: only heart_rate_series and spo2_series have tracks; spo2_series has no bulk track",
      garmin_health_map._SERIES_TRACKS == {"heart_rate_series": ("api", "personal", "bulk"), "spo2_series": ("api", "personal")}
      and "spo2_series" not in garmin_health_map._BULK_SERIES_KEY)

_rg6c = garmin_health_map.get("spo2_series", "2026-09-01", "2026-09-03", resolution="intraday")
check("spo2 personal: a range gives every day in order with its own source",
      [(e["date"], e["series_source"]) for e in _rg6c["values"]] == [("2026-09-01", "personal"), ("2026-09-02", "api"), ("2026-09-03", "personal")])
check("spo2 personal: through health_map and gateway_map the source arrives unchanged",
      health_map.get("spo2_series", "2026-09-01", "2026-09-01", resolution="intraday")["garmin"]["values"][0]["series_source"] == "personal"
      and gateway_map.get("spo2_series", "2026-09-01", "2026-09-01", resolution="intraday")["health"]["garmin"]["values"][0]["series_source"] == "personal")
check("spo2 personal: the daily read of spo2_avg is untouched (summary/, not the Personal day)",
      garmin_health_map.get("spo2_avg", "2026-09-01", "2026-09-01")["fallback"] is False)

shutil.rmtree(cfg.PERSONAL_RAW_DIR, ignore_errors=True)
check("spo2 personal: without a Personal folder at all the read is as before (API, nothing)",
      _sp("2026-09-02")["series_source"] == "api" and _sp("2026-09-01")["series"] is None)


# ══════════════════════════════════════════════════════════════════════════════
#  6d. Personal track: the log names no file content; a series without a measured value is none (v1.7.9.4, P3d-4)
# ══════════════════════════════════════════════════════════════════════════════

section("6d. garmin_health_map — Personal track: bounded log text, no series without a measured value (v1.7.9.4)")

_NAN6D, _INF6D = float("nan"), float("inf")
_SECRET6D = "SECRETVALUE"
_LONGINT6D = 10 ** 29 + 7                                                   # 30 digits


def _bad_schema6d(day, **kw):
    doc = {"date": day, "raw": _pers_raw6b(day, _P3), **kw}
    _put_personal6b(day, doc=doc)


# F1: what a damaged schema_version puts into the log
_bad_schema6d("2026-10-01", schema_version={"a": _SECRET6D})
_bad_schema6d("2026-10-02", schema_version=[_SECRET6D])
_bad_schema6d("2026-10-03", schema_version=_SECRET6D * 50)
_bad_schema6d("2026-10-04", schema_version=True)
_bad_schema6d("2026-10-05", schema_version="1")
_bad_schema6d("2026-10-06", schema_version=7)
_bad_schema6d("2026-10-07", schema_version=0)
_bad_schema6d("2026-10-08", schema_version=_LONGINT6D)
_bad_schema6d("2026-10-09")                                                 # no schema_version at all

with _patch6.object(garmin_health_map.log, "warning") as _warn6d:
    for _d6d in ("2026-10-01", "2026-10-02", "2026-10-03", "2026-10-04", "2026-10-05", "2026-10-06", "2026-10-07", "2026-10-08", "2026-10-09"):
        _hr6(_d6d)
    _txt6d = {d: [str(c.args[0]) for c in _warn6d.call_args_list if f"personal day {d}" in str(c)]
              for d in ("2026-10-01", "2026-10-02", "2026-10-03", "2026-10-04", "2026-10-05", "2026-10-06", "2026-10-07", "2026-10-08", "2026-10-09")}
check("personal log: a damaged schema_version is one warning per day, naming the day", all(len(v) == 1 for v in _txt6d.values()))
check("personal log: ... and the content of the field never reaches the log (an object, a list, a long text)",
      all(_SECRET6D not in v[0] for v in _txt6d.values()))
check("personal log: ... a field that is no whole number is named by its type (object, list, text, true, text '1', missing)",
      all(f"of type {t}" in _txt6d[d][0] for d, t in (("2026-10-01", "dict"), ("2026-10-02", "list"), ("2026-10-03", "str"),
                                                       ("2026-10-04", "bool"), ("2026-10-05", "str"), ("2026-10-09", "NoneType"))))
check("personal log: ... a whole number is shown as itself (7, 0), so the version is readable",
      "schema_version 7 is not" in _txt6d["2026-10-06"][0] and "schema_version 0 is not" in _txt6d["2026-10-07"][0])
check("personal log: ... a very long whole number is cut to 12 characters", str(_LONGINT6D)[:12] in _txt6d["2026-10-08"][0]
      and str(_LONGINT6D)[:13] not in _txt6d["2026-10-08"][0])
check("personal log: ... every such warning stays short (under 160 characters)", all(len(v[0]) < 160 for v in _txt6d.values()))
check("personal log: the label helper: a whole number as text (cut), everything else by its type, a bool is not a number",
      garmin_health_map._schema_label(5) == "5" and garmin_health_map._schema_label(True) == "of type bool"
      and garmin_health_map._schema_label("x" * 500) == "of type str" and garmin_health_map._schema_label(_LONGINT6D) == str(_LONGINT6D)[:12]
      and garmin_health_map._schema_label(None) == "of type NoneType")
check("personal log: the day with such a schema is not used: the series is None for each of them",
      all(_hr6(d)["series"] is None for d in _txt6d))

# F2: a Personal series without one measured value is no series
_put_raw6("2026-10-11", {"heart_rates": _hrdoc6b([])}); _put_personal6b("2026-10-11", _pers_raw6b("2026-10-11", [[_T6B, _NAN6D], [_T6B + 60000, _NAN6D]]))
_put_personal6b("2026-10-12", _pers_raw6b("2026-10-12", [[_T6B, _NAN6D], [_T6B + 60000, _NAN6D]])); _put_bulk6("2026-10-12")
_put_personal6b("2026-10-13", _pers_raw6b("2026-10-13", [[_T6B, _INF6D], [_T6B + 60000, -_INF6D]]))
_put_personal6b("2026-10-14", _pers_raw6b("2026-10-14", [[_T6B, _NAN6D], [_T6B + 60000, 70]]))
_put_raw6("2026-10-15", {"heart_rates": _hrdoc6b(_A3)}); _put_personal6b("2026-10-15", _pers_raw6b("2026-10-15", [[_T6B, _NAN6D], [_T6B + 60000, _NAN6D], [_T6B + 120000, _NAN6D]]))
_put_raw6("2026-10-16", {"spo2": _sp6c([])}); _put_personal6b("2026-10-16", _spday6c("2026-10-16", [[_T6C + i * _H6C, _NAN6D, 1.5] for i in range(24)]))
_put_personal6b("2026-10-17", _spday6c("2026-10-17", [[_T6C + i * _H6C, 90, 1.5] for i in range(3)]))
_e11 = _hr6("2026-10-11")
check("personal series: a Personal series of nothing but NaN does not replace an empty API series ([] stays, source None)",
      _e11["series"] == [] and _e11["series_source"] is None)
check("personal series: ... and does not hide a real bulk series (source bulk)",
      _hr6("2026-10-12")["series_source"] == "bulk" and len(_hr6("2026-10-12")["series"]) == 3)
check("personal series: ... nor does one of nothing but infinity: None, source None",
      _hr6("2026-10-13")["series"] is None and _hr6("2026-10-13")["series_source"] is None)
_e14 = _hr6("2026-10-14")
check("personal series: a series with one measured value among NaN is a series (it counts one value): source personal",
      _e14["series_source"] == "personal" and sum(1 for p in _e14["series"] if p["value"] == p["value"]) == 1)
check("personal series: against a real API series a NaN-only Personal series loses as before (source api)",
      _hr6("2026-10-15")["series_source"] == "api" and len(_hr6("2026-10-15")["series"]) == 3)
_e16 = _sp("2026-10-16")
check("personal series: the same for spo2_series: NaN-only Personal does not replace the empty API series",
      _e16["series"] == [] and _e16["series_source"] is None)
check("personal series: ... and a real spo2 series from the Personal store still wins where the API has none",
      _sp("2026-10-17")["series_source"] == "personal" and len(_sp("2026-10-17")["series"]) == 3)

# F3: the Personal and the bulk warnings have their own sets
_d20, _d21, _d22 = "2026-10-20", "2026-10-21", "2026-10-22"
_put_bulk6(_d20, raw_text="{ not json"); _put_personal6b(_d20, raw_text="{ not json")
_put_personal6b(_d21, raw_text="{ not json")
_put_bulk6(_d22, raw_text="{ not json")
with _patch6.object(garmin_health_map.log, "warning") as _warn6e:
    _hr6(_d20)
    _w20 = lambda: [str(c.args[0]) for c in _warn6e.call_args_list if _d20 in str(c)]      # noqa: E731
    check("shared day: a day whose bulk file and whose Personal file both cannot be used gives one warning each, with their own wording",
          len(_w20()) == 2 and sum("bulk day" in t for t in _w20()) == 1 and sum("personal day" in t for t in _w20()) == 1)
    _warn6e.reset_mock()
    _hr6(_d20); _hr6(_d20, "spo2_series")
    check("shared day: ... and none at the next reads (two sets, each once per day and process)", len(_w20()) == 0)
    _warn6e.reset_mock()
    _hr6(_d21); _hr6(_d22)
    check("shared day: only the Personal file unusable -> only the Personal warning; only the bulk file unusable -> only the bulk warning",
          [("personal day" in str(c.args[0]), "bulk day" in str(c.args[0])) for c in _warn6e.call_args_list if _d21 in str(c)] == [(True, False)]
          and [("personal day" in str(c.args[0]), "bulk day" in str(c.args[0])) for c in _warn6e.call_args_list if _d22 in str(c)] == [(False, True)])

shutil.rmtree(cfg.PERSONAL_RAW_DIR, ignore_errors=True)
shutil.rmtree(cfg.BULK_RAW_DIR, ignore_errors=True)


# ══════════════════════════════════════════════════════════════════════════════
#  7. Stress durations from bulk/aggregates (v1.7.6.1)
# ══════════════════════════════════════════════════════════════════════════════

section("7. garmin_health_map — stress durations from bulk/aggregates (v1.7.6.1)")

_DUR_FIELDS = {"stress_rest_duration": "restDuration", "stress_low_duration": "lowDuration",
               "stress_medium_duration": "mediumDuration", "stress_high_duration": "highDuration"}


def _put_agg7(day, aggregates=None, schema=1, raw_text=None, doc=None):
    cfg.BULK_AGG_DIR.mkdir(parents=True, exist_ok=True)
    body = doc if doc is not None else {"date": day, "schema_version": schema, "generated_by": "t", "origin": "garmin_export",
                                       "imported_at": "2026-10-18", "source_files": ["a" * 64], "aggregates": aggregates}
    (cfg.BULK_AGG_DIR / f"{cfg.BULK_AGG_FILE_PREFIX}{day}.json").write_text(raw_text if raw_text is not None else json.dumps(body), encoding="utf-8")


def _dur7(day, field="stress_rest_duration", resolution="daily"):
    return garmin_health_map.get(field, day, day, resolution=resolution)


_STRESS7 = {"averageStressLevel": 30, "maxStressLevel": 90, "stressDuration": 12000,
            "restDuration": 30000, "lowDuration": 7000, "mediumDuration": 4000, "highDuration": 1000}
_put_agg7("2026-06-01", {"date": "2026-06-01", "stress": _STRESS7})
_put_agg7("2026-06-02", {"stress": {"restDuration": 0, "lowDuration": 3600.5, "mediumDuration": None}})
_put_agg7("2026-06-03", {"user_summary": {"totalSteps": 5}})
_put_agg7("2026-06-04", {"stress": {"restDuration": "30000", "lowDuration": True, "mediumDuration": [1], "highDuration": {"a": 1}}})
_put_agg7("2026-06-05", raw_text="{ not json")
_put_agg7("2026-06-06", {"stress": _STRESS7}, schema=_bw6.AGG_SCHEMA_VERSION + 1)
_put_agg7("2026-06-07", raw_text=json.dumps([1, 2]))
_put_agg7("2026-06-08", {"stress": _STRESS7}, doc={"date": "2026-06-08", "schema_version": 1, "aggregates": "oops"})
_put_agg7("2026-06-09", {"stress": _STRESS7}, schema=0)
_put_agg7("2026-06-11", {"stress": _STRESS7}, schema=True)
_put_agg7("2026-06-12", {"stress": "oops"})
_put_agg7("2026-06-13", {"stress": {"restDuration": -5}})

check("stress durations: the four fields are registered, with no daily and no intraday form and a bulk_daily descriptor",
      all(f in garmin_health_map.list_fields() and garmin_health_map._FIELD_MAP[f]
          == {"intraday": None, "daily": None, "bulk_daily": ("stress", k)} for f, k in _DUR_FIELDS.items()))
check("stress durations: stressDuration (low + medium + high) is not a field of its own",
      not any(f for f in garmin_health_map.list_fields() if f in ("stress_duration", "stress_total_duration")))
_d1 = {f: _dur7("2026-06-01", f) for f in _DUR_FIELDS}
check("stress durations: a day with a stress object gives each field its number (seconds)",
      [_d1[f]["values"][0]["value"] for f in _DUR_FIELDS] == [30000, 7000, 4000, 1000])
check("stress durations: the answer has the form of a daily field: values [{date, value}], source_resolution daily, fallback False",
      all(set(r) == {"values", "source_resolution", "fallback"} and r["source_resolution"] == "daily" and r["fallback"] is False
          and set(r["values"][0]) == {"date", "value"} and r["values"][0]["date"] == "2026-06-01" for r in _d1.values()))
check("stress durations: 0 and a float are numbers and are returned as they are; null gives None",
      _dur7("2026-06-02", "stress_rest_duration")["values"][0]["value"] == 0
      and _dur7("2026-06-02", "stress_low_duration")["values"][0]["value"] == 3600.5
      and _dur7("2026-06-02", "stress_medium_duration")["values"][0]["value"] is None
      and _dur7("2026-06-02", "stress_high_duration")["values"][0]["value"] is None)
check("stress durations: a negative number is returned as it is (the broker does not judge values)",
      _dur7("2026-06-13")["values"][0]["value"] == -5)
check("stress durations: no file, no stress object (only other sections) and a stress object that is not an object give None",
      all(_dur7(d)["values"][0]["value"] is None for d in ("2026-06-10", "2026-06-03", "2026-06-12")))
check("stress durations: a text, a boolean, a list and an object are not numbers: None",
      all(_dur7("2026-06-04", f)["values"][0]["value"] is None for f in _DUR_FIELDS))

with _patch6.object(garmin_health_map.log, "warning") as _warn7:
    _unusable7 = ("2026-06-05", "2026-06-06", "2026-06-07", "2026-06-08", "2026-06-09", "2026-06-11")
    check("stress durations: a damaged file, a newer schema_version, a non-object, no aggregates object, schema_version 0 and true give None, no exception",
          all(_dur7(d)["values"][0]["value"] is None for d in _unusable7))
    _agg_warns7 = lambda: [c for c in _warn7.call_args_list if "daily values" in str(c)]      # noqa: E731
    check("stress durations: each day that cannot be used is one warning, naming the day", len(_agg_warns7()) == 6
          and all(any(d in str(c) for c in _agg_warns7()) for d in _unusable7))
    _warn7.reset_mock()
    for _d in _unusable7:
        _dur7(_d, "stress_high_duration")
    check("stress durations: ... once per day and process, not again at the next read (also not for another field)", len(_agg_warns7()) == 0)
    _warn7.reset_mock()
    for _d in ("2026-06-01", "2026-06-02", "2026-06-03", "2026-06-04", "2026-06-10", "2026-06-12", "2026-06-13"):
        _dur7(_d)
    check("stress durations: usable days, days without a value and a missing file give no warning", len(_warn7.call_args_list) == 0)
    _put_bulk6("2026-06-05", raw_text="{ not json")
    _warn7.reset_mock()
    _hr6("2026-06-05")
    check("stress durations: a day damaged in bulk/raw has its own warning, apart from the one of its daily values (own key)",
          len([c for c in _warn7.call_args_list if "bulk day 2026-06-05 not used" in str(c) and "daily values" not in str(c)]) == 1)

check("stress durations: the schema version the reader accepts is the one the writer writes",
      garmin_health_map._BULK_AGG_MAX_SCHEMA == _bw6.AGG_SCHEMA_VERSION)
_put_agg7("2026-06-14", {"stress": _STRESS7}, schema=2)
check("stress durations: since v1.7.6.5 the reader takes version 1 and 2 (2 = the readiness score is read), the next one is not understood",
      _bw6.AGG_SCHEMA_VERSION == 2 and _dur7("2026-06-01")["values"][0]["value"] == 30000
      and _dur7("2026-06-14")["values"][0]["value"] == 30000 and _dur7("2026-06-06")["values"][0]["value"] is None)
_r7 = garmin_health_map.get("stress_low_duration", "2026-06-01", "2026-06-04", resolution="daily")
check("stress durations: a range gives every day in order, with None where there is nothing",
      [(e["date"], e["value"]) for e in _r7["values"]] == [("2026-06-01", 7000), ("2026-06-02", 3600.5), ("2026-06-03", None), ("2026-06-04", None)])
_i7 = garmin_health_map.get("stress_low_duration", "2026-06-01", "2026-06-01", resolution="intraday")
check("stress durations: an intraday request gets the daily values with fallback True, as every daily field does",
      _i7["fallback"] is True and _i7["source_resolution"] == "daily" and _i7["values"][0]["value"] == 7000)
check("stress durations: a live request gives no values and fallback True, as every field without a live form does",
      garmin_health_map.get("stress_low_duration", "2026-06-01", "2026-06-01", resolution="live")
      == {"values": [], "fallback": True, "source_resolution": "live"})
check("stress durations: through health_map and gateway_map the values arrive unchanged",
      health_map.get("stress_medium_duration", "2026-06-01", "2026-06-01")["garmin"]["values"][0]["value"] == 4000
      and gateway_map.get("stress_high_duration", "2026-06-01", "2026-06-01")["health"]["garmin"]["values"][0]["value"] == 1000)
check("stress durations: the existing daily read of stress_avg is untouched (summary/, not the aggregates)",
      garmin_health_map.get("stress_avg", "2026-06-01", "2026-06-01")["values"][0]["value"] is None
      and garmin_health_map.get("stress_avg", "2026-06-01", "2026-06-01")["fallback"] is False)
try:
    garmin_health_map.get("stress_low_duration", "2026-06-01", "2026-06-01", resolution="weekly")
    check("stress durations: an unknown resolution still raises ValueError", False)
except ValueError:
    check("stress durations: an unknown resolution still raises ValueError", True)

shutil.rmtree(cfg.BULK_AGG_DIR, ignore_errors=True)
check("stress durations: without a bulk store at all the values are None, no exception",
      all(_dur7("2026-06-01", f)["values"][0]["value"] is None for f in _DUR_FIELDS))


# ══════════════════════════════════════════════════════════════════════════════
#  8. Sleep percentages: raw/ first, bulk/aggregates for a day without usable raw data (v1.7.6.1)
# ══════════════════════════════════════════════════════════════════════════════

section("8. garmin_health_map — sleep percentages with the export as second source (v1.7.6.1)")

_PCT_FIELDS = ("sleep_deep_pct", "sleep_light_pct", "sleep_rem_pct", "sleep_awake_pct")


def _dto8(total, deep=None, light=None, rem=None, awake=None):
    return {"sleepTimeSeconds": total, "deepSleepSeconds": deep, "lightSleepSeconds": light,
            "remSleepSeconds": rem, "awakeSleepSeconds": awake}


def _raw8(day, sleep="ABSENT", raw_text=None):
    cfg.RAW_DIR.mkdir(parents=True, exist_ok=True)
    doc = {"date": day, "stats": {"totalSteps": 1}}
    if sleep != "ABSENT":
        doc["sleep"] = sleep
    (cfg.RAW_DIR / f"{cfg.RAW_FILE_PREFIX}{day}.json").write_text(raw_text if raw_text is not None else json.dumps(doc), encoding="utf-8")


def _pct8(day, field="sleep_deep_pct"):
    return garmin_health_map.get(field, day, day, resolution="daily")["values"][0]["value"]


def _all8(day):
    return [_pct8(day, f) for f in _PCT_FIELDS]


_USABLE8 = _dto8(27000, 5400, 13500, 6750, 1350)                 # 20.0 / 50.0 / 25.0 / 5.0 %
_EXPORT8 = _dto8(3000, 1000, 1200, 500, 300)                      # 33.3 / 40.0 / 16.7 / 10.0 %
_EX_PCT8 = [33.3, 40.0, 16.7, 10.0]

_raw8("2026-07-01", {"dailySleepDTO": _USABLE8}); _put_agg7("2026-07-01", {"sleep": {"dailySleepDTO": _dto8(18000, 9000, 4500, 3600, 900)}})
_put_agg7("2026-07-02", {"sleep": {"dailySleepDTO": _EXPORT8}})
_raw8("2026-07-03");                                      _put_agg7("2026-07-03", {"sleep": {"dailySleepDTO": _EXPORT8}})
_raw8("2026-07-04", {"dailySleepDTO": _dto8(None)});      _put_agg7("2026-07-04", {"sleep": {"dailySleepDTO": _EXPORT8}})
_raw8("2026-07-05", {"dailySleepDTO": _dto8(0, 0, 0, 0, 0)}); _put_agg7("2026-07-05", {"sleep": {"dailySleepDTO": _EXPORT8}})
_raw8("2026-07-06", {"dailySleepDTO": _dto8(27000, 5400, 13500, None, 1350)}); _put_agg7("2026-07-06", {"sleep": {"dailySleepDTO": _EXPORT8}})
_raw8("2026-07-07", raw_text="{ not json");                _put_agg7("2026-07-07", {"sleep": {"dailySleepDTO": _EXPORT8}})
_put_agg7("2026-07-08", raw_text="{ not json")
_put_agg7("2026-07-09", {"sleep": {"dailySleepDTO": _EXPORT8}}, schema=_bw6.AGG_SCHEMA_VERSION + 1)
_put_agg7("2026-07-10", {"user_summary": {"totalSteps": 5}})
_put_agg7("2026-07-11", {"sleep": {"dailySleepDTO": _dto8(None, 1000, 1200, 500, 300)}})
_put_agg7("2026-07-12", {"sleep": {"dailySleepDTO": _dto8(0, 1000, 1200, 500, 300)}})
_put_agg7("2026-07-13", {"sleep": {"dailySleepDTO": _dto8(True, 1000, 1200, 500, 300)}})
_put_agg7("2026-07-14", {"sleep": {"dailySleepDTO": _dto8("3000", 1000, 1200, 500, 300)}})
_put_agg7("2026-07-15", {"sleep": {"dailySleepDTO": _dto8(3000, "x", 1200, True, None)}})
_raw8("2026-07-16", None);                                _put_agg7("2026-07-16", {"sleep": {"dailySleepDTO": _EXPORT8}})
_raw8("2026-07-17", {"dailySleepDTO": "oops"});           _put_agg7("2026-07-17", {"sleep": {"dailySleepDTO": _EXPORT8}})
_raw8("2026-07-18", {"dailySleepDTO": _dto8(-5, 1, 1, 1, 1)}); _put_agg7("2026-07-18", {"sleep": {"dailySleepDTO": _EXPORT8}})
_raw8("2026-07-19", {"dailySleepDTO": _dto8(4000, 1000, 1000, 1000, 1000)}); _put_agg7("2026-07-19", {"sleep": {"dailySleepDTO": _dto8(None)}})
_put_agg7("2026-07-20", {"stress": {"restDuration": 7}})

check("sleep pct: a raw/ day with a usable total wins over the export, all four fields (20.0 / 50.0 / 25.0 / 5.0)",
      _all8("2026-07-01") == [20.0, 50.0, 25.0, 5.0])
check("sleep pct: a day without a raw file takes the export's object, rounded to one decimal",
      _all8("2026-07-02") == _EX_PCT8)
check("sleep pct: a raw file without a sleep section, with a total of null, with a total of 0 takes the export's object",
      _all8("2026-07-03") == _EX_PCT8 and _all8("2026-07-04") == _EX_PCT8 and _all8("2026-07-05") == _EX_PCT8)
check("sleep pct: a raw file whose sleep is null, or whose object is not an object, takes the export's object (no exception)",
      _all8("2026-07-16") == _EX_PCT8 and _all8("2026-07-17") == _EX_PCT8)
check("sleep pct: a negative total in raw/ is not usable: the export's object",
      _all8("2026-07-18") == _EX_PCT8)
check("sleep pct: one source per day — raw/ has a total but no REM seconds: REM stays None, the export's REM is not mixed in",
      _all8("2026-07-06") == [20.0, 50.0, None, 5.0])
check("sleep pct: raw/ usable and an export object without a total: raw/ stays",
      _all8("2026-07-19") == [25.0, 25.0, 25.0, 25.0])

with _patch6.object(garmin_health_map.log, "warning") as _warn8:
    _e7 = _all8("2026-07-07")
    check("sleep pct: a raw file that cannot be read is a warning (as before), the export's object is used",
          _e7 == _EX_PCT8 and any("could not read" in str(c) and "2026-07-07" in str(c) for c in _warn8.call_args_list))
    _warn8.reset_mock()
    _unusable8 = ("2026-07-08", "2026-07-09", "2026-07-10", "2026-07-11", "2026-07-12", "2026-07-13", "2026-07-14")
    check("sleep pct: no raw file and an export day that cannot be used (damaged, newer schema, no sleep section) or has no usable total "
          "(null, 0, true, text) -> None for all four fields, no exception",
          all(_all8(d) == [None] * 4 for d in _unusable8))
    _agg_warn8 = [c for c in _warn8.call_args_list if "daily values" in str(c)]
    check("sleep pct: the two export days that cannot be used (damaged, newer schema) give one warning each, naming the day",
          len(_agg_warn8) == 2 and any("2026-07-08" in str(c) for c in _agg_warn8) and any("2026-07-09" in str(c) for c in _agg_warn8))
    _warn8.reset_mock()
    _all8("2026-07-08"); _all8("2026-07-09")
    check("sleep pct: ... once per day and process", len([c for c in _warn8.call_args_list if "daily values" in str(c)]) == 0)

check("sleep pct: seconds that are not numbers (text, true) give None for that field, the others are calculated",
      _all8("2026-07-15") == [None, 40.0, None, None])
check("sleep pct: neither a raw file nor an export day -> None", _all8("2026-07-31") == [None] * 4)
check("sleep pct: the answer has the form it had: values [{date, value}], source_resolution daily, fallback False",
      all(set(garmin_health_map.get(f, "2026-07-02", "2026-07-02", resolution="daily")) == {"values", "source_resolution", "fallback"}
          and garmin_health_map.get(f, "2026-07-02", "2026-07-02")["fallback"] is False
          and set(garmin_health_map.get(f, "2026-07-02", "2026-07-02")["values"][0]) == {"date", "value"} for f in _PCT_FIELDS))
_r8 = garmin_health_map.get("sleep_light_pct", "2026-07-01", "2026-07-03", resolution="daily")
check("sleep pct: a range gives every day in order, each from its own source (raw/, export, export)",
      [(e["date"], e["value"]) for e in _r8["values"]] == [("2026-07-01", 50.0), ("2026-07-02", 40.0), ("2026-07-03", 40.0)])
check("sleep pct: through health_map and gateway_map the value arrives unchanged",
      health_map.get("sleep_deep_pct", "2026-07-02", "2026-07-02")["garmin"]["values"][0]["value"] == 33.3
      and gateway_map.get("sleep_deep_pct", "2026-07-02", "2026-07-02")["health"]["garmin"]["values"][0]["value"] == 33.3)
check("sleep pct: the live request does not read the archive (unchanged)",
      garmin_health_map.get("sleep_deep_pct", "2026-07-02", "2026-07-02", resolution="live")["source_resolution"] == "live")
check("sleep pct: the stress durations still read bulk/aggregates after the loader was split out",
      _dur7("2026-07-02", "stress_rest_duration")["values"][0]["value"] is None
      and _dur7("2026-07-20", "stress_rest_duration")["values"][0]["value"] == 7)

shutil.rmtree(cfg.BULK_AGG_DIR, ignore_errors=True)


# ══════════════════════════════════════════════════════════════════════════════
#  8b. Sleep percentages with the Personal store between raw/ and the export; get_raw stays raw/ only (v1.7.9.4, P3d-2)
# ══════════════════════════════════════════════════════════════════════════════

section("8b. garmin_health_map — sleep percentages: raw/, Personal store, export; get_raw (v1.7.9.4)")

import garmin_personal_adapter as _ad8b
import garmin_personal_api as _pa8b

_PERS8B = _dto8(20000, 4000, 10000, 4000, 2000)                   # 20.0 / 50.0 / 20.0 / 10.0 %
_PERS_PCT8B = [20.0, 50.0, 20.0, 10.0]


def _pers8b(day, sleep="ABSENT", **kw):
    raw = {"date": day, "stats": {"totalSteps": 1}}
    if sleep != "ABSENT":
        raw["sleep"] = sleep
    _put_personal6b(day, raw, **kw)


def _sl8b(dto):
    return {"dailySleepDTO": dto}


_exp8b = {"sleep": {"dailySleepDTO": _EXPORT8}}
# raw/ usable: it wins, the Personal store is not even read
_raw8("2026-08-01", _sl8b(_USABLE8)); _pers8b("2026-08-01", _sl8b(_PERS8B)); _put_agg7("2026-08-01", _exp8b)
# no raw/ day: the Personal store wins before the export, the export is not read
_pers8b("2026-08-02", _sl8b(_PERS8B)); _put_agg7("2026-08-02", _exp8b)
# raw/ without a usable object: no sleep section, total null, 0, negative, a file that cannot be read
_raw8("2026-08-03"); _pers8b("2026-08-03", _sl8b(_PERS8B)); _put_agg7("2026-08-03", _exp8b)
_raw8("2026-08-04", _sl8b(_dto8(None))); _pers8b("2026-08-04", _sl8b(_PERS8B)); _put_agg7("2026-08-04", _exp8b)
_raw8("2026-08-05", _sl8b(_dto8(0, 0, 0, 0, 0))); _pers8b("2026-08-05", _sl8b(_PERS8B)); _put_agg7("2026-08-05", _exp8b)
_raw8("2026-08-06", _sl8b(_dto8(-5, 1, 1, 1, 1))); _pers8b("2026-08-06", _sl8b(_PERS8B)); _put_agg7("2026-08-06", _exp8b)
_raw8("2026-08-07", raw_text="{ not json"); _pers8b("2026-08-07", _sl8b(_PERS8B)); _put_agg7("2026-08-07", _exp8b)
# a Personal day without a usable object: the export is used (08-10 .. 08-16 usable file, unusable object; 08-17 .. 08-19 unusable file)
_pers8b("2026-08-10", _sl8b(_dto8(None, 4000, 10000, 4000, 2000)))
_pers8b("2026-08-11", _sl8b(_dto8(0, 4000, 10000, 4000, 2000)))
_pers8b("2026-08-12", _sl8b(_dto8(-5, 4000, 10000, 4000, 2000)))
_pers8b("2026-08-13", _sl8b(_dto8(True, 4000, 10000, 4000, 2000)))
_pers8b("2026-08-14", _sl8b(_dto8("20000", 4000, 10000, 4000, 2000)))
_pers8b("2026-08-15", _sl8b("oops"))
_pers8b("2026-08-16")                                              # no sleep section
_put_personal6b("2026-08-17", raw_text="{ not json")
_pers8b("2026-08-18", _sl8b(_PERS8B), schema=2)
_put_personal6b("2026-08-19", doc={"date": "2026-08-19", "schema_version": 1, "raw": {"date": "2026-08-20", "sleep": _sl8b(_PERS8B)}})
for _d8b in ("2026-08-10", "2026-08-11", "2026-08-12", "2026-08-13", "2026-08-14", "2026-08-15", "2026-08-16", "2026-08-17", "2026-08-18", "2026-08-19"):
    _put_agg7(_d8b, _exp8b)
_pers8b("2026-08-21", _sl8b(_dto8(None)))                          # unusable and no export day at all
# one source per day: the Personal object has a total but no REM seconds, the export has REM
_pers8b("2026-08-22", _sl8b(_dto8(20000, 4000, 10000, None, 2000))); _put_agg7("2026-08-22", _exp8b)

with _patch6.object(garmin_health_map, "_load_personal_raw", wraps=garmin_health_map._load_personal_raw) as _lp8b:
    check("sleep pct Personal: a raw/ day with a usable total wins over the Personal store (20.0 / 50.0 / 25.0 / 5.0)",
          _all8("2026-08-01") == [20.0, 50.0, 25.0, 5.0])
    check("sleep pct Personal: ... and the Personal day is not even read", _lp8b.call_count == 0)
with _patch6.object(garmin_health_map, "_load_bulk_aggregates", wraps=garmin_health_map._load_bulk_aggregates) as _lb8b:
    _e2 = _all8("2026-08-02")
    check("sleep pct Personal: no raw/ day, a Personal day -> the four values from the Personal object, rounded to one decimal",
          _e2 == _PERS_PCT8B)
    check("sleep pct Personal: ... the export is not read when the Personal store delivered", _lb8b.call_count == 0)
check("sleep pct Personal: a raw file without a sleep section, with a total of null, 0 or negative takes the Personal object, before the export",
      all(_all8(d) == _PERS_PCT8B for d in ("2026-08-03", "2026-08-04", "2026-08-05", "2026-08-06")))

with _patch6.object(garmin_health_map.log, "warning") as _warn8b:
    check("sleep pct Personal: a raw file that cannot be read is a warning (as before), the Personal object is used",
          _all8("2026-08-07") == _PERS_PCT8B
          and any("could not read" in str(c) and "2026-08-07" in str(c) for c in _warn8b.call_args_list))
    _warn8b.reset_mock()
    _un8b = ("2026-08-10", "2026-08-11", "2026-08-12", "2026-08-13", "2026-08-14", "2026-08-15", "2026-08-16",
             "2026-08-17", "2026-08-18", "2026-08-19")
    check("sleep pct Personal: a Personal object without a usable total (null, 0, negative, true, text), not an object, no sleep section, "
          "a damaged file, a newer schema and a raw day of another date -> as if there were no Personal day: the export's object, no exception",
          all(_all8(d) == _EX_PCT8 for d in _un8b))
    _pw8b = [c for c in _warn8b.call_args_list if "personal day" in str(c)]
    check("sleep pct Personal: ... a Personal file that cannot be used (damaged, newer schema, other date) is one warning each, naming the day; "
          "a usable file with an unusable object is none",
          len(_pw8b) == 3 and all(any(d in str(c) for c in _pw8b) for d in ("2026-08-17", "2026-08-18", "2026-08-19")))
    _warn8b.reset_mock()
    for _d8b in _un8b:
        _all8(_d8b)
    check("sleep pct Personal: ... once per day and process", len([c for c in _warn8b.call_args_list if "personal day" in str(c)]) == 0)
check("sleep pct Personal: an unusable Personal object and no export day -> None for all four", _all8("2026-08-21") == [None] * 4)
check("sleep pct Personal: one source per day — a Personal object with a total but no REM seconds: REM stays None, the export's REM is not mixed in",
      _all8("2026-08-22") == [20.0, 50.0, None, 10.0])
check("sleep pct Personal: the daily answer keeps its form (values [{date, value}], source_resolution daily, fallback False, no series_source)",
      all(set(garmin_health_map.get(f, "2026-08-02", "2026-08-02", resolution="daily")) == {"values", "source_resolution", "fallback"}
          and set(garmin_health_map.get(f, "2026-08-02", "2026-08-02")["values"][0]) == {"date", "value"} for f in _PCT_FIELDS))
_r8b = garmin_health_map.get("sleep_light_pct", "2026-08-01", "2026-08-03", resolution="daily")
check("sleep pct Personal: a range gives every day in order, each from its own source (raw/, Personal, Personal)",
      [(e["date"], e["value"]) for e in _r8b["values"]] == [("2026-08-01", 50.0), ("2026-08-02", 50.0), ("2026-08-03", 50.0)])
check("sleep pct Personal: through health_map and gateway_map the value arrives unchanged",
      health_map.get("sleep_deep_pct", "2026-08-02", "2026-08-02")["garmin"]["values"][0]["value"] == 20.0
      and gateway_map.get("sleep_deep_pct", "2026-08-02", "2026-08-02")["health"]["garmin"]["values"][0]["value"] == 20.0)
check("sleep pct Personal: the shared loader gives the raw day of a usable file and None for none, a damaged one and another date",
      garmin_health_map._load_personal_raw("2026-08-02")["sleep"] == _sl8b(_PERS8B)
      and garmin_health_map._load_personal_raw("2026-08-30") is None
      and garmin_health_map._load_personal_raw("2026-08-17") is None and garmin_health_map._load_personal_raw("2026-08-19") is None)
shutil.rmtree(cfg.PERSONAL_RAW_DIR, ignore_errors=True)
check("sleep pct Personal: without a Personal folder at all the export is used as before",
      _all8("2026-08-02") == _EX_PCT8 and _all8("2026-08-01") == [20.0, 50.0, 25.0, 5.0])

# get_raw stays raw/ only: the Personal day carries none of the twelve endpoints
_ENDPOINTS8B = garmin_health_map._RAW_PASSTHROUGH_FIELDS
_put_raw6("2026-08-31", {ep: {"x": 1} for ep in _ENDPOINTS8B.values()})                                         # positive control: raw/ answers
_put_personal6b("2026-08-30", {"date": "2026-08-30", **{ep: {"x": 2} for ep in _ENDPOINTS8B.values()}})          # a Personal day that names every endpoint
_orig_exists8b = Path.exists
with _patch6.object(Path, "exists", autospec=True, side_effect=_orig_exists8b) as _ex8b:
    _g8b = {f: garmin_health_map.get_raw(f, "2026-08-30", "2026-08-30")["values"][0]["raw"] for f in _ENDPOINTS8B}
    _asked8b = [c.args[0] for c in _ex8b.call_args_list if Path(c.args[0]).parent == cfg.PERSONAL_RAW_DIR]
check("get_raw: a day that only the Personal store holds gives None for each of the twelve endpoints, even if its file names them",
      len(_g8b) == 12 and all(v is None for v in _g8b.values()))
check("get_raw: ... and the Personal folder is not looked at", _asked8b == [])
check("get_raw: (control) the same payload in raw/ is returned",
      all(garmin_health_map.get_raw(f, "2026-08-31", "2026-08-31")["values"][0]["raw"] == {"x": 1} for f in _ENDPOINTS8B))
_keys8b = set()
for _make8b in (lambda: {"x": 1, "y": [1, 2]}, lambda: [1, 2, {"x": 1}]):
    _keys8b |= set(_ad8b.build_raw("2026-08-30", {**{ep: _make8b() for ep in _pa8b.ENDPOINTS},
                                                  "dailysummaries_v2": {"data": [{"calendarDate": "2026-08-30",
                                                                                  "movement": {"steps": {"value": 1, "goal": 2}},
                                                                                  "calories": {"burnedTotal": 3, "burnedActive": 4},
                                                                                  "intensityMinutes": {"moderate": 5, "vigorous": 6},
                                                                                  "heartRate": {"restingValue": 7},
                                                                                  "stress": {"avgLevel": 8, "maxLevel": 9}}]}}))
check("get_raw: the keys the Personal adapter can set (all endpoints answered, once as objects, once as lists) share none with the twelve "
      "passthrough fields or their endpoint names — a new endpoint in the adapter turns this red and forces the decision",
      "sleep" in _keys8b and "user_summary" in _keys8b and not (_keys8b & (set(_ENDPOINTS8B) | set(_ENDPOINTS8B.values()))))
shutil.rmtree(cfg.PERSONAL_RAW_DIR, ignore_errors=True)
shutil.rmtree(cfg.BULK_AGG_DIR, ignore_errors=True)


# ══════════════════════════════════════════════════════════════════════════════
#  9. The fields of the "alerts" section of summary/ (v1.7.6.6, P1.5)
# ══════════════════════════════════════════════════════════════════════════════

section("9. garmin_health_map — fields of the 'alerts' section (v1.7.6.6)")
import garmin_normalizer as _norm9

_D9 = "2026-08-01"
_ALERTS9 = {"hr_alert_count": 1, "breathing_disruption": "LOW", "acwr_status": "OPTIMAL",
            "body_battery_level": "HIGH", "body_battery_level_end_of_day": "LOW", "stress_qualifier": "BALANCED"}
_RAW9 = {"date": _D9,
         "stats": {"abnormalHeartRateAlertsCount": 1, "stressQualifier": "BALANCED",
                   "bodyBatteryDynamicFeedbackEvent": {"bodyBatteryLevel": "HIGH"},
                   "endOfDayBodyBatteryDynamicFeedbackEvent": {"bodyBatteryLevel": "LOW"}},
         "sleep": {"dailySleepDTO": {"sleepTimeSeconds": 25000, "breathingDisruptionSeverity": "LOW"}},
         "training_status": {"mostRecentTrainingStatus": {"latestTrainingStatusData": {
             "1111111111": {"trainingStatus": 4, "timestamp": 1000, "acuteTrainingLoadDTO": {"acwrStatus": "OPTIMAL"}}}}}}


def _put_sum9(day, doc):
    cfg.SUMMARY_DIR.mkdir(parents=True, exist_ok=True)
    (cfg.SUMMARY_DIR / f"{cfg.SUMMARY_FILE_PREFIX}{day}.json").write_text(
        doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8")


def _val9(field, day=_D9):
    return garmin_health_map.get(field, day, day, resolution="daily")["values"][0]["value"]


_SUM9 = _norm9.summarize(_RAW9)
check("alerts fields: the summary the tests read really carries the six values (the fixture is not hiding a change in summarize())",
      _SUM9["alerts"] == _ALERTS9)
check("alerts fields: all six are registered, as plain daily fields of the 'alerts' section (no intraday track)",
      all(garmin_health_map._FIELD_MAP.get(f) == {"intraday": None, "daily": ("alerts", f)} for f in _ALERTS9))
check("alerts fields: every registered key exists in the section summarize() writes (no typo, no drift)",
      all(f in _norm9.summarize({"date": _D9})["alerts"] for f in _ALERTS9))
check("alerts fields: training_status_code is deliberately not a broker field",
      "training_status_code" not in garmin_health_map.list_fields())
check("alerts fields: no capability gate — they are listed by list_fields() and by list_fields(active_only=True) alike",
      all(f in garmin_health_map.list_fields() and f in garmin_health_map.list_fields(active_only=True) for f in _ALERTS9)
      and not any(f in garmin_health_map._CAPABILITY_FIELDS for f in _ALERTS9))

_put_sum9(_D9, _SUM9)
check("alerts fields: a summary of schema 5 is read through the broker, value for value",
      {f: _val9(f) for f in _ALERTS9} == _ALERTS9)
check("alerts fields: the answer has the form of every daily field: values [{date, value}], source_resolution daily, fallback False",
      all(set(garmin_health_map.get(f, _D9, _D9)) == {"values", "source_resolution", "fallback"}
          and garmin_health_map.get(f, _D9, _D9)["fallback"] is False
          and garmin_health_map.get(f, _D9, _D9)["source_resolution"] == "daily"
          and set(garmin_health_map.get(f, _D9, _D9)["values"][0]) == {"date", "value"} for f in _ALERTS9))
check("alerts fields: through health_map and gateway_map the value arrives unchanged",
      health_map.get("stress_qualifier", _D9, _D9)["garmin"]["values"][0]["value"] == "BALANCED"
      and gateway_map.get("acwr_status", _D9, _D9)["health"]["garmin"]["values"][0]["value"] == "OPTIMAL")

_put_sum9("2026-08-02", {"date": "2026-08-02", "schema_version": 4, "day": {"steps": 1}})
_put_sum9("2026-08-03", {"date": "2026-08-03", "schema_version": 5, "alerts": "oops"})
_put_sum9("2026-08-04", {"date": "2026-08-04", "schema_version": 5,
                         "alerts": {f: None for f in _ALERTS9}})
_put_sum9("2026-08-05", "{ not json")
check("alerts fields: a summary of the previous schema (no 'alerts' section) gives None for all six, no exception",
      all(_val9(f, "2026-08-02") is None for f in _ALERTS9))
check("alerts fields: an 'alerts' section that is no object gives None for all six",
      all(_val9(f, "2026-08-03") is None for f in _ALERTS9))
check("alerts fields: an 'alerts' section with null values gives None for all six",
      all(_val9(f, "2026-08-04") is None for f in _ALERTS9))
check("alerts fields: a summary that cannot be read gives None for all six, no exception",
      all(_val9(f, "2026-08-05") is None for f in _ALERTS9))
check("alerts fields: a day without a summary file gives None", all(_val9(f, "2026-08-31") is None for f in _ALERTS9))
_r9 = garmin_health_map.get("body_battery_level", _D9, "2026-08-03", resolution="daily")
check("alerts fields: a range gives every day in order, each from its own file",
      [(e["date"], e["value"]) for e in _r9["values"]] == [(_D9, "HIGH"), ("2026-08-02", None), ("2026-08-03", None)])


# ══════════════════════════════════════════════════════════════════════════════
#  One damaged day file costs its own day, not the whole period (v1.7.9.11)
# ══════════════════════════════════════════════════════════════════════════════
section("Damaged day files: only the day itself is lost")

from maps import _context_io as _cio10                             # noqa: E402

_DAYS10 = ["2025-03-01", "2025-03-02", "2025-03-03"]
_BAD10  = {"not JSON": b"{ not json", "not UTF-8": b'{"x": "\xff\xfe"}', "a list": b"[1, 2]", "null": b"null", "a number": b"7"}


def _put10(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content if isinstance(content, bytes) else json.dumps(content).encode("utf-8"))


def _vals10(field):
    r = health_map.get(field, _DAYS10[0], _DAYS10[-1])["garmin"]
    return [e["value"] for e in r["values"]], r.get("error")


for _name10, _bytes10 in _BAD10.items():
    for _d10 in _DAYS10:
        _put10(cfg.SUMMARY_DIR / f"{cfg.SUMMARY_FILE_PREFIX}{_d10}.json", {"heartrate": {"resting_bpm": 51}})
        _put10(cfg.RAW_DIR / f"{cfg.RAW_FILE_PREFIX}{_d10}.json",
               {"sleep": {"dailySleepDTO": {"sleepTimeSeconds": 1000, "deepSleepSeconds": 250}}, "get_x": 1,
                "heart_rates": {"heartRateValues": [[1740787200000, 60]]}})
        _put10(cfg.BASE_DIR / "ctx10" / f"c_{_d10}.json", {"fields": {"t": 5, "s": [1]}})
    for _p10 in (cfg.SUMMARY_DIR / f"{cfg.SUMMARY_FILE_PREFIX}{_DAYS10[1]}.json", cfg.RAW_DIR / f"{cfg.RAW_FILE_PREFIX}{_DAYS10[1]}.json",
                 cfg.BASE_DIR / "ctx10" / f"c_{_DAYS10[1]}.json"):
        _p10.write_bytes(_bytes10)
    with _patch6.object(garmin_health_map.log, "warning") as _w10:
        _rhr10 = _vals10("resting_heart_rate")
        check(f"damaged day, {_name10}: a summary field loses that day only, no error for the field", _rhr10 == ([51, None, 51], None))
        check(f"damaged day, {_name10}: ... with one warning that names the file",
              _w10.call_count == 1 and _DAYS10[1] in str(_w10.call_args) and "could not read" in str(_w10.call_args))
        check(f"damaged day, {_name10}: a sleep percentage from raw/ loses that day only", _vals10("sleep_deep_pct") == ([25.0, None, 25.0], None))
        _ser10 = health_map.get("heart_rate_series", _DAYS10[0], _DAYS10[-1], resolution="intraday")["garmin"]
        check(f"damaged day, {_name10}: an intraday series loses that day only",
              "error" not in _ser10 and [e["series"] is not None for e in _ser10["values"]] == [True, False, True])
        _rf10 = garmin_health_map.list_raw_fields()[0]
        check(f"damaged day, {_name10}: the raw passthrough does not raise",
              len(garmin_health_map.get_raw(_rf10, _DAYS10[0], _DAYS10[-1])["values"]) == 3)
    with _patch6.object(_cio10.log, "warning") as _wc10:
        check(f"damaged day, {_name10}: a context daily field and a context series lose that day only",
              [e["value"] for e in _cio10.read_summary_field(cfg.BASE_DIR / "ctx10", "c_", "t", _DAYS10[0], _DAYS10[-1])["values"]] == [5, None, 5]
              and [e["series"] for e in _cio10.read_raw_field(cfg.BASE_DIR / "ctx10", "c_", "s", _DAYS10[0], _DAYS10[-1])["values"]] == [[1], [], [1]]
              and _wc10.call_count == 2)

(cfg.BASE_DIR / "ctx10" / f"c_{_DAYS10[1]}.json").write_text('{"fields": null}', encoding="utf-8")
check("damaged day: a context file whose fields are null loses that day only",
      [e["value"] for e in _cio10.read_summary_field(cfg.BASE_DIR / "ctx10", "c_", "t", _DAYS10[0], _DAYS10[-1])["values"]] == [5, None, 5])

for _dir10, _pre10, _load10 in ((cfg.BULK_RAW_DIR, cfg.BULK_FILE_PREFIX, lambda d: garmin_health_map._read_bulk_series("heart_rate_series", d, {})),
                                (cfg.BULK_AGG_DIR, cfg.BULK_AGG_FILE_PREFIX, garmin_health_map._load_bulk_aggregates)):
    _put10(_dir10 / f"{_pre10}2025-03-09.json", b'{"x": "\xff\xfe"}')
    check(f"damaged day: a file in {_dir10.name}/ that is not UTF-8 is no day, no exception", _load10("2025-03-09") is None)


# ══════════════════════════════════════════════════════════════════════════════
#  Cleanup + summary
# ══════════════════════════════════════════════════════════════════════════════

shutil.rmtree(_TMPDIR, ignore_errors=True)

summary()
