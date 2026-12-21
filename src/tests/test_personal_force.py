#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_personal_force.py — garmin_personal_force (the Personal Force-Refetch: phase 1 the preview, block P5c-1, phase 2 the commit, block P5c-2b; v1.7.9.6)

Run from the project folder:
    python tests/test_personal_force.py

preview() fetches days again into memory, compares them with the stored Personal days and WRITES NOTHING. commit() writes the
confirmed days through the sole writers, with a way back; it is tested here with the real writers, the real quality log and the
real summary in an isolated archive (stand-ins only where a failure has to be made). No network, no real
key, no real keyring: it is driven with a scripted stand-in for the access module (fetch_day(name, date) -> (status, data), the
shape of the real one). Everything runs in an isolated temp folder with synthetic days; the values are chosen so that a mutant
that swaps or drops a rule cannot pass by chance. Shared setup lives in gla_testenv.py.
"""

import ast
import copy
import json
import logging
import pathlib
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

import garmin_force_refetch as ffr  # noqa: E402
import garmin_personal_adapter as ad  # noqa: E402
import garmin_personal_api as papi  # noqa: E402
import garmin_personal_day as pd  # noqa: E402
import garmin_personal_finish as fin  # noqa: E402
import garmin_personal_lock as plock  # noqa: E402
import garmin_personal_force as pf  # noqa: E402
import garmin_personal_orchestrator as orch  # noqa: E402
import garmin_personal_writer as pw  # noqa: E402
import garmin_quality as quality  # noqa: E402
import garmin_writer as gw  # noqa: E402

D1, D2, D3 = "2026-12-01", "2026-12-02", "2026-12-03"
TODAY = date(2026, 12, 10)
SENTINEL = "SENTINEL-VALUE-DO-NOT-LEAK-5b8e"
ENTRY_KEYS = {"date", "error", "prior_state", "had_prior_data", "quality_before", "quality_after", "fields_changed",
              "failed_endpoints", "writable", "_responses", "_raw"}


# ════════════════════════════════════════════════════════
#  Synthetic answers and stand-ins
# ════════════════════════════════════════════════════════

def _summary(day, steps):
    """A dailysummaries_v2 answer with the day's entry."""
    return {"data": [{"calendarDate": day, "movement": {"steps": {"value": steps}}}]}


def _rich(day=D1, steps=4321, hr=3, spo2=95, tag=SENTINEL):
    """Answers for all 8 endpoints (heart rate values: label "high"); one value carries the sentinel."""
    return {
        "sleep_day": {"sleepTimeSeconds": 27000},
        "heartrate_day": {"heartRateValues": [[1000 + i, 60 + i] for i in range(hr)]},
        "hrv_day": {"hrvSummary": {"lastNightAvg": 41, "tag": tag}},
        "spo2_day": {"averageSpO2": spo2},
        "dailysummaries_v2": _summary(day, steps),
        "body_battery": [{"charged": 33}],
        "activities_search": [{"activityId": 7}],
        "maxmet_daily": [{"vo2": 51}],
    }


def _standard(day=D1, steps=2222):
    """Only the daily summary: the label is "standard"."""
    return {"dailysummaries_v2": _summary(day, steps)}


class FakeApi:
    """fetch_day(name, day) -> (status, data) from a script: a value, None (no content) or an exception to raise.
    `on_day` maps an ISO day to its own script; an item that is a list is consumed one entry per call."""
    def __init__(self, script=None, on_day=None):
        self.script = dict(script or {})
        self.on_day = dict(on_day or {})
        self.calls = []

    def fetch_day(self, name, day):
        self.calls.append((name, day.isoformat()))
        script = self.on_day.get(day.isoformat(), self.script)
        item = script.get(name)
        if isinstance(item, BaseException):
            raise item
        return (204, None) if item is None else (200, item)

    def days(self):
        return sorted({c[1] for c in self.calls})

    def names(self):
        return [c[0] for c in self.calls]


class _Cap(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


def _capture(fn):
    """(result, joined log text of the preview module) of fn(). Logging is off in the suite; on for the call only."""
    cap = _Cap()
    lg = logging.getLogger("garmin_personal_force")
    old, disabled = lg.level, logging.root.manager.disable
    logging.disable(logging.NOTSET)
    lg.setLevel(logging.DEBUG)
    lg.addHandler(cap)
    try:
        result = fn()
    finally:
        lg.removeHandler(cap)
        lg.setLevel(old)
        logging.disable(disabled)
    return result, "\n".join(cap.lines)


def _tree(root):
    """Every file under root: relative path -> (bytes, mtime_ns); folders too (so a created folder shows). The lock file of
    the Personal store (P6c-2, an empty file that every commit with a day to write makes) is left out: its own checks are in
    P6c-2.1; all the other checks here are about what a commit changes in the store."""
    out = {}
    if not root.exists():
        return out
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if p.name == cfg.PERSONAL_LOCK_FILE_NAME and p.is_file():
            continue
        out[rel] = (p.read_bytes(), p.stat().st_mtime_ns) if p.is_file() else ("dir", 0)
    return out


def _entries(out):
    return {e["date"]: e for e in out["results"]}


with _isolated_log_env("personal_force") as base, _cfg_values(
        PERSONAL_DIR=base / "personal", PERSONAL_RAW_DIR=base / "personal" / "raw",
        PERSONAL_SOURCE_DIR=base / "personal" / "source",
        FORCE_REFETCH_BACKUP_DIR=base / "backup" / "force_refetch"):

    def _fresh():
        shutil.rmtree(cfg.PERSONAL_DIR, ignore_errors=True)

    def _store(day=D1, **kw):
        """A stored day, made through the real store like a Personal run does."""
        responses = _rich(day, **kw)
        raw = ad.build_raw(day, responses)
        word = pw.write_day(day, responses, raw)
        assert word == pw.WRITTEN, word
        return raw

    def _raw_file(day=D1):
        return pw.day_file_path("raw", day)

    def _source_file(day=D1):
        return pw.day_file_path("source", day)

    def _pv(api, days, **kw):
        kw.setdefault("today", TODAY)
        return pf.preview(api, days, **kw)

    # ════════════════════════════════════════════════════════
    section("P5c-1.1 names, stop words and rules held against the Personal run")
    check("error words", (pf.ERR_INVALID_DAY, pf.ERR_UNREADABLE, pf.ERR_NEWER, pf.ERR_ENDPOINTS, pf.ERR_OTHER)
          == ("invalid_day", "stored_unreadable", "stored_newer_schema", "endpoints_failed", "error"))
    check("the stop words are those of the Personal run", pf._STOP_REASONS == orch._STOP_REASONS)
    check("the four stop words", [w for _c, w in pf._STOP_REASONS] == ["key", "rate_limit", "auth", "budget"])
    check("the writable labels are those of the Personal day step", pf._WRITABLE == pd._WRITABLE == ("high", "standard"))
    check("the public function is preview", callable(pf.preview))

    # ════════════════════════════════════════════════════════
    section("P5c-1.2 arguments")
    for bad in ("2026-12-01", b"2026-12-01", None, {"2026-12-01": 1}, {"2026-12-01"}, 5, iter([D1])):
        api = FakeApi(_rich())
        try:
            pf.preview(api, bad, today=TODAY)
            raised = None
        except ValueError as e:
            raised = str(e)
        check(f"days of type {type(bad).__name__} is a ValueError with the fixed text, no call",
              raised == pf._TXT_BAD_DAYS and api.calls == [])
    _fresh()
    api = FakeApi(_rich())
    out = _pv(api, [])
    check("an empty list: no result, no stop, no call", out == {"results": [], "stop_reason": None} and api.calls == [])
    out = _pv(api, ())
    check("an empty tuple is the same", out == {"results": [], "stop_reason": None} and api.calls == [])

    # ════════════════════════════════════════════════════════
    section("P5c-1.3 a day that the store does not hold")
    _fresh()
    api = FakeApi(_rich())
    out = _pv(api, [D1])
    e = out["results"][0]
    check("one entry, no stop", len(out["results"]) == 1 and out["stop_reason"] is None)
    check("the entry has exactly the documented keys", set(e) == ENTRY_KEYS)
    check("date and no error", e["date"] == D1 and e["error"] is None)
    check("prior_state missing, no prior data, quality_before failed", (e["prior_state"], e["had_prior_data"], e["quality_before"])
          == ("missing", False, "failed"))
    check("quality_after high, writable", e["quality_after"] == "high" and e["writable"] is True)
    check("nothing to compare: no changed field", e["fields_changed"] == [] and e["failed_endpoints"] == [])
    check("the 8 endpoints of the Personal run, in its order, one call each", api.names() == list(pd.DAY_ENDPOINTS))
    check("every call is for the day asked", api.days() == [D1])
    check("_responses are the fetched answers", e["_responses"] == _rich())
    check("_raw is the raw day of the adapter", e["_raw"] == ad.build_raw(D1, _rich()))
    check("a preview creates no file of the store", not cfg.PERSONAL_DIR.exists())

    # ════════════════════════════════════════════════════════
    section("P5c-1.4 a stored day: same, changed, smaller")
    _fresh()
    stored = _store(D1)
    out = _pv(FakeApi(_rich()), [D1])
    e = out["results"][0]
    check("same answers: prior ok, prior data", (e["prior_state"], e["had_prior_data"]) == ("ok", True))
    check("same answers: no field changed, same label", e["fields_changed"] == [] and e["quality_before"] == e["quality_after"] == "high")
    check("same answers: writable", e["writable"] is True)
    out = _pv(FakeApi(_rich(steps=9999)), [D1])
    e = out["results"][0]
    check("other steps: fields_changed is what compare_source_fields says on the two raw days",
          e["fields_changed"] == quality.compare_source_fields(stored, ad.build_raw(D1, _rich(steps=9999))) and e["fields_changed"] != [])
    check("other steps: heart rate and spo2 are not among them", "heart_rates" not in e["fields_changed"] and "spo2" not in e["fields_changed"])
    out = _pv(FakeApi(_rich(spo2=88)), [D1])
    e = out["results"][0]
    check("other spo2: spo2 is the changed field, the steps are not", "spo2" in e["fields_changed"] and "stats" not in e["fields_changed"])
    check("changed fields come in the order of KNOWN_FIELDS", e["fields_changed"] == sorted(e["fields_changed"], key=quality.KNOWN_FIELDS.index))
    out = _pv(FakeApi(_rich(hr=1)), [D1])
    e = out["results"][0]
    check("fewer values than stored: the preview does not apply the rule of the store, the day is writable",
          e["writable"] is True and "heart_rates" in e["fields_changed"])
    out = _pv(FakeApi(_standard()), [D1])
    e = out["results"][0]
    check("a thinner day: quality_before high, quality_after standard, writable", (e["quality_before"], e["quality_after"], e["writable"])
          == ("high", "standard", True))
    # the judging works on copies: a normaliser that changes the dict it is given must change neither side of the comparison
    real_normalize = pf.normalizer.normalize

    def _mutating_normalize(raw, source="api"):
        if isinstance(raw, dict):
            raw["stats"] = {"changed by the spy": True}
        return real_normalize(raw, source=source)

    with patch.object(pf.normalizer, "normalize", side_effect=_mutating_normalize):
        e = _pv(FakeApi(_rich()), [D1])["results"][0]
    check("a normaliser that changes its input: the stored day and the new day are judged on copies, nothing changed",
          e["fields_changed"] == [] and e["_raw"] == ad.build_raw(D1, _rich()))

    # ════════════════════════════════════════════════════════
    section("P5c-1.5 a damaged stored day")
    _fresh()
    _store(D1)
    _raw_file().write_bytes(b"{ this is not json")
    api = FakeApi(_rich())
    e = _pv(api, [D1])["results"][0]
    check("damaged raw file, source ok: prior damaged, prior data, fetched", (e["prior_state"], e["had_prior_data"]) == ("damaged", True)
          and api.names() == list(pd.DAY_ENDPOINTS))
    check("damaged: nothing to compare against, quality_before failed, writable", e["fields_changed"] == []
          and e["quality_before"] == "failed" and e["writable"] is True)
    _source_file().write_bytes(b"[1, 2]")
    e = _pv(FakeApi(_rich()), [D1])["results"][0]
    check("both files damaged: no prior data", (e["prior_state"], e["had_prior_data"]) == ("damaged", False) and e["writable"] is True)
    _raw_file().unlink()
    e = _pv(FakeApi(_rich()), [D1])["results"][0]
    check("raw missing, source damaged: damaged", e["prior_state"] == "damaged" and e["writable"] is True)

    # ════════════════════════════════════════════════════════
    section("P5c-1.6 a stored day that cannot be read (I/O)")
    _fresh()
    _store(D1)
    real_read = pathlib.Path.read_text

    def _read_text(self, *a, **kw):
        if self.name.startswith(cfg.PERSONAL_FILE_PREFIX):
            raise PermissionError("denied by the test")
        return real_read(self, *a, **kw)

    api = FakeApi(_rich())
    with patch.object(pathlib.Path, "read_text", autospec=True, side_effect=_read_text):
        e = _pv(api, [D1])["results"][0]
    check("unreadable raw file: error stored_unreadable, nothing fetched", e["error"] == pf.ERR_UNREADABLE and api.calls == [])
    check("unreadable: not writable, no data carried", e["writable"] is False and e["_responses"] is None and e["_raw"] is None)
    check("unreadable: prior_state unreadable", e["prior_state"] == "unreadable")

    def _read_source(self, *a, **kw):
        if self.name.startswith(cfg.PERSONAL_SOURCE_FILE_PREFIX):
            raise PermissionError("denied by the test")
        return real_read(self, *a, **kw)

    api = FakeApi(_rich())
    with patch.object(pathlib.Path, "read_text", autospec=True, side_effect=_read_source):
        e = _pv(api, [D1])["results"][0]
    check("unreadable source file alone stops the day as well", e["error"] == pf.ERR_UNREADABLE and api.calls == [])

    # ════════════════════════════════════════════════════════
    section("P5c-1.7 a stored day of a newer schema")
    for which in ("raw", "source"):
        _fresh()
        _store(D1)
        path = pw.day_file_path(which, D1)
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc["schema_version"] = pw.PERSONAL_SCHEMA_VERSION + 1
        path.write_text(json.dumps(doc), encoding="utf-8")
        before = path.read_bytes()
        api = FakeApi(_rich())
        e = _pv(api, [D1])["results"][0]
        check(f"newer {which} file: error stored_newer_schema, nothing fetched", e["error"] == pf.ERR_NEWER and api.calls == [])
        check(f"newer {which} file: prior data counts, not writable", e["had_prior_data"] is True and e["writable"] is False
              and e["prior_state"] == "newer")
        # the rule is the store's: a forced write of the same day keeps the file (so the 8 calls would be wasted)
        word = pw.force_write_day(D1, _rich(), ad.build_raw(D1, _rich()))
        check(f"newer {which} file: the store keeps it also forced (the preview rule holds against the store)",
              word == pw.KEPT and path.read_bytes() == before)

    # ════════════════════════════════════════════════════════
    section("P5c-1.8 endpoints that failed, a label that is failed")
    _fresh()
    _store(D1)
    broken = _rich()
    broken["spo2_day"] = papi.PersonalRequestError("The Personal API answered with HTTP 500", 500)
    broken["hrv_day"] = papi.PersonalTruncatedError("cut off")
    e = _pv(FakeApi(broken), [D1])["results"][0]
    check("two endpoints failed: error endpoints_failed", e["error"] == pf.ERR_ENDPOINTS)
    check("the failed names, in the order of the run", e["failed_endpoints"] == ["hrv_day", "spo2_day"])
    check("not writable, nothing compared, no data carried", e["writable"] is False and e["fields_changed"] == []
          and e["quality_after"] is None and e["_responses"] is None and e["_raw"] is None)
    check("the stored state is still reported", (e["prior_state"], e["had_prior_data"]) == ("ok", True))
    e["failed_endpoints"].append("x")
    e2 = _pv(FakeApi(broken), [D1])["results"][0]
    check("failed_endpoints is a new list each time", e2["failed_endpoints"] == ["hrv_day", "spo2_day"])
    api = FakeApi({})
    e = _pv(api, [D1])["results"][0]
    check("all 8 answers empty: label failed, no error", e["error"] is None and e["quality_after"] == "failed" and api.names() == list(pd.DAY_ENDPOINTS))
    check("label failed is not writable and carries no data", e["writable"] is False and e["_responses"] is None and e["_raw"] is None)
    check("label failed: the fields that would go are still shown", e["fields_changed"] != [])

    # ════════════════════════════════════════════════════════
    section("P5c-1.9 the days, their order, invalid days, a day twice")
    _fresh()
    api = FakeApi(on_day={D1: _rich(D1), D2: _rich(D2, steps=5555), D3: _standard(D3)})
    out = _pv(api, [D3, D1, D2])
    check("the entries are in the order given", [e["date"] for e in out["results"]] == [D3, D1, D2])
    check("the days were called in the order given", [c[1] for c in api.calls][::8] == [D3, D1, D2])
    check("each day has its own answers", [e["quality_after"] for e in out["results"]] == ["standard", "high", "high"])
    api = FakeApi(_rich())
    out = _pv(api, [D1, D1, D1])
    check("a day listed twice is handled once", len(out["results"]) == 1 and len(api.calls) == 8)
    api = FakeApi(_rich())
    bad = ["2026-13-45", "abc", TODAY.isoformat(), "2026-12-11", "", "２０２６-12-01", 20261201, None]
    out = _pv(api, bad + [D1])
    errs = [e["error"] for e in out["results"]]
    check("every invalid day is an entry with invalid_day and nothing is fetched for it", errs[:len(bad)] == [pf.ERR_INVALID_DAY] * len(bad))
    check("a valid day after them is handled", out["results"][-1]["date"] == D1 and out["results"][-1]["error"] is None and len(api.calls) == 8)
    check("the date of a text item is kept, of another item it is empty", [e["date"] for e in out["results"][:len(bad)]]
          == ["2026-13-45", "abc", TODAY.isoformat(), "2026-12-11", "", "２０２６-12-01", "", ""])
    check("an invalid entry is complete and not writable", set(out["results"][0]) == ENTRY_KEYS and out["results"][0]["writable"] is False)
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    api = FakeApi(_rich(yesterday))
    out = pf.preview(api, [yesterday])
    check("without `today` the real today is used", out["results"][0]["error"] is None and len(api.calls) == 8)

    # ════════════════════════════════════════════════════════
    section("P5c-1.10 a stop of the access module")
    for exc_class, word in ((papi.PersonalKeyError, "key"), (papi.PersonalRateLimited, "rate_limit"),
                            (papi.PersonalAuthError, "auth"), (papi.PersonalBudgetExhausted, "budget"),
                            (papi.PersonalStopError, "stop")):
        _fresh()
        api = FakeApi(on_day={D1: _rich(D1), D2: {**_rich(D2), "heartrate_day": exc_class("stop test", 429)}, D3: _rich(D3)})
        out = _pv(api, [D1, D2, D3])
        check(f"{exc_class.__name__}: stop_reason {word}", out["stop_reason"] == word)
        check(f"{exc_class.__name__}: the day before stays, the day on which it came has no entry, the next is not called",
              [e["date"] for e in out["results"]] == [D1] and api.days() == [D1, D2])
    api = FakeApi(on_day={D1: {**_rich(D1), "sleep_day": papi.PersonalRateLimited("first call", 429)}})
    out = _pv(api, [D1, D2])
    check("a stop on the very first call: no entry, one call", out == {"results": [], "stop_reason": "rate_limit"} and len(api.calls) == 1)

    # ════════════════════════════════════════════════════════
    section("P5c-1.11 the user stops, another error of a day")
    asked = []

    def _stop_after(n):
        def stop():
            asked.append(1)
            return len(asked) > n
        return stop

    api = FakeApi(_rich())
    out = _pv(api, [D1, D2, D3], should_stop=_stop_after(1))
    check("should_stop is asked before every day, a True ends it with stop_reason user",
          out["stop_reason"] == "user" and [e["date"] for e in out["results"]] == [D1] and len(asked) == 2)
    api = FakeApi(_rich())
    out = _pv(api, [D1, D2], should_stop=lambda: True)
    check("stopped before the first day: nothing fetched, no entry", out == {"results": [], "stop_reason": "user"} and api.calls == [])
    api = FakeApi(_rich())
    out = _pv(api, [D1], should_stop=lambda: False)
    check("a stop check that says False changes nothing", out["stop_reason"] is None and len(out["results"]) == 1)
    api = FakeApi(on_day={D1: {**_rich(D1), "body_battery": RuntimeError(f"boom {SENTINEL}")}, D2: _rich(D2)})
    out, text = _capture(lambda: _pv(api, [D1, D2]))
    ed = _entries(out)
    check("another exception of a day: error, no data, the next day goes on", ed[D1]["error"] == pf.ERR_OTHER and ed[D1]["writable"] is False
          and ed[D2]["error"] is None and out["stop_reason"] is None)
    check("the log names the type of the exception and not its text", "RuntimeError" in text and SENTINEL not in text and "boom" not in text)

    # ════════════════════════════════════════════════════════
    section("P5c-1.12 the preview changes nothing")
    _fresh()
    _store(D1)
    _store(D2, steps=777)
    _raw_file(D2).write_bytes(b"not json")
    cfg.QUALITY_LOG_FILE.write_text(json.dumps({"days": []}), encoding="utf-8")
    (cfg.SUMMARY_DIR).mkdir(parents=True, exist_ok=True)
    (cfg.SUMMARY_DIR / "garmin_2026-12-01.json").write_text("{}", encoding="utf-8")
    cfg.PERSONAL_DIR.joinpath(cfg.PERSONAL_EMPTY_FILE_NAME).write_text(json.dumps({"schema_version": 1, "days": {D3: 2}}), encoding="utf-8")
    snapshot = _tree(base)
    api = FakeApi(on_day={D1: _rich(D1, steps=1), D2: _rich(D2), D3: {}})
    out = _pv(api, [D1, D2, D3, "bad"])
    check("the scenario made entries of different kinds", [e["error"] for e in out["results"]] == [None, None, None, pf.ERR_INVALID_DAY])
    check("every file under the test archive (bytes and modification time) and every folder is as before", _tree(base) == snapshot)
    check("no file was added anywhere, the counter of the empty day is untouched", set(_tree(base)) == set(snapshot))

    # ════════════════════════════════════════════════════════
    section("P5c-1.13 no value, no key in the log; the module only reads")
    _fresh()
    _store(D1)
    api = FakeApi(on_day={D1: _rich(D1, steps=424242, spo2=91)})
    out, text = _capture(lambda: _pv(api, [D1, "bad"]))
    check("the log of a preview has lines", "Personal Force-Refetch preview" in text)
    check("no sentinel, no value of a day in the log", SENTINEL not in text and "424242" not in text and "27000" not in text)
    entry = {k: v for k, v in out["results"][0].items() if k not in ("_responses", "_raw")}
    check("the entry outside _responses and _raw holds no value of a day", SENTINEL not in json.dumps(entry) and "424242" not in json.dumps(entry))
    tree = ast.parse(open(pf.__file__, "rb").read().decode("utf-8"))
    read_only_functions = {"preview", "_stop_reason", "_entry", "_newer", "_read_stored", "_label_of", "_preview_day"}
    found = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in read_only_functions]
    check("all the functions of the preview were found", {n.name for n in found} == read_only_functions)
    names = set()
    for fn in found:
        names |= {n.id for n in ast.walk(fn) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(fn) if isinstance(n, ast.Attribute)}
    forbidden = {"write_day", "force_write_day", "import_day_file", "restore_personal_day_file", "import_empty_answers",
                 "record_empty_answer", "reset_empty_answer", "rebuild_summary", "apply_personal", "record_attempt",
                 "record_personal_days", "record_personal_entries", "write_atomic", "write_text", "write_bytes", "unlink",
                 "mkdir", "rmtree", "open", "replace", "rename", "snapshot_personal", "restore_personal", "snapshot_summary",
                 "restore_summary", "commit", "finish_days", "restore_day_files"}
    check("the functions of the preview name no function that writes", not (names & forbidden))
    check("the module is not named by the store's writer-only guard list", "garmin_personal_force.py" in
          open(pathlib.Path(pw.__file__).parent.parent / "tests" / "test_static.py", "rb").read().decode("utf-8"))

    # ════════════════════════════════════════════════════════
    #  Phase 2: commit() and finish_days() (P5c-2b)
    # ════════════════════════════════════════════════════════
    OLD_STEPS, NEW_STEPS = 555002, 777001
    LOGS = []                                   # the text of every commit log of this run: no value of a day may stand in it

    def _qentry(day, **extra):
        e = {"date": day, "quality": "high", "reason": "x", "write": True, "source": "api", "recheck": False, "attempts": 0,
             "last_checked": "2020-01-01", "last_attempt": None, "device_id": None, "device_name": "", "fields": {"steps": "high"}}
        e.update(extra)
        return e

    def _put_qlog(*entries):
        cfg.QUALITY_LOG_FILE.write_text(json.dumps({"first_day": "2019-01-01", "devices": [], "days": list(entries)}), encoding="utf-8")

    def _remove(p):
        if p.is_file():
            p.unlink()
        else:
            shutil.rmtree(p, ignore_errors=True)

    def _reset_all():
        for p in (cfg.PERSONAL_DIR, cfg.SUMMARY_DIR, cfg.RAW_DIR, cfg.FORCE_REFETCH_BACKUP_DIR):
            _remove(p)
        if cfg.QUALITY_LOG_FILE.exists():
            cfg.QUALITY_LOG_FILE.unlink()

    def _old_day(day, steps=OLD_STEPS, counter=0, summary=True):
        _store(day, steps=steps)
        if summary:
            assert gw.rebuild_summary(day), "the test summary could not be built"
        for _ in range(counter):
            pw.record_empty_answer(day)

    def _sum_file(day):
        return cfg.SUMMARY_DIR / f"garmin_{day}.json"

    def _world():
        return {"personal": _tree(cfg.PERSONAL_DIR), "summary": _tree(cfg.SUMMARY_DIR), "raw": _tree(cfg.RAW_DIR),
                "backup": _tree(cfg.FORCE_REFETCH_BACKUP_DIR), "log": _tree(cfg.LOG_DIR)}

    def _without(world, *keys):
        return {k: v for k, v in world.items() if k not in keys}

    def _bytes_of(world):
        return {part: {k: (v[0] if isinstance(v, tuple) else v) for k, v in files.items()} for part, files in world.items()}

    def _pv_new(days, steps=NEW_STEPS):
        return _pv(FakeApi(on_day={d: _rich(d, steps=steps) for d in days}), days)

    def _commit(results, confirmed):
        out, text = _capture(lambda: pf.commit(results, confirmed))
        LOGS.append(text)
        return out, text

    def _qdays():
        return {e["date"]: e for e in quality._load_quality_log()["days"] if "date" in e}

    def _raises(fn, *args):
        try:
            fn(*args)
            return None
        except ValueError as e:
            return str(e)

    def _backup_bytes():
        return sorted(p.read_bytes() for p in cfg.FORCE_REFETCH_BACKUP_DIR.rglob("*") if p.is_file())

    def _outcomes(out):
        return [(e["date"], e["outcome"]) for e in out["results"]]

    ENTRY_OUT_KEYS = {"date", "outcome", "written", "snapshot", "restore", "counter_unwritable"}

    # ════════════════════════════════════════════════════════
    section("P5c-2b.1 names, words and arguments")
    check("the words of a day", (pf.OUT_COMMITTED, pf.OUT_REJECTED, pf.OUT_NOT_WRITABLE, pf.OUT_NOT_IN_PREVIEW, pf.OUT_NO_SNAPSHOT,
                                  pf.OUT_LOG_NOT_USABLE, pf.OUT_KEPT, pf.OUT_WRITE_FAILED, pf.OUT_SUMMARY_FAILED, pf.OUT_ERROR)
          == ("committed", "rejected", "not_writable", "not_in_preview", "no_snapshot", "log_not_usable", "kept", "write_failed",
              "summary_failed", "error"))
    check("the reasons of the finish", (pf.FIN_LOG_NOT_USABLE, pf.FIN_SAVE_FAILED, pf.FIN_ERROR) == ("log_not_usable", "save_failed", "error"))
    check("the public functions", callable(pf.commit) and callable(pf.finish_days))
    check("the words of the store are those the commit reads", (pw.KEPT, pw.FAILED, pw.WRITTEN, pw.UNCHANGED) == ("kept", "failed", "written", "unchanged"))
    _reset_all()
    _old_day(D1)
    _put_qlog(_qentry(D1))
    pv = _pv_new([D1])
    world = _world()
    with patch.object(pw, "force_write_day", wraps=pw.force_write_day) as m_write, \
            patch.object(ffr, "snapshot_personal", wraps=ffr.snapshot_personal) as m_snap, \
            patch.object(quality, "_load_quality_log", wraps=quality._load_quality_log) as m_load:
        for bad in ("x", None, {D1: 1}, 5, iter([{"date": D1}]), [None], ["x"], [{"x": 1}], [{"date": None}], [{"date": 5}],
                    [{"date": D1}, {"date": D1}], [{"date": D1, "writable": True}, {"date": D1, "writable": False}]):
            check(f"results {type(bad).__name__} {str(bad)[:34]!r}: a ValueError with the fixed text",
                  _raises(pf.commit, bad, [D1]) == pf._TXT_BAD_RESULTS)
        for bad in (D1, None, {D1: 1}, 5, [5], {D1, 5}, (x for x in [D1]), b"2026-12-01", [D1, None]):
            check(f"confirmed {type(bad).__name__} {str(bad)[:30]!r}: a ValueError with the fixed text",
                  _raises(pf.commit, pv["results"], bad) == pf._TXT_BAD_CONFIRMED)
        check("a wrong argument touched nothing: no call of a writer, no look at the log", m_write.call_count == 0
              and m_snap.call_count == 0 and m_load.call_count == 0)
    check("a wrong argument changed no file", _world() == world)
    check("every entry of the preview may stand twice if it is not a calendar day (invalid entries)",
          _raises(pf.commit, [{"date": "bad"}, {"date": "bad"}, {"date": ""}, {"date": ""}], []) is None)
    for bad in (D1, None, [5], ["2026-13-01"], ["x"], [D1, None], {D1: 1}, (x for x in [D1]), [20261201]):
        check(f"finish_days {type(bad).__name__} {str(bad)[:30]!r}: a ValueError with the fixed text",
              _raises(pf.finish_days, bad) == pf._TXT_BAD_FINISH_DAYS)

    # ════════════════════════════════════════════════════════
    section("P5c-2b.2 the way of a confirmed day: store, summary, counter, quality log, safety copies")
    _reset_all()
    _old_day(D1, counter=2)
    _old_day(D2, steps=OLD_STEPS + 1, counter=1)
    _old_day(D3)
    _put_qlog(_qentry(D1), _qentry(D2, source="bulk"), _qentry(D3))
    old_raw1, old_src1, old_sum1 = _raw_file(D1).read_bytes(), _source_file(D1).read_bytes(), _sum_file(D1).read_bytes()
    pv = _pv_new([D1, D2])
    pv_before = copy.deepcopy(pv)
    world = _world()
    q_before = quality._load_quality_log()
    out, text = _commit(pv["results"], [D1])
    e1 = out["results"][0]
    check("the outcomes: the confirmed day is committed, the other one rejected", _outcomes(out) == [(D1, "committed"), (D2, "rejected")])
    check("every entry has all its keys", all(set(e) == ENTRY_OUT_KEYS for e in out["results"]))
    check("the committed day: the word of the store, no way back, the counter was written", e1["written"] == pw.WRITTEN
          and e1["restore"] is None and e1["counter_unwritable"] is False)
    check("the rejected day has no word, no copy, no way back", out["results"][1]["written"] is None and out["results"][1]["snapshot"] is None
          and out["results"][1]["restore"] is None)
    check("both safety copies were made (silo files and summary)", e1["snapshot"]["personal"]["raw"] == "copied"
          and e1["snapshot"]["personal"]["source"] == "copied" and e1["snapshot"]["summary"]["summary"] == "copied")
    check("the raw file of the silo holds the new values and not the old ones", str(NEW_STEPS).encode() in _raw_file(D1).read_bytes()
          and str(OLD_STEPS).encode() not in _raw_file(D1).read_bytes())
    check("the source file of the silo is new", _source_file(D1).read_bytes() != old_src1)
    check("the summary is new", _sum_file(D1).read_bytes() != old_sum1 and str(NEW_STEPS).encode() in _sum_file(D1).read_bytes())
    check("the safety copies are the three files as they were, byte for byte", _backup_bytes() == sorted([old_raw1, old_src1, old_sum1]))
    answers = pw.load_empty_answers()
    check("the counter of the day is gone, the counter of the other day stays", answers.get(D1) is None and answers.get(D2) == {"empty_answers": 1})
    after = _world()
    keep = lambda w, key: {k: v for k, v in w[key].items() if D2 in k or D3 in k}      # noqa: E731
    check("the files of the other days are as before (bytes and modification time): silo and summary",
          keep(after, "personal") == keep(world, "personal") and keep(after, "summary") == keep(world, "summary")
          and {k for k in keep(world, "personal")} != set())
    q_after = quality._load_quality_log()
    strip = lambda e: {k: v for k, v in e.items() if k not in ("personal", "last_checked")}    # noqa: E731
    qb, qa = {e["date"]: e for e in q_before["days"]}, {e["date"]: e for e in q_after["days"]}
    check("the quality log: the day got its mark and a new last_checked", isinstance(qa[D1].get("personal"), dict)
          and qa[D1].get("personal", {}).get("fetched") and qa[D1]["last_checked"] != "2020-01-01")
    check("the entry of the day is not relabelled, only the mark and last_checked are new", strip(qa[D1]) == strip(qb[D1]))
    check("the other entries, first_day and devices of the log are as before", qa[D2] == qb[D2] and qa[D3] == qb[D3]
          and q_after["first_day"] == q_before["first_day"] and q_after["devices"] == q_before["devices"] and len(qa) == 3)
    fin_out = out["finish"]
    check("the finish: ran once for the one day, saved, changed, no reason", fin_out["ran"] is True and fin_out["days"] == [D1]
          and fin_out["saved"] is True and fin_out["changed"] is True and fin_out["reason"] is None
          and isinstance(fin_out["counts"], dict) and fin_out["counts"]["failed_days"] == 0)
    check("commit() does not change the list it was given", pv == pv_before)
    check("QUALITY_LOCK is free after the commit", quality.QUALITY_LOCK.acquire(blocking=False) and (quality.QUALITY_LOCK.release() or True))
    check("the log of the commit tells the day and the word and is quiet about everything else",
          D1 in text and "committed" in text and "check the day by hand" not in text)

    # ════════════════════════════════════════════════════════
    section("P5c-2b.3 rejected, not writable, not in the preview")
    _reset_all()
    for d in (D1, D2, D3):
        _old_day(d)
    _put_qlog(_qentry(D1), _qentry(D2), _qentry(D3))
    pv = _pv_new([D1, D2, D3])
    res = copy.deepcopy(pv["results"])
    res[1]["writable"] = False
    res.append({"date": "bad", "error": "invalid_day", "writable": False})
    res.append({"date": "", "error": "invalid_day", "writable": False})
    world = _world()
    out, text = _commit(res, [D1, D2, "bad", "2026-12-30", "2026-12-29"])
    check("the outcomes in the order of the list, then the days that were not in it (sorted)",
          _outcomes(out) == [(D1, "committed"), (D2, "not_writable"), (D3, "rejected"), ("bad", "not_writable"), ("", "rejected"),
                             ("2026-12-29", "not_in_preview"), ("2026-12-30", "not_in_preview")])
    check("a day that is not a calendar day is never written", out["results"][3]["written"] is None)
    check("the finish is for the one written day only", out["finish"]["days"] == [D1])
    after = _world()
    check("the files of the days that were not committed are as before (bytes and modification time)",
          all(after["personal"].get(k) == v for k, v in world["personal"].items() if D1 not in k and "counter" not in k and "empty" not in k)
          and all(after["summary"].get(k) == v for k, v in world["summary"].items() if D1 not in k))
    check("and nothing was made for a day that was not in the list", not any("12-29" in k or "12-30" in k for w in after.values() for k in w))
    for what, mutate in (
            ("an error is set", lambda e: e.update(error="endpoints_failed")),
            ("writable is False", lambda e: e.update(writable=False)),
            ("writable is 1, not True", lambda e: e.update(writable=1)),
            ("_responses is not a dict", lambda e: e.update(_responses=None)),
            ("_raw is not a dict", lambda e: e.update(_raw=None)),
            ("the date of _raw is another day", lambda e: e["_raw"].update(date=D2)),
            ("_raw has no date", lambda e: e["_raw"].pop("date"))):
        _reset_all()
        _old_day(D1)
        _put_qlog(_qentry(D1))
        pv = _pv_new([D1])
        res = copy.deepcopy(pv["results"])
        mutate(res[0])
        world = _world()
        out, _t = _commit(res, [D1])
        check(f"a confirmed day where {what}: not_writable, nothing written, no look at the log", _outcomes(out) == [(D1, "not_writable")]
              and _world() == world and out["finish"]["ran"] is False and out["finish"]["reason"] is None)

    # ════════════════════════════════════════════════════════
    section("P5c-2b.4 no safety copy: nothing is written")
    BAD_SNAP = {"snapshotted": False, "had_prior_data": True}
    cases = [
        ("the copy of the summary failed", patch.object(ffr, "snapshot_summary", return_value=dict(BAD_SNAP, summary="failed"))),
        ("the copy of the raw file failed", patch.object(ffr, "snapshot_personal", return_value=dict(BAD_SNAP, raw="failed", source="copied"))),
        ("the copy of the source file failed", patch.object(ffr, "snapshot_personal", return_value=dict(BAD_SNAP, raw="copied", source="failed"))),
    ]
    for what, ctx in cases:
        _reset_all()
        _old_day(D1, counter=1)
        _put_qlog(_qentry(D1))
        pv = _pv_new([D1])
        world = _world()
        with ctx, patch.object(pw, "force_write_day", wraps=pw.force_write_day) as m_write:
            out, text = _commit(pv["results"], [D1])
            check(f"{what}: no_snapshot and the writer was not called", _outcomes(out) == [(D1, "no_snapshot")] and m_write.call_count == 0)
        check(f"{what}: silo, summary, counter and log are as before (a copy made before the failing one may exist), no finish",
              _without(_world(), "backup") == _without(world, "backup") and out["finish"]["ran"] is False
              and out["results"][0]["snapshot"] is not None and out["results"][0]["written"] is None)
    _reset_all()
    _old_day(D1, counter=1)
    _put_qlog(_qentry(D1))
    pv = _pv_new([D1])
    blocker = cfg.PERSONAL_DIR.parent / "blocker.txt"
    blocker.write_text("a file where a folder should be")
    world = _world()
    with _cfg_values(FORCE_REFETCH_BACKUP_DIR=blocker):
        out, text = _commit(pv["results"], [D1])
    check("a real failure (the folder of the copies is a file): no_snapshot, nothing written", _outcomes(out) == [(D1, "no_snapshot")]
          and _without(_world(), "backup") == _without(world, "backup") and blocker.read_text() == "a file where a folder should be")
    _reset_all()
    pv = _pv_new([D1])
    blocker.write_text("a file where a folder should be")
    with _cfg_values(FORCE_REFETCH_BACKUP_DIR=blocker):
        out, text = _commit(pv["results"], [D1])
    check("a day that held nothing needs no copy: 'absent' allows the write (the log does not exist: usable)",
          _outcomes(out) == [(D1, "committed")] and out["results"][0]["snapshot"]["personal"]["raw"] == "absent"
          and out["results"][0]["snapshot"]["summary"]["summary"] == "absent" and _raw_file(D1).exists() and _sum_file(D1).exists())

    # ════════════════════════════════════════════════════════
    section("P5c-2b.5 kept: the store holds a newer schema than the preview saw")
    _reset_all()
    _old_day(D1, counter=1)
    _put_qlog(_qentry(D1))
    pv = _pv_new([D1])
    doc = json.loads(_raw_file(D1).read_text(encoding="utf-8"))
    doc["schema_version"] = pw.PERSONAL_SCHEMA_VERSION + 1
    _raw_file(D1).write_text(json.dumps(doc), encoding="utf-8")
    world = _world()
    out, text = _commit(pv["results"], [D1])
    check("kept: the word and the outcome", _outcomes(out) == [(D1, "kept")] and out["results"][0]["written"] == pw.KEPT)
    check("kept: silo, summary, counter and log are as before (only the safety copies are new), no finish",
          _without(_world(), "backup") == _without(world, "backup") and out["finish"]["ran"] is False and out["results"][0]["restore"] is None)

    # ════════════════════════════════════════════════════════
    section("P5c-2b.6 the store breaks half way: back to the old files")
    def _half_write(day, responses, raw):
        _raw_file(day).write_bytes(b"{ half")
        _source_file(day).write_bytes(b"{ half")
        return pw.FAILED

    _reset_all()
    _old_day(D1, counter=1)
    _put_qlog(_qentry(D1))
    pv = _pv_new([D1])
    world = _world()
    old_raw1, old_src1 = _raw_file(D1).read_bytes(), _source_file(D1).read_bytes()
    with patch.object(pw, "force_write_day", side_effect=_half_write), \
            patch.object(gw, "rebuild_summary", wraps=gw.rebuild_summary) as m_sum:
        out, text = _commit(pv["results"], [D1])
    e1 = out["results"][0]
    check("write_failed", _outcomes(out) == [(D1, "write_failed")] and e1["written"] == pw.FAILED)
    check("the way back put the silo files back, byte for byte", _raw_file(D1).read_bytes() == old_raw1 and _source_file(D1).read_bytes() == old_src1
          and e1["restore"]["personal"]["restored"] is True)
    check("the summary was not asked for (no copy was needed, the writer made none)", e1["restore"]["summary"] is None and m_sum.call_count == 0)
    check("summary, counter and log are as before, no finish", _without(_world(), "backup", "personal") == _without(world, "backup", "personal")
          and pw.load_empty_answers().get(D1) == {"empty_answers": 1} and out["finish"]["ran"] is False)

    # ════════════════════════════════════════════════════════
    section("P5c-2b.7 the summary cannot be built: back to the old files, the counter stays")
    def _bad_rebuild(day):
        _sum_file(day).write_bytes(b"{ half")
        return False

    _reset_all()
    _old_day(D1, counter=1)
    _put_qlog(_qentry(D1))
    pv = _pv_new([D1])
    world = _world()
    old_raw1, old_src1, old_sum1 = _raw_file(D1).read_bytes(), _source_file(D1).read_bytes(), _sum_file(D1).read_bytes()
    with patch.object(gw, "rebuild_summary", side_effect=_bad_rebuild):
        out, text = _commit(pv["results"], [D1])
    e1 = out["results"][0]
    check("summary_failed (a stand-in that breaks the file and says False)", _outcomes(out) == [(D1, "summary_failed")]
          and e1["written"] in (pw.WRITTEN, pw.UNCHANGED))
    check("silo and summary are back, byte for byte", _raw_file(D1).read_bytes() == old_raw1 and _source_file(D1).read_bytes() == old_src1
          and _sum_file(D1).read_bytes() == old_sum1 and e1["restore"]["personal"]["restored"] is True
          and e1["restore"]["summary"]["restored"] is True)
    check("the counter was not touched, the log is as before, no finish", pw.load_empty_answers().get(D1) == {"empty_answers": 1}
          and _bytes_of(_without(_world(), "backup")) == _bytes_of(_without(world, "backup")) and out["finish"]["ran"] is False)
    _reset_all()
    _old_day(D1, counter=1)
    _put_qlog(_qentry(D1))
    pv = _pv_new([D1])
    cfg.RAW_DIR.mkdir(parents=True, exist_ok=True)
    (cfg.RAW_DIR / f"garmin_raw_{D1}.json").write_bytes(b"{ not json")
    old_raw1, old_sum1 = _raw_file(D1).read_bytes(), _sum_file(D1).read_bytes()
    out, text = _commit(pv["results"], [D1])
    e1 = out["results"][0]
    check("a real failure (the API raw file of the day cannot be read): summary_failed", _outcomes(out) == [(D1, "summary_failed")])
    check("the real failure: silo and summary are as before, the counter stays", _raw_file(D1).read_bytes() == old_raw1
          and _sum_file(D1).read_bytes() == old_sum1 and pw.load_empty_answers().get(D1) == {"empty_answers": 1})
    _reset_all()
    _old_day(D1, summary=False)
    _put_qlog(_qentry(D1))
    pv = _pv_new([D1])
    cfg.RAW_DIR.mkdir(parents=True, exist_ok=True)
    (cfg.RAW_DIR / f"garmin_raw_{D1}.json").write_bytes(b"{ not json")
    old_raw1 = _raw_file(D1).read_bytes()
    out, text = _commit(pv["results"], [D1])
    e1 = out["results"][0]
    check("a day without a summary: summary_failed, the silo is back, no summary was made, no way back asked for the summary",
          _outcomes(out) == [(D1, "summary_failed")] and _raw_file(D1).read_bytes() == old_raw1 and not _sum_file(D1).exists()
          and e1["restore"]["summary"] is None and e1["restore"]["personal"]["restored"] is True)

    # ════════════════════════════════════════════════════════
    section("P5c-2b.8 an unexpected exception of one day")
    real_fw, real_rb, real_reset, real_snap = pw.force_write_day, gw.rebuild_summary, pw.reset_empty_answer, ffr.snapshot_personal

    def _boom(*a, **k):
        raise RuntimeError("SENTINEL-BOOM")

    def _scene2(preview_days=(D1,)):
        _reset_all()
        _old_day(D1, counter=1)
        _old_day(D2, counter=1)
        _put_qlog(_qentry(D1), _qentry(D2))
        return _pv_new(list(preview_days))

    pv = _scene2()
    world = _world()
    with patch.object(ffr, "snapshot_personal", side_effect=_boom):
        out, text = _commit(pv["results"], [D1])
    check("the copy raises: error, nothing written, no way back was needed", _outcomes(out) == [(D1, "error")] and out["results"][0]["restore"] is None
          and _without(_world(), "backup") == _without(world, "backup") and out["finish"]["ran"] is False)
    pv = _scene2()
    old_raw1, old_src1 = _raw_file(D1).read_bytes(), _source_file(D1).read_bytes()
    def _fw_boom(day, responses, raw):
        _raw_file(day).write_bytes(b"{ half")
        raise RuntimeError("SENTINEL-BOOM")
    with patch.object(pw, "force_write_day", side_effect=_fw_boom):
        out, text = _commit(pv["results"], [D1])
    e1 = out["results"][0]
    check("the writer raises after a half write: error, the silo is back, the summary was not asked for", _outcomes(out) == [(D1, "error")]
          and _raw_file(D1).read_bytes() == old_raw1 and _source_file(D1).read_bytes() == old_src1
          and e1["restore"]["personal"]["restored"] is True and e1["restore"]["summary"] is None)
    pv = _scene2()
    old_raw1, old_sum1 = _raw_file(D1).read_bytes(), _sum_file(D1).read_bytes()
    with patch.object(gw, "rebuild_summary", side_effect=_boom):
        out, text = _commit(pv["results"], [D1])
    e1 = out["results"][0]
    check("the rebuild raises: error, silo and summary are back, the counter stays", _outcomes(out) == [(D1, "error")]
          and _raw_file(D1).read_bytes() == old_raw1 and _sum_file(D1).read_bytes() == old_sum1
          and e1["restore"]["personal"]["restored"] is True and e1["restore"]["summary"]["restored"] is True
          and pw.load_empty_answers().get(D1) == {"empty_answers": 1} and out["finish"]["ran"] is False)
    pv = _scene2()
    with patch.object(pw, "reset_empty_answer", side_effect=_boom):
        out, text = _commit(pv["results"], [D1])
    e1 = out["results"][0]
    check("the counter step raises after the summary: committed, the way back is NOT taken, a note", _outcomes(out) == [(D1, "committed")]
          and e1["counter_unwritable"] is True and e1["restore"] is None and str(NEW_STEPS).encode() in _raw_file(D1).read_bytes()
          and _sum_file(D1).read_bytes() != old_sum1 and out["finish"]["days"] == [D1])
    pv = _scene2((D1, D2))
    def _fw_one(day, responses, raw):
        if day == D1:
            raise RuntimeError("SENTINEL-BOOM")
        return real_fw(day, responses, raw)
    with patch.object(pw, "force_write_day", side_effect=_fw_one):
        out, text = _commit(pv["results"], [D1, D2])
    check("the exception of one day does not stop the other one", _outcomes(out) == [(D1, "error"), (D2, "committed")]
          and out["finish"]["days"] == [D2] and str(NEW_STEPS).encode() in _raw_file(D2).read_bytes())

    # ════════════════════════════════════════════════════════
    section("P5c-2b.9 the way back itself fails: said loudly, never silent")
    pv = _scene2()
    with patch.object(pw, "force_write_day", side_effect=_half_write), patch.object(ffr, "restore_personal", side_effect=_boom):
        out, text = _commit(pv["results"], [D1])
    check("restore_personal raises: write_failed, the way back is None, the log says to check by hand", _outcomes(out) == [(D1, "write_failed")]
          and out["results"][0]["restore"] == {"personal": None, "summary": None} and "check the day by hand" in text and "RuntimeError" in text)
    pv = _scene2()
    with patch.object(pw, "force_write_day", side_effect=_half_write), \
            patch.object(ffr, "restore_personal", return_value={"restored": False, "raw": "failed", "source": "failed"}):
        out, text = _commit(pv["results"], [D1])
    check("restore_personal says not restored: the result shows it, the log says to check by hand",
          out["results"][0]["restore"]["personal"]["restored"] is False and "check the day by hand" in text)
    pv = _scene2()
    with patch.object(gw, "rebuild_summary", side_effect=_bad_rebuild), patch.object(ffr, "restore_summary", side_effect=_boom):
        out, text = _commit(pv["results"], [D1])
    check("restore_summary raises: summary_failed, the silo is back, the summary part is None, a loud line",
          _outcomes(out) == [(D1, "summary_failed")] and out["results"][0]["restore"]["personal"]["restored"] is True
          and out["results"][0]["restore"]["summary"] is None and "check the day by hand" in text)

    # ════════════════════════════════════════════════════════
    section("P5c-2b.10 the counter cannot be written: a note, the day is done")
    pv = _scene2()
    with patch.object(pw, "reset_empty_answer", return_value=None):
        out, text = _commit(pv["results"], [D1])
    e1 = out["results"][0]
    check("None of the counter: committed with the note, no way back", _outcomes(out) == [(D1, "committed")] and e1["counter_unwritable"] is True
          and e1["restore"] is None and out["finish"]["days"] == [D1] and out["finish"]["saved"] is True)

    # ════════════════════════════════════════════════════════
    section("P5c-2b.11 the quality log is not usable: nothing is written")
    for what, make in (
            ("an existing log with no day and no first_day", lambda: cfg.QUALITY_LOG_FILE.write_text(
                json.dumps({"first_day": None, "devices": [], "days": []}), encoding="utf-8")),):
        pv = _scene2((D1, D2))
        make()
        world = _world()
        out, text = _commit(pv["results"], [D1, D2])
        check(f"{what}: log_not_usable for every day to write, the reason, no finish", _outcomes(out) == [(D1, "log_not_usable"), (D2, "log_not_usable")]
              and out["finish"]["reason"] == pf.FIN_LOG_NOT_USABLE and out["finish"]["ran"] is False)
        check(f"{what}: no file of the archive changed, no safety copy was made", _world() == world and not cfg.FORCE_REFETCH_BACKUP_DIR.exists())
    for what, patcher, reason in (
            ("the log is not a dict with a list of days", patch.object(quality, "_load_quality_log", return_value={"days": "x"}), pf.FIN_LOG_NOT_USABLE),
            ("the log cannot be loaded (an exception)", patch.object(quality, "_load_quality_log", side_effect=_boom), pf.FIN_ERROR)):
        pv = _scene2()
        world = _world()
        with patcher:
            out, text = _commit(pv["results"], [D1])
        check(f"{what}: log_not_usable, the reason {reason!r}, nothing written", _outcomes(out) == [(D1, "log_not_usable")]
              and out["finish"]["reason"] == reason and _world() == world and "SENTINEL-BOOM" not in text)
    pv = _scene2()
    with patch.object(quality, "_load_quality_log", side_effect=_boom) as m_load:
        out, text = _commit(pv["results"], [])
    check("no confirmed day: the day is rejected and the log was not looked at", _outcomes(out) == [(D1, "rejected")]
          and m_load.call_count == 0 and out["finish"]["ran"] is False and out["finish"]["reason"] is None)

    # ════════════════════════════════════════════════════════
    section("P5c-2b.12 finish_days: the log did not get what it should, and the repeat")
    pv = _scene2()
    with patch.object(quality, "_save_quality_log", return_value=False):
        out, text = _commit(pv["results"], [D1])
    check("the log could not be saved: the day is committed, the finish says save_failed", _outcomes(out) == [(D1, "committed")]
          and out["finish"]["saved"] is False and out["finish"]["reason"] == pf.FIN_SAVE_FAILED and out["finish"]["changed"] is True
          and out["finish"]["days"] == [D1])
    check("the mark is not in the log", "personal" not in _qdays()[D1] or not _qdays()[D1].get("personal", {}).get("fetched"))
    world = _world()
    again = pf.finish_days(out["finish"]["days"])
    check("finish_days run again: saved, the day is marked", again["ran"] is True and again["saved"] is True and again["reason"] is None
          and _qdays()[D1].get("personal", {}).get("fetched"))
    after = _world()
    check("the repeat did not touch a silo file, a summary, a copy or a counter",
          _without(after, "log") == _without(world, "log"))
    check("the other day of the log was not marked by the repeat", not _qdays()[D2].get("personal", {}).get("fetched"))
    check("no days: finish_days does nothing and does not look at the log",
          pf.finish_days([]) == {"ran": False, "days": [], "saved": None, "changed": False, "counts": None, "reason": None})
    with patch.object(quality, "_load_quality_log", side_effect=_boom) as m_load:
        r = pf.finish_days({D2, D2})
        check("the log raises on load: reason error, saved False, only the type of the exception is logged", r["ran"] is True
              and r["reason"] == pf.FIN_ERROR and r["saved"] is False and m_load.call_count == 1)
    with patch.object(quality, "_save_quality_log", side_effect=_boom):
        r = pf.finish_days([D2])
        check("the log raises on save: reason error", r["reason"] == pf.FIN_ERROR and r["saved"] is False)
    check("days come back sorted and once", pf.finish_days({D3, D2, D3})["days"] == [D2, D3])
    with patch.object(quality, "_load_quality_log", return_value={"days": "x"}), \
            patch.object(quality, "_save_quality_log", wraps=quality._save_quality_log) as m_save:
        r = pf.finish_days([D2])
        check("finish_days on a log that is not usable: reason log_not_usable (not error), saved False, nothing saved",
              r["ran"] is True and r["reason"] == pf.FIN_LOG_NOT_USABLE and r["saved"] is False and r["changed"] is False
              and m_save.call_count == 0)
    with patch.object(fin, "apply_personal", return_value=(False, {"marked": 0})), \
            patch.object(quality, "_save_quality_log", wraps=quality._save_quality_log) as m_save:
        r = pf.finish_days([D2])
        check("nothing to change (apply_personal says so): saved None, changed False, the log is not saved",
              r["ran"] is True and r["changed"] is False and r["saved"] is None and r["reason"] is None and m_save.call_count == 0
              and r["counts"] == {"marked": 0})
    check("QUALITY_LOCK is free after every one of them", quality.QUALITY_LOCK.acquire(blocking=False) and (quality.QUALITY_LOCK.release() or True))
    _reset_all()
    _old_day(D1)
    _put_qlog(_qentry(D2))
    pv = _pv_new([D1])
    out, text = _commit(pv["results"], [D1])
    q = _qdays()
    check("a day without an entry gets one (and the mark); the entry of the other day is as it was", D1 in q and q[D1].get("personal", {}).get("fetched")
          and q[D2]["last_checked"] == "2020-01-01" and out["finish"]["counts"]["entries"] == 1)

    # ════════════════════════════════════════════════════════
    section("P5c-2b.13 the finish gets only the days that were done")
    pv = _scene2((D1, D2))
    def _fw_fail_d2(day, responses, raw):
        return pw.FAILED if day == D2 else real_fw(day, responses, raw)
    with patch.object(pw, "force_write_day", side_effect=_fw_fail_d2), patch.object(fin, "apply_personal", wraps=fin.apply_personal) as m_apply:
        out, text = _commit(pv["results"], [D1, D2])
        args = m_apply.call_args
    check("D1 committed, D2 write_failed", _outcomes(out) == [(D1, "committed"), (D2, "write_failed")])
    check("apply_personal got the done days as stored and as own, as sorted lists", m_apply.call_count == 1 and args[0][1] == [D1] and args[0][2] == [D1])
    check("the log: D1 has the mark, D2 has none and its last_checked is as it was", _qdays()[D1].get("personal", {}).get("fetched")
          and not _qdays()[D2].get("personal", {}).get("fetched") and _qdays()[D2]["last_checked"] == "2020-01-01")

    # ════════════════════════════════════════════════════════
    section("P5c-2b.14 the lock: held for the log, not for the days")
    seen = {"load": [], "save": [], "write": [], "snap": [], "summary": []}
    real_load, real_save = quality._load_quality_log, quality._save_quality_log

    def _w_load():
        seen["load"].append(quality.QUALITY_LOCK.locked())
        return real_load()

    def _w_save(data):
        seen["save"].append(quality.QUALITY_LOCK.locked())
        return real_save(data)

    def _w_write(day, responses, raw):
        seen["write"].append(quality.QUALITY_LOCK.locked())
        return real_fw(day, responses, raw)

    def _w_snap(day):
        seen["snap"].append(quality.QUALITY_LOCK.locked())
        return real_snap(day)

    def _w_sum(day):
        seen["summary"].append(quality.QUALITY_LOCK.locked())
        return real_rb(day)

    pv = _scene2()
    with patch.object(quality, "_load_quality_log", side_effect=_w_load), patch.object(quality, "_save_quality_log", side_effect=_w_save), \
            patch.object(pw, "force_write_day", side_effect=_w_write), patch.object(ffr, "snapshot_personal", side_effect=_w_snap), \
            patch.object(gw, "rebuild_summary", side_effect=_w_sum):
        out, text = _commit(pv["results"], [D1])
    check("the log is loaded twice (one look, one finish) and saved once, always under the lock", seen["load"] == [True, True] and seen["save"] == [True])
    check("the copies, the write and the rebuild of the days run without the lock", seen["snap"] == [False] and seen["write"] == [False]
          and seen["summary"] == [False])
    check("the lock is free after the commit", quality.QUALITY_LOCK.acquire(blocking=False) and (quality.QUALITY_LOCK.release() or True))
    pv = _scene2()
    with patch.object(quality, "_load_quality_log", side_effect=_boom):
        _commit(pv["results"], [D1])
        pf.finish_days([D1])
    check("the lock is free after an exception of the log", quality.QUALITY_LOCK.acquire(blocking=False) and (quality.QUALITY_LOCK.release() or True))

    # ════════════════════════════════════════════════════════
    section("P5c-2b.15 the order of the calls of one day")
    calls = []

    def _spy(name, fn):
        def run(*a, **k):
            calls.append(name)
            return fn(*a, **k)
        return run

    pv = _scene2()
    with patch.object(quality, "_load_quality_log", side_effect=_spy("load", real_load)), \
            patch.object(quality, "_save_quality_log", side_effect=_spy("save", real_save)), \
            patch.object(pw, "force_write_day", side_effect=_spy("force_write_day", real_fw)), \
            patch.object(pw, "reset_empty_answer", side_effect=_spy("reset_empty_answer", real_reset)), \
            patch.object(ffr, "snapshot_personal", side_effect=_spy("snapshot_personal", real_snap)), \
            patch.object(ffr, "snapshot_summary", side_effect=_spy("snapshot_summary", ffr.snapshot_summary)), \
            patch.object(fin, "apply_personal", side_effect=_spy("apply_personal", fin.apply_personal)), \
            patch.object(gw, "rebuild_summary", side_effect=_spy("rebuild_summary", real_rb)):
        out, text = _commit(pv["results"], [D1])
    check("look at the log, copies, write, rebuild, counter, then the finish", calls == [
        "load", "snapshot_personal", "snapshot_summary", "force_write_day", "rebuild_summary", "reset_empty_answer", "load", "apply_personal", "save"])
    pv = _scene2((D1, D2))
    calls.clear()
    with patch.object(pw, "force_write_day", side_effect=_spy("force_write_day", real_fw)), \
            patch.object(pw, "reset_empty_answer", side_effect=_spy("reset_empty_answer", real_reset)), \
            patch.object(gw, "rebuild_summary", side_effect=_spy("rebuild_summary", real_rb)):
        out, text = _commit(pv["results"], [D1, D1, D2, D2])
    check("a day that stands twice in confirmed is written once", calls == ["force_write_day", "rebuild_summary", "reset_empty_answer"] * 2
          and _outcomes(out) == [(D1, "committed"), (D2, "committed")])

    # ════════════════════════════════════════════════════════
    section("P5c-2b.16 invalid preview entries, and a second commit of one day (a known limit)")
    _reset_all()
    _old_day(D1)
    _put_qlog(_qentry(D1))
    pv = _pv(FakeApi(on_day={D1: _rich(D1, steps=NEW_STEPS)}), [D1, "bad", 5])
    out, text = _commit(pv["results"], [D1, "bad"])
    check("the invalid entries of a preview go through commit(): not writable or rejected, never written",
          _outcomes(out) == [(D1, "committed"), ("bad", "not_writable"), ("", "rejected")])
    first_backup = _backup_bytes()
    pv2 = _pv(FakeApi(on_day={D1: _rich(D1, steps=NEW_STEPS + 1)}), [D1])
    out2, text2 = _commit(pv2["results"], [D1])
    check("a second commit of the day overwrites the safety copies with the state after the first one (a known limit)",
          _outcomes(out2) == [(D1, "committed")] and _backup_bytes() != first_backup and str(OLD_STEPS).encode() not in b"".join(_backup_bytes()))

    # ════════════════════════════════════════════════════════
    section("P5c-2b.17 no value, no key, no path in any log of a commit")
    big = "\n".join(LOGS)
    check("there were log lines to look at (the successes and the ways back)", len(LOGS) > 25 and "committed" in big and "put back" in big)
    check("no sentinel, no value of a day, no path of the test archive in any of them",
          SENTINEL not in big and str(NEW_STEPS) not in big and str(OLD_STEPS) not in big and str(base) not in big
          and "SENTINEL-BOOM" not in big and "27000" not in big)

    # ════════════════════════════════════════════════════════
    section("P5c-2b.18 after the verifier: an unchanged day, the accepted types, the order of the result, odd day texts, an unknown word")
    _reset_all()
    _old_day(D1, counter=1, summary=False)
    _put_qlog(_qentry(D1))
    pv = _pv_new([D1], steps=OLD_STEPS)
    out, text = _commit(pv["results"], [D1])
    check("an unchanged day is committed like the others: the store says unchanged, the summary is made, the counter is gone, the mark is set",
          _outcomes(out) == [(D1, "committed")] and out["results"][0]["written"] == pw.UNCHANGED and _sum_file(D1).exists()
          and pw.load_empty_answers().get(D1) is None and out["finish"]["days"] == [D1] and _qdays()[D1].get("personal", {}).get("fetched"))
    _reset_all()
    _old_day(D1, counter=1)
    _put_qlog(_qentry(D1))
    pv = _pv_new([D1], steps=OLD_STEPS)
    old_sum1 = _sum_file(D1).read_bytes()
    with patch.object(gw, "rebuild_summary", side_effect=_bad_rebuild):
        out, text = _commit(pv["results"], [D1])
    check("an unchanged day whose summary cannot be built: summary_failed, the summary is back, the counter stays",
          _outcomes(out) == [(D1, "summary_failed")] and out["results"][0]["written"] == pw.UNCHANGED and _sum_file(D1).read_bytes() == old_sum1
          and pw.load_empty_answers().get(D1) == {"empty_answers": 1} and out["results"][0]["restore"]["summary"]["restored"] is True)

    pv = _scene2((D1, D2))
    world = _world()
    for conf in ((), frozenset(), set(), []):
        for res in (pv["results"], tuple(pv["results"])):
            out, _t = _commit(res, conf)
            check(f"confirmed {type(conf).__name__} and results {type(res).__name__} are accepted",
                  _outcomes(out) == [(D1, "rejected"), (D2, "rejected")])
    check("and nothing was written", _world() == world)
    for conf in ((D1,), frozenset({D1}), {D1}):
        pv = _scene2((D1, D2))
        out, _t = _commit(tuple(pv["results"]), conf)
        check(f"a day confirmed in a {type(conf).__name__} is committed", _outcomes(out) == [(D1, "committed"), (D2, "rejected")])

    pv = _scene2((D2, D1))
    out, _t = _commit(pv["results"], [D1, D2])
    check("the days of the finish are sorted although the commit went through D2 first", _outcomes(out) == [(D2, "committed"), (D1, "committed")]
          and out["finish"]["days"] == [D1, D2])
    missing_days = [f"2026-11-{n:02d}" for n in (20, 3, 17, 9, 25, 11, 4, 28)]
    out, _t = _commit([], set(missing_days))
    check("the confirmed days that are not in the list come back sorted, each not_in_preview",
          [d for d, _o in _outcomes(out)] == sorted(missing_days) and all(o == "not_in_preview" for _d, o in _outcomes(out)))

    odd = ["2026-W49-1", "20261201", " 2026-12-01", "2026-12-1", "2026-12-01 ", "2026-336"]
    res = [{"date": d, "error": None, "writable": True, "_responses": {}, "_raw": {"date": d}} for d in odd]
    with patch.object(ffr, "snapshot_personal", wraps=ffr.snapshot_personal) as m_snap, \
            patch.object(pw, "force_write_day", wraps=pw.force_write_day) as m_write:
        out, _t = _commit(res, set(odd))
        check("a day that is no calendar day in the form YYYY-MM-DD (week date, compact, with a blank, ordinal) is never written, not even tried",
              [o for _d, o in _outcomes(out)] == ["not_writable"] * len(odd) and m_snap.call_count == 0 and m_write.call_count == 0)

    for word in ("bogus", None):
        pv = _scene2()
        world = _world()
        with patch.object(pw, "force_write_day", return_value=word):
            out, text = _commit(pv["results"], [D1])
        check(f"a word of the store that the commit does not know ({word!r}) is not trusted: write_failed, put back, no finish",
              _outcomes(out) == [(D1, "write_failed")] and out["results"][0]["restore"]["personal"]["restored"] is True
              and out["finish"]["ran"] is False and _bytes_of(_without(_world(), "backup")) == _bytes_of(_without(world, "backup")))


    # ════════════════════════════════════════════════════════
    #  P5e: findings of the P5 audit (run 1): F1 test, F2 reason "incomplete", `today` of the wrong type
    # ════════════════════════════════════════════════════════
    section("P5e.1 only the raw file of a stored day cannot be read (the source file stays readable)")
    _fresh()
    _store(D1)
    real_read_5e = pathlib.Path.read_text

    def _read_raw_only(self, *a, **kw):
        if self.name.startswith(cfg.PERSONAL_FILE_PREFIX) and not self.name.startswith(cfg.PERSONAL_SOURCE_FILE_PREFIX):
            raise PermissionError("denied by the test")
        return real_read_5e(self, *a, **kw)

    check("the test fits: the source name begins like the raw name, the guard must tell them apart",
          cfg.PERSONAL_SOURCE_FILE_PREFIX.startswith(cfg.PERSONAL_FILE_PREFIX))
    api = FakeApi(_rich())
    with patch.object(pathlib.Path, "read_text", autospec=True, side_effect=_read_raw_only):
        e = _pv(api, [D1])["results"][0]
    check("raw file unreadable, source file readable: error stored_unreadable, nothing fetched",
          e["error"] == pf.ERR_UNREADABLE and e["prior_state"] == "unreadable" and api.calls == [])
    check("raw unreadable: not writable, no data carried", e["writable"] is False and e["_responses"] is None and e["_raw"] is None)

    # ════════════════════════════════════════════════════════
    section("P5e.2 finish_days: a day that got no mark is said (reason incomplete)")
    _reset_all()
    _old_day(D1)
    _put_qlog(_qentry(D2))
    r, text5 = _capture(lambda: pf.finish_days([D1]))
    check("a clean day: entry made and marked, saved, no reason", r["ran"] is True and r["saved"] is True and r["changed"] is True
          and r["reason"] is None and r["counts"]["no_entry"] == 0 and r["counts"]["failed_days"] == 0)

    _reset_all()
    _old_day(D1)
    _put_qlog(_qentry(D2))
    cfg.RAW_DIR.mkdir(parents=True, exist_ok=True)
    (cfg.RAW_DIR / f"{cfg.RAW_FILE_PREFIX}{D1}.json").write_text("{}", encoding="utf-8")
    r, text5 = _capture(lambda: pf.finish_days([D1]))
    check("a day with a raw file and a summary but no log entry: no_entry 1, reason incomplete, nothing to save",
          r["ran"] is True and r["counts"]["no_entry"] == 1 and r["reason"] == pf.FIN_INCOMPLETE and r["saved"] is None
          and r["changed"] is False and r["days"] == [D1])
    check("the log line of it: the two numbers and fixed words, no value of a day",
          "1 without an entry" in text5 and "0 failed" in text5 and SENTINEL not in text5 and str(OLD_STEPS) not in text5)
    line5 = [ln for ln in text5.splitlines() if "not every day got its mark" in ln]
    check("that line is one line and names no day, no path and no log file",
          len(line5) == 1 and D1 not in line5[0] and str(cfg.QUALITY_LOG_FILE) not in line5[0] and str(cfg.LOG_DIR) not in line5[0]
          and "[" not in line5[0])

    _reset_all()
    _old_day(D1, summary=False)
    _put_qlog(_qentry(D2))
    with patch.object(gw, "rebuild_summary", return_value=False):
        r = pf.finish_days([D1])
    check("a day whose summary cannot be made: failed_days 1, reason incomplete, no entry, no mark",
          r["counts"]["failed_days"] == 1 and r["reason"] == pf.FIN_INCOMPLETE and r["changed"] is False
          and D1 not in _qdays())

    _reset_all()
    _old_day(D1)
    _old_day(D3)
    _put_qlog(_qentry(D2))
    cfg.RAW_DIR.mkdir(parents=True, exist_ok=True)
    (cfg.RAW_DIR / f"{cfg.RAW_FILE_PREFIX}{D3}.json").write_text("{}", encoding="utf-8")
    with patch.object(quality, "_save_quality_log", return_value=False):
        r = pf.finish_days([D1, D3])
    check("save_failed comes before incomplete (the repeat is what has to be done first)",
          r["reason"] == pf.FIN_SAVE_FAILED and r["saved"] is False and r["counts"]["no_entry"] == 1)
    _reset_all()
    _old_day(D1)
    _old_day(D3)
    _put_qlog(_qentry(D2))
    cfg.RAW_DIR.mkdir(parents=True, exist_ok=True)
    (cfg.RAW_DIR / f"{cfg.RAW_FILE_PREFIX}{D3}.json").write_text("{}", encoding="utf-8")
    r = pf.finish_days([D1, D3])
    check("one day marked, one without an entry, saved: reason incomplete with saved True and changed True",
          r["saved"] is True and r["changed"] is True and r["reason"] == pf.FIN_INCOMPLETE
          and r["counts"]["marked"] == 1 and r["counts"]["no_entry"] == 1)
    check("the reasons are four words and incomplete is its own",
          (pf.FIN_LOG_NOT_USABLE, pf.FIN_SAVE_FAILED, pf.FIN_ERROR, pf.FIN_INCOMPLETE)
          == ("log_not_usable", "save_failed", "error", "incomplete"))
    check("QUALITY_LOCK is free after every one of them", quality.QUALITY_LOCK.acquire(blocking=False) and (quality.QUALITY_LOCK.release() or True))

    # ════════════════════════════════════════════════════════
    section("P5e.3 `today` of the wrong type is a ValueError, not an answer of invalid days")
    _fresh()
    _store(D1)
    for bad_today in ("2026-12-10", datetime(2026, 12, 10), 20261210, [TODAY], b"2026-12-10", 0, "", [], False, 0.0):
        api = FakeApi(_rich())
        with patch.object(pf, "_read_stored", wraps=pf._read_stored) as m_read:
            try:
                pf.preview(api, [D1], today=bad_today)
                said = None
            except ValueError as e:
                said = str(e)
            check(f"today of type {type(bad_today).__name__}: ValueError with the fixed text, no call, nothing read",
                  said == pf._TXT_BAD_TODAY and api.calls == [] and m_read.call_count == 0)
    api = FakeApi(_rich())
    try:
        pf.preview(api, [], today="x")
        said = None
    except ValueError as e:
        said = str(e)
    check("the check is made before the days, an empty list does not hide it", said == pf._TXT_BAD_TODAY)
    api = FakeApi(_rich())
    try:
        pf.preview(api, "2026-12-01", today=5)
        said = None
    except ValueError as e:
        said = str(e)
    check("days come first: a wrong days argument says its own fixed text", said == pf._TXT_BAD_DAYS)
    check("today None: the real today, an empty list gives an empty answer",
          pf.preview(FakeApi(_rich()), [], today=None) == {"results": [], "stop_reason": None})
    e = _pv(FakeApi(_rich()), [D1])["results"][0]
    check("a date as today works as before", e["error"] is None and e["writable"] is True)
    check("the fixed text names no value", "2026" not in pf._TXT_BAD_TODAY and "datetime.date" in pf._TXT_BAD_TODAY)

    # ════════════════════════════════════════════════════════
    section("P6c-2.1 the lock against a second Personal run (commit)")

    def _lock_state():
        probe = plock.try_lock(pw.lock_path())
        state = probe.state
        probe.release()
        return state

    check("the words of the lock", (pf.OUT_LOCKED, pf.FIN_LOCKED, pf.FIN_LOCK_UNAVAILABLE) == ("locked", "locked", "lock_unavailable"))
    # held by another: nothing is written
    pv = _scene2([D1, D2])
    world = _world()
    q_bytes = cfg.QUALITY_LOG_FILE.read_bytes()
    with plock.try_lock(pw.lock_path()) as outside:
        spies = {"load": 0, "snap": 0, "write": 0}
        with patch.object(pf, "_log_usable_now", side_effect=lambda: spies.__setitem__("load", spies["load"] + 1) or (True, None)), \
                patch.object(ffr, "snapshot_personal", side_effect=lambda d: spies.__setitem__("snap", spies["snap"] + 1)), \
                patch.object(pw, "force_write_day", side_effect=lambda *a: spies.__setitem__("write", spies["write"] + 1)):
            out, text = _commit(pv["results"], [D1, D2])
    check("the lock held by another: every day to write is 'locked', the finish says 'locked' and did not run",
          outside.state == "released" and _outcomes(out) == [(D1, "locked"), (D2, "locked")]
          and out["finish"] == {"ran": False, "days": [], "saved": None, "changed": False, "counts": None, "reason": "locked"})
    check("... the entries have all their keys and no word of a write", all(set(e) == ENTRY_OUT_KEYS for e in out["results"])
          and all(e["written"] is None and e["snapshot"] is None and e["restore"] is None for e in out["results"]))
    check("... nothing was looked at or written: no look at the log, no copy, no write", spies == {"load": 0, "snap": 0, "write": 0})
    check("... every file of the archive has the same bytes and times as before, the quality log too",
          _world() == world and cfg.QUALITY_LOG_FILE.read_bytes() == q_bytes)
    check("... the log says it in fixed words, with no path and no value",
          "locked" in text and "nothing was written" in text and str(base) not in text and SENTINEL not in text)
    out, text = _commit(pv["results"], [D1])
    check("once the other holder is gone the same call commits, and the lock is free afterwards",
          _outcomes(out) == [(D1, "committed"), (D2, "rejected")] and _lock_state() == "held")
    # cannot be taken
    pv = _scene2([D1])
    world = _world()
    with patch.object(pf.plock, "try_lock", lambda path: plock.PersonalLock("unavailable")):
        out, text = _commit(pv["results"], [D1])
    check("the lock cannot be taken: 'locked' for the day, the finish reason is 'lock_unavailable', nothing written",
          _outcomes(out) == [(D1, "locked")] and out["finish"]["reason"] == "lock_unavailable" and out["finish"]["ran"] is False
          and _world() == world)
    with patch.object(pf.plock, "try_lock", lambda path: plock.PersonalLock("released")):
        out, text = _commit(pv["results"], [D1])
    check("any other state than held and busy is 'lock_unavailable' as well", out["finish"]["reason"] == "lock_unavailable")
    # nothing to write: the lock is not taken
    pv = _scene2([D1])
    with plock.try_lock(pw.lock_path()):
        out, text = _commit(pv["results"], [])
    check("no day confirmed: the lock is not even taken (held by another, still 'rejected' and no 'locked')",
          _outcomes(out) == [(D1, "rejected")] and out["finish"]["reason"] is None)
    pv_bad = copy.deepcopy(pv)
    pv_bad["results"][0]["writable"] = False
    with plock.try_lock(pw.lock_path()):
        out, text = _commit(pv_bad["results"], [D1])
    check("a confirmed day that is not writable: no lock either ('not_writable')", _outcomes(out) == [(D1, "not_writable")])
    with plock.try_lock(pw.lock_path()):
        out, text = _commit(pv["results"], [D3])
    check("a confirmed day that is not in the preview: no lock either ('not_in_preview')", _outcomes(out) == [(D1, "rejected"), (D3, "not_in_preview")])
    # held for the whole commit, finish_days included
    pv = _scene2([D1])
    held = {"log": [], "write": [], "finish": [], "summary": []}
    real_log, real_fw2, real_fin, real_rb2 = pf._log_usable_now, pw.force_write_day, pf.finish_days, gw.rebuild_summary

    def _s_log():
        held["log"].append(_lock_state())
        return real_log()

    def _s_write(day, responses, raw):
        held["write"].append(_lock_state())
        return real_fw2(day, responses, raw)

    def _s_rb(day):
        held["summary"].append(_lock_state())
        return real_rb2(day)

    def _s_fin(days):
        held["finish"].append(_lock_state())
        return real_fin(days)

    with patch.object(pf, "_log_usable_now", side_effect=_s_log), patch.object(pw, "force_write_day", side_effect=_s_write), \
            patch.object(gw, "rebuild_summary", side_effect=_s_rb), patch.object(pf, "finish_days", side_effect=_s_fin):
        out, text = _commit(pv["results"], [D1])
    check("a commit holds the lock over the look at the log, the write, the rebuild of the summary and the finish",
          _outcomes(out) == [(D1, "committed")] and held == {"log": ["busy"], "write": ["busy"], "finish": ["busy"], "summary": ["busy"]})
    check("... and frees it when it is done", _lock_state() == "held")
    # every way out frees the lock
    pv = _scene2([D1])
    with patch.object(pf, "_log_usable_now", side_effect=_boom):
        caught = None
        try:
            _commit(pv["results"], [D1])
        except RuntimeError as e:
            caught = e
    check("an exception outside the day (the look at the log) leaves commit, and the lock is free afterwards",
          caught is not None and _lock_state() == "held")
    pv = _scene2([D1])
    with patch.object(pf, "_commit_day", side_effect=KeyboardInterrupt()):
        caught = None
        try:
            _commit(pv["results"], [D1])
        except KeyboardInterrupt as e:
            caught = e
    check("a KeyboardInterrupt in a day leaves commit, and the lock is free afterwards", caught is not None and _lock_state() == "held")
    pv = _scene2([D1])
    _put_qlog()          # a log that is not usable: nothing is written
    cfg.QUALITY_LOG_FILE.write_text("{ not json", encoding="utf-8")
    out, text = _commit(pv["results"], [D1])
    check("a commit that stops at an unusable log frees the lock", out["finish"]["reason"] is not None and _lock_state() == "held")
    # preview and finish_days do not take it
    with plock.try_lock(pw.lock_path()):
        out = _pv(FakeApi(_rich()), [D1])
        fin_out = pf.finish_days([])
    check("preview() and finish_days() do not need the lock (they run while it is held by another)",
          out["results"][0]["error"] is None and fin_out["ran"] is False)
    check("the lock file is empty and sits in personal/", pw.lock_path().is_file() and pw.lock_path().read_bytes() == b""
          and pw.lock_path().parent == cfg.PERSONAL_DIR)

summary()
