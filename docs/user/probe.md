# Probe and tool length sensor

Tap **Probe** in the sidebar. The page runs probing routines with the 3D
touch probe: it finds an edge, a corner, the top of the part, or the
centre of a pocket or a boss, and can set the work zero there. The tool
length sensor (TLS), which measures how long each tool is, is at the end
of this chapter.

![The Probe page](images/probe-page.png)

## Before you probe

- The machine is on and homed, and nothing else is running.
- The probe is in the spindle. The probe is a tool of its own in the tool
  table (usually **T99**). The header shows "Probe T99: in spindle" or
  "not loaded". Tap **Load Probe** to load it (with the tool changer, or
  by hand).
- The header also shows the probe input: **Input: clear**, or **Input:
  TRIGGERED** when the stylus is touched. Touch the stylus with your
  finger to check that it changes. A probe that reads TRIGGERED while
  nothing touches it is refused: check its cable or battery.
- The **Probe** badge in the top bar shows the same (see
  [Top bar](top-bar.md)).

The header has two rows: the probe's state (tool and input) on top,
then **Load Probe**, **Zero X/Y**, **Zero Z** and **Settings**.

## Zero X/Y and Zero Z

Two switches in the header decide what a routine does with what it
measures:

- **Zero X/Y** on: the measured X and Y become zero in the active
  workspace.
- **Zero Z** on: the measured top Z becomes zero in the active workspace.
- Both off: the routine only measures. The results show at the bottom,
  and the work zero doesn't change.

Pick the workspace (G54...) in the 3D view first.

## Running a routine

1. Jog the probe to the start position the routine needs (see the tables
   below; the button's tooltip says it too).
2. Tap the routine's button.
3. A window repeats where the probe must be and what will be set to zero.
   Tap **Start**.
4. The spindle stops, the probe touches the part twice (fast, then slow
   for accuracy) and comes back.
5. The **Result** box at the bottom shows the measured values (X, Y, Z,
   Width X, Width Y, Diameter) and a status line. **Stop** stops the
   routine.

If the probe touches something it shouldn't, or finds nothing within the
search distance, the routine stops and the status line says why.

## Edges & Corners tab

The buttons are laid out as seen from above: back at the top, front at
the bottom.

**Outside corners, edges and top**

| Button | Start position | Measures |
|---|---|---|
| **Left edge**, **Right edge**, **Front edge**, **Back edge** | Beside the part, lowered to measuring depth, within the search distance of the edge. | X (left/right) or Y (front/back) of the edge. |
| **Top surface Z** (centre) | Over the surface, within the search distance above it. | Z of the top. |
| **Front left**, **Front right**, **Back left**, **Back right** (corners) | Over the part, about the XY clearance in from both edges of the corner, within the search distance above the top. | X, Y and Z of the corner. |

**Inside corners**

| Button | Start position | Measures |
|---|---|---|
| **Front left**, **Front right**, **Back left**, **Back right** | In the pocket near the corner, already lowered to measuring depth, within the search distance of both walls. | X and Y of the corner. |

## Centers tab

Type the approximate **Feature X size** and **Feature Y size** first
(the pocket's, slot's, boss' or web's size). The routine uses them to
know how far to go.

**Inside (pocket, bore, slot)**

| Button | Start position | Measures |
|---|---|---|
| **Pocket / bore** | Near the centre of the pocket, lowered to measuring depth. | Centre X and Y, Width X, Width Y, Diameter. |
| **Slot X** | Near the middle of the slot, lowered to measuring depth. | Centre X and Width X. |
| **Slot Y** | Near the middle of the slot, lowered to measuring depth. | Centre Y and Width Y. |

**Outside (boss, web)**

| Button | Start position | Measures |
|---|---|---|
| **Boss** | Over the centre of the boss, within the search distance above its top. | Centre X and Y, top Z, Width X, Width Y, Diameter. |
| **Web X** | Over the middle of the web, within the search distance above its top. | Centre X, top Z, Width X. |
| **Web Y** | Over the middle of the web, within the search distance above its top. | Centre Y, top Z, Width Y. |

## Calibrate tab

The probe triggers a little before its ball really touches, so it acts
smaller than its tip diameter. Calibration measures by how much, in a
ring gauge of known size.

1. Type the **Ring gauge diameter** (the exact inside diameter of the
   ring).
2. Clamp the ring, and lower the probe into it near the centre.
3. Tap **Calibrate tip** and **Start**.
4. The controller shows the measured **Probe calibration offset**. Tap
   **Use** to keep it, or **Discard**.

The page shows the tip diameter and the effective diameter it probes
with. Calibrate again after you change the stylus or the probing feeds.

## Settings → Probe

Tap **Settings** on the Probe page (or Settings in the sidebar, then
**Probe**). Tap a value to change it, then **Save**.

| Setting | What it is |
|---|---|
| **Tip diameter** | Ball diameter of the stylus, as made. |
| **Search distance** | Farthest a probing move travels looking for contact. |
| **Latch distance** | Back-off after the fast touch, before the slow one. |
| **Fast feed** | First touch, finding the part. |
| **Slow feed** | Second, measuring touch. Slower is more accurate. |
| **Travel feed** | Moves between touches. They stop on any unexpected contact. |
| **XY clearance** | How far outside an edge the side touches start. |
| **Z clearance** | Height above the top for moves over the part. |
| **Probe depth** | How far below the top the side touches are made. |

The calibration offset is on the Probe page's **Calibrate** tab. These
settings are also used by the pendant's Probe Z.

## Tool length sensor (TLS)

The tool length sensor is a button on the table. The machine lowers the
tool onto it and works out the tool's length from where it trips. The
length is written into the tool table, so the program cuts at the right
depth with every tool (with G43 active, as after a tool change).

### Measure a tool

1. Put the tool in the spindle.
2. Tap **TLS** in the **Main** panel at the bottom.
3. Confirm. The spindle and coolant stop, the machine moves over the
   sensor, touches it twice and comes back.
4. The **Output** tab of the Machine page shows the length, for example
   "TLS: T3 measured 52.1234 mm."

If **Measure after tool change** is on (Settings → TLS), every tool
change measures the new tool by itself.

The sensor must be calibrated first. Until it is, **TLS** only shows a
message that says how.

### Settings → TLS and calibration

Open **Settings → TLS**. Positions are machine coordinates.

1. Jog the spindle over the centre of the sensor and tap **Teach
   position** (the machine must be homed). Or type **Sensor X** and
   **Sensor Y**.
2. Set **Safe Z** (height for moves to and from the sensor) and **Start
   Z** (where the search down starts). Start Z must be high enough above
   the sensor for your **Longest tool**.
3. Tap **Save**.
4. Put a tool whose length you know exactly in the spindle (the gauge
   line, at the spindle nose, to the tip). Tap **Calibrate…**, type its
   length and confirm. The machine touches the sensor and sets the
   **Sensor reference Z**.
5. The top of the page then says "Calibrated", with the reference Z.

The **Search** group sets the **Search distance**, **Latch distance**,
**Fast feed**, **Slow feed** and **Longest tool** (a longer measurement
is refused). **Measure after tool change** needs a calibrated sensor.

To keep jogs and programs off the sensor, add a TLS zone and tap **Fit
to the tool length sensor** (see [Zones](zones.md)).
