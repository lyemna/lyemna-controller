# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The UI's own HAL component (lyemna-ui.*), created once per process.

The top bar reads its pins, and postgui HAL files net them, so the
component must outlive the widgets: the UI is rebuilt when the interface
theme changes, and HAL refuses a second component with the same name.
Doesn't import theme.py, so it is never reloaded (see theme_reload.py).
"""

import logging

try:
    import hal
except ImportError:  # no LinuxCNC on this machine
    hal = None

COMPONENT = "lyemna-ui"
MPG_PIN = "mpg-on"
# On from an error in the log (LinuxCNC's NML / operator errors) until the
# next machine reset or run (see the bridge's _poll), so a stack light or
# buzzer can show that the operator must look at the screen.
ERROR_PIN = "error"

log = logging.getLogger(__name__)

_component = None
_tried = False


def component():
    """The ready lyemna-ui component, or None outside a running LinuxCNC/HAL
    session (then the top bar's MPG badge just stays OFF)."""
    global _component, _tried
    if _tried:
        return _component
    _tried = True
    if hal is None:
        return None
    try:
        comp = hal.component(COMPONENT)
        comp.newpin(MPG_PIN, hal.HAL_BIT, hal.HAL_IN)
        comp.newpin(ERROR_PIN, hal.HAL_BIT, hal.HAL_OUT)
        comp.ready()
    except Exception as exc:  # hal raises plain RuntimeError/hal.error
        log.info("MPG status pin unavailable (%s); MPG badge stays OFF", exc)
        return None
    _component = comp
    return comp


def set_error(on):
    """Sets lyemna-ui.error; nothing without the component (no HAL)."""
    comp = component()
    if comp is None:
        return
    try:
        comp[ERROR_PIN] = bool(on)
    except Exception as exc:  # hal raises plain RuntimeError/hal.error
        log.debug("lyemna-ui.error not set (%s)", exc)
