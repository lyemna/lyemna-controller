---
title: Lyemna Controller
description: A touch-screen CNC controller for LinuxCNC
---

The Lyemna Controller is a modern screen for machines that run LinuxCNC.
Home the machine, set the work zero, check a program in 3D and run it. It
also probes parts, changes tools, draws parts and turns STEP files into
G-code.

![The Lyemna Controller screen](user/images/layout.png)

## Start here

- **[Installation guide](INSTALL.md)**: what you need, and every step from
  an empty computer to the simulation, then your own machine.
- **[User manual](user/README.md)**: how to use each page.
  New here? Begin with [Getting started](user/getting-started.md).
- **[Plugin guide](plugins.md)**: add your own pages and buttons, with the
  [plugin API reference](plugin-api.md).

You can try it without a machine: the simulation needs only a computer with
LinuxCNC.

## Help and news

- [Troubleshooting](user/troubleshooting.md): common problems and what to do.
- [Changelog](CHANGELOG.md): what changed in each version.
- [Source code](https://github.com/lyemna/lyemna-controller) and
  [questions or bug reports](https://github.com/lyemna/lyemna-controller/issues).

## Safety

This software moves a real machine, and its buttons are not a safety device.
Always have a hard-wired E-stop within reach.

## License

Free software: GPL-2.0-or-later, with an exception that lets plugins have any
license.
