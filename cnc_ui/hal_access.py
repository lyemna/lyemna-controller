# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Whether the HAL section (the HAL editor) exists in this controller.

Two locks, both needed:

- The machine's ini: `[DISPLAY] HAL_EDITOR = YES`. Only whoever configures
  the machine can change it, so a production machine leaves it out (or
  sets NO) and the section is never built: no sidebar button, no page, its
  modules never imported. Anything other than a clear yes counts as no, so
  a typo can't open it.
- Settings > Interface > HAL editor: the operator's switch, off by
  default, only offered when the ini allows it.

No Qt here, so it can be tested on its own (tests/test_hal_access.py).
"""

INI_SECTION = "DISPLAY"
INI_KEY = "HAL_EDITOR"

_YES = frozenset({"YES", "TRUE", "ON", "1"})


def ini_allows(value):
    """True only for a clear yes (YES / TRUE / ON / 1, any case); None, NO,
    an empty or unknown value are no: the editor stays out unless the
    machine's ini asks for it."""
    if not isinstance(value, str):
        return False
    return value.strip().upper() in _YES


def section_enabled(ini_value, user_on):
    """The HAL section is built only when the ini allows it and the
    operator turned it on in Settings."""
    return ini_allows(ini_value) and user_on is True
