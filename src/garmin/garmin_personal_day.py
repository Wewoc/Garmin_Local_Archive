#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
garmin_personal_day.py — one day of the Personal run (v1.7.9.3, block P2c-2a)

Fetches one calendar day from the Personal API, judges it and hands it to the store. The run itself (which
days, connect, the loop, the first-day mark, the exit code) is block P2c-2b and calls process_day() per day.
Nothing here is wired to the collector or the app yet.

    result = process_day(api, "2026-12-01")        # api: a connected garmin_personal_api.PersonalApi

Steps of one day
----------------
 1. fetch_answers(): the 8 endpoints of DAY_ENDPOINTS, one call each (range endpoints with start == end).
    A stop error (key, 401, 429, budget) is not caught: it leaves process_day() with nothing written and
    nothing counted, the run (P2b) ends on it. PersonalRequestError and PersonalTruncatedError end only that
    endpoint: its name goes to `failed`, its answer is missing. "No content" (HTTP 204, an empty body) is an
    answer (None), not an error. Every other exception is not caught either.
 2. The raw day is built (garmin_personal_adapter.build_raw), normalised (source "api") and given the quality
    label of the collector (garmin_quality.assess_quality).
 3. The label decides, like in the collector (garmin_collector._should_write and _count_empty_answer):
      "high" / "standard"   -> garmin_personal_writer.write_day, outcome "stored" (written, unchanged and kept
                               all count as stored) and the empty-answer counter of the day starts over;
                               "write_failed" if the store refused (not counted, the store logged why)
      "failed", an endpoint   -> outcome "endpoint_failed": not written, not counted (a failing endpoint is no
        had failed               answer; it may be the network), warned
      "failed", none failed   -> outcome "empty": a clear empty answer, counted (record_empty_answer);
                               the line "given up" is logged by this module when the limit is reached
    A day stored although endpoints failed is warned about and listed in the result; like in the collector
    it is not completed automatically (select_days skips a day the store has). Completing it belongs to the
    silo check (P4) or the forced new fetch (P5).
 4. A counter that could not be written (record/reset return None: unreadable, newer or unknown schema, write
    error) is warned about and flagged in the result (`counter_unwritable`): for an empty day that day comes
    back in every run, for a stored one the day is in the store and the flag is only a note.

Known limits (pinned by tests, decided with the maintainer on 2026-12-05)
------------------------------------------------------------------------
 - The label comes from assess_quality only, the validator of the collector is not run here (so the cap
   "more than 3 out_of_range warnings: high becomes standard" does not exist for this source).
 - A day whose answers hold values only outside the daily summary and the intraday heart rate (for example only
   sleep) has the label "failed" and counts as empty; its answers are not stored.
 - A day the store refuses for its content (write_failed) is fetched again in every run; it is not counted.
 - A stop in the middle of a day throws away the answers fetched so far; the day is neither written nor counted.
 - No validator, no quality log, no lock, no sys.exit: this module only fetches, judges and calls the store.

Nothing in a log line or in the result is a value of a day, the key or a token: only the day, endpoint names,
the label, counts and fixed words.
"""

import logging
import re
from datetime import date, datetime

import garmin_config as cfg
import garmin_normalizer as normalizer
import garmin_personal_adapter as adapter
import garmin_personal_api as papi
import garmin_personal_writer as writer
import garmin_quality as quality

log = logging.getLogger(__name__)

# The endpoints garmin_personal_adapter.build_raw reads (a test holds this list against the adapter).
DAY_ENDPOINTS = (
    "sleep_day", "heartrate_day", "hrv_day", "spo2_day",
    "dailysummaries_v2", "body_battery", "activities_search", "maxmet_daily",
)

STORED = "stored"
WRITE_FAILED = "write_failed"
EMPTY = "empty"
ENDPOINT_FAILED = "endpoint_failed"

_WRITABLE = ("high", "standard")             # the labels the collector writes (garmin_collector._should_write)
_DAY_TEXT = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")      # ASCII digits only

_TXT_BAD_DAY = "a day (text YYYY-MM-DD) is required"
_TXT_NOT_PAST = "the day must lie before today"
_TXT_BAD_TODAY = "today must be a datetime.date"


# ══════════════════════════════════════════════════════════════════════════════
#  Helpers
# ══════════════════════════════════════════════════════════════════════════════

def _check_day(day, today) -> date:
    """The day as a date: ASCII text YYYY-MM-DD, a real calendar day, before today. A ValueError with fixed text otherwise."""
    if today is None:
        today = date.today()
    if isinstance(today, datetime) or not isinstance(today, date):
        raise ValueError(_TXT_BAD_TODAY)
    parsed = None
    if isinstance(day, str) and _DAY_TEXT.fullmatch(day):
        try:
            parsed = datetime.strptime(day, "%Y-%m-%d").date()
        except ValueError:
            parsed = None
    if parsed is None:
        raise ValueError(_TXT_BAD_DAY)
    if parsed >= today:
        raise ValueError(_TXT_NOT_PAST)
    return parsed


def _counter_unwritable(day_text: str, what: str) -> None:
    log.warning(f"    ⚠ {day_text}: the empty-answer counter could not be {what} (see the line above); "
                f"check the folder personal/ by hand")


# ══════════════════════════════════════════════════════════════════════════════
#  Public functions
# ══════════════════════════════════════════════════════════════════════════════

def fetch_answers(api, day: date):
    """
    The answers of the 8 endpoints of DAY_ENDPOINTS for one day: (responses, failed).

    responses : dict, endpoint name -> parsed JSON (or None for "no content"); an endpoint that failed is not in it
    failed    : list of the endpoint names whose call failed (PersonalRequestError, PersonalTruncatedError)

    A stop error of the access module and every other exception leave this function (nothing is returned).
    """
    responses, failed = {}, []
    for name in DAY_ENDPOINTS:
        try:
            _status, data = api.fetch_day(name, day)
        except (papi.PersonalRequestError, papi.PersonalTruncatedError):
            failed.append(name)
            continue
        responses[name] = data
    return responses, failed


def process_day(api, day, today=None) -> dict:
    """
    Fetches, judges and stores one day (see the module docstring).

    api   : a connected PersonalApi (or a stand-in with fetch_day(name, date) -> (status, data))
    day   : text YYYY-MM-DD, a real day before `today`; anything else is a ValueError (before any call)
    today : datetime.date, default date.today() (a test hands one in)

    Returns a dict:
      day                : the day (ISO text)
      outcome            : "stored" | "write_failed" | "empty" | "endpoint_failed"
      label              : "high" | "standard" | "failed"
      failed_endpoints   : names of the endpoints that failed (a new list)
      written            : the word of write_day ("written", "unchanged", "kept", "failed"), None when it was not called
      counter            : the new empty-answer counter for "empty" (None if it was not written), else None
      counter_unwritable : True if record/reset of the counter returned None
      given_up           : True if this call brought the counter to the limit of EMPTY_ANSWER_LIMIT

    Raises PersonalStopError (and its subclasses) from the access module: nothing was written or counted for the day.
    """
    day_date = _check_day(day, today)
    day_text = day_date.isoformat()

    responses, failed = fetch_answers(api, day_date)
    raw = adapter.build_raw(day_text, responses)
    normalized = normalizer.normalize(raw, source="api")
    label = quality.assess_quality(normalized)

    result = {"day": day_text, "outcome": None, "label": label, "failed_endpoints": list(failed),
              "written": None, "counter": None, "counter_unwritable": False, "given_up": False}

    if failed:
        log.warning(f"    ⚠ {day_text}: {len(failed)} endpoint(s) failed: {', '.join(failed)}")

    if label in _WRITABLE:
        written = writer.write_day(day_text, responses, raw)
        result["written"] = written
        if written == writer.FAILED:
            result["outcome"] = WRITE_FAILED
            log.warning(f"    ⚠ {day_text}: not stored (the store refused the day, see the line above); fetched again in the next run")
            return result
        result["outcome"] = STORED
        if failed:
            log.warning(f"    ⚠ {day_text}: stored without {', '.join(failed)}; the day is not completed automatically")
        if writer.reset_empty_answer(day_text) is None:
            result["counter_unwritable"] = True
            _counter_unwritable(day_text, "reset")
        return result

    if label != "failed":
        raise RuntimeError(f"unexpected quality label {label!r}")

    if failed:
        result["outcome"] = ENDPOINT_FAILED
        log.warning(f"    ⚠ {day_text}: not stored and not counted (an endpoint failed); fetched again in the next run")
        return result

    result["outcome"] = EMPTY
    count = writer.record_empty_answer(day_text)
    if count is None:
        result["counter_unwritable"] = True
        _counter_unwritable(day_text, "written")
        return result
    result["counter"] = count
    if count == cfg.EMPTY_ANSWER_LIMIT:
        result["given_up"] = True
        log.info(f"    ℹ {day_text}: the Personal API answered empty {count} times — given up, not fetched again")
    return result
