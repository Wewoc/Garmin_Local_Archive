#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
daily_update.py
Garmin Local Archive — Automated Daily Sync

Thin entry point for headless daily operation via Windows Task Scheduler.
No GUI, no manual interaction. After initial setup in the desktop app,
this script becomes the only daily touchpoint with the system.

Workflow:
  1. Preconditions  — settings present, no migration required
  2. Version check  — GitHub API, non-blocking
  3. Gap detection  — quality_log.json → last known date → date range
  4. Garmin sync    — garmin_collector.main(), with the days, pauses and account of the
                      settings (garmin_config is reloaded first); at least the whole gap
                      is fetched, an empty field means the default
  5. Context sync   — context_collector.run()
  6. Dashboards     — dash_runner.build() for all specialists (if no API errors);
                      range from settings date_from/date_to, empty = last 30 days
  6.2. Cache Sync   — mcp_update.sync_all(), only if the MCP cache already exists (also after
       API errors; waits for a sync of another process; never affects the exit code)
  6.5. Export Data  — export_runner.build() for the saved selection, if any
       (v1.7.4, "export_auto_run" setting — opt-in, set via the GUI's
       Export Data popup "Save & Add to Daily Sync" button; never
       affects the exit code, unlike Dashboards)
  7. Exit

Exit codes (Task Scheduler):
  0 = success (also returned after a successful unattended auto-update
      hand-off, v1.7.2.4 — see below; the update itself is applied by
      updater_helper.ps1 after this process exits, not by this code)
  1 = migration required (folder structure or schema) — open the app
  2 = settings missing — open the app
  3 = API error (Garmin and/or Context), or a setting that cannot be used (days, pauses:
      nothing is fetched) — check log/daily/
      (variant B, v1.7.9.7: also a failed Personal run, and a build_variant.py that is missing, damaged or holds an unknown variant)
  4 = dashboard error — check log/daily/
  5 = update available — open GitHub (T1, or T2/T3 with the
      "daily_update_auto_update" setting off; also returned if T2/T3
      auto-apply itself failed — see log for the reason)

Console behaviour:
  - All OK           → window closes automatically (sys.exit(0))
  - Error / Update   → window stays open, press Enter to close

Variant B (v1.7.9.7, P6e-3b, the official Personal API): the same script, the same steps 1 to 7, but without what only
variant A has. No e-mail and no password (step 1 asks instead whether the app ever saved its settings), no hints 4b to 4f,
no gap detection and no hard stop (the Personal run chooses its days itself), no schema migration (a schema that is
outdated stops the run with exit code 1 and one more line). Version check and auto-update run in both variants since
v1.7.9.8; each variant takes only its own release files (build_variant.asset_suffix()).
Step 8 reloads garmin_config like variant A does, so that the values of step 7 reach the run, and calls
garmin_personal_entry.main() in this process; its two flags decide: had_errors is a failed step (exit code 3), had_incomplete
one warning line. A build_variant.py that cannot be read or holds an unknown variant stops the run before anything else (exit code 3).

Unattended self-update (v1.7.2.4 T3, v1.7.2.4-Nacherweiterung auch T2,
opt-in via the "daily_update_auto_update" setting): reuses the same
mechanism as the GUI's own "Update" button
(garmin_app_base.py::_start_update) — download+verify+extract here,
then hand off to the detached updater_helper.ps1 for the actual file
swap, since this process can't overwrite its own running files. One
difference from the GUI path: no -RestartGui is passed (nobody's
watching an unattended run), and if the GUI happens to be open, it's
force-closed via taskkill rather than waited on — nothing would ever
close it on its own here. T2 detection can't rely on sys.frozen (this
script never runs frozen under T2 — Starte_Daily_Sync.bat calls the
plain interpreter) — see frozen_paths.is_t2_standard().

Build targets:
  T1 — python daily_update.py
  T2 — daily_update.bat (calls python daily_update.py)
  T3 — daily_update.exe (standalone, no Python required)

All project module imports are lazy (after os.environ is set) because
garmin_config reads os.environ at import time — any earlier import would
silently use default paths instead of the user's settings.
"""

import logging
import json
import os
import subprocess
import sys
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

# Root ins sys.path — vor allen Projekt-Imports (version.py liegt in Root)
_here = Path(__file__).resolve().parent          # scheduler/
_repo_root = _here.parent                        # Root/
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))
# T2 (ZIP): version.py liegt in scripts/, nicht in Root
_scripts_early = _repo_root / "scripts"
if _scripts_early.exists() and str(_scripts_early) not in sys.path:
    sys.path.insert(0, str(_scripts_early))

# ══════════════════════════════════════════════════════════════════════════════
#  Constants
# ══════════════════════════════════════════════════════════════════════════════

from version import APP_VERSION, is_newer  # v1.6.0.4.4.1
import process_status
import frozen_paths
import updater

KEYRING_SERVICE = "GarminLocalArchive"
KEYRING_USER    = "garmin_password"

GAP_HARD_STOP_DAYS = 7    # gaps larger than this trigger a hard stop
LOG_DAILY_MAX      = 30   # rolling log file limit

# ══════════════════════════════════════════════════════════════════════════════
#  Logging setup — console + daily log file (added after settings are loaded)
# ══════════════════════════════════════════════════════════════════════════════

logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s %(levelname)s %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)

_daily_fh: logging.FileHandler | None = None


def _start_daily_log(base_dir: Path) -> None:
    """Open a rolling log file in BASE_DIR/log/daily/.

    Does NOT register RedactFilter here — garmin_redact imports garmin_config
    at module level, which reads os.environ at import time. GARMIN_OUTPUT_DIR
    is not yet set when this function is called (Step 1), so garmin_config
    would cache the wrong BASE_DIR and corrupt _detect_gap() (Step 6).
    Call _attach_redact_filter() after Step 3 (GARMIN_OUTPUT_DIR is set).
    """
    global _daily_fh
    log_dir = base_dir / "garmin_data" / "log" / "daily"
    log_dir.mkdir(parents=True, exist_ok=True)

    ts       = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    log_path = log_dir / f"daily_{ts}.log"

    _daily_fh = logging.FileHandler(log_path, encoding="utf-8")
    _daily_fh.setLevel(logging.DEBUG)
    _daily_fh.setFormatter(logging.Formatter(
        "%(asctime)s %(levelname)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    ))
    logging.getLogger().addHandler(_daily_fh)

    # Rolling: keep only LOG_DAILY_MAX files
    try:
        logs = sorted(log_dir.glob("daily_*.log"), key=lambda f: f.stat().st_mtime)
        for old in logs[:-LOG_DAILY_MAX]:
            old.unlink(missing_ok=True)
    except Exception as e:
        log.warning(f"  Could not rotate daily logs: {e}")


def _attach_redact_filter() -> None:
    """Register RedactFilter on the daily FileHandler.

    Must be called after GARMIN_OUTPUT_DIR is set in os.environ (Step 3)
    so that the garmin_redact → garmin_config import chain resolves the
    correct BASE_DIR. Safe to call even if _start_daily_log() was not
    called (no-op when _daily_fh is None).
    """
    if _daily_fh is None:
        return
    # Lazy import after ENVs are set — garmin_redact imports garmin_config
    # which reads os.environ at import time.
    import garmin_redact as _redact
    _daily_fh.addFilter(_redact.RedactFilter())


def _close_daily_log() -> None:
    global _daily_fh
    if _daily_fh:
        logging.getLogger().removeHandler(_daily_fh)
        _daily_fh.close()
        _daily_fh = None


# ══════════════════════════════════════════════════════════════════════════════
#  Settings + credentials
# ══════════════════════════════════════════════════════════════════════════════

def _load_settings() -> dict | None:
    """Load settings via garmin_app_settings — single source of truth.
    Same merged dict (settings + DEFAULT_SETTINGS fallback) as the GUI
    gets — no scheduler-specific filtering. A field the scheduler doesn't
    read is simply ignored by the code that doesn't reference it; this
    avoids the previous _DAILY_SETTINGS_KEYS allow-list, which silently
    dropped any new settings key not manually added there (e.g.
    export_auto_run — see Baustein 26).
    Lazy import: garmin_app_settings lives in app/, sys.path built in _setup_paths().
    Returns None if settings file is missing or unreadable."""
    try:
        import garmin_app_settings as _s
        return _s.load_settings()
    except Exception as e:
        log.error(f"  Could not read settings: {e}")
        return None


def _load_password() -> str:
    try:
        import keyring
        return keyring.get_password(KEYRING_SERVICE, KEYRING_USER) or ""
    except Exception:
        return ""


def _is_personal() -> bool:
    """True in variant B (the official Personal API), False in variant A. An unknown variant raises ValueError and the
    caller stops: a tree whose variant is unknown must not run as A. Lazy import: garmin/ is put on sys.path by
    _setup_paths()."""
    import build_variant
    return build_variant.is_personal_variant()


def _settings_saved() -> bool:
    """Variant B: did the app ever save its settings? load_settings() hides a missing or damaged file behind the defaults
    (e-mail "" and the base_dir ~/local_archive), and in B there is no e-mail left to tell the two apart. True only if the
    settings file exists and holds a JSON object with a base_dir that is a non-empty text; every failure is False."""
    try:
        import garmin_app_settings as _s
        data = json.loads(Path(_s.SETTINGS_FILE).read_text(encoding="utf-8"))
        base = data.get("base_dir") if isinstance(data, dict) else None
        return isinstance(base, str) and bool(base.strip())
    except Exception:
        return False


# ══════════════════════════════════════════════════════════════════════════════
#  Precondition checks
# ══════════════════════════════════════════════════════════════════════════════

def _check_folder_migration(base_dir: Path) -> bool:
    """Returns True if old folder structure detected (migration required)."""
    old_raw  = base_dir / "raw"
    new_dir  = base_dir / "garmin_data"
    return old_raw.exists() and not new_dir.exists()


def _count_outdated_summaries(base_dir: Path, first_only: bool = False) -> int:
    """Number of summary files with an outdated schema_version (v1.7.6.4: the count
    is for the log after the unattended migration). first_only stops at the first."""
    # Lazy import — garmin_config reads ENVs at import time
    try:
        import garmin_normalizer as normalizer
        current = normalizer.CURRENT_SCHEMA_VERSION
    except Exception:
        return 0

    summary_dir = base_dir / "garmin_data" / "summary"
    if not summary_dir.exists():
        return 0

    count = 0
    for f in summary_dir.glob("garmin_????-??-??.json"):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            if data.get("schema_version", 0) < current:
                count += 1
                if first_only:
                    break
        except Exception:
            continue
    return count


def _check_schema_migration(base_dir: Path) -> bool:
    """Returns True if any summary file has an outdated schema_version."""
    return _count_outdated_summaries(base_dir, first_only=True) > 0


def _make_migration_snapshot() -> bool:
    """v1.7.6.4 — safety copy before the unattended schema migration.

    Same copy as the migration of the mixed archive makes (raw/, summary/, quality log, checked
    after writing). Returns True only if a checked copy exists; the log names it and the way
    back. Anything else — not ok, no file, an exception — is False and the caller writes nothing."""
    log.info("  Schema migration: making a safety copy first (this can take a minute) ...")
    try:
        import garmin_migration_snapshot as _snap
        res = _snap.create_snapshot()
    except Exception as e:
        log.error(f"  Safety copy failed: {type(e).__name__}: {e}")
        return False
    if not res.get("ok") or res.get("path") is None:
        log.error(f"  Safety copy failed: {res.get('reason') or 'no copy was made'}")
        return False
    name = Path(res["path"]).name
    log.info(f"  Safety copy: {name} — {res['raw']} raw, {res['summary']} summary file(s), "
             f"{res['bytes'] // 1048576} MB")
    log.info(f"  Way back (close the app first): python support-tools/archive-maintenance/"
             f"restore_migration_snapshot.py {name}")
    return True


def _check_resting_hr_repair(base_dir: Path) -> int:
    """RESTING-HR-REPAIR v1.7.5.7 — removable.

    Counts imported days that still carry the wrong resting heart rate and
    warns once. Unlike the schema migration this never stops the run — the
    sync is not blocked by it; the correction is started from the app
    (Sync Garmin asks). Returns the number of days; 0 on any error."""
    try:
        import garmin_repair_resting_hr as _rr
        garmin_dir = base_dir / "garmin_data"
        found = _rr.find_candidates(raw_dir=garmin_dir / "raw",
                                    source_dir=garmin_dir / "source")
    except Exception:
        return 0
    count = len(found["repairable"])
    if count:
        log.warning(f"  {count} imported day(s) have a wrong resting heart rate.")
        log.warning("  Open the app and run Sync Garmin once to correct them.")
    return count


def _check_track_migration(base_dir: Path) -> int:
    """TRACK-MIGRATION v1.7.6.3 — removable.

    Counts days of the old mixed archive (export data imported into raw/) that the migration can
    take and warns once. Like the resting-HR hint this never stops the run; the migration is started
    from the app (Sync Garmin asks). Days that wait for the export import are not counted.
    Returns the number of days; 0 on any error."""
    try:
        import garmin_track_migration as _tm
        garmin_dir = base_dir / "garmin_data"
        found = _tm.pending(_tm.scan_archive(raw_dir=garmin_dir / "raw", source_dir=garmin_dir / "source",
                                             agg_dir=garmin_dir / "bulk" / "aggregates"))
    except Exception:
        return 0
    count = len(found["ready"])
    if count:
        log.warning(f"  {count} day(s) of the archive are still in the mixed form of the old export import.")
        log.warning("  Open the app and run Sync Garmin once to migrate them (a safety copy is made first).")
    return count


def _check_device_repair(base_dir: Path) -> int:
    """DEVICE-REPAIR v1.7.6.9 — removable.

    Counts days without a device in the quality log whose device can be read from the kept export
    files and warns once. Like the resting-HR hint this never stops the run; the assignment is started
    from the app (Sync Garmin asks). Days with two devices or without a usable original are not
    counted. Returns the number of days; 0 on any error."""
    try:
        import garmin_repair_devices as _rd
        garmin_dir = base_dir / "garmin_data"
        found = _rd.find_candidates(quality_log_file=garmin_dir / "log" / "quality_log.json",
                                    bulk_raw_dir=garmin_dir / "bulk" / "raw",
                                    bulk_source_dir=garmin_dir / "bulk" / "source")
    except Exception:
        return 0
    count = len(found["one"])
    if count:
        log.warning(f"  {count} day(s) have no device in the quality log, but the kept export files name one.")
        log.warning("  Open the app and run Sync Garmin once to assign them (a safety copy is made first).")
    return count


def _check_prediction_repair(base_dir: Path) -> int:
    """PREDICTION-REPAIR v1.7.6.10 — removable.

    Counts days whose race prediction is filed under the wrong day and can be corrected (a prediction of
    their own date is placed on them, or a copy of another day's is removed) and warns once. Like the
    resting-HR hint this never stops the run; the correction is started from the app (Sync Garmin asks).
    Days that cannot be settled yet are not counted. Returns the number of days; 0 on any error."""
    try:
        import garmin_repair_predictions as _rp
        found = _rp.find_candidates(raw_dir=base_dir / "garmin_data" / "raw")
    except Exception:
        return 0
    count = len(found["set"]) + len(found["remove"])
    if count:
        log.warning(f"  {count} day(s) carry a race prediction that belongs to another day.")
        log.warning("  Open the app and run Sync Garmin once to correct them (a safety copy is made first).")
    return count


def _check_body_battery_repair(base_dir: Path) -> int:
    """BODY-BATTERY-REPAIR v1.7.9.7 — removable.

    Counts days whose summary lacks the Body Battery day values although the raw day holds them and warns
    once. Like the other repair hints this never stops the run; the days are filled from the app (Sync Garmin
    asks). Returns the number of days; 0 on any error."""
    try:
        import garmin_repair_body_battery as _bb
        garmin_dir = base_dir / "garmin_data"
        found = _bb.find_candidates(raw_dir=garmin_dir / "raw", summary_dir=garmin_dir / "summary")
    except Exception:
        return 0
    count = len(found["repairable"])
    if count:
        log.warning(f"  {count} day(s) lack the Body Battery day values although the raw data hold them.")
        log.warning("  Open the app and run Sync Garmin once to fill them (a safety copy is made first).")
    return count


def _check_prediction_catchup(base_dir: Path) -> int:
    """PREDICTION-CATCHUP v1.7.6.11.2 — removable.

    Counts days that hold no race prediction of their own date and that Garmin can still be asked for (not asked
    before) and warns once. Like the prediction repair hint this never stops the run; the catch-up needs the login
    and is started from the app (Sync Garmin asks). Returns the number of days; 0 on any error."""
    try:
        import garmin_catchup_predictions as _cp
        garmin_dir = base_dir / "garmin_data"
        found = _cp.find_candidates(raw_dir=garmin_dir / "raw",
                                    quality_log_file=garmin_dir / "log" / "quality_log.json")
    except Exception:
        return 0
    count = len(found["missing"])
    if count:
        log.warning(f"  Up to {count} day(s) hold no race prediction of their own date; Garmin can be asked for them.")
        log.warning("  Open the app and run Sync Garmin once to do so (a safety copy is made first).")
    return count


# ══════════════════════════════════════════════════════════════════════════════
#  Version check
# ══════════════════════════════════════════════════════════════════════════════

def _check_version() -> tuple[str | None, dict | None]:
    """Check GitHub for a newer release. Returns (latest tag, release
    JSON) if newer, else (None, None). The release JSON is new in
    v1.7.2.4 — needed by _apply_update_unattended() to resolve the T3
    ZIP/checksum asset URLs; callers that only care about the tag can
    ignore the second value."""
    url = "https://api.github.com/repos/Wewoc/Garmin_Local_Archive/releases/latest"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "GarminLocalArchive"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode())
        latest = data.get("tag_name", "").strip()
        if latest and is_newer(latest, APP_VERSION):
            return latest, data
    except Exception:
        pass
    return None, None


def _resolve_mcp_restart_cmd(exe_dir: Path) -> str | None:
    """Same T2-vs-T3.3 sibling-file check as
    panel_mcp._resolve_mcp_server_launch_command() — not reused directly
    (v1.7.2.4-Nacherweiterung, Baustein 31) because that function's
    "not frozen" branch resolves relative to panel_mcp.py's own
    location and would additionally pull in a PyQt6 import chain into
    this headless script for the T2 case (daily_update.py itself never
    runs frozen under T2). exe_dir is already correctly resolved by the
    caller for both T2 and T3.2, so a plain sibling-file check here is
    both simpler and correct for both."""
    exe_path = exe_dir / "mcp_server.exe"
    if exe_path.exists():
        return str(exe_path)
    bat_path = exe_dir / "Starte_MCP_Server.bat"
    if bat_path.exists():
        return str(bat_path)
    return None


def _apply_update_unattended(release_json: dict, is_t3: bool) -> None:
    """Unattended auto-apply path (v1.7.2.4 T3, v1.7.2.4-Nacherweiterung
    auch T2) — same mechanism as garmin_app_base.py's _start_update(),
    one difference at the end (Baustein 4/9/15): no -RestartGui, since
    nobody is sitting at this machine to hand the window back to. If the
    GUI happens to be open, it gets force-closed via taskkill (the maintainer's
    decision, Baustein 3/4: "wenn es geht das GUI schließen") rather
    than waited on — nothing would ever close it on its own during an
    unattended run. Raises RuntimeError on any failure (no ZIP asset,
    download/checksum/zip error) — caller decides how to log/report,
    nothing on disk outside _update_pending/ is touched before this
    returns successfully.

    is_t3 comes from the caller (main() already had to know it for the
    gate check) rather than being re-derived here — daily_update.py's
    own process is never frozen under T2, so is_t3_standalone() alone
    can't tell T2 apart from T1 from inside this function; the caller
    already did that work with is_t2_standard(__file__)."""
    import build_variant   # lazy, like in _is_personal(): garmin/ is on sys.path by now
    names = updater.release_names(build_variant.asset_suffix())
    target = "t3" if is_t3 else "t2"

    zip_url = updater.resolve_release_asset(release_json, names[f"{target}_zip"])
    checksum_url = updater.resolve_release_asset(
        release_json, names[f"{target}_checksum"])
    if not zip_url:
        raise RuntimeError(
            f"release has no {'T3' if is_t3 else 'T2'} ZIP asset")

    # T3.2 (daily_update.exe, frozen): sys.executable is this EXE, its
    # parent is already the install root. T2 (never frozen): _repo_root
    # (module-level, scheduler/../ = install root) is the equivalent —
    # sys.executable would be the Python interpreter here, not this app.
    exe_dir = Path(sys.executable).parent if is_t3 else _repo_root
    updater.prepare_update(exe_dir, zip_url, checksum_url)

    gui_pid = process_status.get_pid("gui")
    if gui_pid:
        subprocess.run(["taskkill", "/PID", str(gui_pid), "/F"],
                        capture_output=True)

    mcp_was_running = process_status.is_mcp_running()
    if mcp_was_running:
        root = frozen_paths.scripts_root()
        frozen_paths.add_to_path(root, "clients")
        import mcp_process
        mcp_process.stop()

    wait_pids = [str(os.getpid())]
    if is_t3:
        # daily_update.exe (T3.2) is built --onefile: a bootloader
        # process extracts to a temp folder and launches this process as
        # its child - os.getpid() is the child, never the bootloader,
        # which can still be alive for a brief window after this child
        # exits (confirmed via testing on the GUI's own onefile build,
        # 2026-09-24). T2's daily_update.py runs via the plain Python
        # interpreter (never frozen), so there is no bootloader here to
        # wait for - os.getppid() would just be an unrelated shell.
        wait_pids.append(str(os.getppid()))

    helper_script = exe_dir / "updater_helper.ps1"
    args = [
        "powershell.exe", "-ExecutionPolicy", "Bypass",
        "-File", str(helper_script),
        "-ExeDir", str(exe_dir),
        "-PendingDir", str(exe_dir / updater.UPDATE_PENDING_DIRNAME),
        "-WaitPids", ",".join(wait_pids),
    ]
    if mcp_was_running:
        mcp_cmd = _resolve_mcp_restart_cmd(exe_dir)
        if mcp_cmd:
            args += ["-RestartMcpCmd", mcp_cmd]

    subprocess.Popen(
        args,
        creationflags=(subprocess.CREATE_NEW_CONSOLE
                       | subprocess.CREATE_NEW_PROCESS_GROUP),
    )


# ══════════════════════════════════════════════════════════════════════════════
#  Gap detection
# ══════════════════════════════════════════════════════════════════════════════

def _detect_gap(base_dir: Path) -> tuple[date | None, date | None, int]:
    """
    Read quality_log.json and determine the sync date range for today's run.

    Returns:
        (date_from, date_to, gap_days)
        date_from / date_to are None if the archive is empty (first run).
        gap_days is 0 if archive is up to date or empty.
    """
    # Lazy import after ENVs are set
    import garmin_quality as quality

    try:
        with quality.QUALITY_LOCK:
            quality_data = quality._load_quality_log()
    except Exception as e:
        log.warning(f"  Could not read quality log: {e}")
        return None, None, 0

    days = quality_data.get("days", [])
    if not days:
        # Empty archive — let collector decide the full range
        return None, None, 0

    # Find the latest date with a written summary
    written_dates = []
    for entry in days:
        if entry.get("write", False) or entry.get("written", False):
            try:
                written_dates.append(date.fromisoformat(entry["date"]))
            except (KeyError, ValueError):
                continue

    if not written_dates:
        return None, None, 0

    last_known = max(written_dates)
    yesterday  = date.today() - timedelta(days=1)
    gap_days   = (yesterday - last_known).days

    if gap_days <= 0:
        log.info("  Archive is up to date.")
        return None, None, 0

    date_from = last_known + timedelta(days=1)
    date_to   = yesterday
    return date_from, date_to, gap_days


# ══════════════════════════════════════════════════════════════════════════════
#  ENV builder
# ══════════════════════════════════════════════════════════════════════════════

def _days_back(s: dict, date_from: date | None) -> str:
    """GARMIN_DAYS_BACK: the days of the settings (empty = 90, as in the app), but at least the whole gap that _detect_gap()
    found. Otherwise a gap longer than the setting would lose its oldest days: the next run starts from the newest day written.
    A value that is not a number goes on as it is; the reload of garmin_config refuses it (_reload_config)."""
    days = str(s.get("sync_days") or "90")
    if date_from is None:
        return days
    needed = (date.today() - date_from).days
    try:
        return str(max(int(days), needed))
    except ValueError:
        return days


def _build_env(s: dict, password: str, date_from: date | None, date_to: date | None, log_prefix: str = "garmin_daily") -> dict:
    """Build GARMIN_* environment variables as a dict.

    log_prefix: the session log in log/recent/. The collector prunes garmin_*.log only, so its prefix has to start with
    "garmin_"; the Personal run prunes the files of its own prefix ("daily")."""
    base = Path(s["base_dir"])

    env = {}
    env["PYTHONUTF8"]               = "1"
    env["GARMIN_EMAIL"]             = s["email"]
    env["GARMIN_PASSWORD"]          = password
    env["GARMIN_OUTPUT_DIR"]        = str(base)
    env["GARMIN_EXPORT_FILE"]       = str(base / "garmin_export.xlsx")
    env["GARMIN_TIMESERIES_FILE"]   = str(base / "garmin_timeseries.xlsx")
    env["GARMIN_DASHBOARD_FILE"]    = str(base / "garmin_dashboard.html")
    env["GARMIN_ANALYSIS_HTML"]     = str(base / "garmin_analysis.html")
    env["GARMIN_ANALYSIS_JSON"]     = str(base / "garmin_analysis.json")
    env["GARMIN_REQUEST_DELAY_MIN"] = str(s.get("request_delay_min") or "5.0")
    env["GARMIN_REQUEST_DELAY_MAX"] = str(s.get("request_delay_max") or "20.0")
    env["GARMIN_REFRESH_FAILED"]    = "0"
    env["GARMIN_PROFILE_AGE"]       = str(s.get("age", "35"))
    env["GARMIN_PROFILE_SEX"]       = str(s.get("sex", "male"))
    env["GARMIN_LOG_LEVEL"]         = "DEBUG"
    env["GARMIN_SESSION_LOG_PREFIX"] = log_prefix
    env["GARMIN_SYNC_DATES"]        = ""
    env["GARMIN_CONTEXT_LAT"]       = str(s.get("context_latitude",  "0.0"))
    env["GARMIN_CONTEXT_LON"]       = str(s.get("context_longitude", "0.0"))

    # daily_update setzt immer recent — nie range oder auto.
    # Der Collector bestimmt den Fetch-Bereich über GARMIN_DAYS_BACK selbst;
    # _days_back() sorgt dafür, dass eine erkannte Lücke ganz darin liegt.
    # GARMIN_SYNC_START / GARMIN_SYNC_END werden bewusst nicht gesetzt.
    env["GARMIN_SYNC_MODE"] = "recent"

    env["GARMIN_DAYS_BACK"]  = _days_back(s, date_from)
    env["GARMIN_SYNC_FALLBACK"] = str(s.get("sync_auto_fallback", ""))

    return env


# ══════════════════════════════════════════════════════════════════════════════
#  Sync steps
# ══════════════════════════════════════════════════════════════════════════════

def _reload_config() -> bool:
    """Reload garmin_config, so that the values of step 7 (days, delays, account, log prefix, log level) reach the run: the
    module reads the environment only when it is loaded, and it was loaded at step 3b (through garmin_redact) with only
    GARMIN_OUTPUT_DIR set. Returns False, with one fixed line, when that fails: the caller then starts nothing."""
    try:
        import importlib
        import garmin_config
        importlib.reload(garmin_config)
        return True
    except Exception as e:
        log.error(f"  ✗ The configuration could not be reloaded ({type(e).__name__}). Nothing was started. "
                  "Please check the days and the request delays in the settings of the app.")
        return False


def _run_garmin_sync() -> bool:
    """Run garmin_collector.main() (variant A) or the Personal run (variant B, _run_personal_sync). Returns True on success."""
    log.info("=" * 60)
    log.info("STEP: Garmin Sync")
    log.info("=" * 60)
    try:
        # Variant B (the official Personal API): the garminconnect sync is not available, the Personal run takes its place
        # (P6e-3b), before the collector is imported (its steps 1 to 3j work on the archive before the login). The import
        # is here and not at the head of the file: garmin/ is put on sys.path by _setup_paths(), after the head of the
        # file has run. An unknown variant raises ValueError (is_personal_variant) and ends as a failed step.
        import build_variant
        if build_variant.is_personal_variant():
            return _run_personal_sync()
        if not _reload_config():
            return False
        import garmin_collector as collector
        collector.main()
        log.info("  ✓ Garmin sync complete")
        return True
    except SystemExit as e:
        success = e.code in (None, 0)
        if not success:
            log.error(f"  ✗ Garmin sync exited with code {e.code}")
        return success
    except Exception as e:
        log.error(f"  ✗ Garmin sync failed: {e}")
        return False


def _run_personal_sync() -> bool:
    """Variant B: the Personal run in this process (garmin_personal_entry.main()). Returns True on success.

    garmin_config is reloaded first (_reload_config). A reload that fails stops the step with its own line, before anything is
    started. The entry point ends the run with SystemExit for an exit code other
    than 0 (a failed step) and hands back its two flags otherwise: had_errors is a failed step, had_incomplete one warning
    line (the exit code of the daily run stays 0). Only fixed texts and the type of an exception are logged, never the text
    of an exception. No key and no password is read here: the entry point does that."""
    if not _reload_config():
        return False
    try:
        import garmin_personal_entry as entry
        outcome = entry.main()
        had_errors = bool(outcome["had_errors"])
        had_incomplete = bool(outcome["had_incomplete"])
    except SystemExit as e:
        success = e.code in (None, 0)
        if not success:
            log.error(f"  ✗ Personal sync exited with code {e.code}")
        return success
    except Exception as e:
        log.error(f"  ✗ Personal sync failed ({type(e).__name__})")
        return False
    if had_errors:
        log.error("  ✗ The Personal run finished with errors; its session log is kept in log/fail.")
        return False
    if had_incomplete:
        log.warning("  The Personal run finished with incomplete days (an endpoint failed); its session log is kept in log/fail.")
    log.info("  ✓ Personal sync complete")
    return True


def _run_context_sync(s: dict) -> bool:
    """Run context_collector.run(). Returns True on success."""
    log.info("=" * 60)
    log.info("STEP: Context Sync")
    log.info("=" * 60)
    try:
        import importlib
        ctx = importlib.import_module("context.context_collector")
        result = ctx.run(settings=s)
        if result.get("error"):
            log.error(f"  ✗ Context sync error: {result['error']}")
            return False
        log.info(f"  ✓ Context sync complete — {result.get('segments', 0)} segments")
        return True
    except Exception as e:
        log.error(f"  ✗ Context sync failed: {e}")
        return False


def _run_dashboards(s: dict) -> bool:
    """Build all dashboards via dash_runner. Returns True on success."""
    log.info("=" * 60)
    log.info("STEP: Dashboards")
    log.info("=" * 60)
    try:
        import dash_runner

        specialists = dash_runner.scan()
        if not specialists:
            log.warning("  No dashboard specialists found — skipping")
            return True

        selections = [
            (spec["module"], fmt)
            for spec in specialists
            for fmt in spec["formats"]
        ]

        base     = Path(s["base_dir"])
        out_dir  = base / "dashboards"
        out_dir.mkdir(parents=True, exist_ok=True)

        # Date range: settings fields date_from/date_to, empty = last 30 days
        import garmin_app_settings as _s
        date_from, date_to = _s.dashboard_range(s)

        results = dash_runner.build(
            selections=selections,
            date_from=date_from,
            date_to=date_to,
            settings=s,
            output_dir=out_dir,
            log=lambda msg: log.info(f"  {msg}"),
        )

        failed = [r for r in results if not r.get("success")]
        if failed:
            for r in failed:
                log.error(f"  ✗ {r['name']} ({r['format']}): {r.get('error', 'unknown')}")
            return False

        log.info(f"  ✓ {len(results)} dashboard(s) built")
        return True

    except Exception as e:
        log.error(f"  ✗ Dashboard build failed: {e}")
        return False


def _run_cache_sync(s: dict) -> None:
    """
    Step 10.4 (MCP-stdio, block D1): brings the MCP cache (sqlite/mcp_cache.db) up to date, so that a server
    that is already running answers with the data of this run.

    Only when the cache exists: without MCP or export use, nothing is created in the archive. A sync of
    another process is waited for (mcp_update.SYNC_WAIT_SECONDS). Never affects the exit code: an error, a
    busy cache and units that could not be synced are warning lines.
    """
    try:
        if not (Path(s["base_dir"]) / "sqlite" / "mcp_cache.db").is_file():
            return
        log.info("=" * 60)
        log.info("STEP: Cache Sync")
        log.info("=" * 60)
        import mcp_update

        result = mcp_update.sync_all(wait_seconds=mcp_update.SYNC_WAIT_SECONDS)
        problems = [f"{key}={value}" for key, value in result.items()
                    if (key.endswith("_failed") or key == "diary_days_unreadable") and value]
        if result.get("diary_error"):
            problems.append(f"diary_error={result['diary_error']}")
        if problems:
            log.warning(f"  ✗ Cache synced with problems: {', '.join(problems)}")
        else:
            log.info(f"  ✓ Cache synced ({result['duration_seconds']:.1f}s)")
    except Exception as e:
        log.warning(f"  ✗ Cache Sync step failed: {e}")


def _run_export(s: dict) -> None:
    """
    Run the saved Export Data selection, if any (export_auto_run
    setting — set via the GUI's Export Data popup, "Save & Add to
    Daily Sync" button). Never affects the exit code: unlike
    Dashboards, Export Data is an optional convenience for external
    tools, not a core archive step — a failure here is logged but does
    not make the overall daily sync run count as failed.
    """
    cfg = s.get("export_auto_run") or {}
    if not cfg.get("enabled"):
        return

    log.info("=" * 60)
    log.info("STEP: Export Data")
    log.info("=" * 60)
    try:
        import export_runner

        by_id = {a["id"]: a["module"] for a in export_runner.scan()}

        selections = []
        for entry in cfg.get("selections", []):
            adapter_id = entry.get("adapter")
            mod = by_id.get(adapter_id)
            if mod is None:
                log.warning(f"  Adapter '{adapter_id}' not found — skipping "
                            f"(saved selection may reference a removed adapter)")
                continue
            selections.append((mod, entry.get("domains", []), entry.get("metadata", False),
                               entry.get("options", {})))

        if not selections:
            log.warning("  No valid adapters in saved selection — skipping")
            return

        output_dir = Path(cfg.get("path") or (Path(s["base_dir"]) / "export"))
        output_dir.mkdir(parents=True, exist_ok=True)

        base = Path(s["base_dir"])
        summary_dir = base / "garmin_data" / "summary"
        dates = sorted(
            f.stem.replace("garmin_", "")
            for f in summary_dir.glob("garmin_????-??-??.json")
        ) if summary_dir.exists() else []

        today = date.today()
        date_from = dates[0]  if dates else (today - timedelta(days=90)).isoformat()
        date_to   = dates[-1] if dates else today.isoformat()

        results = export_runner.build(
            selections=selections,
            date_from=date_from,
            date_to=date_to,
            output_dir=output_dir,
            log=lambda msg: log.info(f"  {msg}"),
        )

        failed = [r for r in results if not r.get("success")]
        for r in failed:
            log.warning(f"  ✗ {r['name']}: {r.get('error', 'unknown')}")

        log.info(f"  {len(results) - len(failed)}/{len(results)} export(s) built")

    except Exception as e:
        log.warning(f"  ✗ Export Data step failed: {e}")


# ══════════════════════════════════════════════════════════════════════════════
#  sys.path setup for T3 (frozen)
# ══════════════════════════════════════════════════════════════════════════════

def _setup_paths():
    """Ensure all project packages are importable."""
    if getattr(sys, "frozen", False):
        # T3: modules are in sys._MEIPASS/scripts/
        import types
        scripts = Path(sys._MEIPASS) / "scripts"
        # scripts/ itself — makes flat imports like 'import dash_runner' work
        if str(scripts) not in sys.path:
            sys.path.insert(0, str(scripts))
        garmin_dir = scripts / "garmin"
        if garmin_dir.exists():
            sys.path.insert(0, str(garmin_dir))
        app_dir = scripts / "app"
        if app_dir.exists():
            sys.path.insert(0, str(app_dir))
        for pkg in ("context", "maps", "dashboards", "layouts", "exports", "clients"):
            pkg_dir = scripts / pkg
            if pkg_dir.exists() and pkg not in sys.modules:
                mod = types.ModuleType(pkg)
                mod.__path__ = [str(pkg_dir)]
                mod.__package__ = pkg
                sys.modules[pkg] = mod
            # Also add subdir to sys.path for flat imports within the package
            if pkg_dir.exists() and str(pkg_dir) not in sys.path:
                sys.path.append(str(pkg_dir))
    else:
        import types
        _root = Path(__file__).parent.parent     # scheduler/ → Root/

        # T2: scripts/ subfolder exists (ZIP distribution)
        # T1: direct subfolders exist (dev/repo)
        _scripts = _root / "scripts"
        _base = _scripts if _scripts.exists() else _root

        for _sub in ("garmin", "maps", "dashboards", "layouts", "app", "exports", "clients"):
            _p = str(_base / _sub)
            if _p not in sys.path:
                sys.path.insert(0, _p)
        # version.py liegt in _scripts (T2) oder _root (T1)
        _vp = str(_scripts) if _scripts.exists() else str(_root)
        if _vp not in sys.path:
            sys.path.insert(0, _vp)
        # context must be registered as a package — it uses relative imports
        _ctx_dir = _base / "context"
        if _ctx_dir.exists() and "context" not in sys.modules:
            _ctx_mod = types.ModuleType("context")
            _ctx_mod.__path__ = [str(_ctx_dir)]
            _ctx_mod.__package__ = "context"
            sys.modules["context"] = _ctx_mod
        _p = str(_ctx_dir)
        if _p not in sys.path:
            sys.path.insert(0, _p)


# ══════════════════════════════════════════════════════════════════════════════
#  Main
# ══════════════════════════════════════════════════════════════════════════════

def main() -> int:
    _setup_paths()

    log.info("Garmin Local Archive — Daily Sync")
    log.info(f"Version: {APP_VERSION}")
    log.info(f"Date:    {date.today().isoformat()}")

    # ── 0. Variant (v1.7.9.7, P6e-3b) ─────────────────────────────────────────
    # Asked once, before anything else: variant B has no e-mail, no password and no gap detection
    # (the steps below say so with `personal`). A variant that is neither A nor B, or a build_variant.py that cannot be read,
    # stops here, loudly, and starts nothing: it must not run as A. Any exception is the same stop and only the fixed line is
    # logged (never the text of the exception). The line goes to the console only, the daily log is not started yet.
    try:
        personal = _is_personal()
    except Exception:   # an unknown variant (ValueError), a missing or damaged build_variant.py (ImportError, SyntaxError ...): the same stop
        log.error("  ✗ The program file build_variant.py could not be read or holds an unknown variant (neither A nor B). Nothing was started.")
        return 3

    # ── 1. Settings ───────────────────────────────────────────────────────────
    # A: the e-mail and the data folder are saved. B has no e-mail: the app must have saved its settings (a file with a
    # data folder), because load_settings() would otherwise fall back to the defaults and the run would start in ~/local_archive.
    s = _load_settings()
    if personal:
        settings_ok = bool(s) and _settings_saved() and bool(s.get("base_dir"))
    else:
        settings_ok = bool(s) and bool(s.get("email")) and bool(s.get("base_dir"))
    if not settings_ok:
        log.error("  Settings missing or incomplete.")
        log.error("  Please open the app and save your settings first.")
        return 2

    base_dir = Path(s["base_dir"]).expanduser()
    password = "" if personal else _load_password()

    # Start file logging now that we know base_dir
    _start_daily_log(base_dir)

    log.info(f"Archive:  {base_dir}")

    # ── 2. Migration check ────────────────────────────────────────────────────
    if _check_folder_migration(base_dir):
        log.error("  Old folder structure detected.")
        log.error("  Please open the app to run the migration first.")
        return 1

    # ── 3. ENV setup (before any project module import) ───────────────────────
    # Gap detection needs garmin_quality which needs garmin_config which reads ENVs.
    # Set a minimal ENV first so quality log path resolves correctly.
    os.environ["GARMIN_OUTPUT_DIR"] = str(base_dir)

    # ── 3b. RedactFilter — now safe to import garmin_redact ───────────────────
    # garmin_redact imports garmin_config at module level; garmin_config reads
    # GARMIN_OUTPUT_DIR at import time. Registering the filter here (after
    # GARMIN_OUTPUT_DIR is set) prevents garmin_config from caching the wrong
    # BASE_DIR, which would cause _detect_gap() to read the wrong
    # quality_log.json and report a false gap count.
    _attach_redact_filter()

    # ── 4. Schema migration check ─────────────────────────────────────────────
    # v1.7.6.4: with the opt-in "daily_update_auto_migrate" the run goes on and migrates in
    # step 7b (after the gap check, so an aborted run makes no safety copy).
    schema_outdated = _check_schema_migration(base_dir)
    auto_migrate    = bool(s.get("daily_update_auto_migrate", False)) and not personal   # B does not migrate summaries
    if schema_outdated and not auto_migrate:
        log.error("  Schema migration required.")
        log.error("  Please open the app to run the migration first.")
        if personal:
            log.error("  Variant B does not migrate summaries.")
        return 1

    # ── 4b. Resting-HR repair hint — RESTING-HR-REPAIR v1.7.5.7 — removable ───
    # Warning only, the run goes on. The hints 4b to 4f describe repairs that only variant A runs: not in B.
    if not personal:
        _check_resting_hr_repair(base_dir)

    # ── 4c. Track migration hint — TRACK-MIGRATION v1.7.6.3 — removable ───────
    # Warning only, the run goes on.
    if not personal:
        _check_track_migration(base_dir)

    # ── 4d. Device repair hint — DEVICE-REPAIR v1.7.6.9 — removable ────────────
    # Warning only, the run goes on.
    if not personal:
        _check_device_repair(base_dir)

    # ── 4e. Prediction repair hint — PREDICTION-REPAIR v1.7.6.10 — removable ───
    # Warning only, the run goes on.
    if not personal:
        _check_prediction_repair(base_dir)

    # ── 4e-2. Body Battery repair hint — BODY-BATTERY-REPAIR v1.7.9.7 — removable ──
    # Warning only, the run goes on.
    if not personal:
        _check_body_battery_repair(base_dir)

    # ── 4f. Prediction catch-up hint — PREDICTION-CATCHUP v1.7.6.11.2 — removable ──
    # Warning only, the run goes on.
    if not personal:
        _check_prediction_catchup(base_dir)

    # ── 5. Version check (non-blocking)───────────────────────────────────────
    # Both variants (v1.7.9.8): the release is the same, the files an update takes are those of the own variant.
    update_available, release_json = _check_version()
    if update_available:
        log.warning(f"  A new version is available: {update_available}")
        log.warning(f"  You are running: {APP_VERSION}")
        log.warning("  https://github.com/Wewoc/Garmin_Local_Archive/releases/latest")

    # ── 6. Gap detection ──────────────────────────────────────────────────────
    # B: no gap detection and no hard stop, the Personal run chooses its days itself (newest first, the days it already has are skipped).
    if personal:
        date_from, date_to, gap_days = None, None, 0
        log.info("  Variant B: the Personal run chooses its days itself.")
    else:
        date_from, date_to, gap_days = _detect_gap(base_dir)

        if gap_days > GAP_HARD_STOP_DAYS:
            log.error(f"  {gap_days} days missing in archive.")
            log.error("  Gap too large for automated sync — please open the app.")
            return 3

        if gap_days > 0:
            log.info(f"  Gap detected: {gap_days} day(s) — syncing {date_from} → {date_to}")
        elif gap_days == 0 and date_from is None:
            log.info("  Archive empty or up to date — running yesterday sync.")

    # ── 7. Full ENV setup ─────────────────────────────────────────────────────
    env = _build_env({**s, "email": ""} if personal else s, password, date_from, date_to,   # B: no account
                     log_prefix="daily" if personal else "garmin_daily")
    for k, v in env.items():
        os.environ[k] = v

    # ── 7b. Unattended schema migration — opt-in, v1.7.6.4 ────────────────────
    # Safety copy first; no checked copy, no migration. The collector runs the migration
    # (its step 3c, before the login) when it finds GARMIN_SCHEMA_MIGRATE=1.
    migrating = False
    if schema_outdated and auto_migrate:
        if process_status.is_running("gui"):
            log.warning("  The app is open. The migration goes on; close the app if you see errors.")
        if not _make_migration_snapshot():
            log.error("  Schema migration not started, nothing was changed.")
            log.error("  Please open the app to run the migration first.")
            _close_daily_log()
            return 1
        os.environ["GARMIN_SCHEMA_MIGRATE"] = "1"
        migrating = True

    # ── 8. Garmin sync ────────────────────────────────────────────────────────
    garmin_ok = _run_garmin_sync()

    # ── 8b. After the unattended migration — warning only, the exit code is unchanged ─
    if migrating:
        os.environ.pop("GARMIN_SCHEMA_MIGRATE", None)
        left = _count_outdated_summaries(base_dir)
        if left:
            log.warning(f"  {left} summary file(s) are still on an outdated schema after the migration.")
            log.warning("  See the schema migration lines above; open the app and run Sync Garmin once to migrate them.")

    # ── 9. Context sync ───────────────────────────────────────────────────────
    context_ok = _run_context_sync(s)

    # ── 10. Dashboards (only if both APIs clean) ──────────────────────────────
    dash_ok = True
    if garmin_ok and context_ok:
        dash_ok = _run_dashboards(s)
    else:
        log.warning("  API error(s) detected — skipping dashboards.")

    # ── 10.4. MCP cache sync (only if the cache exists, never affects exit code) ─
    _run_cache_sync(s)

    # ── 10.5. Export Data (optional, never affects exit code) ────────────────
    _run_export(s)

    # ── 11. Exit ──────────────────────────────────────────────────────────────
    log.info("=" * 60)

    if not garmin_ok or not context_ok:
        log.error("  Daily sync completed with API errors. Check log/daily/.")
        _close_daily_log()
        return 3

    if not dash_ok:
        log.error("  Dashboard build failed. Check log/daily/.")
        _close_daily_log()
        return 4

    if update_available:
        auto_apply = bool(s.get("daily_update_auto_update", False))
        is_t3 = frozen_paths.is_t3_standalone()
        import build_variant
        t2_exe = updater.release_names(build_variant.asset_suffix())["t2_exe"]
        is_updatable_target = is_t3 or frozen_paths.is_t2_standard(__file__, t2_exe)
        if auto_apply and is_updatable_target:
            log.warning(f"  Update available: {update_available} — "
                        f"applying automatically.")
            try:
                _apply_update_unattended(release_json, is_t3)
                log.info("  Update handed off to updater_helper.ps1 — "
                         "this process will now exit.")
                _close_daily_log()
                return 0
            except RuntimeError as exc:
                log.error(f"  Auto-update failed: {exc}")
                _close_daily_log()
                return 5

        log.warning("  All sync steps completed successfully.")
        log.warning(f"  Update available: {update_available}")
        _close_daily_log()
        return 5

    log.info("  ✓ Daily sync completed successfully.")
    _close_daily_log()
    return 0


if __name__ == "__main__":
    # v1.7.2.4 — lock file so the GUI (or this script's own auto-update
    # path) can tell whether a daily_update run is currently in progress
    # before attempting a self-update swap. Pure Path.home() I/O, no
    # garmin_config dependency — safe this early, before ENVs are set.
    process_status.write_lock("daily_update")
    try:
        exit_code = main()
    finally:
        process_status.clear_lock("daily_update")
    if exit_code != 0:
        print()
        input("Press Enter to close ...")
    sys.exit(exit_code)
