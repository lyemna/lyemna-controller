# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The HAL page's HAL tree tab (as LinuxCNC's Halshow): every component,
pin, parameter, signal, function and thread, from the running HAL when
there is one (else from the HAL files), in a tree with a filter.

Show: the selected item's details, and Watch (add it to the watch list),
Add to graph (its pins on the node canvas, to wire them), Go to node,
Set value… (test it); a pin, a branch of pins or a component can also be
dragged from the tree onto the node canvas. Watch: the watched items' live values, a lamp for
bits, Set / Clr for a bit that can be written and Set val for a number.
HAL command: a halcmd line run on the running HAL.

Writes (Set, Clr, Set val, a command that changes HAL) go to the running
HAL at once, can move the machine and are NOT saved to any file: the
first one asks, then they are allowed until the HAL page is left
(disarm). Only the commands hal_graph.check_hal_command allows run.
"""

import json

from PySide6.QtCore import QMimeData, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import hal_graph
from ..theme import (
    TOGGLE_STYLE,
    ACCENT,
    APP_BG,
    BORDER,
    BUTTON_STYLE,
    HAL_BIT_OFF_COLOR,
    HAL_BIT_ON_COLOR,
    HAL_TREE_FOLDER_COLOR,
    HAL_TYPE_COLORS,
    PANEL_BG,
    STATUS_HIGH,
    TEXT_COLOR,
    TEXT_MUTED,
    TEXT_STRONG,
    scrollbar_style,
)
from .icons import tinted_icon
from .hal_node_canvas import draw_type_marker, node_icon, node_icon_key, type_color
from .message_dialog import ask_confirm, ask_text, show_warning

_BUTTON_H = 38
_SMALL_H = 34
_ROLE = Qt.UserRole
# Rows alternate APP_BG / PANEL_BG; no focus frame round the text (it
# looked like an edit box); the whole row, indent included, shows the
# selection; Qt's small branch arrows are hidden, as each branch draws a
# bigger arrow and a folder in its icon (_branch_icon).
_TREE_STYLE = (
    f"QTreeWidget {{ background-color: {APP_BG}; alternate-background-color: {PANEL_BG};"
    f" color: {TEXT_COLOR}; border: 1px solid {BORDER}; border-radius: 4px; font-size: 13px;"
    " outline: 0; show-decoration-selected: 1; }"
    "QTreeWidget::item { padding: 4px 2px; min-height: 26px; border: none; }"
    f"QTreeWidget::item:selected {{ background-color: {ACCENT}; color: {TEXT_STRONG}; }}"
    f"QTreeWidget::branch:selected {{ background-color: {ACCENT}; }}"
    "QTreeWidget::branch { image: none; border-image: none; }"
) + scrollbar_style()
_ICON_W, _ICON_H = 40, 20     # arrow + folder, side by side
_EDIT_STYLE = (
    f"QLineEdit {{ background-color: {APP_BG}; color: {TEXT_COLOR}; border: 1px solid {BORDER};"
    " border-radius: 4px; padding: 4px 8px; font-size: 14px; }"
    f"QLineEdit:focus {{ border: 1px solid {ACCENT}; }}"
)
_BOX_STYLE = f"QFrame#halBox {{ background-color: {PANEL_BG}; border: 1px solid {BORDER}; border-radius: 6px; }}"
_BRANCHED = ("Pins", "Parameters")      # split by dots, as Halshow
_DETAIL_ORDER = ("kind", "state", "type", "dir", "value", "signal", "writer", "readers", "owner",
                 "thread", "order", "users", "period", "functions")


def _button(text, slot, height=_BUTTON_H):
    button = QPushButton(text)
    button.setMinimumHeight(height)
    button.setStyleSheet(BUTTON_STYLE)
    button.clicked.connect(slot)
    return button


def _heading(text):
    label = QLabel(text)
    label.setStyleSheet(f"color: {TEXT_COLOR}; font-size: 14px; font-weight: 700;")
    return label


def _caption(text, color=TEXT_MUTED):
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet(f"color: {color}; font-size: 12px;")
    return label


def _box():
    frame = QFrame()
    frame.setObjectName("halBox")
    frame.setStyleSheet(_BOX_STYLE)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(10, 8, 10, 10)
    layout.setSpacing(6)
    return frame, layout


def is_on(value):
    return str(value).upper() in ("TRUE", "1")


def write_command(section, name, details, value):
    """The halcmd line that gives `name` `value` (setp for a pin or a
    parameter, sets for a signal), or None when it can't be written: a
    pin a signal drives, an output, a read-only parameter, a signal with
    a writer."""
    if section == "Pins":
        if details.get("dir") not in ("in", "io") or details.get("signal"):
            return None
        return f"setp {name} {value}"
    if section == "Parameters":
        return f"setp {name} {value}" if details.get("dir") == "rw" else None
    if section == "Signals":
        return f"sets {name} {value}" if details.get("writer") in ("none", "") else None
    return None


class _PinTree(QTreeWidget):
    """The tree, with its pins draggable to the node canvas: the drag
    carries the pins of the item (hal_graph.PINS_MIME, a JSON list)."""

    def __init__(self, pins_of):
        super().__init__()
        self._pins_of = pins_of
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragOnly)
        self.setDefaultDropAction(Qt.CopyAction)

    def mimeTypes(self):
        return [hal_graph.PINS_MIME]

    def supportedDropActions(self):
        return Qt.CopyAction

    def mimeData(self, items):
        pins = self._pins_of(items[0].data(0, _ROLE)) if items else []
        if not pins:
            return None
        data = QMimeData()
        data.setData(hal_graph.PINS_MIME, json.dumps(pins[:hal_graph.MAX_EXTRA_PINS]).encode("utf-8"))
        return data


class HalBrowser(QWidget):
    addToGraphRequested = Signal(list)     # pin names
    goToRequested = Signal(str, str)       # "node" / "signal", name
    watchChanged = Signal(list)
    showAllChanged = Signal(bool)          # the Used / All switch

    def __init__(self, parent=None):
        super().__init__(parent)
        self._bridge = None
        self._items = {s: {} for s in hal_graph.BROWSE_SECTIONS}
        self._node_info = {}            # node: (component, main type), for its icon
        self._keys = None
        self._live = False
        self._armed = False
        self._watch = []
        self._watch_rows = {}
        self._current = None          # (section, name, branch)
        self._show_all = False        # All pins and parameters, or only the used ones

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 6, 0, 0)
        root.setSpacing(8)
        self._source = _caption("")
        root.addWidget(self._source)

        tree_box, tree_layout = _box()
        self._filter = QLineEdit()
        self._filter.setPlaceholderText("Filter tree")
        self._filter.setMinimumHeight(_BUTTON_H)
        self._filter.setStyleSheet(_EDIT_STYLE)
        self._filter.textChanged.connect(self._apply_filter)
        # Used: the pins and parameters on a signal or given a value; All:
        # every one HAL has (or the EtherCAT configuration and the
        # components declare, without a running HAL).
        switch = QHBoxLayout()
        switch.setSpacing(0)
        self._used_btn = QPushButton("Used")
        self._all_btn = QPushButton("All")
        for button, on in ((self._used_btn, False), (self._all_btn, True)):
            button.setCheckable(True)
            button.setMinimumHeight(_BUTTON_H)
            button.setFixedWidth(84)
            button.setStyleSheet(TOGGLE_STYLE)
            button.clicked.connect(lambda _c=False, v=on: self.set_show_all(v, emit=True))
            switch.addWidget(button)
        self._used_btn.setChecked(True)
        filter_row = QHBoxLayout()
        filter_row.addWidget(self._filter, stretch=1)
        filter_row.addSpacing(8)
        filter_row.addLayout(switch)
        tree_layout.addLayout(filter_row)
        self._tree = _PinTree(self._pins_for)
        self._tree.setHeaderHidden(True)
        self._tree.setStyleSheet(_TREE_STYLE)
        self._tree.setFixedHeight(380)
        self._tree.setAlternatingRowColors(True)
        self._tree.setFocusPolicy(Qt.NoFocus)          # no focus frame; the filter keeps the keys
        self._tree.setIndentation(18)
        self._tree.setIconSize(QSize(_ICON_W, _ICON_H))
        self._tree.setExpandsOnDoubleClick(False)       # a single tap opens / closes a branch
        self._icons = {}
        self._tree.currentItemChanged.connect(self._on_current)
        self._tree.itemClicked.connect(self._toggle_branch)
        self._tree.itemExpanded.connect(self._set_item_icon)
        self._tree.itemCollapsed.connect(self._set_item_icon)
        tree_layout.addWidget(self._tree)
        root.addWidget(tree_box)

        show_box, show_layout = _box()
        self._show_title = _heading("Show")
        self._show_text = _caption("Pick an item in the tree.", TEXT_COLOR)
        self._show_text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        show_layout.addWidget(self._show_title)
        show_layout.addWidget(self._show_text)
        row = QHBoxLayout()
        self._watch_btn = _button("Watch", self._watch_current)
        self._graph_btn = _button("Add to graph", self._add_current)
        self._goto_btn = _button("Go to node", self._go_current)
        self._set_btn = _button("Set value…", self._set_current)
        for button in (self._watch_btn, self._graph_btn, self._goto_btn, self._set_btn):
            row.addWidget(button)
        show_layout.addLayout(row)
        root.addWidget(show_box)

        watch_box, watch_layout = _box()
        head = QHBoxLayout()
        head.addWidget(_heading("Watch"))
        head.addStretch(1)
        head.addWidget(_button("Clear list", self._clear_watch, _SMALL_H))
        watch_layout.addLayout(head)
        self._watch_grid = QGridLayout()
        self._watch_grid.setHorizontalSpacing(8)
        self._watch_grid.setVerticalSpacing(4)
        watch_layout.addLayout(self._watch_grid)
        self._watch_empty = _caption("Nothing watched: pick a pin, signal or parameter and tap Watch.")
        watch_layout.addWidget(self._watch_empty)
        root.addWidget(watch_box)

        cmd_box, cmd_layout = _box()
        cmd_layout.addWidget(_heading("HAL command"))
        row = QHBoxLayout()
        self._command = QLineEdit()
        self._command.setPlaceholderText("show pin motion   ·   setp and2.0.in0 1")
        self._command.setMinimumHeight(_BUTTON_H)
        self._command.setStyleSheet(_EDIT_STYLE)
        self._command.returnPressed.connect(self._execute)
        row.addWidget(self._command, stretch=1)
        row.addWidget(_button("Execute", self._execute))
        cmd_layout.addLayout(row)
        cmd_layout.addWidget(_caption("Commands run on the running HAL now and are NOT saved to any file. "
                                      "Ones that change it can move the machine."))
        self._output = QLabel("")
        self._output.setWordWrap(True)
        self._output.setTextInteractionFlags(Qt.TextSelectableByMouse)
        mono = QFont("Monospace")
        mono.setStyleHint(QFont.TypeWriter)
        mono.setPixelSize(12)
        self._output.setFont(mono)
        self._output.setStyleSheet(f"color: {TEXT_COLOR};")
        cmd_layout.addWidget(self._output)
        root.addWidget(cmd_box)
        root.addStretch(1)
        self._update_buttons()

    # -- binding / data ---------------------------------------------------------

    def bind(self, bridge):
        self._bridge = bridge
        bridge.halCommandDone.connect(self._on_command_done)

    def set_show_all(self, on, emit=False):
        self._show_all = bool(on)
        self._used_btn.setChecked(not self._show_all)
        self._all_btn.setChecked(self._show_all)
        self._keys = None
        self._fill_tree()
        if emit:
            self.showAllChanged.emit(self._show_all)

    def _names(self, section):
        """A section's names the switch shows."""
        items = self._items.get(section, {})
        if self._show_all:
            return list(items)
        return [n for n, d in items.items() if d.get("used", True)]

    def set_watch(self, names):
        self._watch = [n for n in names if hal_graph.valid_watch(n)][:hal_graph.MAX_WATCH]
        self._rebuild_watch()

    def disarm(self):
        """Writes ask again (the HAL page was left)."""
        self._armed = False

    def set_data(self, items, live):
        """The tree's items (hal_graph.browse_items) and whether they come
        from the running HAL."""
        self._items, self._live = items, live
        counts = ", ".join(f"{len(self._names(s))} {s.lower()}" for s in hal_graph.BROWSE_SECTIONS
                           if self._names(s))
        self._source.setText(("From the running HAL: " if live else
                              "From the HAL files (LinuxCNC isn't running here): ") + counts)
        keys = tuple(frozenset(self._names(s)) for s in hal_graph.BROWSE_SECTIONS)
        if keys != self._keys:
            self._keys = keys
            self._fill_tree()
        self._show_current()
        self._update_watch_values()

    def _branch_icon(self, open_):
        """A branch's icon: a big chevron (> closed, v open) and a folder."""
        key = ("branch", open_)
        if key not in self._icons:
            pixmap = QPixmap(_ICON_W * 2, _ICON_H * 2)          # 2x, sharp on any screen
            pixmap.fill(Qt.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.Antialiasing)
            pen = QPen(QColor(TEXT_COLOR), 4.4)
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            painter.setPen(pen)
            # A chevron, > closed or v open, in a 36 px square (2x).
            points = ([QPointF(10, 13), QPointF(19, 24), QPointF(28, 13)] if open_
                      else [QPointF(13, 10), QPointF(24, 20), QPointF(13, 30)])
            painter.drawPolyline(points)
            folder = tinted_icon("folder.svg", HAL_TREE_FOLDER_COLOR, 36)
            painter.drawPixmap(42, 2, folder.pixmap(36, 36))
            painter.end()
            pixmap.setDevicePixelRatio(2.0)
            self._icons[key] = QIcon(pixmap)
        return self._icons[key]

    def _node_icon(self, node, open_=None):
        """A node's icon in the tree, in place of the folder: its card's
        family icon (node_icon_key) in its main type colour; a chevron
        first when it is a branch (`open_` not None)."""
        comp, kind = self._node_info.get(node, (None, None))
        key = ("node", node_icon_key(hal_graph.Node(node, comp=comp)), kind, open_)
        if key not in self._icons:
            pixmap = QPixmap(_ICON_W * 2, _ICON_H * 2)
            pixmap.fill(Qt.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.Antialiasing)
            if open_ is not None:
                pen = QPen(QColor(TEXT_COLOR), 4.4)
                pen.setCapStyle(Qt.RoundCap)
                pen.setJoinStyle(Qt.RoundJoin)
                painter.setPen(pen)
                painter.drawPolyline([QPointF(10, 13), QPointF(19, 24), QPointF(28, 13)] if open_
                                     else [QPointF(13, 10), QPointF(24, 20), QPointF(13, 30)])
            painter.drawPixmap(QRectF(42, 2, 36, 36), node_icon(key[1], type_color(kind).name(), 36),
                               QRectF(0, 0, 36, 36))
            painter.end()
            pixmap.setDevicePixelRatio(2.0)
            self._icons[key] = QIcon(pixmap)
        return self._icons[key]

    def _leaf_icon(self, kind):
        """A leaf's icon: blank where a branch has its arrow, then the HAL
        type's marker (pins and parameters: its shape and colour), so names
        line up."""
        key = ("leaf", kind)
        if key not in self._icons:
            pixmap = QPixmap(_ICON_W * 2, _ICON_H * 2)
            pixmap.fill(Qt.transparent)
            if kind in HAL_TYPE_COLORS:
                # The type's shape and colour, as the pins on the node canvas.
                painter = QPainter(pixmap)
                painter.setRenderHint(QPainter.Antialiasing)
                draw_type_marker(painter, kind, QPointF(60, 20), 9, True, PANEL_BG, Qt.NoPen)
                painter.end()
            pixmap.setDevicePixelRatio(2.0)
            self._icons[key] = QIcon(pixmap)
        return self._icons[key]

    def _set_item_icon(self, item):
        """A node (a branch of pins, or a component) shows its icon; any
        other branch a folder, a pin its type's dot."""
        section, name, _branch = item.data(0, _ROLE)
        is_node = section in ("Pins", "Components") and name in self._node_info
        if item.childCount():
            item.setIcon(0, self._node_icon(name, item.isExpanded()) if is_node
                         else self._branch_icon(item.isExpanded()))
        elif is_node and section == "Components":
            item.setIcon(0, self._node_icon(name))
        else:
            item.setIcon(0, self._leaf_icon(self._items.get(section, {}).get(name, {}).get("type")))

    def _nodes_info(self):
        """{node: (component, main type)} from the pins' details: the type
        a card's title shows (its first output's, else its first pin's)."""
        info, first = {}, {}
        for details in self._items.get("Pins", {}).values():
            node = details.get("node")
            if not node:
                continue
            kind = details.get("type") if details.get("type") in HAL_TYPE_COLORS else None
            if node not in info:
                info[node] = (details.get("comp"), None)
            if kind and details.get("dir") == "out" and info[node][1] is None:
                info[node] = (info[node][0], kind)
            first.setdefault(node, kind)
        return {n: (comp, kind or first.get(n)) for n, (comp, kind) in info.items()}

    def _toggle_branch(self, item, _column=0):
        """A tap on a branch opens it (and a second tap closes it)."""
        if item.childCount():
            item.setExpanded(not item.isExpanded())

    def _open_keys(self):
        """The (section, name) of every open folder."""
        keys, stack = set(), [self._tree.topLevelItem(i) for i in range(self._tree.topLevelItemCount())]
        while stack:
            item = stack.pop()
            if item.isExpanded():
                section, name, _branch = item.data(0, _ROLE)
                keys.add((section, name))
            stack.extend(item.child(i) for i in range(item.childCount()))
        return keys

    def _fill_tree(self):
        # Made again when the names change (live reads, the Used | All
        # switch): the folders that were open stay open, and the list stays
        # where it was scrolled, else each read closed what was being read.
        opened = self._open_keys()
        scroll = self._tree.verticalScrollBar().value()
        current = self._current
        self._tree.clear()
        found = None
        self._keys = tuple(frozenset(self._names(s)) for s in hal_graph.BROWSE_SECTIONS)
        self._node_info = self._nodes_info()
        for section in hal_graph.BROWSE_SECTIONS:
            names = sorted(self._names(section), key=hal_graph.natural_key)
            top = QTreeWidgetItem([f"{section} ({len(names)})"])
            top.setData(0, _ROLE, (section, "", True))
            self._tree.addTopLevelItem(top)
            if section in _BRANCHED:
                branches = {}
                for name in names:
                    parent, parts = top, name.split(".")
                    for depth in range(1, len(parts)):
                        prefix = ".".join(parts[:depth])
                        if prefix not in branches:
                            branches[prefix] = QTreeWidgetItem(parent, [parts[depth - 1]])
                            branches[prefix].setData(0, _ROLE, (section, prefix, True))
                        parent = branches[prefix]
                    leaf = QTreeWidgetItem(parent, [parts[-1]])
                    leaf.setData(0, _ROLE, (section, name, False))
                    if current == (section, name, False):
                        found = leaf
            else:
                for name in names:
                    leaf = QTreeWidgetItem(top, [name])
                    leaf.setData(0, _ROLE, (section, name, False))
                    if current == (section, name, False):
                        found = leaf
                    for child in self._items[section][name].get("children", ()):
                        sub = QTreeWidgetItem(leaf, [child])
                        sub.setData(0, _ROLE, ("Functions", child, False))
        stack = [self._tree.topLevelItem(i) for i in range(self._tree.topLevelItemCount())]
        while stack:
            item = stack.pop()
            self._set_item_icon(item)
            stack.extend(item.child(i) for i in range(item.childCount()))
        if opened:
            stack = [self._tree.topLevelItem(i) for i in range(self._tree.topLevelItemCount())]
            while stack:
                item = stack.pop()
                section, name, _branch = item.data(0, _ROLE)
                if (section, name) in opened:
                    item.setExpanded(True)
                stack.extend(item.child(i) for i in range(item.childCount()))
        if found is not None:
            self._tree.setCurrentItem(found)
        self._apply_filter(self._filter.text())
        self._tree.verticalScrollBar().setValue(scroll)

    def _apply_filter(self, text):
        words = text.lower().split()

        def visit(item):
            section, name, branch = item.data(0, _ROLE)
            shown_children = [visit(item.child(i)) for i in range(item.childCount())]
            own = bool(words) and not branch and all(w in name.lower() for w in words)
            shown = not words or own or any(shown_children)
            item.setHidden(not shown)
            if words and any(shown_children):
                item.setExpanded(True)
            return shown

        for i in range(self._tree.topLevelItemCount()):
            visit(self._tree.topLevelItem(i))

    # -- show ---------------------------------------------------------------

    def _on_current(self, item, _previous=None):
        self._current = item.data(0, _ROLE) if item is not None else None
        self._show_current()

    def _details(self, section, name):
        return self._items.get(section, {}).get(name)

    def _show_current(self):
        if self._current is None:
            self._update_buttons()
            return
        section, name, branch = self._current
        if branch:
            pins = self._branch_pins(section, name)
            self._show_title.setText(name or section)
            self._show_text.setText(f"{len(pins)} pins under it." if section == "Pins" else
                                    f"{self._tree.currentItem().childCount()} items.")
        else:
            details = self._details(section, name) or {}
            self._show_title.setText(name)
            lines = [f"{section[:-1] if section.endswith('s') else section}"]
            for key in _DETAIL_ORDER:
                if details.get(key) not in (None, ""):
                    lines.append(f"{key}: {details[key]}")
            self._show_text.setText("\n".join(lines))
        self._update_buttons()

    def _branch_pins(self, section, prefix):
        if section == "Pins":
            names = self._names("Pins")
            return hal_graph.pins_under(prefix, names) if prefix else list(names)
        if section == "Components":
            return [p for p in self._names("Pins") if self._items["Pins"][p].get("owner") == prefix]
        return []

    def _update_buttons(self):
        cur = self._current
        section = cur[0] if cur else None
        leaf = cur is not None and not cur[2]
        self._watch_btn.setEnabled(leaf and section in ("Pins", "Signals", "Parameters"))
        self._graph_btn.setEnabled(cur is not None and section in ("Pins", "Components") and (leaf or section == "Pins"))
        self._goto_btn.setEnabled(leaf and section in ("Pins", "Components", "Signals"))
        details = self._details(section, cur[1]) if leaf else None
        self._set_btn.setEnabled(bool(self._live and details is not None
                                      and write_command(section, cur[1], details, 0)))

    # -- actions ------------------------------------------------------------

    def _watch_current(self):
        section, name, _branch = self._current
        key = f"{section}:{name}"
        if key not in self._watch and len(self._watch) < hal_graph.MAX_WATCH:
            self._watch.append(key)
            self._rebuild_watch()
            self.watchChanged.emit(list(self._watch))

    def _pins_for(self, current):
        """The pins Add to graph (or a drag) takes for a tree item."""
        if current is None:
            return []
        section, name, branch = current
        if section not in ("Pins", "Components"):
            return []
        if section == "Pins" and not branch:
            return [name]
        if section == "Components" and not branch:
            pins = self._branch_pins("Components", name)
            return pins or [p for p in self._items["Pins"] if hal_graph.node_of(p, {name}) == name]
        return self._branch_pins(section, name)

    def _add_current(self):
        pins = self._pins_for(self._current)
        if pins:
            self.addToGraphRequested.emit(pins)

    def _go_current(self):
        section, name, _branch = self._current
        if section == "Signals":
            self.goToRequested.emit("signal", name)
        elif section == "Pins":
            self.goToRequested.emit("pin", name)
        else:
            self.goToRequested.emit("node", name)

    def _set_current(self):
        section, name, _branch = self._current
        self._prompt_value(section, name)

    def _prompt_value(self, section, name):
        details = self._details(section, name) or {}
        kind = details.get("type", "float")
        text = ask_text(self, "Set value", f"{name} ({kind}): on the running HAL, not saved",
                        details.get("value", ""),
                        validator=lambda t: hal_graph.check_value(kind if kind in hal_graph.HAL_TYPES else "float", t))
        if text is not None:
            command = write_command(section, name, details, text)
            if command:
                self._run(command)

    def _execute(self):
        self._run(self._command.text())

    def _run(self, text):
        try:
            _words, writes = hal_graph.check_hal_command(text)
        except hal_graph.HalEditError as exc:
            self._output.setText(str(exc))
            self._output.setStyleSheet(f"color: {STATUS_HIGH};")
            return
        if writes and not self._armed:
            if not ask_confirm(self, "Test on the running HAL",
                               "This changes the running HAL now. It can move the machine, and it is "
                               "NOT saved: LinuxCNC's next start uses the files again.\n\n"
                               "Allow changes until you leave the HAL page?",
                               confirm="Allow", cancel="Cancel", destructive=True):
                return
            self._armed = True
        try:
            self._bridge.run_hal_command(text)
        except hal_graph.HalEditError as exc:
            show_warning(self, "HAL command", str(exc))
            return
        self._output.setStyleSheet(f"color: {TEXT_MUTED};")
        self._output.setText(f"$ halcmd {text}")

    def _on_command_done(self, text, ok):
        lines = text.splitlines()
        if len(lines) > 30:
            lines = lines[:30] + [f"… {len(lines) - 30} more lines"]
        self._output.setStyleSheet(f"color: {TEXT_COLOR if ok else STATUS_HIGH};")
        self._output.setText("\n".join(lines))

    # -- watch list ------------------------------------------------------------

    def _clear_watch(self):
        self._watch = []
        self._rebuild_watch()
        self.watchChanged.emit([])

    def _unwatch(self, key):
        if key in self._watch:
            self._watch.remove(key)
            self._rebuild_watch()
            self.watchChanged.emit(list(self._watch))

    def _rebuild_watch(self):
        while self._watch_grid.count():
            item = self._watch_grid.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self._watch_rows = {}
        for row, key in enumerate(self._watch):
            section, _sep, name = key.partition(":")
            value = QLabel("")
            value.setFixedWidth(70)
            value.setAlignment(Qt.AlignCenter)
            label = QLabel(name)
            label.setStyleSheet(f"color: {TEXT_COLOR};")
            buttons = QWidget()
            line = QHBoxLayout(buttons)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(4)
            set_btn = _button("Set", lambda _c=False, s=section, n=name: self._write(s, n, "1"), _SMALL_H)
            clr_btn = _button("Clr", lambda _c=False, s=section, n=name: self._write(s, n, "0"), _SMALL_H)
            val_btn = _button("Set val", lambda _c=False, s=section, n=name: self._prompt_value(s, n), _SMALL_H)
            drop = _button("✕", lambda _c=False, k=key: self._unwatch(k), _SMALL_H)
            drop.setFixedWidth(40)
            for button in (set_btn, clr_btn, val_btn, drop):
                line.addWidget(button)
            self._watch_grid.addWidget(value, row, 0)
            self._watch_grid.addWidget(label, row, 1)
            self._watch_grid.addWidget(buttons, row, 2)
            self._watch_rows[key] = (value, label, set_btn, clr_btn, val_btn)
        self._watch_grid.setColumnStretch(1, 1)
        self._watch_empty.setVisible(not self._watch)
        self._update_watch_values()

    def _write(self, section, name, value):
        command = write_command(section, name, self._details(section, name) or {}, value)
        if command:
            self._run(command)

    def _update_watch_values(self):
        for key, (value, label, set_btn, clr_btn, val_btn) in self._watch_rows.items():
            section, _sep, name = key.partition(":")
            details = self._details(section, name)
            if details is None:
                value.setText("—")
                value.setStyleSheet(f"color: {TEXT_MUTED};")
                label.setStyleSheet(f"color: {TEXT_MUTED};")
                for button in (set_btn, clr_btn, val_btn):
                    button.setVisible(False)
                continue
            label.setStyleSheet(f"color: {TEXT_COLOR};")
            bit = details.get("type") == "bit"
            if bit:
                lamp = HAL_BIT_ON_COLOR if is_on(details.get("value")) else HAL_BIT_OFF_COLOR
                value.setText("●")
                value.setStyleSheet(f"color: {lamp}; font-size: 20px;")
            else:
                value.setText(str(details.get("value", ""))[:12])
                value.setStyleSheet(f"color: {TEXT_STRONG}; font-size: 13px;")
            writable = self._live and write_command(section, name, details, 0) is not None
            set_btn.setVisible(bit and writable)
            clr_btn.setVisible(bit and writable)
            val_btn.setVisible(not bit and writable)
