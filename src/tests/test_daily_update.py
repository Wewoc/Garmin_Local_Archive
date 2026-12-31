#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_daily_update.py — scheduler/daily_update.py, the schema-migration step (v1.7.6.4)

What _check_schema_migration() counts, what step 4 of main() does, and (v1.7.6.4, opt-in
"daily_update_auto_migrate") how the daily run makes a safety copy and migrates the
summaries itself. D1/D2 were taken as Ist-Stand pins before the opt-in was built; with the
setting off they still hold.

Run from the project folder:
    python tests/test_daily_update.py

Archives are synthetic (a summary/ folder with schema_version only); everything main()
reaches after step 4 is replaced by stand-ins.
"""

import importlib.util
import json
import os
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import MagicMock, patch

from gla_testenv import _isolated_log_env  # sets up the environment; must precede garmin_* imports
from support import check, section, summary

import garmin_normalizer as normalizer

_du_spec = importlib.util.spec_from_file_location(
    "daily_update_du", Path(__file__).resolve().parent.parent / "scheduler" / "daily_update.py")
_du = importlib.util.module_from_spec(_du_spec)
_du_spec.loader.exec_module(_du)

_CUR = normalizer.CURRENT_SCHEMA_VERSION


class _Rec:
    """Stand-in for the module logger — keeps the messages per level."""
    def __init__(self):
        self.m = {"debug": [], "info": [], "warning": [], "error": []}
        for lvl in self.m:
            setattr(self, lvl, (lambda lv: lambda s, *a, **k: self.m[lv].append(s))(lvl))


def _put_summary(arch, d, schema="__missing__", name=None):
    """A summary file of the archive; schema "__missing__" = no schema_version key at all."""
    folder = arch / "garmin_data" / "summary"
    folder.mkdir(parents=True, exist_ok=True)
    data = {"date": d} if schema == "__missing__" else {"date": d, "schema_version": schema}
    (folder / (name or f"garmin_{d}.json")).write_text(json.dumps(data), encoding="utf-8")


def _tree(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


# ══════════════════════════════════════════════════════════════════════════════
#  D1. _check_schema_migration(base_dir) — what counts as outdated
# ══════════════════════════════════════════════════════════════════════════════
section("D1. daily_update._check_schema_migration")

with _isolated_log_env("du_check") as _b:
    _a = _b / "archive"
    check("D1 no summary folder -> False", _du._check_schema_migration(_a) is False)

    _put_summary(_a, "2025-01-01", _CUR)
    _put_summary(_a, "2025-01-02", _CUR + 1)
    check("D1 all summaries at the current schema or newer -> False", _du._check_schema_migration(_a) is False)

    _put_summary(_a, "2025-01-03", _CUR - 1)
    check("D1 one summary below the current schema -> True", _du._check_schema_migration(_a) is True)

with _isolated_log_env("du_check_missing") as _b:
    _a = _b / "archive"
    _put_summary(_a, "2025-01-01", _CUR)
    _put_summary(_a, "2025-01-02")
    check("D1 a summary without a schema_version counts as outdated (0 < current) -> True",
          _du._check_schema_migration(_a) is True)

with _isolated_log_env("du_check_noise") as _b:
    _a = _b / "archive"
    _put_summary(_a, "2025-01-01", _CUR)
    _put_summary(_a, "2025-01-02", 1, name="garmin_notes.json")         # not a day file
    _put_summary(_a, "2025-01-03", 1, name="garmin_2025-01-03.json.bak")  # other extension
    (_a / "garmin_data" / "summary" / "garmin_2025-01-04.json").write_text("{not json", encoding="utf-8")
    check("D1 only garmin_YYYY-MM-DD.json counts; a file that is not a day file or cannot be read is ignored -> False",
          _du._check_schema_migration(_a) is False)

with _isolated_log_env("du_check_nolog") as _b:
    _a = _b / "archive"
    _put_summary(_a, "2025-01-03", _CUR - 1)
    check("D1 the check looks at summary/ only: a day that is not in the quality log still counts "
          "(the collector's migration iterates over the quality log, so such a day stays outdated)",
          not (_a / "garmin_data" / "log").exists() and _du._check_schema_migration(_a) is True)

with _isolated_log_env("du_check_ro") as _b:
    _a = _b / "archive"
    _put_summary(_a, "2025-01-03", _CUR - 1)
    _before = _tree(_a)
    _du._check_schema_migration(_a)
    check("D1 the check only reads — no file of the archive changes", _tree(_a) == _before)

# ══════════════════════════════════════════════════════════════════════════════
#  D2. main() — step 4 today
# ══════════════════════════════════════════════════════════════════════════════
section("D2. daily_update.main(): step 4, schema migration")

_ENV_KEY = "GARMIN_SCHEMA_MIGRATE"


def _run_main(arch, outdated, settings_extra=None, gap=(None, None, 0), snapshot=True, left=0, gui=False, extra=()):
    """Runs main() with everything outside step 4 and the unattended migration replaced. Returns
    (exit code, mocks, log recorder, environment as main() left it, order of the steps).
    snapshot: result of the safety copy (bool); left: summaries still
    outdated after the sync; gui: the app's lock is alive. m["sync_env"] holds GARMIN_SCHEMA_MIGRATE
    as the sync saw it."""
    s = {"email": "a@b.c", "base_dir": str(arch), **(settings_extra or {})}
    order = []
    sync_env = []

    def _snap():
        order.append("snapshot")
        return snapshot

    m = {
        "sync_env": sync_env,
        "close":   MagicMock(),
        "snapshot": MagicMock(side_effect=_snap),
        "count":   MagicMock(side_effect=lambda *_a, **_k: order.append("recheck") or left),
        "sync":    MagicMock(side_effect=lambda: order.append("sync") or sync_env.append(os.environ.get(_ENV_KEY)) or True),
        "context": MagicMock(side_effect=lambda *_: order.append("context") or True),
        "dash":    MagicMock(side_effect=lambda *_: order.append("dash") or True),
        "gap":     MagicMock(side_effect=lambda *_: order.append("gap") or gap),
        "rhr":     MagicMock(side_effect=lambda *_: order.append("hint_rhr") or 0),
        "track":   MagicMock(side_effect=lambda *_: order.append("hint_track") or 0),
        "device":  MagicMock(side_effect=lambda *_: order.append("hint_device") or 0),
        "prediction": MagicMock(side_effect=lambda *_: order.append("hint_prediction") or 0),
        "bodybattery": MagicMock(side_effect=lambda *_: order.append("hint_bodybattery") or 0),
        "catchup": MagicMock(side_effect=lambda *_: order.append("hint_catchup") or 0),
        "version": MagicMock(side_effect=lambda: order.append("version") or (None, None)),
        "schema":  MagicMock(side_effect=lambda *_: order.append("schema_check") or outdated),
        "folder":  MagicMock(side_effect=lambda *_: order.append("folder_check") or False),
    }
    rec = _Rec()
    # one ExitStack, not one `with` of 21 managers: Python 3.11 refuses more than 20 nested blocks
    patches = [
        patch.dict(os.environ, {}, clear=False),
        patch.object(_du, "log", rec),
        patch.object(_du, "_setup_paths"),
        patch.object(_du, "_load_settings", return_value=s),
        patch.object(_du, "_load_password", return_value="pw"),
        patch.object(_du, "_start_daily_log"),
        patch.object(_du, "_close_daily_log", m["close"]),
        patch.object(_du, "_attach_redact_filter"),
        patch.object(_du, "_check_folder_migration", m["folder"]),
        patch.object(_du, "_check_schema_migration", m["schema"]),
        patch.object(_du, "_make_migration_snapshot", m["snapshot"]),
        patch.object(_du, "_count_outdated_summaries", m["count"]),
        patch.object(_du.process_status, "is_running", return_value=gui),
        patch.object(_du, "_check_resting_hr_repair", m["rhr"]),
        patch.object(_du, "_check_track_migration", m["track"]),
        patch.object(_du, "_check_device_repair", m["device"]),
        patch.object(_du, "_check_prediction_repair", m["prediction"]),
        patch.object(_du, "_check_body_battery_repair", m["bodybattery"]),
        patch.object(_du, "_check_prediction_catchup", m["catchup"]),
        patch.object(_du, "_check_version", m["version"]),
        patch.object(_du, "_detect_gap", m["gap"]),
        patch.object(_du, "_run_garmin_sync", m["sync"]),
        patch.object(_du, "_run_context_sync", m["context"]),
        patch.object(_du, "_run_dashboards", m["dash"]),
        patch.object(_du, "_run_cache_sync"),
        patch.object(_du, "_run_export"),
        *extra,                       # applied last: replaces one of the stand-ins above
    ]
    with ExitStack() as stack:
        for p in patches:
            stack.enter_context(p)
        os.environ.pop(_ENV_KEY, None)
        code = _du.main()
        env_after = dict(os.environ)
    return code, m, rec, env_after, order


with _isolated_log_env("du_main_ok") as _b:
    _code, _m, _rec, _env, _order = _run_main(_b / "archive", outdated=False)
    check("D2 summaries current: the run goes on and ends with exit code 0", _code == 0 and _m["sync"].call_count == 1)
    check("D2 order: folder check, schema check, the two hints, version check, gap, sync, context, dashboards",
          _order == ["folder_check", "schema_check", "hint_rhr", "hint_track", "hint_device", "hint_prediction", "hint_bodybattery", "hint_catchup", "version", "gap", "sync", "context", "dash"])
    check("D2 summaries current: nothing sets GARMIN_SCHEMA_MIGRATE for the collector", _ENV_KEY not in _env)

with _isolated_log_env("du_main_stop") as _b:
    _code, _m, _rec, _env, _order = _run_main(_b / "archive", outdated=True)
    check("D2 summaries outdated: main() returns 1", _code == 1)
    check("D2 it stops with two error lines and nothing else",
          _rec.m["error"] == ["  Schema migration required.", "  Please open the app to run the migration first."])
    check("D2 order: only the folder check and the schema check ran", _order == ["folder_check", "schema_check"])
    check("D2 no hint, no version check, no gap detection, no sync, no context sync, no dashboards",
          all(_m[k].call_count == 0 for k in ("rhr", "track", "device", "prediction", "bodybattery", "catchup", "version", "gap", "sync", "context", "dash")))
    check("D2 GARMIN_SCHEMA_MIGRATE is not set", _ENV_KEY not in _env)

with _isolated_log_env("du_main_setting_off") as _b:
    for _val in (False, None, 0):
        _code, _m, _rec, _env, _order = _run_main(
            _b / "archive", outdated=True, settings_extra={"daily_update_auto_migrate": _val})
        check(f"D2 the opt-in off ({_val!r}): outdated summaries still stop the run with 1, no safety copy, no sync",
              _code == 1 and _m["sync"].call_count == 0 and _m["snapshot"].call_count == 0 and _ENV_KEY not in _env)

with _isolated_log_env("du_main_gap") as _b:
    _code, _m, _rec, _env, _order = _run_main(_b / "archive", outdated=True, gap=(None, None, 99))
    check("D2 the schema check comes before the gap check: outdated summaries and a huge gap -> 1, gap detection never ran",
          _code == 1 and _m["gap"].call_count == 0)

with _isolated_log_env("du_main_gap_ok") as _b:
    _code, _m, _rec, _env, _order = _run_main(_b / "archive", outdated=False, gap=(None, None, 99))
    check("D2 current summaries and a gap above the hard stop -> 3, no sync (the gap check is after step 4)",
          _code == 3 and _m["sync"].call_count == 0 and _m["gap"].call_count == 1)

with _isolated_log_env("du_main_real") as _b:
    # the real _check_schema_migration, not the stand-in: an outdated summary stops the run
    _a = _b / "archive"
    _put_summary(_a, "2025-02-01", _CUR - 1)
    _s = {"email": "a@b.c", "base_dir": str(_a)}
    _rec = _Rec()
    _sync = MagicMock(return_value=True)
    with patch.dict(os.environ, {}, clear=False), patch.object(_du, "log", _rec), \
            patch.object(_du, "_setup_paths"), patch.object(_du, "_load_settings", return_value=_s), \
            patch.object(_du, "_load_password", return_value="pw"), patch.object(_du, "_start_daily_log"), \
            patch.object(_du, "_close_daily_log"), patch.object(_du, "_attach_redact_filter"), \
            patch.object(_du, "_run_garmin_sync", _sync):
        _code_real = _du.main()
    check("D2 end to end with a real archive: one outdated summary -> exit code 1, the sync is not started",
          _code_real == 1 and _sync.call_count == 0)

# ══════════════════════════════════════════════════════════════════════════════
#  D3. main() — the opt-in "daily_update_auto_migrate" (v1.7.6.4, Baustein A3)
# ══════════════════════════════════════════════════════════════════════════════
section("D3. daily_update.main(): unattended schema migration (opt-in)")

_ON = {"daily_update_auto_migrate": True}
_FULL_ORDER = ["folder_check", "schema_check", "hint_rhr", "hint_track", "hint_device", "hint_prediction", "hint_bodybattery", "hint_catchup", "version", "gap",
               "snapshot", "sync", "recheck", "context", "dash"]

with _isolated_log_env("du_on") as _b:
    _code, _m, _rec, _env, _order = _run_main(_b / "archive", outdated=True, settings_extra=_ON)
    check("D3 opt-in on and summaries outdated: the run goes on and ends with 0", _code == 0)
    check("D3 order: gap check, then the safety copy, then the sync, then the re-check, then context and dashboards",
          _order == _FULL_ORDER)
    check("D3 the sync sees GARMIN_SCHEMA_MIGRATE=1 (exactly once, one sync)", _m["sync_env"] == ["1"])
    check("D3 the variable is removed after the sync", _ENV_KEY not in _env)
    check("D3 a clean run logs no error and no warning", _rec.m["error"] == [] and _rec.m["warning"] == [])

with _isolated_log_env("du_on_left") as _b:
    _code, _m, _rec, _env, _order = _run_main(_b / "archive", outdated=True, settings_extra=_ON, left=3)
    check("D3 summaries still outdated after the sync: a warning with the number, the exit code stays 0",
          _code == 0 and _rec.m["warning"] == [
              "  3 summary file(s) are still on an outdated schema after the migration.",
              "  See the schema migration lines above; open the app and run Sync Garmin once to migrate them."]
          and _rec.m["error"] == [])

with _isolated_log_env("du_on_fail") as _b:
    _code, _m, _rec, _env, _order = _run_main(_b / "archive", outdated=True, settings_extra=_ON, snapshot=False)
    check("D3 no safety copy: exit 1, nothing else runs (no sync, no re-check, no context, no dashboards)",
          _code == 1 and _order == ["folder_check", "schema_check", "hint_rhr", "hint_track", "hint_device", "hint_prediction", "hint_bodybattery", "hint_catchup", "version", "gap", "snapshot"])
    check("D3 no safety copy: GARMIN_SCHEMA_MIGRATE was never set", _m["sync_env"] == [] and _ENV_KEY not in _env)
    check("D3 no safety copy: the daily log is closed before the run returns", _m["close"].call_count == 1)
    check("D3 no safety copy: the error lines say that nothing was changed",
          _rec.m["error"] == ["  Schema migration not started, nothing was changed.",
                              "  Please open the app to run the migration first."])

with _isolated_log_env("du_on_gap") as _b:
    _code, _m, _rec, _env, _order = _run_main(_b / "archive", outdated=True, settings_extra=_ON, gap=(None, None, 99))
    check("D3 a gap above the hard stop ends the run with 3 before any safety copy is made",
          _code == 3 and _m["snapshot"].call_count == 0 and _m["sync"].call_count == 0 and _ENV_KEY not in _env)

with _isolated_log_env("du_on_current") as _b:
    _code, _m, _rec, _env, _order = _run_main(_b / "archive", outdated=False, settings_extra=_ON)
    check("D3 opt-in on but summaries current: no safety copy, no variable, no re-check",
          _code == 0 and _m["snapshot"].call_count == 0 and _m["count"].call_count == 0 and _m["sync_env"] == [None])

with _isolated_log_env("du_on_gui") as _b:
    _code, _m, _rec, _env, _order = _run_main(_b / "archive", outdated=True, settings_extra=_ON, gui=True)
    check("D3 the app is open: a warning, the migration goes on (E8)",
          _code == 0 and _order == _FULL_ORDER and _m["sync_env"] == ["1"]
          and _rec.m["warning"] == ["  The app is open. The migration goes on; close the app if you see errors."])
    _code, _m, _rec, _env, _order = _run_main(_b / "archive", outdated=False, settings_extra=_ON, gui=True)
    check("D3 the app is open but nothing is migrated: no warning about it", _code == 0 and _rec.m["warning"] == [])

# ══════════════════════════════════════════════════════════════════════════════
#  D4. _make_migration_snapshot — what counts as a safety copy
# ══════════════════════════════════════════════════════════════════════════════
section("D4. daily_update._make_migration_snapshot")
import garmin_migration_snapshot as _snap

_GOOD = {"ok": True, "path": Path("backup") / "migration" / "migration_2026-10-26_040000.zip",
         "raw": 12, "summary": 12, "log": True, "bytes": 5 * 1048576 + 17}

_rec = _Rec()
with patch.object(_du, "log", _rec), patch.object(_snap, "create_snapshot", return_value=dict(_GOOD)) as _cs:
    _ok = _du._make_migration_snapshot()
check("D4 a checked copy: True, create_snapshot called once, without a stop callback", _ok is True and _cs.call_count == 1
      and _cs.call_args == ((), {}))
check("D4 the log names the copy with its numbers and the way back, no error",
      any("migration_2026-10-26_040000.zip" in m and "12 raw, 12 summary file(s), 5 MB" in m for m in _rec.m["info"])
      and any("restore_migration_snapshot.py migration_2026-10-26_040000.zip" in m for m in _rec.m["info"])
      and _rec.m["error"] == [])

for _label, _res, _text in (
        ("not ok", {**_GOOD, "ok": False, "path": None, "reason": "not enough free space (3 MB free, 40 MB of files to back up)"},
         "  Safety copy failed: not enough free space (3 MB free, 40 MB of files to back up)"),
        ("ok but no file", {**_GOOD, "path": None}, "  Safety copy failed: no copy was made"),
        ("not ok although a path is named", {**_GOOD, "ok": False, "reason": "the ZIP failed its check: x"},
         "  Safety copy failed: the ZIP failed its check: x"),
        ("not ok without reason", {"ok": False, "path": None}, "  Safety copy failed: no copy was made")):
    _rec = _Rec()
    with patch.object(_du, "log", _rec), patch.object(_snap, "create_snapshot", return_value=_res):
        _ok = _du._make_migration_snapshot()
    check(f"D4 {_label}: False and the reason in an error line, nothing about a copy in the info lines",
          _ok is False and _rec.m["error"] == [_text] and not any("Safety copy:" in m for m in _rec.m["info"]))

_rec = _Rec()
with patch.object(_du, "log", _rec), patch.object(_snap, "create_snapshot", side_effect=RuntimeError("boom")):
    _ok = _du._make_migration_snapshot()
check("D4 an exception in create_snapshot: False, type and message in the error line, nothing raised",
      _ok is False and _rec.m["error"] == ["  Safety copy failed: RuntimeError: boom"])

# ══════════════════════════════════════════════════════════════════════════════
#  D5. _count_outdated_summaries
# ══════════════════════════════════════════════════════════════════════════════
section("D5. daily_update._count_outdated_summaries")

with _isolated_log_env("du_count") as _b:
    _a = _b / "archive"
    check("D5 no summary folder -> 0", _du._count_outdated_summaries(_a) == 0)
    _put_summary(_a, "2025-03-01", _CUR)
    _put_summary(_a, "2025-03-02", _CUR - 1)
    _put_summary(_a, "2025-03-03", _CUR - 2)
    _put_summary(_a, "2025-03-04")
    _put_summary(_a, "2025-03-05", 1, name="garmin_notes.json")
    (_a / "garmin_data" / "summary" / "garmin_2025-03-06.json").write_text("{not json", encoding="utf-8")
    check("D5 counts every outdated day file (older schema, no schema_version), not the current one, a foreign name or a broken file",
          _du._count_outdated_summaries(_a) == 3)
    check("D5 first_only stops at one", _du._count_outdated_summaries(_a, first_only=True) == 1)
    check("D5 _check_schema_migration is the same count turned into a bool", _du._check_schema_migration(_a) is True)

# ══════════════════════════════════════════════════════════════════════════════
#  D6. End to end — real archive, real safety copy, real migration, real way back
# ══════════════════════════════════════════════════════════════════════════════
section("D6. Unattended migration end to end (real archive, copy, migration, restore)")
import garmin_backup as _backup
import garmin_collector as _collector
import garmin_quality as _quality
import garmin_writer as _writer
from gla_testenv import _cfg_values, _day_raw, _put_log, cfg

_DAYS6 = ["2025-04-01", "2025-04-02", "2025-04-03"]

with _isolated_log_env("du_e2e") as _b:
    _gd = _b / "garmin_data"
    with _cfg_values(RAW_DIR=_gd / "raw", SUMMARY_DIR=_gd / "summary", LOG_DIR=_gd / "log",
                     QUALITY_LOG_FILE=_gd / "log" / "quality_log.json",
                     MIGRATION_BACKUP_DIR=_gd / "backup" / "migration"):
        cfg.LOG_DIR.mkdir(parents=True, exist_ok=True)
        with patch.object(_backup, "backup_raw"):
            for _d in _DAYS6:
                _norm = normalizer.normalize(_day_raw(_d), source="api")
                _writer.write_day(_norm, normalizer.summarize(_norm), _d)
        _old = {}
        for _d in _DAYS6:                                  # the summaries as an older version wrote them
            _p = cfg.SUMMARY_DIR / f"garmin_{_d}.json"
            _s = json.loads(_p.read_text(encoding="utf-8"))
            _s["schema_version"] = _CUR - 1
            _p.write_text(json.dumps(_s, indent=2), encoding="utf-8")
            _old[_d] = _p.read_bytes()
        _put_log({"first_day": _DAYS6[0], "devices": [],
                  "days": [{"date": _d, "quality": "standard", "source": "api", "write": True, "recheck": False,
                            "attempts": 0, "last_checked": "2024-01-01", "last_attempt": None, "fields": {}}
                           for _d in _DAYS6]})
        _seen = {}

        def _sync_like_collector():
            """Stand-in for garmin_collector.main(): its step 3c, on the quality log of the run."""
            _seen["zips"] = sorted(p.name for p in cfg.MIGRATION_BACKUP_DIR.glob("migration_*.zip"))
            _seen["env"] = os.environ.get(_ENV_KEY)
            if os.environ.get(_ENV_KEY) == "1":
                _collector._run_schema_migration(_quality._load_quality_log())
            return True

        _rec = _Rec()
        _s6 = {"email": "a@b.c", "base_dir": str(_b), **_ON}
        with patch.dict(os.environ, {}, clear=False), patch.object(_du, "log", _rec), \
                patch.object(_du, "_setup_paths"), patch.object(_du, "_load_settings", return_value=_s6), \
                patch.object(_du, "_load_password", return_value="pw"), patch.object(_du, "_start_daily_log"), \
                patch.object(_du, "_close_daily_log"), patch.object(_du, "_attach_redact_filter"), \
                patch.multiple(_du, _check_resting_hr_repair=MagicMock(), _check_track_migration=MagicMock(),
                               _check_device_repair=MagicMock(), _check_prediction_repair=MagicMock(),
                               _check_body_battery_repair=MagicMock(),
                               _check_prediction_catchup=MagicMock()), \
                patch.object(_du, "_check_version", return_value=(None, None)), \
                patch.object(_du, "_detect_gap", return_value=(None, None, 0)), \
                patch.object(_du, "_run_garmin_sync", _sync_like_collector), \
                patch.object(_du, "_run_context_sync", return_value=True), \
                patch.object(_du, "_run_dashboards", return_value=True), patch.object(_du, "_run_cache_sync"), \
                patch.object(_du, "_run_export"), \
                patch.object(_du.process_status, "is_running", return_value=False):
            os.environ.pop(_ENV_KEY, None)
            _code6 = _du.main()
            _env6 = os.environ.get(_ENV_KEY)
        _zips = sorted(cfg.MIGRATION_BACKUP_DIR.glob("migration_*.zip"))
        check("D6 the run ends with 0 and leaves no variable behind", _code6 == 0 and _env6 is None)
        check("D6 the safety copy existed before the sync started, and the sync saw the variable",
              len(_seen["zips"]) == 1 and _seen["env"] == "1" and len(_zips) == 1)
        check("D6 the copy is a checked snapshot with the 3 raw, the 3 summary files and the log",
              _snap.verify_snapshot(_zips[0])["ok"]
              and (_snap.verify_snapshot(_zips[0])["raw"], _snap.verify_snapshot(_zips[0])["summary"],
                   _snap.verify_snapshot(_zips[0])["log"]) == (3, 3, True))
        check("D6 the migration rewrote all summaries to the current schema; the check finds nothing any more",
              all(json.loads((cfg.SUMMARY_DIR / f"garmin_{_d}.json").read_text(encoding="utf-8"))["schema_version"] == _CUR
                  for _d in _DAYS6) and _du._check_schema_migration(_b) is False)
        check("D6 no warning about leftovers, no error", _rec.m["warning"] == [] and _rec.m["error"] == [])
        _res6 = _snap.restore_snapshot(_zips[0])
        check("D6 the way back: restore puts the old summaries back byte for byte",
              _res6["ok"] and _res6["restored"] == 3
              and all((cfg.SUMMARY_DIR / f"garmin_{_d}.json").read_bytes() == _old[_d] for _d in _DAYS6)
              and _du._check_schema_migration(_b) is True)

# ════════════════════════════════════════════════════════
section("V1 the daily Garmin sync: variant A runs the collector, variant B the Personal run, an unknown variant ends loud (v1.7.9.7, P6b-1, P6e-3b)")
import sys as _sys_v  # noqa: E402

import build_variant as _bv_v  # noqa: E402

_called = {"main": 0}


def _fake_main(*a, **k):
    _called["main"] += 1


_fake_coll = type(_sys_v)("garmin_collector")
_fake_coll.main = _fake_main
_had_coll = _sys_v.modules.pop("garmin_collector", None)
_v_saved = _bv_v.BUILD_VARIANT
try:
    # variant A: unchanged — the collector runs and the step reports success
    _recA = _Rec()
    _sys_v.modules["garmin_collector"] = _fake_coll
    with patch.object(_du, "log", _recA):
        _okA = _du._run_garmin_sync()
    check("V1 variant A: the collector's main() runs once and the step returns True, no error line",
          _okA is True and _called["main"] == 1 and _recA.m["error"] == [])
    # variant B: the Personal run takes the place; the collector module is not even imported (P6e-3b)
    _called["main"] = 0
    _sys_v.modules.pop("garmin_collector", None)
    _bv_v.BUILD_VARIANT = "B"
    _pers = {}
    for _ret in (True, False):
        _recB = _Rec()
        _stand = MagicMock(return_value=_ret)
        with patch.object(_du, "log", _recB), patch.object(_du, "_run_personal_sync", _stand):
            _okB = _du._run_garmin_sync()
        _pers[_ret] = (_okB, _stand.call_count, _recB.m["error"])
    check("V1 variant B: the step hands on what the Personal run returns (True and False), and calls it once",
          _pers[True][:2] == (True, 1) and _pers[False][:2] == (False, 1))
    check("V1 variant B: no line of its own, the collector is neither imported nor started (no archive work before a login that cannot happen)",
          _pers[True][2] == [] and _pers[False][2] == [] and _called["main"] == 0 and "garmin_collector" not in _sys_v.modules)
    # an unknown variant ends loud, as a failed step (not as variant A)
    _called["main"] = 0
    _sys_v.modules["garmin_collector"] = _fake_coll
    _bv_v.BUILD_VARIANT = "X"
    _recX = _Rec()
    with patch.object(_du, "log", _recX):
        _okX = _du._run_garmin_sync()
    check("V1 an unknown variant: the step returns False with an error line, main() is not called",
          _okX is False and _called["main"] == 0 and any("Garmin sync failed" in m for m in _recX.m["error"]))
finally:
    _bv_v.BUILD_VARIANT = _v_saved
    _sys_v.modules.pop("garmin_collector", None)
    if _had_coll is not None:
        _sys_v.modules["garmin_collector"] = _had_coll
check("V1 the variant is back at A after the cases", _bv_v.BUILD_VARIANT == "A")
# build_variant is found only after _setup_paths() has put garmin/ on sys.path (main() does that); an import at the head of the
# file would stop every daily run with ModuleNotFoundError, also in variant A.
_du_src = (Path(__file__).resolve().parent.parent / "scheduler" / "daily_update.py").read_text(encoding="utf-8")
_du_tree = __import__("ast").parse(_du_src)
_top = [n for n in _du_tree.body if isinstance(n, (__import__("ast").Import, __import__("ast").ImportFrom))]
_top_names = {a.name for n in _top if isinstance(n, __import__("ast").Import) for a in n.names} | {n.module for n in _top if isinstance(n, __import__("ast").ImportFrom)}
_fn = next(n for n in _du_tree.body if isinstance(n, __import__("ast").FunctionDef) and n.name == "_run_garmin_sync")
_fn_imports = [a.name for n in __import__("ast").walk(_fn) if isinstance(n, __import__("ast").Import) for a in n.names]
check("V1 daily_update imports build_variant inside _run_garmin_sync, before garmin_collector, and not at the head of the file",
      "build_variant" not in _top_names and _fn_imports.index("build_variant") < _fn_imports.index("garmin_collector"))


# ═════════════════════════════════════════════════════════════════════════════
#  D7 to D10. Variant B in main() and the Personal run (v1.7.9.7, P6e-3b)
# ═════════════════════════════════════════════════════════════════════════════
import sys as _sysd  # noqa: E402
from datetime import date as _date  # noqa: E402

_GAP_BIG = (_date(2026, 1, 1), _date(2026, 1, 31), 31)
_VARIANT_LINE = "  ✗ The program file build_variant.py could not be read or holds an unknown variant (neither A nor B). Nothing was started."
_SETTINGS_LINES = ["  Settings missing or incomplete.", "  Please open the app and save your settings first."]
_B_ORDER = ["variant", "saved", "folder_check", "schema_check", "version", "sync", "context", "dash"]
_A_ORDER = ["variant", "password", "folder_check", "schema_check", "rhr", "track", "device", "prediction", "bodybattery",
            "catchup", "version", "gap", "sync", "context", "dash"]


def _run_v(arch, personal=True, saved=True, email="", extra=None, outdated=False, gap=(None, None, 0), sync=True,
           context=True, dash=True, newer=(None, None), snapshot=True, unknown=False):
    """main() with every step stood in for or spied on. Returns (exit code, spies, log recorder, the environment as main()
    left it, the order of the steps, what the sync stand-in saw in the environment)."""
    s = {"email": email, "base_dir": str(arch), **(extra or {})}
    order, seen = [], {}

    def spy(name, value=None, effect=None):
        def f(*a, **k):
            order.append(name)
            if effect is not None:
                effect()
            return value
        return MagicMock(side_effect=f)

    def _variant():
        order.append("variant")
        if unknown:
            if unknown == "import":
                raise ModuleNotFoundError("No module named 'build_variant' EXC-TEXT-MARKER-6e3b-k")
            raise ValueError("BUILD_VARIANT must be one of ('A', 'B'), found 'X'")
        return personal

    def _see():
        seen["email"] = os.environ.get("GARMIN_EMAIL")
        seen["password"] = os.environ.get("GARMIN_PASSWORD")
        seen["migrate"] = os.environ.get("GARMIN_SCHEMA_MIGRATE")

    m = {
        "variant": MagicMock(side_effect=_variant),
        "settings": MagicMock(return_value=s),
        "saved": spy("saved", saved),
        "password": spy("password", "pw"),
        "start_log": MagicMock(), "attach": MagicMock(), "close": MagicMock(),
        "folder": spy("folder_check", False), "schema": spy("schema_check", outdated),
        "snapshot": spy("snapshot", snapshot), "count": spy("recheck", 0),
        "rhr": spy("rhr", 0), "track": spy("track", 0), "device": spy("device", 0),
        "prediction": spy("prediction", 0), "catchup": spy("catchup", 0),
        "bodybattery": spy("bodybattery", 0),
        "version": spy("version", newer), "gap": spy("gap", gap),
        "sync": spy("sync", sync, _see), "context": spy("context", context), "dash": spy("dash", dash),
    }
    rec = _Rec()
    patches = [
        patch.dict(os.environ, {}, clear=False),
        patch.object(_du, "log", rec),
        patch.object(_du, "_setup_paths"),
        patch.object(_du, "_is_personal", m["variant"]),
        patch.object(_du, "_load_settings", m["settings"]),
        patch.object(_du, "_settings_saved", m["saved"]),
        patch.object(_du, "_load_password", m["password"]),
        patch.object(_du, "_start_daily_log", m["start_log"]),
        patch.object(_du, "_close_daily_log", m["close"]),
        patch.object(_du, "_attach_redact_filter", m["attach"]),
        patch.object(_du, "_check_folder_migration", m["folder"]),
        patch.object(_du, "_check_schema_migration", m["schema"]),
        patch.object(_du, "_make_migration_snapshot", m["snapshot"]),
        patch.object(_du, "_count_outdated_summaries", m["count"]),
        patch.object(_du.process_status, "is_running", return_value=False),
        patch.object(_du, "_check_resting_hr_repair", m["rhr"]),
        patch.object(_du, "_check_track_migration", m["track"]),
        patch.object(_du, "_check_device_repair", m["device"]),
        patch.object(_du, "_check_prediction_repair", m["prediction"]),
        patch.object(_du, "_check_body_battery_repair", m["bodybattery"]),
        patch.object(_du, "_check_prediction_catchup", m["catchup"]),
        patch.object(_du, "_check_version", m["version"]),
        patch.object(_du, "_detect_gap", m["gap"]),
        patch.object(_du, "_run_garmin_sync", m["sync"]),
        patch.object(_du, "_run_context_sync", m["context"]),
        patch.object(_du, "_run_dashboards", m["dash"]),
        patch.object(_du, "_run_cache_sync"),
        patch.object(_du, "_run_export"),
    ]
    with ExitStack() as stack:
        for p in patches:
            stack.enter_context(p)
        for k in ("GARMIN_OUTPUT_DIR", "GARMIN_SCHEMA_MIGRATE", "GARMIN_EMAIL", "GARMIN_PASSWORD"):
            os.environ.pop(k, None)
        code = _du.main()
        env_after = dict(os.environ)
    return code, m, rec, env_after, order, seen


# ══════════════════════════════════════════════════════════════════════════════
section("D7. daily_update.main(): variant B has no e-mail, no password, no hints, no gap detection")

with _isolated_log_env("du_b") as _b:
    _code, _m, _rec, _env, _order, _seen = _run_v(_b / "archive")
    check("D7 B without an e-mail (settings saved): the run goes on and ends with exit code 0", _code == 0)
    check("D7 B order: variant, settings check, folder check, schema check, version check, sync, context sync, dashboards (nothing of variant A in between)",
          _order == _B_ORDER)
    check("D7 B the password is never loaded", _m["password"].call_count == 0)
    check("D7 B the sync sees an empty GARMIN_EMAIL and an empty GARMIN_PASSWORD", _seen == {"email": "", "password": "", "migrate": None})
    check("D7 B the B line is in the log (the Personal run chooses its days)",
          "  Variant B: the Personal run chooses its days itself." in _rec.m["info"])
    check("D7 B no gap line of variant A", not any("Gap detected" in x or "yesterday sync" in x for x in _rec.m["info"]))
    check("D7 B the daily log is started and closed, the redact filter attached", _m["start_log"].call_count == 1
          and _m["attach"].call_count == 1 and _m["close"].call_count == 1)

with _isolated_log_env("du_b_mail") as _b:
    _code, _m, _rec, _env, _order, _seen = _run_v(_b / "archive", email="someone@example.invalid")
    check("D7 B an e-mail saved by variant A is not handed on: the sync sees an empty GARMIN_EMAIL and GARMIN_PASSWORD",
          _code == 0 and _seen["email"] == "" and _seen["password"] == "")

with _isolated_log_env("du_b_gap") as _b:
    _code, _m, _rec, _env, _order, _seen = _run_v(_b / "archive", gap=_GAP_BIG)
    check("D7 B a gap of 31 days: no detection, no hard stop, exit code 0", _code == 0 and _m["gap"].call_count == 0 and _order == _B_ORDER)

with _isolated_log_env("du_b_version") as _b:
    _code, _m, _rec, _env, _order, _seen = _run_v(_b / "archive", newer=("v9.9.9", {"x": 1}),
                                                   extra={"daily_update_auto_update": True})
    check("D7 B a newer release (auto-update on, not an installed EXE): checked once, a warning, exit code 5",
          _code == 5 and _m["version"].call_count == 1 and "  Update available: v9.9.9" in _rec.m["warning"])

with _isolated_log_env("du_b_migrate") as _b:
    _code, _m, _rec, _env, _order, _seen = _run_v(_b / "archive", outdated=True, extra={"daily_update_auto_migrate": True})
    check("D7 B outdated summaries, even with daily_update_auto_migrate on: exit code 1, no safety copy",
          _code == 1 and _m["snapshot"].call_count == 0 and _m["sync"].call_count == 0)
    check("D7 B it says so with the two usual lines and one more", _rec.m["error"] == [
        "  Schema migration required.", "  Please open the app to run the migration first.", "  Variant B does not migrate summaries."])
    check("D7 B only the folder check and the schema check ran, GARMIN_SCHEMA_MIGRATE is not set",
          _order == ["variant", "saved", "folder_check", "schema_check"] and "GARMIN_SCHEMA_MIGRATE" not in _env)

with _isolated_log_env("du_b_sync_false") as _b:
    _code, _m, _rec, _env, _order, _seen = _run_v(_b / "archive", sync=False)
    check("D7 B a failed Personal run: exit code 3", _code == 3)
    check("D7 B the context sync still runs, the dashboards are skipped",
          _m["context"].call_count == 1 and _m["dash"].call_count == 0 and "  API error(s) detected — skipping dashboards." in _rec.m["warning"])
    check("D7 B the closing line names the API errors", "  Daily sync completed with API errors. Check log/daily/." in _rec.m["error"])

with _isolated_log_env("du_b_ctx_false") as _b:
    _code, *_ = _run_v(_b / "archive", context=False)
    check("D7 B a failed context sync: exit code 3, as in A", _code == 3)

with _isolated_log_env("du_b_dash_false") as _b:
    _code, *_ = _run_v(_b / "archive", dash=False)
    check("D7 B failed dashboards: exit code 4, as in A", _code == 4)

# ══════════════════════════════════════════════════════════════════════════════
section("D8. daily_update._settings_saved(): variant B asks whether the app ever saved its settings (E-1)")

_sysd.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import garmin_app_settings as _gas  # noqa: E402

with _isolated_log_env("du_saved") as _b:
    def _saved(content, name):
        p = _b / name
        if isinstance(content, bytes):
            p.write_bytes(content)
        elif content is not None:
            p.write_text(content, encoding="utf-8")
        with patch.object(_gas, "SETTINGS_FILE", p):
            return _du._settings_saved()

    check("D8 a file that is not there is not saved settings", _saved(None, "none.json") is False)
    check("D8 an empty file", _saved("", "empty.json") is False)
    check("D8 bytes that are no text and no JSON", _saved(b"\xff\xfe\x00\x01", "bytes.json") is False)
    check("D8 text that is no JSON", _saved("{not json", "text.json") is False)
    check("D8 a JSON list", _saved('["base_dir"]', "list.json") is False)
    check("D8 a JSON number", _saved("42", "number.json") is False)
    check("D8 an object without base_dir", _saved('{"email": "a@b.c"}', "nobase.json") is False)
    check("D8 base_dir empty", _saved('{"base_dir": ""}', "emptybase.json") is False)
    check("D8 base_dir only blanks", _saved('{"base_dir": "   "}', "blankbase.json") is False)
    check("D8 base_dir a number", _saved('{"base_dir": 5}', "numbase.json") is False)
    check("D8 base_dir null", _saved('{"base_dir": null}', "nullbase.json") is False)
    check("D8 an object with a base_dir text (no e-mail needed)", _saved('{"base_dir": "D:/archive"}', "good.json") is True)
    check("D8 a read error is False, not an exception",
          _du._settings_saved.__call__ is not None and patch.object(_gas, "SETTINGS_FILE", _b) is not None
          and (lambda: (patch.object(_gas, "SETTINGS_FILE", _b).start(), _du._settings_saved(), patch.stopall())[1])() is False)

with _isolated_log_env("du_b_unsaved") as _b:
    _code, _m, _rec, _env, _order, _seen = _run_v(_b / "archive", saved=False)
    check("D8 B settings not saved: exit code 2 with the two usual lines", _code == 2 and _rec.m["error"] == _SETTINGS_LINES)
    check("D8 B nothing else happened: no daily log, no password, no folder check, no output folder in the environment",
          _order == ["variant", "saved"] and _m["start_log"].call_count == 0 and _m["password"].call_count == 0
          and "GARMIN_OUTPUT_DIR" not in _env)

with _isolated_log_env("du_b_nobase") as _b:
    _code, _m, _rec, _env, _order, _seen = _run_v(_b / "archive", saved=True, extra={"base_dir": ""})
    check("D8 B saved but the merged settings carry no base_dir: exit code 2", _code == 2 and _rec.m["error"] == _SETTINGS_LINES)

# ══════════════════════════════════════════════════════════════════════════════
section("D9. daily_update.main(): an unknown variant stops first (E-4); variant A as before")

with _isolated_log_env("du_unknown") as _b:
    _code, _m, _rec, _env, _order, _seen = _run_v(_b / "archive", unknown=True)
    check("D9 unknown variant: exit code 3 and exactly one fixed error line (no text of the exception)",
          _code == 3 and _rec.m["error"] == [_VARIANT_LINE])
    check("D9 nothing was read or started: no settings, no check of saved settings, no password, no daily log, no output folder",
          _order == ["variant"] and _m["settings"].call_count == 0 and _m["start_log"].call_count == 0
          and "GARMIN_OUTPUT_DIR" not in _env and "GARMIN_EMAIL" not in _env)

with _isolated_log_env("du_missing") as _b:
    _code, _m, _rec, _env, _order, _seen = _run_v(_b / "archive", unknown="import")
    check("D9 a missing build_variant.py (ImportError): exit code 3 and the same fixed line, not a traceback with exit code 1",
          _code == 3 and _rec.m["error"] == [_VARIANT_LINE])
    check("D9 the text of that exception is nowhere in the log, and nothing was read or started",
          "EXC-TEXT-MARKER-6e3b-k" not in " ".join(sum(_rec.m.values(), []))
          and _order == ["variant"] and _m["settings"].call_count == 0 and _m["start_log"].call_count == 0)

import build_variant as _bvd  # noqa: E402

_bvd_saved = _bvd.BUILD_VARIANT
try:
    _bvd.BUILD_VARIANT = "A"
    _isp_a = _du._is_personal()
    _bvd.BUILD_VARIANT = "B"
    _isp_b = _du._is_personal()
    _isp_x = "unset"
    for _bad in ("X", "", None, "a"):
        _bvd.BUILD_VARIANT = _bad
        try:
            _du._is_personal()
            _isp_x = "no error"
            break
        except ValueError:
            _isp_x = "ValueError"
finally:
    _bvd.BUILD_VARIANT = _bvd_saved
check("D9 the real _is_personal(): A is False, B is True", _isp_a is False and _isp_b is True)
check("D9 the real _is_personal() lets every unknown variant (X, empty, None, lower case) raise ValueError, it never answers", _isp_x == "ValueError")
check("D9 the variant is back at its value after the cases", _bvd.BUILD_VARIANT == _bvd_saved)

_bv_mod = _sysd.modules.get("build_variant")
_sysd.modules["build_variant"] = None   # makes "import build_variant" raise ImportError, as a missing file does
try:
    try:
        _du._is_personal()
        _isp_imp = "answered"
    except ImportError:
        _isp_imp = "ImportError"
finally:
    _sysd.modules["build_variant"] = _bv_mod
check("D9 the real _is_personal() with a build_variant that cannot be imported raises ImportError, it never answers", _isp_imp == "ImportError")

with _isolated_log_env("du_a_nomail") as _b:
    _code, _m, _rec, _env, _order, _seen = _run_v(_b / "archive", personal=False, email="")
    check("D9 A without an e-mail: exit code 2 with the two usual lines, as before", _code == 2 and _rec.m["error"] == _SETTINGS_LINES)
    check("D9 A the settings check of B is not asked, nothing else started", _order == ["variant"] and _m["saved"].call_count == 0
          and _m["password"].call_count == 0)

with _isolated_log_env("du_a_ok") as _b:
    _code, _m, _rec, _env, _order, _seen = _run_v(_b / "archive", personal=False, email="a@b.c")
    check("D9 A with an e-mail: exit code 0 and every step of variant A in its order", _code == 0 and _order == _A_ORDER)
    check("D9 A the password is loaded once and the sync sees the account", _m["password"].call_count == 1
          and _seen == {"email": "a@b.c", "password": "pw", "migrate": None})
    check("D9 A no B line in the log", not any("variant B" in x for x in _rec.m["info"]))
    check("D9 A the settings check of B is never asked", _m["saved"].call_count == 0)

with _isolated_log_env("du_a_gap") as _b:
    _code, _m, _rec, _env, _order, _seen = _run_v(_b / "archive", personal=False, email="a@b.c", gap=_GAP_BIG)
    check("D9 A a gap of 31 days: hard stop, exit code 3, the sync does not run",
          _code == 3 and _m["gap"].call_count == 1 and _m["sync"].call_count == 0
          and _rec.m["error"] == ["  31 days missing in archive.", "  Gap too large for automated sync — please open the app."])

with _isolated_log_env("du_a_version") as _b:
    _code, _m, _rec, _env, _order, _seen = _run_v(_b / "archive", personal=False, email="a@b.c", newer=("v9.9.9", {"x": 1}))
    check("D9 A a newer release: the version check ran and the run ends with exit code 5", _code == 5 and _m["version"].call_count == 1)

with _isolated_log_env("du_a_migrate") as _b:
    _code, _m, _rec, _env, _order, _seen = _run_v(_b / "archive", personal=False, email="a@b.c", outdated=True,
                                                   extra={"daily_update_auto_migrate": True})
    check("D9 A auto_migrate on: the safety copy is made and GARMIN_SCHEMA_MIGRATE reaches the sync",
          _code == 0 and _m["snapshot"].call_count == 1 and _seen["migrate"] == "1")

# ══════════════════════════════════════════════════════════════════════════════
section("D10. daily_update._run_personal_sync(): reload of garmin_config, the entry point, its flags and exit codes (E-2, E-5)")

from gla_testenv import cfg as _cfgd  # noqa: E402

_MARK_X = "EXC-TEXT-MARKER-6e3b-not-a-value"


def _call_personal(main, env=None):
    """_run_personal_sync() with a stand-in for garmin_personal_entry and the REAL reload of garmin_config; garmin_config and the
    environment are put back afterwards (the capitals of the module are saved and restored)."""
    rec = _Rec()
    snap = {k: getattr(_cfgd, k) for k in dir(_cfgd) if k.isupper()}
    had = _sysd.modules.get("garmin_personal_entry")
    fake = type(_sysd)("garmin_personal_entry")
    fake.main = main
    _sysd.modules["garmin_personal_entry"] = fake
    try:
        with patch.dict(os.environ, env or {}, clear=False), patch.object(_du, "log", rec):
            ok = _du._run_personal_sync()
    finally:
        if had is None:
            _sysd.modules.pop("garmin_personal_entry", None)
        else:
            _sysd.modules["garmin_personal_entry"] = had
        for k, v in snap.items():
            setattr(_cfgd, k, v)
    return ok, rec


_ctx_env = {"GARMIN_SESSION_LOG_PREFIX": "daily", "GARMIN_DAYS_BACK": "45", "GARMIN_SYNC_MODE": "recent"}
_seen_cfg = {}


def _entry_ok(flags):
    def main(stop_event=None):
        _seen_cfg["prefix"] = _cfgd.SESSION_LOG_PREFIX
        _seen_cfg["days"] = _cfgd.SYNC_DAYS
        _seen_cfg["called"] = _seen_cfg.get("called", 0) + 1
        return flags
    return main


_seen_cfg.clear()
_ok, _rec = _call_personal(_entry_ok({"had_errors": False, "had_incomplete": False}), _ctx_env)
check("D10 clean run: True and one success line, no error and no warning", _ok is True and _rec.m["error"] == []
      and _rec.m["warning"] == [] and "  ✓ Personal sync complete" in _rec.m["info"])
check("D10 the entry sees the values of step 7 after the reload (prefix daily, 45 days)",
      _seen_cfg == {"prefix": "daily", "days": 45, "called": 1})
check("D10 garmin_config is back at its values afterwards", _cfgd.SYNC_DAYS == int(os.environ["GARMIN_DAYS_BACK"])
      and _cfgd.SESSION_LOG_PREFIX == "garmin")

_ok, _rec = _call_personal(_entry_ok({"had_errors": False, "had_incomplete": True}), _ctx_env)
check("D10 incomplete days: still True (exit code 0 of the daily run), one warning line, no error line",
      _ok is True and len(_rec.m["warning"]) == 1 and "incomplete days" in _rec.m["warning"][0] and _rec.m["error"] == [])

_ok, _rec = _call_personal(_entry_ok({"had_errors": True, "had_incomplete": False}), _ctx_env)
check("D10 errors: False and one error line that names log/fail", _ok is False and len(_rec.m["error"]) == 1
      and "finished with errors" in _rec.m["error"][0] and "log/fail" in _rec.m["error"][0])

_ok, _rec = _call_personal(_entry_ok({"had_errors": True, "had_incomplete": True}), _ctx_env)
check("D10 errors and incomplete days: False (errors win), the error line and no success line",
      _ok is False and len(_rec.m["error"]) == 1 and "  ✓ Personal sync complete" not in _rec.m["info"])


def _exit_with(code):
    def main(stop_event=None):
        raise SystemExit(code)
    return main


for _code_x, _want in ((1, False), (2, False), (3, False), (0, True), (None, True)):
    _ok, _rec = _call_personal(_exit_with(_code_x), _ctx_env)
    check(f"D10 SystemExit({_code_x}): {_want}" + (" with a line that names the code" if not _want else " and no error line"),
          _ok is _want and (_rec.m["error"] == [f"  ✗ Personal sync exited with code {_code_x}"] if not _want else _rec.m["error"] == []))


def _raises(main_exc):
    def main(stop_event=None):
        raise main_exc
    return main


_ok, _rec = _call_personal(_exit_with(_MARK_X), _ctx_env)
check("D10 SystemExit with a text as code is a failure, not a success", _ok is False and len(_rec.m["error"]) == 1
      and _rec.m["error"][0].startswith("  ✗ Personal sync exited with code "))
_ok, _rec = _call_personal(_entry_ok({"had_errors": "no", "had_incomplete": False}), _ctx_env)
check("D10 a flag that is a non-empty text counts as an error (fails closed), also the text \"no\"", _ok is False)
_ok, _rec = _call_personal(_entry_ok({"had_errors": False, "had_incomplete": False, "extra": 1}), _ctx_env)
check("D10 extra keys in the flag dict are ignored", _ok is True and _rec.m["error"] == [])

_ok, _rec = _call_personal(_raises(RuntimeError(_MARK_X)), _ctx_env)
check("D10 an exception: False and a line with the type only", _ok is False and _rec.m["error"] == ["  ✗ Personal sync failed (RuntimeError)"])
check("D10 the text of the exception is nowhere in the log", _MARK_X not in " ".join(sum(_rec.m.values(), [])))

_ok, _rec = _call_personal(lambda stop_event=None: None, _ctx_env)
check("D10 an entry that returns nothing is a failure (TypeError), not a success", _ok is False
      and _rec.m["error"] == ["  ✗ Personal sync failed (TypeError)"])
_ok, _rec = _call_personal(lambda stop_event=None: {"had_errors": False}, _ctx_env)
check("D10 an entry that returns an incomplete dict is a failure (KeyError)", _ok is False
      and _rec.m["error"] == ["  ✗ Personal sync failed (KeyError)"])

_seen_cfg.clear()
_ok, _rec = _call_personal(_entry_ok({"had_errors": False, "had_incomplete": False}), {**_ctx_env, "GARMIN_DAYS_BACK": "not-a-number"})
check("D10 a reload that fails: False, the fixed line with the type, the entry point is not called",
      _ok is False and _rec.m["error"] == ["  ✗ The configuration could not be reloaded (ValueError). Nothing was started. "
                                              "Please check the days and the request delays in the settings of the app."]
      and _seen_cfg.get("called", 0) == 0)
check("D10 garmin_config is back at its values after a failed reload too",
      _cfgd.SESSION_LOG_PREFIX == "garmin" and isinstance(_cfgd.SYNC_DAYS, int))


# ══════════════════════════════════════════════════════════════════════════════
section("D11. The settings reach the sync of variant A (v1.7.9.9, C1): tested inside the run, not at the hand-over")
# garmin_config is already loaded in this process, as it is in the real run after step 3b; without a reload the collector
# would work with the values from that moment. The stand-in collector notes what it finds in garmin_config.

_seen_a = {}


def _collector_main(*a, **k):
    _seen_a.update(called=_seen_a.get("called", 0) + 1, mode=_cfgd.SYNC_MODE, days=_cfgd.SYNC_DAYS,
                   delays=(_cfgd.REQUEST_DELAY_MIN, _cfgd.REQUEST_DELAY_MAX), email=_cfgd.GARMIN_EMAIL,
                   password=_cfgd.GARMIN_PASSWORD, prefix=_cfgd.SESSION_LOG_PREFIX)


def _run_a(arch, extra=None, gap=(None, None, 0), personal=False):
    """The real main() with the real _build_env() and _run_garmin_sync(); the steps around them are stood in for."""
    _seen_a.clear()
    rec = _Rec()
    snap = {k: getattr(_cfgd, k) for k in dir(_cfgd) if k.isupper()}
    fakes = {n: type(_sysd)(n) for n in ("garmin_collector", "garmin_personal_entry")}
    fakes["garmin_collector"].main = _collector_main
    fakes["garmin_personal_entry"].main = lambda *a, **k: (_collector_main(), {"had_errors": False, "had_incomplete": False})[1]
    s = {"email": "a@b.example", "base_dir": str(arch), **(extra or {})}
    quiet = {n: patch.object(_du, n) for n in ("_setup_paths", "_start_daily_log", "_close_daily_log", "_attach_redact_filter", "_run_cache_sync", "_run_export")}
    zero = {n: patch.object(_du, n, return_value=0) for n in ("_check_resting_hr_repair", "_check_track_migration", "_check_device_repair",
            "_check_prediction_repair", "_check_body_battery_repair", "_check_prediction_catchup")}
    with ExitStack() as st:
        for p in (*quiet.values(), *zero.values(), patch.dict(os.environ, {}, clear=False), patch.dict(_sysd.modules, fakes),
                  patch.object(_bv_v, "BUILD_VARIANT", "B" if personal else "A"), patch.object(_du, "log", rec),
                  patch.object(_du, "_is_personal", return_value=personal), patch.object(_du, "_settings_saved", return_value=True),
                  patch.object(_du, "_load_settings", return_value=s), patch.object(_du, "_load_password", return_value="pw-marker"),
                  patch.object(_du, "_check_folder_migration", return_value=False), patch.object(_du, "_check_schema_migration", return_value=False),
                  patch.object(_du.process_status, "is_running", return_value=False), patch.object(_du, "_check_version", return_value=(None, None)),
                  patch.object(_du, "_detect_gap", return_value=gap), patch.object(_du, "_run_context_sync", return_value=True),
                  patch.object(_du, "_run_dashboards", return_value=True)):
            st.enter_context(p)
        try:
            code = _du.main()
        finally:
            for k, v in snap.items():
                setattr(_cfgd, k, v)
    return code, dict(_seen_a), rec


def _gap_of(n):
    return (_date.today() - _td11(days=n), _date.today() - _td11(days=1), n)


from datetime import timedelta as _td11  # noqa: E402

with _isolated_log_env("du_c1") as _b:
    _set = {"sync_days": "4", "request_delay_min": "1.5", "request_delay_max": "2.5"}
    _code, _s11, _rec = _run_a(_b / "archive", _set)
    check("D11 days, delays and account of the settings are what the collector works with",
          _code == 0 and _s11.get("called") == 1 and _s11["days"] == 4 and _s11["delays"] == (1.5, 2.5)
          and _s11["email"] == "a@b.example" and _s11["password"] == "pw-marker")
    check("D11 the mode stays \"recent\" on purpose, also when the app is set to auto",
          _run_a(_b / "archive", {**_set, "sync_mode": "auto"})[1].get("mode") == "recent")
    check("D11 the session log of variant A starts with garmin_ (the collector prunes garmin_*.log only), variant B keeps daily",
          _s11["prefix"] == "garmin_daily" and _run_a(_b / "archive", _set, personal=True)[1].get("prefix") == "daily")
    _code, _s11, _rec = _run_a(_b / "archive", {"sync_days": "", "request_delay_min": "", "request_delay_max": ""})
    check("D11 empty fields get the defaults of the app (90 days, 5 to 20 s), the run is not stopped",
          _code == 0 and _s11.get("days") == 90 and _s11.get("delays") == (5.0, 20.0))
    _code, _s11, _rec = _run_a(_b / "archive", {**_set, "sync_days": "abc"})
    check("D11 days that are not a number: the collector is not called, one line says where to look, exit code 3",
          _code == 3 and "called" not in _s11 and any("Nothing was started" in m and "days" in m for m in _rec.m["error"]))

    check("D11 a gap longer than the setting is fetched completely (4 days set, 6 missing)",
          _run_a(_b / "archive", _set, gap=_gap_of(6))[1].get("days") == 6)
    check("D11 a gap shorter than the setting does not shorten the range (4 days set, 2 missing)",
          _run_a(_b / "archive", _set, gap=_gap_of(2))[1].get("days") == 4)
    check("D11 days that are not a number stop the run with a gap too", "called" not in _run_a(
          _b / "archive", {**_set, "sync_days": "abc"}, gap=_gap_of(3))[1])

import garmin_sync as _sync11  # noqa: E402
_n11 = int(_du._days_back({"sync_days": "4"}, _gap_of(6)[0]))
with patch.object(_sync11.cfg, "SYNC_MODE", "recent"), patch.object(_sync11.cfg, "SYNC_DAYS", _n11):
    check("D11 the range of the collector starts exactly at the first missing day",
          _sync11.resolve_date_range(None) == (_gap_of(6)[0], _date.today() - _td11(days=1)))


# ══════════════════════════════════════════════════════════════════════════════
section("D9. v1.7.9.8 (P7.1): the unattended update takes only the release files of its own variant")

import sys as _sys9  # noqa: E402
import build_variant as _bv9  # noqa: E402


def _release9(*suffixes):
    return {"assets": [{"name": name, "browser_download_url": "https://example.invalid/" + name}
                       for s in suffixes for name in _du.updater.release_names(s).values() if not name.endswith(".exe")]}


def _apply9(tmp, variant, is_t3, release):
    """(prepare_update calls, helper starts, error text) of one _apply_update_unattended() run; nothing real is touched."""
    prepare, popen = MagicMock(), MagicMock()
    error = ""
    with patch.object(_bv9, "BUILD_VARIANT", variant), \
            patch.object(_du.updater, "prepare_update", prepare), \
            patch.object(_du.subprocess, "Popen", popen), \
            patch.object(_du.subprocess, "run"), \
            patch.object(_du.process_status, "get_pid", return_value=None), \
            patch.object(_du.process_status, "is_mcp_running", return_value=False), \
            patch.object(_du, "_repo_root", tmp), \
            patch.object(_sys9, "executable", str(tmp / "daily_update.exe")):
        try:
            _du._apply_update_unattended(release, is_t3)
        except RuntimeError as e:
            error = str(e)
    return prepare.call_args_list, popen.call_count, error


with _isolated_log_env("du_upd") as _b:
    _both = _release9("", "_personal_API")
    for _variant, _suffix in (("A", ""), ("B", "_personal_API")):
        for _is_t3, _key in ((False, "t2"), (True, "t3")):
            _calls, _starts, _err = _apply9(_b, _variant, _is_t3, _both)
            _n = _du.updater.release_names(_suffix)
            check(f"D9 {_variant} {_key}: a release with A and B files: exactly the {_variant} ZIP and checksum, one helper start",
                  _err == "" and _starts == 1 and len(_calls) == 1
                  and _calls[0].args[1] == "https://example.invalid/" + _n[f"{_key}_zip"]
                  and _calls[0].args[2] == "https://example.invalid/" + _n[f"{_key}_checksum"])
    for _variant, _other in (("B", ""), ("A", "_personal_API")):
        for _is_t3 in (False, True):
            _calls, _starts, _err = _apply9(_b, _variant, _is_t3, _release9(_other))
            check(f"D9 {_variant} {'t3' if _is_t3 else 't2'}: a release with only the other variant's files: "
                  "an error, nothing downloaded, no helper",
                  "ZIP asset" in _err and not _calls and _starts == 0)


def _gate9(tmp, variant, exe_present):
    """main() with a newer release and auto-update on, from a T2 layout under tmp that holds exe_present."""
    (tmp / "scheduler").mkdir(parents=True)
    (tmp / exe_present).write_text("x")
    apply = MagicMock()
    with patch.object(_bv9, "BUILD_VARIANT", variant), \
            patch.object(_du, "__file__", str(tmp / "scheduler" / "daily_update.py")), \
            patch.object(_du.frozen_paths, "is_t3_standalone", return_value=False), \
            patch.object(_du, "_apply_update_unattended", apply):
        code, *_ = _run_v(tmp / "archive", personal=variant == "B", newer=("v9.9.9", {"assets": []}),
                          extra={"daily_update_auto_update": True}, email="" if variant == "B" else "a@example.invalid")
    return code, apply.call_count


with _isolated_log_env("du_gate_b") as _b:
    check("D9 gate: B with its own T2 EXE applies the update",
          _gate9(_b / "i", "B", "Garmin_Local_Archive_personal_API.exe") == (0, 1))
with _isolated_log_env("du_gate_b_a") as _b:
    check("D9 gate: B next to only the A EXE applies nothing (exit code 5)",
          _gate9(_b / "i", "B", "Garmin_Local_Archive.exe") == (5, 0))
with _isolated_log_env("du_gate_a_b") as _b:
    check("D9 gate: A next to only the B EXE applies nothing (exit code 5)",
          _gate9(_b / "i", "A", "Garmin_Local_Archive_personal_API.exe") == (5, 0))

# ══════════════════════════════════════════════════════════════════════════════
#  D12. the MCP cache sync of the daily run (MCP-stdio D1)
# ══════════════════════════════════════════════════════════════════════════════
section("D12. daily_update._run_cache_sync(): only with a cache, before the export, never changes the exit code")

import subprocess as _sp12  # noqa: E402
import sys as _sys12  # noqa: E402

_SRC12 = Path(__file__).resolve().parent.parent
_real_cache_sync = _du._run_cache_sync


def _stub_update(result=None, error=None):
    """Stand-in for clients/mcp_update; records the calls."""
    stub = MagicMock()
    stub.SYNC_WAIT_SECONDS = 120
    stub.sync_all = MagicMock(return_value=result, side_effect=error)
    return stub


def _ok_result(**over):
    r = {"duration_seconds": 1.0, "health_days_failed": 0, "raw_fields_failed": 0, "diary_days_failed": 0,
         "diary_days_unreadable": 0, "diary_error": None}
    r.update(over)
    return r


def _cache12(arch):
    (arch / "sqlite").mkdir(parents=True, exist_ok=True)
    (arch / "sqlite" / "mcp_cache.db").write_bytes(b"")


def _step12(arch, stub):
    rec = _Rec()
    with patch.dict(_sys12.modules, {"mcp_update": stub}), patch.object(_du, "log", rec):
        _du._run_cache_sync({"base_dir": str(arch)})
    return rec


with _isolated_log_env("du_cache_step") as _b:
    _a = _b / "archive"
    _stub = _stub_update(_ok_result())
    _rec = _step12(_a, _stub)
    check("D12 no cache: no sync, no line, nothing created in the archive",
          _stub.sync_all.call_count == 0 and _rec.m["info"] == [] and not (_a / "sqlite").exists())

    _cache12(_a)
    _stub = _stub_update(_ok_result())
    _rec = _step12(_a, _stub)
    check("D12 with a cache: one sync that waits like the export",
          _stub.sync_all.call_args_list == [((), {"wait_seconds": 120})])
    check("D12 a clean sync says so and warns nothing",
          _rec.m["warning"] == [] and any("Cache synced (1.0s)" in line for line in _rec.m["info"]))

    for _key, _value in (("health_days_failed", 2), ("raw_fields_failed", 1), ("diary_days_failed", 3),
                         ("diary_days_unreadable", 4), ("diary_error", "feed broken")):
        _rec = _step12(_a, _stub_update(_ok_result(**{_key: _value})))
        check(f"D12 {_key} is a warning line", len(_rec.m["warning"]) == 1 and f"{_key}={_value}" in _rec.m["warning"][0])

    _rec = _step12(_a, _stub_update(error=RuntimeError("Another process is syncing the cache (waited 120 s)")))
    check("D12 a busy cache or a failing sync is one warning, no exception",
          len(_rec.m["warning"]) == 1 and "Another process" in _rec.m["warning"][0])


def _order_main(arch, **kw):
    seen = []
    code, m, rec, env_after, order = _run_main(arch, outdated=False, extra=(
        patch.object(_du, "_run_cache_sync", side_effect=lambda s: seen.append(("cache", s["base_dir"]))),
        patch.object(_du, "_run_export", side_effect=lambda s: seen.append(("export", s["base_dir"]))),
        *kw.get("more", ())))
    return code, seen


with _isolated_log_env("du_cache_main") as _b:
    _a = _b / "archive"
    _code, _seen = _order_main(_a)
    check("D12 main(): the cache sync runs once, before the export", _seen == [("cache", str(_a)), ("export", str(_a))]
          and _code == 0)

    _code, _seen = _order_main(_a, more=(patch.object(_du, "_run_context_sync", return_value=False),))
    check("D12 main(): it runs after API errors too", [n for n, _ in _seen] == ["cache", "export"] and _code == 3)

    _cache12(_a)
    _stub = _stub_update(error=RuntimeError("boom"))
    with patch.dict(_sys12.modules, {"mcp_update": _stub}):
        _code = _run_main(_a, outdated=False, extra=(patch.object(_du, "_run_cache_sync", _real_cache_sync),))[0]
    check("D12 main(): a failing cache sync leaves the exit code unchanged", _code == 0 and _stub.sync_all.call_count == 1)

# one run without stand-ins, in its own process (the cache path is fixed at import time): real sys.path, real sync
_CHILD12 = """
import importlib.util, json, logging, sys
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s", stream=sys.stdout)
spec = importlib.util.spec_from_file_location("du", sys.argv[1])
du = importlib.util.module_from_spec(spec)
spec.loader.exec_module(du)
du._setup_paths()
import mcp_sql
mcp_sql.init_db()
from garmin import garmin_config as cfg
cfg.QUALITY_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)   # the date range of the sync comes from here
cfg.QUALITY_LOG_FILE.write_text(json.dumps({"days": [{"date": "2026-03-01", "quality": "high"}]}), encoding="utf-8")
cfg.CONTEXT_WEATHER_SUMMARY_DIR.mkdir(parents=True, exist_ok=True)
(cfg.CONTEXT_WEATHER_SUMMARY_DIR / "weather_2026-03-01.json").write_text(
    json.dumps({"date": "2026-03-01", "fields": {"temperature_2m_max": 25.0}}), encoding="utf-8")
du._run_cache_sync({"base_dir": sys.argv[2]})
import sqlite3
conn = sqlite3.connect(mcp_sql.DB_PATH)
print("ROWS", [list(r) for r in conn.execute("SELECT * FROM mcp_context_days")])
"""

with _isolated_log_env("du_cache_real") as _b:
    _a = _b / "archive"
    _env = {**os.environ, "GARMIN_OUTPUT_DIR": str(_a), "USERPROFILE": str(_b / "home"), "HOME": str(_b / "home"),
            "GARMIN_MCP_DIARY_ENABLED": "0", "GARMIN_MCP_DIARY_EXPORT_ENABLED": "0", "PYTHONIOENCODING": "utf-8"}
    (_b / "home").mkdir(parents=True, exist_ok=True)
    _p = _sp12.run([_sys12.executable, "-c", _CHILD12, str(_SRC12 / "scheduler" / "daily_update.py"), str(_a)],
                   capture_output=True, text=True, encoding="utf-8", env=_env, timeout=120)
    _rows = [line for line in _p.stdout.splitlines() if line.startswith("ROWS")]
    check("D12 real run: ends cleanly and reports a synced cache", _p.returncode == 0 and "Cache synced" in _p.stdout)
    check("D12 real run: the context day of the archive is in the cache",
          bool(_rows) and "2026-03-01" in _rows[0] and "25.0" in _rows[0])
    if _p.returncode != 0 or not _rows or "25.0" not in _rows[0]:
        print(_p.stdout[-2000:], _p.stderr[-2000:])

summary()
