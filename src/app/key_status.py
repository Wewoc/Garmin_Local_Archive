#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
app/key_status.py

The state of the stored Personal API key, as the key mask of variant B needs it (v1.7.9.7, block P6d-1).
A leaf without Qt: the mask (P6d-2) asks it what to show and which buttons make sense, and turns the
runtime the user picked into an expiry date. Nothing here writes, logs or prints.

describe(today=None) -> dict
    state       "no_key" | "stored" | "expiring" | "expired" | "unreadable"
    expires     the stored expiry date as "YYYY-MM-DD", or None
    days_left   whole days from today to the expiry date (negative once it has passed), or None
    text        one fixed English sentence for the state (the date and the day count are the only
                inserted parts, both made here)
    warn        True for "expiring", "expired" and "unreadable"
    can_save    always True (a new key can always be entered)
    can_test    True for "stored", "expiring" and "expired" (the expiry date is what the user estimated
                from the runtime picked on the Garmin Connect website; the connection test gives the
                real answer, so an "expired" key is still testable)
    can_remove  True for everything but "no_key"
  "expiring" means 0 to garmin_personal_key.EXPIRY_WARNING_DAYS days left (the day of expiry included),
  "expired" fewer than 0. A stored key without an expiry date is "stored" with days_left None.
  The result never contains the key, an exception text or a path. describe() never raises an Exception:
  whatever goes wrong while reading the store is "unreadable" (the user can remove the entry and enter
  the key again; the key is not shown again by design). A wrong type for `today` is the one ValueError
  (a programming error, fixed text); it is raised before anything is read.

expiry_from_choice(choice, today=None) -> date
    choice is one of RUNTIME_CHOICES ("30 days", "90 days", "180 days", "1 year": today plus 30, 90, 180
    and 365 days) or a "YYYY-MM-DD" text (the exact day; today or later). Anything else, also a day in the
    past or a date that does not exist, is a ValueError with a fixed text that does not quote the value.

How the state is read: garmin_personal_key.key_info() is asked ONCE. It returns the expiry date or the
fixed error text of the key store, never the key; this module therefore never holds the key, not even
for a moment. (get_key_status() followed by get_expiry() would be two reads, and get_expiry() reports
every read failure as "no date".) The key module is not changed by this module; it stays the sole
authority over the file. EXPIRY_WARNING_DAYS is read from there too, so the limit exists once.

Precondition for the caller (the key mask, P6d-2): the key store lives in cfg.LOG_DIR and the key module
reads cfg.LOG_DIR at the time of the call. The mask must first do what every other entry of the app does
before it reads the archive: set GARMIN_OUTPUT_DIR from the settings and reload garmin_config. Without it
describe() looks at whatever folder cfg held when the program started.

garmin_personal_key is imported inside describe(), like a_only_guard does with build_variant, so this
module can be imported before sys.path is fully wired up.
"""

import re
from datetime import date, timedelta

RUNTIME_CHOICES = ("30 days", "90 days", "180 days", "1 year")
_RUNTIME_DAYS = {"30 days": 30, "90 days": 90, "180 days": 180, "1 year": 365}

STATES = ("no_key", "stored", "expiring", "expired", "unreadable")

_ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")   # strict: date.fromisoformat also takes "20261231" and week dates

_TXT_NO_KEY = "No Personal API key is stored."
_TXT_STORED = "A Personal API key is stored; it expires on {date} ({days} days left)."
_TXT_STORED_NO_DATE = "A Personal API key is stored; no expiry date is saved."
_TXT_EXPIRING = "The Personal API key expires on {date} ({days} days left); create a new key on the Garmin Connect website."
_TXT_EXPIRED = "The Personal API key expired on {date}; create a new key on the Garmin Connect website."
_TXT_UNREADABLE = "The stored Personal API key could not be read; remove it and enter a new one."

_TXT_TODAY = "today must be a date"
_TXT_CHOICE = "The runtime must be one of 30 days, 90 days, 180 days, 1 year, or a date as YYYY-MM-DD."
_TXT_BAD_DATE = "The expiry date is not a valid date (use YYYY-MM-DD)."
_TXT_PAST = "The expiry date is in the past."


def _today(today) -> date:
    """`today` or the real date. A datetime (or any subclass of date) is not a date here."""
    if today is None:
        return date.today()
    if type(today) is not date:
        raise ValueError(_TXT_TODAY)
    return today


def _result(state: str, expires: date | None = None, days: int | None = None) -> dict:
    if state == "no_key":
        text = _TXT_NO_KEY
    elif state == "stored":
        text = _TXT_STORED_NO_DATE if expires is None else _TXT_STORED.format(date=expires.isoformat(), days=days)
    elif state == "expiring":
        text = _TXT_EXPIRING.format(date=expires.isoformat(), days=days)
    elif state == "expired":
        text = _TXT_EXPIRED.format(date=expires.isoformat())
    else:
        text = _TXT_UNREADABLE
    return {
        "state": state,
        "expires": None if expires is None else expires.isoformat(),
        "days_left": days,
        "text": text,
        "warn": state in ("expiring", "expired", "unreadable"),
        "can_save": True,
        "can_test": state in ("stored", "expiring", "expired"),
        "can_remove": state != "no_key",
    }


def describe(today=None) -> dict:
    """The state of the stored key as a dict (see the module docstring). Never raises an Exception."""
    base = _today(today)                            # the one ValueError, before anything is read
    try:
        import garmin_personal_key as pk

        info, error = pk.key_info()                 # ONE read; the key itself never comes back
        warn_days = pk.EXPIRY_WARNING_DAYS
        if error is not None:
            return _result("unreadable")
        if info is None:
            return _result("no_key")
        expires = info["expires"]
        if expires is not None and type(expires) is not date:
            return _result("unreadable")
        if not isinstance(warn_days, int) or isinstance(warn_days, bool):
            return _result("unreadable")
        if expires is None:
            return _result("stored")
        days = (expires - base).days
    except Exception:                               # noqa: BLE001 — describe never raises an Exception; the text of one could quote the key
        return _result("unreadable")
    if days < 0:
        return _result("expired", expires, days)
    if days <= warn_days:
        return _result("expiring", expires, days)
    return _result("stored", expires, days)


def expiry_from_choice(choice, today=None) -> date:
    """The expiry date for a runtime word or a "YYYY-MM-DD" text (see the module docstring)."""
    base = _today(today)
    if isinstance(choice, str):
        days = _RUNTIME_DAYS.get(choice)
        if days is not None:
            return base + timedelta(days=days)
        if _ISO_DATE.fullmatch(choice):
            exact = None
            try:
                exact = date.fromisoformat(choice)
            except ValueError:
                pass                                # raised below with a fixed text (the library text quotes the value)
            if exact is None:
                raise ValueError(_TXT_BAD_DATE)
            if exact < base:
                raise ValueError(_TXT_PAST)
            return exact
    raise ValueError(_TXT_CHOICE)
