#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
garmin_backup_personal.py

Personal store backup — Sole Owner of garmin_data/backup/personal/ (v1.7.9.5, block P4a).

Backs up the Personal store (garmin_data/personal/, sole owner of the files: garmin_personal_writer.py) the
way raw/ and the bulk store are backed up:

  personal/raw/garmin_personal_YYYY-MM-DD.json            backup/personal/raw/YYYY-MM/ -> personal_raw_backup_YYYY-MM.zip
  personal/source/garmin_personal_source_YYYY-MM-DD.json  backup/personal/source/YYYY-MM/ -> personal_source_backup_YYYY-MM.zip
      Day files: the month-folder / monthly-ZIP flow of garmin_backup_common (shared with raw/, source/ and
      the bulk store). A day file that changed (a fuller day, a newer schema) replaces its copy.
  personal/personal_empty_answers.json                    backup/personal/personal_empty_answers.json
      The counter file of the Personal run (how often a day was answered empty). It has no date and changes
      with every run, so it is kept as one single copy, replaced when its content changed. The copy is
      replaced only by a file that is a JSON object with a whole-number schema_version (no bool); a damaged
      file leaves the copy as it is and is reported, a missing file does nothing. A file of a newer schema
      is a valid file and is copied byte for byte without being read further. One generation only: a valid
      file with wrong content replaces the good copy.

The day-file kinds look only for names of the form <prefix><YYYY-MM-DD>.json (the pattern is a date glob, not
the "*" of the plain kind): a stray file such as garmin_personal_source_*.json in personal/raw/ is not backed
up into a month folder of its own.

Reads the Personal store (read only) and writes only to backup/personal/. Imports garmin_config lazily (paths
at call time), garmin_backup_common and atomic_io (leaf nodes); no pipeline module, no quality log, and no key
or key store: nothing in the Personal files can name one (garmin_personal_writer), and this module does not look.

Everything here is non-fatal: an error ends in the returned numbers (and ok=False) and the log, nothing
raises (the one exception is the ValueError of read_day_copy for an unknown part, a mistake of the caller). backup_all() is for the caller to run; it does nothing, apart from looking, when the backup is complete.
Messages carry no value of a day (dates and file names at most).

Public API:
  backup_all(should_stop=None)    -> dict   copies what is missing, refreshes what changed, keeps the counter copy
  backup_counter(should_stop=None) -> dict  the counter file only
  read_day_copy(which, date_str)  -> bytes | None   "raw" | "source", from the backup
  read_counter_copy()             -> bytes | None   from the backup
  day_kinds()                     -> {"raw": BackupKind, "source": BackupKind}
"""

import json
import logging
import re
from dataclasses import dataclass

import atomic_io as aio
import garmin_backup_common as common

log = logging.getLogger(__name__)

LOG_PREFIX = "backup_personal"

_DATE_GLOB = "[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]"
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}", re.ASCII)


def _cfg():
    import garmin_config as cfg
    return cfg


@dataclass(frozen=True)
class _DayKind(common.BackupKind):
    """A BackupKind that looks only for <prefix><YYYY-MM-DD><suffix>, never for another name that starts the same."""

    @property
    def pattern(self) -> str:
        return f"{self.prefix}{_DATE_GLOB}{self.suffix}"


# ══════════════════════════════════════════════════════════════════════════════
#  The day files (month-folder / monthly-ZIP flow of garmin_backup_common)
# ══════════════════════════════════════════════════════════════════════════════

def day_kinds() -> dict:
    """The two kinds of day file of the Personal store, built from the paths of garmin_config now."""
    cfg = _cfg()
    return {
        "raw": _DayKind(
            area="personal-raw", src_dir=cfg.PERSONAL_RAW_DIR, backup_dir=cfg.PERSONAL_RAW_BACKUP_DIR,
            prefix=cfg.PERSONAL_FILE_PREFIX, zip_prefix="personal_raw_backup_",
            is_valid=common.is_dated_object, log_prefix=LOG_PREFIX),
        "source": _DayKind(
            area="personal-source", src_dir=cfg.PERSONAL_SOURCE_DIR, backup_dir=cfg.PERSONAL_SOURCE_BACKUP_DIR,
            prefix=cfg.PERSONAL_SOURCE_FILE_PREFIX, zip_prefix="personal_source_backup_",
            is_valid=common.is_dated_object, log_prefix=LOG_PREFIX),
    }


def read_day_copy(which: str, date_str: str) -> bytes | None:
    """
    The backup copy of one day file ("raw" or "source"); None if there is none, and None for a date that is no
    YYYY-MM-DD with ASCII digits (so a text with a path in it never reaches the file system). A part that is not
    "raw" or "source", of any type, is a ValueError (a mistake of the caller); the paths of garmin_config are not
    caught here.
    """
    kinds = day_kinds()
    if not isinstance(which, str) or which not in kinds:
        raise ValueError(f"which must be one of {sorted(kinds)}, not {which!r}")
    if not isinstance(date_str, str) or not _DATE_RE.fullmatch(date_str):
        return None
    kind = kinds[which]
    return common.read_copy(kind, f"{kind.prefix}{date_str}{kind.suffix}")


# ══════════════════════════════════════════════════════════════════════════════
#  The counter file (one copy, replaced when its content changed)
# ══════════════════════════════════════════════════════════════════════════════

def _counter_paths():
    """(the counter file of the store, its copy in the backup), built from garmin_config now."""
    cfg = _cfg()
    return (cfg.PERSONAL_DIR / cfg.PERSONAL_EMPTY_FILE_NAME,
            cfg.PERSONAL_BACKUP_DIR / cfg.PERSONAL_EMPTY_FILE_NAME)


def _counter_valid(data: bytes) -> bool:
    """A JSON object with a whole-number schema_version (a bool is none). The rest of the content is not looked at."""
    try:
        doc = json.loads(data.decode("utf-8"))
    except Exception:
        return False
    version = doc.get("schema_version") if isinstance(doc, dict) else None
    return isinstance(version, int) and not isinstance(version, bool)


def backup_counter(should_stop=None) -> dict:
    """
    Keeps one copy of the counter file in backup/personal/.

    Returns {"copied", "present", "failed", "damaged", "stopped"} (0 or 1 each, "stopped" a bool):
      copied    the copy was written now (it was missing or differed)
      present   the copy was there and equal
      failed    the file or the copy could not be read, or the copy could not be written
      damaged   the file is no valid counter file: the copy is left as it is
      stopped   should_stop() answered True before the copy was written
    No counter file: all zero, no message. should_stop is asked only when there is something to write.
    Never raises.
    """
    result = {"copied": 0, "present": 0, "failed": 0, "damaged": 0, "stopped": False}
    try:
        src, dst = _counter_paths()
        if not src.is_file():
            return result
        try:
            data = src.read_bytes()
        except OSError as e:
            log.error(f"  {LOG_PREFIX}: the counter file could not be read: {type(e).__name__}: {e}")
            result["failed"] = 1
            return result
        if not _counter_valid(data):
            log.error(f"  {LOG_PREFIX}: the counter file is not valid (no JSON object with a whole-number "
                      f"schema_version) — the backup copy is left as it is")
            result["damaged"] = 1
            return result
        if dst.is_file():
            try:
                if dst.read_bytes() == data:
                    result["present"] = 1
                    return result
            except OSError as e:
                log.warning(f"  {LOG_PREFIX}: the counter copy could not be read ({type(e).__name__}: {e}) — "
                            f"it is written anew")
        if should_stop is not None and should_stop():
            result["stopped"] = True
            return result
        aio.write_atomic(dst, data, fsync=aio.FSYNC_SOFT, attempts=aio.REPLACE_ATTEMPTS, pause_s=aio.REPLACE_PAUSE_S)
        result["copied"] = 1
        return result
    except Exception as e:
        log.error(f"  {LOG_PREFIX}: the counter file could not be backed up: {type(e).__name__}: {e}")
        result["failed"] = 1
        return result


def read_counter_copy() -> bytes | None:
    """The backup copy of the counter file; None if there is none or it cannot be read (a warning then)."""
    try:
        dst = _counter_paths()[1]
        if not dst.is_file():
            return None
        return dst.read_bytes()
    except Exception as e:
        log.warning(f"  {LOG_PREFIX}: could not read the counter copy: {type(e).__name__}: {e}")
        return None


# ══════════════════════════════════════════════════════════════════════════════
#  All of it
# ══════════════════════════════════════════════════════════════════════════════

def _stopped(should_stop) -> bool:
    return should_stop is not None and should_stop()


def backup_all(should_stop=None) -> dict:
    """
    Brings the backup of the whole Personal store up to date: copies the day files that have no backup,
    refreshes the ones that changed, keeps the copy of the counter file.

    Returns {"raw": {...}, "source": {...}, "counter": {...}, "ok": bool, "stopped": bool}:
      raw / source  {"copied", "skipped", "failed", "refreshed", "unreadable", "errors"} (the results of backfill
                    and refresh of garmin_backup_common; a step that had nothing to do is not run and counts
                    zero), or {"error": text} when the part itself failed
      counter       the result of backup_counter()
      ok            nothing failed anywhere (no failed file, no error, no damaged counter file, no part that
                    raised); a stop is not a failure
      stopped       should_stop() answered True; later parts were not started and have no key in the result (a
                    caller reads "counter" with .get). It is asked only before a part that has work, never when
                    everything is backed up
    Never raises.
    """
    out: dict = {"ok": True, "stopped": False}
    try:
        kinds = day_kinds()
    except Exception as e:
        log.error(f"  {LOG_PREFIX}: the paths of the Personal store could not be read: {type(e).__name__}: {e}")
        return {"raw": {"error": str(e)}, "source": {"error": str(e)}, "counter": {"error": str(e)},
                "ok": False, "stopped": False}

    for which, kind in kinds.items():
        try:
            # Look first, work only when there is something to do (backfill and refresh log a line at info
            # level every time they run); the stop request is asked only when there is work.
            part = {"copied": 0, "skipped": 0, "failed": 0, "refreshed": 0, "unreadable": 0, "errors": 0}
            missing = common.check_backfill_needed(kind)
            outdated, unreadable = common.find_outdated(kind)
            if (missing or outdated or unreadable) and _stopped(should_stop):
                out["stopped"] = True
                break
            if missing:
                part.update(common.backfill(kind))
            if outdated or unreadable:
                part.update(common.refresh(kind))
        except Exception as e:
            log.error(f"  {LOG_PREFIX}: {which} could not be backed up: {type(e).__name__}: {e}")
            out[which] = {"error": f"{type(e).__name__}: {e}"}
            out["ok"] = False
            continue
        out[which] = part
        if part["failed"] or part["errors"]:
            out["ok"] = False
        if part["copied"] or part["refreshed"] or part["failed"] or part["errors"] or part["unreadable"]:
            log.info(f"  {LOG_PREFIX}: {which} — {part['copied']} copied, {part['refreshed']} refreshed, "
                     f"{part['unreadable']} unreadable, {part['failed'] + part['errors']} failed")

    if not out["stopped"]:
        counter = backup_counter(should_stop)
        out["counter"] = counter
        out["stopped"] = counter["stopped"]
        if counter["failed"] or counter["damaged"]:
            out["ok"] = False
        if counter["copied"]:
            log.info(f"  {LOG_PREFIX}: counter file — copied")
    return out
