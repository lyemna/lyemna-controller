# Toggle demo (Run without LinuxCNC)

A button that switches a lamp (each press flips it), and a lamp that
blinks once a second, to try the HAL section's **▶ Run**.

No wiring: software only. For the same toggle with a real button and
LED, see `../esp32_push_button/`.

## Files

| File | What |
|---|---|
| `toggle_demo.hal` | the HAL file, as the HAL section wrote it |
| `graph.svg` | the file as nodes and wires (made from the file) |

## Try it

1. HAL section › **Open HAL file…** › `toggle_demo.hal`.
2. Right-click the wire into the `lamp` Output › **Monitor value**. Do
   the same on the `blink` wire.
3. Tap **▶ Run**. `blink` turns on and off every second. Tap `button` ›
   **Press**: `lamp` turns on, and the next press turns it off.

## How it works

![HAL graph](graph.svg)

`toggle.0` flips `lamp` on each rising edge of `button`. `siggen.0`'s
1 Hz clock goes into `toggle.1`, so `blink` changes once a second.
