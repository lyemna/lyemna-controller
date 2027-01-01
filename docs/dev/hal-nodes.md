# HAL node page (experimental, branch `experimental`)

The HAL section shows the machine's HAL files as a node graph (as
ComfyUI or a 3D program's node editor) and edits them. Files:

| File | Qt | What |
|---|---|---|
| `cnc_ui/node_graph.py` | no | The generic graph (nodes, pins, signals), cards, flow layout, groups, containers (`docs/dev/node-graph.md`); `hal_graph` imports these names back |
| `cnc_ui/hal_graph.py` | no | Parser, HAL graph (`HalGraph(Graph)`), checks, edits on the text, saving, layout file, HAL families |
| `cnc_ui/hal_catalog.py` | no | Components the page can add (pins, types, directions, category), LinuxCNC's own pins by pattern |
| `cnc_ui/linuxcnc_bridge.py` | | `request_hal_snapshot()` → `halSnapshotRead`, `parse_hal_snapshot()` |
| `cnc_ui/widgets/node_canvas.py` | yes | The generic node view (`NodeCanvas`): cards, wires, menus, groups, containers… |
| `cnc_ui/widgets/hal_node_canvas.py` | yes | `HalNodeCanvas(NodeCanvas)`: HAL's types, catalog menus, value checks, drops (the hooks in `docs/dev/node-graph.md`) |
| `cnc_ui/widgets/hal_nodes_page.py` | yes | The page: open / save, live, library, selection, problems |
| `tests/test_hal_graph.py` | | Model, edits, saving, snapshot parser, the page offscreen |

## Turning the section on (`cnc_ui/hal_access.py`)

The section exists only when two locks are open
(`hal_access.section_enabled`):

- **ini**: `[DISPLAY] HAL_EDITOR`, read through
  `bridge.read_ini_value`. Only YES / TRUE / ON / 1 (any case) allow it;
  a missing line, NO, a typo or a non-string is no, so a production
  machine stays closed by default. `lyemna_sim.ini` has YES,
  `lyemna_machine.ini` has NO (with a comment why).
- **Settings › Interface › HAL editor (advanced)**:
  `interface_config.load_hal_editor` / `save_hal_editor`, QSettings key
  `interface/hal_editor`, saved as `"on"` / `"off"` (not a bool: the INI
  backend reads bools back as strings, and only an exact `"on"` opens).
  Off by default; Reset to Defaults turns it off. The main window calls
  `interface_page.set_hal_editor_allowed(ini_allows)`: when the ini says
  no, the Off / On buttons are disabled, the hint says why, and nothing
  is saved or signalled.

Why not a plugin: the section is wired into the sidebar, the left
column's view stack, the bridge's live reads and the theme, none of
which the plugin API offers; and a plugin permission to write the running
HAL would let any third-party plugin ask for it. Why not only a Settings
switch: an operator can flip it; the ini is the machine builder's.

When it is off, `main_window._build_ui` creates no `HalNodeCanvas`
(`self.hal_canvas = None`), `SideBarWidget(hal=False)` drops the button,
and `StackSideWidget(hal=False)` drops "HAL" from `section_names`
(`hal_page = None`). Both HAL widget modules are imported inside those
branches, so a production machine never loads them. `halEditorChanged`
→ `apply_hal_editor` → `_request_rebuild(reload_modules=False)`, as for
a new layout (waits for the program to stop). After a rebuild a section
that no longer exists falls back to Machine. The portrait row test
(`test_interface_config`) builds the sidebar with `hal=True`, the most
buttons it can have. Tests: `tests/test_hal_access.py`.

## The text is the model

`HalDocument` keeps each file's lines. `build_graph()` reads them every
time (milliseconds for the machine's 650 lines): there is no second
model to keep in step, and comments and file order survive. An edit
changes lines and drops the cached graph:

- `connect(a, b)`: whichever pin writes (out / io) is the source. The
  reader joins the source's signal (`net SIG reader`), or a new signal
  named after the source (`net and2-0-out a => b`, arrows only when both
  directions are certain). A reader already on another signal, or with
  a `setp`, is taken off it first (HAL refuses `setp` on a linked pin).
  Refused, with the reason: two outputs, two free inputs, the same node,
  two known and different types. Connecting into an Output node puts the
  writer on that node's signal.
- `disconnect(pin)`: the pin's word leaves its `net` lines; arrows left
  dangling are dropped; a `net` with no pins left is commented out
  (`# net ...`), never deleted, so the file still shows what was there.
- `set_value` / `clear_value`: a `setp` (`sets` for an Input node),
  value checked by `check_value()` per type (bit 0/1/TRUE/FALSE, s32 /
  u32 ranges, finite floats).
- `add_component(comp)`: an existing `loadrt comp count=N` becomes
  `count=N+1` (instance `comp.N`), `names=a,b` gets one more name, no
  loadrt → `loadrt comp count=1`; then `addf <inst>[.<funct>]
  servo-thread`. The addf goes at the end of the thread (one servo period
  after motion; fine for logic, document it before using it in a loop).
- `remove_node`: catalog components only (LinuxCNC's own nodes and
  drivers can't be removed), and with `count=` only the last instance
  (the others are numbered after it). Its pins leave their nets, its
  setp and addf lines are commented out, its loadrt shrinks.
- `add_signal_node("input" | "output", type)`: `newsig` (+ `sets 0`).
  Input = a signal with a `sets`; Output = a signal listed in the
  layout's `outputs` (the text can't tell them from any other signal).

New lines go under `# --- added on the HAL node page ---` at the end of
the *latest* file any of the nodes involved first appears in, so every
pin exists when HAL reads the line (a postgui pin such as `lyemna-ui.*`
only exists in a POSTGUI file).

Undo keeps up to 100 copies of the lines; Revert goes back to the text
as last opened or saved.

## Nodes and pins from names

A pin's node is the longest loaded instance it starts with (`loadrt
count=` → `comp.N`, `names=` → each name), else a guess
(`node_of`): `lcec.0.<slave>`, `halui.<group>` (`halui.spindle.0`),
`<comp>.<n>`, `axis.<letter>`, else the first word. Catalog nodes list
every catalog pin (in the catalog's order), connected or not; other
nodes only the pins the files use (a live HAL has hundreds more).

## Directions and types

**halcmd ignores `net` arrows** (`EL7_machine.hal` even has
`net x-pos-fb <= joint.0.motor-pos-fb`, backwards), so they are only
hints. In order: the live HAL (`halcmd -s show pin`), the catalog
(`hal_catalog.COMPONENTS` and `system_pin()` patterns for motion,
joints, axes, spindles, iocontrol, halui, lcec din/dout/ain/aout), then
`_infer()`: on a signal with a certain writer every open pin reads; with
none, an open pin an arrow calls a writer, else the first open pin,
writes. Types spread along the signal (and from `newsig`). `Pin.sure`
says whether it was certain; the canvas writes guessed pins in the muted
colour.

## Checks (`_check`)

Errors: a pin on two signals (the second net is ignored, as halcmd
fails there), two writers, two types, `setp` on a linked pin. Warnings:
a signal nothing writes (no writer, no `sets`), a loaded catalog
component with no `addf`.

Load order (`build_graph`), from `[HAL] TWOPASS` (`twopass_on`: any
non-empty value, as LinuxCNC's `twopass.tcl`; VERBOSE / NODELETE are
its options, not an off switch):

- **Without TWOPASS** LinuxCNC runs the files line by line. Errors: a
  second `loadrt` of a component ("loaded twice", both places named),
  and a `net` / `linkps` / `setp` / `addf` above the `loadrt` that makes
  its instance (once per instance, `file:line` of both).
- **With TWOPASS** every file's `loadrt` lines are loaded first, merged
  per component, as `twopass.tcl` does: `count=` / `num_chan=` summed,
  so a later line's instances are numbered after the earlier ones' (file
  A `count=1` → `and2.0`, file B `count=1` → `and2.1`); `names=` joined;
  a bare repeated `loadrt comp` loads it once; `count=` mixed with
  `names=` is an error (LinuxCNC stops there). The order check is off.
  TWOPASS covers the HALFILEs only: a POSTGUI_HALFILE still runs line
  by line after the screen starts, so its `loadrt` of a component the
  HALFILEs load is "loaded twice", and its order is checked.
- `HalGraph.loadrt_lines` {comp: [Statement]}, `load_of` {instance:
  its Statement}, `twopass`. `loadrt[comp]` is the line an edit changes:
  the first, or with TWOPASS the **last**, so `add_component` grows the
  last `count=` line and its new instance (`comp.<total>`) renumbers no
  other file's. `remove_node` edits the instance's own line (`load_of`);
  with `count=` only the comp's last-numbered instance can go.

A HAL file linked as a container builds on this: see "Link HAL file as
container" under Containers.

Found on the real config when this was written: `pendant.hal` nets
`halui.program.is-running` to `pendant-running`, and
`lyemna_atc_postgui.hal` netted it again to `program-running`, which
halcmd refuses (fixed: both use `pendant-running` now).

## Files read

The running HAL's pins on signals are added to the graph (dashed,
`live_only`) only when the document has a file it couldn't read (Tcl,
`LIB:`): that is what they stand for. A file opened on its own got the
whole running machine around its nodes; now only its own signals take
live values (`build_graph`, `fill_in`).

`machine_files(ini)`: `[HAL] HALFILE` then `POSTGUI_HALFILE`, in order,
relative to the ini. `LIB:` files and `.tcl` files are listed, not read
(the sim's `basic_sim.tcl`): their signals come from the live HAL when
LinuxCNC runs, drawn dashed (`Signal.live_only`) and read-only. `[X]Y`
ini references are replaced for reading (`loadrt [KINS]KINEMATICS`) and
kept as written when a line is rewritten. Files over 1 MB, or more than
32, are not read.

## Saving

`HalDocument.save(i, path=None)`: the name must match
`[A-Za-z0-9_][A-Za-z0-9_.-]*\.hal`; the old file is copied to
`<name>.bak` first; both through `write_atomic` (temporary file in the
same folder, then `os.replace`; mode kept, 0644 for a new file). The
page asks before Save (naming the files) and before replacing a file
with Save as. Nothing is sent to the running HAL: a live `halcmd net`
on a moving machine is out of scope until the page can show what would
change and the machine is idle and off.

## Layout file

`hal_nodes.json` next to the ini (gitignored): `{"version": 1,
"layouts": {"machine" | "<file>.hal": {positions, outputs, notes,
groups}}}`, each cleaned by `clean_layout()` (finite numbers, at most
2000 positions / 200 notes and groups / 500 outputs, text cut at 2000
characters). Saved on every move (layoutChanged) and add. Also
`instances` {node: 1..6}, `auto_instances`, `hidden_pins` {node:
[short]} (see below).

## New HAL files (`HalDocument.new_file`)

`new_file(path, ini, outputs, extra, context, complete)`: an in-memory
file (`_saved = [[]]`, so it is unsaved until Save) with a header saying
how to use it. Refused if the file exists or the name isn't valid. The
page's New HAL file… asks the name (next to the ini) and the kind
(`ask_choice`, Complete first).

- Which machine: `machine_inis(folder)` (the inis next to the running
  one with a HALFILE). New HAL file… asks when there are several and
  keeps the answer as the file's layout `machine_ini` (an ini name, no
  path). `_machine_ini()` for a file: that, else `ini_for_file` (the
  ini whose [HAL] loads it), else the running ini. So on the Windows
  simulation a file for the EL7 machine still gets its lcec / cia402
  pins and load lines.
- `machine_context(ini_path)` reads the machine config once (as Open
  machine HAL): `pins` (every typed pin the files use + the EtherCAT
  `declared` ones), `netted` {pin: (signal, file)}, `loads` {module:
  file}, `label` (the main HAL file, EL7_machine.hal here), `setup`
  [(kind, module, text lines)] and `instances`. `build_graph(context=)`
  adds `pins` to `declared` (types, the tree's All list) and, for an
  add-on, flags a net on a pin the machine already nets (an error that
  names its signal). Open HAL file… passes it too.
- Standard signal names (since the ESP32 board's signals): an add-on's
  graph (`build_graph(join_context=True)`, every document that isn't
  complete) puts the machine's netted pins of its present nodes on
  their signals (`g.machine_pins`; not netted in the file, no "nothing
  writes" warning, not live-only). `connect` to such a pin goes through
  `_join_machine`: the other pin joins with `net <sig> <pin>`; an Input
  node whose signal has only itself is replaced by `sets <sig> <value>`
  (the machine's signal becomes the Input); refused when the machine's
  files (`_machine_writers`, from the context's pins' directions) or
  this file already write it, when both pins are machine pins on two
  signals, and `disconnect` / `join_signal` on a machine pin. A new
  signal is named after the machine's signal of either pin
  (`_standard_name`) before the writer's name, in `connect` and
  `signal_for`; a complete file's Input node wired to such a pin is
  renamed to it. A Lamp on a machine pin needs no line
  (`signal_for` returns its signal).
- Add-on: `add_component` refuses a module the machine already loads
  (LinuxCNC can't load it twice).
- Complete (`doc.complete`, also detected on open by `SETUP_START` in a
  single file): `_sync_setup()` runs after every edit (`_edited`): it
  builds the graph without the loaded part, maps each used pin (on a
  signal or with a value) to its module (`pin_module`: motion / joint /
  axis / spindle → motmod, `lcec.*` → lcec, else the loadrt instance),
  adds motmod when the file has thread functions, and rewrites the part
  between `SETUP_START` / `SETUP_END` with `setup_lines(needed,
  context)`: the machine's own lines (raw text, ini references kept)
  for those modules and their needs (motmod → the `[KINS]` loadrt, lcec
  → its `loadusr -W lcec_conf`), loads first then addf, each in machine
  order (thread order kept). Modules the file loads itself below the
  part are left out; adding one that is loaded in the part is refused.
  No netted check (it replaces the main file); a warning while nothing
  drives `iocontrol.0.emc-enable-in`. Added components' addf go after
  the part (one period after lcec.write-all).
- `examples/hal/work_lamp/work_lamp.hal` and `examples/hal/estop_chain/estop_chain.hal` (the
  machine's E-stop chain alone, two and2, signals renamed) are written
  by these calls; tests check they are byte for byte what the page
  writes.

## Pin order

The layout's `pin_order` is `{node: [pin short name, ...]}` (validated
by `clean_layout`: valid names, no repeats, at most
`MAX_PINS_PER_NODE` = 400 per node). `_sides(node)` sorts each side by
it; pins it doesn't name keep their usual order after the named ones,
so a pin added later just goes to the bottom, and a name that no longer
exists is ignored.

- Wire dropped on empty graph: `mouseReleaseEvent` on a moved pin press
  with no pin, rerouter or node under the finger calls
  `_wire_drop_menu(pin, from, pos)`. The menu: Output (from an output or
  io pin) or Input (from an input) of the pin's type (every
  `NODE_TYPES` when the type isn't known), then `hal_catalog.CATEGORIES`
  submenus with only the components where `hal_catalog.landing_pin(comp,
  type, want)` finds a pin (first pin of the needed direction and type).
  `_pending_wire` keeps the dashed wire drawn until `aboutToHide`. A pick
  emits `addWiredRequested(pin, kind, comp/type, x, y)` (node right of
  the drop from an output, 200 left of it from an input). The page's
  `_add_wired` adds the node, `connect`s it, then
  `HalDocument.merge_undo()` so one Undo removes both (only when the
  connect made an undo entry).
- Drag: a press on a node remembers the pin row under it
  (`_pin_label_at`); if the first move past `_MOVE_PX` is more vertical
  than horizontal the press becomes `pinmove` and each move calls
  `move_pin(pin, row under the finger)`; otherwise the node moves.
  Release emits `layoutChanged` (saved).
- Pin menu (also on the pin's name): Move Up / Down / to Top / to Bottom
  (`_step_pin`). Node menu: Order pins by wires (`order_pins_by_wires`:
  the wired pins on each side sorted by the mean y of the pins at the
  other ends of their signals, the unwired pins keeping their rows) and
  Reset pin order (drops the node's entry).
- Automatic: `auto_arrange` and `arrange_in_groups` call
  `order_all_pins()` after placing the nodes (up to 3 passes over all
  nodes, stopping when no order changes, since each order moves the
  ends its neighbours sort by). `_pins_by_wires` gives an end on the
  same node a y far above the card, so a node's self-loop pins sort to
  the top and the loop wire takes the short lane over it.

## Split nodes (cards)

A node drawn as two cards, inputs and outputs. Card ids: the node name,
or the name + `SPLIT_IN` " (in)" / `SPLIT_OUT` " (out)" (a space is
never in a HAL name, so no clash). `hal_graph.cards(graph, split)`,
`card_node(card)`, `pin_card(pin, split)`. The layout keeps `split`
(node names) and `auto_split` (the toggle); positions are by card.

- Layout: `auto_layout(..., split=)` lays out cards; `_card_weights`
  adds a weak (`_SPLIT_WEIGHT` 0.5) in → out edge per split node so its
  inputs card goes left of its outputs card unless a loop needs
  otherwise (the feedback arc set cuts the weakest edges first).
  `group_layout(..., split=)` too.
- `auto_split(graph, sizes)`: repeatedly picks the not-yet-tried node
  (with both wired inputs and outputs) that the most backward wires
  (`backward_wires`) touch, splits it, and keeps it only if the count
  drops. Machine config: 28 → 0 backward wires with 7 nodes split
  (cia402.0-3, estop-and, motion, pendant), 0.02 s; sim: the pendant.
  `sizes` must hold every possible card (`_all_card_sizes`).
- Canvas: `_geometry`, positions and `_multi` are by card; `select`
  takes a card or a node and always reports the node; `selected_nodes`
  gives nodes. `split_node` puts the inputs card where the node was and
  the outputs card 60 px right of it; `join_node` puts the node where
  its inputs card was. The Split toggle (`set_auto_split`) arranges when
  turned on and joins everything when turned off; Arrange / Groups with
  it on recompute `split`.
- Self-wired nodes (`node_graph.self_wired`: a wire whose two pins are
  on one node, such as `esp1.in-00 => esp1.out-00`) are always in
  `_split()` unless in the layout's `whole` list (a Join by hand adds
  them; a Split by hand removes them; `clean_layout` keeps valid names).
  `set_graph` places a node that had a place but no card positions with
  its **outputs** card there and its inputs card 120 px right of it (the
  other way round from `split_node`), so its own wires run left to
  right; the Split toggle off leaves them split.
- A signal in `sets` is an Input node only when no pin writes it (sure
  `out` / `io`): `esp32_io.hal` sets every output signal to 0, and a
  file that adds a writer (`net esp1-out-01 esp-toggle.out`) makes it a
  plain signal, else it read as "2 writers". HAL itself takes it: sets
  only gave the value until the writer came.
- Live values and setp are kept apart: `Pin.value` is the file's setp,
  `Pin.live` the running HAL's value (`build_graph` from a full
  snapshot). Before, a live read wrote `value`, so every live pin
  counted as set: the Pins list showed all of them "(wired)" and Hide
  unused did nothing, Hide pin was off, cards read "out-01 = FALSE". An
  unwired pin's live value is drawn in a value box as a wired one's
  (`_draw_pin_values`, cards widened for it); the selection panel shows
  "Value (set in the file)" and "Live".
- HAL tree (`HalBrowser._fill_tree`): when it is made again (its names
  changed: live reads, Used | All) the open folders (`_open_keys`, by
  (section, name)), the current item and the scroll position are kept;
  each read closed them before.
- `go_to(kind, name)` (HAL tree Go to node, Problems, Add to graph,
  wire / rerouter menu Go To Source / Target Node): centres the card
  (a pin's own card on a split node) and selects it; a pin or signal is
  selected with its node's card kept in the multi-selection, so the node
  shows the selection border too.
- Colours: a split card's title bar gets `HAL_SPLIT_HEADER_COLOR` at
  `HAL_SPLIT_HEADER_OPACITY` over `BUTTON_HOVER`. Every selection mark
  uses `HAL_SELECTED_COLOR` (= `MACHINE_BOUNDS_COLOR`; the accent was
  too close to the cards); a selected card adds a halo at
  `HAL_SELECTED_GLOW_OPACITY`.

## Instances (layout only)

`INSTANCE_SEP` (" #"): card `node #k` (k ≥ 2) is the node's k-th card,
always whole (all its pins). `card_node` strips it, `instance_number`
reads it; `cards(..., instances={node: count})` lists them after the
node's own card(s). Layout `instances` {node: count} (1..MAX_INSTANCES
= 6), positions keyed by card. The canvas draws each wire between the
nearest copies (`_copies`: the pin's own card + instance cards; the
pair with the least distance, 600 px more when it would run backwards;
with rerouters the copy nearest the first / last rerouter). The pin
order and the auto layout use the node's own cards only; Arrange leaves
instances where they are.

`plan_instances(graph, family_of)`: for each wire between two families,
the end that links more families (a hub) gets an instance in the other
end's family (a tie: the writer); at most 6 per node, the families with
the most wires first. `group_layout(..., instances=True)` lays each
family out with those guest cards (owner: a member's pin → its card, a
guest's pin → its instance card), so cross-group wires become short
ones. Canvas: Instances toggle (layout `auto_instances`) → Groups
replaces every instance with the plan (`instance_counts(positions)`);
off removes them. Instance cards: title tinted `HAL_INSTANCE_HEADER_COLOR`
(#ff9f43 orange at 0.36, apart from the split cards' violet). Remove
instance (node menu, and the pin menu on an instance card, since most
of the card is pin rows): `remove_instance` renumbers the later cards;
the wires need no edit, `_routes` takes the nearest copy left, and the
node is selected after so they show, tag "instance k". Selection: selecting a node draws
all its cards selected; a tap's multi-selection is the card tapped
(so a drag moves that card only).

## Pin shapes, icons, details box, map

- Pins are circles for every type (`type_marker_path`,
  `draw_type_marker`, used by the cards, `type_icon` and the HAL tree's
  leaf icons); the type shows by its colour. (A shape per type was
  tried and dropped: busier cards, and the colours already tell types
  apart.)
- Pin selection: a tap on a pin's dot or its name (`_pin_label_at`,
  kept in the press as `label`; a drag on the name still reorders it)
  selects `("pin", name)`. Drawn: a row band in `HAL_SELECTED_COLOR` at
  `HAL_SELECTED_PIN_OPACITY`, the dot outline and the name in that
  colour.
- Value in place: a double tap on a pin that `value_settable` (as the
  menu's Set value…: an input, or an Input / Output node's pin) opens
  `edit_value`, a QLineEdit child of the canvas over the pin's row.
  Enter runs `hal_graph.check_value` (wrong: red border, reason in the
  placeholder and tooltip, stays open) then emits `valueEdited(pin,
  value)` → the page's `_value_edited` → `doc.set_value` (undoable).
  Escape, focus out or the wheel closes it.
- `node_icon_key(node)`: an app SVG by name (estop, spindle, probe, tls,
  atc for iocontrol / drawbar / clamp), else a drawn glyph for its
  family (`node_family`: ethercat, drives, motion, halui, pendant, ui,
  timing, math, logic, input, output), tinted the node's type colour,
  cached by (key, colour). Title: status dot, icon (16), title, tag,
  ≡ (22 px, `_menu_button`) that emits actionRequested("choose_pins").
- `info_lines()` / `_draw_info`: the selection's details at the bottom
  left (300 px wide, PANEL_BG at 0.92); the page gives the file labels
  (`set_file_labels`).
- Map (`_map_transform`, `_draw_map`, `_map_jump`): 220 × 140 px bottom
  right, bounds + 40 fitted, groups at 18 %, cards in their type colour
  at 55 % (selected HAL_SELECTED_COLOR), the view framed in TEXT_COLOR;
  a press on it is "map": centres the view there while dragging.
  Hidden when Map is off or the canvas narrower than 440 px.

## Hidden pins and the Pins… list

Layout `hidden_pins` {node: [short]}: `_sides` leaves those pins out
while unwired and without a value. `node_pin_choices(graph, node,
live)` (from `browse_items`' Pins: the node's graph pins, the EtherCAT
`declared` ones, the running HAL's) feeds `PinChooserDialog`
(`widgets/hal_pin_dialog.py`): ticked = shown. The page shows ticked
pins not on the graph (`show_pins`), hides unticked unused ones
(`hide_pins` for tree-added ones, `hidden_pins` for the rest). Adding a
pin from the tree or a drop un-hides it (`_unhide`).

One pin: the pin menu's Hide pin (unused pins, not on Input / Output
nodes) emits `hide_pin` → the page's `_hide_pin` adds its short name to
`hidden_pins` (and `hide_pins` if it was tree-added). Show hidden pins
(pin and node menus, a submenu of `canvas.hidden_pins(node)`: the
hidden names that are really off the card) emits `unhide_pin` (full
name) or `unhide_pins` (node) → `_unhide_pins` drops them from
`hidden_pins` and `show_pins` the ones not on the graph.

## Edits added with instances

- `rename_signal(old, new)`: refused for a live-only signal, a name
  already a signal or a pin, a bad name, a machine signal in an add-on
  file; replaces the name as a word in the code part (before `#`) of
  every net / sets / newsig / linksp (1st word) and linkps (2nd)
  statement, so comments and spacing stay; Output nodes follow. The page
  moves the signal's rerouters to the new name (and back if refused).
  Canvas: a double-tap on a wire or its label (`_label_rects`, kept
  while drawing) emits actionRequested("rename_signal").
- `remove_from_graph(node)`: for a node LinuxCNC or a driver makes: drops
  its pins from every net / link / setp (as Disconnect, one undo step),
  hides its tree-added pins. Refused when one of its signals is
  live-only. The page asks (destructive when it has wires).
- Drag from the HAL tree: `_PinTree` (QTreeWidget, DragOnly, Copy) puts
  the item's pins (`_pins_for`, as Add to graph) as JSON under
  `PINS_MIME`; the canvas accepts only that type, `decode_dropped_pins`
  keeps at most MAX_EXTRA_PINS valid names (64 KB max), and emits
  pinsDropped(names, x, y); the page places new nodes there.

## Backward wires

`_wire_points(start, end, start_side, end_side, rects)`: an output (+1)
to an input (−1) less than two stubs to its right would cross behind
the cards, so `_routes` passes both nodes' rectangles (`_pin_rect`) and
`_loop_points` routes it: right of the writer, along a lane `_STUB` +
6·k below both nodes (or above, when that is shorter for the two pins),
left of the reader, into the pin. k (0..5) comes from the two pins'
rows, so loops between the same nodes run side by side. Wires through
rerouters are steered by hand and keep the plain route.

## Auto layout

`auto_layout(graph, sizes)` builds `{(writer, reader): wires}`
(`_flow_weights`) and calls `layered_layout(nodes, weight, sizes)`:

1. Order (`_flow_order`): Eades-Lin-Smyth greedy feedback arc set,
   weighted by wires. Nodes only read from go left, nodes only written
   to go right, else the node whose output wires outweigh its input
   wires most. Wires pointing backwards in that order close loops
   (motion → joint → drive → motion, pendant ↔ halui) and are left out
   of the columns. Two nodes writing to each other always leave one
   direction backwards: on the machine config 26 of the 28 backward
   wires are such pairs.
2. Columns: the longest path from the left, then each node with readers
   moved to one column left of its nearest reader (a node feeding only a
   far node sits next to it, not in column 0). Nodes with no wires: a
   last column.
3. Order in a column: 6 barycentre sweeps (left to right, then back),
   each node by the wire-weighted mean place of its neighbours on the
   swept side.
4. Place: a column that fits in 1400 px puts each node level with the
   placed nodes it connects to (weighted mean centre) when there is
   room below the one above; a taller column stacks and wraps.

## Examples dialog (Developer mode)

Settings › Interface › Developer mode (`interface_config.load_developer_mode`,
QSettings `interface/developer_mode`, "on" / "off") shows the page's
**Examples…** button; `developerModeChanged` → `main_window._on_developer_mode`
→ `HalNodesPage.set_developer_mode`, no rebuild.

- `cnc_ui/hal_examples.py` (no Qt): `list_examples()` scans
  `examples/hal/<name>/<name>.hal` next to the code (names
  `[a-z0-9_]`, no links), title and summary from the README's first
  heading and paragraph. `is_example_file(path)` is the only gate of
  `bridge.load_hal_file`: a resolved path to an example's own `.hal`,
  so no other file (USB, download) reaches the running HAL this way.
  `load_problem()`: LinuxCNC not running, interpreter busy, a complete
  file (`SETUP_START`), already in the ini (`loaded_at_start`), needs
  `esp32_io.hal` / `pendant.hal` the ini lacks, or a `loadrt` module the
  running HAL already has (`bridge.hal_component_exists` →
  `hal.component_exists`): HAL loads a module once, and halcmd would
  stop half way.
- `bridge.load_hal_file(path)`: `halcmd -i <ini> -f <file>` (no shell,
  cwd the ini's folder, 20 s timeout), `halFileLoaded(text, ok)`.
- `widgets/hal_examples_dialog.py`: list, title, summary, Wiring | Nodes
  picture (the SVG on white), status (red = why Load is off), Close /
  Open / Load into running HAL. The page confirms the load, then opens
  the example as a tab. Nothing undoes a load: LinuxCNC's restart does.

## Add-on files that re-route a machine pin

An add-on may take a pin off the machine's signal with `unlinkp` and net
it again behind a gate (the stack light puts an or2 in front of
`halui.program.run`, beside the pendant). `build_graph` keeps the set of
unlinked pins: they don't join the machine's signal in the file's view
and get no "already in signal" error. "Nothing writes signal X" is also
dropped when X is a machine signal written by a machine pin
(`context["netted"]` with an out / io pin): the board or the pendant
writes it.

## Example folders and their diagrams

Each example is a folder, `examples/hal/<name>/<name>.hal`, with a
`README.md` (what it does, wiring, how to load and try it), `graph.svg`
and, with real parts, `wiring.svg`; the index is
`examples/hal/README.md`. One folder per example so the wiring drawing
and the notes stay next to the file they explain.

`tools/make_hal_example_diagrams.py` (no Qt) makes the SVGs:

- `graph.svg`: the file read by `HalDocument` and laid out by
  `layered_layout` (gap 150 × 36), so it follows the file. A file that
  joins `esp1-*` signals is read after the sim ini's HAL files (minus
  any example the ini loads today, so the drawing doesn't follow that
  switch), and `pick()` keeps the example's own nodes with their wired
  or set pins, plus from other files only the writers of the signals
  it joins and the readers of the signals it writes (the board's LED
  pins). A board or machine node that is both is drawn as two cards,
  "(writes)" left and "(reads)" right, so no wire runs backwards. A
  signal with no other pin drawn gets a stub with its name.
- `wiring.svg`: rows of parts (`box`, `res`, `led`, `button`, `nc`,
  `lamp`) from the `WIRING` table, one wire run per row.
- Fixed document colours (white background, header colour per role):
  these are docs, not widgets, so `theme.py` doesn't apply.

`tests/test_hal_examples.py` checks every folder is complete, the index
lists it, the SVGs match what the tool makes now, and the stack light's
joins and writers.

## Groups (layout only)

A group is `{x, y, w, h, title, color}` in the layout (`color`: index in
`theme.HAL_GROUP_COLORS`, `hal_graph.GROUP_COLORS` of them, checked by a
test). Members aren't stored: a group holds the nodes and notes whose
centre is inside it when its title is pressed (`_group_members`), so
moving a node in or out of the frame is all it takes.

- Grid and snap: `_draw_grid` draws lines every `_GRID` (24) scene px
  in `GRID_MINOR_COLOR` and every `_GRID * _GRID_MAJOR` (120) in
  `GRID_MAJOR_COLOR`, faded by `HAL_GRID_MINOR_OPACITY` /
  `HAL_GRID_MAJOR_OPACITY`, each spacing doubled while under 12 screen px. With
  the Snap toggle on (default, not saved), `mouseMoveEvent` passes the
  drag through `_snap_delta(start, d)`: the grabbed item's start corner
  (the node pressed, the group's or note's corner, the rerouter, or a
  resized box's size) is rounded to the grid and everything the drag
  carries moves by that same delta, so a multi-selection keeps its
  shape. New and arranged nodes are not snapped until dragged. The Grid
  toggle (default on, not saved) only skips `_draw_grid`.
- Selection: `_multi` (a set of node names) beside `_selected` (the one
  the page shows). Ctrl / Shift + tap toggles a node; a box (`_band`,
  with the Select toggle or Shift + drag on empty space) selects the
  nodes it touches; a press on a selected node moves all of `_multi`.
  `select(kind, name, keep_multi=False)` resets `_multi` to that node.
- `group_selection()` (Ctrl+G): a frame round the selected nodes,
  `_GROUP_PAD` round them and a `_GROUP_TITLE_H` title strip.
  `fit_group`, `select_group_nodes`, `set_group_color`, Ungroup (the frame
  only).
- `hal_graph.group_layout(graph, sizes)` (Groups button, Arrange in
  groups): `node_family()` sorts nodes into families (`_FAMILIES`, first
  match: Input / Output nodes, `lcec.*`, `cia402.*`, joint / axis /
  motion / spindle / iocontrol, `halui.*`, pendant, lyemna-ui, timing
  components, math / compare / convert / generator, other loaded
  components = Logic, else the name's first word). Each family is laid
  out by `auto_layout(names=...)`; the frames are then laid out by
  `layered_layout` too, each frame one box and the wires between
  families its weights, so a group sits left of the groups it feeds.
  From the menu it replaces the existing groups (asked first). The
  toolbar button is `toggle_groups`: "Groups" (arrange in groups) when
  there are none, "Ungroup" (`ungroup_all`: every frame removed, nodes
  left in place, not asked) when there are; `_sync_groups_button` sets
  its text at each paint.

## Node title

The title bar is a rounded rect plus a square bottom half; the path
needs `Qt.WindingFill` (the default odd-even rule left the overlap
empty, half the bar missing). It is `BUTTON_HOVER` in every theme
(`section_header_bg` is light in the dark themes, and the title is
`TEXT_STRONG`), tinted with the type colour for Input / Output nodes, a
1.6 px line in the node's main type colour under it, the title elided
before the component name. Pins of non-catalog nodes are in natural
order (`natural_key`: din-2 before din-10).

## Wires and rerouters

Wires are polylines, not curves: pin, a level `_STUB` (18 px) to the
pin's side (+1 right for outputs, -1 left), straight to the other end's
stub, the pin; `_poly_path` rounds each bend with a quad of radius
`_BEND` (10). Backward wires (reader left of its writer) no longer loop.

Rerouters are layout only: `layout["reroutes"] = {signal: [[x, y], ...]}`
(at most `MAX_REROUTES` = 20 a signal, 1000 signals, cleaned by
`clean_layout`; dropped by `set_graph` when the signal is gone). They
belong to the signal, not to a wire, as a HAL signal is one writer and
many readers: `_routes()` draws the trunk source → stub → each point
(`reader` None), then the last point → each reader. `add_reroute(sig,
at, on_trunk)`: on the trunk, inserted where it adds the least length; on
a branch, appended (the new junction). `_wire_at` returns `(signal,
reader or None)` from 41 samples of each piece.

Wire menu: Create Rerouter, Remove Connection (`remove_wire` →
`disconnect(reader)`), Remove signal, Go To Source / Target Node. A wire
dropped on a rerouter emits `joinRequested(pin, signal)` →
`HalDocument.join_signal` (refused: a second writer, mismatched types,
a live-only signal, an Input / Output node's pin; a setp or another
signal on the pin is dropped first; the `net` goes in the latest file
any of the nodes appear in).

## Output values without LinuxCNC

Output node cards show `type = value`; the tag adds `· live` / `· sim`.
A signal the files declare (`newsig`) that pins write and none reads is
an Output node even without the layout's `outputs`, so a file opened on
its own shows it (the machine HAL files declare no signal). A separate
Result node was tried and dropped: the Output node does the same.

Values: the page's `_signal_values()` gives the canvas (`set_values`)
the running HAL's signal values when `doc.live`, else
`hal_graph.simulate(graph)`: signals no component writes take their
`sets` value (else 0); catalog components without state (`_SIM`, their
LinuxCNC formulas; inputs not wired take setp, else `_SIM_DEFAULTS`,
else 0) are evaluated until nothing changes, at most 64 passes (a loop
can't hang). Stateful components and system / driver pins give `None`,
shown "?". `format_value`: bits 1 / 0, floats 6 digits.
`examples/hal/result_demo/result_demo.hal` (Input → not → mux2 → scale → Output,
10.5) is written by the page's calls; `OutputValuesTest` checks it byte
for byte.

## Run without LinuxCNC (`HalSimulator`)

`hal_graph.HalSimulator(graph, period)` (no Qt; period 1 ms to 1 s):
`step()` runs one period and returns {signal: text}. Signals keep their
values between periods (a written signal starts the period with last
period's value); first the catalog components with state run once
(`_SIM_STATEFUL`: toggle with its debounce, flipflop, edge, oneshot,
timedelay, lowpass, ddt, siggen; f(inputs, state, dt), state per node),
then `_SIM` components settle (64 passes at most). `set_input(pin, text)`
(checked by type): an Input node's pin sets its signal, a free component
input its value, for the run only (never the files); an output or a
driven pin is refused. `set_graph` after an edit keeps the state of what
is still there. Defaults not 0 in `_SIM_DEFAULTS` (toggle debounce 2,
edge in-edge, oneshot rising / retriggerable, siggen 1 Hz / 1).
`_sim_siggen` follows LinuxCNC's siggen as measured in halrun: a ramp
-1..1 per period is the sawtooth, the triangle is 2|ramp| - 1 (starts
at its top), square / clock are high in the period's second half. (Before,
after 1.0.1, it had clock, square and triangle the other way round.)

Page: ▶ Run (`_toggle_run`, refused while `doc.live`) makes one and steps
it every `_RUN_MS` (50) on a QTimer: the first step through
`canvas.set_values(values, "run")` ("run" feeds `_live` as "live" does),
then `set_live_values` (moving wires, values by the pins, Monitor
traces); `set_value_room(True)` while running. Press / Set 1 / Set 0 in
the selection box for a bit Input node (with LinuxCNC running, the file
loaded and Live values on, `_live_signal` finds its signal in the
snapshot and the same three buttons send `sets <sig> 1|0` through
`HalBrowser._run`, which asks once (`_armed`) before changing the
running HAL; `_press_live` lets go after `_PRESS_S` only when allowed)
(`press_input`: 1 for `_PRESS_S`
then 0, counted in steps); `_value_edited` goes to the run while it
runs. Input / Output cards with a value in `canvas._live` (Live or Run)
draw only their type (`_io_label`) and a live value box like component
pins (`_draw_pin_values`, value room for them too), not the file's
`sets` value, which a run leaves unchanged. Switching or opening a tab stops it (`_leave_current`); Stop puts
`simulate()`'s values back. `examples/hal/toggle_demo/toggle_demo.hal` (button →
toggle → lamp; siggen 1 Hz clock → toggle → blink) is written by the
page's calls (`SimulatorTest`).

## UI buttons and halui hints (`hal_hints.py`, `widgets/hal_hint_filter.py`)

`hal_hints` (no Qt): `_HINTS` {key: [(label, text)]} for the controller
buttons (play, pause, stop, estop, power, home_all, home_axis, jog_plus /
minus, jog_stop, goto_zero, goto_xyz, g30, zero, spindle_fwd / rev /
stop, flood, mist, feed / spindle override); `hint(key, axis)` fills
{axis} / {AXIS} (a letter, else ValueError; lines that need one are left
out without); `with_hint(tooltip, key, axis)`. `UI_PINS` {halui pin:
(action key, label)}: the buttons a graph can press.

`hal_hint_filter.tag(widget, key, axis)` sets the dynamic property
`lyemnaHalHint`; `HalHintFilter` (installed on the QApplication by
main_window, machine side, so it outlives UI rebuilds) answers
QEvent.ToolTip on a tagged widget (or a child label of one) with
`with_hint(widget.toolTip(), …)` while `interface_config.load_hal_commands()`
(read at each tooltip: the HAL page's switch applies at once). Tagged:
viewport Play / Pause / Stop, fixedside E-Stop / Reset / Flood / Mist /
spindle buttons / override sliders, machine_panel jog buttons and stops,
Home, axis Home, go to zero, XYZ0, G30, position_dro zero buttons.

Run presses UI buttons: main_window `_hal_ui_actions()` {key: callable}
(Play / Pause / Stop are the viewport's buttons' `click`, so their checks
apply; Home the machine panel's; machine on / off, E-stop, coolant
through the bridge; spindle `fixedside._command_spindle`) given by
`set_ui_actions`. `_press_ui(values)` after each step: a halui pin of
`UI_PINS` whose signal goes "0" → "1" calls its action, only while
`bridge.is_simulated` (no LinuxCNC: on a machine the real halui does it,
and `is_simulated` is False whenever LinuxCNC runs). Run is refused
only by `_loaded_in_running_hal()`: a loaded component of the open graph
has pins in the live snapshot, so its live values are the real ones. A
file not loaded there (an example, a new file) runs even with LinuxCNC
up; `_read_fast` then leaves the canvas to the run (the real HAL's
values would overwrite it). Library category "UI buttons":
items ("halui", pin); `decode_dropped_node` accepts them;
`_add_halui_pin` shows the pin (`show_pins`) at the drop point.
`examples/hal/play_button/play_button.hal` (start → halui.program.run) is written by
the page's calls.

## HAL commands (tooltips)

`hal_graph.hal_command(graph, action, name, value=None)` maps an action
to the halcmd line(s) a running HAL would take: disconnect → `unlinkp`,
set_value → `setp` / `sets`, clear_value (the removed setp line),
remove_signal → unlinkp each pin + `delsig`, rename_signal, monitor →
`gets`, remove_node → unlinkp + `delf`, add_component → `loadrt` +
`addf`, add_signal_node → `newsig`; "" otherwise. The page's HAL commands
toggle (`interface_config` `hal_commands`, "on" / "off") sets the
selection buttons' and library items' tooltips (`_command_tip`) and
`canvas.set_command_hint`: the pin / node / wire menus and the Add menu
show them (`QMenu.setToolTipsVisible`).

## Containers (layout only)

Layout `containers`: [{title, nodes, ports}] (`clean_layout`: at most
`MAX_CONTAINERS`, titles 80 characters, a node in the first container
naming it only, ports valid pin names). The card id is `box:<index>`
(`container_card` / `container_index`), its position in `positions`;
unpacking one renumbers the later cards.

Ports (`container_ports(graph, members, extra, watched)`, no Qt): each
signal with pins inside and outside is a port `s:<signal>` (an output
when an inside pin writes it, else an input; its pin is the inside pin a
dragged wire connects), and so is a members' signal in `watched` (the
canvas passes the Monitors' / Lamps' signals: they are drawn outside
every container and read through the port); `extra` pins of the members
are ports `p:<pin>` by direction (Ports…, or the pin menu's Make
container output / input: `toggle_container_port`). Keys, labels, types
and pins in `canvas._ports[card]`.

Canvas: `_box_of` {node: container}. Outside (`_inside` None) a
member's cards aren't drawn and the container card is (`_box_geometry`,
inputs left, outputs right); inside, only the members are, with the
port panels `ports:in` / `ports:out` 160 px left / right of the members
(placed when entered, `_panel_bounds`, so dragging a node doesn't move
them), or where they were dragged: the container's `in_pos` / `out_pos`
[x, y] (press kind `"panel"`, saved with the layout, `clean_layout` keeps
finite pairs only). `_panel_routes` adds a wire from a port's inside pin
to its panel dot when no pin outside leads there (a watched signal, a
pin made a port). A wire from a member's pin released on a port panel's
card (not on a dot: that connects to the port's pin) emits
`portRequested(pin)`; the page's `_make_port` gives a pin on no signal
one of its own (`signal_for(pin, inputs=True)`: `net <pin-name> <pin>`,
also for an input, so `_panel_routes` has a wire to draw), then
`add_container_port(pin)`: added to the container's `ports` (shown on
the panel of its direction) unless it already is a port. Joining that
lone signal from outside replaces it: `connect` drops an input's old
signal, and an output alone on its signal leaves it to join an Output
node's. A right-click on a port dot (`_port_dot_at`, on a panel or the
container card) opens `_port_menu`: Disconnect, Remove port
(`remove_container_port`, `p:` ports only), Move Up / Down / Top /
Bottom (`move_container_port`: the container's `order`, port keys,
which `container_ports(..., order)` sorts by before the name;
`clean_layout` keeps `s:` / `p:` keys with valid names). `_copies` draws a member's pin on its container's port seen from
outside, and an outside pin on its signal's port panel seen from
inside; `_routes` drops wires whose ends are the same port, and
rerouters are left out for such signals (`_boxed`). `_pin_at` on a port
gives its pin, so dragging from a port connects that pin. Double tap /
menu Open → `enter_container`; the crumb bar (`_crumb_rect`), Esc or the
empty-space menu → `leave_container`; `center_on` a node opens its
container. Nodes new in `set_graph` while inside join the container.
Groups and notes belong to the main view (not drawn, not hit inside).

Load HAL file as container: `HalDocument.import_file(path)` replays the
file into the open one in one undo step: its catalog components through
`add_component` (new instance names), then `net` (writer first, `=>`
when it is an out pin), `newsig` for signals without pins, `sets`,
`setp` (values through `check_value`, ini `[...]` kept), its Output
nodes into `outputs`; signal names made unique. Other loaded
components are kept by name and reported. The page puts the new nodes
except Input / Output nodes in a container (`load_container`), laid out
by flow, with the Input nodes left and Output nodes right of it.
`examples/hal/level_check/level_check.hal` is written by the page's calls
(`ContainerTest`).

### Link HAL file as container (`plan_link`, `apply_link`)

The file stays its own `[HAL] HALFILE` (inserted after the last one,
before POSTGUI), loaded with TWOPASS, instead of copied in. Two steps
so the page can show everything before writing: `plan_link(doc, path)`
(machine document only, `doc.ini_path` from `open_machine`; nothing
unsaved) returns a `LinkPlan` or raises `HalEditError`;
`apply_link(plan)` writes the file and the machine's HAL files, then the
ini last (each with `.bak`, `write_atomic`), so a failure part way
leaves the ini on its old files.

Why `names=` everywhere: TWOPASS numbers a later `count=` line's
instances after the earlier ones (the file's `and2.0` would be the
machine's), and it refuses `count=` mixed with `names=` for one
component across files. So:
- the file's `count=` / bare loads become `names=<stem>-<comp>-<i>`
  (`_rename_refs` renames whole names and pin prefixes in every other
  line, comments too; `and2.0` not in `and2.01`);
- the machine's `count=` / bare loads of the same components become
  `names=` with their current names (`names=and2.0,and2.1`): the same
  pins and functions. **To check on LinuxCNC**: names with a dot are
  accepted by `names=` (not run here).

Refused: a file outside the ini's folder or with odd path characters
(`_LINK_PATH`), one the ini loads already, a complete file
(`SETUP_START`), pins that exist only after the screen (`_POSTGUI_PINS`:
halui, lyemna-ui...; TWOPASS doesn't cover POSTGUI files), a POSTGUI
file loading one of its components (loaded twice), `num_chan=`
components (siggen: `names=` not checked yet), taken names, pin names
over `HAL_NAME_LEN` (47), two loadrt lines of one component in the
file. Last, the machine as it would be (`build_graph` with the file
and TWOPASS) must have no new error. Files not read (Tcl, `LIB:`) give
a note: they could load the same components with `count=`.

Page: `link_container_dialog` / `link_container` (confirmation with
`plan.changes()` and notes), `_reload_machine` (the machine tab read
again), `_place_container` (shared with Load: flow layout, Inputs left,
Outputs right) titled with the file name. Edits to its nodes go to
its file (`_home`). Tests: `LinkTest`.

## Library drag and drop

The Graph tab's list (`_LibraryList`) drags `NODE_MIME`
(`encode_dropped_node(kind, what)`, JSON `[kind, comp / type]`); the
canvas checks it (`decode_dropped_node`: ≤ 256 bytes, a catalog
component or input / output with a `NODE_TYPES` type) and
emits `nodeDropped(kind, what, x, y)` → the page's `_node_dropped`. A
tap adds only after Nodes Commander (`_add_at`); a double tap adds in
the middle of the view.

## HAL tree (`widgets/hal_browser.py`)

The page has two tabs under Live values: Graph (library, selection,
problems) and HAL tree (`HalBrowser`). While the tree is open the live
timer asks for a full snapshot (`request_hal_snapshot(full=True)`): on
top of `-s show pin` / `-s show sig`, `-s show param`, `show comp`,
`show funct` and `show thread` (plain format for these three, whose
columns are steadier), parsed by `parse_hal_extras` → `params` (type,
ro / rw, value), `param_owners`, `comps` (RT / User, state), `functs`
(users), `threads` (period, functions in order); pin owners come from
the script-mode pin lines (`owners`).

`hal_graph.browse_items(graph, live)` gives `{section: {name: details}}`
for the six sections, from the snapshot when full, else from the graph
(components = nodes, pins, signals, threads and functions from the files'
`addf` lines, kept in `HalGraph.threads`). The tree is rebuilt only when
a section's names change; values update each second. Pins and
Parameters are branched on dots. Look: alternating rows, no focus frame
(`NoFocus`, `outline: 0`), Qt's branch arrows hidden and each item's
icon drawn instead (`_branch_icon`: arrow + folder, `HAL_TREE_FOLDER_COLOR`;
`_node_icon`: arrow + the node's card icon (`node_icon_key`, its main
type colour) for a branch that is a node, and the icon alone for a
component; `_leaf_icon`: the type colour dot). Which names are nodes:
`browse_items` gives each pin `node` (its graph node, else `node_of`)
and `comp`; `_nodes_info` collects {node: (comp, main type)}, the type
as the card title's (first output's, else first pin's), updated on expand / collapse; a tap
toggles a branch (`_toggle_branch`, double-click expanding off).

- Watch: `"<section>:<name>"` keys (`valid_watch`), at most 200, saved in
  the layout (`watch`). Lamp colours `HAL_BIT_ON_COLOR` /
  `HAL_BIT_OFF_COLOR`.
- Add to graph: `HalDocument.show_pins(names)` → `extra` (layout
  `extra_pins`, at most 600), given to `build_graph(extra=...)`, which
  adds them as pins (type and direction from live / catalog). A
  component adds its pins by owner (live) or by `node_of`.
- Writes: `write_command(section, name, details, value)` → `setp` (an
  input pin with no signal, an rw parameter) or `sets` (a signal with no
  writer), else None (no button). Every command line goes through
  `hal_graph.check_hal_command`: verbs from `READ_COMMANDS` /
  `WRITE_COMMANDS` only (no loadrt / loadusr / unload / addf / delf /
  start / stop), at most 32 words of `[A-Za-z0-9_.:+-=<>]`, 400
  characters; the bridge's `run_hal_command` checks again and runs
  halcmd through QProcess with the words as arguments (no shell, 3 s
  timeout), output on `halCommandDone`. A write asks once
  (`ask_confirm`), then the browser is armed until the page is hidden
  (`disarm`).
- HAL names may contain `:` and `+` (the sim's `J0:pos-fb`).

## HAL text (`hal_syntax.py`, `widgets/hal_text_view.py`)

A panel left of the canvas (main_window's `_hal_split`, a QSplitter
`[hal_page.text_view | hal_canvas]` under the graph tabs, 460 px at
first): the open document's file as read-only text, shown by the graph
tab bar's `text_btn` (`textToggled` -> page `set_text_shown`, saved by
`interface_config.save_hal_text_panel`). `hal_syntax` (no Qt): `tokens(line)` -> [(start, length,
category)]: the first word a halcmd command (`COMMANDS`) -> "command";
by the command, the signal word (`net` / `sets` / `newsig`... 1st,
`linkps` 2nd), the module (`loadrt` 1st, `loadusr`'s program after its
`-W` options), the thread (`addf` / `delf` 2nd); `=>` `<=` `<=>`
"arrow"; `[SECTION]KEY` "ini"; `key=` of loadrt / loadusr "option";
numbers / TRUE / FALSE "number"; a word with a dot "pin"; `#` at a
word's start to the end "comment". Lines cut at `MAX_LINE`.
`CATEGORY_COLORS` maps each category to a key of the theme's G-code
syntax palette (`PALETTE.syntax`), so there is no colour of its own per
theme. `lines_naming(lines, name, kind)` (node: words `name` or
`name.*`; pin / signal: the word), `changed_lines(saved, now)`
(difflib, the replaced / inserted lines of `now`).

`HalTextView`: a file chooser (shown with more than one file), a state
("n lines · saved" / "Not saved · n lines changed" in `STATUS_MID`),
`HalTextEditor` (`GcodeEditor(read_only=True, highlighter=
HalSyntaxHighlighter)`: line numbers, font and zoom from the editor
settings; fills the panel) painting row bands under the text: `changed`
(`HAL_CHANGED_LINE_COLOR` at `HAL_CHANGED_LINE_OPACITY`) and `marked`
(`HAL_SELECTED_COLOR` at `HAL_SELECTED_PIN_OPACITY`).
`HalDocument.saved_lines(i)` is the base of the changes. The page's
`_fill_text` (from `_on_tab` and `_show_selection`, which `_refresh`
and every canvas selection call) runs only while the panel shows (`_text_shown`):
`set_document` (text replaced only when it changed, scroll kept) then
`show_selection(kind, name, graph)`: an Input / Output node or its pin
stands for its signal; a new selection scrolls to its first line and,
when the shown file has none, switches to the first file that has.

## Panel toggles, selection panel, wire taps

Graph tab bar (`hal_graph_tabs.py`): at the right end `text_btn`
(`panel_left.svg`) and `pages_btn` (`panel_right.svg`, checked), 42x36
`TOGGLE_STYLE`; `textToggled` / `pagesToggled`, `set_panels(text,
pages)` without signals. `pagesToggled` -> main_window
`_set_hal_pages`: `_apply_hal_pages` hides `right_container` only while
the section is HAL (called from `_on_section_selected` and after the
viewport's fullscreen); not remembered (the pages come back at start).

Selection panel (`widgets/hal_selection_panel.py`, `HalSelectionPanel`,
320 px, `PANEL_BG`, 1 px `BORDER`, radius 8, as the CAD plugin's
floating panel): title, ▴ fold and ✕ (`closeRequested` -> page
`_clear_selection`: `canvas.select(None, None)`); a scroll area (bar
only past 520 px) with the text, VALUES (`add_value(pin, label, value,
editable, commit)`, `MAX_VALUE_ROWS` 64; fields 34 px) and the buttons
two to a row (`add_button`; the page's `_sel_buttons` is this grid).
The page builds it in `__init__`; `bind` gives it to
`canvas.add_overlay`, which places it under the canvas toolbar in the
top-right corner (`place_overlay`, on resize and from the panel's
`relayout`). `_show_selection` = `_fill_text`, `_fill_selection` (the
old text and buttons), `_fill_values` (a node's pins or the one pin:
SIG pins and unwired inputs a field; wired pins "← / → signal" with
`canvas.live_value`; outputs their value), visible unless nothing is
selected. While a field has the focus (`editing()`), a refresh of the
same selection (the running HAL's snapshot, each second) keeps the
panel; `_value_from_panel` checks the text with `check_value` (red
field with the reason, nothing changed) and then `_value_edited` (the
file, or the run).

Wire taps: `_wire_at` measures the tap's distance (scene units,
`_WIRE_GRAB_PX` 10 / zoom) to the wire's segments, sampled every ~4
screen px (8..2000 per wire), skipping wires whose box is out of reach.
It used 41 points per wire: on a 2240 px wire 56 px apart, so 120 of
200 taps along it missed (`test_long_wire_is_easy_to_tap`).

## EtherCAT pins (`hal_lcec.py`, no Qt)

`build_graph` sees `loadusr -W lcec_conf <file>` and reads that file
(relative to the HAL file) with `lcec_pins()`: per master, the master's
state pins; per slave (`name` attribute, else `idx`) its state pins, the
channel pins of a known Beckhoff terminal (`_CHANNELS`: EL1xxx `din-n`,
`din-n-not`; EL2xxx `dout-n`; EL3xxx `ain-n-val`, `-raw`, `-error`,
...; EL4xxx `aout-n-value`, `-enable`, `-scale`, ...), and for a
`generic` slave one pin per `pdoEntry halPin` (`halType`; an output
sync manager's entries are HAL inputs). They go in `HalGraph.declared`:
used for the type and direction of the pins the files use (before the
`system_pin` patterns, so the drives' `cia-controlword` is a sure u32
input) and listed by `browse_items` as unused pins. The file must be
under 1 MB with no `<!DOCTYPE` / `<!ENTITY` (stdlib ElementTree, nothing
expanded); a bad file is a warning in Problems.

Used / All: `browse_items` marks pins and parameters `used` (a signal or
a value; live: a signal, or a setp in the files). The browser's switch
(`set_show_all`, saved as the layout's `tree_all`) filters with
`_names(section)`; Add to graph on a branch or component takes the pins
the switch shows.

## Live values

`LinuxCNCBridge.request_hal_snapshot()` runs `halcmd -s show pin` then
`show sig` through `QProcess` (no shell, 3 s timeout, 4 MB read limit),
one at a time, every second while the page is shown and Live values is
on; `None` without LinuxCNC (simulated mode, Windows), and the page then
stops asking. `parse_hal_snapshot()` reads `owner type dir value name
[arrow signal]` lines and `type value name` signal lines.

### Fast values, moving wires, Monitor nodes

- `LinuxCNCBridge.read_hal_signals()`: every signal's value in one call
  to `hal.get_info_signals()` (shared memory, 0.24 ms for 301 signals on
  the Pi; HAL needs a component in the process first: `ui_hal.component()`),
  formatted as halcmd shows them (`format_hal_value`: TRUE / FALSE,
  `%.7g`, integers), so it agrees with the snapshot. None in simulated
  mode or when HAL refuses. Read-only; at most 5000 signals.
- The page's `_fast_timer` (100 ms) runs while the page is shown and
  Live values is on, and stops for good on None (the 1 s snapshot goes
  on). `canvas.set_live_values(values)`.
- `HalNodeCanvas._feed`: keeps each signal's text (`_live`), number
  (`_numbers`; TRUE / FALSE = 1 / 0) and the time it last changed
  (`_changed_at`); a Monitor's signal gets every read in `_history`
  (deque of 150 = 15 s). The first read is not a change. The 1 s
  snapshot (`set_values(..., "live")`) feeds it too, so the wires move
  without the fast reads (once a second).
- `flowing()`: signals changed in the last `_FLOW_S` (1.2 s). While any,
  `_flow_timer` (50 ms) advances `_flow_phase` and repaints; it stops on
  its own. `_draw_flow`: a `HAL_FLOW_COLOR` (the theme's strong text)
  2.4 px dashed pen over the wire path, `setDashOffset(period - phase)`
  (counting down moves dashes writer → reader), fading over the last
  40 %.
- **Pin values** (`_draw_pin_values`, from zoom `_VALUE_ZOOM` 0.45): each
  wired pin of a component card shows `_live[signal]` in a box 16 px
  high, at most `_VALUE_W` (80) − 6 wide, after an input's name / before
  an output's: `HAL_VALUE_TEXT` on `HAL_VALUE_BG` (the graph's background,
  `APP_BG`, text `TEXT_STRONG`), and
  `HAL_VALUE_CHANGED_TEXT` on `HAL_VALUE_CHANGED_BG` (dark blue on
  white) while it changes; no border. Input / Output nodes already print their value. Each box is a
  QPixmap made once per (text, colour, zoom) at device pixels
  (`_value_box`, at most 3000 kept) and name widths are cached
  (`_name_widths`, reset by `_measure`): drawing ~60 boxes each frame
  took 9 ms on the Pi, copying them ~1.5 ms. The room for them
  (`_VALUE_W` on each side that has a wired pin) is in the card's width
  only with `set_value_room(True)`: the page sets it before showing a
  graph when Live values is on and the bridge isn't simulated, so cards
  never grow once values arrive (grown, they covered their neighbours).
  The values were first pills on the wires; moved into the cards on
  request.
- `paintEvent` copies only `event.rect()` of the picture and gives the
  live layer that area (scene) to cull against; `_update_live` asks for
  the moving paths and the rows of the changed signals' pins.
- The live layer is clipped by `_overlay_clip()` (the widget less the
  map, the details box `_info_rect()` and the container bar; 0.15 ms),
  since those are in the cached picture and it paints over it.
- `update()` drops a bool argument: toggled(bool) is connected to it
  (Grid, Map), and QWidget.update(bool) doesn't exist.
- **Two layers** (`paintEvent`): `_paint_graph` (everything that was
  there before) paints into `_static`, a QPixmap kept until the graph
  changes: `update()` is overridden to drop it, so every existing
  repaint request (edits, moves, zoom, the 1 s snapshot) repaints the
  graph as before. The live layer (`_paint_live`: flows, value pills,
  Monitor nodes and their wires) is drawn over it on each paint, and
  its own repaints call `QWidget.update` (keep the picture), on only
  the rectangle round the signals that changed (`_update_live`, from
  `_route_cache`, the routes as last painted). A value read while the
  flow timer runs repaints nothing: the next frame shows it.
- Measured on the Pi offscreen (1060 × 900, machine HAL 65 nodes / 163
  wires; the test loop itself ~3 %): a full repaint 74–110 ms. Jog X
  (mpg-counts changing at 10 Hz, one Monitor), fitted (zoom 0.17): 7.6 %
  CPU, 2.3 ms a frame, 24 frames a second; zoomed on the pendant (0.8,
  ~60 value boxes on screen): 22.7 %, 7.5 ms (the diagonal wires to the
  axes cover most of the screen). Idle with Live on: no repaint. Every
  signal changing at once (stress): 41 %. Repainting the whole graph per
  read instead: 67 %.
- `examples/hal/live_demo/live_demo.hal`: siggen (0.2 Hz, ±10) → abs, clock →
  toggle, to try this on the sim (`halcmd -f` into the running HAL, then
  Open HAL file…). Tested in a halrun session: 58 values of `demo-wave`
  in 6 s, `demo-blink` switching.
- `hal_graph.count_word(comp)`: siggen takes `num_chan=` (an older C
  component; HAL refuses `count=`); `_load_instances` reads both,
  `add_component` and removing an instance write the right one.
- **Monitor nodes**: layout `monitors` [{x, y, signal}] (`clean_layout`:
  finite numbers, a valid name, the first `MAX_MONITORS` = 50 entries),
  210 × 112, drawn in the live layer (title "Monitor · sig" on a
  `HAL_MONITOR_COLOR` tint, the value 22 px bold, a bit's lamp
  `HAL_BIT_ON_COLOR` / `HAL_BIT_OFF_COLOR`, `_draw_trace` scaled to its
  own range, a step line for a bit), with a dashed wire from the
  signal's source pin. `add_monitor(sig, at)` (wire menu "Monitor
  value", the selection panel's Monitor), press / drag / Delete / menu
  as notes; selection kind `"monitor"`. Not shown inside a container.
- **Lamp nodes**: a Monitor with `"lamp"`: one of
  `hal_graph.LAMP_COLORS` (red, yellow, green, blue, white; anything
  else is dropped by `clean_layout`, so an old or hand-edited layout
  shows a value card). 140 × 150 (`_monitor_rect` by style, so hit
  tests, repaints and drags follow), drawn by `_draw_lamp`: the title
  bar tinted with the lamp's colour at 25 %, one 38 px light in
  `HAL_LAMP_COLORS[color]`, lit (with two halo rings) while the value's
  number is not 0, else that colour `.darker(420)`. `add_monitor(sig,
  at, lamp=)` (wire menu › Lamp, empty-graph menu › New Lamp, a bit
  signal's Lamp button), `set_monitor_lamp(index, color | None)`
  (monitor menu › Show as, the selection panel's colour / Value
  buttons). A style, not a new node kind, so add / move / Delete /
  attach / the removal of a gone signal are the Monitor's.
- `examples/hal/traffic_light/traffic_light.hal`: siggen sawtooth (frequency 0.1,
  amplitude 5, offset 5: 0 to 10 s) into three wcomp windows (red
  -1..4, green 4..8, yellow 8..11), `tl-stop` on siggen's reset.
  Yellow blinks: siggen.1 (1 Hz) clock → not.0 → and2.0 with wcomp.2's
  window (`tl-yellow-time`), and2.0.out is `tl-yellow` (on 8-8.5 and
  9-9.5 s). Real
  HAL components, so it runs the same with halcmd and in
  `HalSimulator`; `SimulatorTest.test_the_traffic_light_example`
  checks the order and timing. The Lamps live in the user's
  `hal_nodes.json` (not in git), so a fresh install opens it without
  them.
- Monitor on a pin: the drop menu's "Monitor" (an output, io, or any pin
  on a signal) emits `monitorRequested(pin, -1, x, y)`; a wire dropped on
  a Monitor emits `monitorRequested(pin, index, 0, 0)`. The page's
  `_monitor_pin` gets `HalDocument.signal_for(pin)`: the pin's signal,
  or for an unwired output a new one with only that pin (`net <sig>
  <pin>`, `_remember` first: one Undo), since every value source (live
  HAL, Run, worked out) is per signal. An unwired input raises
  `HalEditError`. Then `add_monitor` or `attach_monitor(index, sig)`.
  The Monitor's type is its signal's, so it follows the pin. An empty
  Monitor (signal "", add menu › New Monitor, accepted by
  `clean_layout`) shows "Drag a wire here from an output".
- `set_graph` drops the Monitors whose signal is not in the graph (as
  for reroutes): the layout is saved at once but a signal made by
  `signal_for` reaches the file only at Save, so after a restart without
  Save (or an Undo, or the node removed) the Monitor would point at
  nothing.
- Select is checked by default (drag on empty = band). Delete with
  `selected_nodes()` > 1 emits `removeNodesRequested(names)`; the page's
  `_remove_nodes` asks once, removes its own nodes highest number first
  (`count=` instances: only the last can go) and takes LinuxCNC / driver
  nodes off the graph, then `merge_undo(depth)` makes it one Undo.

Tests: `LiveValuesTest`.

## Canvas

Plain QPainter (as the Zones map). Scene units are px at zoom 1. A press
on a pin (16 px reach) starts a wire, on a node a move, on empty space a
pan; `_LONG_PRESS_MS` (600) without moving opens the menu of what is
under the finger (pin: Disconnect / Set value / Clear value; node:
Remove; wire: Remove signal; note / group: edit, delete; empty: the Add
menu). The Add menu's search is a `QWidgetAction` line edit that hides
the other entries and lists matches. Delete removes the selection;
Ctrl+/ adds a note. Colours: `HAL_TYPE_COLORS`, `HAL_UNKNOWN_TYPE_COLOR`,
`HAL_NOTE_COLOR`, `HAL_GROUP_OPACITY` in `theme.py`.

## Graph tabs (`widgets/hal_graph_tabs.py`)

`HalGraphTabs` (a QTabBar in a strip, `PANEL_BG`) is created by
`HalNodesPage` as `graph_tabs`; main_window wraps the canvas in
`hal_view` (tabs over canvas, the HAL section's left view) and inserts
the tabs at bind. Each tab: a text (`Machine HAL` or the file name, plus
`UNSAVED_MARK` " *" while `doc.changed_files()`), a tooltip with the
files' paths and a ✕ `QToolButton` (28 px, `closeRequested(index)`,
looked up by sender as tabs shift). `set_current` / `add_tab` /
`remove_tab` block `currentChanged`, so only a user's pick switches.

The page keeps `_open` = [{key, doc, view}] and `_current`; `_key` /
`_doc` are the current tab's. `open_machine` / `open_file` / `new_file`
switch to the tab of the same key (layout key: "machine" or the file
name) or `_leave_current` (save the layout, `canvas.view_state()` = zoom,
pan, open container) and `_add_tab`; a failed open puts `_key` back.
`_activate` shows a tab (`set_graph` with its layout, then
`canvas.view_state(view)`; fit the first time) and asks for live values.
`close_tab` asks (`ask_confirm`, Close / Keep) when unsaved; the last
one closed reopens the machine HAL. `_update_buttons` refreshes the
marks (`_update_tabs`). `confirm_leave()` / `unsaved()`: the window's
`closeEvent` asks before dropping unsaved graphs. The tabs aren't kept
across a theme rebuild or a restart (the layouts are).

## Sidebar

HAL is the 13th section (between Plugins and Settings); the section
buttons' minimum height went from 52 to 48 px so the sidebar's minimum
stays 780 px (it was 774 with 12).

## Next

- Live apply (`halcmd net` / `unlinkp`) with the machine off, showing
  the commands first.
- More catalog components (`mux_generic`, `lut5`, `debounce`,
  `encoder`, `pid`) and the pins of drivers (`cia402`, lcec types).
- Read Tcl files through `haltcl`'s commands, or show them read-only.
- Copy / paste nodes, select several, rename a signal.
