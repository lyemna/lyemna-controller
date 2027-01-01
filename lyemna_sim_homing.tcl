# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
# Simulator only: home switches that follow lyemna_sim.ini.
# Load after LIB:basic_sim.tcl (and lyemna_sim_restore.hal).
#
# basic_sim's sim_home_switch sits ~1 mm from motor 0 and decides which
# side is "pressed" from the sign of its position, so homing first drove
# the tool to 0 (or past the machine) and only then to HOME. Here each
# joint gets a plain comparator instead, read from the ini at startup:
#   - the switch is at that joint's HOME_OFFSET (machine coordinates),
#   - it is pressed on the side HOME_SEARCH_VEL searches toward,
# so homing drives straight to the switch, whatever the machine size or
# home direction in the ini.

set joints $::KINS(JOINTS)

set names {}
for {set j 0} {$j < $joints} {incr j} { lappend names J${j}_homecmp }
loadrt comp names=[join $names ,]

for {set j 0} {$j < $joints} {incr j} {
    set section ::JOINT_$j
    set offset 0.0
    if {[info exists ${section}(HOME_OFFSET)]} { set offset [set ${section}(HOME_OFFSET)] }
    set search 0.0
    if {[info exists ${section}(HOME_SEARCH_VEL)]} { set search [set ${section}(HOME_SEARCH_VEL)] }

    addf J${j}_homecmp servo-thread
    # comp.out is true when in1 > in0.
    if {$search < 0} {
        # Searching toward -: pressed once the joint is below the switch.
        net J${j}:pos-fb => J${j}_homecmp.in0
        setp J${j}_homecmp.in1 $offset
    } else {
        # Searching toward +: pressed once the joint is above the switch.
        net J${j}:pos-fb => J${j}_homecmp.in1
        setp J${j}_homecmp.in0 $offset
    }
    # Travel needed to release the switch again during the latch move.
    setp J${j}_homecmp.hyst 0.1

    # Take the joint's home input over from basic_sim's sim_home_switch.
    unlinkp joint.$j.home-sw-in
    net J${j}:homesw-ini J${j}_homecmp.out => joint.$j.home-sw-in
}
