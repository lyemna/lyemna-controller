# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""A node graph canvas: every node as a card, its input pins on the
left and outputs on the right, each signal a wire from the pin that
writes it to the pins that read it, coloured by pin type. Shared by the
node editors: the HAL section's (hal_node_canvas.HalNodeCanvas) and
others to come; a graph fills the hooks under "what a graph sets"
(types' colours, icons, families, the Add and wire-drop menus' nodes,
values) and handles the requests (connectRequested, actionRequested,
add...Requested), giving the new graph back (set_graph).

The model is node_graph.Graph (nodes, pins, signals). How it looks and
works (touch-first, wires, cards, groups, containers, instances, split
cards, Monitors, the map) is told in hal_node_canvas.py's notes, the
first user of this canvas.
"""

import functools
import math
import sys
import time
from collections import deque

from PySide6.QtCore import QEvent, QLineF, QPoint, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QIcon,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRegion,
    QShortcut,
)
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QPushButton,
    QSizePolicy,
    QWidget,
    QWidgetAction,
)

from .. import node_graph
from ..theme import (
    ACCENT,
    APP_BG,
    BORDER,
    BUTTON_HOVER,
    BUTTON_STYLE,
    GRID_MAJOR_COLOR,
    GRID_MINOR_COLOR,
    HAL_GRID_MAJOR_OPACITY,
    HAL_INSTANCE_HEADER_COLOR,
    HAL_INSTANCE_HEADER_OPACITY,
    HAL_CONTAINER_COLOR,
    HAL_CONTAINER_HEADER_OPACITY,
    HAL_BIT_OFF_COLOR,
    HAL_BIT_ON_COLOR,
    HAL_FLOW_COLOR,
    HAL_LAMP_COLORS,
    HAL_MONITOR_COLOR,
    HAL_VALUE_BG,
    HAL_VALUE_CHANGED_BG,
    HAL_VALUE_CHANGED_TEXT,
    HAL_VALUE_TEXT,
    HAL_SELECTED_PIN_OPACITY,
    HAL_SELECTED_COLOR,
    HAL_SELECTED_GLOW_OPACITY,
    HAL_SPLIT_HEADER_COLOR,
    HAL_SPLIT_HEADER_OPACITY,
    HAL_GRID_MINOR_OPACITY,
    HAL_GROUP_COLORS,
    HAL_GROUP_OPACITY,
    HAL_GROUP_TITLE_OPACITY,
    HAL_NOTE_COLOR,
    HAL_NOTE_OPACITY,
    HAL_UNKNOWN_TYPE_COLOR,
    MENU_STYLE,
    PANEL_BG,
    STATUS_HIGH,
    STATUS_MID,
    TEXT_COLOR,
    TEXT_MUTED,
    TEXT_STRONG,
    TOGGLE_STYLE,
)
from .icons import icon, tinted_icon

# Windows 11 (DWM): a popup can get rounded corners and a 1 px frame in
# the system's colours (white in light mode) drawn round it, outside the
# menu's own style; asked off for the canvas menus.
_DWMWA_WINDOW_CORNER_PREFERENCE = 33
_DWMWCP_DONOTROUND = 1
_DWMWA_BORDER_COLOR = 34
_DWMWA_COLOR_NONE = 0xFFFFFFFE


def _plain_frame(menu):
    """No system corner rounding or frame round `menu` (Windows 11 only;
    elsewhere, or on an older Windows that refuses it, nothing)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes  # noqa: PLC0415 - Windows only

        hwnd = ctypes.c_void_p(int(menu.winId()))
        set_attribute = ctypes.windll.dwmapi.DwmSetWindowAttribute
        for attribute, value in ((_DWMWA_WINDOW_CORNER_PREFERENCE, _DWMWCP_DONOTROUND),
                                 (_DWMWA_BORDER_COLOR, _DWMWA_COLOR_NONE)):
            data = ctypes.c_uint(value)
            set_attribute(hwnd, ctypes.c_uint(attribute), ctypes.byref(data), ctypes.sizeof(data))
    except (OSError, AttributeError, ValueError):
        pass


def style_menu(menu):
    """A canvas menu and its submenus (Add Math, Add Component...) all in
    the theme's menu style, with no system shadow or frame: a submenu
    looks like the menu it opens from."""
    menu.setStyleSheet(MENU_STYLE)
    menu.setWindowFlag(Qt.NoDropShadowWindowHint, True)
    menu.aboutToShow.connect(functools.partial(_plain_frame, menu))
    for action in menu.actions():
        if action.menu() is not None:
            style_menu(action.menu())
    return menu
from .message_dialog import ask_confirm, ask_text

_TITLE_H = 28.0
_ROW_H = 22.0
_PAD = 10.0
_DOT_R = 5.0
_MIN_W = 170.0
_GRAB_PX = 16.0         # how close a finger must be to a pin, px
_WIRE_GRAB_PX = 10.0     # a finger's reach to a wire (touch-first)
_LONG_PRESS_MS = 600
_MOVE_PX = 8.0          # px a finger moves before a press becomes a drag
_ZOOM_MIN, _ZOOM_MAX = 0.15, 3.0
_LABEL_ZOOM = 0.7       # signal names on wires from this zoom up
# Live values (the page's fast reads, ~10 a second): a wire whose value
# changed animates for _FLOW_S, its dashes moving _FLOW_SPEED pattern
# units a second, redrawn every _FLOW_MS while any wire moves. Only the
# live layer is redrawn then (see paintEvent): the graph under it is a
# cached picture, because a full repaint is 40-75 ms on the Pi.
_FLOW_S = 1.2
_FLOW_MS = 50
_FLOW_SPEED = 14.0
_FLOW_DASH = (2.5, 3.0)
# Monitor nodes (layout "monitors"): a card on a signal with its value
# large and a trace of the last _HISTORY reads.
_MONITOR_W, _MONITOR_H = 210.0, 112.0
# A Monitor shown as a Lamp: a card with one big light.
_LAMP_W, _LAMP_H = 140.0, 150.0
_LAMP_R = 38.0
# A pin's live value, in a small box right after its name (an output's
# just before it, inside the card): cards get this much wider while there
# are live values, and the boxes show from _VALUE_ZOOM up (smaller, they
# can't be read and would only cost time).
_VALUE_W = 80.0
_VALUE_ZOOM = 0.45
_HISTORY = 150
_GROUP_TITLE_H = 30.0
_GROUP_PAD = 24.0       # room round the nodes of a new or fitted group
_RESIZE_PX = 18.0
_SEARCH_RESULTS = 14
_STUB = 18.0            # a wire's level run out of a pin, scene px
_BEND = 10.0            # radius of a wire's bends
_REROUTE_R = 5.5        # a rerouter's dot
_REROUTE_GRAB_PX = 14.0
_GRID = 24.0            # snap step, scene px
_GRID_MAJOR = 5         # a major line every _GRID_MAJOR steps
_ICON = 16.0            # a card's family icon, scene px
_MENU_W = 22.0          # the ≡ (Pins…) button in a card's title
_MARK_MAX_W = 130.0     # an input's mark (set_pin_marks), elided past this
_TEXT_PIN_W = 46.0      # the room of an output's name beside a card's text (node_text)
_INFO_W = 300.0         # the selection's details box, px
_MAP_W, _MAP_H = 220.0, 140.0   # the map, px


def _container_title(text):
    """A container's name: one line, at most 80 characters."""
    text = " ".join(str(text).split())[:80]
    if not text:
        raise ValueError("Give the container a name.")
    return text


def _draw_glyph(p, key, s, color):
    """A small line drawing for a node family in an `s` px square."""
    pen = QPen(color, s / 10)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    u = s / 16
    if key == "ethercat":                       # three linked stations
        a, b, c = QPointF(3 * u, 4 * u), QPointF(13 * u, 4 * u), QPointF(8 * u, 13 * u)
        p.drawLine(a, b)
        p.drawLine(b, c)
        p.drawLine(c, a)
        p.setBrush(color)
        for q in (a, b, c):
            p.drawEllipse(q, 2.2 * u, 2.2 * u)
    elif key == "drives":                       # a motor: circle with a shaft
        p.drawEllipse(QPointF(7 * u, 8 * u), 5 * u, 5 * u)
        p.drawLine(QPointF(12 * u, 8 * u), QPointF(15 * u, 8 * u))
        p.drawLine(QPointF(5 * u, 10 * u), QPointF(7 * u, 5.5 * u))
        p.drawLine(QPointF(7 * u, 5.5 * u), QPointF(9 * u, 10 * u))
    elif key == "motion":                       # axes
        p.drawLine(QPointF(3 * u, 13 * u), QPointF(14 * u, 13 * u))
        p.drawLine(QPointF(3 * u, 13 * u), QPointF(3 * u, 2 * u))
        p.drawLine(QPointF(3 * u, 13 * u), QPointF(10 * u, 6 * u))
    elif key == "halui":                        # a push button
        p.drawRoundedRect(QRectF(2 * u, 4 * u, 12 * u, 8 * u), 2 * u, 2 * u)
        p.setBrush(color)
        p.drawEllipse(QPointF(8 * u, 8 * u), 2 * u, 2 * u)
    elif key == "pendant":                      # a hand wheel
        p.drawEllipse(QPointF(8 * u, 8 * u), 6 * u, 6 * u)
        p.drawEllipse(QPointF(8 * u, 8 * u), 2 * u, 2 * u)
    elif key == "ui":                           # a screen
        p.drawRoundedRect(QRectF(2 * u, 3 * u, 12 * u, 8 * u), 1.5 * u, 1.5 * u)
        p.drawLine(QPointF(5 * u, 14 * u), QPointF(11 * u, 14 * u))
    elif key == "timing":                       # a clock
        p.drawEllipse(QPointF(8 * u, 8 * u), 6 * u, 6 * u)
        p.drawLine(QPointF(8 * u, 8 * u), QPointF(8 * u, 4.5 * u))
        p.drawLine(QPointF(8 * u, 8 * u), QPointF(11 * u, 9.5 * u))
    elif key == "math":                         # a sum
        p.drawPolyline([QPointF(12 * u, 3 * u), QPointF(4 * u, 3 * u), QPointF(9 * u, 8 * u),
                        QPointF(4 * u, 13 * u), QPointF(12 * u, 13 * u)])
    elif key in ("input", "output"):            # an arrow in or out of a bar
        x0, x1 = (2 * u, 11 * u) if key == "input" else (5 * u, 14 * u)
        p.drawLine(QPointF(x0, 8 * u), QPointF(x1, 8 * u))
        p.drawLine(QPointF(x1 - 3 * u, 5 * u), QPointF(x1, 8 * u))
        p.drawLine(QPointF(x1 - 3 * u, 11 * u), QPointF(x1, 8 * u))
        bar = 14 * u if key == "input" else 2 * u
        p.drawLine(QPointF(bar, 3 * u), QPointF(bar, 13 * u))
    elif key == "sliders":                      # three sliders, each at its own value
        for y, x in ((3.5, 10.5), (8, 5), (12.5, 9)):
            p.drawLine(QPointF(2 * u, y * u), QPointF((x - 1.9) * u, y * u))
            p.drawLine(QPointF((x + 1.9) * u, y * u), QPointF(14 * u, y * u))
            p.drawEllipse(QPointF(x * u, y * u), 1.9 * u, 1.9 * u)
    else:                                       # logic: an AND gate
        path = QPainterPath(QPointF(3 * u, 3 * u))
        path.lineTo(8 * u, 3 * u)
        path.arcTo(QRectF(3 * u, 3 * u, 10 * u, 10 * u), 90, -180)
        path.lineTo(3 * u, 13 * u)
        path.closeSubpath()
        p.drawPath(path)


def _segment_distance(px, py, ax, ay, bx, by):
    """Distance from point p to the segment a-b."""
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 <= 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


_ICON_CACHE = {}


def menu_icon(key):
    """A menu entry's icon: node_icon `key` (an app icon name, "glyph:" or
    "file:") in the menu's text colour."""
    return QIcon(node_icon(key, TEXT_COLOR))


def node_icon(key, color, size=32):
    """The pixmap (2x) for node_icon_key `key` in `color`; a "file:<path>"
    key is an SVG drawn in its own colours (a graph's own icons, as the
    CAD Kernel's tree shows them)."""
    cache_key = (key, color, size)
    if cache_key not in _ICON_CACHE:
        if key.startswith("file:"):
            pix = QIcon(key[5:]).pixmap(size, size)
        elif key.startswith("glyph:"):
            pix = QPixmap(size, size)
            pix.fill(Qt.transparent)
            p = QPainter(pix)
            p.setRenderHint(QPainter.Antialiasing)
            _draw_glyph(p, key[6:], size, QColor(color))
            p.end()
        else:
            pix = tinted_icon(key, color, size).pixmap(size, size)
        _ICON_CACHE[cache_key] = pix
    return _ICON_CACHE[cache_key]


class NodeCanvas(QWidget):
    selectionChanged = Signal(str, str)              # kind ("node", "pin", "signal", ""), name
    connectRequested = Signal(str, str)              # pin, pin
    joinRequested = Signal(str, str)                 # pin, signal (a wire dropped on a rerouter)
    actionRequested = Signal(str, str)               # action, name (see _menu_for)
    addComponentRequested = Signal(str, float, float)       # comp, scene x, y
    addSignalNodeRequested = Signal(str, str, float, float)  # "input"/"output", type, x, y
    commanderRequested = Signal(float, float)        # the Nodes Commander, adding at x, y
    pinsDropped = Signal(list, float, float)         # pins dragged from the HAL tree, scene x, y
    valueEdited = Signal(str, str)                   # pin, value (checked), from the pin's editor
    nodeDropped = Signal(str, str, float, float)     # kind, comp / type, scene x, y (from the library)
    # A wire dropped on empty graph, then a node picked in its menu: pin,
    # kind ("comp" / "input" / "output"), comp / type, scene x, y.
    addWiredRequested = Signal(str, str, str, float, float)
    # A Monitor on a pin's value: pin, the Monitor's index (-1: a new one
    # at scene x, y). The page finds the signal (a new one for an unwired
    # output) and calls attach_monitor / add_monitor.
    monitorRequested = Signal(str, int, float, float)
    removeNodesRequested = Signal(list)              # the selected nodes (Delete on several)
    # pin: a wire from it dropped on a container's Inputs / Outputs panel
    # (the page puts an unwired pin on a signal, then add_container_port).
    portRequested = Signal(str)
    layoutChanged = Signal()

    # -- what a graph sets (HalNodeCanvas: HAL's) --------------------------

    # Pin types' colours (type -> "#rrggbb"); others UNKNOWN_TYPE_COLOR.
    TYPE_COLORS = {}
    UNKNOWN_TYPE_COLOR = HAL_UNKNOWN_TYPE_COLOR
    # Monitor and Lamp cards (live values on wires).
    MONITORS = False

    def type_color(self, kind):
        return QColor(self.TYPE_COLORS.get(kind, self.UNKNOWN_TYPE_COLOR))

    def draw_marker(self, painter, kind, centre, r, filled, back, pen):
        """A pin's dot: filled in its type's colour when wired, else hollow
        (`back` inside)."""
        painter.setPen(pen)
        painter.setBrush(self.type_color(kind) if filled else QColor(back))
        painter.drawEllipse(centre, r, r)

    def draw_multi_marker(self, painter, kind, centre, r, filled, back, pen, side):
        """The dot of a pin that takes several wires: a tall slot (a
        capsule along the card's edge) instead of a round dot, so a pin
        many wires go into reads apart from a one-wire pin. `side` (-1:
        left of the card, 1: right) is kept for graphs that draw it
        differently."""
        painter.setPen(pen)
        painter.setBrush(self.type_color(kind) if filled else QColor(back))
        painter.drawRoundedRect(QRectF(centre.x() - r, centre.y() - r * 1.8, r * 2, r * 3.6), r, r)

    # A status dot at the left of each card's title (HAL: filled for a node
    # LinuxCNC runs itself); off for a graph with nothing to show there.
    STATUS_DOT = True
    # The signal's name written along each wire (HAL: the net's name).
    WIRE_LABELS = True
    # View ▾ › Map and Details at start (the map bottom right, the selected
    # node's details bottom left): a graph that keeps them hidden until
    # asked sets these False (the Design nodes, under their 3D view).
    MAP_SHOWN = True
    DETAILS_SHOWN = True
    # A double tap on a card's title asks to rename the node
    # (actionRequested "rename_node"); off: it does what the card does.
    RENAME_NODES = False

    def header_button(self, node):
        """The button at the right of a card's title: "menu" (the ≡ Pins…
        list), an icon key (node_icon) for a graph's own button (a tap:
        actionRequested "header_button"), "more" (a ⋮, the same signal), or
        None for no button."""
        return "menu" if node.kind == "comp" else None

    def node_color(self, node):
        """The colour of a card's title line, icon and its pins' dots:
        its main type's."""
        return self.type_color(self._node_type(node))

    def wire_color(self, signal):
        """A wire's colour: its type's."""
        return self.type_color(signal.type)

    def pin_color(self, pin):
        """A pin's dot: its type's colour."""
        return self.type_color(pin.type)

    def node_tag(self, node):
        """The small text at the right of a card's title."""
        return {"input": "Input", "output": "Output"}.get(node.kind, node.comp or "")

    def node_text(self, node):
        """(text, pin) written on a card's first row in place of an input
        (a design's User Data: "Width = 120"), None for most cards. A
        double tap on it edits that pin's value in place."""
        return None

    def _node_menu_entries(self, menu, node):
        """More entries at the top of a card's right-click menu. None here."""

    def node_icon_key(self, node):
        """The icon a node's title shows (node_icon): its family's glyph."""
        if node.kind in ("input", "output"):
            return "glyph:" + node.kind
        return "glyph:" + self.node_family(node)[0]

    def node_family(self, node):
        """(key, title): the group Arrange in groups puts `node` in."""
        return node_graph.default_family(node)

    def node_description(self, node):
        """What the details box says `node` is."""
        if node.kind in ("input", "output"):
            return node.kind.title()
        return node.comp or "Node"

    def check_value(self, kind, text):
        """`text` as a value for a pin of type `kind`: the text to set, or
        ValueError with the reason."""
        text = str(text).strip()
        if not text or len(text) > 100:
            raise ValueError("Type a value.")
        return text

    def empty_layout(self):
        """A layout with nothing in it (every key the canvas uses)."""
        return {"positions": {}, "outputs": [], "notes": [], "groups": [], "reroutes": {}, "pin_order": {},
                "split": [], "auto_split": False, "instances": {}, "auto_instances": False, "hidden_pins": {},
                "containers": [], "monitors": [], "whole": []}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_AcceptTouchEvents, True)
        self.setAcceptDrops(True)       # pins dragged from the HAL tree
        self.grabGesture(Qt.PinchGesture)
        self._graph = node_graph.Graph()
        self._layout = self.empty_layout()
        self._geometry = {}          # card -> (QRectF, {short: QPointF}); see node_graph.cards
        self._zoom, self._pan = 1.0, QPointF(40, 40)
        self._selected = ("", "")
        self._value_editor = None        # a pin's value field (edit_value)
        self._inside = None              # the container shown inside (its index), or None
        self._panel_bounds = None        # where its port panels go (fixed when entered)
        self._box_of = {}                # node: container index (from the layout)
        self._ports = {}                 # container / port panel card: {key: port}
        self._values = {}                # signal: value text, shown on Output nodes
        self._value_source = ""          # "live" (running HAL), "sim" (hal_graph.simulate) or "run"
        # hal_graph.hal_command(graph, action, name) for the menus' tooltips
        # (the page's HAL commands switch), or None.
        self._command_hint = None
        self._overlay = None             # the selection's floating panel (add_overlay)
        # Live layer: the latest read values, each signal's number and when
        # it last changed, the monitored signals' traces, the wires as last
        # painted, and the cached picture of everything else.
        self._live = {}
        self._numbers = {}
        self._changed_at = {}
        self._history = {}
        self._route_cache = []
        self._static = None
        self._name_widths = {}           # pin: its name's width (the value box goes beside it)
        self._value_room = False         # cards are wider for the values (set_value_room)
        self._value_boxes = {}           # (text, colour, zoom): (picture, width), see _value_box
        self._flow_phase = 0.0
        self._flow_clock = time.monotonic()
        self._flow_timer = QTimer(self)
        self._flow_timer.setInterval(_FLOW_MS)
        self._flow_timer.timeout.connect(self._flow_tick)
        self._problems = set()       # nodes / signals / pins with a problem
        self._press = None           # what a press started (see mousePressEvent)
        self._wire_end = None        # scene point of the wire being drawn
        self._pending_wire = None    # (pin, from px, scene end) while its drop menu is open
        self._drop_menu = None
        self._multi = set()          # the selected cards (one or more)
        self._band = None            # the selection box being dragged (scene)
        self._grid_cache = None      # (view key, [(pen, [QLineF, ...]), ...])
        self._instances = {}         # {node: count} of the nodes on the graph
        self._self_wired = set()     # nodes wired to themselves: split by themselves
        self._pin_marks = {}         # {pin: (text, colour)}: its value comes from elsewhere (set_pin_marks)
        self._label_rects = {}       # signal -> its name's rectangle on its wire (scene)
        self._font = QFont()
        self._font.setPixelSize(12)
        self._title_font = QFont(self._font)
        self._title_font.setBold(True)
        self._small_font = QFont()
        self._small_font.setPixelSize(10)
        self._metrics = QFontMetricsF(self._font)
        self._title_metrics = QFontMetricsF(self._title_font)
        self._monitor_font = QFont()
        self._monitor_font.setPixelSize(22)
        self._monitor_font.setBold(True)
        self._group_font = QFont()
        self._group_font.setPixelSize(15)
        self._group_font.setBold(True)
        self._long_press = QTimer(self)
        self._long_press.setSingleShot(True)
        self._long_press.setInterval(_LONG_PRESS_MS)
        self._long_press.timeout.connect(self._on_long_press)

        # Top right: Arrange and the View menu (the toggles, as the machine
        # page's 3D view keeps its own in a View menu, so one short row
        # fits even a narrow canvas). Top left: − + Fit (as the Design 3D
        # view's navigation bar, on the left).
        self._bar = QWidget(self)
        bar = QHBoxLayout(self._bar)
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(4)
        arrange = QPushButton("Arrange")
        arrange.setFixedSize(84, 36)
        arrange.setStyleSheet(BUTTON_STYLE)
        arrange.clicked.connect(self.auto_arrange)
        bar.addWidget(arrange)
        self._view_btn = QPushButton("View ▾")
        self._view_btn.setFixedSize(80, 36)
        self._view_btn.setStyleSheet(TOGGLE_STYLE)
        self._view_btn.setToolTip("Select, Snap, Grid, Map, Details, Split, Instances, Groups")
        self._view_btn.clicked.connect(self._show_view_menu)
        bar.addWidget(self._view_btn)
        self._view_menu = QMenu(self)
        style_menu(self._view_menu)
        self._view_menu.setToolTipsVisible(True)

        def toggle(text, tip, checked=False):
            act = self._view_menu.addAction(text)
            act.setCheckable(True)
            act.setChecked(checked)
            act.setToolTip(tip)
            return act

        # Select (on by default): a drag on empty space draws a selection
        # box instead of panning (touch has no Shift key); the middle
        # button, the wheel, a pinch or the map still move the view.
        self._select_btn = toggle("Select", "A drag on empty space selects (off: it pans)", True)
        # Snap: drags land on the grid (off for free placement).
        self._snap_btn = toggle("Snap", "Moved nodes land on the grid", True)
        # Grid: show or hide the background grid (Snap works either way).
        self._grid_btn = toggle("Grid", "Show the background grid", True)
        self._grid_btn.toggled.connect(self.update)
        # Map: the whole graph in small at the bottom right.
        self._map_btn = toggle("Map", "The whole graph in small, bottom right", self.MAP_SHOWN)
        self._map_btn.toggled.connect(self.update)
        # Details: the selected node's name, type, family and pins, in a box
        # at the bottom left.
        self._details_btn = toggle("Details", "The selected node's details, bottom left", self.DETAILS_SHOWN)
        self._details_btn.toggled.connect(self.update)
        self._view_menu.addSeparator()
        # Split: Arrange splits the nodes caught in loops into an inputs
        # card and an outputs card, so no wire runs backwards (saved with
        # the layout as auto_split); off joins them all again.
        self._split_btn = toggle("Split", "Arrange splits looped nodes into inputs and outputs cards")
        self._split_btn.triggered.connect(self.set_auto_split)
        # Instances: Groups gives a node wired to other groups an instance
        # in each (saved as auto_instances); off removes every instance.
        self._inst_btn = toggle("Instances", "Groups gives a node wired to other groups a copy in each")
        self._inst_btn.triggered.connect(self.set_auto_instances)
        # Groups: checked while there are groups; the entry reads Groups
        # when there are none, Ungroup when there are (see toggle_groups).
        self._groups_btn = toggle("Groups", "Arrange the nodes in groups by family, or remove the groups")
        self._groups_btn.triggered.connect(self._on_groups_entry)
        self._bar.adjustSize()
        self._nav = QWidget(self)
        nav = QHBoxLayout(self._nav)
        nav.setContentsMargins(0, 0, 0, 0)
        nav.setSpacing(4)
        for text, slot, width, tip in (("−", lambda: self.zoom_by(1 / 1.25), 40, "Zoom out"),
                                       ("+", lambda: self.zoom_by(1.25), 40, "Zoom in"),
                                       ("Fit", self.fit, 56, "The whole graph in view")):
            button = QPushButton(text)
            button.setFixedSize(width, 36)
            button.setStyleSheet(BUTTON_STYLE)
            button.setToolTip(tip)
            button.clicked.connect(slot)
            nav.addWidget(button)
        # Pan: a drag on empty space moves the view instead of drawing a
        # selection box (View ▾ › Select off), at hand for touch, where
        # there is no middle button. A drag on a node still moves the node.
        self._pan_btn = QPushButton()
        self._pan_btn.setCheckable(True)
        self._pan_btn.setChecked(not self._select_btn.isChecked())
        self._pan_btn.setFixedSize(40, 36)
        self._pan_btn.setStyleSheet(TOGGLE_STYLE + " QPushButton { padding: 0px; }")
        self._pan_btn.setToolTip("Pan: a drag on empty space moves the view (off: it selects)")
        self._pan_btn.setAccessibleName("Pan")
        pan_icon = icon("pan.svg")
        if pan_icon is not None:
            self._pan_btn.setIcon(pan_icon)
            self._pan_btn.setIconSize(QSize(20, 20))
        else:
            self._pan_btn.setText("Pan")
        self._pan_btn.toggled.connect(self._on_pan_toggled)
        self._select_btn.toggled.connect(self._on_select_toggled)
        nav.addWidget(self._pan_btn)
        self._nav.adjustSize()
        self._nav.move(8, 8)
        QShortcut(QKeySequence("Ctrl+/"), self, activated=lambda: self.new_note(self._view_centre()))
        QShortcut(QKeySequence.Delete, self, activated=self._delete_selected)
        QShortcut(QKeySequence("Ctrl+G"), self, activated=self.group_selection)
        QShortcut(QKeySequence("Ctrl+A"), self, activated=self.select_all)

    # -- data ---------------------------------------------------------------

    def set_values(self, values, source):
        """Signal values for the Output cards: {signal: text}, from
        the running HAL (`source` "live"), worked out ("sim"), or from the
        page's Run (hal_graph.HalSimulator, "run": as live values, so wires
        move and Monitor nodes draw, set_live_values each period)."""
        self._values, self._value_source = dict(values), source
        if source in ("live", "run"):
            self._feed(values)
        elif self._live:
            # Live values off (or no running HAL): back to the files' view.
            self._live, self._numbers, self._changed_at = {}, {}, {}
        self.update()

    def set_pin_marks(self, marks):
        """{pin: (text, "#rrggbb")}: inputs whose value comes from a named
        value (a design's User Data): "width = Width" in its colour, in
        place of the input's own value (a double tap on it: actionRequested
        "pin_mark")."""
        # A text alone (a CAD Kernel plugin older than 0.63.0): the accent colour.
        marks = {str(k): (v, ACCENT) if isinstance(v, str) else (str(v[0]), str(v[1]))
                 for k, v in dict(marks).items()}
        if marks != self._pin_marks:
            self._pin_marks = marks
            self._measure()             # the text widens its card
            self.update()

    def set_command_hint(self, hint):
        """`hint(action, name)` -> the halcmd line(s) an action stands for,
        shown as its tooltip in the menus; None: no tooltips."""
        self._command_hint = hint

    def _hint(self, action, what, name):
        """Give menu entry `action` the halcmd line(s) of `what` on `name`."""
        if self._command_hint is None:
            return action
        text = self._command_hint(what, name)
        if text:
            action.setToolTip("halcmd:\n" + text)
        return action

    def set_value_room(self, on):
        """Cards with room for the live values beside the pin names, set
        before the graph shows when a running HAL can give values: a card
        that grew once the values came would cover its neighbours."""
        if bool(on) != self._value_room:
            self._value_room = bool(on)
            self._measure()
            self.update()

    def set_live_values(self, values):
        """The running HAL's signal values, read often (the page's fast
        timer): wires that changed animate, values and Monitor nodes
        follow. Only the live layer is redrawn, not the graph."""
        # While wires move, the animation's next frame (every _FLOW_MS)
        # shows the new values too: one repaint, not two.
        changed = self._feed(values)
        if changed and not self._flow_timer.isActive():
            self._update_live(changed)

    def update(self, *args):
        # Anything that asks for a repaint changed the graph's picture
        # (an edit, a move, a zoom): it is painted again, once. The live
        # layer's own repaints call QWidget.update and keep the picture.
        self._static = None
        # Buttons' toggled(bool) is connected here too: the flag is no area.
        super().update(*[a for a in args if not isinstance(a, bool)])

    @staticmethod
    def _number(text):
        if text is None:
            return None
        word = str(text).strip().upper()
        if word in ("TRUE", "FALSE"):
            return 1.0 if word == "TRUE" else 0.0
        try:
            return float(word)
        except ValueError:
            return None

    def _feed(self, values):
        """Take new live values; the signals whose drawing changed."""
        now = time.monotonic()
        shown = set()
        monitored = {m["signal"] for m in self._layout.get("monitors", ())}
        for sig, text in values.items():
            if sig not in self._graph.signals:
                continue
            number = self._number(text)
            old = self._numbers.get(sig)
            if number is not None and old is not None and abs(number - old) > 1e-9 * max(1.0, abs(old)):
                self._changed_at[sig] = now
                shown.add(sig)
            if number is not None:
                self._numbers[sig] = number
            if self._live.get(sig) != text:
                self._live[sig] = text
                shown.add(sig)
            if sig in monitored and number is not None:
                # The trace takes every read (it is a time line), but is only
                # redrawn when the value moves: a still value repaints nothing.
                self._history.setdefault(sig, deque(maxlen=_HISTORY)).append(number)
        if any(now - at < _FLOW_S for at in self._changed_at.values()) and not self._flow_timer.isActive():
            self._flow_clock = now
            self._flow_timer.start()
        return shown

    def _flow_tick(self):
        now = time.monotonic()
        self._flow_phase = (self._flow_phase + (now - self._flow_clock) * _FLOW_SPEED) % 1000.0
        self._flow_clock = now
        moving = {sig for sig, at in self._changed_at.items() if now - at < _FLOW_S + _FLOW_MS / 1000}
        if not any(now - at < _FLOW_S for at in self._changed_at.values()):
            self._flow_timer.stop()
        self._update_live(moving)

    def _update_live(self, sigs):
        """Repaint only round these signals' wires, values and Monitor
        nodes (the rest of the picture is unchanged), keeping the graph's
        cached picture."""
        area = QRectF()
        for sig, _reader, path in self._route_cache:
            if sig in sigs:
                area = area.united(path.boundingRect().adjusted(-6, -6, 6, 6))
        for sig in sigs:
            # The rows of the pins that show its value (not their whole cards).
            signal = self._graph.signals.get(sig)
            for pin in signal.pins if signal is not None else ():
                for point, rect in self._copies(pin):
                    if rect is not None:
                        area = area.united(QRectF(rect.x(), point.y() - _ROW_H / 2, rect.width(), _ROW_H))
        for monitor in self._layout.get("monitors", []) if self._inside is None else ():
            if monitor["signal"] in sigs:
                rect = self._monitor_rect(monitor)
                area = area.united(rect.adjusted(-8, -8, 8, 8))
                source = self._source(monitor["signal"]) if monitor["signal"] in self._graph.signals else None
                copy = self._nearest_copy(source, rect.topLeft()) if source else None
                if copy is not None:
                    area = area.united(QRectF(copy[0], rect.topLeft()).normalized().adjusted(-40, -40, 40, 40))
        if area.isEmpty():
            return
        top_left = self._to_px(area.topLeft())
        bottom_right = self._to_px(area.bottomRight())
        QWidget.update(self, QRectF(top_left, bottom_right).toAlignedRect().adjusted(-2, -2, 2, 2))

    def flowing(self):
        """The signals whose wires animate now."""
        now = time.monotonic()
        return {sig for sig, at in self._changed_at.items() if now - at < _FLOW_S}

    def set_graph(self, graph, layout=None, problems=None):
        """Show `graph`. Nodes the layout has no place for go beside the
        others (all of them laid out by flow when none has a place)."""
        old = set(self._graph.nodes)
        self._graph = graph
        if layout is not None:
            self._layout = layout
            self._inside, self._panel_bounds = None, None
        elif self._inside is not None and self._inside < len(self._containers()):
            # A node added while a container is open goes in it.
            taken = self._member_index()
            new = [n for n in graph.nodes if n not in old and n not in taken]
            self._containers()[self._inside]["nodes"] += new
        self._problems = set()
        for problem in graph.problems if problems is None else problems:
            self._problems.add(problem.target)
        self._split_btn.setChecked(bool(self._layout.get("auto_split")))
        self._inst_btn.setChecked(bool(self._layout.get("auto_instances")))
        # A node wired to itself is drawn split, its outputs card where the
        # node was and its inputs card to the right of it, so its own wires
        # run straight across (split_node puts them the other way round).
        positions = self._layout["positions"]
        self._self_wired = node_graph.self_wired(graph)
        turned = []
        for node in sorted(self._self_wired - set(self._layout.get("whole", ())), key=node_graph.natural_key):
            out_card, in_card = node + node_graph.SPLIT_OUT, node + node_graph.SPLIT_IN
            if node in positions and out_card not in positions and in_card not in positions:
                positions[out_card] = list(positions[node])
                turned.append(node)
        self._measure()
        for node in turned:
            out_card, in_card = node + node_graph.SPLIT_OUT, node + node_graph.SPLIT_IN
            if out_card in self._geometry:
                x, y = positions[out_card]
                positions[in_card] = [x + self._geometry[out_card][0].width() + 120.0, y]
        if turned:
            self._measure()
        present = [c for c in self._geometry if c not in (node_graph.PORTS_IN, node_graph.PORTS_OUT)]
        missing = [c for c in present if c not in positions]
        if missing and len(missing) == len(present):
            self.auto_arrange(emit=False)
            self.fit()
        elif missing:
            right = max((positions[c][0] + self._geometry[c][0].width() for c in present if c in positions),
                        default=0.0)
            y = 0.0
            for card in missing:
                positions[card] = [right + 80.0, y]
                y += self._geometry[card][0].height() + 24
            self._measure()
        self._multi &= set(self._geometry)
        reroutes = self._layout.setdefault("reroutes", {})
        for sig in [s for s in reroutes if s not in graph.signals]:
            del reroutes[sig]
        # A Monitor whose signal is gone (its node removed, an Undo, or a
        # signal it made that was never saved, after a restart) goes too:
        # the layout is saved at once, the HAL only at Save.
        monitors = self._layout.get("monitors", [])
        kept = [m for m in monitors if not m["signal"] or m["signal"] in graph.signals]
        if len(kept) != len(monitors):
            monitors[:] = kept
            if self._selected[0] == "monitor":
                self.select("", "")
        if self._selected[0] and not self._exists(*self._selected):
            self.select("", "")
        self.update()

    def layout(self):  # noqa: A003 - the node layout, not a Qt layout
        return self._layout

    def selected(self):
        return self._selected

    def live_value(self, signal):
        """`signal`'s live (or Run) value text, or None."""
        return self._live.get(signal)

    def place(self, name, x, y):
        """Put node `name` at scene (x, y) once it exists (set_graph)."""
        self._layout["positions"][name] = [float(x), float(y)]

    def _exists(self, kind, name):
        return (kind == "container" and name.isdigit() and int(name) < len(self._containers())) \
            or (kind == "node" and name in self._graph.nodes) or (kind == "pin" and name in self._graph.pins) \
            or (kind == "signal" and name in self._graph.signals) \
            or (kind in ("note", "group") and name.isdigit() and int(name) < len(self._layout[kind + "s"])) \
            or (kind == "reroute" and self._reroute_from(name) is not None) \
            or (kind == "monitor" and name.isdigit() and int(name) < len(self._layout.get("monitors", [])))

    def select(self, kind, name, keep_multi=False):
        """Select one thing; a node also becomes the only selected node
        unless `keep_multi`."""
        if kind == "node" and name and node_graph.container_index(name) is not None:
            kind, name = "container", str(node_graph.container_index(name))
        if kind == "container" and name:
            if not keep_multi:
                self._multi = {node_graph.container_card(int(name))}
        elif kind == "node" and name:
            # `name` is a card (from a tap) or a node (from the page): the
            # selection is the node, the multi-selection the card(s).
            card, name = name, node_graph.card_node(name)
            if not keep_multi:
                self._multi = {card} if card in self._geometry else set(self._cards_of(name))
        elif not keep_multi:
            self._multi = set()
        if (kind, name) != self._selected:
            self._selected = (kind, name)
            self.selectionChanged.emit(kind, name)
        self.update()

    def selected_nodes(self):
        return sorted({node_graph.card_node(c) for c in self._multi} & set(self._graph.nodes),
                      key=node_graph.natural_key)

    def select_all(self):
        self._multi = set(self._geometry)
        if self._multi:
            self.select("node", self.selected_nodes()[0], keep_multi=True)
        self.update()

    # -- split nodes ----------------------------------------------------------

    def _split(self):
        """The nodes drawn as an inputs card and an outputs card: those
        split by hand or by Arrange, and those wired to themselves unless
        joined again by hand (layout "whole")."""
        own = self._self_wired - set(self._layout.get("whole", ()))
        return (set(self._layout.get("split", [])) | own) & set(self._graph.nodes)

    def _cards_of(self, node, instances=True):
        return [c for c in self._geometry if node_graph.card_node(c) == node
                and (instances or node_graph.instance_number(c) is None)]

    # -- instances --------------------------------------------------------------

    def instance_count(self, node):
        return self._instances.get(node, 0)

    def add_instance(self, node, at=None, emit=True):
        """One more card of `node`, at scene point `at` (else below its
        last card). Returns the card, or None at MAX_INSTANCES."""
        if node not in self._graph.nodes or self.instance_count(node) >= node_graph.MAX_INSTANCES:
            return None
        count = self.instance_count(node) + 1
        card = node_graph.instance_card(node, count + 1)
        if at is None:
            last = self._geometry[self._cards_of(node)[-1]][0]
            at = QPointF(last.x() + 40, last.bottom() + 40)
        self._layout.setdefault("instances", {})[node] = count
        self._layout["positions"][card] = [at.x(), at.y()]
        self._measure()
        self._multi = {card}
        self.select("node", card, keep_multi=True)
        if emit:
            self.layoutChanged.emit()
        return card

    def remove_instance(self, card, emit=True):
        """Remove one instance card; the later ones move down a number. Its
        wires then go to the nearest card left (the node's own, or another
        instance): an instance is only a drawing, HAL has the node once.
        From the menu (`emit`), the node is selected after, so the wires
        that came back show."""
        number = node_graph.instance_number(card)
        node = node_graph.card_node(card)
        count = self.instance_count(node)
        if number is None or not 2 <= number <= count + 1:
            return
        positions = self._layout["positions"]
        for k in range(number, count + 1):
            nxt = positions.get(node_graph.instance_card(node, k + 1))
            if nxt is not None:
                positions[node_graph.instance_card(node, k)] = nxt
        positions.pop(node_graph.instance_card(node, count + 1), None)
        if count > 1:
            self._layout["instances"][node] = count - 1
        else:
            self._layout["instances"].pop(node, None)
        self._multi = {c for c in self._multi if node_graph.card_node(c) != node}
        self._measure()
        if emit:
            self.select("node", node)
        self.update()
        if emit:
            self.layoutChanged.emit()

    def remove_instances(self, node, emit=True):
        for _ in range(self.instance_count(node)):
            self.remove_instance(node_graph.instance_card(node, self.instance_count(node) + 1), emit=False)
        if emit:
            self.layoutChanged.emit()

    def set_auto_instances(self, on):
        """The Instances toggle: on, Groups arranges with instances (and
        runs now); off, every instance is removed."""
        self._layout["auto_instances"] = bool(on)
        self._inst_btn.setChecked(bool(on))
        if on:
            self.arrange_in_groups(ask=False)
        else:
            for node in list(self._instances):
                self.remove_instances(node, emit=False)
            self.layoutChanged.emit()

    # -- containers ---------------------------------------------------------
    # A container draws some nodes as one card whose pins are its ports
    # (node_graph.container_ports): the signals crossing its edge, and pins
    # the user made ports. Double tap it to go inside: only its nodes, with
    # its inputs on a panel at the left and its outputs at the right.

    def _containers(self):
        return self._layout.setdefault("containers", [])

    def _members(self, index):
        items = self._containers()
        if index is None or not 0 <= index < len(items):
            return set()
        return {n for n in items[index]["nodes"] if n in self._graph.nodes}

    def _member_index(self):
        """{node: container index} of the nodes in a container."""
        out = {}
        for i, item in enumerate(self._containers()):
            for node in item["nodes"]:
                if node in self._graph.nodes:
                    out.setdefault(node, i)
        return out

    def inside(self):
        return self._inside

    def container_ports(self, index):
        item = self._containers()[index]
        # Monitors and Lamps are drawn outside every container: what they
        # watch from its nodes leaves it through a port, so their wires do.
        watched = {m["signal"] for m in self._layout.get("monitors", ()) if m["signal"]}
        return node_graph.container_ports(self._graph, self._members(index), item.get("ports", ()), watched,
                                         item.get("order", ()))

    def port_key(self, pin):
        """(container index, port key) of the port pin `pin` is shown on,
        or (None, None)."""
        p = self._graph.pins.get(pin)
        index = self._member_index().get(p.node) if p is not None else None
        if index is None:
            return None, None
        inputs, outputs = self.container_ports(index)
        for port in inputs + outputs:
            if port[3] == pin or (p.signal and port[0] == f"s:{p.signal}"):
                return index, port[0]
        return index, None

    def move_container_port(self, index, key, to):
        """Port `key` of container `index` to row `to` of its panel (Move
        Up / Down / Top / Bottom); saved as the container's order."""
        items = self._containers()
        if not 0 <= index < len(items):
            return
        inputs, outputs = self.container_ports(index)
        for side in (inputs, outputs):
            keys = [port[0] for port in side]
            if key in keys and 0 <= to < len(keys):
                keys.remove(key)
                keys.insert(to, key)
                other = [port[0] for port in (outputs if side is inputs else inputs)]
                items[index]["order"] = keys + other
                self._measure()
                self.update()
                self.layoutChanged.emit()
                return

    def remove_container_port(self, index, key):
        """Port `key` ("p:<pin>") of container `index` is a port no more;
        a signal crossing the container's edge stays one."""
        items = self._containers()
        if 0 <= index < len(items) and key.startswith("p:"):
            self.set_container_ports(index, [x for x in items[index].get("ports", []) if x != key[2:]])

    def toggle_container_port(self, pin):
        """Make pin `pin` of a node in a container one of its ports, or no
        longer one (it stays a port while a signal still crosses the edge)."""
        p = self._graph.pins.get(pin)
        index = self._member_index().get(p.node) if p is not None else None
        if index is None:
            return
        ports = list(self._containers()[index].get("ports", []))
        self.set_container_ports(index, [x for x in ports if x != pin] if pin in ports else ports + [pin])

    def add_container_port(self, pin):
        """Pin `pin` of a node in a container becomes one of its ports (a
        wire from it dropped on the Inputs / Outputs panel inside). It
        shows on the panel of its direction; one already a port, or not in
        a container, is left as it is. Returns True when a port was added."""
        p = self._graph.pins.get(pin)
        index = self._member_index().get(p.node) if p is not None else None
        if index is None:
            return False
        inputs, outputs = self.container_ports(index)
        if any(port[3] == pin for port in inputs + outputs):
            return False
        self.set_container_ports(index, list(self._containers()[index].get("ports", [])) + [pin])
        return True

    def is_container_port(self, pin):
        p = self._graph.pins.get(pin)
        index = self._member_index().get(p.node) if p is not None else None
        return index is not None and pin in self._containers()[index].get("ports", [])

    def make_container(self, nodes=None, title=None, at=None, emit=True):
        """Put `nodes` (default: the selected ones) in a new container named
        `title` (asked when None), its card at `at` (scene; default where
        the nodes were). Returns its index, or None."""
        taken = self._member_index()
        nodes = [n for n in (self.selected_nodes() if nodes is None else nodes)
                 if n in self._graph.nodes and n not in taken]
        if not nodes or len(self._containers()) >= node_graph.MAX_CONTAINERS:
            return None
        if title is None:
            title = ask_text(self, "Make container", f"Name of the container ({len(nodes)} nodes)", "Container",
                             validator=_container_title)
            if title is None:
                return None
        rects = [self._geometry[c][0] for n in nodes for c in self._cards_of(n)]
        if at is None:
            at = rects[0].topLeft() if rects else self._view_centre()
            for rect in rects[1:]:
                at = QPointF(min(at.x(), rect.x()), min(at.y(), rect.y()))
        index = len(self._containers())
        self._containers().append({"title": _container_title(title), "nodes": nodes, "ports": []})
        self._layout["positions"][node_graph.container_card(index)] = [at.x(), at.y()]
        self._multi = set()
        self._measure()
        self.select("container", str(index))
        if emit:
            self.layoutChanged.emit()
        return index

    def unpack_container(self, index, emit=True):
        """Remove container `index`: its nodes are drawn again (where they
        were inside it). HAL is not changed."""
        items = self._containers()
        if not 0 <= index < len(items):
            return
        del items[index]
        positions = self._layout["positions"]
        positions.pop(node_graph.container_card(index), None)
        for j in range(index + 1, len(items) + 1):
            if node_graph.container_card(j) in positions:
                positions[node_graph.container_card(j - 1)] = positions.pop(node_graph.container_card(j))
        if self._inside is not None:
            self._inside = None if self._inside == index else self._inside - (self._inside > index)
            self._panel_bounds = None
        self._multi = set()
        self._measure()
        self.select("", "")
        if emit:
            self.layoutChanged.emit()

    def rename_container(self, index):
        items = self._containers()
        if not 0 <= index < len(items):
            return
        title = ask_text(self, "Rename container", "Name of the container", items[index]["title"],
                         validator=_container_title)
        if title is not None:
            items[index]["title"] = title
            self._measure()
            self.update()
            self.layoutChanged.emit()

    def set_container_ports(self, index, pins):
        """The pins of its nodes container `index` shows as ports even when
        nothing outside is wired to them (Ports…)."""
        items = self._containers()
        if 0 <= index < len(items):
            members = self._members(index)
            items[index]["ports"] = [p for p in dict.fromkeys(pins)
                                     if p in self._graph.pins and self._graph.pins[p].node in members]
            self._measure()
            self.update()
            self.layoutChanged.emit()

    def enter_container(self, index):
        if not 0 <= index < len(self._containers()):
            return
        self._close_value_editor()
        self._inside, self._panel_bounds = index, None
        self._multi = set()
        self._measure()
        self.select("", "")
        self.fit()

    def view_state(self, state=None):
        """The view (zoom, pan, the open container) to come back to: with
        no argument, the current one; with one, shown again (after
        set_graph with the same layout: a container that is gone stays
        closed)."""
        if state is None:
            return {"zoom": self._zoom, "pan": QPointF(self._pan), "inside": self._inside}
        inside = state.get("inside")
        if inside is not None and inside != self._inside and 0 <= inside < len(self._containers()):
            self.enter_container(inside)
        self._zoom = min(_ZOOM_MAX, max(_ZOOM_MIN, float(state.get("zoom", self._zoom))))
        self._pan = QPointF(state.get("pan", self._pan))
        self.update()
        return state

    def leave_container(self):
        if self._inside is None:
            return
        index, self._inside, self._panel_bounds = self._inside, None, None
        self._multi = set()
        self._measure()
        card = node_graph.container_card(index)
        self.fit()
        if card in self._geometry:
            self.select("container", str(index))

    def _box_geometry(self, index, x, y):
        inputs, outputs = self.container_ports(index)
        title = self._containers()[index]["title"]
        lw = max((self._metrics.horizontalAdvance(p[1]) for p in inputs), default=0.0)
        rw = max((self._metrics.horizontalAdvance(p[1]) for p in outputs), default=0.0)
        tw = self._title_metrics.horizontalAdvance(title) + 130 + _ICON + _MENU_W
        width = max(_MIN_W, lw + rw + 4 * _PAD + 16, tw)
        rows = max(len(inputs), len(outputs), 1)
        rect = QRectF(x, y, width, _TITLE_H + rows * _ROW_H + _PAD)
        pins = {}
        for i, port in enumerate(inputs):
            pins[port[0]] = QPointF(x, y + _TITLE_H + (i + 0.5) * _ROW_H)
        for i, port in enumerate(outputs):
            pins[port[0]] = QPointF(x + width, y + _TITLE_H + (i + 0.5) * _ROW_H)
        self._ports[node_graph.container_card(index)] = {p[0]: p for p in inputs + outputs}
        return rect, pins

    def _add_port_panels(self, index):
        """Inside a container: its inputs on a panel left of its nodes (dots
        on the panel's right edge), its outputs on one at the right."""
        inputs, outputs = self.container_ports(index)
        if self._panel_bounds is None:
            rects = [r for r, _p in self._geometry.values()]
            bounds = rects[0] if rects else QRectF(0, 0, 400, 300)
            for rect in rects[1:]:
                bounds = bounds.united(rect)
            self._panel_bounds = bounds
        bounds = self._panel_bounds
        item = self._containers()[index]
        for card, ports, left in ((node_graph.PORTS_IN, inputs, True), (node_graph.PORTS_OUT, outputs, False)):
            width = max(170.0, max((self._metrics.horizontalAdvance(p[1]) for p in ports), default=0.0) + 4 * _PAD)
            height = _TITLE_H + max(len(ports), 1) * _ROW_H + _PAD
            moved = item.get("in_pos" if left else "out_pos")
            if moved is not None:
                x, top = moved
            else:
                x, top = (bounds.left() - 160 - width if left else bounds.right() + 160), bounds.top()
            rect = QRectF(x, top, width, height)
            pins = {p[0]: QPointF(x + width if left else x, rect.y() + _TITLE_H + (i + 0.5) * _ROW_H)
                    for i, p in enumerate(ports)}
            self._geometry[card] = (rect, pins)
            self._ports[card] = {p[0]: p for p in ports}

    def _port_pin(self, card, key):
        """The inside pin of a container's port (a wire from it connects it)."""
        port = self._ports.get(card, {}).get(key)
        return port[3] if port else None

    def _boxed(self, sig):
        """True when signal `sig` touches a container's nodes (its rerouters
        are left out then: they were placed for the nodes' own cards)."""
        signal = self._graph.signals.get(sig)
        return signal is not None and (self._inside is not None or any(
            self._graph.pins[p].node in self._box_of for p in signal.pins if p in self._graph.pins))

    def _copies(self, full):
        """[(point, rect)] of every card pin `full` is drawn on: its node's
        card (or half) and the node's instances; a pin in a container (seen
        from outside), or outside the open container, is drawn on the port
        of its signal."""
        pin = self._graph.pins.get(full)
        if pin is None:
            return []
        box = self._box_of.get(pin.node)
        if self._inside is None and box is not None:
            entry = self._geometry.get(node_graph.container_card(box))
            for key in (f"s:{pin.signal}", f"p:{full}"):
                if entry is not None and key in entry[1]:
                    return [(entry[1][key], entry[0])]
            return []
        if self._inside is not None and box != self._inside:
            for card in (node_graph.PORTS_IN, node_graph.PORTS_OUT):
                entry = self._geometry.get(card)
                if entry is not None and f"s:{pin.signal}" in entry[1]:
                    return [(entry[1][f"s:{pin.signal}"], entry[0])]
            return []
        out = []
        names = [node_graph.pin_card(pin, self._split())]
        names += [node_graph.instance_card(pin.node, k) for k in range(2, 2 + self.instance_count(pin.node))]
        for card in names:
            entry = self._geometry.get(card)
            if entry is not None and pin.short in entry[1]:
                out.append((entry[1][pin.short], entry[0]))
        return out

    def _nearest_copy(self, full, toward):
        copies = self._copies(full)
        if not copies:
            return None
        return min(copies, key=lambda c: math.dist((c[0].x(), c[0].y()), (toward.x(), toward.y())))

    def is_split(self, node):
        return node in self._split()

    def split_node(self, node, emit=True):
        """Draw `node` as two cards: inputs where the node was, outputs to
        its right."""
        if node not in self._graph.nodes or node in self._split():
            return
        # Split again by hand: no longer kept whole (self-wired nodes).
        self._layout["whole"] = [n for n in self._layout.get("whole", ()) if n != node]
        rect = self._geometry[node][0] if node in self._geometry else QRectF(0, 0, 0, 0)
        self._layout["split"] = sorted(self._split() | {node}, key=node_graph.natural_key)
        positions = self._layout["positions"]
        positions[node + node_graph.SPLIT_IN] = [rect.x(), rect.y()]
        positions[node + node_graph.SPLIT_OUT] = [rect.right() + 60.0, rect.y()]
        self._measure()
        self.update()
        if emit:
            self.layoutChanged.emit()

    def join_node(self, node, emit=True):
        """One card again, where its inputs card was."""
        if node not in self._split():
            return
        positions = self._layout["positions"]
        for card in (node + node_graph.SPLIT_IN, node + node_graph.SPLIT_OUT):
            if card in positions:
                positions[node] = list(positions[card])
                break
        self._layout["split"] = sorted(set(self._layout.get("split", [])) - {node}, key=node_graph.natural_key)
        if node in self._self_wired:
            # Joined by hand: it stays whole though it is wired to itself.
            self._layout.setdefault("whole", []).append(node)
        self._multi = {c for c in self._multi if node_graph.card_node(c) != node}
        self._measure()
        self.update()
        if emit:
            self.layoutChanged.emit()

    def set_auto_split(self, on):
        """The Split toggle: on, Arrange splits the nodes in loops (and
        arranges now); off, every split node is joined again."""
        self._layout["auto_split"] = bool(on)
        self._split_btn.setChecked(bool(on))
        if on:
            self.auto_arrange()
        else:
            # Nodes wired to themselves stay split (that is not Arrange's).
            for node in sorted(self._split() - self._self_wired):
                self.join_node(node, emit=False)
            self.layoutChanged.emit()

    # -- geometry -------------------------------------------------------------

    def _sides(self, node):
        """(inputs, outputs) of a node in the order they are drawn: the
        user's order (layout pin_order) first, pins it doesn't name after
        in their usual order."""
        hidden = set(self._layout.get("hidden_pins", {}).get(node.name, ()))
        pins = [p for p in node.pins.values()
                if p.short not in hidden or p.signal is not None or p.value is not None]
        left = [p for p in pins if p.dir != "out"]
        right = [p for p in pins if p.dir == "out"]
        order = self._layout.get("pin_order", {}).get(node.name)
        if order:
            rank = {short: i for i, short in enumerate(order)}
            left.sort(key=lambda p: rank.get(p.short, len(rank)))
            right.sort(key=lambda p: rank.get(p.short, len(rank)))
        return left, right

    def hidden_pins(self, node):
        """The node's hidden pins (short names) that are really off its card
        (unused); a wired one stays shown."""
        graph_node = self._graph.nodes.get(node)
        names = self._layout.get("hidden_pins", {}).get(node, ())
        if graph_node is None:
            return list(names)
        return [s for s in names if s not in graph_node.pins
                or (graph_node.pins[s].signal is None and graph_node.pins[s].value is None)]

    def _pin_label_at(self, scene):
        """Full name of the pin whose row (name) is under `scene`, or None."""
        card = self._node_at(scene)
        if card is None or card in self._ports or node_graph.card_node(card) not in self._graph.nodes:
            return None
        rect = self._geometry[card][0]
        row = math.floor((scene.y() - rect.y() - _TITLE_H) / _ROW_H)
        if row == 0 and scene.x() < rect.right() - _TEXT_PIN_W \
                and self.node_text(self._graph.nodes[node_graph.card_node(card)]) is not None:
            return None                 # the card's own text, not its output's name
        left, right = self._card_sides(card)
        if not left or not right:
            side = left or right
        else:
            side = left if scene.x() < rect.center().x() else right
        return side[row].name if 0 <= row < len(side) else None

    def move_pin(self, full, index):
        """Put pin `full` at `index` on its side of its node (to uncross
        wires); kept in the layout's pin_order."""
        pin = self._graph.pins.get(full)
        if pin is None or pin.node not in self._graph.nodes:
            return False
        left, right = self._sides(self._graph.nodes[pin.node])
        side = right if pin.dir == "out" else left
        shorts = [p.short for p in side]
        index = max(0, min(len(shorts) - 1, index))
        if shorts.index(pin.short) == index:
            return False
        shorts.remove(pin.short)
        shorts.insert(index, pin.short)
        other = [p.short for p in (left if side is right else right)]
        self._layout.setdefault("pin_order", {})[pin.node] = (other + shorts if side is right
                                                              else shorts + other)
        self._measure()
        self.update()
        return True

    def pin_index(self, full):
        pin = self._graph.pins[full]
        left, right = self._sides(self._graph.nodes[pin.node])
        return [p.name for p in (right if pin.dir == "out" else left)].index(full)

    def _step_pin(self, full, index):
        if self.move_pin(full, index):
            self.layoutChanged.emit()

    def _pins_by_wires(self, node):
        """A node's pin order with each side's wired pins in the vertical
        order of the pins their wires go to, so the wires between
        neighbours don't cross. A wire back to the same node (iocontrol's
        tool-change -> tool-changed) puts both pins at the top, where its
        loop runs short over the card; unwired pins keep their rows."""
        left, right = self._sides(self._graph.nodes[node])
        top = min(self._geometry[c][0].top() for c in self._cards_of(node, instances=False))

        def other_end(pin):
            ys = []
            if pin.signal is not None:
                for name in self._graph.signals[pin.signal].pins:
                    point = self._pin_point(name)
                    if name == pin.name or point is None:
                        continue
                    ys.append(top - 10000.0 if self._graph.pins[name].node == node else point.y())
            return sum(ys) / len(ys) if ys else None
        order = []
        for side in (left, right):
            ends = [(other_end(p), i, p.short) for i, p in enumerate(side)]
            slots = iter(s for _y, _i, s in sorted(e for e in ends if e[0] is not None))
            order += [s if y is None else next(slots) for y, _i, s in ends]
        return order

    def order_pins_by_wires(self, node):
        self._layout.setdefault("pin_order", {})[node] = self._pins_by_wires(node)
        self._measure()
        self.update()
        self.layoutChanged.emit()

    def order_all_pins(self, passes=3):
        """Every node's pins by wires (Arrange and Groups do it). A few
        passes, as each node's new order moves the ends its neighbours
        sort by; it stops early once nothing changes."""
        orders = self._layout.setdefault("pin_order", {})
        for _ in range(passes):
            changed = False
            for node in self._graph.nodes:
                order = self._pins_by_wires(node)
                if orders.get(node) != order:
                    orders[node] = order
                    changed = True
                    self._measure()
            if not changed:
                break

    def reset_pin_order(self, node):
        if self._layout.get("pin_order", {}).pop(node, None) is not None:
            self._measure()
            self.update()
            self.layoutChanged.emit()

    def _label(self, pin):
        mark = self._pin_marks.get(pin.name) if pin.dir != "out" else None
        if mark is not None:
            return f"{pin.short} = {self._metrics.elidedText(mark[0], Qt.ElideRight, _MARK_MAX_W)}"
        if pin.value is not None and pin.signal is None:
            return f"{pin.short} = {pin.value}"
        return pin.short

    def _card_sides(self, card):
        """(inputs, outputs) drawn on a card: a split node's halves have one."""
        left, right = self._sides(self._graph.nodes[node_graph.card_node(card)])
        if card.endswith(node_graph.SPLIT_IN):
            return left, []
        if card.endswith(node_graph.SPLIT_OUT):
            return [], right
        return left, right

    def _card_geometry(self, card, x, y):
        node = self._graph.nodes[node_graph.card_node(card)]
        left, right = self._card_sides(card)
        lw = max((self._metrics.horizontalAdvance(self._label(p)) for p in left), default=0.0)
        rw = max((self._metrics.horizontalAdvance(self._label(p)) for p in right), default=0.0)
        if self._value_room:
            # Room for the live values beside the names.
            lw += _VALUE_W if any(p.signal or p.live is not None for p in left) else 0.0
            rw += _VALUE_W if any(p.signal or p.live is not None for p in right) else 0.0
        text = self.node_text(node)
        tag_w = 70
        if text is not None:
            lw = max(lw, self._metrics.horizontalAdvance(text[0]))
            tag_w = max(tag_w, 40 + QFontMetricsF(self._small_font).horizontalAdvance(self.node_tag(node)))
        tw = self._title_metrics.horizontalAdvance(node.title) + tag_w + _ICON + _MENU_W \
            + (40 if card != node.name else 0)
        width = max(_MIN_W, lw + rw + 4 * _PAD + 16, tw)
        rows = max(len(left), len(right), 1)
        height = _TITLE_H + rows * _ROW_H + _PAD
        rect = QRectF(x, y, width, height)
        pins = {}
        for i, p in enumerate(left):
            pins[p.short] = QPointF(x, y + _TITLE_H + (i + 0.5) * _ROW_H)
        for i, p in enumerate(right):
            pins[p.short] = QPointF(x + width, y + _TITLE_H + (i + 0.5) * _ROW_H)
        return rect, pins

    def _measure(self):
        self._geometry = {}
        self._name_widths = {}
        self._instances = {n: c for n, c in self._layout.get("instances", {}).items() if n in self._graph.nodes}
        self._box_of = self._member_index()
        self._ports = {}
        if self._inside is not None and not self._members(self._inside):
            self._inside, self._panel_bounds = None, None
        for card, node, _side in node_graph.cards(self._graph, self._split(), instances=self._instances):
            # Outside, a container's nodes are its card; inside, only its nodes.
            if self._box_of.get(node) != self._inside:
                continue
            x, y = self._layout["positions"].get(card, (0.0, 0.0))
            self._geometry[card] = self._card_geometry(card, x, y)
        if self._inside is None:
            for index in range(len(self._containers())):
                if self._members(index):
                    card = node_graph.container_card(index)
                    x, y = self._layout["positions"].setdefault(card, [0.0, 0.0])
                    self._geometry[card] = self._box_geometry(index, x, y)
        else:
            self._add_port_panels(self._inside)

    def _pin_point(self, full):
        pin = self._graph.pins.get(full)
        if pin is None:
            return None
        entry = self._geometry.get(node_graph.pin_card(pin, self._split()))
        return entry[1].get(pin.short) if entry else None

    def node_sizes(self):
        """{card: (w, h)} of the cards drawn now."""
        return {n: (r.width(), r.height()) for n, (r, _p) in self._geometry.items()}

    def _all_card_sizes(self):
        """Sizes of every card a node can have, whole or split (auto_split
        tries both)."""
        sizes = {}
        for split in ((), set(self._graph.nodes)):
            for card, _node, _side in node_graph.cards(self._graph, split):
                rect, _pins = self._card_geometry(card, 0.0, 0.0)
                sizes[card] = (rect.width(), rect.height())
        return sizes

    def auto_arrange(self, emit=True):
        if self._layout.get("auto_split"):
            split = node_graph.auto_split(self._graph, self._all_card_sizes())
            self._layout["split"] = sorted(split, key=node_graph.natural_key)
            self._measure()
        positions = node_graph.auto_layout(self._graph, self.node_sizes(), split=self._split())
        self._layout["positions"].update({n: [x, y] for n, (x, y) in positions.items()})
        self._measure()
        self.order_all_pins()
        self.update()
        if emit:
            self.layoutChanged.emit()

    # -- view -----------------------------------------------------------------

    def _to_px(self, point):
        return QPointF(point.x() * self._zoom + self._pan.x(), point.y() * self._zoom + self._pan.y())

    def _to_scene(self, pos):
        return QPointF((pos.x() - self._pan.x()) / self._zoom, (pos.y() - self._pan.y()) / self._zoom)

    def _view_centre(self):
        return self._to_scene(QPointF(self.width() / 2, self.height() / 2))

    def _bounds(self):
        rects = [r for r, _p in self._geometry.values()]
        if self._inside is None:
            rects += [QRectF(i["x"], i["y"], i["w"], i["h"]) for k in ("notes", "groups") for i in self._layout[k]]
            rects += [self._monitor_rect(m) for m in self._layout.get("monitors", [])]
        if not rects:
            return QRectF(0, 0, 400, 300)
        bounds = rects[0]
        for rect in rects[1:]:
            bounds = bounds.united(rect)
        return bounds

    def fit(self):
        bounds = self._bounds().adjusted(-40, -60, 40, 40)
        if self.width() < 50 or self.height() < 50:
            return
        self._zoom = max(_ZOOM_MIN, min(1.2, self.width() / bounds.width(), self.height() / bounds.height()))
        self._pan = QPointF(self.width() / 2 - bounds.center().x() * self._zoom,
                            self.height() / 2 - bounds.center().y() * self._zoom)
        self.update()

    def center_on(self, name):
        box = self._member_index().get(node_graph.card_node(name))
        if box != self._inside and node_graph.card_node(name) in self._graph.nodes:
            # The node is in another container (or out of the open one).
            self._inside, self._panel_bounds = box, None
            self._multi = set()
            self._measure()
        geometry = self._geometry.get(name)
        if geometry is None and self._cards_of(name):
            geometry = self._geometry[self._cards_of(name)[0]]
        if geometry is None:
            return
        self._zoom = max(self._zoom, 0.8)
        centre = geometry[0].center()
        self._pan = QPointF(self.width() / 2 - centre.x() * self._zoom, self.height() / 2 - centre.y() * self._zoom)
        self.select("node", name)

    def zoom_by(self, factor, around=None):
        around = around if around is not None else QPointF(self.width() / 2, self.height() / 2)
        anchor = self._to_scene(around)
        self._zoom = min(_ZOOM_MAX, max(_ZOOM_MIN, self._zoom * factor))
        self._pan = QPointF(around.x() - anchor.x() * self._zoom, around.y() - anchor.y() * self._zoom)
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_bar()
        self.place_overlay()

    def _on_pan_toggled(self, on):
        if self._select_btn.isChecked() == on:
            self._select_btn.setChecked(not on)

    def _on_select_toggled(self, on):
        if self._pan_btn.isChecked() == on:
            self._pan_btn.setChecked(not on)

    def pan_mode(self):
        """A drag on empty space pans (the Pan button), not selects."""
        return self._pan_btn.isChecked()

    def set_pan_mode(self, on):
        self._pan_btn.setChecked(bool(on))

    def details_shown(self):
        return self._details_btn.isChecked()

    def set_details_shown(self, on):
        self._details_btn.setChecked(bool(on))

    def map_shown(self):
        return self._map_btn.isChecked()

    def set_map_shown(self, on):
        self._map_btn.setChecked(bool(on))

    def _place_bar(self):
        self._bar.move(self.width() - self._bar.width() - 8, 8)

    def add_bar_button(self, button):
        """A graph's own button in the top-right row, after View ▾ (the
        Design nodes' Quit Nodes)."""
        self._bar.layout().addWidget(button)
        self._bar.adjustSize()
        self._place_bar()

    def add_overlay(self, widget):
        """A floating panel over the graph, in the top-right corner under
        the toolbar (the HAL page's selection panel, as the Design 3D
        view's): it stays put while the graph pans and zooms."""
        self._overlay = widget
        widget.setParent(self)
        self.place_overlay()

    def place_overlay(self):
        """Its size changed (other content) or the canvas did."""
        widget = self._overlay
        if widget is None:
            return
        top = self._bar.y() + self._bar.height() + 8
        widget.setMaximumHeight(max(140, self.height() - top - 12))
        widget.adjustSize()
        widget.move(self.width() - widget.width() - 8, top)
        widget.raise_()

    def wheelEvent(self, event):
        self._close_value_editor()           # it would no longer sit on its pin
        steps = event.angleDelta().y() / 120.0
        if steps:
            self.zoom_by(1.15 ** steps, event.position())

    def event(self, event):
        if event.type() == QEvent.Gesture:
            pinch = event.gesture(Qt.PinchGesture)
            if pinch is not None:
                self._press = None
                self._wire_end = None
                self._long_press.stop()
                if pinch.scaleFactor() > 0:
                    self.zoom_by(pinch.scaleFactor(), self.mapFromGlobal(pinch.centerPoint().toPoint()).toPointF())
                event.accept()
                return True
        return super().event(event)

    # -- hit tests ----------------------------------------------------------

    def _pin_at(self, pos):
        best, best_d = None, _GRAB_PX
        for name, (rect, pins) in self._geometry.items():
            if not self._to_px(rect.topLeft()).x() - _GRAB_PX <= pos.x() <= \
                    self._to_px(rect.bottomRight()).x() + _GRAB_PX:
                continue
            for short, point in pins.items():
                d = math.dist((pos.x(), pos.y()), (self._to_px(point).x(), self._to_px(point).y()))
                if d < best_d:
                    full = self._port_pin(name, short) if name in self._ports \
                        else self._graph.nodes[node_graph.card_node(name)].pins[short].name
                    if full is not None:
                        best, best_d = full, d
        return best

    def _port_dot_at(self, pos):
        """True when `pos` is on a container port's dot: the Inputs /
        Outputs panel inside it, or its card outside."""
        for name, (rect, pins) in self._geometry.items():
            if name not in self._ports:
                continue
            for point in pins.values():
                px = self._to_px(point)
                if math.dist((pos.x(), pos.y()), (px.x(), px.y())) < _GRAB_PX:
                    return True
        return False

    def _port_menu(self, menu, pin):
        """A container port's menu: Disconnect its pin, remove the port,
        or move it on its panel (and the container's card)."""
        self.select("pin", pin)
        p = self._graph.pins[pin]
        index, key = self.port_key(pin)
        act = menu.addAction("Disconnect", lambda: self.actionRequested.emit("disconnect", pin))
        act.setEnabled(p.signal is not None)
        self._hint(act, "disconnect", pin)
        act = menu.addAction("Remove port", lambda: self.remove_container_port(index, key))
        # A signal crossing the edge is a port while it crosses it.
        act.setEnabled(bool(key) and key.startswith("p:"))
        if index is None or key is None:
            return
        menu.addSeparator()
        inputs, outputs = self.container_ports(index)
        side = [port[0] for port in (inputs if any(k[0] == key for k in inputs) else outputs)]
        at, last = side.index(key), len(side) - 1
        for text, to in (("Move Up", at - 1), ("Move Down", at + 1), ("Move to Top", 0), ("Move to Bottom", last)):
            act = menu.addAction(text, lambda t=to: self.move_container_port(index, key, t))
            act.setEnabled(0 <= to <= last and to != at)

    def _node_at(self, scene):
        for name in reversed(list(self._geometry)):
            if self._geometry[name][0].contains(scene):
                return name
        return None

    def _box_at(self, scene, kind, title_only=False):
        if self._inside is not None:
            return None          # groups and notes belong to the main view
        items = self._layout[kind]
        for i in range(len(items) - 1, -1, -1):
            item = items[i]
            rect = QRectF(item["x"], item["y"], item["w"], item["h"])
            if title_only:
                rect.setHeight(_GROUP_TITLE_H)
            if rect.contains(scene):
                return i
        return None

    def _resize_at(self, scene, kind):
        for i, item in enumerate(self._layout[kind]):
            corner = QPointF(item["x"] + item["w"], item["y"] + item["h"])
            if abs(corner.x() - scene.x()) * self._zoom < _RESIZE_PX \
                    and abs(corner.y() - scene.y()) * self._zoom < _RESIZE_PX:
                return i
        return None

    @staticmethod
    def _poly_path(points):
        """A path through `points` with each bend rounded (_BEND)."""
        path = QPainterPath(points[0])
        for i in range(1, len(points) - 1):
            prev, here, nxt = points[i - 1], points[i], points[i + 1]
            d_in = math.dist((prev.x(), prev.y()), (here.x(), here.y()))
            d_out = math.dist((here.x(), here.y()), (nxt.x(), nxt.y()))
            r = min(_BEND, d_in / 2, d_out / 2)
            if r < 0.5:
                path.lineTo(here)
                continue
            a = here + (prev - here) * (r / d_in)
            b = here + (nxt - here) * (r / d_out)
            path.lineTo(a)
            path.quadTo(here, b)
        path.lineTo(points[-1])
        return path

    def _pin_side(self, full):
        """+1 for a pin on a node's right side (an output), -1 on its left."""
        pin = self._graph.pins.get(full)
        return 1 if pin is not None and pin.dir == "out" else -1

    def _wire_points(self, start, end, start_side=0, end_side=0, rects=None):
        """start, its stub, end's stub, end: a pin's wire leaves it level.
        A wire running backwards (an output on a node's right to an input
        further left, as a drive's actual-position back to cia402's
        drv-actual-position) would cross behind both cards; with `rects`
        (the two nodes' rectangles) it loops round them instead: out to
        the right, along a lane below (or above, if shorter) both, in
        from the left."""
        if rects and start_side == 1 and end_side == -1 and end.x() < start.x() + 2 * _STUB:
            return self._loop_points(start, end, *rects)
        points = [start]
        if start_side:
            points.append(QPointF(start.x() + start_side * _STUB, start.y()))
        if end_side:
            points.append(QPointF(end.x() + end_side * _STUB, end.y()))
        points.append(end)
        return points

    def _loop_points(self, start, end, a, b):
        # Each loop its own lane (by the pins' rows), so loops between the
        # same nodes run side by side instead of on top of each other.
        k = int(round((start.y() - a.top()) / _ROW_H + (end.y() - b.top()) / _ROW_H)) % 6
        lane_gap = _STUB + 6.0 * k
        below = max(a.bottom(), b.bottom()) + lane_gap
        above = min(a.top(), b.top()) - lane_gap
        cost = lambda y: abs(start.y() - y) + abs(end.y() - y)
        lane = below if cost(below) <= cost(above) else above
        right = max(start.x(), a.right()) + _STUB + 6.0 * k
        left = min(end.x(), b.left()) - _STUB - 6.0 * k
        return [start, QPointF(right, start.y()), QPointF(right, lane), QPointF(left, lane),
                QPointF(left, end.y()), end]

    def _pin_rect(self, full):
        pin = self._graph.pins.get(full)
        entry = self._geometry.get(node_graph.pin_card(pin, self._split())) if pin is not None else None
        return entry[0] if entry else None

    def _wire_path(self, a, b, a_side=1, b_side=-1):
        return self._poly_path(self._wire_points(a, b, a_side, b_side))

    def _readers_signals(self, pin):
        """How many signals read `pin` (more than one only on a graph whose
        inputs can take several wires)."""
        return sum(1 for name, s in self._graph.signals.items() if pin in s.pins and pin != self._source(name))

    def _source(self, sig):
        """The pin a signal's wires start from: its writer, else its first pin."""
        signal = self._graph.signals[sig]
        writers = signal.writers(self._graph)
        return writers[0] if writers else (signal.pins[0] if signal.pins else None)

    def _routes(self):
        """(signal, reader or None, path) for every wire piece: with
        rerouters, the trunk from the source through them (reader None),
        then from the last one to each reader; else source to each reader."""
        out = []
        reroutes = self._layout.get("reroutes", {})
        for sig, signal in self._graph.signals.items():
            source = self._source(sig)
            sources = self._copies(source) if source else []
            if not sources:
                continue
            side = self._pin_side(source)
            trunk = [] if self._boxed(sig) else [QPointF(x, y) for x, y in reroutes.get(sig, ())]
            if trunk:
                start = self._nearest_copy(source, trunk[0])[0]
                points = [start, QPointF(start.x() + side * _STUB, start.y()), *trunk]
                out.append((sig, None, self._poly_path(points)))
            for pin in signal.pins:
                if pin == source:
                    continue
                ends = self._copies(pin)
                if not ends:
                    continue
                if trunk:
                    end = self._nearest_copy(pin, trunk[-1])[0]
                    points = self._wire_points(trunk[-1], end, 0, self._pin_side(pin))
                else:
                    # The pair of copies (node or instance) closest together;
                    # a pair that would run backwards counts as farther.
                    def cost(pair):
                        (a, _ra), (b, _rb) = pair
                        back = 600.0 if side == 1 and b.x() < a.x() + 2 * _STUB else 0.0
                        return math.dist((a.x(), a.y()), (b.x(), b.y())) + back
                    (start, ra), (end, rb) = min(((s, e) for s in sources for e in ends), key=cost)
                    if math.dist((start.x(), start.y()), (end.x(), end.y())) < 1.0:
                        continue     # both ends on the same container port
                    points = self._wire_points(start, end, side, self._pin_side(pin), (ra, rb))
                out.append((sig, pin, self._poly_path(points)))
        return out + self._panel_routes()

    def _panel_routes(self):
        """Inside a container: a wire from each port's inside pin to its dot
        on the Inputs / Outputs panel when no pin outside leads there (a
        signal only a Monitor or Lamp watches, a pin made a port). A pin
        with no signal has no wire to draw."""
        if self._inside is None:
            return []
        members = self._members(self._inside)
        out = []
        for card, side in ((node_graph.PORTS_IN, 1), (node_graph.PORTS_OUT, -1)):
            entry = self._geometry.get(card)
            if entry is None:
                continue
            for key, dot in entry[1].items():
                port = self._ports.get(card, {}).get(key)
                pin = self._graph.pins.get(port[3]) if port else None
                signal = self._graph.signals.get(pin.signal) if pin is not None and pin.signal else None
                if signal is None or any(self._graph.pins[p].node not in members
                                         for p in signal.pins if p in self._graph.pins):
                    continue      # no signal, or already wired through the panel
                ends = self._copies(pin.name)
                if not ends:
                    continue
                end, rect = min(ends, key=lambda e: math.dist((e[0].x(), e[0].y()), (dot.x(), dot.y())))
                if side == 1:
                    points = self._wire_points(dot, end, 1, self._pin_side(pin.name), (entry[0], rect))
                else:
                    points = self._wire_points(end, dot, self._pin_side(pin.name), -1, (rect, entry[0]))
                out.append((pin.signal, pin.name if side == 1 else None, self._poly_path(points)))
        return out

    def _wire_at(self, pos):
        """(signal, reader or None) of the wire piece under `pos`, or None."""
        # Measured to the wire's segments, not to a fixed number of points
        # on it: a long wire's 41 points were ~30 px apart on screen, so a
        # tap between two of them missed it. In scene units; a wire whose
        # box is out of reach is skipped without sampling it.
        tol = _WIRE_GRAB_PX / max(self._zoom, 1e-6)
        at = self._to_scene(pos)
        px, py = at.x(), at.y()
        best, best_d = None, tol
        for sig, reader, path in self._routes():
            if not path.boundingRect().adjusted(-tol, -tol, tol, tol).contains(at):
                continue
            # A sample every ~4 px on screen (bounded for a huge wire).
            steps = max(8, min(2000, math.ceil(path.length() * self._zoom / 4.0)))
            prev = path.pointAtPercent(0.0)
            for i in range(1, steps + 1):
                point = path.pointAtPercent(i / steps)
                d = _segment_distance(px, py, prev.x(), prev.y(), point.x(), point.y())
                if d < best_d:
                    best, best_d = (sig, reader), d
                prev = point
        return best

    # -- rerouters ----------------------------------------------------------

    def _reroute_at(self, pos):
        """(signal, index) of the rerouter under `pos` (px), or None."""
        for sig, points in self._layout.get("reroutes", {}).items():
            for i, (x, y) in enumerate(points):
                p = self._to_px(QPointF(x, y))
                if math.dist((pos.x(), pos.y()), (p.x(), p.y())) <= _REROUTE_GRAB_PX:
                    return sig, i
        return None

    def _reroute_from(self, name):
        sig, _sep, index = name.rpartition("#")
        points = self._layout.get("reroutes", {}).get(sig)
        if points is None or not index.isdigit() or int(index) >= len(points):
            return None
        return sig, int(index)

    def add_reroute(self, sig, at, on_trunk=True):
        """A rerouter on signal `sig` at scene point `at`: on its trunk where
        it adds the least length; on a branch (on_trunk False) it becomes
        the junction, the trunk's last point."""
        points = self._layout.setdefault("reroutes", {}).setdefault(sig, [])
        if len(points) >= node_graph.MAX_REROUTES:
            return
        source = self._pin_point(self._source(sig))
        chain = [source] + [QPointF(x, y) for x, y in points]
        index = len(points)
        if on_trunk and points:
            def extra(i):
                a = chain[i]
                b = chain[i + 1] if i + 1 < len(chain) else None
                d = math.dist((a.x(), a.y()), (at.x(), at.y()))
                if b is None:
                    return d
                return d + math.dist((at.x(), at.y()), (b.x(), b.y())) - math.dist((a.x(), a.y()), (b.x(), b.y()))
            index = min(range(len(chain)), key=extra)
        points.insert(index, [at.x(), at.y()])
        self.select("reroute", f"{sig}#{index}")
        self.layoutChanged.emit()

    def remove_reroute(self, sig, index):
        points = self._layout.get("reroutes", {}).get(sig, [])
        if 0 <= index < len(points):
            del points[index]
            if not points:
                del self._layout["reroutes"][sig]
            self.select("", "")
            self.layoutChanged.emit()

    def go_to_pin_node(self, pin):
        """Show and select the node (the card) a pin is on."""
        if pin in self._graph.pins:
            self.center_on(node_graph.pin_card(self._graph.pins[pin], self._split()))

    def go_to(self, kind, name):
        """Show a node, pin or signal and select it; for a pin or a signal
        its node (the writer's, for a signal) is selected too, so the
        card it is on stands out. False if it isn't on the graph."""
        if kind == "node" and name in self._graph.nodes:
            self.center_on(name)
        elif kind == "pin" and name in self._graph.pins:
            self.go_to_pin_node(name)
            self.select("pin", name, keep_multi=True)
        elif kind == "signal" and name in self._graph.signals and self._graph.signals[name].pins:
            source = self._source(name)
            self.go_to_pin_node(source)
            self.select("signal", name, keep_multi=True)
        else:
            return False
        return True

    # -- mouse / touch --------------------------------------------------------

    def mousePressEvent(self, event):
        self.setFocus()
        pos = event.position()
        scene = self._to_scene(pos)
        if event.button() == Qt.RightButton:
            self._open_menu(pos)
            return
        if event.button() == Qt.MiddleButton:
            self._press = {"what": "pan", "from": pos, "pan": QPointF(self._pan), "moved": True}
            return
        self._press = {"what": "empty", "from": pos, "pan": QPointF(self._pan), "moved": False}
        if self._map_transform() is not None and self._map_rect().contains(pos):
            self._press.update(what="map", moved=True)
            self._map_jump(pos)
            return
        crumb = self._crumb_rect()
        if crumb is not None and crumb.contains(pos):
            self._press = None
            self.leave_container()
            return
        pin = self._pin_at(pos)
        reroute = self._reroute_at(pos) if pin is None else None
        monitor = self._monitor_at(scene) if pin is None else None
        if pin is not None:
            self._press.update(what="pin", name=pin)
        elif monitor is not None:
            item = self._layout["monitors"][monitor]
            self._press.update(what="monitor", index=monitor, start=(item["x"], item["y"]))
        elif reroute is not None:
            x, y = self._layout["reroutes"][reroute[0]][reroute[1]]
            self._press.update(what="reroute", name=reroute, start=(x, y))
        else:
            for kind in ("notes", "groups"):
                index = self._resize_at(scene, kind)
                if index is not None:
                    item = self._layout[kind][index]
                    self._press.update(what="resize", kind=kind, index=index, start=(item["w"], item["h"]))
                    break
            else:
                node = self._node_at(scene)
                if node in (node_graph.PORTS_IN, node_graph.PORTS_OUT) and self._inside is not None:
                    # A port panel drags on its own (saved with its container).
                    rect = self._geometry[node][0]
                    self._press.update(what="panel", name=node, start=(rect.x(), rect.y()))
                    node = None
                elif node in (node_graph.PORTS_IN, node_graph.PORTS_OUT):
                    node = None
                note = self._box_at(scene, "notes")
                group = self._box_at(scene, "groups", title_only=True)
                if node is not None and self._menu_button(node).contains(scene) \
                        and not node_graph.card_node(node).startswith(node_graph.SIG_PREFIX) \
                        and (node_graph.container_index(node) is not None or self._header_button_of(node)):
                    self._press.update(what="pins_button", name=node)
                elif node is not None:
                    if event.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier):
                        self._multi ^= {node}
                        self._press.update(what="toggled", name=node)
                    else:
                        # A selected node drags every selected node along.
                        moving = self._multi if node in self._multi else {node}
                        self._press.update(what="node", name=node,
                                           start={n: tuple(self._layout["positions"][n]) for n in moving},
                                           label=self._pin_label_at(scene))
                elif note is not None:
                    item = self._layout["notes"][note]
                    self._press.update(what="note", index=note, start=(item["x"], item["y"]))
                elif group is not None:
                    self._press.update(what="group", index=group, start=self._group_members(group))
        if self._press["what"] == "empty" and (self._select_btn.isChecked()
                                               or event.modifiers() & Qt.ShiftModifier):
            self._press["what"] = "band"
            self._band = QRectF(scene, scene)
            self.update()
            return
        self._long_press.start()

    def snap_enabled(self):
        return self._snap_btn.isChecked()

    def _snap_delta(self, start, d):
        """The drag `d` (scene) moved so that `start` + d is on the grid."""
        if not self._snap_btn.isChecked():
            return d
        x, y = start
        return QPointF(round((x + d.x()) / _GRID) * _GRID - x, round((y + d.y()) / _GRID) * _GRID - y)

    def _group_members(self, index):
        group = self._layout["groups"][index]
        rect = QRectF(group["x"], group["y"], group["w"], group["h"])
        nodes = {n: tuple(self._layout["positions"][n]) for n, (r, _p) in self._geometry.items()
                 if rect.contains(r.center())}
        notes = {i: (n["x"], n["y"]) for i, n in enumerate(self._layout["notes"])
                 if rect.contains(QPointF(n["x"] + n["w"] / 2, n["y"] + n["h"] / 2))}
        return {"self": (group["x"], group["y"]), "nodes": nodes, "notes": notes}

    def mouseMoveEvent(self, event):
        press = self._press
        if press is None:
            return
        pos = event.position()
        delta = pos - press["from"]
        if not press["moved"]:
            if math.hypot(delta.x(), delta.y()) < _MOVE_PX:
                return
            press["moved"] = True
            self._long_press.stop()
            # A drag that starts up or down on a pin's name moves the pin
            # in its column; any other drag on the card moves the node.
            if press["what"] == "node" and press.get("label") and abs(delta.y()) > abs(delta.x()):
                press["what"] = "pinmove"
        d = QPointF(delta.x() / self._zoom, delta.y() / self._zoom)
        what = press["what"]
        # Snap the grabbed item's corner, and move the others it carries by
        # the same step so they keep their places relative to it.
        if what == "node":
            d = self._snap_delta(press["start"][press["name"]], d)
        elif what in ("reroute", "note", "monitor", "panel"):
            d = self._snap_delta(press["start"], d)
        elif what == "group":
            d = self._snap_delta(press["start"]["self"], d)
        elif what == "resize":
            d = self._snap_delta(press["start"], d)
        if what == "map":
            self._map_jump(pos)
        elif what in ("empty", "pan"):
            self._pan = press["pan"] + delta
        elif what == "pin":
            self._wire_end = self._to_scene(pos)
        elif what == "node":
            for name, (x, y) in press["start"].items():
                self._layout["positions"][name] = [x + d.x(), y + d.y()]
            self._measure()
        elif what == "pinmove":
            rect = self._geometry[press["name"]][0] if press["name"] in self._geometry else self._pin_rect(press["label"])
            self.move_pin(press["label"], math.floor((self._to_scene(pos).y() - rect.y() - _TITLE_H) / _ROW_H))
        elif what == "band":
            self._band = QRectF(self._to_scene(press["from"]), self._to_scene(pos)).normalized()
        elif what == "reroute":
            sig, index = press["name"]
            self._layout["reroutes"][sig][index] = [press["start"][0] + d.x(), press["start"][1] + d.y()]
        elif what == "note":
            item = self._layout["notes"][press["index"]]
            item["x"], item["y"] = press["start"][0] + d.x(), press["start"][1] + d.y()
        elif what == "monitor":
            item = self._layout["monitors"][press["index"]]
            item["x"], item["y"] = press["start"][0] + d.x(), press["start"][1] + d.y()
        elif what == "panel" and self._inside is not None:
            key = "in_pos" if press["name"] == node_graph.PORTS_IN else "out_pos"
            self._containers()[self._inside][key] = [press["start"][0] + d.x(), press["start"][1] + d.y()]
            self._measure()
        elif what == "resize":
            item = self._layout[press["kind"]][press["index"]]
            item["w"] = max(120.0, press["start"][0] + d.x())
            item["h"] = max(60.0, press["start"][1] + d.y())
        elif what == "group":
            start = press["start"]
            group = self._layout["groups"][press["index"]]
            group["x"], group["y"] = start["self"][0] + d.x(), start["self"][1] + d.y()
            for name, (x, y) in start["nodes"].items():
                self._layout["positions"][name] = [x + d.x(), y + d.y()]
            for i, (x, y) in start["notes"].items():
                self._layout["notes"][i]["x"], self._layout["notes"][i]["y"] = x + d.x(), y + d.y()
            self._measure()
        self.update()

    def mouseReleaseEvent(self, event):
        self._long_press.stop()
        press, self._press = self._press, None
        if press is None:
            return
        pos = event.position()
        what = press["what"]
        if what == "band":
            band, self._band = self._band, None
            hit = {n for n, (r, _p) in self._geometry.items() if band is not None and band.intersects(r)}
            self._multi = hit
            first = sorted(hit, key=node_graph.natural_key)[0] if hit else ""
            self.select("node" if hit else "", first, keep_multi=True)
            self.update()
            return
        if what == "toggled":
            name = press["name"] if press["name"] in self._multi else next(iter(self._multi), "")
            self.select("node" if name else "", name, keep_multi=True)
            self.update()
            return
        if what == "pin":
            self._wire_end = None
            target = self._pin_at(pos) if press["moved"] else None
            reroute = self._reroute_at(pos) if press["moved"] and target is None else None
            if target is not None and target != press["name"]:
                self.connectRequested.emit(press["name"], target)
            elif reroute is not None:
                self.joinRequested.emit(press["name"], reroute[0])
            elif press["moved"] and target is None and self.pin_choices(self._graph.pins.get(press["name"])):
                # A pin with a list of choices (a design node's option):
                # dragged off it, the list opens to pick one.
                self._choice_menu(press["name"], pos)
            elif press["moved"] and target is None and self._monitor_at(self._to_scene(pos)) is not None:
                # Dropped on a Monitor: it shows this pin's value now.
                self.monitorRequested.emit(press["name"], self._monitor_at(self._to_scene(pos)), 0.0, 0.0)
            elif press["moved"] and target is None and self._inside is not None \
                    and self._node_at(self._to_scene(pos)) in (node_graph.PORTS_IN, node_graph.PORTS_OUT):
                # Dropped on a port panel inside a container: the pin is a
                # port, wired to the panel (the page gives an unwired pin a
                # signal first, then add_container_port).
                self.portRequested.emit(press["name"])
            elif press["moved"] and target is None and self._node_at(self._to_scene(pos)) is None:
                # Dropped on empty graph: pick a node to add there, wired.
                self._wire_drop_menu(press["name"], press["from"], pos)
            elif not press["moved"]:
                self.select("pin", press["name"])
            self.update()
        elif press["moved"]:
            if what in ("node", "note", "group", "resize", "reroute", "pinmove", "monitor", "panel"):
                self.layoutChanged.emit()
            elif what == "map":
                self.update()
        elif what == "pins_button":
            self.select("node", press["name"])
            box = node_graph.container_index(press["name"])
            button = self._header_button_of(press["name"]) if box is None else "menu"
            if box is not None:
                self.actionRequested.emit("container_ports", str(box))
            elif button != "menu":
                self.actionRequested.emit("header_button", node_graph.card_node(press["name"]))
            else:
                self.actionRequested.emit("choose_pins", node_graph.card_node(press["name"]))
        elif what == "reroute":
            self.select("reroute", f"{press['name'][0]}#{press['name'][1]}")
        elif what == "node":
            # A tap on a pin's name selects the pin; elsewhere on the card,
            # the node.
            if press.get("label"):
                self.select("pin", press["label"])
            else:
                self.select("node", press["name"])
        elif what == "note":
            self.select("note", str(press["index"]))
        elif what == "monitor":
            self.select("monitor", str(press["index"]))
        elif what == "group":
            self.select("group", str(press["index"]))
        elif what == "empty":
            wire = self._wire_at(pos)
            self.select("signal", wire[0]) if wire else self.select("", "")

    def mouseDoubleClickEvent(self, event):
        pos = event.position()
        scene = self._to_scene(pos)
        marked = self.mark_at(scene)
        if marked is not None:
            self._press = None
            self._long_press.stop()
            if marked in self._pin_marks:
                # A double tap on a named value: where it is set.
                self.actionRequested.emit("pin_mark", marked)
            else:
                self.edit_value(marked, scene)      # the card's own value
            return
        box = node_graph.container_index(self._node_at(scene))
        if box is not None:
            # A double tap on a container goes inside it.
            self._press = None
            self._long_press.stop()
            self.enter_container(box)
            return
        title_of = self._node_at(scene) if self.RENAME_NODES else None
        if title_of is not None and title_of in self._geometry \
                and scene.y() <= self._geometry[title_of][0].y() + _TITLE_H \
                and not self._menu_button(title_of).contains(scene):
            # A double tap on a card's title renames its node.
            self._press = None
            self._long_press.stop()
            self.select("node", node_graph.card_node(title_of))
            self.actionRequested.emit("rename_node", node_graph.card_node(title_of))
            return
        pin = self._pin_at(pos) or self._pin_label_at(scene)
        if pin is not None and self.value_settable(pin):
            # A double tap on a pin edits its value in place.
            self._press = None
            self._long_press.stop()
            self.edit_value(pin, scene)
            return
        sig = self._signal_label_at(scene)
        if sig is None and self._pin_at(pos) is None and self._node_at(scene) is None:
            wire = self._wire_at(pos)
            sig = wire[0] if wire else None
        if sig is not None and sig in self._graph.signals:
            # A double tap on a wire or its name renames its signal.
            self._press = None
            self._long_press.stop()
            self.select("signal", sig)
            self.actionRequested.emit("rename_signal", sig)
            return
        note = self._box_at(scene, "notes")
        group = self._box_at(scene, "groups", title_only=True)
        if note is not None:
            self._edit_box("notes", note)
        elif group is not None:
            self._edit_box("groups", group)

    # -- a pin's value, edited in place ----------------------------------------

    def value_settable(self, full):
        """As the pin menu's Set value…: an input pin, or an Input /
        Output node's (its signal's value)."""
        pin = self._graph.pins.get(full)
        return pin is not None and (pin.dir != "out" or pin.node.startswith(node_graph.SIG_PREFIX))

    def edit_value(self, full, scene=None):
        """A small field over the pin's row with its value: Enter checks it
        (check_value) and emits valueEdited; Escape, or a tap
        elsewhere, cancels. A wrong value keeps the field open, red, with
        the reason as its tooltip."""
        pin = self._graph.pins.get(full)
        if pin is None:
            return
        self._close_value_editor()
        card = self._node_at(scene) if scene is not None else None
        if card is None or pin.short not in self._geometry.get(card, (None, {}))[1]:
            card = next((c for c in self._cards_of(pin.node) if pin.short in self._geometry[c][1]), None)
        text = self.node_text(self._graph.nodes[pin.node])
        if card is None and text is not None and text[1] == full:
            # Written on its card (node_text), with no dot of its own.
            card = next((c for c in self._cards_of(pin.node) if c in self._geometry), None)
        if card is None:
            return
        rect, points = self._geometry[card]
        on_card = pin.short not in points
        point = self._to_px(QPointF(rect.x(), rect.y() + _TITLE_H + _ROW_H / 2) if on_card else points[pin.short])
        if self.pin_choices(pin):
            # A list of choices: pick one, nothing to type.
            self.select("pin", full)
            self._choice_menu(full, point)
            return
        width = max(140.0, rect.width() * self._zoom * 0.6)
        x = point.x() - width - 12 if pin.dir == "out" else point.x() + 12
        x = max(4.0, min(self.width() - width - 4, x))
        editor = QLineEdit(self)
        editor.setObjectName("halValueEditor")
        editor.setText(pin.value or "")
        editor.setPlaceholderText(pin.type or "value")
        editor.setToolTip(f"{full} ({pin.type or '?'}): Enter to set, Esc to cancel")
        editor.setGeometry(int(x), int(point.y() - 18), int(width), 36)
        editor.setProperty("pin", full)
        editor.setProperty("kind", pin.type or "float")
        self._style_value_editor(editor, False)
        editor.returnPressed.connect(self._commit_value)
        editor.installEventFilter(self)
        editor.show()
        editor.setFocus()
        editor.selectAll()
        self._value_editor = editor
        if on_card:
            self.select("node", card)
        else:
            self.select("pin", full)

    @staticmethod
    def _style_value_editor(editor, wrong):
        editor.setStyleSheet(
            f"QLineEdit#halValueEditor {{ background: {PANEL_BG}; color: {TEXT_COLOR};"
            f" border: 2px solid {STATUS_HIGH if wrong else HAL_SELECTED_COLOR}; border-radius: 6px;"
            f" padding: 0 8px; font-size: 15px; }}")

    def _commit_value(self):
        editor = getattr(self, "_value_editor", None)
        if editor is None:
            return
        full, kind = editor.property("pin"), editor.property("kind")
        try:
            value = self.check_value(kind, editor.text())
        except ValueError as exc:
            self._style_value_editor(editor, True)
            editor.setToolTip(str(exc))
            editor.setPlaceholderText(str(exc))
            return
        self._close_value_editor()
        self.valueEdited.emit(full, value)

    def _close_value_editor(self):
        editor = getattr(self, "_value_editor", None)
        self._value_editor = None
        if editor is not None:
            editor.removeEventFilter(self)
            editor.hide()
            editor.deleteLater()
            self.setFocus()

    def eventFilter(self, obj, event):
        if obj is getattr(self, "_value_editor", None):
            if event.type() == QEvent.KeyPress and event.key() == Qt.Key_Escape:
                self._close_value_editor()
                return True
            if event.type() == QEvent.FocusOut and event.reason() != Qt.PopupFocusReason:
                # Defer: closing inside the focus change upsets Qt.
                QTimer.singleShot(0, self._close_value_editor)
        return super().eventFilter(obj, event)

    def mark_at(self, scene):
        """The pin whose named value is at `scene` (a marked input's row,
        or a card's own text, node_text), or None."""
        pin = self._pin_label_at(scene)
        if pin is not None and pin in self._pin_marks:
            return pin
        card = self._node_at(scene)
        node = self._graph.nodes.get(node_graph.card_node(card)) if card is not None else None
        text = self.node_text(node) if node is not None else None
        if text is not None and pin is None:
            top = self._geometry[card][0].y() + _TITLE_H
            if top <= scene.y() <= top + _ROW_H:
                return text[1]
        return None

    def _header_button_of(self, card):
        node = self._graph.nodes.get(node_graph.card_node(card))
        return self.header_button(node) if node is not None else None

    def _menu_button(self, card):
        """The ≡ button's rectangle in a card's title (scene)."""
        rect = self._geometry[card][0]
        return QRectF(rect.right() - _MENU_W - 6, rect.y() + (_TITLE_H - _MENU_W) / 2, _MENU_W, _MENU_W)

    def _signal_label_at(self, scene):
        for sig, rect in self._label_rects.items():
            if rect.adjusted(-4, -4, 4, 4).contains(scene):
                return sig
        return None

    def _on_long_press(self):
        press, self._press = self._press, None
        if press is not None and not press["moved"]:
            self._wire_end = None
            self._open_menu(press["from"])

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            if self._inside is not None and self._selected == ("", ""):
                self.leave_container()
            else:
                self.select("", "")
            return
        super().keyPressEvent(event)

    def _delete_selected(self):
        kind, name = self._selected
        if kind == "container":
            self.unpack_container(int(name))      # only a drawing: its nodes come back
            return
        only = next(iter(self._multi)) if len(self._multi) == 1 else ""
        nodes = self.selected_nodes()
        if kind == "node" and len(nodes) > 1:
            self.removeNodesRequested.emit(nodes)       # one question, one Undo
        elif kind == "node" and node_graph.instance_number(only) is not None:
            self.remove_instance(only)      # Delete on an instance removes just that card
        elif kind == "node":
            self.actionRequested.emit("remove_node", name)
        elif kind == "signal":
            self.actionRequested.emit("remove_signal", name)
        elif kind == "pin":
            self.actionRequested.emit("disconnect", name)
        elif kind in ("note", "group"):
            self._remove_box(kind + "s", int(name))
        elif kind == "monitor":
            self.remove_monitor(int(name))
        elif kind == "reroute" and self._reroute_from(name) is not None:
            self.remove_reroute(*self._reroute_from(name))

    # -- notes and groups ---------------------------------------------------

    def new_note(self, at):
        self._layout["notes"].append({"x": at.x(), "y": at.y(), "w": 220.0, "h": 110.0, "text": "Note"})
        self.select("note", str(len(self._layout["notes"]) - 1))
        self.layoutChanged.emit()
        self._edit_box("notes", len(self._layout["notes"]) - 1)

    def new_group(self, at):
        groups = self._layout["groups"]
        groups.append({"x": at.x(), "y": at.y(), "w": 460.0, "h": 300.0, "title": "Group",
                       "color": len(groups) % node_graph.GROUP_COLORS})
        self.select("group", str(len(self._layout["groups"]) - 1))
        self.layoutChanged.emit()

    def group_selection(self):
        """A group round the selected nodes, titled as the operator types."""
        names = [n for n in self._multi if n in self._geometry]
        if not names:
            return
        rect = self._geometry[names[0]][0]
        for name in names[1:]:
            rect = rect.united(self._geometry[name][0])
        groups = self._layout["groups"]
        title = ask_text(self, "Group", "Title", f"Group {len(groups) + 1}")
        if title is None:
            return
        groups.append({"x": rect.x() - _GROUP_PAD, "y": rect.y() - _GROUP_PAD - _GROUP_TITLE_H,
                       "w": rect.width() + 2 * _GROUP_PAD, "h": rect.height() + 2 * _GROUP_PAD + _GROUP_TITLE_H,
                       "title": title[:200], "color": len(groups) % node_graph.GROUP_COLORS})
        self.select("group", str(len(groups) - 1))
        self.layoutChanged.emit()

    def fit_group(self, index):
        """The group's frame just round the nodes in it."""
        names = list(self._group_members(index)["nodes"])
        if not names:
            return
        rect = self._geometry[names[0]][0]
        for name in names[1:]:
            rect = rect.united(self._geometry[name][0])
        group = self._layout["groups"][index]
        group.update(x=rect.x() - _GROUP_PAD, y=rect.y() - _GROUP_PAD - _GROUP_TITLE_H,
                     w=rect.width() + 2 * _GROUP_PAD, h=rect.height() + 2 * _GROUP_PAD + _GROUP_TITLE_H)
        self.layoutChanged.emit()
        self.update()

    def select_group_nodes(self, index):
        self._multi = set(self._group_members(index)["nodes"])
        first = self.selected_nodes()[0] if self._multi else ""
        self.select("node" if first else "", first, keep_multi=True)

    def set_group_color(self, index, color):
        self._layout["groups"][index]["color"] = color
        self.layoutChanged.emit()
        self.update()

    def toggle_groups(self):
        """The Groups / Ungroup button: no groups, arrange the graph in
        groups by family; groups there, remove them all (the nodes stay
        where they are)."""
        if self._layout["groups"]:
            self.ungroup_all()
        else:
            self.arrange_in_groups()

    def ungroup_all(self):
        self._layout["groups"] = []
        self.select("", "")
        self.layoutChanged.emit()
        self.update()

    def _on_groups_entry(self, _checked=False):
        self.toggle_groups()
        # A cancelled Arrange leaves the groups as they were: the entry too.
        self._sync_groups_button()

    def _sync_groups_button(self):
        groups = bool(self._layout["groups"])
        text = "Ungroup" if groups else "Groups"
        if self._groups_btn.text() != text:
            self._groups_btn.setText(text)
        if self._groups_btn.isChecked() != groups:
            self._groups_btn.setChecked(groups)

    def _show_view_menu(self):
        # Under the button, its right edge on the button's: the button sits
        # in the top-right corner, a menu growing right would leave the window.
        corner = self._view_btn.mapToGlobal(self._view_btn.rect().bottomRight())
        self._view_menu.exec(corner - QPoint(self._view_menu.sizeHint().width(), 0))

    def arrange_in_groups(self, ask=True):
        """Every node in a group by family (EtherCAT, drives, motion...),
        each laid out by flow: replaces the groups there were. With the
        Instances toggle on, a node wired to other groups gets an
        instance in each (node_graph.plan_instances), and those replace
        the instances there were."""
        if ask and self._layout["groups"] and not ask_confirm(
                self, "Arrange in groups", "Replace the groups there are with groups by family?",
                confirm="Arrange", cancel="Cancel"):
            return
        if self._layout.get("auto_split"):
            self._layout["split"] = sorted(node_graph.auto_split(self._graph, self._all_card_sizes()),
                                           key=node_graph.natural_key)
            self._measure()
        instances = bool(self._layout.get("auto_instances"))
        sizes = {**self._all_card_sizes(), **self.node_sizes()}
        positions, groups = node_graph.group_layout(self._graph, sizes, family_of=self.node_family, title_h=_GROUP_TITLE_H + 6,
                                                   split=self._split(), instances=instances)
        if instances:
            for card in [c for c in self._layout["positions"] if node_graph.instance_number(c) is not None]:
                del self._layout["positions"][card]
            self._layout["instances"] = node_graph.instance_counts(positions)
            self._multi = set()
        self._layout["positions"].update({n: [x, y] for n, (x, y) in positions.items()})
        self._layout["groups"] = groups
        self._measure()
        self.order_all_pins()
        self.fit()
        self.layoutChanged.emit()

    def _edit_box(self, kind, index):
        key = "text" if kind == "notes" else "title"
        item = self._layout[kind][index]
        text = ask_text(self, "Note" if kind == "notes" else "Group", "Text" if kind == "notes" else "Title",
                        item[key])
        if text is not None:
            item[key] = text[:2000]
            self.layoutChanged.emit()
            self.update()

    def _remove_box(self, kind, index):
        if 0 <= index < len(self._layout[kind]):
            del self._layout[kind][index]
            self.select("", "")
            self.layoutChanged.emit()

    # -- menus --------------------------------------------------------------

    def _open_menu(self, pos):
        scene = self._to_scene(pos)
        pin = self._pin_at(pos) or self._pin_label_at(scene)
        node = self._node_at(scene)
        reroute = self._reroute_at(pos) if pin is None else None
        wire = self._wire_at(pos) if pin is None and node is None and reroute is None else None
        note = self._box_at(scene, "notes")
        group = self._box_at(scene, "groups", title_only=True)
        menu = QMenu(self)
        menu.setStyleSheet(MENU_STYLE)
        menu.setToolTipsVisible(self._command_hint is not None)
        box = node_graph.container_index(node)
        monitor = self._monitor_at(scene) if pin is None else None
        if monitor is not None:
            self.select("monitor", str(monitor))
            sig = self._layout["monitors"][monitor]["signal"]
            menu.addAction("Remove monitor", lambda: self.remove_monitor(monitor))
            shown_as = menu.addMenu("Show as")
            shown_as.setStyleSheet(MENU_STYLE)
            shown_as.addAction("Value and line", lambda: self.set_monitor_lamp(monitor, None))
            for color in node_graph.LAMP_COLORS:
                shown_as.addAction(f"{color.title()} lamp", lambda c=color: self.set_monitor_lamp(monitor, c))
            act = menu.addAction("Go To Source Node", lambda: self.go_to_pin_node(self._source(sig)))
            act.setEnabled(sig in self._graph.signals and self._source(sig) is not None)
        elif pin is not None and self._port_dot_at(pos):
            self._port_menu(menu, pin)
        elif box is not None:
            self.select("container", str(box))
            menu.addAction("Open (go inside)", lambda: self.enter_container(box))
            menu.addAction("Ports… (inputs / outputs)", lambda: self.actionRequested.emit("container_ports", str(box)))
            menu.addAction("Rename…", lambda: self.rename_container(box))
            menu.addSeparator()
            menu.addAction("Unpack (keep the nodes)", lambda: self.unpack_container(box))
        elif pin is not None:
            self.select("pin", pin)
            p = self._graph.pins[pin]
            act = menu.addAction("Disconnect", lambda: self.actionRequested.emit("disconnect", pin))
            act.setEnabled(p.signal is not None)
            self._hint(act, "disconnect", pin)
            act = menu.addAction("Set value…", lambda: self.actionRequested.emit("set_value", pin))
            act.setEnabled(p.dir != "out" or p.node.startswith(node_graph.SIG_PREFIX))
            self._hint(act, "set_value", pin)
            act = menu.addAction("Clear value", lambda: self.actionRequested.emit("clear_value", pin))
            act.setEnabled(p.value is not None and p.signal is None)
            self._hint(act, "clear_value", pin)
            self._pin_menu_entries(menu, p)
            if p.node in self._member_index():
                # A pin inside a container: one of its inputs / outputs too.
                menu.addSeparator()
                menu.addAction("Remove from container ports" if self.is_container_port(pin) else
                               ("Make container output" if p.dir == "out" else "Make container input"),
                               lambda: self.toggle_container_port(pin))
            # Reorder the pin in its column (or drag its name up / down).
            menu.addSeparator()
            index = self.pin_index(pin)
            left, right = self._sides(self._graph.nodes[p.node])
            last = len(right if p.dir == "out" else left) - 1
            for text, to in (("Move Up", index - 1), ("Move Down", index + 1),
                             ("Move to Top", 0), ("Move to Bottom", last)):
                act = menu.addAction(text, lambda t=to: self._step_pin(pin, t))
                act.setEnabled(0 <= to <= last and to != index)
            # Hide it from the card; a wired pin stays shown.
            menu.addSeparator()
            act = menu.addAction("Hide pin", lambda: self.actionRequested.emit("hide_pin", pin))
            act.setEnabled(p.signal is None and p.value is None
                           and not p.node.startswith(node_graph.SIG_PREFIX))
            hidden = self.hidden_pins(p.node)
            if hidden:
                sub = menu.addMenu(f"Show hidden pins ({len(hidden)})")
                sub.setStyleSheet(MENU_STYLE)
                sub.addAction("Show all", lambda: self.actionRequested.emit("unhide_pins", p.node))
                sub.addSeparator()
                for short in hidden:
                    sub.addAction(short, lambda s=short: self.actionRequested.emit(
                        "unhide_pin", f"{p.node}.{s}"))
            # Most of an instance card is pin rows: its instance actions
            # are here too, not only on its title.
            card = node
            if card is not None and node_graph.instance_number(card) is not None:
                menu.addSeparator()
                menu.addAction("Remove instance (wires go to the node)", lambda: self.remove_instance(card))
                menu.addAction("Go to the node", lambda: self.center_on(p.node))
        elif node is not None:
            card, node = node, node_graph.card_node(node)
            self._node_menu_entries(menu, self._graph.nodes[node])
            if card in self._multi and len(self._multi) > 1:
                self.select("node", card, keep_multi=True)
                menu.addAction(f"Group selected ({len(self._multi)})\tCtrl+G", self.group_selection)
            else:
                self.select("node", card)
                menu.addAction("Group\tCtrl+G", self.group_selection)
            if self._inside is None and node not in self._box_of:
                count = len([n for n in self.selected_nodes() if n not in self._box_of]) or 1
                menu.addAction(f"Make container ({count})" if count > 1 else "Make container",
                               lambda: self.make_container(self.selected_nodes() or [node]))
            if node in self._split():
                menu.addAction("Join inputs and outputs", lambda: self.join_node(node))
            else:
                act = menu.addAction("Split inputs / outputs", lambda: self.split_node(node))
                pins = self._graph.nodes[node].pins.values()
                act.setEnabled(any(p.dir == "out" for p in pins) and any(p.dir != "out" for p in pins))
            act = menu.addAction("Pins… (show / hide)", lambda: self.actionRequested.emit("choose_pins", node))
            act.setEnabled(not node.startswith(node_graph.SIG_PREFIX))
            hidden = self.hidden_pins(node)
            if hidden:
                sub = menu.addMenu(f"Show hidden pins ({len(hidden)})")
                sub.setStyleSheet(MENU_STYLE)
                sub.addAction("Show all", lambda: self.actionRequested.emit("unhide_pins", node))
                sub.addSeparator()
                for short in hidden:
                    sub.addAction(short, lambda s=short: self.actionRequested.emit(
                        "unhide_pin", f"{node}.{s}"))
            act = menu.addAction("Make an instance", lambda: self.add_instance(node))
            act.setEnabled(self.instance_count(node) < node_graph.MAX_INSTANCES)
            if node_graph.instance_number(card) is not None:
                menu.addAction("Remove instance (wires go to the node)", lambda: self.remove_instance(card))
                menu.addAction("Go to the node", lambda: self.center_on(node))
            if self.instance_count(node):
                menu.addAction(f"Remove all instances ({self.instance_count(node)})",
                               lambda: self.remove_instances(node))
            menu.addSeparator()
            menu.addAction("Order pins by wires", lambda: self.order_pins_by_wires(node))
            act = menu.addAction("Reset pin order", lambda: self.reset_pin_order(node))
            act.setEnabled(node in self._layout.get("pin_order", {}))
            menu.addSeparator()
            self._hint(menu.addAction("Remove node", lambda: self.actionRequested.emit("remove_node", node)),
                       "remove_node", node)
        elif reroute is not None:
            sig, index = reroute
            self.select("reroute", f"{sig}#{index}")
            menu.addAction("Remove rerouter", lambda: self.remove_reroute(sig, index))
            menu.addAction("Go To Source Node", lambda: self.go_to_pin_node(self._source(sig)))
        elif wire is not None:
            sig, reader = wire
            self.select("signal", sig)
            self._hint(menu.addAction("Monitor value",
                                      lambda: self.add_monitor(sig, QPointF(scene.x() + 30, scene.y() + 30))),
                       "monitor", sig)
            lamp_menu = menu.addMenu("Lamp")
            lamp_menu.setStyleSheet(MENU_STYLE)
            for color in node_graph.LAMP_COLORS:
                lamp_menu.addAction(f"{color.title()} lamp", lambda c=color: self.add_monitor(
                    sig, QPointF(scene.x() + 30, scene.y() + 30), lamp=c))
            menu.addAction("Create Rerouter", lambda: self.add_reroute(sig, scene, on_trunk=reader is None))
            act = menu.addAction("Rename signal…", lambda: self.actionRequested.emit("rename_signal", sig))
            act.setEnabled(not self._graph.signals[sig].live_only)
            self._hint(act, "rename_signal", sig)
            if reader is not None and self._readers_signals(reader) > 1:
                # A pin fed by several wires (a design node's multi input):
                # only the wire tapped goes, so its source is named too.
                act = menu.addAction("Remove Connection",
                                     lambda: self.actionRequested.emit("remove_wire_from", f"{sig}>{reader}"))
            else:
                act = menu.addAction("Remove Connection", lambda: self.actionRequested.emit("remove_wire", reader))
            act.setEnabled(reader is not None and not self._graph.signals[sig].live_only)
            if reader is not None:
                self._hint(act, "remove_wire", reader)
            act = menu.addAction(f"Remove signal {sig}", lambda: self.actionRequested.emit("remove_signal", sig))
            act.setEnabled(not self._graph.signals[sig].live_only)
            self._hint(act, "remove_signal", sig)
            menu.addSeparator()
            menu.addAction("Go To Source Node", lambda: self.go_to_pin_node(self._source(sig)))
            act = menu.addAction("Go To Target Node", lambda: self.go_to_pin_node(reader))
            act.setEnabled(reader is not None)
        elif note is not None:
            menu.addAction("Edit note…", lambda: self._edit_box("notes", note))
            menu.addAction("Delete note", lambda: self._remove_box("notes", note))
        elif group is not None:
            self.select("group", str(group))
            menu.addAction("Rename group…", lambda: self._edit_box("groups", group))
            colors = menu.addMenu("Colour")
            colors.setStyleSheet(MENU_STYLE)
            for i, (label, hex_color) in enumerate(HAL_GROUP_COLORS):
                pix = QPixmap(14, 14)
                pix.fill(QColor(hex_color))
                colors.addAction(QIcon(pix), label, lambda c=i: self.set_group_color(group, c))
            menu.addAction("Fit to its nodes", lambda: self.fit_group(group))
            menu.addAction("Select its nodes", lambda: self.select_group_nodes(group))
            menu.addSeparator()
            menu.addAction("Ungroup (keep the nodes)", lambda: self._remove_box("groups", group))
        else:
            if self._inside is not None:
                menu.addAction("‹ Leave the container", self.leave_container)
                menu.addSeparator()
            self._fill_add_menu(menu, scene)
        style_menu(menu).popup(self.mapToGlobal(pos.toPoint()))

    def _wire_drop_menu(self, pin_name, start_px, pos):
        """A wire from `pin_name` dropped on empty graph at `pos`: a menu of
        the nodes that can take it (a Monitor, then _wire_drop_entries);
        the one picked is added there, wired (addWiredRequested). The dashed
        wire stays drawn while the menu is open."""
        pin = self._graph.pins.get(pin_name)
        if pin is None:
            return None
        scene = self._to_scene(pos)
        x, y = scene.x(), scene.y()
        # From an output the wire needs an input, and the new node sits
        # right of the drop; from an input it needs an output, node left.
        want = "in" if pin.dir != "in" else "out"
        node_x = x if want == "in" else x - 200
        node_y = y - 24
        menu = QMenu(self)
        menu.setStyleSheet(MENU_STYLE)
        menu.setToolTipsVisible(True)
        menu.addSection(f"Add a node wired to {pin.short}")
        if self.MONITORS and (pin.signal is not None or pin.dir != "in"):
            act = menu.addAction("Monitor", lambda: self.monitorRequested.emit(pin_name, -1, x, y - _TITLE_H / 2))
            act.setToolTip("A Monitor card with this pin's value and its last 15 s; it takes the pin's "
                           "type (a lamp for a bit, a number and a line otherwise)."
                           + ("" if pin.signal else "\nThe pin goes on a signal of its own (net)."))
        self._wire_drop_entries(menu, pin, want, node_x, node_y)
        self._pending_wire = (pin_name, start_px, scene)
        menu.aboutToHide.connect(self._drop_menu_closed)
        self._drop_menu = menu
        style_menu(menu).popup(self.mapToGlobal(pos.toPoint()))
        self.update()
        return menu

    def _pin_menu_entries(self, menu, pin):
        """More entries in a pin's right-click menu (after Clear value). None
        here; a graph adds its own (the Design nodes: Add to User Data)."""

    def pin_choices(self, pin):
        """The values input `pin` can take, when it is a list to pick from
        (a design node's option): a double tap, or a drag off the pin, opens
        it as a menu. () here: HAL values are typed."""
        return ()

    def _choice_menu(self, pin_name, pos):
        """The choices of `pin_name` as a menu at `pos` (widget pixels), the
        current one checked; the one picked is emitted as valueEdited."""
        pin = self._graph.pins.get(pin_name)
        choices = self.pin_choices(pin) if pin is not None else ()
        if not choices:
            return None
        menu = QMenu(self)
        menu.setStyleSheet(MENU_STYLE)
        menu.addSection(pin.short)
        for choice in choices:
            act = menu.addAction(str(choice))
            act.setCheckable(True)
            act.setChecked(str(choice) == (pin.value or ""))
            act.triggered.connect(lambda _c=False, value=choice: self.valueEdited.emit(pin_name, str(value)))
        self._choices_menu = menu
        style_menu(menu).popup(self.mapToGlobal(pos.toPoint()))
        return menu

    def _wire_drop_entries(self, menu, pin, want, node_x, node_y):
        """The wire-drop menu's nodes for `pin` (the new node needs a pin
        of direction `want`, "in" or "out"), added at node_x, node_y. None
        here; a graph with a catalog of nodes adds them."""

    def _drop_menu_closed(self):
        self._pending_wire = None
        self.update()

    def _fill_add_menu(self, menu, scene):
        x, y = scene.x(), scene.y()
        search = QLineEdit()
        search.setPlaceholderText("Type to search")
        search.setMinimumHeight(32)
        search_action = QWidgetAction(menu)
        search_action.setDefaultWidget(search)
        menu.addAction(search_action)
        normal = self._add_menu_entries(menu, x, y)
        if self.MONITORS:
            normal.append(menu.addAction(menu_icon("glyph:ui"), "New Monitor", lambda: self.add_monitor("", scene)))
            lamps = menu.addMenu(menu_icon("homed.svg"), "New Lamp")
            lamps.setStyleSheet(MENU_STYLE)
            for color in node_graph.LAMP_COLORS:
                lamps.addAction(QIcon(node_icon("homed.svg", HAL_LAMP_COLORS.get(color, TEXT_COLOR))),
                                f"{color.title()} lamp", lambda c=color: self.add_monitor("", scene, lamp=c))
            normal.append(lamps.menuAction())
        normal += [menu.addSeparator(),
                   menu.addAction(menu_icon("add.svg"), "New Empty Group", lambda: self.new_group(scene))]
        group_selected = menu.addAction(menu_icon("folder.svg"), f"Group selected ({len(self._multi)})\tCtrl+G",
                                        self.group_selection)
        group_selected.setEnabled(bool(self._multi))
        normal += [group_selected,
                   menu.addAction(menu_icon("edit.svg"), "New Note\tCtrl+/", lambda: self.new_note(scene)),
                   menu.addSeparator(),
                   menu.addAction(menu_icon("drawings.svg"), "Arrange", self.auto_arrange),
                   menu.addAction(menu_icon("folder.svg"), "Arrange in groups", self.arrange_in_groups),
                   menu.addAction(menu_icon("fit.svg"), "Fit view", self.fit)]
        results = []

        def filter_(text):
            for act in results:
                menu.removeAction(act)
            results.clear()
            for act in normal:
                act.setVisible(not text.strip())
            if not text.strip():
                return
            results.extend(self._search_entries(menu, text, x, y))
            del results[_SEARCH_RESULTS:]
            for act in results:
                menu.addAction(act)

        def first():
            if results:
                results[0].trigger()
                menu.close()

        search.textChanged.connect(filter_)
        search.returnPressed.connect(first)
        QTimer.singleShot(0, search.setFocus)

    def _add_menu_entries(self, menu, x, y):
        """The Add menu's entries of this graph's own nodes (added at scene
        x, y), put after the search box: the actions to hide while a
        search shows its results. None here."""
        return []

    def _search_entries(self, menu, text, x, y):
        """QActions for the Add menu's search `text`: the nodes that match,
        added at scene x, y. None here."""
        return []

    # -- painting -------------------------------------------------------------

    def paintEvent(self, event):
        # Two layers: the graph, painted into a cached picture only when it
        # changes (40-75 ms on the Pi with the machine's HAL), and the live
        # layer over it (moving wires, values, Monitor nodes), a few ms, so
        # live values and the wire animation don't load the UI.
        ratio = self.devicePixelRatioF()
        size = self.size() * ratio
        if self._static is None or self._static.size() != size:
            picture = QPixmap(size)
            picture.setDevicePixelRatio(ratio)
            picture.fill(QColor(APP_BG))
            static = QPainter(picture)
            self._paint_graph(static)
            static.end()
            self._static = picture
        painter = QPainter(self)
        # Only the area asked for: the live layer's own repaints are the rows
        # and wires that changed, so the rest is skipped, not just clipped.
        area = event.rect()
        painter.drawPixmap(area, self._static, QRectF(area.x() * ratio, area.y() * ratio,
                                                       area.width() * ratio, area.height() * ratio).toRect())
        self._paint_live(painter, QRectF(self._to_scene(QPointF(area.topLeft())),
                                         self._to_scene(QPointF(area.bottomRight()) + QPointF(1, 1))))
        painter.end()

    def _paint_graph(self, painter):
        # Every change of the groups (menus, Ctrl+G, a new layout) repaints.
        self._sync_groups_button()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor(APP_BG))
        if self._grid_btn.isChecked():
            self._draw_grid(painter)
        painter.save()
        painter.translate(self._pan)
        painter.scale(self._zoom, self._zoom)
        if self._inside is None:
            for i, group in enumerate(self._layout["groups"]):
                self._draw_group(painter, group, self._selected == ("group", str(i)))
            for i, note in enumerate(self._layout["notes"]):
                self._draw_note(painter, note, self._selected == ("note", str(i)))
        self._draw_wires(painter)
        # Selected cards last, so an overlapping card never hides them.
        chosen = [c for c in self._geometry
                  if c in self._multi or self._selected == ("node", node_graph.card_node(c))]
        for name in [c for c in self._geometry if c not in chosen] + chosen:
            self._draw_node(painter, name)
        if self._band is not None:
            fill = QColor(HAL_SELECTED_COLOR)
            fill.setAlphaF(0.12)
            painter.setBrush(fill)
            painter.setPen(QPen(QColor(HAL_SELECTED_COLOR), 1.5 / self._zoom, Qt.DashLine))
            painter.drawRect(self._band)
        drawing = None
        if self._press and self._press["what"] == "pin" and self._wire_end is not None:
            drawing = (self._press["name"], self._press["from"], self._wire_end)
        elif self._pending_wire is not None:
            drawing = self._pending_wire         # kept while its drop menu is open
        if drawing is not None and drawing[0] in self._graph.pins:
            copy = self._nearest_copy(drawing[0], self._to_scene(drawing[1]))
            start = copy[0] if copy else None
            if start is not None:
                pin = self._graph.pins[drawing[0]]
                painter.setPen(QPen(self.type_color(pin.type), 2.0 / max(self._zoom, 0.5), Qt.DashLine))
                painter.setBrush(Qt.NoBrush)
                painter.drawPath(self._wire_path(start, drawing[2], self._pin_side(pin.name), 0))
        painter.restore()
        self._draw_crumb(painter)
        self._draw_info(painter)
        self._draw_map(painter)
        if not self._graph.nodes:
            painter.setPen(QColor(TEXT_MUTED))
            painter.setFont(self._font)
            painter.drawText(self.rect(), Qt.AlignCenter,
                             "No HAL here yet.\nOpen a HAL file, or right-click (hold a finger) to add a node.")

    # -- map -------------------------------------------------------------------

    def _map_rect(self):
        return QRectF(self.width() - _MAP_W - 10, self.height() - _MAP_H - 10, _MAP_W, _MAP_H)

    def _map_transform(self):
        """(scene bounds, scale, offset px) of the map, or None when it is
        hidden or there is nothing to show."""
        if not self._map_btn.isChecked() or not self._geometry or self.width() < 2 * _MAP_W:
            return None
        bounds = self._bounds().adjusted(-40, -40, 40, 40)
        box = self._map_rect().adjusted(6, 6, -6, -6)
        scale = min(box.width() / bounds.width(), box.height() / bounds.height())
        offset = QPointF(box.center().x() - bounds.center().x() * scale,
                         box.center().y() - bounds.center().y() * scale)
        return bounds, scale, offset

    def _map_jump(self, pos):
        """Centre the view on the scene point under `pos` on the map."""
        t = self._map_transform()
        if t is None:
            return
        _bounds, scale, offset = t
        scene = QPointF((pos.x() - offset.x()) / scale, (pos.y() - offset.y()) / scale)
        self._pan = QPointF(self.width() / 2 - scene.x() * self._zoom, self.height() / 2 - scene.y() * self._zoom)
        self.update()

    def _draw_map(self, painter):
        t = self._map_transform()
        if t is None:
            return
        _bounds, scale, offset = t
        frame = self._map_rect()
        fill = QColor(PANEL_BG)
        fill.setAlphaF(0.88)
        painter.setPen(QPen(QColor(BORDER), 1.0))
        painter.setBrush(fill)
        painter.drawRoundedRect(frame, 8, 8)
        painter.save()
        painter.setClipRect(frame.adjusted(2, 2, -2, -2))

        def to_map(rect):
            return QRectF(rect.x() * scale + offset.x(), rect.y() * scale + offset.y(),
                          max(2.0, rect.width() * scale), max(2.0, rect.height() * scale))
        painter.setPen(Qt.NoPen)
        for group in self._layout["groups"] if self._inside is None else ():
            color = QColor(HAL_GROUP_COLORS[group.get("color", 0) % len(HAL_GROUP_COLORS)][1])
            color.setAlphaF(0.18)
            painter.setBrush(color)
            painter.drawRect(to_map(QRectF(group["x"], group["y"], group["w"], group["h"])))
        for card, (rect, _pins) in self._geometry.items():
            node = self._graph.nodes.get(node_graph.card_node(card))
            chosen = card in self._multi or (node is not None and self._selected == ("node", node.name))
            color = QColor(HAL_SELECTED_COLOR) if chosen else \
                self.type_color(self._node_type(node)) if node is not None else QColor(HAL_CONTAINER_COLOR)
            color.setAlphaF(1.0 if chosen else 0.55)
            painter.setBrush(color)
            painter.drawRect(to_map(rect))
        # The part of the graph in view.
        view = QRectF(self._to_scene(QPointF(0, 0)), self._to_scene(QPointF(self.width(), self.height())))
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(TEXT_COLOR), 1.2))
        painter.drawRect(to_map(view))
        painter.restore()

    def set_file_labels(self, labels):
        """The names of the document's files, for the details box."""
        self._file_labels = list(labels)

    def info_lines(self):
        """[(label, value)] the details box shows for the selection."""
        if self._selected[0] == "container" and self._exists(*self._selected):
            index = int(self._selected[1])
            inputs, outputs = self.container_ports(index)
            members = sorted(self._members(index), key=node_graph.natural_key)
            shown = ", ".join(members[:4]) + (" …" if len(members) > 4 else "")
            return [("", "Container"), ("Name", self._containers()[index]["title"]),
                    ("Nodes", f"{len(members)}: {shown}"), ("Inputs", str(len(inputs))),
                    ("Outputs", str(len(outputs))), ("", "Double-tap it to go inside.")]
        names = self.selected_nodes()
        if not names and self._selected[0] == "node" and self._selected[1] in self._graph.nodes:
            names = [self._selected[1]]
        if not names:
            return []
        lines = [("", f"{len(names)} node(s)")]
        if len(names) > 1:
            shown = ", ".join(self._graph.nodes[n].title for n in names[:4] if n in self._graph.nodes)
            return lines + [("Nodes", shown + (" …" if len(names) > 4 else ""))]
        node = self._graph.nodes.get(names[0])
        if node is None:
            return []
        lines += [("Name", node.title), ("Is", self.node_description(node)),
                  ("Family", self.node_family(node)[1])]
        if node.thread:
            lines.append(("Thread", node.thread))
        labels = getattr(self, "_file_labels", [])
        if node.file is not None and node.file < len(labels):
            lines.append(("File", labels[node.file]))
        left, right = self._sides(node)
        wired = sum(1 for p in node.pins.values() if p.signal is not None)
        lines.append(("Pins", f"{len(left)} in, {len(right)} out shown, {wired} wired"))
        hidden = len(node.pins) - len(left) - len(right)
        if hidden:
            lines.append(("Hidden", f"{hidden} unused pins"))
        if self.instance_count(node.name):
            lines.append(("Instances", str(self.instance_count(node.name))))
        if node.name in self._split():
            lines.append(("Split", "inputs and outputs cards"))
        return lines

    def _info_rect(self, lines=None):
        """The details box at the bottom left, or None when nothing shows
        (View ▾ › Details off, or nothing selected)."""
        if not self._details_btn.isChecked():
            return None
        lines = self.info_lines() if lines is None else lines
        if not lines:
            return None
        row = QFontMetricsF(self._font).height() + 3
        return QRectF(10, self.height() - 16 - row * len(lines), _INFO_W, row * len(lines) + 8)

    def _overlay_clip(self):
        """The widget less the boxes drawn over the graph (map, details,
        container bar): the live layer stays under them, as the graph does."""
        region = QRegion(self.rect())
        boxes = [self._crumb_rect(), self._info_rect()]
        if self._map_transform() is not None:
            boxes.append(self._map_rect())
        for box in boxes:
            if box is not None:
                region -= QRegion(box.toAlignedRect().adjusted(-1, -1, 1, 1))
        return region

    def _draw_info(self, painter):
        """The selected node's details, in a box at the bottom left."""
        if not self._details_btn.isChecked():
            return
        lines = self.info_lines()
        if not lines:
            return
        metrics = QFontMetricsF(self._font)
        row = metrics.height() + 3
        box = self._info_rect(lines)
        fill = QColor(PANEL_BG)
        fill.setAlphaF(0.92)
        painter.setPen(QPen(QColor(BORDER), 1.0))
        painter.setBrush(fill)
        painter.drawRoundedRect(box, 8, 8)
        painter.setFont(self._font)
        for i, (label, value) in enumerate(lines):
            y = box.y() + 4 + i * row
            painter.setPen(QColor(TEXT_MUTED))
            painter.drawText(QRectF(box.x() + 10, y, 72, row), Qt.AlignVCenter | Qt.AlignLeft, label or value)
            if label:
                painter.setPen(QColor(TEXT_COLOR))
                painter.drawText(QRectF(box.x() + 84, y, box.width() - 92, row), Qt.AlignVCenter | Qt.AlignLeft,
                                 metrics.elidedText(value, Qt.ElideRight, box.width() - 92))

    def _draw_grid(self, painter):
        """Grid lines every snap step (zoomed far out every 2nd, 4th...
        so they stay apart), and stronger lines every _GRID_MAJOR steps.
        Painted every frame (a drag repaints at mouse rate, slow on the
        Pi's software raster), so: opaque colours pre-mixed with the
        background instead of alpha blending, one drawLines call per
        colour, and the lines kept until the view pans, zooms or resizes."""
        key = (self._pan.x(), self._pan.y(), self._zoom, self.width(), self.height())
        if self._grid_cache is None or self._grid_cache[0] != key:
            self._grid_cache = (key, self._grid_lines())
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, False)
        for pen, lines in self._grid_cache[1]:
            painter.setPen(pen)
            painter.drawLines(lines)
        painter.restore()

    def _grid_lines(self):
        major = _GRID * _GRID_MAJOR
        origin = self._to_scene(QPointF(0, 0))
        span = (origin.x(), origin.x() + self.width() / self._zoom,
                origin.y(), origin.y() + self.height() / self._zoom)
        background = QColor(APP_BG)
        out = []
        for step, color, opacity, skip_major in ((_GRID, GRID_MINOR_COLOR, HAL_GRID_MINOR_OPACITY, True),
                                                 (major, GRID_MAJOR_COLOR, HAL_GRID_MAJOR_OPACITY, False)):
            while step * self._zoom < 12:
                step *= 2
            line = QColor(color)
            mixed = QColor.fromRgbF(*(background.getRgbF()[i] * (1 - opacity) + line.getRgbF()[i] * opacity
                                      for i in range(3)))
            lines = []
            for lo, hi, vertical in ((span[0], span[1], True), (span[2], span[3], False)):
                for k in range(math.floor(lo / step), math.ceil(hi / step) + 1):
                    v = k * step
                    if skip_major and abs(v / major - round(v / major)) < 1e-6:
                        continue
                    if vertical:
                        x = round(v * self._zoom + self._pan.x()) + 0.5
                        lines.append(QLineF(x, 0, x, self.height()))
                    else:
                        y = round(v * self._zoom + self._pan.y()) + 0.5
                        lines.append(QLineF(0, y, self.width(), y))
            out.append((QPen(mixed, 1.0), lines))
        return out

    def _draw_group(self, painter, group, selected):
        rect = QRectF(group["x"], group["y"], group["w"], group["h"])
        color = QColor(HAL_GROUP_COLORS[group.get("color", 0) % len(HAL_GROUP_COLORS)][1])
        fill = QColor(color)
        fill.setAlphaF(HAL_GROUP_OPACITY)
        painter.setBrush(fill)
        painter.setPen(QPen(QColor(HAL_SELECTED_COLOR) if selected else color, 2.4 if selected else 1.2))
        painter.drawRoundedRect(rect, 10, 10)
        strip = QPainterPath()
        strip.setFillRule(Qt.WindingFill)
        top = QRectF(rect.x(), rect.y(), rect.width(), _GROUP_TITLE_H)
        strip.addRoundedRect(top, 10, 10)
        strip.addRect(QRectF(top.x(), top.y() + _GROUP_TITLE_H / 2, top.width(), _GROUP_TITLE_H / 2))
        title_fill = QColor(color)
        title_fill.setAlphaF(HAL_GROUP_TITLE_OPACITY)
        painter.fillPath(strip, title_fill)
        painter.setFont(self._group_font)
        painter.setPen(QColor(TEXT_STRONG))
        painter.drawText(QRectF(rect.x() + 12, rect.y(), rect.width() - 24, _GROUP_TITLE_H),
                         Qt.AlignVCenter | Qt.AlignLeft, group["title"])
        self._draw_resize_grip(painter, rect)

    def _draw_note(self, painter, note, selected):
        rect = QRectF(note["x"], note["y"], note["w"], note["h"])
        fill = QColor(HAL_NOTE_COLOR)
        fill.setAlphaF(HAL_NOTE_OPACITY)
        painter.setBrush(fill)
        painter.setPen(QPen(QColor(HAL_SELECTED_COLOR if selected else HAL_NOTE_COLOR), 2.0 if selected else 1.0))
        painter.drawRoundedRect(rect, 6, 6)
        painter.setFont(self._font)
        painter.setPen(QColor(TEXT_COLOR))
        painter.drawText(rect.adjusted(10, 8, -10, -8), Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignTop, note["text"])
        self._draw_resize_grip(painter, rect)

    def _draw_resize_grip(self, painter, rect):
        painter.setPen(QPen(QColor(TEXT_MUTED), 1.2))
        for i in (4, 9, 14):
            painter.drawLine(QPointF(rect.right() - i, rect.bottom() - 2), QPointF(rect.right() - 2, rect.bottom() - i))

    def _wire_live(self, sig):
        """True / False for a bit signal's live value, None otherwise."""
        signal = self._graph.signals.get(sig)
        if signal is None or signal.type != "bit" or signal.value is None:
            return None
        return str(signal.value).upper() in ("TRUE", "1")

    # -- live layer: moving wires, values, Monitor nodes ----------------------------

    def _paint_live(self, painter, view):
        flowing = self.flowing()
        monitors = self._layout.get("monitors", []) if self._inside is None else []
        values = bool(self._live) and self._zoom >= _VALUE_ZOOM
        if not (flowing or monitors or values):
            return
        painter.setRenderHint(QPainter.Antialiasing)
        painter.save()
        painter.setClipRegion(self._overlay_clip())
        painter.translate(self._pan)
        painter.scale(self._zoom, self._zoom)
        for sig, _reader, path in self._route_cache:
            if sig in flowing and sig in self._graph.signals and path.boundingRect().adjusted(-4, -4, 4, 4).intersects(view):
                self._draw_flow(painter, path, sig)
        if values:
            self._draw_pin_values(painter, view, flowing)
        for index, monitor in enumerate(monitors):
            self._draw_monitor(painter, index, monitor, flowing, view)
        painter.restore()

    def _draw_flow(self, painter, path, sig):
        """Dashes running along a wire from its writer to its readers,
        fading out once the value stops changing."""
        age = time.monotonic() - self._changed_at.get(sig, 0.0)
        fade = 1.0 if age < _FLOW_S * 0.6 else max(0.0, 1.0 - (age - _FLOW_S * 0.6) / (_FLOW_S * 0.4))
        color = QColor(HAL_FLOW_COLOR)
        color.setAlphaF(0.95 * fade)
        pen = QPen(color, 2.4)
        pen.setCapStyle(Qt.FlatCap)
        pen.setDashPattern(list(_FLOW_DASH))
        # Qt starts the pattern `offset` units in: counting down moves the
        # dashes forward along the path (writer -> reader).
        period = sum(_FLOW_DASH)
        pen.setDashOffset(period - self._flow_phase % period)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(path)

    def _draw_pin_values(self, painter, view, flowing):
        """Each pin's live value beside its name (an input's after
        it, an output's before it, inside the card): on dark blue, and on
        white while it changes. Each box
        is drawn once into a small picture (_value_box) and copied after:
        drawing them all each frame was ~9 ms on the Pi with 60 on screen."""
        for card, (rect, pins) in self._geometry.items():
            if not rect.intersects(view) or card in (node_graph.PORTS_IN, node_graph.PORTS_OUT) \
                    or node_graph.container_index(card) is not None:
                continue
            node = self._graph.nodes.get(node_graph.card_node(card))
            if node is None:
                continue
            for short, point in pins.items():
                pin = node.pins.get(short)
                if pin is None:
                    continue
                # A wired pin: its signal's value (fast reads, Run); an
                # unwired one: the running HAL's (the last full read).
                text = self._live.get(pin.signal) if pin.signal else (pin.live if self._value_room else None)
                if text is None:
                    continue
                if node.kind != "comp":
                    # Input / Output: its type beside the live (or Run) value,
                    # not the file's value, which a run does not change.
                    name_w = self._metrics.horizontalAdvance(self._io_label(pin))
                else:
                    name_w = self._name_widths.get(pin.name)
                    if name_w is None:
                        name_w = self._name_widths[pin.name] = self._metrics.horizontalAdvance(self._label(pin))
                picture, width = self._value_box(text, pin.signal in flowing)
                if pin.dir == "out":
                    box = QRectF(point.x() - _PAD - 8 - name_w - width, point.y() - 8, width, 16)
                else:
                    box = QRectF(point.x() + _PAD + 8 + name_w, point.y() - 8, width, 16)
                if box.intersects(view):
                    painter.drawPixmap(box, picture, QRectF(picture.rect()))

    @staticmethod
    def _io_label(pin):
        """An Input / Output card's pin text while a value box follows it."""
        return pin.type or "value"

    def _value_box(self, text, changing):
        """(picture, scene width) of a value box, made once per text,
        state (changing or not) and zoom (at the screen's own pixels, so it
        stays sharp)."""
        key = (text, changing, round(self._zoom, 3))
        hit = self._value_boxes.get(key)
        if hit is not None:
            return hit
        if len(self._value_boxes) > 3000:
            self._value_boxes.clear()      # a counting value: keep it bounded
        small = QFontMetricsF(self._small_font)
        width = min(_VALUE_W - 6, small.horizontalAdvance(text) + 10)
        scale = self._zoom * self.devicePixelRatioF()
        picture = QPixmap(max(1, math.ceil(width * scale)), max(1, math.ceil(16 * scale)))
        picture.fill(Qt.transparent)
        p = QPainter(picture)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(scale, scale)
        box = QRectF(0.5, 0.5, width - 1, 15)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(HAL_VALUE_CHANGED_BG if changing else HAL_VALUE_BG))
        p.drawRoundedRect(box, 4, 4)
        p.setFont(self._small_font)
        p.setPen(QColor(HAL_VALUE_CHANGED_TEXT if changing else HAL_VALUE_TEXT))
        p.drawText(box.adjusted(4, 0, -4, 0), Qt.AlignCenter, small.elidedText(text, Qt.ElideRight, width - 8))
        p.end()
        self._value_boxes[key] = (picture, width)
        return picture, width

    def _monitor_rect(self, monitor):
        if monitor.get("lamp"):
            return QRectF(monitor["x"], monitor["y"], _LAMP_W, _LAMP_H)
        return QRectF(monitor["x"], monitor["y"], _MONITOR_W, _MONITOR_H)

    def _monitor_at(self, scene):
        if self._inside is not None:
            return None
        monitors = self._layout.get("monitors", [])
        for i in range(len(monitors) - 1, -1, -1):
            if self._monitor_rect(monitors[i]).contains(scene):
                return i
        return None

    def _draw_monitor(self, painter, index, monitor, flowing, view):
        sig = monitor["signal"]
        rect = self._monitor_rect(monitor)
        signal = self._graph.signals.get(sig)
        dot = QPointF(rect.x(), rect.y() + _TITLE_H / 2)
        # Its wire, from the signal's writer (animated as the others).
        source = self._source(sig) if signal is not None else None
        copy = self._nearest_copy(source, dot) if source else None
        if copy is not None:
            path = self._wire_path(copy[0], dot, self._pin_side(source), -1)
            painter.setPen(QPen(self.type_color(signal.type), 2.0, Qt.DashLine))
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(path)
            if sig in flowing:
                self._draw_flow(painter, path, sig)
        if not rect.adjusted(-20, -20, 20, 20).intersects(view):
            return
        selected = self._selected == ("monitor", str(index))
        if monitor.get("lamp"):
            self._draw_lamp(painter, monitor, rect, signal, dot, selected)
            return
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(PANEL_BG))
        painter.drawRoundedRect(rect, 8, 8)
        tint = QColor(HAL_MONITOR_COLOR)
        tint.setAlphaF(0.3)
        self._draw_title_bar(painter, rect, tint)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(HAL_SELECTED_COLOR) if selected else QColor(HAL_MONITOR_COLOR),
                            3.0 if selected else 1.6))
        painter.drawRoundedRect(rect, 8, 8)
        kind = signal.type if signal is not None else None
        self.draw_marker(painter, kind, dot, _DOT_R, False, PANEL_BG, QPen(self.type_color(kind), 1.6))
        painter.setFont(self._title_font)
        painter.setPen(QColor(TEXT_STRONG))
        title = QRectF(rect.x() + 12, rect.y(), rect.width() - 20, _TITLE_H)
        painter.drawText(title, Qt.AlignVCenter | Qt.AlignLeft,
                         self._title_metrics.elidedText(f"Monitor · {sig}" if sig else "Monitor",
                                                        Qt.ElideRight, title.width()))
        body = rect.adjusted(12, _TITLE_H + 4, -12, -8)
        if signal is None:
            painter.setFont(self._font)
            painter.setPen(QColor(TEXT_MUTED))
            painter.drawText(body, Qt.AlignCenter | Qt.TextWordWrap,
                             "Signal not in this HAL" if sig else "Drag a wire here from an output")
            return
        text = self._live.get(sig, self._values.get(sig))
        value_box = QRectF(body.x(), body.y(), body.width(), 30)
        x = value_box.x()
        if kind == "bit" and text is not None:
            on = self._number(text) == 1.0
            painter.setPen(QPen(QColor(BORDER), 1.0))
            painter.setBrush(QColor(HAL_BIT_ON_COLOR if on else HAL_BIT_OFF_COLOR))
            painter.drawEllipse(QPointF(x + 9, value_box.center().y()), 8, 8)
            x += 26
        painter.setFont(self._monitor_font)
        painter.setPen(QColor(TEXT_STRONG) if text is not None else QColor(TEXT_MUTED))
        painter.drawText(QRectF(x, value_box.y(), value_box.right() - x, value_box.height()),
                         Qt.AlignVCenter | Qt.AlignLeft, text if text is not None else "—")
        if text is None:
            painter.setFont(self._small_font)
            painter.drawText(QRectF(body.x(), value_box.bottom(), body.width(), 20), Qt.AlignLeft,
                             "No value: Live values off, or no running HAL")
            return
        self._draw_trace(painter, QRectF(body.x(), value_box.bottom() + 6, body.width(),
                                         body.bottom() - value_box.bottom() - 6), sig, kind)

    def _draw_lamp(self, painter, monitor, rect, signal, dot, selected):
        """A Lamp node: the signal's name and one big light in the lamp's
        colour, lit while the value is on (not 0), dark otherwise or with
        no value."""
        sig = monitor["signal"]
        lit_color = QColor(HAL_LAMP_COLORS.get(monitor["lamp"], HAL_BIT_ON_COLOR))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(PANEL_BG))
        painter.drawRoundedRect(rect, 8, 8)
        tint = QColor(lit_color)
        tint.setAlphaF(0.25)
        self._draw_title_bar(painter, rect, tint)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(HAL_SELECTED_COLOR) if selected else lit_color, 3.0 if selected else 1.6))
        painter.drawRoundedRect(rect, 8, 8)
        kind = signal.type if signal is not None else None
        self.draw_marker(painter, kind, dot, _DOT_R, False, PANEL_BG, QPen(self.type_color(kind), 1.6))
        painter.setFont(self._title_font)
        painter.setPen(QColor(TEXT_STRONG))
        title = QRectF(rect.x() + 12, rect.y(), rect.width() - 20, _TITLE_H)
        painter.drawText(title, Qt.AlignVCenter | Qt.AlignLeft,
                         self._title_metrics.elidedText(sig or "Lamp", Qt.ElideRight, title.width()))
        text = self._live.get(sig, self._values.get(sig)) if signal is not None else None
        number = self._number(text) if text is not None else None
        lit = number is not None and number != 0.0
        centre = QPointF(rect.center().x(), rect.y() + _TITLE_H + (rect.height() - _TITLE_H) / 2)
        if lit:
            # A soft halo, so a lit lamp reads from across the graph.
            halo = QColor(lit_color)
            for grow, alpha in ((14.0, 0.12), (8.0, 0.22)):
                halo.setAlphaF(alpha)
                painter.setPen(Qt.NoPen)
                painter.setBrush(halo)
                painter.drawEllipse(centre, _LAMP_R + grow, _LAMP_R + grow)
        painter.setPen(QPen(QColor(BORDER), 2.0))
        painter.setBrush(lit_color if lit else lit_color.darker(420))
        painter.drawEllipse(centre, _LAMP_R, _LAMP_R)
        if signal is None or text is None:
            painter.setFont(self._small_font)
            painter.setPen(QColor(TEXT_MUTED))
            painter.drawText(QRectF(rect.x() + 6, rect.bottom() - 22, rect.width() - 12, 18), Qt.AlignCenter,
                             "No signal" if signal is None else "No value")

    def set_monitor_lamp(self, index, color):
        """Show Monitor `index` as a Lamp of `color` (node_graph.LAMP_COLORS),
        or as a value card again with None."""
        monitors = self._layout.get("monitors", [])
        if not 0 <= index < len(monitors) or (color is not None and color not in node_graph.LAMP_COLORS):
            return
        if color is None:
            monitors[index].pop("lamp", None)
        else:
            monitors[index]["lamp"] = color
        self.select("monitor", str(index))
        self.layoutChanged.emit()

    def _draw_trace(self, painter, area, sig, kind):
        """The last reads as a line (a step line for a bit), scaled to
        their own range, with that range at the side."""
        history = list(self._history.get(sig, ()))
        line = QColor(BORDER)
        painter.setPen(QPen(line, 1.0))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(area)
        if len(history) < 2:
            return
        low, high = min(history), max(history)
        span = high - low or 1.0
        step = area.width() / (_HISTORY - 1)
        x0 = area.right() - step * (len(history) - 1)
        points = []
        for i, value in enumerate(history):
            y = area.bottom() - 2 - (value - low) / span * (area.height() - 4) if high > low else area.center().y()
            x = x0 + i * step
            if kind == "bit" and points:
                points.append(QPointF(x, points[-1].y()))
            points.append(QPointF(x, y))
        painter.setPen(QPen(self.type_color(kind), 1.6))
        painter.drawPolyline(points)

    def add_monitor(self, sig, at=None, lamp=None):
        """A Monitor node on signal `sig` (only a drawing: HAL is
        unchanged), by its writer unless `at` (scene) is given; a Lamp of
        colour `lamp` (node_graph.LAMP_COLORS) when it is given."""
        if lamp is not None and lamp not in node_graph.LAMP_COLORS:
            return
        monitors = self._layout.setdefault("monitors", [])
        if (sig and sig not in self._graph.signals) or len(monitors) >= node_graph.MAX_MONITORS:
            return      # "": a Monitor to connect (drop a wire from a pin on it)
        if at is None:
            source = self._source(sig)
            copy = self._copies(source)[0] if source and self._copies(source) else None
            at = QPointF(copy[0].x() + 60, copy[0].y() + 30) if copy else self._view_centre()
        x, y = at.x(), at.y()
        if self._snap_btn.isChecked():
            x, y = round(x / _GRID) * _GRID, round(y / _GRID) * _GRID
        monitors.append({"x": float(x), "y": float(y), "signal": sig})
        if lamp is not None:
            monitors[-1]["lamp"] = lamp
        self._history.pop(sig, None)
        self.select("monitor", str(len(monitors) - 1))
        self.layoutChanged.emit()

    def attach_monitor(self, index, sig):
        """Monitor `index` shows signal `sig` now (a wire from a pin
        dropped on it); its type (lamp, trace) follows the signal's."""
        monitors = self._layout.get("monitors", [])
        if not 0 <= index < len(monitors) or sig not in self._graph.signals:
            return
        monitors[index]["signal"] = sig
        self._history.pop(sig, None)
        self.select("monitor", str(index))
        self.layoutChanged.emit()

    def remove_monitor(self, index):
        monitors = self._layout.get("monitors", [])
        if 0 <= index < len(monitors):
            del monitors[index]
            self.select("", "")
            self.layoutChanged.emit()

    def _draw_wires(self, painter):
        labelled = set()     # a signal's name once, on its first wire
        self._label_rects = {}
        small = QFontMetricsF(self._small_font)
        # Kept for the live layer, which draws on these wires every frame.
        self._route_cache = self._routes()
        for sig, _reader, path in self._route_cache:
            signal = self._graph.signals[sig]
            color = QColor(self.wire_color(signal))
            width = 2.0
            live = self._wire_live(sig)
            if live is False:
                color.setAlphaF(0.45)
            elif live is True:
                width = 3.4
            if self._selected == ("signal", sig):
                painter.setPen(QPen(QColor(HAL_SELECTED_COLOR), width + 4))
                painter.drawPath(path)
            if sig in self._problems:
                painter.setPen(QPen(QColor(STATUS_HIGH), width + 3))
                painter.drawPath(path)
            pen = QPen(color, width)
            if signal.live_only:
                pen.setStyle(Qt.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(path)
            if self.WIRE_LABELS and self._zoom >= _LABEL_ZOOM and sig not in labelled:
                labelled.add(sig)
                middle = path.pointAtPercent(0.5)
                painter.setFont(self._small_font)
                painter.setPen(QColor(TEXT_MUTED))
                painter.drawText(QPointF(middle.x() + 4, middle.y() - 4), sig)
                self._label_rects[sig] = QRectF(middle.x() + 4, middle.y() - 4 - small.ascent(),
                                                small.horizontalAdvance(sig), small.height())
        # The rerouters, over their wires.
        for sig, points in self._layout.get("reroutes", {}).items():
            if sig not in self._graph.signals or self._boxed(sig):
                continue
            color = self.wire_color(self._graph.signals[sig])
            for i, (x, y) in enumerate(points):
                selected = self._selected == ("reroute", f"{sig}#{i}")
                painter.setPen(QPen(QColor(HAL_SELECTED_COLOR) if selected else QColor(PANEL_BG), 2.4 if selected else 1.5))
                painter.setBrush(color)
                painter.drawEllipse(QPointF(x, y), _REROUTE_R + (1.5 if selected else 0), _REROUTE_R + (1.5 if selected else 0))

    @staticmethod
    def _node_type(node):
        """The type a node's title line shows: its first output's, else its
        first pin's."""
        pins = list(node.pins.values())
        out = next((p.type for p in pins if p.dir == "out" and p.type), None)
        return out or next((p.type for p in pins if p.type), None)

    def _crumb_rect(self):
        """The 'HAL graph › container' bar at the top left while inside a
        container (a tap on it goes back out), else None."""
        if self._inside is None:
            return None
        width = QFontMetricsF(self._font).horizontalAdvance(self._crumb_text()) + 28
        return QRectF(10, 10, min(width, max(120.0, self.width() / 2)), 38)

    def _crumb_text(self):
        return f"‹  HAL graph   ›   {self._containers()[self._inside]['title']}"

    def _draw_crumb(self, painter):
        rect = self._crumb_rect()
        if rect is None:
            return
        fill = QColor(PANEL_BG)
        fill.setAlphaF(0.94)
        painter.setPen(QPen(QColor(HAL_CONTAINER_COLOR), 1.4))
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, 8, 8)
        painter.setFont(self._font)
        painter.setPen(QColor(TEXT_STRONG))
        painter.drawText(rect.adjusted(14, 0, -10, 0), Qt.AlignVCenter | Qt.AlignLeft,
                         QFontMetricsF(self._font).elidedText(self._crumb_text(), Qt.ElideRight, rect.width() - 24))

    def _draw_port_rows(self, painter, card, rect, pins, dots_right):
        """A container's or a port panel's ports: a dot in the type colour
        (filled when a wire crosses there) and the port's name."""
        painter.setFont(self._font)
        for key, point in pins.items():
            _key, label, kind, _pin = self._ports[card][key]
            selected = self._selected == ("pin", _pin)
            self.draw_marker(painter, kind, point, _DOT_R, key.startswith("s:"), PANEL_BG,
                             QPen(QColor(HAL_SELECTED_COLOR) if selected else self.type_color(kind), 1.6))
            painter.setPen(QColor(HAL_SELECTED_COLOR if selected else TEXT_COLOR))
            row = QRectF(rect.x() + _PAD, point.y() - _ROW_H / 2, rect.width() - 2 * _PAD - 4, _ROW_H)
            if dots_right(point):
                painter.drawText(row, Qt.AlignVCenter | Qt.AlignRight, label)
            else:
                painter.drawText(row.adjusted(4, 0, 0, 0), Qt.AlignVCenter | Qt.AlignLeft, label)

    def _draw_title_bar(self, painter, rect, tint):
        head = QPainterPath()
        head.setFillRule(Qt.WindingFill)
        head.addRoundedRect(QRectF(rect.x(), rect.y(), rect.width(), _TITLE_H), 8, 8)
        head.addRect(QRectF(rect.x(), rect.y() + _TITLE_H / 2, rect.width(), _TITLE_H / 2))
        painter.fillPath(head, QColor(BUTTON_HOVER))
        painter.fillPath(head, tint)

    def _draw_container(self, painter, card):
        index = node_graph.container_index(card)
        rect, pins = self._geometry[card]
        selected = card in self._multi or self._selected == ("container", str(index))
        color = QColor(HAL_CONTAINER_COLOR)
        tint = QColor(color)
        tint.setAlphaF(HAL_CONTAINER_HEADER_OPACITY)
        # A second card edge behind it: it holds several nodes.
        painter.setPen(QPen(color, 1.0))
        painter.setBrush(QColor(PANEL_BG))
        painter.drawRoundedRect(rect.translated(6, 6), 8, 8)
        painter.setPen(Qt.NoPen)
        painter.drawRoundedRect(rect, 8, 8)
        self._draw_title_bar(painter, rect, tint)
        painter.setPen(QPen(color, 1.6))
        painter.drawLine(QPointF(rect.x() + 1, rect.y() + _TITLE_H), QPointF(rect.right() - 1, rect.y() + _TITLE_H))
        painter.setBrush(Qt.NoBrush)
        if selected:
            glow = QColor(HAL_SELECTED_COLOR)
            glow.setAlphaF(HAL_SELECTED_GLOW_OPACITY)
            painter.setPen(QPen(glow, 6.0))
            painter.drawRoundedRect(rect.adjusted(-4, -4, 4, 4), 11, 11)
        painter.setPen(QPen(QColor(HAL_SELECTED_COLOR) if selected else color, 3.0 if selected else 1.4))
        painter.drawRoundedRect(rect, 8, 8)
        painter.drawPixmap(QRectF(rect.x() + 12, rect.y() + (_TITLE_H - _ICON) / 2, _ICON, _ICON),
                           node_icon("folder.svg", color.name()), QRectF(0, 0, 32, 32))
        left = 12 + _ICON + 8
        tag = f"container · {len(self._members(index))} nodes"
        tag_w = QFontMetricsF(self._small_font).horizontalAdvance(tag) + 8
        room = rect.width() - left - 12 - tag_w - _MENU_W
        painter.setFont(self._title_font)
        painter.setPen(QColor(TEXT_STRONG))
        painter.drawText(QRectF(rect.x() + left, rect.y(), room, _TITLE_H), Qt.AlignVCenter | Qt.AlignLeft,
                         self._title_metrics.elidedText(self._containers()[index]["title"], Qt.ElideRight, room))
        painter.setFont(self._small_font)
        painter.setPen(QColor(TEXT_MUTED))
        painter.drawText(QRectF(rect.x() + left, rect.y(), rect.width() - left - 12 - _MENU_W, _TITLE_H),
                         Qt.AlignVCenter | Qt.AlignRight, tag)
        button = self._menu_button(card)
        painter.setPen(QPen(QColor(TEXT_COLOR), 1.8, Qt.SolidLine, Qt.RoundCap))
        for i in (-1, 0, 1):
            y = button.center().y() + i * 4.5
            painter.drawLine(QPointF(button.x() + 5, y), QPointF(button.right() - 5, y))
        if not pins:
            painter.setFont(self._small_font)
            painter.setPen(QColor(TEXT_MUTED))
            painter.drawText(QRectF(rect.x(), rect.y() + _TITLE_H, rect.width(), _ROW_H), Qt.AlignCenter,
                             "no ports: ≡ to add some")
        self._draw_port_rows(painter, card, rect, pins, lambda p: p.x() > rect.center().x())

    def _draw_ports_panel(self, painter, card):
        rect, pins = self._geometry[card]
        color = QColor(HAL_CONTAINER_COLOR)
        fill = QColor(PANEL_BG)
        fill.setAlphaF(0.92)
        painter.setPen(QPen(color, 1.2))
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, 8, 8)
        tint = QColor(color)
        tint.setAlphaF(HAL_CONTAINER_HEADER_OPACITY)
        self._draw_title_bar(painter, rect, tint)
        painter.setFont(self._title_font)
        painter.setPen(QColor(TEXT_STRONG))
        painter.drawText(QRectF(rect.x() + 12, rect.y(), rect.width() - 24, _TITLE_H), Qt.AlignVCenter | Qt.AlignLeft,
                         "Inputs" if card == node_graph.PORTS_IN else "Outputs")
        if not pins:
            painter.setFont(self._small_font)
            painter.setPen(QColor(TEXT_MUTED))
            painter.drawText(QRectF(rect.x(), rect.y() + _TITLE_H, rect.width(), _ROW_H), Qt.AlignCenter, "none")
        self._draw_port_rows(painter, card, rect, pins, lambda _p: card == node_graph.PORTS_IN)

    def _draw_node(self, painter, card):
        if card in (node_graph.PORTS_IN, node_graph.PORTS_OUT):
            self._draw_ports_panel(painter, card)
            return
        if node_graph.container_index(card) is not None:
            self._draw_container(painter, card)
            return
        node = self._graph.nodes[node_graph.card_node(card)]
        rect, pins = self._geometry[card]
        selected = self._selected == ("node", node.name) or card in self._multi
        problem = node.name in self._problems or any(p.name in self._problems for p in node.pins.values())
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(PANEL_BG))
        painter.drawRoundedRect(rect, 8, 8)
        title = QRectF(rect.x(), rect.y(), rect.width(), _TITLE_H)
        # The title bar: a rounded top over a square bottom. Winding fill,
        # or the default odd-even rule leaves out where the two overlap
        # (half the bar was missing).
        head = QPainterPath()
        head.setFillRule(Qt.WindingFill)
        head.addRoundedRect(title, 8, 8)
        head.addRect(QRectF(title.x(), title.y() + _TITLE_H / 2, title.width(), _TITLE_H / 2))
        painter.fillPath(head, QColor(BUTTON_HOVER))
        kind = self._node_type(node)
        if node.kind != "comp":
            tint = self.type_color(kind)
            tint.setAlphaF(0.30)
            painter.fillPath(head, tint)
        number = node_graph.instance_number(card)
        if number is not None:
            # An instance: an orange title bar tells it from the node's own card.
            tint = QColor(HAL_INSTANCE_HEADER_COLOR)
            tint.setAlphaF(HAL_INSTANCE_HEADER_OPACITY)
            painter.fillPath(head, tint)
        elif card != node.name:
            # A split node's card: a violet title bar tells it from a whole node.
            tint = QColor(HAL_SPLIT_HEADER_COLOR)
            tint.setAlphaF(HAL_SPLIT_HEADER_OPACITY)
            painter.fillPath(head, tint)
        # A line in the node's main type colour under the title.
        painter.setPen(QPen(self.node_color(node), 1.6))
        painter.drawLine(QPointF(rect.x() + 1, title.bottom()), QPointF(rect.right() - 1, title.bottom()))
        painter.setBrush(Qt.NoBrush)
        if selected:
            # A soft halo outside the card, so a selected node shows even
            # zoomed out among many.
            glow = QColor(HAL_SELECTED_COLOR)
            glow.setAlphaF(HAL_SELECTED_GLOW_OPACITY)
            painter.setPen(QPen(glow, 6.0))
            painter.drawRoundedRect(rect.adjusted(-4, -4, 4, 4), 11, 11)
        painter.setPen(QPen(QColor(HAL_SELECTED_COLOR if selected else STATUS_HIGH if problem else BORDER),
                            3.0 if selected else 2.0 if problem else 1.0))
        painter.drawRoundedRect(rect, 8, 8)
        # A status dot, as the node cards in other node editors: filled
        # when the node runs in a thread or is LinuxCNC's own.
        if self.STATUS_DOT:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(STATUS_MID if node.loaded and node.thread is None and node.comp else TEXT_MUTED))
            painter.drawEllipse(QPointF(rect.x() + 12, rect.y() + _TITLE_H / 2), 3.5, 3.5)
        painter.setFont(self._small_font)
        tag = self.node_tag(node)
        if node.kind == "output" and self._value_source:
            tag += " · " + self._value_source
        if number is not None:
            tag = f"instance {number}"
        elif card.endswith(node_graph.SPLIT_IN):
            tag = "inputs"
        elif card.endswith(node_graph.SPLIT_OUT):
            tag = "outputs"
        tag_w = QFontMetricsF(self._small_font).horizontalAdvance(tag) + 8 if tag else 0
        # The family icon, in the node's main type colour.
        icon_x = 20 if self.STATUS_DOT else 10
        painter.drawPixmap(QRectF(rect.x() + icon_x, rect.y() + (_TITLE_H - _ICON) / 2, _ICON, _ICON),
                           node_icon(self.node_icon_key(node), self.node_color(node).name()), QRectF(0, 0, 32, 32))
        left = icon_x + _ICON + 6
        room = rect.width() - left - 12 - tag_w - _MENU_W
        painter.setFont(self._title_font)
        painter.setPen(QColor(TEXT_STRONG))
        painter.drawText(QRectF(rect.x() + left, rect.y(), room, _TITLE_H), Qt.AlignVCenter | Qt.AlignLeft,
                         self._title_metrics.elidedText(node.title, Qt.ElideRight, room))
        painter.setFont(self._small_font)
        painter.setPen(QColor(TEXT_MUTED))
        painter.drawText(QRectF(rect.x() + left, rect.y(), rect.width() - left - 12 - _MENU_W, _TITLE_H),
                         Qt.AlignVCenter | Qt.AlignRight, tag)
        kind_of_button = self.header_button(node)
        if kind_of_button == "menu":
            # The ≡ button: the node's Pins… list.
            button = self._menu_button(card)
            painter.setPen(QPen(QColor(TEXT_COLOR), 1.8, Qt.SolidLine, Qt.RoundCap))
            for i in (-1, 0, 1):
                y = button.center().y() + i * 4.5
                painter.drawLine(QPointF(button.x() + 5, y), QPointF(button.right() - 5, y))
        elif kind_of_button == "more":
            button = self._menu_button(card)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(TEXT_COLOR))
            for i in (-1, 0, 1):
                painter.drawEllipse(QPointF(button.center().x(), button.center().y() + i * 5.5), 1.7, 1.7)
        elif kind_of_button:
            # The graph's own button (a design node's eye).
            painter.drawPixmap(self._menu_button(card).adjusted(2, 2, -2, -2),
                               node_icon(kind_of_button, TEXT_COLOR), QRectF(0, 0, 32, 32))
        painter.setFont(self._font)
        text = self.node_text(node)
        if text is not None:
            painter.setPen(self.node_color(node))
            painter.drawText(QRectF(rect.x() + _PAD + 2, rect.y() + _TITLE_H, rect.width() - 2 * _PAD, _ROW_H),
                             Qt.AlignVCenter | Qt.AlignLeft, text[0])
        for short, point in pins.items():
            pin = node.pins[short]
            color = QColor(self.pin_color(pin))
            selected_pin = self._selected == ("pin", pin.name)
            if selected_pin:
                # The selected pin's row: a band in the selection colour.
                band = QColor(HAL_SELECTED_COLOR)
                band.setAlphaF(HAL_SELECTED_PIN_OPACITY)
                painter.setPen(Qt.NoPen)
                painter.setBrush(band)
                painter.drawRoundedRect(QRectF(rect.x() + 3, point.y() - _ROW_H / 2 + 1,
                                               rect.width() - 6, _ROW_H - 2), 4, 4)
            marker_pen = QPen(QColor(HAL_SELECTED_COLOR) if selected_pin else color, 2.6 if selected_pin else 1.6)
            if pin.multi:
                self.draw_multi_marker(painter, pin.type, point, _DOT_R, pin.signal is not None, PANEL_BG,
                                       marker_pen, -1 if point.x() < rect.center().x() else 1)
            elif color != self.type_color(pin.type):
                # A colour of its own (a User Data value's), not its type's.
                painter.setPen(marker_pen)
                painter.setBrush(color if pin.signal is not None else QColor(PANEL_BG))
                painter.drawEllipse(point, _DOT_R, _DOT_R)
            else:
                self.draw_marker(painter, pin.type, point, _DOT_R, pin.signal is not None, PANEL_BG, marker_pen)
            painter.setPen(QColor(STATUS_HIGH if pin.name in self._problems else
                                  HAL_SELECTED_COLOR if selected_pin else
                                  TEXT_COLOR if pin.sure else TEXT_MUTED))
            label = self._label(pin)
            if node.kind != "comp" and pin.signal in self._live:
                # Live values or Run: the value box beside it (live layer)
                # follows the signal; the file's value would be stale here.
                label = self._io_label(pin)
            elif node.kind != "comp" and pin.value is not None:
                label = f"{pin.type or ''} = {pin.value}"
            elif node.kind == "output":
                # An Output node shows its signal's value.
                label = f"{pin.type or ''} = {self._values.get(pin.signal, '?')}"
            row = QRectF(point.x() - rect.width() / 2 if pin.dir == "out" else point.x() + _PAD + 2,
                         point.y() - _ROW_H / 2, rect.width() / 2 - _PAD - 2, _ROW_H)
            if pin.dir == "out":
                row.setX(rect.x() + _PAD)
                row.setRight(point.x() - _PAD - 2)
            mark = self._pin_marks.get(pin.name) if pin.dir != "out" else None
            if mark is not None:
                row.setRight(rect.right() - _PAD)
                if not selected_pin:
                    painter.setPen(QColor(mark[1]))
            painter.drawText(row, Qt.AlignVCenter | (Qt.AlignRight if pin.dir == "out" else Qt.AlignLeft), label)
