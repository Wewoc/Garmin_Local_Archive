#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_prop_personal_store.py — property tests of the Personal store and the finish step (v1.7.9.10)

Run from the project folder:
    python tests/test_prop_personal_store.py

Generated states on disk; the hand-picked cases stay in test_personal_writer.py and
test_personal_finish.py:
  S1  write_day / force_write_day: a smaller stand never replaces a fuller one, the same content writes nothing
  S2  import_day_file: a copy of another archive (bytes) — never lowers the store, junk changes nothing
  S3  the empty-answer counter and its import: the local counters win
  S4  the names inside a mirror container
  S5  apply_personal (finish): existing summaries and entries stay, a second run changes nothing,
      a day that cannot be completed gets no entry and no mark

Folders are created in the test temp folder; nothing outside it is touched.
"""

import contextlib
import itertools
import json
import shutil
from datetime import date, timedelta

from gla_testenv import cfg, _isolated_log_env, _cfg_values  # sets up the environment; must precede garmin_* imports
from support import check, section, summary
from prop_support import prop, given, st, JSON_VALUES

import garmin_personal_finish as fin
import garmin_personal_writer as pw

_DAY = "2026-03-04"
_AT = "2026-12-04T08:00:00"


@contextlib.contextmanager
def _env(name):
    """An isolated archive: log, raw, summary and the Personal silo in a fresh folder."""
    with _isolated_log_env(name) as base:
        with _cfg_values(PERSONAL_DIR=base / "personal", PERSONAL_RAW_DIR=base / "personal" / "raw",
                         PERSONAL_SOURCE_DIR=base / "personal" / "source", SUMMARY_DIR=base / "summary"):
            yield base


def _tree(folder):
    """{relative path: bytes} of every file below folder (empty if there is none)."""
    if not folder.exists():
        return {}
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


def _empty_store():
    shutil.rmtree(cfg.PERSONAL_DIR, ignore_errors=True)


def _write(values, force=False, at=_AT):
    """A day with these numbers, in the answers and in the raw day."""
    fn = pw.force_write_day if force else pw.write_day
    return fn(_DAY, {"hr": {"values": values}}, {"date": _DAY, "user_summary": {"v": values}}, at)


def _stored(which):
    state, doc = (pw.load_source if which == "source" else pw.load_day)(_DAY)
    if state != "ok":
        return None
    return doc["responses"]["hr"]["values"] if which == "source" else doc["raw"]["user_summary"]["v"]


def _doc(which, values, at=_AT, **head):
    """The bytes of a day file as another archive would hold it."""
    content = {"hr": {"values": values}} if which == "source" else {"date": _DAY, "user_summary": {"v": values}}
    doc = {"date": _DAY, "schema_version": 1, "generated_by": "x", "origin": pw.ORIGIN, "fetched_at": at,
           "responses" if which == "source" else "raw": content}
    doc.update(head)
    return json.dumps(doc).encode("utf-8")


_VALUES = st.lists(st.integers(0, 9), min_size=1, max_size=5)
_WHICH = st.sampled_from(["raw", "source"])

with _env("prop_store"):

    # ══════════════════════════════════════════════════════════════════════════
    section("S1. write_day — the fuller stand stays")
    # ══════════════════════════════════════════════════════════════════════════

    @prop("write_day: a sequence of fetches never loses values; 'kept' and 'unchanged' touch no file", examples=60)
    @given(st.lists(_VALUES, min_size=1, max_size=5))
    def _(fetches):
        _empty_store()
        held = None
        for values in fetches:
            before = _tree(cfg.PERSONAL_DIR)
            result = _write(values)
            if held is not None and len(values) < len(held):
                assert result == pw.KEPT and _tree(cfg.PERSONAL_DIR) == before
            elif values == held:
                assert result == pw.UNCHANGED and _tree(cfg.PERSONAL_DIR) == before
            else:
                assert result == pw.WRITTEN
                held = values
            assert _stored("source") == held == _stored("raw")

    @prop("force_write_day: the new answers replace the stored day, also with fewer values", examples=40)
    @given(_VALUES, _VALUES)
    def _(old, new):
        _empty_store()
        _write(old)
        assert _write(new, force=True) == (pw.UNCHANGED if new == old else pw.WRITTEN)
        assert _stored("source") == new == _stored("raw")

    @prop("write_day: any arguments give one of the four words, and a refused day writes nothing", examples=60)
    @given(JSON_VALUES, JSON_VALUES, JSON_VALUES)
    def _(day, responses, raw):
        _empty_store()
        result = pw.write_day(day, responses, raw, _AT)
        assert result == pw.FAILED and _tree(cfg.PERSONAL_DIR) == {}

    # ══════════════════════════════════════════════════════════════════════════
    section("S2. import_day_file — a copy of another archive")
    # ══════════════════════════════════════════════════════════════════════════

    @prop("import_day_file: a file the writer made is taken byte for byte, the second time it changes nothing", examples=40)
    @given(_VALUES, _WHICH)
    def _(values, which):
        _empty_store()
        _write(values)
        data = pw.day_file_path(which, _DAY).read_bytes()
        _empty_store()
        assert pw.import_day_file(which, _DAY, data) == pw.WRITTEN
        assert pw.day_file_path(which, _DAY).read_bytes() == data
        assert pw.import_day_file(which, _DAY, data) == pw.UNCHANGED

    @prop("import_day_file: more values win, fewer are kept, with as many the older fetch is kept", examples=80)
    @given(_VALUES, _VALUES, _WHICH, st.sampled_from(["2026-01-01T00:00:00", _AT, "2027-01-01T00:00:00"]))
    def _(old, new, which, at):
        _empty_store()
        _write(old)
        before = _tree(cfg.PERSONAL_DIR)
        result = pw.import_day_file(which, _DAY, _doc(which, new, at))
        if new == old:
            expected = pw.UNCHANGED
        elif len(new) < len(old) or (len(new) == len(old) and at < _AT):
            expected = pw.KEPT
        else:
            expected = pw.WRITTEN
        assert result == expected
        if expected == pw.WRITTEN:
            assert _stored(which) == new
        else:
            assert _tree(cfg.PERSONAL_DIR) == before

    @prop("restore_personal_day_file: a snapshot is put back, also a smaller or older one", examples=30)
    @given(_VALUES, _VALUES, _WHICH)
    def _(old, new, which):
        _empty_store()
        _write(old)
        result = pw.restore_personal_day_file(which, _DAY, _doc(which, new, "2026-01-01T00:00:00"))
        assert result == (pw.UNCHANGED if new == old else pw.WRITTEN) and _stored(which) == new

    @prop("import_day_file: any bytes and any JSON never raise; what is not 'written' changes nothing", examples=150)
    @given(st.binary(max_size=40) | JSON_VALUES.map(lambda v: json.dumps(v).encode("utf-8")), _WHICH)
    def _(data, which):
        _empty_store()
        _write([1, 2])
        before = _tree(cfg.PERSONAL_DIR)
        assert pw.import_day_file(which, _DAY, data) == pw.FAILED
        assert _tree(cfg.PERSONAL_DIR) == before

    @prop("import_day_file: a wrong head is refused, a newer schema is kept; neither writes", examples=60)
    @given(st.sampled_from([("date", "2026-03-05"), ("origin", "x"), ("schema_version", 0), ("schema_version", "1"),
                            ("schema_version", True), ("fetched_at", ""), ("fetched_at", 5), ("responses", []),
                            ("responses", {}), ("schema_version", 2)]))
    def _(change):
        _empty_store()
        key, value = change
        result = pw.import_day_file("source", _DAY, _doc("source", [1], **{key: value}))
        assert result == (pw.KEPT if change == ("schema_version", 2) else pw.FAILED)
        assert _tree(cfg.PERSONAL_DIR) == {}

    # ══════════════════════════════════════════════════════════════════════════
    section("S3. the empty-answer counter")
    # ══════════════════════════════════════════════════════════════════════════

    _DAYS = ["2026-03-01", "2026-03-02", "2026-03-03"]

    @prop("counter: record adds one, reset removes the day; load_empty_answers holds exactly that", examples=60)
    @given(st.lists(st.tuples(st.sampled_from(["record", "reset"]), st.sampled_from(_DAYS)), max_size=10))
    def _(operations):
        _empty_store()
        model = {}
        for operation, day in operations:
            if operation == "record":
                model[day] = model.get(day, 0) + 1
                assert pw.record_empty_answer(day) == model[day]
            else:
                assert pw.reset_empty_answer(day) is (day in model)
                model.pop(day, None)
        assert pw.load_empty_answers() == {d: {"empty_answers": n} for d, n in model.items()}

    @prop("import_empty_answers: taken into an empty store; local counters win over any other file", examples=60)
    @given(st.dictionaries(st.sampled_from(_DAYS), st.integers(1, 5)),
           st.dictionaries(st.sampled_from(_DAYS), st.integers(1, 5)))
    def _(local, other):
        _empty_store()
        for day, n in local.items():
            for _i in range(n):
                pw.record_empty_answer(day)
        data = json.dumps({"schema_version": 1, "days": {d: {"empty_answers": n} for d, n in other.items()}}).encode()
        result = pw.import_empty_answers(data)
        expected = local or other
        assert result == (pw.WRITTEN if not local else pw.UNCHANGED if other == local else pw.KEPT)
        assert pw.load_empty_answers() == {d: {"empty_answers": n} for d, n in expected.items()}

    # ══════════════════════════════════════════════════════════════════════════
    section("S4. names inside a mirror container")
    # ══════════════════════════════════════════════════════════════════════════

    @prop("describe_container_path: the path of every stored day is read back, any other text is None or a tuple", examples=80)
    @given(st.dates(min_value=date(2012, 1, 1), max_value=date(2035, 12, 31)), _WHICH, st.text(max_size=30))
    def _(day, which, junk):
        iso = day.isoformat()
        inside = "garmin_data/personal/" + pw.day_file_path(which, iso).relative_to(cfg.PERSONAL_DIR).as_posix()
        assert pw.describe_container_path(inside) == (which, iso)
        for bad in (junk, "x/" + inside, inside + "/x", inside.replace(iso, "2026-13-01"), inside.replace("/", "\\")):
            assert pw.describe_container_path(bad) is None, bad
        assert pw.describe_container_path("garmin_data/personal/" + cfg.PERSONAL_EMPTY_FILE_NAME) == ("counter",)


# ══════════════════════════════════════════════════════════════════════════════
section("S5. apply_personal — the finish step of a run")
# ══════════════════════════════════════════════════════════════════════════════

_FIN_DAYS = [(date.today() - timedelta(days=age)).isoformat() for age in range(3, 7)]
_KINDS = {
    "high": lambda d: {"date": d, "heart_rates": {"heartRateValues": [[1000, 60], [1001, 61]], "restingHeartRate": 50},
                       "user_summary": {"totalSteps": 4321}},
    "standard": lambda d: {"date": d, "user_summary": {"totalSteps": 7}},
    "failed": lambda d: {"date": d, "sleep": {"dailySleepDTO": {"sleepTimeSeconds": 27000}}},
}


@st.composite
def _archives(draw):
    """Per day: what the Personal store holds, whether raw/, summary/ and the quality log know it, stored by this run."""
    return {day: draw(st.fixed_dictionaries({
        "kind": st.sampled_from([None, "high", "standard", "failed"]),
        "raw": st.booleans(), "summary": st.booleans(), "entry": st.booleans(), "stored": st.booleans()}))
        for day in draw(st.lists(st.sampled_from(_FIN_DAYS), unique=True, min_size=1, max_size=3))}


def _put(folder, name, text):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(text, encoding="utf-8")


def _finish_case(plan, junk):
    """One archive as `plan` describes it, the finish step on it twice; asserts the rules for every day."""
    with _env("prop_finish"):
        summaries, entries = {}, []
        for day, p in plan.items():
            if p["kind"]:
                assert pw.write_day(day, {"x": [1]}, _KINDS[p["kind"]](day), _AT) == pw.WRITTEN
            if p["raw"]:
                _put(cfg.RAW_DIR, f"garmin_raw_{day}.json", json.dumps(_KINDS["high"](day)))
            if p["summary"]:
                path = cfg.SUMMARY_DIR / f"garmin_{day}.json"
                _put(cfg.SUMMARY_DIR, path.name, f"KEEP {day}")
                summaries[path] = path.read_bytes()
            if p["entry"]:
                entries.append({"date": day, "quality": "high", "reason": "x", "write": True, "source": "api",
                                "recheck": False, "attempts": 0, "last_checked": "2020-01-01", "fields": {}})
        qdata = {"first_day": "2019-01-01", "devices": [], "days": entries}
        before = json.loads(json.dumps(entries))
        stored = [d for d, p in plan.items() if p["stored"] and p["kind"]]
        own = pw.list_days()

        changed, counts = fin.apply_personal(qdata, stored + junk, own)

        after = {e["date"]: e for e in qdata["days"]}
        assert len(after) == len(qdata["days"])                            # no second entry for a day
        assert counts["skipped"] == len(junk)
        for path, data in summaries.items():
            assert path.read_bytes() == data
        for old in before:
            new = after[old["date"]]
            assert {k: v for k, v in new.items() if k not in ("personal", "last_checked")} \
                == {k: v for k, v in old.items() if k != "last_checked"}
        had_entry = {e["date"] for e in before}
        for day, p in plan.items():
            made = day in after and day not in had_entry
            summary_made = (cfg.SUMMARY_DIR / f"garmin_{day}.json").exists() and not p["summary"]
            usable = p["kind"] in ("high", "standard")
            if made:
                assert usable and not p["raw"] and after[day]["source"] == "personal" and after[day]["quality"] == p["kind"]
            if usable and not p["raw"] and not p["entry"]:
                assert made, day
            if p["kind"]:
                assert p["summary"] or summary_made, day
            if not p["kind"]:
                assert not made and not summary_made
            incomplete = p["kind"] == "failed" and not p["raw"] and not p["entry"]
            if incomplete:
                assert day not in after
            if day in after and p["kind"]:
                assert "personal" in after[day], day
        assert changed is bool(counts["entries"] or counts["marked"] or counts["caught_up"])

        snapshot = json.loads(json.dumps(qdata))
        files = _tree(cfg.SUMMARY_DIR)
        again, counts2 = fin.apply_personal(qdata, [], own)
        assert again is False and qdata == snapshot and _tree(cfg.SUMMARY_DIR) == files
        assert counts2["summaries"] == counts2["entries"] == counts2["marked"] == counts2["caught_up"] == 0


@prop("apply_personal: existing summaries and entries stay, incomplete days get nothing, a second run changes nothing", examples=40)
@given(_archives(), st.lists(st.sampled_from(["x", "2026-02-30", None, 5]), max_size=2))
def _(plan, junk):
    _finish_case(plan, junk)


# Every state of one day, not a sample: the generated archives above hit a rare combination only by chance.
_failed = []
for _kind, _raw, _summary, _entry, _stored in itertools.product((None, "high", "standard", "failed"), *[(False, True)] * 4):
    state = {"kind": _kind, "raw": _raw, "summary": _summary, "entry": _entry, "stored": _stored}
    try:
        _finish_case({_FIN_DAYS[0]: state}, [])
    except AssertionError:
        _failed.append(state)
check(f"apply_personal: the same rules hold for every state of one day (64 states){'' if not _failed else ' — first: ' + str(_failed[0])}",
      not _failed)

summary()
