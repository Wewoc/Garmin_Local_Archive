#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_key_status.py — app/key_status.py, the state of the stored Personal API key for the key mask
(v1.7.9.7, block P6d-1)

Run from the project folder:
    python tests/test_key_status.py

No window, no network, no real Windows Credential Manager: "keyring" is replaced by an in-memory fake (and,
outside of it, by an object that fails on any use). The key used here is a sentinel string; the tests look for it
in the result of describe() (repr and JSON), in every log record of every logger, in stdout and stderr, in the
error texts and in the names and sizes of the files of the log folder. Every file goes to a temporary folder
(gla_testenv). The real src/garmin/garmin_personal_key.py is used for the "real store" part; the stand-in part
patches its one read function key_info() and fails the test if describe() calls any other function of the key
module (a second read, a write).

Shared setup and helpers live in gla_testenv.py.
"""

import contextlib
import io
import json
import logging
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from gla_testenv import cfg, _TMPDIR, _isolated_log_env  # noqa: F401  (sets up the environment; must precede garmin_* imports)
from support import check, section, summary

_SRC = Path(__file__).resolve().parent.parent
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))


class _NoRealKeyring:
    """Stands in for keyring outside of the fake: any use means a test reached the real credential manager."""
    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        raise AssertionError(f"the real keyring was used ({name}) — a test must go through _fresh()")


sys.modules["keyring"] = _NoRealKeyring()

import garmin_personal_key as pk  # noqa: E402
import garmin_redact  # noqa: E402
from app import key_status as ks  # noqa: E402

SENTINEL = "SENTINEL-ks-5d2b8e7a1c4f6039-DO-NOT-LEAK"
TODAY = date(2026, 12, 17)
KEYS = {"state", "expires", "days_left", "text", "warn", "can_save", "can_test", "can_remove"}


class _FakeKeyring:
    """An in-memory credential manager (the part of keyring the key module uses)."""
    def __init__(self):
        self.store = {}

    def get_password(self, service, user):
        return self.store.get((service, user))

    def set_password(self, service, user, password):
        self.store[(service, user)] = password

    def delete_password(self, service, user):
        self.store.pop((service, user), None)


@contextlib.contextmanager
def _fresh(name):
    """A fresh log folder (cfg.LOG_DIR), a fake keyring and an empty redaction registry."""
    fake = _FakeKeyring()
    garmin_redact.clear_secrets()
    previous = sys.modules["keyring"]
    sys.modules["keyring"] = fake
    try:
        with _isolated_log_env(name):
            yield fake
    finally:
        sys.modules["keyring"] = previous
        garmin_redact.clear_secrets()


class _Capture(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.records = []

    def emit(self, record):
        self.records.append(record)

    def text(self):
        fmt = logging.Formatter("%(name)s %(levelname)s %(message)s")
        return "\n".join(fmt.format(r) + " | " + repr(r.args) + " | " + str(r.msg) for r in self.records)


@contextlib.contextmanager
def _watch():
    """Everything an output channel could carry: log records of every logger, stdout and stderr."""
    cap = _Capture()
    root = logging.getLogger()
    old_level, old_disable = root.level, logging.root.manager.disable
    logging.disable(logging.NOTSET)
    root.addHandler(cap)
    root.setLevel(logging.DEBUG)
    out, err = io.StringIO(), io.StringIO()
    box = {}
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            yield box
    finally:
        root.removeHandler(cap)
        root.setLevel(old_level)
        logging.disable(old_disable)
        box["text"] = cap.text() + "\n" + out.getvalue() + "\n" + err.getvalue()
        box["records"] = len(cap.records)


def _tree(folder):
    p = Path(folder)
    return sorted((str(f.relative_to(p)), f.stat().st_size, f.stat().st_mtime_ns) for f in p.rglob("*")) if p.exists() else []


_OTHERS = ("get_key_status", "get_expiry", "store_key", "clear_key", "load_key", "has_key")


def _standin(present=True, error=None, expires=None, raises=None, result="unset", calls=None, violations=None):
    """Patches the one read of the key module (key_info). Any other function of the key module that describe() calls
    is recorded in `violations` (and raises). `calls` counts the reads."""
    calls = calls if calls is not None else {"n": 0}
    violations = violations if violations is not None else []

    def _info():
        calls["n"] += 1
        if raises is not None:
            raise raises
        if result != "unset":
            return result
        if error is not None:
            return None, error
        if not present:
            return None, None
        return {"expires": expires}, None

    def _other(name):
        def _f(*a, **k):
            violations.append(name)
            raise AssertionError(f"key_status called {name}")
        return _f

    stack = contextlib.ExitStack()
    stack.enter_context(patch.object(pk, "key_info", _info))
    for name in _OTHERS:
        stack.enter_context(patch.object(pk, name, _other(name)))
    stack.calls, stack.violations = calls, violations
    return stack


def _d(**kw):
    with _standin(**kw):
        return ks.describe(today=TODAY)


# ═════════════════════════════════════════════════════════════════════════════
section("1. The five states and their limits")
# ═════════════════════════════════════════════════════════════════════════════

r = _d(present=False)
check("1 no key stored: state no_key, no date, no days", r["state"] == "no_key" and r["expires"] is None and r["days_left"] is None)

r = _d(expires=None)
check("2 key stored without a date: state stored, days_left None, text says no date is saved",
      r["state"] == "stored" and r["expires"] is None and r["days_left"] is None and "no expiry date" in r["text"])
check("2b key stored without a date: no warning, testable, removable, savable (the flags of the stored state)",
      r["warn"] is False and r["can_test"] is True and r["can_remove"] is True and r["can_save"] is True)

for n, state in ((8, "stored"), (7, "expiring"), (1, "expiring"), (0, "expiring"), (-1, "expired"), (-400, "expired"), (3650, "stored")):
    r = _d(expires=TODAY + timedelta(days=n))
    check(f"3 {n:>5} days left: state {state}", r["state"] == state and r["days_left"] == n and r["expires"] == (TODAY + timedelta(days=n)).isoformat())

check("4 the limit is the one of the key module (EXPIRY_WARNING_DAYS == 7)", pk.EXPIRY_WARNING_DAYS == 7)
for n in (-1, 0, 7, 8):
    with patch.object(pk, "key_info", lambda n=n: ({"expires": TODAY + timedelta(days=n)}, None)), \
            patch.object(pk, "get_expiry", lambda n=n: TODAY + timedelta(days=n)):
        agree = ks.describe(today=TODAY)["warn"] is (n <= 7) and pk.expiry_warning(TODAY) is (n <= 7)
    check(f"4b {n:>2} days: warn agrees with garmin_personal_key.expiry_warning()", agree)

with patch.object(pk, "EXPIRY_WARNING_DAYS", 3):
    check("5 the limit is read from the key module, not copied (3 days: 4 days left is stored, 3 is expiring)",
          _d(expires=TODAY + timedelta(days=4))["state"] == "stored" and _d(expires=TODAY + timedelta(days=3))["state"] == "expiring")

# ═════════════════════════════════════════════════════════════════════════════
section("2. Flags, texts and the shape of the result")
# ═════════════════════════════════════════════════════════════════════════════

flags = {
    "no_key":     (False, False, False),
    "stored":     (False, True,  True),
    "expiring":   (True,  True,  True),
    "expired":    (True,  True,  True),
    "unreadable": (True,  False, True),
}
cases = {
    "no_key": _d(present=False),
    "stored": _d(expires=TODAY + timedelta(days=90)),
    "expiring": _d(expires=TODAY + timedelta(days=3)),
    "expired": _d(expires=TODAY - timedelta(days=2)),
    "unreadable": _d(error="Personal API key file could not be decrypted (InvalidTag)"),
}
for state, (warn, can_test, can_remove) in flags.items():
    r = cases[state]
    check(f"6 {state}: warn {warn}, can_test {can_test}, can_remove {can_remove}, can_save True",
          r["state"] == state and r["warn"] is warn and r["can_test"] is can_test and r["can_remove"] is can_remove and r["can_save"] is True)

check("7 every result has exactly the eight keys and only str, int, bool or None values",
      all(set(r) == KEYS and all(v is None or type(v) in (str, int, bool) for v in r.values()) for r in cases.values()))
check("8 the result survives json (a plain dict, no objects)", all(json.loads(json.dumps(r)) == r for r in cases.values()))
check("9 the texts name the date and the days (stored, expiring) or the date (expired)",
      cases["stored"]["expires"] in cases["stored"]["text"] and "90 days" in cases["stored"]["text"]
      and cases["expiring"]["expires"] in cases["expiring"]["text"] and "3 days" in cases["expiring"]["text"]
      and cases["expired"]["expires"] in cases["expired"]["text"] and "expired" in cases["expired"]["text"])
check("10 the texts of different states differ (the mask can tell them apart)", len({r["text"] for r in cases.values()}) == 5)
check("11 STATES lists exactly the five states", set(ks.STATES) == set(flags) and len(ks.STATES) == 5)

# ═════════════════════════════════════════════════════════════════════════════
section("3. Every failure of the key store is unreadable, with no trace of it")
# ═════════════════════════════════════════════════════════════════════════════

BOOM = f"boom {SENTINEL} C:/secret/path"
failures = {
    "error text from key_info": dict(error=BOOM),
    "key_info raises RuntimeError": dict(raises=RuntimeError(BOOM)),
    "key_info raises OSError": dict(raises=OSError(BOOM)),
    "key_info raises ValueError": dict(raises=ValueError(BOOM)),
    "key_info raises MemoryError": dict(raises=MemoryError(BOOM)),
    "key_info raises RecursionError": dict(raises=RecursionError(BOOM)),
    "key_info gives a text as the date": dict(expires=SENTINEL),
    "key_info gives a datetime as the date": dict(expires=datetime(2027, 1, 1, 12, 0)),
    "key_info gives a number as the date": dict(expires=20270101),
    "key_info gives a text instead of a dict": dict(result=(SENTINEL, None)),
    "key_info gives a dict without the date": dict(result=({}, None)),
    "key_info gives a list for the pair": dict(result=[None]),
    "key_info gives nothing": dict(result=None),
    "key_info gives three values": dict(result=(None, None, SENTINEL)),
    "key_info gives data and an error text together": dict(result=({"expires": TODAY + timedelta(days=9)}, BOOM)),
}
for name, kw in failures.items():
    with _watch() as seen:
        r = _d(**kw)
    check(f"12 {name}: unreadable, can_remove, no date, not testable",
          r["state"] == "unreadable" and r["can_remove"] and r["expires"] is None and r["days_left"] is None and r["can_test"] is False)
    check(f"12b {name}: neither the key, the exception text nor the path is in the result or in any output",
          SENTINEL not in repr(r) and "boom" not in repr(r) and "secret/path" not in repr(r)
          and SENTINEL not in seen["text"] and "boom" not in seen["text"])

with patch.object(pk, "EXPIRY_WARNING_DAYS", "7"):
    check("13 a limit of the wrong type is unreadable, not an exception", _d(expires=TODAY + timedelta(days=3))["state"] == "unreadable")

try:
    with _standin(raises=KeyboardInterrupt()):
        ks.describe(today=TODAY)
    caught = None
except BaseException as e:   # noqa: BLE001
    caught = e
check("14 a KeyboardInterrupt is not swallowed (only an Exception is)", isinstance(caught, KeyboardInterrupt))
try:
    with _standin(raises=SystemExit(3)):
        ks.describe(today=TODAY)
    caught = None
except BaseException as e:   # noqa: BLE001
    caught = e
check("14b a SystemExit is not swallowed either", isinstance(caught, SystemExit))

class _SubDate(date):
    pass


for bad in ("2026-12-17", datetime(2026, 12, 17, 8, 0), 20261217, 1.5, [TODAY], True, _SubDate(2026, 12, 17)):
    spy = _standin(expires=TODAY + timedelta(days=30))
    with spy:
        try:
            ks.describe(today=bad)
            msg = None
        except ValueError as e:
            msg = str(e)
    check(f"15 today of the wrong type {type(bad).__name__} is a ValueError with a fixed text, before anything is read",
          msg == ks._TXT_TODAY and spy.calls["n"] == 0)
check("15b today as a plain date is allowed (also today itself)", _d(expires=TODAY)["state"] == "expiring" and _d(expires=TODAY)["days_left"] == 0)

# one read, nothing else
for label, kw in (("no key", dict(present=False)), ("stored", dict(expires=TODAY + timedelta(days=60))), ("expiring", dict(expires=TODAY + timedelta(days=2))),
                  ("expired", dict(expires=TODAY - timedelta(days=2))), ("no date", dict(expires=None)), ("an error", dict(error="x")),
                  ("a broken answer", dict(result="junk")), ("an exception", dict(raises=RuntimeError("x")))):
    spy = _standin(**kw)
    with spy:
        ks.describe(today=TODAY)
    check(f"15c {label}: key_info is read exactly once and no other function of the key module is called",
          spy.calls["n"] == 1 and spy.violations == [])

real_before = date.today()
with _standin(expires=real_before + timedelta(days=3)):
    r = ks.describe()
real_after = date.today()
check("16 without today the real date is used (3 days left, expiring)",
      real_before != real_after or (r["state"] == "expiring" and r["days_left"] == 3))

# ═════════════════════════════════════════════════════════════════════════════
section("4. A sentinel as the key: nowhere in the result, the logs, the output or the log folder")
# ═════════════════════════════════════════════════════════════════════════════

with _fresh("ks_sentinel") as fake:
    results, quiet = [], []
    for label, days in (("far", 90), ("near", 2), ("past", -2), ("no date", None)):
        pk.store_key(SENTINEL, None if days is None else TODAY + timedelta(days=days))
        before = _tree(cfg.LOG_DIR)
        with _watch() as seen:
            results.append(ks.describe(today=TODAY))
        quiet.append(seen["records"] == 0 and _tree(cfg.LOG_DIR) == before)
    path = cfg.LOG_DIR / pk.KEY_FILE_NAME
    path.write_bytes(path.read_bytes()[:20])
    before = _tree(cfg.LOG_DIR)
    with _watch() as seen:
        results.append(ks.describe(today=TODAY))
    quiet.append(seen["records"] == 0 and _tree(cfg.LOG_DIR) == before)
    blob = repr(results) + json.dumps(results) + seen["text"]
    check("17 five results of a real store (four dates, one cut-off file): the sentinel is not in any of them", SENTINEL not in blob)
    check("17b the states are stored, expiring, expired, stored without days and unreadable",
          [r["state"] for r in results] == ["stored", "expiring", "expired", "stored", "unreadable"])
    check("18 describe() logs nothing at all and leaves the log folder as it was (each of the five reads)", all(quiet))
    check("20 the fake credential manager was only read: the AES entry is the one made by store_key", len(fake.store) == 1)

# ═════════════════════════════════════════════════════════════════════════════
section("5. The real key store (temporary folder, fake credential manager)")
# ═════════════════════════════════════════════════════════════════════════════

with _fresh("ks_real") as fake:
    check("21 nothing stored: no_key", ks.describe(today=TODAY)["state"] == "no_key")
    check("22 store_key with a far date: stored", pk.store_key(SENTINEL, TODAY + timedelta(days=100)) is True)
    with _watch() as seen:
        r = ks.describe(today=TODAY)
    check("23 the real store gives stored, 100 days, the date", r["state"] == "stored" and r["days_left"] == 100 and r["expires"] == (TODAY + timedelta(days=100)).isoformat())
    check("24 describe() on the real store: the key is not in the result, the logs or the output",
          SENTINEL not in repr(r) and SENTINEL not in seen["text"] and seen["records"] == 0)
    folder = _tree(cfg.LOG_DIR)
    ks.describe(today=TODAY)
    check("25 describe() does not touch the files of the real store", _tree(cfg.LOG_DIR) == folder)
    pk.store_key(SENTINEL, TODAY + timedelta(days=4))
    check("26 a date 4 days away: expiring", ks.describe(today=TODAY)["state"] == "expiring")
    pk.store_key(SENTINEL, TODAY - timedelta(days=1))
    check("27 a date of yesterday: expired and still testable (the date is an estimate; the test gives the real answer)", ks.describe(today=TODAY)["state"] == "expired" and ks.describe(today=TODAY)["can_test"] is True)
    pk.store_key(SENTINEL, None)
    check("28 no date: stored without days", ks.describe(today=TODAY)["state"] == "stored" and ks.describe(today=TODAY)["days_left"] is None)

    secret_keys = [k for k in fake.store if k[1] == pk.KEYRING_PERSONAL_USER]
    saved = dict(fake.store)
    fake.store.clear()
    with _watch() as seen:
        r = ks.describe(today=TODAY)
    check("29 the AES key lost from the credential manager: unreadable, no text of the failure", r["state"] == "unreadable" and "Credential" not in r["text"] and SENTINEL not in seen["text"])
    fake.store.update(saved)
    check("30 the AES key back: stored again", ks.describe(today=TODAY)["state"] == "stored")

    path = cfg.LOG_DIR / pk.KEY_FILE_NAME
    good = path.read_bytes()
    path.write_bytes(good[:20])
    check("31 a cut-off file: unreadable", ks.describe(today=TODAY)["state"] == "unreadable")
    path.write_bytes(good[:-1] + bytes([good[-1] ^ 1]))
    check("32 a file with one changed byte (manipulated): unreadable", ks.describe(today=TODAY)["state"] == "unreadable")
    path.write_bytes(good)
    check("33 the original file again: stored", ks.describe(today=TODAY)["state"] == "stored")
    pk.clear_key()
    check("34 after clear_key: no_key (the AES entry had been made)", ks.describe(today=TODAY)["state"] == "no_key" and bool(secret_keys))

# ═════════════════════════════════════════════════════════════════════════════
section("5b. The store is the one of cfg.LOG_DIR at the time of the call")
# ═════════════════════════════════════════════════════════════════════════════

with _fresh("ks_dir_a") as fk:
    pk.store_key(SENTINEL, TODAY + timedelta(days=100))
    check("21b the folder A holds a key: stored", ks.describe(today=TODAY)["state"] == "stored")
    with _isolated_log_env("ks_dir_b"):
        check("21c the folder B (cfg.LOG_DIR changed after the import) holds none: no_key", ks.describe(today=TODAY)["state"] == "no_key")
        pk.store_key(SENTINEL, TODAY - timedelta(days=5))
        check("21d the folder B holds its own key: expired", ks.describe(today=TODAY)["state"] == "expired")
    check("21e back in A: stored again", ks.describe(today=TODAY)["state"] == "stored")

# ═════════════════════════════════════════════════════════════════════════════
section("6. expiry_from_choice — the runtime words")
# ═════════════════════════════════════════════════════════════════════════════

check("35 RUNTIME_CHOICES has the four words in order", ks.RUNTIME_CHOICES == ("30 days", "90 days", "180 days", "1 year"))
for word, expect in (("30 days", date(2027, 1, 16)), ("90 days", date(2027, 3, 17)), ("180 days", date(2027, 6, 15)), ("1 year", date(2027, 12, 17))):
    check(f"36 {word}: today plus the days ({expect})", ks.expiry_from_choice(word, TODAY) == expect)
check("37 1 year over a leap day is 365 days, not a calendar year (2027-12-17 -> 2028-12-16)", ks.expiry_from_choice("1 year", date(2027, 12, 17)) == date(2028, 12, 16))
check("38 the result is a date (not a datetime)", type(ks.expiry_from_choice("30 days", TODAY)) is date)
check("39 without today the real date is the base (a run across midnight may be one day off)", abs((ks.expiry_from_choice("30 days") - date.today()).days - 30) <= 1)

# ═════════════════════════════════════════════════════════════════════════════
section("7. expiry_from_choice — a date typed in, strict")
# ═════════════════════════════════════════════════════════════════════════════

check("40 a date of today is allowed", ks.expiry_from_choice("2026-12-17", TODAY) == TODAY)
check("41 a date in the future is allowed", ks.expiry_from_choice("2027-02-28", TODAY) == date(2027, 2, 28))
check("42 a leap day is allowed where it exists", ks.expiry_from_choice("2028-02-29", TODAY) == date(2028, 2, 29))

REJECT = [
    "2026-12-16", "2020-01-01",                     # the past
    "20261231", "2026-W52-1", "2026-12-32", "2026-13-01", "2026-02-30", "2027-02-29", "0000-01-01",
    "", " ", " 2027-01-01", "2027-01-01 ", "2027-01-01\n", "\n2027-01-01", "2027-1-1", "27-01-01", "2027/01/01", "2027-01-01T00:00",
    "٢٠٢٧-٠١-٠١",                                   # Arabic-Indic digits
    "30 DAYS", "30days", " 30 days", "1 Year", "365 days", "forever", "None",
    None, 5, 30, 1.5, True, ["30 days"], ("30 days",), {"30 days"}, date(2027, 1, 1), datetime(2027, 1, 1), b"30 days",
]
bad_text = []
for value in REJECT:
    try:
        ks.expiry_from_choice(value, TODAY)
        verdict = "no error"
    except ValueError as e:
        verdict = str(e)
        if isinstance(value, str) and value.strip() and value.strip() not in ks.RUNTIME_CHOICES and value.strip() in verdict:
            bad_text.append((value, verdict))
    except Exception as e:  # noqa: BLE001
        verdict = f"wrong error {type(e).__name__}"
    check(f"43 refused with a ValueError: {value!r}", verdict in (ks._TXT_CHOICE, ks._TXT_BAD_DATE, ks._TXT_PAST))
check("44 the error text never quotes the value", not bad_text)
check("45 the three error texts are fixed and differ", len({ks._TXT_CHOICE, ks._TXT_BAD_DATE, ks._TXT_PAST}) == 3)
for bad in ("2026-12-17", datetime(2026, 12, 17, 8, 0), 20261217):
    try:
        ks.expiry_from_choice("30 days", bad)
        msg = None
    except ValueError as e:
        msg = str(e)
    check(f"46 today of the wrong type {type(bad).__name__} is a ValueError with a fixed text", msg == ks._TXT_TODAY)
def _msg(fn):
    try:
        fn()
    except ValueError as e:
        return str(e)
    return None


check("47 each refusal has its own text: the past, a date that does not exist, anything else",
      _msg(lambda: ks.expiry_from_choice("2026-12-16", TODAY)) == ks._TXT_PAST
      and _msg(lambda: ks.expiry_from_choice("2026-12-32", TODAY)) == ks._TXT_BAD_DATE
      and _msg(lambda: ks.expiry_from_choice("later", TODAY)) == ks._TXT_CHOICE)

# ═════════════════════════════════════════════════════════════════════════════
section("8. This test file is registered")
# ═════════════════════════════════════════════════════════════════════════════


def _live_lines(path):
    return [ln for ln in (_SRC / path).read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.strip().startswith("#")]


check("48 this test file is in conftest and in run_tests.ps1 (on a line that is not a comment)",
      any("test_key_status.py" in ln for ln in _live_lines("tests/conftest.py"))
      and any(ln.lstrip().startswith("Run-And-Tee") and "test_key_status.py" in ln for ln in _live_lines("run_tests.ps1")))
sys.path.insert(0, str(_SRC / "compiler"))
import build_manifest as _bm  # noqa: E402

check("49 the module is in the build manifest with both markers, and the markers are in the code",
      {"def describe", "def expiry_from_choice"} <= set(_bm.SCRIPT_SIGNATURES_BASE.get("app/key_status.py", []))
      and all(m in (_SRC / "app/key_status.py").read_text(encoding="utf-8") for m in ("def describe", "def expiry_from_choice")))

summary()
