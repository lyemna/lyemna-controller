# Machine page

Tap **Machine** in the sidebar. This is the page the controller opens
with. From top to bottom it has the position readout with the **Zero**
buttons, the jog section with the **Go** and **Home** buttons, and the
console: **MDI**, **Terminal**, **Output** and **Problems**.

![The Machine page](images/machine-page.png)

## Position

The readout has one column per axis (X red, Y green, Z blue; A, B or C
too on a machine that has them) and three rows:

| Row | What it shows |
|---|---|
| **Machine** | Where the machine is, from its home position. |
| **Workspace** | Where the tool tip is in the active workspace (G54, G55...): the numbers your program uses. |
| **DTG** | Distance to go: how far the current move still has to travel. |

### Zero buttons

Above each column is that axis' **Zero** button. Tap it to make the
current position zero in the active workspace: the **Workspace** row of
that axis reads 0. The machine doesn't move. This is how you set the
work zero by hand ("touch off").

Pick the workspace first, in the **Workspace** box of the 3D view. Each
workspace (G54 to G59.3) keeps its own zero.

## Jogging

### Jog step

**Jog Step (mm)** picks how far one tap moves:

- **Cont.** (continuous): the axis moves as long as you hold the button,
  and stops when you let go.
- A distance (for example **0.01**, **0.1**, **1**): each tap moves
  exactly that far. Three distances show at a time; the arrow button
  beside them shows the others.

### Jog feed

**Jog Feed** is the jog speed, in mm/min. Drag the slider (60 to 6000
mm/min) or tap one of the presets **300**, **600**, **1200** or **3000**.
The label shows the speed you picked.

### Jog buttons

- **X-**, **X+**, **Y-**, **Y+**: the cross on the left.
- **Z+** and **Z-**: on the right of the cross.
- On a machine with an A or C axis, an extra cross has **A+**, **A-**,
  **C-** and **C+**, and **Z+** / **Z-** move to a column of their own.
- The red square button in the middle of each cross is **Stop**: it stops
  any motion at once, and the running program too.

### Keyboard

With a real keyboard (or the arrow keys of the on-screen keyboard):

| Key | Moves |
|---|---|
| Left / Right arrow | X- / X+ |
| Down / Up arrow | Y- / Y+ |
| Ctrl + Up / Ctrl + Down | Z+ / Z- |
| Page Up / Page Down | Z+ / Z- |

The axis moves while you hold the key, with the jog step and feed set on
the page. Keyboard jogs need all axes homed first. They don't work while
you are typing in a text box.

Jogs from the screen and the keyboard stop at the edge of a zone (see
[Zones](zones.md)).

## Go and Home

To the right of the jog buttons is a framed group:

- **XYZ0** (the tall button on the left, "Go"): go to X0 Y0 Z0 of the
  active workspace. Z first lifts to the home height (unless it is
  already higher), then X and Y move, then Z goes down to Z0. The machine
  must be homed, and the controller asks before it moves.
- **Go X0**, **Go Y0**, **Go Z0** (the buttons marked **X0**, **Y0**,
  **Z0** with "Go"): a rapid move of that axis to zero in the active
  workspace. The machine moves at full rapid speed, so check that the
  way is clear (raise Z first). The axis must be homed.
- **Home** (the button with the home icon): until the machine is homed,
  it homes all axes and blinks orange while the machine is on. Once
  homed, it reads **Go Home**: it moves back to the home position, Z
  first, then X and Y, after you confirm.
- **G30** (under Home): tap it, then pick:
  - **Go**: move to your saved G30 position, Z first, then X and Y. Use
    it for a park or tool-change position.
  - **Set G30 Here**: save where the machine is now as the G30 position.
    It is kept when you switch off. Until you set it, G30 is the machine
    zero.
- **X**, **Y**, **Z** Home buttons: home that axis alone. They show
  "Home" until the axis is homed, then a homed icon.

While an axis homes, its Home button turns green. On a machine with an A,
B or C axis, that axis has its own Home and Go button; **Home** homes X,
Y and Z only.

The moves to home, XYZ0 and G30 are rapid moves. Zones are checked for
Home and XYZ0, but not for G30 (the controller doesn't know the saved
position).

## Console

The tabs at the bottom of the page.

### MDI

Type one line of G-code (for example `G0 X100 Y50` or `M3 S12000`) and
tap **Send** (or press Enter). The machine runs it at once. The log above
shows each line you sent, with the time.

- **Up** and **Down** arrow keys in the box bring back the lines you sent
  before, so you can send one again or change it.
- A move that would go through a zone is not sent: the log says
  "refused - see Problems".

See the [G-code reference](gcode-reference.md) for the codes.

### Terminal

Another command line that works like MDI, with its own log and history.

### Output

Messages from the machine's routines, for example the length measured by
the tool length sensor ("TLS: T3 measured 52.1234 mm.").

### Problems

Errors and warnings: from LinuxCNC, a refused move, a program outside
the machine's travel, a zone alarm, a setting that could not be saved.

- A red count beside the tab name shows how many there are. It blinks for
  a few seconds when a new one arrives.
- Each new problem also shows for a few seconds in a red banner over the
  3D view, so you see it from any page.
- **Clear** (top right of the log) empties the list and resets the count.

If something doesn't work, look here first. See also
[Troubleshooting](troubleshooting.md).
