# Play button (a node that presses a UI button)

An Input node `start` wired to `halui.program.run`: pressing it in the
graph is the same as pressing the controller's **Play**.

No wiring: software only.

## Files

| File | What |
|---|---|
| `play_button.hal` | the HAL file, as the HAL section wrote it |
| `graph.svg` | the file as nodes and wires (made from the file) |

## Try it

HAL section › **Open HAL file…** › `play_button.hal`, then **▶ Run**
and tap `start` › **Press**. The Library's **UI buttons** group has the
other buttons (Pause, Stop…). Each one's tooltip names its halui pin.

**On this controller `pendant.hal` already drives
`halui.program.run`** (signal `pendant-run`, written by the pendant). A
pin is on one signal and a signal has one writer, so this file loads
only where nothing else drives that pin: open it in the HAL section,
don't add it to `lyemna_sim.ini` as it is.

**A real Play button** (an ESP32 button, an EtherCAT input) next to the
pendant needs an `or2` in front of the pin: in `pendant.hal`, change
`net pendant-run pendant.program-run => halui.program.run` to
`net pendant-run pendant.program-run => play-or.in0`, then
`net esp1-in-04 play-or.in1` and `net play-run play-or.out => halui.program.run`
(with `loadrt or2 names=play-or` and `addf play-or servo-thread`).
Pressing it starts the loaded program: try it on the simulator first,
and on the machine only with the work area clear.

## How it works

![HAL graph](graph.svg)

`newsig start bit` + `sets start 0` make an Input node; `net start
halui.program.run` connects it. halui starts the program on the rising
edge.
