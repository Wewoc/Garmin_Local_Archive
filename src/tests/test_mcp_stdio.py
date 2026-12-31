#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_mcp_stdio.py — the start parameter --stdio of the MCP server (MCP-stdio, block S2)

Run from the project folder:
    python tests/test_mcp_stdio.py

Part 1 starts clients/mcp_server.py --stdio as a real process and speaks the protocol with it: own home folder,
empty temporary archive, the HTTP port occupied by the test itself. No Garmin access, no real archive. If the
server opened its window instead, the handshake would not answer and the test would fail.
Part 2 checks main() and the parameter in this process, with mcp.run and the window replaced.
"""

import json
import logging
import os
import queue
import socket
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import MagicMock, patch

_ROOT = Path(__file__).parent.parent
for _p in (_ROOT, _ROOT / "garmin", _ROOT / "clients", Path(__file__).parent):
    sys.path.insert(0, str(_p))

from support import check, section, summary

_TMP = Path(tempfile.mkdtemp(prefix="gla_stdio_"))
_HOME, _ARCH = _TMP / "home", _TMP / "archive"
_HOME.mkdir()
_ARCH.mkdir()
_LOG_DIR = _ARCH / "garmin_data" / "log" / "mcp"
_HTTP_BOOT = _HOME / ".garmin_mcp_server_boot.log"
_STDIO_BOOT = _HOME / ".garmin_mcp_server_boot_stdio.log"
_HTTP_BOOT.write_text("the boot log of the HTTP server", encoding="utf-8")

# a listening socket: an HTTP server is "running" on this port
_server = socket.socket()
_server.bind(("127.0.0.1", 0))
_server.listen()
_PORT = _server.getsockname()[1]

_ENV = {k: v for k, v in os.environ.items() if not k.startswith(("GARMIN_", "PYTHONIO"))}
_ENV.update({"USERPROFILE": str(_HOME), "HOME": str(_HOME), "GARMIN_OUTPUT_DIR": str(_ARCH),
             "GARMIN_MCP_HTTP_PORT": str(_PORT), "GARMIN_MCP_HEADLESS": "false",
             "GARMIN_MCP_DIARY_ENABLED": "0", "GARMIN_MCP_DIARY_EXPORT_ENABLED": "0"})
_SCRIPT = str(_ROOT / "clients" / "mcp_server.py")


def start(*params):
    return subprocess.Popen([sys.executable, _SCRIPT, *params], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, env=_ENV, cwd=str(_TMP))


section("1. a real process: handshake, tools, end")
_proc = start("--stdio")
_out, _err = queue.Queue(), []
threading.Thread(target=lambda: [_out.put(line) for line in _proc.stdout] and None, daemon=True).start()
_err_thread = threading.Thread(target=lambda: _err.extend(_proc.stderr), daemon=True)
_err_thread.start()
_lines = []


def send(message):
    _proc.stdin.write((json.dumps(message) + "\n").encode("utf-8"))
    _proc.stdin.flush()


def answer(number):
    """The response with this id; every line read on the way is kept for the check of stdout."""
    while True:
        line = _out.get(timeout=60)
        _lines.append(line)
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if data.get("id") == number:
            return data


try:
    send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}}})
    _init = answer(1)
    send({"jsonrpc": "2.0", "method": "notifications/initialized"})
    send({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    _tools = [t["name"] for t in answer(2)["result"]["tools"]]
    send({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "refresh_cache", "arguments": {}}})
    _refresh = answer(3)["result"]
    _proc.stdin.close()
    _code = _proc.wait(timeout=30)
finally:
    if _proc.poll() is None:
        _proc.kill()
    _err_thread.join(timeout=10)
while not _out.empty():
    _lines.append(_out.get())

check("the handshake answers although the HTTP port is taken and headless is off",
      _init.get("result", {}).get("serverInfo") is not None)
check("the tools are there", {"refresh_cache", "query_health", "query_context"} <= set(_tools))
check("a tool call runs", _refresh.get("isError") is False and "duration_seconds" in _refresh["content"][0]["text"])
check("the process ends with exit code 0 when the client closes stdin", _code == 0)
check("stdout carries protocol lines only", len(_lines) >= 3 and all(
    json.loads(line).get("jsonrpc") == "2.0" for line in _lines))
check("the log goes to stderr", any(b"(stdio)" in line for line in _err))
check("the operational log is in log/mcp/stdio/", len(list((_LOG_DIR / "stdio").glob("mcp_*.log"))) == 1)
check("no new log that the chat panel or the HTTP rotation would take for the HTTP server's",
      list(_LOG_DIR.glob("mcp_*.log")) == [])
check("the stdio boot log is its own file", _STDIO_BOOT.exists())
check("the HTTP server's boot log is untouched",
      _HTTP_BOOT.read_text(encoding="utf-8") == "the boot log of the HTTP server")
check("the cache was built", (_ARCH / "sqlite" / "mcp_cache.db").is_file())

section("2. unknown parameters end loudly")
for _params in (("--stido",), ("--stdio", "--extra"), ("-h",)):
    _STDIO_BOOT.write_text("kept", encoding="utf-8")
    _proc = start(*_params)
    _stdout, _stderr = _proc.communicate(timeout=60)
    check(f"{' '.join(_params)}: exit code 2, the parameter is named on stderr, nothing on stdout",
          _proc.returncode == 2 and b"--stdio" in _stderr and _params[0].encode() in _stderr and _stdout == b"")
    check(f"{' '.join(_params)}: no boot log is overwritten",
          _STDIO_BOOT.read_text(encoding="utf-8") == "kept"
          and _HTTP_BOOT.read_text(encoding="utf-8") == "the boot log of the HTTP server")
_server.close()

section("2b. --stdio without a data folder ends loudly")
_bare_home = _TMP / "bare_home"
_bare_home.mkdir()
_bare_env = {k: v for k, v in _ENV.items() if k != "GARMIN_OUTPUT_DIR"}
_bare_env.update({"USERPROFILE": str(_bare_home), "HOME": str(_bare_home)})
for _saved in (None, '{"base_dir": ""}'):
    if _saved is not None:
        (_bare_home / ".garmin_mcp_server_config.json").write_text(_saved, encoding="utf-8")
    _proc = subprocess.Popen([sys.executable, _SCRIPT, "--stdio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, env=_bare_env, cwd=str(_TMP))
    _stdout, _stderr = _proc.communicate(timeout=60)
    _label = "no saved settings" if _saved is None else "saved settings with an empty folder"
    check(f"{_label}: exit code 2, the reason on stderr, nothing on stdout",
          _proc.returncode == 2 and b"No data folder configured" in _stderr and _stdout == b"")
    check(f"{_label}: no archive and no boot log are created",
          not (_bare_home / "local_archive").exists()
          and not (_bare_home / ".garmin_mcp_server_boot_stdio.log").exists())
(_bare_home / ".garmin_mcp_server_config.json").write_text(json.dumps({"base_dir": str(_ARCH)}), encoding="utf-8")
_proc = subprocess.Popen([sys.executable, _SCRIPT, "--stdio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, env=_bare_env, cwd=str(_TMP))
_stdout, _stderr = _proc.communicate(timeout=60)      # stdin closes at once: start, then a normal end
check("a saved data folder is enough", _proc.returncode == 0 and b"(stdio)" in _stderr)

section("2c. --stdio with a data folder that does not exist ends loudly")
_gone = _TMP / "moved_away"
_a_file = _TMP / "a_file"
_a_file.write_text("x", encoding="utf-8")
_STDIO_BOOT_BARE = _bare_home / ".garmin_mcp_server_boot_stdio.log"
for _label, _saved, _env_value in (("saved folder is gone", _gone, None), ("saved path is a file", _a_file, None),
                                   ("folder from the environment is gone", _ARCH, _gone)):
    _STDIO_BOOT_BARE.unlink(missing_ok=True)
    (_bare_home / ".garmin_mcp_server_config.json").write_text(json.dumps({"base_dir": str(_saved)}),
                                                               encoding="utf-8")
    _case_env = dict(_bare_env) if _env_value is None else dict(_bare_env, GARMIN_OUTPUT_DIR=str(_env_value))
    _proc = subprocess.Popen([sys.executable, _SCRIPT, "--stdio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, env=_case_env, cwd=str(_TMP))
    _stdout, _stderr = _proc.communicate(timeout=60)
    check(f"{_label}: exit code 2, the reason on stderr, nothing on stdout",
          _proc.returncode == 2 and b"Data folder not found" in _stderr and _stdout == b"")
    check(f"{_label}: nothing is created", not _gone.exists() and not _STDIO_BOOT_BARE.exists())

section("3. main() in this process")
os.environ.update(_ENV)
import mcp_server
import mcp_update
from garmin import garmin_config as cfg

logging.disable(logging.CRITICAL)


def run_main(argv, headless=False):
    """main() with everything behind it replaced; returns the calls."""
    calls = {"sync": MagicMock(return_value={}), "run": MagicMock(), "gui": MagicMock(), "boot": MagicMock(),
             "oplog": MagicMock(return_value=None)}
    gui_module = MagicMock(run_gui=calls["gui"])
    with patch.object(mcp_update, "sync_all", calls["sync"]), patch.object(mcp_server.mcp, "run", calls["run"]), \
         patch.object(mcp_server, "_setup_boot_log", calls["boot"]), \
         patch.object(mcp_server, "_start_operational_log", calls["oplog"]), \
         patch.object(cfg, "MCP_HEADLESS", headless), patch.object(mcp_server.cfg, "MCP_HEADLESS", headless), \
         patch.dict(sys.modules, {"mcp_server_gui": gui_module}):
        mcp_server.main(argv) if argv is not None else mcp_server.main()
    return calls


_c = run_main(["--stdio"])
check("--stdio: stdio transport, no window", _c["run"].call_args_list == [((), {"transport": "stdio"})]
      and _c["gui"].call_count == 0)
check("--stdio: the start sync has no port guard and waits like the server start",
      _c["sync"].call_args_list == [((), {"is_boot": False, "wait_seconds": mcp_update.SYNC_WAIT_SECONDS})])
check("--stdio: its own boot log and the stdio log folder",
      _c["boot"].call_args[0] == (mcp_server.BOOT_LOG_NAME_STDIO,) and _c["oplog"].call_args[0][1] == "stdio")

_c = run_main(None)
check("without a parameter: the window as before, the start sync with the port guard",
      _c["gui"].call_count == 1 and _c["run"].call_count == 0
      and _c["sync"].call_args[1]["is_boot"] is True)
check("without a parameter: the HTTP boot log", _c["boot"].call_args[0] == (mcp_server.BOOT_LOG_NAME,))

_c = run_main([], headless=True)
check("without a parameter, headless: streamable-http as before, operational log in log/mcp/",
      _c["run"].call_args_list == [((), {"transport": "streamable-http"})] and _c["gui"].call_count == 0
      and _c["oplog"].call_args[0][1] == "")

summary()
