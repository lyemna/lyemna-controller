# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Tests for the HAL node page: hal_graph (parsing, checks, edits, saving),
hal_catalog, the bridge's halcmd parser, and the page and canvas built
offscreen (run: QT_QPA_PLATFORM=offscreen python -m unittest tests.test_hal_graph)."""

import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
_needs_machine = unittest.skipUnless((ROOT / "lyemna_machine.ini").is_file(), "needs the real machine's files, not in the public copy")
PUSH_BUTTON = "examples/hal/esp32_push_button/esp32_push_button.hal"


def sim_with_push_button(tmp):
    """A copy of the sim config in `tmp` that loads the ESP32 push button
    example, whether or not lyemna_sim.ini has that line on today (it is
    there to switch while trying examples): the tests need it loaded."""
    for name in ("lyemna_sim_restore.hal", "lyemna_sim_homing.tcl", "pendant.hal",
                 "pendant_joints_sim.hal", "lyemna_postgui.hal", "esp32_io.hal"):
        shutil.copy(ROOT / name, tmp)
    (Path(tmp) / PUSH_BUTTON).parent.mkdir(parents=True)
    shutil.copy(ROOT / PUSH_BUTTON, Path(tmp) / PUSH_BUTTON)
    lines = [line for line in (ROOT / "lyemna_sim.ini").read_text(encoding="utf-8").splitlines()
             if PUSH_BUTTON not in line]
    at = lines.index("POSTGUI_HALFILE = esp32_io.hal") + 1
    lines.insert(at, f"POSTGUI_HALFILE = {PUSH_BUTTON}")
    ini = Path(tmp) / "lyemna_sim.ini"
    ini.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return ini
sys.path.insert(0, str(ROOT))

from cnc_ui import hal_catalog, hal_graph  # noqa: E402
from cnc_ui.hal_graph import HalDocument, HalEditError, HalFile, build_graph  # noqa: E402

_HAL = """\
# test machine
loadrt and2 count=2
loadrt not names=inv-a
addf and2.0 servo-thread
addf and2.1 servo-thread
addf inv-a servo-thread
net estop   iocontrol.0.user-enable-out => and2.0.in0
net estop   inv-a.in
net armed   and2.0.out => iocontrol.0.emc-enable-in
net fb      <= joint.0.motor-pos-fb
net fb      => cia402.0.pos-fb
setp and2.1.in1 1
"""


def _doc(text=_HAL, extra=()):
    files = [HalFile("/tmp/a.hal", "a.hal", "halfile", text.splitlines())]
    files += [HalFile(f"/tmp/{n}", n, "postgui", t.splitlines()) for n, t in extra]
    return HalDocument(files)


class ParseTest(unittest.TestCase):
    def test_nodes_pins_and_signals(self):
        g = _doc().graph()
        self.assertIn("and2.0", g.nodes)
        self.assertIn("inv-a", g.nodes)
        self.assertEqual(g.nodes["and2.0"].thread, "servo-thread")
        # Every catalog pin, connected or not.
        self.assertEqual(list(g.nodes["and2.1"].pins), ["in0", "in1", "out"])
        self.assertEqual(g.pins["and2.1.in1"].value, "1")
        self.assertEqual(g.nodes["iocontrol.0"].pins["user-enable-out"].dir, "out")
        self.assertEqual(sorted(g.signals["estop"].pins),
                         ["and2.0.in0", "inv-a.in", "iocontrol.0.user-enable-out"])
        self.assertEqual(g.signals["estop"].type, "bit")
        wires = {(s, a, b) for s, a, b in g.wires() if s == "estop"}
        self.assertEqual(wires, {("estop", "iocontrol.0.user-enable-out", "and2.0.in0"),
                                 ("estop", "iocontrol.0.user-enable-out", "inv-a.in")})
        self.assertEqual(g.problems, [])

    def test_arrows_are_hints_only(self):
        # halcmd ignores arrows: joint.0.motor-pos-fb is an input whatever
        # the arrow says, so cia402.0.pos-fb (unknown) writes the signal.
        g = _doc().graph()
        self.assertEqual(g.pins["joint.0.motor-pos-fb"].dir, "in")
        self.assertEqual(g.pins["cia402.0.pos-fb"].dir, "out")
        self.assertFalse(g.pins["cia402.0.pos-fb"].sure)
        self.assertEqual(g.pins["cia402.0.pos-fb"].type, "float")

    def test_node_names(self):
        inst = {"estop-and"}
        self.assertEqual(hal_graph.node_of("estop-and.in0", inst), "estop-and")
        self.assertEqual(hal_graph.node_of("joint.3.home-sw-in", inst), "joint.3")
        self.assertEqual(hal_graph.node_of("lcec.0.5.din-1", inst), "lcec.0.5")
        self.assertEqual(hal_graph.node_of("halui.machine.on", inst), "halui.machine")
        self.assertEqual(hal_graph.node_of("halui.spindle.0.override.value", inst), "halui.spindle.0")
        self.assertEqual(hal_graph.node_of("halui.abort", inst), "halui")
        self.assertEqual(hal_graph.node_of("axis.x.jog-counts", inst), "axis.x")
        self.assertEqual(hal_graph.node_of("pendant.connected", inst), "pendant")

    def test_continuation_comments_and_ini(self):
        text = "loadrt [KINS]KINEMATICS\nnet a pendant.x \\\n  pendant2.y # trailing\n"
        ini = {"KINS": [("KINEMATICS", "trivkins coordinates=XYZ")]}
        doc = HalDocument([HalFile("/tmp/a.hal", "a.hal", "halfile", text.splitlines())], ini)
        g = doc.graph()
        self.assertIn("trivkins", g.loadrt)
        self.assertEqual(sorted(g.signals["a"].pins), ["pendant.x", "pendant2.y"])

    def test_problems(self):
        text = _HAL + ("net two  and2.1.out => inv-a.in\n"         # inv-a.in on two signals
                       "net w2   and2.0.out\n"                      # and2.0.out on two signals
                       "net bad  joint.0.motor-pos-cmd motion.digital-in-00\n"
                       "net lonely and2.1.in0\n"
                       "setp and2.0.in0 1\n"
                       "loadrt or2 count=1\n")
        g = _doc(text).graph()
        texts = [p.text for p in g.problems]
        self.assertTrue(any("inv-a.in is on two signals" in t for t in texts))
        self.assertTrue(any("joins different types" in t for t in texts))
        self.assertTrue(any("Nothing writes signal lonely" in t for t in texts))
        self.assertTrue(any("setp on and2.0.in0" in t for t in texts))
        self.assertTrue(any("or2.0 never runs" in t for t in texts))
        two = _doc("net s and2.0.out and2.1.out\nloadrt and2 count=2\n").graph()
        self.assertTrue(any("2 writers" in p.text for p in two.problems))

    def test_live_replaces_guesses(self):
        live = {"pins": {"cia402.0.pos-fb": ("float", "out", "1.5", "fb"),
                         "cia402.0.extra": ("bit", "in", "FALSE", "hidden")},
                "signals": {"fb": "1.5", "hidden": "FALSE"}}
        # The machine's files, one of them a Tcl file the page can't read.
        doc = HalDocument([HalFile("", "sim.tcl", "halfile", note="Tcl file, not read"),
                           HalFile("/tmp/a.hal", "a.hal", "halfile", _HAL.splitlines())])
        doc.set_live(live)
        g = doc.graph()
        self.assertTrue(g.pins["cia402.0.pos-fb"].sure)
        self.assertEqual(g.signals["fb"].value, "1.5")
        # A live pin on a signal the files don't have (a Tcl file).
        self.assertTrue(g.signals["hidden"].live_only)

    def test_the_machine_configs_parse(self):
        for ini in ("lyemna_machine.ini", "lyemna_sim.ini"):
            if not (ROOT / ini).is_file():
                continue        # the real machine's: not in the public copy
            doc = HalDocument.open_machine(ROOT / ini)
            g = doc.graph()
            self.assertGreater(len(g.nodes), 10, ini)
            self.assertTrue(any(not f.readable for f in doc.files) or ini == "lyemna_machine.ini")


_TWOPASS = {"HAL": [("TWOPASS", "on")]}
_MAIN = "loadrt and2 count=1\naddf and2.0 servo-thread\nnet a and2.0.out\n"
# An add-on that nets before its loadrt and loads and2 again (fine with TWOPASS).
_ADDON = "net b and2.1.out\nloadrt and2 count=1\naddf and2.1 servo-thread\n"


def _two_files(ini=None, main=_MAIN, addon=_ADDON):
    return HalDocument([HalFile("/tmp/main.hal", "main.hal", "halfile", main.splitlines()),
                        HalFile("/tmp/addon.hal", "addon.hal", "halfile", addon.splitlines())], ini)


class TwopassTest(unittest.TestCase):
    def test_ini_value(self):
        self.assertTrue(hal_graph.twopass_on(_TWOPASS))
        self.assertTrue(hal_graph.twopass_on({"HAL": [("TWOPASS", "verbose")]}))
        self.assertFalse(hal_graph.twopass_on({"HAL": [("TWOPASS", " ")]}))
        self.assertFalse(hal_graph.twopass_on({}))

    def test_without_twopass_order_and_second_load_are_errors(self):
        g = _two_files().graph()
        texts = [p.text for p in g.problems if p.level == "error"]
        self.assertTrue(any("and2 is loaded twice (main.hal:1 and addon.hal:2)" in t for t in texts), texts)
        early = _doc("net b and2.0.out\nloadrt and2 count=1\naddf and2.0 servo-thread\n").graph()
        self.assertTrue(any("and2.0.out is used at a.hal:1, before a.hal:2 loads and2.0" in p.text
                            for p in early.problems), [p.text for p in early.problems])
        early.problems.clear()
        ok = HalDocument([HalFile("/tmp/a.hal", "a.hal", "halfile",
                                  "net b and2.0.out\nloadrt and2 count=1\naddf and2.0 servo-thread\n".splitlines())],
                         _TWOPASS).graph()
        self.assertFalse(any("is used at" in p.text for p in ok.problems))
        # One file, in order: nothing to say.
        self.assertEqual(_doc().graph().problems, [])

    def test_twopass_merges_count_lines(self):
        g = _two_files(_TWOPASS).graph()
        self.assertTrue(g.twopass)
        self.assertEqual([p.text for p in g.problems if p.level == "error"], [])
        self.assertEqual(sorted(i for i, c in g.instances.items() if c == "and2"), ["and2.0", "and2.1"])
        self.assertEqual(g.load_of["and2.1"].file, 1)
        self.assertEqual(g.loadrt["and2"].file, 1)               # edits go to the last line

    def test_twopass_names_join_and_mixing_is_refused(self):
        g = _two_files(_TWOPASS, "loadrt and2 names=a1\n", "loadrt and2 names=b1\n").graph()
        self.assertEqual({"a1", "b1"}, {i for i, c in g.instances.items() if c == "and2"})
        mixed = _two_files(_TWOPASS, "loadrt and2 count=1\n", "loadrt and2 names=b1\n").graph()
        self.assertTrue(any("can't mix count= and names=" in p.text for p in mixed.problems))
        bare = _two_files(_TWOPASS, "loadrt and2\n", "loadrt and2\n").graph()
        self.assertEqual([i for i, c in bare.instances.items() if c == "and2"], ["and2.0"])

    def test_twopass_add_and_remove_edit_the_right_line(self):
        doc = _two_files(_TWOPASS)
        self.assertEqual(doc.add_component("and2"), "and2.2")    # after both files' instances
        self.assertIn("loadrt and2 count=2", doc.files[1].lines)
        self.assertIn("loadrt and2 count=1", doc.files[0].lines)  # main.hal's numbers unchanged
        with self.assertRaises(HalEditError):
            doc.remove_node("and2.0")
        doc.remove_node("and2.2")
        self.assertIn("loadrt and2 count=1", doc.files[1].lines)
        doc.remove_node("and2.1")
        self.assertTrue(any(line.startswith("# loadrt and2") for line in doc.files[1].lines))
        self.assertEqual([i for i, c in doc.graph().instances.items() if c == "and2"], ["and2.0"])


_LINK_INI = """\
[EMC]
MACHINE = test
[HAL]
HALFILE = main.hal
HALFILE = more.hal
POSTGUI_HALFILE = post.hal
[TRAJ]
COORDINATES = XYZ
"""
_LINK_MAIN = """\
loadrt and2 count=2
addf and2.0 servo-thread
addf and2.1 servo-thread
net a and2.0.out => and2.1.in0
"""
_LAMP = """\
# A reusable lamp: two gates.
loadrt and2 count=1
loadrt or2 count=1
addf and2.0 servo-thread
addf or2.0 servo-thread
net lamp-a and2.0.out => or2.0.in0
setp and2.0.in1 1   # always on
"""


class LinkTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        for name, text in (("test.ini", _LINK_INI), ("main.hal", _LINK_MAIN), ("more.hal", "loadrt not count=1\n"),
                           ("post.hal", "net b halui.machine.is-on\n"), ("lamp.hal", _LAMP)):
            (self.tmp / name).write_text(text, encoding="utf-8")

    def doc(self):
        return HalDocument.open_machine(self.tmp / "test.ini")

    def test_plan_and_apply(self):
        plan = hal_graph.plan_link(self.doc(), self.tmp / "lamp.hal")
        self.assertTrue(plan.twopass)
        self.assertEqual(plan.renames, {"and2.0": "lamp-and2-0", "or2.0": "lamp-or2-0"})
        self.assertIn("loadrt and2 names=lamp-and2-0", plan.file_lines)
        self.assertIn("net lamp-a lamp-and2-0.out => lamp-or2-0.in0", plan.file_lines)
        self.assertIn("setp lamp-and2-0.in1 1   # always on", plan.file_lines)
        self.assertIn("# A reusable lamp: two gates.", plan.file_lines)
        # The machine's count= load of the same component, same names.
        label, lines, _edits = plan.machine[str((self.tmp / "main.hal").resolve())]
        self.assertEqual(label, "main.hal")
        self.assertIn("loadrt and2 names=and2.0,and2.1", lines)
        self.assertTrue(any("TWOPASS = on" in c for c in plan.changes()))
        hal_graph.apply_link(plan)
        ini = (self.tmp / "test.ini").read_text(encoding="utf-8").splitlines()
        self.assertEqual(ini[ini.index("[HAL]") + 1], "TWOPASS = on")
        self.assertLess(ini.index("HALFILE = lamp.hal"), ini.index("POSTGUI_HALFILE = post.hal"))
        self.assertGreater(ini.index("HALFILE = lamp.hal"), ini.index("HALFILE = more.hal"))
        for name in ("test.ini.bak", "main.hal.bak", "lamp.hal.bak"):
            self.assertTrue((self.tmp / name).is_file(), name)
        # Opened again: the file is one of the machine's, and nothing is wrong.
        doc = self.doc()
        g = doc.graph()
        self.assertTrue(g.twopass)
        self.assertEqual([p.text for p in g.problems if p.level == "error"], [])
        self.assertIn("lamp-and2-0", g.instances)
        self.assertEqual(doc.files[g.nodes["lamp-and2-0"].file].label, "lamp.hal")
        with self.assertRaises(HalEditError):
            hal_graph.plan_link(doc, self.tmp / "lamp.hal")              # already linked

    def test_refusals(self):
        doc = self.doc()
        (self.tmp / "ui.hal").write_text("net x halui.machine.is-on\n", encoding="utf-8")
        with self.assertRaisesRegex(HalEditError, "exists only once the screen runs"):
            hal_graph.plan_link(doc, self.tmp / "ui.hal")
        (self.tmp / "post.hal").write_text("loadrt or2 count=1\n", encoding="utf-8")
        with self.assertRaisesRegex(HalEditError, "POSTGUI_HALFILE"):
            hal_graph.plan_link(self.doc(), self.tmp / "lamp.hal")
        outside = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, outside)
        (outside / "x.hal").write_text("", encoding="utf-8")
        with self.assertRaisesRegex(HalEditError, "must be in the machine's folder"):
            hal_graph.plan_link(doc, outside / "x.hal")
        (self.tmp / "clash.hal").write_text("loadrt not names=not.0\n", encoding="utf-8")
        with self.assertRaisesRegex(HalEditError, "in the machine's HAL already"):
            hal_graph.plan_link(doc, self.tmp / "clash.hal")
        doc.set_value("and2.1.in1", "1")
        with self.assertRaisesRegex(HalEditError, "Save or Revert"):
            hal_graph.plan_link(doc, self.tmp / "lamp.hal")
        with self.assertRaises(HalEditError):
            hal_graph.plan_link(HalDocument.open_file(self.tmp / "main.hal"), self.tmp / "lamp.hal")

    def test_ini_text(self):
        text = hal_graph.ini_with_halfile(_LINK_INI.replace("[HAL]\n", "[HAL]\nTWOPASS =\n"), "a/b.hal", True)
        self.assertIn("TWOPASS = on", text)
        self.assertEqual(text.count("TWOPASS"), 1)
        kept = hal_graph.ini_with_halfile(_LINK_INI, "b.hal", False)
        self.assertNotIn("TWOPASS", kept)
        with self.assertRaises(HalEditError):
            hal_graph.ini_with_halfile(kept, "b.hal", False)
        with self.assertRaises(HalEditError):
            hal_graph.ini_with_halfile("[HAL]\n", "b.hal", False)

    def test_the_page_links_and_shows_a_container(self):
        from PySide6.QtCore import QObject, Signal
        from PySide6.QtWidgets import QApplication
        from cnc_ui.widgets import hal_nodes_page as hp
        from cnc_ui.widgets.hal_node_canvas import HalNodeCanvas
        QApplication.instance() or QApplication([])
        tmp = self.tmp

        class Bridge(QObject):
            halSnapshotRead = Signal(object)
            halCommandDone = Signal(str, bool)
            halFileLoaded = Signal(str, bool)
            ini_path = tmp / "test.ini"

            def request_hal_snapshot(self, full=False):
                pass

        canvas = HalNodeCanvas()
        canvas.resize(1200, 700)
        page = hp.HalNodesPage()
        page.bind(Bridge(), canvas)
        page.open_machine(confirm=False)
        with mock.patch.object(hp, "ask_confirm", return_value=False):
            page.link_container(tmp / "lamp.hal")                    # Cancel: nothing written
        self.assertNotIn("lamp.hal", (tmp / "test.ini").read_text(encoding="utf-8"))
        with mock.patch.object(hp, "ask_confirm", return_value=True):
            page.link_container(tmp / "lamp.hal")
        self.assertIn("HALFILE = lamp.hal", (tmp / "test.ini").read_text(encoding="utf-8"))
        self.assertIn("lamp.hal", [f.label for f in page._doc.files])
        boxes = canvas.layout().get("containers", [])
        self.assertEqual([b["title"] for b in boxes], ["lamp.hal"])
        self.assertEqual(sorted(boxes[0]["nodes"]), ["lamp-and2-0", "lamp-or2-0"])
        with mock.patch.object(hp, "show_warning") as warn:
            page.link_container(tmp / "lamp.hal")                    # linked already
        warn.assert_called_once()
        canvas.deleteLater()

    def test_postgui_files_are_not_merged(self):
        files = [HalFile("/tmp/m.hal", "m.hal", "halfile", ["loadrt and2 count=1"]),
                 HalFile("/tmp/p.hal", "p.hal", "postgui", ["net x and2.1.out", "loadrt and2 count=1"])]
        g = HalDocument(files, _TWOPASS).graph()
        self.assertTrue(any("loaded twice" in p.text for p in g.problems))


class EditTest(unittest.TestCase):
    def test_connect_new_and_existing_signal(self):
        doc = _doc()
        sig = doc.connect("and2.1.in0", "and2.0.out")             # reader first: either order
        self.assertEqual(sig, "armed")
        self.assertIn("net armed and2.1.in0", doc.files[0].lines)
        self.assertIn(hal_graph.EDIT_MARK, doc.files[0].lines)
        sig = doc.connect("and2.1.out", "inv-a.in")               # moves inv-a.in off estop
        self.assertEqual(sig, "and2-1-out")
        g = doc.graph()
        self.assertEqual(g.pins["inv-a.in"].signal, "and2-1-out")
        self.assertNotIn("inv-a.in", g.signals["estop"].pins)
        self.assertIn("# net estop   inv-a.in", doc.files[0].lines)
        self.assertEqual(g.problems, [])

    def test_connect_refusals(self):
        doc = _doc()
        with self.assertRaises(HalEditError):
            doc.connect("and2.0.out", "and2.1.out")                # two outputs
        with self.assertRaises(HalEditError):
            doc.connect("and2.1.in0", "joint.0.home-sw-in")         # two free inputs
        with self.assertRaises(HalEditError):
            doc.connect("joint.0.motor-pos-cmd", "and2.1.in0")     # float -> bit
        self.assertFalse(doc.can_undo())

    def test_connect_drops_a_setp(self):
        doc = _doc()
        doc.connect("and2.0.out", "and2.1.in1")
        self.assertIn("# setp and2.1.in1 1", doc.files[0].lines)
        self.assertIsNone(doc.graph().pins["and2.1.in1"].value)

    def test_disconnect_keeps_the_rest_of_the_net(self):
        doc = _doc()
        doc.disconnect("and2.0.in0")
        self.assertIn("net estop iocontrol.0.user-enable-out", doc.files[0].lines)
        doc.disconnect("inv-a.in")
        self.assertIn("# net estop   inv-a.in", doc.files[0].lines)
        doc.undo()
        doc.undo()
        self.assertEqual(doc.files[0].lines, _HAL.splitlines())

    def test_values(self):
        doc = _doc()
        doc.set_value("and2.1.in1", "false")
        self.assertIn("setp and2.1.in1 0", doc.files[0].lines)
        doc.set_value("and2.1.in0", "TRUE")
        self.assertIn("setp and2.1.in0 1", doc.files[0].lines)
        with self.assertRaises(HalEditError):
            doc.set_value("and2.0.in0", "1")                       # a signal drives it
        with self.assertRaises(HalEditError):
            doc.set_value("and2.1.in0", "2")                       # not a bit
        doc.clear_value("and2.1.in0")
        self.assertIsNone(doc.graph().pins["and2.1.in0"].value)
        for kind, text, out in (("float", "1.50", "1.5"), ("s32", "-3", "-3"), ("u32", "0x10", "16")):
            self.assertEqual(hal_graph.check_value(kind, text), out)
        for kind, text in (("u32", "-1"), ("float", "nan"), ("float", "x"), ("s32", "1.5")):
            with self.assertRaises(HalEditError):
                hal_graph.check_value(kind, text)

    def test_add_and_remove_components(self):
        doc = _doc()
        self.assertEqual(doc.add_component("and2"), "and2.2")
        self.assertIn("loadrt and2 count=3", doc.files[0].lines)
        self.assertIn("addf and2.2 servo-thread", doc.files[0].lines)
        self.assertEqual(doc.add_component("not"), "not-2")       # a names= load grows
        self.assertIn("loadrt not names=inv-a,not-2", doc.files[0].lines)
        self.assertEqual(doc.add_component("timedelay"), "timedelay.0")
        self.assertEqual(doc.add_component("siggen"), "siggen.0")
        self.assertIn("addf siggen.0.update servo-thread", doc.files[0].lines)
        g = doc.graph()
        self.assertEqual(g.nodes["timedelay.0"].thread, "servo-thread")
        self.assertEqual([p.text for p in g.problems], [])
        with self.assertRaises(HalEditError):
            doc.remove_node("and2.0")                              # not the last one
        with self.assertRaises(HalEditError):
            doc.remove_node("joint.0")                             # LinuxCNC's own
        with self.assertRaises(HalEditError):
            doc.add_component("rm -rf")
        doc.remove_node("and2.2")
        self.assertIn("loadrt and2 count=2", doc.files[0].lines)
        doc.remove_node("inv-a")
        g = doc.graph()
        self.assertNotIn("inv-a", g.nodes)
        self.assertIn("loadrt not names=not-2", doc.files[0].lines)
        self.assertNotIn("inv-a.in", g.signals["estop"].pins)

    def test_input_and_output_nodes(self):
        doc = _doc()
        node = doc.add_signal_node("input", "bit")
        self.assertEqual(node, "sig:input-bit")
        doc.connect(node, "and2.1.in0")
        doc.set_value(node, "1")
        self.assertIn("sets input-bit 1", doc.files[0].lines)
        out = doc.add_signal_node("output", "bit")
        doc.connect("and2.1.out", out)
        g = doc.graph()
        self.assertEqual(g.nodes[out].kind, "output")
        self.assertEqual(g.pins["and2.1.out"].signal, "output-bit")
        self.assertEqual(doc.outputs, ["output-bit"])
        self.assertEqual([p.text for p in g.problems], [])
        doc.remove_node(out)
        self.assertNotIn(out, doc.graph().nodes)
        self.assertEqual(doc.outputs, [])
        with self.assertRaises(HalEditError):
            doc.add_signal_node("input", "string")

    def test_new_lines_go_where_both_nodes_exist(self):
        doc = _doc(extra=[("post.hal", "net ui-on lyemna-ui.on and2.1.in0\n")])
        doc.connect("lyemna-ui.on", "and2.1.in1")                 # lyemna-ui first seen in post.hal
        self.assertIn("net ui-on and2.1.in1", doc.files[1].lines)
        self.assertIn("# setp and2.1.in1 1", doc.files[0].lines)

    def test_save_backup_and_revert(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "m.hal"
            path.write_text(_HAL, encoding="utf-8")
            doc = HalDocument.open_file(path)
            doc.add_component("or2")
            self.assertEqual(doc.changed_files(), [0])
            doc.save(0)
            self.assertEqual(doc.changed_files(), [])
            self.assertEqual((Path(tmp) / "m.hal.bak").read_text(encoding="utf-8"), _HAL)
            self.assertIn("loadrt or2 count=1", path.read_text(encoding="utf-8"))
            copy = doc.save(0, Path(tmp) / "copy.hal")
            self.assertTrue(Path(copy).exists())
            with self.assertRaises(HalEditError):
                doc.save(0, Path(tmp) / "bad name.hal")
            doc.add_component("or2")
            doc.revert()
            self.assertEqual(doc.changed_files(), [])
            self.assertEqual(sorted(os.listdir(tmp)), ["copy.hal", "m.hal", "m.hal.bak"])

    def test_join_a_signal(self):
        doc = _doc()
        doc.join_signal("and2.1.in0", "estop")                    # a reader joins
        self.assertIn("net estop and2.1.in0", doc.files[0].lines)
        with self.assertRaises(HalEditError):
            doc.join_signal("and2.1.out", "estop")                # a second writer
        with self.assertRaises(HalEditError):
            doc.join_signal("joint.0.home-sw-in", "fb")           # bit on a float signal
        with self.assertRaises(HalEditError):
            doc.join_signal("and2.1.in1", "nope")
        doc.join_signal("and2.1.in1", "estop")                    # its setp goes
        self.assertIn("# setp and2.1.in1 1", doc.files[0].lines)

    def test_open_file_refusals(self):
        with self.assertRaises(HalEditError):
            HalDocument.open_file(ROOT / "no-such.hal")


class LayoutTest(unittest.TestCase):
    def test_clean_layout(self):
        data = {"positions": {"a": [1, 2], "b": ["x", 1], "c": [float("inf"), 0]},
                "outputs": ["ok-sig", "bad sig", 3],
                "notes": [{"x": 0, "y": 0, "w": 10, "h": 10, "text": "hi"}, {"x": 0}],
                "groups": [{"x": 0, "y": 0, "w": -1, "h": 10, "title": "g"}]}
        out = hal_graph.clean_layout(data)
        self.assertEqual(out["positions"], {"a": [1.0, 2.0]})
        self.assertEqual(out["outputs"], ["ok-sig"])
        self.assertEqual(len(out["notes"]), 1)
        self.assertEqual(out["groups"], [])
        self.assertEqual(hal_graph.clean_layout("junk")["positions"], {})
        reroutes = hal_graph.clean_layout({"reroutes": {"sig-a": [[1, 2], ["x", 1], [3, 4]],
                                                        "bad name": [[0, 0]], "empty": []}})["reroutes"]
        self.assertEqual(reroutes, {"sig-a": [[1.0, 2.0], [3.0, 4.0]]})

    @_needs_machine
    def test_auto_layout_flows_left_to_right(self):
        g = HalDocument.open_machine(ROOT / "lyemna_machine.ini").graph()
        sizes = {n: (200.0, 60.0 + 22 * len(node.pins)) for n, node in g.nodes.items()}
        pos = hal_graph.auto_layout(g, sizes)
        self.assertEqual(set(pos), set(g.nodes))
        rects = [(x, y, x + sizes[n][0], y + sizes[n][1]) for n, (x, y) in pos.items()]
        for i, a in enumerate(rects):
            for b in rects[i + 1:]:
                overlap = a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
                self.assertFalse(overlap)
        self.assertLessEqual(max(y + sizes[n][1] for n, (x, y) in pos.items()), 1400 + max(
            h for _w, h in sizes.values()))

    def test_layout_puts_writers_left_of_readers(self):
        sizes = {n: (100.0, 50.0) for n in "abcdef"}
        # a <-> b loop: the side with more wires wins (a writes 3, reads 1);
        # b -> c -> d -> e; f feeds only e, so it sits next to e, not far left.
        weight = {("a", "b"): 3, ("b", "a"): 1, ("b", "c"): 1, ("c", "d"): 1, ("d", "e"): 1, ("f", "e"): 1}
        pos = hal_graph.layered_layout(list("abcdef"), weight, sizes)
        x = {n: p[0] for n, p in pos.items()}
        self.assertTrue(x["a"] < x["b"] < x["c"] < x["d"] < x["e"])
        self.assertEqual(x["f"], x["d"])
        self.assertEqual(pos["e"][1], (pos["d"][1] + pos["f"][1]) / 2)        # level with its writers
        # Groups follow the flow too: the sim's mux setup feeds the mux groups.
        g = HalDocument.open_machine(ROOT / "lyemna_sim.ini").graph()
        sizes = {n: (200.0, 60.0 + 22 * len(node.pins)) for n, node in g.nodes.items()}
        _pos, groups = hal_graph.group_layout(g, sizes)
        frame = {grp["title"]: grp for grp in groups}
        for mux in ("J0_mux", "J1_mux", "J2_mux"):
            self.assertLess(frame["Math and conversion"]["x"], frame[mux]["x"])

    @_needs_machine
    def test_split_nodes(self):
        g = HalDocument.open_machine(ROOT / "lyemna_machine.ini").graph()
        pin = g.pins["lcec.0.0.actual-position"]
        self.assertEqual(hal_graph.pin_card(pin, set()), "lcec.0.0")
        self.assertEqual(hal_graph.pin_card(pin, {"lcec.0.0"}), "lcec.0.0" + hal_graph.SPLIT_OUT)
        self.assertEqual(hal_graph.card_node("cia402.0" + hal_graph.SPLIT_IN), "cia402.0")
        cards = hal_graph.cards(g, {"cia402.0"})
        self.assertIn(("cia402.0" + hal_graph.SPLIT_IN, "cia402.0", "in"), cards)
        self.assertIn(("cia402.0" + hal_graph.SPLIT_OUT, "cia402.0", "out"), cards)
        self.assertEqual(len(cards), len(g.nodes) + 1)
        sizes = {c: (200.0, 40.0 + 22 * len(g.nodes[n].pins))
                 for split in ((), set(g.nodes)) for c, n, _s in hal_graph.cards(g, split)}
        whole = hal_graph.backward_wires(g, hal_graph.auto_layout(g, sizes))
        split = hal_graph.auto_split(g, sizes)
        self.assertIn("cia402.0", split)
        left = hal_graph.backward_wires(g, hal_graph.auto_layout(g, sizes, split=split), split)
        self.assertLess(len(left), len(whole))
        self.assertEqual(left, [])
        pos, groups = hal_graph.group_layout(g, sizes, split=split)
        self.assertEqual(set(pos), {c for c, _n, _s in hal_graph.cards(g, split)})
        out = hal_graph.clean_layout({"split": ["a.b", "a.b", "bad name"], "auto_split": True})
        self.assertEqual((out["split"], out["auto_split"]), (["a.b"], True))

    @_needs_machine
    def test_group_layout_puts_each_family_in_its_frame(self):
        g = HalDocument.open_machine(ROOT / "lyemna_machine.ini").graph()
        sizes = {n: (200.0, 60.0 + 22 * len(node.pins)) for n, node in g.nodes.items()}
        pos, groups = hal_graph.group_layout(g, sizes)
        self.assertEqual(set(pos), set(g.nodes))
        titles = [grp["title"] for grp in groups]
        for title in ("EtherCAT I/O", "Drives (CiA 402)", "Motion, joints and spindle", "Logic"):
            self.assertIn(title, titles)
        for name, (x, y) in pos.items():
            _key, title = hal_graph.node_family(g.nodes[name])
            frame = groups[titles.index(title)]
            self.assertTrue(frame["x"] <= x and x + sizes[name][0] <= frame["x"] + frame["w"] + 1e-6, name)
            self.assertTrue(frame["y"] <= y and y + sizes[name][1] <= frame["y"] + frame["h"] + 1e-6, name)
        for i, a in enumerate(groups):
            for b in groups[i + 1:]:
                self.assertFalse(a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"]
                                 and a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"])
        self.assertEqual(hal_graph.clean_layout({"groups": groups})["groups"], groups)

    def test_group_colours_and_natural_pin_order(self):
        bad = {"groups": [{"x": 0, "y": 0, "w": 9, "h": 9, "title": "g", "color": 99}]}
        self.assertEqual(hal_graph.clean_layout(bad)["groups"][0]["color"], 0)
        from cnc_ui import theme
        self.assertEqual(len(theme.HAL_GROUP_COLORS), hal_graph.GROUP_COLORS)
        g = _doc("net a lcec.0.5.din-10 x.a\nnet b lcec.0.5.din-2 x.b\nnet c lcec.0.5.din-1 x.c\n").graph()
        self.assertEqual(list(g.nodes["lcec.0.5"].pins), ["din-1", "din-2", "din-10"])


class CatalogTest(unittest.TestCase):
    def test_catalog(self):
        for name, (category, description, pins, _f) in hal_catalog.COMPONENTS.items():
            self.assertIn(category, hal_catalog.CATEGORIES)
            self.assertTrue(description)
            self.assertTrue(any(d == "out" for _n, _k, d in pins), name)
            self.assertTrue(all(k in hal_graph.HAL_TYPES for _n, k, _d in pins))
        self.assertEqual(hal_catalog.system_pin("joint.2.amp-enable-out"), ("bit", "out"))
        self.assertEqual(hal_catalog.system_pin("halui.machine.is-on"), ("bit", "out"))
        self.assertEqual(hal_catalog.system_pin("halui.machine.on"), ("bit", "in"))
        self.assertIsNone(hal_catalog.system_pin("pendant.x"))
        self.assertEqual(hal_catalog.search("delay"), ["timedelay"])
        self.assertIn("and2", hal_catalog.search("logic both"))


class BrowserModelTest(unittest.TestCase):
    def test_commands(self):
        self.assertEqual(hal_graph.check_hal_command("show pin motion"), (["show", "pin", "motion"], False))
        self.assertEqual(hal_graph.check_hal_command("setp and2.0.in0 1")[1], True)
        self.assertEqual(hal_graph.check_hal_command("net s a.b => c.d")[0], ["net", "s", "a.b", "=>", "c.d"])
        for bad in ("", "loadrt and2", "unload all", "stop", "show pin; rm -rf /", "setp a $(x)",
                    "show " + "x" * 500, "show pin `id`"):
            with self.assertRaises(HalEditError, msg=bad):
                hal_graph.check_hal_command(bad)

    def test_browse_items_from_files_and_live(self):
        doc = _doc()
        files = hal_graph.browse_items(doc.graph())
        self.assertIn("and2.0.in0", files["Pins"])
        self.assertEqual(files["Threads"]["servo-thread"]["children"], ["and2.0", "and2.1", "inv-a"])
        self.assertEqual(files["Functions"]["inv-a"], {"thread": "servo-thread", "order": "3"})
        self.assertEqual(files["Signals"]["estop"]["writer"], "iocontrol.0.user-enable-out")
        self.assertEqual(files["Parameters"], {})
        live = {"pins": {"and2.0.in0": ("bit", "in", "TRUE", "estop")}, "owners": {"and2.0.in0": "and2"},
                "signals": {"estop": "TRUE"}, "params": {"and2.0.time": ("s32", "ro", "120")},
                "param_owners": {"and2.0.time": "and2"}, "comps": {"and2": ("RT", "ready")},
                "functs": {"and2.0": 1, "lost": 0}, "threads": {"servo-thread": (1000000, ["and2.0"])},
                "full": True}
        doc.set_live(live)
        items = hal_graph.browse_items(doc.graph(), live)
        self.assertEqual(items["Pins"]["and2.0.in0"]["owner"], "and2")
        self.assertEqual(items["Components"], {"and2": {"kind": "RT", "state": "ready"}})
        self.assertEqual(items["Parameters"]["and2.0.time"]["dir"], "ro")
        self.assertEqual(items["Functions"]["lost"]["thread"], "none")
        self.assertEqual(items["Signals"]["estop"]["value"], "TRUE")
        self.assertEqual(hal_graph.pins_under("and2.0", ["and2.0.in0", "and2.01.x", "and2.0"]),
                         ["and2.0.in0", "and2.0"])

    def test_extra_pins_and_watch_layout(self):
        doc = _doc()
        self.assertEqual(doc.show_pins(["motion.digital-out-05", "bad name", "motion.digital-out-05"]), 1)
        g = doc.graph()
        self.assertEqual(g.pins["motion.digital-out-05"].dir, "out")      # from the catalog
        self.assertIsNone(g.pins["motion.digital-out-05"].signal)
        doc.connect("motion.digital-out-05", "and2.1.in0")               # and it can be wired
        doc.hide_pins(["motion.digital-out-05"])
        self.assertEqual(doc.extra, [])
        out = hal_graph.clean_layout({"watch": ["Pins:a.b", "Bogus:x", "Signals:J0:pos-fb", 3],
                                      "extra_pins": ["a.b", "a b"]})
        self.assertEqual(out["watch"], ["Pins:a.b", "Signals:J0:pos-fb"])
        self.assertEqual(out["extra_pins"], ["a.b"])

    def test_write_commands(self):
        from cnc_ui.widgets.hal_browser import write_command
        self.assertEqual(write_command("Pins", "a.in", {"dir": "in", "signal": ""}, 1), "setp a.in 1")
        self.assertIsNone(write_command("Pins", "a.in", {"dir": "in", "signal": "s"}, 1))
        self.assertIsNone(write_command("Pins", "a.out", {"dir": "out", "signal": ""}, 1))
        self.assertEqual(write_command("Parameters", "p", {"dir": "rw"}, 2), "setp p 2")
        self.assertIsNone(write_command("Parameters", "p", {"dir": "ro"}, 2))
        self.assertEqual(write_command("Signals", "s", {"writer": "none"}, 0), "sets s 0")
        self.assertIsNone(write_command("Signals", "s", {"writer": "a.out"}, 0))


class NewFileTest(unittest.TestCase):
    @_needs_machine
    def test_a_new_file_built_with_nodes(self):
        context = hal_graph.machine_context(ROOT / "lyemna_machine.ini")
        self.assertEqual(context["label"], "EL7_machine.hal")
        self.assertIn("lcec.0.6.dout-7", context["pins"])
        self.assertEqual(context["loads"]["and2"], "EL7_machine.hal")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "work_lamp.hal"
            doc = HalDocument.new_file(path, context=context)
            self.assertFalse(path.exists())                         # written by Save only
            self.assertEqual(doc.changed_files(), [0])
            with self.assertRaises(HalEditError):
                doc.add_component("and2")                           # EL7_machine.hal loads it
            inst = doc.add_component("toggle")
            doc.show_pins(["lcec.0.8.din-3", "lcec.0.6.dout-7"])
            self.assertEqual(doc.graph().pins["lcec.0.6.dout-7"].dir, "in")    # from ethercat-conf.xml
            doc.connect("lcec.0.8.din-3", inst + ".in")
            doc.connect(inst + ".out", "lcec.0.6.dout-7")
            self.assertEqual([p for p in doc.graph().problems if p.level == "error"], [])
            doc.save(0)
            text = path.read_text(encoding="utf-8")
            self.assertIn("HALFILE = work_lamp.hal", text)
            for line in ("loadrt toggle count=1", "addf toggle.0 servo-thread",
                         "lcec.0.8.din-3 => toggle.0.in", "toggle.0.out => lcec.0.6.dout-7"):
                self.assertIn(line, text)
            self.assertEqual(doc.changed_files(), [])
            with self.assertRaises(HalEditError):
                HalDocument.new_file(path, context=context)        # exists: open it instead
            # A pin the machine already nets: the wire joins its signal (the
            # pin isn't netted a second time), no error.
            other = HalDocument.new_file(Path(tmp) / "b.hal", context=context)
            other.add_component("toggle")
            other.show_pins(["halui.machine.is-on"])
            self.assertEqual(other.connect("halui.machine.is-on", "toggle.0.in"), "pendant-on")
            self.assertIn("net pendant-on toggle.0.in", other.files[0].lines)
            self.assertEqual([p.text for p in other.graph().problems if p.level == "error"], [])


    @_needs_machine
    def test_which_machine(self):
        # The machine configs next to each other, and which one loads a file.
        self.assertEqual([p.name for p in hal_graph.machine_inis(ROOT)], ["lyemna_machine.ini", "lyemna_sim.ini"])
        self.assertEqual(hal_graph.ini_for_file(ROOT, "EL7_machine.hal").name, "lyemna_machine.ini")
        self.assertIsNone(hal_graph.ini_for_file(ROOT, "nothing.hal"))
        # The machine's drives and EtherCAT pins are known for a file made for it.
        pins = hal_graph.machine_context(ROOT / "lyemna_machine.ini")["pins"]
        self.assertIn("cia402.0.statusword", pins)
        self.assertIn("lcec.0.all-op", pins)
        self.assertEqual(hal_graph.clean_layout({"machine_ini": "lyemna_machine.ini"})["machine_ini"],
                         "lyemna_machine.ini")
        self.assertEqual(hal_graph.clean_layout({"machine_ini": "../x.ini"})["machine_ini"], "")

    @_needs_machine
    def test_a_complete_file_loads_what_its_nodes_need(self):
        context = hal_graph.machine_context(ROOT / "lyemna_machine.ini")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "work_lamp.hal"
            doc = HalDocument.new_file(path, context=context, complete=True)
            self.assertTrue(doc.complete)
            self.assertNotIn("loadrt", doc.text(0))                 # nothing needed yet
            inst = doc.add_component("toggle")
            text = doc.text(0)
            # A thread function needs servo-thread: motmod and the kinematics, as in EL7_machine.hal.
            self.assertIn("loadrt [KINS]KINEMATICS", text)
            self.assertIn("num_joints=[KINS]JOINTS num_dio=6", text)
            self.assertNotIn("lcec", text)
            doc.show_pins(["lcec.0.8.din-3", "lcec.0.6.dout-7"])
            doc.connect("lcec.0.8.din-3", inst + ".in")
            doc.connect(inst + ".out", "lcec.0.6.dout-7")
            text = doc.text(0)
            lines = [line.split()[0:2] for line in text.splitlines() if line.startswith(("loadrt", "loadusr", "addf"))]
            self.assertEqual(lines[:4], [["loadrt", "[KINS]KINEMATICS"], ["loadrt", "[EMCMOT]EMCMOT"],
                                         ["loadusr", "-W"], ["loadrt", "lcec"]])
            addfs = [line.split()[1] for line in text.splitlines() if line.startswith("addf")]
            self.assertEqual(addfs[0], "lcec.read-all")             # the machine's thread order
            self.assertLess(addfs.index("motion-controller"), addfs.index("lcec.write-all"))
            self.assertNotIn("cia402", text)                        # only what the nodes use
            self.assertTrue(any("emc-enable-in" in p.text for p in doc.graph().problems))
            # and2 is fine here: no machine file loads it beside a complete file.
            doc.add_component("and2")
            doc.undo()
            doc.save(0)
            # Opened again it is still a complete file.
            self.assertTrue(HalDocument.open_file(path, context=context).complete)
            # The example in examples/hal is what the page writes.
            example = (ROOT / "examples" / "hal" / "work_lamp" / "work_lamp.hal").read_text(encoding="utf-8")
            self.assertEqual(example, path.read_text(encoding="utf-8"))

    @_needs_machine
    def test_the_estop_chain_example(self):
        # examples/hal/estop_chain/estop_chain.hal is what the page writes for the
        # machine's E-stop chain made with two and2 nodes.
        context = hal_graph.machine_context(ROOT / "lyemna_machine.ini")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "estop_chain.hal"
            doc = HalDocument.new_file(path, context=context, complete=True)
            hw, en = doc.add_component("and2"), doc.add_component("and2")
            doc.show_pins(["lcec.0.5.din-6", "lcec.0.all-op", "iocontrol.0.user-enable-out",
                           "iocontrol.0.emc-enable-in"])
            wires = ((("lcec.0.5.din-6", hw + ".in0"), "estop-chain-ok"),
                     (("lcec.0.all-op", hw + ".in1"), "ethercat-all-op"),
                     ((hw + ".out", en + ".in0"), "estop-hw-ok"),
                     (("iocontrol.0.user-enable-out", en + ".in1"), "estop-user-ok"),
                     ((en + ".out", "iocontrol.0.emc-enable-in"), "estop-enable"))
            for (a, b), name in wires:
                doc.connect(a, b)
                doc.rename_signal(doc.graph().pins[a].signal, name)
            self.assertFalse([p for p in doc.graph().problems if "emc-enable-in" in p.text])
            self.assertEqual([p for p in doc.graph().problems if p.level == "error"], [])
            doc.save(0)
            example = (ROOT / "examples" / "hal" / "estop_chain" / "estop_chain.hal").read_text(encoding="utf-8")
            self.assertEqual(example, path.read_text(encoding="utf-8"))


class OutputValuesTest(unittest.TestCase):
    def _demo(self, tmp):
        # Input (bit) -> not -> mux2 (0 / 1) -> scale (x10 + 0.5) -> Result.
        path = Path(tmp) / "result_demo.hal"
        doc = HalDocument.new_file(path)
        inp = doc.add_signal_node("input", "bit", name="button")
        inv, mux, sc = doc.add_component("not"), doc.add_component("mux2"), doc.add_component("scale")
        res = doc.add_signal_node("output", "float")
        doc.connect(inp, inv + ".in")
        doc.connect(inv + ".out", mux + ".sel")
        doc.set_value(mux + ".in0", "0")
        doc.set_value(mux + ".in1", "1")
        doc.connect(mux + ".out", sc + ".in")
        doc.set_value(sc + ".gain", "10")
        doc.set_value(sc + ".offset", "0.5")
        doc.connect(sc + ".out", res)
        for pin, new in ((inv + ".out", "not-out"), (mux + ".out", "mux-out")):
            doc.rename_signal(doc.graph().pins[pin].signal, new)
        return doc, path, inp

    def test_the_result_example_and_its_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc, path, inp = self._demo(tmp)
            self.assertEqual(hal_graph.simulate(doc.graph())["output-float"], "10.5")
            doc.set_value(inp, "1")
            self.assertEqual(hal_graph.simulate(doc.graph())["output-float"], "0.5")
            doc.undo()
            doc.save(0)
            example = (ROOT / "examples" / "hal" / "result_demo" / "result_demo.hal").read_text(encoding="utf-8")
            self.assertEqual(example, path.read_text(encoding="utf-8"))
        # Opened on its own (no saved layout), output-float (declared,
        # written, read by none) is an Output node; not-out (read) isn't.
        g = HalDocument.open_file(ROOT / "examples" / "hal" / "result_demo" / "result_demo.hal").graph()
        self.assertEqual(g.nodes["sig:output-float"].kind, "output")
        self.assertNotIn("sig:not-out", g.nodes)

    def test_unknown_values_and_loops(self):
        # A stateful component (toggle) and a pin LinuxCNC writes: "?".
        doc = _doc()
        values = hal_graph.simulate(doc.graph())
        self.assertEqual(values["armed"], "?")                  # iocontrol in the chain
        # A ring of three not never settles: simulate stops after its passes.
        with tempfile.TemporaryDirectory() as tmp:
            d = HalDocument.new_file(Path(tmp) / "loop.hal")
            a, b, c = d.add_component("not"), d.add_component("not"), d.add_component("not")
            d.connect(a + ".out", b + ".in")
            d.connect(b + ".out", c + ".in")
            d.connect(c + ".out", a + ".in")
            sig = d.graph().pins[c + ".out"].signal
            self.assertIn(hal_graph.simulate(d.graph())[sig], ("0", "1", "?"))

    def test_dropped_library_nodes_are_checked(self):
        enc = hal_graph.encode_dropped_node
        self.assertEqual(hal_graph.decode_dropped_node(enc("comp", "and2")), ("comp", "and2"))
        self.assertEqual(hal_graph.decode_dropped_node(enc("output", "float")), ("output", "float"))
        for bad in (enc("comp", "rm -rf"), enc("result", "float"), enc("output", "double"), b"[1, 2]", b"nope", b"x" * 300):
            self.assertIsNone(hal_graph.decode_dropped_node(bad))


def _toggle_demo(path):
    # examples/hal/toggle_demo/toggle_demo.hal: Input button -> toggle.0 -> Output lamp;
    # siggen.0 (1 Hz) clock -> toggle.1 -> Output blink.
    doc = HalDocument.new_file(path)
    button = doc.add_signal_node("input", "bit", name="button")
    first = doc.add_component("toggle")
    doc.add_signal_node("output", "bit", name="lamp")
    doc.connect(button, first + ".in")
    doc.connect(first + ".out", "sig:lamp")
    gen, second = doc.add_component("siggen"), doc.add_component("toggle")
    doc.add_signal_node("output", "bit", name="blink")
    doc.set_value(gen + ".frequency", "1")
    doc.connect(gen + ".clock", second + ".in")
    doc.connect(second + ".out", "sig:blink")
    doc.rename_signal(doc.graph().pins[gen + ".clock"].signal, "clock")
    return doc, button


class SimulatorTest(unittest.TestCase):
    """HalSimulator: the graph run period by period without LinuxCNC."""

    def _sim(self, tmp):
        doc, button = _toggle_demo(Path(tmp) / "toggle_demo.hal")
        return doc, button, hal_graph.HalSimulator(doc.graph(), 0.05)

    def test_the_toggle_example(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc, button, sim = self._sim(tmp)
            lamp = []
            for value in ("0", "1", "0", "1", "0"):
                sim.set_input(button, value)
                lamp.append([sim.step()["lamp"] for _ in range(4)][-1])
            # Each press flips the lamp once (after the 2-period debounce).
            self.assertEqual(lamp, ["0", "1", "1", "0", "0"])
            self.assertEqual(sim.input_value(button), False)
            # The 1 Hz clock flips blink once a second (4 s: 3 or 4 flips, as
            # the window falls on the clock).
            blink = "".join(sim.step()["blink"] for _ in range(80))
            self.assertIn(blink.count("01") + blink.count("10"), (3, 4))
            self.assertIn("1" * 18, blink)                            # on for ~1 s
            self.assertAlmostEqual(sim.time, 100 * 0.05)
            # The run never touches the files.
            self.assertEqual(doc.changed_files(), [0])               # new, not yet saved
            doc.save(0)
            example = (ROOT / "examples" / "hal" / "toggle_demo" / "toggle_demo.hal").read_text(encoding="utf-8")
            self.assertEqual(example, (Path(tmp) / "toggle_demo.hal").read_text(encoding="utf-8"))

    def test_the_play_button_example(self):
        # examples/hal/play_button/play_button.hal: Input start -> halui.program.run.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "play_button.hal"
            doc = HalDocument.new_file(path)
            start = doc.add_signal_node("input", "bit", name="start")
            doc.show_pins(["halui.program.run"])
            doc.connect(start, "halui.program.run")
            doc.save(0)
            example = (ROOT / "examples" / "hal" / "play_button" / "play_button.hal").read_text(encoding="utf-8")
            self.assertEqual(example, path.read_text(encoding="utf-8"))

    def test_inputs_are_checked_and_edits_keep_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc, button, sim = self._sim(tmp)
            with self.assertRaises(ValueError):
                sim.set_input(button, "2")                            # not a bit
            with self.assertRaises(ValueError):
                sim.set_input("toggle.0.out", "1")                    # an output
            with self.assertRaises(ValueError):
                sim.set_input("toggle.0.in", "1")                     # a signal drives it
            with self.assertRaises(ValueError):
                sim.set_input("nope.x", "1")
            with self.assertRaises(ValueError):
                hal_graph.HalSimulator(doc.graph(), 5.0)
            sim.set_input("toggle.0.debounce", "1")                   # a free input pin
            sim.set_input(button, "1")
            self.assertEqual(sim.step()["lamp"], "1")                 # debounce 1: at once
            doc.add_component("and2")
            sim.set_graph(doc.graph())
            self.assertEqual(sim.step()["lamp"], "1")                 # state kept

    def test_the_traffic_light_example(self):
        # examples/hal/traffic_light/traffic_light.hal: siggen's sawtooth times red 0-4 s,
        # green 4-8 s, yellow 8-10 s blinking (0.5 s on, 0.5 s off, on
        # first), again and again; tl-stop holds red.
        doc = HalDocument.open_file(ROOT / "examples" / "hal" / "traffic_light" / "traffic_light.hal")
        sim = hal_graph.HalSimulator(doc.graph(), 0.05)
        changes = []
        for _ in range(420):
            v = sim.step()
            lit = [c for c, sig in (("red", "tl-red"), ("yellow", "tl-yellow"), ("green", "tl-green"))
                   if v[sig] == "1"]
            self.assertLessEqual(len(lit), 1)                        # never two at once
            state = lit[0] if lit else "-"
            if not changes or changes[-1][0] != state:
                changes.append((state, round(sim.time, 2)))
        self.assertEqual([c for c, _t in changes][:7],
                         ["red", "green", "yellow", "-", "yellow", "-", "red"])
        times = [t for _c, t in changes]
        for got, want in zip(times[1:7], (4.0, 8.0, 8.5, 9.0, 9.5, 10.0)):
            self.assertAlmostEqual(got, want, delta=0.1)
        sim.set_input("sig:tl-stop", "1")
        self.assertEqual([sim.step()["tl-red"] for _ in range(100)], ["1"] * 100)

    def test_stateful_components(self):
        st, dt = {}, 0.01
        base = {"data": True, "clk": False, "set": False, "reset": False}
        self.assertFalse(hal_graph._sim_flipflop(base, st, dt)["out"])
        self.assertTrue(hal_graph._sim_flipflop(dict(base, clk=True), st, dt)["out"])
        self.assertFalse(hal_graph._sim_flipflop(dict(base, reset=True), st, dt)["out"])
        st = {}
        edge = {"in": False, "in-edge": True, "both": False, "out-width-ns": 0}
        hal_graph._sim_edge(edge, st, dt)
        self.assertTrue(hal_graph._sim_edge(dict(edge, **{"in": True}), st, dt)["out"])
        self.assertFalse(hal_graph._sim_edge(dict(edge, **{"in": True}), st, dt)["out"])   # one period
        st, td = {}, {"in": True, "delay-on": 0.03, "delay-off": 0.0}
        self.assertEqual([hal_graph._sim_timedelay(td, st, dt)["out"] for _ in range(3)], [False, False, True])
        st, one = {}, {"in": False, "reset": False, "retriggerable": True, "rising": True,
                       "falling": False, "width": 0.02}
        hal_graph._sim_oneshot(one, st, dt)
        outs = [hal_graph._sim_oneshot(dict(one, **{"in": True}), st, dt)["out"] for _ in range(4)]
        self.assertEqual(outs, [True, True, False, False])
        st = {}
        self.assertAlmostEqual(hal_graph._sim_lowpass({"in": 10.0, "gain": 0.5}, st, dt)["out"], 5.0)
        st = {}
        hal_graph._sim_ddt({"in": 1.0}, st, dt)
        self.assertAlmostEqual(hal_graph._sim_ddt({"in": 1.5}, st, dt)["out"], 50.0)
        gen = {"frequency": 25.0, "amplitude": 2.0, "offset": 1.0, "reset": False}
        out = hal_graph._sim_siggen(gen, {}, dt)                       # a quarter turn
        self.assertAlmostEqual(out["sine"], 3.0)
        # As LinuxCNC's siggen: clock / square low in the first half of
        # the period, high in the second; the triangle starts at its top.
        self.assertFalse(out["clock"])
        self.assertAlmostEqual(out["square"], -1.0)
        self.assertAlmostEqual(out["triangle"], 1.0)                  # amp * 0 + offset
        st = {}
        for _ in range(3):
            out = hal_graph._sim_siggen(gen, st, dt)                   # three quarters
        self.assertTrue(out["clock"])
        self.assertAlmostEqual(out["square"], 3.0)

    def test_hal_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc, button, _sim = self._sim(tmp)
            g = doc.graph()
            cmd = hal_graph.hal_command
            self.assertEqual(cmd(g, "disconnect", "toggle.0.in"), "unlinkp toggle.0.in")
            self.assertEqual(cmd(g, "set_value", "siggen.0.frequency", "2"), "setp siggen.0.frequency 2")
            self.assertEqual(cmd(g, "set_value", button), "sets button <value>")
            self.assertEqual(cmd(g, "monitor", "lamp"), "gets lamp")
            self.assertEqual(cmd(g, "remove_signal", "lamp").splitlines()[-1], "delsig lamp")
            self.assertIn("delf toggle.0 servo-thread", cmd(g, "remove_node", "toggle.0"))
            self.assertEqual(cmd(g, "add_component", "and2"), "loadrt and2 count=1\naddf and2.0 servo-thread")
            self.assertEqual(cmd(g, "add_signal_node", "", "float"), "newsig <name> float")
            self.assertEqual(cmd(g, "clear_value", "siggen.0.frequency"),
                             "# removes the line: setp siggen.0.frequency 1")
            self.assertEqual(cmd(g, "nothing", "lamp"), "")


class ContainerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def _level_check(self, path):
        # examples/hal/level_check/level_check.hal: level (float) and enable (bit) in,
        # wcomp (10..20) and and2, in-range and too-high out.
        doc = HalDocument.new_file(path)
        level = doc.add_signal_node("input", "float", name="level")
        enable = doc.add_signal_node("input", "bit", name="enable")
        win, gate = doc.add_component("wcomp"), doc.add_component("and2")
        ok = doc.add_signal_node("output", "bit", name="in-range")
        high = doc.add_signal_node("output", "bit", name="too-high")
        doc.set_value(level, "15")
        doc.set_value(enable, "1")
        doc.set_value(win + ".min", "10")
        doc.set_value(win + ".max", "20")
        doc.connect(level, win + ".in")
        doc.connect(win + ".out", gate + ".in0")
        doc.connect(enable, gate + ".in1")
        doc.connect(gate + ".out", ok)
        doc.connect(win + ".over", high)
        doc.rename_signal(doc.graph().pins[win + ".out"].signal, "in-window")
        return doc

    def test_the_example_and_its_ports(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "level_check.hal"
            doc = self._level_check(path)
            values = hal_graph.simulate(doc.graph())
            self.assertEqual((values["in-range"], values["too-high"]), ("1", "0"))
            doc.save(0)
            example = (ROOT / "examples" / "hal" / "level_check" / "level_check.hal").read_text(encoding="utf-8")
            self.assertEqual(example, path.read_text(encoding="utf-8"))
        g = HalDocument.open_file(ROOT / "examples" / "hal" / "level_check" / "level_check.hal").graph()
        inputs, outputs = hal_graph.container_ports(g, {"wcomp.0", "and2.0"}, ["wcomp.0.under", "nope.x"])
        self.assertEqual([p[1] for p in inputs], ["enable", "level"])
        self.assertEqual([p[1] for p in outputs], ["in-range", "too-high", "wcomp.0.under"])
        self.assertEqual(inputs[1][3], "wcomp.0.in")                 # the pin a wire to the port joins

    def test_load_a_file_as_container(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = HalDocument.new_file(Path(tmp) / "main.hal")
            doc.add_component("and2")                                # and2.0 is taken here
            doc.add_signal_node("input", "float", name="level")      # so is the signal level
            new, kept = doc.import_file(ROOT / "examples" / "hal" / "level_check" / "level_check.hal")
            self.assertEqual(kept, [])
            self.assertIn("and2.1", new)
            self.assertIn("sig:level-2", new)
            text = doc.text(0)
            self.assertIn("loadrt and2 count=2", text)
            self.assertIn("net level-2 wcomp.0.in", text)
            self.assertIn("setp wcomp.0.max 20", text)
            self.assertEqual(hal_graph.simulate(doc.graph())["in-range"], "1")
            doc.undo()                                               # one step
            self.assertNotIn("wcomp.0", doc.graph().nodes)
            self.assertIn("and2.0", doc.graph().nodes)

    def test_layout_is_checked(self):
        data = {"containers": [{"title": "a" * 200, "nodes": ["and2.0", "bad name", "sig:level"],
                                "ports": ["and2.0.in0", "x y"]},
                               {"title": "b", "nodes": ["and2.0"]}, "junk"]}
        out = hal_graph.clean_layout(data)["containers"]
        self.assertEqual(len(out), 1)                                # and2.0 only in the first
        self.assertEqual(out[0]["nodes"], ["and2.0", "sig:level"])
        self.assertEqual(out[0]["ports"], ["and2.0.in0"])
        self.assertEqual(len(out[0]["title"]), 80)

    def test_canvas_container(self):
        from cnc_ui.widgets import hal_node_canvas as hc
        g = HalDocument.open_file(ROOT / "examples" / "hal" / "level_check" / "level_check.hal").graph()
        canvas = hc.HalNodeCanvas()
        canvas.resize(1200, 700)
        canvas.set_graph(g, hal_graph.clean_layout({}))
        index = canvas.make_container(["wcomp.0", "and2.0"], title="level check")
        card = hal_graph.container_card(index)
        self.assertEqual(canvas.selected(), ("container", "0"))
        self.assertNotIn("wcomp.0", canvas._geometry)                # drawn as the container
        self.assertIn(card, canvas._geometry)
        # Outside: wires end on the container's ports.
        port = canvas._geometry[card][1]["s:level"]
        ends = [path.pointAtPercent(1) for sig, _r, path in canvas._routes() if sig == "level"]
        self.assertTrue(any(abs(e.x() - port.x()) < 1 and abs(e.y() - port.y()) < 1 for e in ends))
        self.assertFalse([sig for sig, _r, _p in canvas._routes() if sig == "in-window"])   # inside only
        self.assertEqual(canvas._pin_at(canvas._to_px(port)), "wcomp.0.in")
        self.assertEqual(dict(canvas.info_lines())["Inputs"], "2")
        # Inside: only its nodes, the ports on two panels.
        canvas.enter_container(index)
        self.assertEqual(sorted(canvas._geometry), ["and2.0", hal_graph.PORTS_IN, hal_graph.PORTS_OUT, "wcomp.0"])
        self.assertTrue([sig for sig, _r, _p in canvas._routes() if sig == "in-window"])
        self.assertIsNotNone(canvas._crumb_rect())
        canvas.grab()
        # A node added while inside joins it.
        doc = HalDocument.open_file(ROOT / "examples" / "hal" / "level_check" / "level_check.hal")
        doc.add_component("not")
        canvas.set_graph(doc.graph())
        self.assertIn("not.0", canvas.layout()["containers"][0]["nodes"])
        canvas.leave_container()
        self.assertIsNone(canvas._crumb_rect())
        canvas.set_container_ports(index, ["wcomp.0.under", "sig:level.value"])
        self.assertEqual(canvas.layout()["containers"][0]["ports"], ["wcomp.0.under"])
        self.assertIn("p:wcomp.0.under", canvas._geometry[card][1])
        canvas.grab()
        # Going to a node in it opens it; unpacking draws the nodes again.
        canvas.center_on("wcomp.0")
        self.assertEqual(canvas.inside(), index)
        canvas.unpack_container(index)
        self.assertIsNone(canvas.inside())
        self.assertIn("wcomp.0", canvas._geometry)
        self.assertEqual(canvas.layout()["containers"], [])
        canvas.deleteLater()


class LcecTest(unittest.TestCase):
    @_needs_machine
    def test_terminals_and_generic_slaves(self):
        from cnc_ui.hal_lcec import lcec_pins, terminal_pins
        pins = lcec_pins(ROOT / "ethercat-conf.xml")
        self.assertEqual(len([p for p in pins if p.startswith("lcec.0.8.din-") and not p.endswith("-not")]), 8)
        self.assertEqual(pins["lcec.0.6.dout-7"], ("bit", "in"))
        self.assertEqual(pins["lcec.0.7.aout-1-value"], ("float", "in"))
        self.assertEqual(pins["lcec.0.0.cia-controlword"], ("u32", "in"))     # an output PDO: a HAL input
        self.assertEqual(pins["lcec.0.0.actual-position"], ("s32", "out"))
        self.assertEqual(pins["lcec.0.all-op"], ("bit", "out"))
        self.assertNotIn("lcec.0.0.target-velocity", pins)                     # commented out in the XML
        self.assertEqual(terminal_pins("EK1100"), [])
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.xml"
            bad.write_text('<!DOCTYPE x [<!ENTITY a "b">]><masters/>', encoding="utf-8")
            with self.assertRaises(ValueError):
                lcec_pins(bad)
            bad.write_text("<masters><master", encoding="utf-8")
            with self.assertRaises(ValueError):
                lcec_pins(bad)
            with self.assertRaises(ValueError):
                lcec_pins(Path(tmp) / "missing.xml")

    @_needs_machine
    def test_used_and_all_in_the_tree(self):
        g = HalDocument.open_machine(ROOT / "lyemna_machine.ini").graph()
        self.assertTrue(g.pins["lcec.0.0.cia-controlword"].sure)
        items = hal_graph.browse_items(g)
        slave = {n: d for n, d in items["Pins"].items() if n.startswith("lcec.0.8.")}
        self.assertEqual(len(slave), 22)                                         # 8 din, 8 din-not, 6 state
        self.assertEqual(sorted(n for n, d in slave.items() if d["used"]),
                         ["lcec.0.8.din-0", "lcec.0.8.din-1", "lcec.0.8.din-2"])
        self.assertIn("lcec.0.4", items["Components"])                          # the EK1100's state pins
        self.assertTrue(hal_graph.clean_layout({"tree_all": True})["tree_all"])
        self.assertFalse(hal_graph.clean_layout({"tree_all": "yes"})["tree_all"])

    @_needs_machine
    def test_tree_keeps_open_folders(self):
        """The tree made again with other names (a live read) keeps the
        folders that were open (each read closed them)."""
        from PySide6.QtWidgets import QApplication
        from cnc_ui.widgets.hal_browser import HalBrowser
        QApplication.instance() or QApplication([])
        g = HalDocument.open_machine(ROOT / "lyemna_machine.ini").graph()
        browser = HalBrowser()
        items = hal_graph.browse_items(g)
        browser.set_data(items, False)

        from cnc_ui.widgets import hal_browser as hb
        role = hb._ROLE

        def item_of(section, name):
            stack = [browser._tree.topLevelItem(i) for i in range(browser._tree.topLevelItemCount())]
            while stack:
                item = stack.pop()
                if item.data(0, role)[:2] == (section, name):
                    return item
                stack.extend(item.child(i) for i in range(item.childCount()))
            return None

        item_of("Pins", "").setExpanded(True)
        item_of("Pins", "lcec").setExpanded(True)
        more = dict(items, Pins=dict(items["Pins"], **{"esp1.in-00": {"type": "bit", "dir": "out", "used": True}}))
        browser.set_data(more, True)                              # other names: made again
        self.assertIsNotNone(item_of("Pins", "esp1"))
        self.assertTrue(item_of("Pins", "").isExpanded())
        self.assertTrue(item_of("Pins", "lcec").isExpanded())
        self.assertFalse(item_of("Signals", "").isExpanded())

    def test_self_wired_node_splits(self):
        """A node wired to itself (esp1's button to its LED) is drawn split,
        its outputs card left of its inputs card, so its wires run straight
        across; joined by hand it stays whole (layout "whole", kept by
        clean_layout), split again it is no longer kept whole."""
        from PySide6.QtWidgets import QApplication
        from cnc_ui.widgets.hal_node_canvas import HalNodeCanvas
        QApplication.instance() or QApplication([])
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "self_wired.hal"
        path.write_text("loadusr -Wn esp1 python3 esp32_io.py --name esp1 --port /dev/ttyACM0\n"
                        "net button esp1.in-00 => esp1.out-00\n", encoding="utf-8")
        doc = HalDocument.open_file(path)
        self.assertEqual(hal_graph.self_wired(doc.graph()), {"esp1"})
        # A node that had a place: its outputs card there, inputs to its right.
        canvas = HalNodeCanvas()
        canvas.set_graph(doc.graph(), hal_graph.clean_layout({"positions": {"esp1": [100.0, 50.0]}}))
        self.assertTrue(canvas.is_split("esp1"))
        out_rect = canvas._geometry["esp1" + hal_graph.SPLIT_OUT][0]
        in_rect = canvas._geometry["esp1" + hal_graph.SPLIT_IN][0]
        self.assertEqual((out_rect.x(), out_rect.y()), (100.0, 50.0))
        self.assertGreater(in_rect.x(), out_rect.right())
        canvas.join_node("esp1")
        self.assertFalse(canvas.is_split("esp1"))
        layout = hal_graph.clean_layout(canvas.layout())
        self.assertEqual(layout["whole"], ["esp1"])
        canvas.set_graph(doc.graph(), layout)
        self.assertFalse(canvas.is_split("esp1"))                 # stays whole
        canvas.split_node("esp1")
        self.assertTrue(canvas.is_split("esp1"))
        self.assertEqual(canvas.layout()["whole"], [])
        canvas.set_auto_split(False)                              # the toggle off leaves it split
        self.assertTrue(canvas.is_split("esp1"))
        canvas.deleteLater()

    def test_esp32_standard_signals(self):
        """esp32_io.hal gives every pin one signal: esp1-in-NN ... read
        it, esp1-out-NN / esp1-led-* are Input nodes (sets 0); the push
        button example joins them, and its toggle then writes
        esp1-out-01 (a plain signal, no problem)."""
        with tempfile.TemporaryDirectory() as tmp:
            g = HalDocument.open_machine(sim_with_push_button(tmp)).graph()
        for name in ["esp1-in-%02d" % i for i in range(10)] + ["esp1-touch-0", "esp1-adc-3", "esp1-boot",
                                                                  "esp1-connected"]:
            self.assertIn(name, g.signals)
        inputs = {n for n, x in g.nodes.items() if x.kind == "input" and n.startswith("sig:esp1-")}
        self.assertIn("sig:esp1-out-02", inputs)
        self.assertIn("sig:esp1-led-blue", inputs)
        self.assertNotIn("sig:esp1-out-01", inputs)               # the toggle writes it
        self.assertEqual(sorted(g.signals["esp1-out-01"].pins), ["esp-toggle.out", "esp1.out-01"])
        self.assertEqual([p for p in g.problems if "esp" in p.target or "esp" in p.text], [])

    def test_standard_signal_names_on_connect(self):
        """A file made on its own uses the machine's signal names: an add-on
        shows the machine's signals on its nodes' pins and joins them (an
        Input node becomes the signal's sets, a component's pin is added,
        the board's pin is never netted again; a signal the machine writes
        is refused); a complete file names its new signals the same way."""
        with tempfile.TemporaryDirectory() as tmp:
            sim = sim_with_push_button(tmp)
            ctx = hal_graph.machine_context(sim)
            ini = hal_graph.read_ini(sim)
            doc = HalDocument.new_file(Path(tmp) / "mine.hal", ini, context=ctx)
            doc.show_pins(["esp1.out-02", "esp1.in-02"])
            g = doc.graph()
            self.assertEqual(g.pins["esp1.out-01"].signal, "esp1-out-01")
            self.assertIn("esp1.in-02", g.machine_pins)
            node = doc.add_signal_node("input", "bit")
            with self.assertRaises(HalEditError):
                doc.connect(node, "esp1.out-01")                     # the push button's toggle writes it
            self.assertEqual(doc.connect(node, "esp1.out-02"), "esp1-out-02")
            self.assertEqual(doc.signal_for("esp1.in-02"), "esp1-in-02")   # a Lamp: no line needed
            gate = doc.add_component("not")
            self.assertEqual(doc.connect("esp1.in-03", gate + ".in"), "esp1-in-03")
            self.assertEqual(doc.connect(gate + ".out", "esp1.out-03"), "esp1-out-03")
            with self.assertRaises(HalEditError):
                doc.disconnect("esp1.out-05")                        # not in this file
            g = doc.graph()
            self.assertEqual(g.problems, [])
            self.assertEqual([n for n, x in g.nodes.items() if x.kind == "input"], ["sig:esp1-out-02"])
            lines = [line for line in doc.files[0].lines if line and not line.startswith("#")]
            self.assertIn("sets esp1-out-02 0", lines)
            self.assertIn("net esp1-in-03 not.0.in", lines)
            self.assertIn("net esp1-out-03 not.0.out", lines)
            self.assertFalse(any("esp1.out-0" in line or "esp1.in-0" in line for line in lines))
            # A complete file: its own nets, with the same names.
            full = HalDocument.new_file(Path(tmp) / "full.hal", ini, context=ctx, complete=True)
            full.show_pins(["esp1.out-02", "esp1.in-04"])
            self.assertEqual(full.connect(full.add_signal_node("input", "bit"), "esp1.out-02"), "esp1-out-02")
            self.assertEqual(full.signal_for("esp1.in-04"), "esp1-in-04")
            lines = full.files[0].lines
            self.assertIn("net esp1-out-02 esp1.out-02", lines)
            self.assertIn("net esp1-in-04 esp1.in-04", lines)

    def test_live_value_is_not_a_setp(self):
        """A live read gives pins their running value apart from the file's
        setp: they stay unused (the Pins list can hide them)."""
        doc = HalDocument.open_file(ROOT / "esp32_io.hal")
        live = {"full": True, "pins": {"esp1.in-03-not": ("bit", "OUT", "TRUE", None),
                                       "esp1.in-00": ("bit", "OUT", "TRUE", "esp1-in-00")}, "signals": {}}
        doc.set_live(live)
        doc.show_pins(["esp1.in-03-not"])                         # shown from the HAL tree
        g = doc.graph()
        pin = g.pins["esp1.in-03-not"]
        self.assertEqual((pin.value, pin.live), (None, "TRUE"))
        used = {c[0]: c[4] for c in hal_graph.node_pin_choices(g, "esp1", live)}
        self.assertFalse(used["esp1.in-03-not"])
        self.assertTrue(used["esp1.in-00"])

    @_needs_machine
    def test_the_switch(self):
        from PySide6.QtWidgets import QApplication
        from cnc_ui.widgets.hal_browser import HalBrowser
        QApplication.instance() or QApplication([])
        g = HalDocument.open_machine(ROOT / "lyemna_machine.ini").graph()
        browser = HalBrowser()
        browser.set_data(hal_graph.browse_items(g), False)
        used = len(browser._names("Pins"))
        browser.set_show_all(True)
        self.assertGreater(len(browser._names("Pins")), used + 100)
        browser._current = ("Pins", "lcec.0.8", True)
        self.assertEqual(len(browser._branch_pins("Pins", "lcec.0.8")), 22)
        browser.set_show_all(False)
        self.assertEqual(len(browser._branch_pins("Pins", "lcec.0.8")), 3)
        # A tap opens a branch and a second closes it; its icon follows.
        top = browser._tree.topLevelItem(1)
        self.assertFalse(top.isExpanded())
        before = top.icon(0).cacheKey()
        browser._toggle_branch(top)
        self.assertTrue(top.isExpanded())
        self.assertNotEqual(top.icon(0).cacheKey(), before)
        browser._toggle_branch(top)
        self.assertFalse(top.isExpanded())
        # A branch that is a node (cia402.0) shows its icon, not the folder;
        # a branch that isn't one (cia402) keeps the folder.
        self.assertIn("cia402.0", browser._node_info)
        self.assertNotIn("cia402", browser._node_info)
        from cnc_ui.widgets import hal_browser as hb
        folder = browser._branch_icon(False).cacheKey()
        node_item = cia_item = None
        stack = [browser._tree.topLevelItem(i) for i in range(browser._tree.topLevelItemCount())]
        while stack:
            item = stack.pop()
            data = item.data(0, hb._ROLE)
            if data == ("Pins", "cia402.0", True):
                node_item = item
            elif data == ("Pins", "cia402", True):
                cia_item = item
            stack.extend(item.child(i) for i in range(item.childCount()))
        self.assertNotEqual(node_item.icon(0).cacheKey(), folder)
        self.assertEqual(cia_item.icon(0).cacheKey(), folder)
        browser._tree.grab()
        browser.deleteLater()


class SnapshotTest(unittest.TestCase):
    def test_halcmd_output(self):
        from cnc_ui.linuxcnc_bridge import parse_hal_snapshot
        pins = ("and2 bit IN FALSE and2.0.in0 <== estop\n"
                "motmod float OUT 1.5 joint.0.motor-pos-cmd ==> x-cmd\n"
                "garbage line\n"
                "halui bit I/O TRUE halui.x\n")
        sigs = "bit FALSE estop\nfloat 1.5 x-cmd\nnope\n"
        snap = parse_hal_snapshot(pins, sigs)
        self.assertEqual(snap["pins"]["and2.0.in0"], ("bit", "in", "FALSE", "estop"))
        self.assertEqual(snap["pins"]["joint.0.motor-pos-cmd"], ("float", "out", "1.5", "x-cmd"))
        self.assertEqual(snap["pins"]["halui.x"], ("bit", "io", "TRUE", None))
        self.assertEqual(snap["signals"], {"estop": "FALSE", "x-cmd": "1.5"})
        self.assertEqual(snap["owners"]["and2.0.in0"], "and2")

    def test_halcmd_extras(self):
        from cnc_ui.linuxcnc_bridge import parse_hal_extras
        params = "and2 s32 RO 120 and2.0.time\nmotmod float RW 0.5 joint.0.backlash\njunk\n"
        comps = ("Loaded HAL Components:\nID      Type  Name    PID   State\n"
                 "    10  RT    and2          ready\n    12  User  halui   4321 ready\n")
        functs = ("Exported Functions:\nOwner   CodeAddr  Arg       FP   Users  Name\n"
                  " 00010  7f00a0c0  7f00b0d0  NO       1   and2.0\n")
        threads = ("Realtime Threads:\n     Period  FP     Name               (     Time, Max-Time )\n"
                   "     999849  YES          servo-thread (    11587,    33465 )\n"
                   "                  1 motion-command-handler\n                  2 and2.0\n")
        extra = parse_hal_extras(params, comps, functs, threads)
        self.assertEqual(extra["params"]["joint.0.backlash"], ("float", "rw", "0.5"))
        self.assertEqual(extra["param_owners"]["and2.0.time"], "and2")
        self.assertEqual(extra["comps"], {"and2": ("RT", "ready"), "halui": ("User", "ready")})
        self.assertEqual(extra["functs"], {"and2.0": 1})
        self.assertEqual(extra["threads"], {"servo-thread": (999849, ["motion-command-handler", "and2.0"])})


class LiveValuesTest(unittest.TestCase):
    """Live values on the canvas: a wire whose value changes animates for a
    while, values show, Monitor nodes follow a signal; the graph's cached
    picture is kept (a full repaint is 40-75 ms on the Pi)."""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def _canvas(self):
        from cnc_ui.widgets import hal_node_canvas as hc
        canvas = hc.HalNodeCanvas()
        canvas.resize(900, 700)
        canvas.set_graph(_doc().graph())
        canvas.grab()                               # paints: the picture is cached
        self.addCleanup(canvas.deleteLater)
        return hc, canvas

    def test_a_changing_value_animates_its_wire_then_stops(self):
        hc, canvas = self._canvas()
        canvas.set_live_values({"armed": "FALSE", "fb": "0.5"})
        self.assertEqual(canvas.flowing(), set())   # the first read is no change
        picture = canvas._static
        self.assertIsNotNone(picture)
        canvas.set_live_values({"armed": "FALSE", "fb": "0.75"})
        self.assertEqual(canvas.flowing(), {"fb"})
        self.assertTrue(canvas._flow_timer.isActive())
        self.assertIs(canvas._static, picture)      # live updates keep the graph's picture
        canvas.set_live_values({"armed": "TRUE", "fb": "0.75"})
        self.assertEqual(canvas.flowing(), {"fb", "armed"})
        canvas.grab()                                # the live layer paints over the picture
        self.assertIs(canvas._static, picture)
        # Once still for _FLOW_S, nothing moves and the timer stops.
        for sig in canvas._changed_at:
            canvas._changed_at[sig] -= hc._FLOW_S + 1
        canvas._flow_tick()
        self.assertEqual(canvas.flowing(), set())
        self.assertFalse(canvas._flow_timer.isActive())
        # A real change of the graph (zoom, edit) paints it again, and the
        # Grid / Map buttons (toggled(bool) -> update) still do.
        canvas.zoom_by(1.25)
        self.assertIsNone(canvas._static)
        canvas.grab()
        canvas._grid_btn.toggle()
        self.assertIsNone(canvas._static)
        # Signals not in the graph, and the same text again, change nothing.
        self.assertEqual(canvas._feed({"other": "1", "fb": "0.75"}), set())

    def test_values_beside_the_pin_names(self):
        # With a running HAL the cards keep room for the values beside the
        # pin names from the start (they never grow under the operator's
        # eyes); the values themselves don't resize anything.
        hc, canvas = self._canvas()
        before = canvas._geometry["and2.0"][0].width()
        canvas.set_value_room(True)
        wider = canvas._geometry["and2.0"][0].width()
        self.assertGreater(wider, before)
        canvas.set_live_values({"armed": "TRUE", "estop": "FALSE"})
        self.assertEqual(canvas._geometry["and2.0"][0].width(), wider)
        self.assertFalse(canvas.grab().isNull())
        self.assertTrue(canvas._value_boxes)        # drawn once, then copied
        canvas.set_values({}, "sim")                # Live values off
        self.assertEqual(canvas._live, {})
        canvas.set_value_room(False)
        self.assertEqual(canvas._geometry["and2.0"][0].width(), before)

    def test_siggen_loads_with_num_chan(self):
        # siggen takes num_chan=, not count= (HAL refuses that): the page
        # reads it and writes it so.
        doc = _doc("loadrt siggen num_chan=2\naddf siggen.0.update servo-thread\n")
        self.assertIn("siggen.1", doc.graph().nodes)
        doc = _doc("# empty\n")
        doc.add_component("siggen")
        self.assertIn("loadrt siggen num_chan=1", doc.files[0].lines)
        doc.add_component("siggen")
        self.assertIn("loadrt siggen num_chan=2", doc.files[0].lines)
        self.assertEqual(hal_graph.count_word("and2"), "count")

    def test_a_file_on_its_own_shows_only_its_nodes_live(self):
        # The running HAL fills in only what unread files (Tcl, LIB:) make;
        # a file opened on its own isn't surrounded by the whole machine.
        live = {"pins": {"siggen.0.sine": ("float", "out", "1.5", "demo-wave"),
                         "motion.servo.last-period": ("u32", "out", "5", "servo-period"),
                         "joint.0.pos-fb": ("float", "out", "0", "j0-pos")},
                "signals": {"demo-wave": "1.5", "servo-period": "5", "j0-pos": "0"}}
        doc = HalDocument.open_file(str(ROOT / "examples" / "hal" / "live_demo" / "live_demo.hal"))
        doc.set_live(live)
        graph = doc.graph()
        self.assertEqual(sorted(graph.nodes), ["abs.0", "siggen.0", "toggle.0"])
        self.assertNotIn("servo-period", graph.signals)
        self.assertEqual(graph.signals["demo-wave"].value, "1.5")       # its own signals: live
        files = [HalFile("", "LIB:basic_sim.tcl", "halfile", note="LinuxCNC library file, not read"),
                 HalFile("/tmp/a.hal", "a.hal", "halfile", _HAL.splitlines())]
        machine = build_graph(files, live=live)
        self.assertIn("servo-period", machine.signals)                   # the sim: filled in
        self.assertTrue(machine.signals["servo-period"].live_only)

    def test_live_demo_example_reads_clean(self):
        doc = HalDocument.open_file(str(ROOT / "examples" / "hal" / "live_demo" / "live_demo.hal"))
        graph = doc.graph()
        self.assertEqual(sorted(graph.nodes), ["abs.0", "siggen.0", "toggle.0"])
        self.assertEqual([p.text for p in graph.problems if p.level == "error"], [])
        self.assertEqual(graph.signals["demo-wave"].type, "float")

    def test_monitor_node(self):
        from PySide6.QtCore import QPointF
        hc, canvas = self._canvas()
        canvas.add_monitor("fb", QPointF(400, 300))
        self.assertEqual(canvas.layout()["monitors"], [{"x": 408.0, "y": 288.0, "signal": "fb"}])  # snapped
        self.assertEqual(canvas.selected(), ("monitor", "0"))
        for value in ("1", "2", "2", "3"):
            canvas.set_live_values({"fb": value})
        self.assertEqual(list(canvas._history["fb"]), [1.0, 2.0, 2.0, 3.0])
        image = canvas.grab()
        self.assertFalse(image.isNull())
        self.assertEqual(canvas._monitor_at(QPointF(450, 350)), 0)
        self.assertIsNone(canvas._monitor_at(QPointF(10, 10)))
        canvas.add_monitor("not-a-signal")
        self.assertEqual(len(canvas.layout()["monitors"]), 1)
        canvas._delete_selected()                   # Delete on the selected monitor
        self.assertEqual(canvas.layout()["monitors"], [])

    def test_monitors_in_the_layout_file_are_checked(self):
        layout = hal_graph.clean_layout({"monitors": [
            {"x": 1, "y": 2, "signal": "fb"}, {"x": "a", "y": 2, "signal": "fb"},
            {"x": 1, "y": 2, "signal": "bad name;"}, "junk", {"x": float("inf"), "y": 0, "signal": "fb"}]
            + [{"x": 0, "y": 0, "signal": "s"}] * 100})
        self.assertEqual(layout["monitors"][0], {"x": 1.0, "y": 2.0, "signal": "fb"})
        self.assertEqual(len(layout["monitors"]), hal_graph.MAX_MONITORS - 4)   # the first 50 read, 4 bad
        self.assertEqual(hal_graph.clean_layout({})["monitors"], [])

    def test_fast_reads_format_and_simulated_mode(self):
        from cnc_ui import linuxcnc_bridge as lb
        self.assertEqual(lb.format_hal_value(1, True), "TRUE")
        self.assertEqual(lb.format_hal_value(1, 0), "FALSE")
        self.assertEqual(lb.format_hal_value(2, -0.41437551234), "-0.4143755")
        self.assertEqual(lb.format_hal_value(3, -12.0), "-12")
        self.assertEqual(lb.format_hal_value(4, 7), "7")
        self.assertEqual(lb.format_hal_value(2, "x"), "?")
        bridge = lb.LinuxCNCBridge.__new__(lb.LinuxCNCBridge)
        bridge._simulated = True
        self.assertIsNone(bridge.read_hal_signals())


class PageTest(unittest.TestCase):

    """The page and canvas on a copy of the sim config (the layout file is
    written next to the ini)."""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_select_several_and_group_them(self):
        from PySide6.QtCore import QPointF
        from cnc_ui.widgets import hal_node_canvas as hc
        from cnc_ui.widgets import node_canvas as nc      # the generic canvas asks the title

        canvas = hc.HalNodeCanvas()
        canvas.resize(900, 700)
        canvas.set_graph(_doc().graph())
        self.addCleanup(setattr, nc, "ask_text", nc.ask_text)
        nc.ask_text = lambda *_a, **_k: "Safety chain"
        canvas.select("node", "and2.0")
        canvas._multi |= {"inv-a", "iocontrol.0"}
        canvas.group_selection()
        group = canvas.layout()["groups"][0]
        self.assertEqual(group["title"], "Safety chain")
        self.assertEqual(sorted(canvas._group_members(0)["nodes"]), ["and2.0", "inv-a", "iocontrol.0"])
        # Dragging the title moves the nodes in it.
        before = list(canvas.layout()["positions"]["inv-a"])
        press = canvas._group_members(0)
        canvas._press = {"what": "group", "index": 0, "start": press, "from": QPointF(0, 0),
                         "pan": QPointF(), "moved": True}
        canvas._zoom = 1.0

        class _E:
            def position(self):
                return QPointF(50, 30)
        canvas.mouseMoveEvent(_E())
        # Snapped: the group's corner lands on the grid, its nodes move the same.
        group = canvas.layout()["groups"][0]
        step = (group["x"] - press["self"][0], group["y"] - press["self"][1])
        self.assertEqual((group["x"] % 24, group["y"] % 24), (0, 0))
        self.assertEqual(canvas.layout()["positions"]["inv-a"], [before[0] + step[0], before[1] + step[1]])
        canvas._snap_btn.setChecked(False)
        canvas.mouseMoveEvent(_E())
        self.assertEqual(canvas.layout()["positions"]["inv-a"], [before[0] + 50, before[1] + 30])
        canvas._press = None
        canvas.set_group_color(0, 3)
        canvas.select_group_nodes(0)
        self.assertEqual(canvas.selected_nodes(), ["and2.0", "inv-a", "iocontrol.0"])
        canvas.select("node", "and2.1")
        self.assertEqual(canvas.selected_nodes(), ["and2.1"])
        canvas.select_all()
        self.assertEqual(len(canvas.selected_nodes()), len(canvas._graph.nodes))
        canvas._layout["groups"] = []
        canvas.arrange_in_groups()
        self.assertTrue(canvas.layout()["groups"])
        canvas.grab()
        canvas.deleteLater()

    def test_rerouters(self):
        from PySide6.QtCore import QPointF
        from cnc_ui.widgets import hal_node_canvas as hc

        canvas = hc.HalNodeCanvas()
        canvas.resize(900, 700)
        canvas.set_graph(_doc().graph())
        joined = []
        canvas.joinRequested.connect(lambda pin, sig: joined.append((pin, sig)))
        plain = len(canvas._routes())
        source = canvas._pin_point("iocontrol.0.user-enable-out")
        canvas.add_reroute("estop", QPointF(source.x() + 200, source.y()))
        # A trunk to the rerouter, then a branch to each of the two readers.
        routes = [(s, r) for s, r, _p in canvas._routes() if s == "estop"]
        self.assertEqual(routes, [("estop", None), ("estop", "and2.0.in0"), ("estop", "inv-a.in")])
        self.assertEqual(len(canvas._routes()), plain + 1)
        # A point between the source and the first one goes before it.
        canvas.add_reroute("estop", QPointF(source.x() + 100, source.y()))
        xs = [x for x, _y in canvas.layout()["reroutes"]["estop"]]
        self.assertEqual(xs, sorted(xs))
        self.assertEqual(canvas.selected(), ("reroute", "estop#0"))
        # The rerouter under the finger, and a wire dropped on it joins.
        hub = canvas._to_px(QPointF(*canvas.layout()["reroutes"]["estop"][1]))
        self.assertEqual(canvas._reroute_at(hub), ("estop", 1))
        start = canvas._to_px(canvas._pin_point("and2.1.in0"))
        canvas._press = {"what": "pin", "name": "and2.1.in0", "from": start, "pan": QPointF(), "moved": True}

        class _E:
            def position(self):
                return hub
        canvas.mouseReleaseEvent(_E())
        self.assertEqual(joined, [("and2.1.in0", "estop")])
        self.assertEqual(canvas._wire_at(hub)[0] if canvas._wire_at(hub) else "estop", "estop")
        canvas.remove_reroute("estop", 0)
        canvas.remove_reroute("estop", 0)
        self.assertNotIn("estop", canvas.layout()["reroutes"])
        canvas.grab()
        canvas.deleteLater()

    def test_run_without_linuxcnc_and_hal_commands(self):
        """Run: the toggle example runs on the page (Press flips the lamp,
        the values reach the canvas as live ones), the file isn't touched;
        HAL commands puts the halcmd lines in the tooltips."""
        from PySide6.QtCore import QObject, Signal
        from cnc_ui import interface_config
        from cnc_ui.widgets import hal_nodes_page as hp
        from cnc_ui.widgets.hal_node_canvas import HalNodeCanvas

        saved = []
        self.addCleanup(setattr, interface_config, "save_hal_commands", interface_config.save_hal_commands)
        self.addCleanup(setattr, interface_config, "load_hal_commands", interface_config.load_hal_commands)
        interface_config.save_hal_commands = saved.append
        interface_config.load_hal_commands = lambda: False
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("lyemna_sim.ini", "lyemna_sim_restore.hal", "pendant.hal",
                         "pendant_joints_sim.hal", "lyemna_postgui.hal"):
                shutil.copy(ROOT / name, tmp)
            shutil.copy(ROOT / "examples" / "hal" / "toggle_demo" / "toggle_demo.hal", tmp)

            class Bridge(QObject):
                halSnapshotRead = Signal(object)
                halCommandDone = Signal(str, bool)
                halFileLoaded = Signal(str, bool)
                ini_path = Path(tmp) / "lyemna_sim.ini"

                def request_hal_snapshot(self, full=False):
                    self.halSnapshotRead.emit(None)

            canvas = HalNodeCanvas()
            canvas.resize(900, 700)
            page = hp.HalNodesPage()
            page.bind(Bridge(), canvas)
            page.open_file(Path(tmp) / "toggle_demo.hal")
            before = (Path(tmp) / "toggle_demo.hal").read_text(encoding="utf-8")
            page._run_btn.setChecked(True)
            page._toggle_run()
            self.assertTrue(page.running())
            self.assertEqual(page._run_btn.text(), "■ Stop")
            self.assertEqual(canvas._value_source, "run")
            canvas.select("node", "sig:button")
            texts = [page._sel_buttons.itemAt(i).widget().text() for i in range(page._sel_buttons.count())]
            self.assertEqual(texts[:3], ["Press", "Set 1", "Set 0"])
            page.press_input("sig:button.value" if "sig:button.value" in page._doc.graph().pins
                             else next(iter(page._doc.graph().nodes["sig:button"].pins.values())).name)
            for _ in range(10):
                page._run_step()
            self.assertEqual(canvas._live.get("lamp"), "1")             # the toggle flipped
            self.assertEqual(canvas._live.get("button"), "0")           # Press let go
            self.assertIn("lamp", canvas._numbers)
            # A double tap's value goes to the run, not the file.
            pin = next(iter(page._doc.graph().nodes["sig:button"].pins.values())).name
            page._value_edited(pin, "1")
            self.assertEqual(page._doc.changed_files(), [])
            # Set 1 stays at 1 (Press is the one that lets go), and the
            # Input card shows the run's value, not the file's "sets 0".
            page._run_input(pin, "1")
            for _ in range(10):
                page._run_step()
            self.assertEqual(canvas._live.get("button"), "1")
            self.assertEqual(canvas._io_label(page._doc.graph().pins[pin]), "bit")
            canvas.grab()
            # Another tab stops the run.
            page.open_machine()
            self.assertFalse(page.running())
            self.assertEqual(page._run_btn.text(), "▶ Run")
            self.assertEqual((Path(tmp) / "toggle_demo.hal").read_text(encoding="utf-8"), before)

            # HAL commands: the selection buttons' tooltips, saved as a setting.
            page.open_file(Path(tmp) / "toggle_demo.hal")
            page._commands_btn.setChecked(True)
            page._toggle_commands()
            self.assertEqual(saved, [True])
            canvas.select("pin", "toggle.0.in")
            tips = {page._sel_buttons.itemAt(i).widget().text(): page._sel_buttons.itemAt(i).widget().toolTip()
                    for i in range(page._sel_buttons.count())}
            self.assertEqual(tips["Disconnect"], "halcmd:\nunlinkp toggle.0.in")
            self.assertIsNotNone(canvas._command_hint)
            page._commands_btn.setChecked(False)
            page._toggle_commands()
            self.assertIsNone(canvas._command_hint)
            canvas.deleteLater()

    def test_run_presses_ui_buttons(self):
        """A graph's Input wired to halui.program.run presses Play in Run
        (simulation without LinuxCNC only); the library's UI buttons add
        such halui pins."""
        from PySide6.QtCore import QObject, Signal
        from cnc_ui import interface_config
        from cnc_ui.widgets import hal_nodes_page as hp
        from cnc_ui.widgets.hal_node_canvas import HalNodeCanvas

        self.addCleanup(setattr, interface_config, "load_hal_commands", interface_config.load_hal_commands)
        interface_config.load_hal_commands = lambda: False
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("lyemna_sim.ini", "lyemna_sim_restore.hal", "pendant.hal",
                         "pendant_joints_sim.hal", "lyemna_postgui.hal"):
                shutil.copy(ROOT / name, tmp)
            shutil.copy(ROOT / "examples" / "hal" / "play_button" / "play_button.hal", tmp)

            class Bridge(QObject):
                halSnapshotRead = Signal(object)
                halCommandDone = Signal(str, bool)
                halFileLoaded = Signal(str, bool)
                ini_path = Path(tmp) / "lyemna_sim.ini"
                is_simulated = True

                def request_hal_snapshot(self, full=False):
                    self.halSnapshotRead.emit(None)

            canvas = HalNodeCanvas()
            canvas.resize(900, 700)
            page = hp.HalNodesPage()
            bridge = Bridge()
            page.bind(bridge, canvas)
            pressed = []
            page.set_ui_actions({"play": lambda: pressed.append("play"), "stop": lambda: pressed.append("stop")})
            page.open_file(Path(tmp) / "play_button.hal")
            page._run_btn.setChecked(True)
            page._toggle_run()
            start = next(iter(page._doc.graph().nodes["sig:start"].pins.values())).name
            for _ in range(3):
                page._run_step()
            self.assertEqual(pressed, [])
            page.press_input(start)
            for _ in range(10):
                page._run_step()
            self.assertEqual(pressed, ["play"])                         # once per press
            self.assertIn("halui.program.run", page._run_label.text())
            page.press_input(start)
            for _ in range(10):
                page._run_step()
            self.assertEqual(pressed, ["play", "play"])
            # On a machine (not the simulation) the real halui does it.
            bridge.is_simulated = False
            page.press_input(start)
            for _ in range(10):
                page._run_step()
            self.assertEqual(pressed, ["play", "play"])
            page._stop_run()

            # Library › UI buttons: a halui pin added where it is dropped.
            page._categories.setCurrentRow(3)
            items = [page._items.item(i).data(hp.Qt.UserRole) for i in range(page._items.count())]
            self.assertIn(("halui", "halui.program.stop"), items)
            canvas.nodeDropped.emit("halui", "halui.program.stop", 400.0, 300.0)
            self.assertIn("halui.program.stop", page._doc.graph().pins)
            self.assertEqual(hal_graph.decode_dropped_node(hal_graph.encode_dropped_node(
                "halui", "halui.program.stop")), ("halui", "halui.program.stop"))
            self.assertIsNone(hal_graph.decode_dropped_node(hal_graph.encode_dropped_node(
                "halui", "halui.machine.is-on")))
            canvas.deleteLater()

    def test_run_a_file_while_linuxcnc_runs(self):
        """Run simulates a file that isn't loaded in the running HAL (the
        traffic light example) even while LinuxCNC runs; a file whose
        components are in the running HAL is refused (Live shows them)."""
        from PySide6.QtCore import QObject, Signal
        from cnc_ui.widgets import hal_nodes_page as hp
        from cnc_ui.widgets.hal_node_canvas import HalNodeCanvas

        class Bridge(QObject):
            halSnapshotRead = Signal(object)
            halCommandDone = Signal(str, bool)
            halFileLoaded = Signal(str, bool)
            ini_path = ROOT / "lyemna_sim.ini"

            def request_hal_snapshot(self, full=False):
                pass

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "traffic_light.hal"
            shutil.copy(ROOT / "examples" / "hal" / "traffic_light" / "traffic_light.hal", path)
            bridge = Bridge()
            bridge.ini_path = Path(tmp) / "lyemna_sim.ini"
            shutil.copy(ROOT / "lyemna_sim.ini", bridge.ini_path)
            canvas = HalNodeCanvas()
            page = hp.HalNodesPage()
            page.bind(bridge, canvas)
            page.open_file(path)
            # LinuxCNC runs, with only the machine's pins.
            page._doc.set_live({"pins": {"motion.probe-input": ("bit", "IN", "FALSE", None)}, "signals": {}})
            page.start_run()
            self.assertTrue(page.running())
            for _ in range(3):
                page._run_step()
            self.assertEqual(canvas.live_value("tl-red"), "1")
            page._stop_run()
            # The traffic light loaded in the running HAL: Live shows it.
            page._doc.set_live({"pins": {"siggen.0.reset": ("bit", "IN", "FALSE", "tl-stop")}, "signals": {}})
            page.start_run()
            self.assertFalse(page.running())
            canvas.deleteLater()

    def test_input_node_on_the_running_hal(self):
        """An Input node whose signal is in the running HAL gets Press /
        Set 1 / Set 0, sent as halcmd sets (esp32_io.hal's esp1-out-02,
        a test board's LED); not when the signal isn't there."""
        from PySide6.QtCore import QObject, Signal
        from cnc_ui.widgets import hal_nodes_page as hp
        from cnc_ui.widgets.hal_node_canvas import HalNodeCanvas

        class Bridge(QObject):
            halSnapshotRead = Signal(object)
            halCommandDone = Signal(str, bool)
            halFileLoaded = Signal(str, bool)

            def __init__(self):
                super().__init__()
                self.sent = []

            def request_hal_snapshot(self, full=False):
                pass

            def run_hal_command(self, text):
                self.sent.append(text)

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "esp32_io.hal"
            shutil.copy(ROOT / "esp32_io.hal", path)
            bridge = Bridge()
            bridge.ini_path = Path(tmp) / "lyemna_sim.ini"
            shutil.copy(ROOT / "lyemna_sim.ini", bridge.ini_path)
            canvas = HalNodeCanvas()
            page = hp.HalNodesPage()
            page.bind(bridge, canvas)
            page.open_file(path)
            node = page._doc.graph().nodes["sig:esp1-out-02"]
            self.assertIsNone(page._live_signal(node))             # no running HAL
            page._doc.set_live({"full": True, "pins": {"esp1.out-02": ("bit", "IN", "FALSE", "esp1-out-02")},
                                "signals": {"esp1-out-02": "FALSE"}})
            node = page._doc.graph().nodes["sig:esp1-out-02"]
            self.assertEqual(page._live_signal(node), "esp1-out-02")
            canvas.select("node", "sig:esp1-out-02")
            texts = [b.text() for b in page.selection_panel.findChildren(hp.QPushButton)]
            self.assertIn("Set 1", texts)
            page.browser._armed = True                             # "Allow changes" was answered
            page._set_live("esp1-out-02", "1")
            page._set_live("esp1-out-02; rm", "1")                 # not a signal name: refused
            self.assertEqual(bridge.sent, ["sets esp1-out-02 1"])
            canvas.deleteLater()

    def test_container_ports_for_lamps_pins_and_moved_panels(self):
        """Signals a Monitor / Lamp watches leave a container through a
        port (wired inside to the Outputs panel); a pin can be made a port
        from its menu; the Inputs / Outputs panels keep where they were
        dragged (saved in the layout)."""
        from PySide6.QtCore import QPointF
        from cnc_ui.widgets.hal_node_canvas import HalNodeCanvas
        doc = HalDocument.open_file(ROOT / "examples" / "hal" / "traffic_light" / "traffic_light.hal")
        graph = doc.graph()
        members = {"siggen.0", "siggen.1", "not.0", "and2.0", "wcomp.0", "wcomp.1", "wcomp.2"}
        _ins, outs = hal_graph.container_ports(graph, members)
        self.assertEqual(outs, [])                                   # nothing outside reads them
        _ins, outs = hal_graph.container_ports(graph, members, watched={"tl-red"})
        self.assertEqual([p[1] for p in outs], ["tl-red"])
        canvas = HalNodeCanvas()
        canvas.set_graph(graph, hal_graph.clean_layout({}))
        for sig, color in (("tl-red", "red"), ("tl-green", "green")):
            canvas.add_monitor(sig, QPointF(900, 0), lamp=color)
        box = canvas.make_container(sorted(members), title="Traffic light", emit=False)
        ins, outs = canvas.container_ports(box)
        self.assertEqual(([p[1] for p in ins], [p[1] for p in outs]), (["tl-stop"], ["tl-green", "tl-red"]))
        # The Lamp's wire starts on the container's port, seen from outside.
        card = hal_graph.container_card(box)
        self.assertEqual(canvas._copies("wcomp.0.out")[0][0], canvas._geometry[card][1]["s:tl-red"])
        # A pin made a port, and back.
        self.assertFalse(canvas.is_container_port("wcomp.2.out"))
        canvas.toggle_container_port("wcomp.2.out")
        self.assertIn("p:wcomp.2.out", [p[0] for p in canvas.container_ports(box)[1]])
        canvas.toggle_container_port("wcomp.2.out")
        self.assertNotIn("p:wcomp.2.out", [p[0] for p in canvas.container_ports(box)[1]])
        # Inside: wires from the inside pins to the Outputs panel; the
        # panel goes where it is put, and the layout keeps it.
        canvas.enter_container(box)
        self.assertEqual({sig for sig, _r, _p in canvas._panel_routes()}, {"tl-red", "tl-green"})
        canvas._containers()[box]["out_pos"] = [700.0, 420.0]
        canvas._measure()
        self.assertEqual(canvas._geometry[hal_graph.PORTS_OUT][0].topLeft(), QPointF(700.0, 420.0))
        kept = hal_graph.clean_layout(canvas.layout())["containers"][box]
        self.assertEqual(kept["out_pos"], [700.0, 420.0])
        self.assertNotIn("in_pos", kept)
        bad = hal_graph.clean_layout({"containers": [{"title": "C", "nodes": ["wcomp.0"],
                                                      "in_pos": ["x", 1], "out_pos": [float("nan"), 0]}]})
        self.assertNotIn("in_pos", bad["containers"][0])
        self.assertNotIn("out_pos", bad["containers"][0])
        canvas.deleteLater()

    def test_drag_a_pin_onto_a_port_panel(self):
        """Inside a container, a wire from a node's pin dropped on the
        Outputs (or Inputs) panel makes that pin a container port, wired
        to the panel (an unwired pin gets a signal); outside, the port
        connects; its menu moves, disconnects and removes it."""
        from PySide6.QtCore import QObject, QPoint, Qt, Signal
        from PySide6.QtTest import QTest
        from cnc_ui.widgets import hal_nodes_page as hp
        from cnc_ui.widgets.hal_node_canvas import HalNodeCanvas

        class Bridge(QObject):
            halSnapshotRead = Signal(object)
            halCommandDone = Signal(str, bool)
            halFileLoaded = Signal(str, bool)

            def request_hal_snapshot(self, full=False):
                pass

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "traffic_light.hal"
            shutil.copy(ROOT / "examples" / "hal" / "traffic_light" / "traffic_light.hal", path)
            bridge = Bridge()
            bridge.ini_path = Path(tmp) / "lyemna_sim.ini"
            shutil.copy(ROOT / "lyemna_sim.ini", bridge.ini_path)
            canvas = HalNodeCanvas()
            canvas.resize(1200, 700)
            page = hp.HalNodesPage()
            page.bind(bridge, canvas)
            page.open_file(path)
            # A refused edit would open a dialog and wait: fail instead.
            warn = mock.patch.object(hp, "show_warning", side_effect=AssertionError("warning shown"))
            warn.start()
            self.addCleanup(warn.stop)
            box = canvas.make_container(["wcomp.0", "wcomp.1", "wcomp.2"], title="T", emit=False)
            canvas.enter_container(box)
            canvas.setAttribute(Qt.WA_DontShowOnScreen)
            canvas.show()

            def px(point):
                p = canvas._to_px(point)
                return QPoint(round(p.x()), round(p.y()))

            def drag(start, end):
                QTest.mousePress(canvas, Qt.LeftButton, Qt.NoModifier, start)
                QTest.mouseMove(canvas, QPoint((start.x() + end.x()) // 2, (start.y() + end.y()) // 2))
                QTest.mouseMove(canvas, end)
                QTest.mouseRelease(canvas, Qt.LeftButton, Qt.NoModifier, end)

            def to_panel(pin, card):
                drag(px(canvas._copies(pin)[0][0]), px(canvas._geometry[card][0].center()))

            to_panel("wcomp.2.over", hal_graph.PORTS_OUT)
            to_panel("wcomp.1.max", hal_graph.PORTS_IN)
            graph = page._doc.graph()
            # Both unwired: each on a signal of its own now, wired to its dot.
            self.assertEqual(graph.signals["wcomp-2-over"].pins, ["wcomp.2.over"])
            self.assertEqual(graph.signals["wcomp-1-max"].pins, ["wcomp.1.max"])
            self.assertIn("p:wcomp.2.over", [p[0] for p in canvas.container_ports(box)[1]])
            self.assertIn("p:wcomp.1.max", [p[0] for p in canvas.container_ports(box)[0]])
            self.assertEqual(canvas._containers()[box]["ports"], ["wcomp.2.over", "wcomp.1.max"])
            panel = {sig for sig, _r, _path in canvas._panel_routes()}
            self.assertTrue({"wcomp-2-over", "wcomp-1-max"} <= panel)
            self.assertFalse(canvas.add_container_port("wcomp.2.over"))       # already one

            # Move it on the Outputs panel (saved as the container's order).
            outputs = [p[0] for p in canvas.container_ports(box)[1]]
            canvas.move_container_port(box, "p:wcomp.2.over", 0)
            self.assertEqual([p[0] for p in canvas.container_ports(box)[1]][0], "p:wcomp.2.over")
            self.assertEqual(len(canvas.container_ports(box)[1]), len(outputs))
            order = hal_graph.clean_layout(canvas.layout())["containers"][box]["order"]
            self.assertEqual(order[0], "p:wcomp.2.over")
            self.assertIn("p:wcomp.1.max", order)
            self.assertTrue(canvas._port_dot_at(px(canvas._geometry[hal_graph.PORTS_OUT][1]["p:wcomp.2.over"])))

            # Outside, the ports wire to nodes there: the port's own
            # signal gives way to the one it joins.
            canvas.leave_container()
            node = page._doc.add_signal_node("output", "bit", "over-flag")      # an Output node
            page._refresh()
            page._connect("wcomp.2.over", node)
            graph = page._doc.graph()
            self.assertEqual(graph.pins["wcomp.2.over"].signal, "over-flag")
            self.assertNotIn("wcomp-2-over", graph.signals)
            page._connect("siggen.0.sawtooth", "wcomp.1.max")
            self.assertEqual(page._doc.graph().pins["wcomp.1.max"].signal, "tl-time")
            self.assertNotIn("wcomp-1-max", page._doc.graph().signals)
            self.assertIn("s:tl-time", [p[0] for p in canvas.container_ports(box)[0]])
            # Disconnect, then Remove port.
            page._action("disconnect", "wcomp.1.max")
            self.assertIsNone(page._doc.graph().pins["wcomp.1.max"].signal)
            canvas.remove_container_port(box, "p:wcomp.1.max")
            self.assertNotIn("p:wcomp.1.max", [p[0] for p in canvas.container_ports(box)[0]])
            canvas.deleteLater()

    def test_lamp_nodes(self):
        """A Monitor shown as a Lamp: its colour is kept in the layout (an
        unknown one dropped), it is smaller than a value card, and Show as
        turns it back into one."""
        from PySide6.QtCore import QPointF
        from cnc_ui.widgets.hal_node_canvas import HalNodeCanvas
        layout = hal_graph.clean_layout({"monitors": [
            {"x": 1, "y": 2, "signal": "tl-red", "lamp": "red"},
            {"x": 1, "y": 2, "signal": "tl-red", "lamp": "pink"}]})
        self.assertEqual(layout["monitors"][0]["lamp"], "red")
        self.assertNotIn("lamp", layout["monitors"][1])
        doc = HalDocument.open_file(ROOT / "examples" / "hal" / "traffic_light" / "traffic_light.hal")
        canvas = HalNodeCanvas()
        canvas.set_graph(doc.graph(), hal_graph.clean_layout({}))
        canvas.add_monitor("tl-green", QPointF(0, 0), lamp="green")
        canvas.add_monitor("tl-green", QPointF(0, 0), lamp="pink")          # refused
        monitors = canvas.layout()["monitors"]
        self.assertEqual([m.get("lamp") for m in monitors], ["green"])
        lamp_rect = canvas._monitor_rect(monitors[0])
        canvas.set_monitor_lamp(0, None)
        self.assertNotIn("lamp", monitors[0])
        self.assertLess(lamp_rect.width(), canvas._monitor_rect(monitors[0]).width())
        canvas.set_monitor_lamp(0, "yellow")
        self.assertEqual(monitors[0]["lamp"], "yellow")
        canvas.deleteLater()

    def test_graph_tab_close_button_outlives_add_tab(self):
        """A tab's ✕ stays alive after add_tab returns: a parentless one was
        deleted with its Python wrapper, and the bar's size hint then read
        the deleted button (the controller crashed at startup with the HAL
        editor on)."""
        import gc
        from cnc_ui.widgets.hal_graph_tabs import HalGraphTabs
        tabs = HalGraphTabs()
        tabs.add_tab("a.hal")
        tabs.add_tab("b.hal")
        gc.collect()
        self.assertTrue(tabs.sizeHint().isValid())
        self.assertEqual(tabs.close_button(1).text(), "✕")

    def test_graph_tabs(self):
        """One tab per open graph: opening one that is open switches to it,
        " *" marks unsaved changes, ✕ closes (asking first when unsaved),
        and each tab keeps its document and view."""
        from PySide6.QtCore import QObject, QPointF, Signal
        from cnc_ui.widgets import hal_nodes_page as hp
        from cnc_ui.widgets.hal_graph_tabs import UNSAVED_MARK
        from cnc_ui.widgets.hal_node_canvas import HalNodeCanvas

        with tempfile.TemporaryDirectory() as tmp:
            for name in ("lyemna_sim.ini", "lyemna_sim_restore.hal", "pendant.hal",
                         "pendant_joints_sim.hal", "lyemna_postgui.hal"):
                shutil.copy(ROOT / name, tmp)
            shutil.copy(ROOT / "examples" / "hal" / "level_check" / "level_check.hal", tmp)

            class Bridge(QObject):
                halSnapshotRead = Signal(object)
                halCommandDone = Signal(str, bool)
                halFileLoaded = Signal(str, bool)
                ini_path = Path(tmp) / "lyemna_sim.ini"

                def request_hal_snapshot(self, full=False):
                    self.halSnapshotRead.emit(None)

            answers = []
            self.addCleanup(setattr, hp, "ask_confirm", hp.ask_confirm)
            hp.ask_confirm = lambda *_a, **_k: answers.pop(0)
            canvas = HalNodeCanvas()
            canvas.resize(900, 700)
            page = hp.HalNodesPage()
            page.bind(Bridge(), canvas)
            tabs = page.graph_tabs
            self.assertEqual((tabs.count(), tabs.tab_text(0)), (1, "Machine HAL"))
            machine = page._doc

            page.open_file(Path(tmp) / "level_check.hal")
            self.assertEqual([tabs.tab_text(i) for i in range(2)], ["Machine HAL", "level_check.hal"])
            self.assertEqual(tabs.current_index(), 1)
            self.assertIn("wcomp.0", canvas._geometry)
            self.assertNotIn("joint.0", canvas._geometry)
            canvas.addComponentRequested.emit("and2", 10.0, 20.0)       # and2.1 (level_check has and2.0)
            self.assertTrue(tabs.tab_text(1).endswith(UNSAVED_MARK))
            canvas._zoom, canvas._pan = 0.7, QPointF(12.0, 34.0)

            # Back to the machine: its own graph; then the file again, as left.
            tabs.currentChanged.emit(0)
            self.assertIs(page._doc, machine)
            self.assertIn("joint.0", canvas._geometry)
            self.assertEqual(tabs.tab_text(0), "Machine HAL")
            page.open_file(Path(tmp) / "level_check.hal")               # open already: its tab
            self.assertEqual(tabs.count(), 2)
            self.assertEqual(tabs.current_index(), 1)
            self.assertIn("and2.1", page._doc.graph().nodes)
            self.assertEqual((canvas._zoom, canvas._pan), (0.7, QPointF(12.0, 34.0)))
            self.assertEqual(page.unsaved(), ["level_check.hal"])

            # ✕ on an unsaved tab: Keep leaves it; Close drops it.
            answers.append(False)
            tabs.close_button(1).click()
            self.assertEqual(tabs.count(), 2)
            answers.append(True)
            tabs.close_button(1).click()
            self.assertEqual((tabs.count(), tabs.current_index()), (1, 0))
            self.assertIs(page._doc, machine)
            self.assertTrue(page.confirm_leave())                       # nothing unsaved now
            # Closing the last tab opens the machine HAL again.
            page.close_tab(0)
            self.assertEqual((tabs.count(), tabs.tab_text(0)), (1, "Machine HAL"))
            self.assertIsNot(page._doc, machine)
            canvas.deleteLater()

    def test_page_edits_through_the_canvas(self):
        from PySide6.QtCore import QObject, Signal
        from cnc_ui.widgets import hal_nodes_page as hp
        from cnc_ui.widgets.hal_node_canvas import HalNodeCanvas

        with tempfile.TemporaryDirectory() as tmp:
            for name in ("lyemna_sim.ini", "lyemna_sim_restore.hal", "pendant.hal",
                         "pendant_joints_sim.hal", "lyemna_postgui.hal"):
                shutil.copy(ROOT / name, tmp)

            class Bridge(QObject):
                halSnapshotRead = Signal(object)
                halCommandDone = Signal(str, bool)
                halFileLoaded = Signal(str, bool)
                ini_path = Path(tmp) / "lyemna_sim.ini"

                def request_hal_snapshot(self, full=False):
                    self.halSnapshotRead.emit(None)

            warnings = []
            self.addCleanup(setattr, hp, "show_warning", hp.show_warning)
            hp.show_warning = lambda _parent, _title, text: warnings.append(text)
            canvas = HalNodeCanvas()
            canvas.resize(900, 700)
            page = hp.HalNodesPage()
            page.bind(Bridge(), canvas)
            self.assertIn("joint.0", canvas._geometry)
            canvas.addComponentRequested.emit("and2", 10.0, 20.0)
            self.assertEqual(canvas.selected(), ("node", "and2.0"))
            self.assertEqual(canvas.layout()["positions"]["and2.0"], [10.0, 20.0])
            canvas.connectRequested.emit("and2.0.in0", "and2.0.out")       # same node: refused
            self.assertEqual(len(warnings), 1)
            canvas.addSignalNodeRequested.emit("output", "bit", 300.0, 20.0)
            canvas.connectRequested.emit("and2.0.out", "sig:output-bit")
            self.assertEqual(page._doc.graph().pins["and2.0.out"].signal, "output-bit")
            self.assertTrue(page._save_btn.isEnabled())
            layouts = hp.load_layouts(Path(tmp) / hp.LAYOUT_FILE)
            self.assertEqual(layouts["machine"]["outputs"], ["output-bit"])
            # Load HAL file as container: its nodes in one, Inputs / Outputs outside.
            page.load_container(ROOT / "examples" / "hal" / "level_check" / "level_check.hal")
            boxes = hp.load_layouts(Path(tmp) / hp.LAYOUT_FILE)["machine"]["containers"]
            self.assertEqual(boxes[-1]["title"], "level_check")
            self.assertNotIn("sig:level", boxes[-1]["nodes"])
            self.assertEqual(canvas.selected(), ("container", str(len(boxes) - 1)))
            self.assertIn("sig:level", canvas._geometry)
            page.undo()
            # The HAL tree (from the files here): add a pin nothing connects.
            page._tabs.setCurrentWidget(page.browser)
            page._fill_browser()
            self.assertIn("joint.0", "".join(page.browser._items["Pins"]))
            page._show_pins(["motion.digital-out-05"])
            self.assertIn("motion.digital-out-05", page._doc.graph().pins)
            self.assertEqual(hp.load_layouts(Path(tmp) / hp.LAYOUT_FILE)["machine"]["extra_pins"],
                             ["motion.digital-out-05"])
            page.browser._current = ("Pins", "motion.digital-out-05", False)
            page.browser._watch_current()
            self.assertEqual(hp.load_layouts(Path(tmp) / hp.LAYOUT_FILE)["machine"]["watch"],
                             ["Pins:motion.digital-out-05"])
            # The canvas paints without fonts or a screen.
            canvas.grab()
            canvas.auto_arrange()
            canvas.fit()
            # Snap: a drag lands the grabbed corner on the grid; off, it is free.
            from PySide6.QtCore import QPointF
            from cnc_ui.widgets.hal_node_canvas import _GRID
            moved = canvas._snap_delta((10.0, 50.0), QPointF(5.0, -3.0))
            self.assertEqual((10.0 + moved.x(), 50.0 + moved.y()), (24.0, 48.0))
            self.assertEqual((5 * _GRID + canvas._snap_delta((5 * _GRID, 0.0), QPointF(13.0, 0)).x()) % _GRID, 0)
            canvas._snap_btn.setChecked(False)
            self.assertEqual(canvas._snap_delta((10.0, 50.0), QPointF(5.0, -3.0)), QPointF(5.0, -3.0))
            canvas.zoom_by(0.2)
            canvas.grab()
            canvas._grid_btn.setChecked(False)          # no grid drawn
            canvas.grab()
            # A wire running backwards loops round both nodes, never behind them.
            from PySide6.QtCore import QRectF
            a, b = QRectF(500, 40, 250, 150), QRectF(0, 0, 300, 250)      # writer right of reader
            points = canvas._wire_points(QPointF(750, 90), QPointF(0, 110), 1, -1, (a, b))
            self.assertEqual(len(points), 6)
            for p1, p2 in zip(points[1:-2], points[2:-1]):
                seg = QRectF(p1, p2).normalized().adjusted(-0.5, -0.5, 0.5, 0.5)
                self.assertFalse(seg.intersects(a.adjusted(1, 1, -1, -1)) or seg.intersects(b.adjusted(1, 1, -1, -1)))
            self.assertEqual(len(canvas._wire_points(QPointF(0, 0), QPointF(400, 0), 1, -1, (a, b))), 4)
            # Pin order: move a pin in its column, saved in the layout.
            node = next(n for n, nd in canvas._graph.nodes.items()
                        if len(canvas._sides(nd)[0]) >= 3)
            inputs = [p.name for p in canvas._sides(canvas._graph.nodes[node])[0]]
            self.assertTrue(canvas.move_pin(inputs[0], 2))
            moved = [p.name for p in canvas._sides(canvas._graph.nodes[node])[0]]
            self.assertEqual(moved[:3], [inputs[1], inputs[2], inputs[0]])
            self.assertEqual(canvas.pin_index(inputs[0]), 2)
            point = canvas._pin_point(inputs[0])
            self.assertEqual(canvas._pin_label_at(QPointF(point.x() + 30, point.y())), inputs[0])
            self.assertFalse(canvas.move_pin(inputs[0], 2))
            canvas.order_pins_by_wires(node)
            self.assertEqual(sorted(canvas.layout()["pin_order"][node]),
                             sorted(p.short for p in canvas._graph.nodes[node].pins.values()))
            canvas.reset_pin_order(node)
            self.assertNotIn(node, canvas.layout()["pin_order"])
            # Arrange orders every node's pins too; a wire back to its own
            # node puts both its pins at the top.
            canvas.auto_arrange()
            self.assertEqual(set(canvas.layout()["pin_order"]), set(canvas._graph.nodes))
            for name, nd in canvas._graph.nodes.items():
                for side in canvas._sides(nd):
                    loops = [i for i, p in enumerate(side) if p.signal is not None and any(
                        canvas._graph.pins[o].node == name and o != p.name
                        for o in canvas._graph.signals[p.signal].pins)]
                    self.assertEqual(loops, list(range(len(loops))), name)
            self.assertEqual(hal_graph.clean_layout({"pin_order": {"a.b": ["in0", "in0", "bad name", 3],
                                                                  "bad name": ["x"], "c": "x"}})["pin_order"],
                             {"a.b": ["in0"]})
            # Split a node into an inputs card and an outputs card, and join it.
            node = next(n for n, nd in canvas._graph.nodes.items()
                        if {p.dir == "out" for p in nd.pins.values()} == {True, False})
            canvas.split_node(node)
            halves = canvas._cards_of(node)
            self.assertEqual(len(halves), 2)
            out_pin = next(p for p in canvas._graph.nodes[node].pins.values() if p.dir == "out")
            out_rect = canvas._geometry[node + hal_graph.SPLIT_OUT][0]
            self.assertEqual(canvas._pin_point(out_pin.name).x(), out_rect.right())
            canvas.select("node", node + hal_graph.SPLIT_OUT)
            self.assertEqual(canvas.selected(), ("node", node))
            canvas.grab()
            canvas.join_node(node)
            self.assertEqual(canvas._cards_of(node), [node])
            canvas.set_auto_split(True)
            self.assertTrue(canvas.layout()["auto_split"])
            canvas.grab()
            canvas.set_auto_split(False)
            self.assertEqual(canvas.layout()["split"], [])
            # Go to: shows the node and selects it; for a pin, the pin and its card.
            pin = next(iter(canvas._graph.pins))
            self.assertTrue(canvas.go_to("pin", pin))
            self.assertEqual(canvas.selected(), ("pin", pin))
            self.assertEqual(canvas.selected_nodes(), [canvas._graph.pins[pin].node])
            self.assertTrue(canvas.go_to("node", canvas._graph.pins[pin].node))
            self.assertEqual(canvas.selected(), ("node", canvas._graph.pins[pin].node))
            self.assertFalse(canvas.go_to("node", "not.there"))
            # Groups / Ungroup: one button, both ways, nodes kept in place.
            canvas.toggle_groups()
            self.assertTrue(canvas.layout()["groups"])
            canvas.grab()
            self.assertEqual(canvas._groups_btn.text(), "Ungroup")
            kept = dict(canvas.layout()["positions"])
            canvas.toggle_groups()
            self.assertEqual(canvas.layout()["groups"], [])
            self.assertEqual(canvas.layout()["positions"], kept)
            canvas.grab()
            self.assertEqual(canvas._groups_btn.text(), "Groups")
            canvas.deleteLater()
            page.deleteLater()


class InstancesAndPinsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_rename_a_signal(self):
        doc = _doc(_HAL.replace("=> iocontrol.0.emc-enable-in", "=> iocontrol.0.emc-enable-in  # armed: chain end"))
        doc.outputs = ["armed"]
        self.assertEqual(doc.rename_signal("armed", "machine-armed"), "machine-armed")
        text = doc.text(0)
        self.assertIn("net machine-armed   and2.0.out => iocontrol.0.emc-enable-in  # armed: chain end", text)
        self.assertEqual(doc.outputs, ["machine-armed"])
        self.assertIn("machine-armed", doc.graph().signals)
        for bad in ("estop", "and2.0.out", "two words", ""):
            with self.assertRaises(HalEditError):
                doc.rename_signal("machine-armed", bad)
        doc.undo()
        self.assertIn("armed", doc.graph().signals)

    def test_take_a_driver_node_off_the_graph(self):
        doc = _doc()
        with self.assertRaises(HalEditError):
            doc.remove_node("iocontrol.0")                           # LinuxCNC makes it
        doc.show_pins(["iocontrol.0.tool-change"])
        self.assertEqual(doc.remove_from_graph("iocontrol.0"), 2)    # its two nets
        g = doc.graph()
        self.assertNotIn("iocontrol.0", g.nodes)
        self.assertEqual(doc.extra, [])
        self.assertIn("and2.0.in0", g.pins)                          # the rest stays
        doc.undo()
        self.assertEqual(doc.graph().pins["and2.0.out"].signal, "armed")

    def test_dropped_pins_are_checked(self):
        import json
        good = json.dumps(["lcec.0.1.din-0", "bad name", 3]).encode()
        self.assertEqual(hal_graph.decode_dropped_pins(good), ["lcec.0.1.din-0"])
        self.assertEqual(hal_graph.decode_dropped_pins(b"{not json"), [])
        self.assertEqual(hal_graph.decode_dropped_pins(b'{"a": 1}'), [])
        self.assertEqual(hal_graph.decode_dropped_pins(b"[" + b'"a",' * 40000 + b'"a"]'), [])

    @_needs_machine
    def test_instance_cards_and_layout(self):
        self.assertEqual(hal_graph.card_node("joint.0 #3"), "joint.0")
        self.assertEqual(hal_graph.instance_number("joint.0 #3"), 3)
        self.assertIsNone(hal_graph.instance_number("joint.0 (in)"))
        g = _doc().graph()
        names = [c for c, _n, _s in hal_graph.cards(g, (), instances={"and2.0": 2})]
        self.assertEqual(names.count("and2.0 #2") + names.count("and2.0 #3"), 2)
        layout = hal_graph.clean_layout({"instances": {"and2.0": 2, "x y": 1, "and2.1": 99},
                                         "hidden_pins": {"and2.1": ["in1", "bad pin"]},
                                         "auto_instances": True})
        self.assertEqual(layout["instances"], {"and2.0": 2})
        self.assertEqual(layout["hidden_pins"], {"and2.1": ["in1"]})
        self.assertTrue(layout["auto_instances"])
        # Groups with instances: every wire between two groups gets a short
        # one inside a group, the hubs (motion...) cloned into the others.
        doc = HalDocument.open_machine(ROOT / "lyemna_machine.ini")
        g = doc.graph()
        sizes = {c: (200, 40 + 22 * len(g.nodes[n].pins))
                 for split in ((), set(g.nodes)) for c, n, _s in hal_graph.cards(g, split)}
        pos, groups = hal_graph.group_layout(g, sizes, instances=True)
        counts = hal_graph.instance_counts(pos)
        self.assertIn("motion", counts)
        self.assertTrue(all(1 <= n <= hal_graph.MAX_INSTANCES for n in counts.values()))
        self.assertEqual(set(pos), {c for c, _n, _s in hal_graph.cards(g, instances=counts)})

    @_needs_machine
    def test_pin_choices(self):
        doc = HalDocument.open_machine(ROOT / "lyemna_machine.ini")
        g = doc.graph()
        node = next(n for n in g.nodes if n.startswith("lcec.0.") and n.count(".") == 2)
        choices = hal_graph.node_pin_choices(g, node)
        names = [c[0] for c in choices]
        self.assertTrue(set(g.nodes[node].pins) <= {p.split(".")[-1] for p in names} | set(g.nodes[node].pins))
        self.assertTrue(any(c[0] not in g.pins for c in choices))       # pins it can have
        self.assertTrue(all(c[4] == (c[0] in g.pins and (g.pins[c[0]].signal is not None
                                                        or g.pins[c[0]].value is not None)) for c in choices))
        self.assertEqual(hal_graph.node_pin_choices(g, "no-such-node"), [])

    def test_canvas_instances_hidden_pins_map_and_info(self):
        from PySide6.QtCore import QPointF
        from cnc_ui.widgets import hal_node_canvas as hc

        canvas = hc.HalNodeCanvas()
        canvas.resize(1000, 700)
        canvas.set_graph(_doc().graph())
        far = canvas.add_instance("iocontrol.0", QPointF(3000, 0))
        self.assertEqual(far, "iocontrol.0 #2")
        self.assertEqual(canvas.selected(), ("node", "iocontrol.0"))
        # Each wire goes to the nearest copy: one near and2.0, put far away.
        canvas.place("and2.0", 3300, 0)
        canvas._measure()
        route = {(s, r): path for s, r, path in canvas._routes()}
        start = route[("estop", "and2.0.in0")].pointAtPercent(0)
        self.assertGreater(start.x(), 2900)                       # from the instance
        start = route[("estop", "inv-a.in")].pointAtPercent(0)
        self.assertLess(start.x(), 2900)                          # from the node itself
        canvas.remove_instance(far)
        self.assertEqual(canvas.instance_count("iocontrol.0"), 0)
        # Its wire goes back to the node's own card, which is selected.
        route = {(s, r): path for s, r, path in canvas._routes()}
        self.assertLess(route[("estop", "and2.0.in0")].pointAtPercent(0).x(), 2900)
        self.assertEqual(canvas.selected(), ("node", "iocontrol.0"))
        self.assertNotIn(far, canvas.layout()["positions"])
        # Hidden pins: an unused one goes, a wired one stays.
        canvas.layout()["hidden_pins"] = {"and2.1": ["in0", "in1"]}
        canvas._measure()
        left, _right = canvas._sides(canvas._graph.nodes["and2.1"])
        self.assertEqual([p.short for p in left], ["in1"])        # in1 has a value (setp)
        # The details box and the map.
        canvas.select("node", "and2.1")
        info = dict(canvas.info_lines())
        self.assertEqual(info["Name"], "and2.1")
        self.assertIn("Hidden", info)
        self.assertIsNotNone(canvas._map_transform())
        canvas._map_jump(canvas._map_rect().center())
        # Only in0 is really off the card (in1 has a value).
        self.assertEqual(canvas.hidden_pins("and2.1"), ["in0"])
        # A tap on a pin's name selects the pin, not its node.
        from PySide6.QtCore import Qt

        class _Tap:
            def __init__(self, p):
                self._p = p

            def position(self):
                return self._p

            def button(self):
                return Qt.LeftButton

            def modifiers(self):
                return Qt.NoModifier
        rect = canvas._geometry["and2.1"][0]
        name = canvas._to_px(QPointF(rect.x() + 30, rect.y() + hc._TITLE_H + hc._ROW_H / 2))
        canvas.mousePressEvent(_Tap(name))
        canvas.mouseReleaseEvent(_Tap(name))
        self.assertEqual(canvas.selected(), ("pin", "and2.1.in1"))
        # A double-tap on a wire renames it.
        asked = []
        canvas.actionRequested.connect(lambda a, n: asked.append((a, n)))
        canvas.fit()
        canvas.grab()                                             # labels and the map drawn
        canvas._zoom = 1.0
        canvas.update()
        canvas.grab()
        sig = next(iter(canvas._label_rects), None)
        if sig is not None:
            self.assertEqual(canvas._signal_label_at(canvas._label_rects[sig].center()), sig)

            class _E:
                def __init__(self, p):
                    self._p = p

                def position(self):
                    return self._p
            canvas.mouseDoubleClickEvent(_E(canvas._to_px(canvas._label_rects[sig].center())))
            self.assertIn(("rename_signal", sig), asked)
        # A double tap on an input pin opens its value field: Enter checks it.
        got = []
        canvas.valueEdited.connect(lambda p, v: got.append((p, v)))
        self.assertFalse(canvas.value_settable("and2.0.out"))
        canvas.edit_value("and2.1.in1")
        editor = canvas._value_editor
        self.assertIsNotNone(editor)
        editor.setText("maybe")
        editor.returnPressed.emit()
        self.assertEqual(got, [])                                 # a bit is 0 or 1: stays open
        self.assertIs(canvas._value_editor, editor)
        editor.setText("true")
        editor.returnPressed.emit()
        self.assertEqual(got, [("and2.1.in1", "1")])
        self.assertIsNone(canvas._value_editor)
        canvas._map_btn.setChecked(False)
        self.assertIsNone(canvas._map_transform())
        canvas.deleteLater()


if __name__ == "__main__":
    unittest.main()
