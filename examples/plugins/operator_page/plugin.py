# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Example sidebar page plugin: a section of its own (a button in the
sidebar, movable in Settings › Sidebar), made only from the app's own
widgets through context.ui, so it looks and themes like the app:

- the Machine page's DRO (ui.position_dro: "status"; its Zero buttons
  because the plugin also has "mdi");
- the Program page's G-code editor (ui.gcode_editor) holding a short MDI
  script: tap a line, Run Line sends it (after a confirmation: it can
  move the machine) and steps to the next one;
- Mist and Flood toggles that follow the real coolant state, and a Safe Z
  action button (G53 move, confirmed).

"page_layout": "full" in plugin.json: the page has all the room right
of the sidebar (no 3D view, no Spindle / Feed / Main while it is open),
so it is laid out in two columns: position and machine buttons on the
left, the script on the right.

The script is kept on the plugin object, not on the page: the page is
made again after a theme change (docs/plugins.md).
"""

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from cnc_ui.plugins import Plugin

MAX_LINE = 255      # context.machine.mdi's limit


def mdi_line(text):
    """The MDI command in one editor line, or None for a line with none
    (blank, or only a comment)."""
    line = text.strip()
    if not line or line.startswith(("(", ";")):
        return None
    if len(line) > MAX_LINE:
        raise ValueError(f"A line is at most {MAX_LINE} characters.")
    return line


class OperatorPage(QWidget):
    """The page. Machine signals go to its own methods, so they stop when
    the page is deleted (plugin off, theme change)."""

    def __init__(self, plugin, parent=None):
        super().__init__(parent)
        self._plugin = plugin
        ui, machine = plugin.context.ui, plugin.context.machine
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)
        root.addWidget(ui.label("Operator", "title"))
        columns = QHBoxLayout()
        columns.setSpacing(16)
        root.addLayout(columns, stretch=1)
        left = QVBoxLayout()
        left.setSpacing(8)
        columns.addLayout(left, stretch=2)
        right = QVBoxLayout()
        right.setSpacing(8)
        columns.addLayout(right, stretch=3)

        left.addWidget(ui.label("Position", "section"))
        left.addWidget(ui.position_dro())

        right.addWidget(ui.label("MDI script", "section"))
        self.editor = ui.gcode_editor()
        self.editor.setMinimumHeight(220)
        self.editor.setPlainText(plugin.script)
        self.editor.textChanged.connect(self._keep_script)
        right.addWidget(self.editor, stretch=1)

        row = QHBoxLayout()
        self.run = ui.button("Run Line", self._run_line, "play")
        row.addWidget(self.run)
        row.addWidget(ui.button("Clear", self.editor.clear))
        right.addLayout(row)

        left.addWidget(ui.label("Machine", "section"))
        row = QHBoxLayout()
        self.mist = ui.button("Mist", machine.set_mist, "toggle")
        self.flood = ui.button("Flood", machine.set_flood, "toggle")
        row.addWidget(self.mist)
        row.addWidget(self.flood)
        self.safe_z = ui.action_button("Safe Z", "home.svg", self._safe_z)
        row.addWidget(self.safe_z)
        row.addStretch(1)
        left.addLayout(row)
        self.status = ui.label("", "muted")
        left.addWidget(self.status)
        left.addStretch(1)

        machine.coolantChanged.connect(self._refresh)
        machine.machineOnChanged.connect(self._refresh)
        self._refresh()

    def _keep_script(self):
        self._plugin.script = self.editor.toPlainText()

    def _refresh(self, *_args):
        machine = self._plugin.context.machine
        on = machine.machine_on
        # The toggles show the machine's state, not the tap (blockSignals:
        # setting it must not switch the coolant again).
        for button, state in ((self.mist, machine.mist), (self.flood, machine.flood)):
            button.blockSignals(True)
            button.setChecked(state)
            button.blockSignals(False)
            button.setEnabled(on)
        self.run.setEnabled(on)
        self.safe_z.setEnabled(on)
        self.safe_z.set_state("idle" if on else "disabled")
        self.status.setText("" if on else "Turn the machine on to use these buttons.")

    def _run_line(self):
        cursor = self.editor.textCursor()
        try:
            line = mdi_line(cursor.block().text())
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        if line is None:
            self._next_line()
            return
        ui = self._plugin.context.ui
        if not ui.confirm(self, "Run Line", f"Send this line to the machine?\n\n{line}\n\n"
                          "It can move the machine.", "Run", "Cancel"):
            return
        try:
            self._plugin.context.machine.mdi(line)
        except (ValueError, RuntimeError) as exc:
            self.status.setText(str(exc))
            return
        self.status.setText(f"Sent: {line}")
        self._next_line()

    def _next_line(self):
        cursor = self.editor.textCursor()
        cursor.movePosition(cursor.MoveOperation.NextBlock)
        self.editor.setTextCursor(cursor)

    def _safe_z(self):
        ui, machine = self._plugin.context.ui, self._plugin.context.machine
        line = self._plugin.safe_z_line
        if ui.confirm(self, "Safe Z", f"Raise the spindle to the safe height?\n\n{line}", "Move", "Cancel"):
            try:
                machine.mdi(line)
            except (ValueError, RuntimeError) as exc:
                self.status.setText(str(exc))


class OperatorPlugin(Plugin):
    def __init__(self, context):
        super().__init__(context)
        settings = context.settings
        self.script = str(settings.get("script", ""))
        # Checked once: Safe Z must be a machine-coordinate (G53) Z move.
        line = str(settings.get("safe_z", "G53 G0 Z0")).strip().upper()
        if not line.startswith("G53") or "Z" not in line or any(a in line for a in "XYABC"):
            context.report_problem(f"safe_z {line!r} is not a G53 Z move: using G53 G0 Z0.")
            line = "G53 G0 Z0"
        self.safe_z_line = line

    def create_sidebar_page(self, parent):
        return OperatorPage(self, parent)


def create_plugin(context):
    return OperatorPlugin(context)
