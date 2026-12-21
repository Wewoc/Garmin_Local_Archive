#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
app/key_mask_wiring.py

The one place where the key mask of variant B meets the real key store (v1.7.9.7, block P6d-2b).
app/key_mask.py is a widget that gets every action handed in as a function; this module hands in the real ones.
It is imported only by app/panel_settings.py, and only inside the method that builds the mask in variant B
(guard 7l in tests/test_static.py): variant A never loads it.

make_key_mask(app, parent=None) -> KeyMask
    get_base_dir     lambda: app.settings.get("base_dir", "")  the data folder as the program holds it (the SAVED
                     settings, not the text field of the settings panel; the panel calls refresh() after a save)
    apply_base_dir   archive_env.apply_base_dir                 the key store lives in cfg.LOG_DIR
    store_key        garmin_personal_key.store_key
    clear_key        garmin_personal_key.clear_key
    test_connection  a wrapper around garmin_personal_api.test_connection: it writes the fixed text of the answer
                     to the app log ("Personal API connection test: <text>") through app._log_bg (thread-safe: the
                     test runs in a thread) and returns (ok, text) unchanged. The text comes from the API module
                     (fixed sentences, at most "HTTP <status>"); it never holds the key or the token, and the log
                     masks registered secrets on top.
    dispatch         app._dispatch                               runs a function on the Main Thread
    confirm          a question box (QMessageBox.question) whose default answer is "No"
    colors           the text, secondary text and warning colours of the app
    is_busy          lambda: bool(app._is_running() or app._ctx_running)   True while a sync, a context sync or another run
                     is under way: the mask then neither applies the data folder nor touches the key (the same rule as the
                     Sync button of variant B and the Force-Refetch)

garmin_personal_key and garmin_personal_api are imported inside make_key_mask() only: the module can be imported
without them, and neither is imported at all unless a mask is built. Nothing here calls store_key or clear_key; they
are only handed over. This module opens no file, sets no environment variable, writes no log of its own and keeps no
copy of anything the mask handles.
"""

from PyQt6.QtWidgets import QMessageBox

from . import archive_env
from .key_mask import KeyMask

_TXT_LOG = "Personal API connection test: "
_TXT_TITLE = "Personal API key"


def make_key_mask(app, parent=None) -> KeyMask:
    """The key mask wired to the real key store, the real API test and the app log (see the module docstring)."""
    import garmin_personal_api as pa
    import garmin_personal_key as pk

    def _get_base_dir():
        return app.settings.get("base_dir", "")

    def _test_connection():
        ok, text = pa.test_connection()             # never raises; fixed sentences only
        if isinstance(text, str):
            app._log_bg(_TXT_LOG + text)
        return ok, text

    def _is_busy():
        return bool(app._is_running() or app._ctx_running)

    def _confirm(text):
        yes, no = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
        return QMessageBox.question(app, _TXT_TITLE, text, yes | no, no) == yes

    return KeyMask(parent, get_base_dir=_get_base_dir, apply_base_dir=archive_env.apply_base_dir,
                   store_key=pk.store_key, clear_key=pk.clear_key, test_connection=_test_connection,
                   dispatch=app._dispatch, confirm=_confirm, is_busy=_is_busy,
                   colors={"text": app.TEXT, "text2": app.TEXT2, "warn": app.YELLOW})
