# Interface themes

## Where colours come from

- `cnc_ui/theme.py` holds every colour, as a `Palette` dataclass per theme in
  `PALETTES` ("Dark Blue", "Blue" - the default - and "White").
- At import, `theme.py` picks the active palette and sets the module
  constants from it (`APP_BG`, `TEXT_COLOR`, `ACCENT`, the `*_STYLE`
  strings, ...). The active palette is:
  - the `LYEMNA_UI_THEME` environment variable when it names a palette
    (for screenshots and tests);
  - otherwise the saved choice: QSettings `interface/ui_theme`
    (org "Lyemna", app "LyemnaController");
  - otherwise the default.
  An unknown saved name falls back to the default.
- Widgets import the constants (`from ..theme import ACCENT`), and many
  build module-level stylesheets from them, so the values are bound when
  each module is imported. A new theme is applied by re-importing those
  modules and rebuilding the UI (see "Switching theme live" below).
- The semantic colours are not in the palette and are the same in every
  theme: axes, Play/Pause/Stop, rapid/arc/plunge moves, out-of-bounds,
  work offsets, the radial menu tints.

## Rules for new code

- Never write a colour literal in a widget. Add a constant (or a `Palette`
  field for a colour that must differ per theme) in `theme.py`.
  `tests/test_theme.py` fails on a `#rrggbb` or `color: white` outside
  `theme.py`, `icons.py`, `keyboard_themes.py` and `splash.py`.
- Which text colour to use:
  - `TEXT_STRONG` for emphasis on a neutral background (a selected tab, a
    hovered item). It is white in Dark Blue and near-black in White.
  - `ACCENT_TEXT` for text on `ACCENT` or another saturated colour.
  - `COLORED_TEXT` for the label on Play/Pause/Stop and checked toggles.
- Add a field to `Palette` → give it a value in **every** palette (the
  dataclass has no defaults, so a missing value fails at import).

## Checkboxes

Use `theme.CHECKBOX_STYLE` on every `QCheckBox`. Qt's own indicator
follows the desktop palette and was almost invisible on the dark panels.
The style draws a 20 px box with a 2 px `TEXT_MUTED` outline and an
`ACCENT` fill when ticked.

## Icons

The SVGs in `cnc_ui/icons` are drawn for Dark Blue: light lines
(`#e6edf8`, `#e5e7eb`, `#cfd6e4`, `rgb(227, 227, 227)`) and dark cut-outs
(`#0c1220`, `#1b2333`).

`widgets/icons.icon()` loads them as they are in Dark Blue. In another
theme it rewrites those colours in the SVG text to `ICON_COLOR`, `APP_BG`
and `BUTTON_BG`. Both attribute and `style=` forms are rewritten. The
result is rendered through a small `QIconEngine`, which also draws the
Disabled mode at 35 % opacity.

Load every icon through `icons.icon()` (or `icons.tinted_icon()` for a flat
colour), never `QIcon(path)`. New icons should use the same source colours.

The sidebar uses its own set, `nav_*.svg` (24 × 24 viewBox, stroke 1.6,
round caps, stroke `#e6edf8`), so its look stays consistent. The older
files (`atc.svg`, `probe.svg`, `settings.svg`, ...) stay for the other
screens that use them (Main panel's Rack, tool rack, page Settings
buttons). `tests/test_gcode_zoom.py` checks every sidebar icon exists and
that no two sections share one.

## Dialog backdrop

Every popup dialog dims the window behind it with black at
`message_dialog.BACKDROP_ALPHA` (150 of 255):

- `FramelessDialog` (all the app's dialogs): its own window covers the
  parent's window (`frameGeometry`), paints the dim, and centres
  `self.panel`; size a dialog through `self.panel` (the file browser's
  `_fit_to_host`), not the dialog. `center_on_host()` covers the window
  again after it resizes (a turned screen). Without a window behind, the
  dialog is just the rounded panel, as before.
- A separate backdrop window was tried first: xfwm4 stacked it under the
  main window, so the dim never showed. A child overlay can't do it: it
  can't blend with the 3D view (a native GL window) and comes out black
  there.
- See-through needs a compositor: `message_dialog.can_be_see_through()`
  asks libX11 (ctypes) whether `_NET_WM_CM_S<screen>` has an owner on
  X11 (xfwm4 does on the Pi); Wayland, Windows and macOS always can.
  Without a compositor the dialog paints a snapshot of the screen behind
  (taken before it shows), then the dim.
- `SettingsDialog` (not a QDialog): with a compositor it becomes a
  frameless, window-modal top-level window over the central widget (still
  its child, so a UI rebuild deletes it); otherwise the child overlay as
  before. The dim is painted in `paintEvent`: a stylesheet background
  isn't drawn on a translucent top-level window.

Tests: `tests/test_message_dialog.py`.

## Qt palette

`interface_config.apply_palette()` (called in `main.py` before the app
stylesheet) installs the theme as the application `QPalette`. Widgets that
set no colours of their own then follow the theme instead of the desktop's
qt6ct palette. One visible effect: slider fills use `ACCENT`.

## 3D view

`viewport3d.py` takes its background from `APP_BG`, and the grid and labels
from `GRID_MINOR_COLOR` / `GRID_MAJOR_COLOR` / `GRID_TEXT_COLOR`. The grid
is pre-blended over the background (no translucent render pass on the Pi).
The feed path (`toolpath_feed`) and already-run path (`toolpath_finished`)
are per theme, because white lines vanish on a white view.

## Keyboard themes

`keyboard_themes.py` variants are self-contained colour sets, independent
of the interface theme. "Classic" follows the interface palette; the
others keep their own colours (Navy Orange has its own light text, so it
stays readable under White). Arrow icons are tinted to each key's text
colour.

## Settings page

`widgets/theme_settings_page.py` shows the Interface section (a painted
preview of each palette, `interface_preview()`, the default first) above
the Keyboard section. Save writes the choice and emits `uiThemeChanged`;
the main window then calls `apply_ui_theme()` on the next event-loop pass
(the rebuild deletes the dialog that emitted the signal).

## Switching theme live

Restyling 300 `setStyleSheet` calls in place would mean a theme hook in
every widget. Instead the UI is rebuilt; the machine side is kept.

`CncMainWindow` is split:

- built once in `__init__`: the bridge, tool table, ATC/probe/TLS settings
  stores, plugin manager, post-GUI HAL runner;
- `_build_ui()`: every widget and its wiring, on a new central widget.

`apply_ui_theme()`:

1. Waits while `bridge.interp_idle` is false (program running or paused):
   tells the operator, then runs on the next `interpIdleChanged(True)`.
2. `machine_panel.stop_all_jogs()`: a held jog button or key can't send
   its release once deleted. Only jogs the UI started are stopped (a bare
   JOG_STOP outside manual mode would raise a LinuxCNC error).
3. Saves the section, keyboard visibility, loaded program path and the
   Problems/Output/Terminal entries (`machine_panel.log_snapshot()`).
4. `viewport.shutdown()` (stops timers, blocks queued renders, Finalizes
   the VTK window - a render on a released GL window segfaults in Mesa)
   and `topbar.shutdown()` (stops nmcli/bluetoothctl), then
   `takeCentralWidget()` + `deleteLater()`.
5. `theme_reload.reload_theme_modules()`: `importlib.reload` of
   `theme.py` and every module that imports it at module level, in
   dependency order (an AST scan of `cnc_ui`). Reload re-executes a module
   in its own namespace, so even old class objects see the new constants.
   Never reloaded (they don't depend on theme.py): the bridge, stores,
   ATC/probe/TLS logic, plugins, `ui_hal.py`, `qt_util.py`,
   `theme_reload.py`.
6. Installs the new Qt palette and app stylesheet, runs `_build_ui()`,
   `viewport.initialize()`, restores the saved state.
7. Re-sends state that is otherwise sent only on change:
   `store.changed.emit(store.settings)`, `tool_table.changed.emit()`,
   `bridge.replay_state()` (axes, limits, home position, units; clears the
   workspace/idle/outputs/limit-switch caches so the next poll re-sends
   them). The program is shown again in the views only; LinuxCNC keeps it.

Rules this needs from widget code:

- Connect signals of lasting objects (bridge, stores, tool table, plugin
  manager) to **bound methods**, or with `qt_util.connect_while(signal,
  owner, lambda ...)`. Qt drops a bound-method connection when the
  receiver is deleted, but a lambda stays connected and touches deleted
  widgets. `tests/test_theme.py` checks for lambdas on these signals.
- No process-wide singletons in a widget module: they are reset on reload.
  The UI's HAL component lives in `ui_hal.py` (HAL refuses a second
  `lyemna-ui`).
- Plugins are not reloaded; their pages are rebuilt through `create_page`.
  A plugin that wants the new colours should read `cnc_ui.theme.ACCENT`
  at call time rather than `from cnc_ui.theme import ACCENT` at import.

## Adding a theme

1. Add a `Palette(...)` to `PALETTES` in `theme.py`. Keep text contrast
   at least 4.5:1 against `panel_bg` and `button_bg`.
2. Run `LYEMNA_UI_THEME="<name>" QT_QPA_PLATFORM=offscreen ...` grabs of
   the pages (see docs/dev/screen-layout.md) and check every page.
3. Add the values to `docs/web-simulator.md`.

Later work (roadmap): palettes loaded from a validated JSON file (from a
plugin or a signed-in user), and Qt Designer `.ui` files reading the same
palette.

## "Saving settings" popup

The UI thread is blocked while Settings saves (files, generated G-code)
and while a rebuild runs (measured 9 s for a layout rebuild offscreen on
the Pi). Taps made then are queued and would land on whatever is under
the finger once the new UI is up. So:

- `SettingsDialog._on_save` emits `saveStarted` first and `saveFinished`
  last, in a `finally`, so a refused page or an error never leaves the
  popup up.
- `CncMainWindow._on_settings_save_started` shows
  `message_dialog.BusyDialog` (application modal, no buttons, `reject`
  ignored). `show_now()` shows and paints it before the work, with
  `processEvents(ExcludeUserInputEvents)`, so no tap runs early.
- `saveFinished` queues `_settle_busy` behind the 0 ms timers the save
  posted (`apply_ui_theme`, `apply_layout`, `apply_hal_editor`,
  `apply_toolpath_colors`), so the popup stays through the rebuild.
  `_settle_busy` then waits `BUSY_SETTLE_MS` (250) before
  `_close_busy`: the taps queued during the freeze are delivered in that
  time and land on the modal popup, which drops them.
- `self._busy` is on the window, which outlives the rebuild.
