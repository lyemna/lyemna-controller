# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The History bar under the 3D view: the part's steps in the order they
were made (each sketch, extrude, fillet, chamfer, plane...), and a marker.

    History  |<  <  >  >  >|   [sketch] [extrude] [sketch] [extrude] |o

The part is built up to the marker. Moving it back only changes what is
shown: the design isn't touched, nothing is lost, and Export STEP writes
the whole part. A feature added while it is back goes in at the marker,
before the later ones (as in CAD programs), as one Undo step.

`History` (no widgets) keeps the marker; `HistoryBar` draws it. The marker
is kept as the number of model3d features built, not as a step number, so
it stays on its feature when others come and go.
"""

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QObject, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QScrollArea, QToolTip, QWidget

from cnc_ui.theme import ACCENT, BORDER, BUTTON_BG, BUTTON_HOVER, MENU_STYLE, PANEL_BG, TEXT_MUTED, TEXT_STRONG

from .sketch import describe

PLAY_MS = 600           # each step stays this long once it is built
_ICONS = Path(__file__).resolve().parent / "icons"
_KIND_ICONS = {"extrude": "extrude.svg", "fillet": "fillet.svg", "chamfer": "chamfer.svg",
               "combine": "combine_bodies.svg", "plane": "offset_plane.svg"}


class Step:
    """One step: the sketch of feature `index`, or the feature itself."""

    __slots__ = ("kind", "index", "name", "tip", "icon", "hidden")

    def __init__(self, kind, index, name, tip, icon, hidden=False):
        self.kind = kind        # "sketch" or "feature"
        self.index = index      # in model3d
        self.name = name
        self.tip = tip
        self.icon = icon
        self.hidden = hidden    # suppressed


def _named(feature, fallback):
    name = feature.get("name")
    return name if isinstance(name, str) and name else fallback


def steps_of(model3d):
    """The steps of a part's 3D features, named as in the Browser. The node
    graph's own entry and a Part node's body aren't steps."""
    steps, counts, sketches = [], {}, 0
    for index, feature in enumerate(model3d or ()):
        if not isinstance(feature, dict):
            continue
        kind = str(feature.get("type", "feature"))
        if kind == "nodes" or (kind == "combine" and feature.get("part")):
            continue
        hidden = bool(feature.get("hidden"))
        if kind == "extrude" and feature.get("sketch"):
            sketches += 1
            steps.append(Step("sketch", index, f"Sketch{sketches}", "Sketch", "new_sketch.svg", hidden))
        counts[kind] = counts.get(kind, 0) + 1
        name = _named(feature, f"{kind.title()}{counts[kind]}")
        tip = f"Offset Plane · {feature.get('distance', 0):g} mm" if kind == "plane" else describe(feature)
        steps.append(Step("feature", index, name, tip, _KIND_ICONS.get(kind, "body.svg"), hidden))
    return steps


def _graph_end(model3d):
    from .node_view import graph_span  # noqa: PLC0415 - node_view imports the 3D view's widgets

    return graph_span(model3d)[1]


def with_new(plugin, model3d, feature):
    """`model3d` with `feature` added: at the marker, else at the end."""
    history = getattr(plugin, "history", None)
    return history.insert(model3d, feature) if history is not None else list(model3d) + [feature]


class History(QObject):
    # The steps or the marker changed; True: the part must be built again
    # (a design change builds it by itself).
    changed = Signal(bool)
    playingChanged = Signal(bool)

    def __init__(self, plugin):
        super().__init__()
        self._plugin = plugin
        design = plugin.context.design.current() or {}
        self._name = design.get("name")
        self._model3d = list(design.get("model3d") or [])
        # None: at the end. Else (features built, the next one's sketch shown).
        self._at = None
        self.playing = False
        self._waiting = False           # playing: for the step's build
        self._next = QTimer(self)
        self._next.setSingleShot(True)
        self._next.setInterval(PLAY_MS)
        self._next.timeout.connect(self._play_next)
        plugin.context.design.designChanged.connect(self._on_design_changed)
        plugin.session.built.connect(self._on_built)
        plugin.session.failed.connect(self._on_failed)

    # -- the marker ------------------------------------------------------------------

    def steps(self):
        return steps_of(self._model3d)

    def rolled_back(self):
        return self._at is not None

    def count(self):
        """How many of the design's 3D features are built."""
        return len(self._model3d) if self._at is None else self._at[0]

    def position(self):
        """How many steps are before the marker."""
        steps = self.steps()
        if self._at is None:
            return len(steps)
        count, sketch = self._at
        return sum(1 for s in steps if s.index < count or (sketch and s.kind == "sketch" and s.index == count))

    def shown_sketch(self):
        """The feature whose sketch is the last step before the marker (the
        view draws it: the part doesn't show it yet), or None."""
        return self._at[0] if self._at is not None and self._at[1] else None

    def go(self, position):
        """Move the marker after step `position` (0: before the first)."""
        steps = self.steps()
        position = max(0, min(len(steps), int(position)))
        if position == len(steps):
            at = None
        elif position == 0:
            at = (0, False)
        else:
            step = steps[position - 1]
            at = (step.index, True) if step.kind == "sketch" else (step.index + 1, False)
        if at == self._at:
            return False
        before = self.count()
        self._at = at
        rebuild = self.count() != before
        self.changed.emit(rebuild)
        return rebuild

    def to_end(self):
        self.pause()
        self.go(len(self.steps()))

    def reveal(self, index):
        """Feature `index` is about to be edited: not left after the marker."""
        self.pause()
        if self._at is not None and index >= self._at[0]:
            for position, step in enumerate(self.steps(), start=1):
                if step.kind == "feature" and step.index == index:
                    self.go(position)

    # -- what is built -----------------------------------------------------------------

    def _insert_index(self, model3d):
        if self._at is None:
            return len(model3d)
        # Never inside what the node graph made: it writes that part whole.
        return min(len(model3d), max(self._at[0], _graph_end(model3d)))

    def insert(self, model3d, feature):
        out = list(model3d)
        out.insert(self._insert_index(out), feature)
        return out

    def built(self, model3d):
        """The features to build of the saved `model3d`."""
        return list(model3d) if self._at is None else list(model3d)[:self._at[0]]

    def built_draft(self, model3d, draft):
        """The features to build of a preview: up to the marker, and always
        with the one being set up."""
        if self._at is None:
            return list(draft)
        if len(draft) > len(model3d):
            return list(draft)[:self._insert_index(model3d) + 1]
        edited = next((i for i, (a, b) in enumerate(zip(model3d, draft)) if a != b), -1)
        return list(draft)[:max(self._at[0], edited + 1)]

    def _on_design_changed(self, design):
        design = design or {}
        old, new = self._model3d, list(design.get("model3d") or [])
        same_part = design.get("name") == self._name
        self._model3d, self._name = new, design.get("name")
        if self._at is not None:
            if not same_part:
                self._at = None         # another project
            elif len(new) != len(old):
                self._at = self._moved(old, new)
            if self._at is not None and self.position() >= len(self.steps()):
                self._at = None
        self.changed.emit(False)

    def _moved(self, old, new):
        """The marker after features were added or deleted (Undo too)."""
        count, sketch = self._at
        delta = len(new) - len(old)
        where = next((i for i, (a, b) in enumerate(zip(old, new)) if a != b), min(len(old), len(new)))
        if delta > 0 and where <= self._insert_index(old):
            return max(count, where) + delta, False     # a new one is built at once
        if delta < 0 and where < count:
            return max(where, count + delta), sketch
        return min(count, len(new)), sketch and count < len(new)

    # -- play ----------------------------------------------------------------------------

    def play(self):
        """Build the part again step by step, from the marker (from the
        start when it is at the end)."""
        if self.playing or not self.steps():
            return
        self.playing = True
        self.playingChanged.emit(True)
        if self._at is None:
            self._show(0)
        else:
            self._play_next()

    def pause(self):
        self._next.stop()
        self._waiting = False
        if self.playing:
            self.playing = False
            self.playingChanged.emit(False)

    def _show(self, position):
        rebuild = self.go(position)
        if self._at is None:
            self.pause()                # the whole part: done
        elif rebuild and self._plugin.session.available():
            self._waiting = True        # _on_built goes on
        else:
            self._next.start()

    def _play_next(self):
        if self.playing:
            self._show(self.position() + 1)

    def _on_built(self, result):
        if self.playing and self._waiting and getattr(result, "tag", None) == "preview":
            self._waiting = False
            self._next.start()

    def _on_failed(self, _message, tag):
        if tag == "preview":
            self.pause()                # stays on the step that can't be built


# -- the bar -----------------------------------------------------------------------------

_CELL, _GAP, _HEIGHT = 36, 10, 46       # px: a step a finger can tap
_MARGIN = 8
_INFO_WIDTH = 120
_MARKER_REACH = 14                      # px each side of the marker that take it
_DRAG_PX = 8
_HOLD_MS = 550


@lru_cache(maxsize=64)
def _icon(name):
    return QIcon(str(_ICONS / name))


class _Strip(QWidget):
    """The steps and the marker, painted (a part has up to hundreds)."""

    selected = Signal(int)          # step number, from 0
    opened = Signal(int)
    menuAsked = Signal(int, object)     # step number, global position
    moved = Signal(int)             # the marker, after this many steps

    def __init__(self, parent=None):
        super().__init__(parent)
        self.steps = []
        self.position = 0
        self.current = None
        self._press = None              # (x, global x, step or None, scroll value)
        self._mode = None               # "marker", "pan" or "tap"
        self._hold = QTimer(self)
        self._hold.setSingleShot(True)
        self._hold.setInterval(_HOLD_MS)
        self._hold.timeout.connect(self._held)
        self.setFixedHeight(_HEIGHT)
        self.setMouseTracking(True)
        self.set_state([], 0, None)

    def set_state(self, steps, position, current):
        self.steps, self.position, self.current = steps, position, current
        self.setFixedWidth(2 * _MARGIN + len(steps) * (_CELL + _GAP) + 2 * _GAP)
        self.update()

    def cell(self, i):
        return QRectF(_MARGIN + _GAP + i * (_CELL + _GAP), 3, _CELL, _CELL)

    def marker_x(self, position=None):
        position = self.position if position is None else position
        return _MARGIN + _GAP / 2 + position * (_CELL + _GAP)

    def step_at(self, x):
        i = int((x - _MARGIN - _GAP / 2) // (_CELL + _GAP))
        return i if 0 <= i < len(self.steps) else None

    def position_at(self, x):
        return max(0, min(len(self.steps), round((x - self.marker_x(0)) / (_CELL + _GAP))))

    def _on_marker(self, x):
        return bool(self.steps) and abs(x - self.marker_x()) <= _MARKER_REACH

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        for i, step in enumerate(self.steps):
            r = self.cell(i)
            # After the marker: not in the part shown. Suppressed: never is.
            p.setOpacity(0.35 if i >= self.position or step.hidden else 1.0)
            p.setBrush(QColor(BUTTON_BG))
            p.setPen(QPen(QColor(ACCENT if i == self.current else BORDER), 2 if i == self.current else 1))
            p.drawRoundedRect(r, 5, 5)
            _icon(step.icon).paint(p, r.adjusted(6, 6, -6, -6).toRect())
            if step.hidden:
                p.setPen(QPen(QColor(TEXT_STRONG), 1.5))
                p.drawLine(r.bottomLeft() + QPointF(6, -6), r.topRight() + QPointF(-6, 6))
        p.setOpacity(1.0)
        if self.steps:
            if self.position:           # the step the part stands at
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(ACCENT))
                p.drawEllipse(QPointF(self.cell(self.position - 1).center().x(), _HEIGHT - 3), 2, 2)
            x = self.marker_x()
            p.setPen(QPen(QColor(ACCENT), 2))
            p.drawLine(QPointF(x, 2), QPointF(x, _HEIGHT - 12))
            p.setBrush(QColor(PANEL_BG))
            p.drawEllipse(QPointF(x, _HEIGHT - 7), 5, 5)
        p.end()

    def _scroll_bar(self):
        area = self.parentWidget().parentWidget() if self.parentWidget() is not None else None
        return area.horizontalScrollBar() if isinstance(area, QScrollArea) else None

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        x = event.position().x()
        bar = self._scroll_bar()
        self._mode = "marker" if self._on_marker(x) else "tap"
        self._press = (event.globalPosition(), self.step_at(x), bar.value() if bar is not None else 0)
        if self._mode == "tap" and self._press[1] is not None:
            self._hold.start()

    def mouseMoveEvent(self, event):
        x = event.position().x()
        if self._press is None:
            self.setCursor(Qt.SizeHorCursor if self._on_marker(x) else Qt.ArrowCursor)
            i = self.step_at(x)
            self.setToolTip("" if i is None else f"{self.steps[i].name}: {self.steps[i].tip}")
            return
        if self._mode == "marker":
            self.moved.emit(self.position_at(x))
            return
        dx = event.globalPosition().x() - self._press[0].x()
        if self._mode == "tap" and abs(dx) > _DRAG_PX:
            self._mode = "pan"
            self._hold.stop()
        if self._mode == "pan":
            bar = self._scroll_bar()
            if bar is not None:
                bar.setValue(int(self._press[2] - dx))

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        self._hold.stop()
        press, mode, self._press, self._mode = self._press, self._mode, None, None
        if press is not None and mode == "tap" and press[1] is not None and press[1] < len(self.steps):
            self.selected.emit(press[1])

    def mouseDoubleClickEvent(self, event):
        i = self.step_at(event.position().x())
        if event.button() == Qt.LeftButton and i is not None and not self._on_marker(event.position().x()):
            self._press = self._mode = None
            self.opened.emit(i)

    def contextMenuEvent(self, event):
        i = self.step_at(event.pos().x())
        if i is not None:
            self.menuAsked.emit(i, event.globalPos())

    def _held(self):
        """Press and hold: the menu, for a finger (no right click)."""
        press, self._press, self._mode = self._press, None, None
        if press is not None and press[1] is not None and press[1] < len(self.steps):
            self.menuAsked.emit(press[1], press[0].toPoint())


def _transport_icon(shape, size=18):
    """start / back / play / pause / forward / end, in the theme's text colour."""
    ratio = 2
    pixmap = QPixmap(size * ratio, size * ratio)
    pixmap.fill(Qt.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size * ratio / 18, size * ratio / 18)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(TEXT_STRONG))

    def triangle(x0, x1, half):
        p.drawPolygon(QPolygonF([QPointF(x0, 9 - half), QPointF(x0, 9 + half), QPointF(x1, 9)]))

    if shape == "play":
        triangle(4, 16, 7)
    elif shape == "pause":
        p.drawRect(QRectF(4, 3, 3.5, 12))
        p.drawRect(QRectF(10.5, 3, 3.5, 12))
    elif shape == "back":
        triangle(12.5, 5.5, 4.5)
    elif shape == "forward":
        triangle(5.5, 12.5, 4.5)
    elif shape == "start":
        triangle(13.5, 6, 4.5)
        p.drawRect(QRectF(3.5, 4.5, 2, 9))
    elif shape == "end":
        triangle(4.5, 12, 4.5)
        p.drawRect(QRectF(12.5, 4.5, 2, 9))
    p.end()
    pixmap.setDevicePixelRatio(ratio)
    return QIcon(pixmap)


_BUTTON = (
    "QPushButton { background: transparent; border: none; border-radius: 4px; }"
    f"QPushButton:hover {{ background-color: {BUTTON_HOVER}; }}"
    f"QPushButton:pressed {{ background-color: {BORDER}; }}"
)


class HistoryBar(QFrame):
    def __init__(self, plugin, parent=None):
        super().__init__(parent)
        self._plugin = plugin
        self._history = plugin.history
        self._selected = None           # (kind, model3d index)
        self.setObjectName("historyBar")
        self.setStyleSheet(f"QFrame#historyBar {{ background-color: {PANEL_BG}; border: 1px solid {BORDER}; "
                           "border-radius: 6px; }")
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 1, 8, 1)
        row.setSpacing(2)
        title = QLabel("History")
        title.setStyleSheet(f"QLabel {{ color: {TEXT_STRONG}; font-size: 14px; font-weight: 600; }}")
        row.addWidget(title)
        row.addSpacing(10)
        self.buttons = {}
        for name, tip, slot in (
            ("start", "To the start", lambda: self._step_to(0)),
            ("back", "One step back", lambda: self._step_to(self._history.position() - 1)),
            ("play", "Play the steps", self._toggle_play),
            ("forward", "One step forward", lambda: self._step_to(self._history.position() + 1)),
            ("end", "To the end (the whole part)", self._history.to_end),
        ):
            button = QPushButton()
            button.setFixedSize(38, 36)
            button.setIconSize(QSize(18, 18))
            button.setIcon(_transport_icon(name))
            button.setToolTip(tip)
            button.setAccessibleName(tip)
            button.setStyleSheet(_BUTTON)
            button.clicked.connect(lambda _checked=False, run=slot: run())
            row.addWidget(button)
            self.buttons[name] = button
        row.addSpacing(8)
        self.strip = _Strip()
        self._area = QScrollArea()
        self._area.setFrameShape(QFrame.NoFrame)
        self._area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._area.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        self._area.setFixedHeight(_HEIGHT)
        self._area.setMinimumWidth(_CELL + 4 * _GAP)
        self._area.setWidget(self.strip)
        self._area.viewport().setAutoFillBackground(False)
        row.addWidget(self._area, stretch=1)
        self.info = QLabel()
        self.info.setStyleSheet(f"QLabel {{ color: {TEXT_MUTED}; font-size: 12px; }}")
        # One width for every text: a long name must not widen the window.
        self.info.setFixedWidth(_INFO_WIDTH)
        self.info.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row.addWidget(self.info)
        self.strip.moved.connect(self._step_to)
        self.strip.selected.connect(self._select)
        self.strip.opened.connect(self._open)
        self.strip.menuAsked.connect(self._menu)
        self._history.changed.connect(self._on_history)
        self._history.playingChanged.connect(self._on_playing)
        for tool in (plugin.sketcher, plugin.edge_tool, plugin.extrude_tool, plugin.plane_tool):
            tool.changed.connect(self._on_tools)
        self.refresh()

    # -- what it shows -----------------------------------------------------------------

    def _on_history(self, _rebuild):
        self.refresh()

    def _tool_open(self):
        """A sketch or a feature's values are open: the marker waits (their
        preview and picks are for the part as it is now)."""
        p = self._plugin
        return (p.sketcher.state != "idle" or p.edge_tool.active() or p.extrude_tool.active
                or p.plane_tool.active)

    def _on_tools(self):
        if self._tool_open():
            self._history.pause()
        self.refresh()

    def _on_playing(self, playing):
        self.buttons["play"].setIcon(_transport_icon("pause" if playing else "play"))
        self.buttons["play"].setToolTip("Pause" if playing else "Play the steps")

    def refresh(self):
        steps, position = self._history.steps(), self._history.position()
        current = next((i for i, s in enumerate(steps) if (s.kind, s.index) == self._selected), None)
        if current is None:
            self._selected = None
        moved = position != self.strip.position or len(steps) != len(self.strip.steps)
        self.strip.set_state(steps, position, current)
        free = bool(steps) and not self._tool_open()
        self.strip.setEnabled(free)
        for name, button in self.buttons.items():
            button.setEnabled(free and (name == "play" or (position > 0 if name in ("start", "back")
                                                           else position < len(steps))))
        if not steps:
            text = "No steps yet"
        elif self._history.rolled_back():
            text = f"Step {position} of {len(steps)}"
        elif current is not None:
            text = steps[current].name
        else:
            text = f"{len(steps)} steps" if len(steps) > 1 else "1 step"
        self.info.ensurePolished()
        self.info.setText(self.info.fontMetrics().elidedText(text, Qt.ElideRight, _INFO_WIDTH))
        if moved:
            self._area.ensureVisible(int(self.strip.marker_x()), 0, _CELL + _GAP, 0)

    # -- actions ------------------------------------------------------------------------

    def _step_to(self, position):
        self._history.pause()
        self._history.go(position)

    def _toggle_play(self):
        if self._history.playing:
            self._history.pause()
        else:
            self._history.play()

    def _select(self, i):
        steps = self._history.steps()
        if not 0 <= i < len(steps):
            return
        self._selected = (steps[i].kind, steps[i].index)
        self.refresh()
        x = self.strip.cell(i).center().toPoint()
        # A finger has no hover: a tap says what the step is.
        QToolTip.showText(self.strip.mapToGlobal(x), f"{steps[i].name}: {steps[i].tip}", self.strip)

    def _open(self, i):
        """A double tap: change the step, as in the Browser."""
        steps = self._history.steps()
        if not 0 <= i < len(steps) or self._tool_open():
            return
        step = steps[i]
        self._selected = (step.kind, step.index)
        self._history.pause()
        node = self._plugin.graph_node(step.index)
        if node is not None:
            self._plugin.focus_node(node)
        elif step.kind == "sketch":
            self._plugin.sketcher.edit_sketch(step.index)
        else:
            self._plugin.edit_feature(step.index)
        self.refresh()

    def menu_actions(self, i):
        """[(text, slot)] for step `i`'s menu."""
        steps = self._history.steps()
        if not 0 <= i < len(steps) or self._tool_open():
            return []
        step, plugin = steps[i], self._plugin
        actions = [("Move Marker Here", lambda: self._step_to(i + 1))]
        if plugin.graph_feature(step.index):
            if plugin.graph_node(step.index) is not None:
                actions.append(("Show Node", lambda: self._open(i)))
            return actions              # changed only with nodes
        actions.append(("Edit Sketch" if step.kind == "sketch" else "Edit", lambda: self._open(i)))
        if step.kind == "feature":
            is_plane = step.icon == _KIND_ICONS["plane"]
            words = ("Show", "Hide") if is_plane else ("Unsuppress", "Suppress")
            actions.append((words[0] if step.hidden else words[1],
                            lambda: plugin.sketcher.set_suppressed(step.index, not step.hidden)))
            actions.append(("Delete", lambda: plugin.sketcher.delete_feature(step.index)))
        return actions

    def _menu(self, i, where):
        actions = self.menu_actions(i)
        if not actions:
            return
        self._select(i)
        QToolTip.hideText()
        menu = QMenu(self)
        menu.setAttribute(Qt.WA_DeleteOnClose)
        menu.setStyleSheet(MENU_STYLE + "QMenu::item { padding: 9px 22px; }")     # rows a finger can tap
        for text, slot in actions:
            menu.addAction(text).triggered.connect(lambda _checked=False, run=slot: run())
        menu.popup(where)
