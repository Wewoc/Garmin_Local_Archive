# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
tests/test_home_isolated.py
Garmin Local Archive — pytest runs use a home folder of their own (v1.7.9.7)

conftest.py points USERPROFILE and HOME at a fresh temporary folder (gla_home_...) before anything of the app is
imported. Without it, a window built by a test (GarminApp) read the real ~/.garmin_archive_settings.json, wrote
index.html into the real archive (panel_archive.py, _refresh_archive_info) and overwrote the real
~/.garmin_gui_lock (process_status.write_lock("gui"), the PID file that daily_update's auto-apply reads to tell
whether the window is open).

Run from the project folder:
    python -m pytest tests/test_home_isolated.py -v

The tests only read; nothing here writes outside the test home. The real lock file is looked at with stat, never
opened for writing.
"""

import os
import tempfile
from pathlib import Path


def _same(a, b):
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def test_home_is_the_test_home():
    home = Path.home()
    assert home.name.startswith("gla_home_")
    assert _same(home.parent, tempfile.gettempdir())
    assert home.is_dir()


def test_home_variables_agree():
    assert _same(os.environ["USERPROFILE"], Path.home())
    assert _same(os.environ["HOME"], Path.home())


def test_files_of_the_app_are_below_the_test_home():
    import garmin_app_settings
    import garmin_config
    import garmin_dashboard_presets

    for path in (garmin_app_settings.SETTINGS_FILE, garmin_dashboard_presets.PRESETS_FILE,
                 garmin_config.MCP_SERVER_CONFIG_FILE, garmin_config.MCP_LLM_CONFIG_FILE):
        assert _same(Path(path).parent, Path.home()), path


def test_default_settings_point_into_the_test_home():
    import garmin_app_settings

    assert not garmin_app_settings.SETTINGS_FILE.exists()          # no file in the test home: the defaults apply
    settings = garmin_app_settings.load_settings()
    base = Path(settings["base_dir"])
    assert _same(base.parent, Path.home())
    assert not base.exists()                                        # a folder that does not exist: write_index_html writes nothing there


def test_lock_file_goes_to_the_test_home():
    import process_status

    path = process_status._lock_path("gui")
    assert _same(path.parent, Path.home())
    assert path.name == ".garmin_gui_lock"


def test_a_window_lock_is_written_in_the_test_home_only(qtbot):
    """Builds the window as test_qt_app does (the password and the migration check are replaced, the settings are NOT:
    they are the defaults of the test home) and checks where the lock file appears. The real lock file is only stat-ed."""
    from unittest.mock import patch

    import process_status

    real_home = os.environ.get("GLA_REAL_HOME_FOR_TEST")             # set by conftest.py: the home before the redirect
    assert real_home, "conftest.py must keep the real home in GLA_REAL_HOME_FOR_TEST"
    real_lock = Path(real_home) / ".garmin_gui_lock"
    before = real_lock.stat().st_mtime_ns if real_lock.exists() else None

    with patch("garmin_app_settings.load_password", return_value=""), \
            patch("garmin_app_controller.check_migration_needed", return_value=False):
        from garmin_app_base import GarminApp

        class _TestApp(GarminApp):
            def _run(self, *a, **kw): pass
            def _is_running(self): return False
            def _stop_collector(self): pass
            def closeEvent(self, event): event.accept()

        window = _TestApp()
        qtbot.addWidget(window)
        qtbot.wait(300)

    test_lock = process_status._lock_path("gui")
    assert test_lock.exists() and _same(test_lock.parent, Path.home())
    after = real_lock.stat().st_mtime_ns if real_lock.exists() else None
    assert before == after, "the real lock file was touched by a test"
