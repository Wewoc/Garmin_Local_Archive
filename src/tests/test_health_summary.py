# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
tests/test_health_summary.py
Garmin Local Archive — the Health Summary PDF (v1.7.9.11)

Part 1: dashboards/health_summary_report.py (periods, values, key figures).
Part 2: layouts/report_pdf.py (the PDF, read back with QtPdf).
Part 3: app/popups/health_summary.py (dialog, data folder, thread) and the button.

Every archive here is made up in a temp folder. No real data folder, no network.

Run from the project folder:
    python -m pytest tests/test_health_summary.py -v
"""

import json
import logging
import math
import os
import threading
from datetime import date, timedelta
from pathlib import Path

import pytest
from prop_support import PROFILE, given, settings, st

import garmin_config as cfg
from dashboards import health_summary_report as report
from layouts import report_pdf

# The offscreen platform (run_tests.ps1, CI) finds no fonts of Windows by itself; without a font every letter is a box and
# no text can be read back. Set before the QApplication of the test run is created.
if "WINDIR" in os.environ:
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ["WINDIR"], "Fonts"))

TODAY = date(2026, 12, 30)          # a Wednesday
YESTERDAY = TODAY - timedelta(days=1)
ONE = timedelta(days=1)
RHR = report._BY_FIELD["resting_heart_rate"]


# ══════════════════════════════════════════════════════════════════════════════
#  A made-up archive
# ══════════════════════════════════════════════════════════════════════════════

@pytest.fixture(autouse=True)
def _logging_on():
    """Other test files switch logging off for the process (gla_testenv); the broker's warnings are needed here."""
    before = logging.root.manager.disable
    logging.disable(logging.NOTSET)
    yield
    logging.disable(before)


class Archive:
    def __init__(self, base):
        self.base = base

    def summary(self, day, **values):
        """One summary file. Names: rhr, hrv, sleep, spo2, resp, stress, steps, moderate, weight."""
        doc = {"date": day.isoformat(), "schema_version": 5,
               "heartrate": {"resting_bpm": values.get("rhr")},
               "sleep": {"duration_h": values.get("sleep"), "hrv_last_night_ms": values.get("hrv"),
                         "spo2_avg": values.get("spo2"), "respiration_avg": values.get("resp")},
               "stress": {"stress_avg": values.get("stress")},
               "day": {"steps": values.get("steps"), "intensity_min_moderate": values.get("moderate")}}
        self.path(day).write_text(json.dumps(doc), encoding="utf-8")

    def path(self, day):
        return cfg.SUMMARY_DIR / f"{cfg.SUMMARY_FILE_PREFIX}{day.isoformat()}.json"

    def fill(self, start, end, **values):
        day = start
        while day <= end:
            self.summary(day, **{k: v(day) if callable(v) else v for k, v in values.items()})
            day += ONE


@pytest.fixture
def archive(tmp_path, monkeypatch):
    base = tmp_path / "archive"
    for name in dir(cfg):
        old = getattr(cfg, name)
        if (name.endswith("_DIR") or name.endswith("_FILE")) and name != "BASE_DIR" and hasattr(old, "relative_to"):
            try:
                monkeypatch.setattr(cfg, name, base / old.relative_to(cfg.BASE_DIR))
            except ValueError:
                pass
    monkeypatch.setattr(cfg, "BASE_DIR", base)
    cfg.SUMMARY_DIR.mkdir(parents=True)
    cfg.RAW_DIR.mkdir(parents=True)
    return Archive(base)


# ══════════════════════════════════════════════════════════════════════════════
#  Part 1a: periods
# ══════════════════════════════════════════════════════════════════════════════

def _rows(level, x, today):
    return report.plan_periods({level: x}, today)[0]["rows"]


@pytest.mark.parametrize("level, x, today, first, last, running", [
    ("weeks", 2, TODAY, (date(2026, 12, 14), date(2026, 12, 20)), (date(2026, 12, 28), YESTERDAY), True),
    ("weeks", 2, date(2026, 12, 28), (date(2026, 12, 14), date(2026, 12, 20)), (date(2026, 12, 21), date(2026, 12, 27)), False),
    ("months", 2, TODAY, (date(2026, 10, 1), date(2026, 10, 31)), (date(2026, 12, 1), YESTERDAY), True),
    ("months", 2, date(2027, 1, 1), (date(2026, 11, 1), date(2026, 11, 30)), (date(2026, 12, 1), date(2026, 12, 31)), False),
    ("months", 1, date(2028, 3, 1), (date(2028, 2, 1), date(2028, 2, 29)), (date(2028, 2, 1), date(2028, 2, 29)), False),
    ("quarters", 4, date(2027, 1, 1), (date(2026, 1, 1), date(2026, 3, 31)), (date(2026, 10, 1), date(2026, 12, 31)), False),
    ("quarters", 1, date(2027, 1, 2), (date(2026, 10, 1), date(2026, 12, 31)), (date(2027, 1, 1), date(2027, 1, 1)), True),
])
def test_calendar_periods(level, x, today, first, last, running):
    rows = _rows(level, x, today)
    assert (rows[0]["from"], rows[0]["to"]) == first
    assert (rows[-1]["from"], rows[-1]["to"]) == last
    assert (rows[-1]["kind"] == "running") is running
    assert len(rows) == x + running


@given(today=st.dates(date(2015, 1, 1), date(2040, 1, 1)), level=st.sampled_from(["weeks", "months", "quarters"]), x=st.integers(1, 8))
@settings(**PROFILE)
def test_calendar_periods_have_no_gap_and_no_empty_row(today, level, x):
    rows = _rows(level, x, today)
    assert rows[-1]["to"] == today - ONE
    assert all(r["from"] <= r["to"] for r in rows)
    assert all(b["from"] == a["to"] + ONE for a, b in zip(rows, rows[1:]))
    assert sum(r["kind"] == "full" for r in rows) == x


def test_year_and_day():
    year, = _rows("year", None, TODAY)
    assert (year["to"] - year["from"]).days + 1 == 365 and year["to"] == YESTERDAY
    day, = _rows("day", None, TODAY)
    assert day["from"] == day["to"] == YESTERDAY


def test_free_period_is_cut_to_yesterday_and_refused_without_a_day():
    row, = _rows("custom", (date(2026, 12, 1), date(2027, 5, 1)), TODAY)
    assert (row["from"], row["to"]) == (date(2026, 12, 1), YESTERDAY)
    assert report.cut_custom(TODAY, TODAY, TODAY) is None
    assert report.cut_custom(date(2026, 12, 5), date(2026, 12, 4), TODAY) is None
    assert report.cut_custom(YESTERDAY, TODAY, TODAY) == (YESTERDAY, YESTERDAY)
    with pytest.raises(ValueError):
        report.plan_periods({"custom": (TODAY, TODAY)}, TODAY)


@pytest.mark.parametrize("levels", [{}, {"decade": 1}, {"weeks": 0}, {"weeks": 14}, {"months": 13}, {"quarters": 9}, {"weeks": True}, {"weeks": "4"}])
def test_wrong_levels_are_refused(levels):
    with pytest.raises(ValueError):
        report.plan_periods(levels, TODAY)


def test_pages_come_in_the_fixed_order():
    levels = {"weeks": 1, "archive": True, "day": True, "year": True}
    assert [p["level"] for p in report.plan_periods(levels, TODAY)] == ["archive", "year", "weeks", "day"]


# ══════════════════════════════════════════════════════════════════════════════
#  Part 1b: what counts as a value
# ══════════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("field, value, expected", [
    ("resting_heart_rate", 50, 50), ("resting_heart_rate", None, None), ("resting_heart_rate", "50", None),
    ("resting_heart_rate", True, None), ("resting_heart_rate", math.nan, None), ("resting_heart_rate", math.inf, None),
    ("sleep_duration", 0.0, None), ("sleep_duration", 7.5, 7.5),
    ("steps_total", 0, None), ("steps_total", 1, 1),
    ("stress_avg", 0, None), ("stress_avg", -1, None), ("stress_avg", 3, 3),
    ("intensity_min_moderate", 0, 0), ("intensity_min_vigorous", 0, 0),
    ("body_weight", 81500, 81.5),
])
def test_clean_value(field, value, expected):
    assert report.clean_value(value, report._BY_FIELD[field]) == (None if expected is None else pytest.approx(expected))


# ══════════════════════════════════════════════════════════════════════════════
#  Part 1c: key figures, checked by hand
# ══════════════════════════════════════════════════════════════════════════════

def _figures(values, start, days, kind="full"):
    return report.key_figures(values, {"from": start, "to": start + timedelta(days=days - 1), "kind": kind})


def _series(start, numbers):
    return {start + timedelta(days=i): n for i, n in enumerate(numbers) if n is not None}


def test_mean_low_high_and_days():
    f = _figures(_series(YESTERDAY, [50, None, 53, 56]), YESTERDAY, 7)
    assert (f["mean"], f["low"], f["high"], f["with_data"], f["days"]) == (53, 50, 56, 3, 7)
    assert f["sparse"] is True


def test_no_value_is_no_number():
    f = _figures({}, YESTERDAY, 7)
    assert [f[k] for k in ("mean", "low", "high", "trend", "vs_baseline", "with_data")] == [None] * 5 + [0]


def test_half_of_the_days_is_not_sparse():
    assert _figures(_series(YESTERDAY, [1, 1, None, None]), YESTERDAY, 4)["sparse"] is False
    assert _figures(_series(YESTERDAY, [1, None, None, None]), YESTERDAY, 4)["sparse"] is True


def test_trend_even_odd_and_too_short():
    start = date(2026, 1, 1)
    assert _figures(_series(start, [10] * 14 + [13] * 14), start, 28)["trend"] == 3
    assert _figures(_series(start, [10] * 14 + [999] + [13] * 14), start, 29)["trend"] == 3      # the middle day counts for neither
    assert _figures(_series(start, [10] * 13 + [13] * 14), start, 27)["trend"] is None


def test_trend_needs_half_of_the_days_in_each_half():
    start = date(2026, 1, 1)
    first = [10] * 14
    assert _figures(_series(start, first + [13] * 7 + [None] * 7), start, 28)["trend"] == 3
    assert _figures(_series(start, first + [13] * 6 + [None] * 8), start, 28)["trend"] is None
    assert _figures(_series(start, [10] * 6 + [None] * 8 + [13] * 14), start, 28)["trend"] is None


def test_trend_is_split_by_calendar_days_not_by_values():
    start = date(2026, 1, 1)
    numbers = [10, 20] * 3 + [10] + [None] * 7 + [30] * 14
    assert _figures(_series(start, numbers), start, 28)["trend"] == pytest.approx(30 - (10 * 4 + 20 * 3) / 7)


@pytest.mark.parametrize("before, expected", [(13, None), (14, 5)])
def test_baseline_needs_14_values_also_for_a_single_day(before, expected):
    start = date(2026, 6, 1)
    values = _series(start - timedelta(days=before), [50] * before) | _series(start, [55] * 7)
    assert _figures(values, start, 7)["vs_baseline"] == expected
    assert _figures(values, start, 1, "day")["vs_baseline"] == expected
    assert _figures(values, start, 1, "custom")["vs_baseline"] == expected


def test_baseline_is_exactly_the_90_days_before():
    start = date(2026, 6, 1)
    values = _series(start - timedelta(days=91), [1000] + [50] * 90 + [55] * 7)
    assert _figures(values, start, 7)["vs_baseline"] == 5
    assert _figures(values, start - ONE, 8)["vs_baseline"] != 5


@pytest.mark.parametrize("kind, days, with_value, shown", [
    ("custom", 1, 1, True), ("custom", 2, 2, False), ("custom", 4, 4, True), ("running", 1, 1, False), ("running", 3, 3, False),
    ("running", 4, 4, True), ("full", 7, 3, False), ("full", 7, 4, True), ("day", 1, 1, True),
])
def test_when_the_comparison_is_shown(kind, days, with_value, shown):
    start = date(2026, 6, 1)
    values = _series(start - timedelta(days=30), [50] * 30) | _series(start, [55] * with_value)
    assert (_figures(values, start, days, kind)["vs_baseline"] == 5) is shown


def test_the_archive_has_no_baseline():
    start = date(2026, 6, 1)
    values = _series(start - timedelta(days=30), [50] * 30) | _series(start, [55] * 30)
    assert _figures(values, start, 30, "archive")["vs_baseline"] is None


@given(st.dictionaries(st.integers(-90, 59), st.floats(-1e6, 1e6), max_size=150))
@settings(**PROFILE)
def test_properties_of_the_figures(numbers):
    start = date(2026, 3, 1)
    values = {start + timedelta(days=i): v for i, v in numbers.items()}
    f = _figures(values, start, 60)
    assert f["with_data"] == sum(0 <= i < 60 for i in numbers) <= f["days"]
    if f["with_data"]:
        slack = 1e-6
        assert f["low"] - slack <= f["mean"] <= f["high"] + slack
    assert _figures(dict(reversed(list(values.items()))), start, 60) == f


# ══════════════════════════════════════════════════════════════════════════════
#  Part 1d: the whole report from files
# ══════════════════════════════════════════════════════════════════════════════

def test_the_registered_fields_exist_in_the_broker():
    assert {m["field"] for m in report.METRICS} <= set(report.health_list_fields())
    assert [m["field"] for m in report.METRICS if m["preselected"]] == [
        "resting_heart_rate", "hrv_last_night", "sleep_duration", "spo2_avg", "respiration_avg"]


def test_build_reads_the_files_and_orders_the_metrics(archive):
    archive.fill(date(2026, 9, 1), YESTERDAY, rhr=lambda d: 50 if d < date(2026, 12, 28) else 54, sleep=7.0)
    seen = []
    data = report.build({"weeks": 1, "day": True}, ["sleep_duration", "resting_heart_rate"], TODAY, progress=lambda *a: seen.append(a))
    assert seen == [(1, 2, "Resting heart rate"), (2, 2, "Sleep duration")]
    assert [p["level"] for p in data["pages"]] == ["weeks", "day"]
    rhr, sleep = data["pages"][0]["metrics"]
    assert (rhr["field"], sleep["field"]) == ("resting_heart_rate", "sleep_duration")
    full, running = rhr["rows"]
    assert (full["mean"], full["vs_baseline"], full["days"]) == (50, 0, 7)
    assert (running["mean"], running["vs_baseline"], running["days"]) == (54, None, 2)
    assert data["pages"][1]["metrics"][0]["rows"][0]["vs_baseline"] == pytest.approx(54 - (89 * 50 + 54) / 90)
    assert (data["from"], data["to"], data["archive_start"]) == (date(2026, 12, 21), YESTERDAY, None)
    assert data["warnings"] == data["no_data"] == data["unreadable"] == []


def test_today_is_never_part_of_the_report(archive):
    archive.fill(TODAY - timedelta(days=20), TODAY - ONE, rhr=50)
    archive.summary(TODAY, rhr=199)
    row = report.build({"months": 1}, ["resting_heart_rate"], TODAY)["pages"][0]["metrics"][0]["rows"][-1]
    assert row["high"] == 50 and row["to"] == YESTERDAY


def test_the_archive_starts_with_its_first_value(archive):
    archive.summary(date(2019, 5, 1))                                   # a file without a value is no start
    archive.fill(date(2019, 5, 6), date(2019, 5, 10), rhr=50)
    data = report.build({"archive": True}, ["resting_heart_rate"], TODAY)
    row = data["pages"][0]["metrics"][0]["rows"][0]
    assert data["archive_start"] == data["from"] == row["from"] == date(2019, 5, 6)
    assert row["days"] == (YESTERDAY - date(2019, 5, 6)).days + 1 and row["with_data"] == 5


def test_a_metric_only_with_values_before_the_period_is_no_data(archive):
    archive.fill(date(2026, 11, 1), date(2026, 11, 30), rhr=50, hrv=40)
    archive.fill(date(2026, 12, 21), YESTERDAY, rhr=50)
    data = report.build({"weeks": 1}, ["resting_heart_rate", "hrv_last_night", "spo2_avg"], TODAY)
    assert [m["field"] for m in data["pages"][0]["metrics"]] == ["resting_heart_rate"]
    assert [x["en"] for x in data["no_data"]] == ["Heart rate variability (night)", "Oxygen saturation (SpO2)"]


def test_nothing_to_report(archive):
    with pytest.raises(report.ReportError, match="no values"):
        report.build({"archive": True}, ["resting_heart_rate"], TODAY)
    archive.fill(date(2026, 11, 1), date(2026, 11, 30), rhr=50)
    with pytest.raises(report.ReportError, match="selected periods"):
        report.build({"weeks": 1}, ["resting_heart_rate"], TODAY)


@pytest.mark.parametrize("fields", [[], ["resting_heart_rate", "nonsense"]])
def test_wrong_metrics_are_refused(archive, fields):
    with pytest.raises(ValueError):
        report.build({"day": True}, fields, TODAY)


@pytest.mark.parametrize("damage", [b"{ not json", b'{"x": "\xff\xfe"}', b"[1]"])
def test_a_damaged_day_file_costs_its_day_and_is_named_once(archive, damage):
    """Really damaged files, not a made-up error: the broker loses the day and says so through logging only."""
    archive.fill(date(2026, 12, 14), YESTERDAY, rhr=50, sleep=7.0)
    archive.path(date(2026, 12, 22)).write_bytes(damage)
    data = report.build({"weeks": 1}, ["resting_heart_rate", "sleep_duration"], TODAY)
    for metric in data["pages"][0]["metrics"]:
        assert (metric["rows"][0]["with_data"], metric["rows"][0]["days"]) == (6, 7)
    assert len(data["warnings"]) == 1 and "2026-12-22" in data["warnings"][0]
    assert data["unreadable"] == []


def test_a_field_with_an_error_is_named_and_the_rest_is_made(archive, monkeypatch):
    archive.fill(date(2026, 12, 14), YESTERDAY, rhr=50)
    real = report.health_get

    def broken(field, *args, **kwargs):
        if field == "spo2_avg":
            return {"garmin": {"values": [], "error": "boom"}}
        return real(field, *args, **kwargs)

    monkeypatch.setattr(report, "health_get", broken)
    data = report.build({"weeks": 1}, ["resting_heart_rate", "spo2_avg"], TODAY)
    assert [x["en"] for x in data["unreadable"]] == ["Oxygen saturation (SpO2)"] and data["no_data"] == []
    with pytest.raises(report.ReportError, match="boom"):
        report.build({"weeks": 1}, ["spo2_avg"], TODAY)


def test_no_listener_stays_behind(archive, monkeypatch):
    logger = logging.getLogger("maps")
    before = list(logger.handlers)
    archive.fill(date(2026, 12, 14), YESTERDAY, rhr=50)
    report.build({"weeks": 1}, ["resting_heart_rate"], TODAY)
    assert logger.handlers == before
    monkeypatch.setattr(report, "health_get", lambda *a, **k: 1 / 0)
    with pytest.raises(report.ReportError, match="ZeroDivisionError"):
        report.build({"weeks": 1}, ["resting_heart_rate"], TODAY)
    assert logger.handlers == before


def test_a_metric_of_a_switched_off_endpoint_is_not_enabled(archive):
    by_field = {m["field"]: m["enabled"] for m in report.available_metrics()}
    assert by_field["resting_heart_rate"] is True and by_field["body_weight"] is False and by_field["bp_high_systolic"] is False
    cfg.CAPABILITY_CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    cfg.CAPABILITY_CONFIG_FILE.write_text(json.dumps({"endpoints": {"get_body_composition": {"enabled_by_user": True}}}), encoding="utf-8")
    assert {m["field"]: m["enabled"] for m in report.available_metrics()}["body_weight"] is True


def test_the_dashboard_runner_does_not_see_the_report():
    from dashboards import dash_runner
    names = {getattr(s["module"], "__name__", "") for s in dash_runner.scan()}
    assert names and not any("health_summary" in n for n in names)


# ══════════════════════════════════════════════════════════════════════════════
#  Part 1e: the figures of the charts
# ══════════════════════════════════════════════════════════════════════════════

START = YESTERDAY - timedelta(days=364)


@given(days=st.integers(7, 6000))
@settings(**PROFILE)
def test_the_points_cover_every_day_once_and_end_on_the_last_day(days):
    first = YESTERDAY - timedelta(days=days - 1)
    chart = report.chart_figures({}, first, YESTERDAY)
    points, block = chart["points"], chart["block"]
    assert points[0]["from"] == first and points[-1]["to"] == YESTERDAY and chart["days"] == days
    assert all(b["from"] == a["to"] + ONE for a, b in zip(points, points[1:]))
    lengths = [(p["to"] - p["from"]).days + 1 for p in points]
    assert set(lengths[1:]) <= {block} and block <= lengths[0] < 2 * block


@pytest.mark.parametrize("days, block", [(7, 1), (100, 1), (101, 7), (1100, 7), (1101, 30)])
def test_the_length_of_a_point(days, block):
    assert report.chart_figures({}, YESTERDAY - timedelta(days=days - 1), YESTERDAY)["block"] == block


def test_figures_of_a_chart_by_hand():
    values = {START + timedelta(days=i): float(i) for i in range(365)}              # 0, 1, 2 ... 364
    values |= {START - timedelta(days=i): 100.0 for i in range(1, 91)}
    values[START - timedelta(days=91)] = 9999.0                                    # outside the baseline
    chart = report.chart_figures(values, START, YESTERDAY)
    assert chart["points"][0]["mean"] == 3.5 and chart["points"][-1]["mean"] == 361 and chart["mean"] == 182
    assert chart["baseline"] == 100 and chart["recent"] == pytest.approx(349.5)     # days 335 to 364
    assert chart["usual"] == pytest.approx((36.4, 327.6))


def test_a_week_without_values_stays_empty_and_too_few_values_give_nothing():
    values = {START + timedelta(days=i): 5.0 for i in range(13)}
    chart = report.chart_figures(values, START, YESTERDAY)
    assert [p["mean"] for p in chart["points"][:3]] == [5, 5, None]
    assert chart["usual"] is None and chart["baseline"] is None and chart["recent"] is None
    values[START + timedelta(days=13)] = 5.0
    assert report.chart_figures(values, START, YESTERDAY)["usual"] == (5, 5)
    last = {YESTERDAY - timedelta(days=i): 7.0 for i in range(4)}
    assert report.chart_figures(last, START, YESTERDAY)["recent"] == 7
    last.pop(YESTERDAY)
    assert report.chart_figures(last, START, YESTERDAY)["recent"] is None


@given(numbers=st.lists(st.floats(0, 300), min_size=14, max_size=364))
@settings(**PROFILE)
def test_the_usual_range_holds_most_days(numbers):
    low, high = report.chart_figures({START + timedelta(days=i): v for i, v in enumerate(numbers)}, START, YESTERDAY)["usual"]
    assert min(numbers) <= low <= high <= max(numbers)
    assert sum(low - 1e-9 <= n <= high + 1e-9 for n in numbers) >= 0.7 * len(numbers)


def test_every_level_has_charts_over_all_its_rows(archive):
    archive.fill(START - timedelta(days=90), YESTERDAY, rhr=lambda d: 60 if d < START else 50)
    data = report.build(ALL_LEVELS, ["resting_heart_rate"], TODAY)
    charts = {p["level"]: (p["metrics"][0]["chart"], p["metrics"][0]["rows"]) for p in data["pages"]}
    assert charts.pop("day")[0] is None
    for level, (chart, rows) in charts.items():
        assert (chart["from"], chart["to"]) == (rows[0]["from"], rows[-1]["to"]), level
        assert chart["with_data"] == sum(r["with_data"] for r in rows) and chart["days"] == sum(r["days"] for r in rows)
    assert charts["year"][0]["baseline"] == 60 and charts["year"][0]["recent"] == 50 and charts["archive"][0]["baseline"] is None
    assert {k: c["beside"] for k, (c, _) in charts.items()} == {"archive": "recent", "year": "recent", "quarters": "recent",
                                                               "months": "recent", "weeks": "recent", "custom": "mean"}


def test_a_long_free_period_shows_its_mean_and_not_the_last_30_days(archive):
    """It may have ended long ago: "last 30 days" would be read as the days before the report."""
    archive.fill(date(2026, 3, 1), date(2026, 6, 30), rhr=50)
    data = report.build({"custom": (date(2026, 3, 1), date(2026, 6, 30))}, ["resting_heart_rate"], TODAY)
    assert data["pages"][0]["metrics"][0]["chart"]["beside"] == "mean"


def test_a_period_below_a_week_has_no_chart(archive):
    archive.fill(date(2026, 12, 1), YESTERDAY, rhr=50)
    for days, there in ((6, False), (7, True)):
        data = report.build({"custom": (YESTERDAY - timedelta(days=days - 1), YESTERDAY)}, ["resting_heart_rate"], TODAY)
        assert (data["pages"][0]["metrics"][0]["chart"] is not None) == there


# ══════════════════════════════════════════════════════════════════════════════
#  Part 2: the PDF
# ══════════════════════════════════════════════════════════════════════════════

ALL_LEVELS = {"archive": True, "year": True, "quarters": 4, "months": 6, "weeks": 8, "day": True,
              "custom": (date(2026, 11, 1), date(2026, 12, 5))}


@pytest.fixture
def data(archive):
    archive.fill(date(2026, 1, 1), YESTERDAY, rhr=lambda d: 48 + d.day % 9, sleep=7.25, steps=lambda d: 8000 + d.day,
                 hrv=lambda d: 40 if d.day == 3 else None)
    return report.build(ALL_LEVELS, ["resting_heart_rate", "hrv_last_night", "sleep_duration", "steps_total", "spo2_avg"], TODAY)


def _open(content, tmp_path):
    from PyQt6.QtPdf import QPdfDocument
    path = tmp_path / "read_back.pdf"
    path.write_bytes(content)
    doc = QPdfDocument(None)
    assert doc.load(str(path)) == QPdfDocument.Error.None_
    return doc


def _texts(doc):
    return [doc.getAllText(i).text().replace("\r\n", "\n") for i in range(doc.pageCount())]


def _dark_pixels(doc, page):
    """Number of clearly dark pixels of the page on white paper, as a printer would see it."""
    from PyQt6.QtCore import QSize
    from PyQt6.QtGui import QImage, QPainter
    size = QSize(420, 594)
    paper = QImage(size, QImage.Format.Format_Grayscale8)
    paper.fill(255)
    painter = QPainter(paper)
    painter.drawImage(0, 0, doc.render(page, size))
    painter.end()
    bits = paper.constBits()
    bits.setsize(paper.sizeInBytes())
    return sum(b < 110 for b in bytes(bits))


@pytest.mark.parametrize("value, decimals, lang, signed, text", [
    (None, 1, "en", True, "–"), (53.04, 1, "en", False, "53.0"), (53.06, 1, "de", False, "53,1"), (2.0, 1, "en", True, "+2.0"),
    (-2.0, 1, "de", True, "−2,0"), (-0.04, 1, "en", True, "0.0"), (0.04, 1, "en", True, "0.0"), (8421.4, 0, "de", False, "8421"),
    (-3.0, 1, "en", False, "−3.0"),
])
def test_numbers(value, decimals, lang, signed, text):
    assert report_pdf.format_number(value, decimals, lang, signed) == text


@pytest.mark.parametrize("level, kind, lang, text", [
    ("months", "full", "de", "März 2026"), ("months", "running", "en", "March 2026 (running)"), ("quarters", "full", "en", "Q1 2026"),
    ("weeks", "running", "de", "02.03.2026 – 08.03.2026 (laufend)"), ("weeks", "full", "en", "2026-03-02 – 2026-03-08"),
])
def test_names_of_the_periods(level, kind, lang, text):
    assert report_pdf.period_name(level, {"from": date(2026, 3, 2), "to": date(2026, 3, 8), "kind": kind}, lang) == text


def test_both_languages_have_the_same_texts():
    en, de = report_pdf.TEXTS["en"], report_pdf.TEXTS["de"]
    assert set(en) == set(de) and set(report_pdf.LANGUAGES) == set(report_pdf.TEXTS)
    assert all(type(en[k]) is type(de[k]) and (isinstance(en[k], str) or len(en[k]) == len(de[k])) for k in en)
    assert all(m["label"]["de"] and m["unit"]["de"] for m in report.METRICS)


@pytest.mark.parametrize("lang, words, day", [
    ("en", ["not a medical device", "no diagnosis", "no treatment recommendation", "consumer wearable", "No data for", "Oxygen saturation"], "2026-12-29"),
    ("de", ["kein Medizinprodukt", "keine Diagnose", "keine Therapieempfehlung", "Fitness-Wearable", "Keine Daten für", "Sauerstoffsättigung"], "29.12.2026"),
])
def test_the_pdf_read_back(qapp, data, tmp_path, lang, words, day):
    doc = _open(report_pdf.render(data, lang), tmp_path)
    texts = _texts(doc)
    cover = " ".join(texts[0].split())
    assert all(w in cover for w in words) and day in cover
    t = report_pdf.TEXTS[lang]
    for number, text in enumerate(texts, start=1):
        flat = " ".join(text.split())
        assert t["footer"] in flat and t["page"].format(n=number, total=len(texts)) in flat
    for page in data["pages"]:
        assert any(report_pdf.level_title(page, lang) in " ".join(x.split()) for x in texts[1:])
    assert any(day in x and t["day"] in x for x in texts[1:])              # the single day names its date


def test_every_level_starts_on_a_new_page_and_no_table_is_split(qapp, data, tmp_path):
    texts = _texts(_open(report_pdf.render(data, "en"), tmp_path))
    titles = [report_pdf.level_title(p, "en") for p in data["pages"]]
    starts = [next(i for i, x in enumerate(texts) if i and x.strip().startswith(t)) for t in titles]
    assert starts == sorted(set(starts)) and starts[0] == 1
    weeks = [x for x in texts if x.strip().startswith("Last 8 weeks")]
    tables = sum(x.count("Highest") for x in weeks)
    assert tables == 4 and sum(x.count("(running)") for x in weeks) == 4    # one head per table: none goes on over a page
    assert all(x.count("Highest") == x.count("(running)") for x in weeks)


def test_a_long_selection_gets_more_pages_and_keeps_the_heading(qapp, archive, tmp_path):
    archive.fill(date(2026, 8, 1), YESTERDAY, rhr=50, hrv=40, sleep=7.0, spo2=96, resp=14, stress=30, steps=9000, moderate=0)
    fields = ["resting_heart_rate", "hrv_last_night", "sleep_duration", "spo2_avg", "respiration_avg", "stress_avg", "steps_total",
              "intensity_min_moderate"]
    texts = _texts(_open(report_pdf.render(report.build({"weeks": 13}, fields, TODAY), "en"), tmp_path))
    assert len(texts) > 3 and all("Last 13 weeks (continued)" in x for x in texts[2:])
    assert sum(x.count("(running)") for x in texts) == len(fields)


def test_black_text_even_when_the_system_colour_is_white(qapp, data, tmp_path):
    """A dark Windows theme: reading the text back would not notice white text, so the page is rendered and looked at."""
    from PyQt6.QtGui import QColor, QPalette
    before = qapp.palette()
    normal = _open(report_pdf.render(data, "en"), tmp_path)
    expected = [_dark_pixels(normal, i) for i in range(normal.pageCount())]
    normal.close()
    dark = QPalette(before)
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.WindowText, QPalette.ColorRole.ButtonText):
        dark.setColor(role, QColor("#ffffff"))
    for role in (QPalette.ColorRole.Base, QPalette.ColorRole.Window):
        dark.setColor(role, QColor("#000000"))
    qapp.setPalette(dark)
    try:
        doc = _open(report_pdf.render(data, "en"), tmp_path)
        assert [_dark_pixels(doc, i) for i in range(doc.pageCount())] == expected
        assert min(expected) > 200
    finally:
        qapp.setPalette(before)


def test_a_level_with_one_row_names_its_days(qapp, archive, tmp_path):
    """On the first day of a month there is no running month: with X = 1 the page has one row and no column for the period."""
    archive.fill(date(2026, 11, 1), date(2026, 11, 30), rhr=50)
    data = report.build({"months": 1}, ["resting_heart_rate"], date(2026, 12, 1))
    text = _texts(_open(report_pdf.render(data, "en"), tmp_path))[1]
    assert "Last month" in text and "2026-11-01 – 2026-11-30" in text


@given(low=st.floats(-1000, 20000), span=st.floats(0, 20000))
@settings(**PROFILE)
def test_the_axis_holds_every_value_with_few_round_numbers(low, span):
    ticks, decimals = report_pdf.scale_ticks(low, low + span)
    slack = (ticks[-1] - ticks[0]) * 1e-6
    assert ticks[0] <= low + slack and ticks[-1] >= low + span - slack and 3 <= len(ticks) <= 6
    assert len({report_pdf.format_number(t, decimals, "en") for t in ticks}) == len(ticks) or span < 1e-6


def test_a_gap_is_never_bridged():
    weeks = [{"mean": m} for m in (None, 1, 2, None, None, 3, None, 4, 5)]
    assert [[w["mean"] for w in run] for run in report_pdf._runs(weeks)] == [[1, 2], [3], [4, 5]]
    assert report_pdf._runs([{"mean": None}]) == []


def _overview(values, field="resting_heart_rate"):
    """A report with only the last year, from made-up values of one metric."""
    metric = report._BY_FIELD[field]
    row = report.key_figures(values, {"from": START, "to": YESTERDAY, "kind": "year"})
    page = {"level": "year", "metrics": [dict(metric, rows=[row], chart=report.chart_figures(values, START, YESTERDAY))]}
    return {"created": TODAY, "from": START, "to": YESTERDAY, "archive_start": None, "pages": [page],
            "no_data": [], "unreadable": [], "warnings": []}


def test_the_numbers_beside_a_chart_add_up(qapp, tmp_path):
    values = {START + timedelta(days=i): 57.26 for i in range(365)} | {START - timedelta(days=i): 56.14 for i in range(1, 91)}
    data = _overview(values)
    lines = dict(report_pdf._Chart(data["pages"][0]["metrics"][0], "year", "de", 1000).side_lines())
    assert lines == {"Letzte 30 Tage": "57,3", "Basislinie": "56,1", "Unterschied": "+1,2",       # not +1,1 of the raw numbers
                     "Üblicher Bereich": "57,3 – 57,3", "Tage mit Daten": "365 von 365"}
    text = " ".join(_texts(_open(report_pdf.render(data, "de"), tmp_path))[1].split())
    assert all(w in text for w in ("Letztes Jahr", "30.12.2025 – 29.12.2026", "Diagramme", "Mittel von je 7 Tagen", "Ruhepuls", "57,3", "+1,2", "Jan 26", "Okt", "Gestrichelte Linie"))


def test_a_chart_without_a_value(qapp, tmp_path):
    text = _texts(_open(report_pdf.render(_overview({}), "en"), tmp_path))[1]
    assert "No data in this period" in text and "0 of 365" in text


def test_the_line_is_drawn_and_stops_at_a_gap(qapp, tmp_path):
    """Looks at the picture: full year, half a year, one single week."""
    def ink(days):
        return _dark_pixels(_open(report_pdf.render(_overview({START + timedelta(days=i): 50 + i % 9 for i in days}), "en"), tmp_path), 1)

    full, half, week, nothing = ink(range(365)), ink([*range(92), *range(274, 365)]), ink(range(3)), ink([])
    assert full > half + 100 and half > week + 100 and week != nothing


def test_a_single_week_between_two_gaps_is_a_dot(qapp, tmp_path, monkeypatch):
    data = _overview({START + timedelta(days=1 + 26 * 7 + i): 50 for i in range(7)})
    dot = _dark_pixels(_open(report_pdf.render(data, "en"), tmp_path), 1)
    monkeypatch.setattr(report_pdf, "_runs", lambda points: [])
    assert dot > _dark_pixels(_open(report_pdf.render(data, "en"), tmp_path), 1)


def test_a_level_shows_the_charts_first_and_then_the_table(qapp, data, tmp_path):
    texts = _texts(_open(report_pdf.render(data, "de"), tmp_path))
    for page in data["pages"]:
        title = report_pdf.level_title(page, "de")
        text = "\n".join(x for x in texts[1:] if x.strip().startswith(title))
        lines = [x.strip() for x in text.splitlines()]
        if page["level"] == "day":
            assert "Diagramme" not in lines and "Tabelle" not in lines
            continue
        assert lines.count("Diagramme") == lines.count("Tabelle") == 1, title
        assert text.index("Diagramme") < text.index("Schwarze Linie") < text.index("Üblicher Bereich") < text.index("Tabelle") < text.index("Höchster")
        baseline = page["level"] != "archive"
        assert ("Gestrichelte Linie" in " ".join(text.split())) == baseline, title
        assert any(x.startswith("Basislinie") for x in lines) == baseline, title


def test_numbers_beside_a_chart_of_the_archive_and_of_a_free_period(qapp, data):
    names = {}
    for page in data["pages"]:
        if report_pdf.has_charts(page):
            names[page["level"]] = [n for n, _ in report_pdf._Chart(page["metrics"][0], page["level"], "en", 1000).side_lines()]
    assert names["archive"] == ["Last 30 days", "Usual range", "Days with data"]
    assert names["custom"] == ["Mean", "Baseline", "Usual range", "Days with data"]
    assert names["year"] == names["weeks"] == ["Last 30 days", "Baseline", "Difference", "Usual range", "Days with data"]


@pytest.mark.parametrize("level, setting, first, second, count", [
    ("weeks", 8, "02.11.", "09.11.", 9), ("months", 6, "Jun 26", "Jul", 7), ("quarters", 4, "Q4 25", "Q1 26", 5),
])
def test_the_marks_are_the_periods_of_the_table(level, setting, first, second, count):
    rows = _rows(level, setting, TODAY)
    marks = report_pdf.axis_marks(level, {"from": rows[0]["from"], "days": 1}, rows, "de")
    assert [d for d, _ in marks] == [r["from"] for r in rows] and len(marks) == count
    assert [n for _, n in marks[:2]] == [first, second]


@pytest.mark.parametrize("days, names", [
    (7, ["12-28"]), (14, ["12-21", "12-28"]), (101, ["Oct 26", "Nov", "Dec"]), (501, 5), (1100, 12), (1101, ["2024", "2025", "2026"]),
])
def test_the_marks_of_a_single_period(days, names):
    marks = report_pdf.axis_marks("custom", {"from": YESTERDAY - timedelta(days=days - 1), "days": days}, [{}], "en")
    if isinstance(names, int):
        assert len(marks) == names and all(n.startswith("Q") for _, n in marks)
    else:
        assert [n for _, n in marks] == names


def test_five_charts_and_the_table_of_the_year_fit_on_one_page(qapp, archive, tmp_path):
    archive.fill(START, YESTERDAY, rhr=50, hrv=40, sleep=7.0, spo2=lambda d: 96 if d.month == 5 else None, resp=14, stress=30)
    fields = ["resting_heart_rate", "hrv_last_night", "sleep_duration", "spo2_avg", "respiration_avg", "stress_avg"]
    for count, pages in ((5, 2), (6, 3)):                           # with the note on sparse values: the fullest page
        for lang in report_pdf.LANGUAGES:
            assert _open(report_pdf.render(report.build({"year": True}, fields[:count], TODAY), lang), tmp_path).pageCount() == pages


NOTE = "Infekt im November <39 °C> & Tee\n\nNeues Medikament seit Mai"


def test_notes_and_blank_lines_are_on_the_cover(qapp, data, tmp_path):
    plain = _open(report_pdf.render(data, "de"), tmp_path)
    pages, text = plain.pageCount(), _texts(plain)[0]
    plain.close()
    assert "Notizen" not in text
    doc = _open(report_pdf.render(data, "de", NOTE), tmp_path)
    text = _texts(doc)[0]
    assert doc.pageCount() == pages and "Notizen" in text and "Eigene Angaben" in text
    lines = [x.strip() for x in text.splitlines()]
    assert "Infekt im November <39 °C> & Tee" in lines and "Neues Medikament seit Mai" in lines
    doc.close()
    doc = _open(report_pdf.render(data, "de", " \n ", True), tmp_path)
    text = _texts(doc)[0]
    assert doc.pageCount() == pages and "Notizen" in text and "Eigene Angaben" not in text


def test_the_blank_lines_are_drawn(qapp):
    from PyQt6.QtGui import QImage, QPainter
    paper = QImage(500, 700, QImage.Format.Format_Grayscale8)
    paper.fill(255)
    lines = report_pdf._BlankLines(500)
    painter = QPainter(paper)
    lines.drawContents(painter)
    painter.end()
    column = [paper.pixelColor(250, y).red() < 200 for y in range(700)]
    assert sum(b and not a for a, b in zip(column, column[1:])) == lines.COUNT and lines.size().height() < 700


def test_notes_that_do_not_fit_on_the_cover_get_a_page(qapp, data, tmp_path):
    pages = _open(report_pdf.render(data, "de"), tmp_path).pageCount()
    longest = "\n".join(["w" * 49] * report_pdf.NOTES_LINES)
    data["no_data"] = [m["label"] for m in report.METRICS] * 6
    texts = _texts(_open(report_pdf.render(data, "de", longest, True), tmp_path))
    assert len(texts) == pages + 1 and "Notizen" not in texts[0] and texts[1].count("w" * 49) == report_pdf.NOTES_LINES


def test_blank_lines_always_have_the_heading_on_their_page(qapp, data):
    """From an almost empty to a full cover: text and lines together, moved apart, or both on the next page."""
    from PyQt6.QtCore import QBuffer, QIODevice
    from PyQt6.QtGui import QPdfWriter
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    writer = QPdfWriter(buffer)
    writer.setResolution(report_pdf._RESOLUTION)
    cover = report_pdf._document(report_pdf.cover_html(data, "de"), writer).size().height()
    seen = set()
    for notes in ("", NOTE):
        for extra in range(20, 1500, 40):
            sheets = report_pdf._cover(data, "de", writer, cover + extra, notes, True)
            seen.add((notes, len(sheets), len(sheets[0])))
            page = next(s for s in sheets if any(isinstance(b, report_pdf._BlankLines) for _, b in s))
            place = [isinstance(b, report_pdf._BlankLines) for _, b in page].index(True)
            assert place > 0 and "Notizen" in page[place - 1][1].toPlainText()
            assert all(a[0] + a[1].size().height() <= b[0] for a, b in zip(page, page[1:]))
            if extra > 700:
                assert page[-1][0] + page[-1][1].size().height() <= cover + extra
    assert seen == {("", 1, 3), ("", 2, 1), (NOTE, 1, 3), (NOTE, 2, 2), (NOTE, 2, 1)}


def test_the_limits_of_the_notes(qapp, data):
    chars, lines = report_pdf.NOTES_CHARS, report_pdf.NOTES_LINES
    assert report_pdf.notes_fit("x" * chars + "  \n\n") and not report_pdf.notes_fit("x" * (chars + 1))
    assert report_pdf.notes_fit("\n".join("x" * lines)) and not report_pdf.notes_fit("\n".join("x" * (lines + 1)))
    with pytest.raises(ValueError, match="notes"):
        report_pdf.render(data, "en", "x" * (chars + 1))


def test_labels_are_escaped(qapp, data, tmp_path):
    data["pages"][0]["metrics"][0]["label"] = {"en": "<b>A & B</b>", "de": "x"}
    assert any("<b>A & B</b>" in " ".join(x.split()) for x in _texts(_open(report_pdf.render(data, "en"), tmp_path)))


def test_the_pdf_is_made_in_a_worker_thread(qapp, data, tmp_path):
    result = []
    thread = threading.Thread(target=lambda: result.append(report_pdf.render(data, "de")))
    thread.start()
    thread.join(60)
    assert result and _open(result[0], tmp_path).pageCount() > 5


def test_a_second_report_of_the_day_gets_a_number(qapp, data, tmp_path):
    paths = [report_pdf.write(data, "en", tmp_path) for _ in range(3)]
    folder = tmp_path / "doctor-report" / "2026-12-30"
    assert paths == [folder / f"report_2026-12-30{n}.pdf" for n in ("", "_2", "_3")]
    assert sorted(folder.iterdir()) == sorted(paths)                       # no temporary file is left


def test_a_failed_write_leaves_nothing_behind(qapp, data, tmp_path, monkeypatch):
    first = report_pdf.write(data, "en", tmp_path)
    before = first.read_bytes()

    def no_replace(*args, **kwargs):
        raise PermissionError("locked")

    monkeypatch.setattr(report_pdf.aio.os, "replace", no_replace)
    with pytest.raises(PermissionError):
        report_pdf.write(data, "en", tmp_path)
    assert list(first.parent.iterdir()) == [first] and first.read_bytes() == before


# ══════════════════════════════════════════════════════════════════════════════
#  Part 3: the dialog, the data folder and the run
# ══════════════════════════════════════════════════════════════════════════════

@pytest.fixture
def popup(monkeypatch):
    """The popup module; the flat names it imports at run time are the modules of this test."""
    import sys

    from app.popups import health_summary
    monkeypatch.setitem(sys.modules, "health_summary_report", report)
    monkeypatch.setitem(sys.modules, "report_pdf", report_pdf)
    return health_summary


@pytest.fixture
def panel(qtbot, archive):
    """A small window with what the popup uses of the real app and its panels."""
    from types import SimpleNamespace

    from PyQt6.QtWidgets import QPushButton, QWidget

    class App(QWidget):
        BG, BG2, BG3, ACCENT, ACCENT2 = "#12101f", "#1a1729", "#231f38", "#a259f7", "#6e3fcf"
        TEXT, TEXT2, YELLOW = "#eaeaea", "#a0a0b0", "#f5a623"

        def __init__(self):
            super().__init__()
            self._timer_active = self._ctx_running = self.collector = False
            self._panel_archive = SimpleNamespace(_mirror_running=False, _silo_running=False)
            self.base_dir = str(cfg.BASE_DIR)
            self._panel_settings = SimpleNamespace(_collect_settings=lambda: {"base_dir": self.base_dir})
            self.lines, self.queue = [], []

        def _is_running(self):
            return self.collector

        def _log(self, text):
            assert threading.current_thread() is threading.main_thread(), "the log window was touched from the worker thread"
            self.lines.append(text)

        def _dispatch(self, fn, *args):
            self.queue.append(lambda: fn(*args))

        def _log_bg(self, text):
            self._dispatch(self._log, text)

        def run_queue(self):
            while self.queue:
                self.queue.pop(0)()

    app = App()
    qtbot.addWidget(app)
    return SimpleNamespace(_app=app, _health_summary_btn=QPushButton(app))


@pytest.fixture
def boxes(popup, monkeypatch):
    """Message boxes are collected, not shown."""
    texts = []
    monkeypatch.setattr(popup.QMessageBox, "warning", lambda parent, title, text: texts.append(text))
    return texts


BLOCKERS = {
    "timer": (lambda a: setattr(a, "_timer_active", True), "Stop the background timer first"),
    "sync": (lambda a: setattr(a, "collector", True), "sync is running"),
    "context": (lambda a: setattr(a, "_ctx_running", True), "context download is running"),
    "mirror": (lambda a: setattr(a._panel_archive, "_mirror_running", True), "mirror is running"),
    "silo": (lambda a: setattr(a._panel_archive, "_silo_running", True), "silo check or repair is running"),
}


@pytest.mark.parametrize("name", BLOCKERS)
def test_a_running_job_blocks_before_the_folder_is_touched(popup, panel, boxes, monkeypatch, name):
    block, text = BLOCKERS[name]
    block(panel._app)
    panel._app.base_dir = "D:/another/folder"
    monkeypatch.setattr(popup.archive_env, "apply_base_dir", lambda *_: pytest.fail("folder switched"))
    monkeypatch.setattr(popup, "HealthSummaryDialog", lambda *a, **k: pytest.fail("dialog opened"))
    popup.open_popup(panel)
    assert len(boxes) == 1 and text in boxes[0]


@pytest.mark.parametrize("name", BLOCKERS)
def test_a_job_that_began_while_the_dialog_was_open_blocks_the_start(popup, panel, boxes, monkeypatch, name):
    dialog = popup.HealthSummaryDialog(panel._app, report.available_metrics(), report.COUNT_LIMITS, report_pdf.LANGUAGES)
    BLOCKERS[name][0](panel._app)
    monkeypatch.setattr(popup.threading, "Thread", lambda **k: pytest.fail("thread started"))
    popup._start(panel, dialog, panel._app.base_dir)
    assert BLOCKERS[name][1] in boxes[0] and dialog.result() == 0 and panel._health_summary_btn.isEnabled()


def test_the_folder_is_only_switched_when_it_is_another_one(popup, archive, monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(popup.archive_env, "apply_base_dir", calls.append)
    same = str(cfg.BASE_DIR)
    for text in (same, same.upper(), same.replace("\\", "/"), same + "\\", same + "\\x\\.."):
        popup.use_folder(text)
    assert calls == []
    popup.use_folder(str(tmp_path / "other"))
    assert calls == [str(tmp_path / "other")]


def test_no_folder_in_the_settings(popup, panel, boxes, monkeypatch):
    monkeypatch.setattr(popup, "HealthSummaryDialog", lambda *a, **k: pytest.fail("dialog opened"))
    panel._app.base_dir = "  "
    popup.open_popup(panel)
    assert len(boxes) == 1 and "data folder" in boxes[0]
    with pytest.raises(ValueError):
        popup.use_folder(" ")


def _dialog(popup, panel, metrics=None):
    return popup.HealthSummaryDialog(panel._app, metrics or [dict(m, enabled=True) for m in report.METRICS],
                                     report.COUNT_LIMITS, report_pdf.LANGUAGES, TODAY)


def test_the_first_selection(popup, panel):
    levels, fields, language = _dialog(popup, panel).selection()
    assert levels == {"year": True, "months": 6} and language == "en"
    assert fields == [m["field"] for m in report.METRICS if m["preselected"]]
    assert set(popup.LEVEL_TEXTS) == set(report.LEVELS)
    assert {m["group"] for m in report.METRICS} == set(popup.GROUP_TEXTS)


def test_the_selection_fits_the_report(popup, panel):
    dialog = _dialog(popup, panel)
    for box in dialog.levels.values():
        box.setChecked(True)
    for level, spin in dialog.counts.items():
        spin.setValue(99)
        assert spin.value() == report.COUNT_LIMITS[level][1]
    dialog.language.setCurrentIndex(1)
    levels, _, language = dialog.selection()
    assert language == "de" and [p["level"] for p in report.plan_periods(levels, TODAY)] == list(report.LEVELS)


def test_the_button_is_locked_without_a_selection(popup, panel):
    dialog = _dialog(popup, panel)
    assert dialog.create.isEnabled() and dialog.hint.text() == ""
    chosen = [b for b in dialog.levels.values() if b.isChecked()]
    for box in chosen:
        box.setChecked(False)
    assert not dialog.create.isEnabled() and "period" in dialog.hint.text()
    chosen[0].setChecked(True)
    assert dialog.create.isEnabled()
    for box in dialog.metrics.values():
        box.setChecked(False)
    assert not dialog.create.isEnabled() and "value" in dialog.hint.text()


def test_the_free_period(popup, panel):
    from PyQt6.QtCore import QDate
    dialog = _dialog(popup, panel)
    assert not dialog.date_from.isEnabled()
    dialog.levels["custom"].setChecked(True)
    assert dialog.date_from.isEnabled() and dialog.create.isEnabled() and dialog.hint.text() == ""
    dialog.date_to.setDate(QDate(2026, 12, 31))
    assert dialog.create.isEnabled() and "2026-12-29" in dialog.hint.text()
    dialog.date_from.setDate(QDate(2026, 12, 30))                        # begins today: no day is left
    assert not dialog.create.isEnabled()
    dialog.date_from.setDate(QDate(2026, 12, 20))
    dialog.date_to.setDate(QDate(2026, 12, 19))
    assert not dialog.create.isEnabled() and "backwards" in dialog.hint.text()


def test_a_metric_that_is_not_enabled_is_greyed(popup, panel):
    metrics = [dict(m, enabled=m["field"] not in ("resting_heart_rate", "body_weight")) for m in report.METRICS]
    dialog = _dialog(popup, panel, metrics)
    box = dialog.metrics["resting_heart_rate"]
    assert not box.isEnabled() and not box.isChecked() and "not enabled" in box.text() and "API capability" in box.toolTip()
    assert "resting_heart_rate" not in dialog.selection()[1]


def _make(popup, app, fields=("resting_heart_rate",), levels=None):
    path = popup.make_report(app, app.base_dir, levels or {"weeks": 2}, list(fields), "en", TODAY)
    app.run_queue()
    return path


def test_the_report_is_written(popup, panel, archive):
    archive.fill(date(2026, 12, 1), YESTERDAY, rhr=50)
    path = _make(popup, panel._app)
    assert path == cfg.BASE_DIR / "dashboards" / "doctor-report" / "2026-12-30" / "report_2026-12-30.pdf"
    assert path.read_bytes().startswith(b"%PDF") and str(path) in panel._app.lines[-1]


def test_a_folder_changed_during_the_reading_gives_no_pdf(popup, panel, archive, monkeypatch, tmp_path):
    archive.fill(date(2026, 12, 1), YESTERDAY, rhr=50)
    base, build = cfg.BASE_DIR, report.build

    def build_and_switch(*args, **kwargs):
        data = build(*args, **kwargs)
        monkeypatch.setattr(cfg, "BASE_DIR", tmp_path / "other")
        return data

    monkeypatch.setattr(report, "build", build_and_switch)
    assert _make(popup, panel._app) is None
    assert "data folder was changed" in panel._app.lines[-1]
    assert not (base / "dashboards").exists() and not (tmp_path / "other").exists()


def test_a_folder_changed_before_the_reading_reads_nothing(popup, panel, archive, monkeypatch, tmp_path):
    monkeypatch.setattr(cfg, "BASE_DIR", tmp_path / "other")
    monkeypatch.setattr(report, "build", lambda *a, **k: pytest.fail("read from the wrong folder"))
    assert _make(popup, panel._app) is None


def test_no_values_and_unexpected_errors_are_one_line(popup, panel, archive, monkeypatch):
    assert _make(popup, panel._app) is None
    assert "no values" in panel._app.lines[-1]
    archive.fill(date(2026, 12, 1), YESTERDAY, rhr=50)

    def full_disk(*args):
        raise OSError("disk full")

    monkeypatch.setattr(report_pdf, "write", full_disk)
    assert _make(popup, panel._app) is None
    assert "OSError: disk full" in panel._app.lines[-1] and str(cfg.BASE_DIR / "dashboards" / "doctor-report") in panel._app.lines[-1]


def test_a_damaged_day_file_is_named_once(popup, panel, archive):
    archive.fill(date(2026, 12, 1), YESTERDAY, rhr=50, sleep=7.0)
    archive.path(date(2026, 12, 21)).write_bytes(b"{\"date\": \"\xfc\"}")
    assert _make(popup, panel._app, ("resting_heart_rate", "sleep_duration"))
    assert sum("2026-12-21" in line for line in panel._app.lines) == 1


def test_only_some_warnings_are_listed(popup, panel):
    popup._log_warnings(panel._app, [f"w{i}" for i in range(popup.MAX_WARNINGS + 5)])
    panel._app.run_queue()
    assert len(panel._app.lines) == popup.MAX_WARNINGS + 1 and "and 5 more" in panel._app.lines[-1]


def test_the_notes_in_the_dialog(popup, panel):
    dialog = _dialog(popup, panel)
    assert dialog.notes() == ("", True) and dialog.create.isEnabled()
    dialog.note_text.setPlainText("x" * (report_pdf.NOTES_CHARS + 1))
    assert not dialog.create.isEnabled() and "notes are too long" in dialog.hint.text()
    dialog.note_text.setPlainText(NOTE)
    dialog.note_lines.setChecked(False)
    assert dialog.create.isEnabled() and dialog.hint.text() == "" and dialog.notes() == (NOTE, False)


def test_the_notes_reach_the_pdf_but_never_the_log(popup, panel, archive, monkeypatch, tmp_path):
    archive.fill(date(2026, 12, 1), YESTERDAY, rhr=50)
    path = popup.make_report(panel._app, panel._app.base_dir, {"weeks": 2}, ["resting_heart_rate"], "de", TODAY, NOTE, True)
    assert "Neues Medikament seit Mai" in _texts(_open(path.read_bytes(), tmp_path))[0]

    def full_disk(*args):
        raise OSError("disk full")

    monkeypatch.setattr(report_pdf, "render", full_disk)
    assert popup.make_report(panel._app, panel._app.base_dir, {"weeks": 2}, ["resting_heart_rate"], "de", TODAY, NOTE, True) is None
    panel._app.run_queue()
    assert not any("Medikament" in line or "Infekt" in line for line in panel._app.lines)


def test_the_notes_survive_a_run_but_not_another_folder(popup, panel, boxes, monkeypatch, tmp_path):
    handed = []
    monkeypatch.setattr(popup, "make_report", lambda *a: handed.append(a[-2:]))
    dialog = _dialog(popup, panel)
    dialog.note_text.setPlainText(NOTE)
    threads = []
    real = popup.threading.Thread
    monkeypatch.setattr(popup.threading, "Thread", lambda **k: threads.append(real(**k)) or threads[-1])
    popup._start(panel, dialog, panel._app.base_dir)
    threads[0].join(30)
    assert handed == [(NOTE, True)]
    shown = []
    monkeypatch.setattr(popup.HealthSummaryDialog, "exec", lambda self: shown.append(self.notes()[0]))
    monkeypatch.setattr(popup.archive_env, "apply_base_dir", lambda *_: None)
    popup.open_popup(panel)
    panel._app.base_dir = str(tmp_path / "another person")
    popup.open_popup(panel)
    assert shown == [NOTE, ""]


def _start_and_wait(popup, panel, qtbot, monkeypatch):
    threads = []
    real = popup.threading.Thread

    def make(**kwargs):
        threads.append(real(**kwargs))
        return threads[-1]

    monkeypatch.setattr(popup.threading, "Thread", make)
    dialog = _dialog(popup, panel)
    popup._start(panel, dialog, panel._app.base_dir)
    assert dialog.result() == 1 and not panel._health_summary_btn.isEnabled()
    threads[0].join(60)
    assert not threads[0].is_alive() and not panel._health_summary_btn.isEnabled()     # freed on the main thread only
    panel._app.run_queue()


def test_the_run_in_the_thread(popup, panel, archive, qtbot, monkeypatch):
    archive.fill(date(2025, 12, 1), YESTERDAY, rhr=50)
    opened = []
    monkeypatch.setattr(popup.os, "startfile", opened.append, raising=False)
    _start_and_wait(popup, panel, qtbot, monkeypatch)
    assert panel._health_summary_btn.isEnabled()
    assert len(opened) == 1 and len(list(Path(opened[0]).iterdir())) == 1


def test_the_button_is_free_again_after_an_error(popup, panel, archive, qtbot, monkeypatch):
    monkeypatch.setattr(popup, "make_report", lambda *a: (_ for _ in ()).throw(RuntimeError("unexpected")))
    monkeypatch.setattr(popup.threading, "excepthook", lambda *a: None)
    monkeypatch.setattr(popup.os, "startfile", lambda *_: pytest.fail("folder opened"), raising=False)
    _start_and_wait(popup, panel, qtbot, monkeypatch)
    assert panel._health_summary_btn.isEnabled()


def test_open_popup_shows_the_dialog_and_leaves_the_folder_alone(popup, panel, boxes, monkeypatch):
    shown = []
    monkeypatch.setattr(popup.HealthSummaryDialog, "exec", lambda self: shown.append(self.selection()))
    monkeypatch.setattr(popup.archive_env, "apply_base_dir", lambda *_: pytest.fail("folder switched"))
    popup.open_popup(panel)
    assert len(shown) == 1 and boxes == [] and panel._app.lines == []


def test_the_button_of_the_panel_calls_the_popup(monkeypatch):
    from types import SimpleNamespace

    from app import panel_outputs
    called = []
    monkeypatch.setattr(panel_outputs.health_summary, "open_popup", called.append)
    me = SimpleNamespace()
    panel_outputs.PanelOutputs._open_health_summary_popup(me)
    assert called == [me]


def test_a_new_folder_is_switched_once_and_before_the_metrics_are_listed(popup, panel, boxes, monkeypatch, tmp_path):
    """The list of metrics reads the capability settings of the current folder, so the order matters."""
    order = []
    panel._app.base_dir = str(tmp_path / "other")
    monkeypatch.setattr(popup.archive_env, "apply_base_dir", lambda text: order.append(text))
    real = report.available_metrics
    monkeypatch.setattr(report, "available_metrics", lambda: order.append("metrics") or real())
    monkeypatch.setattr(popup.HealthSummaryDialog, "exec", lambda self: order.append("dialog"))
    popup.open_popup(panel)
    assert order == [str(tmp_path / "other"), "metrics", "dialog"] and panel._app.lines == []


def test_only_damaged_days_name_the_reason_and_not_just_no_values(popup, panel, archive):
    for number in range(1, 4):
        archive.path(date(2026, 12, 20 + number)).write_bytes(b"{\"date\": \"\xfc\"}")
    assert _make(popup, panel._app) is None
    assert sum("could not read" in line for line in panel._app.lines) == 3 and "no values" in panel._app.lines[-1]


def test_an_unreadable_field_is_named_with_its_reason(popup, panel, archive, monkeypatch):
    archive.fill(date(2026, 12, 1), YESTERDAY, rhr=50, sleep=7.0)
    real = report.health_get
    monkeypatch.setattr(report, "health_get", lambda field, *a, **k:
                        {"garmin": {"values": [], "error": "broken index"}} if field == "sleep_duration" else real(field, *a, **k))
    assert _make(popup, panel._app, ("resting_heart_rate", "sleep_duration"))
    assert any("Sleep duration could not be read: broken index" in line for line in panel._app.lines)


def test_an_unexpected_error_does_not_swallow_the_warnings(popup, panel, archive, monkeypatch):
    archive.fill(date(2026, 12, 1), YESTERDAY, rhr=50, sleep=7.0)
    archive.path(date(2026, 12, 21)).write_bytes(b"{\"date\": \"\xfc\"}")
    real = report.health_get

    def broken(field, *args, **kwargs):
        if field == "sleep_duration":
            raise RuntimeError("unexpected")
        return real(field, *args, **kwargs)

    monkeypatch.setattr(report, "health_get", broken)
    assert _make(popup, panel._app, ("resting_heart_rate", "sleep_duration")) is None
    assert any("2026-12-21" in line for line in panel._app.lines) and "RuntimeError: unexpected" in panel._app.lines[-1]
