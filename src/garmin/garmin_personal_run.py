#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
garmin_personal_run.py

The Personal API run — which days to fetch (v1.7.9.3, block P2c-1; the argument `end` since block P2c-2b-1).

This module holds one pure function, select_days(). It reads nothing, writes nothing, fetches nothing and
logs nothing: everything it needs is passed in by the caller. The run itself (connect, fetch, write, mark,
message, exit code) is garmin_personal_orchestrator.py (block P2c-2b-2) and calls this function.

The rule per day (concept, "Regel pro Tag und Zugang") — a day is fetched when none of these holds:
  1. The Personal store holds the day (own): it is present, nothing to fetch.
  2. Another source holds the day (elsewhere: raw, bulk): it is fetched again only while it is younger than
     the window of this access (window_days; the day d is younger when d >= today - window_days, the same
     convention as the timers). An older day of another source is left alone.
  3. No source holds the day: it is fetched in every age. This case is bound only by the empty-answer counter.
In every case a day whose counter has reached the limit is given up (quality.should_catch_up with the
entry {"empty_answers": n}: one rule for the daily run and the Personal run). The window therefore never bounds
a day that no source holds: a first fill of a long account takes many runs, and the counter ends it.

Order: the candidates run from start to the end of the range, newest day first (the days most worth having come
first). The end of the range is yesterday, or the day `end` when the caller passes one (a date range of the
run); an `end` of today or later is cut back to yesterday, an `end` before `start` gives no day.
The give-up filter works before the cut to the budget (as in garmin_collector), so a given-up day does not use
up a place of the run. A budget of 0 means unlimited.

Contract of the arguments (a wrong one is a loud error, never a silent wrong answer: a day that is silently
not recognised would be fetched again in every run, a wrong window would silently drop days):
  today, start   datetime.date (not a datetime)
  window_days    int of at least 1 (not a bool), at most MAX_SPAN_DAYS
  own, elsewhere a set/list/tuple of ISO days "YYYY-MM-DD" (not a single text); a day that is no ISO day is an error
  empties        None or a dict {ISO day: entry}; an entry is passed to should_catch_up as it is
  limit          int of at least 1 (EMPTY_ANSWER_LIMIT)
  budget         int of at least 0 (MAX_DAYS_PER_SESSION; 0 = unlimited)
  end            None (= yesterday) or datetime.date (not a datetime)
"own" holds only the days the caller accepts as present. Until a helper for "real values" exists (P3.1a),
the caller can only pass the days that have a file, so a day that holds nothing but the scaffold counts as
present. start is given by the caller (the first day of the archive); the span from start to the end of the
range (yesterday, or the cut-back `end`) is at most MAX_SPAN_DAYS days.

Returns (days, given_up): the ISO days to fetch (newest first, at most budget if budget > 0) and the number
of days that were skipped only because they are given up (counted after rules 1 and 2, before the cut to
the budget).

Needs garmin_quality (should_catch_up) and so, through it, garmin_config at module level; nothing else of the
project, no network, no key.
"""

import re
from datetime import date, datetime, timedelta

import garmin_quality as quality

MAX_SPAN_DAYS = 36500                       # about 100 years: a limit against an absurd start or window

_ISO_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")        # ASCII digits only


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _check_date(name, value):
    if not isinstance(value, date) or isinstance(value, datetime):
        raise TypeError(f"select_days: {name} must be a datetime.date, not {type(value).__name__}")


def _check_int(name, value, minimum, maximum=None):
    if not _is_int(value) or value < minimum or (maximum is not None and value > maximum):
        upper = f" and at most {maximum}" if maximum is not None else ""
        raise ValueError(f"select_days: {name} must be an int of at least {minimum}{upper}")


def _day_set(name, days):
    """The set of ISO days of a collection; a wrong type or a text that is no ISO calendar day is an error."""
    if not isinstance(days, (set, frozenset, list, tuple)):     # a text or bytes is none of these: it would be read letter by letter
        raise TypeError(f"select_days: {name} must be a set, list or tuple of ISO days, not {type(days).__name__}")
    out = set()
    for item in days:
        if not isinstance(item, str):
            raise TypeError(f"select_days: {name} holds an item that is no text ({type(item).__name__})")
        if _ISO_RE.fullmatch(item) is None:
            raise ValueError(f"select_days: {name} holds a text that is no ISO day (YYYY-MM-DD)")
        try:
            datetime.strptime(item, "%Y-%m-%d")
        except ValueError:
            raise ValueError(f"select_days: {name} holds a text that is no calendar day") from None
        out.add(item)
    return out


def select_days(today, start, window_days, own, elsewhere, empties, limit, budget, end=None):
    """
    The days the Personal run fetches, newest first, as (days, given_up). See the module docstring for the
    rule, the order and the contract of the arguments. Raises TypeError or ValueError for an argument that
    breaks the contract; nothing else.
    """
    _check_date("today", today)
    _check_date("start", start)
    if end is not None:
        _check_date("end", end)
    _check_int("window_days", window_days, 1, MAX_SPAN_DAYS)
    _check_int("limit", limit, 1)
    _check_int("budget", budget, 0)
    own_days = _day_set("own", own)
    other_days = _day_set("elsewhere", elsewhere)
    if empties is None:
        empties = {}
    elif not isinstance(empties, dict):
        raise TypeError(f"select_days: empties must be a dict or None, not {type(empties).__name__}")

    yesterday = today - timedelta(days=1)
    last = yesterday if end is None else min(end, yesterday)    # the newest candidate: never today or later
    span = (last - start).days + 1
    if span > MAX_SPAN_DAYS:
        raise ValueError(f"select_days: the span from start to end is longer than {MAX_SPAN_DAYS} days")
    cutoff = today - timedelta(days=window_days)

    days = []
    given_up = 0
    for i in range(span):                                   # a start after the last day gives span <= 0: no day
        day = last - timedelta(days=i)
        iso = day.isoformat()
        if iso in own_days:
            continue                                        # rule 1
        if iso in other_days and day < cutoff:
            continue                                        # rule 2: older than the window
        if not quality.should_catch_up(empties.get(iso), limit):
            given_up += 1                                   # given up, before the cut to the budget
            continue
        days.append(iso)
    if budget:
        days = days[:budget]
    return days, given_up
