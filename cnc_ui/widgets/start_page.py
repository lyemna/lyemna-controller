# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The Design section's Start page: what shows before a project is open,
and when the top bar's Start is tapped. It takes the left column's place
and the pages column is hidden, so the cards get the room.

    | Back to <project>  |  Start
    | Start              |  New     [New part] [New assembly] [New drawing] [Open…] [Import…]
    | New part   Ctrl+N  |  Recent  [picture card] ...
    | Open…      Ctrl+O  |  Samples [picture card] ...
    | Import…            |
    | Save / Save As     |

The page only asks (actionRequested, openRequested, sampleRequested);
ProjectController does the work and fills it (`show_projects`). New
assembly and New drawing are shown, marked Soon, and can't be tapped yet.
"""

from datetime import datetime
from functools import partial

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..theme import (
    ACCENT,
    ACCENT_TEXT,
    APP_BG,
    BORDER,
    BUTTON_BG,
    BUTTON_HOVER,
    PANEL_BG,
    TEXT_COLOR,
    TEXT_MUTED,
    TEXT_STRONG,
)
from ..project import modeling
from .icons import icon
from .stackside import VerticalScrollArea

PICTURE = QSize(280, 175)       # a card's preview (the saved picture is 480 x 300)
_CARD_MIN_W = 290
_NEW_CARD_MIN_W = 210
_GAP = 12
_MENU_W = 230

# (action, title, line, icon, ready)
NEW_CARDS = (
    ("new", "New part", "A part: 2D drawing, 3D features or nodes · mm", "part.svg", True),
    ("new_assembly", "New assembly", "Parts placed together", "assembly.svg", False),
    ("new_drawing", "New drawing", "Sheets of a part's views", "drawing.svg", False),
    ("open", "Open…", "A project (.lyp) or a design (.lyd)", "open.svg", True),
    ("import", "Import…", "A design file into a new project, or a STEP part into ncCam", "import.svg", True),
)
# (action, text, keys): the left menu.
MENU = (
    ("new", "New part", "Ctrl+N"),
    ("open", "Open…", "Ctrl+O"),
    ("import", "Import…", ""),
    None,
    ("save", "Save", "Ctrl+S"),
    ("save_as", "Save As…", "Ctrl+Shift+S"),
)
MODELING_TEXT = {"nodes": "Nodes", "classic": "Classic modelling", "2d": "2D part"}

_MENU_STYLE = (
    f"QFrame#startMenu {{ background-color: {PANEL_BG}; border-right: 1px solid {BORDER}; }}"
    "QPushButton {"
    f"background: transparent; color: {TEXT_COLOR}; border: none; border-radius: 4px; "
    "padding: 0px 10px; text-align: left; min-height: 36px;"
    "}"
    f"QPushButton:hover {{ background-color: {BUTTON_HOVER}; }}"
    f"QPushButton:disabled {{ color: {TEXT_MUTED}; }}"
    f"QPushButton:checked {{ background-color: {ACCENT}; color: {ACCENT_TEXT}; font-weight: 700; }}"
)
_MENU_TEXT = (f"QLabel {{ color: {TEXT_COLOR}; background: transparent; }}"
              f"QLabel:disabled {{ color: {TEXT_MUTED}; }}")
_MENU_KEYS = (f"QLabel {{ color: {TEXT_MUTED}; background: transparent; font-size: 11px; }}"
              f"QLabel:disabled {{ color: {BORDER}; }}")
_CARD_STYLE = (
    "QPushButton {"
    f"background-color: {BUTTON_BG}; border: 1px solid {BORDER}; border-radius: 6px; text-align: left;"
    "}"
    f"QPushButton:hover {{ background-color: {BUTTON_HOVER}; border-color: {ACCENT}; }}"
    f"QPushButton:pressed {{ border: 2px solid {ACCENT}; }}"
    f"QPushButton:disabled {{ background-color: {PANEL_BG}; }}"
    "QLabel { background: transparent; border: none; }"
)


def _label(text, style, wrap=False):
    label = QLabel(text)
    label.setStyleSheet(style)
    label.setWordWrap(wrap)
    label.setAttribute(Qt.WA_TransparentForMouseEvents)
    return label


def picture(png, size=PICTURE):
    """A project's preview as a pixmap of `size` (kept in proportion,
    centred on the view's background), or None without a readable one."""
    if not png:
        return None
    source = QPixmap()
    if not source.loadFromData(png, "PNG") or source.isNull():
        return None
    return source.scaled(size, Qt.KeepAspectRatio, Qt.SmoothTransformation)


class _Card(QPushButton):
    """A tappable card: a button holding its labels, so it takes taps,
    keys and focus as any button."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(_CARD_STYLE)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    # A button's own size comes from its text; a card's from what it holds.
    def sizeHint(self):
        hint = super().sizeHint()
        return hint.expandedTo(self.layout().sizeHint()) if self.layout() is not None else hint

    def minimumSizeHint(self):
        hint = super().minimumSizeHint()
        return hint.expandedTo(self.layout().minimumSize()) if self.layout() is not None else hint


def new_card(title, line, icon_file, ready, parent=None):
    card = _Card(parent)
    card.setMinimumHeight(64)
    card.setMinimumWidth(_NEW_CARD_MIN_W)
    row = QHBoxLayout(card)
    row.setContentsMargins(12, 8, 12, 8)
    row.setSpacing(10)
    mark = QLabel()
    mark.setAttribute(Qt.WA_TransparentForMouseEvents)
    themed = icon(icon_file)
    if themed is not None:
        mark.setPixmap(themed.pixmap(QSize(30, 30), QIcon.Normal if ready else QIcon.Disabled))
    row.addWidget(mark)
    text = QVBoxLayout()
    text.setSpacing(1)
    head = QHBoxLayout()
    head.setSpacing(6)
    head.addWidget(_label(title, f"color: {TEXT_STRONG if ready else TEXT_MUTED}; font-weight: 700;"))
    if not ready:
        head.addWidget(_label("Soon", f"color: {ACCENT_TEXT}; background-color: {ACCENT}; border-radius: 3px; "
                                      "padding: 0px 5px; font-size: 11px; font-weight: 700;"))
    head.addStretch(1)
    text.addLayout(head)
    text.addWidget(_label(line, f"color: {TEXT_MUTED}; font-size: 12px;", wrap=True))
    row.addLayout(text, stretch=1)
    card.setEnabled(ready)
    if not ready:
        card.setToolTip("Coming in a later version")
    return card


def project_card(title, lines, png, parent=None):
    """A card with the project's preview above its name and `lines`."""
    card = _Card(parent)
    card.setMinimumWidth(_CARD_MIN_W)
    col = QVBoxLayout(card)
    col.setContentsMargins(8, 8, 8, 10)
    col.setSpacing(4)
    shot = QLabel()
    shot.setAttribute(Qt.WA_TransparentForMouseEvents)
    shot.setAlignment(Qt.AlignCenter)
    shot.setFixedHeight(PICTURE.height())
    shot.setStyleSheet(f"background-color: {APP_BG}; border-radius: 4px;")
    pixmap = picture(png)
    if pixmap is not None:
        shot.setPixmap(pixmap)
    else:
        themed = icon("part.svg")
        if themed is not None:
            shot.setPixmap(themed.pixmap(QSize(56, 56)))
    col.addWidget(shot)
    col.addWidget(_label(title, f"color: {TEXT_STRONG}; font-weight: 700;"))
    for line in lines:
        if line:
            col.addWidget(_label(line, f"color: {TEXT_MUTED}; font-size: 12px;", wrap=True))
    return card


class CardGrid(QWidget):
    """Cards in as many columns as fit, filled row by row; laid out again
    when the width changes."""

    def __init__(self, min_width, parent=None):
        super().__init__(parent)
        self._min = min_width
        self._cards = []
        self._columns = 0
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(_GAP)

    def set_cards(self, cards):
        for card in self._cards:
            self._grid.removeWidget(card)
            card.hide()
            card.deleteLater()
        self._cards = list(cards)
        self._columns = 0
        self._place()

    def cards(self):
        return list(self._cards)

    def _place(self):
        columns = max(1, (self.width() + _GAP) // (self._min + _GAP)) if self.width() > 0 else 3
        if columns == self._columns:
            return
        self._columns = columns
        for card in self._cards:
            self._grid.removeWidget(card)
        for i, card in enumerate(self._cards):
            self._grid.addWidget(card, i // columns, i % columns)
            card.show()
        # Every column takes its share, empty ones too: two cards keep a
        # card's width instead of stretching across the row.
        for c in range(max(columns, self._grid.columnCount())):
            self._grid.setColumnStretch(c, 1 if c < columns else 0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place()


class StartPage(QWidget):
    actionRequested = Signal(str)       # new, open, import, save, save_as, back
    openRequested = Signal(str)         # a recent project's path
    sampleRequested = Signal(str)       # a sample's path (opened as a new copy)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("startPage")
        self.setStyleSheet(f"QWidget#startPage {{ background-color: {APP_BG}; }}")
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        menu = QFrame()
        menu.setObjectName("startMenu")
        menu.setFixedWidth(_MENU_W)
        menu.setStyleSheet(_MENU_STYLE)
        col = QVBoxLayout(menu)
        col.setContentsMargins(8, 10, 8, 10)
        col.setSpacing(2)
        self.back_btn = QPushButton("‹  Back")
        self.back_btn.clicked.connect(partial(self.actionRequested.emit, "back"))
        col.addWidget(self.back_btn)
        col.addSpacing(6)
        start = QPushButton("Start")
        start.setCheckable(True)
        start.setChecked(True)
        start.setEnabled(True)
        start.setFocusPolicy(Qt.NoFocus)
        start.clicked.connect(partial(start.setChecked, True))
        col.addWidget(start)
        self.menu_buttons = {}
        for item in MENU:
            if item is None:
                line = QFrame()
                line.setFixedHeight(1)
                line.setStyleSheet(f"background-color: {BORDER}; margin: 6px 4px;")
                col.addSpacing(6)
                col.addWidget(line)
                col.addSpacing(6)
                continue
            name, text, keys = item
            button = QPushButton()
            row = QHBoxLayout(button)
            row.setContentsMargins(10, 0, 10, 0)
            # Labels in the button (the keys on the right): they grey out
            # with it, as a disabled child does.
            row.addWidget(_label(text, _MENU_TEXT))
            row.addStretch(1)
            if keys:
                row.addWidget(_label(keys, _MENU_KEYS))
            button.clicked.connect(partial(self.actionRequested.emit, name))
            col.addWidget(button)
            self.menu_buttons[name] = button
        col.addStretch(1)
        outer.addWidget(menu)

        def make(holder):
            body = QWidget(holder)
            body.setObjectName("startBody")
            body.setStyleSheet(f"QWidget#startBody {{ background-color: {APP_BG}; }}")
            layout = QVBoxLayout(body)
            layout.setContentsMargins(28, 22, 28, 28)
            layout.setSpacing(10)
            layout.addWidget(_label("Start", f"color: {TEXT_STRONG}; font-size: 26px; font-weight: 700;"))
            layout.addWidget(_label("Make a new part, open a recent project, or start from a sample.",
                                    f"color: {TEXT_MUTED};"))
            layout.addSpacing(8)
            layout.addWidget(self._heading("New"))
            self.new_grid = CardGrid(_NEW_CARD_MIN_W, body)
            cards = []
            self.new_cards = {}
            for name, title, line, icon_file, ready in NEW_CARDS:
                card = new_card(title, line, icon_file, ready, self.new_grid)
                card.clicked.connect(partial(self.actionRequested.emit, name))
                cards.append(card)
                self.new_cards[name] = card
            self.new_grid.set_cards(cards)
            layout.addWidget(self.new_grid)
            layout.addSpacing(10)
            layout.addWidget(self._heading("Recent"))
            self.recent_note = _label("Projects you open or save appear here.", f"color: {TEXT_MUTED};")
            layout.addWidget(self.recent_note)
            self.recent_grid = CardGrid(_CARD_MIN_W, body)
            layout.addWidget(self.recent_grid)
            layout.addSpacing(10)
            layout.addWidget(self._heading("Samples"))
            self.samples_note = _label("No samples found.", f"color: {TEXT_MUTED};")
            layout.addWidget(self.samples_note)
            self.samples_grid = CardGrid(_CARD_MIN_W, body)
            layout.addWidget(self.samples_grid)
            layout.addStretch(1)
            return body

        area, self.body = VerticalScrollArea.around(make, self)
        area.setStyleSheet(f"QScrollArea {{ background-color: {APP_BG}; border: none; }}")
        outer.addWidget(area, stretch=1)
        self.set_back(None)
        self.set_has_project(False)

    @staticmethod
    def _heading(text):
        return _label(text, f"color: {TEXT_STRONG}; font-size: 17px; font-weight: 700;")

    def set_back(self, title):
        """"Back to <title>" while a project is open (it shows that one
        again), hidden otherwise."""
        self.back_btn.setVisible(bool(title))
        if title:
            self.back_btn.setText(f"‹  Back to {title}")

    def set_has_project(self, has):
        for name in ("save", "save_as"):
            self.menu_buttons[name].setEnabled(bool(has))

    def show_projects(self, recent, samples):
        """`recent`: [(path, Project)]; `samples`: [(path, Project)]."""
        cards = []
        for path, project in recent:
            lines = [f"{path.parent.name}/{path.name}", _when(project.modified)]
            card = project_card(project.name, lines, project.thumbnail, self.recent_grid)
            card.setToolTip(str(path))
            card.clicked.connect(partial(self.openRequested.emit, str(path)))
            cards.append(card)
        self.recent_grid.set_cards(cards)
        self.recent_note.setVisible(not cards)
        cards = []
        for path, project in samples:
            lines = [project.description, MODELING_TEXT.get(modeling(project), "")]
            card = project_card(project.name, lines, project.thumbnail, self.samples_grid)
            card.clicked.connect(partial(self.sampleRequested.emit, str(path)))
            cards.append(card)
        self.samples_grid.set_cards(cards)
        self.samples_note.setVisible(not cards)


def _when(stamp):
    """"Saved 2026-12-18 10:34" from an ISO time (UTC in the file), in
    local time; empty without one."""
    if not stamp:
        return ""
    try:
        moment = datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone()
    except ValueError:
        return ""
    return "Saved " + moment.strftime("%Y-%m-%d %H:%M")
