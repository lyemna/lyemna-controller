# Start from line

Files: `cnc_ui/resume.py` (no Qt), `widgets/resume_dialog.py`,
`LinuxCNCBridge.machine_snapshot` / `run_from_line`, and
`Viewport3DWidget.review_start_from_line`. Tests: `tests/test_resume.py`.

## Why a resume sequence

`linuxcnc.command.auto(AUTO_RUN, line)` reads the lines before `line`
for their modal state but drops their canonical commands. So the
spindle, the coolant and a tool change from earlier lines never happen,
and the first move starts from wherever the tool stands. The
controller sends an MDI resume sequence first, then runs from the line.

## Why LinuxCNC runs a copy of the program

LinuxCNC only drops the earlier lines' commands at the program's own
level (`emctaskmain.cc`: `emcTaskPlanLevel() == 0`). Inside a subroutine,
including a remapped code's routine, they **run for real** during the
skip. Our M6 is a remap (`lyemna_m6.ngc`). That caused this bug:

- From a line in tool 1, the skipped `T1 M6` found T1 already in (the
  resume sequence loaded it) and called LinuxCNC's own `M6`. That M6 stops
  the spindle (`Interp::convert_tool_change`, unless
  `TOOL_CHANGE_WITH_SPINDLE_ON`), and the program's `S M3` was a dropped
  line. So tool 1 cut with the spindle off, and the spindle came back only
  at tool 2's M3.
- From a line in tool 2, both earlier `M6` lines would change tools
  through the rack during the skip.

So the viewport builds `resume.skip_safe_lines(program, line,
bridge.remapped_codes())`. It is the program with, **before the line and
outside `o<..> sub` definitions**:

- every remapped code's word removed. The codes are the ini's
  `[RS274NGC] REMAP` lines, via `remapped_codes`. An unreadable REMAP line
  refuses the start.
- every `o<..> call` line emptied (their bodies would run for real too).

It keeps the same line count, so `motion_line` still matches the preview.
Comments and `#<names>` stay as they are. A G/M code from an expression
there (`M#1`, `M[..]`) is a problem in the dialog when the ini remaps a
G/M code, since it could be one of them.

When the copy differs from the file:

- `run_from_line(..., program=lines)` writes it first, atomically, to a
  private `mkdtemp` folder (`<stem>.resume.ngc`, 0700; removed at
  `shutdown`).
- `_poll_resume` opens it and runs it from the line.
- When the interpreter is idle again after that run (end, Stop, error),
  `_set_interp_idle` opens the original program again.
- `run_program` also reopens it first, so a plain Play never runs the
  copy.

The resume sequence has already done what the removed lines did: tool,
tool length, spindle, coolant.

## Flow

1. Program page: the cursor line is `selectedLineChanged`. The 3D view
   draws that line's moves 3 px wide in `TOOLPATH_SELECTED_LINE_COLOR`
   (`set_selected_line`). Its gutter number has the same colour
   (`GcodeEditor.paint_line_numbers`; the executing line's accent wins),
   so the two read as one. The default is green `#02d133` in every theme
   (`Palette.toolpath_selected_line`; purple, then cyan, were tried first)
   and can be changed in Settings › 3D View › Colors. It shows the first
   line at or after
   the cursor that moves, because that's where the tool goes. It's hidden
   while a program runs, since the cursor then follows the running line.
   A newly loaded program emits 0, so line 1 isn't highlighted before the
   operator picks a line.
   A tap on the path picks a line too. The viewport's event filter
   counts a left press and release as a tap when it moves at most 8 px
   within 600 ms, so an orbit drag doesn't count. `line_at(x, y)` then
   projects every path point with the camera's composite projection
   matrix (numpy, so it's fast on long programs) and takes the nearest
   segment within 14 px. `lineSelected(line)` makes
   `StackSideWidget.select_program_line` move the Load File cursor, which
   then feeds the highlight and Start from line. Picking is off while a
   program runs. Tests: `tests/test_line_pick.py`.
   A double tap (`QEvent.MouseButtonDblClick`) on a move emits
   `lineSelected` and then `startFromLineRequested(line)`.
   `StackSideWidget.arm_start_from_line` selects the line and checks
   **Start from line N**, or re-emits the line if it's already checked.
   A queued `_review_armed_line` then calls `play()`, which opens the
   review. It's queued so the modal dialog doesn't run inside VTK's mouse
   handling. First it calls `ModalInteractorStyle.cancel_drag()`: the
   second press started an orbit, and its release goes to the popup, so
   the view would otherwise keep orbiting with the mouse after the popup
   closes.
2. **Start from line N** arms it, as before (`startFromLineChanged`).
3. Play → `review_start_from_line(line)`:
   - `resume.arc_start_line`: a line inside a chain of arc points
     (preview `move_types == "arc"`) moves back to the chain's first line,
     with the note shown in the dialog;
   - `resume.scan(lines, line)` runs over the program text (read latin-1,
     capped at 200 MB and 2 M lines);
   - `resume.start_point` takes the start point from the preview (mm,
     work coordinates, with the move's workspace);
   - `bridge.machine_snapshot()` gives a `resume.MachineState`;
   - `ResumeDialog` shows all of it.
   Cancel drops the whole choice. The viewport disarms
   (`set_start_from_line(0)`), hides the green line and emits
   `startFromLineCancelled`. `StackSideWidget.cancel_start_from_line`
   then unchecks the button, calls `GcodeEditor.clear_cursor_mark()` (no
   row highlight and no green number until the cursor moves) and emits
   `selectedLineChanged(0)`. A tap where the unmarked cursor already sits,
   or `select_program_line` on the same line, re-emits
   `cursorPositionChanged`, so picking that line again works.
4. Start → `bridge.run_from_line(mdi_lines, line, program=copy)` (the
   copy only when `skip_safe_lines` changed something). The viewport sets
   `_resume_pending`: Play and Pause are disabled, and Stop aborts.
5. The bridge's `_poll_resume` waits until the interpreter is idle, the
   queue is empty, `echo_serial_number` has reached the last command's
   `serial`, and `state == RCS_DONE`, on two polls in a row. Then it calls
   `run_program(line)` (or opens the copy and runs it from the line) and
   emits `resumeStarted`. The viewport then shows
   the earlier segments as done, exactly like `play_from_line`.
6. The bridge drops the start (`resumeCancelled(reason)`, shown as a
   banner) on Stop (`abort_program`), E-Stop, machine off, or an NML or
   operator error.

In the in-process simulation (`is_simulated`), `run_from_line` emits
`resumeStarted` at once, and the viewport plays the preview from the
line.

## What `scan` tracks

It tracks G20/G21, G90/G91, the plane, G54 to G59.3, G93/G94/G95, F, S,
M3/M4/M5, M7/M8/M9, T, M6 and M61 Q, G43/G43.1/G49 (with H), and
G40/G41/G42. M6 sets G49, as `lyemna_m6.ngc` does, so only the program's
own G43 after the change turns the tool length back on.

Comments and `<names>` are removed before reading words. A letter that
belongs to a function name (`SQRT[`) isn't a word. A word whose value is
an expression is marked in `computed`.

It refuses the start (`errors`) when:
- the start line is inside an o-word block, or is an o-word line;
- G41/G42 is active at the line;
- the program sets G92 or G10 L2/L20 before the line (the start position
  couldn't be checked);
- the program has M2/M30 before the line.

`check()` adds the machine conditions:
- the machine is on and homed;
- a home Z is known;
- the line has a move;
- the S is known when the spindle is on;
- the T doesn't come from an expression.

It warns (and still lets the start go ahead) when there are loops, ifs,
subroutine calls or expressions before the line.

## The sequence

```
G90 G53 G0 Z<home Z>          lift first; G53 ignores offsets and tool length
M6 T<n>                       only if the spindle tool differs
G43 H<h> | G43 | G49          the program's tool length at the line
S<rpm> M3|M4 + G4 P<delay>    or M5
M7 / M8 | M9
G21 G90 <G5x> G0 X Y          over the start point (mm, like the preview)
G21 G90 G94 <G5x> G1 Z F<approach>
G20|G21 G90|G91               the machine's modes back as they were
```

- The approach feed defaults to the program's F at the line, capped at
  500 mm/min, and the operator can set 10 to 5000 mm/min. The tool feeds
  down from the home Z because the program's F may be a fast cutting
  feed.
- G94 is set because G93 inverse time would misread the F.
- The sequence goes through `mdi_lines`, so the zones check it as one
  path before anything is sent.

## Limits

- Within an arc chain, a start in the middle of one arc line isn't
  possible: LinuxCNC starts at whole lines.
- Programs that change state inside subroutines or loops before the
  line: the scan can't follow them, and the dialog says so. Subroutine
  calls before the line don't run at all (the copy above).
- Other machine types: only X/Y/Z are placed. A rotary axis would need
  its start position in the sequence too, from the preview's extra axes.
