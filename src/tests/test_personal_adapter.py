#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_personal_adapter.py — garmin_personal_adapter (Personal API answers -> raw day, v1.7.9.2, block P1c)

Run from the project folder:
    python tests/test_personal_adapter.py

No network, no file, no real data: every answer used here is a synthetic fixture that only mirrors the
structure of the Personal API answers. The values are chosen so that no two fields share a number (a mutant that
swaps or drops a mapping row cannot pass by chance) and the fixtures carry sentinel texts that must never show up
in an exception. The end-to-end part runs the output through garmin_normalizer (normalize, summarize) and the
validator.

Shared setup and helpers live in gla_testenv.py.
"""

import ast
import copy
import json
from datetime import date, datetime
from pathlib import Path

from gla_testenv import _TMPDIR  # noqa: F401  (sets up the environment; must precede garmin_* imports)
from support import check, section, summary

import garmin_personal_adapter as ad  # noqa: E402
import garmin_personal_api as pa  # noqa: E402
import garmin_normalizer  # noqa: E402
import garmin_validator  # noqa: E402
import garmin_quality as quality  # noqa: E402

_SRC = Path(__file__).parent.parent
DAY = "2026-12-01"
DAY_D = date(2026, 12, 1)
SENTINEL = "SENTINEL-VALUE-DO-NOT-LEAK-7d41"


def _catch(fn, *args, **kw):
    """The exception fn raises, or None."""
    try:
        fn(*args, **kw)
    except BaseException as e:  # noqa: BLE001
        return e
    return None


def _blob(e):
    import traceback
    return str(e) + repr(e) + repr(e.args) + "".join(traceback.format_exception(type(e), e, e.__traceback__))


# ══════════════════════════════════════════════════════════════════════════════
#  Fixtures (synthetic, structure only)
# ══════════════════════════════════════════════════════════════════════════════

def _entry(day=DAY, **over):
    """One entry of a dailysummaries_v2 answer. Every mapped number is different; decoys sit next to them."""
    e = {
        "calendarDate": day,
        "movement": {"steps": {"value": 7321, "goal": 9100}, "distanceInMeters": 6123.4, "floorsAscended": 11},
        "calories": {"burnedTotal": 2413, "burnedActive": 587},
        "intensityMinutes": {"moderate": 17, "vigorous": 9},
        "heartRate": {"restingValue": 51, "minValue": 41, "maxValue": 172},
        "stress": {"avgLevel": 29, "maxLevel": 83},
        "bodyBattery": {"activityEvents": [{"deviceId": 3512007001, "eventType": "RECOVERY"}], "maxValue": 88, "minValue": 23, "latestValue": 61},
    }
    e.update(over)
    return e


def _responses():
    """A full set of answers for DAY (fresh copy each call). Keys are endpoint names of garmin_personal_api."""
    return {
        "sleep_day": {
            "calendarDate": DAY, "sleepTimeSeconds": 26100, "deepSleepSeconds": 5400, "lightSleepSeconds": 14400,
            "remSleepSeconds": 4500, "awakeSleepSeconds": 1800, "averageSpO2Value": 93.0, "averageRespirationValue": 14.6,
            "highestRespirationValue": 19.0, "lowestRespirationValue": 10.0,
            "sleepScores": {"overall": {"value": 81, "qualifierKey": "GOOD"}},
            "sleepNeed": {"deviceId": 3512007001, "baseline": 480}, "nextSleepNeed": {"deviceId": 4400},
        },
        "heartrate_day": {"restingHeartRate": 53, "maxHeartRate": 118, "minHeartRate": 44,
                          "heartRateValues": [[1788220800000, 55], [1788220860000, 61], [1788220920000, 70]]},
        "hrv_day": {"hrvSummary": {"lastNightAvg": 47, "weeklyAvg": 52, "status": "BALANCED", "feedbackPhrase": "HRV_BALANCED_2"}},
        "spo2_day": {"averageSpO2": 94.0, "lowestSpO2": 88, "monitoringEnvironmentValues": [[1788220800000, 95]]},
        "dailysummaries_v2": {"data": [_entry("2026-11-30", movement={"steps": {"value": 1111, "goal": 2222}}), _entry(DAY)]},
        "body_battery": [[1788220800000, 63], [1788224400000, 58]],
        "activities_search": [{"activityName": "Morning Run", "activityType": {"typeKey": "running"}, "duration": 3300.0,
                               "distance": 9420.5, "averageHR": 148, "maxHR": 171, "calories": 642}],
        "maxmet_daily": [{"generic": {"calendarDate": DAY, "vo2MaxPreciseValue": 49.7, "fitnessAge": 31}}],
    }


_EXPECTED_KEYS = {"date", "sleep", "heart_rates", "hrv", "spo2", "body_battery", "activities", "max_metrics",
                  "user_summary", "stats", "stress"}
_EXPECTED_US = {"totalSteps": 7321, "dailyStepGoal": 9100, "totalKilocalories": 2413, "activeKilocalories": 587,
                "moderateIntensityMinutes": 17, "vigorousIntensityMinutes": 9, "restingHeartRate": 51,
                "bodyBatteryHighestValue": 88, "bodyBatteryLowestValue": 23, "bodyBatteryMostRecentValue": 61}
_EXPECTED_STRESS = {"averageStressLevel": 29, "maxStressLevel": 83}

# ══════════════════════════════════════════════════════════════════════════════
#  1. The fixtures themselves
# ══════════════════════════════════════════════════════════════════════════════
section("1. Fixtures")

check("1 every fixture key is a real endpoint name of garmin_personal_api (no typo in the names)",
      set(_responses()) <= set(pa.ENDPOINTS))
_vals = list(_EXPECTED_US.values()) + list(_EXPECTED_STRESS.values())
check("1 the mapped numbers are all different (a swapped or dropped row cannot pass by chance)", len(set(_vals)) == len(_vals))

# ══════════════════════════════════════════════════════════════════════════════
#  2. build_raw: the whole day
# ══════════════════════════════════════════════════════════════════════════════
section("2. build_raw — the whole day")

R = ad.build_raw(DAY, _responses())
check("2 the keys are exactly the expected ones", set(R) == _EXPECTED_KEYS)
check("2 the result starts with the date key, text YYYY-MM-DD", list(R)[0] == "date" and R["date"] == DAY)
check("2 a datetime.date gives the same day as the text", ad.build_raw(DAY_D, _responses()) == R)
check("2 sleep is wrapped: {dailySleepDTO: <the flat answer, unchanged>}",
      list(R["sleep"]) == ["dailySleepDTO"] and R["sleep"]["dailySleepDTO"] == _responses()["sleep_day"])
check("2 heartrate_day -> heart_rates, unchanged", R["heart_rates"] == _responses()["heartrate_day"])
check("2 hrv_day -> hrv, unchanged", R["hrv"] == _responses()["hrv_day"])
check("2 spo2_day -> spo2, unchanged (extra names and the hourly list stay)", R["spo2"] == _responses()["spo2_day"])
check("2 body_battery -> body_battery, unchanged (the pairs stay pairs)",
      R["body_battery"] == [[1788220800000, 63], [1788224400000, 58]])
check("2 activities_search -> activities, unchanged", R["activities"] == _responses()["activities_search"])
check("2 maxmet_daily -> max_metrics, unchanged", R["max_metrics"] == _responses()["maxmet_daily"])
check("2 user_summary holds exactly the ten mapped values of the entry of the day", R["user_summary"] == _EXPECTED_US)
check("2 stress holds exactly the two mapped values", R["stress"] == _EXPECTED_STRESS)
check("2 stats equals user_summary", R["stats"] == R["user_summary"])
check("2 stats is its own dict, not the object of user_summary", R["stats"] is not R["user_summary"])
_r2 = ad.build_raw(DAY, _responses())
_r2["stats"]["totalSteps"] = -1
check("2 changing stats does not change user_summary", _r2["user_summary"]["totalSteps"] == 7321)
check("2 the result is plain JSON (dumps and loads give the same dict)", json.loads(json.dumps(R)) == R)
check("2 empty answers: only the date", ad.build_raw(DAY, {}) == {"date": DAY})
check("2 None for every endpoint: only the date", ad.build_raw(DAY, {n: None for n in pa.ENDPOINTS}) == {"date": DAY})

# not mapped on purpose
_NOT_SET = ("respiration", "steps", "training_status", "training_readiness", "race_predictions")
_all = {n: ({"x": 1} if e["style"] == "day" else [{"x": 1}]) for n, e in pa.ENDPOINTS.items()}
_all["dailysummaries_v2"] = {"data": [_entry()]}
_R_all = ad.build_raw(DAY, _all)
check("2 given an answer for every endpoint of the table, no key outside the expected set appears", set(_R_all) <= _EXPECTED_KEYS)
check("2 respiration, steps, training_status, training_readiness and race_predictions are never set",
      not any(k in _R_all for k in _NOT_SET) and not any(k in R for k in _NOT_SET))
check("2 the endpoints steps_daily, stress_daily, hrv_daily_range and sleep_summaries are not used",
      ad.build_raw(DAY, {"steps_daily": [{"v": 1}], "stress_daily": {"a": 1}, "hrv_daily_range": {"a": 1}, "sleep_summaries": {"a": 1}})
      == {"date": DAY})
_DECOYS = ("floorsAscended", "totalDistanceMeters", "minHeartRate", "maxHeartRate", "lastSevenDaysAvgRestingHeartRate")
check("2 floorsAscended, totalDistanceMeters, minHeartRate and maxHeartRate are not in user_summary or stats",
      not any(k in R["user_summary"] or k in R["stats"] for k in _DECOYS))
check("2 the decoy numbers of the entry (distance, floors, min and max heart rate) are nowhere in user_summary or stats",
      not ({6123.4, 11, 41, 172} & set(R["user_summary"].values())) and not ({6123.4, 11, 41, 172} & set(R["stats"].values())))

# ══════════════════════════════════════════════════════════════════════════════
#  3. The mapping table, row by row
# ══════════════════════════════════════════════════════════════════════════════
section("3. MAPPING — every row")

_EXPECTED_MAPPING = (
    ("user_summary.totalSteps", "movement.steps.value"),
    ("user_summary.dailyStepGoal", "movement.steps.goal"),
    ("user_summary.totalKilocalories", "calories.burnedTotal"),
    ("user_summary.activeKilocalories", "calories.burnedActive"),
    ("user_summary.moderateIntensityMinutes", "intensityMinutes.moderate"),
    ("user_summary.vigorousIntensityMinutes", "intensityMinutes.vigorous"),
    ("user_summary.restingHeartRate", "heartRate.restingValue"),
    ("user_summary.bodyBatteryHighestValue", "bodyBattery.maxValue"),
    ("user_summary.bodyBatteryLowestValue", "bodyBattery.minValue"),
    ("user_summary.bodyBatteryMostRecentValue", "bodyBattery.latestValue"),
    ("stress.averageStressLevel", "stress.avgLevel"),
    ("stress.maxStressLevel", "stress.maxLevel"),
)
check("3 MAPPING is a tuple of (target, source path) pairs and holds exactly the agreed rows", ad.MAPPING == _EXPECTED_MAPPING and isinstance(ad.MAPPING, tuple))
check("3 the targets are unique and every one is user_summary.<name> or stress.<name>",
      len({t for t, _ in ad.MAPPING}) == len(ad.MAPPING) and all(t.split(".")[0] in ("user_summary", "stress") and t.count(".") == 1 for t, _ in ad.MAPPING))


def _nest(path, value):
    """{"a": {"b": value}} for the path "a.b"."""
    parts = path.split(".")
    out = value
    for p in reversed(parts):
        out = {p: out}
    out["calendarDate"] = DAY
    return out


for _i, (_target, _source) in enumerate(ad.MAPPING):
    if _target in ad._FOLLOWERS:
        continue
    _section, _name = _target.split(".")
    _value = 1000 + _i * 7 + 3
    _r = ad.build_raw(DAY, {"dailysummaries_v2": {"data": [_nest(_source, _value)]}})
    check(f"3 row {_target} <- {_source}: the value arrives as {_target}, and nothing else is set in that section",
          _r.get(_section) == {_name: _value})
    _other = "stress" if _section == "user_summary" else "user_summary"
    check(f"3 row {_target}: the other section is absent",
          _other not in _r and ((("stats" in _r) and _r["stats"] == {_name: _value}) if _section == "user_summary" else "stats" not in _r))
    for _bad, _what in ((True, "a bool"), (False, "False"), ("12", "a text"), (None, "None"), ([5], "a list"), ({"v": 5}, "a dict")):
        _rb = ad.build_raw(DAY, {"dailysummaries_v2": {"data": [_nest(_source, _bad)]}})
        check(f"3 row {_target}: {_what} as the source does not count (section and stats absent)",
              _section not in _rb and "stats" not in _rb and set(_rb) == {"date"})
    for _nonfinite, _nwhat in ((float("nan"), "NaN"), (float("inf"), "Infinity"), (float("-inf"), "-Infinity")):
        _rnf = ad.build_raw(DAY, {"dailysummaries_v2": {"data": [_nest(_source, _nonfinite)]}})
        check(f"3 row {_target}: {_nwhat} as the source does not count (section and stats absent)",
              _section not in _rnf and "stats" not in _rnf and set(_rnf) == {"date"})
    _r0 = ad.build_raw(DAY, {"dailysummaries_v2": {"data": [_nest(_source, 0)]}})
    check(f"3 row {_target}: 0 is a number and counts", _r0.get(_section) == {_name: 0})
    _rf = ad.build_raw(DAY, {"dailysummaries_v2": {"data": [_nest(_source, 12.5)]}})
    check(f"3 row {_target}: a float counts", _rf.get(_section) == {_name: 12.5})
    _rn = ad.build_raw(DAY, {"dailysummaries_v2": {"data": [_nest(_source, -4)]}})
    check(f"3 row {_target}: a negative int counts (the adapter does not judge ranges)", _rn.get(_section) == {_name: -4})

# the three body battery rows are followers: they count only next to another number of user_summary
check("3 the followers are exactly the three body battery rows, and every one is a row of MAPPING",
      ad._FOLLOWERS == ("user_summary.bodyBatteryHighestValue", "user_summary.bodyBatteryLowestValue",
                        "user_summary.bodyBatteryMostRecentValue") and all(t in [m[0] for m in ad.MAPPING] for t in ad._FOLLOWERS))
_COMPANION = {"movement": {"steps": {"value": 4321}}}
_US_COMP = {"totalSteps": 4321}
for _target, _source in ad.MAPPING:
    if _target not in ad._FOLLOWERS:
        continue
    _section, _name = _target.split(".")

    def _ent_f(value, _source=_source):
        e = _nest(_source, value)
        e.update(_COMPANION)
        return e

    _ra = ad.build_raw(DAY, {"dailysummaries_v2": {"data": [_nest(_source, 77)]}})
    check(f"3 follower {_target}: alone it sets nothing (a day that holds nothing else stays without data)", _ra == {"date": DAY})
    _rw = ad.build_raw(DAY, {"dailysummaries_v2": {"data": [_ent_f(77)]}})
    check(f"3 follower {_target}: next to a number it arrives, stats equals user_summary",
          _rw.get("user_summary") == {**_US_COMP, _name: 77} and _rw.get("stats") == _rw.get("user_summary") and set(_rw) == {"date", "user_summary", "stats"})
    for _bad, _what in ((True, "a bool"), (False, "False"), ("12", "a text"), (None, "None"), ([5], "a list"), ({"v": 5}, "a dict"),
                        (float("nan"), "NaN"), (float("inf"), "Infinity")):
        _rb = ad.build_raw(DAY, {"dailysummaries_v2": {"data": [_ent_f(_bad)]}})
        check(f"3 follower {_target}: {_what} as the source does not count (only the companion number is set)",
              _rb == {"date": DAY, "user_summary": _US_COMP, "stats": _US_COMP})
    check(f"3 follower {_target}: 0 is a number and counts",
          ad.build_raw(DAY, {"dailysummaries_v2": {"data": [_ent_f(0)]}}).get("user_summary") == {**_US_COMP, _name: 0})
    _rs = ad.build_raw(DAY, {"dailysummaries_v2": {"data": [{**_nest(_source, 77), "stress": {"avgLevel": 33}}]}})
    check(f"3 follower {_target}: a number in the stress section does not count as its companion (user_summary is not made)",
          _rs == {"date": DAY, "stress": {"averageStressLevel": 33}})

_partial = _entry()
del _partial["movement"]["steps"]["goal"], _partial["stress"]
_rp = ad.build_raw(DAY, {"dailysummaries_v2": {"data": [_partial]}})
check("3 a missing source leaves exactly that key out (the rest of user_summary stays, stress is absent)",
      "dailyStepGoal" not in _rp["user_summary"] and len(_rp["user_summary"]) == 9 and "stress" not in _rp
      and _rp["stats"] == _rp["user_summary"])
check("3 an entry without any mapped source: no user_summary, no stats, no stress",
      set(ad.build_raw(DAY, {"dailysummaries_v2": {"data": [{"calendarDate": DAY, "other": {"a": 1}}]}})) == {"date"})
check("3 stress with one of the two keys: only that key",
      ad.build_raw(DAY, {"dailysummaries_v2": {"data": [{"calendarDate": DAY, "stress": {"avgLevel": 33}}]}})["stress"] == {"averageStressLevel": 33})

# ══════════════════════════════════════════════════════════════════════════════
#  3b. The text table, row by row (v1.7.9.7, P6.10b B1)
# ══════════════════════════════════════════════════════════════════════════════
section("3b. TEXT_MAPPING — every row")

_EXPECTED_TEXT_MAPPING = (
    ("user_summary.bodyBatteryDynamicFeedbackEvent.bodyBatteryLevel", "bodyBattery.dynamicFeedbackEvent.bodyBatteryLevel"),
    ("user_summary.endOfDayBodyBatteryDynamicFeedbackEvent.bodyBatteryLevel", "bodyBattery.endOfDayDynamicFeedbackEvent.bodyBatteryLevel"),
    ("user_summary.stressQualifier", "stress.qualifier"),
)
check("3b TEXT_MAPPING is a tuple of (target, source path) pairs and holds exactly the agreed rows",
      ad.TEXT_MAPPING == _EXPECTED_TEXT_MAPPING and isinstance(ad.TEXT_MAPPING, tuple))
check("3b the text targets are unique and every one lies in user_summary",
      len({t for t, _ in ad.TEXT_MAPPING}) == len(ad.TEXT_MAPPING) and all(t.startswith("user_summary.") for t, _ in ad.TEXT_MAPPING))
_tts = [t for t, _ in ad.TEXT_MAPPING]
_nts = [t for t, _ in ad.MAPPING]
check("3b no text target is, or lies below or above, a number target (a table collision would hide a value)",
      not any(a == b or a.startswith(b + ".") or b.startswith(a + ".") for a in _tts for b in _nts))
check("3b no text target lies below or above another text target",
      not any(a != b and (a.startswith(b + ".") or b.startswith(a + ".")) for a in _tts for b in _tts))
check("3b the limit is 32 characters", ad._TEXT_MAX == 32)


def _at(d, parts):
    for p in parts:
        if not isinstance(d, dict) or p not in d:
            return None
        d = d[p]
    return d


_BAD_TEXTS = (
    (True, "a bool"), (False, "False"), (5, "a number"), (1.5, "a float"), (None, "None"), (["CALM"], "a list"),
    ({"v": "CALM"}, "a dict"), ("", "an empty text"), (" ", "a blank"), ("CALM ", "a trailing blank"),
    ("CALM\n", "a trailing line break"), ("CA LM", "a blank inside"), ("CALM1", "a digit"), ("CA-LM", "a hyphen"),
    ("\u00c4LM", "a non-ASCII letter"), ("\u00df", "a sharp s (its capital form would be two letters)"),
    (SENTINEL, "a sentinel text"), ("A" * 33, "33 characters"),
)

# a text alone never makes a section (the quality label would change), so every row gets one number next to it
_NUM_ENTRY = {"movement": {"steps": {"value": 4321}}}
_US_NUM = {"totalSteps": 4321}


def _ent_t(source, value):
    e = _nest(source, value)
    e.update(_NUM_ENTRY)
    return e


for _target, _source in ad.TEXT_MAPPING:
    _sec, _rest = _target.split(".", 1)
    _parts = _rest.split(".")
    _lab = _parts[-1] if len(_parts) == 1 else _parts[0]
    _r = ad.build_raw(DAY, {"dailysummaries_v2": {"data": [_ent_t(_source, "very_stressful")]}})
    check(f"3b row {_lab}: a lower-case text arrives in capitals at {_rest}", _at(_r.get(_sec), _parts) == "VERY_STRESSFUL")
    _nested: dict = {}
    _cur = _nested
    for _p in _parts[:-1]:
        _cur = _cur.setdefault(_p, {})
    _cur[_parts[-1]] = "VERY_STRESSFUL"
    _expect = {**_US_NUM, **_nested}
    check(f"3b row {_lab}: user_summary holds the number and exactly that text, stats equals it, no other section",
          _r.get(_sec) == _expect and _r.get("stats") == _expect and set(_r) == {"date", "user_summary", "stats"})
    check(f"3b row {_lab}: stats is a deep copy (no dict is shared with user_summary)",
          _r["stats"] is not _r["user_summary"]
          and (len(_parts) == 1 or _r["stats"][_parts[0]] is not _r["user_summary"][_parts[0]]))
    _r["stats"].clear()
    check(f"3b row {_lab}: clearing stats does not change user_summary", _at(_r["user_summary"], _parts) == "VERY_STRESSFUL")
    _rc = ad.build_raw(DAY, {"dailysummaries_v2": {"data": [_ent_t(_source, "BALANCED")]}})
    check(f"3b row {_lab}: a capital text stays as it is", _at(_rc.get(_sec), _parts) == "BALANCED")
    _r32 = ad.build_raw(DAY, {"dailysummaries_v2": {"data": [_ent_t(_source, "a_" * 16)]}})
    check(f"3b row {_lab}: 32 characters are accepted (and written in capitals)", _at(_r32.get(_sec), _parts) == "A_" * 16)
    for _bad, _what in _BAD_TEXTS:
        _rb = ad.build_raw(DAY, {"dailysummaries_v2": {"data": [_ent_t(_source, _bad)]}})
        check(f"3b row {_lab}: {_what} as the source does not count (only the number is set)",
              _rb == {"date": DAY, "user_summary": _US_NUM, "stats": _US_NUM})
    _rs = ad.build_raw(DAY, {"dailysummaries_v2": {"data": [_ent_t(_source, SENTINEL)]}})
    check(f"3b row {_lab}: the sentinel text is nowhere in the result", SENTINEL not in json.dumps(_rs))

_RESP_T = {"dailysummaries_v2": {"data": [_entry(
    bodyBattery={"activityEvents": [{"deviceId": 3512007001, "eventType": "RECOVERY"}], "maxValue": 88, "minValue": 23, "latestValue": 61,
                 "dynamicFeedbackEvent": {"bodyBatteryLevel": "high", "feedbackShortType": "SHORT_SENTINEL", "eventTimestampGmt": "2026-12-01T20:00:00.0"},
                 "endOfDayDynamicFeedbackEvent": {"bodyBatteryLevel": "low", "feedbackLongType": "LONG_SENTINEL"}},
    stress={"avgLevel": 29, "maxLevel": 83, "qualifier": "calm"})]}}
_RESP_T_BEFORE = copy.deepcopy(_RESP_T)
_rt = ad.build_raw(DAY, _RESP_T)
_US_T = {**_EXPECTED_US, "bodyBatteryDynamicFeedbackEvent": {"bodyBatteryLevel": "HIGH"},
         "endOfDayBodyBatteryDynamicFeedbackEvent": {"bodyBatteryLevel": "LOW"}, "stressQualifier": "CALM"}
check("3b texts and numbers together: user_summary holds the ten numbers and the three texts, stats equals it",
      _rt["user_summary"] == _US_T and _rt["stats"] == _US_T and _rt["stats"] is not _rt["user_summary"])
check("3b the stress section stays the two numbers (the qualifier is not in it)", _rt["stress"] == _EXPECTED_STRESS)
check("3b only bodyBatteryLevel is taken out of an event: its other keys and the activity events are nowhere in the result",
      not any(s in json.dumps(_rt) for s in ("SHORT_SENTINEL", "LONG_SENTINEL", "eventTimestampGmt", "3512007001", "RECOVERY")))
check("3b the answers are not changed", _RESP_T == _RESP_T_BEFORE)
_ro = ad.build_raw(DAY, {"dailysummaries_v2": {"data": [{"calendarDate": DAY, "stress": {"qualifier": "unknown"}}]}})
check("3b a day with a text and no number: nothing is set (a text alone never makes a section)", _ro == {"date": DAY})
_rs2 = ad.build_raw(DAY, {"dailysummaries_v2": {"data": [{"calendarDate": DAY, "stress": {"avgLevel": 33, "qualifier": "calm"}}]}})
check("3b stress numbers and a qualifier but no user_summary number: the stress section stays, user_summary and stats are not made for the text",
      _rs2 == {"date": DAY, "stress": {"averageStressLevel": 33}})
_q_empty = quality.assess_quality(garmin_normalizer.normalize(ad.build_raw(DAY, {}), "api"))
_q_txt_only = quality.assess_quality(garmin_normalizer.normalize(_ro, "api"))
_q_num = quality.assess_quality(garmin_normalizer.normalize(ad.build_raw(DAY, {"dailysummaries_v2": {"data": [_entry()]}}), "api"))
_q_num_txt = quality.assess_quality(garmin_normalizer.normalize(_rt, "api"))
check("3b the quality label of a day with a text and no number is the label of an empty day", _q_txt_only == _q_empty)
check("3b the quality label of the day with numbers is the same with and without the texts", _q_num_txt == _q_num)
check("3b counter-test: the label of an empty day and of a day with numbers differ, so the two checks above are not vacuous", _q_empty != _q_num)
check("3b the result is plain JSON (dumps and loads give the same dict)", json.loads(json.dumps(_rt)) == _rt)

_nt = garmin_normalizer.normalize(_rt, "api")
_St = garmin_normalizer.summarize(_nt)
check("3b end to end: the three alerts fields of the summary hold the capital words",
      (_St["alerts"]["body_battery_level"], _St["alerts"]["body_battery_level_end_of_day"], _St["alerts"]["stress_qualifier"])
      == ("HIGH", "LOW", "CALM"))
_S_no = garmin_normalizer.summarize(garmin_normalizer.normalize(ad.build_raw(DAY, _responses()), "api"))
check("3b counter-test: the same day without the texts has the three alerts fields empty, so the check above is not vacuous",
      (_S_no["alerts"]["body_battery_level"], _S_no["alerts"]["body_battery_level_end_of_day"], _S_no["alerts"]["stress_qualifier"])
      == (None, None, None))
check("3b the validator accepts the day with the texts", garmin_validator.validate(_rt)["status"] == "ok")

# ══════════════════════════════════════════════════════════════════════════════
#  4. Choosing the entry of the day
# ══════════════════════════════════════════════════════════════════════════════
section("4. Day selection in dailysummaries_v2")

_many = {"data": [_entry("2026-11-29", movement={"steps": {"value": 111}}),
                  "not a dict", None, 5, ["x"],
                  _entry(DAY, movement={"steps": {"value": 6001, "goal": 8002}}),
                  _entry("2026-12-02", movement={"steps": {"value": 333}}),
                  _entry(DAY, movement={"steps": {"value": 9999, "goal": 9998}})]}
_rm = ad.build_raw(DAY, {"dailysummaries_v2": _many})
check("4 several entries: the one whose calendarDate is the day is used (not the first, not the last entry)",
      _rm["user_summary"]["totalSteps"] == 6001 and _rm["user_summary"]["dailyStepGoal"] == 8002)
check("4 two entries for the day: the first one wins", ad.build_raw(DAY, {"dailysummaries_v2": _many})["user_summary"]["totalSteps"] == 6001)
check("4 another day asked for: that entry is used", ad.build_raw("2026-12-02", {"dailysummaries_v2": _many})["user_summary"]["totalSteps"] == 333)
_rn = ad.build_raw("2026-12-03", {"dailysummaries_v2": _many})
check("4 no entry for the day: no user_summary, no stats, no stress (the neighbours are not used)", set(_rn) == {"date"})
check("4 a calendarDate in another format (with a time) does not match",
      set(ad.build_raw(DAY, {"dailysummaries_v2": {"data": [_entry(DAY + "T00:00:00")]}})) == {"date"})
check("4 a calendarDate that is no text does not match",
      set(ad.build_raw(DAY, {"dailysummaries_v2": {"data": [_entry(20261201)]}})) == {"date"})
check("4 the other endpoints are not filtered by the day (they are one-day answers)",
      ad.build_raw("2026-12-03", _responses())["sleep"]["dailySleepDTO"] == _responses()["sleep_day"])

# ══════════════════════════════════════════════════════════════════════════════
#  5. Input is never changed; output shares nothing with it
# ══════════════════════════════════════════════════════════════════════════════
section("5. The input stays as it is")

_inp = _responses()
_snap = copy.deepcopy(_inp)
_out = ad.build_raw(DAY, _inp)
check("5 build_raw does not change its input", _inp == _snap)
_out["sleep"]["dailySleepDTO"]["sleepTimeSeconds"] = -1
_out["heart_rates"]["heartRateValues"].append([0, 0])
_out["hrv"]["hrvSummary"]["status"] = "CHANGED"
_out["spo2"]["lowestSpO2"] = -1
_out["body_battery"].append([1, 1])
_out["body_battery"][0][1] = -1
_out["activities"][0]["activityName"] = "CHANGED"
_out["max_metrics"][0]["generic"]["fitnessAge"] = -1
_out["user_summary"]["totalSteps"] = -1
_out["stress"]["maxStressLevel"] = -1
check("5 changing the output afterwards (every key, also nested) does not change the input — no shared object", _inp == _snap)
_dev_in = _responses()
_dev_snap = copy.deepcopy(_dev_in)
ad.device_ids(_dev_in)
check("5 device_ids does not change its input", _dev_in == _dev_snap)
check("5 build_raw returns a new dict every call", ad.build_raw(DAY, _snap) is not ad.build_raw(DAY, _snap))

# ══════════════════════════════════════════════════════════════════════════════
#  6. Wrong types and empty answers: no crash
# ══════════════════════════════════════════════════════════════════════════════
section("6. Wrong types and empty answers")

_JUNK = (None, 0, 1, 7.5, True, False, "", SENTINEL, b"x", [], {}, [1, 2], ["a"], [None], {"a": 1}, {"data": 7}, {"data": None},
         {"data": [None, 3, "x"]}, ((1, 2),), {1, 2})
_DICT_ENDPOINTS = {"sleep_day": "sleep", "heartrate_day": "heart_rates", "hrv_day": "hrv", "spo2_day": "spo2"}
_LIST_ENDPOINTS = {"body_battery": "body_battery", "activities_search": "activities", "maxmet_daily": "max_metrics"}
for _ep, _key in _DICT_ENDPOINTS.items():
    _bad_ok = True
    for _junk in _JUNK:
        _res = _catch(ad.build_raw, DAY, {_ep: _junk})
        if isinstance(_res, BaseException):
            _bad_ok = False
            continue
        _r = ad.build_raw(DAY, {_ep: _junk})
        expect_key = isinstance(_junk, dict) and (bool(_junk) or _ep != "sleep_day")
        if (_key in _r) != expect_key or (not expect_key and set(_r) != {"date"}):
            _bad_ok = False
    check(f"6 {_ep}: only a dict is taken over (an empty one too, except for sleep_day); everything else: no key, no exception", _bad_ok)
for _ep, _key in _LIST_ENDPOINTS.items():
    _bad_ok = True
    for _junk in _JUNK:
        try:
            _r = ad.build_raw(DAY, {_ep: _junk})
        except BaseException:  # noqa: BLE001
            _bad_ok = False
            continue
        expect_key = isinstance(_junk, list)
        if (_key in _r) != expect_key or (not expect_key and set(_r) != {"date"}):
            _bad_ok = False
    check(f"6 {_ep}: only a list is taken over (an empty one too); everything else: no key, no exception", _bad_ok)
check("6 sleep_day empty dict: no sleep key (a flat empty answer is no sleep)", "sleep" not in ad.build_raw(DAY, {"sleep_day": {}}))
check("6 body_battery empty list: taken over as an empty list", ad.build_raw(DAY, {"body_battery": []}) == {"date": DAY, "body_battery": []})
check("6 activities_search empty list: taken over as an empty list", ad.build_raw(DAY, {"activities_search": []}) == {"date": DAY, "activities": []})
check("6 maxmet_daily empty list: taken over as an empty list", ad.build_raw(DAY, {"maxmet_daily": []}) == {"date": DAY, "max_metrics": []})
_ok = True
for _junk in _JUNK:
    try:
        _r = ad.build_raw(DAY, {"dailysummaries_v2": _junk})
    except BaseException:  # noqa: BLE001
        _ok = False
        continue
    if set(_r) != {"date"}:
        _ok = False
check("6 dailysummaries_v2: nothing usable (any wrong type, a data field of the wrong type, entries that are no dicts) -> only the date", _ok)
_ok = True
for _junk in _JUNK:
    for _field in ("movement", "calories", "intensityMinutes", "heartRate", "stress"):
        try:
            _r = ad.build_raw(DAY, {"dailysummaries_v2": {"data": [{"calendarDate": DAY, _field: _junk}]}})
        except BaseException:  # noqa: BLE001
            _ok = False
            continue
        if set(_r) - {"date", "user_summary", "stats", "stress"}:
            _ok = False
check("6 a block of an entry with the wrong type (every block, every junk value): no exception", _ok)
check("6 movement.steps of the wrong type: no exception, the other values stay",
      ad.build_raw(DAY, {"dailysummaries_v2": {"data": [{"calendarDate": DAY, "movement": {"steps": "x"}, "calories": {"burnedTotal": 2000}}]}})
      ["user_summary"] == {"totalKilocalories": 2000})

# ══════════════════════════════════════════════════════════════════════════════
#  7. Argument errors: ValueError with fixed text, no value in it
# ══════════════════════════════════════════════════════════════════════════════
section("7. Argument errors")

_BAD_DAYS = (datetime(2026, 12, 1, 8, 30), "2026-13-01", "2026-12-32", "2026-02-30", "2026-1-5", "20261201", " 2026-12-01",
             "2026-12-01 ", "2026-12-01\n", "2026-12-01T00:00:00", "２０２６-１２-０１", "", None, 20261201, b"2026-12-01", 7.5, ["2026-12-01"],
             SENTINEL + "-2026-12-01")
_ok_types = True
for _bd in _BAD_DAYS:
    _e = _catch(ad.build_raw, _bd, {})
    if not (type(_e) is ValueError and str(_e) == ad._TXT_BAD_DAY and SENTINEL not in _blob(_e) and _e.__cause__ is None and _e.__context__ is None):
        _ok_types = False
check("7 an invalid day (datetime, impossible dates, wrong formats, other types) is a ValueError with the fixed text, no cause, no context", _ok_types)
check("7 the fixed text names no value", "2026" not in ad._TXT_BAD_DAY)
check("7 both accepted forms of the day still work", ad.build_raw("2026-02-28", {})["date"] == "2026-02-28" and ad.build_raw(date(2024, 2, 29), {})["date"] == "2024-02-29")
_ok_types = True
for _br in (None, [], "text " + SENTINEL, 5, ({"a": 1},), [("sleep_day", {})], True):
    for _fn, _args in ((ad.build_raw, (DAY, _br)), (ad.device_ids, (_br,))):
        _e = _catch(_fn, *_args)
        if not (type(_e) is ValueError and str(_e) == ad._TXT_BAD_RESPONSES and SENTINEL not in _blob(_e)):
            _ok_types = False
check("7 responses that are no dict (build_raw and device_ids): ValueError with the fixed text, no value in it", _ok_types)


class _NoCopy:
    def __deepcopy__(self, memo):
        raise RuntimeError("cannot copy " + SENTINEL)


_e = _catch(ad.build_raw, DAY, {"sleep_day": {"a": _NoCopy()}})
check("7 answers that cannot be copied: ValueError with fixed text, nothing of the foreign exception (no value, cause or context)",
      type(_e) is ValueError and str(_e) == ad._TXT_NOT_COPYABLE and SENTINEL not in _blob(_e) and _e.__cause__ is None and _e.__context__ is None)
_rec = {}
_rec["self"] = _rec
check("7 an answer that holds itself (a cycle) is copied without a crash", isinstance(ad.build_raw(DAY, {"hrv_day": _rec}), dict))
_deep = []
_cur = _deep
for _ in range(5000):
    _nxt = []
    _cur.append(_nxt)
    _cur = _nxt
_e = _catch(ad.build_raw, DAY, {"body_battery": _deep})
check("7 an answer nested too deep to copy is a ValueError with the fixed text, not a RecursionError",
      _e is None or (type(_e) is ValueError and str(_e) == ad._TXT_NOT_COPYABLE))

_leak = _responses()
_leak["sleep_day"]["note"] = SENTINEL
_leak["dailysummaries_v2"]["data"][1]["movement"]["steps"]["value"] = SENTINEL
_e = _catch(ad.build_raw, "not-a-day", _leak)
check("7 no value of the answers is in the error of a bad day", _e is not None and SENTINEL not in _blob(_e))

# ══════════════════════════════════════════════════════════════════════════════
#  8. device_ids
# ══════════════════════════════════════════════════════════════════════════════
section("8. device_ids")

_ev = lambda *ids: {"bodyBattery": {"activityEvents": [{"deviceId": i, "deviceName": "Name-" + SENTINEL} for i in ids]}}  # noqa: E731
_full = {
    "dailysummaries_v2": {"data": [_ev(3512007001, 3512007001, 2201), _ev(99), {"bodyBattery": {"activityEvents": "x"}}, "x", None, {}]},
    "sleep_day": {"sleepNeed": {"deviceId": 3512007001}, "nextSleepNeed": {"deviceId": 4400}},
    "activities_search": [{"deviceId": 777777}],
    "heartrate_day": {"deviceId": 888888},
}
_ids = ad.device_ids(_full)
check("8 unique, sorted numerically, as text: summaries events and both sleep-need blocks, duplicates once",
      _ids == ["99", "2201", "4400", "3512007001"] and all(type(i) is str for i in _ids))
check("8 the result is a list", type(_ids) is list)
check("8 ids of other answers (activities, heart rate) are not read", "777777" not in _ids and "888888" not in _ids)
check("8 no device names in the result", not any(SENTINEL in i or "Name" in i for i in _ids))
check("8 only dailysummaries_v2 given", ad.device_ids({"dailysummaries_v2": _full["dailysummaries_v2"]}) == ["99", "2201", "3512007001"])
check("8 only sleepNeed given", ad.device_ids({"sleep_day": {"sleepNeed": {"deviceId": 5}}}) == ["5"])
check("8 only nextSleepNeed given", ad.device_ids({"sleep_day": {"nextSleepNeed": {"deviceId": 6}}}) == ["6"])
check("8 every entry of the summaries is read (not only the day's, not only the first)",
      ad.device_ids({"dailysummaries_v2": {"data": [_ev(10), _ev(20), _ev(30)]}}) == ["10", "20", "30"])
check("8 every event of one entry is read", ad.device_ids({"dailysummaries_v2": {"data": [_ev(41, 42, 43)]}}) == ["41", "42", "43"])
check("8 nothing given -> []", ad.device_ids({}) == [] and ad.device_ids({"sleep_day": None, "dailysummaries_v2": None}) == [])
_wrong = [True, False, 0, -5, "123", 1.5, None, [7], {"a": 1}, 2.0]
check("8 only an int above 0 counts (no bool, 0, negative, text, float, None, list, dict)",
      ad.device_ids({"dailysummaries_v2": {"data": [_ev(*_wrong)]},
                     "sleep_day": {"sleepNeed": {"deviceId": True}, "nextSleepNeed": {"deviceId": "9"}}}) == [])
check("8 ... and the valid one next to the wrong ones is found", ad.device_ids({"dailysummaries_v2": {"data": [_ev(*_wrong, 12)]}}) == ["12"])
_ok = True
for _junk in _JUNK:
    for _answers in ({"dailysummaries_v2": _junk}, {"sleep_day": _junk}, {"dailysummaries_v2": {"data": _junk}},
                     {"dailysummaries_v2": {"data": [{"bodyBattery": _junk}]}},
                     {"dailysummaries_v2": {"data": [{"bodyBattery": {"activityEvents": _junk}}]}},
                     {"dailysummaries_v2": {"data": [{"bodyBattery": {"activityEvents": [_junk]}}]}},
                     {"sleep_day": {"sleepNeed": _junk, "nextSleepNeed": _junk}}):
        try:
            _res = ad.device_ids(_answers)
        except BaseException:  # noqa: BLE001
            _ok = False
            continue
        if _res != []:
            _ok = False
check("8 wrong types anywhere on the path: no exception and no id", _ok)
check("8 a huge id is kept as it is", ad.device_ids({"sleep_day": {"sleepNeed": {"deviceId": 3512007001999}}}) == ["3512007001999"])

# ══════════════════════════════════════════════════════════════════════════════
#  9. End to end: build_raw -> normalize -> summarize, and the validator
# ══════════════════════════════════════════════════════════════════════════════
section("9. End to end through the normalizer, the summary and the validator")

_raw = ad.build_raw(DAY, _responses())
_norm = garmin_normalizer.normalize(_raw, "api")
S = garmin_normalizer.summarize(_norm)
check("9 normalize(source=api) keeps the day (date and keys)", _norm["date"] == DAY and set(_norm) == _EXPECTED_KEYS)
check("9 sleep hours: duration 7.25, deep 1.5, light 4.0, REM 1.25, awake 0.5",
      (S["sleep"]["duration_h"], S["sleep"]["deep_h"], S["sleep"]["light_h"], S["sleep"]["rem_h"], S["sleep"]["awake_h"]) == (7.25, 1.5, 4.0, 1.25, 0.5))
check("9 sleep score 81 / GOOD, SpO2 average 93.0, respiration average 14.6 (read from the wrapped sleep)",
      S["sleep"]["score"] == 81 and S["sleep"]["sleep_score_qualifier"] == "GOOD" and S["sleep"]["spo2_avg"] == 93.0
      and S["sleep"]["respiration_avg"] == 14.6)
check("9 HRV fields: last night 47, weekly 52, status BALANCED, feedback HRV_BALANCED_2",
      (S["sleep"]["hrv_last_night_ms"], S["sleep"]["hrv_weekly_avg_ms"], S["sleep"]["hrv_status"], S["sleep"]["hrv_feedback"])
      == (47, 52, "BALANCED", "HRV_BALANCED_2"))
check("9 heart rate: resting 53 (from heart_rates), max 118, min 44, average of the three values 62.0",
      (S["heartrate"]["resting_bpm"], S["heartrate"]["max_bpm"], S["heartrate"]["min_bpm"], S["heartrate"]["avg_bpm"]) == (53, 118, 44, 62.0))
check("9 steps 7321, goal 9100, calories total 2413 and active 587, intensity minutes 17 and 9 (user_summary)",
      (S["day"]["steps"], S["day"]["steps_goal"], S["day"]["calories_total"], S["day"]["calories_active"],
       S["day"]["intensity_min_moderate"], S["day"]["intensity_min_vigorous"]) == (7321, 9100, 2413, 587, 17, 9))
check("9 stress average 29 and maximum 83 (the aggregate)", (S["stress"]["stress_avg"], S["stress"]["stress_max"]) == (29, 83))
check("9 body battery 88 / 23 / 61: the day aggregates (a Personal day has no series, the list of pairs gives none)",
      (S["stress"]["body_battery_max"], S["stress"]["body_battery_min"], S["stress"]["body_battery_end"]) == (88, 23, 61))
check("9 not mapped, so empty in the summary: floors and distance", S["day"]["floors_climbed"] is None and S["day"]["distance_km"] is None)
check("9 the activity arrives (name, type, minutes, km, heart rates, calories)",
      len(S["activities"]) == 1 and S["activities"][0]["name"] == "Morning Run" and S["activities"][0]["type"] == "running"
      and S["activities"][0]["duration_min"] == 55.0 and S["activities"][0]["distance_km"] == 9.42
      and (S["activities"][0]["avg_hr"], S["activities"][0]["max_hr"], S["activities"][0]["calories"]) == (148, 171, 642))
check("9 max metrics: VO2max 49.7 and fitness age 31", S["training"]["vo2max"] == 49.7 and S["training"]["fitness_age"] == 31)
check("9 summarize does not change the raw day it gets", _norm == garmin_normalizer.normalize(ad.build_raw(DAY, _responses()), "api"))

_v = garmin_validator.validate(_raw)
check("9 the validator accepts the output: status ok, no issue above info",
      _v["status"] == "ok" and not [i for i in _v["issues"] if i["severity"] != "info"])
_v0 = garmin_validator.validate(ad.build_raw(DAY, {}))
check("9 the validator accepts a day without any answer (only the date)", _v0["status"] == "ok")
_v1 = garmin_validator.validate(ad.build_raw(DAY, _all))
check("9 the validator accepts every key the adapter can set", _v1["status"] == "ok")
_v_bad = garmin_validator.validate({**_raw, "stress": {"averageStressLevel": 250}})
check("9 counter-test: the validator does react to a bad value (stress above 100 -> warning), so the checks above are not vacuous",
      _v_bad["status"] == "warning")
_S0 = garmin_normalizer.summarize(garmin_normalizer.normalize(ad.build_raw(DAY, {}), "api"))
check("9 a day without answers summarizes to empty fields, not to an error",
      _S0["date"] == DAY and _S0["day"]["steps"] is None and _S0["heartrate"]["resting_bpm"] is None and _S0["stress"]["stress_avg"] is None)

# ══════════════════════════════════════════════════════════════════════════════
#  10. The module itself: pure
# ══════════════════════════════════════════════════════════════════════════════
section("10. The module is pure")

_tree = ast.parse((_SRC / "garmin" / "garmin_personal_adapter.py").read_text(encoding="utf-8"))
_imports = {a.name.split(".")[0] for n in ast.walk(_tree) if isinstance(n, ast.Import) for a in n.names}
_imports |= {n.module.split(".")[0] for n in ast.walk(_tree) if isinstance(n, ast.ImportFrom) and n.module}
check("10 imports: copy, math, re and datetime only (no project module, no logging, no file or network module)", _imports == {"copy", "math", "re", "datetime"})
check("10 no open(), print(), write or log call in the module",
      not any(isinstance(n, ast.Call) and ((isinstance(n.func, ast.Name) and n.func.id in ("open", "print"))
                                          or (isinstance(n.func, ast.Attribute) and n.func.attr in ("write_text", "write_bytes", "write", "debug", "info", "warning", "error")))
              for n in ast.walk(_tree)))
check("10 the public functions are build_raw and device_ids",
      {n.name for n in _tree.body if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")} == {"build_raw", "device_ids"})

summary()
