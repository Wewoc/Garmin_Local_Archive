#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_personal_api.py — garmin_personal_api (the Personal API access module, v1.7.9.2, block P1b)

Run from the project folder:
    python tests/test_personal_api.py

No network, no real key, no real keyring: the module is driven with a fake session (a scripted stand-in for
requests.Session), a fake clock and a fake sleep. The key and the tokens used here are sentinel strings; the
tests look for them in exception texts, str/repr/traceback of every exception, the log lines of the module and
the output of root-logger handlers (also one that existed before the key was registered, like the console
handler of logging.basicConfig). Logging is switched on for those tests (gla_testenv disables it), and each
log test has a counter-test that shows it would fail without the protection it checks.

Sections 20 to 24 (block P1c) cover the hardening of the module (a key or token with inner whitespace, a status or
body of the wrong type, a body nested too deep) and the connection test.

Shared setup and helpers live in gla_testenv.py.
"""

import ast
import contextlib
import io
import logging
import re
import subprocess
import sys
import traceback
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from gla_testenv import _TMPDIR  # sets up the environment; must precede garmin_* imports
from support import check, section, summary

_SRC = Path(__file__).parent.parent


class _NoRealKeyring:
    """Stands in for keyring: any use means a test reached the real credential manager."""
    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        raise AssertionError(f"the real keyring was used ({name})")


sys.modules["keyring"] = _NoRealKeyring()

import garmin_personal_key  # noqa: E402
import garmin_personal_api as pa  # noqa: E402
import garmin_redact  # noqa: E402

KEY = "PKEY-sentinel-3f9a7c1e5b2d4086-DO-NOT-LEAK"
KEYID = "KEYID-7c2e91ab-5d0f-4a63-9b18-e4f7a0c3d521"
BODY_404 = '{"error":"NotFoundException","message":"Personal API Key ' + KEYID + ' does not exist"}'
D = date(2026, 12, 1)
S = date(2026, 11, 20)


# ══════════════════════════════════════════════════════════════════════════════
#  Fakes
# ══════════════════════════════════════════════════════════════════════════════

class _Resp:
    def __init__(self, status, text=""):
        self.status_code = status
        self._text = text

    @property
    def text(self):
        if isinstance(self._text, BaseException):
            raise self._text
        return self._text


class _Clock:
    """A clock that only moves when the test (or the fake sleep) moves it."""
    def __init__(self, t=1000.0):
        self.t = t
        self.sleeps = []

    def __call__(self):
        return self.t

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.t += seconds


class _Fake:
    """A scripted requests.Session: queues of answers (a response, or an exception to raise), else a default answer."""
    def __init__(self, clock=None, post_queue=None, get_queue=None):
        self.clock = clock
        self.requests = []
        self.post_queue = list(post_queue or [])
        self.get_queue = list(get_queue or [])
        self.tokens = []          # every token the fake handed out
        self.closed = 0

    def _take(self, queue):
        item = queue.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    def post(self, url, headers=None, timeout=None):
        self.requests.append({"method": "POST", "url": url, "params": None, "headers": dict(headers or {}),
                              "timeout": timeout, "t": self.clock() if self.clock else None})
        if self.post_queue:
            return self._take(self.post_queue)
        n = len(self.tokens) + 1
        token = f"hdr{n}.pay{n}-SENTINEL-TOKEN-DO-NOT-LEAK.sig{n}"
        self.tokens.append(token)
        return _Resp(200, token + "\n")

    def get(self, url, params=None, headers=None, timeout=None):
        self.requests.append({"method": "GET", "url": url, "params": params, "headers": dict(headers or {}),
                              "timeout": timeout, "t": self.clock() if self.clock else None})
        if self.get_queue:
            return self._take(self.get_queue)
        return _Resp(200, '{"ok": true}')

    def close(self):
        self.closed += 1

    def posts(self):
        return [r for r in self.requests if r["method"] == "POST"]

    def gets(self):
        return [r for r in self.requests if r["method"] == "GET"]


def _api(key=KEY, post_queue=None, get_queue=None, **kw):
    """A PersonalApi on a fake session with a fake clock; the redaction registry starts empty."""
    garmin_redact.clear_secrets()
    clock = _Clock()
    fake = _Fake(clock, post_queue, get_queue)
    api = pa.PersonalApi(key=key, session=fake, clock=clock, sleep=clock.sleep, **kw)
    return api, fake, clock


def _catch(fn, *args, **kw):
    """The exception fn raises, or None."""
    try:
        fn(*args, **kw)
    except BaseException as e:  # noqa: BLE001
        return e
    return None


def _blob(e):
    """Everything that can be printed of an exception: str, repr, args and the formatted traceback."""
    return str(e) + repr(e) + repr(e.args) + "".join(traceback.format_exception(type(e), e, e.__traceback__))


def _clean(text, *secrets):
    return not any(s in text for s in secrets)


@contextlib.contextmanager
def _logging_on():
    """Switches logging on (gla_testenv disables it) and sets the root logger and the module logger to DEBUG."""
    root = logging.getLogger()
    old_level, old_disable, old_mod = root.level, logging.root.manager.disable, pa.log.level
    logging.disable(logging.NOTSET)
    root.setLevel(logging.DEBUG)
    pa.log.setLevel(logging.DEBUG)
    try:
        yield
    finally:
        pa.log.setLevel(old_mod)
        root.setLevel(old_level)
        logging.disable(old_disable)


class _Cap(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.records = []

    def emit(self, record):
        self.records.append(record)


@contextlib.contextmanager
def _module_log():
    """Captures every record of the module's own logger."""
    cap = _Cap()
    with _logging_on():
        pa.log.addHandler(cap)
        try:
            yield cap
        finally:
            pa.log.removeHandler(cap)


@contextlib.contextmanager
def _root_streams():
    """
    Two handlers on the root logger that exist BEFORE any key is registered: the one logging.basicConfig creates and
    a StreamHandler of our own, both writing to a StringIO. The handlers that were there are put back afterwards.
    """
    root = logging.getLogger()
    saved = list(root.handlers)
    for h in saved:
        root.removeHandler(h)
    buf_basic, buf_own = io.StringIO(), io.StringIO()
    with _logging_on():
        logging.basicConfig(stream=buf_basic, level=logging.DEBUG, format="%(name)s %(levelname)s %(message)s")
        own = logging.StreamHandler(buf_own)
        own.setFormatter(logging.Formatter("%(name)s %(levelname)s %(message)s"))
        root.addHandler(own)
        basic = [h for h in root.handlers if h is not own]
        try:
            yield buf_basic, buf_own, basic, own
        finally:
            for h in list(root.handlers):
                root.removeHandler(h)
            for h in saved:
                root.addHandler(h)


# ══════════════════════════════════════════════════════════════════════════════
#  1. Constants and the endpoint table
# ══════════════════════════════════════════════════════════════════════════════
section("1. Constants and endpoint table")

check("1 constants: BASE_URL, TOKEN_PATH, delay, timeout, renewal",
      pa.BASE_URL == "https://personal.connectapi.garmin.com"
      and pa.TOKEN_PATH == "/personalapitoken-service/personal-api/personal-api-key/token"
      and pa.REQUEST_DELAY_SECONDS == 1.0 and pa.TIMEOUT_SECONDS == 30 and pa.TOKEN_RENEW_SECONDS == 23 * 3600)

_EXPECTED_TABLE = {
    "sleep_day":         ("/sleep-service/sleep/dailySleep", {"date": "{date}"}, "day", None),
    "heartrate_day":     ("/wellness-service/wellness/dailyHeartRate", {"date": "{date}"}, "day", None),
    "hrv_day":           ("/hrv-service/hrv/{date}", {}, "day", None),
    "spo2_day":          ("/wellness-service/wellness/daily/spo2acclimation/{date}", {}, "day", None),
    "dailysummaries_v2": ("/usersummary-service/v2/dailysummaries", {"startDate": "{start}", "endDate": "{end}"}, "range", 366),
    "sleep_summaries":   ("/sleep-service/sleep/dailySleepSummariesByDate", {"startDate": "{start}", "endDate": "{end}"}, "range", 32),
    "body_battery":      ("/wellness-service/wellness/bodyBattery/reports/daily", {"startDate": "{start}", "endDate": "{end}"}, "range", 31),
    "steps_daily":       ("/usersummary-service/stats/steps/daily/{start}/{end}", {}, "range", 28),
    "stress_daily":      ("/usersummary-service/stats/stress/daily/{start}/{end}", {}, "range", 28),
    "hrv_daily_range":   ("/hrv-service/hrv/daily/{start}/{end}", {}, "range", 367),
    "maxmet_daily":      ("/metrics-service/metrics/maxmet/daily/{start}/{end}", {}, "range", None),
    "activities_search": ("/activitylist-service/activities/search/activities",
                          {"start": 0, "limit": 100, "startDate": "{start}", "endDate": "{end}"}, "range", None),
}
check("1 the table holds exactly the 12 verified endpoints with these paths, parameters, styles and max_days",
      {n: (e["path"], e["params"], e["style"], e["max_days"]) for n, e in pa.ENDPOINTS.items()} == _EXPECTED_TABLE)
check("1 the unverified and the excluded endpoints are not in the table",
      not ({"usersummary_daily", "heartrate_zones", "menstrual_summary", "menstrual_dayview", "nutrition_logs", "weight_range",
            "weight_all", "weightgoal_effective", "hydration_daily", "fitnessage_day", "wellness_activity_range", "activity_types",
            "user_settings"} & set(pa.ENDPOINTS)))
check("1 every entry has the four fields and a known style",
      all(set(e) == {"path", "params", "style", "max_days"} and e["style"] in ("day", "range") for e in pa.ENDPOINTS.values()))
check("1 the style agrees with the placeholders (day: {date}; range: {start}/{end})",
      all(("{date}" in e["path"] + repr(e["params"])) == (e["style"] == "day") for e in pa.ENDPOINTS.values())
      and all((("{start}" in e["path"] + repr(e["params"])) and ("{end}" in e["path"] + repr(e["params"]))) == (e["style"] == "range")
              for e in pa.ENDPOINTS.values()))

# ══════════════════════════════════════════════════════════════════════════════
#  2. Class relations
# ══════════════════════════════════════════════════════════════════════════════
section("2. Exception classes")

check("2 PersonalKeyError, PersonalRateLimited, PersonalAuthError, PersonalBudgetExhausted are PersonalStopError",
      all(issubclass(c, pa.PersonalStopError) for c in
          (pa.PersonalKeyError, pa.PersonalRateLimited, pa.PersonalAuthError, pa.PersonalBudgetExhausted)))
check("2 PersonalRequestError and PersonalTruncatedError are not stop errors",
      not issubclass(pa.PersonalRequestError, pa.PersonalStopError) and not issubclass(pa.PersonalTruncatedError, pa.PersonalStopError))
check("2 all of them are PersonalApiError (and Exception)",
      all(issubclass(c, pa.PersonalApiError) for c in
          (pa.PersonalStopError, pa.PersonalKeyError, pa.PersonalRateLimited, pa.PersonalAuthError, pa.PersonalBudgetExhausted,
           pa.PersonalRequestError, pa.PersonalTruncatedError)) and issubclass(pa.PersonalApiError, Exception))
check("2 the stop classes are separate from each other (no one is the subclass of another)",
      not any(issubclass(a, b) for a in (pa.PersonalKeyError, pa.PersonalRateLimited, pa.PersonalAuthError, pa.PersonalBudgetExhausted)
              for b in (pa.PersonalKeyError, pa.PersonalRateLimited, pa.PersonalAuthError, pa.PersonalBudgetExhausted) if a is not b))
_e = pa.PersonalApiError("fixed text")
check("2 .status defaults to None, can be set, and the text is the only argument",
      _e.status is None and pa.PersonalApiError("x", 429).status == 429 and _e.args == ("fixed text",))

# ══════════════════════════════════════════════════════════════════════════════
#  3. Key handling
# ══════════════════════════════════════════════════════════════════════════════
section("3. Key handling")

# a key handed in: registered in every case, and the key store is not asked
garmin_redact.clear_secrets()
with patch.object(garmin_personal_key, "get_key_status", side_effect=AssertionError("the key store must not be asked")):
    api, fake, clock = _api(key=f"  {KEY}\n")
check("3 a key handed in is trimmed, registered with garmin_redact as [PERSONAL_API_KEY], and the key store is not asked",
      garmin_redact.redact(KEY) == "[PERSONAL_API_KEY]" and api._key == KEY and fake.requests == [])

# key from the store
with patch.object(garmin_personal_key, "get_key_status", return_value=(KEY, None)):
    garmin_redact.clear_secrets()
    api = pa.PersonalApi(session=_Fake())
check("3 without key= the key comes from garmin_personal_key.get_key_status() and is registered",
      api._key == KEY and garmin_redact.redact(KEY) == "[PERSONAL_API_KEY]")

with patch.object(garmin_personal_key, "get_key_status", return_value=(None, None)):
    _s = _Fake()
    e = _catch(pa.PersonalApi, session=_s)
check("3 no key stored (None, None) -> PersonalKeyError with fixed text, no request",
      isinstance(e, pa.PersonalKeyError) and "No Personal API key is stored" in str(e) and e.status is None and _s.requests == [])

with patch.object(garmin_personal_key, "get_key_status", return_value=(None, "Windows Credential Manager could not be read (OSError)")):
    _s = _Fake()
    e = _catch(pa.PersonalApi, session=_s)
check("3 a read error (None, text) -> PersonalKeyError, the fixed text of the key store is carried, no request",
      isinstance(e, pa.PersonalKeyError) and "could not be read" in str(e) and "(OSError)" in str(e) and _s.requests == [])

with patch.object(garmin_personal_key, "get_key_status", side_effect=RuntimeError(f"boom {KEY}")):
    _s = _Fake()
    e = _catch(pa.PersonalApi, session=_s)
check("3 get_key_status raising -> PersonalKeyError with the type name only; no key, no cause, no context, no request",
      isinstance(e, pa.PersonalKeyError) and "(RuntimeError)" in str(e) and _clean(_blob(e), KEY)
      and e.__cause__ is None and e.__context__ is None and _s.requests == [])

for _bad, _what in (("", "empty"), ("   ", "blank"), (None, "None with an empty store"), (12345678, "a number"), (b"abcdefghij", "bytes")):
    _s = _Fake()
    garmin_redact.clear_secrets()
    if _bad is None:
        with patch.object(garmin_personal_key, "get_key_status", return_value=(None, None)):
            e = _catch(pa.PersonalApi, session=_s)
    else:
        e = _catch(pa.PersonalApi, key=_bad, session=_s)
    check(f"3 a key that is {_what} -> PersonalKeyError, no request", isinstance(e, pa.PersonalKeyError) and _s.requests == [])

garmin_redact.clear_secrets()
_s = _Fake()
e = _catch(pa.PersonalApi, key="short12", session=_s)
check("3 a key too short to be masked (7 characters) -> PersonalKeyError without a request, and nothing registered",
      isinstance(e, pa.PersonalKeyError) and "too short" in str(e) and _s.requests == [] and garmin_redact._registry == ())
check("3 ... 8 characters are enough", isinstance(_catch(pa.PersonalApi, key="eight888", session=_Fake()), type(None)))

garmin_redact.clear_secrets()
with patch.object(garmin_redact, "register_secret", side_effect=RuntimeError(f"registry broken {KEY}")):
    _s = _Fake()
    e = _catch(pa.PersonalApi, key=KEY, session=_s)
check("3 register_secret raising -> PersonalKeyError (type name only), no cause, no context, no request",
      isinstance(e, pa.PersonalKeyError) and "(RuntimeError)" in str(e) and _clean(_blob(e), KEY)
      and e.__cause__ is None and e.__context__ is None and _s.requests == [])

_made = []
with patch.object(pa, "_new_session", side_effect=lambda: _made.append(1) or _Fake()):
    garmin_redact.clear_secrets()
    pa.PersonalApi(key=KEY)
check("3 without session= a session is created by _new_session (requests, imported there)", _made == [1])
_real = pa._new_session()
check("3 _new_session returns a requests session", hasattr(_real, "get") and hasattr(_real, "post") and hasattr(_real, "close"))
_real.close()

# ══════════════════════════════════════════════════════════════════════════════
#  4. Token exchange
# ══════════════════════════════════════════════════════════════════════════════
section("4. Token exchange")

api, fake, clock = _api()
check("4 nothing is sent by the constructor", fake.requests == [] and api.calls_made == 0)
api.connect()
_r = fake.requests[0]
check("4 connect(): one POST to BASE_URL + TOKEN_PATH with the timeout, no parameters",
      len(fake.requests) == 1 and _r["method"] == "POST" and _r["url"] == pa.BASE_URL + pa.TOKEN_PATH
      and _r["timeout"] == pa.TIMEOUT_SECONDS and _r["params"] is None)
check("4 headers: Accept */* and Authorization: ApiKey <key>, nothing else",
      _r["headers"] == {"Accept": "*/*", "Authorization": f"ApiKey {KEY}"})
check("4 the token (trimmed JWT) is kept and registered as [PERSONAL_API_TOKEN]; the key stays registered",
      api._token == fake.tokens[0] and garmin_redact.redact(fake.tokens[0]) == "[PERSONAL_API_TOKEN]"
      and garmin_redact.redact(KEY) == "[PERSONAL_API_KEY]")
check("4 calls_made counts the token exchange", api.calls_made == 1)

# ══════════════════════════════════════════════════════════════════════════════
#  5. Data calls: path and parameters per endpoint
# ══════════════════════════════════════════════════════════════════════════════
section("5. Data calls")

_S_ = S.isoformat()
_E_ = D.isoformat()
_EXPECT_DAY = {   # fetch_day(name, D) -> (path, params as handed to the session)
    "sleep_day":         ("/sleep-service/sleep/dailySleep", {"date": _E_}),
    "heartrate_day":     ("/wellness-service/wellness/dailyHeartRate", {"date": _E_}),
    "hrv_day":           (f"/hrv-service/hrv/{_E_}", None),
    "spo2_day":          (f"/wellness-service/wellness/daily/spo2acclimation/{_E_}", None),
    # range endpoints called for one day: start == end (like the probe)
    "dailysummaries_v2": ("/usersummary-service/v2/dailysummaries", {"startDate": _E_, "endDate": _E_}),
    "sleep_summaries":   ("/sleep-service/sleep/dailySleepSummariesByDate", {"startDate": _E_, "endDate": _E_}),
    "body_battery":      ("/wellness-service/wellness/bodyBattery/reports/daily", {"startDate": _E_, "endDate": _E_}),
    "steps_daily":       (f"/usersummary-service/stats/steps/daily/{_E_}/{_E_}", None),
    "stress_daily":      (f"/usersummary-service/stats/stress/daily/{_E_}/{_E_}", None),
    "hrv_daily_range":   (f"/hrv-service/hrv/daily/{_E_}/{_E_}", None),
    "maxmet_daily":      (f"/metrics-service/metrics/maxmet/daily/{_E_}/{_E_}", None),
    "activities_search": ("/activitylist-service/activities/search/activities",
                          {"start": 0, "limit": 100, "startDate": _E_, "endDate": _E_}),
}
_EXPECT_RANGE = {   # fetch_range(name, S, D)
    "dailysummaries_v2": ("/usersummary-service/v2/dailysummaries", {"startDate": _S_, "endDate": _E_}),
    "sleep_summaries":   ("/sleep-service/sleep/dailySleepSummariesByDate", {"startDate": _S_, "endDate": _E_}),
    "body_battery":      ("/wellness-service/wellness/bodyBattery/reports/daily", {"startDate": _S_, "endDate": _E_}),
    "steps_daily":       (f"/usersummary-service/stats/steps/daily/{_S_}/{_E_}", None),
    "stress_daily":      (f"/usersummary-service/stats/stress/daily/{_S_}/{_E_}", None),
    "hrv_daily_range":   (f"/hrv-service/hrv/daily/{_S_}/{_E_}", None),
    "maxmet_daily":      (f"/metrics-service/metrics/maxmet/daily/{_S_}/{_E_}", None),
    "activities_search": ("/activitylist-service/activities/search/activities",
                          {"start": 0, "limit": 100, "startDate": _S_, "endDate": _E_}),
}
check("5 the test covers every endpoint of the table (day and range)", set(_EXPECT_DAY) == set(pa.ENDPOINTS)
      and set(_EXPECT_RANGE) == {n for n, e in pa.ENDPOINTS.items() if e["style"] == "range"})

for _name, (_path, _params) in _EXPECT_DAY.items():
    api, fake, clock = _api()
    api.connect()
    _res = api.fetch_day(_name, D)
    _g = fake.gets()[0]
    check(f"5 fetch_day({_name}): GET, path and parameters, Bearer + Accept application/json, timeout",
          _res == (200, {"ok": True}) and len(fake.gets()) == 1 and _g["url"] == pa.BASE_URL + _path and _g["params"] == _params
          and _g["headers"] == {"Accept": "application/json", "Authorization": f"Bearer {fake.tokens[0]}"}
          and _g["timeout"] == pa.TIMEOUT_SECONDS)

for _name, (_path, _params) in _EXPECT_RANGE.items():
    api, fake, clock = _api()
    api.connect()
    _res = api.fetch_range(_name, S, D)
    _g = fake.gets()[0]
    check(f"5 fetch_range({_name}): path and parameters with start and end, Bearer token",
          _res == (200, {"ok": True}) and _g["url"] == pa.BASE_URL + _path and _g["params"] == _params
          and _g["headers"]["Authorization"] == f"Bearer {fake.tokens[0]}")

api2, fake2, clock2 = _api(post_queue=[_Resp(200, "  hh.pp.ss-token  \n")])
api2.connect()
api2.fetch_day("sleep_day", D)
check("5 the Authorization header carries the trimmed token", fake2.gets()[0]["headers"]["Authorization"] == "Bearer hh.pp.ss-token")

# ══════════════════════════════════════════════════════════════════════════════
#  6. fetch before connect, argument checks
# ══════════════════════════════════════════════════════════════════════════════
section("6. connect() is mandatory; range and argument checks")

api, fake, clock = _api()
e = _catch(api.fetch_day, "sleep_day", D)
check("6 fetch_day before connect() -> PersonalApiError (not a stop error) with fixed text, no request",
      type(e) is pa.PersonalApiError and "connect() must be called" in str(e) and fake.requests == [])
e = _catch(api.fetch_range, "steps_daily", S, D)
check("6 fetch_range before connect() -> the same", type(e) is pa.PersonalApiError and fake.requests == [])
api.connect()
check("6 after connect() the fetch works", api.fetch_day("sleep_day", D)[0] == 200)

for _name, _ep in pa.ENDPOINTS.items():
    if _ep["style"] != "range":
        continue
    api, fake, clock = _api()
    api.connect()
    _m = _ep["max_days"]
    if _m is None:
        _n0 = len(fake.requests)
        _res = api.fetch_range(_name, date(2020, 1, 1), date(2020, 1, 1) + timedelta(days=5000))
        check(f"6 {_name}: max_days None = no check (5001 days go through)", _res[0] == 200 and len(fake.requests) == _n0 + 1)
        continue
    _start = date(2026, 1, 1)
    _res = api.fetch_range(_name, _start, _start + timedelta(days=_m - 1))
    _n0 = len(fake.requests)
    e = _catch(api.fetch_range, _name, _start, _start + timedelta(days=_m))
    check(f"6 {_name}: {_m} days are allowed, {_m + 1} are a ValueError before any request",
          _res[0] == 200 and isinstance(e, ValueError) and "longer than this endpoint allows" in str(e) and len(fake.requests) == _n0)

api, fake, clock = _api()
api.connect()
_n0 = len(fake.requests)
e = _catch(api.fetch_range, "steps_daily", D, D - timedelta(days=1))
check("6 end before start -> ValueError, no request", isinstance(e, ValueError) and len(fake.requests) == _n0)
e = _catch(api.fetch_range, "sleep_day", S, D)
check("6 fetch_range on a day endpoint -> ValueError, no request", isinstance(e, ValueError) and len(fake.requests) == _n0)
e = _catch(api.fetch_day, "no_such_endpoint", D)
check("6 an unknown endpoint name -> ValueError that does not echo the name", isinstance(e, ValueError) and "no_such_endpoint" not in str(e))
e = _catch(api.fetch_day, "sleep_day", datetime(2026, 12, 1, 8, 30))
check("6 a datetime is not a day -> ValueError", isinstance(e, ValueError))
e = _catch(api.fetch_day, "sleep_day", "2026-12-01")
check("6 a text is not a day -> ValueError", isinstance(e, ValueError))
e = _catch(api.fetch_range, "steps_daily", S, "2026-12-01")
check("6 a text as the end date -> ValueError, and none of the argument errors sent a request", isinstance(e, ValueError) and len(fake.requests) == _n0)
check("6 fetch_day on a range endpoint is always one day (no max_days problem)",
      api.fetch_day("steps_daily", D)[0] == 200 and api.fetch_day("hrv_daily_range", D)[0] == 200)

# ══════════════════════════════════════════════════════════════════════════════
#  7. 401 and 404 on the token exchange
# ══════════════════════════════════════════════════════════════════════════════
section("7. Rejected key (401, 404)")

for _status, _body in ((401, ""), (404, BODY_404)):
    api, fake, clock = _api(post_queue=[_Resp(_status, _body)])
    e = _catch(api.connect)
    check(f"7 HTTP {_status} on the token exchange -> PersonalKeyError with .status {_status}, before any data request",
          isinstance(e, pa.PersonalKeyError) and e.status == _status and fake.gets() == [] and len(fake.requests) == 1)
    check(f"7 HTTP {_status}: the text names the status and says what to do, and holds neither key, token, key id nor body",
          f"HTTP {_status}" in str(e) and "check or recreate the key" in str(e) and _clean(_blob(e), KEY, KEYID, "NotFoundException", "does not exist"))
    check(f"7 HTTP {_status}: no __cause__, no __context__", e.__cause__ is None and e.__context__ is None)
    e2 = _catch(api.fetch_day, "sleep_day", D)
    e3 = _catch(api.connect)
    check(f"7 HTTP {_status}: latched — fetch_day and connect() raise the same class and status again, new instances, no request",
          type(e2) is pa.PersonalKeyError and type(e3) is pa.PersonalKeyError and e2.status == _status and e3.status == _status
          and str(e2) == str(e) and e2 is not e and e3 is not e and len(fake.requests) == 1)

check("7 HTTP 404 on the token exchange is never an HTTP-error PersonalRequestError", not isinstance(e, pa.PersonalRequestError))

# a key that is rejected on the renewal inside a fetch
api, fake, clock = _api(get_queue=[_Resp(401, "")])
api.connect()
fake.post_queue = [_Resp(404, BODY_404)]
e = _catch(api.fetch_day, "sleep_day", D)
check("7 a 404 on the renewal after a 401 -> PersonalKeyError (404), latched",
      isinstance(e, pa.PersonalKeyError) and e.status == 404 and isinstance(_catch(api.fetch_day, "sleep_day", D), pa.PersonalKeyError)
      and _clean(_blob(e), KEYID))

# other token problems are not stop errors
api, fake, clock = _api(post_queue=[_Resp(500, "oops " + KEYID)])
e = _catch(api.connect)
check("7 HTTP 500 on the token exchange -> PersonalRequestError (status 500), not a stop error, no body in the text",
      isinstance(e, pa.PersonalRequestError) and not isinstance(e, pa.PersonalStopError) and e.status == 500 and _clean(_blob(e), KEYID, "oops"))
api.connect()
check("7 ... and nothing is latched: the next connect() works", api._token is not None)

# ══════════════════════════════════════════════════════════════════════════════
#  8. 429
# ══════════════════════════════════════════════════════════════════════════════
section("8. HTTP 429 and latching")

api, fake, clock = _api(post_queue=[_Resp(429, "slow down")])
e = _catch(api.connect)
_n = len(fake.requests)
e2 = _catch(api.fetch_day, "sleep_day", D)
e3 = _catch(api.connect)
check("8 429 on the token exchange -> PersonalRateLimited (status 429); then no further request, same error again",
      isinstance(e, pa.PersonalRateLimited) and e.status == 429 and type(e2) is pa.PersonalRateLimited and type(e3) is pa.PersonalRateLimited
      and e2.status == 429 and str(e2) == str(e) and e2 is not e and len(fake.requests) == _n == 1 and "slow down" not in _blob(e))

api, fake, clock = _api(get_queue=[_Resp(429, '{"msg":"slow down"}')])
api.connect()
e = _catch(api.fetch_day, "sleep_day", D)
_n = len(fake.requests)
e2 = _catch(api.fetch_day, "heartrate_day", D)
e3 = _catch(api.fetch_range, "steps_daily", S, D)
e4 = _catch(api.connect)
check("8 429 on a data call -> PersonalRateLimited; latched for fetch_day, fetch_range and connect(), no further request",
      isinstance(e, pa.PersonalRateLimited) and e.status == 429 and all(type(x) is pa.PersonalRateLimited for x in (e2, e3, e4))
      and len(fake.requests) == _n == 2 and "slow down" not in _blob(e) and e.__cause__ is None and e.__context__ is None)

# ══════════════════════════════════════════════════════════════════════════════
#  9. 401 on a data call
# ══════════════════════════════════════════════════════════════════════════════
section("9. HTTP 401 on a data call")

api, fake, clock = _api(get_queue=[_Resp(401, ""), _Resp(401, "")])
api.connect()
e = _catch(api.fetch_day, "sleep_day", D)
check("9 401 twice: exactly one renewal and one repeat (POST, POST, GET, GET), then PersonalAuthError (status 401)",
      isinstance(e, pa.PersonalAuthError) and e.status == 401 and [r["method"] for r in fake.requests] == ["POST", "GET", "POST", "GET"])
check("9 the repeat uses the renewed token", fake.gets()[1]["headers"]["Authorization"] == f"Bearer {fake.tokens[1]}"
      and fake.gets()[0]["headers"]["Authorization"] == f"Bearer {fake.tokens[0]}" and fake.tokens[0] != fake.tokens[1])
e2 = _catch(api.fetch_day, "sleep_day", D)
check("9 PersonalAuthError latches: the next fetch raises it again without a request",
      type(e2) is pa.PersonalAuthError and len(fake.requests) == 4 and _clean(_blob(e), *fake.tokens, KEY))

api, fake, clock = _api(get_queue=[_Resp(401, "")])
api.connect()
_res = api.fetch_day("sleep_day", D)
check("9 401 once, then 200: the repeated call returns the data, not latched",
      _res == (200, {"ok": True}) and [r["method"] for r in fake.requests] == ["POST", "GET", "POST", "GET"] and api.fetch_day("sleep_day", D)[0] == 200
      and len(fake.posts()) == 2)

# ══════════════════════════════════════════════════════════════════════════════
#  10. Token renewal after 23 hours
# ══════════════════════════════════════════════════════════════════════════════
section("10. Token renewal")

api, fake, clock = _api()
api.connect()
_t0 = clock.t
clock.t = _t0 + 23 * 3600 - 1
api.fetch_day("sleep_day", D)
check("10 one second before 23 hours: no renewal", len(fake.posts()) == 1)
clock.t = _t0 + 23 * 3600
api.fetch_day("sleep_day", D)
check("10 at 23 hours: the token is exchanged again before the call, and the call uses the new token",
      len(fake.posts()) == 2 and fake.gets()[-1]["headers"]["Authorization"] == f"Bearer {fake.tokens[1]}")
api.fetch_day("sleep_day", D)
check("10 the 23 hours count from the new exchange (no second renewal right after)", len(fake.posts()) == 2)
clock.t += 23 * 3600 - 5
api.fetch_day("sleep_day", D)
check("10 ... just under 23 hours after the renewal: still none", len(fake.posts()) == 2)
clock.t += 10
api.fetch_day("sleep_day", D)
check("10 ... past it: renewed again", len(fake.posts()) == 3)

# ══════════════════════════════════════════════════════════════════════════════
#  11. One second between requests
# ══════════════════════════════════════════════════════════════════════════════
section("11. Request spacing")

api, fake, clock = _api()
api.connect()
check("11 the first request does not wait", clock.sleeps == [])
api.fetch_day("sleep_day", D)
check("11 the second request waits the full second (sleep(1.0))", clock.sleeps == [1.0] and clock.t == 1001.0)
clock.t += 0.4
api.fetch_day("sleep_day", D)
check("11 0.4 s after the previous start: it waits the remaining 0.6 s", len(clock.sleeps) == 2 and abs(clock.sleeps[-1] - 0.6) < 1e-9)
clock.t += 5
api.fetch_day("sleep_day", D)
check("11 5 s after the previous start: no sleep", len(clock.sleeps) == 2)
_ts = [r["t"] for r in fake.requests]
check("11 the start times of all requests are at least 1 s apart", all(b - a >= 1.0 - 1e-9 for a, b in zip(_ts, _ts[1:])))

api, fake, clock = _api(get_queue=[_Resp(401, ""), _Resp(401, "")])
api.connect()
_catch(api.fetch_day, "sleep_day", D)
_ts = [r["t"] for r in fake.requests]
check("11 the token request, the data request, the renewal and the repeat: every start at least 1 s after the previous one",
      len(_ts) == 4 and all(b - a >= 1.0 - 1e-9 for a, b in zip(_ts, _ts[1:])))

api, fake, clock = _api()
api.connect()
clock.t += 23 * 3600
api.fetch_day("sleep_day", D)
_ts = [r["t"] for r in fake.requests]
check("11 a renewal before a call: the data call starts at least 1 s after the token request", len(_ts) == 3 and _ts[2] - _ts[1] >= 1.0 - 1e-9)

# ══════════════════════════════════════════════════════════════════════════════
#  12. Budget
# ══════════════════════════════════════════════════════════════════════════════
section("12. Call budget")

api, fake, clock = _api(max_calls=3)
api.connect()
check("12 calls_made counts the token exchange", api.calls_made == 1)
api.fetch_day("sleep_day", D)
api.fetch_day("sleep_day", D)
check("12 max_calls=3: the third request is allowed", api.calls_made == 3 and len(fake.requests) == 3)
e = _catch(api.fetch_day, "sleep_day", D)
check("12 the fourth is refused BEFORE the request: PersonalBudgetExhausted (status None)",
      isinstance(e, pa.PersonalBudgetExhausted) and e.status is None and len(fake.requests) == 3 and api.calls_made == 3)
e2 = _catch(api.fetch_day, "hrv_day", D)
e3 = _catch(api.connect)
check("12 PersonalBudgetExhausted latches for fetch_day and connect()",
      type(e2) is pa.PersonalBudgetExhausted and type(e3) is pa.PersonalBudgetExhausted and len(fake.requests) == 3)

api, fake, clock = _api(max_calls=3, get_queue=[_Resp(401, "")])
api.connect()
e = _catch(api.fetch_day, "sleep_day", D)
check("12 the renewal after a 401 counts: connect, GET, renewal = 3, the repeat would be the 4th and is refused",
      isinstance(e, pa.PersonalBudgetExhausted) and [r["method"] for r in fake.requests] == ["POST", "GET", "POST"])

api, fake, clock = _api(max_calls=4, get_queue=[_Resp(401, "")])
api.connect()
_res = api.fetch_day("sleep_day", D)
check("12 max_calls=4 is just enough for connect, GET (401), renewal, repeat (counted: 4)",
      _res[0] == 200 and api.calls_made == 4 and isinstance(_catch(api.fetch_day, "sleep_day", D), pa.PersonalBudgetExhausted))

api, fake, clock = _api(max_calls=0)
e = _catch(api.connect)
check("12 max_calls=0: connect() is refused before the request", isinstance(e, pa.PersonalBudgetExhausted) and fake.requests == [])

api, fake, clock = _api(max_calls=None)
api.connect()
for _ in range(5):
    api.fetch_day("sleep_day", D)
check("12 max_calls=None: no limit", api.calls_made == 6)

# ══════════════════════════════════════════════════════════════════════════════
#  13. Answers: 204, empty, not JSON, other statuses, truncation
# ══════════════════════════════════════════════════════════════════════════════
section("13. Answer handling")

api, fake, clock = _api(get_queue=[_Resp(204, ""), _Resp(200, ""), _Resp(200, "  \n"), _Resp(200, '[1, 2]'), _Resp(200, '{"a": {"b": [1]}}')])
api.connect()
check("13 204 -> (204, None)", api.fetch_day("sleep_day", D) == (204, None))
_api204, _fake204, _clock204 = _api(get_queue=[_Resp(204, '{"ignored": true}')])
_api204.connect()
check("13 204 is (204, None) even when a body is attached (the body is not read)", _api204.fetch_day("sleep_day", D) == (204, None))
check("13 200 with an empty body -> (200, None)", api.fetch_day("sleep_day", D) == (200, None))
check("13 200 with a blank body -> (200, None)", api.fetch_day("sleep_day", D) == (200, None))
check("13 200 with a JSON list -> (200, list)", api.fetch_day("sleep_day", D) == (200, [1, 2]))
check("13 200 with a JSON object -> (200, parsed object)", api.fetch_day("sleep_day", D) == (200, {"a": {"b": [1]}}))

api, fake, clock = _api(get_queue=[_Resp(200, "<html>Cloudflare " + KEYID + "</html>"), _Resp(400, "{}"), _Resp(500, "boom " + KEYID),
                                   _Resp(403, ""), _Resp(200, "")])
api.connect()
e = _catch(api.fetch_day, "sleep_day", D)
check("13 a body that is not JSON -> PersonalRequestError (status 200), the body is not in the error",
      isinstance(e, pa.PersonalRequestError) and e.status == 200 and "not valid JSON" in str(e) and _clean(_blob(e), KEYID, "Cloudflare", "html"))
e = _catch(api.fetch_day, "sleep_day", D)
check("13 HTTP 400 -> PersonalRequestError (status 400), not a stop error", isinstance(e, pa.PersonalRequestError) and e.status == 400
      and not isinstance(e, pa.PersonalStopError) and "HTTP 400" in str(e))
e = _catch(api.fetch_day, "sleep_day", D)
check("13 HTTP 500 -> PersonalRequestError (status 500), no body in the text", isinstance(e, pa.PersonalRequestError) and e.status == 500 and _clean(_blob(e), KEYID, "boom"))
e = _catch(api.fetch_day, "sleep_day", D)
check("13 HTTP 403 -> PersonalRequestError (status 403)", isinstance(e, pa.PersonalRequestError) and e.status == 403)
check("13 none of these latched: the next call works", api.fetch_day("sleep_day", D) == (200, None))

_hundred = "[" + ",".join(["{}"] * 100) + "]"
_ninety_nine = "[" + ",".join(["{}"] * 99) + "]"
_hundred_one = "[" + ",".join(["{}"] * 101) + "]"
api, fake, clock = _api(get_queue=[_Resp(200, _hundred), _Resp(200, _ninety_nine), _Resp(200, _hundred), _Resp(200, _hundred_one), _Resp(200, "[]")])
api.connect()
e = _catch(api.fetch_range, "activities_search", S, D)
check("13 activities_search with exactly `limit` (100) entries -> PersonalTruncatedError (status 200), not a stop error",
      isinstance(e, pa.PersonalTruncatedError) and e.status == 200 and not isinstance(e, pa.PersonalStopError) and "cut off" in str(e))
_res = api.fetch_range("activities_search", S, D)
check("13 with 99 entries: returned, and the endpoint is not latched after the truncation", _res[0] == 200 and len(_res[1]) == 99)
_res = api.fetch_day("sleep_day", D)
check("13 a list of exactly 100 entries at another endpoint is not an error (the rule is the limit parameter of activities_search)",
      _res[0] == 200 and len(_res[1]) == 100)
_res = api.fetch_range("activities_search", S, D)
check("13 101 entries: returned (only an exact `limit` is suspicious)", _res[0] == 200 and len(_res[1]) == 101)
check("13 an empty list is returned as it is", api.fetch_range("activities_search", S, D) == (200, []))

# ══════════════════════════════════════════════════════════════════════════════
#  14. Unusable tokens
# ══════════════════════════════════════════════════════════════════════════════
section("14. Token validation")

for _tok, _what in (("", "empty"), ("  \n", "blank"), ("short", "short, no dots"), ("ab.c.d", "6 characters with two dots"),
                    ("a.bc.ef", "7 characters with two dots"), ("abcdefghijk", "11 characters, no dot"),
                    ("abcdefgh.ijklmn", "one dot"), ("a.b.c.d.efghijk", "four dots")):
    api, fake, clock = _api(post_queue=[_Resp(200, _tok)])
    e = _catch(api.connect)
    check(f"14 token {_what} -> PersonalRequestError, the token is not kept and not usable",
          isinstance(e, pa.PersonalRequestError) and not isinstance(e, pa.PersonalStopError) and api._token is None
          and isinstance(_catch(api.fetch_day, "sleep_day", D), pa.PersonalApiError) and fake.gets() == [])

api, fake, clock = _api(post_queue=[_Resp(200, "a.bc.efg")])
check("14 8 characters with two dots is the smallest usable token", _catch(api.connect) is None and api._token == "a.bc.efg")

api, fake, clock = _api(post_queue=[_Resp(200, "a.b.c.d.e.f-DO-NOT-LEAK-bad-token")])
e = _catch(api.connect)
check("14 a rejected token is not registered either (nothing to mask, nothing kept)",
      isinstance(e, pa.PersonalRequestError) and garmin_redact.redact("a.b.c.d.e.f-DO-NOT-LEAK-bad-token") == "a.b.c.d.e.f-DO-NOT-LEAK-bad-token")

garmin_redact.clear_secrets()
_real_register = garmin_redact.register_secret
api, fake, clock = _api()
with patch.object(garmin_redact, "register_secret", side_effect=lambda v, lbl="SECRET": _real_register(v, lbl) if lbl != "PERSONAL_API_TOKEN" else False):
    e = _catch(api.connect)
check("14 the token cannot be registered (False) -> PersonalRequestError, the token is not used",
      isinstance(e, pa.PersonalRequestError) and api._token is None and "registered for redaction" in str(e) and _clean(_blob(e), *fake.tokens))
api, fake, clock = _api()
with patch.object(garmin_redact, "register_secret", side_effect=lambda v, lbl="SECRET": _real_register(v, lbl) if lbl != "PERSONAL_API_TOKEN" else 1 / 0):
    e = _catch(api.connect)
check("14 register_secret raising for the token -> PersonalRequestError (fixed text), no cause, no context, token not used",
      isinstance(e, pa.PersonalRequestError) and api._token is None and "registered for redaction" in str(e)
      and e.__cause__ is None and e.__context__ is None and _clean(_blob(e), *fake.tokens))

# ══════════════════════════════════════════════════════════════════════════════
#  15. Foreign exceptions
# ══════════════════════════════════════════════════════════════════════════════
section("15. Exceptions from sending and reading")


class _Timeout(Exception):
    pass


_foreign = [
    ("a timeout whose message holds the key", _Timeout(f"HTTPSConnectionPool: Read timed out for {KEY}")),
    ("a header error that quotes the header", ValueError(f"Invalid header value b'ApiKey {KEY}'")),
    ("a UnicodeEncodeError", UnicodeEncodeError("latin-1", KEY, 0, 1, f"ordinal not in range {KEY}")),
    ("an OSError", OSError(f"connection reset {KEY}")),
    ("a KeyError", KeyError(KEY)),
]
for _what, _exc in _foreign:
    api, fake, clock = _api(post_queue=[_exc])
    e = _catch(api.connect)
    check(f"15 token request: {_what} -> PersonalRequestError, type name in the text, no __cause__, no __context__, no key anywhere",
          isinstance(e, pa.PersonalRequestError) and f"({type(_exc).__name__})" in str(e) and e.__cause__ is None and e.__context__ is None
          and e.status is None and _clean(_blob(e), KEY, "Read timed out", "Invalid header"))
    check(f"15 ... {_what}: not latched, the next connect() works", _catch(api.connect) is None and api._token is not None)

api, fake, clock = _api()
api.connect()
fake.get_queue = [ValueError(f"Invalid header value b'Bearer {fake.tokens[0]}' with {KEY}")]
e = _catch(api.fetch_day, "sleep_day", D)
check("15 data call: a foreign exception that quotes the Bearer token -> PersonalRequestError without token, key, cause or context",
      isinstance(e, pa.PersonalRequestError) and "(ValueError)" in str(e) and e.__cause__ is None and e.__context__ is None
      and _clean(_blob(e), KEY, *fake.tokens))
check("15 ... not latched", api.fetch_day("sleep_day", D)[0] == 200)

api, fake, clock = _api()
api.connect()
fake.get_queue = [_Resp(200, RuntimeError(f"cannot read body {KEY}"))]
e = _catch(api.fetch_day, "sleep_day", D)
check("15 an exception while READING the body is wrapped the same way",
      isinstance(e, pa.PersonalRequestError) and "(RuntimeError)" in str(e) and e.__cause__ is None and e.__context__ is None and _clean(_blob(e), KEY))

api, fake, clock = _api()
api.connect()
fake.get_queue = [pa.PersonalRateLimited("own", 429)]
e = _catch(api.fetch_day, "sleep_day", D)
check("15 an error of this module from the session is passed on as it is, not wrapped", type(e) is pa.PersonalRateLimited and str(e) == "own")

check("15 the foreign exception is not kept anywhere on the instance (nothing of it hangs on the API object)",
      not any(isinstance(v, BaseException) for v in vars(api).values()))

# ══════════════════════════════════════════════════════════════════════════════
#  16. close()
# ══════════════════════════════════════════════════════════════════════════════
section("16. close()")

api, fake, clock = _api()
api.close()
check("16 close() closes the session", fake.closed == 1)


class _BadClose(_Fake):
    def close(self):
        raise RuntimeError(f"cannot close {KEY}")


garmin_redact.clear_secrets()
_bc = _BadClose()
api = pa.PersonalApi(key=KEY, session=_bc)
with _module_log() as cap:
    e = _catch(api.close)
check("16 a failing close() is not an error of the run, and the log line names only the exception type",
      e is None and any("(RuntimeError)" in r.getMessage() for r in cap.records) and all(KEY not in r.getMessage() for r in cap.records))

# ══════════════════════════════════════════════════════════════════════════════
#  17. Log lines of the module: endpoint name and status only
# ══════════════════════════════════════════════════════════════════════════════
section("17. Log lines of the module")

_LINE = re.compile(r"^  Personal API (token|[a-z0-9_]+): (HTTP \d{3}|stopped \((HTTP \d{3}|no HTTP status)\)|request failed \(\w+\))$")
_BODY = "BODY-SENTINEL-do-not-log"
with _module_log() as cap:
    api, fake, clock = _api(get_queue=[_Resp(200, '{"x": "' + _BODY + '"}'), _Resp(400, _BODY), _Resp(401, _BODY), _Resp(401, _BODY)])
    api.connect()
    api.fetch_day("sleep_day", D)
    _catch(api.fetch_range, "steps_daily", S, D)
    _catch(api.fetch_range, "dailysummaries_v2", S, D)          # 401, 401 -> auth error
    api, fake, clock = _api(post_queue=[_Resp(404, BODY_404)])
    _catch(api.connect)
    api, fake, clock = _api(post_queue=[_Resp(429, _BODY)])
    _catch(api.connect)
    api, fake, clock = _api(post_queue=[_Timeout(f"timeout {KEY}")])
    _catch(api.connect)
    api, fake, clock = _api(max_calls=0)
    _catch(api.connect)
    api, fake, clock = _api(get_queue=[_Resp(429, _BODY)])
    api.connect()
    _catch(api.fetch_day, "hrv_day", D)
_msgs = [r.getMessage() for r in cap.records]
_all_text = "\n".join(_msgs) + "".join(repr(r.args) + str(r.msg) for r in cap.records)
check("17 the module wrote log lines (the test is not vacuous)", len(_msgs) >= 15)
check("17 every line is one of the fixed forms: endpoint name (or token) and status code, nothing else", all(_LINE.match(m) for m in _msgs))
check("17 no path, parameter, date, body, key id, key or token in any log line, argument or message",
      _clean(_all_text, "/sleep-service", "/usersummary", "/hrv-service", "startDate", "2026-12-01", "2026-11-20", _BODY, KEYID, KEY,
             "NotFoundException", "SENTINEL-TOKEN", "Bearer", "ApiKey", "https://", "personal.connectapi"))
check("17 the endpoint name and the status do appear (so the lines are useful)",
      any("sleep_day: HTTP 200" in m for m in _msgs) and any("token: stopped (HTTP 404)" in m for m in _msgs)
      and any("token: stopped (HTTP 429)" in m for m in _msgs) and any("request failed (_Timeout)" in m for m in _msgs)
      and any("stopped (no HTTP status)" in m for m in _msgs))
check("17 counter-test: the pattern rejects a line with a path, a key or a body",
      not _LINE.match("  Personal API sleep_day: HTTP 200 /sleep-service/sleep/dailySleep")
      and not _LINE.match(f"  Personal API token: request failed ({KEY})") and not _LINE.match("  Personal API sleep_day: HTTP 200 " + _BODY))

# ══════════════════════════════════════════════════════════════════════════════
#  18. Key and token never reach a handler of the root logger
# ══════════════════════════════════════════════════════════════════════════════
section("18. Root-logger handlers (registered before the key)")


def _scenario(neutralize_guard):
    """Root handlers exist first (basicConfig and an own one); then key and token are registered; then secrets are logged."""
    garmin_redact.clear_secrets()
    with _root_streams() as (buf_basic, buf_own, basic, own):
        before = [h for h in logging.getLogger().handlers]
        ctx = patch.object(garmin_redact, "_guard_root_handlers", lambda: None) if neutralize_guard else contextlib.nullcontext()
        with ctx:
            api, fake, clock = _api()
            api.connect()
            token = fake.tokens[0]
            other = logging.getLogger("some.other.module")
            other.error("call failed with %s and %s", KEY, token)
            other.error("exception as argument: %s", RuntimeError(f"upstream said {KEY} / {token}"))
            other.info(f"f-string {KEY} {token}")
            other.error("dict %(k)s", {"k": RuntimeError(token)})
            api.fetch_day("sleep_day", D)
        out = (buf_basic.getvalue(), buf_own.getvalue())
        filtered = [any(isinstance(f, garmin_redact.RedactFilter) for f in h.filters) for h in before]
    garmin_redact.clear_secrets()
    return out, KEY, token, filtered


(_out_basic, _out_own), _k, _t, _filtered = _scenario(False)
check("18 the two handlers existed before the registration (basicConfig's and an own StreamHandler) and both got a filter",
      len(_filtered) == 2 and all(_filtered))
check("18 handler from logging.basicConfig: neither the key nor the token in its output",
      _clean(_out_basic, _k, _t) and "[PERSONAL_API_KEY]" in _out_basic and "[PERSONAL_API_TOKEN]" in _out_basic)
check("18 own StreamHandler: neither the key nor the token in its output (message, % arguments, exception argument, dict argument, f-string)",
      _clean(_out_own, _k, _t) and "[PERSONAL_API_KEY]" in _out_own and "[PERSONAL_API_TOKEN]" in _out_own)
check("18 the module's own lines reached the handler too (the test sees real traffic)",
      "Personal API sleep_day: HTTP 200" in _out_own and "Personal API token: HTTP 200" in _out_own)

(_leak_basic, _leak_own), _k, _t, _filtered = _scenario(True)
check("18 counter-test: with the root-handler protection of garmin_redact switched off, the same scenario leaks key AND token",
      not any(_filtered) and _k in _leak_basic and _t in _leak_basic and _k in _leak_own and _t in _leak_own)

garmin_redact.clear_secrets()
with _root_streams() as (buf_basic, buf_own, basic, own):
    logging.getLogger("some.other.module").error("nothing registered: %s", KEY)
_no_reg = buf_own.getvalue()
check("18 counter-test: without any registration the key is printed as it is (the handlers do not hide anything by themselves)",
      KEY in _no_reg and KEY in buf_basic.getvalue())

# ══════════════════════════════════════════════════════════════════════════════
#  19. Import guard
# ══════════════════════════════════════════════════════════════════════════════
section("19. Module-level imports")

_tree = ast.parse((_SRC / "garmin" / "garmin_personal_api.py").read_text(encoding="utf-8"))
_top = []
for _node in _tree.body:
    if isinstance(_node, ast.Import):
        _top.extend(a.name.split(".")[0] for a in _node.names)
    elif isinstance(_node, ast.ImportFrom) and _node.module and _node.level == 0:
        _top.append(_node.module.split(".")[0])
_lazy = {a.name.split(".")[0]
         for fn in ast.walk(_tree) if isinstance(fn, ast.FunctionDef)
         for n in ast.walk(fn) if isinstance(n, ast.Import) for a in n.names}
check("19 garmin_config, garmin_redact and requests are not imported at module level",
      not ({"garmin_config", "garmin_redact", "requests", "keyring"} & set(_top)))
check("19 garmin_redact and requests ARE imported inside functions (the guard is not vacuous)", {"garmin_redact", "requests"} <= _lazy)
check("19 module level: the standard library and garmin_personal_key only",
      set(_top) <= {"json", "logging", "time", "datetime", "garmin_personal_key"} and "garmin_personal_key" in _top)
_probe = subprocess.run(
    [sys.executable, "-I", "-c",
     "import sys; sys.path.insert(0, sys.argv[1]); import garmin_personal_api; "
     "print([m for m in ('garmin_config', 'garmin_redact', 'requests', 'keyring') if m in sys.modules])",
     str(_SRC / "garmin")],
    capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(_TMPDIR))
check("19 a script that starts in garmin/ imports the module, and none of the four is loaded by that",
      _probe.returncode == 0 and _probe.stdout.strip() == "[]")
check("19 the module has no base_url parameter (a constant; tests hand in a session)",
      "base_url" not in {a.arg for fn in ast.walk(_tree) if isinstance(fn, ast.FunctionDef) for a in fn.args.args + fn.args.kwonlyargs})
check("19 the module opens no file and writes nothing (no open(), no write_*, no aio)",
      not any(isinstance(n, ast.Call) and ((isinstance(n.func, ast.Name) and n.func.id == "open")
                                          or (isinstance(n.func, ast.Attribute) and n.func.attr in ("write_text", "write_bytes", "write", "write_atomic")))
              for n in ast.walk(_tree)))

# ══════════════════════════════════════════════════════════════════════════════
#  20. P1c (a): whitespace inside the key or the token
# ══════════════════════════════════════════════════════════════════════════════
section("20. Whitespace inside the key or the token")

for _bad_key, _what in ((KEY[:12] + " " + KEY[12:], "a blank"), (KEY[:12] + "\n" + KEY[12:], "a line break"),
                        (KEY[:12] + "\t" + KEY[12:], "a tab"), (KEY[:12] + "\u00a0" + KEY[12:], "a no-break space"),
                        (KEY[:12] + "\r\n" + KEY[12:], "a CR LF")):
    garmin_redact.clear_secrets()
    _s = _Fake()
    e = _catch(pa.PersonalApi, key=_bad_key, session=_s)
    check(f"20 a key with {_what} inside -> PersonalKeyError (the fixed 'not usable' text), no request, nothing registered, no key in the error",
          isinstance(e, pa.PersonalKeyError) and str(e) == pa._TXT_KEY_INVALID and "whitespace" in str(e) and e.status is None
          and _s.requests == [] and garmin_redact._registry == () and _clean(_blob(e), KEY, _bad_key))
    check(f"20 ... {_what}: no cause, no context", e.__cause__ is None and e.__context__ is None)

garmin_redact.clear_secrets()
with patch.object(garmin_personal_key, "get_key_status", return_value=(KEY[:12] + " " + KEY[12:], None)):
    _s = _Fake()
    e = _catch(pa.PersonalApi, session=_s)
check("20 a key from the key store with a blank inside is refused the same way (PersonalKeyError, no request, nothing registered)",
      isinstance(e, pa.PersonalKeyError) and str(e) == pa._TXT_KEY_INVALID and _s.requests == [] and garmin_redact._registry == ())
garmin_redact.clear_secrets()
_s = _Fake()
check("20 whitespace at the ends only is still trimmed and accepted (the key is one token)",
      _catch(pa.PersonalApi, key=f" \t{KEY}\r\n ", session=_s) is None and garmin_redact.redact(KEY) == "[PERSONAL_API_KEY]")

for _bad_tok, _what in (("hdr.pay load.sig", "a blank"), ("hdr.pay\nload.sig", "a line break"), ("hdr.pay\tload.sig", "a tab"),
                        ("hdr.pay\u00a0load.sig", "a no-break space")):
    api, fake, clock = _api(post_queue=[_Resp(200, _bad_tok + "\n")])
    e = _catch(api.connect)
    check(f"20 a token with {_what} inside -> PersonalRequestError (unusable token), not kept, not registered, no data call possible",
          isinstance(e, pa.PersonalRequestError) and str(e) == pa._TXT_TOKEN_BAD and e.status == 200 and api._token is None
          and garmin_redact.redact(_bad_tok) == _bad_tok and _catch(api.fetch_day, "sleep_day", D).__class__ is pa.PersonalApiError
          and fake.gets() == [])
api, fake, clock = _api(post_queue=[_Resp(200, " hdr.payload.sig \n")])
check("20 a token with whitespace at the ends only is trimmed and accepted", _catch(api.connect) is None and api._token == "hdr.payload.sig")

# ══════════════════════════════════════════════════════════════════════════════
#  21. P1c (b): a status that is not an int
# ══════════════════════════════════════════════════════════════════════════════
section("21. Status of the wrong type")

for _st, _what in (("200", "a text"), (True, "True"), (False, "False"), (None, "None"), (200.0, "a float"), ([200], "a list")):
    api, fake, clock = _api(get_queue=[_Resp(_st, '{"ok": true}')])
    api.connect()
    e = _catch(api.fetch_day, "sleep_day", D)
    check(f"21 a status that is {_what} -> PersonalRequestError with the fixed text, .status None, no cause, no context",
          isinstance(e, pa.PersonalRequestError) and str(e) == pa._TXT_BAD_STATUS and e.status is None
          and e.__cause__ is None and e.__context__ is None)
    check(f"21 ... {_what}: not latched, the next call works", api.fetch_day("sleep_day", D) == (200, {"ok": True}))
api, fake, clock = _api(post_queue=[_Resp(True, "hdr.payload.sig")])
e = _catch(api.connect)
check("21 the same on the token exchange: PersonalRequestError (not 'HTTP True'), no token kept",
      isinstance(e, pa.PersonalRequestError) and str(e) == pa._TXT_BAD_STATUS and e.status is None and api._token is None)
with _module_log() as cap:
    api, fake, clock = _api(get_queue=[_Resp("200", "{}")])
    api.connect()
    _catch(api.fetch_day, "sleep_day", D)
_msgs = [r.getMessage() for r in cap.records]
check("21 the log line of that case is a fixed form with the endpoint name only (it matches the pattern of section 17)",
      "  Personal API sleep_day: request failed (BadStatus)" in _msgs and all(_LINE.match(m) for m in _msgs))

# ══════════════════════════════════════════════════════════════════════════════
#  22. P1c (c): a body that is no text
# ══════════════════════════════════════════════════════════════════════════════
section("22. Body of the wrong type")

for _body, _what in ((None, "None"), (12345, "a number"), (b'{"a": 1}', "bytes"), ([1], "a list"), ({"a": 1}, "a dict")):
    api, fake, clock = _api(get_queue=[_Resp(200, _body)])
    api.connect()
    e = _catch(api.fetch_day, "sleep_day", D)
    check(f"22 HTTP 200 with a body that is {_what} -> PersonalRequestError with the fixed text (no silent (200, None)), status None",
          isinstance(e, pa.PersonalRequestError) and str(e) == pa._TXT_BAD_BODY and e.status is None and e.__cause__ is None and e.__context__ is None)
    check(f"22 ... {_what}: not latched", api.fetch_day("sleep_day", D) == (200, {"ok": True}))
api, fake, clock = _api(get_queue=[_Resp(201, None), _Resp(299, 5)])
api.connect()
check("22 every 2xx except 204 counts (201)", str(_catch(api.fetch_day, "sleep_day", D)) == pa._TXT_BAD_BODY)
check("22 ... and 299", str(_catch(api.fetch_day, "sleep_day", D)) == pa._TXT_BAD_BODY)
api, fake, clock = _api(get_queue=[_Resp(204, None)])
api.connect()
check("22 HTTP 204 with no body at all (None) is still (204, None)", api.fetch_day("sleep_day", D) == (204, None))
api, fake, clock = _api(post_queue=[_Resp(200, None)])
e = _catch(api.connect)
check("22 the token exchange with a body that is no text -> PersonalRequestError (bad body), no token kept",
      isinstance(e, pa.PersonalRequestError) and str(e) == pa._TXT_BAD_BODY and api._token is None)

# a body that is not read must not turn a stop case into a continue case
api, fake, clock = _api(get_queue=[_Resp(429, None)])
api.connect()
e = _catch(api.fetch_day, "sleep_day", D)
check("22 HTTP 429 with a body that is no text is still PersonalRateLimited (the stop case is not weakened), and latched",
      isinstance(e, pa.PersonalRateLimited) and e.status == 429 and isinstance(_catch(api.fetch_day, "sleep_day", D), pa.PersonalRateLimited))
api, fake, clock = _api(post_queue=[_Resp(401, None)])
e = _catch(api.connect)
check("22 HTTP 401 on the token exchange with a body that is no text is still PersonalKeyError (401)",
      isinstance(e, pa.PersonalKeyError) and e.status == 401)
api, fake, clock = _api(post_queue=[_Resp(404, b"x")])
e = _catch(api.connect)
check("22 HTTP 404 on the token exchange with bytes as body is still PersonalKeyError (404)", isinstance(e, pa.PersonalKeyError) and e.status == 404)
api, fake, clock = _api(get_queue=[_Resp(500, None)])
api.connect()
e = _catch(api.fetch_day, "sleep_day", D)
check("22 HTTP 500 with a body that is no text is the HTTP error of the code (status 500)",
      isinstance(e, pa.PersonalRequestError) and e.status == 500 and "HTTP 500" in str(e))
api, fake, clock = _api(get_queue=[_Resp(401, None), _Resp(401, None)])
api.connect()
check("22 HTTP 401 twice with bodies that are no text is still PersonalAuthError", isinstance(_catch(api.fetch_day, "sleep_day", D), pa.PersonalAuthError))

# ══════════════════════════════════════════════════════════════════════════════
#  23. P1c (d): a body nested deeper than the parser allows
# ══════════════════════════════════════════════════════════════════════════════
section("23. RecursionError while parsing")

_deep_list = "[" * 200000 + "]" * 200000
_deep_dict = '{"a":' * 200000 + "1" + "}" * 200000
for _body, _what in ((_deep_list, "nested lists"), (_deep_dict, "nested objects")):
    api, fake, clock = _api(get_queue=[_Resp(200, _body)])
    api.connect()
    e = _catch(api.fetch_day, "sleep_day", D)
    check(f"23 a body of 200000 {_what} -> PersonalRequestError 'not valid JSON' (status 200), no RecursionError, no cause, no context",
          isinstance(e, pa.PersonalRequestError) and str(e) == pa._TXT_NOT_JSON and e.status == 200 and e.__cause__ is None and e.__context__ is None)
    check(f"23 ... {_what}: not latched", api.fetch_day("sleep_day", D) == (200, {"ok": True}))
api, fake, clock = _api(get_queue=[_Resp(200, "[" * 50 + "]" * 50)])
api.connect()
check("23 a moderately nested body (50 levels) is parsed as before", api.fetch_day("sleep_day", D)[0] == 200)
api, fake, clock = _api(get_queue=[_Resp(200, "{}")])
api.connect()
with patch.object(pa.json, "loads", side_effect=RecursionError("maximum recursion depth " + KEY)):
    e = _catch(api.fetch_day, "sleep_day", D)
check("23 a RecursionError raised by the parser (patched) is reported the same way, without its message",
      isinstance(e, pa.PersonalRequestError) and str(e) == pa._TXT_NOT_JSON and _clean(_blob(e), KEY) and e.__cause__ is None and e.__context__ is None)
api, fake, clock = _api(get_queue=[_Resp(200, "{}")])
api.connect()
with patch.object(pa.json, "loads", side_effect=TypeError("other")):
    e = _catch(api.fetch_day, "sleep_day", D)
check("23 counter-test: another exception type from the parser is not swallowed as 'not JSON' (only ValueError and RecursionError are)",
      isinstance(e, TypeError))

# ══════════════════════════════════════════════════════════════════════════════
#  24. P1c (e) and (f): docstring and test_connection
# ══════════════════════════════════════════════════════════════════════════════
section("24. test_connection and the docstring")

_doc = pa.__doc__
check("24 the module docstring says the instance is not thread-safe (one thread per instance)",
      "not thread-safe" in _doc and "one thread per instance" in _doc)
check("24 the module docstring names the limit of the handler protection (late handlers, print, direct stream output, unhandled tracebacks)",
      "attach to the root logger only after" in _doc and "print()" in _doc and "direct writes to a stream" in _doc
      and "unhandled tracebacks" in _doc and "garmin_redact" in _doc)

TODAY = date(2026, 12, 4)
YESTERDAY = "2026-12-03"


def _conn(post_queue=None, get_queue=None, key=KEY, **kw):
    """pa.test_connection on a fake session with fake clock and sleep; returns (result, fake)."""
    garmin_redact.clear_secrets()
    clock = _Clock()
    fake = _Fake(clock, post_queue, get_queue)
    res = pa.test_connection(key=key, session=fake, clock=clock, sleep=clock.sleep, **kw)
    return res, fake


(_ok, _msg), fake = _conn(today=TODAY)
_g = fake.gets()
check("24 test_connection: success is (True, fixed text)", _ok is True and _msg == pa._TXT_CONN_OK and type(_msg) is str)
check("24 ... exactly one token exchange and one data call: dailysummaries_v2 for yesterday (today minus one day, start and end)",
      [r["method"] for r in fake.requests] == ["POST", "GET"] and len(_g) == 1
      and _g[0]["url"] == pa.BASE_URL + "/usersummary-service/v2/dailysummaries"
      and _g[0]["params"] == {"startDate": YESTERDAY, "endDate": YESTERDAY})
check("24 ... the session is closed once, and the key and the token are not in the text",
      fake.closed == 1 and _clean(_msg, KEY, *fake.tokens))
check("24 ... the requests keep the spacing (1 s between the two starts)", fake.requests[1]["t"] - fake.requests[0]["t"] >= 1.0 - 1e-9)
_d0 = date.today()
(_ok, _msg), fake = _conn()
_d1 = date.today()
_p = fake.gets()[0]["params"]
check("24 without today= the day is yesterday by date.today()",
      _ok is True and _p["startDate"] == _p["endDate"] and _p["endDate"] in {(_d0 - timedelta(days=1)).isoformat(), (_d1 - timedelta(days=1)).isoformat()})
(_ok, _msg), fake = _conn(today=date(2026, 3, 1))
check("24 yesterday across a month change (1 March -> 28 February)", fake.gets()[0]["params"]["endDate"] == "2026-02-28")
(_ok, _msg), fake = _conn(get_queue=[_Resp(204, "")], today=TODAY)
check("24 a 204 answer (None) counts as success", _ok is True and _msg == pa._TXT_CONN_OK)
(_ok, _msg), fake = _conn(get_queue=[_Resp(200, "")], today=TODAY)
check("24 an empty 200 answer counts as success", _ok is True)
(_ok, _msg), fake = _conn(get_queue=[_Resp(200, '{"data": [{"calendarDate": "' + YESTERDAY + '"}]}')], today=TODAY)
check("24 a normal answer counts as success, and nothing of it is in the text", _ok is True and "calendarDate" not in _msg)

(_ok, _msg), fake = _conn(post_queue=[_Resp(401, "")], today=TODAY)
check("24 a rejected key (401) -> (False, the fixed text of the key error), no data call, session closed",
      _ok is False and _msg == pa._TXT_REJECTED.format(status=401) and fake.gets() == [] and fake.closed == 1)
(_ok, _msg), fake = _conn(post_queue=[_Resp(404, BODY_404)], today=TODAY)
check("24 a 404 on the token exchange -> (False, fixed text) without the key id or the body",
      _ok is False and "HTTP 404" in _msg and _clean(_msg, KEYID, KEY, "NotFoundException"))
(_ok, _msg), fake = _conn(post_queue=[_Resp(429, "slow")], today=TODAY)
check("24 429 on the token exchange -> (False, rate-limit text)", _ok is False and _msg == pa._TXT_RATE_LIMITED and "slow" not in _msg)
(_ok, _msg), fake = _conn(get_queue=[_Resp(429, "slow")], today=TODAY)
check("24 429 on the data call -> (False, rate-limit text), closed", _ok is False and _msg == pa._TXT_RATE_LIMITED and fake.closed == 1)
(_ok, _msg), fake = _conn(get_queue=[_Resp(401, ""), _Resp(401, "")], today=TODAY)
check("24 401 on the data call twice -> (False, auth text)", _ok is False and _msg == pa._TXT_AUTH and fake.closed == 1)
(_ok, _msg), fake = _conn(get_queue=[_Resp(500, "boom " + KEYID)], today=TODAY)
check("24 a continue case (HTTP 500, PersonalRequestError) is not a success: (False, fixed text), no body in it",
      _ok is False and _msg == pa._TXT_HTTP_ERROR.format(status=500) and _clean(_msg, KEYID, "boom") and fake.closed == 1)
(_ok, _msg), fake = _conn(get_queue=[_Resp(200, "<html>" + KEYID + "</html>")], today=TODAY)
check("24 an answer that is not JSON is not a success", _ok is False and _msg == pa._TXT_NOT_JSON and _clean(_msg, KEYID, "html"))
(_ok, _msg), fake = _conn(get_queue=[_Timeout(f"timed out {KEY}")], today=TODAY)
check("24 a network failure -> (False, 'request failed (type)'), no key in it",
      _ok is False and pa._TXT_SEND_FAILED in _msg and "(_Timeout)" in _msg and _clean(_msg, KEY, "timed out"))
with patch.object(pa.PersonalApi, "fetch_day", side_effect=pa.PersonalTruncatedError(pa._TXT_TRUNCATED, 200)):
    (_ok, _msg), fake = _conn(today=TODAY)
check("24 PersonalTruncatedError (a continue case) is not a success: (False, its text)", _ok is False and _msg == pa._TXT_TRUNCATED and fake.closed == 1)
(_ok, _msg), fake = _conn(key="short12", today=TODAY)
check("24 a key that cannot be used -> (False, the key error text), no request", _ok is False and "too short" in _msg and fake.requests == [])
(_ok, _msg), fake = _conn(key=KEY[:12] + " " + KEY[12:], today=TODAY)
check("24 a key with a blank inside -> (False, the key error text), no request, no key in the text",
      _ok is False and _msg == pa._TXT_KEY_INVALID and fake.requests == [] and _clean(_msg, KEY))

garmin_redact.clear_secrets()
_fake = _Fake()
with patch.object(garmin_personal_key, "get_key_status", return_value=(None, None)):
    _res = pa.test_connection(session=_fake, today=TODAY)
check("24 without key= and with no stored key -> (False, 'No Personal API key is stored'), no request",
      _res[0] is False and "No Personal API key is stored" in _res[1] and _fake.requests == [])
check("24 ... and the handed-in session is closed once (the constructor failed before it was used)", _fake.closed == 1)
for _badkey, _what in (("short12", "too short"), (KEY[:12] + " " + KEY[12:], "with a blank inside"), (123, "not a text")):
    (_ok, _msg), fake = _conn(key=_badkey, today=TODAY)
    check(f"24 a key {_what}: (False, text), no request, and the handed-in session is closed once",
          _ok is False and fake.requests == [] and fake.closed == 1 and _clean(_msg, KEY))
garmin_redact.clear_secrets()
_bc = _BadClose()
_res = pa.test_connection(key="short12", session=_bc, today=TODAY)
check("24 a handed-in session that cannot be closed does not hide the key error (and its message is not in the text)",
      _res[0] is False and "too short" in _res[1] and _clean(_res[1], "cannot close"))
garmin_redact.clear_secrets()
with patch.object(pa, "_new_session") as _ns:
    _res = pa.test_connection(key="short12", today=TODAY)
check("24 without a handed-in session and a failing constructor no session is created (nothing to close)",
      _res[0] is False and _ns.call_count == 0)

with patch.object(pa.PersonalApi, "connect", side_effect=RuntimeError(f"boom {KEY}")):
    (_ok, _msg), fake = _conn(today=TODAY)
check("24 any other exception -> (False, 'Unexpected error (RuntimeError)'), the message of it is not in the text, closed",
      _ok is False and _msg == "Unexpected error (RuntimeError)" and fake.closed == 1)
(_ok, _msg), fake = _conn(today="2026-12-04")
check("24 a today that is not a date -> (False, 'Unexpected error (ValueError)'), the session is closed",
      _ok is False and _msg == "Unexpected error (ValueError)" and fake.closed == 1)
(_ok, _msg), fake = _conn(today=datetime(2026, 12, 4, 8, 0))
check("24 a datetime as today is refused the same way", _ok is False and _msg == "Unexpected error (ValueError)")

with patch.object(pa.PersonalApi, "connect", side_effect=KeyboardInterrupt()):
    garmin_redact.clear_secrets()
    _clk = _Clock()
    _fk = _Fake(_clk)
    _e = _catch(pa.test_connection, key=KEY, session=_fk, clock=_clk, sleep=_clk.sleep, today=TODAY)
check("24 a KeyboardInterrupt is not swallowed, and the session is closed on the way out", isinstance(_e, KeyboardInterrupt) and _fk.closed == 1)

garmin_redact.clear_secrets()
_bc = _BadClose(_Clock())
_clk = _Clock()
_bc.clock = _clk
_res = pa.test_connection(key=KEY, session=_bc, clock=_clk, sleep=_clk.sleep, today=TODAY)
check("24 a session that cannot be closed does not change a success", _res == (True, pa._TXT_CONN_OK))

with _module_log() as cap:
    _conn(post_queue=[_Resp(404, BODY_404)], today=TODAY)
    _conn(get_queue=[_Resp(200, "x" * 3), _Resp(200, "x")], today=TODAY)
_msgs = [r.getMessage() for r in cap.records]
check("24 the log lines of test_connection are the fixed forms (endpoint name or token and status only)",
      len(_msgs) >= 2 and all(_LINE.match(m) for m in _msgs))

_tcn = [n for n in ast.parse((_SRC / "garmin" / "garmin_personal_api.py").read_text(encoding="utf-8")).body
        if isinstance(n, ast.FunctionDef) and n.name == "test_connection"]
check("24 test_connection is a module-level function with the agreed signature (key, session, clock, sleep, today)",
      len(_tcn) == 1 and [a.arg for a in _tcn[0].args.args] == ["key", "session", "clock", "sleep", "today"]
      and all(d.value is None for d in _tcn[0].args.defaults))
check("24 test_personal_api.py is in the collect_ignore of conftest.py (pytest does not collect pa.test_connection by name)",
      '"test_personal_api.py"' in (_SRC / "tests" / "conftest.py").read_text(encoding="utf-8"))

garmin_redact.clear_secrets()
summary()
