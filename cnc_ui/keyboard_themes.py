# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Colour variants of the on-screen keyboard (Settings > Theme), and the
saved choice. "Blue" (made for the Blue interface theme) is the default;
"Classic" is the keyboard's original look.

Each key takes one role: "char" (letters, digits, punctuation), "mod"
(Esc, Tab, Shift, Enter, ...), "arrow", or "accent" (the variant's
highlighted keys, e.g. an orange Enter). Space is "char" or "mod" per
variant, unless it's an accent.
"""

from dataclasses import dataclass, field

from PySide6.QtCore import QSettings
from PySide6.QtGui import QColor

from .radial_menu_config import APP, ORG
from .theme import (
    ACCENT,
    BORDER,
    BUTTON_BG,
    BUTTON_HOVER,
    BUTTON_PRESSED,
    PANEL_BG,
    TEXT_COLOR,
)

DEFAULT_THEME = "Blue"
ARROW_KEYS = frozenset({"Up", "Down", "Left", "Right"})


@dataclass(frozen=True)
class KeyboardTheme:
    name: str
    body: str
    char: str
    char_text: str
    mod: str
    mod_text: str
    arrow: str
    arrow_text: str
    border: str
    checked: str            # a modifier that is on (Shift, Caps...)
    checked_text: str
    accent: str = ""
    accent_text: str = ""
    accent_keys: frozenset = field(default_factory=frozenset)
    space_role: str = "char"
    hovers: tuple = ()      # (role, colour) overrides; else a lighter shade

    def role(self, key):
        if key in self.accent_keys:
            return "accent"
        if key in ARROW_KEYS:
            return "arrow"
        if key == "Space":
            return self.space_role
        return "char" if len(key) == 1 else "mod"

    def colors(self, role):
        """(background, text, hover) for a key role."""
        background, text = {
            "char": (self.char, self.char_text),
            "mod": (self.mod, self.mod_text),
            "arrow": (self.arrow, self.arrow_text),
            "accent": (self.accent, self.accent_text),
        }[role]
        hover = dict(self.hovers).get(role) or _hover(background)
        return background, text, hover


def _hover(color):
    c = QColor(color)
    # Dark keys lighten, light keys darken - either way, visibly.
    return (c.darker(112) if c.lightness() > 160 else c.lighter(125)).name()


THEMES = {
    theme.name: theme for theme in (
        # The keyboard's original look.
        KeyboardTheme(
            "Classic", body=PANEL_BG,
            char=BUTTON_BG, char_text=TEXT_COLOR, mod=BUTTON_BG, mod_text=TEXT_COLOR,
            arrow=BUTTON_HOVER, arrow_text=TEXT_COLOR, border=BORDER,
            checked=ACCENT, checked_text=TEXT_COLOR,
            hovers=(("char", BUTTON_HOVER), ("mod", BUTTON_HOVER), ("arrow", BUTTON_PRESSED)),
        ),
        KeyboardTheme(
            "Snow", body="#d6d8dd",
            char="#f5f5f7", char_text="#2a2d34", mod="#7c8595", mod_text="#ffffff",
            arrow="#7c8595", arrow_text="#ffffff", border="#b4b9c3",
            checked="#4f5868", checked_text="#ffffff", space_role="char",
        ),
        KeyboardTheme(
            "Keychron", body="#2a2c31",
            char="#8e9198", char_text="#1f2125", mod="#4b5059", mod_text="#e3e6eb",
            arrow="#8e9198", arrow_text="#1f2125", border="#202227",
            checked="#e8622c", checked_text="#ffffff",
            accent="#e8622c", accent_text="#ffffff", accent_keys=frozenset({"Esc"}),
        ),
        # Matches the Blue interface theme: lighter navy character keys,
        # dark indigo modifiers, steel-blue arrows, an orange Esc, and the
        # interface accent for a modifier that is on. Fixed colours, like
        # the other variants, so it looks the same under any interface theme.
        KeyboardTheme(
            "Blue", body="#0e2844",
            char="#0f162e", char_text="#e5e7eb", mod="#0f1027", mod_text="#e5e7eb",
            arrow="#16324a", arrow_text="#ffffff", border="#16304f",
            checked="#538297", checked_text="#ffffff",
            accent="#e8622c", accent_text="#ffffff", accent_keys=frozenset({"Esc"}),
        ),
        # Navy keys with an orange Esc. Its own light text, not TEXT_COLOR:
        # the keys stay navy under the White interface theme too.
        KeyboardTheme(
            "Navy Orange", body="#141c2e",  # lighter than the #0c1220 modifiers
            char="#1b2333", char_text="#cfd6e4", mod="#0c1220", mod_text="#cfd6e4",
            arrow="#26314a", arrow_text="#cfd6e4", border="#0a0f1a",
            checked=ACCENT, checked_text="#ffffff",  # the app's "selected" blue
            accent="#e8622c", accent_text="#ffffff", accent_keys=frozenset({"Esc"}),
        ),
    )
}


def theme(name):
    return THEMES.get(name, THEMES[DEFAULT_THEME])


def load_theme_name():
    settings = QSettings(ORG, APP)
    name = settings.value("interface/keyboard_theme", DEFAULT_THEME)
    return name if isinstance(name, str) and name in THEMES else DEFAULT_THEME


def save_theme_name(name):
    if name not in THEMES:
        raise ValueError(f"unknown keyboard theme: {name!r}")
    QSettings(ORG, APP).setValue("interface/keyboard_theme", name)
