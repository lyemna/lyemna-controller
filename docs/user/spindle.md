# Spindle

The **Spindle** panel is at the bottom of the screen, next to **Feed / Speed** and **Main**.

![The bottom panel: Spindle, Feed / Speed and Main](images/bottom-panel.png)

## Buttons and boxes

- **REV / STOP / FWD** turn the spindle backwards, stop it, or turn it
  forwards.
- **Set RPM** (right box): the speed FWD and REV use. Tap it and type a
  new speed. If the spindle is turning, the new speed applies at once.
- **Actual RPM** (left box): how fast the spindle turns now.
- **S** (in the Feed / Speed panel): the spindle speed the machine is using, with
  the speed override (%) beside it.

## While a program runs

- **S** changes when the program reaches a new speed (an `S` word), not
  before.
- The **Set RPM** box follows the program's speed while the spindle
  turns, so STOP then FWD restarts at the program's speed. It doesn't
  change while you are typing in it.
- **Actual RPM**: on a machine with a speed sensor, the measured speed. On
  a machine without one, the speed sent to the spindle drive, with the
  override applied. It shows 0 when the spindle is off.
