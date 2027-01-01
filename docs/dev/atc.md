# ATC: spindle sensors and interlocks

The rack tool change (M6 → `subroutines/lyemna_m6.ngc`) on the R1325's
GDL80-20-24Z/2.2 spindle (ISO20, pneumatic drawbar). This note covers the
drawbar sensors, the checks M6 makes with them, and the realtime interlocks
in HAL. Rack settings and the M6 sequence itself: `cnc_ui/atc.py` (module
docstring) and `docs/user/atc.md`.

## Safety layers

1. **HAL (realtime, always on)**, `EL7_machine.hal` + `lyemna_atc_postgui.hal`:
   - The drawbar valve (EL2008 DO2) opens only after the spindle has been off
     for `[ATC] SPINDLE_STOP_DELAY` s, whether M6 (`motion.digital-out-02`)
     or the Unclamp button (`lcec.0.8.din-0`) asks. The spindle data sheet
     warns that unclamping a turning shaft seizes it.
   - The Unclamp button also needs no program running
     (`halui.program.is-running`). Paused at M0, it works.
   - The spindle (DO0 and the EL4002 enable) runs only with the drawbar
     closed: drawbar sensor off **and** valve off.
   - Spindle commanded on while the drawbar is not closed:
     `spindle-drawbar-fault` → `motion.feed-inhibit` (feed stops now) and
     `halui.abort` (the program or MDI stops).
2. **M6 checks** (`subroutines/lyemna_atc_check.ngc`): before each risky
   move, `M66` waits up to `[ATC] SENSOR_TIMEOUT` for the expected state, or
   sends `ATC|op=fault|where=…|sensor=…|expect=…|tool=…|pocket=…` and aborts.
   The ATC page shows `atc.fault_message()` for that event.
3. **Settings**: a malformed `[ATC]` sensor entry keeps the ATC in Manual
   (`AtcSettingsStore.bind` / `update`), because the machine was meant to
   have the checks.

The UI is not a safety device. The E-stop stays hard-wired.

## Sensors

The spindle has two NPN, normally open proximity switches (brown +24 V,
blue 0 V, black signal; data sheet item 4):

| Switch | Beckhoff input | HAL signal | motion input | Means |
|---|---|---|---|---|
| "Released" (pole discharge) | `lcec.0.8.din-1` | `drawbar-released` | `digital-in-00` | drawbar pushed down: tool free |
| "Clamped" (pole hanging) | `lcec.0.8.din-2` | `tool-clamped` | `digital-in-01` | drawbar up **on a holder** |

States M6 expects (`#1` of `lyemna_atc_check`):

| State | Released | Clamped |
|---|---|---|
| 1 drawbar open | ON | (not read) |
| 2 clamped on a tool | OFF | ON |
| 3 clamped empty | OFF | OFF |

Both ON is never valid, and it fails states 2 and 3.

### Wiring an NPN switch to the EL1008

The EL1008 is **positive switching**: an input is on when it sees +24 V.
An NPN switch only connects its black wire to 0 V, so wired straight to an
EL1008 input it never turns the input on.

**This machine: one 24 V interface relay per switch (as configured).**

```
Switch brown  ──── +24 V
Switch blue   ──── 0 V
Switch black  ──── relay coil A2
Relay coil A1 ──── +24 V

Relay COM ──── +24 V
Relay NO  ──── EL1008 input (lcec.0.8.din-1 "released", din-2 "clamped")
```

When the switch sees its target, its NPN output pulls the black wire to
0 V. The coil is energized, the NO contact closes and the input gets
+24 V. The input follows the switch, so `[ATC] *_SENSOR_INVERT = 0`.

- **Not wired like the Z brake relay.** The Z brake relay is driven by an
  EL2008 output, which switches +24 V onto A1 with A2 on 0 V. Here A1 is
  always on +24 V and the switch connects A2 to 0 V. A bare coil doesn't
  mind which side is switched. On a relay module with a built-in LED or
  diode, keep A1 = + and A2 = −. On a bare coil, fit a flyback diode
  (cathode to +24 V).
- **Choose a signal relay.** The coil should draw about 10–20 mA, well
  under the switch's rating (often 100–200 mA; check its label). The
  contacts should be gold-plated: the EL1008 input draws only about
  3 mA, which power-relay contacts, like the Z brake relay's, don't make
  reliably. Examples: Phoenix PLC-RSC 24DC/21AU, Finder 38.51 with gold
  contacts.
- **Delay:** a relay adds about 5–10 ms. That is nothing next to M6's
  `SENSOR_TIMEOUT` (2 s).
- **When a relay fails:** a dead coil, a broken wire or a missing 24 V
  reads as "switch off". M6 catches most of these: "the drawbar did not
  open" stops before the spindle lifts, and a missing "clamped" stops the
  pick-up in the pocket. A dead **"clamped"** relay, though, hides an
  unknown tool in the spindle. Run the commissioning test below after
  wiring and after replacing a relay.

Other ways to wire it:

- **Optocoupler module** (solid-state 24 V NPN→PNP interface): wired and
  configured like the relay (`*_SENSOR_INVERT = 0`). No contacts to wear
  or bounce.
- **EL1088 (negative-switching) terminal:** the black wire goes straight
  to the input. `*_SENSOR_INVERT = 0`.
- **Pull-up resistor:** 2.2 kΩ, 1 W from +24 V to the black wire, which
  also goes to the EL1008 input. The logic is inverted (the input is off
  while the switch is on), so `*_SENSOR_INVERT = 1`.

The polarity is set by `xor2` (`drawbar-sensor-pol`, `tool-sensor-pol`),
so the rest of the HAL and M6 always see "ON = the switch sees its target".

### Adjusting the "clamped" switch

The checks find a tool that the controller doesn't know about only if the
"clamped" switch is **off when the drawbar clamps an empty spindle**.
Empty, the drawbar travels further up than on a pull stud. Set the switch
so that it is on with a holder clamped and off with the spindle empty.

### Commissioning test (machine powered, air on, spindle stopped)

Watch `drawbar-released` and `tool-clamped` in halshow:

| Do | drawbar-released | tool-clamped |
|---|---|---|
| Spindle empty, drawbar closed | 0 | 0 |
| Hold Unclamp | 1 | 0 or 1 |
| Insert a holder, release Unclamp | 0 | 1 |

Then **shut off the drawbar's air** (so a wiring mistake can't open the
drawbar on a turning spindle) and watch `valve-out` and `spindle-enable`:

| Do | Expected |
|---|---|
| MDI `M3 S6000`, then hold Unclamp | `valve-out` stays 0 |
| `M5`, then MDI `M64 P2` right away | `valve-out` stays 0 for `SPINDLE_STOP_DELAY`, then 1 |
| With `M64 P2` on, MDI `M3 S6000` | `spindle-enable` stays 0, MDI aborted |
| `M65 P2`, air back on | ready |

If a line is wrong, fix the wiring or `*_SENSOR_INVERT` before you set
the ATC to Automatic.
Then run the three M6 cases on the rack at reduced feed override:
T0 → T1, T1 → T2, T2 → T0. Check at least two faults too: run M6 T1 with an
unknown tool in the spindle (it must stop before the rack), and pick from
an empty pocket (it must stop in the pocket).

## M6 checks, where and why

| where | Routine | Before | Catches |
|---|---|---|---|
| 1 | `lyemna_m6` | any move toward the rack | a tool in a spindle the controller thinks is empty (crash into the holder at pick-up); T loaded but spindle empty; drawbar open |
| 2 | `lyemna_atc_drop` | rising from the pocket | drawbar not open (air, valve): rising would pull the rack |
| 3 | `lyemna_atc_drop` | the next pocket | holder stuck in the taper. The drawbar closes on the empty spindle to read the tool switch. Only with a tool sensor; costs clamp + unclamp time |
| 4 | `lyemna_atc_pick` | going down onto the holder | drawbar did not open |
| 5 | `lyemna_atc_pick` | sliding out of the fork | empty pocket, holder not seated, drawbar not closed |
| 6 | `lyemna_atc_manual` | moving after Continue | the operator did not do the swap |

After an abort, LinuxCNC still has the old tool (its M6 never ran), so the
next M6 starts with check 1. It sees any mismatch, and the fault message
says to use M61 Q0 / Tool in spindle is….

`M66 … L3/L4 Q<timeout>` waits for high/low and sets `#5399 = -1` on a
timeout. It is also a queue buster, so the inputs are read once the moves
before it have finished, not while the interpreter is still reading ahead.

## Not covered (needs more hardware)

- **Pocket occupancy:** the rack has no sensors. Dropping a tool into a
  pocket that already holds a holder is prevented only by the tool table
  (one tool per pocket). Pocket sensors would close this gap.
- **Rack extended/retracted:** the rack cylinder has no reed switches.
  Adding them needs care: a retract check after the change would abort
  after the tool is already changed, so it belongs after M6's own `M6`.
- **Air pressure switch:** low pressure shows up as "drawbar did not open"
  (checks 2 and 4), before anything is damaged.
- **Spindle speed feedback:** without it, "stopped" is a time
  (`SPINDLE_STOP_DELAY`). Set it longer than the VFD's deceleration.

## Files

- `EL7_machine.hal` (SPINDLE SENSORS, SPINDLE CLAMP, Spindle ON/OFF, EL4002
  enable): sensors, polarity, interlocks.
- `lyemna_atc_postgui.hal`: `halui.program.is-running` and `halui.abort`.
- `lyemna_machine.ini` `[ATC]`: inputs, timeout, polarity, stop delay.
  The sim ini has no `[ATC]`, so nothing is checked there.
- `cnc_ui/atc.py`: `SpindleSensors`, `parse_sensors`, `fault_message`.
  The sensors are written into `lyemna_atc_settings.ngc` as
  `#<_atc_sensor_drawbar|tool|timeout>`.
- `subroutines/lyemna_atc_check.ngc` and the calls in `lyemna_m6`,
  `lyemna_atc_drop`, `lyemna_atc_pick` and `lyemna_atc_manual`.
- Tests: `tests/test_atc.py` (`SensorTest`, check order, HAL interlock
  nets).

## No hal_manualtoolchange

LinuxCNC's `hal_manualtoolchange` (AXIS's "Insert tool N" dialog) is never
loaded. `lyemna_sim.ini` passes `-no_use_hal_manualtoolchange` to
`basic_sim.tcl`, and `EL7_machine.hal` nets `iocontrol.0.tool-change`
straight to `tool-changed`. The builtin M6 inside `lyemna_m6` then only
records the new tool; a change by hand stops at the M0 in
`lyemna_atc_manual`, where the controller shows its own prompt.
