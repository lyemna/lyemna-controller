# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The 3D view's tool marker is placed in tool-tip machine coordinates.

The path (G5x + G92), the grid (G5x zero) and the zone/program checks use
the tool tip. With a tool length offset on (G43 after M6 / TLS on the real
machine) the marker must not be lifted by the tool length, or after a Zero
Z the grid sits one tool length under the tool.
"""

import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cnc_ui.widgets.viewport3d import Viewport3DWidget  # noqa: E402


class _Actor:
    def __init__(self):
        self.position = None
        self.visible = True

    def SetPosition(self, x, y, z):
        self.position = (x, y, z)

    def GetPosition(self):
        return self.position

    def SetVisibility(self, visible):
        self.visible = visible

    def GetVisibility(self):
        return self.visible


def _view(g5x, g92, tool):
    dro = {axis: mock.Mock() for axis in "XYZ"}
    return SimpleNamespace(
        _dro_widgets=dro,
        _last_g5x=g5x,
        _last_g92=g92,
        _last_tool_offset=tool,
        _real_run_started=False,
        _preview_paused=False,
        timer=mock.Mock(isActive=mock.Mock(return_value=False)),
        spindle_actor=_Actor(),
        progress_edge_actor=_Actor(),
        _append_jog_trace_point=mock.Mock(),
        _request_render=mock.Mock(),
    )


class MarkerFrameTest(unittest.TestCase):
    def test_tool_length_offset_does_not_lift_marker(self):
        # Zero Z just done with a 74 mm tool: work Z 0, G54 Z = -150.
        view = _view(g5x=(100.0, 200.0, -150.0), g92=(0.0, 0.0, 0.0), tool=(0.0, 0.0, 74.0))
        Viewport3DWidget._on_bridge_position(view, 0.0, 0.0, 0.0)
        # On the grid (G5x zero), not 74 mm above it.
        self.assertEqual(view.spindle_actor.position, (100.0, 200.0, -150.0))

    def test_g92_still_added(self):
        view = _view(g5x=(10.0, 20.0, -30.0), g92=(1.0, 2.0, 3.0), tool=(0.0, 0.0, 50.0))
        Viewport3DWidget._on_bridge_position(view, 5.0, 6.0, 7.0)
        self.assertEqual(view.spindle_actor.position, (16.0, 28.0, -20.0))


if __name__ == "__main__":
    unittest.main()
