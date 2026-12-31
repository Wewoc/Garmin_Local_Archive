#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
layouts/report_pdf.py
Garmin Local Archive — the Health Summary as a PDF

Turns the neutral dict of dashboards/health_summary_report.build() into a PDF: cover page, then the
pages of every level. The texts of the page stand here, in English and German, except the names and units of
the metrics (health_summary_report.METRICS).

Rules:
  - Sole write authority for BASE_DIR/dashboards/doctor-report/.
  - Fetches nothing and calculates no key figure (only the axis and the difference beside a chart, from the
    rounded numbers); no import of a broker.
  - A stored report is never overwritten: a second one of the same day gets a number.
  - Text is always black on white. Without a fixed colour Qt takes the text colour of the system: with a dark
    Windows theme that is white, and the PDF would be empty without any error.
  - The PDF is made in memory first and then written with atomic_io: no half file.
  - No reference ranges and no judgement ("too high"): the report says what was measured.
  - May run in a worker thread (no widget is touched), but needs a running Qt application for the fonts.
"""

import math
from datetime import date, timedelta
from html import escape
from pathlib import Path

from PyQt6.QtCore import QBuffer, QIODevice, QMarginsF, QPointF, QRectF, QSizeF, Qt
from PyQt6.QtGui import QColor, QFont, QPageLayout, QPageSize, QPainter, QPdfWriter, QPen, QTextDocument

import atomic_io as aio

FOLDER      = "doctor-report"
LANGUAGES   = {"en": "English", "de": "Deutsch"}
NO_VALUE    = "–"
_FONT       = "Segoe UI"
_RESOLUTION = 300
_MARGIN_MM  = 15
NOTES_CHARS = 1000                    # limits of the notes: with them they always fit on one page
NOTES_LINES = 20
_GAP        = _RESOLUTION * 0.1       # between two blocks, about 2.5 mm

# ══════════════════════════════════════════════════════════════════════════════
#  Texts
# ══════════════════════════════════════════════════════════════════════════════

TEXTS = {
    "en": {
        "title": "Health Summary",
        "created": "Created", "period": "Period", "contents": "Contents",
        "name": "Name", "birth": "Date of birth",
        "notice_head": "Please note",
        "notice": "This summary is not a medical device and not a medical report. It contains no diagnosis, no medical "
                  "assessment and no treatment recommendation. It does not replace an examination or advice by a medical "
                  "professional. All figures are calculated automatically from the stored daily values.",
        "origin_head": "Where the values come from",
        "origin": "The values were recorded by a consumer wearable (Garmin) and partly entered by hand. They are not "
                  "clinically validated. Heart rate variability and oxygen saturation in particular are estimates that "
                  "depend on fit, movement and skin contact.",
        "columns_head": "How to read the tables",
        "columns": [
            ("Mean", "average of the daily values of the period"),
            ("Lowest / Highest", "lowest and highest daily value, not the lowest or highest single measurement"),
            ("Trend", "mean of the second half of the period minus mean of the first half; only from 28 days on"),
            ("vs. baseline", "mean of the period minus the personal mean of the 90 days before it"),
            ("Days with data", "days with a readable value, of all days of the period"),
            (NO_VALUE, "no value, or too few values for this figure (common for rarely measured values); the entire archive has no baseline"),
            ("*", "fewer than half of the days have a value"),
        ],
        "notes_head": "Notes", "notes_origin": "Own entries, not measured by the device.",
        "no_data": "No data for", "unreadable": "Could not be read",
        "archive_start": "First day with a value",
        "footer": "Values from a consumer wearable, not clinically validated. No diagnosis, no medical assessment.",
        "page": "Page {n} of {total}", "continued": "continued", "running": "running",
        "sparse": "* Fewer than half of the days have a value.",
        "metric": "Value", "value": "Yesterday",
        "mean": "Mean", "low": "Lowest", "high": "Highest", "trend": "Trend", "vs_baseline": "vs. baseline",
        "days": "Days with data", "of": "{n} of {total}",
        "charts": "Charts", "tables": "Table",
        "legend_days": "Black line: the daily values.", "legend_blocks": "Black line: mean of {n} days each.",
        "legend": "Grey area: usual range, 8 of 10 daily values lie in it.",
        "legend_baseline": "Dashed line: personal baseline, the mean of the 90 days before the first day shown.",
        "legend_gap": "A gap in the line means no data. Every chart has its own scale.",
        "recent": "Last 30 days", "baseline": "Baseline", "difference": "Difference", "usual": "Usual range",
        "chart_empty": "No data in this period",
        "archive": "Entire archive", "year": "Last year (365 days)", "day": "Yesterday", "custom": "Selected period",
        "quarters": ("Last quarter", "Last {n} quarters"), "months": ("Last month", "Last {n} months"),
        "weeks": ("Last week", "Last {n} weeks"),
        "quarter": "Q{n} {year}",
        "month_names": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
                        "November", "December"],
        "date": "%Y-%m-%d", "short_date": "%m-%d", "decimal": ".",
    },
    "de": {
        "title": "Gesundheitsübersicht",
        "created": "Erstellt", "period": "Zeitraum", "contents": "Inhalt",
        "name": "Name", "birth": "Geburtsdatum",
        "notice_head": "Bitte beachten",
        "notice": "Diese Übersicht ist kein Medizinprodukt und kein ärztlicher Befund. Sie enthält keine Diagnose, keine "
                  "medizinische Bewertung und keine Therapieempfehlung. Sie ersetzt keine Untersuchung und keine Beratung "
                  "durch medizinisches Fachpersonal. Alle Zahlen sind automatisch aus den gespeicherten Tageswerten berechnet.",
        "origin_head": "Woher die Werte stammen",
        "origin": "Die Werte wurden mit einem Fitness-Wearable (Garmin) aufgezeichnet und zum Teil von Hand eingetragen. Sie "
                  "sind nicht klinisch validiert. Besonders Herzfrequenzvariabilität und Sauerstoffsättigung sind "
                  "Schätzwerte, die von Sitz, Bewegung und Hautkontakt abhängen.",
        "columns_head": "So sind die Tabellen zu lesen",
        "columns": [
            ("Mittel", "Durchschnitt der Tageswerte des Zeitraums"),
            ("Niedrigster / Höchster", "niedrigster und höchster Tageswert, nicht die niedrigste oder höchste Einzelmessung"),
            ("Trend", "Mittel der zweiten Hälfte des Zeitraums minus Mittel der ersten Hälfte; erst ab 28 Tagen"),
            ("ggü. Basislinie", "Mittel des Zeitraums minus persönliches Mittel der 90 Tage davor"),
            ("Tage mit Daten", "Tage mit lesbarem Wert von allen Tagen des Zeitraums"),
            (NO_VALUE, "kein Wert oder zu wenige Werte für diese Zahl (üblich bei selten gemessenen Werten); das gesamte Archiv hat keine Basislinie"),
            ("*", "weniger als die Hälfte der Tage hat einen Wert"),
        ],
        "notes_head": "Notizen", "notes_origin": "Eigene Angaben, nicht vom Gerät gemessen.",
        "no_data": "Keine Daten für", "unreadable": "Nicht lesbar",
        "archive_start": "Erster Tag mit Wert",
        "footer": "Werte aus einem Fitness-Wearable, nicht klinisch validiert. Keine Diagnose, keine medizinische Bewertung.",
        "page": "Seite {n} von {total}", "continued": "Fortsetzung", "running": "laufend",
        "sparse": "* Weniger als die Hälfte der Tage hat einen Wert.",
        "metric": "Wert", "value": "Gestern",
        "mean": "Mittel", "low": "Niedrigster", "high": "Höchster", "trend": "Trend", "vs_baseline": "ggü. Basislinie",
        "days": "Tage mit Daten", "of": "{n} von {total}",
        "charts": "Diagramme", "tables": "Tabelle",
        "legend_days": "Schwarze Linie: die Tageswerte.", "legend_blocks": "Schwarze Linie: Mittel von je {n} Tagen.",
        "legend": "Graue Fläche: üblicher Bereich, darin liegen 8 von 10 Tageswerten.",
        "legend_baseline": "Gestrichelte Linie: persönliche Basislinie, das Mittel der 90 Tage vor dem ersten gezeigten Tag.",
        "legend_gap": "Eine Lücke in der Linie heißt: keine Daten. Jedes Diagramm hat eine eigene Skala.",
        "recent": "Letzte 30 Tage", "baseline": "Basislinie", "difference": "Unterschied", "usual": "Üblicher Bereich",
        "chart_empty": "Keine Daten in diesem Zeitraum",
        "archive": "Gesamtes Archiv", "year": "Letztes Jahr (365 Tage)", "day": "Gestern", "custom": "Gewählter Zeitraum",
        "quarters": ("Letztes Quartal", "Letzte {n} Quartale"), "months": ("Letzter Monat", "Letzte {n} Monate"),
        "weeks": ("Letzte Woche", "Letzte {n} Wochen"),
        "quarter": "Q{n} {year}",
        "month_names": ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
                        "November", "Dezember"],
        "date": "%d.%m.%Y", "short_date": "%d.%m.", "decimal": ",",
    },
}

# ══════════════════════════════════════════════════════════════════════════════
#  Numbers and names
# ══════════════════════════════════════════════════════════════════════════════


def format_number(value: float | None, decimals: int, lang: str, signed: bool = False) -> str:
    """The number of a cell: rounded here and only here, a rounded 0 without a sign, None as a dash."""
    if value is None:
        return NO_VALUE
    text = f"{abs(value):.{decimals}f}"
    if float(text) != 0:
        text = ("−" if value < 0 else "+" if signed else "") + text
    return text.replace(".", TEXTS[lang]["decimal"])


def _span(start: date, end: date, lang: str) -> str:
    form = TEXTS[lang]["date"]
    return start.strftime(form) if start == end else f"{start.strftime(form)} – {end.strftime(form)}"


def period_name(level: str, row: dict, lang: str) -> str:
    """The name of a row: a calendar month or quarter by its name, everything else by its days."""
    t, start = TEXTS[lang], row["from"]
    if level == "months":
        name = f"{t['month_names'][start.month - 1]} {start.year}"
    elif level == "quarters":
        name = t["quarter"].format(n=(start.month - 1) // 3 + 1, year=start.year)
    else:
        name = _span(start, row["to"], lang)
    return f"{name} ({t['running']})" if row["kind"] == "running" else name


def level_title(page: dict, lang: str) -> str:
    text = TEXTS[lang][page["level"]]
    if isinstance(text, str):
        return text
    count = sum(row["kind"] == "full" for row in page["metrics"][0]["rows"])
    return text[count != 1].format(n=count)


# ══════════════════════════════════════════════════════════════════════════════
#  HTML of the blocks (a block is never split over two pages)
# ══════════════════════════════════════════════════════════════════════════════

_FIGURES = ("mean", "low", "high", "trend", "vs_baseline")


def _table(head: list[str], rows: list[list[str]]) -> str:
    def cells(tag, texts):
        return "".join(f"<{tag} align='{'right' if i else 'left'}'>{escape(x)}</{tag}>" for i, x in enumerate(texts))
    body = "".join(f"<tr>{cells('td', row)}</tr>" for row in rows)
    return ("<table width='100%' border='1' cellspacing='0' cellpadding='3' "
            "style='border-collapse:collapse; border-color:#000000; border-style:solid; font-size:8pt'>"
            f"<tr>{cells('th', head)}</tr>{body}</table>")


def _cells(metric: dict, row: dict, lang: str) -> list[str]:
    values = [format_number(row[key], metric["decimals"], lang, signed=key in ("trend", "vs_baseline")) for key in _FIGURES]
    days = TEXTS[lang]["of"].format(n=row["with_data"], total=row["days"]) + (" *" if row["sparse"] else "")
    return values + [days]


def _metric_name(metric: dict, lang: str) -> str:
    return f"{metric['label'][lang]} ({metric['unit'][lang]})"


def _part(title: str) -> str:
    return f"<h3 style='margin-top:0px; margin-bottom:2px'>{escape(title)}</h3>"


def has_charts(page: dict) -> bool:
    return page["metrics"][0]["chart"] is not None


def legend_html(page: dict, lang: str) -> str:
    """The heading of the first part of a level, with what the lines of its charts mean."""
    t, block = TEXTS[lang], page["metrics"][0]["chart"]["block"]
    texts = [t["legend_days"] if block == 1 else t["legend_blocks"].format(n=block), t["legend"]]
    texts += [] if page["level"] == "archive" else [t["legend_baseline"]]
    return _part(t["charts"]) + f"<p style='font-size:8pt; margin-top:0px'>{escape(' '.join([*texts, t['legend_gap']]))}</p>"


def table_blocks(page: dict, lang: str) -> list[str]:
    """
    The second part of a level: one table per metric, or one table for all when there is only one row. The heading
    of the part (only when there are charts above it) and the note on sparse values stay with the first table.
    """
    t = TEXTS[lang]
    metrics = page["metrics"]
    rows = [row for m in metrics for row in m["rows"]]
    blocks, top = [], _part(t["tables"]) if has_charts(page) else ""
    if page["level"] != "day" and any(r["sparse"] for r in rows):
        top += f"<p style='font-size:8pt; margin-top:0px; margin-bottom:4px'>{escape(t['sparse'])}</p>"
    head = [t[key] for key in _FIGURES] + [t["days"]]
    if page["level"] == "day":
        blocks.append(_table([t["metric"], t["value"], t["vs_baseline"]],
                             [[_metric_name(m, lang), format_number(m["rows"][0]["mean"], m["decimals"], lang),
                               format_number(m["rows"][0]["vs_baseline"], m["decimals"], lang, signed=True)] for m in metrics]))
    elif all(len(m["rows"]) == 1 for m in metrics):
        blocks.append(_table([t["metric"]] + head, [[_metric_name(m, lang)] + _cells(m, m["rows"][0], lang) for m in metrics]))
    else:
        for m in metrics:
            blocks.append(f"<p style='margin-top:0px; margin-bottom:2px'><b>{escape(_metric_name(m, lang))}</b></p>"
                          + _table([t["period"]] + head, [[period_name(page["level"], r, lang)] + _cells(m, r, lang) for r in m["rows"]]))
    blocks[0] = top + blocks[0]
    return blocks


def cover_html(data: dict, lang: str) -> str:
    t = TEXTS[lang]
    line = "_" * 40

    def pair(name, text):
        return f"<tr><td style='padding-right:12px'>{escape(name)}</td><td>{escape(text)}</td></tr>"

    facts = [pair(t["created"], _span(data["created"], data["created"], lang)),
             pair(t["period"], _span(data["from"], data["to"], lang)),
             pair(t["contents"], ", ".join(level_title(p, lang) for p in data["pages"]))]
    if data["archive_start"]:
        facts.append(pair(t["archive_start"], _span(data["archive_start"], data["archive_start"], lang)))
    for key in ("no_data", "unreadable"):
        if data[key]:
            facts.append(pair(t[key], ", ".join(label[lang] for label in data[key])))
    columns = "".join(pair(name, text) for name, text in t["columns"])
    return (f"<h1>{escape(t['title'])}</h1>"
            f"<p style='margin-top:14px'>{escape(t['name'])}: {line}</p><p>{escape(t['birth'])}: {line}</p>"
            f"<table cellpadding='2' style='margin-top:10px'>{''.join(facts)}</table>"
            f"<h3>{escape(t['notice_head'])}</h3><p>{escape(t['notice'])}</p>"
            f"<h3>{escape(t['origin_head'])}</h3><p>{escape(t['origin'])}</p>"
            f"<h3>{escape(t['columns_head'])}</h3><table cellpadding='2'>{columns}</table>")


# ══════════════════════════════════════════════════════════════════════════════
#  Charts (black and grey only: they must survive a black-and-white printer)
# ══════════════════════════════════════════════════════════════════════════════

def scale_ticks(low: float, high: float) -> tuple[list[float], int]:
    """(numbers of the axis, their decimals): 3 to 6 round numbers from below `low` to above `high`."""
    if high - low < 1e-9:
        low, high = low - 1, high + 1
    raw = (high - low) / 4
    power = 10.0 ** math.floor(math.log10(raw))
    step = next(f * power for f in (1, 2, 5, 10) if f * power >= raw * 0.999)
    first, last = math.floor(low / step + 1e-9), math.ceil(high / step - 1e-9)
    return [n * step for n in range(first, last + 1)], max(0, -math.floor(math.log10(step) + 1e-9))


def axis_marks(level: str, chart: dict, rows: list[dict], lang: str) -> list[tuple[date, str]]:
    """
    (day, label) of the marks below a chart. Several rows: the start of every period of the table. One row: Mondays,
    months, quarters or years, depending on the length.
    """
    t, days = TEXTS[lang], chart["days"]
    unit = level if len(rows) > 1 else "weeks" if days <= 100 else "months" if days <= 500 else "quarters" if days <= 1100 else "years"
    if len(rows) > 1:
        starts = [row["from"] for row in rows]
    else:
        every = (chart["from"] + timedelta(days=i) for i in range(days))
        starts = [d for d in every if (d.weekday() == 0 if unit == "weeks" else d.day == 1 and (
            unit == "months" or d.month == 1 or unit == "quarters" and d.month % 3 == 1))]
    if unit == "weeks":
        return [(d, d.strftime(t["short_date"])) for d in starts]
    if unit == "months":
        return [(d, t["month_names"][d.month - 1][:3] + (f" {d.year % 100:02d}" if d.month == 1 or d == starts[0] else "")) for d in starts]
    if unit == "quarters":
        return [(d, f"Q{(d.month - 1) // 3 + 1} {d.year % 100:02d}") for d in starts]
    return [(d, str(d.year)) for d in starts]


class _Chart:
    """The chart of one metric with its numbers beside it; size() and drawContents() like a QTextDocument."""

    def __init__(self, metric: dict, level: str, lang: str, width: float):
        self._metric, self._level, self._lang, self._width = metric, level, lang, width
        self._height = _RESOLUTION * 1.32                          # five of them and one small table fit on a page

    def size(self) -> QSizeF:
        return QSizeF(self._width, self._height)

    def side_lines(self) -> list[tuple[str, str]]:
        """
        The numbers beside the chart. The difference is taken from the rounded numbers: the reader can check it. It
        stands only beside "last 30 days"; the table has it per row. The archive has no baseline.
        """
        t, chart, digits = TEXTS[self._lang], self._metric["chart"], self._metric["decimals"]
        shown, baseline, usual = chart[chart["beside"]], chart["baseline"], chart["usual"]
        lines = [(t[chart["beside"]], format_number(shown, digits, self._lang))]
        if self._level != "archive":
            lines.append((t["baseline"], format_number(baseline, digits, self._lang)))
            if chart["beside"] == "recent":
                both = shown is not None and baseline is not None
                difference = round(shown, digits) - round(baseline, digits) if both else None
                lines.append((t["difference"], format_number(difference, digits, self._lang, signed=True)))
        return lines + [
            (t["usual"], NO_VALUE if usual is None else " – ".join(format_number(v, digits, self._lang) for v in usual)),
            (t["days"], t["of"].format(n=chart["with_data"], total=chart["days"])),
        ]

    def drawContents(self, painter: QPainter) -> None:
        t, chart, unit = TEXTS[self._lang], self._metric["chart"], _RESOLUTION / 100
        black = QColor("#000000")
        title, small = QFont(_FONT, 9, QFont.Weight.Bold), QFont(_FONT, 7)
        painter.setPen(black)
        painter.setFont(title)
        painter.drawText(QRectF(0, 0, self._width, 17 * unit), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop),
                         _metric_name(self._metric, self._lang))
        plot = QRectF(36 * unit, 24 * unit, self._width * 0.68 - 36 * unit, self._height - 41 * unit)

        side = plot.right() + 14 * unit
        painter.setFont(small)
        for number, (name, value) in enumerate(self.side_lines()):
            box = QRectF(side, plot.top() + number * 15 * unit, self._width - side, 15 * unit)
            painter.drawText(box, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), name)
            painter.drawText(box, int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), value)

        shown = [p["mean"] for p in chart["points"] if p["mean"] is not None]
        if not shown:
            painter.setPen(QPen(black, 1))
            painter.drawRect(plot)
            painter.drawText(plot, int(Qt.AlignmentFlag.AlignCenter), t["chart_empty"])
            return
        numbers = shown + list(chart["usual"] or ()) + ([chart["baseline"]] if chart["baseline"] is not None else [])
        ticks, decimals = scale_ticks(min(numbers), max(numbers))
        first, days, rows = chart["from"], chart["days"], self._metric["rows"]

        def y(value):
            return plot.bottom() - (value - ticks[0]) / (ticks[-1] - ticks[0]) * plot.height()

        def x(day_number):
            return plot.left() + day_number / days * plot.width()

        if chart["usual"]:
            low, high = chart["usual"]
            painter.fillRect(QRectF(plot.left(), y(high), plot.width(), max(y(low) - y(high), 1)), QColor("#dcdcdc"))
        for tick in ticks:
            painter.setPen(QPen(QColor("#a0a0a0"), 1))
            painter.drawLine(QPointF(plot.left(), y(tick)), QPointF(plot.right(), y(tick)))
            painter.setPen(black)
            painter.drawText(QRectF(0, y(tick) - 8 * unit, plot.left() - 4 * unit, 16 * unit),
                             int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), format_number(tick, decimals, self._lang))
        free = 0.0                                                  # a label that would touch the one before it is left out
        for number, (day, name) in enumerate(axis_marks(self._level, chart, rows, self._lang)):
            left = x((day - first).days)
            if len(rows) > 1 and number:                            # the periods of the table
                painter.setPen(QPen(QColor("#a0a0a0"), 1))
                painter.drawLine(QPointF(left, plot.top()), QPointF(left, plot.bottom()))
            painter.setPen(QPen(black, 2))
            painter.drawLine(QPointF(left, plot.bottom()), QPointF(left, plot.bottom() + 4 * unit))
            wide = painter.fontMetrics().horizontalAdvance(name)
            if left >= free and left + wide <= plot.right() + 12 * unit:
                painter.drawText(QRectF(left + 2 * unit, plot.bottom() + 3 * unit, wide + 2 * unit, 13 * unit),
                                 int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), name)
                free = left + wide + 6 * unit
        painter.setPen(QPen(black, 2))
        painter.drawLine(plot.bottomLeft(), plot.bottomRight())
        painter.drawLine(plot.topLeft(), plot.bottomLeft())
        if chart["baseline"] is not None:
            painter.setPen(QPen(black, 3, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(plot.left(), y(chart["baseline"])), QPointF(plot.right(), y(chart["baseline"])))
        for run in _runs(chart["points"]):
            points = [QPointF(x(((p["from"] - first).days + (p["to"] - first).days + 1) / 2), y(p["mean"])) for p in run]
            painter.setPen(QPen(black, 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            for a, b in zip(points, points[1:]):
                painter.drawLine(a, b)
            if len(points) == 1:
                painter.setPen(QPen(black, 14, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                painter.drawPoint(points[0])


def _runs(points: list[dict]) -> list[list[dict]]:
    """The neighbouring points with a value. Between two runs there is a gap: it is never bridged by a line."""
    runs, current = [], []
    for point in points + [{"mean": None}]:
        if point["mean"] is not None:
            current.append(point)
        elif current:
            runs.append(current)
            current = []
    return runs


# ══════════════════════════════════════════════════════════════════════════════
#  Notes
# ══════════════════════════════════════════════════════════════════════════════

def clean_notes(text: str) -> str:
    """The notes without blanks at the line ends and without empty lines at the start and the end."""
    return "\n".join(line.rstrip() for line in text.splitlines()).strip("\n")


def notes_fit(text: str) -> bool:
    text = clean_notes(text)
    return len(text) <= NOTES_CHARS and text.count("\n") < NOTES_LINES


def notes_html(text: str, lang: str) -> str:
    """The heading of the notes and the typed text; only the heading when nothing was typed."""
    t, text = TEXTS[lang], clean_notes(text)
    html = f"<h3 style='margin-bottom:0px'>{escape(t['notes_head'])}</h3>"
    if text:
        html += (f"<p style='font-size:8pt; margin-top:2px'>{escape(t['notes_origin'])}</p>"
                 f"<p style='white-space:pre-wrap'>{escape(text).replace(chr(10), '<br>')}</p>")
    return html


class _BlankLines:
    """Ruled lines to write on by hand; size() and drawContents() like a QTextDocument."""

    COUNT = 6

    def __init__(self, width: float):
        self._width, self._step = width, _RESOLUTION * 0.33         # a good 8 mm

    def size(self) -> QSizeF:
        return QSizeF(self._width, self.COUNT * self._step)

    def drawContents(self, painter: QPainter) -> None:
        painter.setPen(QPen(QColor("#808080"), 2))
        for number in range(1, self.COUNT + 1):
            painter.drawLine(QPointF(0, number * self._step), QPointF(self._width, number * self._step))


# ══════════════════════════════════════════════════════════════════════════════
#  PDF
# ══════════════════════════════════════════════════════════════════════════════

def _document(html: str, writer: QPdfWriter) -> QTextDocument:
    doc = QTextDocument()
    doc.documentLayout().setPaintDevice(writer)
    doc.setDocumentMargin(0)
    doc.setDefaultFont(QFont(_FONT, 9))
    doc.setHtml(f"<body style='color:#000000; background-color:#ffffff'>{html}</body>")
    doc.setTextWidth(writer.width())
    return doc


def _heading(page: dict, lang: str, suffix: str = "") -> str:
    """The heading of a level; the levels with a single row name their days here, the others in every row."""
    text = f"<h2 style='margin-bottom:0px'>{escape(level_title(page, lang) + suffix)}</h2>"
    rows = page["metrics"][0]["rows"]
    if len(rows) == 1:
        text += f"<p style='margin-top:2px'>{escape(_span(rows[0]['from'], rows[0]['to'], lang))}</p>"
    return text


def _cover(data: dict, lang: str, writer: QPdfWriter, height: float, notes: str, note_lines: bool) -> list[list[tuple]]:
    """The cover with the notes below it; what does not fit there goes to a page of its own."""
    cover = _document(cover_html(data, lang), writer)
    sheets, top = [[(0.0, cover)]], cover.size().height() + _GAP

    def put(block):
        nonlocal top
        sheets[-1].append((top, block))
        top += block.size().height() + _GAP

    head, lines = _document(notes_html("", lang), writer), _BlankLines(writer.width())
    if clean_notes(notes):
        text = _document(notes_html(notes, lang), writer)
        if top + text.size().height() > height:
            sheets, top = sheets + [[]], 0.0
        put(text)
    if note_lines:
        needed = lines.size().height() + (0 if clean_notes(notes) else head.size().height() + _GAP)
        if top + needed > height:
            sheets, top = sheets + [[]], 0.0
        if not clean_notes(notes) or not sheets[-1]:                # no lines without a heading on their page
            put(head)
        put(lines)
    return sheets


def _lay_out(data: dict, lang: str, writer: QPdfWriter, height: float, notes: str,
             note_lines: bool) -> list[list[tuple[float, QTextDocument | _Chart | _BlankLines]]]:
    """The sheets of the report: each a list of (top, block). A level starts on a new sheet and may have more than one."""
    sheets = _cover(data, lang, writer, height, notes, note_lines)
    for page in data["pages"]:
        head = _document(_heading(page, lang), writer)
        sheet, top = [(0.0, head)], head.size().height() + _GAP
        blocks = [_document(html, writer) for html in table_blocks(page, lang)]
        if has_charts(page):
            charts = [_Chart(m, page["level"], lang, writer.width()) for m in page["metrics"]]
            blocks = [_document(legend_html(page, lang), writer), *charts, *blocks]
        for block in blocks:
            if top + block.size().height() > height and len(sheet) > 1:
                sheets.append(sheet)
                head = _document(_heading(page, lang, f" ({TEXTS[lang]['continued']})"), writer)
                sheet, top = [(0.0, head)], head.size().height() + _GAP
            sheet.append((top, block))
            top += block.size().height() + _GAP
        sheets.append(sheet)
    return sheets


def render(data: dict, lang: str, notes: str = "", note_lines: bool = False) -> bytes:
    """
    The PDF as bytes. notes: free text of the user below the cover; note_lines: blank lines to write on by hand.
    Raises ValueError for notes beyond the limits and RuntimeError when Qt cannot make the PDF.
    """
    if not notes_fit(notes):
        raise ValueError(f"the notes are longer than {NOTES_CHARS} characters or {NOTES_LINES} lines")
    t = TEXTS[lang]
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    writer = QPdfWriter(buffer)
    writer.setResolution(_RESOLUTION)
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageMargins(QMarginsF(_MARGIN_MM, _MARGIN_MM, _MARGIN_MM, _MARGIN_MM), QPageLayout.Unit.Millimeter)
    writer.setTitle(t["title"])
    writer.setCreator("Garmin Local Archive")
    footer = _RESOLUTION * 0.35                                    # height of the footer, a good 8 mm
    sheets = _lay_out(data, lang, writer, writer.height() - footer, notes, note_lines)

    painter = QPainter()
    if not painter.begin(writer):
        raise RuntimeError("the PDF could not be started")
    try:
        for number, sheet in enumerate(sheets, start=1):
            if number > 1 and not writer.newPage():
                raise RuntimeError(f"page {number} of the PDF could not be started")
            for top, doc in sheet:
                painter.save()
                painter.translate(0, top)
                doc.drawContents(painter)
                painter.restore()
            painter.setPen(QColor("#000000"))
            painter.setFont(QFont(_FONT, 7))
            box = QRectF(0, writer.height() - footer, writer.width(), footer)
            painter.drawText(box, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom), t["footer"])
            painter.drawText(box, int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom),
                             t["page"].format(n=number, total=len(sheets)))
    finally:
        painter.end()
    buffer.close()
    content = bytes(buffer.data())
    if not content.startswith(b"%PDF"):
        raise RuntimeError("Qt returned no PDF")
    return content


def free_path(dashboards_dir: Path, day: date) -> Path:
    """The file of a report of this day that does not exist yet: report_<day>.pdf, then _2, _3, ..."""
    folder = Path(dashboards_dir) / FOLDER / day.isoformat()
    path, number = folder / f"report_{day.isoformat()}.pdf", 1
    while path.exists():
        number += 1
        path = folder / f"report_{day.isoformat()}_{number}.pdf"
    return path


def write(data: dict, lang: str, dashboards_dir: Path, notes: str = "", note_lines: bool = False) -> Path:
    """Render the report and store it; returns its path. An earlier report is never replaced. Raises on any failure."""
    content = render(data, lang, notes, note_lines)
    path = free_path(dashboards_dir, data["created"])
    aio.write_atomic(path, content)
    return path
