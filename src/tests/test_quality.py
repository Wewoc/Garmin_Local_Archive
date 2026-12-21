#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_quality.py — garmin_quality

Run from the project folder:
    python tests/test_quality.py

Part of the per-module split of the former test_local.py (v1.7.4.0.2);
shared setup and helpers live in gla_testenv.py.
"""

import importlib
import json
import sys
import threading
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

from gla_testenv import cfg, _TMPDIR, _isolated_log_env, _put_log  # sets up the environment; must precede garmin_* imports
from support import check, section, summary

# ══════════════════════════════════════════════════════════════════════════════
#  4. garmin_quality
# ══════════════════════════════════════════════════════════════════════════════
section("4. garmin_quality")
import garmin_quality as quality

# assess_quality
raw_high   = {"date": "2024-01-01", "heart_rates": {"heartRateValues": [[0, 60]]}}
raw_medium = {"date": "2022-01-01", "stats": {"totalSteps": 7000},
              "sleep": {"dailySleepDTO": {"sleepTimeSeconds": 25200}}, "user_summary": {}}
raw_low    = {"date": "2020-01-01", "stats": {"x": 1}, "user_summary": {}}
raw_failed = {"date": "2019-01-01"}

check("assess: high",     quality.assess_quality(raw_high)   == "high")
check("assess: standard", quality.assess_quality(raw_medium) == "standard")
check("assess: standard (stats-only)", quality.assess_quality(raw_low) == "standard")
check("assess: failed",   quality.assess_quality(raw_failed) == "failed")

raw_standard_steps = {"date": "2023-01-01", "stats": {"totalSteps": 5000}, "user_summary": {}}
check("assess: steps-only → standard", quality.assess_quality(raw_standard_steps) == "standard")

# _upsert_quality + write field
cfg.LOG_DIR.mkdir(parents=True, exist_ok=True)
data = {"first_day": None, "devices": [], "days": []}

quality._upsert_quality(data, date(2024, 3, 15), "high", "Quality: high", written=True)
check("upsert high: write=True",    data["days"][0]["write"] == True)
check("upsert high: recheck=False", data["days"][0]["recheck"] == False)
check("upsert high: attempts=0",    data["days"][0]["attempts"] == 0)
check("upsert high: source=legacy", data["days"][0]["source"] == "legacy")

quality._upsert_quality(data, date(2024, 3, 16), "standard", "Quality: standard", written=True, source="api")
check("upsert standard: recheck=False", data["days"][1]["recheck"] == False)
check("upsert standard: attempts=0",    data["days"][1]["attempts"] == 0)
check("upsert standard: source=api",    data["days"][1]["source"] == "api")

quality._upsert_quality(data, date(2024, 3, 17), "failed", "API error", written=False)
check("upsert failed: write=False", data["days"][2]["write"] == False)
check("upsert failed: recheck=True",data["days"][2]["recheck"] == True)

quality._upsert_quality(data, date(2024, 3, 17), "failed", "retry", written=False)
check("upsert update: attempts++",  data["days"][2]["attempts"] == 2)

quality._upsert_quality(data, date(2024, 3, 18), "standard", "Quality: standard")
check("upsert standard: write=None",    data["days"][3]["write"] is None)
check("upsert standard: recheck=False", data["days"][3]["recheck"] == False)

# standard — recheck stays False (no prev_high, day is old)
d_standard = date(2024, 3, 19)
quality._upsert_quality(data, d_standard, "standard", "still standard", written=True)
check("low max attempts: recheck disabled", data["days"][4]["recheck"] == False)
check("low max attempts: attempts = 3",     data["days"][4]["attempts"] == 0)

# save + load round-trip
data["first_day"] = "2024-01-01"
quality._save_quality_log(data)
check("save: file created",         cfg.QUALITY_LOG_FILE.exists())
data2 = quality._load_quality_log()
check("load: first_day preserved",  data2["first_day"] == "2024-01-01")
check("load: entries preserved",    len(data2["days"]) >= 5)
check("load: write field intact",   data2["days"][0]["write"] == True)

# Migration: write=null for old entries
data_nowrite = {"first_day": "2024-01-01", "devices": [], "days": [
    {"date": "2023-07-01", "quality": "high", "reason": "old",
     "recheck": False, "attempts": 0, "last_checked": "2023-07-01", "last_attempt": None}
]}
quality._save_quality_log(data_nowrite)
data_nw = quality._load_quality_log()
check("migration: write=null added", data_nw["days"][0].get("write") is None)

# Migration: source=legacy for old entries
# Datensatz direkt in Datei schreiben (kein _save → kein _checksum) damit
# _load_quality_log() den Checksum-Check überspringt und die Migration sauber läuft.
import json as _json
_nosource_data = {"first_day": "2024-01-01", "devices": [], "days": [
    {"date": "2023-08-01", "quality": "high", "reason": "old", "write": True,
     "recheck": False, "attempts": 0, "last_checked": "2023-08-01", "last_attempt": None}
]}
cfg.QUALITY_LOG_FILE.write_text(_json.dumps(_nosource_data, indent=2), encoding="utf-8")
data_ns = quality._load_quality_log()
check("migration: source=legacy added", data_ns["days"][0].get("source") == "legacy")

# QUALITY_LOCK — exists and blocks concurrent access
check("QUALITY_LOCK: exists",         hasattr(quality, "QUALITY_LOCK"))
check("QUALITY_LOCK: is Lock",        isinstance(quality.QUALITY_LOCK, type(threading.Lock())))

_lock_held_during = []
def _lock_tester():
    acquired = quality.QUALITY_LOCK.acquire(blocking=False)
    _lock_held_during.append(acquired)
    if acquired:
        quality.QUALITY_LOCK.release()

with quality.QUALITY_LOCK:
    t = threading.Thread(target=_lock_tester)
    t.start(); t.join()
check("QUALITY_LOCK: blocks second thread", _lock_held_during == [False])

# assess_quality_fields
raw_fields_high = {
    "date": "2024-01-01",
    "heart_rates":  {"heartRateValues": [[0, 60]], "restingHeartRate": 55},
    "stress":       {"stressValuesArray": [[0, 30]], "bodyBatteryValuesArray": [[0, 0, 80]]},
    "sleep":        {"sleepLevels": [{"level": "deep"}],
                    "dailySleepDTO": {"sleepTimeSeconds": 28800}},
    "activities":   [{"activityName": "Run"}],
    "steps":        [{"startGMT": "2024-01-01T08:00:00", "steps": 100}],
    "respiration":  {"respirationValuesArray": [[0, 15]]},
}
f_high = quality.assess_quality_fields(raw_fields_high)
check("fields high: heart_rates=high",  f_high.get("heart_rates") == "high")
check("fields high: stress=high",       f_high.get("stress") == "high")
check("fields high: sleep=high",        f_high.get("sleep") == "high")
check("fields high: body_battery=high", f_high.get("body_battery") == "high")
check("fields high: activities=high",   f_high.get("activities") == "high")
check("fields high: steps=high",        f_high.get("steps") == "high")
check("fields high: respiration=high",  f_high.get("respiration") == "high")

raw_fields_medium = {
    "date": "2022-01-01",
    "heart_rates":        {"restingHeartRate": 55},
    "sleep":              {"dailySleepDTO": {"sleepTimeSeconds": 25200}},
    "training_readiness": {"score": 72},
    "training_status":    {"latestTrainingStatus": "productive"},
    "race_predictions":   {"marathon": 14400},
    "max_metrics":        {"vo2MaxPreciseValue": 52.3},
    "user_summary":       {"totalSteps": 8000},
}
f_med = quality.assess_quality_fields(raw_fields_medium)
check("fields medium: heart_rates=medium",        f_med.get("heart_rates") == "medium")
check("fields medium: sleep=medium",              f_med.get("sleep") == "medium")
check("fields medium: training_readiness=medium", f_med.get("training_readiness") == "medium")
check("fields medium: training_status=medium",    f_med.get("training_status") == "medium")
check("fields medium: stats=medium",              f_med.get("stats") == "medium")
check("fields medium: max_metrics=medium",        f_med.get("max_metrics") == "medium")
# raw_fields_medium carries user_summary.totalSteps (daily aggregate, no
# intraday array) — same signal the stats-block already reuses via has_steps.
check("fields medium: steps=medium",              f_med.get("steps") == "medium")

raw_fields_failed = {"date": "2019-01-01"}
f_fail = quality.assess_quality_fields(raw_fields_failed)
check("fields failed: heart_rates=failed",        f_fail.get("heart_rates") == "failed")
check("fields failed: stress=failed",             f_fail.get("stress") == "failed")
check("fields failed: activities=failed",         f_fail.get("activities") == "failed")

# F8 — malformed intraday arrays (flat list instead of [ts,val] pairs) —
# array present but not parseable → falls through instead of "high",
# field_downgrades recorded with a short reason.
raw_fields_malformed = {
    "date": "2026-07-27",
    "heart_rates": {"heartRateValues": [60, 62, 58], "restingHeartRate": 55},
    "stress":      {"stressValuesArray": [30, 32], "averageStressLevel": 28,
                    "bodyBatteryValuesArray": [80, 82]},
    "spo2":        {"spO2HourlyAverages": [97, 98], "averageSpO2": 96},
    "respiration": {"respirationValuesArray": [14, 15], "avgWakingRespirationValue": 13},
}
f_mal = quality.assess_quality_fields(raw_fields_malformed)
check("f8: heart_rates falls to medium",   f_mal.get("heart_rates") == "medium")
check("f8: stress falls to medium",        f_mal.get("stress") == "medium")
check("f8: spo2 falls to medium",          f_mal.get("spo2") == "medium")
check("f8: respiration falls to medium",   f_mal.get("respiration") == "medium")
check("f8: body_battery falls to failed",  f_mal.get("body_battery") == "failed")
check("f8: downgrade reasons recorded",    len(f_mal.get("_downgrade_reasons", {})) == 5)

# Good case unaffected — real [ts,val] pairs still reach "high", no downgrade marker
f8_good = quality.assess_quality_fields(raw_fields_high)
check("f8: good case still high",          f8_good.get("heart_rates") == "high")
check("f8: good case no downgrade marker", "_downgrade_reasons" not in f8_good)

# v1.7.1.13, Issue #6 — body_battery quality label with the real 4-element
# [ts, status, value, extra] shape from stress.bodyBatteryValuesArray
# (GitHub Issue #6, reporter Gene-Howard, confirmed 2026-09-05). Before the
# _parse_list_values dict_key fix this fell through to "failed" on every
# archived day — the status string at index 1 is not numeric, so the
# parseability check always failed despite valid data being present.
raw_bb_real_shape = {
    "date": "2026-09-05",
    "stress": {
        "bodyBatteryValuesArray": [
            [1788580800000, "MEASURED", 28, 3.0],
            [1788581100000, "MEASURED", 30, 3.0],
        ],
    },
}
f_bb_fixed = quality.assess_quality_fields(raw_bb_real_shape)
check("issue6: body_battery 4-element triplet → high (was: failed)",
      f_bb_fixed.get("body_battery") == "high")
check("issue6: body_battery — no downgrade marker on valid triplet data",
      "body_battery" not in f_bb_fixed.get("_downgrade_reasons", {}))

# Sparse 2-element [ts, val] entries with dict_key=2 (too short for index 2)
# — must be skipped per-item, not raise IndexError, and must not silently
# produce a wrong "high" from garbage. Placed under stress.bodyBatteryValuesArray
# artificially here to isolate the dict_key=2/short-tuple path in assess_
# quality_fields() specifically; the real 2-element shape from Issue #6
# (body_battery[0].bodyBatteryValuesArray) is a separate, pre-existing,
# deliberately-not-fixed path (F8 CHANGELOG note) not exercised by this test.
raw_bb_short_tuples = {
    "date": "2026-09-05",
    "stress": {
        "bodyBatteryValuesArray": [[1788580800000, 28], [1788603300000, 60]],
    },
}
f_bb_short = quality.assess_quality_fields(raw_bb_short_tuples)
check("issue6: dict_key=2 on 2-element tuples → no crash, correctly not parseable",
      f_bb_short.get("body_battery") in ("low", "failed"))

# field_downgrades — stored only when a downgrade actually occurred
data_f8 = {"first_day": None, "devices": [], "days": []}
quality._upsert_quality(data_f8, date(2026, 7, 27), "standard", "Quality: standard",
                        written=True, source="api", fields=f_mal)
check("f8: field_downgrades stored on new entry",
      len(data_f8["days"][0].get("field_downgrades", {})) == 5)
check("f8: fields dict clean, no leaked internal key",
      "_downgrade_reasons" not in data_f8["days"][0]["fields"])

# Re-assessment with clean data removes the stale marker
quality._upsert_quality(data_f8, date(2026, 7, 27), "standard", "Quality: standard",
                        written=True, source="api", fields=f8_good)
check("f8: stale field_downgrades removed on clean re-assessment",
      "field_downgrades" not in data_f8["days"][0])
check("fields failed: steps=failed",              f_fail.get("steps") == "failed")

# _upsert_quality with fields parameter
data_f = {"first_day": None, "devices": [], "days": []}
quality._upsert_quality(data_f, date(2024, 5, 1), "high", "Quality: high",
                        written=True, source="api", fields=f_high)
check("upsert fields: stored on new entry",   data_f["days"][0].get("fields") == f_high)
quality._upsert_quality(data_f, date(2024, 5, 1), "high", "Quality: high",
                        written=True, source="api", fields=f_med)
check("upsert fields: updated on existing",   data_f["days"][0].get("fields") == f_med)
quality._upsert_quality(data_f, date(2024, 5, 2), "medium", "Quality: medium",
                        written=True, source="api")
check("upsert fields: None → no fields key",  "fields" not in data_f["days"][1])

# _upsert_quality with backfilled_fields parameter
data_bf = {"first_day": None, "devices": [], "days": []}
quality._upsert_quality(data_bf, date(2024, 5, 3), "high", "Quality: high",
                        written=True, source="api", backfilled_fields={"steps": "2026-07-01"})
check("upsert backfilled_fields: stored on new entry",
      data_bf["days"][0].get("backfilled_fields") == {"steps": "2026-07-01"})
quality._upsert_quality(data_bf, date(2024, 5, 3), "high", "Quality: high",
                        written=True, source="api", backfilled_fields={"other_field": "2026-07-02"})
check("upsert backfilled_fields: merged additively, not replaced",
      data_bf["days"][0].get("backfilled_fields") == {"steps": "2026-07-01", "other_field": "2026-07-02"})
quality._upsert_quality(data_bf, date(2024, 5, 4), "high", "Quality: high",
                        written=True, source="api")
check("upsert backfilled_fields: None → no key",
      "backfilled_fields" not in data_bf["days"][1])

# record_attempt with backfilled_fields — atomic wrapper forwards the parameter
data_ra = {"first_day": None, "devices": [], "days": []}
quality.record_attempt(data_ra, date(2024, 5, 5), "high", "Quality: high",
                        written=True, source="api", backfilled_fields={"steps": "2026-07-01"})
check("record_attempt: backfilled_fields forwarded",
      data_ra["days"][0].get("backfilled_fields") == {"steps": "2026-07-01"})

# _upsert_quality with validator_result
val_ok  = {"status": "ok",      "schema_version": "1.0", "timestamp": "2026-04-06T12:00:00", "issues": []}
val_warn = {"status": "warning", "schema_version": "1.0", "timestamp": "2026-04-06T12:00:00",
            "issues": [{"field": "sleep", "type": "type_mismatch", "expected": "dict",
                        "actual": "str", "severity": "warning"}]}
data_v = {"first_day": None, "devices": [], "days": []}
quality._upsert_quality(data_v, date(2024, 6, 1), "high", "Quality: high",
                        written=True, source="api", validator_result=val_ok)
check("upsert validator: result stored",         data_v["days"][0].get("validator_result") == "ok")
check("upsert validator: issues stored",         data_v["days"][0].get("validator_issues") == [])
check("upsert validator: version stored",        data_v["days"][0].get("validator_schema_version") == "1.0")

quality._upsert_quality(data_v, date(2024, 6, 2), "high", "Quality: high",
                        written=True, source="api", validator_result=val_warn)
check("upsert validator warning: result stored", data_v["days"][1].get("validator_result") == "warning")
check("upsert validator warning: issues stored", len(data_v["days"][1].get("validator_issues", [])) == 1)

quality._upsert_quality(data_v, date(2024, 6, 3), "high", "Quality: high",
                        written=True, source="api")
check("upsert validator: None → no validator fields", "validator_result" not in data_v["days"][2])

# Migration: fields={} for old entries
data_nofields = {"first_day": "2024-01-01", "devices": [], "days": [
    {"date": "2023-09-01", "quality": "high", "reason": "old", "write": True,
     "source": "legacy", "recheck": False, "attempts": 0,
     "last_checked": "2023-09-01", "last_attempt": None}
]}
quality._save_quality_log(data_nofields)
data_nf = quality._load_quality_log()
check("migration: fields={} added", data_nf["days"][0].get("fields") == {})

# restore
quality._save_quality_log(data)

# ══════════════════════════════════════════════════════════════════════════════
#  4b-4e. garmin_quality — load/migrate, save, maintenance, assess/stats/scan
#         (v1.7.4.0.2; each test works in its own isolated log/raw/backup folders)
# ══════════════════════════════════════════════════════════════════════════════
from quality._io import _compute_checksum as _q_checksum
from quality._io import _compute_checksum_legacy as _q_checksum_legacy
from quality._io import _save_defective_log as _q_save_defective
from quality._fieldhash import _hash_field as _q_hash_field
from quality._maint import _set_first_day as _q_set_first_day
from quality._scan import _backfill_quality_log as _q_backfill
import garmin_backup as _q_backup_mod



# ── 4b. _load_quality_log — migrations and integrity ──────────────────────────
section("4b. garmin_quality — _load_quality_log migrations and integrity")

# old file name: failed_days.json with the 'failed' list and 'category' field
with _isolated_log_env("legacy_file"):
    (cfg.LOG_DIR / "failed_days.json").write_text(json.dumps(
        {"failed": [{"date": "2024-01-01", "category": "error"}]}), encoding="utf-8")
    d = quality._load_quality_log()
    check("load: failed_days.json migrated, 'failed' list becomes 'days'",
          len(d["days"]) == 1 and d["days"][0]["date"] == "2024-01-01")
    check("load: failed_days.json migrated, category 'error' becomes quality 'failed'",
          d["days"][0]["quality"] == "failed" and "category" not in d["days"][0])
    check("load: failed_days.json migrated to quality_log.json",
          cfg.QUALITY_LOG_FILE.exists())
    check("load: old failed_days.json is removed after migration",
          not (cfg.LOG_DIR / "failed_days.json").exists())

with _isolated_log_env("legacy_unlink_fail"):
    (cfg.LOG_DIR / "failed_days.json").write_text(json.dumps(
        {"failed": [{"date": "2024-01-05", "category": "error"}]}), encoding="utf-8")
    with patch.object(Path, "unlink", side_effect=OSError("locked")):
        d = quality._load_quality_log()
    check("load: failed_days.json cannot be removed -> migration still succeeds",
          len(d["days"]) == 1 and cfg.QUALITY_LOG_FILE.exists())

with _isolated_log_env("failed_key"):
    _put_log({"failed": [{"date": "2024-02-01", "quality": "high"}]})
    d = quality._load_quality_log()
    check("load: 'failed' key without 'days' in quality_log.json becomes 'days'",
          [e["date"] for e in d["days"]] == ["2024-02-01"])

with _isolated_log_env("days_not_list"):
    _put_log({"days": "not-a-list"})
    d = quality._load_quality_log()
    check("load: 'days' that is not a list -> empty structure",
          d["days"] == [] and d["first_day"] is None)

with _isolated_log_env("root_fields"):
    _put_log({"days": [{"date": "2024-03-01", "quality": "high"}]})
    d = quality._load_quality_log()
    check("load: missing first_day and devices are added",
          d["first_day"] is None and d["devices"] == [])

# Unix timestamps in first_day and device first_used/last_used
with _isolated_log_env("timestamps"):
    _put_log({"first_day": 1709294400, "days": [],
              "devices": [{"first_used": 1709294400, "last_used": "unknown"},
                          {"first_used": "2020-05-05", "last_used": 1709294400000}]})
    d = quality._load_quality_log()
    check("load: first_day stored as Unix timestamp becomes YYYY-MM-DD",
          d["first_day"] == "2024-03-01")
    check("load: device first_used as Unix timestamp becomes YYYY-MM-DD",
          d["devices"][0]["first_used"] == "2024-03-01")
    check("load: device last_used 'unknown' is left alone",
          d["devices"][0]["last_used"] == "unknown")
    check("load: device first_used already a date is left alone",
          d["devices"][1]["first_used"] == "2020-05-05")
    check("load: device last_used as millisecond timestamp becomes YYYY-MM-DD",
          d["devices"][1]["last_used"] == "2024-03-01")

# per-entry migrations
with _isolated_log_env("entries"):
    _put_log({"days": [
        {"date": "2024-04-01", "quality": "high", "device_rank": 2},
        {"date": "2024-04-02", "category": "incomplete"},
        {"date": "2024-04-03", "quality": "low", "attempts": 5},
    ]})
    d = quality._load_quality_log()
    e1, e2, e3 = d["days"]
    check("load: device_rank becomes device_id None with empty device_name",
          e1["device_id"] is None and e1["device_name"] == "" and "device_rank" not in e1)
    check("load: category other than 'error' becomes quality 'low'",
          e2["quality"] == "low" and "category" not in e2)
    check("load: missing entry fields get defaults (recheck, attempts, write, source, fields)",
          e1["recheck"] is False and e1["attempts"] == 0 and e1["write"] is None
          and e1["source"] == "legacy" and e1["fields"] == {}
          and e1["last_attempt"] is None and e1["last_checked"])
    check("load: a low entry is flagged for recheck by default",
          e2["recheck"] is True)
    check("load: attempts of a low entry are reset to 0",
          e3["attempts"] == 0)

# integrity: checksum written by the pre-v1.5.5 algorithm is accepted
with _isolated_log_env("legacy_checksum"):
    _cs_data = {"first_day": "2024-01-01", "devices": [],
                "days": [{"date": "2024-05-01", "quality": "high", "write": True}]}
    _legacy = _q_checksum_legacy(_cs_data)
    check("setup: legacy and current checksum differ for the test data",
          _legacy != _q_checksum(_cs_data))
    _cs_data["_checksum"] = _legacy
    _put_log(_cs_data)
    with patch.object(_q_backup_mod, "restore_quality_log") as _restore_mock:
        d = quality._load_quality_log()
    check("load: legacy checksum is accepted without an integrity warning",
          d["integrity_warnings"] == [])
    check("load: legacy checksum does not trigger a restore",
          not _restore_mock.called)

# integrity: mismatch while the backup module cannot be imported
with _isolated_log_env("mismatch_noimport"):
    _put_log({"first_day": "2024-01-01", "devices": [], "_checksum": "deadbeef",
              "days": [{"date": "2024-05-01", "quality": "high", "write": True}]})
    with patch.dict(sys.modules, {"garmin_backup": None}):
        d = quality._load_quality_log()
    check("load: checksum mismatch without garmin_backup -> no crash, warning for the year",
          d["integrity_warnings"] == ["log mismatch 2024"])
    check("load: checksum mismatch without garmin_backup -> current log is kept",
          len(d["days"]) == 1)

with _isolated_log_env("mismatch_norestore"):
    _put_log({"first_day": "2024-01-01", "devices": [], "_checksum": "deadbeef",
              "days": [{"date": "2024-05-01", "quality": "high", "write": True}]})
    with patch.object(_q_backup_mod, "restore_quality_log", return_value=None):
        d = quality._load_quality_log()
    check("load: checksum mismatch and no valid backup -> warning raised, current log kept",
          d["integrity_warnings"] == ["log mismatch 2024"] and len(d["days"]) == 1)

# Unreadable quality_log.json (ROADMAP v1.7.4.1): a copy of the unreadable
# file is saved to AUTORESTORE_DIR, then a restore from the newest valid
# monthly backup is attempted — same path a checksum mismatch already takes.
# Only if no valid backup exists does the log fall back to empty/rebuilt
# (prior behaviour). The migration-only failed_days.json read is excluded.
import zipfile as _zf4b

with _isolated_log_env("unreadable_restored"):
    cfg.LOG_BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    _snap = {"first_day": "2024-01-01", "devices": [],
             "days": [{"date": "2024-01-01", "quality": "high", "write": True}]}
    with _zf4b.ZipFile(cfg.LOG_BACKUP_DIR / "quality_log_2024-01.zip", "w") as _zf:
        _zf.writestr("quality_log.json", json.dumps(_snap))
    cfg.QUALITY_LOG_FILE.write_text("{broken json", encoding="utf-8")
    d = quality._load_quality_log()
    check("unreadable log + valid backup: restored days match the backup",
          d["days"] == _snap["days"])
    check("unreadable log + valid backup: integrity_warnings flags it",
          d["integrity_warnings"] == ["log unreadable"])
    _copies = list(cfg.AUTORESTORE_DIR.glob("auto-restore-unreadable-*.zip"))
    check("unreadable log + valid backup: a copy of the broken file was saved",
          len(_copies) == 1)
    with _zf4b.ZipFile(_copies[0], "r") as _zf:
        check("unreadable log + valid backup: the copy holds the original raw bytes",
              _zf.read("quality_log_unreadable.json").decode("utf-8") == "{broken json")

with _isolated_log_env("unreadable_norestore"):
    cfg.QUALITY_LOG_FILE.write_text("{broken json", encoding="utf-8")
    with patch.object(_q_backup_mod, "restore_quality_log", return_value=None):
        d = quality._load_quality_log()
    check("unreadable log, no backup: empty log, no crash",
          d["days"] == [] and d["first_day"] is None)
    check("unreadable log, no backup: integrity_warnings flags it",
          d["integrity_warnings"] == ["log unreadable"])
    check("unreadable log, no backup: a copy was saved immediately, not only on next save",
          len(list(cfg.AUTORESTORE_DIR.glob("auto-restore-unreadable-*.zip"))) == 1)

with _isolated_log_env("unreadable_noimport"):
    cfg.QUALITY_LOG_FILE.write_text("{broken json", encoding="utf-8")
    with patch.dict(sys.modules, {"garmin_backup": None}):
        d = quality._load_quality_log()
    check("unreadable log, garmin_backup not importable: no crash, empty log",
          d["days"] == [] and d["first_day"] is None)
    check("unreadable log, garmin_backup not importable: integrity_warnings flags it",
          d["integrity_warnings"] == ["log unreadable"])

with _isolated_log_env("unreadable_migration_excluded"):
    (cfg.LOG_DIR / "failed_days.json").write_text("{broken json", encoding="utf-8")
    d = quality._load_quality_log()
    check("unreadable legacy failed_days.json: migration case stays excluded, empty log",
          d["days"] == [] and d["first_day"] is None)
    check("unreadable legacy failed_days.json: no integrity warning for this case",
          d["integrity_warnings"] == [])
    check("unreadable legacy failed_days.json: no AUTORESTORE_DIR copy for this case",
          not list(cfg.AUTORESTORE_DIR.glob("auto-restore-unreadable-*.zip")))


# ── 4c. save paths ────────────────────────────────────────────────────────────
section("4c. garmin_quality — save_device_table, _save_quality_log, defective log")
import atomic_io as _aio4c   # garmin/ is on the path (gla_testenv)

_dev_days = [
    {"date": "2024-01-01", "quality": "high",     "device_id": "A", "device_name": "Old Name"},
    {"date": "2024-01-02", "quality": "standard", "device_id": "A", "device_name": "New Name"},
    {"date": "2024-01-03", "quality": "failed",   "device_id": "A", "device_name": ""},
    {"date": "2024-03-01", "quality": "high",     "device_id": "B", "device_name": "Venu"},
    {"date": "2024-02-01", "quality": "high",     "device_id": None, "device_name": ""},
    {"date": "2024-02-02", "quality": "standard", "device_id": None, "device_name": ""},
]
with _isolated_log_env("device_table"):
    quality.save_device_table({"days": _dev_days})
    rows = json.loads(cfg.DEVICE_TABLE_FILE.read_text(encoding="utf-8"))
    ids = [r["device_id"] for r in rows]
    by_id = {r["device_id"]: r for r in rows}
    check("device_table: newest device first, unknown row, total row last",
          ids == ["B", "A", "__unknown__", "__total__"])
    check("device_table: most recent non-empty device name wins",
          by_id["A"]["name"] == "New Name")
    check("device_table: date range per device includes every entry",
          by_id["A"]["date_from"] == "2024-01-01" and by_id["A"]["date_to"] == "2024-01-03")
    check("device_table: only high/standard days are counted (failed day is not)",
          by_id["A"]["days_high"] == 1 and by_id["A"]["days_standard"] == 1
          and by_id["A"]["days_total"] == 2)
    check("device_table: unknown row counts the entries without device_id",
          by_id["__unknown__"]["name"] == "unknown"
          and by_id["__unknown__"]["days_total"] == 2)
    check("device_table: total row sums all rows",
          by_id["__total__"]["days_high"] == 3 and by_id["__total__"]["days_standard"] == 2
          and by_id["__total__"]["days_total"] == 5)

    _table_before = cfg.DEVICE_TABLE_FILE.read_bytes()
    with patch("os.replace", side_effect=OSError("disk full")):   # the table is swapped through atomic_io, which uses the same os module
        quality.save_device_table({"days": []})
    check("device_table: write failure -> no crash, existing table unchanged",
          cfg.DEVICE_TABLE_FILE.read_bytes() == _table_before)

with _isolated_log_env("device_table_unknown"):
    quality.save_device_table({"days": [
        {"date": "2024-01-01", "quality": "high", "device_id": None, "device_name": " Fenix 6 "},
        {"date": "2024-01-02", "quality": "high", "device_id": None, "device_name": "Fenix 6"}]})
    rows = json.loads(cfg.DEVICE_TABLE_FILE.read_text(encoding="utf-8"))
    check("device_table: unknown entries sharing one name show that name",
          [r["name"] for r in rows if r["device_id"] == "__unknown__"] == ["Fenix 6"])
    quality.save_device_table({"days": [
        {"date": "2024-01-01", "quality": "high", "device_id": None, "device_name": "Fenix 6"},
        {"date": "2024-01-02", "quality": "high", "device_id": None, "device_name": "Venu"}]})
    rows = json.loads(cfg.DEVICE_TABLE_FILE.read_text(encoding="utf-8"))
    check("device_table: unknown entries with different names show 'unknown'",
          [r["name"] for r in rows if r["device_id"] == "__unknown__"] == ["unknown"])

with _isolated_log_env("save_log"):
    _good = {"first_day": "2024-01-01", "devices": [],
             "days": [{"date": "2024-01-01", "quality": "high", "write": True}]}
    quality._save_quality_log(_good, skip_backup=True)
    _file_before = cfg.QUALITY_LOG_FILE.read_bytes()

    _changed = {"first_day": "2024-01-01", "devices": [],
                "days": [{"date": "2024-01-01", "quality": "standard", "write": True}]}
    with patch.object(_q_backup_mod, "backup_quality_log") as _bk_mock, \
         patch.object(_aio4c, "sync_file", side_effect=OSError("disk full")):   # the write of the temp file fails
        quality._save_quality_log(_changed)
    check("save: write failure -> no crash, existing quality_log.json unchanged",
          cfg.QUALITY_LOG_FILE.read_bytes() == _file_before)
    check("save: write failure -> no backup is triggered",
          not _bk_mock.called)
    check("save: write failure leaves no temp file behind (atomic_io removes it; before step 8 of block 8 it stayed)",
          not cfg.QUALITY_LOG_FILE.with_suffix(".tmp").exists())

    quality._save_quality_log(_changed, skip_backup=True)
    check("save: the next save succeeds",
          not cfg.QUALITY_LOG_FILE.with_suffix(".tmp").exists()
          and json.loads(cfg.QUALITY_LOG_FILE.read_text(encoding="utf-8"))
          ["days"][0]["quality"] == "standard")

    with patch.object(_q_backup_mod, "backup_quality_log", side_effect=RuntimeError("zip broke")):
        quality._save_quality_log(_good)
    check("save: backup trigger raising -> file is still written",
          json.loads(cfg.QUALITY_LOG_FILE.read_text(encoding="utf-8"))
          ["days"][0]["quality"] == "high")
    with patch.dict(sys.modules, {"garmin_backup": None}):
        quality._save_quality_log(_changed)
    check("save: backup module not importable -> file is still written",
          json.loads(cfg.QUALITY_LOG_FILE.read_text(encoding="utf-8"))
          ["days"][0]["quality"] == "standard")

    cfg.AUTORESTORE_DIR.write_text("a file, not a folder", encoding="utf-8")
    _q_save_defective(_good)
    check("defective log: folder cannot be created -> no crash",
          cfg.AUTORESTORE_DIR.is_file())


# ── 4d. maintenance: first_day, device name, attempts ─────────────────────────
section("4d. garmin_quality — _set_first_day, record_attempt, device name, backfill failures")

_fallback_saved = cfg.SYNC_AUTO_FALLBACK

_fd = {"first_day": "2020-01-01", "devices": [{"first_used": "2010-01-01"}], "days": []}
_q_set_first_day(_fd, None)
check("first_day: an existing value is never overwritten", _fd["first_day"] == "2020-01-01")

_fd = {"devices": [{"first_used": "2020-05-01"}, {"first_used": "2019-03-02"},
                   {"first_used": "unknown"}, {}], "days": []}
_q_set_first_day(_fd, None)
check("first_day: earliest device first_used wins ('unknown' and missing ignored)",
      _fd["first_day"] == "2019-03-02")

_client = MagicMock()
_client.get_user_profile.return_value = {"userInfo": {"registrationDate": "2018-07-04T10:00:00"}}
_fd = {"devices": [], "days": []}
_q_set_first_day(_fd, _client)
check("first_day: account registration date is used when no device has one",
      _fd["first_day"] == "2018-07-04")

cfg.SYNC_AUTO_FALLBACK = "2017-01-01"
_client = MagicMock()
_client.get_user_profile.side_effect = RuntimeError("API down")
_fd = {"devices": [], "days": [{"date": "2022-02-02"}]}
_q_set_first_day(_fd, _client)
check("first_day: failing profile call is swallowed, SYNC_AUTO_FALLBACK is used",
      _fd["first_day"] == "2017-01-01")

cfg.SYNC_AUTO_FALLBACK = ""
_fd = {"devices": [], "days": [{"date": "2022-02-02"}, {"date": "2021-01-01"}, {"x": 1}]}
_q_set_first_day(_fd, None)
check("first_day: oldest known day is the last resort",
      _fd["first_day"] == "2021-01-01")

_client = MagicMock()
_client.get_user_profile.return_value = None
_fd = {"devices": [], "days": [{"date": "2022-02-02"}]}
_q_set_first_day(_fd, _client)
check("first_day: a profile that is not a dict is ignored, oldest known day is used",
      _fd["first_day"] == "2022-02-02")

_fd = {"devices": [], "days": []}
_q_set_first_day(_fd, None)
check("first_day: nothing to go on -> stays unset, no crash",
      not _fd.get("first_day"))
cfg.SYNC_AUTO_FALLBACK = _fallback_saved

# record_attempt on an existing entry: device info and field downgrades
with _isolated_log_env("record_attempt"):
    _ra = {"days": []}
    _day = date(2024, 6, 1)
    quality.record_attempt(_ra, _day, "high", "first", written=True, source="api")
    quality.record_attempt(_ra, _day, "high", "second", written=True, source="api",
                           device_id="123", device_name="Fenix",
                           fields={"hrv": "high", "_downgrade_reasons": {"hrv": "array"}})
    _e = _ra["days"][0]
    check("record_attempt: update sets device_id and device_name",
          _e["device_id"] == "123" and _e["device_name"] == "Fenix")
    check("record_attempt: update stores field_downgrades and keeps fields clean",
          _e["field_downgrades"] == {"hrv": "array"}
          and "_downgrade_reasons" not in _e["fields"])
    quality.record_attempt(_ra, _day, "high", "third", written=True, source="api",
                           device_id="123", device_name=None,
                           fields={"hrv": "high"})
    _e = _ra["days"][0]
    check("record_attempt: clean re-assessment drops the stale field_downgrades",
          "field_downgrades" not in _e)
    check("record_attempt: device_name None becomes an empty string",
          _e["device_name"] == "")

# set_unknown_device_name
_sd = {"days": [{"date": "2024-01-01", "device_id": None},
                {"date": "2024-01-02", "device_id": "7", "device_name": "Keep"},
                {"date": "2024-01-03", "device_id": None, "device_name": "old"}]}
_n = quality.set_unknown_device_name(_sd, "  Fenix 7  ")
check("set_unknown_device_name: returns the number of updated entries", _n == 2)
check("set_unknown_device_name: name is stripped and set on entries without device_id",
      _sd["days"][0]["device_name"] == "Fenix 7" and _sd["days"][2]["device_name"] == "Fenix 7")
check("set_unknown_device_name: entries with a device_id are untouched",
      _sd["days"][1]["device_name"] == "Keep")

# backfill-failure counters for a day that is not in the log
_bf = {"days": [{"date": "2024-01-01"}]}
check("record_field_backfill_failure: unknown day -> 0",
      quality.record_field_backfill_failure(_bf, date(2030, 1, 1), "steps") == 0)
check("record_field_backfill_failures: unknown day -> {}",
      quality.record_field_backfill_failures(_bf, date(2030, 1, 1), ["steps", "hrv"]) == {})

# touch_last_checked (v1.7.5.7) — sets last_checked on the given days and nothing else
_tl_orig = {"first_day": "2019-01-01", "devices": [], "days": [
    {"date": "2019-01-01", "quality": "standard", "source": "api", "write": True, "recheck": False,
     "attempts": 0, "last_checked": "2024-01-01", "last_attempt": None, "fields": {"steps": "medium"}},
    {"date": "2019-01-02", "quality": "high", "source": "bulk", "write": True, "recheck": True,
     "attempts": 2, "last_checked": "2024-01-02", "last_attempt": "2024-01-02T10:00:00", "fields": {}},
    {"date": "2019-01-03", "quality": "failed", "source": "legacy", "write": False, "recheck": True,
     "attempts": 1, "last_checked": "2024-01-03", "last_attempt": None, "fields": {}}]}
_tl = json.loads(json.dumps(_tl_orig))
_tl_sum_before = quality._compute_checksum(_tl)
_tl_today = date.today().isoformat()
with patch.object(sys.modules["quality._io"], "_save_quality_log") as _tl_sv:
    _tl_n = quality.touch_last_checked(_tl, [date(2019, 1, 1), "2019-01-03"])
    check("touch_last_checked: returns the number of touched entries, only the named days get today",
          _tl_n == 2 and _tl["days"][0]["last_checked"] == _tl_today
          and _tl["days"][2]["last_checked"] == _tl_today
          and _tl["days"][1]["last_checked"] == "2024-01-02")
    check("touch_last_checked: nothing but last_checked changes, the log checksum stays the same",
          all({k: v for k, v in a.items() if k != "last_checked"} == {k: v for k, v in b.items() if k != "last_checked"}
              for a, b in zip(_tl["days"], _tl_orig["days"]))
          and quality._compute_checksum(_tl) == _tl_sum_before)
    _tl_n0 = quality.touch_last_checked(_tl, [date(2030, 1, 1)])
    _tl_n1 = quality.touch_last_checked(_tl, [])
    check("touch_last_checked: a day without an entry is skipped and not created, an empty list touches nothing",
          _tl_n0 == 0 and _tl_n1 == 0 and len(_tl["days"]) == 3)
    check("touch_last_checked: never saves the log (the caller saves once)", _tl_sv.call_count == 0)

# record_field_given_up (v1.7.6.11.2) — raises the give-up counter of ONE field on the given days and nothing else
_gu = json.loads(json.dumps(_tl_orig))
_gu["days"][1]["field_backfill_attempts"] = {"race_predictions": 1, "steps": 1}
_gu["days"][2]["field_backfill_attempts"] = {"race_predictions": 5}
_gu["days"].append({"date": "2019-01-04", "quality": "standard", "source": "api", "write": True, "recheck": False,
                    "attempts": 0, "last_checked": "2024-01-04", "last_attempt": None, "fields": {},
                    "field_backfill_attempts": "garbage"})
_gu["days"].append({"date": "2019-01-05", "quality": "standard", "source": "api", "write": True, "recheck": False,
                    "attempts": 0, "last_checked": "2024-01-05", "last_attempt": None, "fields": {},
                    "field_backfill_attempts": {"race_predictions": 2}})
_gu_orig = json.loads(json.dumps(_gu))
_gu_sum_before = quality._compute_checksum(_gu)
with patch.object(sys.modules["quality._io"], "_save_quality_log") as _gu_sv:
    _gu_n = quality.record_field_given_up(_gu, [date(2019, 1, 1), "2019-01-02", "2019-01-03", "2019-01-04", "2030-01-01"],
                                          "race_predictions", 2)
    _gb = {e["date"]: e.get("field_backfill_attempts") for e in _gu["days"]}
    check("record_field_given_up: the counter of the field is raised to the limit on every named day that has an entry (a missing "
          "counter, a lower one, a bad container); the number of raised entries is returned",
          _gb["2019-01-01"] == {"race_predictions": 2} and _gb["2019-01-02"] == {"race_predictions": 2, "steps": 1}
          and _gb["2019-01-04"] == {"race_predictions": 2} and _gu_n == 3)
    check("record_field_given_up: a counter that is already at the limit (01-05, not named here but at 2) or above (01-03) is never lowered "
          "and is not counted",
          _gb["2019-01-03"] == {"race_predictions": 5}
          and quality.record_field_given_up(_gu, ["2019-01-05", "2019-01-03"], "race_predictions", 2) == 0
          and _gu["days"][4]["field_backfill_attempts"] == {"race_predictions": 2})
    check("record_field_given_up: nothing but that counter changes — quality, source, write, last_checked, the labels and the other "
          "counters — and the log checksum stays the same; a day without an entry is not created",
          all({k: v for k, v in a.items() if k != "field_backfill_attempts"} == {k: v for k, v in b.items() if k != "field_backfill_attempts"}
              for a, b in zip(_gu["days"], _gu_orig["days"]))
          and quality._compute_checksum(_gu) == _gu_sum_before and len(_gu["days"]) == 5)
    _gu["days"].append({"date": "2019-01-06", "quality": "standard", "source": "api", "write": True, "recheck": False,
                        "attempts": 0, "last_checked": "2024-01-06", "last_attempt": None, "fields": {}})     # no counter yet
    check("record_field_given_up: an empty field name, a limit that is not a positive int (0, -1, True, 2.5, None) and an empty list do nothing "
          "(tried on a day without a counter, so a limit that slipped through would show)",
          all(quality.record_field_given_up(_gu, ["2019-01-06"], f, lim) == 0
              for f, lim in (("", 3), ("race_predictions", 0), ("race_predictions", -1), ("race_predictions", True),
                             ("race_predictions", 2.5), ("race_predictions", None), (None, 3)))
          and quality.record_field_given_up(_gu, [], "race_predictions", 9) == 0
          and "field_backfill_attempts" not in _gu["days"][5] and _gu["days"][0]["field_backfill_attempts"] == {"race_predictions": 2})
    _gu["days"].pop()
    check("record_field_given_up: a higher limit raises a lower counter (the limit is the value, not a floor of 2)",
          quality.record_field_given_up(_gu, ["2019-01-01"], "race_predictions", 4) == 1
          and _gu["days"][0]["field_backfill_attempts"] == {"race_predictions": 4})
    check("record_field_given_up: never saves the log (the caller saves once)", _gu_sv.call_count == 0)

# record_bulk_intraday (v1.7.6) — marks days whose heart-rate series are in the bulk store
_bi = json.loads(json.dumps(_tl_orig))
_bi["days"][1]["bulk"] = {"aggregates": "2026-01-01", "intraday": "2026-01-02"}      # a later import adds "aggregates"
_bi["days"][2]["bulk"] = "garbage"                                                    # not a dict: replaced, never crashes
_bi_orig = json.loads(json.dumps(_bi))
_bi_sum_before = quality._compute_checksum(_bi)
with patch.object(sys.modules["quality._io"], "_save_quality_log") as _bi_sv:
    _bi_n = quality.record_bulk_intraday(_bi, [date(2019, 1, 1), "2019-01-02", "2019-01-03"])
    check("record_bulk_intraday: returns the number of marked entries",  _bi_n == 3)
    check("record_bulk_intraday: bulk.intraday and last_checked are today on every named day",
          all(e["bulk"]["intraday"] == _tl_today and e["last_checked"] == _tl_today for e in _bi["days"]))
    check("record_bulk_intraday: a bulk entry that already holds other keys keeps them, only intraday is renewed",
          _bi["days"][1]["bulk"] == {"aggregates": "2026-01-01", "intraday": _tl_today})
    check("record_bulk_intraday: a bulk value that is not a dict is replaced", _bi["days"][2]["bulk"] == {"intraday": _tl_today})
    check("record_bulk_intraday: nothing but bulk and last_checked changes (quality, source, recheck, write, attempts, fields)",
          all({k: v for k, v in a.items() if k not in ("bulk", "last_checked")} == {k: v for k, v in b.items() if k not in ("bulk", "last_checked")}
              for a, b in zip(_bi["days"], _bi_orig["days"])))
    check("record_bulk_intraday: the log checksum stays the same", quality._compute_checksum(_bi) == _bi_sum_before)
    _bi_n0 = quality.record_bulk_intraday(_bi, [date(2030, 1, 1)])
    _bi_n1 = quality.record_bulk_intraday(_bi, [])
    check("record_bulk_intraday: a day without an entry is skipped and not created, an empty list marks nothing",
          _bi_n0 == 0 and _bi_n1 == 0 and len(_bi["days"]) == 3 and all("bulk" in e for e in _bi["days"]))
    check("record_bulk_intraday: never saves the log (the caller saves once)", _bi_sv.call_count == 0)
_bi_other = json.loads(json.dumps(_tl_orig))
quality.record_bulk_intraday(_bi_other, ["2019-01-01"])
check("record_bulk_intraday: a day that is not named gets no bulk key",
      "bulk" not in _bi_other["days"][1] and "bulk" not in _bi_other["days"][2] and _bi_other["days"][1]["last_checked"] == "2024-01-02")

# unmarked_bulk_days / catch_up_bulk_intraday (v1.7.6.1, F-3) — a mark that is missing is made good at the content
_cu = json.loads(json.dumps(_tl_orig))
_cu["days"][0]["bulk"] = {"intraday": "2026-10-01"}                                       # marked: left alone
_cu["days"][1]["bulk"] = {"aggregates": "2026-01-01"}                                     # a bulk dict without intraday: unmarked
_cu["days"][2]["bulk"] = "garbage"                                                        # not a dict: unmarked
_cu_orig = json.loads(json.dumps(_cu))
_cu_sum_before = quality._compute_checksum(_cu)
_cu_asked = [date(2019, 1, 1), "2019-01-02", "2019-01-03", "2030-01-01"]
check("unmarked_bulk_days: lists the days with an entry and no intraday mark, sorted; marked days and days without an entry are not listed",
      quality.unmarked_bulk_days(_cu, _cu_asked) == ["2019-01-02", "2019-01-03"])
check("unmarked_bulk_days: only looks (the log is unchanged), an empty list and nothing asked give []",
      _cu == _cu_orig and quality.unmarked_bulk_days(_cu, []) == [] and quality.unmarked_bulk_days({"days": []}, _cu_asked) == [])
check("unmarked_bulk_days: a day that is not asked for is not listed", quality.unmarked_bulk_days(_cu, ["2019-01-02"]) == ["2019-01-02"])
check("unmarked_bulk_days: sorted by date even when the entries of the log are not",
      quality.unmarked_bulk_days({"days": [{"date": "2019-03-01"}, {"date": "2019-01-01"}, {"date": "2019-02-01"}]},
                                 ["2019-01-01", "2019-02-01", "2019-03-01"]) == ["2019-01-01", "2019-02-01", "2019-03-01"])
check("unmarked_bulk_days: a mark with an empty value counts as unmarked",
      quality.unmarked_bulk_days({"days": [{"date": "2019-05-05", "bulk": {"intraday": ""}}]}, ["2019-05-05"]) == ["2019-05-05"])
with patch.object(sys.modules["quality._io"], "_save_quality_log") as _cu_sv:
    _cu_n = quality.catch_up_bulk_intraday(_cu, _cu_asked)
    check("catch_up_bulk_intraday: marks the unmarked days and returns their number", _cu_n == 2
          and all(_cu["days"][i]["bulk"]["intraday"] == _tl_today and _cu["days"][i]["last_checked"] == _tl_today for i in (1, 2)))
    check("catch_up_bulk_intraday: a day that was marked already keeps its mark and its last_checked (the cache is not made to read it again)",
          _cu["days"][0] == _cu_orig["days"][0])
    check("catch_up_bulk_intraday: a bulk dict keeps its other keys", _cu["days"][1]["bulk"] == {"aggregates": "2026-01-01", "intraday": _tl_today})
    check("catch_up_bulk_intraday: nothing but bulk and last_checked changes, the log checksum stays the same, no entry is created",
          all({k: v for k, v in a.items() if k not in ("bulk", "last_checked")} == {k: v for k, v in b.items() if k not in ("bulk", "last_checked")}
              for a, b in zip(_cu["days"], _cu_orig["days"]))
          and quality._compute_checksum(_cu) == _cu_sum_before and len(_cu["days"]) == 3)
    check("catch_up_bulk_intraday: a second call marks nothing (idempotent)", quality.catch_up_bulk_intraday(_cu, _cu_asked) == 0)
    check("catch_up_bulk_intraday: never saves the log (the caller saves once)", _cu_sv.call_count == 0)

# record_bulk_aggregates / catch_up_bulk_aggregates (v1.7.6.1) — the mark of the daily values, in a key of its own
_ag = json.loads(json.dumps(_tl_orig))
_ag["days"][0]["bulk"] = {"intraday": "2026-10-01"}                                         # an intraday mark must survive
_ag["days"][1]["bulk"] = {"aggregates": "2026-10-02", "intraday": "2026-10-01"}             # marked already, with a date from before
_ag["days"][2]["bulk"] = "garbage"                                                          # not a dict: replaced, never crashes
_ag_orig = json.loads(json.dumps(_ag))
_ag_sum_before = quality._compute_checksum(_ag)
_ag_asked = [date(2019, 1, 1), "2019-01-02", "2019-01-03", "2030-01-01"]
with patch.object(sys.modules["quality._io"], "_save_quality_log") as _ag_sv:
    check("unmarked_bulk_days(key='aggregates'): lists the days without an aggregates mark, whatever else the bulk dict holds",
          quality.unmarked_bulk_days(_ag, _ag_asked, "aggregates") == ["2019-01-01", "2019-01-03"]
          and quality.unmarked_bulk_days(_ag, _ag_asked) == ["2019-01-03"])
    _ag_n = quality.catch_up_bulk_aggregates(_ag, _ag_asked)
    check("catch_up_bulk_aggregates: marks the days without the mark (2 days), keeps the intraday mark next to it",
          _ag_n == 2 and _ag["days"][0]["bulk"] == {"intraday": "2026-10-01", "aggregates": _tl_today}
          and _ag["days"][2]["bulk"] == {"aggregates": _tl_today} and _ag["days"][0]["last_checked"] == _tl_today)
    check("catch_up_bulk_aggregates: a day that carries the mark keeps it and its last_checked",
          _ag["days"][1] == _ag_orig["days"][1])
    check("catch_up_bulk_aggregates: nothing but bulk and last_checked changes, the log checksum stays the same, no entry is created",
          all({k: v for k, v in a.items() if k not in ("bulk", "last_checked")} == {k: v for k, v in b.items() if k not in ("bulk", "last_checked")}
              for a, b in zip(_ag["days"], _ag_orig["days"]))
          and quality._compute_checksum(_ag) == _ag_sum_before and len(_ag["days"]) == 3)
    check("catch_up_bulk_aggregates: a second call marks nothing (idempotent)", quality.catch_up_bulk_aggregates(_ag, _ag_asked) == 0)
    _ag2 = {"days": [{"date": "2019-02-01", "bulk": {"aggregates": "2026-10-02"}, "last_checked": "2026-10-02"}]}
    check("catch_up_bulk_intraday does not touch the aggregates mark, and sets only its own key",
          quality.catch_up_bulk_intraday(_ag2, ["2019-02-01"]) == 1
          and _ag2["days"][0]["bulk"] == {"aggregates": "2026-10-02", "intraday": _tl_today})
    _ag3 = {"days": [{"date": "2019-02-01"}]}
    check("record_bulk_aggregates: returns the number of entries marked, creates nothing, skips days without an entry, never saves",
          quality.record_bulk_aggregates(_ag3, ["2019-02-01", "2030-01-01"]) == 1 and len(_ag3["days"]) == 1
          and _ag3["days"][0]["bulk"] == {"aggregates": _tl_today} and quality.record_bulk_aggregates(_ag3, []) == 0
          and _ag_sv.call_count == 0)

# record_personal_days (v1.7.9.3, P2b) — the mark of the personal store, in a key of its own; never creates an entry
import datetime as _dt_pd
_pd = json.loads(json.dumps(_tl_orig))
_pd["days"][0]["personal"] = {"fetched": "2026-10-01", "note": "x"}      # a dict: keeps its other keys, fetched is renewed
_pd["days"][1]["personal"] = "garbage"                                   # not a dict: replaced, never crashes
_pd["days"][2]["bulk"] = {"intraday": "2026-10-01"}                      # another mark must survive
_pd_orig = json.loads(json.dumps(_pd))
_pd_sum_before = quality._compute_checksum(_pd)
_pd_asked = [date(2019, 1, 1), "2019-01-02", "2019-01-03", "2030-01-01"]
with patch.object(sys.modules["quality._io"], "_save_quality_log") as _pd_sv:
    _pd_r = quality.record_personal_days(_pd, _pd_asked)
    check("record_personal_days: returns marked 3, no_entry 1 (2030-01-01), skipped 0",
          _pd_r == {"marked": 3, "no_entry": 1, "skipped": 0})
    check("record_personal_days: the mark is {'fetched': today}; a dict keeps its other keys, a non-dict is replaced, last_checked is today",
          _pd["days"][0]["personal"] == {"fetched": _tl_today, "note": "x"}
          and _pd["days"][1]["personal"] == {"fetched": _tl_today}
          and _pd["days"][2]["personal"] == {"fetched": _tl_today}
          and all(e["last_checked"] == _tl_today for e in _pd["days"]))
    check("record_personal_days: nothing but personal and last_checked changes (quality, reason, source, write, recheck, attempts, fields, bulk), no entry is created",
          all({k: v for k, v in a.items() if k not in ("personal", "last_checked")} == {k: v for k, v in b.items() if k not in ("personal", "last_checked")}
              for a, b in zip(_pd["days"], _pd_orig["days"]))
          and _pd["days"][2]["bulk"] == {"intraday": "2026-10-01"} and len(_pd["days"]) == 3)
    check("record_personal_days: the log checksum (date/quality/source/write) stays the same",
          quality._compute_checksum(_pd) == _pd_sum_before)
    check("record_personal_days: a second call marks the same days again with the same result (idempotent)",
          quality.record_personal_days(_pd, _pd_asked) == _pd_r and _pd["days"][0]["personal"] == {"fetched": _tl_today, "note": "x"})
    check("record_personal_days: an empty list marks nothing and reports nothing",
          quality.record_personal_days(_pd, []) == {"marked": 0, "no_entry": 0, "skipped": 0})
    check("record_personal_days: a day listed twice marks its entry once; a date object and the same ISO text are one day",
          quality.record_personal_days({"days": [{"date": "2019-01-01"}]}, [date(2019, 1, 1), "2019-01-01"])
          == {"marked": 1, "no_entry": 0, "skipped": 0})
    _pd_dup = {"days": [{"date": "2019-01-01"}, {"date": "2019-01-01"}]}
    check("record_personal_days: two entries of the same date are both marked (as the bulk marks do)",
          quality.record_personal_days(_pd_dup, ["2019-01-01"]) == {"marked": 2, "no_entry": 0, "skipped": 0}
          and all(e["personal"] == {"fetched": _tl_today} for e in _pd_dup["days"]))
    _pd_empty = {}
    check("record_personal_days: a log without a 'days' key: nothing is created, the day counts as without entry",
          quality.record_personal_days(_pd_empty, ["2019-01-01"]) == {"marked": 0, "no_entry": 1, "skipped": 0} and _pd_empty == {})
    _pd_ok = False
    for _pd_bad_days in ({"a": 1}, None, "2019-01-01", 5):
        try:
            quality.record_personal_days({"days": _pd_bad_days}, ["2019-01-01"])
        except TypeError:
            _pd_ok = True
        else:
            _pd_ok = False
            break
    check("record_personal_days: a log whose 'days' is not a list (dict, None, text, number) raises TypeError", _pd_ok)

    # input that is no calendar day: skipped, counted, never marks, never logged with its value
    _pd_e = {"days": [{"date": "2026-01-01", "quality": "high", "source": "api"}]}
    _pd_e_orig = json.loads(json.dumps(_pd_e))
    _pd_bad = [_dt_pd.datetime(2026, 1, 1, 10, 0), "2026-W01-1", "20260101", " 2026-01-01", "2026-01-01 ", "2026-1-1",
               "\u0662\u0660\u0662\u0666-\u0660\u0661-\u0660\u0661", "", None, 3, b"2026-01-01", 20260101, "2026-02-30"]
    with patch.object(sys.modules["quality._maint"], "log") as _pd_log:
        _pd_br = quality.record_personal_days(_pd_e, _pd_bad)
    check("record_personal_days: a datetime, a week date, basic format, blanks, short form, other digits, empty, None, numbers, bytes and an impossible day are all skipped (13)",
          _pd_br == {"marked": 0, "no_entry": 0, "skipped": 13} and _pd_e == _pd_e_orig)
    _pd_msg = " ".join(str(c.args[0]) for c in _pd_log.warning.call_args_list)
    check("record_personal_days: the skip is logged once, with the number and without any of the values",
          _pd_log.warning.call_count == 1 and "13" in _pd_msg and "2026-W01-1" not in _pd_msg and "2026-02-30" not in _pd_msg)
    with patch.object(sys.modules["quality._maint"], "log") as _pd_log2:
        quality.record_personal_days({"days": []}, ["2019-01-01"])
    check("record_personal_days: nothing is logged when nothing is skipped", _pd_log2.warning.call_count == 0)
    with patch.object(sys.modules["quality._maint"], "log") as _pd_log3:
        _pd_r3 = quality.record_personal_days({"days": [{"date": "2019-01-01"}]}, ["2019-01-01", "bad"])
    check("record_personal_days: a single skipped item is logged too, once",
          _pd_r3 == {"marked": 1, "no_entry": 0, "skipped": 1} and _pd_log3.warning.call_count == 1)
    check("record_personal_days: never saves the log (the caller saves once)", _pd_sv.call_count == 0)

# the mark survives save, load and a later regular upsert (a switch from B back to A on the same day), and the log is not flagged as damaged
with _isolated_log_env("personal_mark_survives"):
    _pdl = {"first_day": "2019-01-01", "devices": [], "days": [
        {"date": "2019-01-01", "quality": "high", "source": "api", "write": True, "recheck": False, "attempts": 0,
         "last_checked": "2024-01-01", "last_attempt": None, "fields": {"steps": "high"}, "device_id": None, "device_name": ""}]}
    quality.record_personal_days(_pdl, ["2019-01-01"])
    _pdl_sum = quality._compute_checksum(_pdl)
    quality._save_quality_log(_pdl)
    _pdl_loaded = quality._load_quality_log()
    check("record_personal_days: the mark survives save and load, the log is not flagged as damaged, the stored checksum is the one without the mark",
          _pdl_loaded["days"][0]["personal"] == {"fetched": _tl_today} and _pdl_loaded["integrity_warnings"] == []
          and _pdl_loaded["_checksum"] == _pdl_sum)
    quality.record_attempt(_pdl_loaded, date(2019, 1, 1), "high", "again", written=True, source="api")
    quality._save_quality_log(_pdl_loaded)
    check("record_personal_days: a later regular upsert of the same day (Build A fetches again) keeps the mark",
          quality._load_quality_log()["days"][0]["personal"] == {"fetched": _tl_today})

# unmarked_personal_days / catch_up_personal_days (P4d-1) — a personal mark that is missing is made good; never creates an entry, never saves
_up = json.loads(json.dumps(_tl_orig))
_up["days"][0]["personal"] = {"fetched": "2026-10-01", "note": "x"}      # marked
_up["days"][1]["personal"] = "garbage"                                   # not a dict: unmarked
_up["days"][1]["bulk"] = {"intraday": "2026-10-01"}                      # a bulk mark is no personal mark and must survive
_up["days"][2]["personal"] = {"fetched": ""}                             # an empty mark counts as unmarked
_up_orig = json.loads(json.dumps(_up))
_up_sum_before = quality._compute_checksum(_up)
_up_asked = [date(2019, 1, 1), "2019-01-02", "2019-01-03", "2030-01-01"]
check("unmarked_personal_days: lists the days with an entry and no mark (a non-dict, an empty fetched), sorted; a marked day and a day without an entry are not listed",
      quality.unmarked_personal_days(_up, _up_asked) == ["2019-01-02", "2019-01-03"])
check("unmarked_personal_days: only looks (the log is unchanged), an empty list and nothing asked give []",
      _up == _up_orig and quality.unmarked_personal_days(_up, []) == [] and quality.unmarked_personal_days({"days": []}, _up_asked) == [])
check("unmarked_personal_days: a day that is not asked for is not listed", quality.unmarked_personal_days(_up, ["2019-01-02"]) == ["2019-01-02"])
check("unmarked_personal_days: sorted by date even when the entries of the log are not; a day listed twice or two entries of a day are listed once",
      quality.unmarked_personal_days({"days": [{"date": "2019-03-01"}, {"date": "2019-01-01"}, {"date": "2019-01-01"}, {"date": "2019-02-01"}]},
                                     ["2019-03-01", "2019-01-01", date(2019, 1, 1), "2019-02-01"]) == ["2019-01-01", "2019-02-01", "2019-03-01"])
_up_many = [f"2019-{m:02d}-{d:02d}" for m in (1, 2, 3, 4) for d in (3, 9, 15, 21, 27)]
_up_many_r = quality.unmarked_personal_days({"days": [{"date": x} for x in reversed(_up_many)]}, _up_many)
check("unmarked_personal_days: 20 days in a log of reversed order come back as a sorted list (a set or an unsorted list would not match for any hash seed)",
      type(_up_many_r) is list and _up_many_r == sorted(_up_many))
check("unmarked_personal_days: a bulk mark does not count as a personal mark",
      quality.unmarked_personal_days({"days": [{"date": "2019-05-05", "bulk": {"intraday": "2026-01-01"}}]}, ["2019-05-05"]) == ["2019-05-05"])
check("unmarked_personal_days: an item of the log's days that is no dict is ignored, it never crashes",
      quality.unmarked_personal_days({"days": ["x", None, {"date": "2019-06-06"}]}, ["2019-06-06"]) == ["2019-06-06"])
_up_ok = True
for _up_bad_days in ({"a": 1}, None, "text", 5):
    try:
        quality.unmarked_personal_days({"days": _up_bad_days}, ["2019-01-01"])
        _up_ok = False
    except TypeError:
        pass
check("unmarked_personal_days: a log whose 'days' is not a list (dict, None, text, number) raises TypeError", _up_ok)
_up_bad = [_dt_pd.datetime(2026, 1, 1, 10, 0),"2026-W01-1", "20260101", " 2026-01-01", "", None, 3, b"2026-01-01", "2026-02-30"]
with patch.object(sys.modules["quality._maint"], "log") as _up_log:
    _up_br = quality.unmarked_personal_days({"days": [{"date": "2026-01-01"}]}, _up_bad)
_up_msg = " ".join(str(c.args[0]) for c in _up_log.warning.call_args_list)
check("unmarked_personal_days: items that are no calendar day are skipped (nothing listed) and logged once with the number only",
      _up_br == [] and _up_log.warning.call_count == 1 and "9" in _up_msg and "2026-W01-1" not in _up_msg and "2026-02-30" not in _up_msg)
with patch.object(sys.modules["quality._maint"], "log") as _up_log2:
    quality.unmarked_personal_days({"days": [{"date": "2019-01-01"}]}, ["2019-01-01"])
check("unmarked_personal_days: nothing is logged when nothing is skipped", _up_log2.warning.call_count == 0)
with patch.object(sys.modules["quality._io"], "_save_quality_log") as _up_sv:
    _up_n = quality.catch_up_personal_days(_up, _up_asked)
    check("catch_up_personal_days: marks the unmarked days and returns their number (2); the day without an entry is not created",
          _up_n == 2 and len(_up["days"]) == 3 and [e["date"] for e in _up["days"]] == [e["date"] for e in _up_orig["days"]])
    check("catch_up_personal_days: the marks are {'fetched': today} and last_checked is today",
          _up["days"][1]["personal"] == {"fetched": _tl_today} and _up["days"][2]["personal"] == {"fetched": _tl_today}
          and _up["days"][1]["last_checked"] == _tl_today and _up["days"][2]["last_checked"] == _tl_today)
    check("catch_up_personal_days: a day that was marked already keeps its mark, its other keys and its last_checked (the cache is not made to read it again)",
          _up["days"][0] == _up_orig["days"][0])
    check("catch_up_personal_days: nothing but personal and last_checked changes (the bulk mark stays), the log checksum stays the same",
          all({k: v for k, v in a.items() if k not in ("personal", "last_checked")} == {k: v for k, v in b.items() if k not in ("personal", "last_checked")}
              for a, b in zip(_up["days"], _up_orig["days"]))
          and _up["days"][1]["bulk"] == {"intraday": "2026-10-01"} and quality._compute_checksum(_up) == _up_sum_before)
    _up_snap = json.loads(json.dumps(_up))
    check("catch_up_personal_days: a second call marks nothing and changes nothing (idempotent)",
          quality.catch_up_personal_days(_up, _up_asked) == 0 and _up == _up_snap)
    check("catch_up_personal_days: an empty list marks nothing", quality.catch_up_personal_days(_up, []) == 0 and _up == _up_snap)
    check("catch_up_personal_days: never saves the log (the caller saves once)", _up_sv.call_count == 0)
_up_ok = True
for _up_bad_days in ({"a": 1}, None, "text", 5):
    try:
        quality.catch_up_personal_days({"days": _up_bad_days}, ["2019-01-01"])
        _up_ok = False
    except TypeError:
        pass
check("catch_up_personal_days: a log whose 'days' is not a list raises TypeError", _up_ok)

# record_personal_entries (v1.7.9.4, P3c-2a) — the entry of a day only the personal store holds; never changes an existing entry
import inspect as _inspect_pe
_pe_yesterday = date.fromordinal(date.today().toordinal() - 1)


def _pe_item(day, label="high", fields=None):
    return {"day": day, "label": label, "fields": fields}


_pe = json.loads(json.dumps(_tl_orig))
_pe_n = len(_pe["days"])
_pe_fields = {"steps": "high", "_downgrade_reasons": {"sleep": "x"}}
_pe_fields_before = json.loads(json.dumps(_pe_fields))
with patch.object(sys.modules["quality._io"], "_save_quality_log") as _pe_sv:
    _pe_r = quality.record_personal_entries(_pe, [_pe_item("2030-01-01", "high", _pe_fields)])
    _pe_new = _pe["days"][-1]
    check("record_personal_entries: a day without an entry is created, the result says created 1",
          _pe_r == {"created": 1, "existing": 0, "skipped": 0} and len(_pe["days"]) == _pe_n + 1 and _pe_new["date"] == "2030-01-01")
    check("record_personal_entries: source personal, write False, label and reason as given, recheck False, attempts 0, last_checked today, no device",
          _pe_new["source"] == "personal" and _pe_new["write"] is False and _pe_new["quality"] == "high"
          and _pe_new["reason"] == "Quality: high \u2014 Personal API" and _pe_new["recheck"] is False and _pe_new["attempts"] == 0
          and _pe_new["last_checked"] == _tl_today and _pe_new["last_attempt"] is None
          and _pe_new["device_id"] is None and _pe_new["device_name"] == "")
    check("record_personal_entries: no validator keys, no personal mark (that is record_personal_days), no bulk mark",
          not any(k in _pe_new for k in ("validator_result", "validator_issues", "validator_schema_version", "personal", "bulk", "backfilled_fields")))
    check("record_personal_entries: fields are a copy; the downgrade reasons go to field_downgrades; the caller's dict is not changed",
          _pe_new["fields"] == {"steps": "high"} and _pe_new["field_downgrades"] == {"sleep": "x"}
          and _pe_fields == _pe_fields_before and _pe_new["fields"] is not _pe_fields)
    check("record_personal_entries: the older entries are not touched", _pe["days"][:_pe_n] == _tl_orig["days"])

    _pe2 = {"days": []}
    quality.record_personal_entries(_pe2, [_pe_item(_pe_yesterday, "standard", {"steps": "standard"}), _pe_item("2019-01-02", "high", None)])
    check("record_personal_entries: a standard day of yesterday gets recheck False (prev_high False), a date object is as good as the ISO text",
          _pe2["days"][0]["date"] == _pe_yesterday.isoformat() and _pe2["days"][0]["quality"] == "standard"
          and _pe2["days"][0]["recheck"] is False and quality.recheck_is_open(_pe2["days"][0]) is False)
    check("record_personal_entries: fields None gives an entry without a fields key", "fields" not in _pe2["days"][1])

    # an entry that exists stays exactly as it is, whatever its source, label or age
    _pe_ex = {"days": [
        {"date": "2019-01-01", "quality": "failed", "source": "api", "write": False, "recheck": True, "attempts": 2,
         "last_checked": "2020-01-01", "last_attempt": "2020-01-01T10:00:00", "device_id": None, "device_name": ""},
        {"date": "2019-01-02", "quality": "high", "source": "bulk", "write": False, "recheck": False, "attempts": 0,
         "last_checked": "2020-01-02", "last_attempt": None, "device_id": "d1", "device_name": "W", "fields": {"steps": "high"}},
        {"date": "2019-01-03", "quality": "standard", "source": "personal", "write": False, "recheck": False, "attempts": 0,
         "last_checked": "2020-01-03", "last_attempt": None, "device_id": None, "device_name": ""}]}
    _pe_ex_orig = json.loads(json.dumps(_pe_ex))
    _pe_ex_r = quality.record_personal_entries(_pe_ex, [_pe_item("2019-01-01", "high", {"a": "high"}), _pe_item("2019-01-02", "standard", {}),
                                                        _pe_item("2019-01-03", "high", {"b": "high"})])
    check("record_personal_entries: existing entries (failed/api, high/bulk, standard/personal) stay byte-equal, counted as existing 3",
          _pe_ex_r == {"created": 0, "existing": 3, "skipped": 0} and _pe_ex == _pe_ex_orig)

    # what is skipped
    _pe3 = {"days": []}
    _pe_bad_items = [_pe_item("2019-01-01", "failed"), _pe_item("2019-01-02", "low"), _pe_item("2019-01-03", None), _pe_item("2019-01-04", ""),
                     _pe_item("2019-01-05", 5), _pe_item("2019-01-06", ["high"]), _pe_item("2019-01-07", "HIGH"),
                     _pe_item("2019-01-08", "high", ["x"]), _pe_item("2019-01-09", "high", "x"),
                     _pe_item(_dt_pd.datetime(2026, 1, 1, 10, 0)), _pe_item("2026-W01-1"), _pe_item("20260101"), _pe_item(" 2026-01-01"),
                     _pe_item("2026-1-1"), _pe_item("2026-02-30"), _pe_item(None), _pe_item(20260101), _pe_item(b"2026-01-01"),
                     "2019-01-10", None, 7, ["2019-01-11", "high"], {"label": "high"}, {"day": "2019-01-12"}]
    with patch.object(sys.modules["quality._maint"], "log") as _pe_log:
        _pe3_r = quality.record_personal_entries(_pe3, _pe_bad_items)
    check("record_personal_entries: a label but high/standard, fields neither dict nor None, a day that is no calendar day and an item that is no dict are all skipped (%d), nothing is created" % len(_pe_bad_items),
          _pe3_r == {"created": 0, "existing": 0, "skipped": len(_pe_bad_items)} and _pe3 == {"days": []})
    _pe_msg = " ".join(str(c.args[0]) for c in _pe_log.warning.call_args_list)
    check("record_personal_entries: the skip is logged once, with the number and without any of the values",
          _pe_log.warning.call_count == 1 and str(len(_pe_bad_items)) in _pe_msg and "2026-W01-1" not in _pe_msg and "2026-02-30" not in _pe_msg)
    with patch.object(sys.modules["quality._maint"], "log") as _pe_log2:
        quality.record_personal_entries({"days": []}, [_pe_item("2019-01-01")])
    check("record_personal_entries: nothing is logged when nothing is skipped", _pe_log2.warning.call_count == 0)

    # a day listed twice is handled once, the first item wins; a generator is accepted; an empty list changes nothing
    _pe4 = {"days": [{"date": "2019-01-05", "quality": "high", "source": "api"}]}
    _pe4_r = quality.record_personal_entries(_pe4, (i for i in [_pe_item(date(2019, 1, 1), "high", {"a": "high"}), _pe_item("2019-01-01", "standard", {"a": "standard"}),
                                                                 _pe_item("2019-01-05"), _pe_item(date(2019, 1, 5))]))
    check("record_personal_entries: a day listed twice is created once (the first item wins), an existing day listed twice counts once",
          _pe4_r == {"created": 1, "existing": 1, "skipped": 0} and len(_pe4["days"]) == 2
          and _pe4["days"][1]["date"] == "2019-01-01" and _pe4["days"][1]["quality"] == "high" and _pe4["days"][1]["fields"] == {"a": "high"})
    check("record_personal_entries: an empty list creates nothing and reports nothing",
          quality.record_personal_entries({"days": []}, []) == {"created": 0, "existing": 0, "skipped": 0})
    _pe_again = quality.record_personal_entries(_pe4, [_pe_item("2019-01-01", "high", {"a": "high"})])
    check("record_personal_entries: a second call with the same day creates nothing (idempotent)",
          _pe_again == {"created": 0, "existing": 1, "skipped": 0} and len(_pe4["days"]) == 2)

    # the first VALID item of a day wins (an invalid item never blocks a later valid one); bad items after good ones are skipped too
    _pe5 = {"days": []}
    _pe5_r = quality.record_personal_entries(_pe5, [_pe_item("2019-02-01", "failed"), _pe_item("2019-02-01", "standard", {"a": "standard"}),
                                                    _pe_item("2019-02-02", "high", {"b": "high"}), _pe_item("2019-02-03", "failed"),
                                                    _pe_item("2019-02-04", "low"), _pe_item("2019-02-05", "high", ["x"])])
    check("record_personal_entries: an invalid first item does not block a valid second one of the same day; a bad label or bad fields after a good item are skipped",
          _pe5_r == {"created": 2, "existing": 0, "skipped": 4} and [e["date"] for e in _pe5["days"]] == ["2019-02-01", "2019-02-02"]
          and _pe5["days"][0]["quality"] == "standard" and _pe5["days"][0]["fields"] == {"a": "standard"})
    _pe_std = {"steps": "standard"}
    _pe6 = {"days": []}
    quality.record_personal_entries(_pe6, [_pe_item("2019-02-06", "standard", _pe_std)])
    check("record_personal_entries: the fields of a standard day are a copy too (not the caller's dict)",
          _pe6["days"][0]["fields"] == _pe_std and _pe6["days"][0]["fields"] is not _pe_std)

    # a log whose days is missing or not a list raises TypeError, nothing else is touched
    _pe_ok = True
    for _pe_bad_log in ({"a": 1}, {"days": None}, {"days": {"a": 1}}, {"days": "2019-01-01"}, {"days": 5}, None, [], "x"):
        try:
            quality.record_personal_entries(_pe_bad_log, [_pe_item("2019-01-01")])
        except TypeError:
            pass
        else:
            _pe_ok = False
            break
    check("record_personal_entries: a log without days, with days that is no list, or that is no dict raises TypeError", _pe_ok)
    _pe_src = _inspect_pe.getsource(quality.record_personal_entries).split('"""')[2]     # the code after the docstring
    check("record_personal_entries: never saves (the caller saves once) and never takes the lock",
          _pe_sv.call_count == 0 and "QUALITY_LOCK" not in _pe_src and "_save_quality_log" not in _pe_src)

# the entry survives save and load as a normal entry, the log is not flagged as damaged, and the mark of the personal store can be put on it
with _isolated_log_env("personal_entry_survives"):
    _pel = {"first_day": "2019-01-01", "devices": [], "days": []}
    quality.record_personal_entries(_pel, [_pe_item("2019-01-01", "high", {"steps": "high"})])
    _pel_sum = quality._compute_checksum(_pel)
    quality._save_quality_log(_pel)
    _pel_loaded = quality._load_quality_log()
    check("record_personal_entries: the entry survives save and load, the log is not flagged as damaged, the checksum is the stored one",
          len(_pel_loaded["days"]) == 1 and _pel_loaded["days"][0]["source"] == "personal" and _pel_loaded["days"][0]["write"] is False
          and _pel_loaded["integrity_warnings"] == [] and _pel_loaded["_checksum"] == _pel_sum)
    check("record_personal_entries: record_personal_days marks the new entry afterwards (the order the finish step uses)",
          quality.record_personal_days(_pel_loaded, ["2019-01-01"]) == {"marked": 1, "no_entry": 0, "skipped": 0}
          and _pel_loaded["days"][0]["personal"] == {"fetched": _tl_today})

# E17: a per-day field the log does not know survives load, save and the regular upsert
with _isolated_log_env("bulk_field_e17"):
    _e17 = {"first_day": "2019-01-01", "devices": [], "days": [
        {"date": "2019-01-01", "quality": "high", "source": "api", "write": True, "recheck": False, "attempts": 0,
         "last_checked": "2024-01-01", "last_attempt": None, "fields": {}, "device_id": None, "device_name": ""}]}
    quality.record_bulk_intraday(_e17, ["2019-01-01"])
    _e17_sum = quality._compute_checksum(_e17)
    quality._save_quality_log(_e17)
    _e17_loaded = quality._load_quality_log()
    check("E17: the bulk field survives save and load, the log is not flagged as damaged",
          _e17_loaded["days"][0]["bulk"] == {"intraday": _tl_today} and _e17_loaded["integrity_warnings"] == [])
    check("E17: the stored checksum is the one computed without the field", _e17_loaded["_checksum"] == _e17_sum)
    quality.record_attempt(_e17_loaded, date(2019, 1, 1), "high", "again", written=True, source="api")
    quality._save_quality_log(_e17_loaded)
    check("E17: a later regular upsert of the same day keeps the bulk field",
          quality._load_quality_log()["days"][0]["bulk"] == {"intraday": _tl_today})


# ── 4e. assess_quality_fields, get_archive_stats, scan, field hash ────────────
section("4e. garmin_quality — assess, archive stats, scan, field hash")

# quality 'standard' from user_summary alone
check("assess_quality: user_summary without steps/resting HR -> standard",
      quality.assess_quality({"user_summary": {"somethingElse": 1}}) == "standard")

# per-field labels for the branches that were never exercised
_ASSESS_CASES = [
    ("heart_rates low",        {"heart_rates": {"other": 1}},                              "heart_rates", "low"),
    ("sleep low",              {"sleep": {"other": 1}},                                    "sleep", "low"),
    ("hrv medium",             {"hrv": {"hrvSummary": {"lastNightAvg": 50}}},              "hrv", "medium"),
    ("hrv low",                {"hrv": {"other": 1}},                                      "hrv", "low"),
    ("spo2 high",              {"spo2": {"spO2HourlyAverages": [[1740787200000, 97],
                                                                  [1740790800000, 96]]}}, "spo2", "high"),
    ("spo2 low",               {"spo2": {"other": 1}},                                     "spo2", "low"),
    ("stats low",              {"stats": {"other": 1}},                                    "stats", "low"),
    ("steps low (empty list)", {"steps": []},                                              "steps", "low"),
    ("body_battery low",       {"body_battery": {"other": 1}},                             "body_battery", "low"),
    ("respiration low",        {"respiration": {"other": 1}},                              "respiration", "low"),
    ("training_status low",    {"training_status": {"other": 1}},                          "training_status", "low"),
    ("training_readiness low", {"training_readiness": {"other": 1}},                       "training_readiness", "low"),
    ("max_metrics low",        {"max_metrics": {"other": 1}},                              "max_metrics", "low"),
]
for _label, _raw, _field, _want in _ASSESS_CASES:
    _got = quality.assess_quality_fields(_raw)[_field]
    check(f"assess_quality_fields: {_label} -> {_want}", _got == _want)

# get_archive_stats
with _isolated_log_env("stats"):
    _p = _TMPDIR / "iso_stats" / "stats_input.json"
    _p.write_text(json.dumps({"x": 1}), encoding="utf-8")
    s = quality.get_archive_stats(quality_log_path=_p)
    check("get_archive_stats: file without 'days' -> empty stats",
          s["total"] == 0 and s["date_min"] is None)
    s = quality.get_archive_stats(quality_log_path=_TMPDIR / "iso_stats" / "missing.json")
    check("get_archive_stats: missing file -> empty stats, no crash",
          s["total"] == 0 and s["coverage_pct"] is None)
    with patch("quality._io._load_quality_log", side_effect=RuntimeError("boom")):
        s = quality.get_archive_stats()
    check("get_archive_stats: default path with a failing loader -> empty stats, no crash",
          s["total"] == 0 and s["coverage_pct"] is None)

    _put_log({"first_day": None, "devices": [],
              "days": [{"date": "2024-01-01", "quality": "high", "source": "api"},
                       {"date": "2024-01-02", "quality": "failed", "source": "bulk"}]})
    s = quality.get_archive_stats()
    check("get_archive_stats: default path reads the quality log",
          s["total"] == 2 and s["high"] == 1 and s["failed"] == 1
          and s["last_api"] == "2024-01-01" and s["last_bulk"] == "2024-01-02")

    _p.write_text(json.dumps({"first_day": "2024-01-01", "days": [
        {"date": "2024-01-10", "quality": "high"},
        {"date": "2024-01-12", "quality": "high"}]}), encoding="utf-8")
    s = quality.get_archive_stats(quality_log_path=_p)
    check("get_archive_stats: an earlier first_day widens the range (missing days counted)",
          s["missing"] == 10 and s["coverage_pct"] == 17)

    _p.write_text(json.dumps({"days": [
        {"date": "2024-01-02", "quality": "high"},
        {"date": "not-a-date", "quality": "high"}]}), encoding="utf-8")
    s = quality.get_archive_stats(quality_log_path=_p)
    check("get_archive_stats: an invalid date -> no crash, coverage left empty",
          s["total"] == 2 and s["coverage_pct"] is None and s["missing"] is None)

# get_low_quality_dates / _backfill_quality_log
with _isolated_log_env("scan"):
    check("get_low_quality_dates: missing folder -> {}",
          quality.get_low_quality_dates(cfg.RAW_DIR) == {})
    check("_backfill_quality_log: missing raw folder -> 0",
          _q_backfill({"days": []}) == 0)

    cfg.RAW_DIR.mkdir(parents=True)
    (cfg.RAW_DIR / "garmin_raw_2024-07-02.json").write_text("{}", encoding="utf-8")        # failed content, known
    (cfg.RAW_DIR / "garmin_raw_2024-07-03.json").write_text("{bad json", encoding="utf-8")  # corrupt
    (cfg.RAW_DIR / "garmin_raw_2024-07-04.json").write_text("{}", encoding="utf-8")        # failed content, new
    (cfg.RAW_DIR / "garmin_raw_2024-07-05.json").write_text(
        json.dumps({"stats": {"totalSteps": 1000}}), encoding="utf-8")                     # standard, new
    (cfg.RAW_DIR / "garmin_raw_not-a-date.json").write_text("{}", encoding="utf-8")        # bad name
    found = quality.get_low_quality_dates(cfg.RAW_DIR, known_dates={date(2024, 7, 2)})
    check("get_low_quality_dates: only the new failed file is reported",
          found == {date(2024, 7, 4): "failed"})

    _bd = {"days": [{"date": "2024-07-02", "quality": "failed"}]}
    _added = _q_backfill(_bd)
    check("_backfill_quality_log: new days added, known/bad-name/corrupt files skipped",
          _added == 2 and sorted(e["date"] for e in _bd["days"])
          == ["2024-07-02", "2024-07-04", "2024-07-05"])
    check("_backfill_quality_log: added entries are marked source 'legacy'",
          all(e["source"] == "legacy" for e in _bd["days"] if e["date"] != "2024-07-02"))

# field hash for values json cannot serialise
_circular = []
_circular.append(_circular)
_hash_a = _q_hash_field({(1, 2): "tuple key"})
check("_hash_field: unserialisable value (tuple key) -> 64-char hex digest, deterministic",
      len(_hash_a) == 64 and _hash_a == _q_hash_field({(1, 2): "tuple key"}))
check("_hash_field: circular value -> 64-char hex digest, no crash",
      len(_q_hash_field(_circular)) == 64)


# ══════════════════════════════════════════════════════════════════════════════
#  A. garmin_quality — Checksum + Backup-Trigger (v1.5.1)
# ══════════════════════════════════════════════════════════════════════════════
section("A. garmin_quality — Checksum + Backup-Trigger (v1.5.1)")
import garmin_quality as quality_a
importlib.reload(quality_a)

# _compute_checksum — deterministisch bei gleichen Daten
_days_a = [
    {"date": "2024-01-02", "quality": "high",   "reason": "ok"},
    {"date": "2024-01-01", "quality": "medium",  "reason": "ok"},
]
_data_a = {"first_day": "2024-01-01", "devices": [], "days": _days_a}
_cs1 = quality_a._compute_checksum(_data_a)
_cs2 = quality_a._compute_checksum(_data_a)
check("checksum: deterministic",            _cs1 == _cs2)
check("checksum: is string",                isinstance(_cs1, str))
check("checksum: 64 hex chars (SHA-256)",   len(_cs1) == 64)

# _save_quality_log — sortiert days nach date, speichert _checksum
_data_save = {
    "first_day": "2024-01-01", "devices": [], "days": [
        {"date": "2024-01-03", "quality": "high",   "source": "api",    "reason": "ok"},
        {"date": "2024-01-01", "quality": "medium", "source": "api",    "reason": "ok"},
        {"date": "2024-01-02", "quality": "low",    "source": "legacy", "reason": "ok"},
    ]
}
quality_a._save_quality_log(_data_save, skip_backup=True)
check("save: file exists",                  cfg.QUALITY_LOG_FILE.exists())
_saved = json.loads(cfg.QUALITY_LOG_FILE.read_text(encoding="utf-8"))
check("save: days sorted by date",          [e["date"] for e in _saved["days"]] == ["2024-01-01", "2024-01-02", "2024-01-03"])
check("save: _checksum stored",             "_checksum" in _saved)
check("save: _checksum is string",          isinstance(_saved["_checksum"], str))

# _load_quality_log — integrity_warnings leer wenn Checksum passt
_loaded_ok = quality_a._load_quality_log()
check("load: integrity_warnings key present",   "integrity_warnings" in _loaded_ok)
check("load: no warnings on clean log",         _loaded_ok["integrity_warnings"] == [])

# Checksum manipulieren → Mismatch → integrity_warnings nicht leer
_tampered = json.loads(cfg.QUALITY_LOG_FILE.read_text(encoding="utf-8"))
_tampered["_checksum"] = "000000deadbeef"
cfg.QUALITY_LOG_FILE.write_text(json.dumps(_tampered, indent=2), encoding="utf-8")
_loaded_mismatch = quality_a._load_quality_log()
check("load: mismatch → integrity_warnings not empty",
      len(_loaded_mismatch.get("integrity_warnings", [])) > 0)

# skip_backup=True unterdrückt Backup-Trigger
_triggered = []
import unittest.mock as _mock
with _mock.patch.dict("sys.modules", {"garmin_backup": _mock.MagicMock(backup_quality_log=lambda: _triggered.append(1))}):
    quality_a._save_quality_log(_data_save, skip_backup=True)
check("save: skip_backup=True → no backup call",  len(_triggered) == 0)

# skip_backup=False triggert Backup
_triggered2 = []
_mock_backup = _mock.MagicMock()
_mock_backup.backup_quality_log = lambda: _triggered2.append(1)
with _mock.patch.dict("sys.modules", {"garmin_backup": _mock_backup}):
    quality_a._save_quality_log(_data_save, skip_backup=False)
check("save: skip_backup=False → backup called",  len(_triggered2) == 1)

# get_archive_stats — integrity_warnings weitergereicht
_stats_a = quality_a.get_archive_stats(cfg.QUALITY_LOG_FILE)
check("get_archive_stats: integrity_warnings key present",
      "integrity_warnings" in _stats_a)
check("get_archive_stats: integrity_warnings is list",
      isinstance(_stats_a["integrity_warnings"], list))

# ══════════════════════════════════════════════════════════════════════════════
#  4m. garmin_quality._assess — every field and every boundary (v1.7.4.0.3)
#      Table of raw inputs and the COMPLETE expected result of
#      assess_quality_fields() (all 14 fields plus _downgrade_reasons when
#      expected). Closes the survivors of the mutation test.
# ══════════════════════════════════════════════════════════════════════════════
section("4m. garmin_quality._assess — field assessment table")

_KF4M = quality.KNOWN_FIELDS
_DG4M = "_downgrade_reasons"
_PL4M = "array present, not parseable as [ts,val]"
_BB4M = "array present, not parseable as [ts,status,val]"


def _exp4m(over=None, dg=None):
    e = {f: "failed" for f in _KF4M}
    e.update(over or {})
    if dg:
        e[_DG4M] = dg
    return e


_CASES4M = []          # (name, raw, expected)


def _case4m(name, raw, over=None, dg=None):
    _CASES4M.append((name, raw, _exp4m(over, dg)))


# -- the four intraday fields share one shape: array / aggregate / dict / nothing ---------------------------------------
for _f, _arr, _agg in (("heart_rates", "heartRateValues", "restingHeartRate"),
                       ("stress", "stressValuesArray", "averageStressLevel"),
                       ("spo2", "spO2HourlyAverages", "averageSpO2"),
                       ("respiration", "respirationValuesArray", "avgWakingRespirationValue")):
    _case4m(f"{_f}: one parseable value -> high", {_f: {_arr: [[0, 5]]}}, {_f: "high"})
    _case4m(f"{_f}: two parseable values -> high", {_f: {_arr: [[0, 5], [1, 6]]}}, {_f: "high"})
    _case4m(f"{_f}: array and aggregate -> high", {_f: {_arr: [[0, 5]], _agg: 7}}, {_f: "high"})
    _case4m(f"{_f}: empty array + aggregate -> medium, no downgrade reason",
            {_f: {_arr: [], _agg: 5}}, {_f: "medium"})
    _case4m(f"{_f}: empty array alone -> low, no downgrade reason", {_f: {_arr: []}}, {_f: "low"})
    _case4m(f"{_f}: unparseable array + aggregate -> medium with downgrade reason",
            {_f: {_arr: ["x"], _agg: 5}}, {_f: "medium"}, {_f: _PL4M})
    _case4m(f"{_f}: unparseable array alone -> low with downgrade reason",
            {_f: {_arr: [[0]]}}, {_f: "low"}, {_f: _PL4M})
    _case4m(f"{_f}: aggregate only -> medium", {_f: {_agg: 5}}, {_f: "medium"})
    _case4m(f"{_f}: aggregate 0 counts as present -> medium", {_f: {_agg: 0}}, {_f: "medium"})
    _case4m(f"{_f}: other keys only -> low", {_f: {"x": 1}}, {_f: "low"})
    _case4m(f"{_f}: empty dict -> failed", {_f: {}}, {})
    _case4m(f"{_f}: text instead of a dict -> failed", {_f: "abc"}, {})
    _case4m(f"{_f}: list instead of a dict -> failed", {_f: [1]}, {})
    _case4m(f"{_f}: absent -> failed", {}, {})

# -- sleep, hrv ------------------------------------------------------------------------------------------------------------
_case4m("sleep: one level -> high", {"sleep": {"sleepLevels": [{"x": 1}]}}, {"sleep": "high"})
_case4m("sleep: empty levels alone -> low", {"sleep": {"sleepLevels": []}}, {"sleep": "low"})
_case4m("sleep: empty levels + total sleep time -> medium",
        {"sleep": {"sleepLevels": [], "dailySleepDTO": {"sleepTimeSeconds": 28800}}}, {"sleep": "medium"})
_case4m("sleep: sleep time 0 counts as present -> medium",
        {"sleep": {"dailySleepDTO": {"sleepTimeSeconds": 0}}}, {"sleep": "medium"})
_case4m("sleep: levels beat the aggregate -> high",
        {"sleep": {"sleepLevels": [1], "dailySleepDTO": {"sleepTimeSeconds": 1}}}, {"sleep": "high"})
_case4m("sleep: other keys only -> low", {"sleep": {"x": 1}}, {"sleep": "low"})
_case4m("sleep: empty dict -> failed", {"sleep": {}}, {})
_case4m("sleep: text -> failed", {"sleep": "abc"}, {})
_case4m("sleep: list -> failed", {"sleep": [1]}, {})
_case4m("hrv: last night average -> medium", {"hrv": {"hrvSummary": {"lastNightAvg": 47}}}, {"hrv": "medium"})
_case4m("hrv: last night average 0 -> medium", {"hrv": {"hrvSummary": {"lastNightAvg": 0}}}, {"hrv": "medium"})
_case4m("hrv: empty summary -> low", {"hrv": {"hrvSummary": {}}}, {"hrv": "low"})
_case4m("hrv: other keys only -> low", {"hrv": {"x": 1}}, {"hrv": "low"})
_case4m("hrv: empty dict -> failed", {"hrv": {}}, {})
_case4m("hrv: text -> failed", {"hrv": "abc"}, {})
_case4m("hrv: list -> failed", {"hrv": [1]}, {})

# -- stats and steps ----------------------------------------------------------------------------------------------------------
_case4m("stats: total steps in stats -> stats medium, steps medium",
        {"stats": {"totalSteps": 100}}, {"stats": "medium", "steps": "medium"})
_case4m("stats: total steps in user_summary -> stats medium, steps medium",
        {"user_summary": {"totalSteps": 100}}, {"stats": "medium", "steps": "medium"})
_case4m("stats: 0 steps counts as present", {"stats": {"totalSteps": 0}}, {"stats": "medium", "steps": "medium"})
_case4m("stats: other keys in stats -> low", {"stats": {"x": 1}}, {"stats": "low"})
_case4m("stats: other keys in user_summary -> low", {"user_summary": {"x": 1}}, {"stats": "low"})
_case4m("stats: text in stats -> failed", {"stats": "abc"}, {})
_case4m("stats: text in user_summary -> failed", {"user_summary": "abc"}, {})
_case4m("stats: text in both -> failed", {"stats": "abc", "user_summary": "def"}, {})
_case4m("stats: empty stats + filled user_summary -> low", {"stats": {}, "user_summary": {"x": 1}}, {"stats": "low"})
_case4m("stats: filled stats + empty user_summary -> low", {"stats": {"x": 1}, "user_summary": {}}, {"stats": "low"})
_case4m("stats: text stats + filled user_summary -> low", {"stats": "abc", "user_summary": {"x": 1}}, {"stats": "low"})
_case4m("stats: filled stats + text user_summary -> low", {"stats": {"x": 1}, "user_summary": "def"}, {"stats": "low"})
_case4m("steps: one intraday bin -> high", {"steps": [{"a": 1}]}, {"steps": "high"})
_case4m("steps: two bins -> high", {"steps": [1, 2]}, {"steps": "high"})
_case4m("steps: intraday beats the aggregate -> high",
        {"steps": [1], "stats": {"totalSteps": 5}}, {"steps": "high", "stats": "medium"})
_case4m("steps: empty list alone -> low", {"steps": []}, {"steps": "low"})
_case4m("steps: empty list + total steps -> medium",
        {"steps": [], "stats": {"totalSteps": 5}}, {"steps": "medium", "stats": "medium"})
_case4m("steps: text -> failed", {"steps": "abc"}, {})
_case4m("steps: dict -> failed", {"steps": {"a": 1}}, {})

# Pin of the actual state (concept 10.8, P3.6): a scaffold array of intraday bins without a measured value counts
# as "high" for the steps field, because the label only asks "list not empty". This does not say it is right; a
# change of the label is its own step and turns these checks red on purpose.
_SK4M = [{"startGMT": "2024-01-01T08:00:00.0", "endGMT": "2024-01-01T08:15:00.0", "steps": 0, "pushes": 0}] * 95
_SKN4M = [{"startGMT": "2024-01-01T08:00:00.0", "endGMT": "2024-01-01T08:15:00.0", "steps": None, "pushes": None}] * 95
_case4m("steps scaffold: 95 bins with 0 steps -> high (pin of the actual state, concept 10.8)",
        {"steps": _SK4M}, {"steps": "high"})
_case4m("steps scaffold: 95 bins with None -> high (pin of the actual state, concept 10.8)",
        {"steps": _SKN4M}, {"steps": "high"})
_case4m("steps scaffold + total steps 0 -> steps high, stats medium (pin of the actual state, concept 10.8)",
        {"steps": _SK4M, "stats": {"totalSteps": 0}}, {"steps": "high", "stats": "medium"})

# -- body battery: own array, stress array, parseable as [ts, status, value] ---------------------------------------------------
_case4m("body_battery: one triplet -> high",
        {"body_battery": {"bodyBatteryValuesArray": [[0, "M", 50]]}}, {"body_battery": "high"})
_case4m("body_battery: two triplets -> high",
        {"body_battery": {"bodyBatteryValuesArray": [[0, "M", 50], [1, "M", 60]]}}, {"body_battery": "high"})
_case4m("body_battery: array inside the stress block -> high (stress itself stays low)",
        {"stress": {"bodyBatteryValuesArray": [[0, "M", 50]]}}, {"stress": "low", "body_battery": "high"})
_case4m("body_battery: two triplets inside the stress block -> high",
        {"stress": {"bodyBatteryValuesArray": [[0, "M", 50], [1, "M", 60]]}},
        {"stress": "low", "body_battery": "high"})
_case4m("body_battery: empty own array -> low, no downgrade reason",
        {"body_battery": {"bodyBatteryValuesArray": []}}, {"body_battery": "low"})
_case4m("body_battery: empty array inside the stress block -> failed, no downgrade reason",
        {"stress": {"bodyBatteryValuesArray": []}}, {"stress": "low"})
_case4m("body_battery: pairs instead of triplets -> low with downgrade reason",
        {"body_battery": {"bodyBatteryValuesArray": [[0, 1]]}}, {"body_battery": "low"}, {"body_battery": _BB4M})
_case4m("body_battery: text as value -> low with downgrade reason",
        {"body_battery": {"bodyBatteryValuesArray": [[0, "M", "x"]]}}, {"body_battery": "low"},
        {"body_battery": _BB4M})
_case4m("body_battery: unparseable array inside the stress block -> failed with downgrade reason",
        {"stress": {"bodyBatteryValuesArray": [[0, "M", "x"]]}}, {"stress": "low"}, {"body_battery": _BB4M})
_case4m("body_battery: parseable own array beats an unparseable stress array -> high",
        {"body_battery": {"bodyBatteryValuesArray": [[0, "M", 50]]},
         "stress": {"bodyBatteryValuesArray": [[0, 1]]}},
        {"stress": "low", "body_battery": "high"}, {})
_case4m("body_battery: parseable stress array beats an unparseable own array -> high",
        {"body_battery": {"bodyBatteryValuesArray": [[0, 1]]},
         "stress": {"bodyBatteryValuesArray": [[0, "M", 50]]}},
        {"stress": "low", "body_battery": "high"})
_case4m("body_battery: other keys only -> low", {"body_battery": {"x": 1}}, {"body_battery": "low"})
_case4m("body_battery: empty dict -> failed", {"body_battery": {}}, {})
_case4m("body_battery: text -> failed", {"body_battery": "abc"}, {})

# -- activities, training status, readiness, race predictions, max metrics -----------------------------------------------------
_case4m("activities: one -> high", {"activities": [{"a": 1}]}, {"activities": "high"})
_case4m("activities: empty list -> failed", {"activities": []}, {})
_case4m("activities: text -> failed", {"activities": "abc"}, {})
_case4m("activities: dict -> failed", {"activities": {"a": 1}}, {})
_case4m("training_status: latest status -> medium", {"training_status": {"latestTrainingStatus": 7}},
        {"training_status": "medium"})
_case4m("training_status: plain status -> medium", {"training_status": {"trainingStatus": 4}},
        {"training_status": "medium"})
_case4m("training_status: other keys only -> low", {"training_status": {"x": 1}}, {"training_status": "low"})
_case4m("training_status: empty dict -> failed", {"training_status": {}}, {})
_case4m("training_status: text -> failed", {"training_status": "abc"}, {})
_case4m("training_status: list -> failed", {"training_status": [1]}, {})
_case4m("training_readiness: score -> medium", {"training_readiness": {"score": 70}},
        {"training_readiness": "medium"})
_case4m("training_readiness: alternative score 0 -> medium", {"training_readiness": {"trainingReadinessScore": 0}},
        {"training_readiness": "medium"})
_case4m("training_readiness: other keys only -> low", {"training_readiness": {"x": 1}},
        {"training_readiness": "low"})
_case4m("training_readiness: empty dict -> failed", {"training_readiness": {}}, {})
_case4m("training_readiness: text -> failed", {"training_readiness": "abc"}, {})
_case4m("training_readiness: list -> failed", {"training_readiness": [1]}, {})
# v1.7.6.10: a snapshot endpoint — medium only when the answer carries the day's own calendarDate (it used to be
# medium for any filled dict, on every day that held a copy of the prediction of the day of the call)
_case4m("race_predictions: filled, dated like the day -> medium",
        {"date": "2025-06-10", "race_predictions": {"calendarDate": "2025-06-10", "time5K": 1500}},
        {"race_predictions": "medium"})
_case4m("race_predictions: filled, dated the next day -> failed",
        {"date": "2025-06-10", "race_predictions": {"calendarDate": "2025-06-11", "time5K": 1500}}, {})
_case4m("race_predictions: filled, dated an earlier day -> failed",
        {"date": "2025-06-10", "race_predictions": {"calendarDate": "2025-06-09", "time5K": 1500}}, {})
_case4m("race_predictions: filled, no calendarDate -> failed", {"date": "2025-06-10", "race_predictions": {"x": 1}}, {})
_case4m("race_predictions: calendarDate None on a day without date -> failed",
        {"race_predictions": {"calendarDate": None, "x": 1}}, {})
_case4m("race_predictions: empty dict -> failed", {"race_predictions": {}}, {})
_case4m("race_predictions: text -> failed", {"race_predictions": "abc"}, {})
_case4m("race_predictions: list -> failed", {"race_predictions": [1]}, {})
_case4m("max_metrics: precise value -> medium", {"max_metrics": {"vo2MaxPreciseValue": 50.1}},
        {"max_metrics": "medium"})
_case4m("max_metrics: generic precise value -> medium", {"max_metrics": {"generic": {"vo2MaxPreciseValue": 51}}},
        {"max_metrics": "medium"})
_case4m("max_metrics: other keys only -> low", {"max_metrics": {"x": 1}}, {"max_metrics": "low"})
_case4m("max_metrics: empty dict -> failed", {"max_metrics": {}}, {})
_case4m("max_metrics: text -> failed", {"max_metrics": "abc"}, {})
_case4m("max_metrics: list -> failed", {"max_metrics": [1]}, {})

_bad4m = []
for _name4m, _raw4m, _exp_4m in _CASES4M:
    _got4m = quality.assess_quality_fields(_raw4m)
    _ok4m = _got4m == _exp_4m
    check(f"4m fields — {_name4m}", _ok4m)
    if not _ok4m:
        _bad4m.append((_name4m, _got4m, _exp_4m))
check("4m fields: the table has one expected entry per known field in every case",
      all(set(e) - {_DG4M} == set(_KF4M) for _, _, e in _CASES4M) and len(_CASES4M) > 100)

# -- assess_quality: the top-level label ---------------------------------------------------------------------------------------------
for _name, _raw, _label in [
    ("one heart-rate value", {"heart_rates": {"heartRateValues": [[0, 60]]}}, "high"),
    ("two heart-rate values", {"heart_rates": {"heartRateValues": [[0, 60], [1, 61]]}}, "high"),
    ("empty heart-rate array alone", {"heart_rates": {"heartRateValues": []}}, "failed"),
    ("empty heart-rate array + steps", {"heart_rates": {"heartRateValues": []}, "stats": {"totalSteps": 1}},
     "standard"),
    ("one stress value", {"stress": {"stressValuesArray": [[0, 10]]}}, "high"),
    ("two stress values", {"stress": {"stressValuesArray": [[0, 10], [1, 11]]}}, "high"),
    ("empty stress array alone", {"stress": {"stressValuesArray": []}}, "failed"),
    ("text as stress", {"stress": "abc"}, "failed"),
    ("steps only in stats", {"stats": {"totalSteps": 5}}, "standard"),
    ("steps only in user_summary", {"user_summary": {"totalSteps": 5}}, "standard"),
    ("resting heart rate only in stats", {"stats": {"restingHeartRate": 50}}, "standard"),
    ("resting heart rate only in user_summary", {"user_summary": {"restingHeartRate": 50}}, "standard"),
    ("steps 0 counts as present", {"stats": {"totalSteps": 0}}, "standard"),
    ("other stats keys only", {"stats": {"x": 1}}, "standard"),
    ("other user_summary keys only", {"user_summary": {"x": 1}}, "standard"),
    ("nothing", {}, "failed"),
    ("text stats and user_summary", {"stats": "abc", "user_summary": "def"}, "failed"),
    # Pin of the actual state (concept 10.8, P3.6): the top-level label does not look at values either.
    ("steps scaffold alone (steps do not feed the top-level label)", {"steps": _SK4M}, "failed"),
    ("steps scaffold + total steps", {"steps": _SK4M, "stats": {"totalSteps": 0}}, "standard"),
    ("heart-rate array without a value", {"heart_rates": {"heartRateValues": [[0, None], [1, None]]}}, "high"),
    ("stress array without a value", {"stress": {"stressValuesArray": [[0, None]]}}, "high"),
    ("heart-rate flat list", {"heart_rates": {"heartRateValues": [60, 62]}}, "high"),
]:
    check(f"4m assess_quality — {_name} -> {_label}", quality.assess_quality(_raw) == _label)

# Pin of the actual state (concept 10.8, P3.6): the top-level label can be "high" while the field label of the same
# day already says "low" with a downgrade reason.
for _name, _raw, _field in [
    ("heart-rate array without a value", {"heart_rates": {"heartRateValues": [[0, None], [1, None]]}}, "heart_rates"),
    ("stress array without a value", {"stress": {"stressValuesArray": [[0, None]]}}, "stress"),
]:
    _fl = quality.assess_quality_fields(_raw)
    check(f"4m assess_quality — {_name}: day label high while the field label is low (pin, concept 10.8)",
          quality.assess_quality(_raw) == "high" and _fl[_field] == "low" and _field in _fl.get(_DG4M, {}))

# ══════════════════════════════════════════════════════════════════════════════
#  4n. garmin_quality._io — checksums, load migrations, device table, save and
#      defective-log formats (v1.7.4.0.3). Closes the survivors of the mutation test.
# ══════════════════════════════════════════════════════════════════════════════
section("4n. garmin_quality._io — checksums, migrations, device table, saves")
import hashlib as _hl4n
import zipfile as _zf4n
import quality._io as _qio
import garmin_backup as _gb4n


class _QLog:
    """Stands in for _qio.log and records (level, message)."""
    def __init__(self):
        self.calls = []

    def _add(self, level, msg):
        self.calls.append((level, msg))

    def info(self, msg, *a, **k):
        self._add("info", msg)

    def warning(self, msg, *a, **k):
        self._add("warning", msg)

    def debug(self, msg, *a, **k):
        self._add("debug", msg)


def _qlogged(fn, *args, **kwargs):
    real, rec = _qio.log, _QLog()
    _qio.log = rec
    try:
        return fn(*args, **kwargs), rec.calls
    finally:
        _qio.log = real


def _nl(b):
    return b.replace(b"\r\n", b"\n")        # write_text/open('w') use CRLF on Windows


# -- 1. checksums: exact SHA-256 over the exact JSON text ---------------------------------------------------------------------
_days4n = [{"date": "2024-05-02", "quality": "high", "source": "Grüße", "write": True, "x": "ignored"},
           {"date": "2024-05-01", "quality": "low", "source": "api", "write": None}]
_txt4n = ('[{"date":"2024-05-01","quality":"low","source":"api","write":null},'
          '{"date":"2024-05-02","quality":"high","source":"Grüße","write":true}]')
check("4n checksum: SHA-256 of the sorted core fields as compact UTF-8 JSON",
      quality._compute_checksum({"days": _days4n}) == _hl4n.sha256(_txt4n.encode("utf-8")).hexdigest())
_leg4n = [{"date": "ä-1", "write": True, "quality": "high"}, {"date": "b-2", "write": None}]
_ltxt4n = '[{"date":"b-2","write":null},{"date":"ä-1","write":true}]'
check("4n checksum (legacy): SHA-256 over date and write only, UTF-8",
      quality._compute_checksum_legacy({"days": _leg4n}) == _hl4n.sha256(_ltxt4n.encode("utf-8")).hexdigest())

# -- 2. load: old schema and malformed files ------------------------------------------------------------------------------------
with _isolated_log_env("q4n_schema"):
    _put_log({"failed": [{"date": "2024-01-01"}], "days": [{"date": "2024-02-02"}]})
    check("4n load: a file with both 'failed' and 'days' keeps its 'days'",
          [e["date"] for e in quality._load_quality_log()["days"]] == ["2024-02-02"])
    _put_log({"failed": [{"date": "2024-01-01", "category": "error"}]})
    _l = quality._load_quality_log()
    check("4n load: the old 'failed' list becomes 'days'",
          [e["date"] for e in _l["days"]] == ["2024-01-01"] and _l["days"][0]["quality"] == "failed")
    _empty4n = {"first_day": None, "devices": [], "days": []}
    for _bad, _what in (({"days": "abc"}, "'days' is text"), ({"days": {"a": 1}}, "'days' is a dict"),
                        ({"x": 1}, "no 'days' at all")):
        _put_log(_bad)
        check(f"4n load: {_what} -> exactly the empty structure", quality._load_quality_log() == _empty4n)

# -- 3. load: entry migrations --------------------------------------------------------------------------------------------------------
_TODAY4N = date.today().isoformat()
with _isolated_log_env("q4n_entries"):
    _put_log({"days": [
        {"date": "2024-03-01", "category": "error"},
        {"date": "2024-03-02", "category": "incomplete"},
        {"date": "2024-03-03", "category": "aaa"},
        {"date": "2024-03-04", "category": "error", "quality": "high"},
        {"date": "2024-03-05"},
        {"date": "2024-04-01", "last_attempt": "2024-04-09"},
        {"date": "2024-04-02", "last_attempt": None},
        {"date": "2024-04-03", "quality": "standard", "attempts": 3},
        {"date": "2024-04-04", "quality": "low", "attempts": 3},
        {"date": "2024-04-05", "quality": "high", "attempts": 2},
    ]})
    _e = {x["date"]: x for x in quality._load_quality_log()["days"]}
    check("4n load: category 'error' -> failed, 'incomplete' and any other value -> low",
          [_e[f"2024-03-0{n}"]["quality"] for n in (1, 2, 3)] == ["failed", "low", "low"])
    check("4n load: an entry with both category and quality keeps its quality and its category",
          _e["2024-03-04"]["quality"] == "high" and _e["2024-03-04"]["category"] == "error")
    check("4n load: an entry with neither is filled with defaults, no crash",
          _e["2024-03-05"]["recheck"] is True and _e["2024-03-05"]["source"] == "legacy"
          and _e["2024-03-05"]["write"] is None and _e["2024-03-05"]["fields"] == {}
          and _e["2024-03-05"]["attempts"] == 0 and _e["2024-03-05"]["last_attempt"] is None
          and _e["2024-03-05"]["device_id"] is None and _e["2024-03-05"]["device_name"] == "")
    check("4n load: last_checked comes from last_attempt, else today",
          _e["2024-04-01"]["last_checked"] == "2024-04-09" and _e["2024-04-02"]["last_checked"] == _TODAY4N
          and _e["2024-03-05"]["last_checked"] == _TODAY4N)
    check("4n load: attempts are reset to 0 for 'low' only, not for 'standard' or 'high'",
          [_e[f"2024-04-0{n}"]["attempts"] for n in (3, 4, 5)] == [3, 0, 2])

# -- first_day and device dates ----------------------------------------------------------------------------------------------------------
with _isolated_log_env("q4n_firstday"):
    _put_log({"first_day": 1710489600, "devices": [
        {"first_used": 1710489600, "last_used": "2024-01-02"}, {"first_used": "unknown", "last_used": None}],
        "days": []})
    _l, _c = _qlogged(quality._load_quality_log)
    check("4n load: first_day as Unix time becomes a date and the migration is logged",
          _l["first_day"] == "2024-03-15"
          and ("info", "  Migrating first_day: 1710489600 -> 2024-03-15") in _c)
    check("4n load: device dates as Unix time become dates, readable and 'unknown' ones stay",
          _l["devices"][0] == {"first_used": "2024-03-15", "last_used": "2024-01-02"}
          and _l["devices"][1] == {"first_used": "unknown", "last_used": None})
    _put_log({"first_day": "2024-03-15", "devices": [], "days": []})
    _l, _c = _qlogged(quality._load_quality_log)
    check("4n load: first_day that is already a date is left alone and nothing is logged",
          _l["first_day"] == "2024-03-15" and not any("Migrating first_day" in m for _, m in _c))

# -- 4. migration from failed_days.json ---------------------------------------------------------------------------------------------------------
with _isolated_log_env("q4n_oldfile"):
    _old = cfg.LOG_DIR / "failed_days.json"
    _old.write_text(json.dumps({"failed": [{"date": "2024-05-05", "category": "error"}]}), encoding="utf-8")
    with patch.object(_qio, "_save_quality_log", wraps=_qio._save_quality_log) as _spy:
        _l = quality._load_quality_log()
    check("4n migration: failed_days.json is taken over, the old file removed, saved without backup",
          [e["date"] for e in _l["days"]] == ["2024-05-05"] and not _old.exists()
          and cfg.QUALITY_LOG_FILE.exists()
          and [c.kwargs for c in _spy.call_args_list] == [{"skip_backup": True}])
with _isolated_log_env("q4n_oldfile_cs"):
    _old = cfg.LOG_DIR / "failed_days.json"
    _old.write_text(json.dumps({"failed": [{"date": "2024-05-05", "quality": "high", "source": "api",
                                            "write": True}], "_checksum": "z" * 64}), encoding="utf-8")
    with patch.object(_qio, "_save_quality_log", new=lambda *a, **k: None):     # keep the stale checksum
        _l = quality._load_quality_log()
    check("4n migration: the checksum of a failed_days.json file is not verified",
          _l["integrity_warnings"] == [])

# -- 5. checksum comparison ------------------------------------------------------------------------------------------------------------------------
_D6 = [{"date": "2024-06-01", "quality": "high", "source": "api", "write": True}]
with _isolated_log_env("q4n_checksum"):
    _put_log({"days": _D6, "_checksum": quality._compute_checksum({"days": _D6})})
    check("4n integrity: the current checksum -> no warning", quality._load_quality_log()["integrity_warnings"] == [])
    _put_log({"days": _D6, "_checksum": quality._compute_checksum_legacy({"days": _D6})})
    _l, _c = _qlogged(quality._load_quality_log)
    check("4n integrity: a legacy checksum is an upgrade, not a warning",
          _l["integrity_warnings"] == [] and any("algorithm upgraded" in m for _, m in _c))
    for _bogus in ("z" * 64, "0" * 64):
        _put_log({"days": _D6, "_checksum": _bogus})
        _l, _c = _qlogged(quality._load_quality_log)
        check(f"4n integrity: a checksum that is neither current nor legacy ({_bogus[:1]}...) -> mismatch warning",
              _l["integrity_warnings"] == ["log mismatch 2024"]
              and any(lv == "warning" and "checksum mismatch — affected years: 2024" in m for lv, m in _c))

# -- 6. save_device_table ------------------------------------------------------------------------------------------------------------------------------
_hi = "".join(["hi", "gh"])
_st = "".join(["stand", "ard"])
_DT4N = {"days": [
    {"date": "2024-03-01", "device_id": "D1", "device_name": "Größe", "quality": "high"},
    {"date": "2024-03-02", "device_id": "D1", "quality": _hi},
    {"date": "2024-03-03", "device_id": "D1", "quality": "standard"},
    {"date": "2024-03-04", "device_id": "D1", "quality": "standard"},
    {"date": "2024-03-09", "device_id": "D1", "quality": _st},
    {"date": "2024-03-05", "device_id": "D1", "quality": "failed"},
    {"date": "2024-03-06", "device_id": "D1", "quality": "zzz"},
    {"date": "2024-03-07", "device_id": "D1", "quality": "low"},
    {"date": "2024-03-08", "device_id": "D1"},
    {"date": "2024-04-01", "device_id": "D2", "quality": "high"},
    {"date": "2024-03-20", "device_id": "D2", "quality": "high"},
    {"date": "2024-03-21", "device_id": "D2", "quality": "standard"},
    {"date": "2024-02-01", "device_name": "Alt", "quality": "high"},
    {"date": "2024-02-02", "device_id": "", "device_name": "Alt", "quality": "high"},
    {"date": "2024-02-03", "device_id": None, "quality": _hi},
    {"date": "2024-02-04", "quality": "standard"},
    {"date": "2024-02-05", "quality": _st},
    {"date": "2024-02-06", "quality": "failed"},
    {"quality": "zzz"},                                        # unknown label, no device: counted nowhere
    {"quality": "high", "device_id": "D2"},                    # no date: counted, no date range
]}
with _isolated_log_env("q4n_devtable") as _b:
    _r, _c = _qlogged(quality.save_device_table, _DT4N)
    _rows = json.loads(cfg.DEVICE_TABLE_FILE.read_text(encoding="utf-8"))
    check("4n device table: rows sorted by newest end date, unknown device after the named ones, total last",
          [r["device_id"] for r in _rows] == ["D2", "D1", "__unknown__", "__total__"])
    check("4n device table: named devices count high and standard days only; total = high + standard",
          _rows[0] == {"device_id": "D2", "name": "D2", "date_from": "2024-03-20", "date_to": "2024-04-01",
                       "days_high": 3, "days_standard": 1, "days_total": 4}
          and _rows[1] == {"device_id": "D1", "name": "Größe", "date_from": "2024-03-01",
                           "date_to": "2024-03-09", "days_high": 2, "days_standard": 3, "days_total": 5})
    check("4n device table: entries without a device id form the unknown row, a single name is shown",
          _rows[2] == {"device_id": "__unknown__", "name": "Alt", "date_from": "2024-02-01",
                       "date_to": "2024-02-06", "days_high": 3, "days_standard": 2, "days_total": 5})
    check("4n device table: the total row sums every row",
          _rows[3] == {"device_id": "__total__", "name": "Total", "date_from": None, "date_to": None,
                       "days_high": 8, "days_standard": 6, "days_total": 14})
    _txt = _nl(cfg.DEVICE_TABLE_FILE.read_bytes()).decode("utf-8")
    check("4n device table: file is 2-space indented UTF-8 (umlauts not escaped)",
          '\n  {\n    "device_id": "D2",\n    "name": "D2",' in _txt and '"name": "Größe"' in _txt
          and "\\u00f6" not in _txt)
    check("4n device table: log names the number of devices (without the total row)",
          ("info", "  device_table.json written (3 device(s))") in _c)
    _nested = _b / "a" / "b" / "device_table.json"
    with patch.object(cfg, "DEVICE_TABLE_FILE", _nested):
        quality.save_device_table({"days": []})
    check("4n device table: a target folder with missing parents is created", _nested.is_file())
    quality.save_device_table({"days": [{"date": "2024-01-01", "device_id": "X", "device_name": "N",
                                         "quality": "high"},
                                        {"date": "2024-01-02", "device_id": "X", "device_name": "",
                                         "quality": "standard"}]})
    check("4n device table: a later entry without a name keeps the name already known",
          json.loads(cfg.DEVICE_TABLE_FILE.read_text(encoding="utf-8"))[0]["name"] == "N")
    quality.save_device_table({"days": [{"date": "2024-01-01", "device_id": "Y", "device_name": "",
                                         "quality": "high"}]})
    check("4n device table: a device that never had a name is listed under its id",
          json.loads(cfg.DEVICE_TABLE_FILE.read_text(encoding="utf-8"))[0]["name"] == "Y")

# -- 7. _save_quality_log -------------------------------------------------------------------------------------------------------------------------------
with _isolated_log_env("q4n_save") as _b:
    with patch.object(_gb4n, "backup_quality_log") as _bk:
        quality._save_quality_log({"days": [{"date": "2024-07-01"}]})
        quality._save_quality_log({"days": [{"date": "2024-07-01"}]}, skip_backup=True)
    check("4n save: by default the backup is triggered, with skip_backup=True it is not",
          _bk.call_count == 1)
    _data = {"first_day": None, "devices": [], "days": [
        {"date": "2024-07-02", "quality": "high", "source": "Grüße", "write": True},
        {"date": "2024-07-01", "quality": "low", "source": "api", "write": None}]}
    quality._save_quality_log(_data, skip_backup=True)
    _expect = {"first_day": None, "devices": [], "days": [_data["days"][0], _data["days"][1]],
               "_checksum": quality._compute_checksum(_data)}
    check("4n save: days sorted by date, checksum stored, file is 2-space indented UTF-8",
          [e["date"] for e in _data["days"]] == ["2024-07-01", "2024-07-02"]
          and _nl(cfg.QUALITY_LOG_FILE.read_bytes())
          == json.dumps(_expect, ensure_ascii=False, indent=2).encode("utf-8"))
    _deep = _b / "a" / "b" / "log"
    with patch.object(cfg, "LOG_DIR", _deep), patch.object(cfg, "QUALITY_LOG_FILE", _deep / "quality_log.json"):
        quality._save_quality_log({"days": []}, skip_backup=True)
    check("4n save: a log folder with missing parents is created", (_deep / "quality_log.json").is_file())

    # v1.7.6.1 (F-3): the result says whether the file was written
    with patch.object(_gb4n, "backup_quality_log"):
        check("4n save: returns True when the log was written, with and without the backup trigger",
              quality._save_quality_log({"days": [{"date": "2024-07-03"}]}) is True
              and quality._save_quality_log({"days": [{"date": "2024-07-03"}]}, skip_backup=True) is True)
    _before_bytes = cfg.QUALITY_LOG_FILE.read_bytes()
    with patch("os.replace", side_effect=PermissionError("locked by another process")), patch("time.sleep"):   # atomic_io tries again, the pauses are patched away
        _res_fail = quality._save_quality_log({"days": [{"date": "2024-07-04"}]}, skip_backup=True)
    check("4n save: returns False when the write fails (locked file), nothing is raised, the stored log is as it was",
          _res_fail is False and cfg.QUALITY_LOG_FILE.read_bytes() == _before_bytes)
    with patch.object(_gb4n, "backup_quality_log", side_effect=RuntimeError("backup broke")):
        check("4n save: a failing backup trigger after a good write does not change the result: True",
              quality._save_quality_log({"days": [{"date": "2024-07-05"}]}) is True)

# -- 8. _save_defective_log -----------------------------------------------------------------------------------------------------------------------------------
with _isolated_log_env("q4n_defective") as _b:
    _ar = _b / "a" / "b" / "autorestore"
    from datetime import datetime as _dt4n
    _zname = f"auto-restore-{_dt4n.now().strftime('%Y-%m-%d')}.zip"
    with patch.object(cfg, "AUTORESTORE_DIR", _ar):
        _qio._save_defective_log({"days": [{"date": "2024-08-01", "source": "Grüße"}]})
        check("4n defective log: file named auto-restore-<date>.zip in a folder with missing parents",
              (_ar / _zname).is_file())
        with _zf4n.ZipFile(_ar / _zname) as _z:
            check("4n defective log: one entry, 2-space indented UTF-8 (umlauts not escaped)",
                  _z.namelist() == ["quality_log_defective.json"]
                  and _z.read("quality_log_defective.json")
                  == json.dumps({"days": [{"date": "2024-08-01", "source": "Grüße"}]},
                                ensure_ascii=False, indent=2).encode("utf-8"))
        _qio._save_defective_log({"days": [{"date": "2024-08-02"}]})
        with _zf4n.ZipFile(_ar / _zname) as _z:
            check("4n defective log: a second save on the same day replaces the first (folder already exists)",
                  json.loads(_z.read("quality_log_defective.json"))["days"][0]["date"] == "2024-08-02")

# ══════════════════════════════════════════════════════════════════════════════
#  4o. garmin_quality._maint — rank table, upsert in every branch, backfill
#      counters, first_day detection (v1.7.4.0.3).
#      Closes the survivors of the mutation test.
# ══════════════════════════════════════════════════════════════════════════════
section("4o. garmin_quality._maint — upsert, downgrade guard, first_day")
import copy as _copy4o
import re as _re4o
from datetime import timedelta as _td4o
import quality._maint as _qm
import quality._io as _qio4o

_TODAY4O = date.today()
_NOW_RE4O = _re4o.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d$")


def _d4o(age):
    return _TODAY4O - _td4o(days=age)


class _MLog:
    """Stands in for _qm.log and records (level, message)."""
    def __init__(self):
        self.calls = []

    def info(self, msg, *a, **k):
        self.calls.append(("info", msg))

    def warning(self, msg, *a, **k):
        self.calls.append(("warning", msg))

    def debug(self, msg, *a, **k):
        self.calls.append(("debug", msg))


def _mlogged(fn, *args, **kwargs):
    real, rec = _qm.log, _MLog()
    _qm.log = rec
    try:
        return fn(*args, **kwargs), rec.calls
    finally:
        _qm.log = real


# -- 1. rank table and is_downgrade -----------------------------------------------------------------------------------------
check("4o QUALITY_RANK: exactly high 2, standard 1, failed 0", quality.QUALITY_RANK == {"high": 2, "standard": 1, "failed": 0})
_ID = [("high", "standard", False), ("high", "failed", False), ("standard", "high", True),
       ("failed", "high", True), ("failed", "standard", True), ("standard", "failed", False),
       ("high", "high", False), ("standard", "standard", False), ("failed", "failed", False),
       (None, "failed", False), (None, "standard", True), (None, "high", True), (None, None, False),
       ("failed", None, False), ("standard", None, False), ("high", None, False),
       ("zzz", "failed", False), ("zzz", "standard", True), ("zzz", "high", True),
       ("failed", "zzz", False), ("standard", "zzz", False), ("high", "zzz", False), ("zzz", "zzz", False)]
_bad = [(n, e, quality.is_downgrade(n, e)) for n, e, want in _ID if quality.is_downgrade(n, e) is not want]
check(f"4o is_downgrade: {len(_ID)} label pairs incl. None and unknown labels", _bad == [])

with patch.object(cfg, "INTRADAY_RETRY_WINDOW_DAYS", 7):
    # -- 2. a new entry, every branch ---------------------------------------------------------------------------------------
    def _new(q, age=3, **kw):
        data = {"days": []}
        quality._upsert_quality(data, _d4o(age), q, "r", **kw)
        return data["days"][0]

    _fl = _new("".join(["fai", "led"]))
    check("4o new entry (failed): attempts 1, recheck, last_attempt set, defaults filled",
          _fl["attempts"] == 1 and _fl["recheck"] is True and _NOW_RE4O.match(_fl["last_attempt"])
          and _fl["quality"] == "failed" and _fl["reason"] == "r" and _fl["write"] is None
          and _fl["source"] == "legacy" and _fl["last_checked"] == _TODAY4O.isoformat()
          and _fl["device_id"] is None and _fl["device_name"] == "" and _fl["date"] == _d4o(3).isoformat())
    for _age, _ph, _want in ((6, True, True), (7, True, False), (10, True, False), (3, False, False), (0, True, True)):
        _s = _new("".join(["stand", "ard"]), age=_age, prev_high=_ph)
        check(f"4o new entry (standard): age {_age}, window 7, prev_high {_ph} -> recheck {_want}",
              _s["recheck"] is _want and _s["attempts"] == 0 and _s["last_attempt"] is None)
    check("4o new entry (standard): prev_high defaults to False -> no recheck",
          _new("standard", age=3)["recheck"] is False)
    _h = _new("high", prev_high=True)
    check("4o new entry (high): no recheck, no attempts, no last_attempt",
          _h["recheck"] is False and _h["attempts"] == 0 and _h["last_attempt"] is None)
    for _odd in ("aaa", "zzz"):
        _o = _new(_odd, prev_high=True)
        check(f"4o new entry: unknown label {_odd!r} is treated like 'high' (no recheck, no attempts)",
              _o["recheck"] is False and _o["attempts"] == 0 and _o["last_attempt"] is None)

    # -- 3. an existing entry: the downgrade guard -------------------------------------------------------------------------------
    def _base(q="failed", **over):
        e = {"date": _d4o(3).isoformat(), "quality": q, "reason": "old", "write": True, "source": "api",
             "recheck": False, "attempts": 2, "last_checked": "2000-01-01", "last_attempt": None,
             "device_id": "D0", "device_name": "N0"}
        e.update(over)
        return {"days": [e]}

    for _ex, _nw in (("high", "standard"), ("standard", "failed"), ("standard", "zzz"), ("high", "zzz"),
                     ("high", "failed")):
        _data = _base(_ex)
        _before = _copy4o.deepcopy(_data)
        _r, _c = _mlogged(quality._upsert_quality, _data, _d4o(3), _nw, "new", written=False, source="bulk")
        check(f"4o guard: existing {_ex}, new {_nw} -> blocked, entry unchanged, logged",
              _data == _before and any(f"quality downgrade blocked ({_ex} → {_nw})" in m for _, m in _c))
    for _ex, _nw in (("failed", "high"), ("standard", "standard"), ("failed", "zzz"), ("zzz", "failed"),
                     ("standard", "high"), ("failed", "standard")):
        _data = _base(_ex)
        quality._upsert_quality(_data, _d4o(3), _nw, "new", written=True, source="bulk")
        check(f"4o guard: existing {_ex}, new {_nw} -> taken over",
              _data["days"][0]["quality"] == _nw and _data["days"][0]["reason"] == "new")
    _data = _base("failed")
    del _data["days"][0]["quality"]
    quality._upsert_quality(_data, _d4o(3), "failed", "new")
    check("4o guard: an existing entry without a quality counts as failed -> failed over it is taken over",
          _data["days"][0]["quality"] == "failed" and _data["days"][0]["attempts"] == 3)

    # the entry of THIS day is updated, not the first entry with a later date
    _data = {"days": [dict(_base("failed")["days"][0], date=_d4o(1).isoformat(), reason="later day"),
                      dict(_base("failed")["days"][0], date=_d4o(3).isoformat())]}
    quality._upsert_quality(_data, _d4o(3), "high", "target")
    check("4o update: only the entry of the given day changes, an entry with a later date stays untouched",
          _data["days"][1]["reason"] == "target" and _data["days"][1]["quality"] == "high"
          and _data["days"][0]["reason"] == "later day" and _data["days"][0]["quality"] == "failed")

    # -- 4. an existing entry: what an update changes -----------------------------------------------------------------------------
    _data = _base("failed", fields={"a": "low"}, field_downgrades={"a": "stale"},
                  backfilled_fields={"steps": "d1"}, validator_result="critical")
    _flds = {"a": "high"}
    quality._upsert_quality(_data, _d4o(3), "high", "r2", written=True, source="bulk", fields=_flds,
                            device_id="D9", device_name=None, backfilled_fields={"floors": "d2"},
                            validator_result={"status": "ok", "issues": [], "schema_version": "1.1"})
    _e = _data["days"][0]
    check("4o update (high): reason, write, source, last_checked, device, fields, markers, validator, recheck",
          _e["quality"] == "high" and _e["reason"] == "r2" and _e["write"] is True and _e["source"] == "bulk"
          and _e["last_checked"] == _TODAY4O.isoformat() and _e["device_id"] == "D9"
          and _e["device_name"] == "" and _e["fields"] == {"a": "high"} and "field_downgrades" not in _e
          and _e["backfilled_fields"] == {"steps": "d1", "floors": "d2"}
          and (_e["validator_result"], _e["validator_issues"], _e["validator_schema_version"]) == ("ok", [], "1.1")
          and _e["recheck"] is False and _NOW_RE4O.match(_e["last_attempt"]) and _e["attempts"] == 2)
    _data = _base("failed", fields={"a": "old"}, validator_result="critical", validator_issues=[1])
    _flds = {"a": "low", "_downgrade_reasons": {"a": "why"}}
    quality._upsert_quality(_data, _d4o(3), "high", "r")
    _e = _data["days"][0]
    check("4o update: without device, fields, backfill and validator the old values stay",
          _e["device_id"] == "D0" and _e["device_name"] == "N0" and _e["fields"] == {"a": "old"}
          and "backfilled_fields" not in _e and _e["validator_result"] == "critical"
          and _e["validator_issues"] == [1])
    quality._upsert_quality(_data, _d4o(3), "high", "r", fields=_flds)
    check("4o update: downgrade reasons are split off the fields and stored separately",
          _data["days"][0]["fields"] == {"a": "low"} and _data["days"][0]["field_downgrades"] == {"a": "why"}
          and "_downgrade_reasons" not in _flds)
    _data = _base("failed", device_name="N0")
    quality._upsert_quality(_data, _d4o(3), "high", "r", device_id="D9", device_name="Neu")
    check("4o update: a device id with a name stores both", _data["days"][0]["device_name"] == "Neu")
    # failed over failed
    _data = _base("failed")
    quality._upsert_quality(_data, _d4o(3), "".join(["fai", "led"]), "r")
    _e = _data["days"][0]
    check("4o update (failed): attempts +1, recheck, last_attempt set",
          _e["attempts"] == 3 and _e["recheck"] is True and _NOW_RE4O.match(_e["last_attempt"]))
    _data = _base("failed")
    del _data["days"][0]["attempts"]
    quality._upsert_quality(_data, _d4o(3), "failed", "r")
    check("4o update (failed): an entry without attempts counts from 1", _data["days"][0]["attempts"] == 1)
    for _age, _ph, _want in ((3, True, True), (7, True, False), (10, True, False), (3, False, False)):
        _data = _base("failed")
        quality._upsert_quality(_data, _d4o(_age), "".join(["stand", "ard"]), "r", prev_high=_ph) \
            if False else None
        _data = {"days": [dict(_base("failed")["days"][0], date=_d4o(_age).isoformat())]}
        quality._upsert_quality(_data, _d4o(_age), "".join(["stand", "ard"]), "r", prev_high=_ph)
        _e = _data["days"][0]
        check(f"4o update (standard): age {_age}, prev_high {_ph} -> recheck {_want}, last_attempt set",
              _e["recheck"] is _want and _NOW_RE4O.match(_e["last_attempt"]))
    _data = _base("failed")
    quality._upsert_quality(_data, _d4o(3), "standard", "r")
    check("4o update (standard): prev_high defaults to False", _data["days"][0]["recheck"] is False)
    for _odd in ("aaa", "zzz"):
        _data = _base("failed", recheck=True)
        quality._upsert_quality(_data, _d4o(3), _odd, "r", prev_high=True)
        _e = _data["days"][0]
        check(f"4o update: unknown label {_odd!r} behaves like 'high' (recheck off, last_attempt set)",
              _e["recheck"] is False and _NOW_RE4O.match(_e["last_attempt"]) and _e["attempts"] == 2)
    _data = _base("failed", recheck=True)
    quality._upsert_quality(_data, _d4o(3), "high", "r")
    check("4o update (high): recheck is switched off", _data["days"][0]["recheck"] is False)

    # -- 5. record_attempt: prev_high defaults to False --------------------------------------------------------------------------
    with patch.object(_qio4o, "_save_quality_log") as _sv:
        _data = {"days": []}
        quality.record_attempt(_data, _d4o(3), "standard", "r")
    check("4o record_attempt: prev_high defaults to False and the log is saved once",
          _data["days"][0]["recheck"] is False and _sv.call_count == 1)

# -- 6. record_field_backfill_failure(s) --------------------------------------------------------------------------------------------------
def _two_days():
    return {"days": [{"date": _d4o(2).isoformat()}, {"date": _d4o(5).isoformat()}]}


with patch.object(_qio4o, "_save_quality_log") as _sv:
    _data = _two_days()
    check("4o backfill failure: the right day is counted (not the first later one), 1 then 2",
          quality.record_field_backfill_failure(_data, _d4o(5), "steps") == 1
          and quality.record_field_backfill_failure(_data, _d4o(5), "steps") == 2
          and _data["days"][1]["field_backfill_attempts"] == {"steps": 2}
          and "field_backfill_attempts" not in _data["days"][0] and _sv.call_count == 2)
    _sv.reset_mock()
    check("4o backfill failure: a day that is not archived -> 0 and nothing is saved",
          quality.record_field_backfill_failure(_data, _d4o(9), "steps") == 0 and _sv.call_count == 0)
with patch.object(_qio4o, "_save_quality_log") as _sv:
    _data = _two_days()
    _res = quality.record_field_backfill_failures(_data, _d4o(5), ["steps", "floors"])
    check("4o backfill failures (batched): the right day, one count per field, one save",
          _res == {"steps": 1, "floors": 1} and _sv.call_count == 1
          and _data["days"][1]["field_backfill_attempts"] == {"steps": 1, "floors": 1}
          and "field_backfill_attempts" not in _data["days"][0])
    _res = quality.record_field_backfill_failures(_data, _d4o(5), ["steps"])
    check("4o backfill failures (batched): counts continue", _res == {"steps": 2} and _sv.call_count == 2)
    _sv.reset_mock()
    check("4o backfill failures (batched): a day that is not archived -> {} and nothing is saved",
          quality.record_field_backfill_failures(_data, _d4o(9), ["steps"]) == {} and _sv.call_count == 0)

# -- 7. _set_first_day ---------------------------------------------------------------------------------------------------------------------
class _Cl4o:
    def __init__(self, profile=None, boom=False):
        self.profile, self.boom, self.calls = profile, boom, 0

    def get_user_profile(self):
        self.calls += 1
        if self.boom:
            raise RuntimeError("offline")
        return self.profile


_PROFILE = {"userInfo": {"registrationDate": "2021-03-04T10:00:00.000"}}
with patch.object(cfg, "SYNC_AUTO_FALLBACK", ""):
    for _unk in ("unknown", "".join(["unk", "nown"])):
        _data = {"devices": [{"first_used": _unk}], "days": []}
        _r, _c = _mlogged(quality._set_first_day, _data, None)
        check(f"4o first_day: only 'unknown' device dates ({_unk!r}) are ignored -> not set, warning",
              not _data.get("first_day") and any(lv == "warning" and "Could not determine first_day" in m
                                                  for lv, m in _c))
    _cl = _Cl4o(_PROFILE)
    _data = {"devices": [{"first_used": "2024-01-05"}, {"first_used": "unknown"}, {"first_used": None}, {}],
             "days": []}
    quality._set_first_day(_data, _cl)
    check("4o first_day: the earliest known device date wins and the account is not asked",
          _data["first_day"] == "2024-01-05" and _cl.calls == 0)
    _data = {"devices": [{"first_used": "zzz"}], "days": []}
    _, _c = _mlogged(quality._set_first_day, _data, None)
    check("4o first_day: a malformed device value ('zzz') is ignored with a warning, first_day stays unset",
          not _data.get("first_day")
          and any(lv == "warning" and "zzz" in m for lv, m in _c))

    _data = {"devices": [{"first_used": "0000-bad"}, {"first_used": "2023-07-07"}], "days": []}
    _, _c = _mlogged(quality._set_first_day, _data, None)
    check("4o first_day: with one malformed and one valid device date, the valid one wins "
          "(not just because it happens to sort higher)",
          _data["first_day"] == "2023-07-07"
          and any(lv == "warning" and "0000-bad" in m for lv, m in _c))
    _data = {"devices": [{"first_used": "2023-05-05"}, {"first_used": "2024-01-05"}], "days": []}
    quality._set_first_day(_data, None)
    check("4o first_day: several device dates -> the earliest", _data["first_day"] == "2023-05-05")
    _cl = _Cl4o(_PROFILE)
    _data = {"devices": [], "days": [{"date": "2022-02-02"}]}
    quality._set_first_day(_data, _cl)
    check("4o first_day: no device -> registration date of the account profile (first 10 characters)",
          _data["first_day"] == "2021-03-04" and _cl.calls == 1)
    for _bad_cl in (_Cl4o({"userInfo": {}}), _Cl4o(boom=True)):
        _data = {"devices": [], "days": [{"date": "2022-02-02"}, {"date": "2021-01-01"}]}
        quality._set_first_day(_data, _bad_cl)
        check("4o first_day: profile without date or failing -> oldest local day",
              _data["first_day"] == "2021-01-01")
    _data = {"first_day": "2000-01-01", "devices": [{"first_used": "1999-01-01"}], "days": []}
    _cl = _Cl4o(_PROFILE)
    quality._set_first_day(_data, _cl)
    check("4o first_day: an existing first_day is never overwritten", _data["first_day"] == "2000-01-01"
          and _cl.calls == 0)
with patch.object(cfg, "SYNC_AUTO_FALLBACK", "2019-01-01"):
    _data = {"devices": [{"first_used": "2024-01-05"}], "days": []}
    quality._set_first_day(_data, None)
    check("4o first_day: devices beat SYNC_AUTO_FALLBACK", _data["first_day"] == "2024-01-05")
    _data = {"devices": [], "days": [{"date": "2022-02-02"}]}
    quality._set_first_day(_data, None)
    check("4o first_day: without devices and account, SYNC_AUTO_FALLBACK beats the oldest local day",
          _data["first_day"] == "2019-01-01")
with patch.object(cfg, "SYNC_AUTO_FALLBACK", ""):
    _data = {"devices": [], "days": []}
    _, _c = _mlogged(quality._set_first_day, _data, _Cl4o(_PROFILE))
    check("4o first_day: set and logged when found",
          _data["first_day"] == "2021-03-04" and any("first_day set to 2021-03-04" in m for _, m in _c))

# ══════════════════════════════════════════════════════════════════════════════
#  4p. garmin_quality._stats and ._scan — archive statistics, quality-log
#      backfill, scan for failed days (v1.7.4.0.3).
#      Closes the survivors of the mutation test.
# ══════════════════════════════════════════════════════════════════════════════
section("4p. garmin_quality._stats, ._scan — statistics, backfill, scan")
import quality._scan as _qs


class _SLog4p:
    """Stands in for _qs.log and records (level, message)."""
    def __init__(self):
        self.calls = []

    def info(self, msg, *a, **k):
        self.calls.append(("info", msg))

    def warning(self, msg, *a, **k):
        self.calls.append(("warning", msg))

    def debug(self, msg, *a, **k):
        self.calls.append(("debug", msg))


def _slogged4p(fn, *args, **kwargs):
    real, rec = _qs.log, _SLog4p()
    _qs.log = rec
    try:
        return fn(*args, **kwargs), rec.calls
    finally:
        _qs.log = real


def _glob_sorted4p():
    real = Path.glob

    def fake(self, pattern, *a, **k):
        return iter(sorted(real(self, pattern, *a, **k)))
    return fake


_HIGH4P = {"date": "x", "heart_rates": {"heartRateValues": [[0, 60]]}}
_STD4P = {"date": "x", "stats": {"totalSteps": 5}}
_FAIL4P = {"date": "x"}

# -- _backfill_quality_log -----------------------------------------------------------------------------------------------------
with _isolated_log_env("q4p_backfill"):
    check("4p backfill: no raw folder -> 0", quality._backfill_quality_log({"days": []}) == 0)
    cfg.RAW_DIR.mkdir(parents=True)
    for _n, _c in (("0junk", _HIGH4P), ("2024-01-01", _HIGH4P), ("2024-01-02", _HIGH4P),
                   ("2024-01-03", _STD4P)):
        (cfg.RAW_DIR / f"garmin_raw_{_n}.json").write_text(json.dumps(_c), encoding="utf-8")
    (cfg.RAW_DIR / "garmin_raw_2024-01-04.json").write_text("{broken", encoding="utf-8")
    _data = {"days": [{"date": "2024-01-02", "quality": "failed", "reason": "keep"}]}
    with patch.object(Path, "glob", _glob_sorted4p()):
        _n_added, _c = _slogged4p(quality._backfill_quality_log, _data)
    _by = {e["date"]: e for e in _data["days"]}
    check("4p backfill: a file without a date (listed first) does not stop it; known and corrupt days are skipped",
          _n_added == 2 and set(_by) == {"2024-01-01", "2024-01-02", "2024-01-03"}
          and _by["2024-01-02"]["reason"] == "keep")
    check("4p backfill: new entries carry the assessed quality, written=True, source legacy, the backfill reason",
          (_by["2024-01-01"]["quality"], _by["2024-01-03"]["quality"]) == ("high", "standard")
          and _by["2024-01-01"]["write"] is True and _by["2024-01-01"]["source"] == "legacy"
          and _by["2024-01-01"]["reason"] == "Quality: high — backfill on first_day init")
    check("4p backfill: the number of added days is logged",
          ("info", "  Backfill: 2 existing days added to quality log") in _c)
    _, _c = _slogged4p(quality._backfill_quality_log, _data)
    check("4p backfill: nothing new -> 0 and no 'added' line",
          quality._backfill_quality_log(_data) == 0 and not any("Backfill:" in m for _, m in _c))

# -- get_low_quality_dates -------------------------------------------------------------------------------------------------------
with _isolated_log_env("q4p_scan"):
    check("4p scan: missing folder -> {}", quality.get_low_quality_dates(cfg.RAW_DIR / "nope") == {})
    cfg.RAW_DIR.mkdir(parents=True)
    for _n, _c in (("0junk", _FAIL4P), ("2024-01-01", _FAIL4P), ("2024-01-02", _FAIL4P),
                   ("2024-01-03", _HIGH4P), ("2024-01-05", _FAIL4P), ("2024-01-06", _STD4P)):
        (cfg.RAW_DIR / f"garmin_raw_{_n}.json").write_text(json.dumps(_c), encoding="utf-8")
    (cfg.RAW_DIR / "garmin_raw_2024-01-04.json").write_text("{broken", encoding="utf-8")
    with patch.object(Path, "glob", _glob_sorted4p()):
        _res, _c = _slogged4p(quality.get_low_quality_dates, cfg.RAW_DIR, {date(2024, 1, 1)})
        _res_all = quality.get_low_quality_dates(cfg.RAW_DIR)
        _res_none, _c2 = _slogged4p(quality.get_low_quality_dates, cfg.RAW_DIR,
                                    {date(2024, 1, 1), date(2024, 1, 2), date(2024, 1, 5)})
    check("4p scan: only failed days, known days and files without a date are skipped, loop goes on",
          _res == {date(2024, 1, 2): "failed", date(2024, 1, 5): "failed"})
    check("4p scan: without known dates every failed day is found",
          _res_all == {date(2024, 1, 1): "failed", date(2024, 1, 2): "failed", date(2024, 1, 5): "failed"})
    check("4p scan: the number of newly found failed days is logged, nothing found -> no line",
          ("info", "  Newly discovered failed quality files: 2") in _c and _res_none == {}
          and not any("Newly discovered" in m for _, m in _c2))

# -- get_archive_stats -------------------------------------------------------------------------------------------------------------
_DAYS4P = [
    {"date": "2024-01-01", "quality": "high", "source": "api", "recheck": False},
    {"date": "2024-01-02", "quality": "standard", "source": "bulk", "recheck": True},
    {"date": "2024-01-03", "quality": "failed", "source": "api", "recheck": True},
    {"date": "2024-01-05", "quality": "zzz", "source": "x"},
    {"date": "2024-01-10"},
    {"quality": "high"},
]


def _stats4p(days, **extra):
    p = _TMPDIR / "q4p_stats.json"
    p.write_text(json.dumps({"days": days, **extra}), encoding="utf-8")
    return quality.get_archive_stats(p)


_s = _stats4p(_DAYS4P)
# v1.7.9.1 (K2.7a): "recheck" counts open flags only; the bulk day 2024-01-02 is far outside the retry window (its
# flag is stale), the failed day 2024-01-03 keeps its flag at any age: 1 (before: 2, every flag)
check("4p stats: counts per quality (unknown labels counted nowhere, missing label = failed), total, recheck "
      "(only the failed day: the flagged bulk day of 2024 is outside the window)",
      (_s["total"], _s["high"], _s["standard"], _s["failed"], _s["recheck"]) == (6, 2, 1, 2, 1))
check("4p stats: date range, coverage and missing days without first_day (5 dated entries in 10 days)",
      (_s["date_min"], _s["date_max"], _s["coverage_pct"], _s["missing"]) == ("2024-01-01", "2024-01-10", 50, 5))
check("4p stats: last api and last bulk date; unknown and empty sources count as neither",
      (_s["last_api"], _s["last_bulk"]) == ("2024-01-03", "2024-01-02"))
check("4p stats: integrity_warnings default to an empty list", _s["integrity_warnings"] == [])
_s = _stats4p(_DAYS4P, first_day="2023-12-27", integrity_warnings=["log mismatch 2024"])
check("4p stats: an earlier first_day extends the range (5 of 15 days)",
      (_s["coverage_pct"], _s["missing"]) == (33, 10) and _s["integrity_warnings"] == ["log mismatch 2024"])
_s = _stats4p(_DAYS4P, first_day="2024-01-04")
check("4p stats: a later first_day does not shorten the range", (_s["coverage_pct"], _s["missing"]) == (50, 5))
_s = _stats4p([{"date": "2024-02-01"}, {"date": "2024-02-07"}])
check("4p stats: 2 of 7 days -> 29 %, 5 missing", (_s["coverage_pct"], _s["missing"]) == (29, 5))
_s = _stats4p([{"date": "2024-03-01"}, {"date": "2024-03-06"}])
check("4p stats: 2 of 6 days -> 33 %, 4 missing", (_s["coverage_pct"], _s["missing"]) == (33, 4))
_s = _stats4p([])
check("4p stats: an empty log -> zeros and None",
      _s["total"] == 0 and _s["date_min"] is None and _s["coverage_pct"] is None and _s["missing"] is None
      and _s["last_api"] is None and _s["last_bulk"] is None)
_s = _stats4p([{"date": "2024-03-01", "quality": "high"}])
check("4p stats: one day -> 100 %, 0 missing", (_s["coverage_pct"], _s["missing"]) == (100, 0))

# P3c-3 Ist-Stand (P3.3a point 3, decision D5 of 2026-12-06): what get_archive_stats does with entries of source 'personal'. Nothing in
# get_archive_stats is changed for Personal days; a 'last_personal' key (or another reading) is decided with P3d/P6.
_s = _stats4p([{"date": "2024-01-01", "quality": "high", "source": "api"},
               {"date": "2024-01-03", "quality": "high", "source": "personal"},
               {"date": "2024-01-05", "quality": "standard", "source": "personal"},
               {"date": "2024-01-08", "quality": "high", "source": "bulk"}])
check("P3c-3 Ist-Stand (P3.3a point 3): Personal entries count in total and in the quality counters like any other source",
      (_s["total"], _s["high"], _s["standard"], _s["failed"]) == (4, 3, 1, 0))
check("P3c-3 Ist-Stand (P3.3a point 3): they count as present days for the range and the coverage (4 of 8 days)",
      (_s["date_min"], _s["date_max"], _s["coverage_pct"], _s["missing"]) == ("2024-01-01", "2024-01-08", 50, 4))
check("P3c-3 Ist-Stand (P3.3a point 3): last_api and last_bulk ignore them (a Personal day is neither)",
      (_s["last_api"], _s["last_bulk"]) == ("2024-01-01", "2024-01-08"))
_s = _stats4p([{"date": "2024-01-01", "quality": "high", "source": "api"}, {"date": "2024-01-20", "quality": "high", "source": "personal"}])
check("P3c-3 Ist-Stand (P3.3a point 3): a Personal day as the newest day moves date_max (the context data reach to it) while last_api stays "
      "at the API day and last_bulk is None",
      (_s["date_max"], _s["last_api"], _s["last_bulk"], _s["coverage_pct"], _s["missing"]) == ("2024-01-20", "2024-01-01", None, 10, 18))
check("P3c-3 Ist-Stand (P3.3a point 3): the result has no 'last_personal' key: exactly the twelve keys of today",
      set(_s) == {"total", "high", "standard", "failed", "recheck", "missing", "date_min", "date_max", "coverage_pct",
                  "last_api", "last_bulk", "integrity_warnings"})

# ══════════════════════════════════════════════════════════════════════════════
#  4y. quality/_io — the files it writes (Block 8 (a), step 8). This part holds for the module before and after it writes
#      through atomic_io: bytes, tmp names, what a failing or locked swap does to a stored file, the results.
# ══════════════════════════════════════════════════════════════════════════════
section("4y. garmin_quality — the files _io writes")
import os as _os4y

_real_replace4y = _os4y.replace


def _spy4y(names):
    def spy(src, dst):
        names.append((Path(dst).parent.name, Path(src).name, Path(dst).name))
        return _real_replace4y(src, dst)
    return spy


with _isolated_log_env("q4y") as _b:
    _log_name4y = cfg.LOG_DIR.name
    _data4y = {"first_day": "2024-01-01", "devices": [{"id": "1", "name": "Forerunner ä€"}],
               "days": [{"date": "2024-07-02", "quality": "high", "source": "Größe µ € 😀", "write": True},
                        {"date": "2024-07-01", "quality": "low", "source": "api", "write": None}]}
    _names4y = []
    with patch.object(_gb4n, "backup_quality_log") as _bk4y, patch("os.replace", _spy4y(_names4y)):
        _r4y = quality._save_quality_log(_data4y)
    check("4y save: True, the backup is triggered once, the log goes through quality_log.tmp (the suffix is replaced) to quality_log.json",
          _r4y is True and _bk4y.call_count == 1 and _names4y == [(_log_name4y, "quality_log.tmp", "quality_log.json")])
    _ref4y = _b / "ref_quality_log.json"
    _ref4y.write_text(json.dumps(_data4y, ensure_ascii=False, indent=2), encoding="utf-8")   # _data4y now holds days sorted and the checksum
    check("4y save: the file has the bytes of the former write (umlauts, euro sign, emoji, the line ends of the system)",
          cfg.QUALITY_LOG_FILE.read_bytes() == _ref4y.read_bytes()
          and [e["date"] for e in _data4y["days"]] == ["2024-07-01", "2024-07-02"] and "_checksum" in _data4y)
    check("4y save: no .tmp is left behind after a success", sorted(p.name for p in _b.rglob("*.tmp")) == [])

    _stored4y = cfg.QUALITY_LOG_FILE.read_bytes()
    _changed4y = {"first_day": "2024-01-01", "devices": [], "days": [{"date": "2024-07-03", "quality": "high", "source": "api", "write": True}]}
    with patch.object(_gb4n, "backup_quality_log") as _bk4y, patch("os.replace", side_effect=OSError("disk full")):
        _r4y = quality._save_quality_log(_changed4y)
    check("4y save: a failing swap is False (nothing raised), the stored log stays byte for byte the same, no backup trigger",
          _r4y is False and cfg.QUALITY_LOG_FILE.read_bytes() == _stored4y and not _bk4y.called)
    with patch.object(_gb4n, "backup_quality_log") as _bk4y, patch("os.replace", side_effect=PermissionError("locked")), patch("time.sleep"):
        _r4y = quality._save_quality_log(_changed4y)
    check("4y save: a locked file is False as well (the pauses of a retry are patched away), the stored log untouched, no backup trigger",
          _r4y is False and cfg.QUALITY_LOG_FILE.read_bytes() == _stored4y and not _bk4y.called)

    for _left4y in _b.rglob("*.tmp"):        # what a failing write left behind is not the subject here (see 4y2 for the new behaviour)
        _left4y.unlink()
    _rows4y = [{"date": "2024-07-01", "quality": "high", "device_id": "A", "device_name": "Größe €"},
               {"date": "2024-07-02", "quality": "standard", "device_id": "A", "device_name": ""},
               {"date": "2024-07-03", "quality": "high", "device_id": None, "device_name": ""}]
    _names4y = []
    with patch("os.replace", _spy4y(_names4y)):
        quality.save_device_table({"days": _rows4y})
    _tbl4y = json.loads(cfg.DEVICE_TABLE_FILE.read_text(encoding="utf-8"))
    _refd4y = _b / "ref_device_table.json"
    _refd4y.write_text(json.dumps(_tbl4y, ensure_ascii=False, indent=2), encoding="utf-8")
    check("4y device table: the file has the bytes of the former write (rows 2-space indented, umlauts and euro sign not escaped)",
          cfg.DEVICE_TABLE_FILE.read_bytes() == _refd4y.read_bytes() and _tbl4y[0]["name"] == "Größe €"
          and [r["device_id"] for r in _tbl4y] == ["A", "__unknown__", "__total__"])
    check("4y device table: it goes through device_table.json.tmp to device_table.json, no .tmp is left behind",
          _names4y == [(_log_name4y, "device_table.json.tmp", "device_table.json")] and sorted(p.name for p in _b.rglob("*.tmp")) == [])
    _tbl_before4y = cfg.DEVICE_TABLE_FILE.read_bytes()
    with patch("os.replace", side_effect=OSError("disk full")):
        quality.save_device_table({"days": []})
    with patch("os.replace", side_effect=PermissionError("locked")), patch("time.sleep"):
        quality.save_device_table({"days": []})
    check("4y device table: a failing and a locked swap raise nothing, the stored table stays byte for byte the same",
          cfg.DEVICE_TABLE_FILE.read_bytes() == _tbl_before4y)

# ══════════════════════════════════════════════════════════════════════════════
#  4y2. quality/_io writes through atomic_io (Block 8 (a), step 8): fsync and retry are counted, because a forgotten
#       parameter would lose them without any other check noticing
# ══════════════════════════════════════════════════════════════════════════════
section("4y2. garmin_quality — _io through atomic_io")
import ast as _ast4y2
import atomic_io as _aio4y2

_real_fsync4y2 = _os4y.fsync


def _fsync_spy4y2(calls, fail=False):
    def spy(fd):
        calls.append(fd)
        if fail:
            raise OSError("not supported")
        return _real_fsync4y2(fd)
    return spy


def _lock4y2(target, free_after=None):
    """os.replace that raises PermissionError for the target file name; free after N locked calls (None: stays locked)."""
    state = {"locked": 0, "calls": 0}

    def replace(src, dst):
        if Path(dst).name == target:
            state["calls"] += 1
            if free_after is None or state["locked"] < free_after:
                state["locked"] += 1
                raise PermissionError("locked")
        return _real_replace4y(src, dst)
    return replace, state


with _isolated_log_env("q4y2") as _b:
    _d4y2 = {"first_day": "2024-01-01", "devices": [],
             "days": [{"date": "2024-07-01", "quality": "high", "source": "api", "write": True}]}
    _t4y2 = {"days": [{"date": "2024-07-01", "quality": "high", "device_id": "A", "device_name": "N"}]}

    def _tmps4y2():
        return sorted(p.name for p in _b.rglob("*.tmp"))

    # fsync: counted
    _fs = []
    with patch.object(_gb4n, "backup_quality_log"), patch.object(_aio4y2.os, "fsync", _fsync_spy4y2(_fs)):
        _r = quality._save_quality_log(_d4y2)
    check("4y2 save: the quality log is fsynced once", _r is True and len(_fs) == 1)
    _fs = []
    with patch.object(_aio4y2.os, "fsync", _fsync_spy4y2(_fs)):
        quality.save_device_table(_t4y2)
    check("4y2 device table: fsynced once", len(_fs) == 1 and cfg.DEVICE_TABLE_FILE.is_file())

    # a file system without fsync still takes both (soft)
    _fs = []
    with patch.object(_gb4n, "backup_quality_log"), patch.object(_aio4y2.os, "fsync", _fsync_spy4y2(_fs, fail=True)):
        _r = quality._save_quality_log(_d4y2)
        quality.save_device_table({"days": [{"date": "2024-07-01", "quality": "high", "device_id": "A", "device_name": "N2"}]})
    check("4y2 a file system without fsync still takes the log and the table (soft)",
          _r is True and len(_fs) == 2 and _tmps4y2() == []
          and json.loads(cfg.QUALITY_LOG_FILE.read_text(encoding="utf-8"))["days"][0]["date"] == "2024-07-01"
          and json.loads(cfg.DEVICE_TABLE_FILE.read_text(encoding="utf-8"))[0]["name"] == "N2")

    # a file locked for a moment is tried again: two locked, then free (pauses 0.1 and 0.2)
    for _label, _call, _target in (
            ("quality log", lambda: quality._save_quality_log(_d4y2, skip_backup=True), "quality_log.json"),
            ("device table", lambda: quality.save_device_table(_t4y2), "device_table.json")):
        _rep, _st = _lock4y2(_target, free_after=2)
        _sl = []
        with patch("os.replace", _rep), patch.object(_aio4y2.time, "sleep", _sl.append):
            _call()
        check(f"4y2 {_label}: a file locked for a moment is tried again and then written (2 locked, 1 free, pauses 0.1 and 0.2)",
              _st["calls"] == 3 and [round(p, 3) for p in _sl] == [0.1, 0.2] and _tmps4y2() == [])

    # a file that stays locked: five tries with four pauses, nothing raised, the stored file untouched, no .tmp, no backup
    _log_before = cfg.QUALITY_LOG_FILE.read_bytes()
    _tbl_before = cfg.DEVICE_TABLE_FILE.read_bytes()
    _rep, _st = _lock4y2("quality_log.json")
    _sl = []
    with patch.object(_gb4n, "backup_quality_log") as _bk, patch("os.replace", _rep), patch.object(_aio4y2.time, "sleep", _sl.append):
        _r = quality._save_quality_log({"days": [{"date": "2024-07-09"}]})
    check("4y2 save: a log that stays locked: False after five tries (pauses 0.1 .. 0.4), the stored log untouched, no .tmp, no backup trigger",
          _r is False and _st["calls"] == 5 and [round(p, 3) for p in _sl] == [0.1, 0.2, 0.3, 0.4]
          and cfg.QUALITY_LOG_FILE.read_bytes() == _log_before and _tmps4y2() == [] and not _bk.called)
    _rep, _st = _lock4y2("device_table.json")
    _sl = []
    with patch("os.replace", _rep), patch.object(_aio4y2.time, "sleep", _sl.append):
        quality.save_device_table({"days": [{"date": "2024-07-09", "quality": "high", "device_id": "Z", "device_name": "Z"}]})
    check("4y2 device table: a table that stays locked: five tries, four pauses, nothing raised, the stored table untouched, no .tmp",
          _st["calls"] == 5 and len(_sl) == 4 and cfg.DEVICE_TABLE_FILE.read_bytes() == _tbl_before and _tmps4y2() == [])

    with patch("os.replace", side_effect=OSError("disk full")):
        _r, _calls = _qlogged(quality.save_device_table, {"days": []})
    check("4y2 device table: a failing write is logged as a warning (nothing raised)",
          ("warning", "  Could not write device_table.json: disk full") in _calls
          and not any("written" in m for lv, m in _calls))

    # writing the temp file itself fails: False, stored files untouched, no .tmp
    with patch.object(_gb4n, "backup_quality_log") as _bk, patch.object(_aio4y2, "sync_file", side_effect=OSError("disk full")):
        _r = quality._save_quality_log({"days": [{"date": "2024-07-09"}]})
        quality.save_device_table({"days": []})
    check("4y2 a temp file that cannot be written: log False, log and table untouched, no .tmp, no backup trigger",
          _r is False and cfg.QUALITY_LOG_FILE.read_bytes() == _log_before and cfg.DEVICE_TABLE_FILE.read_bytes() == _tbl_before
          and _tmps4y2() == [] and not _bk.called)

    # data that cannot be written as JSON: still False and nothing raised (the dumps sits inside the try), no .tmp
    with patch.object(_gb4n, "backup_quality_log") as _bk:
        _r = quality._save_quality_log({"days": [{"date": "2024-07-09", "x": object()}]})
    check("4y2 save: data that is no JSON is False, not an exception; the stored log untouched, no .tmp, no backup trigger",
          _r is False and cfg.QUALITY_LOG_FILE.read_bytes() == _log_before and _tmps4y2() == [] and not _bk.called)

    # a table that cannot be written as JSON is only a warning as well (an error that is no OSError is caught too)
    with patch("time.sleep"):
        _r, _calls = _qlogged(quality.save_device_table, {"days": [{"date": "2024-07-01", "quality": "high", "device_id": "A", "device_name": object()}]})
    check("4y2 device table: data that is no JSON is a warning, not an exception; the stored table untouched, no .tmp",
          any(lv == "warning" and "Could not write device_table.json" in m for lv, m in _calls)
          and cfg.DEVICE_TABLE_FILE.read_bytes() == _tbl_before and _tmps4y2() == [])

    # a folder that is gone is made again by the write (as cfg.LOG_DIR.mkdir did before)
    import shutil as _sh4y2
    _sh4y2.rmtree(cfg.LOG_DIR)
    with patch.object(_gb4n, "backup_quality_log"):
        _r = quality._save_quality_log(_d4y2)
    check("4y2 save: a log folder that is gone is made again and the log written", _r is True and cfg.QUALITY_LOG_FILE.is_file())
    _sh4y2.rmtree(cfg.LOG_DIR)
    quality.save_device_table(_t4y2)
    check("4y2 device table: a log folder that is gone is made again and the table written", cfg.DEVICE_TABLE_FILE.is_file())

_src4y2 = _ast4y2.parse(Path(_qio.__file__).read_text(encoding="utf-8"))
_own4y2 = [(_n.value.id, _n.attr) for _n in _ast4y2.walk(_src4y2)
           if isinstance(_n, _ast4y2.Attribute) and isinstance(_n.value, _ast4y2.Name)
           and ((_n.value.id == "os" and _n.attr in ("replace", "fsync", "rename"))
                or (_n.value.id == "json" and _n.attr == "dump") or _n.attr == "write_text"
                or (_n.value.id == "tmp" and _n.attr == "replace"))]
check("4y2 the module has no os.replace / os.fsync / os.rename / json.dump / write_text / tmp.replace of its own (the writes go through atomic_io)",
      _own4y2 == [])

# ══════════════════════════════════════════════════════════════════════════════
#  4z. Mutation round v1.7.6.12 — survivors of the Cosmic Ray run (changed lines of quality/_maint)
# ══════════════════════════════════════════════════════════════════════════════
section("4z. garmin_quality — mutation round v1.7.6.12")


def _e9(d, **kw):
    return {"date": d, **kw}


# -- _upsert_quality: the device_source belongs to the device_id of the same entry -------------------------------------------------
_dq = {"first_day": None, "devices": [], "days": [_e9("2025-01-01", quality="standard", device_id="1", device_source="export_fit")]}
quality._upsert_quality(_dq, date(2025, 1, 1), "standard", "r", written=True, source="api", device_id="9", device_name="N", device_source=None)
check("4z _upsert_quality (existing entry): a device_id without a device_source removes the old device_source",
      _dq["days"][0]["device_id"] == "9" and "device_source" not in _dq["days"][0])
quality._upsert_quality(_dq, date(2025, 1, 1), "standard", "r", written=True, source="api", device_id="9", device_name="N", device_source="export_fit")
check("4z _upsert_quality (existing entry): a device_id with a device_source sets it", _dq["days"][0]["device_source"] == "export_fit")
_dq2 = {"first_day": None, "devices": [], "days": []}
quality._upsert_quality(_dq2, date(2025, 1, 2), "standard", "r", written=True, source="api", device_id="9", device_source="export_fit")
quality._upsert_quality(_dq2, date(2025, 1, 3), "standard", "r", written=True, source="api", device_id="9")
quality._upsert_quality(_dq2, date(2025, 1, 4), "standard", "r", written=True, source="api", device_id=None, device_source="export_fit")
_by9 = {e["date"]: e for e in _dq2["days"]}
check("4z _upsert_quality (new entry): the device_source is stored only together with a device_id",
      _by9["2025-01-02"].get("device_source") == "export_fit" and "device_source" not in _by9["2025-01-03"]
      and "device_source" not in _by9["2025-01-04"])

# -- set_device_name -----------------------------------------------------------------------------------------------------------------
_sd = {"days": [_e9("2025-01-01", device_id="111", device_name="old"), _e9("2025-01-02", device_id=111, device_name="old"),
                _e9("2025-01-03", device_id="110", device_name="old"), _e9("2025-01-04", device_id="112", device_name="old"),
                _e9("2025-01-05", device_id="1110", device_name="old"), _e9("2025-01-06", device_id=None, device_name="old"),
                _e9("2025-01-07", device_name="old")]}
check("4z set_device_name: id and name are stripped; two entries of the id (also one with the id as a number) are renamed, "
      "ids that sort just below or above it and entries without an id are not; the count is 2",
      quality.set_device_name(_sd, " 111 ", "  Fenix 7 ") == 2
      and [e["device_name"] for e in _sd["days"]] == ["Fenix 7", "Fenix 7", "old", "old", "old", "old", "old"])
_sd2 = {"days": [_e9("2025-01-01", device_id="111", device_name="old")]}
check("4z set_device_name: an empty or missing id, an empty or missing name change nothing and return 0",
      all(quality.set_device_name(_sd2, i, n) == 0 for i, n in (("", "X"), (None, "X"), ("111", ""), ("111", None), ("111", "  "), ("  ", "X")))
      and _sd2["days"][0]["device_name"] == "old")

# -- record_device_from_files --------------------------------------------------------------------------------------------------------
_rd = {"days": [_e9("2025-01-01", device_id=None, device_name=""), _e9("2025-01-05", device_id=None, device_name="Group"),
                _e9("2025-01-07", device_id="5", device_name="Own"), _e9("2025-01-08", device_id=None, device_name="")]}
_r_all = quality.record_device_from_files(
    _rd, {"2025-01-09": "x", "2025-01-08": "  ", "2025-01-07": "6", "2025-01-01": 111, "2025-01-05": "222"}, "export_fit")
check("4z record_device_from_files: one day of each kind (no entry, empty id, has an id, assigned, assigned with a name dropped) "
      "— every counter is 1 or 2, the skipped kinds in front do not end the loop",
      _r_all == {"assigned": 2, "skipped_has_id": 1, "skipped_empty_id": 1, "skipped_no_entry": 1, "names_dropped": 1}
      and {e["date"]: (e["device_id"], e["device_name"], e.get("device_source")) for e in _rd["days"]}
      == {"2025-01-01": ("111", "", "export_fit"), "2025-01-05": ("222", "", "export_fit"),
          "2025-01-07": ("5", "Own", None), "2025-01-08": (None, "", None)})
_rd2 = {"days": [_e9("2025-01-01", device_id=None, device_name="")]}
check("4z record_device_from_files: nothing to do -> every counter 0; one assignment without a name -> only 'assigned' is 1",
      quality.record_device_from_files(_rd2, {}, "export_fit") == {"assigned": 0, "skipped_has_id": 0, "skipped_empty_id": 0,
                                                                   "skipped_no_entry": 0, "names_dropped": 0}
      and quality.record_device_from_files(_rd2, {"2025-01-01": "1"}, "export_fit") == {"assigned": 1, "skipped_has_id": 0,
                                                                                        "skipped_empty_id": 0, "skipped_no_entry": 0,
                                                                                        "names_dropped": 0})

# -- record_field_labels -----------------------------------------------------------------------------------------------------------
_rl = {"days": [_e9("2025-01-01", fields={}), _e9("2025-01-02", fields={"race_predictions": "failed"}), _e9("2025-01-06"),
                _e9("2025-01-07"), _e9("2025-01-08", fields={})]}
_zero = {"set": 0, "skipped_no_entry": 0, "skipped_no_fields": 0, "skipped_bad_label": 0}
check("4z record_field_labels: nothing to label -> every counter 0",
      quality.record_field_labels(_rl, {}, "race_predictions") == _zero)
_r_lab = quality.record_field_labels(
    _rl, {"2025-01-09": "high", "2025-01-08": "bogus", "2025-01-07": "high", "2025-01-06": "bogus", "2025-01-01": "medium",
          "2025-01-02": "high"}, "race_predictions")
check("4z record_field_labels: one day without an entry, two with a label that is not known (one of them also without a fields dict: "
      "the label is judged first), one without a fields dict, two labelled — the skipped kinds in front do not end the loop",
      _r_lab == {"set": 2, "skipped_no_entry": 1, "skipped_no_fields": 1, "skipped_bad_label": 2}
      and _rl["days"][0]["fields"] == {"race_predictions": "medium"} and _rl["days"][1]["fields"] == {"race_predictions": "high"})
check("4z record_field_labels: an empty or no field name skips every label as a bad label",
      all(quality.record_field_labels(_rl, {"2025-01-01": "high", "2025-01-02": "low"}, f) == {**_zero, "skipped_bad_label": 2}
          for f in ("", None, 5)))

# -- record_field_given_up -----------------------------------------------------------------------------------------------------------
_gu = {"days": [_e9("2025-01-01"), _e9("2025-01-02", field_backfill_attempts={"race_predictions": 1}),
                _e9("2025-01-03", field_backfill_attempts={"race_predictions": 5})]}
check("4z record_field_given_up: a limit of 1 is a limit (a day without a counter is raised to 1, one at 1 is not, one above stays); "
      "0, negative, a bool, a float and a text are refused",
      quality.record_field_given_up(_gu, ["2025-01-01", "2025-01-02", "2025-01-03"], "race_predictions", 1) == 1
      and _gu["days"][0]["field_backfill_attempts"] == {"race_predictions": 1}
      and _gu["days"][2]["field_backfill_attempts"] == {"race_predictions": 5}
      and all(quality.record_field_given_up({"days": [_e9("2025-01-01")]}, ["2025-01-01"], "race_predictions", lim) == 0
              for lim in (0, -1, True, 1.5, "2")))
_gu2 = {"days": [_e9("2025-01-01", field_backfill_attempts={"race_predictions": 1})]}
check("4z record_field_given_up: a counter below the limit (1 of 2) is raised to the limit",
      quality.record_field_given_up(_gu2, ["2025-01-01"], "race_predictions", 2) == 1
      and _gu2["days"][0]["field_backfill_attempts"] == {"race_predictions": 2})
# entries that are not named (or no dict) do not end the walk; a limit of 0 does nothing even next to a negative counter
_gu3 = {"days": [_e9("2025-01-09"), "x", None, _e9("2025-01-01"), _e9("2025-01-02")]}
check("4z record_field_given_up: an entry that is not named, or no dict, in front does not stop the walk (both later named days are raised)",
      quality.record_field_given_up(_gu3, ["2025-01-01", "2025-01-02"], "race_predictions", 2) == 2
      and _gu3["days"][3]["field_backfill_attempts"] == {"race_predictions": 2}
      and _gu3["days"][4]["field_backfill_attempts"] == {"race_predictions": 2}
      and "field_backfill_attempts" not in _gu3["days"][0])
_gu4 = {"days": [_e9("2025-01-01", field_backfill_attempts={"race_predictions": -1})]}
check("4z record_field_given_up: a limit of 0 is refused even where a counter is below it (negative counter stays)",
      quality.record_field_given_up(_gu4, ["2025-01-01"], "race_predictions", 0) == 0
      and _gu4["days"][0]["field_backfill_attempts"] == {"race_predictions": -1})

# ══════════════════════════════════════════════════════════════════════════════
#  K1. v1.7.9.0 — the counter "empty_answers": empty_answer_count, should_catch_up,
#      record_empty_answer, reset_empty_answers (quality/_maint.py, facade garmin_quality)
# ══════════════════════════════════════════════════════════════════════════════
section("K1. garmin_quality — empty_answers counter and the catch-up decision (v1.7.9.0)")
import copy as _copy_k1
import quality._maint as _qm_k1


def _k1e(date_str, **extra):
    return {"date": date_str, "quality": "failed", "source": "api", "write": False, "recheck": True,
            "attempts": 1, **extra}


check("K1 the four names are exported by the facade and are the ones of _maint",
      quality.empty_answer_count is _qm_k1.empty_answer_count and quality.should_catch_up is _qm_k1.should_catch_up
      and quality.record_empty_answer is _qm_k1.record_empty_answer
      and quality.reset_empty_answers is _qm_k1.reset_empty_answers)
check("K1 the limit lives in garmin_config as a plain whole number: EMPTY_ANSWER_LIMIT == 2",
      cfg.EMPTY_ANSWER_LIMIT == 2 and type(cfg.EMPTY_ANSWER_LIMIT) is int)

# -- empty_answer_count: bad input reads as 0, never raises ---------------------------------------------------------
check("K1 empty_answer_count: a whole number > 0 is returned as it is",
      quality.empty_answer_count({"empty_answers": 1}) == 1 and quality.empty_answer_count({"empty_answers": 7}) == 7)
check("K1 empty_answer_count: no entry, no dict, no key, None, 0, negative, bool, float, text, list -> 0",
      all(quality.empty_answer_count(e) == 0 for e in (
          None, "x", [], 5, {}, {"empty_answers": None}, {"empty_answers": 0}, {"empty_answers": -1},
          {"empty_answers": True}, {"empty_answers": False}, {"empty_answers": 2.0}, {"empty_answers": "2"},
          {"empty_answers": [2]})))

# -- should_catch_up: the common decision ------------------------------------------------------------------------------
check("K1 should_catch_up: no entry (None), no counter and a counter below the limit -> True",
      quality.should_catch_up(None, 2) is True and quality.should_catch_up({}, 2) is True
      and quality.should_catch_up({"empty_answers": 1}, 2) is True)
check("K1 should_catch_up: a counter AT the limit and above it -> False",
      quality.should_catch_up({"empty_answers": 2}, 2) is False and quality.should_catch_up({"empty_answers": 9}, 2) is False)
check("K1 should_catch_up: the limit is a parameter (limit 1 gives up at 1, limit 3 does not give up at 2)",
      quality.should_catch_up({"empty_answers": 1}, 1) is False and quality.should_catch_up({"empty_answers": 2}, 3) is True)
check("K1 should_catch_up: a bad counter value reads as 0 -> True (also a bool and a float 5.0)",
      all(quality.should_catch_up({"empty_answers": v}, 2) is True for v in ("x", -4, True, 5.0, None, [9])))
check("K1 should_catch_up: attempts is no give-up marker (attempts 9, no counter -> True)",
      quality.should_catch_up({"attempts": 9, "quality": "failed"}, 2) is True)


def _k1_raises(limit):
    try:
        quality.should_catch_up({}, limit)
    except ValueError:
        return True
    return False


check("K1 should_catch_up: a limit that is no whole number of at least 1 raises ValueError (0, -1, True, 2.0, '2', None)",
      all(_k1_raises(lim) for lim in (0, -1, True, 2.0, "2", None)))

# -- record_empty_answer ---------------------------------------------------------------------------------------------------
_k1d = {"days": [_k1e("2025-03-01"), _k1e("2025-03-02", empty_answers=1), _k1e("2025-03-03", empty_answers="x"),
                 _k1e("2025-03-04", empty_answers=-5)]}
_k1_before = _copy_k1.deepcopy(_k1d)
check("K1 record_empty_answer: an entry without the key gets 1 (not '+1 on a missing key'), one at 1 gets 2",
      quality.record_empty_answer(_k1d, "2025-03-01") == 1 and quality.record_empty_answer(_k1d, date(2025, 3, 2)) == 2
      and _k1d["days"][0]["empty_answers"] == 1 and _k1d["days"][1]["empty_answers"] == 2)
check("K1 record_empty_answer: a bad value (text, negative) is replaced by 1",
      quality.record_empty_answer(_k1d, "2025-03-03") == 1 and quality.record_empty_answer(_k1d, "2025-03-04") == 1
      and _k1d["days"][2]["empty_answers"] == 1 and _k1d["days"][3]["empty_answers"] == 1)
_k1_after = _copy_k1.deepcopy(_k1d)
for _e in _k1_after["days"]:
    _e.pop("empty_answers", None)
for _e in _k1_before["days"]:
    _e.pop("empty_answers", None)
check("K1 record_empty_answer: only the one key changed (attempts, quality, recheck, write, source untouched)",
      _k1_after == _k1_before)
_k1d2 = {"days": [_k1e("2025-03-01")]}
check("K1 record_empty_answer: a day without an entry gives None and creates nothing; so does a log without 'days'",
      quality.record_empty_answer(_k1d2, "2025-03-09") is None and len(_k1d2["days"]) == 1
      and "empty_answers" not in _k1d2["days"][0] and quality.record_empty_answer({}, "2025-03-01") is None)
_k1d3 = {"days": ["x", None, {"quality": "high"}, _k1e("2025-03-01"), _k1e("2025-03-01")]}
check("K1 record_empty_answer: entries that are no dict or have no date are skipped; with two entries of one date the "
      "first changes (the one _upsert_quality updates)",
      quality.record_empty_answer(_k1d3, "2025-03-01") == 1 and _k1d3["days"][3].get("empty_answers") == 1
      and "empty_answers" not in _k1d3["days"][4])

# -- reset_empty_answers ---------------------------------------------------------------------------------------------------
_k1r = {"days": [_k1e("2025-03-01", empty_answers=2), _k1e("2025-03-02", empty_answers=0), _k1e("2025-03-03"),
                 _k1e("2025-03-04", empty_answers=2)]}
check("K1 reset_empty_answers: the key is REMOVED (an entry without it reads as 0); True when something was removed",
      quality.reset_empty_answers(_k1r, "2025-03-01") is True and "empty_answers" not in _k1r["days"][0]
      and quality.reset_empty_answers(_k1r, date(2025, 3, 2)) is True and "empty_answers" not in _k1r["days"][1])
check("K1 reset_empty_answers: no counter, no entry, no 'days' -> False, nothing changes; other days keep their counter",
      quality.reset_empty_answers(_k1r, "2025-03-03") is False and quality.reset_empty_answers(_k1r, "2025-03-09") is False
      and quality.reset_empty_answers({}, "2025-03-01") is False and _k1r["days"][3]["empty_answers"] == 2
      and _k1r["days"][0]["attempts"] == 1 and _k1r["days"][0]["recheck"] is True)
check("K1 reset_empty_answers: entries that are no dict are skipped, the walk goes on",
      quality.reset_empty_answers({"days": [None, "x", _k1e("2025-03-01", empty_answers=1)]}, "2025-03-01") is True)
# Cosmic Ray (v1.7.9.0): a LATER date listed before the target must not match (a mutant "date >= key" took the first later entry)
_k1o = {"days": [_k1e("2025-03-05", empty_answers=2), _k1e("2025-03-01", empty_answers=2)]}
check("K1 reset_empty_answers: only the entry of exactly that date is touched, even when a later date comes first",
      quality.reset_empty_answers(_k1o, "2025-03-01") is True and _k1o["days"][0]["empty_answers"] == 2
      and "empty_answers" not in _k1o["days"][1])

# -- _upsert_quality / record_attempt leave the counter alone (other callers must not reset or count) -----------------------
for _lbl in ("high", "standard", "failed"):
    _k1u = {"days": [_k1e("2025-03-01", empty_answers=2)]}
    _qm_k1._upsert_quality(_k1u, date(2025, 3, 1), _lbl, "r", written=_lbl != "failed", source="api")
    check(f"K1 _upsert_quality with label '{_lbl}' neither resets nor raises the counter (stays 2)",
          _k1u["days"][0]["empty_answers"] == 2)
with _isolated_log_env("k1_rec") as _b:
    _k1l = {"first_day": "2025-03-01", "devices": [], "days": [_k1e("2025-03-01", empty_answers=2)]}
    quality.record_attempt(_k1l, date(2025, 3, 1), "high", "r", written=True, source="api")
    check("K1 record_attempt (saves the log) keeps the counter too; it is in the saved file",
          quality._load_quality_log()["days"][0]["empty_answers"] == 2)

# -- the counter is no part of the log checksum, so counting does not look like tampering --------------------------------
_k1c = {"days": [_k1e("2025-03-01")]}
_k1_sum = quality._compute_checksum(_k1c)
quality.record_empty_answer(_k1c, "2025-03-01")
check("K1 counting does not change the log checksum", quality._compute_checksum(_k1c) == _k1_sum)

# ══════════════════════════════════════════════════════════════════════════════
#  K2. v1.7.9.1 — the retry window of _upsert_quality (default 130)
# ══════════════════════════════════════════════════════════════════════════════
section("K2. garmin_quality — retry window default and age edge of _upsert_quality (v1.7.9.1)")
import datetime as _dt_k2

check("K2 the window default of garmin_config is 130 (a plain int)",
      cfg.INTRADAY_RETRY_WINDOW_DAYS == 130 and type(cfg.INTRADAY_RETRY_WINDOW_DAYS) is int)


def _k2_up(age, existing=False):
    """_upsert_quality for a 'standard' day of the given age, prev_high=True, window NOT patched; the recheck flag."""
    day = _dt_k2.date.today() - _dt_k2.timedelta(days=age)
    data = {"days": [{"date": day.isoformat(), "quality": "failed", "recheck": True, "attempts": 1}] if existing else []}
    quality._upsert_quality(data, day, "standard", "r", prev_high=True)
    return data["days"][0]["recheck"]


# Ist-Stand, pinned and NOT aligned: _upsert_quality tests `day_age < window`, so a day of age 130 gets recheck=False,
# while the timers of the controller take a day of age 130 (`d >= today - 130`, one day more). Both branches
# (new entry, existing entry) are covered; a window of 180 would turn the ages 130 and 150 into True.
check("K2 _upsert_quality, new entry: age 129 -> recheck True, age 130 -> False, age 150 -> False (day_age < 130)",
      [_k2_up(a) for a in (129, 130, 150)] == [True, False, False])
check("K2 _upsert_quality, existing entry: age 129 -> recheck True, age 130 -> False, age 150 -> False (day_age < 130)",
      [_k2_up(a, existing=True) for a in (129, 130, 150)] == [True, False, False])

# ══════════════════════════════════════════════════════════════════════════════
#  K2a. v1.7.9.1 — recheck_is_open: the one decision "does this recheck flag still count?"
# ══════════════════════════════════════════════════════════════════════════════
section("K2a. garmin_quality — recheck_is_open value table (v1.7.9.1)")
import copy as _copy_k2a
import sys as _sys_k2a

_K2A_NOW = _dt_k2.date.today()


def _ro_day(age, today=None):
    return ((today or _K2A_NOW) - _dt_k2.timedelta(days=age)).isoformat()


def _ro_e(age=0, quality_label="standard", recheck=True, key="quality", today=None, **extra):
    e = {"date": _ro_day(age, today), "recheck": recheck, **extra}
    if key:
        e[key] = quality_label
    return e


_qm_k2a = _sys_k2a.modules["quality._maint"]
check("K2a recheck_is_open: the facade exports the function of quality/_maint.py",
      quality.recheck_is_open is _qm_k2a.recheck_is_open)

# -- not an entry, no flag --------------------------------------------------------------------------------------------------
check("K2a recheck_is_open: no dict (None, list, text, number, tuple, bool) -> False, never raises",
      all(quality.recheck_is_open(x) is False for x in (None, [], ["recheck"], "x", 5, (), True, 1.5)))
check("K2a recheck_is_open: an empty dict -> False",
      quality.recheck_is_open({}) is False)
check("K2a recheck_is_open: recheck missing, False, None, 0, '' or [] -> False (also for a failed day)",
      all(quality.recheck_is_open(_ro_e(5, recheck=r, quality_label=q)) is False
          for r in (False, None, 0, "", []) for q in ("standard", "failed"))
      and quality.recheck_is_open({"date": _ro_day(5), "quality": "standard"}) is False
      and quality.recheck_is_open({"date": _ro_day(5), "quality": "failed"}) is False)
check("K2a recheck_is_open: truthiness decides like e.get('recheck') always did: True, 1, 'yes', 'false' (a text), [0] -> True, as a bool",
      all(quality.recheck_is_open(_ro_e(5, recheck=r)) is True for r in (True, 1, "yes", "false", [0])))

# -- the window, standard days (default 130 days, age at most the window counts) ------------------------------------------
check("K2a recheck_is_open: default window is 130 (the test below relies on it)", cfg.INTRADAY_RETRY_WINDOW_DAYS == 130)
check("K2a recheck_is_open: a standard day of age 0, 1, 129, 130 -> True; age 131, 180, 500 -> False (age <= 130)",
      [quality.recheck_is_open(_ro_e(a)) for a in (0, 1, 129, 130, 131, 180, 500)]
      == [True, True, True, True, False, False, False])
check("K2a recheck_is_open: the window edge is INCLUSIVE (age 130 True), unlike _upsert_quality's `<` (age 130 False)",
      quality.recheck_is_open(_ro_e(130)) is True and _k2_up(130) is False)
check("K2a recheck_is_open: a day in the future (age -3) -> True",
      quality.recheck_is_open(_ro_e(-3)) is True)
check("K2a recheck_is_open: the label 'high' and a bulk/api source make no difference, only quality 'failed' does",
      [quality.recheck_is_open(_ro_e(a, quality_label=q, source=s))
       for q in ("high", "standard", "legacy", "") for s in ("bulk", "api") for a in (130, 131)]
      == [True, False] * 8)

# -- failed: no window ------------------------------------------------------------------------------------------------------
check("K2a recheck_is_open: a failed day keeps its recheck at every age (0, 130, 131, 500, 5000)",
      all(quality.recheck_is_open(_ro_e(a, quality_label="failed")) is True for a in (0, 130, 131, 500, 5000)))
check("K2a recheck_is_open: a failed day counts even with a missing, empty or unreadable date",
      all(quality.recheck_is_open({"quality": "failed", "recheck": True, **d}) is True
          for d in ({}, {"date": None}, {"date": ""}, {"date": "kaputt"}, {"date": 20240101})))
check("K2a recheck_is_open: _maint reads the same garmin_config module the tests patch", _qm_k2a.cfg is cfg)
with patch.object(cfg, "INTRADAY_RETRY_WINDOW_DAYS", 7):
    check("K2a recheck_is_open: with the window patched to 7 a failed day of age 500 stays True",
          quality.recheck_is_open(_ro_e(500, quality_label="failed")) is True)

# -- old key 'category' ---------------------------------------------------------------------------------------------------
check("K2a recheck_is_open: the old key 'category' is read when 'quality' is absent: failed -> True at age 500",
      quality.recheck_is_open(_ro_e(500, quality_label="failed", key="category")) is True)
check("K2a recheck_is_open: the old key 'category' with another label follows the window (130 True, 131 False)",
      [quality.recheck_is_open(_ro_e(a, quality_label="standard", key="category")) for a in (130, 131)] == [True, False])
check("K2a recheck_is_open: 'quality' wins over 'category' (quality standard, category failed -> window; the reverse -> True)",
      quality.recheck_is_open(_ro_e(500, quality_label="standard", category="failed")) is False
      and quality.recheck_is_open(_ro_e(500, quality_label="failed", category="high")) is True)
check("K2a recheck_is_open: neither 'quality' nor 'category' -> not failed, the window decides (131 False, 130 True)",
      [quality.recheck_is_open(_ro_e(a, key=None)) for a in (130, 131)] == [True, False])

# -- a date that cannot be read -------------------------------------------------------------------------------------------
check("K2a recheck_is_open: standard day, date missing / None / '' / junk / number / list / bad calendar date -> False, never raises",
      all(quality.recheck_is_open({"quality": "standard", "recheck": True, **d}) is False
          for d in ({}, {"date": None}, {"date": ""}, {"date": "kaputt"}, {"date": 20240101},
                    {"date": [2024, 1, 1]}, {"date": "2026-13-45"}, {"date": "2026-02-30"})))

# -- today: given or None -------------------------------------------------------------------------------------------------
_k2a_far = _K2A_NOW + _dt_k2.timedelta(days=50)
check("K2a recheck_is_open: today as a date: a day of age 100 is in with today = real today, out with today 50 days later",
      quality.recheck_is_open(_ro_e(100), today=_K2A_NOW) is True
      and quality.recheck_is_open(_ro_e(100), today=_k2a_far) is False
      and quality.recheck_is_open(_ro_e(100), today=_K2A_NOW + _dt_k2.timedelta(days=30)) is True)
check("K2a recheck_is_open: today None means date.today() (same result as passing it)",
      quality.recheck_is_open(_ro_e(130), today=None) is True and quality.recheck_is_open(_ro_e(131), today=None) is False
      and quality.recheck_is_open(_ro_e(131)) == quality.recheck_is_open(_ro_e(131), today=_K2A_NOW))
_k2a_fixed = _dt_k2.date(2030, 6, 15)
check("K2a recheck_is_open: a fixed `today` is independent of the real date (age counted from it, edge 130 / 131)",
      quality.recheck_is_open(_ro_e(130, today=_k2a_fixed), today=_k2a_fixed) is True
      and quality.recheck_is_open(_ro_e(131, today=_k2a_fixed), today=_k2a_fixed) is False)

# -- the window is read at call time ----------------------------------------------------------------------------------------
with patch.object(cfg, "INTRADAY_RETRY_WINDOW_DAYS", 7):
    check("K2a recheck_is_open: window 7 -> age 7 True, age 8 False (patched after import: read at call time)",
          [quality.recheck_is_open(_ro_e(a)) for a in (0, 7, 8, 130)] == [True, True, False, False])
with patch.object(cfg, "INTRADAY_RETRY_WINDOW_DAYS", 200):
    check("K2a recheck_is_open: window 200 -> age 130, 131, 180, 200 True; age 201 False",
          [quality.recheck_is_open(_ro_e(a)) for a in (130, 131, 180, 200, 201)] == [True, True, True, True, False])
check("K2a recheck_is_open: after the patches the default is back (131 False)",
      quality.recheck_is_open(_ro_e(131)) is False)

# -- pure ---------------------------------------------------------------------------------------------------------------------
_k2a_pe = _ro_e(131, extra_key=[1, 2])
_k2a_pe_copy = _copy_k2a.deepcopy(_k2a_pe)
quality.recheck_is_open(_k2a_pe)
check("K2a recheck_is_open: does not change the entry", _k2a_pe == _k2a_pe_copy)
check("K2a recheck_is_open: the result is a real bool in every branch",
      all(type(quality.recheck_is_open(e)) is bool for e in (
          None, {}, _ro_e(5, recheck=False), _ro_e(5, quality_label="failed"), _ro_e(5), _ro_e(500),
          {"quality": "standard", "recheck": "yes"}, _ro_e(5, recheck="yes"))))

# ══════════════════════════════════════════════════════════════════════════════
#  K2a. v1.7.9.1 — get_archive_stats counts only open rechecks (Ist-Stand first: every flag counted)
# ══════════════════════════════════════════════════════════════════════════════
section("K2a. garmin_quality — get_archive_stats 'recheck' (v1.7.9.1)")


def _k2a_day(age):
    return (_dt_k2.date.today() - _dt_k2.timedelta(days=age)).isoformat()


def _k2a_stats(entries):
    p = _TMPDIR / "k2a_stats.json"
    p.write_text(json.dumps({"days": entries}), encoding="utf-8")
    return quality.get_archive_stats(p)


_K2A_ENTRIES = [
    {"date": _k2a_day(100), "quality": "standard", "source": "bulk", "recheck": True},
    {"date": _k2a_day(130), "quality": "standard", "source": "api", "recheck": True},
    {"date": _k2a_day(131), "quality": "standard", "source": "bulk", "recheck": True},
    {"date": _k2a_day(180), "quality": "standard", "source": "api", "recheck": True},
    {"date": _k2a_day(500), "quality": "failed", "source": "api", "recheck": True},
    {"date": _k2a_day(7), "quality": "high", "source": "api", "recheck": False},
    {"date": _k2a_day(8), "quality": "standard", "source": "api"},
]
_s = _k2a_stats(_K2A_ENTRIES)
# (Ist-Stand before K2.7a: "recheck" was 5, every flagged day)
check("K2a 'recheck' counts the open flags only: bulk age 100, api age 130 and failed age 500 (3 of 5 flagged); "
      "the stale ones (bulk 131, api 180) are not counted",
      _s["recheck"] == 3)
check("K2a the other numbers do not change: total 7, high 1, standard 5, failed 1",
      (_s["total"], _s["high"], _s["standard"], _s["failed"]) == (7, 1, 5, 1))
check("K2a 'recheck' equals the number of entries for which recheck_is_open is True (one rule, no second copy)",
      _s["recheck"] == sum(1 for _e in _K2A_ENTRIES if quality.recheck_is_open(_e)))
check("K2a the other keys are still there and unchanged (date range, last api / bulk)",
      (_s["date_min"], _s["date_max"], _s["last_api"], _s["last_bulk"])
      == (_k2a_day(500), _k2a_day(7), _k2a_day(7), _k2a_day(100)))
with patch.object(cfg, "INTRADAY_RETRY_WINDOW_DAYS", 200):
    check("K2a window 200: age 131 and 180 are open again (5 of 5 flagged days)", _k2a_stats(_K2A_ENTRIES)["recheck"] == 5)
with patch.object(cfg, "INTRADAY_RETRY_WINDOW_DAYS", 7):
    check("K2a window 7: only the failed day is open", _k2a_stats(_K2A_ENTRIES)["recheck"] == 1)
check("K2a a log without any flag, and an empty log: 'recheck' is 0",
      _k2a_stats([{"date": _k2a_day(3), "quality": "high"}])["recheck"] == 0 and _k2a_stats([])["recheck"] == 0)
check("K2a a flagged day without a date counts only when it is failed (a date that cannot be read is no open flag)",
      _k2a_stats([{"quality": "standard", "recheck": True}])["recheck"] == 0
      and _k2a_stats([{"quality": "failed", "recheck": True}])["recheck"] == 1)

# P4h: a quality log whose list of days holds anything but entries (dicts) cannot reach the marking functions: the loader
# answers a fresh log flagged 'log unreadable', and the finish step of the Personal run refuses such a log.
import garmin_personal_finish as _fin_p4h

for _bad_name, _bad_days in (
        ("a number", [1]), ("a text", ["2026-12-01"]), ("null", [None]), ("a list", [[]]),
        ("a good entry and a number", [{"date": "2026-12-01", "quality": "high", "write": True}, 5])):
    with _isolated_log_env("p4h_nondict"):
        _put_log({"first_day": "2026-12-01", "devices": [], "days": _bad_days})
        with patch.object(_q_backup_mod, "restore_quality_log", return_value=None):
            _nd = quality._load_quality_log()
        check(f"P4h loader: a days list holding {_bad_name} gives a fresh log (no days) flagged 'log unreadable'",
              _nd["days"] == [] and _nd["integrity_warnings"] == ["log unreadable"])
        check(f"P4h finish: such a log (a days list holding {_bad_name}) is not usable, so the Personal run does not extend or save it",
              _fin_p4h.log_is_usable(_nd, True) is False)

summary()
