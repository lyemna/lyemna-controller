# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
import logging
from datetime import datetime

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSlider,
    QSpacerItem,
    QTabBar,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..theme import (
    APP_BG,
    AXIS_Y_COLOR,
    BORDER,
    BUTTON_HOVER,
    BUTTON_STYLE,
    DISABLED_BG,
    DISABLED_BORDER,
    DISABLED_TEXT,
    HOME_NEEDED_COLOR,
    HOME_STATE_TEXT,
    HOMING_COLOR,
    PANEL_BG,
    PANEL_STYLE,
    STOP_RED,
    TAB_STYLE,
    TEXT_COLOR,
    TOGGLE_STYLE,
    ACCENT_TEXT,
)
from .icons import icon as _icon
from .message_dialog import ask_choice, ask_confirm
from .position_dro import EXTRA_AXES, PositionDRO
from .keyboard import focus_is_text_input
from .hal_hint_filter import tag as hal_tag
from ..linuxcnc_bridge import AXES

# Physical arrow-key jogging: (key, Ctrl held) -> (axis, direction).
_ARROW_JOG_KEYS = {
    (Qt.Key_Up, False): ("Y", 1),
    (Qt.Key_Down, False): ("Y", -1),
    (Qt.Key_Right, False): ("X", 1),
    (Qt.Key_Left, False): ("X", -1),
    (Qt.Key_Up, True): ("Z", 1),
    (Qt.Key_Down, True): ("Z", -1),
    # Page Up/Down jog Z too, same as AXIS.
    (Qt.Key_PageUp, False): ("Z", 1),
    (Qt.Key_PageDown, False): ("Z", -1),
}

_JOG_AXES = {
    "Y+": ("Y", 1),
    "X-": ("X", -1),
    "X+": ("X", 1),
    "Y-": ("Y", -1),
    "Z+": ("Z", 1),
    "Z-": ("Z", -1),
    "A-": ("A", -1),
    "A+": ("A", 1),
    "C-": ("C", -1),
    "C+": ("C", 1),
}

# "Continuous" (press-and-hold jog, no fixed distance) is a sentinel
# value distinct from every real step size, placed first so it reads as
# the jog pad's "hold to move" mode rather than one more step-size option.
_CONTINUOUS_JOG_STEP = "continuous"
# Jog steps (mm) when the ini has no [DISPLAY] INCREMENTS.
_DEFAULT_INCREMENTS = (0.001, 0.01, 0.1, 1.0, 10.0, 100.0)
# Jog steps shown at once next to Cont.; an arrow pages through the rest.
_STEPS_PER_PAGE = 3

# Jog feed rate presets, in mm/min - the slider ranges continuously
# across [_FEED_MIN, _FEED_MAX] and these 4 buttons jump straight to
# common values, same relationship the step-size buttons have to typing
# an exact value.
_FEED_VALUES = [300, 600, 1200, 3000]
_FEED_MIN = 60
_FEED_MAX = 6000

# MDI / Terminal Send button (width, height); the command input matches
# its height.
_SEND_BUTTON_SIZE = (100, 38)


class CountBadge(QLabel):
    """Round count badge for a tab: dim at 0, red otherwise. set_count(...,
    blink=True) blinks it for _BLINK_MS, then it stays solid red."""

    _SIZE = 22
    _BLINK_MS = 6000
    _BLINK_INTERVAL_MS = 400

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignCenter)
        # Fixed height: the tab bar would otherwise stretch it into an oval
        # with the number off-center.
        self.setFixedHeight(self._SIZE)
        self._count = 0
        self._lit = True
        self._blink_timer = QTimer(self)
        self._blink_timer.setInterval(self._BLINK_INTERVAL_MS)
        self._blink_timer.timeout.connect(self._toggle)
        self._stop_timer = QTimer(self)
        self._stop_timer.setSingleShot(True)
        self._stop_timer.setInterval(self._BLINK_MS)
        self._stop_timer.timeout.connect(self._stop_blinking)
        self.set_count(0)

    def set_count(self, count, blink=False):
        self._count = count
        self.setText(str(count))
        # Wide enough for the digits, a circle for 1-2 of them.
        self.setFixedWidth(max(self._SIZE, self.fontMetrics().horizontalAdvance(str(count)) + 10))
        if blink and count:
            self._lit = True
            self._blink_timer.start()
            self._stop_timer.start()  # restarts the 6 s on every new problem
        self._paint()

    def _toggle(self):
        self._lit = not self._lit
        self._paint()

    def _stop_blinking(self):
        self._blink_timer.stop()
        self._lit = True
        self._paint()

    def _paint(self):
        if self._count and self._lit:
            bg, fg = STOP_RED, ACCENT_TEXT
        else:
            bg, fg = BORDER, TEXT_COLOR
        self.setStyleSheet(
            f"background-color: {bg}; color: {fg}; font-weight: 700; font-size: 11px; "
            f"border-radius: {self._SIZE // 2}px; padding: 0px;"
        )


# The old private name, for code that still uses it.
_CountBadge = CountBadge


class _HistoryLineEdit(QLineEdit):
    """A QLineEdit with shell-style Up/Down command history - Up walks
    back through previously submitted lines, Down walks forward again,
    and typing after recalling a line resets back to "not browsing
    history" the next time Up/Down is pressed from scratch. Used by both
    the MDI and Terminal console inputs.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._history = []
        self._history_index = None

    def record_submitted(self, line):
        """Call after a line has actually been sent, so it becomes
        recallable - not on every keystroke, and not for a blank/repeat
        of the immediately previous entry."""
        if line and (not self._history or self._history[-1] != line):
            self._history.append(line)
        self._history_index = None

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Up:
            self._recall(-1)
            return
        if event.key() == Qt.Key_Down:
            self._recall(1)
            return
        super().keyPressEvent(event)

    def _recall(self, step):
        if not self._history:
            return
        if self._history_index is None:
            self._history_index = len(self._history)
        self._history_index = max(0, min(len(self._history), self._history_index + step))
        if self._history_index == len(self._history):
            self.clear()
        else:
            self.setText(self._history[self._history_index])
        self.end(False)


# The event types MachinePanel.eventFilter looks for (enum members are
# singletons: `is` is the cheapest test for the app's every event).
_KEY_PRESS = QEvent.KeyPress
_KEY_RELEASE = QEvent.KeyRelease
_APP_DEACTIVATE = QEvent.ApplicationDeactivate
_RESIZE = QEvent.Resize


class MachinePanel(QWidget):
    """The "Machine" section: current-position readout, jog controls with
    a step-size selector, and a bottom Problems/Output/Terminal/MDI console.
    """

    # Emitted alongside every Problems-tab entry (see _log_problem) - lets
    # main_window.py also flash the message in the viewport's warning
    # banner (viewport3d.py's show_warning), so an error is visible
    # wherever the user happens to be looking, not only in a console tab
    # they may not have open.
    problemLogged = Signal(str)
    # The Problems tab's count, its newest entry ("" when empty) and
    # whether it just got a new one (the top bar's badge blinks then);
    # emitted on every change, clear and restore.
    problemsChanged = Signal(int, str, bool)

    # The smallest gap between the jog groups (X/Y cross, Z or A/C cross,
    # Z pair, Go / Home); any wider room is shared out between them.
    _JOG_GROUP_GAP = 8

    def __init__(self, parent=None, kiosk=False):
        super().__init__(parent)
        self._kiosk = kiosk
        self.bridge = None
        self.jog_step = 1.0
        # Jog feed rate, in mm/min - converted to mm/s (the unit
        # bridge.jog_start/jog_increment's velocity param expects) at the
        # point each jog call is made, not stored pre-converted, so the
        # UI's own units match the slider/preset buttons' mm/min labels.
        self.jog_feed = 1200
        self._problem_count = 0
        self._last_problem = ""
        self._continuous_jog_axes = set()
        self._key_jog_axes = {}
        self._axis_homed = {}
        # Home buttons' state (see _update_home_state).
        self._machine_on = False
        self._homing_axes = ()
        self._home_blink_lit = False
        self._home_blink_timer = QTimer(self)
        self._home_blink_timer.setInterval(self._HOME_BLINK_MS)
        self._home_blink_timer.timeout.connect(self._blink_home)

        root = QVBoxLayout(self)
        jogging_layout = QHBoxLayout()
        jogging_layout.setContentsMargins(0, 10, 0, 10)
        position_layout = QVBoxLayout()

        root.setContentsMargins(3, 3, 3, 3)
        root.setSpacing(6)

        self.position_dro = PositionDRO()
        # Kept as attributes: the Zones page borrows this jog section while
        # it is open (lend_jog_frame / restore_jog_frame).
        self.jog_frame = self._build_jog_frame()
        self._jogging_layout = jogging_layout
        self._position_layout = position_layout
        self._dro_beside = False
        jogging_layout.setSpacing(6)
        jogging_layout.addWidget(self.jog_frame)
        position_layout.addWidget(self.position_dro)
        root.addLayout(position_layout)
        root.addLayout(jogging_layout)
        root.addWidget(self._build_console_tabs(), stretch=1)
        # Portrait: the DRO beside the jog section, not above it, so the
        # page is shorter under the 3D view (set_dro_beside: not when there
        # is no on-screen keyboard and the room under the page is free).
        self.set_dro_beside(kiosk)

    def set_dro_beside(self, beside):
        """The DRO beside the jog section (True; portrait with the on-screen
        keyboard) or above it (False). The jog frame stays last in its row,
        so restore_jog_frame (Zones) puts it back in place either way."""
        beside = bool(beside)
        if beside == self._dro_beside:
            return
        self._dro_beside = beside
        if beside:
            self._position_layout.removeWidget(self.position_dro)
            self._jogging_layout.insertWidget(0, self.position_dro, 1)
        else:
            self._jogging_layout.removeWidget(self.position_dro)
            self._position_layout.addWidget(self.position_dro)

    def dro_beside(self):
        return self._dro_beside

    _AXIS_BUTTON_SIZE = (64, 50)

    def _build_goto_zero_button(self, axis, caption=None, size=None):
        """A square button, same size/shape family as _build_axis_home_button/
        PositionDRO's Zero buttons: "<axis>0" (or `caption`) bold in the
        top-right corner (matching those buttons' own axis-letter
        placement), "Go" as a plain, non-bold caption in the bottom-left -
        rapids that axis to its work-coordinate zero (see
        bridge.goto_axis_zero) rather than touching off or homing. `size`
        defaults to _AXIS_BUTTON_SIZE; the labels are placed for it.
        """
        w, h = size or self._AXIS_BUTTON_SIZE
        btn = QPushButton()
        btn.setStyleSheet(BUTTON_STYLE)
        btn.setFixedSize(w, h)
        btn.setToolTip(f"Go to {axis}0 (rapid move)")

        zero_label = QLabel(caption or f"{axis}0", btn)
        zero_label.setAlignment(Qt.AlignRight | Qt.AlignTop)
        zero_label.setStyleSheet(
            f"color: {TEXT_COLOR}; font-weight: 800; font-size: 14px; background: transparent;"
        )
        zero_label.setGeometry(0, 2, w - 6, 18)

        go_label = QLabel("Go", btn)
        go_label.setStyleSheet(
            f"color: {TEXT_COLOR}; font-size: 11px; background: transparent;"
        )
        go_label.setGeometry(8, h - 18, w - 12, 14)

        return btn

    def _build_goto_xyz_button(self, height):
        """The tall Go to X0 Y0 Z0 button left of the X0/Y0/Z0 column: the
        same look as those, three rows tall. A little narrower than them:
        with an A/C jog cross the jog section only just fits 850 px."""
        w = self._AXIS_BUTTON_SIZE[0] - 8
        btn = QPushButton()
        btn.setStyleSheet(BUTTON_STYLE)
        btn.setFixedSize(w, height)
        btn.setToolTip("Go to X0 Y0 Z0: Z up first, then X/Y, then down to Z0")

        zero_label = QLabel("XYZ0", btn)
        zero_label.setAlignment(Qt.AlignCenter)
        zero_label.setStyleSheet(
            f"color: {TEXT_COLOR}; font-weight: 800; font-size: 16px; background: transparent;"
        )
        zero_label.setGeometry(0, height // 2 - 22, w, 22)

        go_label = QLabel("Go", btn)
        go_label.setAlignment(Qt.AlignCenter)
        go_label.setStyleSheet(
            f"color: {TEXT_COLOR}; font-size: 11px; background: transparent;"
        )
        go_label.setGeometry(0, height // 2 + 2, w, 16)
        return btn

    # Width of the empty column between the Go and Home buttons (plus the
    # grid's own 4 px on each side of it).
    _GO_HOME_GAP = 6

    _HOME_ICON_SIZE = 18

    # Below this button height, there's no room to stack the axis letter
    # above the state indicator the normal way - _resize_axis_home_button
    # switches to a compact side-by-side layout instead (used for the
    # A/C pair sharing the all-axes Home button's column when both A and
    # C are configured; a single one gets the full-size stacked layout,
    # same as X/Y/Z).
    _COMPACT_HOME_HEIGHT = 30

    def _build_axis_home_button(self, axis, size=None):
        """A square button with a small, uncolored axis letter (X/Y/Z) in
        the top-right corner, matching PositionDRO's Zero button layout.
        The bottom-left corner shows plain "Home" text while not yet
        homed, and swaps to the homed.svg icon once it is - see
        _set_axis_homed(), driven by the bridge's per-axis homedChanged.
        Returns (button, state_label) where state_label is the widget
        _set_axis_homed() updates. `size` defaults to _AXIS_BUTTON_SIZE
        (matching the other jog/home buttons).
        """
        w, h = size or self._AXIS_BUTTON_SIZE
        btn = QPushButton()
        btn.setStyleSheet(BUTTON_STYLE)
        btn.setToolTip(f"Home {axis} only")

        letter = QLabel(axis, btn)
        letter.setStyleSheet(
            f"color: {TEXT_COLOR}; font-weight: 800; background: transparent;"
        )
        state_label = QLabel(btn)
        state_label.setStyleSheet(f"color: {TEXT_COLOR}; background: transparent;")
        # Back-references so a later _resize_axis_home_button() call
        # (see _set_axes, for the A/C pair) can find these without the
        # caller having to keep its own separate bookkeeping.
        btn._home_letter_label = letter
        btn._home_state_label = state_label

        self._resize_axis_home_button(btn, letter, state_label, w, h)
        return btn, state_label

    def _resize_axis_home_button(self, btn, letter, state_label, w, h):
        """(Re)applies size and internal letter/state-label geometry for
        a Home button built by _build_axis_home_button - callable again
        later (not just at construction) so the A/C pair sharing the
        all-axes Home button's column can switch between the normal
        stacked layout (one axis alone, full row height) and the compact
        side-by-side layout (both axes, half height each) as
        bridge.axes changes - see _set_axes.
        """
        btn.setFixedSize(w, h)
        if h < self._COMPACT_HOME_HEIGHT:
            letter.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            letter.setStyleSheet(
                f"color: {TEXT_COLOR}; font-weight: 800; font-size: 12px; background: transparent;"
            )
            letter.setGeometry(6, 0, 16, h)

            icon_size = min(self._HOME_ICON_SIZE, h - 4)
            state_label.setStyleSheet(
                f"color: {TEXT_COLOR}; font-size: 9px; background: transparent;"
            )
            state_label.setGeometry(22, (h - icon_size) // 2, w - 28, icon_size)
        else:
            letter.setAlignment(Qt.AlignRight | Qt.AlignTop)
            letter.setStyleSheet(
                f"color: {TEXT_COLOR}; font-weight: 800; font-size: 16px; background: transparent;"
            )
            letter.setGeometry(0, 2, w - 6, 18)

            icon_size = self._HOME_ICON_SIZE
            state_label.setStyleSheet(
                f"color: {TEXT_COLOR}; font-size: 11px; background: transparent;"
            )
            state_label.setGeometry(6, h - icon_size - 4, w - 12, icon_size)

        # _set_axis_homed reads this back to size the homed.svg pixmap
        # correctly for whichever layout is currently active.
        state_label._home_icon_size = icon_size
        # Re-render the current homed/not-homed state at the new size,
        # in case it was already showing the homed.svg icon (its pixmap
        # was rendered at the old icon_size).
        if not state_label.pixmap().isNull():
            pixmap = _icon("homed.svg").pixmap(QSize(icon_size, icon_size))
            state_label.setPixmap(pixmap)

    def _set_axis_homed(self, axis, homed):
        # Tracked so _goto_axis_zero can refuse to rapid an axis that
        # isn't homed yet - its work position is meaningless (arbitrary
        # offset from wherever the machine happened to power on) until
        # homing establishes a real reference, so "go to zero" would
        # otherwise send it to a made-up location.
        changed = self._axis_homed.get(axis) != homed
        self._axis_homed[axis] = homed
        if changed:
            self._update_home_state()

        state_label = self._home_axis_icons[axis]
        if homed:
            icon_size = getattr(state_label, "_home_icon_size", self._HOME_ICON_SIZE)
            pixmap = _icon("homed.svg").pixmap(QSize(icon_size, icon_size))
            state_label.setPixmap(pixmap)
        else:
            state_label.setText("Home")

    # Total button-height "slots" G28 and the extra axes' Home buttons
    # share in their column - fixed at 3 (matching the X/Y/Z jog-cross
    # row count beside it) regardless of how many extra axes
    # _EXTRA_POSITION_AXES lists: 0 configured -> G28 is 3 slots tall;
    # 1 -> G28 is 2, the extra axis is 1; 2 -> G28 is 1, same as each
    # extra axis. G28 never shrinks below 1 slot even if 3 extra axes
    # are all configured at once (it just no longer has any of the 3
    # slots to itself, same final size as each extra-axis button).
    _AC_HOME_TOTAL_SLOTS = 3
    # Slots the G30 button under Home always takes.
    _G30_SLOTS = 1

    def _resize_home_btn(self, configured_extra_count):
        """Resizes the all-axes Home button to fill exactly the slots not
        taken by the G30 button and the configured extra axes' own Home
        buttons below it in the shared column - see the comment where
        it's built and _AC_HOME_TOTAL_SLOTS."""
        slots = max(1, self._AC_HOME_TOTAL_SLOTS - self._G30_SLOTS - configured_extra_count)
        height = (
            slots * self._AC_HOME_SLOT_HEIGHT + (slots - 1) * self._AC_HOME_SPACING
        )
        self._home_btn.setFixedSize(self._AC_HOME_WIDTH, height)

        icon_size = min(28, height - 20)
        caption_height = 16
        group_height = icon_size + caption_height
        group_top = max(0, (height - group_height) // 2)
        self._home_icon_label.setPixmap(
            _icon("home.svg").pixmap(QSize(icon_size, icon_size))
        )
        self._home_icon_label.setGeometry(0, group_top, self._AC_HOME_WIDTH, icon_size)
        self._home_caption_label.setGeometry(
            0, group_top + icon_size, self._AC_HOME_WIDTH, caption_height
        )

    # The jog pad's extra-axis (A/B/C) buttons use the same axes as the DRO.
    _EXTRA_POSITION_AXES = EXTRA_AXES

    def _build_feed_widget(self):
        """The jog feed-rate control, to the right of Jog Step - a
        slider ranging continuously over [_FEED_MIN, _FEED_MAX] mm/min,
        plus 4 preset buttons that jump straight to common values (same
        relationship the step-size buttons have to typing an exact
        value). Both drive the same self.jog_feed, kept in sync with
        each other via _set_jog_feed()."""
        feed_widget = QWidget()
        feed_layout = QVBoxLayout(feed_widget)
        feed_layout.setContentsMargins(0, 0, 0, 0)

        self._feed_label = QLabel(f"Jog Feed ({self.jog_feed} mm/min)")
        self._feed_label.setStyleSheet(f"color: {TEXT_COLOR}; font-weight: 600;")
        feed_layout.addWidget(self._feed_label)

        self._feed_slider = QSlider(Qt.Horizontal)
        self._feed_slider.setMinimum(_FEED_MIN)
        self._feed_slider.setMaximum(_FEED_MAX)
        self._feed_slider.setValue(self.jog_feed)
        self._feed_slider.setFixedHeight(22)
        self._feed_slider.valueChanged.connect(self._set_jog_feed)
        feed_layout.addWidget(self._feed_slider)

        feed_preset_row = QHBoxLayout()
        feed_preset_row.setSpacing(0)
        self._feed_preset_group = QButtonGroup(self)
        self._feed_preset_group.setExclusive(True)
        feed_preset_buttons = []
        for value in _FEED_VALUES:
            btn = QPushButton(str(value))
            btn.setCheckable(True)
            btn.setFixedHeight(26)
            btn.clicked.connect(lambda checked, v=value: self._set_jog_feed(v))
            self._feed_preset_group.addButton(btn)
            feed_preset_row.addWidget(btn)
            feed_preset_buttons.append(btn)
            if value == self.jog_feed:
                btn.setChecked(True)
        self._apply_segmented_row_style(feed_preset_buttons)
        feed_layout.addLayout(feed_preset_row)

        return feed_widget

    def _set_jog_feed(self, value):
        self.jog_feed = value
        self._feed_label.setText(f"Jog Feed ({value} mm/min)")
        # Slider and preset buttons both drive this same setter - guard
        # each against re-emitting into the other so dragging the slider
        # doesn't fight a preset button's own signal, and vice versa.
        if self._feed_slider.value() != value:
            self._feed_slider.blockSignals(True)
            self._feed_slider.setValue(value)
            self._feed_slider.blockSignals(False)
        for btn in self._feed_preset_group.buttons():
            if int(btn.text()) == value and not btn.isChecked():
                btn.setChecked(True)
                break
        else:
            checked = self._feed_preset_group.checkedButton()
            if checked is not None and int(checked.text()) != value:
                self._feed_preset_group.setExclusive(False)
                checked.setChecked(False)
                self._feed_preset_group.setExclusive(True)

    # -- Jog Step + jog grid -----------------------------------------------

    def _build_jog_frame(self):
        frame = QFrame()
        frame.setStyleSheet(PANEL_STYLE)

        layout = QVBoxLayout(frame)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(30)

        job_row = QHBoxLayout()
        job_row.setSpacing(16)

        job_widget = QWidget()
        job_layout = QVBoxLayout(job_widget)
        job_layout.setContentsMargins(0, 0, 0, 0)

        step_label = QLabel("Jog Step (mm)")
        step_label.setStyleSheet(f"color: {TEXT_COLOR}; font-weight: 600;")
        job_layout.addWidget(step_label)

        self._step_row = QHBoxLayout()
        self._step_row.setSpacing(0)
        self._step_group = QButtonGroup(self)
        self._step_group.setExclusive(True)
        self._set_step_values(_DEFAULT_INCREMENTS)
        job_layout.addLayout(self._step_row)
        job_row.addWidget(job_widget, stretch=1)

        job_row.addWidget(self._build_feed_widget(), stretch=1)

        layout.addLayout(job_row)

        # One grid per group (X/Y cross; Z triplet or A/C cross), so the
        # gaps between the groups can stretch (grid_row below) while the
        # buttons inside a group stay tight. All rows are the same 50 px
        # buttons with the same spacing, so the groups line up.
        grid = QGridLayout()
        grid.setSpacing(4)
        ac_grid = QGridLayout()
        ac_grid.setSpacing(4)

        # Left group: the X/Y cross with a Stop button at its center -
        # always present.
        xy_positions = {
            (0, 1): "Y+",
            (1, 0): "X-",
            (1, 2): "X+",
            (2, 1): "Y-",
        }
        self._jog_buttons = {}
        for (r, c), text in xy_positions.items():
            btn = QPushButton(text)
            btn.setStyleSheet(BUTTON_STYLE)
            btn.setFixedSize(64, 50)
            grid.addWidget(btn, r, c,)
            self._jog_buttons[text] = btn

        for text, btn in self._jog_buttons.items():
            hal_tag(btn, "jog_plus" if text.endswith("+") else "jog_minus", text[0])
        self._xy_stop_btn = self._build_stop_button()
        grid.addWidget(self._xy_stop_btn, 1, 1)

        # Right group: shown as one of two shapes, decided once bind()
        # learns bridge.axes (see _set_axes) - both are built upfront in
        # the same grid cells and toggled with setVisible() rather than
        # added/removed later, since reflowing a QGridLayout after the
        # fact is fragile. If the ini configures an A and/or C axis, this
        # is a 4-direction cross for them (whichever of the two is absent
        # has its pair grayed out, same as the old A-only gating); if
        # neither is configured, it falls back to a plain Z+/Stop/Z-
        # vertical triplet instead - a bare cross with nothing configured
        # for it would be pointless to show.
        ac_positions = {
            (0, 1): "A+",
            (1, 0): "C-",
            (1, 2): "C+",
            (2, 1): "A-",
        }
        for (r, c), text in ac_positions.items():
            btn = QPushButton(text)
            btn.setStyleSheet(BUTTON_STYLE)
            btn.setFixedSize(64, 50)
            ac_grid.addWidget(btn, r, c)
            self._jog_buttons[text] = btn

        for text in ("A-", "A+", "C-", "C+"):
            hal_tag(self._jog_buttons[text], "jog_plus" if text.endswith("+") else "jog_minus", text[0])
        self._ac_stop_btn = self._build_stop_button()
        ac_grid.addWidget(self._ac_stop_btn, 1, 1)

        self._a_axis_buttons = (self._jog_buttons["A-"], self._jog_buttons["A+"])
        self._c_axis_buttons = (self._jog_buttons["C-"], self._jog_buttons["C+"])
        self._ac_cross_widgets = (
            *self._a_axis_buttons, *self._c_axis_buttons, self._ac_stop_btn,
        )

        # The Z+/Stop/Z- fallback triplet - same 3 center cells the A/C
        # cross's middle column occupies (rows 0-2, column 1), so only
        # one of the two shapes is ever visible at once in that space.
        z_plus_btn = QPushButton("Z+")
        z_plus_btn.setStyleSheet(BUTTON_STYLE)
        z_plus_btn.setFixedSize(64, 50)
        ac_grid.addWidget(z_plus_btn, 0, 1)
        self._jog_buttons["Z+"] = hal_tag(z_plus_btn, "jog_plus", "Z")

        self._z_stop_btn = self._build_stop_button()
        ac_grid.addWidget(self._z_stop_btn, 1, 1)

        z_minus_btn = QPushButton("Z-")
        z_minus_btn.setStyleSheet(BUTTON_STYLE)
        z_minus_btn.setFixedSize(64, 50)
        ac_grid.addWidget(z_minus_btn, 2, 1)
        self._jog_buttons["Z-"] = hal_tag(z_minus_btn, "jog_minus", "Z")

        self._z_triplet_widgets = (z_plus_btn, self._z_stop_btn, z_minus_btn)

        # A compact Z+/Stop/Z- triplet, always available regardless of
        # which right-group shape is showing - the fallback triplet
        # already has its own Z+/Stop/Z-, so this one is only shown
        # alongside the A/C cross (see _set_axes), never alongside the
        # fallback, to avoid two redundant sets of Z controls on screen
        # at once.
        self._z_pair_widget = QWidget()
        z_pair_layout = QVBoxLayout(self._z_pair_widget)
        z_pair_layout.setContentsMargins(0, 0, 0, 0)
        z_pair_layout.setSpacing(4)
        z_pair_plus = QPushButton("Z+")
        z_pair_plus.setStyleSheet(BUTTON_STYLE)
        z_pair_plus.setFixedSize(64, 50)
        self._z_pair_stop_btn = self._build_stop_button()
        z_pair_minus = QPushButton("Z-")
        z_pair_minus.setStyleSheet(BUTTON_STYLE)
        z_pair_minus.setFixedSize(64, 50)
        z_pair_layout.addWidget(z_pair_plus)
        z_pair_layout.addWidget(self._z_pair_stop_btn)
        z_pair_layout.addWidget(z_pair_minus)

        self._jog_buttons["Z-pair+"] = z_pair_plus
        self._jog_buttons["Z-pair-"] = z_pair_minus

        # Every used column is pinned to its content's own width, so no
        # gap opens between the buttons of one group.
        for g in (grid, ac_grid):
            for col in range(3):
                g.setColumnStretch(col, 0)

        # Go-to-zero and Home (including G28/A/B/C): their own frame.
        home_frame = self._build_home_grid()

        # The groups from edge to edge, with equal stretches between
        # them: the room the column has beyond the buttons goes into the
        # gaps between the groups (never inside one), at least
        # _JOG_GROUP_GAP each. The Z pair (shown only with the A/C cross)
        # sits next to Go / Home; hidden, it takes no room and no gap.
        grid_row = QHBoxLayout()
        grid_row.setSpacing(self._JOG_GROUP_GAP)
        grid_row.addLayout(grid)
        grid_row.addStretch(1)
        grid_row.addLayout(ac_grid)
        grid_row.addStretch(1)
        grid_row.addWidget(self._z_pair_widget)
        grid_row.addWidget(home_frame)
        layout.addLayout(grid_row)

        # Extra axes are disabled/hidden by default until bind() learns
        # bridge.axes (see _set_axes) - starts in the Z-triplet fallback
        # shape, matching "nothing configured yet". Only now that the jog
        # grid is inside `frame`: showing its buttons while they still had
        # no parent opened each as its own window for a moment at startup.
        self._set_axes(("X", "Y", "Z"))
        return frame

    def _build_home_grid(self):
        """The Go-to-zero + Home (G28/X/Y/Z/A/B/C) button cluster, in its
        own bordered frame independent of the jog cross's grid in
        _build_jog_frame - see the comment at its call site for why this
        needs to be a separate grid rather than more columns on that one.
        Wrapped in a single QFrame (rather than returning the bare grid)
        so Go-to-zero and Home visually read as one grouped section
        instead of two clusters floating apart with empty space between.
        """
        frame = QFrame()
        frame.setStyleSheet(PANEL_STYLE + f" QFrame {{ border: 1px solid {BORDER}; }}")

        grid = QGridLayout(frame)
        grid.setSpacing(4)
        # Tight margins: with an A/C jog cross the jog section only just
        # fits the right column's 850 px.
        grid.setContentsMargins(2, 4, 2, 4)

        # G28 (Home all) shares its grid column with the extra-axis
        # (A/B/C) Home buttons, sized so the column always fills exactly
        # the same total height (one "slot" per possible button - G28
        # plus up to len(_EXTRA_POSITION_AXES) extra axes - matching the
        # X/Y/Z jog-cross rows beside it): with none of A/B/C configured,
        # G28 alone fills the whole column; each extra axis that becomes
        # configured takes one slot's worth of height away from G28 and
        # gets its own full-size button instead - see _set_axes, which
        # recomputes and re-applies G28's height whenever bridge.axes
        # changes.
        # The jog buttons' width, so the Go XYZ0 column still fits.
        self._AC_HOME_WIDTH = self._AXIS_BUTTON_SIZE[0]
        self._AC_HOME_SLOT_HEIGHT = 50
        self._AC_HOME_SPACING = 4

        # Homes the machine; once it is homed, goes to the home position
        # instead (Z first) - see _on_home_clicked. Not G28: G28 goes to a
        # stored position, which needn't be the home.
        home_btn = QPushButton()
        home_btn.setStyleSheet(BUTTON_STYLE)
        home_btn.setToolTip("Home all axes")
        self._home_btn = hal_tag(home_btn, "home_all")
        self._home_icon_label = QLabel(home_btn)
        self._home_icon_label.setStyleSheet("background: transparent;")
        self._home_icon_label.setAlignment(Qt.AlignCenter)
        self._home_caption_label = QLabel("Home", home_btn)
        self._home_caption_label.setAlignment(Qt.AlignCenter)
        self._home_caption_label.setStyleSheet(
            f"color: {TEXT_COLOR}; font-size: 11px; background: transparent;"
        )
        home_btn.clicked.connect(self._on_home_clicked)

        # Go to G30, under Home in the same column; its dialog also sets
        # the G30 position (see _on_g30_clicked).
        self._g30_btn = self._build_goto_zero_button(
            "G30", caption="G30", size=(self._AC_HOME_WIDTH, self._AC_HOME_SLOT_HEIGHT)
        )
        self._g30_btn.setToolTip("Go to the G30 position, or set it here")
        hal_tag(self._g30_btn, "g30")
        self._g30_btn.clicked.connect(self._on_g30_clicked)

        # Go to X0 Y0 Z0 (column 0, as tall as the three rows): Z first,
        # see bridge.go_to_work_zero.
        self._goto_xyz_btn = self._build_goto_xyz_button(
            3 * self._AC_HOME_SLOT_HEIGHT + 2 * self._AC_HOME_SPACING
        )
        self._goto_xyz_btn.clicked.connect(self._on_goto_work_zero)
        hal_tag(self._goto_xyz_btn, "goto_xyz")
        grid.addWidget(self._goto_xyz_btn, 0, 0, 3, 1)

        # Go-to-zero buttons (column 1, left of Home) - X/Y/Z always
        # show in their own rows, one per jog-cross row, matching the
        # X/Y/Z Home column's shape; A/B/C get theirs added to
        # _ac_goto_widget below, in its own column (2) rather than
        # sharing X/Y/Z's column 1 - a 3-row-span widget placed in the
        # same column+rows as those 3 individual buttons would just paint
        # over them instead of coexisting alongside them.
        self._goto_zero_buttons = {}
        for row, axis in enumerate(("X", "Y", "Z")):
            btn = self._build_goto_zero_button(axis)
            btn.clicked.connect(lambda checked, a=axis: self._goto_axis_zero(a))
            hal_tag(btn, "goto_zero", axis)
            grid.addWidget(btn, row, 1)
            self._goto_zero_buttons[axis] = btn

        self._ac_goto_widget = QWidget()
        self._ac_goto_widget.setFixedWidth(self._AC_HOME_WIDTH)
        ac_goto_layout = QVBoxLayout(self._ac_goto_widget)
        ac_goto_layout.setContentsMargins(0, 0, 0, 0)
        ac_goto_layout.setSpacing(self._AC_HOME_SPACING)

        for axis in self._EXTRA_POSITION_AXES:
            btn = self._build_goto_zero_button(
                axis, size=(self._AC_HOME_WIDTH, self._AC_HOME_SLOT_HEIGHT)
            )
            btn.clicked.connect(lambda checked, a=axis: self._goto_axis_zero(a))
            hal_tag(btn, "goto_zero", axis)
            ac_goto_layout.addWidget(btn)
            self._goto_zero_buttons[axis] = btn
        # Without this, any leftover height left over from this widget's
        # 3-row grid span (0, 1, 3, 1) - taller than its fixed-size
        # buttons actually need whenever fewer than all 3 extra axes are
        # configured - gets distributed as uneven extra gaps between the
        # buttons instead of collecting harmlessly below the last one.
        ac_goto_layout.addStretch(1)
        grid.addWidget(self._ac_goto_widget, 0, 2, 3, 1)

        # Per-axis home buttons. X/Y/Z always show in their own column
        # (4), one per jog-cross row.
        self._home_axis_buttons = {}
        self._home_axis_icons = {}
        for row, axis in enumerate(("X", "Y", "Z")):
            btn, state_label = self._build_axis_home_button(axis)
            hal_tag(btn, "home_axis", axis)
            grid.addWidget(btn, row, 5)
            self._home_axis_buttons[axis] = btn
            self._home_axis_icons[axis] = state_label
            self._set_axis_homed(axis, False)

        self._ac_home_widget = QWidget()
        # A bare QWidget has no width of its own - without this, the
        # grid gives it (and the empty gap before the X/Y/Z Home column
        # next to it) any leftover horizontal space in the row, since
        # every other cell is a QPushButton with setFixedSize and this
        # was the only one that wasn't constrained.
        self._ac_home_widget.setFixedWidth(self._AC_HOME_WIDTH)
        ac_home_layout = QVBoxLayout(self._ac_home_widget)
        ac_home_layout.setContentsMargins(0, 0, 0, 0)
        ac_home_layout.setSpacing(self._AC_HOME_SPACING)
        ac_home_layout.addWidget(home_btn)
        ac_home_layout.addWidget(self._g30_btn)

        for axis in self._EXTRA_POSITION_AXES:
            btn, state_label = self._build_axis_home_button(
                axis, size=(self._AC_HOME_WIDTH, self._AC_HOME_SLOT_HEIGHT)
            )
            hal_tag(btn, "home_axis", axis)
            ac_home_layout.addWidget(btn)
            self._home_axis_buttons[axis] = btn
            self._home_axis_icons[axis] = state_label
            self._set_axis_homed(axis, False)
        # Same reasoning as ac_goto_layout's trailing stretch above -
        # _resize_home_btn already grows G28 to absorb unused slots when
        # fewer than all 3 extra axes are configured, but any widget-level
        # leftover beyond that (from this column's own 3-row grid span)
        # still needs somewhere to go besides uneven gaps between buttons.
        ac_home_layout.addStretch(1)
        grid.addWidget(self._ac_home_widget, 0, 4, 3, 1)
        # A small gap (column 3) between the Go buttons and the Home ones,
        # so the two groups read apart.
        grid.addItem(QSpacerItem(self._GO_HOME_GAP, 0), 0, 3)
        self._resize_home_btn(0)

        # Every used column (0-5) is pinned to its content's own width -
        # same reasoning as the jog cross's grid above.
        for col in range(6):
            grid.setColumnStretch(col, 0)

        return frame

    def _build_stop_button(self):
        # A square button with the stop icon, sitting at the center of a
        # jog cross - same size as the surrounding jog buttons
        # (_AXIS_BUTTON_SIZE-style 64x46) so the cross reads as one
        # consistent set of buttons. Stops whatever motion is in progress
        # (bridge.abort_program()), same "always reachable, no mode
        # gating" reasoning as E-Stop.
        btn = QPushButton()
        btn.setFixedSize(64, 50)
        btn.setToolTip("Stop")
        hal_tag(btn, "jog_stop")
        btn.setIcon(_icon("stop_red.svg"))
        btn.setIconSize(QSize(22, 22))
        btn.setStyleSheet(
            "QPushButton {"
            f"background-color: {APP_BG}; border: 1px solid {BORDER}; "
            "border-radius: 4px;"
            "}"
            f"QPushButton:hover {{ background-color: {BUTTON_HOVER}; }}"
        )
        return btn

    _DISABLED_BUTTON_STYLE = (
        "QPushButton {"
        f"background-color: {DISABLED_BG}; color: {DISABLED_TEXT}; "
        f"border: 1px solid {DISABLED_BORDER}; border-radius: 4px; padding: 4px;"
        "}"
    )

    def _set_axis_pair_enabled(self, buttons, enabled):
        for btn in buttons:
            btn.setEnabled(enabled)
            btn.setStyleSheet(BUTTON_STYLE if enabled else self._DISABLED_BUTTON_STYLE)

    def _set_axes(self, axes):
        """Reconfigures the jog pad's right-hand group for the machine's
        actually-configured axes (bridge.axes, from [TRAJ]COORDINATES in
        the ini) - called once at build time with just ("X","Y","Z") to
        start in the no-extra-axes state, and again from bind() once the
        bridge confirms the real answer (possibly later, since launch()
        runs after bind() in this app's normal startup order).
        """
        has_a = "A" in axes
        has_c = "C" in axes

        # A/C cross vs. the plain Z-triplet fallback - only one shape is
        # ever visible in that space at a time (see the comments where
        # each is built).
        show_cross = has_a or has_c
        for widget in self._ac_cross_widgets:
            widget.setVisible(show_cross)
        for widget in self._z_triplet_widgets:
            widget.setVisible(not show_cross)
        # The separate compact Z+/Z- pair only makes sense when Z isn't
        # already showing via the triplet.
        self._z_pair_widget.setVisible(show_cross)

        self._set_axis_pair_enabled(self._a_axis_buttons, has_a)
        self._set_axis_pair_enabled(self._c_axis_buttons, has_c)

        # Home buttons (and their matching go-to-zero buttons) for an axis
        # the ini doesn't configure at all are hidden outright (not just
        # grayed out like the A/C jog pairs above, which stay visible so
        # the cross shape doesn't shift) - there's no reason to show a
        # Home or Go-to-Zero button for an axis that can never be jogged
        # or homed on this machine.
        configured_extra_count = 0
        for axis, home_btn in self._home_axis_buttons.items():
            if axis in ("X", "Y", "Z"):
                continue
            visible = axis in axes
            home_btn.setVisible(visible)
            self._goto_zero_buttons[axis].setVisible(visible)
            configured_extra_count += visible
        # The A/B/C Go column keeps its fixed width even when empty, which
        # left a blank gap on a 3-axis machine.
        self._ac_goto_widget.setVisible(configured_extra_count > 0)

        # G28 grows/shrinks to fill whatever height the configured extra
        # axes' own Home buttons don't use - see _resize_home_btn.
        self._resize_home_btn(configured_extra_count)

    def _goto_axis_zero(self, axis):
        if not self._axis_homed.get(axis, False):
            self._log_problem(f"Go to {axis}0 blocked: home {axis} first.")
            return
        if self.bridge is not None:
            self.bridge.goto_axis_zero(axis)

    def _xyz_homed(self):
        return all(self._axis_homed.get(a, False) for a in ("X", "Y", "Z"))

    # The moves below go over several axes to a place the operator may not
    # have in mind, so each asks first (CONTRIBUTING.md: confirm machine moves).

    def _on_home_clicked(self):
        if self.bridge is None:
            return
        if not self._xyz_homed():
            self.bridge.home(-1)
            return
        if ask_confirm(
            self, "Go to Home",
            "The machine moves to its home position: Z first, then X and Y.",
            confirm="Go",
        ):
            self.bridge.go_to_home_position()

    def _on_goto_work_zero(self):
        if self.bridge is None:
            return
        if not self._xyz_homed():
            self._log_problem("Go to XYZ0 blocked: home the machine first.")
            return
        if ask_confirm(
            self, "Go to X0 Y0 Z0",
            "The machine moves to the work zero: Z up to the home height "
            "first, then X and Y, then down to Z0.",
            confirm="Go",
        ):
            self.bridge.go_to_work_zero()

    def _on_g30_clicked(self):
        if self.bridge is None:
            return
        if not self._xyz_homed():
            self._log_problem("G30 blocked: home the machine first.")
            return
        choice = ask_choice(
            self, "G30 Position",
            "Go: the machine moves to the saved G30 position, Z first, then "
            "X and Y.\n\nSet G30 Here: save where the machine is now as the "
            "G30 position (G30.1). It is kept after a restart.",
            ("Set G30 Here", "Go"), default="Go",
        )
        if choice == "Go":
            self.bridge.go_to_g30()
        elif choice == "Set G30 Here" and self.bridge.set_g30_position():
            self.log_output("G30 position set to the current position.")

    def _apply_segmented_row_style(self, buttons):
        last = len(buttons) - 1
        for i, btn in enumerate(buttons):
            if i == 0:
                radii = "border-top-left-radius: 4px; border-bottom-left-radius: 4px; border-top-right-radius: 0px; border-bottom-right-radius: 0px;"
            elif i == last:
                radii = "border-top-right-radius: 4px; border-bottom-right-radius: 4px; border-top-left-radius: 0px; border-bottom-left-radius: 0px;"
            else:
                radii = "border-radius: 0px;"
            btn.setStyleSheet(
                TOGGLE_STYLE
                + f"QPushButton {{ {radii} }}"
                + f"QPushButton:checked {{ {radii} }}"
                + f"QPushButton:hover {{ {radii} }}"
            )

    def _set_step_values(self, increments):
        """Set the Jog Step choices: Cont. plus `increments` (mm), shown
        _STEPS_PER_PAGE at a time with an arrow to the next ones. Keeps the
        selected step if it's still offered, else 1 mm or the first, and
        shows the page holding it."""
        self._increments = list(increments)
        values = [_CONTINUOUS_JOG_STEP] + self._increments
        if self.jog_step not in values:
            self.jog_step = 1.0 if 1.0 in increments else (increments or [_CONTINUOUS_JOG_STEP])[0]
        if self.jog_step in self._increments:
            self._step_page = self._increments.index(self.jog_step) // _STEPS_PER_PAGE
        else:
            self._step_page = min(getattr(self, "_step_page", 0), self._step_page_count() - 1)
        self._show_step_page()

    def _step_page_count(self):
        return max(1, -(-len(self._increments) // _STEPS_PER_PAGE))

    def _next_step_page(self):
        self._step_page = (self._step_page + 1) % self._step_page_count()
        self._show_step_page()

    def _show_step_page(self):
        """(Re)build the row: Cont., this page's steps, and the arrow when
        there is more than one page. A step selected on another page stays
        selected (no button lit here)."""
        while self._step_row.count():
            btn = self._step_row.takeAt(0).widget()
            if btn is not None:
                self._step_group.removeButton(btn)
                btn.setParent(None)  # gone from view now, not at the next deferred delete
                btn.deleteLater()

        start = self._step_page * _STEPS_PER_PAGE
        values = [_CONTINUOUS_JOG_STEP] + self._increments[start:start + _STEPS_PER_PAGE]
        buttons = []
        for value in values:
            label = "Cont." if value == _CONTINUOUS_JOG_STEP else f"{value:g}"
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setFixedHeight(26)
            btn.clicked.connect(lambda checked, v=value: self._set_jog_step(v))
            self._step_group.addButton(btn)
            self._step_row.addWidget(btn)
            buttons.append(btn)
            btn.setChecked(value == self.jog_step)
        if self._step_page_count() > 1:
            arrow = QPushButton()
            arrow.setIcon(_icon("arrow_right.svg"))
            arrow.setIconSize(QSize(16, 16))
            arrow.setFixedHeight(26)
            arrow.setToolTip("More jog steps")
            arrow.clicked.connect(self._next_step_page)
            self._step_row.addWidget(arrow)
            buttons.append(arrow)
        self._apply_segmented_row_style(buttons)

    def _read_increments(self, bridge):
        """[DISPLAY] INCREMENTS from the ini, e.g. `0.01, 0.1, 1, 10, 100`
        (an `mm` after a value is allowed); the built-in steps when unset."""
        text = bridge.read_ini_value("DISPLAY", "INCREMENTS")
        if not text:
            return list(_DEFAULT_INCREMENTS)
        increments = []
        for item in text.split(","):
            item = item.strip()
            number = item[:-2].strip() if item.lower().endswith("mm") else item
            try:
                value = float(number)
            except ValueError:
                value = 0.0
            if value > 0:
                increments.append(value)
            elif item:
                self._log_problem(f"[DISPLAY] INCREMENTS: ignored {item!r} (not a positive mm value)")
        return increments or list(_DEFAULT_INCREMENTS)

    def _set_jog_step(self, value):
        self.jog_step = value

    def _on_jog_pressed(self, axis, direction):
        # Continuous mode: press-and-hold drives motion for as long as
        # the button stays down (bridge.jog_start/jog_stop); any other
        # step size is a single click-to-move of that fixed distance
        # (bridge.jog_increment), same as before Continuous existed.
        # Whether this press started a continuous jog is remembered per
        # axis (not re-read from self.jog_step at release time) so
        # switching the step selector while a button is still held down
        # can't leave that axis jogging forever.
        # bridge.jog_start/jog_increment's velocity param is mm/s;
        # self.jog_feed (the Jog Feed slider/presets) is mm/min, matching
        # how feed rates are normally specified/labeled.
        velocity = self.jog_feed / 60.0
        continuous = self.jog_step == _CONTINUOUS_JOG_STEP
        guard = getattr(self, "_zone_guard", None)
        if guard is not None:
            # Jogs stop at a zone's edge (zone_guard.py).
            started = guard.jog(axis, direction, None if continuous else self.jog_step, velocity)
            if started and continuous:
                self._continuous_jog_axes.add(axis)
        elif continuous:
            self._continuous_jog_axes.add(axis)
            self.bridge.jog_start(axis, direction, velocity)
        else:
            self.bridge.jog_increment(axis, direction, self.jog_step, velocity)

    def _on_jog_released(self, axis):
        if axis in self._continuous_jog_axes:
            self._continuous_jog_axes.discard(axis)
            guard = getattr(self, "_zone_guard", None)
            if guard is not None:
                guard.release(axis)
            else:
                self.bridge.jog_stop(axis)

    def lend_jog_frame(self):
        """The jog section, taken out of this page for another one (the
        Zones page) - one set of jog controls, the same behaviour."""
        self._jogging_layout.removeWidget(self.jog_frame)
        return self.jog_frame

    def restore_jog_frame(self):
        if self._jogging_layout.indexOf(self.jog_frame) < 0:
            self._jogging_layout.addWidget(self.jog_frame)
            self.jog_frame.show()

    def set_zone_guard(self, guard):
        """Send every jog through `guard` (zone_guard.ZoneGuard)."""
        self._zone_guard = guard

    def eventFilter(self, watched, event):
        # Installed on the application: every event in the app comes
        # through here, so the common case returns at once (no call to the
        # base class, which only returns False).
        etype = event.type()
        if etype is _KEY_PRESS or etype is _KEY_RELEASE:
            return bool(self._handle_arrow_jog_key(event))
        if etype is _APP_DEACTIVATE:
            # A key held while the window loses focus never delivers its
            # release here, so the jog it started must be stopped now.
            self._stop_key_jogs()
        elif etype is _RESIZE and watched is self._problems_log.viewport():
            self._place_clear_problems_btn()
        return False

    def _handle_arrow_jog_key(self, event):
        key = event.key()
        if event.type() == QEvent.KeyRelease:
            if event.isAutoRepeat() or key not in self._key_jog_axes:
                return key in self._key_jog_axes
            self.stop_key_jog(key)
            return True

        # Only real keyboard presses here: the on-screen keyboard jogs
        # through start_key_jog/stop_key_jog directly (its synthesized
        # key events are for moving a text cursor). An open popup (the
        # viewport's M radial menu, a dropdown, ...) owns the arrows for
        # its own navigation.
        if (
            not event.spontaneous()
            or QApplication.activePopupWidget() is not None
            or focus_is_text_input()
        ):
            return False
        if event.isAutoRepeat() or key in self._key_jog_axes:
            return (key, bool(event.modifiers() & Qt.ControlModifier)) in _ARROW_JOG_KEYS
        return self.start_key_jog(key, bool(event.modifiers() & Qt.ControlModifier))

    def start_key_jog(self, key, ctrl=False):
        """Start jogging for a jog key (arrows, Page Up/Down; Ctrl+Up/Down
        for Z) - from the physical keyboard or the on-screen one. Returns
        False if `key` isn't a jog key. Pair with stop_key_jog(key)."""
        target = _ARROW_JOG_KEYS.get((key, ctrl))
        if target is None:
            return False
        if key in self._key_jog_axes:
            return True
        axis, direction = target
        if not all(self._axis_homed.get(a, False) for a in ("X", "Y", "Z")):
            # Keyboard jogs run in world (teleop) mode, which LinuxCNC
            # only allows once homed. Still consume the key: passing it on
            # lets Qt use the arrows to move focus between buttons, which
            # looks like the arrows "do nothing but switch buttons".
            self._log_problem("Home all axes before jogging with the keyboard.")
            return True
        self._key_jog_axes[key] = axis
        self._on_jog_pressed(axis, direction)
        return True

    def stop_key_jog(self, key):
        axis = self._key_jog_axes.pop(key, None)
        if axis is not None:
            self._on_jog_released(axis)

    def _stop_key_jogs(self):
        for axis in self._key_jog_axes.values():
            self._on_jog_released(axis)
        self._key_jog_axes.clear()

    def stop_all_jogs(self):
        """Stop every continuous jog this panel started (held buttons and
        keys) - before the panel is deleted, since a held button can't send
        its release afterwards."""
        self._stop_key_jogs()
        for axis in list(self._continuous_jog_axes):
            self._on_jog_released(axis)

    # -- Bottom console: Problems / Output / Terminal / MDI ---------------

    def _build_console_tabs(self):
        self._console_tabs = QTabWidget()
        self._console_tabs.setStyleSheet(TAB_STYLE)

        self._problems_log = self._build_log_view()
        self._output_log = self._build_log_view()

        mdi_tab, self.mdi_input = self._build_console_tab(
            "No MDI commands sent yet.", "MDI", self._send_mdi,
        )
        self._mdi_log = mdi_tab.findChild(QPlainTextEdit)
        terminal_tab, self.terminal_input = self._build_console_tab(
            "", "$", self._send_terminal,
        )
        self._terminal_log = terminal_tab.findChild(QPlainTextEdit)

        # MDI, Terminal, Output, Problems - MDI first and active by
        # default, since it's the console most jobs start a session with.
        self._console_tabs.addTab(mdi_tab, "MDI")
        self._console_tabs.addTab(terminal_tab, "Terminal")
        self._console_tabs.addTab(self._output_log, "Output")
        self._problems_tab_index = self._console_tabs.addTab(self._build_problems_tab(), "Problems")
        self._problems_badge = _CountBadge()
        # Wrapped for a little room before the tab's right edge; none on the
        # left, so the count sits right after "Problems".
        # Parented to the tab bar up front: setTabButton only reparents on
        # the C++ side, so a parentless widget stays Python-owned and gets
        # deleted with this local - leaving the tab bar a dangling pointer
        # that segfaults its next layout (QTabBar::tabSizeHint).
        badge_holder = QWidget(self._console_tabs.tabBar())
        badge_holder.setStyleSheet("background: transparent;")
        badge_layout = QHBoxLayout(badge_holder)
        badge_layout.setContentsMargins(0, 0, 4, 0)
        badge_layout.addWidget(self._problems_badge)
        self._console_tabs.tabBar().setTabButton(
            self._problems_tab_index, QTabBar.RightSide, badge_holder
        )

        self._console_tabs.setCurrentIndex(0)
        self._log(self._terminal_log, "Terminal connected.")
        return self._console_tabs

    # Logs can shrink to about two lines, so the console - not the page -
    # gives way when the column is short (the page then scrolls less).
    _LOG_MIN_HEIGHT = 36

    def _build_log_view(self):
        view = QPlainTextEdit()
        view.setReadOnly(True)
        view.setMinimumHeight(self._LOG_MIN_HEIGHT)
        view.setStyleSheet(
            "QPlainTextEdit {"
            f"background-color: {APP_BG}; color: {TEXT_COLOR}; "
            "border: none;"
            "}"
        )
        return view

    _CLEAR_BUTTON_HEIGHT = 32
    _CLEAR_BUTTON_MARGIN = 6

    def _build_problems_tab(self):
        """The Problems log with a small Clear button floating in its top
        right corner (shown only while there is something to clear), so the
        log keeps the tab's full height."""
        self._problems_log.setPlaceholderText("No problems.")
        self._clear_problems_btn = QPushButton(" Clear", self._problems_log)
        self._clear_problems_btn.setIcon(_icon("clear_trace.svg"))
        self._clear_problems_btn.setIconSize(QSize(16, 16))
        self._clear_problems_btn.setToolTip("Clear problems")
        self._clear_problems_btn.setStyleSheet(BUTTON_STYLE)
        # As wide as the text needs (after the style's padding).
        self._clear_problems_btn.setFixedHeight(self._CLEAR_BUTTON_HEIGHT)
        self._clear_problems_btn.setFixedWidth(self._clear_problems_btn.sizeHint().width())
        self._clear_problems_btn.clicked.connect(self.clear_problems)
        self._clear_problems_btn.hide()  # nothing to clear yet
        # Kept in the corner as the text area resizes - including when the
        # scroll bar shows up and narrows it (see eventFilter).
        self._problems_log.viewport().installEventFilter(self)
        self._place_clear_problems_btn()
        return self._problems_log

    def _place_clear_problems_btn(self):
        area = self._problems_log.viewport().geometry()  # left of the scroll bar
        x = area.right() + 1 - self._clear_problems_btn.width() - self._CLEAR_BUTTON_MARGIN
        self._clear_problems_btn.move(max(0, x), area.top() + self._CLEAR_BUTTON_MARGIN)
        self._clear_problems_btn.raise_()

    def clear_problems(self):
        """Empties the Problems tab and resets its count badge."""
        self._problems_log.clear()
        self._problem_count = 0
        self._last_problem = ""
        self._problems_badge.set_count(0)
        self._clear_problems_btn.hide()
        self.problemsChanged.emit(0, "", False)

    def show_problems(self):
        """Bring the console's Problems tab to the front (the top bar's
        Problems button)."""
        self._console_tabs.setCurrentIndex(self._problems_tab_index)

    def problems_state(self):
        """(count, newest message) of the Problems tab."""
        return self._problem_count, self._last_problem

    def _build_console_tab(self, placeholder_log_text, prompt_text, on_submit):
        """Builds one console tab: a read-only log view filling most of
        the tab, with a prompt+input+Send row pinned at the bottom -
        shared shape for both the MDI and Terminal tabs (see
        _build_console_tabs), which otherwise only differ in their
        prompt label and what happens when a line is submitted. Returns
        (tab_widget, input_widget); the caller reads the log view back
        out via tab_widget.findChild(QPlainTextEdit) since only the
        input needs to be kept around by name.
        """
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        log_view = self._build_log_view()
        if placeholder_log_text:
            log_view.setPlaceholderText(placeholder_log_text)
        layout.addWidget(log_view, stretch=1)

        input_row = QHBoxLayout()
        input_row.setContentsMargins(8, 4, 8, 4)
        input_row.setSpacing(6)

        prompt = QLabel(prompt_text)
        prompt.setStyleSheet(f"color: {AXIS_Y_COLOR}; font-weight: 700;")
        input_row.addWidget(prompt)

        line_edit = _HistoryLineEdit()
        line_edit.setPlaceholderText("Enter command ...")
        line_edit.setStyleSheet(
            "QLineEdit {"
            f"background-color: {APP_BG}; color: {TEXT_COLOR}; "
            f"border: 1px solid {BORDER}; border-radius: 4px; padding: 4px 8px;"
            "}"
        )
        line_edit.setFixedHeight(_SEND_BUTTON_SIZE[1])
        line_edit.returnPressed.connect(on_submit)
        input_row.addWidget(line_edit, stretch=1)

        send_btn = QPushButton("Send ")
        send_btn.setIcon(_icon("send.svg"))
        send_btn.setIconSize(QSize(20, 20))
        send_btn.setLayoutDirection(Qt.RightToLeft)  # icon after the text
        send_btn.setFixedSize(*_SEND_BUTTON_SIZE)
        send_btn.setStyleSheet(BUTTON_STYLE + " QPushButton { font-weight: 600; }")
        send_btn.clicked.connect(on_submit)
        input_row.addWidget(send_btn)

        layout.addLayout(input_row)
        return tab, line_edit

    def _send_mdi(self):
        line = self.mdi_input.text().strip()
        if not line:
            return
        self._log(self._mdi_log, f"> {line}")
        if self.bridge is not None and self.bridge.mdi(line) is False:
            # Refused before sending (a zone in the way): the reason is in
            # Problems; say here that the line did not run.
            self._log(self._mdi_log, "  refused - see Problems")
        self.mdi_input.record_submitted(line)
        self.mdi_input.clear()

    def _send_terminal(self):
        line = self.terminal_input.text().strip()
        if not line:
            return
        self._log(self._terminal_log, f"> {line}")
        if self.bridge is not None and self.bridge.mdi(line) is False:
            # Refused before sending (a zone in the way): the reason is in
            # Problems; say here that the line did not run.
            self._log(self._terminal_log, "  refused - see Problems")
        self.terminal_input.record_submitted(line)
        self.terminal_input.clear()

    def _log(self, view, message):
        # appendPlainText can't color part of a line, so the timestamp
        # and the message are inserted as two separately-formatted runs
        # instead - dimmer than the message text (DISABLED_TEXT, the
        # same muted gray used elsewhere for de-emphasized text) so the
        # message itself reads first.
        self._insert_entry(view, datetime.now().strftime("%H:%M:%S"), message)

    def _insert_entry(self, view, timestamp, message):
        cursor = view.textCursor()
        cursor.movePosition(QTextCursor.End)
        if not view.document().isEmpty():
            cursor.insertBlock()

        timestamp_format = QTextCharFormat()
        timestamp_format.setForeground(QColor(DISABLED_TEXT))
        cursor.insertText(timestamp, timestamp_format)

        message_format = QTextCharFormat()
        message_format.setForeground(QColor(TEXT_COLOR))
        cursor.insertText(f"  {message}", message_format)

        view.setTextCursor(cursor)
        view.ensureCursorVisible()

    def _log_problem(self, message):
        # Every problem shown is in the app's log too (Settings › Logs,
        # bug reports: app_log.py), where the known ones get explained.
        logging.getLogger("lyemna.problems").warning("%s", message)
        self._log(self._problems_log, message)
        self._problem_count += 1
        self._last_problem = str(message)
        self._problems_badge.set_count(self._problem_count, blink=True)
        self._clear_problems_btn.show()
        self._place_clear_problems_btn()
        self.problemLogged.emit(message)
        self.problemsChanged.emit(self._problem_count, self._last_problem, True)

    def log_problem(self, message):
        """Public entry point for other widgets (e.g. main_window.py
        reporting fixedside.py's Reset-blocked warning) to add an entry
        to the Problems tab without reaching into this class's internals."""
        self._log_problem(message)

    def log_output(self, message):
        """Add an entry to the Output tab (e.g. a TLS measurement)."""
        self._log(self._output_log, message)

    def log_snapshot(self):
        """The Problems/Output/Terminal entries as plain text, to carry them
        into the panel built for a new interface theme (restore_logs)."""
        return {
            "problems": self._problems_log.toPlainText(),
            "output": self._output_log.toPlainText(),
            "terminal": self._terminal_log.toPlainText(),
            "problem_count": self._problem_count,
            "last_problem": self._last_problem,
        }

    def restore_logs(self, snapshot):
        """Put back log_snapshot()'s entries, in this theme's colours. The
        problems are not announced again (no problemLogged, no blink)."""
        for key, view in (
            ("problems", self._problems_log),
            ("output", self._output_log),
            ("terminal", self._terminal_log),
        ):
            view.clear()
            for line in snapshot[key].splitlines():
                # Each entry is "HH:MM:SS  message" (see _log).
                timestamp, _, message = line.partition("  ")
                self._insert_entry(view, timestamp, message)
        self._problem_count = snapshot["problem_count"]
        self._last_problem = snapshot.get("last_problem", "")
        self._problems_badge.set_count(self._problem_count, blink=False)
        if self._problem_count:
            self._clear_problems_btn.show()
            self._place_clear_problems_btn()
        self.problemsChanged.emit(self._problem_count, self._last_problem, False)

    # -- Bridge wiring ------------------------------------------------------

    def bind(self, bridge):
        self.bridge = bridge
        QApplication.instance().installEventFilter(self)
        self._set_step_values(self._read_increments(bridge))

        for label, (axis, direction) in _JOG_AXES.items():
            btn = self._jog_buttons[label]
            btn.pressed.connect(
                lambda axis=axis, direction=direction: self._on_jog_pressed(axis, direction)
            )
            btn.released.connect(lambda axis=axis: self._on_jog_released(axis))
        # The compact Z+/Z- pair (see _build_jog_frame) duplicates the
        # fallback triplet's Z buttons for when the A/C cross is showing
        # instead - same axis/direction, just not in _JOG_AXES since it's
        # an extra pair of widgets rather than a new axis/label.
        self._jog_buttons["Z-pair+"].pressed.connect(lambda: self._on_jog_pressed("Z", 1))
        self._jog_buttons["Z-pair+"].released.connect(lambda: self._on_jog_released("Z"))
        self._jog_buttons["Z-pair-"].pressed.connect(lambda: self._on_jog_pressed("Z", -1))
        self._jog_buttons["Z-pair-"].released.connect(lambda: self._on_jog_released("Z"))

        self.position_dro.bind(bridge)
        for axis, btn in self._home_axis_buttons.items():
            joint = AXES.index(axis)
            btn.clicked.connect(lambda checked, j=joint: bridge.home(j))

        self._xy_stop_btn.clicked.connect(bridge.abort_program)
        self._ac_stop_btn.clicked.connect(bridge.abort_program)
        self._z_stop_btn.clicked.connect(bridge.abort_program)
        self._z_pair_stop_btn.clicked.connect(bridge.abort_program)

        bridge.homedChanged.connect(self._update_homed)
        bridge.extraHomedChanged.connect(self._set_axis_homed)
        bridge.homingChanged.connect(self._on_homing)
        bridge.machineOnChanged.connect(self._on_machine_on)
        bridge.errorReceived.connect(self._log_problem)

        bridge.axesChanged.connect(self._set_axes)

    def _update_homed(self, homed_x, homed_y, homed_z):
        for axis, homed in zip(("X", "Y", "Z"), (homed_x, homed_y, homed_z)):
            self._set_axis_homed(axis, homed)

    # -- Home button state: blink when homing is needed, green while homing

    _HOME_BLINK_MS = 500

    def _on_machine_on(self, on):
        if on != self._machine_on:
            self._machine_on = on
            self._update_home_state()

    def _on_homing(self, axes):
        self._homing_axes = tuple(axes)
        self._update_home_state()

    def _needs_homing(self):
        """The machine is on (Reset pressed) and an X/Y/Z axis isn't homed."""
        return self._machine_on and not all(self._axis_homed.get(a, False) for a in ("X", "Y", "Z"))

    def _update_home_state(self):
        # The button homes until the machine is homed, then goes home.
        if self._xyz_homed():
            self._home_caption_label.setText("Go Home")
            self._home_btn.setToolTip("Go to the home position: Z first, then X/Y")
        else:
            self._home_caption_label.setText("Home")
            self._home_btn.setToolTip("Home all axes")
        homing = self._homing_axes
        if homing or not self._needs_homing():
            self._home_blink_timer.stop()
            self._home_blink_lit = False
        elif not self._home_blink_timer.isActive():
            self._home_blink_lit = True  # lit at once, then blinks
            self._home_blink_timer.start()
        if homing:
            fill = HOMING_COLOR
        else:
            fill = HOME_NEEDED_COLOR if self._home_blink_lit else None
        self._paint_home_button(self._home_btn, (self._home_caption_label,), fill)
        for axis, btn in self._home_axis_buttons.items():
            self._paint_home_button(
                btn, (btn._home_letter_label, btn._home_state_label),
                HOMING_COLOR if axis in homing else None,
            )

    def _blink_home(self):
        self._home_blink_lit = not self._home_blink_lit
        self._update_home_state()

    @staticmethod
    def _paint_home_button(btn, labels, fill):
        """`fill` the button (dark text on it), or its normal look for None.
        Only restyled on a change: the bridge reports the state every poll."""
        if getattr(btn, "_home_fill", None) == fill:
            return
        btn._home_fill = fill
        if fill is None:
            btn.setStyleSheet(BUTTON_STYLE)
        else:
            btn.setStyleSheet(
                "QPushButton {"
                f"background-color: {fill}; border: 1px solid {fill}; border-radius: 4px; padding: 4px;"
                "}"
            )
        for label in labels:
            style = label.styleSheet()
            color = HOME_STATE_TEXT if fill is not None else TEXT_COLOR
            label.setStyleSheet(
                ";".join(p for p in style.split(";") if p.strip() and not p.strip().startswith("color:"))
                + f"; color: {color};"
            )

