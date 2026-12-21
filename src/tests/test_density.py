#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_density.py — garmin_density: the measure of content and the rule "the side with more content wins"
(v1.7.9.4, block P3a)

Run from the project folder:
    python tests/test_density.py

Pure functions, no environment needed. Each rule is held by a case a wrong version cannot pass by chance:
the scaffold case (many texts against a few measured values) separates the two counts, the tie cases
separate "strictly more" from "at least as many", and the identity checks separate "not copied" from "copied".
"""

import ast
import copy
import inspect
import math

from gla_testenv import cfg  # noqa: F401  (sets up the environment; must precede garmin_* imports)
from support import check, section, summary

import garmin_density as dn  # noqa: E402
import garmin_personal_writer as pw  # noqa: E402


def raises(fn, exc, text):
    try:
        fn()
    except exc as e:
        return text in str(e)
    except Exception:
        return False
    return False


# ══════════════════════════════════════════════════════════════════════════════
section("P3a.1 names, the order of the stages")
check("the four stages are ranked high 3, medium 2, low 1, failed 0",
      dn.STAGE_RANK == {"high": 3, "medium": 2, "low": 1, "failed": 0})
check("stage_rank gives the rank of each label", [dn.stage_rank(x) for x in ("high", "medium", "low", "failed")] == [3, 2, 1, 0])
check("no label, an unknown label, another case and a non-text give None (not a rank, not an error)",
      [dn.stage_rank(x) for x in (None, "", "High", "best", 3, ["high"], {"high": 1}, b"high")] == [None] * 8)
check("the public names exist", all(callable(getattr(dn, n)) for n in ("stage_rank", "is_empty", "value_count", "real_value_count", "richer", "merge_sides")))

# ══════════════════════════════════════════════════════════════════════════════
section("P3a.2 is_empty: None, an empty text, an empty list and an empty dict; 0 and False are values")
check("None, empty text, empty list, empty dict are empty", all(dn.is_empty(x) for x in (None, "", [], {})))
check("0, False, 0.0, a space, a one-element list, a dict with a None value are not empty",
      not any(dn.is_empty(x) for x in (0, False, 0.0, " ", [None], {"a": None}, "x", 5)))

# ══════════════════════════════════════════════════════════════════════════════
section("P3a.3 value_count: every leaf except None and an empty text (the guard of the Personal writer)")
CASES = [
    ({"a": 0, "b": False, "c": "", "d": None, "e": [], "f": {}, "g": [0, [None, 1]]}, 4),
    ([1, 2, 3], 3), ((1, (2, None)), 2), ("a", 1), ("", 0), (None, 0), ({}, 0), ([], 0), (0, 1), (False, 1),
    ({"id": "abc", "day": "2026-01-01", "v": 7}, 3),
]
check("value_count on the table of cases", all(dn.value_count(node) == want for node, want in CASES))
check("the Personal writer counts exactly like the module (one copy)", all(pw._value_count(node) == dn.value_count(node) for node, _ in CASES))
check("a text counts as a value in value_count (an id, a date): the guard is strict", dn.value_count({"id": "x", "d": "2026-01-01"}) == 2)

# ══════════════════════════════════════════════════════════════════════════════
section("P3a.4 real_value_count: only measured values, finite ints and floats")
check("numbers count, also 0, 0.0 and negative ones", dn.real_value_count([0, 0.0, -1, 2.5, 7]) == 5)
check("truth values do not count (bool is an int in Python)", dn.real_value_count([True, False, 1, True]) == 1)
check("texts do not count: ids, dates, status texts, numbers written as text",
      dn.real_value_count({"id": "abc", "day": "2026-01-01", "status": "OK", "n": "5"}) == 0)
check("None, an empty list and an empty dict do not count", dn.real_value_count({"a": None, "b": [], "c": {}}) == 0)
check("NaN and the infinities do not count", dn.real_value_count([math.nan, math.inf, -math.inf, 3]) == 1)
check("an int beyond a float counts and does not raise", dn.real_value_count(10 ** 400) == 1)
check("nested dicts, lists and tuples count by their content",
      dn.real_value_count({"a": [1, [2, "x"], (3, None)], "b": {"c": {"d": 4.5}}}) == 4)
check("a bare number is 1, a bare text is 0, None is 0",
      (dn.real_value_count(5), dn.real_value_count("5"), dn.real_value_count(None), dn.real_value_count(True)) == (1, 0, 0, 0))
check("a series of [timestamp, value] pairs counts both numbers of every pair", dn.real_value_count([[1, 50], [2, 51], [3, 52]]) == 6)
SCAFFOLD = {"calendarDate": "2026-01-01", "startTimestampGMT": "2026-01-01T00:00:00.0", "endTimestampGMT": "2026-01-02T00:00:00.0",
            "userProfilePk": "u1", "deviceId": "d1", "status": "NO_DATA", "bodyBatteryValuesArray": []}
SERIES = [[1, 50], [2, 51]]
check("the scaffold case: value_count prefers the scaffold (6 texts against 4 numbers), real_value_count prefers the series",
      dn.value_count(SCAFFOLD) > dn.value_count(SERIES) and dn.real_value_count(SERIES) > dn.real_value_count(SCAFFOLD) == 0)

# ══════════════════════════════════════════════════════════════════════════════
section("P3a.5 richer: when does the second side win")
A, B = {"v": [1, 2, 3]}, {"v": [1, 2, 3, 4]}
check("more real values on the second side wins", dn.richer(A, B) is True)
check("fewer real values on the second side loses", dn.richer(B, A) is False)
check("a tie loses: the first side (garminconnect) wins", dn.richer(A, copy.deepcopy(A)) is False)
check("two empty contents are a tie", dn.richer({}, {}) is False and dn.richer([], None) is False)
check("a higher stage of the second side wins even with fewer values", dn.richer(B, A, "low", "medium") is True)
check("a lower stage of the second side loses even with more values", dn.richer(A, B, "high", "medium") is False)
check("the stage order is high, medium, low, failed (all six pairs)",
      all(dn.richer({}, {}, a, b) is (dn.STAGE_RANK[b] > dn.STAGE_RANK[a])
          for a in dn.STAGE_RANK for b in dn.STAGE_RANK if a != b))
check("the same stage: the values decide", dn.richer(A, B, "medium", "medium") is True and dn.richer(B, A, "medium", "medium") is False)
check("the same stage and a tie: the first side", dn.richer(A, A, "high", "high") is False)
check("a stage that is only known on one side does not count: the values decide",
      dn.richer(A, B, "high", None) is True and dn.richer(A, B, None, "failed") is True and dn.richer(B, A, None, "high") is False)
check("an unknown label counts as no stage: the values decide", dn.richer(A, B, "best", "low") is True and dn.richer(B, A, "high", "x") is False)
check("only measured values count: a second side of many texts does not win against a few numbers",
      dn.richer(SERIES, SCAFFOLD) is False and dn.richer(SCAFFOLD, SERIES) is True)
check("richer is never True in both directions (a table of pairs)",
      all(not (dn.richer(x, y, sx, sy) and dn.richer(y, x, sy, sx))
          for x in (A, B, {}, SCAFFOLD, SERIES) for y in (A, B, {}, SCAFFOLD, SERIES)
          for sx in (None, "high", "low") for sy in (None, "high", "low")))

# ══════════════════════════════════════════════════════════════════════════════
section("P3a.6 merge_sides: one raw day from two")
first = {"date": "2026-01-01", "stats": {"a": 1, "b": 2}, "hrv": {"x": 1}, "sleep": {}, "only_first": [1], "tie": {"v": 1}}
second = {"date": "2026-01-01", "stats": {"a": 1, "b": 2, "c": 3}, "hrv": {}, "sleep": {"x": 1}, "only_second": [2], "tie": {"v": 2}}
merged, winners = dn.merge_sides(first, second)
check("a key with more real values on the second side comes from the second side", merged["stats"] is second["stats"] and winners["stats"] == "second")
check("a key the second side holds empty stays the first side's", merged["hrv"] is first["hrv"] and winners["hrv"] == "first")
check("a key the first side holds empty comes from the second side", merged["sleep"] is second["sleep"] and winners["sleep"] == "second")
check("a key only the first side holds comes from it", merged["only_first"] is first["only_first"] and winners["only_first"] == "first")
check("a key only the second side holds comes from it", merged["only_second"] is second["only_second"] and winners["only_second"] == "second")
check("a tie of real values stays the first side's", merged["tie"] is first["tie"] and winners["tie"] == "first")
check("the keys are those of both dicts: first's in their order, then those only the second has",
      list(merged) == ["date", "stats", "hrv", "sleep", "only_first", "tie", "only_second"] and list(winners) == list(merged))
check("every winner is first or second", set(winners.values()) <= {"first", "second"})

e1, e2 = {"k": [], "same": None}, {"k": {}, "same": None, "extra": ""}
merged, winners = dn.merge_sides(e1, e2)
check("a key both sides hold empty keeps first's value; a key only the second holds, empty, is kept as second's (no key is lost)",
      merged["k"] is e1["k"] and winners["k"] == "first" and "extra" in merged and merged["extra"] == "" and winners["extra"] == "second"
      and merged["same"] is None)

merged, winners = dn.merge_sides({"date": "2026-01-01", "a": 1}, {"date": "2026-02-02", "a": 1, "b": 2})
check("date is never decided: first's date stays", merged["date"] == "2026-01-01" and winners["date"] == "first")
merged, winners = dn.merge_sides({"a": 1}, {"date": "2026-02-02"})
check("without a date in the first dict the second's date is taken", merged["date"] == "2026-02-02" and winners["date"] == "second")
merged, winners = dn.merge_sides({"date": ""}, {"date": "2026-02-02"})
check("an empty date of the first dict stays (date is never decided by content)", merged["date"] == "" and winners["date"] == "first")

merged, winners = dn.merge_sides({}, {})
check("two empty dicts give an empty result", merged == {} and winners == {})

# stages
F = {"x": [1, 2, 3, 4, 5], "y": [1]}
S = {"x": [1, 2], "y": [1, 2, 3]}
m, w = dn.merge_sides(F, S, {"x": "medium", "y": "high"}, {"x": "high", "y": "medium"})
check("the stage of the key decides before the values (second higher on x, first higher on y)",
      w == {"x": "second", "y": "first"} and m["x"] is S["x"] and m["y"] is F["y"])
m, w = dn.merge_sides(F, S, {"x": "medium", "y": "high"}, {"x": "high", "y": "medium"}, density_only=("x",))
check("a key in density_only ignores the stages (more values on the first side wins x), the others still use them",
      w == {"x": "first", "y": "first"})
m, w = dn.merge_sides(F, S, {"x": "medium", "y": "high"}, {"x": "high", "y": "medium"}, density_only={"x", "y"})
check("density_only for both keys: only the values decide", w == {"x": "first", "y": "second"})
m, w = dn.merge_sides(F, S, {"x": "high"}, None)
check("stages that are missing for a key or on one side count as no stage", w == {"x": "first", "y": "second"})
m, w = dn.merge_sides(F, S, {}, {})
check("empty stage dicts count as no stage", w == {"x": "first", "y": "second"})
for kind in (frozenset({"x"}), ["x"], ("x",), set()):
    dn.merge_sides(F, S, density_only=kind)
check("density_only accepts a set, list, tuple and frozenset", True)

# inputs
snap1, snap2 = copy.deepcopy(first), copy.deepcopy(second)
st1, st2 = {"stats": "high"}, {"stats": "low"}
st1c, st2c = copy.deepcopy(st1), copy.deepcopy(st2)
dn.merge_sides(first, second, st1, st2)
check("the dicts and the stage dicts are not changed", first == snap1 and second == snap2 and st1 == st1c and st2 == st2c)
m, w = dn.merge_sides(first, second)
m["new"] = 1
m["stats"]["zzz"] = 1
check("the result is a new dict; its values are the objects of the inputs, not copies (a change shows there)",
      "new" not in first and "new" not in second and "zzz" in second["stats"])

# argument contract
check("a first or second that is no dict is a TypeError with a fixed text, also None, a list and a text",
      all(raises(lambda a=a: dn.merge_sides(a, {}), TypeError, "must be dicts") and raises(lambda a=a: dn.merge_sides({}, a), TypeError, "must be dicts")
          for a in (None, [], "x", 5)))
check("stages that are no dict and no None are a TypeError", all(raises(lambda s=s: dn.merge_sides({}, {}, s, None), TypeError, "stages") and
                                                               raises(lambda s=s: dn.merge_sides({}, {}, None, s), TypeError, "stages")
                                                               for s in ([], "high", 3)))
check("density_only that is one text, a dict, a generator or holds a non-text is a TypeError",
      all(raises(lambda d=d: dn.merge_sides({}, {}, density_only=d), TypeError, "density_only")
          for d in ("x", {"x": 1}, (k for k in "x"), ["x", 1], (None,), 5)))
check("the error texts carry no value of the arguments", not raises(lambda: dn.merge_sides("SECRET-77", {}), TypeError, "SECRET-77"))

# a day: raw/ against the Personal raw, in the shape the two sides really have
api = {"date": "2026-01-01", "heart_rates": {"heartRateValues": [[1, 60], [2, 61], [3, 62]], "restingHeartRate": 55},
       "body_battery": [SCAFFOLD], "stats": {"totalSteps": 1000}}
personal = {"date": "2026-01-01", "heart_rates": {"heartRateValues": [[1, 60], [2, 61]], "restingHeartRate": 55},
            "body_battery": SERIES, "user_summary": {"totalSteps": 1000, "dailyStepGoal": 8000}, "stats": {"totalSteps": 1000, "dailyStepGoal": 8000}}
m, w = dn.merge_sides(api, personal)
check("a realistic day: the API keeps heart_rates (more points), the Personal side wins body_battery (series against scaffold) and "
      "stats (one more value), user_summary only the Personal side holds",
      w == {"date": "first", "heart_rates": "first", "body_battery": "second", "stats": "second", "user_summary": "second"})

# ══════════════════════════════════════════════════════════════════════════════
section("P3a.7 the Personal writer uses the one count; the module is pure")
check("the Personal writer holds garmin_density as its counter (the guard test of test_static pins that _value_count only calls it)", pw.density is dn)
tree = ast.parse(inspect.getsource(dn))
imports = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names} | \
          {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
calls = {(c.func.attr if isinstance(c.func, ast.Attribute) else c.func.id if isinstance(c.func, ast.Name) else "")
         for c in ast.walk(tree) if isinstance(c, ast.Call)}
check("the module imports only math and does no file or console access (no open, print, write, no logging)",
      imports == {"math"} and not ({"open", "print", "write", "write_text", "replace", "mkdir", "unlink", "getLogger"} & calls))

summary()
