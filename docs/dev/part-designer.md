# Part designer (spec, for review)

Status: phases 1 and 2 **built** on branch `feature/part-designer`; phases 3 and 4 to do. User manual: `docs/user/part-designer.md`.

## Goal

Draw a router part on the controller itself (a plate with pockets, holes,
slots and an outline) and send it straight to ncCam for toolpaths. It's
for the 2.5D parts most router work is made of, without a CAD program,
a STEP file or a USB stick.

It is **not** a 3D CAD system: no revolve, shell or fillets on solids (see
"Out of scope"). Those parts still come from CAD as STEP into ncCam.

## Where it lives

- ncCam's **Model** step gets two ways in: **Open STEP File…** (as today)
  and **Design a Part…**.
- **Design a Part** opens the designer in the right column, with the 2D
  drawing in the left column (where ncCam's 3D view is). A **2D / 3D**
  toggle shows the part in 3D (read only).
- **Send to ncCam** turns the design into ncCam's part and features and
  goes on to **Stock & Zero**. Back in the designer, the design is kept
  and can be changed and sent again.

## What you can draw

Units: mm. One part, seen from the top. The part starts as a **plate**:
width, depth, thickness (the stock and the part's top).

**Shapes** (sketch entities, all on the top face):

| Shape | Parameters |
|---|---|
| Rectangle | corner or centre, width, depth, corner radius |
| Circle | centre, diameter |
| Slot | two centres, width (rounded ends) |
| Polygon | centre, sides, size (across flats or corners), rotation |
| Polyline | points; each segment straight or an arc (bulge); closed |
| Text (later) | single-line font, height (engraving only) |

**Features** (what a shape becomes):

| Feature | Parameters | Result |
|---|---|---|
| Outline | (one closed shape) | the part's outer shape; replaces the plate's rectangle |
| Pocket | depth | material removed down to a flat floor |
| Through cut | | an opening |
| Hole | Ø, depth or through | a hole, cut by a drill or a spiral (ncCam) |
| Island | (inside a pocket) | material kept, back to the pocket's top |
| Chamfer (later) | width | top edge chamfered with a V-bit pass |

**Patterns**: copy a feature in a line (count, spacing, angle) or around a
centre (count, angle). **Mirror** about X or Y through the plate's centre.

Features stack in the order listed (like a feature tree): a pocket inside a
pocket is deeper, an island inside a pocket comes back up. Each one can be
edited, hidden or deleted.

## Touch-first editing

- Every shape is placed and sized by **typed values** (on-screen keyboard),
  never by dragging alone: a finger isn't precise enough.
- Tapping in the drawing places a point **snapped** to the grid
  (1, 5 or 10 mm), to the plate's corners, edges and centre, and to other
  shapes' corners, centres and midpoints. The snap point shows before
  you lift your finger; then the values can be typed.
- Dimensions show on the drawing. Tapping one edits it.
- Undo / Redo (every change), zoom and pan (two fingers, or the
  Orbit/Pan/Zoom-style buttons), Fit.
- With a mouse: drag to place, wheel to zoom, the same snapping.
- Esc cancels placing (`DesignPanel.cancel_placing`, a `QShortcut` on the
  2D values widget, so it is off in 3D where the plugin's view has its
  own): the design and the Undo depth saved when placing started come
  back, so a polyline's new points go, and leave no Undo steps.

## Data

- A design is a JSON file (`.lyd`) in **`design_files/`** next to the ini
  (beside `step_files/` and `nc_files/`). It is versioned and holds the
  plate, the shapes, the features and the patterns, all in mm.
- Loading validates everything, since a file is untrusted:
  - a schema version;
  - known types only;
  - finite numbers within limits: sizes 0.01 to 5000 mm, at most 2000
    shapes, at most 100 points per polyline, at most 500 pattern copies;
  - no self-intersecting outlines;
  - a 2 MB file limit;
  - saved atomically (temporary file, then rename).

## Geometry (no new dependency)

- Shapes become closed polylines: arcs sampled to 0.01 mm chord, so the
  planner's grid, not the sampling, sets the accuracy.
- Features are applied to a **height grid** (the same `heightmap.Grid` as
  ncCam), in order: plate = thickness inside the outline, pocket =
  min(height, top - depth), through = none, island = back to the height
  around it. This is exact at the grid's resolution and needs no 2D polygon
  booleans. ncCam's planner then works on it unchanged.
- Holes are also kept as **exact holes** (centre, Ø, depth), as ncCam's
  STEP analysis makes them, so they get drill or spiral operations at
  their true size.
- ncCam's `Features` come straight from the design: regions from the grid,
  holes from the design, floors from the pocket depths. There are no sloped
  faces or undercuts, by construction.
- The 3D preview is the height grid as a surface, like ncCam's simulation,
  with the shapes' outlines drawn on top.

## Integration with ncCam

- New in `cnc_ui/nccam/`, no Qt:
  - `design.py`: the data model, validation, load/save, patterns;
  - `design_geometry.py`: shapes to polylines, features to heights, to
    `Part`/`Features`.
- `planner.plan` needs a `part` with `size` and a mesh only for the sloped
  faces operation and the outline. The designer gives a `Part` whose mesh
  is built from the height grid (top surface and walls), so the planner
  stays one code path.
- Later: **Export STEP**. A design is flat and cylindrical faces only, so
  writing AP214 for it is feasible without a kernel. Not in the first
  version.

## Out of scope (first version)

- 3D modelling: revolve, sweep, loft, fillets and shells on solids, sloped
  walls (only the V-bit chamfer later).
- Parametric constraints (equal, tangent, coincident solved together):
  shapes are placed by values and snapping, not by a constraint solver.
- Several parts or assemblies; sides other than the top.

## Phases

1. **Model and geometry**: data model, validation, load/save, shapes to
   polylines, features to heights, `Part`/`Features` for ncCam, tests
   (each feature, stacking order, patterns, the limits, a design through
   `planner.plan` with no gouge).
2. **Designer page**: plate, shapes with typed values, features list,
   undo/redo, save/open, Send to ncCam; the 2D drawing with snapping.
3. **Patterns and mirror**, the 3D preview, dimensions on the drawing.
4. **Later**: chamfer (V-bit), text engraving, STEP export.

Each phase updates the user manual (`docs/user/`), this file, the
changelog and `docs/web-simulator.md`.

## Decisions (review)

1. First built inside ncCam's Model step; then moved, at review, to its own
   sidebar section **Design** (replacing the Drawings placeholder): making
   a part and making its program are separate jobs. ncCam's Model step
   keeps a "Design a Part…" shortcut to it, and Send to ncCam switches to
   ncCam on Stock & Zero.
2. Designs are saved in `design_files/`.
3. A design starts from a plate (width, depth, thickness).
4. The first version is phases 1 and 2 together.
5. Data model: each feature holds its own shape (no separate shape list).
   It's simpler to edit, copy and undo, and a shape is never shared.