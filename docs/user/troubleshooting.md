# Troubleshooting

Common problems and what to do. Most messages also go to the
**Problems** tab of the Machine page, so look there first.

## Where to find the messages

Open **Machine** in the sidebar. The tabs at the bottom of the page:

- **Problems**: errors and warnings, with the time. A red count on the
  tab shows how many. Each new one also shows for a few seconds in a red
  banner over the 3D view. **Clear** empties the list.
- **Output**: results from the machine's routines (tool lengths, startup
  G-code sent).
- **MDI** and **Terminal**: the commands you sent, and "refused - see
  Problems" when one was not sent.

See [Machine page](machine.md).

## When something goes wrong: the problem window

When the controller can't start, closes by itself, or hits an error it
did not expect, a window explains it:

- **What happened**, **Why** and **How to fix it**, in plain steps.
- **Where**: the file and line the problem comes from (a HAL file's
  line, or the part of the controller or plugin that failed).
- **Log**: the messages around it, with the lines that matter in red.
- **Help** opens the part of this chapter about the problem.
- **Send Bug Report** saves a report and opens an e-mail to support in
  your mail program. Attach the report file it names, say what you were
  doing, and press Send yourself: the controller sends nothing on its
  own. A problem in a plugin goes to that plugin's author, when they
  give an address.
- **Save Report** and **Copy** keep the report for later or for a
  message of your own.

When several problems are found, tap each one at the top of the window.
All of them are listed again in **Settings → Logs**.

## Logs and bug reports: Settings → Logs

- **Problems found**: what the log of this run shows, each with
  **Details** (the problem window).
- **Log**: the controller's latest messages. **All**, **Warnings** or
  **Errors** filters them. The file's place is shown under it (in
  `~/.local/state/lyemna/logs` on Linux); it is readable by your user
  only.
- **Bug reports**: the e-mail address reports go to
  (contact.lyemna@gmail.com unless your dealer gave you another), and
  **Report a Problem…** to send one at any time.

## The machine won't start: EtherCAT

The problem window says the EtherCAT master is not running, can't be
opened, or a device is missing.

1. Check that the drives and I/O modules have power and that the
   network cable to the first drive is plugged in.
2. On the LinuxCNC computer, run `ethercat slaves`: it must list all
   the devices, in order. A device missing from the list is off or its
   cable is loose.
3. If the window says **No access to the EtherCAT master**, the device
   file's group is wrong: ask your dealer to fix its rule. Never make it
   writable by everyone.
4. Start the controller again.

## The machine won't start: a HAL file

The window names a HAL file and a line ("lyemna_machine.hal, line 42")
and the message LinuxCNC gave. The line refers to something that isn't
there (a wrong name, a missing component) or is wired twice.

1. If you or your dealer changed that file, undo the change (the HAL
   editor keeps a `.bak` copy next to the file).
2. Otherwise send the bug report: the line and the message are in it.

## The machine won't switch on

**Reset** is grey, or the screen says "Reset blocked: release E-Stop
before resetting the machine."

1. Turn the red mushroom button on the machine to release it.
2. Release the pendant's E-Stop, if you pressed it.
3. Tap **E-Stop** on the screen. It turns red.
4. Tap **Reset**.

If the machine stops again at once, the connection to the drives or the
I/O modules may be lost (a cable unplugged, a module without power).
Check the cables and the power of the electrical cabinet. See
[E-Stop and Reset](e-stop.md).

## "Home first" messages

The machine must know where it is before it can do some things. These
messages mean an axis is not homed:

| Message | Where |
|---|---|
| "Home all axes before running a program." | **Play** |
| "Home all axes before jogging with the keyboard." | Keyboard arrows |
| "Go to X0 blocked: home X first." | **Go** buttons |
| "Go to XYZ0 blocked: home the machine first." | **XYZ0** button |
| "G30 blocked: home the machine first." | **G30** button |
| "Home all axes before probing." | Probe page |

Tap the blinking **Home** button on the Machine page and wait until all
Home buttons show the homed icon. If an axis doesn't home (it stops,
or goes the wrong way), press E-Stop and call your installer: a home
switch may be faulty.

## Play is refused: Zone alarm

> Zone alarm: the program enters the Vise zone at line 120 (X ... Y ...
> Z ...). Zones hit: Vise. Play is refused - move the work zero, fix the
> program, or turn the zone off.

The program would take the tool into a zone (a vise, a clamp, the rack).
The moves that do are red in the 3D view.

- Check the work zero: a zero set in the wrong place moves the whole
  program. Move it, and the check runs again by itself.
- Or fix the program.
- Or, if the zone is really not in the way (for example the vise is not
  on the table today), turn the zone **Off** on the Zones page.

See [Zones](zones.md).

## "Program exceeds machine travel"

> Program exceeds machine travel from line 45: Y reaches 1312.000 (max
> 1300.000) - move the work zero (G54...) or the stock.

When you load a program, or change the work zero, the controller checks
that every move stays inside the machine's travel. The moves outside it
are red in the 3D view. LinuxCNC would stop the program there.

- Most often the work zero is in the wrong place, or the wrong workspace
  (G54, G55...) is active. Check both, then set the zero again.
- If the part really doesn't fit, move the stock on the table and set
  the zero again.

## A move typed in MDI is refused

The MDI log says "refused - see Problems". A zone is in the way of that
move; Problems says which one. Move around the zone in two moves (for
example raise Z first), or turn the zone off.

## Probe or TLS badge shows OFF

**OFF** in the top bar means the controller thinks this machine doesn't
have that device.

- If your machine has it, it must be set up in the machine
  configuration. Ask your installer.
- A badge that stays **red** (touched) while nothing touches it: check
  the cable, and the probe's battery. Many probes read as touched when
  they are unplugged or off. The Probe page refuses to start while the
  probe reads TRIGGERED.

See [Top bar](top-bar.md).

## The tool cuts too deep or too high

The tool length is probably wrong, or not in use.

- Check the tool's length on the **Tools** page (Tool Table tab).
- Measure it again: put it in the spindle and tap **TLS** in the Main
  panel. The new length shows in the **Output** tab.
- The length is only used when tool length compensation is on (G43).
  A tool loaded from the ATC page or the tool rack turns it on. If you
  changed the tool another way, make sure the program has `G43` after
  the tool change, or send `G43` in MDI.
- If every tool is off by the same amount, calibrate the tool length
  sensor again (Settings → TLS, **Calibrate…**). See [Probe](probe.md).
- After **Zero Z**, check that the tool tip sits on the grid in the 3D
  view.

## TLS says the sensor isn't calibrated

Open **Settings → TLS**, set the sensor position, **Save**, then
**Calibrate…** with a tool of known length. See
[Probe](probe.md).

## The 3D view is slow

- Hide what you don't need with the 3D view's **View** menu, for example
  **Show Fine Grid (1)**, **Show Path Dimensions** or **Show Zones**.
  Settings → 3D View sets what shows at start.
- A very long program (hundreds of thousands of lines) takes time to
  draw. Wait for it to load before you touch the view.
- In ncCam and Design, set Settings → 3D View → Global → **Designed Part
  Smoothness** to **Draft**.

## The pendant doesn't work

- Check its USB cable. The controller looks for the pendant again every
  second, so plugging it back in is enough.
- The **MPG** badge in the top bar turns yellow (**MPG: ON**) when the
  pendant is in control of jogging.
- If it still doesn't respond, restart the controller (below). If that
  doesn't help, call your installer: the pendant's port may need to be
  set in the machine configuration.

## A plugin doesn't start

Settings → Plugins says "couldn't start - see the Problems tab". The
reason is in **Problems**. Switch the plugin off and contact the
person who made it. See [Plugins](plugins.md).

## Restarting the controller

If the controller closed by itself, the next start shows what happened
in the problem window; send the bug report from there. The machine's
motion and the E-Stop don't depend on the screen.

1. Stop any running program and wait until the machine is still.
2. Tap **Shutdown** at the bottom of the sidebar, then **Shut Down** in
   the question. The controller closes.
3. Start it again (or switch the machine off and on at its main switch).
4. Release the E-Stop, tap **Reset** and home the machine, as in
   [Getting started](getting-started.md).

Your settings, zones, tool table and work offsets are kept.

## Still stuck?

Send a bug report: **Settings → Logs → Report a Problem…**, or **Send Bug
Report** in the problem window. It holds the problems found, the version
and the log. Or note the message from the **Problems** tab and the
details on **Help → About**, and contact your dealer or Lyemna at
[lyemna.com](https://www.lyemna.com) or contact.lyemna@gmail.com.
