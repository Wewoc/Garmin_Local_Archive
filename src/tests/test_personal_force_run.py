#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_personal_force_run.py — garmin_personal_force_run (the flow of the Personal Force-Refetch: access, session log, lines, stop,
fixed texts; block P6f-1, v1.7.9.7)

Run from the project folder:
    python tests/test_personal_force_run.py

run_preview() and run_commit() put the access, the session log, the line handler and the fixed texts around the library
(garmin_personal_force). They are tested here with a scripted stand-in for the access module (connect(), close() and
fetch_day(name, date) -> (status, data), the shape of the real one) and with the real store, the real quality log and the real summary in an
isolated archive. No network, no real key, no real keyring (the keyring is a trap: any use fails the run). Logging is off in the
suite and on for the calls only. The values are chosen so that a mutant that drops a rule cannot pass by chance. Shared setup
lives in gla_testenv.py.
"""

import contextlib
import io
import json
import logging
import shutil
import subprocess
import sys
import threading
import types
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

from gla_testenv import cfg, _isolated_log_env, _cfg_values  # sets up the environment; must precede garmin_* imports
from support import check, section, summary

KEYRING_USED = []


class _NoRealKeyring:
    """Stands in for keyring: any use means a test reached the real credential manager. The key module swallows an Exception of
    keyring, so the use is also recorded and checked at the end."""
    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        KEYRING_USED.append(name)
        raise AssertionError(f"the real keyring was used ({name})")


sys.modules["keyring"] = _NoRealKeyring()

import garmin_personal_adapter as ad  # noqa: E402
import garmin_personal_api as papi  # noqa: E402
import garmin_personal_force as pforce  # noqa: E402
import garmin_personal_force_run as run  # noqa: E402
import garmin_personal_lock as plock  # noqa: E402
import garmin_personal_orchestrator as orch  # noqa: E402
import garmin_personal_writer as pw  # noqa: E402
import garmin_redact as redact  # noqa: E402
import garmin_writer as gw  # noqa: E402

D1, D2, D3 = "2026-12-01", "2026-12-02", "2026-12-03"
TODAY = date(2026, 12, 10)
SENTINEL = "SENTINEL-VALUE-DO-NOT-LEAK-6f1a"
KEY = "SECRET-KEY-PFR-8e41c9d7"
OLD_STEPS, NEW_STEPS = 555002, 777001
GARMIN_DIR = Path(__file__).resolve().parent.parent / "garmin"


# ════════════════════════════════════════════════════════
#  Synthetic answers and stand-ins
# ════════════════════════════════════════════════════════

def _summary_answer(day, steps):
    return {"data": [{"calendarDate": day, "movement": {"steps": {"value": steps}}}]}


def _rich(day=D1, steps=NEW_STEPS, tag=SENTINEL):
    """Answers for all 8 endpoints (heart rate values: label "high"); one value carries the sentinel."""
    return {
        "sleep_day": {"sleepTimeSeconds": 27000},
        "heartrate_day": {"heartRateValues": [[1000 + i, 60 + i] for i in range(3)]},
        "hrv_day": {"hrvSummary": {"lastNightAvg": 41, "tag": tag}},
        "spo2_day": {"averageSpO2": 95},
        "dailysummaries_v2": _summary_answer(day, steps),
        "body_battery": [{"charged": 33}],
        "activities_search": [{"activityId": 7}],
        "maxmet_daily": [{"vo2": 51}],
    }


class FakeApi:
    """The access stand-in. fetch_day(name, day) -> (status, data) from a script (a value, None, or an exception to raise);
    `fetch_error` is raised by every call; connect() and close() can raise, connect() can write a log line."""
    def __init__(self, on_day=None, script=None, connect_error=None, close_error=None, fetch_error=None, connect_log=None):
        self.on_day = dict(on_day or {})
        self.script = dict(script or {})
        self.connect_error, self.close_error, self.fetch_error = connect_error, close_error, fetch_error
        self.connect_log = connect_log
        self.calls, self.connected, self.closed, self.made_with, self.makes = [], False, 0, None, 0

    def connect(self):
        if self.connect_log is not None:
            logging.getLogger("fake_access").info(self.connect_log)
        if self.connect_error is not None:
            raise self.connect_error
        self.connected = True

    def close(self):
        self.closed += 1
        if self.close_error is not None:
            raise self.close_error

    def fetch_day(self, name, day):
        self.calls.append((name, day.isoformat()))
        if self.fetch_error is not None:
            raise self.fetch_error
        script = self.on_day.get(day.isoformat(), self.script)
        item = script.get(name)
        if isinstance(item, BaseException):
            raise item
        return (204, None) if item is None else (200, item)


def _with_api(api, constructor_error=None):
    """PersonalApi(...) of the flow becomes `api` (its keyword arguments are kept in api.made_with)."""
    def make(*args, **kw):
        if api is not None:
            api.made_with = (args, kw)
            api.makes += 1
        if constructor_error is not None:
            raise constructor_error
        return api
    return patch.object(run.papi, "PersonalApi", make)


def _no_api():
    def boom(*a, **k):
        raise AssertionError("a PersonalApi was made")
    return patch.object(run.papi, "PersonalApi", boom)


@contextlib.contextmanager
def _logging_on():
    """The suite switches logging off; on for the block only, and the root handlers as they were afterwards."""
    root = logging.getLogger()
    old_level, disabled, handlers = root.level, logging.root.manager.disable, list(root.handlers)
    logging.disable(logging.NOTSET)
    root.setLevel(logging.DEBUG)
    try:
        yield
    finally:
        for h in list(root.handlers):
            if h not in handlers:
                root.removeHandler(h)
        root.setLevel(old_level)
        logging.disable(disabled)


def _go(call, on_line="collect", root_level=None, pre_handler=None):
    """Runs call(on_line) once with logging on. Returns ret, caught, lines (what on_line got), leaked (handlers of the root logger
    that the call left behind), level_before and level_after (of the root logger)."""
    root = logging.getLogger()
    got = []
    cb = got.append if on_line == "collect" else on_line
    caught, ret = None, None
    with _logging_on(), contextlib.redirect_stderr(io.StringIO()):
        if root_level is not None:
            root.setLevel(root_level)
        if pre_handler is not None:
            root.addHandler(pre_handler)
        before = list(root.handlers)
        level_before = root.level
        try:
            ret = call(cb)
        except BaseException as e:  # noqa: BLE001
            caught = e
        leaked = [h for h in root.handlers if h not in before]
        level_after = root.level
        for h in leaked:
            root.removeHandler(h)
        if pre_handler is not None:
            root.removeHandler(pre_handler)
    return types.SimpleNamespace(ret=ret, caught=caught, lines=got, leaked=leaked, level_before=level_before, level_after=level_after)


def _sessions():
    return sorted(cfg.LOG_RECENT_DIR.glob("*.log")) if cfg.LOG_RECENT_DIR.exists() else []


def _fails():
    return sorted(cfg.LOG_FAIL_DIR.glob("*.log")) if cfg.LOG_FAIL_DIR.exists() else []


def _text():
    return "\n".join(p.read_text(encoding="utf-8") for p in _sessions())


def _tree(root):
    """Every file under root (bytes and modification time), folders too; the lock file of the Personal store is left out."""
    out = {}
    if not root.exists():
        return out
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if p.name == cfg.PERSONAL_LOCK_FILE_NAME and p.is_file():
            continue
        out[rel] = (p.read_bytes(), p.stat().st_mtime_ns) if p.is_file() else ("dir", 0)
    return out


with _isolated_log_env("personal_force_run") as base, _cfg_values(
        PERSONAL_DIR=base / "personal", PERSONAL_RAW_DIR=base / "personal" / "raw",
        PERSONAL_SOURCE_DIR=base / "personal" / "source",
        FORCE_REFETCH_BACKUP_DIR=base / "backup" / "force_refetch",
        LOG_RECENT_DIR=base / "log" / "recent", LOG_FAIL_DIR=base / "log" / "fail",
        LOG_RECENT_MAX=30, LOG_LEVEL="INFO"):

    def _fresh():
        for p in (cfg.PERSONAL_DIR, cfg.SUMMARY_DIR, cfg.RAW_DIR, cfg.FORCE_REFETCH_BACKUP_DIR, cfg.LOG_RECENT_DIR, cfg.LOG_FAIL_DIR):
            shutil.rmtree(p, ignore_errors=True)
        if cfg.QUALITY_LOG_FILE.exists():
            cfg.QUALITY_LOG_FILE.unlink()
        redact.clear_secrets()

    def _fresh_logs():
        for p in (cfg.LOG_RECENT_DIR, cfg.LOG_FAIL_DIR):
            shutil.rmtree(p, ignore_errors=True)

    def _qentry(day, **extra):
        e = {"date": day, "quality": "high", "reason": "x", "write": True, "source": "api", "recheck": False, "attempts": 0,
             "last_checked": "2020-01-01", "last_attempt": None, "device_id": None, "device_name": "", "fields": {"steps": "high"}}
        e.update(extra)
        return e

    def _put_qlog(*entries):
        cfg.QUALITY_LOG_FILE.write_text(json.dumps({"first_day": "2019-01-01", "devices": [], "days": list(entries)}), encoding="utf-8")

    def _old_day(day, steps=OLD_STEPS):
        responses = _rich(day, steps=steps)
        raw = ad.build_raw(day, responses)
        assert pw.write_day(day, responses, raw) == pw.WRITTEN
        assert gw.rebuild_summary(day), "the test summary could not be built"

    def _world():
        return {"personal": _tree(cfg.PERSONAL_DIR), "summary": _tree(cfg.SUMMARY_DIR), "raw": _tree(cfg.RAW_DIR),
                "backup": _tree(cfg.FORCE_REFETCH_BACKUP_DIR), "log": _tree(cfg.LOG_DIR)}

    def _new_api(days=(D1,), steps=NEW_STEPS, **kw):
        return FakeApi(on_day={d: _rich(d, steps=steps) for d in days}, **kw)

    def _preview(days, api, **kw):
        kw.setdefault("today", TODAY)
        with _with_api(api):
            return _go(lambda cb: run.run_preview(days, on_line=cb, **kw))

    def _commit(results, confirmed, **kw):
        return _go(lambda cb: run.run_commit(results, confirmed, on_line=cb, **kw))

    # ════════════════════════════════════════════════════════
    section("P6f-1.1 names, shape, and what importing it pulls in")
    check("the two public functions", callable(run.run_preview) and callable(run.run_commit))
    check("the prefix of the session files is personal_force", run.SESSION_LOG_PREFIX == "personal_force")
    check("the stop words of the flow", (run.STOP_USER, run.STOP_CONNECT, run.STOP_LOG, run.STOP_BUSY, run.STOP_ERROR) == ("user", "connect", "log", "busy", "error"))
    check("a text for every stop word of the library", set(run._TXT_STOP) == {w for _c, w in pforce._STOP_REASONS} | {"stop"})
    check("a line for every outcome word of the library", set(run._TXT_OUTCOME) == {
        pforce.OUT_COMMITTED, pforce.OUT_REJECTED, pforce.OUT_NOT_WRITABLE, pforce.OUT_NOT_IN_PREVIEW, pforce.OUT_NO_SNAPSHOT,
        pforce.OUT_LOG_NOT_USABLE, pforce.OUT_KEPT, pforce.OUT_WRITE_FAILED, pforce.OUT_SUMMARY_FAILED, pforce.OUT_ERROR,
        pforce.OUT_LOCKED})
    check("a text for every reason of the finish except none", set(run._TXT_FINISH) == {
        pforce.FIN_LOG_NOT_USABLE, pforce.FIN_SAVE_FAILED, pforce.FIN_ERROR, pforce.FIN_LOCKED, pforce.FIN_LOCK_UNAVAILABLE,
        pforce.FIN_INCOMPLETE})
    check("the budget function of the orchestrator is the private one", all(orch.call_budget(n) == orch._call_budget(n) for n in (0, 1, 10, 999, 1000, 2500)))
    code = ("import sys; sys.path.insert(0, sys.argv[1]); import logging; n = len(logging.getLogger().handlers);"
            "import garmin_personal_force_run;"
            "print(n == len(logging.getLogger().handlers), sorted(m for m in "
            "('garmin_api', 'garminconnect', 'keyring', 'garmin_collector', 'PyQt6') if m in sys.modules))")
    out = subprocess.run([sys.executable, "-I", "-c", code, str(GARMIN_DIR)], capture_output=True, text=True, encoding="utf-8")
    check("a fresh interpreter imports it without Build A's modules, the collector, keyring or Qt, and adds no log handler",
          out.returncode == 0 and out.stdout.strip() == "True []")

    # ════════════════════════════════════════════════════════
    section("P6f-1.2 the preview: arguments that cannot be right, and nothing to do")
    _fresh()
    world = _world()
    for label, kw in (("days a text", {"days": D1}), ("days None", {"days": None}), ("days a dict", {"days": {D1: 1}}),
                      ("days a number", {"days": 5}), ("days an iterator", {"days": iter([D1])})):
        with _no_api():
            r = _go(lambda cb, kw=kw: run.run_preview(on_line=cb, today=TODAY, **kw))
        out = r.ret
        check(f"{label}: ok False, stop word error, the fixed text, nothing made",
              r.caught is None and out == {"ok": False, "results": [], "stop_reason": "error", "message": run._TXT_BAD_PREVIEW_ARGS})
    for label, kw in (("should_stop not callable", {"should_stop": 5}), ("on_line not callable", {"on_line": "x"}),
                      ("today a datetime", {"today": datetime(2026, 12, 10)}), ("today a text", {"today": "2026-12-10"})):
        with _no_api():
            r = _go(lambda cb, kw=kw: run.run_preview([D1], **{"on_line": cb, "today": TODAY, **kw}))
        check(f"{label}: ok False, stop word error, nothing made",
              r.ret is not None and r.ret["ok"] is False and r.ret["stop_reason"] == "error" and r.ret["message"] == run._TXT_BAD_PREVIEW_ARGS)
    for empty in ([], ()):
        with _no_api():
            r = _go(lambda cb, e=empty: run.run_preview(e, on_line=cb, today=TODAY))
        check(f"an empty {type(empty).__name__}: ok True, nothing to fetch, no access",
              r.ret == {"ok": True, "results": [], "stop_reason": None, "message": "Nothing to fetch"})
    check("none of these made a session file or touched the archive", _sessions() == [] and _fails() == [] and _world() == world)

    # ════════════════════════════════════════════════════════
    section("P6f-1.3 the preview: a clean run")
    _fresh()
    _old_day(D1)
    _put_qlog(_qentry(D1))
    api = _new_api()
    world = _world()
    r = _preview([D1], api)
    out = r.ret
    check("no exception, the four keys", r.caught is None and set(out) == {"ok", "results", "stop_reason", "message"})
    check("ok True, no stop word, the message with the numbers", out["ok"] is True and out["stop_reason"] is None
          and out["message"] == run._TXT_PREVIEW_DONE.format(n=1, w=1))
    check("one writable entry, with the answers kept for the commit (never logged)", len(out["results"]) == 1
          and out["results"][0]["date"] == D1 and out["results"][0]["writable"] is True and out["results"][0]["_responses"] is not None)
    check("the access was made with the budget of the Personal run, connected and closed once",
          api.made_with == ((), {"max_calls": orch._call_budget(1)}) and api.connected and api.closed == 1)
    check("the preview wrote nothing to the archive (the session log aside)", {k: v for k, v in _world().items() if k != "log"} == {k: v for k, v in world.items() if k != "log"})
    check("one session file named personal_force_<date>_<time>.log", len(_sessions()) == 1 and _sessions()[0].name.startswith("personal_force_")
          and _sessions()[0].suffix == ".log")
    check("the session file holds the lines of the library and the closing line", "Personal Force-Refetch preview" in _text()
          and f"preview: {out['message']}" in _text())
    check("a clean run leaves no copy in log/fail", _fails() == [])
    check("on_line got lines in the console format (time, level, text)", r.lines != [] and all(" INFO " in ln or " WARNING " in ln for ln in r.lines)
          and any(out["message"] in ln for ln in r.lines))
    check("no handler is left on the root logger (the session file is closed), the level is as before", r.leaked == [] and r.level_after == r.level_before)
    sess = _sessions()[0]
    sess.unlink()
    check("the session file can be deleted (it is closed)", not sess.exists())
    blob = "\n".join(r.lines) + _text() + json.dumps({k: v for k, v in out.items() if k != "results"})
    check("no sentinel and no value of the day in a line, the file or the message", SENTINEL not in blob and str(NEW_STEPS) not in blob and "27000" not in blob)
    days = [f"bad{i}" for i in range(1001)]
    api = _new_api()
    r = _preview(days, api)
    check("the budget follows the number of days (1001 days: the slack of 1 more call)", api.made_with == ((), {"max_calls": orch._call_budget(1001)})
          and orch._call_budget(1001) != orch._call_budget(1000) and r.ret["ok"] is True and api.calls == [])

    # ════════════════════════════════════════════════════════
    section("P6f-1.4 the preview: stops")
    for exc, word in ((papi.PersonalKeyError("key text"), "key"), (papi.PersonalRateLimited("rate text"), "rate_limit"),
                      (papi.PersonalAuthError("auth text"), "auth"), (papi.PersonalBudgetExhausted("budget text"), "budget"),
                      (papi.PersonalStopError("other stop"), "stop")):
        _fresh()
        api = _new_api(days=(D1, D2), fetch_error=exc)
        r = _preview([D1, D2], api)
        out = r.ret
        check(f"{word}: ok False, the stop word, the fixed text of the word, no entry for the day it came on",
              out["ok"] is False and out["stop_reason"] == word and out["message"] == run._TXT_STOP[word] and out["results"] == [])
        check(f"{word}: the access is closed once, the log is copied to log/fail, no handler is left",
              api.closed == 1 and len(_fails()) == 1 and r.leaked == [] and len(api.calls) == 1)
    _fresh()
    api = _new_api(days=(D1, D2))
    r = _preview([D1, D2], api, should_stop=lambda: len(api.calls) > 0)
    out = r.ret
    check("a stop by the user: ok True, the word user, the day fetched so far is the result", out["ok"] is True and out["stop_reason"] == "user"
          and [e["date"] for e in out["results"]] == [D1] and out["message"] == run._TXT_PREVIEW_USER.format(n=1))
    check("a stop by the user is not a failure: no copy in log/fail, the access closed", _fails() == [] and api.closed == 1 and len(_sessions()) == 1)
    _fresh()
    api = _new_api(days=(D1, D2), script={})
    api.on_day[D1] = {**_rich(D1), "sleep_day": papi.PersonalRequestError("fixed endpoint text")}
    r = _preview([D1, D2], api)
    out = r.ret
    check("a failed endpoint is an entry, not a stop: ok True, the second day is fetched", out["ok"] is True and out["stop_reason"] is None
          and out["results"][0]["error"] == "endpoints_failed" and out["results"][1]["error"] is None)
    check("the day with a failed endpoint puts the log into log/fail", len(_fails()) == 1)
    _fresh()
    api = _new_api(days=(D1,), script={})
    api.on_day[D1] = {**_rich(D1), "sleep_day": RuntimeError("day-MARK-1a2b")}
    r = _preview([D1], api)
    check("another error of a day is an entry with the word error, ok True, no text of the error anywhere",
          r.ret["ok"] is True and r.ret["results"][0]["error"] == "error" and "day-MARK-1a2b" not in _text() + "\n".join(r.lines) + r.ret["message"])

    # ════════════════════════════════════════════════════════
    section("P6f-1.5 the preview: the access cannot be made or connected")
    _fresh()
    api = _new_api(connect_error=papi.PersonalKeyError("No Personal API key is stored; create a key at Garmin Connect and store it first"))
    r = _preview([D1], api)
    out = r.ret
    check("a stop error of connect(): its word, its fixed text as the message, nothing fetched", out["ok"] is False and out["stop_reason"] == "key"
          and out["message"] == "No Personal API key is stored; create a key at Garmin Connect and store it first" and api.calls == [] and out["results"] == [])
    check("the access is closed even though connect() failed, and the log is in log/fail", api.closed == 1 and len(_fails()) == 1 and r.leaked == [])
    for err, expect in ((papi.PersonalApiError("The request to the Personal API failed"), "The preview could not connect (The request to the Personal API failed)"),
                        (RuntimeError("connect-MARK-3c4d"), "The preview could not connect (RuntimeError)")):
        _fresh()
        api = _new_api(connect_error=err)
        r = _preview([D1], api)
        check(f"{type(err).__name__} at connect(): the word connect, {'its fixed text' if isinstance(err, papi.PersonalApiError) else 'only the type'}",
              r.ret["stop_reason"] == "connect" and r.ret["ok"] is False and r.ret["message"] == expect and api.closed == 1)
        check(f"{type(err).__name__}: no marker in the file, the lines or the message", "connect-MARK-3c4d" not in _text() + "\n".join(r.lines) + r.ret["message"])
    _fresh()
    api = _new_api()
    with _with_api(api, constructor_error=papi.PersonalKeyError("No Personal API key is stored; create a key at Garmin Connect and store it first")):
        r = _go(lambda cb: run.run_preview([D1], on_line=cb, today=TODAY))
    check("PersonalApi() raising a stop error (the key is read there): its word and its fixed text, no access to close, nothing left open",
          r.ret["stop_reason"] == "key" and r.ret["ok"] is False and r.ret["message"].startswith("No Personal API key is stored") and api.closed == 0
          and r.leaked == [] and len(_fails()) == 1)
    _fresh()
    api = _new_api()
    with _with_api(api, constructor_error=RuntimeError("ctor-MARK-5e6f")):
        r = _go(lambda cb: run.run_preview([D1], on_line=cb, today=TODAY))
    check("PersonalApi() itself failing: the word connect, only the type, no access to close, the session closed",
          r.ret["stop_reason"] == "connect" and r.ret["message"] == "The preview could not connect (RuntimeError)" and api.closed == 0
          and r.leaked == [] and "ctor-MARK-5e6f" not in _text())

    # ════════════════════════════════════════════════════════
    section("P6f-1.6 the preview: the access is closed in every case")
    _fresh()
    api = _new_api(days=(D1, D2))
    r = _preview([D1, D2], api, should_stop=lambda: (_ for _ in ()).throw(RuntimeError("stop-MARK-7a8b")))
    check("a should_stop that raises: ok False, the word error, only the type, the access closed",
          r.ret["ok"] is False and r.ret["stop_reason"] == "error" and r.ret["message"] == run._TXT_PREVIEW_ERROR.format(kind="RuntimeError")
          and api.closed == 1 and "stop-MARK-7a8b" not in _text() + "\n".join(r.lines) + r.ret["message"])
    _fresh()
    api = _new_api(days=(D1, D2))
    r = _preview([D1, D2], api, should_stop=lambda: (_ for _ in ()).throw(KeyboardInterrupt()))
    check("a KeyboardInterrupt goes on upwards, after the access was closed", isinstance(r.caught, KeyboardInterrupt) and api.closed == 1)
    check("... and the session is closed: no handler left, the level as before, the file can be deleted",
          r.leaked == [] and r.level_after == r.level_before)
    sess = _sessions()[0]
    sess.unlink()
    check("... the file of the session is closed", not sess.exists())
    check("... and the log of an interrupted run is in log/fail", len(_fails()) == 1)
    _fresh()
    api = _new_api(close_error=RuntimeError("close-MARK-9c0d"))
    r = _preview([D1], api)
    check("an error of close(): the result is unchanged, one line with the type, no text of the error",
          r.ret["ok"] is True and "Closing the connection failed (RuntimeError)" in _text() and "close-MARK-9c0d" not in _text() + "\n".join(r.lines))

    # ════════════════════════════════════════════════════════
    section("P6f-1.7 the session log cannot be made: nothing is fetched, nothing is written")
    _fresh()
    (base / "blocker").write_text("a file where a folder should be", encoding="utf-8")
    api = _new_api()
    world = _world()
    with _cfg_values(LOG_RECENT_DIR=base / "blocker" / "recent"), _with_api(api):
        r = _go(lambda cb: run.run_preview([D1], on_line=cb, today=TODAY))
    out = r.ret
    check("ok False, the word log, the fixed text with the type of the error only", out["ok"] is False and out["stop_reason"] == "log"
          and out["message"].startswith("The Force-Refetch did not start: the session log could not be made (") and out["message"].endswith("Error)")
          and str(base) not in out["message"])
    check("no access was made, no call, no handler is left, on_line got nothing", api.made_with is None and api.calls == [] and r.leaked == [] and r.lines == [])
    check("the archive is as before", _world() == world)
    boom_calls = []
    with _cfg_values(LOG_RECENT_DIR=base / "blocker" / "recent"), patch.object(run.pforce, "commit", lambda *a, **k: boom_calls.append(a)):
        r = _commit([{"date": D1}], [D1])
    check("the commit: ok False, no call of the library, the fixed text, no handler left",
          r.ret["ok"] is False and boom_calls == [] and r.ret["message"].startswith("The Force-Refetch did not start: the session log could not be made (")
          and r.ret["results"] == [] and r.leaked == [])

    # ════════════════════════════════════════════════════════
    section("P6f-1.8 the line handler and the root logger")
    _fresh()
    seen_levels, seen_handlers = [], []

    def spy(line):
        root = logging.getLogger()
        seen_levels.append(root.level)
        seen_handlers.append(sorted(type(h).__name__ for h in root.handlers))

    api = _new_api()
    with _with_api(api):
        r = _go(lambda cb: run.run_preview([D1], on_line=spy, today=TODAY), root_level=logging.WARNING)
    check("a root logger above INFO is lowered to INFO during the run and put back afterwards", set(seen_levels) == {logging.INFO}
          and r.level_before == logging.WARNING and r.level_after == logging.WARNING)
    check("during the run the file handler and the line handler are on the root logger", all("FileHandler" in h and "_LineHandler" in h for h in seen_handlers))
    _fresh()
    seen_levels.clear()
    api = _new_api()
    with _with_api(api):
        r = _go(lambda cb: run.run_preview([D1], on_line=spy, today=TODAY), root_level=logging.DEBUG)
    check("a root logger at DEBUG is left alone", set(seen_levels) == {logging.DEBUG} and r.level_after == logging.DEBUG)
    _fresh()
    stream = io.StringIO()
    pre = logging.StreamHandler(stream)
    api = _new_api()
    with _with_api(api):
        r = _go(lambda cb: run.run_preview([D1], on_line=cb, today=TODAY), pre_handler=pre)
    check("a handler of the app is neither removed nor changed (it still gets the lines)", pre.filters == [] and "Personal Force-Refetch preview" in stream.getvalue()
          and r.leaked == [])
    _fresh()
    api = _new_api()
    with _with_api(api):
        r = _go(lambda cb: run.run_preview([D1], on_line=None, today=TODAY))
    check("on_line None: no line handler, the file is written all the same", r.leaked == [] and "Personal Force-Refetch preview" in _text() and r.ret["ok"] is True)
    _fresh()

    def bad_cb(line):
        raise ValueError("cb-MARK-b1c2")

    api = _new_api()
    with _with_api(api):
        r = _go(lambda cb: run.run_preview([D1], on_line=bad_cb, today=TODAY))
    check("an on_line that raises does not stop the run: the result is the same", r.caught is None and r.ret["ok"] is True and len(r.ret["results"]) == 1)
    check("... one line with the number of failures and the type of the first one, never the text",
          "The line callback failed" in _text() and "time(s) (ValueError)" in _text() and "cb-MARK-b1c2" not in _text())
    _fresh()
    got = []

    def chatty(line):
        got.append(line)
        logging.getLogger("from_callback").info("echo-from-callback")

    api = _new_api()
    with _with_api(api):
        r = _go(lambda cb: run.run_preview([D1], on_line=chatty, today=TODAY))
    check("a line logged from inside on_line does not call it again (no endless loop)", r.caught is None and not any("echo-from-callback" in ln for ln in got)
          and "echo-from-callback" in _text())

    _fresh()

    def kb_cb(line):
        raise KeyboardInterrupt()

    api = _new_api()
    with _with_api(api):
        r = _go(lambda cb: run.run_preview([D1], on_line=kb_cb, today=TODAY))
    check("an on_line that raises KeyboardInterrupt: it goes on upwards after the access was closed and the session was closed",
          isinstance(r.caught, KeyboardInterrupt) and api.closed == 1 and r.leaked == [] and r.level_after == r.level_before)
    with _with_api(_new_api()):
        r = _go(lambda cb: run.run_preview([D1], on_line=cb, today=TODAY))
    check("... and the next run is not blocked (the lock of the session was freed)", r.ret["ok"] is True)

    # ════════════════════════════════════════════════════════
    section("P6f-1.9 a registered secret is masked in the file, in the lines and in the messages")
    _fresh()
    check("the test key is registered with garmin_redact", redact.register_secret(KEY, "PFR_KEY") is True)
    api = _new_api(connect_log=f"token {KEY} registered")
    r = _preview([D1], api)
    check("the secret reaches neither the lines nor the session file; the label does", KEY not in "\n".join(r.lines) and KEY not in _text()
          and any("[PFR_KEY]" in ln for ln in r.lines) and "[PFR_KEY]" in _text())
    _fresh()
    redact.register_secret(KEY, "PFR_KEY")
    api = _new_api(connect_error=RuntimeError(KEY))
    r = _preview([D1], api)
    check("an error whose text is the secret: the message holds only the type", KEY not in json.dumps(r.ret) and KEY not in _text() + "\n".join(r.lines))
    redact.clear_secrets()

    # ════════════════════════════════════════════════════════
    section("P6f-1.10 the commit: a clean run with the real store, summary and quality log")
    _fresh()
    _old_day(D1)
    _old_day(D2, steps=OLD_STEPS + 1)
    _put_qlog(_qentry(D1), _qentry(D2))
    pv = _preview([D1, D2], _new_api(days=(D1, D2))).ret
    _fresh_logs()
    r = _commit(pv["results"], [D1])
    out = r.ret
    check("no exception, the five keys", r.caught is None and set(out) == {"ok", "results", "finish", "lines", "message"})
    check("ok True, the outcomes in the order of the preview", out["ok"] is True and [(e["date"], e["outcome"]) for e in out["results"]] == [(D1, "committed"), (D2, "rejected")])
    check("the lines: one fixed line per day", out["lines"] == [f"{D1}: written", f"{D2}: not written (not confirmed)"])
    check("the message names the days written", out["message"] == run._TXT_COMMIT_DONE.format(n=1))
    check("the finish of the library is handed on (the quality log got its mark)", out["finish"]["ran"] is True and out["finish"]["saved"] in (True, None) and out["finish"]["reason"] is None)
    check("the day was written: the new value is in the raw file of the store, the old one is gone",
          str(NEW_STEPS).encode() in pw.day_file_path("raw", D1).read_bytes() and str(OLD_STEPS).encode() not in pw.day_file_path("raw", D1).read_bytes())
    check("the rejected day is as it was", str(OLD_STEPS + 1).encode() in pw.day_file_path("raw", D2).read_bytes())
    check("one session file of the commit with the prefix, a clean run has no copy", len(_sessions()) == 1 and _sessions()[0].name.startswith("personal_force_") and _fails() == [])
    check("the lines are in the session file and went to on_line", f"commit: {D1}: written" in _text() and any(f"{D1}: written" in ln for ln in r.lines)
          and any(out["message"] in ln for ln in r.lines))
    check("no handler is left, the level is as before", r.leaked == [] and r.level_after == r.level_before)
    blob = "\n".join(r.lines) + _text() + out["message"] + "\n".join(out["lines"])
    check("no sentinel and no value of a day in the lines, the file or the message", SENTINEL not in blob and str(NEW_STEPS) not in blob and str(OLD_STEPS) not in blob)

    # ════════════════════════════════════════════════════════
    section("P6f-1.11 the commit: the words of the library become fixed lines, the failure words make ok False")
    stub_days = [D1, D2, D3]

    def _stub(outcomes, finish=None, counter_unwritable=()):
        results = [{"date": d, "outcome": w, "written": None, "snapshot": None, "restore": None, "counter_unwritable": d in counter_unwritable}
                   for d, w in zip(stub_days, outcomes)]
        return {"results": results, "finish": finish or {"ran": False, "days": [], "saved": None, "changed": False, "counts": None, "reason": None}}

    def _run_stub(outcomes, **kw):
        _fresh_logs()
        with patch.object(run.pforce, "commit", lambda results, confirmed: _stub(outcomes, **kw)):
            return _commit([{"date": d} for d in stub_days], stub_days)

    for word in ("committed", "rejected"):
        r = _run_stub([word, word, word])
        check(f"{word}: ok True, the fixed line, no word about skipped days, no copy in log/fail", r.ret["ok"] is True
              and r.ret["lines"][0] == f"{D1}: {run._TXT_OUTCOME[word]}" and "confirmed day(s) not written" not in r.ret["message"] and _fails() == [])
    for word in ("not_writable", "not_in_preview", "kept"):
        r = _run_stub([word, word, word])
        check(f"{word}: no failure (ok True), the fixed line, but the message names the 3 confirmed days that were not written",
              r.ret["ok"] is True and r.ret["lines"][0] == f"{D1}: {run._TXT_OUTCOME[word]}"
              and r.ret["message"] == run._TXT_COMMIT_DONE.format(n=0) + run._TXT_SKIPPED.format(k=3) and _fails() == [])
    for word in ("no_snapshot", "log_not_usable", "locked", "write_failed", "summary_failed", "error"):
        r = _run_stub([word, "committed", "rejected"])
        check(f"{word}: ok False, the fixed line, the message counts the failures, the log is copied to log/fail",
              r.ret["ok"] is False and r.ret["lines"][0] == f"{D1}: {run._TXT_OUTCOME[word]}"
              and r.ret["message"] == run._TXT_COMMIT_PROBLEMS.format(n=1, m=1) and len(_fails()) == 1)
    r = _run_stub(["committed", "committed", "committed"], counter_unwritable=(D2,))
    check("a day written whose counter could not be updated: ok True, its own line, the log is copied as incomplete",
          r.ret["ok"] is True and r.ret["lines"][1] == f"{D2}: {run._TXT_COUNTER}" and len(_fails()) == 1)
    for reason in ("locked", "lock_unavailable", "log_not_usable", "save_failed", "error", "incomplete"):
        r = _run_stub(["committed", "rejected", "rejected"], finish={"ran": True, "days": [D1], "saved": False, "changed": False, "counts": None, "reason": reason})
        check(f"finish reason {reason}: ok {reason == 'incomplete'}, the fixed line and message of the reason, copied to log/fail",
              r.ret["ok"] is (reason == "incomplete") and r.ret["lines"][-1] == run._TXT_FINISH[reason] and r.ret["message"] == run._TXT_FINISH[reason]
              and len(_fails()) == 1)
    r = _run_stub(["committed", "kept", "not_writable"], finish={"ran": True, "days": [D1], "saved": True, "changed": True, "counts": None, "reason": "save_failed"})
    check("a reason of the finish and skipped days: both in the message", r.ret["message"] == run._TXT_FINISH["save_failed"] + run._TXT_SKIPPED.format(k=2))
    r = _run_stub(["mystery", "rejected", "rejected"])
    check("an outcome word that the library does not have: a fixed line, treated as a failure, never the word itself",
          r.ret["lines"][0] == f"{D1}: {run._TXT_UNKNOWN_OUTCOME}" and "mystery" not in "\n".join(r.ret["lines"]) + r.ret["message"] and len(_fails()) == 1)
    with patch.object(run.pforce, "commit", lambda results, confirmed: {"results": [{"date": "x\ny", "outcome": "committed"}], "finish": {"reason": None}}):
        r = _go(lambda cb: run.run_commit([{"date": D1}], [D1], on_line=cb))
    check("an odd date text of the library becomes the fixed text, no line break gets into the line", r.ret["lines"] == [f"{run._TXT_BAD_DAY}: written"])

    # ════════════════════════════════════════════════════════
    section("P6f-1.12 the commit: the real lock, the real quality log, wrong arguments, errors")
    _fresh()
    _old_day(D1)
    _put_qlog(_qentry(D1))
    pv = _preview([D1], _new_api()).ret
    _fresh_logs()
    world = _world()
    with plock.try_lock(pw.lock_path()):
        r = _commit(pv["results"], [D1])
    out = r.ret
    check("another run holds the lock: ok False, the day is locked, the reason locked, nothing written", out["ok"] is False
          and [(e["date"], e["outcome"]) for e in out["results"]] == [(D1, "locked")] and out["finish"]["reason"] == "locked"
          and out["message"] == run._TXT_FINISH["locked"] and out["lines"][0] == f"{D1}: {run._TXT_OUTCOME['locked']}")
    check("the archive is as before (the session log aside) and the log is in log/fail",
          {k: v for k, v in _world().items() if k != "log"} == {k: v for k, v in world.items() if k != "log"} and len(_fails()) == 1)
    _fresh_logs()
    cfg.QUALITY_LOG_FILE.write_text("{ not json", encoding="utf-8")
    r = _commit(pv["results"], [D1])
    check("a quality log that is not usable: ok False, log_not_usable, the day is not written", r.ret["ok"] is False
          and r.ret["results"][0]["outcome"] == "log_not_usable" and str(NEW_STEPS).encode() not in pw.day_file_path("raw", D1).read_bytes())
    _fresh_logs()
    world = _world()
    for label, res, conf in (("results a text", "x", [D1]), ("results None", None, [D1]), ("confirmed a text", pv["results"], D1),
                             ("confirmed None", pv["results"], None), ("an entry twice", [pv["results"][0], pv["results"][0]], [D1])):
        r = _commit(res, conf)
        check(f"{label}: ok False, the fixed text, nothing written", r.caught is None and r.ret["ok"] is False and r.ret["message"] == run._TXT_BAD_COMMIT_ARGS
              and r.ret["results"] == [] and r.leaked == [])
    check("wrong arguments changed no file (the session log aside)", {k: v for k, v in _world().items() if k != "log"} == {k: v for k, v in world.items() if k != "log"})
    with patch.object(run.pforce, "commit", lambda results, confirmed: (_ for _ in ()).throw(RuntimeError("commit-MARK-d3e4"))):
        r = _commit(pv["results"], [D1])
    check("an exception of the library: ok False, only the type and \"state unknown\", no text of the error", r.ret["ok"] is False
          and r.ret["message"] == run._TXT_COMMIT_UNKNOWN.format(kind="RuntimeError") and "commit-MARK-d3e4" not in _text() + "\n".join(r.lines) + r.ret["message"])
    check("... the message says that the state of the days is unknown (the commit may have written before it failed)", "unknown" in r.ret["message"])
    check("... the session is closed", r.leaked == [] and len(_fails()) >= 1)
    with patch.object(run.pforce, "commit", lambda results, confirmed: (_ for _ in ()).throw(KeyboardInterrupt())):
        r = _commit(pv["results"], [D1])
    check("a KeyboardInterrupt in the commit goes on upwards, the session is closed", isinstance(r.caught, KeyboardInterrupt) and r.leaked == []
          and r.level_after == r.level_before)
    r = _go(lambda cb: run.run_commit(pv["results"], [D1], on_line=5))
    check("an on_line that is not callable: ok False, nothing was written", r.ret["ok"] is False and r.ret["message"] == run._TXT_BAD_ON_LINE)

    # ════════════════════════════════════════════════════════
    section("P6f-1.13 one session at a time (H3): a second call does nothing and says busy")
    _fresh()
    _old_day(D1)
    _put_qlog(_qentry(D1))
    inner = {}

    def nested(line):
        if "inner" in inner:
            return
        inner["inner"] = True
        inner["preview1"] = run.run_preview([D1], today=TODAY)
        inner["commit1"] = run.run_commit([], [])
        inner["preview2"] = run.run_preview([D1], today=TODAY)       # still busy: the first busy call must not have freed the lock
        inner["sessions_inside"] = len(_sessions())

    api = _new_api()
    with _with_api(api):
        r = _go(lambda cb: run.run_preview([D1], on_line=nested, today=TODAY))
    busy_preview = {"ok": False, "results": [], "stop_reason": "busy", "message": run._TXT_BUSY}
    check("a preview started from inside a running preview (same thread): ok False, the word busy, the fixed text",
          inner["preview1"] == busy_preview and inner["preview2"] == busy_preview)
    check("a commit started from inside a running preview: ok False, the fixed text, nothing written",
          inner["commit1"] == {"ok": False, "results": [], "finish": None, "lines": [], "message": run._TXT_BUSY})
    check("the busy calls made no access, no session file and no handler; the outer run is untouched",
          api.makes == 1 and inner["sessions_inside"] == 1 and len(_sessions()) == 1 and r.leaked == [] and r.ret["ok"] is True)
    with _with_api(_new_api()):
        r = _go(lambda cb: run.run_preview([D1], on_line=cb, today=TODAY))
    check("after the run the lock is free again: the next preview works", r.ret["ok"] is True and r.ret["stop_reason"] is None)
    _fresh()
    _old_day(D1)
    _put_qlog(_qentry(D1))
    box = {}

    def from_thread():
        box["out"] = run.run_preview([D1], today=TODAY)

    def stop_asks(*a):
        if "out" not in box:
            th = threading.Thread(target=from_thread)
            th.start()
            th.join(10)
        return False

    api = _new_api()
    with _with_api(api):
        r = _go(lambda cb: run.run_preview([D1], should_stop=stop_asks, on_line=cb, today=TODAY))
    check("a preview started from a second thread while the first is open: busy as well", box["out"] == busy_preview and api.makes == 1 and r.ret["ok"] is True)
    for label, call in (("an exception", lambda: run.run_preview([D1], should_stop=lambda: (_ for _ in ()).throw(RuntimeError("x")), today=TODAY)),
                        ("a KeyboardInterrupt", lambda: run.run_preview([D1], should_stop=lambda: (_ for _ in ()).throw(KeyboardInterrupt()), today=TODAY))):
        with _with_api(_new_api()):
            _go(lambda cb: call())
        with _with_api(_new_api()):
            r = _go(lambda cb: run.run_preview([D1], on_line=cb, today=TODAY))
        check(f"after {label} inside a run the lock is free again", r.ret is not None and r.ret["ok"] is True)
    with _cfg_values(LOG_RECENT_DIR=base / "blocker" / "recent"):
        _go(lambda cb: run.run_preview([D1], on_line=cb, today=TODAY))
    with _with_api(_new_api()):
        r = _go(lambda cb: run.run_preview([D1], on_line=cb, today=TODAY))
    check("after a session log that could not be made the lock is free again", r.ret["ok"] is True)
    with patch.object(run.pforce, "commit", lambda results, confirmed: (_ for _ in ()).throw(KeyboardInterrupt())):
        _go(lambda cb: run.run_commit([], [], on_line=cb))
    r = _go(lambda cb: run.run_commit([], [], on_line=cb))
    check("after a KeyboardInterrupt in the commit the lock is free again", r.ret is not None and r.ret["message"] != run._TXT_BUSY)

    # ════════════════════════════════════════════════════════
    section("P6f-1.14 the folders are read when the call runs (H6), the clean-up touches only its own prefix")
    _fresh()
    _old_day(D1)
    _put_qlog(_qentry(D1))
    for name in ("one", "two"):
        with _cfg_values(LOG_RECENT_DIR=base / name / "recent", LOG_FAIL_DIR=base / name / "fail"), _with_api(_new_api()):
            r = _go(lambda cb: run.run_preview([D1], on_line=cb, today=TODAY))
        check(f"the session file of the run in folder {name} is in that folder",
              r.ret["ok"] is True and len(list((base / name / "recent").glob("personal_force_*.log"))) == 1)
    check("... and nowhere else (not in the folder read at import)", _sessions() == [])
    _fresh()
    cfg.LOG_RECENT_DIR.mkdir(parents=True)
    keep = [cfg.LOG_RECENT_DIR / n for n in ("garmin_2020-01-01_000000.log", "garmin_background_2020-01-01_000000.log", "personal_2020-01-01_000000.log")]
    own = cfg.LOG_RECENT_DIR / "personal_force_2020-01-01_000000.log"
    for p in keep + [own]:
        p.write_text("old", encoding="utf-8")
    with _cfg_values(LOG_RECENT_MAX=1), _with_api(_new_api()):
        r = _go(lambda cb: run.run_preview([D1], on_line=cb, today=TODAY))
    check("LOG_RECENT_MAX 1: the old file of its own prefix goes, the files of the other prefixes stay",
          not own.exists() and all(p.exists() for p in keep) and len(list(cfg.LOG_RECENT_DIR.glob("personal_force_*.log"))) == 1)

    # ════════════════════════════════════════════════════════
    section("P6f-1.15 the results travel unchanged: the same objects out of the preview, into the commit")
    marker_entry = {"date": D1, "error": None, "writable": True, "_responses": {"x": [1]}, "_raw": {"y": [2]}}
    preview_res = {"results": [marker_entry], "stop_reason": None}
    with _with_api(_new_api()), patch.object(run.pforce, "preview", lambda *a, **k: preview_res):
        r = _go(lambda cb: run.run_preview([D1], on_line=cb, today=TODAY))
    check("run_preview hands on the list and its entries as the library made them (no copy, no cut)",
          r.ret["results"] is preview_res["results"] and r.ret["results"][0] is marker_entry
          and r.ret["results"][0]["_responses"] is marker_entry["_responses"] and r.ret["results"][0]["_raw"] is marker_entry["_raw"])
    seen_args = []
    commit_res = {"results": [{"date": D1, "outcome": "committed", "counter_unwritable": False}],
                  "finish": {"ran": True, "days": [D1], "saved": True, "changed": True, "counts": None, "reason": None}}
    confirmed_in = [D1]
    with patch.object(run.pforce, "commit", lambda results, confirmed: (seen_args.append((results, confirmed)), commit_res)[1]):
        r = _go(lambda cb: run.run_commit(preview_res["results"], confirmed_in, on_line=cb))
    check("run_commit gives the library the very list it got, and hands back the list and the finish of the library",
          seen_args[0][0] is preview_res["results"] and seen_args[0][1] is confirmed_in and r.ret["results"] is commit_res["results"]
          and r.ret["finish"] is commit_res["finish"] and r.ret["ok"] is True)
    check("nothing of the answers is in the lines, the file or the message", "x" not in r.ret["message"] and "[1]" not in "\n".join(r.lines)
          and "[2]" not in _text())

    # ════════════════════════════════════════════════════════
    section("P6f-1.16 after the verifier: a half-open session, an interrupted close, the filter of the line handler, odd results, masked texts")
    _fresh()
    api = _new_api()
    with _with_api(api), patch.object(run, "_LineHandler", lambda cb: (_ for _ in ()).throw(RuntimeError("handler-MARK-1f2e"))):
        r = _go(lambda cb: run.run_preview([D1], on_line=cb, today=TODAY))
    check("a session whose line handler cannot be made: ok False, the word log, only the type, no access built", r.ret["ok"] is False and r.ret["stop_reason"] == "log"
          and r.ret["message"] == run._TXT_NO_LOG.format(kind="RuntimeError") and api.makes == 0 and "handler-MARK-1f2e" not in _text())
    check("... the session log that was already open is closed again: no handler left, the level as before, the file can be deleted, a copy in log/fail",
          r.leaked == [] and r.level_after == r.level_before and len(_fails()) == 1)
    sess = _sessions()[0]
    sess.unlink()
    check("... the file is closed", not sess.exists())
    with _with_api(_new_api()):
        r = _go(lambda cb: run.run_preview([D1], on_line=cb, today=TODAY))
    check("... and the lock is free for the next run", r.ret["ok"] is True)
    _fresh()
    with _with_api(_new_api()), patch.object(run, "_LineHandler", lambda cb: (_ for _ in ()).throw(KeyboardInterrupt())):
        r = _go(lambda cb: run.run_preview([D1], on_line=cb, today=TODAY), root_level=logging.WARNING)
    check("a KeyboardInterrupt while the session opens goes on upwards and leaves nothing on the root logger, the level is put back",
          isinstance(r.caught, KeyboardInterrupt) and r.leaked == [] and r.level_after == logging.WARNING)
    with _with_api(_new_api()):
        r = _go(lambda cb: run.run_preview([D1], on_line=cb, today=TODAY))
    check("... the lock is free again", r.ret["ok"] is True)
    _fresh()
    api = _new_api(close_error=KeyboardInterrupt())
    r = _preview([D1], api)
    check("a KeyboardInterrupt while the access is closed still closes the session (no handler of the app's callback is left behind)",
          isinstance(r.caught, KeyboardInterrupt) and r.leaked == [] and r.level_after == r.level_before)
    sess = _sessions()[0]
    sess.unlink()
    check("... the session file is closed", not sess.exists())
    with _with_api(_new_api()):
        r = _go(lambda cb: run.run_preview([D1], on_line=cb, today=TODAY))
    check("... and the lock is free", r.ret["ok"] is True)

    _fresh()

    class _NoHandlerSession:
        def close(self, **kw):
            pass

    check("the test key is registered with garmin_redact", redact.register_secret(KEY, "PFR_KEY") is True)
    api = _new_api(connect_log=f"token {KEY} registered")
    with _with_api(api), patch.object(run.session_log, "start", lambda *a, **k: _NoHandlerSession()):
        r = _go(lambda cb: run.run_preview([D1], on_line=cb, today=TODAY))
    check("the line handler masks on its own: with no session file handler before it, the secret still does not reach on_line",
          r.ret["ok"] is True and any("token [PFR_KEY] registered" in ln for ln in r.lines) and KEY not in "\n".join(r.lines))
    redact.clear_secrets()

    for label, bad in (("results None", {"results": None, "finish": {"reason": None}}), ("finish None", {"results": [], "finish": None}),
                       ("an entry that is no dict", {"results": ["x"], "finish": {"reason": None}}),
                       ("an unhashable outcome", {"results": [{"date": D1, "outcome": ["x"]}], "finish": {"reason": None}}),
                       ("no results key", {"finish": {"reason": None}})):
        _fresh_logs()
        with patch.object(run.pforce, "commit", lambda results, confirmed, bad=bad: bad):
            r = _commit([{"date": D1}], [D1])
        check(f"a result of a shape the library never makes ({label}): no exception, ok False, the state is unknown, a copy in log/fail",
              r.caught is None and r.ret["ok"] is False and r.ret["results"] == [] and r.ret["finish"] is None and r.ret["lines"] == []
              and "unknown" in r.ret["message"] and len(_fails()) == 1 and r.leaked == [])
    _fresh_logs()
    with patch.object(run.pforce, "commit", lambda results, confirmed: _stub(["committed", "rejected", "rejected"], finish={
            "ran": True, "days": [D1], "saved": True, "changed": True, "counts": None, "reason": "something_new"})):
        r = _commit([{"date": d} for d in stub_days], stub_days)
    check("a reason of the finish that the flow does not know is a failure (ok False, the fixed error text, a copy in log/fail), not a silent success",
          r.ret["ok"] is False and r.ret["message"] == run._TXT_FINISH["error"] and r.ret["lines"][-1] == run._TXT_FINISH["error"] and len(_fails()) == 1)
    check("every reason of the library's finish has a text here (the library's FIN_ words are all covered)",
          {v for k, v in vars(pforce).items() if k.startswith("FIN_")} == set(run._TXT_FINISH))
    check("the library's outcome words are all covered by the flow", {v for k, v in vars(pforce).items() if k.startswith("OUT_")} == set(run._TXT_OUTCOME))

    for exc, label in ((papi.PersonalKeyError(f"key problem {KEY}"), "a stop error"), (papi.PersonalApiError(f"request problem {KEY}"), "a request error")):
        _fresh()
        redact.register_secret(KEY, "PFR_KEY")
        api = _new_api(connect_error=exc)
        r = _preview([D1], api)
        check(f"{label} of connect() whose text holds a registered secret: the message holds the label, never the secret",
              KEY not in r.ret["message"] and "[PFR_KEY]" in r.ret["message"] and KEY not in _text() + "\n".join(r.lines))
    redact.clear_secrets()

    # ════════════════════════════════════════════════════════
    section("P6f-1.17 the real keyring was never touched")
    check("no use of keyring in the whole run", KEYRING_USED == [])

summary()
