# HAL connections (experimental)

HAL is the wiring inside LinuxCNC: it joins the machine's parts (the
drives, the inputs and outputs, the pendant, the screen) with signals,
like wires between terminals. It is written in `.hal` text files. The
**HAL** page shows those files as **nodes** joined by **wires**, so you
can see how your machine is wired and change it without writing the text
yourself.

The HAL button only shows when **Settings › Interface › HAL editor
(advanced)** is **On** and the machine allows it (see
[Interface](interface.md#hal-editor-advanced)).

This page is **experimental**. Use it to read your wiring and to try
changes. Before you run the machine with a changed file, have someone
who knows your machine check it.

> **Nothing here changes the running machine.** A saved file is used the
> next time LinuxCNC starts. The E-Stop on the machine stays your safety
> device.

## The screen

- **Left:** the node view. Each card is a part of HAL: a gate (`and2.0`),
  an axis motor (`joint.0`), an EtherCAT terminal (`lcec.0.3`), the
  pendant, the screen (`lyemna-ui`). Its **inputs** are on the left
  side, its **outputs** on the right.
- **Wires** go from an output to the inputs it feeds. A wire's colour
  shows its type: **green** on/off (bit), **blue** a number (float),
  **yellow** a whole number (s32), **orange** a positive whole number
  (u32). The signal's name is written on the wire when you zoom in.
- Each **pin** is a circle in its type's colour, as its wires. A
  filled pin is wired, a hollow one isn't.
- **Tap a pin** (its dot or its name) to select it: its row lights up
  in the selection colour. Right-click it › **Hide pin** takes an
  unused pin off the card; **Show hidden pins** (in the pin's or the
  node's right-click menu) lists the hidden ones: tap one, or **Show
  all**, to bring them back. A wired pin can't be hidden.
- **Double-tap a pin** (an input, or an Input / Output node's) to change
  its value: a small field opens on the pin. Type the value and press
  **Enter**; **Esc** or a tap elsewhere cancels. A wrong value (a bit
  that isn't 0 or 1, a word in a number) turns the field red and says
  why. Undo works.
- Each card's title has an **icon** for its kind (EtherCAT, drive,
  motion, button, pendant, timer, math, logic, spindle, E-stop...) and
  a **≡** button: tap it to choose the node's pins (see *Show or hide a
  node's pins*).
- **Bottom left:** the selected node's details (name, what it is, its
  group, thread, file, pins shown and wired, hidden pins, instances).
- **Bottom right:** a **map** of the whole graph with the part you see
  framed. Tap or drag on it to go there. **View ▾ › Map** (top right)
  hides it.
- **Right:** the page: open and save, the live values, the component
  library and the problems found.
- **Top right of the graph:** what you selected, in a panel floating
  over the graph (see *The selection panel*).
- **Two buttons at the right end of the tabs** (above the graph): the
  left one shows or hides the **HAL text** on the left of the graph; the
  right one hides the pages column for a wider graph (tap it again to
  get the pages back; the other sections always keep them).

### The selection panel

Tap a node, a pin or a wire: a panel opens over the graph's top-right
corner with its name, what it is, its **VALUES** and its buttons
(**Remove node**, **Disconnect**, **Monitor**, and **Press / Set 1 /
Set 0** in Run).

Under VALUES, each pin of the node has a row:

- an input that isn't wired has a **field**: type a value and press
  **Enter** (the same as a double tap on the pin; a wrong value, a word
  in a number or a bit that isn't 0 or 1, turns the field red and isn't
  kept). Undo works.
- a wired pin shows its signal (`← button`, `→ lamp`) and, with live
  values or in Run, its value.
- an Input node shows its value: in Run, Enter sets the run's value
  (not the file).

**▴** folds the panel to its title, **✕** clears the selection (the
panel goes away). The panel stays where it is while you move the graph.

### Selecting a wire

Tap anywhere along a wire, even a very long one, to select it: you have
about 10 px of room on each side of the line at any zoom.

## Moving around

- **Select** (in the **View ▾** menu, top right) is on when the page opens: a drag on empty
  space draws a box round the nodes to select. Turn it off to move the
  view with a drag instead. The middle mouse button, the map and a pinch
  move the view either way. **Pinch**, the mouse wheel or the **+** and
  **−** buttons (top left of the graph) zoom. **Fit** (beside them) shows
  everything.
- **Delete** with several nodes selected removes them all, after one
  question; one **Undo** brings them all back. A node LinuxCNC or a
  driver makes only leaves the graph, as with **Remove node**.
- **Arrange** lays the nodes out again by signal flow: a node that
  writes a signal sits left of the nodes that read it, level with them
  where there is room, and a node that only feeds one far node sits just
  before it. When two nodes feed each other (the pendant and HAL UI),
  the side with more wires goes first.
- **Drag a node's card** to move it. Where you put it is remembered.
- Top left of the graph: **−**, **+**, **Fit** and **Pan** (the arrows:
  while it is on, a drag on empty space moves the graph instead of
  selecting; the same as turning **Select** off). Top right: **Arrange**
  and **View ▾**, a menu with the switches (**Select**, **Snap**,
  **Grid**, **Map**, **Details**, **Split**, **Instances**) and **Groups**; a tick
  shows the ones that are on. Tap an entry to turn it on or off.
  **Details** shows the selected node's name, family and pins in a box
  at the bottom left.
- The background is a **grid**. With **Snap** on (View ▾ menu, on by
  default), what you drag (nodes, notes, groups, rerouters) lands on
  the grid, so cards line up and wires run straight. Turn Snap off to
  place things freely. **Grid** (View ▾, under Snap) shows or hides the grid;
  Snap still works when it is hidden.

## Groups: organise the graph

A machine has many nodes. Put the ones that belong together in a
**group**: a coloured frame with a title.

- **Groups** (View ▾ menu, top right) arranges the whole graph in groups
  by family: EtherCAT I/O, drives, motion, joints and spindle, logic,
  timing, HAL UI, the pendant, ESP32 test boards ([ESP32 test inputs
  and outputs](esp32-io.md)), the screen, your inputs and outputs. The
  groups are placed by flow too: a group that feeds another sits to its
  left. While there are groups the entry reads **Ungroup** (ticked): tap it to
  remove every group (the nodes stay where they are). **Arrange in
  groups** in the menu replaces the groups there are (it asks first).
- To make a group yourself, **select the nodes**, then
  **Group selected** (Ctrl+G, or in the menu) and type its title:
  - hold **Ctrl** (or Shift) and tap nodes to add them to the
    selection; Ctrl+A selects them all;
  - or, with **Select** on (View ▾, the default), drag a box round
    them (Shift + drag when it is off);
  - dragging one of the selected nodes moves them all.
- **Drag a group's title** to move it with every node in it; drag its
  corner to resize it.
- Hold your finger on a group's title (or right-click it) for:
  **Rename**, **Colour**, **Fit to its nodes**, **Select its nodes** and
  **Ungroup** (the nodes stay).

## Containers: some nodes as one

A **container** draws some nodes as one card, with the **inputs** and
**outputs** you need on it, so a bit of logic reads as one block. It is
only a drawing: HAL doesn't change.

- **Make one:** select the nodes (Select, or Ctrl / Shift + tap), then
  right-click one › **Make container (n)** and give it a name. The nodes
  go in it; its card shows a second edge behind it.
- **Its ports:** every wire that crosses its edge is a port: an
  **input** on the left when the wire comes from outside, an **output**
  on the right when it leaves. A signal that a **Monitor** or **Lamp**
  shows is an output too, so the Lamp stays wired to the container. Tap
  **≡** on the card (or right-click › **Ports…**) to make more of its
  nodes' pins inputs or outputs, so you can wire them from outside; or
  right-click (hold a finger on) one pin › **Make container output** /
  **Make container input** (**Remove from container ports** takes it
  back). Drag from a port to another pin to connect it, as from any pin.
- **Go inside:** double-tap the card (or right-click › **Open**). Only
  its nodes show, with its inputs on a panel at the left and its outputs
  on one at the right, wired to the pins they come from. Drag a panel by
  its card to put it anywhere: it stays there next time. To give the
  container a new output, drag a wire from a node's output pin and drop
  it on the **Outputs** panel; drag from an input pin to the **Inputs**
  panel for a new input. The new port is wired to the pin straight
  away, and shows on the container's card outside, ready to wire.
  Right-click (hold a finger on) a port's dot, on a panel or on the
  card: **Disconnect** removes its wire, **Remove port** takes it off
  the container, and **Move Up** / **Move Down** / **Move to Top** /
  **Move to Bottom** set its place on the panel and the card. The bar at the
  top left (**‹ HAL graph › name**)
  takes you back; so does **Esc**, or right-click › **Leave the
  container**. A node you add while inside goes in the container.
- **Rename…** names it again; **Unpack** (or Delete) removes the
  container and draws its nodes again.
- **Load HAL file as container…** (Files box): loads another HAL file's
  nodes into the open file as a new container. Its components get new
  numbers if the open file uses the same ones (`and2.0` there may become
  `and2.1`), and its signals keep their names unless they are taken.
  Its Input and Output nodes stay outside the container, wired to its
  ports. Undo removes everything it loaded.
- **Link HAL file as container…** (Files box, beside Load): the file is
  not copied. It stays a file of its own that the machine loads (a
  `HALFILE` line in the machine's ini), so you can use the same file on
  other machines and fix it in one place. Open the machine HAL first.
  - Before anything changes, a window lists every change and asks
    **Link** or **Cancel**. Each changed file is kept beside it as `.bak`.
  - It turns on `TWOPASS` in the ini if it is off (what it does: see
    Problems, below).
  - The file's components get names of their own, from the file's name
    (`and2.0` in `lamp.hal` becomes `lamp-and2-0`). If the machine's
    files load the same component with a count (`count=2`), that line is
    written with the same names instead (`names=and2.0,and2.1`): the
    same pins, which LinuxCNC needs to share a component between files.
  - It is refused when the file uses screen pins (`halui`, the
    Lyemna screen), when a screen file (POSTGUI) loads one of its
    components, or when its names are taken; the window says why.
    **Load** it as a copy instead.
  - It takes effect at the next LinuxCNC start. Check that LinuxCNC
    starts, with the machine's power off, before running the machine.

### Example: a container to test

`examples/hal/level_check/level_check.hal` checks a level: **Inputs** `level`
(float, 15) and `enable` (bit, 1) → **wcomp** (10 to 20) → **and2** →
**Outputs** `in-range` and `too-high`.

1. Open any HAL file, or tap **New HAL file…**.
2. Tap **Load HAL file as container…** and pick
   `examples/hal/level_check/level_check.hal`.
3. A **level_check** card appears with two inputs (`enable`, `level`)
   and two outputs (`in-range`, `too-high`). The Output nodes show
   **1** and **0**.
4. Double-tap the `level` Input, type 25 and Enter: `in-range` shows
   **0** and `too-high` **1**.
5. Double-tap the card to see wcomp and and2 inside; tap the bar at the
   top left to come back.

## Connecting and disconnecting

- **Drag from one pin to another** to connect them: from an output to an
  input. If the output is already on a signal, the input joins it; if
  not, a new signal is made, named after the output.
- **Drag from a pin and let go on empty graph** to add a node already
  wired to it. A menu opens where you let go. It lists an **Output** (or
  an **Input**, for a wire from an input) of the pin's type, then the
  components by family (Logic, Timing, Math...), showing only the ones
  that can take the wire and the pin it lands on (for example
  `and2 · in0`). Pick one: it is placed there and connected. One
  **Undo** takes both back. Close the menu to add nothing.
- The page refuses what HAL would refuse, and tells you why: two outputs
  on one signal, two different types (put a **Convert** component
  between them), two pins of the same node.
- **Tap a pin** and then **Disconnect** (or hold your finger on the pin
  for its menu) to take it off its signal.
- **Tap a wire** and **Remove signal** to remove the signal and all its
  wires.
- **Set value…** gives an input that isn't connected a fixed value (for
  example a time delay of 0.5 s).

## Wires and rerouters

A wire leaves a pin level, runs straight and bends with a small round.
### Reorder a node's pins

Wires cross when two pins are in the opposite order of the pins they
go to (`opmode` above `target-position` on one node, below it on the
other). To uncross them:

- **Drag a pin's name up or down** to move it in its column (a sideways
  drag still moves the node).
- Or right-click (hold a finger on) a pin: **Move Up**, **Move Down**,
  **Move to Top**, **Move to Bottom**.
- Right-click a node: **Order pins by wires** puts its connected pins
  in the order of where their wires go; **Reset pin order** brings back
  the usual order.

**Arrange** and **Groups** do this for every node by themselves: after
placing the nodes they order each node's pins by where their wires go,
and a wire from a node back to itself gets its two pins at the top.
They replace the orders you set by hand, so reorder after arranging.

The order is remembered with the layout; it doesn't change the HAL
files.

### Split a node into inputs and outputs

When two nodes read each other (a drive's `lcec` node and its `cia402`
node, or the pendant and HAL UI), some wire has to run backwards
whichever comes first. Splitting a node into two cards fixes that: its
**inputs** card and its **outputs** card can sit apart, so the drive
reads as *cia402 outputs → lcec → cia402 inputs*.

- Right-click a node: **Split inputs / outputs** (the outputs card goes
  to the right of the inputs card) or, on a split node, **Join inputs
  and outputs**.
- **Split** (View ▾ menu): with it on, **Arrange** and
  **Groups** split by themselves only the nodes that are caught in
  loops, so every wire runs left to right. Turn it off to join them all
  again.
- A node wired to **itself** (the ESP32 board's button wired to its own
  LED) is split by itself: its **outputs** card on the left, its
  **inputs** card on the right, so its wires go straight across instead
  of looping round the card. **Join** it by hand and it stays joined.
- The two cards are one node: tapping one selects the node; a value or
  a connection works on either card. A split node's cards have a violet
  title bar.

What you select (nodes, pins, wires, groups) is outlined in blue, the
same blue as the machine's travel box in the 3D view, with a soft halo
round a selected node.

A wire that runs backwards, from an output to an input of a node
further left (a drive's `actual-position` back to its cia402 node's
`drv-actual-position`), goes round the two nodes, below or above them,
so it is never hidden behind a card. **Arrange** keeps such wires as
few as it can; a rerouter steers one by hand.

A **rerouter** is a dot on a wire that you drag to steer it, round other
nodes or back to an earlier node. The last rerouter of a signal is where
its wire splits to every input it feeds.

- Right-click a wire (or hold your finger on it) for:
  - **Create Rerouter** at that spot;
  - **Remove Connection**: only this input leaves the signal;
  - **Remove signal**: the signal and all its wires;
  - **Go To Source Node** / **Go To Target Node**.
- Drag a rerouter to move it. **Drop a new wire on a rerouter** to put
  that pin on its signal.
- Tap a rerouter and press Delete (or use its menu) to remove it.

Rerouters are saved with the layout, not in the HAL files.

### Rename a signal

**Double-tap a wire** (or the name written on it), or right-click it ›
**Rename signal…**, and type the new name. Every line of the files that
names the signal changes; comments stay. A signal of the machine HAL
can't be renamed from a file opened on its own: open the machine HAL.

### Instances: the same node in more places

A node wired to far-away nodes (motion, HAL UI, the pendant) draws long
wires across the view. An **instance** is another card of the same
node, put where you need it: each wire goes to the **nearest card** of
its pins, so the wires there stay short. It is only a drawing: HAL has
the node once.

- Right-click a node › **Make an instance**: a new card with an **orange
  title** ("instance 2", "instance 3"...) appears below it; drag it
  where you want. Up to 6 per node.
- **Remove instance** (right-click the instance's title or any of its
  pins, or select it and press Delete) removes that card only: its
  wires go back to the node's own card (or to another instance nearer
  them), and the node is selected so you see them; **Remove all instances** removes them all; **Go to the
  node** shows its own card.
- Selecting a node selects all its cards.
- **Instances** (View ▾ menu): with it on, **Groups** gives every node
  wired to another group an instance in that group, so wires between
  groups become short wires inside one (the node that links the most
  groups, such as motion, gets the instances). Turning it off removes
  every instance.

### Show or hide a node's pins

Tap the **≡** in a node's title (or right-click › **Pins…**): the list
shows every pin the node has or can have (an EtherCAT terminal's whole
list, a component's pins). Tick a pin to add it to the node, untick an
unused one to hide it (a pin that only shows a **live value** is not
in use: it can be hidden). **Show all** and **Hide unused** do the whole
list. A wired pin can't be hidden. Hidden pins are saved with the layout.
You can also hide one pin from its right-click menu (see above).

## Adding nodes

**Drag from the HAL tree:** drag a pin, a branch of pins or a component
from the **HAL tree** tab and drop it on the node view: its node appears
where you drop it, with those pins (a node already there just gains the
pins).

Right-click on empty space, or **hold your finger** still on it, for the
**Add** menu:

- **Type to search:** type part of a name or what it does, then tap the
  result (Enter takes the first one).
- **Nodes Commander…** jumps to the library's search on the page; the
  node you pick there goes where you opened the menu.
- **Add Input** (bit, float, s32, u32): a signal you give a value, to
  feed inputs.
- **Add Output** (bit, float, s32, u32): a signal whose value the
  node shows (`float = 10.5`): connect an output to it to see what a
  chain of nodes gives. Its title says **Output · live** when the value
  comes from the running HAL, and **Output · sim** when it is worked out
  from the files (on the Pi or Windows without LinuxCNC): Input values,
  set values and the simple components (gates, not, scale, sum2, mult2,
  abs, limit1, mux, compare, convert) are worked out; timers, edges,
  toggles, filters and generators, and pins LinuxCNC or a driver writes,
  show **?**. Change an Input's value (double-tap it) and the Output
  follows at once.
- **Add Component:** gates (**Logic**), delays and pulses (**Timing**),
  **Math**, **Compare**, **Convert** between types, and a signal
  **Generator**. A new component runs in the machine's servo thread.
- **New Empty Group:** an empty frame; drag nodes into it.
- **Group selected:** a group round the selected nodes (see Groups).
- **New Note** (Ctrl+/): a note on the view, for your own reminders.

Groups and notes are saved with the layout, not in the HAL files.
Double-tap one to change its text.

The **library** on the page does the same: pick a category on the left
(or **All**), then **drag** a node from the list onto the view: it is
added where you drop it. A double tap adds it in the middle of the view
(a single tap adds only after **Nodes Commander…**).

### Example: an Output

`examples/hal/result_demo/result_demo.hal` (Open HAL file…) shows a value worked
out through a chain: **Input** `button` (bit, 0) → **not** → **mux2**
(0 when off, 1 when on) → **scale** (× 10 + 0.5) → **Output**
`output-float`. The Output shows **10.5**; double-tap the `button`
Input, type 1 and Enter: it shows **0.5**. It is a file to learn with,
not for the machine (the machine HAL already loads `not`).

## Live values

When LinuxCNC runs, **Live values** reads the real HAL each second: the
true type and direction of every pin, and the value on every signal. An
on/off wire is drawn thick while it is **on** and faint while it is
**off**. Wires drawn dashed come from a file this page can't read (see
below). In the simulation without LinuxCNC there are no live values; the
page then works from the files only.

### Run: test a graph without LinuxCNC

On the Windows simulator (or a Pi without LinuxCNC) there is no running
HAL to read, so tap **▶ Run** (under Live values) to run the open graph
on the controller itself, 20 times a second. Toggles, flip-flops, edges,
one-shots, time delays, filters and signal generators work as in
LinuxCNC; logic, maths and compare nodes too. The values show beside the
pins, the wires move when they change, Output nodes show their value and
**Monitor** nodes draw their line, as with Live values. **■ Stop** ends
the run; **Reset** starts it again from the beginning. Pins that
LinuxCNC or a driver would write show **?**.

Run also works while LinuxCNC runs, for a file that isn't loaded in it
(an example such as the traffic light, or a new file): the run happens
on the controller only and changes nothing in the real HAL. For the
machine's own HAL files Run says they are loaded in LinuxCNC: use
**Live values** to see their real values.

To push a button while it runs, tap an **Input** node (on/off): **Press**
holds it at 1 for a moment, like a real button; **Set 1** and **Set 0**
keep it there until you tap the other one. The same buttons work with
**LinuxCNC running**, on a file it has loaded, with **Live values** on:
then they change the real signal in the running HAL (the first time,
**Allow** changes; nothing is saved), for example to light an LED on
the ESP32 test board. A double tap on a pin's value
works too. While it runs, Input and Output nodes show the run's value in
a box beside their type (`1 bit`), not the value written in the file.
Values you set while it runs **stay in the run**: the file doesn't
change (no \*), and when you stop, the nodes show the file's value
again.

Example: `examples/hal/toggle_demo/toggle_demo.hal`.

1. Tap **Open HAL file…** and open `toggle_demo.hal` (copy it from
   `examples/hal/` next to the ini first).
2. Right-click the wire into the `lamp` Output › **Monitor value**; do
   the same on the `blink` wire.
3. Tap **▶ Run**. `blink` turns on and off every second (a 1 Hz
   `siggen` clock into a `toggle`).
4. Tap the `button` Input node, then **Press**: `lamp` turns on. Press
   again: it turns off. The Monitor draws each change.

### A node that presses a UI button (Play, Stop…)

The library has a **UI buttons** category: the controller's buttons as
the **halui** pins LinuxCNC gives them (`halui.program.run` is **Play**,
`halui.program.stop` is **Stop**, `halui.home-all` is **Home**, and
spindle, coolant, machine on / off, E-stop). Drag one onto the graph and
wire an on/off node to it.

On the real machine, LinuxCNC's halui does it: a button on a panel or
the pendant wired to `halui.program.run` starts the program. On the
Windows simulator, **▶ Run** does it: when the wire goes from 0 to 1,
the controller presses that button itself, with its usual checks (Play
still refuses a program that enters a zone).

Example: `examples/hal/play_button/play_button.hal` (`start` → `halui.program.run`).
Load a program, open the file, tap **▶ Run**, tap the `start` node, then
**Press**: the program plays.

### HAL commands: which pin is behind each button

Turn on **HAL commands** (under Live values; remembered). Then hold the
mouse over (or long-press) a controller button to see, under its usual
tooltip, what it is in LinuxCNC:

- **Play**: `halui.program.run`; **Pause**: `halui.program.pause` /
  `halui.program.resume`; **Stop**: `halui.program.stop`.
- **E-Stop**: `halui.estop.activate` / `halui.estop.reset`; **Reset**:
  `halui.machine.on` / `halui.machine.off`.
- **Home**: `halui.home-all`; each axis's Home: `halui.joint.<n>.home`.
- Jog **X+**: `halui.axis.x.plus` (and the other axes); the zero buttons:
  `G10 L20 P0 X0`; go to zero: `G0 X0`; **G30**: `G30`.
- Spindle **FWD / REV / STOP**: `halui.spindle.0.forward` / `.reverse` /
  `.stop` and `M3` / `M4` / `M5`; **Flood**, **Mist**: `halui.flood.on`,
  `halui.mist.on` and `M8` / `M7` / `M9`; the override sliders:
  `halui.feed-override.*`, `halui.spindle.0.override.*`.

Use it to wire a physical button to the right pin. On this page, the
buttons and menu entries show the `halcmd` command they stand for too
(**Disconnect**: `unlinkp toggle.0.in`, **Set value…**: `setp <pin>
<value>`, a component: its `loadrt` and `addf` lines), to try by hand in
a terminal on the LinuxCNC PC.

### Moving wires

With Live values on, the values on the wires are read **10 times a
second**. When a value changes, white dashes run along its wire, from
what writes it to what reads it, and stop a second after the value
stops changing.

Zoomed in, each connected pin shows its **value in a small box beside
its name**, inside the node: after the name for an input (left side),
before it for an output (right side), on the graph's background, and
dark blue on white while the value changes. When LinuxCNC runs, the nodes are a
little wider to make room; if an older layout looks crowded, tap
**Arrange** once.

Example: turn the pendant's wheel with X selected. The `mpg-counts`
wire (pendant `jog-counts` → `axis.x.jog-counts`, and the joints') moves
and its number counts up or down; switching the axis moves
`mpg-enable-x` (FALSE → TRUE).

### Monitor nodes

A **Monitor** shows one signal big: right-click (hold a finger on) a
wire › **Monitor value**, or select a wire and tap **Monitor** in the
selection panel.

You can also watch an output that goes nowhere yet:

- **Drag from the output and let go on empty graph**, then pick
  **Monitor** at the top of the menu.
- Or add an empty one (right-click on empty graph › **New Monitor**),
  then **drag a wire from a pin onto it**. Dropping another wire on a
  Monitor switches it to that pin.

An output that is on no signal is put on one of its own (one `net` line,
with no other pin on it), because values are read per signal. One
**Undo** takes that line back. An input that is on no signal can't be
watched: it has no value to show (watch the output that drives it).

The Monitor takes the pin's type by itself. The card shows:

- the signal's name and its **value** in large (a yellow / dark red
  lamp for an on/off signal);
- a **line of the last 15 seconds** (steps for an on/off signal);
- a wire from what writes the signal, which moves with the value.

Drag it to place it; tap it and press **Delete** (or **Remove
monitor**) to take it away. A Monitor is only a drawing: it is saved
with the page's layout and changes nothing in HAL (except the signal
it makes for an unwired output, as above). A Monitor whose signal is no
longer in the HAL (its node removed, an Undo, or a signal it made that
was never saved before closing) is removed with it.

### Lamp nodes

A **Lamp** is a Monitor drawn as one big light: lit in its colour while
the signal is on, dark while it is off. Use it to see an on/off signal
from across the graph, for example the lights of a traffic light.

- Right-click (hold a finger on) a wire › **Lamp** › pick a colour
  (red, yellow, green, blue or white).
- Or select an on/off signal and tap **Lamp** (a yellow one).
- Or right-click on empty graph › **New Lamp** › a colour, then drag a
  wire from an output onto it.
- To change it, tap the Lamp: the buttons pick another colour, or
  **Value** turns it back into a Monitor with its number and line
  (right-click › **Show as** does the same).

Like a Monitor it is only a drawing, saved with the page's layout.

### Try it: a traffic light

`examples/hal/traffic_light/traffic_light.hal` is a three-colour traffic light with a
timer, made of these nodes:

- **siggen.0** is the timer: its sawtooth counts from 0 to 10 seconds,
  then starts again.
- Three **wcomp** (window comparators) each switch one light on while
  the time is inside their window: **red** 0 to 4 s, **green** 4 to 8 s,
  **yellow** 8 to 10 s.
- Yellow **blinks**: **siggen.1**'s clock switches on and off once a
  second, **not.0** turns it round so yellow lights first, and
  **and2.0** lets it through only during yellow's window. Change
  siggen.1's **frequency** for a faster or slower blink.
- **tl-stop** (an Input) holds the timer at its start: the light stays
  red while it is 1.

To see it: **Open HAL file…** › `examples/hal/traffic_light/traffic_light.hal`, then
tap **Run**. Put a Lamp on each of `tl-red`, `tl-yellow` and `tl-green`
(see Lamp nodes above) if they are not there yet: they light in turn.
Tap `tl-stop` and **Set 1** to hold it at red, **Set 0** to let it run.
To change the timing, change the `wcomp` **min** and **max** values (the
windows, in seconds) and siggen's **frequency** (1 ÷ the cycle time).

### Try it: the live demo

`examples/hal/live_demo/live_demo.hal` is a very small HAL file to see all this
without moving the machine: a **signal generator** makes a slow wave
and a clock, **abs** follows the wave, **toggle** switches with the
clock.

1. Start the simulation.
2. In a terminal, add the file to the running HAL:
   `halcmd -f examples/hal/live_demo/live_demo.hal`
3. On the HAL page: **Open HAL file…** › `examples/hal/live_demo/live_demo.hal`,
   with **Live values** on.

The `demo-wave` wire moves all the time and its value changes beside
siggen's **sine** and abs's **in**; `demo-blink` turns on and off every
5 seconds. Right-click (hold) the `demo-wave` wire › **Monitor value**
to see the wave drawn. To remove the demo, stop LinuxCNC.

## HAL tree: everything in HAL (like Halshow)

The page's **HAL tree** tab lists everything HAL has: **Components,
Pins, Parameters, Signals, Functions** and **Threads**. Pins and
parameters are in branches by their name (`joint` › `0` ›
`motor-pos-cmd`). When LinuxCNC runs, the list and the values come from
the running HAL; otherwise from the HAL files (there are no parameters
then). Type in **Filter tree** to find a name. Tap a branch (with its
arrow) to open it, tap it again to close it. A branch that is a node
(`cia402.0`, `lcec.0.1`, `and2.0`...) and each component show the
node's icon, as on its card; other branches (`cia402`, `lcec`) show a
folder. Each pin has a dot in its type's colour, as on the graph.

The **Used | All** switch beside the filter picks which pins and
parameters are listed:

- **Used**: only the ones connected to a signal or given a value.
- **All**: every one there is. Without a running LinuxCNC that means
  the pins your HAL files use, all the pins of the components they load,
  and **every pin of your EtherCAT terminals**, read from the EtherCAT
  configuration (`ethercat-conf.xml`): an EL1008 shows its 8 inputs
  (`din-0` to `din-7`) even when only 3 are wired. Pick one and **Add to
  graph** to wire it.

Tap an item to see it under **Show**: its type, direction, value,
signal, owner, thread. Then:

- **Watch** adds it to the **Watch** list, which shows its value live: a
  lamp for an on/off pin (yellow on, dark red off), the number for the
  others. **✕** takes it off the list.
- **Add to graph** shows it on the node view so you can wire it, even if
  nothing connects it yet. On a component or a branch (for example
  `motion`), every pin in it is added. The pins stay on the graph until
  they are wired or you open the files again.
- **Go to node** shows it on the node view and selects it (for a pin,
  the pin and its node).
- **Set value…** gives it a value now, to test it.

### Testing on the running machine

**Set** and **Clr** (on/off pins), **Set val** (numbers), Set value… and
the **HAL command** line change the running HAL at once, as in Halshow:

- Only what can be written: an input pin no signal drives, a parameter
  that isn't read-only, a signal nothing writes.
- The first change asks you to confirm. Changes are then allowed until
  you leave the HAL page.
- **It can move the machine.** Keep your hand near the E-Stop.
- **Nothing is saved.** The next LinuxCNC start uses the files again. To
  keep a change, make it on the node view and Save.
- The HAL command line takes `show`, `getp`, `gets`, `ptype`, `stype`,
  `list`, `status`, and to change HAL `setp`, `sets`, `net`, `unlinkp`,
  `linkps`, `linksp`, `linkpp`, `newsig`, `delsig`. Loading or unloading
  components and starting or stopping threads isn't allowed here.

## HAL text: the file as text

The **HAL text** panel, on the left of the graph, shows the open file as
text, with colours, so you can read what the graph makes before you save.
Tap the left of the two buttons at the right end of the tabs to show or
hide it (it is remembered); drag its edge to make it wider.

- **Blue, bold**: the command (`net`, `setp`, `loadrt`, `addf`...).
- **Purple**: a signal's name. **Green**: a pin (`toggle.0.out`).
- **Orange**: a component loaded (`loadrt toggle`) or a thread
  (`servo-thread`). **Pink**: the arrows `=>` and `<=`.
- **Yellow**: a value from the ini (`[JOINT_0]P`). Numbers are light,
  comments grey and slanted.

It shows the file **with your changes**: each edit on the graph appears
at once, and lines not saved yet have a **yellow band** (the top says
"Not saved · n lines changed"). Tap a node, a pin or a wire on the graph:
its lines get a **blue band** and the text scrolls to them. With the
machine HAL open (several files), pick the file at the top; a selection
in another file opens that one.

The text is read-only: you change it on the graph, and **Save** writes
it. You can select and copy text from it.

## Open and save

- **Open machine HAL** reads every HAL file your machine loads, in the
  order LinuxCNC loads them. Files written in Tcl and LinuxCNC's own
  library files are listed but not read.
- **Open HAL file…** opens one `.hal` file from the machine's folder.
- **New HAL file…** starts a new file that you build with nodes (see
  *Make a HAL file from nodes* below).
- **Save** writes the changed files over the old ones. Each old file is
  kept beside it as `<name>.hal.bak`, so you can go back.
- **Save as…** writes a file under a new name. LinuxCNC only reads files
  named in the machine's ini file, so a new file is not used until it is
  named there.
- **Undo** takes back the last change; **Revert** all changes since the
  files were opened or saved.

### Examples (Developer mode)

With **Settings › Interface › Developer mode** on, the HAL section has
an **Examples…** button. It lists the HAL examples that come with the
controller (a stack light, a push button, a traffic light…), each with
what it does and its wiring drawing (**Wiring**) or its nodes
(**Nodes**).

- **Open** shows the example as nodes in a new tab, as **Open HAL
  file…** does.
- **Load into running HAL** adds the example to the HAL running now,
  after you confirm. It works at once, with no restart, and stays until
  LinuxCNC stops. It is then opened as nodes: turn on **Live values** to
  watch it. To have it at every start, add the line the message shows to
  the machine's ini.

Load is refused, with the reason in red, when it can't work:

- LinuxCNC isn't running, or a program is running.
- The ini already loads the example at start (marked "loaded" in the list).
- The example is a complete file (it replaces the machine's main HAL file).
- It needs a file the ini doesn't load (the ESP32 board's `esp32_io.hal`).
- The running HAL already has one of its parts. HAL loads each part (for
  example `siggen`) only once, so two examples that use the same part
  can't both be loaded live. Put them in the ini instead.

An example can change what buttons and outputs do (the stack light adds
its STOP / RESET / RUN buttons beside the pendant's). Read its README in
`examples/hal/<name>/` first. If a line fails half way, restart
LinuxCNC to undo it.

### Tabs: several graphs open

Each graph you open (the machine HAL, a HAL file, a new file) gets its
own **tab** above the graph. Tap a tab to switch to it: each one keeps
its changes, its Undo and where you were looking. Opening a file that is
open already just shows its tab.

- A **\*** after the name (`level_check.hal *`) means it has changes that
  aren't saved. **Save** saves the tab you see.
- The **✕** on a tab closes it. If it has unsaved changes, you are asked
  first (**Keep** leaves it open). Closing the last tab opens the machine
  HAL again, as it is in its files.
- Closing the controller with unsaved graphs asks too.

## Make a HAL file from nodes

You can start from an empty view and end with a working HAL file,
without typing any HAL.

1. Tap **New HAL file…** and type a name (for example `work_lamp`).
   When there are several machine configurations, pick the machine it
   is for (`lyemna_machine.ini (EL7_machine.hal)`): its pins, EtherCAT
   terminals and drives are offered even when the simulation is the one
   running, so you don't need to be on the machine to build its file.
   Then pick the kind of file:
   - **Complete file**: it loads by itself everything its nodes need,
     taking the lines from your machine's HAL (`EL7_machine.hal`): the
     kinematics and motion (`loadrt [KINS]KINEMATICS`,
     `loadrt [EMCMOT]EMCMOT …`), the EtherCAT master
     (`loadusr -W lcec_conf ethercat-conf.xml`, `loadrt lcec`), the
     drives (`loadrt cia402 …`) and their thread functions in the right
     order. Use it **in place of** `EL7_machine.hal`.
   - **Add-on**: it is loaded **after** `EL7_machine.hal` and adds to
     it. It can't load again a component that file already loads
     (`and2`, `or2`, `not`, `timedelay`, `xor2`, `scale`, `cia402`).
     A pin the machine's files already put on a signal shows on it
     (the ESP32 board's `out-01` on `esp1-out-01`). Wire to it and the
     connection **takes that signal's name** by itself: your file adds
     your part to that signal and never wires the board's pin a second
     time (LinuxCNC refuses that). An **Input** node wired to such a
     pin becomes that signal's Input (`esp1-out-02`), so **Set 1**
     drives it; a **Lamp** on such a pin shows its signal at once. A
     signal that something in the machine's files already writes is
     refused, with the writer's name: pick another output.
   - In a **complete** file the new connections take the same names
     (`esp1-out-02`, `esp1-in-04`), with the file's own lines.
2. Add the parts: right-click (hold a finger on) empty space › **Add
   Component** (for example **Logic › toggle**).
3. Bring the machine's pins: open the **HAL tree**, switch to **All**
   (`lcec.0` is the EtherCAT master, `lcec.0.0` … `lcec.0.8` its
   terminals and drives, `cia402.0` … `cia402.3` the drives' CiA 402
   helpers),
   find the pin (for example `lcec` › `0` › `8` › `din-3`, a free input
   of your EL1008) and tap **Add to graph**. Do the same for
   `lcec.0.6.dout-7` (a free output of your EL2008).
4. Wire: drag from `din-3` to `toggle.0`'s `in`, and from `toggle.0`'s
   `out` to `dout-7`. In a complete file the loaded part at the top
   updates by itself as you wire: wiring an `lcec` pin adds the EtherCAT
   lines, wiring a `joint` or `motion` pin the motion lines.
5. Check **Problems**, then **Save**. The file is written next to your
   ini; nothing changes on the machine until you name it in the ini's
   `[HAL]` section and start LinuxCNC again.

This is the file those steps make (it is also in
`examples/hal/work_lamp/work_lamp.hal`): a push button on `din-3` switches a lamp
on `dout-7` on and off.

```
# --- loaded for the nodes below (kept by the HAL node page) ---
loadrt [KINS]KINEMATICS
loadrt [EMCMOT]EMCMOT servo_period_nsec=[EMCMOT]SERVO_PERIOD num_joints=[KINS]JOINTS num_dio=6
loadusr -W lcec_conf ethercat-conf.xml
loadrt lcec

addf lcec.read-all            servo-thread
addf motion-command-handler   servo-thread
addf motion-controller        servo-thread
addf lcec.write-all           servo-thread
# --- end of the loaded part ---

# --- added on the HAL node page ---
loadrt toggle count=1
addf toggle.0 servo-thread
net lcec-0-8-din-3 lcec.0.8.din-3 => toggle.0.in
net toggle-0-out toggle.0.out => lcec.0.6.dout-7
```

Good to know:

- Don't edit the loaded part by hand: the page rewrites it at each
  change.
- A complete file must wire the E-stop chain to
  `iocontrol.0.emc-enable-in`, or LinuxCNC stays in E-stop; Problems
  reminds you until it is wired. See *Example: the E-stop chain* below.
- The parts you add run after `lcec.write-all`, so their outputs reach
  the terminals one servo period (1 ms) later. That is fine for lamps,
  buttons and logic.
- **This software moves a real machine.** Check a new HAL file with the
  machine's power off first, keep your hand near the E-Stop, and keep a
  copy of the old ini.

### Example: the E-stop chain

`examples/hal/estop_chain/estop_chain.hal` is the smallest complete file LinuxCNC
can leave E-stop with: the same chain as the machine's own HAL file,
made with two **and2** nodes.

- **and2.0** (hardware OK): `lcec.0.5.din-6` (the E-stop chain on the
  EL1008, closed when no E-Stop button is pressed) AND `lcec.0.all-op`
  (every EtherCAT terminal running; if one drops off, its inputs freeze,
  so `din-6` alone would never trip).
- **and2.1** (enable): and2.0's output AND
  `iocontrol.0.user-enable-out` (LinuxCNC's own enable, so the screen's
  and the pendant's E-Stop can latch), out to
  `iocontrol.0.emc-enable-in`.

To make it yourself: **New HAL file…** › Complete file; add **and2**
twice from the Add menu; add `lcec.0.5.din-6`, `lcec.0.all-op` and
`iocontrol.0.user-enable-out` / `emc-enable-in` from the HAL tree (drag
them onto the graph); wire them as above; double-tap each wire to give
it a clear name (`estop-chain-ok`, `ethercat-all-op`, `estop-hw-ok`,
`estop-user-ok`, `estop-enable`); Save.

```
# --- added on the HAL node page ---
loadrt and2 count=2
addf and2.0 servo-thread
addf and2.1 servo-thread
net estop-chain-ok lcec.0.5.din-6 => and2.0.in0
net ethercat-all-op lcec.0.all-op => and2.0.in1
net estop-hw-ok and2.0.out => and2.1.in0
net estop-user-ok iocontrol.0.user-enable-out => and2.1.in1
net estop-enable and2.1.out => iocontrol.0.emc-enable-in
```

The UI is not a safety device: the E-Stop buttons must stay hard-wired
to cut the drives' power. This chain only tells LinuxCNC about it.

## Remove a node

Right-click › **Remove node** (or the button under the selection):

- A part you added (`and2`, `toggle`...) or an Input / Output node is
  removed with its wires and its load line.
- A part LinuxCNC or a driver makes (`lcec.0.1`, `joint.0`, `halui`)
  can't leave HAL: **Remove** takes it **off the graph**. If it has
  wires, the page asks first, then disconnects them (their lines are
  commented out). Add it again from the HAL tree.

## Problems

The **Problems** list shows what HAL would refuse (errors) or what looks
wrong (warnings): a pin on two signals, a signal with two writers or two
types, a signal nothing writes, a fixed value on an input a signal
already drives, a component that never runs. Tap a problem to show it on
the view.

The order of the lines matters too, unless your machine's ini has
`TWOPASS = on` in its `[HAL]` section (common on Mesa configurations):

- **Without TWOPASS**, LinuxCNC reads the HAL files line by line. A
  connection or value written above the `loadrt` line that loads its
  component, or a component loaded twice, is shown as an error, with
  the file and line of both.
- **With TWOPASS**, LinuxCNC loads every file's components first, so the
  order doesn't matter, and several files may each load the same
  component: they are added up (two files with `loadrt and2 count=1`
  make `and2.0` and `and2.1`). Don't mix `count=` and `names=` for one
  component across files: LinuxCNC refuses it, and so does the list.
  A component you add goes on the last file's `loadrt` line, so the
  other files' numbers stay the same.
