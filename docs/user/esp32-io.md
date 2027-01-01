# ESP32 test inputs and outputs

An ESP32-S3 board plugged into the controller's USB port can act as a
small box of inputs and outputs: buttons, switches, LEDs, knobs and
touch pads. Use it to try the HAL section's nodes and your own HAL files
with real buttons and lights, without the machine's EtherCAT modules.

> **This is a test tool, not part of the machine.** It is slower than
> the machine's own inputs and outputs (a few hundredths of a second) and
> it is **not a safety device**: never use it for the E-stop, the drives
> or anything that moves the machine. The E-stop stays hard-wired.

## What you need

- An ESP32-S3 board of the "YD-ESP32-S3" kind (ESP32-S3-DevKitC-1
  layout, N16R8), ideally with its screw-terminal board.
- A USB-C cable.
- To test: push buttons, LEDs with a 220-330 Ω resistor each, 10 kΩ
  potentiometers, a joystick module.

**All the board's pins work at 3.3 V.** Never connect 5 V, 9 V or 24 V
to a pin. Power potentiometers and joysticks from the board's **3V3**
pin, not 5V.

## Wiring

| Terminal (GPIO) | Becomes in HAL | Wire |
|---|---|---|
| 6, 7, 8, 9, 10, 11, 40, 41, 42, 47 | `esp1.in-00` … `esp1.in-09` | a button or switch between the pin and GND (no resistor) |
| 14, 15, 16, 17, 18, 21, 38, 39 | `esp1.out-00` … `esp1.out-07` | pin → 220-330 Ω resistor → LED (long leg) → LED (short leg) → GND |
| 1, 2, 4, 5 | `esp1.adc-0` … `esp1.adc-3` (0 to 1) | the middle leg of a potentiometer, its ends on 3V3 and GND; or a joystick's X and Y |
| 12, 13 | `esp1.touch-0`, `esp1.touch-1` | nothing, or a bare wire: touch the screw with a finger |
| BOOT button | `esp1.boot` | (on the board) |
| RGB LED | `esp1.led-red`, `-green`, `-blue` | (on the board) |

An input is **on** while its button is pressed (the pin closed to GND).
`in-00-not` is the opposite. `esp1.connected` is on while the controller
talks to the board.

**Don't touch the pads while the board starts:** it measures them
untouched during its first third of a second.

## First start

1. **Flash the board once** (on a PC with PlatformIO): plug the board's
   **USB** port, then in `firmware/esp32_io` run `pio run -t upload`.
   A new board often comes with a colour demo on its LED, and then the
   upload stops with "Failed to connect ... No serial data received":
   plug the cable into the **COM** port instead and run the upload
   again (on that port the board is put into upload mode by itself),
   then move the cable back to the **USB** port. After this first
   time, uploads work on the **USB** port.
2. **Check it** without LinuxCNC: `python3 esp32_io.py --port /dev/ttyACM0
   --monitor` (on Windows: `--port COM3`, the port from the Device
   Manager). Press a button: its digit turns from `.` to `1`.
3. **Add it to the simulator:** in `lyemna_sim.ini`, under `[HAL]`, add
   `POSTGUI_HALFILE = esp32_io.hal`, then start the controller.

## The board's signals

`esp32_io.hal` gives every pin of the board its own **signal**, always
there while LinuxCNC runs. Use these names everywhere: in the HAL
section and in your own HAL files.

| Signal | Pin on the board | Direction |
|---|---|---|
| `esp1-in-00` … `esp1-in-09` | GPIO 6, 7, 8, 9, 10, 11, 40, 41, 42, 47 | board → HAL (on while the button is pressed) |
| `esp1-touch-0`, `esp1-touch-1` | GPIO 12, 13 | board → HAL (on while touched) |
| `esp1-adc-0` … `esp1-adc-3` | GPIO 1, 2, 4, 5 | board → HAL (0 to 1) |
| `esp1-boot` | BOOT button | board → HAL |
| `esp1-connected` | (the USB link) | board → HAL |
| `esp1-out-00` … `esp1-out-07` | GPIO 14, 15, 16, 17, 18, 21, 38, 39 | HAL → board (off at start) |
| `esp1-led-red`, `-green`, `-blue` | the board's RGB LED | HAL → board (off at start) |

- **See an input:** in the HAL section, drag from the input's pin to
  empty graph › **Lamp** (or **Monitor**): it shows that signal at
  once, with **Live values** on.
- **Switch an output by hand:** each output signal is an **Input** node
  (`esp1-out-02`…): tap it, then **Set 1** / **Set 0** / **Press**
  (with Live values on; the first time, **Allow** changes to the
  running HAL).
- **Drive an output from logic, in your own file:** make a new HAL file
  (an add-on) in the HAL section, add your parts and the **esp1** node,
  and drag wires to the board's pins: each connection takes the pin's
  signal name by itself (`net esp1-out-03 my-and.out`,
  `net esp1-in-04 my-and.in0`), and an Input node wired to an output
  becomes that output's signal. By hand, write the same: never `net`
  the board's pin itself again (a pin can be on one signal only, so a
  second `net esp1.out-03 ...` stops the file from loading).
- Your own file needs no `loadusr` line for the board (`esp32_io.hal`
  starts it), and goes after `esp32_io.hal` in the ini.

## Try it: a push button and an LED

`examples/hal/esp32_push_button/` (the HAL file, a README and the
wiring drawing `wiring.svg`): press the button once, the LED lights;
press again, it goes off. To load it at start, remove the `#` in front
of its line in `lyemna_sim.ini` (after `esp32_io.hal`).

**From an Arduino starter kit:**

- a breadboard
- 1 push button (the small 4-leg kind)
- 1 LED (any colour)
- 1 resistor of 220 Ω (red-red-brown) or 330 Ω (orange-orange-brown)
- 3 jumper wires from the board to the breadboard (female-to-male if the
  ESP32 has header pins, plain wire if it has screw terminals), and 2
  short ones on the breadboard

The button needs no resistor (the ESP32 has one inside). Don't use the
kit's 5V pin or its 9 V battery: everything here is 3.3 V.

**Wiring:**

1. ESP32 **GND** → the breadboard's **−** (blue) rail.
2. Button across the breadboard's middle gap. **GPIO 7** → one leg; the
   leg diagonally opposite → the **−** rail. (Diagonal legs are always
   on the two sides of the switch.)
3. LED: its **short leg** (flat side of the rim) → the **−** rail, its
   **long leg** in a row of its own.
4. The resistor from **GPIO 15** to the LED's long leg.

**Test:** first without LinuxCNC: `python3 esp32_io.py --port
/dev/ttyACM0 --monitor`, press the button: the second digit after `in`
turns from `.` to `1`. Stop it (Ctrl+C: only one program can use the
port), then start the controller: each press turns the LED on or off.
In the HAL section, **Open HAL file...** › this file shows the button,
the toggle and the LED as nodes; turn on **Live values** and press.

## Try it: both ways

A button on **GPIO 8** lights a **Lamp** in the HAL section, and the HAL
section lights an LED on **GPIO 16**, with no file of your own: the
board's standard signals do it. Same parts as above (button, LED,
220 Ω resistor), on GPIO 8 and GPIO 16, further along the breadboard
(columns 20-29) so both tests can stay wired.

1. HAL section › **Open machine HAL** (the simulator's, with the
   board's file in it), then **Live values** on.
2. On the **esp1** node, drag from **in-02** to empty graph ›
   **Lamp**. Hold the button: the Lamp lights.
3. Tap the **esp1-out-02** Input node, then **Set 1** (the first time,
   **Allow** changes to the running HAL): the LED lights. **Set 0**
   turns it off; **Press** lights it for a moment.

## Try it: a stack light with STOP / RESET / RUN buttons

The red / yellow / green tower of an industrial machine, and three
buttons that do what the screen's **E-stop**, **Reset** and **Run** do.
The lights follow the machine itself, so the screen's buttons, the
pendant's and the board's all light them the same way.

| Light | Means |
|---|---|
| red | E-stop active |
| red, blinking | an error in the log: look at the screen |
| yellow | machine on and ready |
| yellow, blinking | E-stop released, machine off: press RESET |
| green | program running |
| green, blinking | program paused: RUN resumes it |

`examples/hal/esp32_stack_light/` has the HAL file, its README and two
drawings: `graph.svg` (the logic as nodes) and `wiring.svg`.

**Wiring** (starter kit, 3.3 V), further along the breadboard than the
tests above, so all can stay wired:

| Pin | Wire |
|---|---|
| GPIO 9 | **STOP** button → GND |
| GPIO 10 | **RESET** button → GND |
| GPIO 11 | **RUN** button → GND |
| GPIO 17 | 220 Ω → **red** LED long leg; short leg → GND |
| GPIO 18 | 220 Ω → **yellow** LED long leg; short leg → GND |
| GPIO 21 | 220 Ω → **green** LED long leg; short leg → GND |

**With a real tower light:** most run on 24 V, so never wire one to the
board directly. A tower with a common +24 V wire goes through a
**ULN2803A** driver chip (the README and `wiring.svg` show each wire);
the 24 V supply's 0 V must be joined to the board's GND.

To load it, remove the `#` in front of its line in `lyemna_sim.ini`,
then start the controller. RESET releases the E-stop and turns the
machine on in one press. RUN starts the loaded program, or resumes it
when paused. The red blinking stops at the next Reset or run.

**STOP is not a safety device.** It is a software E-stop, like the
screen's. The machine's real E-stop stays hard-wired, and RUN must only
be pressed with the work area clear.

## In the HAL section

The board appears as a node **esp1** with all its pins, in the **ESP32
test I/O** group of Arrange in groups. Wire its inputs to logic nodes
and its outputs to the results, and watch the live values while you
press the buttons.

## Two boards

Give each its own line in `esp32_io.hal` (`--name esp1`, `--name esp2`)
and its own port. Ports like `/dev/ttyACM0` can swap at each start: use
the stable names that `ls /dev/serial/by-id/` lists.

## Which port is which

The board has two USB-C sockets side by side, marked **COM** (it goes
through a small extra chip) and **USB** (straight to the ESP32). On the
controller, `lsusb` tells which one the cable is in:

| `lsusb` shows | The cable is in |
|---|---|
| `303a:1001 Espressif USB JTAG/serial debug unit` | **USB**: the right one |
| `1a86:55d3 QinHeng ... USB Single Serial` | **COM**: only for the first upload |
| nothing from Espressif or QinHeng | no socket: check the cable (some only charge) |

## If it doesn't work

- **`connected` stays off:** the cable must be in the board's **USB**
  port (not **COM**), and the port name right. The board needs the
  firmware from this controller's version.
- **The log says "started with ...":** the board's firmware has other
  pins than `esp32_io.hal` says; flash it again or fix the counts.
- **The RGB LED stays dark:** on some boards a small solder bridge
  marked **RGB** must be closed.
- **The outputs all go off:** the board turns them off when it hears
  nothing from the controller for half a second (cable out, controller
  stopped). That is on purpose.
