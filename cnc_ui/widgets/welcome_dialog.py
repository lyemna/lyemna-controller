# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The first start's welcome: set up a machine, open a configuration,
try the simulator, or keep the configuration the controller was started
with. Shown until one of them is picked (machine_setup/store.chosen);
Later asks again at the next start."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QPushButton

from ..theme import TEXT_COLOR, TEXT_MUTED, TOGGLE_STYLE
from .message_dialog import FramelessDialog, dialog_button, title_label

CHOICES = (
    # A button's text doesn't wrap: each help is one or two short lines.
    ("setup", "Set up my machine", "A few steps (type, wiring, travel, motors, switches, spindle), drawn in 3D;\n"
                                   "the controller writes its LinuxCNC configuration."),
    ("open", "Open a configuration", "A LinuxCNC .ini you already have (from StepConf, PnCConf or by hand)."),
    ("sim", "Try the simulator", "No machine: learn the controller and run programs on a simulated router."),
)


class WelcomeDialog(FramelessDialog):
    """exec(); then `choice` is "setup", "open", "sim", "keep" or "" (Later)."""

    def __init__(self, parent=None, current_name=""):
        super().__init__(parent, "Welcome")
        self.choice = ""
        layout = self.panel_layout
        layout.addWidget(title_label("Welcome to Lyemna Controller"))
        intro = QLabel("Let's get your machine ready. You can change everything later in Settings › Setup.")
        intro.setWordWrap(True)
        intro.setStyleSheet(f"color: {TEXT_COLOR}; background: transparent; font-size: 14px;")
        layout.addWidget(intro)
        choices = list(CHOICES)
        if current_name:
            choices.append(("keep", f"Keep {current_name}", "Start with the configuration running now."))
        self.buttons = {}
        for key, title, text in choices:
            btn = QPushButton(f"{title}\n{text}")
            btn.setStyleSheet(TOGGLE_STYLE + " QPushButton { text-align: left; padding: 10px 14px; "
                                             "font-size: 14px; }")
            btn.setMinimumSize(620, 70)
            btn.clicked.connect(lambda _c=False, k=key: self._pick(k))
            layout.addWidget(btn)
            self.buttons[key] = btn
        note = QLabel("The E-stop stays hard-wired: the controller is not a safety device.")
        note.setStyleSheet(f"color: {TEXT_MUTED}; background: transparent; font-size: 12px;")
        layout.addWidget(note)
        later = dialog_button("Later", "reject")
        later.clicked.connect(self.reject)
        layout.addWidget(later, alignment=Qt.AlignRight)

    def _pick(self, key):
        self.choice = key
        self.accept()
