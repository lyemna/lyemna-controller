# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
from functools import partial

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QSpinBox,
    QFormLayout,
    QGridLayout,
    QLabel,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import camera_config, toolpath_colors
from ..theme import (
    ACCENT,
    ACTIVE_UI_THEME,
    BORDER,
    BUTTON_BG,
    BUTTON_HOVER,
    BUTTON_STYLE,
    CHECKBOX_STYLE,
    DISABLED_TEXT,
    TEXT_COLOR,
    TEXT_STRONG,
    TOOLPATH_COLOR_DEFAULTS,
)
from ..viewport_config import (
    load_visibility,
    save_visibility,
    reset_visibility,
    load_globals,
    save_globals,
    reset_globals,
    MAX_STOCK_TRANSPARENCY,
    clamp_stock_transparency,
)

# Every checkable item in the viewport's View menu, in the same order -
# including the ones with no backing feature yet (
# path_dimensions, coordinates, machine_bounds), matching that menu's
# checkbox stub state 1:1 so this settings page mirrors it exactly.
_VISIBILITY_ITEMS = [
    ("grid", "Show Grid"),
    ("fine_grid", "Show Fine Grid (1)"),
    ("grid_numbers", "Show Grid Numbers"),
    ("gizmo", "Show Gizmo"),
    ("tool", "Show Tool"),
    ("toolpath", "Show Toolpath"),
    ("path_dimensions", "Show Path Dimensions"),
    ("coordinates", "Show Coordinates"),
    ("legend", "Show Legend"),
    ("machine_bounds", "Show Machine Bounds"),
    ("zones", "Show Zones"),
    ("tool_slots", "Show Tool Slots"),
    ("view_panel", "Show View Panel (Top/Front/Side/Perspective)"),
    ("navigation_panel", "Show Navigation Panel (Orbit/Pan/Zoom)"),
]

_TAB_STYLE = (
    "QTabWidget::pane {"
    f"border: 1px solid {BORDER}; border-radius: 4px; top: -1px;"
    "}"
    "QTabBar::tab {"
    f"background-color: transparent; color: {TEXT_COLOR}; "
    "padding: 6px 14px; border: none; border-bottom: 2px solid transparent;"
    "}"
    "QTabBar::tab:selected {"
    f"color: {TEXT_STRONG}; border-bottom: 2px solid {ACCENT};"
    "}"
    f"QTabBar::tab:hover:!selected {{ color: {TEXT_STRONG}; }}"
)

_COMBO_STYLE = (
    "QComboBox {"
    f"background-color: {BUTTON_BG}; color: {TEXT_COLOR}; "
    f"border: 1px solid {BORDER}; border-radius: 4px; padding: 4px 6px;"
    "}"
    f"QComboBox:hover {{ background-color: {BUTTON_HOVER}; }}"
    "QComboBox QAbstractItemView {"
    f"background-color: {BUTTON_BG}; color: {TEXT_COLOR}; "
    f"selection-background-color: {BUTTON_HOVER};"
    "}"
)

_SPINBOX_STYLE = (
    "QDoubleSpinBox, QSpinBox {"
    f"background-color: {BUTTON_BG}; color: {TEXT_COLOR}; "
    f"border: 1px solid {BORDER}; border-radius: 4px; padding: 4px 6px;"
    "}"
    f"QDoubleSpinBox:hover {{ background-color: {BUTTON_HOVER}; }}"
)


class Viewport3DSettingsPage(QWidget):
    """3D Viewport settings: a "Visibility" tab (default on/off state for
    the View menu's show/hide toggles) and a "Global" tab (viewport-wide
    settings that aren't simple show/hide, e.g. the origin gizmo's
    style). Both persisted via QSettings (see viewport_config.py) and
    applied to a new Viewport3DWidget at startup; the user can still
    change any of these per-session from the viewport's own View menu.
    """

    # Saved path colours differ from before: the main window rebuilds the
    # UI so the 3D views, the legend and ncCam pick them up.
    toolpathColorsChanged = Signal()
    # Saved a new Smooth lines choice: the 3D views apply it at once.
    smoothLinesChanged = Signal(bool)
    # Saved a new vise stock transparency (percent): the 3D view redraws it.
    stockTransparencyChanged = Signal(int)

    _SWATCH_SIZE = (72, 36)

    def __init__(self, parent=None):
        super().__init__(parent)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(8)

        heading = QLabel("3D View")
        heading.setStyleSheet(f"color: {TEXT_COLOR}; font-size: 16px; font-weight: 700;")
        root.addWidget(heading)

        self._tabs = QTabWidget()
        self._tabs.setStyleSheet(_TAB_STYLE)
        self._tabs.addTab(self._build_visibility_tab(), "Visibility")
        self._tabs.addTab(self._build_global_tab(), "Global")
        self._tabs.addTab(self._build_camera_tab(), "Camera")
        self._tabs.addTab(self._build_colors_tab(), "Colors")
        root.addWidget(self._tabs, stretch=1)

    def add_tab(self, page, title):
        """Another page's settings as a tab here (the settings dialog adds
        Tools: it only changes how the tool is drawn in the 3D views). That
        page keeps its own save/revert; reset_to_defaults resets it too."""
        if hasattr(page, "reset_to_defaults"):
            self._tools_tab = page
        self._tabs.addTab(page, title)

    def show_tab(self, page):
        self._tabs.setCurrentWidget(page)

    def _build_visibility_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        intro = QLabel("Default visibility for the viewport's View menu when the app starts.")
        intro.setWordWrap(True)
        intro.setStyleSheet(f"color: {TEXT_COLOR};")
        layout.addWidget(intro)

        layout.addSpacing(4)

        self._visibility = load_visibility()
        self._checkboxes = {}
        for key, label in _VISIBILITY_ITEMS:
            checkbox = QCheckBox(label)
            checkbox.setStyleSheet(CHECKBOX_STYLE)
            checkbox.setChecked(self._visibility.get(key, True))
            layout.addWidget(checkbox)
            self._checkboxes[key] = checkbox

        layout.addStretch(1)

        reset_btn = QPushButton("Reset to Defaults")
        reset_btn.setStyleSheet(BUTTON_STYLE)
        reset_btn.clicked.connect(self._on_reset_visibility)
        layout.addWidget(reset_btn)

        return tab

    def _build_global_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        intro = QLabel("Viewport-wide defaults that aren't simple show/hide toggles.")
        intro.setWordWrap(True)
        intro.setStyleSheet(f"color: {TEXT_COLOR};")
        layout.addWidget(intro)

        layout.addSpacing(4)

        form = QFormLayout()
        form.setSpacing(10)

        self._globals = load_globals()
        # What the 3D views show now (save emits only a real change).
        self._applied_smooth_lines = self._globals["smooth_lines"]
        self._applied_stock_transparency = self._globals["stock_transparency"]

        self._gizmo_style_combo = QComboBox()
        self._gizmo_style_combo.setStyleSheet(_COMBO_STYLE)
        self._gizmo_style_combo.addItem("3D Axes", False)
        self._gizmo_style_combo.addItem("Crosshair (red X / green Y)", True)
        idx = self._gizmo_style_combo.findData(self._globals.get("gizmo_crosshair", False))
        self._gizmo_style_combo.setCurrentIndex(idx if idx >= 0 else 0)
        form.addRow("Origin Gizmo Style", self._gizmo_style_combo)

        self._grid_number_scale_spin = QDoubleSpinBox()
        self._grid_number_scale_spin.setStyleSheet(_SPINBOX_STYLE)
        self._grid_number_scale_spin.setRange(0.5, 3.0)
        self._grid_number_scale_spin.setSingleStep(0.1)
        self._grid_number_scale_spin.setDecimals(1)
        self._grid_number_scale_spin.setSuffix("x")
        self._grid_number_scale_spin.setValue(self._globals.get("grid_number_scale", 1.0))
        form.addRow("Grid Number Size", self._grid_number_scale_spin)

        # Anti-aliasing: smooth lines instead of stair-stepped pixels, at a
        # little frame time on the Pi (viewport_config "smooth_lines").
        self._smooth_lines_combo = QComboBox()
        self._smooth_lines_combo.setStyleSheet(_COMBO_STYLE)
        self._smooth_lines_combo.addItem("On (smooth)", True)
        self._smooth_lines_combo.addItem("Off (fastest)", False)
        idx = self._smooth_lines_combo.findData(self._globals.get("smooth_lines", True))
        self._smooth_lines_combo.setCurrentIndex(idx if idx >= 0 else 0)
        form.addRow("Smooth Lines", self._smooth_lines_combo)

        # Designed parts (Design > Send to ncCam) are meshed for ncCam's 3D
        # view at this quality; Fine is smoother but heavier on the Pi.
        self._mesh_quality_combo = QComboBox()
        self._mesh_quality_combo.setStyleSheet(_COMBO_STYLE)
        for key, label in (("draft", "Draft (fastest)"), ("normal", "Normal"), ("fine", "Fine (smoothest)")):
            self._mesh_quality_combo.addItem(label, key)
        idx = self._mesh_quality_combo.findData(self._globals.get("part_mesh_quality", "normal"))
        self._mesh_quality_combo.setCurrentIndex(idx if idx >= 0 else 1)
        form.addRow("Designed Part Smoothness", self._mesh_quality_combo)

        # ncCam's simulated stock: its grid. Finer shows small details
        # (engraving, V-bit walls) but cuts and draws slower on the Pi.
        self._sim_detail_combo = QComboBox()
        self._sim_detail_combo.setStyleSheet(_COMBO_STYLE)
        for key, label in (("fast", "Fast (coarse)"), ("normal", "Normal"),
                           ("fine", "Fine (slower)"), ("finest", "Finest (slowest)")):
            self._sim_detail_combo.addItem(label, key)
        idx = self._sim_detail_combo.findData(self._globals.get("nccam_sim_detail", "normal"))
        self._sim_detail_combo.setCurrentIndex(idx if idx >= 0 else 1)
        form.addRow("ncCam Simulation Detail", self._sim_detail_combo)

        # A stock held in a vise zone (Zones page): see-through by this
        # much, so the parallels and jaws behind it show.
        self._stock_transparency_spin = QSpinBox()
        self._stock_transparency_spin.setStyleSheet(_SPINBOX_STYLE)
        self._stock_transparency_spin.setRange(0, MAX_STOCK_TRANSPARENCY)
        self._stock_transparency_spin.setSingleStep(5)
        self._stock_transparency_spin.setSuffix(" %")
        self._stock_transparency_spin.setMinimumHeight(34)
        self._stock_transparency_spin.setValue(self._globals["stock_transparency"])
        form.addRow("Vise Stock Transparency", self._stock_transparency_spin)

        layout.addLayout(form)
        layout.addStretch(1)

        reset_btn = QPushButton("Reset to Defaults")
        reset_btn.setStyleSheet(BUTTON_STYLE)
        reset_btn.clicked.connect(self._on_reset_globals)
        layout.addWidget(reset_btn)

        return tab

    # -- Camera ---------------------------------------------------------------

    def _build_camera_tab(self):
        """How the 3D views move under a drag or the wheel: the machine
        view, ncCam's and the CAD Kernel's Design view alike
        (camera_config; applied at Save, no restart)."""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        intro = QLabel(
            "How fast the 3D views orbit, pan and zoom, and whether they move "
            "smoothly: with Smooth Camera on, the view glides on after you let "
            "go of a quick drag, and a wheel zoom eases in."
        )
        intro.setWordWrap(True)
        intro.setStyleSheet(f"color: {TEXT_COLOR};")
        layout.addWidget(intro)
        layout.addSpacing(4)

        form = QFormLayout()
        form.setSpacing(10)
        self._camera_spins = {}
        for key, label in (("orbit_speed", "Orbit Speed"), ("pan_speed", "Pan Speed"),
                           ("zoom_speed", "Zoom Speed")):
            spin = QSpinBox()
            spin.setStyleSheet(_SPINBOX_STYLE)
            spin.setRange(camera_config.SPEED_MIN, camera_config.SPEED_MAX)
            spin.setSingleStep(camera_config.SPEED_STEP)
            spin.setSuffix(" %")
            spin.setMinimumHeight(34)
            self._camera_spins[key] = spin
            form.addRow(label, spin)

        self._camera_smooth_combo = QComboBox()
        self._camera_smooth_combo.setStyleSheet(_COMBO_STYLE)
        self._camera_smooth_combo.setMinimumHeight(34)
        self._camera_smooth_combo.addItem("On (glide and eased zoom)", True)
        self._camera_smooth_combo.addItem("Off (stops with the mouse)", False)
        form.addRow("Smooth Camera", self._camera_smooth_combo)

        # 0 %: no glide (the zoom still eases while Smooth Camera is on).
        glide = QSpinBox()
        glide.setStyleSheet(_SPINBOX_STYLE)
        glide.setRange(camera_config.GLIDE_MIN, camera_config.GLIDE_MAX)
        glide.setSingleStep(10)
        glide.setSuffix(" %")
        glide.setMinimumHeight(34)
        self._camera_spins["glide"] = glide
        form.addRow("Glide After Release", glide)
        self._camera_smooth_combo.currentIndexChanged.connect(self._show_camera_glide)

        layout.addLayout(form)
        layout.addStretch(1)

        reset_btn = QPushButton("Reset to Defaults")
        reset_btn.setStyleSheet(BUTTON_STYLE)
        reset_btn.clicked.connect(self._on_reset_camera)
        layout.addWidget(reset_btn)

        self._show_camera(camera_config.load())
        return tab

    def _show_camera(self, values):
        values = camera_config.clean(values)
        for key, spin in self._camera_spins.items():
            spin.setValue(values[key])
        idx = self._camera_smooth_combo.findData(values["smooth"])
        self._camera_smooth_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self._show_camera_glide()

    def _show_camera_glide(self, *_):
        # The glide is part of the smooth motion: nothing to set without it.
        self._camera_spins["glide"].setEnabled(bool(self._camera_smooth_combo.currentData()))

    def _camera_values(self):
        values = {key: spin.value() for key, spin in self._camera_spins.items()}
        values["smooth"] = bool(self._camera_smooth_combo.currentData())
        return camera_config.clean(values)

    def _on_reset_camera(self):
        # Shown only; saved (and the views told) at Save, as the others.
        self._show_camera(camera_config.DEFAULTS)

    # -- Colors ---------------------------------------------------------------

    def _build_colors_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        intro = QLabel(
            f"Path colours in the 3D views, for the {ACTIVE_UI_THEME} theme. Tap a colour "
            "to change it. Applied at Save."
        )
        intro.setWordWrap(True)
        intro.setStyleSheet(f"color: {TEXT_COLOR};")
        layout.addWidget(intro)

        # Two columns, so the page stays as tall as the other tabs: the
        # move colours, and the program's tools (in the order it loads
        # them; their cutting moves and their rack SLOT box).
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(6)
        self._swatches = {}
        self._default_buttons = {}
        slot_keys = {key for key, _label in toolpath_colors.SLOT_KEYS}
        columns = (
            ("Moves", [(k, l) for k, l in toolpath_colors.KEYS if k not in slot_keys], 0),
            ("Slots", list(toolpath_colors.SLOT_KEYS), 4),
        )
        for heading, items, col in columns:
            title = QLabel(heading)
            title.setStyleSheet(f"color: {TEXT_STRONG}; font-weight: 700;")
            grid.addWidget(title, 0, col, 1, 3)
            for row, (key, label) in enumerate(items, start=1):
                name = QLabel(label)
                name.setStyleSheet(f"color: {TEXT_COLOR};")
                grid.addWidget(name, row, col)
                swatch = QPushButton()
                swatch.setFixedSize(*self._SWATCH_SIZE)
                swatch.clicked.connect(partial(self._pick_color, key))
                grid.addWidget(swatch, row, col + 1)
                reset = QPushButton("Default")
                reset.setStyleSheet(BUTTON_STYLE)
                reset.setMinimumHeight(self._SWATCH_SIZE[1])
                reset.clicked.connect(partial(self._set_color, key, None))
                grid.addWidget(reset, row, col + 2)
                self._swatches[key] = swatch
                self._default_buttons[key] = reset
        grid.setColumnMinimumWidth(3, 18)  # gap between the two columns
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(4, 1)
        layout.addLayout(grid)
        layout.addStretch(1)

        reset_btn = QPushButton("Reset to Defaults")
        reset_btn.setStyleSheet(BUTTON_STYLE)
        reset_btn.clicked.connect(self._on_reset_colors)
        layout.addWidget(reset_btn)

        self.revert()
        return tab

    def revert(self):
        """Drop unsaved colour and camera changes (the dialog's Close)."""
        self._show_camera(camera_config.load())
        try:
            saved = toolpath_colors.load(ACTIVE_UI_THEME)
        except ValueError:
            saved = {}
        # A saved colour that is the default (e.g. picked before it became
        # the default) is shown, and kept, as the default.
        self._saved_colors = {
            key: value for key, value in saved.items()
            if value.lower() != TOOLPATH_COLOR_DEFAULTS.get(key, "").lower()
        }
        self._colors = dict(self._saved_colors)
        for key in self._swatches:
            self._show_color(key)

    def _color_of(self, key):
        return self._colors.get(key) or TOOLPATH_COLOR_DEFAULTS[key]

    def _show_color(self, key):
        color = self._color_of(key)
        custom = key in self._colors
        # The swatch is the colour itself (data, not a hard-coded colour).
        self._swatches[key].setStyleSheet(
            f"QPushButton {{ background-color: {color}; border: 2px solid "
            f"{ACCENT if custom else BORDER}; border-radius: 4px; }}"
        )
        self._swatches[key].setToolTip(color + ("" if custom else " (default)"))
        self._default_buttons[key].setEnabled(custom)
        self._default_buttons[key].setStyleSheet(
            BUTTON_STYLE + ("" if custom else f" QPushButton {{ color: {DISABLED_TEXT}; }}")
        )

    def _pick_color(self, key):
        # Qt's own dialog (not the OS one): it follows the app's style and
        # stays inside the window on the touch screen.
        chosen = QColorDialog.getColor(
            QColor(self._color_of(key)), self, "Path colour",
            QColorDialog.DontUseNativeDialog,
        )
        if chosen.isValid():
            self._set_color(key, chosen.name())

    def _set_color(self, key, value):
        if value is None or value.lower() == TOOLPATH_COLOR_DEFAULTS[key].lower():
            self._colors.pop(key, None)
        elif toolpath_colors.is_color(value):
            self._colors[key] = value.lower()
        self._show_color(key)

    def reset_to_defaults(self):
        """Every tab back to the defaults (Settings' Reset to Default for
        the 3D View page): visibility, view, colours and the Tools tab."""
        self._on_reset_visibility()
        self._on_reset_globals()
        self._on_reset_colors()
        self._on_reset_camera()
        tools = getattr(self, "_tools_tab", None)
        if tools is not None:
            tools.reset_to_defaults()

    def _on_reset_colors(self):
        self._colors = {}
        for key in self._swatches:
            self._show_color(key)

    def _on_reset_visibility(self):
        self._visibility = reset_visibility()
        for key, checkbox in self._checkboxes.items():
            checkbox.setChecked(self._visibility.get(key, True))

    def _on_reset_globals(self):
        # Only this page's values: the tool's transparency is Settings > 3D View > Tools'.
        self._globals = reset_globals(("gizmo_crosshair", "grid_number_scale", "part_mesh_quality",
                                       "nccam_sim_detail", "smooth_lines", "stock_transparency"))
        self._stock_transparency_spin.setValue(self._globals["stock_transparency"])
        idx = self._smooth_lines_combo.findData(self._globals.get("smooth_lines", True))
        self._smooth_lines_combo.setCurrentIndex(idx if idx >= 0 else 0)
        idx = self._gizmo_style_combo.findData(self._globals.get("gizmo_crosshair", False))
        self._gizmo_style_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self._grid_number_scale_spin.setValue(self._globals.get("grid_number_scale", 1.0))
        idx = self._mesh_quality_combo.findData(self._globals.get("part_mesh_quality", "normal"))
        self._mesh_quality_combo.setCurrentIndex(idx if idx >= 0 else 1)
        idx = self._sim_detail_combo.findData(self._globals.get("nccam_sim_detail", "normal"))
        self._sim_detail_combo.setCurrentIndex(idx if idx >= 0 else 1)

    def save(self):
        visibility = {key: checkbox.isChecked() for key, checkbox in self._checkboxes.items()}
        save_visibility(visibility)

        smooth = bool(self._smooth_lines_combo.currentData())
        # Reset to Defaults has already saved its values: compare with the
        # views' current state, kept from the last emit.
        smooth_changed = smooth != self._applied_smooth_lines
        save_globals({
            "smooth_lines": smooth,
            "gizmo_crosshair": bool(self._gizmo_style_combo.currentData()),
            "grid_number_scale": self._grid_number_scale_spin.value(),
            "part_mesh_quality": self._mesh_quality_combo.currentData(),
            "nccam_sim_detail": self._sim_detail_combo.currentData(),
            "stock_transparency": clamp_stock_transparency(self._stock_transparency_spin.value()),
        })
        stock = clamp_stock_transparency(self._stock_transparency_spin.value())

        camera = self._camera_values()
        if camera != camera_config.load():
            camera_config.save(camera)     # the views follow at once (listeners)

        if self._colors != self._saved_colors:
            toolpath_colors.save(ACTIVE_UI_THEME, self._colors)
            self._saved_colors = dict(self._colors)
            self.toolpathColorsChanged.emit()

        if smooth_changed:
            self._applied_smooth_lines = smooth
            self.smoothLinesChanged.emit(smooth)
        if stock != self._applied_stock_transparency:
            self._applied_stock_transparency = stock
            self.stockTransparencyChanged.emit(stock)
