#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_import_mirror.py — garmin_import_mirror

Run from the project folder:
    python tests/test_import_mirror.py

Part of the per-module split of the former test_local.py (v1.7.4.0.2);
shared setup and helpers live in gla_testenv.py.
"""

import importlib
import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch

from gla_testenv import cfg, _TMPDIR, _isolated_log_env, _craft_container, _put_log  # sets up the environment; must precede garmin_* imports
from support import check, section, summary

import json as _json
import types as _types4
import garmin_mirror as mirror
import garmin_normalizer as normalizer
import garmin_quality as quality

# ══════════════════════════════════════════════════════════════════════════════
#  4h. garmin_import_mirror — container import, delta rules, error paths,
#      legacy folder import (v1.7.4.0.2). Source containers are hand-built with
#      _craft_container() (Section 4g) from synthetic days.
# ══════════════════════════════════════════════════════════════════════════════
section("4h. garmin_import_mirror — container import, folder import, error paths")
# The import imports the 'context' package, whose folder (src/) is on the path in
# the app but not in this suite; added for this block only and removed at its end.
_SRC_ROOT_4H = str(Path(__file__).parent.parent)
_src_root_added = _SRC_ROOT_4H not in sys.path
if _src_root_added:
    sys.path.insert(0, _SRC_ROOT_4H)
import garmin_import_mirror as _im
from context import context_writer as _ctx_writer

# lock() and the version warning import version.APP_VERSION; see Section 4g.
_ver4h_added = "version" not in sys.modules
if _ver4h_added:
    _ver4h = _types4.ModuleType("version")
    _ver4h.APP_VERSION = "test"
    sys.modules["version"] = _ver4h

_M4H = _TMPDIR / "mir4h"
shutil.rmtree(_M4H, ignore_errors=True)
_M4H.mkdir()


def _day_raw(d, kind="high", device=None):
    raw = {"date": d}
    if kind == "high":
        raw["heart_rates"] = {"restingHeartRate": 55,
                              "heartRateValues": [[1740787200000, 58]]}
    else:
        raw["stats"] = {"totalSteps": 1000}
    if device:
        raw["training_status"] = {"mostRecentTrainingStatus": {
            "recordedDevices": [{"deviceId": device[0], "deviceName": device[1]}]}}
    return raw


def _jb(obj):
    return json.dumps(obj).encode("utf-8")


def _mirror_sections(days, raws=None, summaries=None, context=None, source=None,
                     device_table=None):
    """days = [(date, quality, source)]; raws/summaries = {date: object or bytes}."""
    sec = {"quality_log": {"garmin_data/log/quality_log.json": _jb(
        {"days": [{"date": d, "quality": q, "source": s} for d, q, s in days]})}}
    if device_table is not None:
        sec["quality_log"]["garmin_data/log/device_table.json"] = device_table
    sec["raw"] = {f"garmin_data/raw/garmin_raw_{d}.json": (v if isinstance(v, bytes) else _jb(v))
                  for d, v in (raws or {}).items()}
    sec["summary"] = {f"garmin_data/summary/garmin_{d}.json": (v if isinstance(v, bytes) else _jb(v))
                      for d, v in (summaries or {}).items()}
    sec["context"] = dict(context or {})
    sec["source"] = dict(source or {})
    return sec


_D1, _D2 = "2024-02-01", "2024-02-02"
_CTX1 = "context_data/weather/raw/2024-02-01.json"
_SRC1 = "garmin_data/source/garmin_source_2024-02-01.json"
_arch = _M4H / "archive.gla"
_craft_container(_arch, _mirror_sections(
    days=[(_D1, "high", "bulk"), (_D2, "standard", "api")],
    raws={_D1: _day_raw(_D1, "high", ("123", "Fenix 7")), _D2: _day_raw(_D2, "standard")},
    summaries={_D1: {"marker": "from-container", "date": _D1}},
    context={_CTX1: _jb({"temp": 5})},
    source={_SRC1: _jb({"heart_rates": {"x": 1}})},
    device_table=_jb([{"device_id": "123"}]),
))

# -- detect_source and unknown sources ------------------------------------------------
(_M4H / "folder_ok").mkdir()
(_M4H / "folder_ok" / "mirror_meta.json").write_text("{}", encoding="utf-8")
(_M4H / "folder_plain").mkdir()
check("detect_source: folder with mirror_meta.json -> 'folder'",
      _im.detect_source(_M4H / "folder_ok") == "folder")
check("detect_source: folder without mirror_meta.json -> 'unknown'",
      _im.detect_source(_M4H / "folder_plain") == "unknown")
check("detect_source: valid container -> 'container'", _im.detect_source(_arch) == "container")
_r = _im.run_import_mirror(_M4H / "folder_plain", _M4H, "pw")
check("run_import_mirror: unknown source -> ok False with the reason",
      _r["ok"] == False and _r["errors"] == 1 and "Not a recognised" in _r["error"])
_r = _im.run_import_mirror(_M4H / "folder_plain", _M4H, "pw", dry_run=True)
check("run_import_mirror: unknown source in dry run -> ok False, nothing to copy",
      _r["ok"] == False and _r["raw_to_copy"] == 0 and "Not a recognised" in _r["error"])

# -- helper functions ------------------------------------------------------------------
check("_extract_device: no training_status -> (None, '')",
      _im._extract_device({"date": "x"}) == (None, ""))
check("_extract_device: recorded device -> id and name as text",
      _im._extract_device(_day_raw(_D1, "high", (123, "Fenix 7"))) == ("123", "Fenix 7"))
check("_extract_device: device without a name -> empty name",
      _im._extract_device({"training_status": {"mostRecentTrainingStatus": {
          "recordedDevices": [{"deviceId": 7}]}}}) == ("7", ""))
check("_extract_device: recordedDevices that is not a usable list -> (None, '')",
      _im._extract_device({"training_status": {"mostRecentTrainingStatus": {
          "recordedDevices": "nope"}}}) == (None, "")
      and _im._extract_device({"training_status": {"mostRecentTrainingStatus": {
          "recordedDevices": ["not a dict"]}}}) == (None, ""))
check("_extract_device: a value that is not a dict -> (None, ''), no crash",
      _im._extract_device(None) == (None, ""))

# -- delta rules -------------------------------------------------------------------------
_src_log = {"days": [
    {"date": "2024-03-01", "quality": "high"},        # not in the archive
    {"date": "2024-03-02", "quality": "high"},        # better than the archive
    {"date": "2024-03-03", "quality": "standard"},    # worse than the archive
    {"date": "2024-03-04", "quality": "high"},        # equal
    {"quality": "high"},                              # no date
    {"date": "2024-03-06", "quality": "weird"},       # unknown label, not in the archive
]}
_dst_log = {"days": [
    {"date": "2024-03-02", "quality": "standard"},
    {"date": "2024-03-03", "quality": "high"},
    {"date": "2024-03-04", "quality": "high"},
]}
_to_copy, _skipped = _im._analyse_raw_delta(_src_log, _dst_log)
check("delta: missing and better days are copied, equal/worse are skipped, no-date ignored",
      sorted(e["date"] for e in _to_copy) == ["2024-03-01", "2024-03-02", "2024-03-06"]
      and _skipped == 2)

# -- full container import ----------------------------------------------------------------
with _isolated_log_env("imp_full") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _r = _im.run_import_mirror(_arch, _b, "pw", dry_run=True)
    check("import dry run: counts what would be imported, writes nothing",
          _r["ok"] == True and _r["raw_to_copy"] == 2 and _r["context_to_copy"] == 1
          and _r["source_to_copy"] == 1 and not cfg.RAW_DIR.exists())
    check("import dry run: same version -> no version warning", _r["version_warning"] == "")

    sys.modules["version"].APP_VERSION = "9.9.9"
    _r = _im.run_import_mirror(_arch, _b, "pw", dry_run=True)
    check("import dry run: other GLA version -> warning names both versions",
          "test" in _r["version_warning"] and "9.9.9" in _r["version_warning"])
    sys.modules["version"].APP_VERSION = "test"

    _r = _im.run_import_mirror(_arch, _b, "pw")
    check("import: container into an empty archive succeeds",
          _r == {"raw_copied": 2, "raw_skipped": 0, "context_copied": 1,
                 "source_copied": 1, "bulk_copied": 0, "bulk_skipped": 0,
                 "originals_copied": 0, "export_days": 0, "errors": 0, "ok": True})
    _f1 = json.loads((cfg.RAW_DIR / f"garmin_raw_{_D1}.json").read_text(encoding="utf-8"))
    check("import: raw day is written unchanged", _f1 == _day_raw(_D1, "high", ("123", "Fenix 7")))
    check("import: matching schema -> the summary from the container is used (fast path)",
          json.loads((cfg.SUMMARY_DIR / f"garmin_{_D1}.json").read_text(encoding="utf-8"))
          == {"marker": "from-container", "date": _D1})
    check("import: a day without summary in the container gets a freshly computed one",
          json.loads((cfg.SUMMARY_DIR / f"garmin_{_D2}.json").read_text(encoding="utf-8"))
          .get("generated_by") == "garmin_normalizer.py")
    _ql = {e["date"]: e for e in quality._load_quality_log()["days"]}
    check("import: quality log entries carry quality, source and device",
          _ql[_D1]["quality"] == "high" and _ql[_D1]["source"] == "bulk"
          and _ql[_D1]["device_id"] == "123" and _ql[_D1]["device_name"] == "Fenix 7"
          and _ql[_D2]["quality"] == "standard" and _ql[_D2]["source"] == "api"
          and _ql[_D2]["device_id"] is None)
    check("import: context file is written below base_dir",
          json.loads((_b / _CTX1).read_text(encoding="utf-8")) == {"temp": 5})
    check("import: source file is written",
          (cfg.SOURCE_DIR / "garmin_source_2024-02-01.json").exists())
    check("import: device_table.json is restored from the container",
          json.loads((_b / "garmin_data" / "log" / "device_table.json")
                     .read_text(encoding="utf-8")) == [{"device_id": "123"}])

    _r = _im.run_import_mirror(_arch, _b, "pw")
    check("import: a second import skips the days that are already there",
          _r["raw_copied"] == 0 and _r["raw_skipped"] == 2 and _r["ok"] == True)

# v1.7.5.6: a day the container brings in replaces the older version of itself in the monthly backup ZIP
with _isolated_log_env("imp_backup_zip") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    cfg.RAW_DIR.mkdir(parents=True)
    cfg.RAW_BACKUP_DIR.mkdir(parents=True)
    _old_d1 = json.dumps(_day_raw(_D1, "standard"))
    (cfg.RAW_DIR / f"garmin_raw_{_D1}.json").write_text(_old_d1, encoding="utf-8")
    with zipfile.ZipFile(cfg.RAW_BACKUP_DIR / "raw_backup_2024-02.zip", "w", zipfile.ZIP_DEFLATED) as _zf_old:
        _zf_old.writestr(f"garmin_raw_{_D1}.json", _old_d1)
    _put_log({"first_day": _D1, "devices": [], "days": [
        {"date": _D1, "quality": "standard", "source": "api", "write": True}]})
    _r = _im.run_import_mirror(_arch, _b, "pw")
    check("import: the container's better day replaces the archive's older one",
          _r["ok"] == True and _r["raw_copied"] == 2
          and "heartRateValues" in json.loads((cfg.RAW_DIR / f"garmin_raw_{_D1}.json")
                                              .read_text(encoding="utf-8")).get("heart_rates", {}))
    with zipfile.ZipFile(cfg.RAW_BACKUP_DIR / "raw_backup_2024-02.zip") as _zf_new:
        _zip_names = sorted(_zf_new.namelist())
        _zip_d1 = _zf_new.read(f"garmin_raw_{_D1}.json")
    check("import: the monthly backup ZIP holds the imported version of that day, not the old one (v1.7.5.6)",
          _zip_d1 == (cfg.RAW_DIR / f"garmin_raw_{_D1}.json").read_bytes()
          and b"heartRateValues" in _zip_d1)
    check("import: the other imported day is in the same ZIP, no loose month folder is left",
          _zip_names == [f"garmin_raw_{_D1}.json", f"garmin_raw_{_D2}.json"]
          and not (cfg.RAW_BACKUP_DIR / "2024-02").exists())

with _isolated_log_env("imp_schema") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    with patch.object(normalizer, "CURRENT_SCHEMA_VERSION", 999):
        _r = _im.run_import_mirror(_arch, _b, "pw")
    check("import: schema version differs -> container summary is not used, recomputed",
          _r["ok"] == True
          and json.loads((cfg.SUMMARY_DIR / f"garmin_{_D1}.json").read_text(encoding="utf-8"))
          .get("generated_by") == "garmin_normalizer.py")

# -- the summary of a day that has export data (v1.7.6.1, Baustein 6b-2) ----------------------------------------------------
# write_day resolves the summary of a day with an aggregates file (API data win per key, the export fills the rest), so the
# summary a container brings along (fast path) is not taken as it is for such a day. raw/ always holds the container's data.
import garmin_bulk_writer as _bw_im
_HM = "ab" * 32
_AGG_M = {"user_summary": {"totalSteps": 7000}, "stress": {"averageStressLevel": 25, "maxStressLevel": 70}}


def _agg_m(day):
    assert _bw_im.write_aggregates(day, {"date": day, **_AGG_M}, [_HM]) == _bw_im.WRITTEN


def _sum_m(day):
    return json.loads((cfg.SUMMARY_DIR / f"garmin_{day}.json").read_text(encoding="utf-8"))


def _raw_m(day):
    return json.loads((cfg.RAW_DIR / f"garmin_raw_{day}.json").read_text(encoding="utf-8"))


with _isolated_log_env("imp_agg") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _agg_m(_D1)                                  # _D1 has a summary in the container (marker) and export data on this side
    _r = _im.run_import_mirror(_arch, _b, "pw")
    check("mirror import, day with export data: the import succeeds as before", _r["ok"] is True and _r["raw_copied"] == 2 and _r["errors"] == 0)
    check("mirror import, day with export data: the container's summary (fast path) is replaced by the resolved one (no marker; export steps 7000 and "
          "stress 25, the API's resting heart rate 55)",
          "marker" not in _sum_m(_D1) and _sum_m(_D1)["day"]["steps"] == 7000 and _sum_m(_D1)["stress"]["stress_avg"] == 25
          and _sum_m(_D1)["heartrate"]["resting_bpm"] == 55 and _sum_m(_D1).get("generated_by") == "garmin_normalizer.py")
    check("mirror import, day with export data: raw/ holds exactly the container's data, none of the export's sections",
          _raw_m(_D1) == _day_raw(_D1, "high", ("123", "Fenix 7")))
    check("mirror import, day without export data next to it: its summary is computed fresh as before (no export steps)",
          _sum_m(_D2)["day"]["steps"] != 7000 and _sum_m(_D2).get("generated_by") == "garmin_normalizer.py")

with _isolated_log_env("imp_agg2") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _agg_m(_D2)                                  # export data for the day that has no summary in the container only
    _r = _im.run_import_mirror(_arch, _b, "pw")
    check("mirror import, no export data for a day: the container's summary stays as it is (fast path unchanged)",
          _r["ok"] is True and _sum_m(_D1) == {"marker": "from-container", "date": _D1})
    check("mirror import, export data for a day without a container summary: the summary is resolved (the export fills the stress, 25), raw/ is the container's data",
          _sum_m(_D2)["stress"]["stress_avg"] == 25 and _raw_m(_D2) == _day_raw(_D2, "standard"))

with _isolated_log_env("imp_agg_unreadable") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _agg_m(_D1)
    _real_la = _bw_im.load_aggregates
    with patch("garmin_bulk_writer.load_aggregates",
               side_effect=lambda d: ("unreadable", None) if d == _D1 else _real_la(d)):
        _r = _im.run_import_mirror(_arch, _b, "pw")
    _ql = {e["date"]: e for e in quality._load_quality_log()["days"]}
    check("mirror import, aggregates file of a day not readable: write_day refuses, no raw file and no summary for that day, the other day is imported",
          not (cfg.RAW_DIR / f"garmin_raw_{_D1}.json").exists() and not (cfg.SUMMARY_DIR / f"garmin_{_D1}.json").exists())
    # F-6 (fixed in v1.7.6.1): a day that write_day did not write is an error, not a copied day, and leaves no quality-log entry
    check("mirror import, aggregates file not readable: the day counts as an error, the run is not ok, the other day is copied",
          _r["ok"] is False and _r["raw_copied"] == 1 and _r["errors"] == 1
          and (cfg.RAW_DIR / f"garmin_raw_{_D2}.json").exists())
    check("mirror import, aggregates file not readable: the day gets no quality-log entry (the other day does)",
          _D1 not in _ql and _D2 in _ql and _ql[_D2]["write"] is True)

# -- error paths inside one import -------------------------------------------------------
_D3, _D4, _D5 = "2024-02-03", "2024-02-04", "2024-02-05"
_BAD_DATE = "2024-13-45"
_err_c = _M4H / "errors.gla"
_craft_container(_err_c, _mirror_sections(
    days=[(_D1, "high", "api"), (_D3, "high", "api"), (_D4, "high", "api"),
          (_D5, "high", "api"), (_BAD_DATE, "high", "api")],
    raws={_D1: _day_raw(_D1), _D4: b"{not json", _D5: _day_raw(_D5), _BAD_DATE: _day_raw(_BAD_DATE)},
    # _D3 is listed in the quality log but has no raw bytes in the container
    summaries={_D5: b"{not json"},
))
with _isolated_log_env("imp_errors") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _r = _im.run_import_mirror(_err_c, _b, "pw")
    check("import: good days are imported even when other days fail",
          _r["raw_copied"] == 2 and (cfg.RAW_DIR / f"garmin_raw_{_D1}.json").exists()
          and (cfg.RAW_DIR / f"garmin_raw_{_D5}.json").exists())
    check("import: missing raw bytes, unparseable raw and an invalid date count as errors",
          _r["errors"] == 3 and _r["ok"] == False)
    check("import: unparseable summary in the container -> summary is recomputed",
          json.loads((cfg.SUMMARY_DIR / f"garmin_{_D5}.json").read_text(encoding="utf-8"))
          .get("generated_by") == "garmin_normalizer.py")
    _ql = {e["date"] for e in quality._load_quality_log()["days"]}
    check("import: failed days get no quality log entry", _D3 not in _ql and _D4 not in _ql)
    # Fixed contract (ROADMAP v1.7.4.3, Fall 2): the date is validated before
    # write_day() — an invalid date leaves neither a raw nor a summary file.
    check("import: an invalid date leaves no raw file behind",
          not (cfg.RAW_DIR / f"garmin_raw_{_BAD_DATE}.json").exists())
    check("import: ... no summary file either, and no quality log entry",
          not (cfg.SUMMARY_DIR / f"garmin_{_BAD_DATE}.json").exists() and _BAD_DATE not in _ql)

# a wrong password in a dry run, and an unexpected error while writing one day
_r = _im.run_import_mirror(_arch, _M4H, "wrong password", dry_run=True)
check("import dry run: wrong password -> ok False with the reason, nothing to copy",
      _r["ok"] == False and _r["raw_to_copy"] == 0 and "HMAC" in _r["error"])
with _isolated_log_env("imp_pipeline") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    with patch.object(sys.modules["garmin_writer"], "write_day", side_effect=RuntimeError("disk exploded")):
        _r = _im.run_import_mirror(_arch, _b, "pw")
    check("import: an unexpected error while writing a day is counted, the import goes on",
          _r["raw_copied"] == 0 and _r["errors"] == 2 and _r["ok"] == False)
    check("import: days that failed unexpectedly get no quality log entry",
          quality._load_quality_log()["days"] == [])

# direct calls for the branches the full import cannot reach
with _isolated_log_env("imp_direct") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _c, _e = _im._import_context_from_bytes({}, ["context_data/x/raw/a.json"], _b)
    check("import context: bytes missing from the container -> counted as error",
          (_c, _e) == (0, 1))
    _c, _e = _im._import_context_from_bytes(
        {"context_data/x/raw/a.json": b"{not json"}, ["context_data/x/raw/a.json"], _b)
    check("import context: file that is not JSON -> counted as error", (_c, _e) == (0, 1))
    with patch.object(_ctx_writer, "write_file", return_value=False):
        _c, _e = _im._import_context_from_bytes(
            {"context_data/x/raw/a.json": b"{}"}, ["context_data/x/raw/a.json"], _b)
    check("import context: writer reporting failure -> counted as error", (_c, _e) == (0, 1))

    _c, _e = _im._import_source_from_bytes({}, [_SRC1], _b)
    check("import source: bytes missing from the container -> counted as error", (_c, _e) == (0, 1))
    _c, _e = _im._import_source_from_bytes({_SRC1: b"{not json"}, [_SRC1], _b)
    check("import source: file that is not JSON -> counted as error", (_c, _e) == (0, 1))
    _sw_mod = sys.modules["garmin_source_writer"]
    with patch.object(_sw_mod, "write_source", return_value=False):
        _c, _e = _im._import_source_from_bytes({_SRC1: b"{}"}, [_SRC1], _b)
    check("import source: writer reporting failure -> counted as error", (_c, _e) == (0, 1))

    _cp, _sk, _er = _im._import_raw_from_bytes({}, [{"quality": "high"}], 0, {"days": []}, quality, True)
    check("import raw: an order entry without a date -> counted as error",
          (_cp, _sk, _er) == (0, 0, 1))
    _cp, _sk, _er = _im._import_raw_folder(_b / "no_folder", _b, [{"quality": "high"}], 0,
                                           {"days": []}, quality)
    check("folder import raw: an order entry without a date -> counted as error",
          (_cp, _sk, _er) == (0, 0, 1))

    _im._restore_device_table({}, _b)
    check("restore device_table: not in the container -> nothing written, no crash",
          not (_b / "garmin_data" / "log" / "device_table.json").exists())
    with patch.object(Path, "write_bytes", side_effect=OSError("disk full")):
        _im._restore_device_table({"garmin_data/log/device_table.json": b"[]"}, _b)
    check("restore device_table: write failure -> no crash", True)

# -- A container path that climbs out of base_dir aborts the whole import ---------------
# (ROADMAP v1.7.4.3, Fall 1: fail closed, a rejected path is a security signal,
# not an ordinary data error).
_evil = _M4H / "evil.gla"
_craft_container(_evil, _mirror_sections(
    days=[], context={"context_data/../../escaped_probe.json": _jb({"x": 1})}))
with _isolated_log_env("imp_escape") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _archive = _b / "archive"
    _archive.mkdir()
    _r = _im.run_import_mirror(_evil, _archive, "pw")
    check("import: a container path that climbs out of base_dir aborts the whole import",
          _r["ok"] == False and bool(_r.get("error")))
    check("import: ... no context copy is reported",
          "context_copied" not in _r or _r.get("context_copied", 0) == 0)
    check("import: ... and the file was not written outside base_dir",
          not (_b / "escaped_probe.json").exists())

# -- Neu: Abbruch des gesamten Imports bei Fall 1 — ein gültiger raw-Tag im selben
# Container darf nicht importiert werden, wenn ein anderer Eintrag einen
# Path-Traversal-Versuch enthält (ROADMAP v1.7.4.3, Fall 1, Architektur-Entscheidung
# "fail closed" statt "einen Fehler zählen und weitermachen").
_evil_mixed = _M4H / "evil_mixed.gla"
_craft_container(_evil_mixed, _mirror_sections(
    days=[(_D1, "high", "bulk")],
    raws={_D1: _day_raw(_D1, "high")},
    context={"context_data/../../escaped_probe2.json": _jb({"x": 1})}))
with _isolated_log_env("imp_escape_abort_all") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _archive = _b / "archive"
    _archive.mkdir()
    _r = _im.run_import_mirror(_evil_mixed, _archive, "pw")
    check("new: a rejected path aborts the whole import (ok False, error set)",
          _r["ok"] == False and bool(_r.get("error")))
    check("new: ... the valid raw day from the same run was not imported",
          _r.get("raw_copied", 0) == 0
          and not (_archive / "garmin_data" / "raw" / f"garmin_raw_{_D1}.json").exists())
    check("new: ... and the escaped file was not written outside base_dir",
          not (_b / "escaped_probe2.json").exists())

# -- Neu: ein bösartiger Pfad in den SOURCE-Daten löst denselben
# Gesamtabbruch aus wie bei Context (ROADMAP v1.7.4.3, Fall 1) -----------
_evil_src = _M4H / "evil_src.gla"
_craft_container(_evil_src, _mirror_sections(
    days=[(_D1, "high", "bulk")],
    raws={_D1: _day_raw(_D1, "high")},
    # garmin_data/source/ is two levels deep — it takes three '../' to actually
    # climb out of base_dir (two would only resolve back to base_dir itself).
    source={"garmin_data/source/../../../escaped_source_probe.json": _jb({"x": 1})}))
with _isolated_log_env("imp_escape_src") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _archive = _b / "archive"
    _archive.mkdir()
    _r = _im.run_import_mirror(_evil_src, _archive, "pw")
    check("new: a malicious SOURCE path aborts the whole import (ok False, error set)",
          _r["ok"] == False and bool(_r.get("error")))
    check("new: ... no raw day from the same run was written",
          _r.get("raw_copied", 0) == 0
          and not (_archive / "garmin_data" / "raw" / f"garmin_raw_{_D1}.json").exists())
    check("new: ... and the escaped file was not written outside base_dir",
          not (_b / "escaped_source_probe.json").exists())

# -- Neu: derselbe Abbruch gilt auch für dry_run=True (GUI-Vorlauf) -------
with _isolated_log_env("imp_escape_dry") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _archive = _b / "archive"
    _archive.mkdir()
    _r = _im.run_import_mirror(_evil, _archive, "pw", dry_run=True)
    check("new: dry_run also aborts on a rejected path (ok False, error set)",
          _r["ok"] == False and bool(_r.get("error")))
    check("new: ... nothing is written in dry_run (no file outside base_dir)",
          not (_b / "escaped_probe.json").exists())

# -- F-23 (v1.7.6.11.1): a path that names a Windows device (NUL, CON, COM1, ...) is refused like a way up:
# the whole import stops, in the context and in the source section, in the run and in the preview ----------
for _kind, _sections, _name in (
    ("context", dict(context={"context_data/NUL": _jb({"x": 1})}), "dev_ctx"),
    ("context (extension, other case)", dict(context={"context_data/Com1.json": _jb({"x": 1})}), "dev_ctx2"),
    ("source", dict(source={"garmin_data/source/aux.json": _jb({"x": 1})}), "dev_src"),
):
    _dev = _M4H / f"{_name}.gla"
    _craft_container(_dev, _mirror_sections(days=[(_D1, "high", "bulk")], raws={_D1: _day_raw(_D1, "high")}, **_sections))
    with _isolated_log_env(f"imp_{_name}") as _b:
        cfg.SUMMARY_DIR = _b / "summary"
        _archive = _b / "archive"
        _archive.mkdir()
        _r = _im.run_import_mirror(_dev, _archive, "pw")
        check(f"F-23: a device name in the {_kind} section aborts the whole import (ok False, error names the path)",
              _r["ok"] == False and "device" in (_r.get("error") or "") and _r.get("raw_copied", 0) == 0)
        check("F-23: ... the valid raw day of the same run is not imported",
              not (_archive / "garmin_data" / "raw" / f"garmin_raw_{_D1}.json").exists())
        _r = _im.run_import_mirror(_dev, _archive, "pw", dry_run=True)
        check("F-23: ... the preview aborts as well", _r["ok"] == False and bool(_r.get("error")))

# -- legacy folder import ----------------------------------------------------------------
def _mirror_folder(root, days, raw_for=(), context=(), meta=True, qlog=True):
    root.mkdir(parents=True)
    if meta:
        (root / "mirror_meta.json").write_text(json.dumps({"gla_version": "test"}), encoding="utf-8")
    if qlog:
        (root / "garmin_data" / "log").mkdir(parents=True)
        (root / "garmin_data" / "log" / "quality_log.json").write_text(
            json.dumps({"days": [{"date": d, "quality": q, "source": s} for d, q, s in days]}),
            encoding="utf-8")
    for d in raw_for:
        p = root / "garmin_data" / "raw" / d / f"garmin_raw_{d}.json"
        p.parent.mkdir(parents=True)
        p.write_text(json.dumps(_day_raw(d, "high")), encoding="utf-8")
    for sub, name, data in context:
        p = root / "context_data" / sub / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data), encoding="utf-8")


with _isolated_log_env("imp_agg_unreadable_folder") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _mirror_folder(_M4H / "f_unreadable", days=[(_D1, "high", "api"), (_D2, "high", "api")], raw_for=[_D1, _D2])
    _agg_m(_D1)
    _real_la = _bw_im.load_aggregates
    with patch("garmin_bulk_writer.load_aggregates",
               side_effect=lambda d: ("unreadable", None) if d == _D1 else _real_la(d)):
        _r = _im.run_import_mirror(_M4H / "f_unreadable", _b, "")
    _ql = {e["date"]: e for e in quality._load_quality_log()["days"]}
    check("folder import, aggregates file of a day not readable: the day counts as an error, the run is not ok, the other day is copied",
          _r["ok"] is False and _r["raw_copied"] == 1 and _r["errors"] == 1
          and not (cfg.RAW_DIR / f"garmin_raw_{_D1}.json").exists() and (cfg.RAW_DIR / f"garmin_raw_{_D2}.json").exists())
    check("folder import, aggregates file not readable: the day gets no quality-log entry (the other day does)",
          _D1 not in _ql and _D2 in _ql and _ql[_D2]["write"] is True)

with _isolated_log_env("imp_folder") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _no_meta = _M4H / "f_nometa"
    _mirror_folder(_no_meta, [], meta=False)
    _r = _im._run_import_folder(_no_meta, _b, dry_run=False)
    check("folder import: mirror_meta.json missing -> error says so",
          _r["ok"] == False and "mirror_meta.json" in _r["error"])
    _r = _im._run_import_folder(_no_meta, _b, dry_run=True)
    check("folder import: mirror_meta.json missing in dry run -> ok False",
          _r["ok"] == False and _r["raw_to_copy"] == 0)
    _no_q = _M4H / "f_noqlog"
    _mirror_folder(_no_q, [], qlog=False)
    _r = _im._run_import_folder(_no_q, _b, dry_run=False)
    check("folder import: quality_log missing -> error says so",
          _r["ok"] == False and "quality_log" in _r["error"])
    _r = _im._run_import_folder(_no_q, _b, dry_run=True)
    check("folder import: quality_log missing in dry run -> ok False", _r["ok"] == False)

    _fold = _M4H / "f_good"
    _mirror_folder(_fold,
                   days=[(_D1, "high", "api"), (_D2, "high", "bulk"), (_BAD_DATE, "high", "api")],
                   raw_for=[_D1, _BAD_DATE],     # _D2 has no raw file in the folder
                   context=[("weather/raw", "2024-02-01.json", {"temp": 7}),
                            ("pollen/raw", "2024-02-01.json", {"birch": 1})])
    _r = _im.run_import_mirror(_fold, _b, "", dry_run=True)
    check("folder import dry run: counts days and context files, writes nothing",
          _r["ok"] == True and _r["raw_to_copy"] == 3 and _r["context_to_copy"] == 2
          and not cfg.RAW_DIR.exists())
    _r = _im.run_import_mirror(_fold, _b, "")
    check("folder import: day with files is imported, context files are copied",
          _r["raw_copied"] == 1 and _r["context_copied"] == 2
          and (cfg.RAW_DIR / f"garmin_raw_{_D1}.json").exists()
          and json.loads((_b / "context_data" / "weather" / "raw" / "2024-02-01.json")
                         .read_text(encoding="utf-8")) == {"temp": 7})
    check("folder import: a day without raw file and an invalid date count as errors",
          _r["errors"] == 2 and _r["ok"] == False)
    # Fixed contract (ROADMAP v1.7.4.3, Fall 2): same fix as the container import —
    # the date is validated before write_day(), so an invalid date leaves no raw file.
    check("folder import: an invalid date leaves no raw file behind",
          not (cfg.RAW_DIR / f"garmin_raw_{_BAD_DATE}.json").exists()
          and _BAD_DATE not in {e["date"] for e in quality._load_quality_log()["days"]})

    check("folder import: context delta lists only existing sub folders",
          len(_im._analyse_context_delta(_fold, _b)) == 2)
    with patch.object(_ctx_writer, "write_file", return_value=False):
        _c, _e = _im._import_context_folder(_fold, _b, _im._analyse_context_delta(_fold, _b))
    check("folder import: context writer failing -> counted as errors", (_c, _e) == (0, 2))
    _bad_ctx = _M4H / "f_badctx"
    _mirror_folder(_bad_ctx, [], context=[])
    (_bad_ctx / "context_data" / "weather" / "raw").mkdir(parents=True)
    (_bad_ctx / "context_data" / "weather" / "raw" / "x.json").write_text("{not json", encoding="utf-8")
    _c, _e = _im._import_context_folder(_bad_ctx, _b, _im._analyse_context_delta(_bad_ctx, _b))
    check("folder import: context file that is not JSON -> counted as error", (_c, _e) == (0, 1))

    _warn_fold = _M4H / "f_version"
    _mirror_folder(_warn_fold, [])
    sys.modules["version"].APP_VERSION = "9.9.9"
    _r = _im.run_import_mirror(_warn_fold, _b, "", dry_run=True)
    sys.modules["version"].APP_VERSION = "test"
    check("folder import: other GLA version -> warning names both versions",
          "test" in _r["version_warning"] and "9.9.9" in _r["version_warning"])

with _isolated_log_env("imp_agg_folder") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _agg_m(_D1)
    _fold_agg = _M4H / "f_agg"
    _mirror_folder(_fold_agg, days=[(_D1, "high", "api")], raw_for=[_D1])
    _r = _im.run_import_mirror(_fold_agg, _b, "")
    check("folder import, day with export data: resolved summary (export steps 7000, stress 25, API resting heart rate 55), raw/ only the folder's data",
          _r["ok"] is True and _r["raw_copied"] == 1 and _sum_m(_D1)["day"]["steps"] == 7000 and _sum_m(_D1)["stress"]["stress_avg"] == 25
          and _sum_m(_D1)["heartrate"]["resting_bpm"] == 55 and _raw_m(_D1) == _day_raw(_D1, "high"))

# ══════════════════════════════════════════════════════════════════════════════
#  4h2. garmin_import_mirror — exact failure results, version and schema decisions,
#       loops that must go on after a bad entry, skip_backup, small helpers
#       (v1.7.4.0.3). Closes the survivors of the mutation test.
# ══════════════════════════════════════════════════════════════════════════════
section("4h2. garmin_import_mirror — exact results, decisions, loops")


class _IMLog:
    """Stands in for _im.log and records (level, message)."""
    def __init__(self):
        self.calls = []

    def _add(self, level, msg):
        self.calls.append((level, msg))

    def error(self, msg, *a, **k):
        self._add("error", msg)

    def warning(self, msg, *a, **k):
        self._add("warning", msg)

    def info(self, msg, *a, **k):
        self._add("info", msg)

    def debug(self, msg, *a, **k):
        self._add("debug", msg)


def _im_logged(fn, *args, **kwargs):
    real, rec = _im.log, _IMLog()
    _im.log = rec
    try:
        return fn(*args, **kwargs), rec.calls
    finally:
        _im.log = real


def _no_error(res):
    return {k: v for k, v in res.items() if k != "error"}


_FAIL_RAW = {"raw_copied": 0, "raw_skipped": 0, "context_copied": 0, "errors": 1, "ok": False}
_FAIL_DRY = {"raw_to_copy": 0, "context_to_copy": 0, "version_warning": "", "ok": False}

# -- 1. exact failure results --------------------------------------------------------------------
_unk = _M4H / "folder_plain"
_r = _im.run_import_mirror(_unk, _M4H, "pw")
check("4h2 unknown source: exact result",
      _r == {**_FAIL_RAW, "error": f"Not a recognised mirror source: {_unk}"})
_r = _im.run_import_mirror(_unk, _M4H, "pw", dry_run=True)
check("4h2 unknown source, dry run: exact result",
      _r == {**_FAIL_DRY, "error": f"Not a recognised mirror source: {_unk}"})
_r = _im.run_import_mirror(_arch, _M4H, "wrong password")
check("4h2 wrong password: exact result, reason names the HMAC",
      _no_error(_r) == _FAIL_RAW and "HMAC" in _r["error"])
_r = _im.run_import_mirror(_arch, _M4H, "wrong password", dry_run=True)
check("4h2 wrong password, dry run: exact result",
      _no_error(_r) == _FAIL_DRY and "HMAC" in _r["error"])

with _isolated_log_env("imp2_fail") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _nm = _M4H / "f2_nometa"
    _mirror_folder(_nm, [], meta=False)
    _r = _im._run_import_folder(_nm, _b, dry_run=False)
    check("4h2 folder without mirror_meta.json: exact result",
          _no_error(_r) == _FAIL_RAW and _r["error"].startswith("cannot read mirror_meta.json"))
    _r = _im._run_import_folder(_nm, _b, dry_run=True)
    check("4h2 folder without mirror_meta.json, dry run: exact result",
          _no_error(_r) == _FAIL_DRY and _r["error"].startswith("cannot read mirror_meta.json"))
    _nq = _M4H / "f2_noqlog"
    _mirror_folder(_nq, [], qlog=False)
    (_nq / "mirror_meta.json").write_text(json.dumps({"gla_version": "old"}), encoding="utf-8")
    _r = _im.run_import_mirror(_nq, _b, "")
    check("4h2 folder without quality_log: exact result",
          _no_error(_r) == _FAIL_RAW and _r["error"].startswith("cannot read mirror quality_log"))
    _r = _im.run_import_mirror(_nq, _b, "", dry_run=True)
    check("4h2 folder without quality_log, dry run: version warning is carried along",
          _no_error(_r) == {**_FAIL_DRY, "version_warning":
                            "Mirror was created with GLA vold, local version is vtest. Import will proceed."}
          and _r["error"].startswith("cannot read mirror quality_log"))

    # -- 2. a clean folder import ----------------------------------------------------------------
    _cl = _M4H / "f2_clean"
    _mirror_folder(_cl, [(_D1, "high", "api")], raw_for=[_D1],
                   context=[("weather/raw", "a.json", {"t": 1})])
    _r = _im.run_import_mirror(_cl, _b, "")
    check("4h2 clean folder import: exact result, ok True",
          _r == {"raw_copied": 1, "raw_skipped": 0, "context_copied": 1, "errors": 0, "ok": True})

# -- 3. version warning ------------------------------------------------------------------------------
check("4h2 version warning: same version -> empty, exact text otherwise",
      _im._build_version_warning({"gla_version": "test"}) == ""
      and _im._build_version_warning({"gla_version": "1.2.3"})
      == "Mirror was created with GLA v1.2.3, local version is vtest. Import will proceed."
      and _im._build_version_warning({})
      == "Mirror was created with GLA vunknown, local version is vtest. Import will proceed.")
_vf = _M4H / "f2_ver"


def _folder_with_version(root, ver):
    shutil.rmtree(root, ignore_errors=True)
    _mirror_folder(root, [])
    (root / "mirror_meta.json").write_text(json.dumps({"gla_version": ver}), encoding="utf-8")


with _isolated_log_env("imp2_ver") as _b:
    _folder_with_version(_vf, "test")
    check("4h2 folder: equal version (read from JSON) -> no warning",
          _im.run_import_mirror(_vf, _b, "", dry_run=True)["version_warning"] == "")
    sys.modules["version"].APP_VERSION = "zzz"
    _folder_with_version(_vf, "aaa")
    check("4h2 folder: mirror version lower than local -> warning with exact text",
          _im.run_import_mirror(_vf, _b, "", dry_run=True)["version_warning"]
          == "Mirror was created with GLA vaaa, local version is vzzz. Import will proceed.")
    sys.modules["version"].APP_VERSION = "test"
    _real_version = sys.modules["version"]
    sys.modules["version"] = _types4.ModuleType("version")     # no APP_VERSION at all
    try:
        _folder_with_version(_vf, "aaa")
        _rf = _im.run_import_mirror(_vf, _b, "", dry_run=True)
        _rc = _im.run_import_mirror(_arch, _b, "pw", dry_run=True)
        _bw = _im._build_version_warning({"gla_version": "x"})
    finally:
        sys.modules["version"] = _real_version
    check("4h2 version module without APP_VERSION: no warning, no crash (folder and container)",
          _rf["ok"] is True and _rf["version_warning"] == ""
          and _rc["ok"] is True and _rc["version_warning"] == "" and _bw == "")

# -- 4. schema decision ----------------------------------------------------------------------------------
_FASTPATH_D1 = {"marker": "from-container", "date": _D1}


def _summary_d1(_b):
    return json.loads((cfg.SUMMARY_DIR / f"garmin_{_D1}.json").read_text(encoding="utf-8"))


with _isolated_log_env("imp2_schema_low") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    with patch.object(normalizer, "CURRENT_SCHEMA_VERSION", 1):
        _r = _im.run_import_mirror(_arch, _b, "pw")
    check("4h2 schema: container schema newer than local -> summary recomputed, not taken",
          _r["ok"] is True and _summary_d1(_b) != _FASTPATH_D1
          and _summary_d1(_b).get("generated_by") == "garmin_normalizer.py")
with _isolated_log_env("imp2_schema_missing") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _stub_norm = _types4.ModuleType("garmin_normalizer")        # has no CURRENT_SCHEMA_VERSION
    _stub_norm.summarize = normalizer.summarize
    with patch.dict(sys.modules, {"garmin_normalizer": _stub_norm}):
        _r = _im.run_import_mirror(_arch, _b, "pw")
    check("4h2 schema: local schema version cannot be read -> summary recomputed",
          _r["ok"] is True and _summary_d1(_b) != _FASTPATH_D1)
with _isolated_log_env("imp2_schema_order") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    import garmin_container as _gcx
    with patch.object(_gcx, "fulfill_order", wraps=_gcx.fulfill_order) as _spy:
        _im.run_import_mirror(_arch, _b, "pw")
    _order_ok = _spy.call_args[0][2]
with _isolated_log_env("imp2_schema_order2") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    with patch.object(_gcx, "fulfill_order", wraps=_gcx.fulfill_order) as _spy2, \
         patch.object(normalizer, "CURRENT_SCHEMA_VERSION", 999):
        _im.run_import_mirror(_arch, _b, "pw")
    _order_bad = _spy2.call_args[0][2]
check("4h2 order: matching schema asks for raw, summary, context, source, device table",
      set(_order_ok) == {"raw", "summary", "context", "source", "quality_log"}
      and _order_ok["summary"] == [f"garmin_data/summary/garmin_{d}.json" for d in (_D1, _D2)]
      and _order_ok["quality_log"] == ["garmin_data/log/device_table.json"])
check("4h2 order: other schema -> no summary is requested",
      set(_order_bad) == {"raw", "context", "source", "quality_log"})

# -- 5. detect_source -----------------------------------------------------------------------------------------
with patch.object(_gcx, "is_container", side_effect=RuntimeError("probe failed")):
    check("4h2 detect_source: failing container check -> falls back to the folder check",
          _im.detect_source(_M4H / "folder_ok") == "folder"
          and _im.detect_source(_M4H / "folder_plain") == "unknown")
check("4h2 detect_source: a path that is not a path -> 'unknown', no crash",
      _im.detect_source(12345) == "unknown" and _im.detect_source(None) == "unknown")

# -- 6. delta rules: unknown quality labels rank lowest -----------------------------------------------------------
def _delta(src_q, dst_q):
    s = {"days": [{"date": "2024-05-01", **({"quality": src_q} if src_q else {})}]}
    d = {"days": [{"date": "2024-05-01", **({"quality": dst_q} if dst_q else {})}]}
    c, k = _im._analyse_raw_delta(s, d)
    return len(c), k


check("4h2 delta: unknown vs failed -> skipped (equal rank)", _delta("weird", "failed") == (0, 1))
check("4h2 delta: failed vs unknown -> skipped (equal rank)", _delta("failed", "weird") == (0, 1))
check("4h2 delta: standard vs unknown -> copied", _delta("standard", "weird") == (1, 0))
check("4h2 delta: unknown vs standard -> skipped", _delta("weird", "standard") == (0, 1))
check("4h2 delta: no quality label on either side counts as failed -> skipped",
      _delta(None, None) == (0, 1))
check("4h2 delta: high vs missing label -> copied", _delta("high", None) == (1, 0))

with _isolated_log_env("imp2_ctxdelta") as _b:
    (_b / "context_data" / "weather" / "raw").mkdir(parents=True)
    (_b / "context_data" / "weather" / "raw" / "there.json").write_text("{}", encoding="utf-8")
    _paths = ["context_data/weather/raw/there.json", "context_data/weather/raw/new.json"]
    _o, _c = _im_logged(_im._analyse_context_delta_container, _paths, _b)
    check("4h2 context delta (container): all files are ordered, only an existing one is logged as overwrite",
          _o == _paths
          and ("debug", "  import_mirror: context overwrite — 'context_data/weather/raw/there.json'") in _c
          and not any("new.json" in m for _, m in _c if "overwrite" in m))

# -- 7. loops go on after a bad entry -------------------------------------------------------------------------------
_GOOD_SRC = b'{"heart_rates": {"x": 1}}'
with _isolated_log_env("imp2_loops") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _SRC_A = "garmin_data/source/garmin_source_2024-06-01.json"
    _SRC_B = "garmin_data/source/garmin_source_2024-06-02.json"
    _res, _calls = _im_logged(_im._import_source_from_bytes,
                              {_SRC_B: b"{not json", _SRC1: _GOOD_SRC}, [_SRC_A, _SRC_B, _SRC1], _b)
    check("4h2 source import: missing bytes and bad JSON do not stop the next file",
          _res == (1, 2) and (cfg.SOURCE_DIR / "garmin_source_2024-02-01.json").exists())
    check("4h2 source import: summary line with the counts is logged",
          ("info", "  import_mirror: source import done — 1 written, 2 errors") in _calls)
    _res, _calls = _im_logged(_im._import_source_from_bytes, {}, [], _b)
    check("4h2 source import: nothing to import -> (0, 0), no summary line",
          _res == (0, 0) and not any("source import done" in m for _, m in _calls))
    _res = _im._import_source_from_bytes({5: b"{}", _SRC1: _GOOD_SRC}, [5, _SRC1], _b)
    check("4h2 source import: an entry that is not a file name is one error, the next one still goes through",
          _res == (1, 1))

    _CT_OK = "context_data/x/raw/ok.json"
    _res = _im._import_context_from_bytes({_CT_OK: b'{"a": 1}'}, ["context_data/x/raw/missing.json", _CT_OK], _b)
    check("4h2 context import: missing bytes do not stop the next file",
          _res == (1, 1) and json.loads((_b / _CT_OK).read_text(encoding="utf-8")) == {"a": 1})

    _fl = {f"garmin_data/raw/garmin_raw_{_D1}.json": _jb(_day_raw(_D1)),
           f"garmin_data/raw/garmin_raw_{_BAD_DATE}.json": _jb(_day_raw(_BAD_DATE))}
    _res = _im._import_raw_from_bytes(_fl, [{"quality": "high"}, {"date": _D1, "quality": "high"}],
                                      0, {"days": []}, quality, True)
    check("4h2 raw import: an entry without a date does not stop the next day", _res == (1, 0, 1))
    _res, _calls = _im_logged(_im._import_raw_from_bytes, _fl,
                              [{"date": _BAD_DATE, "quality": "high"}, {"date": _D1, "quality": "high"}],
                              3, {"days": []}, quality, True)
    check("4h2 raw import: an invalid date is one error, the next day goes through, skipped count passed on",
          _res == (1, 3, 1))
    check("4h2 raw import: invalid date is logged as such, not as a pipeline error",
          any(lv == "warning" and "invalid date '2024-13-45'" in m for lv, m in _calls)
          and not any("pipeline error" in m for _, m in _calls))

    _fold2 = _M4H / "f2_loop"
    shutil.rmtree(_fold2, ignore_errors=True)
    _mirror_folder(_fold2, [], raw_for=[_D2])
    _res = _im._import_raw_folder(_fold2, _b, [{"quality": "high"}, {"date": _D2, "quality": "high"}],
                                  4, {"days": []}, quality)
    check("4h2 folder raw import: an entry without a date does not stop the next day, skipped passed on",
          _res == (1, 4, 1))
    _only_pollen = _M4H / "f2_pollen"
    shutil.rmtree(_only_pollen, ignore_errors=True)
    _mirror_folder(_only_pollen, [], context=[("pollen/raw", "a.json", {"x": 1})])
    _o = _im._analyse_context_delta(_only_pollen, _b)
    check("4h2 folder context delta: a missing first sub folder does not hide the later ones",
          len(_o) == 1 and _o[0][0].name == "a.json" and "pollen" in str(_o[0][1]))

# -- 9. skip_backup: per day without backup, one backup at the end -------------------------------------------------------
with _isolated_log_env("imp2_skip") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    with patch.object(quality, "_save_quality_log", wraps=quality._save_quality_log) as _sv:
        _im.run_import_mirror(_arch, _b, "pw")
    _kw = [c.kwargs for c in _sv.call_args_list]
    check("4h2 skip_backup (container): every day saved with skip_backup=True, final save without",
          _kw == [{"skip_backup": True}, {"skip_backup": True}, {}])
with _isolated_log_env("imp2_skip_f") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _fs = _M4H / "f2_skip"
    shutil.rmtree(_fs, ignore_errors=True)
    _mirror_folder(_fs, [(_D1, "high", "api"), (_D2, "high", "api")], raw_for=[_D1, _D2])
    with patch.object(quality, "_save_quality_log", wraps=quality._save_quality_log) as _sv:
        _im.run_import_mirror(_fs, _b, "")
    _kw = [c.kwargs for c in _sv.call_args_list]
    check("4h2 skip_backup (folder): every day saved with skip_backup=True, final save without",
          _kw == [{"skip_backup": True}, {"skip_backup": True}, {}])

# -- 10. device table restore, 11. device extraction ------------------------------------------------------------------------
with _isolated_log_env("imp2_dt") as _b:
    _DT = "garmin_data/log/device_table.json"
    _, _c1 = _im_logged(_im._restore_device_table, {_DT: b"[1]"}, _b)
    _, _c2 = _im_logged(_im._restore_device_table, {_DT: b"[2]"}, _b)
    check("4h2 restore device_table: a second restore into the existing folder replaces the file",
          (_b / "garmin_data" / "log" / "device_table.json").read_bytes() == b"[2]")
    check("4h2 restore device_table: success is logged, absence is logged as skipped",
          ("info", "  import_mirror: device_table.json restored") in _c1
          and ("info", "  import_mirror: device_table.json restored") in _c2
          and ("debug", "  import_mirror: device_table.json not in container — skipped")
          in _im_logged(_im._restore_device_table, {}, _b)[1])
check("4h2 _extract_device: with two recorded devices the first one wins",
      _im._extract_device({"training_status": {"mostRecentTrainingStatus": {"recordedDevices": [
          {"deviceId": 1, "deviceName": "A"}, {"deviceId": 2, "deviceName": "B"}]}}}) == ("1", "A"))

# -- 12. the bulk store in the container (v1.7.6.2, Baustein 4c) ------------------------------------------------------------
# Bytes of day files and an original come from the real writer in a store of their own; the containers are hand-built with
# the sections bulk and bulk_source. XD exists only as export data (quality log: write False, no raw file in the container).
import hashlib as _hl_im
import garmin_bulk_normalizer as _nz_im

_XD = "2024-02-03"                       # the day of the plan below (its values lie inside the plan's window)
_HM2 = "cd" * 32
_OPAQUE = b"fit-original-bytes"
_OH = _hl_im.sha256(_OPAQUE).hexdigest()
_P_RAW = lambda name: f"garmin_data/bulk/raw/{name}"
_REL_XD_I = _P_RAW(f"{cfg.BULK_FILE_PREFIX}{_XD}.json")
_REL_XD_A = f"garmin_data/bulk/aggregates/{cfg.BULK_AGG_FILE_PREFIX}{_XD}.json"
_REL_D1_A = f"garmin_data/bulk/aggregates/{cfg.BULK_AGG_FILE_PREFIX}{_D1}.json"
_REL_OR = f"garmin_data/bulk/source/{_OH[:2]}/{_OH}.fit"


def _make_bulk_bytes():
    """{'small','full','agg_xd','agg_d1'} -> bytes of the files the writer makes for XD and D1."""
    out = {}
    with _isolated_log_env("imp_bulk_src"):
        plan = _nz_im.DayPlan(_XD, 1706914800, 1707001200, 1.0, 1.0, False, "prev_day_end")
        vals = [[1706950800000, 61], [1706950860000, 62], [1706950920000, 63]]
        assert _bw_im.write_day(plan, _nz_im.DaySamples(_XD, vals, [_HM], 0, 0)) == _bw_im.WRITTEN
        out["small"] = (cfg.BULK_RAW_DIR / f"{cfg.BULK_FILE_PREFIX}{_XD}.json").read_bytes()
        assert _bw_im.write_day(plan, _nz_im.DaySamples(_XD, vals, [_HM, _HM2], 0, 0)) == _bw_im.WRITTEN
        out["full"] = (cfg.BULK_RAW_DIR / f"{cfg.BULK_FILE_PREFIX}{_XD}.json").read_bytes()
        _agg_m(_XD)
        _agg_m(_D1)
        out["agg_xd"] = (cfg.BULK_AGG_DIR / f"{cfg.BULK_AGG_FILE_PREFIX}{_XD}.json").read_bytes()
        out["agg_d1"] = (cfg.BULK_AGG_DIR / f"{cfg.BULK_AGG_FILE_PREFIX}{_D1}.json").read_bytes()
    return out


_BB = _make_bulk_bytes()
_E_XD = {"date": _XD, "quality": "standard", "source": "bulk", "write": False, "fields": {"day": True}}
_E_D1 = {"date": _D1, "quality": "high", "source": "api", "write": True}


def _bulk_container(path, entries, raws=None, summaries=None, bulk=None, originals=None):
    sec = _mirror_sections(days=[], raws=raws, summaries=summaries)
    sec["quality_log"]["garmin_data/log/quality_log.json"] = _jb({"days": entries})
    sec["bulk"] = dict(bulk or {})
    sec["bulk_source"] = dict(originals or {})
    _craft_container(path, sec)


_BULK_ALL = {_REL_XD_I: _BB["small"], _REL_XD_A: _BB["agg_xd"], _REL_D1_A: _BB["agg_d1"]}
_bulk_gla = _M4H / "bulk.gla"
_bulk_container(_bulk_gla, [_E_XD, _E_D1], raws={_D1: _day_raw(_D1, "high")},
                summaries={_D1: {"marker": "from-container", "date": _D1}},
                bulk=_BULK_ALL, originals={_REL_OR: _OPAQUE})

with _isolated_log_env("imp_bulk") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _r = _im.run_import_mirror(_bulk_gla, _b, "pw", dry_run=True)
    check("4c dry run: counts the day files and the original that are missing here, writes nothing",
          _r["ok"] is True and _r["raw_to_copy"] == 1 and _r["bulk_to_copy"] == 3 and _r["originals_to_copy"] == 1
          and not cfg.BULK_DIR.exists() and not cfg.RAW_DIR.exists())

    _r = _im.run_import_mirror(_bulk_gla, _b, "pw")
    check("4c import: a bulk store arrives -> 1 raw day, 3 day files, 1 original, 1 export-only day, no error",
          _r == {"raw_copied": 1, "raw_skipped": 0, "context_copied": 0, "source_copied": 0, "bulk_copied": 3,
                 "bulk_skipped": 0, "originals_copied": 1, "export_days": 1, "errors": 0, "ok": True})
    check("4c import: day files and original are in the bulk store byte for byte as in the container",
          (cfg.BULK_RAW_DIR / f"{cfg.BULK_FILE_PREFIX}{_XD}.json").read_bytes() == _BB["small"]
          and (cfg.BULK_AGG_DIR / f"{cfg.BULK_AGG_FILE_PREFIX}{_XD}.json").read_bytes() == _BB["agg_xd"]
          and (cfg.BULK_AGG_DIR / f"{cfg.BULK_AGG_FILE_PREFIX}{_D1}.json").read_bytes() == _BB["agg_d1"]
          and (cfg.BULK_SOURCE_DIR / _OH[:2] / f"{_OH}.fit").read_bytes() == _OPAQUE)
    check("4c import (F-8): the export-only day has no raw file and is no error; its summary is made from the daily values",
          not (cfg.RAW_DIR / f"garmin_raw_{_XD}.json").exists()
          and _sum_m(_XD)["day"]["steps"] == 7000 and _sum_m(_XD)["stress"]["stress_avg"] == 25)
    _ql = {e["date"]: e for e in quality._load_quality_log()["days"]}
    check("4c import (F-8): the export-only day gets its entry (label and source of the other archive, write False, the fields)",
          _ql[_XD]["quality"] == "standard" and _ql[_XD]["source"] == "bulk" and _ql[_XD]["write"] is False
          and _ql[_XD]["fields"] == {"day": True})
    check("4c import: the days of the store carry the bulk marks (intraday and aggregates for XD, aggregates for D1)",
          set(_ql[_XD]["bulk"]) == {"intraday", "aggregates"} and set(_ql[_D1]["bulk"]) == {"aggregates"})
    check("4c import: the API day D1 is imported as before, with the container's raw data",
          _raw_m(_D1) == _day_raw(_D1, "high") and _ql[_D1]["write"] is True and _ql[_D1]["source"] == "api")
    check("4c import: bulk goes in before raw — the summary of D1 is the resolved one (export steps 7000, no container marker)",
          "marker" not in _sum_m(_D1) and _sum_m(_D1)["day"]["steps"] == 7000 and _sum_m(_D1)["heartrate"]["resting_bpm"] == 55)

    _r = _im.run_import_mirror(_bulk_gla, _b, "pw")
    check("4c import: a second import changes nothing (3 day files already there, original not requested, no entry again)",
          _r["ok"] is True and _r["bulk_copied"] == 0 and _r["bulk_skipped"] == 3 and _r["originals_copied"] == 0
          and _r["export_days"] == 0 and _r["raw_copied"] == 0)
    _r = _im.run_import_mirror(_bulk_gla, _b, "pw", dry_run=True)
    check("4c dry run after the import: bulk_to_copy 0 (all names there), originals_to_copy 0",
          _r["bulk_to_copy"] == 0 and _r["originals_to_copy"] == 0)

# a fuller stand wins, in both directions (the writer's rule) ----------------------------------------------------
_bulk_full = _M4H / "bulk_full.gla"
_bulk_container(_bulk_full, [_E_XD], bulk={_REL_XD_I: _BB["full"], _REL_XD_A: _BB["agg_xd"]})
with _isolated_log_env("imp_bulk_keep") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _agg_m(_XD)
    _bw_im.import_day_file("intraday", _XD, _BB["full"])
    _r = _im.run_import_mirror(_bulk_gla, _b, "pw")
    check("4c import: the stored fuller day is kept against the container's smaller one (counted as skipped)",
          (cfg.BULK_RAW_DIR / f"{cfg.BULK_FILE_PREFIX}{_XD}.json").read_bytes() == _BB["full"] and _r["bulk_skipped"] >= 1)
with _isolated_log_env("imp_bulk_replace") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _bw_im.import_day_file("intraday", _XD, _BB["small"])
    _r = _im.run_import_mirror(_bulk_full, _b, "pw")
    check("4c import: the container's fuller day replaces the stored smaller one",
          (cfg.BULK_RAW_DIR / f"{cfg.BULK_FILE_PREFIX}{_XD}.json").read_bytes() == _BB["full"] and _r["bulk_copied"] == 2)

# errors and cases that are none ----------------------------------------------------------------------------------
_bulk_bad = _M4H / "bulk_bad.gla"
_bulk_container(_bulk_bad, [_E_XD, _E_D1], raws={_D1: _day_raw(_D1, "high")},
                bulk={_REL_XD_I: b"{not json", _REL_XD_A: _BB["agg_xd"], _REL_D1_A: _BB["agg_d1"]})
with _isolated_log_env("imp_bulk_bad") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _r = _im.run_import_mirror(_bulk_bad, _b, "pw")
    check("4c import: an invalid day file is one error, the other files and the raw day still go through",
          _r["errors"] == 1 and _r["ok"] is False and _r["bulk_copied"] == 2 and _r["raw_copied"] == 1
          and not (cfg.BULK_RAW_DIR / f"{cfg.BULK_FILE_PREFIX}{_XD}.json").exists())

_orig_lie = _M4H / "orig_lie.gla"
_bulk_container(_orig_lie, [], originals={_REL_OR: b"not the bytes of that hash"})
with _isolated_log_env("imp_bulk_lie") as _b:
    _r = _im.run_import_mirror(_orig_lie, _b, "pw")
    check("4c import: an original whose bytes do not match its name is refused and counted as an error",
          _r["errors"] == 1 and _r["originals_copied"] == 0 and not (cfg.BULK_SOURCE_DIR / _OH[:2]).exists())

_unknown_c = _M4H / "bulk_unknown.gla"
_bulk_container(_unknown_c, [], bulk={_P_RAW("evil.json"): b"{}", "garmin_data/bulk/source/../../escaped.txt": b"x",
                                      _REL_XD_A: _BB["agg_xd"]})
with _isolated_log_env("imp_bulk_unknown") as _b:
    _r = _im.run_import_mirror(_unknown_c, _b, "pw")
    check("4c import: names the bulk writer does not know are skipped without an error, nothing lands outside the store",
          _r["ok"] is True and _r["errors"] == 0 and _r["bulk_copied"] == 1
          and not (_b / "escaped.txt").exists() and not (_b.parent / "escaped.txt").exists()
          and (not cfg.BULK_RAW_DIR.exists() or list(cfg.BULK_RAW_DIR.glob("*")) == []))

_wt = _M4H / "bulk_wt.gla"
_bulk_container(_wt, [{**_E_D1, "date": _D2}], bulk={})                    # write True, no raw bytes: still an error
with _isolated_log_env("imp_bulk_wt") as _b:
    _r = _im.run_import_mirror(_wt, _b, "pw")
    check("4c import: an entry with write True and no raw file in the container stays an error (only write False is export-only)",
          _r["errors"] == 1 and _r["export_days"] == 0)
_wf = _M4H / "bulk_wf.gla"
_bulk_container(_wf, [{**_E_D1, "write": False}], raws={_D1: _day_raw(_D1, "high")})
with _isolated_log_env("imp_bulk_wf") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _r = _im.run_import_mirror(_wf, _b, "pw")
    check("4c import: write False with a raw file in the container is imported as a raw day as before",
          _r["raw_copied"] == 1 and _r["errors"] == 0 and _r["export_days"] == 0
          and (cfg.RAW_DIR / f"garmin_raw_{_D1}.json").exists())

_noagg = _M4H / "bulk_noagg.gla"
_bulk_container(_noagg, [_E_XD], bulk={})
with _isolated_log_env("imp_bulk_noagg") as _b:
    _r = _im.run_import_mirror(_noagg, _b, "pw")
    check("4c import (F-8): an export-only day without daily values here is no error and gets no entry",
          _r["ok"] is True and _r["errors"] == 0 and _r["export_days"] == 0 and quality._load_quality_log()["days"] == [])
_badlabel = _M4H / "bulk_badlabel.gla"
_bulk_container(_badlabel, [{**_E_XD, "quality": "weird"}], bulk={_REL_XD_A: _BB["agg_xd"]})
with _isolated_log_env("imp_bulk_badlabel") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _r = _im.run_import_mirror(_badlabel, _b, "pw")
    check("4c import: an export-only entry with an unknown quality label is one error (unknown labels never get an entry)",
          _r["errors"] == 1 and _r["export_days"] == 0 and _XD not in {e["date"] for e in quality._load_quality_log()["days"]})

with _isolated_log_env("imp_bulk_summary_fail") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    with patch.object(sys.modules["garmin_writer"], "rebuild_summary", return_value=False):
        _r = _im.run_import_mirror(_bulk_gla, _b, "pw")
    check("4c import: a summary that cannot be made for an export day is one error, the entry is still made",
          _r["errors"] == 1 and _r["export_days"] == 1 and _r["ok"] is False)

# an older container without the bulk sections ------------------------------------------------------------------
with _isolated_log_env("imp_bulk_old") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _r = _im.run_import_mirror(_arch, _b, "pw")
    check("4c import: a container without bulk files imports as before (bulk counts 0)",
          _r["ok"] is True and (_r["bulk_copied"], _r["bulk_skipped"], _r["originals_copied"], _r["export_days"]) == (0, 0, 0, 0)
          and not cfg.BULK_DIR.exists())

# progress ---------------------------------------------------------------------------------------------------------
_many = [f"2024-04-{n:02d}" for n in range(1, 13)]
_many_c = _M4H / "many.gla"
_craft_container(_many_c, _mirror_sections(days=[(d, "high", "api") for d in _many], raws={d: _day_raw(d) for d in _many}))
with _isolated_log_env("imp_progress") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _lines = []
    _r = _im.run_import_mirror(_many_c, _b, "pw", progress=_lines.append)
    check("4c progress: a section that is decrypted gets a line before and after",
          any("decrypting raw" in t for t in _lines) and any("raw decrypted in" in t for t in _lines))
    check("4c progress: the raw days report every tenth, the last one does not (the result line follows)",
          "  Import: raw days … 50 % (6 of 12)" in _lines and not any("100 %" in t for t in _lines)
          and sum("Import: raw days" in t for t in _lines) == 9 and _r["raw_copied"] == 12)
with _isolated_log_env("imp_progress_boom") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    def _boom(_t):
        raise RuntimeError("window closed")
    _r = _im.run_import_mirror(_many_c, _b, "pw", progress=_boom)
    check("4c progress: a callback that raises never fails the import", _r["ok"] is True and _r["raw_copied"] == 12)
with _isolated_log_env("imp_progress_bulk") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _lines = []
    _im.run_import_mirror(_bulk_gla, _b, "pw", progress=_lines.append)
    check("4c progress: bulk sections are decrypted with a line each",
          any("decrypting bulk (" in t for t in _lines) and any("decrypting bulk_source" in t for t in _lines))

# bytes that the container lists but does not deliver count as errors, and the loops report their tenths
_lost_days = [(f"garmin_data/bulk/aggregates/{cfg.BULK_AGG_FILE_PREFIX}2024-05-{n:02d}.json", "aggregates", f"2024-05-{n:02d}")
              for n in range(1, 13)]
_lost_orig = [(f"garmin_data/bulk/source/ab/{'ab' * 32}.fit", "ab" * 32, ".fit")] * 12
_lines = []
with _isolated_log_env("imp_bulk_lost") as _b:
    _res = _im._import_bulk_from_bytes({}, _lost_days, _lost_orig, _lines.append)
check("4c bulk import: bytes of day files and originals that are not delivered are one error each, nothing is written",
      _res == (0, 0, 0, 24, []) and not cfg.BULK_DIR.exists())
check("4c progress: the originals and the day files report their tenths as well (9 lines each for 12 items)",
      sum("Import: originals" in t for t in _lines) == 9 and sum("Import: bulk day files" in t for t in _lines) == 9)

_ln = []
_im._report_tenth(_ln.append, "x", 1, 1)
_im._report_tenth(_ln.append, "x", 3, 3)
_im._report_tenth(_ln.append, "x", 1, 0)
_im._report_tenth(None, "x", 1, 20)
check("4c _report_tenth: the last item, an empty list and no callback give no line", _ln == [])
_im._report_tenth(_ln.append, "x", 2, 20)
_im._report_tenth(_ln.append, "x", 1, 20)
check("4c _report_tenth: 10 % of 20 is the second item, the first gives nothing", _ln == ["  Import: x … 10 % (2 of 20)"])

# -- 13. round trip of a bulk day (v1.7.6.2, Baustein 5c): back up, mirror, lose, restore — by the backup and by the mirror ------------
# One bulk day (intraday series, daily values, the FIT original the series was made from) is made with the real writer in a
# tree with the real folder layout, backed up with the real backup, mirrored with the real container, and then lost. Route A
# brings it back through the silo check and repair from the backup; route B through the import of the container into an empty
# archive. Every file must come back byte for byte.
import contextlib
import garmin_backup_bulk as _bb_rt
import garmin_silo_check as _sc_rt
import garmin_silo_repair as _sr_rt
import garmin_writer as _wr_rt
from datetime import date as _date_rt
_dt_rt = _date_rt.fromisoformat(_XD)

_RT_OR = b"round trip FIT original"
_RT_H = _hl_im.sha256(_RT_OR).hexdigest()
_RT_STORE = ("bulk/raw/" + f"{cfg.BULK_FILE_PREFIX}{_XD}.json", "bulk/aggregates/" + f"{cfg.BULK_AGG_FILE_PREFIX}{_XD}.json",
             f"bulk/source/{_RT_H[:2]}/{_RT_H}.fit")


@contextlib.contextmanager
def _layout_env(name):
    """_isolated_log_env with the folders in the layout of the real archive (garmin_data/...), so that a mirror of the tree is a mirror of an archive."""
    with _isolated_log_env(name) as base:
        g = base / "garmin_data"
        for key, rel in (("RAW_DIR", "raw"), ("SUMMARY_DIR", "summary"), ("LOG_DIR", "log"), ("SOURCE_DIR", "source"),
                         ("BULK_DIR", "bulk"), ("BULK_RAW_DIR", "bulk/raw"), ("BULK_SOURCE_DIR", "bulk/source"),
                         ("BULK_AGG_DIR", "bulk/aggregates"), ("LOG_BACKUP_DIR", "backup/log"), ("RAW_BACKUP_DIR", "backup/raw"),
                         ("AUTORESTORE_DIR", "backup/autorestore"), ("SOURCE_BACKUP_DIR", "backup/source"),
                         ("BULK_BACKUP_DIR", "backup/bulk"), ("BULK_RAW_BACKUP_DIR", "backup/bulk/raw"),
                         ("BULK_AGG_BACKUP_DIR", "backup/bulk/aggregates"), ("BULK_SOURCE_BACKUP_DIR", "backup/bulk/source")):
            setattr(cfg, key, g / rel)
        cfg.QUALITY_LOG_FILE = g / "log" / "quality_log.json"
        cfg.DEVICE_TABLE_FILE = g / "log" / "device_table.json"
        cfg.LOG_DIR.mkdir(parents=True, exist_ok=True)
        yield base


def _rt_store_bytes():
    return {rel: (cfg.BULK_DIR.parent / rel).read_bytes() for rel in _RT_STORE}


def _rt_clean(found):
    keys = ("raw_without_quality", "source_without_raw", "summary_without_raw", "raw_without_summary",
            "bulk_lost_intraday", "bulk_lost_aggregates", "bulk_originals_missing", "bulk_json_originals_missing")
    return all(not found[k] for k in keys)


_rt_gla = _M4H / "roundtrip.gla"
with _layout_env("rt_source") as _a:
    _plan_rt = _nz_im.DayPlan(_XD, 1706914800, 1707001200, 1.0, 1.0, False, "prev_day_end")
    _vals_rt = [[1706950800000, 61], [1706950860000, 62], [1706950920000, 63]]
    assert _bw_im.store_original(_RT_H, _RT_OR) == _bw_im.WRITTEN
    assert _bw_im.write_day(_plan_rt, _nz_im.DaySamples(_XD, _vals_rt, [_RT_H], 0, 0)) == _bw_im.WRITTEN
    _agg_m(_XD)
    assert _wr_rt.rebuild_summary(_XD) is True
    _put_log({"days": [{"date": _XD, "quality": "standard", "source": "bulk", "write": False, "fields": {"day": True},
                        "bulk": {"intraday": "2026-10-24", "aggregates": "2026-10-24"}}]})
    _before_rt = _rt_store_bytes()
    _sum_rt = _sum_m(_XD)
    check("round trip: the day starts clean (no finding of the silo check)", _rt_clean(_sc_rt.check_silos()))

    # -- back up -------------------------------------------------------------------------------------------------------------
    _bk = _bb_rt.backup_all()
    _bk2 = _bb_rt.backup_all()
    check("round trip, back up: all three files are backed up (a second run finds nothing to do)",
          _bk["ok"] is True and (_bk["raw"]["copied"], _bk["aggregates"]["copied"], _bk["source"]["copied"]) == (1, 1, 1)
          and _bk2["ok"] is True and (_bk2["raw"]["copied"], _bk2["aggregates"]["copied"], _bk2["source"]["copied"]) == (0, 0, 0)
          and (_bk2["raw"]["refreshed"], _bk2["aggregates"]["refreshed"], _bk2["source"]["present"]) == (0, 0, 1))

    # -- mirror --------------------------------------------------------------------------------------------------------------
    _mr = mirror.run_mirror(_a, _rt_gla, "pw")
    check("round trip, mirror: the container is made without error",
          _mr["ok"] is True and _mr["errors"] == 0 and _gcx.is_container(_rt_gla))
    check("round trip, mirror: it holds the two day files and the original, and nothing from the backup folders",
          sorted(_gcx.list_files(_rt_gla, "bulk")) == sorted(f"garmin_data/{r}" for r in _RT_STORE[:2])
          and _gcx.list_files(_rt_gla, "bulk_source") == [f"garmin_data/{_RT_STORE[2]}"]
          and not any("backup" in n for s in ("bulk", "bulk_source", "raw", "summary") for n in _gcx.list_files(_rt_gla, s)))

    # -- lose, route A: the silo check and repair bring it back from the backup ---------------------------------------------
    shutil.rmtree(cfg.BULK_DIR)
    _f1 = _sc_rt.check_silos()
    check("round trip A: the loss is found — both day files are lost; the summary of the day is no orphan (F-10); the original is "
          "seen in the same check although the day file that names it is gone too, because the backup holds it (v1.7.6.2.1)",
          _f1["bulk_lost_intraday"] == [_dt_rt] and _f1["bulk_lost_aggregates"] == [_dt_rt] and _f1["summary_without_raw"] == []
          and _f1["bulk_originals_missing"] == [_RT_H] and _f1["bulk_json_originals_missing"] == [])
    _r1 = _sr_rt.repair_silos(_f1)
    check("round trip A: one repair restores both day files and the original from the backup, byte for byte, the summary is "
          "untouched, and the next check finds nothing (before v1.7.6.2.1 the original needed a second round)",
          (_r1["ok"], _r1["failed"]) == (3, 0) and _rt_store_bytes() == _before_rt and _sum_m(_XD) == _sum_rt
          and _rt_clean(_sc_rt.check_silos()))

# -- lose everything, route B: an empty archive imports the container --------------------------------------------------------
with _layout_env("rt_target") as _t:
    _ir = _im.run_import_mirror(_rt_gla, _t, "pw")
    check("round trip B: the import into an empty archive succeeds — two day files, one original, one export-only day, no error",
          _ir["ok"] is True and (_ir["bulk_copied"], _ir["originals_copied"], _ir["export_days"], _ir["errors"]) == (2, 1, 1, 0))
    check("round trip B: all three files are back byte for byte", _rt_store_bytes() == _before_rt)
    _qe = {e["date"]: e for e in quality._load_quality_log()["days"]}
    check("round trip B: the day has its quality-log entry (write False, source bulk) with both marks, and its summary from the daily values",
          _qe[_XD]["write"] is False and _qe[_XD]["source"] == "bulk" and set(_qe[_XD]["bulk"]) == {"intraday", "aggregates"}
          and _sum_m(_XD)["day"]["steps"] == 7000 and _sum_m(_XD)["stress"]["stress_avg"] == 25)
    check("round trip B: the silo check of the new archive finds nothing", _rt_clean(_sc_rt.check_silos()))
    _ba1 = _bb_rt.backup_all()
    _ba2 = _bb_rt.backup_all()
    check("round trip B: the imported files are not backed up yet; the next backup run (sync start) protects all three, "
          "and a run after that finds nothing to do",
          _ba1["ok"] is True and (_ba1["raw"]["copied"], _ba1["aggregates"]["copied"], _ba1["source"]["copied"]) == (1, 1, 1)
          and _ba2["ok"] is True and (_ba2["raw"]["copied"], _ba2["aggregates"]["copied"], _ba2["source"]["copied"]) == (0, 0, 0)
          and _ba2["source"]["present"] == 1)

if _ver4h_added:
    del sys.modules["version"]
if _src_root_added:
    sys.path.remove(_SRC_ROOT_4H)

# lock() and the version warning import version.APP_VERSION, which is not on the
# test path; this section registers its own stub, as Section C does in
# test_container_mirror.py (setdefault, stays until the process ends).
_ver_stub = _types4.ModuleType("version")
_ver_stub.APP_VERSION = "test"
sys.modules.setdefault("version", _ver_stub)

# ══════════════════════════════════════════════════════════════════════════════
#  C4. garmin_import_mirror — detect_source
# ══════════════════════════════════════════════════════════════════════════════
section("C4. garmin_import_mirror — detect_source")
import garmin_import_mirror as _import_mirror
importlib.reload(_import_mirror)

# C4a — Valider Container → "container"
_c4_parent = Path(tempfile.mkdtemp(prefix="garmin_c4_"))
_c4_gla    = _c4_parent / "mirror_c4.gla"
_c4_src    = Path(tempfile.mkdtemp(prefix="garmin_c4_src_"))
(_c4_src / "garmin_data" / "log").mkdir(parents=True)
(_c4_src / "garmin_data" / "log" / "quality_log.json").write_text(
    _json.dumps({"days": []}), encoding="utf-8"
)
mirror.run_mirror(_c4_src, _c4_gla, "pw")
check("detect_source: valid .gla → 'container'",
      _import_mirror.detect_source(_c4_gla) == "container")

# C4b — Nicht-existenter Pfad → "unknown"
check("detect_source: nonexistent path → 'unknown'",
      _import_mirror.detect_source(_c4_parent / "ghost.gla") == "unknown")

# C4c — Normaler Ordner ohne mirror_meta.json → "unknown"
_c4_plain_dir = Path(tempfile.mkdtemp(prefix="garmin_c4_plain_"))
check("detect_source: plain dir without mirror_meta → 'unknown'",
      _import_mirror.detect_source(_c4_plain_dir) == "unknown")

# C4d — run_import_mirror: falsches Passwort → "error"-Feld (v1.6.5.7,
# Netz 3 Kandidat 1 — der belegte Fall, der die Untersuchung ausgelöst hat)
_c4_base = Path(tempfile.mkdtemp(prefix="garmin_c4_base_"))
_c4_wrongpw = _import_mirror.run_import_mirror(
    mirror_path=_c4_gla, base_dir=_c4_base, password="wrong-pw", dry_run=True,
)
check("run_import_mirror: wrong password → ok=False",
      _c4_wrongpw["ok"] == False)
check("run_import_mirror: wrong password → error field present",
      bool(_c4_wrongpw.get("error")))
check("run_import_mirror: wrong password → error is not the old generic text",
      _c4_wrongpw.get("error") != "Could not read mirror data.")

# C4e — run_import_mirror: unbekannte Quelle → "error"-Feld
_c4_unknown = _import_mirror.run_import_mirror(
    mirror_path=_c4_parent / "ghost.gla", base_dir=_c4_base,
    password="pw", dry_run=True,
)
check("run_import_mirror: unknown source → ok=False",
      _c4_unknown["ok"] == False)
check("run_import_mirror: unknown source → error field present",
      bool(_c4_unknown.get("error")))
check("run_import_mirror: unknown source → error mentions path",
      str(_c4_parent / "ghost.gla") in _c4_unknown.get("error", ""))

shutil.rmtree(_c4_base, ignore_errors=True)

# C4f — run_import_mirror: gla_version im Container weicht von APP_VERSION
# ab → version_warning enthält beide Versionsnummern, ok bleibt
# unbeeinflusst (v1.6.5.8, Netz 2 Priorität 1 — Mirror-Versions-Ergänzung).
# Container wird mit einer abweichenden gestubten APP_VERSION gepackt,
# dann vor dem Import auf den regulären Stub-Wert zurückgesetzt — der
# Mismatch muss aus dem Container kommen, nicht aus einer noch gepatchten
# lokalen Version.
_c4f_orig_version = _ver_stub.APP_VERSION
_ver_stub.APP_VERSION = "9.9.9"

_c4f_parent = Path(tempfile.mkdtemp(prefix="garmin_c4f_"))
_c4f_gla    = _c4f_parent / "mirror_c4f.gla"
_c4f_src    = Path(tempfile.mkdtemp(prefix="garmin_c4f_src_"))
(_c4f_src / "garmin_data" / "log").mkdir(parents=True)
(_c4f_src / "garmin_data" / "log" / "quality_log.json").write_text(
    _json.dumps({"days": []}), encoding="utf-8"
)
mirror.run_mirror(_c4f_src, _c4f_gla, "pw")

_ver_stub.APP_VERSION = _c4f_orig_version

_c4f_base = Path(tempfile.mkdtemp(prefix="garmin_c4f_base_"))
_c4f_result = _import_mirror.run_import_mirror(
    mirror_path=_c4f_gla, base_dir=_c4f_base, password="pw", dry_run=True,
)
check("run_import_mirror: version mismatch → ok=True (import proceeds anyway)",
      _c4f_result["ok"] == True)
check("run_import_mirror: version mismatch → version_warning present",
      bool(_c4f_result.get("version_warning")))
check("run_import_mirror: version mismatch → warning contains container version",
      "9.9.9" in _c4f_result.get("version_warning", ""))
check("run_import_mirror: version mismatch → warning contains local version",
      _c4f_orig_version in _c4f_result.get("version_warning", ""))

shutil.rmtree(_c4f_src,    ignore_errors=True)
shutil.rmtree(_c4f_parent, ignore_errors=True)
shutil.rmtree(_c4f_base,   ignore_errors=True)

# Aufräumen C4
shutil.rmtree(_c4_src,       ignore_errors=True)
shutil.rmtree(_c4_parent,    ignore_errors=True)
shutil.rmtree(_c4_plain_dir, ignore_errors=True)

# ══════════════════════════════════════════════════════════════════════════════
#  Mutation round v1.7.6.12 — survivors of the Cosmic Ray run (changed lines of the mirror import)
# ══════════════════════════════════════════════════════════════════════════════
section("4h3. garmin_import_mirror — mutation round v1.7.6.12")
import garmin_bulk_writer as _bw9
import garmin_quality as _q9

_T25 = [(3, 12), (5, 20), (8, 32), (10, 40), (13, 52), (15, 60), (18, 72), (20, 80), (23, 92)]


def _lines25(what):
    return [f"  Import: {what} … {pct} % ({done} of 25)" for done, pct in _T25]


_ln = []
for _d in range(1, 26):
    _im._report_tenth(_ln.append, "x", _d, 25)
check("_report_tenth: for 25 items a line at the 3rd, 5th, 8th, 10th ... 23rd (the first to reach a new tenth), none at the 25th",
      _ln == _lines25("x"))
_ln = []
_im._report_tenth(_ln.append, "x", 30, 25)
_im._report_tenth(_ln.append, "x", int("300"), int("300"))
check("_report_tenth: an item beyond the total or the last of a long list gives no line", _ln == [])

_ln = []
_im._import_bulk_from_bytes({}, [], [(f"o{i}", "a" * 64, ".fit") for i in range(25)], progress=_ln.append)
check("_import_bulk_from_bytes: the originals are numbered from 1 (25 originals: lines at 3, 5, 8 ... 23)", _ln == _lines25("originals"))
_ln = []
_im._import_bulk_from_bytes({}, [(f"d{i}", "aggregates", "2024-01-01") for i in range(25)], [], progress=_ln.append)
check("_import_bulk_from_bytes: the day files are numbered from 1", _ln == _lines25("bulk day files"))
_ln = []
_im._import_raw_from_bytes({}, [{} for _ in range(25)], 0, {}, _q9, False, progress=_ln.append)
check("_import_raw_from_bytes: the raw days are numbered from 1", _ln == _lines25("raw days"))

with patch.object(_bw9, "store_original", return_value="zzz"):
    _res = _im._import_bulk_from_bytes({"o": b"x"}, [], [("o", "a" * 64, ".fit")])
check("an original that the writer answers with anything but 'written' or 'present' is one error", _res[3] == 1 and _res[2] == 0)
with patch.object(_bw9, "import_day_file", return_value="written"):
    _res = _im._import_bulk_from_bytes({"d1": b"x", "d2": b"y"}, [("d1", "intraday", "2024-01-01"), ("d2", "aggregates", "2024-01-02")], [])
check("only a written aggregates file is reported as an aggregates day (an intraday file is not)",
      _res == (2, 0, 0, 0, ["2024-01-02"]))
with patch.object(_bw9, "store_original", return_value="written"):
    _r_none, _c_none = _im_logged(_im._import_bulk_from_bytes, {}, [], [])
    _r_one, _c_one = _im_logged(_im._import_bulk_from_bytes, {"o": b"x"}, [], [("o", "a" * 64, ".fit")])
check("the 'bulk import done' line is only written when there was something to import",
      not any("bulk import done" in m for _, m in _c_none) and any("bulk import done" in m for _, m in _c_one))

# -- the raw days that exist only as export data ----------------------------------------------------------------------------
_ro = [{"date": "2024-01-01", "write": 0}, {"date": "2024-01-02", "write": False}, {"date": "2024-01-03"}]
(_rd9, _ex9), _c_ex = _im_logged(_im._split_export_only, _ro, [])
check("only an entry with write False (not 0, not missing) and no raw file in the container is an export-only day",
      [e["date"] for e in _rd9] == ["2024-01-01", "2024-01-03"] and [e["date"] for e in _ex9] == ["2024-01-02"]
      and any("1 day(s) exist only as export data" in m for _, m in _c_ex))
_, _c_ex0 = _im_logged(_im._split_export_only, [{"date": "2024-01-03"}], [])
check("no export-only day: no line about them", not any("export data" in m for _, m in _c_ex0))

# -- _import_export_days: a bad entry does not end the loop ---------------------------------------------------------------------
_qd9 = {"first_day": "2024-01-01", "devices": [], "days": []}
_ents = [{"date": "2024-01-01", "quality": "bogus"}, {"date": "2024-01-02", "quality": "high"}, {"date": "2024-01-03", "quality": "high"}]
with patch.object(_bw9, "list_aggregate_days", return_value=["2024-01-03", "2024-13-45"]):
    _made9, _errs9 = _im._import_export_days(_ents, [], _qd9, _q9)
check("export days: an unknown label (an error) and a day without daily values (no error) do not stop the day after them",
      (_made9, _errs9) == (1, 1) and [e["date"] for e in _qd9["days"]] == ["2024-01-03"])
_qd9b = {"first_day": "2024-01-01", "devices": [], "days": []}
with patch.object(_bw9, "list_aggregate_days", return_value=["2024-13-45"]):
    _res9b = _im._import_export_days([{"date": "2024-13-45", "quality": "high"}], [], _qd9b, _q9)
check("export days: an entry whose date is no date is one error, nothing is made", _res9b == (0, 1) and _qd9b["days"] == [])

# -- the marks of the bulk store are caught up when files or export days came in ---------------------------------------------------
with _isolated_log_env("imp_h3_mark") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    with patch.object(_q9, "catch_up_bulk_intraday", wraps=_q9.catch_up_bulk_intraday) as _ci, \
         patch.object(_q9, "catch_up_bulk_aggregates", wraps=_q9.catch_up_bulk_aggregates) as _ca:
        _r1 = _im.run_import_mirror(_bulk_gla, _b, "pw")
        _n1 = (_ci.call_count, _ca.call_count)
        _r2 = _im.run_import_mirror(_bulk_gla, _b, "pw")
        _n2 = (_ci.call_count, _ca.call_count)
        with quality.QUALITY_LOCK:                           # the archive forgets the entry of the export-only day
            _ql9 = quality._load_quality_log()
            _ql9["days"] = [e for e in _ql9["days"] if e["date"] != _XD]
            quality._save_quality_log(_ql9, skip_backup=True)
        _r3 = _im.run_import_mirror(_bulk_gla, _b, "pw")
        _n3 = (_ci.call_count, _ca.call_count)
    check("the marks are caught up once after the import that brought the bulk files", _r1["bulk_copied"] == 3 and _n1 == (1, 1))
    check("a second import with nothing new does not catch up again", _r2["bulk_copied"] == 0 and _r2["export_days"] == 0 and _n2 == (1, 1))
    check("an import that copies no bulk file but makes an export-only entry catches up the marks too",
          _r3["bulk_copied"] == 0 and _r3["export_days"] == 1 and _n3 == (2, 2))


# -- the tenths with a total that does not divide 100, the numbering of the loops, the device names ---------------------------------------
# 25 items (above) divide 100, so a factor of 101 or a shifted start gave the same lines. 29 items do not; the lines are interleaved
# with one marker per item handled, so the number a loop hands over (1 for the first item, not 2) shows in where the line stands.
def _ref29(what, n=29):
    out = []
    for _i in range(1, n + 1):
        if _i < n and 100 * (_i - 1) // n // 10 < 100 * _i // n // 10:
            out.append(f"  Import: {what} … {100 * _i // n} % ({_i} of {n})")
        out.append("item")
    return out


_ln = []
for _d in range(1, 30):
    _im._report_tenth(_ln.append, "x", _d, 29)
check("_report_tenth: 29 items (a total that does not divide 100) give the lines of the formula, 100 * done // total, none at the last item",
      _ln == [m for m in _ref29("x") if m != "item"] and len(_ln) == 9 and _ln[0].endswith("% (3 of 29)"))

_ln = []


def _mark9(*_a, **_k):
    _ln.append("item")
    return "written"


with patch.object(_bw9, "store_original", side_effect=_mark9):
    _im._import_bulk_from_bytes({f"o{i}": b"x" for i in range(29)}, [], [(f"o{i}", "a" * 64, ".fit") for i in range(29)], progress=_ln.append)
check("_import_bulk_from_bytes: the originals hand over 1 for the first item (the line stands before the item it counts)", _ln == _ref29("originals"))
_ln = []
with patch.object(_bw9, "import_day_file", side_effect=_mark9):
    _im._import_bulk_from_bytes({f"d{i}": b"x" for i in range(29)}, [(f"d{i}", "aggregates", "2024-01-01") for i in range(29)], [], progress=_ln.append)
check("_import_bulk_from_bytes: the day files hand over 1 for the first item", _ln == _ref29("bulk day files"))


class _Entry9(dict):
    def get(self, key, default=None):
        _ln.append("item")
        return None


_ln = []
_im._import_raw_from_bytes({}, [_Entry9() for _ in range(29)], 0, {}, _q9, False, progress=_ln.append)
check("_import_raw_from_bytes: the raw days hand over 1 for the first item", _ln == _ref29("raw days"))

_names9 = ["CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"] + [f"{p}{d}" for p in ("COM", "LPT") for d in "123456789¹²³"]
check("_is_reserved_name: every device name (CON, PRN, AUX, NUL, CONIN$, CONOUT$, COM1-9, LPT1-9, with the superscript digits) is refused, "
      "in any case, with an extension or trailing blanks",
      all(_im._is_reserved_name(n) and _im._is_reserved_name(n.lower() + ".txt") and _im._is_reserved_name(n + " ") for n in _names9))
check("_is_reserved_name: names that only resemble a device (COM0, LPT0, COM10, NULL, console) and a device name behind a dot are accepted",
      not any(_im._is_reserved_name(n) for n in ("COM0", "LPT0", "COM10", "LPT10", "NULL", "console", "xnul", ".nul", "a.nul")))

# ══════════════════════════════════════════════════════════════════════════════
#  4h4. garmin_import_mirror — the diary section of the container (v1.7.8)
# ══════════════════════════════════════════════════════════════════════════════
section("4h4. garmin_import_mirror — diary section (v1.7.8)")
# the importer imports the 'diary' package lazily; its folder (src/) is on the path in the app, here for this block only
_dy_path_added = _SRC_ROOT_4H not in sys.path
if _dy_path_added:
    sys.path.insert(0, _SRC_ROOT_4H)
from datetime import datetime as _dyt
from diary import diary_reader as _dyr
from diary import diary_writer as _dyw

_DY_PILL = [{"label": "Anzahl", "type": "number", "unit": "Stück"}]
_DY_WALK = [{"label": "Done", "type": "yesno"}]
_DY_F = "diary_data/fields.json"
_DY_D1, _DY_D2, _DY_D3 = "2026-03-01", "2026-03-02", "2026-03-03"
_DY_REL = {d: f"diary_data/days/diary_{d}.json" for d in (_DY_D1, _DY_D2, _DY_D3)}


def _dy_source(name):
    """A source archive: fields U0001 (number) and U0002 (yes/no); day 1 uses U0001, day 2 a note only, day 3 U0002.
    Returns {relative path: bytes} of its diary files."""
    src = _TMPDIR / f"dy_src_{name}"
    shutil.rmtree(src, ignore_errors=True)
    src.mkdir(parents=True)
    _dyw.create_user_field(src, "Pill", _DY_PILL, True)
    _dyw.create_user_field(src, "Walk", _DY_WALK, False)
    _dyw.save_day(src, _DY_D1, "first", {"U0001": [{"time": "08:00", "values": {"Anzahl": 1}}]}, now=_dyt(2026, 3, 1, 9))
    _dyw.save_day(src, _DY_D2, "second", {}, now=_dyt(2026, 3, 2, 9))
    _dyw.save_day(src, _DY_D3, "third", {"U0002": [{"values": {"Done": True}}]}, now=_dyt(2026, 3, 3, 9))
    return {p.relative_to(src).as_posix(): p.read_bytes() for p in sorted((src / "diary_data").rglob("*.json"))}


def _dy_container(name, files):
    path = _M4H / f"dy_{name}.gla"
    sec = _mirror_sections(days=[])
    sec["diary"] = dict(files)
    _craft_container(path, sec)
    return path


_DY_FILES = _dy_source("main")
_DY_NO_MASTER = {k: v for k, v in _DY_FILES.items() if k != _DY_F}
_DY_C = _dy_container("main", _DY_FILES)
_DY_BASE_RESULT = {"raw_copied": 0, "raw_skipped": 0, "context_copied": 0, "source_copied": 0, "bulk_copied": 0,
                   "bulk_skipped": 0, "originals_copied": 0, "export_days": 0}


def _dy_import(name, container=None, prepare=None, dry=False):
    """Imports a container into a fresh archive (after prepare(base) set up its diary); returns (result, base)."""
    with _isolated_log_env(name) as _b:
        cfg.SUMMARY_DIR = _b / "summary"
        if prepare:
            prepare(_b)
        return _im.run_import_mirror(container or _DY_C, _b, "pw", dry_run=dry), _b


def _dy_local_master(base, with_days=False):
    """The diary of the source archive in `base`, written through the writer (the same keys and definitions)."""
    _dyw.create_user_field(base, "Pill", _DY_PILL, True)
    _dyw.create_user_field(base, "Walk", _DY_WALK, False)
    if with_days:
        _dyw.save_day(base, _DY_D1, "local", {"U0001": [{"time": "09:00", "values": {"Anzahl": 5}}]}, now=_dyt(2026, 3, 1, 9))


def _dy_day(base, d):
    return json.loads((base / "diary_data" / "days" / f"diary_{d}.json").read_text(encoding="utf-8"))


_r, _b = _dy_import("dy_empty")
check("diary import: into an empty archive the three days and the field list are restored",
      _r == {**_DY_BASE_RESULT, "errors": 0, "ok": True, "diary_days_copied": 3, "diary_days_skipped": 0,
             "diary_conflicts": 0, "diary_master": "restored"})
check("diary import: the restored days are the days of the container",
      all(_dy_day(_b, d) == json.loads(_DY_FILES[_DY_REL[d]]) for d in (_DY_D1, _DY_D2, _DY_D3)))
check("diary import: the restored field list is the one of the container and is read back ok",
      json.loads((_b / "diary_data" / "fields.json").read_text(encoding="utf-8")) == json.loads(_DY_FILES[_DY_F])
      and _dyr.read_master(_b)[0] == "ok" and all(_dyr.read_day(_b, d)[0] == "ok" for d in (_DY_D1, _DY_D2, _DY_D3)))
check("diary import: no .tmp is left", not list((_b / "diary_data").rglob("*.tmp")))
_r2 = _im.run_import_mirror(_DY_C, _b, "pw")
check("diary import: a second import keeps everything (three days kept, field list kept)",
      _r2["ok"] is True and _r2["diary_days_copied"] == 0 and _r2["diary_days_skipped"] == 3
      and _r2["diary_conflicts"] == 0 and _r2["diary_master"] == "kept")

_r, _b = _dy_import("dy_dry", dry=True)
check("diary import dry run: the three days and the field list are counted, nothing is written",
      _r["ok"] is True and _r["diary_to_copy"] == 4 and not (_b / "diary_data").exists())
_r, _b = _dy_import("dy_dry2", prepare=lambda b: _dy_local_master(b, with_days=True), dry=True)
check("diary import dry run: a readable day and a readable field list here are not counted", _r["diary_to_copy"] == 2)
_none = _dy_container("none", {})
_r, _b = _dy_import("dy_dry_none", container=_none, dry=True)
check("diary import: a container without a diary adds no diary keys to the dry run", "diary_to_copy" not in _r and _r["ok"] is True)
_r, _b = _dy_import("dy_none", container=_none)
check("diary import: a container without a diary adds no diary keys to the result",
      _r == {**_DY_BASE_RESULT, "errors": 0, "ok": True} and not (_b / "diary_data").exists())

# a readable day is never replaced
_r, _b = _dy_import("dy_keep", prepare=lambda b: _dy_local_master(b, with_days=True))
check("diary import: a readable day here is kept, the other two come from the container, the list is kept",
      _r["ok"] is True and _r["diary_days_copied"] == 2 and _r["diary_days_skipped"] == 1 and _r["diary_master"] == "kept"
      and _dy_day(_b, _DY_D1)["note"] == "local" and _dy_day(_b, _DY_D2)["note"] == "second")
check("diary import: the day that was kept is byte for byte as it was",
      _dy_day(_b, _DY_D1)["entries"]["U0001"][0]["values"] == {"Anzahl": 5})

# a damaged day is restored and kept next to it
def _dy_prepare_damaged(b):
    _dy_local_master(b, with_days=True)
    (b / "diary_data" / "days" / f"diary_{_DY_D1}.json").write_text("{ broken", encoding="utf-8")


_r, _b = _dy_import("dy_damaged", prepare=_dy_prepare_damaged)
check("diary import: a damaged day here is restored from the container (and the missing ones come with it)",
      _r["ok"] is True and _r["diary_days_copied"] == 3 and _dy_day(_b, _DY_D1)["note"] == "first")
check("diary import: the damaged file is kept next to it as .damaged",
      (_b / "diary_data" / "days" / f"diary_{_DY_D1}.json.damaged").read_text(encoding="utf-8") == "{ broken")

# partial loss: the list is there, the days are not
def _dy_prepare_list_only(b):
    _dy_local_master(b)
    _dyw.rename_field(b, "U0001", "Tablet")


_r, _b = _dy_import("dy_listonly", prepare=_dy_prepare_list_only)
check("diary import: with the field list here and no days, the days come back and the list is kept; a renamed field still fits",
      _r["ok"] is True and _r["diary_days_copied"] == 3 and _r["diary_conflicts"] == 0 and _r["diary_master"] == "kept"
      and _dyr.read_master(_b)[1]["fields"]["U0001"]["name"] == "Tablet")

# keys that do not fit
def _dy_prepare_other_keys(b):
    _dyw.create_user_field(b, "Other", [{"label": "X", "type": "yesno"}], False)    # U0001, another definition


_r, _b = _dy_import("dy_conflict", prepare=_dy_prepare_other_keys)
check("diary import: days whose keys do not fit the field list here are counted as conflicts and not imported",
      _r["ok"] is True and _r["errors"] == 0 and _r["diary_conflicts"] == 2 and _r["diary_days_copied"] == 1
      and _r["diary_master"] == "kept")
check("diary import: only the day without a key was imported, the two others are not there",
      sorted(_dyr.list_days(_b)) == [_DY_D2] and _dyr.read_master(_b)[1]["fields"]["U0001"]["name"] == "Other")
for _what, _mut in (("another unit", lambda d: d["values"][0].update(unit="ml")),
                    ("another type", lambda d: d["values"][0].update(type="yesno") or d["values"][0].pop("unit")),
                    ("another time setting", lambda d: d.update(with_time=False)),
                    ("another label", lambda d: d["values"][0].update(label="Zahl"))):
    def _prep(b, _mut=_mut):
        _dy_local_master(b)
        _m = _dyr.read_master(b)[1]
        _mut(_m["fields"]["U0001"])
        (b / "diary_data" / "fields.json").write_text(json.dumps(_m), encoding="utf-8")
    _r, _b = _dy_import("dy_conf_" + _what.replace(" ", "_"), prepare=_prep)
    check(f"diary import: a definition with {_what} is a conflict for the days that use it",
          _r["diary_conflicts"] == 1 and _DY_D1 not in _dyr.list_days(_b) and _r["diary_days_copied"] == 2)
def _dy_prepare_one_key(b):
    _dyw.create_user_field(b, "Pill", _DY_PILL, True)                  # only U0001 here


_r, _b = _dy_import("dy_onekey", prepare=_dy_prepare_one_key)
check("diary import: a key that is not in the field list here is a conflict", _r["diary_conflicts"] == 1
      and _r["diary_days_copied"] == 2 and _DY_D3 not in _dyr.list_days(_b))

# the field list
def _dy_prepare_damaged_list(b):
    (b / "diary_data").mkdir(parents=True)
    (b / "diary_data" / "fields.json").write_text("{ broken", encoding="utf-8")


_r, _b = _dy_import("dy_dlist", prepare=_dy_prepare_damaged_list)
check("diary import: a damaged field list here is restored from the container, the days follow",
      _r["ok"] is True and _r["diary_master"] == "restored" and _r["diary_days_copied"] == 3 and _dyr.read_master(_b)[0] == "ok")
check("diary import: the damaged field list is kept as fields.json.damaged",
      (_b / "diary_data" / "fields.json.damaged").read_text(encoding="utf-8") == "{ broken")

def _dy_prepare_both(b):
    _dy_import_into = _im.run_import_mirror(_DY_C, b, "pw")
    assert _dy_import_into["ok"] is True
    (b / "diary_data" / "fields.json").write_text("{ broken", encoding="utf-8")
    (b / "diary_data" / "days" / f"diary_{_DY_D2}.json").write_text("{ broken", encoding="utf-8")


_r, _b = _dy_import("dy_both", prepare=_dy_prepare_both)
check("diary import: a damaged day and a damaged list are both restored in one run (the days first)",
      _r["ok"] is True and _r["diary_master"] == "restored" and _r["diary_days_copied"] == 1 and _r["diary_days_skipped"] == 2
      and _dyr.read_master(_b)[0] == "ok" and _dyr.read_day(_b, _DY_D2)[0] == "ok")

def _dy_prepare_newer_day(b):
    _src2 = _TMPDIR / "dy_src_two"
    shutil.rmtree(_src2, ignore_errors=True)
    _src2.mkdir(parents=True)
    for i, n in enumerate(("A", "B", "C"), 1):
        _dyw.create_user_field(_src2, n, _DY_PILL, False)
    _dyw.save_day(_src2, _DY_D1, "uses U0003", {"U0003": [{"values": {"Anzahl": 1}}]}, now=_dyt(2026, 3, 1, 9))
    (b / "diary_data" / "days").mkdir(parents=True)
    (b / "diary_data" / "days" / f"diary_{_DY_D1}.json").write_bytes((_src2 / "diary_data" / "days" / f"diary_{_DY_D1}.json").read_bytes())


_r, _b = _dy_import("dy_behind", prepare=_dy_prepare_newer_day)
check("diary import: a field list of the container that lacks a key of a day here is refused, told and not an error",
      _r["ok"] is True and _r["errors"] == 0 and _r["diary_master"] == "refused:copy_behind" and not (_b / "diary_data" / "fields.json").exists())
check("diary import: the days of the container are still restored (the container's list is the reference)",
      _r["diary_days_copied"] == 2 and _r["diary_days_skipped"] == 1)

_r, _b = _dy_import("dy_nomaster", container=_dy_container("nomaster", _DY_NO_MASTER))
check("diary import: without a field list in the container the days are restored and no list is made",
      _r["ok"] is True and _r["diary_days_copied"] == 3 and _r["diary_master"] == "kept" and not (_b / "diary_data" / "fields.json").exists())
_bad_master = dict(_DY_FILES)
_bad_master[_DY_F] = b"{ nope"
_r, _b = _dy_import("dy_badmaster", container=_dy_container("badmaster", _bad_master))
check("diary import: a field list in the container that fails its checks is an error, told, not written; the days still come",
      _r["ok"] is False and _r["errors"] == 1 and _r["diary_master"] == "refused:copy_invalid" and _r["diary_days_copied"] == 3
      and not (_b / "diary_data" / "fields.json").exists())

def _dy_prepare_newer_list(b):
    (b / "diary_data").mkdir(parents=True)
    (b / "diary_data" / "fields.json").write_text(json.dumps({"schema_version": 2}), encoding="utf-8")


_r, _b = _dy_import("dy_newer", prepare=_dy_prepare_newer_list)
check("diary import: a field list here of a newer version stops the diary section, nothing is written, no error",
      _r["ok"] is True and _r["diary_days_copied"] == 0 and _r["diary_conflicts"] == 0 and _r["diary_master"] == "kept"
      and _dyr.list_days(_b) == [] and json.loads((_b / "diary_data" / "fields.json").read_text(encoding="utf-8")) == {"schema_version": 2})
_r, _b = _dy_import("dy_newer_dry", prepare=_dy_prepare_newer_list, dry=True)
check("diary import dry run: a field list of a newer version counts nothing", _r["diary_to_copy"] == 0)

# names and bytes the container brings
_odd = dict(_DY_FILES)
_odd["diary_data/days/notes.txt"] = b"x"
_odd["diary_data/other.json"] = b"{}"
_odd["diary_data/days/diary_2026-13-01.json"] = b"{}"
_r, _b = _dy_import("dy_odd", container=_dy_container("odd", _odd))
check("diary import: names that are not the field list or a day file are left out with no error",
      _r["ok"] is True and _r["diary_days_copied"] == 3 and not (_b / "diary_data" / "other.json").exists()
      and not (_b / "diary_data" / "days" / "notes.txt").exists() and len(_dyr.list_days(_b)) == 3)
_corrupt = dict(_DY_FILES)
_corrupt[_DY_REL[_DY_D2]] = b"{ not json"
_r, _b = _dy_import("dy_corrupt", container=_dy_container("corrupt", _corrupt))
check("diary import: a day of the container that is no JSON is an error, the other days still come",
      _r["ok"] is False and _r["errors"] == 1 and _r["diary_days_copied"] == 2 and _DY_D2 not in _dyr.list_days(_b))
_mismatch = dict(_DY_FILES)
_mismatch[_DY_REL[_DY_D2]] = _DY_FILES[_DY_REL[_DY_D1]]          # the content of day 1 under the name of day 2
_r, _b = _dy_import("dy_mismatch", container=_dy_container("mismatch", _mismatch))
check("diary import: a day whose date is not the one of its name fails its checks: an error, not written",
      _r["ok"] is False and _r["errors"] == 1 and _r["diary_days_copied"] == 2 and _DY_D2 not in _dyr.list_days(_b))
_notdict = dict(_DY_FILES)
_notdict[_DY_REL[_DY_D2]] = b"[1, 2]"
_r, _b = _dy_import("dy_notdict", container=_dy_container("notdict", _notdict))
check("diary import: a day that is JSON but no object is an error", _r["errors"] == 1 and _r["diary_days_copied"] == 2)

import garmin_container as _dy_container_mod
_real_fulfill = _dy_container_mod.fulfill_order


def _fulfill_without(order_rel):
    def _f(*args, **kwargs):
        got = _real_fulfill(*args, **kwargs)
        got.pop(order_rel, None)
        return got
    return _f


with patch.object(_dy_container_mod, "fulfill_order", _fulfill_without(_DY_REL[_DY_D3])):
    _r, _b = _dy_import("dy_nobytes")
check("diary import: a file that was ordered and not delivered is an error, the others come",
      _r["ok"] is False and _r["errors"] == 1 and _r["diary_days_copied"] == 2)
with patch.object(_dy_container_mod, "fulfill_order", _fulfill_without(_DY_F)):
    _r, _b = _dy_import("dy_nomasterbytes")
check("diary import: a field list that was ordered and not delivered is an error", _r["errors"] == 1 and _r["diary_days_copied"] == 3)

# safety of the paths
for _label, _evil_path in (("a path that climbs out of the archive", "../outside/diary_data/fields.json"),
                           ("a Windows device name", "diary_data/days/NUL.json"),
                           ("a device name behind a dot", "diary_data/COM1.json")):
    _evil = dict(_DY_FILES)
    _evil[_evil_path] = b"{}"
    _r, _b = _dy_import("dy_evil", container=_dy_container("evil", _evil))
    check(f"diary import: {_label} stops the whole import, nothing is written",
          _r["ok"] is False and "rejected container path" in _r["error"] and not (_b / "diary_data").exists()
          and not (_b.parent / "outside").exists())
    _r, _b = _dy_import("dy_evil_dry", container=_dy_container("evil", _evil), dry=True)
    check(f"diary import dry run: {_label} is rejected too", _r["ok"] is False and "rejected container path" in _r["error"])

# without the diary package
with patch.dict(sys.modules, {"diary": None}):
    _r, _b = _dy_import("dy_nopkg")
    _rd_dry, _bd = _dy_import("dy_nopkg_dry", dry=True)
check("diary import: without the diary package the section is not imported (told in the log), no error, nothing written",
      _r["ok"] is True and _r["diary_days_copied"] == 0 and _r["diary_days_skipped"] == 0 and _r["diary_master"] == "kept"
      and not (_b / "diary_data").exists() and _rd_dry["diary_to_copy"] == 0)

# the pieces
_o, _k = _im._analyse_diary_delta_container([], Path("x"))
check("_analyse_diary_delta_container: no files, nothing ordered", (_o, _k) == ([], 0))
check("_diary_keys_fit: no reference list contradicts nothing", _im._diary_keys_fit({"key_snapshot": {"U0001": {"name": "a"}}}, None) is True)
_ref = {"fields": {"U0001": {"name": "Pill", "set": "user", "with_time": True, "values": _DY_PILL, "favorite": True, "archived": False}}}
_same = {"key_snapshot": {"U0001": {"name": "Other name", "set": "user", "with_time": True, "values": _DY_PILL}}}
check("_diary_keys_fit: the same definition under another name fits; flags do not matter", _im._diary_keys_fit(_same, _ref) is True)
check("_diary_keys_fit: a day without keys fits", _im._diary_keys_fit({"key_snapshot": {}}, _ref) is True)
check("_diary_keys_fit: an unknown key does not fit", _im._diary_keys_fit({"key_snapshot": {"U0002": _same["key_snapshot"]["U0001"]}}, _ref) is False)
check("_diary_keys_fit: another set does not fit",
      _im._diary_keys_fit({"key_snapshot": {"U0001": {**_same["key_snapshot"]["U0001"], "set": "garmin"}}}, _ref) is False)
# more edges (found while designing the mutants)
_r, _b = _dy_import("dy_odd2", container=_dy_container("odd2", _odd))
check("diary import: names that are not recognised are not counted as kept days", _r["diary_days_skipped"] == 0 and _r["diary_conflicts"] == 0)
_ref_mut = json.loads(_DY_FILES[_DY_F])
_ref_mut["fields"]["U0001"]["values"][0]["unit"] = "ml"
_inconsistent = dict(_DY_FILES)
_inconsistent[_DY_F] = json.dumps(_ref_mut).encode("utf-8")
_r, _b = _dy_import("dy_refmaster", container=_dy_container("refmaster", _inconsistent))
check("diary import: with no field list here the one of the container is the reference: a day that contradicts it is a conflict",
      _r["ok"] is True and _r["diary_conflicts"] == 1 and _r["diary_days_copied"] == 2 and _DY_D1 not in _dyr.list_days(_b)
      and _r["diary_master"] == "restored")
_hollow = dict(_DY_FILES)
_hollow[_DY_F] = b'{"schema_version": 1}'
_r, _b = _dy_import("dy_hollow", container=_dy_container("hollow", _hollow))
check("diary import: a field list that is JSON but fails its checks is no reference and is refused as an error; the days still come",
      _r["ok"] is False and _r["errors"] == 1 and _r["diary_master"] == "refused:copy_invalid" and _r["diary_days_copied"] == 3)
with patch.object(_dyw, "restore_day", return_value={"status": "rejected", "reason": "day_exists"}):
    _r, _b = _dy_import("dy_race1")
check("diary import: a day that turns out to be there (another writer) is kept, not an error", _r["ok"] is True and _r["diary_days_skipped"] == 3
      and _r["diary_days_copied"] == 0)
with patch.object(_dyw, "restore_day", return_value={"status": "rejected", "reason": "day_unsupported"}):
    _r, _b = _dy_import("dy_race2")
check("diary import: a day of a newer version that turns up is kept, not an error", _r["ok"] is True and _r["diary_days_skipped"] == 3)
with patch.object(_dyw, "restore_day", return_value={"status": "failed", "reason": "write_failed"}):
    _r, _b = _dy_import("dy_failed")
check("diary import: a day that cannot be written is an error", _r["ok"] is False and _r["errors"] == 3 and _r["diary_days_copied"] == 0)
with patch.object(_dyw, "restore_day", return_value={"status": "rejected", "reason": "copy_invalid"}):
    _r, _b = _dy_import("dy_invalid")
check("diary import: a day the writer finds invalid is an error", _r["ok"] is False and _r["errors"] == 3)
with patch.object(_dyw, "restore_master", return_value={"status": "failed", "reason": "write_failed"}):
    _r, _b = _dy_import("dy_mfailed")
check("diary import: a field list that cannot be written is an error and told", _r["ok"] is False and _r["errors"] == 1
      and _r["diary_master"] == "refused:write_failed" and _r["diary_days_copied"] == 3)

# ══════════════════════════════════════════════════════════════════════════════
#  4h5. garmin_import_mirror — the Personal sections of the container (v1.7.9.5, block P4c-2)
# ══════════════════════════════════════════════════════════════════════════════
section("4h5. garmin_import_mirror — Personal sections (v1.7.9.5)")
import contextlib as _ctl5
import garmin_personal_finish as _fin5
import garmin_personal_writer as _pw5
import garmin_writer as _wr5
from gla_testenv import _cfg_values as _cv5

_PP_D1, _PP_D2, _PP_D3 = "2026-11-10", "2026-11-11", "2026-11-12"
_PP_PRE = "garmin_data/personal"


def _pp_raw(day, steps=4321):
    """A raw day with heart-rate values: the label is "high"."""
    return {"date": day, "heart_rates": {"heartRateValues": [[1000, 60], [1001, 61]], "restingHeartRate": 50},
            "user_summary": {"totalSteps": steps}}


def _pp_std(day, steps=777):
    """A raw day with the step count only: the label is "standard"."""
    return {"date": day, "user_summary": {"totalSteps": steps}}


@_ctl5.contextmanager
def _pp_env(name):
    """An isolated archive: log, raw, summary and the Personal silo in a fresh folder."""
    with _isolated_log_env(name) as _bb:
        with _cv5(PERSONAL_DIR=_bb / "personal", PERSONAL_RAW_DIR=_bb / "personal" / "raw",
                  PERSONAL_SOURCE_DIR=_bb / "personal" / "source", SUMMARY_DIR=_bb / "summary"):
            yield _bb


def _pp_make(days, counter=True):
    """{day: raw dict} -> (raw files, source files, counter bytes), each {container path: bytes}, made by the writer itself."""
    with _pp_env("pp_make") as _bb:
        for d, raw in days.items():
            assert _pw5.write_day(d, {"sleep": {"a": [1, 2, 3, d]}}, raw, fetched_at="2026-11-20T08:00:00") == _pw5.WRITTEN
        if counter:
            _pw5.record_empty_answer("2026-11-09")
        raws = {f"{_PP_PRE}/raw/{cfg.PERSONAL_FILE_PREFIX}{d}.json": (cfg.PERSONAL_RAW_DIR / f"{cfg.PERSONAL_FILE_PREFIX}{d}.json").read_bytes() for d in days}
        srcs = {f"{_PP_PRE}/source/{cfg.PERSONAL_SOURCE_FILE_PREFIX}{d}.json": (cfg.PERSONAL_SOURCE_DIR / f"{cfg.PERSONAL_SOURCE_FILE_PREFIX}{d}.json").read_bytes() for d in days}
        ctr = (cfg.PERSONAL_DIR / cfg.PERSONAL_EMPTY_FILE_NAME).read_bytes() if counter else None
    return raws, srcs, ctr


def _pp_container(path, entries=(), api_raws=None, p_raw=None, p_src=None, bulk=None):
    sec = _mirror_sections(days=[], raws=api_raws)
    sec["quality_log"]["garmin_data/log/quality_log.json"] = _jb({"days": list(entries)})
    if p_raw is not None:
        sec["personal"] = dict(p_raw)
    if p_src is not None:
        sec["personal_source"] = dict(p_src)
    if bulk is not None:
        sec["bulk"] = dict(bulk)
    _craft_container(path, sec)


def _pp_rel(which, day):
    prefix = cfg.PERSONAL_FILE_PREFIX if which == "raw" else cfg.PERSONAL_SOURCE_FILE_PREFIX
    return f"{_PP_PRE}/{which}/{prefix}{day}.json"


_PP_RAWS, _PP_SRCS, _PP_CTR = _pp_make({_PP_D1: _pp_raw(_PP_D1), _PP_D2: _pp_std(_PP_D2)})
_PP_CTR_REL = f"{_PP_PRE}/{cfg.PERSONAL_EMPTY_FILE_NAME}"
_PP_FULL = {**_PP_RAWS, _PP_CTR_REL: _PP_CTR}
_PP_BASE = {"raw_copied": 0, "raw_skipped": 0, "context_copied": 0, "source_copied": 0, "bulk_copied": 0,
            "bulk_skipped": 0, "originals_copied": 0, "export_days": 0, "errors": 0, "ok": True}
_pp_c1 = _M4H / "pp1.gla"
_pp_container(_pp_c1, p_raw=_PP_FULL, p_src=_PP_SRCS)


def _pp_entries():
    return {e["date"]: e for e in quality._load_quality_log()["days"]}


def _pp_tree(root):
    return {} if not root.exists() else {p.relative_to(root).as_posix(): (p.stat().st_mtime_ns, p.read_bytes()) for p in sorted(root.rglob("*")) if p.is_file()}


# -- an empty archive gets the Personal store, byte for byte, and what a Personal run gives its days ---------------------
_pp_seq = []
_real_pw_import, _real_raw_import, _real_bulk_import = _pw5.import_day_file, _im._import_raw_from_bytes, _im._import_bulk_from_bytes


def _pp_spy_pw(which, day, data):
    _pp_seq.append(("personal", which, day))
    return _real_pw_import(which, day, data)


def _pp_spy_raw(*a, **k):
    _pp_seq.append(("raw",))
    return _real_raw_import(*a, **k)


def _pp_spy_bulk(*a, **k):
    _pp_seq.append(("bulk",))
    return _real_bulk_import(*a, **k)


with _pp_env("pp_empty") as _b:
    with patch.object(_pw5, "import_day_file", _pp_spy_pw), patch.object(_im, "_import_raw_from_bytes", _pp_spy_raw), \
            patch.object(_im, "_import_bulk_from_bytes", _pp_spy_bulk):
        _r = _im.run_import_mirror(_pp_c1, _b, "pw")
    check("4h5 empty archive: ok, 4 day files written, nothing skipped, the base counts unchanged, the two new keys named",
          _r == {**_PP_BASE, "personal_copied": 4, "personal_skipped": 0})
    check("4h5 order: bulk first, then the source days, then the raw days of the Personal store, the raw import of the API last",
          _pp_seq == [("bulk",), ("personal", "source", _PP_D1), ("personal", "source", _PP_D2),
                      ("personal", "raw", _PP_D1), ("personal", "raw", _PP_D2), ("raw",)])
    check("4h5 the day files and the counter file are in the store byte for byte",
          all((cfg.PERSONAL_RAW_DIR / p.rsplit("/", 1)[1]).read_bytes() == b for p, b in _PP_RAWS.items())
          and all((cfg.PERSONAL_SOURCE_DIR / p.rsplit("/", 1)[1]).read_bytes() == b for p, b in _PP_SRCS.items())
          and (cfg.PERSONAL_DIR / cfg.PERSONAL_EMPTY_FILE_NAME).read_bytes() == _PP_CTR)
    _e = _pp_entries()
    check("4h5 a summary/ file is made for each Personal day",
          all((cfg.SUMMARY_DIR / f"garmin_{d}.json").is_file() for d in (_PP_D1, _PP_D2)))
    check("4h5 each Personal day has an entry: source personal, write False, no recheck, the label of the day (high / standard)",
          set(_e) == {_PP_D1, _PP_D2} and all(_e[d]["source"] == "personal" and _e[d]["write"] is False and _e[d]["recheck"] is False for d in _e)
          and _e[_PP_D1]["quality"] == "high" and _e[_PP_D2]["quality"] == "standard")
    check("4h5 each Personal day is marked (entry personal, fetched today)",
          all(isinstance(_e[d].get("personal"), dict) and _e[d]["personal"].get("fetched") for d in _e))

    # the same container again: nothing changes
    _before = (_pp_tree(cfg.PERSONAL_DIR), _pp_tree(cfg.SUMMARY_DIR), {d: dict(e) for d, e in _pp_entries().items()})
    _r = _im.run_import_mirror(_pp_c1, _b, "pw")
    check("4h5 the same container again: 0 written, 4 skipped, no error",
          _r == {**_PP_BASE, "personal_copied": 0, "personal_skipped": 4})
    check("4h5 ... the store, summary/ and the entries are as they were (bytes and mtimes), still one entry per day",
          _before == (_pp_tree(cfg.PERSONAL_DIR), _pp_tree(cfg.SUMMARY_DIR), {d: dict(e) for d, e in _pp_entries().items()})
          and len(quality._load_quality_log()["days"]) == 2)

# -- the dry run ----------------------------------------------------------------------------------------------------------
with _pp_env("pp_dry") as _b:
    _r = _im.run_import_mirror(_pp_c1, _b, "pw", dry_run=True)
    check("4h5 dry run: personal_to_copy counts the 4 day files missing here by name; nothing is written (no store, no summary)",
          _r["ok"] is True and _r["personal_to_copy"] == 4 and not cfg.PERSONAL_DIR.exists() and not cfg.SUMMARY_DIR.exists())
    _im.run_import_mirror(_pp_c1, _b, "pw")
    check("4h5 dry run after the import: 0 left to copy", _im.run_import_mirror(_pp_c1, _b, "pw", dry_run=True)["personal_to_copy"] == 0)
    _pw5_src_gone = cfg.PERSONAL_SOURCE_DIR / f"{cfg.PERSONAL_SOURCE_FILE_PREFIX}{_PP_D2}.json"
    _pw5_src_gone.unlink()
    check("4h5 dry run: counted by the name of the kind and the day (a missing source day counts, the raw day of that day does not)",
          _im.run_import_mirror(_pp_c1, _b, "pw", dry_run=True)["personal_to_copy"] == 1)

_pp_c_asym = _M4H / "pp_asym.gla"
_pp_container(_pp_c_asym, p_raw=_PP_RAWS, p_src={_pp_rel("source", _PP_D1): _PP_SRCS[_pp_rel("source", _PP_D1)]})
with _pp_env("pp_asym") as _b:
    for _w, _d in (("raw", _PP_D1), ("raw", _PP_D2)):
        _pw5.import_day_file(_w, _d, _PP_RAWS[_pp_rel("raw", _d)])
    check("4h5 dry run with different days in the two sections (raw: 2 days here, source: 1 day missing): exactly 1 to copy "
          "(a mix-up of the kinds gives 2)",
          _im.run_import_mirror(_pp_c_asym, _b, "pw", dry_run=True)["personal_to_copy"] == 1)

# -- a container without the sections imports as before ---------------------------------------------------------------------
with _pp_env("pp_none") as _b:
    with patch.object(_pw5, "import_day_file") as _spy_f, patch.object(_pw5, "import_empty_answers") as _spy_c:
        _r = _im.run_import_mirror(_arch, _b, "pw")
        _rd = _im.run_import_mirror(_arch, _b, "pw", dry_run=True)
    check("4h5 a container without the Personal sections: no personal key in the result or the dry run, the writer is not called, no store made",
          not any(k.startswith("personal") for k in _r) and not any(k.startswith("personal") for k in _rd)
          and not _spy_f.called and not _spy_c.called and not cfg.PERSONAL_DIR.exists())

# -- the order sent to the container: only sections that have files ------------------------------------------------------------
_pp_c_ctr = _M4H / "pp_ctr.gla"
_pp_container(_pp_c_ctr, p_raw={_PP_CTR_REL: _PP_CTR})
_real_fulfill = sys.modules["garmin_container"].fulfill_order
_pp_orders = []


def _pp_spy_fulfill(path, password, order, **kw):
    _pp_orders.append({k: list(v) for k, v in order.items()})
    return _real_fulfill(path, password, order, **kw)


with _pp_env("pp_order") as _b:
    with patch.object(sys.modules["garmin_container"], "fulfill_order", _pp_spy_fulfill):
        _im.run_import_mirror(_pp_c1, _b, "pw")
        _im.run_import_mirror(_pp_c_ctr, _b, "pw")
        _im.run_import_mirror(_arch, _b, "pw")
    check("4h5 the order names personal_source and personal when the container has them (the counter file with the raw days)",
          set(_pp_orders[0]["personal_source"]) == set(_PP_SRCS) and set(_pp_orders[0]["personal"]) == set(_PP_FULL))
    check("4h5 a container with the counter file only: the order has personal and no personal_source; one without the sections: neither key",
          set(_pp_orders[1]) >= {"personal"} and "personal_source" not in _pp_orders[1]
          and not any(k.startswith("personal") for k in _pp_orders[2]))

# -- a container with the counter file only ----------------------------------------------------------------------------------
with _pp_env("pp_ctr") as _b:
    _r = _im.run_import_mirror(_pp_c_ctr, _b, "pw")
    check("4h5 counter file only: ok, no day files, the counter file written, no entry, no summary, the keys are there",
          _r == {**_PP_BASE, "personal_copied": 0, "personal_skipped": 0}
          and (cfg.PERSONAL_DIR / cfg.PERSONAL_EMPTY_FILE_NAME).read_bytes() == _PP_CTR
          and not cfg.SUMMARY_DIR.exists() and quality._load_quality_log()["days"] == [])

# -- a source day without its raw day, a raw day without its source -------------------------------------------------------------
_pp_c_src = _M4H / "pp_src.gla"
_pp_container(_pp_c_src, p_src={_pp_rel("source", _PP_D1): _PP_SRCS[_pp_rel("source", _PP_D1)]})
_pp_c_raw = _M4H / "pp_raw.gla"
_pp_container(_pp_c_raw, p_raw={_pp_rel("raw", _PP_D1): _PP_RAWS[_pp_rel("raw", _PP_D1)]})
with _pp_env("pp_srconly") as _b:
    _r = _im.run_import_mirror(_pp_c_src, _b, "pw")
    check("4h5 a source day alone: written, but no summary, no entry, no mark (they follow the raw day)",
          _r["personal_copied"] == 1 and _r["errors"] == 0 and _pw5.list_source_days() == [_PP_D1] and _pw5.list_days() == []
          and not cfg.SUMMARY_DIR.exists() and quality._load_quality_log()["days"] == [])
with _pp_env("pp_rawonly") as _b:
    _r = _im.run_import_mirror(_pp_c_raw, _b, "pw")
    check("4h5 a raw day alone: written with its summary, entry and mark; no source day made up",
          _r["personal_copied"] == 1 and _r["errors"] == 0 and _pw5.list_days() == [_PP_D1] and _pw5.list_source_days() == []
          and _pp_entries()[_PP_D1]["source"] == "personal" and (cfg.SUMMARY_DIR / f"garmin_{_PP_D1}.json").is_file())

# -- names the importer does not know are left out with a warning, never an error ----------------------------------------------
_pp_c_odd = _M4H / "pp_odd.gla"
_pp_container(_pp_c_odd, p_raw={**_PP_FULL, f"{_PP_PRE}/raw/notes.txt": b"x", f"{_PP_PRE}/raw/{cfg.PERSONAL_EMPTY_FILE_NAME}": b"{}",
                                _pp_rel("source", _PP_D3): _PP_SRCS[_pp_rel("source", _PP_D1)]},
              p_src={**_PP_SRCS, f"{_PP_PRE}/source/stray.bin": b"y", _pp_rel("raw", _PP_D3): _PP_RAWS[_pp_rel("raw", _PP_D1)]})
with _pp_env("pp_odd") as _b:
    _r, _calls = _im_logged(_im.run_import_mirror, _pp_c_odd, _b, "pw")
    _warn = [m for lvl, m in _calls if lvl == "warning" and "skipped" in m]
    check("4h5 unknown names (a stray file, the counter name in raw/, a source name in personal, a raw name in personal_source): "
          "five warnings, no error, the valid files are imported",
          len(_warn) == 5 and _r["errors"] == 0 and _r["ok"] is True and _r["personal_copied"] == 4
          and _pw5.list_days() == [_PP_D1, _PP_D2] and _pw5.list_source_days() == [_PP_D1, _PP_D2])
    check("4h5 ... nothing was written for them (no day of the third date, no stray file)",
          _PP_D3 not in _pw5.list_days() and _PP_D3 not in _pw5.list_source_days()
          and sorted(p.name for p in cfg.PERSONAL_RAW_DIR.iterdir()) == sorted(p.rsplit("/", 1)[1] for p in _PP_RAWS))

# -- P4e: a file named like the key file is never a day file of the Personal store -------------------------------------------------
_pp_key_names = [f"{_PP_PRE}/personal_key.enc", f"{_PP_PRE}/raw/personal_key.enc"]
_pp_c_key = _M4H / "pp_key.gla"
_pp_container(_pp_c_key, p_raw={**_PP_FULL, **{n: b"SENTINEL-KEY-TEXT" for n in _pp_key_names}},
              p_src={**_PP_SRCS, f"{_PP_PRE}/source/personal_key.enc": b"SENTINEL-KEY-TEXT"})
with _pp_env("pp_key") as _b:
    _r, _calls = _im_logged(_im.run_import_mirror, _pp_c_key, _b, "pw")
    _warn = [m for lvl, m in _calls if lvl == "warning" and "skipped" in m and "personal_key" in m]
    check("4h5 P4e files named personal_key.enc in personal (root and raw/) and personal_source: three warnings, no error, the valid files come",
          len(_warn) == 3 and _r["errors"] == 0 and _r["ok"] is True and _r["personal_copied"] == 4
          and _pw5.list_days() == [_PP_D1, _PP_D2] and _pw5.list_source_days() == [_PP_D1, _PP_D2])
    _written = [p for p in _b.rglob("*") if p.is_file()]
    check("4h5 P4e ... no file of that name and no byte of its content was written anywhere below the archive",
          not any("personal_key" in p.name for p in _written)
          and not any(b"SENTINEL-KEY-TEXT" in p.read_bytes() for p in _written))

# -- what the writer refuses or keeps ----------------------------------------------------------------------------------------------
_bad_head = json.loads(_PP_RAWS[_pp_rel("raw", _PP_D1)].decode("utf-8"))
_bad_head["origin"] = "gdpr_export"
_pp_c_bad = _M4H / "pp_bad.gla"
_pp_container(_pp_c_bad, p_raw={**_PP_FULL, _pp_rel("raw", _PP_D1): _jb(_bad_head)}, p_src=_PP_SRCS)
with _pp_env("pp_bad") as _b:
    _r = _im.run_import_mirror(_pp_c_bad, _b, "pw")
    check("4h5 a raw day with a wrong origin: one error (ok False), the other three day files come, no entry for the refused day",
          _r["errors"] == 1 and _r["ok"] is False and _r["personal_copied"] == 3
          and _pw5.list_days() == [_PP_D2] and set(_pp_entries()) == {_PP_D2})
_newer = json.loads(_PP_RAWS[_pp_rel("raw", _PP_D1)].decode("utf-8"))
_newer["schema_version"] = 2
_pp_c_newer = _M4H / "pp_newer.gla"
_pp_container(_pp_c_newer, p_raw={**_PP_FULL, _pp_rel("raw", _PP_D1): _jb(_newer)}, p_src=_PP_SRCS)
with _pp_env("pp_newer") as _b:
    _r = _im.run_import_mirror(_pp_c_newer, _b, "pw")
    check("4h5 a raw day of a newer schema stays in the container: skipped, no error, nothing written for that day, no entry",
          _r["errors"] == 0 and _r["ok"] is True and _r["personal_copied"] == 3 and _r["personal_skipped"] == 1
          and _pw5.list_days() == [_PP_D2] and set(_pp_entries()) == {_PP_D2})
_pp_full_raws, _pp_full_srcs, _ = _pp_make({_PP_D1: {**_pp_raw(_PP_D1), "user_summary": {"totalSteps": 4321, "totalDistance": 99, "activeKilocalories": 7}}}, counter=False)
with _pp_env("pp_fuller") as _b:
    for _k, _v in _pp_full_raws.items():
        (cfg.PERSONAL_RAW_DIR).mkdir(parents=True, exist_ok=True)
        (cfg.PERSONAL_RAW_DIR / _k.rsplit("/", 1)[1]).write_bytes(_v)
    _local_before = _pp_tree(cfg.PERSONAL_RAW_DIR)
    _r = _im.run_import_mirror(_pp_c1, _b, "pw")
    check("4h5 a fuller day here stays (kept: skipped, no error); the other three files are written",
          _r["errors"] == 0 and _r["personal_copied"] == 3 and _r["personal_skipped"] == 1
          and _pp_tree(cfg.PERSONAL_RAW_DIR)[f"{cfg.PERSONAL_FILE_PREFIX}{_PP_D1}.json"] == _local_before[f"{cfg.PERSONAL_FILE_PREFIX}{_PP_D1}.json"])

# -- the counter file ------------------------------------------------------------------------------------------------------------------
with _pp_env("pp_ctr_local") as _b:
    cfg.PERSONAL_DIR.mkdir(parents=True, exist_ok=True)
    _own_ctr = b'{"schema_version":1,"days":{"2026-01-01":{"empty_answers":5}}}'
    (cfg.PERSONAL_DIR / cfg.PERSONAL_EMPTY_FILE_NAME).write_bytes(_own_ctr)
    _r = _im.run_import_mirror(_pp_c1, _b, "pw")
    check("4h5 local counters win: the local counter file stays as it was, nothing merged, no error, not counted as a day file",
          _r["errors"] == 0 and _r["personal_copied"] == 4 and (cfg.PERSONAL_DIR / cfg.PERSONAL_EMPTY_FILE_NAME).read_bytes() == _own_ctr)
_bad_ctr = _M4H / "pp_badctr.gla"
_pp_container(_bad_ctr, p_raw={_PP_CTR_REL: b"[1, 2]"})
with _pp_env("pp_ctr_bad") as _b:
    _r = _im.run_import_mirror(_bad_ctr, _b, "pw")
    check("4h5 a counter file that is no counter file: one error, nothing written", _r["errors"] == 1 and _r["ok"] is False and not cfg.PERSONAL_DIR.exists())

# -- an existing summary is not made again; marks for the days written and the catch-up of the missing ones ------------------------------------------------------------
with _pp_env("pp_summary") as _b:
    cfg.SUMMARY_DIR.mkdir(parents=True, exist_ok=True)
    (cfg.SUMMARY_DIR / f"garmin_{_PP_D1}.json").write_text("LOCAL-SUMMARY-DO-NOT-TOUCH", encoding="utf-8")
    _r = _im.run_import_mirror(_pp_c1, _b, "pw")
    check("4h5 a day that has a summary/ file keeps it (the other day gets one), and still gets its entry and mark",
          (cfg.SUMMARY_DIR / f"garmin_{_PP_D1}.json").read_text(encoding="utf-8") == "LOCAL-SUMMARY-DO-NOT-TOUCH"
          and (cfg.SUMMARY_DIR / f"garmin_{_PP_D2}.json").read_text(encoding="utf-8") != "LOCAL-SUMMARY-DO-NOT-TOUCH"
          and _r["errors"] == 0 and "personal" in _pp_entries()[_PP_D1])
with _pp_env("pp_nomark") as _b:
    _pw5.import_day_file("raw", _PP_D1, _PP_RAWS[_pp_rel("raw", _PP_D1)])
    _pw5.import_day_file("source", _PP_D1, _PP_SRCS[_pp_rel("source", _PP_D1)])
    _put_log({"days": [{"date": _PP_D1, "quality": "high", "source": "personal", "write": False}]})
    cfg.SUMMARY_DIR.mkdir(parents=True, exist_ok=True)
    (cfg.SUMMARY_DIR / f"garmin_{_PP_D1}.json").write_text("{}", encoding="utf-8")
    _r, _calls = _im_logged(_im.run_import_mirror, _pp_c1, _b, "pw")
    check("4h5 a day that was already here unchanged gets its missing mark from the catch-up (P4d-1), as the day that came does; the log line names the one made good",
          _r["personal_copied"] == 2 and _pp_entries()[_PP_D1].get("personal", {}).get("fetched")
          and _pp_entries()[_PP_D2].get("personal", {}).get("fetched") and any("1 made good" in m for lvl, m in _calls))

# -- the quality log may not be extended -----------------------------------------------------------------------------------------------------
with _pp_env("pp_logbad") as _b:
    cfg.QUALITY_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    cfg.QUALITY_LOG_FILE.write_text("{ this is not json", encoding="utf-8")
    _r, _calls = _im_logged(_im.run_import_mirror, _pp_c1, _b, "pw")
    check("4h5 a damaged quality log: the Personal days are stored, but no summary, entry or mark, one error, told loudly",
          _r["errors"] == 1 and _r["ok"] is False and _r["personal_copied"] == 4 and _pw5.list_days() == [_PP_D1, _PP_D2]
          and not cfg.SUMMARY_DIR.exists() and any(lvl == "error" and "not usable" in m for lvl, m in _calls)
          and not any("personal" in e for e in quality._load_quality_log()["days"]))
with _pp_env("pp_lognew") as _b:
    check("4h5 no quality log yet (a new archive) may be extended: entries and marks are made",
          not cfg.QUALITY_LOG_FILE.exists() and _im.run_import_mirror(_pp_c1, _b, "pw")["errors"] == 0 and set(_pp_entries()) == {_PP_D1, _PP_D2})

# -- the day of the API whose import failed is left out ------------------------------------------------------------------------------------------
_api_entry = {"date": _PP_D1, "quality": "high", "source": "api", "write": True}
_pp_c_fail = _M4H / "pp_apifail.gla"
_pp_container(_pp_c_fail, entries=[_api_entry], api_raws={_PP_D1: b"this is not json"}, p_raw=_PP_FULL, p_src=_PP_SRCS)
_pp_c_ok = _M4H / "pp_apiok.gla"
_pp_container(_pp_c_ok, entries=[_api_entry], api_raws={_PP_D1: _day_raw(_PP_D1, "high")}, p_raw=_PP_FULL, p_src=_PP_SRCS)
with _pp_env("pp_apifail") as _b:
    _r = _im.run_import_mirror(_pp_c_fail, _b, "pw")
    check("4h5 a raw day of the API that cannot be imported: its error is counted, its Personal day is stored, but it gets no entry, "
          "no mark and no summary now (the other Personal day does)",
          _r["errors"] == 1 and _r["personal_copied"] == 4 and _PP_D1 not in _pp_entries() and _PP_D2 in _pp_entries()
          and not (cfg.SUMMARY_DIR / f"garmin_{_PP_D1}.json").exists())
    _r, _calls = _im_logged(_im.run_import_mirror, _pp_c_ok, _b, "pw")
    check("4h5 the next import with a good raw day fetches it: an entry of the API, none made up for it before; "
          "the Personal day (stored in the import before) is marked by the catch-up now (P4d-1), the log line says 0 marks and 1 made good",
          _r["errors"] == 0 and _r["raw_copied"] == 1 and _pp_entries()[_PP_D1]["source"] == "api"
          and _pp_entries()[_PP_D1].get("personal", {}).get("fetched")
          and any("0 marks, 1 made good" in m for lvl, m in _calls))
with _pp_env("pp_apiboth") as _b:
    _r = _im.run_import_mirror(_pp_c_ok, _b, "pw")
    check("4h5 a day that has a raw day of the API and a Personal day: one entry (the API's), no second entry, the day marked",
          _r["errors"] == 0 and _r["raw_copied"] == 1 and _r["personal_copied"] == 4
          and len([e for e in quality._load_quality_log()["days"] if e["date"] == _PP_D1]) == 1
          and _pp_entries()[_PP_D1]["source"] == "api" and "personal" in _pp_entries()[_PP_D1])

# -- a pure Personal day that is also an entry of the container's log ---------------------------------------------------------------------------------
_pp_p_entry = {"date": _PP_D2, "quality": "standard", "source": "personal", "write": False, "fields": {"steps": "standard"}}
_pp_c_ent = _M4H / "pp_entry.gla"
_pp_container(_pp_c_ent, entries=[_pp_p_entry], p_raw=_PP_FULL, p_src=_PP_SRCS)
with _pp_env("pp_entry") as _b:
    _r = _im.run_import_mirror(_pp_c_ent, _b, "pw")
    check("4h5 the entry of a pure Personal day in the container's log (write False, no raw file): no error, not an export day, one entry, marked",
          _r["errors"] == 0 and _r["export_days"] == 0 and _r["personal_copied"] == 4
          and len([e for e in quality._load_quality_log()["days"] if e["date"] == _PP_D2]) == 1
          and _pp_entries()[_PP_D2]["source"] == "personal" and "personal" in _pp_entries()[_PP_D2])
_pp_one = _pp_make({_D1: _pp_std(_D1)}, counter=False)
_pp_c_agg = _M4H / "pp_agg.gla"
_pp_container(_pp_c_agg, entries=[{"date": _D1, "quality": "standard", "source": "personal", "write": False, "fields": {"day": True}}],
              p_raw=_pp_one[0], p_src=_pp_one[1], bulk={_REL_D1_A: _BB["agg_d1"]})
with _pp_env("pp_agg") as _b:
    _r = _im.run_import_mirror(_pp_c_agg, _b, "pw")
    check("4h5 the same with daily values in the container: the export-day branch makes the entry, the finish step finds it (existing) and marks: "
          "exactly one entry, source personal",
          _r["errors"] == 0 and _r["export_days"] == 1 and _r["personal_copied"] == 2
          and [e["source"] for e in quality._load_quality_log()["days"] if e["date"] == _D1] == ["personal"] and "personal" in _pp_entries()[_D1])

# -- the import only touches the Personal days it had a part in ---------------------------------------------------------------------------------------------------------
with _pp_env("pp_scope") as _b:
    _pw5.write_day(_PP_D3, {"sleep": {"a": [1, 2, 3]}}, _pp_raw(_PP_D3), fetched_at="2026-11-20T08:00:00")
    _r = _im.run_import_mirror(_pp_c1, _b, "pw")
    check("4h5 a Personal day that is only here (not in the container) is left as it is: no summary, no entry, no mark made for it by the import",
          _r["errors"] == 0 and _PP_D3 in _pw5.list_days() and not (cfg.SUMMARY_DIR / f"garmin_{_PP_D3}.json").exists()
          and _PP_D3 not in _pp_entries() and set(_pp_entries()) == {_PP_D1, _PP_D2})

# -- days that were stored before are healed (summary, entry, mark), the order of the steps, a source-only container with a damaged log -----------------------------------
with _pp_env("pp_heal") as _b:
    for _d in (_PP_D1, _PP_D2):
        _pw5.import_day_file("raw", _d, _PP_RAWS[_pp_rel("raw", _d)])
        _pw5.import_day_file("source", _d, _PP_SRCS[_pp_rel("source", _d)])
    _r = _im.run_import_mirror(_pp_c1, _b, "pw")
    check("4h5 days that are in the store already (nothing written now) but have no summary, entry or mark get them from the import "
          "(the days of the container only)",
          _r["errors"] == 0 and _r["personal_copied"] == 0 and _r["personal_skipped"] == 4
          and all((cfg.SUMMARY_DIR / f"garmin_{d}.json").is_file() for d in (_PP_D1, _PP_D2))
          and set(_pp_entries()) == {_PP_D1, _PP_D2} and all("personal" in e for e in _pp_entries().values()))
_pp_hi = _pp_make({_D1: _pp_raw(_D1)}, counter=False)
_pp_c_lab = _M4H / "pp_label.gla"
_pp_container(_pp_c_lab, entries=[{"date": _D1, "quality": "standard", "source": "personal", "write": False, "fields": {"day": True}}],
              p_raw=_pp_hi[0], p_src=_pp_hi[1], bulk={_REL_D1_A: _BB["agg_d1"]})
with _pp_env("pp_label") as _b:
    _r = _im.run_import_mirror(_pp_c_lab, _b, "pw")
    check("4h5 the export-day branch comes before the finish step: the entry of the container's log (standard) is the one that stays, "
          "although the Personal day alone would give high",
          _r["errors"] == 0 and _r["export_days"] == 1 and _pp_entries()[_D1]["quality"] == "standard" and "personal" in _pp_entries()[_D1])
with _pp_env("pp_srclog") as _b:
    cfg.QUALITY_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    cfg.QUALITY_LOG_FILE.write_text("{ this is not json", encoding="utf-8")
    _r = _im.run_import_mirror(_pp_c_src, _b, "pw")
    check("4h5 a container with a source day only and a damaged quality log: nothing is to be made, so no error (the log gate only counts when a raw day is there)",
          _r["errors"] == 0 and _r["ok"] is True and _r["personal_copied"] == 1)

# -- failures of the finish step are errors, never silent ---------------------------------------------------------------------------------------------------
with _pp_env("pp_listfail") as _b:
    with patch.object(_fin5, "day_files", side_effect=PermissionError("no access: SECRET-PATH")):
        _r, _calls = _im_logged(_im.run_import_mirror, _pp_c1, _b, "pw")
    check("4h5 a store that cannot be listed is one error (never 'no day'): the days are stored, no entry, the log names the type only",
          _r["errors"] == 1 and _r["personal_copied"] == 4 and quality._load_quality_log()["days"] == []
          and any("PermissionError" in m for _l, m in _calls) and not any("SECRET-PATH" in m for _l, m in _calls))
_real_listdir = _fin5.os.listdir


def _pp_listdir(path="."):
    if Path(path) == cfg.PERSONAL_RAW_DIR:
        raise PermissionError("no access")
    return _real_listdir(path)


with _pp_env("pp_listdir") as _b:
    with patch.object(_fin5.os, "listdir", _pp_listdir):
        _r = _im.run_import_mirror(_pp_c1, _b, "pw")
    check("4h5 a Personal folder whose listing fails (only that folder; the raw/ listing of the finish step works) is one error, not 'no day': "
          "no summary, no entry, no mark; the days are stored",
          _r["errors"] == 1 and _r["personal_copied"] == 4 and quality._load_quality_log()["days"] == [] and not cfg.SUMMARY_DIR.exists())
with _pp_env("pp_finfail") as _b:
    with patch.object(_fin5, "apply_personal", side_effect=RuntimeError("boom: SECRET-VALUE")):
        _r, _calls = _im_logged(_im.run_import_mirror, _pp_c1, _b, "pw")
    check("4h5 an exception in the finish step is one error, the type only in the log, the import goes on (the Personal days are stored)",
          _r["errors"] == 1 and _r["personal_copied"] == 4 and any("RuntimeError" in m for _l, m in _calls)
          and not any("SECRET-VALUE" in m for _l, m in _calls))
with _pp_env("pp_sumfail") as _b:
    with patch.object(_wr5, "rebuild_summary", return_value=False):
        _r = _im.run_import_mirror(_pp_c1, _b, "pw")
    check("4h5 a summary that cannot be made: each such day is one error, it gets no entry and no mark",
          _r["errors"] == 2 and _r["ok"] is False and quality._load_quality_log()["days"] == [])
with _pp_env("pp_savefail") as _b:
    with patch.object(quality, "_save_quality_log", return_value=False):
        _r, _calls = _im_logged(_im.run_import_mirror, _pp_c1, _b, "pw")
    check("4h5 a quality log that cannot be saved after the finish step made entries: one error, told",
          _r["errors"] == 1 and any(lvl == "error" and "could not be saved" in m for lvl, m in _calls))
with _pp_env("pp_savefail2") as _b:
    with patch.object(quality, "_save_quality_log", return_value=False):
        _r = _im.run_import_mirror(_arch, _b, "pw")
    check("4h5 ... but a failed save without a Personal change adds no error (the earlier behaviour)", _r["errors"] == 0)

# -- bytes that do not come back ----------------------------------------------------------------------------------------------------------------------------------
_real_f2 = sys.modules["garmin_container"].fulfill_order


def _pp_dropping(path, password, order, **kw):
    got = _real_f2(path, password, order, **kw)
    got.pop(_pp_rel("raw", _PP_D2), None)
    got.pop(_PP_CTR_REL, None)
    return got


with _pp_env("pp_drop") as _b:
    with patch.object(sys.modules["garmin_container"], "fulfill_order", _pp_dropping):
        _r = _im.run_import_mirror(_pp_c1, _b, "pw")
    check("4h5 bytes of a day file and of the counter file that are not delivered: one error each, the others come",
          _r["errors"] == 2 and _r["personal_copied"] == 3 and _pw5.list_days() == [_PP_D1])

# -- progress -----------------------------------------------------------------------------------------------------------------------------------------------------------
_pp_many = {f"2026-10-{n:02d}": _pp_std(f"2026-10-{n:02d}", 100 + n) for n in range(1, 13)}
_pp_mr, _pp_ms, _ = _pp_make(_pp_many, counter=False)
_pp_c_many = _M4H / "pp_many.gla"
_pp_container(_pp_c_many, p_raw=_pp_mr, p_src=_pp_ms)
with _pp_env("pp_progress") as _b:
    _lines = []
    _r = _im.run_import_mirror(_pp_c_many, _b, "pw", progress=_lines.append)
    check("4h5 progress: the Personal day files give lines at the tenths, and the sections are announced when decrypted",
          _r["errors"] == 0 and _r["personal_copied"] == 24 and any("Personal day files" in t for t in _lines)
          and any("decrypting personal" in t for t in _lines))

# -- the guards of this block --------------------------------------------------------------------------------------------------------------------------------------------
_pp_src_text = (Path(__file__).parent.parent / "garmin" / "garmin_import_mirror.py").read_text(encoding="utf-8")
check("4h5 the importer imports the Personal modules only inside functions (the guard of the other modules is not changed by it)",
      not any(ln.startswith(("import garmin_personal", "from garmin_personal")) for ln in _pp_src_text.splitlines()))

# ══ 4h6 (v1.7.9.5, P4c-2b): names of the context and source sections ═══════════════════════════════════════════════════════════════════════
# context: only files strictly below context_data/ (context_writer writes wherever it is told); source: only
# garmin_data/source/garmin_source_YYYY-MM-DD.json with a real date, anything else is left out with a warning.
_GOOD_SRC6 = _jb({"heart_rates": {"x": 1}})


def _raises(fn, *args):
    try:
        fn(*args)
    except Exception as e:                      # noqa: BLE001 - the type is the result
        return type(e).__name__
    return None


_CTX_BAD6 = ["garmin_data/personal/raw/garmin_personal_2026-01-01.json", "garmin_data/raw/garmin_raw_2026-01-01.json",
             "garmin_data/log/quality_log.json", "context_data", "context_dat/x.json", "context_data2/x.json",
             "x/context_data/a.json", "context_data/nul:x.json", "context_data/a.json:s", "context_data/a:b.json"]
if sys.platform == "win32":
    _CTX_BAD6.append("context_data\\..\\garmin_data\\x.json")
for _i6, _bad6 in enumerate(_CTX_BAD6):
    _c6 = _M4H / f"ctx6_{_i6}.gla"
    _craft_container(_c6, _mirror_sections(
        days=[(_D1, "high", "bulk")], raws={_D1: _day_raw(_D1, "high")}, context={_bad6: _jb({"x": 1})}))
    with _isolated_log_env(f"imp6_ctx{_i6}") as _b:
        cfg.SUMMARY_DIR = _b / "summary"
        _archive = _b / "archive"
        _archive.mkdir()
        _r = _im.run_import_mirror(_c6, _archive, "pw")
        _rd = _im.run_import_mirror(_c6, _archive, "pw", dry_run=True)
        check(f"4h6 context name {_bad6!r} outside context_data/: the whole import stops, nothing is written (also the valid day of the container)",
              _r["ok"] is False and _r["errors"] == 1 and "rejected container path" in _r["error"]
              and _r.get("raw_copied", 0) == 0
              and not (_archive / "garmin_data").exists() and not (_archive / "context_data").exists())
        check(f"4h6 ... the preview stops in the same way for {_bad6!r}",
              _rd["ok"] is False and "rejected container path" in _rd["error"])

_c6 = _M4H / "ctx6_second.gla"
_craft_container(_c6, _mirror_sections(
    days=[(_D1, "high", "bulk")], raws={_D1: _day_raw(_D1, "high")},
    context={"context_data/weather/raw/a.json": _jb({"t": 1}), "garmin_data/log/x.json\n2026-12-10 INFO FAKE " + "A" * 300: _jb({"x": 1})}))
with _isolated_log_env("imp6_ctxsecond") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _archive = _b / "archive"
    _archive.mkdir()
    _r, _calls = _im_logged(_im.run_import_mirror, _c6, _archive, "pw")
    _errs6 = [m for lvl, m in _calls if lvl == "error"]
    check("4h6 a bad context name after a valid one stops the import too, nothing is written (every name is checked)",
          _r["ok"] is False and "rejected container path" in _r["error"] and not (_archive / "context_data").exists())
    check("4h6 ... the abort text (result and log) is one line and cut: a name cannot forge a log line or make the message long",
          "\n" not in _r["error"] and len(_r["error"]) < 220 and _errs6
          and all("\n" not in m and len(m) < 260 for m in _errs6))

_c6 = _M4H / "ctx6_good.gla"
_craft_container(_c6, _mirror_sections(
    days=[(_D1, "high", "bulk")], raws={_D1: _day_raw(_D1, "high")},
    context={"context_data/weather/raw/a.json": _jb({"t": 1}), "context_data/_mcp_resync_pending.json": _jb({"p": 1})}))
with _isolated_log_env("imp6_ctxgood") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _archive = _b / "archive"
    _archive.mkdir()
    _r = _im.run_import_mirror(_c6, _archive, "pw")
    check("4h6 context names strictly below context_data/ (also a file directly in it) are imported as before",
          _r["ok"] is True and _r["errors"] == 0 and _r["context_copied"] == 2
          and json.loads((_archive / "context_data" / "weather" / "raw" / "a.json").read_text(encoding="utf-8")) == {"t": 1}
          and (_archive / "context_data" / "_mcp_resync_pending.json").is_file())

_SRC_JUNK6 = ["garmin_data/source/a.json", "garmin_data/source/garmin_source_2026-13-40.json",
              "garmin_data/source/garmin_source_2023-02-29.json", "garmin_data/source/garmin_source_2026-01-01.json.bak",
              "garmin_data/source/garmin_source_..\\x.json", "garmin_data/source/x/garmin_source_2026-01-01.json",
              "garmin_data/source/garmin_source_\uff12\uff10\uff12\uff16-01-01.json", "garmin_data/source/garmin_source_2026-01-01.JSON"]
_c6 = _M4H / "src6_mixed.gla"
_craft_container(_c6, _mirror_sections(
    days=[(_D1, "high", "bulk")], raws={_D1: _day_raw(_D1, "high")},
    source={_SRC1: _GOOD_SRC6, **{_n: _jb({"x": 1}) for _n in _SRC_JUNK6}}))
with _isolated_log_env("imp6_srcmixed") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _archive = _b / "archive"
    _archive.mkdir()
    _r, _calls = _im_logged(_im.run_import_mirror, _c6, _archive, "pw")
    _warn6 = [m for lvl, m in _calls if lvl == "warning" and "unknown file in the source section" in m]
    check("4h6 a source name that is no day file is left out with one warning each, the valid source day is imported, no error",
          _r["ok"] is True and _r["errors"] == 0 and len(_warn6) == len(_SRC_JUNK6)
          and sorted(p.name for p in cfg.SOURCE_DIR.rglob("*")) == ["garmin_source_2024-02-01.json"])
    check("4h6 ... the warnings carry the name as ascii text, never a content line", all("{\"x\"" not in m for m in _warn6))
    _rd = _im.run_import_mirror(_c6, _archive, "pw", dry_run=True)
    check("4h6 the preview counts only the valid source day", _rd.get("source_to_copy") == 1)

with _isolated_log_env("imp6_srcdirect") as _b:
    cfg.SUMMARY_DIR = _b / "summary"
    _o, _c = _im_logged(_im._analyse_source_delta_container, ["garmin_data/source/a.json", _SRC1], _b)
    check("4h6 source analysis: only the day file is ordered", _o == [_SRC1])
    check("4h6 source analysis: a device name still stops it, even next to a name that would only be left out",
          _raises(_im._analyse_source_delta_container, ["garmin_data/source/a.json", "garmin_data/source/COM3.json"], _b)
          == "_PathTraversalError")
    _o, _c = _im_logged(_im._analyse_source_delta_container, ["garmin_data/source/a\nb.json"], _b)
    check("4h6 source analysis: a name with a line break is one warning on one line",
          _o == [] and len([m for lvl, m in _c if lvl == "warning"]) == 1
          and all("\n" not in m for lvl, m in _c) and any("a\\nb.json" in m for lvl, m in _c))
    _long = "garmin_data/source/" + "y" * 300 + ".json"
    _o, _c = _im_logged(_im._analyse_source_delta_container, [_long], _b)
    check("4h6 source analysis: a long name is cut in the warning", _o == [] and all(len(m) < 220 for lvl, m in _c))
    _res = _im._import_source_from_bytes({"garmin_data/source/a.json": b"{}", _SRC1: _GOOD_SRC6},
                                         ["garmin_data/source/a.json", _SRC1], _b)
    check("4h6 source import: a direct call with a name that is no day file is one error, the next one goes through, no file of that name",
          _res == (1, 1) and sorted(p.name for p in cfg.SOURCE_DIR.rglob("*")) == ["garmin_source_2024-02-01.json"])
    _res = _im._import_context_from_bytes({"garmin_data/log/x.json": b"{}"}, ["garmin_data/log/x.json"], _b)
    check("4h6 context import: a direct call with a name outside context_data/ is one error and writes nothing",
          _res == (0, 1) and not (_b / "garmin_data" / "log" / "x.json").exists())

check("4h6 _source_name_date: a real date gives the date, everything else None",
      _im._source_name_date("garmin_data/source/garmin_source_2024-02-29.json") == "2024-02-29"
      and all(_im._source_name_date(_v) is None for _v in (
          "garmin_data/source/garmin_source_2023-02-29.json", "garmin_data/source/garmin_source_2024-02-29.json\n",
          "GARMIN_DATA/source/garmin_source_2024-02-29.json", "garmin_data/source/garmin_source_2024-2-29.json",
          "garmin_source_2024-02-29.json", 5, None, b"garmin_data/source/garmin_source_2024-02-29.json")))
with _isolated_log_env("imp6_under") as _b:
    check("4h6 _under_context_dir: strictly below context_data/ only",
          all(_im._under_context_dir(_b, _b / _r6) for _r6 in ("context_data/a.json", "context_data/weather/raw/a.json"))
          and not any(_im._under_context_dir(_b, _b / _r6) for _r6 in (
              "context_data", "context_data/../garmin_data/x.json", "context_dat/x.json", "context_data2/x.json",
              "x/context_data/a.json", "garmin_data/personal/raw/x.json", "garmin_data/log/quality_log.json")))

# ══ 4h6 (P4f, audit finding F1): a colon in a name — a device behind a colon, a stream, a drive ═════════════════
with _isolated_log_env("imp6_colon") as _b:
    _bad_colon = ["nul:x.json", "con:", "NUL:", "a.json:s", "context_data/nul:x.json", "garmin_data/raw/x.json:hidden",
                  "context_data/a:b.json", "C:/x.json", "context_data/COM1:.json", "context_data/a:b/c.json"]
    check("4h6 F1 _safe_container_path: a name with a colon is refused (nul:x.json opened a file called nul; file.json:s writes a hidden stream)",
          all(_im._safe_container_path(_b, _n) is None for _n in _bad_colon))
    check("4h6 F1 ... and ordinary names still pass (a dollar sign, a umlaut, a dot, a deep path)",
          all(_im._safe_container_path(_b, _n) is not None for _n in (
              "context_data/weather/raw/a.json", "garmin_data/raw/garmin_raw_2026-01-01.json", "context_data/a$b.json",
              "context_data/\u00e4.json", "garmin_data/personal/raw/garmin_personal_2026-11-10.json", "context_data/a.b.c.json")))
    _src_colon = "garmin_data/source/garmin_source_2026-01-01.json:s"
    check("4h6 F1 source analysis: a colon in a name stops the import (not only 'left out with a warning'), also behind a valid day name",
          _raises(_im._analyse_source_delta_container, [_src_colon], _b) == "_PathTraversalError"
          and _raises(_im._analyse_source_delta_container, ["garmin_data/source/nul:x.json"], _b) == "_PathTraversalError")
    try:
        raise _im._PathTraversalError("context_data/nul:x.json")
    except _im._PathTraversalError as _e7:
        check("4h6 F1 the error says what was refused: a stream or drive, and keeps the name as ascii text",
              "stream or drive" in str(_e7) and "'context_data/nul:x.json'" in str(_e7))

# ══ 4h6 (P4f, audit finding F2): every name from a container reaches a log line through _log_name ═══════════════
check("4h6 F2 _log_name: the ascii form (a quote, no line break, no control character), cut to 100 characters",
      _im._log_name("context_data/a.json") == "'context_data/a.json'" and _im._log_name("a\nb\x00c") == "'a\\nb\\x00c'"
      and len(_im._log_name("x" * 300)) == 100 and _im._log_name(None) == "None" and _im._log_name(5) == "5")
_NL = "\n2026-12-12 INFO FAKE LINE"
_c6 = _M4H / "log6_names.gla"
_pp_container(_c6, p_raw={f"garmin_data/personal/raw/x{_NL}.json": b"{}"}, p_src={f"garmin_data/personal/source/y{_NL}.json": b"{}"},
              bulk={f"garmin_data/bulk/raw/z{_NL}.json": b"{}"})
with _pp_env("imp6_lognames") as _b:
    _r, _calls = _im_logged(_im.run_import_mirror, _c6, _b, "pw")
    _skips6 = [m for lvl, m in _calls if "unknown file in the" in m]
    check("4h6 F2 unknown names in the personal, personal_source and bulk sections: one warning each, one line each, the name as ascii text",
          len(_skips6) == 3 and all("\n" not in m and "\\n2026-12-12 INFO FAKE LINE" in m for m in _skips6)
          and {m.split("in the ")[1].split(" section")[0] for m in _skips6} == {"personal", "personal_source", "bulk"})
    check("4h6 F2 ... and no line of the whole import carries a raw line break from a name", all("\n" not in m for _, m in _calls))
with _isolated_log_env("imp6_lognames2") as _b:
    _o, _c = _im_logged(_im._import_context_from_bytes, {f"garmin_data/log/q{_NL}.json": b"{}"}, [f"garmin_data/log/q{_NL}.json"], _b)
    check("4h6 F2 context import: a rejected name at write time is one error line with the ascii name",
          _o == (0, 1) and [m for lvl, m in _c if lvl == "error"] and all("\n" not in m for _, m in _c)
          and any("rejected path at write time: 'garmin_data/log/q\\n" in m for _, m in _c))
    _o, _c = _im_logged(_im._import_source_from_bytes, {}, ["garmin_data/source/garmin_source_2024-02-01.json"], _b)
    check("4h6 F2 source import: bytes missing for a name is a warning with the ascii name",
          any("source bytes not found: 'garmin_data/source/garmin_source_2024-02-01.json'" in m for _, m in _c))

# the date of an entry of the container's quality log reaches a log line too (found by the Verifier of P4f): also through _log_name
_BADD = "2026-01-01" + _NL
with _isolated_log_env("imp6_logdates") as _b:
    _o, _c = _im_logged(_im._import_raw_from_bytes, {}, [{"date": _BADD, "quality": "high"}], 0, {"days": []}, quality, True)
    check("4h6 F2 raw import: a date with a line break, bytes missing: one warning on one line with the ascii date",
          _o == (0, 0, 1) and [lvl for lvl, _m in _c].count("warning") == 1 and all("\n" not in m for _, m in _c)
          and any("\\n2026-12-12 INFO FAKE LINE" in m for lvl, m in _c if lvl == "warning"))
    _fl = {f"garmin_data/raw/garmin_raw_{_BADD}.json": b"{not json"}
    _o, _c = _im_logged(_im._import_raw_from_bytes, _fl, [{"date": _BADD, "quality": "high"}], 0, {"days": []}, quality, True)
    check("4h6 F2 raw import: a date with a line break, the JSON cannot be read: the error line has the ascii date, one line",
          [m for lvl, m in _c if lvl == "error"] and all("\n" not in m for _, m in _c)
          and any("\\n2026-12-12 INFO FAKE LINE" in m for _, m in _c))
    _bad2 = "2026-13-45" + _NL
    _fl = {f"garmin_data/raw/garmin_raw_{_bad2}.json": b"{}"}
    _o, _c = _im_logged(_im._import_raw_from_bytes, _fl, [{"date": _bad2, "quality": "high"}], 0, {"days": []}, quality, True)
    check("4h6 F2 raw import: no real date, the warning has the ascii date, one line",
          any("invalid date '2026-13-45\\n2026-12-12 INFO FAKE LINE'" in m for _, m in _c) and all("\n" not in m for _, m in _c))
    _o, _c = _im_logged(_im._import_export_days, [{"date": _BADD, "quality": "zzz"}], [], {"days": []}, quality)
    check("4h6 F2 export days: an unknown label next to a date with a line break is one warning on one line",
          _o == (0, 1) and len(_c) == 1 and "\n" not in _c[0][1] and "\\n2026-12-12 INFO FAKE LINE" in _c[0][1])
    _o, _c = _im_logged(_im._import_export_days, [{"date": _BADD, "quality": "high"}], [], {"days": []}, quality)
    check("4h6 F2 export days: a day without daily values here is one info line with the ascii date",
          _o == (0, 0) and len(_c) == 1 and _c[0][0] == "info" and "\n" not in _c[0][1] and "\\n2026-12-12 INFO FAKE LINE" in _c[0][1])

# ══ 4h7 (P4f, audit finding F3): the Personal silo through the real backup, packer and importer ══════════════════
section("4h7. garmin_import_mirror — Personal silo round trip with the real backup and the real packer (P4f, audit F3)")
import garmin_backup_personal as _bp7
import garmin_container as _gc7


@contextlib.contextmanager
def _pp_layout(name):
    """_layout_env (the folders of the real archive) plus the Personal folders and their backup folders."""
    with _layout_env(name) as base:
        g = base / "garmin_data"
        with _cv5(PERSONAL_DIR=g / "personal", PERSONAL_RAW_DIR=g / "personal" / "raw", PERSONAL_SOURCE_DIR=g / "personal" / "source",
                  PERSONAL_BACKUP_DIR=g / "backup" / "personal", PERSONAL_RAW_BACKUP_DIR=g / "backup" / "personal" / "raw",
                  PERSONAL_SOURCE_BACKUP_DIR=g / "backup" / "personal" / "source"):
            yield base


def _pp_files(base):
    root = base / "garmin_data" / "personal"
    return {p.relative_to(base).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


_KEY7 = "SENTINEL-KEY-TEXT-7f3a-DO-NOT-LEAK"
_rt7 = _M4H / "rt7_personal.gla"
with _pp_layout("rt7_source") as _a7:
    for _d7, _raw7 in ((_PP_D1, _pp_raw(_PP_D1)), (_PP_D2, _pp_std(_PP_D2))):
        assert _pw5.write_day(_d7, {"sleep": {"a": [1, 2, 3, _d7]}}, _raw7, fetched_at="2026-11-20T08:00:00") == _pw5.WRITTEN
    _pw5.record_empty_answer("2026-11-09")
    (cfg.LOG_DIR / "personal_key.enc").write_text(_KEY7, encoding="utf-8")
    _put_log({"days": []})
    _files7 = _pp_files(_a7)
    _bk7 = _bp7.backup_all()
    _mr7 = mirror.run_mirror(_a7, _rt7, "pw")
    _expect_raw7 = sorted(k for k in _files7 if "/personal/raw/" in k or k.endswith(cfg.PERSONAL_EMPTY_FILE_NAME))
    _expect_src7 = sorted(k for k in _files7 if "/personal/source/" in k)
    _sections7 = ("personal", "personal_source", "raw", "summary", "source", "context", "bulk", "bulk_source", "quality_log")
    check("4h7 the source silo holds the two day files (raw and source each) and the counter file, made by the real writer",
          len(_files7) == 5 and len(_expect_raw7) == 3 and len(_expect_src7) == 2)
    check("4h7 the real backup copies the Personal store (ok), nothing is lost on the way", _bk7.get("ok") is True)
    check("4h7 the real packer makes the container without error", _mr7["ok"] is True and _mr7["errors"] == 0 and _gc7.is_container(_rt7))
    check("4h7 the container holds exactly the day files and the counter in 'personal' and the source files in 'personal_source'",
          sorted(_gc7.list_files(_rt7, "personal")) == _expect_raw7 and sorted(_gc7.list_files(_rt7, "personal_source")) == _expect_src7)
    check("4h7 nothing of the backup folders and no key file is in any section of the container",
          not any("backup" in n or "personal_key" in n for s in _sections7 for n in _gc7.list_files(_rt7, s)))

with _pp_layout("rt7_target") as _t7:
    _ir7 = _im.run_import_mirror(_rt7, _t7, "pw")
    check("4h7 import into an empty archive: ok, four day files and the counter copied, nothing skipped, no error",
          _ir7["ok"] is True and _ir7["errors"] == 0 and _ir7["personal_copied"] == 4 and _ir7["personal_skipped"] == 0)
    check("4h7 ... every file of the Personal silo is back byte for byte, the counter file too", _pp_files(_t7) == _files7)
    _qe7 = {e["date"]: e for e in quality._load_quality_log()["days"]}
    check("4h7 ... each Personal day has its entry (source personal) with the Personal mark",
          all(_qe7.get(_d)["source"] == "personal" and isinstance(_qe7[_d].get("personal"), dict) and _qe7[_d]["personal"].get("fetched")
              for _d in (_PP_D1, _PP_D2)))
    check("4h7 ... and no key file or backup folder appeared in the target",
          not (_t7 / "garmin_data" / "log" / "personal_key.enc").exists() and not (_t7 / "garmin_data" / "backup" / "personal").exists())
    _again7 = _im.run_import_mirror(_rt7, _t7, "pw")
    check("4h7 a second import changes nothing: all four day files are skipped, the silo is as it was",
          _again7["ok"] is True and _again7["personal_copied"] == 0 and _again7["personal_skipped"] == 4 and _pp_files(_t7) == _files7)

if _dy_path_added:
    sys.path.remove(_SRC_ROOT_4H)

summary()
