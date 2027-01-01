# Zones

Open **Zones** in the sidebar. A zone is an area of the table the tool must
never enter: the vise, the tool length sensor (TLS), the ATC rack, a rotary
axis, clamps, or any other keepout.

![The Zones page with the table map](images/zones-page.png)

While Zones is open, the map of your machine's table replaces the 3D view on
the left. The page on the right has the **Jog** switch and the tool tip
position at the top, the list of zones and the selected zone's settings at
the bottom. **Jog** (off when you open the page) shows the jog section of
the Machine page above them: the same buttons, steps and feed, to bring
the spindle to a zone's corners. It goes back to the Machine page when you
leave Zones.

## What zones do

- **Programs:** when you load a program, or move the work zero, the
  controller checks every move against the zones that are on. A move that
  enters a zone turns red in the 3D view, a **Zone alarm** says where (line
  and position), and **Play is refused** until you move the work zero, fix
  the program or turn the zone off.
- **Jogs:** jogs from the screen buttons and the keyboard arrows stop at a
  zone's edge. A step jog is shortened to end at the edge; a held jog stops
  just before it. Lowering Z onto a zone with a top Z (a vise, a clamp)
  stops at its top.
- **MDI:** a move typed in the MDI tab or the Terminal (G0, G1, G2, G3,
  also with G91, G20, G53 or a work offset) that would go through a zone
  is **not sent**. The MDI log says "refused - see Problems", and Problems
  and the red banner say which zone and where. The Go X0/Y0/Z0 buttons are
  checked the same way. Move around the zone in two moves (for example
  raise Z first), or turn the zone off.
- Every zone is kept a little bigger than you drew it: by the **clearance**
  (5 mm unless you change it) plus half the tool's diameter.

Zones help you avoid mistakes; they are not a safety device. Jogs with the
handwheel (MPG), G28/G30 (go to a stored position) and subroutine calls are
not checked. Keep the E-stop within reach.

## Add a zone

1. Pick the type next to **+ Draw zone**: Vise, TLS, ATC, Rotary, Clamp or
   Keepout.
2. Tap **+ Draw zone**, then drag a rectangle on the map. Or tap **+ Add**
   to place one of the usual size in the middle of the table.
3. Set it exactly in the settings below the list (see next section).

On the map, tap a zone to select it, drag it to move it, or drag one of its
blue corners to resize it. To look closer, zoom with **+** and **−** (top
right), two fingers (pinch) or the mouse wheel; drag on an empty part of the
map to move around (or drag with the middle or right mouse button). **Fit**
shows the whole table again. Corners snap to whole millimetres and to the
edges of the table and of other zones; hold **Shift** for no snapping.

The loaded program's path is drawn on the map too, seen from the top, at
the current work zero. Its moves that go into a zone (with the clearance
and the tool's radius) are **red**, as in the 3D view, so you can see where
it would hit the vise. Tap **Path** (top right) to hide it or show it again.

## Zone settings

- **Name** and **Type** (the type sets its colour and its 3D model).
- **X from / X to, Y from / Y to**: in machine coordinates (the same as the
  Machine row on the Machine page).
- **Corner 1 = spindle / Corner 2 = spindle**: jog the tool tip over a
  corner of the obstacle with the jog section (tap **Jog** to show it),
  then tap. Do the
  same for the opposite corner.
- **Height:**
  - **Full height** (the default): the spindle may not pass over the zone
    at any height. Use it for things that stand tall, like the ATC rack.
  - Otherwise, **Top Z** is the top of the obstacle: the tool may pass
    over it, but not lower. Touch the top of the obstacle with the tool
    tip and tap **Top Z = tool tip**.
- **Fit to the ATC rack** (ATC zones) sizes the zone around every pocket of
  the rack, from Settings → ATC. **Fit to the tool length sensor** (TLS
  zones) centres it on the sensor, from Settings → TLS.
- **On / Off** in the list turns a zone's protection off without deleting
  it (for example to probe near the vise). It shows dashed on the map.
- **3D** in the list shows or hides the zone in the 3D view (view only).
  **View → Show Zones** in the 3D view shows or hides all of them; its
  startup setting is in Settings → 3D View.
- **Grid** in the list shows the zone in the 3D view only as its outline
  flat on the grid, without its box or model (less clutter over the
  program). It changes the view only: the zone still protects when it is
  On.
- **Delete zone** removes it (you are asked first).

### Vise: opening and stock

A Vise zone has its own box under the settings. With an opening, the tool
may go down **between the jaws** (to cut the part you clamped), but not
into the jaws or the vise itself.

- **Vise size**: the three buttons set a standard machine vise, named
  by its jaw width in your machine's unit: **100 mm**, **125 mm**,
  **152 mm** on a millimetre machine, **4"**, **5"**, **6"** on an inch
  machine. **Custom** is lit when your values match none of them. A
  size sets
  its footprint (from the X from / Y from corner, keeping which way it
  lies), its height and its jaws. The zone is as wide as the jaws: the
  base's bolt-down flanges are not part of it (clamp them under their own
  Clamp zones if the tool could reach them). The 5" is the common vise
  with 125 mm wide, 40 mm high jaws (394 mm long, 114 mm high). Change any
  value after it for your own vise; the size then shows **Custom**.
- **Opening**: the gap between the jaws. **Closed** (0) protects the
  whole vise, as before. With an opening, the tool may go down between the
  jaws to the jaw floor, and keeps the clearance (plus the tool radius)
  from both jaws and from the floor. Between the jaws it may also move
  across the vise and out of the gap at either end. An opening narrower
  than that lets nothing through. The vise needs a **Top Z** (the top of its jaws): touch
  the jaw top with the tool and tap **Top Z = tool tip**.
- **Jaw width**: the jaws' size across the vise, which is also the
  zone's width (changing it narrows or widens the zone around its
  middle).
- **Jaw height, Vise height**: from the jaw floor to the jaws' top, and
  from the vise's foot to the jaw top.
- **On the table** (Height row, in place of Full height for a vise, on
  by default): the vise's base stands on the machine base, so its Top Z
  is the table's Z (the lowest Z of the machine's travel) plus the vise
  height, and it follows when you change the vise's size or height.
  Setting a Top Z yourself (typed, or **Top Z = tool tip** after touching
  the jaw top) turns it off, for a vise on a riser plate or a table
  higher than the lowest Z; tap **On the table** to put it back.
- **Parallels**: two bars standing on the jaw floor against the jaws,
  that the stock sits on. **Parallel height** sets how high they are
  (lower than the jaws, so the stock is still clamped; half the jaw height
  when you first turn them on). They show in gold in the 3D view and on
  the map, and the tool keeps the clearance from them.
- **Stock**: a part held in the vise. It fills the opening and sits on
  the parallels (on the jaw floor without them); **Stock width** is its
  size across the jaws ("Jaw width" when 0), **Stock height** its
  thickness. In the 3D view the stock is solid; to see the parallels,
  the jaws and the tool behind it, make it see-through in
  **Settings → 3D View → Global → Vise Stock Transparency** (0 % solid). It shows in orange in the 3D view and on
  the map. **Jogs stop at the stock**: the tool can be jogged down onto
  its top (to touch off Z) but not into it, and not into its sides.
  Programs and MDI are not stopped by it: they are there to cut it.
- **From ncCam**: takes the stock you set in ncCam (Stock step): its size
  along the vise becomes the opening, its size across the stock width,
  its height the stock height, and the stock is turned on.

The 3D view and the map draw the vise to these sizes, the movable jaw
where the opening puts it.

Every change is saved at once. A value that doesn't fit (a name used twice,
"to" smaller than "from", a zone outside the table) is refused and the
reason is shown under the settings.

## 3D models

Each zone shows in the 3D view as an outline in its colour, hatched with
diagonal lines, with its name and top Z ("Full height" when it has none)
written in grey flat on it (turned along a long narrow zone, as on the map), and a model of the fixture inside. The hatch
and text lie on the top of the obstacle; for a full-height zone they lie on
the grid. The text is part of the zone: it gets bigger and smaller with it
when you zoom. The model:

- **Built-in model**: a simple vise, sensor, clamp, rotary axis or tool rack,
  sized to the zone (and to its top Z when it has one). The vise looks like
  a machine vise (blue base and body, rails, movable and fixed jaws,
  handle); it
  lies along the zone's longer side with the handle at the low end. With a
  top Z it is drawn to its own sizes (see Vise: opening and stock). A new
  Vise zone starts at 590 × 152 mm.
- **Load model…**: your own model, in millimetres, as an **STL** or a
  **STEP** (.step / .stp) file, from the Zone Models folder or a USB stick
  (it is copied in). A STEP file is converted once ("Converting…" shows
  under the settings while it works; you can keep jogging); the converted
  model is kept in Zone Models as "name.step.stl". Faces the controller
  can't read (free-form surfaces) are left out. A big, detailed vendor
  model (several MB, with logos and threads) can take many minutes or be
  too detailed: export it as **STL** from your CAD instead (in Fusion:
  right-click the body → Save as Mesh → STL, medium refinement), which
  loads at once, or use the built-in vise. The model is centred on
  the zone and stands on the table.
- **No model**: the outline only.

The model stays visible when the zone is off: the fixture is still there.

## Manual valves and outputs

The page that switches valves and outputs by hand (spindle clamp, tool rack,
dedust air, coolant) moved from the sidebar to **Settings → Machine →
Manual**.
