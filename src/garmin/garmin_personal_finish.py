#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
garmin_personal_finish.py — what the Personal run leaves to be done in the archive (v1.7.9.4, block P3c-2b)

After a Personal run the days of the Personal store (personal/) need their place in the rest of the archive: a
summary/ file, an entry in the quality log and the mark entry["personal"]. This module does that on a quality log the
caller holds; the pattern is garmin_collector._apply_aggregates (the bulk daily values). It is not wired to the
orchestrator yet (block P3c-2c).

    days = day_files(cfg.RAW_DIR, cfg.RAW_FILE_PREFIX)             # the ISO days that have a file, from the names
    if log_is_usable(qdata, existed):                              # may the log be extended at all?
        changed, counts = apply_personal(qdata, stored, own)       # the caller saves it if `changed`

Who does what
-------------
 - summary/ belongs to garmin_writer: apply_personal() only calls writer.rebuild_summary(). It is called for a day
   that has NO summary/ file yet, never for a day that has one: a summary of a day that has a raw file of the API
   stays as it is (the concept: existing summaries are not made again), and a summary whose origin is unknown may
   be the last copy of values (REFERENCE_INVARIANTS, "last copy").
 - the entries and marks belong to garmin_quality: quality.record_personal_entries() creates the entry of a day
   that has none (source "personal", write False, recheck False), quality.record_personal_days() marks.
 - personal/ belongs to garmin_personal_writer: this module only reads it (load_day).
 - the caller (block P3c-2c) holds QUALITY_LOCK from loading the log until it has saved it; nothing here takes the
   lock, saves a log or touches a file but through those owners.

apply_personal(qdata, stored, own)
----------------------------------
`stored`: the days stored by this run. `own`: the days the Personal store holds now (listed again after the run, not
taken from the start of it). Both: ISO texts (YYYY-MM-DD); anything else is skipped and counted.
 1. pending = stored days + own days that lack a summary/ file or (lack an entry and a raw file of the API).
    A day that has a raw file of the API gets no entry here: it has (or will have) the entry of the API.
 2. For a pending day without summary/: writer.rebuild_summary(). It fails -> the day is a failed day.
 3. For a pending day without entry and without raw file: the Personal day is read (it must be readable, of a schema
    this program reads, name this very day and carry a content that gives the label "high" or "standard"), normalised
    like the Personal run does (source "api") and judged with garmin_quality.assess_quality. Label and fields go to
    quality.record_personal_entries() (one call for all days).
    The label comes from the Personal day alone, not from the resolved content of the concept (decision 5); decided
    by the maintainer (P3c, D4). It differs only for a day that also has bulk aggregates and no entry yet.
 4. The mark entry["personal"] (quality.record_personal_days) for the days of `stored` and the days that just got an
    entry, minus the failed days. Then the catch-up (quality.catch_up_personal_days, P4d-1): every other day of
    `own` that has an entry and no mark yet is marked as well (a crash before the log was saved, or an entry made
    later, leaves no day unmarked), minus the failed days; a day that carries the mark keeps it and its last_checked.
 A failed day gets no entry and no mark and is pending again in the next run. Nothing in a log line or in the
 result is a value of a day: only the day, fixed words and counts.

Returns (changed, counts). `changed`: the log has to be saved (an entry was created or a mark was set or made good). `counts`:
summaries, entries, existing, marked, caught_up, no_entry, failed_days, skipped. A log whose "days" is not a list: TypeError.

day_files(folder, prefix)
-------------------------
The ISO days of the files `prefix<day>.json` in a folder, from the file names only. A name whose day part is not
exactly an ISO day is skipped. A folder that does not exist has no day (a new archive has no raw/ yet). A folder that
exists but cannot be listed (a file instead of a folder, no permission) raises its OSError: it is never read as "no day",
because an empty answer would let the finish step make an entry for a day that has a raw file, or replace the summary of
a day whose summary/ cannot be seen. The listing is os.listdir: Path.glob (Python 3.13) swallows the error and returns [].

log_is_usable(qdata, existed)
-----------------------------
May the log be extended and saved? The loader hands a fresh empty log over when the file is damaged and no backup
helps, and a log restored from a backup says "log unreadable". Saving an extended copy of that would replace the
real file. So: True only when "days" is a list, "log unreadable" is not among the integrity warnings and the file did
not exist before the load (a new archive), or the log has a day or a first_day. `existed`: whether the log file
existed before it was loaded.

Known limits
------------
 - A day whose Personal file cannot be used and that has neither a raw file nor a summary/ stays pending in every
   run (a warning each time): the silo check (block P4) or a hand repair makes it good.
 - A log that was restored from a backup ("log unreadable") stays closed to this module until another program saves
   it (the maintainer decided: the finish step never replaces a log that was not readable).
 - The catch-up marks a day by its file name in personal/, as the bulk catch-up does: a day whose Personal file cannot be
   read is marked as well when it has an entry (the mark says "the day is in the store", not "the file is good"); the
   silo check (P4d-2) is where such a file is reported. A day without an entry gets no mark from it.
 - The summary/ of a day that came from bulk aggregates is not made again; the Personal values reach it with the
   later upgrade of Personal days (block P6) or with the regeneration of the summaries.
 - The test of the Personal day (schema, name, content) repeats the conditions of garmin_writer._usable_personal;
   a test holds both together.
"""

import copy
import logging
import os
from datetime import date

import garmin_config as cfg
import garmin_normalizer as normalizer
import garmin_personal_writer as pw
import garmin_quality as quality
import garmin_writer as writer

log = logging.getLogger(__name__)

_ENTRY_LABELS = ("high", "standard")      # the labels record_personal_entries accepts


# ══════════════════════════════════════════════════════════════════════════════
#  Helpers
# ══════════════════════════════════════════════════════════════════════════════

def _is_iso_day(value) -> bool:
    """True for a text that is exactly a calendar day YYYY-MM-DD (ASCII digits, a real day)."""
    if not isinstance(value, str):
        return False
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def _split_days(days):
    """(set of the ISO days in `days`, number of items that are none)."""
    good, bad = set(), 0
    for item in days:
        if _is_iso_day(item):
            good.add(item)
        else:
            bad += 1
    return good, bad


def _entry_item(day: str):
    """{"day", "label", "fields"} for the entry of a Personal day, or None (logged) when the day cannot give one."""
    state, doc = pw.load_day(day)
    if state != "ok":
        log.warning(f"  Personal finish: {day} — the Personal day cannot be read ({state}), no entry made")
        return None
    version, raw = doc.get("schema_version"), doc.get("raw")
    if (isinstance(version, bool) or not isinstance(version, int) or version < 1 or version > pw.PERSONAL_SCHEMA_VERSION
            or not isinstance(raw, dict) or raw.get("date") != day):
        log.warning(f"  Personal finish: {day} — the Personal day is not usable (schema, date or content), no entry made")
        return None
    try:
        normalized = normalizer.normalize(copy.deepcopy(raw), source="api")
        label = quality.assess_quality(normalized)
        fields = quality.assess_quality_fields(normalized)
    except Exception as e:                                  # noqa: BLE001 — one day must not stop the others
        log.warning(f"  Personal finish: {day} — the Personal day could not be judged ({type(e).__name__}), no entry made")
        return None
    if label not in _ENTRY_LABELS:
        log.warning(f"  Personal finish: {day} — the Personal day gives no usable label, no entry made")
        return None
    return {"day": day, "label": label, "fields": fields}


# ══════════════════════════════════════════════════════════════════════════════
#  Public functions
# ══════════════════════════════════════════════════════════════════════════════

def day_files(folder, prefix) -> set:
    """The ISO days of the files `prefix<day>.json` in `folder`, from the file names only (see the module docstring).
    A folder that does not exist has no day; every other OSError of the listing (not a folder, no permission) is raised."""
    days = set()
    try:
        names = os.listdir(folder)                          # not Path.glob: glob reads a listing error as an empty folder
    except FileNotFoundError:
        return days                                         # a folder that does not exist has no day
    for name in names:
        text = name[len(prefix):-len(".json")]
        if name.startswith(prefix) and name.endswith(".json") and _is_iso_day(text):
            days.add(text)
    return days


def log_is_usable(qdata, existed) -> bool:
    """May the quality log `qdata` be extended and saved (see the module docstring)? `existed`: the file existed before the load."""
    if not isinstance(qdata, dict) or not isinstance(qdata.get("days"), list):
        return False
    warnings = qdata.get("integrity_warnings")
    if warnings is not None and not isinstance(warnings, list):
        return False                                        # the loader always hands over a list: anything else is not trusted
    if warnings and "log unreadable" in warnings:
        return False
    if not existed:
        return True
    return bool(qdata["days"]) or bool(qdata.get("first_day"))


def apply_personal(qdata, stored, own):
    """What the Personal run leaves to be done, on the quality log `qdata` (see the module docstring). Returns (changed, counts)."""
    entries = qdata.get("days") if isinstance(qdata, dict) else None
    if not isinstance(entries, list):
        raise TypeError("apply_personal: the quality log's 'days' is not a list")

    stored_days, bad_stored = _split_days(stored)
    own_days, bad_own = _split_days(own)
    counts = {"summaries": 0, "entries": 0, "existing": 0, "marked": 0, "caught_up": 0, "no_entry": 0, "failed_days": 0,
              "skipped": bad_stored + bad_own}
    raw_days = day_files(cfg.RAW_DIR, cfg.RAW_FILE_PREFIX)
    summary_days = day_files(cfg.SUMMARY_DIR, cfg.SUMMARY_FILE_PREFIX)
    entry_dates = {entry.get("date") for entry in entries if isinstance(entry, dict)}
    pending = sorted(stored_days | {day for day in own_days
                                    if day not in summary_days or (day not in entry_dates and day not in raw_days)})

    failed, items = set(), []
    for day in pending:
        if day not in summary_days:
            if not writer.rebuild_summary(day):
                log.warning(f"  Personal finish: {day} — the summary could not be made, skipped")
                failed.add(day)
                continue
            counts["summaries"] += 1
        if day in entry_dates or day in raw_days:
            continue
        item = _entry_item(day)
        if item is None:
            failed.add(day)
        else:
            items.append(item)

    made = quality.record_personal_entries(qdata, items)
    counts["entries"], counts["existing"] = made["created"], made["existing"]
    entry_dates_now = {entry.get("date") for entry in entries if isinstance(entry, dict)}
    for item in items:
        if item["day"] not in entry_dates_now:                # no entry came out of it: not completed
            log.warning(f"  Personal finish: {item['day']} — no entry could be made, skipped")
            failed.add(item["day"])

    ready = sorted((stored_days | {item["day"] for item in items}) - failed)
    marks = quality.record_personal_days(qdata, ready)
    counts["marked"], counts["no_entry"] = marks["marked"], marks["no_entry"]
    counts["caught_up"] = quality.catch_up_personal_days(qdata, own_days - failed)
    counts["failed_days"] = len(failed)
    return bool(counts["entries"] or counts["marked"] or counts["caught_up"]), counts
