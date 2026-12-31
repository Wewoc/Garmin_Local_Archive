# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
tests/test_gaps_access.py
Gaps the mutation round of v1.7.9.10 found around the access to Garmin and the key, and in the two window functions
that start something: answers of the Personal API, the pause between requests, the days left out, the stored format
of the key, the guard of the variants and the Body Battery question of "Sync Garmin".
No network: the session is a stand-in. No key store: nothing here reads or writes a key.
"""

import os
import sys
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_SRC = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_SRC))
sys.path.insert(0, str(_SRC / "garmin"))

import garmin_personal_api as pa  # noqa: E402
import garmin_personal_key as pkey  # noqa: E402
import garmin_personal_orchestrator as orch  # noqa: E402
import garmin_redact  # noqa: E402

KEY = "PKEY-sentinel-0123456789abcdef"
TOKEN = "header.payload-long-enough.signature"
DAY = date(2026, 3, 1)


class _Resp:
    def __init__(self, status, text):
        self.status_code = status
        self.text = text


class _Session:
    def __init__(self, post, get=None):
        self.post_answer, self.get_answer = post, get

    def post(self, url, headers=None, timeout=None):
        return self.post_answer

    def get(self, url, params=None, headers=None, timeout=None):
        return self.get_answer

    def close(self):
        pass


def _api(post, get=None, now=lambda: 1000.0, sleeps=None):
    garmin_redact.clear_secrets()
    sleeps = [] if sleeps is None else sleeps
    return pa.PersonalApi(key=KEY, session=_Session(post, get), clock=now, sleep=sleeps.append)


@pytest.mark.parametrize("status", [100, 199, 300, 302, 500])
def test_an_answer_that_is_no_success_never_gives_a_token(status):
    api = _api(_Resp(status, TOKEN))
    with pytest.raises(pa.PersonalRequestError):
        api.connect()


@pytest.mark.parametrize("status", [100, 199, 300, 302, 500])
def test_an_answer_that_is_no_success_never_gives_data(status):
    api = _api(_Resp(200, TOKEN), _Resp(status, '{"a": 1}'))
    api.connect()
    with pytest.raises(pa.PersonalRequestError):
        api.fetch_day("sleep_day", DAY)


@pytest.mark.parametrize("status", [200, 201, 299])
def test_every_success_status_gives_the_token_and_the_data(status):
    api = _api(_Resp(status, TOKEN), _Resp(status, '{"a": 1}'))
    api.connect()
    assert api.fetch_day("sleep_day", DAY) == (status, {"a": 1})


@pytest.mark.parametrize("start", [0.2, 1000.0])            # a clock that has just started, and one that has run long
def test_the_next_request_waits_for_the_rest_of_the_delay(start):
    now, sleeps = [start], []
    api = _api(_Resp(200, TOKEN), now=lambda: now[0], sleeps=sleeps)
    api._before_request("x")
    now[0] += 0.3
    api._before_request("x")
    assert sleeps == [pytest.approx(pa.REQUEST_DELAY_SECONDS - 0.3)]


def test_a_day_that_is_in_raw_or_in_the_bulk_store_is_not_fetched_again(monkeypatch):
    seen = []

    def _select(today, start, window, own, elsewhere, *args, **kw):
        seen.append(set(elsewhere))
        return [], 0

    monkeypatch.setattr(orch, "_config_problem", lambda stop: None)
    monkeypatch.setattr(orch, "_first_day", lambda: "2026-01-01")
    monkeypatch.setattr(orch.sync, "resolve_date_range", lambda first: (DAY, date(2026, 3, 5)))
    monkeypatch.setattr(orch, "_own_days", lambda: [])
    monkeypatch.setattr(orch.fin, "day_files", lambda folder, prefix: {"2026-03-01", "2026-03-02"})
    monkeypatch.setattr(orch.bulk, "list_days", lambda: ["2026-03-02", "2026-03-03"])
    monkeypatch.setattr(orch.writer, "load_empty_answers", lambda: {})
    monkeypatch.setattr(orch.prun, "select_days", _select)
    monkeypatch.setattr(orch, "_end", lambda *args: None)
    orch._prepare({}, None, date(2026, 3, 6))
    assert seen and seen[0] == {"2026-03-01", "2026-03-02", "2026-03-03"}


def test_the_stored_format_of_the_key_is_fixed():
    """Changing one of these makes a key that is already stored unreadable."""
    assert (pkey._SALT_LEN, pkey._NONCE_LEN, pkey._TAG_LEN) == (16, 12, 16)


def test_an_unknown_variant_blocks_and_says_so(monkeypatch):
    import build_variant
    from app import a_only_guard
    monkeypatch.setattr(build_variant, "BUILD_VARIANT", "X")
    app = MagicMock()
    assert a_only_guard.blocked(app, "Sync Garmin") is True
    app._log.assert_called_once()


def test_without_a_usable_data_folder_save_and_remove_stay_locked():
    from app import key_mask
    mask = MagicMock()
    key_mask.KeyMask._show_problem(mask, "no folder")
    assert (mask._state["can_save"], mask._state["can_remove"]) == (False, False)


@pytest.mark.parametrize("answer", [True, False])
def test_the_body_battery_repair_runs_only_after_yes(monkeypatch, answer):
    import build_variant
    from app.outputs import sync
    monkeypatch.setattr(build_variant, "BUILD_VARIANT", "A")
    app = MagicMock()
    app._connection_verified = True
    app._timer_active = False
    app.settings = {"backup_raw_backfill_asked": True}
    app._panel_settings._collect_settings.return_value = {
        "email": "a@b.invalid", "password": "x", "base_dir": "nowhere", "sync_mode": "recent", "sync_days": "90"}
    archive = app._panel_archive
    archive._check_failed_days_popup.return_value = False
    for name in ("_check_schema_migration", "_check_resting_hr_repair", "_check_device_repair",
                 "_check_prediction_repair", "_check_prediction_catchup", "_check_bulk_rebuild",
                 "_check_track_migration"):
        getattr(archive, name).return_value = None
    archive._check_body_battery_repair.return_value = answer
    panel = MagicMock()
    panel._app = app
    assert sync.run_collector(panel) is True
    env = app._run.call_args.kwargs["env_overrides"]
    assert ("GARMIN_BODY_BATTERY_REPAIR" in env) is answer


@pytest.mark.parametrize("variant, threads", [("A", 1), ("B", 1), ("X", 0)])
def test_update_live_starts_one_thread_in_a_known_variant(monkeypatch, variant, threads):
    import build_variant
    from app import archive_env
    from app.outputs import sync
    monkeypatch.setattr(build_variant, "BUILD_VARIANT", variant)
    monkeypatch.setattr(archive_env, "apply_base_dir", lambda text: None)
    started = []

    class _Thread:
        def __init__(self, *args, **kw):
            pass

        def start(self):
            started.append(1)

    monkeypatch.setattr(sync.threading, "Thread", _Thread)
    panel = MagicMock()
    panel._app._is_running.return_value = False
    panel._app._ctx_running = False
    sync.run_live_fetch(panel)
    assert len(started) == threads


def test_the_dialogs_of_the_force_refetch_answer_with_a_number(monkeypatch):
    """QDialog.exec() of a real dialog returns an int, not the enum member."""
    from test_force_refetch_personal import ACCEPTED, _World
    world = _World(monkeypatch)
    world.select_result = world.review_result = int(ACCEPTED.value if hasattr(ACCEPTED, "value") else ACCEPTED)
    world.leaf.preview_ret = {"ok": True, "stop_reason": None, "message": "x", "results": [
        {"date": "2026-12-01", "error": None, "writable": True, "_responses": {}, "_raw": {}, "fields_changed": [],
         "quality_before": "standard", "quality_after": "high", "had_prior_data": True}]}
    world.run()
    assert len(world.leaf.preview_calls) == 1 and len(world.leaf.commit_calls) == 1
