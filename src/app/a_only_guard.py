#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
app/a_only_guard.py

The one check the entry points of the app share when they need the garminconnect access of variant A
(v1.7.9.7, block P6b-2). In variant B (the official Personal API with the user's own key) the six
buttons that start that access -- Sync Garmin, Update Live, the connection test, the background timer,
the Capability Scan and the Force-Refetch of build A -- do not start anything: they write one line to
the log and return, the same way they already do for "Email or password missing". Three of them have a path of their own
in variant B and are the exception: since block P6e-2 Sync Garmin starts the Personal run entry instead, since block
P6f-2 the Force-Refetch runs the Personal flow, and since v1.7.9.12 Update Live fetches through the Personal API
(see route() below); the other three stay as described.

This is the friendly layer. The hard layer is garmin_api.login() (block P6b-1): it refuses a login in
variant B whatever called it, so an entry point missed here still cannot reach Garmin.

Why a module and not a method of the app object: the panel tests give a panel a MagicMock as the app,
and app.blocked(...) on a MagicMock is always truthy -- every button would look blocked. A function that
takes the app (only to call app._log) cannot be fooled that way.

Unknown variant: garmin_api.login() lets the ValueError of build_variant through (a loud early error,
N5). Here, in a Qt slot, the same error would be an unhandled exception; so the user gets one fixed line
that names the constant and the button stays blocked. Variant A is never blocked.

route() (v1.7.9.7, blocks P6e-2 and P6f-2) is for the entry points that have a path of their own in variant B: Update
Live (app/outputs/sync.run_live_fetch), Sync
Garmin and the Daily Sync chain start the Personal run entry there instead of the collector, the Force-Refetch runs
the Personal flow (app/outputs/force_refetch_personal.py). It tells the
caller which way to go -- "A", "B", or None for an unknown variant (the same fixed line as blocked(), the
caller stops) -- and logs nothing for A and B. The other three entry points keep blocked().

build_variant is imported inside the function, like _client_loader does for its modules, so this module
stays importable before sys.path is fully wired up (garmin/ is put on it by the program start).
"""


_UNKNOWN_VARIANT_LINE = ("\u2717 The build variant is not known (BUILD_VARIANT in garmin/build_variant.py "
                         "must be \"A\" or \"B\"). Nothing was started.")


def blocked(app, what: str) -> bool:
    """True if the caller must stop; the reason is already in the log.

    what: a fixed word of the caller ("Sync Garmin", "The background timer", ...) -- never data, a path
    or a key. It is inserted into the sentence unchanged. app: only app._log(text) is used.
    Variant A: False, nothing logged. Variant B: True, one line. Unknown variant: True, one fixed line.
    """
    import build_variant

    try:
        notice = build_variant.a_only_notice(what)
    except ValueError:
        app._log(_UNKNOWN_VARIANT_LINE)
        return True
    if notice is None:
        return False
    app._log("✗ " + notice)
    return True


def route(app):
    """The way for an entry point with a path of its own in variant B: "A", "B" or None.

    "A" / "B": nothing is logged. None: the variant is not known, one fixed line is in the log and the caller
    must stop and start nothing. Any other error is not caught (a wrong build_variant is the only expected one).
    """
    import build_variant

    try:
        personal = build_variant.is_personal_variant()
    except ValueError:
        app._log(_UNKNOWN_VARIANT_LINE)
        return None
    return "B" if personal else "A"
