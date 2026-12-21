#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
garmin_personal_writer.py

Personal store — sole owner of garmin_data/personal/raw/, garmin_data/personal/source/ and the counter file
garmin_data/personal/personal_empty_answers.json (v1.7.9.3, blocks P2a and P2c-1).

The Personal API gets a store of its own, apart from raw/, source/, summary/ and bulk/. Each of the two
folders holds one JSON file per calendar day, written by this module and by nothing else:

  personal/source/garmin_personal_source_YYYY-MM-DD.json   the answers of the Personal API as they came
                                                            (endpoint name -> parsed JSON), unchanged
  personal/raw/garmin_personal_YYYY-MM-DD.json              the raw day built from them
                                                            (garmin_personal_adapter.build_raw)

Both files have a head: date, schema_version, generated_by, origin ("personal_api"), fetched_at (local
time, to the second), and the content in the key "responses" (source) or "raw" (raw). The writer takes
neither a key nor a token, and nothing in a file can name one.

What this module does not do: it builds no raw day (the caller passes the adapter's result), it fetches
nothing, it writes no summary/ (the resolved summary of a day is made by garmin_writer), it marks nothing in
the quality log and it has no reader for the consumers (the broker reads the store later). Messages go to
the standard logging of the running process (no log file of its own), never with a value of a day.

Rules of write_day():
  - A day that cannot be written as it is is refused before anything is written: a date that is no calendar
    day written YYYY-MM-DD with ASCII digits,
    answers that are not a dict or hold no value at all, a raw day without a value besides its date or
    with another date, a value that is no valid JSON (NaN, Infinity, a cycle, a type JSON cannot hold).
  - A file that cannot be read for an I/O reason stops the day before anything is written (the stored day
    stays as it is); a damaged file counts as missing and is replaced.
  - A file written by a newer schema than this module reads is never replaced (KEPT).
  - source/ is replaced only by answers that hold no fewer values than the stored ones (a value is
    anything but None, "", [] and {}; 0 and False are values; containers count by what is in them).
    Fewer values: the stored day stays (KEPT), raw/ is not touched either. The same content as the stored
    one: nothing is written. Another content with as many values or more: the new answers replace it.
  - raw/ follows source/: it is written whenever source/ is written, and also when the answers are
    unchanged but the stored raw day is missing or differs (an earlier run that stopped between the two
    files is made good by the next run).
  - source/ is written first, then raw/ (the answers are secured before anything built from them).
    A failure of the second write leaves the first in place and returns FAILED.

Every file is written through atomic_io (soft fsync, tried again when the file is locked for a moment).

No lock: one Personal run at a time is the only caller. Two callers at the same moment could lose an update
(the rule "no fewer values" holds for calls one after the other).

Counter file (P2c-1): personal/personal_empty_answers.json in the root of the store, not in raw/ or source/
(list_days and list_source_days never see it). It holds, per day, how often the Personal API answered that
day with a clear empty answer: {"schema_version": 1, "days": {"YYYY-MM-DD": {"empty_answers": n}}}. The entry
has the shape the quality log uses, so quality.should_catch_up(entry, EMPTY_ANSWER_LIMIT) decides "give up"
with one rule. The module may not import garmin_quality (static guard), so the rule "an invalid value counts
0" is kept here once more; a table test holds it equal to quality.empty_answer_count. The counters sit in a
file of their own because a day without a quality-log entry (a day only the Personal API holds) has no
entry to hold one (variant 1 of the concept).
  - missing file: every counter is 0, no message. Damaged file (not JSON, not the shape above): every
    counter is 0 with a message; the next record_empty_answer replaces it (all counters are lost, days given
    up count as not given up again and are fetched again within the budget of the run).
  - unreadable file (an I/O error, it may be fine): nothing is written, record and reset return None.
  - file of a newer schema (a whole schema_version above 1) or with a schema_version that is no whole number
    (a text, a float, a bool, None, a list: it may be the mark of a format this module does not know): the
    readable entries are read (best effort), nothing is ever written, record and reset return None. A caller
    that gets None must say so loudly, otherwise the same day is tried in every run (bounded only by the
    budget). A file without a schema_version, or with a whole one below 1, is damaged (replaced as above).
    Maintainer decision 2026-12-05: unlike the day files (their rule is "a non-whole version is replaced",
    variant A of 2026-12-04), the counter file is never replaced when its version is unknown.
  - an invalid entry (no dict, a bool, a text, below 1, no calendar day as key) is ignored when reading and
    is dropped by the next write.
  - every record_empty_answer reads and writes the whole file: tolerable for one day at a time, it grows
    with the number of days when thousands of days are tried in a first fill.
  - no function raises; messages carry no value of a day (dates and the file name at most).

A day file or the counter file of another archive (v1.7.9.5, block P4b): a backup copy or a file of a mirror container
is taken over from its bytes by import_day_file() and import_empty_answers() (the head of the other archive stays, nothing is
built again), and describe_container_path() tells from a name inside a container what a path is. The rules are in the
docstrings of the functions: the head must be right (day, origin, version), a newer schema is kept in the container, a smaller
stand never replaces a fuller one, with as many values a copy of an older fetch does not turn back a later one, and the local
counters win over a counter file of another archive (nothing is merged). The functions touch nothing but the one file: no
counter of a day, no mark, no summary/ file; the caller (the mirror import, the silo repair) makes those. No lock, like write_day.

Forced writes (v1.7.9.6, block P5a): write_day() and import_day_file() take a switch force (a real bool, default False; any other
value is refused). With force=True the rule "a smaller stand never replaces a fuller one" and, for import_day_file(), the rule "a copy
of an older fetch does not turn back a later one" do not apply; everything else stays: the arguments and the head are checked, a day
without a value is refused, a stored file that cannot be read stops the day, a file of a newer schema is never replaced ("kept"), a
damaged file is replaced, the same content is "unchanged", source/ is written before raw/, every file atomically. The two names a
caller uses are force_write_day() (a forced new fetch, the later Force-Refetch) and restore_personal_day_file() (a snapshot put back); a test
in test_static keeps every other module from naming them (only the Personal Force-Refetch modules may). A forced write that
leaves fewer values than the stored file held says so in the log (counts only). The summary/, the counter, the mark and the
quality-log entry stay with the caller, as for import_day_file().

Public functions:
  write_day(date_str, responses, raw, fetched_at=None, force=False) -> "written" | "unchanged" | "kept" | "failed"
  force_write_day(date_str, responses, raw, fetched_at=None) -> same words   write_day(..., force=True): a smaller stand replaces
                                                the stored one (P5a; only the Personal Force-Refetch may call it)
  load_day(date_str)          -> (state, doc)   the raw day file; state: missing | damaged | unreadable | ok
  load_source(date_str)       -> (state, doc)   the source file, same states
  list_days()                 -> [str]          the dates in personal/raw (file names only, nothing is read; a folder that
                                                cannot be listed reads as empty, see _list)
  list_source_days()          -> [str]          the dates in personal/source (file names only, same rule)
  day_file_path(which, d)     -> Path | None    where the day file of d is (which: "raw" | "source"); None for a date that is no
                                                calendar day or another which. Nothing is read or looked up (P5b: the one place
                                                that builds the path for a reader outside this module)
  load_empty_answers()        -> {date: {"empty_answers": n}}   the counters (entries as the quality log has them)
  check_store()               -> dict           what is wrong in the store (P4d-2): damaged, unreadable, newer schema, wrong
                                                head, the state of the counter file; reads only, never raises; a folder it cannot
                                                list is a failed check (_list_strict), not an empty store
  record_empty_answer(d)      -> int | None     counter of d + 1, written; None: not written (see above)
  reset_empty_answer(d)       -> True | False | None   True: the entry of d was removed (written); False: nothing
                                                to remove (nothing written); None: not written (see above)
  import_day_file(which, date_str, data, force=False) -> "written" | "unchanged" | "kept" | "failed"
                                                a day file of another archive from its bytes; which: "raw" | "source"
  restore_personal_day_file(which, date_str, data) -> same words   import_day_file(..., force=True): a snapshot put back, also a smaller or
                                                an older one (P5a; only the Personal Force-Refetch may call it)
  import_empty_answers(data)  -> "written" | "unchanged" | "kept" | "failed"   the counter file of another archive
  describe_container_path(p)  -> ("raw", d) | ("source", d) | ("counter",) | None   what a container path is, from its name

garmin_config is imported inside the functions (not at module level): the test suite sets
GARMIN_OUTPUT_DIR and reloads the config after this module is first imported. Standard library and
atomic_io and garmin_density only (both leaf modules); both are in garmin/, which is the only project folder on sys.path of the collector
subprocess.
"""

import fnmatch
import json
import logging
import os
import re
from datetime import datetime

import atomic_io as aio
import garmin_density as density

log = logging.getLogger(__name__)

PERSONAL_SCHEMA_VERSION = 1
EMPTY_SCHEMA_VERSION = 1            # of the counter file; independent of the day files

GENERATED_BY = "garmin_personal_writer"
ORIGIN = "personal_api"

WRITTEN = "written"
UNCHANGED = "unchanged"
KEPT = "kept"
FAILED = "failed"

_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")      # ASCII digits only (\d would take the digits of other scripts)


# ══════════════════════════════════════════════════════════════════════════════
#  Helpers
# ══════════════════════════════════════════════════════════════════════════════

def _valid_date(value):
    """A real calendar day written YYYY-MM-DD with ASCII digits (not month 13, not 30 February, not 0000-00-00)."""
    if not isinstance(value, str) or _DATE_RE.fullmatch(value) is None:
        return False
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return False
    return True


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _raw_path(date_str):
    import garmin_config as cfg
    if not _valid_date(date_str):
        return None
    return cfg.PERSONAL_RAW_DIR / f"{cfg.PERSONAL_FILE_PREFIX}{date_str}.json"


def _source_path(date_str):
    import garmin_config as cfg
    if not _valid_date(date_str):
        return None
    return cfg.PERSONAL_SOURCE_DIR / f"{cfg.PERSONAL_SOURCE_FILE_PREFIX}{date_str}.json"


def _write_atomic(dst, payload):
    """
    Writes payload (bytes) to dst through atomic_io.write_atomic: dst + ".tmp", written, flushed to disk
    (fsync, where the file system supports it) and moved with os.replace; tried again when the file is
    locked for a moment (a virus scanner or an indexer on Windows). Creates the folder. Raises on any
    failure; the .tmp is removed then and a stored dst is untouched.
    """
    aio.write_atomic(dst, payload, fsync=aio.FSYNC_SOFT, attempts=aio.REPLACE_ATTEMPTS, pause_s=aio.REPLACE_PAUSE_S)


def _load(path, what, date_str):
    """
    (state, doc) of a stored day file. state is "missing" (no path or no file), "damaged" (not JSON, not an
    object), "unreadable" (an OSError on the way to the content: the file may be fine) or "ok"; doc is the
    dict for "ok" and None otherwise. The one place that tells a damaged file from an unreadable one.
    """
    if path is None:
        return "missing", None
    try:
        if not path.exists():
            return "missing", None
        doc = json.loads(path.read_text(encoding="utf-8"))
    except OSError as e:
        log.warning(f"  personal_writer: could not read the {what} file of {date_str} (I/O error): {e}")
        return "unreadable", None
    except ValueError as e:
        log.warning(f"  personal_writer: could not read the {what} file of {date_str} (damaged): {type(e).__name__}")
        return "damaged", None
    return ("ok", doc) if isinstance(doc, dict) else ("damaged", None)


def _dates_of(names, prefix):
    """The valid dates (sorted ISO strings) in file names that already match `prefix*.json`: the one rule for both listings."""
    return sorted(d for d in (n[len(prefix):-len(".json")] for n in names) if _valid_date(d))


def _list(folder, prefix):
    """The valid dates (sorted ISO strings) of the day files `prefix<date>.json` in folder; names only.
    Looks only and is lenient: Path.glob reads a listing error (a file in place of the folder, no permission) as an empty
    folder, so [] means "no day" or "could not list" (the except below stays for a Python that raises). Whoever must not
    mistake a failed listing for an empty store (check_store) lists with _list_strict."""
    try:
        names = [p.name for p in folder.glob(f"{prefix}*.json")]
    except OSError as e:
        log.warning(f"  personal_writer: could not list the day files: {e}")
        return []
    return _dates_of(names, prefix)


def _list_strict(folder, prefix):
    """The same dates as _list, but a listing error is raised: a folder that does not exist has no day ([]), every other
    OSError (not a folder, no permission) reaches the caller. os.listdir, not Path.glob (which swallows the error); the file
    names match as glob matches them (fnmatch, on Windows without regard to case). Audit P4 run 2, F1; the same way as
    garmin_personal_finish.day_files (audit P3c, F1). Windows says "not found" (WinError 3) when a FILE stands in the path
    of the folder (personal is a file, so personal/raw "does not exist"): the first parent that exists is looked at, and if
    it is no folder the listing fails (NotADirectoryError, without the path in its text). Verifier P4g, finding 1."""
    try:
        names = os.listdir(folder)
    except FileNotFoundError:
        path = os.fspath(folder)
        while True:
            parent = os.path.dirname(path)
            if parent == path:
                break
            path = parent
            if os.path.exists(path):
                if not os.path.isdir(path):
                    raise NotADirectoryError("a file stands in the path of the folder")
                break
        return []
    return _dates_of([n for n in names if fnmatch.fnmatch(n, f"{prefix}*.json")], prefix)


def _value_count(node):
    """The number of values in a parsed JSON: anything but None, "", [] and {}; containers count by their content.
    The one copy of the count lives in garmin_density.value_count (v1.7.9.4, P3a); this name stays for the callers."""
    return density.value_count(node)


def _envelope(date_str, fetched_at, key, content):
    return {
        "date": date_str,
        "schema_version": PERSONAL_SCHEMA_VERSION,
        "generated_by": GENERATED_BY,
        "origin": ORIGIN,
        "fetched_at": fetched_at,
        key: content,
    }


def _dumps(doc):
    """The file's bytes: compact JSON, never NaN or Infinity (ValueError), never a value JSON cannot hold."""
    return json.dumps(doc, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _problem(date_str, responses, raw, fetched_at):
    """What is wrong with the arguments of write_day(), None if nothing is."""
    if not _valid_date(date_str):
        return "date is not a date"
    if not isinstance(responses, dict) or not all(isinstance(k, str) for k in responses):
        return "the answers are not a dict of endpoint name -> answer"
    if not isinstance(raw, dict):
        return "the raw day is not a dict"
    if raw.get("date") != date_str:
        return "date of the raw day and of the call differ"
    if not isinstance(fetched_at, str) or not fetched_at:
        return "fetched_at is not a text"
    return None


def _plan(state, doc, key, new_doc, check_smaller):
    """
    What to do with one stored file: "write", "unchanged", "smaller" (only when check_smaller) or "newer".
    A missing or damaged file, or one that is not readable as a day of this module, is written.
    """
    if state != "ok":
        return "write"
    version = doc.get("schema_version")
    if not _is_int(version):
        return "write"
    if version > PERSONAL_SCHEMA_VERSION:
        return "newer"
    stored = doc.get(key)
    if check_smaller and isinstance(stored, dict) and _value_count(new_doc[key]) < _value_count(stored):
        return "smaller"
    if version == PERSONAL_SCHEMA_VERSION and stored == new_doc[key]:
        return "unchanged"
    return "write"


def _force_problem(force):
    """None when force is a real bool, else the reason: a text or a number must never switch a protection rule off."""
    return None if isinstance(force, bool) else "force is not a bool"


def _note_forced(label, state, stored, key, new_doc):
    """
    A forced write that leaves fewer values than the stored file held says so in the log (the two counts, no value of a
    day): the caller cannot see it from the word "written".
    """
    if state != "ok" or not isinstance(stored, dict) or not isinstance(stored.get(key), dict) or not isinstance(new_doc.get(key), dict):
        return
    before, after = _value_count(stored[key]), _value_count(new_doc[key])
    if after < before:
        log.info(f"  personal_writer: {label} forced: the new file holds fewer values than the stored one ({after} against {before})")


def _empty_path():
    """The counter file, built when it is used so that a changed PERSONAL_DIR is followed."""
    import garmin_config as cfg
    return cfg.PERSONAL_DIR / cfg.PERSONAL_EMPTY_FILE_NAME


def lock_path():
    """
    The place of the lock file against two runs that write the Personal store (P6c-2): personal/ + PERSONAL_LOCK_FILE_NAME. The
    folder personal/ is made here (this module owns it); an OSError is not raised: the lock reads a folder that is not
    there as "unavailable" (this module does not know the lock itself; a guard in test_static holds that). One place for the two callers (the Personal run and the Force-Refetch commit). Never raises.
    """
    import garmin_config as cfg
    try:
        cfg.PERSONAL_DIR.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass                            # the lock then reports "unavailable"; nothing is made up here
    return cfg.PERSONAL_DIR / cfg.PERSONAL_LOCK_FILE_NAME


def _read_empty():
    """
    (state, counters) of the counter file. state: "missing", "damaged", "unreadable", "newer", "unsupported"
    or "ok"; counters: {date: n} with the valid entries only (n an int of at least 1; the rest is ignored),
    {} for "missing", "damaged" and "unreadable". "newer" (a whole schema_version above this module's) and
    "unsupported" (a schema_version that is there but is no whole number: a text, a float, a bool, None, a
    list; it may be the mark of a format this module does not know) still return what can be read; neither
    is ever written. A file without a schema_version, or with a whole one below 1, is "damaged". The message
    for a state other than "missing" and "ok" is logged here.
    """
    damaged_msg = ("  personal_writer: the empty-answer counter file is damaged; every counter reads as 0 "
                   "until the next count replaces it")
    state, doc = _load(_empty_path(), "empty-answer counter", "the Personal run")
    if state == "damaged":                                  # _load is silent for JSON that is no object
        log.warning(damaged_msg)
    if state != "ok":
        return state, {}
    version = doc.get("schema_version")
    days_doc = doc.get("days")
    newer = _is_int(version) and version > EMPTY_SCHEMA_VERSION
    unsupported = "schema_version" in doc and not _is_int(version)
    if not newer and not unsupported and (not _is_int(version) or version < 1 or not isinstance(days_doc, dict)):
        log.warning(damaged_msg)
        return "damaged", {}
    counters = {}
    if isinstance(days_doc, dict):
        for day, entry in days_doc.items():
            n = entry.get("empty_answers") if isinstance(entry, dict) else None
            if _valid_date(day) and _is_int(n) and n >= 1:
                counters[day] = n
    if newer:
        log.warning("  personal_writer: the empty-answer counter file was written by a newer schema; "
                    "it is read as far as possible and never written")
        return "newer", counters
    if unsupported:
        log.warning(f"  personal_writer: the empty-answer counter file has a schema_version of type {type(version).__name__}, "
                    f"which is no version this module knows; it is read as far as possible and never written")
        return "unsupported", counters
    return "ok", counters


def _write_empty(counters):
    """Writes the counters {date: n} as the counter file (sorted by date). Raises on any failure."""
    doc = {"schema_version": EMPTY_SCHEMA_VERSION,
           "days": {d: {"empty_answers": counters[d]} for d in sorted(counters)}}
    _write_atomic(_empty_path(), _dumps(doc))


# ══════════════════════════════════════════════════════════════════════════════
#  Public functions
# ══════════════════════════════════════════════════════════════════════════════

def load_day(date_str):
    """(state, doc) of the stored raw day file of date_str (see _load). A date that is no date is "missing"."""
    return _load(_raw_path(date_str), "raw", date_str)


def load_source(date_str):
    """(state, doc) of the stored source file of date_str (see _load). A date that is no date is "missing"."""
    return _load(_source_path(date_str), "source", date_str)


def list_days():
    """The dates (sorted ISO strings) of the day files in personal/raw, from the file names only. [] if there is no folder
    or it cannot be listed (see _list): do not use it where a failed listing must not look like an empty store."""
    import garmin_config as cfg
    return _list(cfg.PERSONAL_RAW_DIR, cfg.PERSONAL_FILE_PREFIX)


def list_source_days():
    """The dates (sorted ISO strings) of the files in personal/source, from the file names only. [] if there is no folder
    or it cannot be listed (see _list)."""
    import garmin_config as cfg
    return _list(cfg.PERSONAL_SOURCE_DIR, cfg.PERSONAL_SOURCE_FILE_PREFIX)


def day_file_path(which, date_str):
    """
    The path of the stored day file of date_str: which "raw" -> personal/raw/<prefix><date>.json, which "source" ->
    personal/source/<source prefix><date>.json. None for a date that is no real calendar day (so a text such as "../x"
    never becomes a path) and for a which that is neither (also a value that is no text). Nothing is read, listed or
    created. For a reader outside this module (the snapshot of the Personal Force-Refetch); writing stays here.
    """
    if not isinstance(which, str):
        return None
    if which == "raw":
        return _raw_path(date_str)
    if which == "source":
        return _source_path(date_str)
    return None


def load_empty_answers():
    """
    The empty-answer counters as {date: {"empty_answers": n}} (the entry shape of the quality log, so that
    quality.should_catch_up can take an entry as it is; a day without a counter is not in the dict). {} if
    the file is missing, damaged or unreadable (a message for the last two); a file of a newer schema or with an
    unknown schema_version is read as far as possible. Never raises.
    """
    try:
        _state, counters = _read_empty()
        return {d: {"empty_answers": n} for d, n in counters.items()}
    except Exception as e:
        log.warning(f"  personal_writer.load_empty_answers failed: {type(e).__name__}")
        return {}


def check_store():
    """
    What is wrong in the Personal store (P4d-2, the silo check of the store). Reads every day file of personal/raw and
    personal/source once and the counter file; writes nothing, takes no lock, never raises. The format and the schema
    constants are this module's, which is why the check lives here and not in garmin_silo_check (a Leaf Node).

    Returns {"damaged": {"raw": [day], "source": [day]}, "unreadable": {...}, "newer": {...}, "head": {...},
    "counter": state, "failed": False}; the days are sorted ISO strings from the file names.
      - damaged: the file is no JSON object; unreadable: an I/O error on the way to the content (the file may be fine).
      - newer: a whole schema_version above PERSONAL_SCHEMA_VERSION (this module never replaces such a file).
      - head: any other fault of the head (the date differs from the name, the origin is not the Personal API, the
        version is no positive whole number); a newer schema comes first.
      - counter: the state of the counter file, "missing", "ok", "damaged", "unreadable", "newer" or "unsupported".
    The content of a day (values) is not judged here. A file that vanishes between the listing and the read is not a
    finding. A folder that does not exist has no day; a folder that cannot be listed (a file in its place, no permission)
    is a failed check, never an empty store (_list_strict; the lenient list_days is not used here). When the check itself
    fails, `failed` is True and what was found until then is returned (a message with the type of the error, no value of
    a day, is logged). Messages carry dates and file names at most.
    """
    result = {"damaged": {"raw": [], "source": []}, "unreadable": {"raw": [], "source": []},
              "newer": {"raw": [], "source": []}, "head": {"raw": [], "source": []},
              "counter": "missing", "failed": False}
    try:
        import garmin_config as cfg
        for which, folder, prefix, loader in (
                ("raw", cfg.PERSONAL_RAW_DIR, cfg.PERSONAL_FILE_PREFIX, load_day),
                ("source", cfg.PERSONAL_SOURCE_DIR, cfg.PERSONAL_SOURCE_FILE_PREFIX, load_source)):
            for day in _list_strict(folder, prefix):
                state, doc = loader(day)
                if state in ("damaged", "unreadable"):
                    result[state][which].append(day)
                elif state == "ok":
                    version = doc.get("schema_version")
                    if _is_int(version) and version > PERSONAL_SCHEMA_VERSION:
                        result["newer"][which].append(day)
                    elif _head_problem(day, doc) is not None:
                        result["head"][which].append(day)
        result["counter"] = _read_empty()[0]
    except Exception as e:
        log.warning(f"  personal_writer.check_store failed: {type(e).__name__}")
        result["failed"] = True
    return result


def record_empty_answer(date_str):
    """
    Counts one more clear empty answer for date_str and writes the counter file. Returns the new counter of
    the day, or None when nothing was written: the date is no calendar day, the file is unreadable, of a
    newer schema or of an unknown schema_version (the file stays as it is), or the write failed. Each of
    these is logged. A damaged file is
    replaced (all counters are lost, see the module docstring). Never raises.
    """
    try:
        if not _valid_date(date_str):
            log.warning("  personal_writer.record_empty_answer: refused (date is not a date)")
            return None
        state, counters = _read_empty()
        if state in ("unreadable", "newer", "unsupported"):
            log.warning(f"  personal_writer: the empty answer of {date_str} is not counted (the counter file is {state}); "
                        f"it is left as it is")
            return None
        counters[date_str] = counters.get(date_str, 0) + 1
        _write_empty(counters)
        return counters[date_str]
    except Exception as e:
        log.warning(f"  personal_writer.record_empty_answer failed: {e}")
        return None


def reset_empty_answer(date_str):
    """
    Removes the counter of date_str (a day that gave real values, or a forced new fetch). Returns True when the
    entry was removed and the file written, False when there was nothing to remove (a missing, a damaged file
    or no entry for the day: nothing is written, no file is created), None when nothing was written although
    there was something to do or to look at: the date is no calendar day, the file is unreadable, of a newer
    schema or of an unknown schema_version (it stays as it is), or the write failed. Each of these is logged. Never raises.
    """
    try:
        if not _valid_date(date_str):
            log.warning("  personal_writer.reset_empty_answer: refused (date is not a date)")
            return None
        state, counters = _read_empty()
        if state in ("unreadable", "newer", "unsupported"):
            log.warning(f"  personal_writer: the counter of {date_str} is not reset (the counter file is {state}); "
                        f"it is left as it is")
            return None
        if state != "ok" or date_str not in counters:
            return False
        del counters[date_str]
        _write_empty(counters)
        return True
    except Exception as e:
        log.warning(f"  personal_writer.reset_empty_answer failed: {e}")
        return None


def write_day(date_str, responses, raw, fetched_at=None, force=False):
    """
    Writes one day to personal/source/ and personal/raw/ unless the stored day must stay as it is.

    Parameters
    ----------
    date_str   : str  — the day, YYYY-MM-DD
    responses  : dict — endpoint name -> the parsed answer of the Personal API (stored unchanged)
    raw        : dict — the raw day built from the answers (garmin_personal_adapter.build_raw); its "date"
                 must be date_str and it must hold a value besides the date
    fetched_at : str | None — local time "YYYY-MM-DDTHH:MM:SS"; now if None
    force      : bool — False (default): the rules above; True: the day replaces the stored one also with fewer values
                 (only force_write_day() passes it; a value that is no bool is refused, "failed")

    Returns
    -------
    "written" (at least one file written), "unchanged" (nothing touched), "kept" (the stored day stays: fewer
    values than stored, or a newer schema) or "failed" (non-fatal, logged; nothing or only the source file is
    written, see the module docstring). Never raises.
    """
    stage = "before the first write"
    try:
        if _force_problem(force):
            log.warning("  personal_writer.write_day: refused (force is not a bool)")
            return FAILED
        if fetched_at is None:
            fetched_at = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        problem = _problem(date_str, responses, raw, fetched_at)
        if problem:
            log.warning(f"  personal_writer.write_day: refused ({problem})")
            return FAILED

        try:
            source_payload = _dumps(_envelope(date_str, fetched_at, "responses", responses))
            raw_payload = _dumps(_envelope(date_str, fetched_at, "raw", raw))
        except Exception as e:
            log.warning(f"  personal_writer: {date_str} not written — the day cannot be written as JSON ({type(e).__name__})")
            return FAILED
        new_source, new_raw = json.loads(source_payload), json.loads(raw_payload)

        if _value_count(new_source["responses"]) == 0:
            log.warning(f"  personal_writer.write_day: refused ({date_str}: the answers hold no value)")
            return FAILED
        if _value_count({k: v for k, v in new_raw["raw"].items() if k != "date"}) == 0:
            log.warning(f"  personal_writer.write_day: refused ({date_str}: the raw day holds no value besides its date)")
            return FAILED

        source_state, source_doc = load_source(date_str)
        raw_state, raw_doc = load_day(date_str)
        if "unreadable" in (source_state, raw_state):
            log.warning(f"  personal_writer: {date_str} not written — a stored file cannot be read (see the line above); "
                        f"it is left as it is. Run again; if it stays unreadable, check the folder personal/ by hand")
            return FAILED

        source_plan = _plan(source_state, source_doc, "responses", new_source, check_smaller=not force)
        raw_plan = _plan(raw_state, raw_doc, "raw", new_raw, check_smaller=False)
        if "newer" in (source_plan, raw_plan):
            log.info(f"  personal_writer: {date_str} kept (a stored file was written by a newer schema)")
            return KEPT
        if source_plan == "smaller":
            log.info(f"  personal_writer: {date_str} kept (the new answers hold fewer values than the stored ones)")
            return KEPT
        if force and source_plan == "write":
            _note_forced(date_str, source_state, source_doc, "responses", new_source)

        wrote = False
        if source_plan == "write":
            stage = "at the source file"
            _write_atomic(_source_path(date_str), source_payload)
            wrote = True
        if raw_plan == "write":
            stage = "at the raw file (the source file of the day is written)" if wrote else "at the raw file"
            _write_atomic(_raw_path(date_str), raw_payload)
            wrote = True
        if wrote:
            log.debug(f"  personal_writer: {date_str} written")
            return WRITTEN
        return UNCHANGED
    except Exception as e:
        log.warning(f"  personal_writer.write_day failed {stage}: {e}")
        return FAILED


# ══════════════════════════════════════════════════════════════════════════════
#  A day file or the counter file of another archive (v1.7.9.5, P4b) — restore and mirror import
# ══════════════════════════════════════════════════════════════════════════════

_CONTENT_KEY = {"raw": "raw", "source": "responses"}        # which -> the key of the content in the day file


def _day_label(date_str):
    """The day for a log line: the date if it is one, else a fixed word (a text from outside never reaches a log line)."""
    return date_str if _valid_date(date_str) else "(no date)"


def _head_problem(date_str, doc):
    """What is wrong with the head of a day file from another archive (name, origin, version), None if nothing is."""
    if not _valid_date(date_str):
        return "date is not a date"
    if doc.get("date") != date_str:
        return "date of the file differs from its name"
    if doc.get("origin") != ORIGIN:
        return "origin is not the Personal API"
    version = doc.get("schema_version")
    if not _is_int(version) or version < 1:
        return "schema_version is not a positive integer"
    return None


def _content_problem(which, date_str, doc):
    """
    What is wrong with the rest of a day file from another archive (fetched_at and the content), None if nothing
    is. It asks for what the readers of the store need: a refused file is better than one that is read later with a
    warning or not at all. The rules for the content are those of write_day(). generated_by is not asked for
    (another program version may name another writer).
    """
    fetched_at = doc.get("fetched_at")
    if not isinstance(fetched_at, str) or not fetched_at:
        return "fetched_at is not a text"
    content = doc.get(_CONTENT_KEY[which])
    if not isinstance(content, dict):
        return f"{_CONTENT_KEY[which]} is not an object"
    if which == "raw":
        if content.get("date") != date_str:
            return "date of the raw day differs from its name"
        if _value_count({k: v for k, v in content.items() if k != "date"}) == 0:
            return "the raw day holds no value besides its date"
    elif _value_count(content) == 0:
        return "the answers hold no value"
    try:
        _dumps(doc)
    except (ValueError, TypeError):
        return "a value cannot be written as JSON (NaN or Infinity)"
    return None


def _parse_bytes(data):
    """(doc, problem): the JSON object in data (bytes), or None and the reason it is not one."""
    if not isinstance(data, (bytes, bytearray)):
        return None, "data is not bytes"
    try:
        doc = json.loads(bytes(data).decode("utf-8"))
    except ValueError:                                       # also UnicodeDecodeError
        return None, "not JSON"
    if not isinstance(doc, dict):
        return None, "not a JSON object"
    return doc, None


def import_day_file(which, date_str, data, force=False):
    """
    Takes over one day file of another archive (a backup copy, a mirror container) from its bytes: which is
    "raw" (personal/raw) or "source" (personal/source), the same names as garmin_backup_personal.

    The head of the file (day, origin, schema_version) must be right; a file that is not is refused ("failed",
    the reason in the log, nothing written). A file with a schema version newer than this module knows is not
    stored ("kept"), whatever else it holds. Then the rest (fetched_at, the content) must pass the rules of
    write_day(); otherwise "failed". Then the stored file decides, with _plan() (the rule of write_day): missing
    or damaged -> written; cannot be read -> "failed" (left as it is); a version that is no whole number ->
    written; a newer version -> "kept"; the same version and content -> "unchanged" (fetched_at is not compared);
    the new content with fewer values than the stored one -> "kept" (a smaller stand never replaces a fuller
    one); as many values or more -> written. One more rule for a copy: with as many values and another content,
    a copy whose fetched_at is older than the stored file's is "kept" (a restore must not turn a later fetch
    back; more values win whatever the date; the two are compared as text, which is right for the one format
    write_day() writes; the rule applies only to a stored file that is a version-1 day with a dict as content). The values are counted as write_day() counts them.

    What is written is the bytes as they came (fetched_at and the rest of the head stay those of the other
    archive), atomic as every file here. Nothing else is touched: no counter, no mark, no summary/ file; the
    caller makes the summary and the marks. The two files of a day are decided one by one; a caller that
    restores both sends source first and reads each answer ("kept" for one and "written" for the other can
    leave a pair that was not made in one fetch). Returns "written", "unchanged", "kept" or "failed"; never raises.

    force (v1.7.9.6, P5a; a real bool, default False, any other value is "failed"): True leaves out the two rules about the
    size and the age of the copy (a smaller or an older stand replaces the stored one, a snapshot is put back); every other
    rule stays (head and content must be right, a newer schema in the bytes or in the stored file is "kept", a stored file
    that cannot be read is "failed", the same content is "unchanged"). Only restore_personal_day_file() passes it.
    """
    try:
        if _force_problem(force):
            log.warning("  personal_writer.import_day_file: refused (force is not a bool)")
            return FAILED
        if not isinstance(which, str) or which not in _CONTENT_KEY:
            log.warning("  personal_writer.import_day_file: refused (which is neither raw nor source)")
            return FAILED
        label = f"{_day_label(date_str)} {which}"
        key = _CONTENT_KEY[which]
        doc, problem = _parse_bytes(data)
        if problem is None:
            problem = _head_problem(date_str, doc)
        if problem:
            log.warning(f"  personal_writer.import_day_file: {label} refused ({problem})")
            return FAILED
        if doc["schema_version"] > PERSONAL_SCHEMA_VERSION:
            log.info(f"  personal_writer: {label} kept in the container (schema version {str(doc['schema_version'])[:12]}, "
                     f"this program knows up to {PERSONAL_SCHEMA_VERSION})")
            return KEPT
        problem = _content_problem(which, date_str, doc)
        if problem:
            log.warning(f"  personal_writer.import_day_file: {label} refused ({problem})")
            return FAILED

        state, stored = (load_source if which == "source" else load_day)(date_str)
        if state == "unreadable":
            log.warning(f"  personal_writer: {label} not imported — the stored file cannot be read (see the line above); "
                        f"it is left as it is. Run the import again")
            return FAILED
        plan = _plan(state, stored, key, doc, check_smaller=not force)
        if plan == "unchanged":
            return UNCHANGED
        if plan in ("smaller", "newer"):
            log.info(f"  personal_writer: {label} kept ({'fewer values than the stored file' if plan == 'smaller' else 'the stored file was written by a newer schema'})")
            return KEPT
        stored_version = stored.get("schema_version") if state == "ok" else None
        if (not force and _is_int(stored_version) and stored_version == PERSONAL_SCHEMA_VERSION
                and isinstance(stored.get(key), dict)):
            stored_at = stored.get("fetched_at")
            if (isinstance(stored_at, str) and doc["fetched_at"] < stored_at
                    and _value_count(doc[key]) == _value_count(stored[key])):
                log.info(f"  personal_writer: {label} kept (a copy of an older fetch, as many values as the stored file)")
                return KEPT
        if force:
            _note_forced(label, state, stored, key, doc)
        _write_atomic(_source_path(date_str) if which == "source" else _raw_path(date_str), bytes(data))
        log.debug(f"  personal_writer: {label} imported")
        return WRITTEN
    except Exception as e:
        log.warning(f"  personal_writer.import_day_file failed: {type(e).__name__}")
        return FAILED


# ═════════════════════════════════════════════════════════════
#  Forced writes (v1.7.9.6, P5a) — the two names the Personal Force-Refetch uses
# ═════════════════════════════════════════════════════════════

def force_write_day(date_str, responses, raw, fetched_at=None):
    """
    write_day() with force=True: a forced new fetch of a day (the Personal Force-Refetch, block P5c). The new answers replace
    the stored day also when they hold fewer values; the other rules of write_day() stay (see the module docstring). Same
    return words, never raises. Only the Personal Force-Refetch modules may name this function (test_static).
    """
    return write_day(date_str, responses, raw, fetched_at, force=True)


def restore_personal_day_file(which, date_str, data):
    """
    import_day_file() with force=True: puts a snapshot of a day file back (the way back of a Force-Refetch), also when it
    is smaller or older than the stored file. The head and the content of the bytes must be right, a newer schema is
    kept, a stored file that cannot be read stops it (see import_day_file). Same return words, never raises. Only the
    Personal Force-Refetch modules may name this function (test_static).
    """
    return import_day_file(which, date_str, data, force=True)


def import_empty_answers(data):
    """
    Takes over the counter file of another archive (a backup copy, a mirror container) from its bytes.

    The bytes must be a JSON object with a whole schema_version of at least 1 and a "days" object; otherwise
    "failed" (nothing written). A schema_version above this module's is "kept" (not stored). Then the stored
    file decides: missing, damaged, or readable but without one valid counter -> written (the bytes as they came;
    such a file holds nothing the local runs need); cannot be read -> "failed"; of a newer schema or with an
    unknown schema_version -> "kept" (never written, like record_empty_answer); readable with counters -> the same
    version and the same "days" object -> "unchanged", anything else "kept": the local counters win, nothing is
    merged (they only decide when an empty day is given up, never whether data is there). A difference only in
    invalid entries counts as a difference (kept; nothing is written either way).
    Returns "written", "unchanged", "kept" or "failed"; never raises.
    """
    try:
        doc, problem = _parse_bytes(data)
        if problem is None:
            version = doc.get("schema_version")
            if not _is_int(version) or version < 1:
                problem = "schema_version is not a positive integer"
            elif not isinstance(doc.get("days"), dict):
                problem = "days is not an object"
        if problem:
            log.warning(f"  personal_writer.import_empty_answers: refused ({problem})")
            return FAILED
        if doc["schema_version"] > EMPTY_SCHEMA_VERSION:
            log.info(f"  personal_writer: the counter file kept in the container (schema version {str(doc['schema_version'])[:12]}, "
                     f"this program knows up to {EMPTY_SCHEMA_VERSION})")
            return KEPT
        state, counters = _read_empty()
        if state == "unreadable":
            log.warning("  personal_writer: the counter file not imported — the stored file cannot be read; it is left as it is")
            return FAILED
        if state in ("newer", "unsupported"):
            log.info(f"  personal_writer: the counter file kept (the stored counter file is {state}; it is never written)")
            return KEPT
        if state == "ok" and counters:
            _s, stored = _load(_empty_path(), "empty-answer counter", "the Personal run")
            if stored is not None and stored.get("schema_version") == doc["schema_version"] and stored.get("days") == doc["days"]:
                return UNCHANGED
            log.info("  personal_writer: the counter file kept (the local counters win, nothing is merged)")
            return KEPT
        _write_atomic(_empty_path(), bytes(data))
        log.debug("  personal_writer: the counter file imported")
        return WRITTEN
    except Exception as e:
        log.warning(f"  personal_writer.import_empty_answers failed: {type(e).__name__}")
        return FAILED


def describe_container_path(rel_path):
    """
    What a path inside a mirror container is, from its name alone (nothing is read or looked up):
    ("raw", date) for garmin_data/personal/raw/<prefix><date>.json, ("source", date) for
    garmin_data/personal/source/<source prefix><date>.json, ("counter",) for
    garmin_data/personal/<counter file name>; None for anything else (another folder, another name, a date that
    is no calendar day, a path with more or fewer parts, a text that is no path). Container keys use forward slashes.
    """
    if not isinstance(rel_path, str):
        return None
    parts = rel_path.split("/")
    if len(parts) < 3 or parts[0] != "garmin_data" or parts[1] != "personal":
        return None
    import garmin_config as cfg
    if len(parts) == 3:
        return ("counter",) if parts[2] == cfg.PERSONAL_EMPTY_FILE_NAME else None
    if len(parts) != 4:
        return None
    area, name = parts[2], parts[3]
    prefix = {"raw": cfg.PERSONAL_FILE_PREFIX, "source": cfg.PERSONAL_SOURCE_FILE_PREFIX}.get(area)
    if prefix is not None and name.startswith(prefix) and name.endswith(".json"):
        day = name[len(prefix):-len(".json")]
        if _valid_date(day):
            return (area, day)
    return None
