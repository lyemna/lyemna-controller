# Spindle speed in the UI

Bridge: `cnc_ui/linuxcnc_bridge.py` (`commanded_spindle_speed`,
`actual_spindle_rpm`, both pure and tested in `tests/test_spindle_speed.py`).
UI: `cnc_ui/widgets/fixedside.py`.

## S readout: `speedChanged(speed, override, on)`

- Spindle on: `abs(stat.spindle[0]['speed'])`, motion's commanded speed.
  Task runs an S change in order with the moves, so it changes when the
  line runs.
- Spindle off: `stat.settings[2]`, the interpreter's modal S (what the
  next M3/M4 would use).
- **Why not `settings[2]` always** (the old behaviour): the interpreter
  reads ahead of motion, so during a program it showed an S that was still
  lines away.
- `speed` never includes the override; the override is the second value.

## Actual rpm: `spindleFeedbackChanged(actual, load)`

- `[DISPLAY] SPINDLE_SPEED_PIN` (default `spindle.0.speed-in`, rev/s)
  when a HAL signal drives it (`hal.pin_has_writer`).
- Otherwise `spindle.0.speed-out` (rpm, override and limits applied),
  and 0 while the spindle is off; -1 ("--") if that can't be read.
- **Why**: the EL7 machine's spindle is open loop (0-10 V on the EL4002,
  `EL7_machine.hal`, no encoder), so `speed-in` is unconnected and read 0
  while the spindle turned. The sim nets `speed-in` (`lyemna_sim_cmds.hal`),
  so it still shows the simulated feedback.

## Set RPM box follows the program

`FixedSideWidget._follow_commanded_rpm`: while the spindle is on and the
box has no focus, its value is set to the commanded S. `setValue` emits no
`editingFinished`, so following never sends an M3 back. Off, or while the
operator types, the box is left alone.

## Bottom panel tooltips

Flood, Mist, TLS, Rack and Dust air name the G-code doing the same job
(set in `FixedSideWidget.bind` and `_valve_buttons`). The buttons
themselves don't send that G-code: Flood / Mist use `set_flood` /
`set_mist`, so each switches alone (M9 would turn both off), and Dust air
uses `set_digital_output`. The Dust air tooltip's `P` number is read
from the ATC settings at each `_refresh_valves`, so it follows a change
of the dedust output.

## Other machine types

Spindle 0 only, like the rest of the panel. A lathe or multi-spindle
machine would loop over `stat.spindle` and `spindle.N.*`.

## Demo program

`nc_files/lyemna.nc` turns the spindle on with `S18000 M3` at Z10, waits
5 s (`G4 P5`) because the drive has no at-speed signal, and stops it with
`M5` before `M02`.
