#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_personal_orchestrator.py — garmin_personal_orchestrator (the Personal API run, v1.7.9.3, block P2c-2b-2)

Run from the project folder:
    python tests/test_personal_orchestrator.py

run_personal() chooses the days, connects, loops over the days, makes the finish step (summary/, quality-log entries and marks) and
returns a result with an exit code. No network, no real key, no real keyring: PersonalApi is replaced (as a module
attribute) by a scripted stand-in that raises the real exception classes of the access module. Everything runs in an
isolated temp folder with synthetic days relative to today; the values are chosen so that a mutant that swaps or
drops a rule cannot pass by chance. Shared setup lives in gla_testenv.py.
"""

import contextlib
import json
import logging
import shutil
import sys
import threading
import types
import zipfile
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
import garmin_personal_lock as plock  # noqa: E402
import garmin_personal_orchestrator as orch  # noqa: E402
import garmin_personal_writer as pw  # noqa: E402
import garmin_quality as quality  # noqa: E402
import garmin_silo_check as silo_check  # noqa: E402
import garmin_silo_repair as silo_repair  # noqa: E402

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


def _run(script=None, stop_event=None, connect_exc=None, ctor_exc=None, close_exc=None, spy_backup=True):
    """(result, log text, box) of one run_personal() with the stand-in for PersonalApi. The backup step (P4a-2b) is replaced by
    a stand-in that answers ok, so that the other checks do not depend on it; box.backups holds the stop checks it was called with.
    spy_backup=False: the caller patches orch.bkp.backup_all itself or lets the real backup run."""
    box = types.SimpleNamespace(script=script or {}, apis=[], calls=[], events=[], backups=[])

    def factory(max_calls=None):
        if ctor_exc is not None:
            box.events.append("ctor")
            raise ctor_exc
        api = FakeApi(box, max_calls, connect_exc, close_exc)
        box.apis.append(api)
        return api

    def backup_stand_in(should_stop=None):
        box.backups.append(should_stop)
        return {"ok": True, "stopped": False}

    with patch.object(papi, "PersonalApi", factory), \
         (patch.object(orch.bkp, "backup_all", backup_stand_in) if spy_backup else contextlib.nullcontext()):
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
    check("call_budget is the public name of the same formula (P6f-1: the Force-Refetch uses it)",
          [orch.call_budget(n) for n in (0, 1, 30, 999, 1000, 2500)] == [orch._call_budget(n) for n in (0, 1, 30, 999, 1000, 2500)]
          and callable(orch.call_budget))
    _fresh()
    with rng(2):
        result, text, box = _run({D(1): "rich", D(2): "rich"})
    check("the result has exactly the documented keys",
          set(result) == {"exit_code", "stop_reason", "message", "selected", "waiting", "given_up_before", "processed", "stored", "empty",
                          "endpoint_failed", "write_failed", "errors", "given_up_now", "counter_unwritable", "stored_incomplete",
                          "finish", "finish_saved", "had_errors", "had_incomplete", "backup"})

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
    check("a pure Personal day gets an entry of its own (D2, D4: source personal, write False, high, marked); no other entry changed",
          set(after) == set(before) | {D(2), D(4)}
          and all(after[d]["source"] == "personal" and after[d]["write"] is False and after[d]["quality"] == "high"
                  and after[d].get("personal") == {"fetched": TODAY.isoformat()} for d in (D(2), D(4)))
          and all(_strip(after[d]) == _strip(before[d]) for d in before))
    check("finish: 3 summaries, 2 entries made, 3 days marked, none failed, saved",
          result["finish"] == {"summaries": 3, "entries": 2, "existing": 0, "marked": 3, "caught_up": 0, "no_entry": 0, "failed_days": 0, "skipped": 0}
          and result["finish_saved"] is True)
    check("summary/ holds the three stored days (D1, D2, D4)", sorted(p.name for p in cfg.SUMMARY_DIR.glob("*.json"))
          == sorted(f"garmin_{d}.json" for d in (D(1), D(2), D(4))))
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
          and result["stop_reason"] is None and box.apis == [] and box.events == [])
    check("the finish step still runs on this path: the 3 days of the store get summary, entry and mark (no log existed: it is made)",
          result["finish"] == {"summaries": 3, "entries": 3, "existing": 0, "marked": 3, "caught_up": 0, "no_entry": 0, "failed_days": 0, "skipped": 0}
          and result["finish_saved"] is True and result["had_errors"] is False and sorted(_qdays()) == sorted(D(a) for a in (1, 2, 3)))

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
        with patch.object(orch.fin.os, "listdir", side_effect=OSError(SECRET_TEXT)):
            result, text, box = _run()
        check("an OSError while listing the raw days: exit 1, the type only, the text of the error is not logged",
              result["exit_code"] == 1 and "(OSError)" in result["message"] and SECRET_TEXT not in text and SECRET_TEXT not in result["message"]
              and box.apis == [] and result["finish"] is None and result["finish_saved"] is None)
        shutil.rmtree(cfg.RAW_DIR, ignore_errors=True)
        cfg.RAW_DIR.parent.mkdir(parents=True, exist_ok=True)
        cfg.RAW_DIR.write_text("a file where the folder should be", encoding="utf-8")
        result, text, box = _run()
        check("raw/ is a file, not a folder (the listing that Path.glob would read as 'no day'): exit 1 with the type only, nothing fetched",
              result["exit_code"] == 1 and "(NotADirectoryError)" in result["message"] and box.apis == [])
        cfg.RAW_DIR.unlink()
        with patch.object(orch, "_own_days", side_effect=RuntimeError(SECRET_TEXT)):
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
          orch.fin.day_files(cfg.RAW_DIR, cfg.RAW_FILE_PREFIX) == {D(age) for age in (3, 60, 100, 135, 140)})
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
    check("the days stored before the stop are marked, and the connection is closed", result["finish"]["marked"] == 2 and result["finish"]["entries"] == 0
          and result["finish_saved"] is True and box.apis[0].closed == 1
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
    check("the day stored before the stop is marked and the connection is closed", result["finish"]["marked"] == 1 and result["finish"]["entries"] == 0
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
    check("3 stored days: the log is saved exactly once", seen["n_save"] == 1 and result["finish"]["marked"] == 3)
    check("every load (the first day, the finish step) and the save happen while the lock is held", seen["load"] == [True, True] and seen["save"] == [True])
    _fresh()
    _qlog(D(1))
    with rng(2), patch.object(quality, "_save_quality_log", return_value=False):
        result, text, box = _run({D(1): "rich", D(2): "rich"})
    check("a save that returns False: finish_saved False, had_errors, the run is still exit 0 and the days stay stored",
          result["finish_saved"] is False and result["had_errors"] is True and result["exit_code"] == 0 and pw.list_days() == sorted([D(1), D(2)])
          and "could not be saved" in text)
    for exc in (OSError(SECRET_TEXT), RuntimeError(SECRET_TEXT)):
        _fresh()
        _qlog(D(1))
        with rng(2), patch.object(quality, "_save_quality_log", side_effect=exc):
            result, text, box = _run({D(1): "rich"})
        check(f"a save that raises {type(exc).__name__}: caught, finish_saved False, had_errors, the text of the error is not logged",
              result["finish_saved"] is False and result["had_errors"] is True and result["exit_code"] == 0 and SECRET_TEXT not in text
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
    check("a load of the finish step that raises: caught, finish_saved False, the lock is free again afterwards",
          result["finish_saved"] is False and result["had_errors"] is True and pw.list_days() == [D(1)] and quality.QUALITY_LOCK.acquire(False)
          and (quality.QUALITY_LOCK.release() or True))
    _fresh()
    with rng(2):
        result, text, box = _run({D(1): "rich", D(2): "rich"})
    check("no quality log (a new archive): the log is made, with an entry of its own for each of the two Personal days, marked and saved",
          result["finish"]["entries"] == 2 and result["finish"]["marked"] == 2 and result["finish_saved"] is True
          and cfg.QUALITY_LOG_FILE.exists() and sorted(_qdays()) == sorted([D(1), D(2)])
          and all(e["source"] == "personal" for e in _qdays().values()))
    _fresh()
    cfg.QUALITY_LOG_FILE.write_bytes(b"{ this is not json \xff\xfe")
    damaged = cfg.QUALITY_LOG_FILE.read_bytes()
    with rng(2):
        result, text, box = _run({D(1): "rich", D(2): "rich"})
    check("a damaged quality log (no backup to restore from) is not written over by the run: the bytes are the same after it, the days are stored",
          cfg.QUALITY_LOG_FILE.exists() and cfg.QUALITY_LOG_FILE.read_bytes() == damaged and pw.list_days() == sorted([D(1), D(2)])
          and result["finish"] is None and result["finish_saved"] is False and result["had_errors"] is True
          and sorted(p.name for p in cfg.SUMMARY_DIR.glob("*")) == [] and "not usable" in text)
    _fresh()
    _qlog(D(1))
    interrupted = [None]

    def _interrupted_run():
        box = types.SimpleNamespace(script={D(1): "rich", D(2): ("exc", KeyboardInterrupt())}, apis=[], calls=[], events=[])

        def factory(max_calls=None):
            api = FakeApi(box, max_calls, None, None)
            box.apis.append(api)
            return api

        with patch.object(papi, "PersonalApi", factory), rng(3), \
             patch.object(orch.bkp, "backup_all", lambda should_stop=None: {"ok": True, "stopped": False}):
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
          result["exit_code"] == 0 and result["finish"]["marked"] == 1 and result["finish_saved"] is True and SECRET_TEXT not in text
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
          and result["had_errors"] is True and result["finish"] is None and result["finish_saved"] is None and result["exit_code"] == 0)

    # ══════════════════════════════════════════════════════════════════════════
    section("P3c-2c.1 a pure Personal day, end to end: store, summary, entry, mark, silo check, silo repair")
    _fresh()
    with rng(2):
        result, text, box = _run({D(1): "rich", D(2): "rich"})
    sums = {d: cfg.SUMMARY_DIR / f"garmin_{d}.json" for d in (D(1), D(2))}
    check("the two days are in the store and have a summary/ file with the values of the Personal day",
          pw.list_days() == sorted([D(1), D(2)]) and all(p.exists() for p in sums.values())
          and json.loads(sums[D(1)].read_text(encoding="utf-8")).get("date") == D(1))
    log_now = _qdays()
    check("each has an entry of its own (source personal, write False, high) and the mark of today",
          sorted(log_now) == sorted([D(1), D(2)])
          and all(e["source"] == "personal" and e["write"] is False and e["quality"] == "high" and e["personal"] == {"fetched": TODAY.isoformat()}
                  for e in log_now.values()))
    check("exit 0, no error, finish saved", result["exit_code"] == 0 and result["had_errors"] is False and result["finish_saved"] is True)
    findings = silo_check.check_silos()
    check("the silo check finds nothing for these days (no orphan summary #5, no raw without entry #1, no raw without summary #7)",
          all(isinstance(findings.get(k), list) for k in ("raw_without_quality", "summary_without_raw", "raw_without_summary"))
          and not ({date.fromisoformat(D(1)), date.fromisoformat(D(2))} & (set(findings["raw_without_quality"])
                   | set(findings["summary_without_raw"]) | set(findings["raw_without_summary"]))))
    before_files = {p.name: p.read_bytes() for p in cfg.SUMMARY_DIR.glob("*.json")}
    silo_repair.repair_silos(findings)
    check("the silo repair deletes nothing: the summary/ files and the entries are as they were",
          {p.name: p.read_bytes() for p in cfg.SUMMARY_DIR.glob("*.json")} == before_files and sorted(_qdays()) == sorted([D(1), D(2)]))

    # ══════════════════════════════════════════════════════════════════════════
    section("P3c-2c.2 mode auto: the entries of the Personal days do not move the first day")
    _fresh()
    auto = dict(SYNC_MODE="auto", SYNC_AUTO_FALLBACK=None, SYNC_DATES=[])
    with _cfg_values(MAX_DAYS_PER_SESSION=5, **auto):
        result, text, box = _run({D(i): "rich" for i in range(1, 11)})
    check("run 1 (no first day, no device: the default span of 90 days, 5 days a run): the 5 newest days D1..D5",
          _days_called(box) == sorted(D(i) for i in range(1, 6)) and sorted(_qdays()) == sorted(D(i) for i in range(1, 6)))
    with _cfg_values(MAX_DAYS_PER_SESSION=5, **auto):
        result, text, box = _run({D(i): "rich" for i in range(1, 11)})
    check("run 2: the next 5 days D6..D10 are fetched (the oldest entry, D5, is not taken as the first day)",
          _days_called(box) == sorted(D(i) for i in range(6, 11)))
    check("the first day is calculated only in memory: the log has no first_day", json.loads(cfg.QUALITY_LOG_FILE.read_text(encoding="utf-8"))["first_day"] is None)
    _fresh()
    _put_log({"first_day": None, "devices": [], "days": [
        {"date": D(3), "quality": "high", "source": "personal", "write": False},
        {"date": D(5), "quality": "high", "source": "api", "write": True},
        {"date": D(2), "quality": "high", "source": "personal", "write": False}]})
    raw_log = cfg.QUALITY_LOG_FILE.read_bytes()
    with _cfg_values(SYNC_AUTO_FALLBACK=None):
        check("_first_day: the oldest day of an entry that is not Personal (D5), not the Personal D3", orch._first_day() == D(5))
    _put_log({"first_day": None, "devices": [], "days": [{"date": D(3), "quality": "high", "source": "personal", "write": False}]})
    with _cfg_values(SYNC_AUTO_FALLBACK=None):
        check("_first_day: a log with nothing but Personal entries has no first day", orch._first_day() is None)
    for other in ("bulk", "legacy"):
        _put_log({"first_day": None, "devices": [], "days": [
            {"date": D(3), "quality": "high", "source": "personal", "write": False},
            {"date": D(7), "quality": "high", "source": other, "write": False},
            {"date": D(5), "quality": "high", "source": "api", "write": True}]})
        with _cfg_values(SYNC_AUTO_FALLBACK=None):
            check(f"_first_day: only the entries of source personal are left out: an older entry of source {other} (D7) is the first day",
                  orch._first_day() == D(7))
    _put_log({"first_day": D(9), "devices": [], "days": [{"date": D(3), "quality": "high", "source": "personal", "write": False}]})
    check("_first_day: a first_day that is set is kept", orch._first_day() == D(9))
    _put_log({"first_day": None, "devices": [], "days": [{"date": D(3), "quality": "high", "source": "personal", "write": False}]})
    in_memory = cfg.QUALITY_LOG_FILE.read_bytes()
    with _cfg_values(SYNC_AUTO_FALLBACK=None):
        orch._first_day()
    check("_first_day does not change the log file", cfg.QUALITY_LOG_FILE.read_bytes() == in_memory)

    # ══════════════════════════════════════════════════════════════════════════
    section("P3c-2c.3 the finish step on every end of a run (except a start error)")
    _fresh()
    _store(D(9))
    _qlog(D(9))
    with rng(1, to_age=3):
        result, text, box = _run()
    check("an empty date range (exit 0): the day of an earlier run gets its summary, nothing fetched; its missing mark is made good by the catch-up (P4d-1), the log is saved",
          result["exit_code"] == 0 and "date range is empty" in result["message"] and box.apis == []
          and result["finish"]["summaries"] == 1 and result["finish"]["marked"] == 0 and result["finish"]["caught_up"] == 1
          and result["finish_saved"] is True and (cfg.SUMMARY_DIR / f"garmin_{D(9)}.json").exists()
          and _qdays()[D(9)].get("personal") == {"fetched": TODAY.isoformat()} and "1 made good" in text)
    _fresh()
    _put_log({"first_day": None, "devices": [], "days": []})
    _store(D(9))
    with rng(1, to_age=3):
        result, text, box = _run()
    check("an empty date range with a log that is not usable: had_errors is set on this path too, the message names the range",
          result["exit_code"] == 0 and result["finish_saved"] is False and result["had_errors"] is True and "date range is empty" in result["message"])
    _fresh()
    _store(D(9))
    with rng(3):
        result, text, box = _run(connect_exc=papi.PersonalKeyError("The Personal API key is not usable"))
    check("a stop at connect (exit 2): the finish step runs after the connection is closed and finishes the day of the earlier run",
          result["exit_code"] == 2 and result["stop_reason"] == "key" and box.apis[0].closed == 1
          and result["finish"]["entries"] == 1 and result["finish_saved"] is True and D(9) in _qdays())
    _fresh()
    _store(D(9))
    with rng(3):
        result, text, box = _run({D(1): "fail_all", D(2): "fail_all", D(3): "fail_all"})
    check("an abort after three days (exit 3): the finish step runs as well",
          result["exit_code"] == 3 and result["stop_reason"] == "outage" and result["finish"]["entries"] == 1 and D(9) in _qdays())
    _fresh()
    cfg.LOG_DIR.mkdir(parents=True, exist_ok=True)
    (cfg.LOG_DIR / "failed_days.json").write_text(json.dumps({"failed": [{"date": D(8), "quality": "low"}]}), encoding="utf-8")
    assert not cfg.QUALITY_LOG_FILE.exists()
    with rng(1):
        result, text, box = _run({D(1): "rich"})
    check("an old archive that only has failed_days.json (the first load of the run migrates it and makes quality_log.json): the log is usable, "
          "the Personal day gets its entry next to the migrated one, the old file is gone",
          result["finish_saved"] is True and result["finish"]["entries"] == 1 and result["had_errors"] is False
          and sorted(_qdays()) == sorted([D(1), D(8)]) and not (cfg.LOG_DIR / "failed_days.json").exists())
    _fresh()
    _store(D(1))
    with _cfg_values(MAX_DAYS_PER_SESSION=-1):
        result, text, box = _run()
    check("a start error (exit 1): the finish step does not run: no summary, no log, nothing in the result",
          result["exit_code"] == 1 and result["finish"] is None and result["finish_saved"] is None and result["had_errors"] is False
          and not list(cfg.SUMMARY_DIR.glob("*")) and not cfg.QUALITY_LOG_FILE.exists())
    _fresh()
    order = []
    real_apply = orch.fin.apply_personal

    def spy_apply(qdata, stored_days, own_days):
        order.append((box_ref[0].apis[0].closed, quality.QUALITY_LOCK.locked(), list(stored_days)))
        return real_apply(qdata, stored_days, own_days)

    box_ref = [None]
    box0 = types.SimpleNamespace(script={D(1): "rich"}, apis=[], calls=[], events=[])
    box_ref[0] = box0

    def factory0(max_calls=None):
        api = FakeApi(box0, max_calls, None, None)
        box0.apis.append(api)
        return api

    with rng(1), patch.object(papi, "PersonalApi", factory0), patch.object(orch.fin, "apply_personal", spy_apply), \
         patch.object(orch.bkp, "backup_all", lambda should_stop=None: {"ok": True, "stopped": False}):
        orch.run_personal()
    check("apply_personal is called once, with the connection already closed, under the lock, with the stored day",
          order == [(1, True, [D(1)])])

    # ══════════════════════════════════════════════════════════════════════════
    section("P3c-2c.4 what is already there stays; a day of an earlier run is made good")
    _fresh()
    _store(D(1))
    _qlog(D(1))
    cfg.SUMMARY_DIR.mkdir(parents=True, exist_ok=True)
    keep = cfg.SUMMARY_DIR / f"garmin_{D(1)}.json"
    keep.write_bytes(b'{"date": "' + D(1).encode() + b'", "last_copy": 1}')
    kept = keep.read_bytes()
    with rng(1):
        result, text, box = _run()
    check("a summary/ file that exists is not made again (it may be the last copy of values); the entry stays, only its missing mark is made good (catch-up) and saved",
          keep.read_bytes() == kept and result["finish"]["summaries"] == 0 and result["finish"]["marked"] == 0 and result["finish"]["entries"] == 0
          and result["finish"]["caught_up"] == 1 and result["finish_saved"] is True)
    _fresh()
    _store(D(1))
    _qlog(D(1))
    cfg.SUMMARY_DIR.mkdir(parents=True, exist_ok=True)
    (cfg.SUMMARY_DIR / f"garmin_{D(1)}.json").write_text("{}", encoding="utf-8")
    _put_log({"first_day": None, "devices": [], "days": [{"date": D(1), "quality": "high", "source": "api", "write": True,
                                                         "personal": {"fetched": "2020-02-02"}, "last_checked": "2020-02-02"}]})
    saves = []
    with rng(1), patch.object(quality, "_save_quality_log", side_effect=lambda *a, **k: saves.append(1)):
        result, text, box = _run()
    check("nothing to make (summary, entry and mark are there, no day stored now): the quality log is not saved at all", saves == [] and result["finish_saved"] is None)
    _fresh()
    _store(D(1))
    _qlog(D(1))
    cfg.SUMMARY_DIR.mkdir(parents=True, exist_ok=True)
    (cfg.SUMMARY_DIR / f"garmin_{D(1)}.json").write_text("{}", encoding="utf-8")
    saves = []
    with rng(1), patch.object(quality, "_save_quality_log", side_effect=lambda *a, **k: saves.append(1)):
        result, text, box = _run()
    check("the same without the mark: the mark is made good and the quality log is saved once",
          saves == [1] and result["finish_saved"] is True and result["finish"]["caught_up"] == 1)
    _fresh()
    _qlog(D(1))
    _store(D(1))
    before = _qdays()
    with rng(1):
        result, text, box = _run()
    check("a day that has an entry already (here of the API): no second entry, the entry is unchanged but for the mark (the catch-up marks the day of an earlier run)",
          set(_qdays()) == set(before) and _strip(_qdays()[D(1)]) == _strip(before[D(1)])
          and _qdays()[D(1)].get("personal") == {"fetched": TODAY.isoformat()}
          and result["finish"]["summaries"] == 1 and result["finish"]["entries"] == 0 and result["finish"]["caught_up"] == 1)
    _fresh()
    _store(D(4))
    _store(D(5))
    with rng(3):
        result, text, box = _run({D(1): "rich"})
    check("two days stored by earlier runs (D4, D5) and one stored now (D1): all three finished in this run",
          result["finish"]["summaries"] == 3 and result["finish"]["entries"] == 3 and sorted(_qdays()) == sorted([D(1), D(4), D(5)]))

    # ══════════════════════════════════════════════════════════════════════════
    section("P3c-2c.5 a log that is not usable: nothing is made, the days wait for the next run")
    _fresh()
    _put_log({"first_day": None, "devices": [], "days": []})
    empty_bytes = cfg.QUALITY_LOG_FILE.read_bytes()
    with rng(2):
        result, text, box = _run({D(1): "rich", D(2): "rich"})
    check("a log file that reads as empty: not written over, no summary, no entry, exit 0, loud, had_errors, the days stay stored",
          cfg.QUALITY_LOG_FILE.read_bytes() == empty_bytes and not list(cfg.SUMMARY_DIR.glob("*")) and result["finish"] is None
          and result["finish_saved"] is False and result["had_errors"] is True and result["exit_code"] == 0
          and pw.list_days() == sorted([D(1), D(2)]) and "not usable" in text)
    _put_log({"first_day": None, "devices": [], "days": [{"date": D(8), "quality": "high", "source": "api", "write": True}]})
    with rng(2):
        result, text, box = _run()
    check("the next run with a log that is usable makes good what was left: both days get summary, entry and mark",
          result["finish"]["summaries"] == 2 and result["finish"]["entries"] == 2 and result["finish"]["marked"] == 2
          and result["had_errors"] is False and sorted(_qdays()) == sorted([D(1), D(2), D(8)]))
    _fresh()
    cfg.LOG_BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(cfg.LOG_BACKUP_DIR / "quality_log_2026-11.zip", "w") as zf:
        zf.writestr("quality_log.json", json.dumps({"first_day": None, "devices": [], "days": [
            {"date": D(8), "quality": "high", "source": "api", "write": True}]}))
    cfg.QUALITY_LOG_FILE.write_bytes(b"{ damaged again")
    damaged_again = cfg.QUALITY_LOG_FILE.read_bytes()
    with rng(2):
        result, text, box = _run({D(1): "rich", D(2): "rich"})
    check("a log restored from a backup (it has days, but the loader says 'log unreadable'): still closed, the file is not written over",
          cfg.QUALITY_LOG_FILE.read_bytes() == damaged_again and result["finish"] is None and result["finish_saved"] is False
          and result["had_errors"] is True and not list(cfg.SUMMARY_DIR.glob("*")))

    # ══════════════════════════════════════════════════════════════════════════
    section("P3c-2c.6 a step that fails: caught, nothing saved, the lock is free, no text of the error in the log")
    for exc in (OSError(SECRET_TEXT), TypeError(SECRET_TEXT), RuntimeError(SECRET_TEXT)):
        _fresh()
        _qlog(D(8))
        was = cfg.QUALITY_LOG_FILE.read_bytes()
        with rng(1), patch.object(orch.fin, "apply_personal", side_effect=exc):
            result, text, box = _run({D(1): "rich"})
        check(f"apply_personal raises {type(exc).__name__}: caught, finish_saved False, had_errors, log file unchanged, lock free, type only in the log",
              result["exit_code"] == 0 and result["finish_saved"] is False and result["finish"] is None and result["had_errors"] is True
              and cfg.QUALITY_LOG_FILE.read_bytes() == was and quality.QUALITY_LOCK.acquire(False) and (quality.QUALITY_LOCK.release() or True)
              and SECRET_TEXT not in text and f"({type(exc).__name__})" in text and pw.list_days() == [D(1)])
    _fresh()
    _qlog(D(8))
    was = cfg.QUALITY_LOG_FILE.read_bytes()
    with rng(1), patch.object(orch.fin, "apply_personal", side_effect=KeyboardInterrupt()):
        exc = _catch(lambda: _run({D(1): "rich"}))
    check("a KeyboardInterrupt inside the finish step is no Exception: it leaves run_personal, the lock is free, the log file is as it was",
          isinstance(exc, KeyboardInterrupt) and quality.QUALITY_LOCK.acquire(False) and (quality.QUALITY_LOCK.release() or True)
          and cfg.QUALITY_LOG_FILE.read_bytes() == was and pw.list_days() == [D(1)])
    _fresh()
    _qlog(D(8))
    calls_to_list = {"n": 0}
    real_list = orch._own_days

    def list_that_fails_late():
        calls_to_list["n"] += 1
        if calls_to_list["n"] >= 2:
            raise RuntimeError(SECRET_TEXT)
        return real_list()

    with rng(1), patch.object(orch, "_own_days", list_that_fails_late):
        result, text, box = _run({D(1): "rich"})
    check("the listing of the store fails in the finish step: caught, finish_saved False, had_errors, exit 0",
          result["exit_code"] == 0 and result["finish_saved"] is False and result["had_errors"] is True and SECRET_TEXT not in text)
    _fresh()
    _qlog(D(8))
    with rng(2), patch.object(orch.fin.writer, "rebuild_summary", return_value=False):
        result, text, box = _run({D(1): "rich", D(2): "rich"})
    check("a day whose summary cannot be made: no entry, no mark, counted as failed, had_errors; the days stay stored for the next run",
          result["finish"]["failed_days"] == 2 and result["finish"]["entries"] == 0 and result["finish"]["marked"] == 0
          and result["had_errors"] is True and result["finish_saved"] is None and sorted(_qdays()) == [D(8)] and pw.list_days() == sorted([D(1), D(2)]))

    # ══════════════════════════════════════════════════════════════════════════
    section("P3c-4 a store folder that cannot be listed is never read as 'no day' (audit P3c, F1)")
    _fresh()
    cfg.PERSONAL_RAW_DIR.parent.mkdir(parents=True, exist_ok=True)
    cfg.PERSONAL_RAW_DIR.write_text("a file where the folder should be", encoding="utf-8")
    check("personal/raw is a file: the store's own list_days() reads it as 'no day' (the reason it is not used by the run)",
          pw.list_days() == [])
    err = _catch(orch._own_days)
    check("_own_days raises the OSError of the listing (NotADirectoryError), it does not answer []", isinstance(err, NotADirectoryError))
    with rng(2):
        result, text, box = _run({D(1): "rich"})
    check("personal/raw is a file, a run: a start error (exit 1) with the type only, nothing fetched, the finish step did not run",
          result["exit_code"] == 1 and "(NotADirectoryError)" in result["message"] and box.apis == [] and result["finish"] is None
          and result["finish_saved"] is None and str(cfg.PERSONAL_RAW_DIR) not in text)
    _fresh()
    _qlog(D(1))
    was = cfg.QUALITY_LOG_FILE.read_bytes()
    cfg.PERSONAL_RAW_DIR.parent.mkdir(parents=True, exist_ok=True)
    cfg.PERSONAL_RAW_DIR.write_text("a file where the folder should be", encoding="utf-8")
    for stored in ([], [D(1)]):
        result = orch._new_result()
        _, text = _capture(lambda: orch._finish(result, stored))
        orch._flags(result)
        check(f"the finish step with personal/raw a file and {len(stored)} stored day(s): finish_saved False, had_errors, the type only in the log",
              result["finish_saved"] is False and result["finish"] is None and result["had_errors"] is True
              and "The finish step failed (NotADirectoryError)" in text and str(cfg.PERSONAL_RAW_DIR) not in text)
        check("... the quality log is the same bytes, no summary/ file was made, the lock is free",
              cfg.QUALITY_LOG_FILE.read_bytes() == was and sorted(p.name for p in cfg.SUMMARY_DIR.glob("*")) == []
              and quality.QUALITY_LOCK.acquire(False) and (quality.QUALITY_LOCK.release() or True))
    _fresh()
    check("no personal/ folder at all (a new archive): no day, no error", orch._own_days() == [])
    result = orch._new_result()
    _, text = _capture(lambda: orch._finish(result, []))
    orch._flags(result)
    check("... the finish step has nothing to do: nothing loaded, no log made, finish_saved None, no error",
          result["finish"] is None and result["finish_saved"] is None and result["had_errors"] is False and not cfg.QUALITY_LOG_FILE.exists())
    for age in (5, 2, 9, 3, 7, 4):
        _store(D(age))
    (cfg.PERSONAL_RAW_DIR / "readme.txt").write_text("x", encoding="utf-8")
    (cfg.PERSONAL_RAW_DIR / f"{cfg.PERSONAL_FILE_PREFIX}not-a-day.json").write_text("{}", encoding="utf-8")
    check("_own_days: the sorted ISO days of the day files, no other name", orch._own_days() == sorted(D(a) for a in (5, 2, 9, 3, 7, 4)))

    # ══════════════════════════════════════════════════════════════════════════
    section("P4a-2b the backup step: the last step of every run except a start error")
    _bk_dirs = {"PERSONAL_BACKUP_DIR": base / "backup_personal", "PERSONAL_RAW_BACKUP_DIR": base / "backup_personal" / "raw",
                "PERSONAL_SOURCE_BACKUP_DIR": base / "backup_personal" / "source"}
    _OKB = {"ok": True, "stopped": False}

    def _fresh_bk():
        _fresh()
        shutil.rmtree(base / "backup_personal", ignore_errors=True)

    def _bk_run(answer=None, exc=None, **kw):
        """_run with a backup_all stand-in that answers `answer` (or raises `exc`): (result, text, box, stop checks it got)."""
        got = []

        def stand_in(should_stop=None):
            got.append(should_stop)
            if exc is not None:
                raise exc
            return answer

        with patch.object(orch.bkp, "backup_all", stand_in):
            result, text, box = _run(spy_backup=False, **kw)
        return result, text, box, got

    class _EvThenRaise:
        """is_set() answers False for `ok_calls` calls, then raises (the loop asks once per day, the backup after it)."""
        def __init__(self, ok_calls):
            self.n, self.ok_calls = 0, ok_calls

        def is_set(self):
            self.n += 1
            if self.n > self.ok_calls:
                raise RuntimeError(SECRET_TEXT)
            return False

    # every end of a run except a start error: the stand-in is called exactly once, the result carries its answer
    _fresh()
    with rng(2):
        result, text, box = _run({D(1): "rich", D(2): "rich"})
    check("a normal run: the backup step is called once, result['backup'] is {ok, stopped}", len(box.backups) == 1 and result["backup"] == _OKB)
    _fresh()
    _store(D(1))
    _store(D(2))
    with rng(2):
        result, text, box = _run()
    check("nothing to fetch (all days stored): exit 0, no connect, the backup step runs once",
          result["exit_code"] == 0 and result["message"] == "Nothing to fetch" and box.events == [] and len(box.backups) == 1 and result["backup"] == _OKB)
    _fresh()
    with rng(1, 3):
        result, text, box = _run()
    check("an empty date range: exit 0, the backup step runs once", result["exit_code"] == 0 and len(box.backups) == 1 and result["backup"] == _OKB)
    for label, kw, want_exit in (
            ("a failed connect (exit 3)", {"connect_exc": RuntimeError(SECRET_TEXT)}, 3),
            ("a stop error at connect (exit 2)", {"connect_exc": papi.PersonalRateLimited("Garmin answered HTTP 429", 429)}, 2),
            ("a missing key (exit 2, nothing to close)", {"ctor_exc": papi.PersonalKeyError("No Personal API key is stored")}, 2),
            ("a stop error in the middle (exit 2)", {"script": {D(1): "rich", D(2): {"sleep_day": papi.PersonalAuthError("Garmin rejected the token", 401)}}}, 2),
            ("the abort after three days (exit 3)", {"script": {D(i): "fail_all" for i in (1, 2, 3)}}, 3),
            ("a day with an exception (exit 0)", {"script": {D(1): ("exc", RuntimeError(SECRET_TEXT))}}, 0)):
        _fresh()
        with rng(3):
            result, text, box = _run(**kw)
        check(f"{label}: exit {want_exit} and the backup step runs once", result["exit_code"] == want_exit and len(box.backups) == 1 and result["backup"] == _OKB)
    ev = threading.Event()
    ev.set()
    _fresh()
    with rng(3):
        result, text, box = _run(stop_event=ev)
    check("a stop by the user (exit 0, reason user): the backup step runs once", result["stop_reason"] == "user" and len(box.backups) == 1)
    _fresh()
    _qlog(D(1))
    seen = []
    box_k = types.SimpleNamespace(script={D(1): "rich", D(2): ("exc", KeyboardInterrupt())}, apis=[], calls=[], events=[])

    def factory_k(max_calls=None):
        api = FakeApi(box_k, max_calls, None, None)
        box_k.apis.append(api)
        return api

    with rng(3), patch.object(papi, "PersonalApi", factory_k), \
         patch.object(orch.bkp, "backup_all", lambda should_stop=None: (seen.append(box_k.apis[0].closed), _OKB)[1]):
        exc = _catch(lambda: orch.run_personal())
    check("a KeyboardInterrupt in the loop: the backup step still runs once, after the connection is closed, and the interrupt leaves run_personal",
          isinstance(exc, KeyboardInterrupt) and seen == [1])

    # not after a start error
    for label, cfg_kw, ev_kw in (("a negative day limit", {"MAX_DAYS_PER_SESSION": -1}, {}),
                                 ("an unknown sync mode", {"SYNC_MODE": "bogus"}, {}),
                                 ("a stop_event without is_set", {}, {"stop_event": object()})):
        _fresh()
        with _cfg_values(**cfg_kw):
            result, text, box = _run(**ev_kw)
        check(f"{label}: exit 1, the backup step does not run, result['backup'] is None",
              result["exit_code"] == 1 and box.backups == [] and result["backup"] is None)

    # the order: connection closed, finish step, then the backup
    _fresh()
    order_log = []
    real_close, real_finish = orch._close, orch._finish
    with rng(2), \
         patch.object(orch, "_close", side_effect=lambda api: (order_log.append("close"), real_close(api))[1]), \
         patch.object(orch, "_finish", side_effect=lambda r, s: (order_log.append("finish"), real_finish(r, s))[1]), \
         patch.object(orch.bkp, "backup_all", side_effect=lambda should_stop=None: (order_log.append("backup"), _OKB)[1]):
        _run({D(1): "rich", D(2): "rich"}, spy_backup=False)
    check("order: close, finish, backup", order_log == ["close", "finish", "backup"])
    _fresh()
    _store(D(1))
    _store(D(2))
    order_log.clear()
    with rng(2), \
         patch.object(orch, "_finish", side_effect=lambda r, s: (order_log.append("finish"), real_finish(r, s))[1]), \
         patch.object(orch.bkp, "backup_all", side_effect=lambda should_stop=None: (order_log.append("backup"), _OKB)[1]):
        _run(spy_backup=False)
    check("order on the 'nothing to fetch' path: finish, backup", order_log == ["finish", "backup"])

    # the stop check handed to the backup
    _fresh()
    with rng(1):
        result, text, box, got = _bk_run(_OKB, script={D(1): "rich"})
    check("without a stop_event the backup gets should_stop None", got == [None])
    _fresh()
    ev = threading.Event()
    with rng(1):
        result, text, box, got = _bk_run(_OKB, script={D(1): "rich"}, stop_event=ev)
    check("with a stop_event the backup gets its is_set; it follows the event",
          len(got) == 1 and got[0] == ev.is_set and got[0]() is False and (ev.set() or True) and got[0]() is True)

    # the field: only {ok, stopped}, nothing else of the answer
    _fresh()
    answer = {"ok": True, "stopped": True, "raw": {"error": SECRET_TEXT}, "counter": {"copied": 1}}
    with rng(1):
        result, text, box, got = _bk_run(answer, script={D(1): "rich"})
    check("result['backup'] has exactly ok and stopped, nothing else of the answer (no counts, no error text)",
          result["backup"] == {"ok": True, "stopped": True} and SECRET_TEXT not in str(result) and SECRET_TEXT not in text
          and result["exit_code"] == 0 and "not everything could be backed up" not in text)

    # a backup that is not ok: one warning, a field, nothing else changes
    for label, answer in (("ok False", {"ok": False, "stopped": False, "raw": {"error": SECRET_TEXT}}), ("no ok key", {})):
        _fresh()
        _qlog(D(1))
        with rng(1):
            result, text, box, got = _bk_run(answer, script={D(1): "rich"})
        check(f"a backup that is not ok ({label}): one warning with a fixed text, result['backup'] = ok False",
              text.count("Personal backup: not everything could be backed up (see the lines above) — tried again at the next run") == 1
              and result["backup"] == {"ok": False, "stopped": False})
        check(f"... ({label}) exit code 0, had_errors False, the day is stored and finished, no error text in result or log",
              result["exit_code"] == 0 and result["had_errors"] is False and result["finish"]["marked"] == 1 and pw.list_days() == [D(1)]
              and SECRET_TEXT not in str(result) and SECRET_TEXT not in text)

    # a backup that raises: caught, the type only
    for label, exc, kind in (("an Exception", RuntimeError(SECRET_TEXT), "RuntimeError"), ("an answer that is no dict", None, "AttributeError")):
        _fresh()
        _qlog(D(1))
        with rng(1):
            result, text, box, got = _bk_run(None if exc is None else {}, exc=exc, script={D(1): "rich"})
        check(f"the backup step fails with {label}: one warning with the type only, result['backup'] = ok False, nothing raised",
              text.count(f"Personal backup failed ({kind})") == 1 and SECRET_TEXT not in text and result["backup"] == {"ok": False, "stopped": False}
              and result["exit_code"] == 0 and result["had_errors"] is False)
    _fresh()
    with rng(1):
        exc = _catch(lambda: _bk_run(exc=KeyboardInterrupt(), script={D(1): "rich"}))
    check("a KeyboardInterrupt inside the backup step is no Exception: it leaves run_personal", isinstance(exc, KeyboardInterrupt))

    # the two answers are taken independently; the types are bool; the level is a warning; no lock is held
    _fresh()
    with rng(1):
        result, text, box, got = _bk_run({"ok": False, "stopped": True}, script={D(1): "rich"})
    check("a backup that failed in one part and was then stopped (ok False, stopped True): both are kept as they are",
          result["backup"] == {"ok": False, "stopped": True} and text.count("Personal backup: not everything could be backed up") == 1)
    _fresh()
    with rng(1):
        result, text, box, got = _bk_run({"ok": 1, "stopped": 0}, script={D(1): "rich"})
    check("the field holds real booleans, whatever the answer holds", result["backup"]["ok"] is True and result["backup"]["stopped"] is False)
    for label, answer, exc, needle in (("not ok", {"ok": False}, None, "Personal backup: not everything could be backed up"),
                                       ("an Exception", None, RuntimeError(SECRET_TEXT), "Personal backup failed (RuntimeError)")):
        _fresh()
        with rng(1), patch.object(orch.log, "warning", wraps=orch.log.warning) as _w, patch.object(orch.log, "error") as _e, \
             patch.object(orch.log, "info") as _i:
            _bk_run(answer, exc=exc, script={D(1): "rich"})
        check(f"the message of a backup that is {label} is logged at warning level, not as error or info",
              sum(needle in str(c.args[0]) for c in _w.call_args_list) == 1
              and not any(needle in str(c.args[0]) for c in _e.call_args_list + _i.call_args_list))
    _fresh()
    held = []

    def _lock_probe(should_stop=None):
        held.append(quality.QUALITY_LOCK.locked())
        return _OKB

    with rng(1), patch.object(orch.bkp, "backup_all", _lock_probe):
        _run({D(1): "rich"}, spy_backup=False)
    check("the backup step does not hold the quality lock", held == [False])

    # the real backup in isolated folders
    _fresh_bk()
    with _cfg_values(**_bk_dirs), rng(3):
        result, text, box = _run({D(1): "rich", D(2): "rich", D(3): {}}, spy_backup=False)

    def _names(root):
        """The day files in a backup folder: the month folder of the current month and the ZIP of a past month, both."""
        out = {q.name for q in root.rglob("*.json")} if root.exists() else set()
        for q in (root.glob("*.zip") if root.exists() else []):
            with zipfile.ZipFile(q) as z:
                out |= set(z.namelist())
        return out

    def _tree(root):
        return {q.relative_to(root).as_posix(): q.read_bytes() for q in sorted(root.rglob("*")) if q.is_file()} if root.exists() else {}

    counter = cfg.PERSONAL_DIR / cfg.PERSONAL_EMPTY_FILE_NAME
    copy = _bk_dirs["PERSONAL_BACKUP_DIR"] / cfg.PERSONAL_EMPTY_FILE_NAME
    check("the real backup: the two stored days are in the raw backup and the source backup, the empty day is not",
          result["backup"] == _OKB
          and _names(_bk_dirs["PERSONAL_RAW_BACKUP_DIR"]) == {f"{cfg.PERSONAL_FILE_PREFIX}{D(1)}.json", f"{cfg.PERSONAL_FILE_PREFIX}{D(2)}.json"}
          and _names(_bk_dirs["PERSONAL_SOURCE_BACKUP_DIR"]) == {f"{cfg.PERSONAL_SOURCE_FILE_PREFIX}{D(1)}.json", f"{cfg.PERSONAL_SOURCE_FILE_PREFIX}{D(2)}.json"})
    check("... and the counter file (the empty day) is a byte-equal copy", counter.is_file() and copy.is_file() and copy.read_bytes() == counter.read_bytes())
    before = _tree(_bk_dirs["PERSONAL_BACKUP_DIR"])
    with _cfg_values(**_bk_dirs), rng(2):
        result, text, box = _run(spy_backup=False)
    after = _tree(_bk_dirs["PERSONAL_BACKUP_DIR"])
    check("a second run with nothing to fetch leaves the backup byte-identical, the backup step says ok",
          result["message"] == "Nothing to fetch" and result["backup"] == _OKB and after == before)
    _fresh_bk()
    _store(D(5))
    ev = threading.Event()
    ev.set()
    with _cfg_values(**_bk_dirs), rng(3):
        result, text, box = _run({D(i): "rich" for i in (1, 2, 3)}, stop_event=ev, spy_backup=False)
    check("a stop by the user: the backup ends quietly (ok True, stopped True), nothing is copied, the run itself is not an error",
          result["stop_reason"] == "user" and result["backup"] == {"ok": True, "stopped": True} and result["had_errors"] is False
          and not _bk_dirs["PERSONAL_BACKUP_DIR"].exists())
    _fresh_bk()
    with _cfg_values(**_bk_dirs), rng(1, 3):
        result, text, box = _run(spy_backup=False)
    check("without a Personal store the backup step does nothing: ok, no backup folder", result["backup"] == _OKB and not _bk_dirs["PERSONAL_BACKUP_DIR"].exists())
    _fresh_bk()
    with _cfg_values(**_bk_dirs), rng(1):
        result, text, box = _run({D(1): "rich"}, stop_event=_EvThenRaise(1), spy_backup=False)
    check("a stop_event whose is_set raises an Exception during the backup: counted as a failure of the backup (ok False), not raised, the run is exit 0",
          result["exit_code"] == 0 and result["backup"]["ok"] is False and result["stored"] == 1)

    # ═══════════════════════════════════════════════════════════════════════════
    section("P6c-2 the lock against a second Personal run (run_personal)")

    def _snap(root):
        """Every file under root: relative path -> (bytes, mtime_ns), folders too ('dir'): a created or changed file shows."""
        out = {}
        for q in sorted(root.rglob("*")):
            out[q.relative_to(root).as_posix()] = (q.read_bytes(), q.stat().st_mtime_ns) if q.is_file() else ("dir", 0)
        return out

    def _lock_state():
        """What a second handle of this process sees at the place of the lock: 'busy' while the run holds it, 'held' when free."""
        probe = plock.try_lock(pw.lock_path())
        state = probe.state
        probe.release()
        return state

    _fresh()
    place = pw.lock_path()
    check("the place of the lock: personal/ and the name of the constant, the folder was made",
          place == cfg.PERSONAL_DIR / cfg.PERSONAL_LOCK_FILE_NAME and cfg.PERSONAL_DIR.is_dir())

    # -- the lock is held by someone else: the run does not start ----------------------------------------------------------
    _fresh()
    _store(D(5))
    _qlog(D(5))
    with rng(2), plock.try_lock(pw.lock_path()) as outside:
        before = _snap(base)
        firsts = []
        with patch.object(orch, "_first_day", lambda: firsts.append(1)):
            result, text, box = _run({D(1): "rich", D(2): "rich"}, ctor_exc=AssertionError("PersonalApi was created"))
        after = _snap(base)
    check("the lock held by another: exit 1, stop_reason 'locked', the fixed message, no flags",
          outside.state == "released" and result["exit_code"] == 1 and result["stop_reason"] == "locked"
          and result["message"] == orch._TXT_LOCKED and result["had_errors"] is False and result["had_incomplete"] is False)
    check("... nothing was read or started: no first-day look, no PersonalApi, no call, no backup",
          firsts == [] and box.events == [] and box.apis == [] and box.calls == [] and box.backups == [] and result["selected"] == 0
          and result["backup"] is None and result["finish"] is None)
    check("... and nothing was written: every file of the archive has the same bytes and the same time as before (also the log and summary/)",
          after == before and not cfg.SUMMARY_DIR.exists())
    check("... the log says it in the fixed words, with no path, no value and no key",
          orch._TXT_LOCKED in text and str(cfg.PERSONAL_DIR) not in text and SENTINEL not in text and "personal_run" not in text)
    with rng(1):
        result, text, box = _run({D(1): "rich"})
    check("once the other holder is gone the same call runs, and the lock is free again afterwards",
          result["exit_code"] == 0 and result["stored"] == 1 and _lock_state() == "held")

    # -- the lock cannot be taken -----------------------------------------------------------------------------------------
    _fresh()
    with rng(2), patch.object(orch.plock, "try_lock", lambda path: plock.PersonalLock("unavailable")):
        result, text, box = _run({D(1): "rich"}, ctor_exc=AssertionError("PersonalApi was created"))
    check("the lock cannot be taken: exit 1, stop_reason 'lock_unavailable' (another word than 'locked'), its own fixed message, nothing started",
          result["exit_code"] == 1 and result["stop_reason"] == "lock_unavailable" and result["message"] == orch._TXT_LOCK_UNAVAILABLE
          and orch._TXT_LOCKED != orch._TXT_LOCK_UNAVAILABLE and box.events == [] and box.calls == [] and box.backups == []
          and orch._TXT_LOCK_UNAVAILABLE in text)
    _fresh()
    with rng(1), patch.object(orch.plock, "try_lock", lambda path: plock.PersonalLock("released")):
        result, text, box = _run({D(1): "rich"})
    check("any other state than held and busy is 'lock_unavailable' as well (the run never starts without the lock)",
          result["exit_code"] == 1 and result["stop_reason"] == "lock_unavailable" and box.calls == [])

    # -- the settings are looked at before the lock: a refused setting makes no folder and no lock file ----------------------
    _fresh()
    shutil.rmtree(cfg.PERSONAL_DIR, ignore_errors=True)
    with _cfg_values(MAX_DAYS_PER_SESSION=-1):
        result, text, box = _run({D(1): "rich"})
    check("a refused setting (a negative day limit): exit 1 'config', no personal/ folder and no lock file were made",
          result["exit_code"] == 1 and result["stop_reason"] == "config" and not cfg.PERSONAL_DIR.exists())
    with _cfg_values(SYNC_DATES=[D(1)]):
        result, text, box = _run({D(1): "rich"})
    check("... the same for GARMIN_SYNC_DATES", result["stop_reason"] == "config" and not cfg.PERSONAL_DIR.exists())
    with rng(1), plock.try_lock(pw.lock_path()):
        result, text, box = _run({D(1): "rich"}, stop_event=object())
    check("a refused setting wins over a held lock (the stop_event without is_set): 'config', not 'locked'",
          result["exit_code"] == 1 and result["stop_reason"] == "config")

    class _BadEvent:
        @property
        def is_set(self):
            raise RuntimeError(SECRET_TEXT)

    for label, kw, event, kind in (("a day limit of None", {"MAX_DAYS_PER_SESSION": None}, None, "TypeError"),
                                   ("a day limit that is a text", {"MAX_DAYS_PER_SESSION": "30"}, None, "TypeError"),
                                   ("a stop_event whose is_set raises", {}, _BadEvent(), "RuntimeError")):
        _fresh()
        shutil.rmtree(cfg.PERSONAL_DIR, ignore_errors=True)
        with _cfg_values(**kw):
            caught = _catch(lambda: _run({D(1): "rich"}, stop_event=event))
            result, text, box = _run({D(1): "rich"}, stop_event=event) if caught is None else (None, "", None)
        check(f"{label}: run_personal does not raise (its contract), exit 1 'config', the type only in the message, nothing made",
              caught is None and result["exit_code"] == 1 and result["stop_reason"] == "config"
              and result["message"] == orch._TXT_PREPARE.format(kind=kind) and SECRET_TEXT not in text
              and not cfg.PERSONAL_DIR.exists() and box.events == [])

    _fresh()
    shutil.rmtree(cfg.PERSONAL_DIR, ignore_errors=True)
    with patch.object(orch, "_config_problem", side_effect=KeyboardInterrupt()):
        caught = _catch(lambda: _run({D(1): "rich"}))
    check("a KeyboardInterrupt in the early look at the settings leaves run_personal (it is not swallowed), nothing was made, the lock is free",
          isinstance(caught, KeyboardInterrupt) and not cfg.PERSONAL_DIR.exists() and _lock_state() == "held")
    shutil.rmtree(cfg.PERSONAL_DIR, ignore_errors=True)

    # -- the lock is held for the whole run, from before the first read to the backup ----------------------------------------
    _fresh()
    seen = {"first_day": [], "connect": [], "backup": []}
    orig_first_day, orig_connect = orch._first_day, FakeApi.connect

    def first_day_spy():
        seen["first_day"].append(_lock_state())
        return orig_first_day()

    def connect_spy(self):
        seen["connect"].append(_lock_state())
        return orig_connect(self)

    def backup_spy(should_stop=None):
        seen["backup"].append(_lock_state())
        return {"ok": True, "stopped": False}

    with rng(1), patch.object(orch, "_first_day", first_day_spy), patch.object(FakeApi, "connect", connect_spy), \
            patch.object(orch.bkp, "backup_all", backup_spy):
        result, text, box = _run({D(1): "rich"}, spy_backup=False)
    check("a normal run holds the lock from before the first-day look (the quality log may be migrated there), over the connect, to the backup step",
          result["exit_code"] == 0 and result["stored"] == 1
          and seen == {"first_day": ["busy"], "connect": ["busy"], "backup": ["busy"]})
    check("... and the lock is free when the run has ended", _lock_state() == "held")
    _fresh()
    _store(D(1))
    _store(D(2))
    seen["backup"].clear()
    with rng(2), patch.object(orch.bkp, "backup_all", backup_spy):
        result, text, box = _run(spy_backup=False)
    check("a run with nothing to fetch holds the lock for the finish step and the backup as well, and frees it",
          result["message"] == "Nothing to fetch" and seen["backup"] == ["busy"] and _lock_state() == "held")

    # -- every way out frees the lock ---------------------------------------------------------------------------------------
    for label, patch_target, exc in (("a KeyboardInterrupt in the start phase", "_prepare", KeyboardInterrupt()),
                                     ("an unexpected exception that is not caught (a bug in _prepare)", "_prepare", RuntimeError("boom"))):
        _fresh()

        def _raiser(*a, _exc=exc, **k):
            raise _exc

        with rng(1), patch.object(orch, patch_target, _raiser):
            caught = _catch(lambda: _run({D(1): "rich"}))
        check(f"{label} leaves run_personal, and the lock is free afterwards", caught is exc and _lock_state() == "held")
    _fresh()
    with rng(1):
        caught = _catch(lambda: _run({D(1): ("exc", KeyboardInterrupt())}))
    check("a KeyboardInterrupt in the loop leaves run_personal (the finish step ran), and the lock is free afterwards",
          isinstance(caught, KeyboardInterrupt) and _lock_state() == "held")
    _fresh()
    with rng(1):
        result, text, box = _run({D(1): "rich"}, connect_exc=papi.PersonalKeyError("no key"))
    check("a run that ends with a stop error (the key) frees the lock too", result["exit_code"] == 2 and _lock_state() == "held")

    # -- the module -------------------------------------------------------------------------------------------------------------
    check("the two reasons are in the documented result words of the module",
          all(w in (orch.__doc__ or "") for w in ('"locked"', '"lock_unavailable"')))

summary()
