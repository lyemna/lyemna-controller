# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""ATC page: the rack tool changer - the tool in the spindle, Automatic /
Manual mode and the drawbar / rack / dedust valves by hand. Rack and
change positions are typed in Settings > ATC. Modeled on Probe Basic's ATC
tab.

Tool changes themselves are M6 (subroutines/lyemna_m6.ngc). In a manual
change that routine pauses and sends an ATC event; this page then tells
the operator what to swap and resumes (or aborts) when they're done.
Settings live in AtcSettingsStore, also edited in Settings > ATC. The
rack itself (which pocket holds what) is shown by the viewport's tool rack,
whose loads come through request_load / request_store here.
"""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..qt_util import connect_while
from .. import atc
from ..theme import (
    BORDER,
    BUTTON_STYLE,
    DISABLED_TEXT,
    PLAY_GREEN,
    STATUS_DOT_IDLE,
    STATUS_HIGH,
    TEXT_COLOR,
    TOGGLE_STYLE,
    WIDE_BUTTON_PADDING,
    ACCENT_TEXT,
)
from .icons import icon
from .message_dialog import WARNING, MessageDialog, ask_confirm, ask_text, show_error, show_warning
from .position_dro import PositionDRO

_GROUP_TITLE_STYLE = f"color: {TEXT_COLOR}; font-weight: 700; background: transparent;"


def _chip_style(color):
    return (
        f"color: {ACCENT_TEXT}; background-color: {color}; border-radius: 4px; "
        "padding: 4px 10px; font-weight: 600;"
    )


class AtcPage(QWidget):
    # Settings button: open the Settings dialog's ATC category.
    settingsRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.bridge = None
        self._tool_table = None
        self._store = None
        self._tool_number = -1
        self._machine_on = False
        self._outputs = ()

        root = QVBoxLayout(self)
        root.setContentsMargins(3, 3, 3, 3)
        root.setSpacing(8)

        self.dro = PositionDRO()
        root.addWidget(self.dro)
        root.addLayout(self._build_header())
        middle = QHBoxLayout()
        middle.setSpacing(8)
        middle.addWidget(self._build_spindle(), stretch=3)
        middle.addWidget(self._build_valves(), stretch=2)
        root.addLayout(middle)
        root.addStretch(1)
        self._refresh()

    # -- building ------------------------------------------------------------

    def _frame(self, title):
        frame = QFrame()
        frame.setObjectName("atcGroup")
        frame.setStyleSheet(
            f"QFrame#atcGroup {{ border: 1px solid {BORDER}; border-radius: 4px; }}"
        )
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(10, 8, 10, 10)
        layout.setSpacing(6)
        label = QLabel(title)
        label.setStyleSheet(_GROUP_TITLE_STYLE)
        layout.addWidget(label)
        return frame, layout

    def _button(self, text, slot, style=BUTTON_STYLE, tooltip=""):
        btn = QPushButton(text)
        btn.setStyleSheet(
            style + WIDE_BUTTON_PADDING + f" QPushButton:disabled {{ color: {DISABLED_TEXT}; }}"
        )
        btn.setMinimumHeight(38)
        btn.setToolTip(tooltip)
        btn.clicked.connect(slot)
        return btn

    def _build_header(self):
        row = QHBoxLayout()
        row.setSpacing(6)
        self._mode_label = QLabel()
        self._mode_label.setMinimumHeight(30)
        row.addWidget(self._mode_label)
        row.addStretch(1)
        self._auto_btn = self._mode_button("Automatic", True)
        self._manual_btn = self._mode_button("Manual", False)
        row.addWidget(self._auto_btn)
        row.addWidget(self._manual_btn)
        settings_btn = self._button(
            "Settings", self.settingsRequested.emit,
            tooltip="Rack position, moves, waits, change position and outputs",
        )
        settings_btn.setIcon(icon("settings.svg"))
        row.addWidget(settings_btn)
        return row

    def _mode_button(self, text, auto):
        btn = QPushButton(text)
        btn.setCheckable(True)
        btn.setStyleSheet(TOGGLE_STYLE + WIDE_BUTTON_PADDING)
        btn.setMinimumHeight(36)
        btn.clicked.connect(lambda _checked=False: self._set_mode(auto))
        return btn

    def _build_spindle(self):
        frame, layout = self._frame("Spindle")
        self._spindle_label = QLabel()
        self._spindle_label.setWordWrap(True)
        self._spindle_label.setStyleSheet(
            f"color: {TEXT_COLOR}; font-size: 18px; font-weight: 700; background: transparent;"
        )
        layout.addWidget(self._spindle_label)
        grid = QGridLayout()
        grid.setSpacing(6)
        self._load_btn = self._button(
            "Load tool…", self._ask_load, tooltip="T<n> M6 G43 - change to a tool by number"
        )
        self._store_btn = self._button(
            "Store in rack", self._store_tool, tooltip="T0 M6 G49 - put the tool away"
        )
        self._set_btn = self._button(
            "Tool in spindle is…", self._ask_set_spindle,
            tooltip="M61 - tell LinuxCNC which tool is really in the spindle (no motion)",
        )
        self._clear_btn = self._button(
            "Spindle is empty", self._clear_spindle,
            tooltip="M61 Q0 - tell LinuxCNC the spindle is empty (no motion)",
        )
        for i, btn in enumerate((self._load_btn, self._store_btn, self._set_btn, self._clear_btn)):
            grid.addWidget(btn, i // 2, i % 2)
        layout.addLayout(grid)
        layout.addStretch(1)
        return frame

    def _build_valves(self):
        frame, layout = self._frame("Valves (by hand)")
        self._valve_buttons = {}
        for key, text, tooltip in (
            ("clamp_output", "Unclamp", "Open the drawbar - the tool drops out"),
            ("rack_output", "Rack out", "Extend the tool rack"),
            ("dedust_output", "Dedust air", "Blow the spindle cone"),
        ):
            btn = QPushButton(text)
            btn.setCheckable(True)
            btn.setToolTip(tooltip)
            btn.setStyleSheet(
                TOGGLE_STYLE + WIDE_BUTTON_PADDING
                + f" QPushButton:disabled {{ color: {DISABLED_TEXT}; }}"
            )
            btn.setMinimumHeight(38)
            btn.clicked.connect(lambda _checked=False, k=key: self._toggle_valve(k))
            layout.addWidget(btn)
            self._valve_buttons[key] = btn
        layout.addStretch(1)
        return frame

    # -- binding -------------------------------------------------------------

    def bind(self, bridge, tool_table, store):
        self.bridge = bridge
        self._tool_table = tool_table
        self._store = store
        self.dro.bind(bridge)
        tool_table.changed.connect(self._refresh)
        connect_while(store.changed, self, lambda _settings: self._refresh())
        connect_while(bridge.toolChanged, self, lambda number, _d, _z: self._on_tool(number))
        bridge.machineOnChanged.connect(self._on_machine_on)
        bridge.digitalOutputsChanged.connect(self._on_outputs)
        bridge.atcEvent.connect(self._on_event)
        self._refresh()

    def _settings(self):
        return self._store.settings if self._store is not None else atc.AtcSettings()

    def _on_tool(self, number):
        if number != self._tool_number:
            self._tool_number = number
            self._refresh()

    def _on_machine_on(self, on):
        if on != self._machine_on:
            self._machine_on = on
            self._refresh()

    def _on_outputs(self, states):
        self._outputs = tuple(states)
        self._refresh_valves()

    # -- display -------------------------------------------------------------

    def _tool(self, number):
        return self._tool_table.tool(number) if self._tool_table is not None else None

    def _pocket(self, number):
        """Tool `number`'s table pocket - its rack pocket when 1..pockets."""
        tool = self._tool(number)
        return tool.pocket if tool else 0

    def _in_rack(self, number):
        return self._settings().in_rack(self._pocket(number))

    def _tool_text(self, number):
        tool = self._tool(number)
        return f"T{number} {tool.name}" if tool else f"T{number}"

    def _refresh(self):
        settings = self._settings()
        auto = settings.auto
        self._mode_label.setText("Automatic tool change" if auto else "Manual tool change")
        self._mode_label.setStyleSheet(_chip_style(PLAY_GREEN if auto else STATUS_DOT_IDLE))
        self._auto_btn.setChecked(auto)
        self._manual_btn.setChecked(not auto)

        number = self._tool_number
        if number is None or number <= 0:
            self._spindle_label.setText("Spindle empty")
        else:
            where = (f"pocket {self._pocket(number)}" if self._in_rack(number)
                     else "changed by hand")
            self._spindle_label.setText(f"{self._tool_text(number)}\n({where})")

        ready = self.bridge is not None and self._machine_on
        has_tool = number is not None and number > 0
        self._load_btn.setEnabled(ready)
        self._store_btn.setEnabled(ready and has_tool)
        self._set_btn.setEnabled(ready)
        self._clear_btn.setEnabled(ready and has_tool)
        self._refresh_valves()

    def _refresh_valves(self):
        settings = self._settings()
        ready = self.bridge is not None and self._machine_on
        for key, btn in self._valve_buttons.items():
            index = getattr(settings, key)
            used = key == "clamp_output" or (
                settings.use_rack if key == "rack_output" else settings.use_dedust
            )
            btn.setVisible(used)
            btn.setEnabled(ready)
            btn.setChecked(index < len(self._outputs) and self._outputs[index])

    # -- actions -------------------------------------------------------------

    def _can_command(self, title):
        if self.bridge is None or not self._machine_on:
            show_warning(self, title, "Turn the machine on first.")
            return False
        return True

    def request_load(self, number):
        """Load tool `number` - asked from the viewport's tool rack."""
        if self._tool_number == number:
            return
        if self._tool(number) is None:
            show_warning(self, "Load Tool", f"There is no T{number} in the tool table.")
            return
        self._confirm_load(number)

    def request_store(self):
        """Put the spindle's tool away - asked from the viewport's tool rack."""
        if self._tool_number is not None and self._tool_number > 0:
            self._store_tool()

    def _ask_load(self):
        number = ask_text(
            self, "Load Tool", "Tool number:", "", "Load", self._validate_tool_number,
        )
        if number is not None:
            self._confirm_load(number)

    def _validate_tool_number(self, text):
        try:
            number = int(text.strip())
        except ValueError:
            raise ValueError("Type a tool number, e.g. 5.") from None
        if number <= 0:
            raise ValueError("Tool numbers start at 1.")
        if self._tool(number) is None:
            raise ValueError(f"There is no T{number} in the tool table.")
        return number

    def _confirm_load(self, number):
        if not self._can_command("Load Tool"):
            return
        how = (f"from pocket {self._pocket(number)}" if self._in_rack(number)
               else "by hand - the machine stops and shows what to do")
        current = self._tool_number
        text = f"Change to {self._tool_text(number)} ({how})."
        if current and current > 0:
            back = (f"back to pocket {self._pocket(current)}" if self._in_rack(current)
                    else "out by hand")
            text += f"\n{self._tool_text(current)} goes {back} first."
        if ask_confirm(self, "Load Tool", text + "\n\nThe spindle stops first.",
                       confirm="Change", cancel="Cancel"):
            self.bridge.load_tool(number)

    def _store_tool(self):
        if not self._can_command("Store Tool"):
            return
        number = self._tool_number
        if ask_confirm(self, "Store Tool",
                       f"Put {self._tool_text(number)} away "
                       f"({'in its pocket' if self._in_rack(number) else 'by hand'})?",
                       confirm="Store", cancel="Cancel"):
            self.bridge.unload_tool()

    def _ask_set_spindle(self):
        if not self._can_command("Tool in Spindle"):
            return
        number = ask_text(
            self, "Tool in Spindle",
            "Which tool is really in the spindle? (No motion - only tells LinuxCNC.)",
            "", "Set", self._validate_tool_number,
        )
        if number is not None:
            self.bridge.mdi(f"M61 Q{number} G43 H{number}")

    def _clear_spindle(self):
        if self._can_command("Spindle Empty") and ask_confirm(
            self, "Spindle Empty",
            "Tell LinuxCNC the spindle is empty (no motion)?\n"
            "Only when the tool was really taken out by hand.",
            confirm="Spindle is empty", cancel="Cancel",
        ):
            self.bridge.clear_spindle_tool()

    def _set_mode(self, auto):
        if self._store is None:
            return
        try:
            self._store.update(auto=auto)
        except ValueError as exc:
            show_warning(self, "Automatic Tool Change", str(exc))
        self._refresh()

    def _toggle_valve(self, key):
        index = getattr(self._settings(), key)
        on = not (index < len(self._outputs) and self._outputs[index])
        self._refresh_valves()  # the button follows the real output, not the tap
        if not self._can_command("Valves"):
            return
        if key == "clamp_output" and on and self._tool_number and self._tool_number > 0:
            if not ask_confirm(
                self, "Unclamp",
                f"{self._tool_text(self._tool_number)} is in the spindle - it will drop "
                "out when the drawbar opens. Hold it first.",
                confirm="Unclamp", cancel="Cancel", destructive=True,
            ):
                return
        self.bridge.set_digital_output(index, on)

    # -- manual change -------------------------------------------------------

    def _on_event(self, event):
        if event.op == "fault":
            # M6 has stopped (its abort follows this event): say what the
            # sensors saw and how to recover, in place of a bare abort text.
            show_error(self, "Tool Change Stopped", atc.fault_message(event.values))
            return
        if event.op != "manual":
            return
        remove, insert = event.values.get("remove", 0), event.values.get("insert", 0)
        steps = []
        if remove and remove > 0:
            steps.append(f"Take out {self._tool_text(remove)}.")
        if insert and insert > 0:
            steps.append(f"Put in {self._tool_text(insert)}.")
        text = (
            "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1))
            + "\n\nHold the tool and press the spindle's Unclamp button to open the "
              "drawbar; release it to clamp.\nContinue when the spindle is "
              + ("clamped on the new tool." if insert else "empty.")
        )
        dialog = MessageDialog(
            self, "Manual Tool Change", text, WARNING,
            buttons=(("Abort", "reject"), ("Continue", "accept")),
        )
        if dialog.exec() == QDialog.Accepted:
            self.bridge.resume_program()
        else:
            self.bridge.abort_program()
