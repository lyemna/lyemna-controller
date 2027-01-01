# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""CNC UI package."""

__all__ = ["CncMainWindow"]


def __getattr__(name):
    # Imported when first used, not with the package: main.py imports the
    # log and the problem window (app_log, diagnosis) first, so an error
    # in any UI module at import is explained instead of killing the start.
    if name == "CncMainWindow":
        from .main_window import CncMainWindow

        return CncMainWindow
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
