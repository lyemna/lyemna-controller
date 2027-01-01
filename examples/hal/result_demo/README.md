# Result demo (values worked out without LinuxCNC)

Shows how the HAL section works out an Output's value from the file
alone: Input `button` → `not` → `mux2` → `scale` → Output
`output-float`.

No wiring: software only.

## Files

| File | What |
|---|---|
| `result_demo.hal` | the HAL file, as the HAL section wrote it |
| `graph.svg` | the file as nodes and wires (made from the file) |

## Try it

HAL section › **Open HAL file…** › `result_demo.hal`. With `button` at
0, `output-float` shows **10.5**. Set `button` to 1 and it shows
**0.5**.

## How it works

![HAL graph](graph.svg)

`not.0` turns the button round and selects `mux2.0`'s input: `in1 = 1`
while the button is off, `in0 = 0` while it is on. `scale.0` then gives
`value × 10 + 0.5`.
