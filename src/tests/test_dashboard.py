#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_dashboard.py — Garmin Local Archive — Dashboard Pipeline Test

Run from the project folder:
    python tests/test_dashboard.py

No network, no GUI, no Garmin API calls.
Uses synthetic raw JSON files — no real data required.
Cleans up after itself — leaves no files behind.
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
sys.path.insert(0, str(_ROOT / "layouts"))
sys.path.insert(0, str(_ROOT / "dashboards"))
# app/ needed since theme.py (imported transitively via dash_layout.py and
# other layouts/ modules) reads active_theme via
# `import garmin_app_settings as _settings` — added when the theme-GUI
# switcher feature wired theme.py to the settings layer (previously a
# fixed ACTIVE_THEME constant with no cross-package import). Without this
# path entry, dash_layout's own import crashes the whole test file with
# ModuleNotFoundError, aborting mid-Section-3 and leaving every later
# section silently unexecuted.
sys.path.insert(0, str(_ROOT / "app"))
logging.disable(logging.CRITICAL)

# ── Test runner ────────────────────────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).parent))
from support import check, section, summary

# ── Temp directory as BASE_DIR ─────────────────────────────────────────────────
_TMPDIR = Path(tempfile.mkdtemp(prefix="garmin_dash_test_"))
os.environ["GARMIN_OUTPUT_DIR"] = str(_TMPDIR)

import importlib
import garmin_config as cfg
importlib.reload(cfg)

# ── Synthetic raw data ─────────────────────────────────────────────────────────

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

_NULL_DATE = "2026-03-02"

_NULL_RAW = {
    "date": _NULL_DATE,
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
        "heartRateValues": None,
    },
    "stress": {
        "stressValuesArray": None,
        "stressChartValueOffset": 0,
        "bodyBatteryValuesArray": None,
    },
    "spo2":        {},
    "respiration": {},
}

def _write_null_raw(base_dir: Path):
    raw_dir = base_dir / "garmin_data" / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    f = raw_dir / f"garmin_raw_{_NULL_DATE}.json"
    f.write_text(json.dumps(_NULL_RAW), encoding="utf-8")


# ── v1.6.5.6 — device offset shift ──────────────────────────────────────────────
# GMT/Local metadata pair present, constant +1h offset, no DST transition.

_OFFSET_DATE = "2026-03-15"

_OFFSET_RAW = {
    "date": _OFFSET_DATE,
    "heart_rates": {
        "startTimestampGMT":   "2026-03-14T23:00:00.0",
        "startTimestampLocal": "2026-03-15T00:00:00.0",
        "endTimestampGMT":     "2026-03-15T23:00:00.0",
        "endTimestampLocal":   "2026-03-16T00:00:00.0",
        "heartRateValues": [
            [1773529200000, 58],
            [1773529500000, 60],
        ],
    },
    "steps": [
        {"startGMT": "2026-03-14T23:15:00", "steps": 77, "pushes": 0,
         "primaryActivityLevel": "sedentary", "activityLevelConstant": True},
    ],
}

def _write_offset_raw(base_dir: Path):
    raw_dir = base_dir / "garmin_data" / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    f = raw_dir / f"garmin_raw_{_OFFSET_DATE}.json"
    f.write_text(json.dumps(_OFFSET_RAW), encoding="utf-8")


# ── v1.6.5.6 — DST transition detection ─────────────────────────────────────────
# 2026-03-29 is the real EU spring-forward Sunday. Start-of-day offset +1h,
# end-of-day offset +2h — dst_transition must fire, series must still use
# the start-of-day offset (A6 — Garmin itself does not correct mid-day).

_DST_DATE = "2026-03-29"

_DST_RAW = {
    "date": _DST_DATE,
    "heart_rates": {
        "startTimestampGMT":   "2026-03-28T23:00:00.0",
        "startTimestampLocal": "2026-03-29T00:00:00.0",
        "endTimestampGMT":     "2026-03-29T22:00:00.0",
        "endTimestampLocal":   "2026-03-30T00:00:00.0",
        "heartRateValues": [
            [1774738800000, 55],
        ],
    },
}

def _write_dst_raw(base_dir: Path):
    raw_dir = base_dir / "garmin_data" / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    f = raw_dir / f"garmin_raw_{_DST_DATE}.json"
    f.write_text(json.dumps(_DST_RAW), encoding="utf-8")


# ══════════════════════════════════════════════════════════════════════════════
#  1. garmin_health_map — intraday normalization
# ══════════════════════════════════════════════════════════════════════════════

section("1. garmin_health_map — intraday normalization")

_write_raw(_TMPDIR)
importlib.reload(cfg)

from maps import garmin_health_map

result_hr = garmin_health_map.get("heart_rate_series", _TEST_DATE, _TEST_DATE, resolution="intraday")
hr_series = result_hr["values"][0]["series"]

check("heart_rate: result has values",          isinstance(result_hr["values"], list))
check("heart_rate: series is list",             isinstance(hr_series, list))
check("heart_rate: series not empty",           len(hr_series) > 0)
check("heart_rate: entry has ts key",           "ts" in hr_series[0])
check("heart_rate: entry has value key",        "value" in hr_series[0])
check("heart_rate: ts is ISO string",           isinstance(hr_series[0]["ts"], str) and "T" in hr_series[0]["ts"])
check("heart_rate: value is float",             isinstance(hr_series[0]["value"], float))
check("heart_rate: value correct",              hr_series[0]["value"] == 58.0)

result_stress = garmin_health_map.get("stress_series", _TEST_DATE, _TEST_DATE, resolution="intraday")
stress_series = result_stress["values"][0]["series"]
check("stress: series not empty",               len(stress_series) > 0)
check("stress: value is float",                 isinstance(stress_series[0]["value"], float))

result_bb = garmin_health_map.get("body_battery_series", _TEST_DATE, _TEST_DATE, resolution="intraday")
bb_series = result_bb["values"][0]["series"]
check("body_battery: series not empty",         len(bb_series) > 0)
check("body_battery: val_index=2 correct",      bb_series[0]["value"] == 85.0)

result_spo2 = garmin_health_map.get("spo2_series", _TEST_DATE, _TEST_DATE, resolution="intraday")
spo2_series = result_spo2["values"][0]["series"]
check("spo2: series not empty",                 len(spo2_series) > 0)
check("spo2: list-pair extraction works",       spo2_series[0]["value"] == 97.0)

result_resp = garmin_health_map.get("respiration_series", _TEST_DATE, _TEST_DATE, resolution="intraday")
resp_series = result_resp["values"][0]["series"]
check("respiration: series not empty",          len(resp_series) > 0)
check("respiration: value correct",             resp_series[0]["value"] == 14.5)

result_steps = garmin_health_map.get("steps_series", _TEST_DATE, _TEST_DATE, resolution="intraday")
steps_series = result_steps["values"][0]["series"]
check("steps: series not empty",                len(steps_series) > 0)
check("steps: value correct",                   steps_series[0]["value"] == 120.0)
check("steps: entry has ts key",                "ts" in steps_series[0])

result_missing = garmin_health_map.get("heart_rate_series", "2000-01-01", "2000-01-01", resolution="intraday")
check("missing date: series is None",           result_missing["values"][0]["series"] is None)

# null-Wert-Robustheit (F + K) — separates raw-File
_write_null_raw(_TMPDIR)

result_hr_null = garmin_health_map.get("heart_rate_series", _NULL_DATE, _NULL_DATE, resolution="intraday")
check("null heart_rate: series is None",        result_hr_null["values"][0]["series"] is None)

result_stress_null = garmin_health_map.get("stress_series", _NULL_DATE, _NULL_DATE, resolution="intraday")
check("null stress: series is None",            result_stress_null["values"][0]["series"] is None)

result_bb_null = garmin_health_map.get("body_battery_series", _NULL_DATE, _NULL_DATE, resolution="intraday")
check("null body_battery: series is None",      result_bb_null["values"][0]["series"] is None)

result_spo2_null = garmin_health_map.get("spo2_series", _NULL_DATE, _NULL_DATE, resolution="intraday")
check("null spo2: series is None",              result_spo2_null["values"][0]["series"] is None)

result_resp_null = garmin_health_map.get("respiration_series", _NULL_DATE, _NULL_DATE, resolution="intraday")
check("null respiration: series is None",       result_resp_null["values"][0]["series"] is None)

# _NULL_RAW has no "steps" key at all — matches the "field never fetched" case,
# not "fetched but empty". data.get("steps") → None → neither dict nor list →
# series stays None, same code path as a day predating this feature.
result_steps_null = garmin_health_map.get("steps_series", _NULL_DATE, _NULL_DATE, resolution="intraday")
check("null steps: series is None",             result_steps_null["values"][0]["series"] is None)

# ── v1.6.5.6 — offset shift (E1/E2/E7) ───────────────────────────────────────
_write_offset_raw(_TMPDIR)
importlib.reload(cfg)

result_offset_hr = garmin_health_map.get("heart_rate_series", _OFFSET_DATE, _OFFSET_DATE, resolution="intraday")
offset_hr_series = result_offset_hr["values"][0]["series"]
check("offset: heart_rate ts shifted +1h",       offset_hr_series[0]["ts"] == "2026-03-15T00:00:00")
check("offset: heart_rate dst_transition=False", result_offset_hr["values"][0]["dst_transition"] is False)

result_offset_steps = garmin_health_map.get("steps_series", _OFFSET_DATE, _OFFSET_DATE, resolution="intraday")
offset_steps_series = result_offset_steps["values"][0]["series"]
check("offset: steps ts shifted +1h",            offset_steps_series[0]["ts"] == "2026-03-15T00:15:00")

# ── v1.6.5.6 — DST transition detection (E3/A5) ──────────────────────────────
_write_dst_raw(_TMPDIR)
importlib.reload(cfg)

result_dst = garmin_health_map.get("heart_rate_series", _DST_DATE, _DST_DATE, resolution="intraday")
check("dst: dst_transition=True on transition day", result_dst["values"][0]["dst_transition"] is True)
check("dst: series still uses start-of-day offset", result_dst["values"][0]["series"][0]["ts"] == "2026-03-29T00:00:00")

# ── v1.6.5.6 — no GMT/Local metadata at all → safe UTC fallback (E7) ────────
# _RAW (section 1's original fixture) carries no timestamp metadata in any
# section — exercises the _device_offset() fallback-with-warning path.
result_no_meta = garmin_health_map.get("heart_rate_series", _TEST_DATE, _TEST_DATE, resolution="intraday")
check("no metadata: dst_transition=False",       result_no_meta["values"][0]["dst_transition"] is False)


# ══════════════════════════════════════════════════════════════════════════════
#  3. dash_layout — tokens and text
# ══════════════════════════════════════════════════════════════════════════════

section("3. dash_layout — design tokens")

sys.path.insert(0, str(_ROOT / "layouts"))
import dash_layout as layout

check("metric_meta heart_rate_series",          layout.get_metric_meta("heart_rate_series") != {})
check("metric_meta has label",                  "label" in layout.get_metric_meta("heart_rate_series"))
check("metric_meta has color",                  "color" in layout.get_metric_meta("heart_rate_series"))
check("metric_meta unknown returns {}",         layout.get_metric_meta("nonexistent") == {})
_dur_meta = [layout.get_metric_meta(f) for f in ("stress_rest_duration", "stress_low_duration", "stress_medium_duration", "stress_high_duration")]
check("metric_meta: the four stress durations (v1.7.6.1) have a label, the unit s and a hex color, each a different color",
      all(m.get("label") and m.get("unit") == "s" and str(m.get("color", "")).startswith("#") and len(m["color"]) == 7 for m in _dur_meta)
      and len({m["color"] for m in _dur_meta}) == 4)
check("excel row color heart_rate",             layout.get_excel_row_color("heart_rate_series") != "")
check("excel row color unknown = white",        layout.get_excel_row_color("nonexistent") == "FFFFFF")
check("disclaimer is string",                   isinstance(layout.get_disclaimer(), str))
check("footer html contains anchor",            "<a " in layout.get_footer(html=True))
check("footer plain no anchor",                 "<a " not in layout.get_footer(html=False))


# ══════════════════════════════════════════════════════════════════════════════
#  4. dash_layout_html — CSS and builders
# ══════════════════════════════════════════════════════════════════════════════

section("4. dash_layout_html — HTML assets")

import dash_layout_html as layout_html

# A fresh checkout (CI) has no layouts/plotly.min.js — it is not in the repo,
# build_all.py fetches it, and get_plotly_script() raises instead of falling
# back to the CDN. Substitute a stub only when the real bundle is absent, so
# local runs still render with the real file.
if not (Path(layout_html.__file__).parent / layout_html.get_plotly_local_filename()).exists():
    def _plotly_stub(layouts_dir):
        return "<script>/* plotly stub (tests, no bundle in this checkout) */</script>"
    layout_html.get_plotly_script = _plotly_stub
    print("  (plotly.min.js not present — dashboards render with a test stub)")

check("CSS is string",                         isinstance(layout_html.get_css(), str))
check("CSS contains body",                      "body" in layout_html.get_css())
check("plotly CDN is URL",                      layout_html.get_plotly_cdn().startswith("https://"))
header = layout_html.build_header("Test Title", "Test Subtitle")
check("header contains title",                  "Test Title" in header)
check("header contains subtitle",               "Test Subtitle" in header)
disclaimer = layout_html.build_disclaimer("Test disclaimer")
check("disclaimer contains text",               "Test disclaimer" in disclaimer)


# ══════════════════════════════════════════════════════════════════════════════
#  5. specialist — build()
# ══════════════════════════════════════════════════════════════════════════════

section("5. timeseries_garmin specialist — build()")

import importlib.util
_spec = importlib.util.spec_from_file_location(
    "timeseries_dash",
    _ROOT / "dashboards" / "timeseries_garmin_html-xls_dash.py"
)
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)

check("META present",                           hasattr(_mod, "META"))
check("META has name",                          "name" in _mod.META)
check("META has formats",                       "formats" in _mod.META)
check("META formats has html",                  "html" in _mod.META["formats"])
check("META formats has excel",                 "excel" in _mod.META["formats"])

data = _mod.build(_TEST_DATE, _TEST_DATE, {})
check("build returns dict",                     isinstance(data, dict))
check("build has title",                        "title" in data)
check("build has fields",                       "fields" in data)
check("build fields is list",                   isinstance(data["fields"], list))
check("build fields not empty",                 len(data["fields"]) > 0)

hr_field = next((f for f in data["fields"] if f["field"] == "heart_rate_series"), None)
check("heart_rate_series in fields",            hr_field is not None)
check("heart_rate series is list",              isinstance(hr_field["series"], list))
check("heart_rate series has entries",          len(hr_field["series"]) > 0)
check("heart_rate entry has ts",                "ts" in hr_field["series"][0])
check("heart_rate entry has value",             "value" in hr_field["series"][0])


# ══════════════════════════════════════════════════════════════════════════════
#  6. dash_plotter_html — render()
# ══════════════════════════════════════════════════════════════════════════════

section("6. dash_plotter_html — render()")

import dash_plotter_html as plotter_html

_out = _TMPDIR / "test_output.html"
plotter_html.render(data, _out, {})

check("output file written",                    _out.exists())
check("output file not empty",                  _out.stat().st_size > 0)

_html = _out.read_text(encoding="utf-8")
check("html contains DOCTYPE",                  "<!DOCTYPE html>" in _html)
check("html contains plotly script",            "plotly" in _html.lower())
check("html contains tab button",               "tab-btn" in _html)
check("html contains heart_rate chart",         "heart_rate_series" in _html)
check("html contains disclaimer",               "medical advice" in _html)
check("html contains footer",                   "github.com" in _html.lower())
check("html contains title",                    data["title"] in _html)

# render with empty fields raises ValueError
try:
    plotter_html.render({"title": "x", "subtitle": "", "fields": []}, _TMPDIR / "empty.html", {})
    check("render empty fields raises ValueError", False)
except ValueError:
    check("render empty fields raises ValueError", True)


# ══════════════════════════════════════════════════════════════════════════════
#  7. dash_runner — scan() and build()
# ══════════════════════════════════════════════════════════════════════════════

section("7. dash_runner — scan() and build()")

sys.path.insert(0, str(_ROOT / "dashboards"))
import dash_runner

specialists = dash_runner.scan()
check("scan finds at least one specialist",     len(specialists) > 0)

ts_spec = next((s for s in specialists if "Timeseries" in s["name"]), None)
check("timeseries specialist found",            ts_spec is not None)
check("timeseries has html format",             "html" in ts_spec["formats"])
check("timeseries has description",             ts_spec["description"] != "")

# ── A6: sichtbarer Skip statt stillem Verschwinden ─────────────────────────────
# Drei Skip-Pfade einzeln getestet — Dummy-Dateien werden direkt in den echten
# dashboards_dir geschrieben (scan() hat keinen Pfad-Parameter) und sofort
# wieder entfernt. Vorher/Nachher-Check stellt sicher, dass kein Dummy-File
# eine bestehende Specialist-Datei überschreibt.
_dash_dir = _ROOT / "dashboards"

def _scan_with_log():
    _msgs = []
    _specs = dash_runner.scan(log=lambda m: _msgs.append(m))
    return _specs, _msgs

# 1. Ladefehler — Syntaxfehler im Dummy-Specialist
_bad_load_file = _dash_dir / "zzz_test_bad_load_dash.py"
_bad_load_file.write_text("def build(:\n    pass\n", encoding="utf-8")
try:
    _specs1, _msgs1 = _scan_with_log()
    check("skip load-error: not in specialists list",
          not any(_bad_load_file.stem in str(s.get("module")) for s in _specs1))
    check("skip load-error: logged",
          any(_bad_load_file.name in m for m in _msgs1))
finally:
    _bad_load_file.unlink(missing_ok=True)

# 2. Fehlendes/ungültiges META
_bad_meta_file = _dash_dir / "zzz_test_bad_meta_dash.py"
_bad_meta_file.write_text("META = 'not_a_dict'\n\ndef build(a, b, c):\n    return {}\n",
                          encoding="utf-8")
try:
    _specs2, _msgs2 = _scan_with_log()
    check("skip bad-meta: not in specialists list",
          not any(s.get("name") == _bad_meta_file.stem for s in _specs2))
    check("skip bad-meta: logged",
          any(_bad_meta_file.name in m for m in _msgs2))
finally:
    _bad_meta_file.unlink(missing_ok=True)

# 3. Keine passenden Formate — META vorhanden, aber Format-Key nicht registriert
_bad_fmt_file = _dash_dir / "zzz_test_bad_fmt_dash.py"
_bad_fmt_file.write_text(
    "META = {'name': 'zzz_test_bad_fmt', 'description': '', 'source': '',"
    " 'formats': {'nonexistent_fmt': 'x.foo'}}\n\n"
    "def build(a, b, c):\n    return {}\n",
    encoding="utf-8",
)
try:
    _specs3, _msgs3 = _scan_with_log()
    check("skip no-formats: not in specialists list",
          not any(s.get("name") == "zzz_test_bad_fmt" for s in _specs3))
    check("skip no-formats: logged",
          any(_bad_fmt_file.name in m for m in _msgs3))
finally:
    _bad_fmt_file.unlink(missing_ok=True)

# Bestätigung: nach Cleanup wieder im Normalzustand
check("post-cleanup: timeseries specialist still found",
      any("Timeseries" in s["name"] for s in dash_runner.scan()))

_out_dir = _TMPDIR / "dashboards_out"
_out_dir.mkdir()

selections = [(ts_spec["module"], "html")]
results = dash_runner.build(
    selections=selections,
    date_from=_TEST_DATE,
    date_to=_TEST_DATE,
    settings={},
    output_dir=_out_dir,
)
check("build returns results list",             isinstance(results, list))
check("build result count matches selections",  len(results) == 1)
check("build result success",                   results[0]["success"] is True)
check("build result file exists",               results[0]["file"].exists())

# Fehlerfall: ungültiges Format → success=False, kein Absturz
results_err = dash_runner.build(
    selections=[(ts_spec["module"], "nonexistent_format")],
    date_from=_TEST_DATE,
    date_to=_TEST_DATE,
    settings={},
    output_dir=_out_dir,
)
check("build invalid format: returns list",     isinstance(results_err, list))
check("build invalid format: success=False",    results_err[0]["success"] is False)
check("build invalid format: error key present", "error" in results_err[0])


# ══════════════════════════════════════════════════════════════════════════════
#  8. dash_plotter_excel — render()
# ══════════════════════════════════════════════════════════════════════════════

section("8. dash_plotter_excel — render()")

import dash_plotter_excel as plotter_excel
from openpyxl import load_workbook

_out_xlsx = _TMPDIR / "test_output.xlsx"
plotter_excel.render(data, _out_xlsx, {})

check("xlsx output file written",               _out_xlsx.exists())
check("xlsx output file not empty",             _out_xlsx.stat().st_size > 0)

_wb = load_workbook(_out_xlsx)
_sheet_names = _wb.sheetnames
check("xlsx has data sheet heart_rate",         "Heart Rate - Data"  in _sheet_names)
check("xlsx has chart sheet heart_rate",        "Heart Rate - Chart" in _sheet_names)
check("xlsx has data sheet stress",             "Stress - Data"      in _sheet_names)
check("xlsx has data sheet body_battery",       "Body Battery - Data" in _sheet_names)

_ws_hr = _wb["Heart Rate - Data"]
check("xlsx header row exists",                 _ws_hr.cell(1, 1).value == "Date")
check("xlsx data row has date",                 _ws_hr.cell(2, 1).value is not None)
check("xlsx data row has time",                 _ws_hr.cell(2, 2).value is not None)
check("xlsx data row has value",                _ws_hr.cell(2, 3).value == 58.0)

# render with empty fields raises ValueError
try:
    plotter_excel.render({"title": "x", "subtitle": "", "fields": []}, _TMPDIR / "empty.xlsx", {})
    check("xlsx render empty fields raises ValueError", False)
except ValueError:
    check("xlsx render empty fields raises ValueError", True)


# ── v1.7.9.12: a tab or sheet only for a field with at least one value ───────
import dash_plotter_html_mobile as _nv_mobile
import dash_plotter_excel as _nv_excel
from openpyxl import load_workbook as _nv_load

_nv_day = lambda *vals: [{"date": f"2026-07-0{i + 1}", "value": v} for i, v in enumerate(vals)]
_nv_empty = {"field": "vo2max", "label": "Empty <one>", "unit": "x", "days": _nv_day(None, None)}
_nv_zero  = {"field": "stress_avg", "label": "Zero Field", "unit": "x", "days": _nv_day(0, None)}
_nv_none  = {"field": "spo2_series", "series": None}
_nv_data  = {"title": "t", "subtitle": "", "fields": [_nv_empty, _nv_zero, _nv_none]}
_nv_allempty = {"title": "t", "subtitle": "", "fields": [_nv_empty]}

check("has_value: 0 is a value, None, an empty list and a missing key are none",
      [plotter_html.layout.has_value(e) for e in (_nv_zero, _nv_empty, _nv_none, {"days": []}, {})]
      == [True, False, False, False, False])

for _nv_name, _nv_mod in (("html", plotter_html), ("mobile", _nv_mobile)):
    _nv_out = _TMPDIR / f"nv_{_nv_name}.html"
    _nv_mod.render(_nv_data, _nv_out, {})
    _nv_text = _nv_out.read_text(encoding="utf-8")
    check(f"{_nv_name}: only the field with a value gets a chart, the zero stays",
          "plot-stress_avg" in _nv_text and "plot-vo2max" not in _nv_text and "plot-spo2_series" not in _nv_text)
    check(f"{_nv_name}: the left-out fields are named, escaped",
          "No data in this period: Empty &lt;one&gt;, " in _nv_text)
    _nv_mod.render(_nv_allempty, _nv_out, {})
    _nv_text = _nv_out.read_text(encoding="utf-8")
    check(f"{_nv_name}: no field with a value -> a page with the note, no error",
          "No data in this period: Empty &lt;one&gt;" in _nv_text and "plot-vo2max" not in _nv_text)
    _nv_mod.render({"title": "t", "subtitle": "", "fields": [_nv_zero]}, _nv_out, {})
    check(f"{_nv_name}: nothing left out -> no note",
          "No data in this period" not in _nv_out.read_text(encoding="utf-8"))

_nv_xlsx = _TMPDIR / "nv.xlsx"
_nv_excel.render(_nv_data, _nv_xlsx, {})
_nv_wb = _nv_load(_nv_xlsx)
check("excel: sheets for the field with a value only, then the note sheet",
      len(_nv_wb.sheetnames) == 3 and _nv_wb.sheetnames[-1] == "No data"
      and _nv_wb["No data"].cell(1, 1).value.startswith("No data in this period: Empty <one>, "))
_nv_excel.render(_nv_allempty, _nv_xlsx, {})
check("excel: no field with a value -> the note sheet alone",
      _nv_load(_nv_xlsx).sheetnames == ["No data"])

_nv_series = {"field": "heart_rate_series", "series": [{"ts": "2026-07-01T00:00:00", "value": 60}]}
for _nv_name, _nv_fields in (("no field at all", []), ("a timeseries with values beside an empty daily field",
                                                       [_nv_series, _nv_empty])):
    try:
        _nv_mobile.render({"title": "t", "subtitle": "", "fields": _nv_fields}, _TMPDIR / "nv_none.html", {})
        check(f"mobile: {_nv_name} raises ValueError", False)
    except ValueError:
        check(f"mobile: {_nv_name} raises ValueError", True)

# ── v1.7.9.12: the fixed pages leave out what has no value ───────────────────
import sys as _fx_sys
_fx_sys.path.insert(0, str(_ROOT / "layouts"))
from render import heatmap as _fx_heat, sleep as _fx_sleep, explorer as _fx_expl, recovery_context as _fx_rec

_fx_out = _TMPDIR / "fx.html"
_fx_hm = {"title": "t", "metrics": {
    "steps":  {"dates": ["2026-07-01"], "hours": list(range(24)), "matrix": [[0] + [None] * 23]},
    "stress": {"dates": ["2026-07-01"], "hours": list(range(24)), "matrix": [[None] * 24]}}}
_fx_heat.render(_fx_hm, _fx_out)
_fx_t = _fx_out.read_text(encoding="utf-8")
check("heatmap: a tab only for the metric with a value (a zero is one), shown first, the others named",
      'id="chart-steps" style="display:block;"' in _fx_t and 'id="chart-stress"' not in _fx_t
      and 'id="chart-heart_rate"' not in _fx_t
      and "No data in this period: Heart Rate, Stress, Body Battery, SpO2, Respiration" in _fx_t)
_fx_heat.render({"title": "t", "metrics": {}}, _fx_out)
check("heatmap: nothing at all -> a page with the note", "No data in this period: Heart Rate, Steps" in
      _fx_out.read_text(encoding="utf-8"))

_fx_row = {"date": "2026-07-01", "duration_h": 7.0, "score": 0, "qualifier": None, "feedback": "", "hrv": None,
           "body_battery": 50, "hrv_7d_avg": None, "deep": None, "light": None, "rem": None, "awake": None}
_fx_sleep.render({"title": "t", "rows": [_fx_row], "refs": {}}, _fx_out)
_fx_t = _fx_out.read_text(encoding="utf-8")
_fx_head = _fx_t[_fx_t.index("<thead>"):_fx_t.index("</thead>")]
_fx_body = _fx_t[_fx_t.index("<tbody>"):_fx_t.index("</tbody>")]
check("sleep table: only the columns with a value, head and cells alike",
      [w for w in ("Sleep Phases", "Duration", "Score", "Quality", "Feedback", "HRV", "Body Battery")
       if w in _fx_head] == ["Duration", "Score", "Body Battery"] and _fx_body.count("<td") == 4)
check("sleep table: the left-out columns are named",
      "No data in this period: Sleep Phases, Quality, Feedback, HRV, HRV 7d" in _fx_t)

_fx_xlsx = _TMPDIR / "fx.xlsx"
_nv_excel.render({"layout": "sleep", "title": "Sleep", "rows": [_fx_row], "refs": {}}, _fx_xlsx, {})
_fx_wb = _nv_load(_fx_xlsx)
_fx_ws = _fx_wb["Sleep"]
check("sleep excel: the same columns, values under their heads, widths moved along",
      [c.value for c in _fx_ws[1]] == ["Date", "Duration", "Score", "Body Battery"]
      and [c.value for c in _fx_ws[2]] == ["2026-07-01", 7, 0, 50]
      and _fx_ws.column_dimensions["B"].width == 9 and not _fx_ws.merged_cells.ranges
      and _fx_wb.sheetnames == ["Sleep", "No data"])
_fx_full = dict(_fx_row, qualifier="GOOD", feedback="POSITIVE_DEEP", hrv=40, hrv_7d_avg=41.0,
                deep=20, light=50, rem=25, awake=5)
_nv_excel.render({"layout": "sleep", "title": "Sleep", "rows": [_fx_full], "refs": {}}, _fx_xlsx, {})
_fx_wb = _nv_load(_fx_xlsx)
_fx_ws = _fx_wb["Sleep"]
check("sleep excel: with every value all columns stay, the phase head is merged, no note sheet",
      _fx_ws.max_column == 28 and [str(r) for r in _fx_ws.merged_cells.ranges] == ["B1:U1"]
      and _fx_wb.sheetnames == ["Sleep"])

_fx_hrv7 = dict(_fx_row, hrv_7d_avg=41.0)          # the last column stays while others in front of it leave
_nv_excel.render({"layout": "sleep", "title": "Sleep", "rows": [_fx_full], "refs": {}}, _fx_xlsx, {})
_fx_ws = _nv_load(_fx_xlsx)["Sleep"]
_fx_widths = {c.value: _fx_ws.column_dimensions[c.column_letter].width for c in _fx_ws[1] if c.value}
_nv_excel.render({"layout": "sleep", "title": "Sleep", "rows": [_fx_hrv7], "refs": {}}, _fx_xlsx, {})
_fx_wb = _nv_load(_fx_xlsx)
_fx_ws = _fx_wb["Sleep"]
check("sleep excel: every column that stays keeps its width, the last one too",
      [c.value for c in _fx_ws[1]] == ["Date", "Duration", "Score", "Body Battery", "HRV 7d Ø"]
      and [_fx_ws.column_dimensions[c.column_letter].width for c in _fx_ws[1]]
      == [_fx_widths[c.value] for c in _fx_ws[1]])
check("excel note sheet: one wide wrapped cell",
      _fx_wb["No data"].column_dimensions["A"].width == 100 and _fx_wb["No data"]["A1"].alignment.wrap_text is True)

_nv_excel.render({"title": "Ov", "columns": [{"field": "a", "label": "A"}, {"field": "b", "label": "B"}],
                  "rows": [{"date": "2026-07-01", "values": {"a": 0, "b": None}}]}, _fx_xlsx, {})
_fx_wb = _nv_load(_fx_xlsx)
check("overview excel: a column without a value is gone and named",
      [c.value for c in _fx_wb["Ov"][1]] == ["Date", "A"]
      and _fx_wb["No data"].cell(1, 1).value == "No data in this period: B")

_fx_daily = {"dates": ["2026-07-01"],
             "field_options": [{"field": "hrv_last_night", "label": "HRV", "unit": "ms"},
                               {"field": "sleep_score", "label": "Score field", "unit": ""}],
             "series": {"hrv_last_night": [50], "sleep_score": [None]},
             "sleep_phases": [{"date": "2026-07-01", "deep": None, "light": None, "rem": None, "awake": None}],
             "sleep_scores": []}
_fx_expl.render({"title": "t", "daily": _fx_daily}, _fx_out)
_fx_t = _fx_out.read_text(encoding="utf-8")
check("explorer: the lists offer only the field with a value, the other is named, empty phase bars are filtered",
      'value="hrv_last_night"' in _fx_t and 'value="sleep_score"' not in _fx_t
      and "No data in this period: Score field" in _fx_t and "t.type !== 'bar'" in _fx_t
      and _fx_t.count('value="hrv_last_night" selected') == 1)

_fx_rd = {"title": "t", "daily": {"dates": ["2026-07-01"], "hrv": [50], "body_battery": [None], "sleep_h": [None],
                                  "temperature": [None], "pollen": [None], "sleep_phases": [{}]},
          "intraday": {"2026-07-01": {"heart_rate": None, "stress": [{"ts": "x", "value": None}]}}}
_fx_rec.render(_fx_rd, _fx_out)
_fx_t = _fx_out.read_text(encoding="utf-8")
check("recovery: the left axis is kept for the others when it has no curve of its own",
      "!used.y && (used.y2 || used.y3 || used.y4)" in _fx_t and "layout.yaxis.showticklabels = false;" in _fx_t)
check("recovery: no day detail tab without a value, the empty curves are named",
      "btn-chart-tab2" not in _fx_t and "updateIntradayChart" not in _fx_t and "btn-chart-tab1" in _fx_t
      and "No data in this period: Body Battery, " in _fx_t and ", Pollen, " in _fx_t and "Day Detail" in _fx_t)
_fx_days = {"2026-07-01": {"heart_rate": [{"ts": "x", "value": 0}], "stress": [{"ts": "x", "value": None}]},
            "2026-07-02": {"respiration": [{"ts": "x", "value": 12}]}}
check("day view: a curve without a value on any day is named, a curve of one day is not (0 is a value)",
      _fx_sleep.layout.empty_day_curves(_fx_days) == ["Stress", "Body Battery"]
      and _fx_sleep.layout.empty_day_curves({}) == ["Heart Rate", "Stress", "Body Battery", "Respiration"])
for _fx_name, _fx_render, _fx_data in (
        ("sleep", _fx_sleep.render, {"title": "t", "rows": [_fx_full], "refs": {}, "intraday": {}}),
        ("explorer", _fx_expl.render, {"title": "t", "daily": _fx_daily, "intraday": {}})):
    _fx_render(_fx_data, _fx_out)
    _fx_t = _fx_out.read_text(encoding="utf-8")
    check(f"{_fx_name}: a period without any day curve says so, without a date list or a chart",
          "Intraday Detail" in _fx_t and "No data in this period: Heart Rate, Stress, Body Battery, Respiration</div>"
          in _fx_t and "-intraday-select" not in _fx_t and "-intraday-chart" not in _fx_t)
_fx_sleep.render({"title": "t", "rows": [_fx_full], "refs": {}}, _fx_out)
_fx_t = _fx_out.read_text(encoding="utf-8")
_fx_head = _fx_t[_fx_t.index("<thead>"):_fx_t.index("</thead>")]
check("sleep table: the divider sits on the HRV head only",
      '<th style="border-left:2px solid #2d6a9f;">HRV</th>' in _fx_head and _fx_head.count("border-left") == 1)

_fx_few = {"dates": ["2026-07-01"], "sleep_phases": [], "sleep_scores": [],
           "field_options": [{"field": f, "label": f, "unit": ""} for f in ("first", "second", "gone")],
           "series": {"first": [1], "second": [2], "gone": [None]}}
_fx_expl.render({"title": "t", "daily": _fx_few}, _fx_out)
_fx_t = _fx_out.read_text(encoding="utf-8")
check("explorer: two fields for four lists -> lists 1 and 2 take them, 3 and 4 select nothing",
      [_fx_t.count(f'value="{f}" selected') for f in ("first", "second")] == [1, 1])

_fx_all = {"dates": ["2026-07-01"], "hrv": [50], "body_battery": [60], "sleep_h": [7], "temperature": [20],
           "pollen": [3], "sleep_phases": [{"date": "2026-07-01", "deep": 20, "light": 50, "rem": 25, "awake": 5}]}
_fx_temp = _fx_rec.layout.get_metric_meta("temperature_max").get("label", "temperature")
for _fx_key, _fx_label in (("pollen", "Pollen"), ("temperature", _fx_temp)):
    _fx_rec.render({"title": "t", "daily": dict(_fx_all, **{_fx_key: [None]}), "intraday": {}}, _fx_out)
    _fx_names = _fx_out.read_text(encoding="utf-8").split("No data in this period: ")[1].split("<")[0]
    check(f"recovery: only the empty curve is named ({_fx_key})", _fx_names == f"{_fx_label}, Day Detail")   # no days: the tab is named too

for _fx_name, _fx_render, _fx_data in (
        ("sleep", _fx_sleep.render, {"title": "t", "rows": [_fx_full], "refs": {}, "intraday": _fx_days}),
        ("explorer", _fx_expl.render, {"title": "t", "daily": _fx_daily, "intraday": _fx_days})):
    _fx_render(_fx_data, _fx_out)
    check(f"{_fx_name}: the day view names its missing curves",
          "No data in this period: Stress, Body Battery</div>" in _fx_out.read_text(encoding="utf-8"))
_fx_rd["intraday"]["2026-07-01"]["heart_rate"] = [{"ts": "2026-07-01T01:00:00", "value": 60}]
_fx_rec.render(_fx_rd, _fx_out)
_fx_t = _fx_out.read_text(encoding="utf-8")
check("recovery: one value in a day brings the tab back", "btn-chart-tab2" in _fx_t)
check("recovery: the empty curves of the day view are named, the one with a value is not",
      _fx_t.count("(Day Detail)") == 3 and "Heart Rate (Day Detail)" not in _fx_t)
check("recovery: the axis titles are built from the curves that are there",
      "title: 'HR (bpm)" not in _fx_t and "title: 'Stress \u00b7" not in _fx_t and "_axisTitle([[hr, " in _fx_t)

# ══════════════════════════════════════════════════════════════════════════════
#  9. dash_plotter_json — render()
# ══════════════════════════════════════════════════════════════════════════════

section("9. dash_plotter_json — render()")

import dash_plotter_json as plotter_json

# Build minimal health-style data dict for JSON plotter
_health_data = {
    "title":           "Garmin Health Analysis",
    "date_from":       _TEST_DATE,
    "date_to":         _TEST_DATE,
    "prompt_template": "health_analysis",
    "profile": {
        "age": 35, "sex": "male", "vo2max": 48.0, "fitness": "excellent"
    },
    "fields": [
        {
            "field":         "hrv_last_night",
            "label":         "HRV",
            "unit":          "ms",
            "period_avg":    62.0,
            "baseline_avg":  58.3,
            "ref_low":       40.0,
            "ref_high":      85.0,
            "flagged_days":  2,
            "flagged_dates": ["2026-03-01", "2026-03-02"],
        },
        {
            "field":         "resting_heart_rate",
            "label":         "Resting HR",
            "unit":          "bpm",
            "period_avg":    55.0,
            "baseline_avg":  57.1,
            "ref_low":       40.0,
            "ref_high":      60.0,
            "flagged_days":  0,
            "flagged_dates": [],
        },
    ],
}

_out_json   = _TMPDIR / "test_health.json"
_out_prompt = _TMPDIR / "test_health_prompt.md"

plotter_json.render(_health_data, _out_json, {})

check("json file written",                      _out_json.exists())
check("prompt file written",                    _out_prompt.exists())
check("json file not empty",                    _out_json.stat().st_size > 0)
check("prompt file not empty",                  _out_prompt.stat().st_size > 0)

_jdata = json.loads(_out_json.read_text(encoding="utf-8"))
check("json has generated key",                 "generated" in _jdata)
check("json has profile",                       "profile" in _jdata)
check("json has fields",                        "fields" in _jdata)
check("json fields not empty",                  len(_jdata["fields"]) > 0)
check("json profile age correct",               _jdata["profile"]["age"] == 35)

_prompt_text = _out_prompt.read_text(encoding="utf-8")
check("prompt is markdown",                     "# Garmin Health Analysis" in _prompt_text)
check("prompt has profile section",             "## Personal Profile" in _prompt_text)
check("prompt has metric table",                "## Metric Summary" in _prompt_text)
check("prompt has flagged section",             "## Flagged Metrics" in _prompt_text)
check("prompt has instructions",                "## Instructions for Assistant" in _prompt_text)
check("prompt has disclaimer",                  "not medical advice" in _prompt_text)
check("prompt shows HRV flagged",               "HRV" in _prompt_text and "2" in _prompt_text)

# No template key — fallback prompt
_no_template = {**_health_data, "prompt_template": None}
_out_no_tpl  = _TMPDIR / "test_no_template.json"
plotter_json.render(_no_template, _out_no_tpl, {})
_fallback_prompt = (_TMPDIR / "test_no_template_prompt.md").read_text(encoding="utf-8")
check("fallback prompt written",                "No prompt template" in _fallback_prompt)

# Unknown template key — graceful fallback
_unknown_tpl = {**_health_data, "prompt_template": "nonexistent"}
_out_unk     = _TMPDIR / "test_unknown_template.json"
plotter_json.render(_unknown_tpl, _out_unk, {})
_unk_prompt  = (_TMPDIR / "test_unknown_template_prompt.md").read_text(encoding="utf-8")
check("unknown template: graceful fallback",    "No prompt template" in _unk_prompt)

# Template-Registry
import dash_prompt_templates as prompt_tmpl
check("templates health_analysis registered",   "health_analysis" in prompt_tmpl.TEMPLATES)
check("templates get returns callable",         callable(prompt_tmpl.get("health_analysis")))
try:
    prompt_tmpl.get("nonexistent")
    check("templates unknown raises KeyError",  False)
except KeyError:
    check("templates unknown raises KeyError",  True)


# ══════════════════════════════════════════════════════════════════════════════
#  10. health_garmin specialist — build()
# ══════════════════════════════════════════════════════════════════════════════

section("10. health_garmin specialist — build()")

# Synthetic summary data
_SUMMARY = {
    "date": _TEST_DATE,
    "sleep": {
        "hrv_last_night_ms": 62.0,
        "spo2_avg": 97.0,
        "duration_h": 7.5,
    },
    "heartrate": {"resting_bpm": 52.0},
    "stress":    {"stress_avg": 28.0, "body_battery_max": 85.0},
    "training":  {"vo2max": 48.0},
    "blood_pressure": {
        "high_systolic":    154,
        "high_diastolic":   101,
        "low_systolic":     111,
        "low_diastolic":    72,
        "num_measurements": 3,
        "category":         "STAGE_2_HIGH",
        "worstReading": {
            "systolic":  154,
            "diastolic": 101,
            "pulse":     70,
            "timestamp": "2026-09-08T16:37:35.972",
        },
    },
}

_sum_dir = _TMPDIR / "garmin_data" / "summary"
_sum_dir.mkdir(parents=True, exist_ok=True)
(_sum_dir / f"garmin_{_TEST_DATE}.json").write_text(
    json.dumps(_SUMMARY), encoding="utf-8"
)
# Vortag für Baseline-Berechnung
import datetime as _dt
_prev_date = (_dt.date.fromisoformat(_TEST_DATE) - _dt.timedelta(days=1)).isoformat()
(_sum_dir / f"garmin_{_prev_date}.json").write_text(
    json.dumps({**_SUMMARY, "date": _prev_date}), encoding="utf-8"
)
importlib.reload(cfg)

_health_spec = importlib.util.spec_from_file_location(
    "health_dash",
    _ROOT / "dashboards" / "health_garmin_html-json_dash.py"
)
_health_mod = importlib.util.module_from_spec(_health_spec)
_health_spec.loader.exec_module(_health_mod)

check("health META present",                    hasattr(_health_mod, "META"))
check("health META has html format",            "html" in _health_mod.META["formats"])
check("health META has json format",            "json" in _health_mod.META["formats"])

_settings = {"age": 35, "sex": "male"}
_hdata = _health_mod.build(_TEST_DATE, _TEST_DATE, _settings)

check("health build returns dict",              isinstance(_hdata, dict))
check("health build has profile",               "profile" in _hdata)
check("health build has fields",                "fields" in _hdata)
check("health build has date_from",             _hdata.get("date_from") == _TEST_DATE)
check("health build has prompt_template",       _hdata.get("prompt_template") == "health_analysis")
check("health profile has fitness",             "fitness" in _hdata["profile"])
check("health profile vo2max detected",         _hdata["profile"]["vo2max"] == 48.0)

_hrv = next((f for f in _hdata["fields"] if f["field"] == "hrv_last_night"), None)
check("hrv field present",                      _hrv is not None)
check("hrv has days",                           "days" in _hrv)
check("hrv has ref_low",                        "ref_low" in _hrv)
check("hrv has ref_high",                       "ref_high" in _hrv)
check("hrv has period_avg",                     _hrv.get("period_avg") == 62.0)
check("hrv day has date",                       _hrv["days"][0]["date"] == _TEST_DATE)
check("hrv day has value",                      _hrv["days"][0]["value"] == 62.0)
check("hrv day has baseline",                   "baseline" in _hrv["days"][0])
check("hrv day has status",                     "status" in _hrv["days"][0])

# HTML render with analysis data
_out_health_html = _TMPDIR / "test_health.html"
plotter_html.render(_hdata, _out_health_html, {})
_health_html = _out_health_html.read_text(encoding="utf-8")
check("health html written",                    _out_health_html.exists())
check("health html has hrv chart",              "hrv_last_night" in _health_html)
check("health html has reference band",         "tonexty" in _health_html)
check("health html has baseline trace",         "90d baseline" in _health_html)

# JSON render with analysis data
_out_health_json = _TMPDIR / "test_health2.json"
plotter_json.render(_hdata, _out_health_json, {})
_out_health_prompt = _TMPDIR / "test_health2_prompt.md"
check("health json written",                    _out_health_json.exists())
check("health prompt written",                  _out_health_prompt.exists())
_health_prompt = _out_health_prompt.read_text(encoding="utf-8")
check("health prompt has profile section",      "## Personal Profile" in _health_prompt)
check("health prompt has metric table",         "## Metric Summary" in _health_prompt)
check("health prompt has instructions",         "## Instructions" in _health_prompt)

# Summary ohne hrv-Feld — build() darf nicht abstürzen
_summary_no_hrv = {
    "date": _TEST_DATE,
    "sleep":    {"spo2_avg": 97.0, "duration_h": 7.5},
    "heartrate": {"resting_bpm": 52.0},
    "stress":    {"stress_avg": 28.0, "body_battery_max": 85.0},
    "training":  {"vo2max": 48.0},
}
(_sum_dir / f"garmin_{_TEST_DATE}.json").write_text(
    json.dumps(_summary_no_hrv), encoding="utf-8"
)
importlib.reload(cfg)
_hdata_no_hrv = _health_mod.build(_TEST_DATE, _TEST_DATE, _settings)
check("health build no hrv: returns dict",      isinstance(_hdata_no_hrv, dict))
check("health build no hrv: has fields",        "fields" in _hdata_no_hrv)
_hrv_absent = next((f for f in _hdata_no_hrv["fields"] if f["field"] == "hrv_last_night"), None)
check("health build no hrv: field absent or value None",
      _hrv_absent is None or _hrv_absent.get("days", [{}])[0].get("value") is None)

# Isolation: Original-Summary wiederherstellen für folgende Sections
(_sum_dir / f"garmin_{_TEST_DATE}.json").write_text(
    json.dumps(_SUMMARY), encoding="utf-8"
)

# Flag guard: sleep_duration = 0.0 → val must be None in days
_summary_zero_sleep = {**_SUMMARY, "sleep": {**_SUMMARY["sleep"], "duration_h": 0.0}}
(_sum_dir / f"garmin_{_TEST_DATE}.json").write_text(
    json.dumps(_summary_zero_sleep), encoding="utf-8"
)
importlib.reload(cfg)
_hdata_zero_sleep = _health_mod.build(_TEST_DATE, _TEST_DATE, _settings)
_sleep_field = next((f for f in _hdata_zero_sleep["fields"] if f["field"] == "sleep_duration"), None)
check("flag guard: sleep_duration 0.0 → val is None",
      _sleep_field is not None and _sleep_field["days"][0]["value"] is None)

# Auto-size: date_from before any data → d_from adjusted, subtitle contains 'adjusted'
_early_date = "2000-01-01"
importlib.reload(cfg)
_hdata_autosize = _health_mod.build(_early_date, _TEST_DATE, _settings)
check("auto-size: subtitle present",               "subtitle" in _hdata_autosize)
check("auto-size: subtitle shows adjusted range",  "adjusted" in _hdata_autosize.get("subtitle", ""))

# Isolation: Original-Summary wiederherstellen
(_sum_dir / f"garmin_{_TEST_DATE}.json").write_text(
    json.dumps(_SUMMARY), encoding="utf-8"
)
importlib.reload(cfg)


# ══════════════════════════════════════════════════════════════════════════════
#  11. overview_garmin specialist — build() + excel render
# ══════════════════════════════════════════════════════════════════════════════

section("11. overview_garmin specialist — build()")

_overview_spec = importlib.util.spec_from_file_location(
    "overview_dash",
    _ROOT / "dashboards" / "overview_garmin_xls_dash.py"
)
_overview_mod = importlib.util.module_from_spec(_overview_spec)
_overview_spec.loader.exec_module(_overview_mod)

check("overview META present",                  hasattr(_overview_mod, "META"))
check("overview META has excel format",         "excel" in _overview_mod.META["formats"])

_odata = _overview_mod.build(_TEST_DATE, _TEST_DATE, {})
check("overview build returns dict",            isinstance(_odata, dict))
check("overview build has rows",                "rows" in _odata)
check("overview build has columns",             "columns" in _odata)
check("overview rows not empty",                len(_odata["rows"]) > 0)
check("overview row has date",                  _odata["rows"][0]["date"] == _TEST_DATE)
check("overview row has values",                "values" in _odata["rows"][0])
check("overview columns has sleep_duration",    any(c["field"] == "sleep_duration" for c in _odata["columns"]))

# Multi-Tage: zweiter Tag schon vorhanden via _prev_date aus Sek. 10
_odata_multi = _overview_mod.build(_prev_date, _TEST_DATE, {})
check("overview multi: 2 rows",                 len(_odata_multi["rows"]) == 2)
check("overview multi: rows sorted asc",        _odata_multi["rows"][0]["date"] <= _odata_multi["rows"][1]["date"])

_out_overview = _TMPDIR / "test_overview.xlsx"
plotter_excel.render(_odata, _out_overview, {})
check("overview xlsx written",                  _out_overview.exists())
check("overview xlsx not empty",                _out_overview.stat().st_size > 0)

_wb_ov = load_workbook(_out_overview)
check("overview has sheet",                     len(_wb_ov.sheetnames) > 0)
check("overview sheet has header row",          _wb_ov.active.cell(1, 1).value == "Date")
check("overview sheet has data row",            _wb_ov.active.cell(2, 1).value == _TEST_DATE)

# Excel render with analysis data (days mode)
_out_health_xlsx = _TMPDIR / "test_health.xlsx"
plotter_excel.render(_hdata, _out_health_xlsx, {})
_wb_health = load_workbook(_out_health_xlsx)
check("health xlsx written",                    _out_health_xlsx.exists())
check("health xlsx has hrv sheet",              any("HRV" in s for s in _wb_health.sheetnames))

# render empty overview raises ValueError
try:
    plotter_excel.render({"rows": []}, _TMPDIR / "empty_ov.xlsx", {})
    check("overview empty rows raises ValueError", False)
except ValueError:
    check("overview empty rows raises ValueError", True)


# ══════════════════════════════════════════════════════════════════════════════
#  12. health_garmin-weather-pollen specialist — build()
# ══════════════════════════════════════════════════════════════════════════════

section("12. health_garmin-weather-pollen specialist — build()")

# Synthetic context data
_ctx_weather_dir = _TMPDIR / "context_data" / "weather" / "raw"
_ctx_pollen_dir  = _TMPDIR / "context_data" / "pollen"  / "raw"
_ctx_weather_dir.mkdir(parents=True, exist_ok=True)
_ctx_pollen_dir.mkdir(parents=True, exist_ok=True)

(_ctx_weather_dir / f"weather_{_TEST_DATE}.json").write_text(
    json.dumps({"date": _TEST_DATE, "fields": {
        "temperature_2m_max": 18.5,
        "uv_index_max": 4.2,
    }}), encoding="utf-8"
)
(_ctx_pollen_dir / f"pollen_{_TEST_DATE}.json").write_text(
    json.dumps({"date": _TEST_DATE, "fields": {
        "birch_pollen_index": 45.2,
    }}), encoding="utf-8"
)
importlib.reload(cfg)
# v1.7.9.12: the maps read the summary folders; a field without a value gets no tab, so give them values.
for _ctx_sum, _ctx_raw, _ctx_name in ((cfg.CONTEXT_WEATHER_SUMMARY_DIR, _ctx_weather_dir, f"weather_{_TEST_DATE}.json"),
                                      (cfg.CONTEXT_POLLEN_SUMMARY_DIR, _ctx_pollen_dir, f"pollen_{_TEST_DATE}.json")):
    _ctx_sum.mkdir(parents=True, exist_ok=True)
    (_ctx_sum / _ctx_name).write_bytes((_ctx_raw / _ctx_name).read_bytes())

_ctx_spec = importlib.util.spec_from_file_location(
    "health_context_dash",
    _ROOT / "dashboards" / "health_garmin-weather-pollen_html-xls_dash.py"
)
_ctx_mod = importlib.util.module_from_spec(_ctx_spec)
_ctx_spec.loader.exec_module(_ctx_mod)

check("context META present",                   hasattr(_ctx_mod, "META"))
check("context META has html format",           "html" in _ctx_mod.META["formats"])
check("context META has excel format",          "excel" in _ctx_mod.META["formats"])

_cdata = _ctx_mod.build(_TEST_DATE, _TEST_DATE, {})
check("context build returns dict",             isinstance(_cdata, dict))
check("context build has fields",               "fields" in _cdata)
check("context fields not empty",               len(_cdata["fields"]) > 0)

_hrv_f   = next((f for f in _cdata["fields"] if f["field"] == "hrv_last_night"), None)
_temp_f  = next((f for f in _cdata["fields"] if f["field"] == "temperature_max"), None)
_pollen_f= next((f for f in _cdata["fields"] if f["field"] == "pollen_birch"), None)

check("garmin field hrv present",               _hrv_f is not None)
check("context field temperature present",      _temp_f is not None)
check("context field pollen present",           _pollen_f is not None)
check("hrv has days",                           "days" in _hrv_f)
check("hrv group is garmin",                    _hrv_f.get("group") == "garmin")
check("temperature group is weather",           _temp_f.get("group") == "weather")
check("pollen group is pollen",                 _pollen_f.get("group") == "pollen")
check("hrv day has date",                       _hrv_f["days"][0]["date"] == _TEST_DATE)
check("hrv day value correct",                  _hrv_f["days"][0]["value"] == 62.0)

# HTML render
_out_ctx_html = _TMPDIR / "test_context.html"
plotter_html.render(_cdata, _out_ctx_html, {})
_ctx_html = _out_ctx_html.read_text(encoding="utf-8")
check("context html written",                   _out_ctx_html.exists())
check("context html has hrv chart",             "hrv_last_night" in _ctx_html)
check("context html has temperature chart",     "temperature_max" in _ctx_html)

# Excel render
_out_ctx_xlsx = _TMPDIR / "test_context.xlsx"
plotter_excel.render(_cdata, _out_ctx_xlsx, {})
check("context xlsx written",                   _out_ctx_xlsx.exists())
_wb_ctx = load_workbook(_out_ctx_xlsx)
check("context xlsx has hrv sheet",             any("HRV" in s for s in _wb_ctx.sheetnames))
check("context xlsx has temp sheet",            any("Temp" in s for s in _wb_ctx.sheetnames))


# ══════════════════════════════════════════════════════════════════════════════
#  13. sleep_recovery_context specialist — build() + complex plotter
# ══════════════════════════════════════════════════════════════════════════════

section("13. sleep_recovery_context specialist — build() + complex plotter")

import dash_plotter_html_complex as plotter_complex

_src_spec = importlib.util.spec_from_file_location(
    "sleep_recovery_dash",
    _ROOT / "dashboards" / "sleep_recovery_context_dash.py"
)
_src_mod = importlib.util.module_from_spec(_src_spec)
_src_spec.loader.exec_module(_src_mod)

check("sleep_recovery META present",             hasattr(_src_mod, "META"))
check("sleep_recovery META has html_complex",    "html_complex" in _src_mod.META["formats"])

_srdata = _src_mod.build(_TEST_DATE, _TEST_DATE, {})
check("sleep_recovery build returns dict",       isinstance(_srdata, dict))
check("sleep_recovery has daily key",            "daily" in _srdata)
check("sleep_recovery has intraday key",         "intraday" in _srdata)

_daily = _srdata["daily"]
check("daily has dates",                         "dates" in _daily and len(_daily["dates"]) > 0)
check("daily has hrv list",                      "hrv" in _daily)
check("daily has body_battery list",             "body_battery" in _daily)
check("daily has sleep_h list",                  "sleep_h" in _daily)
check("daily has sleep_phases",                  "sleep_phases" in _daily)

_phase = _daily["sleep_phases"][0]
check("sleep_phases entry has date",             "date" in _phase)
check("sleep_phases has deep",                   "deep" in _phase)
check("sleep_phases has rem",                    "rem" in _phase)

# raw_pct calculation: deepSleepSeconds=5400, sleepTimeSeconds=27000 → 20.0%
check("deep_pct calculated correctly",           _phase.get("deep") == 20.0)
# lightSleepSeconds=13500 / 27000 → 50.0%
check("light_pct calculated correctly",          _phase.get("light") == 50.0)
# remSleepSeconds=6750 / 27000 → 25.0%
check("rem_pct calculated correctly",            _phase.get("rem") == 25.0)
# awakeSleepSeconds=1350 / 27000 → 5.0%
check("awake_pct calculated correctly",          _phase.get("awake") == 5.0)

_intraday = _srdata["intraday"]
check("intraday has test date",                  _TEST_DATE in _intraday)
check("intraday day has heart_rate key",         "heart_rate" in _intraday[_TEST_DATE])
check("intraday day has stress key",             "stress" in _intraday[_TEST_DATE])
check("intraday day has body_battery key",       "body_battery" in _intraday[_TEST_DATE])

# Complex plotter render
_out_src_html = _TMPDIR / "test_sleep_recovery.html"
plotter_complex.render(_srdata, _out_src_html, {})
_src_html = _out_src_html.read_text(encoding="utf-8")
check("sleep_recovery html written",             _out_src_html.exists())
check("sleep_recovery html not empty",           _out_src_html.stat().st_size > 0)
check("sleep_recovery html has DOCTYPE",         "<!DOCTYPE html>" in _src_html)
check("sleep_recovery html has tab1",            "chart-tab1" in _src_html)
check("sleep_recovery html has tab2",            "chart-tab2" in _src_html)
check("sleep_recovery html has plotly",          "plotly" in _src_html.lower())
check("sleep_recovery html has disclaimer",      "medical advice" in _src_html)
check("sleep_recovery html has deep sleep",      "Deep Sleep" in _src_html)
check("sleep_recovery html has intraday func",   "updateIntradayChart" in _src_html)

# render without daily/intraday raises ValueError
try:
    plotter_complex.render({"title": "x"}, _TMPDIR / "empty_src.html", {})
    check("complex render missing keys raises ValueError", False)
except ValueError:
    check("complex render missing keys raises ValueError", True)


# ══════════════════════════════════════════════════════════════════════════════
#  14. sleep_garmin specialist — build() + html + excel render
# ══════════════════════════════════════════════════════════════════════════════

section("14. sleep_garmin specialist — build() + render()")

# Synthetic summary with sleep score fields
_SUMMARY_SLEEP = {
    **_SUMMARY,
    "sleep": {
        **_SUMMARY["sleep"],
        "score":                 74,
        "sleep_score_qualifier": "FAIR",
        "sleep_score_feedback":  "NEGATIVE_LONG_BUT_NOT_ENOUGH_REM",
    },
}
(_sum_dir / f"garmin_{_TEST_DATE}.json").write_text(
    json.dumps(_SUMMARY_SLEEP), encoding="utf-8"
)
importlib.reload(cfg)

_sleep_spec = importlib.util.spec_from_file_location(
    "sleep_dash",
    _ROOT / "dashboards" / "sleep_garmin_html-xls_dash.py"
)
_sleep_mod = importlib.util.module_from_spec(_sleep_spec)
_sleep_spec.loader.exec_module(_sleep_mod)

# META
check("sleep META present",                      hasattr(_sleep_mod, "META"))
check("sleep META has name",                     "name" in _sleep_mod.META)
check("sleep META has html_complex",             "html_complex" in _sleep_mod.META["formats"])
check("sleep META has excel",                    "excel" in _sleep_mod.META["formats"])

# build()
_slp = _sleep_mod.build(_TEST_DATE, _TEST_DATE, {"age": 35, "sex": "male"})
check("sleep build returns dict",                isinstance(_slp, dict))
check("sleep build layout == sleep",             _slp.get("layout") == "sleep")
check("sleep build has rows",                    "rows" in _slp and len(_slp["rows"]) > 0)
check("sleep build has refs",                    "refs" in _slp)
check("sleep build has date_from",               _slp.get("date_from") == _TEST_DATE)

_row = _slp["rows"][0]
check("sleep row has date",                      _row.get("date") == _TEST_DATE)
check("sleep row has duration_h",                _row.get("duration_h") == 7.5)
check("sleep row has score",                     _row.get("score") == 74)
check("sleep row has qualifier",                 _row.get("qualifier") == "FAIR")
check("sleep row has feedback",                  _row.get("feedback") == "NEGATIVE_LONG_BUT_NOT_ENOUGH_REM")
check("sleep row has hrv",                       _row.get("hrv") == 62.0)
check("sleep row has body_battery",              _row.get("body_battery") == 85.0)
check("sleep row has deep pct",                  _row.get("deep") == 20.0)
check("sleep row has rem pct",                   _row.get("rem") == 25.0)

_refs = _slp["refs"]
check("sleep refs has hrv_last_night",           "hrv_last_night" in _refs)
check("sleep refs has sleep_duration",           "sleep_duration" in _refs)
check("sleep refs has body_battery_max",         "body_battery_max" in _refs)

# HTML render
_out_slp_html = _TMPDIR / "test_sleep.html"
import dash_plotter_html_complex as plotter_complex_slp
plotter_complex_slp.render(_slp, _out_slp_html, {})
_slp_html = _out_slp_html.read_text(encoding="utf-8")
check("sleep html written",                      _out_slp_html.exists())
check("sleep html not empty",                    _out_slp_html.stat().st_size > 0)
check("sleep html has DOCTYPE",                  "<!DOCTYPE html>" in _slp_html)
check("sleep html has table",                    "sleep-table" in _slp_html)
check("sleep html has date",                     _TEST_DATE in _slp_html)
check("sleep html has FAIR badge",               "FAIR" in _slp_html)
check("sleep html has disclaimer",               "medical advice" in _slp_html)
check("sleep html has intraday explorer",        "sleep-explorer" in _slp_html)
check("sleep html has intraday chart div",       "sleep-intraday-chart" in _slp_html)
check("sleep html has plotly",                   "plotly" in _slp_html.lower())
check("sleep html has sleepUpdateIntraday fn",   "sleepUpdateIntraday" in _slp_html)
check("sleep html has Heart Rate trace",         "Heart Rate" in _slp_html)
check("sleep html has Body Battery trace",       "Body Battery" in _slp_html)

# build() intraday key present
check("sleep build has intraday key",            "intraday" in _slp)
check("sleep intraday has test date",            _TEST_DATE in _slp.get("intraday", {}))
_slp_day = _slp["intraday"].get(_TEST_DATE, {})
check("sleep intraday day has heart_rate",       "heart_rate" in _slp_day)
check("sleep intraday day has stress",           "stress" in _slp_day)
check("sleep intraday day has body_battery",     "body_battery" in _slp_day)
check("sleep intraday day has respiration",      "respiration" in _slp_day)

# Excel render
_out_slp_xlsx = _TMPDIR / "test_sleep.xlsx"
plotter_excel.render(_slp, _out_slp_xlsx, {})
_wb_slp = load_workbook(_out_slp_xlsx)
check("sleep xlsx written",                      _out_slp_xlsx.exists())
check("sleep xlsx not empty",                    _out_slp_xlsx.stat().st_size > 0)
check("sleep xlsx has sheet",                    len(_wb_slp.sheetnames) > 0)
check("sleep xlsx date in first data row",       _wb_slp.active.cell(2, 1).value == _TEST_DATE)

# ValueError on empty rows
try:
    plotter_excel.render({"layout": "sleep", "rows": [], "refs": {}}, _TMPDIR / "empty_slp.xlsx", {})
    check("sleep excel empty rows raises ValueError", False)
except ValueError:
    check("sleep excel empty rows raises ValueError", True)

try:
    plotter_complex_slp.render({"layout": "sleep", "rows": [], "refs": {}}, _TMPDIR / "empty_slp.html", {})
    check("sleep html empty rows raises ValueError", False)
except ValueError:
    check("sleep html empty rows raises ValueError", True)

# Isolation: original summary wiederherstellen
(_sum_dir / f"garmin_{_TEST_DATE}.json").write_text(
    json.dumps(_SUMMARY), encoding="utf-8"
)
importlib.reload(cfg)

# ══════════════════════════════════════════════════════════════════════════════
#  15. garmin_health_map — Broker-Contract
# ══════════════════════════════════════════════════════════════════════════════

section("15. garmin_health_map — Broker-Contract")

# Contract: bekanntes daily-Feld → values (list), fallback (bool), source_resolution (str)
_bc = garmin_health_map.get("hrv_last_night", _TEST_DATE, _TEST_DATE, resolution="daily")
check("broker: result is dict",                  isinstance(_bc, dict))
check("broker: values is list",                  isinstance(_bc["values"], list))
check("broker: fallback is bool",                isinstance(_bc["fallback"], bool))
check("broker: source_resolution is str",        isinstance(_bc["source_resolution"], str))
check("broker: no fallback for daily→daily",     _bc["fallback"] is False)
check("broker: source_resolution = daily",       _bc["source_resolution"] == "daily")
check("broker: values entry has date key",       len(_bc["values"]) > 0 and "date" in _bc["values"][0])

# v1.7.1.14, Issue #7 — bp_* scalars, same daily-field contract as
# hrv_last_night above. One representative field checked here; the
# other five (bp_high_diastolic, bp_low_systolic, bp_low_diastolic,
# bp_num_measurements, bp_category) share the identical "daily"
# descriptor shape in _FIELD_MAP, no separate contract to verify.
_bc_bp = garmin_health_map.get("bp_high_systolic", _TEST_DATE, _TEST_DATE, resolution="daily")
check("broker bp_high_systolic: values is list",       isinstance(_bc_bp["values"], list))
check("broker bp_high_systolic: fallback = False",     _bc_bp["fallback"] is False)
check("broker bp_high_systolic: source_resolution = daily", _bc_bp["source_resolution"] == "daily")
check("broker bp_high_systolic: value matches fixture",
      _bc_bp["values"][0]["value"] == 154)

# raw_pct-Feld — gleicher Contract
_bc_pct = garmin_health_map.get("sleep_deep_pct", _TEST_DATE, _TEST_DATE, resolution="daily")
check("broker raw_pct: values is list",          isinstance(_bc_pct["values"], list))
check("broker raw_pct: fallback is bool",        isinstance(_bc_pct["fallback"], bool))
check("broker raw_pct: source_resolution is str",isinstance(_bc_pct["source_resolution"], str))
check("broker raw_pct: fallback = False",        _bc_pct["fallback"] is False)

# intraday-Feld mit resolution=intraday → kein Fallback
_bc_intra = garmin_health_map.get("heart_rate_series", _TEST_DATE, _TEST_DATE, resolution="intraday")
check("broker intraday: values is list",         isinstance(_bc_intra["values"], list))
check("broker intraday: fallback = False",       _bc_intra["fallback"] is False)
check("broker intraday: source_resolution = intraday", _bc_intra["source_resolution"] == "intraday")

# v1.6.5.6 — dst_transition ist Teil des Intraday-Antwort-Vertrags (E8)
check("broker intraday: values entry has dst_transition key", "dst_transition" in _bc_intra["values"][0])
check("broker intraday: dst_transition is bool", isinstance(_bc_intra["values"][0]["dst_transition"], bool))

# daily-only-Feld mit resolution=intraday → Fallback auf daily
_bc_fb = garmin_health_map.get("hrv_last_night", _TEST_DATE, _TEST_DATE, resolution="intraday")
check("broker fallback: fallback = True",        _bc_fb["fallback"] is True)
check("broker fallback: source_resolution = daily", _bc_fb["source_resolution"] == "daily")

# unbekanntes Feld → KeyError
try:
    garmin_health_map.get("nonexistent_field", _TEST_DATE, _TEST_DATE)
    check("broker: unknown field raises KeyError", False)
except KeyError:
    check("broker: unknown field raises KeyError", True)

# ungültige Resolution → ValueError
try:
    garmin_health_map.get("hrv_last_night", _TEST_DATE, _TEST_DATE, resolution="weekly")
    check("broker: invalid resolution raises ValueError", False)
except ValueError:
    check("broker: invalid resolution raises ValueError", True)

# list_fields()
_lf = garmin_health_map.list_fields()
check("broker list_fields: is list",             isinstance(_lf, list))
check("broker list_fields: not empty",           len(_lf) > 0)
check("broker list_fields: all strings",         all(isinstance(f, str) for f in _lf))
check("broker list_fields: hrv_last_night in list", "hrv_last_night" in _lf)

# ── active_only=True — Governance B (v1.6.8 Session 4) ───────────────────────
import garmin_api_capability as capability

capability.cfg.CAPABILITY_CONFIG_FILE.unlink(missing_ok=True)
_lf_default_count   = len(_lf)
_lf_active_default  = garmin_health_map.list_fields(active_only=True)
# v1.7.1.14, Issue #7: six new bp_* capability fields added — disabled-by-
# default delta grows from 6 (body_weight, calories_resting, hydration_ml,
# endurance_score, hill_score, fitness_age) to 12 (+ the six bp_* fields).
# v1.7.1.16: two more capability fields added (calories_active,
# calories_total — same get_calories_daily gate as calories_resting,
# see NOTES_v1.7.1.16.md) — delta grows from 12 to 14.
check("list_fields active_only: excludes disabled capability fields by default",
      len(_lf_active_default) == _lf_default_count - 14)
check("list_fields active_only: baseline field always present",
      "hrv_last_night" in _lf_active_default)
check("list_fields active_only: disabled capability field excluded",
      "body_weight" not in _lf_active_default)

_lf_cfg = capability.load_config()
_lf_cfg = capability.update_endpoint(_lf_cfg, "get_body_composition", "found", enabled_by_user=True)
capability.save_config(_lf_cfg)
_lf_active_enabled = garmin_health_map.list_fields(active_only=True)
check("list_fields active_only: enabled capability field included",
      "body_weight" in _lf_active_enabled)
check("list_fields active_only: still-disabled capability field excluded",
      "calories_resting" not in _lf_active_enabled)

check("list_fields default: unaffected by capability config",
      len(garmin_health_map.list_fields()) == _lf_default_count)

capability.cfg.CAPABILITY_CONFIG_FILE.unlink(missing_ok=True)

# ── get_raw() / list_raw_fields() — garmin_health_map (v1.6.8 Session 4) ────

_lrf = garmin_health_map.list_raw_fields()
check("list_raw_fields: 12 fields",              len(_lrf) == 12)
check("list_raw_fields: floors present",         "floors" in _lrf)
check("list_raw_fields: all strings",            all(isinstance(f, str) for f in _lrf))

_raw_floors_date    = "2026-04-01"
_raw_no_floors_date = "2026-04-02"
(cfg.RAW_DIR / f"garmin_raw_{_raw_floors_date}.json").write_text(
    json.dumps({"date": _raw_floors_date, "get_floors": {"floorsValueDescriptorList": ["x"]}}),
    encoding="utf-8")
(cfg.RAW_DIR / f"garmin_raw_{_raw_no_floors_date}.json").write_text(
    json.dumps({"date": _raw_no_floors_date}), encoding="utf-8")

_gr = garmin_health_map.get_raw("floors", _raw_floors_date, _raw_floors_date)
check("get_raw: source_resolution = raw",        _gr["source_resolution"] == "raw")
check("get_raw: values entry has date",          _gr["values"][0]["date"] == _raw_floors_date)
check("get_raw: values entry has raw payload",
      _gr["values"][0]["raw"] == {"floorsValueDescriptorList": ["x"]})

_gr_missing = garmin_health_map.get_raw("floors", "2000-01-01", "2000-01-01")
check("get_raw: missing raw file → raw is None", _gr_missing["values"][0]["raw"] is None)

_gr_no_key = garmin_health_map.get_raw("floors", _raw_no_floors_date, _raw_no_floors_date)
check("get_raw: raw file without endpoint key → raw is None",
      _gr_no_key["values"][0]["raw"] is None)

try:
    garmin_health_map.get_raw("nonexistent_raw_field", _raw_floors_date, _raw_floors_date)
    check("get_raw: unknown field raises KeyError", False)
except KeyError:
    check("get_raw: unknown field raises KeyError", True)

(cfg.RAW_DIR / f"garmin_raw_{_raw_floors_date}.json").unlink(missing_ok=True)
(cfg.RAW_DIR / f"garmin_raw_{_raw_no_floors_date}.json").unlink(missing_ok=True)

# ── Live-Route: live_pct + live_nested Deskriptor-Typen ───────────────────────
_LIVE_SNAPSHOT = {
    "date":       "2026-07-07",
    "synced_at":  "2026-07-07T10:00:00Z",
    "sleep": {
        "dailySleepDTO": {
            "sleepTimeSeconds":  27000,
            "deepSleepSeconds":  5400,
            "lightSleepSeconds": 13500,
            "remSleepSeconds":   6750,
            "awakeSleepSeconds": 1350,
            "sleepScores":       {"overall": {"value": 82, "qualifierKey": "GOOD"}},
            "sleepScoreFeedback": "POSITIVE_DEEP",
        }
    },
    "hrv": {
        # v1.7.1.13, Issue #8: "lastNight" replaced by the actually-used
        # primary key "lastNightAvg" — this fixture exercises the primary
        # (non-fallback) candidate path.
        "hrvSummary": {"lastNightAvg": 45},
    },
}
cfg.LIVE_DIR.mkdir(parents=True, exist_ok=True)
cfg.LIVE_FILE.write_text(json.dumps(_LIVE_SNAPSHOT), encoding="utf-8")

# live_pct — percentage math against the live snapshot
_bc_live_deep = garmin_health_map.get("sleep_deep_pct", _TEST_DATE, _TEST_DATE, resolution="live")
check("broker live_pct: deep value correct",       _bc_live_deep["values"][0]["value"] == 20.0)
check("broker live_pct: fallback = False",         _bc_live_deep["fallback"] is False)
check("broker live_pct: source_resolution = live", _bc_live_deep["source_resolution"] == "live")

_bc_live_light = garmin_health_map.get("sleep_light_pct", _TEST_DATE, _TEST_DATE, resolution="live")
check("broker live_pct: light value correct",      _bc_live_light["values"][0]["value"] == 50.0)

_bc_live_rem = garmin_health_map.get("sleep_rem_pct", _TEST_DATE, _TEST_DATE, resolution="live")
check("broker live_pct: rem value correct",        _bc_live_rem["values"][0]["value"] == 25.0)

_bc_live_awake = garmin_health_map.get("sleep_awake_pct", _TEST_DATE, _TEST_DATE, resolution="live")
check("broker live_pct: awake value correct",      _bc_live_awake["values"][0]["value"] == 5.0)

# live_nested — sleep score fields
_bc_live_score = garmin_health_map.get("sleep_score", _TEST_DATE, _TEST_DATE, resolution="live")
check("broker live_nested: sleep_score value correct",
      _bc_live_score["values"][0]["value"] == 82)
check("broker live_nested: sleep_score fallback = False",
      _bc_live_score["fallback"] is False)
check("broker live_nested: sleep_score source_resolution = live",
      _bc_live_score["source_resolution"] == "live")

_bc_live_feedback = garmin_health_map.get("sleep_score_feedback", _TEST_DATE, _TEST_DATE, resolution="live")
check("broker live_nested: sleep_score_feedback value correct",
      _bc_live_feedback["values"][0]["value"] == "POSITIVE_DEEP")

_bc_live_qualifier = garmin_health_map.get("sleep_score_qualifier", _TEST_DATE, _TEST_DATE, resolution="live")
check("broker live_nested: sleep_score_qualifier value correct",
      _bc_live_qualifier["values"][0]["value"] == "GOOD")

# live_nested — hrv_last_night, primary candidate present
_bc_live_hrv = garmin_health_map.get("hrv_last_night", _TEST_DATE, _TEST_DATE, resolution="live")
check("broker live_nested: hrv_last_night value correct",
      _bc_live_hrv["values"][0]["value"] == 45)

# live_nested — sleep_duration, divisor support (seconds → hours)
_bc_live_duration = garmin_health_map.get("sleep_duration", _TEST_DATE, _TEST_DATE, resolution="live")
check("broker live_nested: sleep_duration value correct (divisor applied)",
      _bc_live_duration["values"][0]["value"] == 7.5)
check("broker live_nested: sleep_duration fallback = False",
      _bc_live_duration["fallback"] is False)
check("broker live_nested: sleep_duration source_resolution = live",
      _bc_live_duration["source_resolution"] == "live")

# live_nested — hrv fallback chain: primary key absent, second candidate used
# v1.7.1.13, Issue #8: fixture unchanged in shape — live_nested's fallback
# to lastNight5MinHigh is deliberately kept (see garmin_health_map.py
# comment), only the primary candidate above (test at line ~1231) moved
# from "lastNight" to "lastNightAvg". This fixture still correctly omits
# lastNightAvg to exercise the fallback path.
_LIVE_SNAPSHOT_HRV_FALLBACK = dict(_LIVE_SNAPSHOT)
_LIVE_SNAPSHOT_HRV_FALLBACK["hrv"] = {"hrvSummary": {"lastNight5MinHigh": 38}}
cfg.LIVE_FILE.write_text(json.dumps(_LIVE_SNAPSHOT_HRV_FALLBACK), encoding="utf-8")
_bc_live_hrv_fb = garmin_health_map.get("hrv_last_night", _TEST_DATE, _TEST_DATE, resolution="live")
check("broker live_nested: hrv fallback chain uses second candidate",
      _bc_live_hrv_fb["values"][0]["value"] == 38)

# live route — missing LIVE_FILE → fallback=True, empty values, no exception
cfg.LIVE_FILE.unlink(missing_ok=True)
_bc_live_missing = garmin_health_map.get("sleep_deep_pct", _TEST_DATE, _TEST_DATE, resolution="live")
check("broker live_pct: missing LIVE_FILE → fallback = True",
      _bc_live_missing["fallback"] is True)
check("broker live_pct: missing LIVE_FILE → empty values",
      _bc_live_missing["values"] == [])

_bc_live_nested_missing = garmin_health_map.get("hrv_last_night", _TEST_DATE, _TEST_DATE, resolution="live")
check("broker live_nested: missing LIVE_FILE → fallback = True",
      _bc_live_nested_missing["fallback"] is True)
check("broker live_nested: missing LIVE_FILE → empty values",
      _bc_live_nested_missing["values"] == [])

# live route — field without any live descriptor (e.g. vo2max) → fallback=True
_bc_live_none = garmin_health_map.get("vo2max", _TEST_DATE, _TEST_DATE, resolution="live")
check("broker live: field without live descriptor → fallback = True",
      _bc_live_none["fallback"] is True)
check("broker live: field without live descriptor → empty values",
      _bc_live_none["values"] == [])

# v1.7.9.12: the day values of the tiles. Variant B's snapshot has these names, variant A's has not.
_DAY_TILE_FIELDS = ("steps_total", "stress_avg", "body_battery_end")
cfg.LIVE_FILE.write_text(json.dumps({"date": _TEST_DATE, "stress": {"avgStressLevel": 33},
                                     "steps": [{"startGMT": "x", "steps": 5}]}), encoding="utf-8")
check("broker live day values: a variant-A snapshot gives none of the three (tiles stay as before)",
      all(garmin_health_map.get(f, _TEST_DATE, _TEST_DATE, resolution="live")["fallback"] for f in _DAY_TILE_FIELDS))
cfg.LIVE_FILE.write_text(json.dumps({"date": _TEST_DATE, "stress": {"averageStressLevel": 0},
                                     "user_summary": {"totalSteps": 4321, "bodyBatteryMostRecentValue": 58}}),
                         encoding="utf-8")
check("broker live day values: a variant-B snapshot gives all three, a zero is a value",
      [garmin_health_map.get(f, _TEST_DATE, _TEST_DATE, resolution="live")["values"][0]["value"]
       for f in _DAY_TILE_FIELDS] == [4321, 0, 58])
cfg.LIVE_FILE.write_text(json.dumps(_LIVE_SNAPSHOT), encoding="utf-8")


# ══════════════════════════════════════════════════════════════════════════════
#  15b. layouts/render/live.py — Live Tracking renderer
# ══════════════════════════════════════════════════════════════════════════════

section("15b. layouts/render/live.py")

import importlib.util as _ilu_live
_live_render_spec = _ilu_live.spec_from_file_location(
    "live_render", _ROOT / "layouts" / "render" / "live.py")
live_render = _ilu_live.module_from_spec(_live_render_spec)
_live_render_spec.loader.exec_module(live_render)

_LIVE_RENDER_DATA = {
    "layout":   "live",
    "title":    "Live Tracking",
    "subtitle": "2026-07-08 \u00b7 heute Nacht bis jetzt",
    "today": {
        "body_battery": {"current": 40.0, "series": [
            {"ts": "2026-07-08T06:00:00", "value": 55.0},
            {"ts": "2026-07-08T12:00:00", "value": 40.0},
        ]},
        "heart_rate": {"current": 82.0, "series": [
            {"ts": "2026-07-08T06:00:00", "value": 60.0},
            {"ts": "2026-07-08T12:00:00", "value": 82.0},
        ]},
        "steps": {"current": 4520.0, "series": [
            {"ts": "2026-07-08T06:00:00", "value": 2000.0},
            {"ts": "2026-07-08T12:00:00", "value": 2520.0},
        ]},
        "stress": {"current": 27.0, "series": [
            {"ts": "2026-07-08T06:00:00", "value": 20.0},
            {"ts": "2026-07-08T12:00:00", "value": 27.0},
        ]},
    },
    "last_night": {
        "score": 76, "qualifier": "FAIR",
        "feedback": "NEGATIVE_LONG_BUT_NOT_ENOUGH_DEEP",
        "duration_h": 6.6, "hrv": 63, "hrv_7d_avg": 57.7,
        "phases": {"deep": 20, "light": 50, "rem": 25, "awake": 5},
        "source": "live",
    },
}

_live_out = _TMPDIR / "live_tracking_test.html"
live_render.render(_LIVE_RENDER_DATA, _live_out)

_live_cards = {k: live_render._metric_card(k, _LIVE_RENDER_DATA["today"][k]) for k in ("body_battery", "steps", "stress")}
check("live cards: steps are drawn as bars, body battery and stress as a line",
      [("<rect" in _live_cards[k], "<polyline" in _live_cards[k]) for k in ("body_battery", "steps", "stress")]
      == [(False, True), (True, False), (False, True)])
check("live render: file created",        _live_out.exists())
_live_html = _live_out.read_text(encoding="utf-8")

check("live render: contains DOCTYPE",           "<!DOCTYPE html>" in _live_html)
check("live render: contains title",             "Live Tracking" in _live_html)
check("live render: contains disclaimer",        "medical advice" in _live_html)
check("live render: contains footer link",       "github.com" in _live_html.lower())
check("live render: no Plotly script",           "plotly" not in _live_html.lower())
check("live render: integer formatting, no .0",
      "40.0" not in _live_html and "82.0" not in _live_html and "27.0" not in _live_html)
check("live render: body battery value present", ">40<" in _live_html)
check("live render: qualifier badge present",    "FAIR" in _live_html)
check("live render: feedback label present",     "Long but not enough deep" in _live_html)
check("live render: phase bar segments present", "Deep 20%" in _live_html)
# NOTE: was hardcoded to "#12101f" (THEME_2/Violet's bg value) — broke on
# any default-theme change since live.py deliberately reads the *active*
# theme dynamically (`_BG = theme.BG`, see module docstring: "Single
# Source of Truth"). Checking against live_render.theme.BG mirrors what
# live.py actually does instead of duplicating one fixed color literal.
check("live render: dark background token",      live_render.theme.BG in _live_html)

# archive fallback note
_live_data_archive = dict(_LIVE_RENDER_DATA)
_live_data_archive["last_night"] = dict(_LIVE_RENDER_DATA["last_night"])
_live_data_archive["last_night"]["source"] = "archive"
_live_out2 = _TMPDIR / "live_tracking_archive_test.html"
live_render.render(_live_data_archive, _live_out2)
_live_html2 = _live_out2.read_text(encoding="utf-8")
check("live render: archive note shown when source=archive",
      "No live snapshot for last night yet" in _live_html2)

# v1.7.9.12: a day value without a curve carries a note instead of the dashed line
_live_data_note = dict(_LIVE_RENDER_DATA)
_live_data_note["today"] = dict(_LIVE_RENDER_DATA["today"])
_live_data_note["today"]["stress"] = {"current": 0, "series": [], "note": "average <today>"}
_live_out3 = _TMPDIR / "live_tracking_note_test.html"
live_render.render(_live_data_note, _live_out3)
_live_html3 = _live_out3.read_text(encoding="utf-8")
check("live render: the note is shown escaped, a zero is shown, no dashed placeholder",
      "average &lt;today&gt;" in _live_html3 and ">0<" in _live_html3 and "stroke-dasharray" not in _live_html3)
check("live render: without a note there is no note text", "average" not in _live_html)

# missing today/last_night raises ValueError
try:
    live_render.render({"title": "x"}, _TMPDIR / "live_empty.html")
    check("live render: missing data raises ValueError", False)
except ValueError:
    check("live render: missing data raises ValueError", True)

# ══════════════════════════════════════════════════════════════════════════════
#  16. Specialist-Return-Contract — alle build()
# ══════════════════════════════════════════════════════════════════════════════

section("16. Specialist-Return-Contract — alle build()")

# Synthetische Context-Dateien für Explorer + Sleep&Recovery
_ctx_weather_dir = _TMPDIR / "context_data" / "weather" / "raw"
_ctx_pollen_dir  = _TMPDIR / "context_data" / "pollen"  / "raw"
_ctx_weather_dir.mkdir(parents=True, exist_ok=True)
_ctx_pollen_dir.mkdir(parents=True, exist_ok=True)

_ctx_weather_json = {"source": "open-meteo-weather", "fields": {
    "temperature_2m_max": 12.0, "temperature_2m_min": 4.0,
    "precipitation_sum": 0.0, "wind_speed_10m_max": 15.0,
    "uv_index_max": 2.0, "sunshine_duration": 3600.0,
}}
_ctx_pollen_json = {"source": "open-meteo-pollen", "fields": {
    "birch_pollen": 3.0, "grass_pollen": 0.0, "alder_pollen": 1.0,
    "mugwort_pollen": 0.0, "olive_pollen": 0.0, "ragweed_pollen": 0.0,
}}
(_ctx_weather_dir / f"weather_{_TEST_DATE}.json").write_text(json.dumps(_ctx_weather_json), encoding="utf-8")
(_ctx_pollen_dir  / f"pollen_{_TEST_DATE}.json").write_text(json.dumps(_ctx_pollen_json),  encoding="utf-8")
importlib.reload(cfg)

_s16 = {"age": 35, "sex": "male"}

# ── overview ──────────────────────────────────────────────────────────────────
_ov16 = _overview_mod.build(_TEST_DATE, _TEST_DATE, _s16)
check("contract overview: is dict",              isinstance(_ov16, dict))
check("contract overview: has date_from",        "date_from" in _ov16)
check("contract overview: has date_to",          "date_to" in _ov16)
check("contract overview: rows is list",         isinstance(_ov16["rows"], list))
check("contract overview: row has date",         len(_ov16["rows"]) > 0 and "date" in _ov16["rows"][0])

# ── health ────────────────────────────────────────────────────────────────────
_hv16 = _health_mod.build(_TEST_DATE, _TEST_DATE, _s16)
check("contract health: is dict",                isinstance(_hv16, dict))
check("contract health: has date_from",          "date_from" in _hv16)
check("contract health: has date_to",            "date_to" in _hv16)
check("contract health: fields is list",         isinstance(_hv16["fields"], list))
check("contract health: field has days",         len(_hv16["fields"]) > 0 and "days" in _hv16["fields"][0])
check("contract health: day has date",           "date" in _hv16["fields"][0]["days"][0])

# ── timeseries ────────────────────────────────────────────────────────────────
_tv16 = _mod.build(_TEST_DATE, _TEST_DATE, _s16)
check("contract timeseries: is dict",            isinstance(_tv16, dict))
check("contract timeseries: has fields",         "fields" in _tv16)
check("contract timeseries: fields is list",     isinstance(_tv16["fields"], list))
check("contract timeseries: field has field key", len(_tv16["fields"]) > 0 and "field" in _tv16["fields"][0])
check("contract timeseries: field has series",   "series" in _tv16["fields"][0])

# ── sleep ─────────────────────────────────────────────────────────────────────
_sleep_spec16 = importlib.util.spec_from_file_location(
    "sleep_dash16", _ROOT / "dashboards" / "sleep_garmin_html-xls_dash.py"
)
_sleep_mod16 = importlib.util.module_from_spec(_sleep_spec16)
_sleep_spec16.loader.exec_module(_sleep_mod16)

_sv16 = _sleep_mod16.build(_TEST_DATE, _TEST_DATE, _s16)
check("contract sleep: is dict",                 isinstance(_sv16, dict))
check("contract sleep: has date_from",           "date_from" in _sv16)
check("contract sleep: has date_to",             "date_to" in _sv16)
check("contract sleep: rows is list",            isinstance(_sv16["rows"], list))
check("contract sleep: row has date",            len(_sv16["rows"]) > 0 and "date" in _sv16["rows"][0])

# ── sleep_recovery ────────────────────────────────────────────────────────────
_sr_spec16 = importlib.util.spec_from_file_location(
    "sleep_recovery_dash16", _ROOT / "dashboards" / "sleep_recovery_context_dash.py"
)
_sr_mod16 = importlib.util.module_from_spec(_sr_spec16)
_sr_spec16.loader.exec_module(_sr_mod16)

_srvc16 = _sr_mod16.build(_TEST_DATE, _TEST_DATE, _s16)
check("contract sleep_recovery: is dict",        isinstance(_srvc16, dict))
check("contract sleep_recovery: has date_from",  "date_from" in _srvc16)
check("contract sleep_recovery: has date_to",    "date_to" in _srvc16)
check("contract sleep_recovery: has daily",      "daily" in _srvc16)
check("contract sleep_recovery: daily has dates","dates" in _srvc16["daily"])
check("contract sleep_recovery: has intraday",   "intraday" in _srvc16)

# ── explorer ──────────────────────────────────────────────────────────────────
_ex_spec16 = importlib.util.spec_from_file_location(
    "explorer_dash16", _ROOT / "dashboards" / "explorer_garmin-context_html_dash.py"
)
_ex_mod16 = importlib.util.module_from_spec(_ex_spec16)
_ex_spec16.loader.exec_module(_ex_mod16)

_ev16 = _ex_mod16.build(_TEST_DATE, _TEST_DATE, _s16)
check("contract explorer: is dict",              isinstance(_ev16, dict))
check("contract explorer: has daily",            "daily" in _ev16)
check("contract explorer: daily has dates",      "dates" in _ev16["daily"])
check("contract explorer: daily has field_options","field_options" in _ev16["daily"])
check("contract explorer: field_options is list", isinstance(_ev16["daily"]["field_options"], list))
check("contract explorer: has intraday",         "intraday" in _ev16)

# v1.7.6.6, P1.5: the text fields of the "alerts" section are not offered in the daily dropdowns, the count is
_ALERT_TEXTS16 = ("breathing_disruption", "acwr_status", "body_battery_level",
                  "body_battery_level_end_of_day", "stress_qualifier")
_fo16 = [o["field"] for o in _ev16["daily"]["field_options"]]
check("contract explorer: the five text fields of the alerts section are not in the field options",
      not any(f in _fo16 for f in _ALERT_TEXTS16))
check("contract explorer: the alert count (a number) is in the field options", "hr_alert_count" in _fo16)
check("contract explorer: the exclusion set of the Explorer holds the five text fields",
      all(f in _ex_mod16._EXCLUDE_FROM_DAILY for f in _ALERT_TEXTS16))

# ── v1.7.8.1: the intraday day view and the diary in the Explorer and the Sleep dashboard ──────────────
from datetime import datetime as _dt16

check("explorer diary: without a base_dir in the settings there is no diary key", "diary" not in _ev16)
check("explorer day view: the intraday of the day is in the result", _TEST_DATE in _ev16["intraday"])
check("explorer day view: the four series are there",
      set(_ev16["intraday"][_TEST_DATE]) == {"heart_rate", "stress", "body_battery", "respiration"})
check("sleep diary: without a base_dir in the settings there is no diary key", "diary" not in _slp)

from diary import diary_writer as _dw16
_PILL16 = [{"label": "Anzahl", "type": "number", "unit": "Stück"}]
_NOTE16 = "Kopfschmerz am Morgen </script><b>x</b>"
check("(setup) a diary field in the archive folder of the test", _dw16.create_user_field(_TMPDIR, "Schmerztablette", _PILL16, True)["status"] == "written")
check("(setup) a diary day with a note and an entry",
      _dw16.save_day(_TMPDIR, _TEST_DATE, _NOTE16, {"U0001": [{"time": "07:15", "values": {"Anzahl": 2}}]},
                     now=_dt16.fromisoformat(_TEST_DATE + "T09:00:00"))["status"] == "written")
_s16d = dict(_s16, base_dir=str(_TMPDIR))

_evd16 = _ex_mod16.build(_TEST_DATE, _TEST_DATE, _s16d)
check("explorer diary: with a base_dir the diary is in the result", "diary" in _evd16)
check("explorer diary: the day has note and entry",
      _evd16["diary"]["days"][_TEST_DATE]["note"] == _NOTE16
      and _evd16["diary"]["days"][_TEST_DATE]["entries"] == [{"time": "07:15", "name": "Schmerztablette", "text": "Anzahl: 2 Stück"}])
check("explorer diary: the presence rows are the note and the field",
      [r["name"] for r in _evd16["diary"]["rows"]] == ["Note", "Schmerztablette"])
check("explorer diary: nothing unreadable", _evd16["diary"]["damaged"] == 0 and _evd16["diary"]["unsupported"] == 0)
check("explorer diary: the broker never hands the history on", "history" not in json.dumps(_evd16["diary"]))
check("explorer diary: the daily part of the result is the same with and without the diary", _evd16["daily"] == _ev16["daily"])
check("explorer diary: an empty base_dir gives no diary", "diary" not in _ex_mod16.build(_TEST_DATE, _TEST_DATE, dict(_s16, base_dir="")))
check("explorer diary: a range without a diary day gives no diary key", "diary" not in _ex_mod16.build("2026-02-01", "2026-02-02", _s16d))

_slpd = _sleep_mod.build(_TEST_DATE, _TEST_DATE, dict(_s16, base_dir=str(_TMPDIR)))
check("sleep diary: with a base_dir the diary is in the result", "diary" in _slpd and _TEST_DATE in _slpd["diary"]["days"])
check("sleep diary: the sleep part of the result is the same with and without the diary",
      {k: v for k, v in _slpd.items() if k != "diary"} == _sleep_mod.build(_TEST_DATE, _TEST_DATE, _s16))

_out_exd = _TMPDIR / "test_explorer_diary.html"
plotter_complex_slp.render(_evd16, _out_exd, {})
_exd_html = _out_exd.read_text(encoding="utf-8")
check("explorer html: the day view is there (dropdown and chart of the explorer prefix)",
      "explorer-intraday-select" in _exd_html and "explorer-intraday-chart" in _exd_html and "explorerUpdateIntraday" in _exd_html)
check("explorer html: the diary box and the presence strip are there",
      'id="explorer-diary"' in _exd_html and 'id="explorer-diary-strip"' in _exd_html)
check("explorer html: the note stands in the page, but never as raw HTML or as a closing script tag",
      "Kopfschmerz am Morgen" in _exd_html and "</script><b>x</b>" not in _exd_html and "\\u003c/script\\u003e" in _exd_html)
check("explorer html: the entry text stands in the page", "Anzahl: 2 Stück" in _exd_html or "Anzahl: 2 St\\u00fcck" in _exd_html)

_out_exn = _TMPDIR / "test_explorer_nodiary.html"
plotter_complex_slp.render(_ev16, _out_exn, {})
_exn_html = _out_exn.read_text(encoding="utf-8")
check("explorer html without a diary: the day view is there, the diary box and the strip are not",
      "explorer-intraday-select" in _exn_html and 'id="explorer-diary' not in _exn_html)

_out_slpd = _TMPDIR / "test_sleep_diary.html"
plotter_complex_slp.render(_slpd, _out_slpd, {})
_slpd_html = _out_slpd.read_text(encoding="utf-8")
check("sleep html with a diary: the diary box is there and the sleep ids are unchanged",
      'id="sleep-diary"' in _slpd_html and "sleep-explorer" in _slpd_html and "sleepUpdateIntraday" in _slpd_html)
check("sleep html with a diary: the note never ends the script", "</script><b>x</b>" not in _slpd_html)
check("sleep html without a diary: no diary box", 'id="sleep-diary"' not in _slp_html)

# ══════════════════════════════════════════════════════════════════════════════
#  17. dash_encryptor — encrypt_html()
# ══════════════════════════════════════════════════════════════════════════════

section("17. dash_encryptor — encrypt_html()")

import importlib.util as _enc_ilu
_enc_spec = _enc_ilu.spec_from_file_location(
    "dash_encryptor", _ROOT / "layouts" / "dash_encryptor.py"
)
_enc_mod = _enc_ilu.module_from_spec(_enc_spec)
_enc_spec.loader.exec_module(_enc_mod)

_sample_html = "<html><body><h1>Test Dashboard</h1></body></html>"
_enc_result  = _enc_mod.encrypt_html(_sample_html, "testpassword123")

check("encrypt_html returns str",               isinstance(_enc_result, str))
check("output contains DOCTYPE",                "<!DOCTYPE html>" in _enc_result)
check("output contains GLA_META",              "GLA_META" in _enc_result)
check("output contains glaDecrypt function",   "glaDecrypt" in _enc_result)
check("output contains AES-GCM",               "AES-GCM" in _enc_result)
check("output contains PBKDF2",                "PBKDF2" in _enc_result)
check("output does not contain plaintext",     _sample_html not in _enc_result)
check("output is longer than input",           len(_enc_result) > len(_sample_html))

# Theme colors are keyword-only, threaded through into the lock-screen CSS
# (v1.7.2.2 — used to be hardcoded to the old fixed Violet-Legacy palette)
_enc_themed = _enc_mod.encrypt_html(
    _sample_html, "testpassword123", bg="#001122", accent="#ff8800")
check("custom bg color appears in output",     "#001122" in _enc_themed)
check("custom accent color appears in output", "#ff8800" in _enc_themed)
check("default call still uses old palette",   "#12101f" in _enc_result)

# ValueError on empty input
try:
    _enc_mod.encrypt_html("", "password")
    check("empty html raises ValueError",      False)
except ValueError:
    check("empty html raises ValueError",      True)

# ValueError on empty password
try:
    _enc_mod.encrypt_html(_sample_html, "")
    check("empty password raises ValueError",  False)
except ValueError:
    check("empty password raises ValueError",  True)


# ══════════════════════════════════════════════════════════════════════════════
#  18. heatmap_garmin specialist — build() + complex plotter
# ══════════════════════════════════════════════════════════════════════════════

section("18. heatmap_garmin specialist — build() + complex plotter")

_hm_spec = importlib.util.spec_from_file_location(
    "heatmap_dash",
    _ROOT / "dashboards" / "heatmap_garmin_html_dash.py"
)
_hm_mod = importlib.util.module_from_spec(_hm_spec)
_hm_spec.loader.exec_module(_hm_mod)

check("heatmap META present",                    hasattr(_hm_mod, "META"))
check("heatmap META has html_complex",           "html_complex" in _hm_mod.META["formats"])

_hmdata = _hm_mod.build(_TEST_DATE, _TEST_DATE, {})
check("heatmap build returns dict",              isinstance(_hmdata, dict))
check("heatmap layout == heatmap",               _hmdata.get("layout") == "heatmap")
check("heatmap has metrics key",                 "metrics" in _hmdata)

_hm_metrics = _hmdata["metrics"]
for _hm_key in ("heart_rate", "steps", "stress", "body_battery", "spo2", "respiration"):
    check(f"heatmap metrics has {_hm_key}",       _hm_key in _hm_metrics)
    check(f"heatmap {_hm_key} has dates",         "dates" in _hm_metrics[_hm_key])
    check(f"heatmap {_hm_key} has 24 hours",      len(_hm_metrics[_hm_key].get("hours", [])) == 24)
    check(f"heatmap {_hm_key} matrix row len 24", len(_hm_metrics[_hm_key]["matrix"][0]) == 24)

# steps aggregation: sum per hour bin — fixture has steps=120@08:00, steps=450@09:00
_steps_row = _hm_metrics["steps"]["matrix"][0]
check("heatmap steps: hour 8 == 120.0",           _steps_row[8] == 120.0)
check("heatmap steps: hour 9 == 450.0",           _steps_row[9] == 450.0)
check("heatmap steps: hour with no data is None", _steps_row[0] is None)

# spo2 / respiration aggregation: mean per hour bin — one fixture value per
# hour, so mean == that value
_spo2_row = _hm_metrics["spo2"]["matrix"][0]
check("heatmap spo2: hour 8 == 97.0",             _spo2_row[8] == 97.0)

_resp_row = _hm_metrics["respiration"]["matrix"][0]
check("heatmap respiration: hour 8 == 14.5",      _resp_row[8] == 14.5)

# Complex plotter render
_out_hm_html = _TMPDIR / "test_heatmap.html"
plotter_complex.render(_hmdata, _out_hm_html, {})
check("heatmap render creates file",             _out_hm_html.exists())

_hm_html = _out_hm_html.read_text(encoding="utf-8")
check("heatmap html not empty",                  _out_hm_html.stat().st_size > 0)
check("heatmap html has DOCTYPE",                "<!DOCTYPE html>" in _hm_html)
check("heatmap html has 6 tab buttons",          _hm_html.count("tab-btn") >= 6)
check("heatmap html has heatmap trace type",     "'heatmap'" in _hm_html)
check("heatmap html has all 6 chart containers", all(f'id="chart-{k}"' in _hm_html
                                                       for k in ("heart_rate", "steps", "stress", "body_battery", "spo2", "respiration")))

# render without metrics key raises ValueError
try:
    plotter_complex.render({"layout": "heatmap", "title": "x"}, _TMPDIR / "empty_hm.html", {})
    check("heatmap render missing metrics raises ValueError", False)
except ValueError:
    check("heatmap render missing metrics raises ValueError", True)


# ══════════════════════════════════════════════════════════════════════════════
#  19. custom_dash_builder — ad-hoc specialist + dash_runner.build()
# ══════════════════════════════════════════════════════════════════════════════

section("19. custom_dash_builder — ad-hoc specialist + dash_runner.build()")

import custom_dash_builder

_available = custom_dash_builder.list_available_fields()
check("list_available_fields returns garmin list",    isinstance(_available["garmin"], list))
check("list_available_fields returns context list",   isinstance(_available["context"], list))
check("list_available_fields excludes sleep phases",  "sleep_deep_pct" not in _available["garmin"])
check("list_available_fields excludes series fields",
      not any(f.endswith("_series") for f in _available["garmin"]))
check("list_available_fields includes hrv_last_night", "hrv_last_night" in _available["garmin"])
check("list_available_fields excludes the five text fields of the alerts section (v1.7.6.6)",
      not any(f in _available["garmin"] for f in ("breathing_disruption", "acwr_status", "body_battery_level",
                                                   "body_battery_level_end_of_day", "stress_qualifier")))
check("list_available_fields includes the alert count, a number (v1.7.6.6)", "hr_alert_count" in _available["garmin"])
check("list_available_fields: the Custom Dashboard and the Explorer exclude the same fields (the two sets are copies of each other)",
      custom_dash_builder._EXCLUDE_FROM_DAILY == _ex_mod16._EXCLUDE_FROM_DAILY)
check("list_available_fields includes temperature_max","temperature_max" in _available["context"])

_custom_mod = custom_dash_builder.build_ad_hoc_specialist(
    name="Test Custom Dashboard",
    description="2 field(s) selected",
    garmin_fields=["hrv_last_night"],
    context_fields=["temperature_max"],
)

check("ad-hoc module has META",                 hasattr(_custom_mod, "META"))
check("ad-hoc module META has html_mobile",     "html_mobile" in _custom_mod.META["formats"])
check("ad-hoc module META has excel",           "excel" in _custom_mod.META["formats"])
check("ad-hoc module has build",                callable(_custom_mod.build))
check("ad-hoc module has __name__",             hasattr(_custom_mod, "__name__"))

_custom_data = _custom_mod.build(_TEST_DATE, _TEST_DATE, {})
check("ad-hoc build returns dict",              isinstance(_custom_data, dict))
check("ad-hoc build has fields",                "fields" in _custom_data)
check("ad-hoc build has 2 fields",              len(_custom_data["fields"]) == 2)

_ah_hrv = next((f for f in _custom_data["fields"] if f["field"] == "hrv_last_night"), None)
check("ad-hoc hrv present",                     _ah_hrv is not None)
check("ad-hoc hrv has days",                    "days" in _ah_hrv)
check("ad-hoc hrv day value correct",           _ah_hrv["days"][0]["value"] == 62.0)

_ah_temp = next((f for f in _custom_data["fields"] if f["field"] == "temperature_max"), None)
check("ad-hoc temperature present",             _ah_temp is not None)
check("ad-hoc temperature group is weather",    _ah_temp.get("group") == "weather")

# Integration: dash_runner.build() must accept the ad-hoc module unchanged —
# no file on disk, no spec_from_file_location, contract-only (.META/.build/.__name__)
import dash_runner

_out_custom_dir = _TMPDIR / "custom_dash_out"
_out_custom_dir.mkdir()

_custom_results = dash_runner.build(
    selections=[(_custom_mod, "html_mobile"), (_custom_mod, "excel")],
    date_from=_TEST_DATE,
    date_to=_TEST_DATE,
    settings={},
    output_dir=_out_custom_dir,
)
check("dash_runner.build accepts ad-hoc module",   isinstance(_custom_results, list))
check("dash_runner.build result count == 2",       len(_custom_results) == 2)
check("dash_runner.build html_mobile success",
      any(r["success"] and r["format"] == "html_mobile" for r in _custom_results))
check("dash_runner.build excel success",
      any(r["success"] and r["format"] == "excel" for r in _custom_results))

_html_result = next(r for r in _custom_results if r["format"] == "html_mobile")
check("ad-hoc html file exists",                _html_result["file"].exists())
_excel_result = next(r for r in _custom_results if r["format"] == "excel")
check("ad-hoc excel file exists",               _excel_result["file"].exists())


# ══════════════════════════════════════════════════════════════════════════════
#  20. garmin_dashboard_presets — save/load/delete round-trip
# ══════════════════════════════════════════════════════════════════════════════

section("20. garmin_dashboard_presets — save/load/delete round-trip")

sys.path.insert(0, str(_ROOT / "app"))
import garmin_dashboard_presets as presets_mod
from unittest.mock import patch

_presets_file = _TMPDIR / ".garmin_dashboard_presets_test.json"

with patch.object(presets_mod, "PRESETS_FILE", _presets_file):
    check("load_presets: empty when file missing",  presets_mod.load_presets() == {})

    _preset = {
        "garmin_fields":  ["hrv_last_night"],
        "context_fields": ["temperature_max"],
        "date_mode":      "relative",
        "days_back":      30,
        "formats":        ["html_mobile", "excel"],
    }
    presets_mod.save_preset("My Preset", _preset)
    _loaded = presets_mod.load_presets()
    check("save_preset: preset present after save",  "My Preset" in _loaded)
    check("save_preset: fields roundtrip correctly",
          _loaded["My Preset"]["garmin_fields"] == ["hrv_last_night"])

    presets_mod.save_preset("Second Preset", {
        "garmin_fields": [], "context_fields": [],
        "date_mode": "fixed", "date_from": "2026-01-01",
        "date_to": "2026-01-31", "formats": ["excel"],
    })
    check("save_preset: two presets present",        len(presets_mod.load_presets()) == 2)

    presets_mod.delete_preset("My Preset")
    _after_delete = presets_mod.load_presets()
    check("delete_preset: preset removed",           "My Preset" not in _after_delete)
    check("delete_preset: other preset unaffected",  "Second Preset" in _after_delete)

    presets_mod.delete_preset("Nonexistent Preset")
    check("delete_preset: no-op on missing preset (no crash)", True)


# ══════════════════════════════════════════════════════════════════════════════
#  Section 21 — garmin_mobile_landing: escaping of status data in index.html
# ══════════════════════════════════════════════════════════════════════════════
section("21. garmin_mobile_landing — _render_html() escaping")

import re as _re21
import garmin_mobile_landing as _landing

_HOSTILE = "</script><img src=x onerror=alert(1)>"
_status_ok = {
    "generated": "2026-03-01 12:00", "failed": 0, "recheck": 0, "missing": 0,
    "range": "—", "coverage": "—", "last_api": "—", "last_bulk": "—",
    "integrity": "", "device_table": [{"name": "Forerunner", "days_high": 1}],
    "total_high": 1, "total_standard": 0, "total_all": 1,
}
_status_bad = dict(_status_ok)
_status_bad["integrity"]    = _HOSTILE
_status_bad["device_table"] = [{"name": _HOSTILE, "days_high": 1}]

_html_ok  = _landing._render_html(_status_ok)
_html_bad = _landing._render_html(_status_bad)

check("render: hostile value does not appear raw in HTML",
      "<img src=x" not in _html_bad)
check("render: hostile value adds no extra </script> tag",
      _html_bad.count("</script>") == _html_ok.count("</script>"))
check("render: '<' is written as \\u003c inside the status JSON",
      "\\u003c/script>" in _html_bad)

_m21 = _re21.search(r"window\.__GLA_STATUS__ = (.*?);\n</script>", _html_bad, _re21.DOTALL)
_parsed21 = json.loads(_m21.group(1)) if _m21 else {}
check("render: status JSON still parses and round-trips the original text",
      _parsed21.get("integrity") == _HOSTILE
      and _parsed21.get("device_table", [{}])[0].get("name") == _HOSTILE)
check("render: device name is HTML-escaped by the page script (esc(row.name))",
      "esc(row.name" in _html_bad)


# ══════════════════════════════════════════════════════════════════════════════
#  Section 22 — garmin_mobile_landing.write_index_html(): the file it writes (Block 8 (a), step 5).
#  The first part holds for the module before and after it writes through atomic_io (bytes, names, results).
# ══════════════════════════════════════════════════════════════════════════════
section("22. garmin_mobile_landing — write_index_html() writes index.html")
import os as _os22
from datetime import datetime as _dt22
from unittest.mock import patch as _patch22

_B22 = _TMPDIR / "landing22"
(_B22 / "garmin_data" / "log").mkdir(parents=True)
(_B22 / "garmin_data" / "log" / "quality_log.json").write_text(json.dumps({"days": [
    {"date": "2025-05-10", "quality": "high", "write": True, "source": "api", "recheck": False, "attempts": 0,
     "last_checked": "2025-05-11", "device_id": "1", "device_name": "Forerunner ä€"}]}), encoding="utf-8")
_idx22 = _B22 / "dashboards" / "index.html"


class _Fixed22(_dt22):
    @classmethod
    def now(cls, tz=None):
        return _dt22(2026, 11, 24, 12, 0)


_seen22 = []
_real_render22 = _landing._render_html


def _spy_render22(*args, **kwargs):
    out = _real_render22(*args, **kwargs)
    _seen22.append(out)
    return out


_names22 = []
_real_replace22 = _os22.replace


def _spy_replace22(src, dst):
    _names22.append((Path(src).name, Path(dst).name))
    return _real_replace22(src, dst)


with _patch22.object(_landing, "datetime", _Fixed22), _patch22.object(_landing, "_render_html", _spy_render22), \
        _patch22("os.replace", _spy_replace22):
    _ok22 = _landing.write_index_html(_B22)
_ref22 = _B22 / "reference_index.html"
_ref22.write_text(_seen22[0], encoding="utf-8")
check("22 write_index_html: True, index.html in dashboards/; its bytes are those of the former write_text of the "
      "rendered page (umlauts, euro sign, line ends of the system)",
      _ok22 is True and _idx22.is_file() and _idx22.read_bytes() == _ref22.read_bytes())
check("22 write_index_html: the page goes through index.html.tmp, as before", _names22 == [("index.html.tmp", "index.html")])
check("22 write_index_html: no .tmp is left behind after a success", not list((_B22 / "dashboards").glob("*.tmp")))

_before22 = _idx22.read_bytes()
with _patch22.object(_landing, "datetime", _Fixed22), _patch22("os.replace", side_effect=OSError("locked")):
    _ok22 = _landing.write_index_html(_B22)
check("22 write_index_html: a failing swap is False (nothing raised) and the page that was there stays byte for byte the same",
      _ok22 is False and _idx22.read_bytes() == _before22)

_calls22 = []


def _locked22(src, dst):
    _calls22.append(1)
    raise PermissionError("locked")


with _patch22.object(_landing, "datetime", _Fixed22), _patch22("os.replace", _locked22):
    _ok22 = _landing.write_index_html(_B22)
check("22 write_index_html: a locked page is not tried again (it is made again at every start): one try, False, page unchanged",
      _ok22 is False and len(_calls22) == 1 and _idx22.read_bytes() == _before22)

# The second part is what atomic_io adds: the .tmp is removed on a failure (it stayed before), no fsync.
check("22 write_index_html: no .tmp is left behind after the failing swaps (it stayed behind before)",
      not list((_B22 / "dashboards").glob("*.tmp")))
_fsyncs22 = []
with _patch22.object(_landing, "datetime", _Fixed22), _patch22("os.fsync", lambda fd: _fsyncs22.append(fd)):
    _ok22 = _landing.write_index_html(_B22)
check("22 write_index_html: the page is not fsynced (a derived file, made again at every start)", _ok22 is True and _fsyncs22 == [])
import ast as _ast22
_tree22 = _ast22.parse(Path(_landing.__file__).read_text(encoding="utf-8"))
_own22 = [(getattr(n.func.value, "id", "?"), n.func.attr) for n in _ast22.walk(_tree22)
          if isinstance(n, _ast22.Call) and isinstance(n.func, _ast22.Attribute)
          and ((n.func.attr in ("replace", "fsync", "rename") and isinstance(n.func.value, _ast22.Name)
                and (n.func.value.id == "os" or "tmp" in n.func.value.id)))]
check("22 the module has no os.replace / os.fsync / os.rename and no .replace() of a tmp file of its own (it writes through atomic_io)",
      _own22 == [])


# ══════════════════════════════════════════════════════════════════════════════
#  Cleanup + summary
# ══════════════════════════════════════════════════════════════════════════════

shutil.rmtree(_TMPDIR, ignore_errors=True)

summary()
