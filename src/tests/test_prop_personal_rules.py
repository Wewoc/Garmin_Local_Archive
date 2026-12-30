#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_prop_personal_rules.py — property tests of the pure rules of v1.7.9.x (v1.7.9.10)

Run from the project folder:
    python tests/test_prop_personal_rules.py

Generated inputs for the functions that read and write nothing; the hand-picked cases stay in the
tests of the modules:
  P1  Personal adapter (garmin_personal_adapter.build_raw, device_ids)
  P2  density rule (garmin_density: counts, richer, merge_sides)
  P3  day selection (garmin_personal_run.select_days)
  P4  log masking (garmin_redact: register_secret, redact, RedactFilter)
"""

import copy
import logging
import math
import re
import sys
from datetime import date, timedelta

from gla_testenv import _cfg_values       # sets up the environment; must precede garmin_* imports
from support import section, summary
from prop_support import prop, given, st, JSON_VALUES

import garmin_density as density
import garmin_personal_adapter as adapter
import garmin_personal_run as prun
import garmin_redact as redact


def _raises(exc, fn, *args):
    try:
        fn(*args)
    except exc:
        return True
    return False


# ══════════════════════════════════════════════════════════════════════════════
section("P1. Personal adapter — nothing invented, nothing changed, no crash")
# ══════════════════════════════════════════════════════════════════════════════

_DAY = "2026-03-04"
_ENDPOINTS = ["sleep_day", "heartrate_day", "hrv_day", "spo2_day", "dailysummaries_v2", "body_battery",
              "activities_search", "maxmet_daily"]
_NUMBER = st.integers(-500, 500) | st.floats(allow_nan=True, allow_infinity=True, width=32)
_LEAF = _NUMBER | st.booleans() | st.none() | st.sampled_from(["12", "", "low", "HIGH_1", "very_high", "a" * 32, "a" * 33, "ä"])
_SOURCES = [source for _target, source in adapter.MAPPING] + [source for _target, source in adapter.TEXT_MAPPING]


@st.composite
def _entries(draw):
    """One entry of dailysummaries_v2 with a random part of the mapped paths, each with a value of any kind."""
    entry = {"calendarDate": draw(st.sampled_from([_DAY, _DAY, "2026-03-05"]))}
    for source in draw(st.lists(st.sampled_from(_SOURCES), unique=True)):
        node, parts = entry, source.split(".")
        for key in parts[:-1]:
            node = node.setdefault(key, {})
        node[parts[-1]] = draw(_LEAF)
    return entry


def _get(node, path):
    for key in path.split("."):
        if not isinstance(node, dict) or key not in node:
            return None
        node = node[key]
    return node


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _valid_text(value):
    return isinstance(value, str) and re.fullmatch("[A-Za-z_]{1,32}", value) is not None


@prop("build_raw: a mapped number is taken exactly, anything else is absent; a follower only next to another number", examples=300)
@given(_entries())
def _(entry):
    raw = adapter.build_raw(_DAY, {"dailysummaries_v2": {"data": [entry]}})
    assert raw["date"] == _DAY
    if entry["calendarDate"] != _DAY:
        assert raw == {"date": _DAY}
        return
    leading = {target.split(".")[0] for target, source in adapter.MAPPING
               if target not in adapter._FOLLOWERS and _number(_get(entry, source))}
    for target, source in adapter.MAPPING:
        part, name = target.split(".")
        value = _get(entry, source)
        if _number(value) and part in leading:
            assert raw[part][name] == value and type(raw[part][name]) is type(value), target
        else:
            assert name not in raw.get(part, {}), target
    for part in ("user_summary", "stress"):
        assert (part in raw) == (part in leading), part          # a text or a follower alone makes no section
    for target, source in adapter.TEXT_MAPPING:
        part, path = target.split(".", 1)
        value = _get(entry, source)
        expected = value.upper() if _valid_text(value) and part in leading else None
        assert _get(raw.get(part, {}), path) == expected, target
    if "user_summary" in raw:
        assert raw["stats"] == raw["user_summary"] and raw["stats"] is not raw["user_summary"]
    else:
        assert "stats" not in raw


@prop("build_raw: any answers give a dict without a crash, the argument stays, nothing is shared with it", examples=200)
@given(st.dictionaries(st.sampled_from(_ENDPOINTS), JSON_VALUES, max_size=8))
def _(responses):
    before = copy.deepcopy(responses)
    raw = adapter.build_raw(_DAY, responses)
    assert responses == before and raw["date"] == _DAY
    for endpoint, key in (("heartrate_day", "heart_rates"), ("hrv_day", "hrv"), ("spo2_day", "spo2")):
        value = responses.get(endpoint)
        assert (key in raw) == isinstance(value, dict)
        if key in raw:
            assert raw[key] == value and raw[key] is not value
    for endpoint, key in (("body_battery", "body_battery"), ("activities_search", "activities"), ("maxmet_daily", "max_metrics")):
        value = responses.get(endpoint)
        assert (key in raw) == isinstance(value, list)
        if key in raw:
            assert raw[key] == value and raw[key] is not value
    sleep = responses.get("sleep_day")
    assert (raw.get("sleep") == {"dailySleepDTO": sleep}) if isinstance(sleep, dict) and sleep else "sleep" not in raw


_ID = st.integers(-3, 3) | st.integers(1, 10**12) | st.booleans() | st.sampled_from([None, "7", 1.0])


@prop("device_ids: exactly the ints above 0 of the three places, unique and sorted by number", examples=200)
@given(st.lists(_ID, max_size=6), _ID, _ID)
def _(events, need, next_need):
    responses = {
        "dailysummaries_v2": {"data": [{"bodyBattery": {"activityEvents": [{"deviceId": i} for i in events]}}]},
        "sleep_day": {"sleepNeed": {"deviceId": need}, "nextSleepNeed": {"deviceId": next_need}},
    }
    expected = sorted({i for i in events + [need, next_need] if type(i) is int and i > 0})
    assert adapter.device_ids(responses) == [str(i) for i in expected]


@prop("device_ids: any answers give a list without a crash")
@given(st.dictionaries(st.sampled_from(_ENDPOINTS), JSON_VALUES, max_size=8))
def _(responses):
    assert isinstance(adapter.device_ids(responses), list)


@prop("build_raw / device_ids: an argument that is no dict, and a day that is none, are a ValueError")
@given(st.none() | st.integers() | st.text(max_size=12) | st.lists(st.integers(), max_size=3))
def _(junk):
    assert _raises(ValueError, adapter.build_raw, _DAY, junk)
    assert _raises(ValueError, adapter.device_ids, junk)
    assert _raises(ValueError, adapter.build_raw, junk, {})


# ══════════════════════════════════════════════════════════════════════════════
section("P2. density rule — the fuller side wins, the first one at a tie, no key is lost")
# ══════════════════════════════════════════════════════════════════════════════

_STAGE = st.sampled_from([None, "high", "medium", "low", "failed", "other", 3])
_KEYS = ["date", "sleep", "hrv", "spo2", "stress"]
_VALUE = st.sampled_from([None, "", [], {}, 0, False, "text", True]) | JSON_VALUES | st.lists(st.integers(0, 9), max_size=4)
_SIDE = st.dictionaries(st.sampled_from(_KEYS), _VALUE, max_size=5)
_STAGES = st.none() | st.dictionaries(st.sampled_from(_KEYS), _STAGE, max_size=5)


@prop("counts: containers add up, a real value is also a value, bool and text are not real", examples=200)
@given(st.lists(JSON_VALUES, max_size=5))
def _(items):
    for count in (density.value_count, density.real_value_count):
        assert count(items) == sum(count(i) for i in items) == count({str(n): i for n, i in enumerate(items)})
    assert 0 <= density.real_value_count(items) <= density.value_count(items)


@prop("counts of one leaf: None and \"\" are no value; a bool, a text, NaN and Infinity are no real value", examples=200)
@given(st.one_of(st.none(), st.booleans(), st.integers(), st.floats(), st.text(max_size=5),
                 st.sampled_from([10**400, float("nan"), float("inf")])))
def _(leaf):
    assert density.value_count(leaf) == (0 if leaf is None or leaf == "" else 1)
    expected = 1 if type(leaf) is int or (type(leaf) is float and math.isfinite(leaf)) else 0
    assert density.real_value_count(leaf) == expected


@prop("richer: known stages that differ decide alone, otherwise strictly more real values; never both ways", examples=300)
@given(st.lists(st.integers(), max_size=4), st.lists(st.integers(), max_size=4), _STAGE, _STAGE)
def _(a, b, sa, sb):
    ranks = {"high": 3, "medium": 2, "low": 1, "failed": 0}
    ra, rb = ranks.get(sa) if isinstance(sa, str) else None, ranks.get(sb) if isinstance(sb, str) else None
    expected = rb > ra if ra is not None and rb is not None and ra != rb else len(b) > len(a)
    assert density.richer(a, b, sa, sb) is expected
    assert not (density.richer(a, b, sa, sb) and density.richer(b, a, sb, sa))


@prop("merge_sides: every key once, the very object of the winner, inputs unchanged, the rules per key", examples=400)
@given(_SIDE, _SIDE, _STAGES, _STAGES, st.sets(st.sampled_from(_KEYS)))
def _(first, second, fs, ss, only):
    before = copy.deepcopy((first, second, fs, ss))
    merged, winners = density.merge_sides(first, second, fs, ss, only)
    assert (first, second, fs, ss) == before
    assert list(merged) == [*first, *(k for k in second if k not in first)] == list(winners)
    for key, side in winners.items():
        source = first if side == "first" else second
        assert merged[key] is source[key], key
        a_has = key in first and not density.is_empty(first[key])
        b_has = key in second and not density.is_empty(second[key])
        if key == "date":
            expected = "first" if key in first else "second"
        elif not a_has and not b_has:
            expected = "first" if key in first else "second"
        elif a_has != b_has:
            expected = "first" if a_has else "second"
        else:
            stages = (None, None) if key in only else ((fs or {}).get(key), (ss or {}).get(key))
            expected = "second" if density.richer(first[key], second[key], *stages) else "first"
        assert side == expected, key


_KNOWN = st.sampled_from(["high", "medium", "low", "failed"])


@prop("merge_sides: the stage decides a key with content on both sides, unless the key is in density_only", examples=200)
@given(st.lists(st.integers(), min_size=1, max_size=4), st.lists(st.integers(), min_size=1, max_size=4), _KNOWN, _KNOWN, st.booleans())
def _(a, b, sa, sb, excluded):
    ranks = {"high": 3, "medium": 2, "low": 1, "failed": 0}
    _merged, winners = density.merge_sides({"hrv": a}, {"hrv": b}, {"hrv": sa}, {"hrv": sb}, {"hrv"} if excluded else ())
    by_stage = not excluded and ranks[sa] != ranks[sb]
    assert winners["hrv"] == ("second" if (ranks[sb] > ranks[sa] if by_stage else len(b) > len(a)) else "first")


@prop("merge_sides: wrong arguments are a TypeError")
@given(st.none() | st.integers() | st.text(max_size=5) | st.lists(st.integers(), min_size=1, max_size=3))
def _(junk):
    assert _raises(TypeError, density.merge_sides, junk, {})
    assert _raises(TypeError, density.merge_sides, {}, junk)
    if junk is not None:
        assert _raises(TypeError, density.merge_sides, {}, {}, junk)
        assert _raises(TypeError, density.merge_sides, {}, {}, None, junk)
    assert _raises(TypeError, density.merge_sides, {}, {}, None, None, junk)      # also a text or a list of ints


# ══════════════════════════════════════════════════════════════════════════════
section("P3. day selection — which days the Personal run fetches")
# ══════════════════════════════════════════════════════════════════════════════

_TODAY = date(2026, 6, 15)
_AGES = st.sets(st.integers(-2, 45), max_size=20)


def _ago(age):
    return (_TODAY - timedelta(days=age)).isoformat()


@prop("select_days: exactly the days the rules leave, newest first; the budget cuts the end only", examples=400)
@given(st.integers(-3, 40), st.integers(1, 30), _AGES, _AGES,
       st.dictionaries(st.integers(1, 40), st.integers(0, 6), max_size=15),
       st.integers(1, 4), st.integers(0, 10), st.none() | st.integers(-3, 45))
def _(start_age, window, own_ages, other_ages, counters, limit, budget, end_age):
    start = _TODAY - timedelta(days=start_age)
    end = None if end_age is None else _TODAY - timedelta(days=end_age)
    own, other = [_ago(a) for a in own_ages], {_ago(a) for a in other_ages}
    empties = {_ago(a): {"empty_answers": n} for a, n in counters.items()}
    args = (_TODAY, start, window, own, other, empties, limit)
    everything, given_up = prun.select_days(*args, 0, end=end)
    days, given_up_cut = prun.select_days(*args, budget, end=end)

    expected, expected_given_up = [], 0
    for age in range(1, start_age + 1):                        # yesterday first; today and later never
        if end_age is not None and age < end_age:
            continue
        if age in own_ages or (age in other_ages and age > window):
            continue
        if counters.get(age, 0) >= limit:
            expected_given_up += 1
            continue
        expected.append(_ago(age))
    assert everything == expected and given_up == expected_given_up == given_up_cut
    assert days == (expected[:budget] if budget else expected)


@prop("select_days: an argument outside the contract is a TypeError or a ValueError, never an answer")
@given(st.none() | st.booleans() | st.integers(-5, 0) | st.text(max_size=8) | st.floats(allow_nan=False))
def _(junk):
    good = [_TODAY, _TODAY - timedelta(days=3), 5, [], [], None, 3, 2]
    for position in range(len(good)):
        bad = list(good)
        bad[position] = junk
        allowed = (position == 5 and junk is None) or (position == 7 and type(junk) is int and junk >= 0)
        if not allowed:
            assert _raises((TypeError, ValueError), prun.select_days, *bad), position


# ══════════════════════════════════════════════════════════════════════════════
section("P4. log masking — no registered secret leaves through a filtered record")
# ══════════════════════════════════════════════════════════════════════════════

_CHARS = "abcdXYZ0123456789-_+/= .:"
_SECRET = st.text(alphabet=_CHARS, min_size=redact.MIN_SECRET_LENGTH, max_size=20)
_AROUND = st.text(alphabet=_CHARS, max_size=20)


class _Registry:
    """An empty registry and no configured credentials for one example."""
    def __enter__(self):
        self.values = _cfg_values(GARMIN_EMAIL="", GARMIN_PASSWORD="")
        self.values.__enter__()
        redact.clear_secrets()

    def __exit__(self, *exc):
        redact.clear_secrets()
        self.values.__exit__(None, None, None)


@prop("redact: after it no registered secret is left, a text without one stays as it is", examples=300)
@given(st.lists(_SECRET, min_size=1, max_size=3), st.lists(_AROUND, min_size=2, max_size=4))
def _(secrets, parts):
    with _Registry():
        plain = "|".join(parts)
        if not any(s in plain for s in secrets):
            for i, secret in enumerate(secrets):
                assert redact.register_secret(secret, f"L{i}") is True
            assert redact.redact(plain) == plain
        else:
            for i, secret in enumerate(secrets):
                redact.register_secret(secret, f"L{i}")
        text = parts[0] + "".join(s + p for s, p in zip(secrets, parts[1:] + parts))
        out = redact.redact(text)
        assert not any(s in out for s in secrets), out


@prop("redact: a secret that contains another one is replaced as a whole")
@given(_SECRET, _SECRET)
def _(inner, extra):
    with _Registry():
        redact.register_secret(inner, "IN")
        redact.register_secret(inner + extra, "OUT")
        assert redact.redact(f"<{inner + extra}>") == "<[OUT]>"


@prop("register_secret: a short value or no text is refused and masks nothing; the same value again takes the new label")
@given(st.text(max_size=redact.MIN_SECRET_LENGTH - 1) | st.none() | st.integers(), _SECRET)
def _(junk, secret):
    with _Registry():
        assert redact.register_secret(junk) is False
        assert redact.redact(f"a {junk} b") == f"a {junk} b"
        assert redact.register_secret(secret, "ONE") and redact.register_secret(secret, "TWO")
        assert redact.redact(secret) == "[TWO]" and len(redact._registry) == 1
        redact.clear_secrets()
        assert redact.redact(secret) == secret


@prop("redact: the configured e-mail and password are masked, also without a registered secret")
@given(_SECRET, _SECRET)
def _(email, password):
    with _Registry():
        with _cfg_values(GARMIN_EMAIL=email, GARMIN_PASSWORD=password):
            out = redact.redact(f"user {email} pass {password} end")
            assert email not in out and password not in out, out


@prop("RedactFilter: message, arguments (text, exception, dict) and traceback come out without the secret", examples=200)
@given(_SECRET, _AROUND, st.sampled_from(["msg", "args", "exc_arg", "dict", "exc_info", "exc_text"]))
def _(secret, around, where):
    with _Registry():
        redact.register_secret(secret, "KEY")
        msg, args, exc_info = "plain", None, None
        if where == "msg":
            msg = around + secret
        elif where == "args":
            msg, args = "%s %r", (around + secret, secret)
        elif where == "exc_arg":
            msg, args = "%s %r", (ValueError(secret), KeyError(around + secret))
        elif where == "dict":
            msg, args = "%(a)s", ({"a": around + secret},)
        else:
            try:
                raise ValueError(around + secret)
            except ValueError:
                exc_info = sys.exc_info()
        record = logging.LogRecord("t", logging.ERROR, "p", 1, msg, args, exc_info)
        if where == "exc_text":
            record.exc_info, record.exc_text = None, around + secret
        assert redact.RedactFilter().filter(record) is True
        out = record.getMessage() + (record.exc_text or "")
        assert secret not in out, out


summary()
