# Push button and LED on the ESP32

Press the button once and the LED lights. Press again and it goes off.
It is the first HAL node graph with real parts: one `toggle` between
the board's input and output.

> Test tool: nothing here touches the machine.

## Files

| File | What |
|---|---|
| `esp32_push_button.hal` | the HAL file |
| `graph.svg` | the file as nodes and wires (made from the file) |
| `wiring.svg` | the breadboard wiring |

## Wiring

![Wiring](wiring.svg)

| Board pin | HAL signal | Wire |
|---|---|---|
| GPIO 7 | `esp1-in-01` | push button → GND, no resistor (the ESP32 has one inside) |
| GPIO 15 | `esp1-out-01` | 220 Ω (or 330 Ω) → LED long leg; LED short leg → GND |

Parts from an Arduino starter kit: a breadboard, a push button (4 legs),
an LED, a 220 Ω resistor (red-red-brown) or 330 Ω (orange-orange-brown),
and jumper wires. **Everything is 3.3 V:** never use the kit's 5 V pin or
its 9 V battery.

On the breadboard: put the button across the middle gap, and wire
**diagonally opposite** legs (they are always on the two sides of the
switch).

## Load it

After `esp32_io.hal`, under `[HAL]` in `lyemna_sim.ini`:

```
POSTGUI_HALFILE = examples/hal/esp32_push_button/esp32_push_button.hal
```

## Try it

1. Without LinuxCNC: `python3 esp32_io.py --port /dev/ttyACM0 --monitor`,
   then press the button. The second digit after `in` turns from `.` to
   `1`. Stop it with Ctrl+C: only one program can use the port.
2. Start the controller. Each press turns the LED on or off.
3. HAL section › **Open HAL file…** › this file, then **Live values** on.

## How it works

![HAL graph](graph.svg)

`esp32_io.hal` gives every board pin its own signal. This file **joins**
two of them (`net esp1-in-01 esp-toggle.in`,
`net esp1-out-01 esp-toggle.out`) instead of netting the board's pins
again, which HAL refuses (a pin is on one signal only). The toggle is
loaded as `names=esp-toggle`, so it never clashes with another file's
`toggle.0`.
