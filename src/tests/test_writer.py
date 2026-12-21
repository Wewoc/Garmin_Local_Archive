#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_writer.py — garmin_writer

Run from the project folder:
    python tests/test_writer.py

Part of the per-module split of the former test_local.py (v1.7.4.0.2);
shared setup and helpers live in gla_testenv.py.
"""

import json
import sys
from pathlib import Path
from unittest.mock import patch

from gla_testenv import cfg  # sets up the environment; must precede garmin_* imports
from support import check, section, summary

# ══════════════════════════════════════════════════════════════════════════════
#  5. garmin_writer
# ══════════════════════════════════════════════════════════════════════════════
section("5. garmin_writer")
import garmin_writer as writer
import garmin_normalizer as normalizer

norm_w   = {"date": "2024-04-01", "heart_rates": {"restingHeartRate": 55}}
summary_w = normalizer.summarize(norm_w)

ok = writer.write_day(norm_w, summary_w, "2024-04-01")
raw_p = cfg.RAW_DIR     / "garmin_raw_2024-04-01.json"
sum_p = cfg.SUMMARY_DIR / "garmin_2024-04-01.json"

check("write_day: returns True",           ok == True)
check("write_day: raw file created",       raw_p.exists())
check("write_day: summary file created",   sum_p.exists())
check("write_day: raw date correct",       json.loads(raw_p.read_text())["date"] == "2024-04-01")
check("write_day: generated_by normalizer",
      json.loads(sum_p.read_text()).get("generated_by") == "garmin_normalizer.py")

# read_summary — missing file → {}
check("read_summary: missing file → {}",   writer.read_summary("1900-01-01") == {})

# ══════════════════════════════════════════════════════════════════════════════
#  5b. garmin_writer — failure paths (v1.7.4.0.2)
# ══════════════════════════════════════════════════════════════════════════════
section("5b. garmin_writer — failure paths")


def _tmp_leftovers():
    return (list(cfg.RAW_DIR.glob("*.tmp")) + list(cfg.SUMMARY_DIR.glob("*.tmp")))


# -- failed write must leave the already archived day untouched ----------------
_D5B     = "2024-04-02"
_raw5b   = cfg.RAW_DIR     / f"garmin_raw_{_D5B}.json"
_sum5b   = cfg.SUMMARY_DIR / f"garmin_{_D5B}.json"
_good_raw = {"date": _D5B, "heart_rates": {"restingHeartRate": 50}}
_good_sum = normalizer.summarize(_good_raw)
check("5b setup: initial write_day succeeds",
      writer.write_day(_good_raw, _good_sum, _D5B) == True)
_raw_before = _raw5b.read_bytes()
_sum_before = _sum5b.read_bytes()

# summary that cannot be stored as JSON: the raw temp file already exists when
# the second write fails
_bad_summary = {"date": _D5B, "unserialisable": object()}
_new_raw     = {"date": _D5B, "heart_rates": {"restingHeartRate": 99}}
check("write_day: unserialisable summary -> returns False",
      writer.write_day(_new_raw, _bad_summary, _D5B) == False)
check("write_day: failed write leaves archived raw file byte-identical",
      _raw5b.read_bytes() == _raw_before)
check("write_day: failed write leaves archived summary file byte-identical",
      _sum5b.read_bytes() == _sum_before)
check("write_day: failed write leaves no .tmp file behind",
      _tmp_leftovers() == [])

# -- failed write for a day that was never archived ----------------------------
_D5C = "2024-04-03"
check("write_day: failed write of a new day -> returns False",
      writer.write_day(_new_raw, _bad_summary, _D5C) == False)
check("write_day: failed write of a new day creates neither raw nor summary",
      not (cfg.RAW_DIR / f"garmin_raw_{_D5C}.json").exists()
      and not (cfg.SUMMARY_DIR / f"garmin_{_D5C}.json").exists())
check("write_day: failed write of a new day leaves no .tmp file behind",
      _tmp_leftovers() == [])

# -- cleanup itself failing must not crash -------------------------------------
_D5D = "2024-04-04"
with patch.object(Path, "unlink", side_effect=OSError("cleanup blocked")):
    _ok_cleanup_fail = writer.write_day(_new_raw, _bad_summary, _D5D)
check("write_day: failing cleanup (OSError on unlink) -> no crash, returns False",
      _ok_cleanup_fail == False)
for _left in _tmp_leftovers():      # the blocked cleanup left the raw temp file
    _left.unlink()

# -- backup trigger failures are non-fatal --------------------------------------
import garmin_backup as _gb5b
_D5E = "2024-04-05"
with patch.object(_gb5b, "backup_raw", side_effect=RuntimeError("backup broke")):
    _ok_backup_err = writer.write_day(_good_raw, _good_sum, _D5E)
check("write_day: backup trigger raising -> still returns True",
      _ok_backup_err == True)
check("write_day: backup trigger raising -> raw and summary were written",
      (cfg.RAW_DIR / f"garmin_raw_{_D5E}.json").exists()
      and (cfg.SUMMARY_DIR / f"garmin_{_D5E}.json").exists())

_D5F = "2024-04-06"
with patch.dict(sys.modules, {"garmin_backup": None}):   # import raises ImportError
    _ok_no_backup = writer.write_day(_good_raw, _good_sum, _D5F)
check("write_day: backup module not importable -> still returns True",
      _ok_no_backup == True)
check("write_day: backup module not importable -> files written",
      (cfg.RAW_DIR / f"garmin_raw_{_D5F}.json").exists()
      and (cfg.SUMMARY_DIR / f"garmin_{_D5F}.json").exists())

# -- read_summary --------------------------------------------------------------
check("read_summary: valid file is returned as stored",
      writer.read_summary(_D5B) == json.loads(_sum5b.read_text(encoding="utf-8")))
_D5G = "2024-04-07"
(cfg.SUMMARY_DIR / f"garmin_{_D5G}.json").write_text("{not valid json", encoding="utf-8")
check("read_summary: corrupt file -> {} (no crash)",
      writer.read_summary(_D5G) == {})

# ══════════════════════════════════════════════════════════════════════════════
#  10. garmin_writer — read_raw
# ══════════════════════════════════════════════════════════════════════════════
section("10. garmin_writer — read_raw")

# Happy path — file written by write_day, read back by read_raw
raw_rr = {"date": "2024-05-01", "heart_rates": {"restingHeartRate": 60}}
writer.write_day(raw_rr, normalizer.summarize(raw_rr), "2024-05-01")
result_rr = writer.read_raw("2024-05-01")
check("read_raw: returns dict",           isinstance(result_rr, dict))
check("read_raw: date correct",           result_rr.get("date") == "2024-05-01")
check("read_raw: content preserved",      result_rr.get("heart_rates", {}).get("restingHeartRate") == 60)

# File not found → empty dict
result_missing = writer.read_raw("1900-01-01")
check("read_raw: missing → empty dict",   result_missing == {})

# Corrupt JSON → empty dict
corrupt_path = cfg.RAW_DIR / "garmin_raw_2024-05-02.json"
corrupt_path.write_text("{ not valid json }")
result_corrupt = writer.read_raw("2024-05-02")
check("read_raw: corrupt → empty dict",   result_corrupt == {})

# ══════════════════════════════════════════════════════════════════════════════
#  5c. garmin_writer — exact file contents and a summary folder with missing
#      parents (v1.7.4.0.3). Closes the survivors of the mutation test.
# ══════════════════════════════════════════════════════════════════════════════
section("5c. garmin_writer — exact files, nested folder")
from gla_testenv import _isolated_log_env

_D5C = "2024-04-05"
_NORM5C = {"date": _D5C, "name": "Grüße", "nested": {"a": [1, 2]}}
_SUM5C = {"date": _D5C, "label": "Größe"}
with _isolated_log_env("w5c_fmt") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    check("5c write_day: returns True", writer.write_day(_NORM5C, _SUM5C, _D5C) is True)
    check("5c write_day: raw file is 2-space indented UTF-8 (umlauts not escaped), byte for byte (line ends normalised: write_text uses CRLF on Windows)",
          (cfg.RAW_DIR / f"garmin_raw_{_D5C}.json").read_bytes().replace(b"\r\n", b"\n")
          == ('{\n  "date": "2024-04-05",\n  "name": "Grüße",\n  "nested": {\n    "a": [\n'
              '      1,\n      2\n    ]\n  }\n}').encode("utf-8"))
    check("5c write_day: summary file is 2-space indented UTF-8, byte for byte",
          (cfg.SUMMARY_DIR / f"garmin_{_D5C}.json").read_bytes().replace(b"\r\n", b"\n")
          == '{\n  "date": "2024-04-05",\n  "label": "Größe"\n}'.encode("utf-8"))

with _isolated_log_env("w5c_deep") as _b:
    cfg.SUMMARY_DIR = _b / "a" / "b" / "summary"
    check("5c write_day: a summary folder with several missing parents is created",
          writer.write_day(_NORM5C, _SUM5C, _D5C) is True
          and (cfg.SUMMARY_DIR / f"garmin_{_D5C}.json").is_file())

# ══════════════════════════════════════════════════════════════════════════════
#  5d. garmin_writer — write_summary_only() (v1.7.4.5)
# ══════════════════════════════════════════════════════════════════════════════
section("5d. garmin_writer — write_summary_only()")

import garmin_backup as _gb5d

# -- happy path: only summary/ is written, raw/ and backup are never touched --
with _isolated_log_env("w5d_happy") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _D5H   = "2024-04-08"
    _sum5h = normalizer.summarize({"date": _D5H, "heart_rates": {"restingHeartRate": 58}})
    with patch.object(_gb5d, "backup_raw") as _br5h:
        _ok_5h = writer.write_summary_only(_sum5h, _D5H)
    check("write_summary_only: returns True", _ok_5h == True)
    check("write_summary_only: summary file created",
          (cfg.SUMMARY_DIR / f"garmin_{_D5H}.json").exists())
    check("write_summary_only: no raw file is created",
          not (cfg.RAW_DIR / f"garmin_raw_{_D5H}.json").exists())
    check("write_summary_only: backup_raw() is never called",
          not _br5h.called)

    # -- an already-archived raw file stays byte-identical ------------------------
    _D5I     = "2024-04-09"
    _raw5i   = {"date": _D5I, "heart_rates": {"restingHeartRate": 61}}
    _sum5i_1 = normalizer.summarize(_raw5i)
    check("5i setup: write_day archives raw + summary for comparison",
          writer.write_day(_raw5i, _sum5i_1, _D5I) == True)
    _raw5i_before = (cfg.RAW_DIR / f"garmin_raw_{_D5I}.json").read_bytes()

    _sum5i_2 = {**_sum5i_1, "schema_version": _sum5i_1.get("schema_version", 0) + 1}
    check("write_summary_only: rewriting the summary leaves the archived raw file byte-identical",
          writer.write_summary_only(_sum5i_2, _D5I) == True
          and (cfg.RAW_DIR / f"garmin_raw_{_D5I}.json").read_bytes() == _raw5i_before)
    check("write_summary_only: the summary file itself is updated",
          json.loads((cfg.SUMMARY_DIR / f"garmin_{_D5I}.json").read_text(encoding="utf-8"))["schema_version"]
          == _sum5i_2["schema_version"])

    # -- failure path: unserialisable summary -> False, no .tmp left behind -------
    _D5J        = "2024-04-10"
    _bad_sum_5j = {"date": _D5J, "unserialisable": object()}
    check("write_summary_only: unserialisable summary -> returns False",
          writer.write_summary_only(_bad_sum_5j, _D5J) == False)
    check("write_summary_only: failed write creates no summary file",
          not (cfg.SUMMARY_DIR / f"garmin_{_D5J}.json").exists())
    check("write_summary_only: failed write leaves no .tmp file behind",
          _tmp_leftovers() == [])

# ══════════════════════════════════════════════════════════════════════════════
#  5e. garmin_writer — resolved summary (v1.7.6.1)
# ══════════════════════════════════════════════════════════════════════════════
section("5e. garmin_writer — resolved summary: API data plus the export's values")

import copy as _copy5e
import garmin_bulk_writer as _bw5e
from gla_testenv import _isolated_log_env as _iso5e

_H5E = "ab" * 32
_D = "2024-05-10"
_API = {"date": _D,
        "sleep": {"dailySleepDTO": {"sleepTimeSeconds": 28800, "deepSleepSeconds": 7200}},
        "heart_rates": {"restingHeartRate": 52, "heartRateValues": [[1715300000000, 60], [1715300060000, 70]]},
        "user_summary": {"totalSteps": 1000}}
_AGGS = {"date": _D,
         "user_summary": {"totalSteps": 9000, "restingHeartRate": 55, "totalKilocalories": 2500},
         "stress": {"averageStressLevel": 30, "maxStressLevel": 80},
         "sleep": {"dailySleepDTO": {"sleepTimeSeconds": 20000}},
         "training_readiness": {"level": "HIGH"}}


def _paths(d):
    return cfg.RAW_DIR / f"garmin_raw_{d}.json", cfg.SUMMARY_DIR / f"garmin_{d}.json"


def _agg_put(d, aggs, files=(_H5E,)):
    assert _bw5e.write_aggregates(d, aggs, list(files)) == _bw5e.WRITTEN


def _expected(api, aggs):
    """What the day must come out as, built by hand: the API keys that are not empty stay, the export fills the
    rest; a section both sides hold as a dict is filled field by field (v1.7.6.3), activities as a whole only."""
    bulk = normalizer.normalize(_copy5e.deepcopy(aggs), source="bulk")
    out = dict(api)
    for k, v in bulk.items():
        if k != "activities" and isinstance(out.get(k), dict) and out[k] and isinstance(v, dict):
            out[k] = {**{f: x for f, x in v.items() if f not in out[k] or out[k][f] in (None, "", [], {})}, **{
                f: x for f, x in out[k].items() if x not in (None, "", [], {})}}
        elif not out.get(k):
            out[k] = v
    return normalizer.summarize(out)


with _iso5e("w5e_resolve") as _b:
    cfg.SUMMARY_DIR = _b / "summary"

    # -- without an aggregates file nothing changes ---------------------------------
    _own = {"date": _D, "marker": "the summary that was passed in"}
    with patch.object(_gb5d, "backup_raw") as _br:
        check("5e no aggregates: write_day writes the passed summary and the passed raw, backup is triggered once",
              writer.write_day(_API, _own, _D) is True and _br.call_count == 1 and _br.call_args.args == (_D,))
    _rp, _sp = _paths(_D)
    check("5e no aggregates: summary is exactly the one passed in, raw is exactly the passed dict",
          json.loads(_sp.read_text(encoding="utf-8")) == _own and json.loads(_rp.read_text(encoding="utf-8")) == _API)

    # -- with an aggregates file: the summary is resolved, raw/ stays pure API -----
    _agg_put(_D, _AGGS)
    _api_before, _agg_bytes = _copy5e.deepcopy(_API), (cfg.BULK_AGG_DIR / f"garmin_bulk_agg_{_D}.json").read_bytes()
    with patch.object(_gb5d, "backup_raw") as _br:
        check("5e aggregates: write_day returns True and triggers the backup once",
              writer.write_day(_API, _own, _D) is True and _br.call_count == 1)
    _summary = json.loads(_sp.read_text(encoding="utf-8"))
    check("5e aggregates: the summary is the resolved one, not the one passed in", _summary == _expected(_API, _AGGS) and "marker" not in _summary)
    check("5e aggregates: the API keys that are not empty win (steps 1000, sleep 28800 s, API heart rate series and resting 52)",
          _summary["day"]["steps"] == 1000 and _summary["sleep"]["duration_h"] == 8.0 and _summary["heartrate"]["resting_bpm"] == 52
          and _summary["heartrate"]["avg_bpm"] == 65.0)
    check("5e aggregates: what the API lacks comes from the export (stress average 30 and maximum 80)",
          _summary["stress"]["stress_avg"] == 30 and _summary["stress"]["stress_max"] == 80)
    check("5e aggregates: raw/ keeps only what was passed in, none of the export's keys",
          json.loads(_rp.read_text(encoding="utf-8")) == _API and "stress" not in json.loads(_rp.read_text(encoding="utf-8")))
    check("5e aggregates: neither the passed dict nor the stored aggregates file is changed",
          _API == _api_before and (cfg.BULK_AGG_DIR / f"garmin_bulk_agg_{_D}.json").read_bytes() == _agg_bytes)
    check("5e aggregates: the summary has the current schema version", _summary["schema_version"] == normalizer.CURRENT_SCHEMA_VERSION)
    _first = _sp.read_bytes()
    writer.write_day(_API, _own, _D)
    check("5e aggregates: writing the same day again gives the same bytes (idempotent)", _sp.read_bytes() == _first)

    # -- an empty API key is filled, the heart-rate remap of an import day applies ---
    _D2 = "2024-05-11"
    _api2 = {"date": _D2, "stress": {}, "user_summary": {"totalSteps": 500}}
    _agg_put(_D2, {**_AGGS, "date": _D2})
    writer.write_day(_api2, {"date": _D2}, _D2)
    _s2 = json.loads(_paths(_D2)[1].read_text(encoding="utf-8"))
    check("5e aggregates: an empty API key (stress {}) is filled from the export",
          _s2["stress"]["stress_avg"] == 30 and _s2["day"]["steps"] == 500)
    check("5e aggregates: an API day without heart_rates gets the resting heart rate through the import remap (55)",
          _s2["heartrate"]["resting_bpm"] == 55 and _s2 == _expected(_api2, {**_AGGS, "date": _D2}))

    # -- write_summary_only resolves as well (the API data come from raw/) ----------
    with patch.object(_gb5d, "backup_raw") as _br:
        check("5e write_summary_only: returns True, no backup, the resolved summary replaces the passed one",
              writer.write_summary_only(_own, _D) is True and not _br.called
              and json.loads(_sp.read_text(encoding="utf-8")) == _expected(_API, _AGGS))
    _D3 = "2024-05-12"
    check("5e write_summary_only: a day without aggregates writes exactly the passed summary",
          writer.write_summary_only({"date": _D3, "marker": 1}, _D3) is True
          and json.loads(_paths(_D3)[1].read_text(encoding="utf-8")) == {"date": _D3, "marker": 1})

    # -- _resolve itself: pure, the API wins per field (v1.7.6.3; before: per top-level key), the export fills the rest ---
    _a0, _g0 = _copy5e.deepcopy(_API), _copy5e.deepcopy(_AGGS)
    _res = writer._resolve(_API, _AGGS)
    check("5e _resolve: neither the API dict nor the aggregates dict is changed (the import remap works on a copy)",
          _API == _a0 and _AGGS == _g0 and "heart_rates" not in _AGGS)
    check("5e _resolve: API fields stay as they are (steps 1000), fields the API lacks come from the export (v1.7.6.3), the heart_rates remap does not displace the API series",
          _res["user_summary"] == {"totalSteps": 1000, "restingHeartRate": 55, "totalKilocalories": 2500}
          and _res["heart_rates"] == _API["heart_rates"] and _res["sleep"] == _API["sleep"])
    check("5e _resolve: keys the API does not have come from the export as a whole",
          _res["stress"] == _AGGS["stress"] and _res["training_readiness"] == _AGGS["training_readiness"])
    check("5e _resolve: no API data at all -> the normalised export values (heart_rates remap included)",
          writer._resolve({}, _AGGS)["heart_rates"] == {"restingHeartRate": 55}
          and writer._resolve(None, _AGGS)["user_summary"] == _AGGS["user_summary"])

    # -- rebuild_summary ---------------------------------------------------------------
    _D4 = "2024-05-13"
    _agg_put(_D4, {**_AGGS, "date": _D4})
    with patch.object(_gb5d, "backup_raw") as _br:
        check("5e rebuild_summary: a day without a raw file is derived from the aggregates alone",
              writer.rebuild_summary(_D4) is True and not _br.called and not _paths(_D4)[0].exists()
              and json.loads(_paths(_D4)[1].read_text(encoding="utf-8"))
              == normalizer.summarize(normalizer.normalize(_copy5e.deepcopy({**_AGGS, "date": _D4}), source="bulk")))
    check("5e rebuild_summary: a day with raw and aggregates is derived from both, raw stays byte-identical",
          (lambda before: writer.rebuild_summary(_D) is True and _rp.read_bytes() == before
           and json.loads(_sp.read_text(encoding="utf-8")) == _expected(_API, _AGGS))(_rp.read_bytes()))
    _D5 = "2024-05-14"
    writer.write_day(_API | {"date": _D5}, {"date": _D5}, _D5)
    os_summary = _paths(_D5)[1]
    os_summary.unlink()
    check("5e rebuild_summary: a day with a raw file and no aggregates is derived from raw alone",
          writer.rebuild_summary(_D5) is True and json.loads(os_summary.read_text(encoding="utf-8")) == normalizer.summarize(_API | {"date": _D5}))
    check("5e rebuild_summary: nothing to derive from (no raw, no aggregates) -> False, no file",
          writer.rebuild_summary("2024-05-15") is False and not _paths("2024-05-15")[1].exists())
    # mutation round v1.7.6.12: without aggregates the summary comes from summarize() of the raw alone
    # (a raw without a "date" key gives date None there; going through the export merge would give "unknown")
    _D6 = "2024-05-16"
    _paths(_D6)[0].parent.mkdir(parents=True, exist_ok=True)
    _paths(_D6)[0].write_text(json.dumps({"stats": {"totalSteps": 5}}), encoding="utf-8")
    check("5e rebuild_summary: a raw without aggregates is summarized by summarize() of the raw alone (no export merge)",
          writer.rebuild_summary(_D6) is True
          and json.loads(_paths(_D6)[1].read_text(encoding="utf-8")) == normalizer.summarize({"stats": {"totalSteps": 5}})
          and json.loads(_paths(_D6)[1].read_text(encoding="utf-8"))["date"] is None)
    check("5e rebuild_summary: a date that is no date -> False, nothing created",
          all(writer.rebuild_summary(d) is False for d in ("../../x", "2024-13-40", "", None, "20240515")))

    # -- unreadable aggregates: nothing is written, the stored files stay ------------
    _agg_file = cfg.BULK_AGG_DIR / f"garmin_bulk_agg_{_D}.json"
    _real_rt = Path.read_text

    def _locked(self, *a, **k):
        if self == _agg_file:
            raise PermissionError("locked by another process")
        return _real_rt(self, *a, **k)

    _raw_b, _sum_b = _rp.read_bytes(), _sp.read_bytes()
    with patch.object(Path, "read_text", _locked):
        check("5e unreadable aggregates: write_day writes nothing and returns False",
              writer.write_day({**_API, "sleep": {"dailySleepDTO": {"sleepTimeSeconds": 1}}}, _own, _D) is False
              and _rp.read_bytes() == _raw_b and _sp.read_bytes() == _sum_b and _tmp_leftovers() == [])
        check("5e unreadable aggregates: write_summary_only and rebuild_summary write nothing and return False",
              writer.write_summary_only(_own, _D) is False and writer.rebuild_summary(_D) is False and _sp.read_bytes() == _sum_b)
    check("5e unreadable aggregates: with the lock gone the day is written again", writer.write_day(_API, _own, _D) is True)

    # -- damaged aggregates, a newer schema, unusable content: as if there were none, with a warning
    for _label, _content in (("damaged (not JSON)", "{ not json"),
                             ("a newer schema", json.dumps({"date": _D, "schema_version": _bw5e.AGG_SCHEMA_VERSION + 1, "source_files": [_H5E], "aggregates": _AGGS})),
                             ("an empty aggregates dict", json.dumps({"date": _D, "schema_version": 1, "source_files": [_H5E], "aggregates": {}})),
                             ("aggregates that are no dict", json.dumps({"date": _D, "schema_version": 1, "source_files": [_H5E], "aggregates": [1]})),
                             ("no schema_version", json.dumps({"date": _D, "source_files": [_H5E], "aggregates": _AGGS}))):
        _agg_file.write_text(_content, encoding="utf-8")
        with patch.object(writer.log, "warning") as _w, patch.object(_bw5e.log, "warning") as _wb:
            _ok = writer.write_day(_API, {"date": _D, "marker": "passed"}, _D)
        check(f"5e {_label}: treated as missing, the passed summary is written, a warning is logged (by the writer or the loader)",
              _ok is True and json.loads(_sp.read_text(encoding="utf-8")) == {"date": _D, "marker": "passed"} and (_w.called or _wb.called))
        check(f"5e {_label}: rebuild_summary derives from raw alone",
              writer.rebuild_summary(_D) is True and json.loads(_sp.read_text(encoding="utf-8")) == normalizer.summarize(_API))
    _agg_file.unlink()

    # -- a raw file that exists but cannot be read: no summary is derived -------------
    _agg_put(_D, _AGGS)
    _rp.write_text("{ not json", encoding="utf-8")
    _sum_c = _sp.read_bytes()
    check("5e unreadable raw with aggregates: write_summary_only and rebuild_summary write nothing and return False",
          writer.write_summary_only(_own, _D) is False and writer.rebuild_summary(_D) is False and _sp.read_bytes() == _sum_c)

# ══════════════════════════════════════════════════════════════════════════════
#  5f. support-tools/archive-maintenance/regenerate_summaries.py (v1.7.6.1)
# ══════════════════════════════════════════════════════════════════════════════
section("5f. regenerate_summaries.py — summaries from raw/ and the export data, through the writer")

import importlib.util as _ilu5f
import io as _io5f
from contextlib import redirect_stdout as _redir5f

_rs_path = Path(__file__).parent.parent / "support-tools" / "archive-maintenance" / "regenerate_summaries.py"
_rs_spec = _ilu5f.spec_from_file_location("regenerate_summaries_under_test", _rs_path)
_rs = _ilu5f.module_from_spec(_rs_spec)
_rs_spec.loader.exec_module(_rs)


def _run_rs():
    buf = _io5f.StringIO()
    code = None
    with _redir5f(buf):
        try:
            _rs.main()
        except SystemExit as e:
            code = e.code
    return code, buf.getvalue()


with _iso5e("w5f_regen") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _R1, _R2, _R3, _R4 = "2024-06-01", "2024-06-02", "2024-06-03", "2024-06-04"
    cfg.RAW_DIR.mkdir(parents=True)
    _raw1 = {"date": _R1, "heart_rates": {"restingHeartRate": 50}}
    _raw2 = {"date": _R2, "user_summary": {"totalSteps": 222}}
    for _d, _r in ((_R1, _raw1), (_R2, _raw2)):
        (cfg.RAW_DIR / f"garmin_raw_{_d}.json").write_text(json.dumps(_r), encoding="utf-8")
    (cfg.RAW_DIR / f"garmin_raw_{_R4}.json").write_text("{ not json", encoding="utf-8")           # a broken raw file
    (cfg.RAW_DIR / "garmin_raw_junk.json").write_text("{}", encoding="utf-8")                      # no day
    for _d in (_R2, _R3):
        _agg_put(_d, {**_AGGS, "date": _d})
    _orphan = cfg.SUMMARY_DIR / "garmin_2024-06-30.json"
    cfg.SUMMARY_DIR.mkdir(parents=True)
    _orphan.write_text('{"date": "2024-06-30", "old": true}', encoding="utf-8")
    _raw_bytes = {f.name: f.read_bytes() for f in cfg.RAW_DIR.iterdir()}
    _code, _out = _run_rs()
    _ss = lambda d: json.loads((cfg.SUMMARY_DIR / f"garmin_{d}.json").read_text(encoding="utf-8"))   # noqa: E731
    check("5f regenerate_summaries: a day with a raw file gets summarize(raw)", _ss(_R1) == normalizer.summarize(_raw1))
    check("5f regenerate_summaries: a day with raw and export data gets the resolved summary (API 222 steps win, export stress 30 fills)",
          _ss(_R2) == _expected(_raw2, {**_AGGS, "date": _R2}) and _ss(_R2)["day"]["steps"] == 222 and _ss(_R2)["stress"]["stress_avg"] == 30)
    check("5f regenerate_summaries: a day with export data only gets its summary, no raw file is created",
          _ss(_R3) == normalizer.summarize(normalizer.normalize(_copy5e.deepcopy({**_AGGS, "date": _R3}), source="bulk"))
          and not (cfg.RAW_DIR / f"garmin_raw_{_R3}.json").exists())
    check("5f regenerate_summaries: a broken raw file is one failure, the other days are still done; a name that is no day is ignored",
          not (cfg.SUMMARY_DIR / f"garmin_{_R4}.json").exists() and "Done. 3 regenerated, 1 errors." in _out
          and f"✗ {_R4}" in _out and "junk" not in _out)
    check("5f regenerate_summaries: the run says how many days come from raw files and from export data",
          "Regenerating summaries for 4 days (3 with raw files, 2 with export data)" in _out)
    check("5f regenerate_summaries: raw files are byte-identical, a summary of a day with neither is left alone, exit without error",
          {f.name: f.read_bytes() for f in cfg.RAW_DIR.iterdir()} == _raw_bytes
          and _orphan.read_text(encoding="utf-8") == '{"date": "2024-06-30", "old": true}' and _code is None)

with _iso5e("w5f_none") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _code, _out = _run_rs()
    check("5f regenerate_summaries: neither a raw folder nor export data -> an error message and exit code 1, nothing created",
          _code == 1 and "Raw folder not found" in _out and not cfg.SUMMARY_DIR.exists())

# ══════════════════════════════════════════════════════════════════════════════
#  5g. garmin_writer — resolved summary, empty fields inside an API section (v1.7.6.3)
# ══════════════════════════════════════════════════════════════════════════════
section("5g. garmin_writer — resolved summary: an API section with empty fields (register finding F-11, fixed in v1.7.6.3)")

# For an old day Garmin answers with sections that exist but whose fields are null (heart_rates: min and
# max null; stress: no intraday array; user_summary: some fields null). Until v1.7.6.3 the resolution worked
# per top-level key (garmin_merge.merge_field), so such a section counted as "not empty" and the export's
# values for the same day never reached summary/ (step 0a pinned that as "Ist-Stand F-11"). Since step 0b the
# section is filled field by field, one level deep; the checks marked "F-11" were turned around, the others
# held before and after. The shapes follow a real day of the archive (2018-12-19); the numbers are made up.
_D7 = "2024-07-10"
_API7 = {"date": _D7,
         "heart_rates": {"userProfilePK": 1, "calendarDate": _D7, "maxHeartRate": None, "minHeartRate": None,
                         "restingHeartRate": 64, "heartRateValues": None},
         "stress": {"calendarDate": _D7, "avgStressLevel": 28, "maxStressLevel": 99, "stressValuesArray": None},
         "user_summary": {"totalSteps": 3126, "floorsAscended": 0.69554, "activeKilocalories": None},
         "activities": {"ActivitiesForDay": {"statusCode": 200, "payload": []}}}
_AGGS7 = {"date": _D7,
          "user_summary": {"totalSteps": 3000, "floorsAscended": 1, "activeKilocalories": 223,
                           "restingHeartRate": 60, "minHeartRate": 59, "maxHeartRate": 154},
          "stress": {"averageStressLevel": 27, "maxStressLevel": 90},
          "activities": [{"activityName": "Walk", "duration": 809835.0, "distance": 107463.0}]}

with _iso5e("w5g_fields") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _agg_put(_D7, _AGGS7)
    _api7_before, _aggs7_before = _copy5e.deepcopy(_API7), _copy5e.deepcopy(_AGGS7)
    _agg7_bytes = (cfg.BULK_AGG_DIR / f"garmin_bulk_agg_{_D7}.json").read_bytes()
    with patch.object(_gb5d, "backup_raw"):
        _ok7 = writer.write_day(_API7, {"date": _D7, "marker": "passed"}, _D7)
    _rp7, _sp7 = _paths(_D7)
    _s7 = json.loads(_sp7.read_text(encoding="utf-8"))

    check("5g write_day with an aggregates file: True, the summary is the resolved one", _ok7 is True and "marker" not in _s7)
    # -- F-11: the export's values fill the empty fields of an API section --------------------------------
    check("5g F-11: heart rate min and max come from the export (59 and 154) although the API heart_rates section is not empty; resting stays the API's 64",
          _s7["heartrate"]["min_bpm"] == 59 and _s7["heartrate"]["max_bpm"] == 154 and _s7["heartrate"]["resting_bpm"] == 64)
    check("5g F-11: the stress average comes from the export (27) where the API stress section has no intraday array; the API maximum 99 stays",
          _s7["stress"]["stress_avg"] == 27 and _s7["stress"]["stress_max"] == 99)
    check("5g F-11: active calories come from the export (223) where the user_summary field is null in the API; the API steps stay",
          _s7["day"]["calories_active"] == 223 and _s7["day"]["steps"] == 3126)
    _res7 = writer._resolve(_API7, _AGGS7)
    check("5g F-11: _resolve fills the missing fields inside the API sections and keeps every API value that is there",
          _res7["heart_rates"] == {**_API7["heart_rates"], "minHeartRate": 59, "maxHeartRate": 154}
          and _res7["stress"] == {**_API7["stress"], "averageStressLevel": 27}
          and _res7["user_summary"] == {**_API7["user_summary"], "activeKilocalories": 223, "restingHeartRate": 60,
                                         "minHeartRate": 59, "maxHeartRate": 154})
    # -- holds before and after the fix ----------------------------------------------------------------
    check("5g the API values that are there win: resting 64, steps 3126, floors 0.69554, stress maximum 99",
          _s7["heartrate"]["resting_bpm"] == 64 and _s7["day"]["steps"] == 3126
          and _s7["day"]["floors_climbed"] == 0.69554 and _s7["stress"]["stress_max"] == 99)
    check("5g activities: the API holds an endpoint dict, the summary has no activities; the export's list is not used (left out on purpose)",
          _s7["activities"] == [])
    check("5g raw/ keeps exactly what was passed in, the passed dicts and the stored aggregates file are not changed",
          json.loads(_rp7.read_text(encoding="utf-8")) == _api7_before and _API7 == _api7_before
          and _AGGS7 == _aggs7_before and (cfg.BULK_AGG_DIR / f"garmin_bulk_agg_{_D7}.json").read_bytes() == _agg7_bytes)
    _first7 = _sp7.read_bytes()
    with patch.object(_gb5d, "backup_raw"):
        writer.write_day(_API7, {"date": _D7}, _D7)
    check("5g writing the same day again gives the same bytes (idempotent)", _sp7.read_bytes() == _first7)

    # -- the other write paths resolve the same way ---------------------------------------------------
    with patch.object(_gb5d, "backup_raw") as _br:
        check("5g write_summary_only and rebuild_summary give the same resolved summary as write_day (no backup)",
              writer.write_summary_only({"date": _D7}, _D7) is True and _sp7.read_bytes() == _first7
              and writer.rebuild_summary(_D7) is True and _sp7.read_bytes() == _first7 and not _br.called)

    # -- an API section that is complete: nothing from the export enters it ---------------------------
    _D8 = "2024-07-11"
    _api8 = {"date": _D8,
             "heart_rates": {"maxHeartRate": 130, "minHeartRate": 50, "restingHeartRate": 55},
             "stress": {"avgStressLevel": 30, "maxStressLevel": 80, "stressValuesArray": [[1, 20], [2, 40]]},
             "user_summary": {"totalSteps": 500, "floorsAscended": 2, "activeKilocalories": 100}}
    _agg_put(_D8, {**_AGGS7, "date": _D8})
    with patch.object(_gb5d, "backup_raw"):
        writer.write_day(_api8, {"date": _D8}, _D8)
    _s8 = json.loads(_paths(_D8)[1].read_text(encoding="utf-8"))
    check("5g a complete API day: min 50, max 130, stress average 30 (from the series), calories 100 - the export's 59, 154, 27 and 223 stay out",
          _s8["heartrate"]["min_bpm"] == 50 and _s8["heartrate"]["max_bpm"] == 130
          and _s8["stress"]["stress_avg"] == 30.0 and _s8["day"]["calories_active"] == 100)

    # -- the rule itself, one level deep -----------------------------------------------------------------
    _api9 = {"date": "2024-07-12",
             "user_summary": {"floorsAscended": 0, "flag": False, "items": [], "nested": {}, "keep": {"a": 1}, "gone": ""},
             "heart_rates": {}, "training_readiness": [{"score": 5}], "activities": {"env": None}, "max_metrics": {"v": 1}}
    _agg9 = {"date": "2024-07-12",
             "user_summary": {"floorsAscended": 5, "flag": True, "items": [1], "nested": {"b": 2}, "keep": {"a": 9, "c": 3},
                              "gone": "x", "restingHeartRate": 55},
             "training_readiness": {"level": "HIGH"}, "activities": {"env": 1}, "max_metrics": [{"v": 2}]}
    _api9_before, _agg9_before = _copy5e.deepcopy(_api9), _copy5e.deepcopy(_agg9)
    _res9 = writer._resolve(_api9, _agg9)
    check("5g rule: 0 and False are values and stay; None, empty string, empty list and empty dict are filled from the export",
          _res9["user_summary"]["floorsAscended"] == 0 and _res9["user_summary"]["flag"] is False
          and _res9["user_summary"]["items"] == [1] and _res9["user_summary"]["nested"] == {"b": 2} and _res9["user_summary"]["gone"] == "x")
    check("5g rule: one level deep - a field the API holds as a non-empty dict stays as it is, the export adds nothing inside it",
          _res9["user_summary"]["keep"] == {"a": 1})
    check("5g rule: fields only the export has are added (resting heart rate)", _res9["user_summary"]["restingHeartRate"] == 55)
    check("5g rule: an empty API section is taken from the export as a whole (heart_rates through the import remap)",
          _res9["heart_rates"] == {"restingHeartRate": 55})
    check("5g rule: sections of different types are not mixed - the non-empty API list stays, a non-empty API dict against an export list stays too (no error)",
          _res9["training_readiness"] == [{"score": 5}] and _res9["max_metrics"] == {"v": 1})
    check("5g rule: activities keep the whole-key rule - even two dicts are not filled field by field",
          _res9["activities"] == {"env": None})
    check("5g rule: neither argument is changed", _api9 == _api9_before and _agg9 == _agg9_before)

# ══════════════════════════════════════════════════════════════════════════════
#  5h. garmin_writer — resolve_preview (v1.7.6.3, read-only preview of the resolution)
# ══════════════════════════════════════════════════════════════════════════════
section("5h. garmin_writer — resolve_preview: what the resolution would give, nothing written")

with _iso5e("w5h_preview") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _DP = "2024-08-01"
    _apiP = {**_copy5e.deepcopy(_API7), "date": _DP}
    _aggP = {**_copy5e.deepcopy(_AGGS7), "date": _DP}
    _apiP_before = _copy5e.deepcopy(_apiP)

    _pn = writer.resolve_preview(_apiP, _DP)
    check("5h no aggregates file: state 'none', no export values, the summary is summarize() of the API data alone",
          _pn["state"] == "none" and _pn["export"] is None and _pn["summary"] == normalizer.summarize(_apiP))
    _agg_put(_DP, _aggP)
    _pk = writer.resolve_preview(_apiP, _DP)
    check("5h usable aggregates: state 'ok', export values normalised like an import day, resolved summary (min/max from the export)",
          _pk["state"] == "ok" and _pk["export"] == normalizer.normalize(_copy5e.deepcopy(_aggP), source="bulk")
          and _pk["summary"]["heartrate"]["min_bpm"] == 59 and _pk["summary"]["heartrate"]["max_bpm"] == 154)
    check("5h nothing is written by the preview and the passed dict is not changed",
          not _paths(_DP)[0].exists() and not _paths(_DP)[1].exists() and _apiP == _apiP_before)
    with patch.object(_gb5d, "backup_raw"):
        writer.write_day(_apiP, {"date": _DP}, _DP)
    check("5h the previewed summary is exactly what write_day() writes",
          json.loads(_paths(_DP)[1].read_text(encoding="utf-8")) == _pk["summary"])
    check("5h no API data at all (None or {}): the export alone, no error",
          writer.resolve_preview(None, _DP)["state"] == "ok" and writer.resolve_preview({}, _DP)["summary"] is not None
          and writer.resolve_preview(None, "2024-08-02")["summary"] == normalizer.summarize({}))

    _agg_file_p = cfg.BULK_AGG_DIR / f"garmin_bulk_agg_{_DP}.json"
    _real_rt_p = Path.read_text

    def _locked_p(self, *a, **k):
        if self == _agg_file_p:
            raise PermissionError("locked by another process")
        return _real_rt_p(self, *a, **k)

    with patch.object(Path, "read_text", _locked_p):
        _pu = writer.resolve_preview(_apiP, _DP)
    check("5h unreadable aggregates: state 'unreadable', no export, no summary (write_day() would write nothing)",
          _pu == {"state": "unreadable", "export": None, "summary": None})
    _agg_file_p.write_text("{ not json", encoding="utf-8")
    check("5h damaged aggregates: state 'none' (as write_day() treats them)", writer.resolve_preview(_apiP, _DP)["state"] == "none")

# ══════════════════════════════════════════════════════════════════════════════
#  5y. garmin_writer — the files it writes (Block 8 (a), step 7). This part holds for the module before and after it
#      writes through atomic_io: bytes, tmp names, the order of the swaps, what a failing swap leaves behind.
# ══════════════════════════════════════════════════════════════════════════════
section("5y. garmin_writer — the files it writes")
import os as _os5y

_real_replace5y = _os5y.replace
_D5Y = "2024-07-01"
_NORM5Y = {"date": _D5Y, "name": "Größe µ € 😀", "nested": {"a": [1, 2]}}
_SUM5Y = {"date": _D5Y, "label": "Größe €"}
_NORM5Y2 = {"date": _D5Y, "name": "neu", "nested": {"a": [3]}}
_SUM5Y2 = {"date": _D5Y, "label": "neu Größe € 😀"}


def _ref5y(base, name, obj):
    ref = base / name
    ref.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return ref.read_bytes()


def _spy5y(names):
    def spy(src, dst):
        names.append((Path(dst).parent.name, Path(src).name, Path(dst).name))
        return _real_replace5y(src, dst)
    return spy


def _fail_swap5y(parents):
    def fail(src, dst):
        if Path(dst).parent.name in parents:
            raise OSError("locked")
        return _real_replace5y(src, dst)
    return fail


with _isolated_log_env("w5y") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _rn5y, _sn5y = cfg.RAW_DIR.name, cfg.SUMMARY_DIR.name
    _raw_p5y = cfg.RAW_DIR / f"garmin_raw_{_D5Y}.json"
    _sum_p5y = cfg.SUMMARY_DIR / f"garmin_{_D5Y}.json"

    def _tmps5y():
        return sorted(p.name for p in _b.rglob("*.tmp"))

    _names = []
    with patch.object(_gb5d, "backup_raw") as _br5y, patch("os.replace", _spy5y(_names)):
        _ok5y = writer.write_day(_NORM5Y, _SUM5Y, _D5Y)
    check("5y write_day: True, the raw backup is triggered once", _ok5y is True and _br5y.call_count == 1)
    check("5y write_day: both files have the bytes of the former write_text (umlauts, euro sign, emoji, the line ends of the system)",
          _raw_p5y.read_bytes() == _ref5y(_b, "ref_raw.json", _NORM5Y) and _sum_p5y.read_bytes() == _ref5y(_b, "ref_sum.json", _SUM5Y))
    check("5y write_day: raw goes through garmin_raw_<d>.tmp and is swapped first, then summary through garmin_<d>.tmp",
          _names == [(_rn5y, f"garmin_raw_{_D5Y}.tmp", f"garmin_raw_{_D5Y}.json"), (_sn5y, f"garmin_{_D5Y}.tmp", f"garmin_{_D5Y}.json")])
    check("5y write_day: no .tmp is left behind after a success", _tmps5y() == [])

    # the day is stored: a failing raw swap leaves both files as they were
    _old5y = (_raw_p5y.read_bytes(), _sum_p5y.read_bytes())
    with patch.object(_gb5d, "backup_raw") as _br5y, patch("os.replace", _fail_swap5y({_rn5y})):
        _ok5y = writer.write_day(_NORM5Y2, _SUM5Y2, _D5Y)
    check("5y write_day: a failing raw swap is False, both stored files stay byte for byte the same, no .tmp, no backup trigger",
          _ok5y is False and (_raw_p5y.read_bytes(), _sum_p5y.read_bytes()) == _old5y and _tmps5y() == [] and not _br5y.called)

    # a failing summary swap: raw was swapped before it and stays swapped (documented), the summary stays old
    with patch.object(_gb5d, "backup_raw") as _br5y, patch("os.replace", _fail_swap5y({_sn5y})):
        _ok5y = writer.write_day(_NORM5Y2, _SUM5Y2, _D5Y)
    check("5y write_day: a failing summary swap is False, the raw file stays replaced, the summary stays as it was, no .tmp, no backup trigger",
          _ok5y is False and _raw_p5y.read_bytes() == _ref5y(_b, "ref_raw2.json", _NORM5Y2) and _sum_p5y.read_bytes() == _old5y[1]
          and _tmps5y() == [] and not _br5y.called)

    # write_summary_only: only summary/, through garmin_<d>.tmp
    _raw_before5y = _raw_p5y.read_bytes()
    _names = []
    with patch.object(_gb5d, "backup_raw") as _br5y, patch("os.replace", _spy5y(_names)):
        _ok5y = writer.write_summary_only(_SUM5Y2, _D5Y)
    check("5y write_summary_only: True, only the summary is swapped (garmin_<d>.tmp), the raw file is untouched, no backup trigger",
          _ok5y is True and _names == [(_sn5y, f"garmin_{_D5Y}.tmp", f"garmin_{_D5Y}.json")]
          and _raw_p5y.read_bytes() == _raw_before5y and not _br5y.called and _tmps5y() == [])
    check("5y write_summary_only: the summary has the bytes of the former write_text",
          _sum_p5y.read_bytes() == _ref5y(_b, "ref_sum2.json", _SUM5Y2))
    _sum_before5y = _sum_p5y.read_bytes()
    with patch("os.replace", _fail_swap5y({_sn5y})):
        _ok5y = writer.write_summary_only(_SUM5Y, _D5Y)
    check("5y write_summary_only: a failing swap is False, the stored summary and the raw file stay byte for byte the same, no .tmp",
          _ok5y is False and _sum_p5y.read_bytes() == _sum_before5y and _raw_p5y.read_bytes() == _raw_before5y and _tmps5y() == [])

    # restore_day_files: exact bytes, raw first, then summary
    _names = []
    with patch.object(_gb5d, "backup_raw") as _br5y, patch("os.replace", _spy5y(_names)):
        _ok5y = writer.restore_day_files(_D5Y, b"\xff not json \x00", b"{ summary \xe2\x82\xac")
    check("5y restore_day_files: True, the exact bytes of both files, raw swapped first (garmin_raw_<d>.tmp), then summary, the raw backup once",
          _ok5y is True and _raw_p5y.read_bytes() == b"\xff not json \x00" and _sum_p5y.read_bytes() == b"{ summary \xe2\x82\xac"
          and _names == [(_rn5y, f"garmin_raw_{_D5Y}.tmp", f"garmin_raw_{_D5Y}.json"), (_sn5y, f"garmin_{_D5Y}.tmp", f"garmin_{_D5Y}.json")]
          and _br5y.call_count == 1 and _tmps5y() == [])
    _old5y = (_raw_p5y.read_bytes(), _sum_p5y.read_bytes())
    with patch.object(_gb5d, "backup_raw") as _br5y, patch("os.replace", _fail_swap5y({_sn5y})):
        _ok5y = writer.restore_day_files(_D5Y, b"new raw", b"new summary")
    check("5y restore_day_files: a failing summary swap is False, the raw file stays replaced (as documented), the summary as it was, no .tmp, no backup trigger",
          _ok5y is False and _raw_p5y.read_bytes() == b"new raw" and _sum_p5y.read_bytes() == _old5y[1] and _tmps5y() == [] and not _br5y.called)
    with patch.object(_gb5d, "backup_raw") as _br5y, patch("os.replace", _fail_swap5y({_rn5y})):
        _ok5y = writer.restore_day_files(_D5Y, b"newer raw", b"newer summary")
    check("5y restore_day_files: a failing raw swap is False and stops before the summary: both stay as they were, no .tmp",
          _ok5y is False and _raw_p5y.read_bytes() == b"new raw" and _sum_p5y.read_bytes() == _old5y[1] and _tmps5y() == [])

# ══════════════════════════════════════════════════════════════════════════════
#  5y2. garmin_writer writes through atomic_io (Block 8 (a), step 7): fsync and retry are counted, because a forgotten
#       parameter would lose them without any other check noticing
# ══════════════════════════════════════════════════════════════════════════════
section("5y2. garmin_writer through atomic_io")
import ast as _ast5y2
import atomic_io as _aio5y2

_real_fsync5y2 = _os5y.fsync


def _fsync_spy5y2(calls, fail=False):
    def spy(fd):
        calls.append(fd)
        if fail:
            raise OSError("not supported")
        return _real_fsync5y2(fd)
    return spy


def _lock5y2(parents, free_after=None):
    """os.replace that raises PermissionError for a target in one of the folders; free after N locked calls (None: stays locked)."""
    state = {"locked": 0, "calls": 0}

    def replace(src, dst):
        if Path(dst).parent.name in parents:
            state["calls"] += 1
            if free_after is None or state["locked"] < free_after:
                state["locked"] += 1
                raise PermissionError("locked")
        return _real_replace5y(src, dst)
    return replace, state


with _isolated_log_env("w5y2") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _rn, _sn = cfg.RAW_DIR.name, cfg.SUMMARY_DIR.name
    _D = "2024-07-02"
    _raw_p = cfg.RAW_DIR / f"garmin_raw_{_D}.json"
    _sum_p = cfg.SUMMARY_DIR / f"garmin_{_D}.json"

    def _tmps():
        return sorted(p.name for p in _b.rglob("*.tmp"))

    # fsync: counted per file; the order of the steps of write_day: both temp files are written (raw first), then swapped (raw first)
    _fs = []
    _events = []
    _real_write_tmp = _aio5y2.write_tmp

    def _write_tmp_spy(tmp, *a, **k):
        _events.append(("write", Path(tmp).name))
        return _real_write_tmp(tmp, *a, **k)

    with patch.object(_gb5d, "backup_raw"), patch.object(_aio5y2.os, "fsync", _fsync_spy5y2(_fs)), \
            patch.object(_aio5y2, "write_tmp", _write_tmp_spy), patch("os.replace", lambda s, d: (_events.append(("swap", Path(s).name)), _real_replace5y(s, d))[1]):
        _ok = writer.write_day(_NORM5Y, _SUM5Y, _D)
    check("5y2 write_day: both files are fsynced (twice)", _ok is True and len(_fs) == 2)
    check("5y2 write_day: both temp files are written first (raw, then summary), then swapped (raw, then summary)",
          _events == [("write", f"garmin_raw_{_D}.tmp"), ("write", f"garmin_{_D}.tmp"),
                      ("swap", f"garmin_raw_{_D}.tmp"), ("swap", f"garmin_{_D}.tmp")])
    _fs = []
    with patch.object(_aio5y2.os, "fsync", _fsync_spy5y2(_fs)):
        _ok = writer.write_summary_only(_SUM5Y2, _D)
    check("5y2 write_summary_only: the summary is fsynced once", _ok is True and len(_fs) == 1)
    _fs = []
    with patch.object(_gb5d, "backup_raw"), patch.object(_aio5y2.os, "fsync", _fsync_spy5y2(_fs)):
        _ok = writer.restore_day_files(_D, b"raw bytes", b"summary bytes")
    check("5y2 restore_day_files: each file is fsynced (twice for two files)", _ok is True and len(_fs) == 2)
    _fs = []
    with patch.object(_aio5y2.os, "fsync", _fsync_spy5y2(_fs)):
        _ok = writer.restore_day_files(_D, None, b"summary bytes 2")
    check("5y2 restore_day_files: one file is fsynced once", _ok is True and len(_fs) == 1)

    # a file system without fsync still takes everything (soft)
    _fs = []
    with patch.object(_gb5d, "backup_raw"), patch.object(_aio5y2.os, "fsync", _fsync_spy5y2(_fs, fail=True)):
        _ok1 = writer.write_day(_NORM5Y2, _SUM5Y2, _D)
        _ok2 = writer.write_summary_only(_SUM5Y, _D)
        _ok3 = writer.restore_day_files(_D, b"r", b"s")
    check("5y2 a file system without fsync still takes all three ways of writing (soft)",
          _ok1 is True and _ok2 is True and _ok3 is True and len(_fs) == 5 and _tmps() == []
          and _raw_p.read_bytes() == b"r" and _sum_p.read_bytes() == b"s")

    # a file locked for a moment is tried again: two locked, then free
    for _label, _call, _parents in (
            ("write_day (raw swap)", lambda: writer.write_day(_NORM5Y, _SUM5Y, _D), {_rn}),
            ("write_day (summary swap)", lambda: writer.write_day(_NORM5Y2, _SUM5Y2, _D), {_sn}),
            ("write_summary_only", lambda: writer.write_summary_only(_SUM5Y, _D), {_sn}),
            ("restore_day_files (raw swap)", lambda: writer.restore_day_files(_D, b"a", b"b"), {_rn}),
            ("restore_day_files (summary swap)", lambda: writer.restore_day_files(_D, b"c", b"d"), {_sn})):
        _rep, _st = _lock5y2(_parents, free_after=2)
        _sl = []
        with patch.object(_gb5d, "backup_raw"), patch("os.replace", _rep), patch.object(_aio5y2.time, "sleep", _sl.append):
            _ok = _call()
        check(f"5y2 {_label}: a file locked for a moment is tried again and then written (2 locked, 1 free, pauses 0.1 and 0.2)",
              _ok is True and _st["calls"] == 3 and [round(p, 3) for p in _sl] == [0.1, 0.2] and _tmps() == [])

    # a file that stays locked: five tries with four pauses, False, nothing half done, no .tmp
    _write5y2 = {_rn: lambda: writer.write_day(_NORM5Y2, _SUM5Y2, _D),
                 _sn: lambda: writer.write_summary_only(_SUM5Y2, _D)}
    _old = (_raw_p.read_bytes(), _sum_p.read_bytes())
    _rep, _st = _lock5y2({_rn})
    _sl = []
    with patch.object(_gb5d, "backup_raw") as _br, patch("os.replace", _rep), patch.object(_aio5y2.time, "sleep", _sl.append):
        _ok = writer.write_day(_NORM5Y2, _SUM5Y2, _D)
    check("5y2 write_day: a raw file that stays locked: False after five tries (pauses 0.1 .. 0.4), both stored files untouched, no .tmp, no backup trigger",
          _ok is False and _st["calls"] == 5 and [round(p, 3) for p in _sl] == [0.1, 0.2, 0.3, 0.4]
          and (_raw_p.read_bytes(), _sum_p.read_bytes()) == _old and _tmps() == [] and not _br.called)
    _rep, _st = _lock5y2({_sn})
    _sl = []
    with patch.object(_gb5d, "backup_raw") as _br, patch("os.replace", _rep), patch.object(_aio5y2.time, "sleep", _sl.append):
        _ok = writer.write_day(_NORM5Y2, _SUM5Y2, _D)
    check("5y2 write_day: a summary file that stays locked: False after five tries, the raw file stays replaced, the summary as it was, no .tmp",
          _ok is False and _st["calls"] == 5 and len(_sl) == 4 and _raw_p.read_bytes() == _ref5y(_b, "r2.json", _NORM5Y2)
          and _sum_p.read_bytes() == _old[1] and _tmps() == [] and not _br.called)
    _rep, _st = _lock5y2({_sn})
    _sl = []
    with patch("os.replace", _rep), patch.object(_aio5y2.time, "sleep", _sl.append):
        _ok = writer.write_summary_only(_SUM5Y, _D)
    check("5y2 write_summary_only: a summary file that stays locked: False after five tries, the stored file untouched, no .tmp",
          _ok is False and _st["calls"] == 5 and len(_sl) == 4 and _sum_p.read_bytes() == _old[1] and _tmps() == [])
    _rep, _st = _lock5y2({_rn})
    _sl = []
    with patch.object(_gb5d, "backup_raw") as _br, patch("os.replace", _rep), patch.object(_aio5y2.time, "sleep", _sl.append):
        _ok = writer.restore_day_files(_D, b"x raw", b"x summary")
    check("5y2 restore_day_files: a raw file that stays locked: False after five tries, nothing replaced, no .tmp, no backup trigger",
          _ok is False and _st["calls"] == 5 and len(_sl) == 4 and _raw_p.read_bytes() == _ref5y(_b, "r2.json", _NORM5Y2)
          and _sum_p.read_bytes() == _old[1] and _tmps() == [] and not _br.called)

    # writing the temp file itself fails while the raw .tmp is written: the helper removes it, the summary .tmp never exists
    _old = (_raw_p.read_bytes(), _sum_p.read_bytes())
    with patch.object(_gb5d, "backup_raw") as _br, patch.object(_aio5y2, "sync_file", side_effect=OSError("disk full")):
        _ok = writer.write_day(_NORM5Y, _SUM5Y, _D)
    check("5y2 write_day: a temp file that cannot be written: False, both stored files untouched, no .tmp, no backup trigger",
          _ok is False and (_raw_p.read_bytes(), _sum_p.read_bytes()) == _old and _tmps() == [] and not _br.called)

    # a raw folder that is gone right before the raw file is written is not made again by the helper (the module made it earlier)
    _real_dumps5y2 = json.dumps
    _calls_d = {"n": 0}

    def _dumps_removing(*a, **k):
        _calls_d["n"] += 1
        if _calls_d["n"] == 1:
            for p in cfg.RAW_DIR.iterdir():
                p.unlink()
            cfg.RAW_DIR.rmdir()
        return _real_dumps5y2(*a, **k)

    with patch.object(_gb5d, "backup_raw"), patch.object(writer.json, "dumps", _dumps_removing):
        _ok = writer.write_day(_NORM5Y, _SUM5Y, _D)
    check("5y2 write_day: a raw folder that is gone is not made by the file write (False, folder still gone, no .tmp)",
          _ok is False and not cfg.RAW_DIR.exists() and _tmps() == [])

    # the same for the summary folder, which disappears after the raw .tmp was written (the second json.dumps of the day)
    _calls_d["n"] = 0

    def _dumps_removing_summary(*a, **k):
        _calls_d["n"] += 1
        if _calls_d["n"] == 2:
            import shutil as _sh5y2
            _sh5y2.rmtree(cfg.SUMMARY_DIR)
        return _real_dumps5y2(*a, **k)

    with patch.object(_gb5d, "backup_raw"), patch.object(writer.json, "dumps", _dumps_removing_summary):
        _ok = writer.write_day(_NORM5Y, _SUM5Y, _D)
    check("5y2 write_day: a summary folder that is gone is not made by the file write (False, folder still gone, the raw .tmp is removed)",
          _ok is False and not cfg.SUMMARY_DIR.exists() and _tmps() == [])

_src5y2 = _ast5y2.parse(Path(writer.__file__).read_text(encoding="utf-8"))
_own5y2 = [(_n.value.id, _n.attr) for _n in _ast5y2.walk(_src5y2)
           if isinstance(_n, _ast5y2.Attribute) and isinstance(_n.value, _ast5y2.Name) and _n.value.id == "os"
           and _n.attr in ("replace", "fsync", "rename")]
_wt5y2 = [_n.attr for _n in _ast5y2.walk(_src5y2) if isinstance(_n, _ast5y2.Attribute) and _n.attr in ("write_text", "write_bytes")]
_imp5y2 = [a.name for _n in _ast5y2.walk(_src5y2) if isinstance(_n, _ast5y2.Import) for a in _n.names if a.name == "os"]
check("5y2 the module has no os.replace / os.fsync / os.rename / write_text / write_bytes and no import os of its own (the writes go through atomic_io)",
      _own5y2 == [] and _wt5y2 == [] and _imp5y2 == [])

# ══════════════════════════════════════════════════════════════════════════════
#  5z. Mutation round v1.7.6.12 — survivors of the Cosmic Ray run (changed lines of garmin_writer)
# ══════════════════════════════════════════════════════════════════════════════
section("5z. garmin_writer — mutation round v1.7.6.12")
import hashlib as _hl9
import garmin_bulk_writer as _bw9
import atomic_io as _aio5z
from gla_testenv import _isolated_log_env as _iso9, _cfg_values as _cv9

with _iso9("writer_5z") as _b9:
    _D9 = "2024-06-01"
    _H9 = _hl9.sha256(b"x").hexdigest()
    _bw9._agg_path(_D9).parent.mkdir(parents=True, exist_ok=True)
    _bw9._agg_path(_D9).write_text(json.dumps({"date": _D9, "origin": "gdpr_export", "schema_version": 1, "source_files": [_H9],
                                               "aggregates": {"user_summary": {"totalSteps": 5}}}), encoding="utf-8")
    _st9, _ag9 = writer._usable_aggregates(_D9)
    check("5z _usable_aggregates: an aggregates file of an OLDER schema version (1 of 2) is usable",
          _st9 == "ok" and _ag9 == {"user_summary": {"totalSteps": 5}})

    # an error while the summary is derived: False, logged, nothing raised
    with patch.object(writer, "_usable_aggregates", side_effect=RuntimeError("boom")), patch.object(writer, "log") as _lg:
        _r_so = writer.write_summary_only({"date": _D9}, _D9)
        _r_rb = writer.rebuild_summary(_D9)
    check("5z write_summary_only and rebuild_summary: an unexpected error is False and one error line each, not an exception",
          _r_so is False and _r_rb is False and len(_lg.error.call_args_list) == 2)

    # restore_day_files: a folder whose parents do not exist is made
    _deep = _b9 / "no" / "such" / "summary"
    with _cv9(SUMMARY_DIR=_deep):
        _r_deep = writer.restore_day_files(_D9, summary_bytes=b"{}")
    check("5z restore_day_files: a folder with missing parents is made", _r_deep is True and (_deep / f"garmin_{_D9}.json").read_bytes() == b"{}")

    # restore_day_files: a failing swap whose temp file cannot be removed either: False, no exception
    with patch("os.replace", side_effect=OSError("locked")), patch.object(Path, "unlink", side_effect=OSError("cannot delete")), \
            patch.object(writer, "log") as _lg:
        _r_fail = writer.restore_day_files(_D9, summary_bytes=b"{}")
    check("5z restore_day_files: a swap that fails and a temp file that cannot be removed -> False, the failure is logged, the cleanup only at debug",
          _r_fail is False and any("failed to restore" in str(c.args[0]) for c in _lg.error.call_args_list)
          and any("not removed" in str(c.args[0]) for c in _lg.debug.call_args_list))

    # restore_day_files: a write that fails before the temp file exists: the cleanup must not complain about a missing file
    with patch.object(_aio5z, "sync_file", side_effect=OSError("disk full")), patch.object(writer, "log") as _lg:   # the write of the temp file fails
        _r_wf = writer.restore_day_files("2024-06-30", summary_bytes=b"{}")   # a day with no temp file left over from the test above
    check("5z restore_day_files: a failed write leaves no temp file and the cleanup logs nothing (a missing temp file is no error)",
          _r_wf is False and len(_lg.error.call_args_list) == 1 and _lg.debug.call_args_list == [])

    # restore_day_files: a raw backup that fails does not undo the restore
    with patch("garmin_backup.backup_raw", side_effect=RuntimeError("backup down")), patch.object(writer, "log") as _lg:
        _r_bk = writer.restore_day_files(_D9, raw_bytes=b"{}")
    check("5z restore_day_files: a failing raw backup trigger is logged and the restore is still True",
          _r_bk is True and any("raw backup trigger failed" in str(c.args[0]) for c in _lg.error.call_args_list))

# ══════════════════════════════════════════════════════════════════════════════
#  P3b.0 garmin_writer — the state before the Personal source (v1.7.9.4, block P3b). A day WITHOUT a Personal day
#  comes out byte for byte as it did before P3b, on all four ways. The expected values were measured on the module
#  before the change (line endings normalised: atomic_io writes CRLF on Windows and LF elsewhere).
# ══════════════════════════════════════════════════════════════════════════════
section("P3b.0 garmin_writer — a day without a Personal day: the bytes of all four ways are the state before P3b")

import contextlib as _cl3b
import copy as _copy3b
import hashlib as _hl3b
import garmin_backup as _gb3b
import garmin_bulk_writer as _bw3b
from gla_testenv import _isolated_log_env as _iso3b, _cfg_values as _cv3b

_H3B = "ab" * 32
_D3B = "2024-05-10"
_API3B = {"date": _D3B,
          "sleep": {"dailySleepDTO": {"sleepTimeSeconds": 28800, "deepSleepSeconds": 7200}},
          "heart_rates": {"restingHeartRate": 52, "heartRateValues": [[1715300000000, 60], [1715300060000, 70]]},
          "user_summary": {"totalSteps": 1000}}
_AGGS3B = {"date": _D3B,
           "user_summary": {"totalSteps": 9000, "restingHeartRate": 55, "totalKilocalories": 2500},
           "stress": {"averageStressLevel": 30, "maxStressLevel": 80},
           "sleep": {"dailySleepDTO": {"sleepTimeSeconds": 20000}},
           "training_readiness": {"level": "HIGH"}}
_OWN3B = {"date": _D3B, "marker": "the summary that was passed in"}


def _sha3b(path):
    if not Path(path).exists():
        return "absent"
    return _hl3b.sha256(Path(path).read_bytes().replace(bytes([13, 10]), bytes([10]))).hexdigest()


def _shaj3b(obj):
    return _hl3b.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _paths3b(d):
    return cfg.RAW_DIR / f"garmin_raw_{d}.json", cfg.SUMMARY_DIR / f"garmin_{d}.json"


@_cl3b.contextmanager
def _day3b(name, aggregates=False):
    """An isolated archive WITH its own empty Personal folders (the helper does not move them) and, if asked, the aggregates of _D3B."""
    with _iso3b(name) as _b:
        with _cv3b(SUMMARY_DIR=_b / "summary", PERSONAL_RAW_DIR=_b / "personal" / "raw", PERSONAL_SOURCE_DIR=_b / "personal" / "source"):
            if aggregates:
                assert _bw3b.write_aggregates(_D3B, _copy3b.deepcopy(_AGGS3B), [_H3B]) == _bw3b.WRITTEN
            yield _b


def _state3b(result):
    return (result, _sha3b(_paths3b(_D3B)[0]), _sha3b(_paths3b(_D3B)[1]))


def _capture3b():
    out = {}
    with patch.object(_gb3b, "backup_raw"):
        with _day3b("p3b0_g1"):
            out["write_day, no aggregates"] = _state3b(writer.write_day(_copy3b.deepcopy(_API3B), _copy3b.deepcopy(_OWN3B), _D3B))
        with _day3b("p3b0_g2", aggregates=True):
            out["write_day, aggregates"] = _state3b(writer.write_day(_copy3b.deepcopy(_API3B), _copy3b.deepcopy(_OWN3B), _D3B))
        with _day3b("p3b0_g3", aggregates=True):
            writer.write_day(_copy3b.deepcopy(_API3B), _copy3b.deepcopy(_OWN3B), _D3B)
            _paths3b(_D3B)[1].unlink()
            out["write_summary_only, aggregates + raw"] = _state3b(writer.write_summary_only(_copy3b.deepcopy(_OWN3B), _D3B))
        with _day3b("p3b0_g4"):
            out["write_summary_only, no aggregates"] = _state3b(writer.write_summary_only(_copy3b.deepcopy(_OWN3B), _D3B))
        with _day3b("p3b0_g5"):
            writer.write_day(_copy3b.deepcopy(_API3B), _copy3b.deepcopy(_OWN3B), _D3B)
            _paths3b(_D3B)[1].unlink()
            out["rebuild_summary, raw only"] = _state3b(writer.rebuild_summary(_D3B))
        with _day3b("p3b0_g6", aggregates=True):
            writer.write_day(_copy3b.deepcopy(_API3B), _copy3b.deepcopy(_OWN3B), _D3B)
            _paths3b(_D3B)[1].unlink()
            out["rebuild_summary, raw + aggregates"] = _state3b(writer.rebuild_summary(_D3B))
        with _day3b("p3b0_g7", aggregates=True):
            out["rebuild_summary, aggregates only"] = _state3b(writer.rebuild_summary(_D3B))
        with _day3b("p3b0_g8"):
            out["rebuild_summary, nothing"] = _state3b(writer.rebuild_summary(_D3B))
        with _day3b("p3b0_g9"):
            out["resolve_preview, none"] = _shaj3b(writer.resolve_preview(_copy3b.deepcopy(_API3B), _D3B))
        with _day3b("p3b0_g10", aggregates=True):
            out["resolve_preview, ok"] = _shaj3b(writer.resolve_preview(_copy3b.deepcopy(_API3B), _D3B))
            out["resolve_preview, ok, no api"] = _shaj3b(writer.resolve_preview(None, _D3B))
    return out


_GOLD3B = {
    'write_day, no aggregates': (True, '226005ab35b9d72bd21b5fee489cc10b0d89fc3095c6572f0df74f021c3a10ce', 'a6ec8793afb90e32aa93c5ee5b7e08923ad6d6ec1b8c2e8b0087b3bf8415e65c'),
    'write_day, aggregates': (True, '226005ab35b9d72bd21b5fee489cc10b0d89fc3095c6572f0df74f021c3a10ce', '089be0b9331bcf15355dbc7e10a56af4297e295ec5c816be8620e45ed7f22304'),
    'write_summary_only, aggregates + raw': (True, '226005ab35b9d72bd21b5fee489cc10b0d89fc3095c6572f0df74f021c3a10ce', '089be0b9331bcf15355dbc7e10a56af4297e295ec5c816be8620e45ed7f22304'),
    'write_summary_only, no aggregates': (True, 'absent', 'a6ec8793afb90e32aa93c5ee5b7e08923ad6d6ec1b8c2e8b0087b3bf8415e65c'),
    'rebuild_summary, raw only': (True, '226005ab35b9d72bd21b5fee489cc10b0d89fc3095c6572f0df74f021c3a10ce', 'b39d9fee8f704f310f683306e8eaa74705c4cb843c0d517ba8e338d9a096e314'),
    'rebuild_summary, raw + aggregates': (True, '226005ab35b9d72bd21b5fee489cc10b0d89fc3095c6572f0df74f021c3a10ce', '089be0b9331bcf15355dbc7e10a56af4297e295ec5c816be8620e45ed7f22304'),
    'rebuild_summary, aggregates only': (True, 'absent', '5f99979b8c4d47ee74c81b8309da37e3c760ec8eae8cfbaf69fa4678138cef7e'),
    'rebuild_summary, nothing': (False, 'absent', 'absent'),
    'resolve_preview, none': '930663eeec2e39aec48acb41517b92203388eafb1993aaa026500276ec52af55',
    'resolve_preview, ok': '72707121b7c9f5d3bcaabddd71d855fcf9818b8194038565f83eeaf259472fbd',
    'resolve_preview, ok, no api': '1727c3ca64ff46af24aa5b98adf4871c1110a5111b2def66f94f53477246f085',
}

_got3b = _capture3b()
for _name3b, _want3b in _GOLD3B.items():
    check(f"P3b.0 {_name3b}: the bytes are those of the module before P3b", _got3b.get(_name3b) == _want3b)
check("P3b.0 the scenarios are exactly the expected ones (none missing, none extra)", set(_got3b) == set(_GOLD3B))

# ══════════════════════════════════════════════════════════════════════════════
#  P3b.1 garmin_writer — the Personal day joins the API data of raw/ (v1.7.9.4, block P3b). Per top-level key
#  garmin_density.merge_sides decides, raw/ first; then the export fills as before. All fixtures are made through the
#  sole writer garmin_personal_writer (what the reader reads is what the writer writes) in a Personal folder of
#  their own (_isolated_log_env does not move personal/).
# ══════════════════════════════════════════════════════════════════════════════
section("P3b.1 garmin_writer — the Personal day joins the API data: stage, real values, tie, one side only")

import garmin_personal_writer as _pw3b

_HR_ARR3B = [[1715300000000, 60], [1715300060000, 70]]
_API_A = {"date": _D3B,
          "heart_rates": {"restingHeartRate": 52, "heartRateValues": _HR_ARR3B},
          "user_summary": {"totalSteps": 1000, "floorsAscended": 5},
          "sleep": {"dailySleepDTO": {"sleepTimeSeconds": 28800}}}
_PER_A = {"heart_rates": {"restingHeartRate": 50, "maxHeartRate": 150, "minHeartRate": 40, "x1": 1, "x2": 2, "x3": 3},
          "hrv": {"hrvSummary": {"lastNightAvg": 40, "weeklyAvg": 45}},
          "user_summary": {"totalSteps": 9000, "totalKilocalories": 2500, "restingHeartRate": 55, "dailyStepGoal": 8000},
          "sleep": {"dailySleepDTO": {"sleepTimeSeconds": 20000}}}


def _put3b(d, raw):
    """Stores a Personal day through the sole writer."""
    assert _pw3b.write_day(d, {"hrv_day": {"v": 1}}, {"date": d, **raw}) == _pw3b.WRITTEN


def _hand3b(d, **over):
    """A Personal day file by hand (the envelope of the sole writer), for what the sole writer refuses to write."""
    doc = {"date": d, "schema_version": 1, "generated_by": "x", "origin": "personal_api", "fetched_at": "2024-09-02T10:00:00",
           "raw": {"date": d, "hrv": {"hrvSummary": {"lastNightAvg": 40}}}}
    doc.update(over)
    cfg.PERSONAL_RAW_DIR.mkdir(parents=True, exist_ok=True)
    (cfg.PERSONAL_RAW_DIR / f"{cfg.PERSONAL_FILE_PREFIX}{d}.json").write_text(json.dumps(doc), encoding="utf-8")


def _sum3b(api, d=_D3B):
    return writer.resolve_preview(_copy3b.deepcopy(api), d)["summary"]


with _day3b("p3b1_a"):
    _put3b(_D3B, _PER_A)
    _api_before3b = _copy3b.deepcopy(_API_A)
    _pfile3b = cfg.PERSONAL_RAW_DIR / f"{cfg.PERSONAL_FILE_PREFIX}{_D3B}.json"
    _pbytes3b = _pfile3b.read_bytes()
    _sa = writer.resolve_preview(_API_A, _D3B)
    _s = _sa["summary"]
    check("P3b.1 a Personal day alone makes the state 'none' (export and migration do not see it), summary includes it",
          set(_sa) == {"state", "export", "summary"} and _sa["state"] == "none" and _sa["export"] is None and _s["sleep"]["hrv_last_night_ms"] == 40)
    check("P3b.1 higher stage wins: raw/ heart rate with a series (high) beats the Personal one (medium) although that has more real values",
          _s["heartrate"]["resting_bpm"] == 52 and _s["heartrate"]["avg_bpm"] == 65.0)
    check("P3b.1 the winner is filled field by field from the loser (maximum 150 and minimum 40 come from the Personal heart rate)",
          _s["heartrate"]["max_bpm"] == 150 and _s["heartrate"]["min_bpm"] == 40)
    check("P3b.1 a key only the Personal day holds comes from it (HRV 40)", _s["sleep"]["hrv_last_night_ms"] == 40 and _s["sleep"]["hrv_weekly_avg_ms"] == 45)
    check("P3b.1 a key without a stage (user_summary): more real values win (Personal 4 against raw/ 2): steps 9000, calories 2500, goal 8000",
          _s["day"]["steps"] == 9000 and _s["day"]["calories_total"] == 2500 and _s["day"]["steps_goal"] == 8000)
    check("P3b.1 ... and the loser fills what the winner lacks (floors 5 from raw/)", _s["day"]["floors_climbed"] == 5)
    check("P3b.1 a tie (same stage, same number of real values) goes to raw/: sleep 28800 s = 8.0 h, not the Personal 20000 s", _s["sleep"]["duration_h"] == 8.0)
    check("P3b.1 the whole summary is the one of the hand-built day",
          _s == normalizer.summarize({
              "date": _D3B,
              "heart_rates": {**_API_A["heart_rates"], "maxHeartRate": 150, "minHeartRate": 40, "x1": 1, "x2": 2, "x3": 3},
              "user_summary": {**_PER_A["user_summary"], "floorsAscended": 5},
              "sleep": _API_A["sleep"], "hrv": _PER_A["hrv"]}))
    check("P3b.1 neither the passed raw/ day nor the stored Personal day is changed",
          _API_A == _api_before3b and _pfile3b.read_bytes() == _pbytes3b)
    check("P3b.1 the date of the day is raw/'s", _s["date"] == _D3B)

    # -- write_day: raw/ keeps only what was passed in, the passed summary is replaced ----------------------------------
    with patch.object(_gb3b, "backup_raw") as _br3b:
        _okw = writer.write_day(_copy3b.deepcopy(_API_A), {"date": _D3B, "marker": "passed in"}, _D3B)
    _rp3b, _sp3b = _paths3b(_D3B)
    _stored3b = json.loads(_sp3b.read_text(encoding="utf-8"))
    check("P3b.1 write_day: True, the backup is triggered once", _okw is True and _br3b.call_count == 1)
    check("P3b.1 write_day: raw/ holds exactly the passed day, nothing of the Personal day (no hrv)",
          json.loads(_rp3b.read_text(encoding="utf-8")) == _API_A)
    check("P3b.1 write_day: the summary is the resolved one, the passed summary is replaced (no marker)",
          _stored3b == _s and "marker" not in _stored3b)

    # -- write_summary_only: raw/ is read (also without aggregates), nothing else is touched --------------------------------
    _sp3b.unlink()
    _rbytes3b = _rp3b.read_bytes()
    check("P3b.1 write_summary_only (no aggregates, Personal day ok): True, the resolved summary, raw/ byte for byte unchanged",
          writer.write_summary_only({"date": _D3B, "marker": "passed in"}, _D3B) is True
          and json.loads(_sp3b.read_text(encoding="utf-8")) == _s and _rp3b.read_bytes() == _rbytes3b)
    _rp3b.write_text("{ not json", encoding="utf-8")
    _before_sum3b = _sp3b.read_bytes()
    check("P3b.1 write_summary_only: a raw/ file that cannot be read with a Personal day ok: False, summary/ stays as it is",
          writer.write_summary_only({"date": _D3B}, _D3B) is False and _sp3b.read_bytes() == _before_sum3b)
    _rp3b.write_bytes(_rbytes3b)

    # -- rebuild_summary: raw/ plus Personal day ---------------------------------------------------------------------------
    _sp3b.unlink()
    check("P3b.1 rebuild_summary (raw/ and a Personal day, no aggregates): True, the resolved summary",
          writer.rebuild_summary(_D3B) is True and json.loads(_sp3b.read_text(encoding="utf-8")) == _s)

# -- stages: the Personal day wins by stage even with fewer real values; one level deep only ---------------------------
with _day3b("p3b1_stage"):
    _api_s = {"date": _D3B, "sleep": {"dailySleepDTO": {"sleepTimeSeconds": 28800, "deepSleepSeconds": 7200, "remSleepSeconds": 5000}}}
    _put3b(_D3B, {"sleep": {"dailySleepDTO": {"sleepTimeSeconds": 20000}, "sleepLevels": [{"startGMT": "t", "activityLevel": 1}]}})
    _ss = _sum3b(_api_s)
    check("P3b.1 the Personal sleep with a level series (high) beats the raw/ one (medium) with more real values: 20000 s = 5.56 h",
          _ss["sleep"]["duration_h"] == 5.56)
    check("P3b.1 the filling is one level deep: dailySleepDTO of the winner stays whole (deep sleep of raw/ is not carried over)",
          _ss["sleep"]["deep_h"] == 0.0)

# -- the keys that raw/ wins whenever it holds anything: body_battery and activities ------------------------------------
_pb3b = [[1, 40], [2, 41], [3, 42]]
_ab3b = {"bodyBatteryValuesArray": [[1, "x", 50]]}
_pa3b = [{"activityName": "p", "duration": 1, "distance": 2, "calories": 3}]
_aa3b = [{"activityName": "a"}]
_per3b = {"date": _D3B, "body_battery": _pb3b, "activities": _pa3b}
check("P3b.1 body_battery: raw/ holds something, raw/ wins although the Personal pairs have more values",
      writer._merge_personal({"date": _D3B, "body_battery": _ab3b}, _per3b)["body_battery"] == _ab3b)
check("P3b.1 body_battery: raw/ holds nothing (missing, None, [], {}, empty text), the Personal day fills",
      writer._merge_personal({"date": _D3B}, _per3b)["body_battery"] == _pb3b
      and all(writer._merge_personal({"date": _D3B, "body_battery": e}, _per3b)["body_battery"] == _pb3b for e in (None, [], {}, "")))
check("P3b.1 body_battery: 0 is a value (not empty): raw/ keeps it", writer._merge_personal({"date": _D3B, "body_battery": 0}, _per3b)["body_battery"] == 0)
check("P3b.1 activities: raw/ list wins whole; an empty raw/ list or none is filled from the Personal day",
      writer._merge_personal({"date": _D3B, "activities": _aa3b}, _per3b)["activities"] == _aa3b
      and writer._merge_personal({"date": _D3B, "activities": []}, _per3b)["activities"] == _pa3b
      and writer._merge_personal({"date": _D3B}, _per3b)["activities"] == _pa3b)
check("P3b.1 neither side holds the key: the merged day does not get it", "activities" not in writer._merge_personal({"date": _D3B}, {"date": _D3B, "hrv": {"a": 1}}))
check("P3b.1 an empty key of raw/ stays when the Personal day lacks the key too",
      writer._merge_personal({"date": _D3B, "activities": []}, {"date": _D3B, "hrv": {"a": 1}})["activities"] == [])

# -- the filling of the winner (also when the API side lost) and the documented mixed sections ---------------------------
_api_m = {"date": _D3B, "stress": {"stressValuesArray": [[1, 20], [2, 40]], "averageStressLevel": None},
          "spo2": {"averageSpO2": 95, "spO2HourlyAverages": [[1, 94], [2, 96]]}}
_per_m = {"date": _D3B, "stress": {"averageStressLevel": 25, "maxStressLevel": 60},
          "spo2": {"averageSpO2": 96, "lowestSpO2": 90, "x": 1}}
_mm = writer._merge_personal(_api_m, _per_m)
check("P3b.1 stress: raw/ (series, high) wins and takes the Personal average where its own is None; the summary still computes from the series",
      _mm["stress"]["averageStressLevel"] == 25 and _mm["stress"]["maxStressLevel"] == 60 and _mm["stress"]["stressValuesArray"] == [[1, 20], [2, 40]]
      and normalizer.summarize(_mm)["stress"]["stress_avg"] == 30.0)
check("P3b.1 spo2 with other names: raw/ values stay, the Personal-only names are added next to them (the known compromise)",
      _mm["spo2"] == {"averageSpO2": 95, "spO2HourlyAverages": [[1, 94], [2, 96]], "lowestSpO2": 90, "x": 1})
check("P3b.1 neither input is changed by the merge",
      _api_m["stress"]["averageStressLevel"] is None and "lowestSpO2" not in _api_m["spo2"] and _per_m["spo2"] == {"averageSpO2": 96, "lowestSpO2": 90, "x": 1})
check("P3b.1 raw/ that is no dict (None, text, list) counts as empty: the merged day is the Personal day",
      all(writer._merge_personal(a, _per_m) == _per_m for a in (None, "x", [1], {})))
check("P3b.1 the stages leave out the reserved key _downgrade_reasons and hold text labels only",
      (lambda st: st and all(isinstance(v, str) for v in st.values()) and "_downgrade_reasons" not in st and "heart_rates" in st)(
          writer._stages({"date": _D3B, "heart_rates": {"heartRateValues": ["bad"]}})))

# -- the export fills after the Personal day; the Personal day before the export; a day only the Personal store holds ---
with _day3b("p3b1_bulk", aggregates=True):
    _put3b(_D3B, {"user_summary": {"totalSteps": 7777}, "hrv": {"hrvSummary": {"lastNightAvg": 41}}})
    _ok_rb = writer.rebuild_summary(_D3B)
    _sb = json.loads(_paths3b(_D3B)[1].read_text(encoding="utf-8"))
    check("P3b.1 a day only the Personal store and the export hold (no raw/): rebuild_summary True, no raw/ file is made",
          _ok_rb is True and not _paths3b(_D3B)[0].exists())
    check("P3b.1 the Personal day stands before the export: steps 7777 (not the export's 9000); the export fills the rest (calories 2500, stress 30)",
          _sb["day"]["steps"] == 7777 and _sb["day"]["calories_total"] == 2500 and _sb["stress"]["stress_avg"] == 30 and _sb["sleep"]["hrv_last_night_ms"] == 41)
    _sbp = writer.resolve_preview(_copy3b.deepcopy(_API3B), _D3B)
    check("P3b.1 resolve_preview with export and Personal day: state 'ok', export is the normalised export, summary has both (steps 1000: a tie in real values goes to raw/)",
          _sbp["state"] == "ok" and _sbp["export"] == normalizer.normalize(_copy3b.deepcopy(_AGGS3B), source="bulk")
          and _sbp["summary"]["sleep"]["hrv_last_night_ms"] == 41 and _sbp["summary"]["day"]["steps"] == 1000)

with _day3b("p3b1_pure"):
    _put3b(_D3B, _PER_A)
    check("P3b.1 a pure Personal day (no raw/, no aggregates): rebuild_summary True, summary is summarize() of the Personal day, no raw/ file",
          writer.rebuild_summary(_D3B) is True and not _paths3b(_D3B)[0].exists()
          and json.loads(_paths3b(_D3B)[1].read_text(encoding="utf-8")) == normalizer.summarize({"date": _D3B, **_PER_A}))
    _paths3b(_D3B)[1].unlink()
    check("P3b.1 write_summary_only for it (no raw/ file): True, the same summary",
          writer.write_summary_only({"date": _D3B}, _D3B) is True
          and json.loads(_paths3b(_D3B)[1].read_text(encoding="utf-8")) == normalizer.summarize({"date": _D3B, **_PER_A}))
    check("P3b.1 resolve_preview(None, day) with a Personal day: no error, the Personal summary",
          writer.resolve_preview(None, _D3B)["summary"] == normalizer.summarize({"date": _D3B, **_PER_A}))

# ══════════════════════════════════════════════════════════════════════════════
#  P3b.2 — the states of the Personal day: none, not usable, unreadable, and a missing module
# ══════════════════════════════════════════════════════════════════════════════
section("P3b.2 garmin_writer — the states of the Personal day: none, not usable, unreadable")

with _day3b("p3b2_states"):
    check("P3b.2 no file: ('none', None)", writer._usable_personal(_D3B) == ("none", None))
    cfg.PERSONAL_RAW_DIR.mkdir(parents=True, exist_ok=True)
    (cfg.PERSONAL_RAW_DIR / f"{cfg.PERSONAL_FILE_PREFIX}{_D3B}.json").write_text("{ not json", encoding="utf-8")
    check("P3b.2 a damaged file counts as none", writer._usable_personal(_D3B) == ("none", None))
    _hand3b(_D3B)
    check("P3b.2 a usable file: ('ok', the raw day)", writer._usable_personal(_D3B) == ("ok", {"date": _D3B, "hrv": {"hrvSummary": {"lastNightAvg": 40}}}))
    _bad = {"schema_version 2 (newer)": {"schema_version": 2}, "schema_version 0": {"schema_version": 0},
            "schema_version True": {"schema_version": True}, "schema_version text": {"schema_version": "1"},
            "schema_version None": {"schema_version": None},
            "raw is no dict": {"raw": "x"}, "raw of another day": {"raw": {"date": "2024-05-11", "hrv": {"a": 1}}},
            "raw without a date": {"raw": {"hrv": {"a": 1}}},
            "raw holds nothing besides its date": {"raw": {"date": _D3B}},
            "raw holds only empty values": {"raw": {"date": _D3B, "hrv": {}, "sleep": None, "x": ""}}}
    for _label, _over in _bad.items():
        _hand3b(_D3B, **_over)
        with patch.object(writer, "log") as _lg:
            _res = writer._usable_personal(_D3B)
        check(f"P3b.2 not usable ({_label}): ('none', None) with a warning that names no value",
              _res == ("none", None) and len(_lg.warning.call_args_list) == 1 and "not used" in str(_lg.warning.call_args_list[0].args[0]))
    _hand3b(_D3B, raw={"date": _D3B, "x": 0})
    check("P3b.2 0 is a value: a day with only a 0 besides its date is usable", writer._usable_personal(_D3B)[0] == "ok")

# -- unreadable: nothing is written on any of the four ways ---------------------------------------------------------------
with _day3b("p3b2_unreadable"):
    _put3b(_D3B, _PER_A)
    with patch.object(_gb3b, "backup_raw"):
        writer.write_day(_copy3b.deepcopy(_API_A), {"date": _D3B}, _D3B)
    _rp, _sp = _paths3b(_D3B)
    _b_raw, _b_sum = _rp.read_bytes(), _sp.read_bytes()
    _pf = cfg.PERSONAL_RAW_DIR / f"{cfg.PERSONAL_FILE_PREFIX}{_D3B}.json"
    _real_rt3b = Path.read_text

    def _locked3b(self, *a, **k):
        if self == _pf:
            raise PermissionError("locked by another process")
        return _real_rt3b(self, *a, **k)

    with patch.object(Path, "read_text", _locked3b):
        _u_state = writer._usable_personal(_D3B)
        with patch.object(_gb3b, "backup_raw") as _br3b:
            _u_wd = writer.write_day(_copy3b.deepcopy(_API_A), {"date": _D3B, "marker": "new"}, _D3B)
        _u_ws = writer.write_summary_only({"date": _D3B, "marker": "new"}, _D3B)
        _u_rb = writer.rebuild_summary(_D3B)
        _u_pv = writer.resolve_preview(_copy3b.deepcopy(_API_A), _D3B)
    check("P3b.2 unreadable Personal day: _usable_personal says 'unreadable'", _u_state == ("unreadable", None))
    check("P3b.2 unreadable: write_day, write_summary_only and rebuild_summary give False, the backup is not triggered",
          _u_wd is False and _u_ws is False and _u_rb is False and _br3b.call_count == 0)
    check("P3b.2 unreadable: raw/ and summary/ stay byte for byte as they were, no .tmp is left", _rp.read_bytes() == _b_raw and _sp.read_bytes() == _b_sum
          and not list(cfg.RAW_DIR.glob("*.tmp")) and not list(cfg.SUMMARY_DIR.glob("*.tmp")))
    check("P3b.2 unreadable: resolve_preview is exactly the unreadable answer", _u_pv == {"state": "unreadable", "export": None, "summary": None})

# -- the two unreadable together with a usable other source ------------------------------------------------------------------
with _day3b("p3b2_both", aggregates=True):
    _put3b(_D3B, _PER_A)
    _agg_file3b = cfg.BULK_AGG_DIR / f"garmin_bulk_agg_{_D3B}.json"
    _real_rt2 = Path.read_text

    def _locked_agg3b(self, *a, **k):
        if self == _agg_file3b:
            raise PermissionError("locked by another process")
        return _real_rt2(self, *a, **k)

    with patch.object(Path, "read_text", _locked_agg3b), patch.object(_gb3b, "backup_raw"):
        check("P3b.2 aggregates unreadable and a Personal day ok: False on all ways, nothing written",
              writer.write_day(_copy3b.deepcopy(_API_A), {"date": _D3B}, _D3B) is False and writer.rebuild_summary(_D3B) is False
              and writer.write_summary_only({"date": _D3B}, _D3B) is False
              and not _paths3b(_D3B)[0].exists() and not _paths3b(_D3B)[1].exists()
              and writer.resolve_preview(_copy3b.deepcopy(_API_A), _D3B)["state"] == "unreadable")

# -- a missing module is loud, a day without a Personal day never imports quality or the stages ------------------------------
with _day3b("p3b2_import"):
    with patch.dict(sys.modules, {"garmin_personal_writer": None}):
        _raised = False
        try:
            writer._usable_personal(_D3B)
        except ImportError:
            _raised = True
        with patch.object(_gb3b, "backup_raw"):
            _wd_imp = writer.write_day(_copy3b.deepcopy(_API3B), {"date": _D3B}, _D3B)
    check("P3b.2 a missing garmin_personal_writer is an ImportError (loud), write_day writes nothing and says False",
          _raised and _wd_imp is False and not _paths3b(_D3B)[0].exists() and not _paths3b(_D3B)[1].exists())

with patch.object(writer, "_stages", side_effect=AssertionError("must not run without a Personal day")), \
        patch.object(writer, "_merge_personal", side_effect=AssertionError("must not run without a Personal day")):
    _again3b = _capture3b()
check("P3b.2 without a Personal day neither the stages nor the merge run, and the bytes are still those of P3b.0", _again3b == _GOLD3B)

# ══════════════════════════════════════════════════════════════════════════════
#  P5d — day_winners: which source each key of the resolved day comes from (v1.7.9.6). Read-only.
# ══════════════════════════════════════════════════════════════════════════════
section("P5d garmin_writer — day_winners: which source each key of the resolved day comes from")

_NO5D = {"raw": False, "personal": False, "export": False}
_LABELS5D = {"raw", "personal", "export", "mixed"}
_PERS5D = {"user_summary": {"totalSteps": 7777}, "hrv": {"hrvSummary": {"lastNightAvg": 41}}}


def _put_raw5d(api):
    """A raw day through the sole writer (the backup trigger is switched off)."""
    with patch.object(_gb3b, "backup_raw"):
        assert writer.write_day(_copy3b.deepcopy(api), {"date": _D3B}, _D3B) is True


def _snap5d(base):
    """Every file of the archive (bytes and modification time) and every folder: what a read-only call must leave alone."""
    return ({str(p.relative_to(base)): (p.read_bytes(), p.stat().st_mtime_ns) for p in sorted(base.rglob("*")) if p.is_file()},
            {str(p.relative_to(base)) for p in base.rglob("*") if p.is_dir()})


def _wd5d(**kw):
    """day_winners with every writing path armed to fail: the call must not reach one."""
    with patch.object(writer, "log") as _lg, \
            patch.object(writer.aio, "write_tmp", side_effect=AssertionError("write_tmp")), \
            patch.object(writer.aio, "write_atomic", side_effect=AssertionError("write_atomic")), \
            patch.object(writer.aio, "replace_with_retry", side_effect=AssertionError("replace_with_retry")), \
            patch.object(_gb3b, "backup_raw", side_effect=AssertionError("backup_raw")):
        res = writer.day_winners(kw.get("date", _D3B))
    return res, _lg


def _shape5d(res):
    return (set(res) == {"state", "winners", "sources"} and set(res["sources"]) == set(_NO5D)
            and all(isinstance(v, bool) for v in res["sources"].values()) and set(res["winners"].values()) <= _LABELS5D)


# -- raw/ and the Personal day: one winner per key, filled sections are mixed, a tie goes to raw/ -----------------------------
with _day3b("p5d_rp") as _b5d:
    _put_raw5d(_API_A)
    _put3b(_D3B, _PER_A)
    _before5d = _snap5d(_b5d)
    _r5d, _lg5d = _wd5d()
    check("P5d raw/ and Personal day: raw wins by stage but is filled (heart_rates mixed), Personal wins by values but is filled (user_summary mixed), "
          "a tie goes to raw/ (sleep), a key only the Personal day holds is personal (hrv); the date is left out",
          _r5d == {"state": "ok",
                   "winners": {"heart_rates": "mixed", "user_summary": "mixed", "sleep": "raw", "hrv": "personal"},
                   "sources": {"raw": True, "personal": True, "export": False}})
    check("P5d the answer has the three keys, bool sources and known labels only", _shape5d(_r5d))
    check("P5d read-only: no byte, no time stamp, no file and no folder of the archive changed, nothing logged",
          _snap5d(_b5d) == _before5d and _lg5d.method_calls == [])
    check("P5d the same call twice gives the same answer", writer.day_winners(_D3B) == _r5d)
    _rs5d = writer.resolve_preview(_copy3b.deepcopy(_API_A), _D3B)["summary"]
    check("P5d the labels agree with the summary the resolution gives: sleep is raw/'s 8.0 h, the heart rate maximum comes from the Personal day",
          _rs5d["sleep"]["duration_h"] == 8.0 and _rs5d["heartrate"]["max_bpm"] == 150)
    check("P5d the keys are the keys of the resolved day (date and empty keys left out)",
          set(_r5d["winners"]) == {k for k, v in writer._merge_personal(_API_A, _PER_A).items() if k != "date" and not writer._is_empty(v)})

# -- the Personal day wins a key whole: no field of raw/ is missing in it -----------------------------------------------------
with _day3b("p5d_whole"):
    _put_raw5d({"date": _D3B, "user_summary": {"totalSteps": 1000}})
    _put3b(_D3B, {"user_summary": {"totalSteps": 9000, "totalKilocalories": 2500}})
    check("P5d the Personal day has more real values and nothing is filled from raw/: personal",
          _wd5d()[0]["winners"] == {"user_summary": "personal"})

# -- all three sides ------------------------------------------------------------------------------------------------------------
with _day3b("p5d_all", aggregates=True) as _b5d3:
    _put_raw5d(_API3B)
    _put3b(_D3B, _PERS5D)
    _before5d3 = _snap5d(_b5d3)
    _r5d3, _lg5d3 = _wd5d()
    check("P5d raw/, Personal day and export: raw/ keeps sleep and heart_rates (the export only holds what raw/ already has), user_summary is filled "
          "from the export (mixed), the Personal day holds hrv, the export holds stress and training_readiness",
          _r5d3 == {"state": "ok",
                    "winners": {"sleep": "raw", "heart_rates": "raw", "user_summary": "mixed", "hrv": "personal",
                                "stress": "export", "training_readiness": "export"},
                    "sources": {"raw": True, "personal": True, "export": True}})
    check("P5d all three sides: read-only and silent", _snap5d(_b5d3) == _before5d3 and _lg5d3.method_calls == [] and _shape5d(_r5d3))
    check("P5d all three sides: the keys are the keys of the resolved day",
          set(_r5d3["winners"]) == {k for k, v in writer._resolve(writer._merge_personal(_API3B, _PERS5D), _AGGS3B).items()
                                    if k != "date" and not writer._is_empty(v)})
    _s5d3 = writer.resolve_preview(_copy3b.deepcopy(_API3B), _D3B)["summary"]
    check("P5d all three sides: the summary agrees (stress from the export, hrv from the Personal day, steps 1000 from raw/)",
          _s5d3["stress"]["stress_avg"] == 30 and _s5d3["sleep"]["hrv_last_night_ms"] == 41 and _s5d3["day"]["steps"] == 1000)

# -- one side only --------------------------------------------------------------------------------------------------------------
with _day3b("p5d_raw_only"):
    _put_raw5d(_API_A)
    check("P5d only raw/: every key is raw, only the raw side is a source",
          _wd5d()[0] == {"state": "ok", "winners": {k: "raw" for k in ("heart_rates", "user_summary", "sleep")},
                         "sources": {"raw": True, "personal": False, "export": False}})
with _day3b("p5d_pers_only"):
    _put3b(_D3B, _PER_A)
    check("P5d only the Personal day (no raw/ file): every key is personal",
          _wd5d()[0] == {"state": "ok", "winners": {k: "personal" for k in ("heart_rates", "hrv", "user_summary", "sleep")},
                         "sources": {"raw": False, "personal": True, "export": False}})
with _day3b("p5d_exp_only", aggregates=True):
    check("P5d only the export (no raw/ file, no Personal day): every key is export, the normalised export includes heart_rates",
          _wd5d()[0] == {"state": "ok",
                         "winners": {k: "export" for k in ("user_summary", "stress", "sleep", "training_readiness", "heart_rates")},
                         "sources": {"raw": False, "personal": False, "export": True}})

# -- ties go to the earlier side ------------------------------------------------------------------------------------------------
with _day3b("p5d_tie_rp"):
    _put_raw5d({"date": _D3B, "sleep": {"dailySleepDTO": {"sleepTimeSeconds": 28800}}})
    _put3b(_D3B, {"sleep": {"dailySleepDTO": {"sleepTimeSeconds": 28800}}})
    check("P5d the same value in raw/ and in the Personal day: raw", _wd5d()[0]["winners"] == {"sleep": "raw"})
with _day3b("p5d_tie_pe", aggregates=True):
    _put3b(_D3B, {"stress": {"averageStressLevel": 30, "maxStressLevel": 80}})
    check("P5d the same value in the Personal day and in the export (no raw/): personal, the rest of the export is export",
          _wd5d()[0]["winners"] == {"stress": "personal", "user_summary": "export", "sleep": "export",
                                    "training_readiness": "export", "heart_rates": "export"})

# -- body_battery and activities: raw/ wins whenever it holds anything; 0 is a value; an empty key is left out -----------------
_pb5d = [[1, 40], [2, 41], [3, 42]]
_ab5d = {"bodyBatteryValuesArray": [[1, "x", 50]]}
with _day3b("p5d_bb_raw"):
    _put_raw5d({"date": _D3B, "body_battery": _ab5d, "activities": [{"activityName": "a"}]})
    _put3b(_D3B, {"body_battery": _pb5d, "activities": [{"activityName": "p", "duration": 1, "distance": 2, "calories": 3}]})
    check("P5d body_battery and activities: raw/ holds something, raw wins although the Personal day has more values",
          _wd5d()[0]["winners"] == {"body_battery": "raw", "activities": "raw"})
with _day3b("p5d_bb_empty"):
    _put_raw5d({"date": _D3B, "body_battery": [], "activities": []})
    _put3b(_D3B, {"body_battery": _pb5d})
    check("P5d an empty body_battery of raw/ is filled from the Personal day (personal); an empty activities key nobody holds is left out",
          _wd5d()[0]["winners"] == {"body_battery": "personal"})
with _day3b("p5d_bb_zero"):
    _put_raw5d({"date": _D3B, "body_battery": 0})
    _put3b(_D3B, {"body_battery": _pb5d})
    check("P5d 0 is a value: a body_battery of 0 in raw/ stays raw", _wd5d()[0]["winners"] == {"body_battery": "raw"})

# -- the states -----------------------------------------------------------------------------------------------------------------
with _day3b("p5d_nothing"):
    _rn5d, _lgn5d = _wd5d()
    check("P5d nothing in the archive: state 'nothing', no winners, no source", _rn5d == {"state": "nothing", "winners": {}, "sources": _NO5D})
    check("P5d nothing: no raw file, no folder and no message was made", not list(cfg.RAW_DIR.glob("*")) and _lgn5d.method_calls == [])
    _hand3b(_D3B, schema_version=2)
    check("P5d a Personal day of a newer schema counts as none: state 'nothing'", _wd5d()[0] == {"state": "nothing", "winners": {}, "sources": _NO5D})
    _put_raw5d(_API_A)
    with patch.object(writer, "log") as _lgs5d:
        _rs5d2 = writer.day_winners(_D3B)
    check("P5d a Personal day not usable beside raw/: ignored, raw/ alone (one warning, no value in it)",
          _rs5d2 == {"state": "ok", "winners": {k: "raw" for k in ("heart_rates", "user_summary", "sleep")},
                     "sources": {"raw": True, "personal": False, "export": False}}
          and len(_lgs5d.warning.call_args_list) == 1 and "28800" not in str(_lgs5d.method_calls))

with _day3b("p5d_bad_agg", aggregates=True):
    cfg.BULK_AGG_DIR.mkdir(parents=True, exist_ok=True)
    (cfg.BULK_AGG_DIR / f"garmin_bulk_agg_{_D3B}.json").write_text("{ not json", encoding="utf-8")
    _put_raw5d(_API_A)
    check("P5d damaged aggregates count as none: raw/ alone", _wd5d()[0]["sources"] == {"raw": True, "personal": False, "export": False})

with _day3b("p5d_unreadable", aggregates=True) as _bu5d:
    _put_raw5d(_API_A)
    _put3b(_D3B, _PER_A)
    _bu_before5d = _snap5d(_bu5d)
    _pf5d = cfg.PERSONAL_RAW_DIR / f"{cfg.PERSONAL_FILE_PREFIX}{_D3B}.json"
    _af5d = cfg.BULK_AGG_DIR / f"garmin_bulk_agg_{_D3B}.json"
    _real_rt5d = Path.read_text

    def _lock5d(target):
        def _locked(self, *a, **k):
            if self == target:
                raise PermissionError("locked by another process")
            return _real_rt5d(self, *a, **k)
        return _locked

    _unread5d = {"state": "unreadable", "winners": {}, "sources": _NO5D}
    with patch.object(Path, "read_text", _lock5d(_pf5d)):
        check("P5d the Personal day cannot be read: state 'unreadable', nothing resolved", _wd5d()[0] == _unread5d)
    with patch.object(Path, "read_text", _lock5d(_af5d)):
        check("P5d the aggregates cannot be read: state 'unreadable', nothing resolved", _wd5d()[0] == _unread5d)
    _rawf5d = _paths3b(_D3B)[0]
    _rawf5d.write_text("{ not json", encoding="utf-8")
    _bu_before5d = _snap5d(_bu5d)
    check("P5d raw/ cannot be read (damaged file): state 'unreadable', nothing resolved", _wd5d()[0] == _unread5d)
    check("P5d unreadable: nothing in the archive changed", _snap5d(_bu5d) == _bu_before5d)

# -- a raw file that holds no dict (damaged content that is still valid JSON) is no side -------------------------------------
with _day3b("p5d_raw_list"):
    _put3b(_D3B, _PER_A)
    _paths3b(_D3B)[0].parent.mkdir(parents=True, exist_ok=True)
    _paths3b(_D3B)[0].write_text("[1, 2]", encoding="utf-8")
    check("P5d a raw file holding a list is no raw side: the Personal day alone, sources raw False",
          _wd5d()[0] == {"state": "ok", "winners": {k: "personal" for k in ("heart_rates", "hrv", "user_summary", "sleep")},
                         "sources": {"raw": False, "personal": True, "export": False}})

# -- a date that is no date: nothing is read ------------------------------------------------------------------------------------
with patch.object(writer, "_usable_aggregates", side_effect=AssertionError("read")), \
        patch.object(writer, "_usable_personal", side_effect=AssertionError("read")), \
        patch.object(writer, "_raw_for_resolve", side_effect=AssertionError("read")):
    _bad5d = ["x", "", "2024-13-40", "../x", "2024-05-10/..", None, 20240510, [], b"2024-05-10"]
    check("P5d a date that is no date (text, empty, impossible, path, None, number, list, bytes): state 'bad_date', nothing read",
          all(writer.day_winners(d) == {"state": "bad_date", "winners": {}, "sources": _NO5D} for d in _bad5d))

# -- loud errors ----------------------------------------------------------------------------------------------------------------
with _day3b("p5d_loud", aggregates=True):
    _put_raw5d(_API_A)
    _put3b(_D3B, _PER_A)
    for _mod5d in ("garmin_personal_writer", "garmin_bulk_writer"):
        _raised5d = False
        with patch.dict(sys.modules, {_mod5d: None}):
            try:
                writer.day_winners(_D3B)
            except ImportError:
                _raised5d = True
        check(f"P5d a missing {_mod5d} is an ImportError (loud, not 'nothing')", _raised5d)
    for _fn5d in ("_merge_personal", "_resolve"):
        _raised5d = False
        with patch.object(writer, _fn5d, side_effect=RuntimeError("boom")):
            try:
                writer.day_winners(_D3B)
            except RuntimeError:
                _raised5d = True
        check(f"P5d an unexpected error in {_fn5d} is not caught", _raised5d)

# -- the display of a force refetch: the answer follows a forced new Personal day -------------------------------------------------
with _day3b("p5d_force"):
    _put_raw5d(_API_A)
    _put3b(_D3B, _PER_A)
    _fb5d = writer.day_winners(_D3B)
    check("P5d before the force: the Personal day wins user_summary (filled, mixed) and holds hrv", _fb5d["winners"]["user_summary"] == "mixed" and _fb5d["winners"]["hrv"] == "personal")
    _fw5d = _pw3b.force_write_day(_D3B, {"hrv_day": {"v": 1}}, {"date": _D3B, "hrv": {"hrvSummary": {"lastNightAvg": 40}}})
    _fa5d = writer.day_winners(_D3B)
    check("P5d a forced new Personal day with fewer values is written", _fw5d == _pw3b.WRITTEN)
    check("P5d after the force the answer follows the stored day: user_summary is raw/'s again, hrv stays personal",
          _fa5d["winners"] == {"heart_rates": "raw", "user_summary": "raw", "sleep": "raw", "hrv": "personal"} and _fa5d != _fb5d)


summary()
