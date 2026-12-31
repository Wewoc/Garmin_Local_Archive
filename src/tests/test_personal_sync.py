# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
tests/test_personal_sync.py
Garmin Local Archive — Sync Garmin and Daily Sync in variant B (v1.7.9.7, block P6e-2)

Variant B starts the Personal run entry (garmin_personal_entry.py) from the Sync Garmin button and from the Daily Sync
chain, without the garminconnect steps of variant A (connection test, repair questions, live fetch, timer). Variant A
stays as it is; only the return values of run_collector are new. Every app, folder, key and process function is a
stand-in: nothing is started, the real Credential Manager, the network and the real data folder are never reached. The
marker plays the Garmin password.

Run from the project folder:
    python -m pytest tests/test_personal_sync.py -v
"""

from unittest.mock import MagicMock, patch

import pytest

MARKER = "MARKER-PASSWORD-7f3a91cc-not-a-real-password"
FOLDER = "D:/test/archive"
EMAIL = "someone@example.test"

UNKNOWN_LINE = ("\u2717 The build variant is not known (BUILD_VARIANT in garmin/build_variant.py "
                "must be \"A\" or \"B\"). Nothing was started.")
NO_FOLDER_LINE = "\u2717 Sync Garmin: set the data folder in the settings first. Nothing was started."


def _variant(monkeypatch, value):
    import build_variant
    monkeypatch.setattr(build_variant, "BUILD_VARIANT", value)


def _app(verified=False):
    """A minimal app stub: the settings the sync reads, the log and the objects the variant-A chain touches."""
    import threading
    app = MagicMock()
    app.logged = []
    app._log = lambda text: app.logged.append(text)
    app._connection_verified = verified
    app._is_running.return_value = False
    app._ctx_running = False
    app._timer_active = False
    app._timer_stop = threading.Event()
    app.settings = {"backup_raw_backfill_asked": True}
    app._panel_settings._collect_settings.return_value = {
        "email": EMAIL, "password": MARKER, "base_dir": FOLDER,
        "sync_mode": "recent", "sync_days": "90",
    }
    return app


def _panel(app):
    panel = MagicMock()
    panel._app = app
    return panel


class Stands:
    """Stand-ins for the folder helper, the live fetch and the message box; the order of the calls is recorded."""

    def __init__(self, monkeypatch, app):
        from app import archive_env
        from app.outputs import sync

        self.order = []
        self.applied = []
        self.apply_error = None
        self.live = MagicMock()
        self.box = MagicMock()
        monkeypatch.setattr(archive_env, "apply_base_dir", self._apply)
        monkeypatch.setattr(sync, "run_live_fetch", self.live)
        monkeypatch.setattr(sync, "QMessageBox", self.box)
        app._run.side_effect = lambda *a, **k: self.order.append("run")

    def _apply(self, text):
        self.order.append("apply")
        self.applied.append(text)
        if self.apply_error is not None:
            raise self.apply_error
        return MagicMock()


# ── the routing check ──────────────────────────────────────────────────────

def test_route_variant_a_is_a_and_logs_nothing(monkeypatch):
    from app import a_only_guard
    _variant(monkeypatch, "A")
    app = _app()
    assert a_only_guard.route(app) == "A"
    assert app.logged == [] and app.method_calls == []


def test_route_variant_b_is_b_and_logs_nothing(monkeypatch):
    from app import a_only_guard
    _variant(monkeypatch, "B")
    app = _app()
    assert a_only_guard.route(app) == "B"
    assert app.logged == [] and app.method_calls == []


@pytest.mark.parametrize("value", ["X", "", None, "a", "AB", 1])
def test_route_unknown_variant_is_none_with_one_fixed_line(monkeypatch, value):
    from app import a_only_guard
    _variant(monkeypatch, value)
    app = _app()
    assert a_only_guard.route(app) is None
    assert app.logged == [UNKNOWN_LINE]


def test_route_and_blocked_say_the_same_for_an_unknown_variant(monkeypatch):
    from app import a_only_guard
    _variant(monkeypatch, "X")
    app = _app()
    a_only_guard.blocked(app, "Sync Garmin")
    a_only_guard.route(app)
    assert app.logged == [UNKNOWN_LINE, UNKNOWN_LINE]


def test_route_lets_any_other_error_through(monkeypatch):
    import build_variant
    from app import a_only_guard

    def boom():
        raise RuntimeError("not a variant problem")

    monkeypatch.setattr(build_variant, "is_personal_variant", boom)
    app = _app()
    with pytest.raises(RuntimeError):
        a_only_guard.route(app)
    assert app.logged == []


# ── Sync Garmin in variant B ───────────────────────────────────────────────

def test_b_starts_the_entry_and_nothing_else(monkeypatch):
    from app.outputs import sync
    _variant(monkeypatch, "B")
    app = _app()
    st = Stands(monkeypatch, app)
    done = MagicMock()
    assert sync.run_collector(_panel(app), on_done=done) is True
    assert st.applied == [FOLDER]
    assert st.order == ["apply", "run"]
    assert app._run.call_count == 1
    args, kwargs = app._run.call_args
    assert args == ("garmin_personal_entry.py",)
    assert sorted(kwargs) == ["enable_stop", "env_overrides", "on_done", "on_success"]
    assert kwargs["enable_stop"] is True
    assert kwargs["env_overrides"] == {"GARMIN_EMAIL": "", "GARMIN_PASSWORD": ""}
    assert callable(kwargs["on_done"]) and kwargs["on_done"] is not done
    assert not done.called


def test_b_runs_none_of_the_variant_a_steps(monkeypatch):
    from app.outputs import sync
    _variant(monkeypatch, "B")
    app = _app()
    st = Stands(monkeypatch, app)
    sync.run_collector(_panel(app), on_done=MagicMock())
    assert app._panel_connection.method_calls == []              # no connection test
    assert app._panel_archive.method_calls == []                 # no repair, migration or failed-days question
    assert app._panel_timer.method_calls == []                   # no timer
    assert app._timer_stop.is_set() is False and app._timer_active is False
    assert not st.live.called and not st.box.question.called and not st.box.warning.called
    assert app._panel_settings._collect_settings.call_count == 1
    assert app.logged == []


def test_b_collector_script_is_never_started(monkeypatch):
    from app.outputs import sync
    _variant(monkeypatch, "B")
    app = _app(verified=True)
    Stands(monkeypatch, app)
    sync.run_collector(_panel(app))
    assert all("garmin_collector" not in str(c) for c in app._run.call_args_list)
    app2 = _app(verified=False)
    Stands(monkeypatch, app2)
    sync.run_collector(_panel(app2))
    assert all("garmin_collector" not in str(c) for c in app2._run.call_args_list)
    assert app2._panel_connection._run_connection_test.called is False


def test_b_done_refreshes_the_archive_info_then_calls_on_done_and_no_live_fetch(monkeypatch):
    from app.outputs import sync
    _variant(monkeypatch, "B")
    app = _app()
    st = Stands(monkeypatch, app)
    seen = []
    app._panel_archive._refresh_archive_info.side_effect = lambda: seen.append("refresh")
    sync.run_collector(_panel(app), on_done=lambda: seen.append("on_done"))
    app._run.call_args.kwargs["on_done"]()
    assert seen == ["refresh", "on_done"]
    assert not st.live.called
    assert app._panel_timer.method_calls == []


@pytest.mark.parametrize("success, stopped, fetches", [
    (True, False, 1),      # exit code 0: the live fetch follows
    (True, True, 0),       # stopped by the user
    (False, False, 0),     # failed run (429, key, locked store): no further request
])
def test_b_live_fetch_follows_only_a_successful_run(monkeypatch, success, stopped, fetches):
    from app.outputs import sync
    _variant(monkeypatch, "B")
    app = _app()
    app._sync_stopped = stopped
    st = Stands(monkeypatch, app)
    seen = []
    st.live.side_effect = lambda panel: seen.append("live")
    sync.run_collector(_panel(app), on_done=lambda: seen.append("on_done"))
    kwargs = app._run.call_args.kwargs
    if success:
        kwargs["on_success"]()
    kwargs["on_done"]()
    assert st.live.call_count == fetches
    assert seen == ["live"] * fetches + ["on_done"]


def test_b_done_without_on_done_does_not_fail(monkeypatch):
    from app.outputs import sync
    _variant(monkeypatch, "B")
    app = _app()
    Stands(monkeypatch, app)
    sync.run_collector(_panel(app))
    app._run.call_args.kwargs["on_done"]()
    assert app._panel_archive._refresh_archive_info.call_count == 1


def test_b_the_password_never_reaches_the_run_or_the_log(monkeypatch):
    from app.outputs import sync
    _variant(monkeypatch, "B")
    app = _app()
    Stands(monkeypatch, app)
    sync.run_collector(_panel(app))
    assert MARKER not in repr(app._run.call_args_list) and MARKER not in repr(app.logged)
    assert EMAIL not in repr(app._run.call_args_list) and EMAIL not in repr(app.logged)


def test_b_needs_no_garmin_account(monkeypatch):
    """Variant B has no e-mail or password in use (the fields are hidden): empty values do not stop the run."""
    from app.outputs import sync
    _variant(monkeypatch, "B")
    app = _app()
    app._panel_settings._collect_settings.return_value = {"email": "", "password": "", "base_dir": FOLDER}
    Stands(monkeypatch, app)
    assert sync.run_collector(_panel(app)) is True
    assert app._run.call_count == 1 and app.logged == []


def test_b_empty_data_folder_is_a_fixed_line_and_nothing_starts(monkeypatch):
    from app.outputs import sync
    _variant(monkeypatch, "B")
    app = _app()
    app._panel_settings._collect_settings.return_value = {"email": EMAIL, "password": MARKER, "base_dir": ""}
    st = Stands(monkeypatch, app)
    st.apply_error = ValueError("The data folder (base_dir) must be a non-empty text.")
    done = MagicMock()
    assert sync.run_collector(_panel(app), on_done=done) is False
    assert app.logged == [NO_FOLDER_LINE]
    assert app._run.call_count == 0 and not done.called


def test_b_missing_base_dir_key_is_the_same_fixed_line(monkeypatch):
    from app.outputs import sync
    _variant(monkeypatch, "B")
    app = _app()
    app._panel_settings._collect_settings.return_value = {"email": EMAIL, "password": MARKER}
    st = Stands(monkeypatch, app)
    st.apply_error = ValueError("must be a non-empty text")
    assert sync.run_collector(_panel(app)) is False
    assert app.logged == [NO_FOLDER_LINE]
    assert app._run.call_count == 0


def test_b_other_folder_errors_name_the_type_only(monkeypatch):
    from app.outputs import sync
    _variant(monkeypatch, "B")
    app = _app()
    st = Stands(monkeypatch, app)
    st.apply_error = OSError(f"cannot reload from {FOLDER} with {MARKER}")
    assert sync.run_collector(_panel(app)) is False
    assert app.logged == ["\u2717 Sync Garmin: the data folder could not be applied (OSError). Nothing was started."]
    assert FOLDER not in repr(app.logged) and MARKER not in repr(app.logged)
    assert app._run.call_count == 0


def test_b_a_run_under_way_starts_nothing_and_leaves_the_config_alone(monkeypatch):
    from app.outputs import sync
    _variant(monkeypatch, "B")
    app = _app()
    app._is_running.return_value = True
    st = Stands(monkeypatch, app)
    done = MagicMock()
    assert sync.run_collector(_panel(app), on_done=done) is False
    assert app.logged == ["\u2717 Sync Garmin: another operation is still running -- please wait. Nothing was started."]
    assert st.applied == [] and app._run.call_count == 0 and not done.called
    assert app._panel_settings._collect_settings.call_count == 0


def test_b_a_context_sync_under_way_starts_nothing_and_leaves_the_config_alone(monkeypatch):
    """The folder helper reloads garmin_config for the whole process: not while the context sync reads it (as the Force-Refetch)."""
    from app.outputs import sync
    _variant(monkeypatch, "B")
    app = _app()
    app._ctx_running = True
    st = Stands(monkeypatch, app)
    done = MagicMock()
    assert sync.run_collector(_panel(app), on_done=done) is False
    assert app.logged == ["\u2717 Sync Garmin: another operation is still running -- please wait. Nothing was started."]
    assert st.applied == [] and app._run.call_count == 0 and not done.called
    assert app._panel_settings._collect_settings.call_count == 0


def test_b_the_folder_is_the_one_in_the_field_like_variant_a(monkeypatch):
    """The run gets the folder of the settings field (as the process start does), not a different saved one."""
    from app.outputs import sync
    _variant(monkeypatch, "B")
    app = _app()
    app.settings = {"base_dir": "D:/some/other/saved/folder"}
    st = Stands(monkeypatch, app)
    sync.run_collector(_panel(app))
    assert st.applied == [FOLDER]


def test_b_the_chain_goes_on_when_the_archive_refresh_fails(monkeypatch):
    from app.outputs import sync
    _variant(monkeypatch, "B")
    app = _app()
    Stands(monkeypatch, app)
    app._panel_archive._refresh_archive_info.side_effect = RuntimeError("refresh failed")
    seen = []
    sync.run_collector(_panel(app), on_done=lambda: seen.append("on_done"))
    with pytest.raises(RuntimeError):
        app._run.call_args.kwargs["on_done"]()
    assert seen == ["on_done"]


def test_unknown_variant_starts_nothing(monkeypatch):
    from app.outputs import sync
    _variant(monkeypatch, "X")
    app = _app()
    st = Stands(monkeypatch, app)
    assert sync.run_collector(_panel(app), on_done=MagicMock()) is False
    assert app.logged == [UNKNOWN_LINE]
    assert app._run.call_count == 0 and st.applied == []
    assert app._panel_settings._collect_settings.call_count == 0


# ── Sync Garmin in variant A: unchanged, only the return values are new ────

def test_a_missing_email_returns_false(monkeypatch):
    from app.outputs import sync
    _variant(monkeypatch, "A")
    app = _app()
    app._panel_settings._collect_settings.return_value = {"email": "", "password": "", "base_dir": FOLDER}
    st = Stands(monkeypatch, app)
    assert sync.run_collector(_panel(app)) is False
    assert app.logged == ["\u2717 Email or password missing."]
    assert app._run.call_count == 0 and st.applied == []


def test_a_verified_connection_starts_the_collector(monkeypatch):
    from app.outputs import sync
    _variant(monkeypatch, "A")
    app = _app(verified=True)
    st = Stands(monkeypatch, app)
    assert sync.run_collector(_panel(app)) is True
    assert app._run.call_count == 1
    assert app._run.call_args.args == ("garmin_collector.py",)
    assert app._run.call_args.kwargs["enable_stop"] is True
    assert "env_overrides" in app._run.call_args.kwargs
    assert st.applied == []                                       # variant A does not touch the folder helper
    assert app._panel_connection._run_connection_test.called is False


def test_a_unverified_connection_runs_the_test_first(monkeypatch):
    from app.outputs import sync
    _variant(monkeypatch, "A")
    app = _app(verified=False)
    st = Stands(monkeypatch, app)
    assert sync.run_collector(_panel(app)) is True
    assert app._run.call_count == 0
    assert app._panel_connection._run_connection_test.call_count == 1
    app._panel_connection._run_connection_test.call_args.kwargs["on_success"]()
    assert app._run.call_args.args == ("garmin_collector.py",)
    assert st.applied == []


def test_a_done_still_resumes_the_timer_refreshes_and_fetches_live(monkeypatch):
    from app.outputs import sync
    _variant(monkeypatch, "A")
    app = _app(verified=True)
    app._timer_active = False
    st = Stands(monkeypatch, app)
    seen = []
    sync.run_collector(_panel(app), on_done=lambda: seen.append("on_done"))
    app._run.call_args.kwargs["on_done"]()
    assert app._panel_timer._timer_resume_after_sync.call_count == 1
    assert app._panel_archive._refresh_archive_info.call_count == 1
    assert st.live.call_count == 1 and seen == ["on_done"]


# ── Daily Sync and Update Live in the home panel ───────────────────────────

class _Dialog(Exception):
    """Raised instead of the gap dialog, to see that the dialog would have been built."""


def _home(app, gap=0):
    home = MagicMock()
    home._app = app
    home._detect_gap.return_value = gap
    return home


def _daily(home):
    from app.panel_home import PanelHome
    return PanelHome._on_daily_sync(home)


def test_daily_b_no_dialog_even_with_a_large_gap_and_the_chain_starts(monkeypatch):
    from app import panel_home
    _variant(monkeypatch, "B")
    monkeypatch.setattr(panel_home, "QDialog", MagicMock(side_effect=_Dialog))
    app = _app()
    home = _home(app, gap=30)
    app._panel_outputs._run_collector.return_value = True
    _daily(home)
    assert app._panel_outputs._run_collector.call_count == 1
    home._daily_sync_btn.setEnabled.assert_called_once_with(False)
    assert app.logged == []


def test_daily_a_large_gap_still_asks(monkeypatch):
    from app import panel_home
    _variant(monkeypatch, "A")
    monkeypatch.setattr(panel_home, "QDialog", MagicMock(side_effect=_Dialog))
    app = _app()
    home = _home(app, gap=9)
    with pytest.raises(_Dialog):
        _daily(home)
    assert app._panel_outputs._run_collector.call_count == 0
    assert home._daily_sync_btn.setEnabled.call_count == 0


def test_daily_a_small_gap_does_not_ask(monkeypatch):
    from app import panel_home
    _variant(monkeypatch, "A")
    monkeypatch.setattr(panel_home, "QDialog", MagicMock(side_effect=_Dialog))
    app = _app()
    home = _home(app, gap=7)
    app._panel_outputs._run_collector.return_value = True
    _daily(home)
    assert app._panel_outputs._run_collector.call_count == 1


def test_daily_button_is_free_again_when_nothing_started(monkeypatch):
    from app import panel_home
    for variant in ("A", "B"):
        _variant(monkeypatch, variant)
        monkeypatch.setattr(panel_home, "QDialog", MagicMock(side_effect=_Dialog))
        app = _app()
        home = _home(app, gap=0)
        app._panel_outputs._run_collector.return_value = False
        _daily(home)
        assert [c.args[0] for c in home._daily_sync_btn.setEnabled.call_args_list] == [False, True], variant


def test_daily_button_stays_locked_while_a_run_is_under_way(monkeypatch):
    from app import panel_home
    _variant(monkeypatch, "B")
    monkeypatch.setattr(panel_home, "QDialog", MagicMock(side_effect=_Dialog))
    app = _app()
    home = _home(app)
    app._panel_outputs._run_collector.return_value = True
    _daily(home)
    assert [c.args[0] for c in home._daily_sync_btn.setEnabled.call_args_list] == [False]


def test_daily_chain_runs_context_dashboards_export_and_then_frees_the_button(monkeypatch):
    from app import panel_home
    _variant(monkeypatch, "B")
    monkeypatch.setattr(panel_home, "QDialog", MagicMock(side_effect=_Dialog))
    app = _app()
    home = _home(app)
    out = app._panel_outputs
    out._run_collector.return_value = True
    _daily(home)
    out._run_collector.call_args.kwargs["on_done"]()
    out._run_context_sync.call_args.kwargs["on_done"]()
    out._run_all_dashboards.call_args.kwargs["on_done"]()
    out._run_export_auto.call_args.kwargs["on_done"]()
    assert [c.args[0] for c in home._daily_sync_btn.setEnabled.call_args_list] == [False, True]


def test_daily_unknown_variant_starts_nothing_and_never_locks_the_button(monkeypatch):
    from app import panel_home
    _variant(monkeypatch, "X")
    monkeypatch.setattr(panel_home, "QDialog", MagicMock(side_effect=_Dialog))
    app = _app()
    home = _home(app, gap=30)
    _daily(home)
    assert app.logged == [UNKNOWN_LINE]
    assert app._panel_outputs._run_collector.call_count == 0
    assert home._daily_sync_btn.setEnabled.call_count == 0
    assert home._detect_gap.call_count == 0


def test_update_live_in_b_hands_over_without_a_line(monkeypatch):
    from app.panel_home import PanelHome
    _variant(monkeypatch, "B")
    app = _app()
    home = _home(app)
    PanelHome._on_update_live(home)
    assert app.logged == []                                      # run_live_fetch says it after its checks
    assert app._panel_outputs._run_live_fetch.call_count == 1


def test_update_live_with_an_unknown_variant_starts_nothing(monkeypatch):
    from app.panel_home import PanelHome
    _variant(monkeypatch, "X")
    app = _app()
    home = _home(app)
    PanelHome._on_update_live(home)
    assert app.logged == [UNKNOWN_LINE]
    assert app._panel_outputs._run_live_fetch.call_count == 0


def _live_world(monkeypatch, app, apply_error=None):
    from app import archive_env
    from app.outputs import sync
    order = []

    def apply(text):
        order.append(("apply", text))
        if apply_error is not None:
            raise apply_error

    class _Thread:
        def __init__(self, *args, **kwargs):
            pass

        def start(self):
            order.append(("thread",))

    monkeypatch.setattr(archive_env, "apply_base_dir", apply)
    monkeypatch.setattr(sync.threading, "Thread", _Thread)
    sync.run_live_fetch(_panel(app))
    return order


def test_b_live_fetch_applies_the_folder_then_starts_the_thread(monkeypatch):
    _variant(monkeypatch, "B")
    app = _app()
    assert _live_world(monkeypatch, app) == [("apply", FOLDER), ("thread",)]
    assert len(app.logged) == 1 and "Updating Live Tracking" in app.logged[0]


def test_b_live_thread_calls_the_fetch_and_neither_sets_env_nor_reads_widgets(monkeypatch):
    """The worker is run here: in B it must reach fetch_live, without apply_env and without reading the settings again."""
    import importlib
    import garmin_live_fetch
    from app import archive_env
    from app.outputs import sync
    _variant(monkeypatch, "B")
    app = _app()

    class _Now:
        def __init__(self, target=None, **kwargs):
            self.target = target

        def start(self):
            self.target()

    fetch = MagicMock(return_value={"ok": False, "failed_endpoints": []})
    env = MagicMock()
    monkeypatch.setattr(archive_env, "apply_base_dir", lambda text: None)
    monkeypatch.setattr(sync.threading, "Thread", _Now)
    monkeypatch.setattr(sync._controller, "apply_env", env)
    monkeypatch.setattr(importlib, "reload", lambda module: module)
    monkeypatch.setattr(garmin_live_fetch, "fetch_live", fetch)
    sync.run_live_fetch(_panel(app))
    assert fetch.call_count == 1
    assert not env.called
    assert app._panel_settings._collect_settings.call_count == 1


@pytest.mark.parametrize("busy", ["running", "context"])
def test_b_live_fetch_under_a_run_touches_nothing(monkeypatch, busy):
    _variant(monkeypatch, "B")
    app = _app()
    app._is_running.return_value = busy == "running"
    app._ctx_running = busy == "context"
    assert _live_world(monkeypatch, app) == []
    assert len(app.logged) == 1 and app.logged[0].startswith("\u2717 Update Live: another operation")


@pytest.mark.parametrize("error, words", [(ValueError(), "set the data folder"), (OSError("x"), "(OSError)")])
def test_b_live_fetch_without_a_usable_folder_starts_nothing(monkeypatch, error, words):
    _variant(monkeypatch, "B")
    app = _app()
    assert _live_world(monkeypatch, app, apply_error=error) == [("apply", FOLDER)]
    assert len(app.logged) == 1 and words in app.logged[0]


def test_update_live_in_a_says_so_then_fetches(monkeypatch):
    from app.panel_home import PanelHome
    _variant(monkeypatch, "A")
    app = _app()
    home = _home(app)
    PanelHome._on_update_live(home)
    assert app.logged == ["\U0001F504  Updating Live Tracking ..."]
    assert app._panel_outputs._run_live_fetch.call_count == 1


def test_a_live_fetch_takes_its_own_way_with_the_saved_delays(monkeypatch):
    """Variant A: no personal-API steps (no folder call, no busy check, no log line); the delays reach the environment."""
    import importlib
    import garmin_live_fetch
    from app import archive_env
    from app.outputs import sync
    _variant(monkeypatch, "A")
    app = _app()
    app._is_running.return_value = True                        # only variant B refuses under a run
    app._panel_settings._collect_settings.return_value = {
        "base_dir": FOLDER, "request_delay_min": "7.5", "request_delay_max": "9.5"}

    class _Now:
        def __init__(self, target=None, **kwargs):
            self.target = target

        def start(self):
            self.target()

    fetch = MagicMock(return_value={"ok": False, "failed_endpoints": []})
    env, folder = MagicMock(), MagicMock()
    monkeypatch.setattr(archive_env, "apply_base_dir", folder)
    monkeypatch.setattr(sync.threading, "Thread", _Now)
    monkeypatch.setattr(sync._controller, "apply_env", env)
    monkeypatch.setattr(importlib, "reload", lambda module: module)
    monkeypatch.setattr(garmin_live_fetch, "fetch_live", fetch)
    sync.run_live_fetch(_panel(app))
    assert fetch.call_count == 1 and not folder.called
    assert not any("Update Live" in line or "Updating Live Tracking" in line for line in app.logged)
    env.assert_called_once_with({"GARMIN_OUTPUT_DIR": FOLDER, "GARMIN_REQUEST_DELAY_MIN": "7.5",
                                 "GARMIN_REQUEST_DELAY_MAX": "9.5"})


# ── the delegate and the contract with the process start ──────────────────

def test_the_outputs_delegate_passes_the_return_value_on():
    from app.panel_outputs import PanelOutputs
    me = MagicMock()
    cb = MagicMock()
    for value in (True, False):
        with patch("app.panel_outputs.sync.run_collector", return_value=value) as rc:
            assert PanelOutputs._run_collector(me, on_done=cb) is value
            rc.assert_called_once_with(me, on_done=cb)


def test_blank_overrides_really_blank_the_environment_of_the_run(tmp_path):
    """The Garmin account stays in the settings (hidden in variant B); the overrides of the B start must blank it
    in the environment of the run, as both _run implementations merge them last."""
    from app import garmin_app_controller as ctl
    s = {"base_dir": str(tmp_path), "email": EMAIL, "password": MARKER, "sync_mode": "recent", "sync_days": "90",
         "request_delay_min": "5.0", "request_delay_max": "20.0"}
    env = ctl.build_env_dict(s)
    assert env["GARMIN_PASSWORD"] == MARKER and env["GARMIN_EMAIL"] == EMAIL      # the premise: it is in there
    env.update({"GARMIN_EMAIL": "", "GARMIN_PASSWORD": ""})
    assert env["GARMIN_PASSWORD"] == "" and env["GARMIN_EMAIL"] == ""
    assert MARKER not in repr(env) and EMAIL not in repr(env)
    assert MARKER not in repr(ctl.snapshot_env(env))
