# Machine setup

The first time the controller starts, it asks which machine it drives.
The **setup wizard** describes your machine in a few steps, draws it in
3D as you go, and writes its LinuxCNC configuration for you. You never
have to edit an ini or HAL file by hand.

The wizard only writes files. It never moves the machine.

## The welcome

At the first start a welcome window offers:

- **Set up my machine**: the wizard (below).
- **Open a configuration**: a LinuxCNC `.ini` you already have, made by
  StepConf, PnCConf or by hand.
- **Try the simulator**: no machine. Learn the controller and run
  programs on a simulated router.
- **Keep \<name\>.ini**: keep the configuration running now. This only
  shows when the controller was started with one.

**Later** asks again at the next start. Whatever you pick, you can
change it later in **Settings › Setup**.

## The steps

The wizard has the 3D machine on the left and the step on the right.
The 3D machine shows the length of each axis' travel ("X 1200 mm"),
which way each axis goes (-X at one end of its line, +X at the
other), and its motors in the axis colours: red X, green Y, blue Z.
The orange home icon is where the machine stops once it is homed: it
follows the Homing step's "position after homing". Drag on
it to turn it round, and use the mouse wheel to zoom.
Tap a step's name at the top to go straight to it, or use **Back** and
**Next**. The line at the bottom says what still needs fixing.

1. **Machine**: the name, the units, and the type:
   - router with a moving gantry;
   - router with a fixed gantry (the table moves);
   - mill;
   - lathe;
   - plasma table.

   On a gantry, tick **Two motors on Y** when each side has its own
   motor. **Read an existing ini…** fills every step from a
   configuration you already have; the file you read is not changed.
   **The R1325 (example)** loads Lyemna's own router.
2. **Connection**: how the controller talks to the drives.
   - **Simulation**: no machine. LinuxCNC simulates the drives and the
     home switches.
   - **EtherCAT**: servo drives and Beckhoff terminals on one cable.
     **Read the bus** lists what is plugged in. Otherwise set each
     motor's drive position and the terminals by hand, in the order of
     the cable.
   - Parallel port and Mesa cards come in a later version.
3. **Travel**: the lowest and highest position of each axis, its top
   speed and its acceleration. LinuxCNC never moves past the travel once
   the machine is homed. The 3D view sweeps each axis across it.
4. **Motors**: what one motor turn moves.
   - **Counts per motor turn**: a stepper is full steps × microsteps
     (**Stepper…** works it out); a servo is its encoder counts, or the
     drive's electronic gear.
   - **Pulley teeth**: on the motor, and on the screw or pinion.
   - **Pitch**: how far one screw turn moves the axis. For a rack,
     **Rack…** works it out from the pinion's teeth and the rack's
     module.
   - **Reverse**: when a motor turns the wrong way.

   Under each axis the wizard shows the counts per mm and the motor's
   speed at top speed.
5. **Switches**: for each motor, no switch, a home switch, or a home
   switch that is also the limit at that end. A separate limit
   (overtravel) switch can guard the other end. Pick each switch's
   input. Tick **NC** for normally closed switches: they read off when
   pressed, and a cut wire then reads as pressed, which is safer.
6. **Homing**: for each axis:
   - which end it searches toward, and the search and latch speeds;
   - where the switch is, and where the axis goes after homing;
   - its order (Z usually first, to lift the tool).

   On a gantry, **Square the gantry** homes both motors together, each
   on its own switch, so the gantry ends up square. The 3D view plays
   the homing.
7. **Spindle**: none, on / off, or a VFD with a 0-10 V speed input:
   its outputs, top speed and the volts at top speed.
8. **Probe / TLS**: the 3D probe's input and the tool length sensor's
   input.
9. **Safety**: the E-stop chain's input (a real machine is not written
   without it), and whether to stop when the EtherCAT bus is not fully
   running. Also the Z brake output, and the mist and flood outputs.
10. **Review**: everything at a glance, what is wrong (in red, it stops
    **Write**) and what to check (in yellow). **Show the ini / HAL /
    XML** shows the files before they are written.

**Write** saves the configuration in its own folder,
`machines/<name>/`, next to the controller. If the folder is there
already, the old files are kept as `.bak`. Then choose when to start
with it:

- **Start it now**: the controller closes and starts again with the new
  machine.
- **At the next start**.
- **Not now**.

## Before the first move

The wizard can't see your machine. After writing a real machine:

1. Keep the E-stop in reach. Check that pressing it stops everything.
2. Jog each axis a little at low speed. Check that it moves the right
   way (else tick **Reverse**) and the right distance: jog 10 mm and
   measure. If the distance is wrong, check the counts and the pitch.
3. Press each switch by hand and check that the controller sees it.
4. Only then home the machine.

## Settings › Setup

Settings › Setup shows the machine the controller runs, read from its
configuration: the type, the connection, the drives and terminals, each
axis and motor, the spindle, the probe and the E-stop. It also lists
anything it could not read.

- **Edit in the wizard** opens this machine in the wizard. It writes a
  new configuration in `machines/`; the files you started from are
  never changed.
- **New machine** starts the wizard from scratch.
- **Open a configuration** and **Use the simulator** choose what the
  controller starts with.

An ini edited by hand after the wizard is shown here as it is now: the
ini stays the reference.
