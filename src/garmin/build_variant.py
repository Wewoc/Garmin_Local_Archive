# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

# build_variant.py
# Garmin Local Archive — which variant of the program this source tree is (v1.7.9.7, block P6a).
#
#   "A"  the garminconnect path (the unofficial library, login with e-mail and password). The default.
#   "B"  the official Personal API with the user's own key (Build B).
#
# One line below holds the choice. It is written by compiler/select_variant.py and by nobody else; to switch
# a source tree run:  python compiler/select_variant.py B   (or A).  The matching requirements file is named in
# REQUIREMENTS_BY_VARIANT; the variant B file is requirements.txt without garminconnect, and a test keeps the two
# files in step (tests/test_variant.py).
#
# The file lives in garmin/ on purpose: the collector runs as its own process (python <path>), and such a process
# finds only the folder of its script on sys.path, not src/ (where version.py lives). Everything that reads the choice —
# garmin_api.login(), scheduler/daily_update.py and the entry points of the app (app/a_only_guard.py) — finds it here.
#
# One check for all of them: a_only_notice(what). It returns None in variant A and a fixed sentence in variant B, so
# no entry point carries its own logic. `what` must be a fixed word of the caller, never data, a path or a key.
#
# The release files of the two variants differ by one suffix (v1.7.9.8, P7.1): ASSET_SUFFIX_BY_VARIANT here, the
# file names themselves in updater.release_names(suffix).
#
# No imports, no third-party code — safe for all build targets, like version.py.

BUILD_VARIANT = "A"

VARIANTS = ("A", "B")

REQUIREMENTS_BY_VARIANT = {"A": "requirements.txt", "B": "requirements-personal.txt"}

ASSET_SUFFIX_BY_VARIANT = {"A": "", "B": "_personal_API"}


def is_personal_variant() -> bool:
    """True if this source tree is variant B (the official Personal API), False if it is variant A.
    Any other value is an error and raises ValueError: a tree whose variant is unknown must stop, not
    quietly run as A (which would use the garminconnect path the user may have meant to leave out)."""
    if BUILD_VARIANT not in VARIANTS:
        raise ValueError(f"BUILD_VARIANT must be one of {VARIANTS}, found {BUILD_VARIANT!r}")
    return BUILD_VARIANT == "B"


def asset_suffix() -> str:
    """The suffix of this tree's release files: "" for variant A, "_personal_API" for variant B. A program updates
    itself only from files with its own suffix. An unknown variant raises ValueError (from is_personal_variant):
    it must never fall back to the files of A."""
    return ASSET_SUFFIX_BY_VARIANT["B" if is_personal_variant() else "A"]


def a_only_notice(what: str):
    """None in variant A. In variant B the fixed sentence that says `what` needs the garminconnect access of variant A
    and is not available here. The caller shows it or raises it; this function never raises for B.
    `what` is put into the sentence unchanged (no formatting step touches it) and must be a fixed word of the caller.
    An unknown variant raises ValueError (from is_personal_variant): the tree must stop, not run as A."""
    if not is_personal_variant():
        return None
    return (f"{what} needs the garminconnect access of variant A. This program is variant B "
            f"(the official Personal API with your own key), where it is not available.")
