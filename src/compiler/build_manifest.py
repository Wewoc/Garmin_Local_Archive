#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
build_manifest.py

Single source of truth for all build lists shared between build.py and
build_standalone.py. Add new modules here — both builds pick them up
automatically.

No imports, no side effects — data, plus one small pure function: hidden_imports(variant, target),
which puts the hidden-import list of a variant together (v1.7.9.8, P7.2).
"""

# ── Shared scripts (all modules except entry points) ──────────────────────────
# Add new modules here. Both Target 2 and Target 3 include these.

SHARED_SCRIPTS = [
    # app layer
    "app/__init__.py",
    "app/dialogs.py",
    "app/_client_loader.py",
    "app/a_only_guard.py",
    "app/key_status.py",
    "app/archive_env.py",
    "app/key_mask.py",
    "app/key_mask_wiring.py",
    "app/outputs/force_refetch_personal.py",
    "app/dialog_force_refetch.py",
    "app/dialog_chat_history.py",
    "app/dialog_context_check.py",
    "app/dialog_docs.py",              # v1.7.6.4 documentation viewer
    "app/dialog_diary_field.py",       # DIARY v1.7.8 — REMOVABLE ("Create field" dialog)
    "app/dialog_diary_manage.py",      # DIARY v1.7.8 — REMOVABLE ("Manage fields" dialog)
    "app/dialog_diary_history.py",     # DIARY v1.7.8 — REMOVABLE ("History" dialog)
    "app/diary_entry_editor.py",       # DIARY v1.7.8 — REMOVABLE (entry boxes of a field)
    # app/popups/ — extracted panel_outputs.py popups (Codereview v1.7.0.1).
    # Listed after app/__init__.py above, so prepare_scripts_dir()'s
    # per-entry dst.parent.mkdir(exist_ok=True) (no parents=True) always
    # finds scripts/app/ already created by the time it reaches these.
    "app/popups/__init__.py",
    "app/popups/_dashboard_build.py",
    "app/popups/capability_scan.py",
    "app/popups/dashboard_create.py",
    "app/popups/custom_dashboard.py",
    "app/popups/encrypted_dashboards.py",
    "app/popups/export_data.py",       # v1.7.4 Export Layer
    "app/popups/health_summary.py",    # v1.7.9.11 Health Summary PDF
    "app/popups/_export_build.py",     # v1.7.4 Export Layer
    "app/popups/export_scan.py",       # EXPORT-SCAN v1.7.7 — removable
    "app/popups/_export_scan_model.py", # EXPORT-SCAN v1.7.7 — removable
    "app/popups/_export_scan_units.py", # EXPORT-SCAN v1.7.7 — removable
    # app/outputs/ — extracted panel_outputs.py feature blocks (v1.7.3.1).
    # Same dst.parent.mkdir(exist_ok=True) ordering concern as app/popups/
    # above — listed after app/__init__.py so scripts/app/ already exists.
    "app/outputs/__init__.py",
    "app/outputs/output_helpers.py",
    "app/outputs/bulk_import.py",
    "app/outputs/force_refetch.py",
    "app/outputs/context_check.py",
    "app/outputs/dashboards.py",
    "app/outputs/context_sync.py",
    "app/outputs/sync.py",
    "app/outputs/export_auto.py",       # v1.7.4 Export Layer, Baustein 17
    "app/garmin_app_settings.py",
    "app/garmin_dashboard_presets.py",
    "app/garmin_app_controller.py",
    "app/panel_settings.py",
    "app/panel_connection.py",
    "app/panel_archive.py",
    "app/panel_timer.py",
    "app/panel_outputs.py",
    "app/panel_home.py",
    "app/panel_chat.py",
    "app/panel_mcp.py",
    "app/panel_diary.py",              # DIARY v1.7.8 — REMOVABLE (Tab "Diary")
    # app base
    "version.py",
    "garmin_app_base.py",
    "theme.py",
    "crash_handler.py",
    "qwebengine_hardening.py",
    "frozen_paths.py",
    "log_utils.py",
    "date_utils.py",
    "process_status.py",
    "updater.py",
    # garmin pipeline
    "garmin/__init__.py",
    "garmin/garmin_config.py",
    "garmin/garmin_utils.py",
    "garmin/build_variant.py",         # v1.7.9.7 — which variant (A garminconnect, B Personal API) this tree is, and the one check a_only_notice (P6a, P6b-1); in garmin/ so that the collector process finds it
    "garmin/atomic_io.py",             # v1.7.8.2 — the one atomic-write helper (Block 8), leaf node; in garmin/ so that a script in garmin/ finds it
    "garmin/garmin_api.py",
    "garmin/garmin_security.py",
    "garmin/garmin_personal_key.py",   # v1.7.9.2 — the encrypted Personal API key store (P1a)
    "garmin/garmin_personal_api.py",   # v1.7.9.2 — the Personal API access module (P1b)
    "garmin/garmin_personal_adapter.py",   # v1.7.9.2 — the adapter from Personal API answers into the raw day (P1c)
    "garmin/garmin_density.py",            # v1.7.9.4 — the measure of content and the rule "more content wins" (P3a)
    "garmin/garmin_personal_writer.py",    # v1.7.9.3 — the Personal store, sole writer of personal/ (P2a)
    "garmin/garmin_personal_run.py",       # v1.7.9.3 — the Personal run: which days to fetch (P2c-1)
    "garmin/garmin_personal_day.py",       # v1.7.9.3 — the Personal run: one day, fetch + judge + store (P2c-2a)
    "garmin/garmin_personal_orchestrator.py",  # v1.7.9.3 — the Personal run: days, connect, loop, finish step, exit code (P2c-2b-2, P3c-2c)
    "garmin/garmin_personal_finish.py",    # v1.7.9.4 — after the Personal run: summary, entry and mark of the Personal days (P3c-2b)
    "garmin/garmin_personal_force.py",     # v1.7.9.6 — the Personal Force-Refetch: preview, commit, finish (P5c-1, P5c-2b)
    "garmin/garmin_personal_lock.py",      # v1.7.9.7 — the lock against two runs that write the Personal store (P6c-1)
    "garmin/garmin_session_log.py",        # v1.7.9.7 — the session log file of one run: start, close, copy to log/fail, clean-up per prefix (P6e-1)
    "garmin/garmin_personal_entry.py",     # v1.7.9.7 — the entry point of the Personal run: console, session log, run_personal, exit code (P6e-1)
    "garmin/garmin_personal_force_run.py", # v1.7.9.7 — the flow of the Personal Force-Refetch: access, session log, lines, stop, fixed texts (P6f-1)
    "garmin/garmin_validator.py",
    "garmin/garmin_normalizer.py",
    "garmin/garmin_quality.py",
    "garmin/quality/__init__.py",
    "garmin/quality/_io.py",
    "garmin/quality/_assess.py",
    "garmin/quality/_fieldhash.py",
    "garmin/quality/_scan.py",
    "garmin/quality/_maint.py",
    "garmin/quality/_stats.py",
    "garmin/garmin_redact.py",
    "garmin/garmin_sync.py",
    "garmin/garmin_import.py",
    "garmin/garmin_bulk_fit_reader.py",
    "garmin/garmin_bulk_export_scanner.py",
    "garmin/garmin_bulk_normalizer.py",
    "garmin/garmin_bulk_writer.py",
    "garmin/garmin_bulk_import.py",
    "garmin/garmin_bulk_json_import.py",
    "garmin/garmin_bulk_rebuild.py",
    "garmin/garmin_writer.py",
    "garmin/garmin_collector.py",
    "garmin/garmin_api_capability.py",
    "garmin/garmin_backup.py",
    "garmin/garmin_mirror.py",
    "garmin/garmin_container.py",
    "garmin/garmin_import_mirror.py",
    "garmin/garmin_source_quality.py",
    "garmin/garmin_source_writer.py",
    "garmin/garmin_merge.py",
    "garmin/garmin_backup_source.py",
    "garmin/garmin_backup_common.py",
    "garmin/garmin_backup_bulk.py",
    "garmin/garmin_backup_personal.py",    # v1.7.9.5 — backup of the Personal store, sole owner of backup/personal/ (P4a)
    "garmin/garmin_force_refetch.py",
    "garmin/garmin_silo_check.py",
    "garmin/garmin_silo_repair.py",
    "garmin/garmin_repair_resting_hr.py",  # RESTING-HR-REPAIR v1.7.5.7 — removable
    "garmin/garmin_repair_devices.py",     # DEVICE-REPAIR v1.7.6.9 — removable
    "garmin/garmin_repair_predictions.py", # PREDICTION-REPAIR v1.7.6.10 — removable
    "garmin/garmin_catchup_predictions.py", # PREDICTION-CATCHUP v1.7.6.11.2 — removable
    "garmin/garmin_repair_body_battery.py", # BODY-BATTERY-REPAIR v1.7.9.7 — removable
    "garmin/garmin_export_scan.py",        # EXPORT-SCAN v1.7.7 — removable
    "garmin/garmin_export_scan_fit.py",    # EXPORT-SCAN v1.7.7 — removable
    "garmin/garmin_export_scan_day.py",    # EXPORT-SCAN v1.7.7 — removable
    "garmin/garmin_track_migration.py",    # TRACK-MIGRATION v1.7.6.3
    "garmin/garmin_migration_snapshot.py", # TRACK-MIGRATION v1.7.6.3
    "garmin/garmin_live_fetch.py",
    "garmin/garmin_extended_anaysis.py",
    # clients (external tool/service integrations — e.g. Ollama, the MCP
    # server; flat imports like garmin/ and app/, no relative imports
    # inside the package, no sys.modules registration needed)
    "clients/__init__.py",
    "clients/ollama_client.py",
    "clients/magnitude_client.py",
    "clients/mcp_server.py",
    "clients/mcp_field_registry.py",
    "clients/mcp_query_common.py",
    "clients/mcp_health.py",
    "clients/mcp_context.py",
    "clients/mcp_server_gui.py",
    "clients/mcp_sql.py",
    "clients/mcp_update.py",
    "clients/mcp_stats.py",
    "clients/mcp_diary.py",            # DIARY v1.7.8.1 — REMOVABLE (the three diary tools; imported only with "Diary in MCP" on)
    "clients/chat_session_store.py",
    "clients/cloud_credential_store.py",
    # v1.7.2 — In-App Chat: MCP tool-calling, Cloud LLM connector
    "clients/mcp_client.py",
    "clients/mcp_process.py",
    "clients/mcp_tool_chat.py",
    "clients/openai_tool_schema.py",
    "clients/cloud_llm_client.py",
    "clients/cloud_llm_anthropic.py",
    "clients/cloud_llm_openai.py",
    "clients/cloud_tool_chat.py",
    # maps (routing only)
    "maps/__init__.py",
    "maps/health_map.py",
    "maps/garmin_health_map.py",
    "maps/gateway_map.py",
    "maps/context_map.py",
    "maps/weather_map.py",
    "maps/pollen_map.py",
    "maps/brightsky_map.py",
    "maps/airquality_map.py",
    "maps/metadata_map.py",
    "maps/mcp_map.py",
    "maps/_context_io.py",   # v1.7.1.11 — shared summary/raw read helpers
                              # for the four *_map.py resolvers above
    # context pipeline
    "context/__init__.py",
    "context/context_collector.py",
    "context/context_api.py",
    "context/context_writer.py",
    "context/weather_plugin.py",
    "context/pollen_plugin.py",
    "context/brightsky_plugin.py",
    "context/airquality_plugin.py",
    "context/context_silo_check.py",   # v1.7.2.3 — Context Archive Integrity Check
    "context/context_silo_repair.py",  # v1.7.2.3 — Context Archive Integrity Check
    # diary (Tagebuch)
    "diary/__init__.py",               # DIARY v1.7.8 — REMOVABLE (package skeleton, Baustein 0)
    "diary/diary_catalog.py",          # DIARY v1.7.8 — REMOVABLE (Set 1 catalogue)
    "diary/diary_model.py",            # DIARY v1.7.8 — REMOVABLE (pure checks)
    "diary/diary_reader.py",           # DIARY v1.7.8 — REMOVABLE (read only)
    "diary/diary_writer.py",           # DIARY v1.7.8 — REMOVABLE (sole writer of diary_data/)
    "diary/diary_backup.py",           # DIARY v1.7.8 — REMOVABLE (backup of diary_data/, sole writer of garmin_data/backup/diary/)
    "maps/diary_map.py",               # DIARY v1.7.8 — REMOVABLE (read-only broker of the diary, not registered in gateway_map)
    # dashboards (specialists + runner)
    "dashboards/__init__.py",
    "dashboards/dash_runner.py",
    "dashboards/timeseries_garmin_html-xls_dash.py",
    "dashboards/health_garmin_html-json_dash.py",
    "dashboards/overview_garmin_xls_dash.py",
    "dashboards/health_garmin-weather-pollen_html-xls_dash.py",
    "dashboards/sleep_recovery_context_dash.py",
    "dashboards/sleep_garmin_html-xls_dash.py",
    "dashboards/explorer_garmin-context_html_dash.py",
    "dashboards/heatmap_garmin_html_dash.py",
    "dashboards/live_tracking_html_dash.py",
    "dashboards/custom_dash_builder.py",
    "dashboards/health_summary_report.py",   # v1.7.9.11, not a *_dash.py on purpose
    # exports (adapters + runner) — Export Layer, v1.7.4
    "exports/__init__.py",
    "exports/export_common.py",
    "exports/export_runner.py",
    "exports/export_adapters/__init__.py",
    "exports/export_adapters/json_adapter.py",
    "exports/export_adapters/csv_adapter.py",
    "exports/export_adapters/influxdb_adapter.py",
    # layouts (plotters + passive resources)
    "layouts/__init__.py",
    "layouts/dash_layout.py",
    "layouts/dash_layout_html.py",
    "layouts/dash_plotter_html.py",
    "layouts/dash_plotter_html_complex.py",
    "layouts/dash_plotter_html_mobile.py",
    "layouts/dash_plotter_excel.py",
    "layouts/dash_plotter_json.py",
    "layouts/dash_prompt_templates.py",
    "layouts/reference_ranges.py",
    "layouts/dash_autosize.py",
    "layouts/dash_intraday.py",        # DIARY v1.7.8.1 — shared intraday shaping (Sleep + Explorer)
    "layouts/dash_diary.py",           # DIARY v1.7.8.1 — REMOVABLE (text of a diary day, presence rows)
    "layouts/garmin_mobile_landing.py",
    "layouts/report_pdf.py",           # v1.7.9.11 Health Summary PDF
    "layouts/dash_encryptor.py",
    # render sub-package (one module per layout type)
    "layouts/render/__init__.py",
    "layouts/render/recovery_context.py",
    "layouts/render/sleep.py",
    "layouts/render/explorer.py",
    "layouts/render/intraday_block.py",   # v1.7.8.1 — day view shared by sleep.py and explorer.py
    "layouts/render/heatmap.py",
    "layouts/render/live.py",
]
# Target 2 (build.py): entry point + shared scripts
SCRIPTS = ["garmin_app.py"] + SHARED_SCRIPTS

# Target 3 (build_standalone.py): shared scripts embedded as data
EMBEDDED_SCRIPTS = SHARED_SCRIPTS

# Target 3: all scripts (entry points + shared)
ALL_SCRIPTS = ["garmin_app.py", "garmin_app_standalone.py", "daily_update.py"] + SHARED_SCRIPTS

# ── Signature checks ──────────────────────────────────────────────────────────
# Shared signatures — applied to both builds.
# Entry-point signatures are added per-build in each build script.

SCRIPT_SIGNATURES_BASE = {
    "app/garmin_app_settings.py": ["def load_settings", "def save_settings", "def load_password", "def save_password"],
    "app/garmin_dashboard_presets.py": ["def load_presets", "def save_preset", "def delete_preset"],
    "dashboards/health_summary_report.py": ["def build", "def available_metrics", "def cut_custom"],
    "dashboards/custom_dash_builder.py": ["def build_ad_hoc_specialist", "def list_available_fields"],
    "garmin/build_variant.py": ["def is_personal_variant", "def a_only_notice", "def asset_suffix"],   # v1.7.9.7 (P6a, P6b-1)
    "app/garmin_app_controller.py": ["def build_env_dict", "def check_connection", "def timer_run_repair", "def check_integrity", "def timer_run_source_backfill", "def timer_run_steps_backfill", "def timer_run_bulk_field_backfill"],
    "app/panel_settings.py":    ["class PanelSettings"],
    "app/panel_connection.py":  ["class PanelConnection"],
    "app/panel_archive.py":     ["class PanelArchive"],
    "app/panel_timer.py":       ["class PanelTimer"],
    "app/dialogs.py":           ["class PasswordConfirmDialog"],
    "app/_client_loader.py":    ["def _load_client_module"],
    "app/a_only_guard.py":      ["def blocked", "def route"],
    "app/key_status.py":        ["def describe", "def expiry_from_choice"],
    "app/archive_env.py":       ["def apply_base_dir"],
    "app/key_mask.py":          ["class KeyMask"],
    "app/key_mask_wiring.py":   ["def make_key_mask"],
    "app/outputs/force_refetch_personal.py": ["def run_personal_force_refetch"],
    "app/dialog_chat_history.py": ["class ChatHistoryDialog"],
    "app/dialog_context_check.py": ["class ContextCheckResultDialog", "class ContextCoordinateFixDialog"],
    "app/dialog_docs.py":       ["class DocViewerDialog"],   # v1.7.6.4
    "app/dialog_diary_field.py": ["class DiaryFieldDialog", "def describe_failure"],   # DIARY v1.7.8 — REMOVABLE
    "app/dialog_diary_manage.py": ["class DiaryManageDialog"],   # DIARY v1.7.8 — REMOVABLE
    "app/dialog_diary_history.py": ["class DiaryHistoryDialog", "def describe_state"],   # DIARY v1.7.8 — REMOVABLE
    "app/diary_entry_editor.py": ["class EntryEditor", "def parse_number"],   # DIARY v1.7.8 — REMOVABLE
    "app/panel_outputs.py":     ["class PanelOutputs"],
    "app/popups/capability_scan.py": ["def open_popup"],
    "app/popups/dashboard_create.py": ["def open_popup"],
    "app/popups/custom_dashboard.py": ["def open_popup"],
    "app/popups/encrypted_dashboards.py": ["def open_popup"],
    "app/popups/_dashboard_build.py": ["def run_dashboards", "def run_encrypted"],
    "app/popups/export_data.py": ["def open_popup"],
    "app/popups/health_summary.py": ["def open_popup"],
    "app/popups/_export_build.py": ["def run_export"],
    "app/popups/export_scan.py": ["def open_window", "class ExportScanWindow"],  # EXPORT-SCAN v1.7.7 — removable
    "app/popups/_export_scan_model.py": ["def build_tree", "def build_table", "def build_chart_html"],  # EXPORT-SCAN v1.7.7 — removable
    "app/popups/_export_scan_units.py": ["def unit_of", "NAME_RULES", "EXPLICIT"],  # EXPORT-SCAN v1.7.7 — removable
    "exports/export_common.py": ["def collect"],
    "exports/export_runner.py": ["def scan", "def build"],
    "exports/export_adapters/json_adapter.py": ["def build"],
    "exports/export_adapters/csv_adapter.py": ["def build"],
    "exports/export_adapters/influxdb_adapter.py": ["def build"],
    "app/outputs/output_helpers.py": [
        "def open_data_folder", "def copy_last_error_log",
        "def open_local_config", "def create_task_scheduler_xml",
    ],
    "app/outputs/bulk_import.py": ["def run_import"],
    "app/outputs/force_refetch.py": ["def on_force_refetch"],
    "app/outputs/context_check.py": ["def on_context_check"],
    "app/outputs/dashboards.py": ["def run_all_dashboards"],
    "app/outputs/context_sync.py": [
        "def run_context_sync", "def stop_context_sync", "def on_context_sync_done",
    ],
    "app/outputs/sync.py": ["def run_collector", "def run_live_fetch"],
    "app/outputs/export_auto.py": ["def run_export_auto"],
    "layouts/dash_encryptor.py": ["def encrypt_html"],
    "layouts/dash_autosize.py": ["def compute_autosize_bounds", "def autosize_note"],
    "layouts/dash_intraday.py": ["INTRADAY_FIELDS", "def intraday_by_date", "def build_intraday"],
    "layouts/dash_diary.py":    ["def format_day", "def presence_rows", "def build_payload"],   # DIARY v1.7.8.1 — REMOVABLE
    "app/panel_home.py":        ["class PanelHome"],
    "context/brightsky_plugin.py": ["FETCH_ADAPTER", "AGGREGATION_MAP"],
    "maps/brightsky_map.py":       ["def get", "def list_fields"],
    "garmin/garmin_api.py":        ["def login", "def fetch_raw"],
    "garmin/garmin_merge.py":      ["def merge_field"],
    "garmin/quality/_fieldhash.py": ["def compare_source_fields"],
    "garmin/garmin_collector.py":  ["def main", "def _fetch_and_assess", "def run_import", "def _run_schema_migration", "def _run_backup_refresh","def _run_source_backfill", "def _run_steps_backfill", "def run_capability_scan", "def _run_resting_hr_repair", "def _run_device_repair", "def _run_prediction_repair", "def _run_prediction_catchup", "def _run_track_migration", "def _run_bulk_import", "def _mark_bulk_days", "def _apply_bulk_marks", "def _run_bulk_mark_catch_up", "def _run_bulk_backup", "def _run_personal_backup", "def _finish_aggregates", "def _apply_aggregates", "def _run_bulk_rebuild", "def _raw_for_comparison"],  # "def _run_resting_hr_repair": RESTING-HR-REPAIR v1.7.5.7 — removable
    "garmin/garmin_api_capability.py": ["def load_config", "def save_config", "def build_args"],
    "garmin/garmin_import.py":     ["def load_bulk", "def parse_day", "def load_bulk_with_entries", "def detect_kind",
                                    "def days_from_originals", "def build_inventory"],
    "garmin/garmin_bulk_fit_reader.py": ["def parse_fit", "class FitFile", "class FitFormatError"],
    "garmin/garmin_bulk_export_scanner.py": ["def iter_fit_files", "class ScanStats"],
    "garmin/garmin_bulk_normalizer.py": ["def plan_days", "class BoundaryPlan", "class DayPlan", "def complete_timestamp",
                                         "def file_samples", "class SampleCollector", "def has_window"],
    "garmin/garmin_bulk_writer.py": ["def write_day", "def day_status", "def list_days", "def store_original", "def original_present",
                                       "def write_aggregates", "def aggregates_status", "def read_aggregates", "def load_aggregates", "def list_aggregate_days",
                                       "def store_original_json", "def original_json_present",
                                       "def import_day_file", "def describe_container_path", "def list_originals"],
    "garmin/garmin_bulk_import.py": ["def run_intraday_import", "def format_summary"],
    "garmin/garmin_bulk_json_import.py": ["def run_aggregates_import", "def format_summary", "def entry_hashes", "def day_window",
                                          "def store_day", "def empty_summary", "def inventory_lines", "def compare_day", "def comparison_lines"],
    "garmin/garmin_bulk_rebuild.py": ["def run_aggregates_rebuild", "def format_summary"],
    "garmin/garmin_quality.py":    ["from quality._maint import", "QUALITY_LOCK", "record_bulk_intraday", "unmarked_bulk_days", "catch_up_bulk_intraday",
                                   "record_bulk_aggregates", "catch_up_bulk_aggregates", "record_personal_days",
                                   "record_personal_entries"],
    "garmin/garmin_config.py":     ["GARMIN_EMAIL"],
    "garmin/garmin_security.py":   ["def read_token_json", "def save_token_json", "def save_token"],
    "garmin/garmin_personal_key.py": ["def store_key", "def load_key", "def get_key_status", "def key_info"],  # v1.7.9.2; key_info v1.7.9.7 (P6d-0)
    "garmin/garmin_personal_api.py": ["def connect", "def fetch_day", "def fetch_range"],      # v1.7.9.2 (P1b)
    "garmin/garmin_personal_adapter.py": ["def build_raw", "def device_ids"],                  # v1.7.9.2 (P1c)
    "garmin/garmin_density.py": ["def value_count", "def real_value_count", "def richer", "def merge_sides"],  # v1.7.9.4 (P3a)
    "garmin/garmin_personal_writer.py": ["def write_day", "def load_day", "def load_source", "def list_days", "def list_source_days",
                                         "def load_empty_answers", "def record_empty_answer", "def reset_empty_answer",
                                         "def import_day_file", "def import_empty_answers", "def describe_container_path",
                                         "def force_write_day", "def restore_personal_day_file", "def day_file_path", "def lock_path"],  # v1.7.9.3 (P2a, P2c-1), v1.7.9.5 (P4b), v1.7.9.6 (P5a, P5b)
    "garmin/garmin_personal_run.py": ["def select_days"],                                                                # v1.7.9.3 (P2c-1)
    "garmin/garmin_personal_day.py": ["def fetch_answers", "def process_day"],                                           # v1.7.9.3 (P2c-2a)
    "garmin/garmin_personal_force.py": ["def preview", "def commit", "def finish_days"],                                                                  # v1.7.9.6 (P5c-1, P5c-2b)
    "garmin/garmin_personal_lock.py": ["def try_lock", "class PersonalLock"],                                                           # v1.7.9.7 (P6c-1)
    "garmin/garmin_personal_orchestrator.py": ["def run_personal", "def call_budget"],                                                      # v1.7.9.3 (P2c-2b-2)
    "garmin/garmin_session_log.py": ["def start", "class SessionLog"],                                                      # v1.7.9.7 (P6e-1)
    "garmin/garmin_personal_entry.py": ["def main"],                                                                         # v1.7.9.7 (P6e-1)
    "garmin/garmin_personal_force_run.py": ["def run_preview", "def run_commit"],                                          # v1.7.9.7 (P6f-1)
    "garmin/garmin_personal_finish.py": ["def day_files", "def log_is_usable", "def apply_personal"],                    # v1.7.9.4 (P3c-2b)
    "garmin/garmin_normalizer.py": ["def normalize", "def summarize", "def own_day_prediction"],
    "garmin/garmin_validator.py":  ["def validate", "def reload_schema", "def current_version"],
    "garmin/garmin_writer.py":     ["def write_day", "def read_raw", "def read_summary", "def rebuild_summary", "def resolve_preview", "def restore_day_files", "def day_winners"],
    "context/airquality_plugin.py": ["AGGREGATION_MAP", "CHUNK_DAYS"],
    "maps/airquality_map.py":       ["def get", "def list_fields"],
    "garmin/garmin_sync.py":       ["def get_local_dates", "def resolve_date_range"],
    "garmin/garmin_backup.py":     ["def backup_raw", "def backup_quality_log", "def restore_quality_log", "def check_raw_integrity",
                                    "def check_raw_stale_backups", "def refresh_raw_backups"],
    "garmin/garmin_mirror.py":     ["def run_mirror", "def is_reachable"],
    "garmin/garmin_container.py":  ["def lock", "def unlock_meta", "def fulfill_order", "def is_container", "def list_files", "def report_progress"],
    "garmin/garmin_import_mirror.py": ["def run_import_mirror", "def detect_source"],
    "garmin/garmin_source_quality.py": ["def assess_source", "def compare_source"],
    "garmin/garmin_source_writer.py": ["def write_source", "def update_log"],
    "garmin/garmin_backup_source.py": ["def backup_source", "def backfill_source", "def check_source_backfill_needed",
                                       "def check_source_stale_backups", "def refresh_source_backups"],
    "garmin/garmin_backup_common.py": ["class BackupKind", "def backup_file", "def consolidate_months", "def backfill",
                                       "def check_backfill_needed", "def find_outdated", "def check_stale", "def refresh",
                                       "def zip_index", "def zip_contains", "def is_dated_object", "def is_json_object",
                                       "def read_copy"],
    "garmin/garmin_backup_bulk.py":   ["def backup_all", "def backup_originals", "def day_kinds",
                                       "def read_day_copy", "def read_original_copy"],
    "garmin/garmin_backup_personal.py": ["def backup_all", "def backup_counter", "def day_kinds",
                                         "def read_day_copy", "def read_counter_copy"],                  # v1.7.9.5 (P4a)
    "garmin/garmin_force_refetch.py": ["def snapshot_source", "def restore_snapshot", "def snapshot_personal", "def restore_personal",
                                       "def snapshot_summary", "def restore_summary"],
    "garmin/garmin_silo_check.py":    ["def check_silos"],
    "garmin/garmin_silo_repair.py":   ["def repair_silos"],
    "garmin/garmin_repair_resting_hr.py": ["def find_candidates", "def repair_resting_hr"],  # RESTING-HR-REPAIR v1.7.5.7 — removable
    "garmin/garmin_repair_devices.py": ["def find_candidates", "def repair_devices"],  # DEVICE-REPAIR v1.7.6.9 — removable
    "garmin/garmin_repair_predictions.py": ["def find_candidates", "def repair_predictions"],  # PREDICTION-REPAIR v1.7.6.10 — removable
    "garmin/garmin_catchup_predictions.py": ["def find_candidates", "def catch_up"],  # PREDICTION-CATCHUP v1.7.6.11.2 — removable
    "garmin/garmin_repair_body_battery.py": ["def find_candidates", "def repair_body_battery"],  # BODY-BATTERY-REPAIR v1.7.9.7 — removable
    "garmin/garmin_export_scan.py": ["def scan", "def scan_field", "def read_values", "def read_rows", "def values_supported", "def read_windows", "def format_report", "def write_report", "def classify"],  # EXPORT-SCAN v1.7.7 — removable
    "garmin/garmin_export_scan_fit.py": ["def scan_fit"],  # EXPORT-SCAN v1.7.7 — removable
    "garmin/garmin_export_scan_day.py": ["def prepare", "def read_day", "def candidates"],  # EXPORT-SCAN v1.7.7 — removable
    "garmin/garmin_track_migration.py": ["def import_sections", "def classify_day", "def scan_archive", "def pending", "def plan_migration", "def format_plan", "def run_migration", "def format_result"],  # TRACK-MIGRATION v1.7.6.3
    "garmin/garmin_migration_snapshot.py": ["def create_snapshot", "def verify_snapshot", "def list_snapshots", "def restore_snapshot"],  # TRACK-MIGRATION v1.7.6.3
    "context/context_silo_check.py":  ["def check_context_archive"],
    "context/context_silo_repair.py": ["def fix_coordinates"],
    "diary/diary_catalog.py": ["CATALOG", "def definition"],                                          # DIARY v1.7.8 — REMOVABLE
    "diary/diary_model.py":   ["def check_definition", "def check_entries", "def valid_date"],        # DIARY v1.7.8 — REMOVABLE
    "diary/diary_reader.py":  ["def read_master", "def read_day", "def list_days"],                   # DIARY v1.7.8 — REMOVABLE
    "diary/diary_writer.py":  ["def save_day", "def create_user_field", "def recover_master"],        # DIARY v1.7.8 — REMOVABLE
    "diary/diary_backup.py":  ["def backup_day", "def backup_all", "def check"],                      # DIARY v1.7.8 — REMOVABLE
    "maps/diary_map.py":      ["def list_fields", "def get_day", "def get_presence"],                 # DIARY v1.7.8 — REMOVABLE
    "garmin/garmin_live_fetch.py":    ["def fetch_live"],
    "layouts/report_pdf.py": ["def write", "def render"],
    "layouts/garmin_mobile_landing.py": ["def write_index_html", "def ensure_index_html"],
    "layouts/render/recovery_context.py": ["def render", "def _render_recovery_context"],
    "layouts/render/sleep.py":            ["def render", "def _render_sleep"],
    "layouts/render/explorer.py":         ["def render", "def _render_explorer"],
    "layouts/render/intraday_block.py":   ["def build_block", "def json_for_script"],
    "layouts/render/live.py":             ["def render"],
    "crash_handler.py": ["def install"],
    "qwebengine_hardening.py": ["def harden"],
    "frozen_paths.py": ["def scripts_root", "def add_to_path", "def doc_path", "def is_t3_standalone", "def is_t2_standard"],
    "log_utils.py": ["def with_timestamp"],
    "date_utils.py": ["def date_range"],
    "garmin/atomic_io.py": ["def write_atomic", "def write_atomic_stream", "def write_tmp", "def replace_with_retry", "def remove_quietly"],  # v1.7.8.2
    "process_status.py": ["def is_mcp_running", "def write_lock", "def clear_lock", "def is_running", "def get_pid"],
    "updater.py": ["def release_names", "def resolve_release_asset", "def prepare_update"],
    "garmin/garmin_redact.py": ["def redact"],
    "app/panel_chat.py": ["class PanelChat"],
    "app/panel_mcp.py": ["class PanelMcp"],
    "app/panel_diary.py": ["class PanelDiary", "class DiaryCalendar", "class DiaryFieldRow"],   # DIARY v1.7.8 — REMOVABLE
    "clients/ollama_client.py": ["def chat", "def list_models", "def is_reachable"],
    "clients/magnitude_client.py": ["def chat_stream", "def chat_with_tools", "def list_models", "def is_reachable"],
    "clients/mcp_server.py": ["def main"],
    "clients/mcp_field_registry.py": ["FIELD_UNITS", "HEALTH_FIELD_ALIASES"],
    "clients/mcp_query_common.py": ["def _route_query", "def _enrich_with_units"],
    "clients/mcp_health.py": ["def query_health"],
    "clients/mcp_context.py": ["def query_context"],
    "clients/mcp_server_gui.py": ["def run_gui"],
    "clients/mcp_sql.py": ["def init_db", "def get_connection"],
    "clients/mcp_update.py": ["def sync_all"],
    "clients/mcp_stats.py": ["def baselines", "def anomalies", "def gaps"],
    "clients/mcp_diary.py": ["def list_diary_fields", "def query_diary", "def search_diary_notes"],   # DIARY v1.7.8.1 — REMOVABLE
    "clients/chat_session_store.py": ["def list_sessions", "def save_session", "def load_session"],
    "clients/cloud_credential_store.py": ["def get_api_key", "def store_api_key"],
    "clients/mcp_client.py": ["def is_reachable", "def list_tools", "def call_tool"],
    "clients/mcp_process.py": ["def start", "def stop", "def is_running"],
    "clients/mcp_tool_chat.py": ["def converse"],
    "clients/openai_tool_schema.py": ["def to_openai_style_tools"],
    "clients/cloud_llm_client.py": ["def chat", "def chat_with_tools", "def chat_stream", "def chat_stream_with_tools"],
    "clients/cloud_llm_anthropic.py": ["def chat", "def chat_with_tools", "def chat_stream", "def chat_stream_with_tools"],
    "clients/cloud_llm_openai.py": ["def chat", "def chat_with_tools", "def chat_stream", "def chat_stream_with_tools"],
    "clients/cloud_tool_chat.py": ["def converse", "def converse_stream"],
    "theme.py": ["ACTIVE_THEME", "_THEMES"],
}
# ── Docs ──────────────────────────────────────────────────────────────────────

DOCS = ["README.md", "README_APP.md", "MAINTENANCE.md", "SETUP.md"]

INFO_INCLUDE = {"README.md", "README_APP.md", "daily_update_task.xml",
                "QUICKSTART.txt", "USER_GUIDE.txt",
                "README_EXPORT_SCAN.md"}        # EXPORT-SCAN v1.7.7 — removable (the Help button of the Export Scan window)

# ── Required non-Python files (must be present alongside scripts) ─────────────
# Paths relative to garmin/ — build scripts prepend the folder.

# Each entry: (subfolder, filename) — subfolder relative to project root.
# Generic structure (v1.6.0.4.4+) — was a flat list assuming garmin/ for all
# entries; plotly.min.js lives under layouts/, not garmin/, so the tuple form
# is required. Both build.py and build_standalone.py iterate this generically.
REQUIRED_DATA_FILES = [
    ("garmin",  "garmin_dataformat.json"),
    ("layouts", "plotly.min.js"),
]


# ── Build venv (PyInstaller build isolation, garmin_collector-3_experiment,
# Baustein 27) ──────────────────────────────────────────────────────────────
# Fixed, shared location — deliberately OUTSIDE any project copy (this repo,
# test2/, test3/, test4/, garmin_collector-*_work/, ...) so every copy on
# this machine builds against the exact same isolated Python environment
# instead of each needing its own multi-hundred-MB copy of PyQt6 etc., and
# so that packages installed globally for a DIFFERENT, unrelated project on
# this machine (e.g. torch/pandas/scipy, installed for a document/OCR tool)
# can never again be swept into a GLA PyInstaller build the way they were
# here — see PROTOKOLL_experiment.md, Baustein 26, for the >8 GB T3 ZIP and
# the ~3 GB T2 EXE this caused. Plain string, not a Path object — this
# module stays import-free by design (see module docstring above); build.py
# and build_standalone.py wrap it in Path() themselves. Replaces the old
# RUNTIME_DEPS list (removed here) — build.py/build_standalone.py now
# install the venv straight from requirements.txt (the actually-maintained,
# complete dependency list) instead of a second, narrower, drift-prone copy.
BUILD_VENV_DIR = r"D:\Garmin\.venv_gla"
# v1.7.9.8 (P7.2): variant B (Personal API) builds in its own venv next to it, installed from
# requirements-personal.txt, so that garminconnect cannot get into a B build.
BUILD_VENV_SUFFIX_B = "_b"


# ── Hidden imports (PyInstaller --hidden-import, both targets) ────────────────
# COMMON: needed by the GUI build (T2, Python required on target). T2 = COMMON
# only.
# T3_EXTRA: additional modules only T3 (fully embedded, no Python on target)
# needs PyInstaller to detect. T3 = COMMON + T3_EXTRA.

HIDDEN_IMPORTS_COMMON = [
    "openpyxl",
    "openpyxl.cell._writer",
    "tkinter.filedialog",
    "tkinter.messagebox",
    "tkinter.ttk",
    "tkinter.scrolledtext",
    "garminconnect",
    "curl_cffi",
    "curl_cffi.requests",
    "ua_generator",
    "keyring",
    "keyring.backends",
    "keyring.backends.Windows",
    "cryptography.hazmat.primitives.kdf.pbkdf2",
    "cryptography.hazmat.primitives.kdf.hkdf",
    "cryptography.hazmat.primitives.ciphers.aead",
    "cryptography.hazmat.primitives.hmac",
    "cryptography.hazmat.primitives.hashes",
    "PyQt6.QtNetwork",
    # MCP client + Cloud LLM SDKs (v1.7.2, moved here post-v1.7.2 review,
    # garmin_collector-3_experiment) — clients/mcp_client.py,
    # clients/cloud_llm_anthropic.py and clients/cloud_llm_openai.py are
    # loose scripts run inside garmin_app.exe (T2) itself, same as every
    # other clients/ module. T2 is a PyInstaller --onefile build: its
    # embedded interpreter has NO "normal site-packages" a loose script
    # could fall back on at runtime — only what PyInstaller's own Analysis
    # phase (or this list) actually bundles is present. Confirmed missing
    # via a real T2 run (garmin_collector-3_experiment): mcp_client.py's
    # own `import httpx` raised ModuleNotFoundError inside the chat panel.
    # Only the MCP *client*-side chain is listed here (verified against
    # mcp/client/streamable_http.py and mcp/client/session.py — the latter
    # lazy-imports jsonschema at line ~430) — the server-side ASGI chain
    # (uvicorn/starlette/sse_starlette/pydantic_settings/jwt/multipart/
    # win32api/win32con, plus mcp.server.fastmcp itself) stays in
    # HIDDEN_IMPORTS_T3_EXTRA below: only T3.3 (mcp_server.exe) runs an
    # actual MCP server, T2's chat panel only ever connects as a client.
    "mcp",
    "anyio",
    "httpx",
    "httpx_sse",
    "jsonschema",
    "pydantic",
    "typing_extensions",
    "typing_inspection",
    "anthropic",
    "openai",
    # sqlite3 (v1.7.6 fix, found in a real T2 sync): the automatic export loads
    # exports/export_runner.py inside the GUI process (app/outputs/export_auto.py); the runner imports
    # mcp_update -> mcp_sql -> sqlite3. The scripts are loose files PyInstaller does not analyse, so a T2
    # EXE without these two answered "No module named 'sqlite3'" and wrote no export. T3 gets them from
    # here too (T3 = COMMON + T3_EXTRA); they used to be listed in T3_EXTRA only.
    "sqlite3",
    "_sqlite3",
]

HIDDEN_IMPORTS_T3_EXTRA = [
    "openpyxl.styles",
    "openpyxl.chart",
    "openpyxl.utils",
    "cryptography",
    "cryptography.hazmat.primitives",
    "cryptography.hazmat.backends",
    "cryptography.exceptions",
    "requests",
    "lxml",
    "lxml.etree",
    # v1.7.6 bulk import: standard-library modules the garmin_bulk_* scripts need. The scripts under
    # garmin/ are loose files PyInstaller does not analyse; array, bisect and dataclasses are imported
    # by no other part of the app, tempfile only inside a function of garmin_app_base.py. Listed here
    # (like sqlite3 in HIDDEN_IMPORTS_COMMON) so they are in the frozen T3 process. T2 runs the collector with the Python
    # of the target machine. Pinned in tests/test_build_output.py.
    "array",
    "bisect",
    "dataclasses",
    "tempfile",
    # MCP server-only SDK chain (v1.7 Teil e) — T3.3 (mcp_server.exe) only.
    # The client-side chain (mcp, anyio, httpx, httpx_sse, jsonschema,
    # pydantic, typing_extensions, typing_inspection, anthropic, openai)
    # moved to HIDDEN_IMPORTS_COMMON above (post-v1.7.2 review,
    # garmin_collector-3_experiment) once it turned out T2 needs it too —
    # see the comment there for the client/server split rationale.
    "mcp.server.fastmcp",
    "pydantic_settings",
    "jwt",
    "multipart",
    "win32api",
    "win32con",
    "sse_starlette",
    "starlette",
    "uvicorn",
]

# ── Variant B (v1.7.9.8, P7.2) ────────────────────────────────────────────────
# A_ONLY: the entries of COMMON that only the garminconnect path of variant A needs; a B build leaves them out.
HIDDEN_IMPORTS_A_ONLY = ["garminconnect", "curl_cffi", "curl_cffi.requests", "ua_generator"]
# B_ADD: what a B build must name itself. requests is imported by clients/ollama_client.py and
# garmin/garmin_personal_api.py (loose scripts PyInstaller does not analyse); in T2 of variant A it comes in
# through garminconnect.
HIDDEN_IMPORTS_B_ADD = ["requests"]


def hidden_imports(variant: str, target: str) -> list:
    """The hidden imports of one build. variant "A" or "B", target "t2" or "t3"; anything else raises ValueError
    (a build of an unknown variant must not quietly be built as A). Each name once, A exactly as before v1.7.9.8."""
    if variant not in ("A", "B") or target not in ("t2", "t3"):
        raise ValueError(f"unknown build: variant {variant!r}, target {target!r}")
    names = list(HIDDEN_IMPORTS_COMMON)
    if variant == "B":
        names = [n for n in names if n not in HIDDEN_IMPORTS_A_ONLY] + HIDDEN_IMPORTS_B_ADD
    if target == "t3":
        names += HIDDEN_IMPORTS_T3_EXTRA
    return list(dict.fromkeys(names))
