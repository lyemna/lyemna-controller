# E-Stop and Reset

The **E-Stop** and **Reset** buttons are in the Main panel at the bottom of
the screen.

![The bottom panel, with E-Stop and Reset in the Main panel](images/bottom-panel.png)

## Stopping the machine

Press **E-Stop** on the screen, on the pendant, or the red mushroom button on
the machine. All three do the same thing:

- every motor loses power at once;
- the spindle and the coolant stop;
- the Z brake closes, so the head can't drop;
- the program stops.

The screen E-Stop button turns grey while the machine is stopped.

The machine also stops by itself if the connection to the drives and I/O
modules is lost (a cable unplugged, a module without power).

On the **XHC WHB04B-6** wireless handwheel (plugin), the red **RESET** key
is its E-Stop. It works even while a program runs. Release the stop on the
screen: the handwheel can't.

The on-screen and pendant E-Stops are a convenience. Always keep the red
mushroom button on the machine within reach: it is the real safety stop.

## Starting again

1. Fix whatever made you stop.
2. If you pressed the mushroom button, turn it to release it.
3. Press **E-Stop** on the screen to release the stop. It turns red again,
   ready to use.
4. Press **Reset** to power the motors.
5. Home the machine when the screen asks for it: on the Machine page, the
   **Home** button blinks orange while an axis isn't homed. Tap it.
   The Home buttons turn green while their axes home, and the blinking
   stops once all axes are homed.

**Reset** stays grey while the machine is stopped: release the E-Stop first.

When the controller starts, the machine is stopped. Do steps 3 and 4 to
start working.
