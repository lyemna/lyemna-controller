# Licensing

## What is under which license

| Part | License | Files |
|---|---|---|
| The controller (everything not listed below) | GPL-2.0-or-later with the Lyemna Plugin Exception | `LICENSE` (GPLv2 text), `PLUGIN-EXCEPTION.md` |
| Lyemna's plugins (`builtin_plugins/*`, `examples/plugins/*`) | GPL-2.0-or-later with the Lyemna Plugin Exception (commercial until January 2027) | `LICENSE` in each plugin folder |
| `third_party/rs274` (LinuxCNC) | GPL-2.0-or-later | `third_party/rs274/LICENSE` |
| Software used but not included | their own | `THIRD_PARTY_NOTICES.md` |

SPDX identifiers at the top of each source file:

- controller: `GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception`
- Lyemna plugins: the same
- vendored rs274: `GPL-2.0-or-later` (its authors' notice kept below)

The generated `.ngc` files have no header (their header has a fixed
length, see CONTRIBUTING.md), and data files (sample programs, STEP, JSON,
pictures) fall under the root license unless they say otherwise.

## Why GPL-2.0-or-later

The controller imports LinuxCNC's Python modules (`linuxcnc`, `hal`,
`gcode`), which are GPL-2.0, and includes GPL-2.0-or-later code
(`third_party/rs274`). A program built that way must be distributed
under a GPL-2.0-compatible license, so the controller is GPL-2.0-or-later
(the "or later" keeps it compatible with GPL-3.0 code too).

## Why a plugin exception

Plugins are Python modules imported into the controller's process, so
without an exception a plugin could be seen as part of one GPL program
and could not be sold closed. The exception (written on the model of the
GPL linking exceptions) lets a plugin that uses only the plugin
interface keep its own license. It can only grant what Lyemna holds the
copyright for: it says nothing for LinuxCNC or rs274, so a closed plugin
must not import `linuxcnc`, `hal` or `third_party` itself; it goes
through `context.machine` and the other plugin APIs.

Contributors agree to the same exception for their changes
(`CONTRIBUTING.md`, with a DCO sign-off), so it stays valid for the
whole controller.

`plugin.json` has an optional `license` (`cnc_ui/plugins/manifest.py`,
at most 80 characters), shown as plain text in Settings › Plugins.

## Adding headers

New files: copy the two lines from `CONTRIBUTING.md`. The headers were
added in one pass that skips files already carrying
`SPDX-License-Identifier`, keeps a shebang first, and leaves the
generated `.ngc` files, `nc_files/`, `tests/fixtures/` and
`dev_workspaces.ini` alone, and `examples/hal/` (the HAL editor's own
output, checked byte for byte by `tests/test_hal_graph.py`).
