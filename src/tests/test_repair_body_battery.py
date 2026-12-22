#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_repair_body_battery.py — garmin_repair_body_battery
BODY-BATTERY-REPAIR v1.7.9.7 — removable (see the module's removal list).

Covers: find_candidates (what counts as a candidate, what is ignored or unusable, folders, read-only),
repair_body_battery on synthetic days (dry run, real run, second run, safety copy and its refusal, the rule that
only the three fields may change, the day resolved with an export, write failures, a write that leaves the day
empty, the shared quality log, stop, lock) and the number rule.

Run from the project folder:
    python tests/test_repair_body_battery.py

All data is synthetic; shared setup lives in gla_testenv.py.
"""

import copy
import importlib.util
import json
from pathlib import Path
from unittest.mock import patch

from gla_testenv import cfg, _cfg_values, _isolated_log_env, _put_log  # sets up the environment; must precede garmin_* imports
from support import check, section, summary

import garmin_migration_snapshot as snap
import garmin_normalizer as normalizer
import garmin_quality as quality
import garmin_writer as writer

section("B. garmin_repair_body_battery (v1.7.9.7)")
import garmin_repair_body_battery as rb

AGG = {"bodyBatteryHighestValue": 88, "bodyBatteryLowestValue": 23, "bodyBatteryMostRecentValue": 61}
FIELDS = ("body_battery_max", "body_battery_min", "body_battery_end")
OLD = "2024-01-01"


class _Rec:
    """Stand-in for a module logger — keeps the messages per level."""
    def __init__(self):
        self.m = {"debug": [], "info": [], "warning": [], "error": []}

    def debug(self, s, *a, **k):
        self.m["debug"].append(s)

    def info(self, s, *a, **k):
        self.m["info"].append(s)

    def warning(self, s, *a, **k):
        self.m["warning"].append(s)

    def error(self, s, *a, **k):
        self.m["error"].append(s)


def _raw_path(d):
    return cfg.RAW_DIR / f"garmin_raw_{d}.json"


def _sum_path(d):
    return cfg.SUMMARY_DIR / f"garmin_{d}.json"


def _w(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def _raw(d, agg=True, series=False, steps=7000):
    us = {"totalSteps": steps}
    if agg:
        us.update(AGG)
    raw = {"date": d, "user_summary": us, "stats": dict(us), "heart_rates": {"restingHeartRate": 50}}
    if series:
        raw["stress"] = {"bodyBatteryValuesArray": [[1, "MEASURED", 40, 1.0], [2, "MEASURED", 70, 1.0]]}
    return raw


def _without_bb(raw):
    """What summarize() saw before v1.7.9.7: no aggregates, no series."""
    r = copy.deepcopy(raw)
    for sec in ("user_summary", "stats"):
        for k in AGG:
            r.get(sec, {}).pop(k, None)
    if isinstance(r.get("stress"), dict):
        r["stress"].pop("bodyBatteryValuesArray", None)
    return r


def _put(d, raw=None, stored="empty"):
    """A raw day and its stored summary: 'empty' = as built before the fallback, 'full' = as built now."""
    raw = _raw(d) if raw is None else raw
    _w(_raw_path(d), raw)
    if stored == "empty":
        _w(_sum_path(d), normalizer.summarize(_without_bb(raw)))
    elif stored == "full":
        _w(_sum_path(d), normalizer.summarize(raw))
    elif stored is not None:
        _w(_sum_path(d), stored)
    return raw


def _stored(d):
    return json.loads(_sum_path(d).read_text(encoding="utf-8"))


def _bb(s):
    return tuple(s["stress"].get(k) for k in FIELDS)


def _rest(s):
    return rb._without_fields(s)


def _bytes(folder, pattern):
    return {p.name: p.read_bytes() for p in sorted(folder.glob(pattern))}


def _snap_dir(base):
    return base / "backup" / "migration"


def _zips(base):
    f = _snap_dir(base)
    return sorted(p.name for p in f.glob("*.zip")) if f.exists() else []


def _qe(d):
    return {"date": d, "quality": "standard", "source": "api", "write": True, "recheck": False,
            "attempts": 0, "last_checked": OLD, "last_attempt": None, "fields": {}}


def _log(*dates):
    return {"first_day": "2025-06-01", "devices": [], "days": [_qe(d) for d in dates]}


def _scenario(base):
    """Eleven days, each a case of the rule; the quality log knows all of them."""
    cfg.SUMMARY_DIR = base / "summary"
    _put("2025-07-01")                                                  # aggregates only, summary empty -> repair
    _put("2025-07-02", stored="full")                                   # summary holds the values already
    _put("2025-07-03", _raw("2025-07-03", agg=False))                   # no aggregates, no series: nothing to give
    _put("2025-07-04", _raw("2025-07-04", agg=False, series=True))      # a series the summary lacks -> repair
    _w(_sum_path("2025-07-05"), normalizer.summarize(_without_bb(_raw("2025-07-05"))))
    _raw_path("2025-07-05").write_text("{", encoding="utf-8")           # raw file damaged
    _put("2025-07-06")
    _sum_path("2025-07-06").write_text("{", encoding="utf-8")           # summary file damaged
    _w(_raw_path("2025-07-07"), _raw("2025-07-07"))                     # raw day without a summary file: left to the migration
    _full = normalizer.summarize(_raw("2025-07-08"))
    _full["stress"]["body_battery_min"] = None
    _full["stress"]["body_battery_end"] = None
    _put("2025-07-08", stored=_full)                                    # holds one of the three: not empty
    _bad = _raw("2025-07-09")
    _bad["user_summary"].update({"bodyBatteryHighestValue": True, "bodyBatteryLowestValue": "23", "bodyBatteryMostRecentValue": None})
    _bad["stats"] = dict(_bad["user_summary"])
    _put("2025-07-09", _bad)                                            # aggregates that are no numbers: nothing to give
    _put("2025-07-10", _raw("2025-07-10", steps=5000), stored=normalizer.summarize(_without_bb(_raw("2025-07-10", steps=1))))
    _put("2025-07-11")                                                  # a second plain case
    _w(cfg.RAW_DIR / "garmin_raw_notadate.json", _raw("2025-07-12"))   # no date in the name: ignored
    _put_log(_log(*[f"2025-07-{n:02d}" for n in range(1, 12)]))


# ═════════════════════════════════════════════════════════════
#  1. the number rule
# ═════════════════════════════════════════════════════════════
section("B1. what counts as a value")
check("B1 ints (also 0 and a huge one) and finite floats count",
      all(rb._is_value(v) for v in (0, 61, 61.0, 10 ** 400, -1)))
check("B1 a boolean, text, None, a list, a dict, NaN and Infinity do not",
      not any(rb._is_value(v) for v in (True, False, "61", None, [61], {"v": 61}, float("nan"), float("inf"), float("-inf"))))
check("B1 the three fields are the three of the summary, in that order",
      rb.FIELDS == FIELDS)

# ═════════════════════════════════════════════════════════════
#  2. find_candidates
# ═════════════════════════════════════════════════════════════
section("B2. find_candidates")
with _isolated_log_env("rb_find") as _b:
    check("B2 no raw folder, no summary folder -> nothing found",
          rb.find_candidates() == {"repairable": [], "unusable": []})
    cfg.SUMMARY_DIR = _b / "summary"
    check("B2 a raw folder that is missing finds nothing and does not fail",
          rb.find_candidates(raw_dir=_b / "nowhere", summary_dir=cfg.SUMMARY_DIR) == {"repairable": [], "unusable": []})
    _scenario(_b)
    _raw_before, _sum_before = _bytes(cfg.RAW_DIR, "*.json"), _bytes(cfg.SUMMARY_DIR, "*.json")
    _f = rb.find_candidates()
    check("B2 candidates: aggregates only (01), a series the summary lacks (04), the day whose summary differs elsewhere (10, "
          "an upper bound: the run decides), the second plain case (11)",
          _f["repairable"] == ["2025-07-01", "2025-07-04", "2025-07-10", "2025-07-11"])
    check("B2 a day that holds the values (02), has nothing to give (03), holds one of the three (08) or has aggregates that are "
          "no numbers (09) is not a candidate",
          all(d not in _f["repairable"] for d in ("2025-07-02", "2025-07-03", "2025-07-08", "2025-07-09")))
    check("B2 a damaged raw file (05) and a damaged summary file (06) are unusable, not silent",
          _f["unusable"] == ["2025-07-05", "2025-07-06"])
    check("B2 a raw day without a summary file (07) and a file name without a date are ignored, in no list",
          all(d not in _f["repairable"] + _f["unusable"] for d in ("2025-07-07", "notadate", "2025-07-12")))
    check("B2 it only looks: no raw file and no summary file changes, none is added",
          _bytes(cfg.RAW_DIR, "*.json") == _raw_before and _bytes(cfg.SUMMARY_DIR, "*.json") == _sum_before)
    _other_raw, _other_sum = _b / "other_raw", _b / "other_sum"
    _w(_other_raw / "garmin_raw_2025-08-01.json", _raw("2025-08-01"))
    _w(_other_sum / "garmin_2025-08-01.json", normalizer.summarize(_without_bb(_raw("2025-08-01"))))
    check("B2 explicit folders are looked at, not the configured ones",
          rb.find_candidates(raw_dir=_other_raw, summary_dir=_other_sum)["repairable"] == ["2025-08-01"])
    check("B2 a summary folder that is missing finds nothing",
          rb.find_candidates(raw_dir=_other_raw, summary_dir=_b / "nowhere") == {"repairable": [], "unusable": []})

# ═════════════════════════════════════════════════════════════
#  3. repair_body_battery: dry run, real run, second run
# ═════════════════════════════════════════════════════════════
section("B3. repair_body_battery")
with _isolated_log_env("rb_run") as _b:
    with _cfg_values(MIGRATION_BACKUP_DIR=_snap_dir(_b)):
        _scenario(_b)
        _raw0, _sum0, _log0 = _bytes(cfg.RAW_DIR, "*.json"), _bytes(cfg.SUMMARY_DIR, "*.json"), cfg.QUALITY_LOG_FILE.read_bytes()
        _r = rb.repair_body_battery(dry_run=True)
        check("B3 dry run: three days would be repaired, one would change another field (10) and stays, none failed",
              (_r["ok"], _r["failed"], _r["differs"], _r["skipped"]) == (3, 0, ["2025-07-10"], 0)
              and [i["status"] for i in _r["items"]] == ["would_repair", "would_repair", "differs", "would_repair"])
        check("B3 dry run writes nothing: raw, summaries and the quality log are byte-identical, no safety copy is made",
              _bytes(cfg.RAW_DIR, "*.json") == _raw0 and _bytes(cfg.SUMMARY_DIR, "*.json") == _sum0
              and cfg.QUALITY_LOG_FILE.read_bytes() == _log0 and _zips(_b) == [] and _r["safety_copy"] is None)
        check("B3 dry run reports the unreadable files too",
              _r["unusable"] == ["2025-07-05", "2025-07-06"])

        _before = {d: _stored(d) for d in ("2025-07-01", "2025-07-04", "2025-07-11")}
        _lock_seen, _real = [], writer.write_summary_only

        def _ws(s, d):
            _lock_seen.append(quality.QUALITY_LOCK.locked())
            return _real(s, d)

        _rec = _Rec()
        _save_locked, _real_save = [], quality._save_quality_log

        def _sv_locked(data, **kw):
            _save_locked.append(quality.QUALITY_LOCK.locked())
            return _real_save(data, **kw)

        with patch.object(writer, "write_summary_only", side_effect=_ws), \
                patch.object(quality, "_save_quality_log", side_effect=_sv_locked), \
                patch.object(rb, "log", _rec):
            _r = rb.repair_body_battery()
        check("B3 the real run: three days repaired, the day that would change another field is reported and left, none failed",
              (_r["ok"], _r["failed"], _r["differs"], _r["stopped"]) == (3, 0, ["2025-07-10"], False)
              and [i["status"] for i in _r["items"]] == ["repaired", "repaired", "differs", "repaired"])
        check("B3 the aggregates arrive in the summary (88, 23, 61); the series day gets its series values (70, 40, 70)",
              _bb(_stored("2025-07-01")) == (88, 23, 61) and _bb(_stored("2025-07-11")) == (88, 23, 61)
              and _bb(_stored("2025-07-04")) == (70.0, 40.0, 70.0))
        check("B3 only the three fields changed: every other key of the repaired summaries is exactly as it was",
              all(_rest(_stored(d)) == _rest(_before[d]) for d in _before))
        check("B3 the day that would have changed another field (10) is byte-identical, and so is every day that was not a "
              "candidate (held, nothing to give, damaged, partial, no numbers)",
              all(_sum0[f"garmin_{d}.json"] == _sum_path(d).read_bytes() for d in
                  ("2025-07-02", "2025-07-03", "2025-07-05", "2025-07-06", "2025-07-08", "2025-07-09", "2025-07-10")))
        check("B3 no raw file changed and none was added; a summary was neither added nor removed",
              _bytes(cfg.RAW_DIR, "*.json") == _raw0
              and sorted(_bytes(cfg.SUMMARY_DIR, "*.json")) == sorted(_sum0))
        check("B3 the day that stayed is named in the log (warning) and in the result",
              sum(1 for m in _rec.m["warning"] if "2025-07-10" in m and "another field" in m) == 1)
        _zip = _zips(_b)
        check("B3 a safety copy was made first, is checked and named in the result",
              len(_zip) == 1 and _r["safety_copy"] == _zip[0]
              and snap.verify_snapshot(_snap_dir(_b) / _zip[0])["ok"] is True)
        check("B3 write_summary_only ran under one continuous QUALITY_LOCK hold, once per repaired day; so did every save of the log "
              "(one per day and one at the end)",
              _lock_seen == [True] * 3 and _save_locked == [True] * 4)
        _by = {e["date"]: e for e in quality._load_quality_log()["days"]}
        check("B3 the repaired days are marked in the quality log (last_checked), no other day is",
              all(_by[d]["last_checked"] != OLD for d in ("2025-07-01", "2025-07-04", "2025-07-11"))
              and all(_by[d]["last_checked"] == OLD for d in ("2025-07-02", "2025-07-03", "2025-07-05", "2025-07-06", "2025-07-10")))

        _sum1 = _bytes(cfg.SUMMARY_DIR, "*.json")
        _r2 = rb.repair_body_battery()
        check("B3 the second run adds no safety copy (only a 'differs' day is left)", _zips(_b) == _zip and _r2["safety_copy"] is None)
        check("B3 a second run repairs nothing and writes nothing: the three repaired days are no candidates any more, the day that "
              "differs stays reported",
              _r2["ok"] == 0 and _r2["differs"] == ["2025-07-10"] and _bytes(cfg.SUMMARY_DIR, "*.json") == _sum1
              and rb.find_candidates()["repairable"] == ["2025-07-10"])

# ═════════════════════════════════════════════════════════════
#  4. refusals and failures
# ═════════════════════════════════════════════════════════════
section("B4. no safety copy, failures, stop")
with _isolated_log_env("rb_nocopy") as _b:
    with _cfg_values(MIGRATION_BACKUP_DIR=_snap_dir(_b)):
        _scenario(_b)
        _sum0 = _bytes(cfg.SUMMARY_DIR, "*.json")
        _rec = _Rec()
        with patch.object(snap, "create_snapshot", return_value={"ok": False, "path": None, "reason": "disk full"}), \
                patch.object(rb, "log", _rec):
            _r = rb.repair_body_battery()
        check("B4 without a safety copy nothing is written: failed 1, the reason named, every summary byte-identical",
              _r["failed"] == 1 and _r["reason"] == "disk full" and _r["ok"] == 0 and _r["safety_copy"] is None
              and _bytes(cfg.SUMMARY_DIR, "*.json") == _sum0 and any("nothing written" in m for m in _rec.m["error"]))
        with patch.object(snap, "create_snapshot", return_value={"ok": True, "path": None}):
            _r = rb.repair_body_battery()
        check("B4 a 'copy' without a file counts as no copy: nothing written",
              _r["failed"] == 1 and _r["ok"] == 0 and _bytes(cfg.SUMMARY_DIR, "*.json") == _sum0)

with _isolated_log_env("rb_fail") as _b:
    with _cfg_values(MIGRATION_BACKUP_DIR=_snap_dir(_b)):
        _scenario(_b)
        _real = writer.write_summary_only
        _rec = _Rec()
        with patch.object(writer, "write_summary_only",
                          side_effect=lambda s, d: False if d == "2025-07-04" else _real(s, d)), patch.object(rb, "log", _rec):
            _r = rb.repair_body_battery()
        check("B4 one day that cannot be written (False) fails alone: the others are repaired, the loop goes on",
              (_r["ok"], _r["failed"]) == (2, 1)
              and [i["status"] for i in _r["items"]] == ["repaired", "error", "differs", "repaired"]
              and _bb(_stored("2025-07-01")) == (88, 23, 61) and _bb(_stored("2025-07-11")) == (88, 23, 61)
              and rb._holds_none(_stored("2025-07-04")))
        check("B4 the failed day has its reason in the item and the error in the log; it was marked before the write "
              "(it is only read again) and stays a candidate",
              "write_summary_only reported a failure" in _r["items"][1]["reason"] and any("2025-07-04" in m for m in _rec.m["error"])
              and {e["date"]: e for e in quality._load_quality_log()["days"]}["2025-07-04"]["last_checked"] != OLD
              and "2025-07-04" in rb.find_candidates()["repairable"])

with _isolated_log_env("rb_silent") as _b:
    with _cfg_values(MIGRATION_BACKUP_DIR=_snap_dir(_b)):
        _scenario(_b)
        with patch.object(writer, "write_summary_only", return_value=True):
            _r = rb.repair_body_battery()
        check("B4 a write that reports success but leaves the day empty is an error, not an 'ok' (no silent failure)",
              _r["ok"] == 0 and _r["failed"] == 3 and all("still holds no value" in i["reason"] for i in _r["items"] if i["status"] == "error")
              and rb._holds_none(_stored("2025-07-01")))

with _isolated_log_env("rb_logfail") as _b:
    with _cfg_values(MIGRATION_BACKUP_DIR=_snap_dir(_b)):
        _scenario(_b)
        with patch.object(quality, "_save_quality_log", return_value=False):
            _r = rb.repair_body_battery()
        check("B4 a quality log that cannot be saved is counted once as a failure and named, and no day is written without its mark",
              _r["ok"] == 0 and _r["failed"] == 1 and _r["reason"] == "the quality log could not be saved"
              and all(rb._holds_none(_stored(d)) for d in ("2025-07-01", "2025-07-04", "2025-07-11")))

with _isolated_log_env("rb_stop") as _b:
    with _cfg_values(MIGRATION_BACKUP_DIR=_snap_dir(_b)):
        _scenario(_b)
        _sum0 = _bytes(cfg.SUMMARY_DIR, "*.json")
        _r = rb.repair_body_battery(should_stop=lambda: True)
        check("B4 a stop before the write: nothing is written and no safety copy is made",
              _r["stopped"] is True and _r["ok"] == 0 and _bytes(cfg.SUMMARY_DIR, "*.json") == _sum0 and _zips(_b) == [])
        _written, _real = [], writer.write_summary_only

        def _ws(s, d):
            _written.append(d)
            return _real(s, d)

        with patch.object(writer, "write_summary_only", side_effect=_ws):
            _r = rb.repair_body_battery(should_stop=lambda: len(_written) >= 1)
        check("B4 a stop in the loop ends it after the current day: one day repaired, the rest left, stopped is True",
              _r["stopped"] is True and _r["ok"] == 1 and _written == ["2025-07-01"]
              and rb._holds_none(_stored("2025-07-04")) and rb._holds_none(_stored("2025-07-11")))
        check("B4 the day that was written is marked in the quality log although the loop stopped",
              {e["date"]: e for e in quality._load_quality_log()["days"]}["2025-07-01"]["last_checked"] != OLD)

with _isolated_log_env("rb_qd") as _b:
    with _cfg_values(MIGRATION_BACKUP_DIR=_snap_dir(_b)):
        _scenario(_b)
        _qd = _log(*[f"2025-07-{n:02d}" for n in range(1, 12)])
        with patch.object(quality, "_load_quality_log", side_effect=AssertionError("must not be loaded")), \
                patch.object(quality, "_save_quality_log", wraps=quality._save_quality_log) as _sv:
            _r = rb.repair_body_battery(quality_data=_qd)
        check("B4 a quality log handed in is the one that is marked and saved (not a copy loaded here, which the caller's next save "
              "would overwrite)",
              _r["ok"] == 3 and _sv.call_count == 4 and all(c.args[0] is _qd for c in _sv.call_args_list)
              and all(e["last_checked"] != OLD for e in _qd["days"] if e["date"] in ("2025-07-01", "2025-07-04", "2025-07-11"))
              and all(e["last_checked"] == OLD for e in _qd["days"] if e["date"] in ("2025-07-02", "2025-07-10")))

with _isolated_log_env("rb_none") as _b:
    with _cfg_values(MIGRATION_BACKUP_DIR=_snap_dir(_b)):
        cfg.SUMMARY_DIR = _b / "summary"
        _put("2025-09-01", stored="full")
        _put_log(_log("2025-09-01"))
        _rec = _Rec()
        with patch.object(snap, "create_snapshot", side_effect=AssertionError("no copy for nothing")), patch.object(rb, "log", _rec):
            _r = rb.repair_body_battery()
        check("B4 an archive with nothing to repair: ok 0, failed 0, no safety copy, a log line says so",
              (_r["ok"], _r["failed"], _r["differs"]) == (0, 0, []) and any("no day needs correction" in m for m in _rec.m["info"]))

# ═════════════════════════════════════════════════════════════
#  5. a day that is resolved with an export
# ═════════════════════════════════════════════════════════════
section("B5. a day with an export (aggregates file)")
with _isolated_log_env("rb_exp") as _b:
    with _cfg_values(MIGRATION_BACKUP_DIR=_snap_dir(_b)):
        cfg.SUMMARY_DIR = _b / "summary"
        _d = "2025-10-01"
        _raw5 = _raw(_d)
        _w(_raw_path(_d), _raw5)
        _AGGS = {"heart_rates": {"restingHeartRate": 52, "minHeartRate": 41}}
        _w(cfg.BULK_AGG_DIR / f"garmin_bulk_agg_{_d}.json",
           {"date": _d, "schema_version": 1, "source_files": ["x.json"], "aggregates": _AGGS})
        _w(_sum_path(_d), writer._summarize_day(_without_bb(_raw5), _AGGS, None))   # as written before the fallback: resolved
        _put_log(_log(_d))
        check("B5 premise: the stored summary is the resolved one and differs from the raw day alone in another field "
              "(the export fills the lowest heart rate), so only the resolved summary can be compared",
              _rest(_stored(_d)) != _rest(normalizer.summarize(_raw5)) and rb._holds_none(_stored(_d)))
        _r = rb.repair_body_battery()
        check("B5 the day is repaired: the three fields arrive, everything the export contributed stays (resolved, not API alone)",
              (_r["ok"], _r["failed"], _r["differs"]) == (1, 0, []) and _bb(_stored(_d)) == (88, 23, 61)
              and _stored(_d)["heartrate"] == writer._summarize_day(_raw5, _AGGS, None)["heartrate"]
              and _stored(_d)["heartrate"].get("min_bpm") == 41)
        check("B5 and the raw day is untouched",
              json.loads(_raw_path(_d).read_text(encoding="utf-8")) == _raw5)

# ═════════════════════════════════════════════════════════════
#  6. days the scan listed that need nothing, and days that cannot be resolved
# ═════════════════════════════════════════════════════════════
section("B6. days that need nothing, unreadable sources")
with _isolated_log_env("rb_second") as _b:
    with _cfg_values(MIGRATION_BACKUP_DIR=_snap_dir(_b)):
        _scenario(_b)
        _sum0 = _bytes(cfg.SUMMARY_DIR, "*.json")
        _stale = {"repairable": ["2025-07-02", "2025-07-03", "2025-07-09"], "unusable": []}
        with patch.object(rb, "find_candidates", return_value=_stale), \
                patch.object(writer, "write_summary_only", side_effect=AssertionError("must not write")) as _ws:
            _r = rb.repair_body_battery()
        check("B6 days the scan listed but that need nothing when looked at are skipped, not written and not failed: one that "
              "holds the values by now (02), two whose data hold no number (03, 09)",
              (_r["ok"], _r["failed"], _r["skipped"]) == (0, 0, 3) and [i["status"] for i in _r["items"]] == ["skipped"] * 3
              and _ws.call_count == 0 and _bytes(cfg.SUMMARY_DIR, "*.json") == _sum0)

with _isolated_log_env("rb_unread") as _b:
    with _cfg_values(MIGRATION_BACKUP_DIR=_snap_dir(_b)):
        _scenario(_b)
        _sum0 = _bytes(cfg.SUMMARY_DIR, "*.json")
        _good = normalizer.summarize(_raw("2025-07-01"))
        _real_rp = writer.resolve_preview
        for _what, _ans in (("state unreadable with a summary (the state alone must stop the day)",
                             {"state": "unreadable", "export": None, "summary": _good}),
                            ("state unreadable, no summary (as resolve_preview answers)",
                             {"state": "unreadable", "export": None, "summary": None}),
                            ("state ok but no summary",
                             {"state": "ok", "export": {}, "summary": None})):
            with patch.object(writer, "resolve_preview", return_value=_ans), \
                    patch.object(writer, "write_summary_only", side_effect=AssertionError("must not write")) as _ws:
                _r = rb.repair_body_battery()
            check(f"B6 a day whose sources cannot be read is an error and is never written ({_what})",
                  _r["ok"] == 0 and _r["failed"] == 4 and _ws.call_count == 0
                  and all(i["status"] == "error" and "cannot be read" in i["reason"] for i in _r["items"])
                  and _bytes(cfg.SUMMARY_DIR, "*.json") == _sum0)
        check("B6 and the quality log marks none of them",
              all(e["last_checked"] == OLD for e in quality._load_quality_log()["days"]))

# ═════════════════════════════════════════════════════════════
#  7. the first look: a safety copy only when a day will be written (P6.10n)
# ═════════════════════════════════════════════════════════════
section("B7. a safety copy only when a day will be written")
with _isolated_log_env("rb_differs_only") as _b:
    with _cfg_values(MIGRATION_BACKUP_DIR=_snap_dir(_b)):
        cfg.SUMMARY_DIR = _b / "summary"
        _put("2025-07-10", _raw("2025-07-10", steps=5000), stored=normalizer.summarize(_without_bb(_raw("2025-07-10", steps=1))))
        _put_log(_log("2025-07-10"))
        _sum0, _log0 = _bytes(cfg.SUMMARY_DIR, "*.json"), cfg.QUALITY_LOG_FILE.read_bytes()
        _runs = []
        with patch.object(snap, "create_snapshot", wraps=snap.create_snapshot) as _cs, \
                patch.object(writer, "write_summary_only", side_effect=AssertionError("must not write")) as _ws:
            for _n in range(3):
                _runs.append(rb.repair_body_battery())
        check("B7 an archive where only a 'differs' day is left: three runs make no safety copy at all and write nothing",
              _cs.call_count == 0 and _ws.call_count == 0 and _zips(_b) == []
              and _bytes(cfg.SUMMARY_DIR, "*.json") == _sum0 and cfg.QUALITY_LOG_FILE.read_bytes() == _log0)
        check("B7 every run still reports the day: differs, failed 0, no safety_copy, no reason, items say 'differs'",
              all((r["ok"], r["failed"], r["differs"], r["safety_copy"], r["stopped"]) == (0, 0, ["2025-07-10"], None, False)
                  and "reason" not in r and [i["status"] for i in r["items"]] == ["differs"] for r in _runs))

with _isolated_log_env("rb_first_stop") as _b:
    with _cfg_values(MIGRATION_BACKUP_DIR=_snap_dir(_b)):
        _scenario(_b)
        _sum0 = _bytes(cfg.SUMMARY_DIR, "*.json")
        _calls = []

        def _stop_in_first_look():
            _calls.append(1)
            return len(_calls) >= 3          # one call per candidate: the third candidate is not looked at any more

        with patch.object(writer, "write_summary_only", side_effect=AssertionError("must not write")) as _ws:
            _r = rb.repair_body_battery(should_stop=_stop_in_first_look)
        check("B7 a stop during the first look: nothing written, no safety copy, stopped True, ok 0",
              (_r["stopped"], _r["ok"], _r["failed"], _r["safety_copy"]) == (True, 0, 0, None) and _ws.call_count == 0
              and _zips(_b) == [] and _bytes(cfg.SUMMARY_DIR, "*.json") == _sum0)

with _isolated_log_env("rb_first_error") as _b:
    with _cfg_values(MIGRATION_BACKUP_DIR=_snap_dir(_b)):
        _scenario(_b)
        _real_rp = writer.resolve_preview

        def _rp_fail(raw, day):
            if day == "2025-07-04":
                raise OSError("locked")
            return _real_rp(raw, day)

        _written, _real = [], writer.write_summary_only

        def _ws(s, d):
            _written.append(d)
            return _real(s, d)

        with patch.object(writer, "resolve_preview", side_effect=_rp_fail), \
                patch.object(writer, "write_summary_only", side_effect=_ws):
            _r = rb.repair_body_battery()
        check("B7 a day that fails in the first look is reported once, counted once and never written; the others are repaired",
              (_r["ok"], _r["failed"]) == (2, 1) and _written == ["2025-07-01", "2025-07-11"]
              and [(i["date"], i["status"]) for i in _r["items"]] == [("2025-07-01", "repaired"), ("2025-07-04", "error"),
                                                                    ("2025-07-10", "differs"), ("2025-07-11", "repaired")])

with _isolated_log_env("rb_error_nocopy") as _b:
    with _cfg_values(MIGRATION_BACKUP_DIR=_snap_dir(_b)):
        _scenario(_b)
        _sum0 = _bytes(cfg.SUMMARY_DIR, "*.json")
        with patch.object(writer, "resolve_preview", side_effect=_rp_fail), \
                patch.object(snap, "create_snapshot", return_value={"ok": False, "path": None, "reason": "disk full"}):
            _r = rb.repair_body_battery()
        check("B7 no safety copy after a failed first-look day: both count (failed 2), nothing is written",
              (_r["ok"], _r["failed"], _r["reason"]) == (0, 2, "disk full") and _bytes(cfg.SUMMARY_DIR, "*.json") == _sum0)

# ═════════════════════════════════════════════════════════════
#  8. between the first look and the writing
# ═════════════════════════════════════════════════════════════
section("B8. between the first look and the writing")
with _isolated_log_env("rb_between") as _b:
    with _cfg_values(MIGRATION_BACKUP_DIR=_snap_dir(_b)):
        _scenario(_b)
        _real_cs = snap.create_snapshot
        _changed = {}

        def _cs_then_change(*a, **k):
            out = _real_cs(*a, **k)
            _other = _stored("2025-07-04")                      # another field differs now
            _other["heartrate"]["resting_bpm"] = 99
            _w(_sum_path("2025-07-04"), _other)
            _w(_sum_path("2025-07-11"), normalizer.summarize(_raw("2025-07-11")))       # holds the values by now
            for _d in ("2025-07-04", "2025-07-11"):
                _changed[_d] = _sum_path(_d).read_bytes()
            return out

        _written, _real_ws = [], writer.write_summary_only

        def _ws_rec(s, d):
            _written.append(d)
            return _real_ws(s, d)

        with patch.object(snap, "create_snapshot", side_effect=_cs_then_change), \
                patch.object(writer, "write_summary_only", side_effect=_ws_rec):
            _r = rb.repair_body_battery()
        check("B8 every planned day is looked at again before it is written: a day that changed meanwhile (04: another field "
              "differs now, 11: holds the values now) is not written and stays byte-identical",
              _written == ["2025-07-01"] and (_r["ok"], _r["failed"], _r["skipped"]) == (1, 0, 1)
              and all(_sum_path(d).read_bytes() == v for d, v in _changed.items()) and len(_changed) == 2)
        check("B8 the result says so: 'differs' sorted by date, each candidate once, in date order",
              _r["differs"] == ["2025-07-04", "2025-07-10"]
              and [(i["date"], i["status"]) for i in _r["items"]] == [("2025-07-01", "repaired"), ("2025-07-04", "differs"),
                                                                    ("2025-07-10", "differs"), ("2025-07-11", "skipped")])

with _isolated_log_env("rb_stop_copy") as _b:
    with _cfg_values(MIGRATION_BACKUP_DIR=_snap_dir(_b)):
        _scenario(_b)
        _sum0 = _bytes(cfg.SUMMARY_DIR, "*.json")
        _calls = []

        def _stop_after_look():
            _calls.append(1)
            return len(_calls) >= 5          # four candidates are looked at, the fifth call comes before the copy

        with patch.object(snap, "create_snapshot", side_effect=AssertionError("no copy after a stop")) as _cs:
            _r = rb.repair_body_battery(should_stop=_stop_after_look)
        check("B8 a stop right after the first look: no safety copy, nothing written, stopped, no failure",
              (_r["stopped"], _r["ok"], _r["failed"]) == (True, 0, 0) and _cs.call_count == 0
              and _bytes(cfg.SUMMARY_DIR, "*.json") == _sum0)

        _flag = []

        def _cs_cancelled(*a, **k):
            _flag.append(1)
            return {"ok": False, "path": None, "reason": "stopped"}

        with patch.object(snap, "create_snapshot", side_effect=_cs_cancelled):
            _r = rb.repair_body_battery(should_stop=lambda: bool(_flag))
        check("B8 a copy the user cancels is a stop, not a failure: stopped True, failed 0, no reason, nothing written",
              (_r["stopped"], _r["ok"], _r["failed"]) == (True, 0, 0) and "reason" not in _r
              and _bytes(cfg.SUMMARY_DIR, "*.json") == _sum0)

        _once = []

        def _stop_once():
            _once.append(1)
            return len(_once) == 3           # answers True once, while the first look is running

        with patch.object(snap, "create_snapshot", side_effect=AssertionError("no copy after a stop")), \
                patch.object(writer, "write_summary_only", side_effect=AssertionError("must not write")) as _ws:
            _r = rb.repair_body_battery(should_stop=_stop_once)
        check("B8 a stop answered only once, during the first look, is not forgotten: nothing written, no copy",
              (_r["stopped"], _r["ok"], _r["failed"]) == (True, 0, 0) and _ws.call_count == 0
              and _bytes(cfg.SUMMARY_DIR, "*.json") == _sum0)

        _r = rb.repair_body_battery(dry_run=True, should_stop=lambda: True)
        check("B8 a dry run does not ask should_stop", (_r["ok"], _r["stopped"]) == (3, False))

# ═════════════════════════════════════════════════════════════
#  9. Scheduler hint — scheduler/daily_update.py::_check_body_battery_repair
# ═════════════════════════════════════════════════════════════
section("B9. Scheduler hint")
_du_spec = importlib.util.spec_from_file_location(
    "daily_update_bb", Path(__file__).resolve().parent.parent / "scheduler" / "daily_update.py")
_du = importlib.util.module_from_spec(_du_spec)
_du_spec.loader.exec_module(_du)

with _isolated_log_env("rb_sched") as _b:
    _arch = _b / "archive"
    cfg.RAW_DIR, cfg.SUMMARY_DIR = _arch / "garmin_data" / "raw", _arch / "garmin_data" / "summary"
    _put("2025-07-01")
    _put("2025-07-02")
    _put("2025-07-03", stored="full")
    _before = {p.relative_to(_arch): p.read_bytes() for p in _arch.rglob("*") if p.is_file()}
    cfg.RAW_DIR, cfg.SUMMARY_DIR = _b / "elsewhere_raw", _b / "elsewhere_summary"   # the hint uses the folder it is given
    _rec = _Rec()
    with patch.object(_du, "log", _rec):
        _n = _du._check_body_battery_repair(_arch)
    check("B9 counts the days whose summary lacks the values and warns with the number, nothing else",
          _n == 2 and _rec.m["warning"] == [
              "  2 day(s) lack the Body Battery day values although the raw data hold them.",
              "  Open the app and run Sync Garmin once to fill them (a safety copy is made first)."]
          and not _rec.m["error"])
    check("B9 it only looks: no file of the archive changes, none is added",
          {p.relative_to(_arch): p.read_bytes() for p in _arch.rglob("*") if p.is_file()} == _before)
    _rec = _Rec()
    with patch.object(_du, "log", _rec):
        _n_none = _du._check_body_battery_repair(_b / "no_archive_here")
    check("B9 no archive folder -> 0 and no warning", _n_none == 0 and not _rec.m["warning"])
    _rec = _Rec()
    with patch.object(_du, "log", _rec), patch.object(rb, "find_candidates", side_effect=RuntimeError("boom")):
        _n_err = _du._check_body_battery_repair(_arch)
    check("B9 an error in the scan never stops the run: 0, no warning, no error",
          _n_err == 0 and not _rec.m["warning"] and not _rec.m["error"])

# ═════════════════════════════════════════════════════════════
#  10. every written day is marked at once (a killed process leaves no written day behind)
# ═════════════════════════════════════════════════════════════
section("B10. every written day is marked at once")


def _marked_on_disk():
    return [e["date"] for e in json.loads(cfg.QUALITY_LOG_FILE.read_text(encoding="utf-8"))["days"] if e["last_checked"] != OLD]


with _isolated_log_env("rb_mark") as _b:
    with _cfg_values(MIGRATION_BACKUP_DIR=_snap_dir(_b)):
        _scenario(_b)
        _seen, _real = [], writer.write_summary_only

        def _ws_mark(s, d):
            _seen.append((d, _marked_on_disk()))
            return _real(s, d)

        with patch.object(writer, "write_summary_only", side_effect=_ws_mark), \
                patch.object(quality, "_save_quality_log", wraps=quality._save_quality_log) as _sv:
            _r = rb.repair_body_battery()
        check("B10 when a day is written, that day and every day before it are already marked in the log on disk",
              _seen == [("2025-07-01", ["2025-07-01"]), ("2025-07-04", ["2025-07-01", "2025-07-04"]),
                        ("2025-07-11", ["2025-07-01", "2025-07-04", "2025-07-11"])])
        check("B10 one save per written day without the backup trigger, one normal save at the end",
              [c.kwargs.get("skip_backup", False) for c in _sv.call_args_list] == [True, True, True, False])
        check("B10 the run ends with the three days marked and nothing counted as a failure",
              _r["ok"] == 3 and _r["failed"] == 0 and _marked_on_disk() == ["2025-07-01", "2025-07-04", "2025-07-11"])

for _label, _answers, _want_ok in (("the save before the second day fails, the last one works", [True, False, True], 1),
                                   ("only the last save fails", [True, True, True, False], 3),
                                   ("a save before a day fails and the last one too", [True, False, False], 1)):
    with _isolated_log_env("rb_mark_fail") as _b:
        with _cfg_values(MIGRATION_BACKUP_DIR=_snap_dir(_b)):
            _scenario(_b)
            with patch.object(quality, "_save_quality_log", side_effect=_answers):
                _r = rb.repair_body_battery()
            check(f"B10 {_label}: one failure, named, {_want_ok} day(s) written",
                  _r["failed"] == 1 and _r["ok"] == _want_ok and _r["reason"] == "the quality log could not be saved"
                  and sum(not rb._holds_none(_stored(d)) for d in ("2025-07-01", "2025-07-04", "2025-07-11")) == _want_ok)

with _isolated_log_env("rb_mark_noread") as _b:
    with _cfg_values(MIGRATION_BACKUP_DIR=_snap_dir(_b)):
        _scenario(_b)
        with patch.object(writer, "write_summary_only", return_value=True):
            _r = rb.repair_body_battery()
        check("B10 a day that was written but does not read back as filled is counted as an error and still marked",
              _r["failed"] == 3 and _r["ok"] == 0 and _marked_on_disk() == ["2025-07-01", "2025-07-04", "2025-07-11"])

summary()
