# Lyemna CNC Control

The Lyemna Controller is a modern screen for machines that run LinuxCNC.
Home the machine, set the work zero, check a program in 3D and run it. It
also probes parts, changes tools, draws parts and turns STEP files into
G-code.

![The controller in simulation: a program in 3D, the jog buttons and the spindle and feed panel](user/images/controller.png)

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

<!-- The website's left menu. -->

```{toctree}
:hidden:
:caption: Get started

INSTALL
user/README
user/machine-setup
user/getting-started
```

```{toctree}
:hidden:
:caption: Run the machine

user/top-bar
user/e-stop
user/machine
user/program
user/3d-view
user/spindle
user/tools
user/atc
user/probe
user/zones
user/calculator
```

```{toctree}
:hidden:
:caption: Design and CAM

user/part-designer
user/nccam
```

```{toctree}
:hidden:
:caption: Settings and help

user/interface
user/theme
user/plugins
user/help
user/gcode-reference
user/troubleshooting
```

```{toctree}
:hidden:
:caption: Electronics

user/hal
user/esp32-io
```

```{toctree}
:hidden:
:caption: For developers

Write plugins <plugins>
plugin-api
dev/index
CHANGELOG
```
