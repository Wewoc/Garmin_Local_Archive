#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
app/archive_env.py

The one place that points the running process at the data folder of the settings (v1.7.9.7, shared helper
before the key mask P6d-2). A leaf with lazy imports only: it can be imported before sys.path is fully wired up.

apply_base_dir(base_dir) -> module
    Sets the environment variable GARMIN_OUTPUT_DIR to `base_dir`, reloads garmin_config (it derives BASE_DIR, LOG_DIR,
    RAW_DIR ... from that variable at import time) and returns the reloaded module. Nothing else: no other variable,
    no other module, no log, no folder is made.
    `base_dir` must be a non-empty text. Anything else (an empty or blank text, None, a number, a Path, a list ...)
    is a ValueError with a fixed text that does not quote the value, raised BEFORE anything is changed. There is no
    silent fall-back to ~/local_archive: a missing data folder must stop the caller, not send its data to the
    default folder.

The pre-step "set GARMIN_OUTPUT_DIR, reload garmin_config" is copied in 13 places of app/ (the list is pinned by
guard 7i in tests/test_static.py; one of them, the live fetch, goes through garmin_app_controller.apply_env() since
v1.7.9.9, the helper for a whole set of variables); new code calls this helper instead of making a 14th copy. The old places still
work as they are; replacing them is a separate, later step (one file at a time, with tests of the old behaviour first).
Callers that rely on the old fall-back (s.get("base_dir", "") gives "" and garmin_config then uses ~/local_archive)
would see a ValueError here; that decision belongs to the step that replaces the place.

Process-wide state: the environment and the module garmin_config are shared by every thread of the program, exactly
as in the old places. Modules that did "from garmin_config import X" keep the old value of X; that is unchanged too.
Tests of code that calls this helper replace it with a stand-in: a call with the base_dir of the real settings would
point garmin_config at the real archive.
"""

_TXT_BAD = "The data folder (base_dir) must be a non-empty text."


def apply_base_dir(base_dir):
    """Set GARMIN_OUTPUT_DIR to `base_dir`, reload garmin_config and return it (see the module docstring)."""
    if type(base_dir) is not str or not base_dir.strip():
        raise ValueError(_TXT_BAD)
    import importlib
    import os

    os.environ["GARMIN_OUTPUT_DIR"] = base_dir
    import garmin_config as cfg

    importlib.reload(cfg)
    return cfg
