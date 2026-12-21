#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_personal_finish.py — garmin_personal_finish (what the Personal run leaves to be done, v1.7.9.4, block P3c-2b)

Run from the project folder:
    python tests/test_personal_finish.py

day_files() lists the days of a folder from the file names, log_is_usable() says whether the quality log may be
extended, apply_personal() makes summary, entry and mark of the Personal days on a log the caller holds. No network, no
key. Everything runs in an isolated temp folder (log, raw, summary, personal) with synthetic days relative to today; the
values are chosen so that a mutant that swaps or drops a rule cannot pass by chance. Shared setup: gla_testenv.py.
"""

import contextlib
import json
import logging
import sys
import zipfile
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from gla_testenv import cfg, _isolated_log_env, _cfg_values, _put_log  # sets up the environment; must precede garmin_* imports
from support import check, section, summary

import garmin_personal_finish as fin  # noqa: E402
import garmin_personal_writer as pw  # noqa: E402
import garmin_quality as quality  # noqa: E402
import garmin_writer as gwriter  # noqa: E402

TODAY = date.today()
TODAY_S = TODAY.isoformat()
SENTINEL = 7777771            # a value of a day: it must never reach a log line


def D(age):
    """The ISO day `age` days before today."""
    return (TODAY - timedelta(days=age)).isoformat()


def HIGH(day, steps=4321):
    """A raw day with heart-rate values (label "high")."""
    return {"date": day, "heart_rates": {"heartRateValues": [[1000, 60], [1001, 61]], "restingHeartRate": 50},
            "user_summary": {"totalSteps": steps}}


def STD(day):
    """A raw day with the step count only (label "standard")."""
    return {"date": day, "user_summary": {"totalSteps": SENTINEL}}


def SLEEP(day):
    """A raw day with sleep only (label "failed": it has a value, but none the label counts)."""
    return {"date": day, "sleep": {"dailySleepDTO": {"sleepTimeSeconds": 27000}}}


class _Cap(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


def _capture(fn):
    """(result, joined log text of every logger) of fn(). Logging is off in the suite; on for the call only."""
    cap = _Cap()
    root = logging.getLogger()
    old_level, disabled = root.level, logging.root.manager.disable
    logging.disable(logging.NOTSET)
    root.setLevel(logging.DEBUG)
    root.addHandler(cap)
    try:
        result = fn()
    finally:
        root.removeHandler(cap)
        root.setLevel(old_level)
        logging.disable(disabled)
    return result, "\n".join(cap.lines)


@contextlib.contextmanager
def _env(name):
    """An isolated archive: log, raw, summary and the Personal silo in a fresh folder."""
    with _isolated_log_env(name) as base:
        with _cfg_values(PERSONAL_DIR=base / "personal", PERSONAL_RAW_DIR=base / "personal" / "raw",
                         PERSONAL_SOURCE_DIR=base / "personal" / "source", SUMMARY_DIR=base / "summary"):
            yield base


def _store(day, raw=None):
    """A day in the Personal silo (through its owner)."""
    return pw.write_day(day, {"x": [1, 2, 3]}, raw if raw is not None else HIGH(day), fetched_at="2026-12-04T08:00:00")


def _put_raw(day, steps=11):
    """A raw file of the API in raw/ (by hand: only its presence and a readable content matter here)."""
    cfg.RAW_DIR.mkdir(parents=True, exist_ok=True)
    (cfg.RAW_DIR / f"garmin_raw_{day}.json").write_text(json.dumps(HIGH(day, steps)), encoding="utf-8")


def _put_summary(day, text="API-SUMMARY-DO-NOT-TOUCH"):
    cfg.SUMMARY_DIR.mkdir(parents=True, exist_ok=True)
    (cfg.SUMMARY_DIR / f"garmin_{day}.json").write_text(text, encoding="utf-8")


def _summary_path(day):
    return cfg.SUMMARY_DIR / f"garmin_{day}.json"


def _entry(day, quality_label="high", source="api", write=True, **extra):
    e = {"date": day, "quality": quality_label, "reason": "x", "write": write, "source": source, "recheck": False, "attempts": 0,
         "last_checked": "2020-01-01", "last_attempt": None, "device_id": None, "device_name": "", "fields": {"steps": "high"}}
    e.update(extra)
    return e


def _qlog(*entries):
    return {"first_day": "2019-01-01", "devices": [], "days": list(entries)}


def _by_day(qdata):
    return {e["date"]: e for e in qdata["days"]}


def _strip(entry):
    """An entry without the mark and last_checked (what the catch-up of the marks may change)."""
    return {k: v for k, v in entry.items() if k not in ("personal", "last_checked")}


def _tree(folder):
    """{relative path: bytes} of every file below folder (empty if there is none)."""
    folder = Path(folder)
    if not folder.exists():
        return {}
    return {str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


# ══════════════════════════════════════════════════════════════════════════════
section("A. day_files — the days of a folder from the file names")
# ══════════════════════════════════════════════════════════════════════════════

with _env("finish_a"):
    cfg.RAW_DIR.mkdir(parents=True)
    names = ["garmin_raw_2026-01-01.json", "garmin_raw_2026-12-31.json", "garmin_raw_2026-1-1.json", "garmin_raw_2026-02-30.json",
             "garmin_raw_20260101.json", "garmin_raw_٢٠٢٦-01-01.json", "garmin_raw_2026-01-01.tmp",
             "garmin_raw_2026-01-01.json.bak", "garmin_raw_.json", "garmin_other_2026-01-05.json", "garmin_raw_2026-01-02 .json",
             "garmin_xyz_2026-01-07.json", "garmin_raw_2026-01-08.bak1",
             "garmin_raw_2026-01-09_json", "garmin_raw-2026-01-10.json"]
    for n in names:
        (cfg.RAW_DIR / n).write_text("{}", encoding="utf-8")
    got = fin.day_files(cfg.RAW_DIR, cfg.RAW_FILE_PREFIX)
    check("day_files: a set of exactly the files garmin_raw_<ISO day>.json (no short form, no other digits, no impossible day, no other suffix or prefix)",
          isinstance(got, set) and got == {"2026-01-01", "2026-12-31"})
    cfg.SUMMARY_DIR.mkdir(parents=True)
    for n in ("garmin_2026-03-01.json", "garmin_2026-03-02.json", "garmin_raw_2026-03-03.json", "garmin_2026-3-4.json"):
        (cfg.SUMMARY_DIR / n).write_text("{}", encoding="utf-8")
    check("day_files: the prefix decides (summary/ names carry garmin_ only; a raw name there is not a summary day)",
          fin.day_files(cfg.SUMMARY_DIR, cfg.SUMMARY_FILE_PREFIX) == {"2026-03-01", "2026-03-02"})
    check("day_files: a folder that does not exist has no day", fin.day_files(cfg.RAW_DIR / "nope", cfg.RAW_FILE_PREFIX) == set())
    check("day_files: an empty folder has no day", fin.day_files(cfg.LOG_DIR, cfg.RAW_FILE_PREFIX) == set())

    def _raises(fn):
        try:
            fn()
        except OSError:
            return True
        return False

    a_file = cfg.LOG_DIR / "a_file"
    a_file.write_text("x", encoding="utf-8")
    check("day_files: a path that is a file, not a folder, raises its OSError (Path.glob would say 'no day')",
          _raises(lambda: fin.day_files(a_file, cfg.RAW_FILE_PREFIX)))
    with patch.object(fin.os, "listdir", side_effect=PermissionError("denied")):
        check("day_files: a folder that cannot be listed for lack of permission raises its OSError", _raises(lambda: fin.day_files(cfg.RAW_DIR, cfg.RAW_FILE_PREFIX)))
    with patch.object(fin.os, "listdir", side_effect=OSError("I/O")):
        check("day_files: any other OSError of the listing is raised too", _raises(lambda: fin.day_files(cfg.RAW_DIR, cfg.RAW_FILE_PREFIX)))

# ══════════════════════════════════════════════════════════════════════════════
section("B. log_is_usable — may the log be extended and saved")
# ══════════════════════════════════════════════════════════════════════════════

check("log_is_usable: a new archive (the file did not exist) is usable, empty log or not",
      fin.log_is_usable({"days": []}, False) is True and fin.log_is_usable({"first_day": None, "devices": [], "days": []}, False) is True)
check("log_is_usable: an existing file with a day is usable", fin.log_is_usable({"days": [_entry("2019-01-01")]}, True) is True)
check("log_is_usable: an existing file with no day but a first_day is usable (a real, empty log)",
      fin.log_is_usable({"first_day": "2019-01-01", "days": []}, True) is True)
check("log_is_usable: an existing file that reads as empty (no day, no first_day) is NOT usable: it may be a damaged one",
      fin.log_is_usable({"first_day": None, "devices": [], "days": []}, True) is False and fin.log_is_usable({"days": []}, True) is False)
check("log_is_usable: 'log unreadable' among the integrity warnings closes the log, whatever else it holds",
      fin.log_is_usable({"days": [_entry("2019-01-01")], "integrity_warnings": ["log unreadable"]}, True) is False
      and fin.log_is_usable({"days": [], "integrity_warnings": ["log unreadable"]}, False) is False)
check("log_is_usable: 'log unreadable' closes the log at any position of the warning list, not only as the first entry",
      fin.log_is_usable({"days": [_entry("2019-01-01")], "integrity_warnings": ["log mismatch 2019", "log unreadable"]}, True) is False)
check("log_is_usable: other integrity warnings (a mismatch of a year), none and an empty list do not close it",
      fin.log_is_usable({"days": [_entry("2019-01-01")], "integrity_warnings": ["log mismatch 2019"]}, True) is True
      and fin.log_is_usable({"days": [_entry("2019-01-01")], "integrity_warnings": None}, True) is True
      and fin.log_is_usable({"days": [_entry("2019-01-01")], "integrity_warnings": []}, True) is True)
check("log_is_usable: integrity warnings that are no list (text, tuple, set, number, dict) close the log: the loader hands over a list, anything else is not trusted",
      not any(fin.log_is_usable({"days": [_entry("2019-01-01")], "integrity_warnings": w}, True)
              for w in ("log unreadable", ("log unreadable",), {"log unreadable"}, 5, {"log unreadable": 1}, "")))
check("log_is_usable: 'days' that is missing or no list, and a log that is no dict, are not usable",
      not any(fin.log_is_usable(q, ex) for q in ({}, {"days": None}, {"days": {"a": 1}}, {"days": "x"}, {"days": 5}, None, [], "x")
              for ex in (True, False)))
check("log_is_usable: 'existed' is read as a truth value", fin.log_is_usable({"days": []}, 0) is True and fin.log_is_usable({"days": []}, 1) is False)

# the same rule on what the real loader hands over
with _env("finish_b"):
    q = quality._load_quality_log()
    check("log_is_usable (loader): no log file -> usable", fin.log_is_usable(q, cfg.QUALITY_LOG_FILE.exists()) is True)
    _put_log(_qlog(_entry("2019-01-01")))
    q = quality._load_quality_log()
    check("log_is_usable (loader): a readable log with a day -> usable", fin.log_is_usable(q, True) is True)
    cfg.QUALITY_LOG_FILE.write_text("{ this is not json", encoding="utf-8")
    q = quality._load_quality_log()
    check("log_is_usable (loader): a damaged file and no backup -> the loader hands over a fresh log with 'log unreadable' -> NOT usable",
          "log unreadable" in q.get("integrity_warnings", []) and q["days"] == [] and fin.log_is_usable(q, True) is False)
    _put_log({"first_day": "2019-01-01", "devices": [], "days": {"a": 1}})
    q = quality._load_quality_log()
    check("log_is_usable (loader): 'days' that is no list -> the loader hands over an empty log -> NOT usable",
          q["days"] == [] and q["first_day"] is None and fin.log_is_usable(q, True) is False)
    _put_log({"first_day": None, "devices": [], "days": []})
    check("log_is_usable (loader): a file that holds an empty log reads as empty -> NOT usable",
          fin.log_is_usable(quality._load_quality_log(), True) is False)
    cfg.LOG_BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(cfg.LOG_BACKUP_DIR / "quality_log_2026-11.zip", "w") as zf:
        zf.writestr("quality_log.json", json.dumps(_qlog(_entry("2018-05-05"))))
    cfg.QUALITY_LOG_FILE.write_text("{ damaged again", encoding="utf-8")
    q = quality._load_quality_log()
    check("log_is_usable (loader): a log restored from a backup says 'log unreadable' and has days -> still NOT usable (the real file is damaged)",
          [e["date"] for e in q["days"]] == ["2018-05-05"] and "log unreadable" in q.get("integrity_warnings", []) and fin.log_is_usable(q, True) is False)

# ══════════════════════════════════════════════════════════════════════════════
section("C. apply_personal — a pure Personal day gets summary, entry and mark")
# ══════════════════════════════════════════════════════════════════════════════

with _env("finish_c1"):
    d1, d2 = D(5), D(6)
    _store(d1, HIGH(d1))
    _store(d2, STD(d2))
    q = _qlog(_entry("2019-01-01"))
    before_other = json.loads(json.dumps(q["days"][0]))
    with patch.object(sys.modules["quality._io"], "_save_quality_log") as sv:
        (changed, counts), text = _capture(lambda: fin.apply_personal(q, [d1, d2], pw.list_days()))
    e = _by_day(q)
    check("apply_personal: changed True, counts summaries 2, entries 2, marked 2, nothing failed or skipped",
          changed is True and counts == {"summaries": 2, "entries": 2, "existing": 0, "marked": 2, "caught_up": 0, "no_entry": 0, "failed_days": 0, "skipped": 0})
    check("apply_personal: both summary/ files exist now", _summary_path(d1).exists() and _summary_path(d2).exists())
    check("apply_personal: the entry of a pure Personal day: source personal, write False, label from the Personal day, recheck False, no device",
          e[d1]["source"] == "personal" and e[d1]["write"] is False and e[d1]["quality"] == "high" and e[d1]["recheck"] is False
          and e[d1]["device_id"] is None and e[d1]["attempts"] == 0 and e[d1]["reason"] == "Quality: high — Personal API"
          and e[d2]["quality"] == "standard" and e[d2]["recheck"] is False)
    check("apply_personal: the fields of the entry are the field labels of the Personal day (heart_rates high / steps medium)",
          e[d1]["fields"]["heart_rates"] == "high" and e[d1]["fields"]["steps"] == "medium" and e[d2]["fields"]["heart_rates"] == "failed")
    check("apply_personal: no validator keys on the entry", not any(k in e[d1] for k in ("validator_result", "validator_issues", "validator_schema_version")))
    check("apply_personal: both days carry the mark of the Personal store and last_checked today",
          e[d1]["personal"] == {"fetched": TODAY_S} and e[d2]["personal"] == {"fetched": TODAY_S} and e[d1]["last_checked"] == TODAY_S)
    check("apply_personal: the entry that was there stays as it is", e["2019-01-01"] == before_other)
    check("apply_personal: it never saves the log (the caller saves once)", sv.call_count == 0 and not cfg.QUALITY_LOG_FILE.exists())
    check("apply_personal: no value of a day reaches a log line", str(SENTINEL) not in text)

    # a second call changes nothing but the marks (the stored days are marked again), makes no second entry and no second summary
    s1 = _summary_path(d1).read_bytes()
    n_before = len(q["days"])
    changed2, counts2 = fin.apply_personal(q, [d1, d2], pw.list_days())
    check("apply_personal: a second call with the same days makes no summary and no entry (idempotent), only marks again",
          counts2 == {"summaries": 0, "entries": 0, "existing": 0, "marked": 2, "caught_up": 0, "no_entry": 0, "failed_days": 0, "skipped": 0}
          and len(q["days"]) == n_before and _summary_path(d1).read_bytes() == s1)
    changed3, counts3 = fin.apply_personal(q, [], pw.list_days())
    check("apply_personal: with nothing stored, own days that are complete (summary and entry) are not touched at all",
          changed3 is False and counts3 == {"summaries": 0, "entries": 0, "existing": 0, "marked": 0, "caught_up": 0, "no_entry": 0, "failed_days": 0, "skipped": 0})

# ══════════════════════════════════════════════════════════════════════════════
section("D. apply_personal — what already exists stays")
# ══════════════════════════════════════════════════════════════════════════════

# a day that has a raw file of the API, a summary and an entry: only the mark is new
with _env("finish_d1"):
    d = D(8)
    _store(d)
    _put_raw(d)
    _put_summary(d)
    q = _qlog(_entry(d, "high", "api", True, last_checked="2020-02-02"))
    orig = json.loads(json.dumps(q["days"][0]))
    changed, counts = fin.apply_personal(q, [d], [d])
    mine = q["days"][0]
    check("apply_personal: a day with raw file, summary and entry: no summary made, no entry made, the mark is set -> changed",
          changed is True and counts["summaries"] == 0 and counts["entries"] == 0 and counts["marked"] == 1 and counts["failed_days"] == 0
          and len(q["days"]) == 1)
    check("apply_personal: that summary stays byte-equal (existing summaries are not made again)",
          _summary_path(d).read_text(encoding="utf-8") == "API-SUMMARY-DO-NOT-TOUCH")
    check("apply_personal: that entry changes only by the mark and last_checked (source api, write True, label stay)",
          {k: v for k, v in mine.items() if k not in ("personal", "last_checked")} == {k: v for k, v in orig.items() if k != "last_checked"}
          and mine["personal"] == {"fetched": TODAY_S})

# a day with a raw file and no summary and no entry: the summary is made, NO entry (the raw file belongs to the API)
with _env("finish_d2"):
    d = D(9)
    _store(d)
    _put_raw(d)
    q = _qlog()
    changed, counts = fin.apply_personal(q, [d], [d])
    check("apply_personal: a day with a raw file and no summary: the summary is made (from raw and Personal day)", _summary_path(d).exists() and counts["summaries"] == 1)
    check("apply_personal: ... but it gets no entry here (the entry of a day with a raw file belongs to the API), no mark possible",
          q["days"] == [] and counts["entries"] == 0 and counts["no_entry"] == 1 and counts["marked"] == 0 and changed is False)

# E9: an existing summary of a day without raw file is never replaced; the entry is still made
with _env("finish_d3"):
    d = D(10)
    _store(d)
    _put_summary(d, "LAST-COPY-DO-NOT-TOUCH")
    q = _qlog()
    changed, counts = fin.apply_personal(q, [d], [d])
    check("apply_personal: an existing summary of a day without raw file stays byte-equal (it may be the last copy of values)",
          _summary_path(d).read_text(encoding="utf-8") == "LAST-COPY-DO-NOT-TOUCH" and counts["summaries"] == 0)
    check("apply_personal: ... and the entry and the mark are made all the same",
          counts["entries"] == 1 and counts["marked"] == 1 and _by_day(q)[d]["source"] == "personal" and changed is True)

# an existing entry (of any source) is never changed, never relabelled; the summary is made when it is missing
with _env("finish_d4"):
    d = D(11)
    _store(d, STD(d))
    q = _qlog(_entry(d, "failed", "bulk", False, attempts=3, recheck=True))
    orig = json.loads(json.dumps(q["days"][0]))
    changed, counts = fin.apply_personal(q, [], [d])
    check("apply_personal: an own day with an entry and no summary: the summary is made, the entry is not relabelled or changed but for the mark of the catch-up (it was not stored in this run)",
          counts["summaries"] == 1 and counts["entries"] == 0 and counts["caught_up"] == 1 and counts["marked"] == 0
          and _strip(q["days"][0]) == _strip(orig) and q["days"][0]["personal"] == {"fetched": TODAY_S}
          and changed is True and _summary_path(d).exists())
    changed, counts = fin.apply_personal(q, [d], [d])
    mine = q["days"][0]
    check("apply_personal: stored this run, with an entry of the bulk source (failed): label and source stay, only the mark is new",
          mine["quality"] == "failed" and mine["source"] == "bulk" and mine["write"] is False and mine["attempts"] == 3 and mine["recheck"] is True
          and mine["personal"] == {"fetched": TODAY_S} and counts["entries"] == 0)

# the catch-up of days stored in an earlier run
with _env("finish_d5"):
    complete, no_entry, no_summary, nothing = D(20), D(21), D(22), D(23)
    for x in (complete, no_entry, no_summary, nothing):
        _store(x)
    _put_summary(complete)
    _put_summary(no_entry)
    q = _qlog(_entry(complete, "high", "personal", False), _entry(no_summary, "high", "personal", False))
    orig_complete = json.loads(json.dumps(q["days"][0]))
    orig_no_summary = json.loads(json.dumps(q["days"][1]))
    changed, counts = fin.apply_personal(q, [], pw.list_days())
    e = _by_day(q)
    check("apply_personal: own days from an earlier run: a day without summary gets it, a day without entry gets it",
          _summary_path(no_summary).exists() and _summary_path(nothing).exists() and no_entry in e and nothing in e
          and counts["summaries"] == 2 and counts["entries"] == 2 and counts["failed_days"] == 0)
    check("apply_personal: ... the complete day and the day that only lacked its summary stay as they are (but for the mark of the catch-up)",
          _strip(e[complete]) == _strip(orig_complete) and _strip(e[no_summary]) == _strip(orig_no_summary)
          and _summary_path(complete).read_text(encoding="utf-8") == "API-SUMMARY-DO-NOT-TOUCH")
    check("apply_personal: ... the days that just got an entry are marked (new entry), the other two are made good by the catch-up (a mark of an earlier run that is missing); changed",
          e[no_entry]["personal"] == {"fetched": TODAY_S} and e[nothing]["personal"] == {"fetched": TODAY_S}
          and e[complete]["personal"] == {"fetched": TODAY_S} and e[no_summary]["personal"] == {"fetched": TODAY_S}
          and counts["marked"] == 2 and counts["caught_up"] == 2 and changed is True)

# the catch-up of the marks (P4d-1): a day of the store that has an entry and no mark is marked; a day that carries the mark is left alone
with _env("finish_d5b"):
    unmarked, marked_old, raw_only = D(30), D(31), D(33)
    for x in (unmarked, marked_old, raw_only):
        _store(x)
        _put_summary(x)
    _put_raw(raw_only)
    q = _qlog(_entry(unmarked), _entry(marked_old, personal={"fetched": "2020-02-02", "note": "x"}, last_checked="2020-02-02"))
    orig_unmarked = json.loads(json.dumps(q["days"][0]))
    orig_marked = json.loads(json.dumps(q["days"][1]))
    with patch.object(sys.modules["quality._io"], "_save_quality_log") as sv:
        changed, counts = fin.apply_personal(q, [], [unmarked, marked_old, raw_only])
    e = _by_day(q)
    check("apply_personal: catch-up: only the day without a mark is marked: caught_up 1, marked 0, nothing made, nothing failed, changed",
          counts == {"summaries": 0, "entries": 0, "existing": 0, "marked": 0, "caught_up": 1, "no_entry": 0, "failed_days": 0, "skipped": 0}
          and changed is True)
    check("apply_personal: catch-up: the mark is {'fetched': today} and last_checked is today, nothing else of the entry changes",
          e[unmarked]["personal"] == {"fetched": TODAY_S} and e[unmarked]["last_checked"] == TODAY_S and _strip(e[unmarked]) == _strip(orig_unmarked))
    check("apply_personal: catch-up: a day that carries the mark keeps it, its other keys and its last_checked (the cache is not made to read it again)",
          e[marked_old] == orig_marked)
    check("apply_personal: catch-up: a day of the store without an entry (it has a raw file of the API) gets no entry and no mark",
          raw_only not in e and len(q["days"]) == 2)
    check("apply_personal: catch-up: it never saves the log (the caller saves once)", sv.call_count == 0)
    snapshot = json.loads(json.dumps(q))
    changed2, counts2 = fin.apply_personal(q, [], [unmarked, marked_old, raw_only])
    check("apply_personal: catch-up: a second call marks nothing and changes nothing (idempotent), the log is not flagged as changed",
          changed2 is False and counts2["caught_up"] == 0 and q == snapshot)

# a failed day gets no mark from the catch-up, not even a late one
with _env("finish_d5c"):
    d = D(34)
    _store(d)
    q = _qlog(_entry(d))
    with patch.object(gwriter, "rebuild_summary", return_value=False):
        changed, counts = fin.apply_personal(q, [], [d])
    check("apply_personal: catch-up: a failed day (its summary cannot be made) has an entry but gets no mark, caught_up 0, not changed",
          counts["failed_days"] == 1 and counts["caught_up"] == 0 and counts["marked"] == 0 and "personal" not in q["days"][0] and changed is False)

# known limit (pinned): the catch-up marks by the file name; an unreadable Personal file of a day with an entry is marked as well
with _env("finish_d5d"):
    d = D(35)
    _store(d)
    _put_summary(d)
    (cfg.PERSONAL_RAW_DIR / f"garmin_personal_{d}.json").write_text("{ damaged", encoding="utf-8")
    q = _qlog(_entry(d))
    changed, counts = fin.apply_personal(q, [], [d])
    check("apply_personal: catch-up, known limit: a day with an entry whose Personal file is unreadable is marked all the same (the mark says 'the day is in the store'); no failed day",
          counts["caught_up"] == 1 and counts["failed_days"] == 0 and q["days"][0]["personal"] == {"fetched": TODAY_S} and changed is True)

# two entries of one day in the log, a day listed twice
with _env("finish_d6"):
    d = D(12)
    _store(d)
    q = _qlog()
    changed, counts = fin.apply_personal(q, [d, d, d], [d, d])
    check("apply_personal: a day listed several times is made once (one summary, one entry, one mark)",
          counts["summaries"] == 1 and counts["entries"] == 1 and counts["marked"] == 1 and len(q["days"]) == 1)

# ══════════════════════════════════════════════════════════════════════════════
section("E. apply_personal — a day that cannot be completed")
# ══════════════════════════════════════════════════════════════════════════════

# a damaged Personal file: no summary can be made -> no entry, no mark; the good day beside it is made
with _env("finish_e1"):
    bad, good = D(30), D(31)
    _store(good)
    cfg.PERSONAL_RAW_DIR.mkdir(parents=True, exist_ok=True)
    (cfg.PERSONAL_RAW_DIR / f"garmin_personal_{bad}.json").write_text("{ not json", encoding="utf-8")
    q = _qlog()
    (changed, counts), text = _capture(lambda: fin.apply_personal(q, [bad, good], [bad, good]))
    e = _by_day(q)
    check("apply_personal: a damaged Personal file is a failed day: no summary, no entry, no mark; the other day is completed",
          counts["failed_days"] == 1 and bad not in e and not _summary_path(bad).exists() and good in e and e[good]["personal"] == {"fetched": TODAY_S}
          and counts["entries"] == 1 and counts["marked"] == 1 and changed is True)
    check("apply_personal: ... and it is pending again in the next run (still in own, still no summary and no entry)",
          fin.apply_personal(q, [], [bad, good])[1]["failed_days"] == 1 and bad not in _by_day(q))
    check("apply_personal: the warning names the day, not a value", bad in text and "{ not json" not in text)

# a day whose content gives no label: the summary is made, no entry, no mark
with _env("finish_e2"):
    d = D(32)
    _store(d, SLEEP(d))
    q = _qlog()
    (changed, counts), text = _capture(lambda: fin.apply_personal(q, [d], [d]))
    check("apply_personal: a Personal day that gives no label (sleep only) has its summary but no entry and no mark: a failed day",
          _summary_path(d).exists() and counts["summaries"] == 1 and counts["entries"] == 0 and counts["failed_days"] == 1
          and q["days"] == [] and changed is False)
    check("apply_personal: ... the warning says so without the values", "no usable label" in text and "27000" not in text)

# a Personal day of a newer schema, a bool schema, a wrong date, a raw that is no dict: not usable for the entry (the summary exists already)
with _env("finish_e3"):
    cases = {}
    for i, (name, mutate) in enumerate((("newer", lambda doc: doc.update(schema_version=pw.PERSONAL_SCHEMA_VERSION + 1)),
                                        ("bool", lambda doc: doc.update(schema_version=True)),
                                        ("zero", lambda doc: doc.update(schema_version=0)),
                                        ("text", lambda doc: doc.update(schema_version="1")),
                                        ("no_version", lambda doc: doc.pop("schema_version")),
                                        ("other_day", lambda doc: doc["raw"].update(date="2001-01-01")),
                                        ("raw_list", lambda doc: doc.update(raw=[1, 2])),
                                        ("raw_missing", lambda doc: doc.pop("raw")))):
        day = D(40 + i)
        _store(day)
        path = cfg.PERSONAL_RAW_DIR / f"garmin_personal_{day}.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        mutate(doc)
        path.write_text(json.dumps(doc), encoding="utf-8")
        _put_summary(day)
        cases[name] = day
    q = _qlog()
    (changed, counts), text = _capture(lambda: fin.apply_personal(q, [], pw.list_days()))
    check("apply_personal: a Personal day of a newer schema, a bool, zero or text schema, no schema, another day's name, or a raw that is no dict: no entry, a failed day each (8)",
          q["days"] == [] and counts["failed_days"] == 8 and counts["entries"] == 0 and changed is False)
    check("apply_personal: the warning for a day that is not usable names the day and no value (not the content, not the other day's name, not the schema)",
          "not usable" in text and "4321" not in text and "2001-01-01" not in text and "heartRateValues" not in text)

# a Personal file that cannot be read: the summary of a stored day fails
with _env("finish_e4"):
    d = D(50)
    _store(d)
    q = _qlog()
    with patch.object(gwriter, "rebuild_summary", return_value=False):
        changed, counts = fin.apply_personal(q, [d], [d])
    check("apply_personal: rebuild_summary failing makes a failed day (no entry, no mark) and does not stop the run",
          counts["failed_days"] == 1 and counts["summaries"] == 0 and q["days"] == [] and changed is False)

# the entry function that makes no entry: the day is not completed and not marked
with _env("finish_e5"):
    d = D(51)
    _store(d)
    q = _qlog()
    with patch.object(quality, "record_personal_entries", return_value={"created": 0, "existing": 0, "skipped": 0}):
        changed, counts = fin.apply_personal(q, [d], [d])
    check("apply_personal: when no entry comes out of record_personal_entries the day is a failed day and is not marked",
          counts["failed_days"] == 1 and counts["marked"] == 0 and q["days"] == [] and changed is False)

# a damaged Personal file whose summary exists: no usable Personal day for the entry -> a failed day (no entry, no mark)
with _env("finish_e7"):
    d = D(54)
    _store(d)
    (cfg.PERSONAL_RAW_DIR / f"garmin_personal_{d}.json").write_text("{ not json", encoding="utf-8")
    _put_summary(d)
    q = _qlog()
    (changed, counts), text = _capture(lambda: fin.apply_personal(q, [d], [d]))
    check("apply_personal: a damaged Personal file with an existing summary is a failed day: no entry, no mark, the summary stays",
          counts["failed_days"] == 1 and counts["entries"] == 0 and q["days"] == [] and changed is False
          and _summary_path(d).read_text(encoding="utf-8") == "API-SUMMARY-DO-NOT-TOUCH")
    check("apply_personal: ... the warning says why (cannot be read) and names no value", "cannot be read" in text and d in text)

# the normaliser or the judgement raising for one day: that day fails, the next is made
with _env("finish_e8"):
    bad, good = D(55), D(56)
    _store(bad)
    _store(good)
    _put_summary(bad)
    _put_summary(good)
    q = _qlog()
    real = fin.normalizer.normalize

    def _boom(raw, source="api"):
        if raw.get("date") == bad:
            raise ValueError("SECRET-TEXT-4711")
        return real(raw, source=source)
    with patch.object(fin.normalizer, "normalize", side_effect=_boom):
        (changed, counts), text = _capture(lambda: fin.apply_personal(q, [bad, good], [bad, good]))
    check("apply_personal: an exception while judging one day is a failed day (no entry, no mark); the other day is made",
          counts["failed_days"] == 1 and set(_by_day(q)) == {good} and counts["entries"] == 1 and counts["marked"] == 1)
    check("apply_personal: ... the warning names the exception type, not its text", "ValueError" in text and "SECRET-TEXT-4711" not in text)
    other = []
    for exc in (TypeError, KeyError, AttributeError, RuntimeError):
        def _boom2(raw, source="api", exc=exc):
            if raw.get("date") == bad:
                raise exc("SECRET-TEXT-4711")
            return real(raw, source=source)
        q2 = _qlog()
        with patch.object(fin.normalizer, "normalize", side_effect=_boom2):
            counts2 = fin.apply_personal(q2, [bad, good], [bad, good])[1]
        other.append(counts2["failed_days"] == 1 and set(_by_day(q2)) == {good})
    check("apply_personal: a TypeError, KeyError, AttributeError or RuntimeError while judging is a failed day as well (any Exception)", all(other))

# a failed day is not marked, even when it has an entry of the API; a log change by the entries alone still counts as changed
with _env("finish_e9"):
    d = D(57)
    _store(d)
    q = _qlog(_entry(d, "high", "api", True))
    with patch.object(gwriter, "rebuild_summary", return_value=False):
        changed, counts = fin.apply_personal(q, [d], [d])
    check("apply_personal: a stored day whose summary fails is not marked, even when it has an entry of the API (that entry stays as it is)",
          counts["failed_days"] == 1 and counts["marked"] == 0 and "personal" not in q["days"][0] and q["days"][0]["last_checked"] == "2020-01-01"
          and changed is False)
with _env("finish_e10"):
    d = D(58)
    _store(d)
    q = _qlog()
    with patch.object(quality, "record_personal_days", return_value={"marked": 0, "no_entry": 0, "skipped": 0}):
        changed, counts = fin.apply_personal(q, [d], [d])
    check("apply_personal: an entry made counts as a change of the log even when no mark was set (the log has to be saved)",
          counts["entries"] == 1 and counts["marked"] == 0 and changed is True)

# the Personal day is normalised like a day of the API (the way garmin_personal_day judges it), on a copy
with _env("finish_e11"):
    d = D(59)
    _store(d)
    q = _qlog()
    real_norm = fin.normalizer.normalize
    seen = []

    def _spy(raw, source="api"):
        seen.append((source, raw))
        return real_norm(raw, source=source)
    with patch.object(fin.normalizer, "normalize", side_effect=_spy):
        fin.apply_personal(q, [d], [d])
    check("apply_personal: the Personal day is normalised once, as source 'api', and it is the day asked for",
          len(seen) == 1 and seen[0][0] == "api" and seen[0][1]["date"] == d)

# only the completed day is marked
with _env("finish_e6"):
    good, bad = D(52), D(53)
    _store(good)
    _store(bad, SLEEP(bad))
    q = _qlog()
    changed, counts = fin.apply_personal(q, [good, bad], [good, bad])
    check("apply_personal: of two stored days only the completed one is marked and has an entry",
          set(_by_day(q)) == {good} and q["days"][0]["personal"] == {"fetched": TODAY_S} and counts["failed_days"] == 1 and counts["marked"] == 1)

# a folder that cannot be listed is an error, never "no day": nothing is made, the summary that exists stays
import os as _os_real
with _env("finish_e12"):
    d = D(65)
    _store(d)
    _put_summary(d, "LAST-COPY-DO-NOT-TOUCH")
    real_listdir = _os_real.listdir
    results = []
    for blocked in ("summary", "raw"):
        folder = cfg.SUMMARY_DIR if blocked == "summary" else cfg.RAW_DIR
        folder.mkdir(parents=True, exist_ok=True)

        def _listdir(path, folder=folder):
            if _os_real.path.normcase(str(path)) == _os_real.path.normcase(str(folder)):
                raise PermissionError("denied")
            return real_listdir(path)
        q = _qlog()
        orig_q = json.loads(json.dumps(q))
        with patch.object(fin.os, "listdir", side_effect=_listdir):
            try:
                fin.apply_personal(q, [], [d])
                results.append(False)
            except OSError:
                results.append(q == orig_q and _summary_path(d).read_text(encoding="utf-8") == "LAST-COPY-DO-NOT-TOUCH")
    check("apply_personal: when summary/ or raw/ cannot be listed, the OSError leaves the function; the log is not touched and the summary that exists stays (E9)",
          results == [True, True])

    # the same with a real OS error: summary/ is a file
with _env("finish_e13"):
    d = D(66)
    _store(d)
    q = _qlog()
    blocker = cfg.LOG_DIR / "summary_is_a_file"
    blocker.write_text("x", encoding="utf-8")
    with _cfg_values(SUMMARY_DIR=blocker):
        try:
            fin.apply_personal(q, [], [d])
            raised = False
        except OSError:
            raised = True
    check("apply_personal: summary/ that is a file (a real listing error) raises an OSError and makes nothing", raised and q["days"] == [] and blocker.read_text(encoding="utf-8") == "x")

# ══════════════════════════════════════════════════════════════════════════════
section("F. apply_personal — input and the rest of the archive")
# ══════════════════════════════════════════════════════════════════════════════

with _env("finish_f1"):
    d = D(60)
    _store(d)
    q = _qlog()
    bad_items = ["2026-13-01", "20260101", None, 5, b"2026-01-01", date(2026, 1, 1), " 2026-01-01", "2026-1-1", ""]
    changed, counts = fin.apply_personal(q, bad_items + [d], bad_items + [d])
    check("apply_personal: items that are no ISO day text (a date object, a datetime-less number, bytes, a short form ...) are skipped and counted (9 + 9), the good day is made",
          counts["skipped"] == 18 and counts["entries"] == 1 and counts["failed_days"] == 0 and list(_by_day(q)) == [d])
    changed0, counts0 = fin.apply_personal(_qlog(), [], [])
    check("apply_personal: nothing stored and nothing in the silo: nothing happens", changed0 is False and counts0["summaries"] == 0 and counts0["entries"] == 0)
    check("apply_personal: a generator and a set are accepted as day lists", fin.apply_personal(_qlog(), (x for x in [d]), {d})[1]["entries"] == 1)

    raised = []
    for bad_log in ({}, {"days": None}, {"days": {"a": 1}}, {"days": "x"}, None, [], "x"):
        try:
            fin.apply_personal(bad_log, [d], [d])
        except TypeError:
            raised.append(True)
    check("apply_personal: a log whose 'days' is missing or no list, or that is no dict, raises TypeError (7)", len(raised) == 7)

# the finish step writes nothing but summary/: the Personal silo, raw/ and the log file stay byte-equal
with _env("finish_f2"):
    d1, d2 = D(61), D(62)
    _store(d1)
    _store(d2, SLEEP(d2))
    _put_raw(D(63))
    _put_log(_qlog(_entry("2019-01-01")))
    q = quality._load_quality_log()
    snap = (_tree(cfg.PERSONAL_DIR), _tree(cfg.RAW_DIR), _tree(cfg.LOG_DIR), _tree(cfg.BULK_DIR))
    fin.apply_personal(q, [d1, d2], pw.list_days())
    after = (_tree(cfg.PERSONAL_DIR), _tree(cfg.RAW_DIR), _tree(cfg.LOG_DIR), _tree(cfg.BULK_DIR))
    check("apply_personal: personal/, raw/, the log folder and the bulk store stay byte-equal (only summary/ is written, the log only in memory)", snap == after)
    check("apply_personal: summary/ holds exactly the summary of the two days", sorted(_tree(cfg.SUMMARY_DIR)) == sorted([f"garmin_{d1}.json", f"garmin_{d2}.json"]))

# the summary made for a pure Personal day is the one the resolver derives (the finish step adds no second way to a summary)
with _env("finish_f3"):
    d = D(64)
    _store(d, HIGH(d, 9876))
    q = _qlog()
    fin.apply_personal(q, [d], [d])
    made = _summary_path(d).read_bytes()
    _summary_path(d).unlink()
    check("apply_personal: its summary is the one garmin_writer.rebuild_summary makes (byte-equal)",
          gwriter.rebuild_summary(d) is True and _summary_path(d).read_bytes() == made)

# ══════════════════════════════════════════════════════════════════════════════
section("G. the test of the Personal day repeats garmin_writer._usable_personal (parity)")
# ══════════════════════════════════════════════════════════════════════════════

with _env("finish_g"):
    variants = {
        "ok": lambda doc: None,
        "newer": lambda doc: doc.update(schema_version=pw.PERSONAL_SCHEMA_VERSION + 1),
        "zero": lambda doc: doc.update(schema_version=0),
        "bool": lambda doc: doc.update(schema_version=True),
        "text": lambda doc: doc.update(schema_version="1"),
        "float": lambda doc: doc.update(schema_version=1.0),
        "none": lambda doc: doc.update(schema_version=None),
        "no_version": lambda doc: doc.pop("schema_version"),
        "other_day": lambda doc: doc["raw"].update(date="2001-01-01"),
        "no_date": lambda doc: doc["raw"].pop("date"),
        "raw_list": lambda doc: doc.update(raw=[1]),
        "raw_none": lambda doc: doc.update(raw=None),
        "raw_missing": lambda doc: doc.pop("raw"),
        "date_only": lambda doc: doc.update(raw={"date": doc["raw"]["date"]}),
        "empty_content": lambda doc: doc.update(raw={"date": doc["raw"]["date"], "sleep": {}, "heart_rates": None, "x": ""}),
    }
    agree, results = True, {}
    for i, (name, mutate) in enumerate(variants.items()):
        day = D(70 + i)
        _store(day)
        path = cfg.PERSONAL_RAW_DIR / f"garmin_personal_{day}.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        mutate(doc)
        path.write_text(json.dumps(doc), encoding="utf-8")
        writer_says = gwriter._usable_personal(day)[0] == "ok"
        finish_says = fin._entry_item(day) is not None
        results[name] = (writer_says, finish_says)
        agree = agree and writer_says == finish_says
    check("parity: for 15 Personal files (good, newer/zero/bool/text/float/None/no schema, other or no date, raw that is no dict or missing, date only, empty content) the writer and the finish step agree on 'usable'",
          agree and results["ok"] == (True, True) and results["newer"] == (False, False) and results["bool"] == (False, False))
    check("parity: the entry item of a good day carries the day, the label and a dict of fields",
          (lambda item: item["day"] == D(70) and item["label"] == "high" and isinstance(item["fields"], dict))(fin._entry_item(D(70))))
    check("parity: a Personal file that is missing or damaged gives no item", fin._entry_item("2001-01-01") is None)

summary()
