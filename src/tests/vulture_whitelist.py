# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
vulture_whitelist.py — Garmin Local Archive
Known false positives for check_vulture.py, filtered AFTER the Vulture run —
NOT fed to Vulture as a scan path. Vulture's own whitelist mechanism
matches by name only, with no way to scope an entry to one file. Scoping
by (file, name) here means a generic attribute name (e.g. "alignment")
only gets suppressed where it's a confirmed false positive, not wherever
else that name shows up in the repo.

Vulture cannot see PyQt6 slot/signal wiring, MCP tool-handler registration,
openpyxl style-attribute writes, or anything else reached only by name or
decorator rather than a direct call — those show up as "unused" even
though they are load-bearing.

Empty until the first real check_vulture.py run — build this from actual
findings, not preemptively.

Format: {(file, name): "reason"} — file exactly as Vulture reports it
(relative to src/, same path separator it printed — Windows backslashes).
Keep entries narrow: one (file, name) pair per confirmed false positive,
with a reason a future reader can verify without re-deriving it.
"""

VULTURE_WHITELIST: dict[tuple[str, str], str] = {
    # ── Fake-module registration for embedded standalone packages ──────────
    # types.ModuleType(...) with __path__/__package__ set manually so
    # `import <pkg>` resolves inside the frozen/standalone build. Read by
    # Python's import machinery, not by visible attribute access.
    ("clients\\mcp_server.py", "__path__"): "fake-module registration (embedded package import)",
    ("clients\\mcp_server.py", "__package__"): "fake-module registration (embedded package import)",
    ("garmin_app_standalone.py", "__path__"): "fake-module registration (embedded package import)",
    ("garmin_app_standalone.py", "__package__"): "fake-module registration (embedded package import)",
    ("layouts\\dash_plotter_html_complex.py", "__path__"): "fake-module registration (embedded package import)",
    ("layouts\\dash_plotter_html_complex.py", "__package__"): "fake-module registration (embedded package import)",
    ("scheduler\\daily_update.py", "__path__"): "fake-module registration (embedded package import)",
    ("scheduler\\daily_update.py", "__package__"): "fake-module registration (embedded package import)",

    # ── Qt event handlers ────────────────────────────────────────────────
    # Called by Qt's own event dispatch, never directly from our code —
    # either a def override or an instance attribute assignment
    # (label.mousePressEvent = lambda e: ...).
    ("app\\dialog_force_refetch.py", "mousePressEvent"): "Qt event handler, called by Qt dispatch",
    ("app\\panel_outputs.py", "mousePressEvent"): "Qt event handler, called by Qt dispatch",
    ("app\\panel_settings.py", "mousePressEvent"): "Qt event handler, called by Qt dispatch",
    ("garmin_app_base.py", "mousePressEvent"): "Qt event handler, called by Qt dispatch",

    # ── openpyxl write-only style attributes ────────────────────────────
    # openpyxl reads these internally when saving the workbook; no
    # visible read access in our own code.
    ("layouts\\dash_plotter_excel.py", "alignment"): "openpyxl Cell style, write-only attribute",
    ("layouts\\dash_plotter_excel.py", "border"): "openpyxl Cell style, write-only attribute",
    ("layouts\\dash_plotter_excel.py", "number_format"): "openpyxl Cell style, write-only attribute",
    ("layouts\\dash_plotter_excel.py", "freeze_panes"): "openpyxl Worksheet style, write-only attribute",
    ("layouts\\dash_plotter_excel.py", "solidFill"): "openpyxl Chart style, write-only attribute",

    # ── Third-party object attributes, write-only from our side ─────────
    ("clients\\mcp_sql.py", "row_factory"): "sqlite3.Connection API, read internally by the C module",

    # ── Called only from compiler/, which is excluded from this scan ────
    ("layouts\\dash_layout_html.py", "get_plotly_sha256"): "called only from compiler/build_all.py (excluded, build-only)",
    ("layouts\\dash_layout_html.py", "get_plotly_cdn"): "called only from compiler/build_all.py (excluded, build-only)",
    ("layouts\\dash_layout_html.py", "get_plotly_version"): "called only from compiler/build_all.py (excluded, build-only)",

    # ── Confirmed test-only by design (documented in the code itself) ───
    # See app/panel_outputs.py comment above _on_context_sync_done(): kept
    # as a delegate for signature reasons, only ever called directly from
    # tests/test_qt_app.py::TestPanelOutputs.
    ("app\\panel_outputs.py", "_on_context_sync_done"): "documented test-only delegate (see comment at definition)",

    # ── MCP tools: invoked externally via the MCP protocol by name, never
    # directly from our own Python code ──────────────────────────────────
    ("clients\\mcp_server.py", "refresh_cache"): "@mcp.tool(), invoked externally via MCP protocol",

    # ── Test-only by design, no runtime call path exists ────────────────
    # Schema is already reloaded fresh at every app start (module import);
    # self-healing (garmin_collector.py::_run_self_healing) runs once right
    # after that, so it never needs to force a second reload. The app is
    # started/closed once per day, not kept open across a schema edit, so
    # there is no runtime scenario that needs this. Only exercised by
    # tests/test_local.py (F6 fail-closed test).
    ("garmin\\garmin_validator.py", "reload_schema"): "test-only by design, no runtime reload path (see docstring)",

    # ── v1.7.6 bulk import: ScanStats fields ─────────────────────────────
    # ScanStats is a dataclass of counters. Vulture sees every `stats.x += 1` as a
    # definition and the field as never read. The fields are read as dict keys:
    # garmin_bulk_import puts dataclasses.asdict(scan_stats) into the result of the import and
    # format_summary() reads scan.get("fit_seen") etc.; the tests read the fields directly.
    ("garmin\\garmin_bulk_export_scanner.py", "fit_seen"): "ScanStats counter, read via dataclasses.asdict -> summary['scan'] (not by attribute)",
    ("garmin\\garmin_bulk_export_scanner.py", "fit_yielded"): "ScanStats counter, read via dataclasses.asdict -> summary['scan'] (not by attribute)",
    ("garmin\\garmin_bulk_export_scanner.py", "duplicates"): "ScanStats counter, read via dataclasses.asdict -> summary['scan'] (not by attribute)",
    ("garmin\\garmin_bulk_export_scanner.py", "oversize"): "ScanStats counter, read via dataclasses.asdict -> summary['scan'] (not by attribute)",
    ("garmin\\garmin_bulk_export_scanner.py", "unreadable_entries"): "ScanStats counter, read via dataclasses.asdict -> summary['scan'] (not by attribute)",
    ("garmin\\garmin_bulk_export_scanner.py", "zips_opened"): "ScanStats counter, read via dataclasses.asdict -> summary['scan'] (not by attribute)",
    ("garmin\\garmin_bulk_export_scanner.py", "zips_unreadable"): "ScanStats counter, read via dataclasses.asdict -> summary['scan'] (not by attribute)",
    ("garmin\\garmin_bulk_export_scanner.py", "too_deep"): "ScanStats counter, read via dataclasses.asdict -> summary['scan'] (not by attribute)",
    ("garmin\\garmin_bulk_export_scanner.py", "ignored"): "ScanStats counter, read via dataclasses.asdict -> summary['scan'] (not by attribute)",

    # ── v1.7.6 bulk import: SampleCollector / RunStats ───────────────────
    # finish(): documented in its docstring as "for tests and small inputs"; the import
    # itself uses iter_days() so that only one day is in memory at a time. About 30 test calls.
    ("garmin\\garmin_bulk_normalizer.py", "finish"): "test-only by design (docstring: for tests and small inputs); the import uses iter_days()",
    # RunStats counters of dropped samples. They are computed from the per-file counters
    # (file_samples(), tested there) and handed out in RunStats; the import does not print them
    # yet. Measured on the real export on 2026-10-17: before_first_full 0, no_timestamp 1,
    # zero_heart_rate 9566, no_heart_rate 1207630 (records of other values, no loss).
    ("garmin\\garmin_bulk_normalizer.py", "before_first_full"): "RunStats counter of dropped samples, not reported yet (0 on the real export); tested through file_samples()",
    ("garmin\\garmin_bulk_normalizer.py", "no_timestamp"): "RunStats counter of dropped samples, not reported yet (1 on the real export); tested through file_samples()",
    ("garmin\\garmin_bulk_normalizer.py", "no_heart_rate"): "RunStats counter (records without heart rate), read by the tests, not reported yet",
    ("garmin\\garmin_bulk_normalizer.py", "zero_heart_rate"): "RunStats counter of dropped samples (9566 on the real export), read by the tests, not reported yet",

    # ── v1.7.6.3 migration: safety copy listing ──────────────────────────
    # The only caller is the command line tool support-tools/archive-maintenance/restore_migration_snapshot.py
    # (--list and the choice of the oldest copy); support-tools/ is not part of the vulture scan.
    ("garmin\\garmin_migration_snapshot.py", "list_snapshots"): "called by support-tools/archive-maintenance/restore_migration_snapshot.py (not scanned); tested in test_migration_snapshot",

    # ── v1.7.6.4 documentation viewer ────────────────────────────────────
    # The Close button of DocViewerDialog is kept on the dialog so that the tests can click it
    # (TestDocViewerDialog.test_close_button_closes_the_window); production only connects it.
    ("app\\dialog_docs.py", "_close_btn"): "button kept as an attribute for the tests (clicked in test_close_button_closes_the_window); production only connects its signal",

    # ── v1.7.8 diary ─────────────────────────────────────────────────────
    # Accessors that only the tests of the tab and of its dialogs read (the production code reads the widgets directly).
    ("app\\dialog_diary_history.py", "error_text"): "accessor of the error line of the dialog, read by the tests (tests/test_diary_panel.py)",
    ("app\\dialog_diary_manage.py", "error_text"): "accessor of the error line of the dialog, read by the tests (tests/test_diary_panel.py)",
    ("app\\panel_diary.py", "is_marked"): "accessor of the calendar dots, read by the tests (tests/test_diary_panel.py)",
    ("app\\panel_diary.py", "selected_date"): "accessor of the day shown, read by the tests (tests/test_diary_panel.py)",
    # Public recovery function of the sole writer of diary_data/: it rebuilds a lost field list from the key
    # snapshots of the days. No button of the tab calls it yet (the restore from the backup comes first, and the
    # refusal texts name recover_master as the way when a copy does not fit); a person can call it from a console.
    ("diary\\diary_writer.py", "recover_master"): "public recovery function, tested in tests/test_diary.py, named in the refusal texts; no button of the tab calls it yet",
    # The state of the export switch at import (v1.7.8.1), tested in tests/test_basics.py; the MCP server registers the
    # diary tools with MCP_DIARY_ENABLED (used), the export and the cache sync read both switches fresh with
    # read_diary_optin(), so nothing reads this constant yet.
    ("garmin\\garmin_config.py", "MCP_DIARY_EXPORT_ENABLED"): "state of the export switch at import, tested in tests/test_basics.py; the export reads the switch fresh",
    # ── PERSONAL-UNWIRED (v1.7.9.x): public functions of the Personal API line that no production code calls yet ──
    # State at the end of block P6 (2026-12-20): the key mask, the run and the force flow are wired; the nine entries below are
    # API or constants that no program code calls (tests, the selection script or later blocks use them). A silo repair of
    # the Personal store is not built (P4d-3, option C); read_counter_copy stays until a caller exists or the function goes (open).
    # Each entry is tested by the file named in its reason. REMOVE each entry when its caller exists
    # (TODO_personal_api.md, P6.9): `grep PERSONAL-UNWIRED`. check_vulture.py does not report a stale whitelist entry,
    # so an entry that stays would hide real dead code later.
    ("garmin\\garmin_personal_key.py", "load_key"): "PERSONAL-UNWIRED: the thin wrapper of get_key_status; the run reads the key through get_key_status, the key mask through key_info, tested in tests/test_personal_key.py",
    ("garmin\\garmin_personal_key.py", "expiry_warning"): "PERSONAL-UNWIRED: tested API; the key mask works out its expiry hint from key_info and nothing calls this one, tested in tests/test_personal_key.py",
    ("app\\key_status.py", "STATES"): "PERSONAL-UNWIRED: the five states of describe() (P6d-2), tested in tests/test_key_status.py",
    ("garmin\\garmin_personal_adapter.py", "device_ids"): "PERSONAL-UNWIRED: the device list as a partial source (P1.8); no caller yet, the device table is not decided there, tested in tests/test_personal_adapter.py",
    ("garmin\\garmin_backup_personal.py", "read_counter_copy"): "PERSONAL-UNWIRED: the reader a silo repair of the Personal store would use (not built, P4d-3 option C; caller open), tested in tests/test_backup_personal.py",
    ("garmin\\garmin_personal_api.py", "fetch_range"): "PERSONAL-UNWIRED: part of the access API, no caller in the app yet (the day run asks range endpoints one day at a time with fetch_day), tested in tests/test_personal_api.py",
    ("garmin\\garmin_redact.py", "clear_secrets"): "PERSONAL-UNWIRED: API without a caller: the counterpart of register_secret, tested in tests/test_redact.py",
    ("garmin\\build_variant.py", "REQUIREMENTS_BY_VARIANT"): "PERSONAL-UNWIRED: read by compiler/select_variant.py when the file runs as a script and by tests/test_variant.py; no program code reads it (P6a)",
    ("garmin\\garmin_personal_lock.py", "LOCK_STATES"): "PERSONAL-UNWIRED: the four state words of the lock, tested in tests/test_personal_lock.py; the callers (run_personal, commit) compare the words busy and held directly",
}
