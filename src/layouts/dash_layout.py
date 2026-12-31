#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
dash_layout.py

Passive resource — no active coordination.
Provides shared design tokens, metric metadata, disclaimer, and footer
used by all plotters regardless of output format.

Rules:
- No logic, no file I/O beyond the theme import below, never a network or
  disk access.
- Called exclusively by plotters in layouts/ — never by specialists.
"""

import theme

# ══════════════════════════════════════════════════════════════════════════════
#  Metric metadata — label, unit, and color tokens per field
#  Colors are format-neutral hex values — plotters apply them as needed.
# ══════════════════════════════════════════════════════════════════════════════

METRIC_META = {
    "heart_rate_series":   {"label": "Heart Rate",   "unit": "bpm",   "color": "#E85D24"},
    "stress_series":       {"label": "Stress",        "unit": "level", "color": "#1D9E75"},
    "spo2_series":         {"label": "SpO2",          "unit": "%",     "color": "#185FA5"},
    "body_battery_series": {"label": "Body Battery",  "unit": "level", "color": "#BA7517"},
    "respiration_series":  {"label": "Respiration",   "unit": "brpm",  "color": "#7F77DD"},
    "steps_series":        {"label": "Steps",         "unit": "steps", "color": "#4A90D9"},
    # daily fields
    "hrv_last_night":      {"label": "HRV Last Night","unit": "ms",   "color": "#5B8DB8"},
    "sleep_deep_pct":      {"label": "Deep Sleep",    "unit": "%",    "color": "#185FA5"},
    "sleep_light_pct":     {"label": "Light Sleep",   "unit": "%",    "color": "#7F77DD"},
    "sleep_rem_pct":       {"label": "REM",           "unit": "%",    "color": "#1D9E75"},
    "sleep_awake_pct":     {"label": "Awake",         "unit": "%",    "color": "#BA7517"},
    "resting_heart_rate":  {"label": "Resting HR",    "unit": "bpm",  "color": "#E85D24"},
    "spo2_avg":            {"label": "SpO2 Avg",      "unit": "%",    "color": "#185FA5"},
    "sleep_duration":      {"label": "Sleep",         "unit": "h",    "color": "#7F77DD"},
    "body_battery_max":    {"label": "Body Battery",  "unit": "level","color": "#BA7517"},
    "stress_avg":          {"label": "Stress Avg",    "unit": "level","color": "#1D9E75"},
    "vo2max":              {"label": "VO2max",        "unit": "",     "color": "#2E8B57"},
    # stress durations from the Garmin export (v1.7.6.1), seconds per day
    "stress_rest_duration":   {"label": "Stress Rest Time",   "unit": "s", "color": "#185FA5"},
    "stress_low_duration":    {"label": "Stress Low Time",    "unit": "s", "color": "#1D9E75"},
    "stress_medium_duration": {"label": "Stress Medium Time", "unit": "s", "color": "#BA7517"},
    "stress_high_duration":   {"label": "Stress High Time",   "unit": "s", "color": "#E85D24"},
    # context fields
    "temperature_max":     {"label": "Temp Max",      "unit": "°C",   "color": "#E85D24"},
    "temperature_min":     {"label": "Temp Min",      "unit": "°C",   "color": "#185FA5"},
    "precipitation":       {"label": "Precipitation", "unit": "mm",   "color": "#5B8DB8"},
    "wind_speed_max":      {"label": "Wind Max",      "unit": "km/h", "color": "#1D9E75"},
    "uv_index_max":        {"label": "UV Index",      "unit": "",     "color": "#BA7517"},
    "sunshine_duration":   {"label": "Sunshine",      "unit": "h",    "color": "#F5A623"},
}

# ══════════════════════════════════════════════════════════════════════════════
#  Excel color tokens — stripped hex (no #) for openpyxl
#  Header fill now follows the active app theme (theme.py) instead of a
#  fixed navy, so Excel exports match the chosen theme. Header font stays
#  fixed black — checked against all 5 built-in themes' accent colors,
#  black clears the WCAG-AA text contrast threshold (4.5:1) on every one
#  of them, theme.TEXT does not (it's tuned for text-on-dark-background,
#  not text-on-accent-fill). Border stays fixed neutral grey — a themed
#  border on a white sheet reads as visual noise regardless of theme.
# ══════════════════════════════════════════════════════════════════════════════

EXCEL_HEADER_COLOR  = theme.ACCENT_EXCEL   # theme accent — header fill
EXCEL_HEADER_FONT   = "000000"             # black — fixed, see note above
EXCEL_BORDER_COLOR  = "D0D0D0"             # light grey — cell border (fixed)

# Per-metric row fill colors (light tints, openpyxl format)
EXCEL_ROW_COLORS = {
    "heart_rate_series":   "FFE8CC",
    "stress_series":       "E8FFE8",
    "spo2_series":         "DDEEFF",
    "body_battery_series": "FFF8CC",
    "respiration_series":  "F0E8FF",
}

# ══════════════════════════════════════════════════════════════════════════════
#  Shared text
# ══════════════════════════════════════════════════════════════════════════════

DISCLAIMER = (
    "⚠️ Informational only — not medical advice. "
    "Reference ranges are general health guidelines based on published research "
    "(AHA, ACSM, Garmin/Firstbeat). "
    "Individual variation is normal. "
    "Consult a healthcare professional for medical decisions. "
    "Data from consumer wearables is indicative only — not medical-grade. "
    "Values may deviate significantly from clinical measurements. "
    "Data sourced from locally archived Garmin Connect data."
)

FOOTER = (
    "Generated locally · No data sent externally · "
    "<a href='https://github.com/Wewoc/Garmin_Local_Archive' "
    "style='color:#6ab0f5;text-decoration:none;'>"
    "github.com/Wewoc/Garmin_Local_Archive</a> · GNU GPL v3"
)

FOOTER_PLAIN = (
    "Generated locally · No data sent externally · "
    "github.com/Wewoc/Garmin_Local_Archive · GNU GPL v3"
)

# v1.6.5.6 — shown only on dashboards displaying intraday timestamps
# (heatmap, recovery_context, sleep, live). Not shown on explorer (no
# intraday tab) or any non-HTML output. See NOTES v1.6.5.6 / E6, E9.
TIME_BASIS_NOTE = (
    "🕒 Timestamps reflect the recording device's local time, not "
    "necessarily this screen's time zone. On the two annual clock-change "
    "days, the whole day uses the offset in effect at its start."
)


# ══════════════════════════════════════════════════════════════════════════════
#  Public getters
# ══════════════════════════════════════════════════════════════════════════════

def get_metric_meta(field: str) -> dict:
    """Return label, unit, color for a field. Empty dict if unknown."""
    return METRIC_META.get(field, {})


def get_excel_row_color(field: str) -> str:
    """Return openpyxl hex row fill color for a field. White if unknown."""
    return EXCEL_ROW_COLORS.get(field, "FFFFFF")


def any_value(values) -> bool:
    """True if at least one value is there. 0 is a value; None and "" are none."""
    return any(v is not None and v != "" for v in values)


def has_value(entry: dict) -> bool:
    """
    True if a field of a specialist dict has at least one value in the period: a daily field ("days") or a
    timeseries ("series"). 0 is a value, None is not. Renderers leave out a tab, sheet or chart without one.
    """
    points = entry.get("days") or entry.get("series") or []
    return any_value(p.get("value") for p in points)


def get_no_data_note(entries: list) -> str:
    """The line that names the left-out fields (plain text, not escaped), or "" when there are none."""
    labels = [e.get("label") or get_metric_meta(e.get("field", "")).get("label", e.get("field", ""))
              for e in entries]
    return f"No data in this period: {', '.join(labels)}" if labels else ""


# Columns of the Sleep table behind the date: (label, keys of a row). Order as shown, in HTML and Excel.
SLEEP_COLUMNS = (
    ("Sleep Phases", ("deep", "light", "rem", "awake")),
    ("Duration",     ("duration_h",)),
    ("Score",        ("score",)),
    ("Quality",      ("qualifier",)),
    ("Feedback",     ("feedback",)),
    ("HRV",          ("hrv",)),
    ("Body Battery", ("body_battery",)),
    ("HRV 7d \u00d8", ("hrv_7d_avg",)),
)


def empty_sleep_columns(rows: list) -> list:
    """The labels of SLEEP_COLUMNS that have no value in any row."""
    return [label for label, keys in SLEEP_COLUMNS
            if not any_value(row.get(k) for row in rows for k in keys)]


# Curves of the day view (Sleep, Explorer, Recovery Context "Day Detail"): key in a day, name.
DAY_CURVES = (("heart_rate", "Heart Rate"), ("stress", "Stress"),
              ("body_battery", "Body Battery"), ("respiration", "Respiration"))


def empty_day_curves(intraday: dict) -> list:
    """Names of the curves without a value on any day of {date: {key: series}}; all of them when there are no days."""
    days = (intraday or {}).values()
    return [label for key, label in DAY_CURVES
            if not any_value(p.get("value") for day in days for p in day.get(key) or [])]


def get_disclaimer() -> str:
    return DISCLAIMER


def get_footer(html: bool = True) -> str:
    """Return footer text. html=True includes anchor tag, html=False plain text."""
    return FOOTER if html else FOOTER_PLAIN


def get_time_basis_note() -> str:
    """Return the intraday time-basis note (v1.6.5.6, E6). Plain string,
    no markup — callers wrap it as needed (see build_header())."""
    return TIME_BASIS_NOTE
