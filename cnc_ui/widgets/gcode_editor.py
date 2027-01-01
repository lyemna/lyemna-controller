# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
import re

from PySide6.QtCore import QRect, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QPainter,
    QSyntaxHighlighter,
    QTextCharFormat,
)
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPlainTextDocumentLayout,
    QPlainTextEdit,
    QSlider,
    QWidget,
)

from ..theme import (
    ACCENT,
    BORDER,
    BUTTON_HOVER,
    PANEL_BG,
    TOOLPATH_SELECTED_LINE_COLOR,
    TEXT_COLOR,
    DISABLED_TEXT,
    SYNTAX_COLORS,
)

# Default G-code syntax palette (per interface theme, theme.SYNTAX_COLORS). Kept as plain hex strings (not QColor) so
# this can be stored/round-tripped through QSettings the same way the
# radial menu's config does. Every G-code is bold blue, M-codes pink, T bold
# orange, S purple, F yellow, and all axis/parameter words (X Y Z, U W,
# R P Q, I J K, ...) green; N-words and comments are muted gray. The
# categories stay separate so the editor settings page can still recolor
# any one of them.
_G_CODE_BLUE = SYNTAX_COLORS["g_code"]
_WORD_GREEN = SYNTAX_COLORS["word"]
DEFAULT_SYNTAX_THEME = {
    "rapid": _G_CODE_BLUE,     # G0/G00
    "linear": _G_CODE_BLUE,    # G1/G01
    "arc": _G_CODE_BLUE,       # G2/G3/G02/G03
    "motion": _G_CODE_BLUE,    # any other G-code (G4, G21, G71, G90, ...)
    "m_code": SYNTAX_COLORS["m_code"],  # M-codes (M3, M5, M8, ...) - pink
    "feed": SYNTAX_COLORS["feed"],  # F words - yellow
    "speed": SYNTAX_COLORS["speed"],  # S words - purple
    "x": _WORD_GREEN,          # X words
    "y": _WORD_GREEN,          # Y words
    "z": _WORD_GREEN,          # Z words
    "coordinate": _WORD_GREEN, # other axis/parameter words: A B C U V W I J K P Q R ...
    "tool": SYNTAX_COLORS["tool"],  # T (tool select) words - orange
    "line_number": SYNTAX_COLORS["line_number"],  # N-words
    "comment": SYNTAX_COLORS["comment"],  # (...) and ; comments - italic
    "number": SYNTAX_COLORS["number"],  # bare numeric literals
    "default": TEXT_COLOR,
}

_TOKEN_PATTERNS = [
    ("comment", re.compile(r"\([^)]*\)|;.*$")),
    ("line_number", re.compile(r"\bN\d+\b", re.IGNORECASE)),
    ("rapid", re.compile(r"\bG0*0\b", re.IGNORECASE)),
    ("linear", re.compile(r"\bG0*1\b", re.IGNORECASE)),
    ("arc", re.compile(r"\bG0*[23]\b", re.IGNORECASE)),
    ("motion", re.compile(r"\bG0*\d+(\.\d+)?\b", re.IGNORECASE)),
    ("m_code", re.compile(r"\bM0*\d+\b", re.IGNORECASE)),
    ("x", re.compile(r"\bX[-+]?\d*\.?\d+\b", re.IGNORECASE)),
    ("y", re.compile(r"\bY[-+]?\d*\.?\d+\b", re.IGNORECASE)),
    ("z", re.compile(r"\bZ[-+]?\d*\.?\d+\b", re.IGNORECASE)),
    ("coordinate", re.compile(r"\b[ABCUVWIJKPQRLDHE][-+]?\d*\.?\d+\b", re.IGNORECASE)),
    ("feed", re.compile(r"\bF[-+]?\d*\.?\d+\b", re.IGNORECASE)),
    ("speed", re.compile(r"\bS[-+]?\d*\.?\d+\b", re.IGNORECASE)),
    ("tool", re.compile(r"\bT[-+]?\d*\.?\d+\b", re.IGNORECASE)),
    ("number", re.compile(r"[-+]?\d*\.?\d+")),
]


class GcodeSyntaxHighlighter(QSyntaxHighlighter):
    """Colors G/M-codes, axis words, feed/speed words, line numbers, and
    comments. The color for each token category comes from `theme`
    (see DEFAULT_SYNTAX_THEME), so the editor settings page can swap
    palettes by constructing a new highlighter with a different dict.
    """

    def __init__(self, document, theme=None):
        super().__init__(document)
        self._formats = {}
        self.set_theme(theme or DEFAULT_SYNTAX_THEME)

    def set_theme(self, theme):
        self._formats = {}
        for category, color in theme.items():
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(color))
            if category in ("rapid", "linear", "arc", "motion", "tool"):
                fmt.setFontWeight(QFont.Bold)
            if category == "comment":
                fmt.setFontItalic(True)
            self._formats[category] = fmt
        self.rehighlight()

    def highlightBlock(self, text):
        # Comments are matched first and win outright over anything inside
        # them; every other category is matched against what's left after
        # masking comments out, so e.g. an X inside a comment never gets
        # colored as a coordinate word.
        comment_ranges = []
        for match in _TOKEN_PATTERNS[0][1].finditer(text):
            start, end = match.span()
            self.setFormat(start, end - start, self._formats.get("comment", self._formats["default"]))
            comment_ranges.append((start, end))

        def in_comment(pos):
            return any(start <= pos < end for start, end in comment_ranges)

        # Tracks every position already colored by a more specific category
        # (letter + its trailing digits, e.g. all of "X10") so the trailing
        # "number" pass - which exists only to color bare numeric literals
        # nothing else matched, like an F-less feed rate - never overwrites
        # them. Without this, setFormat's last-write-wins per character
        # meant e.g. "G1"'s G got motion's color but the "1" fell through
        # to plain "number" gray instead of also being motion-colored.
        #
        # "motion" also runs after rapid/linear/arc specifically so it can
        # skip ranges they already claimed (e.g. G0/G1/G2/G3) and only
        # color the G-codes none of those three more specific patterns
        # matched (G4, G20/G21, G90, ...).
        claimed = [False] * len(text)

        for category, pattern in _TOKEN_PATTERNS[1:]:
            fmt = self._formats.get(category, self._formats["default"])
            for match in pattern.finditer(text):
                start, end = match.span()
                if in_comment(start):
                    continue
                if category in ("number", "motion") and any(claimed[start:end]):
                    continue
                self.setFormat(start, end - start, fmt)
                for i in range(start, end):
                    claimed[i] = True


class _LineNumberArea(QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self):
        return QSize(self._editor.line_number_area_width(), 0)

    def paintEvent(self, event):
        self._editor.paint_line_numbers(event)


class _SpacedDocumentLayout(QPlainTextDocumentLayout):
    """QPlainTextEdit ignores QTextBlockFormat line height and margins, so
    extra line spacing is added by making every block report a taller
    bounding rect - the editor paints, scrolls and hit-tests by it."""

    def __init__(self, document):
        super().__init__(document)
        self.extra = 0

    def blockBoundingRect(self, block):
        rect = super().blockBoundingRect(block)
        return QRectF(rect.x(), rect.y(), rect.width(), rect.height() + self.extra)


class GcodeEditor(QPlainTextEdit):
    """A QPlainTextEdit with a line-number gutter, G-code syntax
    highlighting, and a highlight_line() method for showing which line is
    currently executing during playback.
    """

    def __init__(self, parent=None, read_only=False, highlighter=None):
        """`highlighter`: a QSyntaxHighlighter class taking (document,
        theme) for another language (the HAL text preview); G-code by
        default."""
        super().__init__(parent)
        self.setReadOnly(read_only)
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.setStyleSheet(
            "QPlainTextEdit {"
            f"background-color: {PANEL_BG}; color: {TEXT_COLOR}; border: none;"
            "}"
        )

        # Imported lazily: gcode_editor_config imports DEFAULT_SYNTAX_THEME
        # from this module, so importing it back at module level here
        # would be circular.
        from ..gcode_editor_config import load_editor_settings
        settings = load_editor_settings()

        self._spaced_layout = _SpacedDocumentLayout(self.document())
        self.document().setDocumentLayout(self._spaced_layout)

        # Font size from the editor settings; the text zoom scales it.
        self._font_family = settings["font_family"]
        self._base_point_size = settings["font_size"]
        self._zoom = 100
        self._apply_font()

        self._highlighter = (highlighter or GcodeSyntaxHighlighter)(self.document(), settings["syntax_theme"])
        self._line_number_area = _LineNumberArea(self)
        self._current_line = 0

        self.blockCountChanged.connect(self._update_line_number_area_width)
        self.updateRequest.connect(self._update_line_number_area)
        # The cursor line is marked (row highlight, coloured number) until
        # clear_cursor_mark(); moving the cursor marks it again.
        self._mark_cursor = True
        self.cursorPositionChanged.connect(self._on_cursor_moved)
        self._update_line_number_area_width(0)

    def _on_cursor_moved(self):
        self._mark_cursor = True
        self.viewport().update()
        self._line_number_area.update()

    def mousePressEvent(self, event):
        before = self.textCursor().position()
        super().mousePressEvent(event)
        # A tap where the unmarked cursor already is moves nothing, so no
        # cursorPositionChanged: send it, the line is picked again.
        if not self._mark_cursor and self.textCursor().position() == before:
            self.cursorPositionChanged.emit()

    def clear_cursor_mark(self):
        """Show no selected line (a cancelled Start from line): the cursor
        stays where it is, unmarked, until it moves again."""
        self._mark_cursor = False
        self.viewport().update()
        self._line_number_area.update()

    # Extra space between lines, as a fraction of the font's line height.
    _LINE_SPACING = 0.6

    def _update_line_spacing(self):
        self._spaced_layout.extra = round(self.fontMetrics().height() * self._LINE_SPACING)
        self._spaced_layout.requestUpdate()

    def reload_settings(self):
        """Re-read font/theme from QSettings; call after the editor
        settings page (once built) saves changes."""
        from ..gcode_editor_config import load_editor_settings
        settings = load_editor_settings()
        self.set_font(settings["font_family"], settings["font_size"])
        self.set_syntax_theme(settings["syntax_theme"])

    def set_font(self, family, point_size):
        self._font_family = family
        self._base_point_size = point_size
        self._apply_font()

    def set_zoom(self, percent):
        """Text zoom in percent of the settings' font size (the zoom bar)."""
        if percent != self._zoom:
            self._zoom = percent
            self._apply_font()

    def zoom(self):
        return self._zoom

    def _apply_font(self):
        # Fractional point sizes zoom smoothly; never below 4 pt, where
        # Qt clamps anyway and the gutter width would be off.
        size = max(4.0, self._base_point_size * self._zoom / 100.0)
        font = QFont(self._font_family)
        font.setPointSizeF(size)
        font.setStyleHint(QFont.Monospace)
        self.setFont(font)
        self._update_line_spacing()
        if hasattr(self, "_line_number_area"):
            self._update_line_number_area_width(0)

    def set_syntax_theme(self, theme):
        self._highlighter.set_theme(theme)

    def line_number_area_width(self):
        digits = max(2, len(str(max(1, self.blockCount()))))
        return 10 + self.fontMetrics().horizontalAdvance("9") * digits

    def highlight_line(self, line_no):
        """Highlight `line_no` (1-indexed) as the currently-executing
        line; pass 0 to clear."""
        self._current_line = line_no
        self.viewport().update()
        if line_no > 0:
            block = self.document().findBlockByNumber(line_no - 1)
            if block.isValid():
                cursor = self.textCursor()
                cursor.setPosition(block.position())
                self.setTextCursor(cursor)
                self.centerCursor()

    SEARCH_MAX_LENGTH = 64

    def search(self, query):
        """Go to a line (`query` is a number) or to the next line holding
        `query` (any case), wrapping round to the top. Selects that line
        and centres it; False when there is no such line. A line picked in
        the Load File view is also the Start from line choice."""
        query = (query or "").strip()[: self.SEARCH_MAX_LENGTH]
        if not query:
            return False
        if query.isdigit():
            block = self.document().findBlockByNumber(int(query) - 1)
        else:
            block = self._find_block(query.lower())
        if block is None or not block.isValid():
            return False
        cursor = self.textCursor()
        cursor.setPosition(block.position())
        self.setTextCursor(cursor)
        self.centerCursor()
        return True

    def _find_block(self, needle):
        # From the line after the cursor, then from the top: a repeated
        # search walks through every match.
        start = self.textCursor().block()
        block = start.next()
        while True:
            if not block.isValid():
                block = self.document().firstBlock()
            if needle in block.text().lower():
                return block
            if block == start:
                return None
            block = block.next()

    _SELECTED_LINE_COLOR = QColor(BUTTON_HOVER)
    _EXECUTING_LINE_COLOR = QColor(ACCENT).darker(160)

    def paintEvent(self, event):
        # Row highlights are painted under the text, across the full row
        # including the extra line spacing (ExtraSelection would only cover
        # the text's own height). The executing line wins over the
        # selected (cursor) line when they're the same.
        painter = QPainter(self.viewport())
        if self._mark_cursor:
            self._paint_row(painter, self.textCursor().block(), self._SELECTED_LINE_COLOR)
        if self._current_line > 0:
            block = self.document().findBlockByNumber(self._current_line - 1)
            self._paint_row(painter, block, self._EXECUTING_LINE_COLOR)
        painter.end()
        super().paintEvent(event)

    def _paint_row(self, painter, block, color):
        if not block.isValid():
            return
        rect = self.blockBoundingGeometry(block).translated(self.contentOffset())
        # Text sits at the top of its taller row; shift up by half the
        # spacing so it's centred in the highlight.
        top = rect.top() - self._spaced_layout.extra / 2.0
        painter.fillRect(QRectF(0, top, self.viewport().width(), rect.height()), color)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        rect = self.contentsRect()
        self._line_number_area.setGeometry(
            QRect(rect.left(), rect.top(), self.line_number_area_width(), rect.height())
        )

    def _update_line_number_area_width(self, _count):
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)

    def _update_line_number_area(self, rect, dy):
        if dy:
            self._line_number_area.scroll(0, dy)
        else:
            self._line_number_area.update(0, rect.y(), self._line_number_area.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._update_line_number_area_width(0)

    def paint_line_numbers(self, event):
        painter = QPainter(self._line_number_area)
        # Same font as the code, so each number shares its line's baseline.
        painter.setFont(self.font())
        painter.fillRect(event.rect(), QColor(PANEL_BG))
        painter.setPen(QColor(BORDER))
        painter.drawLine(
            self._line_number_area.width() - 1, event.rect().top(),
            self._line_number_area.width() - 1, event.rect().bottom(),
        )

        cursor_block = self.textCursor().blockNumber() if self._mark_cursor else -1
        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = int(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + int(self.blockBoundingRect(block).height())

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                number = str(block_number + 1)
                # Executing line: accent. Selected (cursor) line: the 3D
                # view's selected line colour, so the two read as one.
                if (block_number + 1) == self._current_line:
                    color = ACCENT
                elif block_number == cursor_block:
                    color = TOOLPATH_SELECTED_LINE_COLOR
                else:
                    color = DISABLED_TEXT
                painter.setPen(QColor(color))
                painter.drawText(
                    0, top, self._line_number_area.width() - 6, self.fontMetrics().height(),
                    Qt.AlignRight, number,
                )
            block = block.next()
            top = bottom
            bottom = top + int(self.blockBoundingRect(block).height())
            block_number += 1


class GcodeZoomBar(QWidget):
    """Text zoom for a GcodeEditor (or anything with set_zoom(percent),
    like the Help page's documents): a slider and the percentage, compact
    enough to sit in the tab's header row next to its buttons. The zoom is
    saved per view (gcode_editor_config.ZOOM_VIEWS) so it survives a
    restart and a theme change (which rebuilds this widget)."""

    _HEIGHT = 38      # touch target, like the header buttons
    _SLIDER_WIDTH = 130

    def __init__(self, editor, view, parent=None, height=None):
        super().__init__(parent)
        from ..gcode_editor_config import (
            ZOOM_MAX, ZOOM_MIN, ZOOM_STEP, load_zoom,
        )
        self._editor = editor
        self._view = view

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self._slider = QSlider(Qt.Horizontal)
        self._slider.setRange(ZOOM_MIN, ZOOM_MAX)
        self._slider.setSingleStep(ZOOM_STEP)
        self._slider.setPageStep(ZOOM_STEP)
        # `height`: shorter in a tab bar's corner (the Help page). The bar
        # keeps the touch height; the slider itself keeps its natural
        # height and is centred, because some styles (Windows 11) draw the
        # groove at the top of a taller slider, above the "100%".
        bar_height = height or self._HEIGHT
        self.setFixedHeight(bar_height)
        self._slider.setFixedWidth(self._SLIDER_WIDTH)
        self._slider.setFixedHeight(min(bar_height, self._slider.sizeHint().height()))
        self._slider.setToolTip("Text size of the program")

        self._value_label = QLabel()
        self._value_label.setStyleSheet(f"color: {TEXT_COLOR};")
        self._value_label.setMinimumWidth(44)
        self._value_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self._value_label.setToolTip("Text size of the program")

        layout.addWidget(self._slider, alignment=Qt.AlignVCenter)
        layout.addWidget(self._value_label, alignment=Qt.AlignVCenter)

        self._step = ZOOM_STEP
        # The saved value is shown, not saved again: each save writes the
        # settings file, and the UI rebuild (theme, layout) makes several
        # of these bars.
        self._slider.setValue(load_zoom(view))
        self._slider.valueChanged.connect(self._on_value)
        self._apply(self._slider.value())

    def retarget(self, editor, view, minimum, maximum, step, value):
        """Drive another target with its own range (the Help page: text
        size on Manual / G-code, the drawing's zoom on Drawings). `view`
        None: the value isn't saved (a drawing opens at Fit)."""
        self._editor = editor
        self._view = view
        self._step = step
        self._slider.blockSignals(True)
        self._slider.setRange(minimum, maximum)
        self._slider.setSingleStep(step)
        self._slider.setPageStep(step)
        self._slider.setValue(value)
        self._slider.blockSignals(False)
        self._apply(self._slider.value())

    def show_value(self, value):
        """Follow a zoom the target changed itself, without sending it
        back (or saving it)."""
        self._slider.blockSignals(True)
        self._slider.setValue(value)
        self._slider.blockSignals(False)
        self._value_label.setText(f"{self._slider.value()}%")

    def zoom_in(self):
        self._slider.setValue(self._snapped(self._slider.value() + self._step))

    def zoom_out(self):
        self._slider.setValue(self._snapped(self._slider.value() - self._step))

    def _snapped(self, value):
        # Whole steps (100, 110, ...) even after a drag.
        return round(value / self._step) * self._step

    def _apply(self, value):
        self._editor.set_zoom(value)
        self._value_label.setText(f"{value}%")

    def _on_value(self, value):
        from ..gcode_editor_config import save_zoom
        self._apply(value)
        if self._view is not None:
            save_zoom(self._view, value)
