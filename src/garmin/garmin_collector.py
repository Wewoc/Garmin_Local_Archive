#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
garmin_collector.py

Conductor — thin orchestrator for the Garmin Local Archive pipeline.

Coordinates the specialised modules. Contains no API logic, no quality log
logic, no date strategy logic, no file write logic.

Pipeline:
  garmin_config      — all environment variables and paths
  garmin_api         — login, fetch_raw, get_devices
  garmin_validator   — structural validation against garmin_dataformat.json
  garmin_normalizer  — normalize raw dict, summarize
  garmin_quality     — load/save/assess/upsert quality_log.json
  garmin_sync        — resolve date range, get local dates, date_range generator
  garmin_writer      — sole owner of raw/ and summary/

Configuration via environment variables — see garmin_config.py for full list.
"""

import json
import logging
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import garmin_config as cfg
import garmin_api as api
import garmin_api_capability as capability
import garmin_normalizer as normalizer
import garmin_quality as quality
import garmin_redact as redact
import garmin_sync as sync
import garmin_validator as validator
import garmin_writer as writer

# ══════════════════════════════════════════════════════════════════════════════
#  Logging setup
# ══════════════════════════════════════════════════════════════════════════════

_log_level = getattr(logging, cfg.LOG_LEVEL, logging.INFO)
logging.basicConfig(
    level=_log_level,
    format="%(asctime)s %(levelname)s %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
#  Stop-event (registered via set_stop_event — distributed to garmin_api)
# ══════════════════════════════════════════════════════════════════════════════

_stop_event = None   # threading.Event | None


def set_stop_event(ev) -> None:
    """Registers the stop event for collector + garmin_api. Pass None to clear.
    The collector is the stop orchestrator — it owns distribution to the API
    module so callers (GUI, scheduler) only ever talk to the collector."""
    global _stop_event
    _stop_event = ev
    api.set_stop_event(ev)


def _is_stopped() -> bool:
    """Returns True if a stop event is registered and set."""
    return _stop_event is not None and _stop_event.is_set()


# ══════════════════════════════════════════════════════════════════════════════
#  Decision + processing
# ══════════════════════════════════════════════════════════════════════════════

def _should_write(label: str) -> bool:
    """Returns True if the quality label is acceptable for writing to disk."""
    return label in ("high", "standard")


def _fetch_and_assess(
    client,
    date_str: str,
    enabled_candidates: list | None = None,
    force: bool = False,
    info: dict | None = None,
) -> tuple:
    """
    Fetches and assesses a single day — no file writes.

    Parameters
    ----------
    enabled_candidates : list[str] | None
        Optional API-Capability-Scan candidate method names (v1.6.8) —
        already filtered by the caller for enabled_by_user + status ==
        "found". Read once per sync run as an immutable snapshot (see
        main()'s Fetch-loop section), not re-read per day. Turned into
        (method, (date_str,), method) tuples here and passed to
        api.fetch_raw() as extra_endpoints. None (default) — no candidates
        added — is what _run_source_backfill() uses: that path
        intentionally does not take part in the Capability-Scan for now
        (scope boundary, v1.6.8).
    force : bool
        Passed through to garmin_source_writer.write_source() — bypasses
        the freeze-when-present guard for the source/ file (v1.7.1.7).
        Used exclusively by the deliberate per-day Force-Refetch path,
        never by the normal sync path. Cannot be applied "afterwards"
        separately — write_source() is called internally, below.
    info : dict | None
        Optional out-parameter (v1.7.9.0, K1), None by default — the 5-tuple
        below stays as it is for every caller. When given, it is filled right
        after the fetch with what the caller needs to judge whether Garmin
        answered a day clearly with "nothing" (_clear_empty_answer()):
          "failed_endpoints" — list of the endpoint labels that failed
          "stopped"          — True if a stop was requested (also a 429, which
                               sets the stop event) by the end of the fetch;
                               read from garmin_api, never from
                               _is_stopped() of this module
        An exception before the fetch ends leaves it empty.

    Returns
    -------
    tuple (label, normalized, summary, fields, val_result)
      label      — "high" | "standard" | "failed"
      normalized — normalized dict, or None on critical failure
      summary    — summary dict, or None on critical failure
      fields     — per-field quality dict
      val_result — validator result dict
    """
    extra_endpoints = (
        [(ep, capability.build_args(ep, date_str), ep) for ep in enabled_candidates]
        if enabled_candidates else None
    )
    raw_data, failed_endpoints = api.fetch_raw(client, date_str, extra_endpoints=extra_endpoints)
    if info is not None:
        info["failed_endpoints"] = list(failed_endpoints)
        info["stopped"] = bool(api._is_stopped())
    if failed_endpoints:
        log.warning(f"    ⚠ {len(failed_endpoints)} endpoint(s) failed: {', '.join(failed_endpoints)}")

    # ── Source archive (non-fatal) ────────────────────────────────────────────
    # write_source() before validator — secures raw data even if validator crashes.
    try:
        import garmin_source_writer as _sw
        if not _sw.write_source(raw_data, date_str, force=force):
            log.error(f"    source_writer.write_source failed for {date_str}")
    except Exception as _e:
        log.error(f"    source_writer.write_source failed for {date_str}: {_e}")

    val_result = validator.validate(raw_data)
    if val_result["status"] == "critical":
        log.warning(f"    ⚠ Validator critical — skipping {date_str}")
        # update_log even on critical — validator_status recorded for audit trail
        try:
            import garmin_source_writer as _sw
            import json as _json
            _sw.update_log(
                date_str, val_result,
                endpoints_fetched=list(raw_data.keys()) if isinstance(raw_data, dict) else [],
                endpoints_failed=failed_endpoints,
                size_bytes=len(_json.dumps(raw_data).encode()) if isinstance(raw_data, dict) else 0,
                raw_data=raw_data if isinstance(raw_data, dict) else None,
            )
        except Exception as _e:
            log.warning(f"    source_writer.update_log failed for {date_str}: {_e}")
        return "failed", None, None, {}, val_result

    # ── Source log update (non-fatal) ─────────────────────────────────────────
    # update_log() after validator — validator_status and issues are now known.
    try:
        import garmin_source_writer as _sw
        import json as _json
        _sw.update_log(
            date_str, val_result,
            endpoints_fetched=list(raw_data.keys()),
            endpoints_failed=failed_endpoints,
            size_bytes=len(_json.dumps(raw_data).encode()),
            raw_data=raw_data,
        )
    except Exception as _e:
        log.warning(f"    source_writer.update_log failed for {date_str}: {_e}")

    # Race predictions (v1.7.6.10): fetch_raw() asks with the day and keeps only that day's entry; normalize() is the
    # net under it (a prediction dated another day is left out, also for days rebuilt from old source/ files).
    # source/ above holds the answer as fetch_raw() returned it.
    normalized = normalizer.normalize(raw_data, source="api")
    summary    = normalizer.summarize(normalized)
    label      = quality.assess_quality(normalized)
    fields     = quality.assess_quality_fields(normalized)

    # ── Range-warning downgrade ───────────────────────────────────────────────
    # If validator found more than 3 out_of_range warnings, cap label at "standard".
    # assess_quality() stays pure — downgrade decision lives here.
    out_of_range_count = sum(
        1 for i in val_result.get("issues", [])
        if i.get("type") == "out_of_range"
    )
    if out_of_range_count > 3 and label == "high":
        log.warning(
            f"    ⚠ {out_of_range_count} out_of_range warnings — "
            f"quality downgraded: {label} → standard"
        )
        label = "standard"

    return label, normalized, summary, fields, val_result


# ══════════════════════════════════════════════════════════════════════════════
#  Downgrade guard
# ══════════════════════════════════════════════════════════════════════════════

def _valid_dated_entries(entries):
    """
    Yields (entry, parsed_date) for every entry whose "date" field parses
    as a real date. An entry whose date cannot be parsed is skipped instead
    of raising (ROADMAP v1.7.4.4 point 1) — a hand-edited quality log or a
    bug elsewhere must not abort the whole sync run before login. The
    warning and integrity_warnings entry for it are already generated by
    quality._load_quality_log() itself (checked on every load, not only a
    sync run that happens to touch it), so this helper only needs to skip.
    """
    for e in entries:
        if "date" not in e:
            continue
        try:
            yield e, date.fromisoformat(e["date"])
        except (ValueError, TypeError):
            continue


def _check_downgrade(new_label: str, existing_entry: dict | None) -> tuple:
    """
    Compares a freshly fetched quality label against the stored entry.

    Returns
    -------
    tuple (is_downgrade, existing_label, existing_source)
      is_downgrade    — True if new_label is worse than stored label
      existing_label  — stored quality label, or "failed" if no entry
      existing_source — stored source, or "api" if no entry
    """
    if existing_entry is None:
        return False, "failed", "api"

    existing_label  = existing_entry.get("quality", "failed")
    existing_source = existing_entry.get("source", "api")
    is_downgrade    = quality.is_downgrade(new_label, existing_label)
    return is_downgrade, existing_label, existing_source

def _write_assessed(normalized, summary, date_str: str, label: str) -> bool:
    """
    Writes a pre-assessed day to disk. Returns True if written successfully.
    """
    if _should_write(label):
        return writer.write_day(normalized, summary, date_str)
    return False


# ══════════════════════════════════════════════════════════════════════════════
#  Clear empty answers (v1.7.9.0, K1) — what counts towards giving a day up
# ══════════════════════════════════════════════════════════════════════════════

def _clear_empty_answer(info, val_result) -> bool:
    """
    True if Garmin gave a clear answer for a day that fetch + assessment judged empty (label "failed", or
    an API result worse than a stored bulk day). The caller checks the label; this decides whether the
    answer itself counts. It does not when
      - `info` (filled by _fetch_and_assess) is missing, lacks a key, or holds an endpoint that failed
        (a failing endpoint is no answer, it may be the network);
      - a stop was requested by the end of the fetch (a stop, also a 429, leaves half an answer);
      - the validator was "critical" because it could not work: no schema loaded or the input was no dict
        (issue field "schema" or "root"), which says nothing about the day.
    Exceptions never get here: they end the day in main()'s except branch, which does not count.
    """
    if not isinstance(info, dict):
        return False
    failed_endpoints = info.get("failed_endpoints")
    if not isinstance(failed_endpoints, list) or failed_endpoints or info.get("stopped") is not False:
        return False
    if not isinstance(val_result, dict):
        return False
    if val_result.get("status") == "critical" and any(
            isinstance(i, dict) and i.get("field") in ("schema", "root") for i in val_result.get("issues") or []):
        return False
    return True


def _count_empty_answer(quality_data: dict, day: date, info, val_result) -> bool:
    """
    Counts one clear empty answer for `day` in the run's quality_data (the entry must exist; the caller saves).
    Logs one line in the run in which the limit is reached, none before or after.

    Returns True if the day was NOT counted because an endpoint failed during the fetch while no stop was
    requested (the known limit: such a day is fetched again every run; main() reports their number).
    """
    if not _clear_empty_answer(info, val_result):
        return (isinstance(info, dict) and bool(info.get("failed_endpoints"))
                and info.get("stopped") is False)
    count = quality.record_empty_answer(quality_data, day)
    if count is None:
        log.warning(f"    ⚠ {day}: no quality-log entry to count the empty answer on")
    elif count == cfg.EMPTY_ANSWER_LIMIT:
        log.info(f"    ℹ {day}: Garmin answered empty {count} times — given up, not fetched again")
    return False


def run_import(path, progress_callback=None, stop_event=None) -> dict:
    """
    Imports a Garmin export ZIP or folder into the local archive.

    Iterates load_bulk() day by day — each day is normalised, assessed,
    and written before the next day is loaded (Option 2: read → build → write → repeat).

    Parameters
    ----------
    path              : str | Path — path to Garmin export ZIP or unpacked folder
    progress_callback : callable(current, total, date_str) | None
                        Called after each day. total is None (unknown upfront).
    stop_event        : threading.Event | None — registered so the bulk loop
                        can abort via _is_stopped(). Bulk uses no API, so the
                        stop is checked only in this loop.

    Returns
    -------
    dict — {"ok": int, "skipped": int, "failed": int}
    """
    if stop_event is not None:
        set_stop_event(stop_event)

    import garmin_import as importer

    ok, skipped, failed = 0, 0, 0

    with quality.QUALITY_LOCK:
        quality_data = quality._load_quality_log()

        for i, raw_data in enumerate(importer.load_bulk(path), 1):
            # Fix 4 (v1.7.4.6) — stop request honoured once per day, before the
            # day is processed. Same place the normal sync loop checks it
            # (garmin_collector.py, main fetch loop, "if _is_stopped(): ... break").
            if _is_stopped():
                log.info(f"  Import stopped after {ok} day(s) saved.")
                break

            date_str = raw_data.get("date")
            if not date_str:
                log.warning(f"  import [{i}]: missing date — skipped")
                failed += 1
                if progress_callback:
                    progress_callback(i, None, date_str)
                continue

            # Fix 3 (v1.7.4.6) — date validated before anything is written,
            # same ordering fix as the mirror import (v1.7.4.3). TypeError is
            # caught too — a non-string date_str (e.g. a bare int from a
            # malformed export entry) used to reach the validator first and be
            # rejected there as "critical"; now it must be caught here instead.
            try:
                day = date.fromisoformat(date_str)
            except (ValueError, TypeError):
                log.warning(f"  import [{i}]: invalid date '{date_str}' — skipped")
                failed += 1
                if progress_callback:
                    progress_callback(i, None, date_str)
                continue

            try:
                val_result = validator.validate(raw_data)
                if val_result["status"] == "critical":
                    log.warning(f"  import [{i}]: {date_str} — validator critical, skipped")
                    failed += 1
                    if progress_callback:
                        progress_callback(i, None, date_str)
                    continue

                normalized = normalizer.normalize(raw_data, source="bulk")
                summary    = normalizer.summarize(normalized)
                label      = quality.assess_quality(normalized)
                fields     = quality.assess_quality_fields(normalized)

                # Fix 1 (v1.7.4.6) — decide BEFORE writing, with the same
                # function the normal sync uses (_check_downgrade(), see its
                # call at the API downgrade guard above). An existing day that
                # is not worse than the export day is protected — this is
                # deliberately wider than is_downgrade() alone: the maintainer's
                # decision extends the protection to the equal-quality case
                # too, including a non-"api" source (e.g. "legacy"), because
                # an equal label does not guarantee the export isn't actually
                # poorer (e.g. intraday heart-rate data the label can't see).
                existing_entry = next(
                    (e for e in quality_data.get("days", []) if e.get("date") == date_str),
                    None
                )
                is_downgrade, existing_label, existing_source = _check_downgrade(label, existing_entry)
                if existing_entry is not None and (is_downgrade or label == existing_label):
                    log.debug(
                        f"  import [{i}]: {date_str} — existing {existing_label}/{existing_source} "
                        f"not worse than export's {label}, skipped"
                    )
                    skipped += 1
                    if progress_callback:
                        progress_callback(i, None, date_str)
                    continue

                if _should_write(label):
                    written = writer.write_day(normalized, summary, date_str)
                else:
                    written = False

                reason = (f"Quality: {label} — bulk import" if label in ("high", "standard")
                          else f"Quality: {label} — insufficient data in bulk export")

                quality._upsert_quality(quality_data, day, label, reason,
                                        written=written, source="bulk", fields=fields,
                                        validator_result=val_result)

                # GP-2 crash-resilience: persist quality_log after each day so a
                # hard abort cannot leave a raw file without a quality_log entry.
                # skip_backup=True — backup triggered once after the full batch
                # (see final _save_quality_log() call below), not per day.
                quality._save_quality_log(quality_data, skip_backup=True)

                # v1.6.5.8, Fix 3 — a day with quality "failed" (deliberately
                # not written, insufficient data) now counts in "failed", not
                # "ok". Previously only actual exceptions in this loop
                # incremented "failed" — a day silently dropped for
                # insufficient quality still counted as "ok" here even though
                # quality_log.json already had it correctly as "failed".
                # main()'s delegated exit code (sys.exit(0 if
                # result["failed"] == 0 else 1)) now follows this more honest
                # count — confirmed acceptable, not decoupled.
                if label == "failed":
                    failed += 1
                    log.warning(f"  import [{i}]: {date_str} — quality failed, not written")
                else:
                    ok += 1
                    log.info(f"  import [{i}]: {date_str} — {label}")

            except Exception as e:
                log.error(f"  import [{i}]: {date_str} — error: {e}")
                failed += 1

            if progress_callback:
                progress_callback(i, None, date_str)

        # ── first_day update after bulk import ────────────────────────────────
        # GDPR exports may predate the oldest registered device — first_day from
        # the device API can therefore be too late. If the earliest imported day
        # is earlier than the stored first_day, overwrite it.
        # Guard: only when at least one day was written successfully.
        if ok > 0:
            imported_dates = []
            for e in quality_data.get("days", []):
                if e.get("source") == "bulk":
                    try:
                        imported_dates.append(date.fromisoformat(e["date"]))
                    except (ValueError, KeyError):
                        pass
            if imported_dates:
                earliest = min(imported_dates)
                old_first = quality_data.get("first_day")
                if not old_first or earliest < date.fromisoformat(old_first):
                    new_first = earliest.isoformat()
                    quality_data["first_day"] = new_first
                    log.info(
                        f"  Archive: first_day updated from {old_first} to {new_first} "
                        f"(GDPR export predates device history)"
                    )

        quality._save_quality_log(quality_data)

    log.info(f"  Import done: {ok} written, {skipped} skipped, {failed} failed")
    return {"ok": ok, "skipped": skipped, "failed": failed}


# ══════════════════════════════════════════════════════════════════════════════
#  Session logging
# ══════════════════════════════════════════════════════════════════════════════

def _start_session_log() -> tuple:
    """
    Creates a new session log file in log/recent/ at DEBUG level.
    Returns (file_handler, log_path) so main() can close and evaluate it.
    """
    cfg.LOG_RECENT_DIR.mkdir(parents=True, exist_ok=True)
    cfg.LOG_FAIL_DIR.mkdir(parents=True, exist_ok=True)

    ts       = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    log_path = cfg.LOG_RECENT_DIR / f"{cfg.SESSION_LOG_PREFIX}_{ts}.log"

    fh = logging.FileHandler(log_path, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(logging.Formatter(
        "%(asctime)s %(levelname)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    ))
    fh.addFilter(redact.RedactFilter())
    logging.getLogger().addHandler(fh)
    return fh, log_path


def _close_session_log(fh: logging.FileHandler, log_path: Path,
                        had_errors: bool, had_incomplete: bool) -> None:
    """
    Closes the session log file handler.
    Copies to log/fail/ if the session had errors or incomplete days.
    Enforces LOG_RECENT_MAX rolling limit on log/recent/.
    """
    logging.getLogger().removeHandler(fh)
    fh.close()

    if had_errors or had_incomplete:
        import shutil
        try:
            shutil.copy2(log_path, cfg.LOG_FAIL_DIR / log_path.name)
        except Exception as e:
            log.warning(f"  Could not copy to log/fail/: {e}")

    try:
        logs = sorted(cfg.LOG_RECENT_DIR.glob("garmin_*.log"), key=lambda f: f.stat().st_mtime)
        for old in logs[:-cfg.LOG_RECENT_MAX]:
            old.unlink(missing_ok=True)
    except Exception as e:
        log.warning(f"  Could not rotate session logs: {e}")


def _start_force_refetch_log() -> tuple:
    """
    Creates a new Force-Refetch log file in log/force_refetch/ at DEBUG
    level (v1.7.1.7) — same shape as _start_session_log() above, own
    directory (see garmin_config.py::LOG_FORCE_REFETCH_DIR for why).
    DEBUG is not a caller-configurable choice here — this file exists so
    a completed Force-Refetch run has the same per-endpoint detail on
    disk that panel_outputs.py's progress dialog raises the root logger
    to DEBUG to show live (anchor_delivery_17117-24/25); the file log and
    the live dialog log are deliberately kept at the same level.

    Returns (file_handler, log_path) so the caller can close it when the
    run finishes (see _close_force_refetch_log() below).
    """
    cfg.LOG_FORCE_REFETCH_DIR.mkdir(parents=True, exist_ok=True)

    ts       = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    log_path = cfg.LOG_FORCE_REFETCH_DIR / f"force_refetch_{ts}.log"

    fh = logging.FileHandler(log_path, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(logging.Formatter(
        "%(asctime)s %(levelname)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    ))
    fh.addFilter(redact.RedactFilter())
    logging.getLogger().addHandler(fh)
    return fh, log_path


def _close_force_refetch_log(fh: logging.FileHandler) -> None:
    """
    Closes the Force-Refetch log file handler and enforces
    LOG_FORCE_REFETCH_MAX rolling limit on log/force_refetch/. No
    log/fail/-style error-copy step — unlike a sync session, a Force-Refetch
    run's own file already lives in a small, dedicated, rarely-populated
    directory; a separate failure copy would be redundant here.
    """
    logging.getLogger().removeHandler(fh)
    fh.close()

    try:
        logs = sorted(cfg.LOG_FORCE_REFETCH_DIR.glob("force_refetch_*.log"),
                      key=lambda f: f.stat().st_mtime)
        for old in logs[:-cfg.LOG_FORCE_REFETCH_MAX]:
            old.unlink(missing_ok=True)
    except Exception as e:
        log.warning(f"  Could not rotate Force-Refetch logs: {e}")


# ══════════════════════════════════════════════════════════════════════════════
#  Self-healing
# ══════════════════════════════════════════════════════════════════════════════

def _run_self_healing(quality_data: dict) -> None:
    """
    Revalidates days with validator issues when the schema version has changed.

    Runs at every process start — before login, no API call required.
    Only triggers when both conditions are true:
      1. A day has validator_result != "ok"
      2. The stored validator_schema_version differs from the current schema

    Quality is only re-evaluated if the validator result actually changes.
    """
    current_version = validator.current_version()
    if current_version == "unknown":
        log.debug("  Self-healing: schema not loaded — skipping")
        return

    candidates = [
        e for e in quality_data.get("days", [])
        if e.get("validator_result") not in (None, "ok")
        and e.get("validator_schema_version") != current_version
    ]

    if not candidates:
        log.debug("  Self-healing: no candidates — schema versions match")
        return

    log.info(f"  Self-healing: {len(candidates)} day(s) to revalidate "
             f"(schema {current_version})")

    changed = 0
    with quality.QUALITY_LOCK:
        for entry in candidates:
            date_str = entry.get("date")
            if not date_str:
                continue

            raw = writer.read_raw(date_str)
            if not raw:
                log.warning(f"  Self-healing: no raw file for {date_str} — skipped")
                continue

            new_result = validator.validate(raw)

            # Only update if result actually changed
            if new_result["status"] == entry.get("validator_result"):
                entry["validator_schema_version"] = current_version
                continue

            log.info(f"  Self-healing: {date_str} — "
                     f"{entry.get('validator_result')} → {new_result['status']}")

            entry["validator_result"]         = new_result["status"]
            entry["validator_issues"]         = new_result["issues"]
            entry["validator_schema_version"] = current_version

            # Re-evaluate quality only if validator result improved
            if new_result["status"] == "ok":
                raw_full = writer.read_raw(date_str)
                if raw_full:
                    normalized = normalizer.normalize(raw_full, source="api")
                    new_label  = quality.assess_quality(normalized)
                    new_fields = quality.assess_quality_fields(normalized)
                    entry["quality"] = new_label
                    entry["fields"]  = new_fields
                    entry["recheck"] = new_label == "failed"

            changed += 1

        if changed:
            quality._save_quality_log(quality_data)
            log.info(f"  Self-healing: {changed} day(s) updated")


# ══════════════════════════════════════════════════════════════════════════════
#  Source backfill
# ══════════════════════════════════════════════════════════════════════════════

def commit_force_refetch(preview_results: list[dict], confirmed_dates: set[str],
                          quality_data: dict) -> list[dict]:
    """
    Force-Refetch — Phase 2 (Commit). Writes raw/summary/, updates
    quality_log.json, and consolidates backups — only for dates the user
    confirmed after reviewing run_force_refetch_preview()'s comparison.
    Rejected dates are reverted via garmin_force_refetch.restore_snapshot()
    — only source/ needs undoing, since nothing else was touched by the
    preview phase. (v1.7.1.7 — see run_force_refetch_preview() docstring
    for why the write is split from the fetch+compare this way.)

    Existing downgrade protection (_check_downgrade(), used by the normal
    batch sync) is deliberately bypassed here for confirmed dates — the
    user has already seen the before/after comparison and chosen to keep
    it, which is the human decision _check_downgrade() would otherwise
    stand in for. _should_write() remains the one active write guard (no
    raw/summary write when the new label is "failed").

    Per confirmed date:
      1. _should_write(label) → _write_assessed() (same write path as
         the normal sync and _run_source_backfill()).
      2. record_attempt() — quality_log.json entry.
      3. Backup with force=True — garmin_backup.backup_raw()/
         garmin_backup_source.backup_source(), so the confirmed new
         version also replaces the old one in the monthly backup ZIP if
         that month was already consolidated (Baustein 2).

    Per rejected date (in preview_results but not in confirmed_dates):
      1. garmin_force_refetch.restore_snapshot() — reverts source/ to its
         pre-preview state. No-op (returns False, logged) if the date had
         no prior data (had_prior_data was False — nothing to restore).

    Per-date exceptions are caught and recorded as a failed entry — one
    date's error does not stop the remaining dates.

    Parameters
    ----------
    preview_results : list[dict] — the return value of
                       run_force_refetch_preview(), unmodified
    confirmed_dates : set[str] — dates (YYYY-MM-DD) the user confirmed;
                       any preview_results entry not in this set (and
                       without an error) is treated as rejected
    quality_data    : dict — the in-memory quality log; caller holds
                       quality.QUALITY_LOCK for the duration of this call
                       (same convention as _run_source_backfill())

    Returns
    -------
    list[dict] — one entry per preview_results date, each with:
      date      str
      action    str            — "committed" | "reverted" | "skipped_error"
      error     str | None     — set on write/restore failure
    """
    import garmin_backup as _bkp
    import garmin_backup_source as _bsrc
    import garmin_force_refetch as _ffr

    results = []

    for entry in preview_results:
        date_str = entry["date"]

        if entry.get("error") is not None:
            # Already failed in preview — nothing to commit or revert.
            results.append({"date": date_str, "action": "skipped_error", "error": entry["error"]})
            continue

        if date_str not in confirmed_dates:
            # ── Rejected — revert source/ only, nothing else was touched ────
            try:
                reverted = _ffr.restore_snapshot(date_str)
                results.append({
                    "date":   date_str,
                    "action": "reverted",
                    "error":  None if reverted else "no snapshot to restore",
                })
                log.info(f"  Force-Refetch commit: {date_str} — rejected, source/ reverted")
            except Exception as e:
                log.error(f"  Force-Refetch commit: {date_str} — revert failed: {e}")
                results.append({"date": date_str, "action": "reverted", "error": str(e)})
            continue

        # ── Confirmed — write raw/summary, log, backup ──────────────────────
        try:
            label = entry["quality_after"]

            wrote = _should_write(label)
            if wrote:
                _write_assessed(entry["_normalized"], entry["_summary"], date_str, label)

            # v1.7.9.0 (K1): a confirmed Force-Refetch starts the empty-answer counter over, also for the
            # result "failed". Before record_attempt(), whose save then writes both; a rejected day (above)
            # never gets here and keeps its counter.
            quality.reset_empty_answers(quality_data, date.fromisoformat(date_str))
            quality.record_attempt(
                quality_data, date.fromisoformat(date_str), label,
                f"Force-Refetch (confirmed): {label}",
                written=wrote,
                source="api",
                fields=entry["_fields"],
                validator_result=entry["_val_result"],
            )

            # backup_raw()/backup_source() require the underlying file to
            # exist — only meaningful when this label was actually written.
            # source/ backup always applies (source/ was written in the
            # preview phase regardless of label).
            if wrote:
                _bkp.backup_raw(date_str, force=True)
            _bsrc.backup_source(date_str, force=True)

            results.append({"date": date_str, "action": "committed", "error": None})
            log.info(f"  Force-Refetch commit: {date_str} — confirmed, written")

        except Exception as e:
            log.error(f"  Force-Refetch commit: {date_str} — commit failed: {e}")
            results.append({"date": date_str, "action": "skipped_error", "error": str(e)})

    return results


def run_force_refetch_preview(client, date_strs: list[str]) -> list[dict]:
    """
    Force-Refetch — Phase 1 (Preview). Fetches and compares, does NOT
    write raw/summary, does NOT update quality_log.json, does NOT touch
    backups. (v1.7.1.7)

    Two-phase design (superseding an earlier one-shot draft rejected
    during this session): a one-shot write-then-restore model was
    considered and rejected, because a restore after writing would have
    to unwind four silos at once — source/, raw/+summary/,
    quality_log.json (already committed via record_attempt()), and the
    backup ZIP (if backup_raw()/backup_source() ran with force=True). A
    restore that only reverts source/ (as an earlier draft of
    garmin_force_refetch.py did) would leave those other three silos
    inconsistent with the reverted source/ file — exactly what
    Sole-Write-Authority is meant to prevent. Splitting fetch+compare
    from the actual commit avoids ever reaching that inconsistent state:
    nothing outside source/ is touched until the user has seen the
    comparison and chosen to keep it (see commit_force_refetch() below).

    source/ IS written here (force=True bypasses the freeze-when-present
    guard — that write is unavoidable to have something to compare).
    Snapshotting it first is still the safety net: if the user rejects
    this day, garmin_force_refetch.restore_snapshot() undoes exactly the
    one write that happened.

    Per-day steps:
      1. Read the current source/ file (if any) — "old" side of the
         comparison, before it is overwritten.
      2. Assess its quality label (assess_quality()).
      3. Snapshot the current source/ file via garmin_force_refetch,
         before the guard-bypassing overwrite.
      4. _fetch_and_assess(force=True) — fetches, writes source/
         (overwriting, guard bypassed), returns the new label + the
         normalized/summary/fields/val_result the caller will need in
         Phase 2 if this day is confirmed.
      5. Read the new source/ file, compare field-by-field against the
         pre-fetch version (garmin_quality.compare_source_fields()).
      6. Build this day's result entry — carries everything
         commit_force_refetch() needs, so Phase 2 never re-fetches.

    Per-day exceptions are caught and recorded as a failed entry — one
    day's error does not stop the remaining days in the selection.

    Parameters
    ----------
    client    : garminconnect client — already logged in
    date_strs : list[str] — dates in YYYY-MM-DD format, user-selected via
                the Force-Refetch calendar dialog (Baustein 5)

    Returns
    -------
    list[dict] — one entry per date_str, in the order given, each with:
      date            str
      error           str | None   — set on fetch failure, all other
                                      keys below are omitted
      had_prior_data  bool         — whether a source/ file existed
                                      before this run
      quality_before  str          — "failed" if had_prior_data is False
      quality_after   str
      fields_changed  list[str]    — from compare_source_fields(); empty
                                      if had_prior_data is False
      _normalized     dict         — carried through for commit_force_refetch()
      _summary        dict         — carried through for commit_force_refetch()
      _fields         dict         — carried through for commit_force_refetch()
      _val_result     dict         — carried through for commit_force_refetch()
    """
    import garmin_force_refetch as _ffr

    results = []

    for date_str in date_strs:
        if _is_stopped():
            log.info(f"  Force-Refetch preview: stopped after {len(results)} day(s).")
            break

        try:
            src_path = cfg.SOURCE_DIR / f"garmin_source_{date_str}.json"

            # ── 1+2. Read + assess the pre-fetch state ─────────────────────
            old_source = None
            if src_path.exists():
                try:
                    old_source = json.loads(src_path.read_text(encoding="utf-8"))
                except Exception as _e:
                    log.warning(f"  Force-Refetch preview: could not read existing source/ for {date_str}: {_e}")
            quality_before = quality.assess_quality(old_source) if old_source else "failed"

            # ── 3. Snapshot before the guard-bypassing overwrite ───────────
            snap_result = _ffr.snapshot_source(date_str)

            # ── 4. Fetch + write source/ (force bypasses freeze guard) ─────
            label, normalized, summary, fields, val_result = \
                _fetch_and_assess(client, date_str, force=True)

            # ── 5. Field-level comparison ────────────────────────────────────
            fields_changed = []
            if snap_result["had_prior_data"]:
                new_source = None
                if src_path.exists():
                    try:
                        new_source = json.loads(src_path.read_text(encoding="utf-8"))
                    except Exception as _e:
                        log.warning(f"  Force-Refetch preview: could not read new source/ for {date_str}: {_e}")
                fields_changed = quality.compare_source_fields(
                    old_source or {}, new_source or {}
                )

            results.append({
                "date":            date_str,
                "error":           None,
                "had_prior_data":  snap_result["had_prior_data"],
                "quality_before":  quality_before,
                "quality_after":   label,
                "fields_changed":  fields_changed,
                "_normalized":     normalized,
                "_summary":        summary,
                "_fields":         fields,
                "_val_result":     val_result,
            })
            log.info(
                f"  Force-Refetch preview: {date_str} — {quality_before} → {label} "
                f"| {len(fields_changed)} field(s) changed"
            )

        except Exception as e:
            log.error(f"  Force-Refetch preview: {date_str} — error: {e}")
            results.append({"date": date_str, "error": str(e)})

    return results


def _run_source_backfill(client, quality_data: dict) -> None:
    """
    Re-fetches API days that have no source/ file — closes the gap between
    days fetched before v1.6.0.2 (which introduced source/) and the current
    archive state.

    Runs in the Background Timer source_backfill mode only — triggered by
    GARMIN_SOURCE_BACKFILL=1 + GARMIN_SYNC_DATES (the timer picks candidates
    via timer_run_source_backfill() and passes them as GARMIN_SYNC_DATES).

    Each day is re-fetched via _fetch_and_assess() and written via the normal
    pipeline (_write_assessed + record_attempt). No new fields introduced.
    Non-fatal: any per-day failure is logged as a warning; the loop continues.
    Becomes a no-op once source/ is complete for the retry window.
    """
    if not cfg.SYNC_DATES:
        log.info("  Source backfill: no GARMIN_SYNC_DATES — nothing to do.")
        return

    candidates = [d.isoformat() for d in sorted(cfg.SYNC_DATES)]
    log.info(f"  Source backfill: {len(candidates)} day(s) to re-fetch")

    ok     = 0
    failed = 0
    total  = len(candidates)

    with quality.QUALITY_LOCK:
        for i, date_str in enumerate(candidates, 1):
            if _is_stopped():
                log.info(f"  Source backfill: stopped after {ok} days.")
                break
            existing = next(
                (e for e in quality_data.get("days", [])
                 if e.get("date") == date_str),
                None,
            )
            try:
                label, normalized, summary, fields, val_result = \
                    _fetch_and_assess(client, date_str)

                is_downgrade, _, _ = _check_downgrade(label, existing)

                if not is_downgrade:
                    _write_assessed(normalized, summary, date_str, label)

                quality.record_attempt(
                    quality_data, date.fromisoformat(date_str), label,
                    f"Source backfill: {label}",
                    written=not is_downgrade and _should_write(label),
                    source="api",
                    fields=fields,
                    validator_result=val_result,
                )
                log.info(f"  Source backfill [{i}/{total}]: {date_str} — {label}")
                ok += 1

            except Exception as e:
                log.warning(f"  Source backfill [{i}/{total}]: {date_str} — error: {e}")
                failed += 1

    log.info(f"  Source backfill complete: {ok} fetched, {failed} failed.")


def _run_steps_backfill(client, quality_data: dict) -> None:
    """
    Runs in the Background Timer steps_backfill mode only — triggered by
    GARMIN_STEPS_BACKFILL=1 + GARMIN_SYNC_DATES (the timer picks candidates
    via timer_run_steps_backfill() and passes them as GARMIN_SYNC_DATES).

    Unlike _run_source_backfill(), this does NOT re-fetch the full day via
    _fetch_and_assess() — only the single 'steps' endpoint is called, via
    api.api_call() directly. Reduces the backlog cost from 14 API calls per
    day to 1. The result is merged additively into the existing raw/ file
    (garmin_merge.merge_field) and patched into source/ if present
    (garmin_source_writer.patch_source_field) — never a full day re-fetch,
    never a downgrade risk (additive by construction, nothing is replaced).

    Per day: read_raw() → api_call("get_steps_data") → merge_field() →
    normalize() + summarize() → write_day() (summary/ rewritten too —
    accepted redundancy, steps does not feed summarize() so the rewrite is
    byte-identical in substance) → record_attempt() with backfilled_fields
    → patch_source_field().

    Non-fatal: any per-day failure is logged as a warning; the loop continues.
    All four failure paths (missing raw/ file, get_steps_data returning no
    data, write_day failing, and the generic except-Exception below) call
    quality.record_field_backfill_failure() to increment
    entry["field_backfill_attempts"]["steps"] — the candidate filter in
    timer_run_steps_backfill() gives up on a day once that count reaches
    its limit, so a permanently-failing day does not get retried forever
    (there is no age cutoff otherwise).

    A fifth, non-obvious case: write_day() can succeed while record_attempt()'s
    quality_log update is still silently blocked by _upsert_quality()'s
    day-level downgrade guard (the freshly assessed whole-day label ranks
    below the entry's stored label — e.g. an already-inconsistent archive
    state). steps then exists in raw/ but fields/backfilled_fields never
    reflect it. The success path re-reads the entry right after
    record_attempt() and, if fields["steps"] didn't actually land as "high",
    treats it the same as a failure (increments field_backfill_attempts too)
    so the give-up limit still applies instead of retrying forever.
    """
    if not cfg.SYNC_DATES:
        log.info("  Steps backfill: no GARMIN_SYNC_DATES — nothing to do.")
        return

    import garmin_merge as merge
    import garmin_source_writer as source_writer

    candidates = [d.isoformat() for d in sorted(cfg.SYNC_DATES)]
    log.info(f"  Steps backfill: {len(candidates)} day(s) to enrich")

    ok                  = 0
    failed              = 0
    source_patch_failed = 0
    total               = len(candidates)

    with quality.QUALITY_LOCK:
        for i, date_str in enumerate(candidates, 1):
            if _is_stopped():
                log.info(f"  Steps backfill: stopped after {ok} days.")
                break
            try:
                existing_raw = writer.read_raw(date_str)
                if not existing_raw:
                    attempt_count = quality.record_field_backfill_failure(
                        quality_data, date.fromisoformat(date_str), "steps")
                    log.warning(f"  Steps backfill [{i}/{total}]: {date_str} — "
                                f"no raw/ file, skipped (attempt {attempt_count})")
                    failed += 1
                    continue

                steps_data, success = api.api_call(client, "get_steps_data", date_str, label="steps")
                if not success or steps_data is None:
                    attempt_count = quality.record_field_backfill_failure(
                        quality_data, date.fromisoformat(date_str), "steps")
                    log.warning(f"  Steps backfill [{i}/{total}]: {date_str} — "
                                f"get_steps_data failed (attempt {attempt_count})")
                    failed += 1
                    continue

                merged_raw = merge.merge_field(existing_raw, "steps", steps_data)
                normalized = normalizer.normalize(merged_raw, source="api")
                summary    = normalizer.summarize(normalized)

                if not writer.write_day(normalized, summary, date_str):
                    attempt_count = quality.record_field_backfill_failure(
                        quality_data, date.fromisoformat(date_str), "steps")
                    log.warning(f"  Steps backfill [{i}/{total}]: {date_str} — "
                                f"write_day failed (attempt {attempt_count})")
                    failed += 1
                    continue

                fields        = quality.assess_quality_fields(normalized)
                backfilled_at = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
                quality.record_attempt(
                    quality_data, date.fromisoformat(date_str),
                    quality.assess_quality(normalized),
                    "Steps backfill: field added",
                    written=True, source="api",
                    fields=fields,
                    backfilled_fields={"steps": backfilled_at},
                )

                # record_attempt() can be silently blocked by _upsert_quality()'s
                # day-level downgrade guard (freshly computed day label ranks below
                # the stored one) — steps is already written to raw/ at this point,
                # but quality_log's fields/backfilled_fields would then never reflect
                # it, leaving the day a candidate forever. Verify the bookkeeping
                # actually landed; if not, still count this as a failed attempt so
                # the give-up limit in timer_run_steps_backfill() eventually engages.
                _entry_after = next(
                    (e for e in quality_data.get("days", []) if e.get("date") == date_str), None
                )
                if not _entry_after or (_entry_after.get("fields") or {}).get("steps") != "high":
                    attempt_count = quality.record_field_backfill_failure(
                        quality_data, date.fromisoformat(date_str), "steps")
                    log.warning(f"  Steps backfill [{i}/{total}]: {date_str} — "
                                f"quality_log update blocked (day-level downgrade guard) — "
                                f"steps written to raw/ but not reflected in fields "
                                f"(attempt {attempt_count})")

                patch_ok = source_writer.patch_source_field(date_str, "steps", steps_data)
                if not patch_ok:
                    log.warning(f"  Steps backfill [{i}/{total}]: {date_str} — "
                                f"source/ patch failed, retrying once ...")
                    patch_ok = source_writer.patch_source_field(date_str, "steps", steps_data)

                if not patch_ok:
                    # Retry exhausted. raw/summary/quality_log already reflect "steps"
                    # as present (write_day + record_attempt already ran above) — no
                    # data loss for the archive itself. But source/ stays out of sync
                    # for this day, and the candidate filter in timer_run_steps_backfill()
                    # checks 'fields' (from raw/), not source/ — this day will NOT be
                    # retried automatically on a future run. Logged at error level for
                    # higher visibility than a warning — does NOT by itself land in
                    # log/fail/, since _run_steps_backfill() has no had_errors flag
                    # back to main() (out of scope for this fix).
                    log.error(f"  Steps backfill [{i}/{total}]: {date_str} — "
                              f"source/ patch failed after retry — source/ permanently "
                              f"out of sync for this day (raw/summary/quality_log unaffected)")
                    source_patch_failed += 1

                log.info(f"  Steps backfill [{i}/{total}]: {date_str} — steps added")
                ok += 1

            except Exception as e:
                quality.record_field_backfill_failure(
                    quality_data, date.fromisoformat(date_str), "steps")
                log.warning(f"  Steps backfill [{i}/{total}]: {date_str} — error: {e}")
                failed += 1

    log.info(f"  Steps backfill complete: {ok} enriched, {failed} failed, "
             f"{source_patch_failed} source/ patch(es) failed.")


# Structural fields garmin_import.load_bulk() never extracts from a Garmin
# bulk export, regardless of the day's age — see
# changelog/anchor_delivery_bulk-api-backfill-diagnose.md. Independently
# duplicated (not imported) in app/garmin_app_controller.py::BULK_GAP_FIELDS
# — a static field-name list, not logic; see that module's own comment.
BULK_GAP_FIELDS = (
    "hrv", "spo2", "body_battery", "respiration",
    "training_status", "race_predictions", "max_metrics",
)


def _run_bulk_field_backfill(client, quality_data: dict) -> None:
    """
    Runs in the Background Timer bulk_field_backfill mode only — triggered
    by GARMIN_BULK_FIELD_BACKFILL=1 + GARMIN_SYNC_DATES (the timer picks
    candidates via timer_run_bulk_field_backfill() and passes them as
    GARMIN_SYNC_DATES).

    Always does a full day fetch (_fetch_and_assess(), all 15 baseline
    endpoints) — a bulk day is typically missing several of the 7
    BULK_GAP_FIELDS at once, so one fetch covers all of them in a single
    pass instead of needing one cycle per field. But unlike an early
    version of this function, the result is never written as a full-day
    replace: bulk and api use incompatible raw shapes for fields bulk
    *does* populate (e.g. bulk's "stress" uses short key names like
    "restDuration" where api uses "restStressDuration") — a full replace
    could silently downgrade such a field even though the day's overall
    quality label doesn't regress (_check_downgrade() only compares the
    whole-day label, never individual fields). Found via a live run
    against 2023-12-31 — see
    changelog/anchor_delivery_bulk-field-backfill-additive-merge-fix.md.

    Per day: _fetch_and_assess() -> read the existing raw/ file -> merge
    every top-level key from the fresh fetch into it via
    garmin_merge.merge_field() (same additive, "never overwrites a
    non-empty value" primitive steps_backfill already uses for a single
    field) -> re-normalize/assess the merged result -> write + record.
    By construction this can never downgrade any field, so no separate
    downgrade check is needed here (unlike bulk_recheck's day-level one).

    For every BULK_GAP_FIELDS entry still not "high" after the merge,
    batched in one quality.record_field_backfill_failures() call (not
    the singular record_field_backfill_failure() — a bulk day routinely
    has several open fields at once, and the singular function would
    persist/backup once per field instead of once per day).
    This function never touches bulk_recheck's own day-level
    attempts/recheck bookkeeping (a separate, independent give-up
    mechanism for the retry window) — the two
    concerns are orthogonal.

    Non-fatal: any per-day failure is logged as a warning; the loop
    continues. Becomes a no-op once every source="bulk" day has either
    all 7 fields at "high" or has exhausted its per-field attempts.
    """
    if not cfg.SYNC_DATES:
        log.info("  Bulk field backfill: no GARMIN_SYNC_DATES — nothing to do.")
        return

    import garmin_merge as merge

    candidates = [d.isoformat() for d in sorted(cfg.SYNC_DATES)]
    log.info(f"  Bulk field backfill: {len(candidates)} day(s) to re-fetch")

    ok     = 0
    failed = 0
    total  = len(candidates)

    with quality.QUALITY_LOCK:
        for i, date_str in enumerate(candidates, 1):
            if _is_stopped():
                log.info(f"  Bulk field backfill: stopped after {ok} days.")
                break
            existing   = next(
                (e for e in quality_data.get("days", [])
                 if e.get("date") == date_str),
                None,
            )
            pre_fields = (existing or {}).get("fields") or {}
            try:
                label, normalized, summary, fields, val_result = \
                    _fetch_and_assess(client, date_str)

                if normalized is None:
                    # Validator critical — nothing usable to merge in.
                    still_open = [f for f in BULK_GAP_FIELDS if pre_fields.get(f) != "high"]
                    if still_open:
                        quality.record_field_backfill_failures(
                            quality_data, date.fromisoformat(date_str), still_open)
                    log.warning(f"  Bulk field backfill [{i}/{total}]: {date_str} — "
                                f"validator critical, skipped")
                    failed += 1
                    continue

                existing_raw = writer.read_raw(date_str) or {}
                merged_raw   = existing_raw
                for raw_key, raw_value in normalized.items():
                    merged_raw = merge.merge_field(merged_raw, raw_key, raw_value)

                merged_summary = normalizer.summarize(merged_raw)
                merged_label   = quality.assess_quality(merged_raw)
                merged_fields  = quality.assess_quality_fields(merged_raw)

                if not writer.write_day(merged_raw, merged_summary, date_str):
                    still_open = [f for f in BULK_GAP_FIELDS if pre_fields.get(f) != "high"]
                    if still_open:
                        quality.record_field_backfill_failures(
                            quality_data, date.fromisoformat(date_str), still_open)
                    log.warning(f"  Bulk field backfill [{i}/{total}]: {date_str} — write_day failed")
                    failed += 1
                    continue

                quality.record_attempt(
                    quality_data, date.fromisoformat(date_str), merged_label,
                    f"Bulk field backfill: {merged_label}",
                    written=True,
                    source="api",
                    fields=merged_fields,
                    validator_result=val_result,
                )

                still_open = [f for f in BULK_GAP_FIELDS if merged_fields.get(f) != "high"]
                if still_open:
                    quality.record_field_backfill_failures(
                        quality_data, date.fromisoformat(date_str), still_open)

                log.info(f"  Bulk field backfill [{i}/{total}]: {date_str} — {merged_label}")
                ok += 1

            except Exception as e:
                still_open = [f for f in BULK_GAP_FIELDS if pre_fields.get(f) != "high"]
                if still_open:
                    quality.record_field_backfill_failures(
                        quality_data, date.fromisoformat(date_str), still_open)
                log.warning(f"  Bulk field backfill [{i}/{total}]: {date_str} — error: {e}")
                failed += 1

    log.info(f"  Bulk field backfill complete: {ok} processed, {failed} failed.")


# ══════════════════════════════════════════════════════════════════════════════
#  API Capability Scan — probes optional health endpoints (v1.6.8)
# ══════════════════════════════════════════════════════════════════════════════

def run_capability_scan(client, window_days: int = 7) -> dict:
    """
    Probes each of the 19 optional health-endpoint candidates (see
    garmin_api_capability.CANDIDATE_ENDPOINTS) against the last
    `window_days` days, to discover which ones return real data for this
    Garmin account. User-initiated, not part of the regular sync.

    Runs under quality.QUALITY_LOCK — the same lock the regular sync and
    both backfill functions above hold for their whole duration. Reused
    deliberately, not layered with a second, purpose-built lock: this
    function writes nothing to quality_data/quality_log.json (so it does
    not need the lock for that reason), but it shares the same Garmin
    client as the sync, and the two must never run concurrently (see
    NOTES_v168.md — Race zwischen Scan und regulärem Sync). QUALITY_LOCK
    already serialises every code path that talks to the client via this
    module, so holding it here for the scan's duration blocks it out
    against any sync run and vice versa, at zero extra cost. Naming is
    slightly imprecise (a "quality" lock guarding a non-quality operation)
    — documented here explicitly so the reuse is legible, not accidental.

    No file writes to raw/, summary/, source/, or quality_log.json. Each
    api_call() payload is discarded immediately after the empty/non-empty
    check — only the tri-state result is persisted, via
    garmin_api_capability.update_endpoint()/save_config() (bewusste
    Entscheidung, NOTES_v168.md — Scan-Daten werden verworfen).

    Per-candidate isolation: the whole per-candidate block (all days in
    the window) is wrapped in one try/except, mirroring
    _run_source_backfill() above — one candidate's failure is logged and
    counted as "error", the loop continues with the next candidate. A
    failing optional endpoint can never abort the scan of the others.

    Discovery result is tri-state, not binary (Multi-LLM-Konsens,
    NOTES_v168.md):
      found        — at least one day in the window returned non-empty data
      not_observed — every attempted day succeeded but returned nothing
      error        — at least one day failed/raised and "found" was never
                     reached (avoids treating a transient API error as
                     proof of a missing capability)

    Returns
    -------
    dict — {"scanned": int, "found": int, "not_observed": int, "error": int}
    """
    config = capability.load_config()
    dates  = [(date.today() - timedelta(days=d)).isoformat() for d in range(window_days)]
    total  = len(capability.CANDIDATE_ENDPOINTS)

    counts = {"scanned": 0, "found": 0, "not_observed": 0, "error": 0}

    with quality.QUALITY_LOCK:
        for i, endpoint in enumerate(capability.CANDIDATE_ENDPOINTS, 1):
            if _is_stopped():
                log.info(f"  Capability scan: stopped after {counts['scanned']} endpoint(s).")
                break

            now_iso = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
            try:
                status     = "not_observed"
                had_error  = False
                found_date = None

                for date_str in dates:
                    args = capability.build_args(endpoint, date_str)
                    data, success = api.api_call(client, endpoint, *args, label="capability_scan")
                    if not success:
                        had_error = True
                        continue
                    if data:
                        status     = "found"
                        found_date = date_str
                        break

                if status == "not_observed" and had_error:
                    status = "error"

                meta = {"last_scan": now_iso}
                if status == "found":
                    meta["discovered_at"]       = now_iso
                    meta["last_seen_with_data"] = found_date

                config = capability.update_endpoint(config, endpoint, status, **meta)
                counts[status]     += 1
                counts["scanned"]  += 1
                log.info(f"  Capability scan [{i}/{total}]: {endpoint} — {status}")

            except Exception as e:
                log.warning(f"  Capability scan [{i}/{total}]: {endpoint} — error: {e}")
                config = capability.update_endpoint(config, endpoint, "error", last_scan=now_iso)
                counts["error"]    += 1
                counts["scanned"]  += 1

        capability.save_config(config)

    log.info(f"Capability scan complete: {counts['scanned']} scanned, "
             f"{counts['found']} found, {counts['not_observed']} not observed, "
             f"{counts['error']} error.")
    return counts


# ══════════════════════════════════════════════════════════════════════════════
#  Schema migration — re-summarize outdated summaries
# ══════════════════════════════════════════════════════════════════════════════

def _run_schema_migration(quality_data: dict) -> None:
    """
    Rewrites summary files whose schema_version is below CURRENT_SCHEMA_VERSION.

    Runs after the user confirms the backup popup in garmin_app.py.
    Iterates over quality_data["days"] only — days not in the quality log
    are not touched.

    Raw files are read-only. Only summary/ files are overwritten.
    No API call, no login required.

    A day with export data in the bulk store (bulk/aggregates, v1.7.6.1) gets the resolved
    summary: for a day with a raw file write_summary_only() resolves it, for a day without
    one the summary is made again from the export data (writer.rebuild_summary).

    Logs every day individually so the user can follow progress in the GUI.
    """
    current = normalizer.CURRENT_SCHEMA_VERSION

    candidates = []
    for e in quality_data.get("days", []):
        date_str = e.get("date")
        if not date_str:
            continue
        summary = writer.read_summary(date_str)
        if not summary:
            log.warning(f"  Schema migration: {date_str} — no summary file, skipped")
            continue
        if summary.get("schema_version", 0) < current:
            candidates.append(date_str)

    if not candidates:
        log.info("  Schema migration: all summaries up to date — nothing to do.")
        return

    log.info(
        f"  Schema migration: {len(candidates)} summary file(s) will be rewritten "
        f"(schema version → {current})"
    )
    log.info("  Raw files are not modified.")

    ok = 0
    failed = 0
    total = len(candidates)

    with quality.QUALITY_LOCK:
        for i, date_str in enumerate(candidates, 1):
            # v1.7.6.1: a day without a raw file but with export data (bulk/aggregates) has its
            # summary made again from there (summary/ only); with neither it stays skipped.
            if not (cfg.RAW_DIR / f"garmin_raw_{date_str}.json").exists():
                if writer.rebuild_summary(date_str):
                    log.info(f"  [{i}/{total}] {date_str} — ok (from export data)")
                    ok += 1
                else:
                    log.warning(f"  [{i}/{total}] {date_str} — no raw file, skipped")
                    failed += 1
                continue
            raw = writer.read_raw(date_str)
            if not raw:
                log.warning(f"  [{i}/{total}] {date_str} — no raw file, skipped")
                failed += 1
                continue
            try:
                normalized = normalizer.normalize(raw, source="api")
                summary    = normalizer.summarize(normalized)
                if not writer.write_summary_only(summary, date_str):
                    # v1.7.6.1 (F-4): False = nothing written (unreadable aggregates or raw file)
                    raise RuntimeError("summary could not be written (see the log)")
                log.info(f"  [{i}/{total}] {date_str} — ok")
                ok += 1
            except Exception as e:
                log.error(f"  [{i}/{total}] {date_str} — error: {e}")
                failed += 1

    log.info(f"  Schema migration complete: {ok} rewritten, {failed} skipped/failed.")


# ══════════════════════════════════════════════════════════════════════════════
#  Backup refresh — outdated backup copies (v1.7.5.6)
# ══════════════════════════════════════════════════════════════════════════════

def _run_backup_refresh() -> None:
    """
    Brings outdated backup copies up to date.

    A day that was rewritten after its first backup (backfills, mirror import,
    silo repair, the steps patch of source/) kept its old version in the
    monthly ZIP before v1.7.5.6. Content-based: only backup copies that differ
    from raw/ or source/ are touched, a second run finds nothing, raw/ and
    source/ are never modified. No API call, no login. Cheap when nothing is
    outdated (the check compares CRC32 of the ZIP entries, nothing is unpacked).

    Non-fatal: any error is a warning and the sync goes on.
    """
    try:
        import garmin_backup as _bkp
        import garmin_backup_source as _bsrc
        steps = (
            ("raw",    _bkp.check_raw_stale_backups,     _bkp.refresh_raw_backups),
            ("source", _bsrc.check_source_stale_backups, _bsrc.refresh_source_backups),
        )
    except Exception as e:
        log.warning(f"  Backup refresh skipped: {e}")
        return

    for label, check_fn, refresh_fn in steps:
        try:
            outdated = check_fn()
            if outdated:
                log.info(
                    f"  Backup refresh ({label}): {outdated} outdated backup "
                    f"copy/copies — refreshing"
                )
                refresh_fn()
        except Exception as e:
            log.warning(f"  Backup refresh ({label}) failed: {e}")


# ══════════════════════════════════════════════════════════════════════════════
#  Resting-HR repair — RESTING-HR-REPAIR v1.7.5.7 — removable
# ══════════════════════════════════════════════════════════════════════════════

def _run_resting_hr_repair(quality_data: dict) -> None:
    """
    Corrects the resting heart rate of days that were imported from the Garmin
    export before v1.7.5.7 (the import stored the 7-day average). The work is
    done by garmin_repair_resting_hr; this wrapper only starts it.

    quality_data is the run's own quality log, handed through like the
    backfills do: the repair marks the days (last_checked) on this object. A
    log of its own would be overwritten by the next save of this run.

    Runs after the user confirmed the popup in the GUI
    (GARMIN_RESTING_HR_REPAIR=1). No API call, no login.

    Non-fatal: any error is a warning and the sync goes on. Days that failed
    stay in the import form and are offered again at the next start.
    """
    try:
        import garmin_repair_resting_hr as _rr
        result = _rr.repair_resting_hr(should_stop=_is_stopped, quality_data=quality_data)
    except Exception as e:
        log.warning(f"  Resting HR repair skipped: {e}")
        return
    if result.get("failed"):
        log.warning(
            f"  Resting HR repair: {result['failed']} day(s) failed — "
            f"they stay in the import form and are offered again at the next start"
        )


# ══════════════════════════════════════════════════════════════════════════════
#  Device repair — DEVICE-REPAIR v1.7.6.9 — removable
# ══════════════════════════════════════════════════════════════════════════════

def _run_device_repair(quality_data: dict) -> None:
    """
    Gives quality-log entries without a device_id the device that recorded the day, read from the FIT
    originals the export import kept (bulk/source). The work is done by garmin_repair_devices; this
    wrapper only starts it and logs a summary.

    quality_data is the run's own quality log, handed through like the repairs get it: the assignment is
    made on this object and saved. A log of its own would be overwritten by the next save of this run.
    The caller must not hold QUALITY_LOCK. A safety copy of the quality log is made first; without it
    nothing is written.

    Runs after the user confirmed the popup in the GUI (GARMIN_DEVICE_REPAIR=1). No API call, no login.

    Non-fatal: any error is a warning and the sync goes on. Days that stay unknown are offered again at
    the next start only while they can still get a device.
    """
    try:
        import garmin_repair_devices as _rd
        result = _rd.repair_devices(should_stop=_is_stopped, quality_data=quality_data)
    except Exception as e:
        log.warning(f"  Device repair skipped: {e}")
        return
    if result.get("failed"):
        log.warning(f"  Device repair: nothing was written ({result.get('reason') or 'failed'}) — "
                    f"offered again at the next start")


# ══════════════════════════════════════════════════════════════════════════════
#  Prediction repair — PREDICTION-REPAIR v1.7.6.10 — removable
# ══════════════════════════════════════════════════════════════════════════════

def _run_prediction_repair(quality_data: dict) -> None:
    """
    Puts the race predictions of the archive on the day they belong to and removes the copies filed
    under another day (the API answered the call without a date with the current prediction, and the
    answer was stored under the day that was asked for). The work is done by garmin_repair_predictions;
    this wrapper only starts it.

    quality_data is the run's own quality log, handed through like the repairs get it: the field labels
    of the changed days are set on this object and saved. A log of its own would be overwritten by the
    next save of this run. The caller must not hold QUALITY_LOCK. A safety copy of raw/ and the quality
    log is made first; without it nothing is written.

    Runs after the user confirmed the popup in the GUI (GARMIN_PREDICTION_REPAIR=1). No API call, no login.

    Non-fatal: any error is a warning and the sync goes on. Days that failed are offered again at the
    next start.
    """
    try:
        import garmin_repair_predictions as _rp
        result = _rp.repair_predictions(should_stop=_is_stopped, quality_data=quality_data)
    except Exception as e:
        log.warning(f"  Prediction repair skipped: {e}")
        return
    if result.get("failed"):
        log.warning(f"  Prediction repair: {result['failed']} problem(s) ({result.get('reason') or 'see above'}) — "
                    f"days that failed are offered again at the next start")


# ══════════════════════════════════════════════════════════════════════════════
#  Body Battery repair — BODY-BATTERY-REPAIR v1.7.9.7 — removable
# ══════════════════════════════════════════════════════════════════════════════

def _run_body_battery_repair(quality_data: dict) -> None:
    """
    Fills the Body Battery day values of the summaries that lack them although the raw day holds them (the
    API answered with no series for those days). The work is done by garmin_repair_body_battery; this wrapper
    only starts it.

    quality_data is the run's own quality log, handed through like the other repairs get it: the days are
    marked on this object and saved. The caller must not hold QUALITY_LOCK. A safety copy of summary/ and the
    quality log is made first; without it nothing is written.

    Runs after the user confirmed the popup in the GUI (GARMIN_BODY_BATTERY_REPAIR=1). No API call, no login.

    Non-fatal: any error is a warning and the sync goes on. Days that failed are offered again at the next
    start.
    """
    try:
        import garmin_repair_body_battery as _bb
        result = _bb.repair_body_battery(should_stop=_is_stopped, quality_data=quality_data)
    except Exception as e:
        log.warning(f"  Body Battery repair skipped: {e}")
        return
    if result.get("failed"):
        log.warning(f"  Body Battery repair: {result['failed']} problem(s) ({result.get('reason') or 'see above'}) — "
                    f"see the lines above; days whose summary was not written are offered again at the next start")


# ══════════════════════════════════════════════════════════════════════════════
#  Prediction catch-up — PREDICTION-CATCHUP v1.7.6.11.2 — removable
# ══════════════════════════════════════════════════════════════════════════════

def _run_prediction_catchup(client, quality_data: dict) -> None:
    """
    Fills the race prediction of the days that hold none of their own date from Garmin, with a few range
    calls (at most one year each). The work is done by garmin_catchup_predictions; this wrapper only
    starts it.

    quality_data is the run's own quality log, handed through like the repairs get it: labels and marks
    are set on this object and saved. A log of its own would be overwritten by the next save of this run.
    The caller must not hold QUALITY_LOCK. A safety copy is made after the calls and before the first
    write; without it nothing is written.

    Runs after the user confirmed the popup in the GUI (GARMIN_PREDICTION_CATCHUP=1, read in step 3j
    before the login) and after the login (step 5f). Needs the logged-in client.

    Non-fatal: any error is a warning and the sync goes on. Days that were not answered are asked again
    at the next start.
    """
    try:
        import garmin_catchup_predictions as _cp
        result = _cp.catch_up(client, should_stop=_is_stopped, quality_data=quality_data)
    except Exception as e:
        log.warning(f"  Prediction catch-up skipped: {e}")
        return
    if result.get("failed"):
        log.warning(f"  Prediction catch-up: {result['failed']} problem(s) ({result.get('reason') or 'see above'}) — "
                    f"days that were not answered are asked again at the next start")


# ══════════════════════════════════════════════════════════════════════════════
#  Track migration — TRACK-MIGRATION v1.7.6.3 — removable
# ══════════════════════════════════════════════════════════════════════════════

def _run_track_migration(quality_data: dict, preview: bool) -> None:
    """
    Moves the days of the old mixed archive (export data imported into raw/) to the two-track
    layout, or only reports what that would do (preview). The work is done by
    garmin_track_migration; this wrapper only starts it and logs the result lines.

    quality_data is the run's own quality log, handed through like the repairs get it: the
    migration marks its days (last_checked) on this object and saves it. A log of its own would
    be overwritten by the next save of this run. The caller must not hold QUALITY_LOCK.

    Runs after the user chose "Migrate" or "Preview only" in the popup of the GUI
    (GARMIN_TRACK_MIGRATION=1 / preview). No API call, no login.

    Non-fatal: any error is a warning and the sync goes on (the preview run ends in main()). A result
    that is not ok is logged as warnings; days that failed stay as they were and are offered again
    at the next start.
    """
    try:
        import garmin_track_migration as _tm
        if preview:
            lines, ok = _tm.format_plan(_tm.plan_migration(should_stop=_is_stopped)), True
        else:
            result = _tm.run_migration(should_stop=_is_stopped, quality_data=quality_data)
            lines, ok = _tm.format_result(result), result["ok"]
    except Exception as e:
        log.warning(f"  Track migration skipped: {e}")
        return
    for line in lines:
        (log.info if ok else log.warning)(f"  {line}")


# ══════════════════════════════════════════════════════════════════════════════
#  Bulk import phases — BULK-IMPORT-PHASES v1.7.6 — removable
# ══════════════════════════════════════════════════════════════════════════════

_BULK_PHASES = {"json", "intraday"}


def _bulk_phases():
    """
    Reads and removes GARMIN_BULK_PHASES. Not set or blank -> {"json"} (the import
    as before v1.7.6). Otherwise a comma list of "json" and "intraday" as a set; the
    order of the phases is fixed in _run_bulk_import. Any other content -> None.

    Removed from the environment because the standalone build runs main() in the GUI's
    own process: a variable that stays would start the next import with the same phases.
    """
    raw = os.environ.pop("GARMIN_BULK_PHASES", None)
    if raw is None or not raw.strip():
        return {"json"}
    tokens = {t.strip().lower() for t in raw.split(",") if t.strip()}
    if not tokens or not tokens <= _BULK_PHASES:
        return None
    return tokens


def _apply_bulk_marks(qdata, written_days, silo_days):
    """
    Marks bulk intraday series in the quality log `qdata` and saves it once, only if
    something was marked (F-3, v1.7.6.1). The caller holds QUALITY_LOCK from the moment
    qdata was loaded until this returns.

      written_days  the days the intraday phase wrote just now (record_bulk_intraday)
      silo_days     every day with a file in the bulk store (bulk writer, list_days): each
                    one that has an entry in the log but no mark is marked as well
                    (catch_up_bulk_intraday) — a mark that failed on an earlier run, or a
                    day whose log entry did not exist when it was written

    Returns (ok, marked, caught_up). ok is False when quality_log.json could not be written.
    """
    marked = quality.record_bulk_intraday(qdata, written_days)
    caught_up = quality.catch_up_bulk_intraday(qdata, silo_days)
    if not (marked or caught_up):
        return True, 0, 0
    return quality._save_quality_log(qdata) is not False, marked, caught_up


def _mark_bulk_days(days) -> bool:
    """
    Marks the days the intraday phase wrote in the quality log (entry["bulk"]["intraday"]
    and last_checked, so the MCP cache reads them again) and catches up the days of the
    bulk store that lack the mark (_apply_bulk_marks).

    Import mode ends right after the phases, so this process holds no quality log of
    its own: it loads one under QUALITY_LOCK and saves it once. Nothing to mark and no
    day in the store -> the log is not even loaded.

    Returns True when the log is as it should be, False when marking failed (an error,
    or the log could not be written). The series are stored either way, and a failure
    is made good by the next import run or sync start (the catch-up works at the content),
    but the run counts it as failed (F-3, v1.7.6.1; before, it was only a warning).
    """
    try:
        import garmin_bulk_writer as _bw
        silo_days = _bw.list_days()
        if not days and not silo_days:
            return True
        with quality.QUALITY_LOCK:
            qdata = quality._load_quality_log()
            ok, marked, caught_up = _apply_bulk_marks(qdata, days, silo_days)
    except Exception as e:
        log.warning(f"  Bulk import: could not mark the days in the quality log: {e}")
        return False
    if not ok:
        log.warning("  Bulk import: the quality log could not be written — the days are not marked "
                    "(the next import run or sync start makes it good)")
        return False
    line = f"  Bulk import: {marked} of {len(days)} written day(s) marked in the quality log"
    if len(days) > marked:
        line += f" ({len(days) - marked} without an entry yet)"
    if caught_up:
        line += f", {caught_up} earlier day(s) caught up"
    log.info(line)
    return True


def _summary_days() -> set:
    """The ISO dates that have a file in summary/ (from the file names only)."""
    days = set()
    if cfg.SUMMARY_DIR.exists():
        for f in cfg.SUMMARY_DIR.glob("garmin_*.json"):
            name = f.stem[len("garmin_"):]
            try:
                date.fromisoformat(name)
            except ValueError:
                continue
            days.add(name)
    return days


def _apply_aggregates(qdata, written_days, insufficient_days, agg_days):
    """
    What the daily-values phase leaves to be done, on the quality log `qdata` (the caller holds
    QUALITY_LOCK from loading it until this returns and saves it if `changed`):

      * summary/ of every day just written, and of every day of the bulk store that has no
        entry in the log or no summary (a rerun makes good what an interrupted run left)
        — writer.rebuild_summary(): the API data of the day win, the export fills the rest;
      * a quality-log entry for every such day that has none: source "bulk", written=False
        (there is no raw file: the start-up integrity check must not call it missing), label
        and fields from the day's values, validator result; an existing entry is never
        relabelled (the API or the older import wins);
      * an entry "failed" (written=False, source "bulk") for the days with too little data, so
        that the Fill and Repair timers try the API for them, as the old import did;
      * the mark entry["bulk"]["aggregates"] with last_checked, so the MCP cache reads the day.

    Returns (changed, failed, counts); failed is the number of days that could not be completed.
    """
    import copy
    import garmin_bulk_writer as _bw

    entry_dates = {e.get("date") for e in qdata.get("days", [])}
    have_summary = _summary_days()
    pending = sorted(set(written_days) | {d for d in agg_days if d not in entry_dates or d not in have_summary})
    counts = {"summaries": 0, "entries": 0, "failed_days": 0, "marked": 0, "caught_up": 0, "rejected_entries": 0}
    changed, ready = False, []

    for day in pending:
        doc = _bw.read_aggregates(day)
        if not isinstance(doc, dict) or not isinstance(doc.get("aggregates"), dict):
            log.warning(f"  Bulk import: {day} — the stored daily values cannot be used, skipped")
            counts["failed_days"] += 1
            continue
        if not writer.rebuild_summary(day):
            log.warning(f"  Bulk import: {day} — the summary could not be made, skipped")
            counts["failed_days"] += 1
            continue
        counts["summaries"] += 1
        if day not in entry_dates:
            values = {k: v for k, v in doc["aggregates"].items() if k != "day_window"}
            normalized = normalizer.normalize(copy.deepcopy(values), source="bulk")
            label = quality.assess_quality(normalized)
            quality._upsert_quality(
                qdata, date.fromisoformat(day), label, f"Quality: {label} — bulk import (daily values)",
                written=False, source="bulk", fields=quality.assess_quality_fields(normalized),
                validator_result=validator.validate(values))
            entry_dates.add(day)
            counts["entries"] += 1
            changed = True
        ready.append(day)

    for day in insufficient_days:
        if day not in entry_dates:
            quality._upsert_quality(
                qdata, date.fromisoformat(day), "failed", "Quality: failed — insufficient data in bulk export",
                written=False, source="bulk")
            entry_dates.add(day)
            counts["rejected_entries"] += 1
            changed = True

    counts["marked"] = quality.record_bulk_aggregates(qdata, ready)
    counts["caught_up"] = quality.catch_up_bulk_aggregates(qdata, agg_days)
    return changed or bool(counts["marked"] or counts["caught_up"]), counts["failed_days"], counts


def _finish_aggregates(summary, quality_data=None) -> bool:
    """
    After the daily-values phase (not after a preview): makes the summary of the days, the
    quality-log entries and the marks (_apply_aggregates), under QUALITY_LOCK, with one save.
    Nothing written, nothing rejected and nothing in the store -> the log is not even loaded.

    quality_data: the run's own quality log, when the phase runs inside a sync (the rebuild of the
    daily values, v1.7.6.5): the entries are made on that object and saved from it, because a log
    loaded here would be overwritten by the next save of the run. None (the import run) loads the log.

    Returns True when everything is as it should be, False when a day could not be completed or
    the log could not be written (the next import run makes it good: it looks at the content).
    """
    written = summary.get("written_days") or []
    insufficient = summary.get("insufficient_days") or []
    try:
        import garmin_bulk_writer as _bw
        agg_days = _bw.list_aggregate_days()
        if not written and not insufficient and not agg_days:
            return True
        with quality.QUALITY_LOCK:
            qdata = quality_data if quality_data is not None else quality._load_quality_log()
            changed, failed_days, counts = _apply_aggregates(qdata, written, insufficient, agg_days)
            saved = (quality._save_quality_log(qdata) is not False) if changed else True
    except Exception as e:
        log.warning(f"  Bulk import: could not finish the daily values in the quality log: {e}")
        return False
    if not saved:
        log.warning("  Bulk import: the quality log could not be written — the days are not marked "
                    "(the next import run makes it good)")
        return False
    log.info(f"  Bulk import: daily values — {counts['summaries']} summary file(s) made, {counts['entries']} new quality-log entr"
             f"{'y' if counts['entries'] == 1 else 'ies'}, {counts['rejected_entries']} entr"
             f"{'y' if counts['rejected_entries'] == 1 else 'ies'} for days with too little data, "
             f"{counts['marked'] + counts['caught_up']} day(s) marked")
    return failed_days == 0


def _raw_for_comparison(date_str) -> dict:
    """
    The API day of raw/ for the comparison of the sources in the export import (v1.7.6.8), or {} when
    there is none. A day without a raw file is the normal case here (an export reaches further back than
    the API archive), so the file is looked for first: writer.read_raw warns on every missing file.
    """
    if not (cfg.RAW_DIR / f"garmin_raw_{date_str}.json").exists():
        return {}
    return writer.read_raw(date_str)


def _run_bulk_import(path) -> dict:
    """
    Runs the phases of the Garmin export import chosen in the GUI and returns
    {"failed": n} for the exit code (0 = all phases ok).

      json      the daily values into garmin_data/bulk/aggregates (garmin_bulk_json_import,
                v1.7.6.1; before, they went into raw/ — run_import, kept but no longer used here);
                since v1.7.6.8 it compares every day of the export with its API day in raw/
                (_raw_for_comparison; lines in the summary, nothing stored)
      intraday  the heart-rate series into garmin_data/bulk/ (garmin_bulk_import)

    GARMIN_BULK_DRYRUN=1 makes a preview of both phases. The json phase runs first (it also
    carries the day windows of the export, a second source for the heart-rate phase). A stop
    request ends the json phase on its own; the intraday phase is not started after it.

    Exit code: a phase that is not ok, or a finish (summary, log entries, marks) that could not
    be completed, counts as failed. A day of the export that is rejected (invalid, or with too
    little data) does not: it is reported in the log and, for too little data, left to the API
    through a "failed" entry — a rerun would reject it again (v1.7.6.1).

    After the phases (not after a preview) the bulk store is backed up (_run_bulk_backup, v1.7.6.2).
    That never counts as a failure: it is a warning, and the next sync start tries again.
    """
    phases = _bulk_phases()
    dry = os.environ.pop("GARMIN_BULK_DRYRUN", None) == "1"
    if phases is None:
        log.error("Bulk import: unknown phase selection — nothing was started")
        return {"failed": 1}

    failed = 0
    if "json" in phases:
        import garmin_bulk_json_import as _json_import
        summary = _json_import.run_aggregates_import(path, dry_run=dry, should_stop=_is_stopped,
                                                     read_raw=_raw_for_comparison)
        if not summary.get("ok"):
            failed += 1
        if not dry and not _finish_aggregates(summary):
            failed += 1
    if "intraday" in phases:
        if _is_stopped():
            log.info("Bulk import: stopped — the heart-rate series phase was not started")
        else:
            import garmin_bulk_import as _bulk
            summary = _bulk.run_intraday_import(path, dry_run=dry, should_stop=_is_stopped)
            if not summary.get("ok"):
                failed += 1
            if not dry and not _mark_bulk_days(summary.get("written_days") or []):
                failed += 1
    if not dry:
        # v1.7.6.2: the bulk store is backed up when the phases are done (what a stop or an error
        # leaves out is made good by step 3g at the next sync start); a failure is a warning, never
        # part of the exit code
        _run_bulk_backup("after the import")
    return {"failed": failed}


def _run_bulk_rebuild(quality_data: dict, preview: bool) -> None:
    """
    BULK-REBUILD v1.7.6.5 — removable. Builds the daily values in bulk/aggregates again from the
    original export files kept in bulk/source, or only reports what that would do (preview). The
    work is done by garmin_bulk_rebuild; this wrapper starts it and, after a real run, makes the
    summaries, the quality-log entries and the marks of the days it wrote (_finish_aggregates, on the
    run's own quality log). The bulk store is backed up by step 3g of the same start.

    Runs after the user chose "Rebuild" or "Preview only" in the popup of the GUI
    (GARMIN_BULK_REBUILD=1 / preview). No API call, no login, no export.

    Non-fatal: any error is a warning and the sync goes on (the preview run ends in main()). What
    did not work stays as it was and is offered again at the next start.
    """
    try:
        import garmin_bulk_rebuild as _rb
        summary = _rb.run_aggregates_rebuild(dry_run=preview, should_stop=_is_stopped)
        if not summary.get("ok"):
            log.warning("  Bulk rebuild: not everything could be rebuilt (see the lines above) — offered again at the next start")
        if not preview and not _finish_aggregates(summary, quality_data):
            log.warning("  Bulk rebuild: the summaries or the quality log could not be completed for every day — "
                        "offered again at the next start")
    except Exception as e:
        log.warning(f"  Bulk rebuild skipped: {e}")


def _run_bulk_mark_catch_up(quality_data: dict) -> None:
    """
    Step 3f of the sync (F-3, v1.7.6.1): marks every day that has a file in the bulk
    store but no `bulk.intraday` mark in the quality log, so the MCP cache reads its
    series — a mark that failed on an import run, or a day whose log entry did not
    exist when it was written. Works at the content; no API call, no login, no export.

    quality_data is the run's own quality log, handed through like the repair gets it:
    a log of its own would be overwritten by the next save of this run. The marks are
    saved at once (the sync can end at the login) under QUALITY_LOCK. Cheap when the
    store is empty or fully marked: one folder listing, one pass over the entries and
    no write.

    Non-fatal: any error is a warning and the sync goes on; the next start tries again.
    """
    try:
        import garmin_bulk_writer as _bw
        silo_days = _bw.list_days()
        if not silo_days:
            return
        with quality.QUALITY_LOCK:
            ok, _marked, caught_up = _apply_bulk_marks(quality_data, (), silo_days)
    except Exception as e:
        log.warning(f"  Bulk marks catch-up skipped: {e}")
        return
    if not ok:
        log.warning("  Bulk marks catch-up: the quality log could not be written — tried again at the next start")
    elif caught_up:
        log.info(f"  Bulk marks: {caught_up} day(s) of the bulk store had no mark in the quality log — marked")


def _run_bulk_backup(where: str) -> None:
    """
    Backs up the bulk store (v1.7.6.2): what the store has and the backup lacks, and the day files
    that changed since their copy was made (garmin_backup_bulk.backup_all, which looks first and
    works only when there is something to do). Runs when an import is done and at the sync start
    (step 3g), so a backup that failed or was stopped is made good by the next start. No API call,
    no login, no variable, no quality log.

    Non-fatal: every error, also a module that cannot be imported, is a warning and the caller goes
    on; nothing here changes an exit code. A stop request ends it quietly (backup_all asks
    _is_stopped).
    """
    try:
        import garmin_backup_bulk as _bbk
        result = _bbk.backup_all(should_stop=_is_stopped)
    except Exception as e:
        log.warning(f"  Bulk backup ({where}) failed: {type(e).__name__}: {e}")
        return
    if not result.get("ok", False):
        log.warning(f"  Bulk backup ({where}): not everything could be backed up (see the lines above) — "
                    f"tried again at the next start")


def _run_personal_backup(where: str) -> None:
    """
    Backs up the Personal silo (v1.7.9.5, P4a-2a): its day files (raw and source) and the counter
    file (garmin_backup_personal.backup_all, which looks first and works only when there is
    something to do). Runs at the sync start (step 3g-2), so a backup that failed or was stopped is
    made good by the next start. Without a Personal silo it does nothing and creates no folder.
    No API call, no login, no variable, no quality log.

    Same shape as _run_bulk_backup, a function of its own: the two stores have their own backup
    folders and modules. Non-fatal: every error, also a module that cannot be imported, is a
    warning and the caller goes on; nothing here changes an exit code. A stop request ends it
    quietly (backup_all asks _is_stopped).
    """
    try:
        import garmin_backup_personal as _bpe
        result = _bpe.backup_all(should_stop=_is_stopped)
    except Exception as e:
        log.warning(f"  Personal backup ({where}) failed: {type(e).__name__}: {e}")
        return
    if not result.get("ok", False):
        log.warning(f"  Personal backup ({where}): not everything could be backed up (see the lines above) — "
                    f"tried again at the next start")


# Codereview v1.7.0.1: 378 lines, reviewed (nesting depth 7) — long but
# not tangled, numbered sequential steps each delegated to a helper.
# Splitting possible, low priority, see TODO_codereview_v1.7.0.1.md.
def main(stop_event=None):
    # Register the stop event with collector + garmin_api before anything runs.
    # subprocess mode (T1/T2) passes None — stop handled via process terminate.
    if stop_event is not None:
        set_stop_event(stop_event)

    # ── 0. Import mode — delegated entry points ───────────────────────────────
    import_path = os.environ.get("GARMIN_IMPORT_PATH")
    if import_path:
        # v1.7.6: the import leaves a session log like a sync does (log/recent, copied to
        # log/fail when it failed). Before, this branch ended before the log was started and
        # everything the import reports was only on the screen of the GUI.
        _imp_fh, _imp_path = _start_session_log()
        result = None
        try:
            result = _run_bulk_import(import_path)
        finally:
            _close_session_log(_imp_fh, _imp_path, result is None or result["failed"] != 0, False)
        sys.exit(0 if result["failed"] == 0 else 1)

    # (v2.0) strava_path = os.environ.get("STRAVA_IMPORT_PATH")
    # (v2.0) if strava_path:
    # (v2.0)     result = run_strava_import(strava_path)
    # (v2.0)     sys.exit(0 if result["failed"] == 0 else 1)

    # ── 0b. Capability Scan mode — delegated entry point (v1.6.8) ──────────────
    # Same shape as Import mode above: a fully separate path, bypasses the
    # regular sync flow entirely — this branch never reaches step 4's login
    # below. Own, independent login here. User-initiated, not part of daily
    # sync; run_capability_scan() itself is the only thing touching
    # quality_log.json (via QUALITY_LOCK), nothing else in this branch does.
    # Triggered exclusively by panel_outputs.py's "Start Scan" action via
    # self._app._run("garmin_collector.py", env_overrides={...}) — the same
    # subprocess mechanism as a normal Sync Garmin run, just different env
    # vars, so no separate login/UI code was needed on the panel side.
    if os.environ.get("GARMIN_CAPABILITY_SCAN") == "1":
        try:
            client = api.login()
        except api.GarminLoginError as e:
            log.error(f"Login failed — aborting capability scan: {e}")
            sys.exit(1)
        if client is None:
            log.info("Login cancelled by user — aborting capability scan.")
            return
        window_days = int(os.environ.get("GARMIN_CAPABILITY_WINDOW_DAYS", "7"))
        result = run_capability_scan(client, window_days=window_days)
        sys.exit(0 if result["error"] == 0 else 1)

    # ── 0c. Validate session limit — before any other work ─────────────────────
    # 0 means "unlimited", a positive value caps the batch (see Step 8 below). A
    # negative value is neither — left unchecked it reaches missing[:-1] in Step 8
    # and silently drops the last missing day (ROADMAP v1.7.4.4 point 3). Refused
    # outright instead of being treated as "unlimited".
    if cfg.MAX_DAYS_PER_SESSION < 0:
        log.error(f"  GARMIN_MAX_DAYS_PER_SESSION is {cfg.MAX_DAYS_PER_SESSION} — "
                  f"must be 0 (unlimited) or a positive number of days. Aborting.")
        sys.exit(1)

    # ── 1. Dirs ───────────────────────────────────────────────────────────────
    cfg.RAW_DIR.mkdir(parents=True, exist_ok=True)
    cfg.SUMMARY_DIR.mkdir(parents=True, exist_ok=True)
    cfg.LOG_DIR.mkdir(parents=True, exist_ok=True)

    # ── 2. Session log ────────────────────────────────────────────────────────
    _session_fh, _session_path = _start_session_log()
    _session_had_errors     = False
    _session_had_incomplete = False

    # ── 3. Load quality log + backfill ────────────────────────────────────────
    with quality.QUALITY_LOCK:
        quality_data = quality._load_quality_log()

        if not quality_data.get("first_day"):
            log.info("  Running one-time quality log backfill ...")
            quality._backfill_quality_log(quality_data)
            quality._save_quality_log(quality_data)

        known_dates = {
            d for _, d in _valid_dated_entries(quality_data.get("days", []))
        }

        new_low = quality.get_low_quality_dates(cfg.RAW_DIR, known_dates=known_dates)
        for day, q in new_low.items():
            quality.record_attempt(quality_data, day, q,
                                   f"Quality: {q} — insufficient data from Garmin API",
                                   written=True)

        quality._save_quality_log(quality_data)
        recheck_count = sum(1 for e in quality_data.get("days", []) if quality.recheck_is_open(e))
        log.info(f"  Quality log: {len(quality_data['days'])} days tracked, {recheck_count} pending recheck")

        # ── bulk upgrade candidates ───────────────────────────────────────────
        # All bulk-sourced days within the retry window (INTRADAY_RETRY_WINDOW_DAYS)
        # are flagged for API re-fetch — quality is irrelevant, source is the trigger.
        # v1.7.9.0 (K1): except a day Garmin has answered empty up to the limit — it is not flagged again.
        cutoff = date.today() - timedelta(days=cfg.INTRADAY_RETRY_WINDOW_DAYS)
        bulk_upgraded = 0
        for e in quality_data.get("days", []):
            if (e.get("source") == "bulk" and not e.get("recheck", False)
                    and quality.should_catch_up(e, cfg.EMPTY_ANSWER_LIMIT)):
                try:
                    entry_date = date.fromisoformat(e["date"])
                except (ValueError, KeyError):
                    continue
                if entry_date >= cutoff:
                    e["recheck"] = True
                    bulk_upgraded += 1
        if bulk_upgraded:
            quality._save_quality_log(quality_data)
            log.info(f"  Bulk recheck: {bulk_upgraded} day(s) flagged for API re-fetch (≤{cfg.INTRADAY_RETRY_WINDOW_DAYS} days, source=bulk)")

    # ── 3b. Self-healing loop — schema version check ───────────────────────────
    _run_self_healing(quality_data)

    # ── 3b2. Track migration — TRACK-MIGRATION v1.7.6.3 — removable ────────────
    # Before 3c: the migration writes the summaries of its days with the current schema, so the
    # schema migration finds nothing left of them; the resting-HR repair (3e) finds no import form.
    # The variable is removed as soon as it is read: in T3 the process, and with it os.environ, lives
    # on between runs. The run's quality_data is passed on (like the repairs get it). "preview" only
    # reports and ends the run here: nothing is written and no sync follows.
    _track_mode = os.environ.pop("GARMIN_TRACK_MIGRATION", None)
    if _track_mode in ("1", "preview"):
        _run_track_migration(quality_data, preview=_track_mode == "preview")
        if _track_mode == "preview":
            log.info("  Preview only - the sync was not run.")
            _close_session_log(_session_fh, _session_path, False, False)
            return

    # ── 3b3. Bulk rebuild — BULK-REBUILD v1.7.6.5 — removable ───────────────────
    # The daily values of the bulk store are built again from the kept originals (no export, no API,
    # no login). The variable is removed as soon as it is read: in T3 the process, and with it
    # os.environ, lives on between runs. The run's quality_data is passed on (like the repairs get it).
    # "preview" only reports and ends the run here: nothing is written and no sync follows.
    _rebuild_mode = os.environ.pop("GARMIN_BULK_REBUILD", None)
    if _rebuild_mode in ("1", "preview"):
        _run_bulk_rebuild(quality_data, preview=_rebuild_mode == "preview")
        if _rebuild_mode == "preview":
            log.info("  Preview only - the sync was not run.")
            _close_session_log(_session_fh, _session_path, False, False)
            return

    # ── 3c. Schema migration — rewrite outdated summaries if triggered ─────────
    if os.environ.get("GARMIN_SCHEMA_MIGRATE") == "1":
        _run_schema_migration(quality_data)

    # ── 3d. Backup refresh — bring outdated backup copies up to date ──────────
    # Content-based, no API call. Runs before the login, so it neither depends
    # on a successful login nor on new days being fetched (v1.7.5.6).
    _run_backup_refresh()

    # ── 3e. Resting-HR repair — RESTING-HR-REPAIR v1.7.5.7 — removable ────────
    # Runs after 3c (the repair rebuilds the summary with the current schema) and
    # 3d (write_day backs up the corrected days itself). The variable is removed
    # as soon as it is read: in T3 the process, and with it os.environ, lives on
    # between runs. The run's quality_data is passed on (like the backfills get
    # it): a repair with a log of its own would be overwritten by the next save.
    if os.environ.pop("GARMIN_RESTING_HR_REPAIR", None) == "1":
        _run_resting_hr_repair(quality_data)

    # ── 3f. Bulk marks catch-up — F-3 v1.7.6.1 ──────────────────────────────────
    # Content-based, no API call, no variable. Days of the bulk store without the
    # quality-log mark are marked on the run's quality_data and saved at once, before
    # the login, so the MCP cache reads their series even if the sync ends there.
    _run_bulk_mark_catch_up(quality_data)

    # ── 3g. Bulk store backup — v1.7.6.2 ───────────────────────────────────────────
    # Content-based, no API call, no variable. Backs up what the bulk store has and the backup
    # lacks (the first start after an import, an import whose backup was stopped or failed) and
    # refreshes the day files that changed; before the login, like 3d and 3f. Non-fatal.
    _run_bulk_backup("sync start")

    # ── 3g-2. Personal silo backup — v1.7.9.5 ──────────────────────────────────────
    # Same as 3g for the Personal silo (personal/raw, personal/source, the counter file): content-based,
    # no API call, no variable, before the login, non-fatal, does nothing without a silo. Not called
    # after a bulk import (the import does not write the Personal silo).
    _run_personal_backup("sync start")

    # ── 3h. Device repair — DEVICE-REPAIR v1.7.6.9 — removable ─────────────────
    # Runs before the login and before 5b (the entries that 5b fills from the account's own training
    # status are not touched: the repair only takes entries without a device_id, and 5b only those
    # without one either). Variable removed as soon as it is read, like 3e; the run's quality_data is
    # passed on.
    if os.environ.pop("GARMIN_DEVICE_REPAIR", None) == "1":
        _run_device_repair(quality_data)

    # ── 3i. Prediction repair — PREDICTION-REPAIR v1.7.6.10 — removable ────────
    # Before the login, after 3h. Rewrites raw/ and summary/ days through write_day (the raw backup
    # follows); the days of the fetch loop below are written with the fetch's own guard
    # (garmin_normalizer.own_day_prediction), so nothing the repair removes comes back. Variable removed as soon as
    # it is read, like 3e and 3h; the run's quality_data is passed on.
    if os.environ.pop("GARMIN_PREDICTION_REPAIR", None) == "1":
        _run_prediction_repair(quality_data)

    # ── 3i-2. Body Battery repair — BODY-BATTERY-REPAIR v1.7.9.7 — removable ───
    # Before the login, after 3i (the prediction repair may rewrite raw/ days and their summaries first).
    # Writes summary/ only. Variable removed as soon as it is read, like 3e, 3h and 3i; the run's
    # quality_data is passed on.
    if os.environ.pop("GARMIN_BODY_BATTERY_REPAIR", None) == "1":
        _run_body_battery_repair(quality_data)

    # ── 3j. Prediction catch-up trigger — PREDICTION-CATCHUP v1.7.6.11.2 — removable ──
    # Only READ here, before the login, and removed from the environment at once: the catch-up itself runs in
    # step 5f (it needs the client), and a login that fails or is cancelled must not leave the variable behind
    # for a later run in the same process (T3).
    _prediction_catchup = os.environ.pop("GARMIN_PREDICTION_CATCHUP", None) == "1"

    # ── 4. Login ──────────────────────────────────────────────────────────────
    try:
        client = api.login()
    except api.GarminLoginError as e:
        log.error(f"Login failed — aborting session: {e}")
        _close_session_log(_session_fh, _session_path, True, False)
        sys.exit(1)

    if client is None:
        log.info("Login cancelled by user — aborting session.")
        _close_session_log(_session_fh, _session_path, False, False)
        return

    # ── 5. Update device history ──────────────────────────────────────────────
    try:
        devices = api.get_devices(client)
        if devices:
            quality_data["devices"] = devices
            log.info(f"  Device history updated ({len(devices)} devices)")
    except Exception as e:
        log.warning(f"  Could not update device history: {e}")

    # ── 5b. device_id backfill ────────────────────────────────────────────────
    # Einmalig: Einträge ohne device_id aus den raw-Files befüllen.
    # Erkennung: mindestens ein Eintrag hat device_id=None.
    # Nach dem Backfill werden nur neue Tage iterativ ergänzt (im Fetch-Loop).
    _entries_without_device_id = [
        e for e in quality_data.get("days", [])
        if e.get("device_id") is None and e.get("source") in ("api", "bulk", "legacy")
    ]
    if _entries_without_device_id:
        log.info(f"  device_id backfill: {len(_entries_without_device_id)} entries to process ...")
        _backfill_count = 0
        for _entry in _entries_without_device_id:
            _date_str = _entry.get("date")
            if not _date_str:
                continue
            try:
                _raw = writer.read_raw(_date_str)
                if not _raw:
                    continue
                _ts   = _raw.get("training_status") or {}
                _mrts = _ts.get("mostRecentTrainingStatus") if isinstance(_ts, dict) else None
                if not isinstance(_mrts, dict):
                    continue
                # Primary: recordedDevices — contains deviceId + deviceName
                _recorded = _mrts.get("recordedDevices") or []
                if _recorded and isinstance(_recorded, list):
                    _dev      = _recorded[0]
                    _dev_id   = str(_dev.get("deviceId", "")) or None
                    _dev_name = _dev.get("deviceName", "")
                else:
                    # Fallback: latestTrainingStatusData keys
                    _lts    = _mrts.get("latestTrainingStatusData")
                    _dev_id = str(next(iter(_lts))) if isinstance(_lts, dict) and _lts else None
                    _dev_name = ""
                if _dev_id:
                    _entry["device_id"]   = _dev_id
                    _entry["device_name"] = _dev_name
                    _backfill_count += 1
            except Exception:
                continue
        if _backfill_count:
            with quality.QUALITY_LOCK:
                quality._save_quality_log(quality_data)
            log.info(f"  device_id backfill: {_backfill_count} entries updated")
            quality.save_device_table(quality_data)
        else:
            log.info("  device_id backfill: no raw files with training_status found")

    # ── 5c. Source backfill — re-fetch API days without source/ file ──────────
    if os.environ.get("GARMIN_SOURCE_BACKFILL") == "1":
        _run_source_backfill(client, quality_data)

    # ── 5d. Steps backfill — enrich already-archived days with steps field ────
    if os.environ.get("GARMIN_STEPS_BACKFILL") == "1":
        _run_steps_backfill(client, quality_data)

    # ── 5e. Bulk field backfill — re-fetch bulk days missing structural fields ─
    if os.environ.get("GARMIN_BULK_FIELD_BACKFILL") == "1":
        _run_bulk_field_backfill(client, quality_data)

    # ── 5f. Prediction catch-up — PREDICTION-CATCHUP v1.7.6.11.2 — removable ──────
    # After the repair (3i: the copies of other days are gone, so their days count as empty) and the login. The
    # run's quality_data is passed on. Only days that already have a raw file are looked at; the fetch loop below
    # gives every day it fetches its own prediction itself.
    if _prediction_catchup:
        _run_prediction_catchup(client, quality_data)

    # ── 6. Set first_day ──────────────────────────────────────────────────────
    with quality.QUALITY_LOCK:
        if not quality_data.get("first_day"):
            quality._set_first_day(quality_data, client)

        quality._save_quality_log(quality_data)

    # ── 7. Resolve date list ──────────────────────────────────────────────────
    # v1.7.9.0 (K1): date -> entry, built once (the first entry of a date, like _upsert_quality finds it);
    # the give-up filter below and the bulk count ask should_catch_up() with it.
    entry_of_day = {}
    for _e, _d in _valid_dated_entries(quality_data.get("days", [])):
        entry_of_day.setdefault(_d, _e)

    # v1.7.9.1 (K2.7a): only an open flag counts (quality.recheck_is_open: failed, or inside the retry window);
    # a flag left over from an earlier, wider window no longer pulls the day into the queue.
    recheck_dates = {
        d for e, d in _valid_dated_entries(quality_data.get("days", []))
        if quality.recheck_is_open(e)
    }

    # bulk upgrade candidates — always excluded from local, regardless of REFRESH_FAILED
    bulk_upgrade_dates = {
        d for e, d in _valid_dated_entries(quality_data.get("days", []))
        if quality.recheck_is_open(e) and e.get("source") == "bulk"
    }
    # The log line counts only the days that are really queued: a given-up day is excluded from local
    # like any other (so it shows up in the give-up count below), but it is not fetched.
    _bulk_queued = sum(1 for d in bulk_upgrade_dates
                       if quality.should_catch_up(entry_of_day.get(d), cfg.EMPTY_ANSWER_LIMIT))
    if _bulk_queued:
        log.info(f"  Bulk upgrade: {_bulk_queued} day(s) queued for API re-fetch")

    if cfg.SYNC_DATES:
        local   = sync.get_local_dates(cfg.RAW_DIR)
        missing = sorted(d for d in cfg.SYNC_DATES if d not in local or cfg.REFRESH_FAILED)
        log.info(f"  SYNC_DATES mode: {len(cfg.SYNC_DATES)} requested, {len(missing)} to fetch")
    else:
        exclude = (recheck_dates if cfg.REFRESH_FAILED else set()) | bulk_upgrade_dates
        local   = sync.get_local_dates(cfg.RAW_DIR, exclude if exclude else None)
        start, end = sync.resolve_date_range(quality_data.get("first_day"))
        missing    = sorted(set(sync.date_range(start, end)) - local)

    # ── 7b. Give-up filter (v1.7.9.0, K1) ─────────────────────────────────────
    # Days Garmin has answered clearly empty up to the limit (entry["empty_answers"]) are taken out of the
    # list BEFORE MAX_DAYS_PER_SESSION cuts it, so they no longer block the queue of the days behind them.
    # The summary line stands here, before the "All days already present" return below, and appears in every
    # run with at least one such day. SYNC_DATES skips the filter (an explicit request, the timers also fill it)
    # and says so; those days are counted and reset like all others.
    _given_up = [d for d in missing
                 if not quality.should_catch_up(entry_of_day.get(d), cfg.EMPTY_ANSWER_LIMIT)]
    if _given_up:
        if cfg.SYNC_DATES:
            log.info(f"  {len(_given_up)} given-up day(s) requested via SYNC_DATES — fetched anyway "
                     f"(the filter is skipped, the days still count)")
        else:
            _given_up_set = set(_given_up)
            missing = [d for d in missing if d not in _given_up_set]
            log.info(f"  {len(_given_up)} day(s) given up, skipped (Garmin answered empty "
                     f"{cfg.EMPTY_ANSWER_LIMIT} times; fetch them again with SYNC_DATES or Force-Refetch)")

    if not missing:
        log.info("All days already present — nothing to do.")
        _close_session_log(_session_fh, _session_path,
                           _session_had_errors, _session_had_incomplete)
        return

    log.info(f"Local: {len(local)} days  |  Missing: {len(missing)} days")
    if cfg.SYNC_DATES:
        log.info(f"Fetching {len(missing)} specific days ...")
    else:
        log.info(f"Fetching {missing[0]} to {missing[-1]} ...")

    # ── 8. Fetch loop ─────────────────────────────────────────────────────────
    # MAX_DAYS_PER_SESSION: 0 = unlimited, >0 = cap per run
    batch = missing if cfg.MAX_DAYS_PER_SESSION == 0 else missing[:cfg.MAX_DAYS_PER_SESSION]
    if cfg.MAX_DAYS_PER_SESSION > 0 and len(missing) > cfg.MAX_DAYS_PER_SESSION:
        log.info(f"  Session limit: processing {len(batch)} of {len(missing)} missing days "
                 f"(MAX_DAYS_PER_SESSION={cfg.MAX_DAYS_PER_SESSION})")

    ok, failed = 0, 0
    _endpoint_days = 0   # K1: empty-looking days that did not count because an endpoint failed

    with quality.QUALITY_LOCK:
        # ── API-Capability-Scan candidates (v1.6.8) ─────────────────────────────
        # Read once per sync run, inside the same lock the scan itself holds
        # while saving — an immutable snapshot for the whole run, not re-read
        # per day (race-safety vs. a concurrent capability scan, see
        # NOTES_v168.md). Baseline-15 are never affected either way.
        _capability_config = capability.load_config()
        enabled_candidates = capability.get_enabled_candidates(_capability_config)
        if enabled_candidates:
            log.info(f"  Capability-enabled endpoints this run: {len(enabled_candidates)}")

        for i, day in enumerate(batch, 1):
            if _is_stopped():
                log.info(f"  Stopped after {ok} days saved.")
                break
            log.info(f"  [{i}/{len(batch)}] {day}")
            date_str = day.isoformat()
            _day_counted = False  # becomes True once `ok` is incremented for this day
            try:
                _fetch_info = {}   # K1: filled by _fetch_and_assess, judged by _count_empty_answer
                label, normalized, summary, fields, val_result = _fetch_and_assess(
                    client, date_str, enabled_candidates=enabled_candidates, info=_fetch_info)

                # ── downgrade protection ──────────────────────────────────────
                existing_entry = next(
                    (e for e in quality_data.get("days", []) if e.get("date") == date_str),
                    None
                )
                is_downgrade, existing_label, existing_source = _check_downgrade(label, existing_entry)

                if is_downgrade:
                    log.warning(f"    ⚠ API result inferior ({label} < {existing_label}) — kept existing")
                    # Bulk recheck: increment attempts, disable recheck after 2 tries.
                    # One transient failure is acceptable; a second downgrade means the
                    # API permanently delivers less than the bulk export for this day.
                    bulk_attempts = existing_entry.get("attempts", 0) + 1 if existing_source == "bulk" else existing_entry.get("attempts", 0)
                    bulk_recheck  = (existing_source == "bulk" and bulk_attempts < 2)
                    # INTENTIONAL DIRECT CALL — record_attempt cannot be used here:
                    # recheck + attempts are manually patched after upsert (bulk downgrade logic).
                    quality._upsert_quality(quality_data, day, existing_label,
                                            f"Quality: {existing_label} — API downgrade rejected ({bulk_attempts} attempts)" if existing_source == "bulk" else f"Quality: {existing_label} — API downgrade rejected",
                                            written=existing_entry.get("write", False),
                                            source=existing_source,
                                            fields=fields, validator_result=val_result)
                    if existing_source == "bulk":
                        # Manually patch recheck + attempts — _upsert_quality does NOT
                        # reset attempts here (only its "failed" branch does, which
                        # existing_label can never be in a downgrade — see
                        # _check_downgrade()), and sets recheck per its own standard/high
                        # logic, not per the bulk give-up-after-2-tries rule below. Both
                        # patches stay needed; only this comment was previously wrong.
                        patched = next((e for e in quality_data["days"] if e.get("date") == date_str), None)
                        if patched:
                            patched["attempts"] = bulk_attempts
                            patched["recheck"]  = bulk_recheck
                            if not bulk_recheck:
                                log.info(f"    ℹ {date_str}: bulk recheck exhausted after {bulk_attempts} attempts — accepted")
                        # v1.7.9.0 (K1): the rejected bulk day is the day-level answer "less than the export":
                        # a clear one counts towards giving the day up (after _upsert_quality, which does not
                        # touch the counter). Other sources do not count here; `attempts` above is unchanged.
                        if _count_empty_answer(quality_data, day, _fetch_info, val_result):
                            _endpoint_days += 1
                    quality._save_quality_log(quality_data)
                    ok += 1
                    continue

                written = _write_assessed(normalized, summary, date_str, label)
                if not written and _should_write(label):
                    # v1.7.6.1 (F-5): False for a writable label = nothing written (unreadable
                    # aggregates or disk error); an existing entry stays, a new one is "failed"
                    raise RuntimeError("raw/ and summary/ could not be written (see the log)")
                reason  = f"Quality: {label}"

                # prev_high lookup — check if previous calendar day has quality == "high"
                prev_date_str = (day - timedelta(days=1)).isoformat()
                prev_entry    = next(
                    (e for e in quality_data["days"] if e.get("date") == prev_date_str),
                    None
                )
                prev_high = prev_entry is not None and prev_entry.get("quality") == "high"

                # device_id lookup via training_status
                # latestTrainingStatusData is a dict keyed by deviceId (str)
                # first key = recording device ID for this day
                device_id   = None
                device_name = None
                if normalized:
                    ts   = normalized.get("training_status") or {}
                    mrts = ts.get("mostRecentTrainingStatus") if isinstance(ts, dict) else None
                    lts  = mrts.get("latestTrainingStatusData") if isinstance(mrts, dict) else None
                    if isinstance(lts, dict) and lts:
                        device_id = str(next(iter(lts)))
                        # Resolve name from devices list
                        for dev in quality_data.get("devices", []):
                            if str(dev.get("id", "")) == device_id:
                                device_name = dev.get("name", "")
                                break

                if written:
                    # v1.7.9.0 (K1): the day was written — the empty-answer counter starts over. Only here
                    # (and in commit_force_refetch), not in _upsert_quality, whose other callers must not reset.
                    # Before record_attempt(), whose save then writes both.
                    quality.reset_empty_answers(quality_data, day)
                quality.record_attempt(quality_data, day, label, reason,
                                       written=written, source="api", fields=fields,
                                       validator_result=val_result,
                                       device_id=device_id, device_name=device_name,
                                       prev_high=prev_high)
                if label == "failed":
                    _session_had_incomplete = True
                    log.warning(f"    ⚠ Fetch failed ({label}) — flagged for recheck")
                    # v1.7.9.0 (K1): after record_attempt() (the entry exists now); the per-day save below
                    # writes the counter
                    if _count_empty_answer(quality_data, day, _fetch_info, val_result):
                        _endpoint_days += 1
                else:
                    log.info(f"    ✓ Quality: {label}"
                             + (f" [device={device_name or device_id}]" if device_id else ""))
                ok += 1
                _day_counted = True  # this day is already in `ok` — do not also count it as failed below

                # GP-2 crash-resilience: persist quality_log after each day so a
                # hard abort (power loss, kill) cannot leave a raw file without a
                # quality_log entry. skip_backup=True — backup triggered once in
                # Step 9 after the full batch, not per day.
                try:
                    quality._save_quality_log(quality_data, skip_backup=True)
                except Exception as _save_err:
                    log.error(f"    quality_log save failed after {day}: {_save_err}")
                    _session_had_errors = True
                    raise

            except Exception as e:
                log.error(f"    Error on {day}: {e}")
                if not _day_counted:
                    # Only reached for a real fetch/write error — a day that already
                    # made it into `ok` (e.g. the per-day quality_log save above
                    # failed afterwards) must not also be counted as an error
                    # (ROADMAP v1.7.4.4 point 2). record_attempt() would be a no-op on
                    # the stored entry here anyway (_upsert_quality's rank guard blocks
                    # a "failed" downgrade of an already-higher entry) but it also
                    # triggers its own full _save_quality_log() call with backup —
                    # skipping it here avoids that redundant save too.
                    quality.record_attempt(quality_data, day, "failed", str(e), written=False, source="api")
                    failed += 1
                _session_had_errors = True

        # ── 9. Save + close ───────────────────────────────────────────────────
        quality._save_quality_log(quality_data)
        quality.save_device_table(quality_data)

    log.info(f"Done. {ok} saved, {failed} errors.")
    if _endpoint_days:
        log.info(f"  {_endpoint_days} day(s) with a failed endpoint did not count towards giving up "
                 f"(they are fetched again in the next run)")
    recheck_count = sum(1 for e in quality_data.get("days", []) if quality.recheck_is_open(e))
    log.info(f"Quality log: {len(quality_data['days'])} days tracked, {recheck_count} pending recheck")
    log.info(f"Raw data:    {cfg.RAW_DIR}")
    log.info(f"Summaries:   {cfg.SUMMARY_DIR}  ← point Open WebUI Knowledge Base here")

    # ── 9b. Source backup backfill ────────────────────────────────────────────
    # Runs after the normal backup cycle (Step 9) is complete.
    # Guard: only in normal sync mode — not during source backfill re-fetch
    # (GARMIN_SOURCE_BACKFILL=1) and only when at least one day was processed.
    if ok > 0 and os.environ.get("GARMIN_SOURCE_BACKFILL") != "1":
        try:
            import garmin_backup_source as _bsrc
            _bsrc_needed = _bsrc.check_source_backfill_needed()
            if _bsrc_needed > 0:
                log.info(f"  Source backup backfill: {_bsrc_needed} file(s) without backup — running ...")
                _bsrc_result = _bsrc.backfill_source()
                log.info(
                    f"  Source backup backfill done: "
                    f"{_bsrc_result['copied']} copied, "
                    f"{_bsrc_result['skipped']} skipped, "
                    f"{_bsrc_result['failed']} failed."
                )
        except Exception as _bsrc_err:
            log.warning(f"  Source backup backfill failed: {_bsrc_err}")

    _close_session_log(_session_fh, _session_path,
                       _session_had_errors, _session_had_incomplete)


if __name__ == "__main__":
    main()
