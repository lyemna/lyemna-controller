# Live values demo

A very small file to see the HAL section's live values: a slow wave and
a clock that move on their own, so the wires, the values beside the pin
names and the Monitor nodes have something to show.

No wiring: software only.

## Files

| File | What |
|---|---|
| `live_demo.hal` | the HAL file |
| `graph.svg` | the file as nodes and wires (made from the file) |

## Try it

1. Start the simulation (`python3 main.py`).
2. In a terminal, add the file to the running HAL:
   `halcmd -f examples/hal/live_demo/live_demo.hal`
3. HAL section › **Open HAL file…** › `live_demo.hal`, then **Live
   values** on.
4. `demo-wave` moves all the time. `demo-blink` turns on and off every
   5 s. Right-click a wire › **Monitor value** to watch it as a line.

To remove it, stop LinuxCNC. Not for the machine's ini.

## How it works

![HAL graph](graph.svg)

`siggen.0` makes a 0.2 Hz sine between −10 and 10 (`demo-wave`) and its
clock. `abs.0` gives the wave's size and sign, and `toggle.0` flips on
each clock edge (`demo-blink`).
