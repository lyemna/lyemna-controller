# Tool library (bits and holders)

## Why

The LinuxCNC tool table has only a number, pocket, diameter, offsets and a
comment. That is enough to run the machine, but not to draw the real tool
or to know a bit's type, flutes and flute length. ncCam had to guess those
from the comment ("2F CL22"). The tool library adds the shape without
touching the machine's truth:

- the tool table stays the only source of diameter and length offset
  (compensation, G43, TLS);
- the library only changes the 3D drawing and ncCam's choices.

## Files

| File | Role |
|---|---|
| `cnc_ui/tool_library.py` | Model (no Qt): types, checks, file, outlines, Fusion 360 import |
| `cnc_ui/tool_library_store.py` | `ToolLibraryStore`: the one shared copy, `update()` validates, saves, emits `changed` |
| `cnc_ui/widgets/tool_graphics.py` | QPainter side views: icons, `ToolPreview` |
| `cnc_ui/widgets/tool_mesh.py` | VTK mesh: outlines revolved around Z, cell colours per part |
| `cnc_ui/widgets/tool_library_page.py` | Tools page › Library tab |
| `cnc_ui/widgets/tool_library_dialogs.py` | New picker, bit editor, holder editor, Bit & Holder of a tool |
| `cnc_ui/widgets/tool_settings_page.py` | Settings › 3D View › Tools tab (defaults); `settings_dialog.py` adds it to the 3D View page (`Viewport3DSettingsPage.add_tab`), and `open_over(host, "Tools")` opens that tab |
| `tests/test_tool_library.py` | Checks, round trip, outlines, import, icons and mesh |

Wiring (`main_window.py`): the store is made with the other machine-side
stores (kept across a theme rebuild) and bound after `_build_ui`. It feeds
the Tool Table tab (`set_tool_library`), the Library tab (`bind`), the
Settings page, the machine 3D view (`Viewport3DWidget.set_tool_library`)
and ncCam (`NcCamPage.set_tool_library`, which also gives it to
`NcCamView`). All connections are bound methods (theme rebuild rule).

## Model

- `Cutter` (frozen): `id`, `name`, `type`, `diameter`, `flutes`,
  `flute_length`, `shoulder_length`, `shank_diameter`, `overall_length`,
  `corner_radius`, `tip_angle` (included), `tip_diameter`, `material`,
  `vendor`, `product_id`, `notes`. All in mm and degrees.
- `Holder` (frozen): `id`, `name`, `segments` (`Segment(height,
  lower_diameter, upper_diameter)` from the bottom face up, the Fusion 360
  model), `vendor`, `product_id`, `notes`.
- `ToolSetup(cutter, holder, stickout)`: per tool number. Empty id or
  `None` stickout means the default.
- `Defaults(cutter, holder, stickout)`.
- `Library(cutters, holders, tools, defaults)`. Edits return new
  libraries (`with_cutter`, `without_cutter`, `with_setup`, ...).
  `without_*` sends the tools and defaults that used the item back to the
  default, so no reference ever dangles.
- `resolve(number, diameter)`: what to draw. It is the tool's own bit,
  else the default bit at the table's diameter (`sized_like`), else
  `generic_cutter(diameter)`. The stickout is clamped between the flute
  length and the overall length.
- `cam_info(number)`: `(cam_kind, flutes, flute_length)` or `None` when
  the tool has no bit of its own. `materials.tool_from_table(tool,
  library)` uses it before the name rules.

### Types are data

`CUTTER_TYPES` holds one `CutterType(key, name, category, cam_kind,
extra_fields, has_flutes)` per type. The editor shows `COMMON_FIELDS`
plus the type's `extra_fields`. The outline is built in `_tip_outline`.
To add a machine type's tools (lathe inserts, a drag knife), add types,
their fields and their outline. Nothing else changes. Turning tools are
not modelled yet: their outline is not a solid of revolution around the
spindle axis.

## File: `tool_library.json` next to the ini

```json
{
 "format": "lyemna-tool-library",
 "version": 1,
 "defaults": {"cutter": "flat-6-2f", "holder": "er16-nut", "stickout": 30.0},
 "tools": {"1": {"cutter": "ball-6-2f", "holder": "iso30-er20", "stickout": 25.0}},
 "cutters": [{"id": "flat-6-2f", "name": "Ø6 2F flat end mill", "type": "flat", "...": "..."}],
 "holders": [{"id": "er20-nut", "name": "ER20 collet nut", "segments": [[4, 28, 34], [15, 34, 34]]}]
}
```

- No file: `default_library()` (generic metric bits and holders; typical
  catalogue sizes, not vendor data).
- A bad file: the built-in library is used and the reason goes to the
  Problems log. The file is left alone until the next save, which first
  copies it to `tool_library.json.bad`.
- Every value is checked on load and on every edit (`validated()`):
  - types and ranges (`CUTTER_FIELDS`, `SEGMENT_FIELDS`, `STICKOUT_FIELD`);
  - finite numbers, no booleans;
  - ids `[A-Za-z0-9_.-]{1,40}`;
  - text at most 80 characters (notes 400), with no control characters;
  - shapes that hold together: shoulder ≥ flutes, overall > shoulder,
    corner radius ≤ D/2, V tip < D;
  - references that exist.
- Limits: 4 MB, 5000 bits, 1000 holders, 64 segments, 600 mm holder.
- Written atomically (`atc._write_atomic`: temp file, fsync, rename).

## Outlines and drawing

`cutter_outlines(c)` gives `[("flute", pts), ("shank", pts)]`, and
`holder_outline(h)` gives one outline. Each outline is a list of `(r, z)`
points from the axis at the bottom to the axis at the top, with the tip at
z = 0. `tool_outlines(cutter, holder, stickout)` moves the holder up to
the stickout.

- **3D** (`tool_mesh`): each outline is swept around Z in numpy (36 steps)
  rather than with VTK's rotational extrusion filter, whose class name
  differs between Debian's VTK and pip's. Triangles that collapse on the
  axis are dropped. Normals are split at 40°, so steps and tapers stay
  crisp. The outlines are closed solids, but only the outer shell is
  meshed (`_visible_surfaces`): the bit is cut at the holder's bottom, and
  where two parts meet only the ring the wider one sticks out by is kept.
  The faces point outwards and the actor culls back faces. Inner lids,
  the shank inside the holder and the far wall showed through a
  transparent tool (Settings › 3D View › Tools, 25 % by default), and z-fought with
  the Pi's depth buffer when zoomed in. `test_mesh_is_one_outward_shell`
  checks every built-in bit and holder: watertight (each edge in two
  faces) and a positive signed volume.
- **Transparency**: both 3D views call `tool_mesh.use_depth_peeling` on
  their renderer. VTK 9.3's default translucent pass blends backwards on
  the Pi's Mesa V3D driver: measured over a red background, opacity 0.9
  gave 90 % red and 0.1 gave 90 % of the object, so the Tool transparency
  slider worked in reverse. Depth peeling (alpha bit planes, 4 peels,
  occlusion ratio 0.1; MSAA only with Smooth lines, see `3d-view.md`) blends correctly there and on Windows, at
  about the same frame time on the Pi. Parts are coloured by RGB cell data (`TOOL_FLUTE_COLOR`,
  `TOOL_SHANK_COLOR`, `TOOL_HOLDER_COLOR` in `theme.py`), so the tool stays
  one actor. The machine view swaps the mesh in place (`set_tool_shape`)
  on `bridge.toolChanged` and `store.changed`, so all the existing
  `SetPosition` / visibility code is unchanged.
- **2D** (`tool_graphics`): the same outlines, mirrored and filled with a
  left-lit gradient. Icons are cached (`lru_cache`, the items are
  frozen). Bit icons are cropped to 3 × D, where the types differ. The
  holder is painted last, over the shank.

### Transparency

Settings › 3D View › Tools also sets **Tool transparency**, 0 to 90 % (25 by
default), saved as
QSettings `viewport_globals/tool_transparency`.

- It is a display preference, like the other 3D view globals, not
  machine data, so it is not in the library file.
- `viewport_config.tool_opacity()` turns it into VTK opacity, clamped
  (junk, NaN and infinity give the default). Both views read it at start.
- On Save the page emits `toolTransparencyChanged`. The main window then
  calls `set_tool_transparency` on both views: the opacity of the one tool
  actor changes, not the mesh.
- **Show the holder** (`viewport_globals/show_tool_holder`, off by
  default) works the same way: `toolHolderShownChanged` leads to
  `set_show_tool_holder` on both views, and `tool_mesh.resolved_parts(...,
  show_holder)` leaves the holder out. The machine view rebuilds its mesh
  at once. ncCam's view redraws its last playback tool, because the flag is
  part of its tool key.
- `save_globals` now merges with the saved values, and `reset_globals`
  takes keys, so the 3D View page's Save and Reset leave this value alone.

## Fusion 360 import (`import_fusion`)

- A `.json` file, or a `.tools` zip with one inside. The file is at most
  32 MB, and the zip member's declared size is checked and its read capped
  at the same limit (no zip bomb). It must be UTF-8.
- `data[]` entries are mapped with `FUSION_TYPES`. The geometry keys are
  `DC` (diameter), `NOF` (flutes), `LCF` (flute length),
  `shoulder-length`, `SFDM` (shank), `OAL` (overall length), `RE`
  (corner radius), `SIG` (drill point angle), and `TA` (chamfer half
  angle, doubled) with `tip-diameter`. `unit: inches` is ×25.4, and a
  holder has its own `unit`. `BMC` gives the material.
- Holders come from `type: holder` entries and from each tool's
  `holder`. They are de-duplicated by name and segments (Fusion repeats
  them in every tool). `merged()` also skips holders already in the
  library.
- Every bit and holder goes through `validated()`. Unsupported types and
  bad values are counted per reason (`ImportResult.skipped`) and shown
  before the operator confirms. T numbers in the file are not applied.

We have no access to vendor databases. Makers publish Fusion 360
libraries on their sites, or through Fusion's "Download Vendor
Libraries", and the operator imports the file. The data stays under its
maker's terms.

## Tool Table buttons

Two rows (`ToolTablePage.__init__`): Add, Remove and Rename with icons,
a stretch, Save (`add.svg` and `edit.svg` themed; `trash.svg` and
`save.svg` tinted `COLORED_TEXT`, the red / green buttons' text colour,
in every theme), then Bit & Holder, rack, Load, Store, Unload and
Revert. The Library tab does the same (`ToolLibraryPage`): New, Edit,
Delete with icons, a stretch, Import; then Duplicate, Set as Default,
Add to Tool Table. One row didn't fit a
narrow page: the labels were cut. The table file's path is only the
title's tooltip.

## Unsaved tool table edits

The Tool Table tab edits a copy; only Save writes `tool.tbl` and makes
LinuxCNC reload it. So that nobody walks off thinking M6 already knows a
new tool, `ToolTablePage.confirm_leave()` asks Save / Cancel
modifications / Back when the page is dirty (it first commits a cell
still open in its editor). `main_window._on_section_selected` calls it
when leaving the Tools section, Settings included (its Save can rebuild
the UI and drop the page), and `closeEvent` before the close question.
On Back the sidebar is set back to Tools. The Library tab doesn't ask:
the edits stay, and "Add to Tool Table" relies on that.
Tests: `tests/test_tool_table_unsaved.py`.

## Tests

`tests/test_tool_library.py` covers:

- the built-in library;
- the file round trip, and bad or oversized files;
- cutter and holder checks;
- delete sending tools back to the defaults;
- `resolve`;
- that outlines are closed on the axis, with the ball and V shapes right;
- `cam_info` through `materials.tool_from_table`;
- the import: types, inches, holders kept once, skips, `.tools` zip,
  non-libraries, the size limit;
- icons, and the mesh with its colours.
