# Machine page: Go and Home buttons

`cnc_ui/widgets/machine_panel.py` (`_build_home_grid`) draws the buttons,
and `cnc_ui/linuxcnc_bridge.py` makes the moves.

## Jog groups

`_build_jog_frame` puts the jog buttons in one row of groups: the X/Y
cross (`grid`), the Z triplet or the A/C cross (`ac_grid`, the same 3 × 3
cells), the Z pair (`_z_pair_widget`, only with the A/C cross) and the
Go/Home frame. The groups are separate layouts so that the gaps between
them stretch: `addStretch(1)` after the X/Y cross and after the Z / A/C
group share out the width beyond the buttons, and the row's spacing
(`_JOG_GROUP_GAP`, 8 px) is the smallest gap. Inside a group the columns
are pinned (stretch 0, 4 px spacing). Before, fixed 64 px spacer columns
(16 px in the kiosk) sat either side of the Z column, and a leading
stretch pushed everything right; at 640 px the Home column was cut off.
The 3-axis jog frame now needs 556 px, with A/C 832 px.

## Go and Home layout

The group has five grid columns:

1. Go XYZ0 (three rows tall);
2. Go X0/Y0/Z0;
3. Go A0/B0/C0, hidden on a 3-axis machine;
4. Home, then G30, then the extra axes' Home buttons;
5. Home X/Y/Z.

Column 4 shares `_AC_HOME_TOTAL_SLOTS` (3) rows. G30 always takes one row
(`_G30_SLOTS`), and Home gets what is left, with a minimum of one.

An empty spacer column (`_GO_HOME_GAP`, 6 px) sits between the Go
buttons and the Home buttons. With the grid spacing on each side of it,
that makes a gap of about 11 px, so the two groups read apart.

The buttons are 64 px wide, and XYZ0 is 56 px. With an A/C jog cross, the
jog section needs 832 px. Check that width before you add anything to
this row.

## Moves: Z first

The machine-coordinate moves are G53. In LinuxCNC 2.9, `find_ends`
subtracts the tool offset for G53, so G53 Z is the spindle position
whatever tool is loaded. G30.1 stores that same spindle position
(`current + offsets + tool offset`). So `G53 G0 Z#5183` puts Z exactly
where `G30` will.

| Button | Lines | Why |
|---|---|---|
| Go Home (homed) | `G53 G0 Z<HOME>`, `G53 G0 X<HOME> Y<HOME>` | The operator asked for Z first, as a lift before the travel. |
| Go XYZ0 | `G53 G0 Z<HOME Z>` (only when below it), `G5x G0 X0 Y0`, `G5x G0 Z0` | Z0 is usually on the stock top. Going there first would drag the tool across the stock. Z never moves down before the travel. |
| G30 › Go | `G53 G0 Z#5183`, `G30` | G30 alone moves every axis at once. |
| G30 › Set G30 Here | `G30.1` | LinuxCNC keeps it in the parameter file. |

About these lines:

- `HOME` comes from the ini's `[JOINT_n] HOME` (`_read_ini_home_position`).
  A non-finite value refuses the move.
- Every line starts with `G90`, because MDI can carry a G91 left over from
  a program.
- Home ignores G28 on purpose: G28 goes to the stored G28 position, which
  is not the home.

The lines go out through `bridge.mdi_lines()`:

- **Checks:** the lines are checked as one path (see
  [zones.md](zones.md#mdi-check)). If any line is refused, none is sent.
- **Sending:** one mode switch, then every line in one action. LinuxCNC
  2.9 queues MDI commands (`[TASK] MDI_QUEUED_COMMANDS`, default 10).
- **Simulation:** with no interpreter, `sim_moves` (machine-coordinate
  dicts) stand in for the lines, and the position jumps. The simulated G30
  starts at 0, 0, 0, like a new parameter file.

## Confirmation

Go Home, Go XYZ0 and G30 move several axes, so each one asks first
(a safety rule in CONTRIBUTING.md). The single-axis Go X0/Y0/Z0 buttons and homing
don't ask, as before.

G30 uses `message_dialog.ask_choice` with three buttons: Cancel, Set G30
Here, and Go. Go is the default. `MessageDialog.clicked_label` tells
which button was pressed.

None of these moves runs until X, Y and Z are homed. Before that, the
Problems log says why.

## Tests

`tests/test_goto_moves.py` checks the bridge in simulation:

- the lines and the order they are sent in;
- that the Go XYZ0 lift happens only from below;
- a G30 set, then a G30 go;
- that a refusal sends nothing;
- that a bad HOME value is refused.

`tests/test_zones.py` (`test_mdi_lines_checked_from_each_end`) checks the
path check over several lines.
