#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_session_log.py — garmin_session_log (the session log file of one run, v1.7.9.7, block P6e-1)

Run from the project folder:
    python tests/test_session_log.py

start() makes the folders and the file with a RedactFilter on the handler before it is attached; close() takes the handler off,
copies the file to the fail folder when the run had errors or incomplete days and keeps the newest files of the prefix. Nothing
here reads a setting or a key: the folders, the prefix and the number of files come from the test. Everything runs in a temp folder.
"""

import contextlib
import logging
import os
import re
import time
from pathlib import Path
from unittest.mock import patch

from gla_testenv import _TMPDIR  # sets up the environment; must precede garmin_* imports
from support import check, section, summary

import garmin_redact as redact  # noqa: E402
import garmin_session_log as sl  # noqa: E402

SECRET = "SECRET-VALUE-PE1-5f3a9c"
BASE = _TMPDIR / "session_log_test"
_N = [0]


def _dirs():
    """A fresh pair of (log folder, fail folder) that do not exist yet."""
    _N[0] += 1
    base = BASE / f"case{_N[0]}"
    return base / "recent", base / "fail"


class _Cap(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, record):
        self.lines.append(f"{record.levelname} {record.getMessage()}")


@contextlib.contextmanager
def _logging_on():
    """The suite switches logging off; on for the block only, root at DEBUG, and the root handlers as they were afterwards."""
    root = logging.getLogger()
    old_level, disabled, handlers = root.level, logging.root.manager.disable, list(root.handlers)
    logging.disable(logging.NOTSET)
    root.setLevel(logging.DEBUG)
    try:
        yield
    finally:
        for h in list(root.handlers):
            if h not in handlers:
                root.removeHandler(h)
        root.setLevel(old_level)
        logging.disable(disabled)


def _set_age(path, seconds_ago):
    t = time.time() - seconds_ago
    os.utime(path, (t, t))


def _make_old(folder, prefix, count, start_age=1000):
    """`count` files "<prefix>_old<i>.log", file 0 the oldest (one second younger each)."""
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for i in range(count):
        p = folder / f"{prefix}_2020-01-01_{i:06d}.log"
        p.write_text(f"old {i}\n", encoding="utf-8")
        _set_age(p, start_age - i)
        paths.append(p)
    return paths


# ══════════════════════════════════════════════════════════════════════════════
section("P6e-1.1 start(): the folders, the file, the handler")
with _logging_on():
    root = logging.getLogger()
    before = list(root.handlers)
    log_dir, fail_dir = _dirs()
    s = sl.start(log_dir, fail_dir, "garmin")
    check("the log folder is made (parents too)", log_dir.is_dir())
    check("the fail folder is made (parents too)", fail_dir.is_dir())
    check("the file is in the log folder", s.path.parent == log_dir and s.path.exists())
    check("the file name is <prefix>_<date>_<time>.log",
          re.fullmatch(r"garmin_\d{4}-\d{2}-\d{2}_\d{6}\.log", s.path.name) is not None)
    check("exactly one handler was attached to the root logger", [h for h in root.handlers if h not in before] == [s._handler])
    check("the handler takes DEBUG", s._handler.level == logging.DEBUG)
    check("the handler carries a RedactFilter", any(isinstance(f, redact.RedactFilter) for f in s._handler.filters))
    logging.getLogger("p6e1.test").debug("a debug line")
    logging.getLogger("p6e1.test").warning("ä ö ü ✓ unicode")
    s.close()
    text = s.path.read_text(encoding="utf-8")
    check("the format is time, level, message", re.search(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} DEBUG a debug line$", text, re.M) is not None)
    check("the file is UTF-8", "ä ö ü ✓ unicode" in text)
    other = sl.start(log_dir, fail_dir, "daily")
    check("another prefix gives another file name", other.path.name.startswith("daily_"))
    other.close()

    section("P6e-1.2 the RedactFilter is on the handler before it is attached")
    seen = []
    real_add = logging.Logger.addHandler

    def spy_add(self, handler):
        seen.append([type(f).__name__ for f in handler.filters])
        return real_add(self, handler)

    log_dir, fail_dir = _dirs()
    with patch.object(logging.Logger, "addHandler", spy_add):
        s = sl.start(log_dir, fail_dir, "garmin")
    check("the filter was already on the handler when addHandler ran", seen == [["RedactFilter"]])
    s.close()

    section("P6e-1.3 a registered secret is masked in the file, also one registered after start()")
    log_dir, fail_dir = _dirs()
    s = sl.start(log_dir, fail_dir, "garmin")
    redact.register_secret(SECRET, "PE1_SECRET")
    try:
        logging.getLogger("p6e1.test").error(f"the key is {SECRET} in a text")
        logging.getLogger("p6e1.test").error("as an argument: %s", SECRET)
        try:
            raise RuntimeError(f"failed with {SECRET}")
        except RuntimeError:
            logging.getLogger("p6e1.test").exception("with a traceback")
    finally:
        s.close()
        redact.clear_secrets()
    text = s.path.read_text(encoding="utf-8")
    check("the secret is not in the file", SECRET not in text)
    check("its label is", text.count("[PE1_SECRET]") >= 3)

# ══════════════════════════════════════════════════════════════════════════════
section("P6e-1.4 close(): the handler goes, the file is closed, a second call does nothing")
with _logging_on():
    root = logging.getLogger()
    before = list(root.handlers)
    log_dir, fail_dir = _dirs()
    s = sl.start(log_dir, fail_dir, "garmin")
    handler = s._handler
    s.close()
    check("the handler is off the root logger", handler not in root.handlers and list(root.handlers) == before)
    check("the stream of the handler is closed", handler.stream is None)
    logging.getLogger("p6e1.test").warning("after the close")
    check("nothing is written after the close", "after the close" not in s.path.read_text(encoding="utf-8"))
    _set_age(s.path, 50)
    s.close()
    s.close(had_errors=True)
    check("a second close() does nothing (no copy)", not (fail_dir / s.path.name).exists())

# ══════════════════════════════════════════════════════════════════════════════
section("P6e-1.5 close(): the copy in the fail folder")
with _logging_on():
    for label, kw, copied in (("clean run", {}, False), ("had_errors", {"had_errors": True}, True),
                              ("had_incomplete", {"had_incomplete": True}, True),
                              ("both", {"had_errors": True, "had_incomplete": True}, True)):
        log_dir, fail_dir = _dirs()
        s = sl.start(log_dir, fail_dir, "garmin")
        logging.getLogger("p6e1.test").warning(f"line of {label}")
        s.close(**kw)
        target = fail_dir / s.path.name
        check(f"{label}: the copy {'exists' if copied else 'does not exist'}", target.exists() == copied)
        if copied:
            check(f"{label}: the copy has the content of the file", target.read_text(encoding="utf-8") == s.path.read_text(encoding="utf-8"))
        check(f"{label}: the original stays in the log folder", s.path.exists())
    log_dir, fail_dir = _dirs()
    s = sl.start(log_dir, fail_dir, "garmin")
    s.close(had_errors=True)
    check("the fail folder holds nothing but the copy", [p.name for p in fail_dir.iterdir()] == [s.path.name])

# ══════════════════════════════════════════════════════════════════════════════
section("P6e-1.6 close(): the newest `keep` files of the prefix stay")
with _logging_on():
    log_dir, fail_dir = _dirs()
    olds = _make_old(log_dir, "garmin", 5)
    foreign = _make_old(log_dir, "daily", 3)
    overlap = [log_dir / "garmin_background_2020-01-01_000001.log", log_dir / "garmin_bulk_2020-01-01_000002.log",
               log_dir / "garmin_2020-01-01.log", log_dir / "garmin__2020-01-01_000003.log"]     # the families of the app, and two odd names
    for p in overlap:
        p.write_text("not a file of the prefix garmin", encoding="utf-8")
        _set_age(p, 3000)
    note = log_dir / "garmin_notes.txt"
    note.write_text("not a log", encoding="utf-8")
    s = sl.start(log_dir, fail_dir, "garmin")
    s.close(keep=3)
    left = sorted(p.name for p in log_dir.glob("garmin_*.log") if p not in overlap)
    check("keep=3: this run's file and the two newest old files stay", left == sorted([s.path.name, olds[4].name, olds[3].name]))
    check("the other prefix is not touched", all(p.exists() for p in foreign))
    check("a longer prefix that starts with it (garmin_background, garmin_bulk) and names that do not follow the form are not touched",
          all(p.exists() for p in overlap))
    check("only files of the form <prefix>_<date>_<time>.log are counted: the older old files are gone",
          sorted(p.name for p in log_dir.glob("garmin_2020*.log") if p not in overlap) == sorted([olds[3].name, olds[4].name]))
    check("a file that is not <prefix>_*.log is not touched", note.exists())

    log_dir, fail_dir = _dirs()
    olds = _make_old(log_dir, "garmin", 4)
    s = sl.start(log_dir, fail_dir, "garmin")
    _set_age(s.path, 5000)                                   # the file of this run is the oldest by its time
    s.close(keep=2)
    left = sorted(p.name for p in log_dir.glob("garmin_*.log"))
    check("the file of this run is never deleted, even when it is the oldest", s.path.name in left)
    check("keep=2: this run's file and one old file stay", left == sorted([s.path.name, olds[3].name]))

    for keep in (1, 0, -4):
        log_dir, fail_dir = _dirs()
        _make_old(log_dir, "garmin", 3)
        s = sl.start(log_dir, fail_dir, "garmin")
        s.close(keep=keep)
        check(f"keep={keep}: only this run's file stays (the same as keep=1)",
              [p.name for p in log_dir.glob("garmin_*.log")] == [s.path.name])

    log_dir, fail_dir = _dirs()
    olds = _make_old(log_dir, "garmin", 10)
    s = sl.start(log_dir, fail_dir, "garmin")
    s.close(keep=12)                                          # 10 old + this run = 11 files, 12 may stay: a negative slice would delete 9
    check("fewer files than keep: nothing is deleted", all(p.exists() for p in olds) and s.path.exists())
    log_dir, fail_dir = _dirs()
    olds = _make_old(log_dir, "garmin", 10)
    s = sl.start(log_dir, fail_dir, "garmin")
    s.close(keep=11)
    check("exactly keep files: nothing is deleted", all(p.exists() for p in olds) and s.path.exists())

    log_dir, fail_dir = _dirs()
    olds = _make_old(log_dir, "garmin", 4)
    s = sl.start(log_dir, fail_dir, "garmin")
    s.close(had_errors=True, keep=1)
    check("the copy in the fail folder is not part of the clean-up", (fail_dir / s.path.name).exists())

# ══════════════════════════════════════════════════════════════════════════════
section("P6e-1.7 start() fails loudly, close() never raises")
with _logging_on():
    root = logging.getLogger()
    before = list(root.handlers)
    blocker = BASE / "a_file"
    blocker.parent.mkdir(parents=True, exist_ok=True)
    blocker.write_text("x", encoding="utf-8")
    raised = None
    try:
        sl.start(blocker / "recent", BASE / "fail_x", "garmin")
    except OSError as e:
        raised = e
    check("a log folder below a file: start() raises OSError", raised is not None)
    check("... and attaches no handler", list(root.handlers) == before)

    log_dir, fail_dir = _dirs()
    s = sl.start(log_dir, fail_dir, "garmin")
    cap = _Cap()
    root.addHandler(cap)
    try:
        err = None
        try:
            with patch.object(sl.shutil, "copy2", side_effect=PermissionError(str(fail_dir / "garmin_test_name.log"))):   # the copy cannot be made; its text carries a path
                s.close(had_errors=True)
        except BaseException as e:  # noqa: BLE001
            err = e
    finally:
        root.removeHandler(cap)
    check("a copy that fails: close() raises nothing", err is None)
    warn = [t for t in cap.lines if t.startswith("WARNING")]
    check("... and says so in one warning with the exception type only",
          len(warn) == 1 and "copy the session log" in warn[0] and "garmin_test_" not in warn[0])

    log_dir, fail_dir = _dirs()
    s = sl.start(log_dir, fail_dir, "garmin")
    cap = _Cap()
    root.addHandler(cap)
    try:
        err = None
        try:
            with patch.object(Path, "iterdir", side_effect=PermissionError(str(_TMPDIR))):
                s.close(keep=3)
        except BaseException as e:  # noqa: BLE001
            err = e
    finally:
        root.removeHandler(cap)
    check("a clean-up that fails: close() raises nothing", err is None)
    warn = [t for t in cap.lines if t.startswith("WARNING")]
    check("... one warning with the exception type only", len(warn) == 1 and "PermissionError" in warn[0] and "garmin_test_" not in warn[0])

    log_dir, fail_dir = _dirs()
    olds = _make_old(log_dir, "garmin", 4)
    s = sl.start(log_dir, fail_dir, "garmin")
    cap = _Cap()
    root.addHandler(cap)
    real_unlink = Path.unlink

    def unlink_one_fails(self, *a, **k):
        if self.name == olds[0].name:
            raise PermissionError(str(self))
        return real_unlink(self, *a, **k)
    try:
        err = None
        try:
            with patch.object(Path, "unlink", unlink_one_fails):
                s.close(keep=1)
        except BaseException as e:  # noqa: BLE001
            err = e
    finally:
        root.removeHandler(cap)
    check("one old file that cannot be deleted: close() raises nothing", err is None)
    check("... the other old files are deleted, the one that failed stays",
          olds[0].exists() and not any(p.exists() for p in olds[1:]))
    warn = [t for t in cap.lines if t.startswith("WARNING")]
    check("... one warning with the exception type only", len(warn) == 1 and "PermissionError" in warn[0] and "garmin_test_" not in warn[0])

    log_dir, fail_dir = _dirs()
    s = sl.start(log_dir, fail_dir, "garmin")
    err = None
    try:
        s.close(keep="not a number")
    except BaseException as e:  # noqa: BLE001
        err = e
    check("a keep that is not a number: close() raises nothing", err is None)

    log_dir, fail_dir = _dirs()
    s = sl.start(log_dir, fail_dir, "garmin")
    root.removeHandler(s._handler)                            # somebody else took the handler off already
    err = None
    try:
        s.close()
    except BaseException as e:  # noqa: BLE001
        err = e
    check("a handler that is already off the root logger: close() raises nothing", err is None)

check("no handler of this test is left on the root logger", all(not isinstance(h, logging.FileHandler) or
      "session_log_test" not in getattr(h, "baseFilename", "") for h in logging.getLogger().handlers))

summary()
