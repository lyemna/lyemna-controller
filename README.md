# Lyemna Controller

**A modern touch-screen CNC controller for LinuxCNC.** Free software, by
[Lyemna](https://lyemna.com).

![The controller: 3D view, top bar, bottom panel and machine page](docs/user/images/layout.png)

> **Safety:** this software moves a real machine. The screen is not a
> safety device: wire the E-stop in hardware, try every program in the
> simulation first, and keep a hand on the E-stop. There is no warranty
> (see `LICENSE`).

## What it does

- **Run programs**: 3D toolpath, job progress, start from a line, MDI,
  macros.
- **Set up the work**: jogging, work offsets, touch probe and tool length
  sensor.
- **Change tools**: tool table, tool library, automatic tool changer.
- **Protect the machine**: zones the tool must not enter.
- **Make programs**: ncCam turns a STEP file into G-code, and a simple
  part designer draws 2.5D parts.
- **Fit your screen**: landscape, portrait kiosk or desktop with a mouse,
  in three themes.
- **Design in 3D**: sketches, extrudes, fillets and a node graph, with STEP
  export (built in; its CAD engine is an extra 1 GB download).
- **Extend it**: [plugins](docs/plugins.md) with a documented API.

| ncCam | Zones |
|---|---|
| ![ncCam](docs/user/images/nccam-page.png) | ![Zones](docs/user/images/zones-page.png) |

## Where it stands

It is used on a 3-axis gantry router with EtherCAT drives.

| | |
|---|---|
| Simulation, no machine needed | Works |
| 3-axis router, EtherCAT drives | Works on our machine; yours needs its own configuration |
| A LinuxCNC configuration you already have | Can be opened from the setup wizard; little tested so far |
| Parallel port and Mesa cards in the setup wizard | Not yet |
| 4 and 5 axes, robot arm | Planned |

## Install

You need a computer with **LinuxCNC 2.9 on Debian 13**. The easiest start
is the LinuxCNC image, for a PC or a Raspberry Pi. Then:

```bash
sudo apt install git
git clone https://github.com/lyemna/lyemna-controller.git ~/linuxcnc/configs/lyemna-controller
cd ~/linuxcnc/configs/lyemna-controller
./install.sh
linuxcnc lyemna_sim.ini
```

**[The installation guide](docs/INSTALL.md)** has the requirements and
every step, from an empty computer to your own machine. Prefer not to run a
script? It also shows how to
[install by hand](docs/INSTALL.md#install-by-hand-without-the-script).

## Learn more

- [Operator manual](docs/user/README.md), also on the Help page in the app
- [Writing plugins](docs/plugins.md) and the [plugin API](docs/plugin-api.md)
- [HAL examples](examples/hal/README.md)
- [Changelog](docs/CHANGELOG.md)
- Developer notes: `docs/dev/`

## Take part

Bug reports, ideas and changes are welcome: see
[CONTRIBUTING.md](CONTRIBUTING.md). Report security problems privately, as
[SECURITY.md](SECURITY.md) explains.

## License

- **The controller** is free software: **GPL-2.0-or-later**
  ([LICENSE](LICENSE)) with the
  [Lyemna Plugin Exception](PLUGIN-EXCEPTION.md). You may use, study,
  change, share and sell it, as long as you keep it under the same license
  and give its source code.
- **Lyemna's plugins** (`builtin_plugins/`, `examples/plugins/`) are free software under the
  same license. Plugins made by others may have any license, paid and
  closed ones included.
- **Third-party software** keeps its own license
  ([THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)).

The Lyemna name and logo are trademarks of Lyemna, and the license of the
code gives no right to them: a modified version you distribute must not
present itself as a Lyemna product. This project is not made or endorsed
by the LinuxCNC project.

Copyright (C) 2025-2026 Lyemna. Author: Mohamed Bakhouche.
