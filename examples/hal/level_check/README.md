# Level check (window comparator)

Checks that a level is inside a window: `in-range` is on while `level`
is between 10 and 20 and `enable` is on, and `too-high` is on above 20.
It is also the example container: load it as one card with input and
output ports (**Load HAL file as container**).

No wiring: software only. `level` and `enable` are Input nodes you set
by hand.

## Files

| File | What |
|---|---|
| `level_check.hal` | the HAL file, as the HAL section wrote it |
| `graph.svg` | the file as nodes and wires (made from the file) |

## Try it

HAL section › **Open HAL file…** › `level_check.hal`, then **▶ Run**.
Set `level` to 15 (`in-range` on), to 25 (`too-high` on), and `enable`
to 0.

To use it on a machine, name it in the ini's `[HAL]` after the
machine's HAL file (`HALFILE = level_check.hal`) and wire `level` to a
real float, for example an analog input.

## How it works

![HAL graph](graph.svg)

`wcomp.0` (min 10, max 20) gives `out` inside the window and `over`
above it. `and2.0` lets `in-window` through only while `enable` is on.
