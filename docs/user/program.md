# Program page

Open **Program** in the sidebar. It has two tabs:

- **Load File**: the loaded program. **Load File** opens a file, **Clear**
  closes it, and **Start from line** runs the next Play from the line you
  tap, after you check the machine state (see below).
- **Editor**: change a program, then **Save** it to a file or **Apply** it
  to the machine.
- **Macros**: short G-code routines you write once and run with one tap
  (see below).

![The Program page](images/program-page.png)

## Text size

At the top of each tab, the file's name (and its number of lines) has a
row of its own. Under it, left of the buttons, a slider makes the program
text bigger or smaller (50 % to 250 %; the percentage is shown beside
it). Each tab keeps its own size, also after a restart.

## Find a line

At the right of the **Load File** / **Editor** tabs there is a search
box. Type a **line number** and tap **Find** (or Enter) to jump to that
line, or type **text** (for example `M5` or `T3`) to go to the next line
that has it; tap **Find** again for the next one. It searches the tab
that is open. If nothing matches, the box's border turns orange.

In **Load File**, the line you jump to is also the line **Start from
line** uses.

## Start from line

Use it to carry on a job from the middle, for example after a broken
tool.

1. Pick the line to start from: tap it in **Load File**, or tap the
   path in the 3D view (the line of that move is selected in Load File).
   Its line number turns **green**, and its moves are drawn green in
   the 3D view, so you can see where the tool will start. (The colour
   can be changed in Settings → 3D View → Colors, "Selected line".)
2. Tap **Start from line N**. It turns orange, and so does **Play**.
3. Tap **Play**. A **Start From Line** window opens. Nothing moves yet.

Shortcut: **double-tap** a move in the 3D view. Its line is selected,
Start from line is turned on at that line, and the **Start From Line**
window opens straight away.

The window shows:

- the **machine state at the line**: the tool, spindle direction and
  speed, feed, coolant, units, workspace, tool length and start position
  the program has set up by then, next to the machine now. Orange values
  are the ones the controller will change before starting;
- **Spindle delay**: the seconds the spindle gets to reach its speed;
- **Approach feed**: the speed the tool comes down to the start point at
  (500 mm/min at most by default);
- red lines: problems that stop the start (for example the machine isn't
  homed, or the line is inside a loop or a subroutine);
- orange lines: things to check yourself;
- the **resume sequence**: the commands sent before the program runs
  from the line.

The resume sequence:

1. lifts the tool to the home height,
2. changes the tool if the one in the spindle isn't the program's (M6),
3. turns the tool length on (G43) if the program does,
4. starts the spindle at the program's speed and waits the spindle delay,
5. turns the coolant on,
6. moves over the start point, then feeds down to it.

Tap **Start from Line N** to run it, or **Cancel**. Cancel also turns
Start from line off and clears the selected line, so the next Play runs
the whole program. **Stop** during the
sequence stops it, and the program doesn't start.

If the line is in the middle of an arc, the controller starts at the
line where the arc starts and says so ("Line 485 is in the middle of an
arc. Adjusted to line 484 instead (arc start)"), so the tool doesn't come
down in the middle of a finished contour.

The tool changes, spindle starts and subroutines on the lines before the
start line don't run: the window's sequence has already put the right
tool in and started the spindle. The spindle keeps turning from the
start line on, and the program's own tool changes after the line run as
usual.

Before you start, check that the stock hasn't moved and that the work
zero is the one the job used.

## Macros

A macro is a short G-code routine you save and run again, for example
"park the gantry at the back" or "find the centre of a hole".

**The list (left):** every macro with its number (P9001...), name and
description. Type in **Search macros** to filter the list. Tap a macro
to open it.

**Make one:**

1. Tap **+ New**. It gets the next free number (P9001, P9002...),
   given automatically. The number can't be changed, so a program that
   calls the macro keeps finding it.
2. Give it a **Name**, and a **Description** if you like.
3. Type the G-code. It can use everything a program can use: loops, ifs,
   parameters, comments.
4. Tap **Save**. **Save*** with a star means there are unsaved changes.

**Run one:** open it, then tap **Run**. A question shows the macro's
first lines; tap **Run** again to send it. The machine must be on,
homed and idle. A macro with unsaved changes can't be run: save it
first. Macros can move the machine, so check them before the first run,
with a hand near the E-Stop.

**Change or remove one:** open it, edit, and **Save**, or tap **Delete**
(you confirm first). ✕ closes the macro.

**From a program or MDI:** the line under the G-code (for example
`o<lyemna_macro_9001> call`) runs the macro, so a program can use it too.

A macro can't end the program (no M2, M30, M60 or %), and it can't define
its own subroutine.
