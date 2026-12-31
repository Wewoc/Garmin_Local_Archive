# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
tests/conftest.py
Garmin Local Archive — pytest configuration

Provides shared fixtures for pytest-qt tests (test_qt_app.py).
The existing test_app_logic.py is a standalone script and does not use pytest.
"""

import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

# ── Home of the test run — keep this block ABOVE every import of the app ───────────────────────────────────────────
# GarminApp reads ~/.garmin_archive_settings.json (base_dir = the real archive on a developer machine), the archive panel
# then writes index.html into that archive, and the window overwrites ~/.garmin_gui_lock (the PID file daily_update's
# auto-apply reads). SETTINGS_FILE and PRESETS_FILE are made at import time from Path.home(), which reads USERPROFILE
# when it is called. So the home is pointed at an empty temporary folder before anything of the app is imported; no
# settings file is put there, the defaults of the program apply. Guard 7j in test_static.py keeps this order;
# test_home_isolated.py checks the result.
os.environ["GLA_REAL_HOME_FOR_TEST"] = str(Path.home())   # only test_home_isolated.py uses it (stat, never a write)
_TEST_HOME = Path(tempfile.mkdtemp(prefix="gla_home_"))
os.environ["USERPROFILE"] = str(_TEST_HOME)
os.environ["HOME"] = str(_TEST_HOME)
atexit.register(shutil.rmtree, _TEST_HOME, ignore_errors=True)

# ── sys.path — mirrors the structure of test_app_logic.py ─────────────────────
_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(_ROOT))
sys.path.insert(0, str(_ROOT / "app"))
sys.path.insert(0, str(_ROOT / "garmin"))
sys.path.insert(0, str(_ROOT / "context"))
sys.path.insert(0, str(_ROOT / "diary"))   # DIARY v1.7.8
sys.path.insert(0, str(_ROOT / "maps"))
sys.path.insert(0, str(_ROOT / "dashboards"))
sys.path.insert(0, str(_ROOT / "layouts"))

# ── Script-style test files (support.py's check()/summary(), not pytest) ──────
# summary() calls sys.exit() at import time — a bare `pytest` run here would
# crash mid-collection. Run these via `python tests/test_X.py` or run_tests.ps1.
collect_ignore = [
    "test_local.py",
    "test_basics.py",
    "test_atomic_io.py",          # v1.7.8.2 — the atomic-write helper (Block 8)
    "test_security.py",
    "test_redact.py",
    "test_personal_key.py",       # v1.7.9.2 — the Personal API key store (P1a)
    "test_personal_api.py",       # v1.7.9.2 — the Personal API access module (P1b)
    "test_personal_adapter.py",   # v1.7.9.2 — the Personal API adapter into the raw day (P1c)
    "test_density.py",            # v1.7.9.4 — the measure of content and the rule "more content wins" (P3a)
    "test_personal_writer.py",    # v1.7.9.3 — the Personal store, sole writer of personal/ (P2a, P2c-1)
    "test_personal_run.py",       # v1.7.9.3 — the Personal run: which days to fetch (P2c-1)
    "test_personal_day.py",       # v1.7.9.3 — the Personal run: one day (P2c-2a)
    "test_personal_orchestrator.py",  # v1.7.9.3 — the Personal run: days, connect, loop, marks (P2c-2b-2)
    "test_personal_finish.py",    # v1.7.9.4 — after the Personal run: summary, entry and mark of the Personal days (P3c-2b)
    "test_personal_force.py",     # v1.7.9.6 — the Personal Force-Refetch: preview, commit, finish (P5c-1, P5c-2b)
    "test_mcp_stdio.py",          # MCP-stdio S2 — the start parameter --stdio
    "test_mcp_sync_lock.py",      # MCP-stdio S1 — the lock against cache syncs of two processes
    "test_personal_lock.py",      # v1.7.9.7 — the lock against two runs that write the Personal store (P6c-1)
    "test_session_log.py",        # v1.7.9.7 — the session log file of one run (P6e-1)
    "test_personal_entry.py",     # v1.7.9.7 — the entry point of the Personal run (P6e-1)
    "test_personal_force_run.py", # v1.7.9.7 — the flow of the Personal Force-Refetch (P6f-1)
    "test_variant.py",            # v1.7.9.7 — the variant constant, the selection script and the two requirements files (P6a)
    "test_key_status.py",         # v1.7.9.7 — the state of the stored Personal API key for the key mask (P6d-1)
    "test_archive_env.py",        # v1.7.9.7 — the shared pre-step: set GARMIN_OUTPUT_DIR, reload garmin_config (before the key mask)
    "test_api_capability.py",
    "test_normalizer.py",
    "test_validator.py",
    "test_writer.py",
    "test_quality.py",
    "test_backup.py",
    "test_backup_common.py",
    "test_backup_bulk.py",
    "test_backup_personal.py",    # v1.7.9.5 — backup of the Personal store (P4a)
    "test_source_writer.py",
    "test_container_mirror.py",
    "test_import_mirror.py",
    "test_collector.py",
    "test_garmin_import.py",
    "test_bulk_fit_reader.py",
    "test_bulk_export_scanner.py",
    "test_bulk_normalizer.py",
    "test_bulk_writer.py",
    "test_bulk_import.py",
    "test_bulk_json_import.py",
    "test_bulk_rebuild.py",
    "test_prop_bulk_store.py",      # v1.7.6.11 — property tests (hypothesis)
    "test_prop_bulk_normalizer.py", # v1.7.6.11
    "test_prop_rules.py",           # v1.7.6.11
    "test_prop_backup.py",          # v1.7.6.11
    "test_prop_personal_rules.py",  # v1.7.9.10
    "test_prop_personal_store.py",  # v1.7.9.10
    "test_fuzz_parsers.py",         # v1.7.6.11
    "test_api.py",
    "test_live_fetch.py",
    "test_silo_check.py",
    "test_silo_repair.py",
    "test_repair_resting_hr.py",  # RESTING-HR-REPAIR v1.7.5.7 — removable
    "test_repair_devices.py",     # DEVICE-REPAIR v1.7.6.9 — removable
    "test_repair_predictions.py", # PREDICTION-REPAIR v1.7.6.10 — removable
    "test_catchup_predictions.py", # PREDICTION-CATCHUP v1.7.6.11.2 — removable
    "test_repair_body_battery.py", # BODY-BATTERY-REPAIR v1.7.9.7 — removable
    "test_export_scan.py",         # EXPORT-SCAN v1.7.7 — removable
    "test_export_scan_fit.py",     # EXPORT-SCAN v1.7.7 — removable
    "test_export_scan_day.py",     # EXPORT-SCAN v1.7.7 — removable
    "test_track_migration.py",    # TRACK-MIGRATION v1.7.6.3
    "test_migration_snapshot.py", # TRACK-MIGRATION v1.7.6.3
    "test_daily_update.py",       # v1.7.6.4
    "test_force_refetch.py",
    "test_diary.py",              # DIARY v1.7.8 — removable
    "test_diary_map.py",          # DIARY v1.7.8 — removable
    "test_dash_diary.py",         # DIARY v1.7.8.1 — removable
    "test_mcp_diary.py",          # DIARY v1.7.8.1 — removable
    "test_local_context.py",
    "test_dashboard.py",
    "test_broker.py",
    "test_mcp.py",
    "test_app_logic.py",
    "test_updater.py",
    "test_static.py",
    "test_build_output.py",
]


@pytest.fixture(scope="session")
def qapp_cls():
    """Use QApplication — required by pytest-qt.
    AA_ShareOpenGLContexts must be set before QApplication is created —
    required by QtWebEngineWidgets (v1.5.4.2+)."""
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtCore import Qt
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    return QApplication


@pytest.fixture(scope="session")
def app_root():
    """Project root as Path — for file existence checks."""
    return _ROOT


@pytest.fixture(autouse=True)
def _no_browser_no_update_check(request, monkeypatch):
    """Keeps pytest tests from reaching outside the process: no real browser
    (webbrowser.open) and, for GarminApp tests (qtbot), no startup thread that
    calls GitHub's releases/latest. GarminApp.__init__ schedules
    _startup_bg_checks after 500 ms; only one _TestApp variant overrode it, the
    others hit the network whenever the event loop ran long enough. The fixture
    runs before qtbot creates the QApplication (autouse fixtures come first),
    so importing garmin_app_base here happens before any QApplication exists."""
    monkeypatch.setattr("webbrowser.open", lambda *a, **kw: True)
    if "qtbot" in request.fixturenames:
        import garmin_app_base
        monkeypatch.setattr(garmin_app_base.GarminApp, "_startup_bg_checks",
                            lambda self: None)
