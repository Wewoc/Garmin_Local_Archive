#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
health_summary_report.py

The numbers of the Health Summary PDF: periods, values, key figures. Pure calculation, no LLM.

Deliberately does NOT match the *_dash.py naming convention (like custom_dash_builder.py): the
report must never be picked up by dash_runner.scan(). It needs several periods in one run, and the
Daily Sync, which builds every format of every dashboard, must not create it every day.

Flow:  app/popups/health_summary.py  ->  build() here  ->  layouts/report_pdf.py

Rules:
- No direct file access: values come from health_map.get() only, one call per field over the whole span.
- No Qt, no file is written, no text for the page except the names and units of the metrics.
- A missing value stays missing: never 0, never estimated. The caller shows a dash for None.
- Rounding is a matter of the output; everything here is unrounded.
- The broker reports a damaged day file through logging only, and nobody listens to that in the app.
  build() collects these warnings for the time of the reading and returns them ("warnings").
"""

import logging
import math
import sys
import threading
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from maps.health_map import get as health_get, list_fields as health_list_fields

# ══════════════════════════════════════════════════════════════════════════════
#  Rules of the calculation
# ══════════════════════════════════════════════════════════════════════════════

ARCHIVE_READ_FROM   = date(2010, 1, 1)   # "Entire archive" is read from here; the first day with a value is its start
BASELINE_DAYS       = 90                 # personal baseline: the days before the period
BASELINE_MIN_VALUES = 14
TREND_MIN_DAYS      = 28                 # no trend for a shorter period
COMPARE_MIN_VALUES  = 4                  # "vs. baseline" needs this many days with a value (a chosen single day: 1)
YEAR_DAYS           = 365
CHART_MIN_DAYS      = 7                  # no chart for a shorter period
CHART_BLOCKS        = ((100, 1), (1100, 7))   # (up to so many days, days of a point); longer periods: CHART_LONG_BLOCK
CHART_LONG_BLOCK    = 30
RECENT_DAYS         = 30                 # "last 30 days" beside a chart, only for a period of at least RECENT_MIN_DAYS
RECENT_MIN_DAYS     = 45
USUAL_SHARE         = 0.8                # "usual range" of a chart: the middle 80 % of the daily values
USUAL_MIN_VALUES    = 14

# level -> (default X, highest X) of the levels with several rows
COUNT_LIMITS = {"quarters": (4, 8), "months": (6, 12), "weeks": (8, 13)}
LEVELS       = ("archive", "year", "quarters", "months", "weeks", "day", "custom")   # also the order of the pages

# ══════════════════════════════════════════════════════════════════════════════
#  Metrics
# ══════════════════════════════════════════════════════════════════════════════


def _metric(field, group, en, de, unit_en, unit_de=None, *, decimals=1, scale=1.0, preselected=False, positive_only=False):
    return {"field": field, "group": group, "label": {"en": en, "de": de},
            "unit": {"en": unit_en, "de": unit_en if unit_de is None else unit_de},
            "decimals": decimals, "scale": scale, "preselected": preselected, "positive_only": positive_only}


# positive_only: a value of 0 or below is a day without a measurement (watch not worn), not a result.
# Intensity minutes are not in that list: 0 minutes is a real day.
METRICS = [
    _metric("resting_heart_rate", "heart", "Resting heart rate", "Ruhepuls", "bpm", "Schläge/min", preselected=True),
    _metric("hrv_last_night", "heart", "Heart rate variability (night)", "Herzfrequenzvariabilität (Nacht)", "ms", preselected=True),
    _metric("sleep_duration", "sleep", "Sleep duration", "Schlafdauer", "h", preselected=True, positive_only=True),
    _metric("sleep_deep_pct", "sleep", "Deep sleep", "Tiefschlaf", "%"),
    _metric("sleep_rem_pct", "sleep", "REM sleep", "REM-Schlaf", "%"),
    _metric("spo2_avg", "breathing", "Oxygen saturation (SpO2)", "Sauerstoffsättigung (SpO2)", "%", preselected=True),
    _metric("respiration_avg", "breathing", "Respiration", "Atmung", "breaths/min", "Atemzüge/min", preselected=True),
    _metric("stress_avg", "energy", "Stress (Garmin score)", "Stress (Garmin-Wert)", "0-100", positive_only=True),
    _metric("body_battery_max", "energy", "Body Battery, highest of the day", "Body Battery, Höchstwert des Tages", "0-100"),
    _metric("steps_total", "activity", "Steps", "Schritte", "per day", "pro Tag", decimals=0, positive_only=True),
    _metric("intensity_min_moderate", "activity", "Moderate activity", "Mäßige Aktivität", "min per day", "min pro Tag"),
    _metric("intensity_min_vigorous", "activity", "Vigorous activity", "Intensive Aktivität", "min per day", "min pro Tag"),
    _metric("bp_high_systolic", "pressure", "Systolic pressure, highest of the day", "Systolischer Blutdruck, höchster des Tages", "mmHg"),
    _metric("bp_high_diastolic", "pressure", "Diastolic pressure, highest of the day", "Diastolischer Blutdruck, höchster des Tages", "mmHg"),
    _metric("bp_low_systolic", "pressure", "Systolic pressure, lowest of the day", "Systolischer Blutdruck, niedrigster des Tages", "mmHg"),
    _metric("bp_low_diastolic", "pressure", "Diastolic pressure, lowest of the day", "Diastolischer Blutdruck, niedrigster des Tages", "mmHg"),
    _metric("body_weight", "weight", "Weight", "Gewicht", "kg", scale=0.001),   # the archive holds grams
]
_BY_FIELD = {m["field"]: m for m in METRICS}


def available_metrics() -> list[dict]:
    """
    The metrics for the dialog, in order, each with "enabled": False when its optional endpoint is
    not enabled in the API capability settings. Reads the settings of the current data folder.
    """
    active = set(health_list_fields(active_only=True))
    return [dict(m, enabled=m["field"] in active) for m in METRICS]


# ══════════════════════════════════════════════════════════════════════════════
#  Errors: no report
# ══════════════════════════════════════════════════════════════════════════════

class ReportError(Exception):
    """No report can be made; the text is meant for the user. `warnings` are the broker's messages."""

    def __init__(self, text: str, warnings=()):
        super().__init__(text)
        self.warnings = list(warnings)


# ══════════════════════════════════════════════════════════════════════════════
#  Periods
# ══════════════════════════════════════════════════════════════════════════════

def _start_of(level: str, day: date) -> date:
    """First day of the calendar week (Monday), month or quarter that holds `day`."""
    if level == "weeks":
        return day - timedelta(days=day.weekday())
    if level == "months":
        return day.replace(day=1)
    return date(day.year, 3 * ((day.month - 1) // 3) + 1, 1)


def _calendar_rows(level: str, count: int, today: date) -> list[dict]:
    """
    `count` complete periods and, after them, the running one up to yesterday. On the first day of
    a period the running one has no day yet and is left out. Oldest first.
    """
    start = _start_of(level, today)
    rows = []
    if start < today:
        rows.append({"from": start, "to": today - timedelta(days=1), "kind": "running"})
    for _ in range(count):
        end = start - timedelta(days=1)
        start = _start_of(level, end)
        rows.append({"from": start, "to": end, "kind": "full"})
    return rows[::-1]


def cut_custom(date_from: date, date_to: date, today: date) -> tuple[date, date] | None:
    """The free period, its end cut to yesterday; None when no day is left or it runs backwards."""
    end = min(date_to, today - timedelta(days=1))
    return (date_from, end) if date_from <= end else None


def plan_periods(levels: dict, today: date) -> list[dict]:
    """
    The pages of the report without values: [{"level", "rows": [{"from", "to", "kind"}]}].

    levels: {level: setting} with the chosen levels only. The setting is X for quarters, months and
    weeks, (date_from, date_to) for "custom" and ignored for the others. The row of "archive" has
    from=None: its start is known only after the reading.
    Raises ValueError for no level, an unknown level, an X outside the limits or an empty free period.
    """
    unknown = set(levels) - set(LEVELS)
    if unknown or not levels:
        raise ValueError(f"unknown levels: {sorted(unknown)}" if unknown else "no level selected")
    yesterday = today - timedelta(days=1)
    pages = []
    for level in LEVELS:
        if level not in levels:
            continue
        setting = levels[level]
        if level == "archive":
            rows = [{"from": None, "to": yesterday, "kind": "archive"}]
        elif level == "year":
            rows = [{"from": yesterday - timedelta(days=YEAR_DAYS - 1), "to": yesterday, "kind": "year"}]
        elif level == "day":
            rows = [{"from": yesterday, "to": yesterday, "kind": "day"}]
        elif level == "custom":
            cut = cut_custom(setting[0], setting[1], today)
            if cut is None:
                raise ValueError("the free period has no day before today")
            rows = [{"from": cut[0], "to": cut[1], "kind": "custom"}]
        else:
            if type(setting) is not int or not 1 <= setting <= COUNT_LIMITS[level][1]:
                raise ValueError(f"{level}: X must be 1 to {COUNT_LIMITS[level][1]}, not {setting!r}")
            rows = _calendar_rows(level, setting, today)
        pages.append({"level": level, "rows": rows})
    return pages


# ══════════════════════════════════════════════════════════════════════════════
#  Values
# ══════════════════════════════════════════════════════════════════════════════

def clean_value(value, metric: dict) -> float | None:
    """The value of a day as a number in the unit of the report, or None when it counts as missing."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    if metric["positive_only"] and value <= 0:
        return None
    return value * metric["scale"]


class _WarningCollector(logging.Handler):
    """Collects the warnings of the maps package that this thread causes, each text once."""

    def __init__(self):
        super().__init__(logging.WARNING)
        self._thread = threading.get_ident()
        self.texts: dict[str, None] = {}

    def emit(self, record):
        if record.thread == self._thread:
            self.texts.setdefault(record.getMessage())

    def __enter__(self):
        logging.getLogger("maps").addHandler(self)
        return self

    def __exit__(self, *exc):
        logging.getLogger("maps").removeHandler(self)
        return False


def _read(metric: dict, start: date, end: date) -> tuple[dict, str | None]:
    """({day: value}, error) of one field. The broker does not raise: a failure is its "error" text."""
    answer = health_get(metric["field"], start.isoformat(), end.isoformat(), resolution="daily").get("garmin")
    if answer is None:
        return {}, "unknown field"
    if answer.get("error"):
        return {}, str(answer["error"])
    values = {}
    for entry in answer["values"]:
        value = clean_value(entry["value"], metric)
        if value is not None:
            values[date.fromisoformat(entry["date"])] = value
    return values, None


# ══════════════════════════════════════════════════════════════════════════════
#  Key figures
# ══════════════════════════════════════════════════════════════════════════════

def _mean(numbers: list[float]) -> float:
    """Not statistics.fmean: the standard EXE (T2) only holds the standard modules the program itself imports."""
    return math.fsum(numbers) / len(numbers)


def _window(values: dict, start: date, days: int) -> list[float]:
    return [values[day] for i in range(days) if (day := start + timedelta(days=i)) in values]


def key_figures(values: dict, row: dict) -> dict:
    """
    The key figures of one metric in one period: days, with_data, mean, low, high, trend,
    vs_baseline, sparse. None where there is nothing to show.

    trend:       mean of the second half minus mean of the first half of the days (the middle day of
                 an odd number belongs to neither); from TREND_MIN_DAYS days on, and only when each
                 half has values for at least half of its days.
    vs_baseline: mean minus the mean of the BASELINE_DAYS days before the period (at least
                 BASELINE_MIN_VALUES values there); from COMPARE_MIN_VALUES values on. A chosen
                 single day ("day", or a free period of one day) is compared as it is.
    sparse:      fewer than half of the days have a value.
    """
    start, kind = row["from"], row["kind"]
    days = (row["to"] - start).days + 1
    found = _window(values, start, days)
    figures = {"from": start, "to": row["to"], "kind": kind, "days": days, "with_data": len(found),
               "mean": None, "low": None, "high": None, "trend": None, "vs_baseline": None,
               "sparse": len(found) * 2 < days}
    if not found:
        return figures
    figures.update(mean=_mean(found), low=min(found), high=max(found))

    if days >= TREND_MIN_DAYS:
        half = days // 2
        first = _window(values, start, half)
        second = _window(values, row["to"] - timedelta(days=half - 1), half)
        if len(first) * 2 >= half and len(second) * 2 >= half:
            figures["trend"] = _mean(second) - _mean(first)

    single_day = days == 1 and kind in ("day", "custom")
    if kind != "archive" and (single_day or len(found) >= COMPARE_MIN_VALUES):
        before = _window(values, start - timedelta(days=BASELINE_DAYS), BASELINE_DAYS)
        if len(before) >= BASELINE_MIN_VALUES:
            figures["vs_baseline"] = figures["mean"] - _mean(before)
    return figures


def _quantile(ordered: list[float], share: float) -> float:
    """The value below which `share` of the sorted numbers lie, interpolated between two neighbours."""
    position = share * (len(ordered) - 1)
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def chart_figures(values: dict, start: date, end: date, current: bool = True) -> dict:
    """
    What a chart shows of one metric between two days; a level with several rows has one chart over all of them.

    from, to, days, with_data: the period and its days.
    block:    days of one point: single days for a short period, means of 7 or 30 days for a longer one.
    points:   [{"from", "to", "mean"}], the last one ends on `end`, the first one also holds the days left
              over; mean None for a point without a value.
    usual:    (low, high), the middle USUAL_SHARE of the daily values; None below USUAL_MIN_VALUES.
    baseline: mean of the BASELINE_DAYS days before `start`; None below BASELINE_MIN_VALUES.
    recent:   mean of the last RECENT_DAYS days; None below COMPARE_MIN_VALUES.
    mean:     mean of the whole period. Either this one or `recent` stands beside the chart, see "beside".
    beside:   "recent" for a period of at least RECENT_MIN_DAYS that ends now (current), otherwise "mean".
    """
    days = (end - start).days + 1
    block = next((size for limit, size in CHART_BLOCKS if days <= limit), CHART_LONG_BLOCK)
    points, first = [], start
    for left in range(days // block - 1, -1, -1):
        last = end - timedelta(days=left * block)
        found = _window(values, first, (last - first).days + 1)
        points.append({"from": first, "to": last, "mean": _mean(found) if found else None})
        first = last + timedelta(days=1)
    daily = sorted(_window(values, start, days))
    edge = (1 - USUAL_SHARE) / 2
    before = _window(values, start - timedelta(days=BASELINE_DAYS), BASELINE_DAYS)
    recent = _window(values, end - timedelta(days=RECENT_DAYS - 1), RECENT_DAYS)
    return {"from": start, "to": end, "days": days, "with_data": len(daily), "block": block, "points": points,
            "usual": (_quantile(daily, edge), _quantile(daily, 1 - edge)) if len(daily) >= USUAL_MIN_VALUES else None,
            "baseline": _mean(before) if len(before) >= BASELINE_MIN_VALUES else None,
            "recent": _mean(recent) if len(recent) >= COMPARE_MIN_VALUES else None,
            "mean": _mean(daily) if daily else None,
            "beside": "recent" if current and days >= RECENT_MIN_DAYS else "mean"}


# ══════════════════════════════════════════════════════════════════════════════
#  Public interface
# ══════════════════════════════════════════════════════════════════════════════

def build(levels: dict, fields: list[str], today: date | None = None, progress=None) -> dict:
    """
    Read the values and calculate the report.

    Args:
        levels:   the chosen levels, see plan_periods().
        fields:   the chosen metrics (field names of METRICS), in any order.
        today:    the day of the report (default: today). No day after yesterday is in it.
        progress: called with (number, total, English label) before each field is read.

    Returns a neutral dict for the layout:
        {"created": date, "from": date, "to": date, "archive_start": date|None,
         "pages": [{"level", "metrics": [{"field", "label", "unit", "decimals", "rows": [key_figures()],
                                          "chart": chart_figures()|None}]}],   # None: period too short
         "no_data": [label, ...],      # chosen, but without a value in any period of the report
         "unreadable": [label, ...],   # the broker reported an error for the whole field
         "warnings": [str, ...]}       # unreadable fields with the reason, damaged day files; for the log
        A metric without a value in any period of the whole report is in no page.

    Raises ValueError for a wrong selection and ReportError when there is nothing to report.
    """
    today = today or date.today()
    pages = plan_periods(levels, today)
    unknown = [f for f in fields if f not in _BY_FIELD]
    if unknown or not fields:
        raise ValueError(f"unknown metrics: {unknown}" if unknown else "no metric selected")
    metrics = [m for m in METRICS if m["field"] in set(fields)]

    starts = [row["from"] for page in pages for row in page["rows"] if row["from"]]
    read_from = min([s - timedelta(days=BASELINE_DAYS) for s in starts] + ([ARCHIVE_READ_FROM] if "archive" in levels else []))
    read_to = today - timedelta(days=1)

    values, errors = {}, {}
    with _WarningCollector() as collector:
        for number, metric in enumerate(metrics, start=1):
            if progress:
                progress(number, len(metrics), metric["label"]["en"])
            try:
                values[metric["field"]], error = _read(metric, read_from, read_to)
            except Exception as exc:      # not expected: the warnings so far must not get lost with it
                raise ReportError(f"{metric['label']['en']}: {type(exc).__name__}: {exc}", list(collector.texts)) from exc
            if error:
                errors[metric["field"]] = error
    warnings = list(collector.texts)

    if len(errors) == len(metrics):
        raise ReportError("None of the selected metrics could be read: " + "; ".join(sorted(set(errors.values()))), warnings)

    # A field that could not be read at all: the cover names it, the log also gets the reason.
    warnings = [f"{m['label']['en']} could not be read: {errors[m['field']]}" for m in metrics if m["field"] in errors] + warnings

    # The start of the archive is the first day with a value of one of the chosen metrics.
    first_days = [min(v) for v in values.values() if v]
    archive_start = min(first_days) if "archive" in levels and first_days else None
    for page in pages:
        for row in page["rows"]:
            if row["kind"] == "archive":
                row["from"] = archive_start
    if not first_days:
        raise ReportError("The archive has no values for the selected metrics.", warnings)

    figures = {m["field"]: [[key_figures(values[m["field"]], row) for row in page["rows"]] for page in pages] for m in metrics}
    shown = [m for m in metrics if any(row["with_data"] for rows in figures[m["field"]] for row in rows)]
    if not shown:
        raise ReportError("The selected periods have no values for the selected metrics.", warnings)

    def chart(metric, page):
        first, last = page["rows"][0]["from"], page["rows"][-1]["to"]
        if (last - first).days + 1 < CHART_MIN_DAYS:
            return None
        return chart_figures(values[metric["field"]], first, last, current=page["level"] != "custom")

    return {
        "created": today,
        "from": min(row["from"] for page in pages for row in page["rows"]),
        "to": max(row["to"] for page in pages for row in page["rows"]),
        "archive_start": archive_start,
        "pages": [{"level": page["level"],
                   "metrics": [{"field": m["field"], "label": m["label"], "unit": m["unit"], "decimals": m["decimals"],
                                "rows": figures[m["field"]][i], "chart": chart(m, page)} for m in shown]}
                  for i, page in enumerate(pages)],
        "no_data": [m["label"] for m in metrics if m not in shown and m["field"] not in errors],
        "unreadable": [m["label"] for m in metrics if m["field"] in errors],
        "warnings": warnings,
    }
