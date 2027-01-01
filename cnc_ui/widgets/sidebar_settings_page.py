# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Settings › Sidebar, in two parts:

- SIDEBAR: a copy of the real sidebar, its buttons in their order. Drag
  one up or down to move it; tap it (or drag it to the other part) to
  take it out of the sidebar.
- AVAILABLE: the buttons not in the sidebar (built-in sections and the
  plugins' pages). Tap one to add it at the bottom of the sidebar, or
  drag it to the spot you want.

Applied at once (the sidebar changes as you go, like Settings ›
Plugins), not on the dialog's Save. Settings itself can't be taken out:
it is the way back here. The main window gives the sections
(set_sections) and saves the result (layoutChanged, sidebar_config.save).

Drag and drop works with a finger too: Qt turns the touch into the mouse
events the tiles read.
"""

from PySide6.QtCore import QByteArray, QMimeData, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QDrag, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import sidebar_config
from ..theme import (
    ACCENT,
    ACCENT_SELECTION,
    APP_BG,
    BORDER,
    BUTTON_STYLE,
    TEXT_COLOR,
    TEXT_MUTED,
)
from .icons import icon

_MIME = "application/x-lyemna-sidebar-section"
# The real sidebar's button size and text (sidebar.py), so the copy reads
# as the sidebar.
_TILE_W, _TILE_H = 76, 52
_TILE_STYLE = BUTTON_STYLE.replace("QPushButton", "QToolButton") + " QToolButton { font-size: 13px; padding: 2px; }"
_GRID_COLUMNS = 5




def _zone_style(name, state):
    """A drop zone's look, by its object name (so the tiles and labels in
    it keep theirs): "idle" a dashed border on its own background, set
    apart from the dialog; "ready" (a drag that can land here is running)
    the border in the accent colour; "over" (the finger is over it) solid
    accent on a tinted background."""
    border = {"idle": f"2px dashed {BORDER}", "ready": f"2px dashed {ACCENT}",
              "over": f"2px solid {ACCENT}"}[state]
    background = ACCENT_SELECTION if state == "over" else APP_BG
    return f"QFrame#{name} {{ background-color: {background}; border: {border}; border-radius: 6px; }}"


def _hint_icon(name, size=22):
    label = QLabel()
    themed = icon(name)
    if themed is not None and not themed.isNull():
        label.setPixmap(themed.pixmap(QSize(size, size)))
    label.setStyleSheet("background: transparent; border: none;")
    label.setAttribute(Qt.WA_TransparentForMouseEvents)
    return label


def _section_of(mime):
    if not mime.hasFormat(_MIME):
        return None
    raw = bytes(mime.data(_MIME))
    return raw.decode("utf-8", "replace") if 0 < len(raw) <= 64 else None


class _Tile(QToolButton):
    """One section's button: icon over its name, tap or drag."""

    def __init__(self, page, section, label, section_icon, parent=None):
        super().__init__(parent)
        self._page = page
        self.section = section
        self._press = None
        self._dragged = False
        self.setText(label)
        self.setObjectName(f"sidebar_tile_{section}")
        self.setToolTip(label + ("  (plugin)" if sidebar_config.is_plugin_section(section) else ""))
        self.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        self.setFixedSize(_TILE_W, _TILE_H)
        self.setStyleSheet(_TILE_STYLE)
        themed = section_icon if isinstance(section_icon, QIcon) else icon(section_icon)
        if themed is not None and not themed.isNull():
            self.setIcon(themed)
            self.setIconSize(QSize(24, 24))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._press = event.position().toPoint()
            self._dragged = False
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if (self._press is not None and not self._dragged and event.buttons() & Qt.LeftButton
                and (event.position().toPoint() - self._press).manhattanLength()
                >= QApplication.startDragDistance()):
            self._dragged = True
            self.setDown(False)
            self._drag(self._press)
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._dragged:
            # The finger let go at the end of a drag, not a tap.
            self._press = None
            self.setDown(False)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _drag(self, hot_spot):
        mime = QMimeData()
        mime.setData(_MIME, QByteArray(self.section.encode("utf-8")))
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.setPixmap(self.grab())
        drag.setHotSpot(hot_spot)
        # The page is not rebuilt while the drag runs: this tile must live
        # until exec() returns (a drop asks for the rebuild, done after).
        self._page._drag_started(self.section)
        drag.exec(Qt.MoveAction)
        self.setDown(False)
        self._page._drag_finished()


class _SidebarColumn(QFrame):
    """The copy of the sidebar: its tiles, and drops that place a button
    (a line shows where it lands)."""

    def __init__(self, page):
        super().__init__()
        self._page = page
        self.setObjectName("sidebar_column")
        # The sidebar's 84 px plus the dashed border's 2 px each side.
        self.setFixedWidth(88)
        self.set_state("idle")
        self.setAcceptDrops(True)
        self.tiles = QVBoxLayout(self)
        self.tiles.setContentsMargins(4, 4, 4, 4)
        self.tiles.setSpacing(6)
        # Under the last button: where a new one lands (+ over "Drop
        # here"). Drops on it go to the column (it takes no mouse).
        self.drop_hint = QToolButton(self)
        self.drop_hint.setObjectName("sidebar_drop_hint")
        self.drop_hint.setText("Drop here")
        self.drop_hint.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        self.drop_hint.setFixedSize(_TILE_W, _TILE_H)
        themed = icon("add.svg")
        if themed is not None:
            self.drop_hint.setIcon(themed)
            self.drop_hint.setIconSize(QSize(20, 20))
        self.drop_hint.setStyleSheet(
            f"QToolButton#sidebar_drop_hint {{ color: {TEXT_MUTED}; font-size: 12px; background: transparent;"
            f" border: 2px dashed {BORDER}; border-radius: 4px; }}")
        self.drop_hint.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.drop_hint.setFocusPolicy(Qt.NoFocus)
        self.tiles.addWidget(self.drop_hint)
        self._line = QFrame(self)
        self._line.setStyleSheet(f"background-color: {ACCENT}; border-radius: 2px;")
        self._line.hide()

    def _index_at(self, y):
        """The drop's place among the tiles: before the first tile whose
        middle is below the finger."""
        tiles = [self.tiles.itemAt(i).widget() for i in range(self.tiles.count())]
        tiles = [t for t in tiles if isinstance(t, _Tile)]
        for index, tile in enumerate(tiles):
            if y < tile.geometry().center().y():
                return index, tile.geometry().top() - 4
        bottom = tiles[-1].geometry().bottom() + 3 if tiles else 4
        return len(tiles), bottom

    def set_state(self, state):
        self.setStyleSheet(_zone_style("sidebar_column", state))

    def dragEnterEvent(self, event):
        if _section_of(event.mimeData()) is not None:
            self.set_state("over")
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        if _section_of(event.mimeData()) is None:
            return
        _index, y = self._index_at(event.position().toPoint().y())
        self._line.setGeometry(4, max(0, y - 1), self.width() - 8, 4)
        self._line.show()
        self._line.raise_()
        event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self._line.hide()
        self.set_state("ready" if self._page._dragging else "idle")

    def dropEvent(self, event):
        self._line.hide()
        self.set_state("idle")
        section = _section_of(event.mimeData())
        if section is None:
            return
        index, _y = self._index_at(event.position().toPoint().y())
        event.acceptProposedAction()
        self._page.add(section, index)


class _AvailableArea(QFrame):
    """The buttons not in the sidebar; a sidebar button dropped here is
    taken out."""

    def __init__(self, page):
        super().__init__()
        self._page = page
        self.setObjectName("sidebar_available")
        self.set_state("idle")
        self.setAcceptDrops(True)
        # Room for two rows of buttons, so a drop has somewhere to land.
        self.setMinimumHeight(2 * _TILE_H + 6 + 70)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 8, 8, 8)
        self.grid = QGridLayout()
        self.grid.setSpacing(6)
        self.grid.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        outer.addLayout(self.grid)
        self.empty = QLabel("Every button is in the sidebar.")
        self.empty.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 12px; background: transparent; border: none;")
        outer.addWidget(self.empty)
        outer.addStretch(1)
        # How to use it, the arrow pointing at the sidebar.
        hint = QHBoxLayout()
        hint.setSpacing(8)
        hint.addWidget(_hint_icon("arrow_left.svg"))
        text = QLabel("Drag a button to the sidebar on the left, or tap it to add it at the bottom. "
                      "Drag a sidebar button here to take it away.")
        text.setWordWrap(True)
        text.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 12px; background: transparent; border: none;")
        hint.addWidget(text, stretch=1)
        outer.addLayout(hint)

    def set_state(self, state):
        self.setStyleSheet(_zone_style("sidebar_available", state))

    def _takes(self, event):
        section = _section_of(event.mimeData())
        return section is not None and section not in sidebar_config.LOCKED

    def dragEnterEvent(self, event):
        if self._takes(event):
            self.set_state("over")
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        if self._takes(event):
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self.set_state("ready" if self._page._drag_out_ok else "idle")

    def dropEvent(self, event):
        self.set_state("idle")
        section = _section_of(event.mimeData())
        if section is None or section in sidebar_config.LOCKED:
            return
        event.acceptProposedAction()
        self._page.remove(section)


class SidebarSettingsPage(QWidget):
    # The new layout ([{"id", "shown"}...]), to save and apply.
    layoutChanged = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._layout = sidebar_config.default_layout()
        self._available = []        # (id, label, icon) of the sections there now
        self._dragging = False
        self._drag_out_ok = False
        self._fill_pending = False
        self.tiles = {}             # section -> its tile (either part), for tests
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(8)
        title = QLabel("Sidebar")
        title.setStyleSheet(f"color: {TEXT_COLOR}; font-size: 16px; font-weight: 700;")
        root.addWidget(title)
        hint = QLabel("Tap a button in AVAILABLE to add it to the sidebar, or drag it to the place "
                      "you want. Drag a sidebar button up or down to move it. Tap it, or drag it to "
                      "AVAILABLE, to take it away. Changes apply at once. F1 to F12 open the first "
                      "twelve buttons. Settings always stays.")
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 12px;")
        root.addWidget(hint)

        parts = QHBoxLayout()
        parts.setSpacing(16)
        left = QVBoxLayout()
        left.addWidget(self._heading("SIDEBAR"))
        self.column = _SidebarColumn(self)
        # Scrolls when the dialog is shorter than every button.
        scroll = QScrollArea()
        scroll.setWidget(self.column)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFixedWidth(88 + 14)
        scroll.setStyleSheet("QScrollArea { background: transparent; }")
        left.addWidget(scroll, stretch=1)
        parts.addLayout(left)
        right = QVBoxLayout()
        right.addWidget(self._heading("AVAILABLE"))
        self.available_area = _AvailableArea(self)
        right.addWidget(self.available_area)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 12px;")
        right.addWidget(self.status)
        # Reset to Default: under Settings' list of pages (settings_dialog).
        right.addStretch(1)
        parts.addLayout(right, stretch=1)
        root.addLayout(parts, stretch=1)

    @staticmethod
    def _heading(text):
        label = QLabel(text)
        label.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px; font-weight: 700; letter-spacing: 1px;")
        return label

    def set_sections(self, layout, available):
        """The saved layout and the sections there now ((id, label, icon):
        an app icon file or a QIcon)."""
        self._layout = [dict(e) for e in layout]
        self._available = list(available)
        self._fill()

    def _ids(self):
        return [s[0] for s in self._available]

    def sections(self):
        """The sidebar's buttons, in order (the left part)."""
        return sidebar_config.shown_sections(self._layout, self._ids())

    def hidden_sections(self):
        """The buttons in AVAILABLE, in the layout's order."""
        shown = set(self.sections())
        return [e["id"] for e in self._layout if e["id"] in self._ids() and e["id"] not in shown]

    def _fill(self):
        if self._dragging:
            self._fill_pending = True
            return
        for tile in self.tiles.values():
            tile.hide()
            tile.deleteLater()
        self.tiles = {}
        self._clear_column_stretch()
        by_id = {s[0]: s for s in self._available}
        for section in self.sections():
            tile = self._tile(by_id[section], self.column)
            tile.clicked.connect(lambda _c=False, s=section: self.remove(s))
            self.column.tiles.addWidget(tile)
        self.column.tiles.removeWidget(self.column.drop_hint)
        self.column.tiles.addWidget(self.column.drop_hint)
        self.column.tiles.addStretch(1)
        hidden = self.hidden_sections()
        for n, section in enumerate(hidden):
            tile = self._tile(by_id[section], self.available_area)
            tile.clicked.connect(lambda _c=False, s=section: self.add(s))
            self.available_area.grid.addWidget(tile, n // _GRID_COLUMNS, n % _GRID_COLUMNS)
        self.available_area.empty.setVisible(not hidden)

    def _tile(self, section_info, parent):
        section, label, section_icon = section_info
        tile = _Tile(self, section, label, section_icon, parent)
        self.tiles[section] = tile
        return tile

    def _clear_column_stretch(self):
        # The stretch _fill added last time (tiles are removed by deleteLater).
        layout = self.column.tiles
        for i in reversed(range(layout.count())):
            if layout.itemAt(i).spacerItem() is not None:
                layout.takeAt(i)

    # -- the operator's changes ----------------------------------------------------

    def add(self, section, index=None):
        """Put `section` in the sidebar at `index` (its buttons' order;
        None: at the bottom). Moving a sidebar button is the same call."""
        if section not in self._ids():
            return
        if index is None:
            index = len(self.sections())
        self.status.setText("")
        self._apply(sidebar_config.place(self._layout, section, index, self._ids()))

    def remove(self, section):
        """Take `section` out of the sidebar (back to AVAILABLE)."""
        if section in sidebar_config.LOCKED:
            self.status.setText(f"{section} always stays in the sidebar: it is the way back to this page.")
            return
        if section not in self.sections():
            return
        self.status.setText("")
        self._apply(sidebar_config.set_shown(self._layout, section, False))

    def reset(self):
        self.status.setText("")
        self._apply(sidebar_config.merge(sidebar_config.default_layout(), self._ids()))

    def _apply(self, layout):
        if layout == self._layout:
            return
        self._layout = layout
        # The tapped tile is deleted later (deleteLater), so redrawing
        # from inside its own clicked signal is safe.
        self._fill()
        self.layoutChanged.emit([dict(e) for e in layout])

    # -- drag ---------------------------------------------------------------------

    def _drag_started(self, section):
        self._dragging = True
        # Light the zones it can land in: the sidebar always; AVAILABLE
        # for a sidebar button that may leave it.
        self._drag_out_ok = section in self.sections() and section not in sidebar_config.LOCKED
        self.column.set_state("ready")
        if self._drag_out_ok:
            self.available_area.set_state("ready")

    def _drag_finished(self):
        self._dragging = False
        self._drag_out_ok = False
        self.column.set_state("idle")
        self.available_area.set_state("idle")
        if self._fill_pending:
            self._fill_pending = False
            # After the dragged tile's event handler has returned.
            QTimer.singleShot(0, self._fill)
