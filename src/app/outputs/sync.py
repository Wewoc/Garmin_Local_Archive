#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
app/outputs/sync.py
Garmin Local Archive — Sync Garmin + Live Fetch (highest external coupling)

Extracted from app/panel_outputs.py (v1.7.3.1, Baustein 7, last) —
verbatim except self -> panel, same shape as app/outputs/output_helpers.py.

panel_outputs.py keeps two delegating methods:
  - _run_collector(self, *, on_done=None) — SAME keyword signature, since
    panel_home.py's Daily Sync chain AND _build_ui()'s Sync-Garmin button
    both call it (confirmed by Grep).
  - _run_live_fetch(self) — called from panel_home.py (Update Live button)
    AND internally from run_collector()'s _internal_done (confirmed by Grep).
_check_raw_backfill_popup has no callers outside this module (only called
from run_collector itself), so it stays module-private — no delegate.

_stop_btn stays on PanelOutputs (E-7) — garmin_app.py and
garmin_app_standalone.py access panel._panel_outputs._stop_btn directly
(confirmed by Grep before Baustein 1), it is not touched by this module.

v1.7.9.7 (P6e-2): run_collector returns True (a run was started or handed over) or False (nothing was started), and in
variant B it starts the Personal run entry instead of the collector (_run_personal_sync).
"""

import os
import threading
from pathlib import Path

from PyQt6.QtWidgets import QMessageBox

import frozen_paths
import garmin_app_controller as _controller

from .. import a_only_guard, archive_env


def _check_raw_backfill_popup(panel, s: dict) -> None:
    app = panel._app
    try:
        import importlib
        os.environ["GARMIN_OUTPUT_DIR"] = s.get("base_dir", "")
        import garmin_backup as _backup
        import garmin_config as _cfg
        importlib.reload(_cfg)
        importlib.reload(_backup)
        count = _backup.check_raw_backfill_needed()
    except Exception:
        return

    if count == 0:
        app.settings["backup_raw_backfill_asked"] = True
        app._panel_settings._safe_save(app.settings)
        return

    answer = QMessageBox.question(
        app, "Raw Backup — New Feature",
        f"Garmin Local Archive v1.5.1 introduced automatic raw file backups.\n\n"
        f"{count} existing raw file(s) have no backup copy yet.\n\n"
        f"Create backups now? This runs in the background and does not\n"
        f"affect the sync. Completed months are stored as ZIP archives\n"
        f"in garmin_data/backup/raw/.\n\n"
        f"You can also skip this — new files will be backed up automatically\n"
        f"after every sync from now on.",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
    )
    if answer != QMessageBox.StandardButton.Yes:
        return

    def _do_backfill():
        try:
            result = _backup.backfill_raw()
            app._log_bg(
                f"✓ Raw backup complete: {result['copied']} files backed up"
                + (f", {result['errors']} errors" if result["errors"] else "")
            )
        except Exception as e:
            app._log_bg(f"✗ Raw backup failed: {e}")

    app.settings["backup_raw_backfill_asked"] = True
    app._panel_settings._safe_save(app.settings)
    threading.Thread(target=_do_backfill, daemon=True).start()
    app._log("🗄  Raw backup running in background …")


def run_collector(panel, *, on_done=None):
    """Run connection test first (once per session), then start sync.

    on_done: optional callable, fired on the Main Thread after sync
             completes (after _refresh_archive_info). Used by Daily Sync
             chain in panel_home to sequence Context Sync afterwards.

    Returns True when a run was started or handed over (in variant A the connection test may start it later),
    False when nothing was started; the reason is in the log (v1.7.9.7, P6e-2). Variant B starts the Personal
    run entry instead of the collector (_run_personal_sync).
    """
    app = panel._app

    # Variant B (P6e-2): there is no garminconnect access; the Personal run entry is started instead. Decided
    # first -- before the email check, any popup and the timer pause -- so none of the variant-A steps can run.
    route = a_only_guard.route(app)
    if route is None:
        return False
    if route == "B":
        return _run_personal_sync(panel, on_done)

    s = app._panel_settings._collect_settings()
    if not s["email"] or not s["password"]:
        app._log("✗ Email or password missing.")
        return False

    timer_was_active = app._timer_active
    if app._timer_active:
        app._log("⏱  Background timer paused for manual sync.")
        app._timer_stop.set()
        app._timer_active = False
        app._dispatch(
            app._panel_timer._timer_update_btn)

    if not app.settings.get("backup_raw_backfill_asked", False):
        _check_raw_backfill_popup(panel, s)

    refresh_failed = app._panel_archive._check_failed_days_popup(
        base_dir  = s["base_dir"],
        sync_mode = s["sync_mode"],
        sync_days = s["sync_days"],
        sync_from = s.get("sync_from", ""),
        sync_to   = s.get("sync_to", ""),
    )
    run_migration = app._panel_archive._check_schema_migration(
        base_dir=s["base_dir"])
    env_extra = {"GARMIN_SCHEMA_MIGRATE": "1"} if run_migration else {}
    # RESTING-HR-REPAIR v1.7.5.7 — removable
    if app._panel_archive._check_resting_hr_repair(base_dir=s["base_dir"]):
        env_extra["GARMIN_RESTING_HR_REPAIR"] = "1"
    # DEVICE-REPAIR v1.7.6.9 — removable
    if app._panel_archive._check_device_repair(base_dir=s["base_dir"]):
        env_extra["GARMIN_DEVICE_REPAIR"] = "1"
    # PREDICTION-REPAIR v1.7.6.10 — removable
    if app._panel_archive._check_prediction_repair(base_dir=s["base_dir"]):
        env_extra["GARMIN_PREDICTION_REPAIR"] = "1"
    # BODY-BATTERY-REPAIR v1.7.9.7 — removable
    if app._panel_archive._check_body_battery_repair(base_dir=s["base_dir"]):
        env_extra["GARMIN_BODY_BATTERY_REPAIR"] = "1"
    # PREDICTION-CATCHUP v1.7.6.11.2 — removable
    if app._panel_archive._check_prediction_catchup(base_dir=s["base_dir"]):
        env_extra["GARMIN_PREDICTION_CATCHUP"] = "1"
    # TRACK-MIGRATION v1.7.6.3 — removable
    track_mode = app._panel_archive._check_track_migration(base_dir=s["base_dir"])
    if track_mode:
        env_extra["GARMIN_TRACK_MIGRATION"] = track_mode
    # BULK-REBUILD v1.7.6.5 — removable. Not asked after "Preview only" of the track migration: that run
    # ends before the sync.
    rebuild_mode = None if track_mode == "preview" else app._panel_archive._check_bulk_rebuild(base_dir=s["base_dir"])
    if rebuild_mode:
        env_extra["GARMIN_BULK_REBUILD"] = rebuild_mode

    def _internal_done():
        app._panel_timer._timer_resume_after_sync(timer_was_active)
        app._panel_archive._refresh_archive_info()
        # a preview run ends before the login (TRACK-MIGRATION v1.7.6.3, BULK-REBUILD v1.7.6.5): no live fetch after it
        if app._sync_stopped is True:       # set by _run/_stop_collector of the app class; always a bool there
            app._log("ℹ  Live Tracking: not updated — the sync was stopped or did not start.")
        elif track_mode != "preview" and rebuild_mode != "preview":
            run_live_fetch(panel)
        if on_done:
            on_done()

    if app._connection_verified:
        app._run(
            "garmin_collector.py", enable_stop=True,
            refresh_failed=refresh_failed,
            env_overrides=env_extra,
            on_done=_internal_done,
        )
        return True

    app._panel_connection._run_connection_test(
        on_success=lambda: app._run(
            "garmin_collector.py", enable_stop=True,
            refresh_failed=refresh_failed,
            env_overrides=env_extra,
            on_done=_internal_done,
        ))
    return True


def _run_personal_sync(panel, on_done):
    """Variant B (v1.7.9.7, P6e-2): start the Personal run entry as the sync. Returns True when it was handed to _run.

    None of the variant-A steps run here (connection test, repair and migration questions, timer):
    they belong to the garminconnect access. After a successful, not stopped run the live fetch follows (v1.7.9.12). The data folder is applied first, so that a run inside this process
    (the standalone app) sees the saved folder; an empty folder or a failure is one fixed line and nothing starts.
    The Garmin account stays in the settings (hidden in variant B) but is blanked in the environment of the run.
    """
    app = panel._app
    if app._is_running() or app._ctx_running:                 # before the folder helper: it reloads garmin_config for the whole process
        app._log("✗ Sync Garmin: another operation is still running -- please wait. Nothing was started.")
        return False
    s = app._panel_settings._collect_settings()
    try:
        archive_env.apply_base_dir(s.get("base_dir", ""))
    except ValueError:
        app._log("✗ Sync Garmin: set the data folder in the settings first. Nothing was started.")
        return False
    except Exception as e:                                    # noqa: BLE001 -- the type only, the text can carry a path
        app._log(f"✗ Sync Garmin: the data folder could not be applied ({type(e).__name__}). Nothing was started.")
        return False

    succeeded = []                              # filled by on_success: the run ended with exit code 0

    def _done():
        try:
            app._panel_archive._refresh_archive_info()
            # after a failed or stopped run (429, key, locked store) no further request goes out
            if succeeded and app._sync_stopped is not True:
                run_live_fetch(panel)
        finally:                                              # the chain must go on even if the refresh fails
            if on_done:
                on_done()

    app._run(
        "garmin_personal_entry.py", enable_stop=True,
        env_overrides={"GARMIN_EMAIL": "", "GARMIN_PASSWORD": ""},
        on_success=lambda: succeeded.append(True),
        on_done=_done,
    )
    return True


def run_live_fetch(panel):
    """Fetch + render Live Tracking in a background thread after Sync
    Garmin (GUI path only — daily_update.py/T3.2 deliberately excluded,
    a headless run has no one watching a "live" view).

    Fire-and-forget: any failure here (login unavailable, specialist
    missing, render error) is logged and swallowed — Live Tracking is a
    non-critical, best-effort feature and must never affect the rest of
    the Sync Garmin chain.
    """
    app = panel._app

    route = a_only_guard.route(app)
    if route is None:
        return
    personal = route == "B"

    # Variant B (v1.7.9.12): the saved data folder is applied here, in the main thread, and never under a
    # running run (in the standalone app that run lives in this process and reads the same configuration).
    collected = None
    if personal:
        if app._is_running() or app._ctx_running:
            app._log("✗ Update Live: another operation is still running -- please wait. Nothing was started.")
            return
        collected = app._panel_settings._collect_settings()
        try:
            archive_env.apply_base_dir(collected.get("base_dir", ""))
        except ValueError:
            app._log("✗ Update Live: set the data folder in the settings first. Nothing was started.")
            return
        except Exception as e:                                # noqa: BLE001 -- the type only, the text can carry a path
            app._log(f"✗ Update Live: the data folder could not be applied ({type(e).__name__}). Nothing was started.")
            return
        app._log("🔄  Updating Live Tracking ...")

    def worker():
        try:
            s = collected if personal else app._panel_settings._collect_settings()
            root = frozen_paths.scripts_root()
            frozen_paths.add_to_path(
                root, "garmin", "dashboards", "layouts", "maps")

            if not personal:
                _controller.apply_env({
                    "GARMIN_OUTPUT_DIR":        s.get("base_dir", ""),
                    "GARMIN_REQUEST_DELAY_MIN": str(s.get("request_delay_min") or "5.0"),
                    "GARMIN_REQUEST_DELAY_MAX": str(s.get("request_delay_max") or "20.0"),
                })

            import importlib
            import garmin_live_fetch
            importlib.reload(garmin_live_fetch)

            def _on_state(key, state):
                pc = app._panel_connection
                app._dispatch(lambda: pc._set_indicator(key, state))

            result = garmin_live_fetch.fetch_live(
                progress=lambda msg: app._log_bg(f"  {msg}"),
                state_cb=_on_state)

            if not result.get("ok"):
                app._log_bg(
                    "ℹ  Live Tracking: not updated (login or fetch failed)")
                return

            import importlib.util as _ilu
            runner_path = root / "dashboards" / "dash_runner.py"
            spec = _ilu.spec_from_file_location("dash_runner", runner_path)
            dash_runner = _ilu.module_from_spec(spec)
            spec.loader.exec_module(dash_runner)

            specialists = dash_runner.scan()
            live_spec = next(
                (sp for sp in specialists if sp["name"] == "Live Tracking"),
                None)
            if live_spec is None:
                app._log_bg(
                    "ℹ  Live Tracking: specialist not found")
                return

            out_dir = Path(s["base_dir"]) / "dashboards"
            out_dir.mkdir(parents=True, exist_ok=True)

            results = dash_runner.build(
                selections=[(live_spec["module"], "html")],
                date_from="", date_to="",
                settings=s, output_dir=out_dir,
            )
            ok_result = next((r for r in results if r.get("success")), None)
            if ok_result:
                app._dispatch(
                    lambda: app._scan_dashboards(
                        auto_load=str(ok_result["file"])))
                app._log_bg("✓ Live Tracking updated")
            else:
                err = results[0].get("error", "unknown") if results else "no result"
                app._log_bg(f"ℹ  Live Tracking render skipped: {err}")
        except _controller.ConfigValueError as exc:
            app._log_bg(f"✗ Live Tracking: not updated, a setting cannot be used ({exc}) — please check the request delays in the settings.")
        except Exception as exc:
            app._log_bg(f"ℹ  Live Tracking update skipped: {exc}")

    threading.Thread(target=worker, daemon=True).start()
