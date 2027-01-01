# Screen layout: landscape, portrait (kiosk) and desktop

Settings › Interface › **Screen layout** picks how `CncMainWindow`
arranges its widgets:

| Key | Name | Made for |
|---|---|---|
| `landscape` (default) | Landscape | 1920 × 1080, window 1910 × 1010 |
| `kiosk` | Portrait (kiosk) | 1080 × 1920, window 1080 × 1910 |
| `desktop` | Desktop (mouse) | a monitor with a mouse and keyboard: landscape's arrangement at 0.75 size |

## Where it lives

- **Setting:** `interface_config.LAYOUTS`, `load_layout()` and
  `save_layout()`. It is stored as QSettings `interface/layout`. An
  unknown or hand-edited value loads as the default, and saving an
  unknown key raises.
- **Settings page:** `InterfaceSettingsPage` shows two toggle buttons.
  The choice stays pending until Save. Save writes it and emits
  `layoutChanged` last, because the rebuild deletes the page.
- **Main window:**
  - `_build_ui()` makes the same widgets in both layouts and groups them:
    `left_container` holds the left views and the fixed side, and
    `right_container` holds the stack, the keyboard and the Show Keyboard
    button.
  - `_arrange_landscape()` or `_arrange_kiosk()` then places the groups.
    Landscape puts the two columns in a `QSplitter` (`self._split`; None
    in kiosk). `_apply_pages_width()` locks the right column at 850 px
    (the keyboard's width; handle disabled) unless the keyboard mode is
    "off". Then the handle is enabled (12 px, `BORDER`) and the column
    takes 550-1400 px. All pages share one width,
    `interface/pages_width`, so the column doesn't jump from page to
    page; only Design has its own (`pages_width_design_panel`, its plugin 3D
    panel down to 360 px). Until the slider moves, the width is
    `PAGES_WIDTH_START`, the minimum (550; Design 360), so the 3D
    view is as large as possible. A
    drag saves the width 500 ms after the last move
    (`interface_config.load_pages_width` / `save_pages_width`, clamped),
    and `closeEvent` saves a drag still waiting for that: the next start
    opens at the last slide. (For a while every start went back to the
    start width; the operator preferred the last slide kept.)
    Every window resize applies the width again (`resizeEvent` →
    `_reapply_pages_width`, a 0 ms timer so the splitter has its new
    size): the window is shown small, then maximized, and the splitter
    gave the pages their size hint (~730 px) with only the growth going
    to the 3D view. Skipped while a drag waits to be saved and in Help's
    or the 3D view's fullscreen.
    The operator chose the smallest width as the start and 550 px as the
    minimum (500, 600, 620 / 640 and 580 were tried). The Machine page
    fits down to 550 px since its jog groups stretch (Zones with the jog
    570).
    The Probe page was made to fit 550 px later: routine buttons 96 × 80
    (were 118 × 88, which overlapped), a two-row header, Centers' groups
    stacked, field hints 170-330 px instead of a fixed 330, Calibrate's
    tip line under its fields (536 px at least).
    Before that change, an offscreen check (each page and tab shrunk
    until a widget is squeezed, leaves its parent or overlaps a sibling)
    found Machine, Program, Tools, Probe, Zones (with the jog) and Help
    need 640-750 px to fit untouched; ATC, Calculator, ncCam, Settings
    and Plugins fit narrower.
    Help's fullscreen calls it on the way back.
  - Because the groups are the same in both layouts, the fullscreen modes
    (`_set_viewport_fullscreen`, `_set_help_fullscreen`) work unchanged.
    The only difference: Help's fullscreen doesn't touch the column width
    in kiosk mode.
- **Section buttons:** `SideBarWidget(horizontal=True)` lays the section
  buttons out as one row. The buttons share the width (at least 64 px
  each) and are 58 px tall. In landscape the sidebar keeps its column.

## Desktop (mouse)

The landscape arrangement (`self._kiosk` is False), with these
differences:

- **Size: Qt's global scale** (`cnc_ui/ui_density.py`). `main.py` calls
  `ui_density.configure_environment(load_layout(), load_zoom())` before
  the QApplication: Desktop sets `QT_SCALE_FACTOR` to `SCALE` (0.8) times
  the zoom (below), with `LYEMNA_UI_SCALE` and `LYEMNA_DESKTOP` (ours, so
  a scale set by hand isn't taken for ours; a `QT_SCALE_FACTOR` set by
  hand is left alone). Every size,
  hand-placed label, icon, painted canvas and the 3D view scale
  together. `ui_density.scale()` reads the run's scale back from the
  environment (so modules a theme change reloads see it too).
- **Readable text**: at 0.8 the 11-13 px captions show at 9-10 px.
  `ui_density.install(app)` replaces `QWidget.setStyleSheet` and
  `QWidget.setFont` (inherited by every widget) with ones that raise
  every font so it shows at least `MIN_TEXT_PX` (11) on the screen, never
  larger than at full scale (`raised_text_px`), before Qt sees it:
  stylesheets (`font-size` / `font`, px or pt) and fonts set on a widget.
  The `/*lyemna-text*/` mark tells a style read back from the widget; the
  code's own is kept as a property (`own_stylesheet`). Qt's setters stay
  in place at full scale. A style given to a constructor
  (`QLabel(styleSheet=...)`) or as a Qt property is not raised: call
  `setStyleSheet`. It was an application event filter
  that restyled each widget after Qt had: every widget styled twice and
  every event in Python, 16-17 s to the first picture on the Pi 5 instead
  of 7-8 s. A widget that measures text in a fixed
  font must measure the font it really gets (`ensurePolished()` first,
  as the CAD Kernel ribbon does since 0.35.4).
- **Size and icons at the next start**: saving the layout switches the
  keyboard mode at once (no on-screen keyboard; the value prompts,
  `message_dialog.TextPromptDialog`, read `is_desktop()` when opened and
  leave out their own keyboard); Desktop's scale and its
  icon controls come at the next start, with the zoom note ("from the
  next start", Restart now in the simulation). See "UI zoom" below for
  why the scale is not changed live any more.
- **Controls of their own** (read `interface_config.is_desktop()` when
  built, so at the next start): the 3D view's view
  and camera buttons are icons with the name in the tooltip, 40 x 36
  with 16 px icons (`viewport3d._icon_only`, `ICON_BUTTON_SIZE`,
  `ICON_PX`; new icons `view_top/front/side/perspective.svg`). The CAD
  Kernel plugin's Design view does the same (`view._desktop_icons`,
  0.35.4), with text buttons on an older controller;
  Play / Pause / Stop have the label beside the icon in a 40 px bar
  (`_DESKTOP_PLAY_*`); the tool rack keeps its touch size on the screen
  (`tool_rack._px` → `ui_density.touch_px`), its slots read from across
  the machine.
- **No on-screen keyboard**: `interface_config.effective_keyboard_mode`
  gives "off" in desktop. The window keeps the saved mode
  (`_keyboard_saved`) and uses the effective one (`_keyboard_mode`), so
  going back to a touch layout brings the keyboard back. The Interface
  page disables the keyboard buttons while Desktop is picked.

Tried first and dropped: an event filter that shrank each widget's sizes
and stylesheet at polish (0.75, text 0.85). Labels placed by hand inside
buttons (bottom panel, Home and zero buttons), sizes the code sets again
later, pixmaps and fixed heights measured before polish (the CAD ribbon)
stayed at touch size and were cut off. Qt's scale has none of those gaps.

Measured offscreen at 0.8 (Blue): the bottom panel's labels, the Machine
page's Home / zero buttons and the CAD ribbon's names all fit. Whole
window built unshown at the first version's 0.75 needed 612 px of height
instead of 824; at 0.8 about 660, so a 768 px tall monitor fits.

Tests: `tests/test_ui_density.py` (environment, scale validation,
`touch_px`, the text floor on stylesheets, points and widgets, the
layout setting, the keyboard rule, the Interface page, the icon-only
buttons).

## UI zoom (Ctrl + / Ctrl − / Ctrl 0): at the next start

`interface_config.load_zoom` / `save_zoom` (QSettings `interface/zoom`,
percent, `ZOOM_MIN` 60 .. `ZOOM_MAX` 150 in `ZOOM_STEP` 10; anything else
clamped, a non-number is 100). The UI scale is
`ui_density.scale_for(layout, zoom)` = `(Desktop ? SCALE : 1) x zoom / 100`
(within 0.4 .. 1.5), set **once, at start**, through `QT_SCALE_FACTOR`
(`configure_environment`, before the QApplication).

- Shortcuts: `QKeySequence.ZoomIn` (Ctrl + and Ctrl =), `ZoomOut`,
  `Ctrl+0`, application-wide, made once in `__init__` → `_step_zoom`
  saves → `_zoom_changed` → a 350 ms timer (holding Ctrl + shows one
  note) → `_apply_zoom` → the zoom note: "from the next start", with
  Restart now where that is safe (no LinuxCNC session: `_can_restart`).
  Back to the size the run started with, the note just shows the percent
  (`_scale_differs`).
- Settings › Interface › Zoom: − / value / +, saved at Save
  (`zoomChanged` → `_zoom_changed`).
- Restart now: `restart_requested` → close without the Shut Down
  question → `main.py` runs the same command again (`os.execv`; on
  Windows a new process). The restarted run inherits the environment:
  `configure_environment` removes a `QT_SCALE_FACTOR` equal to our
  `LYEMNA_UI_SCALE`.
- The text floor (`_TextFloor`, Desktop's small text kept readable) is
  installed at start for the run's scale.

**Why not live any more.** Until 1.0.1 the zoom and Desktop's size were
changed while the app ran, through Qt's private
`QHighDpiScaling::setGlobalFactor` (ctypes, by its C++ symbol), with
every native window nudged and the window re-maximized. On the Pi it
took up to 30 s with the rebuild, and it left copies of old panels on the
screen (the 3D view and the 33 panels over it were native windows, which
keep their old pixels). The operator asked for it to go: Qt supports the
scale only at start, so that is where it is set now.

## The 3D views: no native windows

VTK's Python `QVTKRenderWindowInteractor` is a native window (VTK draws
straight into its `winId`). Qt can't paint over a native window, so
every panel over the 3D view (DRO, view buttons, rack, Play bar...) had
to become a native window too: 33 of them. Native windows don't follow
Qt's own painting: on a resize, a move or a scale change they kept their
old pixels and size (copies of old panels), and each one made moving
the window's parts slow.

`widgets/vtk_gl_widget.py` (`VtkGLWidget`, made by `make_vtk_widget`) is a
`QOpenGLWidget`: VTK renders into its own framebuffer
(`vtkGenericOpenGLRenderWindow`, the window of C++'s
`QVTKOpenGLNativeWidget`, which VTK's Python packages don't include), and
`paintGL` copies the picture into the widget's framebuffer, so Qt
composes it with the panels like any widget. Now: 0 native windows.

- Rendering only in `paintGL`, around which VTK's cached GL state is
  reset (Qt changed it) and its depth test set to `GL_LEQUAL` (Qt leaves
  `GL_LESS`), then `BlitDisplayFramebuffer` into
  `defaultFramebufferObject()`. While painting, VTK's
  `WindowMakeCurrentEvent` must not call `makeCurrent()` again: it
  rebinds Qt's framebuffer in the middle of VTK's frame (a black
  picture).
- VTK's render requests (the interactor styles while orbiting, the app's
  `Render()`) become a Qt `update()`: the interactor's own rendering is
  off (`EnableRenderOff`) and its `RenderEvent`, which
  `vtkRenderWindowInteractor::Render()` fires for exactly this, asks for
  the paint. Several requests in one pass make one paint.
- Mouse, keys, timers and cursors use VTK's own
  `QVTKRenderWindowInteractor` methods, taken as they are (no copy).
- OpenGL 3.2 core, depth 24, stencil 8 (`surface_format`), per widget.
- `Finalize()` releases VTK's GL resources with the context current
  (the views' `shutdown`); a lost context (the widget moved to another
  window) releases them too and `initializeGL` starts again.
- `LYEMNA_VTK_NATIVE=1` gives VTK's native widget back (a GL driver
  that can't do the composited one).
- **A fractional scale: VTK's native widget.** With a QOpenGLWidget in
  it, Qt 6.8 draws the whole window through OpenGL, and at a fractional
  scale (Desktop's 0.8, a 125 % Windows screen) every small repaint lands
  short. In the app: a value field (the CAD Kernel's Radius) kept showing
  its old text while typed in, a hover colour stayed on a sidebar button,
  a band of the old page stayed after a page change, the 3D view's panels
  didn't follow. Reduced to a plain window on the Pi (a QOpenGLWidget and
  line edits at `QT_SCALE_FACTOR=0.8`: the fields showed their old text;
  without the QOpenGLWidget, or at scale 1: right), captured from the
  real X11 screen (`QScreen.grabWindow(0)`; `widget.grab()` repaints
  everything and can't show it). So `make_vtk_widget` gives VTK's native
  widget at a fractional ratio (`native_wanted`), as `main` did: Qt makes
  the panels over it native (28), the window stays a plain raster one.
  Landscape and Portrait (scale 1) keep the composited widget.
  `LYEMNA_VTK_NATIVE=0` forces the composited one at any scale; then
  `repaint_window_if_fractional` / `FractionalRepaint` (a filter on the
  two columns and the left stack, page changes, and a second repaint
  150 ms after the last change) clear the page-change bands, but not the
  small repaints: that mode is for trying a newer Qt.
- The CAD Kernel plugin's 3D view uses it too (0.43.0), with VTK's widget
  on an older controller.
- Offscreen (`QT_QPA_PLATFORM=offscreen`, the tests) there is no OpenGL:
  the widget is built but draws nothing. Checked on the Pi's X11 display
  (V3D, OpenGL 3.2 core, Mesa 25): a cone and the machine viewport drawn,
  mouse orbit, resize with repaint in 81 ms.

## Kiosk arrangement

```
top bar
left_container   (stretch 5)   3D view / ncCam / Design / Zones, then Spindle / Feed / Main
sidebar row      (64 px)
right_container  (stretch 4)   page (scrolls), keyboard 270 px
```

The pages already scroll vertically (`stackside.VerticalScrollArea`), so
the height is shared 5 : 4: on a 1080 × 1920 screen the 3D view gets
about 700 px and the page about 500-520 px above the keyboard. The kiosk
Machine page (see below) needs 431 px at least (its console tabs shrink,
587 px at ease), so it shows whole. Tried and dropped: 3 : 2 (the old
Machine page scrolled), 5 : 7, 4 : 5 and 1 : 1 (3D view too small). The kiosk's minimum
central size is about 890 × 934 px, so it also fits a landscape monitor
for testing.

## Switching

`apply_layout()` switches live, without a rebuild (`_switch_layout`):

- The two columns (`left_container`: 3D view and Spindle / Feed / Main;
  `right_container`: pages and keyboard) stay in **one splitter for the
  whole run** (`_body_split`, in `_body`). Landscape: horizontal, the
  sidebar in `_body_row` left of it, the handle slides the pages' width
  with the keyboard Off (`_split` is the splitter). Portrait: vertical,
  the sidebar row inserted between the columns, handles off, heights 5 : 4
  (`_apply_kiosk_split`, again on resize; `_split` is None).
- Only the sidebar is made again (`_replace_sidebar`): a column or a row,
  the same buttons, the same one checked, its two signals connected. It
  leaves the splitter first (`setParent(None)`), as a splitter keeps a
  hidden child's slot.
- Then the keyboard mode (`_apply_keyboard_mode`, which also puts the
  Machine page's DRO beside the jog in portrait), the window's size
  (`_fit_window_to_layout`), the pages' width and a full plugin page.
- Nothing else is deleted: the 3D view keeps its scene and camera, the
  program stays loaded, a held jog keeps its button. So it also runs
  while a program runs.
- **Two things that made it slow, avoided:** moving a column to another
  parent makes Qt visit each of its thousands of widgets (about 1 s per
  column on the Pi), and so does setting a stylesheet on the splitter.
  The splitter's stylesheet covers both orientations
  (`QSplitter#bodySplit::handle:horizontal` / `:vertical`) and is set once.
- Measured on the Pi (whole window, hidden on its X11 display, the
  bridge's simulation): landscape → portrait 0.32 s, portrait →
  landscape 0.18 s, landscape → desktop 0.07 s (Desktop's size: next
  start). Before: a rebuild of the whole UI plus the live scale, up to
  30 s, with old pictures left on the screen.
- **Window size:** `_fit_window_to_layout()` sizes the window for the
  layout, kept inside `screen.availableGeometry()`. A maximized or
  fullscreen window keeps its size. `main.py` shows the window maximized
  (`showMaximized`): shown at the fitted size, it was resized again once
  its frame was known, and the 3D view jumped from small to large at
  start.

A theme change still rebuilds the UI (`apply_ui_theme` →
`_request_rebuild` → `_rebuild_ui(reload_modules=True)`): the colours are
read when the modules are imported. It waits while a program runs; the
section, the logs, the program and a hidden keyboard are kept.

## Building the UI fast

Measured on the Pi 5 (whole window hidden on its X11 display, the
bridge's simulation, no profiler), `main` → this branch:

| | before | now |
|---|---|---|
| `CncMainWindow()` (every widget) | 7.9 s | 2.7 s |
| first show | 1.8 s | 1.3 s |
| theme change (`_rebuild_ui`) | 23 s | 4-5 s |

What cost the time, and the rule each gave:

- **Python event filters on the application.** One sees every event of
  the app: about 100 000 while the UI is built, a few µs each in Python
  (`event.type()` makes an enum object). The spin boxes' filter alone
  doubled the build. Now `interface_config.hide_spin_buttons` installs a
  `QProxyStyle` (`_NoSpinButtonsStyle.polish`, called once per widget
  style change; base style by name, pixel-identical), and the HAL hints
  filter sits on the tagged buttons only (`hal_hint_filter.tag`, one
  shared filter kept on the QApplication; a tooltip event a child label
  doesn't take goes up to the button's filters). **Don't add a Python
  filter on the application**; the jog keys' (`MachinePanel.bind`, after
  the build) is the only one.
- **The old UI restyled before it went.** `_rebuild_ui` set the new app
  stylesheet while the old widgets were still alive (`deleteLater`):
  Qt restyled them too (8 s), and `takeCentralWidget` restyled the old
  tree once more as it left the window (1.4 s). Now the old central
  widget is deleted at once (`shiboken6.delete`): safe because rebuilds
  run from a 0 ms timer, never from a slot of the old widgets.
- **Built subtrees moved under other parents.** A widget tree moved
  under a styled parent is styled again. `_build_ui` makes the body
  splitter and the two empty columns first and builds every part in its
  column; the pages are built inside their scroll areas
  (`VerticalScrollArea.around(make_page, parent)`, the Settings pages
  through `SettingsDialog._in_area`). Build new widgets in their place.
- **The same stylesheets again.** The tool rack set three to five
  stylesheets per slot three times per refresh; now `_restyle` sets one
  only when it changed, and `_update_slot` applies a slot's state once.
- **theme_reload's import graph** (`ast` of ~140 files, 1.4 s) is kept
  in memory and in `theme-imports.json` in the state folder, read again
  only when a file's time or size changed (and checked when read back).

Left: the Settings panel is still built with the UI (0.5-0.9 s; its
pages are bound to the stores and the plugin manager in
`_wire_signals`), and the first show (polish and first paint) is 1.3 s.

## On-screen keyboard modes

`interface_config.KEYBOARD_MODES`, saved as `interface/keyboard_mode`:
`shown`, `typing`, `off` (default: the controllers have a real keyboard). The old `has_keyboard = true` loads as
`off` and is removed at the next save. Settings page: three toggles,
`keyboardModeChanged(str)` at Save; the main window's
`_on_keyboard_mode` applies it at once.

- `shown`: as before; the keyboard's hide key leaves the Show button.
- `typing`: `QApplication.focusChanged` (connected once in `__init__`,
  so it survives rebuilds) shows the keyboard when `wants_keyboard()`
  (`widgets/keyboard.py`: editable line edits, spin boxes, text edits,
  editable combos; read-only text doesn't count) gets the focus in this
  window, then scrolls the field back into view, since the pages just got
  shorter. Leaving the fields starts a 250 ms timer; it hides the
  keyboard only if no field has the focus by then and no mouse button is
  down, so the focus passing between fields doesn't flicker and the pages
  never move under a finger still pressing. No Show button.
- `off`: keyboard and Show button hidden, `_show_keyboard` does nothing,
  and the slider between the columns is free (above).

Tests: `tests/test_keyboard_mode.py` (modes, focus, timer, slider),
`tests/test_program_page.py` (`KeyboardModeTest`: settings, legacy key,
page Save / Revert).

The screen itself is turned by the controller when Settings asks for it
(see "Turning the screen" below); otherwise the operator turns it in the
OS.

In the kiosk the window takes the screen's whole free area (minus the
window frame) and moves to its top left. `_watch_screen()` follows the
window's screen (`QWindow.screenChanged`) and its
`availableGeometryChanged`, so a turned or replaced screen refits the
window at once.

## Machine page in the kiosk

`StackSideWidget(kiosk=...)` passes the layout to `MachinePanel(kiosk=True)`,
which puts the DRO beside the jog frame (one row, the DRO first, stretch 1,
as tall as the jog frame) instead of above it. The jog frame stays last in
`_jogging_layout`, so the Zones page's `lend_jog_frame` /
`restore_jog_frame` put it back in place.

`MachinePanel.set_dro_beside(beside)` moves the DRO at run time. The
window's `_apply_keyboard_mode` (start, rebuild, Save of the keyboard
mode) calls it with `kiosk and keyboard_mode != "off"`: with no on-screen
keyboard its 270 px are free, so the DRO goes back above the jog, as in
landscape (the page then needs 578 px instead of 431). The jog groups' gaps stretch
(`docs/dev/machine-page.md`), so in this row the jog frame takes only its
minimum, 8 px between groups, and the DRO the rest: the page needs
960 px of the 1050 and shows whole above the keyboard.

## Compact portrait (narrow screens)

`_build_ui()` measures `_kiosk_full_width`: the wider of the top bar's
and the section row's minimum widths with everything shown (about
1058 px). When the screen's free width is below it, `_set_compact(True)`
(from `_fit_window_to_layout`):

- `SideBarWidget.set_compact()` hides `COMPACT_SECTIONS` (Settings,
  Help): sections opened now and then, never during a job;
- `TopBarWidget.set_compact()` shows its two 40 × 34 section buttons
  (after the clock) and hides the version and the machine name. It also
  tightens the bar (`_apply_spacing`): the gaps kept in `_gaps` drop to
  4 px, CPU and clock paddings 10 → 4 px, logo chip margin 5 → 2 px, and
  the unit reads `mm` / `inch` without "Unit:".
  `sectionSelected` goes to `_go_to_section`, and `_on_section_selected`
  calls `topbar.set_active_section()` so Help shows as checked.

Measured (offscreen, Blue theme): full top bar 1054 px, full row 886 px;
compact top bar 906 px, compact row 750 px. Since the menu button,
Problems and the unit button: full top bar 1267 px (so a 1080 px portrait
screen is always compact), compact 1119 px before the tightening (cut at
the right edge on the Pi), 1033 px after it. Below about 910 px the
on-screen keyboard (811 px: 50 px keys) and the top bar's badges are the
limit. An 800 px wide portrait screen would need smaller keys or fewer
badges.

## Turning the screen

Settings › Interface › **Portrait: turn the screen**:
`display_rotation.PORTRAIT_TURNS` (`none`, `left`, `right`), saved as
QSettings `interface/portrait_turn` (`interface_config.load/save_portrait_turn`),
default `none`. `display_rotation.rotation_for(layout, turn)` gives the
rotation: `turn` in the kiosk, `normal` in landscape, None (leave the
screen alone) for `none`.

`cnc_ui/display_rotation.py` (no Qt):

| Session | Turn | Touch |
|---|---|---|
| X11 (this Pi: Xorg + XFCE) | `xrandr --output <out> --rotate <r>` | each direct-touch device in `xinput list --long` ("Touch mode: direct") gets `xinput map-to-output <id> <out>`, run after the turn so the matrix takes the new rotation |
| Wayland (wlroots: labwc, wayfire) | `wlr-randr --output <out> --transform 90/180/270/normal` | the compositor maps touch to the output (labwc `mapToOutput`) |
| Windows, macOS, none | not supported: `DisplayError`, logged | |

- The output is the window's screen as Qt names it (`QScreen.name()`,
  the xrandr output on X11), else the only connected one
  (`pick_output`).
- `xinput` isn't installed by default on Debian 13 (package `xinput`,
  1.6.4-1+b2). Without it the screen still turns; when the kernel lists
  a touch screen (`/proc/bus/input/devices`: `INPUT_PROP_DIRECT` and
  absolute axes, `parse_input_devices`), a note goes to Problems with
  the install command. No note on a monitor and mouse.
- Security: the tools run without a shell, only from `/usr/bin`,
  `/usr/local/bin` or `/bin` (not `PATH`), with a 5 s limit. Output names
  must match `[A-Za-z0-9_.:-]{1,32}` and be one the tool itself listed.
  Touch devices are passed by numeric id.
- Not checked yet: the Wayland transform's direction (`90` is taken as
  xrandr's `left`). If it turns the wrong way, swap `_WLR_TRANSFORMS`.

Main window (`main_window.py`):

- `apply_layout()` (layout saved) and `portraitTurnChanged` (only the
  turn saved) call `_request_screen_turn()`: now, or at
  `interpIdleChanged` when a program runs, like the rebuild.
- `_turn_screen(confirm=True)`: turn, then
  `message_dialog.ask_confirm_countdown()` ("Keep" / "Turn Back",
  `KEEP_SECONDS` = 15). Anything but Keep turns the screen back to what
  it was. The dialog re-centres every second, since the window behind it
  resizes with the screen.
- At start (first `showEvent`), `_turn_screen(confirm=False)`: the turn
  was kept when it was chosen. Nothing runs when the screen already has
  the rotation.
- Problems (no xrandr, unsupported session, touch not mapped) go to the
  Problems tab, and to a warning window when the operator just saved.

Tests: `tests/test_display_rotation.py` (parsers, `rotation_for`,
`set_rotation` with fake tools, the setting, the Settings page signal,
the compact bars and the countdown dialog).

## Tests

- `tests/test_interface_config.py` covers the setting's default, its
  round trip and its fallback, and checks that the button row fits 1080
  px.
- `tests/test_help_page.py` checks the Help fullscreen in kiosk mode.

- `tests/test_vtk_gl_widget.py`: the 3D widget is not a native window,
  render requests become repaints, the native widget on request, no live
  scale left.
- `tests/test_build_speed.py`: pages built inside their scroll areas, and
  every area in its stack (one left out would be drawn over the pages);
  the spin boxes' style. `tests/test_hal_hints.py`: the tooltip filter on
  the tagged button only. `tests/test_theme.py`: the import graph cache.

The whole window can't draw its 3D view offscreen (no OpenGL there). To
check a layout switch, build it on a display with the window hidden
(`Qt.WA_DontShowOnScreen`), `linuxcnc` / `hal` blocked from import (the
bridge's simulation), the bridge launch and the screen turn skipped, and
a scratch `XDG_CONFIG_HOME`.
