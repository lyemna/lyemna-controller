# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""context.ui: the app's own widgets for a plugin's pages, so a plugin
looks like the rest of the controller and follows the theme, without
copying the app's code (the plugin exception: a plugin uses the app only
through its context).

Each call makes a new widget, styled with the current theme. The widget
modules are imported at the call: the UI is rebuilt on a theme change
(theme_reload.py reloads them), so a page made after a theme change gets
the new colours.

The widgets that read the machine are bound to it here (the plugin never
holds the bridge), and only with the permission they need: a DRO needs
"status", and its Zero buttons (a touch-off writes the work offset)
"mdi". Anything that moves the machine stays a plugin's own call through
context.machine, after ui.confirm().
"""

import re

from .api import PluginPermissionError

_ICON_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}\.(?:svg|png)$")
BUTTON_KINDS = ("normal", "toggle", "play", "stop")
LABEL_KINDS = ("normal", "title", "section", "muted")
STYLE_NAMES = ("button", "toggle", "play", "stop", "panel", "tab", "checkbox")
_MAX_TEXT = 200


def _text(value, what):
    if not isinstance(value, str) or len(value) > _MAX_TEXT or "\x00" in value:
        raise ValueError(f"{what} is text of at most {_MAX_TEXT} characters.")
    return value


class UiApi:
    """The app's widgets for a plugin (context.ui)."""

    def __init__(self, bridge, permissions):
        self._bridge = bridge
        self._permissions = frozenset(permissions)

    def close(self):
        self._bridge = None

    def _require(self, permission):
        if permission not in self._permissions:
            raise PluginPermissionError(
                f"This plugin needs the “{permission}” permission in its plugin.json."
            )

    # -- machine widgets ----------------------------------------------------------

    def position_dro(self, parent=None):
        """The Machine page's DRO (Machine / Workspace / DTG rows, A/B/C
        when the machine has them), kept up to date. Needs "status"; its
        Zero buttons show only with "mdi" as well."""
        from ..widgets.position_dro import PositionDRO  # noqa: PLC0415

        self._require("status")
        dro = PositionDRO(parent)
        if self._bridge is not None:
            dro.bind(self._bridge, zero="mdi" in self._permissions)
        return dro

    def gcode_editor(self, parent=None, read_only=False):
        """The Program page's G-code editor: line numbers, syntax colours
        (Settings' editor font and theme), highlight_line(n), search(text).
        Text in and out with setPlainText() / toPlainText()."""
        from ..widgets.gcode_editor import GcodeEditor  # noqa: PLC0415

        return GcodeEditor(parent, read_only=bool(read_only))

    # -- plain widgets --------------------------------------------------------------

    def button(self, text, on_click=None, kind="normal", parent=None):
        """A button in the app's style, touch size (40 px tall): kind
        "normal", "toggle" (checkable: on_click gets the new state),
        "play" (green) or "stop" (red)."""
        from PySide6.QtWidgets import QPushButton  # noqa: PLC0415

        from .. import theme  # noqa: PLC0415

        if kind not in BUTTON_KINDS:
            raise ValueError(f"A button kind is one of {', '.join(BUTTON_KINDS)}.")
        style = {"normal": theme.BUTTON_STYLE, "toggle": theme.TOGGLE_STYLE,
                 "play": theme.PLAY_BUTTON_STYLE, "stop": theme.STOP_BUTTON_STYLE}[kind]
        btn = QPushButton(_text(text, "A button's text"), parent)
        btn.setStyleSheet(style + theme.WIDE_BUTTON_PADDING)
        btn.setMinimumHeight(40)
        btn.setCheckable(kind == "toggle")
        if on_click is not None:
            if not callable(on_click):
                raise ValueError("on_click is a function.")
            if kind == "toggle":
                btn.toggled.connect(on_click)
            else:
                btn.clicked.connect(lambda _checked=False: on_click())
        return btn

    def action_button(self, text, icon_name, on_click=None, size=(72, 72), parent=None):
        """The bottom panel's big square button (icon over text), with
        set_state("idle" / "active" / "disabled")."""
        from ..widgets.main_action_button import MainActionButton  # noqa: PLC0415

        self._check_icon(icon_name)
        w, h = size
        if not (isinstance(w, int) and isinstance(h, int) and 34 <= w <= 400 and 34 <= h <= 400):
            raise ValueError("An action button is 34 to 400 px each way.")
        btn = MainActionButton(_text(text, "A button's text"), icon_name, size=(w, h), parent=parent)
        if on_click is not None:
            if not callable(on_click):
                raise ValueError("on_click is a function.")
            btn.clicked.connect(lambda _checked=False: on_click())
        return btn

    def label(self, text, kind="normal", parent=None):
        """Text in the app's style: "normal", "title" (a page's title),
        "section" (small capitals over a group) or "muted" (a hint)."""
        from PySide6.QtWidgets import QLabel  # noqa: PLC0415

        from .. import theme  # noqa: PLC0415

        if kind not in LABEL_KINDS:
            raise ValueError(f"A label kind is one of {', '.join(LABEL_KINDS)}.")
        style = {
            "normal": f"color: {theme.TEXT_COLOR};",
            "title": f"color: {theme.TEXT_COLOR}; font-size: 18px; font-weight: 700;",
            "section": f"color: {theme.TEXT_MUTED}; font-size: 11px; font-weight: 700; letter-spacing: 1px;",
            "muted": f"color: {theme.TEXT_MUTED}; font-size: 12px;",
        }[kind]
        label = QLabel(_text(text, "A label's text") if kind != "section" else text.upper(), parent)
        label.setWordWrap(True)
        label.setStyleSheet(style + " background: transparent;")
        return label

    def icon(self, name):
        """An app icon (cnc_ui/icons, e.g. "nav_machine.svg") in the
        theme's icon colour; an empty QIcon when there is none."""
        from PySide6.QtGui import QIcon  # noqa: PLC0415

        from ..widgets.icons import icon as app_icon  # noqa: PLC0415

        self._check_icon(name)
        return app_icon(name) or QIcon()

    def icon_names(self):
        """The app icons' file names, for icon() and action_button()."""
        from ..widgets import icons  # noqa: PLC0415

        return sorted(p.name for p in icons._ICONS_DIR.iterdir() if _ICON_NAME.match(p.name))

    @staticmethod
    def _check_icon(name):
        if not isinstance(name, str) or not _ICON_NAME.match(name):
            raise ValueError("An icon is a file name such as nav_machine.svg.")

    # -- theme -------------------------------------------------------------------

    def colors(self):
        """The theme's colours (a copy): text, text_muted, accent, panel_bg,
        app_bg, border, button_bg... (theme.Palette's fields). Use them
        instead of fixed colours, so the page follows the theme."""
        from dataclasses import fields  # noqa: PLC0415

        from .. import theme  # noqa: PLC0415

        palette = theme.PALETTE
        return {f.name: getattr(palette, f.name) for f in fields(palette)
                if isinstance(getattr(palette, f.name), str)}

    def style(self, name):
        """One of the app's style sheets for a widget of your own:
        "button", "toggle", "play", "stop", "panel", "tab", "checkbox"."""
        from .. import theme  # noqa: PLC0415

        if name not in STYLE_NAMES:
            raise ValueError(f"A style is one of {', '.join(STYLE_NAMES)}.")
        return {"button": theme.BUTTON_STYLE, "toggle": theme.TOGGLE_STYLE, "play": theme.PLAY_BUTTON_STYLE,
                "stop": theme.STOP_BUTTON_STYLE, "panel": theme.PANEL_STYLE, "tab": theme.TAB_STYLE,
                "checkbox": theme.CHECKBOX_STYLE}[name]

    # -- dialogs -----------------------------------------------------------------

    def confirm(self, parent, title, text, confirm="Yes", cancel="No"):
        """The app's question box; True when the operator taps `confirm`.
        Ask this before anything that moves the machine."""
        from ..widgets.message_dialog import ask_confirm  # noqa: PLC0415

        return ask_confirm(parent, _text(title, "A title"), str(text)[:2000],
                           _text(confirm, "A button's text"), _text(cancel, "A button's text"))

    def info(self, parent, title, text):
        from ..widgets.message_dialog import show_info  # noqa: PLC0415

        show_info(parent, _text(title, "A title"), str(text)[:2000])

    def error(self, parent, title, text):
        from ..widgets.message_dialog import show_error  # noqa: PLC0415

        show_error(parent, _text(title, "A title"), str(text)[:2000])
