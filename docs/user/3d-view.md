# 3D view

## Grid

The grid in the 3D view is drawn on your **work zero** (the active G54...
G59 workspace), not on the machine's zero:

- The bright lines cross at the work zero, and the numbers along them read
  work coordinates (X and Y from that zero).
- The grid lies at the work **Z** zero. When you touch off Z (Zero Z on the
  Machine page, or a probe or tool length measurement that sets Z), the
  grid moves to the new Z zero, so the top of your stock and the grid stay
  level.
- The workspace tag (G54, G55...) stands on the work zero too, on the
  grid, so it moves with it.
- Switching workspace moves the grid and the tag to that workspace's zero.
- The tool in the 3D view is drawn at its tip, with its measured length
  taken into account. Right after Zero Z, the tool tip sits on the grid.

## Path colours

The program's path has one colour per kind of move: feed, rapid,
plunge, moves already run, the selected line, moves out of travel or in
a zone, and the traces of a tool change, the tool length sensor and
jogs. The legend in the 3D view shows them.

When a rapid goes back up over a plunge (the retract at the end of a
closed shape), it is drawn only above the plunge, so each colour stays
readable.

When a program changes tools, each tool's cutting moves take the colour
of its rack slot instead of the feed colour (see
[ATC](atc.md#the-programs-tools-in-the-rack)).

To change them, open **Settings → 3D View → Colors**. **Moves** is on the
left, and **Slots** (one colour per rack slot) is on the right. By
default the slots use the colours of the groups on the HAL page, a
little softer: blue, green, yellow, orange, purple, pink, teal and grey.

1. Tap a colour and pick a new one.
2. **Default** next to it puts that one colour back, and **Reset to
   Defaults** puts back all of them. (**Reset to Default** under the
   list of Settings pages resets every tab of the 3D View page.)
3. Tap **Save**. The screen is redrawn with the new colours. If a
   program is running, this waits until it stops.

Each theme keeps its own colours: colours set while the Blue theme is on
don't change the White theme.

## Camera speed and smooth motion

Settings › 3D View › **Camera** sets how the 3D views move when you
drag them or turn the mouse wheel: the machine's 3D view, ncCam's and the
Design view alike.

| Setting | What it does |
|---|---|
| Orbit Speed, Pan Speed, Zoom Speed | 25 % to 300 % (default 100 %). Higher turns, moves or zooms the view further for the same drag or wheel step. |
| Smooth Camera | On (default): after a quick drag the view glides on and slows down, and a wheel zoom slides in instead of jumping. Off: the view stops as soon as your finger or the mouse stops. |
| Glide After Release | How long the view keeps gliding, 0 % to 100 % (default 40 %). 0 % stops at once (the wheel zoom still slides in). |

The view glides only if your finger or the mouse was still moving when
you let go: stop, then let go, and the view stays put. Touch the view,
or tap a view button (Top, Fit...), to stop a glide.

The settings apply when you tap **Save**, with no restart.
**Reset to Defaults** on the tab puts the defaults back (saved at Save).

## View buttons

The buttons at the top of the 3D view turn it to **Top**, **Front**,
**Side** or **Perspective**, and fit the program in view. The buttons on
the left choose what a drag does: **Orbit**, **Pan** or **Zoom**.

**Double-tap Perspective** to see the whole machine: the view turns to
Perspective and shows the machine's full travel, with the program in it.

## Panel colour

To make the view buttons (Top, Front...) and the Orbit / Pan / Zoom
buttons stand out over the 3D view (white on the dark themes, dark on
the White theme), pick a colour in
**Settings › Theme › 3D View Panels** (see [Theme](theme.md)).

## Smooth lines

Settings › 3D View › **Smooth Lines** smooths the edges of the lines in
the 3D views (the program's path, the grid, the stock), so they don't
look like small steps of pixels:

| Choice | Use it for |
|---|---|
| On (smooth) (default) | The best-looking picture. |
| Off (fastest) | If turning the view feels slow on your screen. |

It is applied when you tap **Save**.

While you turn, move or zoom the view, the lines are drawn without
smoothing so the view follows your hand better. They become smooth again
as soon as the view stops.

## ncCam simulation detail

Settings › 3D View › **ncCam Simulation Detail** sets how fine the
orange stock is when ncCam plays a program:

| Choice | Use it for |
|---|---|
| Fast | Big parts, or the quickest playback. |
| Normal (default) | Most parts. |
| Fine | Small details: engraving, V-bit walls, small holes. Slower. |
| Finest | The closest look. The slowest, especially on the Raspberry Pi. |

It changes only the picture: the checks ("No fast moves through the
material", …) give the same results whatever you choose.
