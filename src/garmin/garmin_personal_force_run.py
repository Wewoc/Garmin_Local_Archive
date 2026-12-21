#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
garmin_personal_force_run.py — the flow of the Personal Force-Refetch (v1.7.9.7, block P6f-1)

The part between the library (garmin_personal_force: preview() and commit(), they know no access and no log) and the dialogs of
the app (P6f-2): the access, the session log, the lines for the progress dialog, the stop and the fixed texts. No Qt, no
thread: it is synchronous, the caller (the app) runs it in a thread (the preview) or in the GUI thread (the commit).
app/outputs/force_refetch_personal.py calls it (block P6f-2).

    out = run_preview(days, should_stop=None, on_line=None, today=None)
    out = run_commit(results, confirmed, on_line=None)

Precondition (decision H6): garmin_config must point at the archive (in the GUI process: app/archive_env.apply_base_dir, before
the call). The folders of the session log, the silo, the lock, the summary and the quality log are read when the call runs, not
when this module is imported. Without it the session log is made under ~/local_archive and the commit writes into the default
archive (a silent failure that no check in this module can see).

run_preview(days, should_stop, on_line, today) -> {"ok": bool, "results": list, "stop_reason": None | "user" | "key" |
"rate_limit" | "auth" | "budget" | "stop" | "connect" | "log" | "busy" | "error", "message": a fixed text}
    1. Arguments that cannot be right (days no list or tuple, should_stop or on_line not callable, today no date): nothing is
       made, ok False, stop_reason "error". An empty list of days: ok True, nothing is made (no session file, no access).
    2. One session at a time (decision H3): while another run_preview or run_commit of this process is open, the call does
       nothing and returns ok False, stop_reason "busy". The level of the root logger is shared state; two overlapping
       sessions would put it back wrongly. The caller still has to keep its button from starting a second one.
    3. The session (see below). If its log cannot be made, nothing is fetched and no access is built: ok False, stop_reason "log".
    4. PersonalApi(max_calls=orchestrator.call_budget(len(days))) and connect(). A stop error of the access module ends the
       preview with its word (the fixed text of the error is the message), any other error of connect() is "connect".
    5. pforce.preview(api, days, should_stop, today). Its results (the entries with `_responses` and `_raw`, health data) go to the
       caller unchanged for run_commit(); they are never logged and never put into a message.
    6. api.close() in every case, then the session is closed. ok is True without a stop reason and for a stop by the user ("user":
       the days fetched so far are the result, and the log is not copied to log/fail); every other stop reason is ok False (the
       results of the days before it stay).

run_commit(results, confirmed, on_line) -> {"ok": bool, "results": [...], "finish": {...} | None, "lines": [text], "message": text}
    pforce.commit(results, confirmed) in its own session (the dialog of the user lies between the two phases, so a session never
    stays open over it). "lines" holds one fixed line per day and one for the reason of the finish; the same lines are logged
    (the session file and on_line get them, too). ok is False when a day ended in a failure state (no_snapshot, log_not_usable,
    locked, write_failed, summary_failed, error, or a word this module does not know) or the finish has any reason other than
    "incomplete" (locked, lock_unavailable, log_not_usable, save_failed, error, or one this module does not know);
    "incomplete" (a written day got no mark) is ok True with a warning line and its message. A confirmed day
    that was not written (kept, not_writable, not_in_preview) is no failure, but the message names the number. If the finish did
    not save (save_failed, log_not_usable) the days stay written and their mark is missing: this module has no way to run
    finish_days again; the message says so. Arguments that cannot be right (a ValueError of the library, before anything was
    written): ok False, nothing written. A session log that cannot be made: nothing is written. An exception of the library: ok False,
    results empty and the message says that the state of the days is unknown (it may have written before it failed).

The session (one per phase; the prefix SESSION_LOG_PREFIX "personal_force", so that the clean-up of the Personal run's and of Build
A's session logs never touches them): garmin_session_log.start(), then a line handler with a RedactFilter on the root logger that
gives every line to on_line (the format of the console), the root level raised to INFO when it stands higher. At the end, in
every case (also for an exception and for a KeyboardInterrupt): api.close(), the line handler and the level are put back and the
session log is closed (copied to log/fail with errors or incomplete days). No handler of the app is removed or changed. An
exception of on_line is swallowed (a callback must not stop a run) and counted; a line logged from inside on_line does not reach
it again; one line with the number and the type of the first exception is logged at the end.

What never leaves this module as text of its own: the key and the token (PersonalApi reads the key itself and registers the key in
its constructor and the token in connect() with garmin_redact; this module imports neither the key module nor keyring), the
answers of Garmin and the raw days (`_responses`, `_raw`), an error text that is not fixed (only the type of an exception is
logged, the texts of PersonalStopError and PersonalApiError are fixed texts of the access module). Limits: the lines of the
libraries go to on_line and into the session file as they are, and some of them name an error text or a path with the user name
(garmin_writer, garmin_personal_writer, garmin_force_refetch log `{e}`; old code, not changed here). No key can stand in them (the
RedactFilter), a value of a day is not expected. The key is a Python string in the memory of the process while PersonalApi lives and
in garmin_redact's registry for the life of the process; close() frees the session, it cannot wipe the strings. on_line gets every
line of the root logger while the session is open, also the lines of other threads of the app, and it is called while the handler
lock is held: on_line must not block (hand the line on to the GUI thread through a queue, never wait for it). Import this module under
one name only (two names would give two session locks). The commit does not wait for the
lock of the Personal store: another run (or Force-Refetch) active means "locked", nothing written (see garmin_personal_force).
"""

import logging
import threading
from datetime import date, datetime

import garmin_config as cfg
import garmin_personal_api as papi
import garmin_personal_force as pforce
import garmin_personal_orchestrator as orch
import garmin_redact as redact
import garmin_session_log as session_log

log = logging.getLogger(__name__)

SESSION_LOG_PREFIX = "personal_force"

STOP_USER = "user"
STOP_CONNECT = "connect"
STOP_LOG = "log"
STOP_BUSY = "busy"
STOP_ERROR = "error"

_ACTIVE = threading.Lock()                                   # one session at a time (H3); taken without waiting

_TXT_BAD_PREVIEW_ARGS = ("The preview did not start: days must be a list of texts, should_stop and on_line must be callable "
                         "or None, today a date or None")
_TXT_BAD_COMMIT_ARGS = "The commit did not start: the results or the confirmed days are not valid; nothing was written"
_TXT_BAD_ON_LINE = "The commit did not start: on_line must be callable or None; nothing was written"
_TXT_BUSY = "Another step of the Force-Refetch is running in this program; nothing was started"
_TXT_NO_LOG = "The Force-Refetch did not start: the session log could not be made ({kind})"
_TXT_CONNECT = "The preview could not connect ({kind})"
_TXT_PREVIEW_ERROR = "The preview failed ({kind})"
_TXT_COMMIT_UNKNOWN = "The commit failed ({kind}); the state of the days is unknown, run the preview again"
_TXT_NOTHING = "Nothing to fetch"
_TXT_PREVIEW_DONE = "Preview finished: {n} day(s) fetched, {w} of them writable"
_TXT_PREVIEW_USER = "Stopped by the user after {n} day(s)"
_TXT_STOP = {
    "key": "The Personal API key is missing, unusable or was rejected; the preview stopped",
    "rate_limit": "Garmin answered HTTP 429 (rate limit); the preview stopped",
    "auth": "Garmin rejected the Personal API token even after a renewal; the preview stopped",
    "budget": "The call budget of the preview is used up; the preview stopped",
    "stop": "The access module stopped the preview",
}
_TXT_COMMIT_DONE = "Commit finished: {n} day(s) written"
_TXT_COMMIT_PROBLEMS = "Commit finished with problems: {n} day(s) written, {m} day(s) failed"
_TXT_SKIPPED = "; {k} confirmed day(s) not written"
_TXT_FINISH = {
    "locked": "Another Personal run or Force-Refetch is writing the Personal store; nothing was written (try again later)",
    "lock_unavailable": "The lock against a second Personal run could not be taken; nothing was written",
    "log_not_usable": "The quality log is not usable: no day was written, or the days written have no mark yet",
    "save_failed": "The quality log could not be saved; the days stay written, their marks are missing",
    "error": "The quality log could not be updated; the days stay written, their marks are missing",
    "incomplete": "Not every written day got its mark in the quality log",
}
_TXT_OUTCOME = {
    "committed": "written",
    "rejected": "not written (not confirmed)",
    "not_writable": "not written (not writable)",
    "not_in_preview": "not written (not in the preview)",
    "kept": "not written (a newer schema is stored)",
    "no_snapshot": "not written (the safety copy could not be made)",
    "log_not_usable": "not written (the quality log is not usable)",
    "locked": "not written (another Personal run is active)",
    "write_failed": "not written (the store refused the day)",
    "summary_failed": "failed (the summary could not be rebuilt)",
    "error": "failed (an error of the day)",
}
_TXT_COUNTER = "written; the counter of empty answers could not be updated"
_TXT_UNKNOWN_OUTCOME = "unknown outcome"
_TXT_BAD_DAY = "(not a day)"
_TXT_CALLBACK = "The line callback failed {n} time(s) ({kind})"

_FAIL_OUTCOMES = frozenset(("no_snapshot", "log_not_usable", "locked", "write_failed", "summary_failed", "error"))
_OK_FINISH = frozenset((None, "incomplete"))                   # every other reason of the finish (also an unknown one) is a failure
_SKIPPED_OUTCOMES = frozenset(("kept", "not_writable", "not_in_preview"))


# ══════════════════════════════════════════════════════════════════════════════
#  The session
# ══════════════════════════════════════════════════════════════════════════════

class _LineHandler(logging.Handler):
    """Gives every record of the root logger, masked and formatted like the console, to on_line."""

    def __init__(self, on_line):
        super().__init__(level=logging.INFO)
        self._on_line = on_line
        self._busy = False
        self.failures = 0
        self.first_failure = None
        self.addFilter(redact.RedactFilter())
        self.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", datefmt="%Y-%m-%d %H:%M:%S"))

    def emit(self, record):
        if self._busy:                                       # a line logged from inside on_line must not call it again
            return
        self._busy = True
        try:
            self._on_line(self.format(record))
        except Exception as e:                               # noqa: BLE001 — a callback must not stop a run; the type is logged at the end
            self.failures += 1
            if self.first_failure is None:
                self.first_failure = type(e).__name__
        finally:
            self._busy = False


class _Session:
    """The session log and the line handler of one phase. open() may raise (the session log); close() raises nothing."""

    def __init__(self, on_line):
        self._on_line = on_line
        self._sl = None
        self._handler = None
        self._old_level = None

    def open(self) -> None:
        self._sl = session_log.start(cfg.LOG_RECENT_DIR, cfg.LOG_FAIL_DIR, SESSION_LOG_PREFIX)
        try:
            root = logging.getLogger()
            if root.level > logging.INFO:
                self._old_level = root.level
                root.setLevel(logging.INFO)
            if self._on_line is not None:
                self._handler = _LineHandler(self._on_line)
                root.addHandler(self._handler)
        except BaseException:                                # the session log is open: put everything back before the error goes on
            self.close(True, False)
            raise

    def close(self, had_errors: bool, had_incomplete: bool) -> None:
        root = logging.getLogger()
        handler, self._handler = self._handler, None
        if handler is not None:
            root.removeHandler(handler)
            if handler.failures:
                log.warning(f"  {_TXT_CALLBACK.format(n=handler.failures, kind=handler.first_failure)}")
            handler.close()
        if self._old_level is not None:
            root.setLevel(self._old_level)
            self._old_level = None
        sl, self._sl = self._sl, None
        if sl is not None:
            sl.close(had_errors=had_errors, had_incomplete=had_incomplete, keep=cfg.LOG_RECENT_MAX)


# ══════════════════════════════════════════════════════════════════════════════
#  Helpers
# ══════════════════════════════════════════════════════════════════════════════

def _close_api(api) -> None:
    if api is None:
        return
    try:
        api.close()
    except Exception as e:                                   # noqa: BLE001
        log.warning(f"  Closing the connection failed ({type(e).__name__})")


def _open_access(day_count: int):
    """(api, stop_reason, message). api is None only when PersonalApi() itself failed; a failed connect() hands the api back so that
    the caller closes it. stop_reason None means connected."""
    api = None
    try:
        api = papi.PersonalApi(max_calls=orch.call_budget(day_count))
        api.connect()
    except papi.PersonalStopError as e:                      # the text is fixed (a key problem, 401, 429, budget)
        log.warning(f"  Personal Force-Refetch stopped: {e}")
        return api, pforce._stop_reason(e), redact.redact(str(e))   # noqa: SLF001 — the one mapping of the stop words
    except papi.PersonalApiError as e:                       # a request error of the token exchange: its text is fixed
        log.error(f"  Personal Force-Refetch could not connect: {e}")
        return api, STOP_CONNECT, _TXT_CONNECT.format(kind=redact.redact(str(e)))
    except Exception as e:                                   # noqa: BLE001
        log.error(f"  Personal Force-Refetch could not connect ({type(e).__name__})")
        return api, STOP_CONNECT, _TXT_CONNECT.format(kind=type(e).__name__)
    return api, None, ""


def _preview_args_ok(days, should_stop, on_line, today) -> bool:
    if not isinstance(days, (list, tuple)):
        return False
    if should_stop is not None and not callable(should_stop):
        return False
    if on_line is not None and not callable(on_line):
        return False
    return today is None or (isinstance(today, date) and not isinstance(today, datetime))


def _day_text(value) -> str:
    """The day of an entry as it may stand in a line: only a real calendar day YYYY-MM-DD, otherwise a fixed text."""
    if isinstance(value, str):
        try:
            if date.fromisoformat(value).isoformat() == value:
                return value
        except ValueError:
            pass
    return _TXT_BAD_DAY


def _commit_lines(res: dict) -> list:
    """The fixed lines of a commit as (text, severe) pairs: one per day, one for the reason of the finish (always severe)."""
    pairs = []
    for entry in res["results"]:
        word = entry.get("outcome")
        text = _TXT_OUTCOME.get(word, _TXT_UNKNOWN_OUTCOME)
        severe = word in _FAIL_OUTCOMES or word not in _TXT_OUTCOME
        if word == "committed" and entry.get("counter_unwritable"):
            text, severe = _TXT_COUNTER, True
        pairs.append((f"{_day_text(entry.get('date'))}: {text}", severe))
    reason = res["finish"].get("reason")
    if reason:
        pairs.append((_TXT_FINISH.get(reason, _TXT_FINISH["error"]), True))
    return pairs


def _read_commit(res: dict, out: dict) -> tuple:
    """Reads the result of the library into `out` and the log; returns (had_errors, had_incomplete)."""
    out["results"], out["finish"] = res["results"], res["finish"]
    pairs = _commit_lines(res)
    out["lines"] = [text for text, _severe in pairs]
    outcomes = [item.get("outcome") for item in res["results"]]
    written = outcomes.count("committed")
    failed = sum(1 for word in outcomes if word in _FAIL_OUTCOMES or word not in _TXT_OUTCOME)   # an unknown word is a failure
    skipped = sum(1 for word in outcomes if word in _SKIPPED_OUTCOMES)
    reason = res["finish"].get("reason")
    out["ok"] = not failed and reason in _OK_FINISH
    out["message"] = _commit_message(written, failed, skipped, reason)
    for text, severe in pairs:
        (log.warning if severe else log.info)(f"  Personal Force-Refetch commit: {text}")
    return bool(failed) or reason not in _OK_FINISH, reason == "incomplete" or any(item.get("counter_unwritable") for item in res["results"])


def _commit_message(written: int, failed: int, skipped: int, reason) -> str:
    if reason:
        text = _TXT_FINISH.get(reason, _TXT_FINISH["error"])
    elif failed:
        text = _TXT_COMMIT_PROBLEMS.format(n=written, m=failed)
    else:
        text = _TXT_COMMIT_DONE.format(n=written)
    if skipped:
        text += _TXT_SKIPPED.format(k=skipped)
    return text


# ══════════════════════════════════════════════════════════════════════════════
#  Public functions
# ══════════════════════════════════════════════════════════════════════════════

def run_preview(days, should_stop=None, on_line=None, today=None) -> dict:
    """Phase 1 of the Personal Force-Refetch with access and session (see the module docstring). Never raises an Exception."""
    out = {"ok": False, "results": [], "stop_reason": None, "message": ""}
    if not _preview_args_ok(days, should_stop, on_line, today):
        out["stop_reason"], out["message"] = STOP_ERROR, _TXT_BAD_PREVIEW_ARGS
        return out
    if not days:
        out["ok"], out["message"] = True, _TXT_NOTHING
        return out
    if not _ACTIVE.acquire(blocking=False):
        out["stop_reason"], out["message"] = STOP_BUSY, _TXT_BUSY
        return out
    try:
        return _preview_session(days, should_stop, on_line, today, out)
    finally:
        _ACTIVE.release()


def _preview_session(days, should_stop, on_line, today, out: dict) -> dict:
    session = _Session(on_line)
    try:
        session.open()
    except Exception as e:                                   # noqa: BLE001 — only the type: an error text can carry a path
        out["stop_reason"], out["message"] = STOP_LOG, _TXT_NO_LOG.format(kind=type(e).__name__)
        log.error(f"  {out['message']}")
        return out

    had_errors = had_incomplete = False
    api = None
    try:
        api, stop, text = _open_access(len(days))
        if stop is not None:
            out["stop_reason"], out["message"] = stop, text
            had_errors = True
        else:
            try:
                res = pforce.preview(api, days, should_stop, today)
            except Exception as e:                           # noqa: BLE001 — a should_stop that raises, or a bug: only the type
                log.error(f"  Personal Force-Refetch preview failed ({type(e).__name__})")
                out["stop_reason"], out["message"] = STOP_ERROR, _TXT_PREVIEW_ERROR.format(kind=type(e).__name__)
                had_errors = True
            else:
                results, stop = res["results"], res["stop_reason"]
                out["results"], out["stop_reason"] = results, stop
                out["ok"] = stop in (None, STOP_USER)
                stopped = stop not in (None, STOP_USER)      # a stop by the user is no failure (H5)
                had_errors = any(item.get("error") for item in results) or stopped
                had_incomplete = any(item.get("error") == pforce.ERR_ENDPOINTS for item in results) or stopped
                if stop == STOP_USER:
                    out["message"] = _TXT_PREVIEW_USER.format(n=len(results))
                elif stop is not None:
                    out["message"] = _TXT_STOP.get(stop, _TXT_STOP["stop"])
                else:
                    out["message"] = _TXT_PREVIEW_DONE.format(n=len(results), w=sum(1 for item in results if item.get("writable")))
        log.info(f"  Personal Force-Refetch preview: {out['message']}")
    except BaseException:                                    # an interruption (KeyboardInterrupt): the log is kept in log/fail
        had_errors = True
        raise
    finally:
        try:
            _close_api(api)
        finally:
            session.close(had_errors, had_incomplete)
    return out


def run_commit(results, confirmed, on_line=None) -> dict:
    """Phase 2 of the Personal Force-Refetch with its own session (see the module docstring). Never raises an Exception."""
    out = {"ok": False, "results": [], "finish": None, "lines": [], "message": ""}
    if on_line is not None and not callable(on_line):
        out["message"] = _TXT_BAD_ON_LINE
        return out
    if not _ACTIVE.acquire(blocking=False):
        out["message"] = _TXT_BUSY
        return out
    try:
        return _commit_session(results, confirmed, on_line, out)
    finally:
        _ACTIVE.release()


def _commit_session(results, confirmed, on_line, out: dict) -> dict:
    session = _Session(on_line)
    try:
        session.open()
    except Exception as e:                                   # noqa: BLE001
        out["message"] = _TXT_NO_LOG.format(kind=type(e).__name__)
        log.error(f"  {out['message']}")
        return out

    had_errors = had_incomplete = False
    try:
        try:
            res = pforce.commit(results, confirmed)
        except ValueError:                                   # the library checks its arguments before it writes anything
            out["message"] = _TXT_BAD_COMMIT_ARGS
            had_errors = True
        except Exception as e:                               # noqa: BLE001 — only the type; the commit may have written before it failed
            log.error(f"  Personal Force-Refetch commit failed ({type(e).__name__})")
            out["message"] = _TXT_COMMIT_UNKNOWN.format(kind=type(e).__name__)
            had_errors = True
        else:
            try:
                had_errors, had_incomplete = _read_commit(res, out)
            except Exception as e:                           # noqa: BLE001 — a result of a shape the library never makes: say the state is unknown
                log.error(f"  Personal Force-Refetch commit: the result could not be read ({type(e).__name__})")
                out.update(ok=False, results=[], finish=None, lines=[], message=_TXT_COMMIT_UNKNOWN.format(kind=type(e).__name__))
                had_errors, had_incomplete = True, False
        log.info(f"  Personal Force-Refetch commit: {out['message']}")
    except BaseException:                                    # an interruption (KeyboardInterrupt): the log is kept in log/fail
        had_errors = True
        raise
    finally:
        session.close(had_errors, had_incomplete)
    return out
