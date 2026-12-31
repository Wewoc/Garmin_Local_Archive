#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
app/popups/health_summary.py
Garmin Local Archive — "Health Summary PDF" popup

The dialog of the Health Summary: levels, metrics and language, then a background thread that lets
dashboards/health_summary_report.py calculate and layouts/report_pdf.py write the PDF. Called through
PanelOutputs._open_health_summary_popup() (thin delegate). Does not go through dash_runner on purpose.

The data folder is process-wide (environment variable + garmin_config). This popup therefore
  - does not open and does not start while a job runs that relies on it (busy_text),
  - switches it only when the folder of the settings really is another one (use_folder),
  - compares it before and after the reading: changed in between means no PDF.
Dashboards, exports, live fetch, connection test and restore do not report that they run; this is a known
limit (REFERENCE_INVARIANTS).

The notes are personal text: they go into the PDF and nowhere else, never into the log or a settings file. The
last text is kept in memory for the same data folder, so that a failed run does not lose it.

Logs and widgets are only touched on the main thread (_dispatch / _log_bg).
"""

import os
import threading
from datetime import date, timedelta
from pathlib import Path

from PyQt6.QtCore import QDate, Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDateEdit, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit,
    QPushButton, QSpinBox, QVBoxLayout,
)

import frozen_paths
from app import archive_env

TITLE        = "Health Summary PDF"
MAX_WARNINGS = 20      # lines of damaged day files in the log window
PRESELECTED  = ("year", "months")
LEVEL_TEXTS  = {
    "archive": "Entire archive", "year": "Last year (365 days)", "quarters": "Last quarters, number:",
    "months": "Last months, number:", "weeks": "Last weeks, number:", "day": "Yesterday", "custom": "Free period:",
}
GROUP_TEXTS  = {
    "heart": "Heart", "sleep": "Sleep", "breathing": "Breathing", "energy": "Stress and energy",
    "activity": "Activity", "pressure": "Blood pressure", "weight": "Weight",
}
_TXT_CHANGED = "The data folder was changed while the report was made. No PDF was written; please start it again."


# ── Data folder and running jobs ───────────────────────────────────────────────

def busy_text(app) -> str | None:
    """Why the report must not run now, or None. All of these jobs use the process-wide data folder."""
    if app._timer_active:
        return "The background timer is active. Stop the background timer first."
    jobs = (
        (app._is_running(), "A sync"),
        (app._ctx_running, "The context download"),
        (app._panel_archive._mirror_running, "The mirror"),
        (app._panel_archive._silo_running, "A silo check or repair"),
    )
    for running, name in jobs:
        if running:
            return f"{name} is running. Please wait until it has finished."
    return None


def same_folder(base_dir: str) -> bool:
    """True when the process already points at this data folder."""
    import garmin_config as cfg

    def norm(path):
        return os.path.normcase(os.path.abspath(os.path.expanduser(str(path))))

    return norm(base_dir) == norm(cfg.BASE_DIR)


def use_folder(base_dir: str) -> None:
    """Point the process at the data folder, but only if it is another one. ValueError for an empty text."""
    if not base_dir.strip() or not same_folder(base_dir):
        archive_env.apply_base_dir(base_dir)


# ── Dialog ─────────────────────────────────────────────────────────────────────

class HealthSummaryDialog(QDialog):
    """The selection. selection() gives (levels, fields, language), notes() the text and the blank lines."""

    def __init__(self, app, metrics: list[dict], limits: dict, languages: dict, today: date | None = None,
                 notes: str = ""):
        super().__init__(app)
        self._colors = app
        self._today = today or date.today()
        self.setWindowTitle(TITLE)
        self.setModal(True)
        self.setStyleSheet(f"background: {app.BG}; color: {app.TEXT};")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(20)
        left, right = QVBoxLayout(), QVBoxLayout()
        top.addLayout(left)
        top.addLayout(right, 1)
        lay.addLayout(top)

        left.addWidget(self._heading("PERIODS"))
        self.levels: dict[str, QCheckBox] = {}
        self.counts: dict[str, QSpinBox] = {}
        grid = QGridLayout()
        grid.setSpacing(6)
        grid.setColumnStretch(1, 1)
        for row, (level, text) in enumerate(LEVEL_TEXTS.items()):
            box = self.levels[level] = self._checkbox(text)
            box.setChecked(level in PRESELECTED)
            grid.addWidget(box, row, 0)
            if level in limits:
                spin = self.counts[level] = QSpinBox()
                spin.setRange(1, limits[level][1])
                spin.setValue(limits[level][0])
                spin.setFixedWidth(70)
                self._style_field(spin)
                grid.addWidget(spin, row, 1, Qt.AlignmentFlag.AlignLeft)
        yesterday = self._today - timedelta(days=1)
        self.date_from = self._date_edit(yesterday - timedelta(days=89))
        self.date_to = self._date_edit(yesterday)
        free = QHBoxLayout()
        free.addWidget(self.date_from)
        free.addWidget(self._label("to"))
        free.addWidget(self.date_to)
        free.addStretch()
        grid.addLayout(free, len(LEVEL_TEXTS) - 1, 1)
        left.addLayout(grid)

        right.addWidget(self._heading("NOTES"))
        self.note_text = QPlainTextEdit(notes)
        self.note_text.setPlaceholderText("For example: infection in November, new medication since May. Printed below the cover.")
        self.note_text.setTabChangesFocus(True)
        self.note_text.setMinimumWidth(220)
        self._style_field(self.note_text)
        right.addWidget(self.note_text, 1)
        self.note_lines = self._checkbox("Blank lines to write on by hand")
        self.note_lines.setChecked(True)
        right.addWidget(self.note_lines)
        lay.addWidget(self._line())

        lay.addWidget(self._heading("VALUES"))
        self.metrics: dict[str, QCheckBox] = {}
        grid = QGridLayout()
        grid.setSpacing(4)
        grid.setColumnStretch(2, 1)
        row, group = 0, None
        column = 0
        for metric in metrics:
            if metric["group"] != group:
                group = metric["group"]
                row, column = row + 1, 1
                grid.addWidget(self._label(GROUP_TEXTS[group]), row, 0)
            elif column == 2:
                row, column = row + 1, 1
            else:
                column = 2
            box = self.metrics[metric["field"]] = self._checkbox(metric["label"]["en"])
            box.setChecked(metric["preselected"] and metric["enabled"])
            if not metric["enabled"]:
                box.setEnabled(False)
                box.setText(f"{metric['label']['en']} (not enabled)")
                box.setToolTip("Not enabled in the API capability settings.")
            grid.addWidget(box, row, column)
        lay.addLayout(grid)
        lay.addWidget(self._line())

        row_language = QHBoxLayout()
        row_language.addWidget(self._label("Language of the PDF:"))
        self.language = QComboBox()
        for key, name in languages.items():
            self.language.addItem(name, userData=key)
        self._style_field(self.language)
        row_language.addWidget(self.language)
        row_language.addStretch()
        lay.addLayout(row_language)

        lay.addWidget(self._label("The PDF holds health data and is not encrypted. It stays on this computer; you decide who gets it."))
        self.hint = self._label("")
        self.hint.setStyleSheet(f"color: {app.YELLOW};")
        lay.addWidget(self.hint)

        buttons = QHBoxLayout()
        self.cancel = self._button("Cancel", app.BG3)
        self.cancel.clicked.connect(self.reject)
        self.create = self._button("Create PDF", app.ACCENT)
        self.create.setDefault(True)
        buttons.addStretch()
        buttons.addWidget(self.cancel)
        buttons.addWidget(self.create)
        lay.addLayout(buttons)

        for box in (*self.levels.values(), *self.metrics.values()):
            box.toggled.connect(self._refresh)
        for edit in (self.date_from, self.date_to):
            edit.dateChanged.connect(self._refresh)
        self.note_text.textChanged.connect(self._refresh)
        self._refresh()

    # -- state --------------------------------------------------------------------

    def selection(self) -> tuple[dict, list[str], str]:
        levels = {}
        for level, box in self.levels.items():
            if not box.isChecked():
                continue
            if level in self.counts:
                levels[level] = self.counts[level].value()
            elif level == "custom":
                levels[level] = (self.date_from.date().toPyDate(), self.date_to.date().toPyDate())
            else:
                levels[level] = True
        return levels, [field for field, box in self.metrics.items() if box.isChecked()], self.language.currentData()

    def notes(self) -> tuple[str, bool]:
        return self.note_text.toPlainText(), self.note_lines.isChecked()

    def _refresh(self, *_):
        import health_summary_report as report
        import report_pdf

        for level, spin in self.counts.items():
            spin.setEnabled(self.levels[level].isChecked())
        custom = self.levels["custom"].isChecked()
        self.date_from.setEnabled(custom)
        self.date_to.setEnabled(custom)
        levels, fields, _ = self.selection()
        hint, ready = "", bool(levels and fields)
        if not levels:
            hint = "Select at least one period."
        elif not fields:
            hint = "Select at least one value."
        if custom:
            start, end = levels["custom"]
            cut = report.cut_custom(start, end, self._today)
            if cut is None:
                hint, ready = "The free period must begin before today and must not run backwards.", False
            elif cut[1] != end:
                hint = hint or f"The free period ends yesterday ({cut[1].isoformat()}): today is not complete yet."
        if not report_pdf.notes_fit(self.notes()[0]):
            hint, ready = f"The notes are too long: at most {report_pdf.NOTES_CHARS} characters and {report_pdf.NOTES_LINES} lines.", False
        self.hint.setText(hint)
        self.create.setEnabled(ready)

    # -- widgets --------------------------------------------------------------------

    def _heading(self, text):
        label = self._label(text)
        label.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        label.setStyleSheet(f"color: {self._colors.ACCENT};")
        return label

    def _label(self, text):
        label = QLabel(text)
        label.setFont(QFont("Segoe UI", 8))
        label.setStyleSheet(f"color: {self._colors.TEXT};")
        return label

    def _line(self):
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet(f"color: {self._colors.BG3};")
        return line

    def _checkbox(self, text):
        c = self._colors
        box = QCheckBox(text)
        box.setFont(QFont("Segoe UI", 8))
        box.setStyleSheet(
            f"QCheckBox {{ background: transparent; color: {c.TEXT}; }}"
            f"QCheckBox:disabled {{ color: {c.TEXT2}; }}"
            f"QCheckBox::indicator {{ width: 14px; height: 14px; background: {c.BG3}; border: 1px solid {c.TEXT2}; }}"
            f"QCheckBox::indicator:checked {{ background: {c.ACCENT}; border: 1px solid {c.ACCENT}; }}"
            f"QCheckBox::indicator:hover {{ border: 1px solid {c.TEXT}; }}")
        return box

    def _style_field(self, widget):
        widget.setFont(QFont("Segoe UI", 8))
        widget.setStyleSheet(f"background: {self._colors.BG3}; color: {self._colors.TEXT}; border: none; padding: 4px;")

    def _date_edit(self, day):
        edit = QDateEdit(QDate(day.year, day.month, day.day))
        edit.setDisplayFormat("yyyy-MM-dd")
        edit.setCalendarPopup(True)
        self._style_field(edit)
        return edit

    def _button(self, text, background):
        c = self._colors
        button = QPushButton(text)
        button.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setStyleSheet(
            f"QPushButton {{ background: {background}; color: {c.TEXT}; border: none; padding: 7px 14px; }}"
            f"QPushButton:hover {{ background: {c.ACCENT2}; }}"
            f"QPushButton:disabled {{ color: {c.TEXT2}; background: {c.BG3}; }}")
        return button


# ── Run ────────────────────────────────────────────────────────────────────────

def _log_warnings(app, warnings):
    for text in warnings[:MAX_WARNINGS]:
        app._log_bg(f"  ⚠ {text}")
    if len(warnings) > MAX_WARNINGS:
        app._log_bg(f"  ⚠ … and {len(warnings) - MAX_WARNINGS} more damaged files or entries")


def _open_folder(app, folder: Path):
    try:
        os.startfile(str(folder))
    except OSError as exc:
        app._log(f"   The folder could not be opened: {exc}")


def make_report(app, base_dir: str, levels: dict, fields: list[str], language: str, today: date,
                notes: str = "", note_lines: bool = False) -> Path | None:
    """Calculate and write the report; the outcome goes to the log. Runs in the worker thread. None: no PDF."""
    import health_summary_report as report
    import report_pdf

    try:
        if not same_folder(base_dir):
            raise report.ReportError(_TXT_CHANGED)
        data = report.build(levels, fields, today=today,
                            progress=lambda n, total, name: app._log_bg(f"   {n}/{total}  {name}"))
        _log_warnings(app, data["warnings"])
        if not same_folder(base_dir):
            raise report.ReportError(_TXT_CHANGED)
        folder = Path(base_dir).expanduser() / "dashboards"
        try:
            path = report_pdf.write(data, language, folder, notes, note_lines)
        except Exception as exc:
            raise report.ReportError(f"the PDF could not be written to {folder / report_pdf.FOLDER}: {type(exc).__name__}: {exc}") from exc
    except report.ReportError as exc:
        _log_warnings(app, exc.warnings)
        app._log_bg(f"✗ {TITLE}: {exc}")
        return None
    except Exception as exc:
        app._log_bg(f"✗ {TITLE}: {type(exc).__name__}: {exc}")
        return None
    app._log_bg(f"✓ {TITLE}: {path}")
    return path


def _start(panel, dialog, base_dir: str) -> None:
    """The button of the dialog: check again, then hand over to the thread."""
    app = panel._app
    text = busy_text(app)
    if text:
        QMessageBox.warning(dialog, TITLE, text)
        return
    selection, notes = dialog.selection(), dialog.notes()
    panel._health_summary_notes = (base_dir, notes[0])
    today = date.today()
    dialog.accept()
    button = panel._health_summary_btn
    button.setEnabled(False)
    app._log(f"\n▶  {TITLE} ...")

    def worker():
        path = None
        try:
            path = make_report(app, base_dir, *selection, today, *notes)
        finally:
            app._dispatch(button.setEnabled, True)
        if path:
            app._dispatch(_open_folder, app, path.parent)

    threading.Thread(target=worker, daemon=True).start()


def open_popup(panel):
    app = panel._app
    text = busy_text(app)
    if text:
        QMessageBox.warning(app, TITLE, text)
        return
    base_dir = app._panel_settings._collect_settings()["base_dir"]
    if not base_dir.strip():
        QMessageBox.warning(app, TITLE, "No data folder is set. Please choose one in the settings.")
        return
    frozen_paths.add_to_path(frozen_paths.scripts_root(), "garmin", "dashboards", "layouts", "maps")
    try:
        import health_summary_report as report
        import report_pdf

        use_folder(base_dir)
        folder, notes = getattr(panel, "_health_summary_notes", ("", ""))
        dialog = HealthSummaryDialog(app, report.available_metrics(), report.COUNT_LIMITS, report_pdf.LANGUAGES,
                                     notes=notes if folder == base_dir else "")     # another archive may be another person
    except Exception as exc:
        app._log(f"✗ {TITLE} could not be opened: {type(exc).__name__}: {exc}")
        return
    dialog.create.clicked.connect(lambda: _start(panel, dialog, base_dir))
    dialog.exec()
