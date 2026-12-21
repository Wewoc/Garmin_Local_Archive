#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_personal_run.py — garmin_personal_run.select_days (which days the Personal run fetches, v1.7.9.3, block P2c-1)

Run from the project folder:
    python tests/test_personal_run.py

select_days is a pure function: the rule per day (own store / another source inside or outside the window /
no source at all), the give-up filter before the cut to the budget, the order (newest first) and the contract
of the arguments. Days are written as "age": the day that is `age` days before TODAY. Shared setup lives in
gla_testenv.py.
"""

import ast
import inspect
from datetime import date, datetime, timedelta
from pathlib import Path

from gla_testenv import cfg, _isolated_log_env, _cfg_values  # sets up the environment; must precede garmin_* imports
from support import check, section, summary

import garmin_personal_run as pr  # noqa: E402
import garmin_personal_writer as pw  # noqa: E402

_SRC = Path(__file__).parent.parent
TODAY = date(2026, 12, 5)
LIMIT = 2


def D(age):
    """The ISO day `age` days before TODAY."""
    return (TODAY - timedelta(days=age)).isoformat()


def sel(start_age, own=(), elsewhere=(), empties=None, budget=0, window=130, limit=LIMIT):
    return pr.select_days(TODAY, TODAY - timedelta(days=start_age), window, list(own), list(elsewhere), empties, limit, budget)


def E(n):
    return {"empty_answers": n}


def raises(exc, fn):
    try:
        fn()
    except exc:
        return True
    except Exception:
        return False
    return False


# ══════════════════════════════════════════════════════════════════════════════
section("P2c-1.R1 the span and the order")
days, up = sel(5)
check("no source and no counter: every day from start to yesterday, newest first", days == [D(i) for i in range(1, 6)] and up == 0)
check("the result is (list of ISO texts, int)", isinstance(days, list) and all(isinstance(d, str) for d in days) and isinstance(up, int))
check("today itself is never a candidate", D(0) not in days)
check("start is a candidate (the oldest one)", days[-1] == D(5))
check("start = yesterday: only yesterday", sel(1) == ([D(1)], 0))
check("start = today: nothing", sel(0) == ([], 0))
check("start after today: nothing (no error)", sel(-3) == ([], 0))
check("the days of every call are strictly descending", all(a > b for a, b in zip(days, days[1:])))
check("the span limit itself is allowed", len(sel(pr.MAX_SPAN_DAYS)[0]) == pr.MAX_SPAN_DAYS)
check("one day beyond the span limit is an error", raises(ValueError, lambda: sel(pr.MAX_SPAN_DAYS + 1)))

# ══════════════════════════════════════════════════════════════════════════════
section("P2c-1.R2 rule 1: the own store has the day")
days, up = sel(6, own=[D(2), D(4)])
check("a day of the own store is not fetched", days == [D(1), D(3), D(5), D(6)] and up == 0)
check("own wins over another source", sel(3, own=[D(2)], elsewhere=[D(2)])[0] == [D(1), D(3)])
check("own days outside the span do nothing", sel(3, own=[D(10), D(0), D(-5)])[0] == [D(1), D(2), D(3)])
check("an own day that is given up is not counted as given up (rule 1 comes first)",
      sel(3, own=[D(2)], empties={D(2): E(5)}) == ([D(1), D(3)], 0))

# ══════════════════════════════════════════════════════════════════════════════
section("P2c-1.R3 rule 2: another source has the day, the window counts only here")
days, up = sel(200, elsewhere=[D(1), D(129), D(130), D(131), D(132)])
check("a day of another source inside the window is fetched", D(1) in days and D(129) in days)
check("the day exactly at the window edge (today - window) counts as younger: fetched", D(130) in days)
check("a day of another source one day older than the window is left alone", D(131) not in days and D(132) not in days)
check("a day that no source has is fetched at any age, also beyond the window", D(131 + 1) not in days and D(133) in days and D(200) in days)
check("the days of other sources do not push out the days without a source",
      days == [D(i) for i in range(1, 201) if i not in (131, 132)])
days, up = sel(5, elsewhere=[D(1), D(2), D(3)], window=2)
check("a window of 2: the edge day (age 2) is fetched, the day at age 3 is left alone, no-source days stay in",
      days == [D(1), D(2), D(4), D(5)])
check("the window is the argument, not a constant of the module", sel(40, elsewhere=[D(40)], window=130)[0].count(D(40)) == 1
      and D(40) not in sel(40, elsewhere=[D(40)], window=30)[0])
days, up = sel(200, elsewhere=[D(131)], empties={D(131): E(2), D(3): E(2)})
check("a day of another source outside the window is not counted as given up (rule 2 comes first)", up == 1 and D(131) not in days)

# ══════════════════════════════════════════════════════════════════════════════
section("P2c-1.R4 rule 3 and the give-up filter")
days, up = sel(5, empties={D(2): E(2), D(4): E(1), D(5): E(7)})
check("a day at the limit is given up, one below the limit is fetched again, a day above the limit is given up",
      days == [D(1), D(3), D(4)] and up == 2)
check("a day without a counter is fetched", D(1) in days and D(3) in days)
check("the limit is an argument (limit 3: two empty answers are still tried)", sel(5, empties={D(2): E(2)}, limit=3)[0] == [D(i) for i in range(1, 6)])
days, up = sel(60, elsewhere=[D(10), D(50)], empties={D(10): E(2), D(50): E(2), D(40): E(2)})
check("the give-up filter works for a day of another source inside the window and for a day without a source",
      D(10) not in days and D(40) not in days and D(50) not in days and up == 3)
check("an invalid counter entry counts as 0 (fetched), as in the quality log",
      sel(4, empties={D(1): True, D(2): E(0), D(3): {"empty_answers": "2"}, D(4): None})[0] == [D(1), D(2), D(3), D(4)])
check("empties may be None", sel(2, empties=None)[0] == [D(1), D(2)])
check("counters of days outside the span do nothing", sel(2, empties={D(9): E(2), "x": E(2)}) == ([D(1), D(2)], 0))

# ══════════════════════════════════════════════════════════════════════════════
section("P2c-1.R5 the budget")
days, up = sel(10, budget=3)
check("the budget cuts the newest days first", days == [D(1), D(2), D(3)])
check("budget 0 is unlimited", len(sel(10, budget=0)[0]) == 10)
check("a budget larger than what is left gives everything", len(sel(4, budget=50)[0]) == 4)
days, up = sel(10, empties={D(1): E(2), D(2): E(2)}, budget=2)
check("given-up days do not use up a place of the budget (the filter works before the cut)", days == [D(3), D(4)])
check("... and they are counted although they lie before the cut", up == 2)
days, up = sel(10, empties={D(9): E(2)}, budget=3)
check("a given-up day beyond the cut is counted too (counted before the cut)", days == [D(1), D(2), D(3)] and up == 1)
check("budget 1 gives the newest day only", sel(10, budget=1)[0] == [D(1)])

# ══════════════════════════════════════════════════════════════════════════════
section("P2c-1.R6 the contract of the arguments is loud")
base_args = dict(today=TODAY, start=TODAY - timedelta(days=3), window_days=130, own=[], elsewhere=[], empties=None, limit=LIMIT, budget=0)


def call(**over):
    args = dict(base_args)
    args.update(over)
    return pr.select_days(**args)


check("the base call works", call() == ([D(1), D(2), D(3)], 0))
check("today must be a date: a datetime, a text, None are TypeErrors",
      all(raises(TypeError, lambda v=v: call(today=v)) for v in (datetime(2026, 12, 5), "2026-12-05", None)))
check("start must be a date: a datetime, a text, None are TypeErrors",
      all(raises(TypeError, lambda v=v: call(start=v)) for v in (datetime(2026, 12, 2), "2026-12-02", None)))
check("two datetimes are refused as well (they would run through and give texts with a time)",
      raises(TypeError, lambda: call(today=datetime(2026, 12, 5), start=datetime(2026, 12, 2)))
      and raises(TypeError, lambda: call(today=datetime(2026, 12, 5, 0, 0), start=datetime(2026, 12, 2, 0, 0))))
check("window_days: 0, negative, a bool, a float, a text and a window beyond the span limit are ValueErrors",
      all(raises(ValueError, lambda v=v: call(window_days=v)) for v in (0, -1, True, 130.0, "130", pr.MAX_SPAN_DAYS + 1)))
check("window_days: 1 and the span limit are allowed", call(window_days=1)[0] and call(window_days=pr.MAX_SPAN_DAYS)[0])
check("limit: 0, negative, a bool, a float, a text are ValueErrors (also when no day reaches the give-up filter)",
      all(raises(ValueError, lambda v=v: call(limit=v, start=TODAY)) for v in (0, -1, True, 2.0, "2")))
check("budget: negative, a bool, a float, a text are ValueErrors",
      all(raises(ValueError, lambda v=v: call(budget=v)) for v in (-1, True, 1.5, "3")))
check("own and elsewhere: a single text, a dict, a number, None, a generator are TypeErrors",
      all(raises(TypeError, lambda v=v, k=k: call(**{k: v})) for k in ("own", "elsewhere")
          for v in ("2026-12-01", {D(1): 1}, 5, None, (x for x in [D(1)]), b"2026-12-01")))
check("own and elsewhere accept a set, a frozenset, a list and a tuple",
      all(call(own=v)[0] == [D(1), D(3)] for v in ({D(2)}, frozenset({D(2)}), [D(2)], (D(2),))))
check("an item that is no text is a TypeError", all(raises(TypeError, lambda v=v, k=k: call(**{k: [v]})) for k in ("own", "elsewhere")
                                                    for v in (20261201, None, date(2026, 12, 1))))
bad_texts = ["2026-12-1", "2026-13-01", "2026-02-30", "20261201", "2026-12-01 ", "2026-12-01T00:00", "", "２０２６-12-01"]
check("a text that is no ISO calendar day is a ValueError (it would never match a day and the day would be fetched in every run)",
      all(raises(ValueError, lambda v=v, k=k: call(**{k: [v]})) for k in ("own", "elsewhere") for v in bad_texts))
check("empties: a list, a text, a number are TypeErrors", all(raises(TypeError, lambda v=v: call(empties=v)) for v in ([E(1)], "x", 3)))
own_in, else_in, emp_in = {D(2)}, [D(1), D(1)], {D(3): E(2)}
call(own=own_in, elsewhere=else_in, empties=emp_in)
check("the arguments are not changed", own_in == {D(2)} and else_in == [D(1), D(1)] and emp_in == {D(3): E(2)})
check("a day twice in a list is harmless", call(own=[D(2), D(2)])[0] == [D(1), D(3)])

def _message(**over):
    try:
        call(**over)
    except (TypeError, ValueError) as e:
        return str(e)
    return ""


check("the message of an error names the argument and carries no value that was passed",
      "window_days" in _message(window_days=0) and "budget" in _message(budget=-1) and "limit" in _message(limit=0)
      and "own" in _message(own=["SENTINEL-5c2e"]) and "SENTINEL-5c2e" not in _message(own=["SENTINEL-5c2e"])
      and "elsewhere" in _message(elsewhere=5) and "empties" in _message(empties=3))
check("an item that is no text is refused by select_days itself (its own message, not one of the re module)",
      all(_message(**{k: [v]}).startswith("select_days:") for k in ("own", "elsewhere") for v in (5, None, date(2026, 12, 1))))

# ══════════════════════════════════════════════════════════════════════════════
section("P2c-1.R7 the module is pure")
tree = ast.parse((_SRC / "garmin" / "garmin_personal_run.py").read_text(encoding="utf-8"))
top = [n.split(".")[0] for node in tree.body
       for n in ([a.name for a in node.names] if isinstance(node, ast.Import)
                 else [node.module] if isinstance(node, ast.ImportFrom) and node.module else [])]
check("module level: standard library and garmin_quality only", set(top) <= set(__import__("sys").stdlib_module_names) | {"garmin_quality"}
      and "garmin_quality" in top)
called = {(n.func.attr if isinstance(n.func, ast.Attribute) else n.func.id) for n in ast.walk(tree)
          if isinstance(n, ast.Call) and isinstance(n.func, (ast.Attribute, ast.Name))}
check("no file access, no logging, no print, no network in the module",
      not (called & {"open", "write_text", "write_bytes", "read_text", "replace", "unlink", "mkdir", "print", "getLogger", "warning", "info",
                     "debug", "error", "urlopen", "connect", "fetch_day", "fetch_range", "write_day", "record_empty_answer"}))
check("the module reads no configuration (the window, the limit and the budget are passed in)",
      "garmin_config" not in top and "cfg." not in (_SRC / "garmin" / "garmin_personal_run.py").read_text(encoding="utf-8").replace("# cfg.", ""))

# ══════════════════════════════════════════════════════════════════════════════
section("P2c-1.R8 with the store and its counters (the pieces fit)")
with _isolated_log_env("personal_run") as base, _cfg_values(
        PERSONAL_DIR=base / "personal", PERSONAL_RAW_DIR=base / "personal" / "raw", PERSONAL_SOURCE_DIR=base / "personal" / "source"):
    check("the constants of the config are the ones of the concept: window 130, give-up limit 2",
          cfg.PERSONAL_WINDOW_DAYS == 130 and cfg.EMPTY_ANSWER_LIMIT == 2)
    check("a day written to the store is not selected again",
          pw.write_day(D(2), {"x": [1, 2, 3]}, {"date": D(2), "user_summary": {"totalSteps": 7}}, fetched_at="2026-12-04T08:00:00") == pw.WRITTEN
          and sel(3, own=pw.list_days(), empties=pw.load_empty_answers())[0] == [D(1), D(3)])
    pw.record_empty_answer(D(1))
    check("one empty answer: the day is still selected", D(1) in sel(3, own=pw.list_days(), empties=pw.load_empty_answers())[0])
    pw.record_empty_answer(D(1))
    days, up = pr.select_days(TODAY, TODAY - timedelta(days=3), cfg.PERSONAL_WINDOW_DAYS, pw.list_days(), [], pw.load_empty_answers(),
                              cfg.EMPTY_ANSWER_LIMIT, 0)
    check("two empty answers (the limit): the day is given up and counted", days == [D(3)] and up == 1)
    pw.reset_empty_answer(D(1))
    check("after a reset the day is selected again",
          pr.select_days(TODAY, TODAY - timedelta(days=3), cfg.PERSONAL_WINDOW_DAYS, pw.list_days(), [], pw.load_empty_answers(),
                         cfg.EMPTY_ANSWER_LIMIT, 0)[0] == [D(1), D(3)])

# ══════════════════════════════════════════════════════════════════════════════
section("P2c-2b-1.E1 the end of the range")


def sele(start_age, end_age=None, own=(), elsewhere=(), empties=None, budget=0, window=130, limit=LIMIT):
    """Like sel(), with the end of the range as an age (None = not passed)."""
    end = None if end_age is None else TODAY - timedelta(days=end_age)
    return pr.select_days(TODAY, TODAY - timedelta(days=start_age), window, list(own), list(elsewhere), empties, limit, budget, end=end)


check("end not passed (None): yesterday is the newest day, as before", sele(5) == sel(5) and sele(5)[0][0] == D(1))
check("end = yesterday gives the same as no end", sele(5, 1) == sel(5))
check("end = today is cut back to yesterday (today is never a candidate)", sele(5, 0) == sel(5) and D(0) not in sele(5, 0)[0])
check("an end in the future is cut back to yesterday", sele(5, -7) == sel(5) and all(d < D(0) for d in sele(5, -7)[0]))
days, up = sele(6, 3)
check("an end in the past: the days run from end down to start, newest first", days == [D(3), D(4), D(5), D(6)] and up == 0)
check("end = start: exactly that day", sele(3, 3) == ([D(3)], 0))
check("end one day after start: two days", sele(3, 2) == ([D(2), D(3)], 0))
check("end before start: no day and no error", sele(3, 5) == ([], 0))
check("end = start = today: no day", sele(0, 0) == ([], 0))
check("the days after end are not candidates", D(1) not in days and D(2) not in days)
check("an end in the year before with a later month and day: the days run from that end down (date against date)",
      pr.select_days(TODAY, date(2025, 12, 28), 130, [], [], None, LIMIT, 0, end=date(2025, 12, 31))
      == (["2025-12-31", "2025-12-30", "2025-12-29", "2025-12-28"], 0))
check("an end in the year after (later month and day than today, cut back to yesterday)",
      pr.select_days(TODAY, TODAY - timedelta(days=3), 130, [], [], None, LIMIT, 0, end=date(2027, 1, 10)) == sel(3))

# ══════════════════════════════════════════════════════════════════════════════
section("P2c-2b-1.E2 the rules and the limits work as before inside the range")
days, up = sele(10, 4, own=[D(6)], empties={D(5): E(2)}, budget=2)
check("own day left out, given-up day counted and left out, the budget cuts the newest-first list",
      days == [D(4), D(7)] and up == 1)
days, up = sele(200, 100, elsewhere=[D(130), D(131)])
check("a given-up day newer than end is not counted as given up (it is outside the range)",
      sele(6, 3, empties={D(2): E(2), D(1): E(5)}) == ([D(3), D(4), D(5), D(6)], 0)
      and sele(6, 3, empties={D(3): E(2)}) == ([D(4), D(5), D(6)], 1))
check("the window is counted from today, not from end: age 130 is fetched, age 131 left alone",
      D(130) in days and D(131) not in days and days[0] == D(100) and len(days) == 100)
days, up = sele(8, 2, elsewhere=[D(2)], window=1)
check("a day of another source at the end of the range, older than the window of 1 day, is left alone",
      D(2) not in days and days[0] == D(3))
check("a day that no source has stays a candidate at any age inside the range", D(200) in sele(200, 100)[0])
check("the span limit counts from start to the end of the range, not to yesterday",
      len(sele(pr.MAX_SPAN_DAYS + 10, 11)[0]) == pr.MAX_SPAN_DAYS and raises(ValueError, lambda: sele(pr.MAX_SPAN_DAYS + 10, 10)))
check("an end that is cut back to yesterday is counted from yesterday: the old limit holds",
      raises(ValueError, lambda: sele(pr.MAX_SPAN_DAYS + 1, 0)) and raises(ValueError, lambda: sele(pr.MAX_SPAN_DAYS + 1, -3)))
check("a range far beyond the limit on the start side is fine when end brings it back inside",
      len(sele(pr.MAX_SPAN_DAYS + 500, 600)[0]) == pr.MAX_SPAN_DAYS - 99)

# ══════════════════════════════════════════════════════════════════════════════
section("P2c-2b-1.E3 the argument end is loud")
check("end: a datetime, a text, a number, a bool are TypeErrors",
      all(raises(TypeError, lambda v=v: call(end=v)) for v in (datetime(2026, 12, 2), "2026-12-02", 20261202, 5, True)))
check("the message of such an error is its own (not a comparison error of min()) and names end, no value",
      all(_message(end=v).startswith("select_days:") and "end" in _message(end=v) for v in (datetime(2026, 12, 2), "SENTINEL-8f1a", 5))
      and "SENTINEL-8f1a" not in _message(end="SENTINEL-8f1a"))
check("end: the values that count as false (0, empty text, False, 0.0, empty list) are refused with the own text too",
      all(_message(end=v).startswith("select_days:") and "end" in _message(end=v) for v in (0, "", False, 0.0, [])))
check("end is checked even when nothing else would use it (start after yesterday)", raises(TypeError, lambda: call(start=TODAY, end="x")))
check("end None is the same as the argument left out", call(end=None) == call() == ([D(1), D(2), D(3)], 0))
check("end as a date works through the contract call as well", call(end=TODAY - timedelta(days=2)) == ([D(2), D(3)], 0))
check("the argument end is the last one with the default None (older callers with 8 arguments stay valid)",
      list(inspect.signature(pr.select_days).parameters)[-1] == "end" and inspect.signature(pr.select_days).parameters["end"].default is None)
end_in = TODAY - timedelta(days=2)
call(end=end_in)
check("the argument end is not changed", end_in == TODAY - timedelta(days=2))

summary()
