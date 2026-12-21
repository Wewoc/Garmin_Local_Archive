#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_redact.py — garmin_redact (secret redaction for log output)

Run from the project folder:
    python tests/test_redact.py

New in v1.7.4.0.3 (mutation test round: the module had no test file).
New in v1.7.9.2 (block P1a): the registry of further secrets (register_secret, clear_secrets) and the
traceback (exc_text / exc_info) in RedactFilter (sections R2 and R3).
Shared setup and helpers live in gla_testenv.py.
"""

import logging

from gla_testenv import cfg, _TMPDIR, _cfg_values  # sets up the environment; must precede garmin_* imports
from support import check, section, summary

# ══════════════════════════════════════════════════════════════════════════════
#  R. garmin_redact
# ══════════════════════════════════════════════════════════════════════════════
section("R. garmin_redact")
import garmin_redact as redact

_PW = "Geheim1"
_MAIL = "tester@example.org"
_PH_PW = "[GARMIN_PASSWORD]"
_PH_MAIL = "[GARMIN_EMAIL]"


def _rec(msg, args=None):
    return logging.LogRecord("t", logging.INFO, __file__, 1, msg, args, None)


with _cfg_values(GARMIN_EMAIL=_MAIL, GARMIN_PASSWORD=_PW):
    # -- redact(): what is replaced ------------------------------------------------------------------------------
    check("redact: the password becomes [GARMIN_PASSWORD]", redact.redact(f"pw={_PW}") == f"pw={_PH_PW}")
    check("redact: the e-mail address becomes [GARMIN_EMAIL]", redact.redact(f"user {_MAIL}") == f"user {_PH_MAIL}")
    check("redact: every occurrence is replaced, both kinds in one text",
          redact.redact(f"{_MAIL} / {_PW} / {_PW} / {_MAIL}") == f"{_PH_MAIL} / {_PH_PW} / {_PH_PW} / {_PH_MAIL}")
    check("redact: only the exact value is replaced (case and partial values stay)",
          redact.redact("geheim1 Geheim tester@example.com") == "geheim1 Geheim tester@example.com")
    check("redact: a text without secrets is returned unchanged", redact.redact("nothing to hide") == "nothing to hide")
    check("redact: an empty text stays empty", redact.redact("") == "")

    # -- non-text input is passed through ----------------------------------------------------------------------
    _obj = {"pw": _PW}
    check("redact: input that is not text is returned as it is (same object)",
          redact.redact(None) is None and redact.redact(5) == 5 and redact.redact(_obj) is _obj
          and redact.redact(_PW.encode()) == _PW.encode())

    # -- values are read fresh on every call -----------------------------------------------------------------------
    with _cfg_values(GARMIN_PASSWORD="Neu-9"):
        check("redact: a changed password is picked up on the next call (no caching)",
              redact.redact(f"{_PW} Neu-9") == f"{_PW} {_PH_PW}")

# -- empty / missing credentials replace nothing --------------------------------------------------------------------
with _cfg_values(GARMIN_EMAIL="", GARMIN_PASSWORD=""):
    check("redact: empty credentials replace nothing", redact.redact("abc def") == "abc def")
with _cfg_values(GARMIN_EMAIL=None, GARMIN_PASSWORD=None):
    check("redact: credentials that are None replace nothing", redact.redact("abc None") == "abc None")
with _cfg_values(GARMIN_EMAIL="", GARMIN_PASSWORD=_PW):
    check("redact: an empty e-mail does not stop the password from being replaced",
          redact.redact(f"x{_PW}x") == f"x{_PH_PW}x")
with _cfg_values(GARMIN_EMAIL=_MAIL, GARMIN_PASSWORD=""):
    check("redact: an empty password does not stop the e-mail from being replaced",
          redact.redact(f"x{_MAIL}x") == f"x{_PH_MAIL}x")
_saved = (cfg.GARMIN_EMAIL, cfg.GARMIN_PASSWORD)
del cfg.GARMIN_EMAIL, cfg.GARMIN_PASSWORD
try:
    check("redact: credentials missing in the config at all replace nothing", redact.redact("abc") == "abc")
finally:
    cfg.GARMIN_EMAIL, cfg.GARMIN_PASSWORD = _saved

# Ist-Stand: the password is replaced first. A password that is part of the e-mail address leaves the rest
# of the address (here the domain) readable, the e-mail itself is then no longer found.
with _cfg_values(GARMIN_EMAIL="geheim@example.org", GARMIN_PASSWORD="geheim"):
    check("Ist-Stand redact: the password is replaced before the e-mail address",
          redact.redact("user geheim@example.org") == f"user {_PH_PW}@example.org")

# -- RedactFilter ------------------------------------------------------------------------------------------------------
with _cfg_values(GARMIN_EMAIL=_MAIL, GARMIN_PASSWORD=_PW):
    _f = redact.RedactFilter()
    _r = _rec(f"login {_MAIL} pw={_PW}")
    check("RedactFilter: the record text is redacted and the record is always let through",
          _f.filter(_r) is True and _r.msg == f"login {_PH_MAIL} pw={_PH_PW}")
    _r = _rec("nothing here")
    check("RedactFilter: a record without secrets passes unchanged and is let through",
          _f.filter(_r) is True and _r.msg == "nothing here")
    _r = _rec("%s %s %s", (_PW, 42, None))
    _f.filter(_r)
    check("RedactFilter: text arguments of a tuple are redacted, other arguments stay",
          _r.args == (_PH_PW, 42, None) and isinstance(_r.args, tuple))
    _r = _rec("%(a)s %(b)s", ({"a": _MAIL, "b": 7},))
    _f.filter(_r)
    check("RedactFilter: a single dict argument stays a dict; text values are redacted, others stay",
          isinstance(_r.args, dict) and _r.args == {"a": _PH_MAIL, "b": 7})
    _r = _rec("plain", ())
    _r2 = _rec("plain", None)
    _f.filter(_r)
    _f.filter(_r2)
    check("RedactFilter: empty or missing arguments are left alone", _r.args == () and _r2.args is None)
    _exc = ValueError(_PW)
    _r = _rec(_exc)
    check("RedactFilter: a message that is not text (an exception object) is not touched",
          _f.filter(_r) is True and _r.msg is _exc)

    # -- end to end: a real logger with a file handler -----------------------------------------------------------------
    _path = _TMPDIR / "redact_e2e.log"
    _path.unlink(missing_ok=True)
    _logger = logging.getLogger("gla_redact_e2e")
    _fh = logging.FileHandler(_path, encoding="utf-8")
    _fh.addFilter(redact.RedactFilter())
    _fh.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    _logger.addHandler(_fh)
    _logger.setLevel(logging.DEBUG)
    _logger.propagate = False
    _disabled = logging.root.manager.disable
    logging.disable(logging.NOTSET)
    try:
        _logger.warning(f"direct pw={_PW}")
        _logger.warning("format %s failed with %s", _MAIL, _PW)
        _logger.error("dict %(k)s", {"k": _PW})
        _logger.info("clean line")
    finally:
        logging.disable(_disabled)
        _logger.removeHandler(_fh)
        _fh.close()
    _text = _path.read_text(encoding="utf-8")
    check("redact end to end: neither the password nor the e-mail address reach the file",
          _PW not in _text and _MAIL not in _text)
    check("redact end to end: the lines carry the placeholders (text, % arguments, dict argument) and untouched lines stay",
          _text.splitlines() == [f"WARNING direct pw={_PH_PW}", f"WARNING format {_PH_MAIL} failed with {_PH_PW}",
                                 f"ERROR dict {_PH_PW}", "INFO clean line"])

# ══════════════════════════════════════════════════════════════════════════════
#  R2. register_secret / clear_secrets — the registry of further secrets (v1.7.9.2, block P1a)
# ══════════════════════════════════════════════════════════════════════════════
section("R2. register_secret / clear_secrets")

_KEY = "PERSONAL-key-0123456789abcdef"
_KEY_PH = "[PERSONAL_API_KEY]"

redact.clear_secrets()
check("R2 the registry starts empty and is an immutable tuple", redact._registry == () and isinstance(redact._registry, tuple))
with _cfg_values(GARMIN_EMAIL=_MAIL, GARMIN_PASSWORD=_PW):
    check("R2 before registering, the value is not masked", redact.redact(f"k={_KEY}") == f"k={_KEY}")
    check("R2 register_secret returns True and the value becomes [<label>]",
          redact.register_secret(_KEY, "PERSONAL_API_KEY") is True and redact.redact(f"k={_KEY}") == f"k={_KEY_PH}")
    check("R2 every occurrence is replaced", redact.redact(f"{_KEY} and {_KEY}") == f"{_KEY_PH} and {_KEY_PH}")
    check("R2 only the exact value: a part of it stays", redact.redact(_KEY[:-1]) == _KEY[:-1])
    check("R2 text without the secret is unchanged", redact.redact("nothing to hide") == "nothing to hide")
    check("R2 input that is not text is returned as it is, with a secret registered",
          redact.redact(None) is None and redact.redact(5) == 5 and redact.redact(_KEY.encode()) == _KEY.encode())
    redact.clear_secrets()
    check("R2 the default label is SECRET", redact.register_secret(_KEY) is True and redact.redact(_KEY) == "[SECRET]")

    # -- minimum length ------------------------------------------------------------------------------------------------
    redact.clear_secrets()
    check("R2 7 characters are not registered (False), 8 are (True)",
          redact.register_secret("abcdefg", "X") is False and redact._registry == ()
          and redact.register_secret("abcdefgh", "X") is True and len(redact._registry) == 1)
    redact.clear_secrets()
    check("R2 an empty value, None, a number and bytes are not registered",
          redact.register_secret("", "X") is False and redact.register_secret(None, "X") is False
          and redact.register_secret(123456789, "X") is False and redact.register_secret(b"abcdefghij", "X") is False
          and redact._registry == ())
    check("R2 a value that was refused does not mask anything", redact.redact("abcdefg abc") == "abcdefg abc")

    # -- longest value first -----------------------------------------------------------------------------------------
    for _order in (("LONG", "SHORT"), ("SHORT", "LONG")):
        redact.clear_secrets()
        _vals = {"SHORT": "ABCDEFGH", "LONG": "ABCDEFGH-LONG-IS-LONGER"}
        for _lbl in _order:
            redact.register_secret(_vals[_lbl], _lbl)
        check(f"R2 the longest value is replaced first, whatever the order of registering ({_order[0]} first)",
              redact.redact("ABCDEFGH-LONG-IS-LONGER and ABCDEFGH") == "[LONG] and [SHORT]"
              and [e[0] for e in redact._registry] == [_vals["LONG"], _vals["SHORT"]])

    # -- the same value twice replaces the label, it is not a second entry -----------------------------------------
    redact.clear_secrets()
    redact.register_secret(_KEY, "FIRST")
    redact.register_secret(_KEY, "SECOND")
    check("R2 the same value registered again: one entry, the new label", len(redact._registry) == 1 and redact.redact(_KEY) == "[SECOND]")

    # -- e-mail and password behave as before, with a registry set -------------------------------------------------
    check("R2 e-mail and password are still replaced with a registry set, all three in one text",
          redact.redact(f"{_MAIL} {_KEY} {_PW}") == f"{_PH_MAIL} [SECOND] {_PH_PW}")
    redact.clear_secrets()
    check("R2 ... and identically without one", redact.redact(f"{_MAIL} {_PW}") == f"{_PH_MAIL} {_PH_PW}")

    # -- copy-on-write ----------------------------------------------------------------------------------------------
    redact.clear_secrets()
    redact.register_secret("first-secret-1", "A")
    _snap = redact._registry
    redact.register_secret("second-secret-2", "B")
    check("R2 copy-on-write: a registered secret does not change the tuple that was there (a new tuple is swapped in)",
          redact._registry is not _snap and _snap == (("first-secret-1", "A"),) and len(redact._registry) == 2)
    _snap2 = redact._registry
    redact.clear_secrets()
    check("R2 clear_secrets swaps in an empty tuple, the earlier one is untouched", redact._registry == () and len(_snap2) == 2)
    check("R2 clear_secrets on an empty registry is harmless", redact.clear_secrets() is None and redact._registry == ())

# -- the registry survives a reload of garmin_config ------------------------------------------------------------------
import importlib

redact.clear_secrets()
redact.register_secret(_KEY, "PERSONAL_API_KEY")
_cfg_before = redact.cfg
importlib.reload(cfg)
check("R2 after importlib.reload(cfg) the registry is still there and still masks", redact.cfg is _cfg_before
      and len(redact._registry) == 1 and redact.redact(f"k={_KEY}") == f"k={_KEY_PH}")
with _cfg_values(GARMIN_EMAIL=_MAIL, GARMIN_PASSWORD=_PW):
    check("R2 ... and e-mail and password are read from the reloaded cfg, as before",
          redact.redact(f"{_MAIL} {_PW} {_KEY}") == f"{_PH_MAIL} {_PH_PW} {_KEY_PH}")

# -- threads: many writers and a reader, the registry is always complete ----------------------------------------------
import sys
import threading

redact.clear_secrets()
_errors = []
_stop = threading.Event()


def _writer(n):
    for i in range(25):
        redact.register_secret(f"thread-{n:02d}-secret-{i:03d}", f"T{n}")


def _reader():
    try:
        while not _stop.is_set():
            _reg = redact._registry
            assert isinstance(_reg, tuple)
            assert all(len(_reg[i][0]) >= len(_reg[i + 1][0]) for i in range(len(_reg) - 1)), "not longest first"
            redact.redact("thread-00-secret-001 text")
    except Exception as exc:      # reported through the check below
        _errors.append(repr(exc))


_rt = threading.Thread(target=_reader)
_rt.start()
_ws = [threading.Thread(target=_writer, args=(n,)) for n in range(8)]
for _w in _ws:
    _w.start()
for _w in _ws:
    _w.join()
_stop.set()
_rt.join()
check("R2 eight threads registering 25 secrets each: all 200 are there, none lost, the reader never saw a broken registry",
      len(redact._registry) == 200 and len({e[0] for e in redact._registry}) == 200 and _errors == [])


class _CountingLock:
    """Stands in for the writer lock and counts how often it is taken (a lost update cannot be forced in a test)."""
    def __init__(self):
        self.entered = 0

    def __enter__(self):
        self.entered += 1
        return self

    def __exit__(self, *exc):
        return False


_real_lock = redact._registry_lock
_counting = _CountingLock()
redact._registry_lock = _counting
try:
    redact.clear_secrets()
    redact.register_secret("lock-test-secret-1", "L")
    redact.register_secret("short", "L")
finally:
    redact._registry_lock = _real_lock
check("R2 the writers (clear_secrets, register_secret) take the lock; a refused value does not need it", _counting.entered == 2)
redact.clear_secrets()

# ══════════════════════════════════════════════════════════════════════════════
#  R3. RedactFilter with registered secrets, exc_text and exc_info
# ══════════════════════════════════════════════════════════════════════════════
section("R3. RedactFilter: registered secrets, traceback")

redact.clear_secrets()
redact.register_secret(_KEY, "PERSONAL_API_KEY")
with _cfg_values(GARMIN_EMAIL=_MAIL, GARMIN_PASSWORD=_PW):
    _f = redact.RedactFilter()
    _r = _rec(f"login {_KEY} {_PW}")
    check("R3 the record text: registered secret and password are redacted, the record passes",
          _f.filter(_r) is True and _r.msg == f"login {_KEY_PH} {_PH_PW}")
    _r = _rec("%s %s", (_KEY, 3))
    _f.filter(_r)
    check("R3 a tuple of arguments", _r.args == (_KEY_PH, 3) and isinstance(_r.args, tuple))
    _r = _rec("%(a)s", ({"a": _KEY},))
    _f.filter(_r)
    check("R3 a dict argument stays a dict", isinstance(_r.args, dict) and _r.args == {"a": _KEY_PH})

    # exc_text that is already there (a handler that formatted the record before)
    _r = _rec("plain")
    _r.exc_text = f"Traceback (most recent call last):\nValueError: bad {_KEY}"
    _f.filter(_r)
    check("R3 exc_text that is set is redacted", _r.exc_text == f"Traceback (most recent call last):\nValueError: bad {_KEY_PH}")

    # exc_info only: rendered, redacted and stored in exc_text; the traceback stays visible
    def _record_with_exc(msg, args=None):
        try:
            raise ValueError(f"upstream refused {_KEY} for {_MAIL}")
        except ValueError:
            return logging.LogRecord("t", logging.ERROR, __file__, 1, msg, args, sys.exc_info())

    _r = _record_with_exc("failed")
    check("R3 before the filter the record has exc_info and no exc_text", _r.exc_info is not None and _r.exc_text is None)
    _f.filter(_r)
    _out = logging.Formatter("%(message)s").format(_r)
    check("R3 exc_info only: the traceback is rendered into exc_text, redacted, and still visible",
          isinstance(_r.exc_text, str) and _KEY not in _r.exc_text and _MAIL not in _r.exc_text
          and "Traceback (most recent call last)" in _r.exc_text and "ValueError: upstream refused" in _r.exc_text
          and f"{_KEY_PH} for {_PH_MAIL}" in _r.exc_text)
    check("R3 a handler that formats the record afterwards shows the redacted traceback, nothing else of the key",
          _KEY not in _out and _MAIL not in _out and _out.startswith("failed\nTraceback"))
    _r = _record_with_exc("again %s", (_KEY,))
    _f.filter(_r)
    check("R3 message, arguments and traceback of one record are all redacted",
          _KEY not in logging.Formatter("%(message)s").format(_r))

    _r = _rec("no traceback")
    _f.filter(_r)
    check("R3 a record without exc_info keeps exc_text None", _r.exc_text is None and _r.exc_info is None)

    try:
        raise KeyError("no secret in here")
    except KeyError:
        _r = logging.LogRecord("t", logging.ERROR, __file__, 1, "x", None, sys.exc_info())
    _f.filter(_r)
    check("R3 a traceback without secrets is shown unchanged",
          _r.exc_text.splitlines()[0] == "Traceback (most recent call last):" and _r.exc_text.splitlines()[-1] == "KeyError: 'no secret in here'")

    _r = logging.LogRecord("t", logging.ERROR, __file__, 1, "x", None, (int, 5, None))
    check("R3 a traceback that cannot be rendered does not stop the record and is not passed on raw",
          _f.filter(_r) is True and _r.exc_text == "(traceback could not be rendered for redaction)")

    # end to end: logger.exception through a file handler with the filter
    _path = _TMPDIR / "redact_exc_e2e.log"
    _path.unlink(missing_ok=True)
    _logger = logging.getLogger("gla_redact_exc_e2e")
    _fh = logging.FileHandler(_path, encoding="utf-8")
    _fh.addFilter(redact.RedactFilter())
    _fh.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    _logger.addHandler(_fh)
    _logger.setLevel(logging.DEBUG)
    _logger.propagate = False
    _disabled = logging.root.manager.disable
    logging.disable(logging.NOTSET)
    try:
        try:
            raise RuntimeError(f"request failed with key {_KEY} for {_MAIL}")
        except RuntimeError:
            _logger.exception("call to %s failed", _KEY)
    finally:
        logging.disable(_disabled)
        _logger.removeHandler(_fh)
        _fh.close()
    _text = _path.read_text(encoding="utf-8")
    check("R3 end to end: logger.exception writes a visible traceback and neither the key nor the address reach the file",
          _KEY not in _text and _MAIL not in _text and "Traceback (most recent call last)" in _text
          and "RuntimeError: request failed with key [PERSONAL_API_KEY] for [GARMIN_EMAIL]" in _text
          and _text.startswith("ERROR call to [PERSONAL_API_KEY] failed"))

redact.clear_secrets()

# ══════════════════════════════════════════════════════════════════════════════
#  R4. register_secret puts the filter on the handlers of the root logger (v1.7.9.2, block P1b)
# ══════════════════════════════════════════════════════════════════════════════
section("R4. register_secret: handlers of the root logger")

import contextlib
import io
from unittest.mock import patch


def _count_filters(handler):
    return sum(1 for f in handler.filters if isinstance(f, redact.RedactFilter))


@contextlib.contextmanager
def _root_clean():
    """The root logger without its handlers and at DEBUG, logging switched on; everything is put back afterwards."""
    root = logging.getLogger()
    saved, level, disabled = list(root.handlers), root.level, logging.root.manager.disable
    for h in saved:
        root.removeHandler(h)
    logging.disable(logging.NOTSET)
    root.setLevel(logging.DEBUG)
    try:
        yield root
    finally:
        for h in list(root.handlers):
            root.removeHandler(h)
        for h in saved:
            root.addHandler(h)
        root.setLevel(level)
        logging.disable(disabled)


def _stream_handler():
    buf = io.StringIO()
    h = logging.StreamHandler(buf)
    h.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    return h, buf


class _OwnFilter(logging.Filter):
    pass


_SECRET = "ROOT-secret-0123456789abcdef"
_SECRET_PH = "[ROOT_SECRET]"

redact.clear_secrets()
with _root_clean() as _root:
    _h_plain, _ = _stream_handler()
    _h_filtered, _ = _stream_handler()
    _own = redact.RedactFilter()
    _h_filtered.addFilter(_own)
    _h_other, _ = _stream_handler()
    _own_filter = _OwnFilter()
    _h_other.addFilter(_own_filter)
    for _h in (_h_plain, _h_filtered, _h_other):
        _root.addHandler(_h)
    _named = logging.getLogger("gla_redact_named_noprop")
    _h_named, _ = _stream_handler()
    _named.addHandler(_h_named)
    _named.propagate = False

    check("R4 before the registration none of the handlers has a RedactFilter except the one that was given one",
          _count_filters(_h_plain) == 0 and _count_filters(_h_filtered) == 1 and _count_filters(_h_other) == 0)
    check("R4 a refused value (7 characters) does not touch any handler",
          redact.register_secret("abcdefg", "X") is False and _count_filters(_h_plain) == 0 and _count_filters(_h_other) == 0)
    check("R4 a value that is not text does not touch any handler",
          redact.register_secret(None, "X") is False and _count_filters(_h_plain) == 0)
    check("R4 register_secret still returns True and registers", redact.register_secret(_SECRET, "ROOT_SECRET") is True and len(redact._registry) == 1)
    check("R4 a root handler without a filter gets exactly one RedactFilter", _count_filters(_h_plain) == 1)
    check("R4 a root handler that has a RedactFilter keeps that one, no second", _count_filters(_h_filtered) == 1 and _own in _h_filtered.filters)
    check("R4 a root handler with another filter keeps it and gets a RedactFilter as well",
          _own_filter in _h_other.filters and _count_filters(_h_other) == 1)
    redact.register_secret(_SECRET + "-2", "ROOT_SECRET_2")
    redact.register_secret(_SECRET, "ROOT_SECRET")
    check("R4 registering again never adds a second filter",
          _count_filters(_h_plain) == 1 and _count_filters(_h_filtered) == 1 and _count_filters(_h_other) == 1)
    check("R4 a handler of a logger that does not propagate to the root is not touched", _count_filters(_h_named) == 0)

    # The filter changes the record in place, so a handler that is reached after a filtered one would see redacted text
    # anyway. For this check the late handler is the only one on the root logger.
    for _h in (_h_plain, _h_filtered, _h_other):
        _root.removeHandler(_h)
    _h_late, _buf_late = _stream_handler()
    _root.addHandler(_h_late)
    check("R4 a handler that is attached AFTER the registration has no filter (documented limit)", _count_filters(_h_late) == 0)
    logging.getLogger("gla_redact_late").error("late %s", _SECRET)
    check("R4 ... and prints the secret (the limit is real, not hidden by something else)", _SECRET in _buf_late.getvalue())
    redact.register_secret(_SECRET, "ROOT_SECRET")
    check("R4 a new registration reaches it (one filter)", _count_filters(_h_late) == 1)
    _named.removeHandler(_h_named)
    _named.propagate = True

redact.clear_secrets()


def _root_output(neutralize):
    """A root handler that exists BEFORE the registration; then a secret is registered and logged in several ways."""
    redact.clear_secrets()
    with _root_clean() as root:
        h, buf = _stream_handler()
        root.addHandler(h)
        ctx = patch.object(redact, "_guard_root_handlers", lambda: None) if neutralize else contextlib.nullcontext()
        with ctx:
            redact.register_secret(_SECRET, "ROOT_SECRET")
        other = logging.getLogger("gla_redact_root_out")
        other.error("plain %s", _SECRET)
        other.error("exception %s", RuntimeError(f"upstream {_SECRET}"))
        other.error(f"f-string {_SECRET}")
        text = buf.getvalue()
    redact.clear_secrets()
    return text


_out = _root_output(False)
check("R4 end to end: a console-style handler that existed before the registration never prints the secret (message, argument, exception argument)",
      _SECRET not in _out and _out.count(_SECRET_PH) == 3)
_leak = _root_output(True)
check("R4 counter-test: with the root-handler protection switched off the same handler prints the secret (all three lines)",
      _leak.count(_SECRET) == 3 and _SECRET_PH not in _leak)


class _FlagLock:
    """A lock that knows whether it is currently held."""
    def __init__(self):
        self.inside = False
        self.entered = 0

    def __enter__(self):
        self.inside = True
        self.entered += 1
        return self

    def __exit__(self, *exc):
        self.inside = False
        return False


_flag = _FlagLock()
_seen = []
_real_lock, _real_guard = redact._registry_lock, redact._guard_root_handlers
redact._registry_lock = _flag
redact._guard_root_handlers = lambda: (_seen.append(_flag.inside), _real_guard())[1]
try:
    redact.clear_secrets()
    redact.register_secret("flag-lock-secret-1", "F")
finally:
    redact._registry_lock = _real_lock
    redact._guard_root_handlers = _real_guard
check("R4 the handlers are guarded outside of the registry lock (the lock is taken exactly twice: clear_secrets and register_secret)",
      _seen == [False] and _flag.entered == 2 and _flag.inside is False)
redact.clear_secrets()

# ══════════════════════════════════════════════════════════════════════════════
#  R5. RedactFilter: exception objects as arguments (v1.7.9.2, block P1b)
# ══════════════════════════════════════════════════════════════════════════════
section("R5. RedactFilter: exception objects as arguments")

redact.clear_secrets()
redact.register_secret(_KEY, "PERSONAL_API_KEY")
with _cfg_values(GARMIN_EMAIL=_MAIL, GARMIN_PASSWORD=_PW):
    _f = redact.RedactFilter()
    _exc = RuntimeError(f"upstream refused {_KEY}")
    _r = _rec("failed: %s", (_exc,))
    _f.filter(_r)
    check("R5 an exception in a tuple of arguments is replaced by its redacted text",
          _r.args == (f"upstream refused {_KEY_PH}",) and isinstance(_r.args[0], str) and _r.getMessage() == f"failed: upstream refused {_KEY_PH}")
    check("R5 the exception object itself is not changed", _exc.args == (f"upstream refused {_KEY}",))
    _r = _rec("failed: %r", (RuntimeError(f"upstream refused {_KEY}"),))
    _f.filter(_r)
    check("R5 %r: the secret is gone as well (the replacement is text, so %r shows it quoted)",
          _KEY not in _r.getMessage() and _KEY_PH in _r.getMessage())
    _r = _rec("%(e)s and %(n)s", ({"e": ValueError(f"bad {_KEY}"), "n": 3},))
    _f.filter(_r)
    check("R5 an exception in a dict argument: replaced, the dict stays a dict, other values stay",
          isinstance(_r.args, dict) and _r.args == {"e": f"bad {_KEY_PH}", "n": 3} and _KEY not in _r.getMessage())

    _plain = RuntimeError("nothing to hide here")
    _r = _rec("failed: %s", (_plain,))
    _f.filter(_r)
    check("R5 an exception whose text the redaction does not change stays the same object", _r.args[0] is _plain)
    _plain2 = ValueError("also fine")
    _r = _rec("%(e)s", ({"e": _plain2},))
    _f.filter(_r)
    check("R5 ... in a dict argument too", _r.args["e"] is _plain2)

    _r = _rec("%s %s %s %s", (_KEY, 42, RuntimeError(f"x {_PW}"), None))
    _f.filter(_r)
    check("R5 a mix: text, number, exception (with the password) and None in one tuple",
          _r.args == (_KEY_PH, 42, f"x {_PH_PW}", None))
    _r = _rec("%s", (ValueError(f"mail {_MAIL}"),))
    _f.filter(_r)
    check("R5 the e-mail address in an exception argument is replaced too", _r.args == (f"mail {_PH_MAIL}",))

    class _BadStr(Exception):
        def __str__(self):
            raise RuntimeError(f"str failed {_KEY}")

    _bad = _BadStr("x")
    _r = _rec("failed: %s", (_bad,))
    _ok = _f.filter(_r)
    check("R5 an exception whose str() raises: the filter does not raise, lets the record through and keeps the object",
          _ok is True and _r.args[0] is _bad)
    _r = _rec("%(e)s", ({"e": _bad},))
    check("R5 ... in a dict argument too", _f.filter(_r) is True and _r.args["e"] is _bad)

    _ki = KeyboardInterrupt(f"stopped with {_KEY}")
    _r = _rec("%s", (_ki,))
    _f.filter(_r)
    check("R5 a BaseException that is not an Exception (KeyboardInterrupt) is replaced as well", _r.args == (f"stopped with {_KEY_PH}",))

    class _Thing:
        def __str__(self):
            return f"thing {_KEY}"

    _thing = _Thing()
    _r = _rec("%s", (_thing,))
    _f.filter(_r)
    check("R5 Ist-Stand: an object that is not an exception is not touched (only text and exceptions are)", _r.args[0] is _thing)

    _exc2 = ValueError(_KEY)
    _r = _rec(_exc2, None)
    check("R5 a record.msg that is an exception object stays untouched", _f.filter(_r) is True and _r.msg is _exc2)

    # end to end through a real handler with the filter, and the same without it
    def _e2e(with_filter):
        _lg = logging.getLogger("gla_redact_r5_e2e")
        _h, _buf = _stream_handler()
        if with_filter:
            _h.addFilter(redact.RedactFilter())
        _lg.addHandler(_h)
        _lg.setLevel(logging.DEBUG)
        _lg.propagate = False
        _old = logging.root.manager.disable
        logging.disable(logging.NOTSET)
        try:
            _lg.error("call failed: %s", RuntimeError(f"upstream refused {_KEY}"))
            _lg.error("dict: %(e)s", {"e": OSError(f"reset {_KEY}")})
        finally:
            logging.disable(_old)
            _lg.removeHandler(_h)
        return _buf.getvalue()

    _with = _e2e(True)
    check("R5 end to end: log.error('%s', exception) through a handler with the filter never prints the key",
          _KEY not in _with and _with.count(_KEY_PH) == 2)
    _without = _e2e(False)
    check("R5 counter-test: the same lines through a handler without the filter print the key", _without.count(_KEY) == 2)

redact.clear_secrets()

summary()
