#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
build_venv.py

Compiler-scoped helper — creates/reuses the isolated build venv used by
build.py (Target 2) and build_standalone.py (Target 3). Since v1.7.9.8
(P7.2) one venv per variant: the variant is the one written in the tree
that is being built (tree_variant()).

ensure_build_venv() previously existed as two identical copies (v1.7.3.2
dedup) — only the step-number prefix in the progress print differed
(build.py: 4 total steps, build_standalone.py: 3), now passed in by the
caller via `step`.
"""

import os
import subprocess
import sys
from pathlib import Path

import build_manifest as manifest
import select_variant   # also puts src/garmin on the path, where build_variant.py lies

sys.path.append(str(Path(__file__).parent.parent))   # src/: updater.py holds the release file names

import build_variant  # noqa: E402
import updater  # noqa: E402

# Exit 0 only if garminconnect cannot be found; any other exit code (found, or the check itself failed) stops a B build.
_NO_GARMINCONNECT = ("import importlib.util, sys; "
                     "sys.exit(3 if importlib.util.find_spec('garminconnect') else 0)")


def tree_variant(root: Path) -> str:
    """The variant written in root/garmin/build_variant.py — read from the file of the tree that is being built, not
    from an imported module. An unknown value raises select_variant.SelectError."""
    variant = select_variant.read_variant(root / "garmin" / "build_variant.py")
    select_variant.requirements_for(variant)   # raises for an unknown variant
    return variant


def names_for(variant: str) -> dict:
    """The release file names of a variant (v1.7.9.8, P7.3): updater.release_names(), the list the program's own
    update looks for. An unknown variant raises KeyError."""
    return updater.release_names(build_variant.ASSET_SUFFIX_BY_VARIANT[variant])


def venv_dir_for(variant: str) -> Path:
    """GLA_BUILD_VENV_DIR or manifest.BUILD_VENV_DIR; variant B gets the same path with BUILD_VENV_SUFFIX_B."""
    base = os.environ.get("GLA_BUILD_VENV_DIR") or manifest.BUILD_VENV_DIR
    return Path(base + (manifest.BUILD_VENV_SUFFIX_B if variant == "B" else ""))


def ensure_build_venv(root: Path, step: str) -> Path:
    """Creates (if missing) or reuses the isolated build venv of the tree's
    variant at venv_dir_for() (GLA_BUILD_VENV_DIR, if set, is used by
    build_all_github.py so a CI runner never touches the local dev
    machines' hardcoded D:\\Garmin\\.venv_gla), installs the variant's
    requirements file + PyInstaller into it, and returns its python.exe.
    For variant B it then stops the build if garminconnect is installed. Replaces the old
    check_dependencies()
    (garmin_collector-3_experiment, Baustein 27) — that function verified
    dependencies (pyinstaller/keyring/cryptography, or for T3 the
    narrower, drift-prone RUNTIME_DEPS copy) against whatever Python
    happened to be sys.executable, which on this machine also has an
    unrelated project's torch/pandas/scipy installed; PyInstaller was
    sweeping those into the build the moment HIDDEN_IMPORTS_COMMON/
    HIDDEN_IMPORTS_T3_EXTRA started requiring anthropic/openai (see
    PROTOKOLL_experiment.md, Baustein 26). Building against a venv
    containing ONLY requirements.txt's packages makes that structurally
    impossible, regardless of what else gets pip-installed globally on
    this machine later. venv creation itself still uses sys.executable
    (any Python can create a venv — that step never touches
    site-packages). Shared by both build.py (T2) and build_standalone.py
    (T3) — both build from the identical isolated environment; `step` is
    the caller's own progress-print prefix (e.g. "1/4" vs "1/3")."""
    print(f"\n[{step}] Checking build venv ...")
    variant = tree_variant(root)          # before anything is created or installed
    venv_dir = venv_dir_for(variant)
    print(f"  Variant {variant}")
    venv_python = venv_dir / "Scripts" / "python.exe"

    if not venv_python.exists():
        print(f"  Not found at {venv_dir} — creating ...")
        subprocess.check_call([sys.executable, "-m", "venv", str(venv_dir)])
        print("  ✓ venv created")
    else:
        print(f"  ✓ venv already exists — reusing: {venv_dir}")

    req_file = root.parent / select_variant.requirements_for(variant)
    print(f"  Installing/verifying {req_file} + PyInstaller in venv ...")
    subprocess.check_call([str(venv_python), "-m", "pip", "install", "-q",
                            "-r", str(req_file)])
    subprocess.check_call([str(venv_python), "-m", "pip", "install", "-q",
                            "pyinstaller"])
    if variant == "B" and subprocess.run([str(venv_python), "-I", "-c", _NO_GARMINCONNECT]).returncode != 0:
        print(f"  ✗ garminconnect is installed in the variant B venv (or the check failed): {venv_dir}")
        print("  Build aborted — delete that folder and build again.")
        sys.exit(1)
    print("  ✓ venv ready")
    return venv_python
