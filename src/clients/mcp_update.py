#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
clients/mcp_update.py
Garmin Local Archive — SQLite Proxy, delta/sync logic

Compares mcp_sql.py's current cache state ("Ist") against maps/mcp_map.py's
live archive state ("Soll") and writes only the difference back through
mcp_sql.py. Owns no SQLite connection/schema logic itself (that is
mcp_sql.py's job) and no MCP-SDK dependency — this module is plain
Python, fully callable in isolation from mcp_server.py, exactly the
Single-Responsibility split KONZEPT_mcp_sqlite_proxy_V2.md specifies.

One mechanism, several callers (NOTES_v1.7.1_vorbereitung.md /
NOTES_v1.7.1_session2.md): sync_all() runs identically whether called
from clients/mcp_server.py's boot sequence (HTTP or --stdio, before
mcp.run(), result only logged), from the refresh_cache() MCP tool (result
returned as the tool's answer), from exports/export_runner.py or from
scheduler/daily_update.py. No second code path; the callers differ only
in is_boot (port guard) and wait_seconds (lock of another process).

Broker access exclusively through maps/mcp_map.py — never a direct
import of maps/gateway_map.py, maps/metadata_map.py, or any domain
broker, and never direct filesystem access into garmin_data/ or
context_data/. The only crossing point between the clients/ world and
the broker layer is mcp_map.py, even for the filename-only
introspection functions list_daily_log_filenames()/
list_fail_log_filenames()/list_recent_log_filenames() that exist solely
for this module's own use and are deliberately not registered as MCP
tools in mcp_server.py (see NOTES_v1.7.1_session2.md).

Import style: flat "import mcp_sql", not "from . import mcp_sql" — this
module is loaded via mcp_server.py's own flat "import mcp_update" (see
that module's docstring), which means mcp_update.py itself carries no
package context at import time; a relative import here would raise the
same "attempted relative import with no known parent package" error.
clients/ is already on sys.path by the time this module loads
(mcp_server.py's sys.path root anchor runs first), so the flat import
resolves the same way mcp_map/garmin_config already do.

Concurrency (NOTES_v1.7.1_session2.md; see KNOWN_ISSUES.md for the
case-1 diagnosis), three distinct cases:
  1. Two parallel mcp_server.py process starts, both mid boot-sync
     before either reaches mcp.run()'s own bind-based guard — closed
     by binding garmin_config.MCP_HTTP_PORT for the duration of
     sync_all(is_boot=True) only, released again before returning, so
     a second process attempting the same boot sync gets an immediate,
     clear OSError instead of an unpredictable "database is locked"
     error from SQLite midway through a sync. is_boot=False (the
     refresh_cache() path) skips this guard entirely — by the time
     refresh_cache() can be called at all, mcp.run() already legitimately
     holds this same port, so an unconditional bind attempt here would
     always fail after boot, making refresh_cache() permanently
     unusable at runtime.
  2. Two overlapping refresh_cache() calls after boot — guarded by
     _REFRESH_LOCK, a plain threading.Lock, analogous to
     garmin_quality.py's QUALITY_LOCK precedent. This is the right
     guard for this case; the port-bind in case 1 does not also cover
     it.
  3. Two processes that sync the same cache (server, export from the
     GUI, daily run) — guarded by a lock file next to the database
     (mcp_sync.lock, garmin_personal_lock.try_lock()), taken inside
     _REFRESH_LOCK so that calls within one process wait for each
     other as before, and after the port guard of case 1, so that a
     second server start is still refused at once while the first one
     waits. A caller says how long it waits (wait_seconds), then
     SyncBusy is raised and the cache was not touched. If no lock can
     be taken at all ("unavailable": folder not writable, not
     Windows) the sync runs without it and logs a warning — unlike the
     Personal run, for which "no lock" means "do not run": here the
     worst case is a sync that fails and is repeated by the next one.

Per-unit error handling (NOTES_v1.7.1_session2.md): a single failing
day/file/entry is caught, logged, and skipped — it never aborts the
whole sync_all() pass. Consistent with the archive's own established
"skip one bad file, keep the loop going" principle
(maps/metadata_map.py's _read_filtered_log_dir()).

Health field discovery: rather than maintaining a second, separately-
kept list of health field names in this module, sync_all() asks
maps/mcp_map.py's list_available_fields() for the current field set on
every run — one call per changed day, but the field list itself always
tracks health_map.py automatically, no manual sync needed when a new
field is added there.

Logging: own operational log under
<base_dir>/garmin_data/log/mcp/update/mcp_update_<timestamp>.log,
same naming/rotation convention as mcp_server.py's
_start_operational_log() (NOTES_v1.7.1_vorbereitung.md). The same
timestamp string used in this log file's name is also written as a
marker field on every line of this log, mcp_sql.py's log, and
mcp_server.py's own operational log for the same sync pass —
correlation across all three without a separate marker mechanism.

Entstehungsgeschichte: siehe CHANGELOG.md v1.7.1.
"""

import datetime
import json
import logging
import socket
import statistics
import threading
import time
from pathlib import Path

from garmin import atomic_io as aio
from garmin import garmin_config as cfg
from garmin import garmin_personal_lock
from maps import mcp_map

import mcp_sql

logger = logging.getLogger(__name__)

_REFRESH_LOCK = threading.Lock()

LOG_MCP_UPDATE_MAX = 30  # same rolling-log convention as mcp_server.py's LOG_MCP_MAX

_FORM_B_KINDS = ["stats", "device_table", "token_log", "capability_config"]
_RECENT_LOG_KINDS = ["daily_logs", "fail_logs", "recent_logs"]

# How many days without a raw/ file, at the *end* of the archive's
# known date range, are still worth an unconditional recheck before a
# missing field is treated as "confirmed absent for this day" — same
# purpose as garmin_quality.py's INTRADAY_RETRY_WINDOW_DAYS, but a
# deliberately independent constant: raw-passthrough fields (weigh-ins,
# blood pressure, etc.) have no factual link to the Garmin device's
# intraday-availability window that constant governs (the maintainer confirmed,
# NOTES_v1.7.1.1_session2.md — no prev_high-style coupling for raw).
RAW_RETRY_WINDOW_DAYS = 14

# v1.7.5 Block A — rolling baseline/anomaly recompute. BASELINE_WINDOW_DAYS
# mirrors dashboards/health_garmin_html-json_dash.py's BASELINE_DAYS (the
# reference implementation this was ported from) — the width of the
# rolling window a single day's baseline is averaged over.
# BASELINE_RECOMPUTE_DAYS is deliberately wider than BASELINE_WINDOW_DAYS:
# it is the pauschal "how far back do we redo this on every sync" fix for
# the cache-staleness risk ROADMAP.md names (a backfill/correction landing
# on day D can only affect baselines for days D+1..D+90 — recomputing the
# last 140 days on every pass covers a correction anywhere inside the
# last 140 days, not just within the baseline
# window itself; Maintainer-Entscheidung, 2026-10-07, see PROTOKOLL.md same
# date — deliberately no targeted invalidation, no automatic detection of
# older corrections, documented as a manual-reset-only limitation instead).
# BASELINE_STDEV_MULTIPLIER (mean +/- N*stdev) is the width of the
# statistical reference range anomaly_flag is judged against — unrelated
# to the dashboard's own age/fitness-adjusted ref_low/ref_high (those come
# from layouts/reference_ranges.py and need profile data this sync layer
# has no access to; the maintainer confirmed the two are intentionally different
# concepts, 2026-10-07). N=3 (~99.7% of a normal distribution), not the
# more common N=2 (~95%) — vital-sign day-to-day variance (HRV, resting
# HR, sleep) is itself substantial and biologically normal, so N=2 would
# flag roughly 1 in 20 days per field as "anomalous" purely from natural
# noise; N=3 cuts that false-positive rate to roughly 1 in 300 (maintainer,
# 2026-10-07: "+-2 ist für Vitalwerte etwas eng gefasst"). Always relative
# to each field's OWN stdev (computed fresh per field below), never a
# shared absolute threshold across fields of different units/scales.
BASELINE_WINDOW_DAYS = 90
BASELINE_RECOMPUTE_DAYS = 140
BASELINE_STDEV_MULTIPLIER = 3

# Maps each of the three recent-log kinds to the matching filename-only
# introspection function and the matching content-reading function on
# maps/mcp_map.py — kept as one explicit table here rather than three
# near-identical if/elif branches in sync_all() itself.
_RECENT_LOG_FUNCTIONS = {
    "daily_logs": {
        "list_filenames": mcp_map.list_daily_log_filenames,
        "get_lines": mcp_map.get_archive_metadata,
    },
    "fail_logs": {
        "list_filenames": mcp_map.list_fail_log_filenames,
        "get_lines": mcp_map.get_archive_metadata,
    },
    "recent_logs": {
        "list_filenames": mcp_map.list_recent_log_filenames,
        "get_lines": mcp_map.get_archive_metadata,
    },
}


def _start_update_log(base_dir: Path, timestamp: str) -> logging.FileHandler | None:
    """
    Creates <base_dir>/garmin_data/log/mcp/update/mcp_update_<timestamp>.log,
    attaches a FileHandler to this module's logger, and prunes older
    files beyond LOG_MCP_UPDATE_MAX — same rotation shape as
    mcp_server.py's _start_operational_log(). Returns None (not an
    error) if base_dir is not writable — sync_all() continues without a
    dedicated file log in that case, same "never a startup blocker"
    principle as the server's own log setup.
    """
    log_dir = base_dir / "garmin_data" / "log" / "mcp" / "update"
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        return None

    log_path = log_dir / f"mcp_update_{timestamp}.log"
    try:
        handler = logging.FileHandler(log_path, encoding="utf-8")
    except OSError:
        return None
    handler.setFormatter(
        logging.Formatter(f"%(asctime)s %(levelname)s [{timestamp}] %(message)s"))
    logger.addHandler(handler)

    logs = sorted(log_dir.glob("mcp_update_*.log"), key=lambda f: f.stat().st_mtime)
    for old in logs[:-LOG_MCP_UPDATE_MAX] if len(logs) > LOG_MCP_UPDATE_MAX else []:
        try:
            old.unlink()
        except OSError:
            pass

    return handler


# ══════════════════════════════════════════════════════════════════════════════
#  Context-resync marker consumption (v1.7.2.3 — see PROTOKOLL_experiment.md,
#  Baustein 5, for the full cross-module design/reasoning trail)
# ══════════════════════════════════════════════════════════════════════════════

_CONTEXT_RESYNC_ACK_FILENAME = "context_resync_ack.json"


def _context_resync_ack_path(base_dir: Path) -> Path:
    return base_dir / "garmin_data" / "log" / "mcp" / _CONTEXT_RESYNC_ACK_FILENAME


def _resync_key(entry: dict) -> tuple[str, str, str]:
    """(date, source, marked_at) — see context_silo_repair.py's
    _mark_pending_resync() docstring for why marked_at is part of the
    identity (v1.7.2.3 correction, 2026-09-20): two real repairs of the
    same (date, source) must be distinguishable, not collapse into one
    "already acked" entry."""
    return (entry.get("date"), entry.get("source"), entry.get("marked_at"))


def _read_context_resync_ack(base_dir: Path) -> set[tuple[str, str, str]]:
    """This module's own record of which pending-resync markers
    (identified by the full (date, source, marked_at) triple — see
    _resync_key()) it has already invalidated — own territory under
    garmin_data/log/mcp/, same as this module's rolling update logs,
    never context_data/ itself. Not per-run: sync_all() runs at *every*
    MCP server boot, so without a persistent record the same
    already-handled markers would be re-invalidated and re-queried on
    every single restart (maintainer, v1.7.2.3). Pruned against the current
    pending set by _apply_pending_context_resync() on every call — see
    that function's docstring for why an unbounded/permanent record is
    wrong here."""
    path = _context_resync_ack_path(base_dir)
    if not path.exists():
        return set()
    try:
        acked = json.loads(path.read_text(encoding="utf-8")).get("acked", [])
    except (OSError, json.JSONDecodeError):
        return set()
    return {_resync_key(e) for e in acked}


def _write_context_resync_ack(base_dir: Path, acked: set[tuple[str, str, str]]) -> None:
    path = _context_resync_ack_path(base_dir)
    payload = {"acked": [{"date": d, "source": s, "marked_at": m}
                          for d, s, m in sorted(acked)]}
    # atomic_io: context_resync_ack.tmp (the suffix is replaced, as before), then os.replace; creates the folder.
    # The marker is read again at every boot: no fsync, no retry; the .tmp is removed on a failure.
    aio.write_atomic(path, json.dumps(payload, ensure_ascii=False, indent=2), tmp=path.with_suffix(".tmp"))


def _apply_pending_context_resync(base_dir: Path) -> list[dict]:
    """
    Consumes context_silo_repair.py's pending-resync marker — read via
    mcp_map.get_archive_metadata("context_resync_pending"), the only
    crossing point into context_data/ (module docstring) — before the
    normal sync passes below run, so an invalidated day is picked back
    up by _sync_context_days() in the same pass.

    Soll/Ist check against this module's own ack record
    (_read_context_resync_ack()) before touching SQLite at all: only
    entries not yet acknowledged are invalidated.

    v1.7.2.3 correction (2026-09-20, found via a real archive round-trip
    — see PROTOKOLL_experiment.md): the ack is now pruned to the
    CURRENT pending set on every call (`acked &= pending_keys`) before
    the comparison, and matching uses the full (date, source, marked_at)
    triple (_resync_key()), not just (date, source). The original
    version kept every acked (date, source) pair forever and matched on
    that pair alone — correct for "don't reprocess the same still-open
    entry on the next boot", but wrong for "a second real repair of the
    same (date, source), issued before context_collector.py's next Sync
    Context run had a chance to clear the first one from pending" — that
    second repair silently vanished, matching an already-acked key from
    the first. Pruning-then-triple-matching fixes both: a still-open
    entry (same marked_at) is still deduplicated across boots, a
    genuinely new repair (fresh marked_at) is always processed, and the
    ack file never grows without bound.

    Per-entry error handling (same "one bad unit never aborts the whole
    pass" principle every other _sync_*() function in this module
    follows): a failing invalidate_context_day() call is logged and
    skipped, and that entry is deliberately NOT added to the ack record,
    so it is retried on the next pass rather than silently lost.

    Returns the {"date", "source", "marked_at"} entries actually
    invalidated this run — folded into sync_all()'s own result dict for
    visibility.
    """
    pending_result = mcp_map.get_archive_metadata("context_resync_pending")
    pending = pending_result.get("data") or []
    if not pending:
        return []

    pending_keys = {_resync_key(e) for e in pending}
    acked = _read_context_resync_ack(base_dir) & pending_keys
    new_entries = [e for e in pending if _resync_key(e) not in acked]
    if not new_entries:
        return []

    applied = []
    for entry in new_entries:
        day, source = entry.get("date"), entry.get("source")
        try:
            mcp_sql.invalidate_context_day(day, {source})
            applied.append(entry)
        except Exception as exc:
            logger.warning("Context resync: could not invalidate %s/%s: %s",
                            day, source, exc)

    if applied:
        acked |= {_resync_key(e) for e in applied}
        _write_context_resync_ack(base_dir, acked)
        logger.info("Context resync: invalidated %d pending marker(s)", len(applied))

    return applied


def _reconcile_field_registry() -> dict:
    """
    Compares the live field registry (maps/mcp_map.py's
    list_available_fields()) against what was registered on the last
    sync (mcp_sql.get_registered_fields()) — health as one domain,
    context per-source ("context:<source>") — and resets the affected
    sync-delta state whenever a domain's live field set has grown
    since it was last registered, so the next _sync_health_days()/
    _sync_context_days() pass picks up the new field for every
    already-cached day instead of requiring a manual mcp_cache.db
    deletion (see CHANGELOG.md's v1.7.1.16 "Migration note" and
    REFERENCE_MCP.md's "Cache rebuild note" — this closes exactly that
    gap).

    First run against a fresh/new DB (stored is None): seeds the
    registry only, no reset — there is nothing to resync yet, an empty
    cache does not need to be "fixed".

    Returns {"health": bool, "context:<source>": bool, ...} for every
    domain checked this run — True where a reset fired. sync_all()
    uses this to populate its own field_registry_resets result key.
    """
    resets: dict[str, bool] = {}

    live_health = set(
        mcp_map.list_available_fields(domain="health")["fields"]["health"].get("garmin", []))
    stored_health = mcp_sql.get_registered_fields("health")
    if stored_health is not None and live_health - stored_health:
        mcp_sql.reset_health_sync_state()
        logger.info("Field registry: health gained %s, resetting sync state",
                    sorted(live_health - stored_health))
        resets["health"] = True
    mcp_sql.set_registered_fields("health", live_health)

    context_fields = mcp_map.list_available_fields(domain="context")["fields"]["context"]
    for source, fields in context_fields.items():
        domain = f"context:{source}"
        live_fields = set(fields)
        stored_fields = mcp_sql.get_registered_fields(domain)
        if stored_fields is not None and live_fields - stored_fields:
            mcp_sql.reset_context_source(source)
            logger.info("Field registry: %s gained %s, resetting sync state",
                        domain, sorted(live_fields - stored_fields))
            resets[domain] = True
        mcp_sql.set_registered_fields(domain, live_fields)

    return resets


# Where this module notes the summary schema number the cached health days were read from
# (mcp_snapshots, one row of its own; no new table).
_SUMMARY_SCHEMA_SNAPSHOT = "summary_schema"


def _reconcile_summary_schema() -> bool:
    """
    Tells the cache that the summaries changed their schema (v1.7.6.6, finding F-15).

    _sync_health_days() re-reads a day only when the quality log's last_checked changed. A schema
    migration rewrites summary/ (new sections, filled fields) without touching last_checked, so
    days already in the cache would keep their old values. Here the cache learns it from the
    summaries themselves, without knowing the program's schema number:

      - all readable summaries carry one and the same number, and it is not the number noted at
        the last sync (or none was noted): reset_health_sync_state() — every health day is read
        again on this pass (rows are kept, nothing is deleted) — and the number is noted;
      - the same number as noted: nothing;
      - different numbers (a migration is due or still running) or no summary at all: nothing yet,
        nothing noted — the cache waits until the migration is through, so it never re-reads
        old values and then believes it is up to date;
      - nothing noted yet counts as "unknown", not as "fresh": a cache made before this check
        existed may hold old values. On a new database the reset touches no row.

    A damaged summary does not block anything (the metadata leaves it out). Never raises: a
    failure is a warning, the cache is left as it is and the number is not noted, so the next
    pass tries again. Returns True when the reset fired.
    """
    try:
        state_result = mcp_map.get_archive_metadata("summary_schema_state")
        state = state_result.get("data")
        if state_result.get("error") or not isinstance(state, dict):
            logger.warning("Summary schema check skipped — no state: %s", state_result.get("error"))
            return False
        version = state.get("min")
        if version is None or version != state.get("max"):
            return False
        stored = mcp_sql.get_snapshot(_SUMMARY_SCHEMA_SNAPSHOT)
        stored_version = stored.get("version") if isinstance(stored, dict) else None
        if stored_version == version:
            return False
        mcp_sql.reset_health_sync_state()
        mcp_sql.upsert_snapshot(_SUMMARY_SCHEMA_SNAPSHOT, {"version": version},
                                datetime.datetime.now().isoformat())
        logger.info("Summary schema: summaries are on schema %s (cache had %s) — health days are read again",
                    version, stored_version)
        return True
    except Exception as exc:
        logger.warning("Summary schema check failed (%s) — cache left as it is", exc)
        return False


# ── Diary (v1.7.8.1, DIARY — REMOVABLE) ──────────────────────────────────────────
# Where this module notes whether "Diary in MCP" was on at the last sync (mcp_snapshots, one row of its own),
# and the field list of the diary (a second row). The days themselves are in mcp_diary_days.
_DIARY_OPTIN_SNAPSHOT = "diary_optin"
_DIARY_FIELDS_SNAPSHOT = "diary_fields"


def _diary_begin() -> tuple[dict | None, dict]:
    """
    The first of the two diary steps of sync_all(): decides, before anything else is synced, whether the whole
    cache is rebuilt, and fetches the diary when "Diary in MCP" is on. A rebuild comes first because it empties
    EVERY table (mcp_sql.clear_all()) and the other syncs of the pass then fill the cache again.

    The cache is rebuilt when
      - the switch "Diary in MCP" is not what it was at the last sync (mcp_snapshots "diary_optin"; nothing noted
        counts as off) — in both directions: switching it off takes the diary out of the cache, switching it on
        starts from a clean cache; or
      - a day that is in the cache has no readable file any more (deleted, damaged, written by a newer version):
        a removal, and what was removed must not stay in the cache. A day that was only changed is NOT a removal:
        its row is replaced by _diary_apply(); a day that is new is added.
    The export switch is not looked at: it changes what the export may read, not what the cache holds.
    The switch is read fresh from the server-config file (and the ENV) at every pass, so a change made in the app
    counts at the next pass without a restart.

    Never raises. Returns (feed, info): feed is diary_map's feed when the switch is on and it could be read, else
    None; info is {"enabled", "rebuild", "error"} for the result of sync_all(). An error (the feed cannot be read,
    the cache cannot be emptied) is logged and reported, the cache is left as it is and the state is not noted, so
    the next pass tries again. No log line carries a note, an entry or a field name.
    """
    info = {"enabled": False, "rebuild": False, "error": None}
    try:
        enabled = bool(cfg.read_diary_optin()[0])
        info["enabled"] = enabled
        stored = mcp_sql.get_snapshot(_DIARY_OPTIN_SNAPSHOT)
        stored_enabled = bool(stored.get("enabled")) if isinstance(stored, dict) else False
        rebuild = enabled != stored_enabled
        feed = None
        if enabled:
            result = mcp_map.get_archive_metadata("diary_cache_feed")
            if result.get("error") or not isinstance(result.get("data"), dict):
                raise RuntimeError(result.get("error") or "no diary feed")
            feed = result["data"]
            if not rebuild:
                gone = [day for day in mcp_sql.get_diary_hashes()
                        if feed["days"].get(day, {}).get("state") != "ok"]
                rebuild = bool(gone)
        if rebuild:
            mcp_sql.clear_all()
            logger.info("Diary: the whole cache is rebuilt (switch %s, was %s%s)",
                        "on" if enabled else "off", "on" if stored_enabled else "off",
                        "; a cached day has no readable file" if enabled and stored_enabled else "")
        if rebuild or stored is None:
            mcp_sql.upsert_snapshot(_DIARY_OPTIN_SNAPSHOT, {"enabled": enabled},
                                    datetime.datetime.now().isoformat())
        info["rebuild"] = rebuild
        return feed, info
    except Exception as exc:
        logger.warning("Diary check failed (%s) — cache left as it is", type(exc).__name__)
        info["error"] = f"{type(exc).__name__}: {exc}"
        return None, info


def _diary_apply(feed: dict | None) -> tuple[int, int, int]:
    """
    The second diary step: puts the diary of `feed` (from _diary_begin()) into the cache. A day that is new or whose
    content hash changed replaces its row (additive: nothing is rebuilt for it), the field list is stored when it
    changed. A day that cannot be read (damaged, newer version) is not cached, only counted.

    Returns (days_updated, days_failed, days_unreadable); (0, 0, 0) when feed is None (switch off or no feed).
    Never raises: a failing row is counted in days_failed and logged by kind, the rest goes on.
    """
    if feed is None:
        return 0, 0, 0
    updated = failed = unreadable = 0
    try:
        if mcp_sql.get_snapshot(_DIARY_FIELDS_SNAPSHOT) != feed["fields"]:
            mcp_sql.upsert_snapshot(_DIARY_FIELDS_SNAPSHOT, feed["fields"], datetime.datetime.now().isoformat())
        cached = mcp_sql.get_diary_hashes()
    except Exception as exc:
        logger.warning("Diary: field list or hashes could not be stored (%s)", type(exc).__name__)
        return 0, 1, 0
    for day in sorted(feed["days"]):
        entry = feed["days"][day]
        if entry["state"] != "ok":
            unreadable += 1
            continue
        if cached.get(day) == entry["hash"]:
            continue
        try:
            mcp_sql.upsert_diary_day(day, entry["hash"], entry["payload"])
            updated += 1
        except Exception as exc:
            failed += 1
            logger.warning("Diary: a day could not be stored (%s)", type(exc).__name__)
    return updated, failed, unreadable


def _sync_health_days() -> tuple[int, int]:
    """
    Form A, health: get_stats() for the archive's real date_min/date_max
    (never a hardcoded or guessed range, never the 30-day default —
    NOTES_v1.7.1_session2.md), then get_quality_log() over that full
    range to learn every day's current last_checked. A day is a sync
    candidate if last_checked differs from
    mcp_sql.get_health_compare_value()'s current answer for that day —
    covers both improvements and downgrades, no special case needed
    (NOTES_v1.7.1_session2.md, quality_log delta section).

    v1.7.1.1 diagnosis correction (session 2026-08-28): the original
    compare_value was last_attempt, which garmin_quality.py only sets
    on an actual recheck attempt — for an archive where days reach
    "high"/"standard" on first contact and never need a recheck,
    last_attempt stays null for effectively every day, so this
    function silently synced nothing. last_checked is written on
    every upsert (new day or recheck alike) and is therefore never
    null — see KNOWN_ISSUES.md for the full diagnosis chain.

    Returns (days_updated, days_failed) — days_failed lets sync_all()'s
    result surface a partial-failure count instead of silently absorbing
    it into "not updated" (build_dep_map.py flagged the per-day
    try/except below as risk="silent" — the exception was already
    logged, but the caller had no way to learn a failure occurred at
    all, same pattern KNOWN_ISSUES.md's Cluster G already names for
    context/context_api.py — fixed here rather than left as a second
    instance of the same gap).
    """
    stats_result = mcp_map.get_archive_metadata("stats")
    date_min = stats_result["data"]["date_min"]
    date_max = stats_result["data"]["date_max"]
    if date_min is None or date_max is None:
        return 0, 0  # empty archive — nothing to sync

    quality_result = mcp_map.get_archive_metadata(
        "quality_log", date_from=date_min, date_to=date_max)
    days = quality_result["data"]["days"]

    fields_result = mcp_map.list_available_fields(domain="health")
    field_names = fields_result["fields"]["health"].get("garmin", [])

    updated = 0
    failed = 0
    for entry in days:
        day = entry["date"]
        live_compare_value = entry.get("last_checked")
        if live_compare_value is None:
            continue  # entry has no last_checked at all — malformed, skip
        try:
            cached_compare_value = mcp_sql.get_health_compare_value(day)
            if live_compare_value == cached_compare_value:
                continue

            payload = {}
            for field in field_names:
                field_result = mcp_map.query_health(field, day, day)
                payload[field] = field_result["health"]

            mcp_sql.upsert_health_day(day, payload, live_compare_value)
            _update_day_status(day, quality=entry.get("quality"))
            updated += 1
        except Exception as exc:
            logger.warning("Health day %s failed to sync, skipping: %s", day, exc)
            failed += 1
            continue

    return updated, failed


def _sync_health_baselines() -> tuple[int, int]:
    """
    v1.7.5 Block A: rolling baseline/anomaly recompute, pauschal over
    the last BASELINE_RECOMPUTE_DAYS days on every sync pass (see the
    constants' own comments above for why — cache-staleness fix,
    Maintainer-Entscheidung 2026-10-07). Anchored on the archive's own
    date_max, not wall-clock "today", so a sync run against an archive
    that is itself not fully up to date still recomputes relative to
    the data that actually exists.

    Reads only from the already-synced mcp_health_days cache via
    mcp_sql.get_health_range() (one range read covering
    BASELINE_RECOMPUTE_DAYS + BASELINE_WINDOW_DAYS days, not a
    per-day/per-field live query) — never the live archive directly,
    same "SQLite is the only read path for this sync layer" principle
    _sync_health_days() already follows for its own writes. Everything
    this function writes is therefore fully reconstructible from
    mcp_health_days alone, which is itself fully reconstructible from
    the live archive (see mcp_sql.py's own module docstring) — a lost
    mcp_cache.db loses nothing this function would need to recreate.

    *_series (intraday) fields are skipped — a rolling daily average
    over a minute-by-minute timeseries is not a meaningful "baseline".
    Categorical/text-valued fields (e.g. sleep_score_feedback,
    hrv_status) are also effectively excluded — their values are
    filtered out at read time (see values_by_field construction below),
    so they always end up with an empty window (baseline_avg/ref_low/
    ref_high/anomaly_flag all None), never attempted against
    statistics.mean()/stdev(), which would raise on a non-numeric value
    (found via a real-archive run, 2026-10-07).

    A field/day with fewer than 2 values in its 90-day window gets
    ref_low/ref_high/anomaly_flag all None (not enough data to judge,
    distinct from "judged and found normal") — baseline_avg can still
    be a plain mean down to a single available value.

    Returns (entries_updated, entries_failed) — same per-unit failure
    surfacing principle as every other _sync_* function in this module;
    one failing (day, field) combination is logged and skipped, it
    never aborts the rest of the pass.
    """
    stats_result = mcp_map.get_archive_metadata("stats")
    date_max = stats_result["data"]["date_max"]
    if date_max is None:
        return 0, 0  # empty archive — nothing to sync

    anchor = datetime.date.fromisoformat(date_max)
    recompute_from = anchor - datetime.timedelta(days=BASELINE_RECOMPUTE_DAYS - 1)
    window_start = recompute_from - datetime.timedelta(days=BASELINE_WINDOW_DAYS)

    fields_result = mcp_map.list_available_fields(domain="health")
    field_names = [
        f for f in fields_result["fields"]["health"].get("garmin", [])
        if not f.endswith("_series")
    ]

    range_result = mcp_sql.get_health_range(window_start.isoformat(), date_max)
    values_by_field: dict[str, dict[str, float]] = {}
    for field in field_names:
        field_result = range_result["health"].get(field, {})
        values_by_field[field] = {
            v["date"]: v["value"]
            for v in field_result.get("values", [])
            # v["value"] is not None: no entry for this day. isinstance check
            # (2026-10-07, real-archive run): several health fields are
            # categorical/text, not numeric (e.g. sleep_score_feedback,
            # sleep_score_qualifier, hrv_status, hrv_feedback) — a rolling
            # mean/stdev is meaningless for them and statistics.mean()/
            # stdev() raise on a non-numeric value. Filtered out here, once,
            # rather than guarded separately at every later read site (window
            # building and the day's own value both read through this same
            # dict) -- isinstance(..., bool) excluded too since bool is a
            # subclass of int in Python and no health field is boolean-valued.
            if v.get("value") is not None
            and isinstance(v["value"], (int, float))
            and not isinstance(v["value"], bool)
        }

    recompute_dates = [
        (recompute_from + datetime.timedelta(days=i)).isoformat()
        for i in range(BASELINE_RECOMPUTE_DAYS)
    ]

    updated = 0
    failed = 0
    for field in field_names:
        by_date = values_by_field.get(field, {})
        for day in recompute_dates:
            try:
                d = datetime.date.fromisoformat(day)
                window = [
                    by_date[prior_day]
                    for i in range(1, BASELINE_WINDOW_DAYS + 1)
                    if (prior_day := (d - datetime.timedelta(days=i)).isoformat()) in by_date
                ]

                baseline_avg = round(statistics.mean(window), 2) if window else None
                if len(window) >= 2:
                    spread = statistics.stdev(window) * BASELINE_STDEV_MULTIPLIER
                    ref_low = round(baseline_avg - spread, 2)
                    ref_high = round(baseline_avg + spread, 2)
                else:
                    ref_low = None
                    ref_high = None

                day_value = by_date.get(day)
                if day_value is None or ref_low is None:
                    anomaly_flag = None
                else:
                    anomaly_flag = day_value < ref_low or day_value > ref_high

                mcp_sql.upsert_health_baseline(
                    day, field, baseline_avg, ref_low, ref_high, anomaly_flag)
                updated += 1
            except Exception as exc:
                logger.warning(
                    "Baseline for %s/%s failed to sync, skipping: %s", field, day, exc)
                failed += 1
                continue

    return updated, failed


def _sync_structured_log(kind: str) -> tuple[int, int]:
    """
    Form C, structured logs (quality_log/source_api_log): per-entry
    compare_value diff against mcp_sql's cached value. compare_value's
    meaning is formspecific — last_checked for quality_log, max(fetched_at,
    backfilled_fields values) for source_api_log (NOTES_v1.7.1_session2.md
    correction — fetched_at alone misses additive backfills).

    v1.7.1.1 diagnosis correction (session 2026-08-28): quality_log's
    compare_value was originally last_attempt — see _sync_health_days()'s
    docstring for why that field is null for effectively every day in
    an archive with no recheck history, and why last_checked (written
    on every upsert, never null) replaces it here too.

    Returns (entries_updated, entries_failed) — see _sync_health_days()'s
    docstring for why the failure count is surfaced rather than absorbed.
    """
    result = mcp_map.get_archive_metadata(kind)
    if result["data"] is None:
        return 0, 0

    if kind == "quality_log":
        entries = {e["date"]: e for e in result["data"]["days"]}
        compare_values = {
            date_key: entry.get("last_checked")
            for date_key, entry in entries.items()
        }
    else:  # source_api_log
        entries = result["data"]
        compare_values = {}
        for date_key, entry in entries.items():
            candidates = [entry.get("fetched_at")]
            candidates.extend(entry.get("backfilled_fields", {}).values())
            compare_values[date_key] = max(c for c in candidates if c is not None)

    updated = 0
    failed = 0
    for date_key, entry in entries.items():
        live_compare_value = compare_values.get(date_key)
        if live_compare_value is None:
            continue
        try:
            cached_compare_value = mcp_sql.get_structured_log_compare_value(kind, date_key)
            if live_compare_value == cached_compare_value:
                continue
            mcp_sql.upsert_structured_log_entry(kind, date_key, entry, live_compare_value)
            updated += 1
        except Exception as exc:
            logger.warning("%s entry %s failed to sync, skipping: %s", kind, date_key, exc)
            failed += 1
            continue

    return updated, failed


def _sync_recent_log_files(kind: str) -> tuple[int, int]:
    """
    Form C, log files (daily_logs/fail_logs/recent_logs): full filename
    diff on every sync, no delta trigger via mcp_health_days — a log
    file's filename-date is the sync timestamp, not necessarily the
    archived day it reports on (NOTES_v1.7.1_session2.md, mcp_recent_logs
    correction). list_filenames() covers the full archive range implicitly
    via the same wide date_from/date_to used for health, passed in by the
    caller — see sync_all().

    Returns (files_added, files_failed) — see _sync_health_days()'s
    docstring for why the failure count is surfaced rather than absorbed.
    """
    funcs = _RECENT_LOG_FUNCTIONS[kind]
    known_filenames = mcp_sql.get_known_recent_log_filenames(kind)

    filenames_result = funcs["list_filenames"]()
    entries = filenames_result["data"] or []

    added = 0
    failed = 0
    for entry in entries:
        filename = entry["filename"]
        if filename in known_filenames:
            continue
        try:
            log_date = entry["log_date"]
            lines_result = funcs["get_lines"](kind, date_from=log_date, date_to=log_date)
            lines = lines_result["data"] or []
            mcp_sql.upsert_recent_log_file(kind, filename, log_date, lines)
            added += 1
        except Exception as exc:
            logger.warning("%s file %s failed to sync, skipping: %s", kind, filename, exc)
            failed += 1
            continue

    return added, failed


def _sync_context_days() -> tuple[int, int]:
    """
    Form A, context: per-source completeness delta (v1.7.1.1 follow-up
    fix, replacing the original existence-only delta — see
    mcp_sql.get_context_day_state()'s docstring for the full
    rationale). A day is a sync candidate if any currently-registered
    context source is missing from its complete_sources set. Missing
    sources are re-queried; a source already in attempted_sources
    (queried once before, still without data) is queried exactly one
    more time and then either gains data (added to complete_sources)
    or is accepted as permanently empty for that day (maintainer: "wenn der
    tag leer ist und nicht liefern kann als ok markieren" — no
    unbounded retry, no age-window needed the way raw-passthrough
    fields required, since a context source either answers with data
    or with a definitive "nothing here", unlike raw/health's
    possible-later-availability case). Uses the same date_min/date_max
    range as health so a long-idle archive's older, still-incomplete
    context days are not silently skipped by an implicit default range.

    Returns (days_touched, days_failed) — days_touched counts days
    where at least one source was (re-)queried, mirroring
    _sync_raw_fields()'s "touched" terminology rather than the old
    "added" (a day can now be legitimately revisited more than once,
    unlike the old existence-only model where "added" meant "written
    for the first and only time") — see _sync_health_days()'s
    docstring for why the failure count is surfaced rather than
    absorbed.
    """
    stats_result = mcp_map.get_archive_metadata("stats")
    date_min = stats_result["data"]["date_min"]
    date_max = stats_result["data"]["date_max"]
    if date_min is None or date_max is None:
        return 0, 0

    fields_result = mcp_map.list_available_fields(domain="context")
    # v1.7.1.11 Session 4 — Rueckbau des Session-3-Ausschlusses (siehe
    # NOTES_v1.7.1.11.md Session 4): "_series" (intraday, raw/) Felder
    # gehoeren wie jedes andere Feld in den proaktiven SQLite-Sync.
    # Zeitreihen ueber JSON direkt abzufragen statt ueber den Cache war
    # explizit unerwuenscht (maintainer, Session-4-Ausloeser). context_sources
    # nutzt wieder die volle, ungefilterte Feldliste aus
    # list_available_fields(domain="context"). _resolve_context_bundle()'s
    # eigener "_series"-Skip (Anchor 6.1) bleibt unabhaengig davon
    # bestehen — der betrifft nur die Bundle-Kollisionslogik (Tageswert-
    # Quellenauswahl), nicht den Cache-Sync.
    #
    # Nach diesem Rueckbau: mcp_cache.db muss einmalig geleert/neu
    # aufgebaut werden (rein abgeleitete Tabelle, siehe SESSION_BASE) —
    # sonst bleiben bereits als complete_sources markierte Sources ohne
    # ihre "_series"-Felder haengen, da complete_sources quellen-, nicht
    # feld-granular gefuehrt wird.
    context_sources = {
        source: fields
        for source, fields in fields_result["fields"]["context"].items()
    }
    all_source_names = set(context_sources.keys())

    touched = 0
    failed = 0
    current = datetime.date.fromisoformat(date_min)
    end = datetime.date.fromisoformat(date_max)
    while current <= end:
        day = current.isoformat()
        current += datetime.timedelta(days=1)
        try:
            existing = mcp_sql.get_context_day_state(day)
            payload = existing["payload"] if existing is not None else {}
            complete_sources = existing["complete_sources"] if existing is not None else set()
            attempted_sources = existing["attempted_sources"] if existing is not None else set()

            missing_sources = all_source_names - complete_sources
            # A source already attempted once without data gets exactly
            # one more try (this pass) — a source never attempted at all
            # gets its first try. Both cases query the same way below;
            # the distinction only matters for what happens on a repeat
            # empty result (see below).
            sources_to_query = missing_sources
            if not sources_to_query:
                continue  # day already complete — nothing to do

            day_had_activity = False
            for source in sources_to_query:
                field_names = context_sources[source]
                source_had_data = False
                for field in field_names:
                    field_result = mcp_map.query_context(field, day, day)
                    source_result = field_result["context"].get(source, {})
                    if source_result and "error" not in source_result:
                        payload.setdefault(source, {})[field] = source_result
                        source_had_data = True
                day_had_activity = True
                if source_had_data:
                    complete_sources.add(source)
                    attempted_sources.add(source)
                elif source in attempted_sources:
                    # Second empty result in a row for this source —
                    # accepted as permanently empty for this day (maintainer,
                    # see docstring). Counted as "complete" too: an
                    # accepted-empty source must not keep re-triggering
                    # sources_to_query on every future sync pass, same
                    # "no dauer-resync" concern raw-passthrough already
                    # solved differently (age window) — here solved by
                    # folding "confirmed empty" into the same set as
                    # "confirmed has data", since both mean "settled,
                    # do not touch again".
                    complete_sources.add(source)
                else:
                    # First empty result — mark attempted, will get one
                    # more try on the next sync pass.
                    attempted_sources.add(source)

            if not day_had_activity:
                continue

            mcp_sql.upsert_context_day(day, payload, complete_sources, attempted_sources)
            if complete_sources == all_source_names:
                _update_day_status(day, context="yes")
            touched += 1
        except Exception as exc:
            logger.warning("Context day %s failed to sync, skipping: %s", day, exc)
            failed += 1
            continue

    return touched, failed


def _update_day_status(day: str, quality: str | None = None,
                        context: str | None = None, fit: str | None = None) -> None:
    """Read-modify-write helper for mcp_day_status — preserves whichever
    of the three columns the caller did not pass, rather than
    clobbering them with None."""
    existing = mcp_sql.get_day_status(day) or {"quality": None, "context": None, "fit": None}
    mcp_sql.upsert_day_status(
        day,
        quality=quality if quality is not None else existing["quality"],
        context=context if context is not None else existing["context"],
        fit=fit if fit is not None else existing["fit"],
    )


def _sync_one_raw_field(day: str, field: str) -> bool:
    """
    Queries a single (day, field) raw-passthrough value through
    mcp_map.query_raw() and upserts the result — recheck/attempts/
    last_attempt computed per the module's own convention (the maintainer's
    explicit reference to garmin_quality.py's recheck/attempts pattern,
    reimplemented independently rather than imported — see
    mcp_sql.upsert_raw_field()'s docstring for why).

    Exception during the query -> caught here (not propagated),
    recheck=1, attempts incremented, logged (mirrors "failed" in
    garmin/quality/_maint.py) — returns False. No exception, value
    present -> recheck=0 (resolved) — returns True. No exception,
    value absent (payload["raw"] is None) -> recheck depends on
    day_age against RAW_RETRY_WINDOW_DAYS: still within the window ->
    recheck=1 (too early to call this "confirmed absent"), outside
    the window -> recheck=0 (accepted as final, same "high forever"
    spirit as garmin/quality/_maint.py's high-quality entries, applied
    here to "no value" instead of "quality assessed") — returns True
    either way (a successfully-determined absence is not a failure).

    Never raises — the caller (_sync_raw_fields()) only needs the
    returned bool for its fields_failed count, same
    "mcp_sql.py throws, callers catch per unit" split used everywhere
    else in this module, just localized one level lower here since a
    single field's exception must not also block its sibling fields
    on the same day from being attempted.
    """
    attempts_before = mcp_sql.get_raw_field_attempts(day, field)
    now_str = datetime.datetime.now().isoformat()

    try:
        result = mcp_map.query_raw(field, day, day, domain="health")
        field_result = result["health"].get(field, {})
        values = field_result.get("values", [])
        raw_value = values[0]["raw"] if values else None
    except Exception as exc:
        logger.warning("Raw field %s/%s failed to sync, skipping: %s",
                        day, field, exc)
        mcp_sql.upsert_raw_field(day, field, None, recheck=True,
                                  attempts=attempts_before + 1, last_attempt=now_str)
        return False

    if raw_value is not None:
        mcp_sql.upsert_raw_field(day, field, {"raw": raw_value}, recheck=False,
                                  attempts=attempts_before, last_attempt=now_str)
        return True

    day_age = (datetime.date.today() - datetime.date.fromisoformat(day)).days
    still_pending = day_age < RAW_RETRY_WINDOW_DAYS
    mcp_sql.upsert_raw_field(day, field, None, recheck=still_pending,
                              attempts=attempts_before, last_attempt=now_str)
    return True


def _sync_raw_fields() -> tuple[int, int]:
    """
    Form A variant, raw-passthrough: field-granular, hash-gated delta —
    structurally distinct from _sync_health_days()/_sync_context_days()
    because a single existence/compare_value check per day is not
    enough here (KONZEPT clarified across several rounds with the maintainer,
    NOTES_v1.7.1.1_session2.md — see "Sync-Reichweite pro Lauf" /
    "mtime-Idee" / "Speicherort des Tages-Hash" sections for the full
    reasoning trail):

      1. list_raw_fields() is read fresh on every call (live field
         registry, never hard-coded — the 13-field count is today's
         state, not a permanent one, per the maintainer's original query about
         garmin_api_capability.py's role here).
      2. get_stats() gives the archive's real date_min/date_max, same
         as every other _sync_*() function — never a hardcoded range.
      3. metadata_map.get_raw_file_hashes() (via mcp_map) is read once
         for the whole range, compared per day against
         mcp_sql.get_raw_day_hash(): unchanged day -> only that day's
         currently-pending fields (mcp_sql.get_pending_raw_fields())
         are re-queried; changed or new day -> every currently
         registered field is (re-)queried, covering both a brand-new
         day and nachtraegliche Datenlieferung to an old, previously
         "resolved" day alike, without a separate manual-reset code
         path.
      3b. Content hash, not mtime — a mirror/restore rewriting the same
          bytes must not look like a change (the maintainer's explicit challenge,
          confirmed against metadata_map.py's own pre-existing mtime
          warning for log filenames).

    Returns (days_touched, fields_failed) — days_touched counts days
    where at least one field was queried (new or hash-changed or had
    pending fields), fields_failed counts individual field-query
    exceptions, same "surface partial failure, never silently absorb
    it" principle as every other _sync_*() function's docstring.
    """
    stats_result = mcp_map.get_archive_metadata("stats")
    date_min = stats_result["data"]["date_min"]
    date_max = stats_result["data"]["date_max"]
    if date_min is None or date_max is None:
        return 0, 0

    fields_result = mcp_map.list_raw_fields(domain="health")
    raw_field_names = fields_result.get("health", [])

    hashes_result = mcp_map.get_raw_file_hashes(date_min, date_max)
    live_hashes = hashes_result["data"] or {}

    days_touched = 0
    fields_failed = 0
    current = datetime.date.fromisoformat(date_min)
    end = datetime.date.fromisoformat(date_max)
    while current <= end:
        day = current.isoformat()
        current += datetime.timedelta(days=1)

        live_hash = live_hashes.get(day)
        if live_hash is None:
            continue  # no raw/ file for this day at all — nothing to sync

        cached_hash = mcp_sql.get_raw_day_hash(day)
        if live_hash == cached_hash:
            fields_to_sync = mcp_sql.get_pending_raw_fields(day)
        else:
            fields_to_sync = set(raw_field_names)

        if not fields_to_sync:
            continue

        day_had_activity = False
        for field in fields_to_sync:
            ok = _sync_one_raw_field(day, field)
            day_had_activity = True
            if not ok:
                fields_failed += 1

        if day_had_activity:
            mcp_sql.upsert_raw_day_hash(day, live_hash)
            days_touched += 1

    return days_touched, fields_failed


SYNC_LOCK_FILE_NAME = "mcp_sync.lock"
SYNC_WAIT_SECONDS = 600   # export, server start and daily run wait; above the longest rebuild measured (433 s)
_LOCK_RETRY_SECONDS = 0.5


class SyncBusy(RuntimeError):
    """Another process is syncing the cache; this call did not touch the cache."""


def _acquire_sync_lock(wait_seconds: float):
    """
    The lock against a sync in another process (module docstring, case 3).
    Returns the lock object, to be used as a context manager; it is not held
    only in the "unavailable" case, where the sync runs anyway. Raises
    SyncBusy when another holder keeps it longer than wait_seconds.
    """
    path = mcp_sql.DB_PATH.parent / SYNC_LOCK_FILE_NAME
    try:
        # The folder has to exist before the lock: mcp_sql creates it only
        # with its first connection, and without it the very first sync
        # would run unprotected.
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass                            # try_lock() then answers "unavailable"

    deadline = time.monotonic() + wait_seconds
    announced = False
    while True:
        lock = garmin_personal_lock.try_lock(path)
        if lock:
            return lock
        if lock.state == "unavailable":
            logger.warning("No sync lock possible at %s — syncing without it", path)
            return lock
        if time.monotonic() >= deadline:
            raise SyncBusy(
                "Another process is syncing the cache (waited %.0f s)" % wait_seconds)
        if not announced:
            logger.info("Another process is syncing the cache — waiting up to %.0f s", wait_seconds)
            announced = True
        time.sleep(_LOCK_RETRY_SECONDS)


def sync_all(is_boot: bool = False, wait_seconds: float = 0.0) -> dict:
    """
    Runs a full sync pass — all three forms, all data sources; every
    caller uses this (see module docstring).
    Guarded by _REFRESH_LOCK against overlapping calls (case 2 in the
    module docstring's concurrency section); a second call arriving
    while one is already running blocks until the first completes
    rather than running concurrently. A sync in ANOTHER process is
    guarded by the lock file (case 3).

    wait_seconds : float
      How long to wait for a sync in another process. 0 (refresh_cache())
      gives up at once; the export, the server start and the daily run wait
      SYNC_WAIT_SECONDS. When the time is up, SyncBusy is raised and the
      cache was not touched.

    is_boot : bool
      True  — HTTP server start, before mcp.run() has bound the port. The
              port-bind guard (case 1) runs, protecting against two
              parallel process starts.
      False — everything else (--stdio start, refresh_cache(), export,
              daily run): no port guard. While the HTTP server runs it
              holds the port itself, so the guard always failed for
              refresh_cache() until this correction (2026-08-28 diagnosis
              session).

    Returns a result dict — used for the boot-log entry as well as the
    refresh_cache() MCP tool's direct answer to the LLM:
        {
            "health_days_updated": int,
            "health_days_failed": int,
            "baselines_updated": int,         # v1.7.5 Block A — pauschal
                                               # recompute count, last
                                               # BASELINE_RECOMPUTE_DAYS days
            "baselines_failed": int,
            "context_days_updated": int,
            "context_days_failed": int,
            "fit_days_updated": int,          # always 0 — FIT stub
            "snapshots_refreshed": list[str], # which Form-B kinds were re-fetched
            "log_files_added": int,           # Form-C file count, all three kinds combined
            "log_files_failed": int,
            "structured_log_entries_updated": int,  # quality_log + source_api_log combined
            "structured_log_entries_failed": int,
            "field_registry_resets": list[str],  # domains reset this run — see
                                                  # _reconcile_field_registry(), empty in
                                                  # the normal case
            "context_resync_applied": list[dict],  # {"date","source"} pairs
                                                  # invalidated this run — see
                                                  # _apply_pending_context_resync(),
                                                  # empty in the normal case
            "summary_schema_reset": bool,     # v1.7.6.6 — True when the health days were
                                               # set to be read again because the summaries
                                               # changed their schema number, see
                                               # _reconcile_summary_schema()
            "diary_enabled": bool,            # v1.7.8.1 — "Diary in MCP" was on at this pass
            "diary_rebuild": bool,            # the whole cache was emptied first and filled again (the
                                               # switch changed, or a cached diary day lost its file);
                                               # may take several minutes — see _diary_begin()
            "diary_days_updated": int,        # diary days put into the cache (new or changed)
            "diary_days_failed": int,
            "diary_days_unreadable": int,     # damaged or newer-version day files, counted not cached
            "diary_error": str | None,        # why the diary step could not run, else None
            "duration_seconds": float,
            "marker": str,                    # shared sync marker, see module docstring
        }

    The *_failed counters (v1.7.1, added after build_dep_map.py flagged
    the per-unit except blocks below as risk="silent" — logged, but the
    caller previously had no way to learn a failure occurred) are not
    just diagnostics: a non-zero count here is the only way the LLM (via
    refresh_cache()) or the boot log can tell "sync ran clean" apart
    from "sync ran but silently dropped some units" — see
    _sync_health_days()'s docstring for the same reasoning per
    sync function.
    """
    with _REFRESH_LOCK:
        marker = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
        handler = _start_update_log(cfg.BASE_DIR, marker)
        start = datetime.datetime.now()

        # Concurrency guard, case 1 (module docstring) — held only for
        # the duration of this sync pass, released before returning so
        # mcp.run() can bind the same port normally afterwards.
        guard_socket = None
        if is_boot:
            guard_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                guard_socket.bind(("127.0.0.1", cfg.MCP_HTTP_PORT))
            except OSError as exc:
                logger.error(
                    "Could not start boot sync — port %d already in use, "
                    "another instance is likely already starting: %s",
                    cfg.MCP_HTTP_PORT, exc)
                if handler is not None:
                    logger.removeHandler(handler)
                    handler.close()
                raise

        sync_lock = None
        try:
            # After the port guard (module docstring, case 3): a second server start is refused at once.
            try:
                sync_lock = _acquire_sync_lock(wait_seconds)
            except SyncBusy as exc:
                logger.warning("%s", exc)
                raise
            mcp_sql.init_db()
            # Diary, step 1 (v1.7.8.1): a rebuild of the whole cache has to come before everything else.
            diary_feed, diary_info = _diary_begin()
            context_resync_applied = _apply_pending_context_resync(cfg.BASE_DIR)
            field_registry_resets = _reconcile_field_registry()
            summary_schema_reset = _reconcile_summary_schema()

            health_days_updated, health_days_failed = _sync_health_days()
            baselines_updated, baselines_failed = _sync_health_baselines()
            context_days_updated, context_days_failed = _sync_context_days()
            raw_days_touched, raw_fields_failed = _sync_raw_fields()
            diary_updated, diary_failed, diary_unreadable = _diary_apply(diary_feed)   # step 2

            structured_entries_updated = 0
            structured_entries_failed = 0
            for kind in ("quality_log", "source_api_log"):
                _updated, _failed = _sync_structured_log(kind)
                structured_entries_updated += _updated
                structured_entries_failed += _failed

            snapshots_refreshed = []
            for kind in _FORM_B_KINDS:
                snapshot_result = mcp_map.get_archive_metadata(kind)
                if snapshot_result["data"] is not None:
                    mcp_sql.upsert_snapshot(
                        kind, snapshot_result["data"],
                        datetime.datetime.now().isoformat())
                    snapshots_refreshed.append(kind)

            log_files_added = 0
            log_files_failed = 0
            for kind in _RECENT_LOG_KINDS:
                _added, _failed = _sync_recent_log_files(kind)
                log_files_added += _added
                log_files_failed += _failed

            duration = (datetime.datetime.now() - start).total_seconds()
            result = {
                "health_days_updated": health_days_updated,
                "health_days_failed": health_days_failed,
                "baselines_updated": baselines_updated,
                "baselines_failed": baselines_failed,
                "context_days_updated": context_days_updated,
                "context_days_failed": context_days_failed,
                "fit_days_updated": 0,
                "raw_days_touched": raw_days_touched,
                "raw_fields_failed": raw_fields_failed,
                "snapshots_refreshed": snapshots_refreshed,
                "log_files_added": log_files_added,
                "log_files_failed": log_files_failed,
                "structured_log_entries_updated": structured_entries_updated,
                "structured_log_entries_failed": structured_entries_failed,
                "field_registry_resets": sorted(k for k, v in field_registry_resets.items() if v),
                "context_resync_applied": context_resync_applied,
                "summary_schema_reset": summary_schema_reset,
                "diary_enabled": diary_info["enabled"],
                "diary_rebuild": diary_info["rebuild"],
                "diary_days_updated": diary_updated,
                "diary_days_failed": diary_failed,
                "diary_days_unreadable": diary_unreadable,
                "diary_error": diary_info["error"],
                "duration_seconds": duration,
                "marker": marker,
            }
            logger.info("Sync complete: %s", result)
            return result
        finally:
            if sync_lock is not None:
                sync_lock.release()
            if guard_socket is not None:
                guard_socket.close()
            if handler is not None:
                logger.removeHandler(handler)
                handler.close()
