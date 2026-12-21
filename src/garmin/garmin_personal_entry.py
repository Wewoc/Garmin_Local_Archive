#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
garmin_personal_entry.py — the entry point of the Personal API run (v1.7.9.7, block P6e-1)

The script the app starts for a run of Build B (the Sync buttons, P6e-2; like garmin_collector.py for Build A), and that
daily_update calls in-process (P6e-3b). It does what run_personal() does not do itself: console logging, the session log
file with the masking of secrets, the exit code and the two flags of a run that ended with exit code 0.

    main(stop_event=None) -> dict  # a threading.Event (or anything with is_set()) or None; the flags, see step 5

Steps
-----
 1. logging.basicConfig as in the collector (the app reads the console), a RedactFilter on every handler of the root logger.
 2. The session log (garmin_session_log.start): log/recent/<prefix>_<time>.log, prefix GARMIN_SESSION_LOG_PREFIX. If it cannot be
    made, nothing is fetched: one fixed line (the exception type only) and exit 1. A run without its log would be a run nobody
    can read afterwards.
 3. orchestrator.run_personal(stop_event). The result is a dict of counts and fixed words; this module logs one line made of
    the exit code and the stop reason, nothing else of it.
 4. In every case, also after a KeyboardInterrupt: the session log is closed (an exception that leaves run_personal gets one line with its
    type in the file first, then goes on upwards). It is copied to log/fail when the run ended with an
    exit code other than 0, with errors, with incomplete days, or did not return a result at all; the files of this prefix beyond
    LOG_RECENT_MAX are removed.
 5. Exit code: main() returns normally when the exit code of the run is 0 and raises SystemExit(exit_code) otherwise (1 the start
    failed, also "locked"; 2 a stop by the key, Garmin or the budget; 3 an abort). That is what the collector does, and what
    daily_update's _run_garmin_sync() and the app's _run() already read.
    On the normal return main() hands back {"had_errors": bool, "had_incomplete": bool}, the two flags of the result and
    nothing else (no text, no count: nothing that could carry a value). A run with exit code 0 can still have had errors or
    incomplete days; its session log then sits in log/fail, and this return is the only way for a caller in the same process
    (daily_update, P6e-3b) to see it. The callers that do not need it ignore the return value (the app's script call, the
    standalone _run_module). It is not returned on an exit code other than 0 (SystemExit) or on an exception.

No variant check here: the callers decide whether the Personal run is the right run (P6e-2, P6e-3). Started by hand in Build A it
ends without a key (exit 2, reason "key") and writes nothing but the Personal store.

The key and the token are read and registered in the orchestrator's modules, never here; this module itself imports neither the key
module, the API modules of Build A, the collector nor keyring (the orchestrator pulls in the key module, which loads keyring only
inside its functions; garmin_api and the collector are not loaded).

Limits: the traceback of an unhandled error that leaves main() goes to stderr through sys.excepthook, past every RedactFilter (see the
docstring of garmin_redact; the same holds for warnings.warn without captureWarnings and for a logger with its own handler and
propagate=False); no key is expected in such a text. Two runs that start in the same second with the same prefix write to
the same file (the second one is refused by the lock).
"""

import logging
import sys

import garmin_config as cfg
import garmin_personal_orchestrator as orch
import garmin_redact as redact
import garmin_session_log as session_log

log = logging.getLogger(__name__)

_TXT_NO_LOG = "The Personal run did not start: the session log could not be made ({kind})"


def _mask_root_handlers() -> None:
    """A RedactFilter on every handler of the root logger that has none (the console handler of basicConfig)."""
    for handler in list(logging.getLogger().handlers):
        if not any(isinstance(f, redact.RedactFilter) for f in list(handler.filters)):
            handler.addFilter(redact.RedactFilter())


def main(stop_event=None) -> dict:
    logging.basicConfig(
        level=getattr(logging, cfg.LOG_LEVEL, logging.INFO),
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    _mask_root_handlers()
    try:
        session = session_log.start(cfg.LOG_RECENT_DIR, cfg.LOG_FAIL_DIR, cfg.SESSION_LOG_PREFIX)
    except Exception as e:                                  # noqa: BLE001 — only the type is logged, an error text can carry a path
        log.error(f"  {_TXT_NO_LOG.format(kind=type(e).__name__)}")
        sys.exit(1)

    result = None
    try:
        result = orch.run_personal(stop_event)
        log.info(f"  Personal run finished: exit code {result['exit_code']}, reason {result['stop_reason'] or 'none'}")
    except BaseException as e:                              # noqa: BLE001 — a line for the file, then on: the type only, an error text can carry a value
        log.error(f"  The Personal run ended without a result ({type(e).__name__})")
        raise
    finally:
        exit_code = result["exit_code"] if result is not None else 1
        session.close(had_errors=result is None or exit_code != 0 or bool(result["had_errors"]),
                      had_incomplete=result is not None and bool(result["had_incomplete"]),
                      keep=cfg.LOG_RECENT_MAX)
    if exit_code != 0:
        sys.exit(exit_code)
    return {"had_errors": bool(result["had_errors"]), "had_incomplete": bool(result["had_incomplete"])}


if __name__ == "__main__":
    main()
