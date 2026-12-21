#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_container_mirror.py — garmin_container, garmin_mirror

Run from the project folder:
    python tests/test_container_mirror.py

Part of the per-module split of the former test_local.py (v1.7.4.0.2);
shared setup and helpers live in gla_testenv.py.
"""

import importlib
import json
import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from gla_testenv import _TMPDIR  # sets up the environment; must precede garmin_* imports

# Section C registers a stub 'garmin_normalizer' with setdefault(); import the real one
# first so the stub never replaces it (the old single file had already loaded it).
import garmin_normalizer  # noqa: F401
from support import check, section, summary

# ══════════════════════════════════════════════════════════════════════════════
#  4g. garmin_container, garmin_mirror — failure paths and hand-built containers
#      (v1.7.4.0.2). Containers are built from hand-made sections so single
#      parts (missing section, bad bytes, tampering) can be broken on purpose.
# ══════════════════════════════════════════════════════════════════════════════
section("4g. garmin_container, garmin_mirror — failure paths, crafted containers")
import struct as _struct
import types as _types4
import garmin_container as _gc4
import garmin_mirror as _mir4

# lock() imports version.APP_VERSION, which is not on the test path. Section C
# below registers its own stub with setdefault() and later changes that very
# object, so this block removes its temporary stub again at the end.
_ver4_added = "version" not in sys.modules
if _ver4_added:
    _ver4 = _types4.ModuleType("version")
    _ver4.APP_VERSION = "test"
    sys.modules["version"] = _ver4

_M4 = _TMPDIR / "mir4g"
shutil.rmtree(_M4, ignore_errors=True)
_M4.mkdir()
_M4_EMPTY_SRC = _M4 / "empty_src"
_M4_EMPTY_SRC.mkdir()


def _craft_container(path, sections, password="pw"):
    """Pack hand-made {section: {relative path: bytes}} into a real container."""
    def _fake_collect(_src):
        data = {s: {} for s in _gc4._SECTIONS}
        data.update(sections)
        data["_errors"] = 0
        return data
    with patch.object(_gc4, "_collect_sections", _fake_collect):
        return _gc4.lock(_M4_EMPTY_SRC, path, password)


def _flip_byte(src, dst, index):
    """Copy a container and flip all bits of one byte (index < 0 counts from the end)."""
    data = bytearray(Path(src).read_bytes())
    data[index] ^= 0xFF
    Path(dst).write_bytes(bytes(data))


_QL4 = json.dumps({"days": [{"date": "2024-01-01", "quality": "high"}]}).encode("utf-8")
_RAW_A = "garmin_data/raw/garmin_raw_2024-01-01.json"
_RAW_BIN = "garmin_data/raw/binary.bin"
_CTX_A = "context_data/weather/raw/2024-01-01.json"
_good4 = _M4 / "good.gla"
_r = _craft_container(_good4, {
    "quality_log": {"garmin_data/log/quality_log.json": _QL4,
                    "garmin_data/log/device_table.json": b"[]"},
    "raw":         {_RAW_A: b'{"a": 1}', _RAW_BIN: b"\x00\xff\x10"},
    "context":     {_CTX_A: b'{"t": 5}'},
})
check("setup: hand-built container is created and recognised",
      _r["ok"] == True and _gc4.is_container(_good4))

# -- lock: failure paths ---------------------------------------------------------
_r = _gc4.lock(_M4 / "does_not_exist", _M4 / "none.gla", "pw")
check("lock: missing source folder -> ok False, one error, no container",
      _r["ok"] == False and _r["errors"] == 1 and not (_M4 / "none.gla").exists())
(_M4 / "a_file").write_text("not a folder", encoding="utf-8")
_r = _gc4.lock(_M4 / "a_file", _M4 / "none.gla", "pw")
check("lock: source is a file, not a folder -> ok False",
      _r["ok"] == False and _r["errors"] == 1)

with patch("os.replace", side_effect=OSError("locked")):
    _r = _gc4.lock(_M4_EMPTY_SRC, _M4 / "swapfail.gla", "pw")
check("lock: failing swap -> ok False, nothing packed, no container, no .tmp left",
      _r["ok"] == False and _r["files_packed"] == 0
      and not (_M4 / "swapfail.gla").exists() and list(_M4.glob("*.tmp")) == [])
with patch("os.replace", side_effect=OSError("locked")), \
     patch.object(Path, "unlink", side_effect=OSError("also locked")):
    _r = _gc4.lock(_M4_EMPTY_SRC, _M4 / "swapfail2.gla", "pw")
check("lock: failing swap and failing cleanup -> no crash, ok False", _r["ok"] == False)
for _t in _M4.glob("*.tmp"):
    _t.unlink()

# -- lock: written through atomic_io (Block 8 (a), step 2) -------------------------------
# fsync and the retry are counted: a forgotten parameter would lose them without any other check noticing.
import ast as _ast4
import os as _os4
import atomic_io as _aio4

_real_fsync4, _real_replace4 = _os4.fsync, _os4.replace


def _fsync_spy4(calls, fail=False):
    def spy(fd):
        calls.append(fd)
        if fail:
            raise OSError("not supported")
        return _real_fsync4(fd)
    return spy


def _tmps4():
    return sorted(p.name for p in _M4.glob("*.tmp"))


_fs4 = []
with patch.object(_aio4.os, "fsync", _fsync_spy4(_fs4)):
    _r = _gc4.lock(_M4_EMPTY_SRC, _M4 / "fsync1.gla", "pw")
check("lock: the container is fsynced once", _r["ok"] is True and len(_fs4) == 1 and _gc4.is_container(_M4 / "fsync1.gla"))
_fs4 = []
with patch.object(_aio4.os, "fsync", _fsync_spy4(_fs4, fail=True)):
    _r = _gc4.lock(_M4_EMPTY_SRC, _M4 / "fsync2.gla", "pw")
check("lock: an error of fsync fails the mirror (strict, as before): exact failure result, no container, no .tmp",
      _r == {"files_packed": 0, "errors": 1, "ok": False} and len(_fs4) == 1
      and not (_M4 / "fsync2.gla").exists() and _tmps4() == [])

_calls4 = {"n": 0}


def _flaky_replace4(src, dst):
    _calls4["n"] += 1
    if _calls4["n"] <= 2:
        raise PermissionError("locked for a moment")
    return _real_replace4(src, dst)


_sleeps4 = []
with patch.object(_aio4.os, "replace", _flaky_replace4), patch.object(_aio4.time, "sleep", _sleeps4.append):
    _r = _gc4.lock(_M4_EMPTY_SRC, _M4 / "retry1.gla", "pw")
check("lock: a container locked for a moment is tried again and then written (2 locked, 1 free)",
      _r["ok"] is True and _calls4["n"] == 3 and [round(p, 3) for p in _sleeps4] == [0.1, 0.2]
      and _gc4.is_container(_M4 / "retry1.gla") and _tmps4() == [])
_calls4["n"] = -100
_sleeps4.clear()
with patch.object(_aio4.os, "replace", _flaky_replace4), patch.object(_aio4.time, "sleep", _sleeps4.append):
    _r = _gc4.lock(_M4_EMPTY_SRC, _M4 / "retry2.gla", "pw")
check("lock: a container that stays locked: exact failure result after five tries, no container, no .tmp",
      _r == {"files_packed": 0, "errors": 1, "ok": False} and _calls4["n"] == -95 and len(_sleeps4) == 4
      and not (_M4 / "retry2.gla").exists() and _tmps4() == [])

_names4 = []


def _spy_replace4(src, dst):
    _names4.append((Path(src).name, Path(dst).name))
    return _real_replace4(src, dst)


with patch.object(_aio4.os, "replace", _spy_replace4):
    _gc4.lock(_M4_EMPTY_SRC, _M4 / "tmpname.gla", "pw")
check("lock: the temporary file is <name>.gla.tmp, as before", _names4 == [("tmpname.gla.tmp", "tmpname.gla")])
_names4.clear()
with patch.object(_aio4.os, "replace", _spy_replace4):
    _gc4.lock(_M4_EMPTY_SRC, _M4 / "tmpname2.bin", "pw")
check("lock: a target that does not end in .gla still gets <stem>.gla.tmp (with_suffix, not the target name plus .tmp)",
      _names4 == [("tmpname2.gla.tmp", "tmpname2.bin")])

# a container that is there stays exactly as it was when the new one cannot be written
_keep4 = _M4 / "keep.gla"
shutil.copyfile(_good4, _keep4)
_kept_bytes4 = _keep4.read_bytes()
_one4 = {"raw": {"garmin_data/raw/a.json": b"1"}}
with patch.object(_gc4, "_collect_sections", lambda _s: dict(_one4)), \
        patch.object(_gc4, "_encrypt_section", lambda files, key: "not bytes"):
    _r = _gc4.lock(_M4_EMPTY_SRC, _keep4, "pw")
check("lock: the file stops in the middle of the writing: failure result, the container that was there is byte for byte "
      "the same, no .tmp", _r == {"files_packed": 0, "errors": 1, "ok": False}
      and _keep4.read_bytes() == _kept_bytes4 and _tmps4() == [])
with patch.object(_aio4.os, "replace", side_effect=OSError("locked")):
    _r = _gc4.lock(_M4_EMPTY_SRC, _keep4, "pw")
check("lock: the swap fails: failure result, the container that was there is byte for byte the same and opens, no .tmp",
      _r == {"files_packed": 0, "errors": 1, "ok": False} and _keep4.read_bytes() == _kept_bytes4
      and _gc4.unlock_meta(_keep4, "pw")["ok"] is True and _tmps4() == [])
_own4 = [(_n.value.id, _n.attr) for _n in _ast4.walk(_ast4.parse(Path(_gc4.__file__).read_text(encoding="utf-8")))
         if isinstance(_n, _ast4.Attribute) and isinstance(_n.value, _ast4.Name) and _n.value.id == "os"
         and _n.attr in ("replace", "fsync", "rename")]
check("garmin_container has no os.replace / os.fsync / os.rename of its own (the write goes through atomic_io)", _own4 == [])

# -- unlock_meta: hand-built broken containers ------------------------------------
_c = _M4 / "no_ql.gla"
_craft_container(_c, {"raw": {_RAW_A: b"{}"}})
_u = _gc4.unlock_meta(_c, "pw")
check("unlock_meta: container without a quality_log section -> error says so",
      _u["ok"] == False and "quality_log section missing" in _u["error"])

_c = _M4 / "ql_missing_file.gla"
_craft_container(_c, {"quality_log": {"garmin_data/log/device_table.json": b"[]"}})
_u = _gc4.unlock_meta(_c, "pw")
check("unlock_meta: quality_log section without quality_log.json -> error says so",
      _u["ok"] == False and "not found in section" in _u["error"])

_c = _M4 / "ql_bad_json.gla"
_craft_container(_c, {"quality_log": {"garmin_data/log/quality_log.json": b"{not json"}})
_u = _gc4.unlock_meta(_c, "pw")
check("unlock_meta: quality_log.json that is not JSON -> parse error",
      _u["ok"] == False and "JSON parse failed" in _u["error"])

_magic, _salt, _master, _hdr, _data_off = _gc4._open_and_verify(_good4, "pw")
_idx = _hdr["section_index"]
_ql_mid = _data_off + _idx["quality_log"]["offset"] + _idx["quality_log"]["length"] // 2
_flip_byte(_good4, _M4 / "ql_tampered.gla", _ql_mid)
_u = _gc4.unlock_meta(_M4 / "ql_tampered.gla", "pw")
check("unlock_meta: tampered quality_log section -> decrypt error, no crash",
      _u["ok"] == False and "decrypt failed" in _u["error"])

_flip_byte(_good4, _M4 / "bad_version.gla", 4)       # format version byte
_u = _gc4.unlock_meta(_M4 / "bad_version.gla", "pw")
check("unlock_meta: unsupported format version -> clear error",
      _u["ok"] == False and "Unsupported container format version" in _u["error"])

_hj = b"{this header is not json"
_salt2 = b"\x01" * 16
_hm = _gc4._authenticate_header(_gc4._derive_master("pw", _salt2), _hj)
(_M4 / "bad_header.gla").write_bytes(
    _gc4._MAGIC + bytes([_gc4._FORMAT_VER]) + _salt2 + _hm
    + _struct.pack(">I", len(_hj)) + _hj)
_u = _gc4.unlock_meta(_M4 / "bad_header.gla", "pw")
check("unlock_meta: valid HMAC but header that is not JSON -> parse error",
      _u["ok"] == False and "Header JSON parse failed" in _u["error"])
check("list_files: header that is not JSON -> [] (no crash)",
      _gc4.list_files(_M4 / "bad_header.gla", "raw") == [])

# -- list_files ---------------------------------------------------------------------
(_M4 / "plain.txt").write_text("hello", encoding="utf-8")
check("list_files: file that is not a container -> []",
      _gc4.list_files(_M4 / "plain.txt", "raw") == [])
check("list_files: missing file -> []",
      _gc4.list_files(_M4 / "missing.gla", "raw") == [])
check("list_files: section that is not in the container -> []",
      _gc4.list_files(_good4, "summary") == [])
check("list_files: lists the stored file names of a section",
      sorted(_gc4.list_files(_good4, "raw")) == sorted([_RAW_A, _RAW_BIN]))

# -- fulfill_order --------------------------------------------------------------------
check("fulfill_order: empty order -> {}", _gc4.fulfill_order(_good4, "pw", {}) == {})
_f = _gc4.fulfill_order(_good4, "pw", {
    "raw": [_RAW_A, _RAW_BIN, "garmin_data/raw/not_there.json"],
    "context": [],
    "unknown_section": ["x"],
})
check("fulfill_order: delivers the requested files, bytes unchanged (incl. binary)",
      _f == {_RAW_A: b'{"a": 1}', _RAW_BIN: b"\x00\xff\x10"})
check("fulfill_order: a file that is not in the section is simply missing from the result",
      "garmin_data/raw/not_there.json" not in _f)
check("fulfill_order: wrong password -> {}", _gc4.fulfill_order(_good4, "wrong", {"raw": [_RAW_A]}) == {})
check("fulfill_order: bad format version -> {}",
      _gc4.fulfill_order(_M4 / "bad_version.gla", "pw", {"raw": [_RAW_A]}) == {})

_raw_mid = _data_off + _idx["raw"]["offset"] + _idx["raw"]["length"] // 2
_flip_byte(_good4, _M4 / "raw_tampered.gla", _raw_mid)
_f = _gc4.fulfill_order(_M4 / "raw_tampered.gla", "pw", {"raw": [_RAW_A], "context": [_CTX_A]})
check("fulfill_order: a tampered section delivers nothing, other sections still arrive",
      _RAW_A not in _f and _f.get(_CTX_A) == b'{"t": 5}')

# -- is_container -----------------------------------------------------------------------
check("is_container: missing file -> False", _gc4.is_container(_M4 / "missing.gla") == False)
check("is_container: a folder -> False", _gc4.is_container(_M4) == False)
check("is_container: plain text file -> False", _gc4.is_container(_M4 / "plain.txt") == False)
check("is_container: genuine container -> True", _gc4.is_container(_good4) == True)
with patch("builtins.open", side_effect=PermissionError("denied")):
    check("is_container: unreadable file -> False, no crash", _gc4.is_container(_good4) == False)

# -- _classify_file and _collect_sections ----------------------------------------------
check("_classify_file: empty path -> None", _gc4._classify_file(()) is None)
check("_classify_file: quality_log and device_table go to quality_log",
      _gc4._classify_file(("garmin_data", "log", "quality_log.json")) == "quality_log"
      and _gc4._classify_file(("garmin_data", "log", "device_table.json")) == "quality_log")
check("_classify_file: other files in the log folder are not packed",
      _gc4._classify_file(("garmin_data", "log", "other.json")) is None)
check("_classify_file: raw, summary, source and context sections",
      _gc4._classify_file(("garmin_data", "raw", "a.json")) == "raw"
      and _gc4._classify_file(("garmin_data", "summary", "a.json")) == "summary"
      and _gc4._classify_file(("garmin_data", "source", "a.json")) == "source"
      and _gc4._classify_file(("context_data", "weather", "raw", "a.json")) == "context")
check("_classify_file: unknown top-level files are not packed",
      _gc4._classify_file(("README.txt",)) is None
      and _gc4._classify_file(("garmin_data", "backup", "x.zip")) is None)

_tree = _M4 / "tree"
for _rel, _txt in {
    "garmin_data/log/quality_log.json": "{}",
    "garmin_data/log/device_table.json": "[]",
    "garmin_data/log/other.json": "not packed",
    "garmin_data/raw/a.json": "raw a",
    "garmin_data/raw/bad.json": "unreadable",
    "garmin_data/raw/__pycache__/junk.json": "excluded folder",
    "garmin_data/summary/s.json": "summary",
    "garmin_data/source/src.json": "source",
    "context_data/weather/raw/c.json": "context",
    "garmin_token/secret.enc": "never packed",
    "README.txt": "not packed",
}.items():
    _p = _tree / _rel
    _p.parent.mkdir(parents=True, exist_ok=True)
    _p.write_text(_txt, encoding="utf-8")
_orig_read_bytes = Path.read_bytes


def _read_bytes_except_bad(self):
    if self.name == "bad.json":
        raise OSError("locked")
    return _orig_read_bytes(self)


with patch.object(Path, "read_bytes", _read_bytes_except_bad):
    _sec = _gc4._collect_sections(_tree)
check("_collect_sections: each file lands in its section with forward-slash keys",
      set(_sec["quality_log"]) == {"garmin_data/log/quality_log.json",
                                   "garmin_data/log/device_table.json"}
      and set(_sec["summary"]) == {"garmin_data/summary/s.json"}
      and set(_sec["source"]) == {"garmin_data/source/src.json"}
      and set(_sec["context"]) == {"context_data/weather/raw/c.json"})
check("_collect_sections: an unreadable file is counted, the others are still packed",
      _sec["_errors"] == 1 and set(_sec["raw"]) == {"garmin_data/raw/a.json"})
_all_keys = [k for s in _gc4._SECTIONS for k in _sec[s]]
check("_collect_sections: excluded folders, token folder and unrelated files are not packed",
      not any("__pycache__" in k or "garmin_token" in k or "README" in k or "other.json" in k
              for k in _all_keys))

# Fixed contract (ROADMAP v1.7.4.3, Fall 3): a leftover .tmp file in raw/ or
# summary/ (left by an aborted writer.write_day()) is never packed into the
# container — a real .json file in the same folder is still packed, to make
# sure the new filter does not reach too wide.
_tree2 = _M4 / "tree_tmp"
(_tree2 / "garmin_data" / "raw").mkdir(parents=True)
(_tree2 / "garmin_data" / "summary").mkdir(parents=True)
(_tree2 / "garmin_data" / "raw" / "garmin_raw_2024-01-01.tmp").write_text("half", encoding="utf-8")
(_tree2 / "garmin_data" / "summary" / "garmin_2024-01-01.tmp").write_text("half", encoding="utf-8")
(_tree2 / "garmin_data" / "raw" / "garmin_raw_2024-01-02.json").write_text("{}", encoding="utf-8")
(_tree2 / "garmin_data" / "summary" / "garmin_2024-01-02.json").write_text("{}", encoding="utf-8")
_sec2 = _gc4._collect_sections(_tree2)
check("container: a stray .tmp in raw/ is not packed into the raw section",
      "garmin_data/raw/garmin_raw_2024-01-01.tmp" not in _sec2["raw"])
check("container: a stray .tmp in summary/ is not packed into the summary section",
      "garmin_data/summary/garmin_2024-01-01.tmp" not in _sec2["summary"])
check("container: a real .json file next to the stray .tmp is still packed (filter is not too wide)",
      "garmin_data/raw/garmin_raw_2024-01-02.json" in _sec2["raw"]
      and "garmin_data/summary/garmin_2024-01-02.json" in _sec2["summary"])

# -- bulk sections (v1.7.6.2): the bulk store goes into two sections of its own --------------------------
_BDAY = "garmin_data/bulk/raw/garmin_bulk_2024-08-01.json"
_BAGG = "garmin_data/bulk/aggregates/garmin_bulk_agg_2024-08-01.json"
_BHASH = "ab" + "0" * 62
_BORIG = f"garmin_data/bulk/source/ab/{_BHASH}.fit"
_BORIG_BYTES = bytes(range(256)) * 3
check("_SECTIONS: the five older sections keep their order, the two bulk sections follow them (the diary comes after, v1.7.8)",
      _gc4._SECTIONS[:5] == ["quality_log", "raw", "summary", "context", "source"]
      and _gc4._SECTIONS[5:7] == ["bulk", "bulk_source"])
check("_classify_file: bulk/raw and bulk/aggregates go to bulk, bulk/source goes to bulk_source",
      _gc4._classify_file(tuple(_BDAY.split("/"))) == "bulk"
      and _gc4._classify_file(tuple(_BAGG.split("/"))) == "bulk"
      and _gc4._classify_file(tuple(_BORIG.split("/"))) == "bulk_source")
check("_classify_file: raw/ and source/ stay in their own sections, the bulk store is not taken for them",
      _gc4._classify_file(("garmin_data", "raw", "a.json")) == "raw"
      and _gc4._classify_file(("garmin_data", "source", "a.json")) == "source"
      and _gc4._classify_file(("garmin_data", "bulk", "raw", "a.json")) != "raw"
      and _gc4._classify_file(("garmin_data", "bulk", "source", "ab", "a.fit")) != "source")
check("_classify_file: a file directly in bulk/, an unknown bulk folder, bulk itself and any .tmp are not packed",
      _gc4._classify_file(("garmin_data", "bulk")) is None
      and _gc4._classify_file(("garmin_data", "bulk", "notes.txt")) is None
      and _gc4._classify_file(("garmin_data", "bulk", "other", "a.json")) is None
      and _gc4._classify_file(("garmin_data", "bulk", "raw", "garmin_bulk_2024-08-01.json.tmp")) is None
      and _gc4._classify_file(("garmin_data", "bulk", "source", "ab", f"{_BHASH}.fit.tmp")) is None)
check("_classify_file: a folder called bulk elsewhere is not the bulk store",
      _gc4._classify_file(("context_data", "bulk", "raw", "a.json")) != "bulk"
      and _gc4._classify_file(("bulk", "raw", "a.json")) is None)
check("_classify_file: the backups (garmin_data/backup/...), also the backup of the bulk store, are never packed",
      _gc4._classify_file(("garmin_data", "backup", "raw", "raw_backup_2024-08.zip")) is None
      and _gc4._classify_file(("garmin_data", "backup", "source", "source_backup_2024-08.zip")) is None
      and _gc4._classify_file(("garmin_data", "backup", "bulk", "raw", "bulk_raw_backup_2024-08.zip")) is None
      and _gc4._classify_file(("garmin_data", "backup", "bulk", "source", "ab.zip")) is None
      and _gc4._classify_file(("garmin_data", "live", "raw", "live.json")) is None)

_tree3 = _M4 / "tree_bulk"
for _rel, _data in {
    "garmin_data/log/quality_log.json": b"{}",
    "garmin_data/raw/garmin_raw_2024-08-01.json": b'{"date": "2024-08-01"}',
    _BDAY: b'{"date": "2024-08-01", "sections": {}}',
    _BAGG: b'{"date": "2024-08-01", "aggregates": {"x": 1}}',
    _BORIG: _BORIG_BYTES,
    f"garmin_data/bulk/source/ab/{_BHASH}.fit.tmp": b"half written",
    "garmin_data/bulk/notes.txt": b"not packed",
}.items():
    _p = _tree3 / _rel
    _p.parent.mkdir(parents=True, exist_ok=True)
    _p.write_bytes(_data)
_sec3 = _gc4._collect_sections(_tree3)
check("_collect_sections: the bulk files land in bulk and bulk_source with forward-slash keys, .tmp and stray files are left out",
      set(_sec3["bulk"]) == {_BDAY, _BAGG} and set(_sec3["bulk_source"]) == {_BORIG}
      and set(_sec3["raw"]) == {"garmin_data/raw/garmin_raw_2024-08-01.json"} and _sec3["_errors"] == 0)

_cb = _M4 / "bulk.gla"
_r = _gc4.lock(_tree3, _cb, "pw")
check("lock: a store with bulk files -> ok, quality log, raw, two bulk files and one original are packed",
      _r["ok"] is True and _r["errors"] == 0 and _r["files_packed"] == 5)
check("list_files: the header names the files of the two new sections (no password needed)",
      sorted(_gc4.list_files(_cb, "bulk")) == sorted([_BDAY, _BAGG])
      and _gc4.list_files(_cb, "bulk_source") == [_BORIG])
_got = _gc4.fulfill_order(_cb, "pw", {"bulk": [_BDAY, _BAGG], "bulk_source": [_BORIG]})
check("fulfill_order: the bulk files come back byte for byte, the binary original too",
      _got.get(_BDAY) == b'{"date": "2024-08-01", "sections": {}}' and _got.get(_BAGG) == b'{"date": "2024-08-01", "aggregates": {"x": 1}}'
      and _got.get(_BORIG) == _BORIG_BYTES and len(_got) == 3)
_got = _gc4.fulfill_order(_cb, "pw", {"bulk": [_BDAY]})
check("fulfill_order: a request for one section delivers only that section's files",
      list(_got) == [_BDAY])
check("unlock_meta: a container with bulk sections still opens as before",
      _gc4.unlock_meta(_cb, "pw")["ok"] is True)
check("lock: a store without a bulk folder produces a container without the two sections",
      _gc4.lock(_tree, _M4 / "nobulk.gla", "pw")["ok"] is True
      and _gc4.list_files(_M4 / "nobulk.gla", "bulk") == [] and _gc4.list_files(_M4 / "nobulk.gla", "bulk_source") == [])

# a container made before v1.7.6.2 (hand-built here without the two sections) stays readable
check("old container: list_files answers [] for the two new sections",
      _gc4.list_files(_good4, "bulk") == [] and _gc4.list_files(_good4, "bulk_source") == [])
_got = _gc4.fulfill_order(_good4, "pw", {"bulk": [_BDAY], "bulk_source": [_BORIG], "raw": [_RAW_A]})
check("old container: an order that names the new sections skips them and still delivers the older ones",
      _got == {_RAW_A: b'{"a": 1}'})
check("old container: unlock_meta and the older sections work as before",
      _gc4.unlock_meta(_good4, "pw")["ok"] is True)

# -- diary section (v1.7.8): the diary goes into a section of its own -------------------------------------
_DDAY = "diary_data/days/diary_2026-03-01.json"
_DFIELDS = "diary_data/fields.json"
check("_SECTIONS: the older sections keep their order, the diary comes after them (the two Personal sections follow it, v1.7.9.5; the format version stays 0x01)",
      _gc4._SECTIONS[:5] == ["quality_log", "raw", "summary", "context", "source"]
      and _gc4._SECTIONS[5:7] == ["bulk", "bulk_source"] and _gc4._SECTIONS[7:8] == ["diary"]
      and _gc4._SECTIONS[8:] == ["personal", "personal_source"]
      and len(_gc4._SECTIONS) == 10 and _gc4._FORMAT_VER == 0x01)
check("_classify_file: the field list and a day file go to diary",
      _gc4._classify_file(tuple(_DFIELDS.split("/"))) == "diary" and _gc4._classify_file(tuple(_DDAY.split("/"))) == "diary")
check("_classify_file: only those two names of diary_data/ are packed (a leftover, a .tmp, a backup file, a note are not)",
      all(_gc4._classify_file(tuple(p.split("/"))) is None for p in (
          "diary_data/fields.json.damaged", "diary_data/fields.json.tmp", "diary_data/fields.previous.json",
          "diary_data/notes.txt", "diary_data/days/diary_2026-03-01.json.damaged", "diary_data/days/diary_2026-03-01.json.damaged2",
          "diary_data/days/diary_2026-03-01.json.tmp", "diary_data/days/notes.txt", "diary_data/days/fields.json", "diary_data/sub/fields.json", "diary_data/days/diary_2026-03-01.json/extra", "diary_data/days/diary_2026-3-1.json",
          "diary_data/days/DIARY_2026-03-01.json", "diary_data/days/diary_2026-03-01.JSON", "diary_data/diary_2026-03-01.json",
          "diary_data/days/sub/diary_2026-03-01.json", "diary_data/other/diary_2026-03-01.json", "diary_data/days/diary_٢026-03-01.json")))
check("_classify_file: the folder itself and the days folder are not files of the section",
      _gc4._classify_file(("diary_data",)) is None and _gc4._classify_file(("diary_data", "days")) is None)
check("_classify_file: a folder called diary_data elsewhere is not the diary",
      _gc4._classify_file(("garmin_data", "diary_data", "fields.json")) is None
      and _gc4._classify_file(("context_data", "diary_data", "fields.json")) != "diary"
      and _gc4._classify_file(("other", "diary_data", "fields.json")) is None)
check("_classify_file: the backup of the diary is never packed (the diary itself is)",
      _gc4._classify_file(("garmin_data", "backup", "diary", "master", "fields.json")) is None
      and _gc4._classify_file(("garmin_data", "backup", "diary", "days", "diary_backup_2026-03.zip")) is None)
check("_classify_file: the other sections are not taken for the diary",
      _gc4._classify_file(("garmin_data", "raw", "a.json")) == "raw" and _gc4._classify_file(("context_data", "x.json")) == "context")

_tree5 = _M4 / "tree_diary"
for _rel, _data in {
    "garmin_data/log/quality_log.json": b"{}",
    "garmin_data/raw/garmin_raw_2026-03-01.json": b'{"date": "2026-03-01"}',
    _DFIELDS: b'{"schema_version": 1}',
    _DDAY: b'{"date": "2026-03-01", "note": "x"}',
    "diary_data/days/diary_2026-03-01.json.tmp": b"half written",
    "diary_data/days/diary_2026-03-02.json.damaged": b"broken once",
    "diary_data/fields.json.damaged": b"broken once",
    "garmin_data/backup/diary/master/fields.json": b"a backup copy",
}.items():
    _p = _tree5 / _rel
    _p.parent.mkdir(parents=True, exist_ok=True)
    _p.write_bytes(_data)
_sec5 = _gc4._collect_sections(_tree5)
check("_collect_sections: the diary files land in diary with forward-slash keys, leftovers and the backup are left out",
      set(_sec5["diary"]) == {_DFIELDS, _DDAY} and _sec5["_errors"] == 0
      and set(_sec5["raw"]) == {"garmin_data/raw/garmin_raw_2026-03-01.json"})
_cd = _M4 / "diary.gla"
_r = _gc4.lock(_tree5, _cd, "pw")
check("lock: a store with a diary -> ok, quality log, raw and the two diary files are packed", _r["ok"] is True and _r["files_packed"] == 4)
check("list_files: the header names the files of the diary section (no password needed)",
      sorted(_gc4.list_files(_cd, "diary")) == sorted([_DFIELDS, _DDAY]))
_got = _gc4.fulfill_order(_cd, "pw", {"diary": [_DFIELDS, _DDAY]})
check("fulfill_order: the diary files come back byte for byte",
      _got == {_DFIELDS: b'{"schema_version": 1}', _DDAY: b'{"date": "2026-03-01", "note": "x"}'})
_got = _gc4.fulfill_order(_cd, "pw", {"diary": [_DDAY], "raw": ["garmin_data/raw/garmin_raw_2026-03-01.json"]})
check("fulfill_order: only the requested files of the sections named are delivered",
      set(_got) == {_DDAY, "garmin_data/raw/garmin_raw_2026-03-01.json"})
check("fulfill_order: a request for a file that is not in the section is not answered", _gc4.fulfill_order(_cd, "pw", {"diary": ["diary_data/days/diary_2030-01-01.json"]}) == {})
check("fulfill_order: with the wrong password the diary is not delivered", _gc4.fulfill_order(_cd, "wrong", {"diary": [_DDAY]}) == {})
check("unlock_meta: a container with a diary section opens as before", _gc4.unlock_meta(_cd, "pw")["ok"] is True)
check("lock: a store without a diary folder gives a container without the section",
      _gc4.lock(_tree, _M4 / "nodiary.gla", "pw")["ok"] is True and _gc4.list_files(_M4 / "nodiary.gla", "diary") == [])

# a program that does not know the diary section reads the same container (the sections are found by the header)
_all_sections = list(_gc4._SECTIONS)
_gc4._SECTIONS[:] = _all_sections[:7]
try:
    _old_view = (_gc4.unlock_meta(_cd, "pw")["ok"], _gc4.list_files(_cd, "raw"),
                 _gc4.fulfill_order(_cd, "pw", {"raw": ["garmin_data/raw/garmin_raw_2026-03-01.json"]}))
finally:
    _gc4._SECTIONS[:] = _all_sections
check("older program: a container with the diary section opens and its older sections are read as before",
      _old_view[0] is True and _old_view[1] == ["garmin_data/raw/garmin_raw_2026-03-01.json"]
      and list(_old_view[2]) == ["garmin_data/raw/garmin_raw_2026-03-01.json"])

# a container made before the diary section
check("old container: list_files answers [] for the diary section", _gc4.list_files(_good4, "diary") == [])
_got = _gc4.fulfill_order(_good4, "pw", {"diary": [_DDAY], "raw": [_RAW_A]})
check("old container: an order that names the diary skips it and still delivers the older sections", _got == {_RAW_A: b'{"a": 1}'})


# -- Personal sections (v1.7.9.5): the Personal store goes into two sections of its own ------------------
from gla_testenv import cfg as _cfg_pp

_PPRAW = "garmin_data/personal/raw/garmin_personal_2026-12-01.json"
_PPSRC = "garmin_data/personal/source/garmin_personal_source_2026-12-01.json"
_PPCTR = "garmin_data/personal/personal_empty_answers.json"
_PPRAW_BYTES = b'{"date":"2026-12-01","schema_version":1,"raw":{"steps":[1,2,3]}}\n'
_PPSRC_BYTES = bytes(range(256)) + b"\xff\xfe source day"
_PPCTR_BYTES = b'{"schema_version":1,"days":{"2026-12-01":{"empty_answers":2}}}'


def _ppc(path):
    return _gc4._classify_file(tuple(path.split("/")))


check("the counter file name of the container is the one of the configuration (the container imports no configuration)",
      _gc4._PERSONAL_COUNTER_FILE == _cfg_pp.PERSONAL_EMPTY_FILE_NAME and _PPCTR.endswith("/" + _cfg_pp.PERSONAL_EMPTY_FILE_NAME))
check("the folders and prefixes of the day files are the ones of the configuration",
      _PPRAW == f"garmin_data/personal/raw/{_cfg_pp.PERSONAL_FILE_PREFIX}2026-12-01.json"
      and _PPSRC == f"garmin_data/personal/source/{_cfg_pp.PERSONAL_SOURCE_FILE_PREFIX}2026-12-01.json"
      and _cfg_pp.PERSONAL_RAW_DIR == _cfg_pp.PERSONAL_DIR / "raw" and _cfg_pp.PERSONAL_SOURCE_DIR == _cfg_pp.PERSONAL_DIR / "source")
check("_classify_file: a Personal raw day and the counter file go to personal, a Personal source day goes to personal_source",
      _ppc(_PPRAW) == "personal" and _ppc(_PPCTR) == "personal" and _ppc(_PPSRC) == "personal_source")
check("_classify_file (P4h): a path that is itself named like a section folder (personal/raw, personal/source) is no day file and is not packed",
      _ppc("garmin_data/personal/raw") is None and _ppc("garmin_data/personal/source") is None)
# Names that are not day files of the store (P4h): none of them is packed. The key file name is the one case the
# rule exists for (a foreign file in the store folder must not travel into the encrypted container).
_PP_STRAY = (
    "garmin_data/personal/raw/sub/a.json", "garmin_data/personal/raw/sub/garmin_personal_2026-12-01.json",
    "garmin_data/personal/source/sub/a.json", "garmin_data/personal/source/sub/garmin_personal_source_2026-12-01.json",
    "garmin_data/personal/raw/personal_empty_answers.json", "garmin_data/personal/source/personal_empty_answers.json",
    "garmin_data/personal/raw/personal_key.enc", "garmin_data/personal/source/personal_key.enc",
    "garmin_data/personal/raw/x.json", "garmin_data/personal/raw/notes.txt", "garmin_data/personal/source/x.json",
    "garmin_data/personal/raw/garmin_personal_2026-12-01.json.bak", "garmin_data/personal/raw/garmin_personal_2026-12-01.jsonx",
    "garmin_data/personal/source/garmin_personal_source_2026-12-01.json.bak",
    "garmin_data/personal/source/garmin_personal_source_2026-12-01.JSON", "garmin_data/personal/source/Garmin_Personal_Source_2026-12-01.json",
    "garmin_data/personal/source/garmin_personal_source_2026-12-01.json ",
    "garmin_data/personal/raw/garmin_personal_2026-12-01.JSON", "garmin_data/personal/raw/Garmin_Personal_2026-12-01.json",
    "garmin_data/personal/raw/xgarmin_personal_2026-12-01.json", "garmin_data/personal/raw/garmin_personal_2026-12-01.json ",
    "garmin_data/personal/raw/ garmin_personal_2026-12-01.json", "garmin_data/personal/raw/garmin_personal_2026-12-01.json\n",
    "garmin_data/personal/raw/garmin_personal_2026-12-1.json", "garmin_data/personal/raw/garmin_personal_26-12-01.json",
    "garmin_data/personal/raw/garmin_personal_2026-02-30.json", "garmin_data/personal/raw/garmin_personal_2026-13-01.json",
    "garmin_data/personal/raw/garmin_personal_0000-00-00.json", "garmin_data/personal/raw/garmin_personal_2026-12-32.json",
    "garmin_data/personal/raw/garmin_personal_2025-02-29.json",
    "garmin_data/personal/raw/garmin_personal_\u0662\u0660\u0662\u0666-12-01.json",
    "garmin_data/personal/source/garmin_personal_source_2026-02-30.json", "garmin_data/personal/source/garmin_personal_source_2026-13-01.json",
    "garmin_data/personal/raw/garmin_personal_source_2026-12-01.json", "garmin_data/personal/source/garmin_personal_2026-12-01.json",
    "garmin_data/personal/raw/garmin_personal_.json", "garmin_data/personal/raw/garmin_personal_source_.json",
    # a folder named like a day file that holds another file (depth 5), a folder whose name only starts like raw/ or source/,
    # a one-digit month and a name where the dot before json is any character
    "garmin_data/personal/raw/garmin_personal_2026-12-01.json/personal_key.enc",
    "garmin_data/personal/source/garmin_personal_source_2026-12-01.json/personal_key.enc",
    "garmin_data/personal/raw2/garmin_personal_2026-12-01.json", "garmin_data/personal/rawdata/garmin_personal_2026-12-01.json",
    "garmin_data/personal/source2/garmin_personal_source_2026-12-01.json", "garmin_data/personal/sources/garmin_personal_source_2026-12-01.json",
    "garmin_data/personal/raw/garmin_personal_2026-1-01.json", "garmin_data/personal/source/garmin_personal_source_2026-1-01.json",
    "garmin_data/personal/raw/garmin_personal_2026-12-01Xjson", "garmin_data/personal/source/garmin_personal_source_2026-12-01Xjson",
)
check("_classify_file (P4h): below the folders only a day-file name directly in the folder is packed: a subfolder, the counter name, the key file name, "
      "a foreign name, a .bak, another case, a trailing blank, a date that is no day, other-script digits and a source name in raw/ (and the reverse) are not",
      [p for p in _PP_STRAY if _ppc(p) is not None] == [])
_PP_DAYS = (
    ("garmin_data/personal/raw/garmin_personal_2024-02-29.json", "personal"), ("garmin_data/personal/raw/garmin_personal_2026-01-01.json", "personal"),
    ("garmin_data/personal/raw/garmin_personal_2026-12-31.json", "personal"),
    ("garmin_data/personal/source/garmin_personal_source_2024-02-29.json", "personal_source"),
    ("garmin_data/personal/source/garmin_personal_source_2026-12-31.json", "personal_source"),
)
check("_classify_file (P4h): a real calendar day (a leap day, the first and the last day of a year) is packed in the right section",
      [p for p, s in _PP_DAYS if _ppc(p) != s] == [])
_PP_NONE = (
    "garmin_data/personal", "garmin_data/personal/notes.txt", "garmin_data/personal/personal_key.enc", "garmin_data/personal/garmin_personal_2026-12-01.json",
    "garmin_data/personal/personal_empty_answers.json.tmp", "garmin_data/personal/personal_empty_answers.json.bak",
    "garmin_data/personal/Personal_empty_answers.json", "garmin_data/personal/personal_empty_answers.json/extra",
    "garmin_data/personal/other/garmin_personal_2026-12-01.json", "garmin_data/personal/other/personal_empty_answers.json",
    "garmin_data/personal/RAW/a.json", "garmin_data/personal/Source/a.json", "garmin_data/Personal/raw/a.json",
    "garmin_data/personal/raw/garmin_personal_2026-12-01.json.tmp", "garmin_data/personal/source/garmin_personal_source_2026-12-01.json.tmp",
    "garmin_data/personal/raw/sub/a.tmp",
    "garmin_data/personal_x/raw/a.json", "garmin_data/personalx/source/a.json", "garmin_data/personal/raw2/a.json", "garmin_data/personal/rawdata/a.json", "garmin_data/personal/sources/a.json", "garmin_data/personal/source_x/a.json",
    "garmin_data/log/personal_key.enc", "garmin_data/log/personal_empty_answers.json",
    "garmin_data/backup/personal/raw/personal_raw_backup_2026-12.zip", "garmin_data/backup/personal/source/personal_source_backup_2026-12.zip",
    "garmin_data/backup/personal/personal_empty_answers.json",
    "personal/raw/a.json", "abc/personal/raw/a.json", "garmin_data_x/personal/raw/a.json", "diary_data/personal/raw/a.json")
check("_classify_file: any other file or folder of garmin_data/personal/, a .tmp, the key file, the backup of the store and a Personal folder elsewhere are not packed",
      [p for p in _PP_NONE if _ppc(p) is not None] == [])
import garmin_personal_writer as _pw_cm


def _pp_expected(path):
    """What the importer's rule (describe_container_path) says a path is, as the section the container must pack it in."""
    d = _pw_cm.describe_container_path(path)
    return None if d is None else {"raw": "personal", "source": "personal_source", "counter": "personal"}[d[0]]


_PP_TABLE = [_PPRAW, _PPSRC, _PPCTR] + list(_PP_STRAY) + [p for p, _s in _PP_DAYS] + list(_PP_NONE)
_pp_packed = [p for p in _PP_TABLE if _pp_expected(p) is not None]
check("the table is no empty test: more than 50 paths, with 7 or more that are day or counter files and many that are not",
      len(_PP_TABLE) > 50 and len(_pp_packed) >= 7 and len(_PP_TABLE) - len(_pp_packed) > 40)
check("_classify_file (P4h): for every path of the table the container packs exactly what garmin_personal_writer.describe_container_path calls a day or counter file, in the same section (the two copies of the rule agree)",
      [p for p in _PP_TABLE if (_ppc(p) if _ppc(p) in ("personal", "personal_source") else None) != _pp_expected(p)] == [])
check("_classify_file: a Personal folder below another top folder is not the Personal store",
      _ppc("context_data/personal/raw/a.json") not in ("personal", "personal_source")
      and _ppc("garmin_data/bulk/personal/raw/a.json") is None and _ppc("garmin_data/raw/personal/a.json") == "raw")
check("_classify_file: the other sections keep their files, the Personal store is not taken for them",
      _ppc("garmin_data/raw/garmin_raw_2026-12-01.json") == "raw" and _ppc("garmin_data/source/garmin_source_2026-12-01.json") == "source"
      and _ppc(_BDAY) == "bulk" and _ppc(_BORIG) == "bulk_source" and _ppc(_DDAY) == "diary"
      and _ppc(_PPRAW) != "raw" and _ppc(_PPSRC) != "source" and _ppc("garmin_data/log/quality_log.json") == "quality_log")

_treeP = _M4 / "tree_personal"
shutil.rmtree(_treeP, ignore_errors=True)
for _rel, _data in {
    "garmin_data/log/quality_log.json": b"{}",
    "garmin_data/log/personal_key.enc": b"k" * 64,
    "garmin_data/raw/garmin_raw_2026-12-01.json": b'{"date": "2026-12-01"}',
    _PPRAW: _PPRAW_BYTES,
    _PPSRC: _PPSRC_BYTES,
    _PPCTR: _PPCTR_BYTES,
    "garmin_data/personal/raw/garmin_personal_2026-12-02.json.tmp": b"half written",
    "garmin_data/personal/raw/personal_key.enc": b"k" * 64,
    "garmin_data/personal/raw/notes.json": b"stray",
    "garmin_data/personal/raw/garmin_personal_2026-12-03.json.bak": b"stray",
    "garmin_data/personal/raw/sub/garmin_personal_2026-12-04.json": b"stray",
    "garmin_data/personal/source/sub/garmin_personal_source_2026-12-02.json": b"stray",
    "garmin_data/personal/source/garmin_personal_source_2026-02-30.json": b"stray",
    "garmin_data/personal/personal_empty_answers.json.tmp": b"half written",
    "garmin_data/personal/personal_key.enc": b"k" * 64,
    "garmin_data/personal/notes.txt": b"not packed",
    "garmin_data/backup/personal/raw/personal_raw_backup_2026-12.zip": b"a backup",
}.items():
    _p = _treeP / _rel
    _p.parent.mkdir(parents=True, exist_ok=True)
    _p.write_bytes(_data)
_secP = _gc4._collect_sections(_treeP)
check("_collect_sections (P4h): foreign files inside the Personal folders (a key file, a notes file, a .bak, a subfolder, a date that is no day) are not read into any section, and no error is counted",
      not any(v in (b"k" * 64, b"stray") for s in _gc4._SECTIONS for v in _secP[s].values()) and _secP["_errors"] == 0)
check("_collect_sections: the Personal files land in personal and personal_source with forward-slash keys; .tmp, key files, notes and the backup are left out",
      set(_secP["personal"]) == {_PPRAW, _PPCTR} and set(_secP["personal_source"]) == {_PPSRC} and _secP["_errors"] == 0
      and set(_secP["raw"]) == {"garmin_data/raw/garmin_raw_2026-12-01.json"}
      and not any("personal_key" in k or "notes" in k or "backup" in k or k.endswith(".tmp") for s in _gc4._SECTIONS for k in _secP[s]))
_cp = _M4 / "personal.gla"
_r = _gc4.lock(_treeP, _cp, "pw")
check("lock: a store with Personal files -> ok, quality log, one raw file and the three Personal files are packed",
      _r["ok"] is True and _r["errors"] == 0 and _r["files_packed"] == 5)
check("list_files: the header names the files of the two sections (no password needed)",
      sorted(_gc4.list_files(_cp, "personal")) == sorted([_PPRAW, _PPCTR]) and _gc4.list_files(_cp, "personal_source") == [_PPSRC])
_got = _gc4.fulfill_order(_cp, "pw", {"personal": [_PPRAW, _PPCTR], "personal_source": [_PPSRC]})
check("fulfill_order: the Personal files come back byte for byte, the source with its non-text bytes too",
      _got == {_PPRAW: _PPRAW_BYTES, _PPCTR: _PPCTR_BYTES, _PPSRC: _PPSRC_BYTES})
check("fulfill_order: a request for one section delivers only that section's files; a file of the other section is not answered",
      _gc4.fulfill_order(_cp, "pw", {"personal_source": [_PPSRC]}) == {_PPSRC: _PPSRC_BYTES}
      and _gc4.fulfill_order(_cp, "pw", {"personal": [_PPSRC]}) == {})
check("fulfill_order (P4h): a foreign file of the store folders was never packed, so ordering it by name answers nothing (and the real day file next to it is delivered)",
      _gc4.fulfill_order(_cp, "pw", {"personal": ["garmin_data/personal/raw/personal_key.enc", "garmin_data/personal/raw/notes.json", _PPRAW]}) == {_PPRAW: _PPRAW_BYTES})
check("fulfill_order: with the wrong password the Personal files are not delivered",
      _gc4.fulfill_order(_cp, "wrong", {"personal": [_PPRAW], "personal_source": [_PPSRC]}) == {})
check("unlock_meta: a container with the Personal sections opens as before", _gc4.unlock_meta(_cp, "pw")["ok"] is True)
check("lock: a store without a Personal folder gives a container without the two sections",
      _gc4.lock(_tree, _M4 / "nopersonal.gla", "pw")["ok"] is True
      and _gc4.list_files(_M4 / "nopersonal.gla", "personal") == [] and _gc4.list_files(_M4 / "nopersonal.gla", "personal_source") == [])

_before_pp = list(_gc4._SECTIONS)
_gc4._SECTIONS[:] = _before_pp[:8]
try:
    _old_pp = (_gc4.unlock_meta(_cp, "pw")["ok"], _gc4.list_files(_cp, "raw"),
               _gc4.fulfill_order(_cp, "pw", {"raw": ["garmin_data/raw/garmin_raw_2026-12-01.json"]}))
finally:
    _gc4._SECTIONS[:] = _before_pp
check("older program (the lists of sections cut to the eight older ones; the readers find the sections by the header, so this pins that they stay independent of the list): a container with the Personal sections opens and its older sections are read as before",
      _old_pp[0] is True and _old_pp[1] == ["garmin_data/raw/garmin_raw_2026-12-01.json"]
      and _old_pp[2] == {"garmin_data/raw/garmin_raw_2026-12-01.json": b'{"date": "2026-12-01"}'})
check("old container: list_files answers [] for the two Personal sections, and an order that names them still delivers the older ones",
      _gc4.list_files(_good4, "personal") == [] and _gc4.list_files(_good4, "personal_source") == []
      and _gc4.fulfill_order(_good4, "pw", {"personal": [_PPRAW], "personal_source": [_PPSRC], "raw": [_RAW_A]}) == {_RAW_A: b'{"a": 1}'})
_ppl = []
_gc4.lock(_treeP, _M4 / "personal_prog.gla", "pw", progress=_ppl.append)
check("progress: the Personal sections are packed after the older ones, in the order of the container",
      [m.split()[2] for m in _ppl if m.startswith("  Mirror: packing ")] == ["quality_log", "raw", "personal", "personal_source"])

# -- progress lines (v1.7.6.2): a line at every 10 % of the files read, each section packed, the write ----------
_tree4 = _M4 / "tree_progress"
shutil.rmtree(_tree4, ignore_errors=True)
for _rel in ([f"garmin_data/raw/garmin_raw_2024-01-{n:02d}.json" for n in range(1, 21)]
             + [f"garmin_data/summary/garmin_2024-01-{n:02d}.json" for n in range(1, 6)]
             + [f"garmin_data/bulk/raw/garmin_bulk_2024-01-{n:02d}.json" for n in range(1, 4)]
             + [f"garmin_data/bulk/source/ab/{'ab' + str(n) * 62}.fit" for n in range(2)]):
    _p = _tree4 / _rel
    _p.parent.mkdir(parents=True, exist_ok=True)
    _p.write_bytes(b"x" * 100)
(_tree4 / "dashboards").mkdir()
(_tree4 / "dashboards" / "not_packed.html").write_text("a file that is not packed, so it does not count", encoding="utf-8")

_lines = []
_r_prog = _gc4.lock(_tree4, _M4 / "prog.gla", "pw", progress=_lines.append)
_r_none = _gc4.lock(_tree4, _M4 / "noprog.gla", "pw")
_read = [m for m in _lines if "reading files …" in m]
check("progress: the first line announces the reading, the second names how many files there are "
      "(the walk through the folders is silent until then), then a line at every 10 % of the 30 files that are packed",
      _lines[0] == "  Mirror: reading the files …" and _lines[1] == "  Mirror: 30 files to read"
      and [m.split("…")[1].split("%")[0].strip() for m in _read] == [str(p) for p in range(10, 101, 10)]
      and _read[0].endswith("(3 of 30)") and _read[-1].endswith("(30 of 30)"))
_packing = [m for m in _lines if m.startswith("  Mirror: packing ")]
_packed = [m for m in _lines if " packed in " in m]
check("progress: each section that has files is announced and reported done, in the order of the container",
      [m.split()[2] for m in _packing] == ["raw", "summary", "bulk", "bulk_source"]
      and [m.split()[1] for m in _packed] == ["raw", "summary", "bulk", "bulk_source"])
check("progress: the announcement names the number of files",
      "(20 files," in _packing[0] and "(5 files," in _packing[1] and "(3 files," in _packing[2] and "(2 files," in _packing[3])
_shares = [int(m.split("—")[1].split("%")[0]) for m in _packed]
check("progress: the share of the data done only grows and ends at 100 %; 20 of 30 equal files are 66 % after the first section",
      _shares == sorted(_shares) and _shares[-1] == 100 and _shares[0] == 66)
check("progress: the last line says the container is written",
      _lines[-1].startswith("  Mirror: writing the container (") and _lines.index(_lines[-1]) > _lines.index(_packed[-1]))
check("progress: a mirror with a callback gives the same result and the same files as one without",
      _r_prog == _r_none == {"files_packed": 30, "errors": 0, "ok": True}
      and all(sorted(_gc4.list_files(_M4 / "prog.gla", s)) == sorted(_gc4.list_files(_M4 / "noprog.gla", s)) for s in _gc4._SECTIONS))

_lines3 = []
_t3 = _M4 / "tree_progress3"
shutil.rmtree(_t3, ignore_errors=True)
for _n in range(3):
    (_t3 / "garmin_data" / "raw").mkdir(parents=True, exist_ok=True)
    (_t3 / "garmin_data" / "raw" / f"a{_n}.json").write_text("{}", encoding="utf-8")
_gc4._collect_sections(_t3, progress=_lines3.append)
check("progress: with 3 files the lines tell the real percentages (33, 66, 100), not rounded steps of ten",
      [m.split("…")[1].split("%")[0].strip() for m in _lines3 if "reading files" in m] == ["33", "66", "100"]
      and _lines3[0] == "  Mirror: 3 files to read")
_lines0 = []
_gc4._collect_sections(_M4_EMPTY_SRC, progress=_lines0.append)
check("progress: nothing to read -> only the line that says 0 files, no percentage, no division by zero",
      _lines0 == ["  Mirror: 0 files to read"])

def _boom(_text):
    raise RuntimeError("window closed")

_r_boom = _gc4.lock(_tree4, _M4 / "boomcb.gla", "pw", progress=_boom)
check("progress: a callback that raises never fails the mirror (container written, same result)",
      _r_boom == {"files_packed": 30, "errors": 0, "ok": True} and _gc4.is_container(_M4 / "boomcb.gla"))
_r_empty = _gc4.lock(_M4_EMPTY_SRC, _M4 / "emptycb.gla", "pw", progress=[].append)
check("progress: a source with nothing to pack works with a callback too", _r_empty["ok"] is True)

# fulfill_order gives a line before and after each section it decrypts (the import shows them)
_fl = []
_got_prog = _gc4.fulfill_order(_cb, "pw", {"bulk": [_BDAY, _BAGG], "bulk_source": [_BORIG], "context": [], "weather": ["x"]},
                               progress=_fl.append)
check("fulfill_order progress: each decrypted section gets an announcement (with the number of files wanted) and a done line, in order",
      len(_fl) == 4 and _fl[0] == "  Mirror: decrypting bulk (2 files wanted) …" and _fl[1].startswith("  Mirror: bulk decrypted in ")
      and _fl[2] == "  Mirror: decrypting bulk_source (1 files wanted) …" and _fl[3].startswith("  Mirror: bulk_source decrypted in "))
_fl1 = []
_gc4.fulfill_order(_cb, "pw", {"bulk": [_BDAY]}, progress=_fl1.append)
check("fulfill_order progress: the announcement counts the files wanted, not the files of the section (1 of 2)",
      _fl1[0] == "  Mirror: decrypting bulk (1 files wanted) …")
check("fulfill_order progress: an empty request and a section that is not in the container give no line; the files are the same as without a callback",
      _got_prog == _gc4.fulfill_order(_cb, "pw", {"bulk": [_BDAY, _BAGG], "bulk_source": [_BORIG]}))
_fl0 = []
_gc4.fulfill_order(_cb, "wrong", {"bulk": [_BDAY]}, progress=_fl0.append)
check("fulfill_order progress: a wrong password gives no line (nothing is decrypted)", _fl0 == [])
check("fulfill_order progress: a callback that raises never fails the order",
      _gc4.fulfill_order(_cb, "pw", {"bulk": [_BDAY]}, progress=_boom) == {_BDAY: b'{"date": "2024-08-01", "sections": {}}'})

# run_mirror hands the callback on, and calls lock() exactly as before when there is none
with patch.object(_gc4, "lock", return_value={"files_packed": 0, "errors": 0, "ok": True}) as _lk:
    _mir4.run_mirror(_M4_EMPTY_SRC, _M4 / "x.gla", "pw")
    _no_cb_call = _lk.call_args
    _cb = lambda _t: None                                                   # noqa: E731
    _mir4.run_mirror(_M4_EMPTY_SRC, _M4 / "x.gla", "pw", progress=_cb)
    _cb_call = _lk.call_args
check("run_mirror: without a callback lock() gets the three arguments it always got",
      _no_cb_call.args == (_M4_EMPTY_SRC, _M4 / "x.gla", "pw") and _no_cb_call.kwargs == {})
check("run_mirror: with a callback it is handed on to lock()", _cb_call.kwargs == {"progress": _cb})

# -- garmin_mirror ----------------------------------------------------------------------
check("is_reachable: a value that is not a path -> False, no crash",
      _mir4.is_reachable(12345) == False)

if _ver4_added:
    del sys.modules["version"]

# ══════════════════════════════════════════════════════════════════════════════
#  C. garmin_mirror (v1.5.6.1 — Container-Modell)
# ══════════════════════════════════════════════════════════════════════════════
section("C. garmin_mirror (v1.5.6.1)")
import garmin_mirror as mirror
import garmin_container as _gc
importlib.reload(mirror)

# is_reachable — leer / None → False
check("is_reachable: empty string → False",  mirror.is_reachable("") == False)
check("is_reachable: None → False",          mirror.is_reachable(None) == False)

# is_reachable — Pfad dessen Parent existiert → True (Container muss noch nicht existieren)
_mir_parent = Path(tempfile.mkdtemp(prefix="garmin_mirror_parent_"))
_mir_gla    = _mir_parent / "mirror.gla"
check("is_reachable: parent exists → True",  mirror.is_reachable(_mir_gla) == True)

# is_reachable — Parent existiert nicht → False
check("is_reachable: missing parent → False",
      mirror.is_reachable(_mir_parent / "nonexistent" / "mirror.gla") == False)

# run_mirror — source nicht vorhanden → ok=False
_bad_src = _TMPDIR / "nonexistent_source"
_result_bad = mirror.run_mirror(_bad_src, _mir_gla, "test-pw")
check("run_mirror: missing source → ok=False",  _result_bad["ok"] == False)
check("run_mirror: missing source → errors=1",  _result_bad["errors"] == 1)
# v1.6.5.7 — Netz 3: Ursache muss im Rückgabewert stehen, nicht nur im Log
check("run_mirror: missing source → error field present",
      bool(_result_bad.get("error")))

# run_mirror — echte Quelle → Container entsteht
# sys.modules stubs: version + garmin_normalizer liegen nicht im garmin/-Path
import types as _types
_ver_stub  = _types.ModuleType("version");           _ver_stub.APP_VERSION = "test"
_norm_stub = _types.ModuleType("garmin_normalizer"); _norm_stub.CURRENT_SCHEMA_VERSION = 2
sys.modules.setdefault("version",           _ver_stub)
sys.modules.setdefault("garmin_normalizer", _norm_stub)

_mir_src = Path(tempfile.mkdtemp(prefix="garmin_mirror_src_"))
(_mir_src / "garmin_data" / "log").mkdir(parents=True)
(_mir_src / "garmin_data" / "raw" / "2024-01-15").mkdir(parents=True)
(_mir_src / "context_data" / "weather" / "raw").mkdir(parents=True)
(_mir_src / "garmin_token").mkdir()
import json as _json
(_mir_src / "garmin_data" / "log" / "quality_log.json").write_text(
    _json.dumps({"days": [{"date": "2024-01-15", "quality": "high"}]}),
    encoding="utf-8"
)
(_mir_src / "garmin_data" / "raw" / "2024-01-15" / "garmin_raw_2024-01-15.json").write_text(
    _json.dumps({"hr": 60, "source": "api"}), encoding="utf-8"
)
(_mir_src / "context_data" / "weather" / "raw" / "2024-01-15.json").write_text(
    _json.dumps({"temp": 5}), encoding="utf-8"
)
(_mir_src / "garmin_token" / "secret.enc").write_text("should_not_appear", encoding="utf-8")

_result_ok = mirror.run_mirror(_mir_src, _mir_gla, "test-pw")
check("run_mirror: returns dict",          isinstance(_result_ok, dict))
check("run_mirror: ok=True",               _result_ok["ok"] == True)
check("run_mirror: files_packed > 0",      _result_ok.get("files_packed", 0) > 0)
check("run_mirror: errors=0",              _result_ok.get("errors", 0) == 0)
check("run_mirror: container created",     _mir_gla.exists())
check("run_mirror: is valid container",    _gc.is_container(_mir_gla))

# garmin_token nie im Container
_raw_listed = _gc.list_files(_mir_gla, "raw")
_ctx_listed = _gc.list_files(_mir_gla, "context")
check("run_mirror: garmin_token not in raw",
      not any("garmin_token" in p for p in _raw_listed))
check("run_mirror: garmin_token not in context",
      not any("garmin_token" in p for p in _ctx_listed))

# Aufräumen
shutil.rmtree(_mir_src,    ignore_errors=True)
shutil.rmtree(_mir_parent, ignore_errors=True)

# ══════════════════════════════════════════════════════════════════════════════
#  C2. garmin_container — unlock_meta (happy path + error cases)
# ══════════════════════════════════════════════════════════════════════════════
section("C2. garmin_container — unlock_meta")

# Neues Fixture — eigener Temp-Ordner, isoliert von Section C
_c2_parent = Path(tempfile.mkdtemp(prefix="garmin_c2_"))
_c2_gla    = _c2_parent / "mirror_c2.gla"

# Quelle mit quality_log.json aufbauen
_c2_src = Path(tempfile.mkdtemp(prefix="garmin_c2_src_"))
(_c2_src / "garmin_data" / "log").mkdir(parents=True)
(_c2_src / "garmin_data" / "raw" / "2024-03-01").mkdir(parents=True)
(_c2_src / "garmin_data" / "log" / "quality_log.json").write_text(
    _json.dumps({"days": [{"date": "2024-03-01", "quality": "high"}]}),
    encoding="utf-8"
)
(_c2_src / "garmin_data" / "raw" / "2024-03-01" / "garmin_raw_2024-03-01.json").write_text(
    _json.dumps({"hr": 55, "source": "api"}), encoding="utf-8"
)
mirror.run_mirror(_c2_src, _c2_gla, "correct-pw")

# C2a — Happy Path
_um_ok = _gc.unlock_meta(_c2_gla, "correct-pw")
check("unlock_meta: ok=True on correct password",    _um_ok["ok"] == True)
check("unlock_meta: quality_log is dict",            isinstance(_um_ok.get("quality_log"), dict))
check("unlock_meta: quality_log has days",           "days" in _um_ok.get("quality_log", {}))
check("unlock_meta: container_meta not empty",       bool(_um_ok.get("container_meta")))
check("unlock_meta: error is empty string",          _um_ok.get("error") == "")

# C2b — Falsches Passwort
_um_bad_pw = _gc.unlock_meta(_c2_gla, "wrong-pw")
check("unlock_meta: ok=False on wrong password",     _um_bad_pw["ok"] == False)
check("unlock_meta: quality_log empty on wrong pw",  _um_bad_pw.get("quality_log") == {})
check("unlock_meta: error string set on wrong pw",   bool(_um_bad_pw.get("error")))

# C2c — Nicht-existente Datei
_um_missing = _gc.unlock_meta(_c2_parent / "ghost.gla", "correct-pw")
check("unlock_meta: ok=False on missing file",       _um_missing["ok"] == False)

# C2d — Kein Container (zufälliger Inhalt)
_c2_junk = _c2_parent / "junk.bin"
_c2_junk.write_bytes(b"THIS IS NOT A GLA CONTAINER AT ALL")
_um_junk = _gc.unlock_meta(_c2_junk, "correct-pw")
check("unlock_meta: ok=False on non-container file", _um_junk["ok"] == False)

# C2e — Tampered Header (HMAC-Bytes überschreiben)
import shutil as _shutil
_c2_tampered = _c2_parent / "tampered.gla"
_shutil.copy2(_c2_gla, _c2_tampered)
with open(_c2_tampered, "r+b") as _tf:
    # magic(4) + format_ver(1) + salt(16) = offset 21 → HMAC beginnt hier
    _tf.seek(4 + 1 + 16)
    _tf.write(b"\xff" * 32)  # 32 HMAC-Bytes korrumpieren
_um_tampered = _gc.unlock_meta(_c2_tampered, "correct-pw")
check("unlock_meta: ok=False on tampered HMAC",      _um_tampered["ok"] == False)

# ══════════════════════════════════════════════════════════════════════════════
#  C3. garmin_container — fulfill_order (happy path + error cases)
# ══════════════════════════════════════════════════════════════════════════════
section("C3. garmin_container — fulfill_order")

# C3a — Happy Path: raw-Datei anfordern und Inhalt prüfen
_fo_order  = {"raw": ["garmin_data/raw/2024-03-01/garmin_raw_2024-03-01.json"]}
_fo_result = _gc.fulfill_order(_c2_gla, "correct-pw", _fo_order)
_fo_key    = "garmin_data/raw/2024-03-01/garmin_raw_2024-03-01.json"
check("fulfill_order: requested key in result",      _fo_key in _fo_result)
check("fulfill_order: returned value is bytes",      isinstance(_fo_result.get(_fo_key), bytes))
_fo_parsed = _json.loads(_fo_result[_fo_key]) if _fo_key in _fo_result else {}
check("fulfill_order: content matches original",     _fo_parsed.get("hr") == 55)

# C3b — Falsches Passwort → leeres dict
_fo_bad_pw = _gc.fulfill_order(_c2_gla, "wrong-pw", _fo_order)
check("fulfill_order: empty dict on wrong password", _fo_bad_pw == {})

# C3c — Leere Order → leeres dict (kein Crash)
_fo_empty = _gc.fulfill_order(_c2_gla, "correct-pw", {})
check("fulfill_order: empty order → empty dict",     _fo_empty == {})

# Aufräumen C2/C3
shutil.rmtree(_c2_src,    ignore_errors=True)
shutil.rmtree(_c2_parent, ignore_errors=True)

# ══════════════════════════════════════════════════════════════════════════════
#  4g2. garmin_container, garmin_mirror — format pinned by an independent reader,
#       return values, magic/version, order handling, path classification
#       (v1.7.4.0.3). Closes the survivors of the mutation test.
# ══════════════════════════════════════════════════════════════════════════════
section("4g2. garmin_container, garmin_mirror — independent reader, edges")
import hashlib as _hashlib
import hmac as _hmac4
import zlib as _zlib4
from cryptography.hazmat.primitives.ciphers.aead import AESGCM as _AESGCM4

_ver4b_added = "version" not in sys.modules
if _ver4b_added:
    _ver4b = _types4.ModuleType("version")
    _ver4b.APP_VERSION = "test"
    sys.modules["version"] = _ver4b


class _CLogRec:
    """Stands in for a module logger and records (level, message)."""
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


def _with_log(module, fn, *args, **kwargs):
    """fn(*args) with module.log recorded -> (result, calls)."""
    real, rec = module.log, _CLogRec()
    module.log = rec
    try:
        return fn(*args, **kwargs), rec.calls
    finally:
        module.log = real


def _dyn(s):
    """Equal string that is a different object (not interned): for 'is' mutants."""
    return s[:2] + s[2:]


def _indep_read(path, password):
    """Reads a container with the standard library and AES-GCM only (no garmin_container).
    Layout: GLA1 | version | salt 16 | HMAC 32 | header length 4 (big endian) | header | sections."""
    data = Path(path).read_bytes()
    magic, ver = data[:4], data[4]
    salt, stored = data[5:21], data[21:53]
    hlen = int.from_bytes(data[53:57], "big")
    header_json = data[57:57 + hlen]
    master = _hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600000, 32)
    hmac_ok = _hmac4.compare_digest(_hmac4.new(master, header_json, "sha256").digest(), stored)
    header = json.loads(header_json)
    start = 57 + hlen
    sections = {}
    for name, info in header["section_index"].items():
        blob = data[start + info["offset"]: start + info["offset"] + info["length"]]
        # HKDF-Expand (SHA-256, 32 bytes) = HMAC(master, info + 0x01)
        key = _hmac4.new(master, b"gla-" + name.encode() + b"\x01", "sha256").digest()
        compressed = _AESGCM4(key).decrypt(blob[:12], blob[12:], None)
        sections[name] = (compressed, json.loads(_zlib4.decompress(compressed)), len(blob))
    return {"magic": magic, "ver": ver, "hmac_ok": hmac_ok, "header": header,
            "sections": sections, "total": len(data), "start": start}


# Section content large and varied enough that zlib levels 5, 6 and 7 give different output
_BIG4 = b"".join(_hashlib.sha256(str(i).encode()).hexdigest().encode()[: (i % 40) + 8] + b"\n"
                 for i in range(3000))
_RAW_BIG = "garmin_data/raw/big.json"
_ind = _M4 / "indep.gla"
_r = _craft_container(_ind, {"raw": {_RAW_BIG: _BIG4, _RAW_A: b'{"a": 1}'},
                             "context": {_CTX_A: b'{"t": 5}'}}, password="indep-pw")
_rd = _indep_read(_ind, "indep-pw")
check("4g2 format: magic GLA1, format version 1", _rd["magic"] == b"GLA1" and _rd["ver"] == 1)
check("4g2 format: header HMAC verifies with PBKDF2-SHA256, 600000 rounds, 32-byte key",
      _rd["hmac_ok"] is True)
check("4g2 format: header carries container_meta and the section index",
      set(_rd["header"]) == {"container_meta", "section_index"}
      and set(_rd["header"]["container_meta"]) == {"gla_version", "schema_version", "created_at"}
      and set(_rd["header"]["section_index"]) == {"raw", "context"})
check("4g2 format: sections decrypt with HKDF(gla-<name>) and a 12-byte nonce, content intact",
      {k: bytes(v) for k, v in _rd["sections"]["raw"][1].items()} == {_RAW_BIG: _BIG4, _RAW_A: b'{"a": 1}'}
      and {k: bytes(v) for k, v in _rd["sections"]["context"][1].items()} == {_CTX_A: b'{"t": 5}'})
_payload = json.dumps(_rd["sections"]["raw"][1], separators=(",", ":")).encode("utf-8")
check("4g2 format guard: the test payload really tells zlib levels 5/6/7 apart",
      len({_zlib4.compress(_payload, lv) for lv in (5, 6, 7)}) == 3)
check("4g2 format: raw section is zlib level 6",
      _rd["sections"]["raw"][0] == _zlib4.compress(_payload, 6))
_idx_i = _rd["header"]["section_index"]
check("4g2 format: section offsets are contiguous and lengths match the blobs",
      _idx_i["raw"]["offset"] == 0 and _idx_i["context"]["offset"] == _idx_i["raw"]["length"]
      and _idx_i["raw"]["length"] == _rd["sections"]["raw"][2]
      and _rd["start"] + _idx_i["context"]["offset"] + _idx_i["context"]["length"] == _rd["total"])
check("4g2 format: file list in the index",
      sorted(_idx_i["raw"]["files"]) == sorted([_RAW_BIG, _RAW_A]))

# -- lock: return values ----------------------------------------------------------------
check("4g2 lock: missing source -> exact result",
      _gc4.lock(_M4 / "no_such_src", _M4 / "nx.gla", "pw")
      == {"files_packed": 0, "errors": 1, "ok": False})
_srcA = _M4 / "srcA"
shutil.rmtree(_srcA, ignore_errors=True)
(_srcA / "garmin_data" / "raw").mkdir(parents=True)
(_srcA / "garmin_data" / "raw" / "garmin_raw_2024-01-01.json").write_text("{}", encoding="utf-8")
_nested = _M4 / "n1" / "n2" / "c.gla"
shutil.rmtree(_M4 / "n1", ignore_errors=True)
_r = _gc4.lock(_srcA, _nested, "pw")
check("4g2 lock: missing parent folders of the target are created",
      _r == {"files_packed": 1, "errors": 0, "ok": True} and _nested.is_file())

_one = {"raw": {"garmin_data/raw/a.json": b"1"}}
with patch.object(_gc4, "_collect_sections", lambda _s: dict(_one)):
    _r = _gc4.lock(_M4_EMPTY_SRC, _M4 / "noerrkey.gla", "pw")
check("4g2 lock: collector result without '_errors' -> 0 errors, ok",
      _r == {"files_packed": 1, "errors": 0, "ok": True})
for _n_err in (1, 2):
    with patch.object(_gc4, "_collect_sections", lambda _s, n=_n_err: {**_one, "_errors": n}):
        _r = _gc4.lock(_M4_EMPTY_SRC, _M4 / "witherr.gla", "pw")
    check(f"4g2 lock: {_n_err} read error(s) reported -> ok False, files still packed",
          _r == {"files_packed": 1, "errors": _n_err, "ok": False} and (_M4 / "witherr.gla").is_file())

with patch.object(_gc4, "_derive_master", side_effect=RuntimeError("boom")):
    _r = _gc4.lock(_M4_EMPTY_SRC, _M4 / "boom.gla", "pw")
check("4g2 lock: unexpected failure -> exact failure result, no container, no .tmp",
      _r == {"files_packed": 0, "errors": 1, "ok": False}
      and not (_M4 / "boom.gla").exists() and not (_M4 / "boom.gla.tmp").exists()
      and list(_M4.glob("*.tmp")) == [])
with patch("os.replace", side_effect=OSError("locked")):
    _r = _gc4.lock(_M4_EMPTY_SRC, _M4 / "swapfail3.gla", "pw")
check("4g2 lock: failing swap -> exact failure result",
      _r == {"files_packed": 0, "errors": 1, "ok": False})

# -- magic and format version: header otherwise intact ---------------------------------------
_gd = Path(_good4).read_bytes()
for _tag, _magic in (("greater", b"GLB1"), ("smaller", b"GLA0"), ("shorter", b"GL")):
    _p4 = _M4 / f"magic_{_tag}.gla"
    _p4.write_bytes(_magic + _gd[len(_magic):] if len(_magic) == 4 else _magic + _gd[4:])
    _u = _gc4.unlock_meta(_p4, "pw")
    check(f"4g2 magic {_tag}: list_files -> []", _gc4.list_files(_p4, "raw") == [])
    check(f"4g2 magic {_tag}: unlock_meta refuses, names the magic bytes",
          _u["ok"] is False and "magic bytes mismatch" in _u["error"])
    check(f"4g2 magic {_tag}: fulfill_order -> {{}}",
          _gc4.fulfill_order(_p4, "pw", {"raw": [_RAW_A]}) == {})
for _fv in (0, 2, 255):
    _b = bytearray(_gd)
    _b[4] = _fv
    _p4 = _M4 / f"fmt_{_fv}.gla"
    _p4.write_bytes(bytes(_b))
    _u = _gc4.unlock_meta(_p4, "pw")
    check(f"4g2 format version {_fv}: refused with the version in the message",
          _u["ok"] is False and _u["error"] == f"Unsupported container format version: {_fv}")
check("4g2 format version 1 (the real one) is accepted",
      _gc4.unlock_meta(_good4, "pw")["ok"] is True)

# -- fulfill_order: an empty or unknown entry does not stop the others -------------------------
_f = _gc4.fulfill_order(_good4, "pw", {"context": [], "raw": [_RAW_A]})
check("4g2 fulfill_order: an empty file list does not end the loop",
      _f == {_RAW_A: b'{"a": 1}'})
_f, _calls = _with_log(_gc4, _gc4.fulfill_order, _good4, "pw",
                       {"nope": ["x"], "raw": [_RAW_A, "garmin_data/raw/gone.json"]})
check("4g2 fulfill_order: an unknown section does not end the loop",
      _f == {_RAW_A: b'{"a": 1}'})
check("4g2 fulfill_order: unknown section and missing file are logged as warnings",
      ("warning", "  container: section 'nope' not in index — skipping") in _calls
      and ("warning", "  container: requested file not found in section: garmin_data/raw/gone.json") in _calls)

# -- is_container: only the first four bytes decide ------------------------------------------------
for _name, _content, _exp in (("m_less.bin", b"GLA0rest", False), ("m_more.bin", b"GLB1rest", False),
                              ("m_short.bin", b"GLA", False), ("m_empty.bin", b"", False),
                              ("m_magic_only.bin", b"GLA1", True), ("m_ok.bin", b"GLA1whatever", True)):
    (_M4 / _name).write_bytes(_content)
    check(f"4g2 is_container: {_content[:12]!r} -> {_exp}", _gc4.is_container(_M4 / _name) is _exp)
check("4g2 is_container: a str path works", _gc4.is_container(str(_good4)) is True)

# -- _classify_file: every branch and its neighbours ---------------------------------------------------
_cf = _gc4._classify_file
_CASES = [
    (("garmin_data", "log", "quality_log.json"), "quality_log"),
    (("garmin_data", "log", "device_table.json"), "quality_log"),
    (("garmin_data", "log", "other.json"), None),
    (("garmin_data", "log", "quality_log.json", "extra"), None),   # too deep for the log rule
    (("garmin_data", "log"), None),
    (("garmin_data", "lo", "quality_log.json"), None),
    (("garmin_data", "logs", "quality_log.json"), None),
    (("garmin_dat", "log", "quality_log.json"), None),
    (("garmin_datb", "log", "quality_log.json"), None),
    (("garmin_data", "raw", "2024-01-01", "x.json"), "raw"),
    (("garmin_data", "raw"), "raw"),
    (("garmin_data", "ra", "x"), None), (("garmin_data", "rax", "x"), None),
    (("garmin_dat", "raw", "x"), None), (("garmin_datb", "raw", "x"), None),
    (("garmin_data", "summary", "x.json"), "summary"),
    (("garmin_data", "summary"), "summary"),
    (("garmin_data", "summar", "x"), None), (("garmin_data", "summarz", "x"), None),
    (("garmin_dat", "summary", "x"), None), (("garmin_datb", "summary", "x"), None),
    (("garmin_data", "source", "x.json"), "source"),
    (("garmin_data", "source"), "source"),
    (("garmin_data", "sourcd", "x"), None), (("garmin_data", "sourcf", "x"), None),
    (("garmin_dat", "source", "x"), None), (("garmin_datb", "source", "x"), None),
    (("context_data", "weather", "raw", "x.json"), "context"),
    (("context_data",), "context"),
    (("context_dat", "x"), None), (("context_datb", "x"), None),
    (("garmin_data",), None),
    (("garmin_data", "other", "x"), None),
    (("garmin_token", "x"), None),
    (("other", "x"), None),
]
_bad_cf = [(p, e, _cf(p)) for p, e in _CASES if _cf(p) != e]
check(f"4g2 _classify_file: {len(_CASES)} paths classified as expected", _bad_cf == [])
check("4g2 _classify_file: strings that are equal but not the same object classify alike",
      _cf((_dyn("garmin_data"), _dyn("raw"), "x")) == "raw"
      and _cf((_dyn("garmin_data"), _dyn("summary"), "x")) == "summary"
      and _cf((_dyn("garmin_data"), _dyn("source"), "x")) == "source"
      and _cf((_dyn("garmin_data"), _dyn("log"), _dyn("quality_log.json"))) == "quality_log"
      and _cf((_dyn("context_data"), "x")) == "context")

# -- garmin_mirror -------------------------------------------------------------------------------------------
_afile = _M4 / "a_file2"
_afile.write_text("not a folder", encoding="utf-8")
_cm = _M4 / "mir_out.gla"
_r = _mir4.run_mirror(_afile, _cm, "pw")
check("4g2 run_mirror: source is a file -> exact failure result with the reason",
      _r == {"files_packed": 0, "errors": 1, "ok": False,
             "error": f"source not found or not a directory: {_afile}"} and not _cm.exists())
_r = _mir4.run_mirror(_M4 / "no_such_dir", _cm, "pw")
check("4g2 run_mirror: source missing -> exact failure result with the reason",
      _r == {"files_packed": 0, "errors": 1, "ok": False,
             "error": f"source not found or not a directory: {_M4 / 'no_such_dir'}"})
with patch.object(_gc4, "lock", return_value={}):
    _r, _calls = _with_log(_mir4, _mir4.run_mirror, _M4_EMPTY_SRC, _cm, "pw")
check("4g2 run_mirror: a lock result without counts is logged as 0 files, 0 errors",
      _r == {} and ("info", "  mirror done: 0 files packed, 0 errors") in _calls)
_r, _calls = _with_log(_mir4, _mir4.run_mirror, _srcA, _cm, "pw")
check("4g2 run_mirror: real run -> lock result passed through and logged",
      _r == {"files_packed": 1, "errors": 0, "ok": True}
      and ("info", "  mirror done: 1 files packed, 0 errors") in _calls and _cm.is_file())
check("4g2 is_reachable: parent that is a file -> False",
      _mir4.is_reachable(_afile / "x.gla") is False)
check("4g2 is_reachable: parent folder exists -> True, parent missing -> False",
      _mir4.is_reachable(_M4 / "x.gla") is True
      and _mir4.is_reachable(_M4 / "no_such_dir" / "x.gla") is False)
check("4g2 is_reachable: empty / None -> False",
      _mir4.is_reachable("") is False and _mir4.is_reachable(None) is False)

# ══════════════════════════════════════════════════════════════════════════════
#  4g3. Mutation round v1.7.6.12 — survivors of the Cosmic Ray run
# ══════════════════════════════════════════════════════════════════════════════
section("4g3. garmin_container — mutation round v1.7.6.12")
import itertools as _it9

_cf = _gc4._classify_file
check("_classify_file: a file that is itself named like a section folder (garmin_data/raw, .../bulk/raw ...) is classified",
      _cf(("garmin_data", "raw")) == "raw" and _cf(("garmin_data", "summary")) == "summary"
      and _cf(("garmin_data", "source")) == "source" and _cf(("garmin_data", "bulk", "raw")) == "bulk"
      and _cf(("garmin_data", "bulk", "aggregates")) == "bulk" and _cf(("garmin_data", "bulk", "source")) == "bulk_source")
check("_classify_file: a first folder that sorts before or after 'garmin_data' is not garmin_data",
      all(_cf((top, *rest)) is None for top in ("abc", "zzz")
          for rest in (("raw", "f.json"), ("summary", "f.json"), ("source", "f.json"), ("bulk", "raw", "f.json"), ("bulk", "source", "f.json"))))
check("_classify_file: a second folder that sorts before or after 'bulk', a third that sorts before or after the bulk sections, is none",
      _cf(("garmin_data", "zzz", "source", "f")) is None and _cf(("garmin_data", "aaa", "raw", "f")) is None
      and _cf(("garmin_data", "bulk", "zzz", "f")) is None and _cf(("garmin_data", "bulk", "aaa", "f")) is None)

# the progress of lock(): the numbers of the files, of the sections, the seconds and the share of the data
_P9 = _M4 / "prog9_src"
shutil.rmtree(_P9, ignore_errors=True)
(_P9 / "garmin_data" / "raw").mkdir(parents=True)
(_P9 / "garmin_data" / "summary").mkdir(parents=True)
(_P9 / "garmin_data" / "raw" / "a.json").write_bytes(b"r" * 99)
(_P9 / "garmin_data" / "summary" / "b.json").write_bytes(b"s" * 901)
_lines9 = []
with patch("garmin_container.time.perf_counter", side_effect=_it9.cycle([1, 4])):
    _lk9 = _gc4.lock(_P9, _M4 / "prog9.gla", "pw", progress=_lines9.append)
check("lock with a progress callback: the files, the sections with their size, the seconds (3), the share of the data (9 % after 99 of 1000 bytes), the writing",
      _lk9["ok"] and _lines9 == [
          "  Mirror: reading the files …", "  Mirror: 2 files to read",
          "  Mirror: reading files … 50 % (1 of 2)", "  Mirror: reading files … 100 % (2 of 2)",
          "  Mirror: packing raw (1 files, 0 MB) …", "  Mirror: raw packed in 3 s — 9 % of the data",
          "  Mirror: packing summary (1 files, 0 MB) …", "  Mirror: summary packed in 3 s — 100 % of the data",
          "  Mirror: writing the container (0 MB) …"])

# the sizes in whole megabytes: 2.5 MB and 3.5 MB (round half to even: 2 and 4), the container of about 6 MB
_P9b = _M4 / "prog9b_src"
shutil.rmtree(_P9b, ignore_errors=True)
(_P9b / "garmin_data" / "raw").mkdir(parents=True)
(_P9b / "garmin_data" / "summary").mkdir(parents=True)
(_P9b / "garmin_data" / "raw" / "a.json").write_bytes(b"\x00" * 2621440)
(_P9b / "garmin_data" / "summary" / "b.json").write_bytes(b"\x00" * 3670016)
_lines9b = []
# the encryption is replaced by blobs of the same length as the data: the sizes in the log lines are what is looked at here
with patch.object(_gc4, "_encrypt_section", side_effect=lambda files, key: b"\x00" * sum(len(b) for b in files.values())):
    _lk9b = _gc4.lock(_P9b, _M4 / "prog9b.gla", "pw", progress=_lines9b.append)
check("lock with a progress callback: the sizes of the sections (2.5 and 3.5 MB: 2 and 4) and of the container (6 MB) are in whole megabytes",
      _lk9b["ok"] and "  Mirror: packing raw (1 files, 2 MB) …" in _lines9b and "  Mirror: packing summary (1 files, 4 MB) …" in _lines9b
      and "  Mirror: writing the container (6 MB) …" in _lines9b)
for _raw_sz, _sum_sz, _want in ((2621440, 3145728, "6 MB"), (1572864, 3145728, "4 MB")):          # 5.5 MB -> 6, 4.5 MB -> 4 (round half to even)
    (_P9b / "garmin_data" / "raw" / "a.json").write_bytes(b"\x00" * _raw_sz)
    (_P9b / "garmin_data" / "summary" / "b.json").write_bytes(b"\x00" * _sum_sz)
    _lines9e = []
    with patch.object(_gc4, "_encrypt_section", side_effect=lambda files, key: b"\x00" * sum(len(b) for b in files.values())):
        _gc4.lock(_P9b, _M4 / "prog9e.gla", "pw", progress=_lines9e.append)
    check(f"lock: a container of {(_raw_sz + _sum_sz) / 1048576} MB says '({_want})' (the divisor is exactly 1,048,576)",
          f"  Mirror: writing the container ({_want}) …" in _lines9e)
_lines9c = []
with patch("garmin_container.time.perf_counter", side_effect=_it9.cycle([1, 4])):
    _got9 = _gc4.fulfill_order(_M4 / "prog9.gla", "pw", {"raw": ["garmin_data/raw/a.json"]}, progress=_lines9c.append)
check("fulfill_order with a progress callback: the section, the number of files wanted and the seconds (3)",
      _got9 == {"garmin_data/raw/a.json": b"r" * 99}
      and _lines9c == ["  Mirror: decrypting raw (1 files wanted) …", "  Mirror: raw decrypted in 3 s"])

# the progress of the file collection: 25 files give a line at the 3rd, 5th, 8th ... 25th
_P9c = _M4 / "prog9c_src"
shutil.rmtree(_P9c, ignore_errors=True)
(_P9c / "garmin_data" / "raw").mkdir(parents=True)
for _i in range(25):
    (_P9c / "garmin_data" / "raw" / f"f{_i:02d}.json").write_bytes(b"x")
_lines9d = []
_gc4._collect_sections(_P9c, progress=_lines9d.append)
check("_collect_sections with a progress callback: 25 files, a line whenever the tenth step grows (12 % at 3 ... 100 % at 25)",
      _lines9d == ["  Mirror: 25 files to read"] + [f"  Mirror: reading files … {p} % ({d} of 25)" for d, p in
                                                    [(3, 12), (5, 20), (8, 32), (10, 40), (13, 52), (15, 60), (18, 72), (20, 80), (23, 92), (25, 100)]])

if _ver4b_added:
    sys.modules.pop("version", None)

summary()
