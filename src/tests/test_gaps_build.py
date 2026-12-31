# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
tests/test_gaps_build.py
Gaps the mutation round of v1.7.9.10 found in the release scripts: the check of the release files, the question
"is there a published release already" and the check of what is inside a built EXE.
Nothing is built, installed or asked over the network.
"""

import hashlib
import os
import sys
import types
import zipfile
from pathlib import Path

import pytest

_SRC = Path(__file__).resolve().parent.parent
for _p in (_SRC, _SRC / "garmin", _SRC / "compiler"):
    sys.path.insert(0, str(_p))

import build_all_github  # noqa: E402
import build_b  # noqa: E402
import build_manifest as manifest  # noqa: E402
import build_venv  # noqa: E402
import exe_modules  # noqa: E402

STARTED = 1_800_000_000.0


def _release(root: Path, mtime: float = STARTED) -> None:
    """The eight release files as a good build writes them."""
    for variant in ("A", "B"):
        names = build_venv.names_for(variant)
        for target, inside in (("t2", "scripts/garmin/build_variant.py"),
                               ("t3", "_internal/scripts/garmin/build_variant.py")):
            zip_path, sum_path = root / names[f"{target}_zip"], root / names[f"{target}_checksum"]
            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.writestr(names[f"{target}_exe"], "x")
                zf.writestr(inside, f'BUILD_VARIANT = "{variant}"\n')
            digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()
            sum_path.write_text(f"{digest}  {zip_path.name}\n", encoding="ascii")
            for path in (zip_path, sum_path):
                os.utime(path, (mtime, mtime))


def test_good_release_files_pass(tmp_path):
    _release(tmp_path)
    assert build_b.check_release_files(tmp_path, STARTED) == []


def test_every_missing_release_file_is_named(tmp_path):
    wrong = build_b.check_release_files(tmp_path, STARTED)
    assert len(wrong) == 8 and all(line.endswith(": missing") for line in wrong)


@pytest.mark.parametrize("age, ok", [(1.5, True), (2.0, True), (2.5, False)])
def test_a_release_file_of_an_earlier_run_is_found(tmp_path, age, ok):
    _release(tmp_path, STARTED - age)
    wrong = build_b.check_release_files(tmp_path, STARTED)
    assert (wrong == []) is ok
    assert ok or len(wrong) == 8


def test_a_wrong_checksum_is_found(tmp_path):
    _release(tmp_path)
    path = tmp_path / build_venv.names_for("B")["t3_checksum"]
    path.write_text("0" * 64, encoding="ascii")
    os.utime(path, (STARTED, STARTED))
    wrong = build_b.check_release_files(tmp_path, STARTED)
    assert len(wrong) == 1 and "does not fit" in wrong[0]


@pytest.mark.parametrize("status", [401, 403, 500])
def test_only_404_means_there_is_no_published_release(monkeypatch, status):
    error = build_all_github.requests.HTTPError(response=types.SimpleNamespace(status_code=status))

    def _api(*args, **kw):
        raise error

    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/name")
    monkeypatch.setattr(build_all_github, "_api", _api)
    with pytest.raises(build_all_github.requests.HTTPError):
        build_all_github._published_release_exists("v0")
    error.response.status_code = 404
    assert build_all_github._published_release_exists("v0") is False


def test_only_the_upload_of_a_file_gets_the_long_time_limit(monkeypatch, tmp_path):
    limits = []

    def _request(method, url, **kw):
        limits.append((method, kw["timeout"]))
        return types.SimpleNamespace(raise_for_status=lambda: None)

    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    monkeypatch.setattr(build_all_github.requests, "request", _request)
    asset = tmp_path / "release.zip"
    asset.write_bytes(b"x")
    build_all_github._api("GET", "u")
    build_all_github._upload_asset("u{?name,label}", asset)
    assert limits[0] == ("GET", 60)
    # a few hundred MB on a slow line need minutes
    assert limits[1][0] == "POST" and limits[1][1] >= 600


# ── What is inside a built EXE ────────────────────────────────────────────────

def _fake_exe(monkeypatch, outer, inner):
    """A stand-in for PyInstaller's archive reader: `outer` are the files of the EXE, `inner` the modules of its PYZ."""
    class _Reader:
        def __init__(self, path):
            self.toc = {name: (0, 0, 0, 0, "b") for name in outer}
            self.toc["PYZ.pyz"] = (0, 0, 0, 0, "z")

        def open_embedded_archive(self, name):
            assert name == "PYZ.pyz"
            return types.SimpleNamespace(toc=dict.fromkeys(inner))

    readers = types.ModuleType("PyInstaller.archive.readers")
    readers.CArchiveReader = _Reader
    for name in ("PyInstaller", "PyInstaller.archive"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    monkeypatch.setitem(sys.modules, "PyInstaller.archive.readers", readers)


def test_the_names_of_the_exe_and_of_its_python_modules_are_read(monkeypatch):
    _fake_exe(monkeypatch, ["lib\\sub\\file.dll", "extra/data.bin"], ["requests.adapters", "garminconnect"])
    assert exe_modules.top_names("x.exe") == {"lib", "extra", "PYZ", "requests", "garminconnect"}


@pytest.mark.parametrize("variant", ["A", "B"])
def test_the_check_of_an_exe_passes_only_with_the_content_of_its_variant(monkeypatch, variant):
    a_only = list(exe_modules.GARMINCONNECT_PACKAGES)
    good = a_only if variant == "A" else list(manifest.HIDDEN_IMPORTS_B_ADD)
    bad = list(manifest.HIDDEN_IMPORTS_B_ADD) if variant == "A" else a_only + list(manifest.HIDDEN_IMPORTS_B_ADD)
    _fake_exe(monkeypatch, [], good)
    assert exe_modules.main([variant, "one.exe", "two.exe"]) == 0
    _fake_exe(monkeypatch, [], bad)
    assert exe_modules.main([variant, "one.exe"]) == 1
