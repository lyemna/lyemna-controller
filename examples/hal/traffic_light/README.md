# Traffic light (timer)

A three-colour traffic light with a timer, all in software: red 0–4 s,
green 4–8 s, then yellow blinking 8–10 s, and again. The `tl-stop` Input
node holds it at red.

No wiring: nothing here touches the machine or a board.

## Files

| File | What |
|---|---|
| `traffic_light.hal` | the HAL file |
| `graph.svg` | the file as nodes and wires (made from the file) |

## Try it

- **Without LinuxCNC:** HAL section › **Open HAL file…** ›
  `traffic_light.hal`, then **▶ Run**. Set `tl-stop` to 1 to hold red.
- **On the running sim:** `halcmd -f examples/hal/traffic_light/traffic_light.hal`,
  then **Live values** on. Not for the machine's ini.

## How it works

![HAL graph](graph.svg)

- `siggen.0`'s sawtooth is the timer: 0 to 10 s, once every 10 s
  (frequency 0.1, amplitude 5, offset 5).
- Three window comparators turn the time into the lights: `wcomp.0` red
  (−1…4), `wcomp.1` green (4…8), `wcomp.2` yellow (8…11).
- `siggen.1`'s 1 Hz clock, turned round by `not.0`, blinks the yellow
  through `and2.0`.
- `tl-stop` holds the timer at its start (`siggen.0.reset`).

Change the timing with the `setp` lines.

**On real LEDs:** wire three LEDs as in `../esp32_stack_light/` (GPIO 17,
18, 21), load the file after `esp32_io.hal`, and give the three results
the board's signal names: `net esp1-out-03 wcomp.0.out` (red),
`net esp1-out-05 wcomp.1.out` (green), `net esp1-out-04 and2.0.out`
(yellow). Don't load it together with the stack light example then,
because both would write the same outputs.
