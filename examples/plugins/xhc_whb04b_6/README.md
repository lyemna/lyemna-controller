# XHC WHB04B-6 pendant plugin

Runs an XHC WHB04B-6 wireless MPG pendant on the Lyemna controller through
LinuxCNC's own `xhc-whb04b-6` driver, as a plugin: the controller's code and
HAL files are not changed.

## What it does while enabled

- Starts `xhc-whb04b-6 -HsfB` with `halcmd loadusr` (unless a HAL file
  already did).
- Wires it like LinuxCNC's `xhc_whb04b_6.hal` example (`hal_link.py`):
  - the pendant's display follows the machine (positions, machine on,
    homed, modes, overrides, coolant);
  - its wheel and knobs jog X, Y and Z (`axis.*.jog-*`), its buttons drive
    halui (run/pause/stop, home all, modes, coolant,
    feed and spindle overrides).
- **Takes over** the inputs other HAL files already drive - on this machine
  the ESP32 pendant (`pendant.hal`) jog pins and halui commands - and
  **gives them back** exactly (signal or set value) when disabled. With
  `"take_over": false` those are skipped and listed on its page instead.
- Makes the red **RESET** key the **E-stop**: one press trips it, like the
  on-screen E-Stop, even while a program runs. The pendant never releases
  it: do that on the screen (E-Stop, then Reset). The driver only offers
  machine on/off on this key, and machine off is not a latched stop, so
  the plugin calls the controller's E-stop instead (`estop` permission).
  It goes through the plugin's 50 ms button poll: like every pendant and
  screen stop, it is not a safety device; the machine's hard-wired E-stop
  is.
- Runs the **Safe Z, W-Home, Probe Z** and **Macro** buttons as MDI commands
  from its settings, only while no program runs. They go through the
  controller's MDI, so its zone check applies. Macro 3, 4, 8, 10, 15 and 16
  are handled inside the driver (spindle +/-, spindle direction, abs/rel,
  flood, mist); M-Home homes all axes.
- Waits `start_delay_s` seconds, then until the HAL stops changing, before
  wiring: the controller connects its POSTGUI HAL files after the UI
  starts, and taking their pins first would make them fail.

The "homed" signals follow the ini's kinematics (`INI_FILE_NAME`): on the
XYYZ gantry, Z is joint 3.

## Install

1. Edit the button commands in `plugin.json` (`settings`) if needed.
2. Zip the folder (without `__pycache__`):
   `cd examples/plugins && zip -r ../../plugins/xhc_whb04b_6.zip xhc_whb04b_6 -x '*__pycache__*'`
3. Settings > Plugins > Install from .zip…, pick `xhc_whb04b_6.zip`,
   Install, then Enable (permissions asked: MDI, E-stop).
4. The **Plugins** page gets an "XHC WHB04B-6 Pendant" tab: pendant
   connected or not, what is wired, what was skipped, the button commands,
   and Reconnect.

The USB dongle must be readable by the `cnc` user (the udev rule from the
other machine). Disable the plugin to give jogging back to the ESP32
pendant.

## Limits

- The pendant's jogs go straight to LinuxCNC through HAL, like any MPG:
  the controller's zones don't stop them. The UI is not a safety device.
- Jogging needs the machine homed (teleop), as in the LinuxCNC example:
  only the axis jog pins are wired, not the joint ones.
- If the app stops without disabling the plugin (a crash), the pins stay
  wired until LinuxCNC restarts.
