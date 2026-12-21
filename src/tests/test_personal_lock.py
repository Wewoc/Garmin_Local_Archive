#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_personal_lock.py — the lock against two runs that write the Personal store (v1.7.9.7, block P6c-1)

Run from the project folder:
    python tests/test_personal_lock.py

The lock is one byte of an empty file, locked with msvcrt.locking; the system frees it with the handle or the process. This
file measures that on the real system (a second handle in the same process, a second process, a process that is killed,
a file that is read, copied, deleted or renamed while it is held) and pins the rules of the module: it creates the lock
file and nothing else, never waits, never raises for the system, and "no lock" is never "held". Every path is under a
temporary folder of this test; the real archive is not touched. Nothing calls the module yet (block P6c-2).
"""

import ast
import gc
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest import mock

from gla_testenv import cfg  # noqa: F401  (sets up the environment; must precede garmin_* imports)
from support import check, section, summary

SRC = Path(__file__).resolve().parent.parent
for _p in (SRC / "garmin", SRC / "compiler"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import build_manifest as manifest  # noqa: E402
import garmin_personal_lock as L  # noqa: E402

MODULE = SRC / "garmin" / "garmin_personal_lock.py"
TMP = Path(tempfile.mkdtemp(prefix="gla_lock_"))
_N = [0]


def fresh_path(name="personal_run.lock") -> str:
    _N[0] += 1
    d = TMP / f"t{_N[0]}"
    d.mkdir()
    return str(d / name)


def raises(fn, exc):
    try:
        fn()
    except exc:
        return True
    except Exception:
        return False
    return False


def timed(fn):
    t0 = time.monotonic()
    out = fn()
    return out, time.monotonic() - t0


CHILD = (
    "import sys, time\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "import garmin_personal_lock as L\n"
    "lock = L.try_lock(sys.argv[2])\n"
    "open(sys.argv[3], 'w').write(lock.state)\n"
    "end = time.monotonic() + 40\n"                       # its own lifetime: it ends itself even if the test dies
    "while time.monotonic() < end and not __import__('os').path.exists(sys.argv[4]):\n"
    "    time.sleep(0.05)\n"
    "lock.release()\n"
)


def start_child(lock_path, ready, stop):
    return subprocess.Popen([sys.executable, "-I", "-c", CHILD, str(SRC / "garmin"), lock_path, ready, stop],
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def wait_for(fn, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if fn():
            return True
        time.sleep(0.05)
    return fn()


try:
    # ══════════════════════════════════════════════════════════════════════
    section("1. states and the lock object")
    p = fresh_path()
    a = L.try_lock(p)
    check("a free lock is taken: state held, bool True", (a.state, bool(a)) == ("held", True))
    b, secs = timed(lambda: L.try_lock(p))
    check("a second handle in the same process is refused at once: busy, bool False", (b.state, bool(b)) == ("busy", False))
    check("busy returns without waiting (LK_NBLCK, not the waiting lock: under 2 seconds)", secs < 2)
    a.release()
    check("release: state released, bool False", (a.state, bool(a)) == ("released", False))
    a.release()
    a.release()
    check("release may be called again and again without an error", a.state == "released")
    c = L.try_lock(p)
    check("after release the lock can be taken again", c.state == "held")
    c.release()
    check("the states are the four documented words", L.LOCK_STATES == ("held", "busy", "unavailable", "released"))

    p = fresh_path()
    held = L.try_lock(p)
    busy = L.try_lock(p)
    busy.release()
    check("releasing a busy lock changes nothing for the holder (it still refuses a third handle)", L.try_lock(p).state == "busy")
    held.release()

    p = fresh_path()
    with L.try_lock(p) as lk:
        inside = (lk.state, bool(lk), L.try_lock(p).state)
    check("context manager: held inside, a second handle busy inside", inside == ("held", True, "busy"))
    check("context manager: released after the block", L.try_lock(p).state == "held")
    p = fresh_path()
    try:
        with L.try_lock(p):
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    check("context manager: released also when the block raises", L.try_lock(p).state == "held")
    p = fresh_path()
    passed = False
    try:
        with L.try_lock(p):
            raise RuntimeError("boom")
    except RuntimeError:
        passed = True
    check("context manager: the exception of the block is not swallowed (it leaves the with)", passed)
    check("an object whose __init__ did not run can be released and dropped without an error",
          L.PersonalLock.__new__(L.PersonalLock).release() is None)

    p = fresh_path()
    first = L.try_lock(p)
    fd_old = first._fd
    first.release()
    other = TMP / "other.bin"
    fd_new = os.open(str(other), os.O_RDWR | os.O_CREAT | os.O_BINARY)
    try:
        first.release()
        ok = True
        try:
            os.write(fd_new, b"x")
        except OSError:
            ok = False
        check("a second release does not close a different handle that got the same number (fd %s -> %s)" % (fd_old, fd_new), ok)
    finally:
        os.close(fd_new)

    p = fresh_path()
    dropped = L.try_lock(p)
    del dropped
    gc.collect()
    check("a lock object dropped without release() does not keep the lock", L.try_lock(p).state == "held")

    p1, p2 = fresh_path(), fresh_path()
    x, y = L.try_lock(p1), L.try_lock(p2)
    check("two different lock files are independent", (x.state, y.state) == ("held", "held"))
    x.release()
    y.release()

    p = fresh_path()
    pl = L.try_lock(Path(p))
    check("a Path is accepted like a text", pl.state == "held")
    pl.release()
    sp = TMP / "ünï cödé dir"
    sp.mkdir()
    ul = L.try_lock(str(sp / "personal run.lock"))
    check("umlauts and spaces in the path are no problem", ul.state == "held")
    ul.release()

    # ══════════════════════════════════════════════════════════════════════
    section("2. what cannot be locked: unavailable, never an exception, never a created folder")
    missing = str(TMP / "no_such_folder" / "personal_run.lock")
    um = L.try_lock(missing)
    check("a missing folder: unavailable, bool False", (um.state, bool(um)) == ("unavailable", False))
    check("a missing folder is not created", not (TMP / "no_such_folder").exists())
    (TMP / "a_file").write_text("x")
    check("a path below a file: unavailable", L.try_lock(str(TMP / "a_file" / "x.lock")).state == "unavailable")

    p = fresh_path()
    with mock.patch.object(L.os, "open", side_effect=PermissionError(13, "denied")):
        r = L.try_lock(p)
    check("os.open fails with PermissionError: unavailable (a permanent fault, not a wait)", r.state == "unavailable")
    with mock.patch.object(L.os, "open", side_effect=OSError(5, "io")):
        r = L.try_lock(p)
    check("os.open fails with another OSError: unavailable", r.state == "unavailable")
    nul_dir = TMP / "nul_case"
    nul_dir.mkdir()
    before = sorted(os.listdir(nul_dir))
    try:
        r = L.try_lock(str(nul_dir / "a\x00b.lock"))
        nul_state, nul_raised = r.state, False
    except Exception:                                      # noqa: BLE001 -- the test asks for "no exception of any kind"
        nul_state, nul_raised = None, True
    check("a path with an embedded NUL character: unavailable, no exception, no file (the ValueError of os.open)",
          (nul_state, nul_raised, sorted(os.listdir(nul_dir)) == before) == ("unavailable", False, True))
    check("a wrong argument type is still the ValueError with the fixed text (not swallowed by the NUL case)",
          raises(lambda: L.try_lock(5), ValueError))

    import errno
    import msvcrt
    closed = []
    real_close = os.close

    def spy_close(fd):
        closed.append(fd)
        real_close(fd)

    for err, expect in ((errno.EACCES, "busy"), (errno.EDEADLK, "busy"), (errno.EIO, "unavailable"), (errno.ENOENT, "unavailable")):
        p = fresh_path()
        closed.clear()
        with mock.patch.object(msvcrt, "locking", side_effect=OSError(err, "x")), mock.patch.object(L.os, "close", spy_close):
            r = L.try_lock(p)
        check("msvcrt.locking fails with errno %s: %s, the handle is closed again" % (errno.errorcode[err], expect),
              (r.state, len(closed)) == (expect, 1))
    p = fresh_path()
    with mock.patch.object(L.os, "lseek", side_effect=OSError(22, "seek")):
        r = L.try_lock(p)
    check("os.lseek fails: unavailable", r.state == "unavailable")
    p = fresh_path()
    with mock.patch.object(L.sys, "platform", "linux"):
        r = L.try_lock(p)
    p_int = fresh_path()
    closed.clear()
    with mock.patch.object(msvcrt, "locking", side_effect=KeyboardInterrupt), mock.patch.object(L.os, "close", spy_close):
        interrupted = raises(lambda: L.try_lock(p_int), KeyboardInterrupt)
    check("a Ctrl+C inside the locking call leaves the handle closed and goes on up (nothing else swallows it)",
          interrupted and len(closed) == 1)
    check("not Windows: unavailable, and no file is created", (r.state, os.path.exists(p)) == ("unavailable", False))
    p = fresh_path()
    with mock.patch.dict(sys.modules, {"msvcrt": None}):
        r = L.try_lock(p)
    check("msvcrt cannot be imported: unavailable, and no file is created", (r.state, os.path.exists(p)) == ("unavailable", False))

    check("not a text or path (None): ValueError", raises(lambda: L.try_lock(None), ValueError))
    check("not a text or path (a number): ValueError", raises(lambda: L.try_lock(5), ValueError))
    check("not a text or path (bytes): ValueError", raises(lambda: L.try_lock(b"x.lock"), ValueError))
    check("an empty text: ValueError", raises(lambda: L.try_lock(""), ValueError))
    try:
        L.try_lock(None)
    except ValueError as e:
        check("the ValueError has the fixed text", str(e) == L._TXT_PATH)

    # ══════════════════════════════════════════════════════════════════════
    section("3. the file: empty, readable, not deletable while held, left behind afterwards")
    p = fresh_path()
    lk = L.try_lock(p)
    check("the lock file exists and is empty while held", (os.path.exists(p), os.path.getsize(p)) == (True, 0))
    with open(p, "rb") as fh:
        content = fh.read()
    check("another reader gets the empty content while the lock is held (the locked byte is far behind the end)", content == b"")
    shutil.copy(p, p + ".copy")
    check("the file can be copied while held (a backup or a scanner is not disturbed)", os.path.getsize(p + ".copy") == 0)
    check("deleting the file while held is refused", raises(lambda: os.remove(p), OSError) and os.path.exists(p))
    check("renaming the file while held is refused", raises(lambda: os.rename(p, p + ".x"), OSError) and os.path.exists(p))
    lk.release()
    check("after release the file is still there, empty (it is never deleted, never written)", (os.path.exists(p), os.path.getsize(p)) == (True, 0))
    check("the lock can be taken on the existing empty file", L.try_lock(p).state == "held")

    # ══════════════════════════════════════════════════════════════════════
    section("4. a second process, and a process that is killed")
    p = fresh_path()
    ready, stop = str(TMP / "ready1"), str(TMP / "stop1")
    child = start_child(p, ready, stop)
    try:
        ok = wait_for(lambda: os.path.exists(ready) and Path(ready).read_text() != "", 20)
        check("the other process took the lock first", ok and Path(ready).read_text() == "held")
        r, secs = timed(lambda: L.try_lock(p))
        check("while another process holds it: busy at once", (r.state, secs < 2) == ("busy", True))
        Path(stop).write_text("x")
        check("the other process ends by itself after its release", wait_for(lambda: child.poll() is not None, 20))
        check("after that the lock is free", L.try_lock(p).state == "held")
    finally:
        if child.poll() is None:
            child.kill()
        child.wait(10)

    p = fresh_path()
    ready, stop = str(TMP / "ready2"), str(TMP / "stop2")
    child = start_child(p, ready, stop)
    try:
        ok = wait_for(lambda: os.path.exists(ready) and Path(ready).read_text() != "", 20)
        check("the process to be killed holds the lock", ok and Path(ready).read_text() == "held" and L.try_lock(p).state == "busy")
        child.kill()
        child.wait(10)
        freed = wait_for(lambda: L.try_lock(p).state == "held", 10)
        check("after the process was killed the system frees the lock (no stale lock, nothing to take over)", freed)
    finally:
        if child.poll() is None:
            child.kill()
        child.wait(10)

    p = fresh_path()
    mine = L.try_lock(p)
    grand = subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(15)"],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        mine.release()
        check("a child process that is still running did not inherit the handle: the lock is free at once after release",
              L.try_lock(p).state == "held")
    finally:
        grand.kill()
        grand.wait(10)

    # ══════════════════════════════════════════════════════════════════════
    section("5. rules of the module (static)")
    src = MODULE.read_text(encoding="utf-8")
    tree = ast.parse(src)
    top_imports = sorted({a.name for n in tree.body if isinstance(n, ast.Import) for a in n.names}
                         | {n.module for n in tree.body if isinstance(n, ast.ImportFrom)})
    check("the module imports only errno, os and sys at the top (standard library, no garmin_config)", top_imports == ["errno", "os", "sys"])
    inner = sorted({a.name for f in ast.walk(tree) if isinstance(f, ast.FunctionDef)
                    for n in ast.walk(f) if isinstance(n, ast.Import) for a in n.names})
    check("msvcrt is imported inside the functions only", inner == ["msvcrt"])
    calls = {f"{n.func.value.id}.{n.func.attr}" for n in ast.walk(tree) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name)}
    check("the only os calls are open, lseek, close, fspath", {c for c in calls if c.startswith("os.")} ==
          {"os.open", "os.lseek", "os.close", "os.fspath"})
    check("no file is written, deleted, renamed or made (no remove, unlink, replace, rename, mkdir, makedirs, write, open())",
          not any(w in src.replace("os.open", "") for w in ("unlink", "os.remove", "os.replace", "os.rename", "mkdir", "makedirs", ".write(", "open(")))
    handlers = [n for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler)]
    def _handler_names(h):
        types = h.type.elts if isinstance(h.type, ast.Tuple) else [h.type]
        return {x.id for x in types if isinstance(x, ast.Name)}

    check("every handler catches only OSError, ImportError (msvcrt, interpreter end) and, in one place, ValueError; none catches PermissionError or Exception",
          all(_handler_names(h) and _handler_names(h) <= {"OSError", "ImportError", "ValueError"} for h in handlers) and len(handlers) >= 5)
    value_handlers = [h for h in handlers if "ValueError" in _handler_names(h)]
    check("ValueError is caught in exactly one handler, together with OSError, around os.open (the NUL path), nowhere else",
          len(value_handlers) == 1 and _handler_names(value_handlers[0]) == {"OSError", "ValueError"}
          and any(isinstance(t, ast.Try) and value_handlers[0] in t.handlers
                  and "os.open" in "".join(ast.unparse(s) for s in t.body) for t in ast.walk(tree)))
    check("no threading, no sleep, no wait (the module never waits)", "threading" not in src and "sleep" not in src and "LK_LOCK" not in src
          and "LK_RLCK" not in src and "LK_NBLCK" in src)
    check("the config holds the file name, and the name is not spelled in the module", cfg.PERSONAL_LOCK_FILE_NAME == "personal_run.lock"
          and "personal_run.lock" not in src)
    check("the module is in the build manifest with its two signatures",
          "garmin/garmin_personal_lock.py" in manifest.SHARED_SCRIPTS
          and manifest.SCRIPT_SIGNATURES_BASE.get("garmin/garmin_personal_lock.py") == ["def try_lock", "class PersonalLock"])
    def _live_lines(path):
        return [ln for ln in (SRC / path).read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.strip().startswith("#")]

    check("this test file is registered in conftest and run_tests.ps1 (on a line that is not a comment)",
          any("test_personal_lock.py" in ln for ln in _live_lines("tests/conftest.py"))
          and any(ln.lstrip().startswith("Run-And-Tee") and "test_personal_lock.py" in ln for ln in _live_lines("run_tests.ps1")))
finally:
    shutil.rmtree(TMP, ignore_errors=True)

summary()
