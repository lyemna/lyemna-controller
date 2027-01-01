# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""camera_config (Settings > 3D View > Camera) and the 3D views' interactor
style that follows it: speeds, glide after a release, eased wheel zoom."""

import gc
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.modules.setdefault("linuxcnc", None)
sys.modules.setdefault("hal", None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from cnc_ui import camera_config as cc  # noqa: E402


class _ScratchSettings(unittest.TestCase):
    """QSettings in a scratch folder: tests never touch the user's own."""

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        QSettings.setPath(QSettings.NativeFormat, QSettings.UserScope, self._dir.name)
        QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, self._dir.name)
        self._listeners = list(cc._listeners)
        cc._listeners.clear()

    def tearDown(self):
        cc._listeners[:] = self._listeners
        self._dir.cleanup()


class CleanTest(unittest.TestCase):
    def test_defaults_for_nothing(self):
        self.assertEqual(cc.clean(None), cc.DEFAULTS)
        self.assertEqual(cc.clean({}), cc.DEFAULTS)

    def test_bad_values(self):
        out = cc.clean({"orbit_speed": "fast", "pan_speed": 1000, "zoom_speed": -5,
                        "glide": "250", "smooth": "maybe"})
        self.assertEqual(out["orbit_speed"], cc.DEFAULTS["orbit_speed"])
        self.assertEqual(out["pan_speed"], cc.SPEED_MAX)
        self.assertEqual(out["zoom_speed"], cc.SPEED_MIN)
        self.assertEqual(out["glide"], cc.GLIDE_MAX)
        self.assertIs(out["smooth"], cc.DEFAULTS["smooth"])

    def test_strings_from_qsettings(self):
        # QSettings' ini files give strings back.
        out = cc.clean({"orbit_speed": "150", "smooth": "false", "glide": "0"})
        self.assertEqual(out["orbit_speed"], 150)
        self.assertIs(out["smooth"], False)
        self.assertEqual(out["glide"], 0)

    def test_unknown_keys_dropped(self):
        self.assertNotIn("evil", cc.clean({"evil": 1}))


class MathsTest(unittest.TestCase):
    def test_speeds_scale(self):
        self.assertAlmostEqual(cc.orbit_degrees_per_pixel(360, 100), 0.5)
        self.assertAlmostEqual(cc.orbit_degrees_per_pixel(360, 200), 1.0)
        self.assertAlmostEqual(math.exp(cc.wheel_zoom_log(1, 100)), 1.21)
        self.assertAlmostEqual(cc.wheel_zoom_log(-2, 50), -cc.WHEEL_LOG_STEP)
        self.assertGreater(cc.drag_zoom(10, 150, 100), 1.0)
        self.assertLess(cc.drag_zoom(-10, 150, 100), 1.0)
        self.assertAlmostEqual(cc.drag_zoom(10, 150, 200), cc.drag_zoom(20, 150, 100))

    def test_glide_decay(self):
        self.assertEqual(cc.decay(100.0, 0.016, 0), 0.0)
        tau = cc.glide_seconds(100)
        self.assertAlmostEqual(cc.decay(100.0, tau, 100), 100.0 / math.e)
        # Timed by the clock: one long frame is two short ones.
        self.assertAlmostEqual(cc.decay(cc.decay(80.0, 0.02, 40), 0.02, 40),
                               cc.decay(80.0, 0.04, 40))
        self.assertGreater(cc.glide_seconds(80), cc.glide_seconds(20))

    def test_ease_part(self):
        self.assertEqual(cc.ease_part(0.0), 0.0)
        self.assertGreater(cc.ease_part(0.016), 0.2)
        self.assertGreater(cc.ease_part(1.0), 0.99)

    def test_release_velocity(self):
        now = 10.0
        samples = [(9.92, 5, 0), (9.96, 8, 2), (9.99, 8, 2)]
        vx, vy = cc.release_velocity(samples, now)
        self.assertAlmostEqual(vx, 16 / 0.08)
        self.assertAlmostEqual(vy, 4 / 0.08)
        # Stopped before the release: no glide.
        self.assertIsNone(cc.release_velocity([(9.5, 5, 0), (9.6, 5, 0)], now))
        # Slow: no glide.
        self.assertIsNone(cc.release_velocity([(9.95, 0, 0), (9.99, 1, 0)], now))
        self.assertIsNone(cc.release_velocity([], now))


class StoreTest(_ScratchSettings):
    def test_save_load_and_notify(self):
        heard = []

        class View:
            def on(self, values):
                heard.append(values)

        view = View()
        cc.add_listener(view.on)
        saved = cc.save({"orbit_speed": 175, "smooth": False, "glide": 999})
        self.assertEqual(saved["glide"], cc.GLIDE_MAX)
        self.assertEqual(cc.load(), saved)
        self.assertEqual(heard, [saved])
        # Held weakly: a view that is gone drops out.
        del view
        gc.collect()
        cc.reset()
        self.assertEqual(len(heard), 1)
        self.assertEqual(cc._listeners, [])
        self.assertEqual(cc.load(), cc.DEFAULTS)

    def test_deleted_object_dropped(self):
        def broken(_values):
            raise RuntimeError("Internal C++ object already deleted.")

        cc.add_listener(broken)
        cc.save(cc.DEFAULTS)
        self.assertEqual(cc._listeners, [])


class StyleTest(_ScratchSettings):
    """The interactor style on an offscreen render window."""

    def setUp(self):
        super().setUp()
        import vtk
        from cnc_ui.widgets.viewport3d import ModalInteractorStyle
        self.style = ModalInteractorStyle()
        self.renderer = vtk.vtkRenderer()
        self.window = vtk.vtkRenderWindow()
        self.window.SetOffScreenRendering(1)
        self.window.AddRenderer(self.renderer)
        self.window.SetSize(400, 300)
        sphere = vtk.vtkSphereSource()
        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputConnection(sphere.GetOutputPort())
        actor = vtk.vtkActor()
        actor.SetMapper(mapper)
        self.renderer.AddActor(actor)
        self.renderer.ResetCamera()
        self.interactor = vtk.vtkRenderWindowInteractor()
        self.interactor.SetRenderWindow(self.window)
        self.interactor.SetInteractorStyle(self.style)
        self.style._renderer = self.renderer
        self.camera = self.renderer.GetActiveCamera()
        # Rendering offscreen is not what is tested here.
        self.style._render = lambda: None

    def tearDown(self):
        self.style.stop_motion()
        super().tearDown()

    def test_smooth_lines_wait_until_the_view_is_still(self):
        del self.style._render      # the real one, with the drawing itself off
        self.interactor.EnableRenderOff()
        self.window.SetMultiSamples(4)
        self.style._render()
        self.style._render()        # the second move must not forget the 4
        self.assertEqual(self.window.GetMultiSamples(), 0)
        self.assertTrue(self.style._still.isActive())
        self.style._smooth_again()
        self.assertEqual(self.window.GetMultiSamples(), 4)

    def test_smooth_lines_off_stay_off(self):
        del self.style._render
        self.interactor.EnableRenderOff()
        self.window.SetMultiSamples(0)
        self.style._render()
        self.assertFalse(self.style._still.isActive())
        self.assertEqual(self.window.GetMultiSamples(), 0)

    def test_no_drawing_after_shutdown(self):
        del self.style._render
        self.interactor.EnableRenderOff()
        self.window.SetMultiSamples(4)
        self.style._render()
        self.style._start_ticker()
        self.style.shutdown()
        self.assertFalse(self.style._still.isActive() or self.style._ticker.isActive())

    def test_follows_saved_settings(self):
        cc.save({"orbit_speed": 250, "smooth": False})
        self.assertEqual(self.style.camera["orbit_speed"], 250)
        self.assertFalse(self.style.camera["smooth"])

    def test_orbit_speed(self):
        self.style._orbit(0, -40)
        slow = self.style._elevation
        self.style._elevation = 0.0
        self.renderer.ResetCamera()
        self.style.set_camera({"orbit_speed": 200})
        self.style._orbit(0, -40)
        self.assertAlmostEqual(self.style._elevation, 2 * slow)

    def test_orbit_keeps_the_horizon(self):
        self.style._orbit(30, 500)
        self.assertEqual(self.style._elevation, -self.style._ELEVATION_LIMIT)
        self.assertGreater(self.camera.GetViewUp()[2], 0.0)

    def test_pan_speed(self):
        x0 = self.camera.GetFocalPoint()[0]
        self.style._pan(10, 0)
        one = self.camera.GetFocalPoint()[0] - x0
        self.assertLess(one, 0.0)       # the scene follows the pointer
        self.style.set_camera({"pan_speed": 300})
        x1 = self.camera.GetFocalPoint()[0]
        self.style._pan(10, 0)
        self.assertAlmostEqual(self.camera.GetFocalPoint()[0] - x1, 3 * one, places=6)

    def test_wheel_without_smoothing(self):
        self.style.set_camera({"smooth": False})
        before = self.camera.GetDistance()
        with mock.patch.object(self.style, "FindPokedRenderer"), \
                mock.patch.object(self.style, "GetCurrentRenderer", return_value=self.renderer):
            self.style._wheel(1)
        self.assertAlmostEqual(before / self.camera.GetDistance(), 1.21)
        self.assertFalse(self.style._ticker.isActive())

    def test_wheel_eases_to_the_same_zoom(self):
        before = self.camera.GetDistance()
        with mock.patch.object(self.style, "FindPokedRenderer"), \
                mock.patch.object(self.style, "GetCurrentRenderer", return_value=self.renderer):
            self.style._wheel(1)
        self.assertTrue(self.style._ticker.isActive())
        self.assertAlmostEqual(self.camera.GetDistance(), before)    # not at once
        clock = [100.0]
        with mock.patch("cnc_ui.widgets.viewport3d.time.monotonic", lambda: clock[0]):
            self.style._last_tick = clock[0]
            for _ in range(40):
                clock[0] += 0.016
                self.style._tick()
        self.assertAlmostEqual(before / self.camera.GetDistance(), 1.21, places=3)
        self.assertFalse(self.style._ticker.isActive())

    def test_glide_after_a_quick_release(self):
        clock = [50.0]
        with mock.patch("cnc_ui.widgets.viewport3d.time.monotonic", lambda: clock[0]):
            self.style._drag = ("left", "orbit")
            self.style._samples.extend([(49.95, 6, 0), (49.97, 6, 0), (49.99, 6, 0)])
            self.style._release("left")
            self.assertIsNotNone(self.style._glide)
            start = self.camera.GetPosition()
            clock[0] += 0.016
            self.style._tick()
            self.assertNotEqual(self.camera.GetPosition(), start)
            for _ in range(300):
                clock[0] += 0.016
                self.style._tick()
        self.assertIsNone(self.style._glide)
        self.assertFalse(self.style._ticker.isActive())

    def test_no_glide_when_off_or_stopped(self):
        self.style.set_camera({"glide": 0})
        self.style._drag = ("left", "orbit")
        self.style._samples.extend([(0.0, 6, 0)])
        self.style._release("left")
        self.assertIsNone(self.style._glide)

    def test_moved_elsewhere_stops_the_glide(self):
        # A view button (Top, Fit) moves the camera: it wins.
        self.style._glide = ("orbit", 500.0, 0.0)
        self.style._start_ticker()
        self.camera.SetPosition(10.0, 10.0, 10.0)
        self.style._tick()
        self.assertIsNone(self.style._glide)
        self.assertEqual(self.camera.GetPosition(), (10.0, 10.0, 10.0))

    def test_press_catches_the_glide(self):
        self.style._glide = ("pan", 500.0, 0.0)
        self.style._start_ticker()
        self.style.cancel_drag()
        self.assertIsNone(self.style._glide)
        self.assertFalse(self.style._ticker.isActive())


class SettingsPageTest(_ScratchSettings):
    def test_camera_tab_saves(self):
        from cnc_ui.widgets.viewport3d_settings_page import Viewport3DSettingsPage
        page = Viewport3DSettingsPage()
        self.assertEqual(page._camera_values(), cc.DEFAULTS)
        page._camera_spins["zoom_speed"].setValue(200)
        page._camera_smooth_combo.setCurrentIndex(page._camera_smooth_combo.findData(False))
        self.assertFalse(page._camera_spins["glide"].isEnabled())
        page.save()
        self.assertEqual(cc.load()["zoom_speed"], 200)
        self.assertFalse(cc.load()["smooth"])
        page.reset_to_defaults()
        self.assertEqual(page._camera_values(), cc.DEFAULTS)
        page.revert()           # Close without Save: the saved values again
        self.assertEqual(page._camera_values()["zoom_speed"], 200)
        page.deleteLater()


if __name__ == "__main__":
    unittest.main()
