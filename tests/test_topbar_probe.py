# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Top bar Probe and TLS badges: wired on this machine or not, hit or not."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from cnc_ui import linuxcnc_bridge
from cnc_ui.linuxcnc_bridge import (
    DEFAULT_PROBE_PIN,
    LinuxCNCBridge,
    parse_probe_installed,
    parse_probe_pin,
    parse_tls_pin,
)
from cnc_ui.theme import APP_BG, STATUS_HIGH, TOOLPATH_RAPID_COLOR
from cnc_ui.widgets.topbar import TopBarWidget


class ProbeBadgeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.bar = TopBarWidget()

    def tearDown(self):
        self.bar.shutdown()
        self.bar.deleteLater()

    def text(self):
        return self.bar.probe_label.text()

    def background(self):
        style = self.bar.probe_label.styleSheet()
        return style.split("background-color:")[1].split(";")[0].strip()

    def test_no_probe(self):
        self.bar.set_probe_status(False, False)
        self.assertEqual(self.text(), "Probe: OFF")
        self.assertEqual(self.background(), APP_BG)

    def test_probe_wired_and_free(self):
        self.bar.set_probe_status(True, False)
        self.assertEqual(self.text(), "Probe: ON")
        self.assertEqual(self.background(), TOOLPATH_RAPID_COLOR)

    def test_probe_hit(self):
        self.bar.set_probe_status(True, True)
        self.assertEqual(self.text(), "Probe: ON")
        self.assertEqual(self.background(), STATUS_HIGH)
        self.bar.set_probe_status(True, False)
        self.assertEqual(self.background(), TOOLPATH_RAPID_COLOR)

    def test_hit_without_probe_is_no_probe(self):
        self.bar.set_probe_status(False, True)
        self.assertEqual(self.text(), "Probe: OFF")
        self.assertEqual(self.background(), APP_BG)


class TlsBadgeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.bar = TopBarWidget()

    def tearDown(self):
        self.bar.shutdown()
        self.bar.deleteLater()

    def badge(self):
        label = self.bar.tls_label
        bg = label.styleSheet().split("background-color:")[1].split(";")[0].strip()
        return label.text(), bg

    def test_states(self):
        self.bar.set_tls_status(False, False)
        self.assertEqual(self.badge(), ("TLS: OFF", APP_BG))
        self.bar.set_tls_status(True, False)
        self.assertEqual(self.badge(), ("TLS: ON", TOOLPATH_RAPID_COLOR))
        self.bar.set_tls_status(True, True)
        self.assertEqual(self.badge(), ("TLS: ON", STATUS_HIGH))
        self.bar.set_tls_status(False, True)
        self.assertEqual(self.badge(), ("TLS: OFF", APP_BG))


class ProbeIniTest(unittest.TestCase):
    def test_tls_pin(self):
        self.assertIsNone(parse_tls_pin(None))
        self.assertIsNone(parse_tls_pin(" "))
        self.assertIsNone(parse_tls_pin("not 4"))
        self.assertEqual(parse_tls_pin("not.4.out"), "not.4.out")

    def test_pin_default_and_valid(self):
        self.assertEqual(parse_probe_pin(None), DEFAULT_PROBE_PIN)
        self.assertEqual(parse_probe_pin("  "), DEFAULT_PROBE_PIN)
        self.assertEqual(parse_probe_pin("not.7.out"), "not.7.out")
        self.assertEqual(parse_probe_pin("lcec.0.5.din-7"), "lcec.0.5.din-7")

    def test_pin_malformed_is_none(self):
        for bad in ("not 7", "a;b", "$(rm)", "x" * 80, "../x", ".x"):
            self.assertIsNone(parse_probe_pin(bad), bad)

    def test_installed(self):
        for value in ("YES", "yes", "True", "1"):
            self.assertIs(parse_probe_installed(value), True)
        for value in ("NO", "false", "0"):
            self.assertIs(parse_probe_installed(value), False)
        for value in (None, "", "AUTO", "maybe"):
            self.assertIsNone(parse_probe_installed(value))


class _FakeHal:
    def __init__(self, writer, value):
        self.writer = writer
        self.value = value

    def pin_has_writer(self, name):
        return self.writer

    def get_value(self, name):
        return self.value


class BridgeProbeStatusTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def status(self, installed_cfg, writer, value):
        bridge = LinuxCNCBridge(spawn=False)
        bridge._probe_installed = installed_cfg
        seen = []
        bridge.probeStatusChanged.connect(lambda i, h: seen.append((i, h)))
        saved = linuxcnc_bridge.hal
        linuxcnc_bridge.hal = _FakeHal(writer, value)
        try:
            bridge._emit_probe_status()
        finally:
            linuxcnc_bridge.hal = saved
        return seen[-1]

    def test_auto_detects_wired_pin(self):
        self.assertEqual(self.status(None, True, 0), (True, False))
        self.assertEqual(self.status(None, True, 1), (True, True))

    def test_auto_unwired_pin_is_no_probe(self):
        self.assertEqual(self.status(None, False, 1), (False, False))

    def test_tls_without_pin_is_off(self):
        bridge = LinuxCNCBridge(spawn=False)
        seen = []
        bridge.tlsStatusChanged.connect(lambda i, h: seen.append((i, h)))
        saved = linuxcnc_bridge.hal
        linuxcnc_bridge.hal = _FakeHal(True, 1)
        try:
            bridge._tls_status_pin = None
            bridge._emit_tls_status()
            bridge._tls_status_pin = "not.4.out"
            bridge._emit_tls_status()
        finally:
            linuxcnc_bridge.hal = saved
        self.assertEqual(seen, [(False, False), (True, True)])

    def test_forced(self):
        self.assertEqual(self.status(True, False, 1), (True, True))
        self.assertEqual(self.status(False, True, 1), (False, False))


if __name__ == "__main__":
    unittest.main()
