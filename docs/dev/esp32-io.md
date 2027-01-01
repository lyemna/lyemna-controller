# ESP32 test I/O (branch `feature/esp32-io`)

An ESP32-S3 (YD-ESP32-S3, DevKitC-1 layout, N16R8) as HAL inputs and
outputs over USB, to try HAL files and the HAL section without the
machine's EtherCAT terminals. A test tool: not realtime (5-20 ms), not
a safety device. User manual: `docs/user/esp32-io.md`.

## Files

| File | Role |
|---|---|
| `firmware/esp32_io/` | PlatformIO project (Arduino, `espressif32@6.9.0` pinned). `src/pins.h`: the pin map; `src/main.cpp`: debounce, touch, ADC, protocol, watchdog |
| `cnc_ui/esp32_io_protocol.py` | The line protocol, no Qt and no `hal`: parse / check, the O line, names and ports, `pin_names`, `loadusr_pins` / `loadusr_name` |
| `esp32_io.py` | The userspace HAL component (`loadusr -Wn esp1 python3 esp32_io.py --name esp1 --port ...`), and `--monitor` without HAL |
| `esp32_io.hal` | One board and its **standard signals**, one per pin (`esp1-in-NN`, `esp1-touch-N`, `esp1-adc-N`, `esp1-boot`, `esp1-connected`; `esp1-out-NN` and `esp1-led-*` with `sets 0`, so they are Input nodes to switch live). Other files join these signals (`net esp1-out-03 x.out`) instead of netting the pins again, which HAL refuses. No demo wiring any more (it held in-00 / out-00 and the RGB LED). In `lyemna_sim.ini` since 2026-12-05 |
| `examples/hal/esp32_push_button/esp32_push_button.hal` | `net esp1-in-01 esp-toggle.in`, `net esp1-out-01 esp-toggle.out` (joins the standard signals; the toggle becomes esp1-out-01's writer, so the graph draws it as a plain signal, not an Input node); loaded after `esp32_io.hal` in the sim (its line commented out by default). Named toggle so it never clashes with another file's `toggle.0`. Checked in halrun with the board (esp1.connected TRUE, nets as wired). Run can't set `esp1.in-01` (a driver's output): test it live |
| `examples/hal/esp32_stack_light/esp32_stack_light.hal` | Stack light + STOP / RESET / RUN buttons. Joins `pendant-estop` / `-on` / `-running` / `-paused` (pendant.hal's halui signals) and `lyemna-ui.error`, writes `esp1-out-03/04/05` (GPIO 17/18/21) through `sl-red / yellow / green` or2. Buttons `esp1-in-03/04/05` (GPIO 9/10/11): pendant.hal already writes halui's estop.activate / estop.reset / machine.on / program.run / program.resume, so the file `unlinkp`s each and puts an or2 (`sl-cmd-*`) in front, pendant on in0, button on in1. RESET: estop.reset at once, machine.on = button AND NOT estop (halui refuses on in E-stop). RUN: run when NOT (running OR paused), resume when paused. Checked in halrun with stub halui / pendant / lyemna-ui components (lights, blinks, every command, the pendant through the ORs) |
| `cnc_ui/hal_catalog.py`, `hal_graph.py` | The pins' types and directions, the "ESP32 test I/O" family, the loadusr line's pins in `graph.declared`, `pin_module` for a complete file |
| `tests/test_esp32_io.py` | Protocol, component logic (no serial, no hal), pins.h, HAL section |

## Protocol (version 1)

ASCII lines of at most 96 characters (`esp32_io_protocol.py` has the
details). Board → PC: `H esp32_io 1 <in> <out> <adc> <touch>` at start
and after `?`; `S <in hex> <touch hex> <boot> <adc...>` on a debounced
change (5 ms) and every 50 ms. PC → board: `O <out hex> <rgb>` on a
change and every 100 ms; `?`.

Why a line protocol over the native USB CDC, as the pendant: no driver,
readable with any serial monitor, and one parser that tests can cover.
The S line carries the whole state (no deltas), so a lost line is
mended by the next one.

## Decisions

- **Counts on the command line, checked against the H line.** HAL pins
  must exist before `ready()`, and `loadusr -W` must not wait for a
  board that isn't plugged in, so the component makes its pins from its
  arguments (defaults = `pins.h`), starts at once, and only uses a
  board whose H line matches (else it logs the difference).
- **Fail safe both ways.** Without a valid, fresh S line (0.5 s) every
  input pin is 0, `in-NN-not` too (unknown is not "open"), and
  `connected` is 0. The firmware turns every output off when no O line
  came for 500 ms; the component turns them off when it exits.
- **Everything read is checked.** A line with a bit above the board's
  pins, an ADC above 4095, the wrong number of values, non-ASCII or too
  long is refused whole and counted in `errors`; the firmware likewise
  ignores any O line that doesn't parse or holds a bit above its
  outputs. Names (`esp\d{1,2}`) and ports (ttyACM / ttyUSB / by-id /
  COM) are checked, so a HAL file can't point it at another device.
- **Names esp1, esp2...** so the catalog's patterns know the pins (and
  their directions) before LinuxCNC runs, as for the EtherCAT terminals.
- **Pins left out** (`pins.h` lists why): strapping 0/3/45/46, USB 19/20,
  octal PSRAM 35-37, UART0 43/44, RGB LED 48. ADCs on ADC1 (1-10), so
  Wi-Fi never blocks them; touch on 12/13 (S3 touch pins are 1-14; a
  touch raises `touchRead`, a third above the start value counts).
- **pyserial** is already used by `pendant.py`; no new dependency.

## Checked on the Pi (2026-12-05)

A YD-ESP32-S3 came with a TinyUSB colour demo on the native port
(`303a:4001`): esptool's reset can't reach the chip through it, and
BOOT + RST is fiddly, so the first upload went through the **COM** port
(CH343, `1a86:55d3`), where esptool resets by itself (`pio run -t upload
--upload-port /dev/serial/by-id/usb-1a86_...`). Our firmware
(`ARDUINO_USB_MODE=1`) then runs on the native port as the chip's USB
Serial/JTAG, `303a:1001`, by-id
`usb-Espressif_USB_JTAG_serial_debug_unit_<MAC>-if00` (a stable name per
board), so later uploads work there too. `esp32_io.py --monitor` showed
the S lines with `errors 0`; the free ADC pins float at 0.1-0.15. The
monitor needs `python3 -u` when piped (else nothing shows before it is
stopped). Still to check: buttons, touch threshold, outputs, the RGB
LED's solder bridge, and the component under LinuxCNC.

## Possible next steps

- The 4×4 keypad (8 pins) as 16 `key-N` pins.
- PWM outputs (an LED's brightness, a buzzer's tone) as float pins.
- An MCP23017 for 16 more inputs or outputs per board.
