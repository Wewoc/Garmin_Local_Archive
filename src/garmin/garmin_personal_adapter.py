#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
garmin_personal_adapter.py

Adapter from the answers of the Personal API into the raw day format (v1.7.9.2, block P1c).
garmin_personal_api.py fetches and returns parsed JSON; this module turns the answers of one
calendar day into the dict that the pipeline calls a "raw day" (the same shape the normalizer,
the validator and the summary already read). Pure functions: no file, no network, no logging,
no ENV. Nothing here writes or reads anything but its arguments.

Public functions:
  build_raw(day, responses) -> dict   the raw day built from the answers of one day
  device_ids(responses)     -> list   the device ids the answers name (a partial source only)

responses is a dict: endpoint name (the names of garmin_personal_api.ENDPOINTS) -> the parsed
JSON that PersonalApi.fetch_day / fetch_range returned. None or a missing name means "nothing
delivered". The argument is never changed: the result is built from a deep copy, so it shares no
object with the input. A value of the wrong type inside an answer counts as not present, never as
a crash and never as an exception with a value in its text.

What is taken over (key of the raw day <- source):
  sleep           <- sleep_day, wrapped: {"dailySleepDTO": <the flat answer, unchanged>}
  heart_rates     <- heartrate_day, unchanged
  hrv             <- hrv_day, unchanged
  spo2            <- spo2_day, unchanged
  body_battery    <- body_battery, unchanged (the pairs [timestamp, value] stay pairs)
  activities      <- activities_search, unchanged
  max_metrics     <- maxmet_daily, unchanged
  user_summary, stats, stress <- the entry of dailysummaries_v2 whose calendarDate is the day,
                     through the table MAPPING (the one place that holds the names). stats is
                     a copy of user_summary (the same values, its own dict). stress has the
                     shape the bulk import builds in garmin_import.parse_day.
A key is set only when its source has the expected type; a key without a source is absent.

Known differences / not mapped (measured by the maintainer on 2026-12-04 on 19 days, counts only):
  - Not set at all: respiration, steps, the stress and step curves, training_status,
    training_readiness, race_predictions, and in user_summary floorsAscended,
    totalDistanceMeters, minHeartRate and maxHeartRate.
  - Compared with the old path on 19 days: steps, step goal, total and active calories,
    intensity minutes, resting heart rate, stress average and stress maximum were equal on all 19
    days; the distance on 17 of 19; the floors on only 7 of 19 (more than 10 % apart on 11 days);
    the minimum and maximum heart rate of user_summary differ (those in heart_rates are equal).
    That is why the last three are not mapped.
  - Sleep comes without the movement series, but with the highest and lowest respiration
    (highestRespirationValue, lowestRespirationValue).
  - SpO2 has four more names and a list in an hourly grid (monitoringEnvironmentValues).
  - Body battery arrives as pairs [timestamp, value], not as triples [timestamp, status, value].
    The quality level of a Personal day is decided by later blocks (P2/P3), not by this adapter.
  - The day series (heart rate, HRV, SpO2, body battery) exist only up to an age of 123 days.

device_ids() collects the device ids the answers name: the activity events of the body battery in
every entry of dailysummaries_v2 (bodyBattery.activityEvents[*].deviceId) and the two sleep-need
blocks of sleep_day (sleepNeed.deviceId, nextSleepNeed.deviceId). The Personal API delivers no
device names there, so there are no names. It is a partial source and nothing more: the device
table is not decided here.

No GUI logic. Standard library only.
"""

import copy
import math
import re
from datetime import date, datetime

# ── Mapping: target (section.name) <- source path inside one entry of dailysummaries_v2 ──────────
# One table, read by build_raw(); no second set of names in the code. A value counts only when it
# is a finite int or float (not a bool, not NaN, not Infinity). The part before the first dot of the target is the section of
# the raw day ("user_summary" or "stress").
MAPPING = (
    ("user_summary.totalSteps",               "movement.steps.value"),
    ("user_summary.dailyStepGoal",            "movement.steps.goal"),
    ("user_summary.totalKilocalories",        "calories.burnedTotal"),
    ("user_summary.activeKilocalories",       "calories.burnedActive"),
    ("user_summary.moderateIntensityMinutes", "intensityMinutes.moderate"),
    ("user_summary.vigorousIntensityMinutes", "intensityMinutes.vigorous"),
    ("user_summary.restingHeartRate",         "heartRate.restingValue"),
    ("stress.averageStressLevel",             "stress.avgLevel"),
    ("stress.maxStressLevel",                 "stress.maxLevel"),
)

# ── Fixed texts (no value of the arguments ever goes into an error) ──────────────────────────────
_TXT_BAD_DAY       = "a day (datetime.date or text YYYY-MM-DD) is required"
_TXT_BAD_RESPONSES = "the answers must be a dict (endpoint name -> parsed JSON)"
_TXT_NOT_COPYABLE  = "the answers could not be copied"

_DAY_TEXT = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


# ══════════════════════════════════════════════════════════════════════════════
#  Helpers
# ══════════════════════════════════════════════════════════════════════════════

def _day_text(day) -> str:
    """The day as YYYY-MM-DD, or a ValueError with fixed text (raised outside the except block: no value in the traceback)."""
    result = None
    if isinstance(day, datetime):
        result = None
    elif isinstance(day, date):
        result = day.isoformat()
    elif isinstance(day, str) and _DAY_TEXT.fullmatch(day):
        try:
            result = datetime.strptime(day, "%Y-%m-%d").date().isoformat()
        except ValueError:
            result = None
    if result is None:
        raise ValueError(_TXT_BAD_DAY)
    return result


def _check_responses(responses) -> None:
    if not isinstance(responses, dict):
        raise ValueError(_TXT_BAD_RESPONSES)


def _is_number(value) -> bool:
    """A finite int or float, never a bool (NaN and Infinity do not count: json.dumps would write invalid JSON)."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _dig(entry, path: str):
    """The value at the dotted path inside nested dicts, or None when any step is missing or no dict."""
    for key in path.split("."):
        if not isinstance(entry, dict):
            return None
        entry = entry.get(key)
    return entry


def _day_entry(response, day: str):
    """The entry of a dailysummaries_v2 answer whose calendarDate is the day (the first one), or None."""
    data = response.get("data") if isinstance(response, dict) else None
    if not isinstance(data, list):
        return None
    for entry in data:
        if isinstance(entry, dict) and entry.get("calendarDate") == day:
            return entry
    return None


def _mapped(entry) -> dict:
    """{section: {name: value}} for the rows of MAPPING whose source in `entry` is a number; sections without a value are left out."""
    out: dict = {}
    for target, source in MAPPING:
        section, name = target.split(".", 1)
        value = _dig(entry, source)
        if _is_number(value):
            out.setdefault(section, {})[name] = value
    return out


# ══════════════════════════════════════════════════════════════════════════════
#  Public functions
# ══════════════════════════════════════════════════════════════════════════════

def build_raw(day, responses) -> dict:
    """
    The raw day of `day` built from the answers of the Personal API (see the module docstring).

    day       : datetime.date or text YYYY-MM-DD; anything else is a ValueError with fixed text.
    responses : dict, endpoint name -> parsed JSON (or None); anything else is a ValueError.

    Returns a dict that starts with {"date": "YYYY-MM-DD"}. Keys are set only when their source has
    the expected type. The argument is not changed; the result shares no object with it.
    """
    day_str = _day_text(day)
    _check_responses(responses)
    failure = False
    try:
        data = copy.deepcopy(responses)
    except Exception:
        failure = True
    if failure:
        raise ValueError(_TXT_NOT_COPYABLE)

    raw: dict = {"date": day_str}

    sleep = data.get("sleep_day")
    if isinstance(sleep, dict) and sleep:
        raw["sleep"] = {"dailySleepDTO": sleep}

    for endpoint, key in (("heartrate_day", "heart_rates"), ("hrv_day", "hrv"), ("spo2_day", "spo2")):
        value = data.get(endpoint)
        if isinstance(value, dict):
            raw[key] = value

    for endpoint, key in (("body_battery", "body_battery"), ("activities_search", "activities"), ("maxmet_daily", "max_metrics")):
        value = data.get(endpoint)
        if isinstance(value, list):
            raw[key] = value

    entry = _day_entry(data.get("dailysummaries_v2"), day_str)
    if entry is not None:
        mapped = _mapped(entry)
        if mapped.get("user_summary"):
            raw["user_summary"] = mapped["user_summary"]
            raw["stats"] = dict(mapped["user_summary"])
        if mapped.get("stress"):
            raw["stress"] = mapped["stress"]
    return raw


def device_ids(responses) -> list:
    """
    The device ids that the answers name, as text: unique and sorted (numerically). Sources:
    bodyBattery.activityEvents[*].deviceId of every entry of dailysummaries_v2, and sleepNeed.deviceId
    and nextSleepNeed.deviceId of sleep_day. Only an int above 0 counts (no bool); anything else is
    skipped. There are no device names in these answers. A partial source only (see the module docstring).
    """
    _check_responses(responses)
    found = set()

    def take(value) -> None:
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            found.add(value)

    summaries = responses.get("dailysummaries_v2")
    entries = summaries.get("data") if isinstance(summaries, dict) else None
    for entry in entries if isinstance(entries, list) else []:
        events = _dig(entry, "bodyBattery.activityEvents")
        for event in events if isinstance(events, list) else []:
            if isinstance(event, dict):
                take(event.get("deviceId"))

    sleep = responses.get("sleep_day")
    if isinstance(sleep, dict):
        for block in ("sleepNeed", "nextSleepNeed"):
            part = sleep.get(block)
            if isinstance(part, dict):
                take(part.get("deviceId"))

    return [str(i) for i in sorted(found)]
