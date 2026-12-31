#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_live_fetch.py — garmin_live_fetch

Run from the project folder:
    python tests/test_live_fetch.py

Part of the per-module split of the former test_local.py (v1.7.4.0.2);
shared setup and helpers live in gla_testenv.py.
"""

import importlib
import json
import shutil
from unittest.mock import MagicMock, patch

from gla_testenv import cfg  # sets up the environment; must precede garmin_* imports
from support import check, section, summary

# ══════════════════════════════════════════════════════════════════════════════
#  H. garmin_live_fetch
# ══════════════════════════════════════════════════════════════════════════════
section("H. garmin_live_fetch")
import garmin_live_fetch as live_fetch
importlib.reload(live_fetch)

# ── _ENDPOINTS structure — 10 entries (8 baseline + 2 capability-gated,
#    v1.7.1.14 Issue #9), 3-tuple shape (method, key, capability_gate) ───────
check("live_fetch: _ENDPOINTS has 10 entries",
      len(live_fetch._ENDPOINTS) == 10)
check("live_fetch: _ENDPOINTS includes get_hrv_data/hrv",
      ("get_hrv_data", "hrv", None) in live_fetch._ENDPOINTS)
check("live_fetch: _ENDPOINTS includes get_sleep_data/sleep",
      ("get_sleep_data", "sleep", None) in live_fetch._ENDPOINTS)
check("live_fetch: _ENDPOINTS includes get_blood_pressure (capability-gated)",
      ("get_blood_pressure", "get_blood_pressure", "get_blood_pressure") in live_fetch._ENDPOINTS)
check("live_fetch: _ENDPOINTS includes get_body_composition (capability-gated)",
      ("get_body_composition", "get_body_composition", "get_body_composition") in live_fetch._ENDPOINTS)

# ── fetch_live — success path, client provided (no login) ────────────────────
_lf_mock_client = MagicMock()
_lf_call_log = []

def _lf_api_call_success(client, method, *args, label=""):
    _lf_call_log.append((method, args))
    return ({"stub": method}, True)

with patch.object(live_fetch.garmin_api, "api_call", side_effect=_lf_api_call_success):
    _lf_result = live_fetch.fetch_live(client=_lf_mock_client)

check("fetch_live success: ok=True",              _lf_result["ok"] == True)
check("fetch_live success: no failed endpoints",  _lf_result["failed_endpoints"] == [])
check("fetch_live success: 8 api_call invocations", len(_lf_call_log) == 8)
check("fetch_live success: hrv endpoint called",
      any(m == "get_hrv_data" for m, _ in _lf_call_log))

check("fetch_live success: LIVE_FILE created", cfg.LIVE_FILE.exists())
_lf_written = json.loads(cfg.LIVE_FILE.read_text(encoding="utf-8"))
check("fetch_live success: date key present",     "date" in _lf_written)
check("fetch_live success: synced_at key present", "synced_at" in _lf_written)
check("fetch_live success: hrv section written",
      _lf_written.get("hrv") == {"stub": "get_hrv_data"})
check("fetch_live success: sleep section written",
      _lf_written.get("sleep") == {"stub": "get_sleep_data"})

# ── fetch_live — partial failure — one endpoint fails, no crash ──────────────
def _lf_api_call_partial(client, method, *args, label=""):
    if method == "get_spo2_data":
        return (None, False)
    return ({"stub": method}, True)

with patch.object(live_fetch.garmin_api, "api_call", side_effect=_lf_api_call_partial):
    _lf_result2 = live_fetch.fetch_live(client=_lf_mock_client)

check("fetch_live partial: ok=True despite one failure", _lf_result2["ok"] == True)
check("fetch_live partial: spo2 in failed_endpoints",
      "spo2" in _lf_result2["failed_endpoints"])
check("fetch_live partial: only one failed endpoint",
      len(_lf_result2["failed_endpoints"]) == 1)

_lf_written2 = json.loads(cfg.LIVE_FILE.read_text(encoding="utf-8"))
check("fetch_live partial: spo2 key absent from live.json",
      "spo2" not in _lf_written2)
check("fetch_live partial: other sections still written",
      _lf_written2.get("heart_rates") == {"stub": "get_heart_rates"})

# ── fetch_live — no client, login fails (GarminLoginError) ───────────────────
with patch.object(live_fetch.garmin_api, "login",
                  side_effect=live_fetch.garmin_api.GarminLoginError("boom")):
    _lf_result3 = live_fetch.fetch_live(client=None)
check("fetch_live login failure: ok=False",              _lf_result3["ok"] == False)
check("fetch_live login failure: empty failed_endpoints", _lf_result3["failed_endpoints"] == [])

# ── fetch_live — no client, login cancelled (returns None) ───────────────────
with patch.object(live_fetch.garmin_api, "login", return_value=None):
    _lf_result4 = live_fetch.fetch_live(client=None)
check("fetch_live login cancelled: ok=False", _lf_result4["ok"] == False)

# ── fetch_live — no client, login succeeds, reuses api_call path ─────────────
with patch.object(live_fetch.garmin_api, "login", return_value=_lf_mock_client), \
     patch.object(live_fetch.garmin_api, "api_call", side_effect=_lf_api_call_success):
    _lf_result5 = live_fetch.fetch_live(client=None)
check("fetch_live own-login: ok=True", _lf_result5["ok"] == True)

# ── fetch_live — progress callback receives messages ──────────────────────────
_lf_progress_msgs = []
with patch.object(live_fetch.garmin_api, "api_call", side_effect=_lf_api_call_success):
    _lf_result6 = live_fetch.fetch_live(
        client=_lf_mock_client,
        progress=lambda msg: _lf_progress_msgs.append(msg))

check("fetch_live progress: callback received messages",
      len(_lf_progress_msgs) > 0)
# v1.7.1.14, Issue #9: 3-tuple unpack. Capability config is deleted at
# this point in the test run (see line ~725), so both gated endpoints
# (get_blood_pressure, get_body_composition) are enabled_by_user=False
# and never attempted — the progress-message check is scoped to the
# baseline (ungated) endpoints only, matching what fetch_live() actually
# calls in this scenario.
check("fetch_live progress: mentions every attempted endpoint",
      all(any(key in m for m in _lf_progress_msgs)
          for _, key, gate in live_fetch._ENDPOINTS if gate is None))
check("fetch_live progress: mentions completion",
      any("complete" in m for m in _lf_progress_msgs))
check("fetch_live progress: fetch itself still succeeds",
      _lf_result6["ok"] == True)

# ── fetch_live — progress defaults to no-op (backward compatible) ────────────
with patch.object(live_fetch.garmin_api, "api_call", side_effect=_lf_api_call_success):
    _lf_result7 = live_fetch.fetch_live(client=_lf_mock_client)  # no progress kwarg
check("fetch_live: works without progress arg (backward compatible)",
      _lf_result7["ok"] == True)

# ── _write_live — creates LIVE_DIR if missing ─────────────────────────────────
shutil.rmtree(cfg.LIVE_DIR, ignore_errors=True)
check("live_fetch: LIVE_DIR removed for test", not cfg.LIVE_DIR.exists())
live_fetch._write_live({"date": "2026-07-07", "synced_at": "2026-07-07T12:00:00Z"})
check("_write_live: creates LIVE_DIR",  cfg.LIVE_DIR.exists())
check("_write_live: creates LIVE_FILE", cfg.LIVE_FILE.exists())

# ══════════════════════════════════════════════════════════════════════════════
#  H2. garmin_live_fetch — exact file, probes, endpoint counting, messages
#      (v1.7.4.0.3). Closes the survivors of the mutation test.
# ══════════════════════════════════════════════════════════════════════════════
section("H2. garmin_live_fetch — file format, probes, counters, messages")
import sys as _sys10
from pathlib import Path as _P10


class _Rec10:
    """Stands in for garmin_live_fetch.log and records (level, message)."""
    def __init__(self):
        self.calls = []
        for _lvl in ("debug", "info", "warning", "error"):
            setattr(self, _lvl, (lambda lv: lambda msg, *a, **k: self.calls.append((lv, msg)))(_lvl))

    def msgs(self, level):
        return [m for lv, m in self.calls if lv == level]


def _ok10(client, method, *args, label=""):
    return ({"stub": method}, True)


def _run10(api_call=_ok10, gates=None, client=None):
    """fetch_live with a stub api_call and a capability config in which `gates`
    maps endpoint name -> enabled_by_user. Returns (result, progress, states, log, live.json)."""
    progress, states, rec = [], [], _Rec10()
    conf = {"endpoints": {k: {"status": "found", "enabled_by_user": v} for k, v in (gates or {}).items()}}
    with patch.object(live_fetch.garmin_api, "api_call", side_effect=api_call), \
            patch.object(live_fetch.capability, "load_config", return_value=conf), \
            patch.object(live_fetch, "log", rec):
        res = live_fetch.fetch_live(client=client or MagicMock(), progress=progress.append,
                                    state_cb=lambda k, s: states.append((k, s)))
    return res, progress, states, rec, json.loads(cfg.LIVE_FILE.read_text(encoding="utf-8"))


_OK = "✓"
_BAD = "✗"

# -- _write_live: exact bytes ---------------------------------------------------------------------------------------
live_fetch._write_live({"a": {"b": [1, 2]}})
check("H2 _write_live: 2-space indented JSON, byte for byte (line ends normalised)",
      cfg.LIVE_FILE.read_bytes().replace(b"\r\n", b"\n")
      == b'{\n  "a": {\n    "b": [\n      1,\n      2\n    ]\n  }\n}')

# -- probes -------------------------------------------------------------------------------------------------------------
_res, _prog, _states, _rec, _live = _run10()
check("H2 fetch_live: with a given client the states are token, login, api, data - all ok",
      _states == [("token", "ok"), ("login", "ok"), ("api", "ok"), ("data", "ok")])

_cl = MagicMock()
_cl.get_user_profile.side_effect = RuntimeError("profile down")
_res, _prog, _states, _rec, _live = _run10(client=_cl)
check("H2 fetch_live: a failing api probe -> state api=fail, warning, the fetch goes on",
      ("api", "fail") in _states and ("data", "ok") in _states and _res["ok"] is True
      and "  Live fetch: api probe failed — profile down" in _rec.msgs("warning")
      and _live.get("sleep") == {"stub": "get_sleep_data"})
_cl = MagicMock()
_cl.get_stats.side_effect = ValueError("stats down")
_res, _prog, _states, _rec, _live = _run10(client=_cl)
check("H2 fetch_live: a failing data probe -> state data=fail, warning, the fetch goes on",
      ("data", "fail") in _states and ("api", "ok") in _states and _res["ok"] is True
      and "  Live fetch: data probe failed — stats down" in _rec.msgs("warning")
      and _live.get("sleep") == {"stub": "get_sleep_data"})

# -- counters and messages ------------------------------------------------------------------------------------------
_BP, _BC = "get_blood_pressure", "get_body_composition"
_res, _prog, _states, _rec, _live = _run10(gates={_BP: False, _BC: False})
check("H2 fetch_live: both gated endpoints disabled -> 8/8, nothing failed, no 'Failed endpoints' line",
      _res == {"ok": True, "failed_endpoints": []}
      and _rec.msgs("info") == [f"  {_OK} Live fetch complete (8/8 endpoints)"]
      and _rec.msgs("warning") == []
      and _prog[-1] == f"{_OK} Live fetch complete (8/8 endpoints)"
      and _BP not in _live and _BC not in _live)

_res, _prog, _states, _rec, _live = _run10(gates={_BP: False, _BC: True})
check("H2 fetch_live: first gated endpoint disabled, second enabled -> the second is still fetched (9/9)",
      _rec.msgs("info") == [f"  {_OK} Live fetch complete (9/9 endpoints)"]
      and _live.get(_BC) == {"stub": _BC} and _BP not in _live)
_res, _prog, _states, _rec, _live = _run10(gates={_BP: True, _BC: False})
check("H2 fetch_live: first gated endpoint enabled, second disabled -> 9/9",
      _rec.msgs("info") == [f"  {_OK} Live fetch complete (9/9 endpoints)"]
      and _live.get(_BP) == {"stub": _BP} and _BC not in _live)
_res, _prog, _states, _rec, _live = _run10(gates={})
check("H2 fetch_live: gated endpoints missing from the capability config count as disabled (8/8)",
      _rec.msgs("info") == [f"  {_OK} Live fetch complete (8/8 endpoints)"])


def _two_fail10(client, method, *args, label=""):
    if method in ("get_spo2_data", _BC):
        return (None, False)
    return ({"stub": method}, True)


_res, _prog, _states, _rec, _live = _run10(_two_fail10, gates={_BP: True, _BC: True})
check("H2 fetch_live: 2 of 10 endpoints fail -> 8/10, both named in order, progress shows each failure",
      _res == {"ok": True, "failed_endpoints": ["spo2", _BC]}
      and _rec.msgs("info") == [f"  {_OK} Live fetch complete (8/10 endpoints)"]
      and _rec.msgs("warning") == [f"    Failed endpoints: spo2, {_BC}"]
      and f"{_BAD} spo2 failed" in _prog and f"{_BAD} {_BC} failed" in _prog
      and _prog[-1] == f"{_OK} Live fetch complete (8/10 endpoints)")
check("H2 fetch_live: the file holds every endpoint that returned data and nothing else",
      set(_live) == {"date", "synced_at", "sleep", "hrv", "heart_rates", "stress", "body_battery",
                     "steps", "respiration", _BP})


def _one_fail10(client, method, *args, label=""):
    return (None, False) if method == "get_spo2_data" else ({"stub": method}, True)


_res, _prog, _states, _rec, _live = _run10(_one_fail10)
check("H2 fetch_live: 1 of 8 endpoints fails -> 7/8 (a different failure count than the 2-of-10 case)",
      _rec.msgs("info") == [f"  {_OK} Live fetch complete (7/8 endpoints)"]
      and _rec.msgs("warning") == ["    Failed endpoints: spo2"]
      and _prog[-1] == f"{_OK} Live fetch complete (7/8 endpoints)")
def _none_ok10(client, method, *args, label=""):
    return (None, True)


_res, _prog, _states, _rec, _live = _run10(_none_ok10)
check("H2 fetch_live: an endpoint that answers with no data but without an error is not a failure",
      _res == {"ok": True, "failed_endpoints": []}
      and _rec.msgs("info") == [f"  {_OK} Live fetch complete (8/8 endpoints)"] and "sleep" not in _live)

# -- nothing answered: the last live data stays (v1.7.9.9, C4) --------------------------------------------------------
def _all_fail10(client, method, *args, label=""):
    return (None, False)


_run10()
_before10 = cfg.LIVE_FILE.read_bytes()
_res, _prog, _states, _rec, _live = _run10(_all_fail10)
check("H2 fetch_live: every endpoint fails -> ok False with all names, live.json is the same byte for byte",
      _res["ok"] is False and len(_res["failed_endpoints"]) == 8 and cfg.LIVE_FILE.read_bytes() == _before10)
check("H2 fetch_live: every endpoint fails -> said in the log and on the screen, no success line",
      any("no endpoint answered" in m for m in _rec.msgs("error")) and any("No data received" in m for m in _prog)
      and not any("complete" in m for m in _prog + _rec.msgs("info")))

# -- the stop signal: api_call is the real one here ------------------------------------------------------------------
import threading as _thr10
_api10 = live_fetch.garmin_api


def _client429(good=0):
    """A client whose data calls work `good` times and then answer 429; .calls counts them."""
    cl = MagicMock()
    cl.calls = []

    def call(method):
        def f(*a):
            cl.calls.append(method)
            if len(cl.calls) > good:
                raise RuntimeError("429 Client Error: Too Many Requests")
            return {"stub": method}
        return f
    for m, _k, _g in live_fetch._ENDPOINTS:
        setattr(cl, m, call(m))
    return cl


def _real10(cl, during=None):
    with patch.object(live_fetch.capability, "load_config", return_value={"endpoints": {}}), \
            patch.object(_api10.time, "sleep"), patch.object(live_fetch, "log", _Rec10()):
        return live_fetch.fetch_live(client=cl, progress=during)


_api10.set_stop_event(None)
_cl = _client429()
_res = _real10(_cl)
check("H2 fetch_live: a 429 ends the loop after one endpoint (own stop signal), nothing is written, no signal stays behind",
      len(_cl.calls) == 1 and _res["ok"] is False and cfg.LIVE_FILE.read_bytes() == _before10 and _api10._stop_event is None)
_cl = _client429(good=99)
check("H2 fetch_live: the next fetch works again", _real10(_cl)["ok"] is True and len(_cl.calls) == 8)
_ev10 = _thr10.Event()
_api10.set_stop_event(_ev10)
_cl = _client429()
_real10(_cl)
check("H2 fetch_live: a registered signal is used and stays registered", len(_cl.calls) == 1 and _ev10.is_set() and _api10._stop_event is _ev10)
_api10.set_stop_event(None)
_ev10b = _thr10.Event()
_real10(_client429(good=99), during=lambda m: _api10.set_stop_event(_ev10b) if "steps" in m else None)
check("H2 fetch_live: the signal of a sync that starts meanwhile is not taken away", _api10._stop_event is _ev10b)
_api10.set_stop_event(None)

# ══════════════════════════════════════════════════════════════════════════════
#  H3. Variant B — today's snapshot through the Personal API (v1.7.9.12)
#  The real PersonalApi with a made-up session and key: no network, no Credential Manager.
# ══════════════════════════════════════════════════════════════════════════════
section("H3. garmin_live_fetch — variant B")
import build_variant as _bv3
import garmin_personal_api as _papi3
import garmin_personal_key as _pkey3
from datetime import date as _date3
_sys10.path.append(str(_P10(__file__).resolve().parent.parent))     # src/, for the maps package
from maps import health_map as _hm3

_DAY3   = _date3.today().isoformat()
_KEY3   = "FAKE-PERSONAL-KEY-0123456789"
_TOKEN3 = "aaaaaaaa.bbbbbbbb.cccccccc"
_TS3    = 1_800_000_000_000                       # 2027-01-15T08:00:00 UTC
_BODIES3 = {
    "dailySleep": {"calendarDate": _DAY3, "sleepTimeSeconds": 25200, "deepSleepSeconds": 6300,
                   "sleepScores": {"overall": {"value": 81, "qualifierKey": "GOOD"}}},
    "dailyHeartRate": {"startTimestampGMT": _DAY3 + "T00:00:00.0", "startTimestampLocal": _DAY3 + "T01:00:00.0",
                       "endTimestampGMT": _DAY3 + "T23:00:00.0", "endTimestampLocal": _DAY3 + "T23:59:00.0",
                       "heartRateValues": [[_TS3, 61], [_TS3 + 120000, 64]]},
    "hrv-service": {"hrvSummary": {"lastNightAvg": 47}},
    "dailysummaries": {"data": [{"calendarDate": _DAY3, "movement": {"steps": {"value": 4321}},
                                 "bodyBattery": {"latestValue": 58}, "stress": {"avgLevel": 27}}]},
}


class _Resp3:
    def __init__(self, status, text):
        self.status_code, self.text = status, text


class _Session3:
    """Answers by path part; `status` maps a path part (or "token") to an HTTP status, `empty` answers 204."""

    def __init__(self, status=None, empty=False):
        self.status, self.empty, self.urls, self.closed = status or {}, empty, [], 0

    def post(self, url, headers, timeout):
        self.urls.append(url)
        return _Resp3(self.status.get("token", 200), _TOKEN3)

    def get(self, url, params, headers, timeout):
        self.urls.append(url)
        part = next(k for k in _BODIES3 if k in url)
        if self.empty:
            return _Resp3(204, "")
        return _Resp3(self.status.get(part, 200), json.dumps(_BODIES3[part]))

    def close(self):
        self.closed += 1


def _run3(session, key=(_KEY3, None)):
    lines, log3, states = [], _Rec10(), []
    with patch.object(_bv3, "BUILD_VARIANT", "B"), patch.object(_pkey3, "get_key_status", return_value=key), \
            patch.object(_papi3, "_new_session", return_value=session), patch.object(_papi3.time, "sleep"), \
            patch.object(live_fetch, "log", log3), \
            patch.object(live_fetch.garmin_api, "login") as login, \
            patch.object(live_fetch.garmin_api, "set_stop_event") as stop:
        res = live_fetch.fetch_live(progress=lines.append, state_cb=lambda k, s: states.append(k))
    said = "\n".join(lines) + "\n" + repr(log3.__dict__)
    return res, said, login.called or stop.called or bool(states)


_s3 = _Session3()
_res3, _said3, _touched3 = _run3(_s3)
_live3 = json.loads(cfg.LIVE_FILE.read_text(encoding="utf-8"))
check("H3 B: ok, one token and four calls, session closed", _res3 == {"ok": True, "failed_endpoints": []}
      and len(_s3.urls) == 5 and _s3.closed == 1)
check("H3 B: the file holds date, synced_at and the five sections, today",
      sorted(_live3) == ["date", "heart_rates", "hrv", "sleep", "stress", "synced_at", "user_summary"]
      and _live3["date"] == _DAY3)
check("H3 B: no login, no stop event, no indicator", not _touched3)
check("H3 B: neither key nor token in the file, on the screen or in the log",
      all(x not in cfg.LIVE_FILE.read_text(encoding="utf-8") + _said3 for x in (_KEY3, _TOKEN3)))


def _value3(field):
    return _hm3.get(field, _DAY3, _DAY3, resolution="live")["garmin"]


check("H3 B: the live readers give sleep score, duration, deep share and HRV",
      [_value3(f)["values"][0]["value"] for f in ("sleep_score", "sleep_duration", "sleep_deep_pct", "hrv_last_night")]
      == [81, 7.0, 25.0, 47])
_hr3 = _value3("heart_rate_series")["values"][0]["series"]
check("H3 B: the heart-rate curve is read with the device offset (+1 h)",
      [p["value"] for p in _hr3] == [61, 64] and _hr3[0]["ts"] == "2027-01-15T09:00:00")

import importlib.util as _ilu3
_spec3 = _ilu3.spec_from_file_location(
    "live_dash3", _P10(__file__).resolve().parent.parent / "dashboards" / "live_tracking_html_dash.py")
_dash3 = _ilu3.module_from_spec(_spec3)
_spec3.loader.exec_module(_dash3)
_tiles3 = _dash3.build("", "", {})["today"]
check("H3 B: the three tiles without a curve show the day values with their notes",
      [(_tiles3[k]["current"], _tiles3[k].get("note")) for k in ("body_battery", "steps", "stress")]
      == [(58, "latest value"), (4321, "total today"), (27, "average today")])
check("H3 B: the heart-rate tile keeps its curve and has no note",
      _tiles3["heart_rate"]["current"] == 64 and "note" not in _tiles3["heart_rate"])

_before3 = cfg.LIVE_FILE.read_bytes()
for _name3, _sess3, _kw3, _calls3 in (
        ("no key stored",             _Session3(),                                  {"key": (None, None)}, 0),
        ("429 at the token",          _Session3(status={"token": 429}),             {}, 1),
        ("429 at the second call",    _Session3(status={"dailyHeartRate": 429}),    {}, 3),
        ("429 at the fourth call",    _Session3(status={"dailysummaries": 429}),    {}, 5),
        ("all four answers empty",    _Session3(empty=True),                        {}, 5),
        ("all four calls fail",       _Session3(status={k: 500 for k in _BODIES3}), {}, 5)):
    _r3, _said3, _ = _run3(_sess3, **_kw3)
    check(f"H3 B: {_name3} -> ok False, {_calls3} requests, live.json the same byte for byte",
          _r3["ok"] is False and len(_sess3.urls) == _calls3 and cfg.LIVE_FILE.read_bytes() == _before3
          and _KEY3 not in _said3 and _TOKEN3 not in _said3)

class _Expired3(_Session3):
    """The first data call answers 401, every later one is normal: one token renewal and one repeat."""

    def get(self, url, params, headers, timeout):
        if len(self.urls) == 1:
            self.urls.append(url)
            return _Resp3(401, "")
        return super().get(url, params, headers, timeout)


_s3 = _Expired3()
_r3, _said3, _ = _run3(_s3)
check("H3 B: one 401 -> token renewed, call repeated, everything there (7 requests)",
      _r3 == {"ok": True, "failed_endpoints": []} and len(_s3.urls) == 7)

_r3, _said3, _ = _run3(_Session3(status={"hrv-service": 500}))
_live3 = json.loads(cfg.LIVE_FILE.read_text(encoding="utf-8"))
check("H3 B: one failed call -> the others are written, the failure is named",
      _r3 == {"ok": True, "failed_endpoints": ["hrv"]} and "hrv" not in _live3 and "sleep" in _live3)
check("H3 B: one failed call -> the closing line counts 3 of 4", "Live fetch complete (3/4 endpoints)" in _said3)
check("H3 B: the call budget is token, four calls, one renewal and its repeat", live_fetch._PERSONAL_MAX_CALLS == 7)

_r3, _said3, _ = _run3(_Session3(status={"dailysummaries": 500}))
_live3 = json.loads(cfg.LIVE_FILE.read_text(encoding="utf-8"))
check("H3 B: the day summary fails -> the other three sections are written, no day values",
      _r3 == {"ok": True, "failed_endpoints": ["user_summary"]} and "user_summary" not in _live3
      and "stress" not in _live3 and "heart_rates" in _live3)

cfg.LIVE_FILE.write_text(json.dumps({"date": _DAY3, "steps": [{"startGMT": _DAY3 + "T08:00:00.0", "steps": 12}],
                                     "user_summary": {"totalSteps": 999}}), encoding="utf-8")
_tile3 = _dash3.build("", "", {})["today"]["steps"]
check("H3: a tile with a curve keeps the curve's value, the day value does not replace it",
      _tile3["current"] == 12 and "note" not in _tile3)

# -- the module directory is put in front of sys.path on import (last test: it reloads the module) ------
_sp_saved = list(_sys10.path)
try:
    _sys10.path.insert(0, "gla_sentinel_path")
    importlib.reload(live_fetch)
    _front = _sys10.path[0]
    _sentinel_at = _sys10.path.index("gla_sentinel_path")
finally:
    _sys10.path[:] = _sp_saved
check("H2 garmin_live_fetch import: its own folder is inserted at position 0 of sys.path",
      _front == str(_P10(live_fetch.__file__).parent) and _sentinel_at == 1)

summary()
