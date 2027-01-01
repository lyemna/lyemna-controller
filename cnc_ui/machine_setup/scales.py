# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Motor maths for the setup wizard (no Qt): how many drive counts (steps,
or encoder counts for a servo) move an axis one unit, and whether the
drive can reach the speed asked for.

    counts per unit = counts per motor turn x (screw teeth / motor teeth)
                      / pitch

`pitch` is what one turn of the screw (or of a rack's pinion) moves the
axis: a 10 mm ball screw 10, a 20-tooth pinion on a module-1 rack
20 x pi. A rotary axis' pitch is 360 (degrees per turn of its output)."""

import math


def counts_per_unit(counts_per_rev, motor_teeth, screw_teeth, pitch, reverse=False):
    """Drive counts per mm (or inch, or degree); negative when reversed
    (the motor turns the other way for a positive move)."""
    if counts_per_rev <= 0 or motor_teeth <= 0 or screw_teeth <= 0 or pitch <= 0:
        raise ValueError("Counts per turn, teeth and pitch must be more than 0.")
    value = counts_per_rev * (screw_teeth / motor_teeth) / pitch
    return -value if reverse else value


def stepper_counts_per_rev(full_steps, microsteps):
    """A stepper driver's steps per motor turn: 200 full steps x 8 = 1600."""
    if full_steps <= 0 or microsteps <= 0:
        raise ValueError("Full steps and microsteps must be more than 0.")
    return full_steps * microsteps


def rack_pitch(pinion_teeth, module):
    """mm per pinion turn of a rack and pinion: teeth x module x pi."""
    if pinion_teeth <= 0 or module <= 0:
        raise ValueError("Teeth and module must be more than 0.")
    return pinion_teeth * module * math.pi


def motor_rpm(velocity_per_min, motor_teeth, screw_teeth, pitch):
    """The motor speed (rpm) for an axis speed in units per minute."""
    if pitch <= 0 or motor_teeth <= 0:
        raise ValueError("Teeth and pitch must be more than 0.")
    return velocity_per_min / pitch * (screw_teeth / motor_teeth)


def pulse_rate(velocity_per_s, scale):
    """Counts (step pulses) per second at `velocity_per_s`: a software
    step generator (parallel port) tops out around 20-50 kHz, so a
    wizard warns above it."""
    return abs(velocity_per_s * scale)
