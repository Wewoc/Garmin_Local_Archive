#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
garmin_session_log.py — the session log file of one run (v1.7.9.7, block P6e-1)

A leaf for the entry point of the Personal run (garmin_personal_entry) and the flow of the Force-Refetch
(garmin_personal_force_run). It does what garmin_collector._start_session_log() and
_close_session_log() do, without importing the collector: one log file per run in log/recent/, a copy in log/fail/ when the
run had errors or incomplete days, and the old files of the same prefix cleaned up. The folders, the prefix and the number of
files to keep come from the caller; this module reads no setting.

    sl = session_log.start(cfg.LOG_RECENT_DIR, cfg.LOG_FAIL_DIR, "garmin")     # raises OSError if the folders or the file fail
    ...
    sl.close(had_errors=False, had_incomplete=False, keep=30)                  # never raises, may be called twice

start() puts a RedactFilter on the handler of the file before the handler is attached to the root logger, so that nothing
reaches the file unfiltered, whatever is registered with garmin_redact later (a registered secret is masked in every line).
The handler takes DEBUG and the format of the collector's session log.

close(): takes the handler from the root logger and closes it; then, if had_errors or had_incomplete, copies the file to the
fail folder (shutil.copy2); then keeps the newest `keep` files named "<prefix>_*.log" in the log folder (by modified time, the
file of this run is never deleted; keep below 1 is read as 1). Only a name of exactly the form "<prefix>_<YYYY-MM-DD>_<HHMMSS>.log"
counts: the prefix "garmin" does not touch "garmin_background_..." or "garmin_bulk_..." (the collector's clean-up pattern
"garmin_*.log" does). Every error of these steps is one warning line with the exception type only (an error text can carry a
path), a file that cannot be deleted does not stop the others; close() itself raises nothing.

Not covered: the console. The caller sets that up (logging.basicConfig) and masks it with a RedactFilter. garmin_redact is
imported in start(), not at the head of the file: it reads garmin_config when it is imported, and the caller sets the archive
folder first (daily_update does the same).

Limits: two runs of the same prefix that start in the same second open the same file (append mode, as in the collector). A file
that another process holds open cannot be deleted on Windows: it stays until a later run.
"""

import logging
import re
import shutil
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)

_FORMAT = "%(asctime)s %(levelname)s %(message)s"
_DATEFMT = "%Y-%m-%d %H:%M:%S"
_STAMP = r"_\d{4}-\d{2}-\d{2}_\d{6}\.log"                   # what follows the prefix in the name of a file of this module


class SessionLog:
    """The open session log of one run. Made by start(); close() ends it."""

    def __init__(self, handler: logging.FileHandler, path: Path, log_dir: Path, fail_dir: Path, prefix: str):
        self._handler = handler
        self.path = path
        self._log_dir = log_dir
        self._fail_dir = fail_dir
        self._prefix = prefix
        self._closed = False

    def close(self, had_errors: bool = False, had_incomplete: bool = False, keep: int = 30) -> None:
        """Ends the session log (see the module docstring). Never raises an Exception; a second call does nothing."""
        if self._closed:
            return
        self._closed = True
        try:
            logging.getLogger().removeHandler(self._handler)
            self._handler.close()
        except Exception as e:                              # noqa: BLE001 — close() raises nothing
            log.warning(f"  Could not close the session log ({type(e).__name__})")
        if had_errors or had_incomplete:
            try:
                shutil.copy2(self.path, self._fail_dir / self.path.name)
            except Exception as e:                          # noqa: BLE001
                log.warning(f"  Could not copy the session log to the failure folder ({type(e).__name__})")
        try:
            self._prune(keep)
        except Exception as e:                              # noqa: BLE001
            log.warning(f"  Could not clean up the session logs ({type(e).__name__})")

    def _prune(self, keep: int) -> None:
        keep = max(int(keep), 1)
        name = re.compile(re.escape(self._prefix) + _STAMP)
        dated = []
        for p in self._log_dir.iterdir():
            if p != self.path and name.fullmatch(p.name):
                try:
                    dated.append((p.stat().st_mtime, p))
                except OSError as e:
                    log.warning(f"  Could not look at an old session log ({type(e).__name__})")
        dated.sort(key=lambda item: item[0])
        for _mtime, old in dated[:max(len(dated) + 1 - keep, 0)]:     # this run's file counts as one of the kept files
            try:
                old.unlink(missing_ok=True)
            except OSError as e:
                log.warning(f"  Could not delete an old session log ({type(e).__name__})")


def start(log_dir, fail_dir, prefix: str) -> SessionLog:
    """Makes the folders and opens the file "<prefix>_<YYYY-MM-DD_HHMMSS>.log" in log_dir (UTF-8, DEBUG). Raises OSError when a
    folder or the file cannot be made. The handler carries a RedactFilter before it is attached to the root logger."""
    import garmin_redact as redact                           # here, not at the head of the file (see the module docstring)

    log_dir, fail_dir = Path(log_dir), Path(fail_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    fail_dir.mkdir(parents=True, exist_ok=True)
    path = log_dir / f"{prefix}_{datetime.now().strftime('%Y-%m-%d_%H%M%S')}.log"
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setLevel(logging.DEBUG)
    handler.setFormatter(logging.Formatter(_FORMAT, datefmt=_DATEFMT))
    handler.addFilter(redact.RedactFilter())
    logging.getLogger().addHandler(handler)
    return SessionLog(handler, path, log_dir, fail_dir, prefix)
