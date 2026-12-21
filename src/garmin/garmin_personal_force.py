#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
garmin_personal_force.py — the Personal Force-Refetch: phase 1 the preview (v1.7.9.6, block P5c-1), phase 2 the commit (P5c-2b)

A forced new fetch of days that the Personal store already holds (or holds damaged): fetch the days again, compare them with
the stored ones and show what would change (phase 1, preview()), then write what the user confirmed (phase 2, commit()).
preview() reads and writes nothing: no silo file, no counter, no summary, no quality log, no backup. commit() writes only
through the sole writers (see below). The app reaches it through garmin_personal_force_run and the dialog of
app/outputs/force_refetch_personal.py (variant B, block P6f).

    out = preview(api, ["2026-12-01", "2026-12-02"], should_stop=None, today=None)
    out["results"]       one entry per day, in the order given (see below)
    out["stop_reason"]   None, "user", "key", "rate_limit", "auth", "budget" or "stop" (the preview ended there)

Why in memory (decision D1, 2026-12-12)
---------------------------------------
Build A (garmin_collector.run_force_refetch_preview) writes source/ in the preview and puts it back when the day is rejected.
The Personal store has two files per day and one sole writer (garmin_personal_writer); a preview that writes would need a way back
for every rejected day. Here the day is fetched into memory, judged with the same steps as the Personal run (adapter, normalizer,
assess_quality) and compared with the stored raw day (garmin_quality.compare_source_fields, the 14 KNOWN_FIELDS; fields the Personal
API never gives are None on both sides and never count as changed). Only the commit writes.

One day (in the order of the days given)
----------------------------------------
 1. should_stop() is asked before every day: True ends the preview (stop_reason "user"), the days before stay in the result.
 2. The day must be a real calendar day before `today` (garmin_personal_day._check_day, the rule of the Personal run); otherwise
    the entry has error "invalid_day" and nothing is fetched. A day that is listed twice is handled once (the first position).
 3. The stored day is read (garmin_personal_writer.load_source and load_day), BEFORE any call:
      "unreadable" (an I/O error on either file: the file may be fine)    -> error "stored_unreadable", nothing fetched
      a file of a newer schema than this program writes                    -> error "stored_newer_schema", nothing fetched
        (the store never replaces such a file, not even forced, so the 8 calls would be wasted)
      "damaged" (not JSON, not an object)                                 -> fetched; the store treats it as missing and
                                                                              replaces it when forced; the comparison base is empty
      "missing" (no file)                                                 -> fetched; had_prior_data False
 4. fetch_answers (garmin_personal_day): the 8 endpoints, one call each. A stop error of the access module (key, 401, 429,
    budget) is NOT caught for the day: it ends the preview (stop_reason), the day it came on has no entry (nothing half
    done). Every other exception of a day becomes an entry with error "error" (only the exception type is logged) and the
    preview goes on. There is no stop after three bad days in a row (the budget of PersonalApi(max_calls=...) limits it).
 5. An endpoint that failed -> error "endpoints_failed", failed_endpoints, writable False, nothing compared: a day without
    all answers must not replace a fuller stored day (decision H4).
 6. The raw day is built (garmin_personal_adapter.build_raw), normalised (source "api") and judged (assess_quality). The
    stored day is judged the same way ("failed" when there is none): quality_before. The fields that differ: fields_changed.
 7. writable is True only for a day with no error and the label "high" or "standard". A new label "failed" is no error, but the
    day is not writable (the store refuses a day without a value; decision H5).

An entry (all keys are always there)
-----------------------------------
    date ("" for an item that is no text), error (None or a fixed word), prior_state ("ok" | "damaged" | "missing" | "unreadable" | "newer"; None if the day was
    not read), had_prior_data (a stored file with a day: raw or source readable), quality_before, quality_after (None where
    not computed), fields_changed (names, in KNOWN_FIELDS order), failed_endpoints (a new list), writable,
    _responses and _raw (the fetched answers and the raw day for the commit: only for a writable day, otherwise None; they live in
    memory only and are never logged).

The commit (v1.7.9.6, block P5c-2b)
-----------------------------------
    out = commit(results, confirmed)   # results: preview(...)["results"]; confirmed: the days the user kept (list, tuple, set)
    out["results"]   one entry per day of `results` (in its order), then one per confirmed day that is not in it
    out["finish"]    what the quality log got (see finish_days)
No call of the API. Nothing is written but through the owners: the silo and the counter (garmin_personal_writer), summary/
(garmin_writer.rebuild_summary), the safety copies (garmin_force_refetch) and the quality log (garmin_personal_finish).
Per confirmed and writable day (error None, writable True, _responses and _raw dicts, _raw date = the day), in this order:
  1. snapshot_personal() and snapshot_summary(). If one of the three files is "failed" (a copy could not be made, or the day
     is no calendar day) nothing is written: outcome "no_snapshot". A file that did not exist is "absent" and allows it.
  2. force_write_day(): "kept" (a newer schema stands in the store) -> outcome "kept", nothing else; "failed" ->
     restore_personal(), outcome "write_failed"; "written" and "unchanged" go on (an unchanged day is made good in the
     same way: summary and mark).
  3. rebuild_summary(): False -> restore_personal() and, if the summary was copied, restore_summary() (the writer replaces
     atomically, the second is for a write that broke half way), outcome "summary_failed".
  4. reset_empty_answer(): only now, so that a way back never has to touch the counter; None -> counter_unwritable, a note.
  After step 3 nothing is rolled back any more. An unexpected exception of a day rolls back only if it came before the
  end of step 3 (outcome "error"); the other days go on.
A day that is not confirmed is "rejected", one that is confirmed but not writable "not_writable", one that is confirmed
but not in `results` "not_in_preview"; none of them is touched. Before the first write, once, the quality log is looked at
(under QUALITY_LOCK): if it is not usable (garmin_personal_finish.log_is_usable) no day is written (outcome
"log_not_usable"), because a day written without its mark would keep the MCP cache on the old values for good (the catch-up
of the Personal run marks only days that have no mark yet). After the days, finish_days() runs once for the days that
were written.

finish_days(days) — the part for the quality log; public so that it can be run again
---------------------------------------------------------------------------------------
Under QUALITY_LOCK: load the log, garmin_personal_finish.apply_personal(data, days, days) (the entry of a day that has none,
the mark entry["personal"] and last_checked of every day; an existing entry is never relabelled; no other day is touched),
save once if something changed. Returns {ran, days, saved, changed, counts, reason}; reason None, "log_not_usable",
"save_failed" or "error" (saved False for these three, None if nothing had to be saved) or "incomplete" (it saved or had
nothing to save, but counts["no_entry"] or counts["failed_days"] is above 0: a day got no mark, so read `counts` and
`days`; the three others come first). If it did not save, the days
stay written and the caller runs finish_days(out["finish"]["days"]) again: it touches no silo file and no safety copy (a
second commit of a day would overwrite the safety copies with the new state). It may still make the summary and the
entry of a day that has none (garmin_personal_finish.apply_personal): hand it only the days of out["finish"]["days"].

Contract for the caller: QUALITY_LOCK must NOT be held when commit() or finish_days() is called (it is a plain Lock and not
re-entrant); both take it themselves, commit() only around the look at the log and around finish_days(), not around the days.
Against a second Personal run (block P6c-2): commit() takes the lock of garmin_personal_lock (personal/personal_run.lock) when
there is a day to write, before the look at the log, and holds it to the end, finish_days() included. A lock that is held, or
cannot be taken, ends the commit with the outcome "locked" for every day to write and finish["reason"] "locked" or
"lock_unavailable"; it is not waited for. finish_days() takes no such lock (it writes the quality log only, under QUALITY_LOCK);
inside commit() the lock is held, and a second handle of the same process would be "busy". preview() takes no lock (it reads only).

Known limits
------------
 - A stored day of the Personal store is compared in the raw form (garmin_data/personal/raw): the source file is read only for its
   state and schema version, its content is not compared.
 - The label of an existing quality-log entry is not looked at: the preview shows quality_before and quality_after of the days
   themselves. The commit (P5c-2) never relabels an existing entry (garmin_quality.record_personal_entries).
 - A should_stop() that raises leaves preview() with the exception (the days read so far are lost).
 - A preview is not excluded from a run that writes (it reads only; a day stored in between shows in the commit as a day that
   changed). Two commits, or a commit and a Personal run, exclude each other (block P6c-2); the importer, silo repair and the
   collector's own process do not take the lock.
 - Nothing in a log line or in an entry (but _responses and _raw) is a value of a day, the key or a token: only the day, fixed
   words, the label words and counts.
 - commit(): a day without an earlier file has no way back; if the write breaks half way a half day can stay (the words of
   `restore` say so). A day that had only one of its two files is put back in that file only (the other one stays new:
   restore() says no_snapshot for it). A second commit of the same day overwrites the safety copies of the first (a way
   back exists only to the state before the last commit); this holds for a second commit that is then refused with
   "no_snapshot" as well, because both safety copies are made before that check. An existing quality-log entry is never
   relabelled.
 - commit(): garmin_writer.restore_day_files logs a line with a path and an error text when it fails (older code).
 - "committed" is the word of the day; whether the quality log got its entry and mark is in out["finish"] (read it).
"""

import copy
import logging
from datetime import date, datetime

import garmin_config as cfg
import garmin_force_refetch as ffr
import garmin_normalizer as normalizer
import garmin_personal_adapter as adapter
import garmin_personal_api as papi
import garmin_personal_day as day_mod
import garmin_personal_finish as fin
import garmin_personal_lock as plock
import garmin_personal_writer as writer
import garmin_quality as quality
import garmin_writer as gw

log = logging.getLogger(__name__)

ERR_INVALID_DAY = "invalid_day"
ERR_UNREADABLE = "stored_unreadable"
ERR_NEWER = "stored_newer_schema"
ERR_ENDPOINTS = "endpoints_failed"
ERR_OTHER = "error"

_WRITABLE = ("high", "standard")             # the labels the Personal run stores (garmin_personal_day._WRITABLE)

# The way a stop error of the access module is named in the result; the same words as the Personal run (a test holds both).
_STOP_REASONS = (
    (papi.PersonalKeyError, "key"),
    (papi.PersonalRateLimited, "rate_limit"),
    (papi.PersonalAuthError, "auth"),
    (papi.PersonalBudgetExhausted, "budget"),
)
_STOP_OTHER = "stop"                         # a PersonalStopError of no known kind
_STOP_USER = "user"

_TXT_BAD_DAYS = "days must be a list of texts YYYY-MM-DD"
_TXT_BAD_RESULTS = "results must be a list or tuple of preview entries (dicts with a text date), every day once"
_TXT_BAD_CONFIRMED = "confirmed must be a list, tuple or set of texts YYYY-MM-DD"
_TXT_BAD_FINISH_DAYS = "days must be a list, tuple or set of texts YYYY-MM-DD (real calendar days)"
_TXT_BAD_TODAY = "today must be a datetime.date (a datetime is not one) or None"

# The words of one day of commit()
OUT_COMMITTED = "committed"
OUT_REJECTED = "rejected"
OUT_NOT_WRITABLE = "not_writable"
OUT_NOT_IN_PREVIEW = "not_in_preview"
OUT_NO_SNAPSHOT = "no_snapshot"
OUT_LOG_NOT_USABLE = "log_not_usable"
OUT_KEPT = "kept"
OUT_WRITE_FAILED = "write_failed"
OUT_SUMMARY_FAILED = "summary_failed"
OUT_ERROR = "error"
OUT_LOCKED = "locked"                       # another Personal run or commit holds the lock (or it cannot be taken): nothing was written

# The reasons of finish_days() when the log did not get what it should
FIN_LOG_NOT_USABLE = "log_not_usable"
FIN_SAVE_FAILED = "save_failed"
FIN_ERROR = "error"
FIN_LOCKED = "locked"                       # reason of the commit when the lock is held by another run
FIN_LOCK_UNAVAILABLE = "lock_unavailable"   # reason of the commit when the lock cannot be taken
FIN_INCOMPLETE = "incomplete"               # saved (or nothing to save), but a day got no mark (counts no_entry / failed_days)


# ═════════════════════════════════════════════════════════════
#  Helpers
# ═════════════════════════════════════════════════════════════

def _stop_reason(error) -> str:
    """The word for a stop error of the access module."""
    for exc_class, reason in _STOP_REASONS:
        if isinstance(error, exc_class):
            return reason
    return _STOP_OTHER


def _entry(day_text: str, **values) -> dict:
    """An entry with every key present (see the module docstring)."""
    entry = {"date": day_text, "error": None, "prior_state": None, "had_prior_data": False,
             "quality_before": None, "quality_after": None, "fields_changed": [], "failed_endpoints": [],
             "writable": False, "_responses": None, "_raw": None}
    entry.update(values)
    return entry


def _newer(doc) -> bool:
    """True for a stored file whose schema_version is above the one this program writes (the store never replaces it)."""
    version = doc.get("schema_version") if isinstance(doc, dict) else None
    return isinstance(version, int) and not isinstance(version, bool) and version > writer.PERSONAL_SCHEMA_VERSION


def _read_stored(day_text: str):
    """(prior_state, had_prior_data, stored raw day dict or {}) of the two stored files of a day. Reads only."""
    src_state, src_doc = writer.load_source(day_text)
    raw_state, raw_doc = writer.load_day(day_text)
    states = (src_state, raw_state)
    if "unreadable" in states:
        return "unreadable", False, {}
    if _newer(src_doc) or _newer(raw_doc):
        return "newer", True, {}
    had = "ok" in states
    if "damaged" in states:
        prior = "damaged"
    elif had:
        prior = "ok"
    else:
        prior = "missing"
    stored_raw = raw_doc.get("raw") if raw_state == "ok" and isinstance(raw_doc.get("raw"), dict) else {}
    return prior, had, stored_raw


def _label_of(raw: dict) -> str:
    """The quality label of a raw day (like the Personal run: normalised with source "api"); "failed" for no day at all."""
    if not raw:
        return "failed"
    return quality.assess_quality(normalizer.normalize(copy.deepcopy(raw), source="api"))


def _preview_day(api, day_text: str, day_date: date) -> dict:
    """The entry of one day. Stop errors of the access module leave this function."""
    prior, had, stored_raw = _read_stored(day_text)
    if prior == "unreadable":
        log.warning(f"  Personal Force-Refetch preview: {day_text} — the stored day cannot be read (I/O error), not fetched")
        return _entry(day_text, error=ERR_UNREADABLE, prior_state=prior)
    if prior == "newer":
        log.warning(f"  Personal Force-Refetch preview: {day_text} — the stored day is of a newer schema, not fetched")
        return _entry(day_text, error=ERR_NEWER, prior_state=prior, had_prior_data=True)

    responses, failed = day_mod.fetch_answers(api, day_date)
    if failed:
        log.warning(f"  Personal Force-Refetch preview: {day_text} — {len(failed)} endpoint(s) failed, not writable")
        return _entry(day_text, error=ERR_ENDPOINTS, prior_state=prior, had_prior_data=had,
                      failed_endpoints=list(failed))

    new_raw = adapter.build_raw(day_text, responses)
    label_after = quality.assess_quality(normalizer.normalize(copy.deepcopy(new_raw), source="api"))
    label_before = _label_of(stored_raw)
    changed = quality.compare_source_fields(stored_raw, new_raw) if stored_raw else []
    writable = label_after in _WRITABLE
    log.info(f"  Personal Force-Refetch preview: {day_text} — {label_before} → {label_after} | {len(changed)} field(s) changed")
    return _entry(day_text, prior_state=prior, had_prior_data=had, quality_before=label_before, quality_after=label_after,
                  fields_changed=list(changed), writable=writable,
                  _responses=responses if writable else None, _raw=new_raw if writable else None)


# ═════════════════════════════════════════════════════════════
#  Public function
# ═════════════════════════════════════════════════════════════

def preview(api, days, should_stop=None, today=None) -> dict:
    """
    Phase 1 of the Personal Force-Refetch (see the module docstring). Fetches and compares, writes nothing.

    api         : a connected PersonalApi (or a stand-in with fetch_day(name, date) -> (status, data))
    days        : a list (or tuple) of texts YYYY-MM-DD; anything else is a ValueError with fixed text (before any call)
    should_stop : None or a callable returning True when the user stopped it; asked before every day
    today       : datetime.date (not a datetime), default date.today() (a test hands one in); anything else is a ValueError with
                  fixed text before any call (it would otherwise read as "invalid_day" for every day)

    Returns {"results": [entries], "stop_reason": None | "user" | "key" | "rate_limit" | "auth" | "budget" | "stop"}.
    Never raises for the failure of a day or for a stop error of the access module; a should_stop() that raises does.
    """
    if isinstance(days, (str, bytes)) or not isinstance(days, (list, tuple)):
        raise ValueError(_TXT_BAD_DAYS)
    if today is not None and (isinstance(today, datetime) or not isinstance(today, date)):
        raise ValueError(_TXT_BAD_TODAY)

    results, seen, stop_reason = [], set(), None
    for item in days:
        if should_stop is not None and should_stop():
            log.info(f"  Personal Force-Refetch preview: stopped after {len(results)} day(s).")
            stop_reason = _STOP_USER
            break
        key = item if isinstance(item, str) else None
        if key is not None and key in seen:
            continue                                        # a day twice in the list: handled once
        if key is not None:
            seen.add(key)
        try:
            day_date = day_mod._check_day(item, today)      # noqa: SLF001 — the one rule for "a day of the Personal run"
        except ValueError:
            log.warning("  Personal Force-Refetch preview: a day was skipped (not a real day before today)")
            results.append(_entry(key if key is not None else "", error=ERR_INVALID_DAY))
            continue
        day_text = day_date.isoformat()
        try:
            results.append(_preview_day(api, day_text, day_date))
        except papi.PersonalStopError as e:
            stop_reason = _stop_reason(e)
            log.error(f"  Personal Force-Refetch preview: stopped on {day_text} ({stop_reason}), the day has no entry")
            break
        except Exception as e:                              # noqa: BLE001 — one day must not stop the others
            log.error(f"  Personal Force-Refetch preview: {day_text} — error ({type(e).__name__})")
            results.append(_entry(day_text, error=ERR_OTHER))
    return {"results": results, "stop_reason": stop_reason}


# ═════════════════════════════════════════════════════════════
#  Phase 2: the commit (v1.7.9.6, P5c-2b)
# ═════════════════════════════════════════════════════════════

def _is_iso_day(value) -> bool:
    """True for a text that is exactly a calendar day YYYY-MM-DD (ASCII digits, a real day)."""
    try:
        return isinstance(value, str) and date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def _out(day_text, outcome) -> dict:
    """The entry of one day of commit() with every key present."""
    return {"date": day_text, "outcome": outcome, "written": None, "snapshot": None, "restore": None,
            "counter_unwritable": False}


def _is_writable(entry, day_text) -> bool:
    """A preview entry that commit() may write: no error, writable, the data of the preview, and a raw day of this very day."""
    raw = entry.get("_raw")
    return (_is_iso_day(day_text) and entry.get("error") is None and entry.get("writable") is True
            and isinstance(entry.get("_responses"), dict) and isinstance(raw, dict) and raw.get("date") == day_text)


def _check_commit_args(results, confirmed) -> set:
    """The set of the confirmed days; a ValueError with fixed text (before anything is written) for anything else."""
    if not isinstance(results, (list, tuple)):
        raise ValueError(_TXT_BAD_RESULTS)
    days = []
    for entry in results:
        if not isinstance(entry, dict) or not isinstance(entry.get("date"), str):
            raise ValueError(_TXT_BAD_RESULTS)
        if _is_iso_day(entry["date"]):
            days.append(entry["date"])
    if len(set(days)) != len(days):                         # two entries of one day: the second safety copy would be the forced state
        raise ValueError(_TXT_BAD_RESULTS)
    if not isinstance(confirmed, (list, tuple, set, frozenset)) or not all(isinstance(d, str) for d in confirmed):
        raise ValueError(_TXT_BAD_CONFIRMED)
    return set(confirmed)


def _restore(day_text, with_summary) -> dict:
    """The way back of one day: restore_personal(), and restore_summary() if the summary was copied. {"personal", "summary"}:
    the result dicts of the two functions, None where not asked or where the call raised. Says so loudly if it is not complete."""
    back = {"personal": None, "summary": None}
    try:
        back["personal"] = ffr.restore_personal(day_text)
    except Exception as e:                                  # noqa: BLE001 — only the type is logged
        log.error(f"  Personal Force-Refetch commit: {day_text} — the way back of the silo raised ({type(e).__name__})")
    if with_summary:
        try:
            back["summary"] = ffr.restore_summary(day_text)
        except Exception as e:                              # noqa: BLE001
            log.error(f"  Personal Force-Refetch commit: {day_text} — the way back of the summary raised ({type(e).__name__})")
    complete = (isinstance(back["personal"], dict) and back["personal"].get("restored") is True
                and (not with_summary or (isinstance(back["summary"], dict) and back["summary"].get("restored") is True)))
    if not complete:
        log.error(f"  Personal Force-Refetch commit: {day_text} — the way back is not complete (see `restore` of the day): "
                  f"check the day by hand")
    return back


def _commit_day(day_text, entry):
    """(entry of the day, True if the day is done). Never raises an Exception: it ends in the outcome word."""
    out = _out(day_text, OUT_ERROR)
    stage = "start"                                         # start -> writing -> rebuilding -> rebuilt
    with_summary = False
    try:
        snap_personal = ffr.snapshot_personal(day_text)
        snap_summary = ffr.snapshot_summary(day_text)
        out["snapshot"] = {"personal": snap_personal, "summary": snap_summary}
        if "failed" in (snap_personal.get("raw"), snap_personal.get("source"), snap_summary.get("summary")):
            out["outcome"] = OUT_NO_SNAPSHOT
            log.warning(f"  Personal Force-Refetch commit: {day_text} — not written (a safety copy could not be made)")
            return out, False
        with_summary = snap_summary.get("snapshotted") is True

        stage = "writing"
        word = writer.force_write_day(day_text, entry["_responses"], entry["_raw"])
        out["written"] = word
        if word == writer.KEPT:
            out["outcome"] = OUT_KEPT
            log.warning(f"  Personal Force-Refetch commit: {day_text} — kept (the store holds a newer schema)")
            return out, False
        if word not in (writer.WRITTEN, writer.UNCHANGED):  # "failed" and any word this module does not know: nothing is trusted
            out["restore"] = _restore(day_text, with_summary=False)
            out["outcome"] = OUT_WRITE_FAILED
            log.warning(f"  Personal Force-Refetch commit: {day_text} — the store refused the day, put back")
            return out, False

        stage = "rebuilding"
        if not gw.rebuild_summary(day_text):
            out["restore"] = _restore(day_text, with_summary=with_summary)
            out["outcome"] = OUT_SUMMARY_FAILED
            log.warning(f"  Personal Force-Refetch commit: {day_text} — the summary could not be built, put back")
            return out, False

        stage = "rebuilt"
        if writer.reset_empty_answer(day_text) is None:
            out["counter_unwritable"] = True
            log.warning(f"  Personal Force-Refetch commit: {day_text} — the empty-answer counter could not be reset (see the line above)")
        out["outcome"] = OUT_COMMITTED
        log.info(f"  Personal Force-Refetch commit: {day_text} — committed ({word})")
        return out, True
    except Exception as e:                                  # noqa: BLE001 — one day must not stop the others
        log.error(f"  Personal Force-Refetch commit: {day_text} — error ({type(e).__name__})")
        if stage == "rebuilt":                              # the day is complete; only the note about the counter is lost
            out["counter_unwritable"] = True
            out["outcome"] = OUT_COMMITTED
            return out, True
        if stage in ("writing", "rebuilding"):
            out["restore"] = _restore(day_text, with_summary=with_summary and stage == "rebuilding")
        out["outcome"] = OUT_ERROR
        return out, False


def _log_usable_now():
    """(True, None) if the quality log may be extended, else (False, reason). One look under QUALITY_LOCK; the log is not changed."""
    try:
        with quality.QUALITY_LOCK:
            existed = cfg.QUALITY_LOG_FILE.exists()
            data = quality._load_quality_log()
            if fin.log_is_usable(data, existed):
                return True, None
    except Exception as e:                                  # noqa: BLE001
        log.error(f"  Personal Force-Refetch commit: the quality log could not be looked at ({type(e).__name__})")
        return False, FIN_ERROR
    log.error("  Personal Force-Refetch commit: the quality log is not usable (damaged, restored from a backup or empty): nothing is written")
    return False, FIN_LOG_NOT_USABLE


def finish_days(days) -> dict:
    """
    The part of a commit that belongs to the quality log, for the days that were written (see the module docstring). Public so
    that a finish that did not save can be run again without a second commit.

    days : list, tuple or set of texts YYYY-MM-DD (real calendar days); anything else is a ValueError with fixed text.
    Returns {"ran": bool, "days": sorted list, "saved": True | False | None, "changed": bool, "counts": dict | None,
    "reason": None | "log_not_usable" | "save_failed" | "error" | "incomplete"}. No days: ran False. "incomplete": the log was
    saved (or had nothing to save), but counts["no_entry"] or counts["failed_days"] is above 0, so a day got no mark; the three
    other reasons come first. Never raises for a failure of the log.
    """
    if not isinstance(days, (list, tuple, set, frozenset)) or not all(_is_iso_day(d) for d in days):
        raise ValueError(_TXT_BAD_FINISH_DAYS)
    days = sorted(set(days))
    result = {"ran": False, "days": days, "saved": None, "changed": False, "counts": None, "reason": None}
    if not days:
        return result
    result["ran"] = True
    try:
        with quality.QUALITY_LOCK:
            existed = cfg.QUALITY_LOG_FILE.exists()
            data = quality._load_quality_log()
            if not fin.log_is_usable(data, existed):
                result["saved"], result["reason"] = False, FIN_LOG_NOT_USABLE
                log.error("  Personal Force-Refetch finish: the quality log is not usable: nothing was entered; run finish_days again")
                return result
            changed, counts = fin.apply_personal(data, days, days)
            saved = True
            if changed:
                saved = quality._save_quality_log(data) is not False
    except Exception as e:                                  # noqa: BLE001
        result["saved"], result["reason"] = False, FIN_ERROR
        log.error(f"  Personal Force-Refetch finish: failed ({type(e).__name__}); run finish_days again")
        return result
    result["changed"], result["counts"] = bool(changed), counts
    if changed:
        result["saved"] = saved
        if not saved:
            result["reason"] = FIN_SAVE_FAILED
            log.error("  Personal Force-Refetch finish: the quality log could not be saved; run finish_days again")
    if result["reason"] is None and isinstance(counts, dict) and (counts.get("no_entry") or counts.get("failed_days")):
        result["reason"] = FIN_INCOMPLETE
        log.warning(f"  Personal Force-Refetch finish: not every day got its mark ({counts.get('no_entry', 0)} without an entry, "
                    f"{counts.get('failed_days', 0)} failed); see `counts` and `days`")
    return result


def commit(results, confirmed) -> dict:
    """
    Phase 2 of the Personal Force-Refetch (see the module docstring): writes the days the user confirmed.

    results   : the list `preview(...)["results"]` (entries as preview() made them; commit() does not change it)
    confirmed : list, tuple or set of day texts the user kept
    Anything else, an entry that is no dict with a text date, or two entries of one calendar day is a ValueError with fixed text
    before anything is written.

    Returns {"results": [one entry per day], "finish": finish_days-dict}. An entry: date, outcome ("committed" | "rejected" |
    "not_writable" | "not_in_preview" | "no_snapshot" | "log_not_usable" | "locked" | "kept" | "write_failed" | "summary_failed" |
    "error"), written (the word of the store or None), snapshot (the two results of the safety copies or None), restore (None
    or {"personal", "summary"}: the results of the way back), counter_unwritable. Never raises for the failure of a day.
    The caller must not hold QUALITY_LOCK. When there is a day to write, the lock against a second Personal run
    (garmin_personal_lock) is taken first and held to the end, finish_days() included; held by another run, or not to be taken:
    every day to write is "locked", nothing is written, finish["reason"] is "locked" or "lock_unavailable". Not waited for.
    """
    confirmed_days = _check_commit_args(results, confirmed)
    outs, todo = [], []
    for entry in results:
        day_text = entry["date"]
        if day_text not in confirmed_days:
            outs.append(_out(day_text, OUT_REJECTED))
        elif not _is_writable(entry, day_text):
            outs.append(_out(day_text, OUT_NOT_WRITABLE))
        else:
            outs.append(None)
            todo.append((len(outs) - 1, day_text, entry))
    listed = {entry["date"] for entry in results}
    missing = [_out(d, OUT_NOT_IN_PREVIEW) for d in sorted(confirmed_days - listed)]

    finish = {"ran": False, "days": [], "saved": None, "changed": False, "counts": None, "reason": None}
    if todo:
        lock = plock.try_lock(writer.lock_path())
        try:
            if not lock:
                for index, day_text, _entry in todo:
                    outs[index] = _out(day_text, OUT_LOCKED)
                finish["reason"] = FIN_LOCKED if lock.state == "busy" else FIN_LOCK_UNAVAILABLE
                log.warning(f"  Personal Force-Refetch: {finish['reason']}; nothing was written")
                return {"results": outs + missing, "finish": finish}
            usable, reason = _log_usable_now()
            if not usable:
                for index, day_text, _entry in todo:
                    outs[index] = _out(day_text, OUT_LOG_NOT_USABLE)
                finish["reason"] = reason
                return {"results": outs + missing, "finish": finish}
            done = []
            for index, day_text, entry in todo:
                outs[index], ok = _commit_day(day_text, entry)
                if ok:
                    done.append(day_text)
            if done:
                finish = finish_days(done)
        finally:
            lock.release()
    return {"results": outs + missing, "finish": finish}
