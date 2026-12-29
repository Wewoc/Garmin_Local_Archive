#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_app_logic.py — Garmin Local Archive — App Layer Logic Test

Run from the project folder:
    python tests/test_app_logic.py

No network, no GUI, no Garmin API calls.
Tests module-level functions in garmin_app_base.py, garmin_app.py,
and garmin_app_standalone.py.
Cleans up after itself — leaves no files behind.
"""

import json
import os
import sys
import shutil
import tempfile
import logging
from pathlib import Path
from unittest.mock import patch, MagicMock

# ── Path setup ─────────────────────────────────────────────────────────────────
_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(_ROOT))
sys.path.insert(0, str(_ROOT / "maps"))
sys.path.insert(0, str(_ROOT / "dashboards"))
sys.path.insert(0, str(_ROOT / "layouts"))
sys.path.insert(0, str(_ROOT / "garmin"))
sys.path.insert(0, str(_ROOT / "context"))
sys.path.insert(0, str(_ROOT / "app"))
sys.path.insert(0, str(_ROOT / "clients"))
logging.disable(logging.CRITICAL)

# ── Suppress tkinter at import time ───────────────────────────────────────────
_tk_mock = MagicMock()
_tk_mock.Tk = type("Tk", (object,), {})
_tk_mock.ttk = MagicMock()
_tk_mock.ttk.Style = type("Style", (object,), {})
sys.modules.setdefault("tkinter", _tk_mock)
sys.modules.setdefault("tkinter.ttk", _tk_mock.ttk)
sys.modules.setdefault("tkinter.filedialog", _tk_mock)
sys.modules.setdefault("tkinter.scrolledtext", _tk_mock)
sys.modules.setdefault("tkinter.messagebox", _tk_mock)

import importlib
import garmin_app_settings as settings_mod
import garmin_app_controller as controller_mod
import garmin_app_base as base
import garmin_app as app
import garmin_app_standalone as standalone

# ── Test runner ────────────────────────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).parent))
from support import check, section, summary

# ── Temp dir ───────────────────────────────────────────────────────────────────
_TMPDIR = Path(tempfile.mkdtemp(prefix="garmin_apptest_"))

# ══════════════════════════════════════════════════════════════════════════════
#  1. DEFAULT_SETTINGS — garmin_app_base (unified source)
# ══════════════════════════════════════════════════════════════════════════════
section("1. DEFAULT_SETTINGS — garmin_app_base")

REQUIRED_KEYS = [
    "email", "base_dir", "sync_mode", "sync_days",
    "sync_from", "sync_to", "date_from", "date_to",
    "age", "sex", "request_delay_min", "request_delay_max",
    "timer_min_interval", "timer_max_interval",
    "timer_min_days", "timer_max_days",
    "context_latitude", "context_longitude",
]

for key in REQUIRED_KEYS:
    check(f"DEFAULT_SETTINGS has '{key}'", key in base.DEFAULT_SETTINGS)

check("base_dir default is string",        isinstance(base.DEFAULT_SETTINGS["base_dir"], str))
check("sync_mode default = recent",        base.DEFAULT_SETTINGS["sync_mode"] == "recent")
check("sync_days default = 90",            base.DEFAULT_SETTINGS["sync_days"] == "90")
check("age default = 35",                  base.DEFAULT_SETTINGS["age"] == "35")
check("sex default = male",                base.DEFAULT_SETTINGS["sex"] == "male")
check("context_latitude present",          "context_latitude" in base.DEFAULT_SETTINGS)
check("context_longitude present",         "context_longitude" in base.DEFAULT_SETTINGS)
check("active_theme default = 1",          base.DEFAULT_SETTINGS["active_theme"] == 1)
check("daily_update_auto_update default = False (opt-in)",
      base.DEFAULT_SETTINGS["daily_update_auto_update"] is False)
check("daily_update_auto_migrate default = False (opt-in, v1.7.6.4)",
      base.DEFAULT_SETTINGS["daily_update_auto_migrate"] is False)

# ══════════════════════════════════════════════════════════════════════════════
#  2. DEFAULT_SETTINGS — garmin_app and standalone re-export base
# ══════════════════════════════════════════════════════════════════════════════
section("2. DEFAULT_SETTINGS — app and standalone use base")

check("base.DEFAULT_SETTINGS has all required keys",
      all(k in base.DEFAULT_SETTINGS for k in REQUIRED_KEYS))
check("app does not shadow DEFAULT_SETTINGS",
      not hasattr(app, "DEFAULT_SETTINGS"))
check("standalone does not shadow DEFAULT_SETTINGS",
      not hasattr(standalone, "DEFAULT_SETTINGS"))

# ══════════════════════════════════════════════════════════════════════════════
#  3. load_settings / save_settings — garmin_app
# ══════════════════════════════════════════════════════════════════════════════
section("3. load_settings / save_settings — garmin_app_settings")

_settings_file = _TMPDIR / ".garmin_archive_settings_test.json"

with patch.object(settings_mod, "SETTINGS_FILE", _settings_file):
    s = dict(settings_mod.DEFAULT_SETTINGS)
    s["email"] = "test@example.com"
    settings_mod.save_settings(s)
    loaded = settings_mod.load_settings()
    check("roundtrip: email preserved",        loaded["email"] == "test@example.com")
    check("roundtrip: sync_mode preserved",    loaded["sync_mode"] == "recent")
    check("roundtrip: password stripped",      "password" not in loaded)

with patch.object(settings_mod, "SETTINGS_FILE", _settings_file):
    s2 = dict(settings_mod.DEFAULT_SETTINGS)
    s2["password"] = "secret"
    settings_mod.save_settings(s2)
    raw = json.loads(_settings_file.read_text())
    check("save: password not written to file", "password" not in raw)

with patch.object(settings_mod, "SETTINGS_FILE", _settings_file):
    _settings_file.write_text(json.dumps({"email": "only@this.com"}))
    loaded2 = settings_mod.load_settings()
    check("missing keys filled with defaults",  loaded2["sync_mode"] == settings_mod.DEFAULT_SETTINGS["sync_mode"])
    check("provided key preserved",             loaded2["email"] == "only@this.com")

with patch.object(settings_mod, "SETTINGS_FILE", _settings_file):
    _settings_file.write_text("{not valid json")
    loaded3 = settings_mod.load_settings()
    check("corrupt JSON → returns defaults",    loaded3 == settings_mod.DEFAULT_SETTINGS)

_missing = _TMPDIR / ".garmin_notexist.json"
with patch.object(settings_mod, "SETTINGS_FILE", _missing):
    loaded4 = settings_mod.load_settings()
    check("missing file → returns defaults",    loaded4 == settings_mod.DEFAULT_SETTINGS)

# ══════════════════════════════════════════════════════════════════════════════
#  4. load_settings / save_settings — garmin_app_standalone
# ══════════════════════════════════════════════════════════════════════════════
section("4. load_settings / save_settings — settings_mod (smoke test)")

# Settings functions live in garmin_app_settings — full tests in section 3.
# Here: confirm settings_mod exposes them and app/standalone do not shadow them.
check("settings_mod.load_settings callable",   callable(settings_mod.load_settings))
check("settings_mod.save_settings callable",   callable(settings_mod.save_settings))
check("app does not shadow load_settings",     not hasattr(app, "load_settings"))
check("app does not shadow save_settings",     not hasattr(app, "save_settings"))
check("standalone does not shadow load_settings",
      not hasattr(standalone, "load_settings"))
check("standalone does not shadow save_settings",
      not hasattr(standalone, "save_settings"))

# ══════════════════════════════════════════════════════════════════════════════
#  5. load_password / save_password — garmin_app
# ══════════════════════════════════════════════════════════════════════════════
section("5. load_password / save_password — garmin_app_settings")

_keyring_mock = MagicMock()
_keyring_mock.get_password.return_value = "mypassword"
with patch.dict(sys.modules, {"keyring": _keyring_mock}):
    importlib.reload(settings_mod)
    check("load_password: returns keyring value",    settings_mod.load_password() == "mypassword")

_keyring_none = MagicMock()
_keyring_none.get_password.return_value = None
with patch.dict(sys.modules, {"keyring": _keyring_none}):
    importlib.reload(settings_mod)
    check("load_password: None → empty string",      settings_mod.load_password() == "")

_keyring_fail = MagicMock()
_keyring_fail.get_password.side_effect = Exception("no keyring")
with patch.dict(sys.modules, {"keyring": _keyring_fail}):
    importlib.reload(settings_mod)
    check("load_password: exception → empty string", settings_mod.load_password() == "")

_keyring_save = MagicMock()
with patch.dict(sys.modules, {"keyring": _keyring_save}):
    importlib.reload(settings_mod)
    settings_mod.save_password("testpw")
    check("save_password: set_password called",      _keyring_save.set_password.called)

_keyring_save2 = MagicMock()
with patch.dict(sys.modules, {"keyring": _keyring_save2}):
    importlib.reload(settings_mod)
    settings_mod.save_password("")
    check("save_password empty: delete called",      _keyring_save2.delete_password.called)

_keyring_exc = MagicMock()
_keyring_exc.set_password.side_effect = Exception("fail")
with patch.dict(sys.modules, {"keyring": _keyring_exc}):
    importlib.reload(settings_mod)
    try:
        settings_mod.save_password("x")
        check("save_password exception: no crash",   True)
    except Exception:
        check("save_password exception: no crash",   False)

importlib.reload(settings_mod)
importlib.reload(base)
importlib.reload(app)

# ══════════════════════════════════════════════════════════════════════════════
#  6. script_dir / script_path — garmin_app dev-Modus
# ══════════════════════════════════════════════════════════════════════════════
section("6. script_dir / script_path — garmin_app dev-Modus")

importlib.reload(app)

sd = app.script_dir()
check("script_dir dev: returns Path",               isinstance(sd, Path))
check("script_dir dev: ends with 'garmin'",         sd.name == "garmin")
check("script_dir dev: is absolute",                sd.is_absolute())

# script_path resolves via Path(__file__) bound at import time — not mockable.
# Test against real project structure when available.
_real_garmin_config = _ROOT / "garmin" / "garmin_config.py"
if _real_garmin_config.exists():
    sp = app.script_path("garmin_config.py")
    check("script_path dev: finds garmin_config.py in garmin/ subdir",
          sp == _real_garmin_config)
else:
    sp = app.script_path("garmin_config.py")
    check("script_path dev: returns a Path",                isinstance(sp, Path))

sp2 = app.script_path("nonexistent_xyz.py")
check("script_path dev: nonexistent → fallback",            sp2.name == "nonexistent_xyz.py")

# ══════════════════════════════════════════════════════════════════════════════
#  7. script_dir / script_path — garmin_app frozen-Modus
# ══════════════════════════════════════════════════════════════════════════════
section("7. script_dir / script_path — garmin_app frozen-Modus")

_fake_exe_dir  = _TMPDIR / "frozen_t2"
_fake_scripts  = _fake_exe_dir / "scripts"
_fake_garmin   = _fake_scripts / "garmin"
_fake_garmin.mkdir(parents=True)
(_fake_garmin / "garmin_collector.py").write_text("# stub")

with patch.object(sys, "frozen", True, create=True), \
     patch.object(sys, "executable", str(_fake_exe_dir / "Garmin_Local_Archive.exe")):
    importlib.reload(app)
    sd_frozen = app.script_dir()
    check("script_dir frozen: points to scripts/",              sd_frozen == _fake_scripts)

    sp_frozen = app.script_path("garmin_collector.py")
    check("script_path frozen: finds in garmin/ subdir",        sp_frozen == _fake_garmin / "garmin_collector.py")

    sp_missing = app.script_path("not_there.py")
    check("script_path frozen: missing → fallback under scripts/", sp_missing == _fake_scripts / "not_there.py")

importlib.reload(app)

# ══════════════════════════════════════════════════════════════════════════════
#  8. script_dir / script_path — garmin_app_standalone dev-Modus
# ══════════════════════════════════════════════════════════════════════════════
section("8. script_dir / script_path — garmin_app_standalone dev-Modus")

importlib.reload(standalone)

sd_sa = standalone.script_dir()
check("script_dir dev: returns Path",               isinstance(sd_sa, Path))
check("script_dir dev: ends with 'garmin'",         sd_sa.name == "garmin")
check("script_dir dev: is absolute",                sd_sa.is_absolute())

_real_garmin_config_sa = _ROOT / "garmin" / "garmin_config.py"
if _real_garmin_config_sa.exists():
    sp_sa = standalone.script_path("garmin_config.py")
    check("script_path dev: finds garmin_config.py in garmin/ subdir",
          sp_sa == _real_garmin_config_sa)
else:
    sp_sa = standalone.script_path("garmin_config.py")
    check("script_path dev: returns a Path",                isinstance(sp_sa, Path))

sp_sa2 = standalone.script_path("nonexistent_xyz.py")
check("script_path dev: nonexistent → fallback",            sp_sa2.name == "nonexistent_xyz.py")

# ══════════════════════════════════════════════════════════════════════════════
#  9. script_dir / script_path — garmin_app_standalone frozen-Modus
# ══════════════════════════════════════════════════════════════════════════════
section("9. script_dir / script_path — garmin_app_standalone frozen-Modus")

_fake_meipass    = _TMPDIR / "fake_meipass"
_fake_sa_scripts = _fake_meipass / "scripts"
_fake_sa_garmin  = _fake_sa_scripts / "garmin"
_fake_sa_garmin.mkdir(parents=True)
(_fake_sa_garmin / "garmin_collector.py").write_text("# stub")

with patch.object(sys, "frozen", True, create=True), \
     patch.object(sys, "_MEIPASS", str(_fake_meipass), create=True):
    importlib.reload(standalone)
    sd_sa_frozen = standalone.script_dir()
    check("script_dir frozen: points to _MEIPASS/scripts/",         sd_sa_frozen == _fake_sa_scripts)

    sp_sa_frozen = standalone.script_path("garmin_collector.py")
    check("script_path frozen: finds in garmin/ subdir",             sp_sa_frozen == _fake_sa_garmin / "garmin_collector.py")

    # Kerntest: v1.4.2-Bug-Klasse
    # Script liegt direkt unter scripts/ statt scripts/garmin/ → Unterordner-Suche schlägt fehl
    (_fake_sa_scripts / "garmin_collector.py").write_text("# wrong location stub")
    (_fake_sa_garmin / "garmin_collector.py").unlink()
    sp_wrong = standalone.script_path("garmin_collector.py")
    check("v1.4.2 regression: wrong-location file not returned as garmin/ path",
          sp_wrong != _fake_sa_garmin / "garmin_collector.py")

    sp_missing_sa = standalone.script_path("not_there.py")
    check("script_path frozen: missing → fallback under scripts/",   sp_missing_sa == _fake_sa_scripts / "not_there.py")

importlib.reload(standalone)

# ══════════════════════════════════════════════════════════════════════════════
#  10. _find_python — garmin_app
# ══════════════════════════════════════════════════════════════════════════════
section("10. _find_python — garmin_app")

importlib.reload(app)

fp = app._find_python()
check("_find_python dev: returns Path",          isinstance(fp, Path))
check("_find_python dev: equals sys.executable", fp == Path(sys.executable))

_fake_python = str(_TMPDIR / "python.exe")
with patch.object(sys, "frozen", True, create=True), \
     patch.object(sys, "executable", str(_TMPDIR / "fake.exe")), \
     patch("shutil.which", return_value=_fake_python):
    importlib.reload(app)
    fp_frozen = app._find_python()
    check("_find_python frozen: returns which() result", fp_frozen == Path(_fake_python))

importlib.reload(app)

# ══════════════════════════════════════════════════════════════════════════════
#  11. save_settings — OSError handling — garmin_app
# ══════════════════════════════════════════════════════════════════════════════
section("11. save_settings — OSError handling — garmin_app_settings")

importlib.reload(settings_mod)

_readonly_dir = _TMPDIR / "readonly_dir"
_readonly_dir.mkdir(exist_ok=True)
_bad_settings_file = _readonly_dir / "sub" / "settings.json"  # non-existent parent

with patch.object(settings_mod, "SETTINGS_FILE", _bad_settings_file):
    try:
        settings_mod.save_settings({"email": "x@y.com"})
        check("OSError: exception raised",   False)
    except OSError:
        check("OSError: exception raised",   True)
    check("OSError: file not created",       not _bad_settings_file.exists())

# ══════════════════════════════════════════════════════════════════════════════
#  12. save_settings — OSError handling — garmin_app_standalone
# ══════════════════════════════════════════════════════════════════════════════
section("12. Hook implementation — _run / _log_bg / _is_running")

# Source-text checks — GarminApp is not instantiable without real tkinter.
import inspect as _inspect

_base_src = _inspect.getsource(base)
_app_src   = Path(_ROOT / "garmin_app.py").read_text(encoding="utf-8")
_sa_src    = Path(_ROOT / "garmin_app_standalone.py").read_text(encoding="utf-8")

check("base: _run raises NotImplementedError",
      "def _run(" in _base_src and "raise NotImplementedError" in _base_src)
check("base: _log_bg raises NotImplementedError",
      "def _log_bg(" in _base_src and "raise NotImplementedError" in _base_src)
check("base: _is_running raises NotImplementedError",
      "def _is_running(" in _base_src and "raise NotImplementedError" in _base_src)

check("app: _run defined in GarminApp",      "def _run(" in _app_src)
check("app: _log_bg in base (not in garmin_app.py)", "def _log_bg(" not in _app_src or "def _log_bg(" in _base_src)
check("app: _is_running defined",            "def _is_running(" in _app_src)
check("app: _stop_collector defined",        "def _stop_collector(" in _app_src)
check("app: no NotImplementedError in _run", "raise NotImplementedError" not in _app_src)

check("standalone: _run defined",            "def _run(" in _sa_src)
check("standalone: _log_bg defined",         "def _log_bg(" in _sa_src)
check("standalone: _is_running defined",     "def _is_running(" in _sa_src)
check("standalone: _stop_collector defined", "def _stop_collector(" in _sa_src)
check("standalone: no NotImplementedError",  "raise NotImplementedError" not in _sa_src)

# _build_env_dict — load base without Qt mock (v1.5.4: no tkinter dependency)
import importlib as _il_base
import sys as _sys
_panel_mocks_qt = {
    "app.panel_settings":   MagicMock(),
    "app.panel_connection": MagicMock(),
    "app.panel_archive":    MagicMock(),
    "app.panel_timer":      MagicMock(),
    "app.panel_outputs":    MagicMock(),
    "PyQt6":                MagicMock(),
    "PyQt6.QtWidgets":      MagicMock(),
    "PyQt6.QtCore":         MagicMock(),
    "PyQt6.QtGui":          MagicMock(),
}
_base_spec = _il_base.util.spec_from_file_location(
    "garmin_app_base_real", _ROOT / "garmin_app_base.py")
_base_real_mod = _il_base.util.module_from_spec(_base_spec)
_sys.modules["garmin_app_base_real"] = _base_real_mod

with patch.dict(_sys.modules, _panel_mocks_qt):
    _base_spec.loader.exec_module(_base_real_mod)

_mock_self = MagicMock()
_test_s = {
    "email": "t@t.com", "password": "pw",
    "base_dir": str(_TMPDIR), "sync_mode": "recent",
    "sync_days": "90", "sync_from": "", "sync_to": "",
    "date_from": "", "date_to": "",
    "age": "35", "sex": "male",
    "request_delay_min": "5.0", "request_delay_max": "20.0",
    "sync_auto_fallback": "",
}
# _build_env_dict delegates to garmin_app_controller — test directly
import sys as _sys
_sys.path.insert(0, str(_ROOT / "app"))
import garmin_app_controller as _ctrl
_env = _ctrl.build_env_dict(_test_s, refresh_failed=False)
check("_build_env_dict: returns dict",              isinstance(_env, dict))
check("_build_env_dict: GARMIN_EMAIL present",      "GARMIN_EMAIL" in _env)
check("_build_env_dict: GARMIN_PASSWORD present",   "GARMIN_PASSWORD" in _env)
check("_build_env_dict: GARMIN_OUTPUT_DIR present", "GARMIN_OUTPUT_DIR" in _env)
check("_build_env_dict: GARMIN_REFRESH_FAILED=0",   _env.get("GARMIN_REFRESH_FAILED") == "0")
_env_r = _ctrl.build_env_dict(_test_s, refresh_failed=True)
check("_build_env_dict: GARMIN_REFRESH_FAILED=1",   _env_r.get("GARMIN_REFRESH_FAILED") == "1")
check("_build_env_dict: no os.environ side-effect",
      os.environ.get("GARMIN_EMAIL") != "t@t.com")

# ══════════════════════════════════════════════════════════════════════════════
#  13. age-Cast — robust float handling — dash specialists
# ══════════════════════════════════════════════════════════════════════════════
section("13. age-Cast — robust float handling — dash specialists")

_dashboards_dir = _ROOT / "dashboards"

for _dash_name in [
    "sleep_recovery_context_dash.py",
    "health_garmin_html-json_dash.py",
]:
    _src_text = (_dashboards_dir / _dash_name).read_text(encoding="utf-8")
    check(f"{_dash_name}: age uses int(float(...))",
          "int(float(settings.get" in _src_text)
    check(f"{_dash_name}: age has TypeError/ValueError guard",
          "TypeError, ValueError" in _src_text)

# ══════════════════════════════════════════════════════════════════════════════
#  14. _timer_run_bulk_recheck — method exists, returns None without log file
# ══════════════════════════════════════════════════════════════════════════════
section("14. _timer_run_bulk_recheck — structural + None-return")

# v1.5.3: method moved to PanelTimerMixin (app/panel_timer.py)
_base_src_text  = Path(_ROOT / "garmin_app_base.py").read_text(encoding="utf-8")
_timer_src_text = Path(_ROOT / "app" / "panel_timer.py").read_text(encoding="utf-8")
check("panel_timer: _timer_run_bulk_recheck defined",
      "def _timer_run_bulk_recheck(" in _timer_src_text)
check("base: _timer_run_bulk_recheck NOT redefined in base",
      "def _timer_run_bulk_recheck(" not in _base_src_text)
check("app: does not shadow _timer_run_bulk_recheck",
      "def _timer_run_bulk_recheck(" not in _app_src)
check("standalone: does not shadow _timer_run_bulk_recheck",
      "def _timer_run_bulk_recheck(" not in _sa_src)

# Functional test — timer_run_bulk_recheck delegates to controller
# Testing via controller directly avoids PyQt6 mock complexity (v1.5.4)
import datetime as _dt

_no_log_settings = {"base_dir": str(_TMPDIR / "no_such_dir")}
_result_none = controller_mod.timer_run_bulk_recheck(_no_log_settings)
check("returns None when no quality_log.json", _result_none is None)

_bulk_log_dir  = _TMPDIR / "bulk_test" / "garmin_data" / "log"
_bulk_log_dir.mkdir(parents=True, exist_ok=True)
_bulk_log_file = _bulk_log_dir / "quality_log.json"
_recent_date   = (_dt.date.today() - _dt.timedelta(days=30)).isoformat()
_old_date      = (_dt.date.today() - _dt.timedelta(days=131)).isoformat()   # one day outside the 130-day retry window (K2.2)
_bulk_log_file.write_text(json.dumps({"days": [
    {"date": _recent_date, "source": "bulk", "quality": "medium", "recheck": True},
    {"date": _old_date,    "source": "bulk", "quality": "low",    "recheck": True},
    {"date": _recent_date, "source": "api",  "quality": "high",   "recheck": False},
]}), encoding="utf-8")

_bulk_settings = {"base_dir": str(_TMPDIR / "bulk_test")}
_result_bulk   = controller_mod.timer_run_bulk_recheck(_bulk_settings)
check("returns list when bulk+recheck candidates exist",
      isinstance(_result_bulk, list) and len(_result_bulk) == 1)
check("excludes entries older than the retry window (controller's INTRADAY_RETRY_WINDOW_DAYS, 130)",
      all(d >= _dt.date.today() - _dt.timedelta(days=controller_mod.INTRADAY_RETRY_WINDOW_DAYS)
          for d in (_result_bulk or [])))
check("excludes api-sourced entries",
      len(_result_bulk or []) == 1)

# ══════════════════════════════════════════════════════════════════════════════
#  15. AST-Test — kein tkinter / Qt in app/garmin_app_settings + controller
# ══════════════════════════════════════════════════════════════════════════════
section("15. AST-Test — tkinter/Qt-Freiheit app/garmin_app_settings + controller")

import ast as _ast

_GUI_BLACKLIST = {
    "tkinter", "tkinter.ttk", "tkinter.messagebox",
    "tkinter.filedialog", "tkinter.scrolledtext",
    "PyQt6", "PyQt5", "PySide6", "PySide2",
    "PyQt6.QtWidgets", "PyQt6.QtCore", "PyQt6.QtGui",
}

def _ast_gui_imports(filepath: Path) -> list[str]:
    """Return list of blacklisted GUI import names found in the file."""
    try:
        tree = _ast.parse(filepath.read_text(encoding="utf-8"))
    except SyntaxError:
        return ["<SyntaxError>"]
    found = []
    for node in _ast.walk(tree):
        if isinstance(node, _ast.Import):
            for alias in node.names:
                if alias.name in _GUI_BLACKLIST:
                    found.append(alias.name)
        elif isinstance(node, _ast.ImportFrom):
            mod = node.module or ""
            if mod in _GUI_BLACKLIST or mod.split(".")[0] in _GUI_BLACKLIST:
                found.append(mod)
    return found

_settings_py  = _ROOT / "app" / "garmin_app_settings.py"
_controller_py = _ROOT / "app" / "garmin_app_controller.py"

_s_hits = _ast_gui_imports(_settings_py)
check("garmin_app_settings: no tkinter/Qt imports",   _s_hits == [])
check("garmin_app_settings: file exists",             _settings_py.exists())

_c_hits = _ast_gui_imports(_controller_py)
check("garmin_app_controller: no tkinter/Qt imports", _c_hits == [])
check("garmin_app_controller: file exists",            _controller_py.exists())

# ══════════════════════════════════════════════════════════════════════════════
#  16. Controller — build_env_dict
# ══════════════════════════════════════════════════════════════════════════════
section("16. Controller — build_env_dict")

_ctrl_s = {
    "email": "ctrl@test.com", "password": "pw",
    "base_dir": str(_TMPDIR), "sync_mode": "recent",
    "sync_days": "90", "sync_from": "", "sync_to": "",
    "date_from": "", "date_to": "",
    "age": "35", "sex": "male",
    "request_delay_min": "5.0", "request_delay_max": "20.0",
    "sync_auto_fallback": "",
}

_ctrl_env = controller_mod.build_env_dict(_ctrl_s, refresh_failed=False)
check("build_env_dict: returns dict",                isinstance(_ctrl_env, dict))
check("build_env_dict: GARMIN_EMAIL",                _ctrl_env.get("GARMIN_EMAIL") == "ctrl@test.com")
check("build_env_dict: GARMIN_PASSWORD",             "GARMIN_PASSWORD" in _ctrl_env)
check("build_env_dict: GARMIN_OUTPUT_DIR",           "GARMIN_OUTPUT_DIR" in _ctrl_env)
check("build_env_dict: GARMIN_REFRESH_FAILED=0",     _ctrl_env.get("GARMIN_REFRESH_FAILED") == "0")
check("build_env_dict: PYTHONUTF8=1",                _ctrl_env.get("PYTHONUTF8") == "1")
check("build_env_dict: GARMIN_SYNC_MODE",            _ctrl_env.get("GARMIN_SYNC_MODE") == "recent")
check("build_env_dict: GARMIN_DATE_FROM present",    "GARMIN_DATE_FROM" in _ctrl_env)
check("build_env_dict: GARMIN_DATE_TO present",      "GARMIN_DATE_TO" in _ctrl_env)
check("build_env_dict: no os.environ side-effect",
      os.environ.get("GARMIN_EMAIL") != "ctrl@test.com")

_ctrl_env_r = controller_mod.build_env_dict(_ctrl_s, refresh_failed=True)
check("build_env_dict: GARMIN_REFRESH_FAILED=1",     _ctrl_env_r.get("GARMIN_REFRESH_FAILED") == "1")

# ══════════════════════════════════════════════════════════════════════════════
#  16b. Controller — snapshot_env (positive list of the "ENV snapshot" log line, v1.7.9.2)
# ══════════════════════════════════════════════════════════════════════════════
section("16b. Controller — snapshot_env (positive list)")

import ast
import re

_SNAP_SENTINEL = "SENTINEL-snapshot-4d2f9a7c-DO-NOT-LEAK"
_show   = controller_mod.ENV_SNAPSHOT_SHOW
_hidden = controller_mod.ENV_SNAPSHOT_HIDDEN
check("snapshot: HIDDEN is exactly GARMIN_PASSWORD, GARMIN_EMAIL and the two home coordinates (GARMIN_CONTEXT_LAT/LON)",
      set(_hidden) == {"GARMIN_PASSWORD", "GARMIN_EMAIL", "GARMIN_CONTEXT_LAT", "GARMIN_CONTEXT_LON"})
check("snapshot: SHOW and HIDDEN do not overlap, every name in SHOW starts with GARMIN_",
      not (set(_show) & set(_hidden)) and all(n.startswith("GARMIN_") for n in _show))

_snap_in = {
    "GARMIN_PASSWORD": "pw", "GARMIN_EMAIL": "a@b.c",
    "GARMIN_OUTPUT_DIR": "/data", "GARMIN_SYNC_MODE": "recent",
    "GARMIN_SOME_UNKNOWN_NAME": _SNAP_SENTINEL, "GARMIN_PERSONAL_API_KEY": _SNAP_SENTINEL,
    "GARMIN_": "x", "garmin_sync_mode": "lower case is not the name", "PATH": "/bin", "PYTHONUTF8": "1",
}
_snap_copy = dict(_snap_in)
_snap_out = controller_mod.snapshot_env(_snap_in)
check("snapshot_env: only names of SHOW that are in the environment appear",
      _snap_out == {"GARMIN_OUTPUT_DIR": "/data", "GARMIN_SYNC_MODE": "recent"})
check("snapshot_env: GARMIN_PASSWORD and GARMIN_EMAIL never appear", "GARMIN_PASSWORD" not in _snap_out and "GARMIN_EMAIL" not in _snap_out)
check("snapshot_env: an unknown GARMIN_ name is left out, and so is its value (sentinel)",
      "GARMIN_SOME_UNKNOWN_NAME" not in _snap_out and "GARMIN_PERSONAL_API_KEY" not in _snap_out and _SNAP_SENTINEL not in repr(_snap_out))
check("snapshot_env: the input is not changed, the result is a new dict", _snap_in == _snap_copy and _snap_out is not _snap_in)
check("snapshot_env: the home coordinates (GARMIN_CONTEXT_LAT/LON) never appear, their values neither",
      controller_mod.snapshot_env({"GARMIN_CONTEXT_LAT": "48.1234", "GARMIN_CONTEXT_LON": "11.5678", "GARMIN_SYNC_MODE": "recent"})
      == {"GARMIN_SYNC_MODE": "recent"})
check("snapshot_env: an empty environment gives {}", controller_mod.snapshot_env({}) == {})
check("snapshot_env: a name of HIDDEN is left out even if it were in SHOW (defence in depth)",
      "GARMIN_PASSWORD" not in controller_mod.snapshot_env({"GARMIN_PASSWORD": "pw"}))
_snap_real = {**os.environ, **controller_mod.build_env_dict(_ctrl_s)}
_snap_real_out = controller_mod.snapshot_env(_snap_real)
check("snapshot_env: for the environment the GUI really builds (os.environ + build_env_dict), every name shown is in SHOW",
      set(_snap_real_out) <= set(_show) and "GARMIN_OUTPUT_DIR" in _snap_real_out and "GARMIN_SYNC_MODE" in _snap_real_out
      and "PYTHONUTF8" not in _snap_real_out and "GARMIN_PASSWORD" not in _snap_real_out and "GARMIN_EMAIL" not in _snap_real_out)

_app_src = (_ROOT / "garmin_app.py").read_text(encoding="utf-8")
check("garmin_app.py: the snapshot is built by garmin_app_controller.snapshot_env, not by a filter on the GARMIN_ prefix",
      "_controller.snapshot_env(env)" in _app_src and 'startswith("GARMIN_")' not in _app_src and "import garmin_app_controller as _controller" in _app_src)

# Guard: every full "GARMIN_..." string literal in the source under src/ (without tests/, docs/, coverage_out/) is in SHOW or HIDDEN,
# so a new variable has to be decided on (shown or hidden) the day it is written; and no name of SHOW is a typo that never matches.
_SNAP_NAME = re.compile(r"GARMIN_[A-Z0-9_]*[A-Z0-9]")
_SNAP_SKIP_TOP = {"tests", "docs", "coverage_out"}
_snap_literals = {}
for _snap_p in sorted(_ROOT.rglob("*.py")):
    _snap_parts = _snap_p.relative_to(_ROOT).parts
    if _snap_parts[0] in _SNAP_SKIP_TOP or any(part == "__pycache__" or part.startswith(".") for part in _snap_parts):
        continue
    for _snap_node in ast.walk(ast.parse(_snap_p.read_text(encoding="utf-8"))):
        if isinstance(_snap_node, ast.Constant) and isinstance(_snap_node.value, str) and _SNAP_NAME.fullmatch(_snap_node.value):
            _snap_literals.setdefault(_snap_node.value, set()).add("/".join(_snap_parts))
_snap_unlisted = sorted(set(_snap_literals) - set(_show) - set(_hidden))
check("snapshot guard: the search finds the GARMIN_ literals (not vacuous)",
      len(_snap_literals) >= 40 and {"GARMIN_EMAIL", "GARMIN_PASSWORD", "GARMIN_OUTPUT_DIR"} <= set(_snap_literals))
check("snapshot guard: every GARMIN_ string literal in the source is in ENV_SNAPSHOT_SHOW or ENV_SNAPSHOT_HIDDEN", _snap_unlisted == [])
if _snap_unlisted:
    for _n in _snap_unlisted:
        print(f"    not listed: {_n}  ({sorted(_snap_literals[_n])})")
check("snapshot guard: every name in SHOW occurs as a literal in the source (no typo that would never match)",
      sorted(set(_show) - set(_snap_literals)) == [])

# ══════════════════════════════════════════════════════════════════════════════
#  17. Controller — timer_run_repair / timer_run_fill
# ══════════════════════════════════════════════════════════════════════════════
section("17. Controller — timer_run_repair / timer_run_fill")

import datetime as _dt

_no_dir_s   = {"base_dir": str(_TMPDIR / "no_such_timer_dir")}
_repair_none = controller_mod.timer_run_repair(_no_dir_s)
check("timer_run_repair: no log → None",             _repair_none is None)
_fill_none   = controller_mod.timer_run_fill(_no_dir_s)
check("timer_run_fill: no dir → None",               _fill_none is None)

# Build a real quality_log for functional tests
_timer_log_dir = _TMPDIR / "timer_test" / "garmin_data" / "log"
_timer_log_dir.mkdir(parents=True, exist_ok=True)
_timer_log_file = _timer_log_dir / "quality_log.json"

_today_iso    = _dt.date.today().isoformat()
_failed_date  = (_dt.date.today() - _dt.timedelta(days=5)).isoformat()
_low_date     = (_dt.date.today() - _dt.timedelta(days=10)).isoformat()
_high_date    = (_dt.date.today() - _dt.timedelta(days=15)).isoformat()

_timer_log_file.write_text(json.dumps({"days": [
    {"date": _failed_date, "quality": "failed", "recheck": True},
    {"date": _low_date,    "quality": "low",    "recheck": True},
    {"date": _high_date,   "quality": "high",   "recheck": False},
]}), encoding="utf-8")

_timer_s = {"base_dir": str(_TMPDIR / "timer_test")}

# timer_run_repair
_repair_result = controller_mod.timer_run_repair(_timer_s)
check("timer_run_repair: returns list with failed day",
      isinstance(_repair_result, list) and len(_repair_result) == 1)
check("timer_run_repair: correct date",
      _repair_result is not None and
      _repair_result[0] == _dt.date.fromisoformat(_failed_date))

# timer_run_fill: raw/ dir has only the high-quality day → fill should find gaps
_timer_raw_dir = _TMPDIR / "timer_test" / "garmin_data" / "raw"
_timer_raw_dir.mkdir(parents=True, exist_ok=True)
(_timer_raw_dir / f"garmin_raw_{_high_date}.json").write_text("{}", encoding="utf-8")

_fill_result = controller_mod.timer_run_fill(_timer_s)
check("timer_run_fill: returns list when gaps exist",
      isinstance(_fill_result, list) and len(_fill_result) > 0)
check("timer_run_fill: does not include raw-present date",
      _fill_result is None or
      _dt.date.fromisoformat(_high_date) not in _fill_result)

# P3c-3 Ist-Stand (P3.3a point 2, decision D5 of 2026-12-06): the fill timer treats a day with a quality-log entry as known, whatever its
# source, and takes the oldest known day as the start. Nothing here is changed for Personal days; whether the fill timer should
# know the Personal silo is decided with the A/B switch (P6).
_p3c3_n = [0]


def _p3c3_fill(entries, raw_days=(), personal_files=()):
    """timer_run_fill() on a fresh archive: quality-log entries (day offset, source), raw files and Personal-silo files (day offsets)."""
    _p3c3_n[0] += 1
    base = _TMPDIR / f"p3c3_fill_{_p3c3_n[0]}"
    (base / "garmin_data" / "log").mkdir(parents=True, exist_ok=True)
    (base / "garmin_data" / "raw").mkdir(parents=True, exist_ok=True)
    (base / "garmin_data" / "personal" / "raw").mkdir(parents=True, exist_ok=True)
    day = lambda n: (_dt.date.today() - _dt.timedelta(days=n))   # noqa: E731
    (base / "garmin_data" / "log" / "quality_log.json").write_text(json.dumps({"days": [
        {"date": day(n).isoformat(), "quality": "high", "source": src, "write": src == "api", "recheck": False} for n, src in entries]}),
        encoding="utf-8")
    for n in raw_days:
        (base / "garmin_data" / "raw" / f"garmin_raw_{day(n).isoformat()}.json").write_text("{}", encoding="utf-8")
    for n in personal_files:
        (base / "garmin_data" / "personal" / "raw" / f"garmin_personal_{day(n).isoformat()}.json").write_text("{}", encoding="utf-8")
    return controller_mod.timer_run_fill({"base_dir": str(base)}), day


_p3c3_a, _p3c3_day = _p3c3_fill([(6, "personal")], raw_days=(10,))
_p3c3_b, _ = _p3c3_fill([(6, "bulk")], raw_days=(10,))
check("P3c-3 Ist-Stand (P3.3a point 2): a pure Personal day (entry source personal, no raw file) is known to the fill timer: it is no gap, "
      "the other days between the raw day and yesterday are",
      _p3c3_day(6) not in _p3c3_a and set(_p3c3_a) == {_p3c3_day(n) for n in (9, 8, 7, 5, 4, 3, 2, 1)})
check("P3c-3 Ist-Stand (P3.3a point 2): a Personal entry and a bulk entry on the same day give the same list of gaps (no source rule)",
      _p3c3_a == _p3c3_b)
_p3c3_c, _p3c3_day = _p3c3_fill([], raw_days=(10,), personal_files=(6,))
check("P3c-3 Ist-Stand (P3.3a point 2): a Personal day that has a file in personal/raw but NO log entry is a gap for the fill timer "
      "(the timer reads raw/ and the log only)", _p3c3_day(6) in _p3c3_c)
_p3c3_d, _p3c3_day = _p3c3_fill([(40, "personal")], raw_days=(10,))
_p3c3_e, _ = _p3c3_fill([(40, "bulk")], raw_days=(10,))
check("P3c-3 Ist-Stand (P3.3a point 2): a very old Personal entry (40 days back) moves the start back: every day between it and the "
      "raw day without raw and without entry is a gap, like for a bulk entry",
      {_p3c3_day(n) for n in range(11, 40)} <= set(_p3c3_d) and _p3c3_day(40) not in _p3c3_d and _p3c3_d == _p3c3_e)

# ══════════════════════════════════════════════════════════════════════════════
#  18. Controller — timer_run_source_backfill
# ══════════════════════════════════════════════════════════════════════════════
section("18. Controller — timer_run_source_backfill")

_sbf_no_log = {"base_dir": str(_TMPDIR / "no_such_sbf_dir")}
check("source_backfill: no log → None",
      controller_mod.timer_run_source_backfill(_sbf_no_log) is None)

_sbf_base    = _TMPDIR / "sbf_test"
_sbf_log_dir = _sbf_base / "garmin_data" / "log"
_sbf_src_dir = _sbf_base / "garmin_data" / "source"
_sbf_log_dir.mkdir(parents=True, exist_ok=True)
_sbf_src_dir.mkdir(parents=True, exist_ok=True)

_sbf_recent  = (_dt.date.today() - _dt.timedelta(days=10)).isoformat()
_sbf_old     = (_dt.date.today() - _dt.timedelta(days=131)).isoformat()   # one day outside the 130-day retry window (K2.2)
_sbf_bulk    = (_dt.date.today() - _dt.timedelta(days=20)).isoformat()
_sbf_has_src = (_dt.date.today() - _dt.timedelta(days=30)).isoformat()

(_sbf_src_dir / f"garmin_source_{_sbf_has_src}.json").write_text("{}", encoding="utf-8")

(_sbf_log_dir / "quality_log.json").write_text(json.dumps({"days": [
    {"date": _sbf_recent,  "source": "api",  "quality": "high"},
    {"date": _sbf_old,     "source": "api",  "quality": "high"},
    {"date": _sbf_bulk,    "source": "bulk", "quality": "high"},
    {"date": _sbf_has_src, "source": "api",  "quality": "high"},
]}), encoding="utf-8")

_sbf_s      = {"base_dir": str(_sbf_base)}
_sbf_result = controller_mod.timer_run_source_backfill(_sbf_s)

check("source_backfill: returns list when candidates exist",
      isinstance(_sbf_result, list) and len(_sbf_result) >= 1)
check("source_backfill: contains recent api day without source/ file",
      _sbf_result is not None and
      _dt.date.fromisoformat(_sbf_recent) in _sbf_result)
check("source_backfill: excludes day with existing source/ file",
      _sbf_result is not None and
      _dt.date.fromisoformat(_sbf_has_src) not in _sbf_result)
check("source_backfill: excludes bulk-sourced day",
      _sbf_result is not None and
      _dt.date.fromisoformat(_sbf_bulk) not in _sbf_result)
check("source_backfill: excludes day older than the retry window",
      _sbf_result is not None and
      _dt.date.fromisoformat(_sbf_old) not in _sbf_result)
check("source_backfill: result sorted oldest first",
      _sbf_result is None or _sbf_result == sorted(_sbf_result))
check("panel_timer: _timer_run_source_backfill defined",
      "def _timer_run_source_backfill(" in _timer_src_text)

# ══════════════════════════════════════════════════════════════════════════════
#  19. Controller — timer_run_steps_backfill
# ══════════════════════════════════════════════════════════════════════════════
section("19. Controller — timer_run_steps_backfill")

_stb_no_log = {"base_dir": str(_TMPDIR / "no_such_stb_dir")}
check("steps_backfill: no log → None",
      controller_mod.timer_run_steps_backfill(_stb_no_log) is None)

_stb_base    = _TMPDIR / "stb_test"
_stb_log_dir = _stb_base / "garmin_data" / "log"
_stb_log_dir.mkdir(parents=True, exist_ok=True)

_stb_eligible         = (_dt.date.today() - _dt.timedelta(days=10)).isoformat()
_stb_has_steps        = (_dt.date.today() - _dt.timedelta(days=20)).isoformat()
_stb_standard         = (_dt.date.today() - _dt.timedelta(days=30)).isoformat()
_stb_bulk             = (_dt.date.today() - _dt.timedelta(days=40)).isoformat()
_stb_very_old         = (_dt.date.today() - _dt.timedelta(days=1000)).isoformat()
_stb_medium_steps     = (_dt.date.today() - _dt.timedelta(days=15)).isoformat()
_stb_attempts_exhausted  = (_dt.date.today() - _dt.timedelta(days=25)).isoformat()
_stb_attempts_below      = (_dt.date.today() - _dt.timedelta(days=35)).isoformat()

(_stb_log_dir / "quality_log.json").write_text(json.dumps({"days": [
    {"date": _stb_eligible,  "source": "api",  "quality": "high",     "fields": {"heart_rates": "high"}},
    {"date": _stb_has_steps, "source": "api",  "quality": "high",     "fields": {"heart_rates": "high", "steps": "high"}},
    {"date": _stb_standard,  "source": "api",  "quality": "standard", "fields": {"heart_rates": "medium"}},
    {"date": _stb_bulk,      "source": "bulk", "quality": "high",     "fields": {"heart_rates": "high"}},
    {"date": _stb_very_old,  "source": "api",  "quality": "high",     "fields": {"heart_rates": "high"}},
    {"date": _stb_medium_steps, "source": "api", "quality": "high",   "fields": {"heart_rates": "high", "steps": "medium"}},
    {"date": _stb_attempts_exhausted, "source": "api", "quality": "high",
     "fields": {"heart_rates": "high"}, "field_backfill_attempts": {"steps": 2}},
    {"date": _stb_attempts_below, "source": "api", "quality": "high",
     "fields": {"heart_rates": "high"}, "field_backfill_attempts": {"steps": 1}},
]}), encoding="utf-8")

_stb_s      = {"base_dir": str(_stb_base)}
_stb_result = controller_mod.timer_run_steps_backfill(_stb_s)

check("steps_backfill: returns list when candidates exist",
      isinstance(_stb_result, list) and len(_stb_result) >= 1)
check("steps_backfill: contains high-quality api day missing steps",
      _stb_result is not None and
      _dt.date.fromisoformat(_stb_eligible) in _stb_result)
check("steps_backfill: excludes day that already has steps field",
      _stb_result is not None and
      _dt.date.fromisoformat(_stb_has_steps) not in _stb_result)
check("steps_backfill: excludes standard-quality day",
      _stb_result is not None and
      _dt.date.fromisoformat(_stb_standard) not in _stb_result)
check("steps_backfill: excludes bulk-sourced day",
      _stb_result is not None and
      _dt.date.fromisoformat(_stb_bulk) not in _stb_result)
check("steps_backfill: includes very old day (no age cutoff anymore)",
      _stb_result is not None and
      _dt.date.fromisoformat(_stb_very_old) in _stb_result)
check("steps_backfill: includes day where fields.steps == 'medium' (value check, not key presence)",
      _stb_result is not None and
      _dt.date.fromisoformat(_stb_medium_steps) in _stb_result)
check("steps_backfill: excludes day where field_backfill_attempts.steps reached the limit",
      _stb_result is not None and
      _dt.date.fromisoformat(_stb_attempts_exhausted) not in _stb_result)
check("steps_backfill: includes day where field_backfill_attempts.steps is below the limit",
      _stb_result is not None and
      _dt.date.fromisoformat(_stb_attempts_below) in _stb_result)
check("steps_backfill: result sorted oldest first",
      _stb_result is None or _stb_result == sorted(_stb_result))
check("panel_timer: _timer_run_steps_backfill defined",
      "def _timer_run_steps_backfill(" in _timer_src_text)

# ══════════════════════════════════════════════════════════════════════════════
#  20. Controller — check_integrity (exception-safe contract)
# ══════════════════════════════════════════════════════════════════════════════
section("20. Controller — check_integrity")

# garmin_backup may not be importable in test env (ENV not set) —
# controller must return safe fallback, never raise.
_dummy_s = {"base_dir": str(_TMPDIR)}
_integrity_result = controller_mod.check_integrity(_dummy_s)
check("check_integrity: returns dict",               isinstance(_integrity_result, dict))
check("check_integrity: missing_days key present",   "missing_days" in _integrity_result)
check("check_integrity: no_backup key present",      "no_backup" in _integrity_result)
check("check_integrity: missing_days is list",       isinstance(_integrity_result["missing_days"], list))
check("check_integrity: no_backup is list",          isinstance(_integrity_result["no_backup"], list))

# ══════════════════════════════════════════════════════════════════════════════
#  21. clients/ollama_client.py — HTTP interface (mocked requests)
# ══════════════════════════════════════════════════════════════════════════════
section("21. clients/ollama_client.py — HTTP interface (mocked)")

import requests
import ollama_client


def _mock_resp(status_code=200, json_data=None, text="", raise_http_error=False):
    """Build a MagicMock standing in for a requests.Response."""
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = text
    if json_data is None:
        resp.json.side_effect = ValueError("no JSON")
    else:
        resp.json.return_value = json_data
    if raise_http_error:
        resp.raise_for_status.side_effect = requests.exceptions.HTTPError(
            f"{status_code} error")
    else:
        resp.raise_for_status.return_value = None
    return resp


# ── is_reachable() ───────────────────────────────────────────────────────────

with patch("requests.get", return_value=_mock_resp(200)):
    check("is_reachable: 200 -> True", ollama_client.is_reachable() is True)

with patch("requests.get", return_value=_mock_resp(500)):
    check("is_reachable: non-200 -> False", ollama_client.is_reachable() is False)

with patch("requests.get", side_effect=requests.exceptions.ConnectionError()):
    check("is_reachable: connection error -> False", ollama_client.is_reachable() is False)


# ── list_models() ────────────────────────────────────────────────────────────

_models_payload = {"models": [{"name": "qwen3:14b"}, {"name": "phi4:14b"}]}
with patch("requests.get", return_value=_mock_resp(200, _models_payload)):
    _models = ollama_client.list_models()
check("list_models: returns list",    isinstance(_models, list))
check("list_models: 2 models parsed", _models == ["qwen3:14b", "phi4:14b"])

_models_empty_payload = {"models": []}
with patch("requests.get", return_value=_mock_resp(200, _models_empty_payload)):
    _models_empty = ollama_client.list_models()
check("list_models: empty list is valid, not error", _models_empty == [])

_models_missing_name = {"models": [{"name": "qwen3:14b"}, {}]}
with patch("requests.get", return_value=_mock_resp(200, _models_missing_name)):
    _models_filtered = ollama_client.list_models()
check("list_models: entries without name filtered out", _models_filtered == ["qwen3:14b"])

with patch("requests.get", side_effect=requests.exceptions.ConnectionError()):
    try:
        ollama_client.list_models()
        check("list_models: connection error raises OllamaUnreachable", False)
    except ollama_client.OllamaUnreachable:
        check("list_models: connection error raises OllamaUnreachable", True)

# HTTPError is a RequestException subclass — caught by the same except-clause
with patch("requests.get", return_value=_mock_resp(500, raise_http_error=True)):
    try:
        ollama_client.list_models()
        check("list_models: HTTP error status also raises OllamaUnreachable", False)
    except ollama_client.OllamaUnreachable:
        check("list_models: HTTP error status also raises OllamaUnreachable", True)


# ── chat() — success paths ───────────────────────────────────────────────────

_chat_payload = {"message": {"content": "Hello back"}}
with patch("requests.post", return_value=_mock_resp(200, _chat_payload)):
    _reply = ollama_client.chat("qwen3:14b", [{"role": "user", "content": "hi"}])
check("chat success: returns content string", _reply == "Hello back")

with patch("requests.post", return_value=_mock_resp(200, {})):
    _reply_empty = ollama_client.chat("qwen3:14b", [])
check("chat success: missing message/content -> empty string", _reply_empty == "")


# ── chat() — error paths ─────────────────────────────────────────────────────

with patch("requests.post", side_effect=requests.exceptions.Timeout()):
    try:
        ollama_client.chat("qwen3:14b", [])
        check("chat: Timeout raises OllamaTimeout", False)
    except ollama_client.OllamaTimeout:
        check("chat: Timeout raises OllamaTimeout", True)

with patch("requests.post", side_effect=requests.exceptions.ConnectionError()):
    try:
        ollama_client.chat("qwen3:14b", [])
        check("chat: connection error raises OllamaUnreachable", False)
    except ollama_client.OllamaUnreachable:
        check("chat: connection error raises OllamaUnreachable", True)

with patch("requests.post", return_value=_mock_resp(404)):
    try:
        ollama_client.chat("nonexistent-model", [])
        check("chat: 404 raises OllamaModelNotFound", False)
    except ollama_client.OllamaModelNotFound:
        check("chat: 404 raises OllamaModelNotFound", True)

# 400 + "context" in body -> OllamaContextLimitExceeded
with patch("requests.post", return_value=_mock_resp(
        400, {"error": "context length exceeded"})):
    try:
        ollama_client.chat("qwen3:14b", [])
        check("chat: 400 'context' body raises OllamaContextLimitExceeded", False)
    except ollama_client.OllamaContextLimitExceeded:
        check("chat: 400 'context' body raises OllamaContextLimitExceeded", True)

# 400 + "too long" in body, mixed case -> OllamaContextLimitExceeded
with patch("requests.post", return_value=_mock_resp(
        400, {"error": "Message TOO LONG for model"})):
    try:
        ollama_client.chat("qwen3:14b", [])
        check("chat: 400 'too long' body (mixed case) raises OllamaContextLimitExceeded", False)
    except ollama_client.OllamaContextLimitExceeded:
        check("chat: 400 'too long' body (mixed case) raises OllamaContextLimitExceeded", True)

# 400 without context/too-long substring -> generic OllamaError
with patch("requests.post", return_value=_mock_resp(
        400, {"error": "some other bad request"})):
    try:
        ollama_client.chat("qwen3:14b", [])
        check("chat: 400 without context substring raises generic OllamaError", False)
    except ollama_client.OllamaContextLimitExceeded:
        check("chat: 400 without context substring raises generic OllamaError", False)
    except ollama_client.OllamaError:
        check("chat: 400 without context substring raises generic OllamaError", True)

# 400, body not valid JSON -> falls back to resp.text, same substring check
with patch("requests.post", return_value=_mock_resp(
        400, json_data=None, text="context window exceeded")):
    try:
        ollama_client.chat("qwen3:14b", [])
        check("chat: 400 non-JSON body falls back to resp.text", False)
    except ollama_client.OllamaContextLimitExceeded:
        check("chat: 400 non-JSON body falls back to resp.text", True)

# 400, empty error field -> fallback message, still generic OllamaError
with patch("requests.post", return_value=_mock_resp(400, {"error": ""}, text="")):
    try:
        ollama_client.chat("qwen3:14b", [])
        check("chat: 400 empty body raises generic OllamaError", False)
    except ollama_client.OllamaContextLimitExceeded:
        check("chat: 400 empty body raises generic OllamaError", False)
    except ollama_client.OllamaError:
        check("chat: 400 empty body raises generic OllamaError", True)

# other HTTP error status (e.g. 500) -> generic OllamaError via raise_for_status
with patch("requests.post", return_value=_mock_resp(500, raise_http_error=True)):
    try:
        ollama_client.chat("qwen3:14b", [])
        check("chat: 500 raises generic OllamaError", False)
    except ollama_client.OllamaError:
        check("chat: 500 raises generic OllamaError", True)


# ── chat_stream() (Baustein 20, Phase 1 Streaming) ───────────────────────────

def _mock_stream_resp(status_code=200, lines=None, json_data=None, text="",
                       raise_http_error=False):
    """Streaming counterpart to _mock_resp() above — adds iter_lines()
    (NDJSON body) and close(); the error paths (404/400/etc, same
    classification as chat()) still read resp.json()/resp.text via the
    base helper, so both are supported on the same mock."""
    resp = _mock_resp(status_code, json_data, text, raise_http_error)
    resp.iter_lines.return_value = lines or []
    resp.close.return_value = None
    return resp


_stream_lines = [
    b'{"message": {"content": "Hel"}, "done": false}',
    b'{"message": {"content": "lo"}, "done": false}',
    b'{"message": {"content": ""}, "done": true}',
]
with patch("requests.post", return_value=_mock_stream_resp(200, _stream_lines)):
    _stream_chunks = list(ollama_client.chat_stream(
        "qwen3:14b", [{"role": "user", "content": "hi"}]))
check("chat_stream success: yields incremental chunks",
      _stream_chunks == ["Hel", "lo"])

# Blank keep-alive lines in the NDJSON body are skipped, not an error.
with patch("requests.post", return_value=_mock_stream_resp(
        200, [b"", b'{"message": {"content": "hi"}, "done": true}'])):
    _stream_chunks_blank = list(ollama_client.chat_stream("qwen3:14b", []))
check("chat_stream: blank keep-alive lines skipped",
      _stream_chunks_blank == ["hi"])

with patch("requests.post", side_effect=requests.exceptions.Timeout()):
    try:
        list(ollama_client.chat_stream("qwen3:14b", []))
        check("chat_stream: Timeout raises OllamaTimeout", False)
    except ollama_client.OllamaTimeout:
        check("chat_stream: Timeout raises OllamaTimeout", True)

with patch("requests.post", side_effect=requests.exceptions.ConnectionError()):
    try:
        list(ollama_client.chat_stream("qwen3:14b", []))
        check("chat_stream: connection error raises OllamaUnreachable", False)
    except ollama_client.OllamaUnreachable:
        check("chat_stream: connection error raises OllamaUnreachable", True)

with patch("requests.post", return_value=_mock_stream_resp(404)):
    try:
        list(ollama_client.chat_stream("nonexistent-model", []))
        check("chat_stream: 404 raises OllamaModelNotFound", False)
    except ollama_client.OllamaModelNotFound:
        check("chat_stream: 404 raises OllamaModelNotFound", True)

with patch("requests.post", return_value=_mock_stream_resp(
        400, json_data={"error": "context length exceeded"})):
    try:
        list(ollama_client.chat_stream("qwen3:14b", []))
        check("chat_stream: 400 'context' body raises OllamaContextLimitExceeded", False)
    except ollama_client.OllamaContextLimitExceeded:
        check("chat_stream: 400 'context' body raises OllamaContextLimitExceeded", True)

with patch("requests.post", return_value=_mock_stream_resp(500, raise_http_error=True)):
    try:
        list(ollama_client.chat_stream("qwen3:14b", []))
        check("chat_stream: 500 raises generic OllamaError", False)
    except ollama_client.OllamaError:
        check("chat_stream: 500 raises generic OllamaError", True)

# ══════════════════════════════════════════════════════════════════════════════
#  22. theme.py — active_theme fallback behavior
# ══════════════════════════════════════════════════════════════════════════════
section("22. theme.py — active_theme fallback behavior")

import theme as _theme_mod

# Case A: settings file has no active_theme key at all (fresh/old install).
# theme.py reads it via _settings.load_settings().get("active_theme", 1) at
# import time, so the module must be reloaded for the patch to take effect.
with patch.object(settings_mod, "load_settings", return_value={}):
    importlib.reload(_theme_mod)
    check("missing active_theme key → ACTIVE_THEME falls back to 1",
          _theme_mod.ACTIVE_THEME == 1)
    check("missing active_theme key → colors resolve to Theme 1",
          _theme_mod.BG == _theme_mod.THEME_1["bg"])

# Case B: settings file has an invalid/unknown active_theme number
# (e.g. leftover value from a removed theme). _THEMES.get(ACTIVE_THEME,
# THEME_1) must catch this — ACTIVE_THEME itself stays 99, only the
# resolved colors fall back.
with patch.object(settings_mod, "load_settings", return_value={"active_theme": 99}):
    importlib.reload(_theme_mod)
    check("invalid active_theme (99) → colors fall back to Theme 1",
          _theme_mod.BG == _theme_mod.THEME_1["bg"])

# Reload once more without a patch — leaves theme.py in its normal,
# real-settings state so no later test/run in the same process inherits
# a patched module.
importlib.reload(_theme_mod)

# ══════════════════════════════════════════════════════════════════════════════
#  23. Controller — timer_run_bulk_field_backfill
# ══════════════════════════════════════════════════════════════════════════════
section("23. Controller — timer_run_bulk_field_backfill")

_bfb_no_log = {"base_dir": str(_TMPDIR / "no_such_bfb_dir")}
check("bulk_field_backfill: no log → None",
      controller_mod.timer_run_bulk_field_backfill(_bfb_no_log) is None)

_bfb_base    = _TMPDIR / "bfb_test"
_bfb_log_dir = _bfb_base / "garmin_data" / "log"
_bfb_log_dir.mkdir(parents=True, exist_ok=True)

_bfb_needs_backfill = (_dt.date.today() - _dt.timedelta(days=800)).isoformat()
_bfb_all_high       = (_dt.date.today() - _dt.timedelta(days=810)).isoformat()
_bfb_api_source     = (_dt.date.today() - _dt.timedelta(days=820)).isoformat()
_bfb_limit_reached  = (_dt.date.today() - _dt.timedelta(days=830)).isoformat()
_bfb_mixed          = (_dt.date.today() - _dt.timedelta(days=840)).isoformat()

(_bfb_log_dir / "quality_log.json").write_text(json.dumps({"days": [
    # missing several gap fields, no attempts yet -> candidate
    {"date": _bfb_needs_backfill, "source": "bulk", "quality": "standard",
     "fields": {"heart_rates": "medium", "hrv": "failed", "spo2": "failed"}},
    # all 7 gap fields already "high" -> not a candidate
    {"date": _bfb_all_high, "source": "bulk", "quality": "high",
     "fields": {f: "high" for f in controller_mod.BULK_GAP_FIELDS}},
    # api-sourced -> never a bulk_field_backfill candidate, regardless of fields
    {"date": _bfb_api_source, "source": "api", "quality": "standard",
     "fields": {"hrv": "failed"}},
    # every gap field's attempts already at the limit -> not a candidate
    {"date": _bfb_limit_reached, "source": "bulk", "quality": "standard",
     "fields": {f: "failed" for f in controller_mod.BULK_GAP_FIELDS},
     "field_backfill_attempts": {f: 2 for f in controller_mod.BULK_GAP_FIELDS}},
    # 6 of 7 gap fields high, one (spo2) still below its attempts limit
    # -> still a candidate, one open field is enough
    {"date": _bfb_mixed, "source": "bulk", "quality": "standard",
     "fields": {**{f: "high" for f in controller_mod.BULK_GAP_FIELDS}, "spo2": "failed"},
     "field_backfill_attempts": {"spo2": 1}},
]}), encoding="utf-8")

_bfb_s      = {"base_dir": str(_bfb_base)}
_bfb_result = controller_mod.timer_run_bulk_field_backfill(_bfb_s)

check("bulk_field_backfill: returns list when candidates exist",
      isinstance(_bfb_result, list) and len(_bfb_result) >= 1)
check("bulk_field_backfill: includes bulk day missing gap fields",
      _bfb_result is not None and
      _dt.date.fromisoformat(_bfb_needs_backfill) in _bfb_result)
check("bulk_field_backfill: excludes bulk day with all gap fields already high",
      _bfb_result is not None and
      _dt.date.fromisoformat(_bfb_all_high) not in _bfb_result)
check("bulk_field_backfill: excludes api-sourced day",
      _bfb_result is not None and
      _dt.date.fromisoformat(_bfb_api_source) not in _bfb_result)
check("bulk_field_backfill: excludes day where every gap field hit the attempts limit",
      _bfb_result is not None and
      _dt.date.fromisoformat(_bfb_limit_reached) not in _bfb_result)
check("bulk_field_backfill: includes day where only one gap field is still below its limit",
      _bfb_result is not None and
      _dt.date.fromisoformat(_bfb_mixed) in _bfb_result)
check("bulk_field_backfill: result sorted oldest first",
      _bfb_result is None or _bfb_result == sorted(_bfb_result))
check("panel_timer: _timer_run_bulk_field_backfill defined",
      "def _timer_run_bulk_field_backfill(" in _timer_src_text)

# ══════════════════════════════════════════════════════════════════════════════
#  24. K2 (v1.7.9.1) — retry window: one value, two readers
# ══════════════════════════════════════════════════════════════════════════════
section("24. K2 — retry window: garmin_config == controller")

import garmin_config as _gcfg

_K2_VAR = "GARMIN_INTRADAY_RETRY_WINDOW_DAYS"


def _k2_reload_both():
    importlib.reload(_gcfg)
    importlib.reload(controller_mod)


try:
    with patch.dict(os.environ):
        os.environ.pop(_K2_VAR, None)
        _k2_reload_both()
        _k2_default = (_gcfg.INTRADAY_RETRY_WINDOW_DAYS, controller_mod.INTRADAY_RETRY_WINDOW_DAYS)
    with patch.dict(os.environ, {_K2_VAR: "77"}):
        _k2_reload_both()
        _k2_set = (_gcfg.INTRADAY_RETRY_WINDOW_DAYS, controller_mod.INTRADAY_RETRY_WINDOW_DAYS)
    with patch.dict(os.environ, {_K2_VAR: "abc"}):
        _k2_bad = []
        for _k2_m in (_gcfg, controller_mod):
            try:
                importlib.reload(_k2_m)
                _k2_bad.append(None)
            except ValueError as _k2_e:
                _k2_bad.append(type(_k2_e).__name__)
finally:
    # back to the real environment: no later section may inherit a patched module
    _k2_reload_both()

check("K2 equality, variable not set: garmin_config == controller == 130",
      _k2_default == (130, 130))
check("K2 equality, variable set to 77: both read the same variable and agree",
      _k2_set == (77, 77))
check("K2 a variable that is no whole number raises ValueError in both modules (same effect)",
      _k2_bad == ["ValueError", "ValueError"])
check("K2 after the reloads both values are back at the default (the real environment has no override)",
      os.environ.get(_K2_VAR) is not None
      or (_gcfg.INTRADAY_RETRY_WINDOW_DAYS == controller_mod.INTRADAY_RETRY_WINDOW_DAYS == 130))
check("K2 the window is a plain int in both modules",
      type(_gcfg.INTRADAY_RETRY_WINDOW_DAYS) is int and type(controller_mod.INTRADAY_RETRY_WINDOW_DAYS) is int)

# ══════════════════════════════════════════════════════════════════════════════
#  25. K2 (v1.7.9.1) — the window edge in the controller: age 130 inside, 131 outside
# ══════════════════════════════════════════════════════════════════════════════
section("25. K2 — retry window edges (controller)")


def _k2_day(age):
    return _dt.date.today() - _dt.timedelta(days=age)


def _k2_base(name, entries, source_ages=(), with_source=True):
    base = _TMPDIR / name
    (base / "garmin_data" / "log").mkdir(parents=True, exist_ok=True)
    if with_source:
        (base / "garmin_data" / "source").mkdir(parents=True, exist_ok=True)
    (base / "garmin_data" / "log" / "quality_log.json").write_text(
        json.dumps({"days": entries}), encoding="utf-8")
    for _n in source_ages:
        (base / "garmin_data" / "source" / f"garmin_source_{_k2_day(_n).isoformat()}.json").write_text(
            "{}", encoding="utf-8")
    return {"base_dir": str(base)}


# literal ages on purpose: the tests must NOT follow the constant, or a window of 180 would pass them
check("K2 the controller's window is 130", controller_mod.INTRADAY_RETRY_WINDOW_DAYS == 130)

_k2_s = _k2_base("k2_edge_bulk", [
    {"date": _k2_day(130).isoformat(), "source": "bulk", "quality": "standard", "recheck": True},
    {"date": _k2_day(131).isoformat(), "source": "bulk", "quality": "standard", "recheck": True},
])
check("K2 timer_run_bulk_recheck: a day of age 130 is in, age 131 is out (d >= today - 130)",
      controller_mod.timer_run_bulk_recheck(_k2_s) == [_k2_day(130)])

_k2_s = _k2_base("k2_edge_quality", [
    {"date": _k2_day(130).isoformat(), "source": "api", "quality": "standard", "recheck": True},
    {"date": _k2_day(131).isoformat(), "source": "api", "quality": "standard", "recheck": True},
])
check("K2 timer_run_quality: a day of age 130 is in, age 131 is out",
      controller_mod.timer_run_quality(_k2_s) == [_k2_day(130)])

_k2_s = _k2_base("k2_edge_sbf", [
    {"date": _k2_day(130).isoformat(), "source": "api", "quality": "high"},
    {"date": _k2_day(131).isoformat(), "source": "api", "quality": "high"},
])
check("K2 timer_run_source_backfill: a day of age 130 is in, age 131 is out",
      controller_mod.timer_run_source_backfill(_k2_s) == [_k2_day(130)])

_k2_s = _k2_base("k2_edge_stats", [], source_ages=(5, 130, 131))
check("K2 get_source_stats: source files of age 5 and 130 are present, age 131 only counts in total",
      controller_mod.get_source_stats(_k2_s)["total"] == 3
      and controller_mod.get_source_stats(_k2_s)["present"] == 2)

# Ist-Stand: timer_run_repair has no window at all (failed days of any age are repair candidates)
_k2_s = _k2_base("k2_edge_repair", [
    {"date": _k2_day(500).isoformat(), "source": "api", "quality": "failed", "recheck": True},
])
check("K2 timer_run_repair has no age window (Ist-Stand): a failed day of age 500 is a candidate",
      controller_mod.timer_run_repair(_k2_s) == [_k2_day(500)])

# ══════════════════════════════════════════════════════════════════════════════
#  26. K2 (v1.7.9.1) — the timers use the give-up rule of the catch-up
# ══════════════════════════════════════════════════════════════════════════════
section("26. K2 — give-up limit and _gave_up (controller) against garmin_quality")

import garmin_quality as _gq

check("K2 equality: EMPTY_ANSWER_LIMIT garmin_config == controller == 2 (plain int)",
      _gcfg.EMPTY_ANSWER_LIMIT == controller_mod.EMPTY_ANSWER_LIMIT == 2
      and type(controller_mod.EMPTY_ANSWER_LIMIT) is int)

_K2L = controller_mod.EMPTY_ANSWER_LIMIT
# (label, entry, expected "given up" for limit 2) — the expected value is written out, not derived
_k2_cases = [
    ("key missing",        {},                           False),
    ("None",               {"empty_answers": None},      False),
    ("0",                  {"empty_answers": 0},         False),
    ("1",                  {"empty_answers": 1},         False),
    ("limit-1",            {"empty_answers": _K2L - 1},  False),
    ("limit",              {"empty_answers": _K2L},      True),
    ("limit+1",            {"empty_answers": _K2L + 1},  True),
    ("True",               {"empty_answers": True},      False),
    ("False",              {"empty_answers": False},     False),
    ('"2"',                {"empty_answers": "2"},       False),
    ("2.0",                {"empty_answers": 2.0},       False),
    ("-1",                 {"empty_answers": -1},        False),
    ("huge int",           {"empty_answers": 10 ** 30},  True),
    ("list",               {"empty_answers": [2]},       False),
    ("entry None",         None,                         False),
    ("entry is a list",    [("empty_answers", 5)],       False),
    ("entry is a string",  "empty_answers",              False),
    ("entry is an int",    5,                            False),
]
check("K2 _gave_up: the written-out table (limit 2) holds for all %d cases" % len(_k2_cases),
      [(lbl, controller_mod._gave_up(e)) for lbl, e, _w in _k2_cases] == [(lbl, w) for lbl, _e, w in _k2_cases])
check("K2 _gave_up never raises and always answers a bool",
      all(controller_mod._gave_up(e) is w for _l, e, w in _k2_cases))
check("K2 _gave_up == not garmin_quality.should_catch_up(entry, limit) in every case",
      all(controller_mod._gave_up(e) == (not _gq.should_catch_up(e, _K2L)) for _l, e, _w in _k2_cases))
check("K2 _gave_up == (garmin_quality.empty_answer_count(entry) >= limit) in every case",
      all(controller_mod._gave_up(e) == (_gq.empty_answer_count(e) >= _K2L) for _l, e, _w in _k2_cases))
_k2_other = {}
for _lim in (1, 3, 5):
    with patch.object(controller_mod, "EMPTY_ANSWER_LIMIT", _lim):
        _k2_other[_lim] = all(controller_mod._gave_up(e) == (not _gq.should_catch_up(e, _lim))
                              for _l, e, _w in _k2_cases)
check("K2 _gave_up follows the controller's limit and agrees with should_catch_up for limits 1, 3 and 5",
      _k2_other == {1: True, 3: True, 5: True})

_K2_AGES = {"none": 3, "below": 4, "at": 5, "above": 6, "bool": 7}


def _k2_gu_entries(**base):
    """One entry per counter situation: no counter, limit-1, limit, limit+1, bool True (reads as 0)."""
    extra = {"none": {}, "below": {"empty_answers": _K2L - 1}, "at": {"empty_answers": _K2L},
             "above": {"empty_answers": _K2L + 1}, "bool": {"empty_answers": True}}
    return [{"date": _k2_day(_K2_AGES[k]).isoformat(), **base, **extra[k]} for k in _K2_AGES]


_k2_kept = sorted(_k2_day(_K2_AGES[k]) for k in ("none", "below", "bool"))
_k2_gone = {_k2_day(_K2_AGES[k]) for k in ("at", "above")}

_k2_s = _k2_base("k2_gu_repair", _k2_gu_entries(source="api", quality="failed", recheck=True))
_k2_r = controller_mod.timer_run_repair(_k2_s)
check("K2 timer_run_repair: a given-up day is missing; limit-1, no counter and a bool counter stay in",
      sorted(_k2_r or []) == _k2_kept and not (_k2_gone & set(_k2_r or [])))
_k2_s = _k2_base("k2_gu_quality", _k2_gu_entries(source="api", quality="standard", recheck=True))
_k2_r = controller_mod.timer_run_quality(_k2_s)
check("K2 timer_run_quality: a given-up day is missing; limit-1, no counter and a bool counter stay in",
      (_k2_r or []) == _k2_kept and not (_k2_gone & set(_k2_r or [])))
_k2_s = _k2_base("k2_gu_bulk", _k2_gu_entries(source="bulk", quality="standard", recheck=True))
_k2_r = controller_mod.timer_run_bulk_recheck(_k2_s)
check("K2 timer_run_bulk_recheck: a given-up day is missing; limit-1, no counter and a bool counter stay in",
      (_k2_r or []) == _k2_kept and not (_k2_gone & set(_k2_r or [])))
_k2_s = _k2_base("k2_gu_all_gone", [
    {"date": _k2_day(5).isoformat(), "source": "api", "quality": "failed", "recheck": True, "empty_answers": _K2L},
    {"date": _k2_day(6).isoformat(), "source": "api", "quality": "failed", "recheck": True, "empty_answers": _K2L + 1}])
check("K2 timer_run_repair: when every candidate is given up the answer is None (nothing left)",
      controller_mod.timer_run_repair(_k2_s) is None)

# Cosmic Ray (K2), the conditions next to the give-up filter: the survivors of the first run are pinned here.
# timer_run_repair: `q == "failed"` read as `q <= "failed"` and `recheck` default True read as False survived
_k2_s = _k2_base("k2_cr_repair", [
    {"date": _k2_day(3).isoformat(), "source": "api", "quality": "failed"},                           # no recheck key: default True -> candidate
    {"date": _k2_day(4).isoformat(), "source": "api", "recheck": True},                               # no quality, no category: not failed
    {"date": _k2_day(5).isoformat(), "source": "api", "quality": "high", "recheck": True},             # not failed
    {"date": _k2_day(6).isoformat(), "source": "api", "quality": "standard", "recheck": True}])        # not failed
check("K2 timer_run_repair: a failed day without a recheck key is a candidate (default True); no label, high and standard are not",
      controller_mod.timer_run_repair(_k2_s) == [_k2_day(3)])
# timer_run_bulk_recheck: `source == "bulk"` read as <=, >= and `is not`, and the `recheck` default False read as True survived
_k2_s = _k2_base("k2_cr_bulk", [
    {"date": _k2_day(3).isoformat(), "source": "bulk", "quality": "standard", "recheck": True},        # candidate
    {"date": _k2_day(4).isoformat(), "source": "api", "quality": "standard", "recheck": True},         # sorts before 'bulk'
    {"date": _k2_day(5).isoformat(), "source": "personal", "quality": "standard", "recheck": True},    # sorts after 'bulk'
    {"date": _k2_day(6).isoformat(), "source": "bulk", "quality": "standard"}])                        # no recheck key: default False
check("K2 timer_run_bulk_recheck: only the bulk day with the flag; another source (before or after 'bulk') and a bulk day without the key are out",
      controller_mod.timer_run_bulk_recheck(_k2_s) == [_k2_day(3)])
# timer_run_quality: `source != "bulk"` read as <, <= and `is not` survived
_k2_s = _k2_base("k2_cr_quality", [
    {"date": _k2_day(3).isoformat(), "source": "api", "quality": "standard", "recheck": True},         # candidate
    {"date": _k2_day(4).isoformat(), "source": "bulk", "quality": "standard", "recheck": True},        # bulk has its own timer
    {"date": _k2_day(5).isoformat(), "source": "personal", "quality": "standard", "recheck": True}])   # sorts after 'bulk': candidate
check("K2 timer_run_quality: the bulk day is out; the api day and a day of another source (one that sorts after 'bulk') are in",
      controller_mod.timer_run_quality(_k2_s) == [_k2_day(5), _k2_day(3)])

# No filter in the three field/source backfills (K2.3 decision): a day with a counter at the limit stays a candidate.
# Their own mechanisms (source/ file present, field_backfill_attempts) end them.
_k2_given = {"empty_answers": _K2L + 1}
_k2_s = _k2_base("k2_nofilter_sbf", [
    {"date": _k2_day(5).isoformat(), "source": "api", "quality": "high", **_k2_given}])
check("K2 timer_run_source_backfill has NO give-up filter (day with counter above the limit stays)",
      controller_mod.timer_run_source_backfill(_k2_s) == [_k2_day(5)])
_k2_s = _k2_base("k2_nofilter_stb", [
    {"date": _k2_day(5).isoformat(), "source": "api", "quality": "high", "fields": {"heart_rates": "high"}, **_k2_given}])
check("K2 timer_run_steps_backfill has NO give-up filter",
      controller_mod.timer_run_steps_backfill(_k2_s) == [_k2_day(5)])
_k2_s = _k2_base("k2_nofilter_bfb", [
    {"date": _k2_day(5).isoformat(), "source": "bulk", "quality": "standard", "fields": {"hrv": "failed"}, **_k2_given}])
check("K2 timer_run_bulk_field_backfill has NO give-up filter",
      controller_mod.timer_run_bulk_field_backfill(_k2_s) == [_k2_day(5)])

# Ist-Stand pinned, nothing new: an entry in the log that is no dict already makes these timer functions answer None
# (the .get() on it raises, the surrounding try returns None). The give-up filter changes nothing about that.
_k2_nd = [None, {"date": _k2_day(5).isoformat(), "source": "bulk", "quality": "failed", "recheck": True}]
_k2_s = _k2_base("k2_nodict", _k2_nd)
check("K2 a log entry that is no dict: timer_run_repair / _quality / _bulk_recheck answer None as before (no new behaviour)",
      controller_mod.timer_run_repair(_k2_s) is None and controller_mod.timer_run_quality(_k2_s) is None
      and controller_mod.timer_run_bulk_recheck(_k2_s) is None)

# ══════════════════════════════════════════════════════════════════════════════
#  27. K2 (v1.7.9.1) — get_source_stats: window and given_up (K2.6)
# ══════════════════════════════════════════════════════════════════════════════
section("27. K2 — get_source_stats: window and given_up")

_K2W = controller_mod.INTRADAY_RETRY_WINDOW_DAYS


def _k2_ent(age, n=None, quality="standard", **extra):
    e = {"date": _k2_day(age).isoformat(), "source": "api", "quality": quality, "recheck": True, **extra}
    if n is not None:
        e["empty_answers"] = n
    return e


_k2_st = controller_mod.get_source_stats(_k2_base("k2_st_normal", [
    _k2_ent(3, _K2L),                          # given up, standard         -> counts
    _k2_ent(4, _K2L + 2, quality="failed"),    # given up, failed           -> counts
    _k2_ent(5, _K2L, quality="high"),          # counter at the limit, but filled in later -> does NOT count
    _k2_ent(6, _K2L - 1),                      # below the limit            -> does not count
    _k2_ent(7),                                # no counter                 -> does not count
    _k2_ent(8, True),                          # a bool is no counter       -> does not count
    _k2_ent(400, _K2L),                        # given up, far OUTSIDE the window -> still counts (all days)
    {"date": _k2_day(9).isoformat(), "category": "high", "empty_answers": _K2L},   # legacy key 'category': high -> does not count
    {"date": _k2_day(10).isoformat(), "category": "standard", "empty_answers": _K2L},   # legacy key, not high -> counts
], source_ages=(5, 20, 400)))
check("K2 get_source_stats: all four keys, total/present as before, window = the constant",
      set(_k2_st) == {"total", "present", "window", "given_up"} and _k2_st["total"] == 3
      and _k2_st["present"] == 2 and _k2_st["window"] == _K2W == 130)
check("K2 get_source_stats: given_up counts counter >= limit with quality not high, over ALL days (4: 3, 4, 400, legacy 10)",
      _k2_st["given_up"] == 4)

_k2_st = controller_mod.get_source_stats(_k2_base("k2_st_nosource", [_k2_ent(3, _K2L), _k2_ent(4)], with_source=False))
check("K2 get_source_stats without source/ folder: total 0, present 0, window, and given_up still read from the log",
      _k2_st == {"total": 0, "present": 0, "window": _K2W, "given_up": 1})

_k2_bs = _k2_base("k2_st_badlog", [], source_ages=(5,))
(_TMPDIR / "k2_st_badlog" / "garmin_data" / "log" / "quality_log.json").write_text("{not json", encoding="utf-8")
check("K2 get_source_stats with a broken quality log: given_up 0, the source/ counts are still right",
      controller_mod.get_source_stats(_k2_bs) == {"total": 1, "present": 1, "window": _K2W, "given_up": 0})
check("K2 get_source_stats without a quality log: given_up 0",
      controller_mod.get_source_stats({"base_dir": str(_TMPDIR / "k2_st_nolog_at_all")})
      == {"total": 0, "present": 0, "window": _K2W, "given_up": 0})
(_TMPDIR / "k2_st_listlog" / "garmin_data" / "log").mkdir(parents=True, exist_ok=True)
(_TMPDIR / "k2_st_listlog" / "garmin_data" / "log" / "quality_log.json").write_text("[1, 2]", encoding="utf-8")
check("K2 get_source_stats with a log that is a list (wrong shape): given_up 0, no exception",
      controller_mod.get_source_stats({"base_dir": str(_TMPDIR / "k2_st_listlog")})["given_up"] == 0)
check("K2 get_source_stats on the exception path (settings not a dict): zeros, window, given_up 0",
      controller_mod.get_source_stats(None) == {"total": 0, "present": 0, "window": _K2W, "given_up": 0})

# The text of the Archive Status line is built by panel_archive._source_status_text (tested in test_qt_app.py);
# here only: no window number is written into the source of the panel any more (it comes from the stats)
_k2_pa_src = Path(_ROOT / "app" / "panel_archive.py").read_text(encoding="utf-8")
check("K2 panel_archive: the Source line has no literal window ('/180d' or '/130d')",
      "/180d" not in _k2_pa_src and "/130d" not in _k2_pa_src and "def _source_status_text(" in _k2_pa_src)

# ══════════════════════════════════════════════════════════════════════════════
#  28. P2b (v1.7.9.3) — the personal mark changes no timer's candidates
# ══════════════════════════════════════════════════════════════════════════════
section("28. P2b — record_personal_days leaves the candidate lists of all seven timers as they are")

import copy as _copy_p2b

_p2b_entries = [
    {"date": _k2_day(20).isoformat(), "source": "api", "quality": "failed", "recheck": True},                 # repair, source_backfill
    {"date": _k2_day(21).isoformat(), "source": "bulk", "quality": "standard", "recheck": True},               # bulk_recheck
    {"date": _k2_day(22).isoformat(), "source": "api", "quality": "standard", "recheck": True},                # quality, source_backfill
    {"date": _k2_day(23).isoformat(), "source": "api", "quality": "high", "fields": {"heart_rates": "high"}},  # source_backfill, steps_backfill
    {"date": _k2_day(24).isoformat(), "source": "bulk", "quality": "standard", "fields": {}},                  # bulk_field_backfill
    {"date": _k2_day(25).isoformat(), "source": "personal", "quality": "standard", "recheck": True},           # quality (K2 pins it)
    {"date": _k2_day(26).isoformat(), "source": "legacy", "quality": "high", "write": False},                  # no timer
]
_p2b_timers = ("timer_run_repair", "timer_run_bulk_recheck", "timer_run_quality", "timer_run_source_backfill",
               "timer_run_steps_backfill", "timer_run_bulk_field_backfill", "timer_run_fill")


def _p2b_lists(name, entries):
    s = _k2_base(name, entries)
    return {t: getattr(controller_mod, t)(s) for t in _p2b_timers}


_p2b_before = _p2b_lists("p2b_before", _p2b_entries)
_p2b_log = {"days": _copy_p2b.deepcopy(_p2b_entries)}
_p2b_ret = _gq.record_personal_days(_p2b_log, [e["date"] for e in _p2b_entries] + [_k2_day(40).isoformat()])
_p2b_after = _p2b_lists("p2b_after", _p2b_log["days"])
check("P2b the guard: every entry carries the mark and a mark of today, the extra day without an entry was counted and not created",
      _p2b_ret == {"marked": 7, "no_entry": 1, "skipped": 0} and len(_p2b_log["days"]) == 7
      and all(e["personal"] == {"fetched": _dt.date.today().isoformat()} for e in _p2b_log["days"]))
check("P2b every timer had candidates before the mark (the comparison is not empty)",
      all(_p2b_before[t] for t in _p2b_timers))
check("P2b repair, bulk_recheck and quality: the written-out candidates",
      _p2b_before["timer_run_repair"] == [_k2_day(20)] and _p2b_before["timer_run_bulk_recheck"] == [_k2_day(21)]
      and _p2b_before["timer_run_quality"] == [_k2_day(25), _k2_day(22)])
check("P2b the mark changes no candidate list of the seven timers (repair, bulk_recheck, quality, source_backfill, steps_backfill, bulk_field_backfill, fill)",
      _p2b_after == _p2b_before)

# P4d-1: the catch-up of the marks is the same mark (record_personal_days), so it leaves the candidate lists as they are too
_p4d_log = {"days": _copy_p2b.deepcopy(_p2b_entries)}
_p4d_ret = _gq.catch_up_personal_days(_p4d_log, [e["date"] for e in _p2b_entries] + [_k2_day(40).isoformat()])
_p4d_after = _p2b_lists("p4d_after", _p4d_log["days"])
check("P4d-1 catch_up_personal_days marks the seven unmarked entries (the day without an entry is not created) and changes no candidate list of the seven timers",
      _p4d_ret == 7 and len(_p4d_log["days"]) == 7 and all(e["personal"] == {"fetched": _dt.date.today().isoformat()} for e in _p4d_log["days"])
      and _p4d_after == _p2b_before)

# ══════════════════════════════════════════════════════════════════════════════
#  13. standalone _run puts back what it set for one run (T1/T2 give these to a subprocess only)
# ══════════════════════════════════════════════════════════════════════════════
section("13. standalone _run — overrides of a run do not stay in the environment")

import os as _os13
import queue as _queue13
import threading as _threading13
from unittest.mock import patch as _patch13

_script13 = _TMPDIR / "fake_run_13.py"
_script13.write_text(
    "import os\n"
    "def main(stop_event=None):\n"
    "    with open(os.environ['FAKE13_OUT'], 'a', encoding='utf-8') as fh:\n"
    "        fh.write('|'.join(str(os.environ.get(k)) for k in ('GARMIN_CAPABILITY_SCAN', 'GARMIN_BODY_BATTERY_REPAIR',\n"
    "                                                     'GARMIN_SYNC_DATES')) + '\\n')\n"
    "    how = os.environ.get('FAKE13_HOW')\n"
    "    if how == 'error':\n"
    "        raise RuntimeError('boom')\n"
    "    if how == 'exit':\n"
    "        raise SystemExit(1)\n", encoding="utf-8")


class _Now13:
    def __init__(self, target=None, daemon=None, **kw):
        self._target = target

    def start(self):
        self._target()


class _Self13:
    """The attributes _run uses; records the environment at the moment _running is set back to False."""

    def __init__(self):
        self._flag, self.at_end = False, []
        self._stop_event, self._log_queue = _threading13.Event(), _queue13.Queue()
        self._panel_settings = MagicMock(_log_level="INFO")
        self._panel_outputs, self._panel_home = MagicMock(), MagicMock()

    @property
    def _running(self):
        return self._flag

    @_running.setter
    def _running(self, value):
        self._flag = value
        if not value:
            self.at_end.append({k: _os13.environ.get(k) for k in ("GARMIN_CAPABILITY_SCAN",
                                                                   "GARMIN_BODY_BATTERY_REPAIR", "GARMIN_SYNC_DATES")})

    def _collect_settings(self):
        return {"base_dir": str(_TMPDIR)}

    def _build_env_dict(self, s, refresh_failed=False):
        return {"GARMIN_OUTPUT_DIR": s["base_dir"]}

    def _log(self, text):
        pass

    def _dispatch(self, fn):
        pass


_over13 = {"GARMIN_CAPABILITY_SCAN": "1", "GARMIN_BODY_BATTERY_REPAIR": "1", "GARMIN_SYNC_DATES": "2025-01-01"}
for _how13 in ("ok", "error", "exit"):
    _out13 = _TMPDIR / f"fake13_{_how13}.txt"
    _me13 = _Self13()
    with _patch13.dict(_os13.environ, {"FAKE13_OUT": str(_out13), "FAKE13_HOW": _how13, "GARMIN_SYNC_DATES": "before"}), \
            _patch13.object(standalone, "script_path", return_value=_script13), \
            _patch13.object(standalone.threading, "Thread", _Now13):
        _os13.environ.pop("GARMIN_CAPABILITY_SCAN", None)
        _os13.environ.pop("GARMIN_BODY_BATTERY_REPAIR", None)
        standalone.GarminApp._run(_me13, "fake_run_13.py", env_overrides=dict(_over13))
        _after13 = {k: _os13.environ.get(k) for k in _over13}
        standalone.GarminApp._run(_me13, "fake_run_13.py")          # the next run, without overrides
    _lines13 = _out13.read_text(encoding="utf-8").splitlines()
    check(f"13 [{_how13}] the run itself sees its overrides", _lines13[0] == "1|1|2025-01-01")
    check(f"13 [{_how13}] after the run a variable that was not there is gone and one that was there has its value again",
          _after13 == {"GARMIN_CAPABILITY_SCAN": None, "GARMIN_BODY_BATTERY_REPAIR": None, "GARMIN_SYNC_DATES": "before"})
    check(f"13 [{_how13}] the next run sees nothing of them (no second scan, no repair without a new yes)",
          _lines13[1] == "None|None|before")
    check(f"13 [{_how13}] the environment is put back before the app counts as free again",
          _me13.at_end[0] == {"GARMIN_CAPABILITY_SCAN": None, "GARMIN_BODY_BATTERY_REPAIR": None, "GARMIN_SYNC_DATES": "before"})

# ══════════════════════════════════════════════════════════════════════════════
#  29. standalone _run: the settings arrive in garmin_config, the stop signal ends with its run (v1.7.9.9, C2 and C4)
# ══════════════════════════════════════════════════════════════════════════════
section("29. standalone _run — what the script finds in garmin_config, a wrong value, the stop signal")

import garmin_api as _api29
import garmin_config as _cfg29

_env29 = dict(_os13.environ)
_seen29 = []
_script29 = _TMPDIR / "fake_run_29.py"
_script29.write_text(
    "import garmin_api, garmin_config as cfg\n"
    "def main(stop_event=None):\n"
    "    garmin_api.set_stop_event(stop_event)\n"
    "    HOOK(cfg, stop_event)\n", encoding="utf-8")


class _Self29(_Self13):
    def __init__(self, **settings):
        super().__init__()
        self.settings29 = {"base_dir": str(_TMPDIR), "email": "a@b.example", "password": "pw", "sync_mode": "recent", "sync_days": "90",
                           "request_delay_min": "5.0", "request_delay_max": "20.0", **settings}
        self._sync_stopped = False

    def _collect_settings(self):
        return dict(self.settings29)

    def _build_env_dict(self, s, refresh_failed=False):
        return controller_mod.build_env_dict(s, refresh_failed)

    def lines(self):
        got = []
        while not self._log_queue.empty():
            got.append(self._log_queue.get_nowait())
        return got


def _go29(me, hook=None, **kw):
    """One run through the real _run(); the hook runs inside the script. Returns the lines of the log queue."""
    import builtins
    builtins.HOOK = hook or (lambda cfg, ev: _seen29.append(
        (cfg.SYNC_MODE, cfg.SYNC_DAYS, cfg.REQUEST_DELAY_MIN, sorted(d.isoformat() for d in cfg.SYNC_DATES or ()), cfg.REFRESH_FAILED)))
    _seen29.clear()
    try:
        with _patch13.object(standalone, "script_path", return_value=_script29), \
                _patch13.object(standalone.threading, "Thread", _Now13):
            standalone.GarminApp._run(me, "fake_run_29.py", **kw)
    finally:
        del builtins.HOOK
    return me.lines()


try:
    _me29 = _Self29(sync_mode="range", sync_days="2", request_delay_min="1.5", sync_from="2025-01-01", sync_to="2025-01-02")
    _go29(_me29)
    check("29 mode, days and delay of the settings are what the script works with, in the first run already",
          _seen29 == [("range", 2, 1.5, [], False)])
    _timer29 = {"GARMIN_SYNC_DATES": "2025-03-01,2025-03-02", "GARMIN_REFRESH_FAILED": "1"}
    _go29(_me29, env_overrides=dict(_timer29))
    check("29 a timer run works on the days the timer picked, with refresh", _seen29 == [("range", 2, 1.5, ["2025-03-01", "2025-03-02"], True)])
    check("29 after the timer run nothing of it is left in the loaded configuration",
          not _cfg29.SYNC_DATES and _cfg29.REFRESH_FAILED is False)
    _go29(_me29)
    check("29 the next run is a normal one again", _seen29 == [("range", 2, 1.5, [], False)])

    _me29.settings29.update(sync_days="abc", sync_mode="auto")        # the mode is read before the days fail
    _q29 = _go29(_me29)
    check("29 days that are not a number: nothing is started, the log says so, the app is free again",
          _seen29 == [] and any("Nothing was started" in str(x) for x in _q29) and _me29._running is False)
    check("29 a sync that did not start counts as stopped (no live fetch after it), a timer run does not touch the mark",
          _me29._sync_stopped is False and (_go29(_me29, enable_stop=True), _me29._sync_stopped)[1] is True)
    check("29 no traceback for a wrong setting", not any("Traceback" in str(x) for x in _q29))
    check("29 the wrong value stays neither in the environment nor in the configuration",
          _os13.environ.get("GARMIN_DAYS_BACK") == "2" and _cfg29.SYNC_DAYS == 2 and _cfg29.SYNC_MODE == "range")
    _me29.settings29.update(sync_days="3", sync_mode="range")
    _go29(_me29)
    check("29 the corrected value works at once, without a restart", len(_seen29) == 1 and _seen29[0][1] == 3)
    _me29.settings29.update(sync_days="", request_delay_min="", request_delay_max="")
    _go29(_me29)
    check("29 empty fields get the defaults", len(_seen29) == 1 and _seen29[0][1:3] == (90, 5.0))

    # -- the stop signal
    _me29 = _Self29()
    _go29(_me29, enable_stop=True)
    check("29 a run to the end: not marked as stopped, no signal left in garmin_api", _me29._sync_stopped is False and _api29._stop_event is None)
    _go29(_me29, hook=lambda cfg, ev: ev.set(), enable_stop=True)
    check("29 a stopped run (user or 429) is marked, and its signal does not stay registered",
          _me29._sync_stopped is True and _api29._stop_event is None)
    _go29(_me29)
    check("29 a run without a Stop button (timer) leaves the mark alone", _me29._sync_stopped is True)
    _go29(_me29, enable_stop=True)
    check("29 the next sync clears the mark", _me29._sync_stopped is False)

    def _boom29(cfg, ev):
        ev.set()
        raise RuntimeError("boom")
    _go29(_me29, hook=_boom29, enable_stop=True)
    check("29 the signal goes after an error too", _api29._stop_event is None and _me29._sync_stopped is True)
    _other29 = _threading13.Event()
    _go29(_me29, hook=lambda cfg, ev: _api29.set_stop_event(_other29), enable_stop=True)
    check("29 a signal that belongs to someone else is left alone", _api29._stop_event is _other29)
finally:
    _api29.set_stop_event(None)
    _os13.environ.clear()
    _os13.environ.update(_env29)
    importlib.reload(_cfg29)


# ══════════════════════════════════════════════════════════════════════════════
#  30. T1/T2: the mark of a stopped sync belongs to the Stop button (v1.7.9.9, C4)
# ══════════════════════════════════════════════════════════════════════════════
section("30. garmin_app — only the Stop button marks a sync as stopped, a timer run beside it does not")


class _Proc30:
    returncode = 0

    def __init__(self, lines=()):
        self.stdout = iter(lines)

    def poll(self):
        return None

    def wait(self, timeout=None):
        return 0

    def terminate(self):
        pass


_me30 = MagicMock()
_me30._collect_settings.return_value = {"base_dir": str(_TMPDIR)}
_me30._build_env_dict.return_value = {}
_me30._sync_stopped = "untouched"
_ev30 = _threading13.Event()
_ev30.set()
with patch.object(app, "script_path", return_value=_script29), patch.object(app, "_find_python", return_value="python"), \
        patch.object(app.threading, "Thread", _Now13), \
        patch.object(app.subprocess, "Popen", side_effect=lambda *a, **k: _Proc30(["one line"])):
    app.GarminApp._run(_me30, "x.py", stop_event=_ev30)
    check("30 a timer run that is told to stop does not touch the mark", _me30._sync_stopped == "untouched" and _me30._stopped_by_user is True)
    app.GarminApp._run(_me30, "x.py", enable_stop=True)
    check("30 a sync starts unmarked", _me30._sync_stopped is False)
_me30._active_proc = _Proc30()
app.GarminApp._stop_collector(_me30)
check("30 the Stop button marks it", _me30._sync_stopped is True)


# ══════════════════════════════════════════════════════════════════════════════
#  31. quality_log_readable (v1.7.9.9, C5)
# ══════════════════════════════════════════════════════════════════════════════
section("31. quality_log_readable — an unreadable log is not an empty one")

_arch31 = _TMPDIR / "arch31"
_log31 = _arch31 / "garmin_data" / "log" / "quality_log.json"
_s31 = {"base_dir": str(_arch31)}
check("31 no log yet: readable (a new archive)", controller_mod.quality_log_readable(_s31) is True)
_log31.parent.mkdir(parents=True)
for _what31, _text31, _want31 in (("a normal log", '{"days": [{"date": "2025-01-01"}]}', True), ("no days yet", '{"days": []}', True),
                                  ("an empty file", "", False), ("a cut-off file", '{"days": [{"date": "2025-', False),
                                  ("no list of days", '{"first_day": "2025-01-01"}', False), ("days is no list", '{"days": {}}', False),
                                  ("an entry that is no object", '{"days": ["2025-01-01"]}', False), ("a list", "[]", False)):
    _log31.write_text(_text31, encoding="utf-8")
    check(f"31 {_what31}: {_want31}", controller_mod.quality_log_readable(_s31) is _want31)
    check(f"31 {_what31}: the file is not changed", _log31.read_text(encoding="utf-8") == _text31)

# ── Cleanup ────────────────────────────────────────────────────────────────────
shutil.rmtree(_TMPDIR, ignore_errors=True)

# ── Summary ───────────────────────────────────────────────────────────────────
summary()
