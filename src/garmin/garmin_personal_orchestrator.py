#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
garmin_personal_orchestrator.py — the Personal API run (v1.7.9.3, block P2c-2b-2)

One run of Build B: which days, connect, the loop over the days, the marks in the quality log, the result and
the exit code. A thin orchestrator over shared leaf modules; there is no branch in the collector's main().
Nothing here is wired to the app or to a process start yet (P6.5): no sys.exit, no session log, no print.

    result = run_personal(stop_event=None)        # a threading.Event (or anything with is_set()) or None

run_personal() never raises an Exception: every failure ends in the result (exit_code, stop_reason, message).
This holds for a valid stop_event (None, or an object with a callable is_set()): an is_set() that itself raises is
not caught, it leaves run_personal after the connection is closed and the marks are written, like a
BaseException (KeyboardInterrupt).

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
    Without any source resolve_date_range falls back to 90 days (a warning). _set_first_day logs "first_day set" although
    nothing is saved here; that line is misleading in Build B and is left as it is.
 3. garmin_sync.resolve_date_range(first_day) gives the range (GARMIN_SYNC_MODE recent / range / auto).
 4. garmin_personal_run.select_days chooses the days (newest first): `own` = the days of the Personal store,
    `elsewhere` = the days that have a raw file in raw/ and in the bulk store (bulk/raw), `empties` = the counters of
    the store. summary/ and the legacy folder do not count (the bulk import makes a summary/ for every aggregate day).
    A day that only the bulk aggregates hold counts as "no source" (decided 2026-12-06: it is fetched again,
    nothing can break: Build B writes only its own store). The budget is GARMIN_MAX_DAYS_PER_SESSION (0 = unlimited);
    a second call without the budget only counts the days that wait for the next run.
 5. No day: a message and exit 0, no connect, no PersonalApi.
 6. PersonalApi(max_calls=...) and connect(). A stop error there (key, 429, 401, budget) is exit 2; any other
    failure to connect is exit 3.
 7. The loop: before each day stop_event.is_set() (a stop by the user is exit 0). garmin_personal_day.process_day
    per day. A stop error of the access module ends the run (exit 2, stop_reason key / rate_limit / auth / budget);
    any other exception of a day is counted as an error and the run goes on (only the exception type is logged).
    Three days in a row without a usable answer (all 8 endpoints failed, or an exception) end the run (exit 3,
    stop_reason outage / errors; when both kinds are mixed, the third day decides the reason). Every other result
    of a day (stored, empty, not stored, some endpoints failed) starts the count again.
 8. Always at the end (also after a stop, an error or a KeyboardInterrupt): api.close(), then the marks: the
    days stored in this run are marked with quality.record_personal_days on a freshly loaded log, under
    QUALITY_LOCK for the time from load to save, and the log is saved once, only if at least one entry was marked
    (a log that is damaged or empty is never written over). A failure of the marks sets had_errors and hides
    nothing else.

Exit codes: 0 the run ended normally (also with problems on single days, like the collector; also a stop by the user
and an empty date range), 1 the start failed (nothing was fetched), 2 a stop by the key, Garmin or the call budget,
3 the run was aborted (no connection, or three days in a row without a usable answer).

Result (dict): exit_code, stop_reason (None, "config", "connect", "key", "rate_limit", "auth", "budget", "stop", "user",
"outage", "errors"), message (a fixed text), selected (days chosen for this run), waiting (days left for later runs),
given_up_before (days left out because they are given up), processed, stored, empty, endpoint_failed, write_failed,
errors, given_up_now (days that reached the limit in this run), counter_unwritable, stored_incomplete (stored although
an endpoint failed), marks (the dict of record_personal_days or None), marks_saved (None: nothing to save, True, False:
the marks could not be saved), had_errors (errors, days the store refused, counters that could not be written, marks failed),
had_incomplete (days with a failed endpoint, stored or not): what the session log of the collector keeps as
"had errors" and "had incomplete" (the entry point of P6.5 uses them the same way).

Known limits (decided with the maintainer on 2026-12-06)
-------------------------------------------------------
 - This block does not guard against two runs at the same time (the counter file is a read-modify-write without a
   lock): the entry point of P6.5 has to make sure that one run is going.
 - A persistent partial failure (for example 7 of 8 endpoints) never ends the run by itself: it ends with the budget.
 - A day that comes back in every run without being stored or counted (write_failed: the store refuses it; endpoint_failed:
   not stored, no counter) stays at the top of the newest-first list and uses a place of the day budget each time. With as
   many such days as the budget (GARMIN_MAX_DAYS_PER_SESSION, 30 by default) the older days are never reached. The result
   shows it (waiting, had_errors, had_incomplete); a counter for such days is left to P4/P5.
 - A hard abort (power loss) loses the marks of the run's days; the days stay stored. Marking them later belongs to the
   silo check (P4).
 - The abort after three days and the stop at the call budget are hard stops in a background run (also the stop at a
   missing key, 401 and 429): the documentation round names them as an exception to "No hard stop in background
   pipelines" in GLA_GUIDELINES.md (not yet done, decided with the maintainer on 2026-12-06).
 - The quality log is read at the start and at the end only: a collector in another process that keeps the log in
   memory can overwrite a mark that was set in between.

Nothing in a log line or in the result is a value of a day, the key or a token: days, counts, fixed words and the
fixed texts of the access module.
"""

import logging
from datetime import date, timedelta

import garmin_bulk_writer as bulk
import garmin_config as cfg
import garmin_personal_api as papi
import garmin_personal_day as day_mod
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
        "marks": None, "marks_saved": None, "had_errors": False, "had_incomplete": False,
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
    """The first day of the archive, worked out in memory only (see the module docstring, step 2)."""
    with quality.QUALITY_LOCK:
        data = quality._load_quality_log()
        quality._set_first_day(data, None)
    return data.get("first_day")


def _raw_days() -> set:
    """The ISO days that have a raw file (garmin_raw_YYYY-MM-DD.json) in raw/, from the file names only. Not
    garmin_sync.get_local_dates: that one also counts summary/ and the legacy folder, and the bulk import makes a
    summary/ for every day that only the bulk aggregates hold (such a day is no source for the Personal run). A name
    whose date part is not exactly an ISO day is skipped. An unreadable folder raises OSError (a start error)."""
    days = set()
    for path in cfg.RAW_DIR.glob(f"{cfg.RAW_FILE_PREFIX}*.json"):
        text = path.stem[len(cfg.RAW_FILE_PREFIX):]
        try:
            if date.fromisoformat(text).isoformat() == text:
                days.add(text)
        except ValueError:
            pass
    return days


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

        own = writer.list_days()
        elsewhere = _raw_days() | set(bulk.list_days())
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


def _mark(result: dict, stored: list) -> None:
    """Marks the stored days in the quality log: one load, one save, only if an entry was marked. Never raises an Exception."""
    if not stored:
        return
    try:
        with quality.QUALITY_LOCK:
            data = quality._load_quality_log()
            marks = quality.record_personal_days(data, stored)
            saved = True
            if marks["marked"] > 0:
                saved = quality._save_quality_log(data) is not False
    except Exception as e:                                  # noqa: BLE001
        log.error(f"  The marks in the quality log failed ({type(e).__name__})")
        result["marks_saved"] = False
        return
    result["marks"] = marks
    result["marks_saved"] = saved
    if not saved:
        log.error("  The quality log could not be saved (the marks of this run are lost; the days are stored)")
    else:
        log.info(f"  Marks: {marks['marked']} day(s) marked, {marks['no_entry']} without an entry in the quality log")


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
#  Public function
# ══════════════════════════════════════════════════════════════════════════════

def run_personal(stop_event=None) -> dict:
    """One run of the Personal API (see the module docstring). Returns the result dict; never raises an Exception."""
    result = _new_result()
    today = date.today()
    days = _prepare(result, stop_event, today)
    if days is None:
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
        _mark(result, stored)

    result["had_errors"] = bool(result["errors"] or result["write_failed"] or result["counter_unwritable"]
                                or result["marks_saved"] is False)
    result["had_incomplete"] = bool(result["endpoint_failed"] or result["stored_incomplete"])
    if not result["message"]:
        result["message"] = _summary_line(result)
    log.info(f"  {_summary_line(result)}")
    return result
