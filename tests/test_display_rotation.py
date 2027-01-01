# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Tests for turning the screen with the layout (run: python -m unittest discover tests)."""

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

from cnc_ui import display_rotation as dr  # noqa: E402
from cnc_ui import interface_config  # noqa: E402
from cnc_ui.radial_menu_config import APP, ORG  # noqa: E402

_APP = QApplication.instance() or QApplication([])

XRANDR = """\
Screen 0: minimum 320 x 200, current 1080 x 1920, maximum 8192 x 8192
HDMI-1 connected primary 1080x1920+0+0 left (normal left inverted right x axis y axis) 346mm x 194mm
   1920x1080     59.93*+
HDMI-2 connected (normal left inverted right x axis y axis)
   1920x1080     60.00 +
DSI-1 connected 800x480+1080+0 (normal left inverted right x axis y axis) 155mm x 86mm
HDMI-3 disconnected (normal left inverted right x axis y axis)
"""

XINPUT = """\
⎡ Virtual core pointer                    \tid=2\t[master pointer  (3)]
⎜   ↳ Virtual core XTEST pointer              \tid=4\t[slave  pointer  (2)]
\tReporting 3 classes:
\t\tClass originated from: 4. Type: XIButtonClass
⎜   ↳ ILITEK ILITEK-TP                        \tid=7\t[slave  pointer  (2)]
\tReporting 5 classes:
\t\tClass originated from: 7. Type: XITouchClass
\t\tTouch mode: direct
\t\tMax number of touches: 10
⎜   ↳ SynPS/2 Synaptics TouchPad              \tid=9\t[slave  pointer  (2)]
\tReporting 6 classes:
\t\tClass originated from: 9. Type: XITouchClass
\t\tTouch mode: dependent
⎜   ↳ Logitech USB Optical Mouse              \tid=10\t[slave  pointer  (2)]
\tReporting 4 classes:
\t\tClass originated from: 10. Type: XIButtonClass
⎣ Virtual core keyboard                   \tid=3\t[master keyboard (2)]
"""

WLR = """\
HDMI-A-1 "Dell Inc. DELL P2219H (HDMI-A-1)"
  Enabled: yes
  Modes:
    1920x1080 px, 60.000000 Hz (preferred, current)
  Position: 0,0
  Transform: 90
  Scale: 1.000000
HDMI-A-2 "Unknown"
  Enabled: no
  Transform: normal
DSI-1 "DSI"
  Enabled: yes
  Transform: flipped-90
"""


class ParseTest(unittest.TestCase):
    def test_xrandr_connected_outputs_and_rotation(self):
        self.assertEqual(dr.parse_xrandr(XRANDR),
                         {"HDMI-1": "left", "HDMI-2": "normal", "DSI-1": "normal"})

    def test_xinput_touch_screens_only(self):
        # The touchpad (dependent) and the mouse are left out.
        self.assertEqual(dr.parse_xinput_touch(XINPUT), [7])

    def test_wlr_randr(self):
        self.assertEqual(dr.parse_wlr_randr(WLR), {"HDMI-A-1": "left", "DSI-1": None})

    def test_input_devices_touch_screens(self):
        text = (
            'N: Name="ILITEK ILITEK-TP"\nB: PROP=2\nB: EV=1b\n\n'
            'N: Name="SynPS/2 Synaptics TouchPad"\nB: PROP=5\nB: EV=b\n\n'
            'N: Name="vc4-hdmi-0"\nB: PROP=20\nB: EV=100017\n\n'
            'N: Name="Logitech USB Optical Mouse"\nB: PROP=0\nB: EV=17\n'
        )
        self.assertEqual(dr.parse_input_devices(text), ["ILITEK ILITEK-TP"])
        self.assertEqual(dr.parse_input_devices("B: PROP=zz\n"), [])

    def test_odd_output_names_are_dropped(self):
        text = "HDMI;rm -rf connected 10x10+0+0 (normal left)\n"
        self.assertEqual(dr.parse_xrandr(text), {})


class RotationForTest(unittest.TestCase):
    def test_none_leaves_the_screen(self):
        self.assertIsNone(dr.rotation_for("kiosk", "none"))
        self.assertIsNone(dr.rotation_for("landscape", "none"))
        self.assertIsNone(dr.rotation_for("kiosk", "sideways"))

    def test_kiosk_turns_and_landscape_turns_back(self):
        self.assertEqual(dr.rotation_for("kiosk", "left"), "left")
        self.assertEqual(dr.rotation_for("kiosk", "right"), "right")
        self.assertEqual(dr.rotation_for("landscape", "right"), "normal")

    def test_session(self):
        self.assertEqual(dr.session({"DISPLAY": ":0"}, "linux"), "x11")
        self.assertEqual(dr.session({"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}, "linux"),
                         "wayland")
        self.assertIsNone(dr.session({}, "linux"))
        self.assertIsNone(dr.session({"DISPLAY": ":0"}, "win32"))

    def test_pick_output(self):
        connected = {"HDMI-1": "normal", "DSI-1": "normal"}
        self.assertEqual(dr.pick_output("DSI-1", connected), "DSI-1")
        self.assertEqual(dr.pick_output(":0.0", {"HDMI-1": "normal"}), "HDMI-1")
        with self.assertRaises(dr.DisplayError):
            dr.pick_output(":0.0", connected)
        with self.assertRaises(dr.DisplayError):
            dr.pick_output("HDMI-1", {})


class FakeTools:
    """Stands in for xrandr / xinput / wlr-randr: records each call."""

    def __init__(self, tools=("xrandr", "xinput"), xrandr=XRANDR, fail=()):
        self.tools = set(tools)
        self.xrandr = xrandr
        self.fail = set(fail)
        self.calls = []

    def tool(self, name):
        return f"/usr/bin/{name}" if name in self.tools else None

    def run(self, argv):
        self.calls.append(argv)
        name = os.path.basename(argv[0])
        if name in self.fail or " ".join(argv[1:2]) in self.fail:
            raise dr.DisplayError(f"{name} failed: boom")
        if argv[1:] == ["--query"]:
            return self.xrandr
        if argv[1:] == ["list", "--long"]:
            return XINPUT
        if name == "wlr-randr" and len(argv) == 1:
            return WLR
        return ""


class SetRotationTest(unittest.TestCase):
    def _patch(self, fake, session="x11"):
        for target, value in (("_tool", fake.tool), ("_run", fake.run),
                              ("session", lambda: session)):
            patcher = mock.patch.object(dr, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_x11_turns_the_screen_then_maps_the_touch_screen(self):
        fake = FakeTools()
        self._patch(fake)
        self.assertEqual(dr.set_rotation("HDMI-1", "right"), [])
        commands = [call[1:] for call in fake.calls]
        self.assertIn(["--output", "HDMI-1", "--rotate", "right"], commands)
        # After the turn: map-to-output reads the new rotation.
        turn = commands.index(["--output", "HDMI-1", "--rotate", "right"])
        self.assertEqual(commands[turn + 1:], [["list", "--long"], ["map-to-output", "7", "HDMI-1"]])
        # Never a shell, always the full tool path.
        self.assertTrue(all(call[0].startswith("/usr/bin/") for call in fake.calls))

    def test_missing_xinput_is_a_note_not_a_failure(self):
        fake = FakeTools(tools=("xrandr",))
        self._patch(fake)
        # No touch screen (a monitor and a mouse): nothing to say.
        with mock.patch.object(dr, "touch_screens", lambda: []):
            self.assertEqual(dr.set_rotation("HDMI-1", "left"), [])
        with mock.patch.object(dr, "touch_screens", lambda: ["ILITEK ILITEK-TP"]):
            notes = dr.set_rotation("HDMI-1", "left")
        self.assertEqual(len(notes), 1)
        self.assertIn("xinput", notes[0])
        self.assertIn(dr.XINPUT_HINT, notes[0])

    def test_failed_touch_mapping_is_a_note(self):
        fake = FakeTools(fail=("map-to-output",))
        self._patch(fake)
        notes = dr.set_rotation("HDMI-1", "left")
        self.assertEqual(len(notes), 1)
        self.assertIn("Touch device 7", notes[0])

    def test_unknown_output_or_rotation_is_refused(self):
        fake = FakeTools()
        self._patch(fake)
        with self.assertRaises(dr.DisplayError):
            dr.set_rotation("HDMI-3", "left")      # disconnected
        with self.assertRaises(ValueError):
            dr.set_rotation("HDMI-1", "sideways")
        self.assertFalse(any("--rotate" in call for call in fake.calls))

    def test_missing_xrandr(self):
        self._patch(FakeTools(tools=()))
        with self.assertRaises(dr.DisplayError):
            dr.outputs()

    def test_xrandr_failure(self):
        fake = FakeTools(fail=("--output",))
        self._patch(fake)
        with self.assertRaises(dr.DisplayError):
            dr.set_rotation("HDMI-1", "left")

    def test_wayland(self):
        fake = FakeTools(tools=("wlr-randr",))
        self._patch(fake, session="wayland")
        self.assertEqual(dr.outputs(), {"HDMI-A-1": "left", "DSI-1": None})
        self.assertEqual(dr.set_rotation("HDMI-A-1", "right"), [])
        self.assertEqual(fake.calls[-1][1:], ["--output", "HDMI-A-1", "--transform", "270"])

    def test_unsupported_session(self):
        self._patch(FakeTools(), session=None)
        with self.assertRaises(dr.DisplayError):
            dr.outputs()

    def test_run_reports_a_failing_tool(self):
        with self.assertRaises(dr.DisplayError):
            dr._run([sys.executable, "-c", "import sys; sys.exit('nope')"])
        with self.assertRaises(dr.DisplayError):
            dr._run(["/nonexistent/tool"])


class PortraitTurnSettingTest(unittest.TestCase):
    _KEY = "interface/portrait_turn"

    def setUp(self):
        self._saved = QSettings(ORG, APP).value(self._KEY)

    def tearDown(self):
        settings = QSettings(ORG, APP)
        if self._saved is None:
            settings.remove(self._KEY)
        else:
            settings.setValue(self._KEY, self._saved)

    def test_default_round_trip_and_fallback(self):
        QSettings(ORG, APP).remove(self._KEY)
        self.assertEqual(interface_config.load_portrait_turn(), "none")
        interface_config.save_portrait_turn("right")
        self.assertEqual(interface_config.load_portrait_turn(), "right")
        QSettings(ORG, APP).setValue(self._KEY, "upside")
        self.assertEqual(interface_config.load_portrait_turn(), "none")
        with self.assertRaises(ValueError):
            interface_config.save_portrait_turn("upside")

    def test_settings_page_emits_the_turn_alone(self):
        from cnc_ui.widgets.interface_settings_page import InterfaceSettingsPage

        interface_config.save_portrait_turn("none")
        page = InterfaceSettingsPage()
        turns, layouts = [], []
        page.portraitTurnChanged.connect(turns.append)
        page.layoutChanged.connect(layouts.append)
        page._turn_buttons["left"].click()
        page.save()
        self.assertEqual((turns, layouts), (["left"], []))
        self.assertEqual(interface_config.load_portrait_turn(), "left")
        page.deleteLater()


class CompactTest(unittest.TestCase):
    """A narrow portrait screen: Settings and Help move to the top bar."""

    def test_sidebar_and_top_bar(self):
        from cnc_ui.widgets.sidebar import SideBarWidget
        from cnc_ui.widgets.topbar import TopBarWidget

        sidebar = SideBarWidget(horizontal=True)
        topbar = TopBarWidget()
        try:
            full = sidebar.minimumSizeHint().width()
            sidebar.set_compact(True)
            topbar.set_compact(True)
            self.assertLess(sidebar.minimumSizeHint().width(), full)
            for name in ("Settings", "Help"):
                self.assertTrue(sidebar._buttons[name].isHidden())
                self.assertFalse(topbar._section_buttons[name].isHidden())
                # Touch-first: about 34 px or more.
                self.assertGreaterEqual(topbar._section_buttons[name].height(), 34)
            tapped = []
            topbar.sectionSelected.connect(tapped.append)
            topbar._section_buttons["Help"].click()
            self.assertEqual(tapped, ["Help"])
            topbar.set_active_section("Help")
            self.assertTrue(topbar._section_buttons["Help"].isChecked())
            topbar.set_active_section("Machine")
            self.assertFalse(topbar._section_buttons["Help"].isChecked())
            self.assertFalse(topbar._section_buttons["Settings"].isCheckable())
            sidebar.set_compact(False)
            topbar.set_compact(False)
            self.assertFalse(sidebar._buttons["Settings"].isHidden())
            self.assertTrue(topbar._section_buttons["Settings"].isHidden())
        finally:
            topbar.shutdown()
            sidebar.deleteLater()
            topbar.deleteLater()


class CountdownTest(unittest.TestCase):
    def test_times_out_as_turn_back(self):
        from cnc_ui.widgets.message_dialog import CountdownDialog

        dialog = CountdownDialog(None, "Screen turned", "Keep? {seconds} s", 2, "Keep", "Turn Back")
        self.assertIn("2 s", dialog.body_label.text())
        dialog._tick()
        self.assertIn("1 s", dialog.body_label.text())
        dialog._tick()
        self.assertEqual(dialog.result(), QDialog.Rejected)


if __name__ == "__main__":
    unittest.main()
