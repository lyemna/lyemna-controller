# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Tool actions shared by the viewport's tool rack, the Main section's
Probe / TLS buttons and the Tools page."""

DEFAULT_PROBE_TOOL = 99


def probe_tool_number(bridge):
    """[DISPLAY] PROBE_TOOL, or 99."""
    try:
        return int(bridge.read_ini_value("DISPLAY", "PROBE_TOOL") or DEFAULT_PROBE_TOOL)
    except ValueError:
        return DEFAULT_PROBE_TOOL


def load_probe(bridge):
    bridge.load_tool(probe_tool_number(bridge))


def run_tls(bridge, parent, store=None):
    """Measure the tool in the spindle on the tool length sensor: the
    [DISPLAY] TLS_COMMAND MDI command when the ini sets one, else the
    built-in routine (subroutines/lyemna_tls.ngc, Settings > TLS), which
    needs a calibrated sensor (`store`: the shared TlsSettingsStore)."""
    # Here, not at the top: the widgets package imports this module.
    from . import tls
    from .widgets.message_dialog import ask_confirm, show_info

    command = bridge.read_ini_value("DISPLAY", "TLS_COMMAND")
    if not command:
        if store is None or not store.settings.calibrated:
            show_info(
                parent,
                "Tool Length Sensor",
                "The tool length sensor isn't calibrated yet.\n\n"
                "Settings > TLS: set the sensor position, then put a tool of known "
                "length in the spindle and press Calibrate.",
            )
            return
        command = tls.measure_call()
    if not ask_confirm(
        parent, "Tool Length Sensor",
        "Measure the tool in the spindle?\n\n"
        "The spindle and coolant stop, and the machine moves to the sensor.",
        confirm="Measure", cancel="Cancel",
    ):
        return
    bridge.mdi(command)
