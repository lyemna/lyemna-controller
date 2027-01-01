# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Top bar: Problems button and newest problem, unit button, menu button;
the corner gizmo's style; slot colours from the HAL group colours; the
Program page's two header rows (run: python -m unittest discover tests)."""

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication  # noqa: E402

from cnc_ui import theme  # noqa: E402

_APP = QApplication.instance() or QApplication([])


class TopBarTest(unittest.TestCase):
    def setUp(self):
        from cnc_ui.widgets.topbar import TopBarWidget  # noqa: PLC0415

        self.bar = TopBarWidget()

    def tearDown(self):
        self.bar.shutdown()

    def test_problems_count_and_newest(self):
        self.bar.set_problems(2, "Go to XYZ0 blocked:\nhome first", True)
        self.assertEqual(self.bar.problems_badge.text(), "2")
        # One line, the full text in the tooltip.
        self.assertEqual(self.bar.last_problem_label.full_text(), "Go to XYZ0 blocked: home first")
        self.bar.set_problems(0, "", False)
        self.assertEqual(self.bar.problems_badge.text(), "0")
        self.assertEqual(self.bar.last_problem_label.full_text(), "")

    def test_buttons_emit(self):
        got = []
        self.bar.problemsRequested.connect(lambda: got.append("problems"))
        self.bar.unitToggleRequested.connect(lambda: got.append("unit"))
        self.bar.sidebarToggled.connect(lambda: got.append("menu"))
        self.bar.problems_btn.click()
        self.bar.unit_btn.click()
        self.bar.menu_btn.click()
        self.assertEqual(got, ["problems", "unit", "menu"])

    def test_unit_colours(self):
        self.bar.set_unit("mm")
        self.assertIn(theme.UNIT_MM_COLOR, self.bar.unit_btn.styleSheet())
        self.bar.set_unit("in")
        self.assertIn(theme.UNIT_INCH_COLOR, self.bar.unit_btn.styleSheet())
        self.assertEqual(self.bar.unit_btn.text(), "Unit: in")
        # Touch-first: tall enough to tap.
        self.assertGreaterEqual(self.bar.menu_btn.height(), 34)

    def test_compact_fits_a_portrait_screen(self):
        # A 1080 px wide portrait screen, its Settings / Help buttons in
        # the bar: the tight gaps and the bare unit make it fit.
        self.bar.set_problems(2, "a problem", False)
        self.bar.set_unit("mm")
        self.bar.set_compact(True)
        self.assertLessEqual(self.bar.minimumSizeHint().width(), 1060)
        self.assertEqual(self.bar.unit_btn.text(), "mm")
        self.bar.set_compact(False)
        self.assertEqual(self.bar.unit_btn.text(), "Unit: mm")


class MachinePanelDroTest(unittest.TestCase):
    def test_dro_beside_or_above_the_jog(self):
        from cnc_ui.widgets.machine_panel import MachinePanel  # noqa: PLC0415

        panel = MachinePanel(kiosk=True)
        jog_row = panel._jogging_layout
        self.assertTrue(panel.dro_beside())
        self.assertEqual(jog_row.indexOf(panel.position_dro), 0)
        # No on-screen keyboard: above the jog, as in landscape.
        panel.set_dro_beside(False)
        self.assertEqual(jog_row.indexOf(panel.position_dro), -1)
        self.assertEqual(panel._position_layout.indexOf(panel.position_dro), 0)
        # The Zones page still gets the jog back in place.
        panel.lend_jog_frame()
        panel.restore_jog_frame()
        panel.set_dro_beside(True)
        self.assertEqual(jog_row.indexOf(panel.position_dro), 0)
        self.assertEqual(jog_row.indexOf(panel.jog_frame), 1)
        self.assertFalse(MachinePanel().dro_beside())


class MachinePanelProblemsTest(unittest.TestCase):
    def test_signal_and_tab(self):
        from cnc_ui.widgets.machine_panel import MachinePanel  # noqa: PLC0415

        panel = MachinePanel()
        got = []
        panel.problemsChanged.connect(lambda *a: got.append(a))
        panel.log_problem("first")
        panel.log_problem("second")
        self.assertEqual(got[-1], (2, "second", True))
        self.assertEqual(panel.problems_state(), (2, "second"))
        snapshot = panel.log_snapshot()
        panel.clear_problems()
        self.assertEqual(got[-1], (0, "", False))
        panel.restore_logs(snapshot)
        self.assertEqual(got[-1], (2, "second", False))
        panel.show_problems()
        self.assertEqual(panel._console_tabs.currentIndex(), panel._problems_tab_index)


class SimUnitsTest(unittest.TestCase):
    def test_g20_g21_in_simulation(self):
        from cnc_ui.linuxcnc_bridge import LinuxCNCBridge  # noqa: PLC0415

        bridge = LinuxCNCBridge(ini_path=None, spawn=False)
        units = []
        bridge.unitsChanged.connect(units.append)
        bridge._simulate_mdi("G20")
        bridge._simulate_mdi("g21")
        self.assertEqual(units, ["in", "mm"])


class SidebarSettingsTest(unittest.TestCase):
    _KEY = "interface/sidebar_at_start"

    def setUp(self):
        from PySide6.QtCore import QSettings  # noqa: PLC0415

        from cnc_ui.radial_menu_config import APP, ORG  # noqa: PLC0415
        self._settings = QSettings(ORG, APP)
        self._saved = self._settings.value(self._KEY)
        self._settings.remove(self._KEY)

    def tearDown(self):
        if self._saved is None:
            self._settings.remove(self._KEY)
        else:
            self._settings.setValue(self._KEY, self._saved)

    def test_default_shown_and_bad_values(self):
        from cnc_ui import interface_config  # noqa: PLC0415

        self.assertEqual(interface_config.load_sidebar_at_start(), "shown")
        interface_config.save_sidebar_at_start("hidden")
        self.assertEqual(interface_config.load_sidebar_at_start(), "hidden")
        # A hand-edited value never hides the way to Settings.
        self._settings.setValue(self._KEY, "gone")
        self.assertEqual(interface_config.load_sidebar_at_start(), "shown")
        with self.assertRaises(ValueError):
            interface_config.save_sidebar_at_start("gone")

    def test_page_saves_and_signals(self):
        from cnc_ui import interface_config  # noqa: PLC0415
        from cnc_ui.widgets.interface_settings_page import InterfaceSettingsPage  # noqa: PLC0415

        page = InterfaceSettingsPage()
        got = []
        page.sidebarAtStartChanged.connect(got.append)
        page._set_sidebar("hidden")
        page.save()
        self.assertEqual(got, ["hidden"])
        self.assertEqual(interface_config.load_sidebar_at_start(), "hidden")

    def test_f_key_order_and_tooltips(self):
        from cnc_ui.widgets.sidebar import SideBarWidget  # noqa: PLC0415

        bar = SideBarWidget()
        names = bar.section_names()
        self.assertEqual(names[:2], ["Machine", "Program"])
        self.assertEqual(bar._buttons["Machine"].toolTip(), "Machine (F1)")
        self.assertEqual(bar._buttons[names[11]].toolTip(), f"{names[11]} (F12)")


class GizmoAndColoursTest(unittest.TestCase):
    def test_gizmo_in_the_design_style(self):
        import vtk  # noqa: PLC0415

        from cnc_ui.widgets.viewport3d import _hex_to_rgb_float, style_orientation_axes  # noqa: PLC0415

        axes = vtk.vtkAxesActor()
        style_orientation_axes(axes)
        self.assertAlmostEqual(axes.GetCylinderRadius(), 0.04)
        for color, prop in ((theme.AXIS_X_COLOR, axes.GetXAxisShaftProperty()),
                            (theme.AXIS_Z_COLOR, axes.GetZAxisTipProperty())):
            for got, want in zip(prop.GetColor(), _hex_to_rgb_float(color)):
                self.assertAlmostEqual(got, want, places=3)

    def test_slots_use_the_group_colours(self):
        groups = [theme._soften(color) for _name, color in theme.HAL_GROUP_COLORS]
        defaults = [theme.TOOLPATH_COLOR_DEFAULTS[f"slot_{n}"] for n in range(1, 9)]
        # Every group colour (softened) is a slot colour, and the 8 differ.
        self.assertTrue(set(groups) <= set(defaults))
        self.assertEqual(len(set(defaults)), 8)
        self.assertEqual(defaults[0], theme._soften(dict(theme.HAL_GROUP_COLORS)["Blue"]))
        # Softer than the group colour: nearer the grey.
        self.assertEqual(theme._soften("#ffffff", 0.5, "#000000"), "#808080")


class ProgramHeaderTest(unittest.TestCase):
    def test_name_on_its_own_row(self):
        from cnc_ui.widgets.stackside import StackSideWidget  # noqa: PLC0415

        side = StackSideWidget()
        label = side.program_title_label
        # The label is a row of the tab's layout, not in the buttons' row.
        tab_layout = label.parentWidget().layout()
        self.assertGreaterEqual(tab_layout.indexOf(label), 0)
        self.assertIsNot(side.start_from_line_btn.parentWidget().layout().indexOf(label), None)
        row = next(tab_layout.itemAt(i).layout() for i in range(tab_layout.count())
                   if tab_layout.itemAt(i).layout() is not None)
        self.assertEqual(row.indexOf(label), -1)
        self.assertGreaterEqual(row.indexOf(side.start_from_line_btn), 0)


if __name__ == "__main__":
    unittest.main()
