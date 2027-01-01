# Getting started

This chapter takes you through a first job: switch on, home, set the
work zero, load a program, check it, and run it. Then it shows where
everything is on the screen.

![The whole screen: top bar, sidebar, 3D view, bottom panel and the page on the right](images/layout.png)

## Your first job

### 1. Power on

Switch the machine on at its main switch, then start the controller if
it doesn't start by itself (that depends on how your machine was set
up). It opens on the **Machine** page. When the controller starts, the
machine is always stopped (E-Stop), so nothing can move yet.

### 2. Release the E-Stop

1. If the red mushroom button on the machine is pressed, turn it to
   release it.
2. Tap **E-Stop** in the **Main** panel at the bottom right. It turns red:
   the stop is released and the button is ready to use again.

See [E-Stop and Reset](e-stop.md) for more.

### 3. Switch the machine on

Tap **Reset** in the **Main** panel. The motors get power and the button
lights up. **Reset** stays grey while the E-Stop is pressed: release the
E-Stop first.

Tap **Reset** again to switch the motors off.

### 4. Home all axes

The machine has to find its home switches before it knows where it is.

On the **Machine** page, the big **Home** button blinks orange while
an axis is not homed. Tap it. The X, Y and Z axes go to their home
switches; the Home buttons turn green while their axes move.
When an axis is homed, its **Home** button shows a homed icon instead of
the word "Home", and the blinking stops.

You can also home one axis alone with its own **X**, **Y** or **Z**
Home button.

Until the machine is homed, the controller refuses to run a program,
to probe, to jog with the keyboard arrows and to use the **Go** buttons.

### 5. Set the work zero

The work zero is the point of your part that the program calls X0 Y0 Z0.

1. Pick the workspace (G54 is the usual one) in the **Workspace** box of
   the 3D view.
2. Jog the tool to the point you want as zero (see
   [Machine page](machine.md)).
3. Tap the **Zero** button of each axis above the position readout (**X**,
   **Y**, **Z**). That axis now reads 0 in the **Workspace** row.

With a touch probe, the **Probe** page finds an edge, a corner or a
centre for you and sets the zero there. See [Probe](probe.md).

### 6. Load a program

Open **Program** in the sidebar and tap **Load File**, or tap the folder
button next to **Play** at the bottom of the 3D view. The file browser
shows the **nc_files** folder on one side and a USB stick on the other.
A program you pick on the USB stick is copied into nc_files first, so
pulling the stick out can't stop a running job.

### 7. Check it in the 3D view

The 3D view draws the toolpath on the grid, at your work zero. Before
you run, check:

- the path sits where your stock is;
- no part of the path is drawn red. Red means the move leaves the
  machine's travel or enters a zone. A message says which line and what
  to do;
- the tools the program uses are in the tool table with the right
  lengths (see [Tools](tools.md)).

See [3D view](3d-view.md).

### 8. Run

At the bottom of the 3D view:

- **Play** starts the program, or carries on after a pause.
- **Pause** stops the motion and keeps your place.
- **Stop** stops the program.

While it runs or is paused, the **Job Progress** card above that bar shows
how far the job is (per cent), the time left and the whole job's time,
and **Lines**: the program line running and how many lines the program
has, the same numbers as the G-code view.

While it runs, the Feed / Speed panel shows the feed (**F**), the spindle
speed (**S**) and the override sliders: slide them to slow the feed or
the spindle down, or speed them up.

Run a new program the first time with the feed override low and a hand
near the E-Stop.

## The screen at a glance

### Top bar

Across the top: the Lyemna logo and version, the machine's name, the
units, CPU and memory use, the **MPG**, **Probe** and **TLS** badges,
Wi-Fi, Bluetooth and the clock. See [Top bar](top-bar.md).

![The top bar](images/top-bar.png)

### Sidebar

The column of buttons on the left opens the sections:

![The sidebar](images/sidebar.png)

| Button | What it opens |
|---|---|
| **Machine** | Position, Zero, jogging, homing, MDI and logs. See [Machine page](machine.md). |
| **Program** | The loaded program and the editor. See [Program page](program.md). |
| **Tools** | The tool table and the tool library. See [Tools](tools.md). |
| **ATC** | The automatic tool changer. See [ATC](atc.md). |
| **Probe** | Probing routines with the touch probe. See [Probe](probe.md). |
| **Zones** | Areas the tool must not enter. See [Zones](zones.md). |
| **Design** | Draw a part. See [Design a part](part-designer.md). |
| **ncCam** | Make a program from a part. See [ncCam](nccam.md). |
| **Calculator** | A calculator. See [Calculator](calculator.md). |
| **Plugins** | Pages added by plugins. See [Plugins](plugins.md). |
| **Settings** | The settings window (it opens over the screen). |
| **Help** | This manual and more. See [Help](help.md). |
| **Shutdown** | At the bottom: closes the controller, after you confirm. |

### Left column: 3D view and bottom panel

The large area on the left is the **3D view** of the machine, the tool
and the program. It has the **Play**, **Pause** and **Stop** bar at the
bottom, the workspace box, the view buttons and the tool rack. In the
**Zones**, **Design** and **ncCam** sections, their own map or drawing
takes its place.

Under it, the **bottom panel**:

![The bottom panel: Spindle, Feed / Speed and Main](images/bottom-panel.png)

- **Spindle**: **REV**, **STOP**, **FWD**, the actual and set speed, the
  spindle load and **Dust air**. See [Spindle](spindle.md).
- **Feed / Speed**: the tool number (**T**), feed (**F**), spindle speed
  (**S**) and maximum speed (**V**), each with its override slider. On a
  wide screen it stops at a comfortable width and the three panels sit
  together in the middle.
- **Main**: **E-Stop**, **Reset**, **Flood**, **Mist**, **TLS** (measure
  the tool) and **Rack** (open or close the tool rack).

Number fields have no up / down arrows: tap the field and type the value
(on-screen keyboard or a real one).

In **Design**, **ncCam** and **Zones** the bottom panel is hidden, so
their view uses the whole height (Design shows its toolbar there). It
comes back by itself while a program runs. With it hidden, the on-screen
**E-Stop** and **Reset** are not on the screen either: use the machine's
E-stop button, which always works, or go to another section.

Hold the mouse over **Flood**, **Mist**, **TLS**, **Rack** or **Dust air**
to see the G-code that does the same thing, for example M8 / M9 for
Flood. You can put it in a program or type it in MDI.

### Right column: the page and the keyboard

On the right is the page of the section you picked in the sidebar.
Under it is the on-screen keyboard. Tap a text box to type in it. If you
use a real keyboard, you can hide the on-screen one (see
[Interface](interface.md)).

### Settings

**Settings** in the sidebar opens the settings window over the screen.
Pick a page in the list on its left. Most pages keep your changes until
you tap **Save**; **Close** (or ✕) drops them.

![The Settings window](images/settings-dialog.png)
