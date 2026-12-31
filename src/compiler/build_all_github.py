#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
build_all_github.py
CI-only entry point (.github/workflows/build-release.yml, workflow_dispatch).

Two commands, one per job of the workflow (v1.7.9.9.1), so that the build,
which runs the code of many packages, never holds the right to publish:

  build_all_github.py build             no token, no GitHub access
  build_all_github.py publish <folder>  needs GITHUB_TOKEN with write access

build runs build_all.main() completely unchanged — the local build pipeline
(tests, Target 2, Target 3, post-build validation) does not know or care
whether it is running locally or in CI. The variant B venv is made by the
build itself next to the A venv. The workflow hands the eight output files
(v1.7.9.8: T2 and T3, variant A and B, each ZIP with its .sha256; variant B
with "_personal_API" in the name) to the second job.

publish checks the eight files in <folder> again and creates a GitHub
Release with them. It needs only the requests package.

build_all.main() raises SystemExit(1) on any test/build failure (see its
own sys.exit(1) calls); since that is never caught here, the build job fails
and the publish job never starts. The release is
created as a draft, the files are uploaded, and only then it is published
(v1.7.9.8); a failed upload deletes the draft and ends the run with an error.

Sets GLA_BUILD_VENV_DIR when it is loaded, so build_venv.py's
ensure_build_venv() (compiler/build_venv.py) builds in a CI-owned venv
instead of build_manifest.BUILD_VENV_DIR (D:\\Garmin\\.venv_gla — the
local dev machines' hardcoded path, left untouched for local builds).

Never imported by build_all.py itself or any local build script — a
local `python build_all.py` run never touches this file or the GitHub
API.
"""

import os
import subprocess
import sys
import zipfile
from pathlib import Path

import requests

import build_all
import build_b
import build_venv

# Neither of these needs to happen before the imports above — build_all's
# own GLA_BUILD_VENV_DIR read and this module's prints all happen later,
# inside main() — kept below the imports so ruff's E402 (module level
# import not at top of file) stays clean.
os.environ.setdefault("GLA_BUILD_VENV_DIR", r"D:\_gla_ci_venv")

# Windows' console/subprocess default encoding is cp1252, not UTF-8 — same
# class of problem build_all.py's own _Tee already works around for ITS
# output. Reconfiguring here covers every print() in this module (e.g. the
# ✓ below) that runs after build_all.main() has restored the real
# stdout/stderr streams.
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

_root = Path(__file__).parent.parent   # compiler/ → src/

# v1.7.9.8 (P7.4): the 8 release files — T2 and T3, variant A and B, each ZIP with its .sha256. The names come from
# the same place the build and the program's update use (build_venv.names_for).
_ASSET_FILES = [build_venv.names_for(variant)[f"{target}_{kind}"]
                for variant in ("A", "B") for target in ("t2", "t3") for kind in ("zip", "checksum")]


def _read_app_version() -> str:
    sys.path.insert(0, str(_root))
    import version  # noqa: E402 — import-free module, safe this late
    return version.APP_VERSION


def _release_notes() -> str:
    """HEAD commit message body, unless GLA_RELEASE_NOTES_OVERRIDE is set
    (workflow_dispatch input — the 99%-case default is the commit
    message of the release commit; override covers anything that went
    wrong with that commit's message or a last-minute correction)."""
    override = os.environ.get("GLA_RELEASE_NOTES_OVERRIDE", "").strip()
    if override:
        return override
    result = subprocess.run(
        ["git", "log", "-1", "--pretty=%B"],
        cwd=str(_root.parent), capture_output=True, text=True, check=True,
        encoding="utf-8",
    )
    return result.stdout.strip()


def _api(method: str, url: str, **kwargs):
    token = os.environ["GITHUB_TOKEN"]
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        **kwargs.pop("headers", {}),
    }
    resp = requests.request(method, url, headers=headers, timeout=kwargs.pop("timeout", 60), **kwargs)
    resp.raise_for_status()
    return resp


def _releases_url(suffix: str = "") -> str:
    return f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/releases{suffix}"


def _published_release_exists(tag: str) -> bool:
    """GitHub answers 404 when no published release has this tag (drafts are not listed here)."""
    try:
        _api("GET", _releases_url(f"/tags/{tag}"))
    except requests.HTTPError as exc:
        if exc.response is not None and exc.response.status_code == 404:
            return False
        raise
    return True


def _create_draft(tag: str, notes: str, prerelease: bool) -> dict:
    """A draft is not public and creates no tag; _publish_release() makes it public. The tag then points to the
    commit of this workflow run; without target_commitish GitHub takes the newest commit of the default branch.
    A tag that already exists keeps its commit. If the workflow files on main differ from that commit, GitHub refuses."""
    payload = {
        "tag_name": tag,
        "target_commitish": os.environ["GITHUB_SHA"],
        "name": tag,
        "body": notes,
        "draft": True,
        "prerelease": prerelease,
    }
    return _api("POST", _releases_url(), json=payload).json()


def _publish_release(release_id: int, prerelease: bool) -> dict:
    payload = {
        "draft": False,
        "prerelease": prerelease,
        "make_latest": "false" if prerelease else "true",
    }
    return _api("PATCH", _releases_url(f"/{release_id}"), json=payload).json()


def _remove_draft(release_id: int):
    """After a failure. Deletes the release only while GitHub says it is still a draft: a publish request whose
    answer got lost may have succeeded. Returns the release if it turns out to be published, else None."""
    try:
        release = _api("GET", _releases_url(f"/{release_id}")).json()
        if release["draft"] is False:
            return release
        _api("DELETE", _releases_url(f"/{release_id}"))
        print("  The draft release was deleted — nothing was published.")
    except Exception as exc:
        print(f"  ⚠ The draft release (id {release_id}) could not be removed ({type(exc).__name__}: {exc}). "
              "Look at the releases page and delete it by hand.")
    return None


_UPLOAD_TIMEOUT_S = 900


def _upload_asset(upload_url: str, path: Path) -> None:
    base_url = upload_url.split("{", 1)[0]   # strip the templated {?name,label} part
    # the limit covers sending the whole file (several hundred MB); 60 s broke a release run (v1.7.9.11)
    _api("POST", base_url, params={"name": path.name},
         data=path.read_bytes(),
         headers={"Content-Type": "application/octet-stream"}, timeout=_UPLOAD_TIMEOUT_S)


def _stop_if_missing(folder: Path) -> None:
    missing = [name for name in _ASSET_FILES if not (folder / name).is_file()]
    if missing:
        print(f"  ✗ Expected build output missing: {', '.join(missing)} — no release was created.")
        sys.exit(1)


def build() -> None:
    build_all.main()
    _stop_if_missing(_root)


def publish(folder: Path) -> None:
    version_str = _read_app_version()
    tag = f"v{version_str}"
    notes = _release_notes()
    prerelease = os.environ.get("GLA_RELEASE_PRERELEASE", "false").strip().lower() == "true"

    # before the release exists: a release without all of its files must not be published
    _stop_if_missing(folder)
    # the files come from another job: sums, names and variant once more (0: their time stamps say nothing here)
    try:
        wrong = build_b.check_release_files(folder, 0)
    except (zipfile.BadZipFile, UnicodeDecodeError) as exc:
        wrong = [f"a file cannot be read ({type(exc).__name__}: {exc})"]
    if wrong:
        for line in wrong:
            print(f"  ✗ {line}")
        print("  ✗ The release files are not intact — no release was created.")
        sys.exit(1)

    # a draft could be created next to an existing release of the same tag and would fail only when published
    if _published_release_exists(tag):
        print(f"  ✗ A release {tag} is already published — no release was created.")
        sys.exit(1)

    print(f"\nCreating draft release {tag} (prerelease={prerelease}) ...")
    release = _create_draft(tag, notes, prerelease)

    # the draft becomes public only after the last upload; a failure (also a cancelled run) removes it
    uploaded = False
    try:
        for name in _ASSET_FILES:
            print(f"  Uploading {name} ...")
            _upload_asset(release["upload_url"], folder / name)
        uploaded = True
        print("  Publishing ...")
        release = _publish_release(release["id"], prerelease)
    except BaseException as exc:
        print(f"  ✗ The release failed: {type(exc).__name__}: {exc}")
        published = _remove_draft(release["id"])
        if published is None:
            raise
        if not uploaded:  # published from outside during the uploads: incomplete, never a success, never deleted
            print("  ✗ The release is PUBLIC but files are missing. Delete it by hand on the releases page.")
            raise
        print("  The release is published after all, with all files; only GitHub's answer was lost.")
        release = published

    print(f"\n✓ Release published: {release['html_url']}")


def main(args: list) -> None:
    if args == ["build"]:
        build()
    elif len(args) == 2 and args[0] == "publish":
        publish(Path(args[1]))
    else:
        print("Usage: build_all_github.py build | publish <folder with the 8 release files>")
        sys.exit(2)


if __name__ == "__main__":
    main(sys.argv[1:])
