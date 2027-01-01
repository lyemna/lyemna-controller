# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The machine 3D view's camera controls: no Fit / Reset buttons, and a
double tap on Perspective frames the whole machine."""

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QEvent, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402


def double_click(widget):
    centre = QPointF(widget.width() / 2, widget.height() / 2)
    event = QMouseEvent(QEvent.MouseButtonDblClick, centre, widget.mapToGlobal(centre),
                        Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
    return QApplication.sendEvent(widget, event)


class PerspectiveDoubleTapTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        from cnc_ui.widgets.viewport3d import Viewport3DWidget
        cls.view = Viewport3DWidget()

    def test_no_fit_or_reset_button(self):
        names = {b.text() or b.toolTip().split(":")[0] for b in self.view.left_center_panel.findChildren(QPushButton)}
        self.assertEqual(names, {"Orbit", "Pan", "Zoom"})

    def test_double_tap_frames_the_machine(self):
        perspective = self.view._view_buttons["Perspective"]
        with mock.patch.object(self.view, "fit_machine") as fit:
            double_click(perspective)
        fit.assert_called_once_with()

    def test_fit_machine_keeps_the_box_in_view(self):
        self.view.resize(900, 600)
        self.view._on_axis_limits_changed({"X": (0, 480), "Y": (0, 600), "Z": (-120, 0)})
        self.view.fit_machine()
        self.assertEqual(self.view.active_view_name, "Perspective")
        self.assertTrue(self.view._view_buttons["Perspective"].isChecked())
        # Every corner of the travel box lands inside the picture.
        renderer = self.view.renderer
        x0, x1, y0, y1, z0, z1 = self.view.machine_bounds_actor.GetBounds()
        for corner in [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]:
            renderer.SetWorldPoint(*corner, 1.0)
            renderer.WorldToView()
            vx, vy, _vz = renderer.GetViewPoint()
            self.assertLessEqual(abs(vx), 1.0001)
            self.assertLessEqual(abs(vy), 1.0001)


if __name__ == "__main__":
    unittest.main()
