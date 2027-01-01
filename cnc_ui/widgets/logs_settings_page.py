# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Settings › Logs: the controller's log and bug reports.

- PROBLEMS FOUND: the known problems in this run's log (diagnosis.py),
  each with Details (the problem dialog: what, why, how to fix, where).
- LOG: the last lines (All / Warnings / Errors), newest at the bottom,
  and where the log file is.
- BUG REPORTS: the address they go to (saved with Save, checked; Reset to
  Default puts Lyemna's back), Report a Problem (the problem dialog, to
  read the report before sending) and Save Report.
- SIMULATE A PROBLEM (Developer mode only): a HAL error at start, the
  EtherCAT master off or not allowed, a plugin error, a Python error in a
  button, and a real crash (closes the app; refused while the machine is
  on). They test the dialog and the reports; none moves the machine.
"""

import logging

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from .. import app_log, diagnosis, interface_config, problem_samples, support
from ..theme import (
    ACCENT,
    APP_BG,
    BORDER,
    BUTTON_STYLE,
    START_LINE_ORANGE,
    STATUS_HIGH,
    TEXT_COLOR,
    TEXT_MUTED,
    TOGGLE_STYLE,
    WIDE_BUTTON_PADDING,
)
from .message_dialog import ask_confirm, show_error
from .problem_dialog import ProblemDialog, log_view

_LEVELS = (("all", "All", logging.NOTSET), ("warning", "Warnings", logging.WARNING),
           ("error", "Errors", logging.ERROR))
_SHOWN_LINES = 500
_MAX_LISTED = 8
_SECTION = f"color: {TEXT_MUTED}; font-size: 11px; font-weight: 700; letter-spacing: 1px;"


def _button(text, slot, style=BUTTON_STYLE):
    btn = QPushButton(text)
    btn.setStyleSheet(style + WIDE_BUTTON_PADDING)
    btn.setMinimumHeight(38)
    btn.clicked.connect(slot)
    return btn


class LogsSettingsPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._level = "all"
        # Set by the main window (bind): the Help page, a plugin's author,
        # and whether a crash may be simulated now (machine off).
        self._open_help = None
        self._plugin_contact = None
        self._crash_allowed = None
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(8)
        title = QLabel("Logs")
        title.setStyleSheet(f"color: {TEXT_COLOR}; font-size: 16px; font-weight: 700;")
        root.addWidget(title)
        hint = QLabel("What the controller wrote while running, the problems it recognised (with what to "
                      "do), and bug reports. Nothing is sent by itself: a report opens in your own mail "
                      "program, for you to read and send.")
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 12px;")
        root.addWidget(hint)

        root.addWidget(self._heading("PROBLEMS FOUND"))
        self._problems = QVBoxLayout()
        self._problems.setSpacing(4)
        root.addLayout(self._problems)

        row = QHBoxLayout()
        row.addWidget(self._heading("LOG"), stretch=1)
        group = QButtonGroup(self)
        self.level_buttons = {}
        for key, text, _level in _LEVELS:
            btn = QPushButton(text)
            btn.setCheckable(True)
            btn.setChecked(key == self._level)
            btn.setMinimumHeight(34)
            btn.setStyleSheet(TOGGLE_STYLE + " QPushButton { padding: 0 10px; font-size: 12px; }")
            btn.clicked.connect(lambda _c=False, k=key: self._set_level(k))
            group.addButton(btn)
            row.addWidget(btn)
            self.level_buttons[key] = btn
        row.addWidget(_button("Refresh", self.refresh))
        root.addLayout(row)
        self.log = log_view([], height=260)
        root.addWidget(self.log, stretch=1)
        self.file_label = QLabel("")
        self.file_label.setWordWrap(True)
        self.file_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.file_label.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px;")
        root.addWidget(self.file_label)

        root.addWidget(self._heading("BUG REPORTS"))
        row = QHBoxLayout()
        label = QLabel("Send to")
        label.setStyleSheet(f"color: {TEXT_COLOR};")
        row.addWidget(label)
        self.contact = QLineEdit()
        self.contact.setMaxLength(254)
        self.contact.setMinimumHeight(38)
        self.contact.setPlaceholderText(support.DEFAULT_CONTACT)
        self.contact.setStyleSheet(
            f"QLineEdit {{ background-color: {APP_BG}; color: {TEXT_COLOR}; border: 1px solid {BORDER}; "
            f"border-radius: 4px; padding: 2px 8px; }} QLineEdit:focus {{ border: 1px solid {ACCENT}; }}")
        row.addWidget(self.contact, stretch=1)
        row.addWidget(_button("Report a Problem…", self.report_problem))
        row.addWidget(_button("Save Report", self.save_report))
        root.addLayout(row)
        note = QLabel("A problem that comes from a plugin goes to the plugin's author when the plugin gives "
                      "an address. Changes to the address are kept with Save.")
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px;")
        root.addWidget(note)
        self.message = QLabel("")
        self.message.setWordWrap(True)
        self.message.hide()
        root.addWidget(self.message)

        # Developer mode only (showEvent): try the dialog and the reports.
        self.simulate_box = QWidget()
        box = QVBoxLayout(self.simulate_box)
        box.setContentsMargins(0, 6, 0, 0)
        box.addWidget(self._heading("SIMULATE A PROBLEM (DEVELOPER MODE)"))
        row = QHBoxLayout()
        row.setSpacing(6)
        self.simulate_buttons = {}
        for name, (text, _title, _lines, _start) in problem_samples.SAMPLES.items():
            btn = _button(text, lambda _c=False, n=name: self.simulate(n))
            row.addWidget(btn)
            self.simulate_buttons[name] = btn
        btn = _button("Python error", self.simulate_python_error)
        row.addWidget(btn)
        self.simulate_buttons["python"] = btn
        btn = _button("Crash (closes the app)", self.simulate_crash)
        row.addWidget(btn)
        self.simulate_buttons["crash"] = btn
        row.addStretch(1)
        box.addLayout(row)
        root.addWidget(self.simulate_box)
        self.simulate_box.hide()
        self.revert()

    @staticmethod
    def _heading(text):
        label = QLabel(text)
        label.setStyleSheet(_SECTION)
        return label

    def bind(self, open_help=None, plugin_contact=None, crash_allowed=None):
        self._open_help = open_help
        self._plugin_contact = plugin_contact
        self._crash_allowed = crash_allowed

    # -- the settings dialog -----------------------------------------------------

    def revert(self):
        self.contact.setText(support.load_contact())
        self._say("")

    def reset_to_defaults(self):
        self.contact.setText(support.DEFAULT_CONTACT)
        self._say("The default address is kept with Save.", START_LINE_ORANGE)

    def save(self):
        """Keep the address; False (reason shown) when it isn't one."""
        text = self.contact.text().strip() or support.DEFAULT_CONTACT
        if text == support.load_contact():
            return True
        try:
            support.save_contact(text)
        except ValueError as exc:
            self._say(str(exc), STATUS_HIGH)
            return False
        self._say("")
        return True

    def showEvent(self, event):
        super().showEvent(event)
        self.simulate_box.setVisible(interface_config.load_developer_mode())
        self.refresh()

    # -- the log ------------------------------------------------------------------

    def _set_level(self, key):
        self._level = key
        self.refresh()

    def lines(self, min_level=logging.NOTSET):
        """This run's log lines (the newest _SHOWN_LINES)."""
        return app_log.recent_lines(min_level, _SHOWN_LINES)

    def refresh(self):
        level = dict((k, lv) for k, _t, lv in _LEVELS)[self._level]
        lines = self.lines(level)
        self.log.setPlainText("\n".join(lines) if lines else "(nothing yet)")
        bar = self.log.verticalScrollBar()
        bar.setValue(bar.maximum())
        self.file_label.setText(f"Log file: {app_log.logs_dir() / app_log.LOG_NAME}")
        self._fill_problems()

    def findings(self):
        return diagnosis.diagnose(self.lines())

    def _fill_problems(self):
        while self._problems.count():
            item = self._problems.takeAt(0)
            row = item.layout()
            if row is not None:
                while row.count():
                    widget = row.takeAt(0).widget()
                    if widget is not None:
                        widget.deleteLater()
            elif item.widget() is not None:
                item.widget().deleteLater()
        findings = self.findings()
        if not findings:
            label = QLabel("None: nothing in this run's log needs your attention.")
            label.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 12px;")
            self._problems.addWidget(label)
            return
        for k, finding in enumerate(findings[-_MAX_LISTED:]):
            row = QHBoxLayout()
            color = STATUS_HIGH if finding.severity == "error" else START_LINE_ORANGE
            name = QLabel(f"●  {finding.title}" + (f"  ({finding.where})" if finding.where else ""))
            name.setTextFormat(Qt.PlainText)
            name.setStyleSheet(f"color: {color};")
            row.addWidget(name, stretch=1)
            index = len(findings) - len(findings[-_MAX_LISTED:]) + k
            row.addWidget(_button("Details", lambda _c=False, i=index: self.show_details(i)))
            self._problems.addLayout(row)

    # -- reports ----------------------------------------------------------------------

    def _dialog(self, findings, lines, title=None, startup=False):
        return ProblemDialog(self, findings, lines, title=title, startup=startup,
                             open_help=self._open_help, plugin_contact=self._plugin_contact)

    def show_details(self, index):
        findings = self.findings()
        if not 0 <= index < len(findings):
            return
        ordered = [findings[index]] + [f for k, f in enumerate(findings) if k != index]
        self._dialog(ordered, self.lines()).exec()

    def report_problem(self):
        """The problem dialog with what was found (or none): the operator
        reads it, then sends it."""
        self.save()
        self._dialog(self.findings(), self.lines(), title="Report a problem").exec()

    def save_report(self):
        try:
            path = support.save_report(support.report_text(self.findings(), self.lines()))
        except OSError as exc:
            self._say(f"The report could not be saved: {exc}", STATUS_HIGH)
            return None
        self._say(f"Report saved: {path}", TEXT_COLOR)
        return path

    def _say(self, text, color=TEXT_COLOR):
        self.message.setText(text)
        self.message.setStyleSheet(f"color: {color}; font-weight: 600;")
        self.message.setVisible(bool(text))

    # -- simulations (Developer mode) ---------------------------------------------------

    def simulate(self, name):
        """One of problem_samples.SAMPLES: its lines go to the log (marked
        SIMULATED), then the dialog explains them."""
        _text, title, lines, startup = problem_samples.SAMPLES[name]
        log = logging.getLogger("lyemna.simulated")
        for line in lines:
            if problem_samples.SIMULATED in line:
                log.error("%s", line)
        dialog = self._dialog(diagnosis.diagnose(lines, include_reported=False), lines, title=title,
                              startup=startup)
        dialog.exec()
        self.refresh()
        return dialog

    def simulate_python_error(self):
        """An error nobody catches, raised in a timer as a broken button
        would: the main window's handler shows it (app_log hook)."""
        def broken():
            raise RuntimeError(f"({problem_samples.SIMULATED}) a button's code failed")
        QTimer.singleShot(0, broken)

    def simulate_crash(self):
        """A real native crash (a segfault), to try the next start's
        dialog. Only with the machine off: LinuxCNC keeps running without
        the screen, and the screen is how the operator stops a job."""
        allowed, reason = self._crash_allowed() if self._crash_allowed is not None else (True, "")
        if not allowed:
            show_error(self, "Crash refused", reason)
            return
        if not ask_confirm(self, "Simulate a crash",
                           "The controller will close at once, as in a real crash. At the next start it "
                           "explains what happened.\n\nClose it now?", "Crash", "Cancel", destructive=True):
            return
        logging.getLogger("lyemna.simulated").critical("(%s) crash on request (Settings › Logs)",
                                                        problem_samples.SIMULATED)
        import faulthandler  # noqa: PLC0415

        faulthandler._sigsegv()  # noqa: SLF001 - the documented way to test faulthandler
