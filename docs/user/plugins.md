# Plugins

Plugins add features to the controller: a page of their own, extra
buttons, support for a handwheel. Tap **Plugins** in the sidebar to use
them. You install, switch on and remove them in **Settings → Plugins**.

![The Plugins page](images/plugins-page.png)

## The Plugins page

Each plugin that is switched on and has a page shows as a tab here, with
its name and icon. Tap a tab to use that plugin.

With no plugin running, the page says "No active plugins". Its **Manage
Plugins** button opens Settings → Plugins.

## Plugins with a page of their own

Some plugins add a page of their own, with a button in the sidebar
(before **Settings**), instead of a tab on the Plugins page. Tap the
button to open it, like Machine or Program. You can move or hide the
button in **Settings → Sidebar** (see [Interface](interface.md)).

A plugin page can sit beside the 3D view, like the other pages, or use
the whole screen right of the sidebar.

These pages use the controller's own parts: the same position display
(DRO), the same G-code editor and the same buttons as the other pages,
in your theme's colours.

### Example: Operator

The **Operator** plugin is an example of such a page. Its file is
`operator_page-<version>.zip`: put it in the **Plugins** folder (or on a
USB stick) and install it as below. Your supplier makes it with the
controller's packaging tool.

- **Position:** the same DRO as the Machine page, with its **Zero**
  buttons.
- **MDI script:** a G-code editor with a few lines. Tap a line, then
  **Run Line**: the controller shows the line and asks before sending
  it, then moves to the next line. Comment lines (in brackets) and
  empty lines are skipped. **Clear** empties the editor. Your lines are
  kept while the controller runs.
- **Mist** and **Flood:** switch the coolant. They light up when the
  coolant is really on.
- **Safe Z:** raises the spindle to the top of its travel (machine
  coordinates), after you confirm.

The buttons work only while the machine is on.

The Operator page uses the whole screen: the 3D view and the Spindle /
Feed / Main panel are hidden while it is open. When a program runs they
come back, so **Pause** and **Stop** are always at hand.

## Settings → Plugins

Open **Settings** in the sidebar, then **Plugins**, or tap **Manage
Plugins**. Changes on this page apply right away: there is no need to
tap Save.

**Plugins are programs that run inside the controller, with access to
the machine and your files. Install only plugins from people you trust.**

### Installed plugins

Each installed plugin has a row with its name, version, author and
description, its license when it gives one (for example "Lyemna Plugin
License" for a plugin bought from Lyemna), and what it may do on the
machine:

- read the machine state (machine on, E-stop, position);
- switch the mist and flood coolant;
- send MDI commands (G-code) to the machine;
- trip the E-stop (for a handwheel's stop key). A plugin can never release
  it: you do that on the screen;
- read the part designer's design and write STEP files (no machine
  access);
- or "No machine access."

| Button | What it does |
|---|---|
| **Enable** | Switches the plugin on. A window lists what it may do; tap **Enable** to confirm. The button then reads **Enabled**. |
| **Enabled** | Tap it to switch the plugin off. Its tab leaves the Plugins page. |
| **Uninstall** | Removes the plugin and deletes its folder (you are asked first). |

If a plugin can't be used (a broken or unknown file), its row says
"Can't be used" and why. If it can't start, the page says so and the
reason is in the **Problems** tab of the Machine page.

### Installing a plugin

**From a .zip file**

1. Copy the plugin's `.zip` file onto a USB stick (or into the
   controller's plugins folder).
2. Tap **Install from .zip…** and pick the file. The list shows each
   zip's **Version** and **Date** (when the zip was made), so you can
   tell an older copy from a newer one; "?" means the file isn't a
   plugin the controller can read.
3. The window lists what the plugin may do on the machine. Tap
   **Install**.
4. Tap **Enable** on its row to use it.

Installing a plugin you already have replaces it with the new version
(you are asked first).

**From a repository**

A repository is a list of plugins on the internet, for example your
dealer's.

1. Tap **Set Repository…** and type its address (it starts with
   `https://` and ends with `index.json`). The button then shows the
   address; tap it to change it.
2. Tap **Browse Repository**. The plugins it offers are listed under
   **Repository**.
3. Tap **Install** on the one you want, or **Update** when a newer
   version of one you have is offered. **Installed** means you already
   have that version.

## When a plugin has a problem

The problem window says it comes from the plugin (“From the plugin …”).
Its **Send Bug Report** writes to the plugin's author when the plugin
gives an address, else to Lyemna. See
[Troubleshooting](troubleshooting.md#when-something-goes-wrong-the-problem-window).

## CAD Kernel

The **CAD Kernel** is the 3D part of the **Design** section: the part as an
exact solid, and STEP files. It is **built into the controller**: there is
nothing to install or enable in Settings › Plugins.

1. Its CAD engine is a separate download, installed **once for the
   computer** by your administrator. It is free and takes about 1 GB on
   the disk. Until then, Design draws 2D parts, and **Add 3D…** at the top
   right of the drawing says how to get it. (On the Windows simulation,
   tap **Install Kernel** there instead.)
2. Once it is installed and the controller restarted, **Design** opens in
   3D.
   - The part shows as a solid where the drawing was, and follows your
     changes.
   - The CAD toolbar shows along the bottom of the 3D view, and the
     tool's values on the right side (see below).
   - Move around the part as in the machine's 3D view (**Top**, **Front**,
     **Side**, **Perspective**; **Orbit**, **Pan**, **Zoom**). A view
     button also fits the part in view; double-tap **Perspective** to see
     the whole part with the origin. The arrows at the bottom left show
     which way X, Y and Z point.
   - **2D** brings the drawing and the values back.
   - In Design the right column starts narrow, so the 3D view gets the
     room. Drag the bar between them to change it (with the on-screen
     keyboard set to Off); Design keeps its own width.
3. **File › Export STEP…** (in the top bar) saves the part in **step_files**, where
   ncCam and CAD programs can open it.
4. In **ncCam**, STEP files are then opened with the CAD kernel: the
   exact part (round chamfers stay round), and parts with free-form
   surfaces open too. If the kernel can't read a file, ncCam reads it
   itself and says so.

### Sketch and Extrude

A new part starts empty in 3D: only the three origin planes show (XY
flat, XZ and YZ upright, each a square going out from the origin), seen
from the corner between them, and the first Extrude must **Join**: it
makes the part. Then the view turns to the usual front-left view. (Parts saved before this version start from their 2D plate.)

Shortcut: **double-tap** a plane in the axes gizmo (or a flat face of the part)
to start a sketch on it straight away.

1. In 3D, tap **New Sketch**. The plane or face under the mouse lights
   up. Tap a plane's button in the panel (**XY**, **XZ**, **YZ**), a
   plane in the **axes gizmo** (bottom-left corner: the three small
   orange squares, always there), or a flat face of the part. There are
   no planes at the origin in the view any more: they are in the gizmo.
   A plane under the mouse in the gizmo also shows in blue at the origin
   (centred on it), and a selected plane turns orange.
   The view turns to look straight at it. To sketch on a plane moved away
   from it (an offset plane), type the **Offset** in mm first (either
   way along the plane's normal), then pick the plane or face.
2. Pick a tool and click on the face. Line, Rectangle, Circle, Arc and
   X-Line each have icon buttons in the sketch panel for their ways of
   drawing (the name of the one picked shows under them):
   - **Line**: click the start, then each next point. Click the first
     point again to close the shape. **Midpoint line**: click the middle,
     then an end.
   - **Rectangle**: click two opposite corners (**2-point rectangle**),
     or the centre then a corner (**Centre rectangle**), or two points for
     one side at any angle then a third for the height (**3-point
     rectangle**: a turned rectangle).
   - **Circle**: click the centre, then a point on the circle (**Centre
     diameter circle**); or the two ends of a diameter (**2-point
     circle**); or three points on it (**3-point circle**).
   - **Spline**: a smooth curve through the points you click. Click the
     first point again to close it (a closed spline is a profile for
     Extrude), or click the last point twice to end it open. Picking
     another tool keeps a spline you started. Drag its points with
     **Select**; constraints can hold its points (not the curve).
   - **Project**: tap an edge of the part or a line of another sketch to
     copy that one, or tap **inside** a shape (a rectangle, a circle, the
     outline of a face) to copy it whole. It is copied into this sketch as
     seen straight onto its plane: lines, circles and arcs stay so (a
     rectangle comes as its four sides; a circle seen at a slant becomes a
     spline). It is fixed where it is; delete its Fix constraint to move
     it. What a tap would take lights up under the pointer.
   - **X-Line**: a long construction line (dashed, a guide, never part of
     a profile) that crosses the whole part: through two points;
     **Horizontal** or **Vertical** through one point; **Parallel** or
     **Perpendicular**: tap a straight line, then a point it passes
     through (it stays parallel or perpendicular to that line).
   - **Arc**, three ways (the buttons in the sketch panel):
     - **3-point arc** (the first): click the start, the end, then a
       point the arc passes through;
     - **Centre point arc**: click the centre, the start, then the end
       (counterclockwise);
     - **Tangent arc**: click the end of a line or an arc, then where
       the arc ends. It carries on smoothly from that shape (joined and
       tangent to it).

   Points snap to the corners, ends, middles and centres of what you
   drew, to the **origin** (the orange point: the part's origin, seen on
   the sketch's plane), and otherwise to the snap grid (1 mm by default).
   In **Settings › Design › Viewport** you can move the toolbar (Select,
   Line, Rectangle… Constraint) from under the 3D view to above it, and
   pick the dimensions' colour and text size. **Sketch Colour** is the
   colour of the sketch's lines: **Automatic** is a soft white (dark on
   the White theme), **White (bright)** stands out more and **Gray**
   less. **Sketch Line Thickness** goes from 1 to 5 px. **Properties Panel** sets
   the colour of the panel over the 3D view with the sketch's options and
   a feature's values (Sketch1, Extrude…) and a dimension's value box:
   **Theme colour** (the default) or **White**. The colour of the
   buttons over the 3D view (the view buttons, the Orbit / Pan / Zoom
   buttons) is in **Settings › Theme › 3D View Panels**, the same choice
   as the machine 3D view's.
   With **Constraint › Coincident**, tap a point then the origin to hold
   it there. A shape you start on the origin is held there by itself
   (a Coincident badge shows): a centre rectangle drawn from the origin
   keeps its centre on it, so the width and height you type grow it
   evenly on both sides. The grid under
   the part fills the view and its squares get bigger or smaller as you
   zoom. The position
   shows next to the cursor. After drawing,
   type exact values (width, diameter…) in the sketch panel. **Undo Last**
   removes the last shape; **Cancel** drops the sketch. **Esc** (on a
   keyboard) drops the shape you are drawing (a line's next point, a
   rectangle's second corner, a dimension) and keeps the tool; a second
   **Esc** goes back to **Select**. The shapes already drawn stay.
   After **New Sketch**, Esc stops picking a plane.
3. Tap **Finish Sketch**. The sketch stays in the 3D view (filled blue)
   and in the Browser as "SketchN (ready)" while it waits. Nothing is
   added yet: you can draw another sketch, or double-tap the ready sketch
   in the Browser to change it.
4. Tap **Extrude** on the toolbar. Its values show in the panel on the
   right edge of the 3D view:
   - **Name**: the feature's name in the Browser (Extrude1… when left
     empty).
   - **Direction**: **One Side**; **Two Sides** (a second distance,
     **Distance 2**, the other way); or **Symmetric** (the distance on
     each side of the sketch). With two sides, the preview shows side 1
     in blue and side 2 in amber, and a dot of the same colour stands
     before **Distance** and **Distance 2** (both dots for Symmetric).
   - **Extent Type**: **Distance** (in mm); **To Object**: tap a flat
     face of the part (or an origin plane) in the view, and the extrude
     goes up to its plane, even a slanted one (one side only); or **All**:
     as far as the part goes that way.
   - **Operation**: **New Body** (a body of its own, listed under Bodies
     in the Browser); **Join** adds material to the bodies it touches (a
     boss; touching none, it makes a new body); **Cut** removes it from
     every body (a pocket or a hole); **Intersect** keeps only what is
     inside the profile. With Cut, what will be removed shows as a
     see-through red block (both ways for Two Sides and Symmetric).
   - With Extent **Distance**, a blue **arrow** stands on the profile in
     the 3D view: drag it to set the distance (to 0.1 mm). The new
     extrude shows solid in **blue** on the white part. While you drag
     it longer, what it adds is see-through blue; dragged shorter (into
     the extrude), the blue ends at the arrow and what it takes away
     shows white until you let go. When you let go,
     the part is shown again at the new distance. (A Cut shows what it
     removes as a red block; Intersect shows the result only.)
   - With **Two Sides** or **Symmetric**, a second, amber arrow points
     the other way: drag it to set **Distance 2** (Symmetric: both arrows
     set the one distance, and the other arrow follows). Side one shows
     solid in blue and side two solid in tan; while you drag, what a
     side adds is see-through in its arrow's colour, and what goes
     shows white. A **Cut** on two
     sides shows each side's whole block, blue and amber. The arrows are
     always drawn on top, so you can see and drag them even when they
     are inside the part.
   - **Reverse Direction** goes the other way. New Body and Join grow out
     of the face; Cut and Intersect go into it.
   - **Body Name** (New Body only): its name in the Browser (Body2…
     when left empty).

   The 3D view shows the result as you change the values (the status
   line reads "Preview (not saved until OK)"). Tap **OK** to keep it, or
   **Cancel** to go back to the part as it was. A shape inside another
   one is cut out of it, so a circle inside a rectangle makes a hole in
   the block.
5. The feature shows under **Features** in the Browser (Extrude1…).
   **Undo** (top of the right column, or Ctrl+Z) undoes it. Features are
   saved with the design.

While you draw, every closed shape (what Extrude will use) is filled in
see-through blue; a hole inside a shape stays empty. Shapes that overlap
(two rectangles over each other) fill as one, and Extrude joins them.

### Nodes (experimental)

**Nodes** (the toolbar's **Workspace** button, then **Nodes**) shows the part as a
graph of nodes under the 3D view, in place of the toolbar (New Sketch,
Extrude…); tap **Quit Nodes** (top right of the graph, after **View ▾**) to get the
toolbar back. Each change shows at once in the
3D view above the graph. Drag the bar between them to give one more
room. On the graph, **−**, **+**, **Fit** and **Pan** are at the top left;
**Arrange**, **View ▾** (Select, Snap, Grid, Map, Details, Split, Instances,
Groups), **Quit Nodes** and **Full screen** at the top right.

- **Pan** (the arrows): while it is on, dragging on empty space moves the
  graph instead of drawing a selection box. Dragging a node still moves the
  node. It is the same as turning **View ▾ › Select** off.
- **Full screen** (the last button): the graph alone in the whole window,
  without the 3D view, the top bar, the sidebar or the Browser. Tap it again,
  or **Quit Nodes**, to get the usual layout back.
- **View ▾ › Map** (the whole graph in small, bottom right) and **View ▾ ›
  Details** (the selected node's name, type and pins, bottom left) are off
  when the graph opens: tick them when you want them.

Nodes make values
and shapes and pass them along wires, so a size can come from a number
you change in one place.

A simple part: **Plane XY → Sketch → Rectangle → Extrude → Part**.

- **Add a node**: right-click (or hold your finger) on the graph, then
  pick it under **Add Values**, **Add Math**, **Add Planes**, **Add
  Sketch**, **Add Selection**, **Add Features** or **Add Output**, or
  type its name in the search box.
- **Wire**: drag from a pin to another pin of the same colour (the same
  kind: number, plane, sketch, body). Drop a wire on empty space to get
  a list of the nodes that can take it; the one you pick is added,
  already wired. Each node in these lists has the icon its card shows,
  and each entry of the right-click menu has an icon too.
- **Change a value**: double-tap it on the node (a width, a distance…).
  A number wired into it wins over the value typed there.
- **Pick a choice**: a value with a list of choices (corners, edges,
  operation) opens its list when you double-tap it, or when you press
  on its pin and drag a little away. Tap the choice you want.
- **Shapes in one sketch**: wire the sketch through them, one after the
  other: Sketch → Rectangle → Circle → Extrude. A circle inside the
  rectangle makes a hole.
- **Extrude**: makes a new body. Wire another body into its **target**
  to join to it, cut from it or keep where they meet (its
  **operation**: join, cut or intersect).
- **Construction and copies at points** (Add Sketch › **Construction**).
  Wire a shape into a Construction node and that shape becomes a
  **guide**: drawn dotted in green in the 3D view, never extruded,
  rounded or cut. Green dots mark its points. Its choices:
  - **shapes**: `last` (the shape wired in just before, for example the
    Rectangle) or `all` the sketch's shapes;
  - **keep**: `convert` (the shape becomes the guide) or `copy` (the
    shape stays a shape and a guide copy of it is added);
  - **offset**: the guide that far from the shape; negative is inside
    (`-10`: 10 mm in from a plate's edge);
  - **at**: which points it gives out: `corners` (a rectangle's corners,
    the ends of lines and arcs), `centres` (of circles, arcs and
    rectangles) or `all`.

  A **Circle** with a **ring** other than 0 is a ring: a second circle
  round the same centre. Above 0 it is outside, that much bigger all
  round (diameter 30, ring 5: circles of 30 and 40), as big as you like;
  below 0 it is inside, that much smaller (diameter 30, ring -5: circles
  of 30 and 20), and can't reach the centre. Extruded, it is a tube or a
  washer.

  Wire its **points** (the green wire) into the **points** pin of a
  **Rectangle** or a **Circle**: it is drawn once at every point. Its
  own **x** and **y** then move every copy. For example, a hole in each
  corner of a plate: Sketch → Rectangle (the plate, 120 × 80) →
  Rectangle (100 × 60) → Construction → Circle (diameter 6, its points
  wired from the Construction) → Extrude. Or with one rectangle: the
  plate → Construction (keep `copy`, offset `-10`) → Circle. Change a
  size and the holes follow. A sketch holds at most 400 shapes, and a
  Construction gives at most 200 points.
- **Rectangle with rounded or bevelled corners**: a Rectangle has its
  own **fillet** (corner radius) and **chamfer** (bevel size); 0 leaves
  the corners square, and only one of the two can be set. They round or
  bevel all four corners. Wire a **Corner Selection** (corners
  `numbers`) into its **selection** pin to do only some of them: 1 to 4,
  counter-clockwise from the bottom left (`1, 3` for two opposite
  corners). With points wired in, 5 to 8 are the second copy's, and so
  on.
- The part follows the graph at every change: no Rebuild button. When
  a node has a problem (a pin not wired yet, say), the line under the
  graph says so in red, and the part shows the nodes that work: that
  node and the nodes after it are left out until it is fixed.
- **Merge Sketches** (Add Sketch) brings branches of a sketch back
  together: wire the sketches into its one **sketch** pin (a pin
  drawn as a tall slot, not a round dot, takes many wires), and its
  **result** has the shapes of all of them, for one Extrude. To take one
  sketch out, tap its wire and choose Remove Connection. For example, a rectangle wired both into a Sketch Fillet
  (rounded corners) and into a Construction and Circle (holes): merge
  the two and extrude a rounded plate with its holes. A shape that comes
  down two branches is kept once, and the sketches must be on the same
  plane.
- **Combine Bodies** (Add Features) does the same with bodies: wire the
  bodies into its **body** pin and its **result** is one body,
  joined where they touch, for the Fillets, Chamfers or Extrudes after
  it. Its eye off keeps the bodies apart.
- **Part** makes the part's body: the body wired in, named after the
  Part node, is the one body the Browser shows under Bodies. Its **body**
  pin takes several wires too: a plate and a boss made as two bodies,
  both wired into the Part, become one part.
- **Sketch Fillet** and **Sketch Chamfer** (Add Sketch) round or bevel
  corners of the sketch wired through them, before it is extruded. Their
  **corners**: `all` (every corner), `last` (the shape wired in just
  before, for example the Rectangle) or `numbers` (type them in
  **numbers**: `1, 3` or `2-4`).
- **Fillet** and **Chamfer** (Add Features) round or bevel edges of the
  body wired into them, by **radius** or **distance**. Their **edges**:
  - `side`: along the Extrude wired in: a plate's or a pocket's corners;
  - `start`: on the Extrude's sketch plane: a boss's foot, a pocket's rim;
  - `end`: its far face: a boss's top edges, a pocket's floor;
  - `feature`: every edge the Extrude made;
  - `all`: every edge of the body;
  - `numbers`: the edges you type in **numbers** (`1, 3` or `2-4`).

  To keep a Fillet or Chamfer to some of those edges, wire a sketch into
  its **shapes** pin: only the edges over that sketch's shapes are
  taken. For example, a plate and its holes made by one Extrude: a
  Chamfer (end) with the outline wired into **shapes** bevels the
  outline only, and a second Chamfer (end) with the holes wired in
  bevels the holes' rims, each with its own size.

  **Corner Selection** and **Edge Selection** (Add Selection) hold the
  same choice and numbers. Wire one into the **selection** pin of one or
  more Fillet / Chamfer nodes: they all take those corners or edges, and
  the node's own choice is not used.

  Wire Fillet and Chamfer one after the other for more: Extrude →
  Chamfer (end) → Fillet (side). The edges are found again at every
  change, so a fillet stays on the corners when you change a size. If
  the kernel can't round them, try a smaller size or fewer edges.
- **Offset Plane** moves a plane; **Number**, **Add**, **Subtract**,
  **Multiply** and **Divide** work out sizes (for example a distance
  that is always twice a width).

Every change rebuilds the part in the 3D view. A node with a red outline
still needs a wire; the line under the graph says what is missing, and
until then the part stays as it last was. **Undo** and **Redo** work on
the graph too.

**Names and eyes.** Double-tap a node's title to rename it ("Base
plate"): the card and its feature, body or sketch in the Browser take
the name (empty gives it back its first name). Changing a value never
moves or zooms the graph. An **Extrude** has an **eye**
at the right of its title: tap it to leave its body out of the part
(as the Browser's eye) or bring it back. A **Sketch**, **Rectangle** or
**Circle** has one too: open, its sketch stays drawn in the 3D view.

**See a sketch while you make it.** Tap a **Sketch**, **Rectangle**,
**Circle** or **Extrude** node: its sketch shows in the 3D view above
the graph, in blue with its closed shapes filled, even before it is
extruded. Change a size and the drawing follows.

**Numbers.** The **123** button on the 3D view's left (under Fit and
Reset) shows a number on each edge of the part (counted in each body)
and on each corner of the sketch of the node you tap. Tap a **Fillet**
or **Chamfer** node and the numbers are those of the body going into
it: type the ones you want in its **numbers** (with **edges** set to
`numbers`). For a **Sketch Fillet** or **Sketch Chamfer**, the corners
shown are those of the sketch wired into it. Tap **123** again to hide
them. Numbers stay the same when you change a size, but can change when
the part gets more or fewer edges.

**Carry on with the 3D tools.** When the nodes have made the part, the
3D tools work on it too: **New Sketch**, tap a face of the part, draw,
**Finish Sketch**, then **Extrude** (or Fillet, Chamfer, Offset
Plane…). What you add this way comes after the nodes' features. When
you change the nodes later, the part is made again from them and your
added features stay on it. If a node change takes away the face an
added feature used, the 3D view shows why that feature can't be made;
change it, or change the nodes back.

The features, bodies and sketches the nodes make keep their own icon in
the Browser and have a **node icon** just left of their eye. Tap that
icon (or double-tap the row) to open the Nodes view on the node that
made it (for a sketch: its Sketch node), selected. They are changed
only with nodes (their eye says so). The node cards use the same icons
as the Browser (Extrude, Sketch, Rectangle, Circle, Plane, Part).

**User Data: control the part from sliders.** The right column has two
tabs, **Browser** and **User Data**. A User Data number is a card of its
own on the graph, for example **Width = 120**, with wires to every node
that uses it. Those nodes show its name instead of a number: **width =
Width**, in the colour of the User Data. To make one from an input of a
node (a width, a distance, an Extrude's operation…):

1. In the Nodes view, right-click the input (or hold your finger on
   it), or drag a wire from it onto empty space.
2. Pick **Add to User Data**, then the control: **Slider**, **Number
   field**, **− / + buttons** or **Checkbox** for a number; **Choice
   list** or **Checkbox** for an option.
3. Give it a name (for example "Plate width"). Its card appears, wired
   to the input.

You can also right-click empty space, pick **Add User Data**, and wire
the new card yourself. An option (such as an Extrude's operation) has no
card, because options take no wires: its input just shows the name.

**One value for several inputs.** Drag a wire from the card's **out** to
each input that should take the value (or right-click the input and pick
**Use User Data**). For example, an Offset Plane that starts where the
Extrude ends takes the same distance as the Extrude. For a gap or an
extra length, put an **Add** node between the card and one of the inputs.

**Change it on the graph.** The card has an icon with three sliders.
Double-tap **Width = 120** on it, type the new value and press Enter.

**From the graph to the slider.** Double-tap **width = Width** on a node,
or tap **⋮** on the card, then **Show in User Data**: the User Data tab
opens on its control.

In the **User Data** tab each control is a card with its name:

- move the **slider** (drag its circle, or tap where you want it; the
  part is rebuilt when you let go), or double-tap its value to type one; type in the **number field** and
  press Enter, tap **−** / **+** for one step, tick
  the **checkbox** (it switches between two values), or pick in the
  **choice list**;
- tap **⋮** at the end of its row, or on its card in the graph, for its
  menu: **Set value**, **Rename**, **Settings** and **Remove from User
  Data** (the card becomes a plain Number node: the part keeps its size).

**Groups and colours.** In **Settings**, type a **Group** name (or pick
one with **Groups**) and tap a **Colour**. The User Data tab shows the
values of a group together under its name. A group has one colour:
changing it on one value changes the whole group. The slider, the card,
its wires and the inputs it goes to all take that colour. Settings also
has the slider's or buttons' min, max and step, or the checkbox's off
and on values.

Every change is one **Undo** step and shows on the node too. A value
that one of its nodes can't take (a width below 0) is refused, and the
message says which node. A part made with the 3D
tools alone can't be changed with nodes: start a new design (New, on
the 2D page) to make one with nodes.

### Undo and Redo

**Undo** and **Redo** are at the top of the right column, beside the
title, in 3D. The keyboard does the same: **Ctrl+Z** undoes, **Ctrl+Y**
(or **Ctrl+Shift+Z**) redoes. While you are typing in a box, these keys
undo the typing instead.

- While you draw a sketch, they undo and redo the sketch's own changes,
  one at a time: a shape drawn, a point dragged, a dimension or a
  constraint added, a trim. Each new sketch starts with an empty
  history.
- Otherwise they undo and redo the part's features: an extrude, a fillet
  or chamfer, a plane, a change, a delete (the same history as Undo and
  Redo on the 2D page).

A button is greyed out when there is nothing to undo or redo.

### The sketch panel (in the 3D view)

While you sketch, a panel on the right edge of the 3D view holds the
sketch's options (tap **^** to fold it to its title). When the 3D view
is too short for it, the panel scrolls. **Finish Sketch**
and **Cancel** are there (no longer at the top of the right column):

- **FEATURE OPTIONS**: the tool, and for Rectangle its mode (2 Corners,
  Centre, 3 Points).
- **Normal** / **Construction** (the two buttons under the tool):
  **Construction** draws guide lines, drawn as grey dashes,
  that you can snap to but that never make a shape to extrude. **X** on a
  keyboard switches Construction mode on and off.
- **Dimensions**, **Constraints** and **Points**: show or hide the
  dimensions, the constraint badges and the points (ends, corners,
  centres) of what you drew.
- **Under the sketch's shape count, a bar shows how defined the sketch
  is**: each dimension and constraint fills it a little (in white). Full and blue,
  with **Fully defined**, when nothing in the sketch can move any more
  (every size set and the sketch tied to the origin); otherwise it says
  how many **degrees of freedom** are left (ways the shapes can still
  move or stretch).
- **Size new shapes** (on at first): as soon as you finish a shape, a
  field by it (only the number, no frame, next to the dimension it sets) asks for its size: a rectangle's **width**, then its
  **height**; a circle's diameter; an arc's radius; a line's length.
  Type the value and press **Enter**, or **right-click** with the mouse
  (a click without moving: a right-drag still moves the view), to go to
  the next size (the last one sets them all). The numbers you type go
  into the box even if you clicked the 3D view after it opened. The same
  works for a dimension's value box. **Esc** keeps the size as drawn, and so does
  going on drawing. A rectangle drawn from its centre keeps that centre.
  The sizes typed stay as dimensions on the sketch. Turn it off to draw
  freely and dimension later with the Dimension tool.
- **Snap**: off, points go exactly where you tap; on, they snap (the snap
  grid next to it).
- The last shape's values, **Undo Last**, **Finish Sketch**, **Cancel**,
  and **Look At** (look straight at the sketch again after turning the
  view).

### Offset, Fillet, Mirror and patterns

These tools are in the Modify and Pattern groups of the Sketch toolbar.
Shapes you selected with **Select** before picking one of them are
already picked. Tap a shape to add it, tap it again to drop it. An orange
preview shows the result; **OK** adds it (the shapes you picked stay),
**Clear** starts again, **Esc** drops the picks.

- **Offset**: pick a shape: a chain of lines and arcs joined end to end,
  a rectangle or a circle. Type the **Distance**. It goes outward round a
  closed shape, to the left along an open chain; tick **Flip** for the
  other side. Line corners meet again.
- **Fillet** and **Chamfer** work like the 3D ones, with corners (where
  two lines meet, or a rectangle's corners: the rectangle becomes four
  lines):
  - move the pointer over the sketch: what a tap would pick lights up.
    Near a corner, that corner; on a line or a rectangle's side, all the
    corners of that shape. Tap to pick them; tap a picked corner (or a
    shape whose corners are all picked) again to drop it;
  - to pick many at once, drag a box from an empty spot. Left to right
    (a window): the corners inside the box. Right to left (crossing):
    those too, and all the corners of every shape the box touches. The
    corners it would pick light up while you drag;
  - the panel shows how many corners are picked ("▸ 4 CORNERS").
    **Clear** beside it drops them all. Tap the line to open the list
    (it is closed at first): each corner with a small **✕** to drop it.
    A long list scrolls; tap the line again to close it;
  - type the **Radius** (Fillet) or **Distance** (Chamfer): the result
    shows in orange. Tap **OK** beside it (or press Enter) to round or
    cut them all at once. If one corner can't be done (the size is too
    big for its lines), nothing changes and the message says which.

  A fillet's corner becomes an arc tangent to both lines; a chamfer's a
  straight line that distance along each line. The lines' lengths go.
- **Mirror**: pick the shapes, tap **Mirror line**, then tap a straight
  line (or a rectangle's side). Mirrored copies are added.
- **Circular Pattern**: pick the shapes, tap **Centre point**, then tap
  the centre. Set the **Count** (the first one included) and the
  **Angle** (360°: all the way round, evenly).
- **Rectangular Pattern**: pick the shapes, set **Count X** and
  **Spacing X**, **Count Y** and **Spacing Y** (a negative spacing goes
  the other way).

### Trimming: Trim

**Trim** (Modify group of the Sketch toolbar; the pointer becomes
scissors) cuts away the piece of a shape between two crossings, as in
other CAD programs:

- Move over a shape: the piece between the shapes that cross it on
  either side lights up **red** (with no crossing, the whole shape).
- **Click** to remove that piece.
- **Click and drag**: a green line follows the pointer, and every piece
  it crosses lights up red. Let go to remove them all.
- A trimmed rectangle becomes four lines; a trimmed circle becomes an
  arc. The cut ends stay on the shapes that cut them, and the parts that
  still meet stay joined. The trimmed shape's own dimensions and
  constraints go.
- Ends that touch nothing show an **orange ring**: the outline is open
  there and won't fill or extrude until it is closed.
- **Esc** drops a drag; a second Esc goes back to Select.

### Changing a sketch: Select

**Select** (first on the Sketch toolbar):

- Tap a point (a line's end, a rectangle's corner, a circle's or arc's
  centre, an arc's end) and **drag** it: the shape follows (a rectangle's
  two sides at that corner). It snaps as you drag, and dimensions keep
  holding (a move they can't follow is refused).
- Tap a shape's outline to select it (drawn thick, in bright blue): type
  its values in the panel, tap **Delete**, or tap **Construction** to turn
  it into a construction line (**Normal** turns it back). **X** on a
  keyboard does the same for the selected shapes. A selected point shows
  as a big blue dot.
- Tap a dimension to select it (blue too): drag it to move it, tap
  **Change Value** or double-tap it to type a new value, or tap
  **Delete**.
- **Select several shapes with a box**: press on empty space and drag.
  - Drag **left to right**: a solid green box. It selects the shapes
    **wholly inside** it.
  - Drag **right to left**: a dashed green box. It selects **every shape
    it touches**, even partly.

  What the box would take lights up while you drag; let go to select
  them. Then **Delete** (or Backspace) removes them all, and **Normal** /
  **Construction** in the panel changes their line type. A single tap
  still selects one thing; a tap on empty space clears the selection.
- **Esc** clears the selection.

### Selecting in the 3D view

With no tool on, the point, edge, face or origin plane under the pointer
lights up, and a tap selects it. The panel then shows what it is (a
point's position, an edge's length, a face's direction and area). On a
flat face or a plane, **New Sketch Here** (or **New Sketch** on the
toolbar) sketches on it at once. **Esc** clears the selection; during
New Sketch, Esc goes back to selecting.

### Construction planes (Offset Plane)

**Offset Plane** (Model toolbar, **Construct**) makes a plane to sketch
on, away from the others:

1. Tap **Offset Plane**.
2. Tap a plane in the axes gizmo (**XY**, **XZ**, **YZ**), a flat face of the
   part, or another construction plane. It shows in the panel's
   **Plane** box (**×** to pick another).
3. Type the **Distance** (either way), or drag the blue **arrow** on
   the plane in the 3D view. The new plane shows in orange.
4. Tap **OK**. It is listed in the Browser under **Construction**
   (Plane1…).

Sketch on it with **New Sketch** (tap it), or double-tap it in the view.
Extrude's **To Object** can stop at it. Double-tap it in the Browser to
change its distance or reference, or delete it; its eye shows or hides it.

### Browser

The right column is mostly the **Browser** (it takes the column's
height). To give the 3D view and the node graph the whole width, tap the
**Browser toggle** at the right end of the top bar (a box with a panel on
its right): the right column hides; tap it again to bring it back. The
choice stays until you change it. The Browser shows the part as a tree: **Origin** (XY, XZ, YZ), **Bodies** (Body1, and each new
body by its name), **Sketches** (Sketch1,
Sketch2… in the order you made them; the one you are drawing or editing
in green, "(editing)") and **Features** (Extrude1, Fillet1, Chamfer1…,
numbered per kind, or the name you gave an extrude).

- Tap the **eye** next to Origin, a body or a sketch to hide or show it.
  Each body has its own eye (only that body hides); the **Bodies** eye
  hides or shows them all.
  Sketches are hidden at first; shown, a sketch is drawn as thin lines
  over the part. The eye on Sketches shows or hides them all.
- Tap the **eye** next to a feature to **suppress** it: the part is
  built without it (a cut fills in, a fillet goes square), and its name
  turns grey. Tap again to bring it back. This is saved with the design,
  and Undo undoes it.
- Tap XY, XZ or YZ to select that plane (then New Sketch Here). In the
  3D view, planes are picked in the axes gizmo.
- Double-tap a sketch to edit it, or a feature to change its values or
  delete it (see below).

### History

The **History** bar under the 3D view shows the steps that made the part,
in order: each sketch, extrude, fillet, chamfer and plane. The line with a
ring is the **marker**: the part is shown as it was at that step, and the
steps after it are dimmed.

![The History bar, at step 4 of 9](images/cad-history.png)

- **Drag the marker** to go back or forward, or use the buttons: to the
  start, one step back, **Play** (the part is built again step by step),
  one step forward, to the end.
- **Tap** a step to see what it is.
- **Double-tap** a step to change it, as in the Browser.
- **Press and hold** a step (or right click) for its menu: Move Marker
  Here, Edit, Suppress, Delete.
- With many steps, drag the row sideways to see the others.

Going back changes nothing in your part. While the marker is back, a
**new feature goes in at the marker**, before the later steps. For
example, go back before a fillet, add an extrude, then tap the last button
(to the end): the fillet is applied after it. If a later step no longer
fits the changed part, the message at the bottom of the 3D view says so.

**Export STEP always writes the whole part**, wherever the marker is. The
marker isn't saved: a project opens with the whole part. The bar waits
while a sketch or a feature's values are open, and it is hidden in the
Nodes view. A step made with nodes is changed in the Nodes view.

### Constraints

Constraints tie shapes together without a number: this line stays
horizontal, these two lines stay parallel, this circle touches that line.
Tap **Constraint** (Sketch toolbar, next to Dimension). The sketch panel
shows the constraints as buttons; tap one, then tap what it binds:

| Constraint | Tap |
|---|---|
| **Coincident** | a point, then another point (they meet), or a line / circle (the point goes on it) |
| **Horizontal** / **Vertical** | a line, or two points (level / one above the other) |
| **Parallel** / **Perpendicular** | two lines (a rectangle's side counts as a line) |
| **Tangent** | a circle or arc, and a line or another circle / arc |
| **Equal** | two lines (same length) or two circles / arcs (same radius) |
| **Midpoint** | a point, then the line it goes in the middle of |
| **Concentric** | two circles or arcs (same centre) |
| **Collinear** | two lines (on one straight line) |
| **Symmetric** | two points, then the line they mirror about |
| **Fix** | a point or a shape: it can't move any more |

What you tap lights up in blue; the panel says what to tap next. Once
there is enough, the sketch moves so the constraint is true. **What you
tap first stays where it is**; the second one moves. If it can't be true
with the dimensions and constraints already there, a message says so and
nothing changes. **Esc** or **Clear** drops what you tapped.

Each constraint shows as a small green badge next to its shapes (one by
each). When you zoom out so far that a shape is tiny on screen, its
badges hide; zoom in to see them again. With Select or Constraint, tap a badge to select it: it and its
shapes turn blue. Press **Backspace** or tap **Delete** in the panel to
remove it; the shapes stay where they are.

A line you draw level or straight up gets **Horizontal** or **Vertical**
by itself. To turn it, delete that badge first.

When you drag a point with Select, the shapes follow as far as the
constraints let them (a level line dragged up moves up whole and stays
level; a fixed point doesn't move).

### Dimensions

Tap **Dimension** (Sketch toolbar, at the right), then:

- **press a shape** for its size: a line's length, a rectangle side (its
  width or height), a circle (its diameter Ø), an arc (its radius R);
- or tap a first **point** (an end, a corner, a centre), then **press a
  second one** for the distance between them.

Keep your finger down and **drag the dimension out** to where you want
it, then **let go**: it stays there. (Let go without dragging, and it
goes a little outside the shape, on the side you pressed: the top side
of a rectangle gets its width above it.) A rectangle's width or height
is measured on the side you drag it to.

Then a small box opens right by the dimension, on the side away from
the drawing, with the value ready to type over. Type the value and
press **Enter**: the drawing changes to that size. **Esc** cancels.
Without a keyboard, use the **Enter** and **Esc** keys of the on-screen
keyboard. To delete a dimension, tap it, then **Delete** in the panel
(or Backspace). For a
distance, pick **Aligned** (straight between them), **Horiz.** or
**Vert.** in the box.

The dimension stays on the sketch, and it keeps holding when you set
another one: joined lines stay joined, and the constraints hold (see
below). If they can't all be true, a message says so and nothing
changes. Each dimension has arrows at both ends of its line
(outside the extension lines when the space between them is short), and
its value in the middle of the line (beside it when the line is too
short for it).

With Dimension or Select:

- **One press and drag** on a dimension (its number or its line)
  selects it and moves it. A diameter or radius turns around the
  circle. The shape doesn't move, and the dimension stays where you put
  it (also after Edit Sketch).
- **Double-tap** a dimension to change its value (this works with any
  tool, on its number).
- **Backspace** (or Delete) removes the selected dimension; the shape
  stays as it is. In the sketch panel: **Change Value** and **Delete**.

What is under the pointer lights up in blue-violet (a shape, a point or
a dimension) before you press; what is selected is bright blue.

### Changing a feature

Double-tap a feature under **Features** in the Browser. Its values open
in the panel on the right edge of the 3D view, and the 3D view previews
each change until you tap **OK** (or **Cancel**):

- an **Extrude**: change its name, direction, extent, distances,
  operation or Reverse Direction, and tap **OK**. **Edit Sketch** opens its sketch again, with its
  dimensions: change it, then **Finish Sketch**; the part updates.
- a **Fillet** or **Chamfer**: change the radius or distance, and tap
  **OK**. Its edges stay the same.
- **Delete** (red) removes the feature. **Undo** (or Ctrl+Z) brings it
  back.

### Fillet and Chamfer

**Fillet** rounds edges of the part; **Chamfer** bevels them (cuts them at
45°).

1. In 3D, tap **Fillet** (or **Chamfer**).
2. Move the pointer over the part: what a tap would pick lights up.
   - On an **edge**: that edge and every edge that runs on smoothly from
     it (for example all around a rounded rectangle). A sharp edge comes
     alone.
   - On a **face** (away from its edges): all the edges of that face.

   Tap to pick them; they turn blue. Tap them again to drop them. An
   edge hidden behind the part can't be tapped: turn the view first.
3. The panel shows how many edges are picked ("▸ 3 EDGES"); **Clear**
   drops them all. Tap that line to open the list (closed at first):
   each edge with its length and a small **✕** to drop it. A long list
   scrolls; tap the line again to close it.
4. Set the **Radius** (Fillet) or the **Distance** (Chamfer) in mm. The
   3D view previews the rounded or bevelled edges as soon as an edge is
   picked, and follows the size. Tap **OK** beside the size (or press
   Enter) to keep it, or **Cancel**.

Picking a whole chain or a face needs the part built by plugin 0.38.0
or later: with an older part a tap takes one edge only. Change the part
once (or reopen the design).

The feature shows in the Browser under **Features** (Fillet1, with
"Fillet · R3 mm · 2 edges" as its tip). Double-tap it to change its size
or delete it.

- If the size is too large for the faces next to the edge, the preview
  shows the part as it was and says why: try a smaller size. If it
  happens after OK, the 3D view
  says so: delete the feature and try a smaller size.
- Fillets and chamfers follow the edges where they were picked. If you
  later change something under them (an extrude's distance, the plate in
  2D), the edge may move: the 3D view then says that an edge "is gone".
  Delete the fillet and pick its edges again.

Hole, Revolve, Shell and Press Pull are not ready yet.

**If the 3D part fails:** the CAD module runs apart from the controller
and at a lower priority, so a running program isn't slowed down by it.
If a part is too large for it, the CAD module stops itself and a message
says so (in the 3D view, and in **Problems** on the Machine page). Use
fewer copies or features, or export the part in pieces. The next change
starts the CAD module again.

**Making the program:** a part with 3D features goes to ncCam through
**File › Export STEP…**, then **Open STEP File…** in ncCam. **Send to ncCam**
refuses such a part, because it would only cut the 2D features.

Updating the plugin keeps the CAD module; uninstalling it removes it.
