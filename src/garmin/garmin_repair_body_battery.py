#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
garmin_repair_body_battery.py

BODY-BATTERY-REPAIR v1.7.9.7 — REMOVABLE.

One-time repair of the Body Battery day values of days whose summary lacks them although the raw day holds them.
Measured on a real archive: for eight whole months the API answered with a Body Battery list of six points
without a level ([timestamp, None]) and no series in `stress`, while `user_summary` and `stats` held the day
aggregates (bodyBatteryHighestValue, bodyBatteryLowestValue, bodyBatteryMostRecentValue). Until v1.7.9.7
summarize() read the three values only from a series, so body_battery_max, body_battery_min and body_battery_end
of these days are empty in summary/. Since v1.7.9.7 (P6.10b, B2) summarize() takes them from the aggregates when
the day has no usable series; this module makes the days that are already archived good. The schema number stays
5 (decision D7): a raise would rewrite every summary and stop the daily run of variant B.

Detection (content only, no marker in the quality log):
  - the summary of the day holds none of the three fields as a number, and
  - summarize() of the raw day gives at least one of them as a number.
  A repaired day carries the values, so a second run finds nothing. find_candidates() reads the raw day alone (no
  export, no Personal day) and is therefore an upper bound; the run decides per day on the resolved summary.

What is changed per day — only the file summary/garmin_<date>.json, and only the three fields. The new summary is
the one write_summary_only() writes (raw day plus the export's values plus the Personal day, resolved as
everywhere). Before it is written it is compared with the stored one: any field other than the three that would
change makes the day "differs" — reported in the log and the result, never written, never silent. Raw files are
never touched.

Delegation, nothing is written here directly (Sole-Write-Authority):
  summary/     → garmin_writer.write_summary_only (atomic, resolved), read back afterwards: a day that is still
                 empty after the write counts as failed
  safety copy  → garmin_migration_snapshot.create_snapshot(stores=("summary", "quality_log")) BEFORE the lock:
                 no copy, no write. The way back is restore_snapshot() of that ZIP. A first look that writes
                 nothing comes before it: without a day that will be written no copy is made, so a day that stays
                 "differs" does not leave a new ZIP behind on every run.
  quality log  → garmin_quality.touch_last_checked + _save_quality_log, under one continuous QUALITY_LOCK hold;
                 every day is marked and the log saved right before its summary is written (the MCP cache reads a
                 day again only when its last_checked changed, and in T1/T2 "Stop" kills the process: no written
                 day may be left unmarked), then once more after the loop with the normal backup trigger. A day
                 whose write then fails keeps the mark, it is only read again
The caller must not hold QUALITY_LOCK (it is not re-entrant). No API call, no login. A failing day never stops
the loop; a quality log that cannot be saved does: no day is written without its saved mark.

Known limits: the Body Battery curve (body_battery_series) of these days stays empty: the raw day holds only
timestamps without levels, there is nothing to rebuild. Variant B does not run this repair (it does not run any
repair of the archive).

Public API:
  find_candidates(raw_dir=None, summary_dir=None) -> dict
        — read-only: {"repairable": [...], "unusable": [...]} (ISO dates, sorted)
  repair_body_battery(dry_run=False, should_stop=None, quality_data=None) -> dict

REMOVAL LIST (everything that belongs to this repair carries the marker
"BODY-BATTERY-REPAIR v1.7.9.7" — grep for it):
  - this file and tests/test_repair_body_battery.py
  - compiler/build_manifest.py: file list entry + SCRIPT_SIGNATURES_BASE entry
  - run_tests.ps1 and tests/conftest.py: the test file entry
  - later steps of the same repair: garmin_collector.py (the section "Body-Battery repair", the step in main()
    and the environment variable GARMIN_BODY_BATTERY_REPAIR), app/panel_archive.py (_check_body_battery_repair),
    app/outputs/sync.py (the lines that set the variable), scheduler/daily_update.py (the hint), the matching
    tests, and the docs sections of this repair (CHANGELOG entries stay as history)
  What stays: garmin_quality.touch_last_checked (generic), garmin_writer.write_summary_only and the aggregate
  fallback of garmin_normalizer.summarize.
"""

import copy
import json
import logging
import math
from datetime import date

import garmin_config as cfg
import garmin_migration_snapshot as snapshot
import garmin_normalizer as normalizer
import garmin_quality as quality
import garmin_writer as writer

log = logging.getLogger(__name__)

FIELDS          = ("body_battery_max", "body_battery_min", "body_battery_end")
_RAW_PREFIX     = "garmin_raw_"
_SUMMARY_PREFIX = "garmin_"
_LOG_NOT_SAVED  = "the quality log could not be saved"


# ══════════════════════════════════════════════════════════════════════════════
#  Helpers
# ══════════════════════════════════════════════════════════════════════════════

def _valid_date(value) -> bool:
    if not isinstance(value, str) or len(value) != 10:
        return False
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        return False


def _is_value(value) -> bool:
    """A real number: an int (also a huge one) or a finite float; booleans and text do not count."""
    if isinstance(value, bool):
        return False
    return isinstance(value, int) or (isinstance(value, float) and math.isfinite(value))


def _stress(summary) -> dict:
    stress = summary.get("stress") if isinstance(summary, dict) else None
    return stress if isinstance(stress, dict) else {}


def _holds_none(summary) -> bool:
    """True when the summary holds none of the three fields as a number."""
    stress = _stress(summary)
    return not any(_is_value(stress.get(k)) for k in FIELDS)


def _holds_any(summary) -> bool:
    """True when the summary holds at least one of the three fields as a number."""
    return not _holds_none(summary)


def _without_fields(summary: dict) -> dict:
    """A copy of the summary without the three fields — what must stay as it is."""
    out = copy.deepcopy(summary)
    stress = out.get("stress")
    if isinstance(stress, dict):
        for k in FIELDS:
            stress.pop(k, None)
    return out


def _read_json(path):
    """The parsed dict of a JSON file, or None when it is missing, unreadable or not an object."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _verdict(stored: dict, new: dict) -> str:
    """
    What to do with a day, from its stored summary and the summary it would get:
      "kept"      the stored summary holds a value already (not touched)
      "nothing"   the data hold no value either (nothing to repair)
      "differs"   a field other than the three would change as well (not written, reported)
      "repair"    only the three fields change
    """
    if not _holds_none(stored):
        return "kept"
    if not _holds_any(new):
        return "nothing"
    if _without_fields(stored) != _without_fields(new):
        return "differs"
    return "repair"


# ══════════════════════════════════════════════════════════════════════════════
#  Detection (read-only)
# ══════════════════════════════════════════════════════════════════════════════

def find_candidates(raw_dir=None, summary_dir=None) -> dict:
    """
    Scans raw/ for days whose summary holds none of the three fields while summarize() of the raw day gives one.

    Returns {"repairable": [...], "unusable": [...]} — ISO dates, sorted. "repairable" is an upper bound: the raw
    day is read alone (no export, no Personal day), the run itself decides on the resolved summary and may find
    that another field would change as well (then the day is reported as "differs" and left as it is).
    "unusable" are days whose raw or summary file exists and cannot be read, or whose raw day summarize() cannot
    handle; a day without a summary file is left to the migration and not listed.

    raw_dir / summary_dir (Path, optional): folders to scan instead of the configured ones. The GUI popup and the
    scheduler pass the archive of the current settings, so they neither depend on what garmin_config was imported
    with nor reload it.
    """
    out = {"repairable": [], "unusable": []}
    raw_dir = cfg.RAW_DIR if raw_dir is None else raw_dir
    summary_dir = cfg.SUMMARY_DIR if summary_dir is None else summary_dir
    if not raw_dir.exists() or not summary_dir.exists():
        return out

    for f in sorted(raw_dir.glob(f"{_RAW_PREFIX}*.json")):
        day = f.stem[len(_RAW_PREFIX):]
        if not _valid_date(day):
            continue
        s_path = summary_dir / f"{_SUMMARY_PREFIX}{day}.json"
        if not s_path.exists():
            continue
        stored = _read_json(s_path)
        if stored is None:
            out["unusable"].append(day)
            continue
        if not _holds_none(stored):
            continue
        raw = _read_json(f)
        if raw is None:
            out["unusable"].append(day)
            continue
        try:
            new = normalizer.summarize(raw)
        except Exception as e:
            log.debug(f"  Body Battery scan: {day} cannot be summarized, skipped: {e}")
            out["unusable"].append(day)
            continue
        if _holds_any(new):
            out["repairable"].append(day)
    return out


# ══════════════════════════════════════════════════════════════════════════════
#  Repair
# ══════════════════════════════════════════════════════════════════════════════

def _resolved_summary(raw: dict, day: str) -> dict:
    """The summary write_summary_only() would write for the day (read-only). Raises when it cannot be told."""
    preview = writer.resolve_preview(raw, day)
    if preview.get("state") == "unreadable" or preview.get("summary") is None:
        raise OSError("the aggregates file or the Personal day of the day cannot be read")
    return preview["summary"]


def repair_body_battery(dry_run: bool = False, should_stop=None, quality_data=None) -> dict:
    """
    Fills the three Body Battery fields of the summaries that lack them (see the module docstring).
    Always scans anew — never acts on an earlier finding.

    dry_run      : True → nothing is written, no safety copy is made; the result lists what would change.
                   A dry run does not ask should_stop.
    should_stop  : optional callable; when it returns True before the write (also during the first look) nothing
                   is written, when it returns True during the writing loop that loop ends after the current day
                   (days already written are still recorded).
    quality_data : the quality log dict of the caller (garmin_collector.main passes its own): the days are marked
                   on that very object and saved. Without it the log is loaded here.

    Returns a dict:
      ok          int   — days repaired (dry run: days that would be)
      failed      int   — days that could not be repaired, plus 1 for a failed safety copy or for a quality
                          log that could not be saved after the writing
      differs     list  — ISO dates where another field would change as well: reported, left as they are
      skipped     int   — days that needed nothing when looked at again (already filled, no value in the data)
      unusable    list  — ISO dates whose files cannot be read (from the scan)
      items       list  — one dict per candidate day: date, status, and reason for an error. After a stop, a
                          failed safety copy or a quality log that cannot be saved the days that would still
                          have been written are not listed.
        status : "repaired" | "would_repair" | "differs" | "skipped" | "error"
      safety_copy str | None — name of the ZIP in backup/migration
      reason      str   — set when the safety copy failed (nothing written) or the quality log could not be
                          saved (the summaries written so far stay, no further day is written)
      stopped     bool
    """
    found = find_candidates()
    todo = found["repairable"]
    res = {"ok": 0, "failed": 0, "differs": [], "skipped": 0, "unusable": found["unusable"], "items": [],
           "safety_copy": None, "stopped": False}

    for d in found["unusable"]:
        log.warning(f"  Body Battery repair: {d} — a file of the day cannot be read, left as it is")

    if not todo:
        log.info("  Body Battery repair: no day needs correction.")
        return res

    if dry_run:
        log.info(f"  Body Battery repair (dry run): looking at {len(todo)} day(s)")
        _go(todo, res, write=False, should_stop=None)
        log.info(f"  Body Battery repair (dry run): {res['ok']} day(s) would be repaired, {len(res['differs'])} "
                 f"would change another field as well and stay, {res['failed']} cannot be told")
        return res

    # first look, nothing is written: a safety copy is made only when at least one day will be written
    log.info(f"  Body Battery repair: looking at {len(todo)} day(s)")
    _go(todo, res, write=False, should_stop=should_stop)
    plan = [i["date"] for i in res["items"] if i["status"] == "would_repair"]
    res["items"] = [i for i in res["items"] if i["status"] != "would_repair"]
    res["ok"] = 0
    if res["stopped"] or (should_stop is not None and should_stop()):
        res["stopped"] = True
        return res
    if not plan:
        log.info(f"  Body Battery repair: no day to write ({len(res['differs'])} would change another field as well "
                 f"and stay, {res['failed']} cannot be told) — no safety copy needed.")
        return res

    copy_ = snapshot.create_snapshot(should_stop, stores=("summary", "quality_log"))
    if not copy_.get("ok") or copy_.get("path") is None:
        if should_stop is not None and should_stop():          # the copy was cancelled by the user: no failure
            res["stopped"] = True
            log.info("  Body Battery repair: stopped before anything was written.")
            return res
        res["failed"] += 1
        res["reason"] = copy_.get("reason") or "no safety copy was made"
        log.error(f"  Body Battery repair: no safety copy ({res['reason']}) — nothing written")
        return res
    res["safety_copy"] = copy_["path"].name
    log.info(f"  Body Battery repair: safety copy {res['safety_copy']}")

    log.info(f"  Body Battery repair: {len(plan)} day(s) will be written")
    touched = []
    with quality.QUALITY_LOCK:
        qdata = quality_data if quality_data is not None else quality._load_quality_log()

        def mark(day: str) -> bool:
            quality.touch_last_checked(qdata, [day])
            return quality._save_quality_log(qdata, skip_backup=True) is not False

        try:
            _go(plan, res, write=True, should_stop=should_stop, touched=touched, mark=mark)
        finally:
            if touched:
                quality.touch_last_checked(qdata, touched)
                if quality._save_quality_log(qdata) is False and res.get("reason") != _LOG_NOT_SAVED:
                    res["failed"] += 1
                    res["reason"] = _LOG_NOT_SAVED
                    log.error(f"  Body Battery repair: {_LOG_NOT_SAVED}")

    res["items"].sort(key=lambda i: i["date"])
    res["differs"].sort()
    log.info(f"  Body Battery repair complete: {res['ok']} repaired, {res['failed']} failed, "
             f"{len(res['differs'])} left as they are because another field would change, {res['skipped']} needed "
             f"nothing when looked at again.")
    return res


def _go(todo, res: dict, write: bool, should_stop, touched=None, mark=None) -> None:
    """The per-day loop (dry run and real run share it, so both decide alike)."""
    total = len(todo)
    for i, d in enumerate(todo, 1):
        if should_stop is not None and should_stop():
            res["stopped"] = True
            log.info(f"  Body Battery repair: stopped while {'writing' if write else 'looking'}, after "
                     f"{i - 1} of {total} day(s).")
            break
        marked = True
        try:
            raw = _read_json(cfg.RAW_DIR / f"{_RAW_PREFIX}{d}.json")
            stored = _read_json(cfg.SUMMARY_DIR / f"{_SUMMARY_PREFIX}{d}.json")
            if raw is None or stored is None:
                raise OSError("the raw or the summary file cannot be read")
            new = _resolved_summary(raw, d)
            verdict = _verdict(stored, new)
            if verdict in ("kept", "nothing"):
                res["skipped"] += 1
                res["items"].append({"date": d, "status": "skipped"})
                log.info(f"  [{i}/{total}] {d} — nothing to repair, skipped")
                continue
            if verdict == "differs":
                res["differs"].append(d)
                res["items"].append({"date": d, "status": "differs"})
                log.warning(f"  [{i}/{total}] {d} — another field would change as well, left as it is")
                continue
            if not write:
                res["ok"] += 1
                res["items"].append({"date": d, "status": "would_repair"})
                continue
            marked = mark(d)                        # before the write: a kill never leaves a written day unmarked
            if not marked:
                raise OSError(_LOG_NOT_SAVED)
            if not writer.write_summary_only(new, d):
                raise OSError("write_summary_only reported a failure")
            touched.append(d)
            after = _read_json(cfg.SUMMARY_DIR / f"{_SUMMARY_PREFIX}{d}.json")
            if after is None or _holds_none(after):
                raise OSError("the summary still holds no value after the write")
            res["ok"] += 1
            res["items"].append({"date": d, "status": "repaired"})
            log.info(f"  [{i}/{total}] {d} — ok")
        except Exception as e:
            res["items"].append({"date": d, "status": "error", "reason": str(e)})
            log.error(f"  [{i}/{total}] {d} — error: {e}")
            res["failed"] += 1
        if not marked:                              # the day is already counted as failed above
            res["reason"] = _LOG_NOT_SAVED
            log.error(f"  Body Battery repair: {_LOG_NOT_SAVED} — no further day is written")
            break
