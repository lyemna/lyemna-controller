# 3D view (viewport3d.py)

## Grid and the work zero

The scene is in machine coordinates. `_on_bridge_coordinates` receives the
active work offset (`g5x`, from `stat.g5x_offset`) every poll and calls
`_set_grid_xy_offset(x, y, z)`. When the offset changed, that moves the
origin gizmo to it and rebuilds the grids (`_build_scene_grids`):

- the XY grid's lines, numbers and bright origin lines are built around
  (x, y) (`_build_grid_actor(origin=...)`), so "0" sits on the work zero;
- the XY grid and the fine 1 mm grid lie at `z - 0.05`: the work Z zero,
  a hair below it so Z0 moves of the path draw on top. Before, they stayed
  at machine Z 0 and only X and Y followed a touch-off.
- the workspace pin and its G54... tag (`_rebuild_workspace_marker`,
  `_build_pin_actors(z=...)`) stand at (x, y, z); the tag is a 2D actor
  anchored to the stem top, so it follows. The home pin stays at machine
  Z 0 (`_build_pin_actors` default).
- `_update_fine_grid_lod` measures line spacing on screen at that
  same Z.

The Front (ZX) and Side (ZY) grids stay fixed in machine coordinates.
G92 is not added to the grid position (only the G5x offset), the same as
for X and Y.

## Path colours (Settings → 3D View → Colors)

- `theme.TOOLPATH_COLOR_DEFAULTS` holds each theme's defaults, by key:
  feed, rapid, plunge, finished, selected_line, out_of_bounds,
  tool_change, tls and jog (the **Moves** column), and slot_1 to slot_8
  (the **Slots** column; `theme.SLOT_COLOR_COUNT`, at least 8). A saved colour that equals the default is shown
  as the default.
- `toolpath_colors.py` stores the operator's picks in QSettings, under
  `toolpath_colors/<theme>/<key>`, one set per theme.
  - Only `#rrggbb` values are read or written.
  - `save` checks every key and value before writing anything.
  - The theme name is checked before it's used as a settings group.
- `theme.py` merges the picks into `TOOLPATH_*_COLOR` at import. Widgets
  keep importing their colours from `theme.py`, so the rule "colours
  only from theme.py" still holds.
- On Save, `Viewport3DSettingsPage` emits `toolpathColorsChanged` when the
  picks changed. `CncMainWindow.apply_toolpath_colors` then rebuilds the
  UI with the modules reloaded, the same way as a theme change (and after
  the program, if one runs).
- The UI's orange (`UI_ORANGE`: Start from line, Home needed, the probe
  badge, the calculator, the designer's marker) no longer follows
  `TOOLPATH_RAPID_COLOR`. Recolouring the rapids leaves the UI alone.
- The jog trace has its own key (`jog`); before, it used the rapid
  colour.
- Tests: `tests/test_toolpath_colors.py`.

## The program's tools (colours, show / hide)

- `resume.tool_per_line(lines)` gives the tool in the spindle for each
  program line. It reads T then M6 (or M61 Q); an M6 counts for the moves
  on its own line, because LinuxCNC changes the tool before it moves.
  Subroutine bodies are skipped, and the value is None before the first
  change. It reads the source text, because the preview's interpreter
  copy has its T words blanked (see the preview parser notes below).
- After a load, `Viewport3DWidget._update_program_tools` maps every
  segment to `line_numbers[i + 1]`'s tool. Each used tool takes its rack
  slot's colour, `theme.SLOT_COLORS[(pocket - 1) % 8]` (keys
  `slot_1`..`slot_8` in Settings → 3D View → Colors → Slots). The
  defaults are `theme.HAL_GROUP_COLORS` in order without Grey, then teal
  `#2ec4c4`, then Grey (`_SLOT_COLOR_ORDER`), each mixed 40 % toward
  `#7a8496` (`theme._soften`): one set of colours across the app, soft
  enough as path lines (at full strength they glared). Orange (slot 4) is near the rapid colour; rapids keep their
  own and are thinner, and a user colour in Settings wins.
- The corner orientation gizmo uses `viewport3d.style_orientation_axes`:
  cylinder shafts radius 0.04, cones 0.3, bold 14 px labels, all in
  `AXIS_X/Y/Z_COLOR` (as the CAD Kernel plugin's view), in the view's
  bottom-left 0.17 × 0.22 (the plugin's is 0.14 × 0.20).
  - A tool outside the rack takes the first slot colour no other tool of
    the program has.
  - `ToolpathActor.set_tool_colors` recolours the plain feed / arc moves
    only; rapids and plunges keep their colours.
  - A program with no tool change keeps the feed colour.
  - `_refresh_tool_rack` runs this again when the tool table or the ATC
    pocket count changes, so a tool moved to another pocket takes that
    slot's colour.

### Rapids over a plunge

A closed contour ends where it started, so its `G0` retract runs back up
the line of its own `G1` plunge. Drawn whole, the rapid and plunge colours
z-fight on one line. `ToolpathActor._rapid_pieces` cuts each vertical
rapid's part that lies over a plunge at the same X/Y (rounded to 0.0001)
out of the drawing: the retract stops where the plunge starts. The
pieces' end points are extra points after the path's own
(`_extra`, moved by `set_points` too), and a segment's slot is a list of
cells, so progress, out-of-bounds and tool colours still repaint it. Only
the drawing changes: picking, timing and checks use the full move.
Tests: `tests/test_rapid_overlap.py`.
- `ToolRack.set_program_tools(colors, hidden)` fills each used tool's
  `_Slot` badge, which is now a QPushButton, with the colour and dark
  text (`TOOL_PATH_TEXT`). A hidden tool is drawn as an outline. The
  badge only takes mouse events when its tool is used, so on other slots
  a tap still opens the slot.
- A tap on a coloured badge sends `pathToggleRequested(tool)` to
  `toggle_tool_path`, which calls `ToolpathActor.set_hidden(segments)`.
  `set_hidden` rebuilds the two layers' cell arrays without those
  segments, because VTK 9.7 ignores ghost flags. Their repaint slot is
  None. `line_at` doesn't pick them.
- Loading a program shows every tool again.
- Tests: `tests/test_program_tools.py`.

## Tool-tip frame

The scene is in **tool-tip** machine coordinates: the path is the program
plus G5x + G92 (`_placed_toolpath`), the grid sits on the G5x zero, and
`zones.py` / `zone_guard.py` use machine position minus the tool length
offset. `_on_bridge_position` gets the work position (the bridge took off
G5x, G92 and the tool offset) and adds back only G5x and G92 for the
spindle marker, run progress and traces. It used to add the tool offset
too: with G43 on (the machine after M6 / TLS; the sim has no tool length)
the marker floated one tool length above the path, run progress matched
the wrong points, and after Zero Z the grid sat ~70 mm under the tool.
`tests/test_viewport_position.py` covers it.

Still to do: `_check_path_limits` compares the tip path with the soft
limits, which LinuxCNC applies to the controlled point (tip + tool
length), so near the top of Z travel it can miss a limit by the tool
length.

## View buttons: no Fit / Reset, double tap on Perspective

The navigation column is Orbit / Pan / Zoom only. Fit and Reset were
removed (decided with the user): `set_camera_view` already frames the
program for every view button, and Reset only repeated Perspective. The
radial menu keeps `nav_fit` (`fit_view`, the program in the current
direction).

A double tap on Perspective calls `fit_machine`: Perspective, then
`_frame_points` on the 8 corners of `machine_bounds_actor`'s bounds (the
ini's travel, the same coordinates as the program; hidden or not). The
button has the viewport as event filter: it takes the
`MouseButtonDblClick` and returns True, because letting it through makes
the release click Perspective again, which frames the program over the
machine. The CAD Kernel's Design view does the same (`fit_all`: the part
with the origin planes, plugin 0.54.2). `tests/test_perspective_double_tap.py`.

## Panel Colour (Settings › Theme › 3D View Panels)

The panels over the machine 3D view can take a fixed look instead of the
theme's, so they show well over the scene: `"theme"`, `"gray"`,
`"white"` (the default; for the dark themes) or `"dark"` (for
White). Saved as `viewport_globals/panel_look` (`viewport_config`,
checked by `clean_panel_look`); the choices are
`design_view_config.PANEL_LOOKS` and the colours `theme.CAD_PANEL_LOOKS`,
the same as the Design view's Panel Colour, so both Settings pages offer
one list. Chosen on the Theme page as picture cards, like the
keyboard's (`theme_settings_page.panel_look_preview`: a small 3D view in
the current theme with its panels in the look).

- `widgets/panel_look.py` (core, GPL) does what the CAD Kernel's
  `look.py` does for the Design view: the panels are built with the
  theme's styles; a look rewrites each widget's stylesheet, swapping the
  theme's neutral colours (panel, button, hover, border, texts, disabled)
  for the look's. A rule on a background the look doesn't swap (a checked
  toggle on the accent) keeps its colours. The style the code set is kept
  in a property, so the look can change again or go back to the theme.
  `ICON_PROPERTY` on a button names its icon file: tinted to the look's
  text, the theme's icon when checked (on the accent).
- `Viewport3DWidget.set_panel_look(look)`: only the view bar and the
  navigation column, through `apply_look`. Decided with the user: the
  Clear / View / fullscreen bar and the tool slots keep the theme's
  colours (a first version recoloured them too; the rack then had to
  pass every style it sets through `panel_look.restyle`, since it
  restyles itself on every state change).
- Applied at start from the saved value and at a Save
  (`ThemeSettingsPage.panelLookChanged` → `set_panel_look`, only on a
  change). Not touched: the coordinates, Play bar, Job Progress, legend
  and workspace panels.
- Desktop layout: `ui_density`'s small-text helper keeps its own copy of
  each style and redoes the widget's style from it at every style
  change. So `apply_look` starts from `ui_density.own_stylesheet` (the
  code's style, before raising) and sets the look's style unraised; the
  helper raises it again from that. Starting from the raised style put
  the theme's colours straight back, and the icons, already tinted for
  a light panel, looked faded.
- The view bar, the Clear / View / fullscreen bar and the navigation
  column have no colour of their own (`_buttons_only`: transparent) and
  are cut to their buttons (`_clip_to_buttons`, a `setMask` redone in
  `_layout_overlay_controls`), as the tool rack is: a see-through widget
  doesn't blend over VTK's native window (Desktop), the mask does.
- One choice for both 3D views: `design_view_config.load()` takes
  `panel_look` from `viewport_globals/panel_look`, and the Theme page's
  Save calls `design_view_config.panel_look_changed()` so the CAD
  Kernel's Design view restyles (`docs/dev/cad-kernel-plugin.md`,
  0.54.1). Settings › Design › Viewport no longer has the row.
- `tests/test_panel_look.py`.

## Smooth lines (anti-aliasing)

`viewport_config` global `smooth_lines` (default True), Settings › 3D
View › Smooth Lines. `tool_mesh.use_depth_peeling(renderer, window,
smooth_lines=None)` reads it when a view is made (the machine view,
ncCam's view, the CAD Kernel plugin's view); `tool_mesh.set_smooth_lines`
sets `SetMultiSamples(SMOOTH_LINES_SAMPLES = 4 or 0)`, which VTK 9.3
takes at the next Render, so the page's `smoothLinesChanged(bool)` →
`main_window._set_smooth_lines` → each view's `set_smooth_lines`
applies it at Save without a rebuild.

Measured on the Pi 5 (Mesa V3D, 1060 × 900, ~4 000-segment path + grid +
translucent box, depth peeling on): off 60-61 ms/frame, FXAA 64-65 ms,
MSAA 2× / 4× 67-68 ms (8× falls back to 4×). FXAA blurred and doubled
thin lines, so MSAA. Depth peeling is still used with MSAA, and the
blending is right: a white plane over black gives 229 at opacity 0.9 and
64 at 0.25 with 0 or 4 samples (the reason the views had MSAA off was
VTK's default translucent pass, not peeling).

**Off while the camera moves.** `ModalInteractorStyle._render` (every
drag, glide and wheel step, in all the 3D views) sets the window's samples
to 0 and starts `_still` (`_STILL_MS`, 200 ms); `_smooth_again` gives them
back and draws once more. Measured on the Pi 5 in the whole window
(1306 × 746, Desktop, a program loaded), as an orbit drag: 60-69 ms/frame
with MSAA, 37-39 ms without; turning depth peeling off as well saved only
5 ms more, so it stays on. An empty scene still takes about 30 ms or more:
the rest is the X11 swap and compositor, not our drawing, so replacing VTK
would not remove it. `style.shutdown()` stops the timers before a view's
window goes. Other renders (the tool moving in a program) keep MSAA.

## Mouse buttons and the Orbit / Pan / Zoom mode

`ModalInteractorStyle._press` picks a drag's action:

- a finger (left button with `touch` set, see `press_is_touch`) or the
  **left mouse button while the on-screen mode is Pan or Zoom**: the mode;
- otherwise the mouse preset (`interface_config.MOUSE_PRESETS`, Settings ›
  Interface).

So the preset only decides the buttons in Orbit mode. Before, a mouse
ignored the on-screen mode: with "middle orbit" the left button kept
panning after the operator chose Zoom. Middle and right keep the preset
in every mode. `tests/test_view_navigation.py` covers each preset.

## Camera speed and glide (Settings › 3D View › Camera)

`cnc_ui/camera_config.py` (no Qt widgets): QSettings group `camera`,
`orbit_speed` / `pan_speed` / `zoom_speed` (25-300 %, step 25),
`smooth` (bool) and `glide` (0-100 %), checked by `clean()` (a bad or
missing value takes its default). `save()` tells every listener;
`ModalInteractorStyle.__init__` registers its `set_camera` with
`add_listener` (held weakly, so a view gone in a UI rebuild drops out,
and the module isn't reloaded by a theme change). That is how the
machine view, ncCam's view and the CAD Kernel plugin's view all follow a
Save without main_window wiring or a plugin change.

The style does all three drags itself, with the speed factors:

- orbit: 180° across the view's width at 100 %, azimuth / elevation
  around world Z (elevation within ±85°), as before;
- pan: the focal point's display depth, two `DisplayToWorld` points a
  drag apart, the camera moved by their difference × pan speed (VTK's
  pan, which has no speed);
- zoom (drag): `1.1 ** (10 × speed × dy / center_y)`, VTK's trackball
  dolly at 100 %; parallel projection changes the parallel scale;
- wheel: observers on `MouseWheelForward/BackwardEvent` replace VTK's,
  1.21× a notch at 100 %.

Smooth motion runs on one `QTimer` (16 ms) per style, timed by
`time.monotonic`, so a slower frame (the Pi) makes longer steps, not a
slower motion:

- the wheel adds its zoom (as a log) to `_wheel_pending`, and each tick
  applies `1 - exp(-dt / 0.05 s)` of what is left (about 0.15 s in all);
- on release, `release_velocity` takes the pointer's last 0.1 s of
  moves; no glide if the last move is older than 0.06 s (stopped before
  letting go) or slower than 40 px/s. The glide applies v·dt as orbit or
  pan and decays as `exp(-dt / tau)`, `tau = 0.05 + 0.45 × glide/100` s,
  until under 15 px/s. A frame step is capped at 0.1 s so a stall
  doesn't jump.
- A press, `cancel_drag`, or Smooth Camera Off stops it (the rest of a
  wheel zoom is applied at once). Each tick compares the camera with what
  the last tick left: if anything else moved it (Top, Fit, a double tap,
  the plugin's views), the glide stops and that wins.

`tests/test_camera_config.py` covers the store, the maths and the style
on an offscreen render window (speeds, eased wheel reaching 1.21×,
glide stopping, camera moved elsewhere).

## Toolpath preview parser and tool words

`widgets/gcode_interp.py` parses a program with LinuxCNC's rs274ngc
(`gcode` module) in a short-lived worker subprocess.

**The crash.** Standalone, the interpreter dereferences a null tool-data
pointer on any tool-table lookup, and the worker dies with SIGSEGV (exit
-11). Only a `linuxcnc.stat()` session attaches the tool table. The words
that look a tool up are:

- `T` words;
- `G43` / `G43.2 H`;
- `G41` / `G42 D`;
- `M61 Q`;
- the `G10 L1/L10/L11` table writes.

**The fix.** The worker parses a temporary copy made by `_preview_copy`,
with those words blanked by `strip_tool_words`:

- Comments and `<names>` are left alone, but `T#<tool>` still counts as a
  T word.
- No line is removed, so the line numbers still match the source file.
- `M6` alone, `G43.1` and `G41.1`/`G42.1 D` (values, no lookup) are kept.

**Why the path doesn't change.** The preview's canon already reports every
tool as zero length and diameter, and points are program coordinates.

**Rejected alternative.** Attaching the tool table in the worker would mean
opening the tool-data shared-memory file that the running machine owns.
That isn't safe, so it's not done.

The worker stays a separate process, so any other native crash still can't
take the UI down.

## Run progress: motions, not points

While a program runs, `_track_run_progress` matches the tool's position to
the path, and `_on_motion_id_changed` sets how far along the path it may
match (`_segment_upper_bound`), so a path that comes back over the same
spot doesn't jump to a later, not yet run, segment. The current line and
the remaining time follow that progress.

- **What LinuxCNC counts.** `stat.motion_id` counts one motion per
  straight move and one per whole arc.
- **What the preview counts.** The preview splits every G2 / G3 into many
  points (128 for a full circle).
- **The bug this fixed.** The bound used to be a point count, so it fell
  behind at the first arc and the progress stopped there: `drill1.ngc`
  stuck on line 14, `G03 I-.55 J0`. That file has 54,508 points but only
  1,676 motions.
- **The fix.** `gcode_interp.motion_groups(line_numbers, move_types)`
  groups consecutive arc points from the same line into one motion.
  The bound is the last point of the motion `motion_id` names, counted
  from the run's first motion. A run from a later line starts at that
  line's motion.
- **Two arcs in a row on one line.** A loop can repeat one arc line.
  Those arcs count as one motion, which can only put the bound later,
  never behind the tool.

## Empty at start

The view starts with the same one-point toolpath as after Close
(`close_gcode`): code indexes `toolpath[0]` and takes min / max over it,
and one point draws nothing. It used to start with a 50 mm demo zigzag
(`_demo_toolpath`, removed), which flashed until the default program
(`nc_files/lyemna.nc`, `_load_default_reference_model`) replaced it.
