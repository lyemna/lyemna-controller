# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The HAL examples (examples/hal/<name>/): each folder complete, its
diagrams up to date, and the ESP32 stack light read as the HAL section
reads it (run: python -m unittest tests.test_hal_examples)."""

import importlib.util
import sys
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

EXAMPLES = ROOT / "examples" / "hal"
_spec = importlib.util.spec_from_file_location("make_hal_example_diagrams",
                                               ROOT / "tools" / "make_hal_example_diagrams.py")
diagrams = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(diagrams)


def sim_without_examples(tmp):
    """A copy of the sim config in `tmp` with no example in it, so a test
    doesn't follow which examples lyemna_sim.ini loads today."""
    import shutil
    for name in ("lyemna_sim_restore.hal", "pendant.hal", "pendant_joints_sim.hal",
                 "lyemna_postgui.hal", "esp32_io.hal"):
        shutil.copy(ROOT / name, tmp)
    lines = [line for line in (ROOT / "lyemna_sim.ini").read_text(encoding="utf-8").splitlines()
             if "examples/hal/" not in line]
    ini = Path(tmp) / "lyemna_sim.ini"
    ini.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return ini


def example_names():
    return sorted(p.name for p in EXAMPLES.iterdir() if p.is_dir())


class ExampleFoldersTest(unittest.TestCase):
    def test_each_folder_complete(self):
        """<name>/<name>.hal, a README.md and a graph.svg; a wiring.svg
        exactly for the examples with a WIRING entry. No .hal left loose
        in examples/hal (the folders are what the docs point to)."""
        self.assertEqual(sorted(EXAMPLES.glob("*.hal")), [])
        names = example_names()
        self.assertIn("esp32_stack_light", names)
        for name in names:
            folder = EXAMPLES / name
            with self.subTest(name=name):
                self.assertTrue((folder / f"{name}.hal").is_file())
                self.assertTrue((folder / "README.md").is_file())
                self.assertTrue((folder / "graph.svg").is_file())
                self.assertEqual((folder / "wiring.svg").is_file(), name in diagrams.WIRING)
        self.assertLessEqual(set(diagrams.WIRING), set(names))

    def test_index_lists_every_example(self):
        index = (EXAMPLES / "README.md").read_text(encoding="utf-8")
        for name in example_names():
            self.assertIn(f"]({name}/)", index)

    def test_diagrams_up_to_date(self):
        """graph.svg / wiring.svg are what the tool makes today: rerun
        tools/make_hal_example_diagrams.py after changing an example."""
        for name in example_names():
            folder = EXAMPLES / name
            with self.subTest(name=name):
                g, index = diagrams.read_example(folder / f"{name}.hal")
                made = diagrams.graph_svg(g, diagrams.pick(g, index), f"{name}.hal")
                self.assertEqual((folder / "graph.svg").read_text(encoding="utf-8"), made)
                if name in diagrams.WIRING:
                    self.assertEqual((folder / "wiring.svg").read_text(encoding="utf-8"),
                                     diagrams.wiring_svg(diagrams.WIRING[name]))


class StackLightTest(unittest.TestCase):
    """The stack light joins the board's, pendant.hal's and the UI's
    signals, writes the three lamps, and puts its buttons beside the
    pendant's commands, with no problem in the sim's HAL."""

    HAL = EXAMPLES / "esp32_stack_light" / "esp32_stack_light.hal"

    def setUp(self):
        self.g, index = diagrams.read_example(self.HAL)
        self.own = {n for n, x in self.g.nodes.items() if x.file == index}
        self.text = self.HAL.read_text(encoding="utf-8")

    def test_no_problems(self):
        self.assertEqual([p.text for p in self.g.problems if "sl-" in p.text or "esp1" in p.text
                          or "pendant" in p.text or "halui" in p.text], [])

    def test_lamps(self):
        g = self.g
        for sig, writer in (("esp1-out-03", "sl-red.out"), ("esp1-out-04", "sl-yellow.out"),
                            ("esp1-out-05", "sl-green.out")):
            self.assertEqual(g.signals[sig].writers(g), [writer])
            self.assertIn(sig.replace("-out-", ".out-"), g.signals[sig].pins)
        for sig, pin in (("pendant-estop", "halui.estop.is-activated"), ("pendant-on", "halui.machine.is-on"),
                         ("pendant-running", "halui.program.is-running"),
                         ("pendant-paused", "halui.program.is-paused"), ("sl-error", "lyemna-ui.error")):
            self.assertEqual(g.signals[sig].writers(g), [pin])

    def test_buttons_beside_the_pendant(self):
        """Each halui command has one writer, an OR fed by the pendant's
        signal and the board's button; the pendant signal no longer
        reaches halui itself."""
        g = self.g
        for cmd, gate, pendant, button in (
                ("halui.estop.activate", "sl-cmd-estop", "pendant-estop-activate", "esp1-in-03"),
                ("halui.estop.reset", "sl-cmd-reset", "pendant-estop-reset", "esp1-in-04"),
                ("halui.machine.on", "sl-cmd-on", "pendant-power-on", None),
                ("halui.program.run", "sl-cmd-run", "pendant-run", None),
                ("halui.program.resume", "sl-cmd-resume", "pendant-resume", None)):
            with self.subTest(cmd=cmd):
                sig = g.signals[g.pins[cmd].signal]
                self.assertEqual(sig.writers(g), [f"{gate}.out"])
                self.assertIn(f"{gate}.in0", g.signals[pendant].pins)
                self.assertNotIn(cmd, g.signals[pendant].pins)
                if button:
                    self.assertIn(f"{gate}.in1", g.signals[button].pins)
        self.assertEqual(sorted(p for p in g.signals["esp1-in-05"].pins if p.startswith("sl-")),
                         ["sl-resume-press.in0", "sl-run-press.in0"])

    def test_names_never_clash(self):
        """Every component loaded with names=sl-..., none by count."""
        loads = [line for line in self.text.splitlines() if line.startswith("loadrt")]
        self.assertTrue(loads)
        for line in loads:
            self.assertIn("names=sl-", line)
        self.assertTrue(all(n.startswith("sl-") for n in self.own))

    def test_no_board_pin_netted(self):
        """It joins esp1-* signals, never nets an esp1.* pin itself (HAL
        refuses a pin on a second signal); halui pins only after their
        unlinkp."""
        unlinked = set()
        for line in self.text.splitlines():
            words = line.split()
            if words[:1] == ["unlinkp"]:
                unlinked.add(words[1])
            if words[:1] == ["net"]:
                self.assertFalse(any(w.startswith("esp1.") for w in words), line)
                for w in words:
                    if w.startswith("halui.") and not w.startswith(("halui.estop.is-", "halui.machine.is-")):
                        self.assertIn(w, unlinked, line)


class OpenedOnItsOwnTest(unittest.TestCase):
    """The HAL section opens an example on its own, the machine's signals
    as context (machine_context): the ESP32 examples must show no problem
    there. A pin the file unlinkp's before netting it again is not
    "already in signal", and a machine signal the machine's files write
    (esp1-in-03, pendant-run) is not "Nothing writes"."""

    def test_esp32_examples_clean(self):
        import tempfile
        from cnc_ui import hal_graph
        with tempfile.TemporaryDirectory() as tmp:
            ini = sim_without_examples(tmp)
            ctx = hal_graph.machine_context(ini)
            for name in ("esp32_stack_light", "esp32_push_button"):
                with self.subTest(name=name):
                    doc = hal_graph.HalDocument.open_file(EXAMPLES / name / f"{name}.hal",
                                                          hal_graph.read_ini(ini), context=ctx)
                    self.assertEqual([p.text for p in doc.graph().problems], [])

    def test_second_net_still_refused(self):
        """Without the unlinkp, the second net stays an error."""
        import tempfile
        from cnc_ui import hal_graph
        with tempfile.TemporaryDirectory() as tmp:
            ini = sim_without_examples(tmp)
            ctx = hal_graph.machine_context(ini)
            path = Path(tmp) / "mine.hal"
            path.write_text("loadrt or2 names=t-or\naddf t-or servo-thread\n"
                            "net t-run t-or.out => halui.program.run\n", encoding="utf-8")
            doc = hal_graph.HalDocument.open_file(path, hal_graph.read_ini(ini), context=ctx)
            texts = [p.text for p in doc.graph().problems]
        self.assertTrue(any("halui.program.run is already in signal pendant-run" in t for t in texts), texts)


class ErrorPinTest(unittest.TestCase):
    """lyemna-ui.error: on with an error from LinuxCNC, off on the next
    machine on or run (the bridge's edges), so the red light blinks until
    the operator acts."""

    def test_edges(self):
        from types import SimpleNamespace
        from cnc_ui import linuxcnc_bridge
        lc = linuxcnc_bridge.linuxcnc
        if lc is None:
            self.skipTest("no linuxcnc module")
        bridge = SimpleNamespace(_error_on=False, _was_on=False, _was_busy=False)
        sets = []
        bridge._set_error_pin = lambda on: (sets.append(on), setattr(bridge, "_error_on", on))
        clear = linuxcnc_bridge.LinuxCNCBridge._clear_error_pin

        def tick(state, interp):
            bridge._stat = SimpleNamespace(task_state=state, interp_state=interp)
            clear(bridge)

        tick(lc.STATE_ESTOP, lc.INTERP_IDLE)
        bridge._set_error_pin(True)                  # an error while in E-stop
        tick(lc.STATE_ESTOP_RESET, lc.INTERP_IDLE)
        self.assertTrue(bridge._error_on)            # released: still on
        tick(lc.STATE_ON, lc.INTERP_IDLE)
        self.assertFalse(bridge._error_on)           # machine on: off
        bridge._set_error_pin(True)                  # an error while on
        tick(lc.STATE_ON, lc.INTERP_IDLE)
        self.assertTrue(bridge._error_on)            # stays on while idle
        tick(lc.STATE_ON, lc.INTERP_READING)
        self.assertFalse(bridge._error_on)           # a run started: off

    def test_set_error_without_hal(self):
        from cnc_ui import ui_hal
        with unittest.mock.patch.object(ui_hal, "component", return_value=None):
            ui_hal.set_error(True)                   # nothing to set, no error


if __name__ == "__main__":
    unittest.main()
