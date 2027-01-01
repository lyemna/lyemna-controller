# Design a part

Draw a router part right on the controller: a plate with pockets, holes,
slots and its outline. Then send it to ncCam to make the program. No CAD
program or STEP file needed.

![The Design page with the drawing on the left](images/design-page.png)

Tap **Design** in the sidebar. Before a project is open, the **Start
page** shows (see [Projects](#projects-start-page-tabs-and-saving)): tap
**New part**, a recent project or a sample. Then the drawing shows on
the left and the values on the right. (ncCam's **Design a Part…** button
opens Design too.)

## The plate

**Width X**, **Depth Y** and **Thickness Z**, in mm. All depths are
measured down from the plate's top. The plate's front-left corner is at
X 0, Y 0.

## Adding features

1. Pick a shape: **Rectangle** (with rounded corners and an angle),
   **Circle**, **Slot**, **Polygon** or **Polyline** (lines and arcs).
2. Tap what it does:

| Button | What it does |
|---|---|
| + Pocket | Removes material down to its depth: a flat floor. |
| + Through cut | Cuts all the way through: an opening. |
| + Hole | A circle, to a depth or through. ncCam drills it, or spirals down with an end mill. |
| + Island | Brings material back up inside a pocket. Depth 0 = flush with the top. |
| + Outline | The part's outer shape, instead of the plate's rectangle. |

The new feature appears in the middle of the plate, selected.

## Editing a feature

Tap it in the **Features** list, or on the drawing. Then:

- **Type its values**: centre, size, corner radius, angle, depth. If a
  value doesn't make sense (a negative width, a pocket as deep as the
  plate), a red line says why and the value goes back.
- **Place centre on the drawing** (Slot: **Place end 1** / **end 2**): the
  next tap on the drawing sets it. The point snaps to the grid (1 mm by
  default, see **Snap** on the drawing) and to the plate's corners, edge
  middles and centre, and to other features' centres and corners. An
  orange cross shows where it lands before you lift your finger.
- **Polyline**: **Add points on the drawing**, tap each point, then
  **Done**. Each point has an **Arc** value: 0 goes straight to the next
  point, 1 makes a half circle to the left, -1 to the right.
- **Esc** (on a keyboard) cancels the drawing in progress: placing stops,
  and the points a polyline got since **Add points on the drawing** are
  taken back.
- **Pattern**: **Linear** (copies, spacing, direction) or **Circular**
  (copies, total angle, centre). 360° spreads the copies all round.
- **Mirror left-right** / **Mirror front-back**: an extra copy on the other
  side of the plate's centre.

Features are cut **in the list's order**. A pocket after an island cuts
into it; an island after a pocket brings material back. **Up** and
**Down** change the order. **Duplicate**, **Hide / Show** and **Delete**
act on the selected feature.

**Undo** and **Redo** (top bar) undo every change. In 3D, while you
sketch, they undo the sketch's own steps, as Ctrl+Z / Ctrl+Y do.

## The drawing

- Drag to move the view. Use the wheel, or **+** and **−**, to zoom.
  **Fit** shows the whole plate.
- Colours: pocket green, through cut orange, hole blue, island light grey,
  outline purple. A hidden feature is dashed. The selected feature is
  outlined in blue, with its size.

## Projects: Start page, tabs and saving

In **Design** and **ncCam**, the top bar shows the project tools instead
of the machine's name:

**☰ · Lyemna · version · File · Save · Undo · Redo · Start · project tabs · +**

- **File** opens the menu: **New Part** (Ctrl+N), **Open…** (Ctrl+O),
  **Import…**, **Save** (Ctrl+S), **Save As…** (Ctrl+Shift+S), **Close
  Project** (Ctrl+W) and **Start Page**.
- **Each open project has a tab.** Tap a tab to show that project; each
  keeps its own edits and its own Undo. A **\*** after the name means it
  has changes that aren't saved. **✕** closes it (it asks first when
  there are unsaved changes). **+** makes a new part. Up to 20 projects
  can be open.
- **Start** shows the Start page. **Problems** and the machine's
  badges stay on the right, as on the other pages.

**The Start page** shows when Design opens with no project, and when you
tap **Start**:

- **New**: **New part**, **Open…** and **Import…**. **New assembly** and
  **New drawing** are marked *Soon*: they come in a later version.
- **Recent**: the projects you opened or saved last, with a picture of
  each. Tap one to open it.
- **Samples**: two parts to learn from. **Mounting Bracket** is drawn
  the classic way (a sketch with dimensions, extrudes, rounded corners,
  a chamfer round the top and on each hole);
  **Mounting Bracket (Nodes)** is the same part made with nodes, so you
  can compare the two ways. Its sizes are sliders in the **User Data**
  tab (Width, Depth, Thickness, Corner radius, Hole diameter, Edge
  chamfer, Hole chamfer, Boss diameter and height, Bore diameter): move one and the part follows,
  without opening the graph. A sample opens as a new copy:
  saving it asks for a name, and the sample stays as it was.
- **‹ Back to …** (top left) shows the project you were on.

**Saving.** **Save** writes the project to the **design_files** folder as
a `.lyp` file. The first time, it asks for a name. A project keeps
everything in it: the plate and its features, the 3D features with their
sketches, dimensions and constraints, the node graph and its User Data,
whether the 2D or the 3D view was shown, and a picture of the part (taken
from the view when you save) for the Start page.

**Open…** opens a project (`.lyp`) or an older design (`.lyd`), from
design_files or a USB stick. **Import…** takes a `.lyd` design into a new
project (the `.lyd` stays as it was), or a STEP part (`.step`, `.stp`)
into ncCam.

When you close the controller with unsaved projects, it asks first.

`mounting-plate.lyd` comes with the controller as an example.

## Making the program

Tap **Send to ncCam**. The controller switches to **ncCam**, which takes
the design as the part and opens **Stock & Zero**. Then carry on as with a
STEP file: material, stock, tabs, zero, operations, preview, load. Holes
keep their exact size.

To change something, go back to **Design** (your design is still there),
edit it, and send it again.

**How smooth it looks in ncCam's 3D view:** Settings → 3D View → Global →
**Designed Part Smoothness**: Draft, Normal (default) or Fine. Fine shows
small holes and arcs rounder, but takes a little longer to prepare and to
draw on the Raspberry Pi. It only changes the picture, never the toolpaths.

## 3D and STEP files (CAD Kernel)

Once the CAD engine is installed (see [Plugins](plugins.md); **Add 3D…** on
the drawing says how), **Design opens the 3D modeller** directly
(the view on the left with its CAD toolbar along the bottom, the
Browser and the tool's values on the right); there is no 2D | 3D switch. **File › Export STEP…** saves the part in **step_files**.
The toolbar starts with **Workspace**: its button shows how the part is
made and opens the choice: **Design** (the 3D tools, the default),
**Nodes** (the node graph takes the toolbar's place under the 3D view;
**Quit Nodes**, top right of the graph next to **View ▾**, brings the toolbar back) and
**Drawing** (*Soon*). Under **New Sketch**, **Sketch ▾** opens
**Sketch** (the same as tapping New Sketch) and **3D Sketch** (*Soon*).
In 3D you can also sketch on a face and **Extrude** it (see Plugins →
CAD Kernel). A part with 3D features goes to ncCam as a STEP file:
**Send to ncCam** then says so instead of sending only the 2D part.

### Chat with Claude (the Claude tab)

In the Design section, beside **Browser** and **User Data**, the
**Claude** tab is a chat with Claude, Anthropic's AI. Describe the part
in your own words and Claude builds it as a node graph. For example:
"a plate 120 × 80, 10 thick, a 6 mm hole in each corner 10 from the
edges". Then ask for changes the same way: "make it 15 thick", "round
the vertical edges R3".

- Type in the field at the bottom and press **Send** (or Enter). When
  the chat is empty, tap one of the examples to start from it.
- Each answer changes the part at once, and the 3D view shows it. The
  chat says "Part updated…". **Undo** takes a change back.
- If Claude's first graph doesn't work, it fixes it on its own; the chat
  shows "Fixing the graph…" meanwhile. An answer takes 10 to 60 seconds.
- Claude remembers the conversation while the controller runs.
  **New chat** starts over and leaves the part as it is.
- Claude only changes the drawing. It never moves the machine or
  writes G-code.

**With Claude Code on this computer (no API key):** if Claude Code is
installed and you are logged in to it with your Claude plan, the tab uses
it. The tab's top line then reads "Claude Code, with your Claude plan…".
There is nothing more to pay or set up, and each message counts against
your plan's usage like any Claude Code use. To set it up once, install
Claude Code (or the Claude Code extension in VS Code), run `claude` in a
terminal and log in. This is for your own use on your own computer.

**Without Claude Code, with an API key:** the first time,
1. **Send** offers to install the Claude software (about 50 MB). This
   needs the internet.
2. It then asks for your **API key**: make one at console.anthropic.com
   › API keys and paste it. The key stays on this controller, readable
   by the controller's user only, and the requests are billed to it.
   **Key…** changes it; save it empty to forget it.

What is sent to Anthropic: what you typed and the node graph, nothing
else about the machine. The controller needs the internet while you
chat. Claude can't change a part made with the 3D tools. Start a new
design for a part made with nodes.

### Design with Claude Code (no API key)

If you use **Claude Code** on the same computer as the controller, it can
design the part in the running controller for you, the same way Ask
Claude does. It goes through your Claude Code plan, so there is no API
key to buy.

1. Start the controller and open **Design**.
2. Start Claude Code in the controller's folder. The first time, it asks
   whether to use the **lyemna** server (from the folder's `.mcp.json`):
   say yes.
3. Ask it, for example: "design a plate 120 × 80, 10 thick with a 6 mm
   hole in each corner".

Claude Code reads the node types, sends the graph to the controller and
looks at the 3D view to check the result. Every change is one **Undo**
step, as if you had made it. It can only reach the part's drawing:
never the machine, files or G-code. The link is private to your user
account on this computer; nothing on the network can reach it.

## What it can't do

The designer makes parts cut from the top: flat floors and straight walls.
It doesn't make sloped or rounded faces (fillets, chamfers), or 3D shapes.
For those, draw the part in a CAD program and open its STEP file in ncCam.
