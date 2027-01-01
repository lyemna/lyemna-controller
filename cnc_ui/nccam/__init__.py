# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""ncCam: from a STEP part to a G-code program for this machine.

No Qt in this package (the page is cnc_ui/widgets/nccam_page.py), so the
whole chain is testable on its own (tests/test_nccam.py):

- step_reader: STEP (ISO 10303-21) file -> triangle mesh with its faces
- model: orient the part, find pockets, holes and the outline
- heightmap: the part as a height grid, tool reach, distance fields
- materials: feeds and speeds per material and tool
- planner: operations -> toolpaths
- gcode: toolpaths -> LinuxCNC G-code
- simulate: material removal on a height grid, and the checks

See docs/dev/nccam.md.
"""
