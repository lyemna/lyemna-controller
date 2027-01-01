# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Example plugin: one big Mist button on its own Plugins tab.

The button follows the real coolant state (context.machine.coolantChanged)
rather than its own taps, and is only enabled while the machine is on.
"""

from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

from cnc_ui.plugins import Plugin

_STYLE = (
    "QPushButton { background-color: #1b2333; color: #cfd6e4; border: 1px solid #2c374d;"
    " border-radius: 8px; font-size: 28px; font-weight: 700; }"
    "QPushButton:checked { background-color: #3d7fb0; color: white; }"
    "QPushButton:disabled { color: #5b6478; }"
)


class MistButtonPlugin(Plugin):
    def create_page(self, parent):
        machine = self.context.machine
        page = QWidget(parent)
        layout = QVBoxLayout(page)

        self.button = QPushButton("Mist", page)
        self.button.setCheckable(True)
        self.button.setStyleSheet(_STYLE)
        self.button.setMinimumHeight(int(self.context.settings.get("button_height", 120)))
        self.button.clicked.connect(self._toggle)
        layout.addWidget(self.button)

        self.status = QLabel(page)
        layout.addWidget(self.status)
        layout.addStretch(1)

        machine.coolantChanged.connect(self._refresh)
        machine.machineOnChanged.connect(self._refresh)
        self._refresh()
        return page

    def _toggle(self):
        machine = self.context.machine
        self._refresh()  # the button shows the real state, not the tap
        machine.set_mist(not machine.mist)

    def _refresh(self, *_args):
        machine = self.context.machine
        self.button.setChecked(machine.mist)
        self.button.setEnabled(machine.machine_on)
        self.button.setText("Mist ON" if machine.mist else "Mist OFF")
        self.status.setText("" if machine.machine_on else "Turn the machine on to use the mist.")


def create_plugin(context):
    return MistButtonPlugin(context)
