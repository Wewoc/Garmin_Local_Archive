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
from pathlib import Path
from unittest.mock import patch

from gla_testenv import cfg, _isolated_log_env, _cfg_values  # sets up the environment; must precede garmin_* imports
from support import check, section, summary

import atomic_io as aio  # noqa: E402
import garmin_personal_adapter as ad  # noqa: E402
import garmin_personal_writer as pw  # noqa: E402
import garmin_quality as quality  # noqa: E402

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
    check("write_day takes no key or token: exactly date, responses, raw, fetched_at",
          list(inspect.signature(pw.write_day).parameters) == ["date_str", "responses", "raw", "fetched_at"])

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
    found = sorted({(n.func.attr if isinstance(n.func, ast.Attribute) else n.func.id) for n in ast.walk(tree)
                    if isinstance(n, ast.Call) and isinstance(n.func, (ast.Attribute, ast.Name))
                    and (n.func.attr if isinstance(n.func, ast.Attribute) else n.func.id) in forbidden_calls})
    check("no direct file writing in the module: every write goes through atomic_io", found == [])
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

summary()
