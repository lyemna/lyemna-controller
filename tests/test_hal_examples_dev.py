# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Developer mode › HAL section › Examples: the example list, what may be
loaded into the running HAL, the Settings switch and the dialog (run:
python -m unittest tests.test_hal_examples_dev)."""

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from cnc_ui import hal_examples, interface_config  # noqa: E402
from cnc_ui.radial_menu_config import APP, ORG  # noqa: E402

SIM = ROOT / "lyemna_sim.ini"
_KEY = "interface/developer_mode"


def _example(name):
    return next(e for e in hal_examples.list_examples() if e.name == name)


class ListTest(unittest.TestCase):
    def test_every_folder_listed_with_title(self):
        names = [e.name for e in hal_examples.list_examples()]
        folders = sorted(p.name for p in hal_examples.ROOT.iterdir() if (p / f"{p.name}.hal").is_file())
        self.assertEqual(names, folders)
        stack = _example("esp32_stack_light")
        self.assertIn("Stack light", stack.title)
        self.assertTrue(stack.summary)
        self.assertNotIn("**", stack.summary)
        self.assertIsNotNone(stack.wiring)
        self.assertIsNone(_example("live_demo").wiring)
        self.assertIsNotNone(_example("live_demo").graph)

    def test_read_readme(self):
        title, summary = hal_examples.read_readme(
            "# A **title**\n\n> a quote\n\nFirst `line`\nsecond [link](x.md).\n\nNext paragraph.\n")
        self.assertEqual(title, "A title")
        self.assertEqual(summary, "First line second link.")

    def test_odd_folders_left_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "good").mkdir()
            (root / "good" / "good.hal").write_text("# x\n")
            (root / "Bad Name").mkdir()
            (root / "Bad Name" / "Bad Name.hal").write_text("# x\n")
            (root / "nohal").mkdir()
            (root / "link").symlink_to(root / "good")
            self.assertEqual([e.name for e in hal_examples.list_examples(root)], ["good"])

    def test_only_example_files_load(self):
        self.assertTrue(hal_examples.is_example_file(_example("esp32_stack_light").hal))
        self.assertFalse(hal_examples.is_example_file(ROOT / "esp32_io.hal"))
        self.assertFalse(hal_examples.is_example_file(hal_examples.ROOT / "README.md"))
        self.assertFalse(hal_examples.is_example_file(hal_examples.ROOT / "nope" / "nope.hal"))
        with tempfile.TemporaryDirectory() as tmp:
            # A link inside examples/hal pointing out is resolved first.
            outside = Path(tmp) / "evil.hal"
            outside.write_text("loadusr rm -rf /\n")
            self.assertFalse(hal_examples.is_example_file(outside))


class LoadProblemTest(unittest.TestCase):
    def _sim_copy(self, tmp, extra=()):
        """The sim ini without the example lines, plus `extra` lines."""
        lines = [line for line in SIM.read_text(encoding="utf-8").splitlines() if "examples/hal/" not in line]
        at = lines.index("POSTGUI_HALFILE = esp32_io.hal") + 1
        lines[at:at] = list(extra)
        for name in ("pendant.hal", "esp32_io.hal", "lyemna_postgui.hal", "pendant_joints_sim.hal",
                     "lyemna_sim_restore.hal"):
            shutil.copy(ROOT / name, tmp)
        ini = Path(tmp) / "lyemna_sim.ini"
        ini.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return ini

    def test_reasons(self):
        stack = _example("esp32_stack_light")
        with tempfile.TemporaryDirectory() as tmp:
            ini = self._sim_copy(tmp)
            self.assertIsNone(hal_examples.load_problem(stack, ini, exists=lambda _m: False))
            self.assertIn("isn't running", hal_examples.load_problem(stack, ini, linuxcnc_running=False))
            self.assertIn("program", hal_examples.load_problem(stack, ini, program_idle=False))
            clash = hal_examples.load_problem(stack, ini, exists=lambda m: m == "siggen")
            self.assertIn("siggen", clash)
            self.assertIn("complete HAL file", hal_examples.load_problem(_example("work_lamp"), ini))
            self.assertIn("complete HAL file", hal_examples.load_problem(_example("estop_chain"), ini))
        with tempfile.TemporaryDirectory() as tmp:
            # Loaded at start (the ini names it): not again.
            ini = self._sim_copy(tmp, [f"POSTGUI_HALFILE = {stack.hal}"])
            self.assertTrue(hal_examples.loaded_at_start(stack, ini))
            self.assertIn("already loads it", hal_examples.load_problem(stack, ini))
        with tempfile.TemporaryDirectory() as tmp:
            ini = self._sim_copy(tmp)
            text = ini.read_text().replace("POSTGUI_HALFILE = esp32_io.hal\n", "")
            ini.write_text(text)
            self.assertIn("esp32_io.hal", hal_examples.load_problem(stack, ini))

    def test_modules(self):
        text = _example("esp32_stack_light").hal.read_text()
        self.assertEqual(hal_examples.loadrt_modules(text), ["not", "and2", "or2", "siggen"])


class DeveloperSwitchTest(unittest.TestCase):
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

    def test_off_by_default_and_saved(self):
        self.assertFalse(interface_config.load_developer_mode())
        interface_config.save_developer_mode(True)
        self.assertTrue(interface_config.load_developer_mode())
        QSettings(ORG, APP).setValue(_KEY, "true")
        self.assertFalse(interface_config.load_developer_mode())

    def test_page_switch_saves_and_signals(self):
        from cnc_ui.widgets.interface_settings_page import InterfaceSettingsPage  # noqa: PLC0415

        page = InterfaceSettingsPage()
        self.assertTrue(page._dev_buttons[False].isChecked())
        emitted = []
        page.developerModeChanged.connect(emitted.append)
        page._set_developer(True)
        page.save()
        self.assertEqual(emitted, [True])
        self.assertTrue(interface_config.load_developer_mode())
        page._reset_defaults()
        page.save()
        self.assertEqual(emitted, [True, False])


class NoStrayWindowTest(unittest.TestCase):
    """The Examples button and the HAL text panel, built before they have
    a parent, were shown at once: each opened as an empty window of its
    own ("main.py") at start and at every UI rebuild."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_page_opens_no_window(self):
        from PySide6.QtCore import QEvent, QObject, Qt  # noqa: PLC0415
        from PySide6.QtWidgets import QWidget  # noqa: PLC0415

        from cnc_ui.widgets.hal_nodes_page import HalNodesPage  # noqa: PLC0415

        keys = (_KEY, "interface/hal_text_panel")
        settings = QSettings(ORG, APP)
        saved = {k: settings.value(k) for k in keys}
        shown = []

        class Watch(QObject):
            def eventFilter(self, obj, event):
                if event.type() == QEvent.Show and isinstance(obj, QWidget) and obj.isWindow():
                    shown.append(type(obj).__name__)
                return False

        watch = Watch()
        try:
            for key in keys:
                settings.setValue(key, "on")
            self.app.installEventFilter(watch)
            page = HalNodesPage()
            self.assertEqual(shown, [])
            self.assertFalse(page._examples_btn.isHidden())     # on: shown once in place
            # Shown once main_window puts it beside the graph.
            holder = QWidget()
            holder.setAttribute(Qt.WA_DontShowOnScreen)
            page.text_view.setParent(holder)
            holder.show()
            self.assertTrue(page.text_view.isVisible())
            holder.hide()
        finally:
            self.app.removeEventFilter(watch)
            for key, value in saved.items():
                if value is None:
                    settings.remove(key)
                else:
                    settings.setValue(key, value)


class DialogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_buttons_follow_the_problem(self):
        from cnc_ui.widgets.hal_examples_dialog import HalExamplesDialog  # noqa: PLC0415

        examples = hal_examples.list_examples()
        dialog = HalExamplesDialog(None, examples,
                                   lambda e: None if e.name == "esp32_stack_light" else "Not here.",
                                   lambda e: False)
        names = [e.name for e in examples]
        dialog._list.setCurrentRow(names.index("esp32_stack_light"))
        self.assertTrue(dialog._load_btn.isEnabled())
        self.assertTrue(dialog._pick["wiring"].isEnabled())
        dialog._list.setCurrentRow(names.index("live_demo"))
        self.assertFalse(dialog._load_btn.isEnabled())
        self.assertFalse(dialog._pick["wiring"].isEnabled())     # no wiring: its nodes shown
        self.assertTrue(dialog._pick["graph"].isChecked())
        self.assertIsNotNone(dialog._picture.pixmap())
        dialog._finish("open")
        self.assertEqual((dialog.action, dialog.chosen.name), ("open", "live_demo"))


if __name__ == "__main__":
    unittest.main()
