# HAL examples

One folder per example. Each has its `.hal` file, a `README.md` (what
it does, how to load and try it), a `graph.svg` (the file as nodes and
wires) and, when it uses real parts, a `wiring.svg`.

| Example | What | Parts |
|---|---|---|
| [esp32_stack_light](esp32_stack_light/) | red / yellow / green tower showing the machine's state; STOP / RESET / RUN buttons | ESP32, 3 LEDs or a 24 V tower + ULN2803A, 3 buttons |
| [esp32_push_button](esp32_push_button/) | a button toggles an LED | ESP32, button, LED |
| [traffic_light](traffic_light/) | timer-driven traffic light, yellow blinking | none |
| [toggle_demo](toggle_demo/) | toggle and 1 Hz blink, to try ▶ Run | none |
| [live_demo](live_demo/) | moving values for Live values and Monitors | none |
| [result_demo](result_demo/) | an Output's value worked out from the file | none |
| [level_check](level_check/) | window comparator; the container example | none |
| [play_button](play_button/) | an Input node presses Play (`halui.program.run`) | none |
| [work_lamp](work_lamp/) | EtherCAT button toggles a 24 V lamp (complete file) | EL1008, EL2008, button, lamp |
| [estop_chain](estop_chain/) | the E-stop chain into `iocontrol` (complete file) | EL1008, NC contacts |

The ESP32 examples need `esp32_io.hal` loaded first (it is in
`lyemna_sim.ini`), and the board flashed and plugged in
(`docs/user/esp32-io.md`). They use different pins, so the stack light
and the push button can stay wired and loaded together:

| Example | Board pins |
|---|---|
| esp32_push_button | GPIO 7 (in-01), GPIO 15 (out-01) |
| esp32_stack_light | GPIO 9 / 10 / 11 (in-03 / 04 / 05), GPIO 17 / 18 / 21 (out-03 / 04 / 05) |
| "Try it: both ways" (docs/user/esp32-io.md) | GPIO 8 (in-02), GPIO 16 (out-02) |

## Diagrams

`graph.svg` and `wiring.svg` are made by

```
python3 tools/make_hal_example_diagrams.py [name ...]
```

The graph is read from the `.hal` file with the HAL section's own parser
and laid out with its Arrange by flow, so rerun the tool after changing
a file. The wiring comes from the tool's `WIRING` table: change it
there. `tests/test_hal_examples.py` fails when a `graph.svg` is out of
date.

## A new example

1. Make a folder `examples/hal/<name>/` with `<name>.hal`, named as the
   folder.
2. Join the board's signals (`net esp1-out-03 my-comp.out`), never its
   pins, and load components with `names=` (`loadrt and2
   names=my-and`) so they never clash with another file.
3. Add a `WIRING` entry if it uses real parts, run the tool, and write a
   `README.md` like the others. Add a line to the tables above.
