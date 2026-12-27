#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
build_b.py — the variant B part of build_all.py (v1.7.9.8, P7.3)

The working folder stays variant A. B is built from a copy in a new temp folder: the src tree without build outputs
plus the files of the project folder, the constant set to B in the copy. There the B suites run with the python of
the B venv (no garminconnect), then both B targets are built and checked, and only the four B release files come
back to src/. The copy is removed after a success and kept after a failure.
"""

import hashlib
import os
import re
import shutil
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import build_venv

_SKIP_ANYWHERE = ("__pycache__", ".pytest_cache", ".ruff_cache", ".hypothesis")
_SKIP_SUFFIXES = (".log", ".exe", ".zip", ".sha256", ".pyc")
_SKIP_TOP = ("scripts", "info", "build", "coverage_out")   # outputs directly in src/
_EXE_KEYS = ("zip", "checksum")


def make_copy(src: Path) -> Path:
    """A new temp folder with src/ (without build outputs) and the files of the project folder. Returns <copy>/src."""
    src = src.resolve()
    base = Path(tempfile.mkdtemp(prefix="gla_build_b_"))

    def ignore(folder, names):
        top = Path(folder).resolve() == src
        return [n for n in names
                if n in _SKIP_ANYWHERE or n.endswith(_SKIP_SUFFIXES)
                or (top and (n in _SKIP_TOP or n.startswith(("build_", "Garmin_Local_Archive"))))]

    shutil.copytree(src, base / "src", ignore=ignore)
    for f in src.parent.iterdir():
        if f.is_file() and not f.name.endswith(_SKIP_SUFFIXES):
            shutil.copy2(f, base / f.name)
    return base / "src"


def check_release_files(root: Path, started: float) -> list:
    """The eight release files in root. Returns what is wrong (empty = all good): each ZIP and its .sha256 exists, was
    written by this run, the sum fits, the ZIP holds the EXE under the name of its variant and the constant of that
    variant."""
    wrong = []
    for variant in ("A", "B"):
        names = build_venv.names_for(variant)
        for target, inside in (("t2", "scripts/garmin/build_variant.py"),
                               ("t3", "_internal/scripts/garmin/build_variant.py")):
            zip_path, sum_path = root / names[f"{target}_zip"], root / names[f"{target}_checksum"]
            missing = [p.name for p in (zip_path, sum_path) if not p.is_file()]
            if missing:
                wrong += [f"{n}: missing" for n in missing]
                continue
            # 2 s: the time stamp of some file systems is that coarse
            wrong += [f"{p.name}: not written by this run" for p in (zip_path, sum_path)
                      if p.stat().st_mtime < started - 2]
            if sum_path.read_text(encoding="ascii").split()[0:1] != [hashlib.sha256(zip_path.read_bytes()).hexdigest()]:
                wrong.append(f"{sum_path.name}: does not fit {zip_path.name}")
            with zipfile.ZipFile(zip_path) as zf:
                members = set(zf.namelist())
                if names[f"{target}_exe"] not in members:
                    wrong.append(f"{zip_path.name}: {names[f'{target}_exe']} is not inside")
                text = zf.read(inside).decode("utf-8") if inside in members else ""
            found = re.findall(r'^BUILD_VARIANT = "(\w*)"', text, re.M)
            if found != [variant]:
                wrong.append(f"{zip_path.name}: the variant inside is {found}, expected {variant}")
    return wrong


def exe_paths(root: Path, variant: str) -> list:
    """The four built EXE files of one variant."""
    names = build_venv.names_for(variant)
    folder = root / names["t3_exe"][:-4]
    return [root / names["t2_exe"], folder / names["t3_exe"], root / "daily_update.exe", root / "mcp_server.exe"]


def check_exe_content(root: Path, variant: str, venv_python: Path, run) -> None:
    """exe_modules.py on the four EXE files of the variant, with the python of its venv. Ends the program if not ok."""
    script = Path(__file__).parent / "exe_modules.py"
    if run([str(venv_python), str(script), variant] + [str(p) for p in exe_paths(root, variant)]) != 0:
        print(f"\n  ✗ The content of the variant {variant} EXE files is not as expected.")
        sys.exit(1)


def build(root: Path, run, phase) -> None:
    """Builds variant B from a copy and puts its four release files into root. run and phase come from build_all."""
    phase("Variant B: copy of the tree ...")
    copy = make_copy(root)
    print(f"  Copy: {copy.parent}")

    def step(title, cmd, **kwargs):
        phase(f"Variant B: {title} ...")
        if run(cmd, cwd=copy, **kwargs) != 0:
            print(f"\n  ✗ Variant B: {title} failed. The copy is kept for a look: {copy.parent}")
            sys.exit(1)

    step("selecting B in the copy", [sys.executable, str(copy / "compiler" / "select_variant.py"), "B"])
    if (build_venv.tree_variant(copy), build_venv.tree_variant(root)) != ("B", "A"):
        print("\n  ✗ Variant B: the copy is not B or the working folder is not A.")
        sys.exit(1)
    phase("Variant B: build venv without garminconnect ...")
    venv_python = build_venv.ensure_build_venv(copy, step="B")
    step("test suites (run_tests.ps1 -Variant B)",
         ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(copy / "run_tests.ps1"),
          "-Variant", "B", "-Python", str(venv_python)],
         env_extra={"QT_QPA_PLATFORM": os.environ.get("QT_QPA_PLATFORM", "offscreen")})
    step("Target 2", [sys.executable, str(copy / "compiler" / "build.py")])
    step("Target 3", [sys.executable, str(copy / "compiler" / "build_standalone.py")])
    step("output validation", [sys.executable, str(copy / "tests" / "test_build_output.py")])
    step("T3.1 self-test", [str(exe_paths(copy, "B")[1]), "--self-test"])
    phase("Variant B: content of the EXE files ...")
    check_exe_content(copy, "B", venv_python, run)

    names = build_venv.names_for("B")
    for target in ("t2", "t3"):
        for kind in _EXE_KEYS:
            shutil.copy2(copy / names[f"{target}_{kind}"], root / names[f"{target}_{kind}"])

    time.sleep(1)   # a virus scanner may still hold a file of the copy
    shutil.rmtree(copy.parent, ignore_errors=True)
    if copy.parent.exists():
        print(f"  ⚠ The copy could not be removed completely: {copy.parent}")
