# ncCam

STEP part → 2.5D toolpaths → LinuxCNC G-code, inside the controller. UI:
`cnc_ui/widgets/nccam_page.py` (four-step wizard, right column) and
`cnc_ui/widgets/nccam_view.py` (VTK view, takes the left column while the
ncCam section is open, see `main_window._on_section_selected`). The CAM
core is `cnc_ui/nccam/` and has no Qt.

The view's background is VTK's radial gradient
(`VTK_GRADIENT_RADIAL_VIEWPORT_FARTHEST_CORNER`, dithered):
`NCCAM_BG_CENTER` (a per-theme `Palette` field) in the middle, where the
part is, to the usual `APP_BG` in the corners. Keeping `APP_BG` at the
edge keeps the view's old colour, and cut-through areas of the simulated
stock (drawn in `APP_BG`) still match the background. VTK before 9.3 has
no radial mode, so `_set_gradient_background` falls back to a plain
`APP_BG`.

The workflow and feature set follow the ncSender ncCAM plugin
(github.com/siganberg/ncsender-plugin-nccam, GPL-3.0). That plugin is
inspiration only: no code is taken from it.

## Pipeline

```
read_part(path, kernel)    kernel_mesh.py   STEP -> Mesh: a plugin's CAD
                                            kernel, else read_step
read_step(path)            step_reader.py   STEP -> Mesh (triangles, faces)
orient(mesh, up, turns)    model.py         Part in the part frame
analyze(part)              model.py         Features: heights grid, holes,
                                            regions, floors, sloped faces,
                                            chamfers (chamfers.py)
default_operations(...)    planner.py       rows for the Operations step
plan(...)                  planner.py       Program: ToolPaths of Segments
write(program)             gcode.py         G-code text
run_checks(program, ...)   simulate.py      rapids into material, gouges
```

Parts are opened from `step_files/` next to the ini
(`file_manager.default_step_root()`), with the Load File browser
(`root_label="STEP Files"`, `new_files=False`: New Folder, but no New File
for an empty .ngc). A part picked on USB is copied there, as programs are
into nc_files. Saved programs go to `nc_files/ncCam/`. `step_files/` ships
the five test parts as examples.

The page runs `read`, `analyze` and `plan` in a thread (`_Worker`). Each job
has a ticket; a stale result is dropped, and `plan` polls a cancel callback
so a new request stops the old one.

## STEP reader (step_reader.py)

Written for this project: Open CASCADE bindings (OCP, pythonocc) are a
~100 MB native dependency with no package for every target (the Pi's
Debian), and router parts are prismatic.

- Tokenizer and parser for ISO 10303-21. Limits: 32 MB file, 2 M entities,
  nesting depth 32, no evaluation of anything. Curve wrappers
  (SURFACE_CURVE, ...) are followed 4 deep at most.
- Units: LENGTH_UNIT as SI (with prefix) or conversion-based (inch, foot).
  Plane angles in degrees when a conversion-based PLANE_ANGLE_UNIT exists.
- Surfaces: plane, cylinder, cone, sphere, torus. Each has `to_uv`,
  `from_uv`, `normal`, `steps` (angular sampling) and `scale` (u/v to mm).
  Any other surface raises `StepError` ("free-form surface").
- Edges: line, circle, ellipse, polyline, B-spline (rational via the
  complex entity), sampled to a 0.02 mm chord.
- A face is triangulated in (u, v): boundary loops sampled, made continuous
  across the seam (`np.unwrap`). Loops that go once around a surface of
  revolution (Onshape cylinders) are joined into one strip polygon, closed
  by the apex or pole when there is one loop.
  - Planes: `vtkContourTriangulator`, which finds the holes itself.
  - Curved faces: constrained `vtkDelaunay2D` in mm-scaled (u, v), with
    the outer loop counterclockwise and the holes clockwise, plus interior
    points on doubly curved faces. The contour triangulator fans across a
    cylinder's strip, which then needs thousands of splits.
  - Then longest-edge bisection until no edge spans more than one angular
    step.
- Triangles are flipped to the face's outward normal (surface normal ×
  same_sense). `Face.outward` is False for a cylinder whose normal points
  at its axis: a hole.

## Reading through a plugin's CAD kernel (kernel_mesh.py)

A plugin with the `cam` permission can read STEP files for ncCam
(`Plugin.read_cam_step`; the CAD Kernel plugin does, with OpenCASCADE in
its worker process, `docs/dev/cad-kernel-plugin.md`). Why: the kernel reads
any surface (B-splines included, which `step_reader` refuses) and meshes
finer (0.01 mm, 0.1 rad), so a round chamfer's edge is round.

- `PluginManager.cam_step_reader()`: the first running plugin with `cam`
  that has `read_cam_step`, as `path -> (plugin name, reply)`. The main
  window gives it to the page (`NcCamPage.set_step_reader`) at start, when
  a plugin starts or stops (deferred one event loop turn, so a stopping
  plugin is gone first) and after a UI rebuild.
- `read_part(path, reader)` runs in the page's worker thread:
  - reader's reply → `mesh_from_reply` → a `Mesh` like `read_step`'s, with
    the warning "Read with the CAD kernel (…)" first;
  - reply None (kernel not installed) → `read_step`, no warning;
  - any exception, or a reply that fails the checks → `read_step`, with the
    warning "The CAD kernel couldn't read it (…); read by ncCam instead.";
  - both fail → `StepError` naming both reasons.
- `mesh_from_reply` trusts nothing: base64 decoded with `validate`, sizes
  (`MAX_TRIANGLES`, 20 000 faces), finite coordinates within 10 m, every
  index in range, one face id per triangle, known face kinds, unit
  normals and axes, boolean `outward`, units mm. A reply that fails raises
  `KernelMeshError`.

## Frames

- **Part frame**: the chosen side up, `Part.rotation` from the file, the
  bounding box corner at the origin, bottom at Z 0.
- **Stock frame**: stock [0, W] × [0, D] × [0, H] on the bed (Z 0). The part
  is centred in X/Y, bottom on the bed (`Setup.part_offset`). The planner
  and the view work here.
- **Work coordinates**: stock frame minus `Setup.zero_point()` (one of 9
  points on the top or the bed). Only the G-code writer applies it.

## Analysis (model.py, heightmap.py)

- `top_heights`: highest surface over each cell centre (NO_PART = -inf where
  none). Cell size `planning_cell` = max(X, Y) / 1200, between 0.05 and
  0.4 mm.
- Outside = the empty cells connected to the grid border
  (`vtkImageConnectivityFilter`); `filled` = the rest (openings included).
- Holes: vertical cylinders with `outward` False, grouped by axis and
  radius, kept when the faces' points leave no angular gap over 30° (so a
  slot's rounded end is not a hole). Through when the bottom is on the bed
  or nothing is under the axis.
- Regions: inside the outline, lower than the top, holes filled up to their
  top (`hole_mask`), **on a floor height or through** (so a chamfer isn't a
  step). A region touching the outside is a step.
- Floors: heights of upward planar faces below the top. Planar faces with
  0.02 < n.z < 0.999, and curved non-vertical faces, are sloped. Faces
  looking down above the bed are undercuts.

## Chamfers (chamfers.py)

A **chamfer** is a sloped face of one constant slope:
- a tilted plane;
- a cone around a vertical axis (a round edge's chamfer, a countersink);
- a kernel B-spline face along a curved outline.

The angle must be 10° to 80° from vertical, and the face at least
0.05 mm tall.
- Planes and other faces: every triangle's slope within 1°
  (`CONSTANT_SLOPE`) of the mean. A fillet's slope changes across it, so
  it fails and stays a "sloped face" (3D finishing).
- Vertical cones: the facets of a coarse mesh on a small cone differ by
  more than 1° (Onshape's plate corners: 44.1° to 46.1°). The vertices
  lie on the cone, though: radius against height is fitted with a
  straight line (residual ≤ 0.01 mm), and its slope is the cone's.

The face's **lower edge** is kept:
- the boundary edges (used by one triangle; vertices matched by position,
  0.1 µm) whose ends are at the face's lowest Z;
- each with the horizontal part of its triangle's normal: the direction
  away from the part.

Faces of the same angle (±0.5°) and heights (±0.01 mm) are one `Chamfer`,
and their edges are chained end to end (`_chain`): a rectangle's four
planes and its corner cones make one closed loop.
- A vertical cone's edges are resampled on its circle every 1°, so the
  V-bit cuts a circle, not the mesh's facets.
- `Chamfer.size` is the width rounded to 0.05 mm, for display: a coarse
  mesh measures a 2 mm chamfer as 1.99.

## Planning (planner.py)

Each operation writes through `_Writer`, which also cuts its own
`simulate.Stock`. Before a rapid move down it asks `Stock.top_under` how
high the material still is, and stops 1 mm above it. A rapid never ends in
material, whatever operations are on.

- **Flatten**: zigzag along X over the stock plus the tool's radius;
  stepdowns to the part's top; enters beside the stock.
- **Pockets** (`_pockets`): depths from the material top to each floor
  (and -overcut when there are openings), never more than the stepdown
  apart (`_layers`). Per depth:
  - blocked = material above this depth, or farther than about 2r from the
    outline (so open steps clear up to the outline, but no ring is cut
    around the whole part);
  - `dist` = Euclidean distance to blocked (`vtkImageEuclideanDistance`);
  - contours of `dist` at r + allowance + k × stepover
    (`vtkFlyingEdges2D` + `vtkStripper`); r = tool radius + half a cell,
    since the cell centres stand for squares;
  - rings turned so that `dist` grows to their left: walls on the right,
    climb milling with M3;
  - per region (connected components of allowed), innermost first. The
    first ring is entered by a ramp along itself; each next ring by a link
    at depth when it's within 1.6 stepovers and the link stays at least r
    from the walls (`_clear_of`), otherwise retract, approach and ramp.
  - With allowance (Balanced, Smooth), a finishing lap at r per depth,
    with a lead-in from the cleared side, or straight onto the ring where
    that side is too narrow.
- **Holes**: a drill pecks (depth = stepdown, chips cleared at the approach
  height; through holes add the 118° point). An end mill spirals:
  counterclockwise helix at radius R - r - allowance, pitch from the ramp
  angle (0.3 mm to the stepdown), a full circle at the bottom, then a
  finishing circle at R - r. Holes without an enabled hole operation stay
  in the pockets' heights and are cleared there if the tool fits.
- **Outline**: the contour of the distance to `filled` at r (+ allowance),
  outside on the left (part on the right). Per depth: ramp along the
  outline, finish the turn, one lap. Tabs are arc-length intervals
  (width + tool diameter); below the tab height the path is lifted over
  them, with vertical moves at their ends.
- **Sloped faces**: parallel passes along X over the sloped faces (plus r),
  Z from the flat- or ball-dilated heights (the tool tip that touches the
  surface), on a grid at r/12 or finer.

- **Chamfers** (`_chamfers`): one operation per V-bit angle
  (`chamfers:<angle>`, `chamfer_operations`). A V-bit whose half angle is
  the chamfer's angle from vertical cuts it exactly with its tip on the
  chamfer's lower edge: on a planar chamfer the cone touches the face
  along one line, on a round one it lies inside the curve.
  - `vbit_for`: the smallest V-bit within 1° of the angle
    (`CHAMFER_ANGLE_TOLERANCE`) whose cone (`CamTool.cone_height`) is at
    least the chamfer's height.
  - Tip position: the edge point + away × ((z − bottom) × tan α + tip
    radius) × miter. The tip's flat goes beside the edge, not over it,
    and the miter (`_miter`, at most 2) keeps the offset right on both
    sides of a corner.
  - Passes: the chamfer's height in steps of at most 2 mm
    (`_CHAMFER_MAX_STEP`), from the top down; each pass is the same cone
    moved up the face. On a closed loop the next pass starts by feeding
    down the face.
  - Climb milling: the loop is reversed when the part isn't on the right.
  - Before anything is written, `_vbit_gouge` checks the deepest pass:
    the cone (tip flat, then the angle, out to the radius) against the
    part's height grid, every 0.5 mm. More than 0.08 mm (a coarse mesh's
    facets on a round chamfer) skips that loop, with a note.
  - Feeds (`chamfer_cutting`, also for the page's row): for the width the
    bit really cuts (2 × (tip radius + chamfer width)), not its full
    diameter, which only passes over the stock above the chamfer.
  - Its faces are left out of "Finish sloped faces" when its row has a
    tool and is on, and so is the "left as steps" note.
  - Pockets, holes and the outline never get a V-bit (`_usable`), and the
    page offers V-bits only on chamfer rows.

Order (`_cutting_order`): flatten, then pockets and holes grouped to save
tool changes, then sloped faces, then chamfers (while the part is still
held all round), then the cut-out.

## Cutting values (materials.py)

V-bits carry their included angle and tip flat (`CamTool.tip_angle`,
`tip_diameter`): from the bit set in the tool library
(`Library.cam_tip`), else from the name ("V-bit 90°", "60 deg", "V90";
10° to 170°). A V-bit with no angle can't cut a chamfer.

Chip load per tooth at 6 mm per material × D/6 (clamped 0.3 to 2), RPM from
the surface speed, clamped to `MachineLimits` (feed from
`[TRAJ] MAX_LINEAR_VELOCITY` × 60, spindle 6000 to 24000). When the feed is
clamped, the RPM is lowered to keep the chip. Stepdown = factor × D,
capped at the tool's cutting length. Tool kind, flutes and cutting length
come from the tool's bit in the tool library when one is set
(`Library.cam_info`, see `tool-library.md`), else from the tool's name
(`tool_from_table`). A bit type with no `cam_kind` (probe, spot drill,
plasma, laser) makes the tool unusable for ncCam. Playback draws the tool
with its bit and holder (`NcCamView.set_tool_library`).

## G-code (gcode.py)

`G21 G90 G94 G17 G40 G49 G80`, `G64 P0.02`, then per operation: `M5`,
`T<n> M6`, `G43 H<n>` on a tool change, `S M3`, `G4 P3`, `G0 Z<clear>`
before any XY move. Then modal G0/G1 with 3 decimals, and `M5 M30` at the
end. No G91, no G2/G3 (helices are short G1 segments, so the simulation and
the 3D preview read the program exactly). Comments keep only
`[A-Za-z0-9 _.,:+-/=]`, so a file name can't end a comment or add a word.

## Simulation and checks (simulate.py)

A stock height grid (cell max(X, Y) / 500, between 0.2 and 1 mm). Each move
is resampled every 3/4 cell, and each sample stamps the tool's profile
(flat, ball, a drill's 118° point, or a V-bit's cone from its tip flat)
with `np.minimum` on a window.

`run_checks` cuts the whole program on a fresh stock:

- rapids whose stamp is under the material + 0.05 mm;
- gouges: stock below the model's lowest 3×3 neighbour by more than
  0.05 mm.

The page adds:

- machine travel: stock size and program Z span against the ini limits;
- tool depth against the cutting length;
- the planner's notes.

Playback (`NcCamPage._prepare_play` / `_advance_to`) cuts the same stock
progressively by program time. The Stock toggle is on at first.

### Grid size and stamp placement

- **Detail setting:** the playback's stock takes its grid from Settings ›
  3D View › ncCam Simulation Detail (`viewport_config.SIM_DETAIL`: cells
  along the stock's longer side and the smallest cell, `sim_detail()`;
  Normal = `SIM_CELLS` 500 / `SIM_MIN_CELL` 0.2 mm, as the checks use).
  The checks (`run_checks`, `gcode_sim.check`) and the planner keep the
  default grid, so their results don't depend on the setting.
- **Cost:** cutting time grows about with 1/cell³ (samples × stamp cells):
  on the PC the ring's program cuts in 0.19 s at 0.2 mm, 0.41 s at
  0.12 mm, 0.55 s at 0.1 mm; the view also draws 1/cell² cells. Playback
  has a per-frame budget, so a fine grid plays slower, it doesn't freeze;
  End cuts the rest at once.
- **Stamps where the tool is (`PHASES` = 4):** a stamp on the nearest cell
  centre moved the tool a cell at a time, and a V-bit's or ball's wall got
  ribs a cell apart. `cut` picks one of PHASES² cached stamps for the
  tool's offset in its cell (`_stamp(tool, cell, phase)`); `rapid_hits`
  places it the same way (snapped, a retract from a cut's end touched the
  wall it had just made). About 1.7 × the snapped cut.
- **Tried and dropped:** blurring the heights when stopped (fuzzy edges,
  and the stock spread over the part's walls); cutting the tool's edge
  cells part way (soft walls); an exact, vectorized distance-to-path cut
  (exact, but 2-6 × slower than cached stamps).

Tests: `StampPlacementTest` in `tests/test_nccam_chamfers.py`.

### Drawing the simulated stock

The **real part** (its mesh, with the feature colours) is always drawn.
The simulated stock is drawn **only where material is left above it**, in
`NCCAM_STOCK_COLOR`, opaque.

Two earlier versions failed:

- A see-through stock surface over the part: the two lay on each other
  (the stock top on the part's top, the floors) and flickered
  (z-fighting).
- The stock grid alone, coloured as the part where cut: no flicker, but
  the part became a copy of the grid. Its walls were stepped
  (0.25-0.4 mm cells), it had no bottom (a height grid is a top surface
  only), and edges showed rims and slivers where the part's grid and the
  stock's don't line up.

The stock's height grid is used like this:

1. `simulate.part_on_grid` samples the part's top heights
   (`Features.heights`, which STEP and designed parts both have) at the
   simulation cells. `run_checks` uses it too.
2. `simulate.part_reach` takes the highest part height around each cell
   (3 × 3). A cell on a wall's edge can sample "no part" while it is cut
   exactly to the part beside it; against the reach it counts as
   finished, not as a rim of material along every wall.
3. `simulate.surface_states` classes each cell:
   - `SURFACE_STOCK`: more than `FINISH_TOLERANCE` (0.1 mm) above the
     reach;
   - `SURFACE_PART`: cut down to the part;
   - `SURFACE_THROUGH`: Z ≤ 0.01.

   Where the stock top is the part's top (no facing), the cell is
   finished.
4. `simulate.quad_states` gives each quad its **highest** corner's state.
   A wall belongs to what stands above it.

The view (`NcCamView.show_simulation` / `update_simulation`) then:

- **Hides finished cells:** only the `SURFACE_STOCK` quads are drawn.
  Where the cut has reached the part or gone through, the real part shows:
  smooth, closed, with holes you can see through.
- **Draws points no lower than the reach:** Z is `max(cut, reach)`. The
  material left is then the layer between the part and the stock's top.
  Drawn down to the bed, a thin layer left on a rounded edge (a fillet)
  made a full-height wall beside the part's own, and the two interleaved
  in stripes.
- **Closes the stock underneath:** the grid is doubled at Z 0 for a
  bottom, drawn only outside the part's footprint (tabs, the margin).
  Inside the footprint, the part's own bottom closes it.
- **Hands VTK only the visible triangles:** `_set_sim_triangles` rebuilds
  the cell array, and only when the visible set changed. This VTK ignores
  the "hidden cell" ghost flags, so they can't be used to hide quads.
- **Redoes only the rectangle a frame changed:** `drawn` holds the Z drawn
  last. A frame takes about 2-4 ms on the PC, and about 10 ms when the
  triangles change.
- **Uses some ambient light, on the part and the stock:** the light comes
  from the camera, and a wall seen edge-on went black.

**Stopped playback: a smooth surface** (`update_simulation(stock,
smooth=True)`, `_smooth_poly`). The page asks for it when playback is
paused or ends, and after a seek; every playing frame stays on the quads
above, which are fast enough for the Pi.

- The quads drawn whole, each by its highest corner, put the grid's
  staircase along every edge of what's left: saw teeth along a chamfer's
  band.
- Instead, the quads with material at a corner are cut
  (`vtkClipPolyData`) along the zero line of `simulate.material_field`.
  That field is how far the stock is above where it would be finished:
  the part's reach + 0.1 mm, or the bed off the part.
  - Across a band on a sloped face, it changes smoothly, so the edge
    comes out round.
  - Down a wall, it goes from the wall's height to about zero, so the cut
    lands at the wall's foot, where the quads end anyway.
- Then point normals (`vtkPolyDataNormals`, creases above 50° kept) and
  Gouraud shading: the facets of round walls no longer show as stripes.
  The quads keep flat shading.
- Built once per state of the stock (`version`); the smooth polydata
  replaces the quads as the mapper's input, and the next playing frame
  puts the quads back.
- Tried and dropped:
  - softening the heights first ([1, 2, 1] blur): a height lifted to the
    part beside a wall spread past it, skirts round the part and plates at
    the tabs' feet;
  - a windowed-sinc pass: it warped the tabs.

Material the program leaves shows up in orange:

- the tabs;
- the inside corners of a pocket a round tool can't reach;
- the fillets when "Finish sloped faces" is off, and the chamfers with
  no V-bit (a thin band on the edges).

Their surface is still the grid, so it is stepped, but it is only the
leftover.

## Simulating any G-code program (gcode_sim.py)

The Model step's "Simulate a G-code program" card puts the page in
G-code mode (`NcCamPage._source == "gcode"`): Stock & Zero places a stock
under the program, Operations is skipped, and Preview plays and checks it
with the usual playback (`_prepare_play`, smooth stock when stopped).

- **Reading:** in the worker, `gcode_interp.parse_gcode_points` (the 3D
  view's interpreter: rs274 in a subprocess on LinuxCNC, the G0/G1
  fallback elsewhere) gives points in program coordinates with their line,
  move type and feed. The preview parse blanks T words, so
  `active_tools(text, initial)` scans the file for which tool is in the
  spindle on each line: T selects, M6 loads (a move on the M6 line runs
  after the change), M61 Q sets; `T#<param>` isn't guessed. The tool in
  the spindle before the program (the bridge's `toolChanged`) is the
  initial one. `moves_from_parse` refuses an empty program, a non-finite
  point and more than `MAX_MOVES` (5 M) points.
- **Tools:** `resolve_tools` maps numbers to the tool table's CamTools;
  a missing one (or no tool before the first M6) is drawn as a 3 mm flat
  end mill, with a note.
- **Stock:** `fit_setup` picks, per axis, the zero on the low edge, the
  centre or the high edge, whichever gives the smallest stock holding
  every cutting move's tool centre plus the radius. A centre up to one
  radius past the zero still counts as the stock's edge (an edge cut, an
  engraving from the corner). Z0 is on top when the program cuts below
  zero (thickness = deepest cut), else on the bed. Sizes are rounded up
  to 0.5 mm.
- **Program:** `build` makes a `planner.Program` in the stock frame
  (`point + setup.zero_point()`): one ToolPath per run of the same tool
  (colours from the feature palette in turn), its segments the runs of
  rapid or cutting moves, each starting at the previous end. No F before
  a move: 1000 mm/min (only the time and playback speed).
- **Checks:** `check` cuts it on a fresh `simulate.Stock`: rapid hits,
  the deepest cut under the stock, cutting moves whose centre leaves the
  stock below its top. `check_lines` adds travel, cutting length, the
  zero, and, without the `gcode` module, that arcs are straight lines.
- **Page:** the material and tabs cards, the part's cards, the name field
  and Save are hidden; Load emits `loadRequested` with the file itself.
  Opening a STEP file or a design leaves G-code mode. The main window
  gives the page `stackside.current_file_path` for "Simulate the Loaded
  Program".

Tests: `tests/test_gcode_sim.py` (tools per line, fit, build, checks, the
sample program, and the page from the loaded program to Load).

## Tests

`tests/test_nccam_chamfers.py` covers chamfers:
- found on the ring (cones), on the chamfered block and Onshape's plate
  (planes and corner cones chained into loops);
- not found on a fillet or on flat parts;
- the V-bit's angle from the name and the library, and its cone stamp;
- every chamfer fixture planned with no gouge and no rapid into material;
- the tip on the lower edge (+ the tip's flat, mitred);
- no V-bit, or the wrong one chosen by hand, skipped with a note.

It also covers the kernel reply's checks, `read_part`'s fallbacks, and the
smooth stock. `tests/test_cad_kernel_plugin.py` runs `read_step` on the
real kernel when one is installed.

The ring (`ring-chamfers.step`) was exported by the CAD Kernel, and
`rounded-chamfers.step` (rounded corners, holes, in metres) made with the
same engine.

`tests/test_nccam.py` covers:

- the parser (escapes, complex entities, refusals, units, size limit);
- the five fixtures (sizes, closed positive volume) and orientation;
- the analysis results;
- tool names and cutting limits;
- every fixture planned with no rapid into material and no gouge;
- slopes, order, tabs and layers;
- G-code words and zero;
- comment sanitising;
- the page, from opening a file to a saved program.

The fixtures in `tests/fixtures/nccam/` are FreeCAD and Onshape exports.

## Limits and next steps

- 2.5D from the top, one setup; no undercuts.
- Chamfers need a V-bit of their angle: a chamfer can't yet be cut with a
  ball end mill as a 3D finish of only those faces, or with a smaller
  V-bit in several offset passes.
- Fillets are cut only by the 3D finish (parallel passes along X); no
  corner-rounding bit yet.
- Wall accuracy is the planning cell (0.05 to 0.4 mm), interpolated by
  marching squares; holes are exact.
- No rest machining of corners with a smaller tool yet; no adaptive
  clearing; no assemblies (every solid is meshed where it is in the file).
- The machine's work offset isn't read: the travel check compares sizes,
  not positions.
