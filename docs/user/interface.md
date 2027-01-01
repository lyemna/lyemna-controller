# Interface

Open **Settings → Interface**. Changes apply when you tap **Save**.

**Reset to Default**, at the bottom of the list of Settings pages on the
left, puts every setting of the page you are on back to its default.
The controller asks first. On most pages the defaults are only filled
in: tap **Save** to keep them, or **Close** to keep your own settings.
On the Sidebar page they apply at once. Pages with nothing to reset
(MPG, Manual, Plugins...) have the button greyed out. On the 3D View
page it resets every tab, the Tools tab too.

Settings opens on the **Interface** page the first time, then on the
page you used last.

When a window opens on top of the screen (Settings, a message, a
question, Load File), the rest of the screen is darkened, so you can
still see it, but only that window can be used until you close it.

After **Save**, a **Saving settings** window ("Please wait") shows until
the settings are saved and applied. A new theme or path colours rebuild
the whole screen, which can take a few seconds; a new screen layout is
arranged in under a second. Taps
made meanwhile are ignored, so nothing is pressed by accident. The
window closes by itself.

![The Settings window](images/settings-dialog.png)

## Screen layout

How the screen is arranged:

- **Landscape** (the default): for a wide screen. The page buttons are a
  column on the left, the 3D view sits next to the pages, and the
  keyboard is under the pages.
- **Portrait (kiosk)**: for a screen turned upright. Everything is stacked
  from top to bottom, each part as wide as the screen:
  1. the top bar;
  2. the 3D view;
  3. Spindle, Feed / Speed and Main;
  4. the page buttons, in one row (Machine, Program, Tools, ...);
  5. the page you picked, for example jogging and the position (on the
     Machine page the position sits to the left of the jog buttons; with
     the on-screen keyboard **Off** there is room, so it sits above them,
     as in landscape);
  6. the keyboard.

  A page taller than its space scrolls.
- **Desktop (mouse)**: for a computer monitor with a mouse and a
  keyboard. It is arranged as **Landscape**, but everything is smaller
  (four fifths of its touch size), so more fits on the screen and a
  monitor only 768 pixels tall shows everything. Small text keeps a size
  you can read. The view buttons of the 3D view (Top, Front, Side,
  Perspective, Orbit, Pan, Zoom) show as icons: point at one
  with the mouse to see its name. The Design section's 3D view does the
  same. Play, Pause and Stop show their name
  beside the icon. The tool rack keeps its full size, to be read from
  across the machine. There is no on-screen keyboard: you type on the
  real one, also in the windows that ask for a value or a name. The **On-screen keyboard** choice can't be changed while
  Desktop is picked; it is kept for when you go back to Landscape or
  Portrait.

  The arrangement changes at **Save**; Desktop's smaller size and its
  icons come the next time the controller starts.

After **Save** the controller rearranges the screen at once, in under a
second, even while a program runs. Your program, the page you were on,
the 3D view and the logs stay as they were.

On a portrait screen narrower than the full top bar (a 1080 px screen
is), **Settings** and **Help** leave the row of page buttons and show as
two small icons at the right of the top bar (a gear and a question mark).
To make room, the top bar drops the version and the machine name, its
items sit closer together, and the unit shows as just **mm** or **inch**.

## Zoom

Makes everything on the screen larger or smaller, in every layout, as in
a web browser:

- **Ctrl +** zooms in, **Ctrl −** zooms out, **Ctrl 0** goes back to
  100 %, from 60 % to 150 % in steps of 10 %.
- Without a keyboard: **Zoom** in Settings › Interface, with its **−**
  and **+** buttons, then **Save**.

The new zoom is saved and applied **the next time the controller
starts**: a note at the top says so. When nothing else depends on the
screen (no LinuxCNC session behind it), the note has a **Restart now**
button. Changing the size while the controller runs made the screen
slow and left old pictures on it, so it is done only at start.

On a computer where the controller's size is set by the system
(`QT_SCALE_FACTOR`), the zoom can't change it: the note says so.

In **Desktop (mouse)** the zoom adds to its smaller size: 100 % is the
Desktop size, 120 % a little larger.

## Portrait: turn the screen

The controller can turn the screen itself when you pick a layout, so you
don't have to go to the computer's display settings:

- **Don't turn** (the default): the controller leaves the screen alone.
  Turn it in the computer's display settings.
- **Turn left** / **Turn right**: in **Portrait (kiosk)** the picture
  turns a quarter to that side; back in **Landscape** or **Desktop** it
  turns back straight. Pick the side the top of your screen is turned to.

After the screen turns, a window asks **Keep this screen orientation?**
Tap **Keep** within 15 seconds. If you don't, or you tap **Turn Back**,
the screen turns back as it was. So if you picked the wrong side, or the
touch panel doesn't line up any more, just wait.

- The window then fills the turned screen.
- The controller turns the screen again each time it starts in portrait.
- If a program is running, the turn waits until it stops.
- A touch screen turns with the picture. On a Raspberry Pi or Linux PC
  this needs the small **xinput** tool; if it is missing, the
  **Problems** tab of the Machine page says so. Ask your installer to add
  it (`sudo apt install xinput`).
- On Windows, turn the screen in Windows' display settings: the
  controller can't turn it there.

## Scrollbar width

How wide every scrollbar in the controller is, from 6 to 40 px. Wider is
easier to drag with a finger. The preview shows the width before you save.

## On-screen keyboard

Choose how the on-screen keyboard under the pages shows, then tap
**Save**:

| Choice | What it does |
|---|---|
| **Always shown** | The keyboard is always there. Its hide key puts it away; the keyboard button under the pages brings it back. |
| **When typing** | The keyboard is hidden. It comes up when you tap a field to write in (a value, a name, a G-code line), and goes away a moment after you leave the field. The pages get the room back. |
| **Off (I have a keyboard)** (default) | For a real keyboard plugged in: the on-screen keyboard and its button are removed. |

With **When typing**, the arrow keys of the on-screen keyboard only show
while you type, so they move the text cursor, not the machine. Jog with
the jog buttons or the pendant.

### Pages width (keyboard Off)

With **Off (I have a keyboard)**, in the landscape layout, a slider sits
between the 3D view and the pages. The pages start as narrow as they
can be (550 px), so the 3D view is as large as possible. Drag the slider
to give the pages more room (up to 1400 px). All pages
share that width; only Design keeps a width of its own. The controller
opens again at the last width you slid to. With the on-screen keyboard (Always shown or When
typing), the pages keep their usual width, the keyboard's. On narrow
pages the Calculator puts History / Saved under its keys.

## Page buttons at start

Whether the page buttons (Machine, Program, …) show when the controller
starts: **Shown** (the default) or **Hidden**, for more room. The menu
button left of the Lyemna logo shows or hides them at any time, and
**F1** to **F12** on a keyboard open the pages in the buttons' order
(F1 Machine, F2 Program, …). Applied at **Save**.

## Sidebar buttons (Settings → Sidebar)

**Settings → Sidebar** chooses which page buttons the sidebar shows and
in what order. The page has two parts:

- **SIDEBAR** (left): the sidebar as it is, its buttons in their order.
- **AVAILABLE** (right): the buttons that are not in the sidebar.
  Plugins with a page of their own come here too.

To change it:

- **Add a button**: tap it in AVAILABLE, and it goes to the bottom of
  the sidebar. Or drag it onto the sidebar: a line shows where it will
  go; let go there.
- **Move a button**: drag it up or down in SIDEBAR.
- **Take a button away**: tap it in SIDEBAR, or drag it to AVAILABLE.

Both parts have a dashed border. When you start dragging, the border of
each place the button can go lights up, and the place under your
finger fills with colour.

- Changes apply as you tap: you see the sidebar change behind the
  Settings window. There is no need to tap Save.
- **Settings** can't be taken away: it is the way back to this page.
- A page without a button is still there: **F1** to **F12** follow the buttons
  that show, so a page without a button has no key either.
- A plugin switched off keeps its place: when you switch it on again,
  its button comes back where it was.
- **Reset to Default** (under the list of Settings pages) puts every button back in the sidebar, in the usual order,
  with the plugins' buttons before Settings.

With more buttons than usual, they get a little shorter so the window
keeps its size.

## HAL editor (advanced)

Adds the **HAL** button to the page buttons: the machine's HAL wiring as
nodes and wires, with live values and editing (see
[HAL connections](hal.md)). It is for whoever sets up the machine: a
wrong HAL file can stop the machine from starting.

- **Off** (the default): no HAL button.
- **On**: the HAL button is there after **Save**. If a program is
  running, the change waits until it stops.

On some machines the switch is greyed out and says **Not available on
this machine**: the machine's builder turned the HAL editor off for good
in its settings file (`[DISPLAY] HAL_EDITOR`). Only they can turn it
back on. That is normal on a production machine.

## Developer mode

Tools for trying the controller, off by default. Today it adds
**Examples…** to the HAL section (it needs the HAL editor on): open a
HAL example as nodes, or load it into the running HAL, without editing
the ini or restarting (see [HAL connections](hal.md), *Examples*).
Applied at **Save**, at once.

## 3D view mouse buttons

What each mouse button does when you drag in the 3D views (the machine
view and ncCam):

| Choice | Middle | Left | Right |
|---|---|---|---|
| 1 | Orbit | Pan | Zoom |
| 2 | Zoom | Orbit | Pan |
| 3 (default) | Pan | Orbit | Zoom |

Pick the one you are used to from your CAD or CAM software.

- The mouse wheel always zooms.
- This choice is for **Orbit** mode (the default). When you tap **Pan** or
  **Zoom** over the 3D view, a left-button drag pans or zooms, as a finger
  does; the middle and right buttons keep this choice. Tap **Orbit** to
  get the left button back as set here.
- On the touchscreen, a finger drag does what the **Orbit**, **Pan** and
  **Zoom** buttons in the 3D view say (Orbit unless you tap another). In
  ncCam's view, a finger drag orbits.
