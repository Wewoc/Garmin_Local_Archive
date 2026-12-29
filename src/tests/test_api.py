#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_api.py — garmin_api

Run from the project folder:
    python tests/test_api.py

Part of the per-module split of the former test_local.py (v1.7.4.0.2);
shared setup and helpers live in gla_testenv.py.
"""

import json
import sys
import threading
from unittest.mock import MagicMock, patch

from gla_testenv import _TMPDIR, _cfg_values  # sets up the environment; must precede garmin_* imports
from support import check, section, summary

# ══════════════════════════════════════════════════════════════════════════════
#  4l. garmin_api — login paths, api_call, fetch_raw stop handling, get_devices
#      (v1.7.4.0.2). No network, no Windows Credential Manager: garminconnect
#      is replaced by a fake module and garmin_security's key/token functions
#      are mocked.
# ══════════════════════════════════════════════════════════════════════════════
section("4l. garmin_api — login paths, api_call, fetch_raw, get_devices")
import garmin_api as _api7
import garmin_security as _gs7
import types as _types7


class _FakeTooMany(Exception):
    pass


# The token the fake library starts with (what read_token_json() hands to login()) and what its
# serializer (client.client.dumps()) returns until the fake "renews" the pair (v1.7.8.3, issue #25).
_SAVED = json.dumps({"di_token": "a1", "di_refresh_token": "r1", "di_client_id": "cid"})


def _make_garmin(login_error=None, summary_error=None, rotate_on_login=False, rotate_on_probe=False,
                 inner=True):
    created = []

    class _Inner:
        def __init__(self):
            self.di_token, self.di_refresh_token, self.di_client_id = "a1", "r1", "cid"

        def dumps(self):
            return json.dumps({"di_token": self.di_token, "di_refresh_token": self.di_refresh_token,
                               "di_client_id": self.di_client_id})

        def renew(self, n):
            """What the library does when it renews the pair: new access and refresh token."""
            self.di_token, self.di_refresh_token = f"a{n}", f"r{n}"

        def renew_part(self, access=None, refresh=None):
            """Only one of the two tokens changes."""
            self.di_token = access or self.di_token
            self.di_refresh_token = refresh or self.di_refresh_token

    class _Garmin:
        def __init__(self, *a, **kw):
            self.args, self.kwargs = a, kw
            self.login_arg = None
            if inner:
                self.client = _Inner()
            created.append(self)

        def login(self, token_dir=None):
            self.login_arg = token_dir
            if rotate_on_login:
                self.client.renew(2)
            if login_error is not None:
                raise login_error

        def get_user_summary(self, d):
            if rotate_on_probe:
                self.client.renew(3)
            if summary_error is not None:
                raise summary_error

        def get_x(self, d):
            return {"v": d}

        def get_renewing_then_429(self):
            self.client.renew(8)
            raise RuntimeError("HTTP 429 Too Many Requests")

        def get_renewing_then_interrupt(self):
            self.client.renew(6)
            raise KeyboardInterrupt()          # not an Exception: _call_once does not catch it

    return _Garmin, created


def _login(garmin_cls, *, token_file=False, enc_key="key", gen_key=True, store_key=True,
           saved_token=False, unresolved_mfa=False, save_token=True, save_json=True, during=None,
           token_dir=None, **callbacks):
    """Runs api.login() against the fake garminconnect. Returns (result, error, mocks).
    saved_token: True -> read_token_json() returns the fake's starting token (_SAVED), False -> None,
    a string -> that text. save_json: result of save_token_json() (a list: one result per call).
    during: optional callable run while the mocks are still active (e.g. to call the
    MFA prompt); its outcome is stored in mocks["_during"] as ("ok", value) / ("error", exc).
    mocks["_order"]: the calls in the order they happened ("clear", "read", ("save", json), ("event", kind, reason))."""
    order = []
    token_text = _SAVED if saved_token is True else (None if saved_token is False else saved_token)
    save_results = iter(save_json) if isinstance(save_json, list) else None

    def _save_json(token_json, **kw):
        order.append(("save", token_json))
        return next(save_results) if save_results is not None else save_json

    mocks = {
        "get_enc_key": MagicMock(return_value=enc_key),
        "generate_enc_key": MagicMock(return_value=gen_key),
        "store_enc_key": MagicMock(return_value=store_key),
        "read_token_json": MagicMock(side_effect=lambda: order.append("read") or token_text),
        "clear_token": MagicMock(),
        "_clear_token_dir": MagicMock(side_effect=lambda: order.append("clear")),
        "log_token_event": MagicMock(side_effect=lambda *a, **k: order.append(("event",) + tuple(a[:2]))),
        "has_unresolved_mfa_block": MagicMock(return_value=unresolved_mfa),
        "save_token": MagicMock(return_value=save_token),
        "save_token_json": MagicMock(side_effect=_save_json),
    }
    fake = _types7.ModuleType("garminconnect")
    fake.Garmin = garmin_cls
    fake.GarminConnectTooManyRequestsError = _FakeTooMany
    _tf = _TMPDIR / "api4l" / "token.enc"
    _tf.parent.mkdir(parents=True, exist_ok=True)
    _tf.unlink(missing_ok=True)
    if token_file:
        _tf.write_text("x", encoding="utf-8")
    result, error = None, None
    mocks["_during"] = None
    mocks["_order"] = order
    patched = {k: v for k, v in mocks.items() if not k.startswith("_") or k == "_clear_token_dir"}
    with patch.dict(sys.modules, {"garminconnect": fake}), \
         patch.multiple(_gs7, **patched), \
         _cfg_values(GARMIN_TOKEN_FILE=_tf, GARMIN_TOKEN_DIR=token_dir or (_tf.parent / "tokendir"),
                     GARMIN_EMAIL="user@example.com", GARMIN_PASSWORD="pw"):
        try:
            result = _api7.login(**callbacks)
        except _api7.GarminLoginError as e:
            error = e
        if during is not None:
            try:
                mocks["_during"] = ("ok", during())
            except Exception as e:          # noqa: BLE001 - the test inspects it
                mocks["_during"] = ("error", e)
    return result, error, mocks


# -- garminconnect missing ---------------------------------------------------------------------
with patch.dict(sys.modules, {"garminconnect": None}):
    try:
        _api7.login()
        _err = None
    except _api7.GarminLoginError as e:
        _err = e
check("login: garminconnect not installed -> GarminLoginError says so",
      _err is not None and "not installed" in str(_err))

# -- variant B: the hard stop at the head of login() (v1.7.9.7, P6b-1) -----------------------------------
_bv = _api7.build_variant
_bv_saved = _bv.BUILD_VARIANT
_token_probe = _TMPDIR / "api4l" / "token.enc"
_G, _created = _make_garmin()
try:
    _bv.BUILD_VARIANT = "B"
    _want_b = _bv.a_only_notice("Login")
    _res, _err, _m = _login(_G, saved_token=True, token_file=True)
    _token_after = _token_probe.read_text(encoding="utf-8")   # before the next _login() resets the file
    with patch.dict(sys.modules, {"garminconnect": None}):
        try:
            _api7.login()
            _err_nolib = None
        except _api7.GarminLoginError as e:
            _err_nolib = e
    _bv.BUILD_VARIANT = "X"
    _G2, _created2 = _make_garmin()
    _res_x, _err_x_login, _m_x = None, None, None
    try:
        _res_x, _err_x_login, _m_x = _login(_G2, saved_token=True)
        _err_x = None
    except ValueError as e:
        _err_x = e
finally:
    _bv.BUILD_VARIANT = _bv_saved
check("login in variant B: GarminLoginError with the fixed sentence of the check, no result", _res is None and _want_b and str(_err) == _want_b)
check("login in variant B: the library is never created, no key is read or made, no token is read, cleared or saved, the token file is untouched",
      _created == [] and _m["_order"] == [] and not _m["get_enc_key"].called and not _m["generate_enc_key"].called
      and not _m["read_token_json"].called and not _m["clear_token"].called and not _m["save_token"].called
      and not _m["save_token_json"].called and not _m["_clear_token_dir"].called and _token_after == "x")
check("login in variant B: the stop comes before the check for the library — without garminconnect installed it is still the variant sentence",
      _err_nolib is not None and str(_err_nolib) == _want_b)
check("login with an unknown variant: ValueError (not a login error, not variant A), the library is never created",
      _res_x is None and isinstance(_err_x, ValueError) and _created2 == [])
check("the variant is back at A after the cases (the check in variant A changes nothing: the tests below run as before)", _bv.BUILD_VARIANT == "A")

# -- saved token ----------------------------------------------------------------------------------
_G, _created = _make_garmin()
_res, _err, _m = _login(_G, saved_token=True)
check("login: a valid saved token logs in without SSO",
      _res is not None and _err is None and len(_created) == 1 and _created[0].args == ())
check("login: a token login ends with the 'valid' event; the token folder is removed once, at the start, and not again afterwards",
      _m["_order"].count("clear") == 1 and _m["log_token_event"].call_args.args == ("valid", "token_reused"))
check("login: the saved token goes to the library as the JSON string itself — no token folder path",
      _created[0].login_arg == _SAVED)
check("login: the token folder of older versions is removed once, before the token is read",
      _m["_order"][:2] == ["clear", "read"])

_G, _created = _make_garmin()
_res, _err, _m = _login(_G, token_file=True, enc_key=None, on_sso_required=lambda: False)
check("login: token file but no encryption key -> a new key is generated and the old token cleared",
      _m["generate_enc_key"].called and _m["clear_token"].called
      and ("invalidated", "enc_key_missing_wcm") in [c.args[:2] for c in _m["log_token_event"].call_args_list])

_G, _created = _make_garmin(summary_error=_FakeTooMany("slow down"))
_res, _err, _m = _login(_G, saved_token=True)
check("login: rate limit while probing the token -> error, no fallback to SSO, the token is kept (not cleared); "
      "the token folder is removed once, at the start only",
      _err is not None and "Token probe failed" in str(_err) and len(_created) == 1
      and _m["_order"].count("clear") == 1 and not _m["clear_token"].called)
check("login: rate limit is logged as 'blocked'",
      _m["log_token_event"].call_args.args[:2] == ("blocked", "rate_limited"))

_G, _created = _make_garmin(summary_error=RuntimeError("HTTP 403 forbidden"))
_res, _err, _m = _login(_G, saved_token=True)
check("login: a 403 while probing the token is treated like a rate limit (no SSO)",
      _err is not None and len(_created) == 1)

_G, _created = _make_garmin(summary_error=RuntimeError("token rejected"))
_res, _err, _m = _login(_G, saved_token=True, on_token_expired=lambda: False)
check("login: a rejected token is cleared; the user declines a new login -> None",
      _res is None and _err is None and _m["clear_token"].called
      and ("invalidated", "rejected_by_garmin") in [c.args[:2] for c in _m["log_token_event"].call_args_list])

_G, _created = _make_garmin(summary_error=RuntimeError("token rejected"))
_res, _err, _m = _login(_G, saved_token=True, on_token_expired=lambda: True)
check("login: a rejected token, the user accepts -> new SSO login succeeds and the token is saved",
      _res is not None and len(_created) == 2 and _m["save_token"].called
      and _created[1].args == ("user@example.com", "pw"))

# -- SSO ---------------------------------------------------------------------------------------------
_G, _created = _make_garmin()
_res, _err, _m = _login(_G, on_sso_required=lambda: False)
check("login: SSO declined by the user -> None, nothing is created", _res is None and _created == [])

_G, _created = _make_garmin()
_res, _err, _m = _login(_G, unresolved_mfa=True)
check("login: an unresolved MFA block without an MFA callback stops the SSO login",
      _err is not None and "unresolved MFA" in str(_err) and _created == [])
_G, _created = _make_garmin()
_res, _err, _m = _login(_G, unresolved_mfa=True, on_mfa_required=lambda: "123456")
check("login: the same block with an MFA callback does not stop the login",
      _res is not None and _err is None)

_G, _created = _make_garmin()
_res, _err, _m = _login(_G, save_token=False)
check("login: SSO succeeds even when the token cannot be saved",
      _res is not None and _err is None and _m["save_token"].called)

_G, _created = _make_garmin()
_res, _err, _m = _login(_G, enc_key=None, gen_key=False, on_key_required=lambda: "typed-key")
check("login: automatic key generation failed -> the key typed by the user is stored",
      _m["store_enc_key"].call_args.args == ("typed-key",) and _res is not None)
_G, _created = _make_garmin()
_res, _err, _m = _login(_G, enc_key=None, gen_key=False, store_key=False,
                        on_key_required=lambda: "typed-key")
check("login: a typed key that cannot be stored is only a warning", _res is not None)
_G, _created = _make_garmin()
_res, _err, _m = _login(_G, enc_key=None, gen_key=False)
check("login: key generation failed and no callback -> the login still goes on",
      _res is not None and not _m["store_enc_key"].called)

# MFA prompt wrapper
_G, _created = _make_garmin()
_seen = []
_res, _err, _m = _login(_G, on_mfa_required=lambda: _seen.append("asked") or "123456",
                        during=lambda: _created[0].kwargs["prompt_mfa"]())
check("login: with an MFA callback the client gets a prompt that returns the code",
      _m["_during"] == ("ok", "123456") and _seen == ["asked"])
check("login: an answered MFA challenge is logged as solved",
      _m["log_token_event"].call_args.args[:2] == ("mfa", "challenge_presented")
      and _m["log_token_event"].call_args.kwargs == {"solved": "yes"})
_G, _created = _make_garmin()
_res, _err, _m = _login(_G, on_mfa_required=lambda: None,
                        during=lambda: _created[0].kwargs["prompt_mfa"]())
check("login: a cancelled MFA challenge is logged as not solved",
      _m["log_token_event"].call_args.kwargs == {"solved": "no"})


def _mfa_callback_crashes():
    raise RuntimeError("dialog crashed")


_G, _created = _make_garmin()
_res, _err, _m = _login(_G, on_mfa_required=_mfa_callback_crashes,
                        during=lambda: _created[0].kwargs["prompt_mfa"]())
check("login: a crashing MFA callback is still logged as a presented challenge, error passes on",
      _m["_during"][0] == "error" and isinstance(_m["_during"][1], RuntimeError)
      and _m["log_token_event"].call_args.kwargs == {"solved": "no"})
_G, _created = _make_garmin()
_res, _err, _m = _login(_G)
check("login: without an MFA callback the client gets no MFA prompt",
      _created[0].kwargs["prompt_mfa"] is None)

# SSO failures
_G, _created = _make_garmin(login_error=RuntimeError("bad credentials"))
_res, _err, _m = _login(_G)
check("login: an SSO failure becomes GarminLoginError with the reason",
      _err is not None and "Login failed: bad credentials" in str(_err))
_G, _created = _make_garmin(login_error=RuntimeError("MFA Required but no prompt_mfa mechanism supplied"))
_res, _err, _m = _login(_G)
check("login: MFA required but no callback -> specific error and a 'blocked' event",
      _err is not None and "MFA required" in str(_err)
      and ("blocked", "mfa_required_no_callback") in [c.args[:2] for c in _m["log_token_event"].call_args_list])
_G, _created = _make_garmin(login_error=_api7.GarminLoginError("already a login error"))
_res, _err, _m = _login(_G)
check("login: a GarminLoginError from inside is passed on unchanged",
      _err is not None and str(_err) == "already a login error")

# -- api_call ----------------------------------------------------------------------------------------------
class _Client:
    def __init__(self, **methods):
        for k, v in methods.items():
            setattr(self, k, v)


_ev7 = threading.Event()
with patch("garmin_api.time.sleep"):
    _d, _ok = _api7.api_call(_Client(get_x=lambda d: {"v": d}), "get_x", "2024-05-01", label="x")
check("api_call: success returns the data and True", (_d, _ok) == ({"v": "2024-05-01"}, True))

# a stop request before the call
_api7.set_stop_event(_ev7)
_ev7.set()
_calls = []
with patch("garmin_api.time.sleep"):
    _d, _ok = _api7.api_call(_Client(get_x=lambda d: _calls.append(d)), "get_x", "2024-05-01")
check("api_call: a set stop event -> no call at all, (None, False)",
      (_d, _ok) == (None, False) and _calls == [])
_api7.set_stop_event(None)


def _raises(exc):
    def _f(*a):
        raise exc
    return _f


_ev7 = threading.Event()
_api7.set_stop_event(_ev7)
_fake_gc7 = _types7.ModuleType("garminconnect")
_fake_gc7.GarminConnectTooManyRequestsError = _FakeTooMany
with patch("garmin_api.time.sleep"), patch.dict(sys.modules, {"garminconnect": _fake_gc7}):
    _d, _ok = _api7.api_call(_Client(get_x=_raises(RuntimeError("HTTP 429 Too Many Requests"))), "get_x")
check("api_call: a 429 error sets the stop event and returns (None, False)",
      (_d, _ok) == (None, False) and _ev7.is_set())
_ev7.clear()
with patch("garmin_api.time.sleep"), patch.dict(sys.modules, {"garminconnect": _fake_gc7}):
    _d, _ok = _api7.api_call(_Client(get_x=_raises(_FakeTooMany("rate"))), "get_x")
check("api_call: the library's too-many-requests error also sets the stop event",
      (_d, _ok) == (None, False) and _ev7.is_set())
_api7.set_stop_event(None)
with patch("garmin_api.time.sleep"), patch.dict(sys.modules, {"garminconnect": _fake_gc7}):
    _d, _ok = _api7.api_call(_Client(get_x=_raises(RuntimeError("HTTP 500"))), "get_x")
check("api_call: another error -> (None, False), no stop event", (_d, _ok) == (None, False))

# -- fetch_raw: stop handling -----------------------------------------------------------------------------------
_ev7 = threading.Event()
_ev7.set()
_api7.set_stop_event(_ev7)
_sleeps = []
with patch("garmin_api.time.sleep", side_effect=lambda s: _sleeps.append(s)):
    _raw7, _failed7 = _api7.fetch_raw(MagicMock(), "2024-05-01")
_api7.set_stop_event(None)
check("fetch_raw: a stop event that is already set -> only the date, no failures, no pause",
      _raw7 == {"date": "2024-05-01"} and _failed7 == [] and _sleeps == [])

_ev7 = threading.Event()
_api7.set_stop_event(_ev7)
_cl = MagicMock()
_cl.get_sleep_data.side_effect = RuntimeError("HTTP 429 Too Many Requests")
with patch("garmin_api.time.sleep"):
    _raw7, _failed7 = _api7.fetch_raw(_cl, "2024-05-01")
_api7.set_stop_event(None)
check("fetch_raw: a 429 on one endpoint stops the remaining endpoints",
      _ev7.is_set() and not _cl.get_stress_data.called)

# -- get_devices ---------------------------------------------------------------------------------------------------
_cl = MagicMock()
_cl.get_devices.return_value = [
    {"productDisplayName": "Fenix 7", "deviceId": 1,
     "registeredDate": "2022-05-01T10:00:00", "lastUsed": "2024-05-01"},
    {"deviceTypeName": "Edge", "unitId": 2, "firstSyncTime": 1600000000000},
    "garbage",
    {"deviceId": 3},
]
_dev = _api7.get_devices(_cl)
check("get_devices: non-object entries are skipped", len(_dev) == 3)
check("get_devices: the name falls back to the type name, then to 'Unknown'",
      sorted(d["name"] for d in _dev) == ["Edge", "Fenix 7", "Unknown"])
check("get_devices: the id falls back to the unit id",
      {d["name"]: d["id"] for d in _dev} == {"Fenix 7": 1, "Edge": 2, "Unknown": 3})
check("get_devices: first_used comes from the first usable date field, last_used defaults to 'unknown'",
      {d["name"]: (d["first_used"], d["last_used"]) for d in _dev}
      == {"Fenix 7": ("2022-05-01", "2024-05-01"),
          "Edge": ("2020-09-13", "unknown"),
          "Unknown": (None, "unknown")})
check("get_devices: sorted by first use, devices without a date last",
      [d["name"] for d in _dev] == ["Edge", "Fenix 7", "Unknown"])
_cl = MagicMock()
_cl.get_devices.return_value = {"not": "a list"}
check("get_devices: an answer that is not a list -> []", _api7.get_devices(_cl) == [])
_cl = MagicMock()
_cl.get_devices.side_effect = RuntimeError("devices endpoint down")
check("get_devices: an error -> [], no crash", _api7.get_devices(_cl) == [])

# ══════════════════════════════════════════════════════════════════════════════
#  J. garmin_api (pure helpers + fetch_raw() extra_endpoints — no live Garmin
#     Connect credentials required, api_call() is mocked throughout; the
#     rest of garmin_api.py — login(), the 15-baseline api_call() path
#     itself — remains untested, see MAINTENANCE_GARMIN.md)
# ══════════════════════════════════════════════════════════════════════════════
section("J. garmin_api (pure helpers)")
import garmin_api as api

# _is_mfa_no_callback_error
check("_is_mfa_no_callback_error: exact library message → True",
      api._is_mfa_no_callback_error(
          Exception("MFA Required but no prompt_mfa mechanism supplied")) == True)
check("_is_mfa_no_callback_error: unrelated message → False",
      api._is_mfa_no_callback_error(Exception("Some other login failure")) == False)
check("_is_mfa_no_callback_error: empty message → False",
      api._is_mfa_no_callback_error(Exception("")) == False)

# _cause_fields
_no_cause = Exception("plain error")
check("_cause_fields: no __cause__ → empty dict",
      api._cause_fields(_no_cause) == {})

try:
    try:
        raise ValueError("original network timeout")
    except ValueError as _root:
        raise RuntimeError("wrapper message") from _root
except RuntimeError as _chained:
    _fields = api._cause_fields(_chained)
    check("_cause_fields: cause_type captured",
      _fields.get("cause_type") == "ValueError")
check("_cause_fields: cause_detail captured",
      _fields.get("cause_detail") == "original network timeout")

# ── fetch_raw() — extra_endpoints construction (v1.6.8) ──────────────────────
# api.api_call() mocked throughout — no live Garmin Connect credentials
# needed. time.sleep() also patched — fetch_raw()'s end-of-loop sleep
# (random.uniform(10, 20)) would otherwise stall the test suite for real.

with patch("garmin_api.api_call", return_value=(None, True)) as _mock_api_call_baseline, \
     patch("garmin_api.time.sleep"):
    api.fetch_raw(MagicMock(), "2024-01-01")
check("fetch_raw: extra_endpoints=None → 15 baseline calls only",
      _mock_api_call_baseline.call_count == 15)

with patch("garmin_api.api_call", return_value=(None, True)) as _mock_api_call_extra, \
     patch("garmin_api.time.sleep"):
    api.fetch_raw(MagicMock(), "2024-01-01",
                   extra_endpoints=[("get_body_composition", ("2024-01-01",), "body_weight_raw")])
check("fetch_raw: extra_endpoints appended → 16 calls total",
      _mock_api_call_extra.call_count == 16)
_fr_last_call = _mock_api_call_extra.call_args_list[-1]
check("fetch_raw: extra endpoint called with correct method",
      _fr_last_call.args[1] == "get_body_composition")
check("fetch_raw: extra endpoint called with correct date arg",
      _fr_last_call.args[2] == "2024-01-01")
check("fetch_raw: extra endpoint called with correct label",
      _fr_last_call.kwargs.get("label") == "body_weight_raw")

_fr_methods_seen = [c.args[1] for c in _mock_api_call_extra.call_args_list]
check("fetch_raw: baseline endpoint still called alongside extra",
      "get_sleep_data" in _fr_methods_seen)

# config-blind — zero-arg extra endpoint tuple accepted without special-casing
with patch("garmin_api.api_call", return_value=({"x": 1}, True)) as _mock_api_call_blind, \
     patch("garmin_api.time.sleep"):
    api.fetch_raw(MagicMock(), "2024-01-01",
                   extra_endpoints=[("get_pregnancy_summary", (), "get_pregnancy_summary")])
_fr_blind_last = _mock_api_call_blind.call_args_list[-1]
check("fetch_raw: config-blind — zero-arg extra endpoint, no date appended",
      len(_fr_blind_last.args) == 2 and _fr_blind_last.args[1] == "get_pregnancy_summary")

# extra endpoint data lands in raw dict under its own key
def _fr_data_side_effect(client_arg, method, *args, label=""):
    if method == "get_body_composition":
        return ({"weight": 70000}, True)
    return (None, True)

with patch("garmin_api.api_call", side_effect=_fr_data_side_effect), \
     patch("garmin_api.time.sleep"):
    _fr_raw, _fr_failed = api.fetch_raw(
        MagicMock(), "2024-01-01",
        extra_endpoints=[("get_body_composition", ("2024-01-01",), "get_body_composition")])
check("fetch_raw: extra endpoint data lands in raw dict under its key",
      _fr_raw.get("get_body_composition") == {"weight": 70000})
check("fetch_raw: return type — raw is dict", isinstance(_fr_raw, dict))
check("fetch_raw: return type — failed_endpoints is list", isinstance(_fr_failed, list))

# failed extra endpoint tracked in failed_endpoints, same as baseline
def _fr_fail_side_effect(client_arg, method, *args, label=""):
    if method == "get_hydration_data":
        return (None, False)
    return (None, True)

with patch("garmin_api.api_call", side_effect=_fr_fail_side_effect), \
     patch("garmin_api.time.sleep"):
    _fr_raw_fail, _fr_failed_list = api.fetch_raw(
        MagicMock(), "2024-01-01",
        extra_endpoints=[("get_hydration_data", ("2024-01-01",), "get_hydration_data")])
check("fetch_raw: failed extra endpoint tracked in failed_endpoints",
      "get_hydration_data" in _fr_failed_list)

# ── _prediction_of_day() and its use in fetch_raw() (v1.7.6.10, mutation round v1.7.6.12) ─────────────────
# The date strings are built at run time on purpose: an `is` instead of `==` must not pass by chance
# through string interning, and the order of the entries must expose `<`/`<=` as well as `>`/`>=`.
_pd_day = "2024-05-0" + str(1)
_pd_same = "2024-05-0" + str(1)
_pd_entry = {"calendarDate": _pd_same, "time5K": 1500}
_pd_before = {"calendarDate": "2024-04-30", "time5K": 1600}
_pd_after = {"calendarDate": "2024-05-02", "time5K": 1400}

check("_prediction_of_day: dict is returned as it is (even with another date)",
      api._prediction_of_day(_pd_before, _pd_day) is _pd_before)
check("_prediction_of_day: list, own day in the middle (earlier day first) -> the entry of the day",
      api._prediction_of_day([_pd_before, _pd_entry, _pd_after], _pd_day) is _pd_entry)
check("_prediction_of_day: list, own day in the middle (later day first) -> the entry of the day",
      api._prediction_of_day([_pd_after, _pd_entry, _pd_before], _pd_day) is _pd_entry)
check("_prediction_of_day: list, own day only after junk entries -> junk is skipped",
      api._prediction_of_day(["junk", None, 5, [], _pd_entry], _pd_day) is _pd_entry)
check("_prediction_of_day: list with other days only -> None",
      api._prediction_of_day([_pd_before, _pd_after], _pd_day) is None)
check("_prediction_of_day: empty list -> None", api._prediction_of_day([], _pd_day) is None)
check("_prediction_of_day: None / number / string -> None",
      api._prediction_of_day(None, _pd_day) is None and api._prediction_of_day(5, _pd_day) is None
      and api._prediction_of_day("2024-05-01", _pd_day) is None)


def _pd_run(answer):
    def _side(client_arg, method, *args, label=""):
        if method == "get_race_predictions":
            return (answer, True)
        return (None, True)
    with patch("garmin_api.api_call", side_effect=_side), patch("garmin_api.time.sleep"):
        return api.fetch_raw(MagicMock(), _pd_day)


_pd_raw, _pd_failed = _pd_run([_pd_before, _pd_entry, _pd_after])
check("fetch_raw: race predictions list -> the entry of the day becomes the field",
      _pd_raw.get("race_predictions") is _pd_entry and "race_predictions" not in _pd_failed)
_pd_raw, _pd_failed = _pd_run([_pd_before, _pd_after])
check("fetch_raw: race predictions list without the day -> no field, no failed endpoint",
      "race_predictions" not in _pd_raw and "race_predictions" not in _pd_failed)
_pd_raw, _pd_failed = _pd_run([])
check("fetch_raw: empty race predictions list -> no field, no failed endpoint",
      "race_predictions" not in _pd_raw and "race_predictions" not in _pd_failed)
_pd_raw, _pd_failed = _pd_run(_pd_before)
check("fetch_raw: race predictions dict -> kept as it is",
      _pd_raw.get("race_predictions") is _pd_before)

# ══════════════════════════════════════════════════════════════════════════════
#  4l2. garmin_api — truncated log/event details, key and token paths, log
#       lines, fetch_raw pause and stop, device list log (v1.7.4.0.3).
#       Closes the survivors of the mutation test.
# ══════════════════════════════════════════════════════════════════════════════
section("4l2. garmin_api — details, log lines, pause, device log")
import importlib as _il8
import shutil
from pathlib import Path


class _Rec8:
    """Stands in for garmin_api.log and records (level, message)."""
    def __init__(self):
        self.calls = []
        for _lvl in ("debug", "info", "warning", "error", "critical"):
            setattr(self, _lvl, (lambda lv: lambda msg, *a, **k: self.calls.append((lv, msg)))(_lvl))

    def msgs(self, level=None):
        return [m for lv, m in self.calls if level is None or lv == level]


def _chained8(msg, cause_msg):
    _e = RuntimeError(msg)
    _e.__cause__ = ValueError(cause_msg)
    return _e


def _event8(mocks, kind, reason):
    """Keyword arguments of the log_token_event(kind, reason, ...) call, or None."""
    for _c in mocks["log_token_event"].call_args_list:
        if _c.args[:2] == (kind, reason):
            return _c.kwargs
    return None


# -- truncation of details in the log line and in the token events ------------------------------------
_E150 = "429 " + "e" * 146
_G, _created = _make_garmin(summary_error=_chained8(_E150, "c" * 150))
_rec = _Rec8()
with patch.object(_api7, "log", _rec):
    _res, _err, _m = _login(_G, saved_token=True)
check("login: the rate-limit log line shows exactly the first 60 characters of the error",
      any(("(" + _E150[:60] + ")") in x for x in _rec.msgs("warning")))
check("login: the 'blocked' event carries the first 100 characters of the error and of its cause",
      _event8(_m, "blocked", "rate_limited") == {
          "exception_type": "RuntimeError", "detail": _E150[:100],
          "cause_type": "ValueError", "cause_detail": "c" * 100})
check("login: the error raised afterwards keeps the complete text",
      _err is not None and str(_err) == "Token probe failed: " + _E150)

_E2 = "token rejected " + "r" * 150
_G, _created = _make_garmin(summary_error=_chained8(_E2, "k" * 150))
_res, _err, _m = _login(_G, saved_token=True, on_token_expired=lambda: False)
check("login: the 'invalidated' event carries the first 100 characters of the error and of its cause",
      _event8(_m, "invalidated", "rejected_by_garmin") == {
          "exception_type": "RuntimeError", "detail": _E2[:100],
          "cause_type": "ValueError", "cause_detail": "k" * 100})

# -- encryption key: when a new key is generated, when a typed key is stored ------------------------
_G, _created = _make_garmin()
_rec = _Rec8()
with patch.object(_api7, "log", _rec):
    _res, _err, _m = _login(_G, token_file=True, enc_key="key")
check("login: token file and key present -> no key generation, token not cleared",
      not _m["clear_token"].called and _event8(_m, "invalidated", "enc_key_missing_wcm") is None
      and not any("auto-generating" in x for x in _rec.msgs("warning")))
_G, _created = _make_garmin()
_rec = _Rec8()
with patch.object(_api7, "log", _rec):
    _res, _err, _m = _login(_G, token_file=False, enc_key=None)
check("login: no token file (first setup) and no key -> the 'missing key' repair does not run",
      not _m["clear_token"].called and _event8(_m, "invalidated", "enc_key_missing_wcm") is None
      and not any("auto-generating" in x for x in _rec.msgs("warning")))
_G, _created = _make_garmin()
_rec = _Rec8()
with patch.object(_api7, "log", _rec):
    _res, _err, _m = _login(_G, token_file=True, enc_key=None)
check("login: token file present but key missing -> warned, token cleared, event logged",
      _m["clear_token"].called and _event8(_m, "invalidated", "enc_key_missing_wcm") == {}
      and any("auto-generating" in x for x in _rec.msgs("warning"))
      and any("Saved token cleared" in x for x in _rec.msgs("warning")))

_STORE_WARN = "Manually entered enc_key could not be stored"
for _store, _expect_warn in ((True, False), (False, True)):
    _G, _created = _make_garmin()
    _rec = _Rec8()
    with patch.object(_api7, "log", _rec):
        _res, _err, _m = _login(_G, enc_key=None, gen_key=False, store_key=_store,
                                on_key_required=lambda: "typed-key")
    check(f"login: typed key, storing {'works' if _store else 'fails'} -> warning only on failure",
          any(_STORE_WARN in x for x in _rec.msgs("warning")) is _expect_warn)
_G, _created = _make_garmin()
_res, _err, _m = _login(_G, enc_key=None, gen_key=False, on_key_required=lambda: "")
check("login: an empty typed key is not stored", not _m["store_enc_key"].called)

# -- token folder, token save ---------------------------------------------------------------------------------------
_deep = _TMPDIR / "api4l2" / "one" / "two" / "tokendir"
shutil.rmtree(_TMPDIR / "api4l2", ignore_errors=True)
_G, _created = _make_garmin()
_res, _err, _m = _login(_G, token_dir=_deep)
check("login: SSO creates the token folder including missing parent folders",
      _res is not None and _deep.is_dir())
shutil.rmtree(_TMPDIR / "api4l2", ignore_errors=True)

for _saved in (True, False):
    _G, _created = _make_garmin()
    _rec = _Rec8()
    with patch.object(_api7, "log", _rec):
        _res, _err, _m = _login(_G, save_token=_saved)
    check(f"login: token save {'works' if _saved else 'fails'} -> warning only on failure, success is logged",
          any("token could not be saved" in x for x in _rec.msgs("warning")) is (not _saved)
          and any("Login successful (SSO)" in x for x in _rec.msgs("info")))

# -- api_call: label or method name in the log lines -------------------------------------------------------
_fake_gc8 = _types7.ModuleType("garminconnect")
_fake_gc8.GarminConnectTooManyRequestsError = _FakeTooMany
for _label, _shown in (("lab", "lab"), ("", "get_x")):
    _rec = _Rec8()
    with patch("garmin_api.time.sleep"), patch.dict(sys.modules, {"garminconnect": _fake_gc8}), \
            patch.object(_api7, "log", _rec):
        _api7.api_call(_Client(get_x=lambda *a: {"v": 1}), "get_x", label=_label)
        _api7.api_call(_Client(get_x=_raises(RuntimeError("boom"))), "get_x", label=_label)
    check(f"api_call: label {_label!r} -> the log lines name {_shown!r}",
          _rec.msgs("debug") == [f"    Fetching {_shown} ...", f"    Fetching {_shown} ..."]
          and _rec.msgs("warning") == [f"    ✗ {_shown}: boom"])

# -- fetch_raw: the stop check inside the loop, the pause after it ---------------------------------------
_stops = iter([False, True])
_calls8 = []


def _fake_stopped8():
    return next(_stops, False)


with patch("garmin_api._is_stopped", _fake_stopped8), \
        patch("garmin_api.api_call", side_effect=lambda *a, **k: _calls8.append(a[1]) or (None, True)), \
        patch("garmin_api.time.sleep"):
    _api7.fetch_raw(MagicMock(), "2024-05-01")
check("fetch_raw: a stop request in the middle of the loop ends it (no further endpoint is asked)",
      _calls8 == ["get_sleep_data"])

_uni8, _sl8 = [], []
with patch("garmin_api.api_call", return_value=(None, True)), \
        patch("garmin_api.random.uniform", side_effect=lambda a, b: _uni8.append((a, b)) or 12.5), \
        patch("garmin_api.time.sleep", side_effect=lambda s: _sl8.append(s)):
    _api7.fetch_raw(MagicMock(), "2024-05-01")
check("fetch_raw: after the loop one pause of random.uniform(10, 20) seconds",
      _uni8 == [(10, 20)] and _sl8 == [12.5])

# -- get_devices: log lines -------------------------------------------------------------------------------------------
_cl = MagicMock()
_cl.get_devices.return_value = [
    {"productDisplayName": "Fenix 7", "deviceId": 1, "registeredDate": "2022-05-01T10:00:00",
     "lastUsed": "2024-05-01"},
    {"deviceTypeName": "Edge", "unitId": 2},
]
_rec = _Rec8()
with patch.object(_api7, "log", _rec):
    _api7.get_devices(_cl)
check("get_devices: logs the count and one line per device (name, first use or '?', last use)",
      _rec.msgs("info") == [
          "  Registered devices (2):",
          "    " + "Fenix 7".ljust(30) + "  first: " + "2022-05-01".ljust(10) + "  last: 2024-05-01",
          "    " + "Edge".ljust(30) + "  first: " + "?".ljust(10) + "  last: unknown"]
      and _rec.msgs("warning") == [])

# ══════════════════════════════════════════════════════════════════════════════
#  4m. garmin_api — a token pair the library renews is saved (v1.7.8.3, issue #25).
#      garminconnect renews the DI pair (access + refresh token) at login, before a request and on
#      a 401, and Garmin makes the old refresh token invalid: the new pair has to reach the file.
# ══════════════════════════════════════════════════════════════════════════════
section("4m. garmin_api — a token pair the library renews is saved")


def _pair_of(token_json):
    _d = json.loads(token_json)
    return _d["di_token"], _d["di_refresh_token"]


def _saves(mocks):
    return [x[1] for x in mocks["_order"] if isinstance(x, tuple) and x[0] == "save"]


def _pos(mocks, item):
    return mocks["_order"].index(item)


def _call_after_renewal(created, n, method="get_x", *args):
    """The fake library renews the pair (generation n), then api_call() makes a call."""
    created[0].client.renew(n)
    return _call_plain(created, method, *args)


def _call_plain(created, method="get_x", *args):
    """api_call() on the fake client, the pause patched away."""
    with patch("garmin_api.time.sleep"):
        return _api7.api_call(created[0], method, *args)


# -- Path 1: the renewal happens inside login() or inside the probe call -------------------------------
_G, _created = _make_garmin()
_res, _err, _m = _login(_G, saved_token=True)
check("login: the library did not renew the token -> nothing is saved", _res is not None and _saves(_m) == [])

_G, _created = _make_garmin(rotate_on_login=True)
_res, _err, _m = _login(_G, saved_token=True)
check("login: the library renewed the pair inside login() -> it is saved once, before the 'valid' event",
      _res is not None and [_pair_of(s) for s in _saves(_m)] == [("a2", "r2")]
      and _pos(_m, ("save", _saves(_m)[0])) < _pos(_m, ("event", "valid", "token_reused")))

_G, _created = _make_garmin(rotate_on_probe=True)
_res, _err, _m = _login(_G, saved_token=True)
check("login: the pair renewed by the probe call is saved too, before the 'valid' event",
      [_pair_of(s) for s in _saves(_m)] == [("a3", "r3")]
      and _pos(_m, ("save", _saves(_m)[0])) < _pos(_m, ("event", "valid", "token_reused")))

_G, _created = _make_garmin(rotate_on_login=True, rotate_on_probe=True)
_res, _err, _m = _login(_G, saved_token=True)
check("login: a renewal in login() and another in the probe call -> both pairs are saved, in that order",
      [_pair_of(s) for s in _saves(_m)] == [("a2", "r2"), ("a3", "r3")])

# -- the renewal happened, then the login failed: the pair is still saved where the token is kept ---------------
_G, _created = _make_garmin(login_error=_FakeTooMany("429 slow down"), rotate_on_login=True)
_res, _err, _m = _login(_G, saved_token=True)
check("login: rate limit right after a renewal -> the renewed pair is saved (before the 'blocked' event) and the error is raised",
      _err is not None and [_pair_of(s) for s in _saves(_m)] == [("a2", "r2")]
      and _pos(_m, ("save", _saves(_m)[0])) < _pos(_m, ("event", "blocked", "rate_limited"))
      and not _m["clear_token"].called)
_G, _created = _make_garmin(summary_error=_FakeTooMany("429 slow down"), rotate_on_probe=True)
_res, _err, _m = _login(_G, saved_token=True)
check("login: rate limit on the probe call after a renewal -> the renewed pair is saved as well",
      _err is not None and [_pair_of(s) for s in _saves(_m)] == [("a3", "r3")])
_G, _created = _make_garmin(login_error=RuntimeError("token rejected"), rotate_on_login=True)
_res, _err, _m = _login(_G, saved_token=True, on_token_expired=lambda: False)
check("login: a rejected token is cleared, nothing is saved for it",
      _res is None and _saves(_m) == [] and _m["clear_token"].called)

# -- a failing save never stops the login ---------------------------------------------------------------------------------
_G, _created = _make_garmin(rotate_on_login=True)
_res, _err, _m = _login(_G, saved_token=True, save_json=False)
check("login: the renewed pair cannot be saved -> the login still succeeds and returns the client",
      _res is _created[0] and _err is None
      and _m["log_token_event"].call_args.args == ("valid", "token_reused"))
_reports = [c.kwargs.get("report_failure") for c in _m["save_token_json"].call_args_list]
check("login: a login-only caller checks a failing pair twice and the first failure is already the reported one "
      "(a process that ends after the login must not lose the pair silently)",
      _reports == [True, False])

# -- api_call() saves a renewal that happens during the sync -------------------------------------------------------------
_G, _created = _make_garmin()
_res, _err, _m = _login(_G, saved_token=True, during=lambda: (
    _call_after_renewal(_created, 9, "get_x", "2024-05-01"), _call_after_renewal(_created, 9, "get_x", "2024-05-02")))
check("api_call: a pair renewed during the sync is saved once; the next call with the same pair saves nothing",
      _m["_during"][0] == "ok" and _m["_during"][1][0] == ({"v": "2024-05-01"}, True)
      and [_pair_of(s) for s in _saves(_m)] == [("a9", "r9")])

_G, _created = _make_garmin()
_res, _err, _m = _login(_G, saved_token=True, during=lambda: _call_after_renewal(_created, 9, "get_renewing_then_429"))
check("api_call: a 429 after the library renewed the pair -> (None, False), and the new pair is saved anyway",
      _m["_during"] == ("ok", (None, False)) and [_pair_of(s) for s in _saves(_m)] == [("a8", "r8")])

_G, _created = _make_garmin()
_ev_s = threading.Event()
_ev_s.set()
_api7.set_stop_event(_ev_s)


def _stopped_call():
    _created[0].client.renew(7)
    return _api7.api_call(_created[0], "get_x", "2024-05-01")


_res, _err, _m = _login(_G, saved_token=True, during=_stopped_call)
_api7.set_stop_event(None)
check("api_call: even a call that is not made because of a stop request saves a pair that is waiting",
      _m["_during"] == ("ok", (None, False)) and [_pair_of(s) for s in _saves(_m)] == [("a7", "r7")])

# an exit that is not an Exception (the thread is interrupted) passes through api_call() and still saves the pair:
# this is what the try/finally in api_call() is for (a "save after a normal return" would lose the renewed pair)
_G, _created = _make_garmin()


def _interrupted_call():
    try:
        _call_plain(_created, "get_renewing_then_interrupt")
    except KeyboardInterrupt:
        return "interrupted"
    return "returned"


_res, _err, _m = _login(_G, saved_token=True, during=_interrupted_call)
check("api_call: an interruption (not an Exception) leaves api_call() with the exception and the renewed pair is "
      "saved on the way out",
      _m["_during"] == ("ok", "interrupted") and [_pair_of(s) for s in _saves(_m)] == [("a6", "r6")])

# -- a failing save is tried up to three times per pair, reported at the first failed try ------------------------------------
_G, _created = _make_garmin()
_res, _err, _m = _login(_G, saved_token=True, save_json=False, during=lambda: [
    _call_after_renewal(_created, 9) for _ in range(5)])
_reports = [c.kwargs.get("report_failure") for c in _m["save_token_json"].call_args_list]
check("api_call: a save that keeps failing is tried 3 times (reported only on the first), then given up for this pair",
      _reports == [True, False, False])
_G, _created = _make_garmin()
_res, _err, _m = _login(_G, saved_token=True, save_json=[False, True, True], during=lambda: [
    _call_after_renewal(_created, 9), _call_after_renewal(_created, 9), _call_after_renewal(_created, 9),
    _call_after_renewal(_created, 10)])
_reports = [c.kwargs.get("report_failure") for c in _m["save_token_json"].call_args_list]
check("api_call: a retry that works ends the retries; a later new pair starts again with a fresh count",
      [_pair_of(s) for s in _saves(_m)] == [("a9", "r9"), ("a9", "r9"), ("a10", "r10")] and _reports == [True, False, True])

# -- clients that login() did not set up are left alone -----------------------------------------------------------------------
_rec = _Rec8()
with patch.object(_gs7, "save_token_json") as _sj, patch.object(_api7, "log", _rec), patch("garmin_api.time.sleep"):
    _mm = MagicMock()
    _api7.api_call(_mm, "get_x", "d")
    _api7.api_call(_Client(get_x=lambda d: d), "get_x", "d")
check("api_call: a MagicMock client or a plain object without token state -> no check (the serializer is not even "
      "called), no save, no log line",
      not _sj.called and not _mm.client.dumps.called and _rec.msgs("warning") == [] and _rec.msgs("critical") == [])

# -- one changed token is enough to save (the pair is compared field by field) ------------------------------------------------
_G, _created = _make_garmin()
_res, _err, _m = _login(_G, saved_token=True, during=lambda: (
    _created[0].client.renew_part(access="a20"), _call_plain(_created, "get_x", "d")))
check("api_call: only the access token changed -> the pair is saved", [_pair_of(s) for s in _saves(_m)] == [("a20", "r1")])
_G, _created = _make_garmin()
_res, _err, _m = _login(_G, saved_token=True, during=lambda: (
    _created[0].client.renew_part(refresh="r21"), _call_plain(_created, "get_x", "d")))
check("api_call: only the refresh token changed -> the pair is saved", [_pair_of(s) for s in _saves(_m)] == [("a1", "r21")])

# -- a client without the library's serializer: one loud warning, never an error ---------------------------------------
_G, _created = _make_garmin(inner=False)
_rec = _Rec8()
with patch.object(_api7, "log", _rec):
    _res, _err, _m = _login(_G, saved_token=True, during=lambda: [
        _api7.api_call(_created[0], "get_x", "d") for _ in range(3)])
check("api_call: a client without client.dumps() -> the calls go on, ONE warning for the whole client, nothing saved",
      _res is not None and _err is None and _m["_during"][0] == "ok"
      and len([x for x in _rec.msgs("warning") if x.startswith("  Token check failed")]) == 1
      and _saves(_m) == [])

# -- a token text that is not JSON: the login goes on, the missing watch is announced -----------------------------------------
_G, _created = _make_garmin()
_rec = _Rec8()
with patch.object(_api7, "log", _rec):
    _res, _err, _m = _login(_G, saved_token="{broken", during=lambda: _call_after_renewal(_created, 9))
check("login: a saved token that cannot be read as JSON -> the library gets it as it is, a warning says that a renewal "
      "will not be saved, and nothing is saved",
      _created[0].login_arg == "{broken"
      and any("Token pair of the client unknown" in x for x in _rec.msgs("warning")) and _saves(_m) == [])

# -- an empty token text is no token ----------------------------------------------------------------------------------------
_G, _created = _make_garmin()
_res, _err, _m = _login(_G, saved_token="", on_sso_required=lambda: False)
check("login: read_token_json() returning an empty text is treated like no token (it would make the library read "
      "GARMINTOKENS)", _res is None and _created == [])

# -- no token text in any log line of garmin_api (the fake tokens look like 'a1', 'r2', ...) ---------------------------------------
import re as _re7

_rec = _Rec8()
with patch.object(_api7, "log", _rec):
    _G, _created = _make_garmin(inner=False)
    _login(_G, saved_token=True, during=lambda: _call_plain(_created))
    _G, _created = _make_garmin()
    _login(_G, saved_token="{broken")
    _G, _created = _make_garmin(login_error=_FakeTooMany("429 slow down"), rotate_on_login=True)
    _login(_G, saved_token=True, save_json=False)
    _G, _created = _make_garmin()
    _login(_G, saved_token=True, save_json=False, during=lambda: [_call_after_renewal(_created, 9) for _ in range(4)])
_text7 = " ".join(_rec.msgs())
check("garmin_api: the warnings of the token handling (no serializer, unreadable token, failed saves, rate limit) name no "
      "token value and no token key",
      len(_rec.msgs("warning")) >= 3 and not _re7.search(r"\b[ar][0-9]{1,2}\b", _text7)
      and "di_token" not in _text7 and "di_refresh_token" not in _text7)

# -- Path 3 (SSO): the pair of the new login is watched once it is saved ---------------------------------------------------------
_G, _created = _make_garmin()
_res, _err, _m = _login(_G, during=lambda: _call_after_renewal(_created, 9))
check("login (SSO): after save_token() worked, a pair renewed later in the session is saved too",
      _m["save_token"].called and [_pair_of(s) for s in _saves(_m)] == [("a9", "r9")])
_G, _created = _make_garmin()
_res, _err, _m = _login(_G, save_token=False, during=lambda: _call_after_renewal(_created, 9))
check("login (SSO): when save_token() failed nothing is watched (the warning says the next run needs a login)",
      _res is not None and _saves(_m) == [])

# -- v1.7.8.4: one INFO line after a login says that the watch runs ---------------------------------------------------------------
_WATCH_UNCHANGED = "  Token watch active — pair unchanged since login"
_WATCH_RENEWED = "  Token watch active — pair renewed and saved at login"
_LOGIN_OK = "  ✓ Login via saved token"


def _watch_lines(rec):
    return [x for x in rec.msgs("info") if x.startswith("  Token watch active")]


def _login_logged(garmin_cls, **kw):
    """login() against the fake library with garmin_api.log recorded: (result, error, mocks, recorder)."""
    _r = _Rec8()
    with patch.object(_api7, "log", _r):
        _a, _b, _c = _login(garmin_cls, **kw)
    return _a, _b, _c, _r


_G, _created = _make_garmin()
_res, _err, _m, _rec = _login_logged(_G, saved_token=True)
check("login: a saved token whose pair did not change -> ONE info line says the watch runs and the pair is unchanged, "
      "right after 'Login via saved token'",
      _res is not None and _watch_lines(_rec) == [_WATCH_UNCHANGED]
      and _rec.msgs("info").index(_WATCH_UNCHANGED) == _rec.msgs("info").index(_LOGIN_OK) + 1)

for _what, _kw in (("in login()", {"rotate_on_login": True}), ("in the probe call", {"rotate_on_probe": True}),
                   ("in login() and in the probe call", {"rotate_on_login": True, "rotate_on_probe": True})):
    _G, _created = _make_garmin(**_kw)
    _res, _err, _m, _rec = _login_logged(_G, saved_token=True)
    check(f"login: the library renewed the pair {_what} and it was saved -> the info line says renewed and saved, not unchanged",
          _res is not None and _watch_lines(_rec) == [_WATCH_RENEWED])

_G, _created = _make_garmin(rotate_on_login=True)
_res, _err, _m, _rec = _login_logged(_G, saved_token=True, save_json=[False, True])
check("login: the first save of a renewed pair failed, the second check saved it -> renewed and saved",
      _res is not None and _watch_lines(_rec) == [_WATCH_RENEWED])
_G, _created = _make_garmin(rotate_on_login=True)
_res, _err, _m, _rec = _login_logged(_G, saved_token=True, save_json=False)
check("login: a renewed pair that could not be saved -> no 'watch active / unchanged' line (that would be untrue), the login goes on",
      _res is not None and _watch_lines(_rec) == [])

_G, _created = _make_garmin(inner=False)
_res, _err, _m, _rec = _login_logged(_G, saved_token=True)
check("login: a client whose pair cannot be checked (no serializer) -> no info line, the check warning stands alone",
      _res is not None and _watch_lines(_rec) == [] and any(x.startswith("  Token check failed") for x in _rec.msgs("warning")))
_G, _created = _make_garmin()
_res, _err, _m, _rec = _login_logged(_G, saved_token="{broken")
check("login: a saved token that is not JSON (no watch) -> no info line",
      _res is not None and _watch_lines(_rec) == []
      and any("Token pair of the client unknown" in x for x in _rec.msgs("warning")))

_G, _created = _make_garmin(summary_error=_FakeTooMany("429 slow down"))
_res, _err, _m, _rec = _login_logged(_G, saved_token=True)
check("login: a probe that fails (rate limit) -> no info line", _err is not None and _watch_lines(_rec) == [])
_G, _created = _make_garmin(summary_error=RuntimeError("token rejected"))
_res, _err, _m, _rec = _login_logged(_G, saved_token=True, on_token_expired=lambda: False)
check("login: a rejected token -> no info line", _res is None and _watch_lines(_rec) == [])

_G, _created = _make_garmin()
_res, _err, _m, _rec = _login_logged(_G)
check("login (SSO): after the new token was saved -> the same info line, the pair is unchanged",
      _res is not None and _watch_lines(_rec) == [_WATCH_UNCHANGED])
_G, _created = _make_garmin()
_res, _err, _m, _rec = _login_logged(_G, save_token=False)
check("login (SSO): when save_token() failed nothing is watched -> no info line",
      _res is not None and _watch_lines(_rec) == [])

# _log_token_watch() on its own: what it reads, when it stays silent
_P0, _P1 = ("a1", "r1", "cid"), ("a9", "r9", "cid")
_full = {"start": _P0, "saved": _P0, "pending": None, "tries": 0, "given_up": None, "error_logged": False}


def _watch_for(state):
    _c = _Client()
    if state is not None:
        setattr(_c, _api7._TOKEN_STATE, state)
    _r = _Rec8()
    with patch.object(_api7, "log", _r):
        _api7._log_token_watch(_c)
    return _watch_lines(_r)


check("_log_token_watch: pair equals the start pair -> 'unchanged'", _watch_for(dict(_full)) == [_WATCH_UNCHANGED])
check("_log_token_watch: saved pair differs from the start pair -> 'renewed and saved'",
      _watch_for({**_full, "saved": _P1}) == [_WATCH_RENEWED])
check("_log_token_watch: a pair that waits to be saved -> silent", _watch_for({**_full, "pending": _P1}) == [])
check("_log_token_watch: a pair that was given up -> silent", _watch_for({**_full, "given_up": _P1}) == [])
check("_log_token_watch: a failed check was logged -> silent", _watch_for({**_full, "error_logged": True}) == [])
check("_log_token_watch: a client without watch state and a state that is not a dict -> silent, no error",
      _watch_for(None) == [] and _watch_for("x") == [])
_r = _Rec8()
with patch.object(_api7, "log", _r):
    _api7._log_token_watch(MagicMock())
check("_log_token_watch: a MagicMock client -> no line", _watch_lines(_r) == [])

# -- canary: the installed garminconnect still offers what this handling relies on ----------------------------------------------
# The library has a minimum version and no upper bound (requirements.txt), so a new release can change it silently; this check runs against the REAL
# package and fails — it never skips — when the package is missing or has changed.
import inspect as _inspect7
try:
    import garminconnect as _real_gc
    _real_inner = _real_gc.Garmin().client
    _canary = {
        "Garmin.login() takes a tokenstore argument (path or JSON string)":
            "tokenstore" in _inspect7.signature(_real_gc.Garmin.login).parameters,
        "the inner client has dumps() and loads()":
            callable(getattr(_real_inner, "dumps", None)) and callable(getattr(_real_inner, "loads", None)),
    }
    _real_inner.loads(_SAVED)
    _canary["dumps() returns the pair that loads() was given"] = (
        _pair_of(_real_inner.dumps()) == ("a1", "r1")
        and json.loads(_real_inner.dumps()).get("di_client_id") == "cid")
    _canary["a client loaded from a JSON string has no token store path (the library writes nothing on a renewal)"] = (
        getattr(_real_inner, "_tokenstore_path", "missing") is None)
    _canary_err = None
except Exception as _e:        # noqa: BLE001 - reported by the check below
    _canary, _canary_err = {}, f"{type(_e).__name__}: {_e}"
check("canary: the real garminconnect can be imported and its client created" + (f" ({_canary_err})" if _canary_err else ""),
      _canary_err is None)
for _what, _ok in _canary.items():
    check(f"canary: {_what}", _ok is True)

# -- the module directory is put in front of sys.path on import (last test: it reloads the module) ------
_sp_saved = list(sys.path)
try:
    sys.path.insert(0, "gla_sentinel_path")
    _il8.reload(_api7)
    _front = sys.path[0]
    _sentinel_at = sys.path.index("gla_sentinel_path")
finally:
    sys.path[:] = _sp_saved
    _api7.set_stop_event(None)
check("garmin_api import: its own folder is inserted at position 0 of sys.path",
      _front == str(Path(_api7.__file__).parent) and _sentinel_at == 1)

summary()
