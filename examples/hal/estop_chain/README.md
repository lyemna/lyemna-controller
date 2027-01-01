# E-stop chain (complete file)

The smallest complete file LinuxCNC can run with the E-stop logic: the
hard-wired E-stop chain (an EtherCAT input), the EtherCAT link state and
the user's E-stop reset together give `iocontrol.0.emc-enable-in`.

> **The E-stop itself is hardware.** This input only tells LinuxCNC. The
> E-stop chain must cut the drives' power or STO in hardware, whatever
> the software does.

## Files

| File | What |
|---|---|
| `estop_chain.hal` | the HAL file, as the HAL section wrote it (checked byte for byte by the tests) |
| `graph.svg` | the file as nodes and wires (made from the file) |
| `wiring.svg` | the 24 V field wiring |

## Wiring

![Wiring](wiring.svg)

| From | To |
|---|---|
| +24 V → every E-stop button and safety contact, **normally closed, in series** | EL1008, slave 5, **input 7** (`lcec.0.5.din-6`) |

Normally closed in series: any button pressed, any contact open or any
cut wire reads as E-stop (fail safe). lcec counts from 0: `din-6` is the
terminal's input 7.

## Load it

A complete file replaces the machine's main HAL file
(`HALFILE = estop_chain.hal` in place of `EL7_machine.hal`). As it is,
it only shows the E-stop part: the machine would have no drives, homing
or I/O. On this machine `EL7_machine.hal` already has the same chain
(`estop-chain-ok` … `estop-enable`).

## How it works

![HAL graph](graph.svg)

- `and2.0`: the chain is closed (`estop-chain-ok`) AND every EtherCAT
  slave is in OP (`ethercat-all-op`) → `estop-hw-ok`.
- `and2.1`: hardware OK AND the user reset the E-stop
  (`iocontrol.0.user-enable-out`) → `estop-enable` →
  `iocontrol.0.emc-enable-in`.
