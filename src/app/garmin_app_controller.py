#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
garmin_app_controller.py
Garmin Local Archive — Application Controller

Layer 3 — no tkinter, no Qt, no GUI imports of any kind.
Owns application logic: ENV construction and applying it to this
process (apply_env / restore_env), migration checks, archive stats,
connection testing, timer calculations, startup checks.

Callback contract (v1.5.3-ready):
    All communication with the View happens via callbacks passed
    in by the caller. Callbacks receive only Python base types
    (str, bool, dict, list). The controller never calls self.after(),
    messagebox, or any widget method.

    In v1.5.3 the View replaces lambda callbacks with pyqtSignal
    emitters — this module remains unchanged.
"""

import json
import logging
import os
import threading
from datetime import date, timedelta
from pathlib import Path

log = logging.getLogger(__name__)


# Retry window (days) of the garminconnect access, K2.2 (v1.7.9.1). Independently
# duplicated (not imported) from garmin_config.py::INTRADAY_RETRY_WINDOW_DAYS: same
# environment variable, same default, same int() parse — a static value, not logic;
# the timer fast-paths below read quality_log.json directly (documented exception) and
# this module imports garmin/ modules only lazily, never at module level. An equality
# test (test_app_logic.py, with and without the variable set) holds both values together.
INTRADAY_RETRY_WINDOW_DAYS = int(os.environ.get("GARMIN_INTRADAY_RETRY_WINDOW_DAYS", "130"))

# Give-up limit of the catch-up (K2.3, v1.7.9.1): a day Garmin answered "nothing" this
# many times (entry["empty_answers"], counted by the collector) is left out of the
# timers' candidate lists. Independently duplicated (not imported) from
# garmin_config.py::EMPTY_ANSWER_LIMIT — same reason as the window above; an
# equality test (test_app_logic.py) holds both values together.
EMPTY_ANSWER_LIMIT = 2


def _gave_up(entry) -> bool:
    """
    True when the quality-log entry has reached the give-up limit of the catch-up.

    Same rule as garmin_quality.empty_answer_count() / should_catch_up() (a table test
    compares both): the counter counts only as a whole number, not a bool, above 0;
    anything else (no key, None, text, float, negative, an entry that is no dict) reads
    as 0. Given up means counter >= EMPTY_ANSWER_LIMIT. Never raises.
    """
    value = entry.get("empty_answers") if isinstance(entry, dict) else None
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value >= EMPTY_ANSWER_LIMIT
    return False


# ── ENV construction ───────────────────────────────────────────────────────────

def build_env_dict(s: dict, refresh_failed: bool = False) -> dict:
    """
    Build GARMIN_* environment variables as a pure dict.
    No side effects — caller decides how to apply (Popen env= or os.environ).
    """
    base = Path(s["base_dir"])
    env = {}
    env["PYTHONUTF8"]               = "1"
    env["GARMIN_EMAIL"]             = s["email"]
    env["GARMIN_PASSWORD"]          = s["password"]
    env["GARMIN_OUTPUT_DIR"]        = str(base)
    env["GARMIN_EXPORT_FILE"]       = str(base / "garmin_export.xlsx")
    env["GARMIN_TIMESERIES_FILE"]   = str(base / "garmin_timeseries.xlsx")
    env["GARMIN_DASHBOARD_FILE"]    = str(base / "garmin_dashboard.html")
    env["GARMIN_ANALYSIS_HTML"]     = str(base / "garmin_analysis.html")
    env["GARMIN_ANALYSIS_JSON"]     = str(base / "garmin_analysis.json")
    env["GARMIN_SYNC_MODE"]         = s["sync_mode"]
    env["GARMIN_DAYS_BACK"]         = s["sync_days"] or "90"
    env["GARMIN_SYNC_START"]        = s.get("sync_from", "")
    env["GARMIN_SYNC_END"]          = s.get("sync_to", "")
    env["GARMIN_SYNC_FALLBACK"]     = s.get("sync_auto_fallback", "")
    env["GARMIN_REQUEST_DELAY_MIN"] = s["request_delay_min"] or "5.0"
    env["GARMIN_REQUEST_DELAY_MAX"] = s["request_delay_max"] or "20.0"
    env["GARMIN_REFRESH_FAILED"]    = "1" if refresh_failed else "0"

    _today  = date.today()
    _d_from = s.get("date_from", "").strip()
    _d_to   = s.get("date_to",   "").strip()

    if not _d_from or not _d_to:
        _summary_dir = Path(s.get("base_dir", "")) / "garmin_data" / "summary"
        _dates = sorted(
            f.stem.replace("garmin_", "")
            for f in _summary_dir.glob("garmin_???-??-??.json")
        ) if _summary_dir.exists() else []

    env["GARMIN_DATE_FROM"] = _d_from or (
        _dates[0] if _dates else (_today - timedelta(days=90)).isoformat()
    )
    env["GARMIN_DATE_TO"] = _d_to or (
        _dates[-1] if _dates else _today.isoformat()
    )
    env["GARMIN_PROFILE_AGE"]         = s.get("age", "35")
    env["GARMIN_PROFILE_SEX"]         = s.get("sex", "male")
    env["GARMIN_LOG_LEVEL"]           = "DEBUG"
    env["GARMIN_SESSION_LOG_PREFIX"]  = "garmin"
    env["GARMIN_SYNC_DATES"]          = ""
    return env


# ── ENV of this process ────────────────────────────────────────────────────────

class ConfigValueError(Exception):
    """A value of the settings cannot be used; nothing was changed."""


def restore_env(before: dict) -> None:
    """Put environment variables back to an earlier state (None = the variable was not there)."""
    for k, v in before.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def apply_env(env: dict) -> None:
    """Write env to the environment of this process and load garmin_config from it. The module reads the environment only when
    it is loaded, and in a running app that was long ago; a subprocess (T1/T2 sync) does not need this. A value that
    garmin_config cannot use raises ConfigValueError; the environment and garmin_config are then as before. Without that the
    wrong value would stay, and every later reload in the app would fail, also after the user has corrected it."""
    import importlib
    import garmin_config
    before = {k: os.environ.get(k) for k in env}
    os.environ.update(env)
    try:
        importlib.reload(garmin_config)
    except Exception as e:
        restore_env(before)
        importlib.reload(garmin_config)
        raise ConfigValueError(str(e)) from e


# ── ENV snapshot (positive list) ───────────────────────────────────────────────

# The "ENV snapshot" line that the GUI writes to its log after a failed run (garmin_app.py) shows
# only the names listed here. A positive list (v1.7.9.2): a new GARMIN_* variable, for example one
# that carries a key, stays out of the snapshot until someone decides to list it. The set is every
# full "GARMIN_..." string literal in the source under src/ (without tests, docs, coverage_out)
# minus ENV_SNAPSHOT_HIDDEN; a guard test (test_app_logic.py) fails when a literal is in neither set.
ENV_SNAPSHOT_HIDDEN = frozenset({
    "GARMIN_PASSWORD",    # a secret
    "GARMIN_EMAIL",       # personal; was hidden only by the GUI's own redaction, the snapshot gains nothing from it
    "GARMIN_CONTEXT_LAT", # home coordinates, personal data (v1.7.9.2, P1b)
    "GARMIN_CONTEXT_LON", # home coordinates, personal data (v1.7.9.2, P1b)
})

ENV_SNAPSHOT_SHOW = frozenset({
    "GARMIN_ANALYSIS_HTML",
    "GARMIN_ANALYSIS_JSON",
    "GARMIN_BODY_BATTERY_REPAIR",
    "GARMIN_BULK_DRYRUN",
    "GARMIN_BULK_FIELD_BACKFILL",
    "GARMIN_BULK_PHASES",
    "GARMIN_BULK_REBUILD",
    "GARMIN_CAPABILITY_SCAN",
    "GARMIN_CAPABILITY_WINDOW_DAYS",
    "GARMIN_DASHBOARD_FILE",
    "GARMIN_DATE_FROM",
    "GARMIN_DATE_TO",
    "GARMIN_DAYS_BACK",
    "GARMIN_DEVICE_REPAIR",
    "GARMIN_EXPORT_FILE",
    "GARMIN_IMPORT_PATH",
    "GARMIN_INTRADAY_RETRY_WINDOW_DAYS",
    "GARMIN_LOG_LEVEL",
    "GARMIN_MAX_DAYS_PER_SESSION",
    "GARMIN_MCP_BIND_HOST",
    "GARMIN_MCP_DIARY_ENABLED",
    "GARMIN_MCP_DIARY_EXPORT_ENABLED",
    "GARMIN_MCP_EXTRA_ALLOWED_HOSTS",
    "GARMIN_MCP_EXTRA_ALLOWED_HOSTS_ENABLED",
    "GARMIN_MCP_HEADLESS",
    "GARMIN_MCP_HTTP_PORT",
    "GARMIN_MCP_LLM_BACKEND",
    "GARMIN_OUTPUT_DIR",
    "GARMIN_PREDICTION_CATCHUP",
    "GARMIN_PREDICTION_REPAIR",
    "GARMIN_PROFILE_AGE",
    "GARMIN_PROFILE_SEX",
    "GARMIN_REFRESH_FAILED",
    "GARMIN_REQUEST_DELAY_MAX",
    "GARMIN_REQUEST_DELAY_MIN",
    "GARMIN_RESTING_HR_REPAIR",
    "GARMIN_SCHEMA_MIGRATE",
    "GARMIN_SESSION_LOG_PREFIX",
    "GARMIN_SOURCE_BACKFILL",
    "GARMIN_STEPS_BACKFILL",
    "GARMIN_SYNC_DATES",
    "GARMIN_SYNC_END",
    "GARMIN_SYNC_FALLBACK",
    "GARMIN_SYNC_MODE",
    "GARMIN_SYNC_START",
    "GARMIN_TIMESERIES_FILE",
    "GARMIN_TRACK_MIGRATION",
})


def snapshot_env(env: dict) -> dict:
    """
    The part of an environment that the "ENV snapshot" log line may show: only the names in
    ENV_SNAPSHOT_SHOW (and never one in ENV_SNAPSHOT_HIDDEN) that are in env, with their values.
    Every other name is left out. Pure: env is not changed.
    """
    return {k: v for k, v in env.items() if k in ENV_SNAPSHOT_SHOW and k not in ENV_SNAPSHOT_HIDDEN}


# ── Migration ──────────────────────────────────────────────────────────────────

def check_migration_needed(base_dir: Path) -> bool:
    """
    Returns True if the old folder structure (raw/ at base_dir level)
    exists and has not yet been migrated to garmin_data/.
    No side effects.
    """
    old_raw = base_dir / "raw"
    new_dir = base_dir / "garmin_data"
    return old_raw.exists() and not new_dir.exists()


def run_migration(base_dir: Path) -> str:
    """
    Moves raw/, summary/, log/ into garmin_data/.
    Returns "ok" on success, "error" on failure.
    Never raises — caller (View) decides what to do with the result.
    """
    import shutil
    new_dir = base_dir / "garmin_data"
    try:
        new_dir.mkdir(parents=True, exist_ok=True)
        for folder in ("raw", "summary", "log"):
            src = base_dir / folder
            dst = new_dir / folder
            if src.exists():
                shutil.move(str(src), str(dst))
        return "ok"
    except Exception:
        return "error"


# ── Archive stats ──────────────────────────────────────────────────────────────

def get_archive_stats(base_dir: str | Path) -> dict:
    """
    Returns the archive stats dict from garmin_quality.
    Encapsulates path resolution — View does not need to know
    the internal directory structure.
    Returns empty dict on any failure.
    """
    try:
        import garmin_quality as quality
        quality_log = Path(base_dir) / "garmin_data" / "log" / "quality_log.json"
        return quality.get_archive_stats(quality_log)
    except Exception:
        return {}


def get_source_stats(s: dict) -> dict:
    """
    Returns source archive status for the Archive Status block.

    INTENTIONAL DIRECT READ: scans source/ directly.
    Analog to timer_run_repair / timer_run_bulk_recheck — read-only analytical
    fast-path. No mutation, no QUALITY_LOCK required.

    Independent values:
      total   — all garmin_source_*.json files in source/ (no time limit)
      present — source files whose date falls within the retry window
                (INTRADAY_RETRY_WINDOW_DAYS calendar days back from today)
      window  — the retry window itself (INTRADAY_RETRY_WINDOW_DAYS), K2.6
      given_up — quality-log entries the catch-up gave up (counter at the
                limit) whose quality is not "high", all days, not only the
                window (K2.6). Read from quality_log.json on its own, so it
                does not depend on source/ being there.

    Parameters
    ----------
    s : dict — settings dict from _collect_settings()

    Returns
    -------
    dict with keys:
      total    : int — all source files in source/ (0 if source/ absent)
      present  : int — source files within the retry window
      window   : int — the retry window in days
      given_up : int — given-up days (0 when the log is missing or unreadable)
    """
    given_up = _count_given_up(s)
    try:
        from datetime import date, timedelta

        base_dir   = Path(s.get("base_dir", "")).expanduser()
        source_dir = base_dir / "garmin_data" / "source"

        if not source_dir.exists():
            return {"total": 0, "present": 0,
                    "window": INTRADAY_RETRY_WINDOW_DAYS, "given_up": given_up}

        cutoff  = date.today() - timedelta(days=INTRADAY_RETRY_WINDOW_DAYS)
        total   = 0
        present = 0

        for f in source_dir.glob("garmin_source_*.json"):
            total += 1
            stem     = f.stem  # garmin_source_YYYY-MM-DD
            date_str = stem.replace("garmin_source_", "")
            try:
                if date.fromisoformat(date_str) >= cutoff:
                    present += 1
            except ValueError:
                pass

        return {"total": total, "present": present,
                "window": INTRADAY_RETRY_WINDOW_DAYS, "given_up": given_up}

    except Exception:
        return {"total": 0, "present": 0,
                "window": INTRADAY_RETRY_WINDOW_DAYS, "given_up": 0}


def _count_given_up(s: dict) -> int:
    """
    Number of quality-log entries the catch-up gave up (K2.6): counter at the limit
    (_gave_up) and quality not "high" — a day that was filled in the meantime does not
    count. All days of the log, no age window.

    INTENTIONAL DIRECT READ of quality_log.json, same fast-path and same documented
    exception as the timer functions (read-only, no QUALITY_LOCK). Never raises: a
    missing, unreadable or malformed log reads as 0.
    """
    try:
        log_file = Path(s.get("base_dir", "")).expanduser() / "garmin_data" / "log" / "quality_log.json"
        if not log_file.exists():
            return 0
        data = json.loads(log_file.read_text(encoding="utf-8"))
        return sum(1 for e in data.get("days", [])
                   if _gave_up(e) and e.get("quality", e.get("category", "")) != "high")
    except Exception:
        return 0


def rename_unknown_device(s: dict, new_name: str) -> dict:
    """
    Renames all quality_log entries with device_id=None to new_name and
    persists quality_log.json + device_table.json.

    Acquires QUALITY_LOCK for the full load-modify-save cycle — GUI-triggered
    Write delegation for the Device-Rename feature (panel_archive.py).
    Structurally analogous to the read-only timer candidate functions above
    (GUI -> Controller instead of GUI -> garmin_quality direct), but a
    genuine Write through the real garmin_quality API rather than an
    INTENTIONAL DIRECT READ — no filtered-list bypass here, the mutation
    goes through set_unknown_device_name() / save_device_table() as intended.

    Returns {"updated": int} on success (0 if quality_log.json is missing
    or no entry matched), or {"updated": 0, "error": str} on failure.
    Never raises — caller (View) decides what to do with the result.
    """
    try:
        import garmin_quality as quality
        base_dir = Path(s.get("base_dir", "")).expanduser()
        log_path = base_dir / "garmin_data" / "log" / "quality_log.json"
        if not log_path.exists():
            return {"updated": 0}

        with quality.QUALITY_LOCK:
            data    = quality._load_quality_log()
            updated = quality.set_unknown_device_name(data, new_name)
            if updated:
                quality._save_quality_log(data)
                quality.save_device_table(data)

        return {"updated": updated}
    except Exception as e:
        return {"updated": 0, "error": str(e)}


def rename_device(s: dict, device_id: str, new_name: str) -> dict:
    """
    Names one device by its id (v1.7.6.9): sets device_name on all quality_log
    entries whose device_id is `device_id` and persists quality_log.json +
    device_table.json. Only the name changes, no entry is assigned to another
    device. Same lock and write delegation as rename_unknown_device().

    Returns {"updated": int} on success (0 if quality_log.json is missing or no
    entry matched), or {"updated": 0, "error": str} on failure.
    Never raises — caller (View) decides what to do with the result.
    """
    try:
        import garmin_quality as quality
        base_dir = Path(s.get("base_dir", "")).expanduser()
        log_path = base_dir / "garmin_data" / "log" / "quality_log.json"
        if not log_path.exists():
            return {"updated": 0}

        with quality.QUALITY_LOCK:
            data    = quality._load_quality_log()
            updated = quality.set_device_name(data, device_id, new_name)
            if updated:
                quality._save_quality_log(data)
                quality.save_device_table(data)

        return {"updated": updated}
    except Exception as e:
        return {"updated": 0, "error": str(e)}


# ── Connection test ────────────────────────────────────────────────────────────

def check_connection(s: dict, callbacks: dict) -> None:
    """
    Tests Garmin Connect connectivity in a background thread.
    Communicates exclusively via callbacks — no GUI access, no self.after().

    callbacks dict (all optional — controller checks before calling):
        on_log(text: str)                   — status message for the log
        on_token(state: str)                — "ok" / "fail" / "reset" / "pending"
        on_login(state: str)                — "ok" / "fail" / "pending"
        on_api(state: str)                  — "ok" / "fail" / "pending"
        on_data(state: str)                 — "ok" / "fail" / "pending"
        on_success()                        — called when all checks pass
        on_enc_key(mode: str) -> str|None   — prompt for encryption key
        on_token_expired() -> bool          — prompt before SSO after expired token
        on_sso_required() -> bool           — prompt before SSO on first setup
        on_mfa() -> str|None                — prompt for MFA code

    v1.5.3 note: View replaces lambda callbacks with pyqtSignal emitters.
    This function remains unchanged.
    """
    def _cb(name, *args):
        fn = callbacks.get(name)
        if callable(fn):
            return fn(*args)
        return None

    def worker():
        # Apply ENV in thread scope — garmin_config reads from os.environ.
        # Behaviour identical to today; garmin_config is reloaded immediately
        # after to pick up new values.
        os.environ["GARMIN_OUTPUT_DIR"] = s["base_dir"]
        os.environ["GARMIN_EMAIL"]      = s["email"]
        os.environ["GARMIN_PASSWORD"]   = s["password"]
        os.environ["GARMIN_SESSION_LOG_PREFIX"] = "test_connection"

        import importlib
        import garmin_config as cfg
        importlib.reload(cfg)
        import garmin_security

        try:
            from garminconnect import Garmin  # noqa: F401 — import check only
        except ImportError:
            _cb("on_log", "✗ garminconnect not installed.")
            return

        token_file_exists = cfg.GARMIN_TOKEN_FILE.exists()
        enc_key_value, enc_key_error = garmin_security.get_enc_key_status()
        enc_key_present   = enc_key_value is not None

        if not token_file_exists:
            _cb("on_token", "reset")
        elif token_file_exists and not enc_key_present:
            _cb("on_token", "fail")
            if enc_key_error:
                _cb("on_log", f"  ⚠ Encryption key could not be read from WCM: {enc_key_error}")
            else:
                _cb("on_log", "  ⚠ Encryption key missing — re-entry required")
        else:
            _cb("on_token", "pending")

        _cb("on_login", "pending")
        try:
            import garmin_api
            client = garmin_api.login(
                on_key_required  = lambda mode="setup": _cb("on_enc_key", mode),
                on_token_expired = lambda: _cb("on_token_expired"),
                on_mfa_required  = lambda: _cb("on_mfa"),
                on_sso_required  = lambda: _cb("on_sso_required"),
            )
            token_now = (cfg.GARMIN_TOKEN_FILE.exists() and
                         garmin_security.get_enc_key() is not None)
            _cb("on_token", "ok" if token_now else "reset")
            _cb("on_login", "ok")
            _cb("on_log", "  ✓ Login successful")
        except SystemExit:
            _cb("on_login", "fail")
            _cb("on_token", "fail")
            _cb("on_log", "  ✗ Login failed or cancelled")
            return
        except Exception as e:
            _cb("on_login", "fail")
            _cb("on_log", f"  ✗ Login failed: {e}")
            return

        _cb("on_api", "pending")
        try:
            client.get_user_profile()
            _cb("on_api", "ok")
            _cb("on_log", "  ✓ API access OK")
        except Exception as e:
            _cb("on_api", "fail")
            _cb("on_log", f"  ✗ API access failed: {e}")
            return

        _cb("on_data", "pending")
        try:
            yesterday = (date.today() - timedelta(days=1)).isoformat()
            client.get_stats(yesterday)
            _cb("on_data", "ok")
            _cb("on_log", "  ✓ Data access OK")
            _cb("on_success")
        except Exception as e:
            _cb("on_data", "fail")
            _cb("on_log", f"  ✗ Data access failed: {e}")

    threading.Thread(target=worker, daemon=True).start()


# ── Timer calculations ─────────────────────────────────────────────────────────

# Give-up threshold for per-field backfill candidate filters — mirrors
# bulk_recheck's "attempts >= 2 -> recheck=False" pattern. Generic, shared
# across any timer_run_*_backfill that tracks failures via
# quality.record_field_backfill_failure()'s entry["field_backfill_attempts"]
# dict (steps_backfill today; intended for the planned bulk structural
# backfill mode too) — not steps-specific.
FIELD_BACKFILL_ATTEMPT_LIMIT = 2


def quality_log_readable(s: dict) -> bool:
    """False if quality_log.json exists but cannot be read as a log. The timer_run_* functions answer None then, which looks
    like "nothing to do"; the timer asks here before it says that the archive is complete. Read-only, like they are:
    see REFERENCE_GARMIN.md § Documented Exceptions."""
    log_file = Path(s["base_dir"]) / "garmin_data" / "log" / "quality_log.json"
    if not log_file.exists():
        return True
    try:
        days = json.loads(log_file.read_text(encoding="utf-8"))["days"]
    except Exception:
        return False
    return isinstance(days, list) and all(isinstance(e, dict) for e in days)


def timer_run_repair(s: dict) -> list | None:
    """Returns list of date objects with quality='failed'. None if empty."""
    try:
        # INTENTIONAL DIRECT READ — read-only analytical fast-path.
        # No mutation, no ownership transfer, no QUALITY_LOCK required.
        # os.replace() atomicity guarantees reader sees either the old or the
        # new complete file — never a partial write.
        # garmin_quality provides no filtered-list API for these queries;
        # adding one would inflate the module into a query gateway.
        # Documented exception: see REFERENCE_GARMIN.md § Documented Exceptions.
        failed_file = Path(s["base_dir"]) / "garmin_data" / "log" / "quality_log.json"
        if not failed_file.exists():
            return None
        data    = json.loads(failed_file.read_text(encoding="utf-8"))
        entries = data.get("days", [])
        days = []
        for e in entries:
            q = e.get("quality", e.get("category", ""))
            # a day given up by the catch-up (K2.3) is no repair candidate any more
            if q == "failed" and e.get("recheck", True) and not _gave_up(e):
                try:
                    days.append(date.fromisoformat(e["date"]))
                except (ValueError, KeyError):
                    pass
        return days if days else None
    except Exception:
        return None


def timer_run_bulk_recheck(s: dict) -> list | None:
    """Returns bulk-source days within the retry window, oldest first. None if empty."""
    try:
        # INTENTIONAL DIRECT READ — read-only analytical fast-path.
        # No mutation, no ownership transfer, no QUALITY_LOCK required.
        # os.replace() atomicity guarantees reader sees either the old or the
        # new complete file — never a partial write.
        # garmin_quality provides no filtered-list API for these queries;
        # adding one would inflate the module into a query gateway.
        # Documented exception: see REFERENCE_GARMIN.md § Documented Exceptions.
        log_file = Path(s["base_dir"]) / "garmin_data" / "log" / "quality_log.json"
        if not log_file.exists():
            return None
        data   = json.loads(log_file.read_text(encoding="utf-8"))
        cutoff = date.today() - timedelta(days=INTRADAY_RETRY_WINDOW_DAYS)
        days = []
        for e in data.get("days", []):
            # a day given up by the catch-up (K2.3) is no recheck candidate any more
            if e.get("source") == "bulk" and e.get("recheck", False) and not _gave_up(e):
                try:
                    d = date.fromisoformat(e["date"])
                    if d >= cutoff:
                        days.append(d)
                except (ValueError, KeyError):
                    pass
        days.sort()
        return days if days else None
    except Exception:
        return None


def timer_run_quality(s: dict) -> list | None:
    """Returns standard-quality days with recheck=True (non-bulk, within the retry window). None if empty.

    v1.5.7: 'low' label removed. standard + recheck=True is the equivalent:
    Garmin delivered no intraday on first fetch — retry window still open.
    bulk-sourced days are handled by timer_run_bulk_recheck (separate channel).
    """
    try:
        # INTENTIONAL DIRECT READ — read-only analytical fast-path.
        # No mutation, no ownership transfer, no QUALITY_LOCK required.
        # os.replace() atomicity guarantees reader sees either the old or the
        # new complete file — never a partial write.
        # garmin_quality provides no filtered-list API for these queries;
        # adding one would inflate the module into a query gateway.
        # Documented exception: see REFERENCE_GARMIN.md § Documented Exceptions.
        failed_file = Path(s["base_dir"]) / "garmin_data" / "log" / "quality_log.json"
        if not failed_file.exists():
            return None
        data    = json.loads(failed_file.read_text(encoding="utf-8"))
        entries = data.get("days", [])
        cutoff  = date.today() - timedelta(days=INTRADAY_RETRY_WINDOW_DAYS)
        days = []
        for e in entries:
            q = e.get("quality", e.get("category", ""))
            if (q == "standard"
                    and e.get("recheck", False)
                    and e.get("source", "") != "bulk"
                    and not _gave_up(e)):      # given up by the catch-up (K2.3)
                try:
                    d = date.fromisoformat(e["date"])
                    if d >= cutoff:
                        days.append(d)
                except (ValueError, KeyError):
                    pass
        days.sort()
        return days if days else None
    except Exception:
        return None


def timer_run_source_backfill(s: dict) -> list | None:
    """Returns API days within the retry window that have no source/ file. None if empty.

    Called by the Background Timer source_backfill mode. Returns up to 30
    candidates, oldest first — the timer picks min_days..max_days from this list
    per cycle via random.sample (same as fill mode).

    INTENTIONAL DIRECT READ — read-only analytical fast-path.
    No mutation, no ownership transfer, no QUALITY_LOCK required.
    os.replace() atomicity guarantees reader sees either the old or the
    new complete file — never a partial write.
    garmin_quality provides no filtered-list API for these queries;
    adding one would inflate the module into a query gateway.
    Documented exception: see REFERENCE_GARMIN.md § Documented Exceptions.
    """
    try:
        log_file = Path(s["base_dir"]) / "garmin_data" / "log" / "quality_log.json"
        if not log_file.exists():
            return None
        source_dir = Path(s["base_dir"]) / "garmin_data" / "source"
        data   = json.loads(log_file.read_text(encoding="utf-8"))
        cutoff = date.today() - timedelta(days=INTRADAY_RETRY_WINDOW_DAYS)
        days = []
        for e in data.get("days", []):
            if e.get("source") != "api":
                continue
            date_str = e.get("date")
            if not date_str:
                continue
            try:
                d = date.fromisoformat(date_str)
            except ValueError:
                continue
            if d < cutoff:
                continue
            src_file = source_dir / f"garmin_source_{date_str}.json"
            if not src_file.exists():
                days.append(d)
        days.sort()
        return days if days else None
    except Exception:
        return None


def timer_run_steps_backfill(s: dict) -> list | None:
    """Returns high-quality API days missing the 'steps' field. None if empty.

    Called by the Background Timer steps_backfill mode — lowest priority,
    runs after Bulk Recheck, Repair, Quality, Fill, and Source Backfill are
    all exhausted. Returns candidates oldest first; the timer picks
    min_days..max_days per cycle via days[:n_days] (same as source_backfill).

    No age cutoff (removed — the previous 140-day "~135-day empirically
    measured Garmin intraday degradation cutoff" assumption was disproven
    for this specific field: a live re-fetch of a 2.7-year-old bulk day
    recovered a full steps array; see
    changelog/anchor_delivery_bulk-api-backfill-diagnose.md). Instead,
    self-termination for a permanently-failing day is handled by
    FIELD_BACKFILL_ATTEMPT_LIMIT: once entry["field_backfill_attempts"]
    ["steps"] (incremented by quality.record_field_backfill_failure() on
    each failed _run_steps_backfill() attempt) reaches the limit, the day
    is excluded regardless of age.

    Self-terminating on success by construction: once a day is backfilled,
    fields["steps"] becomes "high" and it naturally drops out of this
    filter on the next scan — no separate completion marker is needed.
    A day can have fields["steps"] == "medium" (daily total present,
    intraday absent — see assess_quality_fields()) without ever having
    been backfilled; checking for "high" specifically (not mere key
    presence) is what keeps those days eligible.

    INTENTIONAL DIRECT READ — read-only analytical fast-path.
    No mutation, no ownership transfer, no QUALITY_LOCK required.
    os.replace() atomicity guarantees reader sees either the old or the
    new complete file — never a partial write.
    garmin_quality provides no filtered-list API for these queries;
    adding one would inflate the module into a query gateway.
    Documented exception: see REFERENCE_GARMIN.md § Documented Exceptions.
    """
    try:
        log_file = Path(s["base_dir"]) / "garmin_data" / "log" / "quality_log.json"
        if not log_file.exists():
            return None
        data = json.loads(log_file.read_text(encoding="utf-8"))
        days = []
        for e in data.get("days", []):
            if e.get("quality") != "high":
                continue
            if e.get("source") != "api":
                continue
            fields = e.get("fields") or {}
            if fields.get("steps") == "high":
                continue
            attempts = (e.get("field_backfill_attempts") or {}).get("steps", 0)
            if attempts >= FIELD_BACKFILL_ATTEMPT_LIMIT:
                continue
            date_str = e.get("date")
            if not date_str:
                continue
            try:
                d = date.fromisoformat(date_str)
            except ValueError:
                continue
            days.append(d)
        days.sort()
        return days if days else None
    except Exception:
        return None


# Structural fields garmin_import.load_bulk() never extracts from a Garmin
# bulk export, regardless of the day's age — see
# changelog/anchor_delivery_bulk-api-backfill-diagnose.md. Independently
# duplicated (not imported) in garmin_collector.py::BULK_GAP_FIELDS — a
# static field-name list, not logic; app/ intentionally does not import
# garmin/ modules (Layer 3 boundary, see this module's own docstring).
BULK_GAP_FIELDS = (
    "hrv", "spo2", "body_battery", "respiration",
    "training_status", "race_predictions", "max_metrics",
)


def timer_run_bulk_field_backfill(s: dict) -> list | None:
    """Returns source="bulk" days missing at least one structural gap
    field. None if empty.

    Called by the Background Timer bulk_field_backfill mode — lowest
    priority, runs after Bulk Recheck, Repair, Quality, Fill, Source
    Backfill, and Steps Backfill are all exhausted. Returns candidates
    oldest first; the timer picks min_days..max_days per cycle via
    days[:n_days] (same as source_backfill/steps_backfill).

    Targets a different gap than timer_run_bulk_recheck(): that function
    addresses the retry window for intraday upgrades
    (INTRADAY_RETRY_WINDOW_DAYS). This function
    addresses a structural gap in garmin_import.load_bulk() itself — it
    never extracts hrv, spo2, body_battery, respiration, training_status,
    race_predictions, or max_metrics from a bulk export, regardless of the
    day's age. No age cutoff, no dependency on the day's `recheck` flag.

    Self-terminating per field, not per day: a day stays a candidate as
    long as at least one BULK_GAP_FIELDS entry is both != "high" and has
    not yet reached FIELD_BACKFILL_ATTEMPT_LIMIT failed attempts
    (field_backfill_attempts, tracked by quality.record_field_backfill_failures()
    — the batched sibling of the record_field_backfill_failure() mechanism
    timer_run_steps_backfill() uses; same underlying field, one call per
    day here instead of one per field). A field Garmin genuinely never
    returns for this device/period (e.g. no SpO2 sensor) gives up on its
    own without blocking the other six fields, or the day as a whole.

    INTENTIONAL DIRECT READ — read-only analytical fast-path.
    No mutation, no ownership transfer, no QUALITY_LOCK required.
    os.replace() atomicity guarantees reader sees either the old or the
    new complete file — never a partial write.
    garmin_quality provides no filtered-list API for these queries;
    adding one would inflate the module into a query gateway.
    Documented exception: see REFERENCE_GARMIN.md § Documented Exceptions.
    """
    try:
        log_file = Path(s["base_dir"]) / "garmin_data" / "log" / "quality_log.json"
        if not log_file.exists():
            return None
        data = json.loads(log_file.read_text(encoding="utf-8"))
        days = []
        for e in data.get("days", []):
            if e.get("source") != "bulk":
                continue
            fields   = e.get("fields") or {}
            attempts = e.get("field_backfill_attempts") or {}
            needs_backfill = any(
                fields.get(f) != "high"
                and attempts.get(f, 0) < FIELD_BACKFILL_ATTEMPT_LIMIT
                for f in BULK_GAP_FIELDS
            )
            if not needs_backfill:
                continue
            date_str = e.get("date")
            if not date_str:
                continue
            try:
                d = date.fromisoformat(date_str)
            except ValueError:
                continue
            days.append(d)
        days.sort()
        return days if days else None
    except Exception:
        return None


def timer_run_fill(s: dict) -> list | None:
    """Returns dates completely absent from raw/ between earliest known and yesterday."""
    try:
        raw_dir = Path(s["base_dir"]) / "garmin_data" / "raw"
        existing = set()
        if raw_dir.exists():
            for f in raw_dir.glob("garmin_raw_*.json"):
                try:
                    existing.add(date.fromisoformat(f.stem.replace("garmin_raw_", "")))
                except ValueError:
                    pass
        failed_file = Path(s["base_dir"]) / "garmin_data" / "log" / "quality_log.json"
        failed_dates = set()
        if failed_file.exists():
            try:
                data = json.loads(failed_file.read_text(encoding="utf-8"))
                for e in data.get("days", []):
                    try:
                        failed_dates.add(date.fromisoformat(e["date"]))
                    except (ValueError, KeyError):
                        pass
            except Exception:
                pass
        all_known = existing | failed_dates
        if not all_known:
            return None
        yesterday = date.today() - timedelta(days=1)
        earliest  = min(all_known)
        missing = []
        current = earliest
        while current <= yesterday:
            if current not in existing and current not in failed_dates:
                missing.append(current)
            current += timedelta(days=1)
        return missing if missing else None
    except Exception:
        return None


# ── Startup checks ─────────────────────────────────────────────────────────────

def check_integrity(s: dict) -> dict:
    """
    Runs garmin_backup.check_raw_integrity().
    Returns result dict with 'missing_days', 'no_backup', 'total_checked',
    and 'error' keys. Returns empty lists and an 'error' reason on failure
    (either from this wrapper or passed through from check_raw_integrity()).

    Sets GARMIN_OUTPUT_DIR from s["base_dir"] and reloads garmin_config
    before the check — garmin_backup uses cfg.RAW_DIR / cfg.RAW_BACKUP_DIR
    which are derived from GARMIN_OUTPUT_DIR at import time.
    Without this, the check runs against the default path (~/local_archive)
    instead of the user-configured data directory.
    """
    try:
        import importlib
        import os
        import garmin_config as cfg
        os.environ["GARMIN_OUTPUT_DIR"] = s["base_dir"]
        importlib.reload(cfg)
        import garmin_backup as _backup
        return _backup.check_raw_integrity()
    except Exception as e:
        reason = f"check_integrity: setup or check failed: {e}"
        log.warning(f"  {reason}")
        return {"missing_days": [], "no_backup": [], "total_checked": 0, "error": reason}
