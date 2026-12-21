#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_personal_writer.py — garmin_personal_writer (the Personal store, v1.7.9.3, block P2a)

Run from the project folder:
    python tests/test_personal_writer.py

Sole owner of garmin_data/personal/raw/ and personal/source/ (one JSON file per day each) and, since block
P2c-1, of the counter file personal/personal_empty_answers.json (sections P2c-1.x). Everything runs in
an isolated temp folder with synthetic days that only mirror the structure of the Personal API answers; the
values are chosen so that a mutant that swaps or drops a rule cannot pass by chance. Shared setup lives in
gla_testenv.py.
"""

import ast
import inspect
import json
import logging
import shutil
import sys
from pathlib import Path
from unittest.mock import patch

from gla_testenv import cfg, _isolated_log_env, _cfg_values  # sets up the environment; must precede garmin_* imports
from support import check, section, summary

import atomic_io as aio  # noqa: E402
import garmin_personal_adapter as ad  # noqa: E402
import garmin_personal_lock as plock  # noqa: E402
import garmin_personal_writer as pw  # noqa: E402
import garmin_quality as quality  # noqa: E402
import garmin_writer as gwr  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # src/ for the maps package (the readers of the day files)
from maps import garmin_health_map as ghm  # noqa: E402

_SRC = Path(__file__).parent.parent
DAY = "2026-12-01"
SENTINEL = "SENTINEL-VALUE-DO-NOT-LEAK-5c2e"


def _tree(root):
    """name -> (mtime, bytes) of every file under root; {} if there is no folder."""
    if not root.exists():
        return {}
    return {p.relative_to(root).as_posix(): (p.stat().st_mtime_ns, p.read_bytes()) for p in sorted(root.rglob("*")) if p.is_file()}


def _bytes(path):
    return path.read_bytes() if path.exists() else None


def _responses(n=5, base=0):
    """Answers with exactly n values (the list items count one each; 0 is a value)."""
    return {"x": list(range(base, base + n))}


def _raw(day=DAY, k=1):
    return {"date": day, "user_summary": {"totalSteps": k}}


class _Cap(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


def _capture(fn):
    """(result, joined log text) of fn(). The suite disables logging globally (gla_testenv); it is switched on for the call only."""
    cap = _Cap()
    logger = logging.getLogger("garmin_personal_writer")
    old, disabled = logger.level, logging.root.manager.disable
    logging.disable(logging.NOTSET)
    logger.setLevel(logging.DEBUG)
    logger.addHandler(cap)
    try:
        result = fn()
    finally:
        logger.removeHandler(cap)
        logger.setLevel(old)
        logging.disable(disabled)
    return result, "\n".join(cap.lines)


with _isolated_log_env("personal_writer") as base, _cfg_values(
        PERSONAL_DIR=base / "personal", PERSONAL_RAW_DIR=base / "personal" / "raw",
        PERSONAL_SOURCE_DIR=base / "personal" / "source"):

    RAW_DIR, SRC_DIR = cfg.PERSONAL_RAW_DIR, cfg.PERSONAL_SOURCE_DIR
    raw_file = RAW_DIR / f"{cfg.PERSONAL_FILE_PREFIX}{DAY}.json"
    src_file = SRC_DIR / f"{cfg.PERSONAL_SOURCE_FILE_PREFIX}{DAY}.json"

    def _fresh():
        shutil.rmtree(cfg.PERSONAL_DIR, ignore_errors=True)

    # ══════════════════════════════════════════════════════════════════════════
    section("P2a.1 names, folders, constants")
    check("schema version is 1", pw.PERSONAL_SCHEMA_VERSION == 1)
    check("P4e the schema version of the counter file is 1, a whole number, apart from the one of the day files (a change is a decision)",
          pw.EMPTY_SCHEMA_VERSION == 1 and type(pw.EMPTY_SCHEMA_VERSION) is int)
    check("results are the four words of the bulk writer", (pw.WRITTEN, pw.UNCHANGED, pw.KEPT, pw.FAILED) == ("written", "unchanged", "kept", "failed"))
    check("the raw file name is the configured prefix + date in personal/raw/", raw_file.name == f"garmin_personal_{DAY}.json" and raw_file.parent == RAW_DIR)
    check("the source file name is the configured source prefix + date in personal/source/",
          src_file.name == f"garmin_personal_source_{DAY}.json" and src_file.parent == SRC_DIR)
    check("the module's paths are the configured ones", pw._raw_path(DAY) == raw_file and pw._source_path(DAY) == src_file)
    check("a date that is no date has no path", pw._raw_path("2026-12-1") is None and pw._source_path("../x") is None and pw._raw_path(None) is None)
    check("a date that is no calendar day has no path (month 13, 30 February, 29 February of a common year, 0000-00-00), a leap day has one",
          all(pw._raw_path(d) is None and pw._source_path(d) is None for d in ("2026-13-45", "2026-02-30", "2026-02-29", "0000-00-00", "2026-00-10"))
          and pw._raw_path("2024-02-29") is not None and pw._source_path("2024-02-29") is not None)
    check("digits of other scripts are no digits of a date (fullwidth, Arabic-Indic): no path",
          pw._raw_path("\uff12\uff10\uff12\uff16-03-05") is None and pw._source_path("\u0662\u0660\u0662\u0666-03-05") is None)
    check("... also with something after the date (a blank, a line break): no path, and the loaders read it as missing",
          pw._raw_path("2026-12-01 ") is None and pw._source_path("2026-12-01\n") is None and pw._raw_path("x2026-12-01") is None
          and pw.load_day("2026-12-01 ") == ("missing", None) and pw.load_source("2026-12-01\n") == ("missing", None))
    check("write_day takes no key or token: date, responses, raw, fetched_at and the switch force (default False, P5a)",
          list(inspect.signature(pw.write_day).parameters) == ["date_str", "responses", "raw", "fetched_at", "force"]
          and inspect.signature(pw.write_day).parameters["force"].default is False)

    # ══════════════════════════════════════════════════════════════════════════
    section("P2a.2 the value count (the measure of 'fewer values')")
    check("None, empty text, empty list and empty dict count nothing; 0 and False are values; containers count by content",
          pw._value_count({"a": 0, "b": False, "c": "", "d": None, "e": [], "f": {}, "g": [0, [None, 1]]}) == 4)
    check("a list of three values is three", pw._value_count([1, 2, 3]) == 3)
    check("a tuple counts like a list", pw._value_count((1, (2, None))) == 2)
    check("a text is one value, an empty text none", pw._value_count("a") == 1 and pw._value_count("") == 0)
    check("nothing at all is zero", pw._value_count({}) == 0 and pw._value_count(None) == 0 and pw._value_count([]) == 0)

    # ══════════════════════════════════════════════════════════════════════════
    section("P2a.3 a new day")
    _fresh()
    responses = {"sleep_day": {"note": "Schlafqualität ü"}, "heartrate_day": {"values": [[1, 60], [2, 61]]}}
    raw = {"date": DAY, "heart_rates": {"values": [[1, 60], [2, 61]]}}
    order = []
    real_write = pw._write_atomic

    def _spy(dst, payload):
        order.append(Path(dst).name)
        return real_write(dst, payload)

    with patch.object(pw, "_write_atomic", side_effect=_spy):
        res = pw.write_day(DAY, responses, raw, fetched_at="2026-12-02T08:15:30")
    check("a new day is written", res == pw.WRITTEN and raw_file.exists() and src_file.exists())
    check("the source file is written first, then the raw file", order == [src_file.name, raw_file.name])
    sdoc, rdoc = json.loads(src_file.read_text(encoding="utf-8")), json.loads(raw_file.read_text(encoding="utf-8"))
    check("source head: date, schema version, generator, origin, fetch time",
          (sdoc["date"], sdoc["schema_version"], sdoc["generated_by"], sdoc["origin"], sdoc["fetched_at"])
          == (DAY, 1, "garmin_personal_writer", "personal_api", "2026-12-02T08:15:30"))
    check("raw head: the same head", (rdoc["date"], rdoc["schema_version"], rdoc["generated_by"], rdoc["origin"], rdoc["fetched_at"])
          == (DAY, 1, "garmin_personal_writer", "personal_api", "2026-12-02T08:15:30"))
    check("the answers are stored unchanged in 'responses' and nothing else is in the source file besides the head",
          sdoc["responses"] == responses and set(sdoc) == {"date", "schema_version", "generated_by", "origin", "fetched_at", "responses"})
    check("the raw day is stored unchanged in 'raw' and nothing else is in the raw file besides the head",
          rdoc["raw"] == raw and set(rdoc) == {"date", "schema_version", "generated_by", "origin", "fetched_at", "raw"})
    text = src_file.read_text(encoding="utf-8")
    check("the JSON is compact and keeps non-ASCII characters", "\n" not in text and ", " not in text and ": " not in text and "Schlafqualität ü" in text)
    check("the loaders return exactly what is in the files", pw.load_source(DAY) == ("ok", sdoc) and pw.load_day(DAY) == ("ok", rdoc))
    check("no temporary file is left behind", not list(SRC_DIR.glob("*.tmp")) and not list(RAW_DIR.glob("*.tmp")))

    _fresh()
    _modes = []
    _real_aio_write = aio.write_atomic

    def _spy_aio(dst, payload, **kw):
        _modes.append((Path(dst).name, kw.get("fsync"), kw.get("attempts"), kw.get("pause_s")))
        return _real_aio_write(dst, payload, **kw)

    with patch.object(aio, "write_atomic", side_effect=_spy_aio):
        pw.write_day(DAY, responses, raw)
    check("both files go through atomic_io.write_atomic with soft fsync and the retry of the other writers",
          _modes == [(src_file.name, aio.FSYNC_SOFT, aio.REPLACE_ATTEMPTS, aio.REPLACE_PAUSE_S),
                     (raw_file.name, aio.FSYNC_SOFT, aio.REPLACE_ATTEMPTS, aio.REPLACE_PAUSE_S)])

    _fresh()
    pw.write_day(DAY, responses, raw)
    stamp = pw.load_day(DAY)[1]["fetched_at"]
    check("fetched_at defaults to the local time without time zone, to the second",
          len(stamp) == 19 and stamp[10] == "T" and "+" not in stamp and "Z" not in stamp and stamp == pw.load_source(DAY)[1]["fetched_at"])

    # ══════════════════════════════════════════════════════════════════════════
    section("P2a.4 the same day again")
    _fresh()
    pw.write_day(DAY, responses, raw, fetched_at="2026-12-02T08:15:30")
    before = _tree(cfg.PERSONAL_DIR)
    res = pw.write_day(DAY, responses, raw, fetched_at="2026-12-03T09:00:00")
    check("the same content again writes nothing (not even another fetch time)", res == pw.UNCHANGED and _tree(cfg.PERSONAL_DIR) == before)
    res = pw.write_day(DAY, {"sleep_day": {"note": "Schlafqualität ü"}, "heartrate_day": {"values": ((1, 60), (2, 61))}}, raw)
    check("a tuple where the file holds a list is the same content (compared as JSON)", res == pw.UNCHANGED and _tree(cfg.PERSONAL_DIR) == before)

    # ══════════════════════════════════════════════════════════════════════════
    section("P2a.5 the source rule — never replaced by fewer values")
    _fresh()
    pw.write_day(DAY, _responses(5), _raw(k=1), fetched_at="2026-12-02T08:00:00")
    stored = _tree(cfg.PERSONAL_DIR)
    res = pw.write_day(DAY, _responses(4), _raw(k=2))
    check("fewer values: the stored day stays, and the raw day is not replaced either", res == pw.KEPT and _tree(cfg.PERSONAL_DIR) == stored)
    res = pw.write_day(DAY, {"x": [0, 1, 2, 3], "y": [None, "", [], {}, None, None, None]}, _raw(k=2))
    check("more empty entries do not make the answers bigger (kept)", res == pw.KEPT and _tree(cfg.PERSONAL_DIR) == stored)
    res = pw.write_day(DAY, {"x": [0, 1, 2, 3]}, _raw(k=2))
    check("fewer values in a smaller list of the same kind is kept as well", res == pw.KEPT and _tree(cfg.PERSONAL_DIR) == stored)
    res = pw.write_day(DAY, _responses(5, base=10), _raw(k=2), fetched_at="2026-12-03T08:00:00")
    s2 = json.loads(src_file.read_text(encoding="utf-8"))
    check("as many values with another content: the new answers replace the stored ones (and the raw day follows)",
          res == pw.WRITTEN and s2["responses"] == _responses(5, base=10) and s2["fetched_at"] == "2026-12-03T08:00:00"
          and json.loads(raw_file.read_text(encoding="utf-8"))["raw"] == _raw(k=2))
    res = pw.write_day(DAY, _responses(6, base=20), _raw(k=3))
    check("more values replace the stored ones", res == pw.WRITTEN and json.loads(src_file.read_text(encoding="utf-8"))["responses"] == _responses(6, base=20))
    _fresh()
    pw.write_day(DAY, {"x": [0, False, 0.0]}, _raw())
    res = pw.write_day(DAY, {"x": [1, 2]}, _raw(k=2))
    check("0, False and 0.0 are values: three of them are more than two", res == pw.KEPT)
    _fresh()
    pw.write_day(DAY, {"x": [1, 2]}, _raw())
    res = pw.write_day(DAY, {"x": [0, False, 0.0]}, _raw(k=2))
    check("... and three of them replace two", res == pw.WRITTEN)

    # ══════════════════════════════════════════════════════════════════════════
    section("P2a.6 the raw day follows the source file")
    _fresh()
    pw.write_day(DAY, _responses(5), _raw(k=1), fetched_at="2026-12-02T08:00:00")
    s_before = _tree(SRC_DIR)
    res = pw.write_day(DAY, _responses(5), _raw(k=7), fetched_at="2026-12-03T08:00:00")
    check("the answers are unchanged but the raw day differs (a changed adapter): only the raw file is written",
          res == pw.WRITTEN and _tree(SRC_DIR) == s_before and json.loads(raw_file.read_text(encoding="utf-8"))["raw"] == _raw(k=7)
          and json.loads(raw_file.read_text(encoding="utf-8"))["fetched_at"] == "2026-12-03T08:00:00")
    raw_file.unlink()
    res = pw.write_day(DAY, _responses(5), _raw(k=7))
    check("a missing raw file is made good by the next run, the source file stays", res == pw.WRITTEN and raw_file.exists() and _tree(SRC_DIR) == s_before)
    src_file.unlink()
    res = pw.write_day(DAY, _responses(5), _raw(k=7))
    check("a missing source file is written again, the raw day stays when it is the same",
          res == pw.WRITTEN and src_file.exists() and json.loads(raw_file.read_text(encoding="utf-8"))["raw"] == _raw(k=7))

    _fresh()

    def _fail_on(name_part):
        def _w(dst, payload):
            if name_part in Path(dst).name:
                raise OSError("simulated disk error")
            return real_write(dst, payload)
        return _w

    with patch.object(pw, "_write_atomic", side_effect=_fail_on("garmin_personal_" + DAY)):
        (res, logtext) = _capture(lambda: pw.write_day(DAY, _responses(5), _raw()))
    check("the raw file fails after the source file: failed, the source file stays, no raw file", res == pw.FAILED and src_file.exists() and not raw_file.exists())
    check("... and the message says where it failed", "at the raw file (the source file of the day is written)" in logtext)
    s_after = _tree(SRC_DIR)
    res = pw.write_day(DAY, _responses(5), _raw())
    check("the next run writes only the raw file", res == pw.WRITTEN and raw_file.exists() and _tree(SRC_DIR) == s_after)
    _fresh()
    with patch.object(pw, "_write_atomic", side_effect=_fail_on("garmin_personal_source_")):
        res = pw.write_day(DAY, _responses(5), _raw())
    check("the source file fails: failed and nothing is written (no raw file without its answers)",
          res == pw.FAILED and not src_file.exists() and not raw_file.exists())

    # ══════════════════════════════════════════════════════════════════════════
    section("P2a.7 refused days — nothing is written")
    _fresh()
    bad_dates = ["2026-12-1", "../2026-12-01", "20261201", "2026-12-01 ", "", None, 20261201, "2026-12-01\n",
                 "2026-13-45", "0000-00-00", "2026-02-30", "2026-02-29", "\uff12\uff10\uff12\uff16-03-05", "\u0662\u0660\u0662\u0666-03-05"]
    for d in bad_dates:
        check(f"date {d!r} is refused", pw.write_day(d, _responses(), _raw()) == pw.FAILED)
    for label, resp in (("None", None), ("a list", [1, 2]), ("a text", "x"), ("an int key", {1: [1]}), ("no value at all", {}),
                        ("only empty values", {"a": None, "b": [], "c": "", "d": {}})):
        check(f"answers: {label} are refused", pw.write_day(DAY, resp, _raw()) == pw.FAILED)
    for label, rw in (("None", None), ("a list", [DAY]), ("another date", _raw(day="2026-12-02")), ("no date", {"user_summary": {"a": 1}}),
                      ("only the date", {"date": DAY}), ("only empty values besides the date", {"date": DAY, "a": None, "b": {}})):
        check(f"raw day: {label} is refused", pw.write_day(DAY, _responses(), rw) == pw.FAILED)
    for label, stamp in (("empty", ""), ("a number", 5)):
        check(f"fetched_at {label} is refused", pw.write_day(DAY, _responses(), _raw(), fetched_at=stamp) == pw.FAILED)
    cyc = {}
    cyc["self"] = cyc
    for label, resp, rw in (
            ("NaN in the answers", {"a": [1, float("nan")]}, _raw()),
            ("Infinity in the answers", {"a": {"b": float("inf")}}, _raw()),
            ("-Infinity in the raw day", _responses(), {"date": DAY, "a": [float("-inf")]}),
            ("NaN in the raw day", _responses(), {"date": DAY, "a": {"b": float("nan")}}),
            ("a cycle in the answers", {"a": cyc}, _raw()),
            ("a set in the answers", {"a": {1, 2}}, _raw()),
            ("bytes in the raw day", _responses(), {"date": DAY, "a": b"x"}),
            ("an object in the answers", {"a": object()}, _raw())):
        check(f"{label} is refused", pw.write_day(DAY, resp, rw) == pw.FAILED)
    check("not even the folders are created by any refusal", not cfg.PERSONAL_DIR.exists())
    res, logtext = _capture(lambda: pw.write_day(DAY, {"a": float("nan"), "secret": SENTINEL}, _raw()))
    check("a refusal for NaN logs a warning without any value of the day", res == pw.FAILED and "NaN" not in logtext and "nan" not in logtext.lower().replace("cannot", "")
          and SENTINEL not in logtext and "ValueError" in logtext)
    pw.write_day(DAY, _responses(5), _raw(k=1), fetched_at="2026-12-02T08:00:00")
    stored = _tree(cfg.PERSONAL_DIR)
    check("a refused update leaves a stored day exactly as it is",
          pw.write_day(DAY, {"x": list(range(9)) + [float("nan")]}, _raw(k=5)) == pw.FAILED and _tree(cfg.PERSONAL_DIR) == stored)

    # ══════════════════════════════════════════════════════════════════════════
    section("P2a.8 states of the stored files")
    _fresh()
    pw.write_day(DAY, _responses(5), _raw(k=1), fetched_at="2026-12-02T08:00:00")
    stored = _tree(cfg.PERSONAL_DIR)

    src_file.write_bytes(b"{ this is not json")
    check("a damaged source file reads as 'damaged'", pw.load_source(DAY) == ("damaged", None))
    res = pw.write_day(DAY, _responses(2), _raw(k=1))
    check("a damaged source file is replaced (even by fewer values: there is nothing to keep)", res == pw.WRITTEN and pw.load_source(DAY)[0] == "ok")
    raw_file.write_text("[1, 2]", encoding="utf-8")
    check("a raw file that is JSON but no object reads as 'damaged'", pw.load_day(DAY) == ("damaged", None))
    res = pw.write_day(DAY, _responses(2), _raw(k=4))
    check("a damaged raw file is replaced", res == pw.WRITTEN and json.loads(raw_file.read_text(encoding="utf-8"))["raw"] == _raw(k=4))
    check("a missing day reads as 'missing'", pw.load_day("2026-12-09") == ("missing", None) and pw.load_source("2026-12-09") == ("missing", None))
    check("a date that is no date reads as 'missing' (no path is built)", pw.load_day("x") == ("missing", None) and pw.load_source(None) == ("missing", None))

    _fresh()
    pw.write_day(DAY, _responses(5), _raw(k=1), fetched_at="2026-12-02T08:00:00")
    stored = _tree(cfg.PERSONAL_DIR)
    real_read = Path.read_text

    def _read_failing(part):
        def _r(self, *a, **kw):
            if part in self.name:
                raise PermissionError("locked")
            return real_read(self, *a, **kw)
        return _r

    for label, part in (("the source file", "garmin_personal_source_"), ("the raw file", "garmin_personal_" + DAY)):
        with patch.object(Path, "read_text", _read_failing(part)):
            (res, logtext) = _capture(lambda: pw.write_day(DAY, _responses(8, base=50), _raw(k=9)))
        check(f"{label} cannot be read: failed, and nothing is written", res == pw.FAILED and _tree(cfg.PERSONAL_DIR) == stored)
        check(f"... {label}: the message names the way out", "cannot be read" in logtext)
    with patch.object(Path, "read_text", _read_failing("garmin_personal_source_")):
        check("an unreadable source file reads as 'unreadable' (not 'damaged')", pw.load_source(DAY) == ("unreadable", None))

    for label, doc_edit in (
            ("source only", {src_file: 2}), ("raw only", {raw_file: 2}), ("both", {src_file: 7, raw_file: 7})):
        _fresh()
        pw.write_day(DAY, _responses(5), _raw(k=1), fetched_at="2026-12-02T08:00:00")
        for f, v in doc_edit.items():
            d = json.loads(f.read_text(encoding="utf-8"))
            d["schema_version"] = v
            f.write_text(json.dumps(d), encoding="utf-8")
        stored = _tree(cfg.PERSONAL_DIR)
        res = pw.write_day(DAY, _responses(9, base=30), _raw(k=9))
        check(f"a newer schema ({label}) is never replaced, even by more values: kept, nothing written",
              res == pw.KEPT and _tree(cfg.PERSONAL_DIR) == stored)

    for label, bad in (("a text", "1"), ("a bool", True), ("none", None), ("a float", 1.0)):
        _fresh()
        pw.write_day(DAY, _responses(5), _raw(k=1), fetched_at="2026-12-02T08:00:00")
        d = json.loads(src_file.read_text(encoding="utf-8"))
        d["schema_version"] = bad
        src_file.write_text(json.dumps(d), encoding="utf-8")
        res = pw.write_day(DAY, _responses(5), _raw(k=1))
        check(f"a stored schema version that is {label} is not a version: the file is replaced",
              res == pw.WRITTEN and pw.load_source(DAY)[1]["schema_version"] == 1)
    _fresh()
    pw.write_day(DAY, _responses(5), _raw(k=1))
    d = json.loads(src_file.read_text(encoding="utf-8"))
    d["schema_version"] = 0
    src_file.write_text(json.dumps(d), encoding="utf-8")
    res = pw.write_day(DAY, _responses(5), _raw(k=1))
    check("an older schema with the same content is written again (version 1 afterwards)", res == pw.WRITTEN and pw.load_source(DAY)[1]["schema_version"] == 1)
    d = json.loads(src_file.read_text(encoding="utf-8"))
    d["responses"] = [1, 2, 3]
    src_file.write_text(json.dumps(d), encoding="utf-8")
    res = pw.write_day(DAY, _responses(1), _raw(k=1))
    check("stored answers that are no dict are replaced, whatever they hold", res == pw.WRITTEN and pw.load_source(DAY)[1]["responses"] == _responses(1))

    # ══════════════════════════════════════════════════════════════════════════
    section("P2a.9 lists")
    _fresh()
    check("no folder: both lists are empty and nothing is created", pw.list_days() == [] and pw.list_source_days() == [] and not cfg.PERSONAL_DIR.exists())
    for dd in ("2026-12-03", "2026-12-01", "2026-12-02"):
        pw.write_day(dd, _responses(2), _raw(day=dd))
    (RAW_DIR / "garmin_personal_notadate.json").write_text("{}", encoding="utf-8")
    (RAW_DIR / "garmin_personal_2026-13-45.json").write_text("{}", encoding="utf-8")
    (SRC_DIR / "garmin_personal_source_2026-02-30.json").write_text("{}", encoding="utf-8")
    (RAW_DIR / "garmin_personal_2026-12-04.json.tmp").write_text("{}", encoding="utf-8")
    (RAW_DIR / "garmin_personal_source_2026-12-05.json").write_text("{}", encoding="utf-8")
    (RAW_DIR / "readme.txt").write_text("x", encoding="utf-8")
    (SRC_DIR / "garmin_personal_2026-12-06.json").write_text("{}", encoding="utf-8")
    check("list_days: sorted dates, names only (no other file, no .tmp, no source name taken for a day)",
          pw.list_days() == ["2026-12-01", "2026-12-02", "2026-12-03"])
    check("list_source_days: sorted dates of the source folder, only its own names", pw.list_source_days() == ["2026-12-01", "2026-12-02", "2026-12-03"])
    (RAW_DIR / "garmin_personal_2026-12-01.json").write_bytes(b"\xff\xfe damaged")
    check("a damaged file is listed (nothing is read)", "2026-12-01" in pw.list_days())
    with patch.object(Path, "glob", side_effect=OSError("no access")):
        check("a folder that cannot be listed gives an empty list", pw.list_days() == [] and pw.list_source_days() == [])
    check("the source prefix cannot be taken for a raw day name (what is left of it is no date)",
          not pw._DATE_RE.fullmatch(f"{cfg.PERSONAL_SOURCE_FILE_PREFIX}2026-12-01"[len(cfg.PERSONAL_FILE_PREFIX):]))

    # ══════════════════════════════════════════════════════════════════════════
    section("P2a.10 never raises, real atomic_io failures")
    _fresh()
    pw.write_day(DAY, _responses(5), _raw(k=1), fetched_at="2026-12-02T08:00:00")
    stored = _tree(cfg.PERSONAL_DIR)
    with patch.object(aio.time, "sleep"), patch("os.replace", side_effect=PermissionError("locked")) as rep:
        res = pw.write_day(DAY, _responses(8, base=40), _raw(k=2))
    check("a locked file is tried again (five attempts), then failed; the stored day and the folder stay as they were",
          res == pw.FAILED and rep.call_count == aio.REPLACE_ATTEMPTS and _tree(cfg.PERSONAL_DIR) == stored)
    with patch.object(pw, "_write_atomic", side_effect=RuntimeError("anything")):
        check("any other exception is failed too", pw.write_day(DAY, _responses(8, base=40), _raw(k=2)) == pw.FAILED)
    with patch.object(pw, "load_source", side_effect=RuntimeError("anything")):
        check("an exception while reading is failed too", pw.write_day(DAY, _responses(8, base=40), _raw(k=2)) == pw.FAILED)

    # ══════════════════════════════════════════════════════════════════════════
    section("P2a.11 the adapter's raw day, end to end; nothing outside the store is written")
    _fresh()
    answers = {
        "dailysummaries_v2": {"data": [{"calendarDate": DAY, "movement": {"steps": {"value": 7321, "goal": 9100}},
                                        "calories": {"burnedTotal": 2413, "burnedActive": 587},
                                        "heartRate": {"restingValue": 51}}]},
        "heartrate_day": {"heartRateValues": [[1700000000000, 60], [1700000060000, 61]]},
        "sleep_day": {"sleepTimeSeconds": 25000},
    }
    built = ad.build_raw(DAY, answers)
    res = pw.write_day(DAY, answers, built, fetched_at="2026-12-02T08:00:00")
    check("the answers and the adapter's raw day are written", res == pw.WRITTEN)
    check("the stored answers are the answers", pw.load_source(DAY)[1]["responses"] == answers)
    check("the stored raw day is the adapter's raw day", pw.load_day(DAY)[1]["raw"] == built)
    check("the same call again is unchanged", pw.write_day(DAY, answers, ad.build_raw(DAY, answers)) == pw.UNCHANGED)
    check("only the personal store was written (raw/, source/, summary/, bulk/ and the quality log are not touched)",
          sorted(p.name for p in base.iterdir()) == ["log", "personal"] and not list((base / "log").iterdir()))

    # ══════════════════════════════════════════════════════════════════════════
    section("P2a.12 the module itself")
    tree = ast.parse((_SRC / "garmin" / "garmin_personal_writer.py").read_text(encoding="utf-8"))
    top = [n.split(".")[0] for node in tree.body
           for n in ([a.name for a in node.names] if isinstance(node, ast.Import)
                     else [node.module] if isinstance(node, ast.ImportFrom) and node.module else [])]
    check("module level: standard library, atomic_io and garmin_density only (both leaf modules, both used)",
          set(top) <= set(__import__("sys").stdlib_module_names) | {"atomic_io", "garmin_density"} and {"atomic_io", "garmin_density"} <= set(top))
    forbidden_calls = {"write_text", "write_bytes", "replace", "rename", "unlink", "mkdir", "rmdir", "open", "remove", "makedirs"}
    lock_fn = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "lock_path"]
    in_lock_fn = {id(c) for n in lock_fn for c in ast.walk(n)}
    found = sorted({(n.func.attr if isinstance(n.func, ast.Attribute) else n.func.id) for n in ast.walk(tree)
                    if isinstance(n, ast.Call) and isinstance(n.func, (ast.Attribute, ast.Name))
                    and id(n) not in in_lock_fn
                    and (n.func.attr if isinstance(n.func, ast.Attribute) else n.func.id) in forbidden_calls})
    check("no direct file writing in the module: every write goes through atomic_io (the one exception is the folder made in lock_path)", found == [])
    lock_calls = sorted((c.func.attr if isinstance(c.func, ast.Attribute) else c.func.id) for fn in lock_fn for c in ast.walk(fn)
                        if isinstance(c, ast.Call) and isinstance(c.func, (ast.Attribute, ast.Name)))
    check("lock_path makes the folder personal/ and nothing else (one mkdir, no file is written)", len(lock_fn) == 1 and lock_calls == ["mkdir"])
    check("the guard looks at something (aio.write_atomic is called)",
          any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "write_atomic" for n in ast.walk(tree)))

    # ══════════════════════════════════════════════════════════════════════════
    #  P2c-1 — the counter file (empty answers per day)
    # ══════════════════════════════════════════════════════════════════════════
    CNT = cfg.PERSONAL_DIR / cfg.PERSONAL_EMPTY_FILE_NAME
    D1, D2 = "2026-11-30", "2026-11-29"

    def _put(content):
        CNT.parent.mkdir(parents=True, exist_ok=True)
        CNT.write_bytes(content if isinstance(content, bytes) else json.dumps(content).encode("utf-8"))

    def _doc():
        return json.loads(CNT.read_text(encoding="utf-8"))

    section("P2c-1.1 name, place, empty state")
    _fresh()
    check("the counter file is personal_empty_answers.json in the root of the store, inside the isolated test folder",
          CNT.name == "personal_empty_answers.json" and CNT.parent == cfg.PERSONAL_DIR and base in CNT.parents)
    check("the module builds the same path when it is used", pw._empty_path() == CNT)
    check("the counter file name is a plain name (no folder part), not a day file name",
          cfg.PERSONAL_EMPTY_FILE_NAME == Path(cfg.PERSONAL_EMPTY_FILE_NAME).name
          and not cfg.PERSONAL_EMPTY_FILE_NAME.startswith(cfg.PERSONAL_FILE_PREFIX))
    res, text = _capture(pw.load_empty_answers)
    check("no file: no counters, no message", res == {} and text == "")
    check("loading creates nothing", not cfg.PERSONAL_DIR.exists())
    check("reset on a missing file is False, writes nothing, creates nothing, no message",
          _capture(lambda: pw.reset_empty_answer(D1)) == (False, "") and not cfg.PERSONAL_DIR.exists())

    section("P2c-1.2 record, load, reset")
    _fresh()
    seen = []
    real_write = pw._write_atomic
    with patch.object(pw, "_write_atomic", side_effect=lambda dst, payload: (seen.append(Path(dst)), real_write(dst, payload))[1]):
        first = pw.record_empty_answer(DAY)
    check("the first empty answer of a day counts 1", first == 1)
    check("it is written through the atomic write to the counter file only", seen == [CNT])
    check("the file holds the head and the entry in the shape of the quality log",
          _doc() == {"schema_version": 1, "days": {DAY: {"empty_answers": 1}}})
    check("the second one counts 2, a third counts 3 (one more each time)",
          pw.record_empty_answer(DAY) == 2 and pw.record_empty_answer(DAY) == 3)
    check("another day counts on its own", pw.record_empty_answer(D1) == 1 and pw.record_empty_answer(DAY) == 4)
    check("load gives every counter as an entry", pw.load_empty_answers() == {DAY: {"empty_answers": 4}, D1: {"empty_answers": 1}})
    check("the days are sorted in the file", list(_doc()["days"]) == [D1, DAY])
    check("only the counter file is in the store folder (no raw/ and no source/ made by it, no .tmp left)",
          sorted(p.name for p in cfg.PERSONAL_DIR.iterdir()) == [CNT.name])
    got = pw.load_empty_answers()
    got[DAY]["empty_answers"] = 99
    got["2000-01-01"] = {"empty_answers": 1}
    check("the dict load returns is a copy", pw.load_empty_answers() == {DAY: {"empty_answers": 4}, D1: {"empty_answers": 1}})
    check("the day lists do not see the counter file", pw.list_days() == [] and pw.list_source_days() == [])
    check("a written day and the counters live side by side",
          pw.write_day(DAY, _responses(), _raw(), fetched_at="2026-12-02T08:00:00") == pw.WRITTEN
          and pw.list_days() == [DAY] and pw.list_source_days() == [DAY] and pw.load_empty_answers()[DAY] == {"empty_answers": 4})
    check("a day write does not touch the counter file", pw.load_empty_answers() == {DAY: {"empty_answers": 4}, D1: {"empty_answers": 1}})
    check("reset removes the entry of the day and returns True", pw.reset_empty_answer(DAY) is True
          and pw.load_empty_answers() == {D1: {"empty_answers": 1}})
    before = _tree(cfg.PERSONAL_DIR)
    check("reset of a day without an entry is False and writes nothing (not even the time stamp)",
          pw.reset_empty_answer(DAY) is False and _tree(cfg.PERSONAL_DIR) == before)
    check("after a reset the day counts from 1 again", pw.record_empty_answer(DAY) == 1)
    check("the last entry removed leaves a valid file with no days",
          pw.reset_empty_answer(DAY) is True and pw.reset_empty_answer(D1) is True
          and _doc() == {"schema_version": 1, "days": {}} and pw.load_empty_answers() == {})

    section("P2c-1.3 a date that is no date")
    _fresh()
    pw.record_empty_answer(DAY)
    before = _tree(cfg.PERSONAL_DIR)
    bad_dates = ["2026-13-01", "2026-02-30", "2026-12-1", f"{DAY} ", None, 20261201, SENTINEL]
    check("record refuses each: None, nothing written",
          all(pw.record_empty_answer(d) is None for d in bad_dates) and _tree(cfg.PERSONAL_DIR) == before)
    check("reset refuses each: None, nothing written",
          all(pw.reset_empty_answer(d) is None for d in bad_dates) and _tree(cfg.PERSONAL_DIR) == before)
    _res, text = _capture(lambda: (pw.record_empty_answer(SENTINEL), pw.reset_empty_answer(SENTINEL)))
    check("the refusal is logged, without the value that was passed", "refused" in text and SENTINEL not in text)

    section("P2c-1.4 a damaged file")
    shapes = [b"{not json", b"[1, 2]", b"\xff\xfe", json.dumps({"schema_version": 1}).encode("utf-8"),
              json.dumps({"schema_version": 1, "days": [1]}).encode("utf-8"),
              json.dumps({"schema_version": 0, "days": {}}).encode("utf-8"),
              json.dumps({"schema_version": -3, "days": {}}).encode("utf-8"),
              json.dumps({"days": {DAY: {"empty_answers": 2}}}).encode("utf-8")]
    ok_all = True
    for shape in shapes:
        _fresh()
        _put(shape)
        res, text = _capture(pw.load_empty_answers)
        ok_all = ok_all and res == {} and "damaged" in text
    check("every damaged shape reads as no counters, with a message", ok_all)
    _fresh()
    _put(b"{not json")
    before = _tree(cfg.PERSONAL_DIR)
    res, text = _capture(lambda: pw.reset_empty_answer(DAY))
    check("reset on a damaged file is False and leaves it as it is", res is False and _tree(cfg.PERSONAL_DIR) == before)
    check("record on a damaged file replaces it and counts 1",
          pw.record_empty_answer(DAY) == 1 and _doc() == {"schema_version": 1, "days": {DAY: {"empty_answers": 1}}})
    _fresh()
    _put({"schema_version": 1, "days": {DAY: {"empty_answers": 2}}})
    check("a file of this schema is not damaged (no message)", _capture(pw.load_empty_answers) == ({DAY: {"empty_answers": 2}}, ""))

    section("P2c-1.5 an unreadable file (an I/O error: the file may be fine)")
    _fresh()
    _put({"schema_version": 1, "days": {DAY: {"empty_answers": 2}}})
    before = _tree(cfg.PERSONAL_DIR)
    real_read = Path.read_text

    def _locked(self, *a, **k):
        if self.name == cfg.PERSONAL_EMPTY_FILE_NAME:
            raise PermissionError("locked for a moment")
        return real_read(self, *a, **k)

    with patch.object(Path, "read_text", _locked):
        res_load, text_load = _capture(pw.load_empty_answers)
        res_rec, text_rec = _capture(lambda: pw.record_empty_answer(D1))
        res_rst, text_rst = _capture(lambda: pw.reset_empty_answer(DAY))
    check("load gives no counters and says why", res_load == {} and "I/O error" in text_load)
    check("record writes nothing and returns None (the intact file is not overwritten)",
          res_rec is None and _tree(cfg.PERSONAL_DIR) == before and "unreadable" in text_rec)
    check("reset writes nothing and returns None", res_rst is None and "unreadable" in text_rst)
    check("when the file can be read again, the counter is still there", pw.load_empty_answers() == {DAY: {"empty_answers": 2}})

    section("P2c-1.6 a file of a newer schema is read, never written")
    _fresh()
    newer = {"schema_version": 2, "days": {DAY: {"empty_answers": 5, "extra": 1}, "junk": 1}, "other": [1]}
    _put(newer)
    before = _tree(cfg.PERSONAL_DIR)
    res, text = _capture(pw.load_empty_answers)
    check("the readable entries are read, with a message", res == {DAY: {"empty_answers": 5}} and "newer schema" in text)
    check("a given-up day stays given up with a newer file",
          quality.should_catch_up(res.get(DAY), cfg.EMPTY_ANSWER_LIMIT) is False)
    check("record returns None and does not touch the file", _capture(lambda: pw.record_empty_answer(D1))[0] is None
          and _tree(cfg.PERSONAL_DIR) == before)
    check("reset returns None and does not touch the file", _capture(lambda: pw.reset_empty_answer(DAY))[0] is None
          and _tree(cfg.PERSONAL_DIR) == before)
    _fresh()
    _put({"schema_version": 9, "something": "else"})
    before = _tree(cfg.PERSONAL_DIR)
    check("a newer file of a quite different shape reads as no counters and is not replaced by record",
          _capture(pw.load_empty_answers)[0] == {} and pw.record_empty_answer(DAY) is None and _tree(cfg.PERSONAL_DIR) == before)

    section("P2c-1.6b a schema_version that is no whole number: read, never written (Maintainer 2026-12-05)")
    odd_versions = ["1", "2", 1.0, 2.0, True, False, None, [1], {"v": 1}]
    all_read = all_none = all_same = all_said = True
    for odd in odd_versions:
        _fresh()
        _put({"schema_version": odd, "days": {DAY: {"empty_answers": 2}}, "note": "kept"})
        before = _tree(cfg.PERSONAL_DIR)
        res, text = _capture(pw.load_empty_answers)
        all_read = all_read and res == {DAY: {"empty_answers": 2}}
        all_said = all_said and "schema_version" in text and type(odd).__name__ in text
        all_none = all_none and pw.record_empty_answer(D1) is None and pw.reset_empty_answer(DAY) is None
        all_same = all_same and _tree(cfg.PERSONAL_DIR) == before
    check("for each of text, float, bool, None, list and dict as version the readable entries are read, with a message that names the type",
          all_read and all_said)
    check("... record and reset return None and the file is not touched (not even its extra key)", all_none and all_same)
    _fresh()
    _put({"schema_version": "1", "elsewhere": [1]})
    before = _tree(cfg.PERSONAL_DIR)
    check("an unknown version with no days at all reads as no counters and is not replaced by record",
          _capture(pw.load_empty_answers)[0] == {} and pw.record_empty_answer(DAY) is None and _tree(cfg.PERSONAL_DIR) == before)
    _fresh()
    _put({"schema_version": SENTINEL, "days": {}})
    res, text = _capture(lambda: (pw.load_empty_answers(), pw.record_empty_answer(DAY), pw.reset_empty_answer(DAY)))
    check("the message names the type of the version, not its value", "str" in text and SENTINEL not in text)
    replaced = True
    for no_sign in ({"days": {DAY: {"empty_answers": 2}}}, {"schema_version": 0, "days": {DAY: {"empty_answers": 2}}},
                    {"schema_version": -1, "days": {}}):
        _fresh()
        _put(no_sign)
        replaced = replaced and pw.record_empty_answer(DAY) == 1 and _doc() == {"schema_version": 1, "days": {DAY: {"empty_answers": 1}}}
    check("a file without a schema_version or with a whole version below 1 is still damaged and is replaced (no sign of a future format)",
          replaced)

    section("P2c-1.7 invalid entries are ignored")
    _fresh()
    _put({"schema_version": 1, "days": {
        DAY: {"empty_answers": True}, "2026-11-01": {"empty_answers": 0}, "2026-11-02": {"empty_answers": -1},
        "2026-11-03": {"empty_answers": "2"}, "2026-11-04": 3, "2026-13-01": {"empty_answers": 1},
        "2026-11-05": {"empty_answers": 2}, "2026-11-06": {"empty_answers": 2.0}, "2026-11-07": {},
        "2026-11-08": None, "x": {"empty_answers": 4}}})
    check("only the valid entry is read", pw.load_empty_answers() == {"2026-11-05": {"empty_answers": 2}})
    check("the next record drops the invalid entries and keeps the valid one",
          pw.record_empty_answer(DAY) == 1 and _doc()["days"] == {DAY: {"empty_answers": 1}, "2026-11-05": {"empty_answers": 2}})

    section("P2c-1.8 the rule 'an invalid counter is 0' equals the quality log's (table)")
    values = [None, "x", [], {}, {"x": 1}, {"empty_answers": 0}, {"empty_answers": 1}, {"empty_answers": 2},
              {"empty_answers": 3}, {"empty_answers": 10 ** 6}, {"empty_answers": True}, {"empty_answers": False},
              {"empty_answers": -1}, {"empty_answers": "2"}, {"empty_answers": 2.0}, {"empty_answers": 1.5},
              {"empty_answers": None}]
    same_count = same_decision = True
    for value in values:
        _fresh()
        _put({"schema_version": 1, "days": {DAY: value}})
        entry = pw.load_empty_answers().get(DAY)
        count = entry["empty_answers"] if entry else 0
        same_count = same_count and count == quality.empty_answer_count(value)
        same_decision = same_decision and quality.should_catch_up(entry, cfg.EMPTY_ANSWER_LIMIT) == quality.should_catch_up(value, cfg.EMPTY_ANSWER_LIMIT)
    check("the counter read from the file equals quality.empty_answer_count for every value of the table", same_count)
    check("the decision 'catch this day up?' equals quality.should_catch_up for every value of the table", same_decision)
    _fresh()
    check("one empty answer: still tried; two (the limit): given up; reset: tried again",
          pw.record_empty_answer(DAY) == 1 and quality.should_catch_up(pw.load_empty_answers().get(DAY), cfg.EMPTY_ANSWER_LIMIT) is True
          and pw.record_empty_answer(DAY) == 2 and quality.should_catch_up(pw.load_empty_answers().get(DAY), cfg.EMPTY_ANSWER_LIMIT) is False
          and pw.reset_empty_answer(DAY) is True and quality.should_catch_up(pw.load_empty_answers().get(DAY), cfg.EMPTY_ANSWER_LIMIT) is True)

    section("P2c-1.9 failures never raise")
    _fresh()
    pw.record_empty_answer(DAY)
    before = _tree(cfg.PERSONAL_DIR)
    with patch.object(pw, "_write_atomic", side_effect=OSError("disk full")):
        res_rec, text_rec = _capture(lambda: pw.record_empty_answer(D1))
        res_rst, text_rst = _capture(lambda: pw.reset_empty_answer(DAY))
    check("a failed write: record and reset return None, with a message, the stored counters stay",
          res_rec is None and res_rst is None and "disk full" in text_rec and "disk full" in text_rst
          and _tree(cfg.PERSONAL_DIR) == before)
    with patch.object(pw, "_read_empty", side_effect=RuntimeError("boom")):
        outcomes = (_capture(pw.load_empty_answers)[0], pw.record_empty_answer(DAY), pw.reset_empty_answer(DAY))
    check("an unexpected error is caught: load gives {}, record and reset give None", outcomes == ({}, None, None))
    check("the counter functions are in the module's public list (docstring) and take only the day",
          list(inspect.signature(pw.record_empty_answer).parameters) == ["date_str"]
          and list(inspect.signature(pw.reset_empty_answer).parameters) == ["date_str"]
          and list(inspect.signature(pw.load_empty_answers).parameters) == []
          and all(name in (pw.__doc__ or "") for name in ("load_empty_answers", "record_empty_answer", "reset_empty_answer")))

    # ══════════════════════════════════════════════════════════════════════════
    #  P4b — a day file or the counter file of another archive (restore, mirror import)
    # ══════════════════════════════════════════════════════════════════════════
    section("P4b.1 names, signatures")
    check("import_day_file takes the part, the day and the bytes; import_empty_answers the bytes; describe_container_path the path",
          list(inspect.signature(pw.import_day_file).parameters) == ["which", "date_str", "data", "force"]
          and inspect.signature(pw.import_day_file).parameters["force"].default is False
          and list(inspect.signature(pw.import_empty_answers).parameters) == ["data"]
          and list(inspect.signature(pw.describe_container_path).parameters) == ["rel_path"])
    check("the three functions are named in the module docstring",
          all(name in (pw.__doc__ or "") for name in ("import_day_file", "import_empty_answers", "describe_container_path")))

    def _content(which, n, base=0, day=DAY):
        """The content of a day file with exactly n values (the raw day also holds its date, which does not count)."""
        if which == "source":
            return {"x": list(range(base, base + n))}
        return {"date": day, "v": list(range(base, base + n))}

    def _doc(which, n=5, base=0, day=DAY, **head):
        doc = {"date": day, "schema_version": 1, "generated_by": "another-archive", "origin": pw.ORIGIN,
               "fetched_at": "2026-11-01T09:00:00", ("responses" if which == "source" else "raw"): _content(which, n, base, day)}
        doc.update(head)
        return doc

    def _b(doc, **kw):
        return json.dumps(doc, ensure_ascii=False, **(kw or {"separators": (",", ":")})).encode("utf-8")

    def _file(which, day=DAY):
        return pw._source_path(day) if which == "source" else pw._raw_path(day)

    def _put(which, doc_or_bytes, day=DAY):
        f = _file(which, day)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(doc_or_bytes if isinstance(doc_or_bytes, (bytes, bytearray)) else _b(doc_or_bytes))

    # ══════════════════════════════════════════════════════════════════════════
    section("P4b.2 a file that is refused: failed, the reason in the log, nothing written, no folder made")
    for which in ("source", "raw"):
        key = "responses" if which == "source" else "raw"
        nan_content = '{"x":[1,NaN]}' if which == "source" else '{"date":"%s","x":[1,NaN]}' % DAY
        nan_bytes = ('{"date":"%s","schema_version":1,"origin":"personal_api","fetched_at":"2026-11-01T09:00:00","%s":%s}'
                     % (DAY, key, nan_content)).encode("utf-8")
        good = _doc(which)
        cases = [
            ("a date argument that is no date", DAY[:-1], _b(good)),
            ("a date argument that differs from the file", "2026-12-09", _b(good)),
            ("no date in the file", DAY, _b({k: v for k, v in good.items() if k != "date"})),
            ("another origin", DAY, _b(_doc(which, origin="gdpr_export"))),
            ("no origin", DAY, _b({k: v for k, v in good.items() if k != "origin"})),
            ("schema_version 0", DAY, _b(_doc(which, schema_version=0))),
            ("schema_version a text", DAY, _b(_doc(which, schema_version="1"))),
            ("schema_version a bool", DAY, _b(_doc(which, schema_version=True))),
            ("schema_version a float", DAY, _b(_doc(which, schema_version=1.0))),
            ("no schema_version", DAY, _b({k: v for k, v in good.items() if k != "schema_version"})),
            ("fetched_at empty", DAY, _b(_doc(which, fetched_at=""))),
            ("fetched_at a number", DAY, _b(_doc(which, fetched_at=5))),
            ("no fetched_at", DAY, _b({k: v for k, v in good.items() if k != "fetched_at"})),
            ("the content is a list", DAY, _b(_doc(which, **{key: [1, 2, 3]}))),
            ("no content", DAY, _b({k: v for k, v in good.items() if k != key})),
            ("a content without a value", DAY, _b(_doc(which, **{key: {"x": None, "y": [], "z": ""} if which == "source" else {"date": DAY, "y": []}}))),
            ("NaN in the content", DAY, nan_bytes),
        ]
        if which == "raw":
            cases += [("the raw day has another date", DAY, _b(_doc(which, raw={"date": "2026-12-09", "v": [1, 2]}))),
                      ("the raw day has no date", DAY, _b(_doc(which, raw={"v": [1, 2]})))]
        cases += [("bytes that are no UTF-8", DAY, b"\xff\xfe\x00 not text"),
                  ("bytes that are no JSON", DAY, b"{ this is not json"),
                  ("JSON that is no object", DAY, b"[1, 2, 3]"),
                  ("data that is a text", DAY, _b(good).decode("utf-8")),
                  ("data that is None", DAY, None)]
        for label, day_arg, data in cases:
            _fresh()
            res, text = _capture(lambda: pw.import_day_file(which, day_arg, data))
            check(f"{which}: {label}: failed, 'refused' in the log, nothing written, no folder",
                  res == pw.FAILED and "refused" in text and not cfg.PERSONAL_DIR.exists())
    _fresh()
    for bad in ("x", None, ["raw"], 5, b"raw", "RAW", ""):
        res, text = _capture(lambda: pw.import_day_file(bad, DAY, _b(_doc("raw"))))
        check(f"a part that is {bad!r} is failed, nothing written, the log names the two parts",
              res == pw.FAILED and not cfg.PERSONAL_DIR.exists() and "neither raw nor source" in text)
    _fresh()
    res, text = _capture(lambda: pw.import_day_file("source", "../../" + SENTINEL, _b(_doc("source", **{"responses": {"x": SENTINEL}}))))
    check("a refused file leaves no value and no text of the caller's date in the log", res == pw.FAILED and SENTINEL not in text)
    _fresh()
    res, text = _capture(lambda: pw.import_day_file("source", DAY, _b(_doc("source", origin="gdpr_export", **{"responses": {"x": SENTINEL}}))))
    check("... nor the values of the file", res == pw.FAILED and SENTINEL not in text)

    # ══════════════════════════════════════════════════════════════════════════
    section("P4b.3 a new file: the bytes as they came, nothing else is touched")
    for which in ("source", "raw"):
        _fresh()
        other = "raw" if which == "source" else "source"
        doc = _doc(which, n=6, generated_by="a future program", fetched_at="2025-03-04T05:06:07", extra_head={"keep": [1, 2]})
        for label, data in (("compact", _b(doc)), ("pretty (not the writer's own form)", _b(doc, indent=2)),
                            ("with spaces and a trailing newline", _b(doc, separators=(", ", ": ")) + b"\n")):
            _fresh()
            res = pw.import_day_file(which, DAY, data)
            check(f"{which}, {label}: written, the file holds exactly the bytes (nothing is serialised again)",
                  res == pw.WRITTEN and _bytes(_file(which)) == data)
        _fresh()
        pw.import_day_file(which, DAY, _b(doc))
        stored = json.loads(_file(which).read_bytes())
        check(f"{which}: fetched_at, generated_by and the head fields of the other archive stay",
              stored["fetched_at"] == "2025-03-04T05:06:07" and stored["generated_by"] == "a future program" and stored["extra_head"] == {"keep": [1, 2]})
        check(f"{which}: only that one file exists (no other part of the day, no .tmp, no counter file)",
              sorted(_tree(cfg.PERSONAL_DIR)) == [_file(which).relative_to(cfg.PERSONAL_DIR).as_posix()])
        check(f"{which}: it is read back as a day of the store (state ok, listed)",
              (pw.load_source if which == "source" else pw.load_day)(DAY)[0] == "ok"
              and (pw.list_source_days() if which == "source" else pw.list_days()) == [DAY])
        _fresh()
        check(f"{which}: a bytearray is taken like bytes", pw.import_day_file(which, DAY, bytearray(_b(doc))) == pw.WRITTEN and _bytes(_file(which)) == _b(doc))
        _fresh()
        check(f"{which}: a leap day is a day", pw.import_day_file(which, "2024-02-29", _b(_doc(which, day="2024-02-29"))) == pw.WRITTEN)
        _fresh()
        res, text = _capture(lambda: pw.import_day_file(which, DAY, _b(_doc(which, schema_version=2))))
        check(f"{which}: a file of a newer schema than this module knows is kept in the container: kept, nothing written, no folder",
              res == pw.KEPT and not cfg.PERSONAL_DIR.exists() and "kept in the container" in text)
        newer_layout = {k: v for k, v in _doc(which, schema_version=2).items() if k not in ("responses", "raw", "fetched_at")}
        newer_layout["something_new"] = {"a": 1}
        check(f"{which}: a newer schema with another layout (no content, no fetched_at) is kept too, not refused: the version is asked before the content",
              pw.import_day_file(which, DAY, _b(newer_layout)) == pw.KEPT and not cfg.PERSONAL_DIR.exists())
        check(f"{which}: ... but the head is asked first: a newer schema with another day or another origin is refused",
              pw.import_day_file(which, DAY[:-1], _b(_doc(which, schema_version=2))) == pw.FAILED
              and pw.import_day_file(which, DAY, _b(_doc(which, schema_version=2, origin="gdpr_export"))) == pw.FAILED
              and pw.import_day_file(which, "2026-12-09", _b(_doc(which, schema_version=2))) == pw.FAILED)
        _fresh()
        check(f"{which}: the part names source and raw write to their own folder",
              pw.import_day_file("source", DAY, _b(_doc("source"))) == pw.WRITTEN and pw.import_day_file("raw", DAY, _b(_doc("raw"))) == pw.WRITTEN
              and src_file.is_file() and raw_file.is_file())

    # ══════════════════════════════════════════════════════════════════════════
    section("P4b.4 against a stored file: unchanged, kept, written, failed")
    real_read_text = Path.read_text

    def _unreadable(self, *a, **kw):
        if self.name == _file(_current[0]).name:
            raise PermissionError("locked")
        return real_read_text(self, *a, **kw)

    _current = [None]
    for which in ("source", "raw"):
        key = "responses" if which == "source" else "raw"
        incoming = _doc(which, n=5, base=0, fetched_at="2026-11-09T09:09:09")
        stored_doc = _doc(which, n=5, base=0, fetched_at="2026-10-01T01:01:01")
        scenarios = [
            ("the same content and version (another fetched_at)", stored_doc, pw.UNCHANGED, False),
            ("fewer values than stored", _doc(which, n=8, base=30), pw.KEPT, False),
            ("more values than stored", _doc(which, n=2, base=70), pw.WRITTEN, True),
            ("as many values, another content (the stored fetch is older)", _doc(which, n=5, base=100), pw.WRITTEN, True),
            ("as many values, another content, but the stored fetch is later: the copy of an older fetch does not turn it back",
             _doc(which, n=5, base=100, fetched_at="2026-12-20T00:00:00"), pw.KEPT, False),
            ("as many values, another content, the same fetched_at", _doc(which, n=5, base=100, fetched_at="2026-11-09T09:09:09"), pw.WRITTEN, True),
            ("more values although the stored fetch is later: more values win", _doc(which, n=2, base=70, fetched_at="2026-12-20T00:00:00"), pw.WRITTEN, True),
            ("as many values, the stored fetched_at is no text", _doc(which, n=5, base=100, fetched_at=7), pw.WRITTEN, True),
            ("as many values, the stored version is a bool and the stored fetch is later: not a version, written",
             _doc(which, n=5, base=100, schema_version=True, fetched_at="2026-12-20T00:00:00"), pw.WRITTEN, True),
            ("as many values, the stored version is a float and the stored fetch is later: written",
             _doc(which, n=5, base=100, schema_version=1.0, fetched_at="2026-12-20T00:00:00"), pw.WRITTEN, True),
            ("as many values, the stored version is None and the stored fetch is later: written",
             _doc(which, n=5, base=100, schema_version=None, fetched_at="2026-12-20T00:00:00"), pw.WRITTEN, True),
            ("as many values, the stored content is a list with as many values and the stored fetch is later: not a day, written",
             _doc(which, fetched_at="2026-12-20T00:00:00", **{key: list(range(100, 105))}), pw.WRITTEN, True),
            ("as many values, version 0 stored, the stored fetch is later: an older schema is written again",
             _doc(which, n=5, base=100, schema_version=0, fetched_at="2026-12-20T00:00:00"), pw.WRITTEN, True),
            ("stored is of a newer schema (even if the new one has more values)", _doc(which, n=1, base=3, schema_version=2), pw.KEPT, False),
            ("stored version a text", _doc(which, n=9, base=5, schema_version="1"), pw.WRITTEN, True),
            ("stored version a bool", _doc(which, n=9, base=5, schema_version=True), pw.WRITTEN, True),
            ("stored version None", _doc(which, n=9, base=5, schema_version=None), pw.WRITTEN, True),
            ("stored version a float", _doc(which, n=9, base=5, schema_version=1.0), pw.WRITTEN, True),
            ("stored version 0 with the same content", _doc(which, n=5, base=0, schema_version=0), pw.WRITTEN, True),
            ("stored content that is no object", _doc(which, **{key: [1, 2, 3]}), pw.WRITTEN, True),
        ]
        for label, stored, want, changes in scenarios:
            _fresh()
            _put(which, stored)
            before = _tree(cfg.PERSONAL_DIR)
            res = pw.import_day_file(which, DAY, _b(incoming))
            after = _tree(cfg.PERSONAL_DIR)
            check(f"{which}, stored: {label}: {want}", res == want)
            check(f"{which}, stored: {label}: " + ("the file is the incoming bytes" if changes else "the folder is as it was (bytes and mtime)"),
                  (_bytes(_file(which)) == _b(incoming)) if changes else (after == before))
        for label, damaged in (("not JSON", b"{ not json"), ("a JSON list", b"[1, 2]"), ("not UTF-8", b"\xff\xfe\xfa")):
            _fresh()
            _put(which, damaged)
            res = pw.import_day_file(which, DAY, _b(incoming))
            check(f"{which}, stored damaged ({label}): written, replaced by the incoming bytes", res == pw.WRITTEN and _bytes(_file(which)) == _b(incoming))
        _fresh()
        _put(which, stored_doc)
        before = _tree(cfg.PERSONAL_DIR)
        _current[0] = which
        with patch.object(Path, "read_text", _unreadable):
            res, text = _capture(lambda: pw.import_day_file(which, DAY, _b(_doc(which, n=9, base=40))))
        check(f"{which}, stored unreadable (an I/O error): failed, the stored file and the folder are as they were, the log says how to go on",
              res == pw.FAILED and _tree(cfg.PERSONAL_DIR) == before and "cannot be read" in text)
        _fresh()
        _put(which, stored_doc)
        pw.import_day_file(which, DAY, _b(incoming))
        check(f"{which}: the same call twice: the second is unchanged and writes nothing",
              pw.import_day_file(which, DAY, _b(incoming)) == pw.UNCHANGED)

    _fresh()
    later = "2026-12-20T00:00:00"
    for w in ("source", "raw"):
        pw.import_day_file(w, DAY, _b(_doc(w, n=5, base=100, fetched_at=later)))
    before = _tree(cfg.PERSONAL_DIR)
    check("a day (source and raw) restored from a copy of an older fetch with as many values: both files are kept, the day stays one fetch",
          [pw.import_day_file(w, DAY, _b(_doc(w, n=5, base=0, fetched_at="2026-11-09T09:09:09"))) for w in ("source", "raw")] == [pw.KEPT, pw.KEPT]
          and _tree(cfg.PERSONAL_DIR) == before)
    check("... from a copy of a later fetch: both are written",
          [pw.import_day_file(w, DAY, _b(_doc(w, n=5, base=0, fetched_at="2027-01-01T00:00:00"))) for w in ("source", "raw")] == [pw.WRITTEN, pw.WRITTEN]
          and json.loads(_bytes(src_file))["fetched_at"] == json.loads(_bytes(raw_file))["fetched_at"] == "2027-01-01T00:00:00")
    _fresh()
    for w, n in (("source", 8), ("raw", 2)):
        pw.import_day_file(w, DAY, _b(_doc(w, n=n, base=100, fetched_at="2026-12-20T00:00:00")))
    check("known limit: the two files of a day are decided one by one — a copy with fewer values in one file and more in the other "
          "gives kept and written, the pair is then not from one fetch (the caller reads each answer)",
          [pw.import_day_file("source", DAY, _b(_doc("source", n=3, base=0))), pw.import_day_file("raw", DAY, _b(_doc("raw", n=6, base=0)))]
          == [pw.KEPT, pw.WRITTEN])
    _fresh()
    _put("raw", {"date": DAY, "schema_version": 1, "origin": pw.ORIGIN, "fetched_at": "2026-01-01T00:00:00", "raw": {"date": DAY, "a": [1, 2, 3], "b": {"c": 4}}})
    check("the raw day does not count its date: stored 4 values, incoming 1 value (plus the date) is kept",
          pw.import_day_file("raw", DAY, _b(_doc("raw", raw={"date": DAY, "a": [1]}))) == pw.KEPT)
    check("... and incoming 4 values with another content is written",
          pw.import_day_file("raw", DAY, _b(_doc("raw", raw={"date": DAY, "a": [9, 8, 7, 6]}))) == pw.WRITTEN)

    # ══════════════════════════════════════════════════════════════════════════
    section("P4b.5 the counter file of another archive")
    CTR = {"schema_version": 1, "days": {"2026-12-01": {"empty_answers": 2}, "2026-12-02": {"empty_answers": 1}}}
    ctr_bytes = json.dumps(CTR, separators=(",", ":")).encode("utf-8")
    ctr_file = pw._empty_path()
    _fresh()
    check("a missing counter file: written, the bytes as they came, readable as counters",
          pw.import_empty_answers(ctr_bytes) == pw.WRITTEN and _bytes(ctr_file) == ctr_bytes
          and pw.load_empty_answers() == {"2026-12-01": {"empty_answers": 2}, "2026-12-02": {"empty_answers": 1}})
    check("... and only that file exists in the store", sorted(_tree(cfg.PERSONAL_DIR)) == [ctr_file.name])
    check("the same file again: unchanged, nothing written", (lambda b: pw.import_empty_answers(ctr_bytes) == pw.UNCHANGED and _tree(cfg.PERSONAL_DIR) == b)(_tree(cfg.PERSONAL_DIR)))
    reordered = json.dumps({"days": dict(reversed(list(CTR["days"].items()))), "schema_version": 1}, indent=3).encode("utf-8")
    check("the same counters in another order and form are the same content: unchanged", pw.import_empty_answers(reordered) == pw.UNCHANGED)
    for label, stored in (("not JSON", b"{ not json"), ("a JSON list", b"[1]"), ("without days", b'{"schema_version":1}'),
                          ("version 0", b'{"schema_version":0,"days":{}}')):
        _fresh()
        ctr_file.parent.mkdir(parents=True, exist_ok=True)
        ctr_file.write_bytes(stored)
        check(f"a damaged stored counter file ({label}): replaced by the incoming bytes",
              pw.import_empty_answers(ctr_bytes) == pw.WRITTEN and _bytes(ctr_file) == ctr_bytes)
    _fresh()
    pw.record_empty_answer("2026-12-01")
    before = _tree(cfg.PERSONAL_DIR)
    higher = json.dumps({"schema_version": 1, "days": {"2026-12-01": {"empty_answers": 9}, "2026-12-05": {"empty_answers": 4}}}).encode("utf-8")
    check("a stored counter file with other counters: kept, the local counters win and nothing is merged (an extra day and a higher counter do not come in)",
          pw.import_empty_answers(higher) == pw.KEPT and _tree(cfg.PERSONAL_DIR) == before and pw.load_empty_answers() == {"2026-12-01": {"empty_answers": 1}})
    for label, stored in (("no counter at all (days empty: what reset_empty_answer leaves)", b'{"schema_version":1,"days":{}}'),
                          ("only invalid entries", b'{"schema_version":1,"days":{"bad":3,"2026-12-01":{"empty_answers":0}}}')):
        _fresh()
        ctr_file.parent.mkdir(parents=True, exist_ok=True)
        ctr_file.write_bytes(stored)
        check(f"a stored counter file with {label}: protects nothing, replaced by the incoming bytes",
              pw.import_empty_answers(ctr_bytes) == pw.WRITTEN and _bytes(ctr_file) == ctr_bytes)
    _fresh()
    pw.record_empty_answer("2026-12-01")
    pw.reset_empty_answer("2026-12-01")
    check("... also the file reset_empty_answer leaves when the last counter is removed", pw.import_empty_answers(ctr_bytes) == pw.WRITTEN and _bytes(ctr_file) == ctr_bytes)
    _fresh()
    ctr_file.parent.mkdir(parents=True, exist_ok=True)
    ctr_file.write_bytes(b'{"schema_version":1,"days":{"2026-12-01":{"empty_answers":2},"2026-12-02":{"empty_answers":1},"bad":5}}')
    before = _tree(cfg.PERSONAL_DIR)
    check("the same counters but one invalid entry more on the stored side: a difference, kept, nothing written",
          pw.import_empty_answers(ctr_bytes) == pw.KEPT and _tree(cfg.PERSONAL_DIR) == before)
    for label, stored in (("a newer schema", b'{"schema_version":2,"days":{"2026-12-01":{"empty_answers":1}}}'),
                          ("a schema_version that is a text", b'{"schema_version":"1","days":{}}'),
                          ("a schema_version that is a bool", b'{"schema_version":true,"days":{}}')):
        _fresh()
        ctr_file.parent.mkdir(parents=True, exist_ok=True)
        ctr_file.write_bytes(stored)
        before = _tree(cfg.PERSONAL_DIR)
        check(f"a stored counter file with {label}: kept, never written", pw.import_empty_answers(ctr_bytes) == pw.KEPT and _tree(cfg.PERSONAL_DIR) == before)
    _fresh()
    pw.import_empty_answers(ctr_bytes)
    before = _tree(cfg.PERSONAL_DIR)

    def _ctr_unreadable(self, *a, **kw):
        if self.name == ctr_file.name:
            raise PermissionError("locked")
        return real_read_text(self, *a, **kw)

    with patch.object(Path, "read_text", _ctr_unreadable):
        res = pw.import_empty_answers(higher)
    check("a stored counter file that cannot be read: failed, left as it is", res == pw.FAILED and _tree(cfg.PERSONAL_DIR) == before)
    for label, data in (("not JSON", b"{ no"), ("a list", b"[1]"), ("not UTF-8", b"\xff\xfe"), ("a text", "{}"), ("None", None),
                        ("version 0", b'{"schema_version":0,"days":{}}'), ("version a text", b'{"schema_version":"1","days":{}}'),
                        ("version a bool", b'{"schema_version":true,"days":{}}'), ("version a float", b'{"schema_version":1.0,"days":{}}'),
                        ("no schema_version", b'{"days":{}}'), ("no days", b'{"schema_version":1}'), ("days a list", b'{"schema_version":1,"days":[]}')):
        _fresh()
        res, text = _capture(lambda: pw.import_empty_answers(data))
        check(f"an incoming counter file that is {label}: failed, refused, nothing written, no folder",
              res == pw.FAILED and "refused" in text and not cfg.PERSONAL_DIR.exists())
    _fresh()
    check("an incoming counter file of a newer schema stays in the container: kept, not even a missing file is made",
          pw.import_empty_answers(b'{"schema_version":2,"days":{}}') == pw.KEPT and not cfg.PERSONAL_DIR.exists())
    odd = b'{"schema_version":1,"days":{"2026-12-01":{"empty_answers":3},"bad":7,"2026-12-02":{"empty_answers":0}}}'
    check("a file with invalid entries has the valid shape: written as it came, the invalid entries are ignored when read",
          pw.import_empty_answers(odd) == pw.WRITTEN and _bytes(ctr_file) == odd and pw.load_empty_answers() == {"2026-12-01": {"empty_answers": 3}})

    # ══════════════════════════════════════════════════════════════════════════
    section("P4b.6 describe_container_path: from the name alone")
    P = "garmin_data/personal/"
    check("a raw day file", pw.describe_container_path(f"{P}raw/garmin_personal_{DAY}.json") == ("raw", DAY))
    check("a source day file", pw.describe_container_path(f"{P}source/garmin_personal_source_{DAY}.json") == ("source", DAY))
    check("the counter file", pw.describe_container_path(f"{P}personal_empty_answers.json") == ("counter",))
    check("a leap day", pw.describe_container_path(f"{P}raw/garmin_personal_2024-02-29.json") == ("raw", "2024-02-29"))
    negatives = [None, 5, b"x", ["garmin_data/personal/raw/garmin_personal_2026-12-01.json"], "", "garmin_data", "garmin_data/personal",
                 "garmin_data/personal/raw", "garmin_data/personal/raw/", "/" + P + f"raw/garmin_personal_{DAY}.json",
                 f"{P}raw/garmin_personal_{DAY}.json/", f"data/personal/raw/garmin_personal_{DAY}.json",
                 f"Garmin_Data/personal/raw/garmin_personal_{DAY}.json", f"garmin_data/Personal/raw/garmin_personal_{DAY}.json",
                 f"garmin_data/bulk/raw/garmin_bulk_{DAY}.json", f"garmin_data/raw/garmin_{DAY}.json",
                 f"{P}raw/garmin_personal_source_{DAY}.json", f"{P}source/garmin_personal_{DAY}.json",
                 f"{P}raw/garmin_{DAY}.json", f"{P}raw/garmin_personal_{DAY}.JSON", f"{P}raw/garmin_personal_{DAY}.json.tmp",
                 f"{P}raw/garmin_personal_2026-02-30.json", f"{P}raw/garmin_personal_2026-13-45.json", f"{P}raw/garmin_personal_2026-12-1.json",
                 f"{P}raw/garmin_personal_٢٠٢٦-03-05.json", f"{P}raw/garmin_personal_{DAY} .json",
                 f"{P}raw/sub/garmin_personal_{DAY}.json", f"{P}raw/../raw/garmin_personal_{DAY}.json", f"{P}../personal/raw/garmin_personal_{DAY}.json",
                 f"{P}raw\\garmin_personal_{DAY}.json", f"garmin_data\\personal\\raw\\garmin_personal_{DAY}.json",
                 f"{P}raw/personal_empty_answers.json", f"{P}source/personal_empty_answers.json", f"{P}personal_empty_answers.json.tmp",
                 f"{P}personal_empty_answers.JSON", f"{P}other.json", f"{P}garmin_personal_{DAY}.json", f"{P}misc/garmin_personal_{DAY}.json"]
    bad = [n for n in negatives if pw.describe_container_path(n) is not None]
    check("everything that is not exactly one of the three names is nothing (non-strings, other folders, other names, bad dates, "
          "extra or missing parts, a way up, backslashes)", bad == [])
    _fresh()
    pw.write_day(DAY, _responses(3), _raw(k=2))
    pw.write_day("2026-12-02", _responses(3), _raw(day="2026-12-02", k=2))
    pw.record_empty_answer("2026-12-03")
    names = {"garmin_data/personal/" + p: pw.describe_container_path("garmin_data/personal/" + p) for p in sorted(_tree(cfg.PERSONAL_DIR))}
    check("every name the store writes itself is recognised, and as what it is",
          sorted(names.values(), key=repr) == sorted([("raw", DAY), ("raw", "2026-12-02"), ("source", DAY), ("source", "2026-12-02"), ("counter",)], key=repr))
    with _cfg_values(PERSONAL_FILE_PREFIX="px_", PERSONAL_SOURCE_FILE_PREFIX="pxs_", PERSONAL_EMPTY_FILE_NAME="cnt.json"):
        check("the prefixes and the counter name come from the configuration when it is called",
              pw.describe_container_path(f"{P}raw/px_{DAY}.json") == ("raw", DAY) and pw.describe_container_path(f"{P}source/pxs_{DAY}.json") == ("source", DAY)
              and pw.describe_container_path(f"{P}cnt.json") == ("counter",) and pw.describe_container_path(f"{P}raw/garmin_personal_{DAY}.json") is None)

    # ══════════════════════════════════════════════════════════════════════════
    section("P4b.7 never raises; nothing else is touched")
    _fresh()
    pw.write_day(DAY, _responses(5), _raw(k=1), fetched_at="2026-12-02T08:00:00")
    stored = _tree(cfg.PERSONAL_DIR)
    incoming = _b(_doc("source", n=9, base=60))
    with patch.object(aio.time, "sleep"), patch("os.replace", side_effect=PermissionError("locked")) as rep:
        res = pw.import_day_file("source", DAY, incoming)
    check("a locked file is tried again, then failed; the stored day and the folder are as they were",
          res == pw.FAILED and rep.call_count == aio.REPLACE_ATTEMPTS and _tree(cfg.PERSONAL_DIR) == stored)
    with patch.object(pw, "_write_atomic", side_effect=OSError("disk full")):
        res_d, text_d = _capture(lambda: pw.import_day_file("source", DAY, incoming))
        res_c, text_c = _capture(lambda: pw.import_empty_answers(ctr_bytes))
    check("a failed write: failed for a day and for the counter file, the exception type in the log, nothing written",
          res_d == pw.FAILED and res_c == pw.FAILED and "OSError" in text_d and "OSError" in text_c and "disk full" not in text_d + text_c
          and _tree(cfg.PERSONAL_DIR) == stored)
    with patch.object(pw, "load_source", side_effect=RuntimeError("anything")), patch.object(pw, "_read_empty", side_effect=RuntimeError("anything")):
        check("an unexpected error is failed too (day and counter file)",
              pw.import_day_file("source", DAY, incoming) == pw.FAILED and pw.import_empty_answers(ctr_bytes) == pw.FAILED)
    with patch.object(pw, "_dumps", side_effect=RecursionError("deep")):
        check("an error of the foreign check (a RecursionError is no ValueError) is failed, not raised",
              pw.import_day_file("source", DAY, incoming) == pw.FAILED)
    deep = b'{"date":"%s","schema_version":1,"origin":"personal_api","fetched_at":"x","responses":' % DAY.encode() + b"[" * 5000 + b"1" + b"]" * 5000 + b"}"
    check("a document nested far too deep is failed, not raised", pw.import_day_file("source", DAY, deep) == pw.FAILED)
    _fresh()
    pw.record_empty_answer(DAY)
    pw.write_day("2026-12-02", _responses(4), _raw(day="2026-12-02", k=3))
    before_ctr, before_sum = _bytes(ctr_file), sorted(p.name for p in cfg.SUMMARY_DIR.glob("*")) if cfg.SUMMARY_DIR.exists() else []
    pw.import_day_file("source", DAY, _b(_doc("source")))
    pw.import_day_file("raw", DAY, _b(_doc("raw")))
    check("a restored day leaves the counter file (also the counter of that day) and summary/ as they were",
          _bytes(ctr_file) == before_ctr and pw.load_empty_answers() == {DAY: {"empty_answers": 1}}
          and (sorted(p.name for p in cfg.SUMMARY_DIR.glob("*")) if cfg.SUMMARY_DIR.exists() else []) == before_sum)

    # ══════════════════════════════════════════════════════════════════════════
    section("P4b.8 what the store writes is accepted, and what is accepted is read by the readers")
    _fresh()
    pw.write_day(DAY, {"sleep_day": {"a": [1, 2, 3]}}, {"date": DAY, "user_summary": {"totalSteps": 4321}}, fetched_at="2026-12-02T08:00:00")
    produced = {w: _bytes(_file(w)) for w in ("source", "raw")}
    _fresh()
    check("every file write_day writes passes import_day_file and comes back byte-equal (a drift of the head would show here)",
          all(pw.import_day_file(w, DAY, produced[w]) == pw.WRITTEN and _bytes(_file(w)) == produced[w] for w in produced))
    check("an imported raw day is a usable Personal day for the summary writer (garmin_writer._usable_personal)",
          gwr._usable_personal(DAY) == ("ok", json.loads(produced["raw"])["raw"]))
    check("... and for the broker (garmin_health_map._load_personal_raw)", ghm._load_personal_raw(DAY) == json.loads(produced["raw"])["raw"])

    # ══════════════════════════════════════════════════════════════════════════
    section("P4d-2.1 check_store: what is wrong in the store is reported, nothing is written")
    _fresh()
    D_GOOD, D_DAM, D_UNR, D_NEW, D_HEAD, D_SDAM, D_SNEW, D_BOTH = (
        "2026-11-01", "2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05", "2026-11-06", "2026-11-07", "2026-11-08")
    for _d in (D_GOOD, D_DAM, D_UNR, D_NEW, D_HEAD, D_SDAM, D_SNEW, D_BOTH):
        pw.write_day(_d, {"sleep_day": {"a": [1, 2, 3]}}, {"date": _d, "user_summary": {"totalSteps": SENTINEL}},
                     fetched_at="2026-12-02T08:00:00")
    _put("raw", b"{ not json at all", D_DAM)
    _put("source", b"[1, 2]", D_SDAM)                                   # JSON, but no object
    _doc = json.loads(_bytes(_file("raw", D_NEW)))
    _doc["schema_version"] = 2
    _put("raw", _doc, D_NEW)
    _doc = json.loads(_bytes(_file("source", D_SNEW)))
    _doc["schema_version"] = 7
    _put("source", _doc, D_SNEW)
    _doc = json.loads(_bytes(_file("raw", D_HEAD)))
    _doc["origin"] = "elsewhere"
    _put("raw", _doc, D_HEAD)
    _doc = json.loads(_bytes(_file("raw", D_BOTH)))
    _doc["schema_version"] = 2
    _doc["origin"] = "elsewhere"
    _put("raw", _doc, D_BOTH)
    (cfg.PERSONAL_RAW_DIR / f"{cfg.PERSONAL_FILE_PREFIX}not-a-date.json").write_text("{ junk", encoding="utf-8")   # a name that is no day
    _before = _tree(cfg.PERSONAL_DIR)
    _orig_read = Path.read_text

    def _read_unreadable(self, *a, **k):
        if self.name == f"{cfg.PERSONAL_FILE_PREFIX}{D_UNR}.json":
            raise PermissionError("denied")
        return _orig_read(self, *a, **k)

    with patch.object(Path, "read_text", _read_unreadable):
        res, text = _capture(pw.check_store)
    check("check_store: damaged = a file that is no JSON object (raw and source), unreadable = an I/O error on the read",
          res["damaged"] == {"raw": [D_DAM], "source": [D_SDAM]} and res["unreadable"] == {"raw": [D_UNR], "source": []})
    check("check_store: a newer schema_version is 'newer' (raw and source), another fault of the head is 'head', a newer schema with a wrong head is 'newer' only",
          res["newer"] == {"raw": [D_NEW, D_BOTH], "source": [D_SNEW]} and res["head"] == {"raw": [D_HEAD], "source": []})
    check("check_store: the good day and a file whose name is no day appear nowhere; failed False, the counter file is missing",
          all(x not in v and "not-a-date" not in v for g in ("damaged", "unreadable", "newer", "head") for v in res[g].values() for x in (D_GOOD,))
          and res["failed"] is False and res["counter"] == "missing")
    check("check_store: it reads only, the bytes and the modification times of the whole store are as they were", _tree(cfg.PERSONAL_DIR) == _before)
    check("check_store: no value of a day reaches a log line", str(SENTINEL) not in text)

    _fresh()
    _empty = {"damaged": {"raw": [], "source": []}, "unreadable": {"raw": [], "source": []}, "newer": {"raw": [], "source": []},
              "head": {"raw": [], "source": []}, "counter": "missing", "failed": False}
    check("check_store: a store that does not exist has no finding (the counter file is missing, failed False)", pw.check_store() == _empty)
    pw.write_day(D_GOOD, {"sleep_day": {"a": [1, 2, 3]}}, _raw(D_GOOD), fetched_at="2026-12-02T08:00:00")
    check("check_store: a store of good days has no finding", pw.check_store() == _empty)

    # the counter file in each of its states
    _cpath = pw._empty_path()
    _cpath.parent.mkdir(parents=True, exist_ok=True)
    for _name, _payload, _want in (("a good file", {"schema_version": 1, "days": {"2026-11-01": {"empty_answers": 1}}}, "ok"),
                                   ("no JSON", b"not json", "damaged"),
                                   ("no schema_version", {"days": {}}, "damaged"),
                                   ("a newer schema_version", {"schema_version": 2, "days": {}}, "newer"),
                                   ("a text as schema_version", {"schema_version": "1", "days": {}}, "unsupported")):
        _cpath.write_bytes(_payload if isinstance(_payload, bytes) else json.dumps(_payload).encode("utf-8"))
        check(f"check_store: the counter file is '{_want}' for {_name}", pw.check_store()["counter"] == _want)
    _cpath.write_bytes(json.dumps({"schema_version": 1, "days": {}}).encode("utf-8"))

    def _read_counter_unreadable(self, *a, **k):
        if self.name == cfg.PERSONAL_EMPTY_FILE_NAME:
            raise PermissionError("denied")
        return _orig_read(self, *a, **k)

    with patch.object(Path, "read_text", _read_counter_unreadable):
        check("check_store: an I/O error on the counter file is 'unreadable'", pw.check_store()["counter"] == "unreadable")

    # an error inside the check is not raised
    with patch.object(pw, "_list_strict", side_effect=RuntimeError("boom " + str(SENTINEL))):
        res_f, text_f = _capture(pw.check_store)
    check("check_store: an error inside the check is not raised: failed True, the shape of the result is intact",
          res_f["failed"] is True and set(res_f) == set(_empty) and res_f["damaged"] == {"raw": [], "source": []})
    check("check_store: ... and the log names the type of the error only, not its text",
          "RuntimeError" in text_f and "boom" not in text_f and str(SENTINEL) not in text_f)
    check("check_store: it is listed among the public functions of the module (a later change of the name is a decision)",
          callable(getattr(pw, "check_store", None)) and "check_store()" in (pw.__doc__ or ""))

    # ══════════════════════════════════════════════════
    section("P4g.1 check_store: a folder that cannot be listed is a failed check, never an empty store (audit P4 run 2, F1)")
    _KEYS = {"damaged", "unreadable", "newer", "head", "counter", "failed"}
    _fresh()
    res_m = pw.check_store()
    check("no folder at all: nothing found, not failed, the counter file is missing (an empty store is a clean finding)",
          res_m["failed"] is False and res_m["counter"] == "missing" and set(res_m) == _KEYS
          and all(not v for k in ("damaged", "unreadable", "newer", "head") for v in res_m[k].values()))
    check("no folder at all: nothing is created", not cfg.PERSONAL_DIR.exists())

    _fresh()
    cfg.PERSONAL_DIR.mkdir(parents=True, exist_ok=True)
    cfg.PERSONAL_RAW_DIR.write_bytes(b"a file, not a folder")
    before_p4g = _tree(cfg.PERSONAL_DIR)
    res_r, text_r = _capture(pw.check_store)
    check("a file in place of personal/raw: failed True, the shape of the result is intact",
          res_r["failed"] is True and set(res_r) == _KEYS and res_r["damaged"] == {"raw": [], "source": []})
    check("... the log names the type of the error (NotADirectoryError) and not the path", "NotADirectoryError" in text_r
          and str(cfg.PERSONAL_RAW_DIR) not in text_r)
    check("... and nothing is written or touched", _tree(cfg.PERSONAL_DIR) == before_p4g)
    check("... while the lenient list_days keeps its old answer (an empty list, the importer and the tests rely on it)",
          pw.list_days() == [] and pw.list_source_days() == [])

    _fresh()
    _put("raw", b"{ not json at all", "2026-11-02")
    cfg.PERSONAL_SOURCE_DIR.write_bytes(b"a file, not a folder")
    res_s = pw.check_store()
    check("a file in place of personal/source: failed True, and what was found in personal/raw before stays in the result",
          res_s["failed"] is True and res_s["damaged"]["raw"] == ["2026-11-02"] and res_s["damaged"]["source"] == [])

    # a file in place of the PARENT folder: Windows answers "not found" (WinError 3), which must not read as "no day"
    _fresh()
    cfg.PERSONAL_DIR.parent.mkdir(parents=True, exist_ok=True)
    cfg.PERSONAL_DIR.write_bytes(b"a file, not a folder")
    before_par = _tree(cfg.PERSONAL_DIR.parent)
    res_pf, text_pf = _capture(pw.check_store)
    check("a file in place of personal/ itself: failed True (the raw and source folders under it do not 'not exist')",
          res_pf["failed"] is True and set(res_pf) == _KEYS and "NotADirectoryError" in text_pf
          and str(cfg.PERSONAL_DIR) not in text_pf)
    try:
        pw._list_strict(cfg.PERSONAL_RAW_DIR, cfg.PERSONAL_FILE_PREFIX)
        _raised = None
    except NotADirectoryError as _e:
        _raised = _e
    check("... _list_strict raises NotADirectoryError whose text does not name the path",
          _raised is not None and str(cfg.PERSONAL_DIR) not in str(_raised))
    check("... and nothing is written or touched", _tree(cfg.PERSONAL_DIR.parent) == before_par)
    cfg.PERSONAL_DIR.unlink()                                            # _fresh() cannot remove a file (ignore_errors)
    check("a folder whose parent does exist as a folder but is not there itself: [] (a clean finding, no error)",
          pw._list_strict(cfg.PERSONAL_RAW_DIR, cfg.PERSONAL_FILE_PREFIX) == [] and pw.check_store()["failed"] is False)
    # the walk up goes over more than one level: a file in place of a grand-parent (garmin_data), in a folder of its own
    import tempfile as _tf
    with _tf.TemporaryDirectory(prefix="p4g_walk_") as _td:
        _root = Path(_td)
        (_root / "a").write_bytes(b"a file")
        (_root / "dir").mkdir()
        try:
            pw._list_strict(_root / "a" / "b" / "raw", cfg.PERSONAL_FILE_PREFIX)
            _up = None
        except NotADirectoryError as _e:
            _up = _e
        check("a file two levels up (a/b/raw, a is a file): NotADirectoryError, the text does not name the path",
              _up is not None and _td not in str(_up))
        check("no file in the path (dir/b/raw, dir is a folder, b and raw are not there): [] (a clean finding)",
              pw._list_strict(_root / "dir" / "b" / "raw", cfg.PERSONAL_FILE_PREFIX) == [])
    _fresh()
    with patch.object(pw.os, "listdir", return_value=[f"{cfg.PERSONAL_FILE_PREFIX}2026-12-03.json",
                                                      f"{cfg.PERSONAL_FILE_PREFIX}2026-12-01.json",
                                                      f"{cfg.PERSONAL_FILE_PREFIX}2026-12-02.json"]):
        check("the strict listing sorts the dates itself (os.listdir has no order on every system)",
              pw._list_strict(cfg.PERSONAL_RAW_DIR, cfg.PERSONAL_FILE_PREFIX) == ["2026-12-01", "2026-12-02", "2026-12-03"])

    _fresh()
    pw.write_day(DAY, {"x": [1, 2, 3]}, _raw())
    with patch.object(pw.os, "listdir", side_effect=PermissionError("denied " + str(SENTINEL))):
        res_p, text_p = _capture(pw.check_store)
    check("a folder without permission: failed True; the log names the type (PermissionError), not its text",
          res_p["failed"] is True and "PermissionError" in text_p and "denied" not in text_p and str(SENTINEL) not in text_p)

    _fresh()
    cfg.PERSONAL_RAW_DIR.mkdir(parents=True, exist_ok=True)
    for _n in (f"{cfg.PERSONAL_FILE_PREFIX}2026-12-01.json", f"{cfg.PERSONAL_FILE_PREFIX}2026-12-02.json",
               f"{cfg.PERSONAL_FILE_PREFIX}2026-13-45.json", f"{cfg.PERSONAL_FILE_PREFIX}2026-12-03.json.tmp",
               "x" * len(cfg.PERSONAL_FILE_PREFIX) + "2026-12-04.json", f"{cfg.PERSONAL_SOURCE_FILE_PREFIX}2026-12-05.json",
               f"{cfg.PERSONAL_FILE_PREFIX.upper()}2026-12-06.JSON"):
        (cfg.PERSONAL_RAW_DIR / _n).write_text("{}", encoding="utf-8")
    _lenient = pw._list(cfg.PERSONAL_RAW_DIR, cfg.PERSONAL_FILE_PREFIX)
    _strict = pw._list_strict(cfg.PERSONAL_RAW_DIR, cfg.PERSONAL_FILE_PREFIX)
    check("both listings take the same names (valid dates of prefix+date+.json; no .tmp, no other prefix, no nonsense date)",
          _lenient == _strict and "2026-12-01" in _strict and "2026-12-02" in _strict
          and not {"2026-13-45", "2026-12-03", "2026-12-04"} & set(_strict))
    check("the source prefix cannot be taken for a raw day by the strict listing either", "2026-12-05" not in _strict)
    check("a folder that does not exist: the strict listing gives [] (not an error), the same as the lenient one",
          pw._list_strict(cfg.PERSONAL_DIR / "nowhere", cfg.PERSONAL_FILE_PREFIX) == []
          and pw._list(cfg.PERSONAL_DIR / "nowhere", cfg.PERSONAL_FILE_PREFIX) == [])

    _fresh()
    pw.write_day(DAY, {"x": [1, 2, 3]}, _raw())
    pw.write_day("2026-12-02", {"x": [1, 2, 3]}, _raw(day="2026-12-02"))
    before_ok = _tree(cfg.PERSONAL_DIR)
    res_ok = pw.check_store()
    check("a healthy store: nothing found, not failed, nothing written", res_ok["failed"] is False
          and all(not v for k in ("damaged", "unreadable", "newer", "head") for v in res_ok[k].values())
          and _tree(cfg.PERSONAL_DIR) == before_ok)

    # ═════════════════════════════════════════════════════════════
    #  P5a — forced writes: force_write_day and restore_personal_day_file (the way a Force-Refetch writes and goes back)
    # ═════════════════════════════════════════════════════════════
    def _pdoc(which, n=5, base=0, day=DAY, **head):
        """A day file of another archive with exactly n values (the same as _doc of P4b, which P4d-2 rebinds to a dict)."""
        doc = {"date": day, "schema_version": 1, "generated_by": "another-archive", "origin": pw.ORIGIN,
               "fetched_at": "2026-11-01T09:00:00",
               ("responses" if which == "source" else "raw"): ({"x": list(range(base, base + n))} if which == "source"
                                                              else {"date": day, "v": list(range(base, base + n))})}
        doc.update(head)
        return doc

    section("P5a.1 names and signatures: the switch is a bool, default False; the two names are the way in")
    _sig = inspect.signature
    check("write_day: date, responses, raw, fetched_at, force; force defaults to False (still no key, no token)",
          list(_sig(pw.write_day).parameters) == ["date_str", "responses", "raw", "fetched_at", "force"]
          and _sig(pw.write_day).parameters["force"].default is False)
    check("import_day_file: which, date, data, force; force defaults to False",
          list(_sig(pw.import_day_file).parameters) == ["which", "date_str", "data", "force"]
          and _sig(pw.import_day_file).parameters["force"].default is False)
    check("force_write_day and restore_personal_day_file have no force parameter of their own (nobody can pass False through them)",
          list(_sig(pw.force_write_day).parameters) == ["date_str", "responses", "raw", "fetched_at"]
          and list(_sig(pw.restore_personal_day_file).parameters) == ["which", "date_str", "data"])
    check("both names are in the module docstring (the public list) and the docstring tells who may call them",
          all(n in (pw.__doc__ or "") for n in ("force_write_day", "restore_personal_day_file", "force=True", "only the Personal Force-Refetch"))
          and all((f.__doc__ or "").strip() for f in (pw.force_write_day, pw.restore_personal_day_file)))

    # ═════════════════════════════════════════════════════════════
    section("P5a.2 force_write_day: the new answers replace a fuller stored day; write_day alone keeps it")
    full_r, full_raw = _responses(5), _raw(k=1)
    small_r = {"x": [SENTINEL, SENTINEL]}
    small_raw = {"date": DAY, "user_summary": {"totalSteps": 2}}
    _fresh()
    check("setup: the fuller day (5 values) is written", pw.write_day(DAY, full_r, full_raw, "2026-12-01T09:00:00") == pw.WRITTEN)
    before_full = _tree(cfg.PERSONAL_DIR)
    res_plain, _t = _capture(lambda: pw.write_day(DAY, small_r, small_raw, "2026-12-02T10:00:00"))
    res_f0, _t = _capture(lambda: pw.write_day(DAY, small_r, small_raw, "2026-12-02T10:00:00", force=False))
    check("write_day keeps the fuller day (also with force=False given): kept, bytes and mtimes as they were",
          res_plain == pw.KEPT and res_f0 == pw.KEPT and _tree(cfg.PERSONAL_DIR) == before_full)
    _order = []
    _real_wa = pw._write_atomic

    def _spy(dst, payload):
        _order.append(Path(dst).parent.name)
        return _real_wa(dst, payload)

    with patch.object(pw, "_write_atomic", _spy):
        res_force, text_force = _capture(lambda: pw.force_write_day(DAY, small_r, small_raw, "2026-12-02T10:00:00"))
    check("force_write_day replaces both files by the smaller day: written, source first, then raw",
          res_force == pw.WRITTEN and _order == ["source", "raw"])
    st_s, doc_s = pw.load_source(DAY)
    st_r, doc_r = pw.load_day(DAY)
    check("... the stored day is the new one (answers, raw day, fetched_at); the head is the store's own",
          st_s == "ok" and doc_s["responses"] == small_r and doc_s["fetched_at"] == "2026-12-02T10:00:00"
          and st_r == "ok" and doc_r["raw"] == small_raw and doc_s["schema_version"] == pw.PERSONAL_SCHEMA_VERSION
          and doc_s["origin"] == pw.ORIGIN and doc_s["generated_by"] == pw.GENERATED_BY)
    check("... the log names the two counts and no value of the day", "fewer values" in text_force
          and "(2 against 5)" in text_force and SENTINEL not in text_force)
    after_force = _tree(cfg.PERSONAL_DIR)
    res_again, _t = _capture(lambda: pw.force_write_day(DAY, small_r, small_raw, "2026-12-02T10:00:00"))
    check("the same day again: unchanged, nothing touched", res_again == pw.UNCHANGED and _tree(cfg.PERSONAL_DIR) == after_force)
    res_more, text_more = _capture(lambda: pw.force_write_day(DAY, full_r, full_raw, "2026-12-03T10:00:00"))
    _fresh()
    pw.write_day(DAY, full_r, full_raw, "2026-12-01T09:00:00")
    res_eq, text_eq = _capture(lambda: pw.force_write_day(DAY, _responses(5, base=50), full_raw, "2026-12-03T10:00:00"))
    check("as many values (another content): written without the 'fewer values' line",
          res_eq == pw.WRITTEN and "fewer values" not in text_eq and pw.load_source(DAY)[1]["responses"] == _responses(5, base=50))
    _fresh()
    pw.write_day(DAY, full_r, {"date": DAY, "a": 1, "b": 2, "c": 3}, "2026-12-01T09:00:00")
    res_rawsmall = pw.write_day(DAY, _responses(6), {"date": DAY, "a": 1}, "2026-12-02T10:00:00")
    check("write_day without force: the raw day is not judged by its size (only the source file is); a smaller raw day follows a fuller source",
          res_rawsmall == pw.WRITTEN and pw.load_day(DAY)[1]["raw"] == {"date": DAY, "a": 1})
    _fresh()
    pw.write_day(DAY, full_r, full_raw, "2026-12-01T09:00:00")
    pw.force_write_day(DAY, full_r, full_raw, "2026-12-02T10:00:00")
    res_more, text_more = _capture(lambda: pw.force_write_day(DAY, _responses(8), full_raw, "2026-12-03T10:00:00"))
    check("a fuller day replaces the smaller one without the 'fewer values' line", res_more == pw.WRITTEN and "fewer values" not in text_more
          and pw.load_source(DAY)[1]["responses"] == _responses(8))
    _fresh()
    pw.write_day(DAY, full_r, full_raw, "2026-12-01T09:00:00")
    check("write_day(..., force=True) is what force_write_day does",
          pw.write_day(DAY, small_r, small_raw, "2026-12-02T10:00:00", True) == pw.WRITTEN
          and pw.load_source(DAY)[1]["responses"] == small_r)

    # ═════════════════════════════════════════════════════════════
    section("P5a.3 force_write_day: what it does not bypass")
    _fresh()
    pw.write_day(DAY, full_r, full_raw, "2026-12-01T09:00:00")
    before = _tree(cfg.PERSONAL_DIR)
    refused = [
        ("a date that is no date", ("2026-13-45", small_r, {"date": "2026-13-45", "a": 1})),
        ("a raw day of another date", (DAY, small_r, {"date": "2026-12-09", "a": 1})),
        ("answers that are no dict", (DAY, [1, 2], small_raw)),
        ("answers without a value", (DAY, {"x": None, "y": []}, small_raw)),
        ("a raw day without a value besides its date", (DAY, small_r, {"date": DAY})),
        ("a value JSON cannot hold (NaN)", (DAY, {"x": [float("nan"), SENTINEL]}, small_raw)),
    ]
    for label, args in refused:
        res, text = _capture(lambda a=args: pw.force_write_day(*a))
        check(f"{label}: failed, the stored day is untouched, no value in the log", res == pw.FAILED
              and _tree(cfg.PERSONAL_DIR) == before and SENTINEL not in text)
    for label, put_which in (("the source file", "source"), ("the raw file", "raw")):
        _fresh()
        pw.write_day(DAY, full_r, full_raw, "2026-12-01T09:00:00")
        _put(put_which, _b(_pdoc(put_which, n=5, schema_version=2)))
        before = _tree(cfg.PERSONAL_DIR)
        res, text = _capture(lambda: pw.force_write_day(DAY, small_r, small_raw, "2026-12-02T10:00:00"))
        check(f"a newer schema in {label}: kept, both files as they were (also the other one)",
              res == pw.KEPT and _tree(cfg.PERSONAL_DIR) == before)
    _real_rt = Path.read_text

    def _unread_src(self, *a, **kw):
        if self.name == src_file.name:
            raise PermissionError("locked")
        return _real_rt(self, *a, **kw)

    _fresh()
    pw.write_day(DAY, full_r, full_raw, "2026-12-01T09:00:00")
    before = _tree(cfg.PERSONAL_DIR)
    with patch.object(Path, "read_text", _unread_src):
        res, text = _capture(lambda: pw.force_write_day(DAY, small_r, small_raw, "2026-12-02T10:00:00"))
    check("a stored file that cannot be read stops the day, also forced: failed, nothing written, the log says how to go on",
          res == pw.FAILED and _tree(cfg.PERSONAL_DIR) == before and "cannot be read" in text)
    _fresh()
    pw.write_day(DAY, full_r, full_raw, "2026-12-01T09:00:00")
    src_file.write_bytes(b"{ not json")
    res = pw.force_write_day(DAY, small_r, small_raw, "2026-12-02T10:00:00")
    check("a damaged stored file is replaced", res == pw.WRITTEN and pw.load_source(DAY)[0] == "ok"
          and pw.load_source(DAY)[1]["responses"] == small_r)
    for bad in ("False", "no", 1, 0, None, "", [], 2, 1.0):
        _fresh()
        pw.write_day(DAY, full_r, full_raw, "2026-12-01T09:00:00")
        before = _tree(cfg.PERSONAL_DIR)
        r1, _t = _capture(lambda b=bad: pw.write_day(DAY, small_r, small_raw, None, b))
        r2, _t = _capture(lambda b=bad: pw.import_day_file("source", DAY, _b(_pdoc("source", 2, base=100)), b))
        check(f"force={bad!r} is no bool: both functions refuse (failed), nothing is written",
              r1 == pw.FAILED and r2 == pw.FAILED and _tree(cfg.PERSONAL_DIR) == before)
    _fresh()
    pw.write_day(DAY, full_r, full_raw, "2026-12-01T09:00:00")
    _real_wa2 = pw._write_atomic

    def _fail_raw(dst, payload):
        if Path(dst).parent.name == "raw":
            raise OSError("disk full")
        return _real_wa2(dst, payload)

    with patch.object(pw, "_write_atomic", _fail_raw):
        res, text = _capture(lambda: pw.force_write_day(DAY, small_r, small_raw, "2026-12-02T10:00:00"))
    check("a failure at the raw file leaves the new source file in place and says failed (source is written first)",
          res == pw.FAILED and pw.load_source(DAY)[1]["responses"] == small_r and pw.load_day(DAY)[1]["raw"] == full_raw)

    # ═════════════════════════════════════════════════════════════
    section("P5a.4 restore_personal_day_file: a snapshot comes back, also a smaller or an older one")
    _cur = [None]

    def _unread_cur(self, *a, **kw):
        if self.name == _file(_cur[0]).name:
            raise PermissionError("locked")
        return _real_rt(self, *a, **kw)

    for which in ("source", "raw"):
        key = "responses" if which == "source" else "raw"
        other = "raw" if which == "source" else "source"
        full_doc = _pdoc(which, n=5, base=0, fetched_at="2026-11-05T09:00:00")
        small_doc = _pdoc(which, n=2, base=100, fetched_at="2026-11-01T09:00:00")
        _fresh()
        _put(which, full_doc)
        before = _tree(cfg.PERSONAL_DIR)
        r_imp, _t = _capture(lambda: pw.import_day_file(which, DAY, _b(small_doc)))
        check(f"{which}: import_day_file keeps the fuller stored file against a smaller copy",
              r_imp == pw.KEPT and _tree(cfg.PERSONAL_DIR) == before)
        r_rest, _t = _capture(lambda: pw.restore_personal_day_file(which, DAY, _b(small_doc)))
        check(f"{which}: restore_personal_day_file puts the smaller one back; the bytes are those that came",
              r_rest == pw.WRITTEN and _bytes(_file(which)) == _b(small_doc))
        check(f"{which}: ... the log says that the new file holds fewer values (the two counts of that file, no value)",
              "fewer values" in _t and ("(2 against 5)" in _t if which == "source" else "(3 against 6)" in _t))
        r_same, _t = _capture(lambda: pw.restore_personal_day_file(which, DAY, _b(small_doc)))
        check(f"{which}: the same bytes again: unchanged", r_same == pw.UNCHANGED and _bytes(_file(which)) == _b(small_doc))
        _fresh()
        _put(which, _pdoc(which, n=3, base=0, fetched_at="2026-11-05T09:00:00"))
        older = _b(_pdoc(which, n=3, base=50, fetched_at="2026-11-01T09:00:00"))
        before = _tree(cfg.PERSONAL_DIR)
        r_imp, _t = _capture(lambda: pw.import_day_file(which, DAY, older))
        check(f"{which}: a copy of an older fetch with as many values is kept by import_day_file",
              r_imp == pw.KEPT and _tree(cfg.PERSONAL_DIR) == before)
        r_rest, _t = _capture(lambda: pw.restore_personal_day_file(which, DAY, older))
        check(f"{which}: ... and put back by restore_personal_day_file", r_rest == pw.WRITTEN and _bytes(_file(which)) == older)
        _fresh()
        r_new, _t = _capture(lambda: pw.restore_personal_day_file(which, DAY, _b(small_doc)))
        check(f"{which}: into an empty store: written, and the other file of the day is not made",
              r_new == pw.WRITTEN and _file(which).exists() and not _file(other).exists())
        _fresh()
        _put(which, full_doc)
        before = _tree(cfg.PERSONAL_DIR)
        nan_bytes = ('{"date":"%s","schema_version":1,"origin":"personal_api","fetched_at":"2026-11-01T09:00:00","%s":%s}'
                     % (DAY, key, '{"x":[1,NaN]}' if which == "source" else '{"date":"%s","x":[1,NaN]}' % DAY)).encode("utf-8")
        cases = [
            ("another origin", DAY, _b(_pdoc(which, origin="gdpr_export"))),
            ("a date in the file that differs from the call", DAY, _b(_pdoc(which, day="2026-12-09"))),
            ("schema_version 0", DAY, _b(_pdoc(which, schema_version=0))),
            ("no fetched_at", DAY, _b({k: v for k, v in small_doc.items() if k != "fetched_at"})),
            ("a content without a value", DAY, _b(_pdoc(which, **{key: {"x": None} if which == "source" else {"date": DAY}}))),
            ("NaN in the content", DAY, nan_bytes),
            ("bytes that are no JSON", DAY, b"{ nope"),
            ("data that is None", DAY, None),
            ("a date that is no date", "2026-13-45", _b(small_doc)),
        ]
        for label, day_arg, data in cases:
            res, text = _capture(lambda d=day_arg, x=data: pw.restore_personal_day_file(which, d, x))
            check(f"{which}, forced: {label}: failed, the stored file and the folder are as they were",
                  res == pw.FAILED and _tree(cfg.PERSONAL_DIR) == before)
        for bad_which in ("summary", None, "RAW"):
            res, _t = _capture(lambda w=bad_which: pw.restore_personal_day_file(w, DAY, _b(small_doc)))
            check(f"{which}, forced: which={bad_which!r} is neither raw nor source: failed", res == pw.FAILED and _tree(cfg.PERSONAL_DIR) == before)
        res, _t = _capture(lambda: pw.restore_personal_day_file(which, DAY, _b(_pdoc(which, schema_version=2))))
        check(f"{which}, forced: a newer schema in the bytes is kept (nothing written)", res == pw.KEPT and _tree(cfg.PERSONAL_DIR) == before)
        _fresh()
        _put(which, _pdoc(which, n=5, schema_version=2))
        before = _tree(cfg.PERSONAL_DIR)
        res, _t = _capture(lambda: pw.restore_personal_day_file(which, DAY, _b(small_doc)))
        check(f"{which}, forced: a stored file of a newer schema is never replaced", res == pw.KEPT and _tree(cfg.PERSONAL_DIR) == before)
        _fresh()
        _put(which, full_doc)
        before = _tree(cfg.PERSONAL_DIR)
        _cur[0] = which
        with patch.object(Path, "read_text", _unread_cur):
            res, text = _capture(lambda: pw.restore_personal_day_file(which, DAY, _b(small_doc)))
        check(f"{which}, forced: a stored file that cannot be read stops it: failed, left as it is, the log says how to go on",
              res == pw.FAILED and _tree(cfg.PERSONAL_DIR) == before and "cannot be read" in text)
        _fresh()
        _put(which, full_doc)
        _bytes_dmg = b"{ not json"
        _file(which).write_bytes(_bytes_dmg)
        res, _t = _capture(lambda: pw.restore_personal_day_file(which, DAY, _b(small_doc)))
        check(f"{which}, forced: a damaged stored file is replaced", res == pw.WRITTEN and _bytes(_file(which)) == _b(small_doc))

    _fresh()
    pw.write_day(DAY, full_r, full_raw, "2026-12-01T09:00:00")
    snap = {w: _bytes(_file(w)) for w in ("source", "raw")}
    pw.force_write_day(DAY, small_r, small_raw, "2026-12-02T10:00:00")
    differs = all(_bytes(_file(w)) != snap[w] for w in ("source", "raw"))
    r1, _t = _capture(lambda: pw.restore_personal_day_file("source", DAY, snap["source"]))
    r2, _t = _capture(lambda: pw.restore_personal_day_file("raw", DAY, snap["raw"]))
    check("a snapshot round trip: after the forced day both files differ; both snapshots come back byte for byte",
          differs and r1 == pw.WRITTEN and r2 == pw.WRITTEN
          and all(_bytes(_file(w)) == snap[w] for w in ("source", "raw")) and pw.load_source(DAY)[0] == "ok")

    # ═════════════════════════════════════════════════════════════
    section("P5a.5 nothing else is touched; never raises")
    _fresh()
    pw.write_day(DAY, full_r, full_raw, "2026-12-01T09:00:00")
    pw.write_day("2026-12-02", full_r, _raw("2026-12-02"), "2026-12-02T09:00:00")
    pw.record_empty_answer("2026-12-03")
    others = {k: v for k, v in _tree(cfg.PERSONAL_DIR).items() if DAY not in k}
    snap = {w: _bytes(_file(w)) for w in ("source", "raw")}
    pw.force_write_day(DAY, small_r, small_raw, "2026-12-04T10:00:00")
    pw.restore_personal_day_file("source", DAY, snap["source"])
    pw.restore_personal_day_file("raw", DAY, snap["raw"])
    check("force_write_day and restore_personal_day_file touch nothing but the two files of the day (other days and the counter file: bytes and mtimes)",
          {k: v for k, v in _tree(cfg.PERSONAL_DIR).items() if DAY not in k} == others)
    small_doc = _pdoc("source", n=2, base=100, fetched_at="2026-11-01T09:00:00")
    for label, patcher in (("the disk is full", patch.object(pw, "_write_atomic", side_effect=OSError("disk full"))),
                           ("an unexpected error in the plan", patch.object(pw, "_plan", side_effect=RuntimeError("boom")))):
        _fresh()
        pw.write_day(DAY, full_r, full_raw, "2026-12-01T09:00:00")
        before = _tree(cfg.PERSONAL_DIR)
        with patcher:
            outcomes = (_capture(lambda: pw.force_write_day(DAY, small_r, small_raw, "2026-12-02T10:00:00"))[0],
                        _capture(lambda: pw.restore_personal_day_file("source", DAY, _b(small_doc)))[0])
        check(f"{label}: both return failed, no exception, the stored day is as it was", outcomes == (pw.FAILED, pw.FAILED)
              and _tree(cfg.PERSONAL_DIR) == before)

    # ══════════════════════════════════════════════════
    section("P5b day_file_path: the one place that builds the path of a day file for a reader outside the module")
    _fresh()
    check("day_file_path: raw and source give the configured folders and prefixes, the paths the module itself uses",
          pw.day_file_path("raw", DAY) == raw_file == pw._raw_path(DAY)
          and pw.day_file_path("source", DAY) == src_file == pw._source_path(DAY))
    _bad_days = ("../x", "2026-02-30", "2026-13-01", "2025-02-29", "", None, 20261201, "2026-12-1", " 2026-12-01", "2026-12-01\n",
                 "\u0662\u0660\u0662\u0666-12-01", "..", "a/b", "2026-12-01/../../x", b"2026-12-01", ["2026-12-01"])
    check("day_file_path: a date that is no calendar day gives None for both files, a text such as ../x never becomes a path",
          all(pw.day_file_path(wh, d) is None for wh in ("raw", "source") for d in _bad_days))
    _bad_which = ("", "RAW", "Raw", "raws", "source ", None, 1, ["raw"], {"raw": 1}, b"raw", ("raw",), object())
    check("day_file_path: a which that is neither raw nor source gives None, also a value that is no text or cannot be hashed; no exception",
          all(pw.day_file_path(wh, DAY) is None for wh in _bad_which))
    check("day_file_path reads and creates nothing: no folder exists after the calls", not cfg.PERSONAL_DIR.exists())
    check("day_file_path is named in the public list of the module docstring", "day_file_path(which, d)" in pw.__doc__)

    # ═══════════════════════════════════════════════════════════════════════════
    section("P6c-2 lock_path: the place of the lock file against two runs")
    _fresh()
    shutil.rmtree(cfg.PERSONAL_DIR, ignore_errors=True)
    path = pw.lock_path()
    check("lock_path: personal/ + the name of the constant (not a text of its own), the folder was made, the file was not",
          path == cfg.PERSONAL_DIR / cfg.PERSONAL_LOCK_FILE_NAME and cfg.PERSONAL_DIR.is_dir() and not path.exists())
    check("a second call is the same path and does no harm", pw.lock_path() == path)
    with _cfg_values(PERSONAL_LOCK_FILE_NAME="other.lock"):
        check("the name of the file is the constant of the configuration, not a text of its own", pw.lock_path().name == "other.lock")
    (cfg.PERSONAL_DIR / "raw").mkdir(exist_ok=True)
    before = sorted(q.name for q in cfg.PERSONAL_DIR.rglob("*"))
    pw.lock_path()
    check("an existing folder and what it holds are left as they are", sorted(q.name for q in cfg.PERSONAL_DIR.rglob("*")) == before)
    shutil.rmtree(cfg.PERSONAL_DIR, ignore_errors=True)
    cfg.PERSONAL_DIR.write_text("a file where the folder should be", encoding="utf-8")
    try:
        path = pw.lock_path()
        raised = None
    except Exception as e:  # noqa: BLE001
        raised = e
    check("a file where the folder should be: no exception (try_lock reads it as unavailable), the same path is returned",
          raised is None and path == cfg.PERSONAL_DIR / cfg.PERSONAL_LOCK_FILE_NAME)
    cfg.PERSONAL_DIR.unlink()
    with patch.object(type(cfg.PERSONAL_DIR), "mkdir", side_effect=PermissionError("no")):
        try:
            path = pw.lock_path()
            raised = None
        except Exception as e:  # noqa: BLE001
            raised = e
    check("a folder that cannot be made (PermissionError): no exception, the path is returned", raised is None and path.name == cfg.PERSONAL_LOCK_FILE_NAME)
    _fresh()
    pw.lock_path()
    pw.write_day(DAY, {"x": [1]}, {"date": DAY, "user_summary": {"totalSteps": 7}})
    with plock.try_lock(pw.lock_path()):
        st = pw.check_store()
    check("the lock file in personal/ is not a day: check_store does not report it, list_days does not list it",
          st["failed"] is False and pw.list_days() == [DAY] and pw.list_source_days() == [DAY])
    check("describe_container_path does not know the lock file (the mirror container does not pack it)",
          pw.describe_container_path(f"garmin_data/personal/{cfg.PERSONAL_LOCK_FILE_NAME}") is None)

summary()
