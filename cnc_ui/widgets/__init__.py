# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Composable widget modules for the CNC UI.

The package imports none of them itself: the problem window
(problem_dialog.py) must load even when another page has an error at
import, to explain it. Import each widget from its own module; the names
below still work, imported when first used."""

import importlib

_LAZY = {
    "TopBarWidget": "topbar",
    "SideBarWidget": "sidebar",
    "StackSideWidget": "stackside",
    "FixedSideWidget": "fixedside",
    "OnScreenKeyboardWidget": "keyboard",
    "Viewport3DWidget": "viewport3d",
}

__all__ = list(_LAZY)


def __getattr__(name):
    module = _LAZY.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return getattr(importlib.import_module(f".{module}", __name__), name)
