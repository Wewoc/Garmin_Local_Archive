# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
tests/test_gaps_archive.py
Gaps the mutation round of v1.7.9.10 found where archive data are at stake: Personal store and import, merge in the
writer, mirror container, backup of the Personal store, Body Battery repair, finish step and Force-Refetch.
Every folder is below pytest's tmp_path.
"""

import json
import logging
import sys
from pathlib import Path

import pytest

_SRC = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_SRC))
sys.path.insert(0, str(_SRC / "garmin"))

import garmin_backup_personal as backup  # noqa: E402
import garmin_config as cfg  # noqa: E402
import garmin_container as container  # noqa: E402
import garmin_force_refetch as ffr  # noqa: E402
import garmin_import_mirror as mirror  # noqa: E402
import garmin_personal_finish as fin  # noqa: E402
import garmin_personal_force as force  # noqa: E402
import garmin_personal_writer as pw  # noqa: E402
import garmin_repair_body_battery as bb  # noqa: E402
import garmin_writer as writer  # noqa: E402

D1, D2, D3, D4 = "2026-03-01", "2026-03-02", "2026-03-03", "2026-03-04"
AT = "2026-12-04T08:00:00"


@pytest.fixture
def store(tmp_path, monkeypatch):
    """The paths of the archive, all below tmp_path."""
    for name, rel in (("LOG_DIR", "log"), ("RAW_DIR", "raw"), ("SUMMARY_DIR", "summary"),
                      ("QUALITY_LOG_FILE", "log/quality_log.json"), ("PERSONAL_DIR", "personal"),
                      ("PERSONAL_RAW_DIR", "personal/raw"), ("PERSONAL_SOURCE_DIR", "personal/source"),
                      ("PERSONAL_BACKUP_DIR", "backup/personal"),
                      ("PERSONAL_RAW_BACKUP_DIR", "backup/personal/raw"),
                      ("PERSONAL_SOURCE_BACKUP_DIR", "backup/personal/source"),
                      ("FORCE_REFETCH_BACKUP_DIR", "backup/force_refetch")):
        monkeypatch.setattr(cfg, name, tmp_path / rel)
    return tmp_path


@pytest.fixture
def records(monkeypatch):
    """The log records of the modules under test, also when another test module switched logging off."""
    before = logging.root.manager.disable
    logging.disable(logging.NOTSET)
    found = []

    class _Keep(logging.Handler):
        def emit(self, record):
            found.append(record)

    handler = _Keep()
    logging.getLogger().addHandler(handler)
    yield found
    logging.getLogger().removeHandler(handler)
    logging.disable(before)


def _write_day(day, values):
    return pw.write_day(day, {"hr": {"values": values}}, {"date": day, "user_summary": {"v": values}}, AT)


# ── Personal store ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("other", [D1, D3, None])
def test_a_raw_day_of_another_date_is_refused_and_nothing_is_written(store, other):
    result = pw.write_day(D2, {"hr": {"values": [1]}}, {"date": other, "user_summary": {"v": [1]}}, AT)
    assert result == pw.FAILED
    assert not list(store.rglob("*.json"))


# ── Merge of the Personal day into the summary ────────────────────────────────

@pytest.mark.parametrize("key", ["aaa_section", "stats"])
def test_sections_of_both_sides_are_filled_field_by_field(monkeypatch, key):
    """The key sorts before and after "date": both are merged."""
    monkeypatch.setattr(writer, "_stages", lambda raw: {})
    merged = writer._merge_personal({key: {"a": 1, "b": 2}}, {"date": D1, key: {"c": 3}})
    assert merged[key] == {"a": 1, "b": 2, "c": 3}


@pytest.mark.parametrize("api, personal, expected", [
    ({"s": [1, 2, 3]}, {"s": {"a": 1}}, [1, 2, 3]),     # the winner is no dict: it stays whole
    ({"s": {"a": 1, "b": 2}}, {}, {"a": 1, "b": 2}),     # the other side lacks the section
    ({"s": {"a": 1, "b": 2}}, {"s": []}, {"a": 1, "b": 2}),
])
def test_only_two_filled_sections_are_merged(monkeypatch, api, personal, expected):
    monkeypatch.setattr(writer, "_stages", lambda raw: {})
    assert writer._merge_personal(api, {"date": D1, **personal})["s"] == expected


# ── Import of a mirror container ──────────────────────────────────────────────

def test_a_missing_file_does_not_stop_the_other_personal_files(monkeypatch):
    seen = []
    monkeypatch.setattr(pw, "import_day_file", lambda which, day, data: seen.append(day) or pw.WRITTEN)
    files = [("a", "raw", D1), ("b", "raw", D2)]
    written, skipped, errors, written_raw = mirror._import_personal_from_bytes({"b": b"x"}, files, None)
    assert (written, skipped, errors, written_raw, seen) == (1, 0, 1, [D2], [D2])


def test_only_written_raw_days_are_handed_to_the_finish_step(monkeypatch):
    monkeypatch.setattr(pw, "import_day_file", lambda which, day, data: pw.WRITTEN)
    files = [("a", "source", D1), ("b", "raw", D2)]
    result = mirror._import_personal_from_bytes({"a": b"x", "b": b"y"}, files, None)
    assert result == (2, 0, 0, [D2])


def test_a_day_whose_api_raw_failed_gets_no_entry_and_no_mark(store, monkeypatch):
    seen = {}
    monkeypatch.setattr(fin, "day_files", lambda folder, prefix: {D1, D2})
    monkeypatch.setattr(fin, "apply_personal", lambda data, stored, own: seen.update(stored=stored, own=own)
                        or (False, {"summaries": 0, "entries": 0, "marked": 0, "failed_days": 0}))
    files = [("a", "raw", D1), ("b", "raw", D2)]
    mirror._finish_personal({"days": []}, files, [D1, D2], [{"date": D1}, {"date": D3}], [], True)
    assert seen == {"stored": [D2], "own": [D2]}


def test_only_the_personal_store_is_classified_as_personal():
    counter = container._PERSONAL_COUNTER_FILE
    assert container._classify_file(("garmin_data", "personal", counter)) == "personal"
    for first, second in (("a_data", "personal"), ("z_data", "personal"), ("garmin_data", "a_folder"),
                          ("garmin_data", "z_folder")):
        raw_day = (first, second, "raw", f"garmin_personal_{D1}.json")
        assert container._classify_file(raw_day) not in ("personal", "personal_source")


# ── Backup of the Personal store ──────────────────────────────────────────────

def test_an_older_counter_copy_that_sorts_after_the_file_is_still_replaced(store):
    cfg.PERSONAL_DIR.mkdir(parents=True)
    cfg.PERSONAL_BACKUP_DIR.mkdir(parents=True)
    src = cfg.PERSONAL_DIR / cfg.PERSONAL_EMPTY_FILE_NAME
    dst = cfg.PERSONAL_BACKUP_DIR / cfg.PERSONAL_EMPTY_FILE_NAME
    src.write_bytes(b'{"schema_version": 1}')
    dst.write_bytes(b'{"schema_version": 9}')
    assert backup.backup_counter()["copied"] == 1
    assert dst.read_bytes() == src.read_bytes()


def test_a_store_that_cannot_be_looked_at_is_not_ok(monkeypatch):
    def _boom():
        raise OSError("x")
    monkeypatch.setattr(backup, "day_kinds", _boom)
    result = backup.backup_all()
    assert (result["ok"], result["stopped"]) == (False, False)


# ── Body Battery repair ───────────────────────────────────────────────────────

def test_an_unusable_day_does_not_end_the_search(store, monkeypatch):
    cfg.RAW_DIR.mkdir(parents=True)
    cfg.SUMMARY_DIR.mkdir(parents=True)
    names = ["2026-00-99", D2, D3]                      # the first is no date
    for day in names:
        (cfg.RAW_DIR / f"{bb._RAW_PREFIX}{day}.json").write_text(json.dumps({"date": day}), encoding="utf-8")
        (cfg.SUMMARY_DIR / f"{bb._SUMMARY_PREFIX}{day}.json").write_text("{}", encoding="utf-8")
    (cfg.RAW_DIR / f"{bb._RAW_PREFIX}{D1}.json").write_text("{}", encoding="utf-8")     # no summary: left out

    def _summarize(raw):
        if raw["date"] == D2:
            raise ValueError("x")
        return {}

    monkeypatch.setattr(bb, "_holds_none", lambda s: True)
    monkeypatch.setattr(bb, "_holds_any", lambda s: True)
    monkeypatch.setattr(bb.normalizer, "summarize", _summarize)
    assert bb.find_candidates() == {"repairable": [D3], "unusable": [D2]}


@pytest.mark.parametrize("present", ["raw", "summary"])
def test_a_day_with_one_of_its_two_files_missing_counts_as_failed(store, monkeypatch, present):
    cfg.RAW_DIR.mkdir(parents=True)
    cfg.SUMMARY_DIR.mkdir(parents=True)
    path = {"raw": cfg.RAW_DIR / f"{bb._RAW_PREFIX}{D1}.json",
            "summary": cfg.SUMMARY_DIR / f"{bb._SUMMARY_PREFIX}{D1}.json"}[present]
    path.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(bb, "find_candidates", lambda **kw: {"repairable": [D1], "unusable": []})
    monkeypatch.setattr(bb, "_resolved_summary", lambda raw, day: {})
    monkeypatch.setattr(bb, "_verdict", lambda stored, new: "would_repair")
    result = bb.repair_body_battery(dry_run=True)
    assert (result["ok"], result["failed"]) == (0, 1)


# ── Finish step ───────────────────────────────────────────────────────────────

def test_a_day_that_failed_is_not_caught_up(monkeypatch):
    caught = []
    monkeypatch.setattr(fin, "day_files", lambda folder, prefix: set())
    monkeypatch.setattr(fin.writer, "rebuild_summary", lambda day: False)
    monkeypatch.setattr(fin.quality, "record_personal_entries", lambda data, items: {"created": 0, "existing": 0})
    monkeypatch.setattr(fin.quality, "record_personal_days", lambda data, days: {"marked": 0, "no_entry": 0})
    monkeypatch.setattr(fin.quality, "catch_up_personal_days", lambda data, days: caught.append(set(days)) or 0)
    fin.apply_personal({"days": []}, [D1], [])
    assert caught == [set()]


# ── Personal Force-Refetch ────────────────────────────────────────────────────

def test_a_day_twice_in_the_preview_does_not_end_it():
    result = force.preview(None, ["no day", "no day", "none either"])
    assert [e["date"] for e in result["results"]] == ["no day", "none either"]


@pytest.mark.parametrize("personal, summary, with_summary, complete", [
    (True, True, True, True),
    (True, None, False, True),
    (True, False, True, False),
    (True, "raise", True, False),
    (False, True, True, False),
    (False, None, False, False),
    ("raise", None, False, False),
])
def test_an_incomplete_way_back_is_said(monkeypatch, records, personal, summary, with_summary, complete):
    def _answer(value):
        def _restore(day):
            if value == "raise":
                raise OSError("x")
            return {"restored": value}
        return _restore

    monkeypatch.setattr(force.ffr, "restore_personal", _answer(personal))
    monkeypatch.setattr(force.ffr, "restore_summary", _answer(summary))
    force._restore(D1, with_summary)
    assert any("way back is not complete" in r.getMessage() for r in records) is (not complete)


def test_every_result_of_a_commit_of_several_days_belongs_to_its_day(monkeypatch):
    class _Lock:
        def release(self):
            pass

    days = [D1, D2, D3, D4]
    results = [{"date": d, "error": None, "writable": True, "_responses": {}, "_raw": {"date": d}} for d in days]
    monkeypatch.setattr(force.plock, "try_lock", lambda path: _Lock())
    monkeypatch.setattr(force.writer, "lock_path", lambda: None)
    monkeypatch.setattr(force, "_log_usable_now", lambda: (True, None))
    monkeypatch.setattr(force, "_commit_day", lambda day, entry: (force._out(day, "committed"), True))
    monkeypatch.setattr(force, "finish_days", lambda done: {"days": done})
    out = force.commit(results, days[1:])
    assert [(e["date"], e["outcome"]) for e in out["results"]] == [
        (D1, "rejected"), (D2, "committed"), (D3, "committed"), (D4, "committed")]


# ── Safety copies of the Force-Refetch ────────────────────────────────────────

@pytest.mark.parametrize("change", [lambda data: data + b" ", lambda data: data[:-1]], ids=["longer", "shorter"])
@pytest.mark.parametrize("which", ["personal", "summary"])
def test_a_safety_copy_that_differs_counts_as_failed(store, monkeypatch, which, change):
    assert _write_day(D1, [1]) == pw.WRITTEN
    cfg.SUMMARY_DIR.mkdir(parents=True)
    ffr._summary_path(D1).write_bytes(b'{"date": "x"}')
    read = ffr._read_exact

    def _read(path):
        data = read(path)
        return change(data) if "force_refetch" in str(path) and data is not None else data

    monkeypatch.setattr(ffr, "_read_exact", _read)
    if which == "personal":
        result = ffr.snapshot_personal(D1)
        assert (result["raw"], result["source"], result["snapshotted"]) == ("failed", "failed", False)
    else:
        result = ffr.snapshot_summary(D1)
        assert (result["summary"], result["snapshotted"]) == ("failed", False)


def test_the_way_back_restores_both_files_of_a_day(store):
    assert _write_day(D1, [1, 2]) == pw.WRITTEN
    assert ffr.snapshot_personal(D1)["snapshotted"] is True
    assert pw.force_write_day(D1, {"hr": {"values": [9]}}, {"date": D1, "user_summary": {"v": [9]}}, AT) == pw.WRITTEN
    result = ffr.restore_personal(D1)
    assert result == {"restored": True, "source": "written", "raw": "written"}
    assert pw.load_day(D1)[1]["raw"]["user_summary"]["v"] == [1, 2]
