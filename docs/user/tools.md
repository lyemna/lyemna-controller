# Tools: tool table and tool library

Tap **Tools** in the sidebar. The page has two tabs:

- **Tool Table**: the tools the machine knows, by number (T1, T2, ...),
  with their pocket, diameter and length.
- **Library**: the **bits** (end mills, V-bits, drills, probes, ...) and
  **tool holders** you own, with their real sizes.

You give each tool of the table a bit and a holder from the library. The
3D view then draws the tool in the spindle as it really is: the bit's
shape (ball, flat, V point, drill point), its shank and the holder. ncCam
also knows the bit's type, flutes and flute length.

![The Tools page, Tool Table tab](images/tools-page.png)

The bit and holder change only the picture and ncCam's choices. The
machine still uses the tool table's **diameter** and **length** (measured
with the tool length sensor or set by touching off).

## Tool Table tab

The **Bit / Holder** column shows each tool's bit (with its icon) and
holder. "Default" means the tool has no bit of its own: it is drawn with
the default bit at the tool's own diameter (see Settings below).

To set a tool's bit and holder:

1. Tap the tool's row, then **Bit & Holder…** (or double-tap the Bit /
   Holder cell).
2. Pick the **Bit** and the **Holder**. "Default" uses the default.
3. **Stickout** is how much of the bit comes out under the holder. Untick
   **Default** and tap the value to type your own.
4. Keep **Set the tool's diameter and name to the bit's** ticked to copy
   the bit's diameter and name into the table.
5. Tap **Save**. The picture on the right shows the result as you change it.

The bit and holder are saved at once. A diameter or name copied into the
table is a table change like any other: tap the table's **Save** to write
it.

### Buttons

The buttons above the table are in two rows:

- **Add** (+), **Remove** (bin) and **Rename** (pencil): the everyday
  edits, with **Save** (disk) at the right end;
- then **Bit & Holder…**, the rack button, **Load**, **Store**,
  **Unload** and **Revert**.

To see which tool table file the page edits, hold your finger (or the
mouse) on the **Tool Table** title.

### Unsaved changes

Changes to the tool table (add, remove, rename, sizes, pockets) stay on
this page until you tap **Save**; the machine doesn't use them before.
If you go to another page, open Settings or close the controller with
unsaved changes, a window says "Please save the table or cancel the
modifications":

- **Save** writes the table, then goes to the page you picked.
- **Cancel modifications** drops the changes (like **Revert**), then
  goes.
- **Back** stays on the Tool Table with your changes.

Switching to the **Library** tab keeps your changes without asking.

## Library tab

![The Tools page, Library tab](images/tool-library.png)

- The buttons at the top show **All**, one kind (**Milling**, **Hole
  making**, **Cutting**, **Probe**) or the **Holders**.
- Type in the search field to find a bit by name, vendor, product id or
  size (for example `6` or `Ø6`).
- Tap a row to see the bit or holder drawn on the right, with its details
  and the tools that use it.

The buttons are in two rows: **New…** (+), **Edit…** (pencil) and
**Delete** (bin), with **Import…** at the right end; then **Duplicate**,
**Set as Default** and **Add to Tool Table**.

| Button | What it does |
|---|---|
| **New…** | Pick a bit type (or Holder), then fill in its sizes. |
| **Edit…** | Change the selected bit or holder (or double-tap it). |
| **Duplicate** | Make a copy, for a similar bit. |
| **Delete** | Remove it. Tools that used it go back to the default. |
| **Set as Default** | Use it for every tool that has none of its own. |
| **Add to Tool Table** | Add a new tool with this bit, its diameter and name. Then tap **Save** on the Tool Table tab. |
| **Import…** | Add the bits and holders of a Fusion 360 tool library. |

### A bit's sizes

All sizes are in millimetres. The drawing follows every change.

- **Diameter**: the cutting diameter. For a V-bit, the widest part of the
  V. For a probe, the ball.
- **Flutes**: the number of cutting edges.
- **Flute length**: the length that cuts (for a probe, the stylus).
- **Shoulder length**: from the tip to where the shank starts.
- **Shank diameter**: the part held in the collet.
- **Overall length**: from the tip to the end of the shank.
- Only for some types: **Corner radius** (bull nose), **Tip angle** (90°
  V-bit, 118° drill), **Tip diameter** (the flat at a V-bit's point).

The name follows the sizes (for example "Ø6 2F flat end mill") until you
type your own. Clear the name to make it follow the sizes again.

### A holder's shape

A holder is a stack of **segments** from its bottom face (where the bit
comes out) to the top. Each segment has a **height**, a **lower
diameter** and an **upper diameter**. A collet nut is two segments: a
short chamfer, then the nut. **Add Segment** adds one on top, and ✕
removes one.

### Built-in library

A new machine starts with common metric bits (flat and ball end mills,
a bull nose, V-bits, a surfacing bit, drills, a spot drill, a probe) and
holders (ER11 to ER32 collet nuts, ISO20, ISO30 and BT30 holders). Their
sizes are typical values, not a maker's data. Check them against your
own tools and edit them.

### Import a Fusion 360 library

Tool makers publish their tools as Fusion 360 libraries. You can also
export your own library from Fusion 360 (**Export** in its Tool Library,
as `.json` or `.tools`).

1. Put the file in the **tool_libraries** folder, or on a USB stick.
2. Tap **Import…** and pick the file.
3. The controller says how many bits and holders it found, and what it
   skipped (for example turning tools, which this machine doesn't use).
   Tap **Add**.

Flat, ball, bull nose, chamfer (V-bit), face mills, drills, spot drills,
probes, plasma and laser tools are imported, with their holders. Inch
libraries are converted to millimetres. The imported bits are not added
to the tool table: use **Add to Tool Table** for the ones you use.

## Settings → 3D View → Tools

Settings → 3D View → **Tools** (a tab of the 3D View page) sets the defaults:

- **Default bit**: drawn for a tool with no bit of its own, at that tool's
  diameter. **Plain flat end mill** draws a simple flat end mill.
- **Default holder**, or **No holder**.
- **Default stickout**: how much of the bit comes out under the holder.
- **Tool transparency**: slide it to see through the tool in the 3D view
  and in ncCam, for example to see the path under it. 0 % is solid, 90 %
  is the most, and it starts at 25 %. You see through the outside of
  the tool only: the part of the bit inside the holder is not drawn.
  The default holder is the ER16
  collet nut. To hide the tool completely, use **Show Tool** in the 3D
  view's View menu.

- **Show the holder in the 3D views**: tick it to draw the holder above
  the bit. It is off at first: only the bit is drawn, which leaves more of
  the part in sight.

Tap **Save** at the bottom of the Settings dialog. The transparency and
the holder choice apply at once.
