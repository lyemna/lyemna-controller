# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Stops the UI's jogs at a zone's edge (zones.py).

Every MDI line is checked before the bridge sends it (check_mdi, set as
the bridge's MDI check): a G0/G1/G2/G3 move that would enter a zone is
refused - from the MDI tab, the Terminal, the Go buttons or a plugin.

Every on-screen and keyboard jog goes through ZoneGuard.jog / release:
- a step jog is shortened to end at the zone's edge, or refused when the
  tool is already there;
- a continuous jog is watched on every position update: once the tool
  would reach a zone within the look-ahead (what it travels in
  _LOOKAHEAD_S at the jog speed, about three bridge polls), the jog is
  stopped.

The tool tip is the machine position minus the tool length offset, the
same frame the zones and the program check use; the tool radius is added
to the clearance. Not a safety device: MPG pendant jogs (HAL), G28/G30 and
subroutine calls are not checked, and E-stop stays hard-wired.

Lives with the machine side (main window __init__), so it is kept when the
UI is rebuilt for a new theme. Doesn't import theme.py.
"""

from PySide6.QtCore import QObject, Signal

from . import zones

_AXIS_INDEX = {"X": 0, "Y": 1, "Z": 2}
# Look-ahead for a continuous jog, in seconds of travel: the bridge reports
# the position every 100 ms, and the stop command plus deceleration take
# about as long again.
_LOOKAHEAD_S = 0.3
# A step shorter than this is not worth sending (the tool is at the edge).
_MIN_STEP = 0.01


class ZoneGuard(QObject):
    # Why a jog was shortened, refused or stopped - for the Problems log.
    blocked = Signal(str)

    def __init__(self, bridge, store, parent=None):
        super().__init__(parent)
        self._bridge = bridge
        self._store = store
        self._position = None       # machine position (x, y, z)
        self._tool_z = 0.0          # tool length offset
        self._tool_radius = 0.0
        self._continuous = {}       # axis -> (direction, velocity mm/s)
        self._work_offset = (0.0, 0.0, 0.0)   # G5x + G92
        bridge.machinePositionChanged.connect(self._on_position)
        bridge.toolChanged.connect(self._on_tool)
        bridge.coordinatesChanged.connect(self._on_coordinates)
        bridge.set_mdi_check(self.check_mdi, self.check_mdi_lines)

    def _on_coordinates(self, _dtg, g5x, g92, _tool):
        self._work_offset = tuple(float(g5x[i]) + float(g92[i]) for i in range(3))

    def _mdi_state(self):
        incremental, inches, motion = self._bridge.modal_state()
        return zones.MdiState(incremental=incremental, inches=inches, motion=motion,
                              offset=self._work_offset, tool_z=self._tool_z)

    def check_mdi(self, line):
        """None when the MDI line may run, else why not (for the bridge's
        mdiRefused). Lines that move no axis always run."""
        tip = self.tip()
        if tip is None:
            return None
        hit = zones.mdi_hit(line, tip, self._store.settings, self._mdi_state(), self._tool_radius)
        return None if hit is None else self._refusal(line, hit)

    def check_mdi_lines(self, lines):
        """check_mdi for lines sent together (the Go Home / XYZ0 / G30
        buttons), each checked from where the one before it ends."""
        tip = self.tip()
        if tip is None:
            return None
        hit = zones.mdi_lines_hit(lines, tip, self._store.settings, self._mdi_state(),
                                  self._tool_radius)
        if hit is None:
            return None
        return self._refusal(" / ".join(line.strip() for line in lines), hit)

    @staticmethod
    def _refusal(text, hit):
        name, (x, y, z) = hit
        return (f"MDI refused: \"{text}\" would enter the {name} zone at "
                f"X {x:.3f} Y {y:.3f} Z {z:.3f}. Move around it, or turn the zone off.")

    def _on_tool(self, _number, diameter, zoffset):
        self._tool_radius = max(0.0, float(diameter) / 2.0)
        self._tool_z = float(zoffset)

    def tip(self):
        """The tool tip in machine coordinates, or None before the first
        position report."""
        if self._position is None:
            return None
        x, y, z = self._position
        return (x, y, z - self._tool_z)

    def _limit(self, axis, distance):
        tip = self.tip()
        if tip is None or axis not in _AXIS_INDEX:
            return distance, None   # extra axes (A, B, C) aren't zoned
        # Jogs also stop at the stock held in a vise; programs and MDI
        # don't (they cut it).
        return zones.jog_limit(
            self._store.settings, tip, _AXIS_INDEX[axis], distance, self._tool_radius,
            include_stock=True,
        )

    def jog(self, axis, direction, step, velocity):
        """Start a jog: `step` mm, or continuous when `step` is None.
        Returns whether any motion was sent."""
        if step is None:
            allowed, zone = self._limit(axis, direction * velocity * _LOOKAHEAD_S)
            if zone is not None:
                self.blocked.emit(f"Jog {axis} stopped: the tool is at the {zone.name} zone.")
                return False
            self._continuous[axis] = (direction, velocity)
            self._bridge.jog_start(axis, direction, velocity)
            return True
        allowed, zone = self._limit(axis, direction * step)
        if zone is None:
            self._bridge.jog_increment(axis, direction, step, velocity)
            return True
        if abs(allowed) < _MIN_STEP:
            self.blocked.emit(f"Jog {axis} refused: it would enter the {zone.name} zone.")
            return False
        self.blocked.emit(
            f"Jog {axis} shortened to {abs(allowed):.2f} mm: the {zone.name} zone is in the way."
        )
        self._bridge.jog_increment(axis, direction, abs(allowed), velocity)
        return True

    def release(self, axis):
        """End a continuous jog started with jog(step=None)."""
        if self._continuous.pop(axis, None) is not None:
            self._bridge.jog_stop(axis)

    def _on_position(self, x, y, z):
        self._position = (x, y, z)
        for axis, (direction, velocity) in list(self._continuous.items()):
            ahead = direction * velocity * _LOOKAHEAD_S
            allowed, zone = self._limit(axis, ahead)
            if zone is not None:
                del self._continuous[axis]
                self._bridge.jog_stop(axis)
                self.blocked.emit(f"Jog {axis} stopped before the {zone.name} zone.")
