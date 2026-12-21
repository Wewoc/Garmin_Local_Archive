#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
garmin_writer.py

Writer — sole owner of raw/ and summary/.

Responsibilities:
  - Write raw/garmin_raw_YYYY-MM-DD.json
  - Write summary/garmin_YYYY-MM-DD.json
  - Resolve the summary of a day from the API data (raw/) and the values of the Garmin export
    (bulk/aggregates, v1.7.6.1)

No other module writes to raw/ or summary/ directly.
No API logic, no quality log access, no date strategy logic. (The one use of garmin_quality is the pure
function assess_quality_fields(), which reads no file; it gives the stages of P3b below.)

Every file is written through atomic_io (the shared atomic-write helper in garmin/): a .tmp file, fsync where
the file system supports it, os.replace, tried up to five times when the file is locked for a moment. write_day()
writes both .tmp files first and swaps them one after the other, raw first; a file swapped before an error stays
swapped, the .tmp files are removed.

Resolved summary (v1.7.6.1): summary/ is the one place that holds a single value per day for
readers that do not ask the broker. When a day has an aggregates file in the bulk store, the
summary is not taken as passed but derived from the API data plus the export's values: per top-level
key of the raw dict the API data win when they are not empty (garmin_merge.merge_field), the export
fills what is missing or empty, then summarize(). raw/ keeps only what was passed (API data) — it never
receives export values. A day without an aggregates file is written exactly as before.
Field-wise (v1.7.6.3, F-11): a section that both sides hold as a dict is filled field by field, one
level deep — the API value stays when it is not empty, the export fills a field the API lacks or
holds as None, "", [] or {} (0 and False are values). An old day's API answer has sections with
null fields; as a whole the section counts as "not empty", so before this the export's values for the
same day never reached summary/. "activities" is left out (whole-key rule): the export's list uses
other units than summarize() expects.
State of the aggregates file:
  missing / damaged / written by a newer schema -> as if missing (damaged and newer with a warning)
  unreadable (lock, no access)                  -> nothing is written, False: a summary without the
                                                   export's values must not replace a complete one

Personal source (v1.7.9.4, P3b): a day the Personal store (personal/raw/, garmin_personal_writer, read only here)
also holds is joined with the API data of raw/ first, then the export fills as above. Per top-level key of the raw
day garmin_density.merge_sides decides, raw/ first: the higher stage (high, medium, low, failed, from
quality.assess_quality_fields) wins, at the same stage the side with more real values, a tie goes to raw/. The
density rule holds between raw/ and the Personal day only; API before export stays. Exceptions: "body_battery" and
"activities" are not compared, raw/ wins when the key holds anything and the Personal day only fills a gap (the
Personal form and units are not proven equal; summarize() does not read the Personal body battery). A section both
sides hold as a dict is then filled field by field from the side that lost (never "activities" and "body_battery":
they are not compared). With mixed shapes a field of the loser can sit next to the winner's (spo2 with other names;
max_metrics generic.vo2MaxPreciseValue against a top-level vo2MaxPreciseValue, which summarize() reads first), and a
section of a loser that belongs to another day (race_predictions) is filled from as well (summarize() does not read
it). raw/ keeps only what was passed in; the Personal day never reaches raw/. A day with no Personal day (none, damaged, newer schema,
another date, no value) comes out byte for byte as before P3b.
State of the Personal day: missing -> as if missing, no message; damaged (the loader warns), newer or unknown
schema, other date, no value besides the date (this module warns for these three) -> as if missing; unreadable (I/O)
-> nothing is written, False (resolve_preview: state "unreadable", which garmin_track_migration reports as
"aggregates_unreadable"). A missing garmin_personal_writer module is an ImportError in _usable_personal() and
resolve_preview() (loud, never "none"); write_day(), write_summary_only() and rebuild_summary() catch it like any
error: False, logged. With a Personal day the summary passed to write_day() is replaced, as it is with
aggregates: a caller's own changes to the summary (a repair, a mirror archive's summary) do not survive for that day.
resolve_preview() still gives {"state", "export", "summary"}: state and export follow the aggregates only, so a
Personal day alone is state "none" and a migration does not see it; summary includes the Personal day.

Which source a key comes from (v1.7.9.6, P5d): day_winners() answers per key of the resolved day with raw, personal,
export or mixed. It resolves the day with the functions above and compares the result with the three sides, in the
order raw/, Personal day, export: the first side holding the very value of the resolved day is named, so a tie goes
to the earlier side; a value no side holds as it is (a section filled field by field from two sides) is mixed. It
changes nothing and logs nothing itself (the functions it calls keep their own messages).

Public functions:
  write_day(normalized, summary, date_str) -> bool
  write_summary_only(summary, date_str)    -> bool
  rebuild_summary(date_str)                -> bool   summary/ only, from raw/ (if any) and the aggregates
  resolve_preview(api_raw, date_str)       -> dict   read-only: what the resolution would give (v1.7.6.3)
  day_winners(date_str)                    -> dict   read-only: which source each key of the resolved day comes from (v1.7.9.6)
  restore_day_files(date_str, raw_bytes, summary_bytes) -> bool   puts back exact bytes (v1.7.6.3)
  read_raw(date_str)                       -> dict
  read_summary(date_str)                   -> dict
"""

import copy
import json
import logging
from datetime import date as _date

import atomic_io as aio
import garmin_config as cfg
import garmin_density as density

log = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
#  Resolved summary (v1.7.6.1) — the aggregates of the bulk store joined with the API data
# ══════════════════════════════════════════════════════════════════════════════

def _usable_aggregates(date_str: str):
    """
    ("none" | "ok" | "unreadable", aggregates dict | None) for a day.

    "none": no aggregates file, a damaged one, or one written by a newer schema than this
    program reads (the last two with a warning) — the day is treated as having none.
    "unreadable": the file cannot be read for an I/O reason; the caller must not write a summary
    that lacks the export's values. "ok": the dict of the day's export values.
    """
    import garmin_bulk_writer as bw
    state, doc = bw.load_aggregates(date_str)
    if state == "unreadable":
        return "unreadable", None
    if state != "ok":
        return "none", None           # missing; a damaged file was logged by the loader
    version, aggregates = doc.get("schema_version"), doc.get("aggregates")
    if (isinstance(version, bool) or not isinstance(version, int) or version > bw.AGG_SCHEMA_VERSION
            or not isinstance(aggregates, dict) or not aggregates):
        log.warning(f"  Writer: aggregates of {date_str} not used (schema_version {version!r} or content "
                    f"not usable) — summary derived from the API data only")
        return "none", None
    return "ok", aggregates


def _usable_personal(date_str: str):
    """
    ("none" | "ok" | "unreadable", raw day | None) of the Personal store for a day (v1.7.9.4, P3b).

    "none": no Personal day, a damaged one (logged by the loader), or one that is not usable: written by a
    schema this program does not read, naming another day, or without a value besides its date (a warning
    for these). The day is treated as having none. "unreadable": the file cannot be read for an I/O reason;
    the caller must not write a summary that lacks the Personal values. "ok": the raw day of the store.
    A missing garmin_personal_writer module is an ImportError, not "none" (loud, like garmin_bulk_writer).
    """
    import garmin_personal_writer as pw
    state, doc = pw.load_day(date_str)
    if state == "unreadable":
        return "unreadable", None
    if state != "ok":
        return "none", None
    version, raw = doc.get("schema_version"), doc.get("raw")
    if (isinstance(version, bool) or not isinstance(version, int) or version < 1 or version > pw.PERSONAL_SCHEMA_VERSION
            or not isinstance(raw, dict) or raw.get("date") != date_str
            or all(_is_empty(v) for k, v in raw.items() if k != "date")):
        log.warning(f"  Writer: Personal day of {date_str} not used (schema_version {version!r}, date or content "
                    f"not usable) — summary derived without it")
        return "none", None
    return "ok", raw


# Sections that keep the whole-key rule (API wins as a whole when not empty, else the export's value):
# the export's activities are a list in other units (milliseconds, centimetres) than summarize() reads.
_WHOLE_KEY_ONLY = frozenset({"activities"})


def _is_empty(value) -> bool:
    """None, "", [] and {} are empty; 0 and False are values."""
    return value is None or value == "" or value == [] or value == {}


def _fill_fields(api_section: dict, export_section: dict) -> dict:
    """
    A new dict: the API section with every field it lacks, or holds empty, taken from the export
    section. One level deep: a field the API holds as a non-empty value (also a dict) stays as it is.
    """
    filled = dict(api_section)
    for field, value in export_section.items():
        if field not in filled or _is_empty(filled[field]):
            filled[field] = value
    return filled


def _resolve(api_raw: dict, aggregates: dict) -> dict:
    """
    The day as one raw dict: the API data (api_raw, may be empty) plus the export's values
    (aggregates). A key the API data lack or hold empty comes from the export as a whole
    (garmin_merge.merge_field). A section that both sides hold as a dict is filled field by field
    (_fill_fields, v1.7.6.3); "activities" keeps the whole-key rule (_WHOLE_KEY_ONLY).
    Neither argument is changed; the export values are normalised like an import day.
    """
    import garmin_merge as merge
    import garmin_normalizer as normalizer
    bulk = normalizer.normalize(copy.deepcopy(aggregates), source="bulk")
    resolved = api_raw if isinstance(api_raw, dict) else {}
    for key, value in bulk.items():
        api_value = resolved.get(key)
        if key not in _WHOLE_KEY_ONLY and isinstance(api_value, dict) and api_value and isinstance(value, dict):
            resolved = {**resolved, key: _fill_fields(api_value, value)}
        else:
            resolved = merge.merge_field(resolved, key, value)
    return resolved


def _summarize_resolved(api_raw: dict, aggregates: dict) -> dict:
    """summarize() of the day resolved from the API data and the export's values."""
    import garmin_normalizer as normalizer
    return normalizer.summarize(_resolve(api_raw, aggregates))


# Keys the Personal day does not win by content (v1.7.9.4, P3b): the form of "body_battery" and the units of
# "activities" in the Personal answers are not proven equal to the API's, and summarize() does not read the Personal
# body battery. raw/ wins when the key holds anything; the Personal day only fills a gap. "Holds anything" is this
# module's _is_empty (0 and False are values), not the truthiness garmin_merge.merge_field uses.
_FIRST_WINS = ("activities", "body_battery")


def _stages(raw: dict) -> dict:
    """{key: label} of quality.assess_quality_fields(raw): the text labels only (the reserved key _downgrade_reasons holds a dict)."""
    import garmin_quality as quality
    return {k: v for k, v in quality.assess_quality_fields(raw).items() if isinstance(v, str)}


def _merge_personal(api_raw, personal_raw: dict) -> dict:
    """
    The day as one raw dict: the API data of raw/ (api_raw, may be empty or no dict) joined with the Personal day.
    Per top-level key garmin_density.merge_sides decides, raw/ first (stage, then real values, a tie goes to raw/);
    the _FIRST_WINS keys are not compared. A section both sides hold as a dict is then filled field by field from
    the side that lost (_fill_fields, not "activities"): the winner's values stay, only fields it lacks or holds
    empty come from the other. Neither argument is changed.
    """
    api = api_raw if isinstance(api_raw, dict) else {}
    merged, winners = density.merge_sides(
        {k: v for k, v in api.items() if k not in _FIRST_WINS},
        {k: v for k, v in personal_raw.items() if k not in _FIRST_WINS},
        _stages(api), _stages(personal_raw))
    for key in _FIRST_WINS:
        if key in api and not _is_empty(api[key]):
            merged[key] = api[key]
        elif key in personal_raw:
            merged[key] = personal_raw[key]
        elif key in api:
            merged[key] = api[key]
    for key, side in winners.items():
        if key == "date" or key in _WHOLE_KEY_ONLY:
            continue
        won = merged[key]
        lost = (personal_raw if side == "first" else api).get(key)
        if isinstance(won, dict) and won and isinstance(lost, dict) and lost:
            merged[key] = _fill_fields(won, lost)
    return merged


def _summarize_day(api_raw, aggregates, personal_raw) -> dict:
    """
    summarize() of the day resolved from the API data, the Personal day (None: there is none) and the export's
    values (None: there are none). The Personal day joins the API data first, the export fills after.
    """
    import garmin_normalizer as normalizer
    if personal_raw is not None:
        api_raw = _merge_personal(api_raw, personal_raw)
    if aggregates is not None:
        return _summarize_resolved(api_raw, aggregates)
    return normalizer.summarize(api_raw if isinstance(api_raw, dict) else {})


def _raw_for_resolve(date_str: str):
    """(ok, raw): ok is False when a raw file exists but cannot be read (nothing may be derived then)."""
    if not (cfg.RAW_DIR / f"garmin_raw_{date_str}.json").exists():
        return True, {}
    raw = read_raw(date_str)
    return (True, raw) if raw else (False, {})


# ══════════════════════════════════════════════════════════════════════════════
#  Public entry point
# ══════════════════════════════════════════════════════════════════════════════

def write_day(normalized: dict, summary: dict, date_str: str) -> bool:
    """
    Writes a single day to raw/ and summary/.

    Parameters
    ----------
    normalized : dict — normalised raw data as returned by garmin_normalizer.normalize()
    summary    : dict — compact daily summary as returned by garmin_normalizer.summarize()
    date_str   : str  — date in YYYY-MM-DD format

    Returns
    -------
    bool — True if both files were written successfully, False on any error
    """
    tmp_raw     = None
    tmp_summary = None
    try:
        # v1.7.6.1: a day with an aggregates file in the bulk store gets the resolved summary,
        # not the one passed in; raw/ gets what was passed in (see the module docstring).
        agg_state, aggregates = _usable_aggregates(date_str)
        if agg_state == "unreadable":
            log.error(f"  Writer: {date_str} not written — the aggregates file of the day cannot be read; "
                      f"raw/ and summary/ stay as they are")
            return False
        personal_state, personal = _usable_personal(date_str)
        if personal_state == "unreadable":
            log.error(f"  Writer: {date_str} not written — the Personal day cannot be read; "
                      f"raw/ and summary/ stay as they are")
            return False
        if agg_state == "ok" or personal_state == "ok":
            summary = _summarize_day(normalized, aggregates if agg_state == "ok" else None,
                                     personal if personal_state == "ok" else None)

        cfg.RAW_DIR.mkdir(parents=True, exist_ok=True)
        cfg.SUMMARY_DIR.mkdir(parents=True, exist_ok=True)

        raw_path     = cfg.RAW_DIR     / f"garmin_raw_{date_str}.json"
        summary_path = cfg.SUMMARY_DIR / f"garmin_{date_str}.json"
        tmp_raw      = cfg.RAW_DIR     / f"garmin_raw_{date_str}.tmp"
        tmp_summary  = cfg.SUMMARY_DIR / f"garmin_{date_str}.tmp"

        # atomic_io: both temp files are written first (soft fsync; the folders were made above), then
        # swapped one after the other, raw first (tried again for a moment when a file is locked).
        # The except block below removes whatever .tmp is left.
        aio.write_tmp(tmp_raw, json.dumps(normalized, ensure_ascii=False, indent=2),
                      fsync=aio.FSYNC_SOFT, mkdir=False)
        aio.write_tmp(tmp_summary, json.dumps(summary, ensure_ascii=False, indent=2),
                      fsync=aio.FSYNC_SOFT, mkdir=False)

        aio.replace_with_retry(tmp_raw, raw_path, attempts=aio.REPLACE_ATTEMPTS)
        tmp_raw = None
        aio.replace_with_retry(tmp_summary, summary_path, attempts=aio.REPLACE_ATTEMPTS)
        tmp_summary = None

        log.debug(f"  Writer: raw + summary written for {date_str}")

        # Trigger incremental raw backup (B1) — lazy import, failure non-fatal
        try:
            import garmin_backup as _backup
            _backup.backup_raw(date_str)
        except ImportError:
            pass  # garmin_backup not yet available
        except Exception as e:
            log.error(f"  Writer: raw backup trigger failed for {date_str}: {e}")

        return True

    except Exception as e:
        log.error(f"  Writer: failed to write {date_str}: {e}")
        for tmp in (tmp_raw, tmp_summary):
            if tmp is not None:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
        return False


def write_summary_only(summary: dict, date_str: str) -> bool:
    """
    Writes only the summary file for a single day. raw/ and its backup
    are never touched — unlike write_day(), no raw_path/tmp_raw is
    computed and backup_raw() is never triggered.

    Used by the schema-migration loop in garmin_collector.py
    (_run_schema_migration()), which only recomputes summary/ from an
    already-archived, frozen raw/ file. raw/ must stay byte-for-byte
    untouched even if a future normalize() change would produce a
    different result than what is already on disk.

    Parameters
    ----------
    summary  : dict — compact daily summary as returned by garmin_normalizer.summarize()
    date_str : str  — date in YYYY-MM-DD format

    v1.7.6.1: a day with an aggregates file in the bulk store gets the resolved summary (API data
    read from raw/, plus the export's values), not the one passed in; an aggregates file that cannot
    be read, or a raw file that exists and cannot be read, writes nothing (False).
    v1.7.9.4 (P3b): a Personal day of the date joins the API data read from raw/ as in write_day() (raw/ is then
    read also without aggregates); a Personal day that cannot be read writes nothing (False).

    Returns
    -------
    bool — True if the summary file was written successfully, False on any error
    """
    try:
        agg_state, aggregates = _usable_aggregates(date_str)
        if agg_state == "unreadable":
            log.error(f"  Writer: summary of {date_str} not written — the aggregates file of the day "
                      f"cannot be read; summary/ stays as it is")
            return False
        personal_state, personal = _usable_personal(date_str)
        if personal_state == "unreadable":
            log.error(f"  Writer: summary of {date_str} not written — the Personal day cannot be read; "
                      f"summary/ stays as it is")
            return False
        if agg_state == "ok" or personal_state == "ok":
            raw_ok, api_raw = _raw_for_resolve(date_str)
            if not raw_ok:
                log.error(f"  Writer: summary of {date_str} not written — raw/ cannot be read")
                return False
            summary = _summarize_day(api_raw, aggregates if agg_state == "ok" else None,
                                     personal if personal_state == "ok" else None)
    except Exception as e:
        log.error(f"  Writer: failed to resolve the summary for {date_str}: {e}")
        return False
    return _write_summary_file(summary, date_str)


def rebuild_summary(date_str: str) -> bool:
    """
    Derives summary/ of a day from what the archive holds and writes only summary/: the API data
    from raw/ (if the day has a raw file) and the export's values from the bulk store (if the day
    has an aggregates file) and the Personal day (if the Personal store holds one), resolved as in write_day().
    raw/ and its backup are never touched.

    This is the way to a summary for a day without a raw file (an imported export day) and to a
    summary that has to be made again (schema migration, repair). Nothing to derive from (neither a
    raw file nor usable aggregates nor a Personal day), an aggregates, Personal or raw file that cannot be
    read, or a write error: False (logged). A date that is no date: False.
    """
    try:
        _date.fromisoformat(date_str)
    except (TypeError, ValueError):
        log.error(f"  Writer.rebuild_summary: '{date_str}' is not a date")
        return False
    try:
        agg_state, aggregates = _usable_aggregates(date_str)
        if agg_state == "unreadable":
            log.error(f"  Writer: summary of {date_str} not rebuilt — the aggregates file of the day cannot be read")
            return False
        personal_state, personal = _usable_personal(date_str)
        if personal_state == "unreadable":
            log.error(f"  Writer: summary of {date_str} not rebuilt — the Personal day cannot be read")
            return False
        raw_ok, api_raw = _raw_for_resolve(date_str)
        if not raw_ok:
            log.error(f"  Writer: summary of {date_str} not rebuilt — raw/ cannot be read")
            return False
        if agg_state != "ok" and personal_state != "ok" and not api_raw:
            log.debug(f"  Writer.rebuild_summary: nothing to derive a summary from for {date_str}")
            return False
        if agg_state == "ok" or personal_state == "ok":
            summary = _summarize_day(api_raw, aggregates if agg_state == "ok" else None,
                                     personal if personal_state == "ok" else None)
        else:
            import garmin_normalizer as normalizer
            summary = normalizer.summarize(api_raw)
    except Exception as e:
        log.error(f"  Writer: failed to rebuild the summary for {date_str}: {e}")
        return False
    return _write_summary_file(summary, date_str)


def resolve_preview(api_raw: dict, date_str: str) -> dict:
    """
    Read-only: what the resolution gives for a day, without writing anything (v1.7.6.3, used by the
    migration's dry run). api_raw is the day's API data as write_day() would get it (may be empty).

    Returns {"state", "export", "summary"}:
      state    "ok"          the day has a usable aggregates file; "export" holds its values normalised
                             like an import day, "summary" the resolved summary write_day() would write
               "none"        no usable aggregates file (missing, damaged, newer schema): "export" None,
                             "summary" is summarize() of api_raw alone (plus the Personal day, see below)
               "unreadable"  the aggregates file or the Personal day cannot be read (I/O): "export" and "summary"
                             are None — write_day() would write nothing
    v1.7.9.4 (P3b): "summary" includes the Personal day of the date when the store holds a usable one; "state" and
    "export" follow the aggregates only (a Personal day alone is state "none").
    """
    import garmin_normalizer as normalizer
    state, aggregates = _usable_aggregates(date_str)
    if state == "unreadable":
        return {"state": "unreadable", "export": None, "summary": None}
    personal_state, personal = _usable_personal(date_str)
    if personal_state == "unreadable":
        return {"state": "unreadable", "export": None, "summary": None}
    personal_raw = personal if personal_state == "ok" else None
    if state == "ok":
        return {"state": "ok",
                "export": normalizer.normalize(copy.deepcopy(aggregates), source="bulk"),
                "summary": _summarize_day(api_raw, aggregates, personal_raw)}
    return {"state": "none", "export": None, "summary": _summarize_day(api_raw, None, personal_raw)}


# The sides of a day in the order the resolution prefers them (v1.7.9.6, P5d): raw/ before the Personal day before the export.
_WINNER_SIDES = ("raw", "personal", "export")


def day_winners(date_str: str) -> dict:
    """
    Read-only: which source each key of the resolved day comes from (v1.7.9.6, P5d; the display of a force refetch).
    The day is resolved as rebuild_summary() does it (raw/, joined with the Personal day, filled from the export); per
    key the first side of ("raw", "personal", "export") that holds the very value of the resolved day is named, so a
    tie goes to the earlier side. A value no side holds as it is (a section filled field by field from two sides) is
    "mixed". Keys without a value and the date are left out.

    Returns {"state", "winners", "sources"}:
      state    "ok"          at least one side holds the day
               "nothing"     no raw file, no usable aggregates and no usable Personal day
               "unreadable"  the aggregates, the Personal day or raw/ cannot be read (I/O): the day is not resolved
               "bad_date"    date_str is no date; nothing is read
      winners  {key: "raw" | "personal" | "export" | "mixed"}, empty unless the state is "ok"
      sources  {"raw", "personal", "export": bool} which sides hold a usable day, all False unless the state is "ok"
    A missing garmin_personal_writer or garmin_bulk_writer module is an ImportError and any other error is not caught
    (loud, like resolve_preview). Nothing is written; the Personal day, the aggregates and raw/ are only read. This function
    logs nothing itself; the loader of the Personal day and read_raw() keep their own warnings and errors.
    """
    no_sides = {name: False for name in _WINNER_SIDES}
    try:
        _date.fromisoformat(date_str)
    except (TypeError, ValueError):
        return {"state": "bad_date", "winners": {}, "sources": dict(no_sides)}
    agg_state, aggregates = _usable_aggregates(date_str)
    personal_state, personal = _usable_personal(date_str)
    if agg_state == "unreadable" or personal_state == "unreadable":
        return {"state": "unreadable", "winners": {}, "sources": dict(no_sides)}
    raw_ok, api_raw = _raw_for_resolve(date_str)
    if not raw_ok:
        return {"state": "unreadable", "winners": {}, "sources": dict(no_sides)}
    api = api_raw if isinstance(api_raw, dict) else {}
    sources = {"raw": bool(api), "personal": personal_state == "ok", "export": agg_state == "ok"}
    if not any(sources.values()):
        return {"state": "nothing", "winners": {}, "sources": dict(no_sides)}
    import garmin_normalizer as normalizer
    sides = {"raw": api,
             "personal": personal if sources["personal"] else {},
             "export": normalizer.normalize(copy.deepcopy(aggregates), source="bulk") if sources["export"] else {}}
    resolved = _merge_personal(api, sides["personal"]) if sources["personal"] else api
    if sources["export"]:
        resolved = _resolve(resolved, aggregates)
    winners = {}
    for key, value in resolved.items():
        if key == "date" or _is_empty(value):
            continue
        winners[key] = "mixed"
        for name in _WINNER_SIDES:
            if sides[name].get(key) == value:
                winners[key] = name
                break
    return {"state": "ok", "winners": winners, "sources": sources}


def restore_day_files(date_str: str, raw_bytes=None, summary_bytes=None) -> bool:
    """
    Puts back the exact bytes of a day's raw/ and/or summary/ file (v1.7.6.3, the way back of the
    migration snapshot). Nothing is resolved or recomputed: the bytes are what a snapshot held.
    None leaves that file alone. Each file is written through a temp file and replaced atomically.
    A restored raw file triggers the raw backup like write_day() does (lazy import, failure non-fatal).

    Returns True when everything asked for was written, False on any error (the temp files are
    removed; a file replaced before the error stays replaced). A date that is no date: False.
    """
    try:
        _date.fromisoformat(date_str)
    except (TypeError, ValueError):
        log.error(f"  Writer.restore_day_files: '{date_str}' is not a date")
        return False
    todo = []
    if raw_bytes is not None:
        todo.append((cfg.RAW_DIR, f"garmin_raw_{date_str}", raw_bytes))
    if summary_bytes is not None:
        todo.append((cfg.SUMMARY_DIR, f"garmin_{date_str}", summary_bytes))
    tmp = None
    try:
        for folder, stem, data in todo:
            folder.mkdir(parents=True, exist_ok=True)
            tmp = folder / f"{stem}.tmp"
            aio.write_tmp(tmp, data, fsync=aio.FSYNC_SOFT, mkdir=False)
            aio.replace_with_retry(tmp, folder / f"{stem}.json", attempts=aio.REPLACE_ATTEMPTS)
            tmp = None
    except Exception as e:
        log.error(f"  Writer: failed to restore {date_str}: {e}")
        if tmp is not None:
            try:
                tmp.unlink(missing_ok=True)
            except OSError as unlink_err:
                log.debug(f"  Writer: temp file {tmp.name} not removed: {unlink_err}")
        return False
    if raw_bytes is not None:
        try:
            import garmin_backup as _backup
            _backup.backup_raw(date_str)
        except Exception as e:
            log.error(f"  Writer: raw backup trigger failed for {date_str}: {e}")
    return True


def _write_summary_file(summary: dict, date_str: str) -> bool:
    """Writes summary/garmin_<date>.json atomically (the file part of write_summary_only; no resolution)."""
    try:
        summary_path = cfg.SUMMARY_DIR / f"garmin_{date_str}.json"
        tmp_summary  = cfg.SUMMARY_DIR / f"garmin_{date_str}.tmp"

        # atomic_io: makes the folder, writes garmin_<date>.tmp (soft fsync), swaps it over the summary
        # (tried again for a moment when the file is locked); a failed write removes its own .tmp.
        aio.write_atomic(summary_path, json.dumps(summary, ensure_ascii=False, indent=2),
                         fsync=aio.FSYNC_SOFT, attempts=aio.REPLACE_ATTEMPTS, tmp=tmp_summary)

        log.debug(f"  Writer: summary written for {date_str} (raw/ untouched)")
        return True

    except Exception as e:
        log.error(f"  Writer: failed to write summary for {date_str}: {e}")
        return False


def read_raw(date_str: str) -> dict:
    """
    Reads and returns the raw file for a given date.

    Used exclusively by the self-healing loop in garmin_collector.py —
    no API call, no re-download. Returns empty dict on any error.

    Parameters
    ----------
    date_str : str — date in YYYY-MM-DD format

    Returns
    -------
    dict — parsed raw data, or {} if file is missing or corrupt
    """
    raw_path = cfg.RAW_DIR / f"garmin_raw_{date_str}.json"

    if not raw_path.exists():
        log.warning(f"  Writer.read_raw: file not found for {date_str}")
        return {}

    try:
        with open(raw_path, encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        log.error(f"  Writer.read_raw: failed to read {date_str}: {e}")
        return {}


def read_summary(date_str: str) -> dict:
    """
    Reads and returns the summary file for a given date.

    Used by the schema-migration loop in garmin_collector.py to check
    the stored schema_version before deciding whether to rewrite.
    Returns empty dict if file is missing or corrupt.

    Parameters
    ----------
    date_str : str — date in YYYY-MM-DD format

    Returns
    -------
    dict — parsed summary data, or {} if file is missing or corrupt
    """
    summary_path = cfg.SUMMARY_DIR / f"garmin_{date_str}.json"

    if not summary_path.exists():
        log.debug(f"  Writer.read_summary: file not found for {date_str}")
        return {}

    try:
        with open(summary_path, encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        log.error(f"  Writer.read_summary: failed to read {date_str}: {e}")
        return {}
