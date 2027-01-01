# Lyemna Controller manual

The Lyemna Controller is the touch screen that runs your Lyemna CNC
machine. It sits on top of LinuxCNC, the software that moves the motors.
From this screen you switch the machine on, home it, set your work zero,
load and check a program in 3D, and run it. It also changes tools, probes
your part, measures tool lengths, keeps the tool away from your vise and
clamps, and can even draw a simple part and make its program for you.

![The Lyemna Controller screen](images/layout.png)

## Chapters

Read them in this order the first time.

1. [Machine setup](machine-setup.md): the first start, and describing
   your machine with the setup wizard.
2. [Getting started](getting-started.md): your first job, from power on
   to Play, and the screen at a glance.
3. [Top bar](top-bar.md): the machine's state, and the MPG, Probe and TLS
   badges.
4. [E-Stop and Reset](e-stop.md): stopping the machine and starting
   again.
5. [Machine page](machine.md): position, Zero, jogging, homing, MDI and
   the message logs.
6. [Program page](program.md): load, read, search and edit a program.
7. [3D view](3d-view.md): the toolpath, the grid and the work zero.
8. [Spindle](spindle.md): start, stop and set the spindle speed.
9. [Tools](tools.md): the tool table and the library of bits and
   holders.
10. [ATC](atc.md): the automatic tool changer and manual tool changes.
11. [Probe](probe.md): find edges, corners and centres with the touch
    probe, and measure tools on the tool length sensor.
12. [Zones](zones.md): areas the tool must never enter (vise, clamps,
    rack).
13. [Calculator](calculator.md): a calculator for the workshop.
14. [Design a part](part-designer.md): draw a simple part on the
    controller.
15. [ncCam](nccam.md): turn a STEP file or a design into a program.
16. [Plugins](plugins.md): add extra pages and buttons.
17. [HAL connections](hal.md): the machine's HAL wiring as nodes
    and wires (experimental).
18. [ESP32 test inputs and outputs](esp32-io.md): buttons, LEDs and
    knobs on an ESP32 board, to try HAL without the machine.
19. [Help](help.md): this manual, the G-code reference, drawings and the
    startup G-code.
20. [Interface](interface.md): scrollbars, keyboard and mouse settings.
21. [Theme](theme.md): the controller's colours.
22. [G-code reference](gcode-reference.md): the codes you can use in a
    program.
23. [Troubleshooting](troubleshooting.md): common problems and what to
    do.

## Safety first

This controller moves a real machine.

- Keep the red mushroom E-Stop on the machine within reach. The buttons
  on the screen and on the pendant are a convenience, not a safety
  device.
- Read every confirmation before you tap it. The controller asks before
  anything that moves the machine on its own or can drop a tool.
- Run a new program the first time with the feed override low.
