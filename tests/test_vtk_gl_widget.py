# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The 3D views' VTK widget drawn in Qt's own picture (vtk_gl_widget.py):
no native window, VTK's render requests become Qt repaints, the native
widget only on request. The GL rendering itself needs a display: checked
by hand on the Pi (docs/dev/screen-layout.md)."""

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

app = QApplication.instance() or QApplication([])

from cnc_ui.widgets import vtk_gl_widget  # noqa: E402
from cnc_ui.widgets.vtk_gl_widget import VtkGLWidget, make_vtk_widget  # noqa: E402


class FallbackTest(unittest.TestCase):
    def test_native_widget_without_the_gl_module(self):
        # Debian without python3-pyside6.qtopenglwidgets: the controller
        # must still start, on VTK's native widget, saying what to install.
        made = []
        with mock.patch.object(vtk_gl_widget, "QOpenGLWidget", None), \
                mock.patch.object(vtk_gl_widget, "_warned", []), \
                mock.patch.object(vtk_gl_widget, "_Base", side_effect=lambda parent: made.append(parent) or "native"), \
                self.assertLogs(vtk_gl_widget.log, "WARNING") as logs:
            self.assertEqual(vtk_gl_widget.make_vtk_widget(None), "native")
            self.assertEqual(vtk_gl_widget.make_vtk_widget(None), "native")
        self.assertEqual(len(made), 2)
        self.assertEqual(len(logs.output), 1)  # once per run
        self.assertIn("python3-pyside6.qtopenglwidgets", logs.output[0])


@unittest.skipIf(vtk_gl_widget.QOpenGLWidget is None,
                 "PySide6.QtOpenGLWidgets isn't installed (python3-pyside6.qtopenglwidgets)")
class VtkGLWidgetTest(unittest.TestCase):
    def test_not_a_native_window(self):
        holder = QWidget()
        widget = make_vtk_widget(holder)
        self.assertIsInstance(widget, VtkGLWidget)
        self.assertEqual(widget.internalWinId(), 0)
        self.assertEqual(widget.format().majorVersion(), 3)
        holder.deleteLater()

    def test_native_widget_on_request(self):
        self.assertTrue(vtk_gl_widget.native_wanted({"LYEMNA_VTK_NATIVE": "1"}))
        self.assertFalse(vtk_gl_widget.native_wanted({}))

    def test_native_widget_at_a_fractional_scale(self):
        # Desktop's 0.8 (Qt 6.8 draws a window with a QOpenGLWidget wrongly
        # there); 0 forces the composited one, whole scales keep it.
        self.assertTrue(vtk_gl_widget.native_wanted({}, ratio=0.8))
        self.assertTrue(vtk_gl_widget.native_wanted({}, ratio=1.25))
        self.assertFalse(vtk_gl_widget.native_wanted({}, ratio=1.0))
        self.assertFalse(vtk_gl_widget.native_wanted({}, ratio=2.0))
        self.assertFalse(vtk_gl_widget.native_wanted({"LYEMNA_VTK_NATIVE": "0"}, ratio=0.8))
        # A stand-in for VTK's native widget: a real one offscreen makes VTK
        # unmap an X window at exit.
        class Native(QWidget):
            pass

        holder = QWidget()
        with mock.patch.object(QWidget, "devicePixelRatioF", return_value=0.8), \
                mock.patch.object(vtk_gl_widget, "_Base", Native):
            widget = make_vtk_widget(holder)
        self.assertIsInstance(widget, Native)
        holder.deleteLater()

    def test_render_requests_become_repaints(self):
        widget = VtkGLWidget()
        with mock.patch.object(widget, "update") as update:
            widget.Render()
            # A style's iren.Render() (orbit, zoom): VTK's own rendering is
            # off, its RenderEvent asks Qt to paint.
            widget.GetRenderWindow().GetInteractor().Render()
        self.assertEqual(update.call_count, 2)
        self.assertFalse(widget.GetRenderWindow().GetInteractor().GetEnableRender())
        widget.deleteLater()

    def test_interactor_calls_and_finalize(self):
        widget = VtkGLWidget()
        self.assertEqual(widget.GetEventPosition(), (0, 0))     # the interactor's, as VTK's widget
        with self.assertRaises(AttributeError):
            widget.NoSuchCall
        widget.Finalize()
        widget.Finalize()       # twice: harmless (shutdown, then the widget's deletion)
        widget.deleteLater()


class NoLiveScaleTest(unittest.TestCase):
    def test_scale_only_at_start(self):
        from cnc_ui import ui_density

        self.assertFalse(hasattr(ui_density, "apply_live"))
        source = (Path(__file__).resolve().parents[1] / "cnc_ui" / "main_window.py").read_text(encoding="utf-8")
        self.assertNotIn("setGlobalFactor", source)


class FractionalRepaintTest(unittest.TestCase):
    """Desktop's 0.8: a page change repaints the whole window, now and once
    it settles; at a whole scale nothing extra is asked."""

    def _window(self):
        window = QWidget()
        child = QWidget(window)
        return window, child

    def setUp(self):
        # As with a composited view alive at that scale (LYEMNA_VTK_NATIVE=0).
        patcher = mock.patch.object(vtk_gl_widget, "_composited", {object()})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_nothing_without_a_composited_view(self):
        window, child = self._window()
        with mock.patch.object(vtk_gl_widget, "_composited", set()), \
                mock.patch.object(QWidget, "devicePixelRatioF", return_value=0.8), \
                mock.patch.object(QWidget, "update") as update:
            self.assertFalse(vtk_gl_widget.repaint_window_if_fractional(child))
        update.assert_not_called()

    def test_whole_scale_does_nothing(self):
        window, child = self._window()
        with mock.patch.object(QWidget, "update") as update:
            self.assertFalse(vtk_gl_widget.repaint_window_if_fractional(child))
        update.assert_not_called()

    def test_fractional_scale_repaints_the_window(self):
        window, child = self._window()
        with mock.patch.object(QWidget, "devicePixelRatioF", return_value=0.8), \
                mock.patch.object(QWidget, "update") as update:
            self.assertTrue(vtk_gl_widget.repaint_window_if_fractional(child))
        update.assert_called_once_with()

    def test_watcher_repaints_now_and_after_settling(self):
        from PySide6.QtCore import QEvent
        from PySide6.QtGui import QResizeEvent
        from PySide6.QtCore import QSize
        window, child = self._window()
        watcher = vtk_gl_widget.FractionalRepaint(child)
        column = QWidget(window)
        watcher.watch(column)
        with mock.patch.object(QWidget, "devicePixelRatioF", return_value=0.8), \
                mock.patch.object(QWidget, "update") as update:
            QApplication.sendEvent(column, QResizeEvent(QSize(10, 10), QSize(5, 5)))
            self.assertEqual(update.call_count, 1)
            self.assertTrue(watcher._settle.isActive())
            QApplication.sendEvent(column, QEvent(QEvent.Enter))     # not watched
            self.assertEqual(update.call_count, 1)
            watcher._settle.timeout.emit()
            self.assertEqual(update.call_count, 2)
        # At a whole scale: no settle timer either.
        watcher._settle.stop()
        watcher.poke()
        self.assertFalse(watcher._settle.isActive())


if __name__ == "__main__":
    unittest.main()
