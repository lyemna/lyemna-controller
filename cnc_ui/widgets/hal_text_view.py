# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The HAL section's HAL text panel (left of the graph, shown by the
graph tab bar's panel toggle): the open graph's HAL file as text,
read-only, with colours (hal_syntax.py), line numbers, the lines not saved
yet in a faint band and the selected node / pin / signal's lines marked.

It shows what Save would write: the files' lines with every edit made on
the graph, so an edit can be checked as HAL text before it is saved. The
text is not edited here (the graph edits it), so nothing can get the two
out of step."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPainter, QSyntaxHighlighter, QTextCharFormat
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from .. import hal_graph, hal_syntax
from ..theme import (
    APP_BG,
    BORDER,
    HAL_CHANGED_LINE_COLOR,
    HAL_CHANGED_LINE_OPACITY,
    HAL_SELECTED_COLOR,
    HAL_SELECTED_PIN_OPACITY,
    PANEL_BG,
    STATUS_MID,
    SYNTAX_COLORS,
    TEXT_COLOR,
    TEXT_MUTED,
)
from .gcode_editor import GcodeEditor

_MIN_W = 300               # the panel's narrowest (its splitter handle)
_COMBO_STYLE = (
    f"QComboBox {{ background-color: {APP_BG}; color: {TEXT_COLOR}; border: 1px solid {BORDER};"
    " border-radius: 4px; padding: 4px 8px; font-size: 13px; min-height: 30px; }"
    f"QComboBox QAbstractItemView {{ background-color: {APP_BG}; color: {TEXT_COLOR}; }}"
)


class HalSyntaxHighlighter(QSyntaxHighlighter):
    """HAL colours from the theme's syntax palette (hal_syntax.CATEGORY_COLORS).
    Takes (document, theme) like the G-code highlighter; the G-code theme
    from the editor settings is not used (its categories are G-code's)."""

    def __init__(self, document, theme=None):
        super().__init__(document)
        self._formats = {}
        for category, key in hal_syntax.CATEGORY_COLORS.items():
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(SYNTAX_COLORS.get(key, TEXT_COLOR)))
            if category in hal_syntax.BOLD:
                fmt.setFontWeight(QFont.Bold)
            if category in hal_syntax.ITALIC:
                fmt.setFontItalic(True)
            self._formats[category] = fmt

    def set_theme(self, theme):
        self.rehighlight()

    def highlightBlock(self, text):
        for start, length, category in hal_syntax.tokens(text):
            self.setFormat(start, length, self._formats[category])


class HalTextEditor(GcodeEditor):
    """The G-code editor's view (line numbers, font, zoom from the editor
    settings), read-only, with two kinds of marked lines."""

    def __init__(self, parent=None):
        super().__init__(parent, read_only=True, highlighter=HalSyntaxHighlighter)
        self.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        self.changed = set()        # 0-based lines not saved yet
        self.marked = []            # 0-based lines naming the selection
        self.clear_cursor_mark()

    def paintEvent(self, event):
        painter = QPainter(self.viewport())
        changed = QColor(HAL_CHANGED_LINE_COLOR)
        changed.setAlphaF(HAL_CHANGED_LINE_OPACITY)
        selected = QColor(HAL_SELECTED_COLOR)
        selected.setAlphaF(HAL_SELECTED_PIN_OPACITY)
        first = self.firstVisibleBlock().blockNumber()
        last = first + self.viewport().height() // max(1, self.fontMetrics().height()) + 2
        marked = set(self.marked)
        for number in range(first, last + 1):
            if number in marked or number in self.changed:
                block = self.document().findBlockByNumber(number)
                self._paint_row(painter, block, selected if number in marked else changed)
        painter.end()
        super().paintEvent(event)


class HalTextView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._doc = None
        self._labels = []           # the files shown in the chooser
        self._selection = (None, None)
        self.setObjectName("halTextPanel")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(f"QWidget#halTextPanel {{ background-color: {PANEL_BG}; }}")
        self.setMinimumWidth(_MIN_W)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        row = QHBoxLayout()
        title = QLabel("HAL text")
        title.setStyleSheet(f"color: {TEXT_COLOR}; font-size: 14px; font-weight: 700;")
        row.addWidget(title)
        self.files = QComboBox()
        self.files.setStyleSheet(_COMBO_STYLE)
        self.files.currentIndexChanged.connect(self._file_picked)
        row.addWidget(self.files, stretch=1)
        self.state = QLabel("")
        self.state.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 12px;")
        row.addWidget(self.state)
        layout.addLayout(row)
        self.editor = HalTextEditor()
        self.editor.setStyleSheet(self.editor.styleSheet()
                                  + f"QPlainTextEdit {{ border: 1px solid {BORDER}; border-radius: 4px; }}")
        layout.addWidget(self.editor, stretch=1)
        hint = QLabel("What Save writes: the file with the graph's edits (lines not saved yet in "
                      "yellow, the selection's lines in blue). Edit on the graph; this text is read-only.")
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 12px;")
        layout.addWidget(hint)

    def current_file(self):
        return self.files.currentIndex()

    def set_document(self, doc):
        """Show `doc`'s files (None: nothing open); keeps the file shown
        when the same files are still open."""
        self._doc = doc
        labels = [f.label for f in doc.files] if doc is not None else []
        if labels != self._labels:
            self._labels = labels
            self.files.blockSignals(True)
            self.files.clear()
            self.files.addItems(labels)
            self.files.setCurrentIndex(0 if labels else -1)
            self.files.blockSignals(False)
            self.files.setVisible(len(labels) > 1)
        self.refresh()

    def _file_picked(self, _index):
        self.refresh()
        self._mark(*self._selection, scroll=True, may_switch=False)

    def refresh(self):
        """The shown file's text as it is now (after a graph edit)."""
        index = self.files.currentIndex()
        if self._doc is None or not 0 <= index < len(self._doc.files):
            self._set_text("")
            self.editor.changed = set()
            self.state.setText("")
            return
        f = self._doc.files[index]
        if not f.readable:
            self._set_text("")
            self.editor.changed = set()
            self.state.setText(f"{f.label}: {f.note}")
            self.state.setStyleSheet(f"color: {STATUS_MID}; font-size: 12px;")
            return
        self._set_text("\n".join(f.lines))
        self.editor.changed = hal_syntax.changed_lines(self._doc.saved_lines(index), f.lines)
        count = len(self.editor.changed)
        if count:
            self.state.setText(f"Not saved · {count} line{'s' if count != 1 else ''} changed")
            self.state.setStyleSheet(f"color: {STATUS_MID}; font-size: 12px;")
        else:
            self.state.setText(f"{len(f.lines)} lines · saved")
            self.state.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 12px;")
        self.editor.viewport().update()

    def _set_text(self, text):
        if self.editor.toPlainText() == text:
            return
        # Keep the place in the file across an edit.
        bar = self.editor.verticalScrollBar()
        top = bar.value()
        self.editor.setPlainText(text)
        bar.setValue(min(top, bar.maximum()))
        self.editor.clear_cursor_mark()

    def show_selection(self, kind, name, graph):
        """Mark the lines that name the graph's selection (and show the
        first): a node's pins and functions, a pin, a signal; an Input /
        Output node or its pin stands for its signal."""
        what, target = None, None
        if kind == "node" and name in graph.nodes:
            node = graph.nodes[name]
            what, target = ("signal", node.title) if node.kind != "comp" else ("node", name)
        elif kind == "pin" and name in graph.pins:
            pin = graph.pins[name]
            node = graph.nodes.get(pin.node)
            if node is not None and node.kind != "comp":
                what, target = "signal", pin.signal or node.title
            else:
                what, target = "pin", name
        elif kind == "signal" and name in graph.signals:
            what, target = "signal", name
        if target is not None and target.startswith(hal_graph.SIG_PREFIX):
            target = target[len(hal_graph.SIG_PREFIX):]
        changed = (what, target) != self._selection
        self._selection = (what, target)
        # A new selection is shown (scrolled to, in its file); the same one
        # after an edit only has its marks moved.
        self._mark(what, target, scroll=changed, may_switch=changed)

    def _mark(self, what, target, scroll, may_switch):
        if self._doc is None or target is None:
            self.editor.marked = []
            self.editor.viewport().update()
            return
        index = self.files.currentIndex()
        hits = self._hits(index, what, target)
        if not hits and may_switch:
            # Another of the machine's files names it: show that one.
            for other in range(len(self._doc.files)):
                if other != index and self._hits(other, what, target):
                    self.files.blockSignals(True)
                    self.files.setCurrentIndex(other)
                    self.files.blockSignals(False)
                    self.refresh()
                    self._mark(what, target, scroll=True, may_switch=False)
                    return
        self.editor.marked = hits
        if hits and scroll:
            block = self.editor.document().findBlockByNumber(hits[0])
            cursor = self.editor.textCursor()
            cursor.setPosition(block.position())
            self.editor.setTextCursor(cursor)
            self.editor.centerCursor()
            self.editor.clear_cursor_mark()
        self.editor.viewport().update()

    def _hits(self, index, what, target):
        if not 0 <= index < len(self._doc.files):
            return []
        return hal_syntax.lines_naming(self._doc.files[index].lines, target, what)
