# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Popup dialogs dim the window behind them: the dialog's own window covers
its parent's window with a dark see-through layer, the panel in the middle
(message_dialog.FramelessDialog). The Settings window does the same."""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from cnc_ui.widgets import message_dialog  # noqa: E402

_APP = QApplication.instance() or QApplication([])


def _shown(widget):
    widget.setAttribute(Qt.WA_DontShowOnScreen)
    widget.show()
    return widget


class BackdropTest(unittest.TestCase):
    def setUp(self):
        self.host = _shown(QWidget())
        self.host.setGeometry(100, 80, 1200, 800)
        self.addCleanup(self.host.deleteLater)

    def test_dialog_covers_the_window_behind_with_the_panel_centred(self):
        dialog = message_dialog.MessageDialog(self.host, "Title", "Body")
        self.addCleanup(dialog.deleteLater)
        _shown(dialog)
        self.assertEqual(dialog.geometry(), self.host.frameGeometry())
        panel = dialog.panel.geometry()
        self.assertLess(panel.width(), dialog.width())
        self.assertLessEqual(abs(panel.center().x() - dialog.rect().center().x()), 1)
        self.assertLessEqual(abs(panel.center().y() - dialog.rect().center().y()), 1)
        self.assertTrue(dialog.mask().isEmpty())

    def test_the_backdrop_is_dark_and_see_through(self):
        self.assertTrue(0 < message_dialog.BACKDROP_ALPHA < 255)
        dialog = message_dialog.MessageDialog(self.host, "Title", "Body")
        self.addCleanup(dialog.deleteLater)
        _shown(dialog)
        corner = dialog.grab().toImage().pixelColor(2, 2)
        self.assertLess(corner.lightness(), 60)

    def test_follows_the_window_behind(self):
        dialog = message_dialog.MessageDialog(self.host, "Title", "Body")
        self.addCleanup(dialog.deleteLater)
        _shown(dialog)
        self.host.setGeometry(50, 40, 1000, 700)       # e.g. a turned screen
        dialog.center_on_host()
        self.assertEqual(dialog.geometry(), self.host.frameGeometry())

    def test_without_a_window_behind_only_the_panel_shows(self):
        dialog = message_dialog.MessageDialog(None, "Title", "Body")
        self.addCleanup(dialog.deleteLater)
        _shown(dialog)
        self.assertEqual(dialog.size(), dialog.panel.size())

    def test_file_browser_panel_keeps_its_size(self):
        from cnc_ui.widgets.file_browser_dialog import FileBrowserDialog
        dialog = FileBrowserDialog(self.host, nc_root="nc_files")
        self.addCleanup(dialog.deleteLater)
        _shown(dialog)
        self.assertEqual(dialog.geometry(), self.host.frameGeometry())
        self.assertLessEqual(dialog.panel.width(), self.host.width())
        self.assertLessEqual(dialog.panel.height(), self.host.height())

    def test_see_through_needs_a_compositor_on_x11(self):
        from unittest import mock
        with mock.patch.object(message_dialog.QGuiApplication, "platformName", return_value="xcb"), \
                mock.patch.object(message_dialog, "_x11_compositor_running", return_value=False):
            self.assertFalse(message_dialog.can_be_see_through())
        with mock.patch.object(message_dialog.QGuiApplication, "platformName", return_value="xcb"), \
                mock.patch.object(message_dialog, "_x11_compositor_running", return_value=True):
            self.assertTrue(message_dialog.can_be_see_through())
        self.assertFalse(message_dialog.can_be_see_through())  # offscreen


class SettingsBackdropTest(unittest.TestCase):
    def test_settings_window_covers_and_dims_its_host(self):
        from cnc_ui.widgets.settings_dialog import SettingsDialog
        host = _shown(QWidget())
        host.resize(1400, 950)
        self.addCleanup(host.deleteLater)
        overlay = SettingsDialog()
        overlay.setAttribute(Qt.WA_DontShowOnScreen)
        overlay.open_over(host)
        self.assertEqual(overlay.size(), host.size())
        # Rendered on a clear image: black at the backdrop's opacity.
        from PySide6.QtCore import QPoint
        from PySide6.QtGui import QImage, QRegion
        image = QImage(overlay.size(), QImage.Format_ARGB32_Premultiplied)
        image.fill(Qt.transparent)
        overlay.render(image, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
        corner = image.pixelColor(2, 2)
        self.assertEqual((corner.red(), corner.green(), corner.blue()), (0, 0, 0))
        self.assertAlmostEqual(corner.alpha(), message_dialog.BACKDROP_ALPHA, delta=2)
        overlay.close_overlay()



class BusyDialogTest(unittest.TestCase):
    def test_shown_at_once_modal_and_only_closed_by_finish(self):
        host = _shown(QWidget())
        host.resize(1200, 800)
        self.addCleanup(host.deleteLater)
        busy = message_dialog.BusyDialog(host, "Saving settings", "Please wait.")
        busy.setAttribute(Qt.WA_DontShowOnScreen)
        busy.show_now()
        self.assertTrue(busy.isVisible())
        self.assertEqual(busy.windowModality(), Qt.ApplicationModal)
        # No buttons to tap, and Esc / close do nothing.
        from PySide6.QtWidgets import QPushButton
        self.assertEqual(busy.findChildren(QPushButton), [])
        busy.reject()
        busy.close()
        self.assertTrue(busy.isVisible())
        busy.finish()
        self.assertFalse(busy.isVisible())


class SettingsSaveSignalsTest(unittest.TestCase):
    def test_finished_follows_started_even_when_a_page_refuses(self):
        from unittest import mock

        from cnc_ui.widgets.settings_dialog import SettingsDialog
        overlay = SettingsDialog()
        self.addCleanup(overlay.deleteLater)
        got = []
        overlay.saveStarted.connect(lambda: got.append("start"))
        overlay.saveFinished.connect(lambda: got.append("end"))
        with mock.patch.object(overlay.atc_page, "save", return_value=False):
            overlay._on_save()
        self.assertEqual(got, ["start", "end"])
        with mock.patch.object(overlay.atc_page, "save", side_effect=RuntimeError("disk")):
            with self.assertRaises(RuntimeError):
                overlay._on_save()
        self.assertEqual(got, ["start", "end", "start", "end"])


if __name__ == "__main__":
    unittest.main()
