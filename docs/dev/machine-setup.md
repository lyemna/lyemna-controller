# Machine setup wizard (branch `feature/machine-setup`)

A new user downloads the controller and has no machine configuration. The
wizard asks about the machine in plain steps, shows it in 3D as it is
described, and writes a LinuxCNC configuration (ini, HAL, and the
EtherCAT XML when used) that the controller then starts with. The ini
stays the reference: Settings › Setup shows what it says and changes
it through the same steps. User manual: `docs/user/machine-setup.md`.

It follows LinuxCNC's own wizards (StepConf for the parallel port,
PnCConf for Mesa cards) in what it asks, but for every machine type the
controller is meant to drive, with a 3D picture at every step and with
EtherCAT (the Lyemna R1325's) as a first-class choice.

## The steps

| Step | Asks | The 3D view shows |
|---|---|---|
| (Welcome) | Set up, open an existing ini, the simulator, keep the running ini | — (`welcome_dialog.py`) |
| Machine | name, units, type: router (moving / fixed gantry), mill, lathe, plasma; two motors on the gantry axis; Read an existing ini / the R1325 | the machine, still |
| Connection | Simulation or EtherCAT (parallel port, Mesa: phase 2); bus cycle, Read the bus, drive model, each motor's bus position, terminals | motors highlighted |
| Travel | min, max, speed (shown per minute), acceleration per axis | the travel box, axes sweeping |
| Motors | counts per turn (Stepper… helper), pulleys, pitch (Rack… helper), reverse per motor; counts/mm and motor rpm shown | motors highlighted, sweeping |
| Switches | per motor: none / home / home + limit, home input, separate limit input and its side, NC | switches highlighted |
| Homing | search direction, search / latch speed, switch position, position after homing, order, square the gantry | the homing played in order |
| Spindle | none, on / off, 0-10 V, PWM; outputs, max / min rpm, volts at max | tool |
| Probe / TLS | the probe's and the tool setter's inputs | tool |
| Safety | E-stop input, bus check, Z brake, mist / flood | — |
| Review | problems (errors stop Write), what this computer lacks, summary, Show the ini / HAL / XML; Write | the whole machine, sweeping |

The steps are the user's list (connection / travel / switches / probe /
motors / homing / safety), with Connection before Travel because the
input and output lists come from it. The 3D picture is `shapes.py`, the
same model the main 3D view can show later (phase 3).

## Files (no Qt in the feature logic)

| File | What |
|---|---|
| `cnc_ui/machine_setup/profile.py` | The machine description (a plain dict, JSON v1): checked (`clean`), defaults per type, joints from the axes, `problems` (the review), the input / output pin lists of the connection |
| `cnc_ui/machine_setup/scales.py` | Motor maths: counts per unit from counts per turn, pulleys and pitch / rack; speed checks |
| `cnc_ui/machine_setup/ini_import.py` | An existing ini (and its HAL / EtherCAT XML) read back into a profile, as far as it can |
| `cnc_ui/machine_setup/generate.py` | Profile → ini, HAL and XML text, per connection |
| `cnc_ui/machine_setup/shapes.py` | Profile → the machine as boxes / cylinders, each moved by its axes |
| `cnc_ui/machine_setup/store.py` | Writing a configuration (own folder, atomic, `.bak`), the start configuration, the switch request to the launcher |
| `cnc_ui/machine_setup/bus_scan.py` | `ethercat slaves -v` read into drives and terminals (read only) |
| `cnc_ui/widgets/setup_wizard.py` | The wizard (steps, value buttons, the 3D preview) |
| `cnc_ui/widgets/machine_preview.py` | The VTK view of `shapes` (highlight per step, sweep / homing motion, travel dimensions) |
| `cnc_ui/widgets/welcome_dialog.py` | The first-start welcome |
| `cnc_ui/widgets/machine_settings_page.py` | Settings › Setup (the ini's machine, Edit / New / Open / Simulator) and `MachineSetupFlow`, shared with the welcome |
| `tests/test_machine_setup.py` | Profile, scales, R1325 import, generation (round trip), shapes, bus scan, store, wizard pages |

## The profile

```text
{
  "version": 1,
  "name": "Lyemna R1325",
  "type": "router_moving_gantry",
  "units": "mm",
  "axes": [
    {"letter": "X", "min": 0, "max": 510, "max_velocity": 100, "max_acceleration": 60,
     "motors": [{"output": 0, "counts_per_rev": 16777216, "motor_teeth": 1, "screw_teeth": 1,
                 "pitch": 10, "reverse": false,
                 "home_input": {"pin": "lcec.0.5.din-0", "invert": true}, "limit": "home"}],
     "home": {"switch_position": -5, "final_position": 0, "search_velocity": -8, "latch_velocity": -5,
              "sequence": 1}}
     /* each motor also: "limit_input": {"pin", "invert"}, "limit_side": "min" | "max" | "both" */
  ],
  "connection": {"kind": "ethercat", "cycle_ns": 1000000,
                 "drives": [{"slave": 0, "vid": "0x00004321", "pid": "0x000010da"}],
                 "terminals": [{"slave": 4, "type": "EK1100"}]},
  "spindle": {"kind": "analog", "max_rpm": 24000, "on_output": "lcec.0.6.dout-0",
              "speed_output": "lcec.0.7.aout-0", "max_volts": 10},
  "probe": {"probe_input": {...}, "tls_input": {...}},
  "safety": {"estop_input": {...}, "bus_check": true, "z_brake_output": "lcec.0.6.dout-5"}
}
```

- Joints come from the axes in order, each motor one joint (X, Y, Y2, Z
  = joints 0..3), `COORDINATES` the axis letters with a letter repeated
  per extra motor (XYYZ), `trivkins coordinates=XYYZ kinstype=BOTH` when
  a letter repeats. A lathe is XZ with `[DISPLAY] LATHE = 1`.
- The motor's counts per unit (`scales.counts_per_unit`): counts per
  motor turn × screw teeth / motor teeth ÷ pitch (mm per screw turn, or a
  rack's mm per pinion turn); negative when `reverse`.
- An input is `{"pin", "invert"}`: a HAL pin of the connection
  (`hal_lcec` lists the EtherCAT terminals' pins) and whether it is
  active low. Every value is checked (`clean`): a profile file is input.
- Home: `switch_position` is the ini's `HOME_OFFSET` (where the switch
  is; it may sit just outside the travel, as on the R1325's X at -5),
  `final_position` its `HOME` (where the axis goes after homing, inside
  the travel).
- Gantry: two motors on one axis home together with a negative
  `HOME_SEQUENCE` (squaring: each motor latches on its own switch).

## Reading an ini back (`ini_import.py`)

- The ini (duplicate keys kept, `hal_graph.read_ini`) gives the axes
  (`[KINS] KINEMATICS coordinates=` or `[TRAJ] COORDINATES`), travel,
  speeds and the first joint's homing per axis.
- The HAL files (`hal_graph.machine_files`, `[SECTION]KEY` replaced) are
  read as nets, setp values and instances (`HalWiring`). An input is
  followed back from the pin that uses it (`joint.0.home-sw-in`) through
  logic (`not`, `and2`, `or2`, `xor2` with one fixed input, `timedelay`,
  `scale`...) to the hardware pin; each `not` flips the inversion, each
  `scale` multiplies the gain. Outputs are found the other way: each
  hardware output is traced back to what drives it (`spindle.0.forward`,
  `spindle.0.speed-out`, `iocontrol.0.coolant-mist`, Z's
  `amp-enable-out` through something named "brake").
- Pin directions come from the lcec XML (`hal_lcec.lcec_pins`), the
  HAL catalog, then name patterns for parport / hm2 / stepgen / cia402.
  "Hardware" = not LinuxCNC's own pins, not a bus state, not a loaded
  component.
- Motors: the reader of `joint.N.motor-pos-cmd` (cia402 → its
  `drv-target-position`'s lcec slave and `pos-scale`; stepgen → its
  number and `position-scale`; else `[JOINT_N] SCALE`).
- A scale is split into counts per turn and pitch by a guess
  (`split_scale`): the first common pitch (10, 5, 20...) that gives a
  round count (a power of two, a multiple of 200 or 1000). The R1325's
  1677721.6 is 2^24 counts at 10 mm. The wizard shows it to correct.
- Probe / TLS: `[DISPLAY] PROBE_PIN` / `TLS_PIN` when set (the
  controller's own keys), else the leaves of `motion.probe-input` in
  order. E-stop: the hardware leaf of `iocontrol.0.emc-enable-in`; the
  bus check when `lcec.0.all-op` is in the chain.
- `machine_setup.json` beside the ini (written by the wizard) is read
  first, and the ini's values laid over it: the profile keeps what an
  ini can't say (pitch apart from counts, pulleys), the ini wins for the
  rest. Without it (a hand edit), the same machine is read from the ini
  and HAL alone (tested both ways).

## Writing a configuration (`generate.py`, `store.py`)

- A new configuration goes to `machines/<slug>/` next to `main.py`: its
  ini, HAL, XML, `machine_setup.json`, an empty `tool.tbl` and
  `<slug>.var`, and its own `subroutines/`. The ini's
  `SUBROUTINE_PATH = subroutines:<app>/subroutines` puts that folder
  first: the settings files the stores write at start (ATC, TLS, probe,
  macros, into the first folder) stay this machine's, and the shared
  routines (M6, probing) are found after it. `[DISPLAY] DISPLAY` is the
  absolute `main.py`, so the app folder may not hold spaces (LinuxCNC
  splits ini values on them; refused with a message).
- The simulator, `lyemna_machine.ini` and any other configuration are
  never written. Files are written atomically; one there already (with
  other content) is kept as `.bak` first.
- Simulation: `HALFILE = LIB:basic_sim.tcl -no_use_hal_manualtoolchange`
  (simulated drives and home switches for any joint count, as the
  controller's own simulator). EtherCAT: the R1325's pattern, see
  below. Parallel port / Mesa: refused until phase 2.
- Joint limits, speeds and accelerations are the axis' (LinuxCNC
  refuses joint limits inside the axis'; equal speeds are the safe
  choice). A motor without a home switch homes where it stands (search
  and latch 0). `HOME_IGNORE_LIMITS = YES` when the home switch is the
  limit too. `SCALE` is a custom key, read by the HAL (`setp
  cia402.N.pos-scale [JOINT_N]SCALE`).
- EtherCAT HAL: `lcec` + `cia402 count=<joints>` (CSP mode), threads
  read → cia402 read → logic → motion → cia402 write → write. Each input
  once on one signal (a `not` named `<signal>-not` when NC); the home
  switch also on the limit pin of the end the search goes to; E-stop
  chain `estop-hw-and` (input, `lcec.0.all-op`) and `estop-and`
  (`user-enable-out`) into `emc-enable-in`; each drive's `drv-fault`
  into `joint.N.amp-fault-in`; Z brake after `stat-op-enabled` and a
  0.1 s delay; spindle `forward` on its output, `speed-out-abs` × gain
  into the analog output (0..1 is its full 10 V), its enable on
  `spindle.0.on`; probe and TLS through an `or2` into
  `motion.probe-input`; `[DISPLAY] PROBE_PIN` / `TLS_PIN` the active-high
  pins. Tool change loops back (M6 is remapped).
- XML: drives as generic slaves with the standard CiA402 CSP PDOs
  (1600 / 1A00, as the EL7) and DC sync; terminals by type; in bus order.
  Drive-specific SDOs (current, gains) are not written: copy them from
  the drive's ESI / manual.
- `generate.system_notes`: the review says when this computer lacks the
  lcec driver or the `cia402` component (it comes with
  linuxcnc-ethercat 1.47+, or hal-cia402; the Pi has lcec 1.45 without
  it). The files are still written, for the machine's computer.
- Differences from the R1325's own EL7_machine.hal, on purpose: the
  drive faults are wired; a home switch that is also a limit is on the
  limit of the end the search goes to (the R1325's Y switches search +
  and are on `neg-lim-sw-in`); the ATC's drawbar / tool sensors,
  unclamp and rack valves and the spindle's drawbar interlock are not in
  the wizard yet (phase 2).

## The 3D view (`machine_preview.py`)

- The wizard is an opaque dialog (`SetupWizard.SEE_THROUGH = False`).
  In a translucent window (`WA_TranslucentBackground`, the other
  dialogs), VTK's picture keeps its alpha, and a native VTK window isn't
  drawn at all on Windows. So the window behind showed where the
  machine should be. The wizard is drawn over a darkened snapshot
  instead (`FramelessDialog._cover_host`).
- Two renderers on one camera: the machine (layer 0) and the texts
  (layer 1, `InteractiveOff` so drags turn layer 0). Motor / switch
  names and the dimensions' lengths are in layer 1, so a frame rail or
  a gantry leg never hides them; the dimension lines stay in layer 0.
- Motor / switch names (13 px) and the dimensions' values (15 px) are
  billboards on a solid chip, as the Design view's: a fixed size on
  screen (`vtkVectorText` followers grew huge when zoomed in). In the
  text layer nothing cuts into them; billboards drawn with the parts
  left ghost and broken letters.
- The dimensions' gap and the names' distance from their part come
  from the whole machine's bounds (`text_height`, 3.5 %), not the
  travel: the view frames the
  whole machine, so they keep one size on screen (a mill's short travel
  gave unreadable texts).
- `dimensions(profile, parts)` (no VTK, tested) places one line per
  travel, outside `shapes.bounds`, with extension lines to the travel
  box, arrowheads and the value in the middle, styled as the CAD Kernel
  plugin's sketch dimensions; they move with the travel box's `follows` (a fixed gantry's
  table). A lathe has Z along world X and X along world Y.
- Motors are in `AXIS_X/Y/Z_COLOR`. The step's motors get an orange
  `vtkOutlineSource` box 1.25 × their size: the motor's own edges
  showed its triangles' diagonals. Nothing is translucent.
- The travel box is in viewport3d's machine-bounds blue
  (`MACHINE_BOUNDS_COLOR`), without its orange corner ticks.
  It is a `vtkOutlineSource`: `vtkFeatureEdges` of a
  `vtkCubeSource` gave no lines (its faces share no points), so it was
  never drawn before.
- Direction chips ("-X" / "+X") come with each dimension
  (`dimensions(...)`'s `ends`). The home icon is a Qt label over the
  view (VTK draws no fixed-size picture): `home_point(profile, parts)`
  (tested) is projected with `WorldToDisplay` after every render (the
  renderer's `EndEvent`, deferred by a zero timer so the label is not
  moved inside a paint), and on resize.
- `view_buttons` turns the pan button into orbit: the small view has
  no Fit button to bring a panned machine back.

## Starting with a configuration

- The start configuration is in the state folder's `machine.json`
  (`{"start_ini", "chosen"}`, mode 0600); `main.py` without an ini
  argument starts it (`store.start_ini()`, else the simulator);
  `python3 main.py other.ini` still wins.
- Start it now: in the simulation (no LinuxCNC) the app restarts itself
  (as the zoom's Restart now). Under main.py's launcher (it runs
  `linuxcnc` on a pty and sets `LYEMNA_LAUNCHER=1`), the screen writes
  `machine_switch` in the state folder and closes; the launcher sees it
  when LinuxCNC has exited and starts the new ini. A request left by a
  session that did not close is dropped. Started by `linuxcnc x.ini`
  directly, only "At the next start" is offered.
- The welcome shows after the start checks while `chosen` is false; Set
  up, Open, Simulator and Keep set it, Later doesn't.

## Research notes (LinuxCNC 2.9.8, the Pi's own StepConf / PnCConf sources)

- StepConf: `SCALE = steps × microsteps × pulley ratio / pitch`;
  `STEPGEN_MAXACCEL = 1.25 × MAX_ACCELERATION`; FERROR / MIN_FERROR
  1 / 0.25 mm; parport HAL `loadrt hal_parport cfg="0x378 out"`,
  `stepgen step_type=0,...`, make-pulses in the base thread; a gantry is
  a second step/dir pair on the same letter (tandem joints, negative
  `HOME_SEQUENCE` only when each joint has its switch).
- Mesa (PnCConf): `hm2_eth board_ip=... config="num_stepgens=5 ..."`,
  read first and write last in the servo thread, no base thread,
  watchdog 5 ms; 7i96S inputs `inm.00.input-NN`, SSR / outm outputs;
  stepgens in velocity mode with PID.
- Modbus is for VFDs and slow I/O (`mb2hal`, `hy_vfd`, `vfdmod`), never
  for motion.
- Kinematics: lathe `coordinates=XZ` + `[DISPLAY] LATHE = 1` (+ `G18` at
  start); 4th axis `XYZA` with `TYPE = ANGULAR`; 5-axis trunnion
  `xyzac-trt-kins`; robot arms `genserkins`; plasma (QtPlasmaC) has
  axis speeds at 2× the joints' with `OFFSET_AV_RATIO = 0.5`.
- Safety: `emc-enable-in` false on an external E-stop; AND the
  hardware chain, the fieldbus health and `user-enable-out`; drive
  faults on `amp-fault-in`; never a loop-back on a real machine.

## Safety

- The generated HAL always has an E-stop chain into
  `iocontrol.0.emc-enable-in` (the hardware input, the EtherCAT bus
  state, `user-enable-out`), never a loop-back on a real machine. The
  wizard refuses to write a real (not simulated) machine without an
  E-stop input.
- Soft limits are the travel; a joint's speed and acceleration are at
  least its axis' (LinuxCNC refuses less).
- The review lists what still has to be checked by hand: direction of
  each motor at low speed, switches, E-stop, before any homing.
- The wizard never moves the machine. It writes files only.

## Phases

1. (done) Profile, scales, import of an ini (the R1325 as the first
   example), generation for Simulation and EtherCAT (CiA402 drives,
   Beckhoff terminals), bus scan, shapes for router / mill / lathe /
   plasma, the wizard and its 3D preview, the welcome, Settings › Setup,
   docs.
2. Parallel port (StepConf's pins, base thread, driver timing presets)
   and Mesa (7i96S / 7i76E) generation; 4th rotary axis in shapes and
   generation; the ATC's sensors and valves, the pendant and the
   post-GUI HAL files; per-drive SDO settings.
3. The machine model in the main 3D view, moving with the machine.
4. Spindle VFD over Modbus (`mb2hal` / `vfdmod`), plasma THC, 5-axis
   trunnion and robot arm kinematics.
