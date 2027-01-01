# Stack light and STOP / RESET / RUN buttons on the ESP32

An industrial red / yellow / green tower that shows the machine's state
from across the shop, with three physical buttons that do what the
screen's **E-stop**, **Reset** and **Run** buttons do. It uses the HAL
section's logic nodes and the ESP32 test board.

The lights follow LinuxCNC itself, not the buttons. Pressing the
screen's buttons, the pendant's or the board's lights them the same way.

| Light | Means |
|---|---|
| red, on | E-stop active |
| red, blinking | an error in the log: look at the screen (it stops at the next Reset or run) |
| yellow, on | machine on and ready, no program running |
| yellow, blinking | E-stop released but the machine is off: press **RESET** |
| green, on | program running |
| green, blinking | program paused: press **RUN** to resume |

| Button | Does |
|---|---|
| **STOP** (red) | E-stop, as the screen's E-stop button |
| **RESET** (yellow) | releases the E-stop, then turns the machine on (one press, as the screen's Reset) |
| **RUN** (green) | runs the loaded program; resumes it when paused |

> **Not a safety device.** STOP is a *software* E-stop (halui), like the
> screen's and the pendant's. The ESP32 is not realtime, and a cut cable
> reads as "not pressed". The machine's real E-stop stays hard-wired,
> and RUN must only be pressed with the work area clear.

## Files

| File | What |
|---|---|
| `esp32_stack_light.hal` | the HAL file |
| `graph.svg` | the file as nodes and wires (made from the file) |
| `wiring.svg` | the wiring: A with three LEDs, B with a real 24 V tower |

## Wiring

![Wiring](wiring.svg)

**Buttons:** momentary, normally open, each between its pin and GND, no
resistor (the ESP32 pulls the pin up inside).

| Board pin | HAL signal | Wire |
|---|---|---|
| GPIO 9 | `esp1-in-03` | **STOP** button → GND |
| GPIO 10 | `esp1-in-04` | **RESET** button → GND |
| GPIO 11 | `esp1-in-05` | **RUN** button → GND |

**A. Lights as three LEDs** (from an Arduino starter kit, everything at 3.3 V):

| Board pin | HAL signal | Wire |
|---|---|---|
| GPIO 17 | `esp1-out-03` | 220 Ω → red LED long leg; short leg → GND |
| GPIO 18 | `esp1-out-04` | 220 Ω → yellow LED long leg; short leg → GND |
| GPIO 21 | `esp1-out-05` | 220 Ω → green LED long leg; short leg → GND |

**B. A real tower light.** Most towers run on 24 V DC and draw far more
current than an ESP32 pin can give, so a driver sits between them. For
the common kind with a **common +24 V wire (NPN, "sink")**, a
**ULN2803A** does it:

| From | To |
|---|---|
| GPIO 17 / 18 / 21 | ULN2803A IN1 / IN2 / IN3 (pins 1, 2, 3) |
| ULN2803A OUT1 / OUT2 / OUT3 (pins 18, 17, 16) | the tower's red / yellow / green wires |
| the tower's common wire | +24 V |
| ULN2803A COM (pin 10) | +24 V |
| ULN2803A GND (pin 9) | 0 V of the 24 V supply **and** the ESP32's GND |

- Wire colours differ between towers: read the label or datasheet. A
  buzzer wire can take an output of its own (`esp1-out-06`).
- A tower with a **common 0 V (PNP, "source")** needs a relay module or a
  high-side driver instead of the ULN2803A.
- Never let 24 V reach an ESP32 pin. The ESP32's GND and the supply's 0 V
  must be joined, or the ULN2803A has no reference.
- Industrial buttons with their own 24 V lamps: wire only their contacts
  to the board (pin and GND), never their lamps.

## Load it

It needs `esp32_io.hal` (the board's signals) and `pendant.hal`
(halui's state and commands) loaded first. Both are already in
`lyemna_sim.ini`. Remove the `#` in front of this line under `[HAL]`:

```
POSTGUI_HALFILE = examples/hal/esp32_stack_light/esp32_stack_light.hal
```

It uses other pins than the push button example, so both can be loaded
and wired at the same time.

## Try it

1. Start the controller (`python3 main.py`). The E-stop is on: **red**.
2. Press **RESET**: the E-stop releases and the machine turns on:
   **yellow**. With the screen's E-stop released but the machine off,
   yellow **blinks**.
3. Home, load a program and press **RUN**: **green**. Pause on the
   screen: green **blinks**. Press **RUN** again: it resumes.
4. Press **STOP**: red. Cause an error (for example RUN with no program
   loaded): red **blinks** until the next Reset or run.

In the HAL section: **Open HAL file…** › `esp32_stack_light.hal`, then
**Live values** on, and watch the wires as the machine changes state.

## How it works

![HAL graph](graph.svg)

**State in:** halui gives `estop.is-activated`, `machine.is-on`,
`program.is-running` and `program.is-paused`. `pendant.hal` already nets
them to `pendant-estop`, `pendant-on`, `pendant-running` and
`pendant-paused`, and the file joins those signals. The error comes
from the controller's own pin `lyemna-ui.error`. It turns on with an
error or operator error from LinuxCNC, and off when the machine is
turned on or a program or MDI starts.

**Lights** (`sl-blink` is a 1 Hz clock):

- red = E-stop OR (error AND blink)
- yellow = (on AND NOT (running OR paused)) OR (NOT (E-stop OR on) AND blink)
- green = (running AND NOT paused) OR (paused AND blink)

Both "running" and "paused" are checked, so the colours stay apart
whether or not LinuxCNC counts a paused program as running. Each final
OR (`sl-red`, `sl-yellow`, `sl-green`) writes the board's output signal.

**Buttons out:** `pendant.hal` already drives `halui.estop.activate`,
`estop.reset`, `machine.on`, `program.run` and `program.resume`, and a
pin has only one writer. So the file takes each of those pins off its
pendant signal (`unlinkp`) and puts an OR in front (`sl-cmd-*`): the
pendant on one input, the board's button on the other. Both keep
working.

- RESET sends `estop.reset` at once, and `machine.on` once the E-stop is
  released while the button is still held (`sl-reset-on`), because
  halui won't turn on a machine in E-stop.
- RUN sends `program.run` when nothing runs (`sl-run-press`) and
  `program.resume` when paused (`sl-resume-press`). It does nothing
  while a program runs.
- halui acts on the rising edge, so a held button acts once.

Components are loaded with `names=` (`sl-…`), so they never clash with
another file's `and2.0`.

**Checked** in `halrun` with stand-in halui, pendant and lyemna-ui
components: every light state, the three blinks, each button's command,
and the pendant's commands through the OR gates.
