# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The problem dialog: what went wrong, in plain words, and what to do.

Like AXIS's "LinuxCNC terminated with an error" window, but explained:
for each problem found (diagnosis.Finding) WHAT HAPPENED, WHY, HOW TO FIX
(steps) and WHERE (a file and line), then the log with the problem's
lines marked and scrolled to. Buttons: Help (the manual's
troubleshooting section for it), Send Bug Report (the operator's mail
program, to Lyemna or the plugin's author: support.py), Save Report,
Copy, and Close (Quit when the controller could not start).

Used at start (main.py's launcher, when LinuxCNC fails; and the last
session's crash), for an error nobody caught while running, and from
Settings › Logs.
"""

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QGuiApplication, QTextCursor, QTextFormat
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .. import diagnosis, support
from ..theme import (
    ACCENT_TEXT,
    APP_BG,
    BORDER,
    START_LINE_ORANGE,
    STATUS_HIGH,
    STOP_RED,
    TEXT_COLOR,
    TEXT_MUTED,
    TOGGLE_STYLE,
)
from .message_dialog import FramelessDialog, dialog_button, title_label

_WIDTH = 900
_LOG_HEIGHT = 120     # its least: it takes the room the explanation leaves
_MAX_CHIPS = 6
_SECTION = f"color: {TEXT_MUTED}; font-size: 11px; font-weight: 700; letter-spacing: 1px; background: transparent;"
_TEXT = f"color: {TEXT_COLOR}; background: transparent;"


def _label(text, style=_TEXT, wrap=True, width=0):
    label = QLabel(text)
    label.setTextFormat(Qt.PlainText)     # log text is never rich text
    label.setWordWrap(wrap)
    if width:
        # Wrapped text in a dialog sized by adjustSize (which keeps a
        # window within 2/3 of the screen): a known width and its real
        # height as the minimum, or Qt squeezes it to one line and cuts
        # the rest. The log view gives way instead (it scrolls).
        label.setFixedWidth(width)
        label.ensurePolished()      # the stylesheet's font size, measured
        label.setMinimumHeight(label.heightForWidth(width))
    label.setStyleSheet(style)
    label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return label


def mark_lines(view, indices, color=STATUS_HIGH):
    """Mark these lines of a QPlainTextEdit (a tinted full-width band) and
    scroll the first one to the middle."""
    selections = []
    tint = QColor(color)
    tint.setAlpha(70)
    document = view.document()
    for index in sorted({i for i in indices if 0 <= i < document.blockCount()}):
        selection = QTextEdit.ExtraSelection()
        selection.format.setBackground(tint)
        selection.format.setProperty(QTextFormat.FullWidthSelection, True)
        selection.cursor = QTextCursor(document.findBlockByNumber(index))
        selections.append(selection)
    view.setExtraSelections(selections)
    if selections:
        view.setTextCursor(selections[0].cursor)
        view.centerCursor()


def log_view(lines, height=_LOG_HEIGHT):
    """The log, read only, in a fixed-width font."""
    view = QPlainTextEdit()
    view.setReadOnly(True)
    view.setLineWrapMode(QPlainTextEdit.NoWrap)
    font = QFont("monospace")
    font.setStyleHint(QFont.TypeWriter)
    font.setPixelSize(12)
    view.setFont(font)
    view.setStyleSheet(f"QPlainTextEdit {{ background-color: {APP_BG}; color: {TEXT_COLOR}; "
                       f"border: 1px solid {BORDER}; border-radius: 4px; }}")
    view.setPlainText("\n".join(lines))
    if height:
        view.setMinimumHeight(height)
    return view


class ProblemDialog(FramelessDialog):
    """`findings` (diagnosis.Finding, the first shown), the `lines` they
    point into. `startup`: the controller could not start (Close reads
    Quit). `open_help(heading)` shows the manual there (default: a small
    manual window); `plugin_contact(plugin) -> (email, name)` routes a
    plugin's problem to its author."""

    def __init__(self, parent, findings, lines, title=None, startup=False, open_help=None,
                 plugin_contact=None):
        super().__init__(parent, title or "Problem")
        self._findings = list(findings) or [diagnosis.Finding(
            "no_known_problem", "No known problem found",
            "Nothing in the log matches a known problem.",
            "The log below is all there is; a bug report sends it to support.",
            ["Send a bug report, and say what you were doing."], help="Still stuck?")]
        self._lines = list(lines)
        self._open_help = open_help
        self._plugin_contact = plugin_contact
        self._report_path = None
        self._current = 0
        self.panel.setFixedWidth(_WIDTH)
        layout = self.panel_layout
        layout.setSpacing(10)

        header = QHBoxLayout()
        badge = QLabel("✕")
        badge.setFixedSize(36, 36)
        badge.setAlignment(Qt.AlignCenter)
        badge.setStyleSheet(f"background-color: {STOP_RED}; color: {ACCENT_TEXT}; border-radius: 18px; "
                            "font-size: 18px; font-weight: 700;")
        header.addWidget(badge, alignment=Qt.AlignTop)
        heading = QVBoxLayout()
        heading.setSpacing(2)
        heading.addWidget(title_label(title or ("The controller could not start" if startup
                                                else "The controller has a problem")))
        n = len(self._findings)
        heading.addWidget(_label(f"{n} problem{'s' if n != 1 else ''} found. "
                                 "Each one says what happened, why, and how to fix it.",
                                 f"color: {TEXT_MUTED}; font-size: 12px; background: transparent;"))
        header.addLayout(heading, stretch=1)
        layout.addLayout(header)

        # One chip per problem when there are several.
        self.chips = []
        if n > 1:
            row = QHBoxLayout()
            row.setSpacing(6)
            group = QButtonGroup(self)
            for k, finding in enumerate(self._findings[:_MAX_CHIPS]):
                chip = QPushButton(f"{k + 1}. {finding.title}")
                chip.setCheckable(True)
                chip.setChecked(k == 0)
                chip.setMinimumHeight(34)
                chip.setStyleSheet(TOGGLE_STYLE + " QPushButton { font-size: 12px; padding: 0 10px; }")
                chip.clicked.connect(lambda _c=False, i=k: self.show_finding(i))
                group.addButton(chip)
                row.addWidget(chip)
                self.chips.append(chip)
            row.addStretch(1)
            layout.addLayout(row)

        self._body = QWidget()
        self._body.setStyleSheet("background: transparent;")
        self._body_layout = QVBoxLayout(self._body)
        self._body_layout.setContentsMargins(0, 0, 0, 0)
        self._body_layout.setSpacing(4)
        layout.addWidget(self._body)

        layout.addWidget(_label("LOG", _SECTION))
        self.log = log_view(self._lines)
        layout.addWidget(self.log, stretch=1)

        self.status = _label("", f"color: {START_LINE_ORANGE}; font-size: 12px; background: transparent;")
        self.status.hide()
        layout.addWidget(self.status)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.help_button = dialog_button("Help", "reject")
        self.help_button.clicked.connect(self._help)
        buttons.addWidget(self.help_button)
        self.report_button = dialog_button("Send Bug Report", "accept")
        self.report_button.clicked.connect(self.send_report)
        buttons.addWidget(self.report_button)
        save = dialog_button("Save Report", "reject")
        save.clicked.connect(self.save_report)
        buttons.addWidget(save)
        copy = dialog_button("Copy", "reject")
        copy.clicked.connect(self._copy)
        buttons.addWidget(copy)
        buttons.addStretch(1)
        close = dialog_button("Quit" if startup else "Close", "reject")
        close.clicked.connect(self.reject)
        buttons.addWidget(close)
        layout.addLayout(buttons)
        self.show_finding(0)

    # -- one problem ---------------------------------------------------------------

    def showEvent(self, event):
        super().showEvent(event)
        # The marked line in view: centring before the view had its size
        # (in show_finding, at build) did nothing.
        QTimer.singleShot(0, self.log.centerCursor)

    def current(self):
        return self._findings[self._current]

    def show_finding(self, index):
        self._current = max(0, min(index, len(self._findings) - 1))
        finding = self.current()
        body = self._body_layout
        while body.count():
            item = body.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        color = STATUS_HIGH if finding.severity == "error" else START_LINE_ORANGE
        margins = self.panel_layout.contentsMargins()
        width = _WIDTH - margins.left() - margins.right() - 4   # the panel's border
        body.addWidget(_label(finding.title, f"color: {color}; font-size: 15px; font-weight: 700; "
                                             "background: transparent;"))
        if finding.plugin:
            body.addWidget(_label(f"From the plugin “{finding.plugin}”: its author gets the bug report.",
                                  f"color: {TEXT_MUTED}; font-size: 12px; background: transparent;", width=width))
        for heading, text in (("WHAT HAPPENED", finding.what), ("WHY", finding.why)):
            if text:
                body.addWidget(_label(heading, _SECTION))
                body.addWidget(_label(text, width=width))
        if finding.fix:
            body.addWidget(_label("HOW TO FIX", _SECTION))
            for k, step in enumerate(finding.fix, 1):
                body.addWidget(_label(f"{k}.  {step}", width=width))
        if finding.where:
            body.addWidget(_label("WHERE", _SECTION))
            body.addWidget(_label(finding.where, f"color: {START_LINE_ORANGE}; font-family: monospace; "
                                                 "background: transparent;"))
        for k, chip in enumerate(self.chips):
            chip.setChecked(k == self._current)
        mark_lines(self.log, finding.lines)
        self.help_button.setEnabled(bool(finding.help))
        to, name = support.contact_for(finding, self._plugin_contact)
        self.report_button.setToolTip(f"An e-mail to {name} ({to}), in your mail program")

    # -- buttons ---------------------------------------------------------------------

    def _help(self):
        heading = self.current().help
        if self._open_help is not None:
            self.accept()       # the Help page is behind this dialog
            self._open_help(heading)
            return
        show_manual_section(self, diagnosis.TROUBLESHOOTING, heading)

    def report_text(self):
        return support.report_text(self._findings, self._lines)

    def save_report(self):
        try:
            self._report_path = support.save_report(self.report_text())
        except OSError as exc:
            self._say(f"The report could not be saved: {exc}")
            return None
        self._say(f"Report saved: {self._report_path}")
        return self._report_path

    def send_report(self):
        """Save the report, then open an e-mail to the right contact in the
        operator's mail program (nothing is sent without them)."""
        path = self.save_report()
        to, name = support.contact_for(self.current(), self._plugin_contact)
        try:
            url = support.mailto_url(to, self.current(), path)
        except ValueError as exc:
            self._say(str(exc))
            return False
        if QDesktopServices.openUrl(QUrl(url)):
            self._say(f"An e-mail to {name} ({to}) opened in your mail program. "
                      f"Attach the report: {path}")
            return True
        # No mail program here (a kiosk): the address goes to the clipboard.
        QGuiApplication.clipboard().setText(to)
        self._say(f"No mail program opened. Write to {to} (copied) from another computer and attach "
                  f"the report: {path} (a USB stick can carry it).")
        return False

    def _copy(self):
        QGuiApplication.clipboard().setText(self.report_text())
        self._say("The report is copied: paste it in an e-mail or a message.")

    def _say(self, text):
        self.status.setText(text)
        self.status.show()


def show_manual_section(parent, chapter, heading):
    """The manual's chapter at `heading`, in a window of its own (when
    there is no main window: at start)."""
    from .help_page import DOCS_DIR, DocBrowser, chapter_title  # noqa: PLC0415

    path = DOCS_DIR / chapter
    dialog = FramelessDialog(parent, "Help")
    browser = DocBrowser([(chapter_title(path), path)] if path.is_file() else [])
    browser.setMinimumSize(760, 520)
    dialog.panel_layout.addWidget(browser)
    close = dialog_button("Close", "reject")
    close.clicked.connect(dialog.reject)
    dialog.panel_layout.addWidget(close, alignment=Qt.AlignRight)
    if heading:
        find_heading(browser.browser, heading)
    dialog.exec()


def find_heading(browser, heading):
    """Scroll a QTextBrowser to a heading's text (Qt gives Markdown
    headings no anchors)."""
    cursor = browser.document().find(heading)
    if not cursor.isNull():
        browser.setTextCursor(cursor)
        browser.ensureCursorVisible()
        # The heading at the top, not just in view.
        bar = browser.verticalScrollBar()
        bar.setValue(min(bar.maximum(), browser.cursorRect().top() + bar.value() - 8))
        return True
    return False
