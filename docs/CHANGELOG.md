# Changelog

Newest first. Versions come from `cnc_ui/version.py`.

## Unreleased (after 1.0.1)

- **Install by hand.** The installation guide also gives every command, for
  those who prefer not to run `install.sh`.
- **Documentation website.** The docs folder becomes a website with a menu
  on the left and a search (Sphinx, Read the Docs theme), published by
  GitHub at each change. Its home page shows the real screen.
- **3D design is built in (CAD Kernel 0.65.0).** The CAD Kernel is part of
  the controller: nothing to install or enable, and it isn't listed in
  Settings › Plugins. Its CAD engine (about 1 GB) is still installed once
  per computer; one that is already there is kept. Without it, Design stays
  the 2D designer, with **Add 3D…** to say how to get 3D.
- **Samples and public copy.** The Onshape sample part is removed (it
  wasn't ours), and the real machine's configuration stays out of the
  public copy.

- **Lyemna's plugins are free software.** All five (CAD Kernel 0.64.2,
  Coolant 1.0.2, Mist 1.0.2, Operator 1.1.1, XHC 1.1.2) now have the
  controller's license, GPL-2.0-or-later with the plugin exception, instead
  of the commercial one, and come with the public copy. Nothing else in
  them changed.

- **Ready for an open-source release.** A new README and installation guide
  (`docs/INSTALL.md`), `install.sh` (checks the system, installs the
  missing packages, adds the simulation to the applications menu), and the
  GitHub files: tests on each change, a draft release on each version tag,
  security policy, code of conduct, issue and pull request forms.
  `tools/run_tests.py` runs the tests a few files at a time and shows known
  failures apart. Two samples that aren't ours stay out of the public copy.

- **Design: sketches easy to see over the grid (CAD Kernel 0.64.1).**
  Sketch lines are a soft white (dark on the White theme) instead of a
  blue close to the grid's, with a thin dark edge that keeps them
  readable over the part. Settings › Design › Viewport has their Sketch
  Colour and Sketch Line Thickness (0.64.1: softer and thinner by
  default).
- **Design: User Data card icon and value (CAD Kernel 0.63.1).** A User
  Data card has its own icon (three sliders). Double tap its value to
  type a new one in place; its slider is under ⋮ › Show in User Data.
- **Design: User Data wired straight to the nodes (CAD Kernel 0.63.0).**
  A User Data number is now a card of its own on the graph ("Width =
  120"), wired into every input that takes it; those inputs say "width =
  Width" in its colour. The card has the same ⋮ menu as its slider (Set
  value, Rename, Settings, Remove). Settings also gives a value a group
  and a colour: the User Data tab shows a group's values together under
  its name, and the slider, card and wires take the colour. Double tap
  the value on a node to go to its slider. Add menu › Add User Data makes
  a card on its own. Parts made before are converted when opened.
- **Design: a narrower right column (CAD Kernel 0.62.1).** The Browser's
  column goes down to 360 px again, and starts there, so the 3D view gets
  the room. A long button in the Claude tab had kept it at 550 px. Drag
  the bar beside it for another width; it is remembered.
- **Design: tidier User Data (CAD Kernel 0.62.0).** Each control has one
  ⋮ button with a menu (Rename, Settings, Remove) instead of three
  buttons. The sliders are longer and thinner, with a smaller circle that
  a finger can still take from beside it; a tap on the line brings the
  circle there.
- **Design: History (CAD Kernel 0.61.0).** A bar under the 3D view shows
  the part's steps in the order they were made (sketches, extrudes,
  fillets, chamfers, planes), with a marker to drag back and forward,
  step and Play buttons. The part shows as it was at the marker, and a
  new feature goes in there. Double tap a step to edit it; press and hold
  (or right click) for Suppress and Delete.
- **Faster start in the Desktop layout.** The first picture comes after
  7-8 s instead of 16-17 s on the Pi 5 (the controller's own part, without
  LinuxCNC's). Small text is now enlarged as it is set, instead of by
  styling every button and label a second time (`ui_density._TextFloor`).
- **3D views turn, pan and zoom more smoothly.** Smooth Lines pauses while
  the view moves and comes back 0.2 s after it stops: about 38 ms a frame
  instead of 65 ms on the Pi 5.
- **Design: definition bar colours (CAD Kernel 0.60.0).** The sketch
  definition bar fills in white (dark on the White theme) and turns the
  theme's blue when the sketch is fully defined.
- **Design: sketch definition bar, size field without a frame (CAD
  Kernel 0.59.0).** The sketch panel shows how defined the sketch is: a
  bar that fills with each dimension and constraint, green with "Fully
  defined" when nothing can move, else the degrees of freedom left. The
  size box by a dimension is now the value field alone.
- **Design: the size box shows only the value (CAD Kernel 0.58.0).**
  No "Width" / "Length" name in the box by a dimension, and a narrower
  box that hides less of the sketch.
- **Design: confirm a sketch size with Enter or a right click (CAD
  Kernel 0.57.0).** While drawing, the size box (Size new shapes) and a
  dimension's value box take a right click (without moving) as Enter.
  Numbers typed after a click on the 3D view now go into the box, and
  the value applied is the one typed, not the one before.
- **Design: Properties Panel colour (CAD Kernel 0.56.0).** Settings ›
  Design › Viewport › Properties Panel: the panel over the 3D view with
  a sketch's options and a feature's values, and a dimension's value
  box, in the theme's colours (default) or white. Theme › 3D View
  Panels now colours only the buttons over the view.
- **Design: hide the Browser, Pan and Full screen on the node graph
  (CAD Kernel 0.55.0).** A toggle at the right end of the top bar (in
  Design) hides or shows the Browser column, as the HAL page's toggle
  does. The node graph has a **Pan** button after − + Fit (a drag on
  empty space moves the view; the HAL graph has it too) and a **Full
  screen** button after Quit Nodes (the graph alone in the window). The
  Design graph opens with its map and the new **View ▾ › Details** box
  (the selected node's info) hidden. Fixed: the Design 3D view's
  Orbit / Pan / Zoom column showed a background in the Desktop layout,
  and a light line ran over the Browser's tabs.
- **Fixed: the controller no longer fails to start without
  `PySide6.QtOpenGLWidgets`.** On Debian that module is its own package
  (`python3-pyside6.qtopenglwidgets`), and without it the UI stopped at
  import. The 3D views now fall back to VTK's native widget and the log
  names the package to install (`docs/dev/install.md`).
- **Fixed: a crash restyling widgets in the Desktop layout.** The
  small-text filter (`ui_density`, active below scale 1) restyled a widget
  from inside that widget's own `setStyleSheet`; it now raises the text
  right after, from the event loop (first shows stay immediate).
- **Fixed: crash reports blamed the wrong place.** They took the first
  frame of any thread (an idle CAD Kernel reader thread was named); now
  only the crashing thread ("Current thread").
- **Panel Colour for the 3D view.** Settings › Theme › 3D View Panels
  (picture cards, like the keyboard's) makes the camera buttons over the
  3D view stand out: White (default, for the dark themes), Dark (for
  the White theme), Gray or Theme colour. It colours the view buttons
  (Top, Front, Side, Perspective) and the Orbit / Pan / Zoom / Fit /
  Reset buttons; Clear / View / full screen and the tool slots keep the
  theme's colours. It applies at Save, in every layout (Desktop
  included). The same choice colours the Design view's
  floating panels (CAD Kernel 0.54.1), so Settings › Design › Viewport
  no longer has its own Panel Colour. The view bars and the
  navigation column have no background now: only their buttons show
  over the 3D view.
- **Double-tap Perspective to see the whole machine.** The 3D view's
  Fit and Reset buttons are gone (a view button already fits the
  program, and Reset was Perspective again). A double tap on
  Perspective frames the machine's full travel. In the Design view it
  frames the whole part with the origin (CAD Kernel 0.54.2), and Fit /
  Reset are gone there too.
- **Settings opens on Interface**, then on the page you used last
  (remembered across restarts).

- **Fix: a running program's progress stopped on its first arc.** In a
  program with G2 / G3 moves (for example `drill1.ngc`, line 14
  `G03 I-.55 J0`), the highlighted line in the G-code view, the grey
  part of the path and the remaining time stopped at the first arc while
  the machine went on. The 3D view now counts the program the way
  LinuxCNC does, one move per arc, so they follow the tool to the end.
- **Job Progress: program lines, and as wide as the Play bar.** Lines
  shows the program line running and the file's line count, as the
  G-code view numbers them (`80 / 1682`), not path points
  (`2361 / 54508`). The card now has the width of the Play / Pause /
  Stop bar under it.
- **Fix: the controller crashed on New part or when a project tab
  closed.** Each project tab's ✕ button was deleted by Python right
  after it was made, while the tab bar still used it; the next tab
  change crashed (segmentation fault). The button now belongs to the
  tab bar, as the Problems badge in the machine panel already did.
- **Projects in Design: a project file, tabs and a Start page.**
  - A project file (`.lyp`, in design_files) keeps everything in the
    scene: the plate and 2D features, the 3D features (classic: sketches
    with their dimensions and constraints, extrudes, fillets, planes;
    or the node graph with its User Data), the view shown, and a picture
    of the part taken at Save. Checked as untrusted input on open,
    written atomically. Older `.lyd` designs open as a new project.
  - In Design and ncCam the top bar shows **File** (New Part, Open…,
    Import…, Save, Save As…, Close Project, Start Page; Ctrl+N / O / S /
    Shift+S / W), **Save**, **Undo**, **Redo**, **Start**, a tab per
    open project (" *" while unsaved, ✕ to close, asks when unsaved) and
    **+**, in place of the machine's name and the newest problem. Each
    tab keeps its own edits and Undo, also through a theme change.
    Quitting with unsaved projects asks first.
  - **Start page** (Design with no project, or Start): New part, Open…,
    Import… (a `.lyd` into a new project, a STEP part into ncCam), New
    assembly and New drawing (marked Soon), Recent projects with their
    pictures, and two samples: **Mounting Bracket** (classic
    modelling) and **Mounting Bracket (Nodes)** (the same part as a node
    graph, its sizes and chamfers as User Data sliders), with a chamfer
    round the top and on the holes, opened as unsaved copies.
  - **Start** sits right after the Lyemna name in Design and ncCam.
  - Nodes: a Rectangle has its own **fillet** and **chamfer** (all four
    corners, or those of a Corner Selection wired into its
    **selection**); the node Mounting Bracket's plate uses it.
  - Nodes: **Merge Sketches** joins any number of sketches into one
    (the branches of a sketch back together, for one Extrude): one
    **sketch** pin takes several wires, drawn as a tall slot. The node
    Mounting Bracket's plate uses it: its outline and its holes, one
    Extrude.
  - Nodes: while a node has a problem, the part shows the nodes that
    work (it kept the last graph that worked: a removed node stayed in
    the 3D view and the Browser). Merge Sketches and Combine Bodies
    take one wire too.
  - Nodes: **Combine Bodies** makes one body of any number of bodies
    (one **body** pin, several wires), and the **Part** node makes the
    part's body: several bodies wired in become one, named after the
    Part, the one body in the Browser. The node Mounting Bracket's boss
    is a ring body combined with the plate there.
  - Nodes: a Circle has a **ring** input: a second circle round the
    same centre, outside above 0 (no limit), inside below 0 (less than
    the radius): a ring, a tube when extruded.
  - Nodes: Fillet and Chamfer have a **shapes** input: wire a sketch in
    and only the edges over its shapes are taken (the plate's outline
    chamfered 1.5 mm, its holes 0.8 mm, from one Extrude).
  - Nodes: **Quit Nodes** at the top right of the graph, after View ▾.
  - The Lyemna chip is `#e4e7ec` in every theme, the head filled dark
    blue (white in the White theme).
  - The 3D view's Orbit / Pan / Zoom column has no panel behind its
    buttons.
  - In Design and ncCam the machine readouts (problems, CPU, RAM, unit,
    MPG, Probe, TLS, Wi-Fi, Bluetooth, clock) and the machine's name
    hide, and the version shows on the right.
  - The Design page's New / Open / Save / Undo / Redo buttons moved to the
    top bar; its name field names the project.
  - CAD Kernel plugin 0.53.0: its Design view gives the top bar's Undo /
    Redo the same steps as Ctrl+Z / Ctrl+Y (the sketch's while
    sketching).
  - CAD Kernel plugin 0.54.0: a **Workspace** group first in the 3D
    toolbar: its button shows the one in use and opens Design (the
    default), Nodes (**Quit Nodes**, top right of the graph, goes back) and Drawing
    (Soon); "Sketch ▾" under **New Sketch** opens Sketch and 3D Sketch
    (Soon). The right column has no "3D Model" title or Undo / Redo
    (the top bar's); User Data cards take one row each; the Orbit / Pan
    / Zoom column follows the Panel Colour (the toolbar keeps the
    theme's). **Export STEP…** moved into the top bar's File menu; the
    corner buttons are gone. The view bar and the navigation column are
    icons on every layout (Numbers as "123"), the view bar's dark on the
    White and Gray looks; edge numbers no longer hide in the part; the
    White and Gray panel looks keep titles and disabled fields
    readable.
  - `tools/make_project_samples.py` builds the samples and their
    pictures. Docs: `docs/dev/projects.md`, `docs/user/part-designer.md`
    (Projects), `docs/user/top-bar.md`. Tests: `tests/test_project.py`.

- **HAL section: Link HAL file as container.** A new button beside
  Load HAL file as container.
  - The file isn't copied: it stays its own `HALFILE` in the machine's
    ini, loaded with TWOPASS, so one file can serve several machines.
  - A confirmation lists every change first: TWOPASS turned on, the
    `HALFILE` line, the file's components renamed from its name
    (`lamp-and2-0`), and the machine's `count=` loads of the same
    components written as `names=` with the same names (TWOPASS can't
    mix the two). Each file is kept as `.bak`; the ini is written last.
  - Refused, with the reason, for files using screen pins (POSTGUI),
    names already taken, or anything LinuxCNC would refuse once linked.
  - POSTGUI_HALFILEs are no longer treated as TWOPASS files: they run
    line by line, so a component they load again is an error.
  - Docs: `docs/dev/hal-nodes.md` (Containers), `docs/user/hal.md`
    (Containers). Tests: `tests/test_hal_graph.py` (`LinkTest`).

- **HAL section: TWOPASS.** The editor reads the ini's `[HAL] TWOPASS`
  (common on Mesa configurations).
  - Without it, a line using a component above its `loadrt`, or a
    component loaded twice, is an error in Problems (LinuxCNC refuses
    both), with the file and line of each.
  - With it, repeated `loadrt` lines are merged as LinuxCNC does:
    `count=` summed (later files numbered on), `names=` joined, a mix
    of the two refused. Adding a component grows the last `loadrt`
    line, so no other file's instance numbers change; removing one
    edits the line that loads it.
  - Docs: `docs/dev/hal-nodes.md` (Checks), `docs/user/hal.md`
    (Problems). Tests: `tests/test_hal_graph.py` (`TwopassTest`).

- **Plugin zips: `tools/make_plugin_zip.py`.**
  - It packages a plugin folder as the `.zip` that Settings › Plugins ›
    Install from .zip… takes. By default it packages the page example
    (`plugins/operator_page-1.1.0.zip`); `--all` packages every example
    and `--out` picks the folder.
  - Each zip is reproducible (same sources, same SHA-256), is checked
    with the app's installer before it is written, and is written
    atomically.
  - Docs: `docs/plugins.md`. Tests: `tests/test_make_plugin_zip.py`.

- **Setup wizard: the 3D view shows again.** The wizard is a see-through
  dialog window, and the 3D view's picture came out see-through in it:
  the window behind showed in its place. A dialog holding a 3D view is
  now opaque (`FramelessDialog.SEE_THROUGH = False`) over a darkened
  snapshot of the window behind (X11 and now Windows; plain dark on
  Wayland).

- **Settings › Design › Viewport (CAD Kernel 0.52.0).** A new Settings
  page for the Design section's 3D view:
  - Panel Colour: everything over the 3D view (the sketch panel, the
    dimension value box, the Top / Front / Side bar, the status line,
    Export STEP and Nodes; the Orbit / Pan / Zoom column stays) in the theme's colour, gray, or white
    (dark text; coloured buttons keep their colours). The dimension
    values keep their dark chip.
  - Dimension Colour (violet, sky blue, magenta, yellow, white, dark
    gray) and Dimension Text Size (10 - 28 px).
  - Toolbar: the Model / Sketch toolbar under the 3D view (default) or
    above it.
  - Applied at Save, at once. Docs: `docs/dev/cad-kernel-plugin.md`,
    `docs/user/plugins.md`, `docs/web-simulator.md` (Settings panel
    pages). Tests: `tests/test_design_view_config.py`,
    `tests/test_cad_kernel_plugin.py`.

- **Sketch: shapes held on the origin, plain dimensions (CAD Kernel
  0.52.0).** A shape started on the origin (snapped) is held there with
  a Coincident constraint: a centre rectangle drawn from the origin
  keeps its centre on it, and the width and height typed next grow it
  on both sides. The dimension values are drawn in the dimension's own
  colour (as its arrows), not bold, and the value box no longer shows
  "Enter to apply · Esc to cancel". Docs: `docs/dev/cad-kernel-plugin.md`,
  `docs/user/plugins.md`. Tests: `tests/test_cad_kernel_plugin.py`.

- **Nodes: icons in the menus (CAD Kernel 0.51.1).** The list that opens
  when a wire is dropped on empty space, the Add submenus and the
  search results show each node's icon, as on its card. The right-click
  menu's entries have icons too (Add Values… Add Output, New Empty
  Group, New Note, Arrange, Fit view), in the HAL graph as well (Nodes
  Commander, Add Input / Output / Component, New Monitor, New Lamp).

- **Nodes: Construction and copies at points (CAD Kernel 0.51.0).** A
  new **Construction** node (Add Sketch): wire a shape into it and the
  shape becomes a guide, drawn dotted in green with a dot at each of
  its points, never extruded. It can also keep the shape and add a
  guide copy, moved in or out (offset). Its points (corners, centres or
  all) wire into a Rectangle's or Circle's new **points** pin, which
  draws the shape at every point: a hole in each corner of a plate,
  holes at circle centres. Change a size and the copies follow. Claude
  knows the node too.

- **Claude tab without an API key (CAD Kernel 0.50.0).** When Claude
  Code is installed on the computer and logged in with your Claude plan,
  the Claude tab uses it, so there is nothing more to pay. Claude Code
  gets only the design tools: no files, no shell, never the machine. It
  remembers the conversation and shows its steps ("Reading the part…",
  "Setting the graph…"). Without Claude Code, the tab uses an API key as
  before. This is meant for your own use on your own computer.

- **Design: chat with Claude in the app (CAD Kernel 0.49.0).** A
  **Claude** tab beside Browser and User Data: write what to make or
  change, and Claude builds the part as a node graph. You see the
  conversation, "Fixing the graph…" while it corrects itself, and "Part
  updated" after each change (Undo takes it back). It works with the
  Nodes view closed and has examples to start from. It replaces the
  one-question Ask Claude button under the Nodes view.

- **Design with Claude Code, no API key (CAD Kernel 0.48.0).** Claude
  Code on the same computer can build the part in the running
  controller: it reads the node types, sets the graph, looks at the 3D
  view, and can Undo. It uses your Claude Code plan, so you don't need
  to buy an API key. The link is private to your user account on that
  computer (no network port) and reaches only the part's drawing. The
  folder's `.mcp.json` sets it up.

- **Design: Ask Claude builds a part from your words (CAD Kernel 0.47.0).**
  In the Nodes view, **Ask Claude…** under the graph: describe a part
  ("a plate 120 × 80, 10 thick, a 6 mm hole in each corner") or a
  change ("make it 15 thick"), and Claude makes the node graph. The
  part follows at once, and Undo takes it back. It uses your own Claude
  API key (Key…, kept on the controller for its user only). The Claude
  software (pinned, about 50 MB) is installed into the plugin's folder
  the first time. Only your words and the graph are sent. The value
  prompts can now hide what is typed (the key shows as dots).

- **Desktop layout: no on-screen keyboard in the value prompts.** The
  windows that ask for a value or a name (the setup wizard's fields,
  Rename, the tool library...) had their own keyboard even in the
  Desktop layout; there you now type on the real keyboard.

- **Machine setup wizard: clearer 3D view.** The travel's lengths are
  drawn as dimension lines beside the machine ("X 1200 mm" in front,
  Y on the right, Z at the back left), as the Design view draws its
  dimensions: violet lines with arrowheads, the value in the middle on
  a chip. "-X" and "+X" (and Y, Z) past each line's ends, in the axis
  colour, show which way is plus; a home icon marks where the machine
  is once homed. The travel box is in the main 3D view's machine-bounds
  blue. Motors take
  their axis' colour (red X, green Y, blue Z, as the axis gizmo); the
  step's motors are ringed in orange. Nothing is see-through any more.
  Motor and switch names are small labels of a fixed size on screen
  (they grew huge when zoomed in), never hidden behind the frame, and the home switches' names no longer pile up in their
  corner. A drag orbits or zooms the view, never pans it. The travel
  box, which was never drawn, now shows.

- **Machine setup wizard and first-start welcome.** A new controller
  asks which machine it drives: set one up, open an ini, try the
  simulator or keep the running one. The wizard describes the machine
  in ten steps (machine type, connection, travel, motors, switches,
  homing, spindle, probe / TLS, safety, review). A 3D model of it is
  drawn as you go, highlights each step's parts, and plays the sweep and
  the homing. It writes a LinuxCNC configuration to `machines/<name>/`
  for the simulator or EtherCAT (CiA402 drives, Beckhoff terminals,
  E-stop chain with the bus state, drive faults, Z brake). Read the bus
  fills the drives and terminals. Read an existing ini fills every step
  from it: the R1325 reads back whole. Settings › Setup shows the
  running machine from its ini and opens it in the wizard. "Start it
  now" restarts with the new machine. Parallel port and Mesa come next.

- **CAD Kernel 0.46.0: Selection nodes, choices from a list.** The
  numbers of a Fillet / Chamfer node can be typed again (they were
  refused). Corner Selection and Edge Selection hold a choice of corners
  or edges and feed it to several Fillet / Chamfer nodes through their
  new selection pin. A choice (corners, edges, operation) is picked from
  a list: double-tap it, or drag from its pin.

- **CAD Kernel 0.45.0: Fillet and Chamfer nodes, and Numbers in 3D.**
  Sketch Fillet / Sketch Chamfer round or bevel a sketch's corners (all,
  the last shape's, or by number); Fillet / Chamfer round or bevel a
  body's edges by rule (side, start, end, feature, all) or by number.
  The rule is worked out again at every build, so a fillet stays on its
  edges when a size changes. The 3D view's **123** button shows the
  edges' and corners' numbers; tap a Fillet node to see the numbers of
  the body going into it.

- **CAD Kernel 0.44.0: picked corners and edges in a list you open.**
  Sketch Fillet / Chamfer's corners and 3D Fillet / Chamfer's edges
  show as "▸ N CORNERS" / "▸ N EDGES" with Clear, closed by default, so
  the size and OK stay in sight. Tapped open, the list scrolls after
  five rows and each row's ✕ is smaller; it stays open and in place
  while you pick or drop.

- **Camera speed and smooth motion (Settings › 3D View › Camera).**
  Orbit, pan and zoom speed (25-300 %), and Smooth Camera: the view
  glides on after a quick drag and slows down (Glide After Release,
  0-100 %), and a wheel zoom slides in instead of jumping. The same for
  the machine's 3D view, ncCam's and the CAD Kernel's Design view,
  applied at Save. Timed by the clock, so it feels the same on the Pi.
  `cnc_ui/camera_config.py`, `ModalInteractorStyle` in `viewport3d.py`.

- **Desktop layout: fields, hover and pages drawn right again.** At
  Desktop's 0.8 size the new composited 3D view put the whole window in a
  mode where Qt 6.8 redraws small changes wrongly: a value field (the
  CAD Kernel's Radius or Chamfer) seemed not to change, a hover colour
  stayed on the page buttons, pieces of the old page stayed after a page
  change. Desktop (and any fractional scale) now uses VTK's own 3D widget,
  as before; Landscape and Portrait keep the new one.
- **Faster start and theme change.** The window is built in 2.7 s on the
  Pi instead of 7.9 s, and a new theme (or path colours) applies in
  about 4-5 s instead of 23 s. The number fields lose their arrows
  through a style instead of a filter on every event of the app; the HAL
  hints' tooltip filter sits on its buttons only; the old screen is
  deleted before the new stylesheet goes in; pages are built in their
  places instead of moved there; the tool rack sets only the styles that
  changed; theme_reload keeps its import graph (`theme-imports.json` in
  the state folder). Nothing looks different.
- **Screen layout switches in under a second, with no glitch.** Landscape,
  Portrait and Desktop are now the same widgets rearranged (one splitter
  turned, only the page buttons made again) instead of a rebuild of the
  whole screen: 0.07-0.32 s on the Pi instead of up to 30 s, also while a
  program runs; the 3D view keeps its scene and camera. The 3D views
  (machine, ncCam, CAD Kernel) are no longer native windows
  (`widgets/vtk_gl_widget.py`), so no old panels stay on the screen;
  `LYEMNA_VTK_NATIVE=1` brings VTK's native widget back.
- **Zoom and Desktop's size apply at the next start.** The live scale
  (Qt's private `setGlobalFactor`) is removed: the note says "the new size
  comes at the next start", with Restart now where it is safe.
- **CAD Kernel plugin 0.43.0:** its 3D view uses the controller's
  composited VTK widget (VTK's own on an older controller).
- **An error in the controller's code at start is explained too.** A
  file that can't load (a typo, a broken update) used to stop the start
  with a traceback in the terminal only. Now the problem window opens:
  "A file of the controller has an error", with the file and line marked
  in the log. The log view scrolls to the marked lines.
- **Logs, problem window and bug reports.** When the controller can't
  start, closed by itself last time, or hits an error it did not expect,
  a window says what happened, why and how to fix it, names the file and
  line, shows the log with those lines marked, opens the matching Help
  section, and sends a bug report (saved report + an e-mail in the
  operator's mail program to contact.lyemna@gmail.com, or to a plugin's
  author). `python3 main.py` now runs LinuxCNC on a pty and explains a
  failed start itself (HAL file and line, EtherCAT master, permissions)
  instead of LinuxCNC's error window. New Settings › Logs: problems
  found, the log (All / Warnings / Errors), the report address, Report a
  Problem…, and in Developer mode sample problems, a Python error and a
  real crash (refused while the machine is on). Logs are private to the
  user (`~/.local/state/lyemna`). Plugins: `"contact"` in `plugin.json`,
  `context.report_problem(text, why, fix)` and
  `context.add_problem_rule(...)` (`docs/dev/logs-and-reports.md`).
- **CAD Kernel plugin 0.42.1: no selection box in 3D Fillet / Chamfer.**
  A drag on the part view always turns it again; edges are picked by
  hover and tap only. (The sketch's Fillet / Chamfer keep their box.)
- **CAD Kernel plugin 0.42.0: 3D Fillet / Chamfer without modes.** As
  in the sketch: the Edge / Chain / Face / Body and Add / Remove buttons
  and the hints are gone. On an edge the pointer lights its tangent
  chain, on a face all its edges; a tap picks (or drops). A drag from
  an empty spot draws a selection box: left to right the edges wholly
  inside, right to left every edge it touches.
- **CAD Kernel plugin 0.41.0: a shorter sketch panel.** Gone from the
  floating panel: the DIMENSION section (its hint and Delete / Cancel /
  OK: the value box by the dimension takes Enter / Esc, also from the
  on-screen keyboard), the "Type the width, then Enter…" hint while
  sizing a new shape (and the other dimension hints), the mode's name
  under the mode icons (still the tooltip) and the "Line type" label
  over Normal / Construction.
- **CAD Kernel plugin 0.40.0: sketch Fillet / Chamfer without modes.**
  The Corner / Shape / All and Add / Remove buttons and the hints are
  gone, leaving room for the sketch. What is under the pointer decides
  and lights up first: near a corner, that corner; on a line or a
  rectangle's side, all its shape's corners. A tap picks (or drops).
  A drag from an empty spot draws a selection box: left to right the
  corners inside it, right to left also all the corners of the shapes
  it touches.
- **One Reset to Default for every Settings page.** At the bottom of
  the Settings list of pages: it resets the page picked, after a
  question (filled in, kept with Save; the Sidebar page at once). New
  resets for Theme and for the whole 3D View page (every tab, Tools
  too). The Interface, Radial Menu, ATC, Probe, TLS and Sidebar pages
  lose their own reset button; greyed out for pages with nothing to
  reset.
- **Settings › Sidebar: drop zones you can see.** SIDEBAR and AVAILABLE
  have their own background and a dashed border, which turns to the
  accent colour while a drag can land there and fills under the finger.
  A "Drop here" (+) place under the last sidebar button, and a hint with
  an arrow to the sidebar in AVAILABLE.
- **Full-screen plugin pages.** New `plugin.json` key `"page_layout":
  "full"`: a plugin's sidebar page gets all the room right of the
  sidebar (no 3D view, no Spindle / Feed / Main while it is open). While
  a program runs the usual layout comes back, so Pause and Stop stay at
  hand. The **Operator** example (1.1.0) uses it, in two columns
  (position and machine buttons | MDI script).
- **Settings › Sidebar in two parts.** SIDEBAR shows the sidebar as it
  is; AVAILABLE holds the buttons not in it. Tap a button in AVAILABLE
  to add it at the bottom, or drag it to the spot you want (a line shows
  where); drag sidebar buttons up or down to move them; tap one, or drag
  it to AVAILABLE, to take it away. Replaces the Shown / Hidden and
  ▲ ▼ rows. New `sidebar_config.place()`.
- **Custom sidebar and sidebar page plugins.** Settings › Sidebar shows
  or hides each sidebar button and moves it up or down (applied at once;
  Settings always stays; Reset to Default). A plugin can add a section
  of its own with `create_sidebar_page()`: a sidebar button (its name and
  icon) and a page in the right column. New `context.ui` gives plugins
  the app's own widgets: the DRO (`status`; Zero with `mdi`), the G-code
  editor, buttons, action buttons, labels, app icons, theme colours and
  styles, the confirm box. Example plugin **Operator**
  (`examples/plugins/operator_page`): DRO, an MDI script in the editor
  (Run Line, confirmed), Mist / Flood, Safe Z. Docs: `docs/plugin-api.md`
  (every call, with examples), a step-by-step in `docs/plugins.md`,
  `docs/dev/sidebar.md`. More than 13 sidebar buttons share the same
  height, so the window doesn't grow.
- **CAD Kernel plugin 0.39.0: sketch Fillet and Chamfer pick corners
  first.** As in 3D: a selection mode **Corner** (one corner), **Shape**
  (all the corners of the tapped rectangle or chain of lines) or **All**
  (every corner of the sketch), with the corners a tap would take lit
  under the pointer; **Add** / **Remove**; the picked corners listed,
  each with a ✕; the radius / distance with its **OK** beside it (Enter
  too). The corners are rounded together at OK, all or none (one Undo
  step), with an orange preview before; before, each tap rounded one
  corner at once.
- **CAD Kernel plugin 0.38.0: Fillet and Chamfer select edges by
  chain, face or body.** The panel has a selection mode: **Edge** (one
  at a time), **Chain** (an edge and every edge that runs on smoothly
  from it), **Face** (tap a face: all its edges) or **Body** (tap the
  part: all its edges); the 3D view lights everything a tap would take.
  **Add** / **Remove** say whether a tap adds or drops edges. The picked
  edges are listed in the panel, each with its own ✕ to remove it. The
  size has its own **OK** beside it, and Enter (in the field or in the
  3D view) applies it. The kernel now sends each edge's faces and
  tangent chain with the mesh (checked by the app).
- **CAD Kernel plugin 0.37.3: dimensions stay where they were put.** A
  dimension's distance from its shape is kept in mm once it is added:
  it no longer moves away from the shape when you zoom out (it was a
  fixed number of pixels). A rectangle's width stays outside it when its
  height changes later.
- **CAD Kernel plugin 0.37.2: dimensions drawn as on a drawing.** The
  value sits in the middle of the dimension line, in a break in it, with
  no frame; the lines are thinner (1 px); extension lines start a little
  off the shape and run a little past the line; a new dimension sits
  48 px from the shape. The Dimension tool puts a rectangle side's
  dimension on the side tapped at once (it showed below or right first,
  then jumped). The value box's corners no longer show red specks over
  the 3D view.
- **CAD Kernel plugin 0.37.1: dimension box and spacing.** A new
  dimension sits farther from its shape (36 px, was 18); the value box
  has a plain border instead of the orange one, and its name and value
  on one row.
- **CAD Kernel plugin 0.37.0: size a shape as soon as it is drawn.**
  A rectangle just drawn asks for its width in a box by it, Enter goes
  to its height, Enter again sets both (a circle: its diameter, an arc:
  its radius, a line: its length). Esc, or drawing on, keeps the size
  as drawn. A centre rectangle keeps its centre. Sketch panel › Size
  new shapes turns it off.
- **CAD Kernel plugin 0.36.0: one User Data value for several inputs.**
  Right-click a number input in the Nodes view (or drag a wire from it)
  › **Use User Data** › a value already there: a Number node holding it
  is wired into both inputs and the control moves to it, so an Offset
  Plane can start where the Extrude ends and follow its distance.
- **No more empty "main.py" window** at start and at every Settings
  Save that rebuilds the UI: the HAL section's Examples button
  (Developer mode on) and its HAL text panel were shown before they had
  a parent, so each opened as a window of its own.
- **A little less work in each UI rebuild** (theme, layout): the
  G-code text size bars no longer write the settings file while they
  are built, and the section and Settings pages go straight into their
  place instead of being styled twice.
- **Desktop (mouse) screen layout.** Settings > Interface > Screen layout
  has a third choice for a monitor with a mouse and a keyboard: the
  Landscape arrangement, the whole UI at 0.8 (Qt's own scale, applied at
  the next start), small text kept at least 11 px on the screen, the 3D
  view's buttons as icons, Play / Pause / Stop with the label beside the
  icon, the tool rack at its full size, and no on-screen keyboard.
  The window fits a monitor 768 px tall (`cnc_ui/ui_density.py`).
- **UI zoom: Ctrl + / Ctrl − / Ctrl 0** (and Settings > Interface >
  Zoom), 60-150 %, in every layout, **live** (about 1 s, no restart, the
  screen frozen meanwhile; waits while a program runs). The first live
  version left black blocks and parts of the old picture: the native
  windows (3D view, its panels) are now resized with it. Choosing or leaving Desktop changes its
  size live too. Qt's scale is changed through its own
  `QHighDpiScaling::setGlobalFactor` (`ui_density.apply_live`), with the
  next start as the fallback (`interface_config.load_zoom`,
  `widgets/zoom_note.py`).
- **HAL page: larger file names** (14 px, text colour).
- **Fewer app-wide event filters:** the HAL hint filter was added again on
  every UI rebuild and never removed; the machine panel's filter and the
  text floor now cost almost nothing for the events they don't handle.
- **3D view: the orientation gizmo keeps its size.** 160 px square in
  the bottom-left corner, as in the Design view; it was a fraction of the
  view and grew with a large window (`Viewport3DWidget.GIZMO_PX`).
- **Bottom panel: Feed / Speed no longer stretches.** It stops at 560 px
  and Spindle, Feed / Speed and Main sit centred (`FixedSideWidget.TFS_MAX_WIDTH`).
- **`tools/dev_plugin.py` on Windows:** when the data folder's link can't
  be made (no symlink rights), the data stays in `plugins/.<id>.data`
  instead of being left in the cache, where the plugin couldn't find it.
- **CAD Kernel plugin 0.35.4: Desktop layout.** Toolbar names measured
  in their real font, so they no longer overlap or get cut when the
  controller raises small text; the Design view's Top / Front / Side /
  Perspective and Orbit / Pan / Zoom / Fit / Reset buttons are the
  machine view's icons (40 x 36) in Desktop.
- **Developer mode; HAL section › Examples.** New Settings › Interface ›
  Developer mode (off by default). With it on, the HAL section has an
  **Examples…** button: the HAL examples with each one's summary and
  wiring or node drawing. **Open** shows one as nodes; **Load into running
  HAL** adds it to the HAL running now (after a confirmation, until
  LinuxCNC stops), then opens it. Load is refused with the reason when
  LinuxCNC isn't running, a program runs, the ini already loads it, it is
  a complete file, it needs `esp32_io.hal`, or the running HAL already
  has one of its modules. Only the example folders' own files can be
  loaded this way. The sim ini now loads the stack light example at
  start.

- **HAL examples: one folder each, with wiring and node diagrams;
  stack light with STOP / RESET / RUN buttons.** Every example is now
  `examples/hal/<name>/<name>.hal` with a `README.md` (what it does, how
  to wire, load and try it), a `graph.svg` of its nodes and wires and,
  when it uses real parts, a `wiring.svg`; the index is
  `examples/hal/README.md`. The diagrams are made from the `.hal` files
  by `tools/make_hal_example_diagrams.py`, and `tests/test_hal_examples.py`
  checks they are up to date. New `esp32_stack_light`: an industrial
  red / yellow / green tower on the ESP32 board (GPIO 17 / 18 / 21) and
  three buttons that work beside the screen's and the pendant's: STOP
  (GPIO 9, software E-stop), RESET (GPIO 10, E-stop reset then machine
  on) and RUN (GPIO 11, run, or resume when paused). Red = E-stop, red
  blinking = an error in the log; yellow = on and ready, yellow
  blinking = E-stop released but machine off; green = running, green
  blinking = paused. Three LEDs, or a real 24 V tower through a
  ULN2803A. New HAL pin `lyemna-ui.error` (on with a LinuxCNC error or
  operator error, off at the next machine on or run). `lyemna_sim.ini`
  lists both ESP32 examples. The ESP32 tests no longer depend on which
  examples the sim ini loads. HAL section: a file opened on its own no
  longer shows a pin it `unlinkp`s as "already in signal" (it may net
  it again), nor "Nothing writes" on a machine signal the machine's
  files write (`esp1-in-03`, `pendant-run`).

- **HAL section: connections take the standard signal names.** In a
  HAL file made on its own, the machine's signals show on its nodes'
  pins (the ESP32 board's `esp1-out-01`…), and a wire to such a pin
  takes that name by itself: the file joins the signal and never wires
  the board's pin a second time. An Input node wired to an output
  becomes that output's signal (Set 1 drives it), a Lamp on an input
  shows its signal at once, and a signal the machine already writes is
  refused with the writer's name. A complete file names its new
  signals the same way.

- **HAL section: Input nodes on the running HAL; ESP32 standard
  signals.** An Input node's Press / Set 1 / Set 0 now also work with
  LinuxCNC running and Live values on: they set the real signal (after
  one "Allow changes" question; not saved). `esp32_io.hal` gives every
  board pin one signal (`esp1-in-00`…, `esp1-out-00`…, `esp1-led-*`,
  `esp1-touch-*`, `esp1-adc-*`, `esp1-boot`, `esp1-connected`): a Lamp
  on an input works at once, each output is an Input node to switch by
  hand, and other files join these signals. The board file's demo wiring
  is gone, and the push button example joins the signals. A signal with
  a `sets` value and a writer pin is no longer drawn as an Input node
  ("2 writers").

- **HAL section: self-wired nodes split, Pins list and HAL tree fixes.**
  A node wired to itself (the ESP32 board's button to its own LED) is
  drawn as an outputs card and an inputs card side by side, so its
  wires go straight across instead of looping round it. With Live
  values on, the Pins list called every pin "(wired)" and Hide unused
  did nothing (a live value counted as a value set in the file); live
  values now show in value boxes and those pins can be hidden. The HAL
  tree no longer closes its folders at each live read.

- **ESP32 test I/O in the simulator, push button example.**
  `lyemna_sim.ini` loads `esp32_io.hal` and
  `examples/hal/esp32_push_button.hal`: a button on GPIO 7 turns the LED
  on GPIO 15 on and off. The manual lists the parts from an Arduino
  starter kit and the wiring. Without the board, the sim starts as
  before (the inputs read 0).

- **ESP32 test I/O: first upload and ports.** The manual says how to
  flash a new board that came with a demo (once through the COM port)
  and how to tell the COM and USB ports apart (`lsusb`). Checked on the
  Pi with a real YD-ESP32-S3: the firmware runs and the monitor reads
  it with no errors.

- **ESP32 test I/O.** An ESP32-S3 board (YD-ESP32-S3) on USB becomes HAL
  inputs and outputs: 10 buttons, 8 LEDs, 4 knobs, 2 touch pads, its
  BOOT button and RGB LED (`firmware/esp32_io`, `esp32_io.py`,
  `esp32_io.hal`). The HAL section knows all its pins and groups it as
  "ESP32 test I/O". Inputs read 0 without the board, and the board turns
  its outputs off without the PC. A test tool, not a safety device
  (`docs/user/esp32-io.md`, `docs/dev/esp32-io.md`).

- **Open source.** The controller is now GPL-2.0-or-later with the
  Lyemna Plugin Exception (`LICENSE`, `PLUGIN-EXCEPTION.md`), so plugins
  may keep their own, paid license. Every source file starts with an
  SPDX license line and its copyright (Lyemna, author Mohamed Bakhouche).
  New `README.md`, `CONTRIBUTING.md`, `THIRD_PARTY_NOTICES.md`, and the
  GPLv2 text that `third_party/rs274` was missing. Lyemna's plugins are
  under the commercial Lyemna Plugin License (`LICENSE` in each folder;
  CAD Kernel 0.35.3, XHC 1.1.1, Mist and Coolant 1.0.1). `plugin.json`
  takes a `license`, shown in Settings > Plugins; Help > About shows
  the author and the license.

- **CAD Kernel plugin 0.35.2: faster arrow drag, one colour going
  down.** Dragging an extrude arrow no longer makes the whole Extrude
  form again on every move (its distance fields update in place) and
  renders once per frame, so the drag keeps up. Dragged shorter, the
  blue simply ends at the arrow and what goes stays white (it was grey,
  then white after release).

- **CAD Kernel plugin 0.35.1: extrude colours as the web app.** The new
  extrude is steel blue (side one) and tan (side two); dragged shorter,
  the part that goes is solid grey (no longer see-through).

- **CAD Kernel plugin 0.35.0: the new extrude in its sides' colours.**
  The extrude being set shows solid in blue (direction 1) and yellow
  (direction 2) on the white part; while an arrow is dragged, the
  change is see-through on top (the side's colour longer, grey
  shorter).

- **CAD Kernel plugin 0.34.2: the extrude arrows on top.** Side two's
  amber arrow starts inside the body under the sketch, so the part hid
  it (and it could still be grabbed unseen). The drag arrows are now
  drawn on top of the part.

- **CAD Kernel plugin 0.34.1: solid part with Two Sides too.** Two
  Sides and Symmetric no longer lay see-through blocks over the whole
  extrude (they blended with the part into odd colours); as with One
  Side, only the change shows while an arrow is dragged (side one blue,
  side two amber, grey for what goes). A two-sides cut still shows what
  it removes.

- **CAD Kernel plugin 0.34.0: only the change is see-through.** While
  the extrude arrow is dragged the part stays solid; only the change
  shows, see-through: blue for what a longer extrude adds, grey for what
  a shorter one takes away. The part is built again when the arrow is
  let go (no longer on every move). With the arrow still, nothing is
  see-through (0.33.0 covered the whole extrude).

- **CAD Kernel plugin 0.33.0: extrude preview on the arrow, side two's
  arrow.** Dragging the extrude arrow shows the new material at once as
  a see-through blue block that follows it (before, only the kernel's
  preview, which lags behind the drag). Two Sides and Symmetric get a
  second, amber arrow the other way: it sets Distance 2 (Symmetric: the
  one distance, both arrows together).

- **CAD Kernel plugin 0.32.1: planes in the Design gizmo on the Pi.**
  The XY / XZ / YZ squares of the Design 3D view's axes gizmo were
  hidden on the Raspberry Pi (its VTK 9.3 lacks the call the plugin
  used to find the gizmo), so there was no plane to tap. They now show
  and can be tapped there too.

- **CAD Kernel plugin 0.32.0.** The User Data name of a driven input
  is drawn outside its node, joined to the input; a double tap on it
  opens that control in the User Data tab. Node icons sit at the left
  of the title. Changing a value no longer fits the graph. A renamed
  Sketch node's name shows in the Browser. The Design 3D view's
  orientation gizmo keeps its size (160 px) when the view gets smaller.

- **CAD Kernel plugin 0.31.0: node cards.** An input set from User Data
  shows its value in blue with the control's name. The title dots and
  the wire names are gone; Extrude, Sketch, Rectangle and Circle have
  an eye in place of ≡ (Extrude: body in the part or not; sketches:
  drawn in 3D). Double-tap a title to rename a node (card and Browser).
  The User Data slider no longer stops after one move, and a double tap
  on its value types one. Browser | User Data are tabs.

- **CAD Kernel plugin 0.30.0: User Data.** The right column has a
  **User Data** tab beside the Browser: right-click a node's input (or
  drag a wire from it) › **Add to User Data**, pick a slider, number
  field, − / + buttons, checkbox or choice list and name it; it then
  changes the part from the tab (rename, range and remove on each
  card). The Browser keeps its icons, with the node icon left of the
  eye; node cards use the Browser's icons.

- **CAD Kernel plugin 0.29.0: Nodes and the 3D view, together.** Tap a
  Sketch, Rectangle, Circle or Extrude node and its sketch shows in the
  3D view, filled, before it is extruded. The features, bodies and
  sketches made by nodes have a node icon in the Browser; a double tap
  opens the Nodes view on that node. Node graph submenus (Add Math…)
  look like their menu on Windows 11 (no white frame).

- **CAD Kernel plugin 0.28.0: the 3D tools on a part made with nodes.**
  New Sketch on a face of the node-made part, then Extrude, Fillet,
  Chamfer…: the features are added after the nodes' features and stay
  when the nodes change. The nodes' own features still change only in
  the Nodes view. (Extrude was greyed out on a node part.)

- **CAD Kernel plugin 0.27.1: Nodes under the 3D view.** With Nodes on,
  the 3D view stays on top and the graph takes the toolbar's place
  under it (drag the bar between them). Node graphs (Design and HAL):
  **−**, **+** and **Fit** move to the top left; Select, Snap, Grid,
  Map, Split, Instances and Groups move into a **View ▾** menu beside
  Arrange (top right), as the machine page's 3D view.

- **CAD Kernel plugin 0.27.0: Nodes view (experimental).** A **Nodes**
  button (top right of the Design view) shows the part as a graph of
  nodes: Plane → Sketch → Rectangle / Circle → Extrude → Part, numbers
  and math wired into sizes. Every edit rebuilds the part; the graph is
  saved in the .lyd with the part, and Undo / Redo work on it. A part
  made with nodes is changed only with nodes (the 3D tools are greyed
  out for it).

- **Design nodes: model and compile** (branch
  `experimental-design-nodes`, not in the UI yet). The CAD Kernel
  plugin's `design_nodes.py`: node types (Number, Math, Planes, Sketch,
  Rectangle, Circle, Extrude, Part), checked wires and values, saving,
  the graph for the node canvas, and `compile_model3d` turning the graph
  into the 3D features the kernel builds (checked with a real build).
  `ORIGIN_PLANES` moved from the sketcher to `sketch.py`.

- **Node graph split from the HAL editor** (branch
  `experimental-design-nodes`, no visible change). The graph model and
  its layout are now `cnc_ui/node_graph.py`, and the canvas
  `widgets/node_canvas.py` (`NodeCanvas`); the HAL editor is
  `HalNodeCanvas(NodeCanvas)` with HAL's types, catalog menus, value
  checks and drops as hooks. It draws exactly as before (byte-identical
  renders). First step towards parametric design nodes
  (`docs/dev/node-graph.md`).

- **CAD Kernel plugin 0.26.0: Undo and Redo in 3D.** Undo and Redo
  buttons at the top of the 3D panel, and the keys Ctrl+Z, Ctrl+Y and
  Ctrl+Shift+Z. While sketching they undo each change of the sketch
  (shape, drag, dimension, constraint, trim); otherwise each edit of the
  part (extrude, fillet, plane, change, delete). Plugin API: `undo()`,
  `redo()`, `history()` and `historyChanged` on `context.design`.

- **CAD Kernel plugin 0.25.6: origin axes and picked planes.** The axes
  at the origin are thin lines with a small arrow head, in the corner
  gizmo's colours (X red, Y green, Z blue). A plane hovered in the gizmo
  shows at the origin too, filled, in the gizmo's hover blue; a selected
  plane turns orange with a border, in the view and in the gizmo. The
  plane in the view is a square centred on the origin (XY at Z 0).

- **CAD Kernel plugin 0.25.5: two sides in two colours.** A Two Sides or
  Symmetric extrude previews side 1 in blue and side 2 in amber, and the
  panel puts a dot of the same colour before Distance and Distance 2.

- **CAD Kernel plugin 0.25.4: no planes at the origin.** The big XY / XZ /
  YZ squares at the origin are gone, also on a new part: the planes are
  in the axes gizmo (bottom left).

- **CAD Kernel plugin 0.25.3: the planes at the origin are only drawn.**
  Planes are picked in the axes gizmo; a tap on the big planes at the
  origin (a new part) no longer selects them. The drag arrows (Extrude,
  Offset Plane) are the machine bounding box's blue, thinner, with a
  smaller head.

- **CAD Kernel plugin 0.25.2: planes in the axes gizmo.** The corner
  gizmo shows XY, XZ and YZ as small squares, always; tap one to sketch
  on it, to offset a plane from it, or to select it. The big planes at
  the origin show only on a new, empty part.

- **CAD Kernel plugin 0.25.1: Project takes a whole shape.** A tap inside
  a shape (a rectangle, a circle, a face's outline) projects all of it; a
  tap on an edge projects that edge. A rectangle comes in as its four
  sides (it came in as one curve, and a tap inside it took the circle
  around it).

- **CAD Kernel plugin 0.25.0: Spline, Project, origin point, Offset Plane,
  drag arrows.** Sketch: a Spline tool (a smooth curve through clicked
  points, closed or open; extruded exactly as drawn), Project (part
  edges or other sketches' shapes copied into the sketch, fixed), and
  the origin point (drawn, snapped to, Coincident to it). Model: Offset
  Plane (Construct) makes construction planes from a plane picked at the
  axes, a face or another plane, listed under Browser › Construction;
  sketch on them, extrude To Object them. An orange arrow in the 3D view
  drags the plane's offset and the extrude's distance. Each body has its
  own eye in the Browser (hiding one no longer hides all). Dimensions
  are readable over the part (violet, on a chip), cuts preview in red
  both ways, the panel's drop-down lists show hover and selection, and
  the Browser has icons for bodies, the origin and its planes.

- **CAD Kernel plugin 0.24.0: Extrude options, several bodies, sketch
  Chamfer, New Sketch planes.** Extrude has Name, Direction (One Side,
  Two Sides, Symmetric), Extent Type (Distance, To Object: up to a face
  or plane tapped in the view, All) and Operation (New Body, Join, Cut,
  Intersect), Reverse Direction and Body Name. The part can hold several
  bodies (Browser › Bodies). Older files read as before (Through all is
  Extent All). The sketch has a Chamfer tool (an equal-distance corner
  cut). New Sketch has XY / XZ / YZ buttons and an Offset; the origin
  planes show at the axes, as big as them, while picking.

- **HAL section: blinking yellow in the traffic light; Run's siggen
  fixed.** In `examples/hal/traffic_light.hal` the yellow light now
  blinks (0.5 s on, 0.5 s off, from a second siggen channel's clock
  through a not and an and2). Run (without LinuxCNC) had siggen's clock,
  square and triangle the other way round from LinuxCNC's: they now
  match the real component (checked in halrun).

- **HAL section: container ports for Lamps and pins, movable panels.** A
  signal a Monitor or Lamp shows is now a container output, so a Lamp
  stays wired when its logic goes into a container (inside, the outputs
  are wired to the Outputs panel). A pin's menu has Make container
  output / input, and inside a container a wire dropped on the Outputs
  (Inputs) panel makes that pin a container output (input), wired to the
  panel at once (an unwired pin gets a signal of its own, replaced when
  a wire from outside joins it). A port's dot has a menu: Disconnect,
  Remove port, Move Up / Down / to Top / to Bottom (its place on the
  panel and the card). The Inputs and Outputs panels can be dragged and
  keep their place.

- **HAL section: Lamp nodes and a traffic light example.** A Monitor can
  be shown as a Lamp: one big light in red, yellow, green, blue or white,
  lit while its signal is on (wire menu › Lamp, New Lamp, a bit signal's
  Lamp button, Show as). `examples/hal/traffic_light.hal`: a siggen timer
  and three wcomp windows light red 0-4 s, green 4-8 s, yellow 8-10 s;
  tl-stop holds red. Runs with Run (no LinuxCNC) or on the running HAL.
  Run now also works while LinuxCNC runs, for a file that isn't loaded
  in it (it was refused whenever LinuxCNC ran); the machine's own files
  still show their real values with Live values.

- **Fix: crash at startup with the HAL editor on.** The HAL graph tabs'
  ✕ button was deleted with its Python wrapper (PySide's setTabButton
  doesn't take it over), so the window's first layout read a deleted
  button and the controller crashed. The button is now owned by the tab
  bar.

- **HAL section: Select on by default, Delete several nodes, stale
  Monitors.** Select is on when the page opens (a drag draws the
  selection box). Delete with several nodes selected removes them all
  after one question, one Undo. Monitors whose signal is gone (a signal
  never saved before a restart, an Undo) are removed.

- **HAL section: Monitor on an output with no reader.** Drag from an
  output to empty graph › Monitor, or drop a wire on a Monitor (New
  Monitor in the add menu makes an empty one). An unwired output is put
  on a signal of its own (one net line, one Undo). The Monitor takes the
  pin's type: a lamp and steps for a bit, a number and a line otherwise.

- **HAL section: drop a wire on empty graph to add a wired node.** Drag
  from a pin and let go where there is no pin: a menu offers an Output /
  Input of the pin's type and the components that can take the wire, by
  family. The one picked is added there and connected; one Undo removes
  both.

- **Fix: HAL selection panel cut off on the next node.** Tapping another
  node while the panel was open kept the old height, so the new VALUES
  rows were hidden. The panel now grows with them.

- **HAL section: HAL text panel, selection panel, panel toggles.** The
  open HAL file as text with colours (commands, signals, pins, modules
  and threads, arrows, ini values, numbers, comments; the theme's G-code
  colours) and line numbers, in a panel left of the graph: the graph's
  edits at once (lines not saved in yellow), the selection's lines in
  blue; read-only. Two buttons at the right of the graph tabs show or
  hide it and the pages column. The selection (title, text, VALUES with
  a field per unwired input, buttons) floats over the graph's top-right
  corner. A long wire can be tapped anywhere along it (it was only
  picked near 41 points).

- **HAL section: Run without LinuxCNC, HAL commands.** ▶ Run runs the
  open graph on the controller (Windows simulator, a Pi without
  LinuxCNC): toggles, edges, timers, generators work, values show by the
  pins, wires move and Monitor nodes draw. Press / Set 1 / Set 0 push a
  bit Input while it runs (the file isn't changed); Input and Output
  nodes show the run's value, not the file's. Example
  `examples/hal/toggle_demo.hal` (a button and a 1 Hz clock into
  toggles). HAL commands shows each controller button's halui pin or
  G-code in its tooltip (Play: halui.program.run, X+:
  halui.axis.x.plus, Zero X: G10 L20 P0 X0…) and the HAL page's halcmd
  lines. Library › UI buttons: a node wired to halui.program.run (and
  Stop, Home, spindle, coolant…) presses that button in Run; example
  `examples/hal/play_button.hal`.

- **HAL section: graph tabs.** Each open graph (machine HAL, a HAL file,
  a new file) has a tab above the graph: tap to switch (each keeps its
  changes, undo and view), " *" while it isn't saved, ✕ to close (asks
  first when unsaved). Closing the controller with unsaved graphs asks
  too.

- **Zones: program path on the map, vise on the table.** The Zones map
  draws the loaded program's path from the top, its moves that enter a
  zone in red (as in the 3D view); a Path button hides or shows it. A
  vise's base stands on the machine base: "On the table" (on by default,
  also for vises saved before) makes its Top Z the table's Z (lowest Z
  of the travel) + the vise height, following its size and height, and
  the 3D vise is drawn at its real size. A measured or typed Top Z turns
  it off.

- **Zones: vise as wide as its jaws, parallels, Jog switch.** The vise
  zone now starts at the jaws' sides, not at the base's flanges (the
  jaw width is the zone's width), so the tool can move along the opening
  and out of its ends. The built-in vise's base and body are blue.
  Parallels (on/off and height) stand against the jaws, show in gold and
  are kept clear of; the stock sits on them, and "Stock top" became
  **Stock height** (its thickness). The Zones page's jog section is
  hidden until its new **Jog** switch shows it. The stock is
  see-through in 3D by Settings › 3D View › Global › Vise Stock
  Transparency (default 0 %, solid). The vise sizes are one segmented row with
  **Custom** lit when no size matches, named in the machine's unit
  (100 / 125 / 152 mm, or 4" / 5" / 6" on an inch machine).

- **On-screen keyboard Off by default.** Settings › Interface ›
  On-screen keyboard now starts at "Off (I have a keyboard)"; a saved
  choice is kept.

- **Zones: vise with an opening and a stock.** A Vise zone has standard
  sizes (4", 5", 6") and its own jaw width, jaw height, vise height and
  opening. With an opening the tool may go down between the jaws (keeping
  the clearance from the jaws and the jaw floor), not into the vise. A
  stock held in the vise (size typed or From ncCam) shows in 3D and on the
  map, and jogs stop at it (programs may cut it). The built-in vise is
  drawn to its real sizes.

- **Probe page fits a narrow column.** Smaller routine buttons (96 × 80
  px, were 118 × 88 and overlapped), the header in two rows (state, then
  Load Probe / Zero X/Y / Zero Z / Settings), Centers' two groups one
  above the other, field hints that wrap narrower, Calibrate's tip line
  under its fields. The page now needs 536 px (was 1024).

- **Tool Table, Library and Start from line.** Tool Table buttons in two
  rows: Add (+), Remove (bin), Rename (pencil) and Save (disk) at the
  right end, then the rest; the file path moved to the title's tooltip.
  Library the same: New (+), Edit (pencil), Delete (bin), Import at the
  right end, then Duplicate, Set as Default, Add to Tool Table. "Start from line N" is as wide
  as its text (no empty room around it).

- **Settings: "Saving settings" popup.** Save shows a modal "Please
  wait" until the settings are saved and any rebuild they started (theme,
  layout, path colours, HAL editor) is done, so taps during the freeze
  don't press anything (`message_dialog.BusyDialog`).

- **Portrait: top bar fits, DRO above the jog with a real keyboard.** On a
  narrow portrait screen the top bar's gaps and paddings tighten and the
  unit reads just mm / inch, so it fits 1080 px again (1033 px, was
  1119 px and cut off). With the on-screen keyboard Off, the Machine
  page's DRO sits above the jog (as in landscape) instead of beside it.

- **Simulation: no AXIS tool-change popups.** `lyemna_sim.ini` loads
  `basic_sim.tcl` with `-no_use_hal_manualtoolchange`, so the "Insert tool
  N" dialog and the "AXIS Manual Toolchanger" window no longer appear.
  A manual change already stops with M0 and the controller's own prompt
  (`lyemna_atc_manual`); `iocontrol.0.tool-change` is looped back to
  `tool-changed`, as on the real machine (`EL7_machine.hal`).

- **Top bar and sidebar follow-ups.** The unit button sits just before
  MPG, in the accent blue (white text) for mm and orange for inch, with
  room after Problems. Thicker menu icon (2.4 px lines). Tool path
  colours softened (the group colours 40 % toward grey). Larger corner
  gizmo (17 % × 22 % of the view). Settings › Interface › **Page buttons
  at start**: Shown (default) / Hidden. **F1–F12** open the pages in the
  sidebar's order (Machine F1, Program F2, …; the first twelve), also
  while the sidebar is hidden; each button's tooltip shows its key.

- **Top bar: Problems, unit, menu; gizmo, tool colours, Program rows.**
  - **Problems** button in the top bar with the Problems tab's count
    (blinks on a new one); the newest problem in red on its left, cut
    with "…" to the room (full text in its tooltip). Either opens the
    Machine page's Problems tab.
  - **Unit** is a button: tap to switch mm (G21) / inch (G20); mm is
    blue, inch orange. Refused while a program runs (it would change how
    the rest of the program reads). The simulation follows G20 / G21.
  - **Menu** button (three bars) left of the logo: hides or shows the
    page buttons (sidebar) for more room; kept through a theme or layout
    change, back on at the next start.
  - The 3D view's corner X / Y / Z gizmo in the Design view's style:
    thin shafts, small cones, bold labels in the axis colours.
  - The tools' path colours (rack slots 1-8) are the HAL section's group
    colours: blue, green, yellow, orange, purple, pink, then teal and
    grey. Colours saved in Settings › 3D View › Colors still win.
  - Program page › Load File and Editor: the file name has its own row;
    the text size and the buttons are on the row under it, so a long
    name is no longer cut.

- **3D views: smooth lines.** The paths, the grid and the edges in the
  machine view and ncCam's view are now anti-aliased (4× MSAA), without
  the stair-stepped pixels, as in the web simulator. Settings › 3D View ›
  **Smooth Lines**: On (default) / Off (fastest), applied at Save
  without a restart. Cost on the Pi 5: about 7 ms per frame (60 → 67 ms
  with a dense path). Depth peeling stays on, and the see-through tool
  still blends right (checked on the Pi). FXAA was tried and dropped: it
  blurs thin lines. The CAD Kernel plugin's view follows the setting too.

- **HAL section off unless the machine allows it.** The HAL section is
  now built only when both locks are open: the machine's ini has
  `[DISPLAY] HAL_EDITOR = YES` (anything else, or no line, is no), and
  **Settings › Interface › HAL editor (advanced)** is **On** (off by
  default). Without them there is no HAL button, no page, and its modules
  are never loaded. `lyemna_sim.ini` allows it; `lyemna_machine.ini` sets
  `HAL_EDITOR = NO`, so the production machine has no HAL editor and its
  Settings switch is locked. Turning the switch on or off rebuilds the
  screen at Save (after the program stops if one runs); leaving the HAL
  section that way goes back to Machine. New: `cnc_ui/hal_access.py`,
  `tests/test_hal_access.py`.

- **HAL section: values beside the pin names; a live demo.** The live
  values now show inside the nodes, in a small box right after each
  wired input pin's name (before an output's, inside the card), no
  longer on the wires: on the graph's background, dark blue on white
  while the value changes. With a running HAL the cards keep room for them
  from the start, so they never grow over their neighbours (a layout
  saved before may need Arrange once). `examples/hal/live_demo.hal`: a
  signal generator, abs and toggle to try it in the simulation (see the
  file's header). Adding a Signal generator node now writes `loadrt
  siggen num_chan=1` (HAL refuses `count=` on siggen) and reads
  `num_chan=`. Fixed: Grid and Map no longer raised an error; values and
  Monitor nodes are no longer drawn over the map and the details box;
  a HAL file opened on its own (Open HAL file…) with Live values on
  shows only its own nodes, not every node of the running HAL around
  them.

- **HAL section: moving wires and Monitor nodes.** With Live values on
  and LinuxCNC running, the signal values are read 10 times a second:
  a wire whose value changes (turn the pendant's wheel to jog X:
  `mpg-counts`) runs white dashes from the writer to the readers, and
  fades out a second after it stops. **Monitor** (a wire's menu, or Monitor in the selection
  panel) puts a card on a signal with its value in large, a lamp for an
  on/off signal, and its last 15 seconds as a line; it is only a
  drawing (saved with the layout, HAL unchanged). It doesn't slow the
  UI: the graph is drawn once into a picture and only the moving parts
  are drawn over it (on the Pi, jogging X with the machine's HAL: about
  10 % CPU and 3 ms a frame, none while nothing changes; repainting the
  whole graph each time would be 70 %).

- **HAL section: containers.** Select nodes › Make container: they are
  drawn as one card with inputs and outputs (the wires crossing its
  edge, and pins picked in Ports…). Double-tap it to go inside (its
  inputs and outputs on side panels, a "HAL graph › name" bar to come
  back). Load HAL file as container… loads another HAL file's nodes into
  the open file as a container (new instance numbers, one undo step).
  Example `examples/hal/level_check.hal`. Only a drawing: HAL is the
  same.

- **HAL section: Output values without LinuxCNC, drag from the
  library.** An Output node shows the value a chain of nodes gives:
  live from the running HAL, or worked out from the files (Inputs,
  setp, the simple components; "?" for timers and LinuxCNC pins). A
  declared signal that nothing reads shows as an Output when a file is
  opened. Example `examples/hal/result_demo.hal`: Input → not → mux2 →
  scale → Output (10.5). Nodes in the Graph tab's library are dragged onto the
  view (a tap no longer adds one; a double tap adds it in the middle).

- **HAL section: double-tap a pin to set its value.** A small field
  opens on the pin; Enter checks and sets the value (undoable), Esc
  cancels, a wrong value turns it red with the reason.

- **HAL example: E-stop chain.** `examples/hal/estop_chain.hal`, a
  complete file made on the HAL page with two and2 nodes: E-stop input
  AND EtherCAT all-op AND LinuxCNC's user-enable-out to
  `iocontrol.0.emc-enable-in`, as in `EL7_machine.hal`. Step by step in
  the manual.

- **HAL section: pin selection, one-pin hide, round pins, node icons in
  the tree.** Tap a pin (dot or name) to select it; its row lights up.
  Right-click a pin › Hide pin hides an unused pin, and Show hidden
  pins (pin or node menu) brings one or all back. Every pin is now a
  circle in its type's colour (the per-type shapes are gone). Instance
  cards have an orange title instead of pink. In the HAL tree, a branch
  that is a node and each component show the node's icon; other
  branches keep the folder. **Remove instance** is also in the
  right-click menu of an instance's pins (most of its card); its wires
  go back to the node's own card, and the node is selected to show them.

- **HAL section: instances, pin shapes, icons, details and map.** A node
  can have instances (more cards of it, pink title) and each wire goes
  to the nearest one; with the Instances toggle, Groups gives a node
  wired to other groups an instance in each, so wires between groups
  stay short. Pins have a shape per HAL type as well as a colour (also
  in the HAL tree and the Add menus). Each card has a family icon and a
  ≡ button for its Pins… list: show more of the node's pins or hide the
  unused ones. The selected node's details show at the bottom left and a
  map of the graph at the bottom right (tap to move there). Double-tap a
  wire to rename its signal. Drag pins or components from the HAL tree
  onto the graph. Remove node on a part LinuxCNC or a driver makes takes
  it off the graph (disconnecting its wires, after asking). The canvas
  buttons are in two rows.

- **HAL section: make a HAL file from nodes.** New HAL file… starts an
  empty file built with nodes. A complete file loads by itself what its
  nodes need, with the machine HAL's own lines (kinematics and motion,
  the EtherCAT master and lcec_conf, the drives, their thread functions
  in order), kept up to date as you wire; an add-on is loaded after the
  machine HAL and is stopped from loading a component twice or wiring a
  taken pin. The machine's pins (EtherCAT terminals included) are in the
  HAL tree's All list for a new or opened file, from the machine the
  file is for (asked, or found from the ini that loads it), so the EL7
  machine's lcec and cia402 pins are there even on the simulation. Example:
  `examples/hal/work_lamp.hal`; step by step in the manual.

- **HAL view: split a node into inputs and outputs.** A node can be
  drawn as an inputs card and an outputs card (node menu), so two nodes
  that read each other (a drive's lcec and cia402 nodes) no longer need
  a backward wire. With the new Split toggle, Arrange and Groups split
  only the nodes caught in loops: on the machine config every wire then
  runs left to right (7 nodes split). Split cards have a violet title
  bar, and the selection is drawn in the 3D view's machine-bounds blue
  with a halo, easy to see. Go to node (HAL tree, Problems, the wire
  menu) also selects what it shows, and the node it is on. The HAL tree
  has alternating rows, folders and bigger arrows, opens a branch with
  one tap, colours each pin by type, and no longer frames the selected
  name like an edit box.

- **HAL view: better Arrange, Groups / Ungroup, faster grid.** Arrange
  puts a node that writes a signal left of the nodes that read it, level
  with them, with as few wires running backwards as the loops allow (the
  side with more wires goes first); a node feeding only one far node
  sits next to it. Groups lays the group frames out by the same flow.
  The Groups button reads Ungroup while there are groups and removes
  them all. A wire running backwards (to an input left of its output)
  loops round the two nodes instead of hiding behind them. A node's pins
  can be reordered to uncross wires: drag a pin's name up or down, Move
  Up / Down in the pin menu, or Order pins by wires in the node menu
  (saved with the layout); Arrange and Groups order every node's pins
  by themselves. The grid is drawn in one call per colour and cached, so it
  no longer slows the view.

- **HAL view: grid and Snap.** The node view's dotted background is now a
  grid (minor and major lines), which the **Grid** toggle shows or hides,
  and with **Snap** (on by default) a dragged node, note, group or
  rerouter lands on the grid.

- **HAL tree: Used | All switch, every EtherCAT pin.** The HAL page reads
  the EtherCAT configuration (`ethercat-conf.xml`) and knows every pin of
  every terminal and drive, with its true type and direction, even
  without LinuxCNC running. The HAL tree's switch shows only the used
  pins and parameters, or all of them (an EL1008's 8 inputs when 3 are
  wired), to add the free ones to the graph.

- **HAL section: HAL tree, as Halshow.** A HAL tree tab lists every
  component, pin, parameter, signal, function and thread (from the
  running HAL, else the files), with a filter; Show gives an item's
  details; Watch keeps live values in a list (lamps for bits); Set / Clr /
  Set val and a HAL command line test on the running HAL (asked first,
  not saved; only setp, sets, net, unlinkp, link*, newsig, delsig and
  read commands); Add to graph puts a pin, a component or a branch on
  the node view to wire it.

- **HAL section: straight wires and rerouters.** Wires leave a pin level,
  run straight and bend with a small round (no more loops when a wire
  runs back to the left). A wire's menu has Create Rerouter, Remove
  Connection, Remove signal, Go To Source / Target Node; a rerouter is a
  dot to drag the wire round other nodes, the signal's junction to its
  readers, and a wire dropped on it joins its signal.

- **HAL section: groups, and the node title fixed.** Select several
  nodes (Ctrl / Shift + tap, a box with Select or Shift + drag, Ctrl+A)
  and group them (Ctrl+G) in a coloured, titled frame that moves its
  nodes; Groups arranges the whole graph in groups by family (EtherCAT,
  drives, motion, logic...). Group menu: Rename, Colour, Fit to its
  nodes, Select its nodes, Ungroup. The node title bar is filled whole
  (half of it was missing) in a dark colour the title reads on, with a
  line in the node's type colour; pins in natural order (din-1, din-2,
  din-10).

- **HAL section (experimental, branch `experimental`): the machine's HAL
  wiring as nodes and wires.** Opens every HAL file the ini loads (or
  one .hal), draws each component as a node card and each signal as
  wires coloured by type; drag pin to pin to connect, Disconnect, Set
  value, Remove; a right-click / long-press Add menu (search, Nodes
  Commander, Add Input / Output by type, Add Component by category, New
  Empty Group, New Note) and a component library on the page; live
  values from the running HAL; the problems HAL would refuse; Save (old
  file kept as .bak) and Save as. Nothing changes the running HAL. The
  sidebar's section buttons' minimum height is 48 px (was 52).

- **CAD Kernel 0.23.1: no back edges through the part, a grid that follows
  the zoom, thinner constraint badges.** The grid no longer counts for
  the camera's depth range (it cost the precision that hid the part's
  back edges when zoomed out); it now fills the view, its cell changing
  with the zoom (and isn't cut off in front of a small or empty part).
  Constraint badges are drawn 1 px, and (0.23.2) hide while their shapes
  are tiny on screen (zoomed out).

- **CAD Kernel 0.23.0: Offset, Fillet, Mirror, Circular and Rectangular
  patterns in a sketch.** Pick shapes (or bring a Select selection), set
  the values in the sketch panel, see the orange preview, OK. Offset
  moves chains of lines and arcs, rectangles and circles sideways;
  Fillet rounds a corner of two lines (or a rectangle) at a radius.

- **CAD Kernel 0.22.0: icon buttons for each way of drawing, and
  X-Line.** Line (line, midpoint line), Rectangle (2-point, centre,
  3-point), Circle (centre diameter, 2-point, 3-point) and Arc show icon
  buttons in the sketch panel. X-Line draws long construction lines:
  through two points, horizontal, vertical, parallel or perpendicular to
  a line.

- **CAD Kernel 0.21.0: three ways to draw an arc.** The sketch panel's
  Arc buttons: 3-point arc (start, end, a point on it; the default),
  centre point arc (as before) and tangent arc (from a line's or arc's
  end, joined and tangent to it).

- **CAD Kernel 0.20.2: Extrude Cut previewed in light red.** While the
  Extrude values are open with Cut, the volume that will be removed
  shows as a see-through light red block (new theme colour
  `CAD_CUT_PREVIEW_COLOR`); the sketch's blue fill hides under it.

- **CAD Kernel 0.20.1: overlapping shapes fill correctly.** Two shapes
  over each other filled wrong triangles; they now fill as one (their
  union). Extrude no longer takes a smaller shape overlapping a bigger
  one for a hole.

- **CAD Kernel 0.20.0: Trim in a sketch.** Trim (scissors pointer)
  removes the piece of a shape between the crossings either side: hover
  shows it red, a click removes it, a click and drag removes every piece
  the stroke crosses. Rectangles become lines, circles arcs; cut ends
  stay on the shapes that cut them. Ends that touch nothing show an
  orange ring. Fixed a crash comparing point-on-shape coincident
  constraints.

- **CAD Kernel 0.19.2: Esc goes back to Select, and a selected shape can
  become a construction line.** In a drawing tool, the first Esc drops the
  shape in progress (the tool stays), a second Esc switches to Select. A selected shape has Normal |
  Construction in the panel (X does the same). The Select help text is
  gone.

- **CAD Kernel 0.19.1: the left-to-right selection box is green too.**
  Both boxes are green now: solid for left to right (wholly inside),
  dashed for right to left (touching).

- **CAD Kernel 0.19.0: box selection in a sketch.** With Select, press
  on empty space and drag a box. Dragged left to right (a solid blue
  box) it selects the shapes wholly inside it; right to left (a dashed
  green box) every shape it touches, as in CAD programs. What it would
  take lights up while you drag. Several selected shapes can be deleted
  together (Delete or Backspace) or made construction lines (or normal
  again) in the sketch panel. A tap still selects one point, shape,
  dimension or constraint; a tap on empty space clears the selection.

- **CAD Kernel 0.18.2: a faster sketch view.** Drawing follows the
  pointer about twice as fast on the Raspberry Pi (a pointer move with
  the Line tool: 47 ms → 21 ms; Select: 12 ms → 6 ms). While sketching,
  see-through things are blended in one plain pass instead of depth
  peeling (the picture is the same), only the parts of the drawing that
  changed are rebuilt, and pointer moves that come faster than the
  screen draws give one frame instead of one each.

- **CAD Kernel 0.18.1: construction lines are dashed.** Construction
  lines, circles and arcs are drawn as grey dashes (8 px, 5 px gaps)
  instead of thin solid lines, while sketching and in a finished sketch,
  so they read apart from the profile at a glance. The rubber band is
  dashed too while Construction mode is on.

- **CAD Kernel 0.18.0: sketch constraints.** A new **Constraint** tool
  (Sketch toolbar, Constrain) with the twelve usual ones, picked in the
  sketch panel: Coincident (two points, or a point on a line / circle),
  Horizontal, Vertical (a line, or two points), Parallel, Perpendicular,
  Collinear (two lines or rectangle sides), Tangent (a line or circle with
  a circle or arc), Equal (lengths or radii), Midpoint, Concentric,
  Symmetric (two points about a line) and Fix (a point or a whole shape).
  Tap what it binds; the sketch moves so it holds, keeping what you tapped
  first. Each shows as a small green badge by its shapes
  (`CAD_SKETCH_CONSTRAINT_COLOR`): tap it to select it (its shapes light
  up), Backspace or Delete removes it; a **Constraints** check box hides
  them. A line drawn level or plumb gets Horizontal / Vertical by itself
  (it used to be implied and couldn't be removed); sketches saved before
  get those when they open, so they behave as they did. Constraints are
  saved with the sketch (`cons`). Dragging a point now keeps it under the
  pointer as far as the constraints allow, and a construction line stays
  one when a dimension moves it (it turned into a normal line).

- **CAD Kernel plugin 0.17.1: uses the machine-wide kernel again.** The
  `/opt/lyemna/cad-kernel` support (`tools/install_cad_kernel.py`, root-owned
  folder, worker `--kernel-path`, no Install Kernel button on Linux, the
  "not installed" warning in the 3D view's status line) was only on a local
  `plugin_cad_win` commit. 0.17.0 had gone back to Install Kernel, which
  makes a per-user venv and fails on Debian without `python3.13-venv`
  ("python3 -m venv failed"). Ported onto 0.17.0; ncCam's STEP reading
  (`cam`) uses the same kernel.
- **Install Plugin: Version and Date columns.** The list of plugin zips
  shows each one's version (read from its `plugin.json`, "?" if it isn't
  a plugin) and the date the zip was made.

- **CAD Kernel 0.17.0: dimensions placed by dragging, keys, hover.** A
  new dimension follows your finger from the press and is placed when
  you let go; only then its value box opens, on the side away from the
  drawing. The box holds just the value (Enter applies, Esc cancels;
  OK / Cancel / Delete stay in the sketch panel for touch). With
  Dimension or Select, one press and drag on a dimension selects and
  moves it, a double tap changes it, Backspace / Delete removes it. A
  rectangle's width / height is measured on the side it is dragged to.
  The shape, point or dimension under the pointer lights up
  (`CAD_PLANE_HOVER_COLOR`).

- **CAD Kernel 0.16.0: dimensions you move and change in the 3D view.**
  A dimension's value is typed in a box right by it (Enter = OK, Esc =
  Cancel), not at the top of the floating panel. Drag a dimension's
  number or line to place it (a diameter or radius turns round the
  circle); where you put it is saved with the sketch. Double-tap a
  dimension to change its value. Dimensions have arrowheads. The
  selected line, point or dimension is drawn in bright blue
  (`CAD_SKETCH_SELECTED_COLOR`), thicker, instead of the rubber band's
  orange.

- **Popup dialogs dim the screen behind them.** Every dialog (messages,
  questions, Load File, the tool editors, Start from line, typed values)
  and the Settings window lay a dark see-through layer over the whole
  window, the 3D view included; before, the 3D view stayed bright (or
  went black behind Settings), and the dim behind dialogs often didn't
  show at all. With the desktop's compositor (on by default on the Pi)
  the screen behind stays live; without one it is a darkened picture.

- **A clean start.** The 3D view no longer flashes a demo toolpath (a
  50 mm zigzag) before the default program loads; it starts empty. The
  Help page's chapter list no longer flashes as its own little window
  behind the splash screen. The window opens maximized, so the 3D view
  is at its full size from the first frame instead of growing after.

- **Settings: a page taller than the panel scrolls.** On a short window
  the Interface page's rows were drawn over each other; every Settings
  page now scrolls inside the panel, and the scrollbar preview is
  shorter (120 px).

- **Machine page: the gaps between the jog groups stretch.** The X/Y
  cross, the Z column and Go / Home spread over the page's width with
  equal gaps, instead of fixed 64 px gaps; nothing is cut off in a
  narrow column any more.

- **The 3D view as large as possible by default (keyboard Off).** The
  pages start at their smallest width, 550 px, until you drag the
  slider; the last slide is kept for the next start (before: 850 px,
  and the slider went down to 640). All pages
  share one width; only Design keeps its own (360 px for its 3D panel,
  as before). The 3D view stretches: the width is applied again after
  every window resize, so a window maximized at start no longer leaves
  the pages at ~730 px.

- **Design 3D (CAD Kernel plugin 0.15.0): every feature's values in the
  3D view's panel, previewed before OK.**
  - Fillet / Chamfer (new or edited, with Delete) and a dimension's value
    moved from the right column to the floating panel; the right column
    is the Browser.
  - While Extrude, Fillet or Chamfer values are open, the 3D view shows
    the result as they change ("Preview (not saved until OK)"); OK saves
    it, Cancel puts the part back. A fillet's picked edges stay picked
    while its preview rounds them.

- **Design 3D (CAD Kernel plugin 0.14.0): Extrude in the 3D view's panel.**
  - Extrude's values (new, or a double-tapped extrude with Edit Sketch
    and Delete) show in the floating panel on the 3D view's right edge,
    no longer in the right column.
  - The floating panel no longer squeezes its rows on top of each other,
    scrolls when the 3D view is short, and its value fields fit two per
    row.
  - The Browser takes the right column's height, and the Design column
    starts at its narrow width (360 px).

- **Design 3D (CAD Kernel plugin 0.13.0): the Browser is the feature list.**
  - The 3D features card (Edit / Delete per row) is gone: double-tap a
    feature in the Browser to change it, and **Delete** is in its box.
  - Each feature has an eye that **suppresses** it: the part is built
    without it (saved, undoable), its name grey.
  - **Finish Sketch no longer opens Extrude**: the sketch waits as
    "SketchN (ready)" in the Browser (double-tap to change it); tap
    Extrude when you want it.
  - The cards' buttons are on rows of their own, and the Design column
    slides down to 360 px (its own width, kept apart from the other
    pages') for a bigger 3D view.

- **No up / down arrows in number fields, anywhere.** The value is typed;
  the wheel still steps it (`interface_config.hide_spin_buttons`, from
  `main.py`).
- **Design 3D (CAD Kernel plugin 0.12.1): the sketch stays in view after
  Finish Sketch**, filled blue, until it is extruded.
- **Design with the CAD Kernel plugin (0.12.0): straight to 3D, Select in
  a sketch.**
  - No 2D | 3D switch: with the plugin, Design opens its 3D modeller.
  - Cancel and Finish Sketch only in the sketch panel, which now sits on
    the view's right edge, centred (Export STEP keeps its corner).
  - **Select** tool on the Sketch toolbar: drag a point to move it (the
    shape follows, dimensions keep holding), or tap a shape to type its
    values or Delete it; Esc deselects.
- **Design 3D Browser (CAD Kernel plugin 0.11.1): Bodies, sketch eyes and
  Features.** Bodies › Body1; Sketches with eyes (a shown sketch is drawn
  over the part, hidden at first); Features › Extrude1, Fillet1… with
  their icons, a double tap opens the feature's values.
- **Design 3D (CAD Kernel plugin 0.11.0): sketch panel, select mode,
  Browser.**
  - A panel over the 3D view's top-right corner while sketching: the
    tool's options (Rectangle: 2 Corners / Centre / 3 Points), Normal or
    Construction lines (X), show Dimensions / Points, Snap and its grid,
    the last shape's values, Finish Sketch, Cancel, Look At. It folds
    with ^.
  - Construction lines: guides you can snap to, never part of a profile.
  - Select mode: with no tool, the point, edge, face or plane under the
    pointer lights up and a tap selects it; the panel shows what it is,
    and New Sketch Here on a flat face or plane. Esc clears it (and leaves
    New Sketch for selecting).
  - Browser at the top of the right column: Origin, Body (eyes to hide /
    show), Sketches (double tap to edit; the one being drawn in green).
  - `sketch_panel.py`, `browser.py`; `docs/dev/cad-kernel-plugin.md`.
- **Design 3D (CAD Kernel plugin 0.10.4): smaller origin planes, wider
  start view.** The XY / XZ / YZ planes are 15 mm squares (were 30), and
  an empty part's view starts zoomed out (60 mm round them), with the
  grid round the planes. `_PLANE_SIZE`, `_START_VIEW`.
- **Design 3D (CAD Kernel plugin 0.10.3): the cursor's coordinates no
  longer smear.** The text next to the cursor while sketching, and the
  status line, are small opaque chips: see-through over the 3D (OpenGL)
  view, each new text was drawn over the old ones.
- **Design: Esc cancels the drawing in progress.**
  - 2D: placing a centre / end stops, and a polyline's points added since
    "Add points on the drawing" are taken back, with no Undo steps left
    (`DesignPanel.cancel_placing`).
  - 3D (CAD Kernel plugin 0.10.2): Esc drops the shape being drawn and
    keeps the sketch and the shapes already drawn; after New Sketch it
    stops picking a plane (`Sketcher.escape`).
- **Design, ncCam and Zones: the view uses the full height.** The bottom
  panel (Spindle / Feed / Main) is hidden in those sections, and comes
  back while a program runs (its Pause and Stop). With it hidden, the
  on-screen E-Stop and Reset are hidden too; the machine's E-stop button
  always works. `main_window._update_fixedside`, `_FULL_VIEW_SECTIONS`.
- **Design (CAD Kernel plugin): the CAD toolbar is along the bottom of
  the 3D view**, where the bottom panel is in other sections, no longer in
  the narrow right column. Tool names no longer overlap ("Rectangle",
  "Circle") or get cut ("Rectangular"): each button is sized in the font
  it is drawn in. `plugin.place_toolbar`, `CadDesignView.set_toolbar`.
  CAD Kernel plugin 0.10.1.
- **ncCam's simulated stock: finer grid as a setting, no ribs.**
  - Settings › 3D View › **ncCam Simulation Detail**: Fast, Normal
    (default, as before), Fine, Finest. Finer shows small details
    (engraving, V-bit walls) with sharp edges, but cuts and draws slower
    (Fine about 2-3 ×, Finest about 4-5 ×); the checks keep their own
    grid. `viewport_config.SIM_DETAIL`, `simulate.sim_cell(size, cells,
    min_cell)`.
  - The tool is placed where it really is in each grid cell (one of 16
    cached stamps), not snapped to the cell's centre: V-bit and ball walls
    lose their ribs. About 1.7 × the old cutting time. The fast-move check
    places it the same way (`simulate.PHASES`).
  - No smoothing or blur of the stock.
- **ncCam: simulate any G-code program before you run it.** On the Model
  step, **Simulate the Loaded Program** (or **Open G-code…**), then pick
  the stock (sized to the toolpath, or your own) and where the zero is,
  and **Simulate**: the program is played on the stock with the checks
  (fast moves through material, cuts into the spoilboard or outside the
  stock, cutting length, unknown tools). Each move's tool comes from the
  program's T / M6. `cnc_ui/nccam/gcode_sim.py`,
  `tests/test_gcode_sim.py`.
- **Settings › Interface › On-screen keyboard: Always shown, When
  typing, or Off (I have a keyboard).** Replaces the "I have a keyboard"
  checkbox (a ticked one becomes Off).
  - When typing: the keyboard is hidden and comes up when you tap a field
    to write in, then goes away when you leave it.
  - Off: the keyboard and its button are removed, and in the landscape
    layout a slider between the 3D view and the pages sets the pages'
    width (640-1400 px, remembered).
  - `interface_config.KEYBOARD_MODES`, `load_pages_width`;
    `main_window._apply_keyboard_mode`, `_apply_pages_width`;
    `tests/test_keyboard_mode.py`.
  - Calculator: in a narrow pages column, History / Saved go under the
    keys instead of being cut off.
- **Tools page: unsaved tool table changes are no longer lost
  silently.** Leaving the Tools section, opening Settings or closing the
  controller with unsaved edits asks "Please save the table or cancel the
  modifications" (Save, Cancel modifications, Back).
  `ToolTablePage.confirm_leave`, `tests/test_tool_table_unsaved.py`.
- **ncCam cuts chamfers with a V-bit.**
  - ncCam finds the chamfers: sloped faces of one angle, on the outline,
    round holes (countersinks) or pockets. A rectangle's four sides and
    its rounded corners make one loop. They are listed on the Model step
    ("Chamfer 2 mm × 45°, 121 mm long (V-bit 90°)").
  - New **Cut chamfers** row, one per angle. It uses the smallest V-bit of
    that angle (90° for 45°) whose cone is tall enough, with its tip along
    the chamfer's foot. Passes are up to 2 mm deep, cut before the
    cut-out. Before cutting, the bit is checked against the part; a
    chamfer it would gouge is skipped, with a note.
  - V-bits carry their angle: from the bit in the tool library, or from
    the name ("V-bit 90°", "V90"). The simulation cuts with the V-bit's
    cone. V-bits are offered only on chamfer rows.
  - Fillets (rounded edges) are still cut only by "Finish sloped faces".
  - Code: `cnc_ui/nccam/chamfers.py`, `planner.chamfer_operations` /
    `_chamfers`; `docs/dev/nccam.md`.
- **ncCam reads STEP files through the CAD Kernel plugin when it is
  installed.**
  - The part is exact and meshed finer, so a round chamfer is cut round.
    Parts with free-form (spline) surfaces open too.
  - If the kernel can't read a file, ncCam reads it itself and says so.
  - New plugin permission `cam` and hook `read_cam_step`. ncCam checks
    everything in the reply (`cnc_ui/nccam/kernel_mesh.py`).
  - CAD Kernel plugin 0.10.0: permission `cam`, worker request
    `read_step`.
- **ncCam's simulated stock is smooth when playback stops.**
  - Paused or at the end, the material left is cut along a smooth line,
    no longer whole grid squares, with smooth shading. The saw teeth and
    stripes on the leftover bands are gone.
  - While playing it stays fast (the grid squares).

- **CAD Kernel plugin 0.9.0: dimensions, filled sketches, Edit.**
  - **Dimension** tool in the sketch: tap a shape (length, width, height,
    Ø, R) or two points (distance, aligned / horizontal / vertical), type
    the value: the drawing changes and the dimension keeps holding (a
    small solver keeps joined lines joined and straight lines straight;
    conflicting dimensions are refused). Tap a dimension to change or
    delete it.
  - Closed shapes in a sketch are filled see-through blue (holes open).
  - **Edit** in the 3D features list: an extrude's values or its sketch
    (Edit Sketch, with its dimensions), a fillet / chamfer's size.
  - The CAD view's translucency is drawn by depth peeling: the planes and
    the fill are see-through on the Pi too (they looked nearly solid).

- **CAD 3D view: plane borders and double click to sketch.** The origin
  planes have an orange border (blue when hovered). A double click on a
  plane, or on a flat face of the part, starts a sketch on it at once
  (no New Sketch first); a fillet / chamfer pick in progress ends.

- **CAD 3D view: origin planes from the origin out.** XY, XZ and YZ are
  squares from the origin along the positive axes (to (1, 1, 0),
  (1, 0, 1), (0, 1, 1)), as in CAD programs, no longer centred. With no
  body yet, the view looks into their corner so XY isn't hidden.

- **Developers: `tools/dev_plugin.py`.** Installs a plugin from its source
  folder (default the CAD Kernel) with the app's installer and enables
  it, without a zip. The plugin's data folder (the CAD kernel) moves to
  `~/.cache/lyemna-dev/` behind a link, so reinstalling or uninstalling
  never downloads the kernel again.

- **CAD 3D view: blue hover.** The origin plane, face or edge under the
  mouse while picking turns blue (`CAD_PLANE_HOVER_COLOR` `#6f7ff5`,
  was yellow), as in CAD programs; the planes stay orange.

- **CAD Kernel plugin 0.8.0: Fillet and Chamfer.** In 3D, tap Fillet or
  Chamfer, tap the part's edges (the edge under the finger lights up;
  hidden edges can't be picked), set the radius or distance, OK. The
  feature keeps each edge as its middle point and finds it again at
  every build; if the part changed under it, or the size is too large,
  the 3D view says so. Rebuild the zip and reinstall the plugin.

- **CAD Kernel plugin 0.7.0: safe beside a running job.** The kernel
  worker runs at low priority (`nice` +10; below normal on Windows), and
  Install Kernel's pip at idle disk priority, so neither slows the UI or
  LinuxCNC's task. The worker stops itself above a memory limit (a
  quarter of RAM, 800-2000 MB), is the first process Linux kills if
  memory runs out, and won't start with under 600 MB free. Install
  Kernel needs 2 GB free disk and says the real size (about 1 GB on disk,
  measured 924 MB on the Pi 5; not 130 / 520 MB). A worker that stops,
  hangs or can't start goes to the log and Problems, with a dialog only
  while the 3D view is shown; builds over 10 s are logged with their
  timings. Rebuild the zip and reinstall the plugin.

- **CAD Kernel plugin (branch `plugin_cad_win`).**
  - Installed as a plugin, shown in the Design section:
    - **Export STEP…** and **2D | 3D** at the drawing's top right;
    - 3D shows the part as an exact solid (OpenCASCADE, the FreeCAD
      kernel) on the left, and a CAD toolbar on the right instead of the
      values.
    - The CAD toolbar has Model (New Sketch; Extrude, Revolve, Hole;
      Fillet, Chamfer, Shell, Press Pull) and, after New Sketch, Sketch
      (Line, Rectangle, Circle, Arc, X-Line; Trim, Offset, Fillet;
      Mirror, Circular, Rectangular; Dimension).
    - **Sketch with the mouse and Extrude** (phase 1):
      - **2D | 3D** under each panel's title (no longer in the
        viewport): 3D is the 3D modeller, 2D the 2D designer.
      - New parts start empty in 3D: the three origin planes (XY, XZ,
        YZ); the plane under the mouse lights up, and a tap sketches on
        it. The first Extrude makes the body. Older parts start from
        their 2D plate.
      - New Sketch on an origin plane or a flat face (tap it), with the
        cursor's position shown next to it;
      - Line, Rectangle, Circle, Arc, snapped to the shapes' points and
        to a grid, with exact values typed afterwards;
      - Finish Sketch, then Extrude: Join or Cut, distance or through
        all, flip;
      - holes inside profiles;
      - the 3D features list with Delete.
    - The 3D features are saved in the design (`model3d`, one Undo
      step each). Send to ncCam refuses a part that has them (use Export
      STEP). Fillet / Chamfer, Hole / Revolve and Shell / Press Pull come
      in the next phases.
    - The 3D view has a CAD look: a plain background, a simple grid, and
      an orientation gizmo at the bottom left.
  - The plugin is a 24 KB zip. **Install Kernel** downloads its kernel
    once (about 130 MB, pinned by hash) into `plugins/.cad_kernel.data`,
    kept across plugin updates.
  - Performance: disk space only. The kernel runs as its own process, from
    the first 3D view (~1 s), not with the app.
  - For plugins:
    - permission `design` with `context.design` (`current()`,
      `designChanged`, `step_path()`);
    - `create_design_view` / `create_design_tools` / `create_design_panel`;
    - `context.data_folder`;
    - a page's `shutdown()`.
  - Code: `examples/plugins/cad_kernel/`, `cnc_ui/design_feed.py`;
    `docs/dev/cad-kernel-plugin.md`; `tests/test_cad_kernel_plugin.py`.
- **Tool change: the spindle's drawbar sensors guard every step.**
  - The two NPN proximity switches on the GDL80 spindle (drawbar open,
    clamped on a tool) are read on the second EL1008 (`lcec.0.8.din-1/2`)
    through one 24 V interface relay each (NPN switch → relay coil, NO
    contact → input), and passed to M6 as `motion.digital-in-00/01`.
    Inputs, polarity (`*_SENSOR_INVERT = 0` for relays) and timeouts are
    set in `[ATC]` in `lyemna_machine.ini`.
  - M6 stops before going to the rack when the spindle doesn't hold what
    the controller thinks, most importantly **a tool in a spindle the
    controller thinks is empty**. It also stops when the drawbar doesn't
    open in the pocket or above it, when a tool is still in the spindle
    after the drop, when no tool was clamped from the pocket, and when a
    change by hand wasn't done. A **Tool Change Stopped** window explains
    what to do.
  - HAL interlocks: the drawbar opens only once the spindle has been
    stopped for `SPINDLE_STOP_DELAY`. The Unclamp button does nothing
    while a program runs. The spindle can't start with the drawbar open,
    and if the drawbar opens while it turns, the feed stops and the
    program aborts (`lyemna_atc_postgui.hal`).
  - Code: `subroutines/lyemna_atc_check.ngc`, `atc.SpindleSensors`,
    `atc.fault_message`; `docs/dev/atc.md` (wiring, commissioning test).

- **Start from line: the spindle no longer stops in the first tool.**
  - While LinuxCNC skipped to the line, the M6 before it (a remap, so a
    subroutine) really ran. Its tool change stops the spindle that the
    resume sequence had started, so tool 1 cut with the spindle off.
  - From a line in a later tool, the earlier M6 lines would have changed
    tools through the rack.
  - LinuxCNC now runs a copy of the program (same line numbers): before
    the line, it has no remapped codes (`[RS274NGC] REMAP`) and no
    subroutine calls. After the run, the program is opened again.
  - Code: `resume.skip_safe_lines`, `LinuxCNCBridge.run_from_line`;
    `docs/dev/start-from-line.md`.

- **Settings › Save is fast again** (about 5 s → under 0.1 s on the
  Windows PC). Every Save re-installed the app stylesheet, which restyles
  all ~2,100 widgets, even when the scrollbar width had not changed. It is
  now applied only when Settings › Interface › scrollbar width changes
  (`interface_settings_page.save`).
- **The controller turns the screen for the portrait (kiosk) layout.**
  - Settings › Interface › **Portrait: turn the screen**: Don't turn (the
    default), Turn left or Turn right. Portrait turns the screen that way,
    Landscape turns it back, and the controller turns it again at start.
  - After a turn, **Keep this screen orientation?** counts down 15 s;
    without Keep the screen turns back.
  - The touch screen turns with the picture (`xinput map-to-output`; it
    needs `sudo apt install xinput`, and Problems says so when a touch
    screen is found without it).
  - X11 (`xrandr`) and Wayland (`wlr-randr`); not on Windows.
  - The portrait window now fills the screen's free area and follows the
    screen when its size changes.
  - **Narrow portrait screens** (under about 1058 px): Settings and Help
    move from the button row to two small icons in the top bar, which
    drops the version and machine name.
  - Code: `cnc_ui/display_rotation.py`; `docs/dev/screen-layout.md`.
- **Portrait (kiosk): the position beside the jog buttons.** On the
  Machine page the DRO sits left of the jog section instead of above it,
  and the gaps around the Z buttons are narrower, so the page is 587 px
  tall instead of 734 and the jogging shows whole above the keyboard.
- **Portrait (kiosk): a taller page.** The height is now shared 5 : 4
  (was 3 : 2) between the 3D view with Spindle / Feed / Main and the page
  with the keyboard: on a 1080 × 1920 screen the page gets about
  500-520 px (was about 445), enough for the whole Machine page, and the
  3D view about 700 px (was about 800).

- **`lyemna_logo.nc`: the logo stands over the text.** The head logo is
  now 60 mm tall (was 30), centred above "Lyemna" with a 6 mm gap,
  instead of left of it. The program is 90 × 96 mm; the work zero is the
  text's lower left (`LOGO_HEIGHT` in `tools/make_lyemna_logo_nc.py`).
- **3D view: a rapid over a plunge stops where the plunge starts.** The
  retract after a closed contour (as in `lyemna_logo.nc`) went back up
  the plunge's line, and the orange and purple overlapped. The part of a
  vertical rapid over a plunge at the same X/Y is no longer drawn.
- **Macros tab (Program page).**
  - Write, save, search, run and delete G-code macros, each with a name,
    a description and the G-code. The number (P9001, P9002...) is given
    automatically and can't be changed.
  - A macro runs from **Run** once it's open, so its code is in view.
  - A macro runs after a confirmation, only when the machine is on, homed
    and idle, and only as saved.
  - Macros are kept in `macros.json` next to the ini. Each one is also
    written as the subroutine `lyemna_macro_<id>.ngc`, so loops and
    parameters work and a program can call it
    (`o<lyemna_macro_9001> call`).
  - M2, M30, M60, % and subroutine definitions are refused.
  - In the Windows simulation, a macro's lines are sent one by one, and
    plain MDI moves (G0/G1 with G90/G91, G53) now move the simulated
    machine.
  - Code: `cnc_ui/macros.py`, `macro_store.py`, `widgets/macros_page.py`;
    notes in `docs/dev/macros.md`; tests in `tests/test_macros.py`.

- **The program's tools in colour, with show / hide in the tool rack.**
  - Each rack slot has a soft colour, eight of them: slot 1 slate blue,
    2 teal, 3 sage, 4 steel blue, 5 lilac, 6 salmon, 7 tan, 8 olive;
    slot 9 starts over. Change them in Settings → 3D View → Colors → **Slots**.
  - A tool the program uses has its SLOT box filled with its slot's
    colour, and its cutting moves are drawn in it.
  - A tool outside the rack takes a colour the program doesn't already
    use.
  - Tap the SLOT box to hide or show that tool's moves.
  - Code: `resume.tool_per_line`, `ToolpathActor.set_tool_colors` /
    `set_hidden`, `ToolRack.set_program_tools`; tests in
    `tests/test_program_tools.py`.
- **New sample program `nc_files/lyemna_logo.nc`:** the Lyemna head logo
  and the "Lyemna" text, 119.5 × 30 mm.
  - T1 cuts the text 2 mm deep, and T2 engraves the logo 0.5 mm deep.
  - After each tool change the program sets G43 H and restarts the
    spindle.
  - It's made by `tools/make_lyemna_logo_nc.py`, which traces the centre
    lines of `cnc_ui/icons/logo_01.png` and reuses the text paths of
    `nc_files/lyemna.nc`. The tracing thins the lines, smooths them with
    a moving average (no pixel steps), then simplifies them
    (Douglas-Peucker).

- **Path colours in Settings → 3D View → Colors.**
  - You can set each of these: feed, rapid, plunge, already run, selected
    line, out of travel / zone, tool change trace, TLS trace and jog trace.
  - Each colour has a Default button, and Reset to Defaults puts back all
    of them.
  - The colours are saved per theme and applied at Save, which rebuilds
    the UI like a theme change.
  - The UI's orange is now its own colour (`UI_ORANGE`), so recolouring
    the rapids doesn't recolour the buttons.
  - Code: `cnc_ui/toolpath_colors.py`; tests in
    `tests/test_toolpath_colors.py`.

- **Start from line is reviewed, then resumed safely.**
  - Play with Start from line armed opens a review window. It shows the
    state the program has reached at the line (tool, spindle, feed,
    coolant, units, workspace, tool length, start position) next to the
    machine now, any problems that block the start, and the resume
    sequence.
  - The resume sequence lifts to the home Z, changes the tool if needed,
    sets the tool length, starts the spindle with a delay, turns on the
    coolant, then moves over the start point and feeds down. The program
    runs from the line only once that sequence has finished.
  - Before, LinuxCNC started with the spindle off and moved straight from
    wherever the tool was.
  - A line in the middle of an arc moves back to the arc's start.
  - The selected program line is drawn in green (`#02d133`) in the 3D
    view, and its line number in the program text is green too. Purple
    and then cyan were tried first and didn't show well.
  - Tap the path in the 3D view to select its line on the Program page.
    Double-tap it to arm Start from line there and open the review.
  - Cancel in the review turns Start from line off and clears the
    selected line.
  - The Program page's text-size slider is centred with its percentage.
    Windows drew it near the top of its row.
  - Code: `cnc_ui/resume.py`, `widgets/resume_dialog.py`,
    `LinuxCNCBridge.run_from_line`; notes in `docs/dev/start-from-line.md`;
    tests in `tests/test_resume.py`.

- **Bottom panel tooltips name the G-code.** Flood (M8 / M9), Mist
  (M7 / M9), TLS (`o<lyemna_tls> call [0]`), Rack (M26 / M23) and Dust
  air (M64 / M65 P with the dedust output number from Settings → ATC).

- **Sidebar order:** Machine, Program, Tools, ATC, Probe, Zones, Design,
  ncCam, Calculator, Plugins, Settings, Help (then Shutdown). Design and
  ncCam follow the machine sections, and Settings sits next to Help.

- **Shutdown asks first.** The sidebar's Shutdown button and closing the
  window open a "Shut Down" question (Cancel / Shut Down). While a
  program runs, it says the program stops too. A stray tap no longer
  stops LinuxCNC, which exits with its display.
  (`CncMainWindow._confirm_close`, `tests/test_close_confirm.py`.)

- **Settings: removed the empty General, G-code and Text Editor pages.**
  They were placeholders with no settings. The Program group is gone,
  and the dialog now opens on Interface. The manual's Settings
  screenshot is updated.

- **ncCam Preview: the real part, and only the material left over it.**
  - The part is always drawn from its own mesh: smooth walls, closed
    underneath, holes you can see through.
  - The simulated stock is drawn opaque, and only where material is left
    above the part. It used to be a see-through surface lying on the
    part, and the two flickered.
  - Material the program leaves (tabs, inside corners, a thin band on
    chamfers and fillets when "Finish sloped faces" is off) stays
    visibly orange.
  - Code: `simulate.part_on_grid`, `part_reach`, `surface_states` and
    `quad_states`.
  - The view hands VTK only the visible triangles. The stock is drawn no
    lower than the part, and has a bottom outside the part's footprint.
  - Each frame redoes only the area it cut (2-4 ms).
  - Walls facing sideways to the camera no longer go black (some ambient
    light).

- **Settings → Interface → Screen layout: Landscape or Portrait
  (kiosk).**
  - **Portrait (kiosk)** stacks everything for a screen turned upright:
    top bar, 3D view, Spindle / Feed / Main, the section buttons in one
    row, the page, then the keyboard.
  - Applied at Save. The UI is rebuilt the way a theme change rebuilds it
    (`CncMainWindow._rebuild_ui`, now shared by both), but without
    reloading the theme modules. It waits for a running program to stop.
  - The window takes the layout's size: 1080 × 1910 for portrait, 1910 ×
    1010 for landscape, kept inside the screen.
  - `SideBarWidget(horizontal=True)` gives the row of section buttons.
  - The setting is saved as `interface/layout` (`interface_config.load_layout` /
    `save_layout`, validated).

- **Thinner section headers, tighter keyboard.**
  - The Spindle / Feed / Speed / Main title strips have 1 px padding
    (was 4 px).
  - The on-screen keyboard has 2 px between keys (was 4) and 3 px around
    them (was 5).
  - The keyboard is as tall as the bottom panel and lines up with it.
    Its rows and keys stretch to fill the space they are given, and every
    gap stays exactly 2 px.

- **Machine page: Go XYZ0, Go Home and G30, all Z first.**
  - A tall **XYZ0** button left of X0/Y0/Z0: Z lifts to the home height
    (only if it is below it), X/Y go to the work zero, then Z goes down
    to Z0.
  - The Home button no longer says G28. Until the machine is homed it
    homes; then it reads **Go Home** and moves to the ini's HOME
    position, Z first, then X/Y (`G53`).
  - A **G30** button under Home: **Go** moves Z to the stored G30 Z,
    then `G30`; **Set G30 Here** sends `G30.1`.
  - Each asks before moving. The lines go out together through the
    bridge's new `mdi_lines()`, and the zones check them as one path,
    each line from where the one before ends (`zones.mdi_lines_hit`).
    G30 lines use stored parameters and aren't checked.
  - A small gap separates the Go buttons from the Home buttons.
  - The empty A/B/C Go column is hidden on a 3-axis machine, and the Go
    and Home buttons are 64 px wide (XYZ0 is 56 px), so the jog section
    still fits 850 px with an A/C cross.
  - `MessageDialog` gained `default` and `clicked_label`, and
    `ask_choice()` picks between several buttons.

- **ncCam 3D view: radial background.** Lighter in the centre, so the
  part stands out, fading to the usual viewport colour (`app_bg`) in the
  corners. The centre colour is per theme (`nccam_bg_center` in
  `theme.py`). A VTK older than 9.3 keeps the plain background.

- **XHC WHB04B-6 plugin 1.1.0: the RESET key is the E-stop.** The
  driver has no E-stop pin. Its RESET key only toggled machine on/off,
  which doesn't latch a stop and can't power the machine back on after an
  E-stop, so the key seemed to do nothing. RESET now calls the plugin
  API's new `machine.estop()` (`estop` permission). That's the same
  latched E-stop as the screen button, even while a program runs. No
  plugin can release an E-stop. `halui.machine.on/off` are no longer
  taken from the ESP32 pendant. Reinstall the plugin from
  `plugins/xhc_whb04b_6-1.1.0.zip` and accept the new permission.

- **Fix: startup error hidden behind the splash.** When LinuxCNC can't
  be reached at start, the error dialog opened behind the splash screen,
  which stayed until the dialog was answered. The splash now closes
  before the main window shows (`main.py`).

- **Help › Drawings uses the tab bar's zoom slider**: on the Drawings
  tab the slider right of the tabs zooms the drawing (25-800 %, 100 % =
  Fit); the drawing's own − / + buttons are gone, **Fit** stays and moves
  the slider back to 100 %. On Manual and G-code the slider is still the
  text size; it is hidden on Startup G-code and About.

- **Sample drawings for development**: `tests/fixtures/drawings/`
  has the same made-up part as PDF (2 pages), SVG, PNG, JPG and BMP.
  `tools/make_sample_drawings.py` makes them; `--install` copies them to
  `drawings/samples/` to try Help › Drawings. A test opens each one.

- **Help page: text size and Fullscreen** at the right of its tabs. The
  slider zooms the Manual and G-code text; Fullscreen gives Help the
  whole window (top bar, sidebar and 3D view hidden).

- **Help page.** The Help section (a placeholder until now) has five tabs:
  - **Manual**: the customer manual (`docs/user/`), with a chapter list,
    Back and a search across chapters. New chapters: front page
    (README), Getting started, Machine page, ATC, Probe and TLS,
    Calculator, Plugins, Help, Troubleshooting. Screenshots in
    `docs/user/images/`, made by `tools/make_doc_screenshots.py`. The same
    Markdown files serve the repository and the website.
  - **G-code**: a G-code reference (`docs/user/gcode-reference.md`):
    LinuxCNC G/M codes for this machine and the Lyemna specifics (M6, M23,
    M26, TLS, pendant MDI commands).
  - **Drawings**: open a PDF, PNG, JPG, BMP or SVG drawing from
    `drawings/` or a USB stick; page turning, − / + / Fit, drag to pan.
  - **Startup G-code**: setup lines sent once each time the machine is
    switched on and homed (only modal setup codes are accepted; saved in
    `startup_gcode_settings.json`), with Run now.
  - **About**: version, machine configuration, LinuxCNC / Qt / VTK /
    Python versions.

- **Program page: text size in the header row.** The slider now sits
  before Start from line (Load File) and before Copy (Editor); the − / +
  buttons are gone.
- **Program page: find a line.** A search box at the right of the Load
  File / Editor tabs: a line number jumps there, text goes to the next
  line that has it.
- **Settings → Interface → I have a keyboard.** Hides the on-screen
  keyboard at start and at Save (off by default).
- **Position DRO:** the Machine / Workspace / DTG names use the numbers'
  font (monospace, bold) at 14 px, smaller than the 20 px numbers.
- **Shutdown button** is as tall as the Dust air button (72 px).

- **3D view: the mouse preset is for Orbit mode only.** With Pan or Zoom
  picked on screen, a left mouse drag now pans or zooms (as a finger
  does); the middle and right buttons keep the preset.
- **Tools settings moved** from Settings → Machine to a **Tools tab** of
  Settings → 3D View, after Visibility and Global (it only changes how
  the tool is drawn).

- **Tool transparency works the right way round on the Pi.** VTK 9's
  default pass for see-through objects mixed the colours backwards on the
  Pi's GPU (a higher transparency gave a more solid tool). Both 3D views
  now use depth peeling. Zone fills, the workspace pin and ncCam's stock
  are now as faint on the Pi as on the Windows PC.
- **Checkboxes are visible.** One shared style (`theme.CHECKBOX_STYLE`):
  a 20 px box with a `text_muted` outline, `accent` fill when ticked.
  Used in Settings › Tools, Settings › 3D View and the tool library
  dialogs.

- **3D tool drawn as one clean body.** The bit's flute and shank met on
  hidden lids inside the tool, and the shank ran on up through the holder
  (out of its top). With the tool transparent, or zoomed in on the Pi,
  those showed through and the tool looked like two overlapping tools.
  The mesh is now a single outer shell (bit cut where the holder starts),
  and back faces are not drawn.

- **Show or hide the tool holder**: Settings → Machine → Tools has "Show
  the holder in the 3D views", **off by default**. Off, both 3D views and
  the side view draw only the bit. It applies at Save. Saved as QSettings
  `viewport_globals/show_tool_holder`.

- **Tool transparency**: Settings → Machine → Tools has a slider, 0 %
  (solid) to 90 %, **25 % by default**. The built-in default holder is
  now the ER16 collet nut (was ER20). It makes the tool see-through in the
  machine's 3D view and in ncCam's playback, and the side view shows it.
  It applies at Save. Saved as QSettings `viewport_globals/tool_transparency`.
  The 3D View page's Save and Reset to Defaults no longer touch the other
  pages' values in that group.

- **Tool library: bits and tool holders.** The **Tools** page has two tabs
  now, **Tool Table** and a new **Library**.
  - **Library tab**: the bits and holders you own, each with an icon drawn
    from its real shape, and a side view of the selected one on a mm grid.
    - Types: flat, ball and bull nose end mills, V-bit / chamfer,
      surfacing, drill, spot drill, plasma, laser and probe.
    - A holder is a stack of segments from its bottom face up.
    - Buttons: New… (a type picker), Edit…, Duplicate, Delete, Set as
      Default, Add to Tool Table, and filters with search.
    - A new machine starts with generic metric bits and holders (ER11 to
      ER32 nuts, ISO20, ISO30 and BT30 holders).
  - **Import…** adds the bits and holders of a **Fusion 360 tool library**
    (`.json` or `.tools`) from `tool_libraries/` or a USB stick. Inch
    libraries are converted. Holders are kept once. What is skipped, and
    why, is shown before you confirm.
  - **Tool Table tab**: a **Bit / Holder** column, and **Bit & Holder…**
    to pick a tool's bit, holder and stickout. It can also copy the bit's
    diameter and name into the table.
  - **Settings → Machine → Tools**: the default bit, holder and stickout,
    for tools with none of their own. The default bit is drawn at each
    tool's own diameter.
  - **3D views**: the tool in the spindle, and ncCam's playback tool, are
    drawn with their real bit (orange flutes `#f5a623`, grey shank
    `#a3abb5`) and holder (blue `#408cd9`). They redraw on every tool
    change. The tool length offset still comes from the tool table.
  - **ncCam** reads a tool's type, flutes and flute length from its bit;
    the name rules ("2F CL22") remain for tools with no bit. Probes, spot
    drills and plasma/laser bits are not offered.
  - Saved as `tool_library.json` next to the ini: checked on load (ranges,
    sizes, references, 4 MB), written atomically, and a file that doesn't
    load is kept as `.bad` at the next save.
  - New: `tool_library.py`, `tool_library_store.py`,
    `widgets/tool_library_page.py`, `tool_library_dialogs.py`,
    `tool_graphics.py`, `tool_mesh.py`, `tool_settings_page.py`. Tests:
    `tests/test_tool_library.py`. Docs: `docs/user/tools.md`,
    `docs/dev/tool-library.md`.

- **3D view: the tool marker is drawn at the tool tip.** With a tool
  length offset on (G43, after M6 / TLS on the real machine) the marker
  was drawn one tool length above the path, and after Zero Z the grid
  seemed to stay ~70 mm under the tool. Path, grid, zones and the marker
  now all use the tool tip. The sim (no tool length) looks the same as
  before.
- **Program page: text size.** A Text size bar (− / slider / +, 50-250 %)
  under the Load File and Editor headers zooms the program text; each tab
  remembers its size.
- **New sidebar icons.** One consistent line set (`nav_*.svg`) for
  Machine to Help.
- **Spindle STOP icon is filled.**
- **3D view legend: "Tool change" is now "Change".** Same pink trace
  colour, shorter label.
- **Spindle RPM follows the program.** S shows the speed of the line that
  is running (motion's speed, not the interpreter's read-ahead S); the Set
  RPM box follows the program's S while the spindle turns; Actual RPM
  shows the speed sent to the drive on a spindle without a speed sensor
  (it read 0 on the EL7 machine). `nc_files/lyemna.nc` now runs the
  spindle: `S18000 M3`, a 5 s spin-up, `M5` at the end.
- **Fixed: programs with tool words no longer fail to load.** Files with
  `T` words or `G43 H` (for example `T07 M06` / `G43 Z3. H07`, as most
  CAM posts write them) stopped with "the G-code interpreter crashed while
  parsing this file (exit code -11)". The toolpath preview now parses a
  copy with the tool-table words blanked out (`T`, `G43`/`G43.2 H`,
  `G41`/`G42 D`, `M61 Q`, `G10 L1/L10/L11`). The path and line numbers
  are unchanged, and the program that runs on the machine is not touched
  (`gcode_interp.strip_tool_words`, `tests/test_gcode_interp.py`).
- **ATC page: Teach buttons removed.** The "Teach (from the current
  machine position)" group (Pocket 1, Last pocket, Pocket Z, Safe Z,
  Change position) is gone; rack and change positions are typed in
  Settings → ATC.
- **Top bar: the Probe and TLS badges tell whether the machine has the
  device, and whether it is touched.** TLS works the same way, from
  `[DISPLAY] TLS_PIN` / `TLS_INSTALLED`. MPG, Probe and TLS badges have
  tighter padding (1 × 5 px) and are vertically centred; ON / wired is
  the rapid-move colour `#ffab40` with dark text.
  Probe: `Probe: OFF` (dark blue) when no probe is
  wired, `Probe: ON` in the rapid-move colour when one is, `Probe: ON` red while it is
  touched. Detected from
  HAL (a signal driving `[DISPLAY] PROBE_PIN`, default
  `motion.probe-input`), or forced with `PROBE_INSTALLED = YES/NO`. The
  machine ini reads the probe's own input (`not.7.out`), so pressing the
  TLS no longer lights the Probe badge.
- **XHC WHB04B-6 pendant plugin** (`examples/plugins/xhc_whb04b_6`, branch
  `xhc_whb04b_6`): the wireless MPG through LinuxCNC's `xhc-whb04b-6`
  driver, wired with `halcmd` while the plugin is enabled (takes over the
  ESP32 pendant's jog and halui inputs, gives them back on disable); macro
  buttons as MDI commands from its settings. No change to the app.
- **Zones: a real-looking built-in vise.** Base, body, rails, movable and
  fixed jaws with jaw plates, handle and collar, in two shades, after a 6"
  Haas HMV-6F-08; a new Vise zone starts at 590 × 230 mm (170 mm model).
- **Zones: STEP models are more forgiving.** Free-form faces are left out
  instead of refusing the file, dense faces aren't refined, and big files
  (over 3 MB) suggest exporting STL from the CAD instead.
- **Zones: STEP models.** Load model… takes .step / .stp files as well as
  STL: they are converted once, in the background, with ncCam's STEP reader
  to `zone_models/<name>.step.stl`.
- **Zones map: zoom and pan.** + / − / Fit buttons, mouse wheel and pinch
  zoom (about the cursor or fingers); drag on empty space, or with the
  middle or right mouse button, to pan.
- **Zones in the 3D view.** Each zone is hatched with diagonal lines, with
  its name and top Z ("Full height" when it has none) in grey lying flat
  on it, turned along a tall narrow zone like on the map, sized in mm so it
  zooms with the zone. Text size (12 mm) and hatch spacing (15 mm) are the
  same on every zone. A
  **3D** toggle per zone row shows or hides it there, and **View → Show
  Zones** shows or hides all of them (startup default in Settings → 3D
  View).
- **Zones: MDI moves are checked.** A G0/G1/G2/G3 MDI line (MDI tab,
  Terminal, Go X0/Y0/Z0, plugins) that would go through a zone is refused
  before it reaches LinuxCNC, with the zone and the point in Problems.
  G90/G91, G20/G21, G53, work offsets and arcs are followed. New:
  `bridge.set_mdi_check` / `mdiRefused` / `modal_state()`,
  `zones.mdi_path` / `mdi_hit`, `ZoneGuard.check_mdi`.
- **Zones page.** It shows the Machine page's own jog section (moved in
  while Zones is open, back when leaving) instead of separate jog buttons;
  the title and help text are gone. Each zone row has a **Grid** toggle:
  the 3D view then shows only the zone's footprint on the grid.
- **Zones.** New sidebar section (in place of Manual): areas the tool must
  never enter - vise, TLS, ATC rack, rotary axis, clamps, keepouts.
  - Zones map in the left column: draw, move and resize zones, with
    snapping; the spindle shows on it.
  - Zones page: jog at the top, the zone list with On/Off, + Draw zone and
    + Add, and each zone's settings (corners from the spindle, full height
    or top Z, fit to the ATC rack or the TLS, clearance).
  - A program that enters a zone: its moves turn red, a Zone alarm says
    where, and Play is refused.
  - Jogs (screen and keyboard) stop at a zone's edge, Z included.
  - 3D view: each zone's outline and floor, with a built-in fixture model
    or a loaded STL (copied into `zone_models/`).
  - Saved in `zones_settings.json` next to the ini.
  - Manual (valves and outputs by hand) moved to Settings → Machine →
    Manual; the "Dead Zone" placeholder was removed.
- **3D view: the grid follows a Z touch-off.** The XY grid (and the fine
  1 mm grid and its numbers) now lies at the work Z zero instead of machine
  Z 0, like the origin marker; X and Y already followed the work zero.
  The workspace pin and its G54... tag move with it.
- **ncCam: solid tool.** The tool in the preview is drawn fully opaque
  (was 85 % opacity).
- **ncCam: less see-through stock.** The simulated stock in the preview is
  drawn at 90 % opacity (was 75 %), so it reads as solid material.
- **ncCam preview colours.**
  - The **Stock** toggle is on at first.
  - The simulated stock is orange (`#f08a3c`) for every material, and less
    see-through: 75 % opacity instead of 45 %.
  - The part is lighter and less grey: `#c8d4e8` instead of `#9aa7bd`.
    This also changes the Design drawing's plate fill.

- **Smooth 3D view of designed parts.** A design's 3D mesh follows its
  shapes' true curves (round holes, rounded corners, slot ends) instead of
  the height grid's stair-steps: signed distances per shape, combined in
  feature order for each height, contoured with marching squares
  (`design_geometry.smooth_mesh`). The part is closed underneath (a bottom
  face on the bed, with its through openings). It is also much lighter (about 15,000
  triangles instead of 200,000 for the example plate). The planner still
  uses the exact height grid.
  - New setting: Settings → 3D View → Global → **Designed Part
    Smoothness**: Draft, Normal (default) or Fine (200 / 400 / 900 grid
    cells along the longer side). It applies at the next Send to ncCam.
- **Part designer**, a new **Design** section in the sidebar (replacing the
  Drawings placeholder; ncCam's Model step has a **Design a Part…** shortcut):
  draw a 2.5D part on the controller and send it to ncCam.
  - A plate (width, depth, thickness), then features: pocket, through cut,
    hole, island and outline, on rectangle (rounded, rotated), circle,
    slot, polygon or polyline (lines and arcs) shapes.
  - Linear and circular patterns; mirror left-right and front-back.
  - Values are typed; points can be placed on the 2D drawing (left column)
    with snapping to the grid and to key points. Undo / Redo, Hide,
    Duplicate, reorder.
  - Saved as `.lyd` (JSON) in `design_files/`, every file fully checked on
    load (`cnc_ui/nccam/design.py`). An example: `mounting-plate.lyd`.
  - Send to ncCam: features are applied to ncCam's height grid
    (`design_geometry.py`); holes keep their exact size. ncCam's analysis
    is split (`model.build_features`) and the planner asks the part for
    its heights (`Part.heights_on`), so STEP and designed parts share one
    path.
  - Spec: `docs/dev/part-designer.md`; manual: `docs/user/part-designer.md`;
    tests: `tests/test_design.py`.
- **Mouse buttons for the 3D views** in Settings → Interface. Three
  presets for what each button drags:
  - Middle: Orbit, Left: Pan, Right: Zoom
  - Middle: Zoom, Left: Orbit, Right: Pan
  - Middle: Pan, Left: Orbit, Right: Zoom (default, as before)
  It applies at Save to the machine 3D view and to ncCam's view, which now
  also keeps the part level when orbiting. The wheel still zooms. The
  on-screen Orbit/Pan/Zoom buttons start on the preset's left button and
  still change what a touch drag does. Saved as QSettings
  `interface/mouse_buttons`. New test: `tests/test_interface_config.py`.
- **Blue keyboard**: Shift, Caps, Ctrl, Alt, Tab, Enter, ... are now
  `#0f1027` (the Blue interface background) instead of `#0a0b1d`.
- **G54 and G59 swap colours**: G54 is now teal (`#3dab9f`), G59 bright
  cyan (`#22d3ee`), in the 3D view (paths, workspace markers) and wherever
  the work offset colours are used.
- **Home buttons show the homing state.** After Reset, while the machine
  is on and an X/Y/Z axis isn't homed, the G28 Home button blinks orange
  (`#ffab40`, every 0.5 s). While homing, G28 and the Home buttons of the
  axes being homed are green (`#3d9f6e`), with dark text.
  - New `bridge.homingChanged(axes)`, from LinuxCNC's per-joint `homing`
    flag (a gantry axis homes when any of its joints does). In the Windows
    simulation, Home now takes 1.5 s, so the colour shows there too.
- **Tool change and TLS moves have their own trace colour** in the 3D view:
  pink (`#f06fd1`) for the M6 routine (rack included), lime (`#c6e04a`) for
  the tool length sensor. Jogs stay orange. They show during a program too,
  where the routines leave the path. The legend lists them, and **Clear**
  clears all of the trace.
  - `lyemna_m6.ngc` and `lyemna_tls.ngc` report `(DEBUG, ATC|op=start)` /
    `op=end` and `TLS|op=start` / `op=end`, each start after `M66 E0 L0`
    so the moves before it finish first and keep their colour.
  - A routine stopped by an abort sends no end; the colour stops when the
    interpreter goes idle.
- **Lyemna logo in the top bar.** The "Lyemna" chip now starts with the
  logo (the head from `icons/logo_01.png`, 24 px), drawn as line art in the
  chip's text colour, so it follows the theme.
- **Fixed: OpenGL errors on exit.** Closing the controller stops both 3D
  views (machine and ncCam) first; Windows no longer logs
  "wglMakeCurrent failed ... The handle is invalid".
- **ncCam: STEP file to G-code.** A new **ncCam** page replaces Logs in
  the sidebar. It works in four steps, with its own 3D view in the left
  column:
  1. **Model**: open a .STEP/.STP file from the new `step_files` folder
     (or a USB stick, copied there), with five example parts, and choose
     the side that faces up
     (or tap a face). Pockets, openings, steps, holes and the outline are
     found and coloured.
  2. **Stock & Zero**: material, stock size (fit to the part or typed),
     tabs, and the work zero (9 points, Z on the stock top or the bed).
  3. **Operations**: flatten the top, pockets, holes (drill or spiral),
     sloped faces in 3D (off by default) and the cut-out with tabs. Tools
     come from the tool table; quality is Fast, Balanced or Smooth.
  4. **Preview & Load**: run time, a material-removal playback and checks
     (no rapid into material, no gouge, machine travel, tool cutting
     length). Save to `nc_files/ncCam/` and load the program.
  - The STEP reader has no new dependency: it covers plane, cylinder,
    cone, sphere and torus faces and refuses free-form surfaces with a
    message. Feeds and speeds come from the material, the tool's diameter
    and flutes (read from its name, e.g. "2F CL22") and the ini's maximum
    velocity.
  - New tests: `tests/test_nccam.py`, with five STEP fixtures. See
    `docs/user/nccam.md` and `docs/dev/nccam.md`.
- `tests/test_theme.py` reads the sources as UTF-8 (it failed on Windows
  on non-ASCII characters).
- **Fixed: the on-screen E-Stop now stops the real machine and stays
  stopped.** `EL7_machine.hal` loops LinuxCNC's own enable
  (`iocontrol.0.user-enable-out`) into the E-stop input, together with the
  hardware chain (EL1008 DI6) and the EtherCAT bus state (`lcec.0.all-op`).
  Before, a screen or pendant E-Stop turned the machine off without
  latching a stop, so one Reset powered it again.
  - The machine now starts in E-stop: release E-Stop on screen, then
    press Reset (docs/user/e-stop.md).
  - Losing the EtherCAT bus now trips the E-stop (docs/dev/estop.md).
- **Install note:** the icons need Debian's `python3-pyside6.qtsvg`
  package (docs/dev/install.md).
- **Themes apply at once.** Saving a new interface theme rebuilds the UI in
  that theme straight away, with no restart: the LinuxCNC connection, HAL
  pins, settings and plugins are kept, and so are the page, the loaded
  program and the Problems/Output/Terminal entries. While a program runs
  or is paused, the change waits until it stops. Held jogs are stopped
  first.
  - New: `theme_reload.py` (re-imports the theme-dependent modules),
    `qt_util.connect_while` (lambda connections tied to their widget),
    `ui_hal.py` (the lyemna-ui HAL component, created once),
    `bridge.replay_state()`, `viewport.shutdown()`, `topbar.shutdown()`,
    `machine_panel.stop_all_jogs()` / `log_snapshot()` / `restore_logs()`.
  - Fixed: the top bar's Wi-Fi/Bluetooth checks no longer raise "already
    deleted" errors when it is deleted (at exit too).
- **Blue is the default** interface theme and keyboard theme.
- **Blue interface theme.** A third theme in Settings → Theme → Interface:
  indigo-navy background (`#0f1027`), navy panels (`#0e162e`), blue-tinted
  borders and a steel-blue accent (`#538297`).
- **Blue keyboard theme** to match it, on a blue body (`#0e2844`):
  - letters, digits and Space: lighter navy (`#0f162e`);
  - Shift, Caps, Ctrl, Alt, Tab, Enter, ...: dark indigo (`#0a0b1d`);
  - arrows: steel blue (`#16324a`); Esc: orange (`#e8622c`);
  - a modifier that is on turns the accent steel blue (`#538297`).
- **Interface themes.** Settings → Theme has a new Interface section,
  above the keyboard themes, with **Dark Blue** (the existing look,
  default) and **White**. Only colours change. The theme applies at
  the next start of the controller.
  - All widget colours now come from `cnc_ui/theme.py` palettes. Icons are
    recoloured for the White theme.
  - The 3D view background, grid and feed path follow the theme.
  - Slider fills now use the accent blue in both themes, instead of the
    desktop's highlight colour.
  - The Navy Orange keyboard keeps its light key text under any interface
    theme. Arrow icons take the key's text colour.
  - New test `tests/test_theme.py` checks the palettes and that widgets
    have no hard-coded colours.
