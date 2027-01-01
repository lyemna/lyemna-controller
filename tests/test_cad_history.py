# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The CAD Kernel's History bar (history.py): the steps, the marker, where
new features go, what is built, and the bar's taps and drags."""

import os
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.modules.setdefault("linuxcnc", None)
sys.modules.setdefault("hal", None)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["LYEMNA_DESIGN_LINK"] = "0"

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from cnc_ui.design_feed import DesignFeed
from cnc_ui.nccam import design as d
from cnc_ui.plugins import PluginManager

PLUGIN = Path(__file__).resolve().parent.parent / "builtin_plugins" / "cad_kernel"
PLANE = {"origin": [0.0, 0.0, 0.0], "normal": [0.0, 0.0, 1.0], "xdir": [1.0, 0.0, 0.0]}


def extrude(name="", distance=10.0):
    return {"type": "extrude", "mode": "join", "distance": distance, "plane": dict(PLANE), "name": name,
            "sketch": [{"kind": "rect", "p1": [0.0, 0.0], "p2": [40.0, 20.0]}],
            "loops": [[{"kind": "line", "p1": [0.0, 0.0], "p2": [40.0, 0.0]}]]}


def fillet(size=2.0):
    return {"type": "fillet", "size": size, "edges": [[0.0, 0.0, 5.0]]}


class _State:
    def __init__(self):
        self.ids = set()

    def load(self):
        return set(self.ids)

    def save(self, ids):
        self.ids = set(ids)


class HistoryTest(unittest.TestCase):
    """On the real plugin, its kernel's requests recorded, not run."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        plugins = Path(self.tmp.name) / "plugins"
        shutil.copytree(PLUGIN, plugins / "cad_kernel", ignore=shutil.ignore_patterns("__pycache__"))
        no_kernel = mock.patch.dict(os.environ, {"LYEMNA_CAD_PYTHON": str(Path(self.tmp.name) / "none")})
        no_kernel.start()
        self.addCleanup(no_kernel.stop)
        self.feed = DesignFeed()
        self.name = "part"
        # The Design page's part: takes what the plugin asks for.
        self.feed.model3dRequested.connect(self.publish)
        self.publish([extrude("Base"), extrude("Boss"), fillet()])
        state = _State()
        state.ids = {"cad_kernel"}
        self.manager = PluginManager(plugins_dir=plugins, state=state, design_feed=self.feed)
        self.addCleanup(self.manager.shutdown)
        self.manager.start()
        self.parent = QWidget()
        self.view = self.manager.create_design_view("cad_kernel", self.parent)
        self.panel = self.manager.create_design_panel("cad_kernel", self.parent)
        self.plugin = self.view._plugin
        self.history = self.plugin.history
        self.bar = self.view.history_bar
        self.requests = []
        self.plugin.session = types.SimpleNamespace(
            available=lambda: True, shutdown=lambda: None, busy=lambda: False,
            request_build=lambda design, **kw: self.requests.append((design, kw)))

    def publish(self, model3d, name=None):
        self.name = name or self.name
        design = d.to_dict(d.Design(name=self.name, base3d="empty"))
        self.feed.publish(dict(design, model3d=list(model3d)))

    def model(self):
        return self.feed.latest()["model3d"]

    def names(self):
        return [s.name for s in self.history.steps()]

    def built(self):
        self.plugin.build()
        return self.requests[-1][0]["model3d"]

    # -- the steps and the marker ------------------------------------------------------

    def test_steps_in_order_named_as_in_the_browser(self):
        self.assertEqual(self.names(), ["Sketch1", "Base", "Sketch2", "Boss", "Fillet1"])
        self.assertEqual((self.history.position(), self.history.rolled_back()), (5, False))

    def test_every_position_comes_back(self):
        for position in range(6):
            self.history.go(position)
            self.assertEqual(self.history.position(), position)
        self.history.go(99)
        self.assertFalse(self.history.rolled_back())

    def test_builds_up_to_the_marker_and_saves_nothing(self):
        saved = self.model()
        for position, features, sketch in ((0, 0, None), (1, 0, 0), (2, 1, None), (3, 1, 1), (4, 2, None),
                                           (5, 3, None)):
            self.history.go(position)
            self.assertEqual((len(self.built()), self.history.shown_sketch()), (features, sketch))
        self.assertEqual(self.model(), saved)

    def test_step_file_is_the_whole_part(self):
        self.history.go(2)
        self.plugin.build(step_path="/tmp/x.step")
        self.assertEqual(len(self.requests[-1][0]["model3d"]), 3)

    # -- features added, edited and deleted while rolled back -----------------------------

    def test_a_new_feature_goes_in_at_the_marker(self):
        self.history.go(2)                                  # after Base
        self.plugin.sketcher.finished = self._sketch()
        self.plugin.sketcher.extrude(5.0, "join", name="New")
        self.assertEqual([f.get("name") for f in self.model()], ["Base", "New", "Boss", None])
        self.assertEqual(self.history.count(), 2)           # built with it, Boss still not
        self.assertTrue(self.history.rolled_back())

    def _sketch(self):
        module = sys.modules[type(self.plugin.sketcher).__module__]
        return module.sk.Sketch(dict(PLANE), [{"kind": "rect", "p1": [1.0, 1.0], "p2": [9.0, 9.0]}])

    def test_undo_of_it_puts_the_marker_back(self):
        before = self.model()
        self.history.go(2)
        after = [before[0], extrude("New"), *before[1:]]
        self.publish(after)
        self.assertEqual(self.history.count(), 2)
        self.publish(before)                                # Undo
        self.assertEqual(self.history.count(), 1)
        self.publish(after)                                 # Redo
        self.assertEqual(self.history.count(), 2)

    def test_deleting_before_and_after_the_marker(self):
        base, boss, edge = self.model()
        self.history.go(4)
        self.publish([base, boss])                          # the one after it: now at the end
        self.assertFalse(self.history.rolled_back())
        self.publish([base, boss, edge])
        self.history.go(4)
        self.publish([boss, edge])                          # one before it
        self.assertEqual(self.history.count(), 1)

    def test_a_changed_value_keeps_it_another_part_does_not(self):
        base, boss, edge = self.model()
        self.history.go(2)
        self.publish([dict(base, distance=33.0), boss, edge])
        self.assertEqual(self.history.position(), 2)
        self.publish([base, boss, edge], name="other")
        self.assertFalse(self.history.rolled_back())

    def test_previews_stop_at_the_marker_with_the_one_being_set(self):
        self.history.go(2)
        saved = self.model()
        new = self.history.insert(saved, fillet(1.0))
        self.assertEqual(self.history.built_draft(saved, new), [saved[0], fillet(1.0)])
        edited = [dict(saved[0], distance=1.0), *saved[1:]]
        self.assertEqual(self.history.built_draft(saved, edited), edited[:1])
        later = [saved[0], dict(saved[1], distance=1.0), saved[2]]  # after the marker
        self.assertEqual(self.history.built_draft(saved, later), later[:2])

    def test_never_inside_what_the_node_graph_made(self):
        graph = {"type": "nodes", "graph": {"nodes": [], "wires": []}, "count": 2}
        self.publish([graph, extrude("A"), extrude("B"), fillet()])
        self.assertEqual(self.names(), ["Sketch1", "A", "Sketch2", "B", "Fillet1"])
        self.history.go(2)                                  # after A
        model = self.history.insert(self.model(), extrude("New"))
        self.assertEqual([f.get("name") for f in model], [None, "A", "B", "New", None])
        self.publish(model)
        self.assertEqual(self.history.count(), 4)           # the new one is shown

    def test_editing_a_later_feature_shows_it(self):
        self.history.go(1)
        self.plugin.edit_feature(1)
        self.assertEqual(self.plugin.extrude_tool.editing, 1)
        self.assertEqual(self.history.position(), 4)
        self.assertFalse(self.bar.strip.isEnabled())        # the marker waits for OK
        self.plugin.extrude_tool.cancel()
        self.assertTrue(self.bar.strip.isEnabled())

    def test_nodes_view_shows_the_whole_part(self):
        self.history.go(1)
        self.plugin.show_nodes(True)
        self.assertFalse(self.history.rolled_back())
        self.assertFalse(self.bar.isVisibleTo(self.view))
        self.plugin.show_nodes(False)
        self.assertTrue(self.bar.isVisibleTo(self.view))

    # -- play ---------------------------------------------------------------------------

    def test_play_from_the_start_waits_for_each_build(self):
        h, seen = self.history, []
        h.play()
        for _ in range(20):
            seen.append(h.position())
            if not h.playing:
                break
            if h._waiting:
                self.assertFalse(h._next.isActive())
                h._on_built(types.SimpleNamespace(tag="draft"))     # not its build
                self.assertTrue(h._waiting)
                h._on_built(types.SimpleNamespace(tag="preview"))
            self.assertTrue(h._next.isActive())
            h._next.stop()
            h._play_next()
        self.assertEqual(seen, [0, 1, 2, 3, 4, 5])
        self.assertFalse(h.rolled_back() or h.playing)

    def test_a_failed_build_stops_play_there(self):
        self.history.play()
        self.history._on_failed("no", "preview")
        self.assertFalse(self.history.playing)
        self.assertEqual(self.history.position(), 0)

    # -- the bar --------------------------------------------------------------------------

    def _x(self, x):
        return QPoint(int(x), 20)

    def test_buttons(self):
        buttons = self.bar.buttons
        self.assertFalse(buttons["forward"].isEnabled())
        buttons["back"].click()
        self.assertEqual((self.history.position(), self.bar.info.text()), (4, "Step 4 of 5"))
        buttons["start"].click()
        self.assertFalse(buttons["back"].isEnabled())
        buttons["forward"].click()
        self.assertEqual(self.history.position(), 1)
        buttons["end"].click()
        self.assertFalse(self.history.rolled_back())

    def test_drag_the_marker(self):
        strip = self.bar.strip
        QTest.mousePress(strip, Qt.LeftButton, Qt.NoModifier, self._x(strip.marker_x()))
        QTest.mouseMove(strip, self._x(strip.marker_x(2) + 5))
        QTest.mouseRelease(strip, Qt.LeftButton, Qt.NoModifier, self._x(strip.marker_x(2) + 5))
        self.assertEqual(self.history.position(), 2)

    def test_tap_selects_without_moving_the_marker(self):
        strip = self.bar.strip
        QTest.mouseClick(strip, Qt.LeftButton, Qt.NoModifier, strip.cell(1).center().toPoint())
        self.assertEqual((strip.current, self.history.position()), (1, 5))
        self.assertEqual(self.bar.info.text(), "Base")

    def test_double_tap_edits(self):
        strip = self.bar.strip
        QTest.mouseDClick(strip, Qt.LeftButton, Qt.NoModifier, strip.cell(1).center().toPoint())
        self.assertEqual(self.plugin.extrude_tool.editing, 0)

    def test_menu(self):
        self.assertEqual([t for t, _ in self.bar.menu_actions(0)], ["Move Marker Here", "Edit Sketch"])
        actions = dict(self.bar.menu_actions(3))
        self.assertEqual(list(actions), ["Move Marker Here", "Edit", "Suppress", "Delete"])
        actions["Suppress"]()
        self.assertTrue(self.model()[1]["hidden"])
        dict(self.bar.menu_actions(3))["Unsuppress"]()
        dict(self.bar.menu_actions(3))["Delete"]()
        self.assertEqual(len(self.model()), 2)
        dict(self.bar.menu_actions(1))["Move Marker Here"]()
        self.assertEqual(self.history.position(), 2)

    def test_empty_part(self):
        self.publish([])
        self.assertEqual(self.bar.info.text(), "No steps yet")
        self.assertFalse(any(b.isEnabled() for b in self.bar.buttons.values()))
        self.history.play()
        self.assertFalse(self.history.playing)
        self.bar.grab()

    def test_right_column_fits_its_narrowest_width(self):
        # Every tab counts, the hidden ones too: a long button in the
        # Claude tab kept the whole column at 550 px.
        from cnc_ui import interface_config
        from cnc_ui.main_window import CncMainWindow

        room = interface_config.DESIGN_PAGES_WIDTH_MIN - CncMainWindow._DESIGN_PANEL_MARGIN
        self.assertLessEqual(self.panel.minimumSizeHint().width(), room)

    def test_many_steps_scroll_instead_of_widening(self):
        before = self.bar.minimumSizeHint().width()
        self.publish([extrude(f"E{i}") for i in range(80)])
        self.assertEqual(self.bar.minimumSizeHint().width(), before)
        self.bar.grab()


if __name__ == "__main__":
    unittest.main()
