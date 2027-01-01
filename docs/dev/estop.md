# E-stop chain (real machine)

`EL7_machine.hal`, section E-STOP:

```
iocontrol.0.emc-enable-in = lcec.0.5.din-6          (hardware chain, EL1008 DI6)
                        AND lcec.0.all-op           (every EtherCAT slave in OP)
                        AND iocontrol.0.user-enable-out  (LinuxCNC's own enable)
```

## Why each input

- **user-enable-out.** LinuxCNC takes its E-stop state from
  `emc-enable-in` only. A software E-stop (UI button, pendant through
  `halui.estop.activate`) drops `user-enable-out`. That only latches when
  `user-enable-out` is looped back into `emc-enable-in`.
  - Before this loop (up to 1.0.1), the UI E-Stop disabled motion, but the
    task reported `STATE_ESTOP_RESET`, not `STATE_ESTOP`. The UI never showed
    a tripped stop, and one Reset turned the machine back on.
  - Reproduced and fixed on the sim, which has the same loop (`estop:loop` in
    `basic_sim.tcl`).
- **lcec.0.all-op.** When a slave leaves OP (cable, power), lcec stops
  updating its inputs, so `din-6` would freeze at TRUE. Without this input,
  losing the bus would never trip the E-stop.
- **din-6.** The hard-wired mushroom chain. It is the real safety function.
  The software loop only adds stops, never removes one.

## Consequences

- LinuxCNC starts in `STATE_ESTOP`, because `user-enable-out` is low until
  the first E-stop reset. The UI therefore starts with E-Stop tripped. The
  operator releases it on screen, then presses Reset (`machine_on()` sends
  ESTOP_RESET + ON).
- A tripped E-stop drops `joint.N.amp-enable-out`. That disables the
  cia402 drives and closes the Z brake in the same servo cycle (see the
  Z brake section). It also turns off the spindle enable outputs.
- If the bus isn't fully in OP, the machine can't be reset. Check
  `ethercat slaves`: all 9 slaves must show `OP`.
