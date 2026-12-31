#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
clients/mcp_server.py
Garmin Local Archive — MCP Server (streamable-http transport)

Standalone MCP server process. Registers six MCP tools via the official
mcp SDK (mcp>=1.28,<2, verified against mcp==1.29.0): query_fit_activities,
query_raw, get_archive_metadata, list_available_fields are defined directly
here as thin 1:1 @mcp.tool() wrappers around maps/mcp_map.py, with no
broker/delegation logic of their own. query_health and query_context
(Codereview v1.7.0.1, Baustein 2.2) live in their own files instead —
clients/mcp_health.py / clients/mcp_context.py — imported here and
registered programmatically (`query_health = mcp.tool()(query_health)`)
rather than with `@mcp.tool()` at the definition site, since the shared
`mcp` FastMCP instance lives in this module and importing it into those
two files would be circular; see clients/mcp_query_common.py's module
docstring for the full reasoning. Their own routing/alias/fuzzy-match
logic lives in those two files (and clients/mcp_field_registry.py for
the underlying data), not in mcp_map.py — mcp_map.py's own
query_health()/query_context() stay the thin brokers they always were,
reachable only via the (currently always-false) live-archive branch of
_route_query().

Error handling: deliberately no translation code. mcp_map.py's degraded
results ({"error": ...} inside an otherwise normal return dict) pass
through unchanged as ordinary tool payloads (isError stays False — the
LLM sees a normal result with an "error" field). Genuine exceptions
(ValueError from query_raw/get_archive_metadata on an unknown
domain/kind) are left unhandled here by design — the mcp SDK
automatically converts any uncaught exception raised inside a
@mcp.tool()-decorated function into CallToolResult(isError=True, ...)
with str(exception) as the message.

Process model: standalone subprocess, analogous to
scheduler/daily_update.py — NOT an in-process thread off
garmin_app_base.py. Runs independently of the main GUI (Broker Layer
needs only the Python import path, no Qt).

Transport: mcp.run(transport="streamable-http"), host/port set on the
FastMCP constructor — host/port are constructor arguments for this SDK,
not run() arguments (verify against the installed mcp package version
with `pip show mcp` before relying on this if the SDK is ever
upgraded). Host is hardcoded "127.0.0.1", not configurable — a
deliberate security boundary. Port is garmin_config.MCP_HTTP_PORT
(ENV > config file > default 8756). Logging always goes to stderr.

Second transport, "--stdio" (MCP-stdio S2): an MCP client (for example Claude Desktop) starts the server
itself and talks to it over stdin/stdout. No window (whatever MCP_HEADLESS says), no port, no port guard;
stdout carries the protocol and nothing else. It does not start without an existing data folder. Its boot log is ~/.garmin_mcp_server_boot_stdio.log and its
operational log lies in garmin_data/log/mcp/stdio/, so that neither replaces the log of an HTTP server.
Without a parameter everything is HTTP as before; GLA itself (Start button, chat) always uses HTTP. Any
other parameter ends the program with a message.

Extra allowed hosts: the DNS-rebinding allowed_hosts/allowed_origins
check below is a separate mechanism from the hardcoded bind host above
— it validates the incoming Host/Origin headers, not which network
interface this process listens on; 127.0.0.1 stays the only bind
address either way. garmin_config.MCP_EXTRA_ALLOWED_HOSTS_ENABLED (off
by default, opt-in via app/panel_mcp.py or clients/mcp_server_gui.py)
adds garmin_config.MCP_EXTRA_ALLOWED_HOSTS on top of the SDK's own
127.0.0.1/localhost/::1 defaults — needed for Open WebUI running in
Docker, reachable only via host.docker.internal (not 127.0.0.1) from
inside its container. When the flag is off, transport_security=None is
passed unchanged, so the SDK's own localhost-only default branch
applies exactly as before.

Startup mode: the window stays the DEFAULT entry point, coupled to the
server ("the window is the server" — window closed = process closed).
Without --stdio, main() opens clients/mcp_server_gui.py::run_gui(), which starts the
HTTP server in a daemon thread and blocks in Tkinter's mainloop() on
this thread, unless garmin_config.MCP_HEADLESS is true (ENV/config-file
driven, NOT a CLI flag) — in that case main() calls _run_headless()
below instead: no window at all, mcp.run() blocks directly on this
thread, analogous to scheduler/daily_update.py. MCP_HEADLESS is
settable from both app/panel_mcp.py (GLA-integrated case) and this
window itself (clients/mcp_server_gui.py — takes effect on the next
start, not the running instance; primarily for the standalone case,
mcp_server.exe with no GLA installation present).

No process-liveness lockfile — a second instance fails naturally with
OSError when it cannot bind 127.0.0.1:MCP_HTTP_PORT — caught in
_run_headless() (and inside run_gui()'s server thread for the windowed
case) and logged, no separate pre-flight check needed. The
mcp_server_gui.py restart-confirmation poll does a TCP-connect-ping
loop against the port instead of watching a lockfile for a new PID.

Boot-log setup (_setup_boot_log()) runs right after the parameter and
data-folder checks of --stdio (their messages go to stderr only),
before the cloud-config check below, so import-time failures
in garmin_config or the MCP SDK are still captured somewhere on disk.
The operational log (inside the archive, rotating —
_start_operational_log() below) replaces the boot log once
MCP_BASE_DIR is confirmed reachable — no permanent duplication between
the two. This function lives here (not in mcp_server_gui.py) because
BOTH the headless and windowed paths need it; it is passed into
run_gui() as a plain callable rather than imported back from
mcp_server_gui.py, to avoid a circular import (this module already
imports mcp_server_gui.py to call run_gui()).

Cloud LLM config (garmin_config.MCP_LLM_CONFIG_FILE) is checked
informationally when MCP_LLM_BACKEND="cloud" — an incomplete/missing file
is never a startup blocker, only a log line; Ollama remains the default
and stays available regardless.

Entstehungsgeschichte (warum HTTP statt stdio, warum das Fenster
Standardeinstieg bleibt, warum das Lockfile entfiel, der Docker/
allowed-hosts-Fix): siehe CHANGELOG.md v1.7.0 / v1.7.0.1 / v1.7.0.2 /
v1.7.0.3.

Usage (T1, dev):
    python clients/mcp_server.py     # opens the window (default) or runs
                                      # headless, per garmin_config.MCP_HEADLESS
"""

import json
import logging
import os
import sys
from pathlib import Path

# ── sys.path root anchor — before any project-internal import ───────────
# This script can be invoked directly (python clients/mcp_server.py) from
# any working directory, so the src/ root must be added to sys.path before
# "from maps.mcp_map import ..." can resolve — maps/ is a real package,
# reachable via src/ alone.
#
# Correction (Teilbauauftrag c): garmin_config (added this session) is a
# flat import ("import garmin_config", not "import garmin.garmin_config"),
# same style as garmin_utils/garmin_validator/etc. — it needs src/garmin/
# itself on sys.path, not just src/. The original docstring claim "same
# anchor pattern as daily_update.py" was inaccurate: daily_update.py's
# _setup_paths() adds five subfolders (garmin, maps, dashboards, layouts,
# app) individually, not just the src/ root — that's what makes its flat
# imports resolve. Adding only garmin/ here (not all five) — this module
# has no need for dashboards/layouts/app, unlike the GUI-facing daily
# sync script.
#
# Correction (Teilbauauftrag e): the above covers T1/dev only — __file__
# does not point at a real on-disk src/ tree once this script is frozen
# (T3.3, PyInstaller --onefile). Confirmed at runtime (T3.3 manual test):
# "ModuleNotFoundError: No module named 'garmin_config'". The T1 branch
# above is kept unchanged (still correct for T1); a frozen branch is
# added for T3, following garmin_app_standalone.py's
# _register_embedded_packages() pattern — the closest existing precedent,
# since it already solves the same two-part problem this module has
# (a flat single-file import for garmin_config, plus a real package
# import for maps.mcp_map). Deliberately a standalone copy, not a shared
# import: mcp_server.exe must stay runnable on its own, independent of
# garmin_app_standalone.exe/T3.1's --onedir folder layout (explicit
# requirement — MCP must work without GLA present at all). frozen_paths.
# scripts_root()/add_to_path() were considered instead but not used here:
# despite the docstring calling it "central", no existing entry point
# (daily_update.py, garmin_app_standalone.py) actually uses it for its
# own bootstrap — introducing it here would add a fourth distinct
# bootstrap pattern to the project instead of reusing one of the three
# that already exist. daily_update.py's simpler root+scripts/ pattern was
# not used either: it never imports a maps.* submodule, so it never had
# to solve the package-with-subfolder problem this module has.
_SRC_ROOT   = Path(__file__).resolve().parent.parent
_GARMIN_DIR = _SRC_ROOT / "garmin"
for _p in (_SRC_ROOT, _GARMIN_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))


def _register_embedded_packages() -> None:
    """T3 only — no-op under T1/dev. Mirrors
    garmin_app_standalone.py::_register_embedded_packages(), narrowed to
    what this module actually imports (garmin_config flat, maps as a
    real package, clients/ flat for mcp_server_gui) — no app/, context/,
    dashboards/, layouts/, none of which mcp_server.py touches. A
    standalone copy, not a shared import — see comment above.

    clients/ added (v1.7 Teilbauauftrag f): main() imports mcp_server_gui
    (from mcp_server_gui import run_gui, lazily, in the non-headless
    branch — the default) — under T1/dev this resolves for free via
    Python's automatic sys.path[0] = script directory, which does not
    apply once frozen (sys.argv[0] points at the PyInstaller bootloader
    temp path, not the source tree). Same flat-import treatment as
    garmin_dir below — mcp_server_gui.py sits directly in
    scripts/clients/, not nested as its own package."""
    if not getattr(sys, "frozen", False):
        return
    import types
    scripts = Path(sys._MEIPASS) / "scripts"
    # scripts root itself (garmin_collector-3_experiment, Baustein 28) —
    # frozen_paths.py/version.py/build_manifest.py/garmin_app_base.py all
    # live directly here, not in a subfolder. clients/cloud_llm_client.py
    # does `import frozen_paths` at module level (reached via
    # mcp_server_gui.py's `import cloud_llm_client`, the default non-
    # headless branch of main() below) — without this, that import raised
    # ModuleNotFoundError: No module named 'frozen_paths' in a real T3.3
    # run (confirmed live, garmin_collector-3_experiment). This module had
    # only ever added scripts/garmin, scripts/clients and a synthetic
    # maps package — never the root itself, unlike garmin_app.py's T2
    # bootstrap (sys.path.insert(0, str(_scripts))), which always has.
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    garmin_dir = scripts / "garmin"
    if garmin_dir.exists() and str(garmin_dir) not in sys.path:
        sys.path.insert(0, str(garmin_dir))
    clients_dir = scripts / "clients"
    if clients_dir.exists() and str(clients_dir) not in sys.path:
        sys.path.insert(0, str(clients_dir))
    maps_dir = scripts / "maps"
    if maps_dir.exists() and "maps" not in sys.modules:
        mod = types.ModuleType("maps")
        mod.__path__    = [str(maps_dir)]
        mod.__package__ = "maps"
        sys.modules["maps"] = mod
    # DIARY v1.7.8.1 — REMOVABLE: maps/diary_map.py (reached through gateway_map only while "Diary in MCP" is on,
    # and imported lazily then) does "from diary import ...". Same treatment as maps above; with the switch off
    # nothing imports it, so the server starts exactly as before.
    diary_dir = scripts / "diary"
    if diary_dir.exists() and "diary" not in sys.modules:
        mod = types.ModuleType("diary")
        mod.__path__    = [str(diary_dir)]
        mod.__package__ = "diary"
        sys.modules["diary"] = mod


_register_embedded_packages()

# ── Logging — stderr only ────────────────────────────────────────────────
# With --stdio, stdout is the protocol channel: logging must stay on stderr.
# HTTP does not need this, the same handler is used for both. logging is
# configured before any other project import runs, in case an imported
# module logs at import time.
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    stream=sys.stderr,
)
logger = logging.getLogger(__name__)

# ── ENV setup — before garmin_config import (v1.7.0.3) ───────────────────
# garmin_config.BASE_DIR (and everything derived from it: LOG_DIR, RAW_DIR,
# SUMMARY_DIR, CONTEXT_DIR, ...) is resolved once at import time from
# GARMIN_OUTPUT_DIR alone — same caching-at-import-time behaviour
# scheduler/daily_update.py already documents and works around at its own
# Schritt 3 ("Gap detection needs garmin_quality which needs garmin_config
# which reads ENVs. Set a minimal ENV first so quality log path resolves
# correctly."). Without this, a standalone mcp_server.exe (no GLA process
# ahead of it to set GARMIN_OUTPUT_DIR) falls through to BASE_DIR's
# hardcoded default (~/local_archive) for every archive read — while
# garmin_config.MCP_BASE_DIR (used only for this module's own operational-
# log path and the GUI's Archive-path display, see mcp_server_gui.py)
# resolves correctly from the same config file, producing a silent
# divergence between what is shown and what is actually read
# (NOTES_v1.7.0.3.md — device_table read failure was the first symptom
# that surfaced this).
#
# Reads MCP_SERVER_CONFIG_FILE directly rather than importing garmin_config
# first and reading cfg.MCP_BASE_DIR — the whole point is to set the ENV
# var *before* that import, not after. This narrowly duplicates three
# lines of garmin_config._read_mcp_server_config()'s fallback shape;
# unavoidable, since garmin_config is not importable yet at this point.
# Guarded by "not already set" so an external GARMIN_OUTPUT_DIR (e.g. a
# future in-process/shared-environment scenario) always wins over the
# config file, same ENV > file > default precedence used everywhere else
# in this project.
if "GARMIN_OUTPUT_DIR" not in os.environ:
    _mcp_config_path = Path.home() / ".garmin_mcp_server_config.json"
    try:
        _saved_config = json.loads(_mcp_config_path.read_text(encoding="utf-8"))
        _saved_base_dir = _saved_config.get("base_dir")
        if _saved_base_dir:
            os.environ["GARMIN_OUTPUT_DIR"] = _saved_base_dir
    except (FileNotFoundError, ValueError):
        pass

import garmin_config as cfg  # noqa: E402 — after path/logging/ENV setup

from mcp.server.fastmcp import FastMCP  # noqa: E402 — after path/logging setup
from mcp.server.transport_security import TransportSecuritySettings  # noqa: E402

from maps import mcp_map  # noqa: E402 — after path/logging setup

# Absolute import, not "from . import mcp_update" (v1.7.1 fix) —
# mcp_server.py is invoked as a standalone script
# (python clients/mcp_server.py, or mcp_server.exe under T3.3), not
# imported as part of a package, so __package__ is empty at this point
# and a relative import raises "attempted relative import with no
# known parent package" (confirmed via test_all run, 2026-08-27). The
# clients/ directory is already reachable on sys.path — the same
# implicit sys.path[0] = script-directory mechanism the module
# docstring already documents for mcp_server_gui.py's own lazy import
# further down (see "Startup mode" in the module docstring above) —
# so a flat "import mcp_update" resolves the same way, no additional
# path setup needed.
import mcp_update  # noqa: E402 — after path/logging setup, v1.7.1

# Same flat-import treatment as mcp_update above — this module is
# invoked as a standalone script, and mcp_sql.py is itself only ever
# loaded via mcp_update.py's own flat "import mcp_sql" (see that
# module's docstring), so it is already resolvable on sys.path by the
# time this import runs. v1.7.1.1 — needed here for _route_query()'s
# SQLite-branch calls (get_health_range()/get_context_range()/
# get_raw_range()/get_metadata_range()) below.
import mcp_sql  # noqa: E402 — after path/logging setup, v1.7.1.1

# mcp_field_registry's five names (FIELD_UNITS, HEALTH_FIELD_ALIASES,
# HEALTH_FIELD_AMBIGUOUS, CONTEXT_FIELD_ALIASES, CONTEXT_FIELD_AMBIGUOUS)
# are no longer imported here directly (Codereview v1.7.0.1, Baustein
# 2.2) — the functions that used them (query_health, query_context,
# _enrich_with_units, _get_field_unit) all moved out to
# clients/mcp_health.py / mcp_context.py / mcp_query_common.py, which
# import mcp_field_registry themselves.


BOOT_LOG_NAME = ".garmin_mcp_server_boot.log"
BOOT_LOG_NAME_STDIO = ".garmin_mcp_server_boot_stdio.log"   # must not overwrite the HTTP server's boot log


def _setup_boot_log(name: str = BOOT_LOG_NAME) -> logging.FileHandler:
    """Attaches a FileHandler next to MCP_SERVER_CONFIG_FILE
    (~/.garmin_mcp_server_boot.log, for --stdio
    ~/.garmin_mcp_server_boot_stdio.log) to the root logger — captures
    everything from process start until the operational log (inside the
    archive, once MCP_BASE_DIR/base_dir is confirmed reachable) takes
    over. No rotation: each run overwrites the previous boot attempt —
    only the most recent start matters for diagnosing a failed launch,
    unlike the operational log's rolling history. Returns the handler so
    the caller (main()) can remove it once the operational log is up —
    no permanent duplication between boot log and operational log, per
    session decision (v1.7 Teilbauauftrag f)."""
    boot_log_path = cfg.MCP_SERVER_CONFIG_FILE.parent / name
    handler = logging.FileHandler(boot_log_path, mode="w", encoding="utf-8")
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.getLogger().addHandler(handler)
    return handler


LOG_MCP_MAX = 30  # rolling log file limit, same convention as
                  # garmin_config.LOG_RECENT_MAX / daily_update.LOG_DAILY_MAX

# _CONTEXT_CATEGORY_BUNDLES moved to mcp_field_registry.py (Codereview
# v1.7.0.1, Baustein 2.2) — needed by both mcp_health.py and
# mcp_context.py, living in the neutral shared registry avoids a direct
# file dependency between the two.


def _start_operational_log(base_dir: Path, subfolder: str = "") -> logging.FileHandler | None:
    """Creates <base_dir>/garmin_data/log/mcp/[subfolder/]mcp_YYYY-MM-DD_HHMMSS.log
    (subfolder "stdio" for a stdio server, which also has its own 30 files),
    attaches a FileHandler to the root logger, and prunes older files
    beyond LOG_MCP_MAX — same rotation shape as daily_update.py's
    _start_daily_log(). Returns None (not an error) if base_dir is not
    writable — the boot log remains the only destination in that case;
    the caller decides whether to warn.

    Lives here rather than in mcp_server_gui.py (unlike pre-v1.7.0.1)
    because both the headless path (_run_headless() below) and the
    windowed path (mcp_server_gui.py::run_gui()) need it — passed into
    run_gui() as a plain callable to avoid a circular import (this
    module already imports mcp_server_gui.py to call run_gui())."""
    import datetime

    log_dir = base_dir / "garmin_data" / "log" / "mcp" / subfolder
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        return None

    timestamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    log_path = log_dir / f"mcp_{timestamp}.log"
    try:
        handler = logging.FileHandler(log_path, encoding="utf-8")
    except OSError:
        return None
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.getLogger().addHandler(handler)

    # Prune — oldest first, same glob+mtime pattern as daily_update.py.
    logs = sorted(log_dir.glob("mcp_*.log"), key=lambda f: f.stat().st_mtime)
    for old in logs[:-LOG_MCP_MAX] if len(logs) > LOG_MCP_MAX else []:
        try:
            old.unlink()
        except OSError:
            pass

    return handler


def _cloud_llm_config_available() -> bool:
    """True if MCP_LLM_CONFIG_FILE has non-empty provider/model AND that
    provider has an API key stored in Windows Credential Manager
    (Baustein 23, garmin_collector-3_experiment — the key itself no
    longer lives in MCP_LLM_CONFIG_FILE at all, see
    clients/cloud_credential_store.py's own docstring). False (not an
    error) if missing, empty, or incomplete — Option 2 (cloud LLM
    backend) simply isn't usable; Ollama remains available regardless.

    Local import, not a module-top-level one like mcp_update/mcp_sql
    above — this is the only call site in this file that needs
    cloud_credential_store.py, an informational check only (see
    module docstring's own "Cloud LLM config" paragraph)."""
    try:
        data = json.loads(cfg.MCP_LLM_CONFIG_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return False
    provider = data.get("provider")
    if not (provider and data.get("model")):
        return False
    import cloud_credential_store
    return bool(cloud_credential_store.get_api_key(provider))


def _run_startup_sync(is_boot: bool = True) -> None:
    """
    SQLite proxy boot sync (v1.7.1) — runs synchronously, blocking,
    before mcp.run() is reached on any startup path (stdio, headless or
    windowed). A single named function called once from main(), before
    the MCP_HEADLESS branch — both _run_headless() below and
    mcp_server_gui.py::run_gui() (called from the windowed branch) then
    proceed unchanged afterwards, so this logic lives in exactly one
    place rather than being duplicated into mcp_server_gui.py (maintainer
    decision, NOTES_v1.7.1_session2.md).

    Result is logged only — the LLM is not connected yet at this point
    in any startup path (mcp.run() has not been reached). The same
    mcp_update.sync_all() mechanism, called again later via the
    refresh_cache() tool below, returns its result directly to the LLM
    instead — one shared sync mechanism, several callers that pass a
    different is_boot value (2026-08-28 correction: the port-bind
    concurrency guard inside sync_all() only makes sense here, before
    mcp.run() has bound the port — see mcp_update.py's module docstring
    for the full diagnosis).

    A failure here is not caught — an unusable SQLite cache at boot is
    surfaced immediately in the boot log rather than silently starting
    an MCP server whose refresh_cache() tool would then also fail on
    first use. When another process (export, daily run) is syncing right
    now, the start waits for it up to mcp_update.SYNC_WAIT_SECONDS; after
    that it fails like any other unusable cache. A second server start
    is refused at once by the port guard and does not wait.

    is_boot=False is the --stdio start: it uses no port, so the guard is
    left out; the wait for another process is the same.
    """
    logger.info("Starting SQLite proxy boot sync...")
    try:
        result = mcp_update.sync_all(is_boot=is_boot, wait_seconds=mcp_update.SYNC_WAIT_SECONDS)
    except mcp_update.SyncBusy as exc:
        logger.error("Could not start: %s — start the server again when it has finished", exc)
        raise
    logger.info("Boot sync complete: %s", result)


# Same three localhost patterns the mcp SDK (mcp.server.fastmcp.server,
# verified against the installed mcp==1.29.0 source) builds automatically
# when transport_security=None and host is 127.0.0.1/localhost/::1 —
# passing an explicit TransportSecuritySettings below skips that
# automatic branch entirely, so these three are duplicated here
# deliberately (no SDK-exposed constant to import instead). Recheck
# against the SDK source if the installed mcp package version ever
# changes (see module docstring's existing "pip show mcp" note).
_DEFAULT_ALLOWED_HOSTS = ["127.0.0.1:*", "localhost:*", "[::1]:*"]
_DEFAULT_ALLOWED_ORIGINS = ["http://127.0.0.1:*", "http://localhost:*", "http://[::1]:*"]

# ══════════════════════════════════════════════════════════════════════════════
#  Query-serving layer — split across four files as of Codereview
#  v1.7.0.1 (Baustein 2.1 + 2.2):
#    clients/mcp_field_registry.py — FIELD_UNITS, HEALTH_FIELD_ALIASES,
#      HEALTH_FIELD_AMBIGUOUS, CONTEXT_FIELD_ALIASES,
#      CONTEXT_FIELD_AMBIGUOUS, _CONTEXT_CATEGORY_BUNDLES (pure data)
#    clients/mcp_query_common.py — _route_query, _get_field_unit,
#      _enrich_with_units (shared helpers, no mcp/mcp_sql/mcp_map dep)
#    clients/mcp_health.py — query_health()
#    clients/mcp_context.py — query_context(), _resolve_context_bundle(),
#      _fetch_context_field()
#  See mcp_query_common.py's module docstring for why the split needed a
#  separate helpers module (circular-import avoidance) and why
#  query_health()/query_context() are imported + registered
#  programmatically below instead of staying here with `@mcp.tool()`.
# ══════════════════════════════════════════════════════════════════════════════

from mcp_query_common import _route_query, _get_field_unit, _match_field, _format_counterparts  # noqa: E402
from mcp_field_registry import RAW_FIELD_COUNTERPARTS  # noqa: E402 — v1.7.5.5, query_raw() hint


mcp = FastMCP(
    "Garmin Local Archive",
    host="127.0.0.1",
    port=cfg.MCP_HTTP_PORT,
    transport_security=(
        TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=_DEFAULT_ALLOWED_HOSTS + cfg.MCP_EXTRA_ALLOWED_HOSTS,
            allowed_origins=_DEFAULT_ALLOWED_ORIGINS,
        )
        if cfg.MCP_EXTRA_ALLOWED_HOSTS_ENABLED
        else None
    ),
)

# Tool names are aliased 1:1 to mcp_map.py's function names (no "_tool"
# suffix, no technical wrapper naming) — the MCP tool name is what the LLM
# sees and reasons about, so it should read as a domain question
# ("query_health"), not an implementation detail. Matches the naming
# convention observed across the MCP ecosystem (e.g. eddmann/garmin-
# connect-mcp, official SDK examples) and the "fachlich benannte Tools"
# decision from NOTES_v1.7-vorbereitung.md. The module-qualified
# mcp_map.query_health(...) call inside each wrapper avoids the name
# collision that a direct `from maps.mcp_map import query_health` plus a
# same-named @mcp.tool() def in this module would otherwise cause.

# query_health moved to clients/mcp_health.py (Codereview v1.7.0.1,
# Baustein 2.2). Same programmatic-registration reasoning as
# query_context below — see that comment for the full rationale.
from mcp_health import query_health  # noqa: E402 — after mcp = FastMCP(...) construction, v1.7.0.1
query_health = mcp.tool()(query_health)





# query_context moved to clients/mcp_context.py (Codereview v1.7.0.1,
# Baustein 2.2). Imported as a plain function and registered here
# programmatically (f = dec(f), same as `@mcp.tool()` at the definition
# site would do) — avoids mcp_context.py needing to import `mcp` back
# from this module, which would be circular. mcp_server.query_context
# still resolves exactly as before for tests/test_mcp.py's qualified
# `mcp_server.query_context(...)` calls.
from mcp_context import query_context  # noqa: E402 — after mcp = FastMCP(...) construction, v1.7.0.1
query_context = mcp.tool()(query_context)


# baselines/anomalies/gaps (v1.7.5 Block A) / correlate (v1.7.5 Block B)
# added in clients/mcp_stats.py. Same programmatic-registration
# reasoning as query_health/query_context above — see those comments
# for the full rationale.
from mcp_stats import baselines, anomalies, gaps, correlate  # noqa: E402 — after mcp = FastMCP(...) construction, v1.7.5
baselines = mcp.tool()(baselines)
anomalies = mcp.tool()(anomalies)
gaps = mcp.tool()(gaps)
correlate = mcp.tool()(correlate)

# DIARY v1.7.8.1 — REMOVABLE: the three diary tools exist ONLY when "Diary in MCP" was on when this server started
# (cfg.MCP_DIARY_ENABLED is the state at import). With the switch off clients/mcp_diary.py is not even imported, the
# tool list has the eleven tools it always had, and the diary package is not touched. A switch turned off while the
# server runs makes the tools answer "switched off" at once (they look at the switch on every call); turned on while
# it runs, the tools appear after the next start.
_DIARY_TOOLS_REGISTERED = False
if cfg.MCP_DIARY_ENABLED:
    from mcp_diary import list_diary_fields, query_diary, search_diary_notes  # noqa: E402 — after mcp = FastMCP(...)
    list_diary_fields = mcp.tool()(list_diary_fields)
    query_diary = mcp.tool()(query_diary)
    search_diary_notes = mcp.tool()(search_diary_notes)
    _DIARY_TOOLS_REGISTERED = True



@mcp.tool()
def query_fit_activities(field: str, date_from: str, date_to: str,
                          resolution: str = "daily") -> dict:
    """Query FIT activity data for a field over a date range. Not yet
    available (FIT pipeline is v1.8) — returns a clean "not available"
    result until then, never an error."""
    if _route_query("fit") == "sqlite":
        # Stöpsel (see routing weiche comment above) — no
        # mcp_sql.get_fit_range() exists yet (FIT pipeline is v1.8),
        # so the SQLite branch calls the same live degraded-result
        # path query_fit_activities always used, rather than a
        # not-yet-existing cache function. Replace with
        # mcp_sql.get_fit_range(date_from, date_to) once that lands —
        # no other change needed here or at any call site.
        return mcp_map.query_fit_activities(field, date_from, date_to, resolution)
    return mcp_map.query_fit_activities(field, date_from, date_to, resolution)


# ── query_raw: previous docstring (replaced v1.7.5.1) ──
# Not part of the MCP tool description — the docstring below is what
# mcp.tool() exposes to the calling LLM. Kept for future sessions.
# Note (v1.7.5.1): the text below promised field/domain filtering that the
# SQLite path (the only active one) did not apply at the time; the v1.7.5.1
# docstring stated that limitation instead.
# Note (v1.7.5.2): the limitation is fixed — field is now resolved
# (_match_field, auto-resolve on one near-match, else error + did_you_mean)
# and forwarded to mcp_sql.get_raw_range(); a domain other than "health" is
# an error, as only "health" holds raw data.
#
# Query raw, unprocessed archive data for a passthrough field over a
# date range. domain restricts the query to one domain ("health",
# "fit", "context") — omit to search all domains.
# ────────────────────────────────────────────────────────
@mcp.tool()
def query_raw(field: str, date_from: str, date_to: str,
              domain: str | None = None) -> dict:
    """Query archived Garmin data as stored in raw/, without value
    extraction, for fields the processed tools cannot reduce to a daily
    value (lists, event logs). Interpreting the content is up to the
    caller, and no units are provided. Use query_health instead whenever
    the data you need exists there: three of these fields have a
    processed counterpart there for everyday questions (floors:
    floors_climbed, daily_weigh_ins: body_weight, intensity_minutes_data:
    intensity_min_moderate and intensity_min_vigorous).

    field: one of the raw field names (health domain only; these are NOT
    listed by list_available_fields): daily_weigh_ins,
    menstrual_calendar_data, pregnancy_summary, lifestyle_logging_data,
    nutrition_daily_food_log, nutrition_daily_meals,
    nutrition_daily_settings, floors, intensity_minutes_data,
    body_battery_events, lactate_threshold, running_tolerance.
    date_from/date_to: ISO "YYYY-MM-DD", inclusive. domain: only "health"
    holds raw data.

    Only the requested field is returned. A field name that is almost
    right is corrected automatically (_meta.field_resolved_from /
    field_used show the substitution); an unknown name returns an error,
    with did_you_mean when similar names exist. A domain other than
    "health" returns an error.

    Result: {"health": {field: {"values": [{"date": ..., "raw": ...}],
    "source_resolution": "raw"}}}. A day that is not in the archive has no
    entry; an archived day with nothing stored for the field has
    "raw": null. Read-only; does not change the archive."""
    if domain is not None and domain.lower() != "health":
        return {
            "health": {},
            "error": f"domain {domain!r} holds no raw data -- only 'health' does",
            "_meta": {},
        }

    resolution_result = _match_field(
        field.lower(), field, set(mcp_map.list_raw_fields("health")["health"])
    )
    if "error" in resolution_result:
        error_result = {"health": {}, "error": resolution_result["error"], "_meta": {}}
        if "did_you_mean" in resolution_result:
            error_result["did_you_mean"] = resolution_result["did_you_mean"]
        return error_result

    resolved_field = resolution_result["resolved_field"]
    if _route_query("raw") == "sqlite":
        result = mcp_sql.get_raw_range(date_from, date_to, field=resolved_field)
    else:
        result = mcp_map.query_raw(resolved_field, date_from, date_to, domain=domain)
    result.setdefault("_meta", {})
    if resolution_result["field_resolved_from"] is not None:
        result["_meta"]["field_resolved_from"] = resolution_result["field_resolved_from"]
        result["_meta"]["field_used"] = resolution_result["field_used"]
    # v1.7.5.5 -- for a raw field with a processed counterpart, name it in
    # the answer itself (with or without values): the raw entry can be empty
    # while query_health holds the daily value, and a caller that read the
    # empty raw answer as "no data" would otherwise never find out.
    counterparts = RAW_FIELD_COUNTERPARTS.get(resolved_field)
    if counterparts:
        result["_meta"]["hint"] = (
            f"a processed daily value exists for this field: "
            f"{_format_counterparts(counterparts)} (query_health)"
        )
    return result


# ── get_archive_metadata: previous docstring (replaced v1.7.5.1) ──
# Not part of the MCP tool description — the docstring below is what
# mcp.tool() exposes to the calling LLM. Kept for future sessions.
# Note (v1.7.5.1): the v1.7.1.16 paragraph and the "Live path" paragraph
# below describe the LIVE branch (30-day default + "note"), which is not
# the one taken today (_route_query() pins every query to SQLite).
#
# Request archive-state metadata. kind selects the artefact:
# "stats" (coverage/quality overview — use this for "how big/healthy
# is my archive" questions), "device_table", "quality_log",
# "source_api_log", "token_log", "capability_config", "daily_logs",
# "fail_logs", "recent_logs".
#
# date_from/date_to (ISO "YYYY-MM-DD", inclusive) optionally narrow
# "quality_log", "source_api_log", "daily_logs", "fail_logs", and
# "recent_logs" to a date range — ignored for the other four kinds.
#
# v1.7.1.16 clarification (no behavior change): the 30-day-default-
# plus-"note" convenience described below only exists on the LIVE
# path (mcp_map.get_archive_metadata() -> metadata_map.py). On the
# SQLite-cached path (mcp_sql.get_metadata_range() — the one actually
# taken today, see _route_query()), omitting both dates for one of
# the five date-filterable kinds instead returns an empty result with
# no "note" at all; this is deliberate on that path (see
# mcp_sql.get_metadata_range()'s own docstring: "no 30-day-default
# fallback in this cache read"), not a bug — but the difference was
# previously undocumented at this public tool's own docstring level.
#
# Live path: omit both to get the last 30 days of that kind rather
# than the full archive history; the response then includes a "note"
# field saying so. Pass both explicitly for a specific or wider range
# on either path.
# ────────────────────────────────────────────────────────
@mcp.tool()
def get_archive_metadata(kind: str, date_from: str | None = None,
                          date_to: str | None = None) -> dict:
    """Read archive-state metadata: how complete and healthy the archive is,
    plus sync and quality logs. kind selects the artefact:
    - "stats": small coverage/quality overview (total, high/standard/failed
      counts, date range, coverage_pct, last sync, integrity warnings). Use
      this for "how big/complete/healthy is my archive" questions.
    - "device_table": devices seen in the archive, with date range and
      number of days each.
    - "quality_log": per-day quality register.
    - "source_api_log": one record per data fetch (time, source, validator
      status, endpoints fetched).
    - "token_log": token events (created/invalidated/blocked/valid/mfa/refreshed), never
      token contents.
    - "capability_config": which optional Garmin endpoints are enabled
      (may be empty).
    - "daily_logs", "fail_logs", "recent_logs": sanitized sync log lines,
      one entry per log file.

    date_from/date_to (ISO "YYYY-MM-DD", inclusive) are needed for
    "quality_log", "source_api_log", "daily_logs", "fail_logs" and
    "recent_logs": without both dates these return an empty result (no
    error, no default range). They are ignored for the other kinds. The
    log kinds are large (a single week of daily_logs is several hundred
    KB), so request only the days you need and prefer "stats" for
    overview questions.

    Result: {"data": ..., "error": None}. An unknown kind raises an error."""
    if _route_query("metadata") == "sqlite":
        return mcp_sql.get_metadata_range(kind, date_from=date_from, date_to=date_to)
    return mcp_map.get_archive_metadata(kind, date_from=date_from, date_to=date_to)


# ── list_available_fields: previous docstring (replaced v1.7.5.1) ──
# Not part of the MCP tool description — the docstring below is what
# mcp.tool() exposes to the calling LLM. Kept for future sessions.
# The v1.7.1.6 paragraph below documents the "units" key; the new
# docstring describes it in its current form.
#
# List all queryable fields, grouped by domain and source. Use this
# first if the set of available fields is unknown — omit domain for a
# full overview, or pass "health"/"context"/"fit" to narrow it.
#
# v1.7.1.6 unit field (this session): the result gains a "units" key
# alongside the existing "fields" key — a flat {field_name: unit}
# dict covering every field returned under "fields" for the requested
# domain(s). Additive only: "fields" itself keeps its original shape
# unchanged (a nested {domain: {source: [field, ...]}} name list), so
# existing callers reading "fields" (e.g. mcp_context.py's
# _resolve_context_bundle(), which iterates the plain name lists) are
# unaffected. See FIELD_UNITS in mcp_field_registry.py for the unit
# values and their source.
# ────────────────────────────────────────────────────────
@mcp.tool()
def list_available_fields(domain: str | None = None) -> dict:
    """List the queryable fields, grouped by domain and source. Call this
    first when the exact field name for query_health or query_context is
    unknown (the fields of query_raw are not listed here; they are named in
    that tool's description). Omit domain for the full overview, or pass
    "health" or "context" to narrow it — the narrowed result is much
    smaller. "fit" returns an empty list (not available yet); an unknown
    domain returns no fields rather than an error.

    Result: "domains" (the domain names), "metadata_kinds" (the archive-
    state kinds get_archive_metadata works with), "fields"
    ({domain: {source: [field, ...]}}; an empty list for "fit") and
    "units" ({field: unit} covering every field returned; values such as
    "index" or "text" mark fields without a physical unit). A field name
    ending in "_series" holds an intraday timeseries; any other name holds
    one value per day."""
    if _route_query("fields") == "sqlite":
        # Stöpsel, same principle as query_fit_activities' branch above —
        # list_available_fields() reflects the code's own field
        # registry (health_map/context_map's registered field names,
        # gateway_map's domain/metadata-kind lists), not archived data
        # that a sync could make stale — there is no cache benefit to
        # a SQLite-backed version, and no mcp_sql function exists for
        # it. Included in the weiche anyway, consistent with every other
        # tool wrapper except refresh_cache() (see NOTES_v1.7.1.1_session2.md)
        # rather than silently left out — both branches call the identical
        # live path, so
        # the routing decision is structurally present but has no
        # observable effect for this one tool, the same non-effect
        # query_fit_activities' branch currently has for a different
        # reason (no fit_map.py yet vs. no cache concept applicable at
        # all here).
        result = mcp_map.list_available_fields(domain)
    else:
        result = mcp_map.list_available_fields(domain)

    all_field_names: set[str] = set()
    for _domain_fields in result.get("fields", {}).values():
        if isinstance(_domain_fields, dict):
            for _source_fields in _domain_fields.values():
                all_field_names.update(_source_fields)
        elif isinstance(_domain_fields, list):
            all_field_names.update(_domain_fields)
    result["units"] = {name: _get_field_unit(name) for name in sorted(all_field_names)}
    if _DIARY_TOOLS_REGISTERED and cfg.read_diary_optin()[0]:
        # v1.7.8.1: the diary is not a domain (its fields are typed by hand and named by the user); a model that
        # looks here for a field finds the diary tools and the names of the diary's fields. Added after "units" on
        # purpose: these names have no unit entry.
        import mcp_diary
        result.setdefault("fields", {})["diary"] = mcp_diary.diary_field_names()
        result["diary_tools"] = list(mcp_diary.TOOL_NAMES)
    return result


@mcp.tool()
def refresh_cache() -> dict:
    """Manually trigger a SQLite cache sync against the archive — use
    this if recent archive changes (a sync just run, a backfill/recheck
    just completed) might not yet be reflected in query results. Runs
    the same sync the server already performs automatically at startup.
    May take a while on a large pending delta (long idle period since
    the last sync) — this call blocks until the sync finishes. If
    another program is syncing the cache at this moment, it returns
    "sync_skipped" at once; try again a little later."""
    try:
        return mcp_update.sync_all()
    except mcp_update.SyncBusy as exc:
        logger.warning("refresh_cache skipped: %s", exc)
        return {"sync_skipped": True, "reason": str(exc)}


def _hand_over_to_operational_log(boot_handler: logging.FileHandler, subfolder: str = "") -> None:
    """Starts the operational log and closes the boot log; if that fails, the boot log stays."""
    op_handler = _start_operational_log(cfg.MCP_BASE_DIR, subfolder)
    if op_handler is not None:
        logging.getLogger().removeHandler(boot_handler)
        boot_handler.close()
        logger.info("Operational log started under %s — boot log closed",
                    cfg.MCP_BASE_DIR)
    else:
        logger.warning(
            "Could not start operational log under %s — boot log stays "
            "active for this session", cfg.MCP_BASE_DIR)


def _run_stdio(boot_handler: logging.FileHandler) -> None:
    """--stdio (MCP-stdio S2): the protocol runs over stdin/stdout until the client closes stdin."""
    _hand_over_to_operational_log(boot_handler, "stdio")
    logger.info("Starting Garmin Local Archive MCP server (stdio)")
    mcp.run(transport="stdio")


def _run_headless(boot_handler: logging.FileHandler) -> None:
    """garmin_config.MCP_HEADLESS=true path (v1.7.0.1) — no Tkinter
    window at all, the server runs directly on this thread. Analogous
    to scheduler/daily_update.py's headless model. Split out of main()
    so the windowed branch there stays a two-line dispatch — both
    branches need the same operational-log handoff and the same
    OSError-on-bind handling; this function does it for the headless
    case, mcp_server_gui.py::run_gui() does the equivalent for the
    windowed case (same _start_operational_log() callable, passed in
    there instead of called directly, see that function's docstring)."""
    _hand_over_to_operational_log(boot_handler)

    logger.info("Starting Garmin Local Archive MCP server (headless) on "
                "http://127.0.0.1:%d", cfg.MCP_HTTP_PORT)
    try:
        mcp.run(transport="streamable-http")
    except OSError as exc:
        logger.error(
            "Could not start MCP server on 127.0.0.1:%d — port already in "
            "use (a second instance already running?) or not permitted: "
            "%s", cfg.MCP_HTTP_PORT, exc)
        sys.exit(1)


def _wants_stdio(argv) -> bool:
    """True for exactly "--stdio", False without parameters. Anything else ends the program (exit code 2):
    a mistyped parameter must not start an HTTP server or a window that the caller does not expect."""
    if not argv:
        return False
    if list(argv) == ["--stdio"]:
        return True
    logger.error("Unknown parameter(s): %s — the only one is --stdio", " ".join(argv))
    sys.exit(2)


def _require_data_folder() -> None:
    """--stdio only: without a saved or given data folder that exists the server would answer from an
    empty archive (~/local_archive, or a new one where a moved folder was), and no window shows the path. GARMIN_OUTPUT_DIR is set here either by the caller or
    from the saved base_dir (ENV setup above). Exit code 2, before anything is created."""
    folder = os.environ.get("GARMIN_OUTPUT_DIR")
    if folder:
        if Path(folder).expanduser().is_dir():
            return
        logger.error("Data folder not found: %s — connect the drive or save the current folder in the settings, "
                     "then start the client again", folder)
        sys.exit(2)
    logger.error("No data folder configured: save the settings once (GLA, tab 'MCP Server', 'Save Settings'; "
                 "or 'Save' in the server's own window) "
                 "or set GARMIN_OUTPUT_DIR, then start the client again")
    sys.exit(2)


def main(argv=()) -> None:
    stdio = _wants_stdio(argv)          # before the boot log: a wrong call overwrites nothing
    if stdio:
        _require_data_folder()
    boot_log_name = BOOT_LOG_NAME_STDIO if stdio else BOOT_LOG_NAME
    boot_handler = _setup_boot_log(boot_log_name)
    logger.info("mcp_server.exe starting — boot log at %s",
                cfg.MCP_SERVER_CONFIG_FILE.parent / boot_log_name)

    if cfg.MCP_LLM_BACKEND == "cloud" and not _cloud_llm_config_available():
        logger.warning(
            "MCP_LLM_BACKEND=cloud but %s is missing or incomplete — "
            "cloud backend not usable, Ollama remains the fallback",
            cfg.MCP_LLM_CONFIG_FILE,
        )

    # v1.7.1 — SQLite proxy boot sync. Runs before either startup path
    # below (headless or windowed) reaches mcp.run() — see
    # _run_startup_sync()'s own docstring for why this sits here rather
    # than inside _run_headless() or mcp_server_gui.py::run_gui().
    _run_startup_sync(is_boot=not stdio)

    if stdio:
        _run_stdio(boot_handler)
        return

    if cfg.MCP_HEADLESS:
        _run_headless(boot_handler)
        return

    # Windowed (default, session decision — NOTES_v1.7.0.1vorbereitung.md
    # Eckpunkt 6): the window owns the server the same way it did under
    # the stdio-era "the window is the server" model. Lazy import —
    # mcp_server_gui.py needs this module's sys.path setup (T1 anchor /
    # _register_embedded_packages()) to already have run, same reasoning
    # as garmin_config/mcp/maps imports above being deferred past the
    # logging setup.
    from mcp_server_gui import run_gui
    run_gui(mcp, logger, boot_handler, _start_operational_log)


if __name__ == "__main__":
    main(sys.argv[1:])
