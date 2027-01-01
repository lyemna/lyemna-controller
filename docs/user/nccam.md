# ncCam: from a STEP file to a program

ncCam turns a 3D part (a **.STEP** or **.STP** file from your CAD) into a
program ready to run on the machine. Tap **ncCam** in the sidebar. The 3D
view on the left shows your part while you work. Its background is lighter
in the middle, so the part stands out.

![The ncCam page](images/nccam-page.png)

ncCam cuts parts **from the top, in one setup**: flat floors and straight
walls (pockets, openings, steps, holes and the outline), and **chamfers**
with a V-bit. Fillets (rounded edges) are left as steps unless you turn on
**Finish sloped faces**.

With the **CAD engine** installed (see [Plugins](plugins.md)),
ncCam opens your STEP file with the CAD kernel: the part is exact, and
parts with free-form (spline) surfaces open too. The part's notes say
"Read with the CAD kernel". Without it, ncCam reads the file
itself, as before.

It takes four steps. The buttons at the top go back to any step you have
already done.

## 1. Model

1. Tap **Open STEP File…** and pick your file. The left side is the
   **step_files** folder (your parts; five examples come with the
   controller), the right side a USB stick. A part opened from the stick is
   copied into step_files first. Programs stay in nc_files.
2. **Which side faces up?** Tap the side of the part that will be on top
   on the machine (Top, Bottom, Front, Back, Left or Right), or tap a flat
   face of the part in the 3D view. **Turn 90°** turns the part on the
   table.
3. **Found in this part** lists what ncCam will cut: pockets (green),
   holes (blue) and the outline (purple). The same colours show on the
   part.

A yellow note tells you about faces ncCam can't cut exactly:

- sloped or curved faces (chamfers, fillets), shown in yellow on the part;
- faces that look down. A cut from the top can't reach them. Try another
  side up.

No STEP file? **Design a Part…** opens the **Design** section, to draw one on the controller (plates with pockets, holes, slots and an outline): see [Design a part](part-designer.md).

If the file can't be read, a message says why. For example, ncCam doesn't
read free-form (spline) surfaces.

## 2. Stock & Zero

- **Material**: tap what you cut. It sets the speeds, feeds and the depth
  of each pass.
- **Size the stock to the part**: on, the stock is the part plus 2 mm on
  each side and 1 mm on top. Off, type your stock's size; it can't be
  smaller than the part. The part sits in the middle of the stock, on the
  bed.
- **Tabs** hold the part in the stock until you cut it free. Set how many,
  how wide and how tall.
- **Where is zero?** Tap one of the 9 points (corners, edge centres,
  centre), here or on the stock in the 3D view, then **Z0 on top of the
  stock** or **Z0 on the bed**. The arrows in the 3D view show X, Y and Z.
  You set this same zero on the machine (G54) before you run the program.

## 3. Operations

One row per operation, in the order the machine runs them:

| Operation | What it does |
|---|---|
| Flatten the top | Only when the stock is taller than the part. |
| Cut pockets, openings, steps | Clears each area from the inside out, ramping in. |
| Cut holes | A drill of the hole's size, or an end mill that spirals down. |
| Finish sloped faces (3D) | Off by default. Passes that follow fillets and other curved faces. A ball end mill is best. |
| Cut chamfers | A V-bit along the foot of each chamfer, so the bit's cone cuts the chamfer's slope exactly. One row per angle. |
| Cut out the part | Around the outline, 0.3 mm into the spoilboard, over the tabs. |

### Chamfers

ncCam finds the chamfers in the part: a sloped edge of one angle, on the
outline, round a hole (a countersink) or round a pocket. It lists them on
the Model step, for example "Chamfer 2 mm × 45°, 121 mm long (V-bit 90°)".

A chamfer is cut with a **V-bit whose angle matches it**:

| Chamfer | V-bit |
|---|---|
| 45° | 90° |
| 30° from the side (60° from the top) | 60° |

- ncCam picks the smallest V-bit of that angle in the tool table whose
  cone is taller than the chamfer.
- No V-bit of that angle: the row says "no 90° V-bit in the tool table"
  and is off. The chamfer is then left as steps.
- A tall chamfer is cut in several passes, up to 2 mm deep each.
- The chamfers are cut before the cut-out, while the part is still held
  all round.
- If the bit would touch the part anywhere else (a wall too close to the
  chamfer), ncCam skips that chamfer and says why.

On each row:

- the **tool**: ncCam picks one from the tool table; tap to change it;
- **On / Off**: skip an operation;
- under the name: the spindle speed, the feed and the depth of each pass.

**Finish**:

- **Fast**: wider passes, no finishing pass.
- **Balanced**: leaves 0.2 mm on the walls, then a clean finishing pass.
- **Smooth**: narrower passes, then a finishing pass.

Tap **Make toolpaths**. This takes a few seconds.

### Tell ncCam about your tools

ncCam reads the tool table (**Tools** page): the number, the diameter and
the name. The easiest way is to give each tool its **bit** (Tools page,
**Bit & Holder…**, see [Tools](tools.md)): ncCam then knows its type, flutes and
flute length. A probe, a spot drill or a plasma torch set as a tool's bit
is not offered.

For a tool with no bit set, ncCam reads its name. Put these words in it:

- `ball` for a ball end mill, `drill` for a drill, `v-bit` and its angle
  for a V-bit, like `V-bit 90°` or `V90` (V-bits only cut chamfers);
- the flutes, like `2F` or `single flute` (2 if not given);
- the cutting length, like `CL22` for 22 mm. ncCam then never cuts deeper
  in one pass and checks the depth.

Example: `T3 1/4" compression 2F CL22`.

A tool with no diameter is not offered.

## 4. Preview & Load

- **Run time**, number of **tools** and **tool changes**.
- **Play** moves the tool over your part in the 3D view, in the order it
  cuts. **Slow**, **Normal**, **Fast** set the speed, **End** jumps to the
  end, and tapping the coloured bar jumps there (one colour per
  operation). **Toolpaths** adds the paths.
  **Stock** (on at first) shows the material still to cut in orange, over
  your part. As the program plays, the orange is cut away and your part
  appears, with its pockets (green) and holes (blue).

  Orange left at the end is material the program doesn't remove:
  - the tabs;
  - the inside corners a round tool can't reach;
  - a thin band on rounded edges when **Finish sloped faces** is off,
    and on chamfers with no V-bit.

  While the program plays, the orange is drawn quickly, in small steps.
  When you pause, or at the end, it is drawn smooth. For finer detail
  (small engravings, V-bit walls), choose **Fine** or **Finest** in
  Settings › 3D View › **ncCam Simulation Detail**: the playback is then
  slower, more so on the Raspberry Pi.

  Turn **Stock** off to see only the part.
- **Checked** lists what ncCam verified:
  - no fast move goes through the material;
  - the part is never cut deeper than the model;
  - the stock fits inside the machine's travel;
  - no tool cuts deeper than its cutting length;
  - the cut-out depth and the tabs;
  - the zero to set on the machine.
  A red **!** is a problem to fix before you run.
- **Save to nc_files** saves the program in `nc_files/ncCam/`, with the name
  in the box.
- **Load into the Machine** saves it and loads it, as Load File would. The
  Program page opens with it. If a check found a problem, ncCam asks first.

## Simulate a G-code program

ncCam can also play **any program** on a block of stock before you run
it: one made by another CAM program, or the one loaded on the machine.

1. On the **Model** step, in **Simulate a G-code program**, tap
   **Simulate the Loaded Program** (the one on the Program page), or
   **Open G-code…** to pick a file in nc_files.
2. **Stock & Zero**: ncCam sizes the stock to the toolpath and guesses
   where the program's zero is on it. The 3D view shows the toolpaths over
   the stock. Turn **Size the stock to the toolpath** off to type your
   own size, and pick where the zero is (the 9 points, Z0 on top or on
   the bed), as on your machine.
3. Tap **Simulate**. The Preview step plays the program: the orange stock
   is cut as the program runs, one colour per tool on the bar. The checks
   say:
   - fast moves that go through the material;
   - how far the tool goes under the stock (into the spoilboard);
   - cuts outside the stock (a stock too small or the zero in the wrong
     place);
   - tools that cut deeper than their cutting length;
   - tools not in the tool table: they are drawn as a 3 mm end mill.
4. **Load into the Machine** loads the program file as it is.

ncCam knows each move's tool from the program's T and M6 words. The moves
before the first M6 use the tool in the spindle.

On the Windows simulation (no LinuxCNC), arcs are drawn as straight lines
and canned cycles and subroutines are not run; the checks say so. On the
controller, the program is read by LinuxCNC's own interpreter.

## Before you run

- Set the work zero on the machine at the point you chose, with the same
  Z (top of the stock or the bed).
- Check that the tools in the program are in the tool table with the right
  lengths.
- Check the clamps are clear of the toolpaths: ncCam doesn't know where
  they are.
- Run the first part with the feed override low and a hand near the
  E-stop.
