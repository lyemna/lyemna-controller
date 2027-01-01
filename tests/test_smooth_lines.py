# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Settings > 3D View > Smooth lines (anti-aliasing in the 3D views)
(run: python -m unittest discover tests)."""

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from cnc_ui import viewport_config  # noqa: E402
from cnc_ui.radial_menu_config import APP, ORG  # noqa: E402

_KEY = "viewport_globals/smooth_lines"


class SmoothLinesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self._saved = QSettings(ORG, APP).value(_KEY)
        QSettings(ORG, APP).remove(_KEY)

    def tearDown(self):
        settings = QSettings(ORG, APP)
        if self._saved is None:
            settings.remove(_KEY)
        else:
            settings.setValue(_KEY, self._saved)

    def test_on_by_default_and_saved(self):
        self.assertTrue(viewport_config.load_globals()["smooth_lines"])
        viewport_config.save_globals({"smooth_lines": False})
        self.assertFalse(viewport_config.load_globals()["smooth_lines"])

    def test_views_read_the_setting(self):
        import vtk  # noqa: PLC0415

        from cnc_ui.widgets import tool_mesh  # noqa: PLC0415

        for on, samples in ((True, tool_mesh.SMOOTH_LINES_SAMPLES), (False, 0)):
            viewport_config.save_globals({"smooth_lines": on})
            window = vtk.vtkRenderWindow()
            tool_mesh.use_depth_peeling(vtk.vtkRenderer(), window)
            self.assertEqual(window.GetMultiSamples(), samples)

    def test_page_saves_and_signals_only_a_change(self):
        from cnc_ui.widgets.viewport3d_settings_page import Viewport3DSettingsPage  # noqa: PLC0415

        page = Viewport3DSettingsPage()
        emitted = []
        page.smoothLinesChanged.connect(emitted.append)
        page.save()
        self.assertEqual(emitted, [])
        combo = page._smooth_lines_combo
        combo.setCurrentIndex(combo.findData(False))
        page.save()
        self.assertEqual(emitted, [False])
        self.assertFalse(viewport_config.load_globals()["smooth_lines"])
        # Reset to Defaults brings it back on; the views follow at Save.
        page._on_reset_globals()
        self.assertTrue(combo.currentData())
        page.save()
        self.assertEqual(emitted, [False, True])


if __name__ == "__main__":
    unittest.main()
