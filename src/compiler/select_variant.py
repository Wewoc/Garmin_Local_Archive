#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
select_variant.py — choose the variant of this source tree (v1.7.9.7, block P6a)

    python compiler/select_variant.py A      write variant A (the garminconnect path, the default)
    python compiler/select_variant.py B      write variant B (the official Personal API)
    python compiler/select_variant.py --check   only read: print the variant and its requirements file

It rewrites exactly one line of src/garmin/build_variant.py: BUILD_VARIANT = "..." (the line ending stays). It stops with
exit 1 and leaves the file untouched if the variant is unknown or if the file does not hold that line exactly once.
It writes through a temporary file and os.replace, so the file is never half written.

It installs nothing and does not touch requirements.txt or requirements-personal.txt: the matching file is named at
the end, the install stays with the person (or with build_venv.py). Exit codes: 0 done, 1 refused, 2 wrong usage.
"""

import os
import re
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
GARMIN = SRC / "garmin"
if str(GARMIN) not in sys.path:
    sys.path.insert(0, str(GARMIN))

import build_variant  # noqa: E402  (src/garmin/build_variant.py: VARIANTS and REQUIREMENTS_BY_VARIANT)

VARIANT_FILE = GARMIN / "build_variant.py"
_LINE = re.compile(rb'BUILD_VARIANT = "[^"\r\n]*"')


class SelectError(ValueError):
    """The choice cannot be written (unknown variant, or the line is not there exactly once)."""


def _split(data: bytes):
    """The file as (lines with their endings, indexes of the BUILD_VARIANT lines)."""
    lines = data.splitlines(keepends=True)
    hits = [i for i, ln in enumerate(lines) if _LINE.fullmatch(ln.rstrip(b"\r\n"))]
    return lines, hits


def read_variant(path: Path = None) -> str:
    """The variant now written in the file. Raises SelectError if the line is not there exactly once."""
    path = VARIANT_FILE if path is None else path
    lines, hits = _split(Path(path).read_bytes())
    if len(hits) != 1:
        raise SelectError(f"{Path(path).name} holds {len(hits)} BUILD_VARIANT lines, expected exactly 1")
    return lines[hits[0]].rstrip(b"\r\n").split(b'"')[1].decode("ascii", "replace")


def requirements_for(variant: str) -> str:
    """The requirements file that belongs to a variant."""
    if variant not in build_variant.VARIANTS:
        raise SelectError(f"unknown variant {variant!r}, expected one of {build_variant.VARIANTS}")
    return build_variant.REQUIREMENTS_BY_VARIANT[variant]


def select(variant: str, path: Path = None) -> None:
    """Write the variant into the file. Nothing is written if anything is wrong."""
    path = VARIANT_FILE if path is None else Path(path)
    requirements_for(variant)  # raises SelectError for an unknown variant, before any file access
    data = path.read_bytes()
    lines, hits = _split(data)
    if len(hits) != 1:
        raise SelectError(f"{path.name} holds {len(hits)} BUILD_VARIANT lines, expected exactly 1")
    i = hits[0]
    ending = lines[i][len(lines[i].rstrip(b"\r\n")):]
    lines[i] = b'BUILD_VARIANT = "' + variant.encode("ascii") + b'"' + ending
    new = b"".join(lines)
    if new == data:
        return
    tmp = path.with_name(path.name + ".tmp")
    try:
        with open(tmp, "wb") as f:
            f.write(new)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    try:
        if argv == ["--check"]:
            variant = read_variant()
            print(f"{variant} {requirements_for(variant)}")
            return 0
        if len(argv) == 1 and not argv[0].startswith("-"):
            select(argv[0])
            print(f"{argv[0]} {requirements_for(argv[0])}")
            return 0
    except (SelectError, OSError) as e:
        print(f"select_variant: {e}", file=sys.stderr)
        return 1
    print("usage: python compiler/select_variant.py A|B|--check", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
