# Work lamp (EtherCAT input to EtherCAT output)

A push button on an EtherCAT input switches a 24 V work lamp on an
EtherCAT output: each press flips it. This is the **complete file**
example: it loads what its nodes need itself (kinematics, motion,
EtherCAT), as the HAL section writes a complete file.

## Files

| File | What |
|---|---|
| `work_lamp.hal` | the HAL file, as the HAL section wrote it (checked byte for byte by the tests) |
| `graph.svg` | the file as nodes and wires (made from the file) |
| `wiring.svg` | the 24 V field wiring |

## Wiring

![Wiring](wiring.svg)

| From | To |
|---|---|
| +24 V → push button (NO) | EL1008, slave 8, **input 4** (`lcec.0.8.din-3`) |
| EL2008, slave 6, **output 8** (`lcec.0.6.dout-7`) → lamp | 0 V |

lcec counts from 0, Beckhoff from 1: `din-3` is the terminal's input 4
and `dout-7` its output 8. The slave numbers follow `ethercat-conf.xml`.
Check that these channels are free on your machine: on this machine,
`EL7_machine.hal` already uses EL1008 slave 5's inputs.

## Load it

A complete file replaces the machine's main HAL file
(`HALFILE = work_lamp.hal` in place of `EL7_machine.hal`), so as it is
it only shows how a complete file looks. To add the lamp to a working
machine, copy only the part under `# --- added on the HAL node page ---`
into a file loaded after `EL7_machine.hal`, or make an add-on file in
the HAL section. Try it with the machine powered off first.

## How it works

![HAL graph](graph.svg)

`toggle.0` flips its output on each rising edge of the button input,
and its output drives the lamp's output channel.
