#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
garmin_api.py

Worker — sole authority over Garmin Connect API calls.

Responsibilities:
  - Login to Garmin Connect, return client object
  - Execute single API calls with delay and stop-check (api_call)
  - Fetch all raw endpoints for a given date (fetch_raw)
  - Fetch registered device list (get_devices)
  - Save a token pair the library renewed (persist_token_if_changed, v1.7.8.3)

No file IO of its own (the token file is written by garmin_security), no quality log
access, no date strategy logic.

Stop-event note:
  The collector registers a threading.Event via set_stop_event() before a run.
  api_call() checks this event before each request via _is_stopped().
  In subprocess mode (Target 1+2) no event is registered — _is_stopped()
  returns False safely. The 429 rate-limit handler sets the same event to
  stop the run immediately and protect the IP.
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

import json
import logging
import random
import time

import build_variant
import garmin_config as cfg
import garmin_utils as utils

log = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
#  Exceptions
# ══════════════════════════════════════════════════════════════════════════════

class GarminLoginError(Exception):
    """Raised when login fails unrecoverably (missing dependency, SSO failure)."""


# ══════════════════════════════════════════════════════════════════════════════
#  Stop-event (registered by the collector via set_stop_event)
# ══════════════════════════════════════════════════════════════════════════════

_stop_event = None   # threading.Event | None


def set_stop_event(ev) -> None:
    """Registers the stop event for this module. Pass None to clear.
    Same pattern as garmin_validator.reload_schema() — explicit module-level
    state setter, no globals() injection."""
    global _stop_event
    _stop_event = ev


def _is_stopped() -> bool:
    """Returns True if a stop event is registered and set."""
    return _stop_event is not None and _stop_event.is_set()


# ══════════════════════════════════════════════════════════════════════════════
#  Login helpers (v1.6.5.9)
# ══════════════════════════════════════════════════════════════════════════════

def _is_mfa_no_callback_error(e: Exception) -> bool:
    """True if e is garminconnect's exact 'MFA required but no prompt_mfa
    mechanism supplied' failure — raised by resolve_mfa() in client.py when
    prompt_mfa is falsy and every login strategy ends up requiring MFA.
    Extracted as its own function (rather than an inline substring check
    in login()'s except-block) so the detection logic is unit-testable
    with a synthetic exception, without mocking a real Garmin() client."""
    return "MFA Required but no prompt_mfa mechanism supplied" in str(e)


def _cause_fields(e: Exception) -> dict:
    """Best-effort extraction of the chained root cause (e.__cause__) for
    log_token_event()'s optional extra fields. Returns {} if no cause is
    present. garminconnect sometimes masks the real failure behind a
    generic wrapper message (e.g. _load_profile_and_settings()'s "Failed
    to retrieve social profile" after 3 retries, raised via "from e") — the
    chained cause often holds the actual reason."""
    cause = e.__cause__
    if cause is None:
        return {}
    return {"cause_type": type(cause).__name__, "cause_detail": str(cause)[:100]}


# ══════════════════════════════════════════════════════════════════════════════
#  Token refresh persistence (v1.7.8.3, issue #25)
# ══════════════════════════════════════════════════════════════════════════════
#
# garminconnect renews the DI token pair (access + refresh token) on its own: at login and
# before any request when less than 15 minutes are left, and again on a 401. Garmin makes the
# old refresh token invalid at that moment, so the new pair has to reach garmin_token.enc, or the
# next run is rejected (invalid_grant) and needs a new SSO login. The library offers no callback
# for a renewal, so the client is compared with the pair it started with after the calls in
# which a renewal can happen: login(), the probe call and every api_call() — on every way out of
# api_call(), because the renewal runs before the request and the request may fail afterwards.
# The state sits on the client object (per client, no module state, nothing to reset in a
# shared process). Saving never raises: the login has worked, the sync goes on. After a login one
# INFO line says that the watch runs and whether the pair is unchanged or was renewed and saved
# (_log_token_watch(), v1.7.8.4) — so the fix is visible in the first run, not only after a renewal.

_TOKEN_STATE = "_gla_token_state"
_TOKEN_SAVE_ATTEMPTS = 3      # tries per new pair (one per check); the first failure is reported, then it is given up


def _token_pair(token_json):
    """(di_token, di_refresh_token, di_client_id) of a token JSON string; None if it cannot be read."""
    try:
        data = json.loads(token_json)
        return (data.get("di_token"), data.get("di_refresh_token"), data.get("di_client_id"))
    except (ValueError, TypeError, AttributeError):
        return None


def _start_token_watch(client, token_json=None) -> None:
    """Remembers the pair the client starts with (token_json, or read from the client when None).
    Without a readable pair nothing is watched — a loud warning, not a silent gap."""
    pair, why = None, "not readable as JSON"
    try:
        if token_json is None:
            token_json = client.client.dumps()
        pair = _token_pair(token_json)
    except Exception as e:
        why = f"{type(e).__name__}: {e}"
    if pair is None:
        log.warning(f"  Token pair of the client unknown ({why}) — a token the library renews will not be saved")
        return
    setattr(client, _TOKEN_STATE, {"start": pair, "saved": pair, "pending": None, "tries": 0, "given_up": None,
                                   "error_logged": False})


def persist_token_if_changed(client) -> None:
    """Saves the client's token pair to garmin_token.enc when it differs from the pair that is
    already stored (see the block comment above). A client that login() did not set up (no state on
    it: a test double, a MagicMock) is left alone. Never raises; a failure to look at the client
    is warned about once per client, a failed save is retried up to _TOKEN_SAVE_ATTEMPTS times
    per pair and reported (warning + event) at the first failed try, so that a process that ends
    after one or two checks (a login-only caller) has still said why the pair was lost.

    client.client.dumps() is the library's own serializer (the Garmin wrapper has none). It does not
    take the library's token lock: with several threads on one client a pair torn by a renewal in
    that moment is possible; the next check sees the finished pair and corrects it."""
    state = getattr(client, _TOKEN_STATE, None)
    if not isinstance(state, dict):
        return
    try:
        import garmin_security
        token_json = client.client.dumps()
        pair = _token_pair(token_json)
        if pair is None or pair == state["saved"] or pair == state["given_up"]:
            return
        if pair != state["pending"]:
            state["pending"], state["tries"] = pair, 0
        state["tries"] += 1
        if garmin_security.save_token_json(token_json, report_failure=state["tries"] == 1):
            state["saved"], state["pending"] = pair, None
        elif state["tries"] >= _TOKEN_SAVE_ATTEMPTS:
            state["given_up"] = pair
    except Exception as e:
        if not state["error_logged"]:
            state["error_logged"] = True
            log.warning(f"  Token check failed ({type(e).__name__}: {e}) — "
                        f"a token the library renews may not be saved")


def _log_token_watch(client) -> None:
    """INFO line after a login (v1.7.8.4): the watch is running, and what has happened to the
    pair so far — unchanged, or renewed by the library and saved. It makes the fix visible in the
    first run, not only after a renewal. Says nothing where nothing true can be said: no watch
    (_start_token_watch() has warned), a renewed pair that is not saved, or a failed check (each
    of them has a warning of its own). Reads the state, changes nothing, cannot raise (.get(): it
    runs inside login()'s try block, where an exception would count as a rejected token)."""
    state = getattr(client, _TOKEN_STATE, None)
    if not isinstance(state, dict):
        return
    if state.get("pending") is not None or state.get("given_up") is not None or state.get("error_logged"):
        return
    if state.get("saved") == state.get("start"):
        log.info("  Token watch active — pair unchanged since login")
    else:
        log.info("  Token watch active — pair renewed and saved at login")


# ══════════════════════════════════════════════════════════════════════════════
#  Login
# ══════════════════════════════════════════════════════════════════════════════

def login(on_key_required=None, on_token_expired=None, on_mfa_required=None,
          on_sso_required=None):
    """
    Logs in to Garmin Connect. Tries saved token first, falls back to SSO.

    Token flow:
      Path 1 — Token valid:
        read_token_json() → garmin.login(<token JSON string>) → probe call → return client
        (the token pair the library renews meanwhile is saved: persist_token_if_changed())
      Path 2 — Token expired (probe fails):
        clear_token() → on_token_expired() → Proceed? → SSO (Path 3)
      Path 3 — No token (first setup or after clear):
        on_sso_required() → Proceed?
        → Garmin(email, pw, return_on_mfa=True) → login()
        → MFA required: on_mfa_required() → resume_login()
        → save_token() → return client
      Path 3b — Enc-key missing (WCM empty after Windows update):
        on_key_required() → re-enter key → retry read_token_json()
        → success: Path 1 | failure: Path 3

    Callbacks (optional):
      on_key_required()   -- callable: () -> str | None
      on_token_expired()  -- callable: () -> bool
      on_mfa_required()   -- callable: () -> str | None
                             Returns MFA code entered by user, or None on cancel.
      on_sso_required()   -- callable: () -> bool
                             Called before first SSO request (Path 3).
                             User confirms before garminconnect fires any request.
                             Returns True to proceed, False to cancel.
                             If None (e.g. headless/standalone), SSO starts automatically.
    """
    # Variant B (the official Personal API) has no garminconnect login: stop before the library is imported and before
    # anything is read or written (v1.7.9.7, P6b-1). In variant A the check returns None and nothing changes. The entry
    # points of the app answer earlier and in plain words; this is the hard stop for a way that was forgotten.
    notice = build_variant.a_only_notice("Login")
    if notice is not None:
        raise GarminLoginError(notice)

    try:
        from garminconnect import Garmin
    except ImportError:
        log.error("garminconnect not installed: pip install \"garminconnect>=0.3.23\" (needs Python 3.12 or newer)")
        raise GarminLoginError("garminconnect not installed")

    import garmin_security

    log.info("Connecting to Garmin Connect ...")

    # ── Path 3b — Enc-key missing: auto-generate, token will be re-created ────
    if cfg.GARMIN_TOKEN_FILE.exists() and garmin_security.get_enc_key() is None:
        log.warning("  Encryption key not found in WCM — auto-generating new key")
        garmin_security.generate_enc_key()
        # Existing token was encrypted with the old key — cannot be decrypted.
        # Clear it so Path 3 (SSO) runs cleanly and re-encrypts with the new key.
        garmin_security.log_token_event("invalidated", "enc_key_missing_wcm")
        garmin_security.clear_token()
        log.warning("  Saved token cleared — re-login required")

    # ── Path 1 — Try saved token ───────────────────────────────────────────────
    # The token goes to the library as a JSON string, straight from memory (v1.7.8.3): no plaintext
    # folder, and nothing the library could write back to disk after a renewal. The folder is
    # removed once first: older versions left a garmin_tokens.json in it (see the block comment
    # "Token refresh persistence").
    garmin_security._clear_token_dir()
    token_json = garmin_security.read_token_json()
    if token_json:
        client = None
        try:
            client = Garmin()
            _start_token_watch(client, token_json)
            client.login(token_json)
            persist_token_if_changed(client)    # login() renews a token with less than 15 minutes left
            # Probe call — verify token is still accepted by Garmin
            from datetime import date
            client.get_user_summary(date.today().isoformat())
            persist_token_if_changed(client)    # a 401 on the probe renews it too
            log.info("  ✓ Login via saved token")
            _log_token_watch(client)
            garmin_security.log_token_event("valid", "token_reused")
            return client
        except Exception as e:
            from garminconnect import GarminConnectTooManyRequestsError
            err = str(e)
            if isinstance(e, GarminConnectTooManyRequestsError) or "429" in err or "403" in err:
                log.warning(f"  Token probe failed ({err[:60]}) — not falling back to SSO to protect IP")
                # The token is kept — and the library may have renewed it before it failed.
                persist_token_if_changed(client)
                garmin_security.log_token_event("blocked", "rate_limited",
                                                 exception_type=type(e).__name__, detail=err[:100],
                                                 **_cause_fields(e))
                raise GarminLoginError(f"Token probe failed: {err}")
            log.warning(f"  Saved token rejected by Garmin — token expired ({type(e).__name__}: {e})")
            garmin_security.log_token_event("invalidated", "rejected_by_garmin",
                                             exception_type=type(e).__name__, detail=str(e)[:100],
                                             **_cause_fields(e))
            garmin_security.clear_token()

            # ── Path 2 — Token expired: warn about 429 risk ───────────────────
            if on_token_expired:
                proceed = on_token_expired()
                if not proceed:
                    log.info("  Login cancelled by user")
                    return None

    # ── Path 3 — SSO login (first setup or after expired token) ───────────────
    if on_sso_required:
        proceed = on_sso_required()
        if not proceed:
            log.info("  SSO login cancelled by user")
            return None

    # ── Path 3 headless guard — unresolved MFA block (v1.6.5.9) ───────────────
    # Only applies when no interactive MFA callback is available — an
    # interactive caller (on_mfa_required set) can resolve MFA itself and
    # is exactly how the block gets cleared (a real created/sso_login event).
    if on_mfa_required is None and garmin_security.has_unresolved_mfa_block():
        log.error("  SSO blocked — unresolved MFA flag in token log. "
                  "Run Test Connection in the GUI to resolve.")
        raise GarminLoginError(
            "SSO blocked: unresolved MFA flag — run Test Connection in the GUI first")

    if garmin_security.get_enc_key() is None:
        if not garmin_security.generate_enc_key():
            log.warning("  Auto-generate enc_key failed — falling back to manual entry")
            if on_key_required:
                enc_key = on_key_required()
                if enc_key and not garmin_security.store_enc_key(enc_key):
                    log.warning("  Manually entered enc_key could not be stored in WCM — "
                                "token save will likely fail")

    def _logged_mfa_prompt():
        """Wraps on_mfa_required to log the MFA event with its outcome,
        without changing the callback contract (str | None still returned).
        try/finally so a crash inside the callback itself is still logged
        as a presented challenge (v1.6.5.9)."""
        mfa_code = None
        try:
            mfa_code = on_mfa_required()
            return mfa_code
        finally:
            garmin_security.log_token_event(
                "mfa", "challenge_presented",
                solved="yes" if mfa_code else "no")

    try:
        cfg.GARMIN_TOKEN_DIR.mkdir(parents=True, exist_ok=True)
        client = Garmin(cfg.GARMIN_EMAIL, cfg.GARMIN_PASSWORD,
                         prompt_mfa=_logged_mfa_prompt if on_mfa_required else None)
        client.login(str(cfg.GARMIN_TOKEN_DIR))

        log.info("  ✓ Login successful (SSO)")
        if not garmin_security.save_token():
            log.warning("  Login succeeded but token could not be saved — "
                        "next run will require a new login")
        else:
            # A pair the library renews later in this session is saved too (the library still
            # keeps the token folder as its store here: a renewal re-creates garmin_tokens.json
            # in it until the next login removes it — known limit, issue #25).
            _start_token_watch(client)
            _log_token_watch(client)
        return client

    except GarminLoginError:
        raise
    except Exception as e:
        if _is_mfa_no_callback_error(e):
            garmin_security.log_token_event("blocked", "mfa_required_no_callback")
            log.error("  Login failed: MFA required, no interactive callback available")
            raise GarminLoginError(
                "MFA required — no interactive callback available") from e
        log.error(f"Login failed: {e}")
        raise GarminLoginError(f"Login failed: {e}") from e


# ══════════════════════════════════════════════════════════════════════════════
#  API call wrapper
# ══════════════════════════════════════════════════════════════════════════════

def api_call(client, method: str, *args, label: str = ""):
    """Single API call with delay and error handling. Returns (data, success).

    Logs a debug-level "Fetching ..." line before the call (v1.7.1.7) —
    silent at the normal sync's default INFO level, so no behavior change
    there. Visible when a caller raises the root logger to DEBUG for its
    own duration (e.g. Force-Refetch's progress dialog, panel_outputs.py)
    — reuses this single log line rather than adding a separate
    progress-callback parameter through the fetch_raw()/_fetch_and_assess()
    chain.

    Token refresh (v1.7.8.3): on every way out — success, 429, another error, a stop
    request — persist_token_if_changed() saves a token pair the library renewed before
    or during the call (see "Token refresh persistence"); it never raises.
    """
    try:
        return _call_once(client, method, *args, label=label)
    finally:
        persist_token_if_changed(client)


def _call_once(client, method: str, *args, label: str = ""):
    """The call itself (stop check, delay, error handling); api_call() adds the token check."""
    if _is_stopped():
        return None, False
    log.debug(f"    Fetching {label or method} ...")
    try:
        data = getattr(client, method)(*args)
        time.sleep(random.uniform(cfg.REQUEST_DELAY_MIN, cfg.REQUEST_DELAY_MAX))
        return data, True
    except Exception as e:
        from garminconnect import GarminConnectTooManyRequestsError
        if isinstance(e, GarminConnectTooManyRequestsError) or "429" in str(e):
            log.critical("  ✗ RATE LIMIT (429) — stopping immediately to protect IP.")
            if _stop_event is not None:
                _stop_event.set()
            return None, False
        log.warning(f"    ✗ {label or method}: {e}")
        time.sleep(random.uniform(cfg.REQUEST_DELAY_MIN, cfg.REQUEST_DELAY_MAX))
        return None, False


# ══════════════════════════════════════════════════════════════════════════════
#  Raw data fetch
# ══════════════════════════════════════════════════════════════════════════════

def fetch_raw(client, date_str: str, extra_endpoints: list | None = None) -> tuple:
    """
    Fetches all available Garmin API endpoints and returns raw data.

    Parameters
    ----------
    extra_endpoints : list[tuple] | None
        Optional additional (method, args, key) tuples, appended to the
        15 baseline endpoints below before the fetch loop runs. Used by
        garmin_collector to fetch user-enabled API-Capability-Scan
        candidates (v1.6.8) — this function stays config-blind, it only
        ever receives a ready-made tuple list in the same shape as the
        baseline entries. Baseline endpoints always run, regardless of
        what (if anything) is passed here.

    Returns
    -------
    tuple (raw: dict, failed_endpoints: list[str])
      raw              — collected data keyed by endpoint label
      failed_endpoints — labels of endpoints that returned no data
    """
    raw = {"date": date_str}
    failed_endpoints = []

    endpoints = [
        ("get_sleep_data",           (date_str,), "sleep"),
        ("get_stress_data",          (date_str,), "stress"),
        ("get_body_battery",         (date_str,), "body_battery"),
        ("get_heart_rates",          (date_str,), "heart_rates"),
        ("get_respiration_data",     (date_str,), "respiration"),
        ("get_spo2_data",            (date_str,), "spo2"),
        ("get_stats",                (date_str,), "stats"),
        ("get_steps_data",           (date_str,), "steps"),
        ("get_user_summary",         (date_str,), "user_summary"),
        ("get_activities_fordate",   (date_str,), "activities"),
        ("get_training_status",      (date_str,), "training_status"),
        ("get_training_readiness",   (date_str,), "training_readiness"),
        ("get_hrv_data",             (date_str,), "hrv"),
        # v1.7.6.10: with the day (start, end, "daily") — without arguments the API answers with the CURRENT
        # prediction, dated with the day of the call. The answer is a list; see _prediction_of_day().
        ("get_race_predictions",     (date_str, date_str, "daily"), "race_predictions"),
        ("get_max_metrics",          (date_str,), "max_metrics"),
    ]

    if extra_endpoints:
        endpoints = endpoints + list(extra_endpoints)

    for method, args, key in endpoints:
        if _is_stopped():
            break
        data, success = api_call(client, method, *args, label=key)
        if data is not None:
            raw[key] = data
        elif not success:
            failed_endpoints.append(key)

    # v1.7.6.10: the race predictions of a day come as a list (one entry per day of the range): the entry of the
    # day becomes the field, as the archive has always held it (a dict); no entry (a day before the API's history)
    # means no field. Not a failed endpoint: the call itself worked.
    if "race_predictions" in raw:
        entry = _prediction_of_day(raw["race_predictions"], date_str)
        if entry is None:
            del raw["race_predictions"]
        else:
            raw["race_predictions"] = entry

    if not _is_stopped():
        time.sleep(random.uniform(10, 20))

    return raw, failed_endpoints


def _prediction_of_day(answer, date_str: str):
    """
    The prediction of one day out of the answer of get_race_predictions(day, day, "daily") (v1.7.6.10).

    The answer is a list with one entry per day of the range: the dict whose `calendarDate` is exactly
    `date_str`, else None (an empty list — the API holds no prediction for that day — or entries of other
    days only). A dict (the shape of the call without a date, and of days stored before v1.7.6.10) is
    returned as it is; garmin_normalizer.own_day_prediction() judges it. Anything else is None. Pure, nothing is guessed.
    """
    if isinstance(answer, dict):
        return answer
    if isinstance(answer, list):
        for item in answer:
            if isinstance(item, dict) and item.get("calendarDate") == date_str:
                return item
    return None


# ══════════════════════════════════════════════════════════════════════════════
#  Device list
# ══════════════════════════════════════════════════════════════════════════════

def get_devices(client) -> list:
    """Fetches all registered devices, logs them, returns sorted list."""
    devices = []
    try:
        raw = client.get_devices()
        if not isinstance(raw, list):
            raw = []
        for d in raw:
            if not isinstance(d, dict):
                continue
            name       = d.get("productDisplayName") or d.get("deviceTypeName") or "Unknown"
            device_id  = d.get("deviceId") or d.get("unitId")
            last_used  = _parse_device_date(d.get("lastUsed")) or "unknown"
            first_used = None
            for field in ("registeredDate", "activationDate", "firstSyncTime"):
                first_used = _parse_device_date(d.get(field))
                if first_used:
                    break
            devices.append({
                "name":       name,
                "id":         device_id,
                "first_used": first_used,
                "last_used":  last_used,
            })
        devices.sort(key=lambda x: x["first_used"] or "9999")
        log.info(f"  Registered devices ({len(devices)}):")
        for dv in devices:
            log.info(f"    {dv['name']:30s}  first: {dv['first_used'] or '?':10s}  last: {dv['last_used']}")
    except Exception as e:
        log.warning(f"  Could not fetch device list: {e}")
    return devices


# ══════════════════════════════════════════════════════════════════════════════
#  Internal helper
# ══════════════════════════════════════════════════════════════════════════════

# _parse_device_date moved to garmin_utils.py
_parse_device_date = utils.parse_device_date
