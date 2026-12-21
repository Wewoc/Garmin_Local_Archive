#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
garmin_personal_orchestrator.py — the Personal API run (v1.7.9.3, block P2c-2b-2; the finish step v1.7.9.4, block P3c-2c;
the backup step v1.7.9.5, block P4a-2b)

One run of Build B: which days, connect, the loop over the days, the finish step (summary/, quality-log entries and
marks), the result and the exit code. A thin orchestrator over shared leaf modules; there is no branch in the collector's main().
Nothing here is wired to the app or to a process start yet (P6e): no sys.exit, no session log, no print.

    result = run_personal(stop_event=None)        # a threading.Event (or anything with is_set()) or None

run_personal() never raises an Exception: every failure ends in the result (exit_code, stop_reason, message).
This holds for a valid stop_event (None, or an object with a callable is_set()): an is_set() that itself raises is
not caught, it leaves run_personal after the connection is closed and the finish step has run, like a
BaseException (KeyboardInterrupt). The one exception: during the backup step (9) the same is_set() is the stop check of
the backup, which counts an Exception of it as a failure of its part (see the limits).

Steps
-----
 1. Check the configuration, before any call (exit 1): GARMIN_MAX_DAYS_PER_SESSION below 0, GARMIN_SYNC_DATES set
    (not supported in Build B: it is refused, not ignored), GARMIN_SYNC_MODE unknown (checked here so that
    garmin_sync.resolve_date_range never reaches its sys.exit), a stop_event without is_set(). Every other exception
    of the start phase (the first day, the date range, the day lists, the choice of days) is exit 1 as well.
 2. first_day: the quality log is loaded for a moment (the loader may migrate an old file or restore a damaged one
    from a backup, like in the collector) and quality._set_first_day(data, None) works out the first day
    in memory only (devices, GARMIN_SYNC_FALLBACK, the oldest day of the log; no account profile in Build B). It is
    NOT saved: Build B never writes the root fields of the quality log (the collector saves first_day in its own run).
    The entries with source "personal" (made by the finish step, step 8) are left out of that calculation: otherwise the
    oldest day of the first run would become the start of the next run in mode auto and the days before it would never
    be fetched (decision E10, 2026-12-07). The copy is made in memory; the log is not changed.
    Without any source resolve_date_range falls back to 90 days (a warning). _set_first_day logs "first_day set" although
    nothing is saved here; that line is misleading in Build B and is left as it is.
 3. garmin_sync.resolve_date_range(first_day) gives the range (GARMIN_SYNC_MODE recent / range / auto).
 4. garmin_personal_run.select_days chooses the days (newest first): `own` = the days of the Personal store,
    `elsewhere` = the days that have a raw file in raw/ and in the bulk store (bulk/raw), `empties` = the counters of
    the store. summary/ and the legacy folder do not count (the bulk import makes a summary/ for every aggregate day).
    The raw days come from garmin_personal_finish.day_files (file names only); a raw/ that cannot be listed is a start
    error (exit 1), a raw/ that does not exist has no day. The same holds for the days of the Personal store (personal/raw,
    _own_days): the store's own list_days() reads a listing error as "no day" and is not used here (audit P3c, F1).
    A day that only the bulk aggregates hold counts as "no source" (decided 2026-12-06: it is fetched again,
    nothing can break: Build B writes only its own store). The budget is GARMIN_MAX_DAYS_PER_SESSION (0 = unlimited);
    a second call without the budget only counts the days that wait for the next run.
 5. No day: a message and exit 0, no connect, no PersonalApi. The finish step (step 8) still runs, with no day of this
    run, so that days of an earlier run that were stored but not finished are made good. The same holds for an empty
    date range. It does not run after a start error (exit 1).
 6. PersonalApi(max_calls=...) and connect(). A stop error there (key, 429, 401, budget) is exit 2; any other
    failure to connect is exit 3.
 7. The loop: before each day stop_event.is_set() (a stop by the user is exit 0). garmin_personal_day.process_day
    per day. A stop error of the access module ends the run (exit 2, stop_reason key / rate_limit / auth / budget);
    any other exception of a day is counted as an error and the run goes on (only the exception type is logged).
    Three days in a row without a usable answer (all 8 endpoints failed, or an exception) end the run (exit 3,
    stop_reason outage / errors; when both kinds are mixed, the third day decides the reason). Every other result
    of a day (stored, empty, not stored, some endpoints failed) starts the count again.
 8. Always at the end (also after a stop, an error or a KeyboardInterrupt): api.close(), then the finish step
    (garmin_personal_finish): the days of the Personal store get their summary/ file, their entry in the quality log
    (source "personal", only a day that has no entry and no raw file of the API) and the mark entry["personal"]. The
    days of the store are listed again here, not taken from the start of the run; a personal/raw that cannot be listed
    leaves the step out like an unusable log (finish_saved False, had_errors), it is never read as "no day". The quality log is loaded once and
    saved once, under QUALITY_LOCK for the time from load to save, and only if an entry was made or a mark set. Nothing
    is loaded when this run stored no day and the store holds none.
    The log is changed only if it is demonstrably readable (garmin_personal_finish.log_is_usable: a new archive, or a
    file with days or a first_day, and no "log unreadable" warning of the loader). Otherwise the whole step is left
    out: nothing is made, not even the summary/ files, the days stay pending for the next run, the log is written
    about loudly and had_errors is set (decision E8). summary/ is written only for a day that has none (E9). A failure
    of the step (an exception, a save that fails) sets had_errors and hides nothing else.
 9. Last of all (v1.7.9.5, P4a-2b), after the connection is closed and the finish step has run: the backup of the Personal
    store (garmin_backup_personal.backup_all: the day files of personal/raw and personal/source and the counter file;
    it looks first and works only when something is missing or changed). It runs on every end of the run except a start
    error (exit 1): after a normal end, an empty range or nothing to fetch, a failed connect, a stop error, the abort after
    three days, a stop by the user and a KeyboardInterrupt in the loop. The stop check handed to it is stop_event.is_set
    (None without an event): a stop by the user ends the backup quietly (ok stays True, stopped is True), a stop by the key,
    Garmin or the call budget does not set the event, the backup runs (it makes no API call). Non-fatal: a backup that is
    not ok is one warning and the field `backup`; the exit code and had_errors do not change (the data is stored, the next
    run or the sync start of the collector, step 3g-2, makes it good). Whether a failed backup is an error of the session
    log is left to the entry point (P6.5).

Before step 1 (block P6c-2): the settings are looked at (no file is made), then the lock against a second Personal run is taken
(garmin_personal_lock.try_lock on garmin_personal_writer.lock_path()) and held to the very end, also after an error and a
KeyboardInterrupt. A lock that is held by another run, or cannot be taken, ends the run before anything is read or written: exit 1,
stop_reason "locked" or "lock_unavailable", a fixed message, no PersonalApi, no connect, no other file. The lock is not waited for.

Exit codes: 0 the run ended normally (also with problems on single days, like the collector; also a stop by the user
and an empty date range), 1 the start failed (nothing was fetched), 2 a stop by the key, Garmin or the call budget,
3 the run was aborted (no connection, or three days in a row without a usable answer).

Result (dict): exit_code, stop_reason (None, "config", "locked", "lock_unavailable", "connect", "key", "rate_limit", "auth", "budget",
"stop", "user", "outage", "errors"), message (a fixed text), selected (days chosen for this run), waiting (days left for later runs),
given_up_before (days left out because they are given up), processed, stored, empty, endpoint_failed, write_failed,
errors, given_up_now (days that reached the limit in this run), counter_unwritable, stored_incomplete (stored although
an endpoint failed), finish (the counts of garmin_personal_finish.apply_personal: summaries, entries, existing, marked,
caught_up, no_entry, failed_days, skipped; None when the step did not run or had nothing to do), finish_saved (None: nothing to save
or not run, True, False: the log was not usable, the step failed or the log could not be saved), had_errors (errors, days
the store refused, counters that could not be written, a finish step that failed or was left out, days the finish step
could not enter), had_incomplete (days with a failed endpoint, stored or not): what the session log of the collector keeps as
"had errors" and "had incomplete" (the entry point of P6.5 uses them the same way). backup: None when the step did not run (a start
error), otherwise {"ok": bool, "stopped": bool} (only these two, no counts and no error text: the module logs them).

Known limits (decided with the maintainer on 2026-12-06)
-------------------------------------------------------
 - Two runs at the same time are excluded for what this function and the Force-Refetch commit write (block P6c-2): both take
   the lock of garmin_personal_lock (personal/personal_run.lock) for the whole run and refuse when it is held (exit 1,
   stop_reason "locked"; "lock_unavailable" when it cannot be taken at all, for example off Windows or without the folder).
   The importer, silo repair and the collector's own process are not covered (decided with P6e).
 - A persistent partial failure (for example 7 of 8 endpoints) never ends the run by itself: it ends with the budget.
 - A day that comes back in every run without being stored or counted (write_failed: the store refuses it; endpoint_failed:
   not stored, no counter) stays at the top of the newest-first list and uses a place of the day budget each time. With as
   many such days as the budget (GARMIN_MAX_DAYS_PER_SESSION, 30 by default) the older days are never reached. The result
   shows it (waiting, had_errors, had_incomplete); a counter for such days is left to P4/P5.
 - A hard abort (power loss) loses the entries and marks of the run's days; the days stay stored. A day that has no
   summary/ or no entry is finished again by the next run; a mark that is missing on a day that has an entry is made
   good by the next finish step (catch-up, P4d-1).
 - A quality log that the loader restored from a backup says "log unreadable" and stays closed to this step until
   another program has saved it (decision E8). The same holds for a file that reads as empty.
 - A summary/ file that exists is never made again here (E9): a day whose summary/ was made from the bulk aggregates
   gets its Personal values with the resolver of P6 or with regenerate_summaries.
 - summary/ is written under QUALITY_LOCK (as in garmin_collector._finish_aggregates); a large backlog holds the lock
   for as long as it takes.
 - The abort after three days and the stop at the call budget are hard stops in a background run (also the stop at a
   missing key, 401 and 429): the documentation round names them as an exception to "No hard stop in background
   pipelines" in GLA_GUIDELINES.md (not yet done, decided with the maintainer on 2026-12-06).
 - The quality log is read at the start and at the end only: a collector in another process that keeps the log in
   memory can overwrite a mark that was set in between.
 - After a stop by the user the backup (step 9) does nothing that is missing: a day stored in that run has no copy until the
   next run or the next sync start of the collector. A stop_event whose is_set() raises an Exception is counted by the
   backup as a failure of its part (backup ok False), it is not raised; a BaseException leaves run_personal.

Nothing in a log line or in the result is a value of a day, the key or a token: days, counts, fixed words and the
fixed texts of the access module.
"""

import copy
import logging
from datetime import date, timedelta

import garmin_backup_personal as bkp
import garmin_bulk_writer as bulk
import garmin_config as cfg
import garmin_personal_api as papi
import garmin_personal_day as day_mod
import garmin_personal_finish as fin
import garmin_personal_lock as plock
import garmin_personal_run as prun
import garmin_personal_writer as writer
import garmin_quality as quality
import garmin_sync as sync

log = logging.getLogger(__name__)

EXIT_OK = 0
EXIT_START = 1
EXIT_STOP = 2
EXIT_ABORT = 3

OUTAGE_ABORT_DAYS = 3                  # days in a row without a usable answer that end the run

# The call budget of PersonalApi: 8 calls per day, 1 for connect(), and a slack of 5 for a token renewal after 23 h (1)
# and a repeat after a 401 (2). A long run without a day limit gets one more call per 1000 days (a renewal every 23 h
# is one per about 10000 days). The budget is a safety net against a loop that runs away, not a limit of the days.
_BUDGET_SLACK = 5
_BUDGET_SLACK_PER_DAYS = 1000

_MODES = ("recent", "range", "auto")

_TXT_BUDGET_NEGATIVE = "GARMIN_MAX_DAYS_PER_SESSION must be 0 (unlimited) or a positive number of days"
_TXT_SYNC_DATES = "GARMIN_SYNC_DATES is not supported by the Personal run; clear it and start again"
_TXT_MODE = "GARMIN_SYNC_MODE must be recent, range or auto"
_TXT_STOP_EVENT = "stop_event must be None or have an is_set() method"
_TXT_PREPARE = "The Personal run could not be prepared ({kind})"
_TXT_CONNECT = "The Personal run could not connect ({kind})"
_TXT_RANGE_EMPTY = "The date range is empty (the start day is after the end day); nothing to fetch"
_TXT_NOTHING = "Nothing to fetch"
_TXT_USER = "Stopped by the user"
_TXT_OUTAGE = "Aborted: {n} days in a row without a usable answer (all endpoints failed)"
_TXT_ERRORS = "Aborted: {n} days in a row ended with an error"
_TXT_LOCKED = "Another Personal run or Force-Refetch is writing the Personal store; this run did not start (try again later)"
_TXT_LOCK_UNAVAILABLE = "The lock against a second Personal run could not be taken; this run did not start"
_TXT_BACKUP_NOT_OK = "Personal backup: not everything could be backed up (see the lines above) — tried again at the next run"
_TXT_BACKUP_FAILED = "Personal backup failed ({kind})"

_STOP_REASONS = (
    (papi.PersonalKeyError, "key"),
    (papi.PersonalRateLimited, "rate_limit"),
    (papi.PersonalAuthError, "auth"),
    (papi.PersonalBudgetExhausted, "budget"),
)


# ══════════════════════════════════════════════════════════════════════════════
#  Helpers
# ══════════════════════════════════════════════════════════════════════════════

def _new_result() -> dict:
    return {
        "exit_code": EXIT_OK, "stop_reason": None, "message": "",
        "selected": 0, "waiting": 0, "given_up_before": 0,
        "processed": 0, "stored": 0, "empty": 0, "endpoint_failed": 0, "write_failed": 0, "errors": 0,
        "given_up_now": 0, "counter_unwritable": 0, "stored_incomplete": 0,
        "finish": None, "finish_saved": None, "had_errors": False, "had_incomplete": False, "backup": None,
    }


def _end(result: dict, exit_code: int, reason, message: str) -> dict:
    result["exit_code"] = exit_code
    result["stop_reason"] = reason
    result["message"] = message
    return result


def _start_failed(result: dict, message: str) -> None:
    """A failure of the start phase: exit 1, nothing was fetched. Returns None (no days)."""
    log.error(f"  {message}")
    _end(result, EXIT_START, "config", message)
    return None


def _config_problem(stop_event):
    """The text of the first configuration problem, or None. Looks at nothing but the values."""
    if stop_event is not None and not callable(getattr(stop_event, "is_set", None)):
        return _TXT_STOP_EVENT
    if cfg.MAX_DAYS_PER_SESSION < 0:
        return _TXT_BUDGET_NEGATIVE
    if cfg.SYNC_DATES:
        return _TXT_SYNC_DATES
    if cfg.SYNC_MODE not in _MODES:
        return _TXT_MODE
    return None


def _first_day():
    """The first day of the archive, worked out in memory only (see the module docstring, step 2). The entries with
    source "personal" are left out: a shallow copy of the log gets a list without them, the log itself is not changed.
    A log whose "days" is not a list is handed on as it is (_set_first_day fails on it as before: a start error)."""
    with quality.QUALITY_LOCK:
        data = quality._load_quality_log()
        days = data.get("days")
        if isinstance(days, list):
            data = copy.copy(data)
            data["days"] = [e for e in days if not (isinstance(e, dict) and e.get("source") == "personal")]
        quality._set_first_day(data, None)
    return data.get("first_day")


def _own_days() -> list:
    """The days of the Personal store (sorted ISO days), from the file names of personal/raw only. A folder that does not
    exist has no day; every other listing error is raised (OSError), never read as "no day": an empty answer would let
    the finish step leave out the days of the store without a word. writer.list_days() is not used: it swallows the error."""
    return sorted(fin.day_files(cfg.PERSONAL_RAW_DIR, cfg.PERSONAL_FILE_PREFIX))


def _prepare(result: dict, stop_event, today: date):
    """The days of this run (a list, newest first) or None, with the result filled for a start that failed or has nothing to do."""
    try:
        problem = _config_problem(stop_event)
        if problem is not None:
            return _start_failed(result, problem)

        start, end = sync.resolve_date_range(_first_day())
        if start > min(end, today - timedelta(days=1)):
            log.warning(f"  {_TXT_RANGE_EMPTY}")
            _end(result, EXIT_OK, None, _TXT_RANGE_EMPTY)
            return None

        own = _own_days()
        elsewhere = fin.day_files(cfg.RAW_DIR, cfg.RAW_FILE_PREFIX) | set(bulk.list_days())
        empties = writer.load_empty_answers()
        try:
            days, given_up = prun.select_days(today, start, cfg.PERSONAL_WINDOW_DAYS, own, elsewhere, empties,
                                              cfg.EMPTY_ANSWER_LIMIT, cfg.MAX_DAYS_PER_SESSION, end=end)
            everything = days if not cfg.MAX_DAYS_PER_SESSION else prun.select_days(
                today, start, cfg.PERSONAL_WINDOW_DAYS, own, elsewhere, empties, cfg.EMPTY_ANSWER_LIMIT, 0, end=end)[0]
        except (TypeError, ValueError) as e:                # the texts of select_days are fixed and carry no value
            return _start_failed(result, _TXT_PREPARE.format(kind=str(e)))
    except sync.ConfigurationError as e:                    # its text names the two settings and their values, no secret
        return _start_failed(result, _TXT_PREPARE.format(kind=str(e)))
    except Exception as e:                                  # noqa: BLE001 — run_personal never raises an Exception
        return _start_failed(result, _TXT_PREPARE.format(kind=type(e).__name__))

    result["selected"] = len(days)
    result["waiting"] = len(everything) - len(days)
    result["given_up_before"] = given_up
    if given_up:
        log.info(f"  {given_up} day(s) given up, skipped (the Personal API answered empty "
                 f"{cfg.EMPTY_ANSWER_LIMIT} times)")
    if not days:
        log.info(f"  {_TXT_NOTHING}.")
        _end(result, EXIT_OK, None, _TXT_NOTHING)
        return None
    log.info(f"Personal run: {len(days)} day(s) to fetch, newest first ({days[0]} to {days[-1]}), "
             f"{result['waiting']} waiting for a later run")
    return days


def _call_budget(day_count: int) -> int:
    return len(day_mod.DAY_ENDPOINTS) * day_count + _BUDGET_SLACK + day_count // _BUDGET_SLACK_PER_DAYS


def _stop_reason(exc) -> str:
    for exc_class, reason in _STOP_REASONS:
        if isinstance(exc, exc_class):
            return reason
    return "stop"


def _stop(result: dict, exc) -> None:
    """A stop error of the access module ends the run (exit 2). Its text is fixed and carries no key."""
    log.warning(f"  Personal run stopped: {exc}")
    _end(result, EXIT_STOP, _stop_reason(exc), str(exc))


def _tally(result: dict, outcome: dict, stored: list) -> None:
    result["processed"] += 1
    kind = outcome["outcome"]
    if kind == day_mod.STORED:
        result["stored"] += 1
        stored.append(outcome["day"])
        if outcome["failed_endpoints"]:
            result["stored_incomplete"] += 1
    elif kind == day_mod.EMPTY:
        result["empty"] += 1
    elif kind == day_mod.ENDPOINT_FAILED:
        result["endpoint_failed"] += 1
    elif kind == day_mod.WRITE_FAILED:
        result["write_failed"] += 1
    if outcome["given_up"]:
        result["given_up_now"] += 1
    if outcome["counter_unwritable"]:
        result["counter_unwritable"] += 1


def _loop(result: dict, api, days: list, stop_event, today: date, stored: list) -> None:
    """The days, newest first. Ends with the result filled when a stop, an abort or the end of the list is reached."""
    in_a_row, last_kind = 0, None
    for i, day in enumerate(days, 1):
        if stop_event is not None and stop_event.is_set():
            log.info(f"  Stopped after {result['processed']} day(s).")
            _end(result, EXIT_OK, "user", _TXT_USER)
            return
        log.info(f"  [{i}/{len(days)}] {day}")
        try:
            outcome = day_mod.process_day(api, day, today=today)
        except papi.PersonalStopError as e:
            _stop(result, e)
            return
        except Exception as e:                              # noqa: BLE001 — a day that fails is counted, the run goes on
            result["errors"] += 1
            log.error(f"    Error on {day}: {type(e).__name__}")
            in_a_row, last_kind = in_a_row + 1, "errors"
        else:
            _tally(result, outcome, stored)
            all_failed = (outcome["outcome"] == day_mod.ENDPOINT_FAILED
                          and len(outcome["failed_endpoints"]) == len(day_mod.DAY_ENDPOINTS))
            in_a_row, last_kind = (in_a_row + 1, "outage") if all_failed else (0, None)
        if in_a_row >= OUTAGE_ABORT_DAYS:
            text = (_TXT_OUTAGE if last_kind == "outage" else _TXT_ERRORS).format(n=in_a_row)
            log.error(f"  {text}")
            _end(result, EXIT_ABORT, last_kind, text)
            return


def _finish(result: dict, stored: list) -> None:
    """The finish step (module docstring, step 8): one load, one save, only if something changed, never over a log that
    is not usable. Never raises an Exception; the result carries `finish` and `finish_saved`."""
    try:
        own = _own_days()
        if not stored and not own:
            return
        with quality.QUALITY_LOCK:
            existed = cfg.QUALITY_LOG_FILE.exists()
            data = quality._load_quality_log()
            if not fin.log_is_usable(data, existed):
                log.error("  The quality log is not usable (damaged, restored from a backup or empty): the Personal days "
                          "are stored, but nothing was entered; the next run tries again")
                result["finish_saved"] = False
                return
            changed, counts = fin.apply_personal(data, stored, own)
            saved = True
            if changed:
                saved = quality._save_quality_log(data) is not False
    except Exception as e:                                  # noqa: BLE001
        log.error(f"  The finish step failed ({type(e).__name__})")
        result["finish_saved"] = False
        return
    result["finish"] = counts
    result["finish_saved"] = saved if changed else None
    if not saved:
        log.error("  The quality log could not be saved (the entries and marks of this run are lost; the days are stored)")
    else:
        log.info(f"  Finish: {counts['summaries']} summary file(s), {counts['entries']} entry(ies) made, "
                 f"{counts['marked']} day(s) marked, {counts.get('caught_up', 0)} made good, {counts['failed_days']} day(s) failed")


def _flags(result: dict) -> None:
    """had_errors and had_incomplete, the two flags the entry point of P6.5 hands on (see the module docstring)."""
    result["had_errors"] = bool(result["errors"] or result["write_failed"] or result["counter_unwritable"]
                                or result["finish_saved"] is False or (result["finish"] or {}).get("failed_days"))
    result["had_incomplete"] = bool(result["endpoint_failed"] or result["stored_incomplete"])


def _backup(result: dict, stop_event) -> None:
    """The backup step (module docstring, step 9): garmin_backup_personal.backup_all with the stop check of the run. Fills
    result["backup"] with {"ok", "stopped"}; never raises an Exception; no exit code and no had_errors (decision D5)."""
    should_stop = stop_event.is_set if stop_event is not None else None
    try:
        out = bkp.backup_all(should_stop=should_stop)
        ok, stopped = bool(out.get("ok", False)), bool(out.get("stopped", False))
    except Exception as e:                                  # noqa: BLE001 — only the type is logged, an error text can carry a path
        log.warning(f"  {_TXT_BACKUP_FAILED.format(kind=type(e).__name__)}")
        result["backup"] = {"ok": False, "stopped": False}
        return
    result["backup"] = {"ok": ok, "stopped": stopped}
    if not ok:
        log.warning(f"  {_TXT_BACKUP_NOT_OK}")


def _close(api) -> None:
    if api is None:
        return
    try:
        api.close()
    except Exception as e:                                  # noqa: BLE001
        log.warning(f"  Closing the connection failed ({type(e).__name__})")


def _summary_line(result: dict) -> str:
    return (f"Personal run done: {result['stored']} stored, {result['empty']} empty, "
            f"{result['endpoint_failed']} with failed endpoints (not stored), {result['write_failed']} refused by the store, "
            f"{result['errors']} errors; {result['waiting']} day(s) waiting for a later run")


# ══════════════════════════════════════════════════════════════════════════════
#  Public functions
# ══════════════════════════════════════════════════════════════════════════════

def call_budget(day_count: int) -> int:
    """The call budget of a run over day_count days (the endpoint calls of the days plus the slack). Public for the Personal
    Force-Refetch (garmin_personal_force_run), which builds its own PersonalApi and must use the formula of a run."""
    return _call_budget(day_count)


def run_personal(stop_event=None) -> dict:
    """One run of the Personal API (see the module docstring). Returns the result dict; never raises an Exception."""
    result = _new_result()
    try:
        problem = _config_problem(stop_event)               # values only: a refused setting makes no folder and no lock file
    except Exception as e:                                  # noqa: BLE001 — run_personal never raises an Exception (a day limit of None, an is_set that raises)
        problem = _TXT_PREPARE.format(kind=type(e).__name__)
    if problem is not None:
        _start_failed(result, problem)
        return result
    lock = plock.try_lock(writer.lock_path())
    try:
        if not lock:
            reason, text = ("locked", _TXT_LOCKED) if lock.state == "busy" else ("lock_unavailable", _TXT_LOCK_UNAVAILABLE)
            log.warning(f"  {text}")
            return _end(result, EXIT_START, reason, text)
        return _run_locked(result, stop_event)
    finally:
        lock.release()


def _run_locked(result: dict, stop_event) -> dict:
    """The run itself (everything after the lock was taken); run_personal() releases the lock when this returns or raises."""
    today = date.today()
    days = _prepare(result, stop_event, today)
    if days is None:
        if result["exit_code"] == EXIT_OK:                  # nothing to fetch, or an empty range: not a start error
            _finish(result, [])
            _backup(result, stop_event)
            _flags(result)
        return result

    api, stored = None, []
    try:
        try:
            api = papi.PersonalApi(max_calls=_call_budget(len(days)))
            api.connect()
        except papi.PersonalStopError as e:
            _stop(result, e)
        except papi.PersonalApiError as e:                  # a request error of the token exchange: its text is fixed
            log.error(f"  The Personal run could not connect: {e}")
            _end(result, EXIT_ABORT, "connect", _TXT_CONNECT.format(kind=str(e)))
        except Exception as e:                              # noqa: BLE001
            log.error(f"  The Personal run could not connect ({type(e).__name__})")
            _end(result, EXIT_ABORT, "connect", _TXT_CONNECT.format(kind=type(e).__name__))
        else:
            _loop(result, api, days, stop_event, today, stored)
    finally:
        _close(api)
        _finish(result, stored)
        _backup(result, stop_event)

    _flags(result)
    if not result["message"]:
        result["message"] = _summary_line(result)
    log.info(f"  {_summary_line(result)}")
    return result
