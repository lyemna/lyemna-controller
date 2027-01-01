# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
from functools import partial
from pathlib import Path

from PySide6.QtCore import QDateTime, QProcess, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetrics, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QToolButton
from shiboken6 import isValid

from ..theme import (
    BRAND_BG,
    BRAND_TEXT,
    LOGO_FILL,
    LOGO_INK,
    PANEL_STYLE,
    TEXT_COLOR,
    TOGGLE_STYLE,
    APP_BG,
    STATUS_LOW,
    STATUS_MID,
    STATUS_HIGH,
    UI_ORANGE,
    START_LINE_TEXT,
    BUTTON_STYLE,
    UNIT_MM_COLOR,
    UNIT_MM_TEXT,
    UNIT_INCH_COLOR,
    UNIT_INCH_TEXT,
)
from .. import ui_hal
from ..version import APP_VERSION
from .icons import icon as _icon
from .machine_panel import CountBadge
from .project_bar import ProjectBar

_CPU_RAM_INTERVAL_MS = 2000
_WIFI_INTERVAL_MS = 5000
_BLUETOOTH_INTERVAL_MS = 5000
# A bluetoothctl that hasn't answered by then (e.g. bluetoothd not running)
# is stopped, so the next poll can run.
_STATUS_QUERY_TIMEOUT_MS = 3000
_MPG_INTERVAL_MS = 200

# Status icons: blue when on, white when off.
_ICON_ON_COLOR = STATUS_LOW
_ICON_OFF_COLOR = TEXT_COLOR
_ICON_SIZE = 20
_LOGO = Path(__file__).resolve().parent.parent / "icons" / "logo_01.png"
_LOGO_SIZE = 24

# The MPG badge reads lyemna-ui.mpg-on (bit, IN; see ui_hal.py). Net the
# pendant's enable signal to it in the POSTGUI_HALFILE - the pin only
# exists once this UI is running.



# MPG / Probe / TLS badges: tight sides so the three fit beside CPU/RAM.
_BADGE_PADDING = "1px 5px"


def _badge_style(on):
    """ON/OFF status badge: rapid-move colour when ON (the same as the
    Probe / TLS "wired" badge), plain app background when OFF."""
    bg, fg = (UI_ORANGE, _PROBE_TEXT) if on else (APP_BG, TEXT_COLOR)
    return (
        f"background-color: {bg}; color: {fg}; font-weight: 600;"
        f" padding: {_BADGE_PADDING}; border-radius: 4px;"
    )


# Dark text on the coloured (ON) badges in every theme: app_bg is light
# in the White theme and would not read on them.
_PROBE_TEXT = START_LINE_TEXT


def _probe_badge_style(bg, fg):
    """Probe badge: same shape as the ON/OFF badges, own colours."""
    return (
        f"background-color: {bg}; color: {fg}; font-weight: 600;"
        f" padding: {_BADGE_PADDING}; border-radius: 4px;"
    )


def _device_status_view(name, installed, hit):
    """(text, style, tooltip) of a probe-like badge (Probe, TLS).
    OFF (plain, app background): not wired on this machine. ON yellow:
    wired and free (rapid-move colour, like MPG ON). ON red: hit - outside a cycle that means something
    touches it, or the device is unplugged / off (many read as hit then).
    A hit on an unwired device can't happen, and is shown as OFF."""
    installed = bool(installed)
    hit = installed and bool(hit)
    if not installed:
        return f"{name}: OFF", _badge_style(False), f"No {name} on this machine"
    if hit:
        return f"{name}: ON", _probe_badge_style(STATUS_HIGH, _PROBE_TEXT), f"{name} hit"
    return f"{name}: ON", _probe_badge_style(UI_ORANGE, _PROBE_TEXT), f"{name} ready"


def _apply_status(label, status):
    text, style, tip = status
    label.setText(text)
    label.setStyleSheet(style)
    label.setToolTip(tip)


def _alive(*objects):
    """False while a status query's process is deleted with the top bar
    (at exit, or when the UI is rebuilt for a new theme): it then reports
    finished one last time, too late to read."""
    return all(isValid(obj) for obj in objects)

class _ElidedLabel(QLabel):
    """One line of text cut with "…" to the room it gets (the newest
    problem, beside the Problems button); the whole text is its tooltip.
    Tapping it does what the Problems button does."""

    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._full = ""
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.setCursor(Qt.PointingHandCursor)

    def set_full_text(self, text):
        self._full = " ".join(str(text).split())   # one line
        self.setToolTip(self._full)
        self._elide()

    def full_text(self):
        return self._full

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def _elide(self):
        # The style sheet's padding is inside contentsRect: cut to what is left.
        room = self.contentsRect().width() - 12
        self.setText(self.fontMetrics().elidedText(self._full, Qt.ElideRight, max(0, room)))

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if self._full and event.button() == Qt.LeftButton:
            self.clicked.emit()


def _unit_style(unit):
    """The unit button: accent blue for mm, orange for inch (theme.py)."""
    bg, fg = (UNIT_INCH_COLOR, UNIT_INCH_TEXT) if unit == "in" else (UNIT_MM_COLOR, UNIT_MM_TEXT)
    return (
        f"QPushButton {{ background-color: {bg}; color: {fg}; font-weight: 600;"
        f" padding: {_BADGE_PADDING}; border: none; border-radius: 4px; }}"
    )


class _StatusIcon(QLabel):
    """An on/off status shown as an icon, tinted by state; the tooltip
    names the state."""

    def __init__(self, icon_name, name, parent=None):
        super().__init__(parent)
        self._name = name
        self._pixmaps = {
            on: self._tinted(icon_name, _ICON_ON_COLOR if on else _ICON_OFF_COLOR)
            for on in (True, False)
        }
        self.setStyleSheet("padding: 0px 6px;")
        self._on = None
        self.set_on(False)

    def _tinted(self, icon_name, color):
        ratio = self.devicePixelRatioF()
        pixmap = QPixmap(QSize(_ICON_SIZE, _ICON_SIZE) * ratio)
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        _icon(icon_name).paint(painter, 0, 0, _ICON_SIZE, _ICON_SIZE)
        painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
        painter.fillRect(0, 0, _ICON_SIZE, _ICON_SIZE, QColor(color))
        painter.end()
        return pixmap

    def set_on(self, on):
        on = bool(on)
        if on == self._on:
            return
        self._on = on
        self.setPixmap(self._pixmaps[on])
        self.setToolTip(f"{self._name}: {'ON' if on else 'OFF'}")


# Usage% below this is STATUS_LOW, below this is STATUS_MID, at/above is
# STATUS_HIGH.
_STATUS_LOW_MAX = 50
_STATUS_MID_MAX = 80


def _status_color(percent):
    if percent < _STATUS_LOW_MAX:
        return STATUS_LOW
    if percent < _STATUS_MID_MAX:
        return STATUS_MID
    return STATUS_HIGH


def _usage_html(label, percent):
    color = _status_color(percent)
    return f'{label}: <span style="color:{color};">{percent:02d}%</span>'


def _read_cpu_times():
    """Aggregate CPU time counters from /proc/stat's first line, in
    USER_HZ ticks: (idle_ticks, total_ticks). No psutil dependency needed
    for a single-number CPU% readout."""
    with open("/proc/stat", encoding="ascii") as f:
        fields = f.readline().split()
    times = [int(t) for t in fields[1:]]
    idle = times[3] + times[4]  # idle + iowait
    return idle, sum(times)


def _read_ram_percent():
    values = {}
    with open("/proc/meminfo", encoding="ascii") as f:
        for line in f:
            key, _, rest = line.partition(":")
            if key in ("MemTotal", "MemAvailable"):
                values[key] = int(rest.strip().split()[0])
    total = values.get("MemTotal", 0)
    if not total:
        return None
    used = total - values.get("MemAvailable", 0)
    return round(100 * used / total)


def _logo_pixmap(color, size, ratio=1.0, fill=None):
    """The Lyemna head (icons/logo_01.png) as line art in `color`: the
    file's dark strokes kept, its white inside dropped, so it reads on any
    background; with `fill`, the inside painted in that colour instead.
    None when the file is missing."""
    image = QImage(str(_LOGO)).convertToFormat(QImage.Format_ARGB32)
    if image.isNull():
        return None
    px = int(round(size * ratio))
    image = image.scaled(px, px, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    target = QColor(color)
    inside = QColor(fill) if fill else None
    for y in range(image.height()):
        for x in range(image.width()):
            pixel = QColor.fromRgba(image.pixel(x, y))
            ink = 1.0 - pixel.lightnessF()  # 1 on a black stroke, 0 on white
            if inside is None:
                alpha = int(pixel.alpha() * ink)
                image.setPixel(x, y, QColor(target.red(), target.green(), target.blue(), alpha).rgba())
                continue
            # The inside's colour blended into the stroke's by its ink;
            # outside the head (transparent in the file) stays clear.
            mixed = [round(a + (b - a) * ink) for a, b in zip(inside.getRgb()[:3], target.getRgb()[:3])]
            image.setPixel(x, y, QColor(*mixed, pixel.alpha()).rgba())
    pixmap = QPixmap.fromImage(image)
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


# The small section buttons (Settings, Help) a narrow portrait screen
# moves here from the section row (set_compact): still a finger's size.
_SECTION_ICONS = (("Settings", "nav_settings.svg"), ("Help", "nav_help.svg"))
_SECTION_BUTTON_SIZE = QSize(40, 34)
_SECTION_ICON_SIZE = 22


class TopBarWidget(QFrame):
    # A section button tapped (the narrow layout's Settings / Help).
    sectionSelected = Signal(str)
    # The menu button left of the logo: show / hide the section buttons.
    sidebarToggled = Signal()
    # The Problems button (or the newest problem beside it) tapped.
    problemsRequested = Signal()
    # The unit tapped: switch the program units (G21 mm / G20 inch).
    unitToggleRequested = Signal()
    def _brand(self):
        """Logo + "Lyemna" on a light chip, the head filled with the
        theme's colour (dark blue, white on the White theme)."""
        chip = QFrame()
        chip.setObjectName("brand")
        chip.setStyleSheet(
            f"QFrame#brand {{ background-color: {BRAND_BG}; border-radius: 4px; margin: 0px 5px; }}"
        )
        self._brand_chip = chip
        row = QHBoxLayout(chip)
        row.setContentsMargins(6, 1, 10, 1)
        row.setSpacing(4)
        pixmap = _logo_pixmap(LOGO_INK, _LOGO_SIZE, self.devicePixelRatioF(), fill=LOGO_FILL)
        if pixmap is not None:
            mark = QLabel()
            mark.setPixmap(pixmap)
            mark.setStyleSheet("background: transparent;")
            row.addWidget(mark)
        name = QLabel("Lyemna")
        name.setStyleSheet(f"background: transparent; color: {BRAND_TEXT}; font-size: 17px; font-weight: 700;")
        row.addWidget(name)
        return chip

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(PANEL_STYLE)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(3)

        self.menu_btn = QToolButton()
        self.menu_btn.setToolTip("Show / hide the page buttons")
        self.menu_btn.setAccessibleName("Menu")
        self.menu_btn.setFixedSize(_SECTION_BUTTON_SIZE)
        self.menu_btn.setStyleSheet(BUTTON_STYLE.replace("QPushButton", "QToolButton")
                                    + " QToolButton { padding: 2px; }")
        themed = _icon("menu.svg")
        if themed is not None:
            self.menu_btn.setIcon(themed)
            self.menu_btn.setIconSize(QSize(_SECTION_ICON_SIZE, _SECTION_ICON_SIZE))
        else:
            self.menu_btn.setText("≡")
        self.menu_btn.clicked.connect(self.sidebarToggled.emit)
        layout.addWidget(self.menu_btn)

        layout.addWidget(self._brand())

        # Design and ncCam: File, Save, Undo, Redo and the project tabs in
        # the machine name's and the newest problem's place
        # (set_document_mode; ProjectController drives it). Its Start
        # button goes right after the brand.
        self.project_bar = ProjectBar(self)
        self.project_bar.hide()
        self.home_btn = self.project_bar.start_btn
        layout.addWidget(self.home_btn)
        self.home_btn.hide()

        version = self.version_label = QLabel(f"V{APP_VERSION}  |")
        version.setStyleSheet(f"color: {TEXT_COLOR}; font-weight: 500;")    
        layout.addWidget(version)

        machine_name = self.machine_label = QLabel("R1325 CNC Router")
        machine_name.setStyleSheet(
            f"color: {TEXT_COLOR}; font-weight: 500; padding: 0px 10px;"
        )
        layout.addWidget(machine_name)

        layout.addWidget(self.project_bar, stretch=1)
        self._document_mode = False

        # The newest problem, cut to the room left (it takes the stretch),
        # then the Problems button with its count: both open the Machine
        # page's Problems tab.
        self.last_problem_label = _ElidedLabel()
        self.last_problem_label.setStyleSheet(f"color: {STATUS_HIGH}; font-weight: 500; padding: 0px 6px;")
        self.last_problem_label.clicked.connect(self.problemsRequested.emit)
        layout.addWidget(self.last_problem_label, stretch=1)

        self.problems_btn = QPushButton("Problems")
        self.problems_btn.setToolTip("Open the Problems tab (Machine page)")
        self.problems_btn.setCursor(Qt.PointingHandCursor)
        self.problems_btn.setMinimumHeight(_SECTION_BUTTON_SIZE.height())
        self.problems_btn.setStyleSheet(
            f"QPushButton {{ background: transparent; color: {TEXT_COLOR}; font-weight: 500;"
            f" border: none; padding: 0px 32px 0px 6px; text-align: left; }}"
        )
        self.problems_badge = CountBadge(self.problems_btn)
        self.problems_btn.clicked.connect(self.problemsRequested.emit)
        layout.addWidget(self.problems_btn)
        self.set_problems(0, "", False)

        # Room between Problems and the system readouts. The gaps and side
        # paddings shrink on a narrow (portrait) screen: _gaps / _paddings,
        # see set_compact.
        self._gaps = []
        self._add_gap(layout, 14)

        self.cpu_label = QLabel("CPU: --%")
        self.cpu_label.setTextFormat(Qt.TextFormat.RichText)
        self._cpu_style = f"color: {TEXT_COLOR}; font-weight: 500; padding: 0px %dpx;"
        layout.addWidget(self.cpu_label)

        self.ram_label = QLabel("RAM: --%")
        self.ram_label.setTextFormat(Qt.TextFormat.RichText)
        self.ram_label.setStyleSheet(f"color: {TEXT_COLOR}; font-weight: 500;")
        layout.addWidget(self.ram_label)

        # The unit, just before the MPG badge.
        self._add_gap(layout, 8)
        self._compact = False
        self.unit = None
        self.unit_btn = QPushButton("Unit: --")
        self.unit_btn.setToolTip("Tap to switch between mm (G21) and inch (G20)")
        self.unit_btn.setCursor(Qt.PointingHandCursor)
        self.unit_btn.setMinimumHeight(28)
        self.unit_btn.setStyleSheet(_unit_style("mm"))
        self.unit_btn.clicked.connect(self.unitToggleRequested.emit)
        layout.addWidget(self.unit_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        self.set_unit("--")
        self._add_gap(layout, 6)

        # Left to right: MPG, Probe, TLS (ON/OFF badges), then the Wi-Fi and
        # Bluetooth icons.
        self.mpg_label = QLabel()
        layout.addWidget(self.mpg_label, 0, Qt.AlignmentFlag.AlignVCenter)
        self._mpg_on = None
        self._set_mpg_on(False)

        # Probe: wired on this machine or not, and hit or not (see
        # bridge.probeStatusChanged). TLS: the tool length sensor's input.
        self.probe_label = QLabel()
        layout.addWidget(self.probe_label, 0, Qt.AlignmentFlag.AlignVCenter)
        self.tls_label = QLabel()
        layout.addWidget(self.tls_label, 0, Qt.AlignmentFlag.AlignVCenter)
        self._probe_status = None
        self._tls_status = None
        self.set_probe_status(False, False)
        self.set_tls_status(False, False)

        self.wifi_icon = _StatusIcon("wifi.svg", "Wi-Fi")
        layout.addWidget(self.wifi_icon)
        self.bluetooth_icon = _StatusIcon("bluetooth.svg", "Bluetooth")
        layout.addWidget(self.bluetooth_icon)

        self.datetime_label = QLabel()
        self._clock_style = f"color: {TEXT_COLOR}; font-weight: 600; padding: 0px %dpx;"
        layout.addWidget(self.datetime_label)

        # Design and ncCam: the version at the right end, in place of the
        # readouts above and of the left one (set_document_mode); no
        # machine name there (a part isn't tied to a machine).
        self.document_version_label = QLabel(f"V{APP_VERSION}")
        self.document_version_label.setStyleSheet(
            f"color: {TEXT_COLOR}; font-weight: 500; padding: 0px 10px;")
        self.document_version_label.hide()
        layout.addWidget(self.document_version_label)

        self._section_buttons = {}
        style = TOGGLE_STYLE.replace("QPushButton", "QToolButton") + " QToolButton { padding: 2px; }"
        for name, icon_file in _SECTION_ICONS:
            button = QToolButton()
            button.setToolTip(name)
            button.setAccessibleName(name)
            button.setFixedSize(_SECTION_BUTTON_SIZE)
            button.setStyleSheet(style)
            themed = _icon(icon_file)
            if themed is not None:
                button.setIcon(themed)
                button.setIconSize(QSize(_SECTION_ICON_SIZE, _SECTION_ICON_SIZE))
            else:
                button.setText(name)
            # Help is a page: it shows as checked while open. Settings
            # opens over the window and is never "the current section".
            button.setCheckable(name != "Settings")
            button.clicked.connect(partial(self.sectionSelected.emit, name))
            button.setVisible(False)
            layout.addWidget(button)
            self._section_buttons[name] = button

        self._apply_spacing()

        self._clock_timer = QTimer(self)
        self._clock_timer.setInterval(1000)
        self._clock_timer.timeout.connect(self._update_datetime)
        self._clock_timer.start()
        self._update_datetime()

        self._prev_cpu_times = None
        self._sysstat_timer = QTimer(self)
        self._sysstat_timer.setInterval(_CPU_RAM_INTERVAL_MS)
        self._sysstat_timer.timeout.connect(self._update_system_stats)
        self._sysstat_timer.start()
        self._update_system_stats()

        # nmcli runs out-of-process (QProcess, non-blocking) so a slow or
        # stalled call can't freeze the UI thread; wifi status changes
        # rarely, so it's polled less often than CPU/RAM.
        self._wifi_proc = None
        self._wifi_timer = QTimer(self)
        self._wifi_timer.setInterval(_WIFI_INTERVAL_MS)
        self._wifi_timer.timeout.connect(self._poll_wifi)
        self._wifi_timer.start()
        self._poll_wifi()

        self._bluetooth_proc = None
        self._bluetooth_timer = QTimer(self)
        self._bluetooth_timer.setInterval(_BLUETOOTH_INTERVAL_MS)
        self._bluetooth_timer.timeout.connect(self._poll_bluetooth)
        self._bluetooth_timer.start()
        self._poll_bluetooth()

        self._hal_comp = ui_hal.component()
        if self._hal_comp is not None:
            self._mpg_timer = QTimer(self)
            self._mpg_timer.setInterval(_MPG_INTERVAL_MS)
            self._mpg_timer.timeout.connect(self._poll_mpg)
            self._mpg_timer.start()

    def _add_gap(self, layout, width):
        layout.addSpacing(width)
        self._gaps.append((layout.itemAt(layout.count() - 1).spacerItem(), width))

    def _apply_spacing(self):
        """Wide gaps and paddings, or the tight ones of a narrow screen:
        a portrait 1080 px screen has no room for the wide ones once its
        Settings / Help buttons sit here (about 1120 px wide, 1010 tight)."""
        tight = self._compact
        for spacer, width in self._gaps:
            spacer.changeSize(0 if self._document_mode else (min(width, 4) if tight else width), 0)
        self.cpu_label.setStyleSheet(self._cpu_style % (4 if tight else 10))
        self.datetime_label.setStyleSheet(self._clock_style % (4 if tight else 10))
        self._brand_chip.setStyleSheet(
            f"QFrame#brand {{ background-color: {BRAND_BG}; border-radius: 4px;"
            f" margin: 0px {2 if tight else 5}px; }}"
        )
        self.set_unit(self.unit)
        self.layout().invalidate()

    def set_compact(self, compact):
        """Narrow screen: show the Settings / Help buttons, and drop the
        version and machine name to make room for them (the version is
        also in Help › About). The gaps tighten and the unit shows without
        its "Unit:" label."""
        for button in self._section_buttons.values():
            button.setVisible(compact)
        self._compact = bool(compact)
        self.version_label.setVisible(not compact and not self._document_mode)
        self.machine_label.setVisible(not compact and not self._document_mode)
        self._apply_spacing()

    def _status_widgets(self):
        """The machine readouts right of the project strip's place: not
        needed while drawing a part or making a program."""
        return (self.last_problem_label, self.problems_btn, self.cpu_label, self.ram_label, self.unit_btn,
                self.mpg_label, self.probe_label, self.tls_label, self.wifi_icon, self.bluetooth_icon,
                self.datetime_label)

    def set_document_mode(self, on):
        """Design and ncCam: the project strip, and only the machine's name
        on the right; the problem, CPU / RAM, unit, MPG / Probe / TLS,
        Wi-Fi / Bluetooth and clock show again on the other pages."""
        on = bool(on)
        if on == self._document_mode:
            return
        self._document_mode = on
        self.project_bar.setVisible(on)
        self.home_btn.setVisible(on)
        self.machine_label.setVisible(not on and not self._compact)
        for widget in self._status_widgets():
            widget.setVisible(not on)
        self.document_version_label.setVisible(on)
        self.version_label.setVisible(not on and not self._compact)
        for spacer, width in self._gaps:
            spacer.changeSize(0 if on else (min(width, 4) if self._compact else width), 0)
        self.layout().invalidate()

    def document_mode(self):
        return self._document_mode

    def set_active_section(self, name):
        for section, button in self._section_buttons.items():
            if button.isCheckable():
                button.setChecked(section == name)

    def _poll_mpg(self):
        try:
            self._set_mpg_on(bool(self._hal_comp[ui_hal.MPG_PIN]))
        except Exception:
            self._set_mpg_on(False)

    def _set_mpg_on(self, on):
        if on == self._mpg_on:
            return
        self._mpg_on = on
        self.mpg_label.setText("MPG: ON" if on else "MPG: OFF")
        self.mpg_label.setStyleSheet(_badge_style(on))

    def _update_datetime(self):
        now = QDateTime.currentDateTime()
        self.datetime_label.setText(now.toString("hh:mm AP"))

    def set_unit(self, unit):
        self.unit = unit
        self.unit_btn.setText(str(unit) if self._compact else f"Unit: {unit}")
        self.unit_btn.setStyleSheet(_unit_style(unit))
        # A button sizes to its text before its style's padding and bold
        # font: give it the room ("Unit: inch" or "Unit: mm" alike).
        bold = self.unit_btn.font()
        bold.setBold(True)
        self.unit_btn.setFixedWidth(QFontMetrics(bold).horizontalAdvance(self.unit_btn.text()) + 28)

    def set_problems(self, count, last, new=False):
        """The Problems tab's count (badge, blinking on a new one) and its
        newest message beside the button (MachinePanel.problemsChanged)."""
        self.problems_badge.set_count(int(count), blink=bool(new))
        self.last_problem_label.set_full_text(last if count else "")
        self._place_problems_badge()

    def _place_problems_badge(self):
        # Right after the word, centred on the button's height.
        text_w = self.problems_btn.fontMetrics().horizontalAdvance(self.problems_btn.text())
        self.problems_btn.setFixedWidth(6 + text_w + 6 + self.problems_badge.width() + 2)
        self.problems_badge.move(6 + text_w + 6, (self.problems_btn.height() - self.problems_badge.height()) // 2)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_problems_badge()

    def _update_system_stats(self):
        try:
            idle, total = _read_cpu_times()
            if self._prev_cpu_times is not None:
                prev_idle, prev_total = self._prev_cpu_times
                delta_total = total - prev_total
                if delta_total > 0:
                    busy = 1 - (idle - prev_idle) / delta_total
                    self.cpu_label.setText(_usage_html("CPU", round(100 * busy)))
            self._prev_cpu_times = (idle, total)
        except OSError:
            self.cpu_label.setText("CPU: --%")

        try:
            ram_percent = _read_ram_percent()
            self.ram_label.setText(
                _usage_html("RAM", ram_percent) if ram_percent is not None else "RAM: --%"
            )
        except OSError:
            self.ram_label.setText("RAM: --%")

    def set_probe_status(self, installed, hit):
        """3D probe badge, see _device_status_view."""
        status = _device_status_view("Probe", installed, hit)
        if status != self._probe_status:
            self._probe_status = status
            _apply_status(self.probe_label, status)

    def set_tls_status(self, installed, hit):
        """Tool length sensor badge, see _device_status_view."""
        status = _device_status_view("TLS", installed, hit)
        if status != self._tls_status:
            self._tls_status = status
            _apply_status(self.tls_label, status)

    def shutdown(self):
        """Stop the status queries before the bar is deleted (exit, or a UI
        rebuilt for a new theme), so no nmcli/bluetoothctl is left running."""
        for timer in (self._wifi_timer, self._bluetooth_timer, getattr(self, "_mpg_timer", None)):
            if timer is not None:
                timer.stop()
        for proc in (self._wifi_proc, self._bluetooth_proc):
            if proc is not None and isValid(proc):
                proc.kill()
                proc.waitForFinished(500)

    def _poll_wifi(self):
        if self._wifi_proc is not None:
            return  # previous query hasn't returned yet - skip this tick
        proc = QProcess(self)
        proc.finished.connect(lambda *_: self._handle_wifi_result(proc))
        proc.errorOccurred.connect(lambda *_: self._handle_wifi_result(proc))
        self._wifi_proc = proc
        # Device state only (TYPE:STATE per device) - unlike
        # `dev wifi list`, this never triggers a Wi-Fi scan.
        proc.start("nmcli", ["-t", "-f", "TYPE,STATE", "dev"])

    def _handle_wifi_result(self, proc):
        if not _alive(self, proc):
            return
        self._wifi_proc = None
        ok = proc.exitStatus() == QProcess.ExitStatus.NormalExit and proc.exitCode() == 0
        output = bytes(proc.readAllStandardOutput()).decode("utf-8", "replace") if ok else ""
        proc.deleteLater()

        # "wifi:connected" for an associated Wi-Fi device; anything else
        # (disconnected, unavailable, no Wi-Fi device, nmcli missing) is OFF.
        connected = any(
            line.strip() == "wifi:connected" for line in output.splitlines()
        )
        self.wifi_icon.set_on(connected)

    def _poll_bluetooth(self):
        if self._bluetooth_proc is not None:
            return
        proc = QProcess(self)
        proc.finished.connect(lambda *_: self._handle_bluetooth_result(proc))
        proc.errorOccurred.connect(lambda *_: self._handle_bluetooth_result(proc))
        self._bluetooth_proc = proc
        proc.start("bluetoothctl", ["show"])
        # Tied to proc: dropped if proc (or this bar) is deleted first.
        QTimer.singleShot(_STATUS_QUERY_TIMEOUT_MS, proc, proc.kill)

    def _handle_bluetooth_result(self, proc):
        if not _alive(self, proc) or self._bluetooth_proc is not proc:
            return  # already handled (errorOccurred and finished both fire)
        self._bluetooth_proc = None
        ok = proc.exitStatus() == QProcess.ExitStatus.NormalExit and proc.exitCode() == 0
        output = bytes(proc.readAllStandardOutput()).decode("utf-8", "replace") if ok else ""
        proc.deleteLater()
        # "Powered: yes" for an enabled adapter; no adapter / no bluetoothctl
        # / powered off are all OFF.
        powered = any(
            line.strip().lower() == "powered: yes" for line in output.splitlines()
        )
        self.bluetooth_icon.set_on(powered)
