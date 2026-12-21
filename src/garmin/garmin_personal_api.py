#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
garmin_personal_api.py

Access module for the official Garmin Connect Personal API (v1.7.9.2, block P1b).
Exchanges the stored Personal API key for a token and fetches one calendar day or one
date range of one named endpoint. Returns the parsed JSON — nothing is interpreted here
(the adapter into the raw format is a later block) and nothing is written to disk.

Flow (the one the official client and the probe use):
  POST <BASE_URL><TOKEN_PATH>   Authorization: ApiKey <key>       -> body = the token (a JWT)
  GET  <BASE_URL><path>         Authorization: Bearer <token>     -> JSON

Rules of this module:
  - connect() is mandatory (no auto-connect): it exchanges the key and surfaces a bad key
    before the first day (401 and 404 end the run early and loudly — the documented exception
    to "no hard stop in background pipelines").
  - The token is exchanged per run and renewed after TOKEN_RENEW_SECONDS (it is valid for 24 h,
    there is no refresh token); a 401 on a data call renews it once and repeats the call.
  - At least REQUEST_DELAY_SECONDS between the start of two requests (token requests and the
    repeat after a 401 included). Garmin publishes no rate limit and may change it without
    notice: HTTP 429 stops the run.
  - A call budget (max_calls) counts every HTTP request, the token exchange included.
  - Stop cases (PersonalStopError) latch: after one, every further fetch or connect() raises the
    same error again without a request. The continue cases (PersonalRequestError,
    PersonalTruncatedError) do not latch.
  - Secrets: the key and the token are registered with garmin_redact. Error texts are fixed
    text; they never contain the key, the token, a key id from a response body, a URL, a
    response body or the message of a foreign exception (the type name of a foreign exception
    may be named). A foreign exception from sending or reading is wrapped OUTSIDE its except
    block, so the new error has no __cause__ and no __context__ and the foreign exception (which
    can carry the request headers) does not hang on it. Log lines name only the endpoint and
    the status code.
  - base_url is a constant, not a parameter; tests hand in a fake session.
  - A PersonalApi instance is not thread-safe: one thread per instance.
  - The protection of the log output has a limit: handlers that attach to the root logger only after
    the registration, print(), direct writes to a stream and unhandled tracebacks are not protected
    (see the docstring of garmin_redact).

Imports: standard library and garmin_personal_key at module level; requests, garmin_config and
garmin_redact only inside the functions.

No GUI logic. Writes no file.
"""

import json
import logging
import time
from datetime import date, datetime, timedelta

import garmin_personal_key as _pkey

log = logging.getLogger(__name__)

BASE_URL              = "https://personal.connectapi.garmin.com"
TOKEN_PATH            = "/personalapitoken-service/personal-api/personal-api-key/token"
REQUEST_DELAY_SECONDS = 1.0                 # from the start of one request to the start of the next
TIMEOUT_SECONDS       = 30
TOKEN_RENEW_SECONDS   = 23 * 3600           # the token is valid for 24 h; renew with an hour to spare
TOKEN_REDACT_LABEL    = "PERSONAL_API_TOKEN"
MIN_TOKEN_LENGTH      = 8

# Verified endpoints only (path and query parameters confirmed by the probe, 2026-12-01/02).
# style "day": one calendar day per request ({date}); style "range": a date range per request
# ({start}/{end}; a single day is start == end). max_days: longest range per request, measured
# (days including start and end); None = not measured, no check.
ENDPOINTS = {
    "sleep_day": {
        "path": "/sleep-service/sleep/dailySleep",
        "params": {"date": "{date}"}, "style": "day", "max_days": None,
    },
    "heartrate_day": {
        "path": "/wellness-service/wellness/dailyHeartRate",
        "params": {"date": "{date}"}, "style": "day", "max_days": None,
    },
    "hrv_day": {
        "path": "/hrv-service/hrv/{date}",
        "params": {}, "style": "day", "max_days": None,
    },
    "spo2_day": {
        "path": "/wellness-service/wellness/daily/spo2acclimation/{date}",
        "params": {}, "style": "day", "max_days": None,
    },
    "dailysummaries_v2": {
        "path": "/usersummary-service/v2/dailysummaries",
        "params": {"startDate": "{start}", "endDate": "{end}"}, "style": "range", "max_days": 366,
    },
    "sleep_summaries": {
        "path": "/sleep-service/sleep/dailySleepSummariesByDate",
        "params": {"startDate": "{start}", "endDate": "{end}"}, "style": "range", "max_days": 32,
    },
    "body_battery": {
        "path": "/wellness-service/wellness/bodyBattery/reports/daily",
        "params": {"startDate": "{start}", "endDate": "{end}"}, "style": "range", "max_days": 31,
    },
    "steps_daily": {
        "path": "/usersummary-service/stats/steps/daily/{start}/{end}",
        "params": {}, "style": "range", "max_days": 28,
    },
    "stress_daily": {
        "path": "/usersummary-service/stats/stress/daily/{start}/{end}",
        "params": {}, "style": "range", "max_days": 28,
    },
    "hrv_daily_range": {
        "path": "/hrv-service/hrv/daily/{start}/{end}",
        "params": {}, "style": "range", "max_days": 367,
    },
    "maxmet_daily": {
        "path": "/metrics-service/metrics/maxmet/daily/{start}/{end}",
        "params": {}, "style": "range", "max_days": None,
    },
    "activities_search": {
        "path": "/activitylist-service/activities/search/activities",
        "params": {"start": 0, "limit": 100, "startDate": "{start}", "endDate": "{end}"},
        "style": "range", "max_days": None,
    },
}

# ── Fixed texts (no key, no token, no key id, no URL, no response body, no foreign message) ──
_TXT_NO_KEY       = "No Personal API key is stored; create a key at Garmin Connect and store it first"
_TXT_KEY_UNREAD   = "The stored Personal API key could not be read"
_TXT_KEY_TOO_SHORT = "The Personal API key is too short to be masked in log output; check or recreate the key"
_TXT_KEY_NOREG   = "The Personal API key could not be registered for redaction"
_TXT_KEY_INVALID  = "The Personal API key is not usable (empty, not text, or it contains whitespace)"
_TXT_REJECTED     = "Garmin rejected the Personal API key (HTTP {status}); check or recreate the key"
_TXT_RATE_LIMITED = "Garmin answered HTTP 429 (rate limit); the run is stopped"
_TXT_AUTH         = "Garmin rejected the Personal API token (HTTP 401) even after a renewal; the run is stopped"
_TXT_BUDGET       = "The call budget of this run is used up; the run is stopped"
_TXT_NOT_CONNECTED = "connect() must be called before the first fetch"
_TXT_SEND_FAILED  = "The request to the Personal API failed"
_TXT_HTTP_ERROR   = "The Personal API answered with HTTP {status}"
_TXT_NOT_JSON     = "The Personal API answer is not valid JSON"
_TXT_BAD_STATUS   = "The Personal API answer has no usable HTTP status"
_TXT_BAD_BODY     = "The Personal API answer has no readable body"
_TXT_TOKEN_BAD    = "The Personal API token exchange returned an unusable token"
_TXT_TOKEN_NOREG  = "The Personal API token could not be registered for redaction"
_TXT_TRUNCATED    = "The Personal API answer holds exactly the requested maximum number of entries and may be cut off"
_TXT_CONN_OK      = "The Personal API key was accepted and the data call was answered"


# ══════════════════════════════════════════════════════════════════════════════
#  Exceptions — every one carries .status (int | None) and a fixed text
# ══════════════════════════════════════════════════════════════════════════════

class PersonalApiError(Exception):
    """Base of all errors of this module. .status is the HTTP status code, or None."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class PersonalStopError(PersonalApiError):
    """Base of the stop cases: the run must end; the error latches in the PersonalApi instance."""


class PersonalKeyError(PersonalStopError):
    """No key stored, key unreadable or too short to mask, or the key was rejected (401 or 404 on the token exchange)."""


class PersonalRateLimited(PersonalStopError):
    """HTTP 429."""


class PersonalAuthError(PersonalStopError):
    """HTTP 401 on a data call, also after one token renewal."""


class PersonalBudgetExhausted(PersonalStopError):
    """max_calls reached."""


class PersonalRequestError(PersonalApiError):
    """Continue case: network, timeout, another HTTP error (400 included), an answer that is not JSON, an unusable token."""


class PersonalTruncatedError(PersonalApiError):
    """Continue case: activities_search returned exactly `limit` entries, so it may be cut off (loud instead of silent)."""


# ══════════════════════════════════════════════════════════════════════════════
#  Helpers
# ══════════════════════════════════════════════════════════════════════════════

def _new_session():
    import requests
    return requests.Session()


def _register_secret(value: str, label: str) -> bool:
    """Registers a secret with garmin_redact (lazy import). True: registered. False: refused (too short). Raises if the registry is not available."""
    import garmin_redact
    return garmin_redact.register_secret(value, label)


def _check_day(value) -> date:
    """A calendar day (a date, not a datetime) or a ValueError with fixed text."""
    if isinstance(value, datetime) or not isinstance(value, date):
        raise ValueError("a date (datetime.date) is required")
    return value


def _close_session(session) -> None:
    """Closes a session. A failure to close is not an error of the run (logged with the exception type, never its text)."""
    failure = None
    try:
        session.close()
    except Exception as e:
        failure = type(e).__name__
    if failure is not None:
        log.debug("  Personal API session could not be closed (%s)", failure)


# ══════════════════════════════════════════════════════════════════════════════
#  PersonalApi
# ══════════════════════════════════════════════════════════════════════════════

class PersonalApi:
    """
    One run's connection to the Personal API.

        api = PersonalApi()          # the key comes from garmin_personal_key
        api.connect()                # token exchange; 401/404 raise PersonalKeyError here
        status, data = api.fetch_day("sleep_day", date(2026, 12, 1))
        status, data = api.fetch_range("steps_daily", start, end)
        api.close()

    key, session, clock and sleep can be handed in (tests do); max_calls limits the number of
    HTTP requests of this instance (None = no limit). calls_made counts every HTTP request:
    token exchanges and repeats included.
    """

    def __init__(self, key=None, session=None, clock=None, sleep=None, max_calls=None):
        self._clock = clock if clock is not None else time.monotonic
        self._sleep = sleep if sleep is not None else time.sleep
        self.max_calls = max_calls
        self.calls_made = 0
        self._token = None
        self._token_time = None          # clock value at the start of the token request
        self._last_start = None          # clock value at the start of the previous request
        self._latched = None             # (exception class, text, status) after a stop case
        self._connected = False

        self._key = self._prepare_key(key)
        self._session = session if session is not None else _new_session()

    # ── key ───────────────────────────────────────────────────────────────────

    @staticmethod
    def _prepare_key(key) -> str:
        """The key to use (from the argument or from the key store), registered with garmin_redact. PersonalKeyError otherwise."""
        error = None
        if key is None:
            stored, store_error, failure = None, None, None
            try:
                stored, store_error = _pkey.get_key_status()
            except Exception as e:
                failure = type(e).__name__
            if failure is not None:
                error = f"{_TXT_KEY_UNREAD} ({failure})"
            elif stored is None and store_error is None:
                error = _TXT_NO_KEY
            elif stored is None:
                error = f"{_TXT_KEY_UNREAD}: {store_error}"   # fixed text plus an exception type name from garmin_personal_key
            else:
                key = stored
        if error is None:
            if not isinstance(key, str) or not key.strip():
                error = _TXT_KEY_INVALID
            else:
                key = key.strip()
                if any(ch.isspace() for ch in key):     # a key is one token; a blank or a line break inside would break the header
                    error = _TXT_KEY_INVALID

        if error is None:
            registered, failure = False, None
            try:
                registered = _register_secret(key, _pkey.REDACT_LABEL)
            except Exception as e:
                failure = type(e).__name__
            if failure is not None:
                error = f"{_TXT_KEY_NOREG} ({failure})"
            elif not registered:
                error = _TXT_KEY_TOO_SHORT

        if error is not None:
            raise PersonalKeyError(error, None)
        return key

    # ── latch ─────────────────────────────────────────────────────────────────

    def _stop(self, exc_class, text: str, status: int | None, label: str):
        """Latches a stop case and raises it. The log line names the endpoint and the status only."""
        self._latched = (exc_class, text, status)
        log.warning("  Personal API %s: stopped (%s)", label, "HTTP " + str(status) if status is not None else "no HTTP status")
        raise exc_class(text, status)

    def _raise_if_latched(self) -> None:
        if self._latched is not None:
            exc_class, text, status = self._latched
            raise exc_class(text, status)

    # ── sending ───────────────────────────────────────────────────────────────

    def _before_request(self, label: str) -> None:
        """Budget check (before the request), then the delay since the previous request start; counts the request."""
        if self.max_calls is not None and self.calls_made >= self.max_calls:
            self._stop(PersonalBudgetExhausted, _TXT_BUDGET, None, label)
        now = self._clock()
        if self._last_start is not None:
            wait = REQUEST_DELAY_SECONDS - (now - self._last_start)
            if wait > 0:
                self._sleep(wait)
                now = self._clock()
        self._last_start = now
        self.calls_made += 1

    def _send(self, label: str, method: str, path: str, headers: dict, params: dict | None):
        """
        One HTTP request. Returns (status code, body text). Any exception from sending or reading is
        wrapped into PersonalRequestError with a fixed text and the type name of the foreign exception,
        raised OUTSIDE the except block (no __cause__, no __context__).
        """
        self._before_request(label)
        url = BASE_URL + path
        failure = None
        status, text = None, ""
        try:
            if method == "POST":
                resp = self._session.post(url, headers=headers, timeout=TIMEOUT_SECONDS)
            else:
                resp = self._session.get(url, params=params or None, headers=headers, timeout=TIMEOUT_SECONDS)
            status = resp.status_code
            text = resp.text
        except PersonalApiError:
            raise
        except Exception as e:
            failure = type(e).__name__
        if failure is not None:
            log.warning("  Personal API %s: request failed (%s)", label, failure)
            raise PersonalRequestError(f"{_TXT_SEND_FAILED} ({failure})", None)
        problem = None
        if isinstance(status, bool) or not isinstance(status, int):
            problem = ("BadStatus", _TXT_BAD_STATUS)
        elif not isinstance(text, str):
            if 200 <= status < 300 and status != 204:   # only an answer whose body is read counts; a 204 has none, other statuses are judged by the code
                problem = ("BadBody", _TXT_BAD_BODY)
            else:
                text = ""
        if problem is not None:
            log.warning("  Personal API %s: request failed (%s)", label, problem[0])
            raise PersonalRequestError(problem[1], None)
        log.debug("  Personal API %s: HTTP %s", label, status)
        return status, text

    # ── token ─────────────────────────────────────────────────────────────────

    def _exchange(self) -> None:
        """Exchanges the key for a token. A token that is not usable is discarded, never kept."""
        label = "token"
        status, text = self._send(
            label, "POST", TOKEN_PATH,
            {"Accept": "*/*", "Authorization": f"ApiKey {self._key}"}, None,
        )
        started = self._last_start    # clock value at the start of this request
        if status == 429:
            self._stop(PersonalRateLimited, _TXT_RATE_LIMITED, 429, label)
        if status in (401, 404):
            self._stop(PersonalKeyError, _TXT_REJECTED.format(status=status), status, label)
        if not (isinstance(status, int) and 200 <= status < 300):
            raise PersonalRequestError(_TXT_HTTP_ERROR.format(status=status), status)

        token = text.strip()
        if len(token) < MIN_TOKEN_LENGTH or token.count(".") != 2 or any(ch.isspace() for ch in token):
            raise PersonalRequestError(_TXT_TOKEN_BAD, status)
        registered, failure = False, None
        try:
            registered = _register_secret(token, TOKEN_REDACT_LABEL)
        except Exception as e:
            failure = type(e).__name__
        if failure is not None or not registered:
            raise PersonalRequestError(_TXT_TOKEN_NOREG, status)
        self._token = token
        self._token_time = started

    def connect(self) -> None:
        """Exchanges the key for the token. Mandatory before the first fetch. Raises PersonalKeyError on 401 and 404."""
        self._raise_if_latched()
        self._exchange()
        self._connected = True

    def _token_due(self) -> bool:
        return self._token is None or (self._clock() - self._token_time) >= TOKEN_RENEW_SECONDS

    # ── data calls ────────────────────────────────────────────────────────────

    @staticmethod
    def _build(endpoint: dict, start: date, end: date) -> tuple[str, dict]:
        values = {"date": start.isoformat(), "start": start.isoformat(), "end": end.isoformat()}
        path = endpoint["path"].format(**values)
        params = {k: (v.format(**values) if isinstance(v, str) else v) for k, v in endpoint["params"].items()}
        return path, params

    def _data_request(self, name: str, path: str, params: dict) -> tuple[int, str]:
        return self._send(name, "GET", path, {"Accept": "application/json", "Authorization": f"Bearer {self._token}"}, params)

    def _fetch(self, name: str, start: date, end: date):
        endpoint = ENDPOINTS[name]
        path, params = self._build(endpoint, start, end)

        if self._token_due():
            self._exchange()
        status, text = self._data_request(name, path, params)
        if status == 401:
            self._exchange()                       # the token may be expired or revoked: renew once and repeat
            status, text = self._data_request(name, path, params)
            if status == 401:
                self._stop(PersonalAuthError, _TXT_AUTH, 401, name)
        if status == 429:
            self._stop(PersonalRateLimited, _TXT_RATE_LIMITED, 429, name)
        if not (isinstance(status, int) and 200 <= status < 300):
            raise PersonalRequestError(_TXT_HTTP_ERROR.format(status=status), status)

        if status == 204 or not text.strip():
            return status, None
        data, failure = None, False
        try:
            data = json.loads(text)
        except (ValueError, RecursionError):      # RecursionError: a body nested deeper than the parser allows
            failure = True
        if failure:
            raise PersonalRequestError(_TXT_NOT_JSON, status)

        limit = params.get("limit")
        if isinstance(limit, int) and isinstance(data, list) and len(data) == limit:
            raise PersonalTruncatedError(_TXT_TRUNCATED, status)
        return status, data

    def _prepare(self, name, start, end, want_style: str | None):
        """Latch check, argument check, connect check. Returns the start and end dates as dates."""
        self._raise_if_latched()
        if not isinstance(name, str) or name not in ENDPOINTS:
            raise ValueError("unknown Personal API endpoint name")
        endpoint = ENDPOINTS[name]
        start, end = _check_day(start), _check_day(end)
        if end < start:
            raise ValueError("the end date is before the start date")
        if want_style is not None and endpoint["style"] != want_style:
            raise ValueError("this endpoint does not take a date range")
        max_days = endpoint["max_days"]
        if endpoint["style"] == "range" and max_days is not None and (end - start).days + 1 > max_days:
            raise ValueError("the date range is longer than this endpoint allows per request")
        if not self._connected:
            raise PersonalApiError(_TXT_NOT_CONNECTED, None)
        return start, end

    def fetch_day(self, name: str, day: date):
        """
        One calendar day of the endpoint `name`. Range endpoints are called with start == end (like the probe).
        Returns (status, parsed JSON), or (status, None) for HTTP 204 or an empty body.
        """
        start, end = self._prepare(name, day, day, None)
        return self._fetch(name, start, end)

    def fetch_range(self, name: str, start: date, end: date):
        """
        The date range start..end (both included) of a range endpoint; the length is checked against max_days
        before the call (ValueError). Returns (status, parsed JSON), or (status, None) for HTTP 204 or an empty body.
        """
        start, end = self._prepare(name, start, end, "range")
        return self._fetch(name, start, end)

    def close(self) -> None:
        """Closes the session. A failure to close is not an error of the run (logged with the exception type)."""
        _close_session(self._session)


# ══════════════════════════════════════════════════════════════════════════════
#  Connection test (for a GUI button or a pre-flight check)
# ══════════════════════════════════════════════════════════════════════════════

def test_connection(key=None, session=None, clock=None, sleep=None, today=None) -> tuple[bool, str]:
    """
    Checks that the stored key (or `key`) is accepted and that one data call is answered.
    A new PersonalApi: connect(), then dailysummaries_v2 for yesterday (today - 1 day; `today` defaults to
    date.today()); any 2xx answer counts, an empty one (None) too. The session is always closed, a handed-in one too when the
    constructor of PersonalApi already fails.

    Returns (True, fixed text) or (False, text): the fixed text of a PersonalApiError (also a continue
    case: PersonalRequestError, PersonalTruncatedError), or "Unexpected error (<type name>)" for any
    other exception. Never the key, the token or any content of the answer.
    """
    api = None
    ok, message = False, ""
    try:
        api = PersonalApi(key=key, session=session, clock=clock, sleep=sleep)
        api.connect()
        base = date.today() if today is None else _check_day(today)
        api.fetch_day("dailysummaries_v2", base - timedelta(days=1))
        ok, message = True, _TXT_CONN_OK
    except PersonalApiError as e:
        message = str(e)
    except Exception as e:
        message = f"Unexpected error ({type(e).__name__})"
    finally:
        if api is not None:
            api.close()
        elif session is not None:
            _close_session(session)     # the constructor failed before it used the handed-in session
    return ok, message
