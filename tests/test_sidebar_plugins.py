# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The custom sidebar (sidebar_config, SideBarWidget.set_sections,
Settings › Sidebar), plugins' sidebar pages, context.ui, and the example
Operator page plugin (run: python -m unittest discover tests)."""

import io
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QObject, QSettings, Signal  # noqa: E402
from PySide6.QtGui import QIcon  # noqa: E402
from PySide6.QtWidgets import QApplication, QPlainTextEdit, QPushButton  # noqa: E402

from cnc_ui import sidebar_config as sc  # noqa: E402
from cnc_ui.plugins import PluginManager, PluginPermissionError, UiApi  # noqa: E402

_APP = QApplication.instance() or QApplication([])
EXAMPLE = ROOT / "examples" / "plugins" / "operator_page"


class FakeBridge(QObject):
    coolantChanged = Signal(bool, bool)
    machineOnChanged = Signal(bool)
    estopChanged = Signal(bool)
    positionChanged = Signal(float, float, float)
    machinePositionChanged = Signal(float, float, float)
    coordinatesChanged = Signal(tuple, tuple, tuple, tuple)
    extraPositionChanged = Signal(str, float)
    axesChanged = Signal(tuple)

    def __init__(self):
        super().__init__()
        self.calls = []

    def set_mist(self, on):
        self.calls.append(("mist", on))

    def set_flood(self, on):
        self.calls.append(("flood", on))

    def mdi(self, line):
        self.calls.append(("mdi", line))

    def zero_axis(self, axis):
        self.calls.append(("zero", axis))


class MemoryState:
    def __init__(self):
        self.ids = set()

    def load(self):
        return set(self.ids)

    def save(self, ids):
        self.ids = set(ids)


class SidebarConfigTest(unittest.TestCase):
    def test_default_and_checks(self):
        layout = sc.default_layout()
        self.assertEqual([e["id"] for e in layout], list(sc.BUILTIN_IDS))
        self.assertEqual(sc.check_layout(layout), layout)
        for bad in ("x", [{"id": "Nope"}], [{"id": "Machine"}, {"id": "Machine"}],
                    [{"id": "Machine", "shown": "yes"}], [{"id": "plugin:A b"}],
                    [{"id": "Machine", "extra": 1}], [{"id": "Machine"}] * 101):
            with self.assertRaises(ValueError):
                sc.check_layout(bad)
        # Settings can't be hidden, even in a saved file.
        self.assertTrue(sc.check_layout([{"id": "Settings", "shown": False}])[0]["shown"])

    def test_merge_keeps_places_and_adds_new_sections(self):
        layout = [{"id": "Program", "shown": True}, {"id": "Machine", "shown": False},
                  {"id": "plugin:gone_one", "shown": True}, {"id": "Settings", "shown": True}]
        available = ["Machine", "Program", "Tools", "Settings", "plugin:operator_page"]
        merged = sc.merge(layout, available)
        self.assertEqual([e["id"] for e in merged],
                         ["Program", "Machine", "Tools", "plugin:gone_one", "plugin:operator_page", "Settings"])
        shown = sc.shown_sections(merged, available)
        self.assertEqual(shown, ["Program", "Tools", "plugin:operator_page", "Settings"])
        # Moving steps over sections not there now (the plugin that is off).
        moved = sc.move(merged, "plugin:operator_page", -1, set(available))
        self.assertEqual([e["id"] for e in moved][:5],
                         ["Program", "Machine", "plugin:operator_page", "plugin:gone_one", "Tools"])
        self.assertEqual(sc.move(merged, "Program", -1), merged)          # already first
        self.assertTrue(sc.set_shown(merged, "Settings", False)[-1]["shown"])

    def test_load_and_save(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        settings = QSettings(str(Path(tmp.name) / "s.ini"), QSettings.IniFormat)
        self.assertEqual(sc.load(settings), sc.default_layout())
        layout = sc.set_shown(sc.default_layout(), "Help", False)
        sc.save(layout, settings)
        self.assertEqual(sc.load(settings), layout)
        settings.setValue("interface/sidebar", "[{\"id\": \"Bad\"}]")       # edited by hand
        self.assertEqual(sc.load(settings), sc.default_layout())
        with self.assertRaises(ValueError):
            sc.save([{"id": "Bad"}], settings)


class SidebarWidgetTest(unittest.TestCase):
    def test_sections_change_while_running(self):
        from cnc_ui.widgets.sidebar import SideBarWidget

        bar = SideBarWidget(hal=False)
        self.assertNotIn("HAL", bar.section_names())
        self.assertEqual(bar.active_section(), "Machine")
        height = bar.minimumSizeHint().height()
        fired = []
        bar.sectionSelected.connect(fired.append)
        plugin_icon = QIcon(str(EXAMPLE / "icon.svg"))
        bar.set_sections([("Program", "Program", "nav_program.svg"), ("Machine", "Machine", "nav_machine.svg"),
                          ("plugin:operator_page", "Operator", plugin_icon),
                          ("Settings", "Settings", "nav_settings.svg")])
        self.assertEqual(bar.section_names(), ["Program", "Machine", "plugin:operator_page", "Settings"])
        self.assertEqual(bar.active_section(), "Machine")                 # still checked
        button = bar._buttons["plugin:operator_page"]
        self.assertEqual((button.text(), button.toolTip()), ("Operator", "Operator (F3)"))
        button.click()
        self.assertEqual(fired, ["plugin:operator_page"])
        bar.set_active_section("Help")                                    # no button: none checked
        self.assertIsNone(bar.active_section())
        # Many buttons share the room: the window doesn't grow taller.
        bar.set_sections([(f"plugin:p{i:03d}", f"P{i}", "") for i in range(16)])
        self.assertLessEqual(bar.minimumSizeHint().height(), height + 60)
        bar.deleteLater()


class SidebarSettingsPageTest(unittest.TestCase):
    def test_two_parts_tap_drop_and_reset(self):
        from cnc_ui.widgets.sidebar_settings_page import SidebarSettingsPage

        page = SidebarSettingsPage()
        changes = []
        page.layoutChanged.connect(changes.append)
        available = [(n, n, i) for n, i in sc.BUILTIN_SECTIONS if n != "HAL"]
        available.append(("plugin:operator_page", "Operator", QIcon()))
        layout = sc.merge(sc.default_layout(), [a[0] for a in available])
        page.set_sections(layout, available)
        self.assertEqual(page.sections()[-3:], ["plugin:operator_page", "Settings", "Help"])
        self.assertEqual(page.hidden_sections(), [])
        self.assertTrue(page.available_area.empty.isVisibleTo(page))
        page.tiles["Help"].click()                                         # tap: out of the sidebar
        self.assertFalse(next(e for e in changes[-1] if e["id"] == "Help")["shown"])
        self.assertEqual(page.hidden_sections(), ["Help"])
        self.assertIs(page.tiles["Help"].parent(), page.available_area)
        page.tiles["Settings"].click()                                     # locked: stays
        self.assertIn("Settings", page.sections())
        self.assertIn("always stays", page.status.text())
        page.tiles["Help"].click()                                         # tap: back, at the bottom
        self.assertEqual(page.sections()[-1], "Help")
        page.add("plugin:operator_page", 0)                                # a drop at the top
        self.assertEqual(page.sections()[:2], ["plugin:operator_page", "Machine"])
        page.remove("Calculator")
        page.add("Calculator", 2)                                          # a drop between two
        self.assertEqual(page.sections()[:3], ["plugin:operator_page", "Machine", "Calculator"])
        self.assertEqual(changes[-1], sc.check_layout(changes[-1]))       # always a valid layout
        page.reset()
        self.assertTrue(all(e["shown"] for e in changes[-1]))
        self.assertEqual(page.sections()[0], "Machine")
        page.deleteLater()

    def test_place(self):
        base = sc.default_layout()
        ids = [e["id"] for e in base]
        moved = sc.place(base, "Machine", 3, ids)                          # down, before ATC's place
        self.assertEqual(sc.shown_sections(moved, ids)[:4], ["Program", "Tools", "Machine", "ATC"])
        same = sc.place(base, "Program", 1, ids)
        self.assertEqual(same, base)
        hidden = sc.set_shown(base, "Tools", False)
        back = sc.place(hidden, "Tools", 99, ids)                          # past the end: last
        self.assertEqual(sc.shown_sections(back, ids)[-1], "Tools")
        # A section not drawn now (a plugin off) keeps its place.
        with_off = sc.merge(base, ids + ["plugin:off_one"])
        on_now = [i for i in ids if i != "HAL"]
        out = sc.place(with_off, "Help", 0, on_now)
        self.assertEqual([e["id"] for e in out].index("plugin:off_one"),
                         [e["id"] for e in with_off].index("plugin:off_one") + 1)
        self.assertEqual(out[0]["id"], "Help")


class UiApiTest(unittest.TestCase):
    def test_widgets_and_permissions(self):
        bridge = FakeBridge()
        ui = UiApi(bridge, ["status"])
        dro = ui.position_dro()
        bridge.positionChanged.emit(1.5, 2.0, 3.0)
        self.assertTrue(all(b.isHidden() for b in dro._zero_buttons.values()))   # no "mdi": no Zero
        self.assertIn("1.500", " ".join(v._label.text() for v in dro._rows["Workspace"].values()))
        with self.assertRaises(PluginPermissionError):
            UiApi(bridge, []).position_dro()
        editor = ui.gcode_editor(read_only=True)
        self.assertIsInstance(editor, QPlainTextEdit)
        self.assertTrue(editor.isReadOnly())
        toggled = []
        toggle = ui.button("Mist", toggled.append, "toggle")
        toggle.click()
        self.assertEqual((toggled, toggle.minimumHeight()), ([True], 40))
        clicked = []
        ui.button("Go", lambda: clicked.append(1), "play").click()
        self.assertEqual(clicked, [1])
        self.assertFalse(ui.icon("nav_machine.svg").isNull())
        self.assertIn("nav_machine.svg", ui.icon_names())
        self.assertEqual(ui.action_button("Safe Z", "home.svg").width(), 72)
        self.assertEqual(ui.label("Position", "section").text(), "POSITION")
        colors = ui.colors()
        self.assertTrue(colors["accent"].startswith("#"))
        self.assertIn("QPushButton", ui.style("play"))
        for call in (lambda: ui.button("x", kind="huge"), lambda: ui.icon("../../etc/passwd.svg"),
                     lambda: ui.label("x", "giant"), lambda: ui.style("nope"),
                     lambda: ui.button("x" * 300), lambda: ui.action_button("x", "home.svg", size=(5, 5)),
                     lambda: ui.button("x", on_click=3)):
            with self.assertRaises(ValueError):
                call()
        with mock.patch("cnc_ui.widgets.message_dialog.ask_confirm", return_value=True) as ask:
            self.assertTrue(ui.confirm(None, "Title", "Move?"))
        self.assertEqual(ask.call_args.args[1:3], ("Title", "Move?"))

    def test_dro_zero_with_mdi(self):
        bridge = FakeBridge()
        dro = UiApi(bridge, ["status", "mdi"]).position_dro()
        dro._zero_buttons["X"].click()
        self.assertEqual(bridge.calls, [("zero", "X")])


def _example_zip():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for p in EXAMPLE.iterdir():
            if p.is_file():
                archive.writestr("operator_page/" + p.name, p.read_bytes())
    return buffer.getvalue()


class OperatorPagePluginTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.bridge = FakeBridge()
        self.manager = PluginManager(self.bridge, Path(self._tmp.name) / "plugins", MemoryState())
        self.problems = []
        self.manager.problem.connect(self.problems.append)
        self.manager.install_bytes(_example_zip())
        self.assertTrue(self.manager.set_enabled("operator_page", True))

    def tearDown(self):
        self.manager.shutdown()
        self._tmp.cleanup()

    def _button(self, page, text):
        return next(b for b in page.findChildren(QPushButton) if b.text() == text)

    def test_page_from_the_apps_widgets(self):
        self.assertIsNone(self.manager.create_page("operator_page", None))     # no Plugins tab
        page = self.manager.create_sidebar_page("operator_page", None)
        self.assertEqual(self.manager.manifest("operator_page").name, "Operator")
        self.assertEqual(self.manager.manifest("operator_page").page_layout, "full")
        self.assertIn("G0 Z5", page.editor.toPlainText())
        run = self._button(page, "Run Line")
        self.assertFalse(run.isEnabled())                                     # machine off
        self.bridge.machineOnChanged.emit(True)
        self.assertTrue(run.isEnabled())
        # Coolant toggles follow the machine.
        self._button(page, "Mist").click()
        self.assertEqual(self.bridge.calls, [("mist", True)])
        self.bridge.coolantChanged.emit(False, True)
        self.assertTrue(self._button(page, "Flood").isChecked())
        self.assertEqual(self.bridge.calls, [("mist", True)])                 # the update sent nothing
        # Run Line: the line at the cursor, after a confirmation; then the next.
        cursor = page.editor.textCursor()
        cursor.movePosition(cursor.MoveOperation.Start)
        page.editor.setTextCursor(cursor)
        with mock.patch("cnc_ui.widgets.message_dialog.ask_confirm", return_value=True):
            run.click()                                                       # G21 G90
            run.click()                                                       # a comment: skipped
            run.click()                                                       # G0 X0 Y0
        self.assertEqual(self.bridge.calls[1:], [("mdi", "G21 G90"), ("mdi", "G0 X0 Y0")])
        with mock.patch("cnc_ui.widgets.message_dialog.ask_confirm", return_value=False):
            run.click()                                                       # refused: nothing sent
            page.safe_z.click()
        self.assertEqual(len(self.bridge.calls), 3)
        with mock.patch("cnc_ui.widgets.message_dialog.ask_confirm", return_value=True):
            page.safe_z.click()
        self.assertEqual(self.bridge.calls[-1], ("mdi", "G53 G0 Z0"))
        # The script is kept on the plugin: a page made again has it.
        page.editor.setPlainText("G0 Z9")
        page.deleteLater()
        again = self.manager.create_sidebar_page("operator_page", None)
        self.assertEqual(again.editor.toPlainText(), "G0 Z9")
        self.manager.set_enabled("operator_page", False)
        self.bridge.coolantChanged.emit(True, True)                           # no longer reaches it
        self.assertEqual(self.problems, [])
        again.deleteLater()

    def test_mdi_line_and_safe_z_checks(self):
        import importlib
        module = importlib.import_module("lyemna_plugins.operator_page")
        self.assertIsNone(module.mdi_line("  (comment)"))
        self.assertIsNone(module.mdi_line(""))
        self.assertEqual(module.mdi_line(" G0 X1 "), "G0 X1")
        with self.assertRaises(ValueError):
            module.mdi_line("G0 X1 " * 60)
        problems = []
        context = mock.Mock(settings={"safe_z": "G0 X0 Z0"}, report_problem=problems.append)
        plugin = module.OperatorPlugin(context)
        self.assertEqual(plugin.safe_z_line, "G53 G0 Z0")                     # refused, safe default
        self.assertEqual(len(problems), 1)


class StackSidePagesTest(unittest.TestCase):
    def test_add_and_remove_a_section_page(self):
        from PySide6.QtWidgets import QLabel

        from cnc_ui.widgets.stackside import StackSideWidget as StackSide

        stack = StackSide()
        page = QLabel("plugin page")
        stack.add_section_page("plugin:demo_page", page)
        with self.assertRaises(ValueError):
            stack.add_section_page("plugin:demo_page", QLabel())
        stack.set_current_section("plugin:demo_page")
        self.assertEqual(stack.current_section(), "plugin:demo_page")
        self.assertIs(stack.remove_section_page("plugin:demo_page"), page)
        self.assertEqual(stack.current_section(), "Machine")                 # back to Machine
        self.assertFalse(stack.has_section("plugin:demo_page"))
        self.assertIsNone(stack.remove_section_page("Program"))               # built-in: stays
        stack.deleteLater()


if __name__ == "__main__":
    unittest.main()


class FullPageTest(unittest.TestCase):
    """"page_layout": "full": checked in plugin.json, and the main window
    hides the 3D view's column for it, except while a program runs."""

    def test_manifest_key(self):
        from cnc_ui.plugins.manifest import ManifestError, parse_manifest

        base = '{"id": "abc", "name": "A", "version": "1.0.0", "api_version": 1%s}'
        self.assertEqual(parse_manifest(base % "").page_layout, "normal")
        self.assertEqual(parse_manifest(base % ', "page_layout": "full"').page_layout, "full")
        for bad in ('"wide"', "true", "1"):
            with self.assertRaises(ManifestError):
                parse_manifest(base % f', "page_layout": {bad}')

    def test_main_window_hides_the_left_column(self):
        from types import SimpleNamespace

        from PySide6.QtWidgets import QWidget

        from cnc_ui.main_window import CncMainWindow as MainWindow

        layouts = {"full_one": "full", "normal_one": "normal"}
        win = SimpleNamespace(
            _last_section="plugin:full_one", _program_running=False, _viewport_fullscreen=False,
            _kiosk=False, _keyboard_mode="off", _full_page=False,
            left_container=QWidget(), right_container=QWidget(), widths=[],
            plugins=SimpleNamespace(manifest=lambda i: SimpleNamespace(page_layout=layouts[i])),
        )
        win._full_page_open = lambda: MainWindow._full_page_open(win)
        win._apply_pages_width = lambda: win.widths.append(1)
        MainWindow._apply_full_page(win)
        self.assertTrue(win.left_container.isHidden())
        win._program_running = True                                        # Pause / Stop back
        MainWindow._apply_full_page(win)
        self.assertFalse(win.left_container.isHidden())
        self.assertEqual(win.widths, [1])
        win._program_running = False
        for section in ("plugin:normal_one", "Machine"):
            win._last_section = section
            MainWindow._apply_full_page(win)
            self.assertFalse(win.left_container.isHidden())


class SettingsResetTest(unittest.TestCase):
    """Reset to Default under Settings' list: the page picked, after a
    question; none for pages with nothing to reset."""

    def test_resets_the_page_picked(self):
        from cnc_ui import keyboard_themes, theme
        from cnc_ui.widgets import settings_dialog

        dialog = settings_dialog.SettingsDialog()
        rows = dialog._category_index
        dialog._nav_list.setCurrentRow(rows["MPG"])
        self.assertFalse(dialog.reset_button.isEnabled())                   # a placeholder
        dialog._nav_list.setCurrentRow(rows["Theme"])
        self.assertTrue(dialog.reset_button.isEnabled())
        page = dialog.theme_page
        other = next(n for n in page._ui_cards if n != theme.DEFAULT_UI_THEME)
        page._ui_cards[other].setChecked(True)
        with mock.patch.object(settings_dialog, "ask_confirm", return_value=False):
            dialog.reset_button.click()                                     # Cancel: kept
        self.assertEqual(page.selected_ui_theme(), other)
        with mock.patch.object(settings_dialog, "ask_confirm", return_value=True) as ask:
            dialog.reset_button.click()
        self.assertIn("Save", ask.call_args.args[2])                        # applied with Save
        self.assertEqual(page.selected_ui_theme(), theme.DEFAULT_UI_THEME)
        self.assertEqual(page.selected(), keyboard_themes.DEFAULT_THEME)
        dialog._nav_list.setCurrentRow(rows["Sidebar"])
        with mock.patch.object(dialog.sidebar_page, "reset") as reset, \
                mock.patch.object(settings_dialog, "ask_confirm", return_value=True) as ask:
            dialog._resets["Sidebar"] = (reset, True)
            dialog.reset_button.click()
        reset.assert_called_once()
        self.assertIn("at once", ask.call_args.args[2])
        dialog.deleteLater()
