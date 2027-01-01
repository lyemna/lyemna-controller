# ATC: the tool changer

Tap **ATC** in the sidebar. The page shows which tool is in the spindle,
lets you change or put away a tool, says whether tool changes are
automatic or by hand, and switches the tool change valves by hand.

![The ATC page](images/atc-page.png)

**The machine moves on its own during a tool change, and a tool can drop
out of the spindle.** The controller asks you to confirm every change
and every valve that releases a tool. Read the message before you tap,
keep clear of the rack and the spindle, and keep a hand near the E-Stop.

## How tools find their pocket

The rack has a number of pockets (set in **Settings → ATC**). A tool goes
to the rack pocket with the same number as its **Pocket** in the tool
table (Tools page). A tool whose pocket number is outside the rack (for
example 0, or 12 on a 10-pocket rack) is always changed by hand.

A new tool takes the first empty pocket. The rack never has more pockets
than set in Settings.

## Automatic or Manual

At the top of the page, a coloured label shows the mode:

- **Automatic tool change** (green): an M6 in a program, or a change from
  this page, puts the old tool back in its pocket and picks the new one
  from its pocket. A tool with no rack pocket is still changed by hand.
- **Manual tool change** (grey): every tool is changed by hand.

Tap **Automatic** or **Manual** to switch. Automatic is refused until the
rack is set up (pocket 1 position and pitch in Settings → ATC); the
message says what is missing. When a setting is wrong, the changer falls
back to Manual, so it can never run with bad positions.

**Settings** (top right) opens **Settings → ATC**.

## Spindle

The **Spindle** box shows the tool in the spindle and where it belongs
(its pocket, or "changed by hand"), or "Spindle empty".

| Button | What it does |
|---|---|
| **Load tool…** | Type a tool number. The controller says what will happen (which tool goes back, which one comes out of which pocket) and asks you to confirm. The spindle stops first. |
| **Store in rack** | Puts the tool in the spindle away, in its pocket or by hand. You confirm first. |
| **Tool in spindle is…** | Tells the controller which tool is really in the spindle. Nothing moves. Use it when the controller is wrong about the tool, for example after you changed it by hand with the machine off. |
| **Spindle is empty** | Tells the controller the spindle is empty. Nothing moves. Only when the tool was really taken out. |

The buttons work only when the machine is on.

You can also load a tool from the **tool rack** on the right of the 3D
view: tap a pocket to open it, then tap its load button. The tool in the
spindle is outlined in orange; its button puts it away. The same
confirmation shows.

### The program's tools in the rack

Each rack slot has its own soft colour: slot 1 slate blue, 2 teal, 3
sage, 4 steel blue, 5 lilac, 6 salmon, 7 tan, 8 olive; slot 9 starts
again with slate blue. When the loaded program uses a tool, that tool's
**SLOT** box is filled with its slot's colour, and the tool's cutting
moves in the 3D view are drawn in the same colour, so you can see which
tool cuts what. A tool changed by hand (not in the rack) takes a colour
no other tool of the program has. You can change the slot colours in
**Settings → 3D View → Colors**, under **Slots**.

Tap a coloured **SLOT** box to hide that tool's moves in the 3D view; the
box turns to an outline. Tap it again to show them. Tapping the rest of
the slot still opens it as before. Loading another program shows every
tool again.

## Changing a tool by hand

When a tool has to be changed by hand (Manual mode, or a tool with no
rack pocket), the machine stops and a **Manual Tool Change** window says
what to do:

1. Take out the old tool (if there is one).
2. Put in the new tool.

Hold the tool and press the spindle's **Unclamp** button to open the
drawbar; release the button to clamp. Then tap **Continue**. **Abort**
stops the program.

If **Go to change position** is on in Settings → ATC, the machine first
moves to the change position you set there. Otherwise it changes the
tool where Z lifts.

## Spindle sensors: the safety checks

The spindle has two sensors on its drawbar. One is on when the drawbar is
**open**. The other is on only when the drawbar is **clamped on a tool**.
During each tool change the controller checks them, and stops before a
move that could crash:

| When | What must be true | If not, the machine… |
|---|---|---|
| Start of the change | The spindle holds the tool the controller thinks it holds, or is empty when the controller says T0 | stops before going to the rack |
| Putting a tool back | The drawbar opened in the pocket | stops in the pocket (it does not lift and pull the rack) |
| After putting it back | The spindle is empty (the tool stayed in the pocket) | stops above the rack |
| Picking up a tool | The drawbar opened above the pocket | stops before going down |
| Picking up a tool | The new tool is clamped | stops in the pocket, before sliding out |
| After a change by hand | The spindle holds the new tool, or is empty | stops before moving |

When it stops, a **Tool Change Stopped** window says what the sensors saw
and what to do. The most important case is **a tool in a spindle the
controller thinks is empty**. Going to the rack would crash that tool
into a holder. Take the tool out with the **Unclamp** button, or tell the
controller which tool it is (**Tool in spindle is…**), then run the change
again.

The machine also protects the spindle at all times, even outside a tool
change:

- The spindle does not start while the drawbar is open. If the drawbar
  opens while the spindle turns, the spindle stops, the feed stops and the
  program is aborted.
- The drawbar does not open (by the program or by the **Unclamp** button)
  until the spindle has been stopped for a few seconds.
- The **Unclamp** button does nothing while a program runs. It works when
  the program is paused for a change by hand.

These checks need clean, dry air at 0.6 MPa for the drawbar. Low air
pressure is the most common reason for "the drawbar did not open".

## Valves (by hand)

The **Valves (by hand)** box switches the tool change valves. Each
button stays lit while its valve is on, as the machine reports it.

- **Unclamp**: opens the drawbar. **The tool drops out.** If a tool is in
  the spindle, the controller asks you to hold it first.
- **Rack out**: moves the tool rack out (only if the rack moves, see
  Settings).
- **Dedust air**: blows air into the spindle cone (only if it is used).

The valves work only when the machine is on. The same valves, the
coolant and the inputs are also in **Settings → Machine → Manual**, and
the **Rack** button of the Main panel and **Dust air** of the Spindle
panel switch the rack and the air too.

## Settings → ATC

Open it with **Settings** on the ATC page, or **Settings** in the
sidebar, then **ATC**. Tap a value to change it. Positions are machine
coordinates: jog over a pocket and read the **Machine** row on the
Machine page. Tap **Save** at the bottom of the window; the values are
checked together and against the machine's travel, and a value that
doesn't fit is refused with the reason.

| Group | Settings |
|---|---|
| On / off | **Automatic tool change**, **Rack moves out**, **Dedust air**, **Go to change position** |
| Rack | **Pockets**, **Pocket 1 X**, **Pocket 1 Y**, **Pitch X**, **Pitch Y** (from one pocket to the next) |
| Moves | **Pocket Z**, **Safe Z**, **Slow zone**, **Slide-out Y** (fork racks), **Engage feed** |
| Timing | **Spindle stop wait**, **Unclamp wait**, **Clamp wait**, **Rack move wait** |
| Manual change | **Change X**, **Change Y**, **Change Z** |
| Outputs | **Unclamp output**, **Rack output**, **Dedust output** (the machine's output numbers, set by your installer) |

Each setting has a short explanation under its name. **Reset to
Default** (under the list of Settings pages) puts every value back
(Manual mode) when you tap **Save**.

To keep the spindle away from the rack during jogs and programs, add an
ATC zone and tap **Fit to the ATC rack** (see [Zones](zones.md)).
