# Node graph: the shared model and canvas (branch `experimental-design-nodes`)

The HAL section's node editor is split in two: a generic node graph and
canvas that any node editor can use, and the HAL editor built on them.
The next user is planned: a parametric design made of nodes (Plane →
Sketch → Rectangle → Extrude, numbers wired into sizes) for the CAD
Kernel plugin.

| File | Qt | What |
|---|---|---|
| `cnc_ui/node_graph.py` | no | `Graph`, `Node`, `Pin`, `Signal`, `Problem`; cards (split halves, instances), flow layout (`auto_layout`, `layered_layout`, `auto_split`, `backward_wires`), `group_layout(family_of=…)`, containers (`container_ports`), `natural_key`, the limits (`MAX_INSTANCES`, `MAX_REROUTES`, `GROUP_COLORS`, `MAX_MONITORS`, `LAMP_COLORS`, `SIG_PREFIX`) |
| `cnc_ui/widgets/node_canvas.py` | yes | `NodeCanvas`: cards, typed pins, wires with rounded bends, rerouters, pan / zoom / pinch, Fit, grid and Snap, select and box select, groups, notes, containers, instances, split cards, pin order and hiding, Monitors and Lamps, the map, the details box, value editing, the context menus |
| `cnc_ui/hal_graph.py` | no | HAL: parser, edits on the text, checks, `HalGraph(Graph)`, `node_family`, `clean_layout`, simulator, halcmd. Imports the generic names back, so `hal_graph.card_node`, `hal_graph.Pin`… still work |
| `cnc_ui/widgets/hal_node_canvas.py` | yes | `HalNodeCanvas(NodeCanvas)`: only the HAL hooks, plus the module helpers other HAL widgets import (`type_color`, `draw_type_marker`, `node_icon_key`, `type_icon`, `component_type`) |
| `tests/test_node_canvas.py` | | The graph and canvas with a graph that is not HAL; HAL's canvas is the generic one with hooks |

## What a graph sets (NodeCanvas hooks)

A node editor subclasses `NodeCanvas` and sets:

| Hook | Default | HAL (`HalNodeCanvas`) |
|---|---|---|
| `TYPE_COLORS`, `UNKNOWN_TYPE_COLOR` | none, `HAL_UNKNOWN_TYPE_COLOR` | `HAL_TYPE_COLORS` |
| `MONITORS` | False (no Monitor / Lamp entries) | True |
| `type_color(kind)`, `draw_marker(...)` | from `TYPE_COLORS`, round dot | same |
| `node_icon_key(node)` | `glyph:` + family key (`input` / `output` for those); `file:<svg>` draws a file in its own colours | app icons (E-stop, spindle, probe, TLS, ATC), else the family glyph |
| `node_family(node)` | `node_graph.default_family`: the name's first part | `hal_graph.node_family` (EtherCAT, drives, motion…) |
| `node_description(node)` | Input / Output, `node.comp`, or "Node" | catalog text, "LinuxCNC or a driver" |
| `check_value(kind, text)` | any short text; `ValueError` | `hal_graph.check_value` (`HalEditError` is a `ValueError`) |
| `empty_layout()` | every layout key empty | `hal_graph.clean_layout({})` |
| `_add_menu_entries(menu, x, y)` | none | Nodes Commander, Add Input / Output by type, Add Component by category |
| `_search_entries(menu, text, x, y)` | none | Inputs / Outputs and catalog components matching |
| `_pin_menu_entries(menu, pin)` | none | none (Design: Add to User Data) |
| `STATUS_DOT`, `WIRE_LABELS`, `RENAME_NODES` | True, True, False | same (Design: False, False, True) |
| `header_button(node)` | "menu" (≡) for a component; "more" draws a ⋮ | same (Design: its eye icon, or none) |
| `set_pin_marks({pin: (text, colour)})` | none | none (Design: inputs a User Data value goes into, "width = Width") |
| `node_text(node)` | None | None (Design: "Width = 120" on a User Data card; a double tap edits it in place) |
| `node_color`, `wire_color`, `pin_color`, `node_tag` | the type's colour, `node.comp` | same (Design: a User Data card's colour and group) |
| `_node_menu_entries(menu, node)` | none | none (Design: User Data menu…) |
| `_wire_drop_entries(menu, pin, want, x, y)` | none | Output / Input of the pin's type, components with a pin that takes it |
| `dragEnterEvent` / `dropEvent` | none | pins from the HAL tree, nodes from the Graph tab's library |

The canvas's own controls: − + Fit top left (`_nav`); Arrange and
**View ▾** top right (`_bar`). The View menu holds the toggles as
checkable `QAction`s under their old names (`_select_btn`, `_snap_btn`,
`_grid_btn`, `_map_btn`, `_split_btn`, `_inst_btn`, `_groups_btn`:
`isChecked` / `setChecked` / `toggled` / `text` as before), like the
machine page's 3D View menu; one short row fits a canvas under the
Design 3D view.

Menus: `style_menu(menu)` gives a canvas menu and every submenu the
theme's `MENU_STYLE` and no system shadow, and on Windows 11 asks DWM
for no rounded corners and no frame (`DwmSetWindowAttribute`: a
submenu showed a white frame on a light-mode system); called on each
menu before it pops up, so the subclasses' submenus need nothing.

The canvas never edits the model: it emits requests (`connectRequested`,
`actionRequested`, `addComponentRequested`, `addWiredRequested`…), the
page edits its model and gives the new graph back (`set_graph`). The same
contract serves a design graph: the page turns the requests into design
edits.

A graph can also put its own buttons in the canvas's top-right row,
after Arrange and View ▾: `add_bar_button(button)` (the Design nodes'
Quit Nodes); the row stays in the corner as the canvas resizes.

A pin with `Pin.multi` (a design input that takes several wires) is
drawn by `draw_multi_marker`: a tall slot (a capsule along the card's
edge) instead of a round dot. It sits in several signals, so its wire menu's
Remove Connection sends `remove_wire_from` with `"signal>pin"` (only
that wire), not `remove_wire`. HAL pins are never multi: one net per
pin, unchanged.

## How the split was made, and checked

- The code was moved, not rewritten: the generic functions and the canvas
  class keep their bodies; only the HAL references became hook calls
  (`self.type_color`, `self.node_family`, `self.check_value`…) or
  `node_graph.` names. The HAL Add / wire-drop menus and the drops moved
  to `HalNodeCanvas` as they were, in the same order.
- The HAL tests (`test_hal_graph`, `test_hal_syntax`, `test_hal_hints`,
  `test_hal_access`) pass unchanged, apart from one: the Group title
  dialog is now asked from `node_canvas`, so its test replaces
  `node_canvas.ask_text`.
- The HAL canvas renders byte-identical PNGs before and after the split
  (traffic_light, estop_chain and level_check from `examples/hal`,
  arranged, fitted, a node selected), compared against `main`.

## Design nodes: the model (step 2)

`builtin_plugins/cad_kernel/design_nodes.py` (no Qt), tests in
`tests/test_design_nodes.py`.

- **Port types**: `number`, `plane`, `sketch`, `body` (wired), `option`
  and `text` (set on the pin, never wired; `SET_TYPES`). `text` is a
  numbers list ("1, 3, 5-7"): `parse_numbers` (1..10000, at most 100,
  ranges, `;` or `,`), stored tidied by `format_numbers` ("1-3, 5"). An unwired number input keeps its own
  value, as a HAL `setp`; a plane / sketch / body input must be wired,
  except Extrude's `target` (optional).
- **Node types** (`CATALOG`, by category): Values (Number), Math (Add,
  Subtract, Multiply, Divide), Planes (Plane XY / XZ / YZ, Offset Plane),
  Sketch (Sketch, Rectangle, Circle, Sketch Fillet, Sketch Chamfer),
  Selection (Corner Selection, Edge Selection), Features (Extrude,
  Fillet, Chamfer), Output (Part).
- **Selections** (0.46.0): port types `corners` and `edges` (wired, so
  a corner selection can't go into an edge input). A Selection node's
  output is `{"rule", "numbers"}`; a Fillet / Chamfer node's optional
  `selection` input, wired, wins over its own option and numbers
  (`_selection`), so one choice feeds several nodes.
- **Choices from a list**: `NodeCanvas.pin_choices(pin)` (a hook, () for
  HAL) gives an input's choices; `DesignNodeCanvas` returns
  `options_of(type, short)` for option inputs. A double tap
  (`edit_value`) or a drag released off the pin (not on another pin)
  opens `_choice_menu`: the choices, the current one checked; a pick
  emits `valueEdited`. `text` values are typed and tidied
  (`check_value`).
  Each input has a default and a range (sizes at least 0.01 mm, Extrude
  0.01 to 5000 mm, anything within ±100000).
- **A sketch is passed along a chain**: Sketch (on a plane) → Rectangle
  → Circle → Extrude. Each shape node takes `sketch`, adds its shape and
  gives `result`, so several shapes make one sketch (a circle inside a
  rectangle is a hole, as in the 3D sketch). No pin name is both an
  input and an output on one node (pins are "node.short").
- **`DesignNodes`**: `types` {id: type}, `values` {id: {pin: value}},
  `links` {input pin: output pin}. `add_node` (ids `<type><n>`, or a
  given id `^[a-z][a-z0-9_]{0,39}$`), `remove_node`, `connect` (either
  order; same type; a new wire into an input replaces the old; no loop:
  `downstream`), `disconnect` (an input, or every wire out of an
  output), `set_value` (`check_value`: a number in range, "12,5" read as
  12.5, no bool / NaN; an option among its choices), `order` (feeders
  first), `problems` (required inputs not wired), `graph()` (the
  `node_graph.Graph` the canvas draws: a signal per output, named after
  it), `to_dict` / `from_dict` (checked as if built by hand: unknown
  types, bad ids, odd values, two wires into one input, loops, more
  than 300 nodes or 1000 links are refused).

## Design nodes: compile (step 3)

`compile_model3d(doc)` works the nodes out in `order()` and returns the
3D features (`model3d`), the same the 3D tools make, so the kernel
worker, STEP export, Undo / Redo and the .lyd file are unchanged:

- Numbers flow through Math (divide by 0 refused; results within range);
  a wired number meets the input's range as a typed one (a -5 into a
  width is refused, naming the node).
- Planes are `sketch.plane_basis` dicts (`sketch.ORIGIN_PLANES`, moved
  there from the sketcher so this code needs no Qt); Offset Plane moves
  the origin along the normal and keeps the X direction.
- A sketch on a wire is a value `{"plane", "entities"}`, copied (never
  changed in place) by each shape node, its entity checked by
  `sketch.check_entity` (rect `p1` / `p2`, circle `c` / `r`).
- Extrude: `sketch.extrude_feature(Sketch(plane, entities), distance,
  mode, name=<node id>, body=<node id>)`; mode `new` without a target,
  else the `operation` (join / cut / intersect: the kernel applies it to
  the bodies the extrude touches). Its `body` output is the new body's
  name, or the target's.
- Errors are `NodeError("<node id>: <reason>")`, the sketch's own
  `ValueError`s included.

- Construction (`sketch` → `result`, `points`; `_construction`): the
  picked shapes (`shapes`: the last non-construction entity, or all)
  get `"construction": True` (`keep` convert, the default), or a copy
  is added as the guide (`keep` copy); a non-zero `offset` adds
  `sketch_ops.offset` of them as the guide instead (negative inside a
  closed shape; the sketch Offset tool's rules and errors). Profiles,
  `sketch_ops.corners` and `pick_corners`' `last` skip construction
  entities, so a guide is never extruded or rounded. `points` is
  `guide_points(guides, at)`: corners (rect corners, line / arc / open
  spline ends), centres (circle, arc, rect centres) or all, each once,
  as `[x, y]`. The choice is `at`, not `points`: a card's pin names are
  unique across inputs and outputs. `points` is a wired-only type
  (`WIRED_TYPES`, colour `DESIGN_PORT_COLORS["points"]` =
  `CAD_CONSTRUCTION_COLOR`), checked again where it is used
  (`_check_points`: 1..`MAX_POINTS` (200) finite pairs).
- Rectangle / Circle take an optional `points` input: unwired, one shape
  at x, y; wired, one shape per point moved by x, y (`_clones`), refused
  past `sketch.MAX_ENTITIES` (400) for the whole sketch. Clones are
  plain entities (no pattern feature): the kernel and the Browser see
  shapes, as if drawn one by one, so nothing downstream changes.
- Sketch Fillet / Chamfer (`sketch` → `result`): `pick_corners(Sketch,
  rule, numbers)` over `sketch_ops.corners` (its order is the corner
  numbers): `all`, `last` (the shape of the last non-construction entity,
  `sketch_ops._entity_shape`), `numbers`; then
  `sketch_ops.round_corners` (all or none). The result keeps the plane
  and the new entities (no dims / cons: node sketches have none).
- Fillet / Chamfer (`body` → `result`, the same body name): a feature
  `{"type", "size", "rule", "name", "node"[, "hidden"]}`, no `edges`.
  `rule`: `{"body", "edges"}` plus `"of"` (the Extrude node, found by
  `source_extrude` up the body wires through other Fillet / Chamfer
  nodes; required for side / start / end / feature) or `"numbers"`.
  Their eye suppresses them (`EYE_DEFAULTS`), as Extrude's.

### Why edges by rule

The 3D tools keep a picked edge as a point on it (`EDGE_MATCH_TOL`),
which is right for a part made by hand but wrong for a graph: change a
width upstream and the point is off the edge, so the fillet is "gone".
A rule is worked out by the worker at every build on the body as it is
then (`worker.rule_edges`), so it follows any size change:

- the Extrude's tool solid is kept on its op (`op["_tool"]`, set by
  `apply_extrude`; the rule's `source` is that op, found by its `node`
  in `_check_edge_rule`);
- an edge "of the feature" has three sample points (20, 50, 80 %) on
  the tool's faces (`_faces_of`: a distance to a solid is 0 inside it)
  within `RULE_TOL` 1e-3 mm;
- side: a line along the extrude normal; start: all samples on the
  sketch plane (height 0); end: on the tool's lowest / highest height
  along the normal (its vertices, `_offsets`) that isn't 0;
- seams (a face closed on the edge: a cylinder's) are never taken;
- shapes (a sketch wired into a Fillet / Chamfer's `shapes`, plugin
  0.54.0): the rule's edges are kept only when their three samples,
  seen square onto that sketch's plane, lie within `RULE_TOL` of one of
  its drawn shapes (lines, rectangles, circles, arcs as their whole
  circle; construction shapes left out, `design_nodes._rule_shapes`;
  checked by `worker._check_rule_shapes`, at most 500, every number
  finite). One extrude can then carry two chamfers: the node Mounting
  Bracket's plate (outline and holes merged) takes 1.5 mm on the
  outline's top edges and 0.8 mm on the holes' rims, both `end`. Not
  used with `numbers`;
- numbers index `numbered_edges(solid)`, the same list `edges()` sends
  for the view, of the body unified as the fillet sees it, so the view's
  numbers are the rule's. The worker sends each node fillet's input
  numbering as `mesh.node_edges` {node: [mid, ...]}
  (`plugin._node_edges` checks it), shown while that node is selected
  (`node_view.node_numbers` → `CadView.set_node_numbers`).

Checked with the real kernel (`FilletNodesTest.test_real_kernel_rules`):
R2 side on a 40 × 20 × 10 block is 8000 − 4·(4 − π)·10 mm³; a pocket's
side / end fillets add material, its start (rim) removes it. Three R2
fillets meeting in a 4 mm deep pocket corner (`feature`) are beyond
OCCT; R1 works.

Checked with the real kernel: Plane XY → Sketch → Rectangle (width from
a Number, 40 × 20) → Circle (10 mm) → Extrude (10 mm) builds 40 × 20 ×
10 − π·5²·10 mm³.

## Design nodes: the Nodes view (step 4)

Done in the CAD Kernel plugin 0.27.0 (`node_view.py`), described in
`docs/dev/cad-kernel-plugin.md` › Nodes view: the graph is saved as the
first entry of `model3d` and owns the part (the 3D tools are off for
it), every edit compiles and saves the part in one step.
