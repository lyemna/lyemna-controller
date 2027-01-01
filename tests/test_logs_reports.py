# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Logs, problem explanations and bug reports (docs/dev/logs-and-reports.md):
the rules, the reports, the private files, the launcher's capture, and the
problem dialog and Settings › Logs page offscreen."""

import logging
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import unquote

# Private folders for everything these tests write (logs, reports, QSettings).
_TMP = tempfile.mkdtemp(prefix="lyemna-logs-test-")
os.environ["LYEMNA_STATE_DIR"] = str(Path(_TMP) / "state")
os.environ["XDG_CONFIG_HOME"] = str(Path(_TMP) / "config")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cnc_ui import app_log, diagnosis, launcher, problem_samples, support  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


class RulesTest(unittest.TestCase):
    def test_each_sample_is_explained(self):
        expected = {"hal": "hal_file", "ethercat": "ethercat_master", "permission": "ethercat_permission",
                    "plugin": "plugin_failed"}
        for name, (_text, _title, lines, _startup) in problem_samples.SAMPLES.items():
            findings = diagnosis.diagnose(lines, include_reported=False)
            self.assertTrue(findings, name)
            self.assertEqual(findings[0].key, expected[name], name)
            first = findings[0]
            self.assertTrue(first.what and first.why and first.fix, name)
            # The marked line is the one that says it.
            self.assertTrue(first.lines and problem_samples.SIMULATED in lines[first.lines[0]], name)

    def test_hal_file_where(self):
        lines = ["Starting LinuxCNC...", "lyemna_machine.hal:12: Pin 'x.y' does not exist"]
        finding = diagnosis.diagnose(lines, include_reported=False)[0]
        self.assertEqual(finding.where, "lyemna_machine.hal, line 12")
        self.assertIn("x.y", finding.what)
        self.assertEqual(finding.lines, [1])

    def test_every_help_heading_is_in_the_manual(self):
        text = (ROOT / "docs" / "user" / diagnosis.TROUBLESHOOTING).read_text(encoding="utf-8")
        headings = {r.help for r in diagnosis.RULES if r.help} | {"Restarting the controller", "Still stuck?"}
        for heading in headings:
            self.assertIn(f"## {heading}\n", text, heading)

    def test_traceback_points_at_the_last_repo_frame(self):
        lines = [
            "2026-01-01 08:00:00 CRITICAL lyemna.crash: Unexpected error: ZeroDivisionError: division by zero",
            "Traceback (most recent call last):",
            '  File "/usr/lib/python3/dist-packages/PySide6/x.py", line 5, in call',
            "    f()",
            f'  File "{ROOT}/cnc_ui/widgets/probe_page.py", line 42, in _on_probe',
            "    depth = 1 / 0",
            "ZeroDivisionError: division by zero",
        ]
        findings = diagnosis.diagnose(lines, include_reported=False)
        self.assertEqual(len(findings), 1, [f.key for f in findings])   # no second "error was logged"
        finding = findings[0]
        self.assertIn("probe_page.py, line 42", finding.where)
        self.assertIn(4, finding.lines)
        self.assertIn(6, finding.lines)

    def test_error_at_import(self):
        lines = [
            "Traceback (most recent call last):",
            f'  File "{ROOT}/main.py", line 122, in _load_ui',
            "    from cnc_ui import CncMainWindow",
            f'  File "{ROOT}/cnc_ui/calculator.py", line 21, in <module>',
            "    brbr",
            "NameError: name 'brbr' is not defined",
        ]
        finding = diagnosis.diagnose(lines, include_reported=False)[0]
        self.assertEqual(finding.key, "code_load_error")
        self.assertIn("cnc_ui/calculator.py", finding.what)
        self.assertEqual(finding.lines, [3, 4, 5])

    def test_ui_errors_at_import_leave_the_problem_window_loadable(self):
        """The packages import no page themselves, so the problem window
        loads even when a page's module is broken."""
        for package in ("cnc_ui/__init__.py", "cnc_ui/widgets/__init__.py"):
            text = (ROOT / package).read_text(encoding="utf-8")
            top = [line for line in text.splitlines() if line.startswith(("from .", "import ."))]
            self.assertEqual(top, [], package)

    def test_native_crash(self):
        dump = ["Fatal Python error: Segmentation fault", "",
                "Current thread 0x0001 (most recent call first):",
                f'  File "{ROOT}/cnc_ui/widgets/viewport3d.py", line 900 in render']
        finding = diagnosis.native_crash(dump)
        self.assertEqual(finding.key, "native_crash")
        self.assertIn("viewport3d.py, line 900", finding.where)
        self.assertEqual(finding.lines, [0, 3])
        self.assertIsNone(diagnosis.native_crash([]))
        self.assertIsNone(diagnosis.native_crash(["no dump here"]))

    def test_native_crash_blames_the_crashing_thread(self):
        # The LinuxCNC PC's report: the CAD Kernel's idle reader threads are
        # listed first, the crash is the main thread's (ui_density).
        dump = ["Fatal Python error: Segmentation fault",
                "Thread 0x00007f2cca5576c0 (most recent call first):",
                f'  File "{ROOT}/plugins/cad_kernel/client.py", line 239 in _read_stderr',
                '  File "/usr/lib/python3.13/threading.py", line 994 in run',
                "Current thread 0x00007f2d1f45f780 (most recent call first):",
                f'  File "{ROOT}/cnc_ui/ui_density.py", line 195 in _floor_stylesheet',
                f'  File "{ROOT}/cnc_ui/widgets/project_bar.py", line 258 in _show_current',
                "Extension modules: shiboken6.Shiboken, PySide6.QtCore (total: 2)"]
        finding = diagnosis.native_crash(dump)
        self.assertIn("ui_density.py, line 195", finding.where)
        self.assertFalse(finding.plugin)
        self.assertEqual(finding.lines, [0, 5])

    def test_previous_session(self):
        log = ["old ERROR lyemna: from before", f"x INFO lyemna: {diagnosis.START_MARK} 1.0",
               "lyemna_machine.hal:3: bad pin"]
        findings, lines = diagnosis.previous_session(["Fatal Python error: Aborted"], log)
        self.assertEqual(findings[0].key, "native_crash")
        hal = next(f for f in findings if f.key == "hal_file")
        self.assertIn("bad pin", lines[hal.lines[0]])          # shifted past the dump
        self.assertNotIn("from before", "\n".join(lines))      # only the last session
        findings, _lines = diagnosis.previous_session([], [f"{diagnosis.START_MARK} 1.0"])
        self.assertEqual(findings[0].key, "not_closed")

    def test_plugin_rules_and_reports(self):
        rule = diagnosis.Rule("plugin:demo:x", r"DEMO-(?P<code>\d+)", "Demo failed", "Code {code}.",
                              "Because.", ("Fix it.",), "A plugin doesn't start", "error", "demo")
        diagnosis.add_rule(rule)
        try:
            finding = diagnosis.diagnose(["hello DEMO-7"], include_reported=False)[0]
            self.assertEqual((finding.title, finding.what, finding.plugin), ("Demo failed", "Code 7.", "demo"))
        finally:
            diagnosis.remove_plugin("demo")
        self.assertFalse(any(f.plugin == "demo" for f in diagnosis.diagnose(["DEMO-7"], include_reported=False)))
        with self.assertRaises(ValueError):
            diagnosis.add_rule(diagnosis.Rule("k", "(", "t", "w", "y", (), "", "error", "demo"))
        with self.assertRaises(ValueError):
            diagnosis.add_rule(diagnosis.Rule("k", "x", "t" * 5000, "w", "y", (), "", "error", "demo"))
        diagnosis.clear_reported()
        diagnosis.report("Sensor lost", "No answer.", "Unplugged.", ["Plug it in."], plugin="demo")
        self.assertEqual(diagnosis.diagnose([])[-1].title, "Sensor lost")
        diagnosis.clear_reported()

    def test_plugin_context_calls(self):
        from cnc_ui.plugins.api import PluginContext
        from cnc_ui.plugins.manifest import parse_manifest

        manifest = parse_manifest('{"id": "demo", "name": "Demo", "version": "1.0.0", "api_version": 1}')
        problems = []
        context = PluginContext(manifest, Path(_TMP), None, {}, problems.append)
        diagnosis.clear_reported()
        context.report_problem("Sensor lost", why="Unplugged.", fix=["Plug it in."])
        self.assertEqual(problems, ["Demo: Sensor lost"])
        self.assertEqual(diagnosis.reported()[0].plugin, "demo")
        context.add_problem_rule(r"DEMO-\d+", "Demo failed", "It failed.", "Because.", ["Fix."])
        self.assertEqual(diagnosis.diagnose(["DEMO-1"], include_reported=False)[0].plugin, "demo")
        diagnosis.remove_plugin("demo")
        diagnosis.clear_reported()

    def test_manifest_contact(self):
        from cnc_ui.plugins.manifest import ManifestError, parse_manifest

        base = '{"id": "abc", "name": "A", "version": "1.0.0", "api_version": 1%s}'
        self.assertEqual(parse_manifest(base % "").contact, "")
        self.assertEqual(parse_manifest(base % ', "contact": "dev@example.com"').contact, "dev@example.com")
        for bad in ('"not an address"', '"a@b.com?bcc=x@y.com"', "3"):
            with self.assertRaises(ManifestError):
                parse_manifest(base % f', "contact": {bad}')


class SupportTest(unittest.TestCase):
    def test_valid_email(self):
        self.assertTrue(support.valid_email(support.DEFAULT_CONTACT))
        for bad in ("", "a b@c.com", "x@y", "a@b.com?cc=c@d.com", "a@b.com\nBcc: x@y.com", None):
            self.assertFalse(support.valid_email(bad), bad)

    def test_contact_for_a_plugin(self):
        finding = diagnosis.Finding("k", "t", "w", "y", [], plugin="demo")
        self.assertEqual(support.contact_for(finding, lambda p: ("dev@example.com", "Demo")),
                         ("dev@example.com", "Demo"))
        to, name = support.contact_for(finding, lambda p: ("", "Demo"))
        self.assertEqual(name, "Lyemna")
        self.assertTrue(support.valid_email(to))

    def test_mailto(self):
        finding = diagnosis.Finding("k", "Bad & odd?", "x" * 5000, "y", [], where="a.hal, line 1")
        url = support.mailto_url("dev@example.com", finding, Path("/r/report.txt"))
        self.assertTrue(url.startswith("mailto:dev@example.com?subject="))
        query = url.split("?", 1)[1]
        self.assertEqual(query.count("&"), 1)       # the title's "&" is encoded
        body = unquote(query.split("&body=", 1)[1])
        self.assertLessEqual(len(body), support.MAILTO_BODY_MAX)
        with self.assertRaises(ValueError):
            support.mailto_url("x@y.com?bcc=z@w.com", finding)

    def test_report_file_is_private_and_kept_short(self):
        folder = Path(tempfile.mkdtemp(dir=_TMP))
        text = support.report_text([diagnosis.Finding("k", "T", "W", "Y", [], where="here")],
                                   [f"line {n}" for n in range(1000)], info=["System: test"])
        self.assertIn("1. T", text)
        self.assertIn("line 999", text)
        self.assertNotIn("line 599\n", text)        # the last REPORT_LOG_LINES only
        for n in range(support.MAX_REPORTS + 3):
            with mock.patch.object(support.time, "strftime", return_value=f"lyemna-report-{n:04d}.txt"):
                path = support.save_report(text, folder)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(len(list(folder.glob("lyemna-report-*.txt"))), support.MAX_REPORTS)

    def test_contact_setting(self):
        from PySide6.QtCore import QSettings

        settings = QSettings(str(Path(_TMP) / "contact.ini"), QSettings.IniFormat)
        self.assertEqual(support.load_contact(settings), support.DEFAULT_CONTACT)
        support.save_contact(" dealer@example.com ", settings)
        self.assertEqual(support.load_contact(settings), "dealer@example.com")
        with self.assertRaises(ValueError):
            support.save_contact("nope", settings)


class AppLogTest(unittest.TestCase):
    def test_state_folder_is_private(self):
        self.assertEqual(stat.S_IMODE(app_log.state_dir().stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(app_log.logs_dir().stat().st_mode), 0o700)

    def test_session_marker(self):
        app_log.end_session()
        self.assertIsNone(app_log.previous_session_crashed())
        app_log.begin_session("1.0")
        self.assertIsNone(app_log.previous_session_crashed())      # this process is alive
        marker = app_log.state_dir() / app_log.SESSION_FILE
        self.assertEqual(stat.S_IMODE(marker.stat().st_mode), 0o600)
        marker.write_text('{"pid": 999999999, "started": "then", "version": "0.9"}')
        self.assertEqual(app_log.previous_session_crashed()["version"], "0.9")
        app_log.end_session()
        self.assertIsNone(app_log.previous_session_crashed())

    def test_ui_started_marker(self):
        app_log.clear_ui_started()
        self.assertFalse(app_log.ui_started())
        app_log.mark_ui_started()
        self.assertTrue(app_log.ui_started())
        app_log.clear_ui_started()

    def test_recent_lines_split_tracebacks(self):
        handler = app_log._RecentHandler()
        handler.setFormatter(logging.Formatter(app_log.FORMAT))
        log = logging.getLogger("lyemna.test-recent")
        log.addHandler(handler)
        log.propagate = False
        try:
            try:
                raise ValueError("boom")
            except ValueError:
                log.error("it failed", exc_info=True)
        finally:
            log.removeHandler(handler)
        lines = app_log.recent_lines(logging.ERROR)
        self.assertIn("Traceback (most recent call last):", lines)
        self.assertEqual(lines[-1], "ValueError: boom")

    def test_excepthook_logs_and_calls_back(self):
        seen = []
        old_hook, old_thread = sys.excepthook, __import__("threading").excepthook
        try:
            hook = app_log.install_excepthook(seen.append)
            with self.assertLogs("lyemna.crash", "CRITICAL"):
                try:
                    raise KeyError("lost")
                except KeyError:
                    hook(*sys.exc_info())
        finally:
            sys.excepthook = old_hook
            __import__("threading").excepthook = old_thread
        self.assertIn("KeyError: 'lost'", seen[0])


class LauncherTest(unittest.TestCase):
    def test_capture_lines(self):
        capture = launcher.Capture()
        capture.feed(b"\x1b[31mred\x1b[0m line\r\nhalf")
        capture.feed(b" done\r\nlast")
        self.assertEqual(capture.finish(), ["red line", "half done", "last"])

    @unittest.skipUnless(sys.platform.startswith("linux"), "pty")
    def test_run_on_a_pty(self):
        code, lines = launcher.run(["sh", "-c", "tty -s && echo TTY; echo 'x.hal:3: bad' >&2; exit 4"],
                                   echo=False)
        self.assertEqual(code, 4)
        self.assertEqual(lines, ["TTY", "x.hal:3: bad"])
        log = app_log.logs_dir() / app_log.STARTUP_LOG
        self.assertEqual(stat.S_IMODE(log.stat().st_mode), 0o600)


class DialogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_problem_dialog(self):
        from cnc_ui.widgets.problem_dialog import ProblemDialog

        _t, title, lines, startup = problem_samples.SAMPLES["hal"]
        findings = diagnosis.diagnose(lines, include_reported=False)
        findings.append(diagnosis.Finding("other", "Other", "w", "y", ["f"]))
        helped = []
        dialog = ProblemDialog(None, findings, lines, title=title, startup=startup, open_help=helped.append)
        self.assertEqual(len(dialog.chips), 2)
        selections = dialog.log.extraSelections()
        self.assertEqual(len(selections), 1)
        self.assertIn("does not exist", selections[0].cursor.block().text())
        dialog.show_finding(1)
        self.assertTrue(dialog.chips[1].isChecked())
        dialog.show_finding(0)
        dialog._help()
        self.assertEqual(helped, ["The machine won't start: a HAL file"])
        with mock.patch("cnc_ui.widgets.problem_dialog.QDesktopServices.openUrl", return_value=True) as opened:
            self.assertTrue(dialog.send_report())
        url = opened.call_args[0][0].toString()
        self.assertTrue(url.startswith("mailto:"))
        self.assertTrue(dialog._report_path.is_file())
        dialog.deleteLater()

    def test_empty_dialog_still_reports(self):
        from cnc_ui.widgets.problem_dialog import ProblemDialog

        dialog = ProblemDialog(None, [], ["nothing known"])
        self.assertEqual(dialog.current().key, "no_known_problem")
        dialog.deleteLater()

    def test_logs_page(self):
        from cnc_ui.widgets.logs_settings_page import LogsSettingsPage

        page = LogsSettingsPage()
        page.revert()
        self.assertEqual(page.contact.text(), support.load_contact())
        page.contact.setText("not an address")
        self.assertFalse(page.save())
        page.reset_to_defaults()
        self.assertEqual(page.contact.text(), support.DEFAULT_CONTACT)
        self.assertTrue(page.save())
        page.bind(crash_allowed=lambda: (False, "machine on"))
        with mock.patch("cnc_ui.widgets.logs_settings_page.show_error") as refused, \
                mock.patch("faulthandler._sigsegv") as crash:
            page.simulate_crash()
        refused.assert_called_once()
        crash.assert_not_called()
        with mock.patch("cnc_ui.widgets.logs_settings_page.ProblemDialog.exec", return_value=0):
            dialog = page.simulate("ethercat")
        self.assertEqual(dialog.current().key, "ethercat_master")
        page.deleteLater()

    def test_settings_has_the_logs_page(self):
        from cnc_ui.widgets.settings_dialog import SettingsDialog

        dialog = SettingsDialog()
        self.assertIn("Logs", dialog._resets)
        self.assertIs(dialog._resets["Logs"][0].__self__, dialog.logs_page)
        dialog.deleteLater()


class MainWindowHandlersTest(unittest.TestCase):
    """The main window's problem handlers on a stub (a whole window can't
    be built offscreen: VTK)."""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def _stub(self):
        from types import SimpleNamespace

        manifest = SimpleNamespace(name="Demo", contact="dev@example.com")
        entry = SimpleNamespace(id="demo", manifest=manifest)
        shown = []
        stub = SimpleNamespace(
            _machine_on=False, _program_running=False, _problem_open=False, _last_error_dialog=0.0,
            plugins=SimpleNamespace(installed=lambda: [entry]),
            report_problems=lambda findings, lines, title=None, startup=False: shown.append((findings, title)))
        return stub, shown

    def test_plugin_contact_and_crash_guard(self):
        from cnc_ui.main_window import CncMainWindow

        stub, _shown = self._stub()
        self.assertEqual(CncMainWindow._plugin_contact(stub, "demo"), ("dev@example.com", "Demo"))
        self.assertEqual(CncMainWindow._plugin_contact(stub, "Demo"), ("dev@example.com", "Demo"))
        self.assertEqual(CncMainWindow._plugin_contact(stub, "other"), ("", "other"))
        self.assertTrue(CncMainWindow._crash_allowed(stub)[0])
        stub._machine_on = True
        self.assertFalse(CncMainWindow._crash_allowed(stub)[0])
        stub._machine_on, stub._program_running = False, True
        self.assertFalse(CncMainWindow._crash_allowed(stub)[0])

    def test_unexpected_errors_one_dialog_at_a_time(self):
        from cnc_ui.main_window import CncMainWindow

        stub, shown = self._stub()
        CncMainWindow._on_unexpected_error(stub, "Traceback ...")
        CncMainWindow._on_unexpected_error(stub, "Traceback ...")     # too soon: logged only
        self.assertEqual(len(shown), 1)
        self.assertEqual(shown[0][1], "Something went wrong")


if __name__ == "__main__":
    unittest.main()
