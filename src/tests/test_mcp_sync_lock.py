#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_mcp_sync_lock.py — the lock against cache syncs of two processes (MCP-stdio, block S1)

Run from the project folder:
    python tests/test_mcp_sync_lock.py

Covers clients/mcp_update.py (lock, waiting, SyncBusy) and its three callers: the server's boot sync and
refresh_cache() in clients/mcp_server.py, and exports/export_runner.py. Real lock file, real SQLite cache, empty
temporary archive; no network, no server, no GUI. The lock itself is tested in test_personal_lock.py.
Windows only, like the lock: elsewhere the sync runs without it.
"""

import logging
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

_ROOT = Path(__file__).parent.parent
for _p in (_ROOT, _ROOT / "garmin", _ROOT / "clients", _ROOT / "exports", Path(__file__).parent):
    sys.path.insert(0, str(_p))
logging.disable(logging.CRITICAL)

from support import check, section, skip, summary

# Own home and own archive, both set before anything of the program is imported: nothing of the real one is read.
_TMP = Path(tempfile.mkdtemp(prefix="gla_sync_lock_"))
os.environ["USERPROFILE"] = str(_TMP / "home")
os.environ["HOME"] = str(_TMP / "home")
os.environ["GARMIN_OUTPUT_DIR"] = str(_TMP / "archive")
os.environ["GARMIN_MCP_DIARY_ENABLED"] = "0"
os.environ["GARMIN_MCP_DIARY_EXPORT_ENABLED"] = "0"
(_TMP / "home").mkdir()
(_TMP / "archive").mkdir()

if sys.platform != "win32":
    skip("cache sync lock", "the lock exists on Windows only")
    summary()

import mcp_server
import mcp_sql
import mcp_update
import export_runner
from garmin import garmin_config as cfg
from garmin import garmin_personal_lock

_LOCK = mcp_sql.DB_PATH.parent / mcp_update.SYNC_LOCK_FILE_NAME
_LOG_DIR = cfg.BASE_DIR / "garmin_data" / "log" / "mcp" / "update"
_s = socket.socket()
_s.bind(("127.0.0.1", 0))
cfg.MCP_HTTP_PORT = _s.getsockname()[1]      # never the port of a server that runs on this machine
_s.close()


def held_outside():
    """The lock as another holder has it (a second handle is refused like another process)."""
    lock = garmin_personal_lock.try_lock(_LOCK)
    assert lock, lock.state
    return lock


def busy(call):
    try:
        call()
    except mcp_update.SyncBusy:
        return True
    return False


def free():
    lock = garmin_personal_lock.try_lock(_LOCK)
    state = lock.state
    lock.release()
    return state == "held"


def dump():
    import sqlite3
    conn = sqlite3.connect(mcp_sql.DB_PATH)
    try:
        return list(conn.iterdump())
    finally:
        conn.close()


section("1. free lock, very first run")
check("before the first run there is no sqlite folder", not _LOCK.parent.exists())
_result = mcp_update.sync_all()
check("the first run creates the folder, takes the lock and returns a result", "duration_seconds" in _result and _LOCK.exists())
check("the lock is free again after the sync", free())
_LOCK.unlink()
with patch.object(garmin_personal_lock, "try_lock", wraps=garmin_personal_lock.try_lock) as _spy:
    mcp_update.sync_all()
check("the lock is the file next to the database", _spy.call_args[0][0] == _LOCK)

section("2. lock held by another holder, no waiting")
_before, _handlers = dump(), list(mcp_update.logger.handlers)
_outer = held_outside()
_t0 = time.monotonic()
check("wait_seconds=0 raises SyncBusy", busy(lambda: mcp_update.sync_all(wait_seconds=0)))
check("without a wait time the call gives up at once (0 is the default)",
      busy(lambda: mcp_update.sync_all()) and time.monotonic() - _t0 < 0.4)
check("the server start variant (is_boot=True) raises SyncBusy, too", busy(lambda: mcp_update.sync_all(is_boot=True)))
check("the cache is unchanged", dump() == _before)
check("no log handler stays", mcp_update.logger.handlers == _handlers)
_s = socket.socket()
try:
    _s.bind(("127.0.0.1", cfg.MCP_HTTP_PORT))
    _port_free = True
except OSError:
    _port_free = False
_s.close()
check("the port guard did not stay open", _port_free)
check("the thread lock of the process is free again", not mcp_update._REFRESH_LOCK.locked())

section("3. waiting")
_t0 = time.monotonic()
check("after the wait time SyncBusy is raised", busy(lambda: mcp_update.sync_all(wait_seconds=1.2)))
check("... and it did wait", time.monotonic() - _t0 >= 1.2)
_timer = threading.Timer(1.0, _outer.release)
_timer.start()
_t0 = time.monotonic()
_result = mcp_update.sync_all(wait_seconds=20)
check("a release during the wait lets the sync run", "duration_seconds" in _result and 1.0 <= time.monotonic() - _t0 < 20)
_timer.join()

section("4. another process holds the lock")
_child = subprocess.Popen(
    [sys.executable, "-c",
     "import sys, time; sys.path.insert(0, sys.argv[1]); import garmin_personal_lock as L;"
     "l = L.try_lock(sys.argv[2]); print(l.state, flush=True); time.sleep(60)",
     str(_ROOT / "garmin"), str(_LOCK)], stdout=subprocess.PIPE, text=True)
try:
    check("the other process got the lock", _child.stdout.readline().strip() == "held")
    check("... and this one raises SyncBusy", busy(lambda: mcp_update.sync_all()))
finally:
    _child.kill()
    _child.wait()
check("after the other process was killed the sync runs again", "duration_seconds" in mcp_update.sync_all(wait_seconds=10))

section("5. two threads of one process wait for each other")
_running, _peak, _errors = [0], [0], []


def _slow_health():
    _running[0] += 1
    _peak[0] = max(_peak[0], _running[0])
    time.sleep(0.6)
    _running[0] -= 1
    return 0, 0


def _call():
    try:
        mcp_update.sync_all()
    except Exception as exc:
        _errors.append(repr(exc))


with patch.object(mcp_update, "_sync_health_days", _slow_health):
    _threads = [threading.Thread(target=_call) for _ in range(2)]
    for _t in _threads:
        _t.start()
    for _t in _threads:
        _t.join()
check("both run, none gets SyncBusy, never at the same time", _errors == [] and _peak[0] == 1)

section("6. no lock possible")
_warnings = []
with patch.object(garmin_personal_lock, "try_lock", return_value=garmin_personal_lock.PersonalLock("unavailable")), \
     patch.object(mcp_update.logger, "warning", lambda msg, *a: _warnings.append(msg % a)):
    _t0 = time.monotonic()
    _result = mcp_update.sync_all(wait_seconds=30)
check("the sync runs without the lock, at once", "duration_seconds" in _result and time.monotonic() - _t0 < 20)
check("... and says so in a warning", any("without it" in w for w in _warnings))

section("7. server start and refresh_cache")


def port_taken():
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", cfg.MCP_HTTP_PORT))
        return False
    except OSError:
        return True
    finally:
        s.close()


check("the server start waits as long as the export", mcp_update.SYNC_WAIT_SECONDS == 600)
_outer = held_outside()
_t0 = time.monotonic()
_answer = mcp_server.refresh_cache()
check("refresh_cache answers sync_skipped with the reason, at once",
      _answer.get("sync_skipped") is True and "Another process" in _answer.get("reason", "")
      and time.monotonic() - _t0 < 0.4)

# a server is already listening and another program syncs: a second start is refused at once, as before
_server = socket.socket()
_server.bind(("127.0.0.1", cfg.MCP_HTTP_PORT))
_server.listen()
_t0 = time.monotonic()
try:
    mcp_server._run_startup_sync()
    _refused = False
except mcp_update.SyncBusy:
    _refused = False
except OSError:
    _refused = True
_server.close()
check("a second server start is refused at once by the port guard, it does not wait",
      _refused and time.monotonic() - _t0 < 5)

with patch.object(mcp_update, "SYNC_WAIT_SECONDS", 0.6):
    _t0 = time.monotonic()
    check("lock still held after the wait: the server start fails with SyncBusy",
          busy(mcp_server._run_startup_sync) and time.monotonic() - _t0 >= 0.6)
check("... and the port guard is free again", not port_taken())

# no cache yet and another program holds the lock: the start waits, creates nothing before, then syncs
mcp_sql._connection.close()
mcp_sql._connection = None
for _f in mcp_sql.DB_PATH.parent.glob("mcp_cache.db*"):
    _f.unlink()
_seen = []


def _look_and_release():
    _seen.append((port_taken(), mcp_sql.DB_PATH.exists()))
    _outer.release()


_timer = threading.Timer(1.0, _look_and_release)
_timer.start()
_t0 = time.monotonic()
mcp_server._run_startup_sync()
_timer.join()
check("the server start waits for the other sync", time.monotonic() - _t0 >= 1.0)
check("... holds the port guard while it waits and has not created the database", _seen == [(True, False)])
check("... and builds the cache afterwards", any("CREATE TABLE mcp_health_days" in line for line in dump()))
check("refresh_cache syncs again once the lock is free", "duration_seconds" in mcp_server.refresh_cache())

section("8. export")
_built = []
_adapter = SimpleNamespace(
    META={"name": "Probe"}, __name__="probe_adapter",
    build=lambda *a, **k: _built.append(1) or {"name": "Probe", "success": True, "file": Path("probe.json")})
_selection = [(_adapter, ["health"], False, {})]

check("the export waits ten minutes", export_runner.SYNC_WAIT_SECONDS == 600)
_outer = held_outside()
_lines = []
with patch.object(export_runner, "SYNC_WAIT_SECONDS", 0.6):
    _results = export_runner.build(_selection, "2026-01-01", "2026-01-31", _TMP / "out", log=_lines.append)
check("lock still held after the wait: nothing is built", _built == [])
check("... every selection is reported as failed with the reason",
      len(_results) == 1 and _results[0]["name"] == "Probe" and _results[0]["success"] is False
      and "Another process" in _results[0]["error"])
check("... and the log says so", any("nothing exported" in line for line in _lines))
_timer = threading.Timer(1.0, _outer.release)
_timer.start()
_results = export_runner.build(_selection, "2026-01-01", "2026-01-31", _TMP / "out")
_timer.join()
check("lock released during the wait: the export is built", _built == [1] and _results[0]["success"] is True)

summary()
