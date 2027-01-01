# Zones

Areas the tool must not enter (vise, TLS, ATC rack, rotary, clamps,
keepouts). Sidebar section **Zones** (it replaced Manual, which moved to
Settings → Machine → Manual; the "Dead Zone" settings placeholder is gone).

## Files

| File | Role |
|---|---|
| `cnc_ui/zones.py` | Model (`Zone`, `ZoneSettings`), validation, JSON load/save, collision checks (`path_hits`, `jog_limit`, `zone_at`), ATC/TLS fitting, STL checks and import. No Qt. |
| `cnc_ui/zone_settings_store.py` | The one copy (`ZoneSettingsStore`): validates, saves `zones_settings.json` next to the ini, `changed` / `problem`. |
| `cnc_ui/zone_guard.py` | `ZoneGuard`: every UI jog goes through it. |
| `cnc_ui/widgets/zone_map.py` | 2D map (left column while Zones is open). |
| `cnc_ui/widgets/zones_page.py` | The page: the Machine page's jog section (lent, hidden until the Jog switch shows it), list, editor, clearance. |
| `cnc_ui/widgets/viewport3d.py` | Zone outlines and fixture models; program check; Play refusal. |
| `tests/test_zones.py` | Model, checks, files, fitting, guard. |

Store, guard and `zones.py` belong to the machine side (built once in
`CncMainWindow.__init__`) and don't import `theme.py`, so they survive a
live theme switch (`tests/test_theme.py` checks it).

## Model and frame

A zone is an axis-aligned box in **machine coordinates of the tool tip**:
`x_min..x_max`, `y_min..y_max`, from far below up to `z_top`
(`None` = full height). `enabled` turns the protection off (the fixture
model still shows). `visible` (row **3D**) hides the zone in the 3D view;
**View → Show Zones** (`view_zones_action`, default `zones` in
`viewport_config.DEFAULT_VISIBILITY`, Settings → 3D View) hides them all. `footprint_only` is display only: the 3D view draws the
rectangle flat on the grid (`_zone_footprint_actors`, at the work Z like the
grid, rebuilt when the grid moves), with no box or model. `model` is `"builtin"`, `"none"` or an `.stl` file name
inside `zone_models/` next to the ini (never a path).

Tool tip frame:
- program check: the 3D view's placed toolpath (program + G5x + G92), which
  is the tip in machine coordinates;
- jogs: `stat.actual_position` (machine position) minus the tool length
  offset from `toolChanged`.

Every box grows by `clearance` (0-100 mm, default 5) plus the current tool
radius (`toolChanged` diameter / 2). The radius is the loaded tool's: a
program that changes to a bigger tool is checked with the current one.

Validation: names 1-32 chars of `[\w .,()+#/-]`, unique (case-insensitive);
finite numbers within ±100 m; sides ≥ 1 mm; at most 32 zones; a zone must
overlap the travel once the limits are known. A bad file loads as no zones
plus a loud `problem` (running without the operator's zones is less safe,
so it is not silent).

## Vise: opening and stock

Zone fields used only by `kind == "vise"`: `vise_opening` (0 = closed,
the zone is one box as before), `vise_jaw_height`, `vise_height`,
`vise_parallels`, `vise_parallel_height`, `vise_stock`,
`vise_stock_width` (0 = jaw width), `vise_stock_height` (the stock's
thickness). Defaults are the 6" vise's, so files saved before load
unchanged (opening 0).

The jaws are as wide as the zone across the vise: there is no jaw width
field (`vise_jaw_width(zone)` reads it, `vise_with_jaw_width` resizes the
zone around its middle line; an older file's `vise_jaw_width` key is
ignored on load). The zone used to include the base's flanges, wider than
the jaws, which shrank the opening across and kept the tool off open air
beside the jaws; the flanges sit low, under clamps that get their own
zones.

- `VISE_SIZES` (4", 5", 6": length, jaw width, height, jaw height) and
  `vise_size_label(key, units)` (the buttons' text: '4"' on an inch
  machine, "100 mm" otherwise, from `bridge.machine_linear_units()`, the
  ini's `[TRAJ]LINEAR_UNITS`, not the program's G20/G21), and
  `vise_sized(zone, key)`: footprint from the handle-end corner (x_min,
  y_min), keeping the zone's orientation; parallels too high for the new
  jaws drop to half the jaw height.
- Parallels: `parallel_rects(zone)`, two `PARALLEL_THICKNESS` (6 mm)
  bars on the jaw floor against both jaw faces, the zone's width long,
  `vise_parallel_height` high (1 mm to below the jaw height; they need an
  opening over 12 mm). `stock_seat` puts the stock's bottom on them.
- `vise_layout(zone)` (`ViseLayout`): where the parts are in machine
  coordinates, None without a top Z. Along the longer side: handle
  `VISE_HANDLE` (8 %), movable jaw `VISE_MOVING_JAW` (27 %), fixed jaw
  `VISE_FIXED_JAW` (20 %): the fixed jaw face is fixed, the movable one
  sits `opening` before it; the widest opening is `VISE_MAX_OPENING`
  (45 %) of the length. The 3D model (`viewport3d._vise_parts_to_scale`)
  and the map use the same layout, so what is drawn is what is checked.
- `zone_boxes(zone, margin)` replaces `zone_box` in `path_hits`,
  `zone_at` and `jog_limit`: the box under the jaw floor + margin, the
  two jaws grown by the margin (from the zone's ends to the opening), and
  each parallel grown by the margin. Nothing closes the opening across the
  vise, so the tool may move along the gap and out at either end. A segment's entry
  is the earliest over the boxes (`np.fmin.reduce`). An opening no wider
  than 2 × margin gives the single box back.
- Stock: `stock_rect` (machine box) and `stock_box(zone, radius)`: grown
  by the tool radius on the sides only, so a jog stops on its top
  (touch-off) and the tool radius off its sides. Only
  `jog_limit(..., include_stock=True)` uses it, which `ZoneGuard._limit`
  passes: programs and MDI may cut the stock. It reports a zone named
  "<vise> stock". A tool resting on the top counts as inside: only up is
  allowed (sideways would scrape the surface).
- `stock_from_ncam(zone, (W, D, H))`: W along X, D along Y; the size
  along the vise is the opening. The Zones page gets the size through
  `set_stock_source`, a main window method that asks
  `NcCamPage.stock_size()` at each tap (the page is rebuilt with the UI).

## Collision checks

`_segment_entry` is a vectorised slab test: for each segment p0→p1 and a
box, the fraction where it first enters (0 if it starts inside), or NaN.

- `path_hits(points, settings, radius)`: per enabled zone, every touching
  segment (drawn red with the travel check's segments) and the first entry
  point (the alarm). Sorted by segment.
- `jog_limit(settings, start, axis, distance, radius)`: the signed distance
  to the first entry, and the zone. Inside a zone already, only a move
  towards the nearest way out (or up, for a zone with a top) is allowed.

## Program check and Play

`Viewport3DWidget._check_zones` runs from `_check_path_limits` (load,
offset change, limits) and on zone or tool changes. It waits for the
bridge's first offsets, like the travel check. A new set of hits shows the
banner and goes to Problems (`pathLimitProblem`). `play()` and
`play_from_line()` refuse while there are hits (`_zones_refuse_play`), in
the simulator too, so the behaviour is the same everywhere.

Not done (on purpose): routing moves around a zone. Changing the operator's
program is riskier than refusing it.

## Jog guard

`ZoneGuard.jog(axis, direction, step, velocity)`:
- step jog: shortened with `jog_limit`, refused below 0.01 mm;
- continuous (`step=None`): refused if a zone is within the look-ahead,
  else started and watched: on each `machinePositionChanged` (100 ms poll)
  it looks `velocity × 0.3 s` ahead and sends `jog_stop` before the zone.
`release(axis)` ends it (no second stop if the guard already stopped it).
Extra axes (A, B, C) are not zoned. `blocked(str)` goes to Problems.

The Machine page's jog section (buttons and arrow keys,
`MachinePanel.set_zone_guard`) jogs through it. There is one jog section:
while Zones is open, the main window moves it into the Zones page
(`MachinePanel.lend_jog_frame` → `ZonesPage.host_jog`) and back on leaving
(`restore_jog_frame`). Not covered: MPG pendant (HAL), G28/G30,
subroutine calls, programs already running. The UI is not a safety device.

## MDI check

`LinuxCNCBridge.mdi()` asks `set_mdi_check(check)` first: `check(line)`
returns None (send) or the reason (emit `mdiRefused`, return False). The
guard installs `ZoneGuard.check_mdi`, so every sender is covered: MDI tab,
Terminal, Go X0/Y0/Z0 (`goto_axis_zero`), plugins (`plugins/api.py`). The
MDI tab and Terminal print "refused - see Problems" under the line;
`mdiRefused` goes to Problems (and the banner).

Lines sent together (`bridge.mdi_lines(lines)`: Go XYZ0, Go Home, G30 on
the Machine page) go through the second callback,
`set_mdi_check(check, lines_check)` → `ZoneGuard.check_mdi_lines`. It runs
`zones.mdi_lines_hit`, which checks each line from where the one before it
ends: checking "G0 Z0" after "G0 X0 Y0" from the tool's position now would
test the wrong drop. A line to a stored position (`#`, G28/G30, `o<>`)
leaves the tool somewhere unknown, so the lines after it are let through,
as a single such line is. If any line is refused, none is sent. Without a
`lines_check`, `mdi_lines` checks each line with `check`.

`zones.mdi_path(line, start_tip, MdiState)` follows one line: comments
stripped; G90/G91, G20/G21 and the motion mode from the line, else from
`bridge.modal_state()` (`stat.gcodes`: 910 = G91, 200 = G20, slot 1 = motion;
the simulation reports G90 / mm / G0); targets as G53 (machine, minus the
tool length for Z), incremental, or work (`+ G5x + G92`, from
`coordinatesChanged`). G2/G3 (G17, I/J or R) are cut into 64 pieces;
G38.x counts as a straight move. Not followed (None, so not refused):
lines without X/Y/Z, `o<...>` calls, lines with `#` parameters, G28/G30.
`zones.mdi_hit` then runs `path_hits` on that path; a tool already inside a
zone may leave it (that zone only counts if the move ends inside).

## Map

Zoom and pan sit on top of the whole-travel fit (`_layout`): `_zoom`
(0.5-40 ×, about the map's centre) and `_pan` (px). `zoom_by(factor,
around)` keeps the point under `around` still; the wheel (1.15 per notch),
a `QPinchGesture` (`event()`, which also cancels the first finger's drag)
and the + / − buttons (1.25 / 0.8) use it; Fit resets both. A drag that
starts on empty space pans after 6 px (a tap still deselects); the middle
or right button pans anywhere. The title (with "×zoom") and the legend are
painted last on their own strips, pinned to the widget.

`ZoneMap` paints with QPainter (Y up, fitted to the travel grown to every
zone). Tap selects; drag moves the selected zone; corner handles (22 px
grab) resize; draw mode drags a new rectangle. Snapping: nearby edges
(travel and other zones, 10 px), else 1 mm; Shift = free. It only emits
`zoneSelected`, `zoneEdited`, `zoneDrawn` on release; the page saves
through the store.

Program path: `Viewport3DWidget.zonePathChanged(points, segments)` is
emitted by every `_check_zones` (load, close, offsets, tool, zones), with
the placed `toolpath` (machine coordinates; empty without a program or
before the bridge's offsets) and the `zones.path_hits` segment indices
(i = points i to i + 1). `ZoneMap.set_toolpath` builds two QPainterPaths
in mm once (XY repeats dropped; a hit with no XY move is a small dot),
drawn through a QTransform with cosmetic pens: the path 1.5 px
`TOOLPATH_FEED_COLOR`, hits 3 px `TOOLPATH_OUT_OF_BOUNDS_COLOR` on top.
More than 500 000 points isn't drawn. The checkable Path button
(`set_path_shown`) hides it; legend items "Path" / "Enters a zone".

## 3D view

`_build_zone_actors(zone, z_lo, z_hi, models_dir)`: an outline of the box
(z_lo = travel Z min, top = `z_top` or travel Z max) and a floor in the
zone colour pre-blended over the background (opaque on purpose: VTK's
translucent pass costs frame rate on the Pi, and on its V3D driver the
default blending draws a 7 % surface at about 93 %), plus diagonal hatch
lines (`_zone_hatch_actor`, on the top Z, or on the grid for full-height
and Grid zones) and the name / "Top Z …" lying flat on that plane
(`_zone_label_actors`: vtkVectorText in `ZONE_LABEL_COLOR`, grey, the same
`_ZONE_TEXT_HEIGHT` (12 mm, second line 9 mm) on every zone, narrowed only
to fit 85 % of the long side; in mm, so it zooms with the scene like the
grid numbers). The hatch spacing is fixed too (`_ZONE_HATCH_SPACING`,
15 mm): a small zone gets fewer lines, not denser ones. A zone more than 1.5
times deeper than wide gets the text turned 90° to read along +Y, as the
Zones map turns its name. Zones are rebuilt when the grid moves if any lies on it. Then the
model:
`_builtin_fixture` (boxes and cylinders per kind, sized to the footprint
and to the top Z or `KINDS` default height) or `_stl_fixture` (vtkSTLReader,
centred in XY, bottom on z_lo). A model that fails is reported, not fatal.

Built-in vise (`_vise_parts`): boxes and cylinders in vise coordinates
(u along the zone's longer side from the handle end, v across, heights as
fractions of the model height), after the Haas HMV-6F-08 (590 mm with the
handle, 170 mm tall, the `KINDS` default): base plate, body and centre
channel in `ZONE_VISE_BODY_COLOR` (blue), handle, rails, jaw blocks,
jaw plates and collar in `ZONE_MODEL_COLOR`. `_builtin_fixture` returns
[(polydata, colour)], one actor per colour. With a top Z,
`_vise_parts_to_scale` draws it to its sizes, jaws and base as wide as
the zone, always at its real height (`vise_height` below the Top Z).

On the table: `Zone.vise_on_table` (bool, default True, so zones files
from before it put their vise on the table). `zones.table_z(limits)` is
the Z travel's minimum (the zones' floor, `z_lo` in the 3D view);
`vise_on_table_top(zone, limits)` = table + `vise_height` (not above the
Z maximum). `zones.on_table(settings, limits)` sets that Top Z on every
vise with `vise_on_table`; the store runs it in `update()` (every change,
so size / height changes move the Top Z) and in `_set_limits` (the
travel arrives after the file is loaded; saved through `update`).
`new_zone(..., limits)` starts a vise there. The page's "On the table"
toggle (instead of Full height for a vise) turns the flag on or off;
`_change_zone` with a `z_top` (typed, Top Z = tool tip) turns it off.
The guard reads the same Top Z, so the drawn vise and the protected
volume stay one. `_build_zone_actors` adds the parallels (`ZONE_PARALLEL_COLOR`)
and the stock (`ZONE_STOCK_COLOR`, last, see-through by the saved
`viewport_config` "stock_transparency", Settings › 3D View › Global,
applied live through `Viewport3DWidget.set_stock_transparency`) whatever
the model.

STEP import (`zones.convert_step_model`): ncCam's reader
(`nccam.step_reader.read_step(skip_unsupported=True)`: free-form faces are
left out and counted, faces whose edges have over 400 points are not
refined - display only; ncCam itself stays strict) builds the mesh, `write_stl` saves it atomically as a binary STL named
`step_model_name()` (`<stem>.step.stl`, unsafe characters replaced) in
`zone_models/`; the zone stores that STL, so the 3D view never parses STEP.
`ZonesPage._convert_step` runs it on a `threading.Thread` (a big STEP takes
seconds; the UI must keep handling jog releases) and hands the result back
through a queued `_StepJob.done` signal; the zone is found again by name.
Limits seen on the Pi: a 12.5 MB vendor vise (1751 faces, hundreds of
thread faces) parses in 4 s but meshes in over 6 minutes and passes the
2 million triangle cap; files over 3 MB get a hint to export STL instead.

STL import (`zones.import_model`): extension and name checked, at most
50 MB, binary size formula or `solid` header, copied atomically into
`zone_models/` (mode 0644).

## Colours

`theme.ZONE_COLORS` (one per kind, the same in every theme),
`ZONE_FILL_OPACITY`, `ZONE_MODEL_COLOR`, `ZONE_SPINDLE_COLOR`.
