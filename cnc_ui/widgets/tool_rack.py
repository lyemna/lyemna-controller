# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Tool rack overlay on the right of the 3D viewport - the one rack view.

One slot per ATC rack pocket - exactly the rack's pocket count, filled
from each tool's table pocket - paged with the arrow button. Tools outside
the rack (changed by hand) get no slot. A pocket no tool uses is drawn
empty: number only, dimmed, not clickable. A click expands a slot to the tool's full name with
a load button beside it; the tool in the spindle is outlined orange. The
probe tool sits apart at the bottom.
"""

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap, QRegion
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .. import atc
from ..theme import (
    ACCENT,
    ACCENT_HOVER,
    APP_BG,
    BORDER,
    BUTTON_BG,
    BUTTON_HOVER,
    PANEL_STYLE,
    START_LINE_ORANGE,
    START_LINE_ORANGE_HOVER,
    DISABLED_TEXT,
    TEXT_COLOR,
    TOOL_PATH_TEXT,
    FAINT_TEXT,
)
from .. import ui_density
from .icons import icon as _icon


def _px(value):
    """Touch px. The rack keeps its touch size on the screen in the
    Desktop layout too (ui_density.touch_px): its slot numbers and tool
    names are read from across the machine, not just clicked."""
    return ui_density.touch_px(value)


_SLOT_HEIGHT = 38
_PAGE_BUTTON_HEIGHT = 38
# Default for [DISPLAY] TOOL_SLOTS_PER_PAGE: a page shows at most this many
# slots (fewer only if they don't fit).
DEFAULT_SLOTS_PER_PAGE = 8
_SLOT_SPACING = 6
_COLLAPSED_WIDTH = 100
_EXPANDED_WIDTH = 290

def _nav_style():
    return (
        "QPushButton {"
        f"background-color: {BUTTON_BG}; color: {TEXT_COLOR}; border: 1px solid {BORDER}; "
        f"border-radius: {_px(6)}px; font-weight: 700; font-size: {_px(14)}px;"
        "}"
        f"QPushButton:hover {{ background-color: {BUTTON_HOVER}; }}"
        f"QPushButton:disabled {{ color: {FAINT_TEXT}; }}"
    )


def _tinted_icon(name, color, size):
    ratio = QApplication.instance().devicePixelRatio()
    pixmap = QPixmap(QSize(size, size) * ratio)
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    _icon(name).paint(painter, 0, 0, size, size)
    painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
    painter.fillRect(0, 0, size, size, QColor(color))
    painter.end()
    return QIcon(pixmap)



def _restyle(widget, css):
    """setStyleSheet only on a change: each call restyles the widget and
    all its children, and a rack refresh asked for the same sheets about
    ten times per slot (0.7 s of a UI build on the Pi)."""
    if widget.styleSheet() != css:
        widget.setStyleSheet(css)

class _Slot(QPushButton):
    """A rack entry: SLOT/PROBE badge, tool name, a 'length set' dot and,
    when expanded, a load button - or an empty pocket."""

    loadClicked = Signal(int)
    unloadClicked = Signal()
    pathToggled = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(_px(_SLOT_HEIGHT))
        self.tool_number = None
        self.expanded = False
        self.loaded = False

        row = QHBoxLayout(self)
        row.setContentsMargins(_px(4), 2, _px(4), 2)
        row.setSpacing(_px(6))

        # The slot number. When the loaded program uses this tool it is
        # filled with the tool's path colour and is a button of its own:
        # a tap shows or hides that tool's moves (pathToggled). Otherwise
        # it lets taps through to the slot.
        badge = QPushButton()
        badge.setAttribute(Qt.WA_TransparentForMouseEvents)
        # The slot's full inner height (a button keeps its own size hint).
        badge.setFixedSize(_px(34), _px(_SLOT_HEIGHT) - 4)
        badge.setFocusPolicy(Qt.NoFocus)
        badge.clicked.connect(self._on_badge_clicked)
        self._badge = badge
        self.path_color = None     # this tool's path colour, if the program uses it
        self.path_hidden = False
        badge_layout = QVBoxLayout(badge)
        badge_layout.setContentsMargins(2, 0, 2, 0)
        badge_layout.setSpacing(0)
        self._badge_caption = QLabel("SLOT")
        self._badge_value = QLabel("")
        self._badge_value.setAlignment(Qt.AlignCenter)
        for label in (self._badge_caption, self._badge_value):
            label.setAttribute(Qt.WA_TransparentForMouseEvents)
            badge_layout.addWidget(label)
        row.addWidget(badge)

        self._name = QLabel("")
        self._name.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._name.setStyleSheet(
            f"color: {TEXT_COLOR}; font-size: {_px(13)}px; font-weight: 700; background: transparent;"
        )
        row.addWidget(self._name, stretch=1)

        # Loads the tool; for the tool already in the spindle it flips to
        # unload (arrow back out, orange).
        self._load = QPushButton()
        self._load.setIconSize(QSize(_px(16), _px(16)))
        self._load.setFixedSize(_px(26), _px(26))
        self._load.clicked.connect(self._on_load_clicked)
        self._load.hide()
        row.addWidget(self._load)

        # Small dot, top right: the tool has a length offset in the table.
        self._dot = QLabel(self)
        self._dot.setFixedSize(6, 6)
        self._dot.setStyleSheet(f"background-color: {ACCENT}; border-radius: 3px;")
        self._dot.setAttribute(Qt.WA_TransparentForMouseEvents)

        self._apply_state()

    def show_entry(self, tool, caption, number):
        """`caption`: SLOT (rack pocket `number`) or PROBE. `tool` None: an
        empty pocket."""
        self.tool_number = tool.number if tool is not None else None
        self._tool = tool
        self._badge_caption.setText(caption)
        if caption == "PROBE":
            pixmap = _icon("probe.svg").pixmap(QSize(_px(14), _px(14)))
            self._badge_value.setPixmap(pixmap)
        else:
            self._badge_value.setText(str(number))
        self._dot.setVisible(tool is not None and tool.z_offset != 0)
        self._dot.setToolTip("Length offset set")
        if tool is None:
            self.setToolTip(f"Pocket {number}: empty")
        elif caption == "SLOT":
            self.setToolTip(f"Pocket {number}: T{tool.number} - {tool.name}")
        else:
            self.setToolTip(f"T{tool.number} - {tool.name}")
        # An empty pocket has nothing to expand or load.
        self.setEnabled(tool is not None)
        self._apply_state()

    def set_path(self, color, hidden):
        """`color`: this tool's path colour in the loaded program (None:
        the program doesn't use it); `hidden`: its moves are hidden."""
        self.path_color = color
        self.path_hidden = bool(hidden)
        self._apply_state()

    def _on_badge_clicked(self):
        if self.path_color is not None and self.tool_number is not None:
            self.pathToggled.emit(self.tool_number)

    def _on_load_clicked(self):
        if self.loaded:
            self.unloadClicked.emit()
        else:
            self.loadClicked.emit(self.tool_number)

    def set_expanded(self, expanded):
        self.expanded = expanded
        self._apply_state()

    def set_loaded(self, loaded):
        self.loaded = loaded
        self._apply_state()

    def _apply_state(self):
        tool = getattr(self, "_tool", None)
        empty = tool is None
        if empty:
            self._name.setText("")
        else:
            self._name.setText(
                f"#{tool.number} · {tool.name}" if self.expanded else f"Tool {tool.number}"
            )
        badge_text = DISABLED_TEXT if empty else TEXT_COLOR
        path_color = None if empty else self.path_color
        if path_color is None:
            badge_bg, badge_border = (APP_BG if empty else BUTTON_HOVER), "transparent"
        elif self.path_hidden:
            # Hidden: only an outline in the tool's colour, number dimmed.
            badge_bg, badge_border, badge_text = BUTTON_BG, path_color, DISABLED_TEXT
        else:
            badge_bg, badge_border, badge_text = path_color, path_color, TOOL_PATH_TEXT
        _restyle(self._badge,
            f"QPushButton {{ background-color: {badge_bg}; border: 2px solid {badge_border}; "
            "border-radius: 4px; padding: 0px; }"
        )
        self._badge.setAttribute(Qt.WA_TransparentForMouseEvents, path_color is None)
        if path_color is not None and tool is not None:
            self._badge.setToolTip(
                f"{'Show' if self.path_hidden else 'Hide'} the moves of T{tool.number}"
            )
        else:
            self._badge.setToolTip("")
        _restyle(self._badge_caption,
            f"color: {badge_text}; font-size: {_px(8)}px; font-weight: 700; background: transparent;"
        )
        _restyle(self._badge_value,
            f"color: {badge_text}; font-size: {_px(14)}px; font-weight: 700; background: transparent;"
        )
        self.setFixedWidth(_px(_EXPANDED_WIDTH if self.expanded else _COLLAPSED_WIDTH))
        self._load.setVisible(self.expanded)
        if self.loaded:
            self._load.setIcon(_icon("arrow_left.svg"))
            self._load.setToolTip("Unload tool from spindle (T0)")
            color, hover = START_LINE_ORANGE, START_LINE_ORANGE_HOVER
        else:
            self._load.setIcon(_icon("arrow_right.svg"))
            self._load.setToolTip("Load this tool into the spindle")
            color, hover = ACCENT, ACCENT_HOVER
        _restyle(self._load,
            f"QPushButton {{ background-color: {color}; border: none; border-radius: 4px; }}"
            f"QPushButton:hover {{ background-color: {hover}; }}"
        )
        if empty:
            _restyle(self,
                "QPushButton {"
                f"background-color: {APP_BG}; border: 2px dashed {BORDER}; border-radius: 6px;"
                "}"
            )
        else:
            border = START_LINE_ORANGE if self.loaded else ACCENT if self.expanded else BORDER
            _restyle(self,
                "QPushButton {"
                f"background-color: {BUTTON_BG}; border: 2px solid {border}; border-radius: 6px;"
                "}"
                f"QPushButton:hover {{ background-color: {BUTTON_HOVER}; }}"
            )
        self._dot.move(self.width() - 10, 4)


class ToolRack(QFrame):
    loadRequested = Signal(int)
    unloadRequested = Signal()
    # A slot number tapped: show / hide that tool's moves in the 3D view.
    pathToggleRequested = Signal(int)
    # Width/height changed (a slot expanded, tools changed) - re-place it.
    resized = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("toolRack")
        self.setStyleSheet(f"QFrame#toolRack {{ {PANEL_STYLE} }}")
        # Only the buttons are drawn (see _update_mask): a translucent
        # background doesn't composite over the VTK view, so the rack is
        # clipped to its buttons instead and the scene shows between them.

        # (tool or None, badge caption, badge number) per rack pocket.
        self._entries = []
        self._probe = None
        self._loaded = None
        self._expanded = None
        self._page = 0
        self._max_per_page = DEFAULT_SLOTS_PER_PAGE
        self._max_height = None
        self._visible = DEFAULT_SLOTS_PER_PAGE  # slots on a page: up to the max, as fit
        # The loaded program's tools: {tool number: path colour}, and the
        # ones whose moves are hidden.
        self._path_colors = {}
        self._hidden_paths = set()

        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(_px(_SLOT_SPACING))
        root.setAlignment(Qt.AlignRight)

        # Next page of slots (wraps to the first); shown only when the tools
        # don't all fit on one page.
        arrow = _px(18)
        self._arrow = _icon("arrow_right.svg").pixmap(QSize(arrow, arrow))
        self._arrow_loaded = _tinted_icon("arrow_right.svg", START_LINE_ORANGE, arrow).pixmap(
            QSize(arrow, arrow)
        )
        self._page_btn = QPushButton()
        self._page_btn.setFixedSize(_px(_COLLAPSED_WIDTH), _px(_PAGE_BUTTON_HEIGHT))
        self._page_btn.setStyleSheet(_nav_style())
        self._page_btn.setToolTip("Next slots")
        self._page_btn.clicked.connect(self._next_page)
        # "1 / 2  →" as two labels in the button: the arrow after the text.
        page_row = QHBoxLayout(self._page_btn)
        page_row.setContentsMargins(0, 0, 0, 0)
        page_row.setSpacing(6)
        page_row.addStretch(1)
        self._page_text = QLabel()
        self._page_arrow = QLabel()
        for label in (self._page_text, self._page_arrow):
            label.setAttribute(Qt.WA_TransparentForMouseEvents)
            label.setStyleSheet(
                f"color: {TEXT_COLOR}; font-weight: 700; font-size: {_px(14)}px; background: transparent;"
            )
            page_row.addWidget(label)
        page_row.addStretch(1)
        root.addWidget(self._page_btn, alignment=Qt.AlignRight)
        self._slot_layout = QVBoxLayout()
        self._slot_layout.setSpacing(_px(_SLOT_SPACING))
        root.addLayout(self._slot_layout)

        self._probe_slot = _Slot()
        self._probe_slot.clicked.connect(lambda: self._toggle(self._probe_slot.tool_number))
        self._probe_slot.loadClicked.connect(self._on_load)
        self._probe_slot.unloadClicked.connect(self._on_unload)
        self._probe_slot.pathToggled.connect(self.pathToggleRequested)
        root.addWidget(self._probe_slot, alignment=Qt.AlignRight)

        self._slots = []

    # -- data --------------------------------------------------------------

    def set_tools(self, tools, probe_number, pockets):
        """`pockets`: the ATC rack's pocket count; a tool sits in the pocket
        its table pocket names (atc.rack_tools)."""
        self._probe = next((t for t in tools if t.number == probe_number), None)
        in_rack = atc.rack_tools([t for t in tools if t.number != probe_number], pockets)
        self._entries = [(in_rack.get(p), "SLOT", p) for p in range(1, pockets + 1)]
        if self._expanded is not None and not any(
            t.number == self._expanded for t in tools
        ):
            self._expanded = None
        self._page = min(self._page, self._page_count() - 1)
        self._refresh()

    def set_program_tools(self, colors, hidden):
        """The loaded program's tools: `colors` {tool number: path colour}
        fills their slot numbers; `hidden` (tool numbers) are drawn as an
        outline only, their moves hidden."""
        self._path_colors = dict(colors)
        self._hidden_paths = set(hidden)
        self._refresh()

    def set_loaded(self, tool_number):
        loaded = tool_number if tool_number and tool_number > 0 else None
        if loaded == self._loaded:
            return
        self._loaded = loaded
        self._show_page_of(loaded)
        self._refresh()

    def set_max_height(self, height):
        """Make a page as many slots as fit in `height` pixels."""
        # Margins, the page button and the probe slot.
        slot = _px(_SLOT_HEIGHT) + _px(_SLOT_SPACING)
        fixed = 12 + (_px(_PAGE_BUTTON_HEIGHT) + _px(_SLOT_SPACING)) + slot
        self._max_height = height
        visible = max(1, min(self._max_per_page, (height - fixed) // slot))
        if visible != self._visible:
            self._visible = visible
            self._page = 0
            self._show_page_of(self._loaded)
            self._refresh()

    def set_slots_per_page(self, count):
        """Most slots a page shows ([DISPLAY] TOOL_SLOTS_PER_PAGE)."""
        self._max_per_page = max(1, count)
        if self._max_height is not None:
            self.set_max_height(self._max_height)

    # -- pages -------------------------------------------------------------

    def _page_count(self):
        return max(1, -(-len(self._entries) // self._visible))

    def _index_of(self, tool_number):
        return next(
            (i for i, (t, _c, _n) in enumerate(self._entries)
             if t is not None and t.number == tool_number),
            None,
        )

    def _show_page_of(self, tool_number):
        # Turn to the page holding the tool in the spindle.
        index = self._index_of(tool_number)
        if index is not None:
            self._page = index // self._visible

    def _next_page(self):
        self._page = (self._page + 1) % self._page_count()
        self._expanded = None
        self._refresh()

    # Loading or unloading is the slot's last step - it closes again.
    def _on_load(self, tool_number):
        self._collapse()
        self.loadRequested.emit(tool_number)

    def _on_unload(self):
        self._collapse()
        self.unloadRequested.emit()

    def _collapse(self):
        if self._expanded is not None:
            self._expanded = None
            self._refresh()

    def _toggle(self, tool_number):
        self._expanded = None if self._expanded == tool_number else tool_number
        self._refresh()

    # -- view --------------------------------------------------------------

    def _refresh(self):
        start = self._page * self._visible
        shown = self._entries[start:start + self._visible]
        pages = self._page_count()
        # With several pages every page keeps a full page's height - a short
        # last page leaves its missing slots as gaps at the bottom - so the
        # (vertically centered) rack and its slots don't move on a page turn.
        keep_room = pages > 1
        while len(self._slots) < (self._visible if keep_room else len(shown)):
            slot = _Slot()
            slot.clicked.connect(lambda _c=False, s=slot: self._toggle(s.tool_number))
            slot.loadClicked.connect(self._on_load)
            slot.unloadClicked.connect(self._on_unload)
            slot.pathToggled.connect(self.pathToggleRequested)
            self._slot_layout.addWidget(slot, alignment=Qt.AlignRight)
            self._slots.append(slot)
        for i, slot in enumerate(self._slots):
            policy = slot.sizePolicy()
            policy.setRetainSizeWhenHidden(keep_room and i < self._visible)
            slot.setSizePolicy(policy)
            if i < len(shown):
                self._update_slot(slot, *shown[i])
                slot.show()
            else:
                slot.hide()

        self._page_btn.setVisible(pages > 1)
        self._page_text.setText(f"{self._page + 1} / {pages}")
        # Orange arrow: the tool in the spindle is on another page.
        loaded_index = self._index_of(self._loaded)
        loaded_page = None if loaded_index is None else loaded_index // self._visible
        elsewhere = loaded_page is not None and loaded_page != self._page
        self._page_arrow.setPixmap(self._arrow_loaded if elsewhere else self._arrow)
        self._page_btn.setToolTip(
            f"Next slots - T{self._loaded} is in the spindle, on page {loaded_page + 1}"
            if elsewhere else "Next slots"
        )

        self._probe_slot.setVisible(self._probe is not None)
        if self._probe is not None:
            self._update_slot(self._probe_slot, self._probe, "PROBE", self._probe.number)

        self.adjustSize()
        self._update_mask()
        self.resized.emit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_mask()

    def _update_mask(self):
        self.layout().activate()
        region = QRegion()
        for child in self.findChildren(QPushButton, options=Qt.FindDirectChildrenOnly):
            if child.isVisible():
                region = region.united(QRegion(child.geometry()))
        self.setMask(region)

    def _update_slot(self, slot, tool, caption, number):
        number_used = tool.number if tool is not None else None
        slot.path_color = self._path_colors.get(number_used)
        slot.path_hidden = number_used in self._hidden_paths
        # Every field first: show_entry applies the whole state once.
        slot.expanded = tool is not None and tool.number == self._expanded
        slot.loaded = tool is not None and tool.number == self._loaded
        slot.show_entry(tool, caption, number)
