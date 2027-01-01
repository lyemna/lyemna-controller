# Help

Tap **Help** in the sidebar. The Help page has this manual, the G-code
reference, your part drawings, the startup G-code and the controller's
version. Each is a tab at the top of the page.

![The Help page](images/help-page.png)

At the right of the tabs:

- the **zoom** slider. On **Manual** and **G-code** it makes the text
  bigger or smaller (50 % to 250 %, kept after a restart). On
  **Drawings** it zooms the drawing (100 % fits the page to the screen,
  up to 800 %). It is hidden on the other tabs;
- the **Fullscreen** button gives the Help page the whole window: the top
  bar, the sidebar and the 3D view are hidden (the keyboard stays, for
  the search box). Tap it again to go back.

## Manual

This manual, chapter by chapter.

- Pick a chapter in the list at the top. Links in the text open the
  chapter they name.
- **◀ Back** goes back to the page you were reading before.
- To find a word, type it in **Search** and tap **Find** (or press
  Enter). Tap **Find** again for the next place. If the word isn't
  found, the box's border turns orange.

## G-code

The [G-code reference](gcode-reference.md): the G-codes and M-codes the
machine understands, with an example for each. It has the same
**Search** box and **Find** button as the manual.

## Drawings

Look at the drawing of the part while you work on the machine.

1. Tap **Open Drawing**. The file browser shows the **drawings** folder
   and a USB stick. Pick a PDF, PNG, JPG, BMP or SVG file and tap
   **Open**.
2. The drawing shows under the buttons, with its name.

| Button | What it does |
|---|---|
| Zoom slider (right of the tabs) | Zooms in and out. The zoom is shown next to it. |
| **Fit** | Fits the page's width to the screen (the zoom it opens with, 100 %). |
| **◀ Page** / **Page ▶** | The previous / next page of a PDF. |

Drag to move around a drawing larger than the screen. If a file can't
be opened, an orange message says why.

## Startup G-code

G-code lines the controller sends by itself each time you switch the
machine on, once every axis is homed. Use them to put the machine in the
modes every program should start from, for example:

`G21 G17 G90 G40 G49 G80 G94 G54`

(millimetres, XY plane, absolute coordinates, no cutter or tool length
compensation, no canned cycle, feed per minute, workspace G54).

- **Run at machine on**: tick it to send the lines at every switch-on.
  Untick it to keep the lines without sending them.
- Type the lines in the box, one or more codes per line, up to 20
  lines.
- **Save** checks the lines and saves them. **Revert** goes back to the
  saved lines.
- **Run now** sends the saved lines at once, after you confirm. The
  machine must be on, homed and idle. Save your changes first: **Run
  now** sends the saved lines, not the ones in the box.

Because these lines run without asking, **only setup codes are
allowed**: no moves, no spindle, no tool change, no coolant. The page
lists what is allowed: G17 to G19, G20 / G21, G40, G43 (with H), G49,
G54 to G59.3, G61, G61.1, G64 (with P and Q), G80, G90 / G91, G90.1 /
G91.1, G93 to G95, G97, M5, M9, M48, F, and comments.

When you tap **Save**, every line is checked. If a code isn't allowed,
nothing is saved and a message says which line and why (for example "no
moves in the startup G-code"). The lines that were sent show in the
**Output** tab of the Machine page.

## About

- The controller's version, its author and its license. The controller
  is free software (GPL version 2 or later, with an exception for
  plugins) and comes without any warranty.
- The machine configuration file it runs with.
- The LinuxCNC version, and the versions of the other software inside
  (Qt, VTK, Python, the system).
- Where this manual is stored.
- A link to [lyemna.com](https://www.lyemna.com).

Give these details when you contact support.
