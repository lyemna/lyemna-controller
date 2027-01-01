# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Tests for the interface themes (run: python -m unittest discover tests)."""

import dataclasses
import os
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cnc_ui import theme, theme_reload  # noqa: E402
from cnc_ui.widgets import icons  # noqa: E402

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_ROOT = Path(__file__).resolve().parent.parent / "cnc_ui"


class PaletteTest(unittest.TestCase):
    def test_every_colour_is_valid(self):
        for palette in theme.PALETTES.values():
            for f in dataclasses.fields(palette):
                value = getattr(palette, f.name)
                if f.name == "name":
                    continue
                if f.name == "syntax":
                    for category, color in value.items():
                        self.assertRegex(color, _HEX, f"{palette.name}.syntax[{category}]")
                elif value != "white":
                    self.assertRegex(value, _HEX, f"{palette.name}.{f.name}")

    def test_same_syntax_categories(self):
        categories = {frozenset(p.syntax) for p in theme.PALETTES.values()}
        self.assertEqual(len(categories), 1)

    def test_default_is_a_palette(self):
        self.assertIn(theme.DEFAULT_UI_THEME, theme.PALETTES)
        self.assertIn(theme.ACTIVE_UI_THEME, theme.PALETTES)

    def test_save_rejects_unknown_name(self):
        with self.assertRaises(ValueError):
            theme.save_ui_theme_name("Neon")


class NoHardCodedColoursTest(unittest.TestCase):
    """Colours belong in theme.py (CONTRIBUTING.md), or a White theme breaks."""

    # Files with their own fixed colours on purpose: the keyboard variants
    # are themes themselves, the splash is the brand image, and icons.py
    # names the colours the icon files are drawn in.
    _ALLOWED = {"icons.py", "keyboard_themes.py", "splash.py", "theme.py"}

    def test_widgets_use_theme_constants(self):
        literal = re.compile(r"#[0-9a-fA-F]{6}\b|color: white|QColor\(\"white\"\)")
        for path in sorted(_ROOT.rglob("*.py")):
            if path.name in self._ALLOWED:
                continue
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if line.lstrip().startswith("#"):
                    continue
                self.assertIsNone(
                    literal.search(line), f"{path.relative_to(_ROOT)}:{number}: {line.strip()}"
                )


class IconRecolourTest(unittest.TestCase):
    def test_attribute_and_style_forms(self):
        svg = (
            '<path stroke="#E6EDF8"/><path style="stroke: #e5e7eb; fill: rgb(227, 227, 227)"/>'
            '<path fill="#e6edf8aa"/>'
        )
        themed = icons._RECOLOR_RE.sub(lambda m: icons._RECOLOR_LOWER[m.group(0).lower()], svg)
        self.assertEqual(themed.count(theme.ICON_COLOR), 3 if theme.ICON_COLOR != "#e6edf8" else 4)
        # An 8-digit colour is a different colour, not a prefix match.
        self.assertIn("#e6edf8aa", themed)


class LiveSwitchTest(unittest.TestCase):
    """The UI is rebuilt from re-imported modules when the theme changes
    (theme_reload.py, CncMainWindow.apply_ui_theme)."""

    def test_machine_side_is_never_reloaded(self):
        order = theme_reload.theme_dependents(theme_reload.dependency_graph(self._cache))
        self.assertEqual(order[0], "cnc_ui.theme")
        for kept in (
            "cnc_ui.linuxcnc_bridge", "cnc_ui.atc_settings_store", "cnc_ui.probe_settings_store",
            "cnc_ui.tls_settings_store", "cnc_ui.tool_table", "cnc_ui.plugins.manager",
            "cnc_ui.ui_hal", "cnc_ui.qt_util", "cnc_ui.theme_reload", "cnc_ui.atc",
            "cnc_ui.zones", "cnc_ui.zone_settings_store", "cnc_ui.zone_guard",
        ):
            self.assertNotIn(kept, order)

    def setUp(self):
        import tempfile
        self._tmp = tempfile.TemporaryDirectory()
        self._cache = self._tmp.name
        theme_reload._graph_cache = (None, None)

    def tearDown(self):
        self._tmp.cleanup()

    def test_import_graph_cached(self):
        """Read once, then from memory or the saved file while no source
        changed; a damaged or foreign file is read again from the sources."""
        import json
        first = theme_reload.dependency_graph(self._cache)
        cache = Path(self._cache) / theme_reload._CACHE_FILE
        self.assertTrue(cache.is_file())
        if os.name != "nt":
            self.assertEqual(cache.stat().st_mode & 0o777, 0o600)
        theme_reload._graph_cache = (None, None)
        self.assertEqual(theme_reload.dependency_graph(self._cache), first)
        data = json.loads(cache.read_text(encoding="utf-8"))
        data["graph"]["cnc_ui.theme"] = ["not.a.module"]
        cache.write_text(json.dumps(data), encoding="utf-8")
        theme_reload._graph_cache = (None, None)
        self.assertEqual(theme_reload.dependency_graph(self._cache), first)
        cache.write_text("{broken", encoding="utf-8")
        theme_reload._graph_cache = (None, None)
        self.assertEqual(theme_reload.dependency_graph(self._cache), first)

    def test_dependencies_reload_first(self):
        graph = theme_reload.dependency_graph(self._cache)
        order = theme_reload.theme_dependents(graph)
        position = {name: i for i, name in enumerate(order)}
        for name in order:
            for dep in graph[name]:
                if dep in position:
                    self.assertLess(position[dep], position[name], f"{dep} before {name}")

    def test_no_lambda_on_lasting_signals(self):
        """A lambda connected to the bridge or a store outlives its widget
        (Qt only drops bound-method connections): use qt_util.connect_while."""
        pattern = re.compile(
            r"\b(?:self\._)?(?:bridge|store|manager|table|tool_table)\.[a-zA-Z_]+\.connect\(\s*(lambda|partial)"
        )
        for path in sorted((_ROOT / "widgets").glob("*.py")):
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                self.assertIsNone(pattern.search(line), f"{path.name}:{number}: {line.strip()}")


if __name__ == "__main__":
    unittest.main()
