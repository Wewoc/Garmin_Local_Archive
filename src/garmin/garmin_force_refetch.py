#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
garmin_force_refetch.py

Force-Refetch Snapshot — Sole Owner of garmin_data/backup/force_refetch/.

Snapshots the archived source/ file for a single day before a deliberate
Force-Refetch overwrite (v1.7.1.7), and can restore it if the new fetch
turns out worse than expected.

Motivation: Force-Refetch deliberately bypasses the freeze-when-present
guard (garmin_source_quality.compare_source(force=True)) that otherwise
protects source/ against downgrade. That guard exists for good reason —
this snapshot is the safety net for the one path that intentionally
overrides it.

Scope: source/ only, not raw/. For the "api" origin, raw/summary are
derived from source/ (garmin_normalizer._normalize_api() is a pass-through
apart from a race prediction dated another day, v1.7.6.10 — raw is structurally identical to source), so a source/ snapshot alone is
sufficient to reconstruct the day if a restore is ever needed.

Strategy: flat directory, one file per day — no monthly consolidation
(unlike garmin_backup_source.py). Force-Refetch is a rare, deliberate
maintenance action, not a high-volume daily path; ZIP consolidation would
add complexity without a corresponding benefit here.

Public API:
  snapshot_source(date_str)   → dict  — snapshot source/ file before overwrite
  restore_snapshot(date_str)  → bool  — restore a previously snapshotted file
  snapshot_personal(date_str) → dict  — snapshot the two day files of the Personal store (v1.7.9.6, P5b)
  restore_personal(date_str)  → dict  — put them back through the Personal writer
  snapshot_summary(date_str)  → dict  — snapshot summary/garmin_<day>.json before a forced rebuild (v1.7.9.6, P5c-2a)
  restore_summary(date_str)   → dict  — put it back through garmin_writer.restore_day_files()

Personal store (v1.7.9.6, block P5b): the Personal API silo (garmin_data/personal/raw and /source, sole writer
garmin_personal_writer) has two files per day. snapshot_personal() copies each existing file byte for byte into
backup/force_refetch/personal/ (flat, the file names of the silo), restore_personal() puts them back only through
garmin_personal_writer.restore_personal_day_file() (head and content are checked there; a damaged copy is refused,
the stored file stays). Rules that differ from the source/ pair above:
  - a file that does not exist is told apart from one that cannot be read: only FileNotFoundError means "absent",
    any other error is "failed" (a snapshot that silently skips an unreadable file would be no safety net);
  - one snapshot is one point in time: a copy of an earlier snapshot is removed when its file is absent now or
    its new copy failed, so the two files of a restore never come from two different times;
  - "copied" means a copy exists, not that restore_personal() will accept it (a damaged file is copied as the record
    of the state before; the restore refuses it with "failed");
  - a file that did not exist before is not deleted by a restore (a removal would be a write rule of its own);
  - a second snapshot of the same day overwrites the first (as for source/): the caller snapshots once, before the
    write, never after a commit; there is no lock against two runs (block P6.5).
Only the caller of the Personal Force-Refetch (garmin_personal_force.py, P5c) may use the four Personal functions; the day files are
never built into a path here, only through garmin_personal_writer.day_file_path().

Summary of a day (v1.7.9.6, block P5c-2a): the commit of a Personal Force-Refetch builds the summary of the day again
(garmin_writer.rebuild_summary), and a summary has no mark of where its values came from: it can be the last copy of
values whose sources are gone. snapshot_summary() therefore copies summary/garmin_<day>.json byte for byte into
backup/force_refetch/personal/summary/ before that, restore_summary() puts it back only through
garmin_writer.restore_day_files(summary_bytes=...) (the owner of summary/; raw/ is never touched). The same rules as
for the day files: only FileNotFoundError means "absent", an old copy is removed when the file is absent now or the
new copy failed, the copy is read back, the log lines carry the day and fixed words only. A summary that did not
exist before is not removed by a restore; a second snapshot of a day overwrites the first; no lock (block P6.5).

No file IO beyond what these functions require. Module level: garmin_config and atomic_io (the write helper);
garmin_personal_writer (and garmin_writer, for restore_summary) is imported inside the functions that need it only, so the source/ pair above does not
depend on it.

Called by:
  garmin/garmin_collector.py — Force-Refetch orchestrator (Baustein 4,
  not yet built at the time this file was created)
"""

import json
import logging
import os
from datetime import date

import atomic_io as aio
import garmin_config as cfg

log = logging.getLogger(__name__)

# Filename prefix for source files — must match garmin_source_writer.py
_SOURCE_PREFIX = "garmin_source_"


# ══════════════════════════════════════════════════════════════════════════════
#  Public API
# ══════════════════════════════════════════════════════════════════════════════

def snapshot_source(date_str: str) -> dict:
    """
    Copies the current source/garmin_source_YYYY-MM-DD.json into
    backup/force_refetch/ before a Force-Refetch overwrite.

    Called immediately before _fetch_and_assess(force=True) — secures the
    pre-overwrite state so restore_snapshot() can undo the write if the new
    fetch turns out worse.

    If no source/ file exists for date_str (e.g. the day was previously
    "failed" and never written), there is nothing to snapshot — this is a
    valid, expected case for a Force-Refetch target, not an error.

    Parameters
    ----------
    date_str : str — date in YYYY-MM-DD format

    Returns
    -------
    dict with keys:
      snapshotted    bool — True if a snapshot was written
      had_prior_data bool — True if a source/ file existed for this date
                             before the snapshot attempt
    """
    src = cfg.SOURCE_DIR / f"{_SOURCE_PREFIX}{date_str}.json"

    if not src.exists():
        log.info(f"  force_refetch.snapshot_source: no prior source/ file for {date_str}")
        return {"snapshotted": False, "had_prior_data": False}

    try:
        cfg.FORCE_REFETCH_BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        dst = cfg.FORCE_REFETCH_BACKUP_DIR / src.name
        dst.write_bytes(src.read_bytes())
        log.info(f"  force_refetch.snapshot_source: {date_str} → backup/force_refetch/")
        return {"snapshotted": True, "had_prior_data": True}

    except Exception as e:
        log.error(f"  force_refetch.snapshot_source: failed for {date_str}: {e}")
        return {"snapshotted": False, "had_prior_data": True}


def restore_snapshot(date_str: str) -> bool:
    """
    Restores source/garmin_source_YYYY-MM-DD.json from a previously
    written Force-Refetch snapshot, overwriting the current source/ file.

    No GUI entry point yet (v1.7.1.7) — deferred to a later session.
    Callable directly (CLI/future GUI) once a snapshot exists.

    Does not consult compare_source()/the freeze-when-present guard — a
    deliberate restore-to-known-good-state is, like Force-Refetch itself,
    an intentional exception to that guard, not a normal pipeline write.

    Parameters
    ----------
    date_str : str — date in YYYY-MM-DD format

    Returns
    -------
    bool — True on success, False if no snapshot exists or on any error
    """
    snap = cfg.FORCE_REFETCH_BACKUP_DIR / f"{_SOURCE_PREFIX}{date_str}.json"

    if not snap.exists():
        log.warning(f"  force_refetch.restore_snapshot: no snapshot found for {date_str}")
        return False

    try:
        cfg.SOURCE_DIR.mkdir(parents=True, exist_ok=True)
        dst = cfg.SOURCE_DIR / snap.name
        dst.write_bytes(snap.read_bytes())
        log.info(f"  force_refetch.restore_snapshot: {date_str} ← backup/force_refetch/")
        return True

    except Exception as e:
        log.error(f"  force_refetch.restore_snapshot: failed for {date_str}: {e}")
        return False


# ══════════════════════════════════════════════════════════════════
#  Personal store (v1.7.9.6, P5b)
# ══════════════════════════════════════════════════════════════════

_PERSONAL_SUBDIR = "personal"          # below FORCE_REFETCH_BACKUP_DIR (derived at call time: a patched parent is followed)
_PERSONAL_ORDER = ("source", "raw")    # the order of a restore: source before raw, as the writer writes a day


def _read_exact(path):
    """The bytes of path, or None if it does not exist (FileNotFoundError only). Any other error (a permission, a disk
    error) is raised: it must not look like "no file". (Windows may name a path below a file FileNotFoundError too:
    then the day reads as absent; the later write of the day fails loudly in that case.)"""
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def _drop_copy(path):
    """Removes a copy of an earlier snapshot. Nothing to remove is fine; any other error is raised."""
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


def snapshot_personal(date_str) -> dict:
    """
    Copies the day files of the Personal store of date_str (personal/raw and personal/source) byte for byte into
    backup/force_refetch/personal/, before a deliberate Personal Force-Refetch writes the day.

    Returns a dict with the keys
      snapshotted     bool — True if at least one file existed and every existing file was copied (no file failed)
      had_prior_data  bool — True if a file existed or could not be told (a file that cannot be read counts as there,
                      and so does an unexpected error of this function)
      raw, source     "copied" | "absent" | "failed" — per file: copied; no such file (only FileNotFoundError);
                      anything else (a read error, a write error, a copy that differs from the original)
    A date that is no calendar date gives "failed" for both files; nothing is read, created or removed.

    A copy of an earlier snapshot of the same day is removed when its file is "absent" now or its new copy "failed", so
    a restore never mixes two points in time. "copied" does not promise that restore_personal() takes the copy back (a
    damaged file is copied as the record of the state before; the restore refuses it). Never raises.
    """
    result = {"snapshotted": False, "had_prior_data": False, "raw": "failed", "source": "failed"}
    try:
        import garmin_personal_writer as _pw
        sources = {kind: _pw.day_file_path(kind, date_str) for kind in _PERSONAL_ORDER}
        if any(p is None for p in sources.values()):
            log.warning("  force_refetch.snapshot_personal: refused (the day is not a calendar date)")
            return result
        folder = cfg.FORCE_REFETCH_BACKUP_DIR / _PERSONAL_SUBDIR
        words = {}
        for kind in _PERSONAL_ORDER:
            src = sources[kind]
            dst = folder / src.name
            try:
                data = _read_exact(src)
                if data is None:
                    _drop_copy(dst)
                    words[kind] = "absent"
                    continue
                aio.write_atomic(dst, data, fsync=aio.FSYNC_SOFT, attempts=aio.REPLACE_ATTEMPTS, pause_s=aio.REPLACE_PAUSE_S)
                if _read_exact(dst) != data:
                    raise OSError("the copy differs from the original")
                words[kind] = "copied"
            except Exception as e:
                words[kind] = "failed"
                log.error(f"  force_refetch.snapshot_personal: {date_str} {kind} failed ({type(e).__name__})")
                try:
                    _drop_copy(dst)
                except Exception:
                    log.error(f"  force_refetch.snapshot_personal: {date_str} {kind}: an older copy could not be removed")
        result["raw"], result["source"] = words["raw"], words["source"]
        result["had_prior_data"] = any(w != "absent" for w in words.values())
        result["snapshotted"] = "failed" not in words.values() and "copied" in words.values()
        log.info(f"  force_refetch.snapshot_personal: {date_str} source={words['source']} raw={words['raw']}")
    except Exception as e:
        log.error(f"  force_refetch.snapshot_personal: failed ({type(e).__name__})")
        result["had_prior_data"] = True        # not told: a caller must not read "nothing to secure" out of an error
    return result


def restore_personal(date_str) -> dict:
    """
    Puts the snapshot of the Personal day files of date_str back, one file after the other (source, then raw), each
    through garmin_personal_writer.restore_personal_day_file() (head and content are checked, the write is atomic; also
    a smaller or older stand is written back: that is the purpose; a file of a newer schema and a file that cannot be
    read stay as they are).

    Returns a dict with the keys
      source, raw   per file: "written" | "unchanged" (the stored file holds the content of the snapshot already: the
                    writer compares the content, not fetched_at and not the bytes) | "kept" (the writer
                    left the stored file, e.g. a newer schema) | "failed" (no valid snapshot, a copy the writer
                    refuses, or an error) | "no_snapshot" (no snapshot file; nothing is touched) | "skipped" (raw only:
                    the source file failed, raw is not touched so that the two files stay one point in time)
      restored      bool — True only if both files are "written" or "unchanged": the content of the snapshot is back
                    (equal in content, not necessarily byte for byte: a fetched_at may differ).
                    Anything else is False; the words say which file is not (also a file that did not exist before the
                    forced write is never removed, so its "no_snapshot" is False).
    A date that is no calendar date gives "failed" for both and touches nothing. Never raises. The snapshot files stay.
    """
    result = {"restored": False, "source": "failed", "raw": "failed"}
    try:
        import garmin_personal_writer as _pw
        targets = {kind: _pw.day_file_path(kind, date_str) for kind in _PERSONAL_ORDER}
        if any(p is None for p in targets.values()):
            log.warning("  force_refetch.restore_personal: refused (the day is not a calendar date)")
            return result
        folder = cfg.FORCE_REFETCH_BACKUP_DIR / _PERSONAL_SUBDIR
        words = {}
        for kind in _PERSONAL_ORDER:
            if kind == "raw" and words.get("source") == "failed":
                words[kind] = "skipped"
                continue
            try:
                data = _read_exact(folder / targets[kind].name)
            except Exception as e:
                words[kind] = "failed"
                log.error(f"  force_refetch.restore_personal: {date_str} {kind} snapshot cannot be read ({type(e).__name__})")
                continue
            if data is None:
                words[kind] = "no_snapshot"
                continue
            words[kind] = _pw.restore_personal_day_file(kind, date_str, data)
        result["source"], result["raw"] = words["source"], words["raw"]
        result["restored"] = all(w in ("written", "unchanged") for w in words.values())
        log.info(f"  force_refetch.restore_personal: {date_str} source={words['source']} raw={words['raw']}")
    except Exception as e:
        log.error(f"  force_refetch.restore_personal: failed ({type(e).__name__})")
    return result


# ══════════════════════════════════════════════════════════════
#  Summary of a day (v1.7.9.6, P5c-2a)
# ══════════════════════════════════════════════════════════════

_SUMMARY_SUBDIR = "summary"            # below the Personal folder: backup/force_refetch/personal/summary/


def _summary_path(date_str):
    """summary/<prefix><day>.json of a real calendar day (ASCII digits, no week or compact form), else None. Builds the path
    only after the day is checked, so a text such as "../x" never becomes one."""
    try:
        ok = isinstance(date_str, str) and date.fromisoformat(date_str).isoformat() == date_str
    except ValueError:
        ok = False
    return cfg.SUMMARY_DIR / f"{cfg.SUMMARY_FILE_PREFIX}{date_str}.json" if ok else None


def snapshot_summary(date_str) -> dict:
    """
    Copies summary/garmin_<day>.json of date_str byte for byte into backup/force_refetch/personal/summary/, before the
    summary of the day is built again.

    Returns a dict with the keys
      snapshotted     bool — True if the file existed and was copied
      had_prior_data  bool — True if a summary existed or could not be told (a file that cannot be read counts as there,
                      and so does an unexpected error of this function)
      summary         "copied" | "absent" | "failed" — copied; no such file (only FileNotFoundError); anything else (a read
                      error, a write error, a copy that differs from the original)
    A date that is no calendar date gives "failed"; nothing is read, created or removed. A copy of an earlier snapshot of the
    same day is removed when the file is "absent" now or its new copy "failed" (a restore never brings back an older state
    than the one asked for). Never raises.
    """
    result = {"snapshotted": False, "had_prior_data": False, "summary": "failed"}
    try:
        src = _summary_path(date_str)
        if src is None:
            log.warning("  force_refetch.snapshot_summary: refused (the day is not a calendar date)")
            return result
        dst = cfg.FORCE_REFETCH_BACKUP_DIR / _PERSONAL_SUBDIR / _SUMMARY_SUBDIR / src.name
        try:
            data = _read_exact(src)
            if data is None:
                _drop_copy(dst)
                word = "absent"
            else:
                aio.write_atomic(dst, data, fsync=aio.FSYNC_SOFT, attempts=aio.REPLACE_ATTEMPTS, pause_s=aio.REPLACE_PAUSE_S)
                if _read_exact(dst) != data:
                    raise OSError("the copy differs from the original")
                word = "copied"
        except Exception as e:
            word = "failed"
            log.error(f"  force_refetch.snapshot_summary: {date_str} failed ({type(e).__name__})")
            try:
                _drop_copy(dst)
            except Exception:
                log.error(f"  force_refetch.snapshot_summary: {date_str}: an older copy could not be removed")
        result["summary"] = word
        result["had_prior_data"] = word != "absent"
        result["snapshotted"] = word == "copied"
        log.info(f"  force_refetch.snapshot_summary: {date_str} summary={word}")
    except Exception as e:
        log.error(f"  force_refetch.snapshot_summary: failed ({type(e).__name__})")
        result["had_prior_data"] = True        # not told: a caller must not read "nothing to secure" out of an error
    return result


def restore_summary(date_str) -> dict:
    """
    Puts the snapshot of summary/garmin_<day>.json of date_str back through garmin_writer.restore_day_files() (atomic;
    the file is replaced by the bytes of the snapshot, also if it is another stand).

    Returns a dict with the keys
      restored   bool — True only if the file was written
      summary    "written" | "no_snapshot" (no snapshot file; nothing is touched) | "failed" (the snapshot cannot be read,
                 is no JSON object, or the writer could not write it; the stored summary stays as it is or, if the write
                 itself failed half way, as the writer leaves it)
    A date that is no calendar date gives "failed" and touches nothing. Never raises. The snapshot file stays. A summary that
    did not exist before the forced rebuild is not removed.
    """
    result = {"restored": False, "summary": "failed"}
    try:
        target = _summary_path(date_str)
        if target is None:
            log.warning("  force_refetch.restore_summary: refused (the day is not a calendar date)")
            return result
        snap = cfg.FORCE_REFETCH_BACKUP_DIR / _PERSONAL_SUBDIR / _SUMMARY_SUBDIR / target.name
        try:
            data = _read_exact(snap)
            doc = None if data is None else json.loads(data.decode("utf-8"))
        except Exception as e:
            log.error(f"  force_refetch.restore_summary: {date_str} snapshot cannot be read ({type(e).__name__})")
            return result
        if data is None:
            result["summary"] = "no_snapshot"
        elif not isinstance(doc, dict):
            log.error(f"  force_refetch.restore_summary: {date_str} snapshot is no JSON object")
        else:
            import garmin_writer as _gw
            if _gw.restore_day_files(date_str, summary_bytes=data):
                result["summary"], result["restored"] = "written", True
        log.info(f"  force_refetch.restore_summary: {date_str} summary={result['summary']}")
    except Exception as e:
        log.error(f"  force_refetch.restore_summary: failed ({type(e).__name__})")
    return result
