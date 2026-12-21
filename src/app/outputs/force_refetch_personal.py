#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
app/outputs/force_refetch_personal.py
Garmin Local Archive — the Force-Refetch of variant B (v1.7.9.7, block P6f-2)

The flow of the Force-Refetch button in variant B (the official Personal API with the user's own key). The button of
build A (app/outputs/force_refetch.py) logs in through garminconnect; here the same dialogs sit on the Personal flow of
garmin_personal_force_run (block P6f-1), which makes the access, the session log, the lines and the stop. This module has
no access of its own and never reads or names the key.

app/outputs/force_refetch.py decides: a_only_guard.route(app) is "B" -> run_personal_force_refetch(panel). Variant A never
calls this module (importing the module itself is harmless: only Qt widgets, the dialogs and archive_env).

run_personal_force_refetch(panel)
    1. The same preconditions as A (something runs, the timer is active, a context sync runs: one warning each). The timer is
       locked in variant B, the second check is a dead branch that is kept so that the two flows warn the same way.
    2. The data folder from the settings is applied (archive_env.apply_base_dir) BEFORE the dialog, so nobody picks days
       and then reads that nothing was started: empty folder / a failure -> one fixed line, nothing starts.
    3. The calendar dialog (unchanged), then the progress dialog (modal) and a worker thread that calls
       garmin_personal_force_run.run_preview(days, should_stop, on_line). on_line hands every line to the Main Thread through
       app._dispatch (it never waits: the line handler of the leaf holds its lock while it calls on_line). The thread always
       closes the progress dialog (finally), also after an exception. Closing the dialog (X, Esc) sets the stop event, like
       the Stop button (otherwise the join() below would hold the window until the whole preview is done).
    4. A preview that is not ok (key, rate limit, budget, ...) writes its fixed message to the log. The days it fetched before
       the stop stay in the result and are offered for the review all the same (they cost calls; the commit writes only what
       the user confirms). A preview without a result at all (the thread died) writes one fixed line and ends.
       The review dialog gets the days with an error (information rows) and the days that can be written. A day WITHOUT an
       error that cannot be written is written to the log ("not writable, skipped") and not offered: the shared dialog shows a
       check box for every day without an error, and one that is never written would be a lie. Nothing writable: the error
       days go to the log, nothing is reviewed.
    5. The commit runs in the Main Thread (like A): garmin_personal_force_run.run_commit(<ALL results of the preview, the same
       objects>, confirmed, on_line). No QUALITY_LOCK here (the library takes the lock of the Personal store itself and must
       not be called with the quality lock held). Nothing confirmed -> no commit (the preview wrote nothing, there is nothing
       to revert). on_line of the commit is safe from any thread (the leaf calls it in the thread that logs, and the text field
       may only be written in the Main Thread). The archive info is refreshed after every commit, also a failed one.

The leaf is imported inside the functions that call it (once, by one name: two names would give two session locks) and only
when the flow runs. Every text here is fixed; of an exception only its type is written, never its text.

Known limits (all as in A): the commit holds the window while it runs; closing the progress dialog (X, Esc) stops the preview
between two days, the window waits for the day that is running (join()); a Mirror-Import or Silo-Check in the background is not
checked, and the lock of the leaf protects against another Personal run only; in the standalone app `_running` is set only when
the worker thread of a run starts and the chain step after a run follows the next poll of the log queue, so a click in that
gap passes the precondition (the poll keeps running behind a modal dialog).
"""

import threading

from PyQt6.QtWidgets import QMessageBox, QDialog

from .. import archive_env
from ..dialog_force_refetch import (
    ForceRefetchDialog, ForceRefetchProgressDialog, ForceRefetchReviewDialog,
)

_TITLE = "Force Refetch"

_TXT_RUNNING = "A Garmin sync is currently running.\nPlease wait until it finishes."
_TXT_TIMER = "Background timer is active.\nStop the timer before running Force Refetch."
_TXT_CONTEXT = "Context sync is running.\nPlease wait until it finishes."
_TXT_NO_FOLDER = "\u2717 Force Refetch: set the data folder in the settings first. Nothing was started."
_TXT_FOLDER_FAILED = "\u2717 Force Refetch: the data folder could not be applied ({kind}). Nothing was started."
_TXT_PREVIEW_FAILED = "\u2717 Force Refetch failed ({kind})"          # the line in the progress dialog
_TXT_PREVIEW_FAILED_MSG = "the preview failed ({kind})"               # the message of the result (the log line adds the prefix)
_TXT_NO_RESULT = "\u2717 Force Refetch failed (no result)"
_TXT_PREVIEW_NOT_OK = "\u2717 Force Refetch: {message}"
_TXT_NOTHING = "  Force Refetch: nothing was fetched \u2014 no changes committed."
_TXT_SKIPPED = "  {day}: not writable, skipped"
_TXT_ERROR_DAY = "  {day}: {error}"
_TXT_NO_REVIEW = "  Force Refetch: no day to review \u2014 no changes committed."
_TXT_CANCELLED = "  Force Refetch: review cancelled \u2014 no changes committed."
_TXT_NONE_CONFIRMED = "  Force Refetch: no day confirmed \u2014 no changes committed."
_TXT_COMMIT_FAILED = ("\u2717 Force Refetch: the commit failed ({kind}); the state of the days is unknown, "
                      "run the preview again.")
_TXT_OK = "\u2713 {message}"
_TXT_NOT_OK = "\u2717 {message}"


def _leaf():
    """The flow of the leaf (one import, one name, only when a Force-Refetch runs)."""
    import garmin_personal_force_run as leaf
    return leaf


def _commit_line(app):
    """on_line of the commit: the Main Thread writes the log directly (the order of the lines stays), any other thread
    (the leaf calls on_line in the thread that logs) goes through the thread-safe log."""
    def _line(text):
        if threading.current_thread() is threading.main_thread():
            app._log(text)
        else:
            app._log_bg(text)
    return _line


def _start_preview(app, days, stop_event, progress_dlg, holder):
    """Starts the worker thread of the preview and returns it. holder["ret"] is the result of run_preview (or a fixed one)."""
    def _to_progress(text):
        app._dispatch(lambda t=text: progress_dlg.append_log(t))

    def _worker():
        try:
            holder["ret"] = _leaf().run_preview(days, should_stop=stop_event.is_set, on_line=_to_progress)
        except Exception as e:                                # noqa: BLE001 -- the type only; the dialog must close
            kind = type(e).__name__
            _to_progress(_TXT_PREVIEW_FAILED.format(kind=kind))
            holder["ret"] = {"ok": False, "results": [], "stop_reason": "error", "message": _TXT_PREVIEW_FAILED_MSG.format(kind=kind)}
        finally:
            app._dispatch(progress_dlg.close)

    thread = threading.Thread(target=_worker, daemon=True)
    thread.start()
    return thread


def run_personal_force_refetch(panel):
    """The whole flow of variant B (see the module docstring). Returns None."""
    app = panel._app

    # -- 1. preconditions, the same warnings as A -----------------------------------------------------------------
    if app._is_running():
        QMessageBox.warning(app, _TITLE, _TXT_RUNNING)
        return
    if app._timer_active:
        QMessageBox.warning(app, _TITLE, _TXT_TIMER)
        return
    if app._ctx_running:
        QMessageBox.warning(app, _TITLE, _TXT_CONTEXT)
        return

    # -- 2. the data folder, before the dialog --------------------------------------------------------------------
    s = app._panel_settings._collect_settings()
    try:
        archive_env.apply_base_dir(s.get("base_dir", ""))
    except ValueError:
        app._log(_TXT_NO_FOLDER)
        return
    except Exception as e:                                    # noqa: BLE001 -- the type only, the text can carry a path
        app._log(_TXT_FOLDER_FAILED.format(kind=type(e).__name__))
        return

    # -- 3. the selection, then the preview in a thread -----------------------------------------------------------
    quality_by_date = app._panel_archive._get_quality_by_date(base_dir=s.get("base_dir", ""))
    dlg = ForceRefetchDialog(parent=panel, quality_by_date=quality_by_date)
    if dlg.exec() != QDialog.DialogCode.Accepted:
        return
    selected_dates = dlg.get_selected_dates()
    if not selected_dates:
        return

    progress_dlg = ForceRefetchProgressDialog(parent=panel, dates=selected_dates)
    stop_event = threading.Event()
    progress_dlg.stop_requested.connect(stop_event.set)
    progress_dlg.finished.connect(lambda *_: stop_event.set())           # X / Esc stops the run, too
    holder = {}
    thread = _start_preview(app, selected_dates, stop_event, progress_dlg, holder)
    progress_dlg.exec()
    thread.join()

    # -- 4. the result of the preview -----------------------------------------------------------------------------
    ret = holder.get("ret")
    if ret is None:                                           # the thread died with something that is no Exception
        app._log(_TXT_NO_RESULT)
        return
    if not ret["ok"]:
        app._log(_TXT_PREVIEW_NOT_OK.format(message=ret["message"]))
    results = ret["results"]
    if not results:
        if ret["ok"]:
            app._log(_TXT_NOTHING)
        return
    offered = []
    for entry in results:
        if entry.get("error") is not None or entry.get("writable"):
            offered.append(entry)
        else:
            app._log(_TXT_SKIPPED.format(day=entry.get("date")))
    if not any(entry.get("error") is None for entry in offered):      # only days with an error: nothing to confirm
        for entry in offered:
            app._log(_TXT_ERROR_DAY.format(day=entry.get("date"), error=entry.get("error")))
        app._log(_TXT_NO_REVIEW)
        return

    # -- 5. the review and the commit -----------------------------------------------------------------------------
    review_dlg = ForceRefetchReviewDialog(parent=panel, results=offered)
    if review_dlg.exec() != QDialog.DialogCode.Accepted:
        app._log(_TXT_CANCELLED)
        return
    confirmed = review_dlg.get_confirmed_dates()
    if not confirmed:
        app._log(_TXT_NONE_CONFIRMED)
        return

    try:
        out = _leaf().run_commit(results, confirmed, on_line=_commit_line(app))
    except Exception as e:                                    # noqa: BLE001 -- the type only; a slot must not raise
        app._log(_TXT_COMMIT_FAILED.format(kind=type(e).__name__))
        app._panel_archive._refresh_archive_info()
        return
    app._log((_TXT_OK if out["ok"] else _TXT_NOT_OK).format(message=out["message"]))
    app._panel_archive._refresh_archive_info()
