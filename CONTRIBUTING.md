# Contributing

Thank you for helping. Before you send a change, please read this.

## License of your contribution

By sending a contribution (pull request, patch), you agree that it is
licensed under the same terms as the file it changes:

- controller files: GPL-2.0-or-later **with the Lyemna Plugin Exception**
  (`LICENSE`, `PLUGIN-EXCEPTION.md`), so that plugins keep the right to
  their own license;
- plugins in `builtin_plugins/` and `examples/plugins/`: the same terms
  (`LICENSE` in each folder).

Sign each commit off (`git commit -s`) to certify the Developer
Certificate of Origin (https://developercertificate.org/): you wrote
the change, or have the right to send it under these terms.

## New files

Start every new source file with its license and copyright, like the
others:

```python
# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2026 Your Name
```

Lyemna owns the copyright of the controller and of its plugins. Keep
the Lyemna line in the files you change; add your own line only in a
file you wrote.

Use `;` instead of `#` in `.ngc` files. Don't edit the files the UI
generates (see "Generated files" below).

## Rules

### Safety: this software moves a real machine

- Ask for confirmation before any action that moves the machine or drops a
  tool.
- Never leave the machine armed after a bad setting: when a check fails,
  the feature goes to its safe mode (the tool changer falls back to
  Manual, for example).
- G-code routines move in machine coordinates (`G53`) and switch valves in
  step with the moves. `tests/test_atc.py` and `tests/test_probing.py`
  check them.
- The screen is not a safety device: never rely on it to stop a machine.

### Many kinds of machine

The controller drives a 3-axis router today, and mills, lathes, plasma
tables and 5-axis machines are planned. Don't write "three axes, XYZ" into
the code: read axes, joints and kinematics from the ini and the bridge.

### Generated files

The app writes these files again by itself. Don't edit or commit them:
`subroutines/lyemna_atc_settings.ngc`, `lyemna_atc_pocket.ngc`,
`lyemna_probe_settings.ngc`, `lyemna_tls_settings.ngc`,
`lyemna_macro_<id>.ngc`, and the `*_settings.json` files. Their header has
a fixed length, because LinuxCNC remembers where a subroutine starts.

### Interface

- Colours come only from `cnc_ui/theme.py`, and icons are loaded with
  `widgets/icons.icon()`, so that every theme works.
- The widgets are built again when the theme changes. Connect signals of
  the bridge and the settings stores to bound methods, or with
  `qt_util.connect_while`, never to a bare lambda.
- It is made for touch: buttons at least about 34 px tall, and nothing that
  needs the mouse to hover.
- It must fit a 1920 × 1080 screen. Pages in the right column scroll; a new
  page must not make the window taller.

### Security

- Check every input: settings files, G-code fields, plugin manifests,
  serial lines.
- Write files atomically, and give nothing more rights than it needs.
- Add no dependency without a pinned version and a good reason, and list it
  in `THIRD_PARTY_NOTICES.md` with its license.
- Copy no code under GPL-3.0 only, or under a license you aren't sure of.

### Code and documentation

- Only `cnc_ui/linuxcnc_bridge.py` talks to LinuxCNC. Everything else uses
  its signals and methods.
- Keep logic in modules without Qt, so it can be tested, and add tests.
- Comments explain *why*, not *what*.
- With each change, update the manual (`docs/user/`, plain words), the
  developer notes (`docs/dev/`) and `docs/CHANGELOG.md`.

### Where things are

| Folder | What |
|---|---|
| `cnc_ui/` | the app; `main_window.py` connects everything |
| `cnc_ui/widgets/` | one file per page or panel |
| `cnc_ui/nccam/` | ncCam: STEP file to G-code |
| `builtin_plugins/cad_kernel/` | the 3D design |
| `cnc_ui/plugins/`, `examples/plugins/` | the plugin system, and examples |
| `subroutines/` | G-code routines: tool change, probing, tool length |
| `tests/`, `tools/` | the tests, and the developers' scripts |

## Tests

Run the tests before you send a change:

```
python3 tools/run_tests.py            # everything, a few minutes
python3 tools/run_tests.py zones      # only the files named like this
```

The tests need `sudo apt install python3-pyside6.qttest` too. Those listed
in `tests/known_failures.txt` already fail today; there must be no other.

## How to send a change

1. For anything big, open an issue first, so we can agree on the idea.
2. Fork the repository, make a branch, and try your change in the
   simulation (`linuxcnc lyemna_sim.ini`).
3. Open a pull request with one subject. Say how you tested it, and
   whether it can move a machine.
4. The tests run by themselves; a maintainer reviews it.

Also see `CODE_OF_CONDUCT.md`, and `SECURITY.md` for security problems.
