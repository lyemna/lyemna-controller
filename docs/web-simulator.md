# Web simulator spec (lyemna.com/simulator)

The web simulator lives in the `lyemna-web-app` repo (Windows PC). It must
match this controller in features, layout, colours and behaviour. This file
is the hand-off. Update it with every UI or feature change here, then apply
it there.

Sections are added as features change. Each one says what the simulator
must do.

## Theme (Settings → Theme)

### Behaviour

- Settings → Theme has three sections, top to bottom:
  - **Interface**: a card per theme with a small preview of the layout.
  - **3D View Panels**: the Panel Colour of the view and Orbit / Pan /
    Zoom buttons over the machine and Design 3D views (and the Design
    view's floating panels), a card per look (see "Settings → Theme →
    3D View Panels" further down).
  - **Keyboard**: the on-screen keyboard variants.
- Interface themes: **Blue** (default, listed first), **Dark Blue** and
  **White**. A blue (`accent`) 2 px border marks the selected card; the
  default's label reads "Blue (default)". Hint under the heading: "Colours
  of the whole controller. Applied with Save (once no program is running)."
- The choice is pending until **Save**, which applies it at once, with no
  reload: same page, same program, same log entries.
- While a program runs or is paused, the controller waits: message
  "The new theme is saved. It is applied as soon as the program stops.",
  then applies it when the program stops. The simulator does the same.
- The keyboard theme is independent and is applied at Save. The default is
  the **Blue** keyboard, the match for the Blue interface theme.
- Only colours change between themes, never the layout.

### Palette values

Use these values as CSS custom properties, one set per theme.

| Token | Dark Blue | Blue | White |
|---|---|---|---|
| `app_bg` | `#0c1220` | `#0f1027` | `#eef2f7` |
| `panel_bg` | `#101827` | `#0e162e` | `#ffffff` |
| `button_bg` | `#1b2333` | `#111a33` | `#e4e9f1` |
| `button_hover` | `#26314a` | `#1a2744` | `#d5dde9` |
| `button_pressed` | `#313e5c` | `#22335a` | `#c4cfdf` |
| `text` | `#cfd6e4` | `#d1d5dc` | `#1f2a3d` |
| `text_strong` | `white` | `white` | `#0b1220` |
| `text_muted` | `#7f8aa3` | `#99a1af` | `#6b7488` |
| `accent_text` | `white` | `white` | `white` |
| `colored_text` | `#cfd6e4` | `white` | `white` |
| `border` | `#2c374d` | `#16304f` | `#c3ccda` |
| `accent` | `#3d7fb0` | `#538297` | `#2f72a8` |
| `accent_hover` | `#4d95cc` | `#6596ab` | `#3d85bf` |
| `disabled_bg` | `#161d2c` | `#111a30` | `#eceff4` |
| `disabled_text` | `#5b6478` | `#4a5565` | `#8590a4` |
| `disabled_border` | `#232c3f` | `#1a2338` | `#d8dee8` |
| `faint_text` | `#3b4458` | `#2e3850` | `#c0c7d3` |
| `status_low` | `#6fc3ff` | `#6fc3ff` | `#1b84c9` |
| `status_dot_idle` | `#5b6478` | `#4a5565` | `#9aa3b5` |
| `status_dot_disabled` | `#374254` | `#2e3850` | `#d3d9e2` |
| `section_header_bg` | `#e8ecf3` | `#e5e7eb` | `#24324d` |
| `section_header_text` | `#1b2333` | `#0f1027` | `#ffffff` |
| `close_bg` | `#e8ecf3` | `#e5e7eb` | `#24324d` |
| `close_hover` | `#d7deef` | `#d1d5dc` | `#33445f` |
| `scrollbar_handle` | `#3a4660` | `#1f3352` | `#b8c2d3` |
| `scrollbar_handle_hover` | `#4b5a78` | `#2a4468` | `#9aa6bb` |
| `alternate_row` | `#162034` | `#111b34` | `#f3f6fa` |
| `icon` | `#e6edf8` | `#e5e7eb` | `#2a3448` |
| `home_marker` | `#8a93a6` | `#8a93a6` | `#6b7488` |
| `probe_part_fill` | `#3a4660` | `#1f3352` | `#c8d1df` |
| `probe_part_edge` | `#6b7a99` | `#4f6a8a` | `#7a879e` |
| `grid_minor` | `#333b4d` | `#2a3550` | `#8a94a8` |
| `grid_major` | `#6b7385` | `#5d6880` | `#4f5a70` |
| `grid_text` | `#737a8c` | `#6b7590` | `#6b7488` |
| `toolpath_feed` | `#f5f5f5` | `#f5f5f5` | `#1f2937` |
| `toolpath_finished` | `#464E72` | `#3e4670` | `#b9c1d6` |
| `nccam_bg_center` | `#24304a` | `#262c55` | `#ffffff` |
| `syntax.g_code` | `#4fa3ff` | `#4fa3ff` | `#1f63c4` |
| `syntax.word` | `#6fcf7f` | `#6fcf7f` | `#2e7d3e` |
| `syntax.m_code` | `#e8679b` | `#e8679b` | `#c2185b` |
| `syntax.feed` | `#f2c94c` | `#f2c94c` | `#9a6b00` |
| `syntax.speed` | `#b392f0` | `#b392f0` | `#6f42c1` |
| `syntax.tool` | `#ff9f43` | `#ff9f43` | `#c45200` |
| `syntax.line_number` | `#7f8aa3` | `#7f8aa3` | `#7a8499` |
| `syntax.comment` | `#7f8aa3` | `#7f8aa3` | `#7a8499` |
| `syntax.number` | `#d7deef` | `#d7deef` | `#2a3448` |

### Keyboard themes

Fixed colours, independent of the interface theme ("Classic" alone uses the
interface palette: keys `button_bg`, arrows `button_hover`, body `panel_bg`).

| Variant | Body | Keys / text | Modifiers / text | Arrows / text | Key border | Modifier on | Accent keys |
|---|---|---|---|---|---|---|---|
| Navy Orange | `#141c2e` | `#1b2333` / `#cfd6e4` | `#0c1220` / `#cfd6e4` | `#26314a` / `#cfd6e4` | `#0a0f1a` | `accent` / white | Esc `#e8622c` |
| Blue (default) | `#0e2844` | `#0f162e` / `#e5e7eb` | `#0f1027` / `#e5e7eb` | `#16324a` / white | `#16304f` | `#538297` / white | Esc `#e8622c` |
| Snow | `#d6d8dd` | `#f5f5f7` / `#2a2d34` | `#7c8595` / white | `#7c8595` / white | `#b4b9c3` | `#4f5868` / white | none |
| Keychron | `#2a2c31` | `#8e9198` / `#1f2125` | `#4b5059` / `#e3e6eb` | `#8e9198` / `#1f2125` | `#202227` | `#e8622c` / white | Esc `#e8622c` |

Arrow-key icons take the key's text colour. Hover: dark keys get lighter,
light keys get darker.

Keyboard size: 2 px between keys, 3 px around them. The keyboard is as
tall as the Spindle / Feed / Main sections beside it (270 px), with the
same top and bottom edges. Its five rows and the key widths stretch to
fill that height and the column's width.

These colours are the same in every interface theme:

| Use | Colour |
|---|---|
| Axis X / Y / Z | `#e05a6e` / `#5ec26a` / `#5b9de0` |
| Play / hover | `#2f8f4e` / `#37a35a` |
| Pause / hover | `#a68a1f` / `#bd9d24` |
| Stop / hover | `#901142` / `#a8174f` |
| Rapid move, Start-from-line | `#ffab40` (text on it `#1b2333`) |
| Plunge / arc / out of bounds | `#9d5bd1` / `#5b9de0` / `#eb5757` |
| Tool trace: jog / tool change / TLS | `#ffab40` / `#f06fd1` / `#c6e04a` |
| Work offsets G54 / G55 / G56 / G57 / G58 / G59 / G59.1 / G59.2 / G59.3 | `#3dab9f` / `#3d9f6e` / `#b08a3d` / `#a3486f` / `#7a5fc4` / `#22d3ee` / `#c46b3d` / `#9f3d6e` / `#6e9f3d` |
| Machine bounds / corners | `#0699c7` / `#ffab40` |
| Status dot active | `#3d9f6e` |
| Status mid / high | `#f2c94c` / `#eb5757` |
| 3D tool body | `#408cd9` |

Rules that follow from the palette:

- Page and 3D view background are `app_bg`. Panels are `panel_bg`.
- Every popup dialog (messages, Load File, tool editors, Start from
  line, the Settings window) dims the whole app behind it, 3D view
  included: black at 59 % opacity (150 / 255), the dialog's panel
  centred on it.
- Settings › **Save** first shows a **Saving settings** popup (the
  message dialog's look: `i` badge in `accent`, title "Saving settings",
  text "Please wait: the settings are being saved and applied.", no
  buttons, Esc ignored) over everything, and closes it 250 ms after the
  save and any rebuild it started (theme, layout, path colours, HAL
  editor) are done. Taps meanwhile do nothing. The web simulator applies
  settings at once, but should still show it for at least 250 ms.
  Buttons are `button_bg` with a 1 px `border` and 4 px radius.
- Section header strips (Spindle / Feed / Main) are `section_header_bg` with
  `section_header_text`: light on Dark Blue and Blue, dark navy on White.
  They are thin: padding 1 px top and bottom, 8 px left and right, bold
  title.
- Selected tab: `button_hover` background, `text_strong`, bold.
  Checked toggles: `accent` with `colored_text`.
- Selected table rows: `accent` at 45 % opacity, `text_strong`.
- Line icons use `icon`. The Shutdown button is inverted (`text`
  background, `app_bg` icon and label).
- 3D grid lines: `grid_minor` at 45 % and `grid_major` at 64 % over
  `app_bg` (opaque, pre-blended). Grid numbers: `grid_text`.

## Number fields (everywhere)

- No up / down arrows in any number field (spin box): the value is
  typed (on-screen or real keyboard); the wheel still steps it.
  `interface_config.hide_spin_buttons`, installed by `main.py`.

## Zones (sidebar → Zones)

Replaces the **Manual** sidebar button (Manual moved to Settings → Machine →
Manual; the old "Dead Zone" placeholder in Settings is gone).

### Layout

- Left column: the **Zones map** in place of the 3D view while the section
  is open. Machine travel seen from above (Y up), title "Machine travel
  W × D mm", `X min` / `X max` under the corners, `Y` values on the left,
  grid (minor every 10 mm, major every 50, `grid_minor` / `grid_major`),
  travel filled `panel_bg` with a `border` outline. Each zone: its colour
  at 18 % fill plus a diagonal hatch and a 2 px outline, name centred in
  bold (turned 90° on a tall narrow zone); off zones dashed `disabled_text`
  with no fill. The selected zone: `accent` outline and four round corner
  handles. Spindle: a `#3d9f6e` circle with a cross. Legend under the map:
  each type, "Off" (dashed), "Spindle", and with a program "Path" and
  "Enters a zone" (line swatches). In draw mode, "Drag to draw a
  zone" (accent) top right. The loaded program's path from the top
  (machine XY at the current work offset): 1.5 px `toolpath feed` colour,
  its moves that enter a zone (clearance + tool radius, as the 3D view)
  3 px `out_of_bounds` red on top. Top-right buttons: Path (checkable, on
  by default, hides / shows the path) | Fit | + | −.
- Zones page, Height row for a vise: "On the table" (toggle style, in
  place of "Full height", on by default, saved per zone as
  `vise_on_table`): Top Z = Z travel minimum + vise height, following
  size and height changes, so the vise's base stands on the machine base.
  A typed Top Z or "Top Z = tool tip" turns it off; tapping it again
  turns it back on. The 3D vise is drawn at its real height below the
  Top Z.
- Right column (stack page, scrolls, no title or intro text): at the top
  the Machine page's own jog section (step row, Jog Feed slider and
  presets, X/Y/Z buttons with Stop, XYZ0 Go, X0/Y0/Z0 Go, Home, G30 and Home
  X/Y/Z),
  moved here while Zones is open and back when leaving, hidden until the
  **Jog** toggle shows it (off each time the page is built); then one row:
  the **Jog** toggle (80 × 34, left) and "Tool tip X … Y … Z …"
  (monospace, right-aligned); header "ZONES (n)" with a type dropdown, **+ Draw zone**
  (toggle) and **+ Add**; one row per zone (hatched swatch, bold name,
  "Type · W × D mm · top Z", then toggles **3D** (show in the 3D view),
  **Grid** (footprint only) and **On/Off** (protection), 56/56/64 × 34; the selected row has
  a 2 px `accent` border); the editor (Name, Type, X from/to, Y from/to,
  Corner 1/2 = spindle, Full height toggle, Top Z, Top Z = tool tip, Fit to
  the ATC rack / Fit to the tool length sensor for those types, 3D model
  dropdown ("Built-in model", "No model", "Model: <file>"), **Load
  model…** (STL or STEP; a STEP is converted to "<name>.step.stl" with
  "Converting <file>…" shown meanwhile and the button disabled), **Delete
  zone** in the Stop style); for a Vise zone, a second panel: "VISE SIZE"
  one segmented row like the 3D view's Top / Front / Side (joined
  `TOGGLE_STYLE` buttons, 4 px radius only on the outer ends, exactly one
  checked): the sizes named by jaw width in the machine's unit
  (`[TRAJ]LINEAR_UNITS`): **100 mm** / **125 mm** / **152 mm**, or **4"** /
  **5"** / **6"** on an inch machine, then **Custom** (a size is checked
  when every value matches it, else Custom; tapping Custom changes
  nothing), value buttons OPENING ("Closed" at 0),
  JAW WIDTH (the zone's width), JAW HEIGHT, VISE HEIGHT, then
  "PARALLELS": toggle **Parallels** and PARALLEL HEIGHT ("—" at 0), then
  "STOCK IN THE VISE": toggle **Stock**, button **From ncCam**, STOCK
  WIDTH ("Jaw width" at 0) and STOCK HEIGHT, and an 11 px `text_muted`
  hint; then "Clearance kept
  from every zone (plus the tool radius)" with its value.

### Colours and defaults

Built-in vise: a 6" machine vise along the zone's longer side, handle at
the low end: base plate (full width, 10 % of the height), body (12-88 %
across, to 45 %), rails to 66 %, movable jaw block (8-32 % along, to 86 %)
with its jaw plate (to 92 %), fixed jaw block (86-100 %, to 100 %) with its
plate (80-86 %, to 97 %), centre channel, handle shaft and collar at 32 %
height. Body, base and channel blue `#2f6db5`; the rest `#9aa4b5`.

Vise with a top Z: drawn to its sizes instead. Along the vise from the
handle end: handle 8 % of the length, movable jaw 27 % (block, then a 3 %
plate), the opening, the fixed jaw's plate (3 %) and block, the fixed jaw
face at 80 % of the length. The zone is as wide as the jaws. Jaws (blocks
and plates, the full zone width) from the jaw floor (top Z − jaw height)
to the top Z; rails (2-42 % and 58-98 % across) up to the jaw floor; base
(full width) and body (6-94 %) down to top Z − vise height, blue
`#2f6db5`. Standard sizes (length × jaw width × height, jaw height, mm):
4" 330 × 100 × 100, 32; 5" 394 × 125 × 114, 40; 6" 590 × 152 × 170, 44.
The widest opening is 45 % of the length. Parallels: two 6 mm bars in
gold `#e3c84a` against both jaw faces, the zone's width long, from the
jaw floor up the parallel height. The stock: a see-through box (Settings › 3D View › Global › Vise Stock
Transparency, 0-90 %, default 0 %: solid) in
`#f08a3c` (ncCam's stock orange) filling the opening, centred across, from the parallels'
top (the jaw floor without them) up its height. On the map the opening
is a `panel_bg` gap with a dashed outline in the zone colour, the
parallels filled gold, the stock in the orange at 45 % with a solid
outline.

Vise checks: with an opening, the protected volume is the zone minus the
opening above the jaw floor, the opening shrunk by the clearance + tool
radius from both jaws (not across the vise: it is open at both ends) and
its floor raised by the same; each parallel grown by that margin is
protected too. Programs, MDI and
jogs use it. Jogs (only) also stop at the stock: its box grown by the
tool radius on the sides, not on top, so the tool can be jogged down to
touch its top ("Jog Z refused: it would enter the Vise stock zone.").

| Type | Colour | Default size (+ Add) | Built-in model height |
|---|---|---|---|
| Vise | `#e0663a` | 220 × 120 mm | 100 mm |
| TLS | `#c6e04a` | 50 × 50 mm | 70 mm |
| ATC | `#3aa0e0` | 60 × 500 mm | 120 mm |
| Rotary | `#9d7bf2` | 300 × 160 mm | 160 mm |
| Clamp | `#e0b23a` | 40 × 80 mm | 35 mm |
| Keepout | `#e04f5f` | 100 × 100 mm | 0 mm |

In the 3D view each zone is also hatched with diagonal lines in its colour
(1 px, 15 mm apart on every zone) on its top Z (on the grid for full-height and Grid zones), with its
name and "Top Z -80.0" / "Full height" in grey (`#a9b1bf`) lying flat on
that plane, centred: name 12 mm tall and the second line 9 mm on every
zone, narrowed only when longer than 85 % of the zone's long side. On a zone
more than 1.5 times deeper (Y) than wide, the text is turned to read from
bottom to top, as on the map. Sized in mm, so they zoom with the scene (not
a fixed screen size). View menu: **Show Zones**
(default on) hides or shows every zone.

Fixture models: `#9aa4b5`. In the 3D view a zone is its
outline (2 px, its colour) with a floor of its colour at 18 % over the
background.

### Behaviour

- Map zoom and pan: **Fit**, **+**, **−** buttons top right (56/44/44 × 36,
  Button style); wheel zooms about the cursor (1.15 per notch), pinch
  zooms, +/− by 1.25 / 0.8, zoom 0.5-40 × the fit; a drag starting on empty
  space pans (after 6 px), middle/right mouse drag pans; the title shows
  "×zoom" when not 1 and stays pinned top-left with the legend at the
  bottom.
- Map: tap selects, drag moves, corner drag resizes, + Draw zone then drag
  draws; snapping to 1 mm and to nearby edges (10 px), Shift for none.
  Changes save on release.
- Every edit saves at once; a refused value shows its reason in red under
  the editor (duplicate name, "to" not past "from" by 1 mm, outside the
  travel, clearance outside 0-100 mm).
- Grid (per zone, view only): the 3D view shows the zone as its rectangle
  flat on the grid (fill and 2 px outline, at the work Z), no box, no
  model. On/Off is the protection.
- Full height (default): the zone blocks any Z. Otherwise Top Z is the
  highest point of the obstacle (machine Z of the tool tip).
- A zone grows by the clearance (default 5 mm) plus the tool radius.
- Program check: moves entering a zone turn red; banner and Problems entry
  "Zone alarm: the program enters the <zone> zone at line N (X… Y… Z…).
  Zones hit: … Play is refused - move the work zero, fix the program, or
  turn the zone off."; Play and Play from line show the same text in a
  "Zone Alarm" dialog and do nothing.
- MDI (MDI tab, Terminal, Go X0/Y0/Z0): a G0/G1/G2/G3 move that would go
  through a zone is not sent; the MDI log adds "refused - see Problems" and
  Problems / the banner say "MDI refused: "<line>" would enter the <zone>
  zone at X… Y… Z…. Move around it, or turn the zone off." G90/G91,
  G20/G21, G53 and the active work offset are taken into account.
- Jogs (Machine page buttons and keys, Zones page): a step is shortened to
  the edge ("Jog X shortened to 95.00 mm: the Vise zone is in the way."),
  refused at the edge ("Jog X refused: it would enter the Vise zone."); a
  held jog stops 0.3 s of travel before the zone ("Jog X stopped before the
  Vise zone."). The simulator should do the same with its simulated
  position.

## ncCam (sidebar → ncCam)

### Layout

- **Sidebar**: the **ncCam** button (icon `cnc_ui/icons/nav_nccam.svg`,
  see "Sidebar icons") replaces **Logs**, between Design and Help.
- While ncCam is open, the **left column's 3D view is ncCam's own view**
  (the machine viewport comes back on any other section). The bottom panel
  (Spindle / Feed / Main) is hidden in ncCam, Design and Zones (the view
  takes the column's full height); it shows again while a program runs.
- The right column holds the wizard, top to bottom:
  - the header: "ncCam", "STEP file to G-code", and the file name on the
    right;
  - four step buttons: "1 Model", "2 Stock & Zero", "3 Operations",
    "4 Preview & Load". These are toggles (`accent` when current); a step
    not reached yet is disabled;
  - the step's content, in cards (`panel_bg`, 1 px `border`, radius 6);
    a section title is 11 px bold `text_muted`, in capitals;
  - a footer: **Back**, a status line (`text_muted`), and the next button
    in Play green ("Next: Stock", "Next: Operations", "Make toolpaths").

### Steps

1. **Model**: "Your part". **Open STEP File…** opens the file browser on
   the **STEP Files** folder (left pane, no New File button) with a USB
   pane on the right. Then
   "name · W × D × H mm".
   - "WHICH SIDE FACES UP?": 6 choice cards (Top, Bottom, Front, Back,
     Left, Right) in a 3×2 grid; the selected one has a 2 px `accent`
     border.
   - "Or tap a flat face of the part in the 3D view to put it on top.",
     and a **Turn 90°** button.
   - "FOUND IN THIS PART": one line per item, with a colour square:
     "5 openings, through", "4 holes, Ø6.2 mm through",
     "Outline, 5 mm cut-out".
   - Notes in `#f2c94c` (status mid).
2. **Stock & Zero**: "What are you cutting it from?"
   - "MATERIAL": 6 cards (3×2), each with a colour swatch, the name and a
     hint.
   - "Size the stock to the part" (On/Off toggle; +2 mm each side,
     +1 mm on top), then Width X / Depth Y / Thickness Z fields (disabled
     while On).
   - "Leave tabs to hold the part" (On/Off), a tab count with − / +, and
     Width and Height fields (default 4 tabs, 6 × 3 mm).
   - "WHERE IS ZERO?": a 3×3 grid of points (back row on top), "X Y zero:
     **front left corner** of the stock", and the toggles "Z0 on top of
     the stock" / "Z0 on the bed".
3. **Operations**: "Here's the plan". One card per operation:
   - a colour square, the title, a detail line, and
     "RPM · mm/min · mm per pass";
   - a tool combo ("T3 · name (Ø6.35)");
   - an On/Off toggle.
   Then:
   - "FINISH": Fast / Balanced / Smooth, with a hint ("Leaves 0.2 mm on
     the walls, then a clean finishing pass.");
   - "TOOLS FOR THIS JOB".
   The default rows: Flatten the top (only when the stock is taller),
   Cut N openings/pockets/steps, Cut N holes (one row per diameter), Cut
   out the part, Finish sloped faces (3D), which is Off, and **Cut N
   chamfers** (one row per V-bit angle, sloped faces colour `#e0b23a`):
   - detail "2 mm × 45° · V-bit 90°", or "no 90° V-bit in the tool table"
     (then Off);
   - its tool combo lists only V-bits, and the other rows never list them;
   - its RPM / feed line is for the width the bit really cuts, at most
     2 mm per pass.
   The note "Sloped or curved faces (fillets, chamfers without a V-bit)
   are left as steps unless “Finish sloped faces” is on." shows only when
   such faces are left. On the Model step, "FOUND IN THIS PART" lists each
   chamfer: "Chamfer 2 mm × 45°, 121 mm long (V-bit 90°)" (sloped faces
   colour).
4. **Preview & Load**: "Ready to cut".
   - Three stats: Run time (min), Tools, Tool changes.
   - Playback: Play/Pause (green), a bar with one coloured span per
     operation (already played: darker; a white marker; tap to seek),
     "Step 1 of 4 · Flatten the top · T11", "0:25 / 4:00", and
     Slow / Normal / Fast (5×, 20×, 80× real time). Toolpaths (off at
     first) and Stock (on at first) toggles, and End.
   - The orange stock: in steps while playing; when paused or ended, a
     smooth surface (rounded edges along what's left, smooth shading).
     No blur: edges stay sharp. How fine its grid is follows Settings › 3D
     View › ncCam Simulation Detail.
     A V-bit chamfer pass cuts a V into the stock (its cone), not a slot.
   - "CHECKED": lines with ✓ (`#3d9f6e`), i (`accent`) or ! (`#eb5757`).
   - "nc_files/ncCam/" + a name field + "N lines", **Save to nc_files**,
     and **Load into the Machine** (green).
5. **Simulate a G-code program** (last card of the Model step, title
   "SIMULATE A G-CODE PROGRAM", a grey text, then **Simulate the Loaded
   Program** and **Open G-code…**):
   - Nothing loaded: an info dialog "No program is loaded. Load one on the
     Program page, or open a G-code file here."
   - The Model step then shows "G-code: <file> · N moves" and hides the
     sides and "FOUND IN THIS PART" cards.
   - Stock & Zero: no material and no tabs card; "Size the stock to the
     toolpath" / "Just big enough for every cut, with the tool's radius";
     the zero card as usual. The 3D view shows the stock box and the
     program's toolpaths (one feature colour per tool, rapids orange), no
     part. The footer button is **Simulate**.
   - The Operations step button is disabled; Back from Preview returns to
     Stock & Zero.
   - Preview: the same stats, player and stock; bar spans one per tool;
     "Step n of m · T1 <tool name> · T1". CHECKED lines: fast moves through
     the material, "The tool goes X mm under the stock, into the
     spoilboard…" (!, over 0.5 mm) or "The cut goes X mm into the
     spoilboard." (✓), "Some cuts go outside the stock…" (i), travel,
     cutting length, unknown tools ("…drawn as a 3 mm end mill."), the
     zero, and in the web simulator / Windows "No LinuxCNC interpreter on
     this computer: arcs (G2/G3) are drawn as straight lines…".
   - The name field and Save are hidden; **Load into the Machine** loads
     the file itself.

### 3D view

- Background: a radial gradient centred on the view, `nccam_bg_center` in
  the middle to `app_bg` at the farthest corner (CSS
  `radial-gradient(circle farthest-corner at center, <nccam_bg_center>, <app_bg>)`). The part is
  `#c8d4e8`, with:
  - pocket floors `#2bb39a`, hole walls `#4f8ff7`, sloped faces `#e0b23a`;
  - the outline as a `#9b7bf2` line on top.
- From step 2 on, the stock is a wireframe box (`#8a93a6`). On step 2,
  nine white points (`#f2f4f8`) sit on the stock top (or the bed); the
  chosen one is larger, with X/Y/Z arrows in the axis colours.
- Toolpaths: feed moves in the operation's colour (flatten `#8a93a6`,
  pockets `#2bb39a`, holes `#4f8ff7`, slopes `#e0b23a`, cut-out
  `#9b7bf2`), rapids thin `#ffab40`.
- Playback: the tool is drawn from the tool library, as in the machine's 3D
  view.
  - The part is always shown, with its feature colours.
  - With Stock on (the default), the material left is drawn over it,
    opaque, in `#f08a3c` (orange, every material). That means only the
    cells of the stock's height grid that are more than 0.1 mm above the
    part. The part height used is the highest in the cell's 3 × 3
    neighbourhood.
  - Where the cut has reached the part or gone through, nothing is drawn,
    and the part shows.
  - The material layer sits on the part: its points are never lower than
    the part.
  - Outside the part's footprint, the material has a bottom at Z 0.
  - Lighting: ambient about 0.3 on the stock and the part.
  - It is cut as the program plays.
- Material swatches: Softwood `#e3b98c`, Hardwood `#a8683f`, MDF/Plywood
  `#c9a27a`, Plastic `#e6e9ef`, Aluminium `#b9c2cc`, Foam `#d9c7ae`.

### Behaviour for the simulator

The simulator can't run the Python CAM. It should:

- show the same four steps on a bundled example (`plate.step`);
- ship precomputed results: the mesh, the features and the toolpaths, as
  JSON exported from `cnc_ui/nccam`;
- play the material removal the same way: a height grid lowered under the
  tool.

## E-Stop and Reset (Main panel)

### Behaviour

- The simulator starts **stopped**: E-Stop shows its idle (grey) state and
  Reset is disabled.
- Pressing E-Stop while stopped releases the stop. E-Stop turns red
  (`active`, ready to press) and Reset is enabled.
- Reset turns the machine on. Pressing it again turns the machine off
  (not an E-stop).
- Pressing E-Stop while released (on or off) stops at once: machine off,
  spindle and coolant off, a running program aborted. E-Stop goes grey and
  Reset is disabled until E-Stop is released again. A single Reset must
  never turn the machine back on after an E-Stop.
- A click on the disabled Reset shows "Reset blocked: release E-Stop
  before resetting the machine."
- Permission `design` (listed as "Read the part designer's design and
  write STEP files to step_files"). The **CAD Kernel** plugin uses it and
  has no Plugins tab; it adds to the Design section (see "Part
  designer"): 2D | 3D in the drawing's top-right corner, Export STEP… in
  the top bar's File menu (plugin 0.54.0),
  its 3D view on the left with its CAD toolbar along the view's bottom
  (where Spindle / Feed / Main is elsewhere), the tool's cards on the
  right in 3D. See
  `docs/dev/cad-kernel-plugin.md`.
- Settings → Plugins: an installed plugin whose `plugin.json` has a
  `license` shows "License: <text>" (plain text, 11 px,
  `disabled_text`) under its title row.
- Plugins can trip the E-stop (permission `estop`, listed in Settings →
  Plugins as "Trip the E-stop (stop the machine; it can't release it)"),
  never release it. The XHC WHB04B-6 plugin's RESET key does this; the
  simulator has no handwheel, so only the permission text must match.

### UI zoom

Ctrl + (and Ctrl =) / Ctrl − / Ctrl 0 change a saved zoom, 60 - 150 % in
10 % steps (100 % default), in every layout; Desktop's 0.8 is multiplied
by it. Settings › Interface has a **Zoom** row under "Portrait: turn the
screen": bold title, the grey 11 px hint "Everything larger or smaller,
in every layout (Ctrl + and Ctrl - on a keyboard, Ctrl 0 for 100 %).
60 - 150 %. Applied at the next start.", and on the right
− / value / + as the scrollbar width row (40 x 34 buttons, 64 px value
"110 %", orange while not saved). A change shows a note centred 60 px
from the top of the window for 5 s: `PANEL_BG`, 1 px `ACCENT` border,
radius 8, text 14 px. When the zoom differs from the size the run
started with: "Zoom 110 %  -  the new size comes at the next start of the
controller", with a **Restart now** button (34 px tall) where a restart
is safe (the simulator; not with a LinuxCNC session); back at the run's
size, just "Zoom 100 %". The controller applies the zoom only at start
(Qt's scale is read then; the live scale was removed in 1.0.1). The web
simulator may apply it at once (CSS zoom), but shows the same note
text.

### Job Progress card (3D view)

Shown while a program runs or is paused, right above the Play / Pause /
Stop bar and exactly as wide (never narrower than its content). Top row:
"Job Progress" and a 4 px progress bar. Bottom row: per cent (left),
"Time left ~remaining / total" (centre), "Lines line / total" (right),
where line is the program line running (the one the G-code view
highlights) and total the file's line count, not path points (an arc is
many points). Progress follows the tool along the path; LinuxCNC counts
a whole arc as one move, so arcs must not hold it back.

### 3D view orientation gizmo

The X / Y / Z axes gizmo is 160 x 160 px in the bottom-left corner of the
3D view, whatever the window's size (the Design view's is the same).

### Bottom panel width

Spindle and Main are 270 px wide; Feed / Speed takes the width between
them up to 560 px. On a wider panel the three stay together, centred,
with the panel background on both sides (every layout).

### Bottom panel tooltips

Each button's tooltip names the G-code doing the same job (`n` is the
valve's output number from Settings → ATC):

| Button | Tooltip |
|---|---|
| Flood | Flood coolant on (M8) / off (M9) |
| Mist | Mist coolant on (M7) / off (M9) |
| TLS | Measure the tool length on the tool length sensor (o<lyemna_tls> call [0]) |
| Rack | Open the tool rack (M26) / close it (M23) |
| Dust air | Blow air on the spindle cone (dedust valve): on (M64 P`n`) / off (M65 P`n`) |

Rack and Dust air add " - not used (Settings > ATC)" or " - turn the
machine on first" while they are disabled.


## Top bar: menu, Problems, unit

- First item, before the brand chip: a menu button (three bars,
  `icons/menu.svg`, lines 2.4 px, 40 × 34, `BUTTON_STYLE`). It hides /
  shows the sidebar (the row in portrait). At start the sidebar follows
  Settings → Interface → "Page buttons at start": Shown (default) /
  Hidden (toggle buttons 120 × 40, after the mouse buttons, before the
  HAL editor), applied at Save.
- F1–F12 open the sidebar's sections in its order (Machine F1, Program
  F2, …), also with the sidebar hidden; not while Settings is open. Each
  sidebar button's tooltip: "Machine (F1)".
- **Custom sidebar** (Settings → Sidebar, between Interface and Theme in
  the General group): title "Sidebar" (16 px bold), a hint (12 px
  `text_muted`), then two parts side by side (16 px apart), each under a
  heading (11 px bold `text_muted`, letter-spacing 1 px):
  Both parts are drop zones: `app_bg` background, 2 px dashed `border`,
  radius 6 px; while a drag that can land there runs, the border turns
  dashed `accent`; with the finger over it, solid `accent` on
  `ACCENT_SELECTION` (accent at 45 %).
  **SIDEBAR**: an 88 px wide column (in a scroll area)
  with the shown sections as tiles 76 × 52 (icon 24 px over the name,
  13 px, `BUTTON_STYLE`), 6 px apart, in order. Tap a tile: it goes to
  AVAILABLE (Settings stays, with a muted line "Settings always stays in
  the sidebar: it is the way back to this page."). Drag a tile: a 4 px
  `accent` line shows where it lands (before the first tile whose middle
  is below the pointer); drop to move it there. Under the last tile a
  "Drop here" placeholder (76 × 52, `add.svg` 20 px over 12 px
  `text_muted`, 2 px dashed `border`).
  **AVAILABLE**: a box (room for two rows and the hint at least) with
  the hidden sections as the same tiles in a grid of 5 columns, or
  "Every button is in the sidebar." (12 px muted). Tap: added at the
  bottom of the sidebar; drag onto the sidebar: added at the line. A
  sidebar tile dropped on this box goes back here. At its bottom a hint:
  `arrow_left.svg` (22 px) and "Drag a button to the sidebar on the left,
  or tap it to add it at the bottom. Drag a sidebar button here to take
  it away." (12 px `text_muted`). Under it the status
  line (the page has no reset of its own: the panel's Reset to Default).
  Tooltips: the name, plus
  "  (plugin)" for a plugin page. Changes apply at once (the sidebar changes
  behind the overlay), saved in the browser's storage. F-keys follow the
  shown buttons. With more than 13 buttons, each is
  `max(34, (13·48 + 12·6 − (n−1)·6) / n)` px tall.
- **Plugin pages**: a plugin with a sidebar page adds a button (its name,
  its icon) before Settings, and a page in the right column. With
  `"page_layout": "full"` the left column (3D view and Spindle / Feed /
  Main) is hidden while the page is open and the page takes all the room
  right of the sidebar (the keyboard stays under it); while a program
  runs the usual layout comes back. The web simulator can show the
  **Operator** example (full): title "Operator" (18 px bold), then two
  columns 16 px apart, widths 2 : 3. Left: POSITION (the Machine page's
  DRO with Zero buttons), MACHINE: **Mist** and **Flood** toggles
  (`TOGGLE_STYLE`) and a 72 × 72 **Safe Z** action button (`home.svg`),
  then a muted status line. Right: MDI SCRIPT (the G-code editor, all
  the height left, sample lines `G21 G90` / `(Tap a line, then Run Line)`
  / `G0 X0 Y0` / `G0 Z5`), under it a row **Run Line**
  (`PLAY_BUTTON_STYLE`, 40 px) and **Clear**. Status line ("Turn the
  machine on to use these buttons." while off; "Sent: G0 X0 Y0" after a
  run). Run Line and Safe Z ask first (the app's question box).
- After the machine name, taking the free space: the newest problem in
  `status_high` red, one line, right-aligned, cut with "…" (full text as
  tooltip). Empty with no problems. Tap: as the Problems button.
- Then "Problems" (`text`, no border) with the count badge right after
  it (22 px circle, `STOP_RED` with `accent_text` when > 0, `border` /
  `text` at 0; blinks 6 s on a new problem). Tap: Machine page, Problems
  tab.
- 14 px after the Problems button come CPU and RAM; then (8 px gap) the
  unit button "Unit: mm" / "Unit: in" (badge shape, 4 px radius), then
  (6 px) MPG: mm on `accent` with `accent_text`, inch on `#ffab40` with
  `#1b2333`.
  Tap: switch (G21 ↔ G20); while a program plays, refuse with the
  problem "Units can't change while a program runs."

## Top bar brand

- The first item of the top bar is a chip: background `brand_bg`
  (`#e4e7ec` in every theme), radius 4 px, 5 px margin. In it, the
  Lyemna logo (the head from `logo_01.png`) at 24 px, then "Lyemna" in
  17 px bold `brand_text` (Dark Blue `#0c1220`, Blue `#0f1027`, White
  `#1f2a3d`).
- The logo's inside (the file's white) is filled with `logo_fill` and its
  strokes drawn in `logo_ink`; outside the head stays clear. Dark Blue and
  Blue: filled dark blue (`#0c1220` / `#0f1027`), strokes `#e4e7ec`;
  White: filled `#ffffff`, strokes `#1f2a3d`.

## Spindle RPM (Spindle and Feed / Speed panels)

- **S**: while the spindle turns, the speed of the program line that is
  running (it changes when an `S` line runs, not before). Spindle off:
  the last S word.
- **Set RPM** box: while the spindle turns, it shows that speed (unless
  the visitor is typing in it); STOP then FWD restarts at it.
- **Actual RPM**: the simulated spindle speed with the override applied,
  0 when off.
- Demo program `lyemna.nc` starts with `S18000 M3` and a 5 s dwell
  (`G4 P5`) at Z10, and ends with `M5` before `M02`.

## Sidebar icons

- One set, `cnc_ui/icons/nav_*.svg`: 24 × 24 viewBox, line icons, stroke
  1.6, round caps and joins, colour `icon` (theme). Copy the files as they
  are.
- Order, top to bottom (left to right in the portrait row): Machine,
  Program, Tools, ATC, Probe, Zones, Design, ncCam, Calculator, Plugins,
  HAL (only when the HAL editor is on), Settings, Help, then Shutdown at the bottom. Section buttons: 76 px
  wide, 48-60 px tall (the minimum was 52 before HAL made 13).
- Machine: gantry router (bed, uprights, beam, spindle). Program: page
  with a folded corner and code lines. Tools: end mill. ATC: two tool
  holders in a rack. Probe: 3D probe with a ball-tip stylus. Zones: work
  area with a hatched keep-out square. Settings: 8-tooth gear.
  Calculator. Plugins: puzzle piece. Design: set square and pencil.
  ncCam: box with a toolpath on top. Help: question mark in a circle.
  HAL (`nav_hal.svg`): two node cards joined by a curved wire.

## Spindle STOP button

- The STOP icon is a **filled** square (`spindle_stop.svg`, fill and
  stroke `icon`), REV / FWD stay line arrows.

## Program text size (Program → Load File and Editor)

- Each tab's header is two rows: the title ("name (N lines)" / "N
  lines") alone, cut at the page edge; under it the slider (130 × 38 px)
  and the percentage ("100%") on the left, free space, then the buttons. No −
  / + buttons and no "Text size" caption. 50 % to 250 % of the editor
  font size. Each tab keeps its own size; remember it per visitor (local
  storage).
- "Start from line N" is as wide as its text, with 8 px side padding
  (it grows with N).
- The Load File cursor line is drawn over the 3D path, 3 px wide, in
  `toolpath_selected_line`: green `#02d133` in every theme (or the
  visitor's Colors pick). It covers the moves of the first line at or
  after the cursor line that moves. Hidden while a program plays, and
  nothing is drawn before the visitor taps a line.
- The cursor line's number in the gutter has the same green (the
  executing line's stays `accent`).
- A vertical rapid over a plunge at the same X/Y (the retract after a
  closed contour) is drawn only outside the plunge's Z range, so it
  stops where the plunge starts and the colours don't overlap. Picking
  and timing still use the whole move.
- A tap (moves at most 8 px, under 600 ms) on the 3D path within 14 px
  of a move selects that move's line in Load File. Not while a program
  plays.
- Tool rack and the program's tools: each rack slot has a colour, slot 1
  to 8 (the HAL group colours mixed 40 % toward `#7a8496`): `#608bd0`,
  `#55b191`, `#c2ad6a`, `#ca9464`, `#9c8ccc`, `#bc7399`, `#4caab2`,
  `#848ea1` (slot 9 starts over). A tool the loaded program uses (T + M6) has its
  SLOT box (34 × 34) filled with its slot's colour, text `#1b2333`, and
  its feed / arc moves drawn in it (rapids and plunges keep theirs). A
  tool outside the rack takes the first colour no other tool of the
  program has. A program with no tool change keeps the feed colour.
  Settings → 3D View → Colors has the eight in a **Slots** column, right of
  the **Moves** column (swatches 72 × 36). A tap on a coloured box hides that
  tool's moves; the box then shows only a 2 px outline in the colour with
  dimmed text. Tap again to show. Tooltip "Hide / Show the moves of Tn".
  Loading another program shows everything again.
- A double tap on a move selects its line, arms Start from line there
  (button and Play turn orange) and opens the Start from line review at
  once, as Play would.
- The text-size slider is its natural height, centred in the 38 px row
  with the percentage.

## Program page › Macros

Third tab after Load File and Editor.

**Left column (270 px)**
- A search field ("Search macros…", 36 px tall) and **+ New** (a normal
  button, like Copy / Paste). The search filters by
  P-number, name and description.
- The program tabs' search field and **Find** (top right) are 28 px
  tall, with 2 px above and 6 px below them, clear of the line under the
  tabs.
- The list area under the search is `app_bg` (dark blue) with a 1 px
  `border`, radius 6, and 6 px padding. The cards sit on it, filling
  its width, 6 px apart, at least 50 px tall: `button_bg`, 2 px `border`,
  radius 6. The open card is `button_hover` with an `accent`
  border. Each card shows:
  - "P9001" in `accent` blue, bold, then the name in `text_strong`;
  - the description on one line in `disabled_text`, 12 px, cut with "…"
    ("No description" if empty).
  A tap opens the macro; the card has no run button.
- With no macros: "No macros yet. Tap + New."

**Right column**
- With nothing open: "Pick a macro on the left, or tap + New."
- Otherwise, the top row: ✕, then **Save** (**Save*** when edited),
  **Run** (green, ▶) and **Delete** (red).
- Then ID (shown only, "P9001" in a 100 px `button_bg` box; given
  automatically, the next free number from 9001, never edited), Name,
  Description, "G-code" and a G-code editor (syntax colours, line
  numbers).
- Under it, in `disabled_text`: "Call from a program or MDI:
  o<lyemna_macro_9001> call".
- A message line: `accent` blue on success, orange on a refusal ("Not saved: …").

**Behaviour**
- + New takes the next ID from 9001.
- Save checks:
  - name 1–40 characters and description up to 120, plain ASCII;
  - the G-code has no M2, M30, M60, % or `o… sub/endsub`, and isn't empty.
- Leaving a macro with unsaved edits asks "Drop the changes to this
  macro?" (Drop / Keep editing).
- Run (only on the open macro) works only on a saved macro without
  unsaved edits.
  - It asks "Run P9001 name? The machine may move." and shows the first
    12 lines.
  - It needs the machine on, homed and idle.
  - The simulator can run the lines as MDI.
- Delete asks first.
- Macros are kept per visitor (local storage).

## Start from line review

With Start from line armed, Play opens a "Start From Line N" dialog
(frameless panel, `panel_bg`, 1 px `border`, radius 8, about 800 px
wide) before anything moves:

- An orange (`#ffab40`) bordered box: "Starting from a line skips
  everything before it. Check the tool, the stock and the machine state
  below, and the moves that will be sent before the program runs from the
  line."
- When the line is inside an arc chain: an `accent` bordered box, "Line N
  is in the middle of an arc. Adjusted to line M instead (arc start).", and
  the start moves to M.
- A row with "Start line N of TOTAL", then **Spindle delay** (− value +,
  0 to 60 s, default 3 s) and **Approach feed** (− value +, 10 to
  5000 mm/min, default the program's F capped at 500).
- "Machine state at line N": a grid with Program at this line / Machine
  now for Tool, Spindle (e.g. "CW (M3) @ 5000 rpm"), Feed rate, Coolant,
  Units, Workspace, Tool length and Start position. A "machine now" value
  the sequence will change is orange.
- Red "✕" lines (`#eb5757`) for problems that disable Start: not homed,
  machine off, inside an o-word block, cutter compensation on, G92 or
  G10 L2/L20 or M2/M30 before the line, unknown S or T. Orange "!" lines
  for the warnings. Also a problem: a G/M code from an expression
  (`M#1`, `M[..]`) before the line.
- Before the line, tool changes (M6) and subroutine calls don't run: the
  spindle started by the sequence keeps turning through the first tool.
  The subroutines warning reads "The program calls subroutines before this
  line: they don't run when starting from a line, and what they set up
  isn't shown. Check the state below."
- "Resume sequence (n commands)": a read-only G-code view, 190 px tall.
  Under it, "These commands are sent first, then the program runs from
  line N." in `disabled_text`.
- Buttons: **Cancel** (default) and **Start from Line N** (accent).
  Cancel also disarms Start from line (button and Play back to normal) and
  clears the selected line: no green path, no green line number or row
  highlight until the visitor picks a line again.

The sequence: G53 lift to the home Z, M6 T if the tool differs, the
program's G43/G49, S M3/M4 then G4 P delay (or M5), M7/M8 (or M9), G0
over the start XY, G1 down to the start Z at the approach feed, then the
machine's G20/G21 and G90/G91 back. The simulator can play it as moves
before running from the line. Stop during the sequence drops the start.
- Tab bar, right end: a search field (220 × 30 px, placeholder "Line
  number or text", `app_bg`, 1 px `border`, `accent` when focused) and a
  **Find** button (30 px). Enter or Find: a number jumps to that line;
  text goes to the next line containing it (any case), wrapping to the
  top. Searches the open tab. No match: the field's border turns
  the rapid-move orange `#ffab40` until the text changes.

## ATC page (sidebar → ATC)

- No Teach group: the page shows the DRO, Manual tool change, Automatic /
  Manual / Settings, the Spindle box (Load tool…, Store in rack, Tool in
  spindle is…, Spindle is empty) and Valves (by hand): Unclamp, Rack out,
  Dedust air. Rack and change positions are only edited in Settings → ATC.
- **Tool Change Stopped** (error dialog, OK button): shown when M6 stops on
  a spindle sensor check. Its text is `atc.fault_message()` for the
  event's where / sensor / expect / tool / pocket values
  (`docs/dev/atc.md`). The simulator has no drawbar sensors, so it shows
  this dialog only if it simulates a fault, e.g. a demo of "a tool in a
  spindle the controller thinks is empty" when M6 starts from T0 with a
  tool clamped.

## Probe page (sidebar → Probe)

- Position DRO on top, then a two-row header: "Probe T<n>: in spindle /
  not loaded" and "Input: clear / TRIGGERED" badges; then **Load
  Probe**, the **Zero X/Y** and **Zero Z** toggles, free space, and
  **Settings** (gear icon) at the right end.
- Tabs Edges & Corners / Centers / Calibrate. Routine buttons are 96 × 80
  px, 40 px pictogram above a 12 px title, 6 px apart.
  - Edges & Corners: a 3 × 3 grid (outside corners, edges, top surface)
    and, 16 px to its right, a 2 × 2 grid (inside corners).
  - Centers: the X / Y size fields, then "Inside (pocket, bore, slot)"
    (3 buttons) above "Outside (boss, web)" (3 buttons).
  - Calibrate: the text, the ring diameter and offset fields, the tip
    diameter line under them, then the Calibrate button.
  - Field hints wrap between 170 and 330 px wide.
- The whole page fits the 550 px pages column (536 px at least).

## Top bar badges (MPG, Probe, TLS)

- Badges: bold 600, padding 1 × 5 px, radius 4 px, vertically centred
  (not full bar height). ON: background `toolpath_rapid` `#ffab40`, text
  `#1b2333`; OFF: background `app_bg`, text
  `text`.
- **Probe**: two facts, whether the machine has a probe and whether it
  is touched. No probe: `Probe: OFF`, OFF badge. Probe, not touched:
  `Probe: ON`, background `toolpath_rapid` `#ffab40`, text `#1b2333`. Touched:
  `Probe: ON`, background `#eb5757` (red), text `#1b2333`. Same colours in
  every theme. The simulator has a probe; touching it is a toggle the
  visitor can click to try it, as on the real machine.
- **TLS**: the same three states as Probe, with "TLS": `TLS: OFF` (no
  sensor), `TLS: ON` yellow (sensor connected), `TLS: ON` red (pressed).
  The simulator has a sensor; pressing it is a toggle like the probe's.

## Grid (3D view)

- The XY grid is centred on the active work zero (G5x): its bright lines
  cross there and its numbers read work coordinates.
- It lies at the work Z zero (0.05 mm below it). Zeroing Z (touch-off)
  moves the grid to the new Z zero; zeroing X or Y moves its origin.
- The workspace pin and its tag (G54...) stand on the work zero, X, Y and
  Z, so they move with the grid.
- The tool marker is drawn at the tool **tip** (machine position minus the
  tool length offset), the same frame as the path, the grid and the
  zones. Right after Zero Z the tip sits on the grid, whatever the tool
  length.

## Corner gizmo (3D view)

- Bottom-left orientation gizmo (17 % wide × 22 % tall of the view), turning with
  the camera, not interactive: X / Y / Z arrows with thin shafts
  (cylinder radius 0.04 of the length), small cones (0.3), bold 14 px
  labels; each arrow and its label in its axis colour, X `#e05a6e`, Y
  `#5ec26a`, Z `#5b9de0` (as the Design view's gizmo).

## Tool trace (3D view)

- The tool leaves a trail in the 3D view: orange (`#ffab40`) for jogs and
  MDI moves while no program runs; pink (`#f06fd1`) while a tool change
  runs (M6, rack included); lime (`#c6e04a`) while the tool length sensor
  measures. Tool change and TLS moves are traced during a program too.
- One continuous line: each colour starts where the last one ended.
- The legend under the navigation buttons lists Plunge, Rapid, Feed,
  Change (the tool change trace) and TLS. **Clear** removes the whole trail; starting a
  program clears it too.

## Jog groups (Machine page)

Under Jog Step / Jog Feed, the jog buttons are groups in one row, from
the left edge to the right edge: the X/Y cross (Stop in its centre), the
Z+ / Stop / Z- column (or the A/C cross, then the Z column, on a
machine with A or C), then the framed Go/Home group. Inside a group the
buttons are 4 px apart; the gaps between groups are equal and share all
the room left over, at least 8 px each (no fixed 64 px gaps).

## Home buttons (Machine page)

The framed Go/Home group right of the jog cross has five columns, every
button `button_bg` with a `border` outline, 4 px apart:

1. **XYZ0**: 56 × 158, three rows tall; "XYZ0" bold 16 px centred, "Go"
   11 px under it.
2. **X0**, **Y0**, **Z0**: 64 × 50 each ("X0" bold top right, "Go"
   bottom left).
3. Only with an A/B/C axis: their **A0**/**B0**/**C0** Go buttons.

   Then a gap of about 11 px between the Go buttons and the Home buttons.
4. **Home** (64 × 104, home icon, caption "Home", or "Go Home" once X/Y/Z
   are homed) above **G30** (64 × 50, "G30" bold top right, "Go" bottom
   left). Extra axes' Home buttons go under G30 and take Home's height
   down to one row.
5. **X**, **Y**, **Z** Home buttons.

Actions:
- **XYZ0** (all axes homed, else the Problems log says "Go to XYZ0
  blocked: home the machine first."): asks "Go to X0 Y0 Z0" (No / Go),
  then Z rises to the home Z if it is below it, X/Y go to 0, Z goes to 0.
- **Home**: not homed, it homes X/Y/Z. Homed: asks "Go to Home"
  (No / Go), then Z goes to the home Z, then X/Y to the home X/Y.
- **G30** (homed): asks "G30 Position" with **Cancel**, **Set G30
  Here** and **Go** (default). Go: Z to the stored G30 Z, then X/Y.
  Set: stores the current position. In the simulator, G30 starts at
  machine 0, 0, 0.
- Each move jumps in the simulator, in that order.

- While the machine is on (after Reset) and X, Y or Z isn't homed, the
  **Home** button blinks: orange `#ffab40` with dark text `#1b2333`,
  then its normal look, every 0.5 s.
- While homing, Home and the X/Y/Z Home buttons of the axes being homed are
  green `#3d9f6e` with dark text. Homing takes about 1.5 s in the
  simulator.
- Once all three axes are homed, the buttons look normal again.

## Machine setup (welcome, wizard, Settings → Setup)

- **Welcome** (first start, until answered): a frameless dialog titled
  "Welcome to Lyemna Controller", intro "Let's get your machine ready.
  You can change everything later in Settings › Setup.", then big
  left-aligned toggle buttons (min 620 × 70, `TOGGLE_STYLE`, 14 px, title
  line + one line of help): **Set up my machine**, **Open a
  configuration**, **Try the simulator**, and **Keep <ini name>** when a
  configuration other than the simulator is running. Under them the
  muted line "The E-stop stays hard-wired: the controller is not a
  safety device." and a **Later** button (right). In the web simulator
  Set up opens the wizard; Open and Keep can be left out.
- **Wizard**: a frameless dialog as big as the window (up to
  1840 × 960). Header: the title and one checkable chip per step
  (`TOGGLE_STYLE`, 34 px tall, "1  Machine" ... "10  Review"; tap = go
  there). Body: the 3D machine on the left (stretch), the step's page on
  the right (a scroll area 664 px wide, bordered). Footer: a status line
  (muted: "<name>: <type title>, <coordinates>"; `STATUS_MID` with ⚠
  and the first error; `STATUS_HIGH` when the description doesn't hold
  together), then Cancel (asks "Leave the setup? Nothing has been
  written."), Back, Next / **Write** on the last step.
- Pages: labels left, value buttons right (140 × 36, right-aligned
  text, tap = a prompt with its own keyboard; in the Desktop layout
  every such prompt has no keyboard, typed on the real one), combos 36 px, headings
  11 px bold muted capitals. The steps and their fields are listed in
  `docs/user/machine-setup.md`; speeds are shown per minute, stored per
  second. Machine types are five big toggle buttons (title + help line).
- 3D view: machine parts as boxes and cylinders (`shapes.py`), colours
  `MACHINE_PART_COLORS` (frame `#5d6778`, moving `#9aa4b5`, table
  `#424c5c`, tool `#d7deef`, motor `#2f6db5`, switch `#f2c94c`, stock
  `#f08a3c`, travel box edges `#3aa0e0`, highlight `#ff9f43`), the same
  in every theme, on the ncCam gradient background. Everything is
  opaque. Motors are in their axis colour (`AXIS_X_COLOR` `#e05a6e`,
  `AXIS_Y_COLOR` `#5ec26a`, `AXIS_Z_COLOR` `#5b9de0`); on Connection
  and Motors an orange (highlight) wire box 1.25 × the motor's size
  rings each motor of the step. The step's other parts (switches,
  travel box, tool) turn to the highlight colour. Motor and switch
  names (13 px bold `text_strong` on a solid `panel_bg` chip, a fixed
  size on screen) show over their part on those steps, drawn on top of
  everything; a switch's name sits outside the travel box
  (X switch: towards the front, Y switches: out to their side, Z:
  above). The travel box: `MACHINE_BOUNDS_COLOR` `#0699c7` edges
  (1.5 px, 2.5 px on Travel), no corner ticks, in the colour of the
  main 3D view's machine bounds. Dimension lines (always shown), as the
  Design view's sketch dimensions: `CAD_SKETCH_DIMENSION_COLOR`
  `#b07cff`, 1.5 px, a filled arrowhead at each end (tip on the
  extension line, 0.45 gap long, half width 0.325 of its length, in the
  extension lines' plane). X in front of the machine and Y right of it,
  both at the travel's floor, Z vertical at the travel's back left
  corner, each one gap (5 % of the machine's size) outside every part,
  with extension lines back to the travel box. The value ("X 1200 mm";
  inch: "X 47.24 in") in the middle of the line: 15 px bold
  `text_strong` on a solid `panel_bg` chip, centred, a fixed size on
  screen, drawn on top. "-X" / "+X" (Y, Z the same) 0.9 gap past the
  line's lowest / highest end, the same chip with the text in the axis
  colour. Home: `home.svg` 18 px tinted highlight `#ff9f43`, centred in
  a 26 px round `panel_bg` chip with a 1 px highlight border, at the
  point where every axis is at its Homing "position after homing"
  (clamped to the travel), on the travel box; hidden when that point
  is off the view. Motion: Travel, Motors and Review sweep one
  axis at a time across its travel (4 s there and back, eased); Homing
  moves each order group to its switch, then to its final position
  (1.6 s a step); others are still, Z at the top. Orbit and zoom with
  the usual mouse buttons / a finger; no pan (the pan button orbits).
- Write: "<file> is there already. Write over it? (The old files are
  kept as .bak.)" when needed, then "<name> written: <path>. Start the
  controller with it?" with Not now / At the next start / Start it now
  (the last only where the app can restart). The web simulator can show
  the ini / HAL text instead of writing.
- **Settings → Setup** (System group, replaces the placeholder): title
  "Setup", hint, buttons Edit in the wizard / New machine / Open a
  configuration / Use the simulator (38 px), then label / value rows
  under headings CONFIGURATION (Running, Next start), MACHINE, AXES (one
  row per axis and per motor), SPINDLE, PROBE, SAFETY, and NOT READ
  (`STATUS_MID` bullets) when something couldn't be read.

## Settings panel pages

- The panel opens on **Interface** the first time, then on the page
  shown last (kept across restarts and theme changes; key
  `settings_dialog/last_page`). Opening it for a page (the ATC, Probe
  or Plugins shortcuts) shows that page, which becomes the last one.
- Under the list of pages, at its bottom: **Reset to Default** (158 ×
  40, `BUTTON_STYLE`, 8 px under the list, `disabled_text` when
  disabled). It resets the page picked in the list, after the question
  "Put the <page> settings back to their defaults?" + "Tap Save to keep
  the defaults, or Close to keep your settings." (Sidebar: "This applies
  at once."), buttons Reset / Cancel. Enabled for Interface, Sidebar,
  Theme (the default UI and keyboard themes), 3D View (every tab: Visibility,
  view globals, colours, Tools: the built-in library's default bit /
  holder / stickout when there, transparency 25 %, holder hidden), Radial
  Menu, ATC (Manual mode), Probe, TLS and Logs (the default contact
  address); disabled for the others. The
  Interface, Radial Menu, ATC, Probe, TLS and Sidebar pages have no
  reset button of their own any more; the 3D View tabs keep theirs (one
  tab each).
- Each Settings page scrolls vertically inside the panel when it is
  taller than the panel (a short window): its rows never overlap. On the
  Interface page the scrollbar preview box is 120 px tall.
- **Design** (Display group, after 3D View; `design_settings_page.py`,
  saved by `design_view_config.py`): one tab, **Viewport** (`TAB_STYLE`),
  for the Design section's 3D view (the CAD Kernel's). An intro line,
  then a form, each field 34 px (`COMBO_STYLE`):
  - (No Panel Colour row: the panels over the Design 3D view take
    Settings → Theme → 3D View Panels, the machine view's choice. Its
    looks recolour everything floating over the Design 3D view: the
    sketch / feature panel, a dimension's value box, the Top / Front /
    Side / Perspective bar, the Orbit / Pan / Zoom column, the status
    line, the cursor's coordinates and the corner tools (the Model /
    Sketch toolbar keeps the theme's colours), from `CAD_PANEL_LOOKS`
    (theme.py): the theme's `panel_bg`, `button_bg`, `button_hover`,
    `border`, `text`, `text_strong`, `text_muted`, `disabled_bg`,
    `disabled_text` and `disabled_border` swapped for the look's (named
    colours too: the Blue theme's `text_strong` is `white`). Disabled
    colours: White `#eceef1` / `#8a919b` / `#cdd2d9`, Gray `#50555d` /
    `#9aa0a8` / `#646a73`, Dark `#161d2c` / `#5b6478` / `#232c3f`; Dark's
    others: panel `#101827`, button `#1b2333`, hover `#26314a`, border
    `#2c374d`, text `#cfd6e4`, strong `#ffffff`, muted `#7f8aa3`. The
    accent, the checked toggles and the coloured buttons (Finish Sketch
    green, Delete red) keep theirs, white text included. The dimension
    values' chips stay the theme's `panel_bg` in every look.)
  - Sketch Colour (0.64.0): Automatic (default: `#c6d0e0`, `#3a465c` on
    White) | White (bright) `#f2f4f7` | Soft white `#c6d0e0` | Gray
    `#929db1` | Yellow `#ffd84d` | Sky blue `#7fd3ff` |
    Dark gray `#1b2333` | Theme colour (`accent`), with swatches
    (`CAD_SKETCH_COLORS`): the sketch's lines and points, each over the same
    shape 2 px wider in `#0d1526` (`#ffffff` round a dark colour).
    Selection, hover and dimensions are drawn over them.
  - Sketch Line Thickness (0.64.1): 1 - 5 px in halves, default 1.5
    (shown from the Browser: 0.5 less, at least 1). Points: 3 + 2 x the
    thickness; selected lines +1.5, hover +1.
  - Dimension Colour: Violet (default, `#b07cff`) | Sky blue | Magenta |
    Yellow | White | Dark gray, with swatches (`CAD_DIMENSION_COLORS`):
    the dimensions' lines, arrows and values.
  - Dimension Text Size: 10 - 28 px (default 15); the break in the
    dimension line and the value's distance from it grow with it.
  - Toolbar: Bottom of the 3D view (default) | Top of the 3D view: the
    Model / Sketch ribbon (Select ... Constraint) under the view or
    above it, 3 px from it.
  - Properties Panel: Theme colour (default) | White: the floating
    properties panel (a sketch's options, a feature's values) and the
    dimension value popup, in the theme's colours or in the White look
    above. It no longer follows Theme › 3D View Panels, which colours
    only the buttons over the view.
  - Reset to Defaults (36 px, `BUTTON_STYLE`) at the bottom; the
    list's Reset to Default works for it too.
  Applied at Save, at once, in an open sketch.

## Problem window and Settings → Logs

The controller explains every problem it recognises in one window
(`widgets/problem_dialog.py`, a `FramelessDialog`, 900 px wide):

- Header: a round badge (36 px, `STOP_RED`, "✕" in `ACCENT_TEXT`), the
  title ("The controller could not start" at start, "The controller has
  a problem", "Something went wrong" for an uncaught error, "The
  controller closed by itself last time" after a crash) and "N problems
  found. Each one says what happened, why, and how to fix it."
  (`TEXT_MUTED`, 12 px).
- With several problems: one `TOGGLE_STYLE` chip per problem
  ("1. <title>", 34 px tall), the checked one shown.
- The problem: its title (15 px bold, `STATUS_HIGH` for an error,
  `START_LINE_ORANGE` for a warning), then sections WHAT HAPPENED, WHY,
  HOW TO FIX (numbered steps), WHERE (file and line, monospace,
  `START_LINE_ORANGE`). For a plugin's problem: "From the plugin “<name>”:
  its author gets the bug report."
- LOG: a read-only monospace view (12 px, `APP_BG`, at least 120 px, takes
  the remaining height) with the problem's lines highlighted in
  `STATUS_HIGH` (translucent) and scrolled into view.
- Buttons: Help (opens the Help page's manual at the troubleshooting
  section; disabled when there is none), Send Bug Report (accent),
  Save Report, Copy, then Close (Quit at start) on the right. A status
  line (`START_LINE_ORANGE`) says where the report was saved, or that the
  address was copied when no mail program opened.

Settings → Logs (`widgets/logs_settings_page.py`): PROBLEMS FOUND (one
row per problem: "●  <title>  (<where>)" in its colour + Details, or
"None: nothing in this run's log needs your attention."), LOG with
All / Warnings / Errors toggles and Refresh, the log view (260 px) and
"Log file: <path>", BUG REPORTS with "Send to" (an e-mail field, default
contact.lyemna@gmail.com, checked at Save), Report a Problem… and Save
Report. With Developer mode: SIMULATE A PROBLEM with HAL file error,
EtherCAT master off, EtherCAT permission, Plugin error, Python error and
Crash (closes the app; refused while the machine is on).

For the simulator: the window can be shown with the sample problems
(`cnc_ui/problem_samples.py`) and their texts from `cnc_ui/diagnosis.py`.
Send Bug Report opens a `mailto:` link; nothing is sent by the page.

## Screen layout (Settings → Interface)

- First on the Interface page: the title "Screen layout" (bold), a grey
  11 px hint, then two toggle buttons, at least 150 × 40 with padding
  6 px 14 px: **Landscape** (the default), **Portrait (kiosk)** and
  **Desktop (mouse)**. They are saved per visitor and applied at Save.
- **Landscape**: the layout described elsewhere in this spec.
- **Portrait (kiosk)**: one column the full width of the window (made for
  1080 × 1910), from top to bottom:
  1. the top bar;
  2. the 3D view, and the ncCam / Design / Zones views in its place;
  3. Spindle / Feed / Main;
  4. the sidebar buttons in one row: 64 px tall, each button the same
     width (at least 64 px), icon above the label, Shutdown last;
  5. the page. On the Machine page the position DRO and the jog section
     share one row (DRO on the left, as tall as the jog section, its rows
     spread over that height), and the jog groups sit 8 px apart (the
     DRO takes the extra width). With the on-screen keyboard **Off**, the
     DRO sits above the jog section instead, as in landscape;
  6. the keyboard (270 px tall) or its Show button.

  The 3D view (with Spindle / Feed / Main) and the page (with the
  keyboard) share the rest of the height 5 : 4; a
  taller page scrolls. Help's Fullscreen and the 3D view's fullscreen hide
  the same parts as in landscape.
- **Desktop (mouse)**: the Landscape arrangement, the whole UI at 0.8
  (the controller runs Qt at QT_SCALE_FACTOR 0.8: every size, position,
  icon and border width together; in the browser, CSS `zoom: 0.8` on the
  app root, or every px value times 0.8). Small text is raised so it
  shows at least 11 px on the screen, never larger than in the touch
  layouts: a font of f px becomes max(f, min(13.75, f / 0.8)) px before
  the 0.8 (11 px captions show at 11, 13 px sidebar labels at 11, 16 px
  titles at 12.8). Differences from Landscape:
  - 3D views (machine and the CAD Kernel's Design view): Top / Front /
    Side / Perspective and Orbit / Pan / Zoom are icon-only
    buttons, all 40 x 36 with a 22 px icon (`view_top.svg`,
    `view_front.svg`, `view_side.svg`, `view_perspective.svg`,
    `orbit.svg`, `pan.svg`, `zoom.svg`); the name
    goes into the tooltip ("Orbit: Orbit the camera around the scene").
  - Play bar: 520 px wide, buttons 40 px tall; Play / Pause / Stop 84 px
    wide with the label beside a 20 px icon; the folder button 40 x 40,
    the close button 30 x 30.
  - Tool rack: at its touch size on the screen (every size / 0.8 before
    the 0.8 scale): slots 47 px tall, 125 / 362 px wide.
  - No on-screen keyboard and no Show Keyboard button, whatever the
    On-screen keyboard setting; its buttons on the Interface page are
    disabled while Desktop is picked, with the hint "Not used in Desktop
    (mouse): it has a real keyboard. The choice below is kept for
    Landscape and Portrait."
  - The layout hint ends "Arranged at Save; Desktop's size and icons
    come at the next start." Choosing or leaving Desktop changes the
    arrangement at once (keyboard, pages width); the 0.8 size, the icon
    buttons and the Play bar come at the next start, announced by the
    zoom note above ("Zoom 100 %  -  the new size comes at the next start
    of the controller", Restart now). Only when the system sets the scale itself
    (QT_SCALE_FACTOR) an info window "Screen layout" says: "The layout is
    arranged now. Its size stays as it is: this computer sets the
    controller's scale itself (QT_SCALE_FACTOR)."
  - The screen turns back to normal as for Landscape.
- HAL page, file list under Save / Save as / Undo / Revert: 14 px in the
  text colour (was the 12 px grey caption), every layout.
- A layout change is live, under a second, even while a program runs:
  the same widgets rearranged (only the sidebar is made again, a column
  or a row, same button checked); the 3D view keeps its scene and camera,
  the loaded program, page and logs stay.
- When the layout changes, the window is resized for it, inside the
  screen's free area: up to 1910 × 1010 for landscape; the whole free
  area for portrait (it follows the screen when its size changes). A
  maximized or fullscreen window keeps its size. The app starts
  maximized; its 3D view starts empty (no demo path) until the default
  program `lyemna.nc` loads.
- **Compact portrait**: when the screen is narrower than the full
  portrait (about 1058 px: the top bar's and the button row's widths),
  the row hides **Settings** and **Help**, and the top bar shows them as
  two 40 × 34 tool buttons at its right end, after the clock (icons
  `nav_settings.svg`, `nav_help.svg`, 22 px, toggle style; Help shows
  checked while the Help page is open, Settings opens the Settings
  window). The top bar then hides the version and the machine name, and
  tightens: the gaps after Problems and around the unit become 4 px, the
  CPU label's and the clock's side padding 4 px (from 10), the logo
  chip's side margin 2 px (from 5), and the unit button reads just `mm`
  / `inch` (no "Unit:"). The full top bar is about 1267 px, so a
  1080 px portrait screen is always compact; compact it is about
  1033 px.
- **Portrait: turn the screen**: under the layout buttons, the title
  "Portrait: turn the screen" (bold), a grey 11 px hint, and three
  toggle buttons, at least 120 × 40: **Don't turn** (the default),
  **Turn left**, **Turn right**. Saved per visitor, applied at Save. The
  web simulator can't turn the visitor's screen: show the buttons, and at
  Save with Turn left / right and Portrait, show the question dialog
  "Screen turned" / "Keep this screen orientation? It turns back in N s."
  (N counting down from 15 each second; buttons **Turn Back** and
  **Keep**; at 0 it closes as Turn Back) without turning anything.

## On-screen keyboard (Settings → Interface)

- Under the scrollbar preview: a "On-screen keyboard" title, a grey hint,
  then three toggle buttons (`TOGGLE_STYLE`, 150 × 40 px min): **Always
  shown**, **When typing**, **Off (I have a keyboard)** (default). Saved
  per visitor, applied at Save.
- Always shown: as before (hide key, then the keyboard button under the
  pages brings it back).
- When typing: hidden and no Show button; it appears when a field to
  write in (not read-only text) gets the focus, the field is scrolled
  into view, and it hides 250 ms after the focus leaves the fields (not
  while a finger / mouse button is down).
- Off: no keyboard and no Show button. In landscape, a 12 px slider
  (`border` colour, 40 px shorter than the column at top and bottom)
  between the 3D view column and the pages: drag it to set the pages'
  width, 550-1400 px, remembered per visitor: one width for all
  pages, Design its own. Both start at their minimum (550 px; Design's 3D
  panel 360), the 3D view as large as possible. In the other modes the
  pages stay 850 px and the slider can't be dragged.
- Calculator page in a narrow column: below the width the keys plus the
  280 px History / Saved panel need (about 722 px), the panel goes under
  the keys, full width and 300 px tall.

## Position DRO (Machine / Workspace / DTG)

- The row names use the numbers' font, smaller: monospace, 14 px, bold,
  `text` (the numbers are 20 px).

## Sidebar Shutdown button

- 72 px tall, the same as the bottom panel's Dust air button (the section
  buttons stay 52-60 px).
- Tapping it, or closing the window, first asks: a question dialog
  titled "Shut Down" with **Cancel** and **Shut Down** (red,
  destructive). The text is "Close the controller? LinuxCNC stops with
  it." While a program runs, it is "A program is running. Closing the
  controller stops LinuxCNC and the program. Close anyway?" Cancel and
  Esc keep the controller open.

## 3D view mouse buttons (Settings → Interface)

- Under the scrollbar width: "3D view mouse buttons", a hint, then three
  toggle cards (one checked, `accent`), each three lines:
  - "Middle: Orbit / Left: Pan / Right: Zoom"
  - "Middle: Zoom / Left: Orbit / Right: Pan"
  - "Middle: Pan / Left: Orbit / Right: Zoom" (default)
- Applied at Save to both 3D views, for the mouse only. The wheel always
  zooms. A touch drag does what the Orbit / Pan / Zoom buttons over the 3D
  view say (Orbit by default); the preset never changes those buttons.
  The preset applies in **Orbit** mode only: with Pan or Zoom selected on
  screen, a left mouse drag pans or zooms (like a finger); middle and
  right keep the preset.
  Reset to Defaults also resets this choice.

## HAL editor (Settings → Interface)

- After the 3D view mouse buttons: "HAL editor (advanced)", a hint, then
  two toggle buttons **Off** (default) / **On** (120 × 40 min, `accent`
  when checked).
- Hint when allowed: "Adds the HAL section: the machine's HAL files as
  nodes and wires, live values, and editing (saved with a .bak). For
  setting up a machine; a wrong HAL file can stop it from starting.
  Applied at Save."
- When the machine's ini doesn't allow it (production machine): both
  buttons disabled, Off checked, hint "Not available on this machine: its
  ini file doesn't allow it ([DISPLAY] HAL_EDITOR = YES)."
- At Save the screen is rebuilt with or without the HAL sidebar button
  (12 or 13 section buttons); if the HAL section was open it goes back to
  Machine. Reset to Defaults turns it Off.

## Tools page and tool library (sidebar → Tools)

### Layout

- The Tools page has two tabs (`TAB_STYLE`): **Tool Table** and
  **Library**.
- **Tool Table**: columns Tool, Pocket, Diameter, Length, **Bit /
  Holder**, Name.
  - The Bit / Holder cell has a 30 px icon of the bit, then "<bit name> ·
    <holder name>", or "Default · <holder>".
  - Header: "Tool Table" (bold 14 px) and the "In the rack" legend; the
    file's path only in the title's tooltip.
  - Buttons in two rows. Row 1: **Add** (plus icon), **Remove** (red,
    trash icon), **Rename** (pencil icon), then **Save** (green, floppy
    icon) at the right end; icons 18 px, white on the red / green buttons
    (`colored_text`). Row 2: **Bit & Holder…**, rack, Load, Store,
    Unload, Revert.
  - Unsaved edits: leaving the Tools section (another sidebar button,
    Settings, or closing) opens a question dialog "Unsaved Tool Table",
    text "The tool table has unsaved changes. Please save the table or
    cancel the modifications.", buttons Back (stay), Cancel modifications
    (revert, then go) and Save (default; save, then go). The sidebar keeps
    Tools checked on Back. The Library tab doesn't ask.
- **Library**:
  - "Tool Library" with "N bits · M holders";
  - filter toggles All / Milling / Hole making / Cutting / Probe /
    Holders (`TOGGLE_STYLE`), then a search field;
  - buttons in two rows. Row 1: **New…** (plus icon), **Edit…** (pencil
    icon), **Delete** (red, trash icon), then Import… at the right end.
    Row 2: Duplicate, Set as Default, Add to Tool Table. Icons 18 px as
    on the Tool Table tab;
  - the list, rows 40 px high with 32 px icons. Bits: Bit, Type, Ø,
    Flutes, Flute L, Length, Vendor. Holders: Holder, Segments, Height,
    Max Ø, Vendor. The default bit or holder is bold, with "· default";
  - on the right, a 200 px side view (below) and the details: type,
    material, angles, shank, product id, "Used by T1, T3".
- **New…**: a dialog with 150 × 86 icon buttons by category, the icon
  above the name: Milling, Hole making, Cutting, Probe, Holders.
- **Bit editor**:
  - on the left, Type (combo with icons), Name, then one value button per
    size, each with a grey hint under it: Diameter, Flutes, Flute length,
    Shoulder length, Shank diameter and Overall length; Corner radius for
    bull nose; Tip angle and Tip diameter for V-bits; Tip angle for drills;
  - then Material, Vendor and Product id;
  - on the right, a 260 × 520 side view.
- **Holder editor**: Name, Vendor, Product id, then segment rows ("1",
  Height, Lower Ø, Upper Ø, a red ✕), Add Segment, and the side view.
- **Bit & Holder** (per tool): Bit and Holder combos (first entry
  "Default (…)"), Stickout (Default checkbox + value), "Set the tool's
  diameter and name to the bit's" (on), and the side view of bit +
  holder.
- **Settings → Theme → 3D View Panels** (between Interface and
  Keyboard; the same 294 px cards, three per row, as the other
  sections): hint "Colour of the view and Orbit / Pan / Zoom buttons
  over the 3D views, and of the Design view's panels: White stands out
  on the dark themes, Dark on the White theme. Applied with Save." Cards: Theme colour | Gray | White (default) |
  Dark (the default's label reads "White (default)"; the Design view
  takes the same default). Each preview (270 × 135) is a small 3D view in the current
  theme's `app_bg` with grid lines and two path lines, the four view
  buttons along the top (the last on the accent), View and fullscreen
  at the top right, three Orbit / Pan / Zoom buttons on the left (the
  first on the accent) in the look's `button_bg` and `border` (Theme
  colour: the theme's own); View, fullscreen and five tool slots on the
  right always in the theme's `button_bg` / `border` / `text`. The
  same looks and colours (`CAD_PANEL_LOOKS`) also apply to the Design
  view's floating panels (see Settings → Design). Applied at Save to the
  machine 3D view's Top / Front / Side / Perspective bar and Orbit / Pan
  / Zoom column only: the theme's button, hover, border,
  text and disabled colours swapped for the look's. A checked button
  stays on the accent with its theme icon; the other icons take the
  look's text colour. The Clear / View ▾ / fullscreen buttons, the tool
  slots, the coordinates, Play bar, Job Progress, legend and workspace
  panels always keep the theme's colours.
- The machine 3D view's view bar, Clear / View / fullscreen bar and
  Orbit / Pan / Zoom column have no background of their own, in every
  look: only their buttons show over the scene, and the scene shows in
  the gaps between them (between Clear, View and fullscreen).
- No Fit or Reset button in the machine 3D view's column or the Design
  view's (Orbit / Pan / Zoom, then the Design view's 123 after an 8 px
  gap): a view button frames the program / part already. **Double tap
  on Perspective**: the machine view turns to Perspective and frames the
  whole machine travel box (the ini's axis limits, shown or not, 1.12×
  padding); the Design view turns to Perspective and frames the part
  together with the origin planes (0 to the plane size on each axis).
  The tooltip says so ("…; double tap: the whole machine"). The radial
  menu keeps its Fit (the program in the current direction).
- **Settings → 3D View → Camera** (third tab, after Visibility and
  Global, before Colors):
  - Intro: "How fast the 3D views orbit, pan and zoom, and whether they
    move smoothly: with Smooth Camera on, the view glides on after you
    let go of a quick drag, and a wheel zoom eases in."
  - Rows (34 px number fields with " %", combo): Orbit Speed, Pan Speed,
    Zoom Speed (25-300 %, step 25, default 100); Smooth Camera "On
    (glide and eased zoom)" (default) / "Off (stops with the mouse)";
    Glide After Release (0-100 %, step 10, default 40; disabled while
    Smooth Camera is Off). **Reset to Defaults** at the bottom.
  - Applied at Save to every 3D view (machine, ncCam, Design), no reload.
  - Behaviour at 100 %: orbit 180° across the view's width (elevation
    within ±85°, horizon level), pan follows the pointer, wheel 1.21× a
    notch. Smooth: the wheel zoom eases in (time constant 0.05 s); after
    a release still moving (last move ≤ 0.06 s old, ≥ 40 px/s over the
    last 0.1 s) the orbit / pan glides on, speed × exp(-dt / tau) with
    tau = 0.05 + 0.45 × glide/100 s, stopping under 15 px/s. A press, or a
    view button moving the camera, stops the glide. Timed by the clock,
    not frames.
- **Settings → 3D View → Colors** (fourth tab, after Visibility,
  Global and Camera, before Tools):
  - The intro reads "Path colours in the 3D views, for the <theme> theme.
    Tap a colour to change it. Applied at Save."
  - One row per colour: label, a 96 × 36 swatch filled with the colour
    (2 px border: `accent` when changed, `border` at the default), and a
    **Default** button (disabled at the default).
  - Rows: Feed (G1, G2 / G3), Rapid (G0), Plunge (Z only), Already run,
    Selected line, Out of travel / in a zone, Tool change trace, TLS
    trace, Jog trace.
  - Under the rows: **Reset to Defaults**.
  - A tap on a swatch opens a colour picker.
  - Save stores the colours per theme and per visitor, then redraws the
    path, the traces and the legend.
  - The UI's orange (`#ffab40` on Start from line, Home, the badges)
    doesn't follow the rapid colour.
- **Settings → 3D View → Tools** (fifth tab of the 3D View page,
  after Visibility, Global, Camera and Colors; no longer in the Machine group): Default bit
  (or "Plain flat end mill"), Default holder (or "No holder"), Default
  stickout (30 mm), **Tool transparency**, and a side view.
  - Tool transparency is a slider from 0 to 90 % (default 25), in steps of
    5, with the value as "N %" on its right and a grey hint below.
  - The side view draws the tool at that opacity.
  - On Save, the tool in both 3D views takes opacity 1 − N/100 (0 % is
    solid, 90 % almost invisible).
  - Checkboxes (here and on every page): a 20 × 20 px box, radius 4,
    2 px border `text_muted`, fill `button_bg`; ticked: fill `accent`,
    border `accent_hover`. Label `text`, 10 px from the box.
  - The 3D tool is one outer shell: no faces inside it (the bit stops at
    the holder's bottom), back faces not drawn, so a transparent tool
    shows only its outer surface.
  - Below it, a checkbox "Show the holder in the 3D views" (off), with the
    grey hint "Off: only the bit is drawn, which leaves more of the part
    in sight." Off, the side view and both 3D views draw the bit without
    its holder (on Save).

### Drawing

- Side view: `app_bg`, a `border` frame, a grid from the tool's axis and
  tip (minor `grid_minor`, every 5th `grid_major`), the axis and the tip
  line in `text_muted`, and "□ = N mm" bottom right.
- A tool is solids of revolution:
  - flutes `#f5a623`;
  - shank `#a3abb5`;
  - holder `#408cd9`.
- Each part is shaded left to right, lighter (135 %) to darker (160 %),
  with a darker edge. The holder is drawn over the shank.
- Shapes, tip at the bottom:
  - flat: square end;
  - ball: half sphere;
  - bull nose: rounded corners;
  - V-bit and drill: a cone of the tip angle (V-bits with a small flat);
  - plasma and laser: a nozzle;
  - probe: a ball on a thin stylus.
- A step to a wider shank is 45°. A holder is its segments' cones and
  cylinders.
- Bit icons show only the bottom 3 × D (whole for probe, plasma and
  laser).
- In both 3D views the tool in the spindle (and ncCam's playback tool) is
  the same shape in 3D, with the same three colours. It changes with each
  tool change.

### Behaviour

- A tool with no bit of its own is drawn with the default bit at the tool
  table's diameter, in the default holder.
- Stickout is clamped between the bit's flute length and overall length.
- Edits in the library and in Bit & Holder save at once. Diameter and name
  copied into the tool table wait for the table's Save.
- Delete asks first, and names the tools that go back to the default.
- Import (the simulator can skip it, or accept a Fusion 360 `.json`)
  shows "N bits and M holders from <file>", what was skipped and why,
  then Add / Cancel.
- Built-in library:
  - bits:
    - flat Ø3, Ø4, Ø6 (1F and 2F), Ø8 3F;
    - ball Ø3, Ø6;
    - bull Ø6 R1;
    - V-bits 90° and 60°;
    - surfacing Ø22;
    - drills Ø3, Ø5, Ø6;
    - spot drill Ø6 90°;
    - probe Ø2;
  - holders: ER11 to ER32 nuts, ISO20 ER16, ISO30 ER20 and BT30 ER20;
  - defaults: Ø6 2F flat end mill, ER16 collet nut, 30 mm.

## Projects (Design and ncCam): top bar, tabs, Start page

### Top bar in Design and ncCam

In these two sections the top bar's machine name and newest-problem
label hide, and so do the right-hand readouts (Problems, CPU, RAM, unit,
MPG, Probe, TLS, Wi-Fi, Bluetooth, clock), and the version moves to the
right end in their place ("V1.0.1", `text_color`, weight 500, padding
0 10 px; no machine name in these sections). After the brand, left to
right, 3 px apart (Start is not in this row: it
sits right after the Lyemna brand chip, before the version label, shown
only in these two sections):

- **File** (`BUTTON_STYLE`, 34 px tall, padding 2 × 12 px, weight 600, no
  menu arrow). Its menu (`MENU_STYLE`, themed icons 16 px): New Part
  `Ctrl+N` (`new_file.svg`), Open… `Ctrl+O` (`open.svg`), Import…
  (`import.svg`) | Save `Ctrl+S` (`save.svg`), Save As… `Ctrl+Shift+S` |
  Close Project `Ctrl+W` (`close.svg`), Start Page (`home.svg`); the keys
  shown on the right. With the CAD Kernel installed and a project open,
  **Export STEP…** (no icon, disabled while the kernel is busy) between
  Save As… and Close Project, in its own separated group. Save, Save As and Close are disabled on the Start
  page. The keys work whenever the strip shows (not Ctrl+Z / Ctrl+Y:
  those stay with the views).
- **Save**, **Undo**, **Redo**: 40 × 34 icon buttons (`save.svg`,
  `undo.svg`, `redo.svg`, 20 px; `BUTTON_STYLE` as QToolButton, padding
  2 px). Undo / Redo follow the 2D page's history (disabled when empty);
  with the 3D view shown they stay enabled and step the 3D view's own
  history (the sketch's while sketching), as Ctrl+Z / Ctrl+Y there.
- a 1 × 22 px `border` line, 4 px each side;
- (**Start**, after the brand: a toggle, `TOGGLE_STYLE`, padding
  2 × 10 px, `home.svg` 16 px, 34 px tall, checked while the Start page
  shows;)
- the **project tabs**: one per open project, text the project's name
  (cut at 26 characters with "…"), " *" while unsaved, then a ✕ button
  (24 × 24, transparent, `text_muted`, `status_high` on hover / press,
  14 px bold). Tab: 30 px tall, max 240 px, padding 0 4 0 12 px, radius
  4, 2 px apart; selected: `button_hover` background, 1 px `border`,
  `text_strong` bold; others transparent, `text_color`. On the Start
  page no tab looks selected. Tabs scroll (30 px arrows) when there is
  no room.
- **+** (40 × 34, `add.svg`): a new part; right after the last tab.
- the rest of the room;
- in Design only, the **Browser toggle** (40 × 34, `TOGGLE_STYLE`,
  padding 0, `panel_right.svg` 22 px, checked by default; tooltip "Show
  or hide the Browser (right of the 3D view)"): unchecked hides the
  pages column (the Browser) in Design, for a wider 3D view and graph;
  the choice is kept while the app runs (theme changes included);
- then the version.

### Tabs

- New Part names the project "Untitled", then "Untitled 2", … (the first
  free). At most 20 tabs (an error says to close one).
- A tab keeps its own design, Undo / Redo (100 steps) and selection; the
  2D page and the 3D view show the current tab's. Picking a tab from
  ncCam switches to Design.
- Closing a tab with unsaved changes asks "“name” has changes that aren't
  saved." with Cancel / Don't Save / Save (default). Closing the shown
  tab shows its right neighbour (else the left one, else Start).
- Quitting with unsaved projects asks "… Quit without saving?" (Quit /
  Cancel).

### Start page

Shown in Design while no tab is (at first, after the last tab closes,
and from Start); the left column shows it and the pages column hides.
Background `app_bg`.

- Left menu, 230 px, `panel_bg`, 1 px `border` on its right, padding
  10 × 8 px: "‹  Back to <project>" (only with a project open: shows it),
  **Start** (checked: `accent` background, `accent_text` bold), New part
  `Ctrl+N`, Open… `Ctrl+O`, Import…, a 1 px `border` line, Save
  `Ctrl+S`, Save As… `Ctrl+Shift+S` (disabled here). Items 36 px tall,
  radius 4, `text_color`, the keys right-aligned 11 px `text_muted`;
  hover `button_hover`; disabled `text_muted` (keys `border`).
- Body (scrolls; margins 28 / 22 / 28 / 28 px): "Start" 26 px bold
  `text_strong`; "Make a new part, open a recent project, or start from
  a sample." `text_muted`; then three headings (17 px bold), each over a
  grid of cards (12 px gaps; as many columns as fit at the card's
  minimum width, every column the same width):
  - **New** (cards at least 210 px wide, 64 px tall): a 30 px icon and
    title (bold `text_strong`) over a line (12 px `text_muted`): New part
    (`part.svg`) "A part: 2D drawing, 3D features or nodes · mm"; New
    assembly (`assembly.svg`) "Parts placed together"; New drawing
    (`drawing.svg`) "Sheets of a part's views"; Open… (`open.svg`) "A
    project (.lyp) or a design (.lyd)"; Import… (`import.svg`) "A design
    file into a new project, or a STEP part into ncCam". New assembly and
    New drawing are disabled, with a "Soon" chip (`accent` background,
    `accent_text`, 11 px bold, radius 3) and the tooltip "Coming in a
    later version".
  - **Recent** (cards at least 290 px): the last 12 projects opened or
    saved, newest first; "Projects you open or save appear here."
    (`text_muted`) when none.
  - **Samples**: Mounting Bracket (classic), Mounting Bracket (Nodes)
    (the same part as a node graph: Width 120, Depth 80, Thickness 10,
    Boss diameter 36, Boss height 14, Bore diameter 16; holes Ø8 12 mm
    in, corners R8 (the node one: its outline Rectangle's fillet; its
    outline, holes and bore three branches of one sketch joined by a
    Merge Sketches "Outline and holes", one Plate extrude; the boss a
    Circle with ring (boss − bore) / 2 extruded as its own body; plate
    and boss both wired into the Part "Mounting bracket"), a 1.5 mm chamfer round the top outline and 0.8 mm
    on each hole's top rim (the classic one has the same); User Data sliders Width 60–300, Depth 40–200,
    Thickness 4–30 step 0.5, Corner radius 1–15 step 0.5, Hole diameter
    3–14 step 0.5, Edge chamfer 0.2–4 step 0.1, Hole chamfer 0.2–2
    step 0.1, Boss diameter 20–60, Boss height 2–40, Bore diameter
    4–30 step 0.5), sorted by name.
- Cards: `button_bg`, 1 px `border`, radius 6; hover `button_hover` with
  an `accent` border; pressed 2 px `accent` border. A project card: its
  picture in a 175 px tall `app_bg` box (radius 4; the part icon 56 px
  when it has none), then the name (bold `text_strong`) and lines (12 px
  `text_muted`): a recent project's "folder/file.lyp" and "Saved
  YYYY-MM-DD HH:MM" (local time); a sample's description and its
  modelling ("Classic modelling", "Nodes" or "2D part"). Tapping a
  sample opens an unsaved copy (Save asks for a name).

### Project file (.lyp)

JSON, written atomically, at most 8 MB: `format` "lyemna-project",
`version` 1, `kind` "part" (assembly / drawing are refused as "can't open
yet"), `name`, `description`, `created` / `modified` (ISO 8601 UTC,
empty in samples), `app_version`, `view` ("2d" / "3d"), `modeling`
("classic" / "nodes" / "2d", informative), `design` (the part designer's
design, model3d included: classic features and the node graph), and
`thumbnail` (base64 PNG, at most 512 KB and 1024 px a side; saved at
480 × 300 at most, from the view shown). In the browser, keep the same
format so a file saved on the controller opens on the website and back.

## Part designer (sidebar → Design)

### Layout

- **Design** replaces **Drawings** in the sidebar (icon `nav_design.svg`), between
  Plugins and ncCam. Its page is the designer, in the right column; the
  left column shows the 2D drawing while it is open. ncCam's Model step
  keeps a **Design a Part…** button that opens this section.
- Right column, top to bottom:
  - "Design a Part" with a name field (the project's name: renaming it
    renames the tab); New / Open / Save / Undo / Redo are in the top
    bar (see "Projects (Design and ncCam)");
  - **PLATE**: Width X, Depth Y, Thickness Z (mm);
  - **ADD**: a shape combo (Rectangle, Circle, Slot, Polygon, Polyline) and
    + Pocket, + Through cut, + Hole, + Island, + Outline;
  - **FEATURES (cut in this order)**: one row per feature ("1. Pocket ·
    60 × 44 · 6 mm"), the text in the feature's colour; Up, Down,
    Duplicate, Hide / Show, Delete (red);
  - the selected feature's card: its values in a 3-column grid, Place
    buttons, depth / Through, Pattern (None / Linear / Circular) with its
    values, Mirror left-right / front-back toggles;
  - 3D sketch: the cursor's coordinates ("41.50 mm, -12.00 mm", 18 px
    right and 6 px below the pointer) and the status line (bottom right)
    are chips: `panel_bg`, 1 px `border`, radius 4, `text_muted` 12 px,
    padding 1 × 5 px; no chip when there is no status text;
  - Esc while placing: placing stops, a polyline's points added since
    "Add points on the drawing" are removed, and the message line says
    "Drawing cancelled." (`text_muted`). In 3D (plugin 0.19.2), the first Esc drops
    the sketch entity being drawn ("Drawing cancelled.", the tool stays);
    Esc with nothing being drawn switches to the Select tool (the
    toolbar's Select button checked; no message), or, picking a plane
    after New Sketch, cancels it ("New Sketch cancelled.");
  - a red message line for refused values;
  - the footer: Send to ncCam (green, right), which switches to the ncCam
    section.
- With the CAD Kernel plugin:
  - Plugin 0.27.0 (experimental): **Nodes**, since plugin 0.54.0 a
    Workspace. The Model toolbar's first group is **Workspace**: a big
    tool button showing the workspace in use ("Design" with
    `design.svg`, a set square and pencil, or "Nodes" with `node.svg`;
    no menu arrow) and, under it, "Workspace ▾" (the group's name as a
    button: 11 px `text_muted`, transparent, padding 1 × 6, radius 4; on
    hover, press or while open `text_strong` on `button_hover` with a 1
    px `border`). Both open one `MENU_STYLE` menu, one checked: Design
    (`design.svg`, default; tooltip "The 3D tools: sketches, extrudes,
    fillets…"), Nodes (`node.svg`), "Drawing  (Soon)" (`drawing.svg`,
    disabled, tooltip "Coming in a next step."). The Sketch group's
    name is "Sketch ▾" the same way: Sketch (`new_sketch.svg`, as a tap
    on New Sketch) and "3D Sketch  (Soon)". Nodes' tooltip "Nodes (experimental): make the part with a
    graph of nodes (Plane → Sketch → Rectangle → Extrude), numbers wired
    into sizes"), checked while the graph shows. The graph's top-right
    row (Arrange, View ▾) ends with **Quit Nodes** (36 px tall, `#e4e7ec`
    = `brand_bg`, text `brand_text` weight 600, 1 px `border`, radius 4,
    padding 0 14 px; hover: `accent` border; pressed: 2 px `accent`
    border; tooltip "Back to the Design workspace and its 3D toolbar"),
    which turns Nodes off, then **Full screen** (40 × 36, `TOGGLE_STYLE`,
    padding 0, `fullscreen.svg` 20 px, `fullscreen_exit.svg` while on;
    tooltip "Full screen: the graph in the whole window" / "Leave full
    screen"): on, the 3D view above the graph hides and the top bar,
    sidebar and pages column hide as for the machine view's fullscreen;
    off, or Quit Nodes, puts them back. The Design graph starts with
    View ▾ › Map and View ▾ › Details off (the HAL graph: both on). The
    Browser / User Data / Claude tab row draws no base line. The
    Design 3D view's navigation column has no background (cut to its
    buttons). The status line is under the graph (0.54.0: on
    a node's problem, red "<problem>  (the part shows the nodes that work,
    without it and the nodes after it)", and the part and the Browser are
    built from those nodes; no Rebuild button). On (0.27.1),
    the 3D view stays on top and the Nodes view takes the Model / Sketch
    toolbar's place under it, in a vertical splitter (handle 10 px,
    `border` colour, margin 3 × 120 px; 3D view 45 %, graph 55 %, graph
    at least 220 px); the toolbar is hidden until Nodes is off. The Nodes
    view is the HAL section's node canvas
    (same cards, wires, grid, map, details box and menus) with the
    design's nodes, and a status line under it (12 px, `text_muted`, or
    `status_high` for a problem, on `panel_bg`, padding 4 × 8). Pin
    colours: number `#3ccf8e`, plane `#e8a37c`, sketch `#4fb3d9`, body
    `#c8d4e8`, option `#b392f0`. Node types (inputs → outputs, values):
    Number (value 10 → out), Add / Subtract / Multiply / Divide (a, b →
    result), Plane XY / XZ / YZ (→ plane), Offset Plane (plane, distance
    10 → result), Sketch (plane → sketch), Rectangle (sketch, width 40,
    height 20, x 0, y 0, fillet 0, chamfer 0, selection (corners, not
    required), points → result; plugin 0.54.0: fillet / chamfer round or
    bevel its corners, all four or the wired Corner Selection's numbers,
    1-4 counter-clockwise from the bottom left, 5-8 the second copy's;
    both above 0: "fillet or chamfer: set one of the two (the other 0).";
    a number past its corners: "selection: corner N: this node has M
    corners."), Circle (sketch, diameter 20, x 0, y
    0, ring 0 (plugin 0.54.0, −10000..10000: not 0, a second circle of
    radius r + ring round the same centre, outside above 0 (no limit),
    inside below 0; ring ≤ −r: "ring: N leaves no hole in a D circle:
    keep it above −R.") → result), Merge Sketches (plugin 0.54.0; one sketch input that takes
    several wires, drawn as a tall slot (a capsule 2r wide, 3.6r high,
    along the card's edge) instead of a round dot → result: every shape of the sketches wired in, in the
    order wired, each once, on the first one's plane; fewer than two
    wires: one wire passes the sketch on as it is; Remove Connection
    on one of its wires removes only that wire; `merge_sketches.svg`, two shapes joining
    into one; sketches on two planes: "the sketches are on different
    planes: merge sketches of one plane."), Extrude (sketch, distance 10, target body, operation
    join / cut / intersect → body), Combine Bodies (plugin 0.54.0,
    Features: one body input with several wires, drawn as a slot →
    result, one body named after the node; one wire passes that body on; `combine_bodies.svg`, two blocks into one;
    eye on), Part (body, several wires: the part's one body, named after
    the Part node, the Browser's only body; not listed under Features). Plugin 0.45.0: Sketch
    Fillet / Sketch Chamfer (sketch, radius 2 / distance 1, corners all
    / last / numbers, numbers "" → result) under Add Sketch, Fillet /
    Chamfer (body, radius 2 / distance 1, edges side / start / end /
    feature / all / numbers, numbers "" → result) under Add Features,
    with the Browser's sketch_fillet / sketch_chamfer / fillet / chamfer
    icons; the numbers pin's value is text ("1-3, 5", tidied on Enter).
    Plugin 0.51.0: **Construction** under Add Sketch (icon project):
    sketch, shapes last / all, keep convert / copy, offset 0
    (-10000..10000, negative inside), at corners / centres / all →
    result, points. convert: the shapes become construction; copy: a
    construction copy is added; a non-zero offset adds the offset copy
    as the guide. Construction entities are never profiles. points: the
    guide's points (corners: rect corners, line / arc ends; centres:
    circle / arc / rect centres), each once. Pin colour points
    `#9ad94f`. Rectangle and Circle get a last input **points**
    (optional): wired, the shape is drawn at every point, moved by its
    x, y; at most 400 shapes in a sketch ("a sketch has at most 400
    shapes." otherwise). In the 3D view a node sketch's guides are
    drawn dotted (marks 1/120 of the guides' span, gaps 1.6 × that, 2
    px) in `#9ad94f`, with 9 px dots in that colour at every guide
    point; the shapes stay accent blue.
    The 3D view's nav column gets a checkable **123** button under Reset
    (`TOGGLE_STYLE`, 12 px text; Desktop: the icon buttons' size, 10 px
    text): number chips (12 px bold, `text_strong`, `panel_bg` chip) at
    each edge's middle, counted from 1 in each body; with a Fillet /
    Chamfer node selected, its input body's edges instead; a selected
    sketch node's corners in `accent`. Browser line of a node fillet:
    "Fillet · R2 mm · side edges". Plugin 0.46.0: Add Selection
    (between Sketch and Features) with Corner Selection (corners all /
    last / numbers, numbers → selection, a `corners` wire `#ff9f43`) and
    Edge Selection (edges … / numbers → selection, an `edges` wire
    `#e07bd0`); Sketch Fillet / Chamfer and Fillet / Chamfer get a
    `selection` input that, wired, wins over their own choice. Fillet /
    Chamfer also have a `shapes` sketch input (plugin 0.54.0, optional):
    wired, only the edges over that sketch's drawn shapes are taken. The
    numbers pin is `text` (`#f2c94c`). An option value (corners, edges,
    operation) opens a menu of its choices (section title the pin's
    name, the current one checked) on a double tap or when a drag from
    its pin is let go anywhere but on another pin. The empty-space menu has
    Add Values / Math / Planes / Sketch / Features / Output submenus and
    search; a wire dropped on empty space lists the nodes with a pin of
    its type. Plugin 0.51.1: every node entry in these menus (the Add
    submenus, search results, the wire-drop list) has its card's icon
    (the Browser's SVG, else the category glyph) in the colour of the
    node's first output type; the first menu's entries have icons too:
    Add Values / Math the input arrow and Σ glyphs, Add Planes `plane`,
    Add Sketch `new_sketch`, Add Selection `select`, Add Features
    `extrude`, Add Output `body` (the plugin's SVGs, own colours), then
    the HAL graph's group, note, arrange and fit icons (see HAL
    connections). Every edit rebuilds the part; a node missing a wire has a
    red outline and the status line says what to wire. On a part made
    with nodes (0.28.0) the Model toolbar works as on any part: a sketch
    on a face of the node part, Extrude, Fillet… add features after the
    graph's; a node edit rebuilds the graph's features and keeps them.
    Editing a graph feature from the Browser (double tap, eye) is refused
    in the panel's message line, accent colour: "This feature is made
    with nodes: change it in the Nodes view (top right)." The status line
    adds " · N added with the 3D tools after them".
    Plugin 0.49.0: **Claude tab**, a third tab after Browser | User Data
    (same `TAB_STYLE`), labelled "Claude". It replaces the 0.47.0 Ask
    Claude bar under the node graph. Top to bottom:
    - A head row: "Claude builds the part with nodes; Undo takes a
      change back." (12 px `text_muted`, wraps), then **New chat** and
      **Key…** (`BUTTON_STYLE`, 36 px).
    - The lines, scrolling, on `app_bg`, padding 4, 6 px apart, sitting
      at the bottom:
      - yours on the right (`button_bg`, `text_strong`, radius 8, padding
        6 × 10);
      - Claude's on the left (`panel_bg`, 1 px `border`, `text`, radius 8);
      - notes in 12 px `text_muted` ("Fixing the graph (<reason>)",
        "Part updated: N nodes, K features (Undo takes it back).",
        "Key saved.", "Installing the Claude software (about 50 MB)…");
      - errors in 12 px `status_high`;
      - bubbles take 4/5 of the width.
    - Plugin 0.50.0: with the operator's own Claude Code on the computer,
      the head line reads "Claude Code, with your Claude plan, builds the
      part with nodes; Undo takes a change back." and Key… is hidden.
      Step notes: "Reading the node types…", "Reading the part…",
      "Setting the graph…", "Looking at the 3D view…", "Part updated: N
      nodes, K features (Undo takes it back).". The web simulator can't
      run Claude Code. Its way to use a visitor's own Claude plan is the
      claude.ai connector (a remote MCP server on lyemna.com).
    - While the chat is empty, three example buttons (36 px, text left):
      "A plate 120 × 80, 10 thick, a 6 mm hole in each corner 10 from
      the edges", "Make it 15 thick and round the vertical edges R3",
      "Add a pocket 40 × 20, 4 deep, in the middle". A tap puts the text
      in the field.
    - While busy: "Claude is working on it (usually 10-60 s)…" (12 px
      `accent`), and Send, New chat and Key… are disabled.
    - Bottom row: the field (placeholder "Describe a part or a change…",
      36 px, `app_bg`, 1 px `border`, `accent` when focused, 14 px, at
      most 2000 characters) and **Send** (Enter sends too).
    - The answer goes into the part, one Undo step, even with the Nodes
      view closed. A part made with the 3D tools is refused with a line:
      "This part was made with the 3D tools: Claude builds parts with
      nodes. Start a new design (New, on the 2D page) first."
    - Lines are kept while the app runs (200 at most); New chat clears
      them and the conversation, and the part stays.
    Request (as the controller's `assistant.py`): model
    `claude-opus-5-5`, effort medium, max_tokens 16000, the system
    prompt from the node catalog (same text), one tool `set_graph`
    ({graph: {nodes, links}}), and server-side fallbacks `"default"`.
    Each graph is checked as a saved one is (every required input
    wired, compiles to at least one feature). A refused graph goes back
    to Claude as an error result with the reason, 4 graphs at most per
    question.
    Web simulator: the operator chose "the user's own key" for both. In
    the browser:
    - the key is typed by the visitor, kept in memory (or
      sessionStorage) only, and sent straight to api.anthropic.com with
      the `anthropic-dangerous-direct-browser-access: true` header;
    - never ship a Lyemna key in the page;
    - say beside the field that page scripts can read the key and that
      requests are billed to it.
    The desktop controller has no browser and needs none of this.
    Plugin 0.48.0: **Claude Code link** (design_link.py, mcp_server.py):
    nothing on screen. Claude Code on the same computer reads and sets the
    graph through a private local socket, and every change shows as if
    made by hand (one Undo step). The web simulator has no local socket.
    Its counterpart would be a remote MCP server on lyemna.com: the same
    six tools (get_design_guide, get_part_graph, set_part_graph,
    screenshot, undo, redo) acting on the visitor's open simulator
    session. It would be added in claude.ai as a custom connector (OAuth
    sign-in), so the visitor's own Claude plan does the work and no API
    key is in the page.
    Plugin 0.63.0 (replaces the chips of 0.32.0 and the Number of Use
    User Data, 0.36.0): a User Data number is a card on the graph: title
    its name, tag at the right its group's name or "User Data", a ⋮
    button (three 1.7 px dots, 5.5 px apart); no input dot, its first
    row "Width = 120" (12 px) and the "out" pin at the right. Title
    line, icon, text, dot and wires in its colour. An input it is wired
    into: filled dot and "width = Width" in that colour (the name elided
    past 130 px); an option's control: "operation = <name>", no card. A
    double tap on the input's text opens the User Data tab on its
    control; on the card's, a field over it edits the value (0.63.1).
    The card's icon: three horizontal slider lines, each with a small
    ring at its own place, in the card's colour (also on "Add User
    Data"). ⋮ (card and tab; the card's starts with "☰ Show in User
    Data"): "⌨ Set value…", "✎ Rename…", "⚙ Settings…",
    "✕ Remove from User Data" (the card becomes a plain Number). Add
    menu: first "Add User Data" › Slider / Number field / − / + buttons
    / Checkbox. Settings window ("<name>: settings"): Group (text,
    "No group", and a "Groups ▾" button with the ones there), Colour
    (eight 36 px squares, radius 6, the picked one with a 3 px
    `text_strong` border: the theme's `accent`, then Blue #4f8ff7, Green
    #3ccf8e, Yellow #f2c94c, Orange #ff9f43, Purple #b392f0, Pink
    #e8679b, Grey #8a94a8; White theme: 35 % toward black), then Min /
    Max / Step or Off / On. A group has one colour. In the tab: the
    values without a group first, then each group under its name (13 px
    bold, its colour); a card has a 3 px left edge, and its slider's
    filled part, in its colour. A value an input can't take is refused:
    "<node>, <input>: <reason>". The bracket sample: Plate (blue),
    Holes (orange), Boss (purple).
    Plugin 0.31.0: design node cards have no status dot and no names on
    the wires; the ≡ is replaced by an eye (eye / eye-off icon, 18 px)
    on Extrude (on: body in the part) and Sketch / Rectangle / Circle
    (on: its sketch drawn in 3D), other nodes have none. A double tap on
    a title asks the node's name ("Rename node", up to 40 characters);
    the card and the Browser show it. An input set by User Data: its
    value in `accent`; the control's name in a chip outside the card
    (0.32.0), its right edge 18 px left of the pin dot, a 1.2 px
    `accent` line to the dot, `panel_bg` fill, 1.2 px `accent` border,
    radius 4, 10 px `accent` text (elided past 130 px), padding 6 × 3;
    a double tap on it opens the User Data tab on that control (its card
    with a 2 px `accent` border, scrolled into view). Without the status
    dot the title icon is 10 px from the card's left edge. A value
    change keeps the graph's zoom and place. Browser sketch rows of a
    node-made part show the Sketch node's name. The Design 3D view's
    orientation gizmo is a fixed 160 × 160 px square in the bottom-left
    corner (it no longer shrinks with the view). Browser | User Data
    are tabs (`TAB_STYLE`, document mode, no pane border; the Browser
    frame has no "Browser" title). A slider's value: double tap types
    one.
    Plugin 0.30.0: node cards show the Browser's icons in their own
    colours (Plane XY / XZ / YZ: plane, Offset Plane: offset plane,
    Sketch: new sketch, Rectangle, Circle, Extrude, Part: body; Number
    and maths keep the glyphs). The Browser keeps each row's own icon;
    a node-made row has the node icon in a column between the name and
    the eye (tap: go to the node). The right column has two tabs under
    the panel's top: **Browser** | **User Data** (36 px,
    `TOGGLE_STYLE`, padding 0 14 px, the open one checked). User Data:
    a scrolling list of cards (`panel_bg`, 1 px `border`, radius 6,
    padding 8 3 4 3, 4 px apart), each one row (plugin 0.54.0, so ten
    fit without scrolling): the name (112 px wide, 13 px bold
    `text_strong`, the full name in the tooltip), the control, then
    one ⋮ button (30 × 36, `BUTTON_STYLE`, 18 px bold; plugin 0.62.0)
    whose menu has "✎ Rename…", "⚙ Settings (min, max, step)…" (slider,
    buttons; "off and on values" for a checkbox; none for the others) and
    "✕ Remove from User Data". The control, 36 px tall: Slider (groove 4
    px `border`, filled `accent`, handle 14 px round `text_strong`; a
    press within 20 px of the circle takes it, elsewhere brings it there)
    with its value right-aligned; Number field (`button_bg`, `border`);
    − value + (36 × 36 buttons); Checkbox (`CHECKBOX_STYLE`) labelled
    "off → on"; Choice list (`COMBO_STYLE`). A wired input: control
    greyed, "wired: its value comes from the graph" (11 px
    `text_muted`). Empty: a `text_muted` hint on how to add one
    (right-click an input, or drag a wire from it, › Add to User Data);
    no graph: "User Data works on a part made with nodes (Nodes, top
    right)." Add to User Data is a submenu in a pin's right-click menu
    (after Clear value) and at the top of the wire-drop menu, with
    Slider / Number field / − / + buttons / Checkbox (number) or Choice
    list / Checkbox (option); picking one asks its name. Plugin
    0.36.0: under it, **Use User Data** (a number input with number
    controls elsewhere) lists those controls by name; picking one puts a
    Number node (named as the control, holding its value) 240 px left
    and 110 px up of the control's node, wired into both inputs, and the
    control moves to the Number's value. Status: "<input> takes
    “<name>” too: change it in User Data, both follow."
    Plugin 0.29.0: the selected node's sketch (Sketch, Rectangle,
    Circle, Extrude) is drawn in the 3D view above the graph, `accent`
    2.5 px lines and the closed shapes filled (`cad_sketch_fill` at its
    opacity), 0.03 mm above its plane; nothing selected: none. In the
    Browser, the features, bodies and sketches made by nodes have the
    node icon (two cards joined by a blue wire) in place of their own and
    the tooltip "Made with nodes (<node>): double tap to show the node";
    a double tap turns Nodes on and centres and selects that node (a
    sketch: its Sketch node). Node graph menus and submenus: same
    `MENU_STYLE` panel and border, no system shadow or frame.
  - the drawing's top-right corner (6 px in) has **Install Kernel**
    (36 px, green) while the kernel is missing - Windows only:
    on Linux (plugin 0.10.0) there is no button, and the 3D view says "The
    CAD kernel isn't installed on this machine. Your administrator
    installs it once for all users: sudo python3 tools/install_cad_kernel.py"). Install
    Kernel confirms first: "about 1 GB on disk", several minutes, "best
    done while no program is running"; with under 2 GB free it refuses
    ("Not enough free disk space…");
  - kernel faults (plugin 0.7.0): a part too large for the kernel's
    memory gives "The CAD kernel stopped: this part needs more memory…"
    in the 3D status line, in Problems, and in an error dialog only while
    the 3D view is on screen. The simulator can show these texts without
    a kernel;
  - Sketch (plugin 0.9.0): closed profiles are filled `#4f8ff7` at 35 %
    (holes open) under the sketch lines. **Dimension** (Sketch toolbar,
    Constrain) is a checkable tool: tap a shape (line length, rectangle
    width / height, circle Ø, arc R) or two points (distance; Aligned /
    Horizontal / Vertical toggles). Its value is typed in a box by the
    dimension (plugin 0.16.0, see below). Dimensions are
    drawn in `text_strong` (lines 1.2 px, bold 15 px text facing the
    screen, 6 px × 3 off the shape, outside it), the one being typed in
    `#ffab40`, the selected one in `#1fb6ff` (2 px). Arrowheads: filled
    triangles 12 px long, 8 px wide, tips on the extension lines, inside
    pointing out; when the dimension line is shorter than 30 px, outside
    pointing in, with the line carried 19 px past each. Ø / R: arrow tips
    on the circle, pointing out. A value that can't hold with the others: red message
    "These dimensions and constraints can't all be true at once: change or delete one."
  - Constraints (plugin 0.18.0): tap the shapes (or points) a kind binds;
    each pick is drawn as selected (`#1fb6ff`), the outline or point a
    tap would take lights `#6f7ff5` under the pointer. Once enough, the
    sketch is solved with it (the first pick stays). Each constraint is
    drawn as a badge per shape: a 14 px square frame with a stroke
    symbol (H, V, //, ⊥, circle on a line, =, triangle, two circles,
    broken line, >|<, padlock), lines 1.0 px `#3ccf8e` (selected 1.6,
    hover 1.4; plugin 0.23.1, they were 1.6 / 2.2 / 2.0); plugin 0.23.2:
    a constraint's badges are hidden while all its shapes are under 6
    badge half widths (42 px) on screen (a line's length, a rectangle's
    longer side, a diameter), and can't be tapped then, 18 px off a
    line's middle on the side away from the sketch's middle (outside a
    rectangle), at 45° outside a circle, an arc's middle, up-right of a
    point; badges that meet are pushed 16 px along. A tapped badge (with
    Select or Constraint) is drawn `#1fb6ff` with its shapes, the panel
    reads "Selected constraint: Parallel" with a red Delete; Backspace
    deletes it. A line drawn level or plumb gets an H / V badge.
  - Editing a feature (double tap in the Browser): the Extrude card
    titled "EDIT EXTRUDE · FEATURE n" (with **Edit Sketch**, which reopens
    the sketch) or the edge card titled "EDIT FILLET · FEATURE n" (size
    only); both have a red **Delete** that removes the feature (plugin
    0.13.0: no 3D features list);
  - CAD panel, Model toolbar: **Fillet** and **Chamfer** work (plugin
    0.8.0). Tapping one checks it and opens a card under the toolbar:
    title FILLET / CHAMFER, **Radius** / **Distance** (mm, 0.01-1000,
    default 2 / 1, last value kept), "N edges picked" (or "Tap the edges
    in the 3D view") and **Clear** on one row, then **Cancel**, **OK**
    (green, disabled with no edge) on the next (Delete before them while
    editing). In the 3D view the edge under the pointer is drawn in the
    plane hover colour (blue, `#6f7ff5`), picked edges in `accent`, 4 px;
    picking needs a tap within 12 px, hidden edges can't be picked. The
    Browser's Fillet1 / Chamfer1 row has "Fillet · R3 mm · 2 edges" /
    "Chamfer · 1 mm · 4 edges" as its tooltip. Since plugin 0.38.0 the
    form is in the 3D view's floating panel. Plugin 0.42.0: no SELECT
    section, no mode or Add / Remove buttons, no hint text. The pointer
    decides: on an edge, its tangent chain (edges joined smoothly end to
    end; a sharp edge alone), else on a face, all its edges; the hover
    draws every edge a tap would take; a tap adds them (drops them when
    all are picked). No selection box (plugin 0.42.1): a drag always
    orbits. Status line: "Fillet: tap an edge or a face." Panel: once edges are picked, the heading "▸  N EDGES" with **Clear** on its
    right (the picked list, see below), RADIUS /
    DISTANCE with the field and a green **OK** on the same row (Enter
    applies too), then **Delete** (editing) and **Cancel**;
  - under "Design a Part" (and under "3D Model" in 3D): **2D | 3D**, two
    segmented `TOGGLE_STYLE` buttons, 64 × 32. 2D is checked on the 2D
    page and 3D on the 3D panel; each one's other button switches.
- 3D (plugin), left column: the part's solid in a view that moves like the
  machine's 3D view:
  - plain `app_bg` background;
  - grid lines only (every 5th brighter, no numbers), origin axes. Plugin
    0.23.1: the grid fills the view at any zoom, about 24 cells across
    it, the cell 1, 2 or 5 × 10^n mm (0.1 mm to 10 m) stepping as the
    view zooms, out to 3 view widths round the point looked at;
  - Top / Front / Side / Perspective at the top centre and Orbit / Pan
    / Zoom, Fit, Reset, Numbers at the left middle (only the buttons:
    no panel behind that column), icon buttons in
    every layout (plugin 0.54.0; `view_top.svg`, `view_front.svg`,
    `view_side.svg`, `view_perspective.svg`, `orbit.svg`, `pan.svg`,
    `zoom.svg`, `fit.svg`, `reset.svg`, `numbers.svg`), the name in the
    tooltip; touch layouts: view buttons 56 × 40, nav buttons 60 × 50,
    24 px icons; Desktop: 40 × 36, 22 px. Edge / corner number chips
    sit 4 % of the way from their point toward the camera (along the
    view direction in parallel views), placed again as the camera
    moves, so the part doesn't hide them;
  - an orientation gizmo (X `#e05a6e`, Y `#5ec26a`, Z `#5b9de0` arrows with
    letters) in the bottom-left corner, turning with the camera;
  - faces `#c8d4e8`, edges `#26324a` (1.5 px);
  - the status line at the bottom right, 12 px `text_muted`.
- 3D (plugin), right column instead of the values:
  - no title and no Undo / Redo of its own (plugin 0.54.0): the top
    bar's Undo / Redo step the 3D view's history. Ctrl+Z / Ctrl+Y /
    Ctrl+Shift+Z do the same in 3D. While sketching they step through
    the sketch's changes (shape, drag, dimension, constraint, trim; new
    history per sketch); otherwise through the design's edits (as the 2D
    page's Undo / Redo). Greyed out when there is nothing to undo / redo;
  - a ribbon, **at the bottom of the 3D view** (left column, 3 px under
    it, left-aligned), not in the right column: a `panel_bg` card,
    border, radius 6. Groups of tools (icon
    26 px over the name, 11 px, at least 64 × 62, as wide as the name),
    the group's name centred under them (11 px `text_muted`; Workspace's
    and Sketch's are "▾" menu buttons), and a 1 px
    `border` line between groups:
    - **Model**: Workspace (Design / Nodes), Sketch (New Sketch), Create (Extrude, Revolve, Hole),
      Construct (Offset Plane), Modify (Fillet, Chamfer, Shell, Press Pull);
    - **New Sketch** switches to **Sketch**: Create (Line, Rectangle,
      Circle, Arc, Spline, X-Line, Project), Modify (Trim, Offset, Fillet,
      Chamfer), Pattern
      (Mirror, Circular, Rectangular), Constrain (Dimension, Constraint).
      The title
      becomes "Sketch", with **Finish Sketch** (green, check icon) on the
      right, which goes back to Model.
    - Working: New Sketch, Extrude, Line, Rectangle, Circle, Arc; the
      others are disabled ("Coming in a next step").
  - Under the title: **2D | 3D** (3D checked; 2D goes back to the 2D
    designer and cancels an open sketch). New parts start empty in 3D, with
    no plate:
    the grid is centred on the origin, and the three origin planes are
    translucent `#e8a37c` squares (35 % opacity, 15 mm from the origin
    out along the positive axes: XY to (15, 15, 0), XZ to (15, 0, 15), YZ
    to (0, 15, 15)), each with an opaque 2.5 px border of the same colour
    (blue with the fill when hovered), with the origin axes. The start
    view (and Fit / Perspective while there is no body) frames a 60 mm
    box centred on the planes, so they show small with the grid round
    them. A plane
    under the pointer turns blue even outside New Sketch; a double click
    (double tap) on a plane, or on a flat face of the part, starts a
    sketch on it at once (Sketch toolbar). They show
    while there is no body and while picking a sketch plane. With no body
    the Perspective view looks from the (+X, +Y, +Z) corner (direction
    0.6, 0.6, 0.6), so XY lies in front of XZ and YZ; with a body it is
    the usual front-left view (-0.6, -0.6, 0.6).
  - New Sketch (plugin 0.24.0): the floating panel titled "New Sketch":
    "PLANE" (11 px muted caps), three toggle-style buttons XY | XZ | YZ
    (one row, 36 px), the muted line "Or tap an origin plane or a flat
    face of the part in the view: the sketch plane goes on it.", an
    "Offset" row (mm field, -5000..5000, 0 by default: the plane moved
    that far along its normal), then Cancel. While picking, the origin
    planes show even with the Browser's Origin eye off, scaled to the
    origin axes' size (15 mm, or 15 % of the plate's smaller side).
  - New Sketch: the message (13 px `accent`) "Pick a plane (XY, XZ, YZ) or
    a flat face of the part to sketch on." The plane or face under the
    mouse turns blue, `#6f7ff5` (a plane at 60 %). A tap turns the view to look
    straight at it (orthographic), draws a 10 mm grid on it, and switches
    to the Sketch toolbar (Line checked; the active tool has an `accent`
    border).
  - While sketching, the snapped position shows right of the cursor (12 px
    `text_muted`): "38.00 mm, 20.00 mm".
  - Drawing: the left button / a tap places points (it doesn't orbit
    then); the shapes are `accent` 2.5 px lines, the rubber band and the
    snap cross `#ffab40`. Snap: key points within 12 px, else the grid.
  - Sketch panel, **floating on the 3D view's right edge, centred
    vertically** (8 px in, at least 48 px from the top), 280 px wide, `panel_bg`, 1 px `border`, radius 8, 10 px padding:
    - header: "Sketch1" (15 px bold `text_strong`) and a 34 px ^ button
      that folds the panel to its header (⌄ to unfold);
    - "No geometry yet" / "n shapes" (`text_muted`);
    - "FEATURE OPTIONS" (11 px bold `text_muted`), the tool's name;
      Line, Rectangle, Circle, X-Line (plugin 0.22.0) and Arc: icon
      toggles as below. Line: Line | Midpoint line (`line_line`,
      `line_midpoint`). Rectangle: 2-point | Centre | 3-point rectangle
      (`rect_corner`, `rect_centre`, `rect_3point`; they were text
      toggles). Circle: Centre diameter | 2-point | 3-point circle
      (`circle_centre`, `circle_2point`, `circle_3point`). X-Line (now
      enabled on the toolbar; no Line type toggle, it is always
      construction): Through two points | Horizontal | Vertical | Parallel
      | Perpendicular (`xline_*`); the line runs 2 × the part's size (at
      least 100 mm) each way, dashed `text_muted`.
      Arc (plugin 0.21.0): three icon toggles, 46 × 40 px, 26 px icons
      (`icons/arc_3point.svg`, `arc_centre.svg`, `arc_tangent.svg`),
      no name written under them (plugin 0.41.0; tooltips: "3-point
      arc" (default), "Centre point arc", "Tangent arc"). The same for
      every tool's mode icons. 3-point: start,
      end, then a point on the arc (rubber band: a line, then the arc
      through the pointer). Tangent: a tap on a line's or arc's end (else
      the message "Tangent arc: start on the end of a line or an arc."),
      then the end; the arc gets a coincident and a tangent constraint;
    - Select (plugin 0.19.0): a press on empty space and a drag draws a
      box: left to right a window, solid 1.5 px `#3ccf8e` over a 12 %
      fill of it (plugin 0.19.1; it was blue), selecting the shapes wholly inside; right to left a
      crossing box, dashed (8 / 5 px) `#3ccf8e` over a 12 % fill,
      selecting every shape it touches. While dragging, what it would
      take is drawn as the hover (`#6f7ff5`); on release it is selected
      (`#1fb6ff`, 4 px). A drag under 4 px is a tap. Several selected:
      the panel shows "n shapes selected", a red Delete, and Normal |
      Construction toggles for them all; Backspace deletes them;
    - Toggles Normal | Construction, no label above them (plugin 0.41.0) (not with Select,
      Dimension, Constraint). Construction shapes are drawn `text_muted`
      1.5 px **dashed**: 8 px dashes, 5 px gaps at the sketch's zoom (a
      finished sketch in perspective: dashes 1/60 of its larger span, gaps
      0.6 of that); in construction mode the orange rubber band is dashed
      the same way (plugin 0.18.1);
    - Constraint (plugin 0.18.0): a 3-column grid of 52 px icon buttons
      (icon 22 px over the name, the ribbon's tool style, the current one
      checked): Coincident, Horizontal, Vertical, Parallel,
      Perpendicular, Tangent, Equal, Midpoint, Concentric, Collinear,
      Symmetric, Fix; under it the kind's hint (12 px `text_muted`, e.g.
      "Parallel: tap two lines."), and once something is tapped "n
      picked" with Clear;
    - check boxes (30 px rows): Dimensions, Size new shapes (plugin
      0.37.0), Constraints, Points, Snap (all on at first),
      Construction mode (X) (off);
    - "Snap grid" combo (0.1 / 0.5 / 1 / 5 / 10 mm; disabled with Snap
      off) and Undo Last;
    - "Last rectangle:" and its fields, two per row (Corner U / V, Width,
      Height; line: Start U / V, End U / V; circle: Centre U / V, Diameter;
      arc: Centre U / V, Radius, Start °, End °);
    - Finish Sketch (green, full width), then Cancel | Look At;
    - the message line (`accent`, 12 px).
    The right column's header has only its title ("Sketch" / "3D
    Model"): no Cancel, no Finish Sketch, and no 2D | 3D (with the plugin,
    Design opens in 3D directly).
  - **Offset, Fillet, Mirror, Circular, Rectangular** (plugin 0.23.0;
    Modify and Pattern groups, enabled). Panel under the tool's name:
    for Mirror / Circular a toggle row "Objects (n)" | "Mirror line" /
    "Centre point" (" (picked)" once picked), else "Objects: n picked";
    fields in a 2-column grid (11 px `text_muted` labels): Circular Count
    (2-100) and Angle (°); Rectangular Count X, Spacing X, Count Y,
    Spacing Y; Offset Distance and a Flip checkbox; then Clear | OK
    (green). Fillet / Chamfer (plugin 0.40.0): no SELECT section, no
    mode or Add / Remove buttons and no hint text. The pointer decides:
    near a corner (within the snap reach) that corner, on a line or a
    rectangle's side all its shape's corners, lit as hover points; a tap
    takes them (drops them when all are picked). A press on empty space
    and a drag draws a box like Select's (left to right solid, the
    corners inside; right to left dashed, also every corner of each
    shape it touches), its corners lit while dragging, added at the
    release. The status line: "Fillet: tap a corner or a shape, or drag
    a box." Panel: once corners are picked, the heading "▸  N CORNERS" with
    **Clear** on its right. The picked list (plugin 0.44.0; the same for
    3D edges): the heading is a flat button (11 px bold `text_muted`,
    `text_strong` on hover, left-aligned, 34 px tall) that opens / closes
    the list, ▸ closed (the default), ▾ open; the state is kept while
    the panel refills. Open: one 28 px row per pick ("Corner n" and its
    "u, v" in `text_muted` 12 px, or "Edge n" and "40.00 mm"), each with
    a small 24 × 24 ✕ (11 px); room for five rows, then the list
    scrolls, keeping its place when a row is removed. RADIUS / DISTANCE with a green OK on
    its row (Enter too). Picked corners are selected points, the corners
    a tap would take hover points, the rounded result the orange rubber
    band; OK rounds them all at once. Picked shapes are drawn in
    `CAD_SKETCH_SELECTED_COLOR`, the mirror line in
    `CAD_PLANE_HOVER_COLOR`, the centre as a selected point, the result
    as the orange rubber band. No Line type toggle for these tools.
  - **Trim** (plugin 0.20.0; Modify group, enabled): the pointer is a
    scissors cursor (`icons/scissors.svg`, 24 px, hot spot where the
    blades cross). Hover: the piece between the nearest crossings either
    side lights up in `status_high` (#eb5757), 4 px. Click removes it;
    press and drag draws a `CAD_SKETCH_CONSTRAINT_COLOR` stroke (2 px)
    and every piece it crosses lights up, removed on release. Message
    line: "N pieces trimmed." / "Nothing to trim there.". A rectangle
    trimmed becomes four lines, a circle an arc; the cut ends get
    coincident constraints (badges) with the cutting shapes. Open ends
    (line / arc ends touching nothing) show as `START_LINE_ORANGE` rings
    (6 px radius, 2 px), with every tool.
  - Sketch toolbar starts with a **Select** group (an arrow icon). Select:
    tap a point and drag it (the shape follows; a rectangle's two sides),
    or tap an outline (drawn `#ffab40`): the panel shows "Selected
    rectangle:" with Delete (red), a Normal | Construction toggle (plugin
    0.19.2; X does the same) and its fields. No help text with Select
    (neither in the panel nor in the message line). Esc clears the
    selection.
  - After Finish Sketch, the sketch stays in the 3D view (its lines
    `accent` 2 px, construction `text_muted`, closed profiles filled blue;
    overlapping profiles fill as their union, plugin 0.20.1)
    until it is extruded (then it goes; the Browser's eye shows it again).
  - Construction lines: `text_muted` 1.5 px; never filled or extruded.
    Points: `accent` dots (7 px) at the shapes' ends, corners, centres.
  - 3 Points rectangle: tap a side's two ends (any angle), then a third
    point for the height; four lines.
  - No tool on (select mode): the point (an edge's end), edge, face or
    origin plane under the pointer lights up (`#4fb3d9`-ish hover blue,
    a face see-through); a tap selects it (`accent`), a tap on nothing
    clears it. The floating panel then reads "Selection" with "Point · X
    … Y … Z … mm", "Edge n · Length … mm", "Face n · Flat, facing (…) ·
    Area … mm²" (or "Curved"), or "Origin plane XZ", plus New Sketch Here
    (green) on a flat face or plane, and "Esc clears the selection."
  - Browser card (top of the right column in 3D, under 2D | 3D): title
    "Browser", then a tree (34 px rows, 9 rows tall): part name > Origin
    (folded: XY, XZ, YZ) with an eye, Bodies > Body1 (eyes), Sketches
    (eye) > Sketch1… (sketch icon, eye; "SketchN (editing)" bold `#3d9f6e`
    while drawn or edited), Features > Extrude1, Fillet1, Chamfer1…
    (their toolbar icons, numbered per kind, the feature's line as a
    tooltip; double tap edits; each with an eye). Eye: open (shown) or
    crossed and dimmed (hidden); a tap toggles. Sketches start hidden;
    shown, a sketch is drawn in `text_muted` 1.5 px over the part. A
    feature's eye **suppresses** it: the part is rebuilt without it and
    its name is `text_muted`, tooltip "… · suppressed"; saved with the
    design. After Finish Sketch, Sketches also lists "SketchN (ready)"
    (sketch icon, no eye) until it is extruded; a double tap reopens it.
  - Extrude (plugin 0.14.0): in the floating panel on the 3D view's
    right edge, not the right column. From the toolbar's **Extrude**
    (checked while open; not by itself after Finish Sketch) or a double
    tap on an extrude in the Browser. Title "Extrude" / "Edit ExtrudeN";
    a muted line ("Sketch2 · 1 closed profile", or the feature's line);
    plugin 0.24.0, a two-column form (12 px muted labels): Name (text
    field, placeholder "ExtrudeN"), Direction (drop-down One Side / Two
    Sides / Symmetric), Extent Type (Distance / To Object / All),
    Distance (mm, with Extent Distance), Distance 2 (Two Sides),
    Object ("Tap a face in the view" in orange, or "Face picked", with
    To Object), Operation (New Body / Join / Cut / Intersect); under the
    form "Symmetric: the distance on each side of the sketch." (11 px
    muted, Symmetric only); Reverse Direction (checkbox); Body Name (New
    Body only, placeholder "Named automatically"); Edit Sketch | Delete
    (red) when editing; Cancel | OK (green). The Browser lists the
    features by name and Bodies by the names the kernel gives back.
  - Plugin 0.25.6: the axes at the origin are 1.5 px lines with a small
    cone at the end (0.1 of the axis), X `#e05a6e`, Y `#5ec26a`, Z
    `#5b9de0` (as the corner gizmo). A plane hovered in the gizmo (New
    Sketch or Select) also shows in the view as a square centred on the
    origin (XY at Z 0), `#6f7ff5` fill at 30 % with a 2.5 px border; the
    gizmo square goes `#6f7ff5` at 60 %. A selected plane: the same
    square and the gizmo square in orange `#ffab40`.
  - Plugin 0.25.5: Two Sides / Symmetric extrude preview: side 1 (the
    way it goes, Distance) a see-through `#2fb4ff` block, side 2 (Distance
    2, or Distance for Symmetric) `#ffb347`, both at 35 %, over the
    preview part; the panel's "Distance" label starts with a 14 px ●
    in `#2fb4ff` (Symmetric: ● `#2fb4ff` and ● `#ffb347`), "Distance 2"
    with ● `#ffb347`. A two-sides cut shows these instead of the red block.
  - Plugin 0.25.2: the corner axes gizmo (viewport 16 % x 24 % of the 3D
    view) has three squares XY / XZ / YZ from its origin along the
    positive axes, 0.7 of an axis long, `#e8a37c` at 60 % with a 1.5 px
    border; hover `#6f7ff5`; a tap picks that plane (New Sketch, Offset
    Plane, select). No planes at the origin (0.25.4): the planes are only
    in the gizmo.
  - Plugin 0.25.0:
    - Sketch origin: a 10 px point `#e8a37c` (CAD_PLANE_COLOR) at the
      model origin seen on the plane, always drawn; points snap to it.
      Constraint › Coincident takes it (a point, then the origin).
      Plugin 0.52.0: a shape drawn with a point on the origin (snapped)
      gets Coincident to it at once (one per shape): a line's end, a
      rectangle's corner, a circle's or arc's centre, and a centre
      rectangle's centre (a rectangle's centre is a constraint point,
      `m`, never snapped as an end); a size typed next grows the shape
      about the origin.
    - Spline (sketch tool): clicks add points; the first point again
      closes it, the last twice ends it open; drawn as a smooth curve
      through its points (accent, 2.5 px).
    - Project (sketch tool): the part's edges and other sketches' shapes
      seen on the plane; the one under the pointer lights up
      (CAD_PLANE_HOVER_COLOR); a tap copies it, fixed.
    - Offset Plane (Model › Construct): panel "Offset Plane": a muted
      line, Plane (a chip: "Select" in orange, or the label with an
      `accent` border, and a 36 px × button), Distance (mm,
      -5000..5000), Delete (editing), Cancel | OK (OK only with a plane).
      While picking, the origin planes show at the axes. The plane being
      set: an orange (`START_LINE_ORANGE`) square at 30 % with a 2.5 px
      border, 0.6 x the part's size (at least 30 mm); the saved ones as
      the origin planes (`#e8a37c`, 35 %). Browser › Construction (offset
      plane icon) › Plane1… (plane icon, eye).
    - Drag arrow (0.25.3: `MACHINE_BOUNDS_COLOR` blue, was orange): a 2 px shaft and a cone (head 18 % of its
      length, radius 6 % of it) on the plane being set and, with Extent Distance, on the
      extrude's profiles (0.2 x the part's size, at least 8 mm); a press
      within 22 px turns it `#1fb6ff` and drags it along its line (0.1 mm
      steps); the panel's field follows. Plugin 0.34.0: while the arrow
      is dragged, the preview part stays solid at the value it had when
      the drag began (rebuilt on release); One Side Join / New Body /
      Intersect show only the change, at 35 %: from the old value to the
      arrow's tail in `#2fb4ff` when longer, from the tail to the old
      value in `#c3c9d6` when shorter; nothing see-through when not
      dragging (a cut: the red block). 0.34.1: Two Sides / Symmetric
      the same, per side (side 2 longer in `#ffb347`, shorter `#c3c9d6`);
      only a two-sides cut shows each whole side block. 0.34.2: the drag
      arrows are drawn on top of everything (never hidden by the part).
      0.35.0 / 0.35.1: Join / New Body: the new extrude solid (lit, with
      dark edges) in `#70add5` (side 1, faces about `#5f93b5`) and
      `#c4ac8a` (side 2, about `#a79275`) over the white part
      (`#c8d4e8`), as built; a drag longer see-through on top in the
      arrow's colour; a drag shorter (0.35.2) ends the solid block at
      the arrow, so what goes shows in the part's white (no grey).
      Intersect: no solid blocks.
      Two Sides /
      Symmetric: a second arrow from the same point the other way,
      `#ffb347` (dragged: 25 % lighter), its tail at Distance 2
      (Symmetric: Distance); dragging it sets Distance 2, and with
      Symmetric both arrows move together.
    - Dimensions: lines and arrowheads `#b07cff` (1.6 px), the value on a
      `panel_bg` chip at 85 % with a 1 px `#b07cff` frame.
    - Cut block `#ff4d4d` at 50 %.
    - Drop-down lists: `panel_bg`, 1 px `accent` border, items 30 px,
      hover `button_hover`, selected `accent`.
    - Browser icons: Origin (axes), XY / XZ / YZ (plane), bodies (box);
      each body has its own eye, the Bodies eye all of them. The floating panel's body scrolls when the 3D view is
    shorter than it; its number fields are at least 90 px wide, two per
    row.
  - The Browser takes the right column's height (at least 5 rows); the
    right column has only the Browser, the message line and the figures.
  - Fillet / Chamfer (plugin 0.15.0) in the floating panel too: title
    "Fillet" / "Chamfer" (or "Edit Fillet1"), "n edges picked" (or "Tap
    the edges in the 3D view", or "n edges (kept)" when editing) with
    Clear, Radius / Distance (mm), Delete (red, editing), Cancel | OK
    (green, disabled with no edge).
  - Dimension value box (plugin 0.17.0; 0.37.1 look; 0.58.0: the value
    alone; 0.59.0: no frame): the value field alone on the 3D view,
    140 px wide, 36 px tall (the field's own style, radius 4; no
    "Width" / "Length" name, which is its tooltip; selected, focused).
    A distance keeps a frame (220 px, `panel_bg`, 1 px `border`, radius
    8, margins 10 8 10 10) for its Aligned | Horiz. | Vert. row; no hint line (0.52.0: Enter / Esc are known),
    no buttons. Placed 18 px from the dimension's text on
    the side away from the sketch's middle (beside it first when the
    text is more left / right than above / below), else the other sides,
    inside the view and left of the floating panel; it follows pan and
    zoom. The floating panel shows nothing for it (plugin 0.41.0): Enter
    / Esc in the box (the on-screen keyboard's keys on touch); a
    selected dimension's panel row keeps its Delete. Plugin 0.57.0: a
    right click on the 3D view (press and release within 6 px; a right
    drag still zooms / pans) confirms as Enter does, the text as typed
    (not only the last value the box counted); digits, ".", "," and "-"
    typed with the 3D view focused go into the open box and give it the
    focus.
  - Sketch definition (plugin 0.59.0): in the sketch panel, under "N
    shapes" (nothing while empty), a bar 8 px tall (`button_bg`, 1 px
    `border`, radius 4; chunk radius 3) filled by the share of the
    sketch's parameters its dimensions, constraints and joined ends fix
    (the Jacobian's rank, so a repeated constraint counts once), then a
    12 px line: "Not fully defined: N degrees of freedom left"
    (`text_muted`, chunk `text_strong`: white on the dark themes, dark on
    White) or "Fully defined" (`accent`, weight 600, chunk `accent`;
    0.60.0, before green).
  - History (plugin 0.61.0): a row under the 3D view, 48 px tall
    (`PANEL_BG`, 1 px `BORDER`, radius 6; hidden in the Nodes view).
    "History" (14 px, 600, `TEXT_STRONG`), then flat 38 × 36 buttons:
    start, back, Play / Pause, forward, end. Then the steps: 36 px cells,
    10 px apart (`BUTTON_BG`, `BORDER`; the tapped one 2 px `ACCENT`), an
    extrude as two (New Sketch icon, Extrude icon), Fillet, Chamfer,
    Offset Plane, Combine. The marker: a 2 px `ACCENT` line with a ring at
    its foot, and a dot under the step before it; later steps at 35 %
    opacity, a suppressed one also struck through. Right end, 12 px
    `TEXT_MUTED`: "N steps", the tapped step's name, or "Step 4 of 9".
    Drag the marker (steps snap), tap selects, double tap edits, press and
    hold (550 ms) or right click: Move Marker Here, Edit / Edit Sketch,
    Suppress, Delete. The part is built up to the marker; new features go
    in at it; Export STEP writes the whole part. Play: 600 ms a step, from
    the start when at the end.
  - Size new shapes (plugin 0.37.0): a shape just drawn opens the
    value box at once on its size, without placing it: rectangle Width
    then Height (Enter goes to the next; the last Enter sets both),
    circle Diameter, arc Radius, line Length, 3-point rectangle its
    first two sides. Esc, or a tap that draws on, keeps the size as
    drawn and closes the box; the tool stays. A centre rectangle keeps
    its centre. No hint in the panel (plugin 0.41.0): the status line
    is cleared.
  - A new dimension's line sits 48 px (8 gaps of 6 px) outside the
    shape by default (plugin 0.37.2; was 18 px), clear of its points.
    Drawn as on a drawing (0.37.2): 1 px lines (selected 1.5, hover
    1.3); extension lines start 3 px off the shape and end 3 px past
    the dimension line; the value (15 px, not bold (0.52.0), in the
    dimension's own colour: `#b07cff` CAD_SKETCH_DIMENSION_COLOR, or
    orange / selected / hover with its lines; on the `panel_bg` chip,
    no frame) in the middle of the line, the line broken round it
    (half width 4.5 px per character + 5 px), beside the line when it is
    too short. The Dimension tool's tap on a rectangle side places it
    on that side at once; on a circle, its leader towards the tap.
    Once added (0.37.3) its distance from the shape is kept in mm (48 px
    at the zoom it was added at), so zooming doesn't move it; a
    rectangle's width stays that far below (or above) the shape when its
    height changes.
  - New dimension: the press on a shape (or on the second point) starts
    it; it follows the pointer while held (after a 4 px wobble) and is
    placed on release; the box opens only then.
  - Dimensions in the view: with Select or Dimension, a press on a
    dimension's text or line selects it (blue) and a drag moves it (any
    other tool: only its text, and it isn't selected); its line passes
    through the finger, Ø / R turn round the centre; saved as `offset`
    (mm, from the measured points' middle; a rectangle's width / height
    from the rectangle's middle, measured on the side it is on) /
    `angle` (°). A double tap opens the box. Backspace / Delete deletes
    the selected dimension (or shape); Enter in the view applies the
    open box. Select's panel: Change Value | Delete.
  - Hover (Select and Dimension): the shape (3.5 px), point (11 px dot)
    or dimension under the pointer in `#6f7ff5`; other tools: only a
    dimension's text.
  - Selection colour `#1fb6ff`: the selected shape 4 px, a selected
    point (or the Dimension tool's first point) a 12 px dot.
  - Preview: while Extrude, Fillet or Chamfer values are open, the 3D
    view shows the part with them (rebuilt 350 ms after each change),
    status "Preview (not saved until OK) · n cm³". With Cut (plugin
    0.20.2), the volume removed shows over it as a see-through
    `CAD_CUT_PREVIEW_COLOR` (#ff8a8a) block at `CAD_CUT_PREVIEW_OPACITY`
    0.45: the profiles swept from the sketch plane into the part by the
    distance (Flip: the other way; Through all: 1.5 × the part's size).
    The sketch's blue fill is hidden while the red block shows. Picked edges stay
    marked on the saved part's edges. Cancel shows the saved part again;
    a preview that can't be made shows the saved part and "Preview: …".
  - No 3D FEATURES card: the Browser lists the features. Under the
    Browser: the message line and the part's figures card.
  - Landscape, keyboard Off: the bar between the 3D view and the right
    column slides; in Design (3D panel shown) down to 360 px (other pages
    and the 2D values: 550), and Design keeps its own width, 360 px until
    the visitor moves it.
  - Send to ncCam with 3D features shows an error: "This part has n 3D
    feature(s), which Send to ncCam can't cut. Use File › Export STEP…
    (top bar) and open the STEP file in ncCam instead."
  - a card with the part's figures ("part · plate 200 × 100 × 10 mm · 6
    features", "Volume 189.1 cm³", "2,296 triangles · model 0.11 s");
  - a note (12 px `text_muted`): "The part comes from the 2D design:
    change it in 2D. Sketching with the mouse and the 3D tools are the
    next step."
- Export STEP… ends with a dialog "Saved step_files/<name>.step (165 KB).
  ncCam can open it." The web simulator may show the 3D part from its own
  geometry and offer the STEP as a download.
- In ncCam's 3D view, a designed part's walls and floor edges follow the
  true curves (round holes, rounded corners). Settings → 3D View → Global
  has "Designed Part Smoothness": Draft / Normal (default) / Fine.
- Settings → 3D View → Global has "Smooth Lines" (under Grid Number
  Size): On (smooth) (default) / Off (fastest). On = anti-aliased lines
  and edges in both 3D views (the controller uses 4× MSAA); the web
  simulator already draws smooth lines, so On is its normal look and Off
  may be shown but change nothing. Applied at Save. The controller pauses
  it while the camera moves (speed on the Pi); the web simulator needn't.
- Settings → 3D View → Global also has "ncCam Simulation Detail" (under
  Designed Part Smoothness): Fast (coarse) / Normal (default) / Fine
  (slower) / Finest (slowest). It sets the playback stock's grid: cells
  along the stock's longer side and smallest cell (mm), Fast 350 / 0.3,
  Normal 500 / 0.2, Fine 800 / 0.12, Finest 1100 / 0.08 (never coarser
  than 1 mm).

## HAL connections (sidebar → HAL, experimental)

Only on the `experimental` branch for now. In the controller the HAL
button exists only when the machine's ini has `[DISPLAY] HAL_EDITOR =
YES` and Settings → Interface → HAL editor (advanced) is On (off by
default); the simulator plays the sim config, which allows it, so it
follows the switch. The simulator may show it
read-only with the sim config's files (`lyemna_sim_restore.hal`,
`pendant.hal`, `pendant_joints_sim.hal`, `lyemna_postgui.hal`).

### Layout

- Left column: the node canvas replaces the 3D view (Spindle / Feed /
  Main hidden, as for Zones / Design / ncCam). Background `app_bg` with
  grid lines (1 px, not antialiased): minor every 24 scene px in
  `grid_minor` at 18 % opacity, major every 120 in `grid_major` at 22 %
  (`HAL_GRID_MINOR_OPACITY` / `HAL_GRID_MAJOR_OPACITY`), each spacing doubled
  until ≥ 12 screen px apart.
  Top left (8 px in, 4 px apart, `BUTTON_STYLE`): − , + (40 × 36), Fit
  (56 × 36), then **Pan** (40 × 36, `TOGGLE_STYLE`, padding 0,
  `pan.svg` 20 px, off by default; tooltip "Pan: a drag on empty space
  moves the view (off: it selects)"): Pan on is View ▾ › Select off and
  the other way round. Top right (8 px in): Arrange (84 × 36, `BUTTON_STYLE`) and
  **View ▾** (80 × 36, `TOGGLE_STYLE`), as the machine page's 3D view
  View menu: a `MENU_STYLE` menu, its top-right corner on the button's
  bottom-right, with checkable entries Select (on by default: a drag on
  empty space draws the selection box; middle button / pinch / map pan),
  Snap, Grid, Map (all three on by default), Details (on by default:
  the details box bottom left; the Design graph starts with Map and
  Details off), a separator, Split,
  Instances, Groups (ticked and reading "Ungroup" while there are
  groups). Older text below lists the toggles as buttons; the menu
  replaces them.
  Grid off: no grid drawn, Snap still works. Buttons:
  Selection colour in the HAL view (nodes, pins, wires, groups,
  rerouters, notes, the selection box): `#0699c7` (MACHINE_BOUNDS_COLOR);
  a selected card has a 3 px border and a 6 px halo at 35 % 4 px outside
  it. A split node's cards: title bar tinted `#9b6dff` at 38 % over the
  usual header.
  Split (64 × 36 `TOGGLE_STYLE`, after Grid, off by default, saved):
  Arrange and Groups split the nodes caught in loops into an inputs
  card (left pins only, title tag "inputs") and an outputs card (right
  pins only, tag "outputs"), so no wire runs backwards; off joins them.
  Node menu: Split inputs / outputs | Join inputs and outputs (before
  Order pins by wires). A bit Input node's selection panel has Press /
  Set 1 / Set 0 in Run, and also with Live values on when its signal is
  in the running HAL (sets on the real signal, after a one-time "Allow
  changes" question). A signal given a value (sets) that a pin also
  writes is drawn as a plain wire, not an Input node. In a file made on
  its own (add-on), the machine's signals show on its nodes' pins, and a
  wire to such a pin takes that signal's name (an Input node wired to it
  is renamed to it); a complete file names new signals the same way. A node wired to itself is always drawn split,
  outputs card left, inputs card 120 px right of it, unless joined by
  hand (remembered). A pin with only a live value (not set in the file)
  is unused: it shows its value in a value box beside its name, and the
  Pins list can hide it. The HAL tree keeps its open folders and scroll
  position when live reads refresh it. Tapping either card selects the node (both
  cards get the selected border).
  Pin order: a drag that starts up or down on a pin's name moves the pin
  in its column (a sideways drag moves the node); the pin menu (also on
  its name) adds Move Up | Move Down | Move to Top | Move to Bottom after
  a separator, the node menu Order pins by wires | Reset pin order
  before Remove node. The order is saved with the layout (`pin_order`).
  Arrange and Groups order every node's pins by wires after placing
  the nodes (self-loop pins first).
  A wire from an output to an input less than 36 px to its right loops
  round both nodes: out 18 px + 6·k right of the writer, along a lane
  18 + 6·k px below both (above if shorter), in 18 + 6·k px left of the
  reader (k 0..5 from the pins' rows), with the usual rounded bends.
  Groups (84; reads "Ungroup" while there are groups, and then removes
  them all, nodes left in place), `BUTTON_STYLE`. Snap on: a dragged node's, note's,
  group's or rerouter's top-left corner lands on the 24 px grid (a note's
  or group's resized size too); the items a drag carries (selected nodes,
  a group's nodes and notes) move by the same step.
- Node card: rounded 8 px, `panel_bg`, 1 px `border` (2 px `accent`
  selected, 2 px `STATUS_HIGH` with a problem); title bar 28 px
  `button_hover` (Input / Output nodes: their type colour at 30 % over
  it), a 1.6 px line in the node's main type colour (first output's) under
  it, the title elided before the component name,
  a 3.5 px dot at 12 px (`STATUS_MID` for a loaded component with no
  thread, else `text_muted`), bold 12 px title in `text_strong`, the
  component name right-aligned 10 px `text_muted`. Rows 22 px: inputs
  (in / io) on the left edge, outputs on the right, a 5 px dot (filled
  in the type colour when connected, ring when not), 12 px label
  (`text` when the type is certain, `text_muted` when guessed; "pin =
  value" for a set value). Width ≥ 170 px.
- Wires: a polyline: pin, 18 px level stub (right of an output, left of
  an input), straight to the other stub, pin; bends rounded with radius
  10; 2 px in the type colour; a live bit 3.4 px when on, 45 %
  alpha when off; selected: 6 px `accent` under it; a problem: 5 px
  `STATUS_HIGH` under it; dashed when only in the live HAL. The signal
  name (10 px `text_muted`) at the middle of its first wire from zoom
  0.7 up.
- Pin markers (radius 5): a circle in the type colour for every type.
  Filled when wired, else `panel_bg` inside with a 1.6 px outline
  (2.6 px selection colour when selected). The HAL tree's leaf icons and
  the Add menu icons use the same circles.
- A tap on a pin's dot or name selects the pin: a band over its row
  (card width − 6, row height − 2, radius 4) in the selection colour at
  22 % (`HAL_SELECTED_PIN_OPACITY`), the name in the selection colour.
  Pin menu adds, after the Move items: Hide pin (unused pins only) and,
  when the node has hidden pins, "Show hidden pins (n)" › Show all,
  then each hidden pin; the node menu has the same submenu after
  Pins….
- A double tap on an input pin (or an Input / Output node's pin) opens
  a value field on its row: 36 px tall, at least 140 px wide, beside the
  dot (left of an output, right of an input), `panel_bg`, `text`, 2 px
  selection-colour border (`STATUS_HIGH` when the value is wrong, the
  reason as placeholder), radius 6, 15 px text, current value selected.
  Enter sets it (checked as the Set value dialog), Esc or a tap elsewhere
  cancels.
- Card title: status dot (x + 12), the family icon 16 px at x + 20 in
  the node's type colour (estop / spindle / probe / tls / atc SVGs by
  name, else a drawn glyph: EtherCAT three linked dots, drive a motor,
  motion three axes, HAL UI a button, pendant a hand wheel, screen a
  monitor, timing a clock, math a Σ, logic an AND gate, Input / Output
  an arrow into / out of a bar), the title from x + 42, the tag, then a
  ≡ button (22 px, three 1.8 px lines in `text`) 6 px from the right
  edge, which opens the Pins… list. Instance cards: title bar tinted
  `#ff9f43` (orange) at 36 % (`HAL_INSTANCE_HEADER_COLOR`), tag "instance k".
- Details box bottom left (10 px in, 300 px wide, rows of 12 px text
  + 3, `panel_bg` at 92 %, 1 px `border`, radius 8): "n node(s)" in
  `text_muted`, then label (`text_muted`, 72 px) / value (`text`): Name,
  Is, Family, Thread, File, Pins ("a in, b out shown, c wired"), Hidden,
  Instances, Split; for several nodes: Nodes (first 4 titles).
- Map bottom right (220 × 140, 10 px in; same box style at 88 %): the
  graph's bounds + 40 fitted, groups at 18 % of their colour, cards in
  their type colour at 55 % (selected: selection colour), the view
  framed 1.2 px `text`. Press / drag on it centres the view there.
- Type colours (`HAL_TYPE_COLORS`): bit `#3ccf8e`, float `#4f8ff7`, s32
  `#f2c94c`, u32 `#ff9f43`, s64 `#e0b23c`, u64 `#e8873a`, port
  `#b392f0`; unknown `#8a94a8`. Notes `#f2c94c` at 16 %. Groups: their
  colour (`HAL_GROUP_COLORS`: Blue `#4f8ff7`, Green `#3ccf8e`, Yellow
  `#f2c94c`, Orange `#ff9f43`, Purple `#b392f0`, Pink `#e8679b`, Grey
  `#8a94a8`) at 8 %, 1.2 px border in it (2.4 px `accent` selected),
  radius 10, a 30 px title strip at 32 % with a 15 px bold title in
  `text_strong`. Notes and groups have a three-line resize grip.
- Toolbar: −, +, Fit top left; Arrange and View ▾ (Select, Snap, Grid,
  Map, Split, Instances, Groups / Ungroup) top right. Arrange: writers left of readers (see
  `docs/dev/hal-nodes.md`, Auto layout); Groups lays the group frames
  out by the same flow. Selected nodes (several) have the `accent` border; the selection
  box is dashed `accent` with a 12 % fill.
- Right column page (scrolls), boxes `panel_bg` / `border` 6 px radius:
  1. "HAL connections" 14 px bold + "EXPERIMENTAL" 11 px bold
     `STATUS_MID`; a muted caption that saved files take effect at the
     next LinuxCNC start.
  2. Open machine HAL | Open HAL file… ; Save | Save as… | Undo | Revert
     (38 px); the files, one line each "• label — read / changed / not
     read (why)", then "n nodes, n signals".
  3. Live values (toggle) and its state text; under it a row "▶ Run"
     (toggle style; "■ Stop" while running) | Reset | "Running here,
     not in HAL · 12.3 s · values set now stay in the run, not in the
     file" (refused with "This HAL is loaded in the running LinuxCNC:
     Live values show its real values." when the open graph's
     components are in the running HAL), and a row "HAL commands" (toggle) | "In the tooltips: the
     halcmd line each action stands for." Run steps the graph every 50
     ms (toggle, flipflop, edge, oneshot, timedelay, lowpass, ddt, siggen
     with state; logic / maths / compare as the static values), values
     shown as live ones (by the pins, moving wires, Monitor traces). A
     bit Input node selected while running: buttons Press (1 for 0.3 s)
     | Set 1 | Set 0 (kept until the other). While running (or with
     live values), Input / Output cards show "<type>" plus the value box
     (as component pins), not the file's "<type> = <value>". HAL commands on: tooltips "halcmd:\n<line>" on the
     selection buttons (Disconnect: `unlinkp <pin>`, Set value…: `setp
     <pin> <value>` / `sets <signal> <value>`, Monitor: `gets <signal>`,
     Remove signal: unlinkp + `delsig`, Remove node: unlinkp + `delf`),
     the library and Add menu components (`loadrt <comp> count=1` +
     `addf <comp>.0 servo-thread`), Inputs / Outputs (`newsig <name>
     <type>`) and the canvas menus. Example `examples/hal/toggle_demo/toggle_demo.hal`.
     HAL commands also adds, under the tooltip of the controller's own
     buttons, their halui pin / G-code (one "label: text" per line after
     an empty line): Play `halui: halui.program.run (a rising edge runs
     the loaded program)`, Pause, Stop, E-Stop, Reset, Home, axis Home,
     jog X+ … (`halui.axis.x.plus`), zero (`G-code: G10 L20 P0 X0`), go to
     zero, XYZ0, G30, spindle FWD / REV / STOP, Flood, Mist, the override
     sliders (text in `cnc_ui/hal_hints.py`).
   - Library category "UI buttons" (after Outputs): one item per
     `hal_hints.UI_PINS` ("Play (run the program) — halui.program.run");
     dropped, it shows that halui pin on the graph. In Run (no LinuxCNC)
     a 0 → 1 on such a pin presses that UI button (Play, Stop, Home all,
     spindle, coolant, machine on / off, E-stop); the run text shows
     "<signal> → <pin>: <label>". Example `examples/hal/play_button/play_button.hal`.
  4. "Add a node": a search field; a 150 px category list (All, Inputs,
     Outputs, Logic, Timing, Math, Compare, Convert, Generator) beside
     the items ("name — what it does", type icon), both 300 px tall.
  5. The selection (title, details, Remove node / Disconnect / Set
     value… / Monitor / Remove signal; a Monitor: Remove monitor).
  6. "Problems (n errors, n warnings)" (title `STATUS_HIGH` with errors)
     and a 180 px list, ⛔ / ⚠ per line. Load order follows the ini's
     `[HAL] TWOPASS` (the sim config has none): without it, "<comp> is
     loaded twice (<file:line> and <file:line>) …" and "<pin> is used at
     <file:line>, before <file:line> loads <instance> …" are errors;
     with it, repeated `loadrt` lines are merged (`count=` summed,
     `names=` joined) and mixing the two is an error.

### Live wires and Monitor nodes

- With Live values on, signal values update 10 times a second (the web
  simulator can drive them, e.g. `mpg-counts` counting while a pendant
  jog is simulated). A wire whose value changed runs dashes for 1.2 s:
  2.4 px, dash 6 / gap 7.2 px at zoom 1, in `text_strong`, moving from
  the writer to the readers at ~34 px/s, fading over the last 40 %.
- From zoom 0.45 up, each wired pin of a component node shows its value
  inside the card in a box 16 px high (at most 74 px wide, the text cut
  with …), 6 px after an input's name / before an output's, radius 4,
  no border: 10 px `text_strong` on `app_bg` (the graph's background);
  while the value changes
  `#1b3a6b` on `#ffffff`. With a running HAL the cards
  are 80 px wider on each side that has a wired pin, from the start.
- Monitor node (wire menu › Monitor value, or Monitor in the selection
  panel): a 210 × 112 card, `panel_bg`, radius 8, 1.6 px `#26c6da`
  border (selected: 3 px `#0699c7`, the selection blue), title bar
  tinted `#26c6da` at 30 % "Monitor · signal" (12 px bold), an input dot
  in the type colour on its left edge, the value 22 px bold (a bit: an
  8 px lamp `#f2c94c` on / `#8a2b2b` off before TRUE / FALSE), and a
  bordered box with the last 150 reads as a 1.6 px line in the type
  colour (a step line for a bit). A dashed wire in the type colour runs
  from the signal's writer to the dot. Saved with the layout.
  Also from a pin: drag pin → empty graph › "Monitor" (first in the drop
  menu; outputs, and pins on a signal), or a wire dropped on a Monitor
  re-points it. An unwired output first gets a signal of its own
  (`net <pin-with-dashes> <pin>`, one Undo). Add menu › New Monitor:
  an empty card, title "Monitor", body "Drag a wire here from an output"
  (muted, centred). Lamp node (a Monitor shown as a light: wire menu ›
  Lamp › Red / Yellow / Green / Blue / White lamp, Add menu › New Lamp,
  a bit signal's Lamp button; Show as / the selection panel's colour
  and Value buttons switch it): a 140 × 150 card, title bar tinted with
  the lamp colour at 25 % and the signal's name, 1.6 px border in the
  lamp colour, one 38 px circle with a 2 px `border` outline, lit in
  red `#ff4d4f`, yellow `#ffc53d`, green `#3ddc84`, blue `#40a9ff` or
  white `#f2f4f8` with two halo rings (+14 px at 12 %, +8 px at 22 %)
  while the value is not 0, else that colour 4.2× darker; "No value" /
  "No signal" small and muted at the bottom. Example
  `examples/hal/traffic_light/traffic_light.hal` (siggen timer, three wcomp, three
  lamps: red 0-4 s, green 4-8 s, yellow 8-10 s blinking 0.5 s on /
  0.5 s off (siggen.1 clock → not → and2 with the window), tl-stop holds
  red). Run's siggen as LinuxCNC's: square / clock high in the second
  half of each period, triangle starting at its top.
- Settings › Interface › **Developer mode** (Off / On, 120 × 40 toggles
  like HAL editor, hint in `DISABLED_TEXT` 11 px; off by default). On:
  the HAL section's files box gets **Examples…** beside "Load HAL file as
  container…". Its dialog (frameless panel): title "HAL examples", a hint,
  a 280 × 470 list (40 px rows, `APP_BG`, selected `ACCENT`, "(loaded)"
  after an example the ini loads), right: example title (14 px bold),
  README summary, Wiring | Nodes toggles (Wiring off without a
  wiring.svg), the SVG at 520 px wide on white in a 250 px scroll box, a
  status line (`STATUS_HIGH` with the reason Load is off, else muted),
  then Close / Open / Load into running HAL. In the web simulator, Load
  can start the example's Run simulation instead of a real HAL.
- HAL examples live in one folder each, `examples/hal/<name>/`
  (`<name>.hal`, `README.md`, `graph.svg`, and `wiring.svg` when it uses
  real parts; index `examples/hal/README.md`). The web simulator's
  example list should use the same names and can show the same SVGs.
  New: `esp32_stack_light` (an industrial stack light and three buttons
  on the ESP32 board). Lights: red = E-stop, red blinking 1 Hz = an
  error in the log (`lyemna-ui.error`: on with an NML / operator error,
  off at the next machine on or run start), yellow = on and neither
  running nor paused, yellow blinking = neither E-stop nor on, green =
  running and not paused, green blinking = paused; outputs
  `esp1-out-03 / 04 / 05` (GPIO 17 / 18 / 21). Buttons: STOP
  `esp1-in-03` (GPIO 9) → E-stop, RESET `esp1-in-04` (GPIO 10) → E-stop
  reset then machine on while still held, RUN `esp1-in-05` (GPIO 11) →
  run when idle, resume when paused; each beside the pendant's command
  through an or2. Components `sl-*` (not, and2, or2, siggen). In the
  web simulator, show the three lamps as Lamp nodes driven by the
  simulated machine state, and the three buttons as Input nodes that
  act like the screen's E-stop, Reset and Run.
  A Monitor whose signal leaves the graph is removed
  (empty ones stay). Delete on several selected nodes: one confirmation
  "Remove N nodes and their wires?" (names, at most 6), one Undo.

### Behaviour

- Drag pin → pin connects (dashed preview wire in the pin's type
  colour); drag pin → empty graph opens a menu at the drop (section
  "Add a node wired to <pin>", Output / Input of the pin's type, then the
  component categories holding a component with a pin of the needed
  direction and type, items "comp · pin"); the pick is added there and
  wired, one Undo; the dashed wire stays while the menu is open; drag a
  card moves it; drag empty space pans; wheel / pinch /
  buttons zoom (0.15-3); tap selects; Delete removes; Esc clears.
- Right-click, or a finger still for 600 ms: on a pin Disconnect / Set
  value… / Clear value; on a node Remove node; on a wire Remove signal;
  on a note / group Edit / Rename / Delete; on empty space the Add menu:
  "Type to search" field, Nodes Commander…, Add Input ▸ / Add Output ▸
  ("Add New Input" section, bit / float / s32 / u32 with a type-coloured
  arrow icon), Add Component ▸ categories ▸ components, New Empty Group,
  New Note (Ctrl+/), Arrange, Fit view. Every entry has an icon in
  `text` colour (app icons): Nodes Commander `zoom`, Add Input / Output
  the input / output arrow glyphs, Add Component `nav_hal`, New Monitor
  the screen glyph, New Lamp `homed` (each lamp colour's entry a `homed`
  dot in that lamp colour), New Empty Group `add`, Group selected and
  Arrange in groups `folder`, New Note `edit`, Arrange `drawings`, Fit
  view `fit`.
- Output cards show "type = value", tag "Output · live" (running HAL)
  or "Output · sim" (worked out: Input
  values, setp, and not / and2 / or2 / xor2 / select8 / scale / sum2 /
  mult2 / abs / limit1 / mux2 / mux4 / comp / wcomp / near / conv_*
  evaluated until stable, 64 passes at most; anything else "?"). The
  web simulator should compute the same values.
- The Graph tab's library: drag an item onto the view to add it there
  (double tap: middle of the view; a tap adds only after Nodes
  Commander…); Outputs lists "Output float — shows the value it gets". Caption: "Drag one onto the view to
  add it there (double-tap: in the middle). On the view: right-click or
  hold a finger for the Add menu."
- Selecting several: Ctrl / Shift + tap; a box with Select on (or Shift
  + drag); Ctrl+A. Dragging a selected node moves them all. Ctrl+G or
  "Group selected (n)" asks a title and frames them (24 px round them).
  A group's title drag moves the nodes and notes whose centre is inside
  it. Group menu: Rename…, Colour ▸ (swatches), Fit to its nodes,
  Select its nodes, Ungroup (keep the nodes). Groups: every node in a
  group per family (EtherCAT I/O, Drives (CiA 402), Motion, joints and
  spindle, HAL UI, MPG pendant, ESP32 test I/O (`esp1`, `esp2`...:
  `esp32_io.py` boards, all their pins known from the loadusr line),
  Lyemna screen, Timing, Math and
  conversion, Logic, Inputs and outputs), each laid out by flow, frames
  ordered by flow in columns up to 1900 px; asks before replacing groups.
- Pins of nodes LinuxCNC or a driver makes are in natural order (din-1,
  din-2, din-10).
- Rerouters (per signal, layout only): dots r 5.5 in the signal's type
  colour, 1.5 px `panel_bg` ring (selected: r 7, 2.4 px `accent`). The
  trunk runs source → stub → each rerouter; branches from the last one to
  each reader. Wire menu (right-click / hold): Create Rerouter (on the
  trunk: inserted where it adds the least length; on a branch: the new
  junction), Remove Connection (that reader only), Remove signal, Go To
  Source Node, Go To Target Node. Rerouter menu: Remove rerouter, Go To
  Source Node. Drag moves it; a wire dropped on it joins its signal.
- Pins… dialog (≡ or node menu "Pins… (show / hide)"): title "Pins of
  <node>", hint, "Filter pins" field, a 460 × 380 list (rows ≥ 34 px:
  type icon, "short    dir type", "(wired)" rows always ticked), Show
  all | Hide unused | Cancel | OK.
- Node menu adds: Pins… (show / hide), Make an instance, "Remove instance (wires go to the node)"
  / Go to the node (on an instance; also in the pin menu of an instance's
  pins; after removal the wires are drawn to the nearest card left and
  the node is selected), Remove all instances (n).
  Wire menu adds Rename signal…; double-tap a wire or its name opens
  "Rename signal". Remove node on a LinuxCNC / driver node asks "Remove
  from graph" (it stays in HAL; its wired pins are disconnected).
- A pin, a branch or a component dragged from the HAL tree and dropped
  on the canvas adds its node there.
- Containers: a node's menu has "Make container (n)" (asks a name,
  "Name of the container (n nodes)"); the card: as a node card, a second
  card edge 6 px down-right behind it, title bar tinted `#7986cb`
  (`HAL_CONTAINER_COLOR`) at 42 %, folder icon, tag "container · n
  nodes", ≡ (Ports…), inputs left / outputs right (ports: each signal
  crossing its edge, named by the signal, filled dot; ticked pins, named
  by the pin, hollow), "no ports: ≡ to add some" when none. Its menu:
  Open (go inside), Ports… (inputs / outputs), Rename…, Unpack (keep the
  nodes); Delete unpacks; double tap opens. Inside: only its nodes, an
  "Inputs" panel 160 px left of them (dots on its right edge) and an
  "Outputs" panel 160 px right (dots on its left edge), both
  `panel_bg` 92 % with a `#7986cb` edge and tinted title, each wired to
  its inside pin; a panel drags anywhere and keeps its place (saved per
  container); a bar at the
  top left (38 px, "‹  HAL graph   ›   <name>", `#7986cb` edge): a tap,
  Esc or the empty menu's "‹ Leave the container" goes back. Groups and
  notes aren't shown inside. Ports… lists the nodes' pins (wired across
  ones ticked and fixed). A signal a Monitor / Lamp shows is an output
  port too (the Lamp's wire starts on it). A member's pin menu: "Make
  container output" / "Make container input" (by direction), or
  "Remove from container ports" when it is one. Inside, a wire from a
  node's pin dropped on the Inputs / Outputs panel's card makes that pin
  a port (on the panel of its direction), wired to its dot at once: a
  pin on no signal gets a signal of its own (named after the pin, "."
  → "-"), which a wire from outside then replaces. A port dot's menu
  (panel inside or container card outside): Disconnect (its pin),
  Remove port (only for a pin made a port; a wire crossing the edge
  stays a port), Move Up / Move Down / Move to Top / Move to Bottom
  (its row on the panel and the card, kept per container).
- Files box: a row "Load HAL file as container…" | "Link HAL file as
  container…" (two equal buttons) under the first row. Load copies
  another file's nodes into a new container named after it, its Input /
  Output nodes outside, wired to its ports
  (`examples/hal/level_check/level_check.hal` to try). Link (machine HAL
  tab only, else "open the machine HAL first") keeps the file its own
  ini `HALFILE` with TWOPASS: a confirmation lists every change (ini
  `TWOPASS = on`, `HALFILE = <path>`, the file's `count=` loads renamed
  `<file>-<comp>-<n>`, the machine's `count=` loads of the same
  components as `names=` with the same names), each file kept as
  `.bak`; then the machine tab is read again and the file's nodes shown
  as a container titled with the file name. The simulator may show the
  confirmation and the result without writing files.
- Graph tabs: a strip over the node canvas (`panel_bg`), one tab per
  open graph ("Machine HAL", or the file name), as the app's tab style
  (current: `button_hover`, bold, `border` edge, rounded top), 38 px
  high; " *" after the name while it has unsaved changes; a ✕ (28 px,
  `text_muted`, `status_high` on hover) closes it, asking "<names> has
  changes that aren't saved. Close it and drop them?" (Close / Keep)
  when unsaved; the last one closed reopens the machine HAL. Opening a
  file that is open switches to its tab; each tab keeps its undo and its
  zoom / pan / open container.
- Files box, first row: Open machine HAL | Open HAL file… | New HAL
  file… (asks a name, then "For which machine?" (lyemna_machine.ini
  (EL7_machine.hal) | lyemna_sim.ini (…) - running now) when there are
  several, then "What kind of file?": Complete file (loads
  what its nodes need) | Add-on (loaded after EL7_machine.hal); the
  simulator keeps the new file in memory and shows its text, with the
  loaded part between `# --- loaded for the nodes below … ---` and
  `# --- end of the loaded part ---`, filled from the machine HAL's own
  lines as pins are wired).
- Graph tab bar, right end: two 42x36 `TOGGLE_STYLE` icon buttons
  (`panel_left.svg`, `panel_right.svg`). The first shows the **HAL
  text** panel left of the graph (a splitter, 460 px at first, min 300,
  12 px handle in `border`; remembered); the second (on by default)
  hides the pages column while the HAL section is open. HAL text panel
  (`panel_bg`, 8 px margins): "HAL text" (14 px bold), a file chooser
  (only with several files) and a state on the right ("n lines · saved"
  in `text_muted`, "Not saved · n lines changed" in `status_mid`, 12
  px); a read-only text view filling the panel as the G-code editor
  (line numbers, monospace, 1 px `border`), coloured with the theme's G-code syntax
  colours: command `g_code` bold, signal `speed`, pin (a word with a
  dot) `word`, module (loadrt / loadusr program) and thread (addf's
  2nd) `tool`, arrows `m_code`, `[SECTION]KEY` `feed`, loadrt `key=`
  `line_number`, numbers `number`, `#` comments `comment` italic
  (`cnc_ui/hal_syntax.py`). Lines not saved yet: a band of `#f2c94c` at
  0.26; the selection's lines (a node's `name` / `name.*` words, a pin,
  a signal; an Input / Output stands for its signal): the HAL selection
  colour at 0.22, scrolled to the centre. Caption under it: "What Save
  writes: the file with the graph's edits (lines not saved yet in
  yellow, the selection's lines in blue). Edit on the graph; this text
  is read-only."
- Selection panel over the graph, top right under its toolbar (8 px
  in): 320 px, `panel_bg`, 1 px `border`, radius 8; title (14 px bold),
  ▴ (fold to the title) and ✕ (clear the selection) 30 px; the text (12
  px `text_muted`); "VALUES" (11 px bold `text_muted`, letter-spacing
  1) and a row per pin: short name (12 px), then a 34 px field
  (`app_bg`, `border`, `accent` focus, placeholder "not set", red
  `status_high` border with the reason as tooltip when refused) for an
  Input's value or an unwired input, "← signal" / "→ signal" (and " =
  value" when live) for a wired pin; the buttons two to a row (36 px).
  Hidden with nothing selected. Wires are picked within 10 px of the
  line at any zoom, all along it.
- Tabs under Live values (`TAB_STYLE`): **Graph** (library, problems)
  and **HAL tree**: a caption ("From the running HAL: n
  components, n pins…" or "From the HAL files…"); a box with "Filter
  tree" (38 px) and beside it a Used | All switch (two 84 px
  `TOGGLE_STYLE` buttons, Used by default, remembered with the layout:
  Used lists only pins / parameters on a signal or given a value, All
  every one, with the EtherCAT terminals' pins from
  `ethercat-conf.xml`), then a 380 px tree (rows ≥ 26 px alternating
  `app_bg` / `panel_bg`, the whole selected row `accent`, no focus
  frame; Qt's branch arrows hidden: each branch's icon is a 20 px arrow,
  right closed / down open, in `text_color` and a folder in `#e2b553`
  (a branch that is a node, such as `cia402.0`, and each component: the
  node's card icon in its main type colour in place of the folder);
  each leaf a blank arrow slot and, for pins and parameters, a 9 px dot
  in its HAL type colour; one tap opens or closes a branch) (Components, Pins, Parameters,
  Signals, Functions, Threads with their counts; pins and parameters
  branched on dots, threads with their functions as children); Show
  (title, "key: value" lines, Watch | Add to graph | Go to node | Set
  value…); Watch ("Clear list"; rows: a 70 px value or lamp ● 20 px
  `#f2c94c` on / `#8a2b2b` off, the name, Set | Clr or Set val (34 px)
  when writable, ✕); HAL command (field + Execute, a caption that
  commands are NOT saved, monospace 12 px output, red on failure).
  The simulator has no running HAL: the tree shows the files, no Set
  buttons, and Execute answers "No running HAL here".
- Refusals (two outputs, two types, same node...) show a warning dialog
  with the reason. Save asks first and keeps `.bak` copies.

## Help page (sidebar → Help)

Five tabs (`TAB_STYLE`, no scroll arrows): **Manual**, **G-code**,
**Drawings**, **Startup G-code**, **About**.

- Tab bar, right end: a zoom slider (130 × 30 px) with its
  percentage ("100%"), then a Fullscreen toggle (34 × 30, `fullscreen.svg`
  / `fullscreen_exit.svg` when on). On Manual and G-code the slider sets
  the text size (14 px at 100 %, 50-250 % in steps of 10, remembered per
  visitor); on Drawings it zooms the drawing (25-800 % of Fit, steps of
  25, not remembered: a drawing opens at 100 %); on Startup G-code and
  About it is hidden. Switching tabs puts each one's value back.
  Fullscreen hides the top bar, sidebar, 3D view and bottom panel and
  lets the Help page fill the window width (the keyboard stays).

- **Manual** and **G-code**: a bar with **◀ Back** (38 px, disabled with
  no history), a chapter drop-down (Manual only; chapter titles are each
  file's first `# ` heading, in `docs/user/README.md` link order), a
  search field (200 × 38, placeholder "Search", `app_bg`, `border`,
  `accent` on focus) and **Find**. Below: the Markdown page on `panel_bg`,
  `text`, 14 px, links `accent`, 1 px `border`, radius 4, padding 8.
  Find: next match in the page, then the following chapters in turn
  (wrapping); no match turns the field border `#ffab40`. Chapter links
  open in the same view; web links in a new browser tab.
  **The website should render the same files**: copy `docs/user/*.md`
  and `docs/user/images/` from this repository as they are (GitHub
  Markdown, relative links and images, no HTML). The Manual tab and the
  website's documentation are then the same text.
- **Drawings**: **Open Drawing** and the file name (bold). Row 2:
  **◀ Page**, "1 / N", **Page ▶**, then on the right **Fit** (all 38
  px; Fit sets the tab bar slider back to 100 %). Below: the page on
  white paper in an `app_bg` area with a 1 px `border`; drag pans. The
  zoom is the tab bar slider (above). Errors in orange (`#ffab40`) above the
  page. In the simulator, let the visitor open the sample files of
  `tests/fixtures/drawings/` (`sample-plate.pdf` with 2 pages, `.png`, `.svg`).
- **Startup G-code**: title, an intro line, the checkbox **Run at machine
  on** (on by default), a monospace editor (placeholder "G21 G17 G90 G40
  G49 G80 G94 G54   (mm, XY plane, absolute, no offsets)"), a grey line
  listing the allowed codes, a message line, then **Revert**, **Run now**,
  **Save** on the right. Save checks every line: allowed are G17-G19,
  G20/G21, G40, G43 (H), G49, G54-G59.3, G61, G61.1, G64 (P, Q), G80,
  G90/G91, G90.1/G91.1, G93-G95, G97, M5, M9, M48, F (> 0) and comments;
  at most 20 lines of 120 characters. A refusal shows "Not saved. Line N
  "…": reason." in orange; success "Saved (N lines)." in green
  (`#3d9f6e`). Run now asks for confirmation and needs the machine on,
  homed and idle. The real controller sends the lines once per
  machine-on, after homing.
- **About**: "Lyemna Controller" (18 px bold), then a two-column table
  (names in `disabled_text`): version, Author ("Mohamed Bakhouche,
  Lyemna"), License ("GPL-2.0-or-later with the Lyemna Plugin
  Exception, without any warranty (LICENSE, PLUGIN-EXCEPTION.md)"),
  machine configuration, LinuxCNC,
  Qt / PySide6, VTK, Python, System, Manual folder; the link
  https://www.lyemna.com; and "The screen is not a safety device: the
  E-stop button is wired to the machine and always stops it."
