#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
import logging
import os
import shutil
import sys
import time
from pathlib import Path

# The Raspberry Pi's V3D driver only advertises OpenGL 3.1 / GLSL 1.40, but
# VTK 9 needs a 3.2 core context - without this every shader fails to
# compile ("vtkShaderProgram ... Could not set shader program") and the 3D
# viewport stays blank. V3D handles 3.2 fine in practice, so ask Mesa to
# report it. Must be set before any GL context exists (i.e. before Qt/VTK
# are imported); setdefault so a user-supplied value still wins.
if sys.platform.startswith("linux"):
    os.environ.setdefault("MESA_GL_VERSION_OVERRIDE", "3.2")
    os.environ.setdefault("MESA_GLSL_VERSION_OVERRIDE", "150")
    # The desktop's qt6ct theme plugin prints ~20 "Qt6CTPlatformTheme::
    # palette(...)" debug lines per start through Qt's default category.
    # Qt warnings/errors still show; nothing in this app uses qDebug.
    os.environ.setdefault("QT_LOGGING_RULES", "default.debug=false")

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

# Only the log and the problem explanations here (no Qt widgets, nothing
# of the UI): an error in any UI module is then caught at import and
# explained in the problem window (_load_ui), instead of a traceback in a
# terminal nobody sees.
from cnc_ui import app_log, diagnosis
from cnc_ui.version import APP_VERSION

_DEFAULT_INI = Path(__file__).resolve().parent / "lyemna_sim.ini"

# App-wide default text size (pt). The desktop's Qt theme default (12pt)
# is too large for the sidebar/viewport/top-bar labels and gets elided;
# widgets that set their own font-size in a stylesheet are unaffected.
_UI_FONT_POINT_SIZE = 11


def _ini_path_from_argv(argv):
    """When linuxcnc launches this file as its DISPLAY program (`linuxcnc
    lyemna_sim.ini` with `[DISPLAY]DISPLAY = ./main.py`), it execs us as
    `./main.py -ini <path>` - a session already exists in that case, so the
    bridge should attach to it instead of spawning a second one."""
    if "-ini" in argv:
        idx = argv.index("-ini")
        if idx + 1 < len(argv):
            return argv[idx + 1]
    return None


def _standalone_ini_from_argv(argv):
    """`python3 main.py [config.ini]`: the ini to start linuxcnc with -
    e.g. lyemna_machine.ini for the real machine; the simulator's
    lyemna_sim.ini when none is given."""
    for arg in argv[1:]:
        if arg.lower().endswith(".ini"):
            return Path(arg).resolve()
    # The machine chosen last (the setup wizard, Settings > Machine).
    from cnc_ui.machine_setup import store
    return store.start_ini() or _DEFAULT_INI

def _style_app(app):
    from cnc_ui import ui_density
    from cnc_ui.interface_config import app_stylesheet, apply_palette, hide_spin_buttons

    ui_density.install(app)  # Desktop: small captions kept readable
    hide_spin_buttons(app)  # number fields: no up / down arrows, anywhere
    apply_palette(app)  # interface theme (Settings > Theme)
    app.setStyleSheet(app_stylesheet())  # scrollbar width from Settings > Interface
    # After setStyleSheet, not before: installing an app stylesheet makes
    # buttons fall back to the desktop theme's (qt5ct) per-class font,
    # discarding an app font set earlier.
    font = app.font()
    font.setPointSizeF(_UI_FONT_POINT_SIZE)
    app.setFont(font)


def _show_problem(findings, lines, title, startup):
    """The problem dialog with no main window (LinuxCNC did not start, or
    the screen crashed under it): Help opens a small manual window."""
    app = QApplication.instance()
    try:
        from cnc_ui import ui_density
        from cnc_ui.interface_config import load_layout, load_zoom
        from cnc_ui.widgets.problem_dialog import ProblemDialog

        if app is None:
            ui_density.configure_environment(load_layout(), load_zoom())
            app = QApplication(sys.argv)
        _style_app(app)
        ProblemDialog(None, findings, lines, title=title, startup=startup).exec()
    except Exception:  # noqa: BLE001 - the error is in the window's own code
        logging.getLogger("lyemna.crash").exception("The problem window could not open")
        _plain_problem(app, findings, lines, title)


def _plain_problem(app, findings, lines, title):
    """The last resort, when the controller's own window is broken too:
    Qt's message box only, with the same explanation as plain text."""
    from PySide6.QtWidgets import QMessageBox

    app = app or QApplication.instance() or QApplication(sys.argv)
    box = QMessageBox(QMessageBox.Critical, title, title)
    first = findings[0] if findings else None
    if first is not None:
        text = [first.title, "", first.what, "", first.why, ""] + [f"{n}. {step}" for n, step
                                                               in enumerate(first.fix, 1)]
        if first.where:
            text += ["", f"Where: {first.where}"]
        box.setInformativeText("\n".join(text))
    box.setDetailedText("\n".join(lines[-200:]))
    box.exec()


def _load_ui():
    """Import the UI's modules. A broken one (a typo in any file): log
    it, explain it in the problem window and quit, rather than die with a
    traceback before any window exists."""
    try:
        from cnc_ui import CncMainWindow  # noqa: F401 - imports every UI module
    except Exception:  # noqa: BLE001 - any error at import is a failed start
        _failed_start("The controller's code has an error at import")


def _failed_start(message):
    """Log the current exception and explain it: the controller can't start."""
    logging.getLogger("lyemna.crash").critical(message, exc_info=True)
    lines = app_log.recent_lines()
    findings = list(reversed(diagnosis.diagnose(lines, include_reported=False)))
    app_log.mark_explained()        # the launcher: shown already
    _show_problem(findings, lines, "The controller could not start", True)
    app_log.end_session()           # explained here: no crash window next time
    sys.exit(1)


def _previous_crash():
    """(findings, lines) when the last session ended without closing,
    else None. Read before begin_session, which writes the new marks."""
    if app_log.previous_session_crashed() is None:
        return None
    log_lines = app_log.read_tail(app_log.logs_dir() / app_log.LOG_NAME)
    return diagnosis.previous_session(app_log.last_native_crash(), log_lines)


def _launch(ini):
    """`linuxcnc ini`, watched, again with another ini when the screen
    asked for it before closing (Settings > Machine: Start it now)."""
    from cnc_ui.machine_setup import store

    store.take_switch()                 # a request left by an old session
    while True:
        code = _launch_once(ini)
        ini = store.take_switch()
        if ini is None:
            return code
        os.chdir(ini.parent)


def _launch_once(ini):
    """`linuxcnc ini`, watched (cnc_ui/launcher.py). Its exit code; a
    failed start, or a crash of the screen under it, gets the dialog."""
    from cnc_ui import launcher

    app_log.clear_ui_started()
    app_log.clear_explained()
    # The screen can then ask for another machine (store.request_switch)
    # and close: this loop starts LinuxCNC again with it.
    os.environ["LYEMNA_LAUNCHER"] = "1"
    try:
        code, lines = launcher.run(["linuxcnc", str(ini)], cwd=str(ini.parent))
    except OSError as exc:
        sys.exit(f"linuxcnc could not be started: {exc}")
    if app_log.explained():
        pass                            # the screen showed it already
    elif not app_log.ui_started():
        if code != 0:
            findings = diagnosis.diagnose(lines, include_reported=False)
            _show_problem(findings, lines, "The controller could not start", True)
    else:
        crash = _previous_crash()       # the screen died, LinuxCNC went down with it
        if crash is not None:
            _show_problem(*crash, "The controller closed by itself", False)
            app_log.end_session()       # explained: not again at the next start
    app_log.clear_ui_started()
    app_log.clear_explained()
    return code


def main():
    ini_path = _ini_path_from_argv(sys.argv)
    standalone_ini = None if ini_path else _standalone_ini_from_argv(sys.argv)
    # Run standalone (`python3 main.py`): hand over to `linuxcnc <ini>`
    # instead of spawning it as a child. The ini's DISPLAY is this script,
    # so a spawned linuxcnc would start a second UI window next to ours;
    # exec'ing it means linuxcnc relaunches us once, with -ini, and that is
    # the only window. Without a linuxcnc install, fall through to the
    # bridge's in-process simulation.
    if standalone_ini is not None and standalone_ini != _DEFAULT_INI and not standalone_ini.is_file():
        sys.exit(f"ini file not found: {standalone_ini}")
    if ini_path is None and shutil.which("linuxcnc") and standalone_ini.exists():
        os.chdir(standalone_ini.parent)
        if sys.platform.startswith("linux") and os.environ.get("LYEMNA_NO_LAUNCHER") != "1":
            sys.exit(_launch(standalone_ini))
        os.execvp("linuxcnc", ["linuxcnc", str(standalone_ini)])

    # The log (Settings › Logs), then the last session: ended by a crash?
    app_log.setup()
    crash = _previous_crash()
    app_log.begin_session(APP_VERSION)
    logging.getLogger("lyemna").info("%s %s (%s)", diagnosis.START_MARK, APP_VERSION,
                                     Path(ini_path).name if ini_path else "simulation")
    _load_ui()
    from cnc_ui import CncMainWindow, ui_density
    from cnc_ui.interface_config import load_layout, load_zoom
    from cnc_ui.splash import SplashScreen, load_splash_config

    # Desktop layout (the whole UI at ui_density.SCALE for a mouse) and
    # the operator's zoom (Ctrl + / -): Qt reads the scale when the
    # application is made, so it is set first.
    ui_density.configure_environment(load_layout(), load_zoom())
    app = QApplication(sys.argv)
    _style_app(app)

    # Splash first, so it's up while the main window is built; the main
    # window shows once the splash's [SPLASH] TIME has passed.
    splash_config = load_splash_config(ini_path or _DEFAULT_INI)
    splash = None
    if splash_config.time_s > 0:
        splash = SplashScreen(splash_config)
        splash.show()
        app.processEvents()
    shown_at = time.monotonic()

    try:
        window = CncMainWindow(ini_path=ini_path, spawn_linuxcnc=ini_path is None)
    except Exception:  # noqa: BLE001 - an error while building the window: a failed start
        if splash is not None:
            splash.close()
        _failed_start("The main window could not be built")
    if crash is not None:
        window.set_previous_crash(*crash)

    def show_main_window():
        # Splash first: window.show() connects to LinuxCNC (showEvent), and
        # an error there opens a modal dialog inside show(). Closed after,
        # the stay-on-top splash would hide that dialog until it was
        # answered, and nothing on screen could be tapped.
        if splash is not None:
            splash.close()
        # Maximized from the first frame: shown at its fitted size, the
        # window was resized again once its frame was known, and the 3D
        # view jumped from small to large. (_fit_window_to_layout leaves
        # a maximized window alone.)
        window.showMaximized()

    remaining_ms = 0
    if splash is not None:
        remaining_ms = max(0, int((splash_config.time_s - (time.monotonic() - shown_at)) * 1000))
    QTimer.singleShot(remaining_ms, show_main_window)
    code = app.exec()
    app_log.end_session()   # closed normally (closeEvent did too; a quit without it lands here)
    if window.restart_requested:
        # Restart now (a new zoom), offered only without a LinuxCNC session:
        # the same command again, in this process's place.
        sys.stdout.flush()
        sys.stderr.flush()
        command = [sys.executable] + sys.argv
        if os.name == "nt":
            # Windows' execv doesn't quote arguments with spaces (a path
            # under "Documents and Settings"): start a new process instead.
            import subprocess
            subprocess.Popen(command)  # noqa: S603 - this same app, no shell
        else:
            os.execv(sys.executable, command)
    sys.exit(code)


if __name__ == "__main__":
    main()
