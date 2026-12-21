#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_force_refetch.py — Force-Refetch (v1.7.1.7)

Run from the project folder:
    python tests/test_force_refetch.py

Part of the per-module split of the former test_local.py (v1.7.4.0.2);
shared setup and helpers live in gla_testenv.py.
"""

import importlib
import json
import logging
import os
import shutil
import threading
from unittest.mock import MagicMock, patch

from gla_testenv import cfg, mock_client  # sets up the environment; must precede garmin_* imports
from support import check, section, summary

import garmin_api as api
import garmin_collector as collector
import garmin_quality as quality
import garmin_source_quality as _sq
import garmin_source_writer as source_writer

# ══════════════════════════════════════════════════════════════════════════════
#  L. Force-Refetch (v1.7.1.7) — Gruppe A-D
# ══════════════════════════════════════════════════════════════════════════════
section("L. Force-Refetch (v1.7.1.7)")

# ── A. quality/_fieldhash.py — compare_source_fields() ───────────────────────
# compare_source_fields is exposed via the garmin_quality facade — `quality`
# is already imported above (section 4).

_ffh_a = {"heart_rates": {"restingHeartRate": 55}, "sleep": {"dailySleepDTO": {"sleepTimeSeconds": 100}}}
_ffh_b = {"heart_rates": {"restingHeartRate": 55}, "sleep": {"dailySleepDTO": {"sleepTimeSeconds": 100}}}
check("compare_source_fields: identical dicts → []",
      quality.compare_source_fields(_ffh_a, _ffh_b) == [])

_ffh_c = {"heart_rates": {"restingHeartRate": 55}}
_ffh_d = {"heart_rates": {"restingHeartRate": 62}}
check("compare_source_fields: one field differs → only that field",
      quality.compare_source_fields(_ffh_c, _ffh_d) == ["heart_rates"])

_ffh_missing_old = {}
_ffh_missing_new = {"steps": [{"steps": 100}]}
check("compare_source_fields: field absent on one side → counted as difference",
      "steps" in quality.compare_source_fields(_ffh_missing_old, _ffh_missing_new))

_ffh_order_a = {"stats": {"totalSteps": 100, "restingHeartRate": 50}}
_ffh_order_b = {"stats": {"restingHeartRate": 50, "totalSteps": 100}}
check("compare_source_fields: nested key order irrelevant (sort_keys=True)",
      quality.compare_source_fields(_ffh_order_a, _ffh_order_b) == [])

_ffh_unserializable_old = {"hrv": {"lastNight": 42}}
_ffh_unserializable_new = {"hrv": {"lastNight": {1, 2, 3}}}
try:
    _ffh_unserializable_result = quality.compare_source_fields(_ffh_unserializable_old, _ffh_unserializable_new)
    check("compare_source_fields: unserializable value → no crash (repr fallback)",
          "hrv" in _ffh_unserializable_result)
except Exception:
    check("compare_source_fields: unserializable value → no crash (repr fallback)", False)

try:
    _ffh_none_result = quality.compare_source_fields(None, None)
    check("compare_source_fields: None/None → no crash, treated as {}",
          _ffh_none_result == [])
except Exception:
    check("compare_source_fields: None/None → no crash, treated as {}", False)

# ── B. garmin_source_quality.compare_source() — force parameter ─────────────
_ffr_present = {"intraday_present": True}
_ffr_absent  = {"intraday_present": False}

check("compare_source: force=True + existing None → write",
      _sq.compare_source(None, _ffr_present, force=True) == "write")
check("compare_source: force=True + existing present, new absent → write",
      _sq.compare_source(_ffr_present, _ffr_absent, force=True) == "write")
check("compare_source: force=True + existing unreadable → write",
      _sq.compare_source({"unreadable": True}, _ffr_present, force=True) == "write")
check("compare_source: force=True + both absent → write",
      _sq.compare_source(_ffr_absent, _ffr_absent, force=True) == "write")
# Regression — force=False (default) leaves the existing truth table untouched
check("compare_source: force=False (default) unchanged — existing present, new absent → skip_warn",
      _sq.compare_source(_ffr_present, _ffr_absent) == "skip_warn")
check("compare_source: force=False (default) unchanged — existing present, new present → skip",
      _sq.compare_source(_ffr_present, _ffr_present) == "skip")

# ── C. garmin_source_writer.write_source(force=True) ─────────────────────────
_ffw_date = "2024-07-01"
_ffw_file = cfg.SOURCE_DIR / f"garmin_source_{_ffw_date}.json"

_ffw_raw_good = {"heart_rates": {"heartRateValues": [[0, 60]], "restingHeartRate": 58}}
source_writer.write_source(_ffw_raw_good, _ffw_date)
check("force write setup: initial high-res file exists", _ffw_file.exists())

_ffw_raw_degraded = {"heart_rates": {"restingHeartRate": 58}}
_ffw_ok_force = source_writer.write_source(_ffw_raw_degraded, _ffw_date, force=True)
_ffw_content_force = json.loads(_ffw_file.read_text(encoding="utf-8"))
check("write_source: force=True returns True",
      _ffw_ok_force == True)
check("write_source: force=True bypasses freeze-when-present guard",
      _ffw_content_force.get("heart_rates", {}).get("heartRateValues") is None)

# Regression — force=False (default) still respects the guard
source_writer.write_source(_ffw_raw_good, _ffw_date)  # restore high-res
_ffw_ok_noforce = source_writer.write_source(_ffw_raw_degraded, _ffw_date)
_ffw_content_noforce = json.loads(_ffw_file.read_text(encoding="utf-8"))
check("write_source: force=False (default) still guarded — intraday preserved",
      _ffw_content_noforce.get("heart_rates", {}).get("heartRateValues") is not None)

_ffw_file.unlink(missing_ok=True)

# ── D. garmin_force_refetch.py — snapshot_source() / restore_snapshot() ──────
import garmin_force_refetch as force_refetch
importlib.reload(force_refetch)

check("force_refetch: FORCE_REFETCH_BACKUP_DIR derived",
      cfg.FORCE_REFETCH_BACKUP_DIR == cfg.BACKUP_DIR / "force_refetch")

_ffr_snap_date = "2024-07-05"
_ffr_snap_src  = cfg.SOURCE_DIR / f"garmin_source_{_ffr_snap_date}.json"
cfg.SOURCE_DIR.mkdir(parents=True, exist_ok=True)
_ffr_snap_src.write_text(json.dumps({"date": _ffr_snap_date, "marker": "original"}), encoding="utf-8")

_ffr_snap_result = force_refetch.snapshot_source(_ffr_snap_date)
check("snapshot_source: file exists → snapshotted=True",
      _ffr_snap_result.get("snapshotted") == True)
check("snapshot_source: file exists → had_prior_data=True",
      _ffr_snap_result.get("had_prior_data") == True)

_ffr_snap_backup_file = cfg.FORCE_REFETCH_BACKUP_DIR / f"garmin_source_{_ffr_snap_date}.json"
check("snapshot_source: copy exists under FORCE_REFETCH_BACKUP_DIR",
      _ffr_snap_backup_file.exists())
check("snapshot_source: copy content matches original",
      json.loads(_ffr_snap_backup_file.read_text(encoding="utf-8")).get("marker") == "original")

# snapshot_source — no prior file → had_prior_data=False, no crash
_ffr_nofile_date = "2024-07-06"
_ffr_nofile_result = force_refetch.snapshot_source(_ffr_nofile_date)
check("snapshot_source: no prior file → snapshotted=False",
      _ffr_nofile_result.get("snapshotted") == False)
check("snapshot_source: no prior file → had_prior_data=False",
      _ffr_nofile_result.get("had_prior_data") == False)
check("snapshot_source: no prior file → no backup copy created",
      not (cfg.FORCE_REFETCH_BACKUP_DIR / f"garmin_source_{_ffr_nofile_date}.json").exists())

# restore_snapshot — snapshot exists → overwrites source/, returns True
_ffr_snap_src.write_text(json.dumps({"date": _ffr_snap_date, "marker": "overwritten"}), encoding="utf-8")
_ffr_restore_ok = force_refetch.restore_snapshot(_ffr_snap_date)
check("restore_snapshot: snapshot exists → returns True",
      _ffr_restore_ok == True)
check("restore_snapshot: source/ content restored to pre-overwrite state",
      json.loads(_ffr_snap_src.read_text(encoding="utf-8")).get("marker") == "original")

# Documented current behavior (not a fix — see NOTES_v17117.md): restore_snapshot()
# does not delete the snapshot file it restores from. A stale snapshot remains
# available for a repeat restore. This check exists so a future intentional change
# to that behavior is a visible, deliberate diff here — not a silent regression.
check("restore_snapshot: snapshot file itself is NOT deleted after restore (documented, not a bug)",
      _ffr_snap_backup_file.exists())

# restore_snapshot — no snapshot exists → False, no crash
_ffr_norestore_date = "2024-07-07"
_ffr_norestore_ok = force_refetch.restore_snapshot(_ffr_norestore_date)
check("restore_snapshot: no snapshot → returns False",
      _ffr_norestore_ok == False)

# cleanup
_ffr_snap_src.unlink(missing_ok=True)
shutil.rmtree(cfg.FORCE_REFETCH_BACKUP_DIR, ignore_errors=True)

# ── E. garmin_collector.run_force_refetch_preview() ──────────────────────────
_ffp_raw = {
    "date": "2024-08-01",
    "sleep": {"dailySleepDTO": {"sleepTimeSeconds": 28800}},
    "heart_rates": {"restingHeartRate": 52, "heartRateValues": [[0, 52], [60, 55]]},
    "user_summary": {"totalSteps": 8500},
}

# no prior source/ file → had_prior_data=False, quality_before=failed, no field compare attempted
with patch("garmin_collector.api.fetch_raw", return_value=(_ffp_raw, [])):
    _ffp_res_new = collector.run_force_refetch_preview(mock_client, ["2024-08-01"])
check("run_force_refetch_preview: no prior file → had_prior_data=False",
      _ffp_res_new[0]["had_prior_data"] == False)
check("run_force_refetch_preview: no prior file → quality_before=failed",
      _ffp_res_new[0]["quality_before"] == "failed")
check("run_force_refetch_preview: no prior file → fields_changed empty",
      _ffp_res_new[0]["fields_changed"] == [])

# prior source/ file with a real field difference → fields_changed non-empty
_ffp_date2 = "2024-08-02"
(cfg.SOURCE_DIR / f"garmin_source_{_ffp_date2}.json").write_text(
    json.dumps({"date": _ffp_date2, "heart_rates": {"restingHeartRate": 40}}), encoding="utf-8")
with patch("garmin_collector.api.fetch_raw", return_value=(_ffp_raw, [])):
    _ffp_res_diff = collector.run_force_refetch_preview(mock_client, [_ffp_date2])
check("run_force_refetch_preview: prior file → fields_changed non-empty on real diff",
      len(_ffp_res_diff[0]["fields_changed"]) > 0)
check("run_force_refetch_preview: quality_before/after both set",
      _ffp_res_diff[0]["quality_before"] in ("high", "standard", "failed") and
      _ffp_res_diff[0]["quality_after"]  in ("high", "standard", "failed"))

# one day raises during fetch → recorded as error, remaining days still processed
def _ffp_fetch_side_effect(client, date_str, extra_endpoints=None):
    if date_str == "2024-08-10":
        raise RuntimeError("boom")
    return _ffp_raw, []
with patch("garmin_collector.api.fetch_raw", side_effect=_ffp_fetch_side_effect):
    _ffp_res_multi = collector.run_force_refetch_preview(
        mock_client, ["2024-08-09", "2024-08-10", "2024-08-11"])
check("run_force_refetch_preview: per-day exception → error entry recorded",
      _ffp_res_multi[1]["date"] == "2024-08-10" and _ffp_res_multi[1].get("error") is not None)
check("run_force_refetch_preview: per-day exception → other days still processed",
      len(_ffp_res_multi) == 3 and
      _ffp_res_multi[0].get("error") is None and
      _ffp_res_multi[2].get("error") is None)

# stop event set mid-list → abort, fewer results than requested days
_ffp_ev = threading.Event()
def _ffp_fetch_stop(client, date_str, extra_endpoints=None):
    if date_str == "2024-08-20":
        _ffp_ev.set()
    return _ffp_raw, []
collector.set_stop_event(_ffp_ev)
with patch("garmin_collector.api.fetch_raw", side_effect=_ffp_fetch_stop):
    _ffp_res_stop = collector.run_force_refetch_preview(
        mock_client, ["2024-08-20", "2024-08-21", "2024-08-22"])
check("run_force_refetch_preview: stop event → fewer results than requested days",
      len(_ffp_res_stop) < 3)
collector.set_stop_event(None)

# ── F. garmin_collector.commit_force_refetch() ───────────────────────────────

# confirmed date, quality_after="high" → committed, write_day + backups (force=True) called
_fcf_date_a = "2024-08-30"
_qd_fcf_a = {"first_day": None, "devices": [], "days": []}
_preview_fcf_a = [{
    "date": _fcf_date_a, "error": None, "had_prior_data": False,
    "quality_before": "failed", "quality_after": "high", "fields_changed": [],
    "_normalized": {"date": _fcf_date_a}, "_summary": {"date": _fcf_date_a},
    "_fields": {}, "_val_result": {"status": "ok", "issues": []},
}]
with patch("garmin_collector.writer.write_day") as _mock_write_a, \
     patch("garmin_backup.backup_raw") as _mock_bkp_raw_a, \
     patch("garmin_backup_source.backup_source") as _mock_bkp_src_a:
    _commit_a = collector.commit_force_refetch(_preview_fcf_a, {_fcf_date_a}, _qd_fcf_a)
check("commit_force_refetch: confirmed + high → action=committed",
      _commit_a[0]["action"] == "committed")
check("commit_force_refetch: confirmed + high → write_day called",
      _mock_write_a.called)
check("commit_force_refetch: confirmed + high → record_attempt wrote quality_log entry",
      any(e.get("date") == _fcf_date_a for e in _qd_fcf_a["days"]))
check("commit_force_refetch: confirmed + high → backup_raw called with force=True",
      _mock_bkp_raw_a.call_args.kwargs.get("force") == True)
check("commit_force_refetch: confirmed + high → backup_source called with force=True",
      _mock_bkp_src_a.call_args.kwargs.get("force") == True)

# confirmed date, quality_after="failed" → no write, but still recorded (no write guard blocks it)
_fcf_date_b = "2024-08-31"
_qd_fcf_b = {"first_day": None, "devices": [], "days": []}
_preview_fcf_b = [{
    "date": _fcf_date_b, "error": None, "had_prior_data": True,
    "quality_before": "standard", "quality_after": "failed", "fields_changed": [],
    "_normalized": None, "_summary": None,
    "_fields": {}, "_val_result": {"status": "critical", "issues": []},
}]
with patch("garmin_collector.writer.write_day") as _mock_write_b, \
     patch("garmin_backup.backup_raw") as _mock_bkp_raw_b, \
     patch("garmin_backup_source.backup_source"):
    _commit_b = collector.commit_force_refetch(_preview_fcf_b, {_fcf_date_b}, _qd_fcf_b)
check("commit_force_refetch: confirmed + failed → action still committed",
      _commit_b[0]["action"] == "committed")
check("commit_force_refetch: confirmed + failed → write_day NOT called",
      not _mock_write_b.called)
check("commit_force_refetch: confirmed + failed → backup_raw NOT called (nothing written)",
      not _mock_bkp_raw_b.called)
check("commit_force_refetch: confirmed + failed → record_attempt still wrote entry",
      any(e.get("date") == _fcf_date_b for e in _qd_fcf_b["days"]))

# rejected date (not in confirmed_dates), snapshot exists → reverted, source/ restored
_fcf_date_c = "2024-08-05"
_fcf_src_c  = cfg.SOURCE_DIR / f"garmin_source_{_fcf_date_c}.json"
_fcf_src_c.write_text(json.dumps({"date": _fcf_date_c, "marker": "pre-fetch"}), encoding="utf-8")
force_refetch.snapshot_source(_fcf_date_c)  # snapshot the pre-fetch state, as the real preview phase would
_fcf_src_c.write_text(json.dumps({"date": _fcf_date_c, "marker": "post-fetch"}), encoding="utf-8")

_qd_fcf_c = {"first_day": None, "devices": [], "days": []}
_preview_fcf_c = [{
    "date": _fcf_date_c, "error": None, "had_prior_data": True,
    "quality_before": "standard", "quality_after": "high", "fields_changed": ["heart_rates"],
    "_normalized": {}, "_summary": {}, "_fields": {}, "_val_result": {"status": "ok", "issues": []},
}]
_commit_c = collector.commit_force_refetch(_preview_fcf_c, set(), _qd_fcf_c)  # confirmed_dates empty → rejected
check("commit_force_refetch: rejected date → action=reverted",
      _commit_c[0]["action"] == "reverted")
check("commit_force_refetch: rejected date → source/ restored to pre-fetch content",
      json.loads(_fcf_src_c.read_text(encoding="utf-8")).get("marker") == "pre-fetch")
check("commit_force_refetch: rejected date → no quality_log entry written",
      not any(e.get("date") == _fcf_date_c for e in _qd_fcf_c["days"]))
_fcf_src_c.unlink(missing_ok=True)

# rejected date, no snapshot exists → error message set, no crash
_fcf_date_d = "2024-08-06"
_qd_fcf_d = {"first_day": None, "devices": [], "days": []}
_preview_fcf_d = [{
    "date": _fcf_date_d, "error": None, "had_prior_data": False,
    "quality_before": "failed", "quality_after": "high", "fields_changed": [],
    "_normalized": {}, "_summary": {}, "_fields": {}, "_val_result": {"status": "ok", "issues": []},
}]
_commit_d = collector.commit_force_refetch(_preview_fcf_d, set(), _qd_fcf_d)
check("commit_force_refetch: rejected + no snapshot → action still reverted",
      _commit_d[0]["action"] == "reverted")
check("commit_force_refetch: rejected + no snapshot → error='no snapshot to restore'",
      _commit_d[0]["error"] == "no snapshot to restore")

# preview entry already had an error → skipped_error, no crash on missing keys
_qd_fcf_e = {"first_day": None, "devices": [], "days": []}
_preview_fcf_e = [{"date": "2024-08-07", "error": "fetch failed: 429"}]
_commit_e = collector.commit_force_refetch(_preview_fcf_e, {"2024-08-07"}, _qd_fcf_e)
check("commit_force_refetch: preview had error → skipped_error, no crash on missing keys",
      _commit_e[0]["action"] == "skipped_error" and _commit_e[0]["error"] == "fetch failed: 429")

# exception during commit of one day → skipped_error for that day, other days still commit
_fcf_date_f1 = "2024-08-08"
_fcf_date_f2 = "2024-08-09"
_qd_fcf_f = {"first_day": None, "devices": [], "days": []}
_preview_fcf_f = [
    {"date": _fcf_date_f1, "error": None, "had_prior_data": False,
     "quality_before": "failed", "quality_after": "high", "fields_changed": [],
     "_normalized": {"date": _fcf_date_f1}, "_summary": {"date": _fcf_date_f1},
     "_fields": {}, "_val_result": {"status": "ok", "issues": []}},
    {"date": _fcf_date_f2, "error": None, "had_prior_data": False,
     "quality_before": "failed", "quality_after": "high", "fields_changed": [],
     "_normalized": {"date": _fcf_date_f2}, "_summary": {"date": _fcf_date_f2},
     "_fields": {}, "_val_result": {"status": "ok", "issues": []}},
]
def _ffp_write_day_raise_once(normalized, summary_data, date_str):
    if date_str == _fcf_date_f1:
        raise RuntimeError("disk full")
    return True
with patch("garmin_collector.writer.write_day", side_effect=_ffp_write_day_raise_once), \
     patch("garmin_backup.backup_raw"), patch("garmin_backup_source.backup_source"):
    _commit_f = collector.commit_force_refetch(
        _preview_fcf_f, {_fcf_date_f1, _fcf_date_f2}, _qd_fcf_f)
check("commit_force_refetch: exception on one day → skipped_error for that day",
      _commit_f[0]["action"] == "skipped_error")
check("commit_force_refetch: exception on one day → other day still committed",
      _commit_f[1]["action"] == "committed")

# _check_downgrade is never called for confirmed days (deliberate bypass, see NOTES_v17117.md)
with patch("garmin_collector._check_downgrade") as _mock_downgrade, \
     patch("garmin_collector.writer.write_day"), \
     patch("garmin_backup.backup_raw"), patch("garmin_backup_source.backup_source"):
    _qd_fcf_g = {"first_day": None, "devices": [], "days": []}
    _preview_fcf_g = [{
        "date": "2024-08-15", "error": None, "had_prior_data": False,
        "quality_before": "failed", "quality_after": "high", "fields_changed": [],
        "_normalized": {"date": "2024-08-15"}, "_summary": {"date": "2024-08-15"},
        "_fields": {}, "_val_result": {"status": "ok", "issues": []},
    }]
    collector.commit_force_refetch(_preview_fcf_g, {"2024-08-15"}, _qd_fcf_g)
    check("commit_force_refetch: _check_downgrade never called for confirmed days",
          not _mock_downgrade.called)

# cleanup
for _f in cfg.SOURCE_DIR.glob("garmin_source_2024-08-*.json"):
    _f.unlink(missing_ok=True)
shutil.rmtree(cfg.FORCE_REFETCH_BACKUP_DIR, ignore_errors=True)

# ── H. garmin_api.api_call() — label="" fallback (v1.7.1.7 debug log line) ───
_h_mock_client = MagicMock()
_h_mock_client.get_stats = MagicMock(return_value={"ok": True})
with patch("garmin_api.time.sleep"):
    _h_data, _h_ok = api.api_call(_h_mock_client, "get_stats", "2024-01-01", label="")
check("api_call: label='' → no crash, falls back to method name in log",
      _h_ok == True and _h_data == {"ok": True})

_h_mock_client2 = MagicMock()
_h_mock_client2.get_stats = MagicMock(side_effect=RuntimeError("network error"))
with patch("garmin_api.time.sleep"):
    _h_data2, _h_ok2 = api.api_call(_h_mock_client2, "get_stats", "2024-01-01", label="")
check("api_call: label='' + exception → no crash, ok=False",
      _h_ok2 == False and _h_data2 is None)

# ── G. garmin_collector._start_force_refetch_log() / _close_force_refetch_log() ──
# The root logger level is raised to DEBUG by the GUI worker (panel_outputs.py,
# anchor_delivery_17117-25), not by _start_force_refetch_log() itself — the
# file handler's own DEBUG level is a ceiling, not a floor: it still needs the
# root logger's effective level to be DEBUG or the records never reach it.
# Additionally, this test file disables all logging below CRITICAL at the top
# (logging.disable(logging.CRITICAL), line ~30) — that global cutoff overrides
# any per-logger/per-handler level and must be lifted too, or the DEBUG record
# never reaches the handler regardless of level settings. Reproduce both parts
# of that caller contract here, and restore both afterwards.
_ffl_orig_root_level = logging.getLogger().level
logging.disable(logging.NOTSET)
logging.getLogger().setLevel(logging.DEBUG)

_ffl_fh, _ffl_log_path = collector._start_force_refetch_log()
check("_start_force_refetch_log: file created under LOG_FORCE_REFETCH_DIR",
      _ffl_log_path.parent == cfg.LOG_FORCE_REFETCH_DIR and _ffl_log_path.exists())
check("_start_force_refetch_log: handler level is DEBUG",
      _ffl_fh.level == logging.DEBUG)
check("_start_force_refetch_log: handler attached to root logger",
      _ffl_fh in logging.getLogger().handlers)

logging.getLogger("garmin_collector").debug("test debug line for force refetch log")
collector._close_force_refetch_log(_ffl_fh)
check("_close_force_refetch_log: handler removed from root logger",
      _ffl_fh not in logging.getLogger().handlers)
check("_close_force_refetch_log: log file still readable after close",
      _ffl_log_path.exists() and "test debug line" in _ffl_log_path.read_text(encoding="utf-8"))

# Rolling limit — _start_force_refetch_log()'s filename has second-resolution
# (strftime %H%M%S), so calling it in a tight loop collides on the same
# filename within one second. Test the pruning logic in _close_force_refetch_log()
# directly instead: pre-create LOG_FORCE_REFETCH_MAX+3 distinct files with
# distinct mtimes, then trigger one real close to invoke the prune step.
import time as _ffl_time
for _f in cfg.LOG_FORCE_REFETCH_DIR.glob("force_refetch_*.log"):
    _f.unlink()

_ffl_created = []
for _i in range(cfg.LOG_FORCE_REFETCH_MAX + 3):
    _p = cfg.LOG_FORCE_REFETCH_DIR / f"force_refetch_fake_{_i:03d}.log"
    _p.write_text("x", encoding="utf-8")
    os.utime(_p, (_ffl_time.time() + _i, _ffl_time.time() + _i))
    _ffl_created.append(_p)

_ffl_fh_prune, _ = collector._start_force_refetch_log()
collector._close_force_refetch_log(_ffl_fh_prune)

_ffl_remaining = list(cfg.LOG_FORCE_REFETCH_DIR.glob("force_refetch_*.log"))
check("rolling limit: exactly LOG_FORCE_REFETCH_MAX files remain",
      len(_ffl_remaining) == cfg.LOG_FORCE_REFETCH_MAX)
check("rolling limit: oldest file(s) were pruned",
      not _ffl_created[0].exists())
check("rolling limit: newest fake file still present",
      _ffl_created[-1].exists())

# cleanup
logging.disable(logging.CRITICAL)
logging.getLogger().setLevel(_ffl_orig_root_level)
shutil.rmtree(cfg.LOG_FORCE_REFETCH_DIR, ignore_errors=True)

# ══════════════════════════════════════════════════════════════════════════════
#  L2. garmin_force_refetch and quality/_fieldhash — failure paths, folders that
#      do not exist yet, serialization problems (v1.7.4.0.3).
#      Closes the survivors of the mutation test.
# ══════════════════════════════════════════════════════════════════════════════
section("L2. force_refetch and _fieldhash — failure paths, nested folders, unserializable values")
import hashlib
from pathlib import Path

import quality._fieldhash as _fh14
from gla_testenv import _TMPDIR, _cfg_values


class _Rec14:
    """Stands in for a module's `log` and records (level, message)."""
    def __init__(self):
        self.calls = []
        for _lvl in ("debug", "info", "warning", "error"):
            setattr(self, _lvl, (lambda lv: lambda msg, *a, **k: self.calls.append((lv, msg)))(_lvl))

    def msgs(self, level):
        return [m for lv, m in self.calls if lv == level]


_D14 = "2024-08-05"
_D14B = "2024-08-06"
_NAME14 = f"garmin_source_{_D14}.json"
_base14 = _TMPDIR / "ffr14"
shutil.rmtree(_base14, ignore_errors=True)
_src14 = _base14 / "a" / "source"
_bak14 = _base14 / "b" / "c" / "backup" / "force_refetch"

with _cfg_values(SOURCE_DIR=_src14, FORCE_REFETCH_BACKUP_DIR=_bak14):
    _src14.mkdir(parents=True)
    (_src14 / _NAME14).write_text('{"m": 1}', encoding="utf-8")
    _res = force_refetch.snapshot_source(_D14)
    check("L2 snapshot_source: a backup folder with missing parent folders is created and the file is copied",
          _res == {"snapshotted": True, "had_prior_data": True} and (_bak14 / _NAME14).read_text(encoding="utf-8") == '{"m": 1}')

    _rec = _Rec14()
    (_bak14 / _NAME14).unlink()
    with patch.object(Path, "write_bytes", side_effect=OSError("disk full")), patch.object(force_refetch, "log", _rec):
        _res = force_refetch.snapshot_source(_D14)
    check("L2 snapshot_source: a failing copy -> snapshotted False, had_prior_data still True, the error is logged with date and reason",
          _res == {"snapshotted": False, "had_prior_data": True}
          and _rec.msgs("error") == [f"  force_refetch.snapshot_source: failed for {_D14}: disk full"])

    # restore: nothing to restore must not create source/
    shutil.rmtree(_src14.parent)                  # source/ and its parent are gone
    _rec = _Rec14()
    with patch.object(force_refetch, "log", _rec):
        _ok = force_refetch.restore_snapshot(_D14B)
    check("L2 restore_snapshot: no snapshot -> False with a warning, source/ is not created",
          _ok is False and not _src14.exists()
          and _rec.msgs("warning") == [f"  force_refetch.restore_snapshot: no snapshot found for {_D14B}"])

    (_bak14 / _NAME14).write_text('{"m": 2}', encoding="utf-8")
    _ok = force_refetch.restore_snapshot(_D14)
    check("L2 restore_snapshot: a source folder with missing parent folders is created, the file restored, True returned",
          _ok is True and (_src14 / _NAME14).read_text(encoding="utf-8") == '{"m": 2}')

    shutil.rmtree(_src14.parent)                  # source/ and its parent are gone
    _rec = _Rec14()
    with patch.object(Path, "write_bytes", side_effect=OSError("read-only")), patch.object(force_refetch, "log", _rec):
        _ok = force_refetch.restore_snapshot(_D14)
    check("L2 restore_snapshot: a failing write -> False, the error is logged with date and reason, the snapshot stays",
          _ok is False and (_bak14 / _NAME14).exists()
          and _rec.msgs("error") == [f"  force_refetch.restore_snapshot: failed for {_D14}: read-only"])
shutil.rmtree(_base14, ignore_errors=True)

# -- _hash_field: values json cannot serialize ----------------------------------------------------------------------
_mixed = {1: "a", "b": 2}                      # mixed key types: sort_keys raises TypeError
_circ = []
_circ.append(_circ)                            # circular reference: json raises ValueError
for _label, _val in (("mixed key types (TypeError)", _mixed), ("circular reference (ValueError)", _circ)):
    _rec = _Rec14()
    with patch.object(_fh14, "log", _rec):
        _h = _fh14._hash_field(_val)
    check(f"L2 _hash_field: {_label} -> hash of repr(value), a warning, no crash",
          _h == hashlib.sha256(repr(_val).encode("utf-8")).hexdigest()
          and len(_rec.msgs("warning")) == 1
          and _rec.msgs("warning")[0].startswith("  _fieldhash._hash_field: could not serialize value \u2014 "))
check("L2 compare_source_fields: unserializable values compare by their repr — equal -> no difference, different -> the field",
      quality.compare_source_fields({"sleep": {1: "a", "b": 2}}, {"sleep": {1: "a", "b": 2}}) == []
      and quality.compare_source_fields({"sleep": {1: "a", "b": 2}}, {"sleep": {1: "a", "b": 3}}) == ["sleep"])

# ════════════════════════════════════════════════════════════════
#  P5b. snapshot_personal / restore_personal — the day files of the Personal store (v1.7.9.6)
# ════════════════════════════════════════════════════════════════
section("P5b. snapshot_personal / restore_personal")
import pathlib as _pl5

import garmin_personal_writer as _pw5
from gla_testenv import _TMPDIR as _TMP5, _cfg_values as _cv5

_D5 = "2026-12-01"
_LEAK5 = "SENTINEL-P5B-LEAK-31"
_base5 = _TMP5 / "ffr_p5b"
_orig_read_bytes = _pl5.Path.read_bytes


def _new5():
    shutil.rmtree(_base5, ignore_errors=True)
    return _cv5(PERSONAL_DIR=_base5 / "personal", PERSONAL_RAW_DIR=_base5 / "personal" / "raw",
                PERSONAL_SOURCE_DIR=_base5 / "personal" / "source", FORCE_REFETCH_BACKUP_DIR=_base5 / "backup" / "force_refetch")


def _day5(day=_D5, n=5, fetched="2026-12-01T09:00:00", k=1):
    return _pw5.write_day(day, {"x": [_LEAK5] + list(range(n - 1))}, {"date": day, "user_summary": {"totalSteps": k}}, fetched)


def _store5(kind, day=_D5):
    return _pw5.day_file_path(kind, day)


def _snapdir5():
    return cfg.FORCE_REFETCH_BACKUP_DIR / "personal"


def _snap5(kind, day=_D5):
    return _snapdir5() / _store5(kind, day).name


def _b5(path):
    return path.read_bytes() if path.exists() else None


def _tree5(root):
    if not root.exists():
        return {}
    return {p.relative_to(root).as_posix(): (p.stat().st_mtime_ns, p.read_bytes()) for p in sorted(root.rglob("*")) if p.is_file()}


with _new5():
    # -- the snapshot -----------------------------------------------------------------------------------------
    check("P5b the day files go into backup/force_refetch/personal/ with the names of the silo (the folder follows the parent folder)",
          _snapdir5() == cfg.FORCE_REFETCH_BACKUP_DIR / "personal")
    _day5()
    _orig5 = {k: _b5(_store5(k)) for k in ("source", "raw")}
    _r = force_refetch.snapshot_personal(_D5)
    check("P5b snapshot_personal: both files exist -> snapshotted, had_prior_data, raw and source copied",
          _r == {"snapshotted": True, "had_prior_data": True, "raw": "copied", "source": "copied"})
    check("P5b snapshot_personal: each copy is the file byte for byte, the files of the silo are unchanged",
          all(_b5(_snap5(k)) == _orig5[k] and _orig5[k] is not None and _b5(_store5(k)) == _orig5[k] for k in ("source", "raw")))
    check("P5b snapshot_personal: nothing is written into the folder of the source/ pair (no garmin_source_* file)",
          list(cfg.FORCE_REFETCH_BACKUP_DIR.glob("garmin_source_*")) == [])
    _snap_tmp = [p.name for p in _snapdir5().iterdir()]
    check("P5b snapshot_personal: the snapshot folder holds exactly the two copies, no .tmp left", sorted(_snap_tmp) == sorted(_store5(k).name for k in ("source", "raw")))

    # bytes that are no day file at all are copied as they are (the record of the state before) ...
    _store5("raw").write_bytes(bytes(range(256)) + b"\xff\xfe")
    _r = force_refetch.snapshot_personal(_D5)
    check("P5b snapshot_personal: a damaged file is copied byte for byte too (it is the state before)",
          _r["raw"] == "copied" and _b5(_snap5("raw")) == bytes(range(256)) + b"\xff\xfe")
    # ... and restore_personal refuses it, the stored file stays, raw is judged on its own
    _store5("raw").write_bytes(b"later state of the raw file")
    _rr = force_refetch.restore_personal(_D5)
    check("P5b restore_personal: a snapshot copy that is no valid day file is refused (failed), the stored file stays, restored False",
          _rr["raw"] == "failed" and _rr["restored"] is False and _b5(_store5("raw")) == b"later state of the raw file")
    check("P5b restore_personal: the valid source copy is put back although raw failed (source is judged first, raw does not hold source back)",
          _rr["source"] in ("unchanged", "written"))

with _new5():
    # only the raw file exists
    _day5()
    _store5("source").unlink()
    _r = force_refetch.snapshot_personal(_D5)
    check("P5b snapshot_personal: only the raw file exists -> source absent, raw copied, snapshotted, had_prior_data",
          _r == {"snapshotted": True, "had_prior_data": True, "raw": "copied", "source": "absent"} and not _snap5("source").exists())
with _new5():
    # no file at all: no folder is created
    _r = force_refetch.snapshot_personal(_D5)
    check("P5b snapshot_personal: no file -> both absent, had_prior_data False, snapshotted False, no folder created",
          _r == {"snapshotted": False, "had_prior_data": False, "raw": "absent", "source": "absent"}
          and not cfg.FORCE_REFETCH_BACKUP_DIR.exists())
with _new5():
    # a copy of an earlier snapshot must not survive when its file is absent now
    _day5()
    force_refetch.snapshot_personal(_D5)
    _old_src_copy = _b5(_snap5("source"))
    _store5("source").unlink()
    _r = force_refetch.snapshot_personal(_D5)
    check("P5b snapshot_personal: a copy of an earlier snapshot is removed when its file is absent now (two points in time never mix)",
          _r["source"] == "absent" and _r["raw"] == "copied" and _old_src_copy is not None and not _snap5("source").exists())
    # a file that cannot be read is no absent file: failed, had_prior_data True, its old copy removed, the other file still copied
    _day5()
    force_refetch.snapshot_personal(_D5)
    _raw_name = _store5("raw").name

    def _deny_raw(self):
        if self.name == _raw_name and self.parent == cfg.PERSONAL_RAW_DIR:
            raise PermissionError("denied-by-test " + str(self))
        return _orig_read_bytes(self)

    _rec = _Rec14()
    with patch.object(force_refetch, "log", _rec), patch.object(_pl5.Path, "read_bytes", autospec=True, side_effect=_deny_raw):
        _r = force_refetch.snapshot_personal(_D5)
    check("P5b snapshot_personal: a file that cannot be read is not absent: raw failed, had_prior_data True, snapshotted False, source still copied",
          _r == {"snapshotted": False, "had_prior_data": True, "raw": "failed", "source": "copied"})
    check("P5b snapshot_personal: the old copy of the file that failed is removed (no old copy next to a new one)", not _snap5("raw").exists())
    check("P5b snapshot_personal: the error line names the day, the file and the type of the error, not the text of the error and no path",
          _rec.msgs("error") == [f"  force_refetch.snapshot_personal: {_D5} raw failed (PermissionError)"]
          and not any("denied-by-test" in m or str(_TMP5) in m for _lv, m in _rec.calls))

with _new5():
    # a failing write, a copy that differs from the original
    _day5()
    _rec = _Rec14()
    with patch.object(force_refetch, "log", _rec), patch.object(force_refetch.aio, "write_atomic", side_effect=OSError("disk full " + str(_base5))):
        _r = force_refetch.snapshot_personal(_D5)
    check("P5b snapshot_personal: a failing write -> both files failed, snapshotted False, had_prior_data True, no copy left, no exception",
          _r == {"snapshotted": False, "had_prior_data": True, "raw": "failed", "source": "failed"}
          and not list(_snapdir5().glob("*")))
    check("P5b snapshot_personal: the log names the type of the error only, not its text and no path",
          not any("disk full" in m or str(_base5) in m for _lv, m in _rec.calls) and len(_rec.msgs("error")) == 2)

    def _bad_write(dst, data, **kw):
        _pl5.Path(dst).parent.mkdir(parents=True, exist_ok=True)
        _pl5.Path(dst).write_bytes(b"not the original " + data)

    with patch.object(force_refetch.aio, "write_atomic", side_effect=_bad_write):
        _r = force_refetch.snapshot_personal(_D5)
    check("P5b snapshot_personal: a copy that differs from the original is failed and removed (read back and compared)",
          _r["raw"] == "failed" and _r["source"] == "failed" and _r["snapshotted"] is False and not list(_snapdir5().glob("*")))

with _new5():
    # the snapshot folder is a file: failed, not absent
    _day5()
    cfg.FORCE_REFETCH_BACKUP_DIR.mkdir(parents=True)
    _snapdir5().write_bytes(b"i am a file")
    _tree_file5 = _tree5(cfg.PERSONAL_DIR)
    _r = force_refetch.snapshot_personal(_D5)
    check("P5b snapshot_personal: the snapshot folder is a file -> both failed, no exception, the silo is unchanged",
          _r == {"snapshotted": False, "had_prior_data": True, "raw": "failed", "source": "failed"} and _snapdir5().read_bytes() == b"i am a file")
    _rr = force_refetch.restore_personal(_D5)
    check("P5b restore_personal: a snapshot folder that is a file restores nothing (restored False, the silo is unchanged, no exception)",
          _rr["restored"] is False and _rr["source"] in ("failed", "no_snapshot") and _tree5(cfg.PERSONAL_DIR) == _tree_file5)

# -- a date that is no date: nothing is read, created or removed, the text is not logged ------------------------------
with _new5():
    _day5()
    _before = _tree5(_base5)
    _rec = _Rec14()
    _bad = ("../x", "2026-02-30", "", None, 20261201, "2026-12-01/../../x", "2026-12-1", b"2026-12-01")
    with patch.object(force_refetch, "log", _rec):
        _snaps = [force_refetch.snapshot_personal(d) for d in _bad]
        _rests = [force_refetch.restore_personal(d) for d in _bad]
    check("P5b a date that is no calendar date: snapshot_personal gives failed for both files, no prior data",
          all(r == {"snapshotted": False, "had_prior_data": False, "raw": "failed", "source": "failed"} for r in _snaps))
    check("P5b a date that is no calendar date: restore_personal gives failed for both files, restored False",
          all(r == {"restored": False, "source": "failed", "raw": "failed"} for r in _rests))
    check("P5b a date that is no calendar date: nothing in the silo or in the backup folder is read into a path, created or removed",
          _tree5(_base5) == _before and not cfg.FORCE_REFETCH_BACKUP_DIR.exists())
    check("P5b a date that is no calendar date: the log says so in fixed words, the text of the date is not in the log",
          len(_rec.msgs("warning")) == 2 * len(_bad) and not any(x in m for _lv, m in _rec.calls for x in ("../x", "2026-02-30", "2026-12-1")))

# -- restore_personal -----------------------------------------------------------------------------------------
with _new5():
    # the snapshot is a SMALLER and OLDER state than the stored one: restore puts it back (the purpose of force)
    _day5(n=3, fetched="2026-11-01T09:00:00", k=1)
    _small = {k: _b5(_store5(k)) for k in ("source", "raw")}
    force_refetch.snapshot_personal(_D5)
    _day5(n=9, fetched="2026-12-05T09:00:00", k=2)
    _big = {k: _b5(_store5(k)) for k in ("source", "raw")}
    check("P5b setup: the stored state differs from the snapshot (a fuller, later one)", _big != _small)
    _rr = force_refetch.restore_personal(_D5)
    check("P5b restore_personal: a smaller, older snapshot replaces the fuller, later stored day (both files written, restored True)",
          _rr == {"restored": True, "source": "written", "raw": "written"} and all(_b5(_store5(k)) == _small[k] for k in ("source", "raw")))
    check("P5b restore_personal: the snapshot files stay after the restore", all(_snap5(k).exists() and _b5(_snap5(k)) == _small[k] for k in ("source", "raw")))
    _rr = force_refetch.restore_personal(_D5)
    check("P5b restore_personal: the second restore finds the stored files equal to the snapshot (unchanged, restored True)",
          _rr == {"restored": True, "source": "unchanged", "raw": "unchanged"})

with _new5():
    # no snapshot at all: nothing is touched, no folder is created
    _day5()
    _before = _tree5(_base5)
    _rr = force_refetch.restore_personal(_D5)
    check("P5b restore_personal: no snapshot -> no_snapshot for both files, restored False, the silo is as it was, no folder created",
          _rr == {"restored": False, "source": "no_snapshot", "raw": "no_snapshot"} and _tree5(_base5) == _before
          and not cfg.FORCE_REFETCH_BACKUP_DIR.exists())

with _new5():
    # only the raw file existed before: source has no snapshot (and a source written later is not removed)
    _day5()
    _store5("source").unlink()
    force_refetch.snapshot_personal(_D5)
    _day5(n=9, fetched="2026-12-05T09:00:00", k=2)
    _src_new = _b5(_store5("source"))
    _rr = force_refetch.restore_personal(_D5)
    check("P5b restore_personal: a file that did not exist before the write has no snapshot and is not removed (no_snapshot, restored False); the other file is put back",
          _rr == {"restored": False, "source": "no_snapshot", "raw": "written"} and _b5(_store5("source")) == _src_new)

with _new5():
    # a stored source file of a NEWER schema stays; raw is still put back; the words say it (restored False)
    _day5()
    force_refetch.snapshot_personal(_D5)
    _day5(n=9, fetched="2026-12-05T09:00:00", k=2)      # both files get a later, fuller state ...
    _doc = json.loads(_b5(_store5("source")).decode("utf-8"))
    _doc["schema_version"] = 99
    _newer = (json.dumps(_doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    _store5("source").write_bytes(_newer)          # ... then the source file is one of a newer schema
    _rr = force_refetch.restore_personal(_D5)
    check("P5b restore_personal: a stored file of a newer schema is kept (source kept), raw is put back, restored False",
          _rr["source"] == "kept" and _rr["raw"] == "written" and _rr["restored"] is False and _b5(_store5("source")) == _newer)

with _new5():
    # a failed source stops raw (the two files stay one point in time); the damaged copy is refused
    _day5()
    force_refetch.snapshot_personal(_D5)
    _snap5("source").write_bytes(b"{this is not json")
    _day5(n=9, fetched="2026-12-05T09:00:00", k=2)
    _stored = {k: _b5(_store5(k)) for k in ("source", "raw")}
    _rr = force_refetch.restore_personal(_D5)
    check("P5b restore_personal: when source fails, raw is skipped and not touched (one point in time), restored False",
          _rr == {"restored": False, "source": "failed", "raw": "skipped"} and all(_b5(_store5(k)) == _stored[k] for k in ("source", "raw")))

# -- the gaps of the verifier: an old copy that cannot be removed, an unreadable snapshot copy, the write options, the outer errors ----
import atomic_io as _aio5

with _new5():
    # a file is absent now and its old copy cannot be removed: failed (the old copy would be a second point in time), no path in the log
    _day5()
    force_refetch.snapshot_personal(_D5)
    _store5("source").unlink()
    _rec = _Rec14()
    with patch.object(force_refetch, "log", _rec), patch.object(force_refetch.os, "unlink", side_effect=PermissionError("locked " + str(_base5))):
        _r = force_refetch.snapshot_personal(_D5)
    check("P5b snapshot_personal: an old copy that cannot be removed is no absent file: source failed, raw still copied, snapshotted False",
          _r == {"snapshotted": False, "had_prior_data": True, "raw": "copied", "source": "failed"} and _snap5("source").exists())
    check("P5b snapshot_personal: the log says that the older copy could not be removed, without the text of the error and without a path",
          f"  force_refetch.snapshot_personal: {_D5} source failed (PermissionError)" in _rec.msgs("error")
          and f"  force_refetch.snapshot_personal: {_D5} source: an older copy could not be removed" in _rec.msgs("error")
          and not any("locked" in m or str(_base5) in m for _lv, m in _rec.calls))

with _new5():
    # a snapshot copy that cannot be read is failed (not no_snapshot) and raw is skipped; the log names the type only
    _day5()
    force_refetch.snapshot_personal(_D5)
    _day5(n=9, fetched="2026-12-05T09:00:00", k=2)
    _stored = {k: _b5(_store5(k)) for k in ("source", "raw")}
    _snap_name = _snap5("source").name

    def _deny_snap(self):
        if self.name == _snap_name and self.parent == _snapdir5():
            raise PermissionError("denied-snap " + str(self))
        return _orig_read_bytes(self)

    _rec = _Rec14()
    with patch.object(force_refetch, "log", _rec), patch.object(_pl5.Path, "read_bytes", autospec=True, side_effect=_deny_snap):
        _rr = force_refetch.restore_personal(_D5)
    check("P5b restore_personal: a snapshot copy that cannot be read is failed (not no_snapshot), raw is skipped, the silo is unchanged",
          _rr == {"restored": False, "source": "failed", "raw": "skipped"} and all(_b5(_store5(k)) == _stored[k] for k in ("source", "raw")))
    check("P5b restore_personal: the log names the day, the file and the type of the error, not its text and no path",
          _rec.msgs("error") == [f"  force_refetch.restore_personal: {_D5} source snapshot cannot be read (PermissionError)"]
          and not any("denied-snap" in m or str(_base5) in m for _lv, m in _rec.calls))

with _new5():
    # the copy is written like the Personal writer writes: soft fsync, the same attempts and pause (a copy of the safety net)
    _day5()
    _calls5 = []
    _real5 = force_refetch.aio.write_atomic

    def _spy5(dst, data, **kw):
        _calls5.append(kw)
        return _real5(dst, data, **kw)

    with patch.object(force_refetch.aio, "write_atomic", side_effect=_spy5):
        force_refetch.snapshot_personal(_D5)
    check("P5b snapshot_personal: both copies are written atomically with soft fsync, REPLACE_ATTEMPTS and REPLACE_PAUSE_S (as the writer does)",
          len(_calls5) == 2 and all(k == {"fsync": _aio5.FSYNC_SOFT, "attempts": _aio5.REPLACE_ATTEMPTS, "pause_s": _aio5.REPLACE_PAUSE_S} for k in _calls5))

with _new5():
    # an unexpected error inside the functions: failed words, no exception; the snapshot does not claim "nothing to secure"
    _day5()
    _rec = _Rec14()
    with patch.object(force_refetch, "log", _rec), patch.object(_pw5, "day_file_path", side_effect=RuntimeError("boom " + str(_base5))):
        _r = force_refetch.snapshot_personal(_D5)
        _rr = force_refetch.restore_personal(_D5)
    check("P5b snapshot_personal: an unexpected error -> failed for both files, snapshotted False, had_prior_data True (not told), no exception",
          _r == {"snapshotted": False, "had_prior_data": True, "raw": "failed", "source": "failed"})
    check("P5b restore_personal: an unexpected error -> failed for both files, restored False, no exception",
          _rr == {"restored": False, "source": "failed", "raw": "failed"})
    check("P5b the log names the type of the unexpected error only, not its text and no path",
          _rec.msgs("error") == ["  force_refetch.snapshot_personal: failed (RuntimeError)", "  force_refetch.restore_personal: failed (RuntimeError)"]
          and not any("boom" in m or str(_base5) in m for _lv, m in _rec.calls))

# -- other days, the counter file, the log -------------------------------------------------------------------------
with _new5():
    _day5()
    _day5(day="2026-12-02", n=4)
    _pw5.record_empty_answer("2026-12-03")
    _others = {k: v for k, v in _tree5(cfg.PERSONAL_DIR).items() if _D5 not in k}
    _rec = _Rec14()
    with patch.object(force_refetch, "log", _rec):
        force_refetch.snapshot_personal(_D5)
        _day5(n=9, fetched="2026-12-05T09:00:00", k=2)
        force_refetch.restore_personal(_D5)
        force_refetch.restore_personal("2026-12-09")
    check("P5b snapshot and restore touch only the two files of the day (other days and the counter file: bytes and mtimes)",
          {k: v for k, v in _tree5(cfg.PERSONAL_DIR).items() if _D5 not in k} == _others)
    check("P5b the log lines of the module name the day and the words, never the content of a day file, a path of the silo or of the backup",
          len(_rec.calls) >= 3 and not any(_LEAK5 in m or str(_base5) in m or "garmin_data" in m or ".json" in m for _lv, m in _rec.calls))
    check("P5b the info lines carry the two words of the day",
          f"  force_refetch.snapshot_personal: {_D5} source=copied raw=copied" in _rec.msgs("info")
          and f"  force_refetch.restore_personal: {_D5} source=written raw=written" in _rec.msgs("info")
          and "  force_refetch.restore_personal: 2026-12-09 source=no_snapshot raw=no_snapshot" in _rec.msgs("info"))
shutil.rmtree(_base5, ignore_errors=True)

# ════════════════════════════════════════════════════════════════
#  P5c-2a. snapshot_summary / restore_summary — the summary of a day before a forced rebuild (v1.7.9.6)
# ════════════════════════════════════════════════════════════════
section("P5c-2a. snapshot_summary / restore_summary")
import garmin_writer as _gw6

_D6 = "2026-12-01"
_LEAK6 = "SENTINEL-P5C2A-LEAK-77"
_base6 = _TMP5 / "ffr_p5c2a"


def _new6():
    shutil.rmtree(_base6, ignore_errors=True)
    return _cv5(SUMMARY_DIR=_base6 / "summary", FORCE_REFETCH_BACKUP_DIR=_base6 / "backup" / "force_refetch",
                PERSONAL_DIR=_base6 / "personal", PERSONAL_RAW_DIR=_base6 / "personal" / "raw",
                PERSONAL_SOURCE_DIR=_base6 / "personal" / "source")


def _sum6(day=_D6, steps=4321):
    """A summary file of the day as the writer makes it; returns its path."""
    assert _gw6._write_summary_file({"date": day, "steps": steps, "tag": _LEAK6}, day)
    return cfg.SUMMARY_DIR / f"garmin_{day}.json"


def _ssnap6(day=_D6):
    return cfg.FORCE_REFETCH_BACKUP_DIR / "personal" / "summary" / f"garmin_{day}.json"


_orig_read_bytes6 = _pl5.Path.read_bytes

with _new6():
    check("P5c-2a the path the module builds is the file the writer of summary/ makes", force_refetch._summary_path(_D6) == _sum6())
    check("P5c-2a the prefix of the summary files is the one of the writer", cfg.SUMMARY_FILE_PREFIX == "garmin_")
    _orig = _b5(_sum6())
    _r = force_refetch.snapshot_summary(_D6)
    check("P5c-2a snapshot_summary: the summary exists -> snapshotted, had_prior_data, summary copied",
          _r == {"snapshotted": True, "had_prior_data": True, "summary": "copied"})
    check("P5c-2a snapshot_summary: the copy is the file byte for byte and the summary itself is unchanged",
          _b5(_ssnap6()) == _orig and _orig is not None and _b5(cfg.SUMMARY_DIR / f"garmin_{_D6}.json") == _orig)
    check("P5c-2a snapshot_summary: the folder holds exactly the copy (no .tmp), below backup/force_refetch/personal/summary/",
          [p.name for p in _ssnap6().parent.iterdir()] == [_ssnap6().name])
    check("P5c-2a snapshot_summary: nothing in the folder of the source/ pair and nothing in the Personal folder itself",
          list(cfg.FORCE_REFETCH_BACKUP_DIR.glob("garmin_source_*")) == []
          and [p.name for p in (cfg.FORCE_REFETCH_BACKUP_DIR / "personal").iterdir()] == ["summary"])
    # a second snapshot of the same day replaces the first
    _sum6(steps=9999)
    _orig2 = _b5(_sum6(steps=9999))
    force_refetch.snapshot_summary(_D6)
    check("P5c-2a snapshot_summary: a second snapshot of the day overwrites the first", _b5(_ssnap6()) == _orig2 != _orig)
    # the day files of the Personal snapshot are another thing and stay as they are
    _day5()
    force_refetch.snapshot_personal(_D6)
    _pcopies = {k: _b5(_snap5(k)) for k in ("source", "raw")}
    force_refetch.snapshot_summary(_D6)
    check("P5c-2a snapshot_summary: the copies of snapshot_personal are untouched",
          all(_b5(_snap5(k)) == _pcopies[k] and _pcopies[k] is not None for k in ("source", "raw")))
    _rp = force_refetch.restore_personal(_D6)
    check("P5c-2a restore_personal ignores the summary folder: it restores the two day files as before", _rp["restored"] is True)

with _new6():
    # the copy is written the way the other snapshots are: through atomic_io, soft fsync, the same tries and pause
    _sum6()
    with patch.object(force_refetch.aio, "write_atomic", wraps=force_refetch.aio.write_atomic) as _wspy6:
        force_refetch.snapshot_summary(_D6)
    check("P5c-2a snapshot_summary: the copy goes through atomic_io with soft fsync, the tries and the pause of the other snapshots",
          len(_wspy6.call_args_list) == 1 and _wspy6.call_args_list[0].kwargs
          == {"fsync": force_refetch.aio.FSYNC_SOFT, "attempts": force_refetch.aio.REPLACE_ATTEMPTS, "pause_s": force_refetch.aio.REPLACE_PAUSE_S})

with _new6():
    # no summary: absent, nothing created; an old copy is removed
    _r = force_refetch.snapshot_summary(_D6)
    check("P5c-2a snapshot_summary: no summary -> absent, no prior data, not snapshotted, no folder created",
          _r == {"snapshotted": False, "had_prior_data": False, "summary": "absent"} and not cfg.FORCE_REFETCH_BACKUP_DIR.exists())
    _sum6()
    force_refetch.snapshot_summary(_D6)
    (cfg.SUMMARY_DIR / f"garmin_{_D6}.json").unlink()
    _r = force_refetch.snapshot_summary(_D6)
    check("P5c-2a snapshot_summary: a copy of an earlier snapshot is removed when the summary is absent now",
          _r["summary"] == "absent" and not _ssnap6().exists())

with _new6():
    # a file that cannot be read is no absent file
    _sum6()
    force_refetch.snapshot_summary(_D6)
    _sname6 = f"garmin_{_D6}.json"

    def _deny_sum(self):
        if self.name == _sname6 and self.parent == cfg.SUMMARY_DIR:
            raise PermissionError("denied-by-test " + str(self))
        return _orig_read_bytes6(self)

    _rec = _Rec14()
    with patch.object(force_refetch, "log", _rec), patch.object(_pl5.Path, "read_bytes", autospec=True, side_effect=_deny_sum):
        _r = force_refetch.snapshot_summary(_D6)
    check("P5c-2a snapshot_summary: a summary that cannot be read is not absent: failed, had_prior_data True, not snapshotted",
          _r == {"snapshotted": False, "had_prior_data": True, "summary": "failed"})
    check("P5c-2a snapshot_summary: the old copy of the failed file is removed", not _ssnap6().exists())
    check("P5c-2a snapshot_summary: the error line names the day and the type of the error, not its text and no path",
          _rec.msgs("error") == [f"  force_refetch.snapshot_summary: {_D6} failed (PermissionError)"]
          and not any("denied-by-test" in m or str(_TMP5) in m for _lv, m in _rec.calls))

with _new6():
    _sum6()
    _rec = _Rec14()
    with patch.object(force_refetch, "log", _rec), patch.object(force_refetch.aio, "write_atomic", side_effect=OSError("disk full " + str(_base6))):
        _r = force_refetch.snapshot_summary(_D6)
    check("P5c-2a snapshot_summary: a failing write -> failed, had_prior_data True, no copy left, no exception",
          _r == {"snapshotted": False, "had_prior_data": True, "summary": "failed"} and not _ssnap6().exists())
    check("P5c-2a snapshot_summary: the log names the type of the error only",
          not any("disk full" in m or str(_base6) in m for _lv, m in _rec.calls) and len(_rec.msgs("error")) == 1)

    def _bad_write6(dst, data, **kw):
        _pl5.Path(dst).parent.mkdir(parents=True, exist_ok=True)
        _pl5.Path(dst).write_bytes(b"not the original " + data)

    with patch.object(force_refetch.aio, "write_atomic", side_effect=_bad_write6):
        _r = force_refetch.snapshot_summary(_D6)
    check("P5c-2a snapshot_summary: a copy that differs from the original is failed and removed (read back and compared)",
          _r["summary"] == "failed" and _r["snapshotted"] is False and not _ssnap6().exists())

with _new6():
    # the snapshot folder is a file
    _sum6()
    _s_before = _b5(cfg.SUMMARY_DIR / f"garmin_{_D6}.json")
    (cfg.FORCE_REFETCH_BACKUP_DIR).mkdir(parents=True)
    (cfg.FORCE_REFETCH_BACKUP_DIR / "personal").write_bytes(b"i am a file")
    _r = force_refetch.snapshot_summary(_D6)
    check("P5c-2a snapshot_summary: the Personal folder is a file -> failed, no exception, the summary is unchanged",
          _r == {"snapshotted": False, "had_prior_data": True, "summary": "failed"}
          and _b5(cfg.SUMMARY_DIR / f"garmin_{_D6}.json") == _s_before)
    _rr = force_refetch.restore_summary(_D6)
    check("P5c-2a restore_summary: the Personal folder is a file -> nothing restored, no exception",
          _rr["restored"] is False and _rr["summary"] in ("failed", "no_snapshot") and _b5(cfg.SUMMARY_DIR / f"garmin_{_D6}.json") == _s_before)

with _new6():
    # a date that is no date: nothing is read, created or removed, the text is not logged
    _sum6()
    _before = _tree5(_base6)
    _rec = _Rec14()
    _bad = ("../x", "2026-02-30", "", None, 20261201, "2026-12-1", "2026-W49-2", "20261201", b"2026-12-01", "\uff12\uff10\uff12\uff16-12-01",
            "2026-12-01/../../x")
    with patch.object(force_refetch, "log", _rec):
        _snaps = [force_refetch.snapshot_summary(d) for d in _bad]
        _rests = [force_refetch.restore_summary(d) for d in _bad]
    check("P5c-2a a date that is no calendar date: snapshot_summary gives failed, no prior data",
          all(r == {"snapshotted": False, "had_prior_data": False, "summary": "failed"} for r in _snaps))
    check("P5c-2a a date that is no calendar date: restore_summary gives failed and restored False",
          all(r == {"restored": False, "summary": "failed"} for r in _rests))
    check("P5c-2a a date that is no calendar date: nothing is created, read or removed (bytes and mtimes of the whole tree)",
          _tree5(_base6) == _before)
    check("P5c-2a a date that is no calendar date: the text is not in the log, only a fixed line",
          len(_rec.calls) == 2 * len(_bad) and not any(str(d) in m for d in _bad if d for _lv, m in _rec.calls if isinstance(d, str) and len(d) > 3))

with _new6():
    # restore
    _sum6()
    _orig = _b5(cfg.SUMMARY_DIR / f"garmin_{_D6}.json")
    force_refetch.snapshot_summary(_D6)
    _sum6(steps=1)
    _rec = _Rec14()
    with patch.object(force_refetch, "log", _rec), patch.object(_gw6, "restore_day_files", wraps=_gw6.restore_day_files) as _spy, \
            patch.object(force_refetch.aio, "write_atomic", side_effect=AssertionError("the module must not write the summary itself")):
        _rr = force_refetch.restore_summary(_D6)
    check("P5c-2a restore_summary: written, restored True", _rr == {"restored": True, "summary": "written"})
    check("P5c-2a restore_summary: the summary is the snapshot again, byte for byte", _b5(cfg.SUMMARY_DIR / f"garmin_{_D6}.json") == _orig)
    check("P5c-2a restore_summary: through restore_day_files of the writer, the day and summary_bytes only (raw/ is never named)",
          len(_spy.call_args_list) == 1 and _spy.call_args_list[0].args == (_D6,)
          and list(_spy.call_args_list[0].kwargs) == ["summary_bytes"] and _spy.call_args_list[0].kwargs["summary_bytes"] == _orig)
    check("P5c-2a restore_summary: the snapshot file stays", _b5(_ssnap6()) == _orig)
    check("P5c-2a the info lines carry the word of the day and nothing of the content or a path",
          f"  force_refetch.restore_summary: {_D6} summary=written" in _rec.msgs("info")
          and not any(_LEAK6 in m or str(_base6) in m or ".json" in m for _lv, m in _rec.calls))
    # no snapshot -> no_snapshot, nothing touched
    shutil.rmtree(cfg.FORCE_REFETCH_BACKUP_DIR)
    _sum6(steps=2)
    _keep = _b5(cfg.SUMMARY_DIR / f"garmin_{_D6}.json")
    _rr = force_refetch.restore_summary(_D6)
    check("P5c-2a restore_summary: no snapshot -> no_snapshot, restored False, the summary stays as it is",
          _rr == {"restored": False, "summary": "no_snapshot"} and _b5(cfg.SUMMARY_DIR / f"garmin_{_D6}.json") == _keep)
    # a snapshot that is no JSON object
    for _label, _bytes in (("no JSON", b"{ broken"), ("a list", b"[1, 2]"), ("no UTF-8", b"\xff\xfe\x00{}")):
        _ssnap6().parent.mkdir(parents=True, exist_ok=True)
        _ssnap6().write_bytes(_bytes)
        _rr = force_refetch.restore_summary(_D6)
        check(f"P5c-2a restore_summary: a snapshot that is {_label} is refused (failed), the summary stays",
              _rr == {"restored": False, "summary": "failed"} and _b5(cfg.SUMMARY_DIR / f"garmin_{_D6}.json") == _keep)
    # the writer cannot write
    force_refetch.snapshot_summary(_D6)
    with patch.object(_gw6, "restore_day_files", return_value=False):
        _rr = force_refetch.restore_summary(_D6)
    check("P5c-2a restore_summary: the writer says False -> failed, restored False",
          _rr == {"restored": False, "summary": "failed"})

with _new6():
    # empty files and bytes that only look like JSON (audit of the verifier: gaps found by mutants)
    _sp6 = cfg.SUMMARY_DIR / f"garmin_{_D6}.json"
    _sp6.parent.mkdir(parents=True)
    _sp6.write_bytes(b"")
    _r = force_refetch.snapshot_summary(_D6)
    check("P5c-2a snapshot_summary: an empty summary file is a file, not an absent one: copied, prior data, an empty copy exists",
          _r == {"snapshotted": True, "had_prior_data": True, "summary": "copied"} and _ssnap6().exists() and _b5(_ssnap6()) == b"")
    _keep6 = b'{"keep": 1}'
    _sp6.write_bytes(_keep6)
    _rr = force_refetch.restore_summary(_D6)
    check("P5c-2a restore_summary: an empty snapshot is no valid snapshot (failed, not no_snapshot), the summary stays",
          _rr == {"restored": False, "summary": "failed"} and _b5(_sp6) == _keep6)
    _ssnap6().write_bytes(b'{"a": "\xff"}')
    _rr = force_refetch.restore_summary(_D6)
    check("P5c-2a restore_summary: bytes that are no UTF-8 are refused also where the rest looks like a JSON object (strict decode)",
          _rr == {"restored": False, "summary": "failed"} and _b5(_sp6) == _keep6)
    _ssnap6().write_bytes(b'{"a": 1}')
    _snap_name6 = _ssnap6().name

    def _deny_snap(self):
        if self.name == _snap_name6 and self.parent == _ssnap6().parent:
            raise PermissionError("denied-by-test " + str(self))
        return _orig_read_bytes6(self)

    _rec = _Rec14()
    with patch.object(force_refetch, "log", _rec), patch.object(_pl5.Path, "read_bytes", autospec=True, side_effect=_deny_snap):
        _rr = force_refetch.restore_summary(_D6)
    check("P5c-2a restore_summary: a snapshot that cannot be read: failed, the summary stays",
          _rr == {"restored": False, "summary": "failed"} and _b5(_sp6) == _keep6)
    check("P5c-2a restore_summary: the error line names the day and the type of the error, not its text and no path",
          _rec.msgs("error") == [f"  force_refetch.restore_summary: {_D6} snapshot cannot be read (PermissionError)"]
          and not any("denied-by-test" in m or str(_TMP5) in m for _lv, m in _rec.calls))

with _new6():
    # a summary that did not exist before the rebuild is not removed by a restore; the summary of other days is not touched
    _sum6(day="2026-12-02")
    _other = _b5(cfg.SUMMARY_DIR / "garmin_2026-12-02.json")
    _sum6()
    force_refetch.snapshot_summary(_D6)
    _sum6(day=_D6, steps=5)
    force_refetch.restore_summary(_D6)
    force_refetch.restore_summary("2026-12-09")
    check("P5c-2a snapshot and restore touch only the summary of the day: another day's file is unchanged",
          _b5(cfg.SUMMARY_DIR / "garmin_2026-12-02.json") == _other and not (cfg.SUMMARY_DIR / "garmin_2026-12-09.json").exists())
    # unexpected errors
    _rec = _Rec14()
    with patch.object(force_refetch, "log", _rec), patch.object(force_refetch, "_summary_path", side_effect=RuntimeError("boom " + str(_base6))):
        _sn = force_refetch.snapshot_summary(_D6)
        _rr = force_refetch.restore_summary(_D6)
    check("P5c-2a snapshot_summary: an unexpected error -> failed, had_prior_data True (not told), no exception",
          _sn == {"snapshotted": False, "had_prior_data": True, "summary": "failed"})
    check("P5c-2a restore_summary: an unexpected error -> failed, restored False, no exception", _rr == {"restored": False, "summary": "failed"})
    check("P5c-2a the log names the type of the unexpected error only, not its text and no path",
          _rec.msgs("error") == ["  force_refetch.snapshot_summary: failed (RuntimeError)", "  force_refetch.restore_summary: failed (RuntimeError)"]
          and not any("boom" in m or str(_base6) in m for _lv, m in _rec.calls))
shutil.rmtree(_base6, ignore_errors=True)

summary()
