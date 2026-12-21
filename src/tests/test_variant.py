#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_variant.py — the variant of the source tree: the constant, the selection script and the two requirements files
(v1.7.9.7, block P6a)

Run from the project folder:
    python tests/test_variant.py

Block P6a provides the constant, the script and the profile; block P6b-1 moves the file to garmin/ (the collector process finds only
that folder), adds the one check a_only_notice() and puts it in garmin_api.login() and the daily sync (their own tests: test_api,
test_daily_update). This file holds: the constant has a known
default and fails loudly for any other value, the script rewrites exactly one line and refuses everything else, and
requirements-personal.txt is requirements.txt with the one line "garminconnect" replaced by a comment — so the two
files cannot drift apart unnoticed. The script is tried on temporary copies; the real src/garmin/build_variant.py is only
read (its bytes are compared before and after the whole run).
"""

import ast
import contextlib
import importlib.util
import inspect
import io
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from gla_testenv import cfg  # noqa: F401  (sets up the environment; must precede garmin_* imports)
from support import check, section, summary

SRC = Path(__file__).resolve().parent.parent
ROOT = SRC.parent
for _p in (SRC / "garmin", SRC / "compiler"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import build_manifest as manifest  # noqa: E402
import build_variant as bv  # noqa: E402

_spec = importlib.util.spec_from_file_location("select_variant", SRC / "compiler" / "select_variant.py")
sv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sv)

REAL_FILE = SRC / "garmin" / "build_variant.py"
REAL_BYTES = REAL_FILE.read_bytes()
TMP = Path(tempfile.mkdtemp(prefix="gla_variant_"))


def raises(fn, exc):
    try:
        fn()
    except exc:
        return True
    except Exception:
        return False
    return False


def req_names(data: bytes):
    """The package names of a requirements file (comments and empty lines left out, case ignored)."""
    out = []
    for ln in data.decode("utf-8").splitlines():
        s = ln.strip()
        if s and not s.startswith("#"):
            out.append(re.split(r"[<>=!~;\[ ]", s, maxsplit=1)[0].lower())
    return out


def fresh(data: bytes, name="build_variant.py") -> Path:
    """A new copy of a file to try the script on."""
    d = Path(tempfile.mkdtemp(dir=TMP))
    p = d / name
    p.write_bytes(data)
    return p


def run_main(argv, path=None):
    """main() with its output caught; VARIANT_FILE pointed at a copy when one is given. Returns (code, out, err)."""
    out, err = io.StringIO(), io.StringIO()
    saved = sv.VARIANT_FILE
    if path is not None:
        sv.VARIANT_FILE = path
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = sv.main(argv)
    finally:
        sv.VARIANT_FILE = saved
    return code, out.getvalue(), err.getvalue()


try:
    # ════════════════════════════════════════════════════════
    section("P6a.1 build_variant.py: the constant and the check")
    check("the default is variant A (a fresh tree runs the garminconnect path, as before)", bv.BUILD_VARIANT == "A")
    check("the two variants are A and B, in that order", bv.VARIANTS == ("A", "B"))
    check("the requirements file of each variant is named, for exactly the two variants",
          bv.REQUIREMENTS_BY_VARIANT == {"A": "requirements.txt", "B": "requirements-personal.txt"})
    check("is_personal_variant() is False for A", bv.is_personal_variant() is False)
    saved = bv.BUILD_VARIANT
    try:
        bv.BUILD_VARIANT = "B"
        check("is_personal_variant() is True for B", bv.is_personal_variant() is True)
        results = []
        for odd in ("X", "", "a", "b", "AB", " A", "A ", None, 1, ["A"], ("A",)):
            bv.BUILD_VARIANT = odd
            results.append(raises(bv.is_personal_variant, ValueError))
        check("any other value raises ValueError (no quiet fall back to A): X, empty, lower case, two letters, spaces, "
              "None, a number, a list, a tuple", all(results) and len(results) == 11)
        bv.BUILD_VARIANT = "Q"
        try:
            bv.is_personal_variant()
            msg = ""
        except ValueError as e:
            msg = str(e)
        check("the error names the allowed values and what it found", "('A', 'B')" in msg and "'Q'" in msg)
    finally:
        bv.BUILD_VARIANT = saved
    check("the constant is back at its value after the cases (the cases do not leak)", bv.BUILD_VARIANT == "A")

    tree = ast.parse(REAL_BYTES.decode("utf-8"))
    imports = [n for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))]
    names = {t.id for n in tree.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
    funcs = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    check("build_variant.py imports nothing (a leaf like version.py, safe for every build target)", not imports)
    check("it holds exactly the three names and the two functions (nothing else crept in)",
          names == {"BUILD_VARIANT", "VARIANTS", "REQUIREMENTS_BY_VARIANT"} and funcs == {"is_personal_variant", "a_only_notice"})
    lines, hits = sv._split(REAL_BYTES)
    check("the real file holds exactly one BUILD_VARIANT line, the one the script rewrites", len(hits) == 1)
    check("build_variant.py is registered in the manifest in the garmin block, and the old place in the root is gone (the build copies it)",
          "garmin/build_variant.py" in manifest.SHARED_SCRIPTS and "build_variant.py" not in manifest.SHARED_SCRIPTS and
          not (SRC / "build_variant.py").exists())
    check("its two signatures are pinned in the manifest, under the new path",
          manifest.SCRIPT_SIGNATURES_BASE.get("garmin/build_variant.py") == ["def is_personal_variant", "def a_only_notice"]
          and "build_variant.py" not in manifest.SCRIPT_SIGNATURES_BASE)
    check("the new files are plain CRLF like the rest of src/",
          all(b"\r\n" in b and b.count(b"\r\n") == b.count(b"\n")
              for b in (REAL_BYTES, (SRC / "compiler" / "select_variant.py").read_bytes(),
                        (ROOT / "requirements-personal.txt").read_bytes())))

    # ════════════════════════════════════════════════════════
    section("P6a.2 the two requirements files: B is A without garminconnect, and the test holds it")
    REQ_A = (ROOT / "requirements.txt").read_bytes()
    REQ_B = (ROOT / "requirements-personal.txt").read_bytes()
    check("both requirements files exist next to each other at the project root",
          all((ROOT / n).is_file() for n in bv.REQUIREMENTS_BY_VARIANT.values()))
    check("variant A: garminconnect is a requirement, once", req_names(REQ_A).count("garminconnect") == 1)
    check("variant B: garminconnect is not a requirement (it is only named in comments)", "garminconnect" not in req_names(REQ_B))
    check("B holds every other requirement of A, in the same order",
          req_names(REQ_B) == [n for n in req_names(REQ_A) if n != "garminconnect"])
    note = b"# garminconnect is not installed in variant B (Personal API with the user's own key)."
    check("garminconnect appears once as a bare line in A, so the replacement below is unambiguous",
          REQ_A.count(b"\r\ngarminconnect\r\n") == 1)
    derived = REQ_A.replace(b"\r\ngarminconnect\r\n", b"\r\n" + note + b"\r\n")
    check("requirements-personal.txt is requirements.txt with that one line replaced by the comment, byte for byte "
          "(if this fails after a change of requirements.txt: make the same change in requirements-personal.txt)",
          REQ_B == derived)
    check("the two files differ in exactly one line, and the line count is equal",
          REQ_A.split(b"\r\n") != REQ_B.split(b"\r\n") and len(REQ_A.split(b"\r\n")) == len(REQ_B.split(b"\r\n")) and
          sum(1 for x, y in zip(REQ_A.split(b"\r\n"), REQ_B.split(b"\r\n")) if x != y) == 1)
    check("the requirements.txt of variant A is not touched by P6a: garminconnect stays unpinned on its own line",
          b"\r\ngarminconnect\r\nopenpyxl" in REQ_A)

    # ════════════════════════════════════════════════════════
    section("P6a.3 select_variant: one line changes, everything else is refused")
    p = fresh(REAL_BYTES)
    check("read_variant() reads the copy: A", sv.read_variant(p) == "A")
    sv.select("B", p)
    after_b = p.read_bytes()
    a_lines, b_lines = REAL_BYTES.split(b"\r\n"), after_b.split(b"\r\n")
    check("select('B') writes B", sv.read_variant(p) == "B")
    check("exactly one line differs, and it is the BUILD_VARIANT line",
          len(a_lines) == len(b_lines) and
          [(x, y) for x, y in zip(a_lines, b_lines) if x != y] == [(b'BUILD_VARIANT = "A"', b'BUILD_VARIANT = "B"')])
    check("the line endings are kept (still all CRLF)", after_b.count(b"\r\n") == after_b.count(b"\n") == REAL_BYTES.count(b"\n"))
    sv.select("A", p)
    check("A, B and back to A gives the same bytes as the start", p.read_bytes() == REAL_BYTES)
    sv.select("A", p)
    check("selecting the variant that is already there changes nothing", p.read_bytes() == REAL_BYTES)
    check("no temporary file is left in the folder", sorted(x.name for x in p.parent.iterdir()) == ["build_variant.py"])
    lf = fresh(REAL_BYTES.replace(b"\r\n", b"\n"))
    sv.select("B", lf)
    check("a file with LF endings stays LF", b"\r" not in lf.read_bytes() and sv.read_variant(lf) == "B")

    bad = []
    for odd in ("X", "", "a", "AB", " B", None, 1):
        q = fresh(REAL_BYTES)
        try:
            sv.select(odd, q)
            bad.append(odd)
        except sv.SelectError:
            pass
        if q.read_bytes() != REAL_BYTES or len(list(q.parent.iterdir())) != 1:
            bad.append(("changed", odd))
    check("an unknown variant raises SelectError and leaves the file and the folder as they were", not bad)

    one_less = fresh(REAL_BYTES.replace(b'BUILD_VARIANT = "A"\r\n', b""))
    two = fresh(REAL_BYTES + b'BUILD_VARIANT = "B"\r\n')
    for name, q in (("no BUILD_VARIANT line", one_less), ("two BUILD_VARIANT lines", two)):
        before = q.read_bytes()
        check(f"a file with {name}: select raises SelectError, nothing is written", raises(lambda q=q: sv.select("B", q), sv.SelectError)
              and q.read_bytes() == before and len(list(q.parent.iterdir())) == 1)
        check(f"a file with {name}: read_variant raises SelectError too", raises(lambda q=q: sv.read_variant(q), sv.SelectError))
    commented = fresh(REAL_BYTES + b'# BUILD_VARIANT = "B" in a comment is not the line\r\n    BUILD_VARIANT = "B"  # indented is not it either\r\n')
    check("a comment or an indented line that mentions BUILD_VARIANT is not counted as the line",
          sv.read_variant(commented) == "A" and not raises(lambda: sv.select("B", commented), sv.SelectError)
          and sv.read_variant(commented) == "B" and commented.read_bytes().count(b'BUILD_VARIANT = "B"') == 3)
    check("requirements_for gives the file of each variant and refuses an unknown one",
          [sv.requirements_for(v) for v in ("A", "B")] == ["requirements.txt", "requirements-personal.txt"]
          and raises(lambda: sv.requirements_for("C"), sv.SelectError))

    # ════════════════════════════════════════════════════════
    section("P6a.4 main(): exit codes and output")
    m = fresh(REAL_BYTES)
    code, out, err = run_main(["--check"], m)
    check("--check prints the variant and its requirements file, exit 0, writes nothing",
          (code, out.strip(), err) == (0, "A requirements.txt", "") and m.read_bytes() == REAL_BYTES)
    code, out, err = run_main(["B"], m)
    check("main(['B']) writes B and names its requirements file, exit 0",
          (code, out.strip(), err) == (0, "B requirements-personal.txt", "") and sv.read_variant(m) == "B")
    code, out, err = run_main(["--check"], m)
    check("--check now says B", (code, out.strip()) == (0, "B requirements-personal.txt"))
    before = m.read_bytes()
    code, out, err = run_main(["Q"], m)
    check("an unknown variant: exit 1, a message on stderr, nothing on stdout, file unchanged",
          code == 1 and "unknown variant" in err and out == "" and m.read_bytes() == before)
    check("wrong usage gives exit 2 and the usage line (no argument, two arguments, an option, --check with a variant)",
          all(run_main(a, m)[0] == 2 and "usage:" in run_main(a, m)[2] for a in ([], ["A", "B"], ["--bogus"], ["--check", "A"])) and
          m.read_bytes() == before)
    check("a missing file: exit 1, not a traceback", run_main(["A"], TMP / "nowhere" / "build_variant.py")[0] == 1)
    wrong = fresh(REAL_BYTES.replace(b'BUILD_VARIANT = "A"', b'BUILD_VARIANT = "X"'))
    code, out, err = run_main(["--check"], wrong)
    check("--check on a file that holds an unknown variant: exit 1 (the tree must not pass as A)", code == 1 and out == "")
    holder = fresh(REAL_BYTES)
    saved_replace = sv.os.replace

    def boom(*a, **k):
        raise OSError("disk says no")

    sv.os.replace = boom
    try:
        code, out, err = run_main(["B"], holder)
    finally:
        sv.os.replace = saved_replace
    check("if the last step fails the file is untouched, the temporary file is gone and the exit code is 1",
          code == 1 and holder.read_bytes() == REAL_BYTES and sorted(x.name for x in holder.parent.iterdir()) == ["build_variant.py"])

    # ════════════════════════════════════════════════════════
    section("P6a.5 the real script from the command line, and the real file stays as it is")
    r = subprocess.run([sys.executable, "-I", str(SRC / "compiler" / "select_variant.py"), "--check"],
                       capture_output=True, text=True, cwd=str(SRC))
    check("python compiler/select_variant.py --check on the real tree: exit 0, 'A requirements.txt'",
          (r.returncode, r.stdout.strip()) == (0, "A requirements.txt"))
    r = subprocess.run([sys.executable, "-I", str(SRC / "compiler" / "select_variant.py")], capture_output=True, text=True, cwd=str(SRC))
    check("without an argument the real script gives exit 2", r.returncode == 2 and "usage:" in r.stderr)
    sv_tree = ast.parse(inspect.getsource(sv))
    sv_imports = {a.name for n in ast.walk(sv_tree) if isinstance(n, ast.Import) for a in n.names} | \
                 {n.module for n in ast.walk(sv_tree) if isinstance(n, ast.ImportFrom)}
    sv_opens = [c for c in ast.walk(sv_tree) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id == "open"]
    check("the script imports only os, re, sys, pathlib and build_variant (no subprocess, no pip) and opens one file for writing: "
          "the temporary copy of build_variant.py (it installs nothing and writes no requirements file)",
          sv_imports == {"os", "re", "sys", "pathlib", "build_variant"} and len(sv_opens) == 1)
    check("the real src/garmin/build_variant.py is exactly as it was at the start of this test (no case touched it)",
          REAL_FILE.read_bytes() == REAL_BYTES and bv.BUILD_VARIANT == "A")
    # ════════════════════════════════════════════════════════
    section("P6b-1.1 a_only_notice: the one check every A-only entry calls")
    check("variant A: the check returns None for any word of a caller",
          all(bv.a_only_notice(w) is None for w in ("Login", "The daily Garmin sync", "Sync\n{x}", "{0}", "%s", "")))
    want = ("Login needs the garminconnect access of variant A. This program is variant B "
            "(the official Personal API with your own key), where it is not available.")
    saved = bv.BUILD_VARIANT
    try:
        bv.BUILD_VARIANT = "B"
        check("variant B: the fixed sentence, exactly (it names the word, variant A, variant B)", bv.a_only_notice("Login") == want)
        odd = {w: bv.a_only_notice(w) for w in ("Sync\n{x}", "{0}", "%s", "{what}", "100%", "{}", "a%(b)s")}
        check("the word goes into the sentence unchanged: braces, percent signs and a line break cause no formatting and no error",
              all(isinstance(s, str) and s.startswith(w + " needs the garminconnect access of variant A.") and s.endswith("where it is not available.")
                  for w, s in odd.items()))
        results = []
        for oddval in ("X", "", "a", None, 1, ["A"]):
            bv.BUILD_VARIANT = oddval
            results.append(raises(lambda: bv.a_only_notice("Login"), ValueError))
        check("an unknown variant raises ValueError here too (no sentence, no None: the tree must stop, not run as A)",
              all(results) and len(results) == 6)
    finally:
        bv.BUILD_VARIANT = saved
    check("the constant is back at its value after the cases", bv.BUILD_VARIANT == "A" and bv.a_only_notice("Login") is None)

    # ════════════════════════════════════════════════════════
    section("P6b-1.2 the file is found by a process that has only garmin/ on its path (the collector), and not from src/")
    foreign = Path(tempfile.mkdtemp(dir=TMP))
    code = "import sys; import build_variant; print(build_variant.BUILD_VARIANT, build_variant.a_only_notice('Login'))"
    r = subprocess.run([sys.executable, "-I", "-c", "import sys; sys.path[:] = [sys.argv[1]] + sys.path; " + code, str(SRC / "garmin")],
                       capture_output=True, text=True, cwd=str(foreign))
    check("a new process whose path starts with garmin/ only (as the collector's does) imports it and sees variant A (cwd is a foreign folder)",
          (r.returncode, r.stdout.strip()) == (0, "A None"))
    r = subprocess.run([sys.executable, "-I", "-c", "import sys; sys.path[:] = [sys.argv[1]] + sys.path; " + code, str(SRC)],
                       capture_output=True, text=True, cwd=str(foreign))
    check("with src/ as the only added folder (where version.py lives) the import fails — the reason the file is in garmin/",
          r.returncode != 0 and "ModuleNotFoundError" in r.stderr)
    env = dict(__import__("os").environ, GARMIN_OUTPUT_DIR=str(foreign / "out"))
    r = subprocess.run([sys.executable, "-I", "-c",
                        "import sys; sys.path[:] = [sys.argv[1]] + sys.path; import garmin_api; "
                        "print(garmin_api.build_variant.BUILD_VARIANT)", str(SRC / "garmin")],
                       capture_output=True, text=True, cwd=str(foreign), env=env)
    check("garmin_api, started the same way, loads and holds the same module (nothing is imported from src/)",
          (r.returncode, r.stdout.strip()) == (0, "A"))
    probe = ("import sys; sys.path[:] = [sys.argv[1]] + sys.path; import garmin_api as a; a.build_variant.BUILD_VARIANT = 'B'\n"
             "try:\n    a.login()\nexcept a.GarminLoginError as e:\n    print('stopped', str(e)[:6])\n"
             "print('garmin_security' in sys.modules, 'garminconnect' in sys.modules, 'keyring' in sys.modules)")
    r = subprocess.run([sys.executable, "-I", "-c", probe, str(SRC / "garmin")], capture_output=True, text=True, cwd=str(foreign), env=env)
    check("in a fresh process, variant B stops login() before garmin_security, garminconnect and keyring are imported (in the other tests they are loaded already)",
          (r.returncode, r.stdout.split()) == (0, ["stopped", "Login", "False", "False", "False"]))
finally:
    shutil.rmtree(TMP, ignore_errors=True)

summary()
