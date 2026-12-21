#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_archive_env.py — app/archive_env.py, the shared pre-step "set GARMIN_OUTPUT_DIR, reload garmin_config"
(v1.7.9.7, helper before the key mask P6d-2)

Run from the project folder:
    python tests/test_archive_env.py

No window, no network, no real archive: the data folders used here are folders inside the temporary folder of
gla_testenv, and the test puts the environment and garmin_config back to the state of gla_testenv at the end.
A sentinel text is used to look for leaks into the error text, the logs and the output.

Shared setup and helpers live in gla_testenv.py.
"""

import contextlib
import importlib
import io
import logging
import os
import sys
from pathlib import Path
from unittest.mock import patch

from gla_testenv import cfg, _TMPDIR  # noqa: F401  (sets up the environment; must precede garmin_* imports)
from support import check, section, summary

_SRC = Path(__file__).resolve().parent.parent
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from app import archive_env as ae  # noqa: E402

SENTINEL = "SENTINEL-ae-7f3c9a1d-DO-NOT-LEAK"
ORIGINAL_ENV = os.environ["GARMIN_OUTPUT_DIR"]
ORIGINAL_BASE = cfg.BASE_DIR
AREA = _TMPDIR / "ae_area"
AREA.mkdir(parents=True, exist_ok=True)


def _tree(folder):
    p = Path(folder)
    return sorted((str(f.relative_to(p)), f.stat().st_size) for f in p.rglob("*")) if p.exists() else []


class _Capture(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.records = []

    def emit(self, record):
        self.records.append(record)


@contextlib.contextmanager
def _watch():
    """Everything an output channel could carry: log records of every logger, stdout and stderr."""
    cap = _Capture()
    root = logging.getLogger()
    old_level, old_disable = root.level, logging.root.manager.disable
    logging.disable(logging.NOTSET)
    root.addHandler(cap)
    root.setLevel(logging.DEBUG)
    out, err = io.StringIO(), io.StringIO()
    box = {}
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            yield box
    finally:
        root.removeHandler(cap)
        root.setLevel(old_level)
        logging.disable(old_disable)
        box["records"] = len(cap.records)
        box["text"] = out.getvalue() + err.getvalue() + "\n".join(str(r.getMessage()) for r in cap.records)


def _restore():
    os.environ["GARMIN_OUTPUT_DIR"] = ORIGINAL_ENV
    importlib.reload(cfg)


try:
    # ═════════════════════════════════════════════════════════════════════════════
    section("1. A valid folder: the variable, garmin_config and the return value follow it")
    # ═════════════════════════════════════════════════════════════════════════════

    folder_a = str(AREA / "folder_a")
    result = ae.apply_base_dir(folder_a)
    check("1 the environment variable is exactly the given text", os.environ["GARMIN_OUTPUT_DIR"] == folder_a)
    check("2 garmin_config has been reloaded: BASE_DIR is the given folder", cfg.BASE_DIR == Path(folder_a))
    check("3 the derived paths follow (LOG_DIR, RAW_DIR below BASE_DIR)",
          Path(folder_a) in cfg.LOG_DIR.parents or cfg.LOG_DIR.parent == Path(folder_a) or str(cfg.LOG_DIR).startswith(folder_a))
    check("4 the returned module is the garmin_config module (the same object as sys.modules and as cfg)",
          result is sys.modules["garmin_config"] and result is cfg)
    folder_b = str(AREA / "folder_b")
    result_b = ae.apply_base_dir(folder_b)
    check("5 a second call moves everything to the second folder", cfg.BASE_DIR == Path(folder_b) and os.environ["GARMIN_OUTPUT_DIR"] == folder_b
          and result_b is cfg)

    # ═════════════════════════════════════════════════════════════════════════════
    section("2. Odd but valid texts are used exactly as given")
    # ═════════════════════════════════════════════════════════════════════════════

    padded = f"  {AREA / 'padded'}  "
    ae.apply_base_dir(padded)
    check("6 a text with spaces at the edges is not stripped (the variable is the given text)", os.environ["GARMIN_OUTPUT_DIR"] == padded)
    ae.apply_base_dir("~/ae_home_probe")
    check("7 a ~ text is passed on and expanded by garmin_config, not by the helper",
          os.environ["GARMIN_OUTPUT_DIR"] == "~/ae_home_probe" and cfg.BASE_DIR == Path("~/ae_home_probe").expanduser())
    check("8 the folder is not made (no folder appears for any of the texts)",
          not (AREA / "folder_a").exists() and not (AREA / "folder_b").exists() and not Path(padded.strip()).exists()
          and not Path("~/ae_home_probe").expanduser().exists())
    _restore()

    # ═════════════════════════════════════════════════════════════════════════════
    section("3. Anything else is a ValueError, before anything is changed")
    # ═════════════════════════════════════════════════════════════════════════════

    class _SubStr(str):
        pass

    REJECT = ["", " ", "   ", "\t", "\n", " \r\n ", None, 5, 0, 1.5, True, False, [], [folder_a], (folder_a,), {}, {"base_dir": folder_a},
              Path(folder_a), b"x", object(), _SubStr(folder_a), _SubStr(SENTINEL)]
    kept_env, kept_base, kept_log = os.environ["GARMIN_OUTPUT_DIR"], cfg.BASE_DIR, cfg.LOG_DIR
    leaks = []
    for value in REJECT:
        calls = []
        with patch("importlib.reload", side_effect=lambda m: calls.append(m)):
            try:
                ae.apply_base_dir(value)
                msg = None
            except ValueError as e:
                msg = str(e)
            except Exception as e:  # noqa: BLE001
                msg = f"wrong error {type(e).__name__}"
        if msg is not None and (SENTINEL in msg or str(folder_a) in msg):
            leaks.append(value)
        check(f"9 {value!r:.40}: ValueError with the fixed text, nothing reloaded, nothing changed",
              msg == ae._TXT_BAD and calls == [] and os.environ["GARMIN_OUTPUT_DIR"] == kept_env
              and cfg.BASE_DIR == kept_base and cfg.LOG_DIR == kept_log)
    check("10 the error text never quotes the value", not leaks)
    check("11 the error text is one fixed sentence", isinstance(ae._TXT_BAD, str) and "base_dir" in ae._TXT_BAD)

    # a missing variable is not made up either
    saved = os.environ.pop("GARMIN_OUTPUT_DIR")
    try:
        try:
            ae.apply_base_dir("")
            made_up = True
        except ValueError:
            made_up = "GARMIN_OUTPUT_DIR" in os.environ
        check("12 a refused call does not create the variable", made_up is False)
    finally:
        os.environ["GARMIN_OUTPUT_DIR"] = saved

    # ═════════════════════════════════════════════════════════════════════════════
    section("4. Exactly one reload of exactly one module; nothing else is touched")
    # ═════════════════════════════════════════════════════════════════════════════

    reloaded = []
    real_reload = importlib.reload

    def _spy(module):
        reloaded.append(module.__name__)
        return real_reload(module)

    marks = {"GARMIN_EMAIL": "mark-email", "GARMIN_PASSWORD": "mark-pw", "GARMIN_SESSION_LOG_PREFIX": "mark-prefix",
             "GARMIN_REQUEST_DELAY_MIN": "7.5"}
    with patch.dict(os.environ, marks):
        env_before = dict(os.environ)
        with patch("importlib.reload", _spy):
            ae.apply_base_dir(str(AREA / "folder_c"))
        env_after = dict(os.environ)
    check("13 garmin_config is reloaded once and nothing else", reloaded == ["garmin_config"])
    changed = {k for k in set(env_before) | set(env_after) if env_before.get(k) != env_after.get(k)}
    check("14 exactly one environment variable changed: GARMIN_OUTPUT_DIR (the other GARMIN_ variables keep marked values)",
          changed == {"GARMIN_OUTPUT_DIR"} and all(env_after.get(k) == v for k, v in marks.items()))
    _restore()

    # ═════════════════════════════════════════════════════════════════════════════
    section("5. The helper is quiet: no log, no output, no file")
    # ═════════════════════════════════════════════════════════════════════════════

    before = _tree(_TMPDIR)
    with _watch() as seen:
        ae.apply_base_dir(str(AREA / "folder_d"))
        for value in ("", None, 5, SENTINEL.encode()):
            with contextlib.suppress(ValueError):
                ae.apply_base_dir(value)
    check("15 no log record and nothing on stdout or stderr", seen["records"] == 0 and seen["text"] == "")
    check("16 no file or folder was made", _tree(_TMPDIR) == before)
    _restore()

    # ═════════════════════════════════════════════════════════════════════════════
    section("6. The test puts the environment back; the module is registered")
    # ═════════════════════════════════════════════════════════════════════════════

    check("17 after the test the variable and garmin_config are as gla_testenv left them",
          os.environ["GARMIN_OUTPUT_DIR"] == ORIGINAL_ENV and cfg.BASE_DIR == ORIGINAL_BASE)

    def _live_lines(path):
        return [ln for ln in (_SRC / path).read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.strip().startswith("#")]

    check("18 this test file is in conftest and in run_tests.ps1 (on a line that is not a comment)",
          any("test_archive_env.py" in ln for ln in _live_lines("tests/conftest.py"))
          and any(ln.lstrip().startswith("Run-And-Tee") and "test_archive_env.py" in ln for ln in _live_lines("run_tests.ps1")))
    sys.path.insert(0, str(_SRC / "compiler"))
    import build_manifest as _bm  # noqa: E402

    check("19 the module is in the build manifest with its marker, and the marker is in the code",
          "app/archive_env.py" in _bm.SCRIPT_SIGNATURES_BASE and "def apply_base_dir" in _bm.SCRIPT_SIGNATURES_BASE["app/archive_env.py"]
          and "def apply_base_dir" in (_SRC / "app/archive_env.py").read_text(encoding="utf-8"))
finally:
    _restore()

summary()
