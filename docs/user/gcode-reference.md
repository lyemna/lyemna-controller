# G-code reference

This page lists the G-codes and M-codes you can use on a Lyemna machine,
with a short example for each. The controller runs on LinuxCNC 2.9, so it
reads LinuxCNC G-code. The full official reference is at
linuxcnc.org/docs/stable/html/gcode/g-code.html.

The last sections cover the codes that are special to Lyemna (tool change,
rack, probing) and good habits that keep the machine and the part safe.

## What G-code is

A G-code program is a text file. Each line tells the machine one thing to
do: move, turn the spindle on, change the tool, and so on. The machine
reads the lines from top to bottom.

A line is made of **words**. A word is a letter followed by a number:

| Word | Meaning | Example |
|---|---|---|
| N | Line number (optional, only a label) | `N100` |
| G | Preparatory code: how to move, units, offsets | `G1` |
| M | Machine code: spindle, coolant, stop, tool change | `M3` |
| X Y Z | Target position on each axis | `X10 Y20 Z-2` |
| I J K | Arc center, measured from the start point | `I5 J0` |
| R | Arc radius, or retract height in drilling cycles | `R2` |
| F | Feed rate (mm per minute) | `F800` |
| S | Spindle speed (RPM) | `S18000` |
| T | Tool number to get ready | `T3` |
| P Q L | Extra values (dwell time, peck depth, repeat count...) | `P0.5` |
| H D | Tool table entry for length or radius | `H3` |

Example line:

```
N20 G1 X50 Y25 Z-1.5 F600 (cut to the corner)
```

### Comments

- Text in parentheses is a comment: `(rough the pocket)`.
- Text after a semicolon is a comment to the end of the line:
  `G0 Z10 ; lift`.
- A few special comments show a message (see "Messages" below).

### Units on this machine

The machine is set up in **millimetres** (`LINEAR_UNITS = metric` in the
machine's ini file) and rotary angles in **degrees**. A program can switch
to inches with `G20`, but we recommend always writing `G21` at the top so
the program does not depend on what ran before. Feeds are then in mm per
minute.

### Modal and one-shot codes

- **Modal** codes stay active until another code of the same group
  replaces them. For example, after `G1` every following line with only
  `X` or `Y` is also a `G1` feed move. `G90`, `G21`, `G54`, `F` and `S` are
  modal too.
- **One-shot** codes act only on their own line: `G4`, `G10`, `G28`,
  `G53`, `G92`.

Because modal codes carry over, a program that stops halfway (or one run
after another) can leave the machine in an unexpected mode. Start every
program with a safe preamble (see "Safety and good practice").

## G-codes

### Motion

| Code | What it does | Example |
|---|---|---|
| G0 | Rapid move at full speed. Never cut with it. | `G0 X0 Y0` |
| G1 | Straight cutting move at the feed rate F. | `G1 X50 Y10 F800` |
| G2 | Clockwise arc (seen from above in G17). Center with I J (or radius R). | `G2 X20 Y0 I10 J0` |
| G3 | Counter-clockwise arc. | `G3 X0 Y20 R20` |
| G2 / G3 with Z | Helix: an arc that also moves Z. Good for helical ramps into a pocket. | `G2 X10 Y0 Z-1 I-5 J0` |
| G4 | Dwell: wait P seconds. | `G4 P2` |
| G5 | Cubic spline (XY plane only). Rarely used by hand. | `G5 I0 J10 P10 Q0 X20 Y0` |
| G5.1 | Quadratic spline (XY plane only). | `G5.1 I10 J10 X20 Y0` |
| G5.2 / G5.3 | NURBS curve block (start / end). Experimental in LinuxCNC. | — |

Notes:

- For a full circle with G2/G3, use I J (not R).
- `G33`, `G33.1` (spindle-synchronised motion and rigid tapping) and `G76`
  (lathe threading) need a spindle with an encoder. The router spindle has
  none, so **do not use them on this machine**.

### Plane

The plane sets which axes arcs and canned cycles use.

| Code | What it does | Example |
|---|---|---|
| G17 | XY plane (normal for a router). | `G17` |
| G18 | XZ plane. | `G18` |
| G19 | YZ plane. | `G19` |

### Units and distance mode

| Code | What it does | Example |
|---|---|---|
| G20 | Inches. | `G20` |
| G21 | Millimetres (this machine's normal unit). | `G21` |
| G90 | Absolute: X Y Z are positions from the work zero. | `G90 G0 X0 Y0` |
| G91 | Incremental: X Y Z are distances from where the tool is now. | `G91 G1 Z-1 F200` |
| G90.1 | Arc centers I J K are absolute positions. | `G90.1` |
| G91.1 | Arc centers I J K are distances from the arc start (default). | `G91.1` |

### Feed mode

| Code | What it does | Example |
|---|---|---|
| G93 | Inverse time: F means "finish this move in 1/F minutes". Used by some 4/5-axis programs. | `G93 G1 X10 F2` |
| G94 | Units per minute (mm/min). The normal mode. | `G94` |
| G95 | Units per spindle revolution. Needs a spindle encoder: **not on this machine**. | — |
| G96 | Constant surface speed (lathes). **Not used on a router.** | — |
| G97 | Spindle speed in RPM (the normal mode). | `G97 S18000` |

### Coordinate systems and offsets

The **work zero** (work offset) is the point on your part that the program
calls X0 Y0 Z0. You normally set it with the Probe page or by touching off.

| Code | What it does | Example |
|---|---|---|
| G53 | Move in **machine coordinates** for this line only (ignores work offsets). | `G53 G0 Z0` |
| G54 | Work offset 1 (the default). | `G54` |
| G55 – G59 | Work offsets 2 to 6. | `G55` |
| G59.1 – G59.3 | Work offsets 7 to 9. | `G59.1` |
| G92 | Shift the current position so that it reads the given value. Easy to forget: prefer G10 L20. | `G92 X0 Y0` |
| G92.1 | Clear G92 and its saved values. | `G92.1` |
| G92.2 | Clear G92 but keep the saved values. | `G92.2` |
| G92.3 | Restore the saved G92 values. | `G92.3` |
| G28 | Rapid to the stored G28 position (through the X Y Z given, if any). | `G28` |
| G28.1 | Store the current machine position as the G28 position. | `G28.1` |
| G30 | Rapid to the stored G30 position. | `G30` |
| G30.1 | Store the current machine position as the G30 position. | `G30.1` |

Notes:

- `G53` works only with G0 or G1 and absolute mode (G90). `G53 G0 Z0`
  lifts Z to the top of its travel on this machine: the safest way to
  clear the part.
- The G28 and G30 positions are machine zero until you store them. A `G28`
  with no stored position goes to machine zero. These moves are **not
  checked against the Zones**.
- The work offsets are saved in the machine's parameter file and kept
  after a restart.

### Setting offsets and tool data with G10

| Code | What it does | Example |
|---|---|---|
| G10 L1 | Set tool table values (length Z, diameter R, pocket Q) for tool P. | `G10 L1 P3 Z42.15 R3` |
| G10 L10 | Set a tool's length so the **current position** reads the given value (touch off a tool). | `G10 L10 P3 Z0` |
| G10 L11 | Like L10, but measured in G59.3 instead of the active work offset (fixed tool setter). | `G10 L11 P3 Z0` |
| G10 L2 | Set work offset P to these machine coordinates (P1 = G54 ... P9 = G59.3, P0 = the active one). | `G10 L2 P1 X100 Y50 Z-30` |
| G10 L20 | Set work offset P so the **current position** reads the given value. | `G10 L20 P0 X0 Y0` |

`G10 L20 P0 X0` is the usual "zero X here" command. It is what the
pendant's Zero buttons send.

### Tool length and cutter compensation

| Code | What it does | Example |
|---|---|---|
| G43 | Turn on tool length offset. H = tool number (H omitted = the tool in the spindle). | `G43 H3` |
| G43.1 | Apply a length offset given directly. | `G43.1 Z1.5` |
| G43.2 | Add another tool's length on top of the current one. | `G43.2 H4` |
| G49 | Turn off tool length offset. | `G49` |
| G40 | Cutter compensation off. | `G40` |
| G41 | Cutter compensation left of the path (D = tool number). | `G41 D3` |
| G42 | Cutter compensation right of the path. | `G42 D3` |
| G41.1 / G42.1 | Compensation with a diameter given directly. | `G41.1 D6` |

Notes:

- After every tool change, the program must turn on the new tool's length:
  `G43 H3` (or `G43` alone). Without it, Z is wrong by the tool's length.
  If Settings > TLS measures the tool after each change, this is done for
  you.
- Cutter compensation needs a lead-in move on the same plane before the
  first cut, and the tool diameter set in the tool table. Most CAM programs
  (and ncCam) already offset the path, so they do not use G41/G42.

### Path control (blending)

| Code | What it does | Example |
|---|---|---|
| G61 | Exact path: follow every corner exactly (slower). | `G61` |
| G61.1 | Exact stop: stop at the end of every move. | `G61.1` |
| G64 | Blend corners for speed (default). | `G64` |
| G64 P | Blend, but stay within P mm of the path. | `G64 P0.02` |
| G64 P Q | Also join tiny moves on a line (Q = tolerance). | `G64 P0.02 Q0.01` |

`G64 P0.02` is a good default for engraving and 3D finishing. A larger P
runs faster but rounds corners more.

### Canned cycles (drilling)

A canned cycle drills a hole at each X Y position given after it, until
`G80` cancels it. R is the retract height, Z the hole bottom, F the feed.

| Code | What it does | Example |
|---|---|---|
| G73 | Peck drill with chip break (small lift after each Q peck). | `G73 X10 Y10 Z-12 R2 Q2 F200` |
| G81 | Simple drill: down at feed, rapid up. | `G81 X10 Y10 Z-5 R2 F200` |
| G82 | Drill with a dwell of P seconds at the bottom. | `G82 X10 Y10 Z-5 R2 P0.5 F200` |
| G83 | Peck drill, full retract to R after each Q peck (deep holes). | `G83 X10 Y10 Z-20 R2 Q3 F200` |
| G85 | Bore: down and up at feed. | `G85 X10 Y10 Z-8 R2 F150` |
| G86 | Bore, stop spindle at bottom, rapid up. | `G86 X10 Y10 Z-8 R2 F150` |
| G89 | Bore with dwell, up at feed. | `G89 X10 Y10 Z-8 R2 P0.5 F150` |
| G80 | Cancel the canned cycle. | `G80` |
| G98 | After each hole, go back to the start Z (higher of start and R). | `G98` |
| G99 | After each hole, go back to R only. | `G99` |

Not for this machine: `G74` and `G84` (tapping need a reversing spindle
synchronised to Z), `G76` (lathe threading), `G87` and `G88` (back boring
and manual-retract boring). The spindle here turns one way only (M4 is not
wired) and has no encoder.

Example, three holes:

```
G0 Z10
G98 G81 X10 Y10 Z-5 R2 F200
X30
X50
G80
```

### Probing

These moves stop when the probe (or the tool length sensor) touches. They
are what the Probe page and the TLS routine use. Use them by hand only if
you know what you are doing, at a slow feed, with the probe in the
spindle and the spindle **off**.

| Code | What it does | Example |
|---|---|---|
| G38.2 | Move toward the part, stop on contact. Error if no contact. | `G38.2 Z-20 F100` |
| G38.3 | Same, but no error if no contact. | `G38.3 Z-20 F100` |
| G38.4 | Move away, stop when contact is lost. Error if it never is. | `G38.4 Z5 F50` |
| G38.5 | Same as G38.4, no error. | `G38.5 Z5 F50` |

The touch position is stored in parameters #5061 – #5069 (X Y Z = #5061,
#5062, #5063).

## M-codes

### Program flow

| Code | What it does | Example |
|---|---|---|
| M0 | Pause the program. Press Cycle Start / Continue to go on. | `M0` |
| M1 | Optional pause: only when Optional Stop is on. | `M1` |
| M2 | End of program. | `M2` |
| M30 | End of program (same as M2 in LinuxCNC). | `M30` |
| M60 | Pallet change pause. No pallet changer here: acts like M0. | `M60` |

M2 and M30 reset some modes (back to G54, G17, G90, G94, G40, feed and
spindle overrides on, spindle and coolant off) and clear G92 (like
G92.2). They do **not** cancel the tool length offset (G43).

### Spindle

| Code | What it does | Example |
|---|---|---|
| M3 | Spindle on, clockwise, at speed S. | `S18000 M3` |
| M4 | Spindle on, counter-clockwise. **Not wired on this machine**: the spindle stays off. | — |
| M5 | Spindle stop. | `M5` |
| M19 | Orient the spindle. Needs an encoder: **not on this machine**. | — |

The spindle's top speed is 24 000 RPM (10 V on its speed output). The
spindle has no "at speed" signal, so the program does not wait for it to
ramp up: add a dwell after M3, for example `G4 P5`.

### Tool change

| Code | What it does | Example |
|---|---|---|
| T | Select the next tool. Nothing moves yet. | `T3` |
| M6 | Change to the selected tool. On Lyemna, this is the ATC or manual change (see "Lyemna specifics"). | `T3 M6` |
| M61 | Tell the machine which tool is in the spindle, without moving. | `M61 Q3` |

Write `T3 M6` then `G43 H3` on the next line.

### Coolant

| Code | What it does | Example |
|---|---|---|
| M7 | Mist coolant on (wired to the mist valve). | `M7` |
| M8 | Flood coolant on. Not wired on this machine. | `M8` |
| M9 | All coolant off. | `M9` |

### Overrides

| Code | What it does | Example |
|---|---|---|
| M48 | Enable the feed and speed override knobs. | `M48` |
| M49 | Disable them (program runs at the programmed values). | `M49` |
| M50 | Feed override on (P1) or off (P0). | `M50 P0` |
| M51 | Spindle speed override on (P1) or off (P0). | `M51 P1` |
| M52 | Adaptive feed. Not set up on this machine. | — |
| M53 | Feed stop input. Not set up on this machine. | — |

### Digital and analog I/O

| Code | What it does | Example |
|---|---|---|
| M62 | Turn output P on, at the start of the next move. | `M62 P4` |
| M63 | Turn output P off, at the start of the next move. | `M63 P4` |
| M64 | Turn output P on now (after the moves before it). | `M64 P3` |
| M65 | Turn output P off now. | `M65 P3` |
| M66 | Read or wait for an input (P digital, E analog; L wait mode, Q timeout). | `M66 P0 L3 Q5` |
| M67 | Set analog output E, synchronised with the next move. | `M67 E0 Q2.5` |
| M68 | Set analog output E now. | `M68 E0 Q2.5` |

Outputs 2, 3 and 4 are used by the tool changer (see below). Do not switch
them by hand unless you know why.

### Modal state

| Code | What it does | Example |
|---|---|---|
| M70 | Save the current modes (units, distance mode, feed...). | `M70` |
| M71 | Forget the saved modes. | `M71` |
| M72 | Restore the saved modes. | `M72` |
| M73 | Save the modes and restore them automatically when this subroutine returns. | `M73` |

### User M-codes

M100 to M199 run a program file of the same name (for example `M101`)
from the user M-code folder, with P and Q as values. **None are set up on
this machine.**

## Other words

| Word | What it does | Example |
|---|---|---|
| F | Feed rate in mm/min (in G94). Modal. | `F1200` |
| S | Spindle speed in RPM. Modal. | `S16000` |
| T | Tool to prepare. The change happens at M6. | `T5` |

### Parameters (variables)

Values can be stored in parameters and used in expressions inside square
brackets.

| Form | Meaning | Example |
|---|---|---|
| `#1` – `#5000` | Numbered parameters. | `#1 = 10` |
| `#<name>` | Named parameter, local to the subroutine. | `#<depth> = -3` |
| `#<_name>` | Global named parameter. | `#<_safe_z> = 20` |
| `[ ]` | Expression. | `G1 Z[#<depth> / 2]` |
| `#5220` | Active work offset number (1 = G54). | — |
| `#5400` | Tool in the spindle. | — |
| `#5061`–`#5063` | Last probe touch X Y Z. | — |

### O-codes (subroutines and loops)

O-codes add subroutines, conditions and loops. Short examples:

```
o100 sub
  G1 Z#1 F300
o100 endsub

o100 call [-2]          (call it with #1 = -2)

#<pass> = 1
o200 while [#<pass> LE 3]
  G1 Z[-1 * #<pass>]
  #<pass> = [#<pass> + 1]
o200 endwhile

o300 if [#5400 EQ 0]
  (abort, No tool in the spindle)
o300 endif
```

`o<name> call` runs the file `name.ngc` from the subroutine folder.

### Messages

| Comment | What it does | Example |
|---|---|---|
| `(MSG, text)` | Shows the text on the screen. | `(MSG, Check the clamps)` |
| `(DEBUG, text)` | Shows the text with parameter values. | `(DEBUG, depth is #<depth>)` |
| `(PRINT, text)` | Prints to the terminal (not on screen). | `(PRINT, pass #<pass>)` |
| `(abort, text)` | Stops the program with this error. | `(abort, Bad depth)` |

Pair `(MSG, ...)` with `M0` to ask the operator to do something before the
program goes on.

## Lyemna specifics

These codes and routines are set up in the machine's ini file
(`[RS274NGC] REMAP`) and the `subroutines/` folder.

### M6: tool change

On Lyemna, `M6` runs the tool change routine (`lyemna_m6.ngc`). Its
behaviour depends on **Settings > ATC**:

- **Automatic (ATC)**: a tool that has a rack pocket (its pocket P in the
  tool table is between 1 and the number of pockets) is put back or taken
  from the rack. The machine moves by itself.
- **Manual**, or a tool with no rack pocket (for example the probe): the
  machine goes to the change position and pauses. The screen shows which
  tool to take out and which to put in. Press **Continue / Cycle Start**
  when done.

What M6 does, in order:

1. Stops the spindle (`M5`) and coolant (`M9`), and waits for the spindle
   to slow down if set.
2. Turns off the tool length offset and lifts Z to the safe height in
   machine coordinates.
3. Opens the rack if needed, puts the old tool back, picks the new tool,
   closes the rack. Or pauses for a change by hand.
4. If **Settings > TLS > Measure after tool change** is on, measures the
   new tool on the tool length sensor and turns on its length (`G43`).
5. Puts back the program's units, distance mode and feed.

The spindle is **not** turned back on: your program must give `M3` again.
`T` must come before `M6` (or on the same line), or M6 stops with "no tool
selected". See the Tools page help for the ATC page and tool pockets.

### M26 and M23: rack out and in

| Code | What it does | Example |
|---|---|---|
| M26 | Open the rack (move it out). Same as the **Rack** button. | `M26` |
| M23 | Close the rack (move it back in). | `M23` |

Both use the rack output and wait time from Settings > ATC > Rack. They do
nothing when "Rack moves out" is off. Make sure the spindle is clear of
the rack before you use them.

### Digital outputs used by the tool changer

Default numbers (change them in Settings > ATC > Outputs):

| Output | Used for | Switched by |
|---|---|---|
| P2 | Drawbar unclamp valve (on = tool released) | Tool change routine (M64/M65) |
| P3 | Rack move valve (on = rack out) | M26 / M23, tool change (M64/M65) |
| P4 | Dedust air blast while picking a tool | Tool change (M62/M63) |

**Never turn on P2 (`M64 P2`) with a tool in the spindle unless you are
holding it**: the tool will drop. Use the spindle's own Unclamp button for
a change by hand.

### Tool length sensor (TLS)

The TLS routine (`lyemna_tls.ngc`) measures the tool in the spindle,
writes its length to the tool table and turns on `G43`. It is run by the
TLS button, by M6 (when "Measure after tool change" is on), and you can
call it from MDI or a program:

| Call | What it does |
|---|---|
| `o<lyemna_tls> call [0]` | Measure the tool in the spindle. The sensor must be calibrated (Settings > TLS). |
| `o<lyemna_tls> call [1] [length]` | Calibrate the sensor with a tool of known length. Normally done from Settings > TLS. |

It turns the spindle and coolant off, moves to the sensor in machine
coordinates, touches it twice (fast, then slow) and goes back up to the
safe height. It stops with a message if no tool is loaded, the sensor is
not calibrated, or the length is out of range.

### Probe routines

The `lyemna_probe_*` routines (Z surface, edge, inside and outside corner,
inside and outside center) are **used by the Probe page**. The page fills
in their many settings for you; do not call them by hand.

One exception: `o<pendant_probe_z> call` touches the top surface and sets
Z zero in the active work offset, with the settings saved on the Probe
page. It is what the pendant's **Probe Z** button runs. The probe must be
in the spindle, over the surface, within the search distance.

### Pendant commands

The MPG pendant sends these MDI commands (set in the ini file,
`[HALUI] MDI_COMMAND`):

| Pendant button | Command |
|---|---|
| Probe Z | `o<pendant_probe_z> call` |
| Zero X | `G10 L20 P0 X0` |
| Zero Y | `G10 L20 P0 Y0` |
| Zero Z | `G10 L20 P0 Z0` |
| Zero all | `G10 L20 P0 X0 Y0 Z0` |
| Go X0 | `G90 G0 X0` |
| Go Y0 | `G90 G0 Y0` |
| Go Z0 | `G90 G0 Z0` |
| Go XYZ0 | `G90 G53 G0 Z<home Z>` (only when below it), `G90 G54 G0 X0 Y0`, `G90 G54 G0 Z0` |
| Go Home | `G90 G53 G0 Z<home Z>`, then `G90 G53 G0 X<home X> Y<home Y>` |
| G30 › Go | `G90 G53 G0 Z#5183`, then `G90 G30` |
| G30 › Set G30 Here | `G30.1` |

The Go commands are rapid moves. Go X0, Y0 and Z0 move one axis: lift Z
first so the tool does not cross the part or a clamp. Go XYZ0, Go Home
and G30 move Z first by themselves. G54 stands for the active workspace.

### Other settings that change G-code behaviour

- **Work offsets are kept** in the parameter file (`lyemna_machine.var` on
  the machine, `lyemna_sim.var` in the simulator), so the two never mix.
- **Startup G-code** (Help → Startup G-code, see [Help](help.md)): setup
  lines the controller sends each time the machine is switched on and
  homed, for example `G21 G17 G90 G40 G49 G80 G94 G54`. Empty by default:
  the machine then starts in LinuxCNC's defaults (G54, G17, G90, G94, G40,
  G21 because the machine is metric). Either way, start every program
  with your own preamble.
- **Gantry**: Y has two motors that move together. You program only X, Y
  and Z.
- **Zones**: when a program is loaded the controller checks its moves
  against the Zones you set up, and refuses Play if a move enters one. MDI
  moves are checked too. G28/G30 moves, subroutine calls and pendant jogs
  are not checked.

## Safety and good practice

This software moves a real machine. The UI is not a safety device: the
**E-stop is hard-wired**. Keep it within reach whenever the machine runs.

- **Start with a safe preamble** so old modes from a previous program or
  MDI command cannot surprise you:
  `G21 G17 G90 G40 G49 G80 G94 G54` (millimetres, XY plane, absolute,
  no cutter compensation, no tool length offset, no canned cycle, mm/min,
  first work offset).
- **Lift before you travel.** Use `G53 G0 Z0` (top of Z travel in
  machine coordinates) before a long rapid, before a tool change and at
  the end of a program.
- **Change tools with `T.. M6`, then `G43 H..`.** Turn the spindle on
  again after the change, and wait for it to reach speed (`G4 P5`).
- **Check the work offset.** Make sure the right one (G54...) is active
  and that its zero is where you expect it. Re-probe after you move the
  part.
- **Check the program before you run it.** Look at the toolpath on the
  Program page and in the 3D view: no red Zone alarm, the path fits on the
  stock, Z goes below zero only where it should.
- **Feed in first.** Run the first part with the feed override low and
  your hand near Pause or the E-stop.
- **End cleanly**: `M5`, `M9`, lift Z, then `M30`.

### Example program

A small engraving job with one tool change, in the same spirit as the
`nc_files/lyemna.nc` sample:

```
(Lyemna example - engrave a 40 x 20 mm frame, then drill 2 holes)
(Work zero: front-left corner of the stock, Z0 on top)

G21 G17 G90 G40 G49 G80 G94 G54   ; safe preamble
G64 P0.02                         ; blend corners within 0.02 mm

T1 M6                             ; 3 mm flat end mill
G43 H1                            ; turn on its length offset
G53 G0 Z0                         ; lift to the top of Z
G0 X0 Y0                          ; over the work zero
S18000 M3                         ; spindle on
G4 P5                             ; no at-speed signal: wait for ramp up

(Frame, 1 mm deep)
G0 Z5
G1 Z-1 F300                       ; plunge slowly
G1 X40 F800
G1 Y20
G1 X0
G1 Y0
G0 Z5

(Tool change)
M5
G53 G0 Z0
T2 M6                             ; 3 mm drill
G43 H2
S12000 M3
G4 P5

(Two holes, peck drilling)
G0 X10 Y10
G0 Z5
G98 G83 X10 Y10 Z-6 R2 Q2 F200
X30
G80

(End)
M5
M9
G53 G0 Z0
G0 X0 Y0
M30
```
