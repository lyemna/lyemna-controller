# Top bar status badges

`cnc_ui/widgets/topbar.py`, wired in `MainWindow._wire_signals()`.

## Design and ncCam: the project strip

`project_bar.ProjectBar` sits after the machine name with stretch 1,
hidden. Its Start button (`home_btn`, the strip's `start_btn`) is put in
the top bar's own row right after the brand, shown only in document
mode. `MainWindow._on_section_selected` calls
`set_document_mode(section in ("Design", "ncCam"))`: the strip shows and
the machine readouts hide (`_status_widgets()`: newest problem,
Problems, CPU, RAM, unit, MPG, Probe, TLS, Wi-Fi, Bluetooth, clock);
`document_version_label` (the version) shows on the right in their
place and the left `version_label` hides (no machine name), and the gaps between them go to 0
(`_apply_spacing`). `set_compact` keeps the left machine name hidden
while the strip shows. A design view may add File menu entries:
`ProjectBar.extra_actions` (set by the controller to `file_actions`) is
asked each time the menu opens and its `(text, callback, enabled)`
entries go before Close Project (the CAD Kernel's Export STEP…). `widgets/project_controller.py` drives it;
see `docs/dev/projects.md`.

## Brand chip

`_brand()`: the chip in `BRAND_BG`, the name in `BRAND_TEXT`, the head
from `_logo_pixmap(LOGO_INK, size, ratio, fill=LOGO_FILL)`: the file's
white inside painted `LOGO_FILL` (dark blue in the dark themes, white in
White), its strokes `LOGO_INK`, the transparent outside kept (theme.py
`brand_bg`, `brand_text`, `logo_fill`, `logo_ink` per palette).

## Menu, Problems and unit buttons

- **Menu** (`menu_btn`, `icons/menu.svg`, 40 × 34) first, before the
  brand: `sidebarToggled` → `MainWindow._toggle_sidebar` hides / shows
  `self.sidebar`. `_sidebar_hidden` lives on the window, so a rebuild
  (theme, layout) keeps it. At start it follows
  `interface_config.load_sidebar_at_start()` ("shown" / "hidden",
  anything else is shown; Settings › Interface › Page buttons at start,
  `sidebarAtStartChanged` applies a new choice at once). The menu button
  and F-keys still reach everything with it hidden.
- **F1–F12** (`MainWindow._section_shortcuts`, made once in `__init__`,
  window shortcuts): `SideBarWidget.section_names()[n]` (the buttons'
  order, the HAL button only when enabled), the first
  `SideBarWidget.SHORTCUT_COUNT` = 12; ignored while the Settings window
  is open. Each button's tooltip names its key.
- **Newest problem** (`last_problem_label`, `_ElidedLabel`): takes the
  bar's stretch, right-aligned, `STATUS_HIGH`, one line elided to its
  contentsRect (minus the padding), full text as tooltip; a tap emits
  `problemsRequested`.
- **Problems** (`problems_btn`) with a `machine_panel.CountBadge` placed
  right after the word. `MachinePanel.problemsChanged(count, newest,
  new)` drives both (`set_problems`; emitted on log, Clear and
  `restore_logs`, which now also carries `last_problem`); `new` blinks
  the badge. `problemsRequested` → `MainWindow._show_problems`: Machine
  section, then `MachinePanel.show_problems()` (the console's Problems
  tab).
- **Unit** (`unit_btn`, a QPushButton), after RAM and just before MPG
  (8 px before, 6 px after; 14 px after the Problems button):
  `UNIT_MM_COLOR` (`accent`) with `UNIT_MM_TEXT` (`accent_text`) /
  `UNIT_INCH_COLOR` (`UI_ORANGE`) with `#1b2333`; fixed width from the
  bold text + 28 px. `unitToggleRequested` →
  `MainWindow._toggle_units`: refused with a problem while
  `bridge.interp_idle` is False, otherwise `bridge.mdi("G20" / "G21")`
  (no confirmation: it moves nothing). LinuxCNC reports the new
  `program_units`, which `unitsChanged` brings back to the button; the
  simulated bridge handles G20 / G21 in `_simulate_mdi`.

## Probe and TLS badges

Two separate facts, from `bridge.probeStatusChanged(installed, hit)` and
`bridge.tlsStatusChanged(installed, hit)`, emitted on every status poll
(both through `LinuxCNCBridge._device_status`; the top bar draws both with
`_device_status_view`). Rows below say Probe; TLS is the same with "TLS":

| installed | hit | Badge |
|---|---|---|
| no | (ignored) | `Probe: OFF`, OFF badge (`app_bg`, text `text`) |
| yes | no | `Probe: ON`, `TOOLPATH_RAPID_COLOR` `#ffab40` (rapid-move trace, same as MPG ON), text `#1b2333` |
| yes | yes | `Probe: ON`, `STATUS_HIGH` red `#eb5757`, text `#1b2333` |

Red for a hit: outside a probing
cycle a hit means the stylus is touching something, or the probe is
unplugged / off (it reads as hit), and the operator should look.

### ini keys (`[DISPLAY]`)

- `PROBE_INSTALLED` = `YES` / `NO` / `AUTO` (unset or anything else =
  `AUTO`). `AUTO`: installed when a HAL signal with a writer is netted to
  `PROBE_PIN` (`hal.pin_has_writer`).
- `TLS_INSTALLED` = `YES` / `NO` / `AUTO`, `TLS_PIN`: the same for the
  tool length sensor. `TLS_PIN` has **no default** (unset = no TLS);
  `bridge.tlsChanged` (raw pin value) stays for the Manual page.
- `PROBE_PIN`: the probe's input, read for "hit". Default
  `motion.probe-input`. A malformed name (not `[A-Za-z0-9_.-]`, max 64
  chars) is logged and treated as no probe.

### Why

- An unconnected `motion.probe-input` is how LinuxCNC says "no probe": the
  sim and a machine without one read `--` with no setting needed.
- On the EL7 machine `motion.probe-input` is the OR of the TLS and the 3D
  probe (`EL7_machine.hal`, `or2.1`), so `lyemna_machine.ini` sets
  `PROBE_PIN = not.7.out`, the probe's own signal; pressing the TLS doesn't
  light the Probe badge.
- `PROBE_INSTALLED` covers what HAL can't tell: a wireless probe whose
  receiver is always wired, or forcing the badge on in the sim.
- `hal.pin_has_writer` needs a HAL component in the process; the top bar's
  `lyemna-ui` component (`ui_hal.component()`) provides it. Before it
  exists, or with no HAL at all (Windows sim), detection reads "no probe";
  only `PROBE_INSTALLED = YES` shows one there (never hit).
- `lyemna-ui` has two pins: `mpg-on` (bit IN, the MPG badge) and
  `error` (bit OUT, `ui_hal.set_error`). The bridge sets `error` when the
  error channel brings an `NML_ERROR` or `OPERATOR_ERROR`, and clears it
  on the poll's edges: the machine turned on, or the interpreter leaving
  idle (a program or MDI started). It is an edge, so an error while the
  machine stays on keeps the pin on until then. HAL files use it for a
  stack light or a buzzer (`examples/hal/esp32_stack_light/`).
- `bridge.probeChanged` (`stat.probe_val`) is unchanged: the Probe and
  Manual pages and the probing routines still use the motion input.
- Other machine types: a lathe, plasma or robot without a probe leaves
  `motion.probe-input` unconnected and shows `--`.
