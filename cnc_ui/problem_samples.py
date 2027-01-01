# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Problems to try the problem dialog with (Settings › Logs › Simulate a
problem, Developer mode), and the tests' examples. Each is the log text a
real one leaves, so the same rules explain it. Nothing here touches the
machine or LinuxCNC. No Qt."""

SIMULATED = "SIMULATED"

# name -> (button text, title of the dialog, log lines, at start)
SAMPLES = {
    "hal": ("HAL file error", "The controller could not start", [
        "LINUXCNC - 2.9.4",
        "Machine configuration directory is '/home/cnc/linuxcnc/configs/lyemna-controller'",
        "Machine configuration file is 'lyemna_machine.ini'",
        "Starting LinuxCNC...",
        "Loading Realtime support...",
        f"({SIMULATED}) lyemna_machine.hal:42: Pin 'lcec.0.x.srv-enable' does not exist",
        "Shutting down and cleaning up LinuxCNC...",
        "LinuxCNC terminated with an error.  You can find more information in the log:",
        "    /home/cnc/linuxcnc_debug.txt",
    ], True),
    "ethercat": ("EtherCAT master off", "The controller could not start", [
        "Starting LinuxCNC...",
        "Loading Realtime support...",
        f"({SIMULATED}) LCEC: requesting master 0 failed",
        "Shutting down and cleaning up LinuxCNC...",
        "LinuxCNC terminated with an error.",
    ], True),
    "permission": ("EtherCAT permission", "The controller could not start", [
        "Starting LinuxCNC...",
        f"({SIMULATED}) Failed to open /dev/EtherCAT0: Permission denied",
        "LinuxCNC terminated with an error.",
    ], True),
    "plugin": ("Plugin error", "The controller has a problem", [
        f"2026-01-01 08:00:00 WARNING lyemna.problems: ({SIMULATED}) Plugin Operator can't start: "
        "No module named 'serial'",
    ], False),
}
