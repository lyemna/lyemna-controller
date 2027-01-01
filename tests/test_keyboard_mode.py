# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Settings > Interface > On-screen keyboard in the main window: "When
typing" follows the focused field, "Off" removes the keyboard and frees
the slider between the 3D view and the pages (main_window)."""

import os
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QSettings, Qt, QTimer  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from cnc_ui import interface_config  # noqa: E402
from cnc_ui import main_window as mw  # noqa: E402
from cnc_ui.widgets.keyboard import wants_keyboard  # noqa: E402

_APP = QApplication.instance() or QApplication([])

_METHODS = (
    "_hide_keyboard", "_show_keyboard", "_typing_in", "_apply_keyboard_mode",
    "_on_keyboard_mode", "_on_focus_changed", "_hide_keyboard_after_typing",
    "_scroll_to_field", "_apply_pages_width", "_on_split_moved", "_save_pages_width",
    "_width_section", "_pages_min_width", "_DESIGN_PANEL_MARGIN", "_reapply_pages_width",
)


class _Window(QWidget):
    """The main window's keyboard and slider code on a small window: the
    real one needs LinuxCNC and VTK."""


for _name in _METHODS:
    setattr(_Window, _name, getattr(mw.CncMainWindow, _name))


_OPEN = []


def _close_windows():
    while _OPEN:
        w = _OPEN.pop()
        w._keyboard_hide_timer.stop()
        w.close()
        w.deleteLater()
    QApplication.sendPostedEvents()


class _DesignPage:
    """The Design page as the slider sees it: 2D values or a plugin panel."""

    def __init__(self, panel=False, need=200):
        self.panel, self.need = panel, need

    def panel_shown(self):
        return self.panel

    def current_min_width(self):
        return self.need


class _MachinePanel:
    """Where the Machine page's DRO was put (beside the jog or above it)."""

    def __init__(self):
        self.beside = None

    def set_dro_beside(self, beside):
        self.beside = beside


def _window(mode, section="Machine", design_page=None, kiosk=False):
    w = _Window()
    w._last_section = section
    w._kiosk = kiosk
    w.stackside = types.SimpleNamespace(design_page=design_page or _DesignPage(),
                                        machine_panel=_MachinePanel())
    _OPEN.append(w)
    w._keyboard_mode = mode
    w._keyboard_hide_timer = QTimer(w)
    w._keyboard_hide_timer.setSingleShot(True)
    w._keyboard_hide_timer.timeout.connect(w._hide_keyboard_after_typing)
    w._pages_width_timer = QTimer(w)
    root = QVBoxLayout(w)
    w.field = QLineEdit()
    w.readonly = QPlainTextEdit()
    w.readonly.setReadOnly(True)
    w.button = QPushButton("Go")
    w.keyboard = QLabel("keyboard")
    w.show_keyboard_btn = QPushButton("show")
    w.left_container, w.right_container = QWidget(), QWidget()
    w._split = QSplitter(Qt.Horizontal)
    w._split.addWidget(w.left_container)
    w._split.addWidget(w.right_container)
    for child in (w.field, w.readonly, w.button, w.keyboard, w.show_keyboard_btn, w._split):
        root.addWidget(child)
    w.resize(1900, 600)
    w.setAttribute(Qt.WA_DontShowOnScreen)
    w.show()
    w._apply_keyboard_mode()
    w._apply_pages_width()
    return w


class _Settings(unittest.TestCase):
    def setUp(self):
        for name in ("ORG", "APP"):
            p = mock.patch.object(interface_config, name, f"LyemnaKbdTest{name}")
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self._remove_settings_file)
        QSettings(interface_config.ORG, interface_config.APP).clear()
        self.addCleanup(_close_windows)

    def _remove_settings_file(self):
        path = Path(QSettings(interface_config.ORG, interface_config.APP).fileName())
        path.unlink(missing_ok=True)
        try:
            path.parent.rmdir()
        except OSError:
            pass


class WantsKeyboardTest(unittest.TestCase):
    def test_fields_to_write_in(self):
        self.assertTrue(wants_keyboard(QLineEdit()))
        self.assertTrue(wants_keyboard(QSpinBox()))
        viewer = QPlainTextEdit()
        viewer.setReadOnly(True)
        self.assertFalse(wants_keyboard(viewer))
        self.assertFalse(wants_keyboard(QPushButton()))
        self.assertFalse(wants_keyboard(None))


class ModesTest(_Settings):
    def test_portrait_dro_follows_the_keyboard(self):
        # Portrait: beside the jog with an on-screen keyboard, above it
        # when a real keyboard frees the room; landscape: always above.
        w = _window("shown", kiosk=True)
        self.assertTrue(w.stackside.machine_panel.beside)
        w._on_keyboard_mode("off")
        self.assertFalse(w.stackside.machine_panel.beside)
        w._on_keyboard_mode("typing")
        self.assertTrue(w.stackside.machine_panel.beside)
        self.assertFalse(_window("shown").stackside.machine_panel.beside)

    def test_shown_keeps_the_keyboard_and_its_button(self):
        w = _window("shown")
        self.assertTrue(w.keyboard.isVisible())
        w._hide_keyboard()
        self.assertTrue(w.show_keyboard_btn.isVisible())

    def test_off_removes_keyboard_and_button(self):
        w = _window("off")
        self.assertFalse(w.keyboard.isVisible())
        self.assertFalse(w.show_keyboard_btn.isVisible())
        w._show_keyboard()  # nothing can bring it back
        self.assertFalse(w.keyboard.isVisible())

    def test_typing_follows_the_field(self):
        w = _window("typing")
        self.assertFalse(w.keyboard.isVisible())
        self.assertFalse(w.show_keyboard_btn.isVisible())
        w._on_focus_changed(None, w.field)
        self.assertTrue(w.keyboard.isVisible())
        # Read-only text and buttons: down, after the timer.
        w._on_focus_changed(w.field, w.readonly)
        self.assertTrue(w._keyboard_hide_timer.isActive())
        with mock.patch.object(QApplication, "focusWidget", return_value=w.readonly):
            w._hide_keyboard_after_typing()
        self.assertFalse(w.keyboard.isVisible())
        self.assertFalse(w.show_keyboard_btn.isVisible())

    def test_typing_passing_between_fields_stays_up(self):
        w = _window("typing")
        w._on_focus_changed(None, w.field)
        w._on_focus_changed(w.field, w.button)
        w._on_focus_changed(w.button, w.field)
        self.assertFalse(w._keyboard_hide_timer.isActive())
        self.assertTrue(w.keyboard.isVisible())

    def test_typing_waits_for_the_finger(self):
        w = _window("typing")
        w._on_focus_changed(None, w.field)
        with mock.patch.object(QApplication, "focusWidget", return_value=w.button), \
                mock.patch.object(QApplication, "mouseButtons", return_value=Qt.LeftButton):
            w._hide_keyboard_after_typing()
        self.assertTrue(w.keyboard.isVisible())
        self.assertTrue(w._keyboard_hide_timer.isActive())

    def test_other_modes_ignore_focus(self):
        w = _window("off")
        w._on_focus_changed(None, w.field)
        self.assertFalse(w.keyboard.isVisible())


class SliderTest(_Settings):
    def test_fixed_with_the_keyboard(self):
        w = _window("shown")
        self.assertFalse(w._split.handle(1).isEnabled())
        self.assertEqual(w.right_container.width(), mw._RIGHT_COLUMN_WIDTH)
        self.assertEqual(w.right_container.minimumWidth(), w.right_container.maximumWidth())

    def test_free_with_keyboard_off(self):
        interface_config.save_pages_width(1000)
        w = _window("off")
        self.assertTrue(w._split.handle(1).isEnabled())
        self.assertEqual(w.right_container.minimumWidth(), interface_config.PAGES_WIDTH_MIN)
        self.assertEqual(w.right_container.maximumWidth(), interface_config.PAGES_WIDTH_MAX)
        self.assertEqual(w._split.sizes()[1], 1000)
        total = sum(w._split.sizes())
        w._split.setSizes([total - 700, 700])
        w._save_pages_width()
        self.assertEqual(interface_config.load_pages_width(), 700)

    def test_pages_share_one_width_from_the_start(self):
        # Nothing saved: the pages start narrow, the 3D view gets the rest;
        # the slider on one page sets every page but Design.
        w = _window("off")
        self.assertEqual(w._split.sizes()[1], interface_config.PAGES_WIDTH_START)
        total = sum(w._split.sizes())
        w._split.setSizes([total - 900, 900])
        w._save_pages_width()
        for section in ("ATC", "Calculator", "ncCam", "Help"):
            w._last_section = section
            w._apply_pages_width()
            self.assertEqual(w._split.sizes()[1], 900)
        w._last_section = "Design"
        w.stackside.design_page = _DesignPage(panel=True, need=200)
        w._apply_pages_width()
        self.assertEqual(w._split.sizes()[1], interface_config.DESIGN_PAGES_WIDTH_MIN)

    def test_design_has_its_own_narrower_width(self):
        interface_config.save_pages_width(800)
        w = _window("off", "Design", _DesignPage(panel=True, need=200))
        # The plugin's panel: down to DESIGN_PAGES_WIDTH_MIN, and that narrow
        # until the slider moves (the 3D view gets the room).
        self.assertEqual(w.right_container.minimumWidth(), interface_config.DESIGN_PAGES_WIDTH_MIN)
        self.assertEqual(w._split.sizes()[1], interface_config.DESIGN_PAGES_WIDTH_MIN)
        total = sum(w._split.sizes())
        w._split.setSizes([total - 400, 400])
        w._save_pages_width()
        self.assertEqual(interface_config.load_pages_width("Design"), 400)
        self.assertEqual(interface_config.load_pages_width(), 800)    # other pages unchanged
        # A wider panel needs more; the 2D values keep the usual minimum.
        w.stackside.design_page = _DesignPage(panel=True, need=400)
        w._apply_pages_width()
        self.assertEqual(w.right_container.minimumWidth(), 400 + mw.CncMainWindow._DESIGN_PANEL_MARGIN)
        w.stackside.design_page = _DesignPage(panel=False)
        w._apply_pages_width()
        self.assertEqual(w.right_container.minimumWidth(), interface_config.PAGES_WIDTH_MIN)
        # Leaving Design: the pages' own width again.
        w._last_section = "Machine"
        w._apply_pages_width()
        self.assertEqual(w._split.sizes()[1], 800)

    def test_window_resize_puts_the_width_back(self):
        # At start the splitter gives the pages what they ask for once the
        # window grows; the resize puts the start width back.
        w = _window("off")
        total = sum(w._split.sizes())
        w._split.setSizes([total - 730, 730])
        w._reapply_pages_width()
        self.assertEqual(w._split.sizes()[1], interface_config.PAGES_WIDTH_START)
        # Not while a drag's width waits to be saved.
        w._split.setSizes([total - 730, 730])
        w._pages_width_timer.start(10000)
        w._reapply_pages_width()
        self.assertEqual(w._split.sizes()[1], 730)

    def test_design_width_clamped(self):
        interface_config.save_pages_width(10, "Design")
        self.assertEqual(interface_config.load_pages_width("Design"), interface_config.DESIGN_PAGES_WIDTH_MIN)

    def test_mode_change_locks_it_again(self):
        w = _window("off")
        w._on_keyboard_mode("shown")
        self.assertFalse(w._split.handle(1).isEnabled())
        self.assertEqual(w.right_container.maximumWidth(), mw._RIGHT_COLUMN_WIDTH)


class NarrowCalculatorTest(unittest.TestCase):
    """The slider can make the pages 640 px wide: the calculator then
    puts History / Saved under its keys instead of cutting them off."""

    def _page(self, width):
        from cnc_ui.widgets.calculator_page import CalculatorPage
        from cnc_ui.widgets.stackside import VerticalScrollArea
        page = CalculatorPage()
        area = VerticalScrollArea(page)
        self.addCleanup(area.deleteLater)
        area.resize(width, 970)
        area.setAttribute(Qt.WA_DontShowOnScreen)
        area.show()
        for _ in range(3):
            _APP.processEvents()
        return page

    def test_side_by_side_at_the_usual_width(self):
        page = self._page(mw._RIGHT_COLUMN_WIDTH)
        self.assertTrue(page.is_side_by_side())
        self.assertLessEqual(page._lists.geometry().right(), page.width())

    def test_lists_below_when_narrow(self):
        page = self._page(interface_config.PAGES_WIDTH_MIN)
        self.assertFalse(page.is_side_by_side())
        self.assertLessEqual(page._keys.geometry().right(), page.width())
        self.assertLessEqual(page._lists.geometry().right(), page.width())
        self.assertGreater(page._lists.geometry().top(), page._keys.geometry().top())


class BottomPanelTest(unittest.TestCase):
    """Spindle / Feed / Main hides in Design, ncCam and Zones (their view
    takes the full height), but not while a program runs."""

    def _window(self, section):
        from types import SimpleNamespace
        w = SimpleNamespace(_last_section=section, _program_running=False, _viewport_fullscreen=False,
                            fixedside=QWidget())
        w.fixedside.setAttribute(Qt.WA_DontShowOnScreen)
        w.fixedside.show()
        w._update = lambda: mw.CncMainWindow._update_fixedside(w)
        return w

    def test_hidden_in_the_full_view_sections(self):
        for section in mw._FULL_VIEW_SECTIONS:
            w = self._window(section)
            w._update()
            self.assertTrue(w.fixedside.isHidden(), section)
        w = self._window("Machine")
        w._update()
        self.assertFalse(w.fixedside.isHidden())

    def test_back_while_a_program_runs(self):
        w = self._window("Design")
        w._update_fixedside = w._update
        w._apply_full_page = lambda: None       # no plugin page here
        mw.CncMainWindow._on_interp_idle(w, False)
        self.assertFalse(w.fixedside.isHidden())
        mw.CncMainWindow._on_interp_idle(w, True)
        self.assertTrue(w.fixedside.isHidden())

    def test_viewport_fullscreen_hides_it(self):
        w = self._window("Machine")
        w._viewport_fullscreen = True
        w._update()
        self.assertTrue(w.fixedside.isHidden())


class SpinButtonsTest(unittest.TestCase):
    """Number fields have no up / down arrows anywhere (interface_config.
    hide_spin_buttons, installed by main.py)."""

    def test_every_spin_box_loses_its_arrows(self):
        from PySide6.QtWidgets import QAbstractSpinBox, QDoubleSpinBox

        interface_config.hide_spin_buttons(_APP)
        interface_config.hide_spin_buttons(_APP)                 # once is enough
        self.assertIsNotNone(_APP._lyemna_no_spin_buttons)
        holder = QWidget()
        layout = QVBoxLayout(holder)
        boxes = [QSpinBox(), QDoubleSpinBox()]
        for box in boxes:
            layout.addWidget(box)
        holder.setAttribute(Qt.WA_DontShowOnScreen)
        holder.show()                                             # polished on show
        for box in boxes:
            self.assertEqual(box.buttonSymbols(), QAbstractSpinBox.NoButtons)
        later = QDoubleSpinBox(holder)                            # one made afterwards
        later.show()
        self.assertEqual(later.buttonSymbols(), QAbstractSpinBox.NoButtons)
        holder.deleteLater()


if __name__ == "__main__":
    unittest.main()
