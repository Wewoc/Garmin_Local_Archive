#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_backup_personal.py — garmin_backup_personal (v1.7.9.5, block P4a)

Run from the project folder:
    python tests/test_backup_personal.py

Synthetic Personal stores in fresh folders; garmin_config's paths are pointed at them for the duration of each
block. Nothing here touches a real archive.
"""

import ast
import contextlib
import fnmatch
import json
import re
import shutil
import zipfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

from gla_testenv import cfg, _TMPDIR  # sets up the environment; must precede garmin_* imports
from support import check, section, summary

import garmin_backup_common as common
import garmin_backup_personal as bp
import garmin_personal_writer as pw

_CUR = date.today().strftime("%Y-%m")
_SRC = Path(__file__).resolve().parent.parent


# ════════════════════════════════════════════════════════
#  Helpers
# ════════════════════════════════════════════════════════

class _BLog:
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


@contextlib.contextmanager
def _env(name):
    """Fresh Personal store + backup folders; garmin_config's Personal paths point at them meanwhile."""
    base = _TMPDIR / f"bp_{name}"
    shutil.rmtree(base, ignore_errors=True)
    paths = {
        "PERSONAL_DIR": base / "personal",
        "PERSONAL_RAW_DIR": base / "personal" / "raw",
        "PERSONAL_SOURCE_DIR": base / "personal" / "source",
        "PERSONAL_BACKUP_DIR": base / "backup" / "personal",
        "PERSONAL_RAW_BACKUP_DIR": base / "backup" / "personal" / "raw",
        "PERSONAL_SOURCE_BACKUP_DIR": base / "backup" / "personal" / "source",
    }
    with contextlib.ExitStack() as stack:
        for k, v in paths.items():
            stack.enter_context(patch.object(cfg, k, v))
        yield base


@contextlib.contextmanager
def _logged():
    rec = _BLog()
    saved = (bp.log, common.log)
    bp.log = common.log = rec
    try:
        yield rec.calls
    finally:
        bp.log, common.log = saved


def _doc(day, v="x"):
    return json.dumps({"date": day, "schema_version": 1, "generated_by": "t", "origin": "personal_api", "v": v})


def _put_day(which, day, v="x"):
    d = cfg.PERSONAL_RAW_DIR if which == "raw" else cfg.PERSONAL_SOURCE_DIR
    pre = cfg.PERSONAL_FILE_PREFIX if which == "raw" else cfg.PERSONAL_SOURCE_FILE_PREFIX
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{pre}{day}.json").write_text(_doc(day, v), encoding="utf-8")


def _counter_file():
    return cfg.PERSONAL_DIR / cfg.PERSONAL_EMPTY_FILE_NAME


def _counter_copy():
    return cfg.PERSONAL_BACKUP_DIR / cfg.PERSONAL_EMPTY_FILE_NAME


def _put_counter(content):
    cfg.PERSONAL_DIR.mkdir(parents=True, exist_ok=True)
    data = content if isinstance(content, bytes) else json.dumps(content).encode("utf-8")
    _counter_file().write_bytes(data)
    return data


def _zip_names(path):
    with zipfile.ZipFile(path) as z:
        return sorted(z.namelist())


def _zip_entries(path):
    with zipfile.ZipFile(path) as z:
        return {n: z.read(n) for n in z.namelist()}


def _tree(root):
    out = {}
    if not root.exists():
        return out
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        out[rel] = None if p.is_dir() else p.read_bytes()
    return out


def _tmp_files(root):
    return [p for p in root.rglob("*.tmp")] if root.exists() else []


def _day_work():
    """Files with work to do per part: no backup copy yet plus copy differs (what backup_all() looks at first)."""
    return {which: common.check_backfill_needed(kind) + common.check_stale(kind) for which, kind in bp.day_kinds().items()}


def _counting(answer):
    calls = []

    def stop():
        calls.append(1)
        return answer
    return stop, calls


_COUNTER_OK = {"schema_version": 1, "days": {"2024-08-01": {"empty_answers": 2}}}


# ══════════════════════════════════════════════════════════════════════════════
section("A. garmin_backup_personal — module, kinds, reading guards")
# ══════════════════════════════════════════════════════════════════════════════

with _env("kinds"):
    _k = bp.day_kinds()
    check("A1 day_kinds: exactly raw and source", sorted(_k) == ["raw", "source"])
    check("A1 raw kind: folders, prefix, ZIP prefix, suffix, area",
          _k["raw"].src_dir == cfg.PERSONAL_RAW_DIR and _k["raw"].backup_dir == cfg.PERSONAL_RAW_BACKUP_DIR
          and _k["raw"].prefix == "garmin_personal_" and _k["raw"].zip_prefix == "personal_raw_backup_"
          and _k["raw"].suffix == ".json" and _k["raw"].area == "personal-raw")
    check("A1 source kind: folders, prefix, ZIP prefix, suffix, area",
          _k["source"].src_dir == cfg.PERSONAL_SOURCE_DIR and _k["source"].backup_dir == cfg.PERSONAL_SOURCE_BACKUP_DIR
          and _k["source"].prefix == "garmin_personal_source_" and _k["source"].zip_prefix == "personal_source_backup_"
          and _k["source"].suffix == ".json" and _k["source"].area == "personal-source")
    check("A1 both kinds log under backup_personal and use the dated-object check",
          all(k.log_prefix == "backup_personal" and k.is_valid is common.is_dated_object for k in _k.values()))
    check("A1 the kinds follow a changed path (built at call time)",
          bp.day_kinds()["raw"].src_dir == cfg.PERSONAL_RAW_DIR)

    _rp, _sp = _k["raw"].pattern, _k["source"].pattern
    check("A2 raw pattern matches a raw day file name, not a source one",
          fnmatch.fnmatch("garmin_personal_2026-12-01.json", _rp)
          and not fnmatch.fnmatch("garmin_personal_source_2026-12-01.json", _rp))
    check("A2 source pattern matches a source day file name",
          fnmatch.fnmatch("garmin_personal_source_2026-12-01.json", _sp)
          and not fnmatch.fnmatch("garmin_personal_2026-12-01.json", _sp))
    check("A2 a date written another way, a text or a wrong suffix is not matched",
          not any(fnmatch.fnmatch(n, _rp) for n in (
              "garmin_personal_2026-12-1.json", "garmin_personal_abcd-12-01.json", "garmin_personal_notes.json",
              "garmin_personal_2026-12-01.json.tmp", "garmin_personal_2026-12-01.txt", "garmin_personal_.json")))
    check("A2 the plain BackupKind keeps its own pattern (the override is only on the Personal kinds)",
          common.BackupKind(area="a", src_dir=Path("x"), backup_dir=Path("y"), prefix="p_", zip_prefix="z_",
                            is_valid=common.is_dated_object).pattern == "p_*.json")

    check("A3 the validity check accepts a day file with its own date",
          common.is_dated_object(_doc("2024-08-01").encode(), "2024-08-01"))
    check("A3 ... and refuses another date, text and a list",
          not common.is_dated_object(_doc("2024-08-02").encode(), "2024-08-01")
          and not common.is_dated_object(b"not json", "2024-08-01") and not common.is_dated_object(b"[1]", "2024-08-01"))

    try:
        bp.read_day_copy("bulk", "2024-08-01")
        _raised = False
    except ValueError:
        _raised = True
    check("A4 read_day_copy: an unknown part is a ValueError", _raised)
    _types = []
    for _w in (["raw"], {}, None, 1, b"raw", ("raw",)):
        try:
            bp.read_day_copy(_w, "2024-08-01")
            _types.append("no error")
        except ValueError:
            _types.append("ValueError")
        except Exception as _e:
            _types.append(type(_e).__name__)
    check("A4 read_day_copy: a part of another type (list, dict, None, number, bytes, tuple) is also a ValueError, never a TypeError",
          _types == ["ValueError"] * 6)
    check("A4 read_day_copy: a date that is no YYYY-MM-DD with ASCII digits is None, a path in it never reaches the disk",
          all(bp.read_day_copy("raw", d) is None for d in (
              "../x", "2024-8-1", "2024-08-01/..", "２０２４-08-01", "", None, 20240801, "2024-08-01\n")))
    with patch.object(common, "read_copy", return_value=b"copy") as _rc:
        _bad_dates = ("../x", "2024-8-1", "2024-08-01/..", "２０２４-08-01", "", None, 20240801, "2024-08-01\n")
        _answers = [bp.read_day_copy("raw", d) for d in _bad_dates]
        check("A4 read_day_copy: a bad date never reaches the common module (no file name is built from it)",
              _rc.call_count == 0 and all(a is None for a in _answers))
        check("A4 read_day_copy: a good date asks for exactly the file name of its kind",
              bp.read_day_copy("source", "2024-08-01") == b"copy"
              and _rc.call_count == 1 and _rc.call_args[0][1] == "garmin_personal_source_2024-08-01.json")
    check("A4 read_day_copy: a day without a backup copy is None", bp.read_day_copy("raw", "2024-08-01") is None)

with _env("empty"), _logged() as _calls:
    _r = bp.backup_all()
    check("A5 no Personal store at all: ok, not stopped, nothing copied",
          _r["ok"] is True and _r["stopped"] is False
          and (_r["raw"]["copied"], _r["source"]["copied"]) == (0, 0)
          and _r["counter"] == {"copied": 0, "present": 0, "failed": 0, "damaged": 0, "stopped": False})
    check("A5 no Personal store at all: no backup folder is created and nothing is logged above debug",
          not cfg.PERSONAL_BACKUP_DIR.exists() and not [m for lv, m in _calls if lv != "debug"])
    check("A5 no counter copy to read", bp.read_counter_copy() is None)


# ══════════════════════════════════════════════════════════════════════════════
section("B. garmin_backup_personal — backup_all on a mixed store")
# ══════════════════════════════════════════════════════════════════════════════

with _env("mixed"), _logged() as _calls:
    for _d in ("2024-08-01", "2024-08-02", f"{_CUR}-01"):
        _put_day("raw", _d, "r")
    for _d in ("2024-08-01", f"{_CUR}-01"):
        _put_day("source", _d, "s")
    _cdata = _put_counter(_COUNTER_OK)

    check("B1 before the first backup: 3 raw days and 2 source days are missing, no backup folder",
          _day_work() == {"raw": 3, "source": 2} and not cfg.PERSONAL_BACKUP_DIR.exists())
    _r = bp.backup_all()
    check("B2 backup_all: ok, not stopped", _r["ok"] is True and _r["stopped"] is False)
    check("B2 day files copied (raw 3, source 2), nothing refreshed or failed",
          (_r["raw"]["copied"], _r["raw"]["refreshed"], _r["raw"]["failed"], _r["raw"]["errors"]) == (3, 0, 0, 0)
          and (_r["source"]["copied"], _r["source"]["refreshed"], _r["source"]["failed"], _r["source"]["errors"]) == (2, 0, 0, 0))
    check("B2 the counter file is copied", _r["counter"] == {"copied": 1, "present": 0, "failed": 0, "damaged": 0, "stopped": False})
    _bk = cfg.PERSONAL_BACKUP_DIR
    check("B3 raw: the completed month is a ZIP, the open month a folder",
          _zip_names(_bk / "raw" / "personal_raw_backup_2024-08.zip")
          == ["garmin_personal_2024-08-01.json", "garmin_personal_2024-08-02.json"]
          and (_bk / "raw" / _CUR / f"garmin_personal_{_CUR}-01.json").is_file()
          and not (_bk / "raw" / "2024-08").exists())
    check("B3 source: its own folder, own ZIP name, own file prefix",
          _zip_names(_bk / "source" / "personal_source_backup_2024-08.zip") == ["garmin_personal_source_2024-08-01.json"]
          and (_bk / "source" / _CUR / f"garmin_personal_source_{_CUR}-01.json").is_file())
    check("B3 raw and source do not mix (the names in each ZIP carry its own prefix)",
          all(not n.startswith("garmin_personal_source_") for n in _zip_names(_bk / "raw" / "personal_raw_backup_2024-08.zip"))
          and all(n.startswith("garmin_personal_source_") for n in _zip_names(_bk / "source" / "personal_source_backup_2024-08.zip")))
    check("B3 the ZIP entries are the unchanged bytes of the day files",
          _zip_entries(_bk / "raw" / "personal_raw_backup_2024-08.zip")["garmin_personal_2024-08-01.json"]
          == (cfg.PERSONAL_RAW_DIR / "garmin_personal_2024-08-01.json").read_bytes())
    check("B3 the counter copy sits in the backup folder itself, byte for byte",
          _counter_copy().parent == _bk and _counter_copy().read_bytes() == _cdata)
    check("B4 after the backup nothing is left to do", _day_work() == {"raw": 0, "source": 0})
    check("B4 no .tmp file is left", _tmp_files(_bk) == [])
    check("B5 the log reports what was done (one line per part with work, one for the counter file)",
          sum(1 for lv, m in _calls if lv == "info" and m.startswith("  backup_personal: ")) >= 3)

    # -- the store is read, never written ---------------------------------------------------------
    check("B6 the Personal store is untouched by the backup (no file added, none changed)",
          sorted(_tree(cfg.PERSONAL_DIR)) == sorted(
              ["raw", "source", "personal_empty_answers.json",
               "raw/garmin_personal_2024-08-01.json", "raw/garmin_personal_2024-08-02.json",
               f"raw/garmin_personal_{_CUR}-01.json", "source/garmin_personal_source_2024-08-01.json",
               f"source/garmin_personal_source_{_CUR}-01.json"]))
    check("B6 nothing was written outside backup/personal (the folder of the test holds only the store and the backup)",
          sorted(p.name for p in (cfg.PERSONAL_DIR.parent).iterdir()) == ["backup", "personal"]
          and sorted(p.name for p in (cfg.PERSONAL_BACKUP_DIR.parent).iterdir()) == ["personal"])

    # -- a second run changes nothing -----------------------------------------------------------
    _before = _tree(_bk)
    _mt = _counter_copy().stat().st_mtime_ns
    _calls.clear()
    _r2 = bp.backup_all()
    check("B7 a second run: ok, nothing copied or refreshed, the counter copy is present",
          _r2["ok"] is True and (_r2["raw"]["copied"], _r2["raw"]["refreshed"]) == (0, 0)
          and (_r2["source"]["copied"], _r2["source"]["refreshed"]) == (0, 0)
          and _r2["counter"]["present"] == 1 and _r2["counter"]["copied"] == 0)
    check("B7 a second run: the backup folder is byte-identical and the counter copy was not rewritten",
          _tree(_bk) == _before and _counter_copy().stat().st_mtime_ns == _mt)
    check("B7 a second run: nothing to report at info level", not [m for lv, m in _calls if lv == "info"])

    # -- a day file that changed ----------------------------------------------------------------
    _put_day("raw", "2024-08-02", "r-changed")
    check("B8 a changed day file is counted as work", _day_work()["raw"] == 1)
    _r3 = bp.backup_all()
    check("B8 backup_all refreshes exactly that file",
          _r3["raw"]["refreshed"] == 1 and _r3["raw"]["copied"] == 0 and _r3["ok"] is True)
    _ze = _zip_entries(_bk / "raw" / "personal_raw_backup_2024-08.zip")
    check("B8 the ZIP entry holds the new version, the other entry is untouched",
          json.loads(_ze["garmin_personal_2024-08-02.json"])["v"] == "r-changed"
          and json.loads(_ze["garmin_personal_2024-08-01.json"])["v"] == "r")
    check("B8 afterwards nothing is needed", _day_work()["raw"] == 0)

    # -- the counter file changed ---------------------------------------------------------------
    _cdata2 = _put_counter({"schema_version": 1, "days": {"2024-08-01": {"empty_answers": 3}, "2024-08-02": {"empty_answers": 1}}})
    _r4 = bp.backup_all()
    check("B9 a changed counter file replaces the copy (copied 1)",
          _r4["counter"]["copied"] == 1 and _counter_copy().read_bytes() == _cdata2 and _r4["ok"] is True)
    check("B9 no .tmp file is left next to the copy", _tmp_files(_bk) == [])

    # -- a new day arrives later ----------------------------------------------------------------
    _put_day("source", "2024-08-02", "s2")
    _r5 = bp.backup_all()
    check("B10 a new day file is copied, the others are not touched",
          _r5["source"]["copied"] == 1 and _r5["source"]["refreshed"] == 0 and _r5["raw"]["copied"] == 0)
    check("B10 the ZIP of that month now holds both source days",
          _zip_names(_bk / "source" / "personal_source_backup_2024-08.zip")
          == ["garmin_personal_source_2024-08-01.json", "garmin_personal_source_2024-08-02.json"])


# ══════════════════════════════════════════════════════════════════════════════
section("C. garmin_backup_personal — the counter file, damaged files, failures, stop")
# ══════════════════════════════════════════════════════════════════════════════

with _env("counter_damaged"), _logged() as _calls:
    _good = _put_counter(_COUNTER_OK)
    bp.backup_all()
    _put_counter(b"{not json")
    _r = bp.backup_all()
    check("C1 a damaged counter file: damaged 1, not copied, backup_all not ok",
          _r["counter"]["damaged"] == 1 and _r["counter"]["copied"] == 0 and _r["ok"] is False)
    check("C1 the good copy stays as it was", _counter_copy().read_bytes() == _good)
    check("C1 the damage is reported as an error line", any(lv == "error" and "counter file is not valid" in m for lv, m in _calls))

for _name, _bad in (
        ("a JSON list", b"[1, 2]"),
        ("a JSON object without schema_version", json.dumps({"days": {}}).encode()),
        ("schema_version true", json.dumps({"schema_version": True, "days": {}}).encode()),
        ("schema_version as text", json.dumps({"schema_version": "1", "days": {}}).encode()),
        ("schema_version as a float", json.dumps({"schema_version": 1.0, "days": {}}).encode()),
        ("schema_version null", json.dumps({"schema_version": None}).encode()),
        ("an empty file", b""),
        ("bytes that are no UTF-8", b"\xff\xfe\x00{")):
    with _env("counter_bad"), _logged():
        _put_counter(_bad)
        _r = bp.backup_counter()
        check(f"C2 {_name}: damaged 1, nothing written (no copy, no folder)",
              _r["damaged"] == 1 and _r["copied"] == 0 and not _counter_copy().exists() and not cfg.PERSONAL_BACKUP_DIR.exists())

for _name, _ok_doc in (
        ("a newer schema version", {"schema_version": 99, "days": {"x": 1}, "future": [1, 2]}),
        ("schema version 0", {"schema_version": 0, "days": {}}),
        ("a negative schema version", {"schema_version": -3})):
    with _env("counter_ok"), _logged():
        _raw = _put_counter(_ok_doc)
        _r = bp.backup_counter()
        check(f"C3 {_name}: a valid file, copied byte for byte",
              _r["copied"] == 1 and _r["damaged"] == 0 and _counter_copy().read_bytes() == _raw)

with _env("counter_missing"), _logged() as _calls:
    cfg.PERSONAL_DIR.mkdir(parents=True)
    _r = bp.backup_counter()
    check("C4 no counter file: all zero and no message",
          _r == {"copied": 0, "present": 0, "failed": 0, "damaged": 0, "stopped": False} and not _calls)
    check("C4 no counter file: nothing is created", not cfg.PERSONAL_BACKUP_DIR.exists())

_rb_orig = Path.read_bytes


def _failing_read(parent_attr):
    def f(self):
        if self.name == cfg.PERSONAL_EMPTY_FILE_NAME and self.parent == getattr(cfg, parent_attr):
            raise PermissionError("locked")
        return _rb_orig(self)
    return f


with _env("counter_unreadable"), _logged() as _calls:
    _put_counter(_COUNTER_OK)
    with patch.object(Path, "read_bytes", _failing_read("PERSONAL_DIR")):
        _r = bp.backup_all()
    check("C5 a counter file that cannot be read: failed 1, no copy written, not ok, no exception",
          _r["counter"]["failed"] == 1 and _r["counter"]["copied"] == 0 and _r["ok"] is False and not _counter_copy().exists())
    check("C5 the failure is an error line with the exception type", any(lv == "error" and "PermissionError" in m for lv, m in _calls))

with _env("copy_unreadable"), _logged() as _calls:
    _put_counter(_COUNTER_OK)
    cfg.PERSONAL_BACKUP_DIR.mkdir(parents=True)
    _counter_copy().write_bytes(b"old copy")
    with patch.object(Path, "read_bytes", _failing_read("PERSONAL_BACKUP_DIR")):
        _r = bp.backup_counter()
    check("C6 a copy that cannot be read is written anew from the valid file",
          _r["copied"] == 1 and _r["failed"] == 0 and _counter_copy().read_bytes() == json.dumps(_COUNTER_OK).encode())
    check("C6 ... with a warning", any(lv == "warning" and "written anew" in m for lv, m in _calls))

with _env("write_fails"), _logged():
    _put_counter(_COUNTER_OK)
    cfg.PERSONAL_BACKUP_DIR.mkdir(parents=True)
    _counter_copy().write_bytes(b"old copy")
    with patch.object(bp.aio, "write_atomic", side_effect=OSError("disk full")):
        _r = bp.backup_all()
    check("C7 a write error: failed 1, not ok, no exception, the old copy is untouched",
          _r["counter"]["failed"] == 1 and _r["ok"] is False and _counter_copy().read_bytes() == b"old copy")

# -- stop ---------------------------------------------------------------------------------------
with _env("stop_work"), _logged():
    _put_day("raw", "2024-08-01")
    _put_counter(_COUNTER_OK)
    _stop, _asked = _counting(True)
    _r = bp.backup_all(should_stop=_stop)
    check("C8 a stop before a part with work: stopped, asked once, later parts not started, nothing written",
          _r["stopped"] is True and len(_asked) == 1 and "counter" not in _r and not cfg.PERSONAL_BACKUP_DIR.exists())
    check("C8 a stop is no failure", _r["ok"] is True)

with _env("stop_counter"), _logged():
    _put_counter(_COUNTER_OK)
    _stop, _asked = _counting(True)
    _r = bp.backup_all(should_stop=_stop)
    check("C9 a stop asked only before the counter copy (the day parts had no work): asked once, copy not written",
          _r["stopped"] is True and len(_asked) == 1 and _r["counter"]["stopped"] is True
          and _r["counter"]["copied"] == 0 and not _counter_copy().exists() and _r["ok"] is True)

with _env("stop_complete"), _logged():
    _put_day("raw", "2024-08-01")
    _put_day("source", "2024-08-01")
    _put_counter(_COUNTER_OK)
    bp.backup_all()
    _stop, _asked = _counting(True)
    _r = bp.backup_all(should_stop=_stop)
    check("C10 with a complete backup the stop request is never asked", len(_asked) == 0 and _r["stopped"] is False and _r["ok"] is True)

# -- foreign names, damaged ZIP, failing parts ----------------------------------------------------
with _env("foreign"), _logged():
    _put_day("raw", "2024-08-01", "r")
    for _n in ("garmin_personal_source_2024-08-01.json", "garmin_personal_notes.json", "garmin_personal_2024-8-1.json",
               "garmin_personal_2024-08-03.json.tmp", "other.json"):
        (cfg.PERSONAL_RAW_DIR / _n).write_text(_doc("2024-08-01"), encoding="utf-8")
    _r = bp.backup_all()
    check("C11 only the date-named day file is backed up; a stray name of the other kind or a .tmp is not",
          _r["raw"]["copied"] == 1 and _r["raw"]["failed"] == 0
          and _zip_names(cfg.PERSONAL_RAW_BACKUP_DIR / "personal_raw_backup_2024-08.zip") == ["garmin_personal_2024-08-01.json"])
    check("C11 no month folder or file with a stray name was made",
          sorted(p.name for p in cfg.PERSONAL_RAW_BACKUP_DIR.iterdir()) == ["personal_raw_backup_2024-08.zip"])

with _env("failed_count"), _logged() as _calls:
    _put_day("raw", "2024-08-01", "r")
    _put_day("source", "2024-08-01", "s")
    (cfg.PERSONAL_RAW_DIR / "garmin_personal_2024-08-02.json").mkdir()      # a folder with the name of a day file
    _r = bp.backup_all()
    check("C11a a day file that cannot be copied is counted as failed and makes backup_all not ok",
          _r["raw"]["failed"] >= 1 and _r["ok"] is False)
    check("C11a the good day file of the same part and the other part are still backed up",
          _r["raw"]["copied"] == 1 and _r["source"]["copied"] == 1 and _r["source"]["failed"] == 0
          and json.loads(bp.read_day_copy("raw", "2024-08-01"))["v"] == "r")
    check("C11a the failure is an error line naming the file", any(lv == "error" and "2024-08-02" in m for lv, m in _calls))

with _env("zip_damaged"), _logged():
    _put_day("raw", "2024-08-01", "r")
    cfg.PERSONAL_RAW_BACKUP_DIR.mkdir(parents=True)
    _zp = cfg.PERSONAL_RAW_BACKUP_DIR / "personal_raw_backup_2024-08.zip"
    _zp.write_bytes(b"this is no zip")
    _r = bp.backup_all()
    check("C12 a damaged monthly ZIP is not touched, no exception", _zp.read_bytes() == b"this is no zip")
    check("C12 the day is still kept (month folder as the fallback) and readable from the backup",
          bp.read_day_copy("raw", "2024-08-01") is not None
          and json.loads(bp.read_day_copy("raw", "2024-08-01"))["v"] == "r")

with _env("part_raises"), _logged() as _calls:
    _put_day("source", "2024-08-01", "s")
    _real = common.check_backfill_needed

    def _boom(kind):
        if kind.area == "personal-raw":
            raise RuntimeError("boom")
        return _real(kind)
    with patch.object(common, "check_backfill_needed", _boom):
        _r = bp.backup_all()
    check("C13 a part that raises: its entry is an error text, not ok, the next part still runs",
          "boom" in _r["raw"]["error"] and _r["ok"] is False and _r["source"]["copied"] == 1)
    check("C13 ... and the error is logged", any(lv == "error" and "RuntimeError" in m for lv, m in _calls))

with _env("paths_raise"), _logged():
    with patch.object(bp, "_cfg", side_effect=RuntimeError("no config")):
        _r = bp.backup_all()
        _rc = bp.backup_counter()
    check("C14 paths that cannot be read: backup_all answers with errors and ok False, never raises",
          _r["ok"] is False and "no config" in _r["raw"]["error"] and "no config" in _r["source"]["error"])
    check("C14 the counter part on its own: failed 1, never raises", _rc["failed"] == 1)


# ══════════════════════════════════════════════════════════════════════════════
section("D. garmin_backup_personal — reading from the backup")
# ══════════════════════════════════════════════════════════════════════════════

with _env("read"), _logged() as _calls:
    _put_day("raw", "2024-08-01", "r-old")
    _put_day("raw", f"{_CUR}-01", "r-cur")
    _put_day("source", "2024-08-01", "s-old")
    _cd = _put_counter(_COUNTER_OK)
    bp.backup_all()
    check("D1 a day of a completed month is read from its ZIP, a day of the open month from the month folder",
          json.loads(bp.read_day_copy("raw", "2024-08-01"))["v"] == "r-old"
          and json.loads(bp.read_day_copy("raw", f"{_CUR}-01"))["v"] == "r-cur")
    check("D2 raw and source stay apart: the same day answers with the content of its own kind",
          json.loads(bp.read_day_copy("source", "2024-08-01"))["v"] == "s-old")
    check("D2 a day that was never backed up is None", bp.read_day_copy("raw", "2024-08-02") is None
          and bp.read_day_copy("source", f"{_CUR}-01") is None)
    check("D3 read_counter_copy returns the bytes of the copy", bp.read_counter_copy() == _cd)
    # the point of a backup: the file is gone from the store, the copy is still there
    (cfg.PERSONAL_RAW_DIR / "garmin_personal_2024-08-01.json").unlink()
    _counter_file().unlink()
    check("D4 after the store lost the files, the copies are still readable",
          json.loads(bp.read_day_copy("raw", "2024-08-01"))["v"] == "r-old" and bp.read_counter_copy() == _cd)
    _calls.clear()
    with patch.object(Path, "read_bytes", _failing_read("PERSONAL_BACKUP_DIR")):
        _none = bp.read_counter_copy()
    check("D5 a counter copy that cannot be read is None with a warning, no exception",
          _none is None and any(lv == "warning" for lv, _m in _calls))
    _counter_copy().unlink()
    check("D5 a missing counter copy is None", bp.read_counter_copy() is None)


# ══════════════════════════════════════════════════════════════════════════════
section("E. garmin_backup_personal — guards: sole owner, no key, registration")
# ══════════════════════════════════════════════════════════════════════════════

_mod_text = (_SRC / "garmin" / "garmin_backup_personal.py").read_text(encoding="utf-8")
_tree_ast = ast.parse(_mod_text)
_code_only = "".join(_mod_text.split('"""')[::2])
check("E1 the module never names the log folder, a key store or a key",
      not re.search(r"\bLOG_DIR\b", _code_only) and "personal_key" not in _code_only and "load_key" not in _code_only
      and "store_key" not in _code_only)
check("E1 the module has no os.replace of its own (the counter copy goes through atomic_io, the ZIPs through the common module)",
      "os.replace" not in _code_only and "os.rename" not in _code_only)
check("E1 the module never deletes or writes a file itself (no unlink, rmtree, write_text, write_bytes, open for writing)",
      not re.search(r"\.unlink\(|rmtree|\.write_text\(|\.write_bytes\(|\bopen\(", _code_only))
_imports = set()
for _n in ast.walk(_tree_ast):
    if isinstance(_n, ast.Import):
        _imports.update(a.name.split(".")[0] for a in _n.names)
    elif isinstance(_n, ast.ImportFrom) and _n.module:
        _imports.add(_n.module.split(".")[0])
check("E2 imports: only the standard library, atomic_io, garmin_backup_common and (lazily) garmin_config",
      _imports <= {"json", "logging", "re", "dataclasses", "atomic_io", "garmin_backup_common", "garmin_config"})

check("E3 the backup paths of garmin_config: backup/personal with raw and source below it",
      cfg.PERSONAL_BACKUP_DIR == cfg.BACKUP_DIR / "personal"
      and cfg.PERSONAL_RAW_BACKUP_DIR == cfg.PERSONAL_BACKUP_DIR / "raw"
      and cfg.PERSONAL_SOURCE_BACKUP_DIR == cfg.PERSONAL_BACKUP_DIR / "source")
check("E3 the backup of the Personal store does not lie inside the store (the mirror of the store would pack it)",
      cfg.PERSONAL_DIR not in cfg.PERSONAL_BACKUP_DIR.parents and cfg.PERSONAL_BACKUP_DIR not in cfg.PERSONAL_DIR.parents)

_manifest = (_SRC / "compiler" / "build_manifest.py").read_text(encoding="utf-8")
check("E4 the module is in the build manifest (module list and contract list)",
      _manifest.count('"garmin/garmin_backup_personal.py"') == 2
      and all(f'"def {n}"' in _manifest for n in ("backup_all", "backup_counter", "day_kinds", "read_day_copy", "read_counter_copy")))
check("E4 the test file is in conftest and in run_tests.ps1",
      '"test_backup_personal.py"' in (_SRC / "tests" / "conftest.py").read_text(encoding="utf-8")
      and "tests/test_backup_personal.py" in (_SRC / "run_tests.ps1").read_text(encoding="utf-8"))

# ════════════════════════════════════════════════════════
#  F. Round trip: backup, loss, restore through the writer (P4b)
# ════════════════════════════════════════════════════════
section("F round trip: the backup copy is taken back by the writer, byte for byte")
with _env("roundtrip"):
    _old, _cur_day = "2024-06-10", f"{_CUR}-01"
    for _d in (_old, _cur_day):
        pw.write_day(_d, {"sleep_day": {"a": [1, 2, 3]}}, {"date": _d, "user_summary": {"totalSteps": 4321}}, fetched_at="2026-01-02T03:04:05")
    pw.record_empty_answer("2024-06-11")
    _res = bp.backup_all()
    _originals = {p: p.read_bytes() for p in sorted(cfg.PERSONAL_DIR.rglob("*")) if p.is_file()}
    check("F1 the store has 2 raw files, 2 source files and the counter file, and the backup is ok",
          _res["ok"] is True and len(_originals) == 5)
    for _p in _originals:
        _p.unlink()
    check("F2 the store is empty after the loss", pw.list_days() == [] and pw.list_source_days() == [] and pw.load_empty_answers() == {})
    _results = {}
    for _d in (_old, _cur_day):
        for _which in ("source", "raw"):
            _data = bp.read_day_copy(_which, _d)
            _results[(_which, _d)] = pw.import_day_file(_which, _d, _data)
    check("F3 source and raw of an old month (a ZIP) and of the current month (a folder) are written back",
          all(_r == pw.WRITTEN for _r in _results.values()) and len(_results) == 4)
    _ctr = pw.import_empty_answers(bp.read_counter_copy())
    check("F4 the counter file is written back", _ctr == pw.WRITTEN and pw.load_empty_answers() == {"2024-06-11": {"empty_answers": 1}})
    check("F5 every file of the store is byte-equal to the original (fetched_at and the head included)",
          {p: p.read_bytes() for p in sorted(cfg.PERSONAL_DIR.rglob("*")) if p.is_file()} == _originals)
    check("F6 a second restore of everything is unchanged and writes nothing",
          all(pw.import_day_file(_w, _d, bp.read_day_copy(_w, _d)) == pw.UNCHANGED for _d in (_old, _cur_day) for _w in ("source", "raw"))
          and pw.import_empty_answers(bp.read_counter_copy()) == pw.UNCHANGED)
    check("F7 the names of the files in the store are the ones the container description knows",
          sorted(pw.describe_container_path("garmin_data/personal/" + p.relative_to(cfg.PERSONAL_DIR).as_posix()) or ()
                 for p in _originals) == sorted([("raw", _old), ("raw", _cur_day), ("source", _old), ("source", _cur_day), ("counter",)]))

summary()
