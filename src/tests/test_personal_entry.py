#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_personal_entry.py — garmin_personal_entry (the entry point of the Personal API run, v1.7.9.7, block P6e-1)

Run from the project folder:
    python tests/test_personal_entry.py

main() sets up the console logging, opens the session log, calls run_personal() and ends with the exit code of the run. No network,
no real key, no real keyring (a trap stands in for it): run_personal() is replaced by a scripted stand-in for most of the checks and
runs for real in three (an empty date range, a lock held by another run, a refused setting). Everything runs in an isolated temp
folder. Shared setup lives in gla_testenv.py.
"""

import contextlib
import io
import logging
import os
import shutil
import subprocess
import sys
import types
from datetime import date, datetime, timedelta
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

import garmin_personal_entry as entry  # noqa: E402
import garmin_personal_lock as plock  # noqa: E402
import garmin_personal_orchestrator as orch  # noqa: E402
import garmin_personal_writer as pw  # noqa: E402
import garmin_redact as redact  # noqa: E402

TODAY = date.today()
KEY = "SECRET-KEY-PE-1c9d7a41"
MAIL = "reader@example.test"
GARMIN_DIR = Path(__file__).resolve().parent.parent / "garmin"


def D(age):
    return (TODAY - timedelta(days=age)).isoformat()


def _result(**kw):
    r = orch._new_result()
    r.update(kw)
    return r


def _stand_in(result, effect=None):
    """(function, box): a run_personal() that returns `result` after `effect()`; box.calls holds the stop_events it got."""
    box = types.SimpleNamespace(calls=[])

    def run_personal(stop_event=None):
        box.calls.append(stop_event)
        if effect is not None:
            effect()
        return result
    return run_personal, box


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


def _session_files():
    return sorted(cfg.LOG_RECENT_DIR.glob("*.log")) if cfg.LOG_RECENT_DIR.exists() else []


def _fail_files():
    return sorted(cfg.LOG_FAIL_DIR.glob("*.log")) if cfg.LOG_FAIL_DIR.exists() else []


def _call(run=None, stop_event=None, pre_handler=None):
    """Runs entry.main(stop_event) once, with run_personal() replaced by `run` when given. Returns what the run left behind:
    ret (what main() returned, None if it raised), caught (the BaseException or None), exit (its code), console (stderr text),
    sessions, fails (their paths), text (the session text), file_handlers (FileHandlers left on the root logger)."""
    err = io.StringIO()
    caught = None
    ret = None
    root = logging.getLogger()
    with _logging_on(), contextlib.redirect_stderr(err):
        before = list(root.handlers)
        if pre_handler is not None:
            root.addHandler(pre_handler)
            before.append(pre_handler)
        try:
            if run is None:
                ret = entry.main(stop_event)
            else:
                with patch.object(entry.orch, "run_personal", run):
                    ret = entry.main(stop_event)
        except BaseException as e:  # noqa: BLE001
            caught = e
        left = [h for h in root.handlers if h not in before and isinstance(h, logging.FileHandler)]
        for h in left:
            h.flush()
    sessions = _session_files()
    return types.SimpleNamespace(
        ret=ret, caught=caught, exit=getattr(caught, "code", None) if isinstance(caught, SystemExit) else None,
        console=err.getvalue(), sessions=sessions, fails=_fail_files(),
        text="\n".join(p.read_text(encoding="utf-8") for p in sessions), file_handlers=left)


def _fresh():
    for p in (cfg.PERSONAL_DIR, cfg.LOG_RECENT_DIR, cfg.LOG_FAIL_DIR):
        shutil.rmtree(p, ignore_errors=True)
    if cfg.QUALITY_LOG_FILE.exists():
        cfg.QUALITY_LOG_FILE.unlink()


def _range_empty():
    """A date range whose start is after its end: run_personal() ends with exit 0 and fetches nothing."""
    return _cfg_values(SYNC_MODE="range", SYNC_FROM=D(1), SYNC_TO=D(3), MAX_DAYS_PER_SESSION=30, SYNC_DATES=[])


def _no_api():
    def boom(*a, **k):
        raise AssertionError("a PersonalApi was made")
    return patch.object(orch.papi, "PersonalApi", boom)


def _no_backup():
    return patch.object(orch.bkp, "backup_all", lambda should_stop=None: {"ok": True, "stopped": False})


with _isolated_log_env("personal_entry") as base, _cfg_values(
        PERSONAL_DIR=base / "personal", PERSONAL_RAW_DIR=base / "personal" / "raw",
        PERSONAL_SOURCE_DIR=base / "personal" / "source",
        LOG_RECENT_DIR=base / "log" / "recent", LOG_FAIL_DIR=base / "log" / "fail",
        SESSION_LOG_PREFIX="garmin", LOG_RECENT_MAX=30, LOG_LEVEL="INFO"):

    # ══════════════════════════════════════════════════════════════════════════
    section("P6e-1.E1 shape, and what importing it pulls in")
    check("main() takes an optional stop_event", entry.main.__code__.co_varnames[:1] == ("stop_event",)
          and entry.main.__defaults__ == (None,))
    code = ("import sys; sys.path.insert(0, sys.argv[1]); import logging; n = len(logging.getLogger().handlers);"
            "import garmin_personal_entry;"
            "print(n == len(logging.getLogger().handlers), sorted(m for m in "
            "('garmin_api', 'garminconnect', 'keyring', 'garmin_collector') if m in sys.modules))")
    out = subprocess.run([sys.executable, "-I", "-c", code, str(GARMIN_DIR)], capture_output=True, text=True, encoding="utf-8")
    check("a fresh interpreter imports it without Build A's modules, the collector or keyring, and adds no log handler",
          out.returncode == 0 and out.stdout.strip() == "True []")

    # ══════════════════════════════════════════════════════════════════════════
    section("P6e-1.E2 a real run: an empty date range ends normally")
    _fresh()
    with _range_empty(), _no_api(), _no_backup():
        r = _call()
    check("main() returns (no SystemExit) for exit code 0", r.caught is None)
    check("one session file in log/recent, named garmin_<date>_<time>.log", len(r.sessions) == 1 and r.sessions[0].name.startswith("garmin_"))
    check("it holds the reason of the empty run and the closing line of the entry",
          "date range is empty" in r.text and "Personal run finished: exit code 0, reason none" in r.text)
    check("the console shows the same lines", "Personal run finished: exit code 0, reason none" in r.console)
    check("a clean run leaves no copy in log/fail", r.fails == [])
    check("the session file is closed and its handler is off the root logger", r.file_handlers == [])

    # ══════════════════════════════════════════════════════════════════════════
    section("P6e-1.E3 a real run: a lock held by another run (exit 1, reason locked)")
    _fresh()
    with _range_empty(), _no_api(), _no_backup(), plock.try_lock(pw.lock_path()):
        r = _call()
    check("SystemExit(1)", isinstance(r.caught, SystemExit) and r.exit == 1)
    check("the fixed text and the reason are in the session file", "Another Personal run" in r.text and "exit code 1, reason locked" in r.text)
    check("an exit code other than 0 is copied to log/fail", [p.name for p in r.fails] == [p.name for p in r.sessions] and len(r.fails) == 1)
    check("the copy has the content of the session file", r.fails[0].read_text(encoding="utf-8") == r.sessions[0].read_text(encoding="utf-8"))
    check("the handler is off the root logger", r.file_handlers == [])

    # ══════════════════════════════════════════════════════════════════════════
    section("P6e-1.E4 a real run: a refused setting (exit 1, reason config), nothing else is made")
    _fresh()
    with _cfg_values(SYNC_DATES=[D(2)], SYNC_MODE="recent", MAX_DAYS_PER_SESSION=30), _no_api(), _no_backup():
        r = _call()
    check("SystemExit(1) with the reason config", r.exit == 1 and "exit code 1, reason config" in r.text)
    check("log/fail has the copy", len(r.fails) == 1)
    check("no Personal folder and no lock file were made", not cfg.PERSONAL_DIR.exists())

    # ══════════════════════════════════════════════════════════════════════════
    section("P6e-1.E5 the exit codes of the run are the exit codes of the script")
    for code_, reason in ((1, "config"), (2, "key"), (3, "outage")):
        _fresh()
        run, box = _stand_in(_result(exit_code=code_, stop_reason=reason))
        r = _call(run)
        check(f"exit code {code_}: SystemExit({code_})", isinstance(r.caught, SystemExit) and r.exit == code_)
        check(f"exit code {code_}: the line names the code and the reason ({reason})",
              f"Personal run finished: exit code {code_}, reason {reason}" in r.text)
        check(f"exit code {code_}: the session file is copied to log/fail", len(r.fails) == 1)
        check(f"exit code {code_}: the handler is off the root logger", r.file_handlers == [])
    for label, kw, copied in (("clean", {}, False), ("had_errors", {"had_errors": True}, True),
                              ("had_incomplete", {"had_incomplete": True}, True)):
        _fresh()
        run, box = _stand_in(_result(**kw))
        r = _call(run)
        check(f"exit code 0, {label}: returns normally", r.caught is None)
        check(f"exit code 0, {label}: the copy in log/fail {'exists' if copied else 'does not exist'}", (len(r.fails) == 1) == copied)
        check(f"exit code 0, {label}: the session file is closed", r.file_handlers == [])
    _fresh()
    run, box = _stand_in(_result(exit_code=0, stop_reason="user"))
    r = _call(run)
    check("a stop by the user (exit 0, reason user) returns normally and is named", r.caught is None and "reason user" in r.text)

    # ══════════════════════════════════════════════════════════════════════════
    section("P6e-1.E6 the stop_event reaches run_personal; an exception ends the session log properly")
    _fresh()
    ev = object()
    run, box = _stand_in(_result())
    _call(run, stop_event=ev)
    check("the stop_event is handed on as it is", box.calls == [ev])
    _fresh()
    run, box = _stand_in(_result())
    _call(run)
    check("no stop_event is None", box.calls == [None])

    for exc in (KeyboardInterrupt(), RuntimeError("an Exception that run_personal should never raise")):
        _fresh()

        def _raise(exc=exc):
            raise exc
        run, box = _stand_in(_result(), effect=_raise)
        r = _call(run)
        check(f"{type(exc).__name__} from run_personal: it goes on upwards unchanged", r.caught is exc)
        check(f"{type(exc).__name__}: the session file is closed and its handler is off the root logger", r.file_handlers == [])
        check(f"{type(exc).__name__}: the session file is copied to log/fail (no result is an error)", len(r.fails) == 1)
        check(f"{type(exc).__name__}: the file says so with the type only, not with the text of the exception",
              f"The Personal run ended without a result ({type(exc).__name__})" in r.text and "should never raise" not in r.text)
        check(f"{type(exc).__name__}: the copy in log/fail has that line too", "ended without a result" in r.fails[0].read_text(encoding="utf-8"))

    # ══════════════════════════════════════════════════════════════════════════
    section("P6e-1.E7 no session log, no run")
    _fresh()
    base.mkdir(parents=True, exist_ok=True)
    (base / "blocker").write_text("a file", encoding="utf-8")
    run, box = _stand_in(_result())
    with _cfg_values(LOG_RECENT_DIR=base / "blocker" / "recent", LOG_FAIL_DIR=base / "blocker" / "fail"), _no_api():
        r = _call(run)
    check("SystemExit(1)", r.exit == 1)
    check("run_personal() was not called", box.calls == [])
    check("the console names what happened with the exception type and no path",
          "did not start: the session log could not be made (" in r.console and "garmin_test_" not in r.console and "blocker" not in r.console)
    check("no handler was left on the root logger", r.file_handlers == [])

    # ══════════════════════════════════════════════════════════════════════════
    section("P6e-1.E8 secrets are masked in the file and on the console")
    _fresh()
    mails = []

    def _leak():
        redact.register_secret(KEY, "PE1_KEY")
        lg = logging.getLogger("p6e1.entry")
        lg.error(f"the key is {KEY}")
        lg.error("as an argument: %s", KEY)
        lg.error(f"the mail is {MAIL}")
        mails.append(1)
    run, box = _stand_in(_result(), effect=_leak)
    try:
        with _cfg_values(GARMIN_EMAIL=MAIL):
            r = _call(run)
    finally:
        redact.clear_secrets()
    check("the leak ran", mails == [1])
    check("the key is not in the session file", KEY not in r.text and "[PE1_KEY]" in r.text)
    check("the key is not on the console", KEY not in r.console and "[PE1_KEY]" in r.console)
    check("GARMIN_EMAIL (not a registered secret) is masked in the session file: the file handler has its own filter",
          MAIL not in r.text and "[GARMIN_EMAIL]" in r.text)
    check("GARMIN_EMAIL is masked on the console: the console handler gets a filter", MAIL not in r.console and "[GARMIN_EMAIL]" in r.console)

    _fresh()
    stream = io.StringIO()
    pre = logging.StreamHandler(stream)                       # a handler the app made before the entry ran (basicConfig then does nothing)
    run, box = _stand_in(_result(), effect=lambda: logging.getLogger("p6e1.entry").error(f"the mail is {MAIL}"))
    with _cfg_values(GARMIN_EMAIL=MAIL):
        r = _call(run, pre_handler=pre)
    check("a handler that was there before gets the filter too", MAIL not in stream.getvalue() and "[GARMIN_EMAIL]" in stream.getvalue())

    # ══════════════════════════════════════════════════════════════════════════
    section("P6e-1.E9 prefix and clean-up come from the settings")
    _fresh()
    cfg.LOG_RECENT_DIR.mkdir(parents=True)
    for i in range(12):
        p = cfg.LOG_RECENT_DIR / f"daily_2020-01-01_{i:06d}.log"
        p.write_text("old", encoding="utf-8")
        t = datetime.now().timestamp() - 5000 + i
        os.utime(p, (t, t))
    keep_other = cfg.LOG_RECENT_DIR / "garmin_untouched.log"
    keep_other.write_text("other prefix", encoding="utf-8")
    run, box = _stand_in(_result())
    with _cfg_values(SESSION_LOG_PREFIX="daily", LOG_RECENT_MAX=5):
        r = _call(run)
    daily = sorted(p.name for p in cfg.LOG_RECENT_DIR.glob("daily_*.log"))
    new = [n for n in daily if not n.startswith("daily_2020-01-01_")]
    check("the new file has the prefix of the settings", len(new) == 1)
    check("only LOG_RECENT_MAX files of this prefix stay: this run's file and the newest four",
          set(daily) == set(new) | {f"daily_2020-01-01_{i:06d}.log" for i in range(8, 12)})
    check("a file of another prefix is not touched", keep_other.exists())

    # ══════════════════════════════════════════════════════════════════════════
    section("P6e-1.E10 the log level of the settings sets the console")
    _fresh()
    run, box = _stand_in(_result(), effect=lambda: logging.getLogger("p6e1.entry").info("an info line"))
    r = _call(run)
    check("INFO: an info line is on the console and in the file", "an info line" in r.console and "an info line" in r.text)

    # ══════════════════════════════════════════════════════════════════════════
    section("P6e-3a.F1 main() hands back the two flags of a run that ended with exit code 0")
    _MARK = "MESSAGE-MARKER-6e3a-not-a-value"
    for label, kw, want in (
            ("a clean run", {}, (False, False)),
            ("had_errors", {"had_errors": True}, (True, False)),
            ("had_incomplete", {"had_incomplete": True}, (False, True)),
            ("both", {"had_errors": True, "had_incomplete": True}, (True, True))):
        _fresh()
        run, box = _stand_in(_result(message=_MARK, processed=7, stored=5, **kw))
        r = _call(run)
        check(f"{label}: main() returns normally with the two flags as they are in the result",
              r.caught is None and r.ret == {"had_errors": want[0], "had_incomplete": want[1]})
        check(f"{label}: a dict with exactly the keys had_errors and had_incomplete, both of type bool",
              isinstance(r.ret, dict) and list(r.ret) == ["had_errors", "had_incomplete"] and all(type(v) is bool for v in r.ret.values()))
        check(f"{label}: nothing of the result's text or counts is in the return value", _MARK not in repr(r.ret) and "7" not in repr(r.ret))
    _fresh()
    run, box = _stand_in(_result(had_errors=1, had_incomplete="yes"))
    r = _call(run)
    check("values that are only truthy come back as real bools", r.ret == {"had_errors": True, "had_incomplete": True}
          and all(type(v) is bool for v in r.ret.values()))
    for code, reason in ((1, "locked"), (2, "key"), (3, "outage")):
        _fresh()
        run, box = _stand_in(_result(exit_code=code, stop_reason=reason, had_errors=True, had_incomplete=True))
        r = _call(run)
        check(f"exit code {code}: SystemExit({code}) and no return value", isinstance(r.caught, SystemExit) and r.exit == code and r.ret is None)
    _fresh()
    run, box = _stand_in(_result(), effect=lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    r = _call(run)
    check("an exception out of run_personal() goes on upwards, no return value", isinstance(r.caught, RuntimeError) and r.ret is None)
    _fresh()
    with _range_empty(), _no_api(), _no_backup():
        r = _call()
    check("a real run with an empty date range returns both flags False", r.caught is None and r.ret == {"had_errors": False, "had_incomplete": False})

section("P6e-1.E11 the real keyring was never touched")
check("no use of keyring in the whole run", KEYRING_USED == [])

summary()
