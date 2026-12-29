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
requirements-personal.txt is requirements.txt with the one garminconnect line replaced by a comment — so the two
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


def raises_exit(fn):
    """True if fn() ends the program with a code other than 0 (SystemExit is not an Exception)."""
    try:
        fn()
    except SystemExit as e:
        return e.code not in (0, None)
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
    check("it holds exactly the four names and the three functions (nothing else crept in)",
          names == {"BUILD_VARIANT", "VARIANTS", "REQUIREMENTS_BY_VARIANT", "ASSET_SUFFIX_BY_VARIANT"}
          and funcs == {"is_personal_variant", "a_only_notice", "asset_suffix"})
    saved_v = bv.BUILD_VARIANT
    try:
        bv.BUILD_VARIANT = "A"
        check("asset_suffix() is empty in variant A (the release names of A stay as they are)", bv.asset_suffix() == "")
        bv.BUILD_VARIANT = "B"
        check("asset_suffix() is '_personal_API' in variant B", bv.asset_suffix() == "_personal_API")
        bv.BUILD_VARIANT = "Q"
        try:
            bv.asset_suffix()
            raised = False
        except ValueError:
            raised = True
        check("asset_suffix() raises ValueError for an unknown variant, never the names of A", raised)
    finally:
        bv.BUILD_VARIANT = saved_v
    lines, hits = sv._split(REAL_BYTES)
    check("the real file holds exactly one BUILD_VARIANT line, the one the script rewrites", len(hits) == 1)
    check("build_variant.py is registered in the manifest in the garmin block, and the old place in the root is gone (the build copies it)",
          "garmin/build_variant.py" in manifest.SHARED_SCRIPTS and "build_variant.py" not in manifest.SHARED_SCRIPTS and
          not (SRC / "build_variant.py").exists())
    check("its three signatures are pinned in the manifest, under the new path",
          manifest.SCRIPT_SIGNATURES_BASE.get("garmin/build_variant.py")
          == ["def is_personal_variant", "def a_only_notice", "def asset_suffix"]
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
    gc_lines = [ln for ln in REQ_A.split(b"\r\n") if ln.lower().startswith(b"garminconnect")]
    check("garminconnect has exactly one line in A, so the replacement below is unambiguous", len(gc_lines) == 1)
    gc_line = gc_lines[0] if gc_lines else b"garminconnect"
    derived = REQ_A.replace(b"\r\n" + gc_line + b"\r\n", b"\r\n" + note + b"\r\n")
    check("requirements-personal.txt is requirements.txt with that one line replaced by the comment, byte for byte "
          "(if this fails after a change of requirements.txt: make the same change in requirements-personal.txt)",
          REQ_B == derived)
    check("the two files differ in exactly one line, and the line count is equal",
          REQ_A.split(b"\r\n") != REQ_B.split(b"\r\n") and len(REQ_A.split(b"\r\n")) == len(REQ_B.split(b"\r\n")) and
          sum(1 for x, y in zip(REQ_A.split(b"\r\n"), REQ_B.split(b"\r\n")) if x != y) == 1)
    # Without a minimum, pip on Python 3.11 silently took garminconnect 0.3.2 into the release (0.3.3 and later need 3.12).
    # Compared as numbers: as text, 0.3.3 would be greater than 0.3.23.
    gc_min = re.fullmatch(rb"garminconnect>=(\d+)\.(\d+)\.(\d+)", gc_line)
    check("garminconnect has a minimum version and nothing else (no upper bound): garminconnect>=X.Y.Z", gc_min is not None)
    check("the minimum version of garminconnect is at least 0.3.23",
          gc_min is not None and tuple(int(x) for x in gc_min.groups()) >= (0, 3, 23))
    check("the hint of garmin_api.login() for a missing library names the same minimum version (a plain name would bring the "
          "old library back on an old Python)",
          b'pip install \\"' + gc_line + b'\\"' in (SRC / "garmin/garmin_api.py").read_bytes())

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

    # ════════════════════════════════════════════════════════
    section("P7.2 the build profile of each variant: hidden imports, requirements file, build venv")
    import os
    from unittest.mock import MagicMock, patch

    import build as b2
    import build_standalone as b3
    import build_venv

    common, extra = manifest.HIDDEN_IMPORTS_COMMON, manifest.HIDDEN_IMPORTS_T3_EXTRA
    a_only = manifest.HIDDEN_IMPORTS_A_ONLY
    check("variant A builds with the same lists as before: T2 = COMMON, T3 = COMMON + T3_EXTRA",
          manifest.hidden_imports("A", "t2") == common and manifest.hidden_imports("A", "t3") == common + extra)
    check("the A-only entries are entries of COMMON (none is a typo that would leave nothing out)",
          a_only == ["garminconnect", "curl_cffi", "curl_cffi.requests", "ua_generator"] and set(a_only) <= set(common))
    for t in ("t2", "t3"):
        got = manifest.hidden_imports("B", t)
        base = common + (extra if t == "t3" else [])
        check(f"variant B {t}: nothing of A only, requests exactly once, no name twice, nothing else dropped or added",
              not set(a_only) & set(got) and got.count("requests") == 1 and len(got) == len(set(got))
              and set(got) == (set(base) - set(a_only)) | {"requests"})
    check("an unknown variant or target raises ValueError (never built as A)",
          all(raises(lambda v=v, t=t: manifest.hidden_imports(v, t), ValueError)
              for v, t in (("Q", "t2"), ("a", "t2"), ("", "t3"), ("A", "t1"), ("B", "T2"))))

    local = {Path(n).stem for n in manifest.SHARED_SCRIPTS} | {part for n in manifest.SHARED_SCRIPTS for part in Path(n).parts[:-1]} | {"build_manifest"}
    third = set()
    for n in manifest.SHARED_SCRIPTS + ["garmin_app.py", "garmin_app_standalone.py", "scheduler/daily_update.py"]:
        for node in ast.walk(ast.parse((SRC / n).read_text(encoding="utf-8"))):
            mods = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                [node.module] if isinstance(node, ast.ImportFrom) and node.module and not node.level else []
            third |= {m.split(".")[0] for m in mods} - set(sys.stdlib_module_names) - local
    covered = {h.split(".")[0] for h in manifest.hidden_imports("B", "t2")}
    check(f"every third-party package the shipped scripts import, except garminconnect, is named for B T2: "
          f"missing {sorted(third - covered - {'garminconnect'})}",
          "requests" in third and third - covered == {"garminconnect"})

    def tree(variant):
        """A build tree in a temp folder: <d>/src with the constant and the data files, both requirements files in <d>."""
        d = Path(tempfile.mkdtemp(dir=TMP))
        root = d / "src"
        (root / "garmin").mkdir(parents=True)
        (root / "garmin" / "build_variant.py").write_bytes(
            REAL_BYTES.replace(b'BUILD_VARIANT = "A"', b'BUILD_VARIANT = "' + variant.encode("ascii") + b'"'))
        for sub, name in manifest.REQUIRED_DATA_FILES:
            (root / sub).mkdir(exist_ok=True)
            (root / sub / name).write_text("x")
        return root

    base_env = str(TMP / "venv_x")
    for v, suffix, req in (("A", "", "requirements.txt"), ("B", "_b", "requirements-personal.txt")):
        root = tree(v)
        calls, run = MagicMock(), MagicMock(return_value=MagicMock(returncode=0))
        with patch.dict(os.environ, {"GLA_BUILD_VENV_DIR": base_env}), patch("subprocess.check_call", calls), \
                patch("subprocess.run", run), contextlib.redirect_stdout(io.StringIO()):
            py = build_venv.ensure_build_venv(root, step="1/1")
        cmds = [c.args[0] for c in calls.call_args_list]
        check(f"variant {v}: its own venv, installed from {req}",
              py == Path(base_env + suffix) / "Scripts" / "python.exe"
              and any(c[-2:] == ["-r", str(root.parent / req)] for c in cmds))
        check(f"variant {v}: the check for garminconnect runs with the venv python only in B",
              run.call_count == (1 if v == "B" else 0) and (v == "A" or run.call_args.args[0][0] == str(py)))

        for mod, target in ((b2, "t2"), (b3, "t3")):
            run = MagicMock(return_value=MagicMock(returncode=0))
            with patch("subprocess.run", run), contextlib.redirect_stdout(io.StringIO()):
                if mod is b2:
                    mod.build_exe(root, Path("python.exe"))
                else:
                    mod.build_exe(root, "x", root / "x.py", Path("python.exe"))
            cmd = run.call_args.args[0]
            check(f"variant {v}: {mod.__name__}.py hands PyInstaller exactly the {target} list of this variant",
                  [cmd[i + 1] for i, a in enumerate(cmd) if a == "--hidden-import"] == manifest.hidden_imports(v, target))

    for code in (3, 1):
        with patch.dict(os.environ, {"GLA_BUILD_VENV_DIR": base_env}), patch("subprocess.check_call", MagicMock()), \
                patch("subprocess.run", MagicMock(return_value=MagicMock(returncode=code))), \
                contextlib.redirect_stdout(io.StringIO()):
            stopped = raises_exit(lambda: build_venv.ensure_build_venv(tree("B"), step="1/1"))
        check(f"variant B: the garminconnect check ends with {code} (found, or the check failed): the build stops", stopped)
    probe_found = subprocess.run([sys.executable, "-c", build_venv._NO_GARMINCONNECT.replace("garminconnect", "json")]).returncode
    probe_missing = subprocess.run([sys.executable, "-c", build_venv._NO_GARMINCONNECT.replace("garminconnect", "no_such_pkg_x")]).returncode
    check("the check itself: exit 3 for an installed package, 0 for a missing one", (probe_found, probe_missing) == (3, 0))

    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("GLA_BUILD_VENV_DIR", None)
        check("without the override: A keeps the venv of before, B gets the same path with _b",
              (build_venv.venv_dir_for("A"), build_venv.venv_dir_for("B"))
              == (Path(manifest.BUILD_VENV_DIR), Path(manifest.BUILD_VENV_DIR + "_b")))
    calls = MagicMock()
    with patch.dict(os.environ, {"GLA_BUILD_VENV_DIR": str(TMP / "venv_none")}), patch("subprocess.check_call", calls), \
            contextlib.redirect_stdout(io.StringIO()):
        refused = raises(lambda: build_venv.ensure_build_venv(tree("Q"), step="1/1"), build_venv.select_variant.SelectError)
    check("a tree with an unknown variant: stops before anything is created or installed", refused and calls.call_count == 0)

    # ════════════════════════════════════════════════════════
    section("P7.3 build_all: names per variant, the copy for B, the check of the 8 files, the EXE content")
    import hashlib
    import time
    import zipfile

    import build_b
    import exe_modules
    import updater

    check("the build uses exactly the names the update looks for, per variant",
          build_venv.names_for("A") == updater.release_names("") and build_venv.names_for("B") == updater.release_names("_personal_API"))
    for v, stem in (("A", "Garmin_Local_Archive"), ("B", "Garmin_Local_Archive_personal_API")):
        root = tree(v)
        run = MagicMock(return_value=MagicMock(returncode=0))
        with patch("subprocess.run", run), contextlib.redirect_stdout(io.StringIO()):
            b2.build_exe(root, Path("python.exe"))
        cmd = run.call_args.args[0]
        check(f"variant {v}: build.py names the EXE {stem}", cmd[cmd.index("--name") + 1] == stem and b2.app_name(root) == stem)
        built = root / build_venv.names_for(v)["t3_exe"][:-4]
        built.mkdir()
        for n in ("daily_update.exe", "mcp_server.exe", "updater_helper.ps1"):
            (root / n).write_text("x")
        (built / build_venv.names_for(v)["t3_exe"]).write_text("x")
        with contextlib.redirect_stdout(io.StringIO()):
            b3.build_combined_zip(root)
        with zipfile.ZipFile(root / build_venv.names_for(v)["t3_zip"]) as zf:
            check(f"variant {v}: build_standalone.py writes the T3 ZIP and checksum under its own names",
                  build_venv.names_for(v)["t3_exe"] in zf.namelist() and (root / build_venv.names_for(v)["t3_checksum"]).is_file())

    def release(folder, variant, target, constant=None, exe=None):
        names = build_venv.names_for(variant)
        member = ("scripts" if target == "t2" else "_internal/scripts") + "/garmin/build_variant.py"
        with zipfile.ZipFile(folder / names[f"{target}_zip"], "w") as zf:
            zf.writestr(exe or names[f"{target}_exe"], "x")
            zf.writestr(member, f'BUILD_VARIANT = "{constant or variant}"\n')
        digest = hashlib.sha256((folder / names[f"{target}_zip"]).read_bytes()).hexdigest()
        (folder / names[f"{target}_checksum"]).write_text(digest, encoding="ascii")

    def eight():
        folder = Path(tempfile.mkdtemp(dir=TMP))
        for v in ("A", "B"):
            for t in ("t2", "t3"):
                release(folder, v, t)
        return folder

    begin = time.time()
    folder = eight()
    check("eight good files: nothing to report", build_b.check_release_files(folder, begin) == [])
    nb = build_venv.names_for("B")
    broken = {}
    folder = eight(); (folder / nb["t3_checksum"]).unlink(); broken["a missing checksum"] = folder
    folder = eight(); (folder / nb["t2_checksum"]).write_text("0" * 64); broken["a wrong checksum"] = folder
    folder = eight(); release(folder, "B", "t2", constant="A"); broken["A content under a B name"] = folder
    folder = eight(); release(folder, "A", "t3", constant="B"); broken["B content under an A name"] = folder
    folder = eight(); release(folder, "B", "t3", exe="Garmin_Local_Archive_Standalone.exe"); broken["the A EXE name in the B ZIP"] = folder
    for what, folder in broken.items():
        check(f"8 files, {what}: reported", len(build_b.check_release_files(folder, begin)) >= 1)
    check("files of an earlier run are reported", len(build_b.check_release_files(eight(), time.time() + 3600)) == 8)

    project = Path(tempfile.mkdtemp(dir=TMP))
    for rel in ("README.md", "requirements-personal.txt", "old.log", "src/garmin/a.py", "src/compiler/b.py", "src/scripts/x.py",
                "src/info/y.txt", "src/build/z", "src/build_x_work/z", "src/Garmin_Local_Archive_Standalone/a.exe",
                "src/Garmin_Local_Archive.zip", "src/daily_update.exe", "src/garmin/__pycache__/a.pyc", "src/layouts/plotly.min.js",
                "src/docs/info/keep.md", "other_folder/no.txt"):
        (project / rel).parent.mkdir(parents=True, exist_ok=True)
        (project / rel).write_text("x")
    copy = build_b.make_copy(project / "src")
    try:
        got = {p.relative_to(copy.parent).as_posix() for p in copy.parent.rglob("*") if p.is_file()}
        check(f"the B copy holds the tree and the project files, no build outputs: {sorted(got)}",
              got == {"README.md", "requirements-personal.txt", "src/garmin/a.py", "src/compiler/b.py",
                      "src/layouts/plotly.min.js", "src/docs/info/keep.md"})
        check("the copy is a new folder outside the project", project.resolve() not in copy.resolve().parents)
    finally:
        shutil.rmtree(copy.parent, ignore_errors=True)

    names_a = {"garminconnect", "curl_cffi", "ua_generator", "requests", "keyring"}
    check("EXE content: A with garminconnect and B without it are as expected",
          exe_modules.problems("A", names_a) == [] and exe_modules.problems("B", {"requests", "keyring"}) == [])
    check("EXE content: B with any garminconnect package or without requests, and A without them, are reported",
          all(exe_modules.problems("B", {"requests", p}) for p in ("garminconnect", "curl_cffi", "ua_generator"))
          and exe_modules.problems("B", {"keyring"}) and exe_modules.problems("A", names_a - {"garminconnect"}))
    with contextlib.redirect_stdout(io.StringIO()):
        check("EXE content: a file that cannot be read is a failure, never a pass",
              exe_modules.main(["B", str(TMP / "no_such.exe")]) == 1 and exe_modules.main(["Q", "x"]) == 2)

    with patch.object(build_venv, "tree_variant", return_value="A"), contextlib.redirect_stdout(io.StringIO()):
        check("a failed EXE content check stops the build",
              raises_exit(lambda: build_b.check_exe_content(project, "B", Path("python.exe"), lambda cmd: 1)))
    seen = []
    build_b.check_exe_content(project, "B", Path("venvpy"), lambda cmd: seen.append(cmd) or 0)
    check("it is run with the venv python on all four EXE files of the variant",
          seen[0][0] == "venvpy" and seen[0][2] == "B" and [Path(p).name for p in seen[0][3:]]
          == ["Garmin_Local_Archive_personal_API.exe", "Garmin_Local_Archive_Standalone_personal_API.exe",
              "daily_update.exe", "mcp_server.exe"])

    # build_b.build(): the order of the steps, with everything that would build replaced
    import types
    steps, phases = [], []
    fake_copy = tree("B")
    with patch.object(build_b, "make_copy", return_value=fake_copy), \
            patch.object(build_venv, "tree_variant", side_effect=lambda r: "B" if r == fake_copy else "A"), \
            patch.object(build_venv, "ensure_build_venv", return_value=Path("venvpy")), \
            patch.object(build_b, "check_exe_content", side_effect=lambda *a: steps.append(("content", a[:3]))), \
            patch.object(build_b, "shutil", types.SimpleNamespace(
                copy2=lambda a, b: steps.append(("back", Path(a).name, Path(b).parent, Path(a).parent)),
                rmtree=lambda p, **k: steps.append(("removed", p)))), \
            contextlib.redirect_stdout(io.StringIO()):
        build_b.build(project, lambda cmd, **kw: steps.append(("run", cmd, kw.get("cwd"))) or 0, phases.append)
    runs = [s for s in steps if s[0] == "run"]
    joined = [" ".join(str(x) for x in s[1]) for s in runs]
    check("B: select, tests, Target 2, Target 3, output check, self-test, all inside the copy",
          [next(k for k in ("select_variant", "run_tests", "build_standalone", "test_build_output", "--self-test", "build.py")
                if k in j) for j in joined]
          == ["select_variant", "run_tests", "build.py", "build_standalone", "test_build_output", "--self-test"]
          and all(s[2] == fake_copy and str(fake_copy) in " ".join(map(str, s[1])) for s in runs))
    check("B: the suites get -Variant B and the python of the venv", runs[1][1][-4:] == ["-Variant", "B", "-Python", "venvpy"])
    check("B: only the four B release files come back to the working folder",
          sorted(s[1] for s in steps if s[0] == "back") == sorted(nb[f"{t}_{k}"] for t in ("t2", "t3") for k in ("zip", "checksum"))
          and all(s[2] == project and s[3] == fake_copy for s in steps if s[0] == "back"))
    kinds = [s[0] for s in steps]
    check("B: the EXE content of the copy is checked as B, with the venv python, before any file comes back",
          [s[1] for s in steps if s[0] == "content"] == [(fake_copy, "B", Path("venvpy"))]
          and kinds.index("content") < kinds.index("back"))
    check("B: the only folder removed is the temp copy, after the files came back",
          [s[1] for s in steps if s[0] == "removed"] == [fake_copy.parent] and kinds[-1] == "removed")
    for wrong_copy, wrong_root in (("A", "A"), ("B", "B")):
        calls = []
        with patch.object(build_b, "make_copy", return_value=fake_copy), \
                patch.object(build_venv, "tree_variant", side_effect=lambda r: wrong_copy if r == fake_copy else wrong_root), \
                patch.object(build_venv, "ensure_build_venv", side_effect=lambda *a, **k: calls.append("venv")), \
                contextlib.redirect_stdout(io.StringIO()):
            stopped = raises_exit(lambda: build_b.build(project, lambda cmd, **kw: calls.append("run") or 0, lambda t: None))
        check(f"B: copy {wrong_copy} / working folder {wrong_root}: stops after selecting, nothing is built",
              stopped and calls == ["run"])

    # build_all.main(): the wiring, with every step that would test, download or build replaced
    import build_all

    def run_all(tree_is="A", fail_run=None, wrong=(), content_fails=False):
        base = Path(tempfile.mkdtemp(dir=TMP))
        gui = build_b.exe_paths(base, "A")[1]
        gui.parent.mkdir(parents=True)
        gui.write_text("x")
        log = []

        def content(root, variant, venv_python, run):
            log.append(("content", root, variant, venv_python))
            if content_fails:
                sys.exit(1)

        def run(cmd, **kw):
            log.append(("run", Path(cmd[-1]).name))
            return 1 if Path(cmd[-1]).name == fail_run else 0

        with patch.object(build_all, "__file__", str(base / "compiler" / "build_all.py")), \
                patch.object(build_all, "ensure_plotly_bundle"), patch.object(build_all, "run_and_tee", run), \
                patch.object(build_all.build, "main", lambda: log.append("t2")), \
                patch.object(build_all.build_standalone, "main", lambda: log.append("t3")), \
                patch.object(build_venv, "tree_variant", return_value=tree_is), \
                patch.object(build_b, "check_exe_content", content), \
                patch.object(build_b, "build", lambda root, r, ph: log.append(("B", root))), \
                patch.object(build_b, "check_release_files", lambda root, started: log.append(("eight", root)) or list(wrong)), \
                contextlib.redirect_stdout(io.StringIO()):
            stopped = raises_exit(build_all.main)
        return base, log, stopped

    base, log, stopped = run_all()
    short = [s if isinstance(s, str) else s[0] if s[0] != "run" else s[1] for s in log]
    check(f"build_all: tests, A, checks, A content, B, the 8 files, in this order: {short}",
          not stopped and short == ["run_tests.ps1", "t2", "t3", "test_build_output.py", "--self-test", "test_app_logic.py",
                                    "content", "B", "eight", "check_cve_whitelist.py"])
    check("build_all: the A content is checked as A in this folder with the A venv; B and the 8 files use this folder",
          [s for s in log if s[0] == "content"]
          == [("content", base, "A", build_venv.venv_dir_for("A") / "Scripts" / "python.exe")]
          and ("B", base) in log and ("eight", base) in log)
    _, log, stopped = run_all(tree_is="B")
    check("build_all: a working folder that is not A stops before anything runs", stopped and log == [])
    _, log, stopped = run_all(content_fails=True)
    check("build_all: a failed A content check stops before B", stopped and not any(s[0] == "B" for s in log))
    _, log, stopped = run_all(fail_run="run_tests.ps1")
    check("build_all: failed tests stop before any build", stopped and "t2" not in log)
    _, log, stopped = run_all(wrong=["x.zip: missing"])
    check("build_all: a problem with the 8 files ends the run with an error", stopped)

    # run_tests.ps1 itself, with stub suites, and no python on PATH: only -Python can start them
    import os
    shell = shutil.which("powershell") or shutil.which("pwsh")
    script = (SRC / "run_tests.ps1").read_text(encoding="utf-8")
    b_names = re.findall(r'"(test_\w+\.py)"', re.search(r"^\$BSuites = @\((.*?)\)", script, re.M | re.S).group(1))
    pytest_names = set(re.findall(r'^Run-And-Tee\s+"pytest"\s+@\("tests/(test_\w+\.py)"', script, re.M))

    def run_list(text):
        d = Path(tempfile.mkdtemp(dir=TMP))
        (d / "tests").mkdir()
        (d / "run_tests.ps1").write_text(text, encoding="utf-8")
        for n in b_names:
            (d / "tests" / n).write_text("def test_x():\n    pass\n" if n in pytest_names else
                                         'print("  1 checks \\u2014 1 passed, 0 failed")\n', encoding="utf-8")
        windows = os.environ.get("SystemRoot", r"C:\Windows")
        env = dict(os.environ, PATH=os.pathsep.join([windows + r"\System32", windows]))
        return subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(d / "run_tests.ps1"),
                               "-Variant", "B", "-Python", sys.executable], cwd=str(d), env=env,
                              capture_output=True, timeout=300).returncode

    if shell and sys.platform == "win32":
        check("run_tests.ps1 -Variant B -Python: every B suite, and only those, runs with the given interpreter",
              run_list(script) == 0)
        fewer = "\n".join(ln for ln in script.splitlines() if not ln.startswith('Run-And-Tee "python" @("tests/test_density.py")'))
        check("run_tests.ps1 -Variant B: a suite of the list that does not run makes the run fail",
              fewer != script and run_list(fewer) != 0)
    for failing in range(6):
        steps.clear()
        count = iter(range(10))
        with patch.object(build_b, "make_copy", return_value=fake_copy), \
                patch.object(build_venv, "tree_variant", side_effect=lambda r: "B" if r == fake_copy else "A"), \
                patch.object(build_venv, "ensure_build_venv", return_value=Path("venvpy")), \
                patch.object(build_b, "check_exe_content"), patch.object(build_b, "shutil", types.SimpleNamespace(
                    copy2=lambda a, b: steps.append("back"), rmtree=lambda *a, **k: steps.append("removed"))), \
                contextlib.redirect_stdout(io.StringIO()):
            stopped = raises_exit(lambda: build_b.build(project, lambda cmd, **kw: 1 if next(count) == failing else 0, lambda t: None))
        check(f"B: a failure in step {failing + 1} stops the build, nothing comes back, the copy stays", stopped and steps == [])

    # ════════════════════════════════════════════════════════
    section("P7.4 build_all_github: build and publish are two commands; the 8 release files are uploaded, none missing")
    with patch.dict(os.environ), patch.object(sys, "stdout", MagicMock()), patch.object(sys, "stderr", MagicMock()):
        import build_all_github as gh
    want = [n for v in ("", "_personal_API") for stem in ("Garmin_Local_Archive", "Garmin_Local_Archive_Standalone")
            for n in (f"{stem}{v}.zip", f"{stem}{v}.zip.sha256")]
    check("the upload list is exactly the 8 names, A and B, T2 and T3, ZIP and .sha256",
          gh._ASSET_FILES == want and len(set(want)) == 8)

    import requests

    def not_found(status=404):
        return requests.HTTPError("x", response=MagicMock(status_code=status))

    def publish(absent=(), tag_status=404, fail=None, fail_with=OSError, state=True, remove_fails=False, state_fails=False,
                damaged=None, cut=False, args=None):
        """gh.main() with a GitHub that records every call. fail: "create", "publish" or the number of the upload that
        fails; state: what GitHub says about "draft" afterwards; damaged: a file whose content no longer fits (cut: half of it);
        args: the command line, normally "publish" with the folder of the 8 files. For "build" the folder is src/."""
        folder = eight()
        for n in absent:
            (folder / n).unlink()
        if damaged:
            data = (folder / damaged).read_bytes()
            (folder / damaged).write_bytes(data[:len(data) // 2] if cut else data + b"x")
        seen, payloads = [], {}

        def api(method, url, **kw):
            end = url.split("/releases", 1)[-1] if "/releases" in url else url
            if method == "GET" and end.startswith("/tags/"):
                seen.append("tag?")
                if tag_status != 200:
                    raise not_found(tag_status)
                return MagicMock()
            if method == "POST" and url == "u":
                seen.append(kw["params"]["name"])
                if fail == sum(1 for s in seen if s in want):
                    raise fail_with("upload")
                return MagicMock()
            step = {"POST": "create", "PATCH": "publish", "GET": "state?", "DELETE": "delete"}[method]
            seen.append(step)
            payloads[step] = (end, kw.get("json"))
            if step == fail or (step == "delete" and remove_fails) or (step == "state?" and state_fails):
                raise fail_with(step)
            answer = {"id": 7, "upload_url": "u{?name,label}", "html_url": "h", "draft": state}
            return MagicMock(json=lambda: answer)

        raised, stopped = None, False
        out = io.StringIO()
        root = folder if args == ["build"] else Path(tempfile.mkdtemp(dir=TMP))
        with patch.object(gh, "_root", root), patch.object(gh.build_all, "main", lambda: seen.append("build")), \
                patch.object(gh, "_read_app_version", return_value="9.9.9"), patch.object(gh, "_release_notes", return_value="n"), \
                patch.object(gh, "_api", api), patch.dict(os.environ, {"GITHUB_REPOSITORY": "o/r", "GITHUB_SHA": "c0ffee"}), \
                contextlib.redirect_stdout(out):
            try:
                stopped = raises_exit(lambda: gh.main(["publish", str(folder)] if args is None else args))
            except BaseException as exc:
                raised = type(exc)
        return seen, payloads, stopped, raised, out.getvalue()

    seen, payloads, stopped, raised, _ = publish()
    check("publish, all 8 present: tag check, draft, 8 uploads, then published; nothing built, nothing deleted",
          not stopped and raised is None and seen == ["tag?", "create"] + want + ["publish"])
    seen, _, stopped, raised, _ = publish(args=["build"])
    check("build: builds and asks nothing of GitHub", not stopped and raised is None and seen == ["build"])
    seen, _, stopped, _, text = publish(args=["build"], absent=(want[3],))
    check("build: a missing file ends the run with an error that names it", stopped and seen == ["build"] and want[3] in text)
    for wrong_args in ([], ["publish"], ["build", "x"], ["release"], ["publish", "a", "b"]):
        seen, _, stopped, raised, text = publish(args=wrong_args)
        check(f"command line {wrong_args}: an error, nothing is built or published",
              stopped and raised is None and seen == [] and "Usage" in text)
    for hurt in (want[0], want[-1]):
        seen, _, stopped, raised, text = publish(damaged=hurt)
        check(f"publish, {hurt} damaged on the way: stops before anything is asked of GitHub",
              stopped and raised is None and seen == [] and "does not fit" in text)
    seen, _, stopped, raised, text = publish(damaged=want[0], cut=True)
    check("publish, a ZIP cut in half: a message, no traceback, nothing is asked of GitHub",
          stopped and raised is None and seen == [] and "cannot be read" in text)
    check("the release is created as a draft and published by its id; a normal release becomes latest",
          payloads["create"][1]["draft"] is True and "make_latest" not in payloads["create"][1]
          and payloads["publish"] == ("/7", {"draft": False, "prerelease": False, "make_latest": "true"}))
    check("the tag of the release is set on the commit that was built, not on whatever main is by then",
          payloads["create"][1].get("target_commitish") == "c0ffee")
    with patch.dict(os.environ, {"GLA_RELEASE_PRERELEASE": "true"}):
        _, payloads, _, _, _ = publish()
    check("a pre-release stays a pre-release and never becomes latest",
          payloads["create"][1]["prerelease"] is True
          and payloads["publish"][1] == {"draft": False, "prerelease": True, "make_latest": "false"})
    for gone in (want[0], want[-1]):
        seen, _, stopped, _, _ = publish(absent=(gone,))
        check(f"{gone} missing: stops before anything is asked of GitHub", stopped and seen == [])
    seen, _, stopped, _, _ = publish(tag_status=200)
    check("a published release with this tag: stops, no draft is made", stopped and seen == ["tag?"])
    seen, _, stopped, raised, _ = publish(tag_status=500)
    check("GitHub cannot answer the tag question: the run fails, no draft is made",
          raised is requests.HTTPError and seen == ["tag?"])
    for fail, kind in ((1, OSError), (8, OSError), (5, KeyboardInterrupt), ("publish", OSError)):
        seen, payloads, _, raised, _ = publish(fail=fail, fail_with=kind)
        check(f"failure at {fail} ({kind.__name__}): the draft is deleted and the run fails",
              raised is kind and seen[-2:] == ["state?", "delete"] and payloads["delete"][0] == "/7"
              and (fail == "publish") == ("publish" in seen))
    seen, _, stopped, raised, text = publish(fail="publish", state=False)
    check("publish answer lost but the release is public: it is NOT deleted, the run succeeds and says so",
          not stopped and raised is None and "delete" not in seen and "published after all" in text)
    seen, _, _, raised, text = publish(fail=2, state=False)
    check("published by hand during the uploads: the run fails, nothing is deleted, the text says files are missing",
          raised is OSError and "delete" not in seen and "files are missing" in text and "with all files" not in text)
    seen, _, _, raised, _ = publish(fail=2, fail_with=KeyboardInterrupt, remove_fails=True)
    check("deleting fails: the run still ends with the first error", raised is KeyboardInterrupt and seen[-1] == "delete")
    seen, _, _, raised, text = publish(fail=2, state_fails=True)
    check("the state cannot be asked: nothing is deleted blindly, the run fails and says so",
          raised is OSError and "delete" not in seen and "delete it by hand" in text)
    seen, _, _, raised, text = publish(fail=2, remove_fails=True)
    check("a draft that cannot be removed is named for deleting by hand", raised is OSError and "delete it by hand" in text)
finally:
    shutil.rmtree(TMP, ignore_errors=True)

summary()
