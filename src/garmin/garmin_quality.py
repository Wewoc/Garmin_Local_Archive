#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
garmin_quality.py

State Owner — sole authority over quality_log.json.

Responsibilities:
  - Load and save quality_log.json (exclusively — no other module writes it)
  - Assess data quality from a raw dict (in-memory, no file IO)
  - Upsert day entries with attempts tracking (v1.5.7: high/standard/failed)
  - Backfill quality log from existing raw/ files (one-time, on first run)
  - Determine and persist first_day
  - Scan raw/ for newly discovered failed quality files
  - Clean archive before first_day (dry run + delete)
  - Manage device names on quality_log entries (set_unknown_device_name)
    and the derived device_table.json (save_device_table)
  - Give days without a device_id the id found in their kept files
    (record_device_from_files, v1.7.6.9: device_id + device_source, never
    overwrites, caller saves) and name a device by its id (set_device_name,
    caller saves)
  - Mark days whose content was corrected in place so the MCP cache re-reads
    them (touch_last_checked — sets last_checked only, caller saves)
  - Set the label of one field on given days after its content was corrected
    in place (record_field_labels, v1.7.6.10 — only entry["fields"][field],
    caller saves)
  - Mark days as asked for one field and answered empty (record_field_given_up,
    v1.7.6.11.2 — only entry["field_backfill_attempts"][field], caller saves)
  - Count the times Garmin answered a day clearly with "nothing" and decide whether
    a day is still caught up (record_empty_answer, reset_empty_answers,
    should_catch_up, empty_answer_count, v1.7.9.0 — only entry["empty_answers"],
    caller saves)
  - Decide whether a recheck flag still counts (recheck_is_open, v1.7.9.1 — pure,
    reads only the entry and the retry window, never saves)
  - Mark days whose heart-rate series are in the bulk store
    (record_bulk_intraday — sets entry["bulk"]["intraday"] and last_checked,
    caller saves); make good a missing mark (unmarked_bulk_days looks,
    catch_up_bulk_intraday marks, caller saves)
  - Mark days that are in the personal store (record_personal_days, v1.7.9.3 —
    sets only entry["personal"] and last_checked of a day with an entry, never
    creates an entry, caller saves)
  - Create the entry of a day that only the personal store holds
    (record_personal_entries, v1.7.9.4 — source "personal", never changes an
    existing entry, caller saves)
  - Make good a missing personal mark (unmarked_personal_days looks,
    catch_up_personal_days marks, P4d-1 — caller saves)

All other modules receive quality data as a plain dict parameter — they
never read or write quality_log.json directly.

Implementation is split across garmin/quality/ sub-modules:
  _io.py     — Load, Save, Checksum, Defective log, save_device_table
  _assess.py — assess_quality (high/standard/failed), assess_quality_fields
  _scan.py   — get_low_quality_dates, _backfill_quality_log
  _maint.py  — QUALITY_RANK, _upsert_quality, _set_first_day,
               set_unknown_device_name, touch_last_checked, record_bulk_intraday,
               unmarked_bulk_days, catch_up_bulk_intraday, record_bulk_aggregates,
               catch_up_bulk_aggregates, record_personal_days, record_personal_entries,
               unmarked_personal_days, catch_up_personal_days,
               empty_answer_count, should_catch_up,
               record_empty_answer, reset_empty_answers, recheck_is_open
  _stats.py  — get_archive_stats

This facade re-exports all public symbols — callers remain unchanged.
"""

import threading

# ── Re-exports from sub-modules ───────────────────────────────────────────────
# sys.path contains garmin/ directly, so quality/ is importable as a package
# with flat-style imports (same pattern as context/, maps/, dashboards/).

from quality._io import (
    _load_quality_log,
    _save_quality_log,
    save_device_table,
    _save_defective_log,
    _compute_checksum,
    _compute_checksum_legacy,
    _parse_device_date,
    _safe_get,
)

from quality._assess import (
    assess_quality,
    assess_quality_fields,
    KNOWN_FIELDS,
)

from quality._fieldhash import (
    compare_source_fields,
)

from quality._scan import (
    get_low_quality_dates,
    _backfill_quality_log,
)

from quality._maint import (
    QUALITY_RANK,
    is_downgrade,
    _upsert_quality,
    _set_first_day,
    record_attempt,
    record_bulk_intraday,
    record_bulk_aggregates,
    catch_up_bulk_intraday,
    catch_up_bulk_aggregates,
    record_personal_days,
    record_personal_entries,
    catch_up_personal_days,
    record_field_backfill_failure,
    record_field_backfill_failures,
    record_device_from_files,
    record_field_labels,
    record_field_given_up,
    empty_answer_count,
    should_catch_up,
    recheck_is_open,
    record_empty_answer,
    reset_empty_answers,
    set_device_name,
    set_unknown_device_name,
    touch_last_checked,
    unmarked_bulk_days,
    unmarked_personal_days,
)

from quality._stats import (
    get_archive_stats,
)

# ── QUALITY_LOCK — defined here, not in sub-modules ──────────────────────────
# All callers (garmin_collector, garmin_app_controller) import this from
# garmin_quality directly. Sub-modules never acquire it — that is the
# orchestrator's responsibility.

QUALITY_LOCK = threading.Lock()
