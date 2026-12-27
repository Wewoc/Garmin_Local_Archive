#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
exe_modules.py — what is inside a built EXE (v1.7.9.8, P7.3)

Run with the python of a build venv (it needs PyInstaller):
    python exe_modules.py A|B <exe> [<exe> ...]

Reads the module list of each EXE (its archive and the PYZ inside it). Pure Python packages are only there, not as
files of the release ZIP. Variant A must contain the garminconnect packages (the control that this check can see
them at all), variant B must contain none of them and must contain requests. Exit 0 as expected, 1 not (or an EXE
could not be read), 2 wrong usage.
"""

import sys

import build_manifest as manifest

GARMINCONNECT_PACKAGES = sorted({name.split(".")[0] for name in manifest.HIDDEN_IMPORTS_A_ONLY})


def top_names(exe_path) -> set:
    """The top-level package and file names in the EXE."""
    from PyInstaller.archive.readers import CArchiveReader
    archive = CArchiveReader(str(exe_path))
    names = set(archive.toc)
    for name, entry in archive.toc.items():
        if entry[-1] == "z":      # the PYZ with the Python modules
            names |= set(archive.open_embedded_archive(name).toc)
    return {n.replace("\\", "/").split("/")[0].split(".")[0] for n in names}


def problems(variant: str, names: set) -> list:
    """What is wrong with the names of one EXE of this variant; an empty list means as expected."""
    if variant == "A":
        return [f"{p} is missing" for p in GARMINCONNECT_PACKAGES if p not in names]
    if variant == "B":
        found = [f"{p} is inside" for p in GARMINCONNECT_PACKAGES if p in names]
        return found + [f"{p} is missing" for p in manifest.HIDDEN_IMPORTS_B_ADD if p not in names]
    raise ValueError(f"unknown variant {variant!r}")


def main(argv) -> int:
    if len(argv) < 2 or argv[0] not in ("A", "B"):
        print("usage: exe_modules.py A|B <exe> [<exe> ...]")
        return 2
    code = 0
    for path in argv[1:]:
        try:
            found = problems(argv[0], top_names(path))
        except Exception as exc:
            found = [f"could not be read ({type(exc).__name__}: {exc})"]
        if found:
            code = 1
            print(f"  ✗ variant {argv[0]} {path}: {', '.join(found)}")
        else:
            print(f"  ✓ variant {argv[0]} {path}: content as expected")
    return code


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
