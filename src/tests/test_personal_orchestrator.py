#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_personal_orchestrator.py — garmin_personal_orchestrator (the Personal API run, v1.7.9.3, block P2c-2b-2)

Run from the project folder:
    python tests/test_personal_orchestrator.py

run_personal() chooses the days, connects, loops over the days, marks the stored days in the quality log and
returns a result with an exit code. No network, no real key, no real keyring: PersonalApi is replaced (as a module
attribute) by a scripted stand-in that raises the real exception classes of the access module. Everything runs in an
isolated temp folder with synthetic days relative to today; the values are chosen so that a mutant that swaps or
drops a rule cannot pass by chance. Shared setup lives in gla_testenv.py.
"""

import json
import logging
import shutil
import sys
import threading
import types
from datetime import date, timedelta
from unittest.mock import patch

from gla_testenv import cfg, _isolated_log_env, _cfg_values, _put_log, _qdays  # sets up the environment; must precede garmin_* imports
from support import check, section, summary


class _NoRealKeyring:
    """Stands in for keyring: any use means a test reached the real credential manager."""
    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        raise AssertionError(f"the real keyring was used ({name})")


sys.modules["keyring"] = _NoRealKeyring()

import garmin_personal_api as papi  # noqa: E402
import garmin_personal_day as pd  # noqa: E402
import garmin_personal_orchestrator as orch  # noqa: E402
import garmin_personal_writer as pw  # noqa: E402
import garmin_quality as quality  # noqa: E402

TODAY = date.today()
SENTINEL = "SENTINEL-VALUE-DO-NOT-LEAK-7d41"
SECRET_TEXT = "SECRET-EXCEPTION-TEXT-9c2e"
ENDPOINTS = list(pd.DAY_ENDPOINTS)


def D(age):
    """The ISO day `age` days before today (a negative age is a day in the future)."""
    return (TODAY - timedelta(days=age)).isoformat()


# ══════════════════════════════════════════════════════════════════════════════
#  Synthetic answers and stand-ins
# ══════════════════════════════════════════════════════════════════════════════

def _rich(day, hr=3):
    """Answers for all 8 endpoints (heart rate values: label "high"); one value carries the sentinel."""
    return {
        "sleep_day": {"sleepTimeSeconds": 27000},
        "heartrate_day": {"heartRateValues": [[1000 + i, 60 + i] for i in range(hr)]},
        "hrv_day": {"hrvSummary": {"lastNightAvg": 41, "tag": SENTINEL}},
        "spo2_day": {"averageSpO2": 95},
        "dailysummaries_v2": {"data": [{"calendarDate": day, "movement": {"steps": {"value": 4321}}}]},
        "body_battery": [{"charged": 33}],
        "activities_search": [{"activityId": 7}],
        "maxmet_daily": [{"vo2": 51}],
    }


def _request_error():
    return papi.PersonalRequestError("The Personal API answered with HTTP 500", 500)


def _spec(day, entry):
    """The answers of one day from a short word, a dict or ("exc", exception)."""
    if entry == "rich":
        return _rich(day)
    if entry == "fail_all":
        return {n: _request_error() for n in ENDPOINTS}
    if entry == "fail_7":
        return {n: (None if n == "sleep_day" else _request_error()) for n in ENDPOINTS}
    return entry if isinstance(entry, dict) else {}


class FakeApi:
    def __init__(self, box, max_calls, connect_exc, close_exc):
        self.box, self.max_calls, self.connect_exc, self.close_exc = box, max_calls, connect_exc, close_exc
        self.closed = 0

    def connect(self):
        self.box.events.append("connect")
        if self.connect_exc is not None:
            raise self.connect_exc

    def fetch_day(self, name, day):
        iso = day.isoformat()
        self.box.calls.append((name, iso))
        entry = self.box.script.get(iso)
        if isinstance(entry, tuple) and entry[0] == "exc":
            raise entry[1]
        item = _spec(iso, entry).get(name)
        if isinstance(item, BaseException):
            raise item
        return (204, None) if item is None else (200, item)

    def close(self):
        self.closed += 1
        if self.close_exc is not None:
            raise self.close_exc


class _Cap(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


def _capture(fn):
    """(result, joined log text of every logger) of fn(). Logging is off in the suite; on for the call only."""
    cap = _Cap()
    root = logging.getLogger()
    old_level, disabled = root.level, logging.root.manager.disable
    logging.disable(logging.NOTSET)
    root.setLevel(logging.DEBUG)
    root.addHandler(cap)
    try:
        result = fn()
    finally:
        root.removeHandler(cap)
        root.setLevel(old_level)
        logging.disable(disabled)
    return result, "\n".join(cap.lines)


def _run(script=None, stop_event=None, connect_exc=None, ctor_exc=None, close_exc=None):
    """(result, log text, box) of one run_personal() with the stand-in for PersonalApi."""
    box = types.SimpleNamespace(script=script or {}, apis=[], calls=[], events=[])

    def factory(max_calls=None):
        if ctor_exc is not None:
            box.events.append("ctor")
            raise ctor_exc
        api = FakeApi(box, max_calls, connect_exc, close_exc)
        box.apis.append(api)
        return api

    with patch.object(papi, "PersonalApi", factory):
        result, text = _capture(lambda: orch.run_personal(stop_event))
    return result, text, box


def _days_called(box):
    return sorted({c[1] for c in box.calls})


def _order(box):
    seen = []
    for _name, iso in box.calls:
        if iso not in seen:
            seen.append(iso)
    return seen


def _catch(fn):
    try:
        fn()
    except BaseException as e:  # noqa: BLE001
        return e
    return None


def rng(from_age, to_age=1, budget=30, **extra):
    """GARMIN_SYNC_MODE range from `from_age` days back to `to_age` days back, a day limit, no explicit dates."""
    return _cfg_values(SYNC_MODE="range", SYNC_FROM=D(from_age), SYNC_TO=D(to_age), MAX_DAYS_PER_SESSION=budget,
                       SYNC_DATES=[], **extra)


def _qlog(*days, first_day=None):
    _put_log({"first_day": first_day, "devices": [],
              "days": [{"date": d, "quality": "high", "source": "api", "write": True} for d in days]})


def _strip(entry):
    return {k: v for k, v in entry.items() if k not in ("personal", "last_checked")}


with _isolated_log_env("personal_orch") as base, _cfg_values(
        PERSONAL_DIR=base / "personal", PERSONAL_RAW_DIR=base / "personal" / "raw",
        PERSONAL_SOURCE_DIR=base / "personal" / "source"):

    def _fresh():
        for p in (cfg.PERSONAL_DIR, cfg.RAW_DIR, cfg.SUMMARY_DIR, cfg.BULK_DIR, cfg.LOG_BACKUP_DIR, cfg.AUTORESTORE_DIR):
            shutil.rmtree(p, ignore_errors=True)         # also the backups of the quality log: the loader restores a damaged log from one
        for legacy in cfg.RAW_DIR.parent.glob("garmin_*.json"):
            legacy.unlink()                              # the legacy folder is the one above raw/
        if cfg.QUALITY_LOG_FILE.exists():
            cfg.QUALITY_LOG_FILE.unlink()

    def _store(day):
        return pw.write_day(day, {"x": [1, 2, 3]}, {"date": day, "user_summary": {"totalSteps": 7}}, fetched_at="2026-12-04T08:00:00")

    # ══════════════════════════════════════════════════════════════════════════
    section("P2c-2b-2.1 names, constants and the shape of the result")
    check("exit codes 0 normal, 1 start, 2 stop, 3 abort", (orch.EXIT_OK, orch.EXIT_START, orch.EXIT_STOP, orch.EXIT_ABORT) == (0, 1, 2, 3))
    check("three days in a row end the run", orch.OUTAGE_ABORT_DAYS == 3)
    check("the call budget: 8 per day + 5, one more per 1000 days",
          [orch._call_budget(n) for n in (0, 1, 30, 999, 1000, 2500)] == [5, 13, 245, 7997, 8006, 20007])
    _fresh()
    with rng(2):
        result, text, box = _run({D(1): "rich", D(2): "rich"})
    check("the result has exactly the documented keys",
          set(result) == {"exit_code", "stop_reason", "message", "selected", "waiting", "given_up_before", "processed", "stored", "empty",
                          "endpoint_failed", "write_failed", "errors", "given_up_now", "counter_unwritable", "stored_incomplete",
                          "marks", "marks_saved", "had_errors", "had_incomplete"})

    # ══════════════════════════════════════════════════════════════════════════
    section("P2c-2b-2.2 a normal run: order, counts, store, counters, marks")
    _fresh()
    _qlog(D(1), D(3), D(9))
    before = _qdays()
    script = {D(1): "rich", D(2): "rich", D(3): {}, D(4): dict(_rich(D(4)), hrv_day=_request_error())}
    with rng(4):
        result, text, box = _run(script)
    check("the days are fetched newest first, 8 endpoints each", _order(box) == [D(1), D(2), D(3), D(4)] and len(box.calls) == 32)
    check("one connection, connected once, closed once", len(box.apis) == 1 and box.events == ["connect"] and box.apis[0].closed == 1)
    check("the call budget handed to PersonalApi is 8 x 4 + 5", box.apis[0].max_calls == 37)
    check("counts: 3 stored, 1 empty, nothing else, 4 processed, 4 selected, none waiting",
          (result["stored"], result["empty"], result["endpoint_failed"], result["write_failed"], result["errors"]) == (3, 1, 0, 0, 0)
          and result["processed"] == 4 and result["selected"] == 4 and result["waiting"] == 0 and result["given_up_before"] == 0)
    check("exit 0, no stop reason, the message is the summary line",
          result["exit_code"] == 0 and result["stop_reason"] is None and result["message"].startswith("Personal run done: 3 stored, 1 empty"))
    check("one stored day lacked an endpoint: incomplete, but no error", result["stored_incomplete"] == 1 and result["had_incomplete"] is True
          and result["had_errors"] is False)
    check("the store holds the three stored days, not the empty one", pw.list_days() == sorted([D(1), D(2), D(4)]))
    check("the empty day has a counter of 1, the stored days none", pw.load_empty_answers() == {D(3): {"empty_answers": 1}})
    after = _qdays()
    check("only the stored day with an entry is marked: D1 has the mark of today", after[D(1)].get("personal") == {"fetched": TODAY.isoformat()}
          and after[D(1)]["last_checked"] == TODAY.isoformat())
    check("the empty day with an entry is not marked", "personal" not in after[D(3)])
    check("no entry was created for a pure Personal day, no other entry changed",
          set(after) == set(before) and all(_strip(after[d]) == _strip(before[d]) for d in before))
    check("marks: 1 marked, the 2 stored days without an entry counted, saved",
          result["marks"] == {"marked": 1, "no_entry": 2, "skipped": 0} and result["marks_saved"] is True)
    check("the quality-log lock is free after the run", quality.QUALITY_LOCK.acquire(False) and (quality.QUALITY_LOCK.release() or True))
    check("the sentinel value of a day is in no log line and not in the result", SENTINEL not in text and SENTINEL not in json.dumps(result))

    # ══════════════════════════════════════════════════════════════════════════
    section("P2c-2b-2.3 the day limit, the days that wait, and the call budget")
    _fresh()
    with rng(6, budget=2):
        result, text, box = _run()
    check("a limit of 2: the two newest days, 4 wait for a later run", _order(box) == [D(1), D(2)] and result["selected"] == 2 and result["waiting"] == 4)
    check("the call budget follows the days of this run: 8 x 2 + 5", box.apis[0].max_calls == 21)
    _fresh()
    with rng(3, budget=1):
        result, text, box = _run()
    check("a limit of 1: only the newest day, the other 2 wait", _order(box) == [D(1)] and result["selected"] == 1 and result["waiting"] == 2)
    _fresh()
    with rng(8, to_age=3, budget=2):
        result, text, box = _run()
    check("the days that wait are counted inside the date range too (the end of the range counts): D3 and D4 now, D5 to D8 later",
          _order(box) == [D(3), D(4)] and result["selected"] == 2 and result["waiting"] == 4)
    _fresh()
    with rng(6, budget=0):
        result, text, box = _run()
    check("a limit of 0 means every day: 6 days, none waiting, 8 x 6 + 5", len(_days_called(box)) == 6 and result["waiting"] == 0
          and box.apis[0].max_calls == 53)

    # ══════════════════════════════════════════════════════════════════════════
    section("P2c-2b-2.4 empty answers are counted, the day is given up, the run then has nothing to do")
    _fresh()
    with rng(1):
        result, text, box = _run()
        check("run 1: empty, counter 1, not given up yet", result["empty"] == 1 and result["given_up_now"] == 0
              and pw.load_empty_answers() == {D(1): {"empty_answers": 1}})
        result, text, box = _run()
        check("run 2: counter 2 = the limit, given up in this run", result["given_up_now"] == 1 and pw.load_empty_answers() == {D(1): {"empty_answers": 2}}
              and "given up" in text)
        result, text, box = _run()
    check("run 3: nothing to fetch, exit 0, no connection at all, one day counted as given up",
          result["selected"] == 0 and result["exit_code"] == 0 and result["message"] == "Nothing to fetch" and result["given_up_before"] == 1
          and box.apis == [] and box.events == [])

    # ══════════════════════════════════════════════════════════════════════════
    section("P2c-2b-2.5 nothing to do: all days stored")
    _fresh()
    for age in (1, 2, 3):
        _store(D(age))
    with rng(3):
        result, text, box = _run()
    check("every day is in the store: nothing to fetch, exit 0, no PersonalApi", result["message"] == "Nothing to fetch" and result["exit_code"] == 0
          and result["stop_reason"] is None and box.apis == [] and box.events == [] and result["marks"] is None and result["marks_saved"] is None)

    # ══════════════════════════════════════════════════════════════════════════
    section("P2c-2b-2.6 the configuration is checked before any call (exit 1)")
    cases = [
        ("a negative day limit", dict(MAX_DAYS_PER_SESSION=-1), None, "must be 0 (unlimited) or a positive number"),
        ("GARMIN_SYNC_DATES set", dict(SYNC_DATES=[TODAY - timedelta(days=2)]), None, "GARMIN_SYNC_DATES is not supported"),
        ("an unknown GARMIN_SYNC_MODE", dict(SYNC_MODE="weekly"), None, "GARMIN_SYNC_MODE must be recent, range or auto"),
        ("a stop_event without is_set", {}, object(), "stop_event must be None or have an is_set()"),
        ("a stop_event with a non-callable is_set", {}, types.SimpleNamespace(is_set=True), "stop_event must be None or have an is_set()"),
    ]
    for name, over, ev, text_part in cases:
        _fresh()
        with rng(3), _cfg_values(**over):
            result, text, box = _run(stop_event=ev)
        check(f"{name}: exit 1, reason config, fixed message, no PersonalApi built",
              result["exit_code"] == 1 and result["stop_reason"] == "config" and text_part in result["message"] and box.apis == [] and box.events == []
              and result["processed"] == 0 and pw.list_days() == [])
    _fresh()
    with _cfg_values(SYNC_MODE="range", SYNC_FROM="not-a-date", SYNC_TO=D(1), MAX_DAYS_PER_SESSION=30, SYNC_DATES=[]):
        result, text, box = _run()
    check("a range that is no date: exit 1, the message of the configuration error (it names the settings only)",
          result["exit_code"] == 1 and result["message"].startswith("The Personal run could not be prepared (") and "not-a-date" in result["message"]
          and box.apis == [])
    _fresh()
    with _cfg_values(SYNC_MODE="auto", SYNC_AUTO_FALLBACK="garbage-text-77", MAX_DAYS_PER_SESSION=30, SYNC_DATES=[]):
        result, text, box = _run()
    check("an unusable fallback date: exit 1 with the exception type only, the value is not in the message of the run "
          "(the quality module logs its own first_day line, a setting and no secret)",
          result["exit_code"] == 1 and "(ValueError)" in result["message"] and "garbage-text-77" not in result["message"]
          and not [ln for ln in text.split("\n") if "garbage-text-77" in ln and "Personal run" in ln] and box.apis == [])
    _fresh()
    with _cfg_values(SYNC_MODE="range", SYNC_FROM="1900-01-01", SYNC_TO=D(1), MAX_DAYS_PER_SESSION=30, SYNC_DATES=[]):
        result, text, box = _run()
    check("a range beyond the span limit of select_days: exit 1 with its own fixed text", result["exit_code"] == 1
          and "select_days: the span from start to end is longer than" in result["message"] and box.apis == [])
    _fresh()
    with rng(3):
        class _BadDir:
            def glob(self, pattern):
                raise OSError(SECRET_TEXT)
        with patch.object(orch.cfg, "RAW_DIR", _BadDir()):
            result, text, box = _run()
        check("an OSError while listing the raw days: exit 1, the type only, the text of the error is not logged",
              result["exit_code"] == 1 and "(OSError)" in result["message"] and SECRET_TEXT not in text and SECRET_TEXT not in result["message"]
              and box.apis == [])
        with patch.object(orch.writer, "list_days", side_effect=RuntimeError(SECRET_TEXT)):
            result, text, box = _run()
        check("an error of the store listing: exit 1 as well, run_personal does not raise",
              result["exit_code"] == 1 and "(RuntimeError)" in result["message"] and SECRET_TEXT not in text and box.apis == [])
    _fresh()
    with rng(1, to_age=3):
        result, text, box = _run()
    check("a range whose start is after its end: exit 0 with a message that names the cause, no connection",
          result["exit_code"] == 0 and result["stop_reason"] is None and "date range is empty" in result["message"] and box.apis == []
          and "date range is empty" in text)

    # ══════════════════════════════════════════════════════════════════════════
    section("P2c-2b-2.7 the date range and the first day")
    _fresh()
    with rng(0, to_age=0):
        result, text, box = _run()
    check("a range that is only today: empty (today is never fetched), exit 0, the message names the cause, no connection",
          result["exit_code"] == 0 and "date range is empty" in result["message"] and box.apis == [])
    _fresh()
    with rng(3, to_age=-5):
        result, text, box = _run()
    check("an end in the future is cut back: today is never fetched", _days_called(box) == sorted([D(1), D(2), D(3)]) and D(0) not in _days_called(box))
    _fresh()
    with rng(5, to_age=3):
        result, text, box = _run()
    check("an end in the past is kept (the end of the range reaches select_days)", _days_called(box) == sorted([D(3), D(4), D(5)]))
    _fresh()
    with _cfg_values(SYNC_MODE="recent", SYNC_DAYS=3, MAX_DAYS_PER_SESSION=30, SYNC_DATES=[]):
        result, text, box = _run()
    check("mode recent: the last 3 days up to yesterday", _days_called(box) == sorted([D(1), D(2), D(3)]))
    _fresh()
    _qlog(first_day=D(4))
    with _cfg_values(SYNC_MODE="auto", SYNC_AUTO_FALLBACK=None, MAX_DAYS_PER_SESSION=30, SYNC_DATES=[]):
        result, text, box = _run()
    check("mode auto with a first_day in the quality log: from there to yesterday", _days_called(box) == sorted([D(1), D(2), D(3), D(4)]))
    check("the first day is not written by this run: the quality log still has first_day D4 and no entries",
          json.loads(cfg.QUALITY_LOG_FILE.read_text(encoding="utf-8"))["first_day"] == D(4) and _qdays() == {})
    _fresh()
    _put_log({"first_day": None, "devices": [{"id": 1, "name": "watch", "first_used": D(4)}], "days": []})
    with _cfg_values(SYNC_MODE="auto", SYNC_AUTO_FALLBACK=None, MAX_DAYS_PER_SESSION=30, SYNC_DATES=[]):
        result, text, box = _run()
    check("mode auto without a first_day, a device in the log: the day it was first used is the start (worked out here, not saved)",
          _days_called(box) == sorted([D(1), D(2), D(3), D(4)]) and json.loads(cfg.QUALITY_LOG_FILE.read_text(encoding="utf-8"))["first_day"] is None)
    _fresh()
    _qlog(D(5), D(2))
    with _cfg_values(SYNC_MODE="auto", SYNC_AUTO_FALLBACK=None, MAX_DAYS_PER_SESSION=30, SYNC_DATES=[]):
        result, text, box = _run()
    check("mode auto without a first_day or a device: the oldest day of the quality log is the start",
          _days_called(box) == sorted(D(i) for i in range(1, 6)))
    _fresh()
    with _cfg_values(SYNC_MODE="auto", SYNC_AUTO_FALLBACK=D(2), MAX_DAYS_PER_SESSION=30, SYNC_DATES=[]):
        result, text, box = _run()
    check("mode auto without a first_day: the fallback date is the start", _days_called(box) == sorted([D(1), D(2)]))
    check("the first day worked out here is not saved: no quality log was written", not cfg.QUALITY_LOG_FILE.exists())
    _fresh()
    with _cfg_values(SYNC_MODE="auto", SYNC_AUTO_FALLBACK=None, MAX_DAYS_PER_SESSION=30, SYNC_DATES=[]):
        result, text, box = _run()
    check("mode auto without any first day: 90 days back, the newest 30 for this run, 60 waiting",
          _days_called(box) == sorted(D(i) for i in range(1, 31)) and result["waiting"] == 60)

    # ══════════════════════════════════════════════════════════════════════════
    section("P2c-2b-2.8 which days count as present: the store, raw/, the bulk store, the bulk aggregates")
    _fresh()
    _store(D(2))
    cfg.RAW_DIR.mkdir(parents=True, exist_ok=True)
    cfg.BULK_RAW_DIR.mkdir(parents=True, exist_ok=True)
    cfg.BULK_AGG_DIR.mkdir(parents=True, exist_ok=True)
    for age in (3, 60, 100, 135, 140):
        (cfg.RAW_DIR / f"garmin_raw_{D(age)}.json").write_text("{}", encoding="utf-8")
    for age in (5, 138):
        (cfg.BULK_RAW_DIR / f"{cfg.BULK_FILE_PREFIX}{D(age)}.json").write_text("{}", encoding="utf-8")
    (cfg.BULK_AGG_DIR / f"{cfg.BULK_AGG_FILE_PREFIX}{D(137)}.json").write_text("{}", encoding="utf-8")
    # what the bulk import leaves for the aggregate day, and the other places get_local_dates would count (audit P2a-c, F1)
    cfg.SUMMARY_DIR.mkdir(parents=True, exist_ok=True)
    for age in (137, 136):
        (cfg.SUMMARY_DIR / f"garmin_{D(age)}.json").write_text("{}", encoding="utf-8")
    (cfg.RAW_DIR.parent / f"garmin_{D(139)}.json").write_text("{}", encoding="utf-8")
    (cfg.RAW_DIR / f"garmin_raw_{D(141).replace('-', '')}.json").write_text("{}", encoding="utf-8")
    (cfg.RAW_DIR / "garmin_raw_not-a-day.json").write_text("{}", encoding="utf-8")
    with rng(141, budget=150):
        result, text, box = _run()
    called = set(_days_called(box))
    check("a day of the own store is not fetched", D(2) not in called)
    check("a raw day inside the window is fetched again, one outside it is left alone", D(3) in called and D(140) not in called)
    check("the window is the 130 days of the configuration: raw days at 60 and 100 days are fetched, one at 135 days is left alone",
          cfg.PERSONAL_WINDOW_DAYS == 130 and D(60) in called and D(100) in called and D(135) not in called)
    check("a bulk day inside the window is fetched again, one outside it is left alone", D(5) in called and D(138) not in called)
    check("a day that only the bulk aggregates hold counts as without a source: fetched at any age", D(137) in called)
    check("the summary/ the bulk import makes for that aggregate day does not make it a source: still fetched",
          (cfg.SUMMARY_DIR / f"garmin_{D(137)}.json").exists() and D(137) in called)
    check("a day with only a summary/ file, and a day with only a legacy file in the folder above raw/, are no source: fetched at any age",
          D(136) in called and D(139) in called)
    check("a raw file whose date part is not exactly an ISO day (compact date, no date) is no raw day: the old day is fetched",
          D(141) in called)
    check("raw_days: only the files with a raw name and an exact ISO day, as ISO texts",
          orch._raw_days() == {D(age) for age in (3, 60, 100, 135, 140)})
    check("every other day of the range is fetched: 141 days minus the own day and the three days of raw/bulk outside the window "
          "(with a day limit that is not reached: nothing waits)",
          len(called) == 141 - 1 - 2 - 1 and result["selected"] == 137 and result["waiting"] == 0)

    # ══════════════════════════════════════════════════════════════════════════
    section("P2c-2b-2.9 a stop of the access module ends the run (exit 2)")
    for exc, reason in ((papi.PersonalKeyError("The Personal API key is not usable"), "key"),
                        (papi.PersonalRateLimited("Garmin answered HTTP 429", 429), "rate_limit"),
                        (papi.PersonalAuthError("Garmin rejected the token", 401), "auth"),
                        (papi.PersonalBudgetExhausted("The call budget is used up"), "budget"),
                        (papi.PersonalStopError("another stop"), "stop")):
        _fresh()
        with rng(3):
            result, text, box = _run(connect_exc=exc)
        check(f"{type(exc).__name__} at connect: exit 2, reason {reason}, its fixed text as the message, the connection is closed, no day fetched",
              result["exit_code"] == 2 and result["stop_reason"] == reason and result["message"] == str(exc) and box.calls == []
              and len(box.apis) == 1 and box.apis[0].closed == 1 and result["processed"] == 0)
    _fresh()
    with rng(3):
        result, text, box = _run(ctor_exc=papi.PersonalKeyError("No Personal API key is stored"))
    check("a missing key (the constructor of PersonalApi): exit 2, reason key, nothing to close, nothing fetched",
          result["exit_code"] == 2 and result["stop_reason"] == "key" and result["message"] == "No Personal API key is stored"
          and box.apis == [] and box.calls == [] and "Closing the connection failed" not in text)
    _fresh()
    _qlog(D(1), D(2))
    limited = {"sleep_day": papi.PersonalRateLimited("Garmin answered HTTP 429", 429)}
    with rng(5):
        result, text, box = _run({D(1): "rich", D(2): "rich", D(3): limited})
    check("a stop in the middle: the days before it stay stored, the stopped day is not stored and not counted, no later day is called",
          pw.list_days() == sorted([D(1), D(2)]) and pw.load_empty_answers() == {} and D(4) not in _days_called(box)
          and [c for c in box.calls if c[1] == D(3)] == [("sleep_day", D(3))])
    check("exit 2, reason rate_limit, 2 days processed and stored", result["exit_code"] == 2 and result["stop_reason"] == "rate_limit"
          and result["processed"] == 2 and result["stored"] == 2)
    check("the days stored before the stop are marked, and the connection is closed", result["marks"] == {"marked": 2, "no_entry": 0, "skipped": 0}
          and result["marks_saved"] is True and box.apis[0].closed == 1
          and all(_qdays()[d].get("personal") == {"fetched": TODAY.isoformat()} for d in (D(1), D(2))))
    _fresh()
    with rng(3):
        result, text, box = _run(connect_exc=_request_error())
    check("a failure to connect that is no stop (a request error of the token exchange): exit 3, reason connect, its fixed text",
          result["exit_code"] == 3 and result["stop_reason"] == "connect" and "HTTP 500" in result["message"] and box.calls == [] and box.apis[0].closed == 1)
    _fresh()
    with rng(3):
        result, text, box = _run(connect_exc=RuntimeError(SECRET_TEXT))
    check("any other failure to connect: exit 3, the exception type only, never its text",
          result["exit_code"] == 3 and result["stop_reason"] == "connect" and "(RuntimeError)" in result["message"]
          and SECRET_TEXT not in result["message"] and SECRET_TEXT not in text)

    # ══════════════════════════════════════════════════════════════════════════
    section("P2c-2b-2.10 an outage or a series of errors ends the run (exit 3), anything else starts the count again")
    _fresh()
    with rng(6):
        result, text, box = _run({D(1): "fail_all", D(2): "fail_all", D(3): "fail_all"})
    check("three days in a row with all 8 endpoints failed: exit 3, reason outage, the fourth day is never called",
          result["exit_code"] == 3 and result["stop_reason"] == "outage" and _days_called(box) == sorted([D(1), D(2), D(3)])
          and result["endpoint_failed"] == 3 and pw.list_days() == [] and pw.load_empty_answers() == {})
    check("the message is fixed, the run is incomplete but has no error", result["message"] == "Aborted: 3 days in a row without a usable answer (all endpoints failed)"
          and result["had_incomplete"] is True and result["had_errors"] is False and box.apis[0].closed == 1)
    _fresh()
    with rng(6):
        result, text, box = _run({D(1): "fail_all", D(2): "fail_all", D(3): "rich", D(4): "fail_all", D(5): "fail_all", D(6): "rich"})
    check("a good day between two failed pairs starts the count again: no abort, all 6 days processed",
          result["exit_code"] == 0 and result["processed"] == 6 and result["endpoint_failed"] == 4 and result["stored"] == 2)
    _fresh()
    with rng(6):
        result, text, box = _run({D(1): "fail_all", D(2): "fail_all", D(3): {}, D(4): "fail_all", D(5): "fail_all", D(6): "fail_all"})
    check("an empty day (a usable answer) also starts the count again; three more in a row then end the run",
          result["exit_code"] == 3 and result["empty"] == 1 and result["endpoint_failed"] == 5 and _days_called(box) == sorted(D(i) for i in range(1, 7)))
    _fresh()
    with rng(6):
        result, text, box = _run({D(i): "fail_7" for i in range(1, 7)})
    check("7 of 8 endpoints failing never ends the run (only 8 of 8 counts): all 6 days processed, exit 0",
          result["exit_code"] == 0 and result["processed"] == 6 and result["endpoint_failed"] == 6)
    _fresh()
    boom = ("exc", RuntimeError(SECRET_TEXT))
    with rng(6):
        result, text, box = _run({D(1): boom, D(2): boom, D(3): boom})
    check("three days in a row with an error: exit 3, reason errors, the type is logged, the text of the exception is not",
          result["exit_code"] == 3 and result["stop_reason"] == "errors" and result["errors"] == 3 and "RuntimeError" in text and SECRET_TEXT not in text
          and SECRET_TEXT not in json.dumps(result) and result["message"] == "Aborted: 3 days in a row ended with an error" and result["had_errors"] is True)
    _fresh()
    with rng(6):
        result, text, box = _run({D(1): "fail_all", D(2): "fail_all", D(3): boom})
    check("outage, outage, error: the third day decides the reason (errors)", result["exit_code"] == 3 and result["stop_reason"] == "errors")
    _fresh()
    with rng(6):
        result, text, box = _run({D(1): boom, D(2): "fail_all", D(3): "fail_all"})
    check("error, outage, outage: the reason is outage", result["exit_code"] == 3 and result["stop_reason"] == "outage")
    _fresh()
    with rng(6):
        result, text, box = _run({D(1): boom, D(2): boom, D(3): "rich", D(4): boom, D(5): boom, D(6): "rich"})
    check("errors broken up by good days do not end the run: 4 errors, 2 stored, exit 0, had_errors",
          result["exit_code"] == 0 and result["errors"] == 4 and result["stored"] == 2 and result["had_errors"] is True)
    _fresh()
    with rng(3):
        result, text, box = _run({D(1): "rich", D(2): ("exc", papi.PersonalApiError("A non-stop error of the access module")), D(3): "rich"})
    check("an error of the access module that is no stop (not connected, a bad argument) is a day error, not exit 2: the run goes on",
          result["exit_code"] == 0 and result["stop_reason"] is None and result["errors"] == 1 and result["stored"] == 2)
    _fresh()
    with rng(3):
        result, text, box = _run({D(1): "rich", D(2): boom, D(3): "rich"})
    check("an unexpected exception on one day is counted and the run goes on with the next day",
          result["exit_code"] == 0 and result["errors"] == 1 and result["stored"] == 2 and result["processed"] == 2
          and pw.list_days() == sorted([D(1), D(3)]) and "Error on " + D(2) + ": RuntimeError" in text)

    # ══════════════════════════════════════════════════════════════════════════
    section("P2c-2b-2.11 a stop by the user")

    class _Ev:
        def __init__(self, set_at):
            self.n, self.set_at = 0, set_at

        def is_set(self):
            self.n += 1
            return self.n >= self.set_at

    _fresh()
    _qlog(D(1))
    with rng(4):
        result, text, box = _run({D(i): "rich" for i in range(1, 5)}, stop_event=_Ev(2))
    check("the event is checked before every day: set before the second day, one day stored, exit 0, reason user",
          result["exit_code"] == 0 and result["stop_reason"] == "user" and result["message"] == "Stopped by the user" and result["processed"] == 1
          and result["stored"] == 1 and _days_called(box) == [D(1)])
    check("the day stored before the stop is marked and the connection is closed", result["marks"] == {"marked": 1, "no_entry": 0, "skipped": 0}
          and box.apis[0].closed == 1)
    _fresh()
    ev = threading.Event()
    ev.set()
    with rng(3):
        result, text, box = _run(stop_event=ev)
    check("an event that is set before the first day: connected, no day fetched, exit 0, reason user, closed",
          result["exit_code"] == 0 and result["stop_reason"] == "user" and box.calls == [] and box.events == ["connect"] and box.apis[0].closed == 1)
    _fresh()
    with rng(3):
        result, text, box = _run(stop_event=threading.Event())
    check("an event that is not set: a normal run", result["exit_code"] == 0 and result["stop_reason"] is None and result["processed"] == 3)

    # ══════════════════════════════════════════════════════════════════════════
    section("P2c-2b-2.12 the marks: one load, one save, under the lock, never over a damaged or empty log")
    _fresh()
    _qlog(D(1), D(2), D(3))
    seen = {"load": [], "save": [], "n_save": 0}
    real_load, real_save = quality._load_quality_log, quality._save_quality_log

    def spy_load():
        seen["load"].append(quality.QUALITY_LOCK.locked())
        return real_load()

    def spy_save(data, skip_backup=False):
        seen["save"].append(quality.QUALITY_LOCK.locked())
        seen["n_save"] += 1
        return real_save(data, skip_backup=skip_backup)

    with rng(3), patch.object(quality, "_load_quality_log", spy_load), patch.object(quality, "_save_quality_log", spy_save):
        result, text, box = _run({D(i): "rich" for i in range(1, 4)})
    check("3 stored days: the log is saved exactly once", seen["n_save"] == 1 and result["marks"]["marked"] == 3)
    check("every load (the first day, the marks) and the save happen while the lock is held", seen["load"] == [True, True] and seen["save"] == [True])
    _fresh()
    _qlog(D(1))
    with rng(2), patch.object(quality, "_save_quality_log", return_value=False):
        result, text, box = _run({D(1): "rich", D(2): "rich"})
    check("a save that returns False: marks_saved False, had_errors, the run is still exit 0 and the days stay stored",
          result["marks_saved"] is False and result["had_errors"] is True and result["exit_code"] == 0 and pw.list_days() == sorted([D(1), D(2)])
          and "could not be saved" in text)
    for exc in (OSError(SECRET_TEXT), RuntimeError(SECRET_TEXT)):
        _fresh()
        _qlog(D(1))
        with rng(2), patch.object(quality, "_save_quality_log", side_effect=exc):
            result, text, box = _run({D(1): "rich"})
        check(f"a save that raises {type(exc).__name__}: caught, marks_saved False, had_errors, the text of the error is not logged",
              result["marks_saved"] is False and result["had_errors"] is True and result["exit_code"] == 0 and SECRET_TEXT not in text
              and f"({type(exc).__name__})" in text)
    _fresh()
    calls_to_load = {"n": 0}

    def load_that_fails_late():
        calls_to_load["n"] += 1
        if calls_to_load["n"] >= 2:
            raise RuntimeError(SECRET_TEXT)
        return real_load()

    with rng(2), patch.object(quality, "_load_quality_log", load_that_fails_late):
        result, text, box = _run({D(1): "rich"})
    check("a load of the marks that raises: caught, marks_saved False, the lock is free again afterwards",
          result["marks_saved"] is False and result["had_errors"] is True and pw.list_days() == [D(1)] and quality.QUALITY_LOCK.acquire(False)
          and (quality.QUALITY_LOCK.release() or True))
    _fresh()
    with rng(2):
        result, text, box = _run({D(1): "rich", D(2): "rich"})
    check("no quality log and no entry for the days: nothing is marked and no log file is created",
          result["marks"] == {"marked": 0, "no_entry": 2, "skipped": 0} and result["marks_saved"] is True and not cfg.QUALITY_LOG_FILE.exists())
    _fresh()
    cfg.QUALITY_LOG_FILE.write_bytes(b"{ this is not json \xff\xfe")
    damaged = cfg.QUALITY_LOG_FILE.read_bytes()
    with rng(2):
        result, text, box = _run({D(1): "rich", D(2): "rich"})
    check("a damaged quality log (no backup to restore from) is not written over by the run: the bytes are the same after it, the days are stored",
          cfg.QUALITY_LOG_FILE.exists() and cfg.QUALITY_LOG_FILE.read_bytes() == damaged and pw.list_days() == sorted([D(1), D(2)])
          and result["marks"]["marked"] == 0)
    _fresh()
    _qlog(D(1))
    interrupted = [None]

    def _interrupted_run():
        box = types.SimpleNamespace(script={D(1): "rich", D(2): ("exc", KeyboardInterrupt())}, apis=[], calls=[], events=[])

        def factory(max_calls=None):
            api = FakeApi(box, max_calls, None, None)
            box.apis.append(api)
            return api

        with patch.object(papi, "PersonalApi", factory), rng(3):
            interrupted[0] = box
            return _catch(lambda: orch.run_personal())

    exc = _interrupted_run()
    check("a KeyboardInterrupt leaves run_personal (it is no Exception)", isinstance(exc, KeyboardInterrupt))
    check("but the connection is closed and the stored day is marked first",
          interrupted[0].apis[0].closed == 1 and pw.list_days() == [D(1)] and _qdays()[D(1)].get("personal") == {"fetched": TODAY.isoformat()}
          and quality.QUALITY_LOCK.acquire(False) and (quality.QUALITY_LOCK.release() or True))
    _fresh()
    _qlog(D(1))
    with rng(2):
        result, text, box = _run({D(1): "rich"}, close_exc=RuntimeError(SECRET_TEXT))
    check("a close() that raises does not stop the marks or the result, its text is not logged",
          result["exit_code"] == 0 and result["marks"]["marked"] == 1 and result["marks_saved"] is True and SECRET_TEXT not in text
          and "Closing the connection failed (RuntimeError)" in text)

    # ══════════════════════════════════════════════════════════════════════════
    section("P2c-2b-2.13 what a run says: no value, no key, fixed texts")
    _fresh()
    _qlog(D(1))
    with rng(4):
        result, text, box = _run({D(1): "rich", D(2): boom, D(3): {}, D(4): dict(_rich(D(4)), hrv_day=_request_error())})
    everything = text + json.dumps(result)
    check("neither the sentinel value of a day nor the text of an exception is in a log line or in the result",
          SENTINEL not in everything and SECRET_TEXT not in everything)
    check("a log line names the day and the counts: the summary line is logged", "Personal run done:" in text and f"[2/4] {D(2)}" in text)
    check("the result carries the summary line as the message of a normal run", result["message"].startswith("Personal run done:"))
    check("had_errors for an error, had_incomplete for a day with a failed endpoint", result["had_errors"] is True and result["had_incomplete"] is True)

    # ══════════════════════════════════════════════════════════════════════════
    section("P2c-2b-2.14 counters that cannot be written, a day the store refuses")
    _fresh()
    with rng(2), patch.object(orch.day_mod.writer, "record_empty_answer", return_value=None):
        result, text, box = _run()
    check("a counter that could not be written is counted and makes had_errors", result["counter_unwritable"] == 2 and result["had_errors"] is True
          and result["exit_code"] == 0)
    _fresh()
    with rng(2), patch.object(orch.day_mod.writer, "write_day", return_value="failed"):
        result, text, box = _run({D(1): "rich", D(2): "rich"})
    check("a day the store refuses is counted as write_failed, not stored, not marked, had_errors", result["write_failed"] == 2 and result["stored"] == 0
          and result["had_errors"] is True and result["marks"] is None and result["exit_code"] == 0)

summary()
