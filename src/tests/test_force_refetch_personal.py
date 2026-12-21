# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
tests/test_force_refetch_personal.py
Garmin Local Archive — the Force-Refetch of variant B (v1.7.9.7, block P6f-2)

Tests app/outputs/force_refetch_personal.py (the flow of the button in variant B) and the route in
app/outputs/force_refetch.py. The flow of the leaf (garmin_personal_force_run), the dialogs, the message box, the app and
the data-folder helper are stand-ins: no key, no API, no archive, no window. The thread of the preview is real (the
stand-in progress dialog pumps the dispatched functions like the Main Thread would), so the thread rules are tested as they run.
The marker plays a secret that must never reach a log line, a message box or a dialog text.

Run from the project folder:
    python -m pytest tests/test_force_refetch_personal.py -v
"""

import subprocess
import sys
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PyQt6.QtWidgets import QDialog

from app.outputs import force_refetch_personal as frp

MARKER = "MARKER-SECRET-7d41c0aa-not-a-real-key"
FOLDER = "D:/test/archive"
ACCEPTED, REJECTED = QDialog.DialogCode.Accepted, QDialog.DialogCode.Rejected
SRC = Path(__file__).resolve().parent.parent


def _review_dialog(qtbot, results):
    """The real review dialog (not a stand-in) with a parent that carries the colours of the app."""
    from PyQt6.QtWidgets import QWidget

    from app.dialog_force_refetch import ForceRefetchReviewDialog

    parent = QWidget()
    qtbot.addWidget(parent)
    parent._app = MagicMock(BG="#12101f", BG3="#231f38", TEXT="#eaeaea", TEXT2="#a0a0b0", ACCENT="#a259f7")
    dlg = ForceRefetchReviewDialog(parent, results)
    dlg._test_parent = parent                                  # the parent owns the dialog: it must live as long as the dialog
    return dlg


def _entry(day, error=None, writable=True):
    return {"date": day, "error": error, "writable": writable if error is None else False,
            "quality_before": "standard", "quality_after": "high", "fields_changed": ["a"], "had_prior_data": True,
            "_responses": {"x": 1} if writable and error is None else None, "_raw": {"y": 2} if writable and error is None else None}


class _Sig:
    def __init__(self):
        self.cbs = []

    def connect(self, cb):
        self.cbs.append(cb)

    def emit(self, *a):
        for cb in list(self.cbs):
            cb(*a)


class _Leaf:
    """Stand-in for garmin_personal_force_run."""

    def __init__(self):
        self.preview_calls, self.commit_calls = [], []
        self.preview_ret = {"ok": True, "results": [], "stop_reason": None, "message": "Preview finished"}
        self.commit_ret = {"ok": True, "results": [], "finish": None, "lines": [], "message": "Commit finished: 1 day(s) written"}
        self.preview_hook = None
        self.commit_hook = None
        self.preview_exc = None
        self.commit_exc = None

    def run_preview(self, days, should_stop=None, on_line=None, today=None):
        self.preview_calls.append({"days": list(days), "should_stop": should_stop, "on_line": on_line,
                                   "thread": threading.get_ident()})
        if self.preview_hook:
            self.preview_hook(days, should_stop, on_line)
        if self.preview_exc is not None:
            raise self.preview_exc
        return self.preview_ret

    def run_commit(self, results, confirmed, on_line=None):
        self.commit_calls.append({"results": results, "confirmed": confirmed, "on_line": on_line, "thread": threading.get_ident()})
        if self.commit_hook:
            self.commit_hook(results, confirmed, on_line)
        if self.commit_exc is not None:
            raise self.commit_exc
        return self.commit_ret


class _World:
    def __init__(self, monkeypatch):
        self.main = threading.get_ident()
        self.events = []
        self.pending = []
        self.logs = []                 # (text, thread id) written through app._log
        self.bg_logs = []              # texts written through app._log_bg
        self.leaf = _Leaf()
        self.select_days = ["2026-12-01", "2026-12-02"]
        self.select_result = ACCEPTED
        self.review_result = ACCEPTED
        self.confirmed = None           # None: every offered day without an error
        self.apply_exc = None
        self.press_x = False
        self.x_returns_at_once = False
        self.progress = self.review = None
        self.progress_threads = []
        self.review_results = None
        self.box = MagicMock()
        self.refreshes = 0

        app = MagicMock()
        app._is_running.return_value = False
        app._timer_active = False
        app._ctx_running = False
        app._panel_settings._collect_settings.return_value = {"base_dir": FOLDER}
        app._panel_archive._get_quality_by_date.return_value = {}
        app._dispatch = lambda fn, *a: self.pending.append(lambda: fn(*a))
        app._log = lambda text: self.logs.append((text, threading.get_ident()))
        app._log_bg = lambda text: self.bg_logs.append(text)

        def _refresh():
            self.refreshes += 1
            self.events.append("refresh")
        app._panel_archive._refresh_archive_info = _refresh
        self.app = app
        self.panel = MagicMock()
        self.panel._app = app

        w = self

        class _Select:
            def __init__(self, parent=None, quality_by_date=None):
                w.events.append("select")

            def exec(self):
                return w.select_result

            def get_selected_dates(self):
                return list(w.select_days)

        class _Progress:
            def __init__(self, parent=None, dates=None):
                w.progress = self
                w.events.append("progress")
                self.stop_requested, self.finished = _Sig(), _Sig()
                self.lines, self.closed = [], False

            def append_log(self, text):
                self.lines.append(text)
                w.progress_threads.append(threading.get_ident())

            def close(self):
                self.closed = True
                self.finished.emit(0)

            def exec(self):
                if w.press_x:
                    self.finished.emit(0)              # X / Esc: the dialog ends without the Stop button
                    if w.x_returns_at_once:
                        return 0                        # the real dialog is gone at once, the thread may still run
                deadline = time.time() + 10
                while not self.closed and time.time() < deadline:
                    w.drain()
                    time.sleep(0.001)
                w.drain()
                assert self.closed, "the progress dialog was never closed"
                return 0

        class _Review:
            def __init__(self, parent=None, results=None):
                w.review = self
                w.review_results = results
                w.events.append("review")

            def exec(self):
                return w.review_result

            def get_confirmed_dates(self):
                if w.confirmed is not None:
                    return set(w.confirmed)
                return {e["date"] for e in w.review_results if e.get("error") is None}

        monkeypatch.setattr(frp, "ForceRefetchDialog", _Select)
        monkeypatch.setattr(frp, "ForceRefetchProgressDialog", _Progress)
        monkeypatch.setattr(frp, "ForceRefetchReviewDialog", _Review)
        monkeypatch.setattr(frp, "QMessageBox", self.box)
        monkeypatch.setattr(frp, "_leaf", lambda: self.leaf)

        def _apply(folder):
            self.events.append(("apply", folder))
            if self.apply_exc is not None:
                raise self.apply_exc
        monkeypatch.setattr(frp.archive_env, "apply_base_dir", _apply)

    def drain(self):
        while True:
            try:
                fn = self.pending.pop(0)
            except IndexError:
                return
            fn()

    def run(self):
        frp.run_personal_force_refetch(self.panel)
        self.drain()

    def texts(self):
        out = [t for t, _ in self.logs] + list(self.bg_logs)
        if self.progress is not None:
            out += self.progress.lines
        for call in self.box.warning.call_args_list:
            out += [str(a) for a in call.args]
        return out


@pytest.fixture
def world(monkeypatch):
    return _World(monkeypatch)


def _logged(w):
    return [t for t, _ in w.logs]


def _offered(w):
    return [e["date"] for e in w.review_results]


# ── 1 preconditions ─────────────────────────────────────────────────────────────

def test_a_running_operation_warns_and_starts_nothing(world):
    world.app._is_running.return_value = True
    world.run()
    assert world.box.warning.call_count == 1 and "sync is currently running" in world.box.warning.call_args.args[2]
    assert world.events == [] and world.leaf.preview_calls == []


def test_an_active_timer_warns_and_starts_nothing(world):
    world.app._timer_active = True
    world.run()
    assert world.box.warning.call_count == 1 and "timer is active" in world.box.warning.call_args.args[2].lower()
    assert world.events == [] and world.leaf.preview_calls == []


def test_a_context_sync_warns_and_starts_nothing(world):
    world.app._ctx_running = True
    world.run()
    assert world.box.warning.call_count == 1 and "Context sync is running" in world.box.warning.call_args.args[2]
    assert world.events == [] and world.leaf.preview_calls == []


# ── 2 the data folder before the dialog ─────────────────────────────────────────

def test_the_data_folder_is_applied_before_the_dialog(world):
    world.leaf.preview_ret = {"ok": True, "results": [], "stop_reason": None, "message": "x"}
    world.run()
    assert world.events[0] == ("apply", FOLDER) and world.events[1] == "select"


def test_an_empty_data_folder_is_one_fixed_line_and_nothing_starts(world):
    world.apply_exc = ValueError("folder is empty")
    world.run()
    assert _logged(world) == [frp._TXT_NO_FOLDER]
    assert "select" not in world.events and world.leaf.preview_calls == []


def test_another_failure_of_the_data_folder_names_the_type_only(world):
    world.apply_exc = RuntimeError(f"cannot write {MARKER}")
    world.run()
    assert _logged(world) == [frp._TXT_FOLDER_FAILED.format(kind="RuntimeError")]
    assert not any(MARKER in t for t in world.texts())
    assert "select" not in world.events and world.leaf.preview_calls == []


# ── 3 the selection ──────────────────────────────────────────────────────────────

def test_the_calendar_is_coloured_from_the_saved_data_folder(world):
    world.select_result = REJECTED
    world.run()
    world.app._panel_archive._get_quality_by_date.assert_called_once_with(base_dir=FOLDER)


def test_a_cancelled_selection_ends_quietly(world):
    world.select_result = REJECTED
    world.run()
    assert world.leaf.preview_calls == [] and _logged(world) == [] and "progress" not in world.events


def test_an_empty_selection_ends_quietly(world):
    world.select_days = []
    world.run()
    assert world.leaf.preview_calls == [] and _logged(world) == [] and "progress" not in world.events


# ── 4 the preview and the thread ─────────────────────────────────────────────────

def test_the_preview_runs_in_a_thread_with_the_selected_days(world):
    world.leaf.preview_ret = {"ok": True, "results": [_entry("2026-12-01")], "stop_reason": None, "message": "x"}
    world.run()
    call = world.leaf.preview_calls[0]
    assert call["days"] == world.select_days
    assert call["thread"] != world.main
    assert callable(call["should_stop"]) and callable(call["on_line"])
    assert world.progress.closed is True


def test_the_lines_of_the_preview_reach_the_dialog_in_the_main_thread_only(world):
    world.leaf.preview_hook = lambda days, stop, on_line: (on_line("line one"), on_line("line two"))
    world.run()
    assert world.progress.lines == ["line one", "line two"]
    assert set(world.progress_threads) == {world.main}


def test_the_stop_button_sets_the_stop_event(world):
    seen = {}

    def _hook(days, should_stop, on_line):
        seen["before"] = should_stop()
        world.progress.stop_requested.emit()
        seen["after"] = should_stop()

    world.leaf.preview_hook = _hook
    world.run()
    assert seen == {"before": False, "after": True}


def test_x_or_escape_stops_the_run_like_the_stop_button(world):
    world.press_x = True
    seen = {}

    def _hook(days, should_stop, on_line):
        deadline = time.time() + 5
        while not should_stop() and time.time() < deadline:
            time.sleep(0.001)
        seen["stopped"] = should_stop()

    world.leaf.preview_hook = _hook
    world.run()
    assert seen == {"stopped": True}


def test_the_flow_waits_for_the_thread_after_x_and_still_uses_its_result(world):
    world.press_x = True
    world.x_returns_at_once = True
    world.leaf.preview_ret = {"ok": True, "results": [_entry("2026-12-01")], "stop_reason": "user", "message": "Stopped"}
    done = {}

    def _hook(days, should_stop, on_line):
        deadline = time.time() + 5
        while not should_stop() and time.time() < deadline:
            time.sleep(0.001)
        time.sleep(0.05)                                   # the thread is still busy when exec() has returned
        done["finished"] = True

    world.leaf.preview_hook = _hook
    world.run()
    assert done == {"finished": True}
    assert _offered(world) == ["2026-12-01"] and len(world.leaf.commit_calls) == 1       # the result of the thread was used, not "no result"
    assert frp._TXT_NO_RESULT not in _logged(world)


def test_the_preview_thread_is_a_daemon(world):
    seen = {}
    world.leaf.preview_hook = lambda days, stop, on_line: seen.update(daemon=threading.current_thread().daemon)
    world.run()
    assert seen == {"daemon": True}


def test_an_exception_of_the_leaf_closes_the_dialog_and_names_the_type_only(world):
    world.leaf.preview_exc = RuntimeError(f"boom {MARKER}")
    world.run()
    assert world.progress.closed is True and frp._TXT_PREVIEW_FAILED.format(kind="RuntimeError") in world.progress.lines
    assert _logged(world) == [frp._TXT_PREVIEW_NOT_OK.format(message=frp._TXT_PREVIEW_FAILED_MSG.format(kind="RuntimeError"))]
    assert _logged(world) == ["\u2717 Force Refetch: the preview failed (RuntimeError)"]          # the prefix once, not twice
    assert "review" not in world.events and world.leaf.commit_calls == []
    assert not any(MARKER in t for t in world.texts())


class _Abort(BaseException):
    pass


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_a_thread_that_dies_without_a_result_still_closes_the_dialog(world):
    world.leaf.preview_exc = _Abort()
    world.run()
    assert world.progress.closed is True
    assert _logged(world) == [frp._TXT_NO_RESULT]
    assert "review" not in world.events and world.leaf.commit_calls == []


# ── 5 what the preview found ─────────────────────────────────────────────────────

def test_stop_before_the_first_day_has_nothing_to_review(world):
    world.leaf.preview_ret = {"ok": True, "results": [], "stop_reason": "user", "message": "Stopped"}
    world.run()
    assert _logged(world) == [frp._TXT_NOTHING] and "review" not in world.events and world.leaf.commit_calls == []


def test_stop_after_some_days_offers_the_days_fetched(world):
    world.leaf.preview_ret = {"ok": True, "results": [_entry("2026-12-01")], "stop_reason": "user", "message": "Stopped"}
    world.run()
    assert _offered(world) == ["2026-12-01"] and len(world.leaf.commit_calls) == 1


def test_a_stop_of_the_access_logs_the_message_and_still_offers_the_days_fetched(world):
    world.leaf.preview_ret = {"ok": False, "results": [_entry("2026-12-01"), _entry("2026-12-02")], "stop_reason": "rate_limit",
                              "message": "Garmin answered HTTP 429 (rate limit); the preview stopped"}
    world.run()
    assert _logged(world)[0] == frp._TXT_PREVIEW_NOT_OK.format(message="Garmin answered HTTP 429 (rate limit); the preview stopped")
    assert _offered(world) == ["2026-12-01", "2026-12-02"] and len(world.leaf.commit_calls) == 1


def test_a_failed_preview_without_days_logs_the_message_and_ends(world):
    world.leaf.preview_ret = {"ok": False, "results": [], "stop_reason": "key", "message": "The Personal API key is missing"}
    world.run()
    assert _logged(world) == [frp._TXT_PREVIEW_NOT_OK.format(message="The Personal API key is missing")]
    assert "review" not in world.events and world.leaf.commit_calls == []


def test_a_day_without_error_that_cannot_be_written_is_not_offered(world):
    good, bad = _entry("2026-12-01"), _entry("2026-12-02", writable=False)
    world.leaf.preview_ret = {"ok": True, "results": [good, bad], "stop_reason": None, "message": "x"}
    world.run()
    assert _offered(world) == ["2026-12-01"]
    assert frp._TXT_SKIPPED.format(day="2026-12-02") in _logged(world)


def test_error_days_are_offered_as_information_rows_with_the_writable_days(world):
    good, err = _entry("2026-12-01"), _entry("2026-12-02", error="endpoints_failed")
    world.leaf.preview_ret = {"ok": True, "results": [good, err], "stop_reason": None, "message": "x"}
    world.run()
    assert _offered(world) == ["2026-12-01", "2026-12-02"]


def test_nothing_writable_logs_the_days_and_reviews_nothing(world):
    bad, err = _entry("2026-12-01", writable=False), _entry("2026-12-02", error="invalid_day")
    world.leaf.preview_ret = {"ok": True, "results": [bad, err], "stop_reason": None, "message": "x"}
    world.run()
    texts = _logged(world)
    assert frp._TXT_SKIPPED.format(day="2026-12-01") in texts
    assert frp._TXT_ERROR_DAY.format(day="2026-12-02", error="invalid_day") in texts
    assert texts[-1] == frp._TXT_NO_REVIEW
    assert "review" not in world.events and world.leaf.commit_calls == []


def test_only_error_days_log_the_error_words_and_review_nothing(world):
    world.leaf.preview_ret = {"ok": True, "results": [_entry("2026-12-01", error="stored_unreadable")], "stop_reason": None, "message": "x"}
    world.run()
    assert _logged(world) == [frp._TXT_ERROR_DAY.format(day="2026-12-01", error="stored_unreadable"), frp._TXT_NO_REVIEW]
    assert "review" not in world.events


# ── 6 the review and the commit ──────────────────────────────────────────────────

def test_the_commit_gets_all_results_the_same_objects_and_the_confirmed_days(world):
    good, bad, err = _entry("2026-12-01"), _entry("2026-12-02", writable=False), _entry("2026-12-03", error="endpoints_failed")
    results = [good, bad, err]
    world.leaf.preview_ret = {"ok": True, "results": results, "stop_reason": None, "message": "x"}
    world.run()
    call = world.leaf.commit_calls[0]
    assert call["results"] is results and call["results"][1] is bad
    assert call["confirmed"] == {"2026-12-01"}
    assert call["thread"] == world.main


def test_a_commit_that_is_ok_logs_the_message_and_refreshes_the_archive_info(world):
    world.leaf.preview_ret = {"ok": True, "results": [_entry("2026-12-01")], "stop_reason": None, "message": "x"}
    world.run()
    assert _logged(world)[-1] == "\u2713 Commit finished: 1 day(s) written"
    assert world.refreshes == 1


def test_a_commit_that_is_not_ok_logs_the_message_and_still_refreshes(world):
    world.leaf.preview_ret = {"ok": True, "results": [_entry("2026-12-01")], "stop_reason": None, "message": "x"}
    world.leaf.commit_ret = {"ok": False, "results": [], "finish": None, "lines": [], "message": "Commit finished with problems: 0 day(s) written, 1 day(s) failed"}
    world.run()
    assert _logged(world)[-1] == "\u2717 Commit finished with problems: 0 day(s) written, 1 day(s) failed"
    assert world.refreshes == 1


def test_an_exception_of_the_commit_names_the_type_only_and_still_refreshes(world):
    world.leaf.preview_ret = {"ok": True, "results": [_entry("2026-12-01")], "stop_reason": None, "message": "x"}
    world.leaf.commit_exc = RuntimeError(f"boom {MARKER}")
    world.run()
    assert _logged(world)[-1] == frp._TXT_COMMIT_FAILED.format(kind="RuntimeError")
    assert world.refreshes == 1 and not any(MARKER in t for t in world.texts())


def test_a_cancelled_review_commits_nothing(world):
    world.leaf.preview_ret = {"ok": True, "results": [_entry("2026-12-01")], "stop_reason": None, "message": "x"}
    world.review_result = REJECTED
    world.run()
    assert world.leaf.commit_calls == [] and _logged(world)[-1] == frp._TXT_CANCELLED and world.refreshes == 0


def test_no_confirmed_day_commits_nothing(world):
    world.leaf.preview_ret = {"ok": True, "results": [_entry("2026-12-01")], "stop_reason": None, "message": "x"}
    world.confirmed = []
    world.run()
    assert world.leaf.commit_calls == [] and _logged(world)[-1] == frp._TXT_NONE_CONFIRMED and world.refreshes == 0


def test_no_quality_lock_is_held_during_the_commit(world):
    import garmin_quality
    seen = {}

    def _hook(results, confirmed, on_line):
        got = garmin_quality.QUALITY_LOCK.acquire(blocking=False)
        seen["free"] = got
        if got:
            garmin_quality.QUALITY_LOCK.release()

    world.leaf.preview_ret = {"ok": True, "results": [_entry("2026-12-01")], "stop_reason": None, "message": "x"}
    world.leaf.commit_hook = _hook
    world.run()
    assert seen == {"free": True}


def test_the_lines_of_the_commit_are_safe_from_any_thread(world):
    world.leaf.preview_ret = {"ok": True, "results": [_entry("2026-12-01")], "stop_reason": None, "message": "x"}

    def _hook(results, confirmed, on_line):
        on_line("from the main thread")
        t = threading.Thread(target=lambda: on_line("from another thread"))
        t.start()
        t.join()

    world.leaf.commit_hook = _hook
    world.run()
    by_main = [(t, th) for t, th in world.logs if t.startswith("from")]
    assert by_main == [("from the main thread", world.main)]                 # the text field is written in the Main Thread only
    assert world.bg_logs == ["from another thread"]                          # any other thread goes through the thread-safe log


def test_the_order_of_the_steps(world):
    world.leaf.preview_ret = {"ok": True, "results": [_entry("2026-12-01")], "stop_reason": None, "message": "x"}
    world.run()
    assert [e if isinstance(e, str) else e[0] for e in world.events] == ["apply", "select", "progress", "review", "refresh"]


# ── 7 no secret anywhere, the leaf is loaded late and under one name ────────────

def test_a_secret_in_an_error_text_never_reaches_a_line_a_box_or_a_dialog(world):
    world.apply_exc = None
    world.leaf.preview_exc = RuntimeError(MARKER)
    world.run()
    assert not any(MARKER in t for t in world.texts())


def test_the_leaf_is_loaded_when_the_flow_runs_and_under_one_name():
    import garmin_personal_force_run
    assert frp._leaf() is garmin_personal_force_run is sys.modules["garmin_personal_force_run"]
    code = ("import sys; sys.path[:0] = ['.', 'garmin']; import app.outputs.force_refetch_personal, app.outputs.force_refetch;"
            "print('garmin_personal_force_run' in sys.modules, 'garmin_personal_api' in sys.modules)")
    out = subprocess.run([sys.executable, "-I", "-c", code], cwd=str(SRC), capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-400:]
    assert out.stdout.strip() == "False False"                                  # importing the modules loads neither the leaf nor the access


def test_the_review_dialog_text_is_true_for_variant_b_too(qtbot):
    from PyQt6.QtWidgets import QLabel

    dlg = _review_dialog(qtbot, [_entry("2024-06-12")])
    texts = [lab.text() for lab in dlg.findChildren(QLabel)]
    intro = [text for text in texts if text.startswith("Check the days you want to keep.")]
    assert len(intro) == 1
    assert "Unchecked days keep their previous state" in intro[0]
    assert "nothing else in the archive has been touched yet" in intro[0]
    assert not any("reverted" in text for text in texts)        # variant B never writes a day it did not confirm
