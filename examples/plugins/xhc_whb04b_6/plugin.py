# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""XHC WHB04B-6 wireless MPG pendant, as a plugin: nothing in the
controller's code or HAL files changes.

While the plugin is enabled it:
- starts LinuxCNC's own pendant driver (xhc-whb04b-6) with halcmd;
- wires it like LinuxCNC's xhc_whb04b_6.hal example (hal_link.py): the
  pendant's display follows the machine, and its jog wheel, axis/step
  knobs and halui buttons drive the machine. Inputs another HAL file
  already uses (the ESP32 pendant's jog and halui pins) are taken over
  while enabled and given back on disable (setting "take_over");
- runs its Safe Z / W-Home / Probe Z / Macro buttons as MDI commands from
  its settings (no [HALUI] MDI_COMMAND needed in the ini), only while no
  program runs - through the controller's MDI, so its zone check applies.

The wiring waits until the machine's HAL has settled: this controller
connects its own pendant HAL files (POSTGUI) after the UI starts, and
taking their pins first would make those fail.

Jogs from the pendant's wheel go straight to LinuxCNC (HAL), like any MPG:
the controller's zone guard doesn't see them. The UI is not a safety
device; keep the E-stop within reach.
"""

import hashlib
import os
import re
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QGridLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from cnc_ui import theme
from cnc_ui.plugins import Plugin

from . import hal_link

try:
    import hal
except ImportError:  # no LinuxCNC on this computer (the Windows simulation)
    hal = None

COMPONENT = "lyemna-xhc"
# Buttons this plugin runs as MDI commands, and their settings. The others
# are handled inside the driver (spindle +/-, spindle direction, abs/rel,
# flood, mist) or by halui (M-Home: home all).
BUTTONS = {
    "safe-z": "safe_z", "w-home": "w_home", "probe-z": "probe_z",
    "macro-1": "macro_1", "macro-2": "macro_2", "macro-5": "macro_5", "macro-6": "macro_6",
    "macro-7": "macro_7", "macro-9": "macro_9", "macro-11": "macro_11", "macro-12": "macro_12",
    "macro-13": "macro_13", "macro-14": "macro_14",
}
# The red RESET key trips the E-stop (machine.estop(), the on-screen
# E-Stop): the driver has no E-stop pin, only a machine on/off toggle on
# this key, and machine off isn't a latched stop. Through the bridge, not a
# HAL link to halui.estop.activate: that input has one writer (the ESP32
# pendant's E-stop), and the rt or2 that could join them is already loaded
# by the machine's HAL. The pendant never releases the E-stop.
ESTOP_BUTTON = "reset"
_POLL_MS = 50
_SETTLE_POLL_S = 1.0
_SETTLE_MAX_S = 60.0
_MAX_MDI = 255


def _kinematics():
    """[KINS]KINEMATICS from the ini LinuxCNC runs (it sets INI_FILE_NAME
    for the display program), or "" when unknown."""
    path = os.environ.get("INI_FILE_NAME")
    if not path:
        return ""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    section = None
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip().upper()
        elif section == "KINS" and re.match(r"KINEMATICS\s*=", line, re.IGNORECASE):
            return line.split("=", 1)[1].strip()
    return ""


def _mdi_setting(value):
    """The MDI line a button runs, or "" (unused). One line, at most 255
    characters, like the plugin API requires."""
    text = str(value or "").strip()
    if "\n" in text or "\r" in text or len(text) > _MAX_MDI:
        return ""
    return text


class _Result(QObject):
    """Carries the wiring thread's outcome back to the UI thread."""

    done = Signal(object)   # dict


class XhcPendantPlugin(Plugin):
    def __init__(self, context):
        super().__init__(context)
        settings = context.settings
        self._take_over = bool(settings.get("take_over", True))
        self._delay_ms = int(max(0.0, min(60.0, float(settings.get("start_delay_s", 5)))) * 1000)
        self._commands = {button: _mdi_setting(settings.get(key)) for button, key in BUTTONS.items()}
        self._linker = None
        self._component = None
        self._thread = None
        self._stopping = threading.Event()
        self._previous = {}
        self._state = {"phase": "waiting", "errors": "", "linked": 0, "taken": 0, "skipped": []}
        self._page_labels = None

        self._result = _Result()
        self._result.done.connect(self._on_wired)
        self._poll = QTimer()
        self._poll.setInterval(_POLL_MS)
        self._poll.timeout.connect(self._poll_buttons)

        if hal is None:
            self._state["phase"] = "no-hal"
            return
        try:
            self._component = hal.component(COMPONENT)
            for button in (*BUTTONS, ESTOP_BUTTON):
                self._component.newpin(button, hal.HAL_BIT, hal.HAL_IN)
            self._component.newpin("program-is-idle", hal.HAL_BIT, hal.HAL_IN)
            self._component.newpin("pendant-connected", hal.HAL_BIT, hal.HAL_IN)
            self._component.ready()
        except Exception as exc:  # hal raises plain RuntimeError / hal.error
            self._state.update(phase="failed", errors=f"HAL component {COMPONENT}: {exc}")
            context.report_problem(self._state["errors"])
            return
        self._start_timer = QTimer()
        self._start_timer.setSingleShot(True)
        self._start_timer.timeout.connect(self._start_wiring)
        self._start_timer.start(self._delay_ms)

    # -- wiring (worker thread) ---------------------------------------------

    def _start_wiring(self):
        self._state["phase"] = "settling"
        self._refresh_page()
        self._linker = hal_link.Linker(
            hal_link.HalCmd(), hal_link.homed_joints(_kinematics()), take_over=self._take_over
        )
        self._thread = threading.Thread(target=self._wire, name="xhc-wiring", daemon=True)
        self._thread.start()

    def _wire(self):
        linker = self._linker
        outcome = {"phase": "connected", "errors": ""}
        try:
            self._wait_for_settled_hal(linker.hal)
            if self._stopping.is_set():
                return
            linker.start_driver()
            outcome["errors"] = linker.connect(COMPONENT, [*BUTTONS, ESTOP_BUTTON])
        except hal_link.HalError as exc:
            outcome = {"phase": "failed", "errors": str(exc)}
        try:
            self._result.done.emit(outcome)
        except RuntimeError:
            pass  # the plugin went away meanwhile

    def _wait_for_settled_hal(self, halcmd):
        """Until the list of signals stops changing (two polls in a row):
        the controller's POSTGUI HAL files are done."""
        previous, waited = None, 0.0
        while not self._stopping.is_set() and waited < _SETTLE_MAX_S:
            current = hashlib.sha256(halcmd("show", "sig").encode()).hexdigest()
            if current == previous:
                return
            previous = current
            self._stopping.wait(_SETTLE_POLL_S)
            waited += _SETTLE_POLL_S

    def _on_wired(self, outcome):
        linker = self._linker
        self._state.update(outcome)
        if linker is not None:
            self._state.update(linked=len(linker.linked), taken=len(linker.taken),
                               skipped=list(linker.skipped))
        if outcome["phase"] == "failed":
            self.context.report_problem(f"pendant not wired: {outcome['errors']}")
        elif outcome["errors"]:
            self.context.log(f"halcmd: {outcome['errors']}")
        if outcome["phase"] == "connected":
            self._poll.start()
        self._refresh_page()

    def reconnect(self):
        """Undo the wiring and do it again (after plugging the dongle in
        late, or changing the HAL)."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._poll.stop()
        if self._linker is not None:
            self._linker.restore()
        if self._component is not None:
            self._delay_ms = 0
            self._start_wiring()

    # -- buttons -> MDI -------------------------------------------------------

    def _poll_buttons(self):
        comp = self._component
        if comp is None:
            return
        try:
            estop = bool(comp[ESTOP_BUTTON])
            idle = bool(comp["program-is-idle"])
            states = {button: bool(comp[button]) for button in BUTTONS}
            connected = bool(comp["pendant-connected"])
        except Exception:  # noqa: BLE001 - the component is gone
            return
        # First, and whatever runs: a program running is when it matters.
        if estop and not self._previous.get(ESTOP_BUTTON, False):
            self._trip_estop()
        states[ESTOP_BUTTON] = estop
        for button, pressed in states.items():
            if button == ESTOP_BUTTON:
                continue
            if pressed and not self._previous.get(button, False):
                self._run_button(button, idle)
        self._previous = states
        if connected != self._state.get("pendant"):
            self._state["pendant"] = connected
            self._refresh_page()

    def _trip_estop(self):
        try:
            self.context.machine.estop()
        except Exception as exc:  # no permission: say so loudly, keep running
            self.context.report_problem(f"Pendant RESET did not trip the E-stop: {exc}")

    def _run_button(self, button, idle):
        command = self._commands.get(button, "")
        if not command:
            return
        if not idle:
            self.context.report_problem(f"{button}: ignored while a program runs.")
            return
        try:
            self.context.machine.mdi(command)
        except Exception as exc:  # permission, length: report, keep running
            self.context.report_problem(f"{button}: {exc}")

    # -- page -----------------------------------------------------------------

    def create_page(self, parent):
        page = QWidget(parent)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(12, 12, 12, 12)
        title = QLabel("XHC WHB04B-6 pendant")
        title.setStyleSheet(f"color: {theme.TEXT_COLOR}; font-size: 16px; font-weight: 700;")
        layout.addWidget(title)
        self._page_labels = {}
        for key in ("pendant", "wiring", "skipped"):
            label = QLabel("")
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            layout.addWidget(label)
            self._page_labels[key] = label

        grid = QGridLayout()
        heading = QLabel("Buttons (MDI, only while no program runs)")
        heading.setStyleSheet(f"color: {theme.TEXT_COLOR}; font-weight: 700;")
        grid.addWidget(heading, 0, 0, 1, 2)
        for row, (button, command) in enumerate(self._commands.items(), start=1):
            name = QLabel(button)
            name.setStyleSheet(f"color: {theme.TEXT_COLOR};")
            value = QLabel(command or "— not used")
            value.setStyleSheet(f"color: {theme.TEXT_STRONG if command else theme.DISABLED_TEXT};"
                                " font-family: monospace;")
            grid.addWidget(name, row, 0)
            grid.addWidget(value, row, 1)
        layout.addLayout(grid)

        again = QPushButton("Reconnect")
        again.setMinimumHeight(40)
        again.setStyleSheet(theme.BUTTON_STYLE)
        again.clicked.connect(self.reconnect)
        layout.addWidget(again, alignment=Qt.AlignLeft)
        layout.addStretch(1)
        self._refresh_page()
        return page

    def _refresh_page(self):
        labels = self._page_labels
        if not labels:
            return
        state = self._state
        try:
            connected = state.get("pendant")
            labels["pendant"].setText(
                "Pendant: " + ("connected" if connected else "not connected (switch it on, check the USB dongle)"
                               if connected is not None else "—"))
            labels["pendant"].setStyleSheet(
                f"color: {theme.STATUS_DOT_ACTIVE if connected else theme.TEXT_COLOR}; font-weight: 600;")
            phase = state["phase"]
            text = {
                "no-hal": "LinuxCNC's HAL is not available on this computer: the pendant can't run here.",
                "waiting": "Waiting for the machine's HAL to start…",
                "settling": "Waiting for the machine's HAL files to finish…",
                "failed": f"Not wired: {state['errors']}",
                "connected": (f"Wired: {state['linked']} display links, {state['taken']} machine inputs"
                              + (" (taken over from other HAL while this plugin is on)" if self._take_over else "")
                              + "."),
            }.get(phase, phase)
            labels["wiring"].setText(text)
            labels["wiring"].setStyleSheet(
                f"color: {theme.STATUS_HIGH if phase == 'failed' else theme.TEXT_COLOR};")
            skipped = state.get("skipped") or []
            labels["skipped"].setText(
                ("Not connected: " + "; ".join(f"{pin} ({why})" for pin, why in skipped)) if skipped else "")
            labels["skipped"].setStyleSheet(f"color: {theme.TEXT_MUTED}; font-size: 11px;")
        except RuntimeError:
            self._page_labels = None  # the page was deleted (UI rebuilt)

    # -- stopping -------------------------------------------------------------

    def deactivate(self):
        """Disable, uninstall or exit: give every pin back, stop the driver
        (if this plugin started it), remove its HAL component."""
        self._stopping.set()
        self._poll.stop()
        if getattr(self, "_start_timer", None) is not None:
            self._start_timer.stop()
        if self._thread is not None:
            self._thread.join(timeout=15)
        if self._linker is not None:
            errors = self._linker.restore()
            if errors:
                self.context.log(f"halcmd while restoring: {errors}")
        if self._component is not None:
            try:
                self._component.exit()
            except Exception:  # noqa: BLE001
                pass
            self._component = None


def create_plugin(context):
    return XhcPendantPlugin(context)
