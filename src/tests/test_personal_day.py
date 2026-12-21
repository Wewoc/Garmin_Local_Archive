#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_personal_day.py — garmin_personal_day (one day of the Personal run, v1.7.9.3, block P2c-2a)

Run from the project folder:
    python tests/test_personal_day.py

process_day fetches the 8 endpoints of one day, judges the day and hands it to the store (garmin_personal_writer).
No network, no real key, no real keyring: sections 1 to 8 drive it with a scripted stand-in for the access module
(fetch_day(name, date) -> (status, data), the shape of the real one); section 9 runs the real PersonalApi on a fake
session. Everything runs in an isolated temp folder with synthetic days; the values are chosen so that a mutant that
swaps or drops a rule cannot pass by chance. Shared setup lives in gla_testenv.py.
"""

import json
import logging
import shutil
import sys
from datetime import date, datetime, timedelta
from unittest.mock import patch

from gla_testenv import cfg, _isolated_log_env, _cfg_values  # sets up the environment; must precede garmin_* imports
from support import check, section, summary


class _NoRealKeyring:
    """Stands in for keyring: any use means a test reached the real credential manager."""
    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        raise AssertionError(f"the real keyring was used ({name})")


sys.modules["keyring"] = _NoRealKeyring()

import garmin_personal_adapter as ad  # noqa: E402
import garmin_personal_api as papi  # noqa: E402
import garmin_personal_day as pd  # noqa: E402
import garmin_personal_writer as pw  # noqa: E402
import garmin_quality as quality  # noqa: E402
import garmin_redact  # noqa: E402

DAY = "2026-12-01"
TODAY = date(2026, 12, 5)
SENTINEL = "SENTINEL-VALUE-DO-NOT-LEAK-7d41"
LIMIT = cfg.EMPTY_ANSWER_LIMIT
KEY = "PKEY-sentinel-3f9a7c1e5b2d4086-DO-NOT-LEAK"


# ══════════════════════════════════════════════════════════════════════════════
#  Synthetic answers and stand-ins
# ══════════════════════════════════════════════════════════════════════════════

def _summary(day, steps):
    """A dailysummaries_v2 answer with the day's entry (steps only: label "standard")."""
    return {"data": [{"calendarDate": day, "movement": {"steps": {"value": steps}}}]}


def _rich(day=DAY, steps=4321, hr=3):
    """Answers for all 8 endpoints (heart rate values: label "high"); one value carries the sentinel."""
    return {
        "sleep_day": {"sleepTimeSeconds": 27000},
        "heartrate_day": {"heartRateValues": [[1000 + i, 60 + i] for i in range(hr)]},
        "hrv_day": {"hrvSummary": {"lastNightAvg": 41, "tag": SENTINEL}},
        "spo2_day": {"averageSpO2": 95},
        "dailysummaries_v2": _summary(day, steps),
        "body_battery": [{"charged": 33}],
        "activities_search": [{"activityId": 7}],
        "maxmet_daily": [{"vo2": 51}],
    }


class FakeApi:
    """fetch_day(name, day) -> (status, data) from a script: a value, None (no content) or an exception to raise."""
    def __init__(self, script=None):
        self.script = dict(script or {})
        self.calls = []

    def fetch_day(self, name, day):
        self.calls.append((name, day))
        item = self.script.get(name)
        if isinstance(item, BaseException):
            raise item
        return (204, None) if item is None else (200, item)

    def names(self):
        return [c[0] for c in self.calls]


class _Cap(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


def _capture(fn):
    """(result, joined log text of the module and of the store) of fn(). Logging is off in the suite; on for the call only."""
    cap = _Cap()
    loggers = [logging.getLogger("garmin_personal_day"), logging.getLogger("garmin_personal_writer")]
    old = [lg.level for lg in loggers]
    disabled = logging.root.manager.disable
    logging.disable(logging.NOTSET)
    for lg in loggers:
        lg.setLevel(logging.DEBUG)
        lg.addHandler(cap)
    try:
        result = fn()
    finally:
        for lg, level in zip(loggers, old):
            lg.removeHandler(cap)
            lg.setLevel(level)
        logging.disable(disabled)
    return result, "\n".join(cap.lines)


def _day(api, day=DAY, today=TODAY):
    return pd.process_day(api, day, today)


def _catch(fn):
    try:
        fn()
    except BaseException as e:  # noqa: BLE001
        return e
    return None


def _files(root):
    return {} if not root.exists() else {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


with _isolated_log_env("personal_day") as base, _cfg_values(
        PERSONAL_DIR=base / "personal", PERSONAL_RAW_DIR=base / "personal" / "raw",
        PERSONAL_SOURCE_DIR=base / "personal" / "source"):

    def _fresh():
        shutil.rmtree(cfg.PERSONAL_DIR, ignore_errors=True)

    counter_file = cfg.PERSONAL_DIR / cfg.PERSONAL_EMPTY_FILE_NAME

    # ══════════════════════════════════════════════════════════════════════════
    section("P2c-2a.1 names and the endpoint list held against the adapter")
    check("the outcome words", (pd.STORED, pd.WRITE_FAILED, pd.EMPTY, pd.ENDPOINT_FAILED) == ("stored", "write_failed", "empty", "endpoint_failed"))
    check("DAY_ENDPOINTS: 8 distinct names, all known to the access module", len(pd.DAY_ENDPOINTS) == 8 and len(set(pd.DAY_ENDPOINTS)) == 8
          and set(pd.DAY_ENDPOINTS) <= set(papi.ENDPOINTS))
    unused = sorted(set(papi.ENDPOINTS) - set(pd.DAY_ENDPOINTS))
    check("the four endpoints the adapter does not read are the rest", unused == ["hrv_daily_range", "sleep_summaries", "steps_daily", "stress_daily"])
    base_raw = ad.build_raw(DAY, {})
    full = _rich()
    check("build_raw with all 12 names equals build_raw with only the 8 (the adapter reads nothing else)",
          ad.build_raw(DAY, {**full, **{n: {"data": [{"calendarDate": DAY, "movement": {"steps": {"value": 999}}}]} for n in unused}}) == ad.build_raw(DAY, full))
    probes = [{"x": 1}, [{"x": 1}], _summary(DAY, 999), {"heartRateValues": [[1, 2]]}, [1, 2, 3], "text", 5]
    check("every one of the 8 changes the raw day with a rich probe (the list is not too long)",
          all(any(ad.build_raw(DAY, {n: p}) != base_raw for p in probes) for n in pd.DAY_ENDPOINTS))
    check("none of the 4 unused changes it with any probe (the list is not too short)",
          all(ad.build_raw(DAY, {n: p}) == base_raw for n in unused for p in probes))

    # ══════════════════════════════════════════════════════════════════════════
    section("P2c-2a.2 fetch_answers")
    api = FakeApi({**_rich(), "spo2_day": None})
    responses, failed = pd.fetch_answers(api, date(2026, 12, 1))
    check("one call per endpoint, in the order of DAY_ENDPOINTS, with the date as a date", api.names() == list(pd.DAY_ENDPOINTS)
          and all(c[1] == date(2026, 12, 1) and type(c[1]) is date for c in api.calls))
    check("every answer is in the result, 'no content' is the answer None, nothing failed",
          list(responses) == list(pd.DAY_ENDPOINTS) and responses["spo2_day"] is None and responses["sleep_day"] == {"sleepTimeSeconds": 27000} and failed == [])
    api = FakeApi({**_rich(), "hrv_day": papi.PersonalRequestError("fixed", 500), "maxmet_daily": papi.PersonalTruncatedError("fixed", 200)})
    responses, failed = pd.fetch_answers(api, date(2026, 12, 1))
    check("a request error and a truncated answer end only their endpoint: the others are still fetched", api.names() == list(pd.DAY_ENDPOINTS))
    check("the failed names are listed, in order, and their answers are not in the result",
          failed == ["hrv_day", "maxmet_daily"] and "hrv_day" not in responses and "maxmet_daily" not in responses and len(responses) == 6)
    for exc in (papi.PersonalKeyError("k"), papi.PersonalRateLimited("r", 429), papi.PersonalAuthError("a", 401), papi.PersonalBudgetExhausted("b")):
        api = FakeApi({**_rich(), "hrv_day": exc})
        e = _catch(lambda: pd.fetch_answers(api, date(2026, 12, 1)))
        check(f"{type(exc).__name__} leaves fetch_answers and no later endpoint is called",
              e is exc and api.names() == ["sleep_day", "heartrate_day", "hrv_day"])
    for exc in (papi.PersonalApiError("not connected"), ValueError("v"), RuntimeError("r"), KeyError("k")):
        api = FakeApi({**_rich(), "hrv_day": exc})
        check(f"{type(exc).__name__} is not caught", _catch(lambda: pd.fetch_answers(api, date(2026, 12, 1))) is exc)

    # ══════════════════════════════════════════════════════════════════════════
    section("P2c-2a.3 the day argument")
    bad = [None, 20261201, date(2026, 12, 1), datetime(2026, 12, 1), "2026-12-1", "20261201", "2026-W49-1", "2026-02-30", "2026-13-01",
           "２０２６-12-01", "2026-12-01\n", " 2026-12-01", "2026-12-01T00:00:00", "", b"2026-12-01"]
    for value in bad:
        api = FakeApi(_rich())
        e = _catch(lambda: _day(api, value))
        check(f"day {value!r} is a ValueError before any call", isinstance(e, ValueError) and api.calls == [])
    api = FakeApi(_rich())
    e = _catch(lambda: _day(api, SENTINEL))
    check("the error text does not contain the value", isinstance(e, ValueError) and SENTINEL not in str(e) and SENTINEL not in repr(e))
    for value in (TODAY.isoformat(), (TODAY + timedelta(days=1)).isoformat(), "2099-01-01"):
        api = FakeApi(_rich())
        e = _catch(lambda: _day(api, value))
        check(f"day {value} (today or later) is a ValueError before any call", isinstance(e, ValueError) and api.calls == [])
    for value in ("2026-12-05", datetime(2026, 12, 5), 5, "x"):
        api = FakeApi(_rich())
        e = _catch(lambda: pd.process_day(api, DAY, value))
        check(f"today={value!r} is a ValueError before any call", isinstance(e, ValueError) and api.calls == [])
    _fresh()
    api = FakeApi(_rich())
    check("yesterday is allowed", _day(api, "2026-12-04")["outcome"] == pd.STORED)
    api = FakeApi(_rich())
    check("without `today` the real today is used (a day long ago works)", pd.process_day(api, "2020-01-01")["outcome"] == pd.STORED)

    class _Date(date):
        @classmethod
        def today(cls):
            return cls(2030, 1, 1)

    with patch.object(pd, "date", _Date):
        api = FakeApi(_rich())
        e1 = _catch(lambda: pd.process_day(api, "2030-01-01"))
        e2 = _catch(lambda: pd.process_day(api, "2029-12-31"))
    check("without `today` the day is judged against date.today() (a stand-in for the clock: its today is allowed up to the day before)",
          isinstance(e1, ValueError) and e2 is None and api.names() == list(pd.DAY_ENDPOINTS))

    # ══════════════════════════════════════════════════════════════════════════
    section("P2c-2a.4 a day with values: stored, counter starts over")
    _fresh()
    pw.record_empty_answer(DAY)
    check("(setup) the counter of the day is 1", pw.load_empty_answers() == {DAY: {"empty_answers": 1}})
    api = FakeApi(_rich())
    r, text = _capture(lambda: _day(api))
    check("outcome stored, label high (heart rate values), written, nothing failed",
          (r["day"], r["outcome"], r["label"], r["written"], r["failed_endpoints"]) == (DAY, "stored", "high", "written", []))
    check("the day is in raw/ and source/ of the store", pw.list_days() == [DAY] and pw.list_source_days() == [DAY])
    state, doc = pw.load_day(DAY)
    check("the raw day holds the steps of the answer", state == "ok" and doc["raw"]["user_summary"]["totalSteps"] == 4321)
    sstate, sdoc = pw.load_source(DAY)
    check("the source holds the answers of all 8 endpoints unchanged", sstate == "ok" and sdoc["responses"] == _rich())
    check("the counter of the day is gone", pw.load_empty_answers() == {} and r["counter"] is None and r["counter_unwritable"] is False and r["given_up"] is False)
    check("no warning for a complete day", "⚠" not in text)
    check("the quality log was not touched", not cfg.QUALITY_LOG_FILE.exists())

    _fresh()
    answers = {n: None for n in pd.DAY_ENDPOINTS}
    answers["dailysummaries_v2"] = _summary(DAY, 17)
    r = _day(FakeApi(answers))
    check("only a daily summary: label standard, stored", (r["label"], r["outcome"], r["written"]) == ("standard", "stored", "written"))

    _fresh()
    answers = {n: None for n in pd.DAY_ENDPOINTS}
    answers["dailysummaries_v2"] = _summary(DAY, 0)
    r = _day(FakeApi(answers))
    check("0 steps is a value: standard, stored (as in the collector)", (r["label"], r["outcome"]) == ("standard", "stored") and pw.list_days() == [DAY])

    _fresh()
    r1 = _day(FakeApi(_rich()))
    r2 = _day(FakeApi(_rich()))
    check("the same answers again: unchanged, still stored", (r1["written"], r2["written"], r2["outcome"]) == ("written", "unchanged", "stored"))
    r3 = _day(FakeApi({n: None for n in pd.DAY_ENDPOINTS} | {"dailysummaries_v2": _summary(DAY, 5)}))
    check("fewer values than stored: kept, still stored, the stored day is unchanged", (r3["written"], r3["outcome"]) == ("kept", "stored")
          and pw.load_day(DAY)[1]["raw"]["user_summary"]["totalSteps"] == 4321)
    pw.record_empty_answer(DAY)
    r4 = _day(FakeApi(_rich()))
    check("unchanged and kept also start the counter over", r4["written"] == "unchanged" and pw.load_empty_answers() == {})
    pw.record_empty_answer(DAY)
    _day(FakeApi({n: None for n in pd.DAY_ENDPOINTS} | {"dailysummaries_v2": _summary(DAY, 5)}))
    check("... kept too", pw.load_empty_answers() == {})

    # ══════════════════════════════════════════════════════════════════════════
    section("P2c-2a.4b the label comes from the normalised day")
    _fresh()
    seen = []
    real_normalize = pd.normalizer.normalize

    def _spy(raw, source=None):
        seen.append((raw, source))
        return real_normalize(raw, source=source)

    with patch.object(pd.normalizer, "normalize", _spy):
        _day(FakeApi(_rich()))
    check("normalize is called once, with the raw day of the adapter and source 'api'",
          len(seen) == 1 and seen[0][1] == "api" and seen[0][0] == ad.build_raw(DAY, _rich()))
    _fresh()
    with patch.object(pd.normalizer, "normalize", lambda raw, source=None: {}):
        r = _day(FakeApi(_rich()))
    check("the label is the one of the normalised day, not of the raw day (a normalised day without values: empty, not stored)",
          (r["label"], r["outcome"]) == ("failed", "empty") and pw.list_days() == [])
    _fresh()
    stored_args = []

    def _spy_write(day_text, responses, raw, fetched_at=None):
        stored_args.append((day_text, responses, raw))
        return "written"

    with patch.object(pd.normalizer, "normalize", lambda raw, source=None: {"user_summary": {"totalSteps": 1}, "marker": 1}), \
            patch.object(pd.writer, "write_day", _spy_write):
        r = _day(FakeApi(_rich()))
    check("the store gets the answers and the raw day of the adapter, not the normalised day",
          r["outcome"] == "stored" and stored_args == [(DAY, _rich(), ad.build_raw(DAY, _rich()))])
    _fresh()

    # ══════════════════════════════════════════════════════════════════════════
    section("P2c-2a.5 a clear empty answer: counted, given up once at the limit")
    _fresh()
    empty = {n: None for n in pd.DAY_ENDPOINTS}
    check("(setup) the limit is 2", LIMIT == 2)
    r1, t1 = _capture(lambda: _day(FakeApi(empty)))
    check("all endpoints answer 'no content': outcome empty, label failed, counter 1, nothing written",
          (r1["outcome"], r1["label"], r1["counter"], r1["written"], r1["given_up"]) == ("empty", "failed", 1, None, False)
          and pw.list_days() == [] and pw.list_source_days() == [])
    check("the counter file holds 1 for the day", pw.load_empty_answers() == {DAY: {"empty_answers": 1}})
    check("no line 'given up' before the limit", "given up" not in t1)
    r2, t2 = _capture(lambda: _day(FakeApi(empty)))
    check("the second empty answer reaches the limit: counter 2, given_up, one line", (r2["counter"], r2["given_up"]) == (2, True) and t2.count("given up") == 1)
    check("the line names the day and the count, not a value", DAY in t2 and "2 times" in t2)
    r3, t3 = _capture(lambda: _day(FakeApi(empty)))
    check("a third call counts on but says 'given up' no more", (r3["counter"], r3["given_up"]) == (3, False) and "given up" not in t3)

    _fresh()
    answers = {n: {} if n in ("heartrate_day", "hrv_day") else [] for n in pd.DAY_ENDPOINTS}
    r = _day(FakeApi(answers))
    check("empty objects and lists are an empty answer too", (r["outcome"], r["counter"]) == ("empty", 1))
    _fresh()
    r = _day(FakeApi({n: None for n in pd.DAY_ENDPOINTS} | {"dailysummaries_v2": {"data": [{"calendarDate": DAY}]}}))
    check("a scaffold (the day's entry without a leaf value) is empty", (r["outcome"], r["label"]) == ("empty", "failed"))
    _fresh()
    r = _day(FakeApi({n: None for n in pd.DAY_ENDPOINTS} | {"dailysummaries_v2": _summary("2026-11-30", 99)}))
    check("a summary of another day is empty", r["outcome"] == "empty" and pw.list_days() == [])
    _fresh()
    r = _day(FakeApi({n: None for n in pd.DAY_ENDPOINTS} | {"sleep_day": {"sleepTimeSeconds": 27000}, "spo2_day": {"averageSpO2": 95}}))
    check("known limit, pinned: values only outside the daily summary and the heart rate (sleep, SpO2) are counted as empty and not stored",
          (r["outcome"], r["label"], r["counter"]) == ("empty", "failed", 1) and pw.list_days() == [] and pw.list_source_days() == [])

    # ══════════════════════════════════════════════════════════════════════════
    section("P2c-2a.6 endpoints that failed")
    _fresh()
    script = {**_rich(), "spo2_day": papi.PersonalRequestError("fixed", 500)}
    r, text = _capture(lambda: _day(FakeApi(script)))
    check("a failed endpoint and a day with values: stored like in the collector, the failed name is listed",
          (r["outcome"], r["written"], r["failed_endpoints"]) == ("stored", "written", ["spo2_day"]))
    check("the answer of the failed endpoint is not in the stored source", "spo2_day" not in pw.load_source(DAY)[1]["responses"])
    check("two warnings name the endpoint (that it failed; that the day is stored without it)", text.count("spo2_day") == 2 and "not completed automatically" in text)
    check("a stored day with a failed endpoint starts the counter over", pw.load_empty_answers() == {})
    _fresh()
    pw.record_empty_answer(DAY)
    _day(FakeApi(script))
    check("... also when a counter was there before (an earlier empty answer)", pw.load_empty_answers() == {})
    _fresh()

    _fresh()
    r, text = _capture(lambda: _day(FakeApi({n: None for n in pd.DAY_ENDPOINTS} | {"hrv_day": papi.PersonalTruncatedError("fixed", 200)})))
    check("a failed endpoint and nothing else: endpoint_failed, not stored, NOT counted",
          (r["outcome"], r["label"], r["failed_endpoints"], r["counter"], r["written"]) == ("endpoint_failed", "failed", ["hrv_day"], None, None)
          and pw.load_empty_answers() == {} and pw.list_days() == [] and not counter_file.exists())
    check("... and says so", "hrv_day" in text and "not counted" in text)
    _fresh()
    pw.record_empty_answer(DAY)
    r = _day(FakeApi({n: papi.PersonalRequestError("fixed", 500) for n in pd.DAY_ENDPOINTS}))
    check("all 8 endpoints failed: endpoint_failed, an existing counter stays as it is",
          r["outcome"] == "endpoint_failed" and len(r["failed_endpoints"]) == 8 and pw.load_empty_answers() == {DAY: {"empty_answers": 1}})
    shared = ["hrv_day"]
    with patch.object(pd, "fetch_answers", return_value=({n: None for n in pd.DAY_ENDPOINTS if n != "hrv_day"}, shared)):
        r = _day(FakeApi())
    r["failed_endpoints"].append("x")
    check("the result's list is a copy (changing it does not change the list of fetch_answers)", shared == ["hrv_day"] and r["outcome"] == "endpoint_failed")

    # ══════════════════════════════════════════════════════════════════════════
    section("P2c-2a.7 a refused day, a counter that cannot be written, an unknown label")
    _fresh()
    script = _rich()
    script["heartrate_day"] = {"heartRateValues": [[1, float("nan")]]}
    r, text = _capture(lambda: _day(FakeApi(script)))
    check("the store refuses a day it cannot write as JSON: write_failed, written 'failed'", (r["outcome"], r["written"], r["label"]) == ("write_failed", "failed", "high"))
    check("... nothing stored, nothing counted, and the line says it comes back", pw.list_days() == [] and not counter_file.exists() and "fetched again" in text)

    _fresh()
    counter_file.parent.mkdir(parents=True, exist_ok=True)
    newer = json.dumps({"schema_version": 5, "days": {DAY: {"empty_answers": 1}}}).encode("utf-8")
    counter_file.write_bytes(newer)
    r, text = _capture(lambda: _day(FakeApi(empty)))
    check("a counter file of a newer schema: empty, but the count could not be written: counter None, flag set",
          (r["outcome"], r["counter"], r["counter_unwritable"], r["given_up"]) == ("empty", None, True, False))
    check("... loud, and the file is byte-equal", "could not be written" in text and DAY in text and counter_file.read_bytes() == newer)
    r, text = _capture(lambda: _day(FakeApi(_rich())))
    check("the same file with a day that gives values: stored, the reset could not be written: flag set, loud",
          (r["outcome"], r["written"], r["counter_unwritable"]) == ("stored", "written", True) and "could not be reset" in text and counter_file.read_bytes() == newer)
    r = _day(FakeApi(_rich()), "2026-12-02")
    check("the flag belongs to the day: another day stored against the same file sets it too", r["counter_unwritable"] is True)

    _fresh()
    with patch.object(quality, "assess_quality", return_value="medium"):
        e = _catch(lambda: _day(FakeApi(_rich())))
    check("a label the collector never gives is a RuntimeError (no silent count), nothing written or counted",
          isinstance(e, RuntimeError) and pw.list_days() == [] and not counter_file.exists() and "medium" in str(e))

    # ══════════════════════════════════════════════════════════════════════════
    section("P2c-2a.8 a stop error ends the day without a trace")
    for exc in (papi.PersonalKeyError("k"), papi.PersonalRateLimited("r", 429), papi.PersonalAuthError("a", 401), papi.PersonalBudgetExhausted("b")):
        _fresh()
        api = FakeApi({**_rich(), "hrv_day": exc})
        e = _catch(lambda: _day(api))
        check(f"{type(exc).__name__}: leaves process_day, no later endpoint, nothing written, nothing counted",
              e is exc and api.names() == ["sleep_day", "heartrate_day", "hrv_day"] and pw.list_days() == [] and pw.list_source_days() == []
              and not counter_file.exists())
    _fresh()
    pw.record_empty_answer(DAY)
    before = counter_file.read_bytes()
    e = _catch(lambda: _day(FakeApi({**empty, "hrv_day": papi.PersonalRateLimited("r", 429)})))
    check("a stop on an empty day does not count it (the counter file is byte-equal)", isinstance(e, papi.PersonalRateLimited) and counter_file.read_bytes() == before)
    _fresh()
    e = _catch(lambda: _day(FakeApi({**_rich(), "hrv_day": papi.PersonalRequestError("fixed", 500), "spo2_day": papi.PersonalBudgetExhausted("b")})))
    check("a stop after an earlier failed endpoint: still a stop", isinstance(e, papi.PersonalBudgetExhausted))
    e = _catch(lambda: _day(FakeApi({**_rich(), "hrv_day": ValueError("v")})))
    check("any other exception goes up unchanged", type(e) is ValueError)

    # ══════════════════════════════════════════════════════════════════════════
    section("P2c-2a.9 no value in a result or a log line")
    _fresh()
    results, texts = [], []
    for script in (_rich(), {**_rich(), "spo2_day": papi.PersonalRequestError("fixed", 500)}, empty,
                   {**empty, "hrv_day": {"tag": SENTINEL}}, {**_rich(), "heartrate_day": {"heartRateValues": [[1, float("nan")]]}}):
        r, text = _capture(lambda s=script: _day(FakeApi(s), DAY))
        results.append(r)
        texts.append(text)
    check("no result holds the sentinel", not any(SENTINEL in repr(r) for r in results))
    check("no log line holds the sentinel", not any(SENTINEL in t for t in texts))
    check("the results hold only the keys of the documented shape",
          all(set(r) == {"day", "outcome", "label", "failed_endpoints", "written", "counter", "counter_unwritable", "given_up"} for r in results))

    # ══════════════════════════════════════════════════════════════════════════
    section("P2c-2a.10 the real PersonalApi on a fake session")
    class _Resp:
        def __init__(self, status, text=""):
            self.status_code, self.text = status, text

    class _Session:
        """A scripted requests.Session: the token exchange is always answered; a GET is answered per endpoint (status, JSON text)."""
        def __init__(self, answers):
            self.answers, self.gets, self.closed = answers, [], 0

        def post(self, url, headers=None, timeout=None):
            return _Resp(200, "hdr1.pay1-SENTINEL-TOKEN-DO-NOT-LEAK.sig1\n")

        def get(self, url, params=None, headers=None, timeout=None):
            for name in pd.DAY_ENDPOINTS:
                if papi.ENDPOINTS[name]["path"].split("{")[0] in url:
                    self.gets.append(name)
                    status, body = self.answers.get(name, (204, ""))
                    return _Resp(status, body)
            raise AssertionError("a call to an endpoint the day does not use")

        def close(self):
            self.closed += 1

    class _Clock:
        t = 1000.0

        def __call__(self):
            return self.t

        def sleep(self, seconds):
            self.t += seconds

    def _real(answers):
        garmin_redact.clear_secrets()
        clock = _Clock()
        session = _Session(answers)
        api = papi.PersonalApi(key=KEY, session=session, clock=clock, sleep=clock.sleep)
        api.connect()
        return api, session

    texts_ok = {n: (200, json.dumps(v)) for n, v in _rich().items()}
    _fresh()
    api, session = _real(texts_ok)
    r = _day(api)
    check("a real PersonalApi: 8 calls in the order of DAY_ENDPOINTS, the day is stored", session.gets == list(pd.DAY_ENDPOINTS) and (r["outcome"], r["written"]) == ("stored", "written"))
    check("the stored source is what the fake session said", pw.load_source(DAY)[1]["responses"] == _rich())
    _fresh()
    api, session = _real({**texts_ok, "body_battery": (500, "x")})
    r = _day(api)
    check("HTTP 500 on one endpoint is a failed endpoint (PersonalRequestError), the day is stored without it",
          r["failed_endpoints"] == ["body_battery"] and r["outcome"] == "stored" and len(session.gets) == 8)
    _fresh()
    api, session = _real({**texts_ok, "spo2_day": (200, "not json")})
    check("an answer that is not JSON is a failed endpoint too", _day(api)["failed_endpoints"] == ["spo2_day"])
    _fresh()
    api, session = _real({**texts_ok, "activities_search": (200, json.dumps([{"i": k} for k in range(100)]))})
    check("a cut-off activity list (exactly the limit) is a failed endpoint (PersonalTruncatedError)", _day(api)["failed_endpoints"] == ["activities_search"])
    _fresh()
    api, session = _real({**texts_ok, "hrv_day": (429, "")})
    e = _catch(lambda: _day(api))
    check("HTTP 429: PersonalRateLimited leaves process_day, no later call, nothing written, and the access module is latched",
          isinstance(e, papi.PersonalRateLimited) and session.gets == ["sleep_day", "heartrate_day", "hrv_day"] and pw.list_days() == [] and not counter_file.exists()
          and isinstance(_catch(lambda: api.fetch_day("sleep_day", date(2026, 12, 1))), papi.PersonalRateLimited))
    _fresh()
    api, session = _real({n: (204, "") for n in pd.DAY_ENDPOINTS})
    r = _day(api)
    check("HTTP 204 everywhere (no content) is a clear empty answer, counted", (r["outcome"], r["counter"]) == ("empty", 1))
    garmin_redact.clear_secrets()

    summary()
