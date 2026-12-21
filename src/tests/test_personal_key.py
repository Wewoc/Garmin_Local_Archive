#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_personal_key.py — garmin_personal_key (the encrypted Personal API key store, v1.7.9.2, block P1a)

Run from the project folder:
    python tests/test_personal_key.py

Never touches the real Windows Credential Manager or a real key: "keyring" is replaced by an in-memory
fake for every call into the module (and, outside of that, by an object that fails on any use). Every
file goes to a temporary folder (gla_testenv). The key used here is a sentinel string: the tests look
for it in the key file, in every log record of every logger, in error and exception texts, in the ENV
snapshot and in the settings file.

Shared setup and helpers live in gla_testenv.py.
"""

import ast
import contextlib
import fnmatch
import io
import json
import logging
import re
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from gla_testenv import cfg, _TMPDIR, _isolated_log_env  # sets up the environment; must precede garmin_* imports
from support import check, section, summary

_SRC = Path(__file__).parent.parent
sys.path.insert(0, str(_SRC / "app"))   # garmin_app_settings, garmin_app_controller


class _NoRealKeyring:
    """Stands in for keyring outside of the fake: any use means a test reached the real credential manager."""
    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)   # introspection (importlib, warnings, ...) must keep working
        raise AssertionError(f"the real keyring was used ({name}) — a test must go through _fresh()")


sys.modules["keyring"] = _NoRealKeyring()

import garmin_personal_key as pk  # noqa: E402
import garmin_redact  # noqa: E402
import garmin_security  # noqa: E402

SENTINEL = "SENTINEL-pk-9f3a7c1e5b2d4086-DO-NOT-LEAK"
OTHER = "OTHER-pk-0123456789abcdef-SECOND-KEY"
_SERVICE = garmin_security.KEYRING_SERVICE
_PERSONAL = (_SERVICE, "personal_api_enc_key")
_TOKEN = (_SERVICE, garmin_security.KEYRING_ENC_USER)


class _FakeKeyring:
    """An in-memory credential manager that counts its calls and can be told to fail."""
    def __init__(self):
        self.store = {}
        self.calls = []
        self.fail_get = None
        self.fail_set = None
        self.fail_delete = None

    def get_password(self, service, user):
        self.calls.append(("get", service, user))
        if self.fail_get is not None:
            raise self.fail_get
        return self.store.get((service, user))

    def set_password(self, service, user, password):
        self.calls.append(("set", service, user))
        if self.fail_set is not None:
            raise self.fail_set
        self.store[(service, user)] = password

    def delete_password(self, service, user):
        self.calls.append(("delete", service, user))
        if self.fail_delete is not None:
            raise self.fail_delete
        if (service, user) not in self.store:
            raise KeyError("not found")
        del self.store[(service, user)]

    def n(self, op):
        return sum(1 for c in self.calls if c[0] == op)


@contextlib.contextmanager
def _fresh(name):
    """A fresh log folder (cfg.LOG_DIR), a fake keyring and an empty redaction registry."""
    fake = _FakeKeyring()
    garmin_redact.clear_secrets()
    # Only the one entry of sys.modules is swapped (patch.dict would clear and refill all of sys.modules on exit,
    # which breaks modules that were first imported inside the block, such as the compiled parts of cryptography).
    previous = sys.modules["keyring"]
    sys.modules["keyring"] = fake
    try:
        with _isolated_log_env(name):
            yield fake
    finally:
        sys.modules["keyring"] = previous
        garmin_redact.clear_secrets()


class _Capture(logging.Handler):
    """Collects every record of every logger (it sits on the root logger, below no filter of the code under test)."""
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.records = []

    def emit(self, record):
        self.records.append(record)

    def text(self):
        fmt = logging.Formatter("%(name)s %(levelname)s %(message)s")
        return "\n".join(fmt.format(r) + " | " + repr(r.args) + " | " + str(r.msg) for r in self.records)


@contextlib.contextmanager
def _capture_logs():
    """Switches logging on (gla_testenv disables it) and captures all records on the root logger."""
    cap = _Capture()
    root = logging.getLogger()
    old_level, old_disable = root.level, logging.root.manager.disable
    logging.disable(logging.NOTSET)
    root.addHandler(cap)
    root.setLevel(logging.DEBUG)
    try:
        yield cap
    finally:
        root.removeHandler(cap)
        root.setLevel(old_level)
        logging.disable(old_disable)


def _file():
    return cfg.LOG_DIR / "personal_key.enc"


def _raises(fn, exc):
    try:
        fn()
    except exc as e:
        return str(e)
    except Exception:
        return None
    return None


# ══════════════════════════════════════════════════════════════════════════════
#  1. Round trip, the two credential-manager entries, the file
# ══════════════════════════════════════════════════════════════════════════════
section("1. Round trip, WCM entries, file")

check("1 KEYRING_SERVICE is the service name of garmin_security (no further literal)", pk.KEYRING_SERVICE == garmin_security.KEYRING_SERVICE)
check("1 the two WCM users differ: personal_api_enc_key is not token_enc_key",
      pk.KEYRING_PERSONAL_USER == "personal_api_enc_key" and pk.KEYRING_PERSONAL_USER != garmin_security.KEYRING_ENC_USER)

with _fresh("rt") as fk:
    fk.store[_TOKEN] = "T" * 64          # the Garmin token's secret must stay as it is
    check("1 nothing stored yet: get_key_status() == (None, None), has_key() False",
          pk.get_key_status() == (None, None) and pk.has_key() is False and pk.load_key() is None)
    check("1 store_key(key, '2027-03-15') -> True", pk.store_key(SENTINEL, "2027-03-15") is True)
    check("1 the file personal_key.enc is in the log folder", _file().is_file() and _file().parent == cfg.LOG_DIR)
    check("1 get_key_status() == (key, None), load_key() and has_key() agree",
          pk.get_key_status() == (SENTINEL, None) and pk.load_key() == SENTINEL and pk.has_key() is True)
    check("1 the expiry date round-trips as a date", pk.get_expiry() == date(2027, 3, 15))
    check("1 the WCM got exactly one new entry, under the personal user",
          set(fk.store) == {_PERSONAL, _TOKEN} and fk.n("set") == 1)
    _secret = fk.store[_PERSONAL]
    check("1 the AES secret is 64 hex characters (os.urandom(32)) and not the token's secret",
          re.fullmatch(r"[0-9a-f]{64}", _secret) is not None and _secret != fk.store[_TOKEN])
    check("1 the token's WCM entry was neither read nor changed by the key store",
          fk.store[_TOKEN] == "T" * 64 and not any(c[2] == garmin_security.KEYRING_ENC_USER for c in fk.calls))
    _data = _file().read_bytes()
    check("1 the file is salt (16) + nonce (12) + ciphertext: the token's secret does not open it",
          len(_data) > 44 and _raises(lambda: pk._decrypt("T" * 64, _data), Exception) is not None
          and json.loads(pk._decrypt(_secret, _data).decode("utf-8")) == {"key": SENTINEL, "expires": "2027-03-15"})
    check("1 no plaintext in the file: neither the key nor the JSON field names",
          SENTINEL.encode() not in _data and b'"key"' not in _data and b"expires" not in _data)
    _data2 = (pk.store_key(SENTINEL, "2027-03-15"), _file().read_bytes())[1]
    check("1 a second save of the same key gives another file (new salt and nonce)", _data2 != _data and _data2[:16] != _data[:16])
    check("1 the leftover temp file of the atomic write is gone", not list(cfg.LOG_DIR.glob("personal_key.enc.*")))

with _fresh("rt2") as fk:
    check("1 key and expiry given as a date object", pk.store_key("  " + SENTINEL + "\n", date(2027, 1, 31)) is True and pk.get_expiry() == date(2027, 1, 31))
    check("1 the key is stored trimmed", pk.load_key() == SENTINEL)
    check("1 without an expiry date: get_expiry() is None", pk.store_key(SENTINEL) is True and pk.get_expiry() is None and pk.load_key() == SENTINEL)
    check("1 a datetime counts as its date", pk.store_key(SENTINEL, datetime(2027, 5, 6, 23, 59)) is True and pk.get_expiry() == date(2027, 5, 6))

# ══════════════════════════════════════════════════════════════════════════════
#  2. The AES secret is reused, never replaced
# ══════════════════════════════════════════════════════════════════════════════
section("2. AES secret reused, not replaced")

with _fresh("reuse") as fk:
    check("2 first save", pk.store_key(SENTINEL, "2027-03-15") is True)
    _s1 = fk.store[_PERSONAL]
    check("2 second save with another key", pk.store_key(OTHER, "2028-01-01") is True)
    check("2 the secret is the same and was set only once", fk.store[_PERSONAL] == _s1 and fk.n("set") == 1)
    check("2 the file holds the new key and expiry (readable with the unchanged secret)",
          pk.get_key_status() == (OTHER, None) and pk.get_expiry() == date(2028, 1, 1))

with _fresh("reuse2") as fk:
    fk.store[_PERSONAL] = "a" * 64        # a secret that exists already (for example from an earlier install of the file)
    check("2 an existing secret is used: store_key succeeds without setting a new one",
          pk.store_key(SENTINEL) is True and fk.n("set") == 0 and fk.store[_PERSONAL] == "a" * 64)
    check("2 ... and the file is encrypted with exactly that secret",
          json.loads(pk._decrypt("a" * 64, _file().read_bytes()).decode("utf-8"))["key"] == SENTINEL)

# ══════════════════════════════════════════════════════════════════════════════
#  3. Failures give (None, text), the text never holds the key
# ══════════════════════════════════════════════════════════════════════════════
section("3. Failures: (None, text), no key in the text")

_texts = []     # every error text of this section


def _status_fails(fk, label, prepare):
    """store, break the state with prepare(), read: (None, text) and the text has neither key, nor secret, nor the message."""
    secret = fk.store.get(_PERSONAL)
    prepare()
    key, err = pk.get_key_status()
    _texts.append(err)
    ok = (key is None and isinstance(err, str) and bool(err) and SENTINEL not in err
          and (secret is None or secret not in err))
    check(f"3 {label}: (None, text), no key or secret in the text, has_key() False, load_key() None",
          ok and pk.has_key() is False and pk.load_key() is None)
    return err


with _fresh("f1") as fk:
    pk.store_key(SENTINEL, "2027-03-15")
    _status_fails(fk, "the AES secret is missing in the WCM", lambda: fk.store.pop(_PERSONAL))

with _fresh("f2") as fk:
    pk.store_key(SENTINEL, "2027-03-15")
    _status_fails(fk, "a wrong AES secret", lambda: fk.store.__setitem__(_PERSONAL, "b" * 64))

with _fresh("f3") as fk:
    pk.store_key(SENTINEL, "2027-03-15")
    _err = _status_fails(fk, "the WCM cannot be read (its message quotes the key)",
                         lambda: setattr(fk, "fail_get", RuntimeError(f"backend broke on {SENTINEL}")))
    check("3 ... the text names the exception type only, not its message", "RuntimeError" in _err and "backend broke" not in _err)

with _fresh("f4") as fk:
    pk.store_key(SENTINEL, "2027-03-15")


    def _flip():
        data = bytearray(_file().read_bytes())
        data[-1] ^= 0x01
        _file().write_bytes(bytes(data))
    _status_fails(fk, "a manipulated file (last byte flipped)", _flip)

with _fresh("f5") as fk:
    pk.store_key(SENTINEL, "2027-03-15")
    _status_fails(fk, "a manipulated file (a byte in the middle)",
                  lambda: _file().write_bytes(bytes(b ^ 0x10 if i == 30 else b for i, b in enumerate(_file().read_bytes()))))

with _fresh("f6") as fk:
    pk.store_key(SENTINEL, "2027-03-15")
    _status_fails(fk, "a truncated file", lambda: _file().write_bytes(_file().read_bytes()[:20]))

with _fresh("f7") as fk:
    pk.store_key(SENTINEL, "2027-03-15")
    _status_fails(fk, "an empty file", lambda: _file().write_bytes(b""))

with _fresh("f8") as fk:
    pk.store_key(SENTINEL, "2027-03-15")


    def _dir_instead():
        _file().unlink()
        _file().mkdir()
    _status_fails(fk, "the file cannot be read (a folder in its place)", _dir_instead)


def _craft(fk, plaintext: bytes):
    """Replaces the file by a validly encrypted payload (with the secret that is in the WCM)."""
    _file().write_bytes(pk._encrypt(fk.store[_PERSONAL], plaintext))


for _label, _payload in [
    ("broken JSON", b"{not json at all " + SENTINEL.encode()),
    ("JSON without a key", b'{"expires": null}'),
    ("a key that is not text", b'{"key": 5, "expires": null}'),
    ("an empty key", b'{"key": "", "expires": null}'),
    ("an expiry in the wrong format", b'{"key": "abcdefghij", "expires": "2027-13-40"}'),
    ("an expiry of the wrong type", b'{"key": "abcdefghij", "expires": 20270101}'),
    ("JSON that is not an object", b'["abcdefghij"]'),
    ("bytes that are not UTF-8", b"\xff\xfe\xfa"),
]:
    with _fresh("fj") as fk:
        pk.store_key(SENTINEL)
        _status_fails(fk, f"valid encryption, content: {_label}", lambda: _craft(fk, _payload))

# exception types whose messages quote the key must not reach the text, whichever step fails
with _fresh("f9") as fk:
    pk.store_key(SENTINEL, "2027-03-15")
    for _label, _target, _args in [
        ("the decryption", "_decrypt", {"side_effect": RuntimeError(f"decrypt says {SENTINEL}")}),
        ("the file read", "_key_file", {"side_effect": OSError(f"cannot open {SENTINEL}")}),
    ]:
        with patch.object(pk, _target, **_args):
            _k, _e = pk.get_key_status()
        _texts.append(_e)
        check(f"3 an exception that quotes the key in {_label}: (None, text), the text names the type and not the message",
              _k is None and isinstance(_e, str) and SENTINEL not in _e and "says" not in _e and "cannot open" not in _e
              and ("RuntimeError" in _e or "OSError" in _e))
    with patch.object(pk.json, "loads", side_effect=ValueError(f"bad json near {SENTINEL}")):
        _k, _e = pk.get_key_status()
    _texts.append(_e)
    check("3 an exception that quotes the key in the JSON parse: (None, text) without the message",
          _k is None and isinstance(_e, str) and SENTINEL not in _e and "bad json" not in _e and "ValueError" in _e)

check("3 there are many different failure texts and none is empty", len(_texts) >= 15 and all(isinstance(t, str) and t for t in _texts))
check("3 the sentinel is in none of the error texts", not any(SENTINEL in t for t in _texts))

# ══════════════════════════════════════════════════════════════════════════════
#  4. store_key failures: rollback, empty key, wrong expiry
# ══════════════════════════════════════════════════════════════════════════════
section("4. store_key: rollback, empty key, wrong expiry")

with _fresh("rb") as fk:
    fk.fail_set = RuntimeError(f"cannot write {SENTINEL}")
    check("4 the WCM refuses the new secret: store_key -> False", pk.store_key(SENTINEL, "2027-03-15") is False)
    check("4 ... and the file just written is removed again (no file, no temp file, nothing in the WCM)",
          not _file().exists() and not list(cfg.LOG_DIR.glob("personal_key*")) and fk.store == {})
    check("4 ... nothing is registered for redaction after a failed save", garmin_redact.redact(SENTINEL) == SENTINEL)

with _fresh("rb2") as fk:
    pk.store_key(SENTINEL, "2027-03-15")
    _before = _file().read_bytes()
    fk.fail_get = RuntimeError("wcm down")
    check("4 the WCM cannot be read when storing: False, the stored file stays as it was",
          pk.store_key(OTHER) is False and _file().read_bytes() == _before)
    fk.fail_get = None
    check("4 ... and the old key is still readable afterwards", pk.load_key() == SENTINEL)

with _fresh("rb3") as fk:
    with patch.object(pk.aio, "write_atomic", side_effect=OSError(f"disk full {SENTINEL}")):
        check("4 the write fails: store_key -> False, and no AES secret was created for nothing",
              pk.store_key(SENTINEL) is False and fk.store == {} and not _file().exists())

with _fresh("rb4") as fk:
    check("4 an empty key is refused (False)", pk.store_key("") is False and pk.store_key("   \n\t") is False and pk.store_key(None) is False)
    check("4 ... nothing was written", not _file().exists() and fk.store == {} and fk.n("set") == 0)
    check("4 a key that is refused does not replace a stored one",
          pk.store_key(SENTINEL) is True and pk.store_key("") is False and pk.load_key() == SENTINEL)

_bad_expiries = ["2027/01/01", "20270101", "2027-W01-1", "2027-1-5", "2027-02-30", "", " 2027-01-01", 20270101, 5.5, ["2027-01-01"], True]
with _fresh("exp") as fk:
    _msgs = []
    _all_value_errors = True
    for _bad in _bad_expiries:
        _m = _raises(lambda: pk.store_key(SENTINEL, _bad), ValueError)
        _msgs.append(_m)
        _all_value_errors = _all_value_errors and _m is not None
    check("4 a wrong expiry format is a ValueError (11 different wrong values)", _all_value_errors)
    check("4 ... with one fixed text that does not quote the value", len(set(_msgs)) == 1 and SENTINEL not in _msgs[0] and "2027" not in _msgs[0])
    check("4 ... and nothing was written", not _file().exists() and fk.store == {})

# ══════════════════════════════════════════════════════════════════════════════
#  5. Expiry and the warning one week ahead
# ══════════════════════════════════════════════════════════════════════════════
section("5. Expiry and warning")

with _fresh("ex") as fk:
    check("5 no key: days_until_expiry None, expiry_warning False, get_expiry None",
          pk.days_until_expiry() is None and pk.expiry_warning() is False and pk.get_expiry() is None)
    pk.store_key(SENTINEL)
    check("5 a key without a date: days None, warning False", pk.days_until_expiry() is None and pk.expiry_warning() is False)
    pk.store_key(SENTINEL, "2027-06-10")
    _d = date(2027, 6, 10)
    check("5 8 days before: 8 days, no warning", pk.days_until_expiry(_d - timedelta(days=8)) == 8 and pk.expiry_warning(_d - timedelta(days=8)) is False)
    check("5 7 days before: 7 days, warning", pk.days_until_expiry(_d - timedelta(days=7)) == 7 and pk.expiry_warning(_d - timedelta(days=7)) is True)
    check("5 the day itself: 0 days, warning", pk.days_until_expiry(_d) == 0 and pk.expiry_warning(_d) is True)
    check("5 a day after: -1, warning (expired)", pk.days_until_expiry(_d + timedelta(days=1)) == -1 and pk.expiry_warning(_d + timedelta(days=1)) is True)
    check("5 long expired: still a warning", pk.expiry_warning(_d + timedelta(days=900)) is True and pk.expiry_warning(_d - timedelta(days=400)) is False)
    pk.store_key(SENTINEL, date.today() + timedelta(days=7))
    check("5 without a date argument it counts from today (7 days: warning)", pk.days_until_expiry() == 7 and pk.expiry_warning() is True)
    pk.store_key(SENTINEL, date.today() + timedelta(days=8))
    check("5 ... 8 days: no warning", pk.days_until_expiry() == 8 and pk.expiry_warning() is False)
    _file().write_bytes(b"garbage")
    check("5 a key that cannot be read has no expiry and no warning", pk.get_expiry() is None and pk.days_until_expiry() is None and pk.expiry_warning() is False)

# ══════════════════════════════════════════════════════════════════════════════
#  6. clear_key
# ══════════════════════════════════════════════════════════════════════════════
section("6. clear_key")

with _fresh("clr") as fk:
    check("6 nothing stored: clear_key() is True (not there counts as success) and deletes nothing", pk.clear_key() is True and fk.n("delete") == 0)
    pk.store_key(SENTINEL, "2027-03-15")
    fk.store[_TOKEN] = "T" * 64
    check("6 clear_key() -> True", pk.clear_key() is True)
    check("6 the file and the personal WCM entry are gone, the token's entry stays",
          not _file().exists() and _PERSONAL not in fk.store and fk.store.get(_TOKEN) == "T" * 64)
    check("6 afterwards: (None, None) and no expiry", pk.get_key_status() == (None, None) and pk.get_expiry() is None)
    check("6 a second clear_key() is still True", pk.clear_key() is True)

with _fresh("clr_ok_log") as fk:
    pk.store_key(SENTINEL)
    _aes_for_log = fk.store[_PERSONAL]
    with _capture_logs() as cap_ok:
        ok_result = pk.clear_key()
    check("6 a successful clear_key logs nothing that holds the key or the AES secret (the secret now lives for the whole call)",
          ok_result is True and len(cap_ok.records) >= 1 and SENTINEL not in cap_ok.text() and _aes_for_log not in cap_ok.text())

with _fresh("clr2") as fk:
    pk.store_key(SENTINEL)
    fk.fail_delete = RuntimeError(f"delete failed {SENTINEL}")
    check("6 the WCM delete fails: False (the file is removed anyway)", pk.clear_key() is False and not _file().exists())

with _fresh("clr3") as fk:
    pk.store_key(SENTINEL)
    file_before = _file().read_bytes()
    fk.fail_get = RuntimeError(f"wcm down {SENTINEL}")
    deletes_before = fk.n("delete")
    with _capture_logs() as cap_rd:
        read_failed_result = pk.clear_key()
    check("6 the WCM cannot be read: False", read_failed_result is False)
    check("6 ... with one error line of this module that says what failed, and neither the key nor the exception text in any record",
          sum("AES key could not be removed" in r.getMessage() and r.levelname == "ERROR" and r.name == "garmin_personal_key"
              for r in cap_rd.records) == 1 and SENTINEL not in cap_rd.text())
    check("6 ... and nothing was removed: the key file is still there, byte for byte, and no delete call reached the Credential Manager",
          _file().exists() and _file().read_bytes() == file_before and fk.n("delete") == deletes_before)
    fk.fail_get = None
    check("6 ... and once the Credential Manager can be read again the key still works (the half state never happened)",
          pk.key_info()[1] is None and pk.clear_key() is True and not _file().exists() and _PERSONAL not in fk.store)

with _fresh("clr3b") as fk:
    pk.store_key(SENTINEL)
    fk.store.pop(_PERSONAL, None)
    check("6 the AES secret is not there (no error): the file is removed as before and the result is True",
          pk.clear_key() is True and not _file().exists())

with _fresh("clr4") as fk:
    pk.store_key(SENTINEL)
    with patch("pathlib.Path.unlink", side_effect=OSError(f"locked {SENTINEL}")):
        check("6 the file cannot be removed: False", pk.clear_key() is False)

# ══════════════════════════════════════════════════════════════════════════════
#  7. The key is registered for redaction
# ══════════════════════════════════════════════════════════════════════════════
section("7. Registration with garmin_redact")

with _fresh("reg") as fk:
    check("7 before anything is stored the key is not masked", garmin_redact.redact(f"k={SENTINEL}") == f"k={SENTINEL}")
    pk.store_key(SENTINEL)
    check("7 store_key registers the key: it becomes [PERSONAL_API_KEY]", garmin_redact.redact(f"k={SENTINEL}") == "k=[PERSONAL_API_KEY]")
    garmin_redact.clear_secrets()
    check("7 (registry cleared)", garmin_redact.redact(f"k={SENTINEL}") == f"k={SENTINEL}")
    pk.load_key()
    check("7 a successful read registers it again", garmin_redact.redact(f"k={SENTINEL}") == "k=[PERSONAL_API_KEY]")
    garmin_redact.clear_secrets()
    fk.store[_PERSONAL] = "c" * 64
    pk.get_key_status()
    check("7 a failed read registers nothing", garmin_redact.redact(f"k={SENTINEL}") == f"k={SENTINEL}")
    garmin_redact.clear_secrets()
    pk.store_key("short")
    check("7 a key shorter than 8 characters is stored, but cannot be masked (the registry refuses it)",
          pk.load_key() == "short" and garmin_redact.redact("a short key") == "a short key")

# ══════════════════════════════════════════════════════════════════════════════
#  8. The key appears nowhere: file, log records of all loggers, texts, snapshot, settings
# ══════════════════════════════════════════════════════════════════════════════
section("8. The key appears nowhere")

_collected = []        # error texts and exception texts of the scenario below
with _fresh("leak") as fk, _capture_logs() as cap:
    pk.store_key(SENTINEL, "2027-03-15")
    _aes_secret = fk.store[_PERSONAL]
    pk.load_key()
    pk.has_key()
    pk.get_expiry()
    pk.expiry_warning()
    logging.getLogger("some.other.logger").info("a line of another logger while the key is registered")
    _file_bytes = _file().read_bytes()
    # failure paths whose exception messages quote the key
    fk.fail_get = RuntimeError(f"wcm said {SENTINEL}")
    _collected.append(pk.get_key_status()[1])
    pk.load_key()
    pk.store_key(OTHER)
    pk.clear_key()
    fk.fail_get = None
    _flipped = bytearray(_file_bytes)
    _flipped[-1] ^= 1
    _file().write_bytes(bytes(_flipped))
    _collected.append(pk.get_key_status()[1])
    pk.load_key()
    _file().write_bytes(_file_bytes)
    fk.store.pop(_PERSONAL)
    _collected.append(pk.get_key_status()[1])
    pk.load_key()
    fk.store[_PERSONAL] = _aes_secret
    with patch.object(pk.aio, "write_atomic", side_effect=OSError(f"disk {SENTINEL}")):
        pk.store_key(SENTINEL)
    fk.fail_set = RuntimeError(f"set {SENTINEL}")
    fk.store.pop(_PERSONAL)
    pk.store_key(SENTINEL)
    fk.fail_set = None
    fk.fail_delete = RuntimeError(f"del {SENTINEL}")
    pk.store_key(SENTINEL)
    pk.clear_key()
    fk.fail_delete = None
    pk.store_key("")
    _collected.append(_raises(lambda: pk.store_key(SENTINEL, "tomorrow"), ValueError))
    pk.store_key("short")                     # the warning line about a key that cannot be masked

_log_text = cap.text()
check("8 the scenario produced log records (info, warning and error, from this module and from another logger)",
      len(cap.records) >= 12 and {"INFO", "ERROR"} <= {r.levelname for r in cap.records}
      and any(r.name == "some.other.logger" for r in cap.records) and any(r.name == "garmin_personal_key" for r in cap.records))
check("8 the sentinel is in no log record of any logger (message, arguments, traceback), captured on the root logger",
      SENTINEL not in _log_text and SENTINEL not in repr([r.__dict__ for r in cap.records]))
check("8 the AES secret is in no log record either", _aes_secret not in _log_text)
check("8 the personal_key.enc written by the module holds no plaintext key", SENTINEL.encode() not in _file_bytes)
check("8 error and exception texts of the scenario do not hold the key",
      len(_collected) == 4 and all(isinstance(t, str) and SENTINEL not in t for t in _collected))
check("8 no record carries a traceback of the module (the code logs no exc_info)", not any(r.exc_info for r in cap.records if r.name == "garmin_personal_key"))

# the RedactFilter as the second line of defence, with the real registered key
with _fresh("filt"):
    pk.store_key(SENTINEL)
    _filter = garmin_redact.RedactFilter()
    _rec = logging.LogRecord("t", logging.INFO, __file__, 1, f"msg with {SENTINEL}", None, None)
    _filter.filter(_rec)
    check("8 RedactFilter: the key in the message becomes [PERSONAL_API_KEY]", _rec.msg == "msg with [PERSONAL_API_KEY]")
    _rec = logging.LogRecord("t", logging.INFO, __file__, 1, "a %s b %s", (SENTINEL, 7), None)
    _filter.filter(_rec)
    check("8 RedactFilter: the key in a tuple of arguments", _rec.args == ("[PERSONAL_API_KEY]", 7))
    _rec = logging.LogRecord("t", logging.INFO, __file__, 1, "%(k)s", ({"k": SENTINEL},), None)
    _filter.filter(_rec)
    check("8 RedactFilter: the key in a dict argument", _rec.args == {"k": "[PERSONAL_API_KEY]"})
    try:
        raise ValueError(f"upstream refused {SENTINEL}")
    except ValueError:
        _rec = logging.LogRecord("t", logging.ERROR, __file__, 1, "failed: %s", (SENTINEL,), sys.exc_info())
    _filter.filter(_rec)
    _formatted = logging.Formatter("%(message)s").format(_rec)
    check("8 RedactFilter: the key in a traceback (exc_info) is redacted, the traceback stays visible",
          SENTINEL not in _formatted and "[PERSONAL_API_KEY]" in _formatted and "Traceback" in _formatted and "ValueError" in _formatted)

# the ENV snapshot of the GUI
import garmin_app_controller as _controller  # noqa: E402

_env = {"GARMIN_SOME_NEW_NAME": SENTINEL, "GARMIN_PERSONAL_API_KEY": SENTINEL, "GARMIN_PASSWORD": SENTINEL,
        "GARMIN_OUTPUT_DIR": "x", "OTHER_NAME": SENTINEL}
_snap = _controller.snapshot_env(_env)
check("8 the ENV snapshot of a process with the key in a variable does not show it (positive list)",
      _snap == {"GARMIN_OUTPUT_DIR": "x"} and SENTINEL not in repr(_snap))

# the settings file
import garmin_app_settings as _settings  # noqa: E402

with _fresh("settings"):
    pk.store_key(SENTINEL, "2027-03-15")
    _settings_file = _TMPDIR / "personal_key_settings_test.json"
    with patch.object(_settings, "SETTINGS_FILE", _settings_file):
        _s = dict(_settings.DEFAULT_SETTINGS)
        _s["email"] = "tester@example.org"
        _s["password"] = "pw-not-written"
        _settings.save_settings(_s)
    _settings_text = _settings_file.read_text(encoding="utf-8")
    check("8 save_settings after storing the key: the settings file does not hold the key", SENTINEL not in _settings_text and "pw-not-written" not in _settings_text)
    check("8 the settings file is still the settings (email kept)", json.loads(_settings_text)["email"] == "tester@example.org")

# ══════════════════════════════════════════════════════════════════════════════
#  9. Import guard: garmin_config, garmin_redact and keyring only inside the functions
# ══════════════════════════════════════════════════════════════════════════════
section("9. Module-level imports")

_mod_path = _SRC / "garmin" / "garmin_personal_key.py"
_tree = ast.parse(_mod_path.read_text(encoding="utf-8"))


def _module_level_imports(tree):
    """Top-level names of every import that runs when the module is imported (function bodies are not part of it)."""
    names = []

    def walk(stmts):
        for node in stmts:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if isinstance(node, ast.Import):
                names.extend(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names.append(node.module.split(".")[0])
            for field in ("body", "orelse", "finalbody", "handlers"):
                sub = getattr(node, field, None)
                if isinstance(sub, list):
                    walk(sub)
    walk(tree.body)
    return names


_top = _module_level_imports(_tree)
_all_imports = {a.name.split(".")[0] for n in ast.walk(_tree) if isinstance(n, ast.Import) for a in n.names}
check("9 no module-level import of garmin_config, garmin_redact or keyring", not ({"garmin_config", "garmin_redact", "keyring"} & set(_top)))
check("9 all three ARE imported inside the functions (the guard is not vacuous)", {"keyring"} <= _all_imports
      and any(isinstance(n, ast.Import) and any(a.name in ("garmin_config", "garmin_redact") for a in n.names) for n in ast.walk(_tree)))
check("9 module level: the standard library, atomic_io and garmin_security only",
      set(_top) <= {"json", "logging", "os", "re", "datetime", "atomic_io", "garmin_security"} and {"atomic_io", "garmin_security"} <= set(_top))
_probe = subprocess.run(
    [sys.executable, "-I", "-c",
     "import sys; sys.path.insert(0, sys.argv[1]); import garmin_personal_key; "
     "print([m for m in ('garmin_config', 'garmin_redact', 'keyring') if m in sys.modules])",
     str(_SRC / "garmin")],
    capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(_TMPDIR))
check("9 a script that starts in garmin/ imports the module and none of the three is loaded by that",
      _probe.returncode == 0 and _probe.stdout.strip() == "[]")

# ══════════════════════════════════════════════════════════════════════════════
#  10. Not in mirror, backups or the metadata map
# ══════════════════════════════════════════════════════════════════════════════
section("10. Mirror, backups, metadata map")

import garmin_backup  # noqa: E402
import garmin_backup_bulk  # noqa: E402
import garmin_backup_source  # noqa: E402
import garmin_container as _gc  # noqa: E402

check("10 garmin_container._classify_file: garmin_data/log/personal_key.enc is not packed",
      _gc._classify_file(("garmin_data", "log", "personal_key.enc")) is None)
check("10 ... while quality_log.json in the same folder is (the classification is not vacuous)",
      _gc._classify_file(("garmin_data", "log", "quality_log.json")) == "quality_log")

_mirror_src = _TMPDIR / "pk_mirror_src"
(_mirror_src / "garmin_data" / "log").mkdir(parents=True, exist_ok=True)
(_mirror_src / "garmin_data" / "log" / "quality_log.json").write_text("{}", encoding="utf-8")
(_mirror_src / "garmin_data" / "log" / "personal_key.enc").write_bytes(b"x" * 64)
_sections = _gc._collect_sections(_mirror_src)
_packed = [name for sec in _sections.values() if isinstance(sec, dict) for name in sec]
check("10 _collect_sections over a folder holding the key file packs quality_log.json and not personal_key.enc",
      any(n.endswith("quality_log.json") for n in _packed) and not any("personal_key" in n for n in _packed))


check("10 garmin_container._classify_file: the key file is not packed in the Personal folder either (its root: only the counter file is)",
      _gc._classify_file(("garmin_data", "personal", "personal_key.enc")) is None
      and _gc._classify_file(("garmin_data", "personal", "personal_empty_answers.json")) == "personal")
_mirror_src2 = _TMPDIR / "pk_mirror_src2"
(_mirror_src2 / "garmin_data" / "log").mkdir(parents=True, exist_ok=True)
(_mirror_src2 / "garmin_data" / "personal" / "raw").mkdir(parents=True, exist_ok=True)
(_mirror_src2 / "garmin_data" / "personal" / "source").mkdir(parents=True, exist_ok=True)
(_mirror_src2 / "garmin_data" / "log" / "quality_log.json").write_text("{}", encoding="utf-8")
(_mirror_src2 / "garmin_data" / "log" / "personal_key.enc").write_bytes(b"x" * 64)
(_mirror_src2 / "garmin_data" / "personal" / "personal_key.enc").write_bytes(b"x" * 64)
(_mirror_src2 / "garmin_data" / "personal" / "personal_empty_answers.json").write_text('{"schema_version":1,"days":{}}', encoding="utf-8")
(_mirror_src2 / "garmin_data" / "personal" / "raw" / "garmin_personal_2026-12-01.json").write_text("{}", encoding="utf-8")
(_mirror_src2 / "garmin_data" / "personal" / "source" / "garmin_personal_source_2026-12-01.json").write_text("{}", encoding="utf-8")
_sections2 = _gc._collect_sections(_mirror_src2)
_packed2 = [name for sec in _sections2.values() if isinstance(sec, dict) for name in sec]
check("10 _collect_sections over a store with the Personal files and two key files packs the Personal day files and the counter file, never a key file",
      sum("garmin_personal_" in n or n.endswith("personal_empty_answers.json") for n in _packed2) == 3
      and not any("personal_key" in n for n in _packed2))

_kinds = [garmin_backup._kind(), garmin_backup_source._kind(), *garmin_backup_bulk.day_kinds().values()]
check("10 the backup patterns (raw, source, bulk raw, bulk aggregates) do not match personal_key.enc",
      len(_kinds) == 4 and not any(fnmatch.fnmatch("personal_key.enc", k.pattern) for k in _kinds))
import garmin_backup_personal as _bpers  # noqa: E402

_pkinds = list(_bpers.day_kinds().values())
check("10 P4e the two backup kinds of the Personal store (raw, source): their patterns do not match personal_key.enc, "
      "and a pattern does match a day file (the check is not vacuous)",
      len(_pkinds) == 2 and not any(fnmatch.fnmatch("personal_key.enc", k.pattern) for k in _pkinds)
      and fnmatch.fnmatch(f"{_pkinds[0].prefix}2026-12-01{_pkinds[0].suffix}", _pkinds[0].pattern)
      and fnmatch.fnmatch(f"{_pkinds[1].prefix}2026-12-01{_pkinds[1].suffix}", _pkinds[1].pattern))
check("10 P4e ... and neither of them reads the log folder (the key file lives there)",
      not any(Path(k.src_dir).resolve() == Path(cfg.LOG_DIR).resolve() or Path(cfg.LOG_DIR).resolve() in Path(k.src_dir).resolve().parents
              for k in _pkinds))
check("10 no backup kind reads the log folder",
      not any(Path(k.src_dir).resolve() == Path(cfg.LOG_DIR).resolve() or Path(cfg.LOG_DIR).resolve() in Path(k.src_dir).resolve().parents
              for k in _kinds))
_backup_sources = {f: (_SRC / "garmin" / f).read_text(encoding="utf-8")
                   for f in ("garmin_backup.py", "garmin_backup_common.py", "garmin_backup_source.py", "garmin_backup_bulk.py",
                             "garmin_backup_personal.py", "garmin_mirror.py")}
check("10 backup and mirror modules never name cfg.LOG_DIR (the quality log is read by its own path)",
      not any(re.search(r"\bLOG_DIR\b", text) for text in _backup_sources.values()))

_mm_source = (_SRC / "maps" / "metadata_map.py").read_text(encoding="utf-8")
_mm_code_only = "".join(_mm_source.split('"""')[::2])
check("10 metadata_map.py: personal_key.enc never referenced in code", "personal_key.enc" not in _mm_code_only)
check("10 metadata_map.py: garmin_personal_key never referenced in code", "garmin_personal_key" not in _mm_code_only)

# ══════════════════════════════════════════════════════════════════
#  11. A real Personal backup and a real mirror run over a store that holds the key
# ══════════════════════════════════════════════════════════════════
section("11. Real Personal backup and mirror run: neither the key text nor the key file in the results")

import shutil  # noqa: E402
import zipfile  # noqa: E402
import garmin_mirror as _mirror11  # noqa: E402

_PW = "pk-container-pw"
_DAY = "2026-12-01"


def _day_doc(day):
    return json.dumps({"date": day, "schema_version": 1, "generated_by": "t", "origin": "personal_api"})


def _all_texts(root):
    """Every file below root as (relative path, bytes); the entries of every ZIP too, with the ZIP name in front."""
    out = []
    for f in sorted(p for p in Path(root).rglob("*") if p.is_file()):
        rel = f.relative_to(root).as_posix()
        data = f.read_bytes()
        out.append((rel, data))
        if f.suffix == ".zip":
            with zipfile.ZipFile(f) as z:
                out.extend((f"{rel}!{n}", z.read(n)) for n in z.namelist())
    return out


with _fresh("pk11") as _fake11:
    check("11 the key is stored (the run below has a real key file in the log folder)", pk.store_key(SENTINEL) is True
          and (cfg.LOG_DIR / "personal_key.enc").is_file())
    _root = _TMPDIR / "pk11_src"
    _bk = _TMPDIR / "pk11_bk"
    _cont = _TMPDIR / "pk11.gla"
    for _d in (_root, _bk):
        shutil.rmtree(_d, ignore_errors=True)
    _pdir = _root / "garmin_data" / "personal"
    for _d in (_root / "garmin_data" / "log", _pdir / "raw", _pdir / "source"):
        _d.mkdir(parents=True)
    (_root / "garmin_data" / "log" / "quality_log.json").write_text("{}", encoding="utf-8")
    shutil.copyfile(cfg.LOG_DIR / "personal_key.enc", _root / "garmin_data" / "log" / "personal_key.enc")
    (_pdir / "raw" / f"garmin_personal_{_DAY}.json").write_text(_day_doc(_DAY), encoding="utf-8")
    (_pdir / "source" / f"garmin_personal_source_{_DAY}.json").write_text(_day_doc(_DAY), encoding="utf-8")
    (_pdir / "personal_empty_answers.json").write_text('{"schema_version": 1, "days": {}}', encoding="utf-8")
    # a key file with the key as plain text, planted where the packer looks for the counter file
    (_pdir / "personal_key.enc").write_text(SENTINEL, encoding="utf-8")

    with contextlib.ExitStack() as _stack:
        for _name, _value in {
                "PERSONAL_DIR": _pdir, "PERSONAL_RAW_DIR": _pdir / "raw", "PERSONAL_SOURCE_DIR": _pdir / "source",
                "PERSONAL_BACKUP_DIR": _bk / "personal", "PERSONAL_RAW_BACKUP_DIR": _bk / "personal" / "raw",
                "PERSONAL_SOURCE_BACKUP_DIR": _bk / "personal" / "source"}.items():
            _stack.enter_context(patch.object(cfg, _name, _value))
        _b = _bpers.backup_all()
        # lock() imports version.APP_VERSION from the src root, which is not on the path of this test
        sys.path.insert(0, str(_SRC))
        try:
            _m = _mirror11.run_mirror(_root, _cont, _PW)
        finally:
            sys.path.remove(str(_SRC))

    check("11 the Personal backup ran for real: ok, a raw day, a source day and the counter file copied",
          _b["ok"] is True and _b["raw"]["copied"] == 1 and _b["source"]["copied"] == 1 and _b["counter"]["copied"] == 1)
    _bk_files = _all_texts(_bk)
    check("11 ... and the backup holds them (the search below is not over an empty folder)",
          sum(1 for n, _d in _bk_files if "personal_raw_backup_" in n or "garmin_personal_" in n) >= 1
          and any(n.endswith("personal_empty_answers.json") for n, _d in _bk_files)
          and any("garmin_personal_source_" in n or "personal_source_backup_" in n for n, _d in _bk_files))
    check("11 no path in the backup names the key file", not any("personal_key" in n for n, _d in _bk_files))
    check("11 no byte of the backup holds the key text", not any(SENTINEL.encode("utf-8") in d for _n, d in _bk_files))

    check("11 the mirror ran for real: ok, no error", _m.get("ok") is True and _m.get("errors") == 0 and _cont.is_file())
    _magic, _salt, _master, _hdr, _off = _gc._open_and_verify(_cont, _PW)
    _unpacked = {sec: _gc._decrypt_section(_cont, _PW, info, _off, _master, sec) for sec, info in _hdr["section_index"].items()}
    _names = [n for files in _unpacked.values() for n in files]
    check("11 ... the container holds the Personal day files and the counter file (the search below is not over nothing)",
          set(_unpacked.get("personal", {})) == {f"garmin_data/personal/raw/garmin_personal_{_DAY}.json",
                                                  "garmin_data/personal/personal_empty_answers.json"}
          and set(_unpacked.get("personal_source", {})) == {f"garmin_data/personal/source/garmin_personal_source_{_DAY}.json"})
    check("11 no section of the container names the key file: neither the one in the log folder nor the planted one in the Personal folder",
          not any("personal_key" in n for n in _names))
    check("11 no decrypted section holds the key text",
          not any(SENTINEL.encode("utf-8") in data for files in _unpacked.values() for data in files.values()))
    check("11 the container file itself (as bytes) does not hold the key text or the key file name",
          SENTINEL.encode("utf-8") not in _cont.read_bytes() and b"personal_key" not in _cont.read_bytes())

# ══════════════════════════════════════════════════════════════════════════════
#  12. key_info: the state and the expiry date in ONE read, never the key (v1.7.9.7, block P6d-0)
# ══════════════════════════════════════════════════════════════════════════════
section("12. key_info: state and expiry date in one read, without the key")

with _fresh("ki1") as fk:
    check("12 no key stored: (None, None)", pk.key_info() == (None, None))
    pk.store_key(SENTINEL)
    check("12 a key without a date: ({'expires': None}, None)", pk.key_info() == ({"expires": None}, None))
    pk.store_key(SENTINEL, "2027-06-10")
    _info, _err = pk.key_info()
    check("12 a key with a date: the date, of exactly the type date, and no error",
          _err is None and _info == {"expires": date(2027, 6, 10)} and type(_info["expires"]) is date)
    check("12 the dict has exactly the one key 'expires'", set(_info) == {"expires"})
    check("12 the key is nowhere in the result (repr and json)",
          SENTINEL not in repr(pk.key_info()) and SENTINEL not in json.dumps(_info, default=str))
    _r1, _ = pk.key_info()
    _r1["expires"] = "tampered"
    _r1["key"] = "x"
    _r2, _ = pk.key_info()
    check("12 every call gives a fresh dict (changing one does not change the next)",
          _r2 == {"expires": date(2027, 6, 10)} and _r2 is not _r1)
    pk.store_key(SENTINEL, "2028-01-02")
    check("12 nothing is cached: after a new date is stored the next call shows it", pk.key_info() == ({"expires": date(2028, 1, 2)}, None))
    pk.clear_key()
    check("12 ... and after clear_key it says no key", pk.key_info() == (None, None))


def _info_fails(fk, label, prepare):
    """store, break the state with prepare(), read: (None, text) — the text of get_key_status, no key, no secret, no message.
    get_expiry() says None here (the gap that key_info closes)."""
    secret = fk.store.get(_PERSONAL)
    prepare()
    _status_err = pk.get_key_status()[1]
    try:
        _info, _err = pk.key_info()
        _raised = None
    except Exception as _exc:   # noqa: BLE001 — the check below reports it cleanly
        _info, _err, _raised = None, None, type(_exc).__name__
    check(f"12 {label}: key_info() raises nothing", _raised is None)
    check(f"12 {label}: (None, text); the text is the one of get_key_status(); no key or secret in it",
          _info is None and isinstance(_err, str) and bool(_err) and _err == _status_err and SENTINEL not in _err
          and (secret is None or secret not in _err))
    check(f"12 {label}: get_expiry() says None for it (the same as for 'no date'), key_info() says error",
          pk.get_expiry() is None and _err is not None)


with _fresh("kf1") as fk:
    pk.store_key(SENTINEL, "2027-03-15")
    _info_fails(fk, "the AES secret is missing in the WCM", lambda: fk.store.pop(_PERSONAL))

with _fresh("kf2") as fk:
    pk.store_key(SENTINEL, "2027-03-15")
    _info_fails(fk, "a wrong AES secret", lambda: fk.store.__setitem__(_PERSONAL, "b" * 64))

with _fresh("kf3") as fk:
    pk.store_key(SENTINEL, "2027-03-15")
    _info_fails(fk, "the WCM cannot be read (its message quotes the key)",
                lambda: setattr(fk, "fail_get", RuntimeError(f"backend broke on {SENTINEL}")))
    _i, _e = pk.key_info()
    check("12 ... the text names the exception type only, not its message", "RuntimeError" in _e and "backend broke" not in _e)

with _fresh("kf4") as fk:
    pk.store_key(SENTINEL, "2027-03-15")


    def _flip_last():
        data = bytearray(_file().read_bytes())
        data[-1] ^= 0x01
        _file().write_bytes(bytes(data))
    _info_fails(fk, "a manipulated file (last byte flipped)", _flip_last)

with _fresh("kf5") as fk:
    pk.store_key(SENTINEL, "2027-03-15")
    _info_fails(fk, "a manipulated file (a byte in the middle)",
                lambda: _file().write_bytes(bytes(b ^ 0x10 if i == 30 else b for i, b in enumerate(_file().read_bytes()))))

with _fresh("kf6") as fk:
    pk.store_key(SENTINEL, "2027-03-15")
    _info_fails(fk, "a truncated file", lambda: _file().write_bytes(_file().read_bytes()[:20]))

with _fresh("kf7") as fk:
    pk.store_key(SENTINEL, "2027-03-15")
    _info_fails(fk, "an empty file", lambda: _file().write_bytes(b""))

with _fresh("kf8") as fk:
    pk.store_key(SENTINEL, "2027-03-15")


    def _dir_in_place():
        _file().unlink()
        _file().mkdir()
    _info_fails(fk, "the file cannot be read (a folder in its place)", _dir_in_place)

for _label, _payload in [
    ("broken JSON", b"{not json at all " + SENTINEL.encode()),
    ("JSON without a key", b'{"expires": null}'),
    ("a key that is not text", b'{"key": 5, "expires": null}'),
    ("an empty key", b'{"key": "", "expires": null}'),
    ("an expiry in the wrong format", b'{"key": "abcdefghij", "expires": "2027-13-40"}'),
    ("an expiry of the wrong type", b'{"key": "abcdefghij", "expires": 20270101}'),
    ("JSON that is not an object", b'["abcdefghij"]'),
    ("bytes that are not UTF-8", b"\xff\xfe\xfa"),
]:
    with _fresh("kfj") as fk:
        pk.store_key(SENTINEL)
        _info_fails(fk, f"valid encryption, content: {_label}", lambda: _craft(fk, _payload))

with _fresh("kf9") as fk:
    pk.store_key(SENTINEL, "2027-03-15")
    for _label, _target, _args in [
        ("the decryption", "_decrypt", {"side_effect": RuntimeError(f"decrypt says {SENTINEL}")}),
        ("the file read", "_key_file", {"side_effect": OSError(f"cannot open {SENTINEL}")}),
    ]:
        with patch.object(pk, _target, **_args):
            _i, _e = pk.key_info()
            _status_err = pk.get_key_status()[1]
        check(f"12 an exception that quotes the key in {_label}: (None, text) as get_key_status(), the type and not the message",
              _i is None and isinstance(_e, str) and _e == _status_err and SENTINEL not in _e and "says" not in _e
              and "cannot open" not in _e and ("RuntimeError" in _e or "OSError" in _e))
    with patch.object(pk.json, "loads", side_effect=ValueError(f"bad json near {SENTINEL}")):
        _i, _e = pk.key_info()
    check("12 an exception that quotes the key in the JSON parse: (None, text) without the message",
          _i is None and isinstance(_e, str) and SENTINEL not in _e and "bad json" not in _e and "ValueError" in _e)

# ── one read ───────────────────────────────────────────────────────────────────
with _fresh("kone") as fk:
    pk.store_key(SENTINEL, "2027-06-10")
    _count = {"n": 0}
    _real_decrypt = pk._decrypt

    def _counting(secret, data):
        _count["n"] += 1
        return _real_decrypt(secret, data)

    with patch.object(pk, "_decrypt", _counting):
        fk.calls.clear()
        pk.key_info()
        _ki_decrypts, _ki_gets = _count["n"], fk.n("get")
        _count["n"] = 0
        fk.calls.clear()
        pk.get_key_status()
        pk.get_expiry()
        _old_decrypts, _old_gets = _count["n"], fk.n("get")
    check("12 one call of key_info() asks the credential manager once and decrypts once", _ki_gets == 1 and _ki_decrypts == 1)
    check("12 (for comparison) get_key_status() plus get_expiry() ask twice and decrypt twice", _old_gets == 2 and _old_decrypts == 2)

# ── quiet: no log, no output, no write, no registration ────────────────────────
with _fresh("kquiet") as fk:
    pk.store_key(SENTINEL, "2027-06-10")
    garmin_redact.clear_secrets()
    _tree_before = sorted((p.name, p.stat().st_size, p.stat().st_mtime_ns) for p in cfg.LOG_DIR.rglob("*"))
    _store_before = dict(fk.store)
    fk.calls.clear()
    with _capture_logs() as _cap, contextlib.redirect_stdout(io.StringIO()) as _out, contextlib.redirect_stderr(io.StringIO()) as _errout:
        for _ in range(3):
            _res = pk.key_info()
    check("12 key_info() writes no log record (any logger), nothing to stdout or stderr", _cap.records == [] and _out.getvalue() == "" and _errout.getvalue() == "")
    check("12 it changes no file and no entry of the credential manager, and asks it only to read",
          sorted((p.name, p.stat().st_size, p.stat().st_mtime_ns) for p in cfg.LOG_DIR.rglob("*")) == _tree_before
          and fk.store == _store_before and fk.calls and all(c[0] == "get" for c in fk.calls))
    check("12 it registers nothing with garmin_redact (the key is not masked after it)",
          garmin_redact.redact(f"k={SENTINEL}") == f"k={SENTINEL}" and _res == ({"expires": date(2027, 6, 10)}, None))

# ── it follows the current log folder ──────────────────────────────────────────
with _fresh("kdirA") as fk:
    pk.store_key(SENTINEL, "2027-06-10")
    _in_a = pk.key_info()
    with _isolated_log_env("kdirB"):
        _in_b = pk.key_info()
    _back_a = pk.key_info()
check("12 key_info() reads the file of the current cfg.LOG_DIR (folder A: the date, folder B: no key, back in A: the date)",
      _in_a == ({"expires": date(2027, 6, 10)}, None) and _in_b == (None, None) and _back_a == _in_a)

# ── the same answer as the older functions, in every state ─────────────────────
for _label, _setup in [
    ("nothing stored", lambda fk: None),
    ("a key without a date", lambda fk: pk.store_key(SENTINEL)),
    ("a key with a date", lambda fk: pk.store_key(SENTINEL, "2027-06-10")),
    ("a wrong AES secret", lambda fk: (pk.store_key(SENTINEL, "2027-06-10"), fk.store.__setitem__(_PERSONAL, "b" * 64))),
    ("a flipped byte", lambda fk: (pk.store_key(SENTINEL, "2027-06-10"), _file().write_bytes(_file().read_bytes()[:-1] + b"\x00"))),
]:
    with _fresh("kcons") as fk:
        _setup(fk)
        _info, _err = pk.key_info()
        _key, _status_err = pk.get_key_status()
        _exp = pk.get_expiry()
        if _status_err is not None:
            _ok = _info is None and _err == _status_err
        elif _key is None:
            _ok = _info is None and _err is None
        else:
            _ok = _err is None and _info == {"expires": _exp}
        check(f"12 {_label}: key_info() agrees with get_key_status() and get_expiry()", _ok)

# ── the source of the function ─────────────────────────────────────────────────
_kmod = ast.parse((Path(__file__).parent.parent / "garmin" / "garmin_personal_key.py").read_text(encoding="utf-8"))
_kfn = [n for n in _kmod.body if isinstance(n, ast.FunctionDef) and n.name == "key_info"]
_kbody = [n for stmt in _kfn[0].body for n in ast.walk(stmt)] if _kfn else []
_knames = {n.id for n in _kbody if isinstance(n, ast.Name)} | {n.attr for n in _kbody if isinstance(n, ast.Attribute)}
check("12 the source: one function key_info, public, that uses only _read_payload (no _register, no log, no other reader)",
      len(_kfn) == 1 and _knames == {"_read_payload", "payload", "error"})

sys.path.insert(0, str(_SRC / "compiler"))
import build_manifest as _bm  # noqa: E402

_kmarkers = _bm.SCRIPT_SIGNATURES_BASE["garmin/garmin_personal_key.py"]
_ksrc = (_SRC / "garmin" / "garmin_personal_key.py").read_text(encoding="utf-8")
check("12 the manifest lists def key_info for this module, and every marker of the module is in the code",
      "def key_info" in _kmarkers and all(m in _ksrc for m in _kmarkers))

garmin_redact.clear_secrets()
summary()
