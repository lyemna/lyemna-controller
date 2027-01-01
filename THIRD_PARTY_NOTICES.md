# Third-party software

The Lyemna Controller is GPL-2.0-or-later with the Lyemna Plugin
Exception (`LICENSE`, `PLUGIN-EXCEPTION.md`). It uses the software
below, which stays under its own license.

## Included in this repository

| Software | Where | License |
|---|---|---|
| rs274 (from LinuxCNC; Jeff Epler and others) | `third_party/rs274/` | GPL-2.0-or-later, text in `third_party/rs274/LICENSE` |

## Used, not included (installed on the system)

| Software | Used for | License |
|---|---|---|
| LinuxCNC 2.9 (`linuxcnc`, `hal`, `gcode` Python modules) | Machine control, HAL, G-code interpreter | GPL-2.0 (most of it GPL-2.0-or-later) |
| Qt 6 / PySide6 | User interface | LGPL-3.0 (or a commercial Qt license) |
| VTK | 3D views | BSD-3-Clause |
| NumPy | Calculations | BSD-3-Clause |
| Python | Runtime | PSF License |
| pyserial | `pendant.py`, `esp32_io.py` serial links | BSD-3-Clause |

## Used to build the documentation website (not part of the controller)

| Software | License |
|---|---|
| Sphinx | BSD-2-Clause |
| MyST-Parser, Sphinx Read the Docs theme | MIT |

## Built into the ESP32 firmware (`firmware/esp32_io`)

| Software | License |
|---|---|
| Arduino core for the ESP32 (platform `espressif32@6.9.0`) | LGPL-2.1-or-later |
| ESP-IDF (Espressif) | Apache-2.0 |

Qt is used as shared libraries, so you can replace it with your own
build, as the LGPL requires.

## Used by the CAD Kernel plugin (installed separately)

| Software | License |
|---|---|
| OCP (Python bindings for OpenCASCADE) | Apache-2.0 |
| OpenCASCADE Technology (OCCT) | LGPL-2.1 with the OCCT exception |

They are installed into the plugin's own environment
(`plugins/.cad_kernel.data`) from pinned versions in
`builtin_plugins/cad_kernel/requirements-cad.txt`, and can be replaced.

For Ask Claude (Nodes view), installed on request into
`plugins/.cad_kernel.data/claude-sdk` from
`builtin_plugins/cad_kernel/requirements-claude.txt` (pinned, hashed):

| Software | License |
|---|---|
| anthropic (Claude SDK) | Apache-2.0 |
| opentelemetry-api | Apache-2.0 |
| httpx2, httpcore2, idna | BSD-3-Clause |
| typing-extensions | PSF-2.0 |
| sniffio | MIT OR Apache-2.0 |
| pydantic, pydantic-core, anyio, jiter, h11, annotated-types, typing-inspection, docstring-parser, truststore | MIT |

## Ideas only, no code

ncSender and its ncCAM plugin (github.com/siganberg, GPL-3.0) inspired
some of the UI and ncCam's workflow. No code was copied from them.
