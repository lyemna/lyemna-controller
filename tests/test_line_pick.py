# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Picking a program line by tapping the 3D path (Viewport3DWidget.line_at),
the selected line highlight, and the orange line number of the Program
page's cursor line."""

import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import vtk
from PySide6.QtWidgets import QApplication

PROGRAM = "G21 G90\nG0 X0 Y0 Z5\nG1 Z-1 F100\nG1 X10\nG1 X20 Y10\nG1 X40\nM30\n"


class LinePickTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        from cnc_ui.widgets.viewport3d import Viewport3DWidget
        cls.view = Viewport3DWidget()
        fd, cls.path = tempfile.mkstemp(suffix=".ngc")
        with os.fdopen(fd, "w") as f:
            f.write(PROGRAM)
        cls.view.load_gcode_file(cls.path)
        # The offscreen Qt render window has no size; pick against a plain
        # VTK window of known size, looking straight down at the path.
        window = vtk.vtkRenderWindow()
        window.SetOffScreenRendering(1)
        window.SetSize(800, 600)
        renderer = vtk.vtkRenderer()
        window.AddRenderer(renderer)
        camera = renderer.GetActiveCamera()
        camera.SetPosition(20.0, 5.0, 200.0)
        camera.SetFocalPoint(20.0, 5.0, 0.0)
        camera.SetViewUp(0.0, 1.0, 0.0)
        cls.window, cls.renderer = window, renderer
        cls.view.renderer = renderer

    @classmethod
    def tearDownClass(cls):
        os.remove(cls.path)

    def _screen(self, point):
        self.renderer.SetWorldPoint(*point, 1.0)
        self.renderer.WorldToDisplay()
        x, y, _ = self.renderer.GetDisplayPoint()
        ratio = self.view.vtk_widget.devicePixelRatioF()
        return x / ratio, (self.window.GetSize()[1] - y) / ratio

    def test_tap_on_each_segment_picks_its_line(self):
        view = self.view
        for seg in range(len(view.toolpath) - 1):
            a, b = view.toolpath[seg], view.toolpath[seg + 1]
            if a[:2] == b[:2]:
                continue  # a plunge is one point seen from above
            mid = tuple((a[i] + b[i]) / 2 for i in range(3))
            self.assertEqual(view.line_at(*self._screen(mid)), view.line_numbers[seg + 1])

    def test_double_tap_arms_and_reviews(self):
        from unittest import mock
        from PySide6.QtCore import QEvent, QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        view = self.view
        seg = next(i for i in range(len(view.toolpath) - 1)
                   if view.toolpath[i][:2] != view.toolpath[i + 1][:2])
        a, b = view.toolpath[seg], view.toolpath[seg + 1]
        x, y = self._screen(tuple((a[i] + b[i]) / 2 for i in range(3)))
        selected, armed = [], []
        view.lineSelected.connect(selected.append)
        view.startFromLineRequested.connect(armed.append)
        # Stands in for the Program page: arming sets the viewport's line.
        view.startFromLineRequested.connect(view.set_start_from_line)
        event = QMouseEvent(QEvent.MouseButtonDblClick, QPointF(x, y), QPointF(x, y),
                            Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
        with mock.patch.object(view, "play") as play:
            view.eventFilter(view.vtk_widget, event)
            line = view.line_numbers[seg + 1]
            self.assertEqual((selected, armed), ([line], [line]))
            # The second press started an orbit whose release goes to the
            # popup: the review must end it first.
            view.style._drag = ("left", "orbit")
            view.style._last_mouse_pos = (0, 0)
            view._review_armed_line()  # what the queued call runs
            play.assert_called_once()
            self.assertIsNone(view.style._drag)
            self.assertIsNone(view.style._last_mouse_pos)
        view.set_start_from_line(0)

    def test_review_cancel_disarms_and_clears(self):
        from unittest import mock
        from cnc_ui.widgets import viewport3d
        view = self.view
        view.bridge = mock.Mock()
        view.bridge.remapped_codes.return_value = frozenset({"M6"})
        view.set_start_from_line(4)
        view.set_selected_line(4)
        cancelled = []
        view.startFromLineCancelled.connect(lambda: cancelled.append(True))
        dialog_class = mock.Mock()
        dialog_class.Accepted = 1
        dialog_class.return_value.exec.return_value = 0  # Cancel
        try:
            with mock.patch.object(viewport3d, "ResumeDialog", dialog_class):
                self.assertFalse(view.review_start_from_line(4))
        finally:
            view.bridge = None
        self.assertEqual(cancelled, [True])
        self.assertEqual(view._start_from_line, 0)
        self.assertFalse(view.selected_line_actor.GetVisibility())

    def test_tap_far_from_path_picks_nothing(self):
        self.assertEqual(self.view.line_at(1, 1), 0)

    def test_highlight_follows_selection(self):
        view = self.view
        view.set_selected_line(4)
        self.assertTrue(view.selected_line_actor.GetVisibility())
        view.set_selected_line(0)
        self.assertFalse(view.selected_line_actor.GetVisibility())


class CancelTest(unittest.TestCase):
    def test_cancel_disarms_and_clears_selection(self):
        QApplication.instance() or QApplication([])
        from cnc_ui.widgets.stackside import StackSideWidget
        side = StackSideWidget()
        side.set_program_text("t.ngc", "G0 X0\nG1 X1\nG1 X2\n")
        selected = []
        side.selectedLineChanged.connect(selected.append)
        side.arm_start_from_line(2)
        self.assertTrue(side.start_from_line_btn.isChecked())
        self.assertEqual(selected[-1], 2)

        side.cancel_start_from_line()
        self.assertFalse(side.start_from_line_btn.isChecked())
        self.assertEqual(selected[-1], 0)
        self.assertFalse(side.program_viewer._mark_cursor)

        # Picking the same line again marks and announces it.
        side.select_program_line(2)
        self.assertTrue(side.program_viewer._mark_cursor)
        self.assertEqual(selected[-1], 2)



class GutterTest(unittest.TestCase):
    def test_cursor_line_number_has_selected_line_colour(self):
        QApplication.instance() or QApplication([])
        from PySide6.QtCore import Qt
        from cnc_ui.theme import TOOLPATH_SELECTED_LINE_COLOR
        from cnc_ui.widgets.gcode_editor import GcodeEditor
        editor = GcodeEditor(read_only=True)
        editor.setPlainText("G0 X0\nG1 X1\nG1 X2\n")
        editor.resize(300, 200)
        editor.setAttribute(Qt.WA_DontShowOnScreen)
        editor.show()
        cursor = editor.textCursor()
        cursor.setPosition(editor.document().findBlockByNumber(1).position())
        editor.setTextCursor(cursor)
        image = editor._line_number_area.grab().toImage()
        selected = image.pixelColor(0, 0).fromString(TOOLPATH_SELECTED_LINE_COLOR)
        found = any(
            image.pixelColor(x, y) == selected
            for x in range(image.width()) for y in range(image.height())
        )
        self.assertTrue(found)


if __name__ == "__main__":
    unittest.main()
