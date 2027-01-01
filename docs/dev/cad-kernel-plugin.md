# CAD kernel as a plugin (branch `plugin_cad_win`)

The CAD kernel (OpenCASCADE, the FreeCAD kernel, through OCP) for the part
designer: an exact 3D solid of the design and STEP export. Branch
`cad_win` builds the same kernel into the app (`docs/dev/cad-kernel.md`
there); this branch ships it as a **plugin** that still appears **inside
the Design section**, as the operator chose:
- the parameters stay on the Design page;
- the 3D model shows in the main left column, where the 2D drawing is;
- installing is the plugin's zip plus a one-time kernel download.


## Built in (since 0.65.0)

The code is still a plugin, but it lives in `builtin_plugins/` and the app
always runs it (`manager.BUILTIN_DIR`): no zip, no install, no enabling. A
change to it only needs a restart. Notes:

- An old installed copy (`plugins/cad_kernel`) is ignored, and installing
  its zip is refused.
- Its data stays in `plugins/.cad_kernel.data` (`client.DATA`,
  `PluginManager._data_folder`), so nobody downloads the engine again.
- Without the engine on Linux, `design_ready()` is False: the app adds no
  3D view or panel, Design stays the 2D designer, and the tools show
  **Add 3D…**. On Windows the 3D view shows, with Install Kernel.
- The engine stays a separate process: OCP needs VTK 9.6.2, the app uses
  Debian's 9.3.
- Possible next step: move the code into `cnc_ui/` and call it directly.
  About 21,000 lines with their tests, for little gain to the user.

Where this file says "the plugin is installed", read "the engine is".

## Performance

The plugin costs disk space only.
- The kernel is installed once, into the plugin's data folder: **924 MB
  measured on the Pi 5** (aarch64, Python 3.13: VTK 9.6.2 639 MB, OCP
  152 MB, its libraries 121 MB, pip 12 MB). The older "130 MB / 520 MB"
  figures were wrong.
- Its worker process starts the first time 3D is opened, never with the
  app, so app start-up is unchanged.
- It runs beside the app, not in it.
- While 3D is used, the worker takes about 245 MB (fine on a Pi 5). It
  builds only while 3D is shown, 350 ms after the last edit.

Still to measure on a Pi 5 with a correct power supply: build times from
a simple plate up to the worker's limits (500 copies, 2000 instances,
2M triangles), and how much a build delays the controller's own
processes. The undervolted test Pi throttles its CPU, which would
falsify the timings.

## Running beside a job: guards

LinuxCNC's motion runs in a realtime thread that a normal process can't
delay. The UI, LinuxCNC's task and halui are normal processes, and the
plugin only has the `design` permission, so it can't see whether a
program runs. So the operating system keeps the kernel in its place, the
same at all times:

| Risk | Guard | Where |
|---|---|---|
| A build takes CPU from the UI or task | the worker runs at `nice` +10 (Windows: below normal priority) | `worker.be_gentle`, `client._start` |
| Install Kernel (pip, ~1 GB to unpack) slows the SD card and CPU | pip runs under `ionice -c 3` (idle disk class) and `nice -n 10` | `kernel_setup._gentle` |
| A huge design eats the computer's memory | the worker ends itself above `memory_limit_mb()` (a quarter of RAM, 800-2000 MB; checked every 0.25 s from `/proc/self/statm`), exit code 86 | `worker._watch_memory` |
| Memory runs out anyway (faster than the check) | the worker sets `oom_score_adj` 1000, so Linux kills it first, never the controller | `worker.be_gentle` |
| Starting the worker on a full machine | refused below 600 MB `MemAvailable` | `client.MIN_FREE_MB` |
| A full disk | Install Kernel refused below 2 GB free | `kernel_setup.REQUIRED_FREE_MB` |
| A build that never ends | 180 s per request (90 s for the start), then the worker is stopped | `client.REQUEST_TIMEOUT` |
| A design too large | the worker's limits (copies, instances, faces, triangles) refuse it with a message | `worker.check_design` |

What the operator and the maintainer see (`CadKernelError.serious` marks
a worker that stopped, hung or couldn't start, as opposed to a design it
refused):

| Event | Log (`lyemna.plugins.cad_kernel`) | Problems tab | Dialog |
|---|---|---|---|
| A design refused (preview) | warning | - | - (status line in 3D) |
| Export STEP failed | warning | if serious | yes |
| Worker stopped / hung / memory / can't start | error | yes | only while the 3D view is on screen (never over the Machine page during a job) |
| A build over 10 s (`SLOW_BUILD_S`) | info, with its timings, triangles and memory | - | - |
| Install Kernel failed | error | yes | yes |

The next build after a stop starts a new worker.

## What the operator sees

- Without the plugin, the Design section is unchanged.
- With the plugin:
  - the Design view has **Export STEP…** at its top right (**Install
    Kernel** while the kernel is missing; an overlay,
    `widgets/design_area.DesignArea`);
  - both right-column panels have **2D | 3D** under their title.
- **3D** swaps both columns:
  - left, the plugin's 3D view instead of the drawing;
  - right, the plugin's CAD panel instead of the designer's values.
  **2D** brings both back.
- The 3D view (`view.py`) moves like the machine's (Top / Front / Side /
  Perspective; Orbit / Pan / Zoom / Fit / Reset; mouse presets), with a
  CAD look:
  - a plain `app_bg` background (no gradient);
  - a simple grid (10 mm, every 5th line brighter, no 1 mm lines, no
    numbers) over the plate, and origin axes at 0;
  - an orientation gizmo (X / Y / Z arrows that turn with the camera) at
    the bottom left;
  - the status line at the bottom right.
- The CAD panel (`ribbon.py`) has a toolbar like a CAD program's ribbon.
  The panel (right column) makes it, but it shows at the **bottom of the
  3D view** (left column, wider; where Spindle / Feed / Main is in other
  sections, hidden in Design): `CadModelPanel` hands its toolbar stack to
  `plugin.place_toolbar()`, which puts it in `CadDesignView.set_toolbar`
  now or when the view is made; it is deleted with the panel, and the
  panel checks it is still there (`shiboken6.isValid`) before switching
  Model / Sketch. Each button is as wide as its name measured in the
  11 px font it is drawn in (`_TOOL_FONT_PX`; the widget's own font is the
  app's larger one until the style applies, which made names overlap).
  The Sketch toolbar is about 830 px wide, the Model one about 560:
  - **Model**: Sketch (New Sketch), Create (Extrude, Revolve, Hole),
    Modify (Fillet, Chamfer, Shell, Press Pull);
  - **Sketch** (after New Sketch, until Finish Sketch): Create (Line,
    Rectangle, Circle, Arc, X-Line), Modify (Trim, Offset, Fillet),
    Pattern (Mirror, Circular, Rectangular), Constrain (Dimension);
  - then the part's figures: name, plate, features, volume, triangles,
    time.
  - Working: New Sketch, Line, Rectangle, Circle, Arc, Finish Sketch,
    Extrude (phase 1), Fillet and Chamfer (phase 2). The others are
    disabled ("Coming in a next step"): phase 3 Hole + Revolve, phase 4
    Shell + Press Pull, then Trim / Offset / sketch Fillet / patterns /
    Dimension.
- Export STEP… asks for a name (step_files, `.step` added) and asks
  before replacing. A dialog confirms "Saved step_files/x.step (165 KB).
  ncCam can open it."; errors show in a dialog and in Problems.
- The plugin has no tab on the Plugins page.

## 3D view without a native window (0.43.0)

`view.py` makes its VTK widget with the controller's
`cnc_ui.widgets.vtk_gl_widget.make_vtk_widget` (a `QOpenGLWidget`: Qt
composes the panels over it, no native windows; see
`docs/dev/screen-layout.md`, "The 3D views: no native windows"). On an
older controller without that module it falls back to VTK's
`QVTKRenderWindowInteractor`. `_render` calls `self._vtk.Render()`, which
is a Qt repaint with the new widget.

## Sketch and Extrude (phase 1)

**2D | 3D** (in the right column, under each panel's title; not in the
viewport any more):
- The Design a Part page shows it while a plugin gives a 3D view
  (`DesignPanel.set_3d_available`). Its 3D goes through
  `DesignFeed.request_view(True)`.
- The plugin's panel has it with 3D checked. Its 2D cancels an open
  sketch and calls `context.design.show_3d(False)`.
- The main window connects `feed.viewRequested` once, to
  `design_area.set_show_3d`.
- The viewport's top-right corner keeps only the plugin's tools (Export
  STEP…).
- 3D is the 3D modeller: new parts start empty (`base3d`, below). The
  "Start from: Empty | 2D Design" toggle was replaced by this switch, so
  `set_base3d` has no button now. Parts saved before `base3d` existed
  still start from their 2D part.

**3D start** (`base3d`, per part):
- `Design.base3d` is `"empty"` (new designs) or `"design"`. Files
  written before it existed read as `"design"`, so their 3D still starts
  from the 2D plate. The key is saved when it isn't `"design"`.
- `context.design.set_base3d()` applies it as one edit (Undo).
- Empty in the worker:
  - no plate, no 2D features;
  - the first extrude must join, and it becomes the body ("Nothing to
    cut yet" otherwise);
  - no body yet: an empty reply (`empty: true`, volume 0, no mesh), and
    Export STEP refuses it.
- Empty in the view:
  - the grid is centred on the origin (±100 mm, growing with the body);
  - the three **origin planes** XY / XZ / YZ are translucent
    `CAD_PLANE_COLOR` squares of 15 mm (`_PLANE_SIZE`) from the origin out along the
    positive axes, as CAD programs show them: XY to (1, 1, 0), XZ to
    (1, 0, 1), YZ to (0, 1, 1) × `_PLANE_SIZE`. From the usual front-left
    view the two upright ones would hide XY, so while there is no body the
    Perspective view looks into their corner from (+X, +Y, +Z)
    (`set_camera_view`): XY in front, XZ and YZ behind it. The start view
    frames `_START_VIEW` (60 mm) round the planes' centre, not the planes
    themselves: they show small, with the grid round them. With a body
    the view is the usual front-left one again. On a part with its 2D
    plate (it starts at the origin) the planes lie on the plate's left,
    front and bottom faces; tapping there sketches on that plane either
    way.
  - Each square has an opaque border (`_PLANE_BORDER_WIDTH` 2.5 px, its
    own unpickable actor) in the plane's colour: orange, blue with the
    fill under the mouse.
- **Double click** (or double tap) outside any tool (view input mode
  None): on an origin plane `planeDoubleClicked(name)`, on a face
  `faceDoubleClicked(index)`; the `Sketcher` (`sketch_on_plane`,
  `sketch_on_face`) ends a Fillet / Chamfer pick and starts a sketch
  there at once, as New Sketch + a tap would. A curved face is refused
  with a message. Outside a tool only the planes light up under the
  mouse (not the part, which would light up under every move).
  - They show while picking a sketch plane, and for an empty part with no
    body yet.
- Picking (`CadView._pick`): one cell picker over the visible planes and
  the part, the nearest wins.
  - A mouse move with no button lights what's under it
    (`CAD_PLANE_HOVER_COLOR`; for now the whole part for a face).
  - A tap emits `planeChosen("XY" | "XZ" | "YZ")` or `facePicked`.
  - `Sketcher.ORIGIN_PLANES`:
    - XY: normal +Z, so u = X, v = Y;
    - XZ: seen from the front, normal −Y, so u = X, v = Z;
    - YZ: normal +X, so u = Y, v = Z.
- While sketching, the snapped cursor position shows next to the cursor
  ("38.00 mm, 20.00 mm", `set_cursor_text`).
- Checked in the real window with Qt mouse events. Hovering (−15, −20, 0)
  lit XY, the tap started a sketch with normal +Z, and the cursor read
  "38.00 mm, 20.00 mm". A 60 × 40 rectangle with a circle inside, joined
  at 15 mm, gave the first body with a hole through it.

Decided with the operator:
- the 2D design is the base and the 3D features are added on top, in one
  history saved in the same `.lyd`;
- all four tool groups, in phases;
- sizes are set by snapping plus typed values (no constraint solver).

- **Data**: `Design.model3d` (`nccam/design.py`) is a list of the
  plugin's 3D features.
  - The app keeps it (file, Undo / Redo) without interpreting it.
  - `check_model3d` allows plain JSON only: at most 500 features, 1 MB,
    depth 8, finite numbers, short text.
  - A 2D-only design's file is unchanged (no key).
  - The plugin writes it with `context.design.set_model3d(list)`. The
    feed's `model3dRequested` reaches the Design page, which applies it as
    one `_commit` (one Undo step).
- **Send to ncCam is refused** while `model3d` isn't empty. ncCam plans
  from the 2D features only, and would cut another part than the one
  shown. The message says to use Export STEP… and open the file in ncCam.
- **Extrude feature** (`sketch.extrude_feature`):
  - fields: `type`, `mode` (join / cut), `distance`, `through`, `flip`;
  - `plane`: origin, normal, X direction in world mm;
  - `loops`: segments `["L", p, q]`, `["A", p, mid, q]`, `["C", c, r]` in
    the plane's (u, v);
  - `holes`: indices of loops inside an odd number of others;
  - `sketch`: the entities, for editing later.
  - The worker (`check_model3d`, `apply_extrude`) checks it again.
  - Join goes outward along the face normal. Cut starts 1 mm outside the
    face and goes inward by distance + 1, or through: 2 × the part's
    diagonal.
  - Holes are cut out of the profiles' prisms first; then the tool is
    fused or cut.
  - Tested against hand-worked volumes: block join, through hole, ring
    with a hole, cut into a side face.
- **Faces**:
  - the worker's mesh reply adds `face_ids` (one per triangle) and
    `faces`: planar, origin (centroid), outward normal, area;
  - `client.decode_faces` checks them against the mesh;
  - `CadView` picks with a `vtkCellPicker` on the part (a tap, no drag)
    → `facePicked(index)`.
- **Sketch plane** (`sketch.plane_basis`): X along world X when the
  normal allows it (else world Y), Y = normal × X. On the top face,
  u = X and v = Y; on the front face, u = X and v = Z.
- **Mouse** (`view.py`, `sketcher.py`):
  - In sketch mode the view's event filter takes the left button: it
    never reaches VTK, so there is no orbit. It turns the mouse into
    plane (u, v) by casting a ray (display → world at depth 0 and 1)
    onto the plane, and emits `planePressed` / `planeMoved`. The wheel
    and the middle / right buttons still zoom and pan.
  - The camera looks straight at the plane (orthographic, view-up = the
    plane's Y), with a 10 mm grid drawn on the plane.
- **Snapping** (`Sketch.snap`): to the nearest key point within 12 px:
  ends, rectangle corners and middles, centres and quadrants, the
  sketch origin, the current entity's points. Otherwise to the snap grid
  (0.1 / 0.5 / 1 / 5 / 10 mm, 1 by default).
- **Tools**:
  - Line chains click to click, and the chain ends on its first point or
    on a double click at the same point;
  - Rectangle: 2 corners; Circle: centre, then a point on it; Arc:
    centre, start, end (counterclockwise).
  - The last entity's values are typed in the panel (`set_last_value`).
  - Undo Last removes the last entity; Cancel drops the sketch.
  - The cursor's sketch coordinates and the status line are opaque chips
    (`view._OVERLAY_TEXT`: `panel_bg`, `border`): a transparent `QLabel`
    over the QVTK OpenGL widget kept its old text under the new one, as
    nothing repaints the GL picture behind a child. An empty status hides.
  - Esc (`QShortcut` on `CadDesignView`, window context, so only while the
    3D view shows) calls `Sketcher.escape()`: picking a plane, it cancels
    New Sketch; sketching, it drops the entity being drawn
    (`cancel_entity`) and keeps the sketch.
- **Profiles** (`Sketch.profiles`):
  - a rectangle or a circle is closed on its own;
  - lines and arcs close up end to end (0.1 µm);
  - holes by even-odd containment;
  - open lines are counted and left out.
- **Panel** (`ribbon.CadModelPanel`):
  - the toolbar follows the sketcher's state;
  - Sketch card: snap grid, entity count, Undo Last, the last entity's
    values;
  - Extrude card: Join / Cut, distance, Through all (cut), Flip, OK /
    Cancel; it opens from the toolbar's Extrude (0.13.0: not by itself
    after Finish Sketch);
  - the features are in the Browser (0.13.0: no 3D features list). Delete
    is in the edit card and is one `set_model3d`, so Undo on the 2D page
    brings the feature back.
- `Sketcher` belongs to the plugin, so it survives a theme rebuild. The
  new view attaches to it, and an open sketch carries on.
- Checked in the real main window: Qt mouse clicks sent at screen points
  landed on the expected (u, v), (-30, -20) and (30, 20). A rectangle and
  a circle joined at 12 mm, then a circle cut 6 mm into the block, give
  229.9 cm³ as worked out by hand.

## The Claude tab through Claude Code (0.50.0)

The operator didn't want to pay for the API. They chose "the Claude tab
runs my own Claude Code" for their own use. It is not a customer
feature: a product may not run on its users' Claude subscriptions
without Anthropic's approval. For customers, see the claude.ai connector
idea in `docs/web-simulator.md`.

- `claude_code.py` (no Qt):
  - `find_cli` looks, in order, for: `LYEMNA_CLAUDE`; the PATH;
    `~/.local/bin/claude`; `~/.claude/local/claude`; then the copy
    inside the VS Code extension
    (`~/.vscode*/extensions/anthropic.claude-code-*/resources/native-binary/claude`,
    newest version).
  - `CodeChat.ask` runs one `claude -p` per message, the message on
    stdin, with `--output-format stream-json --verbose`.
  - What Claude Code gets:
    - `--tools ""` (no built-in tools);
    - `--mcp-config` with `lyemna` = `python mcp_server.py` only, and
      `--strict-mcp-config`;
    - `--allowedTools mcp__lyemna__*` (the six tools named) and
      `--permission-mode dontAsk` (anything else refused, never asked);
    - `--disable-slash-commands`, `--setting-sources user`,
      `--append-system-prompt` (the tab's role, short answers).
  - The next message adds `--resume <session_id>`. It runs in
    `<data>/claude-code`, an empty folder, so no project's CLAUDE.md or
    `.mcp.json` comes in. `ANTHROPIC_API_KEY` is removed from the
    child's environment, so it uses the plan's login.
  - Claude Code sets the graph itself through the Claude Code link. The
    link's socket is served on the UI thread while the run waits on its
    worker thread. Its stream turns into the tab's notes: each tool use
    ("Reading the node types…", "Setting the graph…"), and each
    `set_part_graph` result ("Fixing the graph (…)" or "Part updated: N
    nodes, K features").
  - Errors in the result: "login" means not logged in (it says how to
    log in), "limit" means the plan's limit. A failed run keeps the last
    session, a 600 s timeout kills the process, and stderr is not read.
- `CadKernelPlugin.claude_backend()` is "code" when `find_cli()` finds
  Claude Code and the link runs, else "api". `LYEMNA_CLAUDE_BACKEND=api`
  forces the key. The tab's head line says which, and Key… is hidden in
  "code".
- Checked for real on the Pi, with the VS Code extension's 2.1.340, the
  real plugin and a temporary runtime folder:
  - "A plate 100 x 60, 8 mm thick, with a 10 mm hole in the middle": 10 s,
    7 nodes, one extrude, a correct answer;
  - "A plate 80 x 50, 6 thick" then "Make it twice as thick": the second
    resumed the first (Thickness 6 → 12, 7 s).
- Tests: `ClaudeCodeTest` (the command's limits, `find_cli`, a stand-in
  run's steps and resume, error kinds, the session kept on failure).

## The Claude tab (0.49.0)

The operator wanted to chat in the app, as in Solidcraft, without VS
Code. So the one-question **Ask Claude…** bar under the Nodes view
(0.47.0) is gone, replaced by a chat.

- The chat is a third tab beside Browser and User Data (`ribbon.py`,
  `chat_panel.ChatPanel`). It lives in the right column, so its
  QLineEdit gets the app's on-screen keyboard like any field there
  (`main_window._on_focus_changed`).
- The lines live on the plugin: `chat_log`, a list of `{who, text}`
  where who is `you`, `claude`, `note` or `error`, 200 lines at most
  (`MAX_CHAT_LINES`). `events.chatChanged` tells the tab. A theme
  rebuild makes the tab again with the same lines.
- How the tab draws them:
  - your lines on the right, on `button_bg`;
  - Claude's on the left, on `panel_bg` with a `border`;
  - notes in 12 px `text_muted`;
  - errors in 12 px `status_high`.
  - Item 0 of the lines' layout is a stretch that keeps the lines at the
    bottom.
  - It draws only the new lines, and draws all again when the log
    shrank or its first line changed.
  - It shows three example buttons while the chat is empty.
- `CadKernelPlugin.ask_claude(text)`:
  - It refuses a part made with the 3D tools (`hand_made`) before
    anything is sent.
  - It reads the graph from the saved part (`load_graph`), not from the
    Nodes view, so it works with that view closed.
  - It adds your line, then asks on the worker thread. Each graph that
    is refused becomes a "Fixing the graph (…)" note
    (`Conversation.ask(progress=)`, through `assistantLine`).
- `_on_claude_answer` runs on the UI thread. It adds Claude's line,
  then applies the graph with `design_link.apply_graph`, the same apply
  the Claude Code link uses: one `set_model3d`, so one Undo step, card
  positions kept. Then it adds "Part updated: N nodes, K features (Undo
  takes it back)." The Nodes view, when open, reloads from
  `designChanged`.
- Install: pip's output goes to the log (debug), not to the chat. The
  chat gets "Installing the Claude software…" and "…installed: ask
  away."
- Tests: `ChatTabTest` uses the real plugin through `PluginManager`
  (tab, answer applied, notes, busy, a tab made again, New chat, the
  line limit, a hand-made part refused).

## Claude Code link (0.48.0)

The operator wanted to use Claude through the Claude Code plan they
already have, not a paid API key. So the controller calls no API at all.
Claude Code calls the controller.

- `design_link.py` (`DesignLink`, started in `CadKernelPlugin.__init__`
  and stopped in `deactivate`):
  - It is a `QLocalServer` with `UserAccessOption`, in
    `$XDG_RUNTIME_DIR/lyemna-design.sock` (that folder is already 0700),
    else `/tmp/lyemna-design-<uid>.sock`, or the named pipe
    `lyemna-design-<user>` on Windows. There is no TCP port.
  - It speaks JSON lines, one request and one reply each
    (`{"op"…}` → `{"ok"…}`), 2 MB at most a line.
  - Ops:
    - `hello`;
    - `catalog`: the Ask Claude system prompt;
    - `get_graph`: the graph, `hand_made`, feature count, compile
      problem, bodies, and `last_build` (the plugin's
      `last_build_message`, set in `_on_built` / `_on_failed`);
    - `set_graph`: `assistant.check_graph`, then `apply_graph`, one
      `set_model3d`, so one Undo step. Card positions are kept as in
      the Nodes view;
    - `undo` / `redo`: `DesignApi`;
    - `screenshot` with view `3d`: `CadView.snapshot_png`. With
      `vtk_gl_widget` (a QOpenGLWidget) it uses `grabFramebuffer`,
      because VTK's `ReadPixels` outside Qt's paint gives "window is not
      ready" and a blank picture. The see-through background is painted
      on `app_bg`. With VTK's native widget it uses
      `vtkWindowToImageFilter`. View `nodes` grabs the widget. 1600 px
      at most.
  - An op name must be an identifier, so `_op_<name>` can't reach other
    methods.
- `start()` first tries to connect. When another controller of this user
  already listens, it leaves that socket alone, because removing it
  would cut Claude Code off. Otherwise it removes a socket left by a
  crash and listens.
- `LYEMNA_DESIGN_LINK=0` turns the link off. The tests set it: they make
  many plugins and must never touch a running controller's socket.
  Doing that once (before this guard) crashed the combined test run:
  the sockets of links left from earlier tests.
- `mcp_server.py` is plain Python with no package. It is the stdio MCP
  framing Claude Code needs: `initialize` (answers with the client's
  protocol version when it knows it), `tools/list`, `tools/call`,
  `ping`, and notifications (no reply).
  - Tools: `get_design_guide`, `get_part_graph`, `set_part_graph`,
    `screenshot` (MCP image content), `undo`, `redo`.
  - Each call is one socket round trip (60 s). When the controller isn't
    running, the tool says so as an `isError` result.
- The repo's `.mcp.json` registers it as `lyemna`
  (`python3 builtin_plugins/cad_kernel/mcp_server.py`). Claude Code
  asks once before using a project server.
- Tests in `tests/test_claude_assistant.py`:
  - `McpServerTest`: the MCP messages, with a stand-in controller;
  - `DesignLinkTest`: the ops on a `DesignFeed` part, and a real socket
    in a temporary runtime folder (mode, `hello` from the MCP client's
    own `ask_controller`, a second link refused).
- Checked on the Pi's screen: the `CadView` snapshot is an 800 × 600 PNG
  of the grid and gizmo on `app_bg`.

## Ask Claude (0.47.0)

The Nodes view's **Ask Claude…** bar (`node_view.AskClaudeBar`): the
operator describes a part or a change, and Claude (`claude-opus-5-5`)
answers with the whole node graph. The operator chose these three:
- inside this plugin;
- the operator's own API key, no Lyemna server;
- applied at once, one Undo step, no preview.

- `assistant.py` (no Qt):
  - The system prompt is the node catalog made from
    `design_nodes.CATALOG` (`catalog_text`), so a new node type needs
    no change here. It stays byte-for-byte the same, so it can be
    cached.
  - One tool, `set_graph({graph})`, with no forced `tool_choice`: Opus
    5.5 refuses forced tool use.
  - `check_graph` checks the graph as `DesignNodes.from_dict` does,
    then `problems()` and `compile_model3d`. A refusal goes back as an
    `is_error` tool result with the reason, at most `MAX_ROUNDS` (4)
    graphs per question. The last graph that checked out is the
    `Answer`.
  - `Conversation` keeps the messages while the plugin runs and only
    appends to them. Thinking blocks are given back as they came, and
    the current graph goes in each new question. A failed question is
    cut off whole (a `tool_use` without its result would break every
    later request). After `MAX_MESSAGES` (60) the conversation starts
    over.
- `assistant_worker.py`: one request per process, run as `python -I`
  with `--sdk <data>/claude-sdk`.
  - The request comes on stdin and the message (`to_dict()`) goes out
    on stdout as JSON.
  - The key is passed in `ANTHROPIC_API_KEY`, never in argv. Without a
    key the SDK finds its own credentials (`ant auth login`).
  - Request settings: `client.beta.messages.create`,
    `effort: medium`, `max_tokens` 16000, the system prompt with
    `cache_control`, and `fallbacks: "default"` with
    `server-side-fallback-2026-07-01`: a request that the safety checks
    decline is run again on the model they pick.
  - Errors are caught most specific first (auth, rate, bad request,
    status, connection) and come back as operator words with a `kind`.
- Why a process: the SDK and its dependencies (pydantic, httpx2…) are
  installed in the plugin's data folder (`install_sdk`: `pip --target`,
  `--require-hashes --no-deps --only-binary`,
  `requirements-claude.txt`, 16 wheels, 53 MB on the Pi). They must not
  be imported next to the app's own packages, and a hung request dies
  with its process (300 s).
- The key file is `<data>/claude_key`, mode 0600 (`mkstemp` + `fsync` +
  `os.replace`). `load_key` refuses a file that others can read, that
  isn't the user's, or that isn't a plain file.
- Threads: `CadKernelPlugin._run_assistant` runs install and ask on a
  daemon thread, one at a time (`assistant_busy`). Results come back on
  `events.assistantBusy / assistantAnswered / assistantFailed /
  assistantLine`, so the bar survives a theme rebuild.
- `NodesEditor.apply_answer`: the graph is swapped in through `_edit`,
  so it is one `set_model3d` and one Undo step. The cards of kept node
  ids stay where they were. When fewer than half are kept, the graph is
  laid out by flow (`set_graph` with no positions) and fitted. A part
  made with the 3D tools (`hand_made`) is refused.
- `ask_text(..., secret=True)`: the key is typed as dots.
- Tests: `tests/test_claude_assistant.py` uses a stand-in SDK in the
  data folder, so there is no network. Checked by hand: the real SDK
  2.18.0 against a local capture server (path `/v1/messages`, header
  `anthropic-beta: server-side-fallback-2026-07-01`, body as above, a
  7.7 kB system prompt), and the real pinned install on the Pi.
- Not checked yet: a real question to Claude (needs a key). Watch how
  many rounds a corner-holes plate takes, and whether `medium` effort is
  enough.

## Construction node and copies at points (0.51.0)

A Construction node (Add Sketch, icon `project.svg`) turns the shape
wired in into a guide (or adds a guide copy, offset if asked) and gives
out its points on a `points` wire; a Rectangle or Circle with that wire
in its `points` pin is drawn at every point. See
`docs/dev/node-graph.md`.

The Nodes view draws a node sketch's guides apart from its shapes:
`node_view.sketch_drawing` returns `(lines, fills, guides, dots)`; the
guides cut by `sketcher.dashed` into short marks (1/120 of the guides'
span, gaps 1.6 × that: dotted, as a finished sketch is seen in
perspective with no pixel scale) and the dots at `guide_points(…,
"all")`. `CadView.set_node_sketch(lines, fills, guides, dots)` draws
them in `CAD_CONSTRUCTION_COLOR` (lime, the points wire's colour; 2 px
lines, 9 px dots) over the blue shapes. Claude's prompt
(`assistant.system_prompt`) explains the node. Tests:
`tests/test_design_nodes.py::ConstructionNodesTest` (a plate with a
hole in each corner built in the real kernel: the guide is no hole).

## Shapes held on the origin, plain dimension texts, Design settings (0.52.0)

A shape drawn with a point on the sketch origin gets a coincident-to-
origin constraint at once (`Sketcher._add` → `sketch.origin_constraints`,
one per shape, appended without a solve: it is already true), as a CAD
program does when you snap to the origin. A rectangle's centre is a
derived ref, `[i, "m"]` (`constraints.DERIVED_POINTS`, `ref_names`,
`point` computes it from the corners): refs (`check_ref`, so constraints
and distance dimensions) take it, but `point_names` doesn't list it, so
it is never an end to join (`_joins`), snap to, drag or anchor. A centre
rectangle drawn from the origin therefore keeps its centre there and a
typed width / height grows it on both sides. Tests:
`SketchModelTest.test_shape_drawn_on_origin_held_there`.

Settings › Design › Viewport (`cnc_ui/design_view_config.py`, no Qt
widgets, QSettings group `design_view`, checked by `clean`; page
`cnc_ui/widgets/design_settings_page.py`): the panel look, the
dimensions' colour and text size, and the toolbar's place. The
config keeps names only (the colours are `theme.CAD_PANEL_LOOKS` and
`CAD_DIMENSION_COLORS`) and imports no theme, so it is never reloaded
and its weak listeners stay (as `camera_config`). `ViewPanel` loads it
and listens (`_on_design_view`): `sk.set_text_px` (the text's break in
the line, `_text_scale`), `CadView.set_design_look(color, px)`
(drops the cached plain dimension actors and texts; the values' chips
stay the theme's `PANEL_BG` in every look: a white chip washed the
coloured values out), `Sketcher.redraw`,
then `refresh`.

The look (`look.py`: `look_colors`, `restyle`, `apply_look`) covers
everything over the view: `CadView` applies it to itself and all its
children at start and on a save (the view bar, status, cursor label, the panels
added with `add_overlay`; the Orbit / Pan / Zoom column is kept, `keep=`,
as the machine view's; `set_status` applies it again to the line it
restyles), `CadDesignTools` (the corner buttons) to itself, and
`ViewPanel` at the end of each `refresh`, `DimensionPopup` in
`_build`, so rows made later take it too. Every widget's
stylesheet is rewritten from the one the code set (kept in the widget
property `lyemnaBaseStyle`, taken again when the code has set another
since), the theme's seven neutral colours swapped for the look's, rule
by rule. A rule whose background is a colour the look doesn't swap (the
accent, Play, Stop, a checked toggle) is left whole, so its white text
stays white. No widget is built twice for it, and "theme" is the
stylesheets as written. The toolbar's place: `CadDesignView` puts its
`_toolbar_box` (the ribbon, `set_toolbar`) after the view or at index 0
of its layout, and on a save (`_on_design_view`) moves only that layout
item; the toolbar isn't rebuilt, and the Nodes view still takes its
place while shown. Tests:
`SketcherFlowTest.test_design_viewport_settings`,
`tests/test_design_view_config.py`.

The dimension texts (`CadView._set_dim_labels`) are no longer bold and
take the dimension's own colour (`CAD_SKETCH_DIMENSION_COLOR`, or the
edit / selected / hover colour of their lines), so value and arrows read
as one. The value box lost its "Enter to apply · Esc to cancel" line.

## Node icons in the menus (0.51.1)

The Add submenus, the search results and the wire-drop list show each
node type's card icon (`NodesCanvas._type_icon`): `_type_icon_key` is
`node_icon_key` by type (the Browser's SVG from `_NODE_ICONS`, else the
category's glyph), drawn by `node_canvas.node_icon` in the colour of
the type's first output (first input when it has none), so a glyph
matches the wires it makes. The first menu's Add <category> entries
use `_category_icon` (`_CATEGORY_ICONS`: the SVG of what the category
makes, else the glyph) through `node_canvas.menu_icon` (text colour);
the shared entries (groups, note, arrange, fit) get theirs in
`NodeCanvas._fill_add_menu`, so the HAL graph has them too. Tests:
`NodesViewTest` (every entry has an icon).

## Fillet / Chamfer nodes and Numbers (0.45.0)

Sketch Fillet / Sketch Chamfer and Fillet / Chamfer nodes, edges by rule
or by number: see `docs/dev/node-graph.md`, "Why edges by rule". The 3D
view's **123** button (`CadView.set_numbers_visible`, under Reset; at
the icon size in Desktop) draws `vtkBillboardTextActor3D` chips
(12 px bold, `text_strong` edges, `accent` corners, on `panel_bg` at the
dimension chips' opacity), at most 400 of each: the part's edges
numbered per body (`_part_edge_numbers`, hidden bodies left out), or the
selected Fillet / Chamfer node's input edges, plus the selected sketch
node's corners (`set_node_numbers`). The Nodes view updates them on
selection and on `events.nodeEdgesChanged` (after each build). Browser
line of a rule feature: "Fillet · R2 mm · side edges" / "edges 1, 3".
`EdgeTool.edit` refuses a rule feature (changed in the Nodes view).

## Nodes view (0.27.0, experimental, branch `experimental-design-nodes`)

The part as a node graph: `design_nodes.py` (model and compile, no Qt)
and `node_view.py` (UI); the generic canvas and how the model works are
in `docs/dev/node-graph.md`.

- **Where it is saved**: the first entry of `model3d` is
  `{"type": "nodes", "graph": DesignNodes.to_dict(), "positions": {node:
  [x, y]}}`, the features it compiles to follow it. One
  `set_model3d` per edit: one Undo step, saved in the .lyd, the app
  unchanged. The worker's `check_model3d` skips the entry (`graph` must
  be an object); the Browser doesn't list it.
- **The graph owns its features, the 3D tools can add after them**
  (0.28.0). The entry's `count` is how many features after it the graph
  compiled to (`graph_span`; an entry without it, from 0.27.x, owns all
  of them). The 3D tools append features as usual (a sketch on a face of
  the node part keeps its plane, not the face, so it survives a
  recompile). `NodesEditor._save` uses `split_part`: the graph's old
  features are replaced by the new compile (or kept when it fails), the
  added ones are copied after them unchanged, and `count` is updated.
  `plugin.graph_feature(index)` (`from_graph`): the ribbon's
  `edit_feature` and the Browser's feature eye refuse a graph feature
  with a message (the next compile would write it again).
- **Browser rows the graph made** (0.29.0): `plugin.graph_node(index)`
  (`node_for_feature`: a graph feature is named after its node),
  `plugin.sketch_node(index)` (`sketch_node_for`: back along the sketch
  wires to the Sketch node), bodies by their feature's `body`. Such a
  row keeps its own icon and gets `icons/node.svg` in column 2
  (`_NODE_COLUMN`, moved between the name and the eye with
  `header.moveSection`, so the eye stays column 1) and the node in
  `_NODE_ROLE`; a tap on that icon or a double tap on the row calls
  `plugin.focus_node(name)`: `show_nodes(True)`, then
  `events.nodeFocusRequested` → `CadDesignView._on_node_focus` →
  `NodesEditor.focus_node` (`canvas.go_to`).
- **A graph with a problem** (0.54.0): `part_model3d` no longer keeps
  the last graph that compiled (a removed Chamfer stayed in the 3D view
  and the Browser while another node was unwired). It saves
  `design_nodes.working_model3d` (the lenient `_run`'s features: the
  failing node and the nodes after it left out) with the reason in red:
  "… (the part shows the nodes that work, without it and the nodes after
  it)". So the part always follows the graph as it is, and needs no
  Rebuild button. Merge Sketches and Combine Bodies with one wire pass
  it on (a merge being wired is no error).
- **The selected node's sketch in 3D** (0.29.0):
  `design_nodes.node_outputs` works the graph out leniently (a node that
  can't be worked out is skipped, with what comes after it; `_run`
  shared with `compile_model3d`, which stays strict), `sketch_of(doc,
  node)` is the sketch a node gives (Sketch, shapes) or takes
  (Extrude). `NodesEditor.show_sketch` on every selection and edit:
  `sketch_drawing` (lines via `sketcher.sketch_outlines`, fills via
  `sketch.fill_rings`) → `CadView.set_node_sketch(lines, fills)`
  (actors `node_sketch`, accent 2.5 px, and `node_sketch_fill`); cleared
  when the editor hides or Nodes goes off. A part with hand-made features and no graph (`hand_made`) is
  never changed by the Nodes view (its edits are refused with a
  message).
- **`NodesEditor`** (under the 3D view, in the toolbar's place, 0.27.1:
  `CadDesignView` has a vertical `QSplitter`, the view then the editor,
  made the first time it shows, 45 / 55 %, at least
  `_NODES_MIN_HEIGHT`; the toolbar is hidden while it shows, so the part
  each edit builds is in sight): canvas
  requests → `DesignNodes` edits → `_save` (`part_model3d`: the entry
  and `compile_model3d`; when compiling fails the entry is saved with the
  last features and the reason shows in the status line, so a graph can
  be wired over several edits). `designChanged` with a different graph
  entry (Undo, Redo, Open) reloads it. Positions are saved with the next
  edit, not on every drag (a drag would be an Undo step and a rebuild).
- **`DesignNodeCanvas(NodeCanvas)`**: `DESIGN_PORT_COLORS` (theme.py),
  families by category, glyphs by category, descriptions from the
  catalog, Add menus by category and search, wire-drop menu
  (`landing_port`: the first pin of the node of the wire's type and the
  needed direction), `check_value` for numbers (options and wired types
  checked by the model).
- **Switch**: `plugin.show_nodes(on)` / `events.nodesShown`, the
  checkable **Nodes** button in `CadDesignTools` (the corner, next to
  Export STEP…).
- **Node cards' icons** (0.30.0): `DesignNodeCanvas.node_icon_key`
  gives `file:<icons/x.svg>` (`_NODE_ICONS`: the tree's icon for what
  the node makes); `node_canvas.node_icon` draws a `file:` key in its
  own colours, a `glyph:` key as before (values, maths).
- **Cards, names and eyes** (0.31.0): `DesignNodeCanvas` sets the new
  `NodeCanvas` hooks `STATUS_DOT = False` (no title dot), `WIRE_LABELS =
  False` (no signal names on the wires), `RENAME_NODES = True` (a double
  tap on a title emits `actionRequested("rename_node", node)`) and
  `header_button(node)` (the eye icon in place of ≡, a tap emits
  `"header_button"`). `DesignNodes.labels` / `set_label` (≤ 40 plain
  characters; `node_graph.Node.label` is the card title) and `eyes` /
  `set_eye` (`EYE_DEFAULTS`: Extrude shown, Sketch / Rectangle / Circle
  not), saved as `"label"` / `"eye"` on a node. Compile: an extrude's
  `name` is its label, `"node"` its id (`node_for_feature` reads it; the
  body stays the id), `hidden` when its eye is off (suppressed). The
  sketch eyes: `node_sketch_drawing(doc, selected)` draws the eye-on
  sketches and the selected node's; `CadDesignView` draws the eye-on
  ones itself while the Nodes view is off (`draw_part_sketches`). The
  Browser's eye on a node's feature calls `plugin.set_node_eye` (one
  graph edit); body rows show the feature's name.
  `NodeCanvas.set_pin_marks({pin: text})`: an input's value in `accent`
  and a chip with the User Data control's name, outside the card left
  of the pin with a line to it (0.32.0; `_mark_rects`, `mark_at`); a
  double tap emits `"pin_mark"` → `plugin.show_user_data(pin)` →
  `events.userDataFocusRequested` → `CadModelPanel` shows the tab and
  `UserDataPanel.focus(pin)` (scrolled to, 2 px `accent` border). The
  card's icon sits 10 px in without the status dot. `NodesEditor.reload`
  fits the view only when it first shows nodes: a graph saved from
  elsewhere (User Data, Undo) keeps the zoom and place. Sketch rows in
  the Browser take their Sketch node's name (`node_label`). The
  orientation gizmo is `_GIZMO_PX` square whatever the view's size
  (`CadView._size_gizmo` on resize: VTK's viewport is a fraction).
- **User Data** (0.30.0): `user_data.py` (no Qt) and
  `user_data_panel.py`. Controls are saved in the graph entry
  (`"user_data": [{"pin", "kind", "label", ...}]`, at most 50):
  slider / stepper (`min`, `max`, `step`), number, checkbox (`off`,
  `on`), choice (an option's choices). `check_control` checks one
  against the graph (an input pin of a number / option, the kind fits
  its type, the range); `load_controls` drops a control whose node is
  gone. `part_model3d(..., user_data)` writes them; `NodesEditor` keeps
  `_controls`. Adding: `DesignNodeCanvas._pin_menu_entries` (the new
  `NodeCanvas` hook after Clear value) and `_wire_drop_entries` (a
  wire dragged from an input) show **Add to User Data › kind**, emitted
  as `actionRequested("user_data:<kind>", pin)`; `NodesEditor` asks the
  name (`ask_name`) and saves. The panel (`CadModelPanel` tabs Browser |
  User Data, `show_tab`) edits without the Nodes view:
  `node_view.edit_graph(plugin, change)` loads the graph, applies
  `change(doc, controls)`, compiles and saves (one Undo step). A slider
  sets on release, or `_SETTLE_MS` after a key / groove tap when not
  held (a tap on the groove used to set it at once: the rebuild deleted
  the slider under the finger and the drag stopped); values snap to
  multiples of the step within the range (`snap`). The cards are
  rebuilt only when the controls or what is wired change; a value
  change updates them in place (`_updaters`). A double tap on a value
  (`_ValueLabel`) types one (`_type_value`, checked by the input). The
  tabs are a `QTabWidget` (`TAB_STYLE`, as the HAL page's), the
  Browser's own title gone.
  **Use User Data** (0.36.0): a number input's pin and wire-drop menus
  list the number controls it can take as well
  (`ud.shared_controls`: not its own, not a wired input's, one per
  input; the canvas asks `NodesEditor` through
  `DesignNodeCanvas.user_data_sources`), emitted as
  `actionRequested("share:<control pin>", target)`. `ud.share_control`
  wires the value out of a node: a control on a node's input gets a
  Number node in front of it (its value, the control's name as label,
  every control of that input moved to `number.value`), placed 240 px
  left and 110 px up of that node; a control already on a Number's
  value just gets the new wire. Done on a copy of the graph, one Undo
  step. Why a Number and not one control for several pins: the value
  is then a wire in the graph, which an Add / Multiply can change on its
  way (an offset plane 2 mm above the extrude's end).
- Tests: `tests/test_design_nodes.py` (`NodesViewTest`,
  `NodesThen3DToolsTest`, `UserDataTest`), a real-kernel build of a
  part with its graph entry.

## Undo and Redo (0.26.0)

- Two histories, one pair of keys: `CadKernelPlugin.undo / redo /
  can_undo / can_redo` act on the sketch while `sketcher.state ==
  "sketching"`, else on the Design page's history.
- The design's: the app's `DesignApi.undo() / redo() / history()` and
  `historyChanged(can_undo, can_redo)` (new in the plugin API). They go
  through `DesignFeed.request_history` / `historyRequested` to the Design
  page's own `undo` / `redo` (its buttons are hidden behind the plugin
  panel in 3D), and the page sends its state with `DesignFeed.set_history`
  after every refresh.
- The sketch's (`Sketcher`): `_record_history` runs on every `changed`
  and compares the sketch (`to_dict`, deep copy) with the one last
  recorded; when it differs, the old one becomes an Undo step (at most
  `MAX_SKETCH_UNDO` = 100), and Redo is cleared. A drag only emits
  `changed` on release, so it is one step. Another `self.sketch` object
  (a new sketch, or a feature's opened to edit) starts a new history;
  leaving the sketch clears it. `_step` rebuilds the `sk.Sketch` from
  the saved dict (validated again), clears the selection and redraws.
- UI: Undo / Redo buttons (icon + text, 36 px, tooltips with the keys)
  in `CadModelPanel`'s header, enabled from `can_undo / can_redo` on
  every refresh and on `historyChanged`; `CadDesignView` has the
  shortcuts Ctrl+Z, Ctrl+Y, Ctrl+Shift+Z (WindowShortcut, so only while
  the 3D view shows). Fixed keys, not `QKeySequence.Undo / Redo`: those
  repeat Ctrl+Z / Ctrl+Y on some systems, and two shortcuts on one key
  fire neither. A focused text field (QLineEdit) takes the keys first.
- Tests: `test_undo_redo_through_the_api`,
  `test_design_page_steps_its_history_for_a_plugin`,
  `test_sketch_undo_redo`, `test_undo_buttons_follow_the_history`.

## Origin axes and picked planes (0.25.6)

- The axes at the origin are the plugin's own (`CadView._origin_axes`,
  no longer the machine view's `_build_origin_gizmo`): line shafts
  `_ORIGIN_AXIS_WIDTH` = 1.5 px, cone tips `_ORIGIN_TIP` = 0.1 of the
  axis with `_ORIGIN_CONE_RADIUS` 0.3, in AXIS_X/Y/Z_COLOR like the
  corner gizmo; not pickable.
- An origin plane hovered or selected is drawn in the view by
  `_show_pick` as a filled square (`_PICKED_PLANE_OPACITY` 0.3) with a
  `_PICKED_PLANE_BORDER` 2.5 px border, centred on the origin
  (`_origin_plane`: the gizmo's quadrant moved back half a side along the
  plane's two axes). Construction planes get the same fill.
- Colours (`_colour_planes`, for the gizmo, construction and origin
  plane actors): hover CAD_PLANE_HOVER_COLOR at 60 %, selected
  START_LINE_ORANGE at 60 %, else CAD_PLANE_COLOR. `set_selection` draws a
  selected plane orange (other picks stay ACCENT). In face mode (New
  Sketch) `_set_hover` also draws the hovered plane at the origin;
  `set_input_mode` clears it.

## Two sides in two colours (0.25.5)

Two Sides / Symmetric: `ExtrudeTool.side_blocks` gives each side as a
block (the profiles swept from the sketch: side 1 the way the extrude
goes by Distance, side 2 the other way by Distance 2, or Distance for
Symmetric; All: 1.5 x the part), drawn by `CadView.set_side_previews` in
CAD_SIDE_ONE_COLOR / CAD_SIDE_TWO_COLOR at CAD_SIDE_OPACITY, with a
polygon offset (-2, -4) so they show over the preview's own faces they
lie on. The single red cut block is then not drawn (`cut_preview` is one
side only). The panel's Distance / Distance 2 labels carry a dot per side
they set (`_side_label`, rich text). Test: `test_two_sides_in_two_colours`.

## Planes in the corner gizmo (0.25.2)

The orientation gizmo (bottom-left, `_build_orientation_gizmo`) is a
`vtkPropAssembly` of the axes and three squares (XY / XZ / YZ,
`_GIZMO_PLANE` = 0.7 of the axes, CAD_PLANE_COLOR at 60 %, a 1.5 px
border), viewport 0.16 x 0.24. `_pick` asks `_pick_gizmo` first: a cell
picker on the gizmo's own renderer (`vtkOrientationMarkerWidget.
GetRenderer`, VTK 9.2+), within its viewport, gives ("plane", name), so
New Sketch, Offset Plane, select and double tap take them; hover colours
them as the other planes. The big origin planes now show only on a new
empty part; with no gizmo renderer (an older VTK) the gizmo's squares are
hidden and the origin planes show while picking, as before. 0.25.3: with
the gizmo, the origin planes are not picked at all (`_pick` leaves them
out): drawn only; the Browser's XY / XZ / YZ still select a plane.
0.25.4: with the gizmo they are not drawn either (`_show_planes`), not even
on a new empty part; only an older VTK (no gizmo renderer) shows them. Checked in a
VTK off-screen window: a tap on each square's visible part names it.
0.32.1: `GetRenderer` is not in every VTK build: Debian's VTK 9.3 (the
Pi) has none, so the gizmo's planes were hidden there and nothing showed
where to pick a plane. `CadView._marker_renderer` now falls back to the
render window's renderer that holds the widget's marker (the widget
adds it there when enabled); checked with VTK 9.3 off-screen (renderer
found, all three squares picked).

## Spline, Project, origin, construction planes, drag arrow, per-body eyes (0.25.0)

- **Spline** (`sketch.py`): entity `{"kind": "spline", "pts": [[u, v],
  ...], "closed"?}` (2..`MAX_SPLINE_POINTS` = 64 fit points, apart;
  closed needs 3). `spline_beziers` makes one cubic Bezier per gap: a
  chord-length Hermite curve (each point's direction = (next - previous)
  / (the two chords); open ends along their chord; control points a
  third of the chord along them). Profiles carry the pieces as `"B"`
  segments; the worker builds the same `Geom_BezierCurve`s, so the
  drawing is the part (checked: a closed spline's kernel volume is its
  finely sampled area x height to 1e-4). Points: `constraints.point_names`
  (f0, f1, ...) everywhere POINTS was indexed by kind; the solver packs
  their coordinates (`_pack`, anchors); no curve constraints on a spline
  (`CURVES["spline"] = ()`). Trim cuts other shapes where they cross a
  spline (its `_pieces` are short segments) but not the spline itself;
  Offset and Dimension refuse it with a reason; Mirror / patterns move
  its points. Tool: clicks add points; the first again closes it, the
  last twice ends it open; a tool change or Finish Sketch keeps a started
  one (`_finish_spline`).
- **Project** (`sketch_ops.project_curves`, `curve_entity`, `project`;
  tool `project`): the saved part's edges (`CadView.model_edges`) and the
  other features' sketches (`sketcher.sketch_outlines`) seen on the plane
  (`to_plane`; an edge along the normal is dropped), worked out once per
  sketch (`_projectable`). A tap takes the nearest; it becomes a line
  (straight within 1 µm), a circle / arc (round within 1 µm about the
  circle through its first, third and middle points) or a spline (24
  points along it), held by an entity Fix. 0.25.1: curves are cut at
  corners (`split_corners`, a turn over 35° between two samples: a
  rectangle's outline gives four sides); `projected_loops` joins curves
  end to end into closed loops; `pick_projected` takes the edge within
  reach, else the smallest loop around the tap (a whole rectangle or a
  face's outline), so a tap inside a rectangle no longer takes the
  circle round it.
- **Origin point**: `Sketch.origin` = the world origin in the plane
  (`to_plane`); drawn always (`set_sketch_drawing(origin=...)`,
  CAD_PLANE_COLOR, 10 px), snapped to, and picked by Coincident
  (`constraint_pick` -> ("origin", None) when nearer than any point) ->
  `{"kind": "coincident", "a": ref, "origin": [u, v]}` (solved as a fixed
  place; no anchor).
- **Construction planes** (`plane_tool.py`, Model toolbar Construct ›
  Offset Plane): model3d `{"type": "plane", "name", "origin", "normal",
  "ref": {label, origin, normal}, "distance", "hidden"?}`; the worker
  checks and skips it. The reference is picked in the view
  (`ViewPanel._on_selection` -> `PlaneTool.pick`): an origin plane (the
  view shows them: `set_planes_wanted`), a flat face or another plane.
  Planes are named `C<index>` in the view (`set_construction_planes`, from
  the Browser) and picked as ("plane", "C3") like the origin planes, so
  New Sketch, a double tap and To Object take them (`named_plane`). The
  Browser lists them under Construction (eye = `hidden`, through
  `set_suppressed`: saved, one Undo), not under Features.
- **Drag arrow** (`CadView.set_drag_arrow(key, base, direction, value,
  length)`, `arrowMoved(key, value)`): a MACHINE_BOUNDS_COLOR shaft and cone (0.25.3; orange before) from base
  + value x direction. In select mode a press within 22 px of it on
  screen takes the drag (VTK doesn't orbit); the value is the point of
  the arrow's line nearest the mouse ray (`_arrow_param`), less the grab
  offset, to 0.1 mm. Extrude (key "extrude": from the profiles' middle,
  the way it goes, Distance extent only; `ExtrudeTool.drag_distance`,
  at least 0.01) and Offset Plane (key "plane").
  0.33.0: several arrows at once (`_arrows`, key -> arrow; `_arrow` is
  the first, for "any arrow shown"), each with a `color` (default
  MACHINE_BOUNDS_COLOR; hot: CAD_SKETCH_SELECTED_COLOR, or the colour
  `lighter(125)`), actors `drag_arrow:<key>` / `drag_arrow_head:<key>`;
  `set_drag_arrow(key)` with no base removes that one, `None` all; the
  press takes the nearest arrow within the grab distance
  (`_arrow_hit` returns its key, `_arrow_drag` is (key, offset)).
  Extrude's Two Sides / Symmetric add key "extrude2"
  (`ExtrudeTool.arrow2`): same base, the other way, CAD_SIDE_TWO_COLOR,
  value Distance 2 (Symmetric: Distance); `drag_distance2` sets
  Distance 2, or Distance for Symmetric (then both arrows are drawn
  again, as `drag_distance` does for Symmetric).
  0.34.0: a drag no longer asks the kernel for a draft on every move:
  `drag_distance` / `drag_distance2` keep `_drag_from` (the value the
  draft was built with) and call `_update_draft(build=False)` (blocks
  and arrows only); the view's `arrowReleased(key)` →
  `ViewPanel._on_arrow_released` → `ExtrudeTool.end_drag` builds it
  (any other `_update_draft` clears `_drag_from` too). One Side, not a
  cut, Distance extent: `side_blocks` gives only the change while
  dragged, from `_drag_from` to the arrow: CAD_SIDE_ONE_COLOR when
  longer, CAD_EXTRUDE_REMOVE_COLOR (light grey) when shorter, and
  nothing when not dragged (the draft part is drawn solid; 0.33.0 laid a
  see-through block over all of it). Two Sides / Symmetric keep their
  full side blocks.
  0.34.1: Two Sides / Symmetric too (their full blocks over the solid
  draft blended with its faces into odd blue / grey patches, and the
  grid showed through): `_drag_from` is (Distance, Distance 2) at the
  drag's start (`_built`); each side's change while dragged, in the
  side's colour when longer, CAD_EXTRUDE_REMOVE_COLOR when shorter;
  nothing when not dragged. Only a two-sides cut keeps the whole side
  blocks (they show removed material, not laid over the part).
  0.34.2: the arrows are in `_arrow_layer`, a renderer on layer 1
  sharing the main camera (`_make_arrow_layer`; its depth is cleared,
  so they draw over the part): side 2's arrow starts inside the body
  under the sketch and was hidden by it. `_set_actor(key, actor,
  renderer)` keeps each key in one renderer. (`_overlay` is the
  floating panel, not this.)
  0.35.0: the new extrude's own material solid in its sides' colours
  over the white part (Join / New Body; not Intersect, whose result is
  only part of the extrude): `side_blocks` gives each side's block as
  built (`_drag_from` while dragged, else the values) with a 6th item,
  opacity 1.0, then the drag's see-through changes (5 items, default
  CAD_SIDE_OPACITY). `CadView.set_side_previews` draws opacity 1 blocks
  lit as the part (ambient 0.25, diffuse 0.75, specular 0.15), with
  their feature edges (30°, CAD_EDGE_COLOR, line offset -4 / -8, since
  the part's edges are under the block), polygon offset -2 / -4; the
  see-through ones at -3 / -6 so they lie on the solid ones; any number
  of blocks (`side_block:<i>`, `side_edges:<i>`, `_side_keys`). A block
  inside an old body is hidden by it (no new material shows there).
  0.35.1: the solid blocks in CAD_SIDE_ONE_SOLID_COLOR (#70add5) /
  CAD_SIDE_TWO_SOLID_COLOR (#c4ac8a) (the web app's steel blue and tan;
  the bright CAD_SIDE_*_COLOR stay for the arrows, dots and the
  see-through growth); a drag shorter is solid CAD_EXTRUDE_REMOVE_COLOR
  (#949bab, opacity 1, 7th item edges False: no line where it meets the
  side's colour). Block i's polygon offset is (-2 - i, -4 - 2i), so each
  is drawn over the ones before it; outlines at line offset -8 / -16.
  0.35.2: a drag shorter no longer draws grey (it showed grey, then the
  old draft's white after release until the rebuild): the solid block
  is min(built, arrow) long, so what goes is the draft's white all
  along; CAD_EXTRUDE_REMOVE_COLOR is gone. Speed: a drag emits
  `ExtrudeTool.dragged`, not `changed`, so the panel only sets its
  Distance / Distance 2 spin boxes (`ViewPanel._on_extrude_dragged`,
  signals blocked) instead of making the whole form again per move;
  `changed` once on release (`end_drag`). `set_cut_preview`,
  `set_side_previews`, `set_drag_arrow` and `_draw_arrow` render with
  `_render_soon` (one render per event-loop turn, not three per
  move).
- **Bodies per face / edge**: the worker adds `body` to each face and
  `mesh.edge_bodies` (the compound holds the bodies in order, so faces
  come body by body; edges are listed per body); `client.decode_bodies`
  checks them; `CadView.set_bodies` / `set_hidden_bodies` draw only the
  shown bodies (`_visible_part`, `_shown_cells` maps picked cells back to
  faces; hidden edges are not pickable). The Browser keeps hidden bodies
  by name.
- **Readability**: dimensions are CAD_SKETCH_DIMENSION_COLOR (violet)
  with their values on a PANEL_BG chip (white vanished over the light
  part); the cut block is CAD_CUT_PREVIEW_COLOR red at 0.5, shown for two
  sides / symmetric too (`cut_preview` returns a start offset); the
  panel's drop-downs have a bordered list with visible hover and
  selection (`_combo_style`: a QStyledItemDelegate, so ::item rules
  apply). Browser icons: body, origin, plane.
- Tests: `test_closed_spline_extrudes_as_drawn`, `test_spline_tool`,
  `test_spline_points_and_constraints`, `test_project_tool`,
  `test_coincident_to_the_origin`, `test_offset_plane`, `test_drag_arrow`
  (a fake top-view renderer), `test_one_body_hidden`, body tags in
  `test_operations_directions_and_extents`.

## Extrude options, bodies, sketch Chamfer, New Sketch planes (0.24.0)

- **Feature** (`sketch.extrude_feature`, read back by
  `sketch.extrude_options`): `mode` new / join / cut / intersect,
  `direction` one / two / symmetric, `extent` distance / to / all,
  `distance`, `distance2` (two sides), `to` {origin, normal} (a flat
  face's plane or an origin plane, stored as geometry: face numbers
  change with every build), `name`, `body` (new body only), `flip`.
  `through` is still written (extent all) for older readers; a feature
  without `extent` reads Through all (a cut) as all. Names are checked
  (`clean_name`: up to 60 characters, no control characters), again in
  the worker (`_check_name`).
- **Bodies** (worker `build_bodies`): a list of [name, solid]. The 2D
  plate is Body1; an empty start has none. New body appends one (named
  `body` or BodyN, counted, never reused); join fuses the tool with
  every body it touches (`_touch`: boxes, then distance 0, or one inside
  the other) into the first of them, or makes a new body when it touches
  none (the first join of an empty part); cut cuts every touching body
  (bodies left empty go); intersect keeps each body's common part
  (refused when nothing is left). Fillet / chamfer edges are matched per
  body (`match_edges`), each body rounded on its own. The mesh, edges,
  volume and STEP use one shape: the body, or a compound (`compound`).
  The reply's `bodies` [{name, volume_mm3}] fills the Browser
  (`plugin._body_names` checks it).
- **Span** (`_extent`): [a, b] along side x normal, side = outward for
  new / join, inward for cut / intersect, `flip` turns it. One side:
  [0 or -1 (a cut starts 1 mm behind the face), distance]; all: to the
  bodies' far extent along that way (`_reach`, the 8 corners of each
  body's box) plus 1 mm for cut / intersect only (material added stops
  at the part); to: a long prism cut by the half-space bounded by the
  target plane on the sketch's side (`_up_to`, BRepPrimAPI_MakeHalfSpace;
  a slanted face works; refused when the plane is behind the sketch or
  through it). Two sides: [-distance2, distance]; symmetric: [-d, d];
  with all, each side to the part's extent. To Object is one side only.
- **Bezier segments** ("B", p0, c1, c2, p3) are accepted by the worker
  (`_check_loops`, `prism_on` with `Geom_BezierCurve` from
  `OCP.collections.Array1_gp_Pnt`: this OCP has no `TColgp_Array1OfPnt`),
  ready for the sketch Spline.
- **Panel** (`sketch_panel._fill_extrude`): Name / Direction / Extent
  Type / Distance / Distance 2 / Object / Operation as a grid of label +
  field (QComboBox `COMBO_STYLE`, QLineEdit `_LINE_FIELD`); Reverse
  Direction; Body Name for New Body. Names are set on editingFinished;
  the drop-downs refresh the form (fields come and go). To Object: the
  next tap in the view (`ViewPanel._on_selection` ->
  `ExtrudeTool.pick_target`) is the target, not a selection. OK without a
  name names it ExtrudeN.
- **Cut preview** (light red block): one side only, distance or all
  (1.5 x the part's size); none for To Object, Two Sides, Symmetric (the
  preview build shows the result).
- **Sketch Chamfer** (`sketch_ops.chamfer`, tool `sketch_chamfer`, the
  panel's Distance `op_values["chamfer"]`): two lines meeting at the
  tapped corner (a rectangle's corner explodes it to lines first, as for
  Fillet) are shortened by the distance and joined by a line, held by
  two coincident constraints. `sketcher.CORNER_TOOLS` are the tools a tap
  applies at once.
- **New Sketch** (`Sketcher.choose_plane`, `set_plane_offset`,
  `_offset_plane`): XY / XZ / YZ buttons and an Offset (mm) applied to the
  plane or face picked next (reset by each New Sketch). The view's origin
  planes are scaled to the origin axes (`CadView._set_plane_scale`,
  actor scale, the highlight too) and show while picking even with the
  Origin eye off.
- Tests: `ExtrudeKernelTest.test_operations_directions_and_extents`
  (volumes by hand for each option, body names, the old format),
  `SketchOpsTest.test_chamfer_a_corner`.

## Grid that follows the zoom, back edges hidden (0.23.1)

- The part's back edges showed through its faces when zoomed out. Cause
  (reproduced offscreen): the fixed grid counted for the camera's near
  and far planes, so the near plane sat close to the eye (far / 1000)
  and depth precision at the part dropped; the edges' line offset (VTK's
  default -4 depth units) then reached millimetres. Now the grid
  actors have `UseBoundsOff()`: the near and far planes come from the
  part, and `_reach_grid` (on `ResetCameraClippingRangeEvent`) only
  moves the far plane out to the grid (`distance + 2 × half`), and the
  near one in to 0.9 × the nearest ground the view shows (`grid_near`:
  the rays through the view's corners and bottom edge on the grid's
  plane), so the grid in front of a small or empty part isn't cut off
  (it was, 0.23.1). In the
  repro: 0 leaking pixels at every distance, perspective and parallel
  (it was 42-332).
- `_build_grid` builds the grid round the focal point (snapped to a
  major line) from `_grid_layout()`: cell `grid_cell(view width / 24)`
  (1, 2, 5 × 10^n), half size 3 view widths; `_on_camera_moved` (the
  camera's `ModifiedEvent`) builds it again only when that layout
  changes (zoom, pan), not on an orbit.
- Constraint badges: 1.0 px (selected 1.6, hover 1.4). 0.23.2:
  `constraint_marks` skips a constraint whose shapes are all smaller
  than `BADGE_MIN_SHAPE` (6) badge half widths (`shape_size`); the badge
  size is in pixels, so zoomed out they no longer bury the sketch, and
  `constraint_at` (taps) skips them too.

## Modify and Pattern tools (0.23.0)

- Geometry in `sketch_ops.py` (no Qt). `moved(entity, f, flips)` maps an
  entity through a rigid move (arcs from their mapped ends; a mirror
  swaps them); a rectangle that ends up turned becomes four lines.
  `mirrored`, `circular` (360°: count steps of 360/count; less: the
  angle over count - 1) and `rectangular` return copies only (no
  constraints carried, level / plumb lines get theirs from `add`).
- `offset`: circles and rectangles directly; lines and arcs grouped into
  chains (`_chains`, ends within `_JOIN`; a closed loop's outside from
  its signed area), each piece moved left by the side (an arc run
  forward, counterclockwise, has its centre on the left: r - side), then
  consecutive offset lines re-met (`_meet`); tangent line-arc joints meet
  by themselves, others are left as they are.
- `fillet(sketch, point, radius, reach)`: the two line ends meeting
  nearest the tap (a rectangle there is exploded first,
  `_explode_rect`), tangent length `r / tan(half angle)`, centre on the
  bisector at `r / sin(half angle)`, the short arc. The lines'
  dimensions and the constraints on the corner's ends go; coincident and
  tangent constraints are added (already met: no solve).
- Corners (plugin 0.39.0): `corners(sketch)` lists every corner a
  fillet / chamfer can take (two non-construction line ends meeting at an
  angle within `_JOIN`, and each rectangle's four) with a shape key
  (`("lines", union-find root)` for a chain of joined lines,
  `("rect", i)`); `corner_group(sketch, point, reach, mode)` gives the
  points one tap takes (`auto`, the default and the only one the panel
  uses: the nearest corner within reach, else the shape of the line
  under the pointer; `corner`, `shape`: the tapped corner's or line's
  shape, `all`); `corners_in_box(sketch, start, end)` the corners a box
  takes (window: inside; crossing: also each touched shape's corners,
  via `sk.entities_in_box` and `_entity_shape`); `round_corners(sketch, points, size, kind)` rounds them
  in order on a copy (reach `2 * _JOIN`: the points are exact) and
  returns it, or raises "Corner n: ..." (all or none). At most
  `MAX_CORNERS` = 100.
- Sketcher: `op["corners"]` (points), `corner_mode` (`CORNER_MODES`,
  "auto" by default; the panel has no mode buttons since 0.40.0),
  `_corner_hover` (drawn as hover points, set on mouse move);
  `_take_corners` adds / drops as the 3D edge tool does; a press with
  nothing under it starts `_box` (as Select's), `_box_corners` lights
  what it would take, `_end_box` → `_end_corner_box` adds them; `apply_op` → `_apply_corners` puts the result's
  entities, dims and cons into the same `Sketch` (its history follows,
  one Undo step). `_op_drawing` draws the picks as selected points and
  the changed / new entities of the result as the preview. Panel:
  `ViewPanel._fill_corners` (as `_fill_edges`; Enter in the view or the
  field applies).
- Picked list (0.44.0), `ViewPanel._picked_list(key, word, rows,
  clear_slot)` for the corners and the 3D edges: a heading button
  "▸ / ▾  N WORDS" (a flat QPushButton: a QToolButton ignores
  `text-align: left`) with Clear; closed by default, so a long pick
  doesn't push the size and OK out of sight. `_picks_open[key]` and
  `_picks_scroll[key]` live on the panel, so a refill (every pick or ✕)
  keeps the list open and scrolled where it was (the scroll bar's
  `rangeChanged` restores it). Open: rows of `_PICK_ROW_HEIGHT` 28 px in
  a QScrollArea `_PICK_LIST_ROWS` = 5 rows high, the ✕ 24 × 24 (small on
  purpose, asked for: the list is opened on purpose and its rows stay
  short; Clear and the heading keep 34 px).
- Sketcher: `OP_TOOLS`, `op` (`objects`, `pick`, `line`, `centre`) and
  `op_values`; `set_tool` carries the Select selection over; `_op_tap`,
  `set_op_pick`, `set_op_value` (redraws the preview, doesn't rebuild the
  panel so typing goes on), `op_result`, `apply_op`, `clear_op`;
  `_op_drawing` adds the picks and the preview to the sketch drawing.
  Esc drops the picks, then leaves the tool.

## Line, rectangle, circle and X-Line modes (0.22.0)

- `Sketcher.line_mode` (`LINE_MODES`: line, midpoint), `rect_mode`,
  `circle_mode` (`CIRCLE_MODES`: centre, 2point, 3point; 3 points use
  `three_point_circle`, sharing `_circumcentre` with the arc) and
  `xline_mode` (`XLINE_MODES`), each set through `_set_mode` (the shape
  in progress goes, the hint follows: `_LINE_HINTS`, `_RECT_HINTS`, ...).
  The panel draws every tool's modes with `_icon_toggles`.
- X-Line (`TOOLS`, ribbon `_SKETCH_TOOLS`): a construction `line`
  entity, not an infinite one (no new entity kind for the solver, trim
  and profiles), `_xline(p, d)` long: 2 × `plugin.part_size()` each way,
  at least 100 mm, at most 4e4 (inside `check_entity`'s 1e5). Horizontal
  and vertical get their constraint from `level_constraints`; parallel
  and perpendicular pick a straight curve first (`nearest_curve`,
  `cs.is_straight`, kept in `_xline_ref`) and add that constraint.
- Not done: the 2- and 3-tangent circles, X-Line at an angle / bisector
  / tangent, and segment / ray / infinite line types.

## Arc modes (0.21.0)

- `Sketcher.arc_mode` in `ARC_MODES` ("3point" default, "centre",
  "tangent"), set by `set_arc_mode` (the panel's `_icon_toggles`, each
  button's accessible name its mode's name).
- `three_point_arc(a, b, m)`: the circle through the three points, swept
  counterclockwise from a to b when that passes m, else from b to a.
- `tangent_arc(a, direction, b)`: the centre on the normal at a,
  `s = |b - a|² / (2 n·(b - a))` (signed: left or right of the
  direction); left turns counterclockwise from a, right is kept as the
  counterclockwise arc from b to a. `_tangent_start` finds the line or
  arc end within the snap reach (the first shape's at a corner) and
  `_leaving` its direction away from the shape; `_join_tangent` adds a
  coincident and a tangent constraint (already met: nothing moves).

## Trim (0.20.0)

- Geometry in `sketch.py` (no Qt): each entity splits into pieces
  (`_pieces`: a line, a rectangle's four sides, a circle, an arc), each a
  tuple with a parameter t (0..1 on a segment, degrees on a circle / from
  a0 on an arc). `_meet` gives the crossings (segment-segment,
  segment-circle, circle-circle, then kept to both pieces' extents).
- `trim_target(sketch, point, reach)`: the nearest piece and the
  crossings either side of the tap (`lo` / `hi`, each `(t, cutter,
  cutter part, point)` or None for the piece's own end). A circle needs
  two crossings, else it goes whole. `trim_polyline` draws what goes.
- `trim(sketch, target)`: the entity is removed (its dimensions and
  constraints with it, `Sketch.remove`) and what stays is appended: a
  rectangle as four lines (one of them cut), a circle as one arc, a line
  or arc as up to two. Each cut end gets a coincident constraint with
  the cutter (two-point when the cutter has a point there, else "on" its
  curve); new pieces whose ends meet are joined two-point. Nothing is
  solved: the geometry is where it was, so the constraints hold.
- `stroke_targets(sketch, stroke, seen)`: the pieces a drag crosses; the
  sketcher asks only about the stroke's new segments (`_stroke_hits`), so
  a long drag stays smooth (200 pieces: ~0.9 s at once, a few ms per
  move). On release the crossings are trimmed in order, each found again
  (`trim_target` with `_JOIN` reach) after the one before goes.
- `open_ends(sketch)`: line / arc ends (not construction) with no other
  shape's outline within `_JOIN`; the sketcher caches them per
  `repr(entities)` and draws rings.
- Fixed on the way: `constraints.same_constraint` raised NameError for a
  point-on-curve coincident (`c[k]` for `c["on"]`).

## Esc to Select, one shape to construction (0.19.2)

- `Sketcher.escape()` in a drawing tool: the first Esc drops the shape
  in progress (the tool stays); with nothing in progress it calls
  `set_tool("select")` (the ribbon checks Select on `changed`). With
  Select it clears the selection, else returns False.
- Select has no help text: its hint is "" and the panel's label went.
- One selected shape gets the Normal | Construction toggle a box
  selection has (`set_selected_construction`). X (`toggle_construction`)
  flips the selected shapes' line type when there are any, otherwise
  construction mode for new shapes.

## Sketch panel, select mode, Browser (0.11.0)

- **Sketch panel** (`sketch_panel.ViewPanel`): a frame over the 3D view's
  top-right corner (`CadView.add_overlay`, placed in `_place_overlays`;
  `place_overlay()` after its size changes). Rebuilt on
  `Sketcher.changed` and `CadView.selectionChanged`. Sketching: name
  (`Sketcher.sketch_name()`, numbered as the Browser), shape count, the
  tool, rectangle mode (`Sketcher.RECT_MODES`: corner / centre / 3point),
  line type, Dimensions / Points / Snap / Construction mode (X) boxes,
  snap grid, Undo Last, the last entity's fields (moved from the right
  column's SKETCH card, removed), Finish Sketch, Cancel, Look At
  (`CadView.look_at_sketch`). Picking: a hint and Cancel. Selecting: the
  selection's info and New Sketch Here. Hidden otherwise; ^ folds it.
- **Construction geometry**: an entity's optional `construction: true`
  (`check_entity` requires a bool). `Sketch.profiles()` skips it, so no
  loop, fill or extrude uses it; it still snaps and takes dimensions.
  Drawn in `TEXT_MUTED` (`set_sketch_drawing(..., construction, points)`).
  X in the view (`constructionKeyPressed`, key press on the VTK widget
  while sketching, no Ctrl / Alt) toggles `Sketcher.construction`.
- **Rectangle modes**: centre = the corner mirrored through the centre (a
  `rect`); 3 points = side a-b at any angle, the height is c's distance
  from it (`_three_point_rect`), added as four `line`s (they chain into
  one closed loop); c on the side's line is refused.
- **Display / snap**: `show_dims` (no dimension graphics), `show_points`
  (`_entity_points`: ends, corners, centres as dots, `_point_actor`),
  `snap_on` (off: the raw point, no key points, no grid).
- **Finish Sketch from either panel**: the sketch becomes
  `Sketcher.finished` and waits; Extrude on the toolbar uses it (0.13.0:
  `readyToExtrude` and the card opening by itself are gone).
- **Select mode** (`CadView`, input mode None): `pick_any` = a point
  (`pick_point`: the edges' ends, `_vertices`, within 12 px, not hidden
  by the part) before an edge (`pick_edge`) before a face or a visible
  origin plane (`_pick`). Hover draws `hover_*` actors
  (`CAD_PLANE_HOVER_COLOR`), a tap sets the selection (`sel_*`, `ACCENT`;
  a face as its own triangles, `_face_actor`) and emits
  `selectionChanged`; a tap on nothing clears it; a drag still orbits.
  Any tool (`set_input_mode` not None) clears it. `Sketcher.escape()`
  clears it when idle; `new_sketch()` on a selected plane or flat face
  sketches on it at once.
- **Browser** (`browser.Browser`, top of `CadModelPanel`): a
  `QTreeWidget`, rebuilt on `Sketcher.changed` and `designChanged`:
  part name > Origin (XY, XZ, YZ) [eye], Bodies > Body1 [eye], Sketches
  [eye] > SketchN [eye] (`sketch_features(model3d)`: the extrudes with a
  sketch, in order), the one being drawn or edited green and
  "(editing)", Features > Extrude1 / Fillet1 / Chamfer1 (numbered per
  type, tooltip `describe`; double tap: `CadModelPanel.edit_feature`,
  passed as `on_edit`). A sketch's eye draws its entities
  (`sketcher.sketch_outlines`) with `CadView.set_shown_sketches`
  (`TEXT_MUTED`, 1.5 px); hidden at first, the folder's eye toggles all. Eye icons
  (`icons/eye.svg`, `eye_off.svg`) in column 1: a tap toggles
  `CadView.set_origin_visible` / `set_body_visible`. Tap a plane: select
  it (idle); double tap a sketch: `Sketcher.edit_sketch`. The plugin's
  `design_view()` gives the current CadView.

Tests (`tests/test_cad_kernel_plugin.py`): construction, rectangle modes,
display and snap options, Finish from either panel, selection with Esc
and New Sketch Here, the panel's states, the Browser.

## The finished sketch stays in view (0.12.1)

`Sketcher._show_finished()` draws `finished` (the sketch waiting for
Extrude) through `CadView.set_finished_sketch(lines, guides, fills)`:
`accent` lines, `text_muted` construction, the blue fill of its closed
profiles. Called on leaving a sketch, starting one (cleared: the live
drawing replaces it), after Extrude (cleared) and when a view attaches.

## No 2D | 3D, panel on the right edge, Select in a sketch (0.12.0)

- With a plugin's design view, `main_window._attach_design_plugin` shows
  it at once (`design_area.set_show_3d(True)`); `DesignPanel.set_3d_available`
  no longer shows the 2D | 3D switch, and `CadModelPanel` has none, nor
  Cancel / Finish Sketch in its header (they are in the floating panel).
  The plugin stopping still goes back to the 2D designer (`remove_view`).
- The floating panel sits on the view's right edge, centred vertically
  (at least 48 px down), so it leaves the top-right corner to Export STEP.
- **Select** tool (`TOOLS[0]`, `icons/select.svg`): a press picks a point
  (`Sketch.nearest_point`, a `[entity, name]` ref) and starts a drag, or
  else an outline (`nearest_entity`). The view's `planeReleased` ends the
  drag. A move replaces the entity with `sketch.moved_point(entity, name,
  p)` through `Sketch.replace` (the dimensions re-solve; refused, the
  shape stays). The selected entity is drawn in the rubber band's colour,
  a selected point as a snap cross; `last_index` follows the selection,
  so the panel's fields edit it ("Selected …" with Delete,
  `Sketcher.delete_selected` -> `Sketch.remove`, which drops the entity's
  dimensions and renumbers the others, `_renumber`). Esc clears it.

## Dimensions, sketch fill, editing features

**Dimension tool** (Sketch toolbar › Constrain): driving dimensions.
- Kinds (`constraints.py`): `length` (line), `width` / `height`
  (rectangle), `diameter` (circle), `radius` (arc), `distance` between
  two entity points (`[entity, name]`: line p1 / p2, rectangle corners
  c0..c3, circle / arc centre c, arc ends p1 / p2), aligned, horizontal or
  vertical. Saved in the sketch (`Sketch.dims`) and in the extrude feature
  (`"dims"`, next to `"sketch"`) so Edit Sketch brings them back. The
  worker ignores both; the app's `check_model3d` only checks they are
  plain JSON.
- Taps (`Sketcher._dimension_tap`, unsnapped, 12 px reach): a dimension's
  text → change / delete it; a point → first point, a second point → a
  distance (horizontal / vertical when they already line up, else
  aligned); a shape's outline → its size (`sketch.dimension_for`). The
  Dimension card shows the measured value; OK applies it.
- **Solver** (`constraints.solve`): the parameters are every entity's
  numbers (arc angles in radians, weighted r² so they count like mm);
  the residuals are the dimensions plus what the drawing implies at that
  moment: points that coincide (within 0.1 µm) stay together, horizontal
  and vertical lines stay so. Gauss-Newton with the minimum weighted
  step (`lstsq`), so the drawing moves as little as possible; the
  dimension's first point (`anchors`) weighs 1e8 and stays put. Width /
  height / axis distances keep the sign they were drawn with. Finite
  difference Jacobian, only over the entities each residual reads.
  Stops at 1e-9 mm or 60 iterations; not met within 1e-5 →
  `ConstraintError` ("can't all be true at once"), and `Sketch._apply`
  keeps the sketch as it was. A 4-line box solves in ~20 ms on the Pi.
- Every change goes through it: a new dimension, a changed one, a value
  typed for the last entity (`Sketch.replace`). Undo Last drops the
  dimensions on the removed entity.
- Drawing (`sketch.dimension_graphics`): extension lines and a dimension
  line `gap` × 3 out (gap = 6 px at the current zoom), on the outside of
  the drawing (away from its middle); Ø / R as a leader at 45° / through
  the arc's middle. Text as `vtkBillboardTextActor3D` (faces the screen,
  15 px, bold, `TEXT_STRONG`; the one on the card `START_LINE_ORANGE`).
  The view emits `sketchZoomChanged` (camera observer + 60 ms timer, a
  change over 2 %, and on resize) so the sketcher redraws them at the new
  zoom.

**Sketch fill**: `sketch.fill_rings` gives the closed profiles as fine
polygons (arcs every 6°, circles 72 sides), outer rings counterclockwise
and holes clockwise; the view triangulates them with
`vtkContourTriangulator` (which leaves the holes open) in
`CAD_SKETCH_FILL_COLOR` at `CAD_SKETCH_FILL_OPACITY` 0.35.
Rings that cross or touch can't go to the triangulator as they are (it
filled wrong triangles, 0.20.1): they are grouped (union-find on
`_ring_meets`, which also splits edges lying along each other) and each
group drawn as its union's outline (`_union_outline`: edges cut where
the rings meet, pieces inside no other ring kept, a shared side dropped,
then chained). A group wholly inside an odd number of others is a hole.
The sketcher caches the rings per `repr(entities)` (a pointer move
redraws; 20 overlapping circles and 20 rectangles take ~0.2 s).
`Sketch.profiles` marks a ring a hole only when it is wholly inside a
bigger one (it tested only its first point, so an overlapping smaller
rectangle could be cut out by Extrude instead of joined).

**Translucency**: `CadView` now uses depth peeling
(`tool_mesh.use_depth_peeling`), as the app's 3D views. Without it the
Pi's Mesa driver blended the planes and the fill the wrong way round
(25 % looked like 75 %).

**Editing features** (a double tap in the Browser,
`CadModelPanel.edit_feature`):
- Extrude: the Extrude card opens titled "EDIT EXTRUDE · FEATURE n" with
  its values; OK → `Sketcher.update_extrude` (the feature rebuilt from its
  stored sketch and the new values). **Edit Sketch** →
  `Sketcher.edit_sketch(n)`: the sketch reopens on its plane with its
  dimensions; Finish Sketch → `_finish_edit` replaces the feature (its
  values and hidden flag kept) instead of waiting for Extrude.
- Fillet / chamfer: the edge card titled "EDIT FILLET · FEATURE n", size
  only → `EdgeTool.update_size` (edges kept).
- Each is one `set_model3d`, so one Undo step. **Delete** (red, in both
  edit cards, only while editing; `CadModelPanel._delete_editing` →
  `Sketcher.delete_feature`) ends the edit (the indices after it shift).
- Editing a sketch can move edges a later fillet uses: that fillet then
  reports its edge "is gone" (see below).

## Browser-only features, suppress, Design column width (0.13.0)

- **No 3D features list**: the Browser's Features folder is the list.
  Double tap → `edit_feature`; Delete is in the edit card. The part's
  figures (`_info`) stay.
- **Finish Sketch waits**: no Extrude card by itself. The finished sketch
  shows in the Browser as "SketchN (ready)" (`("finished",)` row); a
  double tap → `Sketcher.reopen_finished()` (drawn again, `finished`
  cleared).
- **Suppress**: each feature row has an eye. A tap →
  `Sketcher.set_suppressed(index, on)`: `"hidden": true` on the feature
  (removed when shown), one `set_model3d`, so saved with the design and
  undoable. `worker.build_solid` already skipped hidden ops (that's how
  `check_model3d` named it). A suppressed row is `TEXT_MUTED`, its tooltip
  says "suppressed". A fillet whose edge came from a suppressed extrude
  reports its edge "is gone", as after an edit.
- **Narrow column**: the cards' action buttons are on rows of their own
  (Extrude: Edit Sketch, Delete | Cancel, OK; Fillet: Delete | Cancel, OK;
  Dimension: Delete, Cancel, OK), so the panel needs about 310 px. The
  main window lets the Design column slide down to
  `interface_config.DESIGN_PAGES_WIDTH_MIN` (360) while a plugin panel is
  shown (`_pages_min_width`: the panel's `minimumSizeHint` + 24, at least
  360, at most 550), and keeps Design's width apart (QSettings
  `interface/pages_width_design_panel` since 0.62.1). The 2D
  values keep 550. `DesignPanel` gives hidden pages an Ignored size
  policy (`_size_to_current`) so only the page shown sets the minimum,
  and emits `pageSwitched` so the window re-applies the width. The
  slider only works with the keyboard mode Off (as before).

Tests: `tests/test_cad_kernel_plugin.py` (finish waits, ready sketch
reopens, no list, Delete from the card, suppress eye),
`tests/test_keyboard_mode.py` (Design's own width and minimum).

## Extrude in the floating panel, Browser full height (0.14.0)

- **ExtrudeTool** (`extrude_tool.py`, owned by the plugin like the
  EdgeTool): `active`, `editing` (model3d index or None), `values` (mode,
  distance, through, flip); `open_new()` (toolbar Extrude, needs
  `Sketcher.finished`), `edit(index)` (Browser double tap via
  `CadModelPanel.edit_feature`), `set_value`, `apply()` (→
  `Sketcher.extrude` / `update_extrude`), `edit_sketch()`, `delete()`,
  `cancel()`. A sketch starting (`Sketcher.changed`, state not idle) or
  another toolbar tool closes it; a design change that removes the edited
  extrude closes it too.
- **ViewPanel** shows it when the sketcher is idle and the tool is
  active: title "Extrude" / "Edit ExtrudeN", what it uses, Join | Cut,
  Distance, Through all (cut only), Flip direction, Edit Sketch + Delete
  (editing), Cancel + OK. The right column's Extrude card is gone; the
  toolbar's Extrude button is checkable and shows the tool is open.
- **ViewPanel sizing**: the body is in a `QScrollArea`; `_fit()` sets its
  height to the body's size hint, up to `set_max_height` (CadView: its
  height − 88). The rows squeezed on top of each other because widgets
  added to a shown panel stay hidden until the next event (Qt queues
  their show), so the body measured 0 and the panel kept its old height.
  `_fit()` shows them first (not ones hidden on purpose,
  `WA_WState_ExplicitShowHide`). The number fields get a 90 px minimum
  width (their hint is the widest value, 145 px), so two fit side by
  side in the 280 px panel.
- **Browser**: the tree has a 5-row minimum and stretch 1, so it takes
  the column's height (the cards under it are short).
- **Design column default**: `load_pages_width("Design")` defaults to
  `DESIGN_PAGES_WIDTH_MIN` (360) until the slider saves a width.

## Box selection (0.19.0)

- `sketch.entities_in_box(sketch, start, end)` (no Qt): `end` left of
  `start` is a crossing box (any outline segment meets the box,
  Liang-Barsky clip `_segment_meets_box`), else a window (every outline
  point inside; a circle by its exact bounds, not its samples). Outlines:
  `entity_outline` (a rectangle closed, curves sampled).
- `Sketcher`: Select's press on empty space (no point, shape,
  dimension or badge) sets `_box = (start, end)`; `_on_move` grows it
  (no hover then), `_on_release` → `_end_box`. Shorter than reach / 3
  it is a tap (clears the selection, as before). One shape picked →
  `("entity", i)` as a tap gives (its values in the panel); several →
  `("entities", [i, ...])`. `selected_entities()` reads either;
  `selected_index()` is None for several. `delete_selected` →
  `Sketch.remove_many` (highest index first, so renumbering holds);
  `set_selected_construction` → `Sketch.set_construction` (no solve).
- Drawing: the box's would-be selection is drawn as the hover; the box
  goes to `set_sketch_drawing(..., box=(outline, corners, crossing))`:
  `CAD_SKETCH_CONSTRAINT_COLOR` (0.19.1: the window was blue, now green
  as well), window solid, crossing dashed (`dashed`), 1.5 px, over a
  12 % quad of the same colour (`_quad_actor`).
- Panel: "n shapes selected", Delete, Normal | Construction (checked
  when all are construction).

Test: `test_box_selection_window_and_crossing`.

## Sketch view speed (0.18.2)

Measured on the Pi 5 (1300 × 850 view, the app's Mesa override
`MESA_GL_VERSION_OVERRIDE=3.2` / `MESA_GLSL_VERSION_OVERRIDE=150`; without
it VTK's per-cell colour shaders fail to compile and are retried every
frame, so profile with it): a pointer move cost 47 ms with Line, 12 ms
with Select. A frame with nothing see-through is ~17 ms; any translucent
actor (the 60 % grid, the 35 % fill, the billboard dimension texts) added
~20 ms of depth peeling, once per frame, not per actor. The Python side
(rebuilding every actor) was ~7 ms. Badges and dashes were < 1 ms.

- `CadView._plain_blending(True)` in `begin_sketch`: depth peeling off
  and `renderer.SetPass(vtkRenderStepsPass())`, whose translucent step
  is plain alpha blending (VTK 9.3 has no `SetUseOIT`; peeling off alone
  falls back to the order-independent pass, which costs nearly as much
  and blends wrongly on V3D). A sketch is flat, so it is the same picture
  (compared pixel for pixel). `end_sketch` puts peeling back: the 3D
  model's crossing origin planes need it.
- `_drawn(key, data, build)`: `set_sketch_drawing` rebuilds an actor only
  when its input differs from the last; the dimension texts likewise
  (`_drawn_labels`, reset when the renderer is made). Cleared by
  `end_sketch`.
- `_render_soon()`: `set_sketch_drawing` queues one render (a 0 ms
  single-shot timer) instead of rendering each time, so queued pointer
  moves give one frame (10 queued moves: 94 → 45 ms).

Result: Line 21 ms, Select 6 ms per move. The rest is the GPU frame.
Test: `test_sketch_redraw_builds_only_what_changed`.

## Dashed construction lines (0.18.1)

VTK's GL2 backend has no line stipple, so `sketcher.dashed(points, dash,
gap)` cuts a construction polyline into short polylines (a curve's
dashes follow it; past 2000 dashes the line stays whole). While
sketching the view is orthographic: `DASH_PIXELS` 8 / `GAP_PIXELS` 5 ×
`mm_per_pixel`, redrawn on zoom (`sketchZoomChanged`), so they keep their
screen size. A finished sketch is seen in perspective (no pixel scale):
dashes are 1/60 of the sketch's larger span, gaps 0.6 of that. In
construction mode the rubber band is dashed the same way. Test:
`test_construction_lines_are_no_profile`.

## Geometric constraints (0.18.0)

- **Model** (`constraints.py`): `Sketch.cons`, a list of dicts
  (`check_constraint` documents and checks each: kind, refs, numbers; at
  most `MAX_CONSTRAINTS` = 400), saved in the extrude feature as
  `"cons"` next to `"dims"`. A *curve ref* is `[entity, part]`: `"edge"`
  for a line, circle or arc, `"s0".."s3"` for a rectangle's sides (s0 =
  c0→c1, then round), so a rectangle side can be parallel, collinear,
  tangent... Point refs are the dimensions' (`POINTS`).
- **Solving**: `solve(entities, dims, anchor, cons)` adds each
  constraint's residuals (`_constraint_residuals`) to the same weighted
  Gauss-Newton as the dimensions; residuals are in mm (parallel:
  |b|·sinθ, perpendicular: |b|·cosθ, a point on a line: its signed
  distance, a fixed arc angle: r·Δangle). A tangent's side (which side of
  the line the circle is; outside or inside another circle) is read from
  the shapes when the solve starts, so it doesn't flip. A radius weighs
  100× a position (`_RADIUS_WEIGHT`): a tangent moves the circle rather
  than grow it. `constraint_anchors`: what was tapped first stays (the
  second moves to it), a point put on a curve moves, not the curve.
- **Horizontal / vertical are explicit now.** The solver used to keep
  every level / plumb line so on its own, so a drawn-level line could
  never be turned by a perpendicular. `Sketch.add` gives such a line a
  constraint (`level_constraints`, `auto=True`), and a sketch loaded
  with `cons` missing (saved before 0.18.0) gets them for its level
  lines, so old sketches solve the same. `cons=[]` means "none".
  Joined ends stay implied (not shown, not deletable).
- **Errors**: a constraint that can't hold with the rest raises
  `ConstraintError` ("These dimensions and constraints can't all be true
  at once…"); one that squashes a shape (horizontal *and* vertical on one
  line) is caught after the solve (`check_entity`) and refused the same
  way; the sketch doesn't change.
- **Picking** (`sketch.py`, no Qt): `constraint_pick(sketch, kind, point,
  reach)`: the kinds in `POINT_KINDS` take a point under the tap, the
  others the outline (`Sketch.nearest_curve`; a circle's centre picks the
  circle). `build_constraint(sketch, kind, picks)` → (dict, "") when the
  picks are enough, (None, next hint), or ValueError when the last one
  doesn't fit (the picks so far stay).
- **Badges**: `constraint_marks(sketch, size)` gives one per shape (or
  point) a constraint binds (one for coincident / midpoint / fix), placed
  2.6 × size off a straight curve's middle on the side away from the
  sketch's middle (a rectangle: outside it), at 45° outside a circle, the
  middle of an arc, or up-right of a point; badges closer than 2.2 × size
  are pushed along. `constraint_glyph` draws a frame and a stroke symbol
  (H, V, //, ⊥, tangent, =, Δ, ◎, collinear, symmetric, lock): lines, not
  text, so no font is needed. Size: 7 px (`_BADGE_PIXELS`).
  `constraint_at` hit-tests them.
- **Sketcher**: tool `"constraint"`, `con_kind`, `con_picks`;
  `set_constraint_kind` (the panel's buttons) switches to it. A press on
  a badge (Select or Constraint) selects `("con", index)`;
  `delete_selected` / Backspace removes it; the hover covers badges and,
  with Constraint, what its kind would pick. Picks are drawn as selected;
  a selected or hovered badge lights its shapes (`constraint_shapes`,
  `constraint_points`). `show_cons` hides badges.
- **Drag**: `Sketch.move_point(ref, p)` anchors the dragged point (it
  used to anchor the shape's first point), so a constrained shape moves
  whole under the pointer (a level line dragged up stays level).
- **Fixed**: `_unpack` dropped `"construction"`, so a dimensioned
  construction line became a profile line.
- **View**: `set_sketch_drawing(..., badges)`: (polylines, state) in
  `CAD_SKETCH_CONSTRAINT_COLOR` (1.6 px), selected `CAD_SKETCH_SELECTED_COLOR`
  (2.2 px), hover `CAD_PLANE_HOVER_COLOR` (2 px).
- **UI**: the ribbon's Constrain group has Dimension and Constraint (all
  twelve would not fit under the view); the floating panel shows the
  kinds as 3 × 4 icon buttons (`icons/con_<kind>.svg`, 52 px tall), the
  hint, "n picked" and Clear; a selected constraint shows its name and
  Delete.

Tests: `GeometricConstraintTest` (each kind holds, first pick stays,
tangent moves rather than resizes, refused ones, saved / renumbered,
level lines and old sketches, construction kept, building from taps,
badges), `test_constraint_tool_taps_badges_and_delete`; the solver tests
pass `_LEVEL` constraints where they relied on the implied ones.

## Place on release, keys, hover (0.17.0)

- **New dimension**: `_dimension_tap` (a press on a shape, or on the
  second point) calls `_start_placing`: `_dim_drag = "pending"` and
  `dim_placing`; the pending one follows the pointer
  (`_drag_dimension`, after the wobble), and `_on_release` ends placing.
  `dimension_for_box()` (what `ViewPanel` gives the box and the panel)
  is None while placing, so the box opens on release.
- **Dimension tool on a dimension**: selects it as Select does (it used
  to open its value); the value is a double tap. Keys:
  `CadView.sketchDeletePressed` (Backspace / Delete, the view focused) →
  `Sketcher.delete_key` (the open dimension, else the selection);
  `sketchEnterPressed` → `ViewPanel._enter_in_view` (applies the open
  box); Esc stays the plugin's window shortcut (`Sketcher.escape`, which
  drops the box: `busy` counts `dim_index`). The box has no buttons any
  more (Enter / Esc, its own Esc too), and since plugin 0.41.0 the
  floating panel has no DIMENSION section either (nor the size-new-shape
  hint, the mode name under the icon toggles or the "Line type" label):
  touch uses the on-screen keyboard's Enter / Esc; a tapped (selected)
  dimension keeps its row with Delete.
- **Rectangle width / height**: `_dimension_frame` counts their offset
  from the rectangle's middle and picks the corners on the offset's side
  (default: below / right, as before), so a dimension dragged across
  measures that side with short extension lines.
- **Box placement**: `DimensionPopup.follow` tries the side away from
  `Sketcher.sketch_centre_world()` first (sideways when the text is more
  beside the drawing than above or below it).
- **Hover** (`Sketcher.hover`, `_hover_at` on every move without a drag:
  a dimension (`_dimension_under`), else with Select / Dimension a point,
  else an outline): `set_sketch_drawing(..., hover, hover_points)` in
  `CAD_PLANE_HOVER_COLOR` (3.5 px, 11 px dots), a dimension's state
  `"hover"`. Not drawn over what is selected.
- **Install Plugin list** (app): `FileBrowserDialog(details=...)` adds
  columns between Name and Size; the plugins page passes Version
  (`installer.zip_version`) and Date (`installer.file_date`). A reader
  error shows "?" (`_detail`).

Tests: `test_place_a_new_dimension_then_type_it`,
`test_hover_lights_up_what_is_under_the_pointer`,
`test_backspace_deletes_the_selected_shape`; in `tests/test_plugins.py`,
`test_version_and_date_for_the_install_list`,
`test_install_list_shows_version_and_date_columns`.

## Dimensions in the view: place, value box, arrows, selection (0.16.0)

- **Placement** (`constraints.check_dimension`, `_placement`): an
  optional `"offset"` (mm; straight dimensions) or `"angle"` (degrees,
  kept 0-360; diameter / radius), checked (finite, at most 1e5, never
  the other kind's key) and kept in the clean copy, so it is saved in
  the sketch and the extrude feature's `"dims"`. The solver never reads
  it. Without it the default is as before (`gap` × 3 outside).
- **Geometry** (`sketch._dimension_frame`, `_dimension_geometry`): a
  straight dimension's two points, how its line runs (h / v / aligned),
  the normal the offset is along and what it counts from (the points'
  mean v / u, or point a along the left normal). `dimension_graphics`
  keeps its (lines, text) result; `dimension_arrows` gives the
  arrowheads (`_ARROW_LENGTH` 2 × gap = 12 px, half width 0.65 × gap):
  inside pointing out, or outside pointing in, with the line carried
  past, when the line is under 2.5 arrow lengths. `placed_dimension`
  turns a dragged point into the offset / angle; `dimension_hit` /
  `dimension_at` find a dimension by its text (1.5 × the reach) or its
  dimension line / leader; `Sketch.place_dimension` changes only the
  placement (no solve; anything else is refused).
- **Sketcher**: `_press_dimension` runs before every tool: Select and
  Dimension take a dimension's text or line, the drawing tools only its
  text (drawing next to a dimension line still draws). The press starts
  a drag (`_dim_drag`: an index or `"pending"`, the new one before OK;
  moves under a third of the reach are a tap's wobble); Select selects
  it (`("dim", i)`, `selected_dimension()`, Delete / Change Value in the
  panel), Dimension opens its value. `CadView.sketchDoubleClicked` →
  `_on_double` opens the value of the dimension under it (any tool).
  `dimension_text_world()` places the box.
- **Value box** (`sketch_panel.DimensionPopup`, a child of the view,
  owned by `ViewPanel.dim_popup`): built when the dimension on the card
  changes (`_key_of`: `("dim", index)` or the new one's refs), so a drag
  or redraw keeps the typed value; `ViewPanel._dim_value` is its spin
  box. Placed by `follow()` (`CadView.widget_pos`, right / under / over /
  left of the text, inside the view and left of the floating panel) on
  each refresh and on `CadView.sketchCameraMoved` (emitted by the zoom
  timer after any camera change or resize). Enter applies, Esc (its
  `keyPressEvent`) cancels. The floating panel only names the dimension.
- **Drawing**: `set_sketch_drawing(..., selected, selected_points)` and
  each dim as `(lines, text, state, arrows)` with state `""`, `"edit"`
  (orange) or `"selected"` (`CAD_SKETCH_SELECTED_COLOR`, 2 px); arrows
  as filled triangles (`CadView._triangle_actor`). The selected shape is
  4 px in the selection colour (it used to be drawn as the orange rubber
  band), a selected point and the Dimension tool's first point 12 px
  dots (they were snap crosses).

A new dimension's default line is `sketch.DIM_OFFSET_GAPS` gaps (8, so
48 px; 0.37.2, was 3 then 6) outside the shape, so its line clears the
shape's points and the value box under its text doesn't cover the
shape. The box (`DimensionPopup`) has the name and the value on one row
and a plain `BORDER` frame (it was orange); a rounded mask
(`resizeEvent`) cuts its corners, because over the GL window nothing
paints outside the rounded frame and old pixels (red specks) showed.

0.37.2, drawn as on a drawing: `_dimension_geometry` puts the value in
the middle of the dimension line and breaks the line round it (half
width `_TEXT_CHAR_GAPS` per character + `_TEXT_PAD_GAPS`), else beside
it when the line is too short; extension lines (`_extension`) start
`_EXT_GAP` off the shape and end `_EXT_PAST` past the line. The lines
are no longer `[ext, ext, line]`, so taps on the line use
`dimension_line` (its two ends). The text billboard has no frame, and
the dimension lines are 1 px (1.5 selected). `dimension_at_tap`: the
Dimension tool's tap on a rectangle side puts the width / height on the
side tapped (`flip`, 0.37.3; was `offset = -default`),
and a circle's leader towards the tap; before, the default (below /
right) showed first and the drag jumped it across. Tests:
`test_dimension_starts_on_the_side_tapped` and the geometry ones.

0.37.3, placement kept in mm: a dimension not dragged used to sit
`DIM_OFFSET_GAPS` gaps out at any zoom, pixels, so it moved away from
the shape when zoomed out. `sketch.fixed_placement` runs when one is
added (`Sketcher.apply_dimension`): a width / height / horizontal or
vertical distance gets `"standoff"` (mm from its side of the shape, the
current gap times `DIM_OFFSET_GAPS`) and keeps `"flip"` (the other
side: above / left); an aligned one gets its `"offset"` (from the
line; its side would otherwise follow the sketch's middle as shapes are
added); a circle's its `"angle"`. Standoff, not offset: a rectangle's
offset counts from its middle, so a later height change would pull the
line onto the shape. `constraints._placement` checks both keys
(standoff 0 < s ≤ 1e5, flip a bool). A dragged dimension still keeps
`"offset"`. Dimensions saved before 0.37.3 without any of them still
follow the zoom. Test: `test_added_dimension_keeps_its_place_when_zooming`.

**Size new shapes** (0.37.0, `Sketcher.auto_dims`, the panel's
check box, on by default): `_on_press` counts the entities before
`_advance` and `_ask_sizes(before)` queues the new shapes' sizes as
`(entity, side)`: a rect's width (`"h"`) then height (`"v"`), a
circle's diameter, an arc's radius, a line's length, a 3-point
rectangle's first two lines (it is four lines). `_next_auto_dim` opens
each one as `dim_pending` with `dim_placing` False, so the existing
value box shows at once (`_dim_auto` marks it); `apply_dimension` opens
the next, re-measured (an earlier one may have moved the shape). A
centre rectangle is first resized about its centre
(`_size_about_centre`) and the dimension added after it, because the
solver keeps `p1` and would grow it from the first corner. A line
chain goes on from where its last line's typed length put its end
(`_chain_follows`). Esc (`escape`, or the box's own) and any drawing tap
drop the queue and keep the size as drawn; `cancel_entity` clears it
too. Test: `test_new_shape_asks_its_sizes`.

Tests: `test_drag_a_dimension_to_place_it`,
`test_double_tap_opens_the_value_box`,
`test_new_dimension_can_be_dragged_before_ok`,
`test_selected_point_in_its_own_colour`,
`test_dimension_arrows_and_placement`.

## Every feature's values in the floating panel, with a preview (0.15.0)

- **Fillet / Chamfer** and the **Dimension** value moved from the right
  column to `ViewPanel`: `_fill_edges` (title "Fillet" / "Edit Fillet1",
  the edges picked + Clear, or "n edges (kept)" + Delete; Radius /
  Distance; Cancel, OK) and `_fill_dimension` (on top of the sketch
  body: DIMENSION, the value, Aligned | Horiz. | Vert. for a distance,
  Delete for an existing one, Cancel, OK). The right column is the
  Browser, the message line and the part's figures.
- **EdgeTool** now owns editing a size too: `editing`, `edit_size`,
  `edit(index)`, `set_size`, `apply()` (new feature or `update_size`),
  `delete()`, `form_kind()`, `current_size()`; it cancels an edit whose
  feature an Undo removed.
- **Cut preview** (0.20.2): `ExtrudeTool.cut_preview(feature)` gives
  the feature's fill rings (world), the plane normal and a signed length
  as the worker sweeps a cut (`-outward * distance`; through all: 1.5 ×
  `plugin.part_size()`), and `_update_draft` hands it to
  `CadView.set_cut_preview` (`vtkLinearExtrusionFilter` of the
  triangulated rings, capped, `CAD_CUT_PREVIEW_COLOR` see-through); a
  join, Cancel, OK or Delete clears it. While it shows, the finished
  sketch's blue fill is hidden (`_show_finished_fill`): blue through the
  red read purple.
- **Preview**: `plugin.set_draft(model3d | None)` (`events.draftChanged`
  → the design view's rebuild timer). While a draft is set,
  `plugin.build()` sends the design with the draft's model3d, tagged
  `"draft"` (never for a STEP export: that is the saved part). The
  ExtrudeTool sets it on open / each value (`_pending_feature`: the new
  extrude from `Sketcher.finished`, or the edited one rebuilt from its
  sketch, its suppress flag kept); the EdgeTool as edges are picked and
  the size changes (or the edited feature with its new size); both set
  None on Cancel, OK, Delete, Edit Sketch.
- A `"draft"` result: `CadKernelPlugin._on_built` keeps `faces` /
  `edge_mids` (and doesn't call `EdgeTool.model_rebuilt`), and the view
  draws it with `CadView.show_draft`: new faces and edges, but picking
  keeps the saved part's `_edges` / `_mesh` / face ids, so the fillet's
  picked edges keep their numbers while its preview rounds them. A draft
  result arriving after the draft ended is dropped. A failed draft
  (fillet too large…) shows the saved part again (`_saved`, the last
  saved result) with "Preview: <why>".
- `_draw_part` is shared by `show_model` and `show_draft`.

Tests: `DraftBuildTest` (draft vs saved vs STEP builds, a draft result
keeps the saved edges), the floating panel's Fillet, Chamfer, Dimension,
edit and delete, extrude and fillet previews.

## ncCam reads STEP files through the kernel (`cam` permission)

Since 0.10.0 the plugin asks for `cam` too. ncCam then opens STEP files
with the kernel (`docs/dev/nccam.md`, "Reading through a plugin's CAD
kernel"):

- `CadKernelPlugin.read_cam_step(path)`:
  - None while the kernel isn't installed (ncCam reads the file itself);
  - else the worker's `read_step` reply, through the session's
    `CadKernel` (its lock keeps it apart from a design build).
  - It runs on ncCam's worker thread and may block.
- Worker `read_step` (`cam_mesh`):
  - `read_step_file` checks the path (text, ≤ 1024 chars, no NUL, `.step`
    / `.stp`, a file of at most 64 MB), sets `xstep.cascade.unit` to MM,
    reads with `STEPControl_Reader` and checks the shape (not null, at
    most 5 m);
  - then `mesh(shape, _cam_face_info, 0.01, 0.1)`: the same mesher as the
    display, finer, with float64 points.
  - Face info as ncCam's reader gives it: kind (plane, cylinder, cone,
    sphere, torus, or bspline / bezier / revolution / extrusion / offset /
    other), a plane's outward normal, the axis (origin, direction) and
    radius of a surface of revolution, and `outward`. `outward` is from
    the surface normal at the face's middle (u, v) against the radial
    direction.
  - OCP 8: `Bnd_Box.Get()` returns a struct pybind can't convert; the
    size check uses `CornerMin()` / `CornerMax()`.
- Measured on the Windows PC (the ring, `tests/fixtures/nccam`): read
  0.013 s, mesh 0.026 s, 2 100 triangles (ncCam's reader: 758). The ring's
  cones come out at exactly 45.000°, 2.0000 and 0.9997 mm wide.

## Fillet and Chamfer (phase 2)

**Feature** (in `model3d`, after the extrudes it rounds):
`{"type": "fillet" | "chamfer", "size": mm, "edges": [[x, y, z], ...]}`,
1 to 100 edges (`worker.MAX_EDGE_REFS`); size is the fillet's radius or
the chamfer's distance (equal on both faces).

**How an edge is kept.** OCCT's edges have no name that survives a
rebuild, so the feature keeps a point on each edge: its exact middle
(`curve.Value((first + last) / 2)`), which the worker sends with every
mesh as `edge_mids` (float64, one per line of `edge_counts`, same order;
`client.decode_edge_mids`). At each build `worker.find_edges` takes the
edge through each point (`BRepExtrema_DistShapeShape` from a vertex, after
a bounding-box test), within `EDGE_MATCH_TOL` = 0.01 mm.

- The part is unified (`worker.unify`, `ShapeUpgrade_UnifySameDomain`)
  before each fillet / chamfer, as at the end of the build: the edges
  the operator picked are those of the unified part the view showed,
  not the pieces the booleans left (a piece would round only part of
  the edge).
- Limit: if an earlier feature changes so the edge moves (a longer
  extrude, a 2D change under it), the point no longer lies on an edge and
  the build stops: "Fillet (3D feature 3): its edge 1 is gone (the part
  changed under it). Delete this feature and pick its edges again." A
  sturdier naming (topological history) can come later.
- A size the faces can't take (`MakeFillet.IsDone()` false, or OCCT's
  exception): "the kernel can't round these edges by 20 mm. Try a
  smaller size, or fewer edges at a time." The feature stays in the
  list, the view keeps the last good model, Delete or Undo removes it.
- Checked against worked volumes: a 3 mm fillet on a 200 mm edge removes
  200 · 3² · (1 − π/4) mm³; a 2 mm chamfer 200 · 2² / 2.

**Selection modes** (plugin 0.38.0). `EdgeTool.mode` is `edge`,
`chain`, `face` or `body` (kept between uses), `EdgeTool.removing` says
whether a tap adds or drops. A tap goes through `EdgeTool.group(kind,
index)` to the edges it stands for, then `_take`: Remove, or a group
already all picked, drops it; otherwise the missing edges are added (up
to `MAX_EDGES`). `remove_edge(i)` is the list's ✕.
- The worker's `edges(solid, links)` also returns, per kept edge, its
  faces (`_edge_faces`: each face's edges looked up in the edge map,
  whose hasher ignores orientation; faces numbered in `TopExp_Explorer`
  order like `mesh()`) and its tangent chain (`_tangent_chains`:
  union-find over edge ends bucketed by position, joined when the exact
  tangents `BRepAdaptor_Curve.D1` at the shared end are within
  `CHAIN_ANGLE_DEG` = 1°). `handle` offsets them per body and sends
  `mesh.edge_faces` (lists) and `mesh.edge_chains` (ints).
- `client.decode_edge_links` checks them (lengths, face indices in
  range, no bools, at most 8 faces an edge); `CadResult.edge_faces /
  edge_chains`, kept on the plugin with `edge_bodies` for saved builds
  only (a draft keeps the saved edges). A worker without them gives
  `(None, None)`: `mode_available` greys Chain and Face.
- Since 0.42.0 the edge tool's mode is `auto` (the panel has no mode
  buttons; `edge` / `chain` / `face` / `body` and `removing` stay for
  scripts): targets `both`, an edge takes its chain (`edge_chains`; no
  links: the edge alone), a face its edges. No selection box in 3D
  (0.42.0 had one, removed in 0.42.1 at the user's request): a drag
  always orbits; the sketch's Fillet / Chamfer keep theirs.
- The view: `set_edge_targets(targets, grouper)`, `targets` `edge`
  (Edge, Chain), `face` (Face) or `both` (Auto, Body: an edge, else the
  face under it, `_pick_face`); `pick_edge_target` gives `("edge", i)` or
  `("face", f)`; a face tap emits `edgeFacePicked(f)`. The hover draws
  `grouper(kind, index)`, so it shows what a tap takes. Enter in the view
  (mode `edge`) emits `sketchEnterPressed`: the panel's OK.
- Panel (`ViewPanel._fill_edges`): the picked list "▸  N EDGES" with
  Clear (once some are picked; `_picked_list`, below), then the size with OK on its row (Enter in the
  field applies: `editingFinished` while it has the focus, so leaving
  the field for a tap on the part doesn't), and Delete (editing) /
  Cancel.

**Picking** (`view.CadView`, input mode `"edge"`):
- `pick_edge(pos)`: all the model's edge points projected at once with
  the camera's composite matrix (numpy, one pass per mouse move), the
  distance from the tap to each segment on screen, edges within 12 px
  (`_EDGE_PICK_PIXELS`, a fingertip) by distance;
- the nearest one the part doesn't hide there wins: `_hidden` casts a
  `vtkCellPicker` at that screen point and compares the hit's distance to
  the camera with the edge point's (perspective-correct point along the
  segment); an edge behind the part can't be picked through it;
- a tap (not a drag: a drag still orbits) emits `edgePicked(index)`;
  the edge under the mouse is drawn in the hover colour, picked edges in
  `ACCENT`, 4 px, over the faces;
- checked on the Pi's screen with a 200 × 100 × 10 box in the default
  view: front top, back top and front bottom edges each picked at their
  middle; the right bottom and back bottom edges, hidden by the top face,
  give the visible edge next to them.

**Tool** (`edge_tool.EdgeTool`, owned by the plugin like the `Sketcher`,
so a theme rebuild keeps the pick): `start(kind)` (refused without a
part), taps toggle edges, `apply(size)` stores the picked edges' middles
and adds the feature with one `set_model3d` (one Undo step).
`model_rebuilt()` drops the pick when a new model arrives (its edges are
numbered anew). Panel: Fillet / Chamfer are checkable tools; their card
has Radius / Distance (last value kept per tool), "N edges picked",
Clear, Cancel, OK. One tool at a time: New Sketch, the other edge tool or
2D cancels the pick.

## The plugin (`builtin_plugins/cad_kernel`, 24 KB zip)

| File | What |
|---|---|
| `plugin.json` | id `cad_kernel`, version 0.10.0, permissions `design` and `cam` |
| `plugin.py` | `CadKernelPlugin` (owns the `CadSession` and the install; its signals on `events`, a QObject: PySide's QObject can't be mixed into `Plugin`), `CadDesignView` (left column), `CadDesignTools` (the view's corner) |
| `ribbon.py`, `icons/` | The CAD panel: `Ribbon` (groups of icon-over-text tools, sized to their names) and `CadModelPanel`; 21 SVG icons (light strokes, accent `#4fb3d9`) |
| `worker.py` | Runs in the kernel's Python: design → solid, mesh, edges, volume, STEP; and `read_step` for ncCam. Standard library + OCP only; checks the design and the path again. |
| `client.py`, `session.py` | The worker as its own process, JSON lines, timeouts, restarts, background builds (only the latest design). The worker starts in the temp folder, not the plugin's: on Windows a process's current folder can't be replaced, so it would block updating the plugin. It gets `--parent <pid>` and exits within 2 s if the app is gone. |
| `kernel_setup.py` | Install Kernel (Windows only, `USER_INSTALL`): venv + `pip install --no-deps --require-hashes -r requirements-cad.txt`; a failed install is removed. |
| `view.py` | The 3D view, built from the app's `viewport3d` / `nccam_view` parts; face and edge picking. |
| `edge_tool.py` | Fillet / Chamfer: picked edges, size, the feature. |
| `constraints.py` | Sketch dimensions and the solver that keeps them (numpy, no Qt). |
| `requirements-cad.txt` | OCP 8.0.1.1 (+ proxy) and VTK 9.6.2 (OCP needs exactly this one; the app keeps its own), SHA-256 for Windows x64 3.12 and Linux x86_64 / aarch64 3.11, 3.13. |

### Machine-wide kernel (Linux, plugin 0.10.0)

On Linux the kernel is installed **once for the machine**:

```
sudo python3 tools/install_cad_kernel.py            # install / update
sudo python3 tools/install_cad_kernel.py --remove
```

**What it does:**
- installs the same pinned, hash-checked packages into
  **`/opt/lyemna/cad-kernel`** with `pip install --target` (isolated, no
  cache, `--no-deps --require-hashes --only-binary :all:`);
- writes `kernel.json` there (the Python version it was built for);
- makes the folder root-owned, with directories 755 and files 644/755;
- tests it (OCP builds a box, VTK is 9.6.2) and only then swaps it in, so
  a failed update leaves the old kernel.

**Why not system-wide pip, and why not a venv:**
- Debian 13 has no OCP package (only the C++ `libocct-*`).
- Its Python is externally managed (PEP 668), so pip refuses to install
  into it.
- Installed there, pip's VTK 9.6.2 would sit before `python3-vtk9` (9.3)
  on the controller's own import path and break the 3D view.
- A `--target` folder is on nobody's path, and pip allows it without
  `--break-system-packages`.
- No venv either: nothing for operators to install, and no code in a
  folder the controller's user can write to.

**How it's used:**
- `client.find_kernel()` uses `/opt/lyemna/cad-kernel` with the system
  Python (`sys.executable`). It needs the folder to be `root_only` (it
  and every parent root-owned, not group- or world-writable, no
  symlinks) and `kernel.json` to name this Python version.
- The worker gets `--kernel-path`, checks `root_only` again, and puts the
  folder first on *its own* `sys.path` only.
- Order: `LYEMNA_CAD_PYTHON`, then the machine-wide kernel, then a venv in
  the data folder (Windows, or an older install).
- On Linux the page has no Install Kernel button. The 3D view's hint names
  the command instead (`kernel_setup.USER_INSTALL`).

**Tests:** `tests/test_cad_kernel_plugin.py`, `SystemKernelTest`.

On Windows (and before 0.10.0), the kernel goes to
**`plugins/.cad_kernel.data/venv`**, the plugin's data folder, not the
plugin's own folder. Updating the plugin replaces its
folder but keeps the kernel; uninstalling the plugin removes both.

**Developing the plugin:** `python3 tools/dev_plugin.py` installs
`builtin_plugins/cad_kernel` as it is (zipped in memory, then the app's
`installer.install_bytes`, the same checks as Install from .zip; no
`plugins/cad_kernel.zip` to rebuild), enables it, and moves the data
folder to `~/.cache/lyemna-dev/cad_kernel.data`, leaving a symbolic link
in `plugins/`. `installer.uninstall` never deletes through a link, so the
kernel survives reinstalls and Uninstall: downloaded once per computer.
Restart the controller after it (the running app keeps the old modules).
Delete the folder in `~/.cache/lyemna-dev` to really remove the kernel.

## What the app gives plugins (new on this branch)

- **Permission `design`**: "Read the part designer's design and write
  STEP files to step_files".
- **`context.design`** (`plugins/api.DesignApi`):
  - `current()`: the design as `design.to_dict`, a copy;
  - `designChanged(dict)`: after each real change;
  - `step_path(name)`: a checked path in `step_files/`;
  - every call needs the permission, and connections are dropped when the
    plugin stops.
- **`cnc_ui/design_feed.DesignFeed`**:
  - it is machine-side (main window `__init__`), so plugins stay
    connected through a theme rebuild;
  - the Design page publishes to it in `_refresh`.
- **Design section hooks**, called only for plugins with `design` and
  wrapped like `create_page` (a failure goes to Problems):
  - `create_design_view(parent)`: the left column's 3D view (optional
    `set_active(bool)`, `shutdown()`);
  - `create_design_tools(parent)`: buttons in the view's top-right corner;
  - `create_design_panel(parent)`: the right column's panel in 3D.
  - `main_window._attach_design_plugin` adds them when a plugin starts and
    again after each UI rebuild:
    - the view and the tools go to `DesignArea`, the stack and its overlay
      (2D | 3D shows while a view exists);
    - the panel goes to `DesignPanel.add_panel`, its inner stack: the
      values first.
  - `DesignArea.modeChanged` → `_show_design_view`: the view's
    `set_active`, and `design_page.show_panel`.
  - `_detach_design_plugin` calls `shutdown()` and removes them (back to
    2D); `_shutdown_design_plugins()` runs before a rebuild or exit.
- **Page `shutdown()`** on Plugins tabs, for the same reason.
- **`context.data_folder`** (`installer.data_folder`):
  - `plugins/.<id>.data`, for large or downloaded data;
  - kept when the plugin is updated, removed with it on uninstall;
  - hidden, so it is never listed as a plugin.

## Built in (`cad_win`) or plugin (`plugin_cad_win`)?

| | Built in | Plugin |
|---|---|---|
| Design page, 3D in the left column | yes | yes (same place, same buttons) |
| Install | `tools/setup_cad_kernel.py` (a command) | the zip, then Install Kernel (a button) |
| Remove | delete `.venv-cad` | uninstall the plugin |
| Without the kernel | 2D \| 3D shows, 3D says how to install | nothing changes on the Design page |
| Updates | with the app | the plugin's own version (repository) |
| Speed, memory | same worker: ~1 s warm start, 0.2 s for the sample, ~245 MB | the same |

## Top bar Undo / Redo and the project picture (0.53.0)

The Design section's projects (`docs/dev/projects.md`) put Undo / Redo
in the top bar. While the 3D view shows, the app calls the design view's
own `undo` / `redo` (`CadDesignView`, delegating to `plugin.undo` /
`plugin.redo`: the sketch's history while sketching, else the design's),
the same steps as Ctrl+Z / Ctrl+Y in the view. At Save the app takes the
project's preview picture from `CadView.snapshot_png`.

## Nodes in New Sketch's menu, Export STEP in File (0.54.0)

The corner tools (`CadDesignTools`) keep only Install Kernel and the
export / kernel dialogs. A group's name can be a menu button
(`DesignPanel._group_menu`: a `QToolButton` "<Title> ▾", `_GROUP_MENU`,
`InstantPopup`, put in the label's place through `Ribbon.group_labels`):
- **Workspace** (the Model toolbar's first group, `WORKSPACES`): Design
  (default), Nodes, Drawing (Soon), exclusive (`QActionGroup`,
  `workspace_actions`). The group's big button (`buttons["workspace"]`)
  opens the same menu and shows the one in use (text and icon,
  `design.svg` / `node.svg`, set in `refresh` from `plugin.nodes_shown`
  through `events.nodesShown`). `_on_model_tool("design" | "node")`
  calls `plugin.show_nodes`.
- **Sketch ▾** under New Sketch (`SKETCH_KINDS`): Sketch (as New
  Sketch's tap) and 3D Sketch (Soon). The toolbar is hidden while the graph takes its
place, so the Nodes view has a **Quit Nodes** button in the graph's
top-right row after View ▾ (`NodeCanvas.add_bar_button`; `QUIT_BUTTON_BG`
/ `QUIT_BUTTON_TEXT`, the brand chip's `#e4e7ec` and its dark text).

**Export STEP…** moved to the top bar's File menu: `CadDesignView.file_actions()`
returns `[("Export STEP…", callback, not busy)]` once the kernel is
available (none without it), read by the app's `ProjectController`
(`docs/dev/projects.md`). The dialog flow is the module function
`export_step(plugin, parent)`; the result and failure dialogs stay in
`CadDesignTools` (`_on_built` / `_on_failed`).

Also in this version (the Design view's look):
- The view bar (Top / Front / Side / Perspective) and the navigation
  column (Orbit / Pan / Zoom / Fit / Reset / Numbers) are icons in every
  layout (`_view_icons(touch_size)`; touch: view buttons 56 × 40, nav
  `_BUTTON` square, icons 24 px), text in the tooltips. Numbers:
  `cnc_ui/icons/numbers.svg` ("123"). The view bar takes the panel
  look; the theme's icons are light, so with Gray / White its unchecked
  icons are tinted in the look's text colour (`_tint_view_icons`, a
  QIcon with Off tinted and On the theme's, for the checked one on the
  accent).
- Edge and corner numbers are lifted toward the eye (`_NUMBER_LIFT`,
  4 % of the distance; along the view direction in parallel views) and
  placed again when the camera moves, so the part no longer hides half
  of each chip.
- Panel looks (`look.py`) also swap named theme colours (the Blue
  theme's `text_strong` is `white`) and the disabled colours
  (`disabled_bg` / `disabled_text` / `disabled_border` in
  `CAD_PANEL_LOOKS`): the White look's sketch title and disabled fields
  were white on white.

Also in 0.54.0:
- The right column's panel has no "3D Model" title and no Undo / Redo
  buttons: the app's top bar has them (`CadDesignView.undo` / `redo`),
  and the tabs start at the top.
- User Data cards are one row each (name 112 px, the control, ✎ ⚙ ✕ at
  30 × 36): about half the height, ten controls without scrolling.
- The Orbit / Pan / Zoom column takes the Panel Colour too (no `keep`),
  its icons tinted as the view bar's (`_tint_view_icons(buttons, spec)`).
- The Model / Sketch toolbar keeps the theme's colours whatever the
  Panel Colour (decided: it is the app's toolbar, not a panel over the
  view).
- Later (app 1.0.1+): a fourth look, **Dark** (`CAD_PANEL_LOOKS["dark"]`,
  the Dark Blue theme's panel colours), for the White theme, in the
  app's `theme.py` and `design_view_config.PANEL_LOOKS`.

## One Panel Colour for both 3D views (0.54.1)

- The Panel Colour is no longer on Settings › Design › Viewport: it is
  Settings › Theme › 3D View Panels, one choice for the machine 3D view
  and the Design view. `design_view_config.load()` reads it from the
  machine view's `viewport_globals/panel_look`; `save()` no longer
  stores it; the Theme page's Save calls
  `design_view_config.panel_look_changed()`, which tells the Design
  views (their `_on_design_view` listeners, unchanged).
- `look.py` takes each widget's style from `ui_density.own_stylesheet`
  (fallback `styleSheet()` on an older app). In the Desktop layout the
  small-text helper redoes a style from its own copy at every style
  change, so restyling the raised style put the theme's colours straight
  back: the Design view's look never showed in Desktop.
- The Rectangle node has `fillet` and `chamfer` inputs (0: square, one of
  the two) and an optional `selection` (corners, from a Corner Selection):
  `design_nodes._rect_corners` rounds the node's own rectangles' corners
  with `sketch_ops.round_corners` (as Sketch Fillet / Chamfer), all of
  them or the selection's `numbers` (1-4 per rectangle, counter-clockwise
  from p1; `all` / `last` mean all of this node's). The node Mounting
  Bracket rounds its plate this way (outline fillet 8, "Corner radius"
  in User Data) instead of a 3D Fillet node.
- Circle node `ring` (number, −10000..10000, default 0): not 0, the node
  adds a concentric circle of radius r + ring (outside above 0, inside
  below 0; `_clones` takes a list of shapes per point, the sketch limit
  counted after); ring ≤ −r is a NodeError. The node Mounting Bracket's
  boss: ring = (bore − boss) / 2, below 0. The two circles make one profile with a hole.
- Combine Bodies node (`combine_bodies`, Features) and Part: both a
  multi `body` input. Each compiles to a `combine` feature {"bodies":
  [names], "body": its node id, "name": its label, "node"}; the Part's
  has `"part": true` (the Browser leaves it out of Features, and the
  Nodes view's "N features built" doesn't count it). Combine Bodies
  needs two wires, has an eye (off: `hidden`, the bodies stay apart)
  and passes its node id on its `result`. The worker checks it (1 to
  `MAX_COMBINE` 100 names, plain text) and `apply_combine` fuses the
  named bodies where the first one was, under the new name (one name:
  a rename, no boolean); a name already gone (an extrude off, joined
  into another body) is skipped. So the Browser's Bodies shows the
  Part's name: a node part has one body, named by its Part node.
- Merge Sketches node (`merge_sketches`, Sketch category): one `sketch`
  input with `Port.multi` (any number of wires; one passes the sketch
  on as it is) →
  one sketch (`design_nodes._merge`): the entities of each, in the order
  wired, a shape equal to one already in kept once (the shared rectangle
  of two branches), on the first one's plane; planes compared
  within 1e-6 (origin, normal, xdir), else a NodeError. Eye off by
  default, as the other sketch nodes. Ask Claude sees it through the
  catalog ("several wires: one link per sketch into the same pin").
- Multi inputs (`Port.multi`): their wires live in `DesignNodes.multi`
  ({input: [outputs]}, in the order wired), never in `links`, so the
  code that follows one wire into an input (`links.get`) is unchanged.
  `wires()` lists every wire (order, downstream, graph, saving);
  `wired(pin)` for the required check. `connect` adds a wire (the same
  output twice is refused, MAX_LINKS counts every wire), `disconnect`
  removes them all, `disconnect_wire(out, inp)` one. Saved as one
  `{"from","to"}` per wire; `from_dict` maps the first version's
  `m.a`..`m.d` wires onto `m.sketch`. The value a node gets is a list.
  On the canvas the pin is `Pin.multi`, drawn as a tall slot
  (`NodeCanvas.draw_multi_marker`),
  and Remove Connection on one of its wires sends `remove_wire_from`
  with `"output>input"`.

## No Fit / Reset, double tap on Perspective (0.54.2)

- The navigation column is Orbit / Pan / Zoom, then 123 after 8 px: Fit
  and Reset are gone, as in the machine view (a view button fits the
  part; Reset was Perspective again). `fit()` and `reset_view()` stay
  for the code that calls them.
- A double tap on Perspective: `fit_all()`, Perspective framing the part
  united with the origin planes' box (0 to `_PLANE_SIZE` on each axis;
  the grid fills any view, so it doesn't count). The view is the
  button's event filter and takes the `MouseButtonDblClick`, so the
  release doesn't click Perspective again. `fit(box=None)` takes a box.

## Browser toggle, Pan, Full screen, no map or details at start (0.55.0)

- **Browser toggle (app side).** The top bar's project strip
  (`widgets/project_bar.py`) has a `pages_btn` at its right end
  (`panel_right.svg`, the HAL graph tabs' icon), shown only in Design
  (`show_pages_toggle`, from `main_window._on_section_selected`). Its
  `pagesToggled` sets `main_window._design_pages_shown`, which
  `_apply_hal_pages` reads with the HAL toggle and the Start page. The
  state lives in `__init__`, so a theme rebuild keeps it
  (`set_pages_shown` puts it back on the new strip without a signal).
- **Pan (generic canvas).** `NodeCanvas` has a Pan toggle after − + Fit
  (`pan.svg`, 40 × 36, `TOGGLE_STYLE`). It is View ▾ › Select inverted:
  each one's `toggled` sets the other, so there is one state
  (`pan_mode` / `set_pan_mode`). The HAL page gets it too.
- **Map and Details at start.** `NodeCanvas.MAP_SHOWN` and
  `DETAILS_SHOWN` (class flags, True: the HAL page is unchanged) give
  View ▾ › Map and the new View ▾ › Details their start state;
  `DesignNodeCanvas` sets both False (the graph is short under the 3D
  view). With Details off, `_info_rect` is None, so the live layer's
  clip and the paint both skip the box.
- **Full screen.** `NodesEditor.fullscreen_button` (after Quit Nodes,
  `fullscreen.svg` / `fullscreen_exit.svg`) emits
  `NodesEditor.fullscreenToggled`. `CadDesignView._on_nodes_fullscreen`
  hides the 3D view above the graph and re-emits it as
  `CadDesignView.fullscreenToggled`, which the app connects (when a
  design view has one) to `_set_viewport_fullscreen`: top bar, sidebar
  and pages column hidden, as the machine view's button does. Quit Nodes
  (`_on_nodes_shown(False)`) leaves full screen first, so the app's
  layout never stays hidden without a way back.
- **Navigation column, truly transparent.** Over VTK's native window
  (the Desktop layout) a see-through widget shows its parent's
  background, not the scene: the gap before 123 was a solid patch.
  `_place_overlays` now masks the column to its buttons
  (`_clip_to_buttons`, as the machine view's bars).
- **No line over the tabs.** The Browser / User Data / Claude
  `QTabWidget` is in document mode, whose tab bar drew its base line
  along the top of the row (a light line right of the tabs):
  `tabBar().setDrawBase(False)`.

## Properties Panel colour of its own (0.56.0)

- `design_view_config` has `properties_look` (`PROPERTIES_LOOKS`:
  theme | white, default theme), saved in its own group with the other
  Viewport values; Settings › Design › Viewport › Properties Panel.
- `sketch_panel.ViewPanel` (and so its `DimensionPopup`, which takes
  the panel's look) reads it through `_properties_look`, instead of the
  shared `panel_look`, which now colours only the buttons over the
  view (the view bar, the navigation column) and the corner tools. An
  app without the key gives the theme's colours.

## Right click and typing confirm a sketch value (0.57.0)

- `CadView.eventFilter`, sketch mode: a right press / release within
  `_TAP_PIXELS` emits `sketchRightClicked`. The events are not taken, so
  VTK still zooms or pans on a right drag. `ViewPanel` connects it to
  `_enter_in_view`, so a right click does what Enter does (the value
  box, a sketch Fillet / Chamfer's corners).
- A digit, ".", "," or "-" typed with the view focused while a value box
  is open (`value_box_open`, through the panel's `value_box_hook`)
  emits `sketchValueTyped`; the panel puts it into the box
  (`lineEdit().insert`, over the selection) and focuses the box. Before,
  a click on the view after the box opened took the focus and the
  typed keys were lost.
- `_apply_dimension` calls `interpretText()` first: the boxes have no
  keyboard tracking, so `value()` lagged the text until Enter or a focus
  change, and a right click (or Enter in the view) applied the old value.

## The value box shows the value alone (0.58.0)

- `DimensionPopup._build` adds no name label ("Width", "Change
  length"...): the dimension it sits by says what it is. The name is the
  value box's accessible name and tooltip. The frame is
  `_POPUP_VALUE_WIDTH` (160 px: the spin box asks 140 for its largest
  value) wide, or `_POPUP_WIDTH` (220) for a distance, whose axis row
  needs it.

## Sketch definition bar, the value field without a frame (0.59.0)

- `constraints.freedom(entities, dims, cons)` -> `(free, total)`:
  `total` is the parameter count (`_pack`), `free` is total less the
  rank of the Jacobian of every residual `_constraints` gives (the
  dimensions, the constraints, the joined ends), by the same central
  differences as `solve`, rank from the SVD at 1e-6 of the largest
  value. So a constraint repeating another counts once, and the origin
  coincident takes the last 2.
- `ViewPanel._fill_sketch` adds `_freedom_bar` under the shape count:
  a `QProgressBar` (0..total, value total - free; `TEXT_STRONG` while it
  fills, `ACCENT` and "Fully defined" at 0: 0.60.0, before accent /
  green). `_sketch_freedom` caches the result by the
  sketch's `repr` (entities, dims, cons): the panel refills at every
  tool change and tap.
- `DimensionPopup`: no frame except for a distance (its axis row needs
  one): `_POPUP_BARE` (transparent, no border), no margins, 140 px, the
  mask cut to the field's 4 px corners (`_FIELD_RADIUS`). The look still
  restyles it (it takes a new sheet set by the code as its base).

## History bar (0.61.0)

`history.py`: `History` (the marker, no widgets, `plugin.history`) and
`HistoryBar` (under the 3D view in `CadDesignView`, a row of its own: the
view's bottom corners hold the gizmo and the status line). Tests:
`tests/test_cad_history.py`.

- **Steps** (`steps_of`): model3d in order, an extrude giving two (its
  sketch, itself), named as in the Browser; not the `nodes` entry nor a
  Part node's `combine`.
- **The marker is view state**, never in the design: `_at` is None (at the
  end) or (features built, the next one's sketch shown). A feature count
  rather than a step number, so `_moved` can keep it on its feature when
  the list grows or shrinks (a tool's OK, Delete, Undo, Redo, a node
  edit). Another design name puts it at the end.
- **What is built**: `plugin.build` cuts model3d at `count()`
  (`built`), and a preview through `built_draft`: up to the marker,
  always with the feature being set up. The STEP export is never cut.
- **New features go in at the marker**: every tool adds through
  `with_new(plugin, model3d, feature)`; a new tool must too, never
  `model3d + [feature]`. Never inside `node_view.graph_span`: the graph
  writes that part whole, so the index is at least its end. The edges and
  faces picked are those of the part shown, so they match that place.
- `reveal(index)`: editing a feature after the marker moves it there
  first. The bar is off while a sketch or a tool is open
  (`_tool_open`), and the Nodes view puts the marker at the end.
- The Browser greys the features after the marker, draws no plane or
  sketch of theirs, and draws the marker's own sketch step
  (`shown_sketch`).
- **Play**: `go(next)`, then `PLAY_MS` (600) after the `preview` build
  came back; a failed build stops it there. A step to a sketch builds
  nothing (`changed(False)`).
- A move waits `_HISTORY_MS` (80) before the build, so a drag over many
  steps builds once. Mounting bracket on the Pi 5: 0.05-0.11 s a step.
- `_Strip` paints the steps (up to hundreds, no widget each); in a scroll
  area without a bar, dragged sideways, kept on the marker.

## User Data: one menu a card, thin sliders (0.62.0)

- A card's ✎ ⚙ ✕ are now one ⋮ button; `UserDataPanel.menu_actions(pin,
  kind)` gives its entries. The `QMenu` is the panel's child: an action
  makes the cards again, and a menu owned by the card would go with it.
- `_Slider`: 4 px line, `_KNOB` 14 px circle. It handles the mouse
  itself, because Qt's needs the circle hit exactly and otherwise jumps a
  page (ten steps): a press within `_GRAB` (20 px) of the circle takes it
  without moving it, elsewhere brings it there. The value is still set
  once, on release.

## User Data wired to the nodes (0.63.0)

Replaces the chip beside an input (0.32.0) and the controls kept on a
node's own number input.

- **A number is a Number node** whose `value` the control sets
  (`{"pin": "number1.value"}`), wired like any other. No new node type:
  the compiler, the worker and Claude's tools see a plain Number. The
  canvas draws it as a card (`DesignNodeCanvas.set_data_cards`): no value
  input, "Width = 120" in its place, ⋮ in the title, its colour on the
  card, its wires and the inputs they go into (`ud.fed_by`).
- **Older parts**: `ud.adopt` puts a Number in front of each input that
  had a control, when the part is read (`load_graph`, and
  `load_user_data` for the controls). Both give the same nodes each time,
  so the saved part isn't touched until the next edit. `free_place` puts
  the card left of the node, where it covers no other.
- **Options take no wires**: their control stays on the input, shown as
  "operation = Name".
- **Group and colour** are keys of the control (`"group"`, `"color"`: an
  index in `theme.USER_DATA_COLORS`). There is no list of groups: a group
  is what its controls name, and `one_color_a_group` keeps one colour.
- `user_data_menu.py` has the ⋮ menu (`ControlMenu`) and the
  `SettingsDialog`, used by the tab and by the Nodes view. The Nodes view
  edits a copy (`_edit_user_data`), so a refusal leaves the graph alone.
- `ud.set_value` also checks the inputs the Number goes into: an input's
  own range no longer stops a wrong value, and the part would lose the
  node at the next build.
- The card's icon is `glyph:sliders`; a double tap on its text edits the
  value in place (`NodeCanvas.edit_value` takes a `node_text` pin, which
  has no dot), on an input's text it opens the tab (0.63.1).
- `NodesEditor.reload` keeps a card's place when it was moved since the
  last save and the change came from elsewhere (a slider): moving a card
  saves nothing by itself, so it used to jump back.

## Sketch colour and halo (0.64.0)

- The sketch lines were `ACCENT`, in Blue about as bright as the grid's
  lines. They now take `theme.CAD_SKETCH_COLORS[sketch_color]`
  (Settings › Design › Viewport; the view follows a save at once by
  changing its actors), `sketch_line_px` wide (`_sketch_width`; points,
  selection and hover follow it). The first default, full white at 3 px,
  was too much (0.64.1).
- White alone vanished over the light part, so each line and point has a
  `<key>_halo` under it (`_HALO_PX` wider, `cad_sketch_halo`).
- **Depth order**: everything lies in one plane, so the order is set by
  the coincident line offset (`CadView._nearer`): halo -4000, line -8000,
  marks on it (selected, hover, dimensions, badges) -12000. Without an
  offset, half the width of a line on a face seen at an angle went under
  the face. Give a new mark in `set_sketch_drawing` the local `over()`.

## Right column down to 360 px again (0.62.1)

The tabs' minimum width is the widest tab's, hidden ones included: the
Claude tab's example buttons asked 538 px, which held the column at 550.
`_ExampleButton` cuts its text to the width it gets. In a tab of this
panel, give no widget a minimum over 336 px (360 less the column's
margin; `test_right_column_fits_its_narrowest_width`). The app saves the
width under a new key (`interface/pages_width_design_panel`): the old
ones were that limit, not a choice.
