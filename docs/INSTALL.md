# Installation guide

From an empty computer to the controller running in simulation, then on
your own machine.

## What you need

| | |
|---|---|
| Computer | A 64-bit PC, or a Raspberry Pi 4 or 5. We use a PC on the machine and a Raspberry Pi 5 for tests |
| Memory | 4 GB or more suggested |
| Screen | Made for 1920 × 1080, touch or mouse |
| System | Debian 13 (trixie) |
| LinuxCNC | 2.9 (we use 2.9.8) |
| Internet | During the installation |
| USB stick or SD card | For the LinuxCNC image |

For a real machine you also need a **hard-wired E-stop** and drives that
LinuxCNC supports. To try the simulation you need nothing else.

Not supported: Debian 12 and older, and LinuxCNC in a virtual machine for
moving a real machine (fine for the simulation).

## 1. Install LinuxCNC

*Already have LinuxCNC 2.9 on Debian 13? Go to step 2.*

**Installing erases the disk.** Save your files first.

1. Download the image from
   [linuxcnc.org/downloads](https://www.linuxcnc.org/downloads/):
   - **PC**: the Debian 13 (Trixie) ISO, "amd64";
   - **Raspberry Pi 4 or 5**: the Trixie image, "arm64".
2. Check the download against the checksum on that page, if it gives one:
   `sha256sum <file>`.
3. Write it to a USB stick (PC) or an SD card (Pi), for example with
   [balenaEtcher](https://etcher.balena.io/) or Raspberry Pi Imager.
4. Start the computer from it. On a PC, choose the installer and follow
   it. Keep the network cable plugged in.
5. Start the installed system, open a terminal and update it:

   ```bash
   sudo apt update
   sudo apt full-upgrade
   ```

6. Check it:

   ```bash
   . /etc/os-release && echo "$VERSION_CODENAME"    # trixie
   dpkg -s linuxcnc-uspace | grep Version           # 2.9.x
   ```

On a PC that will move a machine, also run LinuxCNC's latency test for a
while (see the
[LinuxCNC documentation](https://linuxcnc.org/docs/stable/html/)).

## 2. Install the controller

```bash
sudo apt install git
git clone https://github.com/lyemna/lyemna-controller.git ~/linuxcnc/configs/lyemna-controller
cd ~/linuxcnc/configs/lyemna-controller
./install.sh
```

`install.sh` checks the system, installs the missing Debian packages (it
asks for your password for that) and adds **Lyemna Controller
(simulation)** to the applications menu. `./install.sh --check` only says
what is missing. Run it as your normal user, not with `sudo`.

Keep the folder in your home folder: the controller saves its settings in
it.

**Without git:** download `lyemna-controller-v….tar.gz` and `SHA256SUMS`
from the [releases page](https://github.com/lyemna/lyemna-controller/releases),
then:

```bash
sha256sum -c SHA256SUMS        # must say OK
mkdir -p ~/linuxcnc/configs
tar xf lyemna-controller-v*.tar.gz -C ~/linuxcnc/configs
cd ~/linuxcnc/configs/lyemna-controller && ./install.sh
```

## 3. Try the simulation

```bash
linuxcnc ~/linuxcnc/configs/lyemna-controller/lyemna_sim.ini
```

The first start asks which machine you have: choose **Try the
simulator**. Then follow [Getting started](user/getting-started.md): E-Stop,
Reset, Home, and Play on the program that is already loaded.

## 3D design (optional)

Design draws 2D parts right away. For 3D parts and STEP export it needs a
CAD engine (OpenCASCADE): free, about 1 GB, installed once per computer.
Its packages are checked against pinned hashes.

```bash
cd ~/linuxcnc/configs/lyemna-controller
sudo python3 tools/install_cad_kernel.py
```

Then start the controller again. Later, run the same command to update it,
or add `--remove` to remove it.

## Plugins (optional)

The plugins in `examples/plugins/` are free and not installed by default.
To install one and switch it on, for example the Operator page:

```bash
cd ~/linuxcnc/configs/lyemna-controller
python3 tools/dev_plugin.py examples/plugins/operator_page
```

Don't install `xhc_whb04b_6` unless you have that wireless pendant: it
takes over the jog signals.

## 4. Your own machine

> Every machine is different: its drives, scales, limits and inputs. Never
> use another machine's configuration: it can move the wrong way, too fast,
> or past the end of an axis. None is included here, only the simulation.

Open **Settings › Setup** and run the [setup wizard](user/machine-setup.md):

- **You have a working LinuxCNC configuration** (from StepConf, PnCConf or
  by hand): choose **Open a configuration**. Keep a copy of it.
- **You have EtherCAT drives**: the wizard can read the bus and write a
  configuration. First install the EtherCAT master and `linuxcnc-ethercat`
  ([LinuxCNC's EtherCAT forum](https://forum.linuxcnc.org/ethercat)).
  Configurations it writes have not been proven on many machines: treat
  the result as a draft.
- **Parallel port or Mesa**: make the configuration with LinuxCNC's own
  StepConf or PnCConf, then open it.

Before the first move:

1. Press the E-stop and check that it cuts the power to the drives **with
   the controller closed**.
2. Take the tool out and keep one hand on the E-stop.
3. Jog each axis slowly. Check its direction, and measure that 10 mm on
   the screen is 10 mm on the machine.
4. Press each limit and home switch by hand, and check that the controller
   sees it, before you home.

## Update

Close the controller and copy its folder first: it holds your settings and
your tool table.

```bash
cp -a ~/linuxcnc/configs/lyemna-controller ~/lyemna-backup-$(date +%Y%m%d)
cd ~/linuxcnc/configs/lyemna-controller
git pull
./install.sh
```

If git says that your changes to files such as `tool.tbl` would be
overwritten, run `git stash`, `git pull`, then `git stash pop`. Without
git, don't unpack a new release over the old folder: rename the old one,
unpack, then copy back your own files.

After an update, try the simulation before the machine.

## Remove

Save what you want to keep from the folder (programs, tool table,
settings). Then delete `~/linuxcnc/configs/lyemna-controller` and
`~/.local/share/applications/lyemna-controller-sim.desktop`. The settings
and logs are in `~/.config/Lyemna` and `~/.local/state/lyemna`.

## When something goes wrong

| What you see | What to do |
|---|---|
| `LinuxCNC is not installed` | Do step 1 |
| `Unable to locate package python3-pyside6…` | This isn't Debian 13, or `sudo apt update` failed |
| `No module named PySide6…` or `vtk` | Run `./install.sh` again and read its last lines |
| The 3D view is empty or black | Update the system. Then try `LYEMNA_VTK_NATIVE=1 linuxcnc lyemna_sim.ini` |
| LinuxCNC closes at once | Start it from a terminal and read the message; see [Troubleshooting](user/troubleshooting.md) |

Still stuck? [Open an issue](https://github.com/lyemna/lyemna-controller/issues)
with the log from **Settings › Logs**. Questions about LinuxCNC itself are
best asked on [its forum](https://forum.linuxcnc.org/).
