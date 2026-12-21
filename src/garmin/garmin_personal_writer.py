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

Public functions:
  write_day(date_str, responses, raw, fetched_at=None) -> "written" | "unchanged" | "kept" | "failed"
  load_day(date_str)          -> (state, doc)   the raw day file; state: missing | damaged | unreadable | ok
  load_source(date_str)       -> (state, doc)   the source file, same states
  list_days()                 -> [str]          the dates in personal/raw (file names only, nothing is read)
  list_source_days()          -> [str]          the dates in personal/source (file names only)
  load_empty_answers()        -> {date: {"empty_answers": n}}   the counters (entries as the quality log has them)
  record_empty_answer(d)      -> int | None     counter of d + 1, written; None: not written (see above)
  reset_empty_answer(d)       -> True | False | None   True: the entry of d was removed (written); False: nothing
                                                to remove (nothing written); None: not written (see above)

garmin_config is imported inside the functions (not at module level): the test suite sets
GARMIN_OUTPUT_DIR and reloads the config after this module is first imported. Standard library and
atomic_io only; atomic_io is in garmin/, which is the only project folder on sys.path of the collector
subprocess.
"""

import json
import logging
import re
from datetime import datetime

import atomic_io as aio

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


def _list(folder, prefix):
    """The valid dates (sorted ISO strings) of the day files `prefix<date>.json` in folder; names only."""
    try:
        names = [p.name for p in folder.glob(f"{prefix}*.json")]
    except OSError as e:
        log.warning(f"  personal_writer: could not list the day files: {e}")
        return []
    return sorted(d for d in (n[len(prefix):-len(".json")] for n in names) if _valid_date(d))


def _value_count(node):
    """The number of values in a parsed JSON: anything but None, "", [] and {}; containers count by their content."""
    if isinstance(node, dict):
        return sum(_value_count(v) for v in node.values())
    if isinstance(node, (list, tuple)):
        return sum(_value_count(v) for v in node)
    return 0 if node is None or node == "" else 1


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


def _empty_path():
    """The counter file, built when it is used so that a changed PERSONAL_DIR is followed."""
    import garmin_config as cfg
    return cfg.PERSONAL_DIR / cfg.PERSONAL_EMPTY_FILE_NAME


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
    """The dates (sorted ISO strings) of the day files in personal/raw, from the file names only. [] if there is no folder."""
    import garmin_config as cfg
    return _list(cfg.PERSONAL_RAW_DIR, cfg.PERSONAL_FILE_PREFIX)


def list_source_days():
    """The dates (sorted ISO strings) of the files in personal/source, from the file names only. [] if there is no folder."""
    import garmin_config as cfg
    return _list(cfg.PERSONAL_SOURCE_DIR, cfg.PERSONAL_SOURCE_FILE_PREFIX)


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


def write_day(date_str, responses, raw, fetched_at=None):
    """
    Writes one day to personal/source/ and personal/raw/ unless the stored day must stay as it is.

    Parameters
    ----------
    date_str   : str  — the day, YYYY-MM-DD
    responses  : dict — endpoint name -> the parsed answer of the Personal API (stored unchanged)
    raw        : dict — the raw day built from the answers (garmin_personal_adapter.build_raw); its "date"
                 must be date_str and it must hold a value besides the date
    fetched_at : str | None — local time "YYYY-MM-DDTHH:MM:SS"; now if None

    Returns
    -------
    "written" (at least one file written), "unchanged" (nothing touched), "kept" (the stored day stays: fewer
    values than stored, or a newer schema) or "failed" (non-fatal, logged; nothing or only the source file is
    written, see the module docstring). Never raises.
    """
    stage = "before the first write"
    try:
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

        source_plan = _plan(source_state, source_doc, "responses", new_source, check_smaller=True)
        raw_plan = _plan(raw_state, raw_doc, "raw", new_raw, check_smaller=False)
        if "newer" in (source_plan, raw_plan):
            log.info(f"  personal_writer: {date_str} kept (a stored file was written by a newer schema)")
            return KEPT
        if source_plan == "smaller":
            log.info(f"  personal_writer: {date_str} kept (the new answers hold fewer values than the stored ones)")
            return KEPT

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
