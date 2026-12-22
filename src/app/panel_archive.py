#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
app/panel_archive.py
Garmin Local Archive — Archive Panel

PanelArchive — PyQt6 QWidget for archive info display, integrity check,
restore data, schema migration dialog, failed-days dialog, and mirror
operation.

Rules:
  - __init__(self, app) — app is the GarminApp(QMainWindow) instance
  - All widget references stored as self._xyz
  - Panel-private helpers use _archive_* prefix (E-7)
  - Workers never touch widgets — use self._app._dispatch()
  - Accessor calls go via self._app._panel_outputs.set_*_button_state()
    (restore/silo — moved from panel_connection.py, v1.7.2.3 Baustein 3)
"""

import json
import threading
from datetime import date, timedelta
from pathlib import Path

from PyQt6.QtWidgets import (
    QWidget, QDialog, QMessageBox, QTableWidgetItem, QInputDialog,
)
from PyQt6.QtCore import Qt

import garmin_app_controller as _controller
import garmin_quality as _quality
from .dialogs import PasswordConfirmDialog


def _source_status_text(src_stats: dict, default_window: int) -> str:
    """The "Source: ..." line of the Archive Status block (K2.6, v1.7.9.1). The window comes
    from the stats; `default_window` (the controller's constant) is only the fallback. The
    given-up part is shown only when there is at least one given-up day."""
    text = (f"Source: {src_stats.get('total', 0)} days · "
            f"{src_stats.get('present', 0)}/{src_stats.get('window', default_window)}d")
    given_up = src_stats.get("given_up", 0)
    if given_up > 0:
        text += f" · gave up {given_up}"
    return text


def _import_preview_text(dry: dict) -> str:
    """The question text before a mirror import: what the dry run found (v1.7.6.2: bulk files named)."""
    msg = (f"{dry.get('raw_to_copy', 0)} raw day(s) and "
           f"{dry.get('context_to_copy', 0)} context file(s) will be imported.")
    bulk_n, orig_n = dry.get("bulk_to_copy", 0), dry.get("originals_to_copy", 0)
    if bulk_n or orig_n:
        msg += (f"\nAlso {bulk_n} export day file(s) of the bulk store and "
                f"{orig_n} original export file(s) that are missing here.")
    if dry.get("diary_to_copy"):
        msg += (f"\nAlso up to {dry['diary_to_copy']} file(s) of the diary that are missing or damaged here "
                f"(a day is only taken over when its fields fit the ones here).")
    if dry.get("personal_to_copy"):
        msg += (f"\nAlso {dry['personal_to_copy']} day file(s) of the Personal API store that are missing here "
                f"(a day that is here already is only replaced by a fuller or later-fetched one).")
    return msg


def _import_result_text(result: dict) -> str:
    """The log line after a mirror import ran; the bulk, diary and Personal API counts are named only when there are some."""
    msg = (
        f"{'✓' if result['ok'] else '⚠'} Mirror import complete: "
        f"{result['raw_copied']} raw day(s) imported, "
        f"{result['raw_skipped']} skipped, "
        f"{result['context_copied']} context file(s) imported"
    )
    for key, text in (("bulk_copied", "{} export day file(s)"),
                      ("originals_copied", "{} original export file(s)"),
                      ("export_days", "{} export-only day(s)"),
                      ("diary_days_copied", "{} diary day(s) restored"),
                      ("diary_conflicts", "{} diary day(s) left out (their fields do not fit)"),
                      ("personal_copied", "{} Personal API day file(s) restored"),
                      ("personal_skipped",
                       "{} Personal API day file(s) left as they are (already here, fuller here or of a newer version)")):
        if result.get(key):
            msg += ", " + text.format(result[key])
    diary_master = result.get("diary_master", "")
    if diary_master == "restored":
        msg += ", diary field list restored"
    elif diary_master.startswith("refused:"):
        msg += f", diary field list not restored ({diary_master[len('refused:'):]})"
    if result["errors"]:
        msg += f", {result['errors']} error(s)"
    return msg


def _ask_track_migration(parent, text: str) -> str:
    """TRACK-MIGRATION v1.7.6.3 — removable. The question before the track migration: "Migrate",
    "Preview only" or "Not now". Returns "run", "preview" or "" (not now, or the window was closed)."""
    box = QMessageBox(parent)
    box.setWindowTitle("Data Migration — Backup Required")
    box.setText(text)
    run_btn = box.addButton("Migrate", QMessageBox.ButtonRole.AcceptRole)
    preview_btn = box.addButton("Preview only", QMessageBox.ButtonRole.ActionRole)
    box.addButton("Not now", QMessageBox.ButtonRole.RejectRole)
    box.exec()
    clicked = box.clickedButton()
    if clicked is run_btn:
        return "run"
    if clicked is preview_btn:
        return "preview"
    return ""


def _ask_bulk_rebuild(parent, text: str) -> str:
    """BULK-REBUILD v1.7.6.5 — removable. The question before the rebuild of the daily values: "Rebuild",
    "Preview only" or "Not now". Returns "run", "preview" or "" (not now, or the window was closed)."""
    box = QMessageBox(parent)
    box.setWindowTitle("Daily Values — Rebuild from the Kept Originals")
    box.setText(text)
    run_btn = box.addButton("Rebuild", QMessageBox.ButtonRole.AcceptRole)
    preview_btn = box.addButton("Preview only", QMessageBox.ButtonRole.ActionRole)
    box.addButton("Not now", QMessageBox.ButtonRole.RejectRole)
    box.exec()
    clicked = box.clickedButton()
    if clicked is run_btn:
        return "run"
    if clicked is preview_btn:
        return "preview"
    return ""


# ── Silo check: the Personal store (P4d-2) ───────────────────────────────────────────────────────────────────────
_STORE_COUNTER_TEXT = {
    "damaged": "is damaged",
    "unreadable": "cannot be read",
    "newer": "was written by a newer schema (this program never writes it)",
    "unsupported": "has a schema_version this program does not know (this program never writes it)",
}


def _store_report_lines(store) -> list:
    """
    The report lines #10 to #12 for the result of garmin_personal_writer.check_store(); [] when nothing is wrong.
    Report only: these findings are not in the counts of check_silos(), so they neither switch on the Repair button nor
    count as "fixable". A result that is no dict or says "failed" gets a line of its own (never silence).
    """
    lines = []
    if not isinstance(store, dict) or store.get("failed"):
        lines.append("    ⚠ #10-#12 Personal store could not be checked (see the log)")
    if isinstance(store, dict):
        def _items(*groups):
            found = []
            for group in groups:
                parts = store.get(group)
                if isinstance(parts, dict):
                    found += [(day, which) for which in ("raw", "source") for day in parts.get(which, [])]
            return sorted(found)

        def _named(items):
            return ", ".join(f"{day} ({which})" for day, which in items[:5]) + ("…" if len(items) > 5 else "")

        bad = _items("damaged", "unreadable")
        if bad:
            lines.append(f"    ⚠ #10 Personal day files damaged or unreadable: {len(bad)} file(s) — {_named(bad)}")
        odd = _items("newer", "head")
        if odd:
            lines.append(f"    ⚠ #11 Personal day files of a newer schema or with a wrong head: {len(odd)} file(s) — {_named(odd)}")
        counter = _STORE_COUNTER_TEXT.get(store.get("counter"))
        if counter:
            lines.append(f"    ⚠ #12 Personal counter file {counter}")
    if lines:
        lines.append("    → No repair for the Personal store yet (report only).")
    return lines


def _personal_store_lines() -> list:
    """The report lines of the Personal store for the silo check; a failing import or check is a line, not a stop of the check."""
    try:
        import garmin_personal_writer as _pw
        store = _pw.check_store()
    except Exception:  # noqa: BLE001 — the check of the other silos must still be shown
        store = None
    return _store_report_lines(store)


class PanelArchive(QWidget):

    def __init__(self, app):
        super().__init__()
        self._app = app
        # Owner (D-4)
        self._mirror_running  = False
        self._silo_running    = False          # gate flag — silo check in progress
        self._last_silo_result: dict | None = None  # stale guard for repair
        # No UI widgets owned here — archive info labels live on PanelConnection
        # This panel owns the logic; PanelConnection owns the display labels.

    # ── Archive info ───────────────────────────────────────────────────────────

    def _refresh_archive_info(self):
        """Refresh archive info labels from quality_log.json (C1).
        Safe to call from any thread — dispatches UI update to Main Thread.
        Guard: skips silently if panel widgets have already been deleted
        (can happen during pytest-qt teardown when QTimer fires late)."""
        try:
            s = self._app._panel_settings._collect_settings()
        except RuntimeError:
            return
        base_dir = Path(s.get("base_dir", "")).expanduser()
        log_path = base_dir / "garmin_data" / "log" / "quality_log.json"

        if not log_path.exists():
            return
        try:
            stats = _quality.get_archive_stats(quality_log_path=log_path)
            if not stats.get("total"):
                return

            counts       = {"failed": stats.get("failed", 0)}
            # INTENTIONAL DIRECT READ — read-only analytical fast-path,
            # same rationale as the quality_log.json direct reads elsewhere
            # in this file (see _check_failed_days_popup() above). No
            # mutation, no ownership transfer, no QUALITY_LOCK required —
            # device_table.json is written atomically (atomic_io: temp file +
            # os.replace) in garmin/quality/_io.py::save_device_table(), so a reader here
            # always sees either the old or the new complete file, never a
            # partial write. Documented exception: see REFERENCE_GARMIN.md
            # § Documented Exceptions.
            _dt_path = base_dir / "garmin_data" / "log" / "device_table.json"
            try:
                device_table = json.loads(_dt_path.read_text(encoding="utf-8")) if _dt_path.exists() else []
            except Exception:
                device_table = []
            recheck  = stats["recheck"]
            missing  = stats["missing"] if stats["missing"] is not None else 0
            rng      = (f"{stats['date_min']} → {stats['date_max']}"
                        if stats["date_min"] and stats["date_max"] else "—")
            coverage = f"{stats['coverage_pct']}%" if stats["coverage_pct"] is not None else "—"
            last_api  = stats["last_api"]  or "—"
            last_bulk = stats["last_bulk"] or "—"

            # Source status — INTENTIONAL DIRECT READ via controller
            import app.garmin_app_controller as _ctrl
            src_stats   = _ctrl.get_source_stats(s)
            source_text = _source_status_text(src_stats, _ctrl.INTRADAY_RETRY_WINDOW_DAYS)

            ph = self._app._panel_home
            integrity_warnings = stats.get("integrity_warnings", [])
            integrity_text = (
                "⚠  " + ", ".join(integrity_warnings)
                if integrity_warnings else ""
            )

            def _update():
                ph._info_qdots["failed"].setText(f"fail {counts['failed']}")
                ph._info_recheck.setText(f"Recheck: {recheck}")
                ph._info_missing.setText(f"Missing: {missing}")
                ph._info_range.setText(f"Range: {rng}")
                ph._info_coverage.setText(f"Coverage: {coverage}")
                ph._info_last_api.setText(f"Last API: {last_api}")
                ph._info_last_bulk.setText(f"Last Bulk: {last_bulk}")
                ph._info_source.setText(source_text)
                ph._integrity_warning_lbl.setText(integrity_text)

                # Device table — __total__ row is in device_table.json but
                # we render it separately for formatting control.
                tbl = ph._info_device_table
                tbl.setRowCount(0)
                total_high = total_std = total_all = 0
                data_rows = [r for r in device_table if r.get("device_id") != "__total__"]
                for row in data_rows:
                    r = tbl.rowCount()
                    tbl.insertRow(r)
                    tbl.setItem(r, 0, QTableWidgetItem(row.get("date_from") or "—"))
                    tbl.setItem(r, 1, QTableWidgetItem(row.get("date_to")   or "—"))
                    name_item = QTableWidgetItem(row.get("name") or row.get("device_id", "?"))
                    # Store device_id as UserRole — guard in name dialog uses this,
                    # not the display text, so renamed devices remain editable.
                    name_item.setData(Qt.ItemDataRole.UserRole, row.get("device_id"))
                    tbl.setItem(r, 2, name_item)
                    tbl.setItem(r, 3, QTableWidgetItem(str(row.get("days_high",     0) or "") or ""))
                    tbl.setItem(r, 4, QTableWidgetItem(str(row.get("days_standard", 0))))
                    tbl.setItem(r, 5, QTableWidgetItem(str(row.get("days_total",    0))))
                    for col in (3, 4, 5):
                        item = tbl.item(r, col)
                        if item:
                            item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    total_high += row.get("days_high",     0) or 0
                    total_std  += row.get("days_standard", 0) or 0
                    total_all  += row.get("days_total",    0) or 0
                # Summary row
                if data_rows:
                    r = tbl.rowCount()
                    tbl.insertRow(r)
                    tbl.setItem(r, 2, QTableWidgetItem("Total"))
                    tbl.setItem(r, 3, QTableWidgetItem(str(total_high) if total_high else ""))
                    tbl.setItem(r, 4, QTableWidgetItem(str(total_std)))
                    tbl.setItem(r, 5, QTableWidgetItem(str(total_all)))
                    for col in (2, 3, 4, 5):
                        item = tbl.item(r, col)
                        if item:
                            item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                            f = item.font()
                            f.setBold(True)
                            item.setFont(f)
                # Sizing: all columns fit content (set in panel_connection),
                # height fits exactly all rows — no scroll needed
                row_h  = tbl.verticalHeader().defaultSectionSize()
                hdr_h  = tbl.horizontalHeader().height()
                n_rows = tbl.rowCount()
                tbl.setFixedHeight(hdr_h + row_h * n_rows + 4)

                # Double-click on unknown row → name dialog (connect once)
                if not getattr(self, "_archive_device_click_connected", False):
                    tbl.cellDoubleClicked.connect(self._archive_on_device_name_click)
                    self._archive_device_click_connected = True

            self._app._dispatch(_update)

            # Mobile landing page — update status.json after every refresh
            try:
                import garmin_mobile_landing as _landing
                _landing.write_index_html(base_dir)
            except Exception:
                pass

        except Exception:
            pass

    # ── Device name dialog ────────────────────────────────────────────────────

    def _archive_on_device_name_click(self, row: int, col: int):
        """Double-click on device table row — opens name dialog for unknown devices.
        Main Thread only (signal always fires on Main Thread)."""
        ph  = self._app._panel_home
        tbl = ph._info_device_table
        name_item = tbl.item(row, 2)
        if name_item is None:
            return
        # None or a non-numeric sentinel like "__unknown__": names the whole unknown group.
        # A numeric Garmin device id (v1.7.6.9): names that device only. "__total__": nothing.
        device_id = name_item.data(Qt.ItemDataRole.UserRole)
        if device_id == "__total__":
            return
        if device_id is not None and str(device_id).isdigit():
            self._archive_rename_device_by_id(str(device_id), name_item.text())
            return

        current = name_item.text()
        new_name, ok = QInputDialog.getText(
            self._app,
            "Device Name",
            "Name for unknown device:",
            text=current if current not in ("unknown", "?") else "",
        )
        if not ok or not new_name.strip():
            return

        s        = self._app._panel_settings._collect_settings()
        base_dir = Path(s.get("base_dir", "")).expanduser()
        log_path = base_dir / "garmin_data" / "log" / "quality_log.json"
        if not log_path.exists():
            return

        result  = _controller.rename_unknown_device(s, new_name.strip())
        error   = result.get("error")
        if error:
            self._app._log(f"✗ Device name update failed: {error}")
            return
        updated = result.get("updated", 0)
        if updated == 0:
            return
        self._app._log(
            f"✓ Device name set: '{new_name.strip()}' ({updated} entries updated)"
        )

        self._refresh_archive_info()

    def _archive_rename_device_by_id(self, device_id: str, current: str):
        """Naming by id (v1.7.6.9): names the device with this numeric id; nothing is assigned to
        another device. Main Thread only."""
        new_name, ok = QInputDialog.getText(
            self._app,
            "Device Name",
            f"Name for device {device_id}:",
            text="" if current == device_id else current,
        )
        if not ok or not new_name.strip():
            return

        s        = self._app._panel_settings._collect_settings()
        base_dir = Path(s.get("base_dir", "")).expanduser()
        log_path = base_dir / "garmin_data" / "log" / "quality_log.json"
        if not log_path.exists():
            return

        result = _controller.rename_device(s, device_id, new_name.strip())
        error  = result.get("error")
        if error:
            self._app._log(f"✗ Device name update failed: {error}")
            return
        updated = result.get("updated", 0)
        if updated == 0:
            return
        self._app._log(
            f"✓ Device name set: '{new_name.strip()}' for {device_id} ({updated} entries updated)"
        )
        self._refresh_archive_info()

    # ── Integrity check ────────────────────────────────────────────────────────

    def _startup_integrity_check(self):
        """Runs check_integrity() at startup (B5). Worker-safe."""
        s      = self._app._panel_settings._collect_settings()
        result = _controller.check_integrity(s)
        missing = result.get("missing_days", [])
        no_bkup = result.get("no_backup", [])
        error   = result.get("error")

        def _update():
            pc = self._app._panel_outputs
            if error:
                # Check itself failed — distinct from "checked, nothing missing".
                # Without this, a failed check silently looks identical to a clean archive.
                self._app._log(f"✗ Integrity check failed: {error}")
                pc.set_restore_button_state(False, text="Restore Data")
                return
            if not missing:
                pc.set_restore_button_state(False, text="Restore Data")
                return
            if no_bkup:
                label = f"⚠ {len(missing)} days missing, {len(no_bkup)} no backup"
            else:
                label = f"⚠ {len(missing)} days missing"
            pc.set_restore_button_state(
                True, text=label,
                command=lambda: self._on_restore_data(missing, no_bkup))

        self._app._dispatch(_update)

    # ── Restore data ───────────────────────────────────────────────────────────

    def _on_restore_data(self, missing_days: list = None, no_backup: list = None):
        """Handles Restore Data button click (B5). Main Thread only."""
        if not missing_days:
            return

        if no_backup:
            detail = "\n".join(no_backup[:10])
            if len(no_backup) > 10:
                detail += f"\n… and {len(no_backup) - 10} more"
            QMessageBox.warning(
                self._app, "Restore Data",
                f"{len(no_backup)} day(s) have no backup and cannot be restored:\n\n"
                f"{detail}\n\nThese days must be re-fetched from Garmin Connect.",
            )

        restorable = [d for d in missing_days if d not in (no_backup or [])]
        if not restorable:
            return

        answer = QMessageBox.question(
            self._app, "Restore Data",
            f"Restore {len(restorable)} day(s) from backup?\n\n"
            f"First day: {restorable[0]}\nLast day:  {restorable[-1]}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        def _do_restore():
            try:
                import garmin_backup as _backup
                result                  = _backup.restore_raw_days(restorable)
                restored                = result.get("restored", [])
                skipped_already_current = result.get("skipped_already_current", [])
                failed                  = result.get("failed", [])
                errors                  = result.get("errors", {})
                msg = f"✓ Restore complete: {len(restored)} restored"
                if skipped_already_current:
                    msg += f", {len(skipped_already_current)} already current"
                if failed:
                    msg += f", {len(failed)} failed"
                self._app._log_bg(msg)
                for date_str in failed[:10]:
                    reason = errors.get(date_str, "unknown reason")
                    self._app._log_bg(f"    ✗ {date_str}: {reason}")
                if len(failed) > 10:
                    self._app._log_bg(f"    … and {len(failed) - 10} more")
                self._app._dispatch(
                    lambda: self._app._panel_outputs.set_restore_button_state(
                        False, text="Restore Data"))
            except Exception as e:
                self._app._log_bg(f"✗ Restore failed: {e}")

        threading.Thread(target=_do_restore, daemon=True).start()

    # ── Schema migration check ─────────────────────────────────────────────────

    def _check_schema_migration(self, base_dir: str) -> bool:
        """Returns True if migration confirmed. Main Thread only."""
        summary_dir = Path(base_dir) / "garmin_data" / "summary"
        if not summary_dir.exists():
            return False
        try:
            import garmin_normalizer as normalizer
            current_version = normalizer.CURRENT_SCHEMA_VERSION
        except Exception:
            return False
        outdated = 0
        for f in summary_dir.glob("garmin_*.json"):
            try:
                import json as _json
                data = _json.loads(f.read_text(encoding="utf-8"))
                if data.get("schema_version", 0) < current_version:
                    outdated += 1
            except Exception:
                continue
        if outdated == 0:
            return False
        answer = QMessageBox.question(
            self._app, "Data Migration — Backup Required",
            f"A schema update requires rewriting {outdated} summary file(s).\n\n"
            f"Raw data files will NOT be modified.\n"
            f"Summary files will be regenerated from raw data.\n\n"
            f"Please make a backup of your data directory before continuing.\n\n"
            f"I have a backup — continue with migration?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    # ── Resting-HR repair check — RESTING-HR-REPAIR v1.7.5.7 — removable ───────

    def _check_resting_hr_repair(self, base_dir: str) -> bool:
        """Returns True if the repair was confirmed. Main Thread only."""
        # INTENTIONAL DIRECT READ — read-only pre-flight check in GUI context,
        # same category as _check_schema_migration() above. Scans raw/ and only
        # tests whether source/ files exist; nothing is written, no quality_log
        # access. The folders come from the settings (base_dir), so the check
        # does not depend on what garmin_config was imported with.
        garmin_dir = Path(base_dir) / "garmin_data"
        raw_dir    = garmin_dir / "raw"
        if not raw_dir.exists():
            return False
        try:
            import garmin_repair_resting_hr as _rr
            found = _rr.find_candidates(raw_dir=raw_dir, source_dir=garmin_dir / "source")
        except Exception:
            return False
        count = len(found["repairable"])
        if count == 0:
            return False
        no_source = len(found["no_source"])
        extra = (f"\n{no_source} more day(s) have no archived original and stay unchanged.\n"
                 if no_source else "")
        answer = QMessageBox.question(
            self._app, "Data Correction — Backup Required",
            f"{count} day(s) imported from the Garmin export have a wrong resting "
            f"heart rate (the 7-day average was stored instead of the value of the day).\n\n"
            f"The correct values are read from the archived Garmin originals (source/). "
            f"The raw and summary files of these days are rewritten; "
            f"the backups follow.\n{extra}\n"
            f"Please make a backup of your data directory before continuing.\n\n"
            f"I have a backup — correct these days?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    # ── Device repair check — DEVICE-REPAIR v1.7.6.9 — removable ───────────────

    def _check_device_repair(self, base_dir: str) -> bool:
        """Returns True if the repair was confirmed. Main Thread only."""
        # INTENTIONAL DIRECT READ — read-only pre-flight check in GUI context, same category as
        # _check_resting_hr_repair() above. Reads quality_log.json, the day files in bulk/raw and
        # the FIT originals in bulk/source; nothing is written. The folders come from the settings
        # (base_dir), so the check does not depend on what garmin_config was imported with. The
        # first run over an archive with ~1,300 such days takes a few seconds; afterwards only the
        # days that stayed unknown are looked at (and they are not offered: only "one" counts).
        garmin_dir = Path(base_dir) / "garmin_data"
        log_file   = garmin_dir / "log" / "quality_log.json"
        if not log_file.exists():
            return False
        try:
            import garmin_repair_devices as _rd
            found = _rd.find_candidates(quality_log_file=log_file,
                                        bulk_raw_dir=garmin_dir / "bulk" / "raw",
                                        bulk_source_dir=garmin_dir / "bulk" / "source")
        except Exception:
            return False
        count = len(found["one"])
        if count == 0:
            return False
        per_device = _rd.days_per_device(found["one"])
        lines = "\n".join(f"   {dev}: {n} day(s)" for dev, n in list(per_device.items())[:8])
        more = "\n   …" if len(per_device) > 8 else ""
        unknown = len(found["two"]) + len(found["no_file"]) + len(found["incomplete"])
        extra = (f"\n{unknown} more day(s) have two devices or no usable original and stay unknown.\n"
                 if unknown else "")
        answer = QMessageBox.question(
            self._app, "Device Assignment — Backup Required",
            f"{count} day(s) have no device in the quality log. The device that recorded the day "
            f"can be read from the archived Garmin export files (bulk/source):\n\n"
            f"{lines}{more}\n{extra}\n"
            f"Only days without a device are changed; existing devices stay. Only the quality log "
            f"is written (a safety copy is made first: backup/migration/quality_log_*.zip). "
            f"The devices can be named in the Archive tab afterwards.\n\n"
            f"Please make a backup of your data directory before continuing.\n\n"
            f"I have a backup — assign these devices?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    # ── Prediction repair check — PREDICTION-REPAIR v1.7.6.10 — removable ──────

    def _check_prediction_repair(self, base_dir: str) -> bool:
        """Returns True if the repair was confirmed. Main Thread only."""
        # INTENTIONAL DIRECT READ — read-only pre-flight check in GUI context, same category as
        # _check_resting_hr_repair() above. Reads the race_predictions field of every raw day (the
        # same scan of raw/ as the resting-HR check); nothing is written, no quality_log access. The
        # folder comes from the settings (base_dir), so the check does not depend on what
        # garmin_config was imported with. A day that stays untouched (differing copies, a prediction
        # of a day that has no raw file yet, no usable date) is not offered.
        garmin_dir = Path(base_dir) / "garmin_data"
        raw_dir    = garmin_dir / "raw"
        if not raw_dir.exists():
            return False
        try:
            import garmin_repair_predictions as _rp
            found = _rp.find_candidates(raw_dir=raw_dir)
        except Exception:
            return False
        n_set, n_remove = len(found["set"]), len(found["remove"])
        if n_set + n_remove == 0:
            return False
        untouched = len(found["conflict"]) + len(found["waiting"]) + len(found["undated"])
        extra = (f"\n{untouched} more day(s)/date(s) cannot be settled yet and stay as they are.\n"
                 if untouched else "")
        answer = QMessageBox.question(
            self._app, "Race Predictions — Backup Required",
            f"The race predictions of your archive are filed under the wrong day: Garmin answers with "
            f"the current prediction, and it was stored under the day that was asked for.\n\n"
            f"   {n_set} day(s) get the prediction that carries their own date\n"
            f"   {n_remove} day(s) lose a copy of another day's prediction (no prediction of their "
            f"own date is known)\n{extra}\n"
            f"Only the field race_predictions of these days is changed; the unmodified Garmin answers "
            f"stay in source/. A safety copy of raw/ and the quality log is made first "
            f"(backup/migration) and can be restored.\n\n"
            f"Please make a backup of your data directory before continuing.\n\n"
            f"I have a backup — correct these days?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    # ── Body Battery repair check — BODY-BATTERY-REPAIR v1.7.9.7 — removable ───

    def _check_body_battery_repair(self, base_dir: str) -> bool:
        """Returns True if the repair was confirmed. Main Thread only."""
        # INTENTIONAL DIRECT READ — read-only pre-flight check in GUI context, same category as
        # _check_prediction_repair() above. Reads summary/ of every day and raw/ of the days whose summary
        # lacks the three Body Battery values; nothing is written, no quality_log access. The folders come
        # from the settings (base_dir), so the check does not depend on what garmin_config was imported with.
        # The number is an upper bound: the run decides on the resolved summary (export, Personal day) and
        # leaves a day alone when another field would change as well.
        garmin_dir  = Path(base_dir) / "garmin_data"
        raw_dir     = garmin_dir / "raw"
        summary_dir = garmin_dir / "summary"
        if not raw_dir.exists():
            return False
        try:
            import garmin_repair_body_battery as _bb
            count = len(_bb.find_candidates(raw_dir=raw_dir, summary_dir=summary_dir)["repairable"])
        except Exception:
            return False
        if count == 0:
            return False
        answer = QMessageBox.question(
            self._app, "Body Battery — Backup Required",
            f"{count} day(s) of your archive lack the Body Battery day values (highest, lowest and last "
            f"level) in their summary, although the raw data hold them.\n\n"
            f"Only summary/ of these days is written; raw/ stays as it is. A day whose summary would change "
            f"in another field as well stays as it is. A safety copy of summary/ and the quality log is made "
            f"first (backup/migration) and can be restored.\n\n"
            f"Please make a backup of your data directory before continuing.\n\n"
            f"I have a backup — fill these days?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    # ── Prediction catch-up check — PREDICTION-CATCHUP v1.7.6.11.2 — removable ─

    def _check_prediction_catchup(self, base_dir: str) -> bool:
        """Returns True if the catch-up was confirmed. Main Thread only."""
        # INTENTIONAL DIRECT READ — read-only pre-flight check in GUI context, same category as
        # _check_prediction_repair() above. Reads the race_predictions field of every raw day and the
        # field_backfill_attempts counters of quality_log.json (the same two reads as the repair check and
        # the device check); nothing is written, nothing is asked from Garmin. The folders come from the
        # settings (base_dir), so the check does not depend on what garmin_config was imported with. The
        # number is an upper bound: Garmin holds predictions only from a certain date on, older days stay
        # empty and are marked once the run has asked.
        garmin_dir = Path(base_dir) / "garmin_data"
        raw_dir    = garmin_dir / "raw"
        if not raw_dir.exists():
            return False
        try:
            import garmin_catchup_predictions as _cp
            found = _cp.find_candidates(raw_dir=raw_dir, quality_log_file=garmin_dir / "log" / "quality_log.json")
        except Exception:
            return False
        count = len(found["missing"])
        if count == 0:
            return False
        calls = found["calls"]
        answer = QMessageBox.question(
            self._app, "Race Predictions — Ask Garmin",
            f"Up to {count} day(s) of your archive hold no race prediction of their own date.\n\n"
            f"Garmin can answer for a whole range at once: at most {calls} request(s) of up to one year each, "
            f"newest first (older years are only asked until Garmin holds none). Days Garmin has no prediction "
            f"for stay empty and are marked, so they are not asked again. A prediction a day already holds "
            f"is never overwritten.\n\n"
            f"Only the field race_predictions of the days that get one is changed (raw and summary files, "
            f"the backups follow); a safety copy of raw/ and the quality log is made first "
            f"(backup/migration) and can be restored. This needs the login of this sync.\n\n"
            f"Please make a backup of your data directory before continuing.\n\n"
            f"I have a backup — ask Garmin for these days?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    # ── Track migration check — TRACK-MIGRATION v1.7.6.3 — removable ───────────

    def _check_track_migration(self, base_dir: str):
        """Returns the value of GARMIN_TRACK_MIGRATION: "1" (migrate), "preview", or None (nothing to
        offer, or not now). Main Thread only."""
        # INTENTIONAL DIRECT READ — read-only pre-flight check in GUI context, same category as
        # _check_resting_hr_repair() above. Reads raw/ and looks at the file names in source/ and
        # bulk/aggregates; nothing is written, no quality_log access. The folders come from the
        # settings (base_dir), so the check does not depend on what garmin_config was imported with.
        # The scan cannot know the coverage: a day the migration will not touch is offered again at
        # every start until its export is imported (the full check runs in the collector).
        garmin_dir = Path(base_dir) / "garmin_data"
        raw_dir    = garmin_dir / "raw"
        if not raw_dir.exists():
            return None
        try:
            import garmin_track_migration as _tm
            found = _tm.pending(_tm.scan_archive(raw_dir=raw_dir, source_dir=garmin_dir / "source",
                                                 agg_dir=garmin_dir / "bulk" / "aggregates"))
        except Exception:
            return None
        count = len(found["ready"])
        if count == 0:
            return None
        waiting = len(found["waiting"])
        extra = (f"\n{waiting} more day(s) wait for the export import and stay unchanged.\n"
                 if waiting else "")
        answer = _ask_track_migration(
            self._app,
            f"{count} day(s) of your archive are still in the mixed form of the old export import "
            f"(export data stored in the folder of the Garmin API data).\n\n"
            f"They are made again from the archived Garmin originals (source/); the export data stays "
            f"in the bulk store. Summaries are made again where the export fills what the API left empty. "
            f"Days that the bulk store does not fully cover stay unchanged and are reported.\n{extra}\n"
            f"A safety copy of raw/, summary/ and the quality log is made first (backup/migration) "
            f"and can be restored. Please make a backup of your data directory as well.\n\n"
            f"\"Preview only\" reports what would change, writes nothing, and the sync does not run this time.",
        )
        return {"run": "1", "preview": "preview"}.get(answer)

    # ── Bulk rebuild check — BULK-REBUILD v1.7.6.5 — removable ─────────────────

    def _check_bulk_rebuild(self, base_dir: str):
        """Returns the value of GARMIN_BULK_REBUILD: "1" (rebuild), "preview", or None (nothing to offer,
        or not now). Main Thread only."""
        # INTENTIONAL DIRECT READ — read-only pre-flight check in GUI context, same category as
        # _check_track_migration() above. Reads the schema_version of the files in bulk/aggregates and looks
        # at the file names in bulk/source; nothing is written, no quality_log access. The folders come from
        # the settings (base_dir), so the check does not depend on what garmin_config was imported with.
        # The scan cannot know the coverage: a day the rebuild does not bring to the current number (the
        # stored day is fuller than the originals) is offered again at every start (the full check runs in
        # the collector).
        bulk_dir = Path(base_dir) / "garmin_data" / "bulk"
        agg_dir, src_dir = bulk_dir / "aggregates", bulk_dir / "source"
        if not agg_dir.is_dir() or not src_dir.is_dir():
            return None
        try:
            import re
            import garmin_bulk_writer as _bw
            current = _bw.AGG_SCHEMA_VERSION
            name_re = re.compile(r"[0-9a-f]{64}\.json")
            has_original = any(name_re.fullmatch(f.name) and f.name[:2] == sub.name
                               for sub in src_dir.iterdir() if sub.is_dir() for f in sub.iterdir())
            if not has_original:
                return None
            outdated = 0
            for f in agg_dir.glob("garmin_bulk_agg_*.json"):
                try:
                    version = json.loads(f.read_text(encoding="utf-8")).get("schema_version")
                except Exception:
                    continue
                if isinstance(version, int) and not isinstance(version, bool) and version < current:
                    outdated += 1
        except Exception:
            return None
        if outdated == 0:
            return None
        answer = _ask_bulk_rebuild(
            self._app,
            f"{outdated} day(s) of the bulk store were made by an older program version (before v1.7.6.5 the "
            f"training readiness score was not read).\n\n"
            f"They are made again from the original export files kept in bulk/source — no export is needed. "
            f"Only the daily values in bulk/aggregates, their summaries and log entries are renewed; raw/ and "
            f"the originals are not changed, and the data of the Garmin API stay in front.\n\n"
            f"No safety copy is made: the bulk store is backed up after the run, and the days can be rebuilt "
            f"again at any time.\n\n"
            f"\"Preview only\" reports what would change, writes nothing, and the sync does not run this time.",
        )
        return {"run": "1", "preview": "preview"}.get(answer)

    # ── Failed days popup ──────────────────────────────────────────────────────

    def _check_failed_days_popup(self, base_dir: str, sync_mode: str,
                                  sync_days: str, sync_from: str,
                                  sync_to: str) -> bool:
        """Returns True if user confirms refresh. Main Thread only."""
        # INTENTIONAL DIRECT READ — read-only pre-flight check in GUI context.
        # No mutation, no ownership transfer, no QUALITY_LOCK required.
        # os.replace() atomicity guarantees reader sees either the old or the
        # new complete file — never a partial write.
        # garmin_quality provides no filtered count API for this query;
        # adding one would inflate the module into a query gateway.
        # Documented exception: see REFERENCE_GARMIN.md § Documented Exceptions.
        failed_file = Path(base_dir) / "garmin_data" / "log" / "quality_log.json"
        if not failed_file.exists():
            return False
        try:
            data    = json.loads(failed_file.read_text(encoding="utf-8"))
            entries = data.get("days", [])
            if not entries:
                return False
            today     = date.today()
            yesterday = today - timedelta(days=1)
            try:
                if sync_mode == "recent":
                    start = today - timedelta(days=int(sync_days or 90))
                    end   = yesterday
                elif sync_mode == "range":
                    start = date.fromisoformat(sync_from) if sync_from \
                            else today - timedelta(days=90)
                    end   = date.fromisoformat(sync_to) if sync_to else yesterday
                else:
                    start = date.fromisoformat(entries[0]["date"]) if entries \
                            else today - timedelta(days=90)
                    end   = yesterday
            except (ValueError, KeyError):
                return False
            # A day the catch-up gave up (K2.3) is not counted: the collector no longer
            # fetches it (step 7b), so the dialog must not ask about it at every sync.
            # Same decision function as the timers (controller), no second rule text.
            import app.garmin_app_controller as _ctrl
            count = sum(
                1 for e in entries
                if e.get("quality", e.get("category", "")) == "failed"
                and start <= date.fromisoformat(e["date"]) <= end
                and not _ctrl._gave_up(e)
            )
            if count == 0:
                return False
            answer = QMessageBox.question(
                self._app, "Incomplete records found",
                f"There are incomplete records:\n\n"
                f"  {count} days in the selected range\n\n"
                f"Refresh now?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            return answer == QMessageBox.StandardButton.Yes
        except Exception:
            return False

    # ── Quality-by-date lookup (v1.7.1.7, Force-Refetch calendar) ─────────────

    def _get_quality_by_date(self, base_dir: str) -> dict:
        """Returns {date_str: quality_label} for every entry in
        quality_log.json. Read-only — same documented direct-read exception
        as _check_failed_days_popup() above (no mutation, no ownership
        transfer, no QUALITY_LOCK required; os.replace() atomicity
        guarantees the reader sees either the old or the new complete
        file). Kept as its own function rather than folded into
        _check_failed_days_popup(): that function counts failed days in a
        range, this one hands back a full per-date label map — a
        different shape, not a variant of the same query. Deliberately
        pure lookup — no dialog, no popup, no side effect of any kind, so
        nothing here can accidentally slip into a write path.
        Used by panel_outputs.py::_on_force_refetch() to color the
        calendar by quality status.

        Returns {} if the file is missing, empty, or unreadable — callers
        treat an empty dict as "no quality information available", never
        as an error.
        """
        # INTENTIONAL DIRECT READ — see _check_failed_days_popup() above for
        # the full rationale. Documented exception: see REFERENCE_GARMIN.md
        # § Documented Exceptions.
        quality_file = Path(base_dir) / "garmin_data" / "log" / "quality_log.json"
        if not quality_file.exists():
            return {}
        try:
            data    = json.loads(quality_file.read_text(encoding="utf-8"))
            entries = data.get("days", [])
            return {
                e["date"]: e.get("quality", e.get("category", "failed"))
                for e in entries
                if e.get("date")
            }
        except Exception:
            return {}

    # ── Silo-Check ────────────────────────────────────────────────────────────

    def _on_silo_check(self):
        """Starts Silo-Check in background thread. Main Thread only."""
        if self._silo_running:
            return
        if self._mirror_running:
            QMessageBox.warning(self._app, "Silo-Check",
                "Mirror import is running.\nPlease wait until it finishes.")
            return
        if self._app._is_running():
            QMessageBox.warning(self._app, "Silo-Check",
                "A Garmin sync is currently running.\nPlease wait until it finishes.")
            return
        if self._app._ctx_running:
            QMessageBox.warning(self._app, "Silo-Check",
                "Context sync is running.\nPlease wait until it finishes.")
            return
        if self._app._timer_active:
            QMessageBox.warning(self._app, "Silo-Check",
                "Background timer is active.\nStop the timer before running a silo check.")
            return

        self._silo_running = True
        self._last_silo_result = None
        self._app._dispatch(
            lambda: self._app._panel_outputs.set_silo_check_button_state(
                False, text="🔍  Checking…"))
        self._app._dispatch(
            lambda: self._app._panel_outputs.set_silo_repair_button_state(False))
        self._app._log("🔍  Silo-Check started …")

        def _do_check():
            try:
                import garmin_silo_check as _sc
                result = _sc.check_silos()
                self._last_silo_result = result
                store_lines = _personal_store_lines()

                t = result["totals"]
                c = result["counts"]
                total_findings = sum(c.values())

                lines = [
                    f"🔍  Silo-Check complete — {result['checked_at']}",
                    f"    raw={t['raw']}  summary={t['summary']}  "
                    f"source={t['source']}  export={t.get('aggregates', 0)}  "
                    f"quality_days={t['quality_days']}",
                ]
                if total_findings == 0 and not store_lines:
                    lines.append("    ✓ No inconsistencies found.")
                else:
                    if c["raw_without_quality"]:
                        lines.append(
                            f"    ⚠ #1 raw without quality_log: "
                            f"{c['raw_without_quality']} day(s) — "
                            + ", ".join(d.isoformat()
                                        for d in result["raw_without_quality"][:5])
                            + ("…" if c["raw_without_quality"] > 5 else ""))
                    if c["source_without_raw"]:
                        lines.append(
                            f"    ⚠ #3 source without raw: "
                            f"{c['source_without_raw']} day(s) — "
                            + ", ".join(d.isoformat()
                                        for d in result["source_without_raw"][:5])
                            + ("…" if c["source_without_raw"] > 5 else ""))
                    if c["summary_without_raw"]:
                        lines.append(
                            f"    ⚠ #5 summary without raw or export data: "
                            f"{c['summary_without_raw']} day(s) — "
                            + ", ".join(d.isoformat()
                                        for d in result["summary_without_raw"][:5])
                            + ("…" if c["summary_without_raw"] > 5 else ""))
                    if c["raw_without_summary"]:
                        lines.append(
                            f"    ⚠ #7 raw or export data without summary: "
                            f"{c['raw_without_summary']} day(s) — "
                            + ", ".join(d.isoformat()
                                        for d in result["raw_without_summary"][:5])
                            + ("…" if c["raw_without_summary"] > 5 else ""))
                    lost = ([(d, "intraday") for d in result.get("bulk_lost_intraday", [])]
                            + [(d, "daily values") for d in result.get("bulk_lost_aggregates", [])])
                    if lost:
                        lines.append(
                            f"    ⚠ #8 bulk files lost (marked in the quality log, missing in the store): "
                            f"{len(lost)} file(s) — "
                            + ", ".join(f"{d.isoformat()} ({what})" for d, what in lost[:5])
                            + ("…" if len(lost) > 5 else ""))
                    missing = result.get("bulk_originals_missing", [])
                    if missing:
                        lines.append(
                            f"    ⚠ #9 original export files missing (not in the store; named by an "
                            f"intraday day file or held by the backup): {len(missing)} file(s) — "
                            + ", ".join(h[:12] for h in missing[:5])
                            + ("…" if len(missing) > 5 else ""))
                    missing_json = result.get("bulk_json_originals_missing", [])
                    if missing_json:
                        lines.append(
                            f"    ⚠ #9 original export JSON files missing (held by the backup, "
                            f"not in the store): {len(missing_json)} file(s) — "
                            + ", ".join(h[:12] for h in missing_json[:5])
                            + ("…" if len(missing_json) > 5 else ""))
                    if total_findings:
                        lines.append(
                            "    → Use '🔧 Repair' to fix all findings.")
                lines.extend(store_lines)

                for line in lines:
                    self._app._log_bg(line)

                has_findings = total_findings > 0
                self._app._dispatch(
                    lambda hf=has_findings: (
                        self._app._panel_outputs.set_silo_check_button_state(
                            True, text="🔍  Silo-Check"),
                        self._app._panel_outputs.set_silo_repair_button_state(
                            hf, text="🔧  Repair"),
                    ))

            except Exception as e:
                self._app._log_bg(f"✗ Silo-Check failed: {e}")
                self._app._dispatch(
                    lambda: self._app._panel_outputs.set_silo_check_button_state(
                        True, text="🔍  Silo-Check"))
            finally:
                self._silo_running = False

        threading.Thread(target=_do_check, daemon=True).start()

    def _on_silo_repair(self):
        """Repair all silo findings. Main Thread only.
        Re-runs check_silos() first — never acts on stale findings (§9a)."""
        if self._silo_running:
            return
        if self._last_silo_result is None:
            self._app._log("✗ Silo-Repair: no check result available. Run Silo-Check first.")
            return
        if self._app._is_running() or self._app._ctx_running \
                or self._app._timer_active or self._mirror_running:
            QMessageBox.warning(self._app, "Silo-Repair",
                "A pipeline job is running.\nPlease wait until it finishes.")
            return

        self._silo_running = True
        self._app._dispatch(
            lambda: self._app._panel_outputs.set_silo_repair_button_state(
                False, text="🔧  Repairing…"))
        self._app._dispatch(
            lambda: self._app._panel_outputs.set_silo_check_button_state(False))
        self._app._log("🔧  Silo-Repair started — re-scanning first …")

        def _do_repair():
            try:
                import garmin_silo_check as _sc
                fresh = _sc.check_silos()
            except Exception as e:
                self._app._log_bg(f"✗ Silo-Repair: re-scan failed: {e}")
                self._app._dispatch(
                    lambda: (
                        self._app._panel_outputs.set_silo_repair_button_state(
                            True, text="🔧  Repair"),
                        self._app._panel_outputs.set_silo_check_button_state(True),
                    ))
                self._silo_running = False
                return

            # Repair logic lives in garmin_silo_repair.py (v1.6.5.7 —
            # extracted so it is callable without a live Qt app; see
            # KONZEPT_fehlersichtbarkeit_v2.md, Schritt 5). This method now
            # only formats the structured result for the GUI log.
            import garmin_silo_repair as _sr
            result = _sr.repair_silos(fresh)

            for item in result["items"]:
                cat, date_str, status = item["category"], item.get("date"), item["status"]
                if cat == "1":
                    if status == "backfilled":
                        self._app._log_bg(
                            f"  ✓ #1 quality_log backfilled: {item['count']} entry(ies) added")
                    else:
                        self._app._log_bg(f"  ✗ #1 repair error: {item['reason']}")
                elif cat == "3":
                    if status == "repaired":
                        self._app._log_bg(f"  ✓ #3 repaired: {date_str} ({item['label']})")
                    elif status == "skipped":
                        self._app._log_bg(
                            f"  ~ #3 skipped {date_str}: existing {item['existing']} > replay {item['new']}")
                    elif status == "no_source":
                        self._app._log_bg(f"  ✗ #3 no source file for {date_str}")
                    else:
                        self._app._log_bg(f"  ✗ #3 repair error {date_str}: {item['reason']}")
                elif cat == "5":
                    if status == "repaired":
                        self._app._log_bg(f"  ✓ #5 orphan removed: {date_str}")
                    elif status == "gone":
                        self._app._log_bg(f"  ~ #5 already gone: {date_str}")
                    else:
                        self._app._log_bg(f"  ✗ #5 repair error {date_str}: {item['reason']}")
                elif cat == "7":
                    if status == "repaired":
                        self._app._log_bg(f"  ✓ #7 summary rebuilt: {date_str}")
                    elif status == "gone":
                        self._app._log_bg(f"  ~ #7 raw gone by now: {date_str}")
                    else:
                        self._app._log_bg(f"  ✗ #7 repair error {date_str}: {item['reason']}")
                elif cat == "8":
                    what = "intraday" if item.get("kind") == "intraday" else "daily values"
                    if status == "repaired":
                        self._app._log_bg(f"  ✓ #8 restored from backup: {date_str} ({what})")
                    elif status == "present":
                        self._app._log_bg(f"  ~ #8 already back: {date_str} ({what})")
                    elif status == "no_backup":
                        self._app._log_bg(
                            f"  ✗ #8 no backup copy for {date_str} ({what}) — import the export again")
                    else:
                        self._app._log_bg(f"  ✗ #8 repair error {date_str} ({what}): {item['reason']}")
                elif cat == "9":
                    short = item["hash"][:12]
                    tag = " (JSON)" if item.get("kind") == "json" else ""
                    if status == "repaired":
                        self._app._log_bg(f"  ✓ #9 original restored from backup: {short}{tag}")
                    elif status == "present":
                        self._app._log_bg(f"  ~ #9 original already back: {short}{tag}")
                    elif status == "no_backup":
                        self._app._log_bg(
                            f"  ✗ #9 no backup copy for original {short}{tag} — import the export again")
                    else:
                        self._app._log_bg(f"  ✗ #9 repair error {short}{tag}: {item['reason']}")

            self._app._log_bg(
                f"🔧  Silo-Repair complete — {result['ok']} fixed, {result['failed']} errors")

            self._last_silo_result = None
            self._app._dispatch(lambda: (
                self._app._panel_outputs.set_silo_check_button_state(
                    True, text="🔍  Silo-Check"),
                self._app._panel_outputs.set_silo_repair_button_state(
                    False, text="🔧  Repair"),
                self._app._panel_archive._refresh_archive_info(),
            ))
            self._silo_running = False

        threading.Thread(target=_do_repair, daemon=True).start()

    # ── Mirror operation ───────────────────────────────────────────────────────

    def _on_import_mirror(self):
        """Starts Mirror Import in background thread. Main Thread only."""
        if self._mirror_running:
            return

        from PyQt6.QtWidgets import QFileDialog
        mirror_path, _ = QFileDialog.getOpenFileName(
            self._app,
            "Select Mirror Container",
            "",
            "GLA Container (*.gla);;All Files (*)",
        )
        if not mirror_path:
            return

        s        = self._app._panel_settings._collect_settings()
        base_dir = Path(s.get("base_dir", "")).expanduser()

        if self._app._is_running():
            QMessageBox.warning(self._app, "Import from Mirror",
                "A Garmin sync is currently running.\nPlease wait until it finishes.")
            return
        if self._app._ctx_running:
            QMessageBox.warning(self._app, "Import from Mirror",
                "Context sync is running.\nPlease wait until it finishes.")
            return

        # ── Password dialog — always manual for import ─────────────────────
        dlg = PasswordConfirmDialog(
            parent      = self,
            title       = "Mirror Password",
            heading     = "Mirror Container Password",
            description = (
                "Enter the password for the mirror container.\n"
                "This password protects data in transit (USB, NAS, cloud folder)."
            ),
            mode        = "unlock",
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        password = dlg.get_result()

        # ── Dry-run: delta analysis before confirmation ────────────────────
        try:
            import garmin_import_mirror as _importer
            dry = _importer.run_import_mirror(
                mirror_path=Path(mirror_path),
                base_dir=base_dir,
                password=password,
                dry_run=True,
            )
        except Exception as e:
            QMessageBox.critical(self._app, "Import from Mirror",
                                 f"Dry-run failed:\n{e}")
            return

        if not dry.get("ok"):
            cause = dry.get("error", "Unknown cause — check log for details.")
            QMessageBox.critical(self._app, "Import from Mirror",
                f"Could not read mirror data:\n{cause}")
            return

        ver_warn = dry.get("version_warning", "")

        msg = _import_preview_text(dry)
        if ver_warn:
            msg += f"\n\n⚠ {ver_warn}"
        msg += "\n\nProceed?"

        answer = QMessageBox.question(
            self._app, "Import from Mirror", msg,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        # ── Pause timer, run import ────────────────────────────────────────
        timer_was_active = self._app._timer_active
        if self._app._timer_active:
            self._app._log("⏱  Background timer paused for mirror import.")
            self._app._timer_stop.set()
            self._app._timer_active = False
            self._app._dispatch(self._app._panel_timer._timer_update_btn)

        self._mirror_running = True
        self._app._log("📥  Import from Mirror started …")

        def _do_import():
            try:
                import garmin_import_mirror as _imp
                result = _imp.run_import_mirror(
                    mirror_path=Path(mirror_path),
                    base_dir=base_dir,
                    password=password,
                    dry_run=False,
                    progress=lambda text: self._app._log_bg("    " + text.strip()),
                )
                if result.get("error"):
                    # Hard-stop failure — nothing was processed at all.
                    self._app._log_bg(f"✗ Mirror import failed: {result['error']}")
                else:
                    # Ran (fully or partially) — the prefix of the text shows ✓ or ⚠
                    # instead of always ✓ even when errors occurred.
                    self._app._log_bg(_import_result_text(result))
            except Exception as e:
                self._app._log_bg(f"✗ Mirror import failed: {e}")
            finally:
                self._mirror_running = False
                self._app._dispatch(lambda: (
                    self._app._panel_archive._refresh_archive_info(),
                    self._app._panel_timer._timer_resume_after_sync(timer_was_active),
                ))

        threading.Thread(target=_do_import, daemon=True).start()

    def _on_mirror(self):
        """Starts mirror operation in background thread (C4/C5). Main Thread only."""
        if self._mirror_running:
            return
        s            = self._app._panel_settings._collect_settings()
        mirror_path  = s.get("mirror_dir", "").strip()
        if not mirror_path:
            QMessageBox.warning(self._app, "Export to Mirror",
                                "No mirror target configured.")
            return
        base_dir = Path(s.get("base_dir", "")).expanduser()

        if self._app._is_running():
            QMessageBox.warning(self._app, "Export to Mirror",
                "A Garmin sync is currently running.\nPlease wait until it finishes.")
            return
        if self._app._timer_active:
            QMessageBox.warning(self._app, "Export to Mirror",
                "Background timer is active.\nStop the timer before mirroring.")
            return
        if self._app._ctx_running:
            QMessageBox.warning(self._app, "Export to Mirror",
                "Context sync is running.\nPlease wait until it finishes.")
            return

        # ── Password: always prompt — no WCM caching ──────────────────────────
        dlg = PasswordConfirmDialog(
            parent      = self,
            title       = "Mirror Password",
            heading     = "Mirror Container Password",
            description = (
                "Enter the password for the mirror container.\n"
                "This password protects data in transit (USB, NAS, cloud folder)."
            ),
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        password = dlg.get_result()

        self._mirror_running = True
        self._app._log("🔁  Data Mirror started …")

        def _do_mirror():
            try:
                import garmin_mirror as _mirror
                # v1.7.6.2: a mirror takes minutes with the bulk store; lines of progress go to the log
                result = _mirror.run_mirror(
                    base_dir, Path(mirror_path), password,
                    progress=lambda text: self._app._log_bg("    " + text.strip()))
                msg = (
                    f"✓ Mirror complete: {result.get('files_packed', 0)} files packed"
                )
                if result.get("errors"):
                    msg += f", {result['errors']} errors"
                self._app._log_bg(msg)
            except Exception as e:
                self._app._log_bg(f"✗ Mirror failed: {e}")
            finally:
                self._mirror_running = False

        threading.Thread(target=_do_mirror, daemon=True).start()
