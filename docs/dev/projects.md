# Projects: the .lyp file, tabs and the Start page

The Design section works on **projects**: one file that holds everything
in the scene, several open at once in top-bar tabs, and a Start page to
make, open and find them. ncCam shows the same top bar strip.

## Files

| File | What |
|---|---|
| `cnc_ui/project.py` (no Qt) | The project model, the `.lyp` format and its checks, the recent list, the samples. |
| `cnc_ui/project_session.py` | `ProjectSession` (QObject): the open projects (tabs) and the one shown. Kept with the machine side. |
| `cnc_ui/widgets/project_controller.py` | `ProjectController`: New / Open / Import / Save / Save As / Close, tabs, Undo / Redo, the preview picture. Rebuilt with the UI. |
| `cnc_ui/widgets/project_bar.py` | `ProjectBar`: File menu, Save, Undo, Redo, Start, tabs, +. Lives in the top bar. |
| `cnc_ui/widgets/start_page.py` | `StartPage`: the left menu and the New / Recent / Samples cards. |
| `examples/projects/*.lyp` | The samples, made by `tools/make_project_samples.py`. |
| `tests/test_project.py` | Format, recent list, samples, session, controller and top bar. |

## The format (`.lyp`)

```json
{
 "format": "lyemna-project", "version": 1, "kind": "part",
 "name": "Mounting Bracket", "description": "...",
 "created": "2026-12-18T09:30:00Z", "modified": "2026-12-18T10:02:41Z",
 "app_version": "1.0.1", "view": "3d", "modeling": "classic",
 "design": { "format": "lyemna-design", "version": 1, "plate": {...},
             "features": [...], "model3d": [...], "base3d": "empty" },
 "thumbnail": "<base64 PNG>"
}
```

- **The part is the part designer's design** (`nccam/design.py`), whole:
  the plate and 2D features, `base3d`, and `model3d`. Both ways of
  modelling are already in `model3d`, so the project file supports both
  with no format of its own:
  - **classic**: the features drawn with the 3D tools (`extrude` with its
    `sketch` entities, `dims` and `cons`; `fillet` / `chamfer` with their
    edges; construction `plane`s), in order;
  - **nodes**: the `nodes` entry (the graph, the cards' `positions`, the
    User Data controls, `count`), then the features the graph compiled
    to, then any features added with the 3D tools on the node part.
  `modeling` ("nodes", "classic" or "2d") is written for people and tools
  that read the file; it is worked out again on load, never trusted.
- **view**: the view shown when saved ("2d" / "3d"); opening puts it back
  when a plugin gives the Design section a 3D view.
- **thumbnail**: a PNG, at most 480 × 300 when the app writes it
  (`THUMBNAIL_SIZE`), refused over 512 KB or 1024 px a side.
- **kind**: "part" only. `PLANNED_KINDS` (assembly, drawing) are refused
  with "can't open yet" rather than opened half-understood; their editors
  will bring their own fields and a new `version` if needed.

### Checks (untrusted input)

`from_dict` checks everything and raises `ProjectError` with a message
for the operator: the format and version (a newer version says "update
the controller"), the kind, the view, names (one line, 80 characters, no
control characters), the description (300), the times (ISO 8601), the
app version (`[0-9A-Za-z.+-]`), the part (through `design.from_dict`, so
`model3d` is plain JSON within its limits; the plugin's kernel checks
what it means), and the picture: base64, size, PNG signature and IHDR
size read from the header, never decoded here (Qt decodes it for the
card). Files over 8 MB are refused before parsing. `save` checks the
data it is about to write loads back, then writes a temporary file,
fsyncs it and renames it over the target.

Older `.lyd` designs open as a project (`load`, `from_design_file`): a
new, unsaved project, so Save writes a `.lyp` and the `.lyd` is left as
it was.

## Tabs and the Design page

There is one Design page (`DesignPanel`) and one 2D canvas; the session
holds the projects. Switching tabs:

1. `stash()`: the page's `state()` (the design as `to_dict`, Undo, Redo,
   the selection) and the view shown go into the tab left.
2. `session.set_current(index)`: `currentChanged` makes the main window
   show the Start page or the design area (`_apply_design_start`).
3. `_load(index)`: `set_state` (or `set_design` for a tab never shown),
   then the tab's 2D / 3D view.

So each tab keeps its own Undo. The page publishes the design to the
`DesignFeed` as before, so a plugin's 3D view follows the tab shown.

**Unsaved changes**: `DesignPanel.edited` (emitted by `_commit`, `undo`
and `redo`, never by `set_design` / `set_state`) marks the tab " *" and
copies the design's name to the tab. The page's name field is the
project's name.

**A theme change** rebuilds the page and the controller, not the session:
`_rebuild_ui` calls `projects.stash()` first, and the new controller's
`restore()` puts the current tab back on the new page. The controller is
a child of the Start page, so it goes with the old UI (the long-lived
session's and feed's connections to it drop with it).

**Quit**: `closeEvent` asks through `confirm_quit()` when a tab has
unsaved changes.

## Undo / Redo

The top bar's Undo / Redo do what Ctrl+Z / Ctrl+Y do where the operator
is:

- 2D: the page's `undo` / `redo`; the buttons follow `can_undo` /
  `can_redo` (refreshed on `DesignFeed.historyChanged` and each edit).
- 3D: the design view's own `undo` / `redo` when it has them (the CAD
  Kernel's `CadDesignView`: the sketch's history while sketching, else
  the design's). A sketch's steps don't report, so both buttons stay
  enabled in 3D.

The strip has no Ctrl+Z shortcut of its own: two shortcuts on one key
fire neither, and the 3D view and text fields keep theirs.

## The preview picture

At Save, `ProjectController.thumbnail()` takes the view on screen: in 3D
the first widget in the design view with `snapshot_png()` (the CAD
Kernel's `CadView`, also used by the Claude Code link), else the 2D
canvas's `grab()`. `png_bytes` scales it to fit 480 × 300 and flattens it
on `APP_BG` (a GL picture can be see-through). When the area isn't on
screen (nothing to take) the previous picture is kept.

## Start page

`StartPage` only asks (`actionRequested`, `openRequested`,
`sampleRequested`); the controller does the work and fills it with
`show_projects(recent, samples)`. Cards are `QPushButton`s holding
labels (taps, keys and focus as any button; `sizeHint` from their
layout). `CardGrid` puts them in as many equal columns as fit at the
card's minimum width, and gives empty columns their share too, so two
cards keep a card's width.

While it shows, the pages column is hidden (`_apply_hal_pages` covers
both the HAL toggle and this), and the left column is the Start page
(`_design_left_view`).

**Recent** (`recent_projects.json` in `app_log.state_dir()`): up to 12
absolute paths, newest first, rewritten atomically; entries that are not
`.lyp` / `.lyd`, not absolute, missing, or damaged are dropped on read;
a file that fails to open is forgotten. Writing the list never stops a
save.

**Samples** (`examples/projects/`): opened as new, unsaved copies, so
the shipped file is never changed. Two: `mounting_bracket` (classic)
and `mounting_bracket_nodes` (the same part as a node graph, so both
ways can be compared: Number nodes for the sizes, an Add node for the
bore's plane at thickness + boss height, since a cut goes down from its
sketch's plane; the sizes are User Data sliders, `user_data.check_control`).
Its plate is one sketch, as the classic one: the outline (a Rectangle
with its own fillet) and the holes (a guide Rectangle, a Construction
inset 12 mm, a Circle at its corners) and the bore (a Circle) as three
branches brought together by a Merge Sketches, then one Extrude. The
boss is a Circle with `ring` = (bore − boss) / 2, below 0: inside
(Subtract, Divide),
extruded on the top face as a body of its own; the plate and the boss
both go into the Part "Mounting bracket", which combines them into one
body. 39 of the picture's 144,000 pixels differ from the classic one
(the mesh where the bore meets the boss), the part is the same.
Both have a 1.5 mm chamfer round the plate's top outline and 0.8 mm on
the holes' top rims: classic by the edges' middle points (a circle's is
half way round, towards −X), nodes by rule (both Chamfers `end` of the
plate's extrude, each kept to its shapes: the outline's, the holes'). `tools/make_project_samples.py`
builds them with the CAD Kernel plugin's own code (`sketch.py` for the
classic one, `design_nodes.py` / `node_view.part_model3d` for the node
ones) and draws each picture from the kernel's mesh: an iso view through a
numpy depth buffer, edges where nothing is in front of them, three times
larger then scaled down. It needs the installed plugin's kernel
(`plugins/.cad_kernel.data`); without it the samples are written with no
picture. Samples have no save time (they are templates); rerunning the
tool changes nothing when the parts don't. `tests/test_project.py`
checks the plugin's `check_model3d` accepts them and that each node
graph still compiles to the features saved after it.

**File menu entries from a design view.** `ProjectBar.extra_actions`
is a callable the controller sets to `ProjectController.file_actions`:
with a project open and a plugin design view, the view's
`file_actions()` gives `(text, callback, enabled)` entries, put before
Close Project each time the menu opens (removed and made again, never
piled up). The CAD Kernel's `CadDesignView` gives Export STEP… once the
kernel is installed, disabled while it is busy.

## Import

`.lyd`: a new project from the design. `.step` / `.stp`:
`stepImportRequested`, the main window opens it in ncCam (a STEP part has
no features to edit).

## Later

- Assembly and drawing kinds (the Start page shows them as Soon).
- ncCam's setup (stock, zero, operations) saved in the project.
- The 3D camera saved with the view.
